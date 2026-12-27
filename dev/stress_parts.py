# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of whole parts, built start to end with the real tools and their history, then changed at the first curves. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_parts.py          (STRESS_ONLY=door,bonnet,...: some parts;
                                      STRESS_WHAT=states / life / reshaped / broken / undo (with --window): one kind; STRESS_NEAR=1 / 0: only at the origin / only metres away; STRESS_SHOW=1: the joints)

Every part is a list of steps (operator, picks, options) on a few first curves. It is built, its first curves are changed (small, large, back
to the start), and what the history made is compared with the same part built anew on the changed curves: CVs, trims (boundary against boundary),
and every joint of the part: the share of each border that lies on a neighbour, its largest gap in mm, its largest angle in degrees. Back at the
start the numbers must be those of the first build. Prints STRESS PASS / STRESS FAIL with the measured numbers and removes what it made."""
import json
import math
import os
import sys
import tempfile
import time
import traceback

import bpy
import numpy as np

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx = G["k"], G["pick"], bpy.context
st, ce, se, ed = (sys.modules[M + "." + n] for n in ("surftools", "curveedit", "surfedit", "edges"))
cu_ = sys.modules[M + ".curves"]
ops = bpy.ops.surfcore
OUT = []
ONLY = [w for w in os.environ.get("STRESS_ONLY", "").split(",") if w]
WHAT = os.environ.get("STRESS_WHAT", "")
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_parts.log")
NEAR = 0.05                                 # mm: a border point this near a neighbour is a joint


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))
    log(("pass " if ok else "FAIL ") + name + ("" if ok else f"  {info}"))


def log(text):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {text}\n")


# --------------------------------------------------------------------------- measuring (mm, degrees)
def world(ob):
    S = root.surface_tuple(ob, world=True)
    return (*S[:6], [tuple(c / k for c in p) for p in S[6]], S[7])


def loops_of(ob):
    return [[tuple(q[:2]) for q in lp] for lp in se.current_loops(ob)]


def border(S, loops, n=160):
    """n points along each loop, evenly spaced in space: [(uv, points)]."""
    out = []
    for lp in loops:
        q = np.array(lp, float)
        if not np.allclose(q[0], q[-1]):
            q = np.vstack([q, q[:1]])
        m = max(8, 2400 // len(q))                              # (an untrimmed surface has four corners only)
        fine = np.vstack([(q[:-1, None] + (q[1:] - q[:-1])[:, None] * (np.arange(m) / m)[:, None]).reshape(-1, 2), q[:1]])
        P = np.array(sc.surface_eval(S, [tuple(x) for x in fine])[0])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        if s[-1] < 1e-9:
            continue
        # (halfway between even marks: a corner is never sampled)
        at = (np.arange(n) + 0.5) / n * s[-1]
        uv = np.column_stack([np.interp(at, s, fine[:, i]) for i in (0, 1)])
        out.append((uv, np.array(sc.surface_eval(S, [tuple(x) for x in uv])[0]), s[-1], P))
    return out


def shape(ob):
    S, L = world(ob), loops_of(ob)
    b = border(S, L)
    box = np.array(S[6])
    return {"S": S, "L": L, "b": b, "lo": box.min(0), "hi": box.max(0), "len": sum(x[2] for x in b)}


def joints(shapes):
    """{(a, b): (share of a's border on b, largest gap there, largest angle there)} and {a: length of a's border on nothing, mm}."""
    out, naked = {}, {}
    for a, A in shapes.items():
        P = np.vstack([x[1] for x in A["b"]])
        N = np.vstack([np.array(sc.surface_eval(A["S"], [tuple(q) for q in x[0]])[1]) for x in A["b"]])
        w = np.concatenate([np.full(len(x[1]), x[2] / len(x[1])) for x in A["b"]])
        least = np.full(len(P), 1e9)
        for b, B in shapes.items():
            if a == b:
                continue
            near = np.all((P > B["lo"] - 1) & (P < B["hi"] + 1), axis=1)
            if not near.any():
                continue
            i = np.nonzero(near)[0]
            r = sc.face_closest_many(B["S"], B["L"], [tuple(p) for p in P[i]])
            d = np.array([x[3] for x in r])
            least[i] = np.minimum(least[i], d)
            on = d < NEAR
            if w[i][on].sum() < 0.03 * w.sum():
                continue
            nb = np.array(sc.surface_eval(B["S"], [(x[0], x[1]) for x in r])[1])
            c = np.clip(np.abs(np.einsum("ij,ij->i", nb, N[i])), 0, 1)
            ang = np.degrees(np.arccos(c))
            out[a, b] = (float(w[i][on].sum() / w.sum()), float(d[on].max()), float(ang[on].max()), float(np.median(ang[on])))
        naked[a] = float(w[least >= NEAR].sum())
    return out, naked


def apart(A, B):
    """How far two shapes lie from each other, mm: (surface, borders)."""
    if A["S"][:6] == B["S"][:6] and (A["S"][7] is None) == (B["S"][7] is None):
        cv = float(np.abs(np.array(A["S"][6]) - np.array(B["S"][6])).max())
    else:
        cv = 1.0
    if cv > 0.005:                                              # (the same shape can have its CVs or spans elsewhere)
        cv = 0.0
        for X, Y in ((A, B), (B, A)):
            P = np.vstack([x[1] for x in X["b"]])
            S = X["S"]
            uv = [(S[2][S[0]] + (S[2][-S[0] - 1] - S[2][S[0]]) * a, S[3][S[1]] + (S[3][-S[1] - 1] - S[3][S[1]]) * b) for a in np.linspace(0, 1, 23) for b in np.linspace(0, 1, 7)]
            inside = [p for p, f in zip(sc.surface_eval(S, uv)[0], sc.face_closest_many(S, X["L"], sc.surface_eval(S, uv)[0])) if f[3] < 1e-3]
            cv = max(cv, max(sc.surface_closest(Y["S"], tuple(p))[2] for p in [*P[::7], *inside]))
    if len(A["b"]) != len(B["b"]):
        return cv, f"{len(A['b'])} loops, not {len(B['b'])}"
    far = 0.0
    for X, Y in ((A, B), (B, A)):
        P, Q = (np.vstack([x[1] for x in Z["b"]]) for Z in (X, Y))
        best = np.full(len(P), 1e9)
        for R in [x[3] for x in Y["b"]]:                        # (every point of the border, not only the measured ones: corners)
            a, d = R[:-1], np.diff(R, axis=0)
            for i in range(0, len(P), 80):
                W = P[i:i + 80, None] - a[None]
                t = np.clip(np.einsum("pij,ij->pi", W, d) / np.maximum((d * d).sum(1), 1e-30), 0, 1)
                best[i:i + 80] = np.minimum(best[i:i + 80], np.linalg.norm(W - t[..., None] * d[None], axis=2).min(1))
        far = max(far, float(best.max()))
    return cv, far


# --------------------------------------------------------------------------- a part
def shifted(pts, by):
    if isinstance(pts, tuple):
        return (pts[0], pts[1], shifted(pts[2], by), pts[3])
    return [tuple(np.add(q, by).tolist()) for q in pts]


class Part:
    """The objects of one part by label; `at`: where it lies (mm)."""

    def __init__(self, at=(0, 0, 0)):
        self.at, self.names, self.notes = np.array(at, float), {}, []
        self.other, self.after = {}, lambda what: None          # {step: options in place of its own}; called after every step
        self.instead = {}                                       # {first curve: another one}
        self.shift = {}                                         # {first curve: the way it is moved, mm}
        self.start = {o.name for o in bpy.data.objects}
        self.cols = {c.name for c in bpy.data.collections}

    def __getitem__(self, label):
        return bpy.data.objects[self.names[label]]

    def crv(self, pts, deg=3):
        """A curve of CVs (mm), or a whole curve tuple in mm, at the part's place in scene units."""
        if isinstance(pts, tuple):
            return (pts[0], list(pts[1]), [tuple(float(c + a) * k for c, a in zip(p, self.at)) for p in pts[2]], pts[3])
        return sc.curve_from_cvs([tuple(float(c + a) * k for c, a in zip(p, self.at)) for p in pts], deg, "uniform")

    def curve(self, label, pts, deg=3):
        pts = self.instead.get(label, pts)
        if label in self.shift:
            pts = shifted(pts, self.shift[label])
        ob = ce.new_curve(ctx, "PART_" + label, self.crv(pts, deg))
        self.names[label] = ob.name
        return ob

    def surface(self, label, S):
        ob = root.create_cage("PART_" + label, (*S[:6], [tuple(float(c + a) * k for c, a in zip(p, self.at)) for p in S[6]], S[7]), [ctx.collection])
        root.rebuild_display(ob)
        self.names[label] = ob.name
        return ob

    def step(self, label, op, picks=(), edges=(), where=None, want=None, **kw):
        """Runs a tool on labels; its new surfaces and curves are `label`, `label.1` ... in the order of their names."""
        kw = {**kw, **self.other.get(label, {})}
        have = {o.name for o in bpy.data.objects}
        w = {self.names[n]: tuple((np.array(p) + self.at) * k) for n, p in (where or {}).items()}
        pick([self[n] for n in picks], w)
        ed.set_picked(ctx.scene, [(self.names[n], e) for n, e in edges])
        t = time.time()
        try:
            r = getattr(ops, op)('EXEC_DEFAULT', **kw)
        finally:
            ed.set_picked(ctx.scene, [])
        ctx.view_layer.update()
        new = sorted((o for o in bpy.data.objects if o.name not in have and ("sc_surface" in o or "sc_curve" in o)), key=lambda o: ("sc_curve" in o, o.name))
        for i, o in enumerate(new):
            self.names[label if i == 0 else f"{label}.{i}"] = o.name
        if r != {'FINISHED'} or (want is not None and len(new) != want):
            self.notes.append((label, op, r, len(new), want))
        log(f"  {label} {op} {r} {[o.name for o in new]} {time.time() - t:.2f} s")
        self.after(label)
        return new

    def offset(self, label, names, distance, toward, **kw):
        """Surface Offset of each surface to the side of the direction `toward`."""
        for i, n in enumerate(names):
            S = root.surface_tuple(self[n], world=True)
            q = np.mean([x[0].mean(0) for x in border(world(self[n]), loops_of(self[n]))[:1]], axis=0)
            side = float(np.dot(sc.surface_eval(S, [tuple(q)])[1][0], toward))
            self.step(label if i == 0 else f"{label}.{i}", "surface_offset", [n], distance=distance * k, flip=side < 0, want=1, **kw)

    def trim(self, surf, cutters, point, how="KEEP", vector="Z", history=True):
        r = ops.trim('EXEC_DEFAULT', surfaces=self.names[surf], cutters=json.dumps([self.names[c] for c in cutters]), trim_type=how,
                     point=tuple((np.array(point) + self.at) * k), vector=vector, create_history=history)
        ctx.view_layer.update()
        if r != {'FINISHED'}:
            self.notes.append(("trim " + surf, r))
        self.after("trim " + surf)

    def change(self, label, pts, deg=3):
        ce.replace_curve(self[label], self.crv(pts, deg))
        ctx.view_layer.update()

    def change_all(self, curves):
        """Several curves at once, as moved together in the view: the history runs from the depsgraph handler. Every change is one of its own, as
        by a tool that has finished: without that the start is not built again but taken from memory (history.gone_back, meant for Esc)."""
        sys.modules[M + ".history"].forget_changes()
        for label, pts in curves.items():
            ob = self[label]
            d, kn, P, w = self.crv(pts)
            cu_.write_curve(ob, (d, list(kn), root.to_local(ob, P), w))
            cu_.rebuild_display(ob)
            ob.update_tag()
        ctx.view_layer.update()

    def surfaces(self):
        return {n: bpy.data.objects[o] for n, o in self.names.items() if o in bpy.data.objects and "sc_surface" in bpy.data.objects[o]
                and not bpy.data.objects[o].hide_get()}

    def measure(self):
        lost = [n for n, o in self.names.items() if o not in bpy.data.objects]
        sh = {n: shape(o) for n, o in self.surfaces().items()}
        j, naked = joints(sh)
        return {"shapes": sh, "joints": j, "naked": naked, "lost": lost, "n": len([o for o in bpy.data.objects if o.name not in self.start])}

    def remove(self):
        for o in [o for o in bpy.data.objects if o.name not in self.start]:
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass
        for c in [c for c in bpy.data.collections if c.name not in self.cols]:
            bpy.data.collections.remove(c)
        ctx.view_layer.update()


def paired(got, want):
    """`got` with its pieces named as the nearest ones of `want`: a set fillet that has more or fewer pieces for a while numbers them anew."""
    new = {}
    for step in {n.split(".")[0] for n in got["shapes"]}:
        a, b = ([n for n in m["shapes"] if n.split(".")[0] == step] for m in (got, want))
        mid = {id(m): {n: np.vstack([x[1] for x in m["shapes"][n]["b"]]).mean(0) for n in m["shapes"]} for m in (got, want)}
        far = sorted((round(float(np.linalg.norm(mid[id(got)][x] - mid[id(want)][y])), 1), x != y, x, y) for x in a for y in b)
        for _d, _same, x, y in far:
            if x not in new and y not in new.values():
                new[x] = y
        for x in a:
            new.setdefault(x, x + " (more)")
    return {**got, "shapes": {new[n]: v for n, v in got["shapes"].items()}, "joints": {(new[a], new[b]): v for (a, b), v in got["joints"].items()}}


def differ(got, want, tol=0.01, ang=0.05):
    """What of one measure is not as in the other: [text]."""
    out, got = [], paired(got, want)
    if got["lost"] != want["lost"] or got["n"] != want["n"]:
        out.append(f"objects {got['n']} / {want['n']}, lost {got['lost']}")
    for n in sorted(set(got["shapes"]) ^ set(want["shapes"])):
        out.append(f"{n}: only {'here' if n in got['shapes'] else 'there'}")
    for n in sorted(set(got["shapes"]) & set(want["shapes"])):
        cv, far = apart(got["shapes"][n], want["shapes"][n])
        if cv > tol or isinstance(far, str) or far > max(tol, 0.02):
            out.append(f"{n}: surface {cv:.4f}, border {far if isinstance(far, str) else round(far, 4)}")
    J, K = got["joints"], want["joints"]
    for p in sorted(set(J) | set(K)):
        a, b = J.get(p), K.get(p)
        if a is None or b is None:
            out.append(f"joint {p}: {a} / {b}")
        elif abs(a[0] - b[0]) > 0.03 or a[1] > b[1] + tol or a[2] > b[2] + max(ang, 0.02 * b[2]):
            out.append(f"joint {p}: {tuple(round(x, 4) for x in a)} / {tuple(round(x, 4) for x in b)}")
    return out


def show(m):
    for (a, b), v in sorted(m["joints"].items()):
        print(f"    {a:18s} on {b:18s} share {v[0]:.3f} gap {v[1]:.4f} angle {v[2]:.3f} (median {v[3]:.3f})")
    print("    naked", {n: round(x, 1) for n, x in m["naked"].items()})


PARTS = {}


def part(fn):
    PARTS[fn.__name__] = fn
    return fn


def run_part(name, at, verbose=False):
    """Builds, changes and compares one part."""
    fn = PARTS[name]
    steps = fn.states
    t0 = time.time()
    anew = {}
    for s in steps:                                             # the part built anew in each state
        p = Part(at)
        try:
            fn(p, s)
            anew[s] = p.measure()
            case(f"{name} {at}: built in state {s}", not p.notes, p.notes)
            if verbose:
                print(name, "state", s)
                show(anew[s])
        finally:
            p.remove()
    p = Part(at)
    try:
        fn(p, steps[0])
        for s in [*steps[1:], steps[0], *steps[:0:-1], steps[0]]:
            p.change_all(fn.first(s))
            case(f"{name} {at}: the first curves changed to {s}: as built anew", not (d := differ(p.measure(), anew[s])), d)
    finally:
        p.remove()
    log(f"{name} {at} {time.time() - t0:.1f} s")


def moved_back(m, T):
    """A measure as it would be without the rigid motion T (4 x 4, mm)."""
    R, t = np.linalg.inv(T)[:3, :3], np.linalg.inv(T)[:3, 3]
    out = {**m, "shapes": {}}
    for n, x in m["shapes"].items():
        S = (*x["S"][:6], [tuple(R @ np.array(p) + t) for p in x["S"][6]], x["S"][7])
        out["shapes"][n] = {**x, "S": S, "b": [(uv, P @ R.T + t, w, Q @ R.T + t) for uv, P, w, Q in x["b"]]}
    return out


def everything(p):
    return [o for o in bpy.data.objects if o.name not in p.start and not o.get("sc_display")]


def files(name, at, p, m):
    """The part's visible surfaces through IGES and STEP: the same shapes and joints read back (within 0.02 mm: a trim read
    from a file is a polyline within 0.01 mm of the file's curve)."""
    for kind, out, kw in (("step", ops.export_step, {}), ("step", ops.export_step, {"protocol": "AP214"}), ("iges", ops.export_iges, {}), ("iges", ops.export_iges, {"shells": True})):
        path = os.path.join(bpy.app.tempdir, "stress_part." + kind)
        srf = p.surfaces()
        pick(list(srf.values()))
        r = out('EXEC_DEFAULT', filepath=path, scope="SELECTED", **kw)
        have, cols = {o.name for o in bpy.data.objects}, {c.name for c in bpy.data.collections}
        r2 = getattr(ops, "import_" + kind)('EXEC_DEFAULT', filepath=path)
        ctx.view_layer.update()
        new = [o for o in bpy.data.objects if o.name not in have and "sc_surface" in o]
        q = Part(at)
        q.names = {f"x.{i}": o.name for i, o in enumerate(new)}
        g = q.measure()
        g["lost"], g["n"] = m["lost"], m["n"]
        flat = lambda x: {**x, "shapes": {"x." + n: v for n, v in x["shapes"].items()}, "joints": {("x." + a, "x." + b): v for (a, b), v in x["joints"].items()}}
        d = differ(g, flat(m), tol=0.02, ang=0.46) if len(new) == len(srf) else [f"{len(new)} surfaces of {len(srf)}"]
        case(f"{name} {at}: through {kind.upper()} {kw}: the same surfaces, trims and joints", r == r2 == {'FINISHED'} and not d, d)
        for o in [o for o in bpy.data.objects if o.name not in have]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in cols]:
            bpy.data.collections.remove(c)


def life(name, at):
    """What happens to a finished part: moved with 2 Planes, renamed, copied, saved and opened again, sent through files; its history goes on."""
    from mathutils import Matrix
    fn = PARTS[name]
    s0, s1 = fn.states[0], fn.states[-1]
    p = Part(at)
    try:
        fn(p, s1)
        want = p.measure()
        p.change_all(fn.first(s0))
        start = p.measure()
        files(name, at, p, start)
        for label, new in fn.middle.items():                    # Query Edit of a step in the middle, and back
            ob, hi = p[label], sys.modules[M + ".history"]
            rec = json.loads(ob[hi.TOOL_KEY])
            data = {"ob": ob.name, "first": False, "gone": rec.get("gone", []), **{q: rec.get(q) for q in ("obs", "edges", "order", "where")}}
            own = hi.to_call(rec["op"], rec["options"])
            q = Part(at)
            q.other = {label: new}
            fn(q, s0)
            m = q.measure()
            q.remove()
            for what, kw, w in ((f"to {new}", new, m), ("back", {}, start)):
                r = getattr(ops, rec["op"].split(".")[1])('EXEC_DEFAULT', sc_reopen=json.dumps(data), **{**own, **kw})
                ctx.view_layer.update()
                d = differ(p.measure(), w)
                case(f"{name} {at}: Query Edit of {label} {what}: as built anew", r == {'FINISHED'} and not d, d)
        T = np.array(Matrix.Translation((310, -45, 77)) @ Matrix.Rotation(0.7, 4, fn.axis) if fn.axis else Matrix.Translation((310, 0, 77)))
        a = (np.array(at) + (10, 20, 30), np.array((0, 0, 1.0)), np.array((1.0, 0, 0)))
        b = ((T @ [*a[0], 1])[:3], T[:3, :3] @ a[1], T[:3, :3] @ a[2])
        kw = dict(way="AXES", start_point=a[0] * k, start_normal=a[1], start_axis=a[2], target_point=b[0] * k, target_normal=b[1], target_axis=b[2])
        for inverse in (False, True):
            pick(everything(p))
            r = ops.two_planes('EXEC_DEFAULT', inverse=inverse, **kw)
            ctx.view_layer.update()
            d = differ(p.measure() if inverse else moved_back(p.measure(), T), start)
            case(f"{name} {at}: all of it moved with 2 Planes{', and back' if inverse else ''}: the same part", r == {'FINISHED'} and not d, d)
        for o in everything(p):
            old, o.name = o.name, "Neu \u00fc " + o.name
            for n in [n for n, x in p.names.items() if x == old]:
                p.names[n] = o.name
        ctx.view_layer.update()
        p.change_all(fn.first(s1))
        case(f"{name} {at}: renamed, then the first curves changed: as built anew", not (d := differ(p.measure(), want)), d)
        p.change_all(fn.first(s0))
        case(f"{name} {at}: and back", not (d := differ(p.measure(), start)), d)
        layer = bpy.data.collections.new("PART layer")          # every other object on a layer of its own, hidden while the first curves change
        ctx.scene.collection.children.link(layer)
        moved = [o for i, o in enumerate(everything(p)) if i % 2]
        for o in [x for o in moved for x in (o, *o.children)]:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            layer.objects.link(o)
        eye = next(c for c in ctx.view_layer.layer_collection.children if c.name == layer.name)
        eye.hide_viewport = True
        ctx.view_layer.update()
        p.change_all(fn.first(s1))
        eye.hide_viewport = False
        ctx.view_layer.update()
        case(f"{name} {at}: half of it on a hidden layer, the first curves changed: as built anew", not (d := differ(p.measure(), want)), d)
        p.change_all(fn.first(s0))
        case(f"{name} {at}: and back", not (d := differ(p.measure(), start)), d)
        have = {o.session_uid for o in bpy.data.objects}        # copied as with Shift+D (not by name: a display follows its surface's new name later)
        obs = everything(p)
        pick(obs)
        for o in obs:
            for c in o.children:
                if c.get("sc_display"):
                    c.select_set(True)
        bpy.ops.object.duplicate('EXEC_DEFAULT')
        ctx.view_layer.update()
        q = Part(at)
        q.start = {o.name for o in bpy.data.objects if o.session_uid in have}
        like = lambda x: (list(x.get("sc_cv", [])), np.array(x.matrix_world).round(9).tolist(), x.get("sc_trim"), x.get("sc_surface"), x.get("sc_curve"))
        copies = [(like(x), x.name) for x in bpy.data.objects if x.session_uid not in have and ("sc_surface" in x or "sc_curve" in x)]
        for n, o in p.names.items():
            q.names.update({n: c for w, c in copies if w == like(bpy.data.objects[o])})
        q.change_all({n: x for n, x in fn.first(s1).items() if n in q.names})
        m = q.measure()
        m["lost"], m["n"] = want["lost"], want["n"]
        case(f"{name} {at}: copied by Blender, the copies' first curves changed: the copies as built anew", not (d := differ(m, want)), d)
        m = p.measure()
        m["n"] = start["n"]
        case(f"{name} {at}: and the originals as they were", not (d := differ(m, start)), d)
        for o in [o for o in bpy.data.objects if o.session_uid not in have]:
            bpy.data.objects.remove(o)
        ctx.view_layer.update()
        path = os.path.join(bpy.app.tempdir, "stress_part.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        ctx.view_layer.update()
        case(f"{name} {at}: saved and opened: the same", not (d := differ(p.measure(), start)), d)
        p.change_all(fn.first(s1))
        case(f"{name} {at}: then the first curves changed: as built anew", not (d := differ(p.measure(), want)), d)
    finally:
        p.remove()


def reshaped(name, at):
    """The first curves rebuilt: the same shapes with a higher degree, another range of the parameter (as Rebuild Curve, Reparameterize) and a
    knot more; then changed as such, and the old ones back."""
    fn = PARTS[name]
    s0, s1 = fn.states[0], fn.states[-1]

    def other(p, c):
        """The first curve as a whole tuple in mm at the part's place, of the other kind."""
        d, kn, P, w = p.crv(c)
        if w is None and list(kn[:d + 1]) == [kn[0]] * (d + 1):
            (d, kn, P, w), _far = sc.curve_change_degree((d, kn, P, w), d + 1)
            d, kn, P, w = sc.curve_insert_knot((d, kn, P, w), 0.37)
        return d, [2.0 + 7.3 * x for x in kn], [tuple(np.array(q) / k - p.at) for q in P], w
    p = Part(at)
    try:
        fn(p, s0)
        start = p.measure()
        for what, s, kind in (("the same shapes", s0, other), ("changed as such", s1, other), ("back as such", s0, other), ("the first ones again", s0, lambda p, c: c)):
            cs = {n: kind(p, c) for n, c in fn.first(s).items()}
            p.change_all(cs)
            m = p.measure()
            q = Part(at)
            q.instead = cs
            fn(q, s)
            w = q.measure()
            notes = q.notes
            q.remove()
            w["n"] = m["n"]
            case(f"{name} {at}: the first curves rebuilt, {what}: as built anew", not (d := differ(m, w)) and not notes, d + notes)
        case(f"{name} {at}: the first curves rebuilt and back: as at first", not (d := differ(m, start)), d)
    finally:
        p.remove()


def broken(name, at):
    """The first curves so far off that steps of the part cannot be built, and back: what fails says so, and the part returns whole."""
    fn = PARTS[name]
    s0 = fn.states[0]
    p = Part(at)
    try:
        fn(p, s0)
        start = p.measure()
        told = lambda: {n: (p[n].get("sc_report") or "").split("\n")[0][:110] for n in p.names if p[n].get("sc_report")}
        old = told()
        for what, (curves, by) in fn.far.items():
            first = fn.first(s0)
            now = {n: shifted(c, by) if n in curves else c for n, c in first.items()}
            p.change_all(now)
            new = {n: t for n, t in told().items() if old.get(n) != t}
            m = p.measure()
            gone = sorted(set(start["shapes"]) - set(m["shapes"]))
            still = sorted(n for n in set(start["shapes"]) & set(m["shapes"]) if not [x for x in [apart(m["shapes"][n], start["shapes"][n])] if isinstance(x[1], str) or max(x) > 0.02])
            print(f"  {name} {what}: told {new}; hidden {gone}; as before {still}")
            q = Part(at)                                        # where all of it can be built there: the same as built anew
            try:
                q.shift = {n: by for n in curves}
                fn(q, s0)
                w = None if q.notes else q.measure()
            except (KeyError, ValueError) as e:
                w = None
                q.notes.append(repr(e))
            print("     anew:", q.notes or "all of it")
            q.remove()
            if w is None:
                case(f"{name} {at}: {what}: said", bool(new), (gone, still))
            else:
                w["n"] = m["n"]
                case(f"{name} {at}: {what}: as built anew", not (d := differ(m, w)), d)
            p.change_all(first)
            d = differ(p.measure(), start)
            case(f"{name} {at}: {what}, and back: as at first", not d and told() == old, d + [{n: t for n, t in told().items() if old.get(n) != t}])
    finally:
        p.remove()


def undone(name, at):
    """Undo and redo of every step of a part, then its first curves changed. Needs a window."""
    fn = PARTS[name]
    win = bpy.context.window_manager.windows[0]
    area = max([a for a in win.screen.areas if a.type == 'VIEW_3D'], key=lambda a: a.width * a.height)
    view = dict(window=win, area=area, region=[g for g in area.regions if g.type == 'WINDOW'][0])

    def ed_(what, **kw):
        with bpy.context.temp_override(**view):
            getattr(bpy.ops.ed, what)(**kw)

    def snap():
        """Everything there is: places, CVs, trims, history and what is hidden, as numbers and texts."""
        return {o.name: (np.array(o.matrix_world).round(9).tolist(), [round(c / k, 6) for q in (root.surface_tuple(o, world=True)[6] if "sc_surface" in o else ce.world(o)[2])
                         for c in q], o.get("sc_trim"), o.get("sc_build"), o.get("sc_trim_history"), o.hide_get(), len(o.children))
                for o in bpy.data.objects if ("sc_surface" in o or "sc_curve" in o)}

    p = Part(at)
    try:
        seen = []

        def after(what):
            ed_("undo_push", message=what)
            seen.append((what, snap()))
        ed_("undo_push", message="empty")
        p.after = after
        fn(p, fn.states[0])
        last = p.measure()
        case(f"{name} {at}: built with undo steps", not p.notes, p.notes)
        names = list("place CVs trim build trim_history hidden children".split())

        def same(a, b):
            out = [f"{n} only {'here' if n in a else 'there'}" for n in sorted(set(a) ^ set(b))]
            return out + [f"{n}: {names[i]}" for n in sorted(set(a) & set(b)) for i in range(7) if a[n][i] != b[n][i]]
        bad = []
        for what, want in seen[-2::-1]:
            ed_("undo")
            ctx.view_layer.update()
            bad += [f"after {what}: {x}" for x in same(snap(), want)]
        case(f"{name} {at}: undo of every step ({len(seen) - 1}): as after the step before", not bad, bad)
        bad = []
        for what, want in seen[1:]:
            ed_("redo")
            ctx.view_layer.update()
            bad += [f"{what}: {x}" for x in same(snap(), want)]
        case(f"{name} {at}: redo of every step: as it was", not bad, bad)
        case(f"{name} {at}: and measured", not (d := differ(p.measure(), last)), d)
        ed_("undo_push", message="before")
        p.after = lambda what: None
        p.change_all(fn.first(fn.states[-1]))
        ed_("undo_push", message="changed")
        big = p.measure()
        ed_("undo")
        ctx.view_layer.update()
        case(f"{name} {at}: the first curves changed, undo: as before", not (d := differ(p.measure(), last)), d)
        ed_("redo")
        ctx.view_layer.update()
        case(f"{name} {at}: redo: as changed", not (d := differ(p.measure(), big)), d)
        p.change_all(fn.first(fn.states[0]))
        case(f"{name} {at}: the first curves back: as at first", not (d := differ(p.measure(), last)), d)
    finally:
        p.remove()


def patches(at):
    """Patches without history (as in ICEM Surf) under a part with history: fillet, trims, offsets, draft, a copy of FDesign's. In the middle
    of it the patches go longer (GExtrap), turn (2 Planes) and move (Adjust): the part must be the one built anew on them as they are then."""
    import mathutils
    from mathutils import Matrix
    third = np.linspace(0, 1, 4)
    knots = [0.0] * 4 + [1.0] * 4
    first = {"floor": (3, 3, knots, knots, 4, 4, [(320 * u, 210 * v, 12 * math.sin(2.5 * u) * (1 - v * v)) for u in third for v in third], None),
             "wall": (3, 3, knots, knots, 4, 4, [(320 * u, 118 + 9 * math.sin(3 * u) + 14 * v, -45 + 150 * v) for u in third for v in third], None)}
    rim = [(30, 20, 200), (30, 90, 200), (45, 190, 200), (160, 200, 200), (280, 188, 200), (300, 90, 200), (296, 20, 200), (160, 6, 200), (30, 20, 200)]

    def later(p):
        p.curve("rim", rim)
        p.step("fil", "surface_fillet", ["floor", "wall"], section="G1_CIRCULAR", radius=9 * k, want=1)
        p.trim("floor", ["rim"], (160, 50, 10))
        p.trim("fil", ["rim"], (160, 113, 15))
        p.offset("inner", ["floor", "fil", "wall"], 2.5, (0, 0.5, -1))
        p.step("top", "draft", [], edges=[("wall", "V1")], pull="Z", angle=8.0, length=25 * k, want=1)
        p.step("half", "mirror", ["floor", "fil", "wall", "inner"], plane="X", want=4)

    def anew(p):
        q = Part((0, 0, 0))
        for n in first:
            q.surface(n, world(p[n]))
        q.at = p.at
        later(q)
        m = q.measure()
        notes = q.notes
        q.remove()
        return m, notes

    def look(what):
        m = p.measure()
        w, notes = anew(p)
        m["n"] = w["n"]
        d = differ(m, w)
        case(f"patches {at}: {what}: as built anew on the patches of now", not d and not notes, d + notes)
        return m

    p = Part(at)
    try:
        for n, S in first.items():
            p.surface(n, S)
        later(p)
        case(f"patches {at}: built", not p.notes, p.notes)
        start = look("built")
        if os.environ.get("STRESS_SHOW"):
            show(start)
        at_mm = lambda q: (np.array(q) + p.at) * k
        two = lambda T, **kw: ops.two_planes('EXEC_DEFAULT', way="AXES", start_point=at_mm((0, 0, 0)), start_normal=(0, 0, 1), start_axis=(1, 0, 0), target_point=at_mm(T.translation),
                                             target_normal=T.to_3x3() @ mathutils.Vector((0, 0, 1)), target_axis=T.to_3x3() @ mathutils.Vector((1, 0, 0)), **kw)
        tilt = Matrix.Translation((3, -6, 2)) @ Matrix.Rotation(math.radians(2.0), 4, 'X') @ Matrix.Rotation(math.radians(1.0), 4, 'Z')
        pairs = {"from": [list(at_mm(q)) for q in ((0, 0, 0), (320, 0, 0), (0, 200, 0))], "to": [list(at_mm(q)) for q in ((0, 0, 4), (320, 0, 1), (0, 200, 3))]}
        ext = lambda what, d, **kw: ops.gextrap('EXEC_DEFAULT', picks=json.dumps([{"o": p.names[n], "e": e, "t": t} for n, e, t in what]), amount=d * k, **kw)
        for what, names, do in (
                ("the wall 12 mm longer at an end with GExtrap", [], lambda: ext([("wall", "U1", 0.5)], 12)),
                ("the floor's far edge unevenly with GExtrap", [], lambda: ext([("floor", "V1", 0.02)], 10, spread="UNEVEN")),
                ("the wall turned with 2 Planes", ["wall"], lambda: two(tilt)),
                ("the floor moved with Adjust", ["floor"], lambda: ops.adjust('EXEC_DEFAULT', pairs=json.dumps(pairs))),
                ("the floor moved back with Adjust", ["floor"], lambda: ops.adjust('EXEC_DEFAULT', pairs=json.dumps({"from": pairs["to"], "to": pairs["from"]}))),
                ("the wall turned back with 2 Planes", ["wall"], lambda: two(tilt, inverse=True))):
            pick([p[n] for n in names])
            r = do()
            ctx.view_layer.update()
            case(f"patches {at}: {what}: done", r == {'FINISHED'}, r)
            look(what)
        for n, x in first.items():                              # and the patches as they were at first
            se.replace_surface(p[n], (*x[:6], [tuple(at_mm(q)) for q in x[6]], None))
        ctx.view_layer.update()
        d = differ(p.measure(), start)
        case(f"patches {at}: the patches as at first: the same part", not d, d)
    finally:
        p.remove()


exec(compile(open(os.path.join(TREE, "dev", "stress_parts_list.py"), encoding="utf-8").read(), "stress_parts_list.py", "exec"), globals())

if os.environ.get("STRESS_PARTS_LIB") is None:
    where = {"1": [(0, 0, 0)], "0": [(4200, -1800, 900)]}.get(os.environ.get("STRESS_NEAR"), [(0, 0, 0), (4200, -1800, 900)])
    for name in PARTS:
        if ONLY and name not in ONLY:
            continue
        for at in where:
            try:
                if WHAT in ("", "states"):
                    run_part(name, at, bool(os.environ.get("STRESS_SHOW")))
                if WHAT in ("", "life"):
                    life(name, at)
                if WHAT in ("", "reshaped"):
                    reshaped(name, at)
                if WHAT in ("", "broken"):
                    broken(name, at)
                if WHAT in ("", "undo") and not bpy.app.background:
                    undone(name, at)
            except Exception as e:
                case(f"{name} {at} (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
    if not ONLY or "patches" in ONLY:
        for at in where:
            try:
                patches(at)
            except Exception as e:
                case(f"patches {at} (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
    bad = [o for o in OUT if not o[1]]
    for name, ok, info in OUT:
        if ok:
            print("STRESS PASS", name)
        else:
            print("STRESS FAIL", name)
            for x in (info if isinstance(info, list) else [info]):
                print("      ", str(x)[:600])
    print(f"STRESS: {len(OUT)} cases, {len(bad)} failed")
