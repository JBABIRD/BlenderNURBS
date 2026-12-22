# SPDX-License-Identifier: GPL-3.0-or-later
"""Does a fillet meet its surfaces? Its long edges measured against the inputs, and the joints between its own surfaces.

`measure` works on world surfaces (the tuples of surfedit.sworld) and knows no Blender objects. `check` takes the objects of a
fillet, writes the numbers on them (key `sc_fillet_check`) and returns the text of the warning, "" within the scene's tolerances;
`numbers` is how a script reads them. Surfcore's own check: Alias has its Continuity Locators for this."""
import json
import math
import time
import zlib

import bpy
import numpy as np

KEY = "sc_fillet_check"
MARGIN = 1.05               # a warning from this much over the tolerance on: the tools fit to the tolerance itself
SEAM = 2.0                  # where a fillet that runs round meets itself: its two ends are fitted by themselves, each within the tolerance
_KINDS = ("gap", "angle", "joint_gap", "joint_angle", "seam_gap", "seam_angle")
_EDGES = ("U0", "U1", "V0", "V1")


# ------------------------------------------------------------------------------------------------ measuring

class _Inputs:
    """The input surfaces: which of them lie nearest to a point, on or a little beyond their borders."""
    def __init__(self, sc, surfs, near, width, reach):
        self.sc, self.surfs, self.near, self.width, self.reach = sc, surfs, near, width, reach
        P = [np.asarray(s[6], dtype=np.float64) for s in surfs]
        self.lo, self.hi = np.array([p.min(axis=0) for p in P]), np.array([p.max(axis=0) for p in P])
        self.longer = {}

    def _extended(self, i, by):
        """Input i carried on beyond its open borders by at least `by`, as the fillet's core does: a fillet's end may lie there
        (Flow Control Extend)."""
        if i not in self.longer or self.longer[i][1] < by:
            from .surfedit import closed_directions
            S = self.surfs[i]
            closed = closed_directions(self.sc, S)
            for e in _EDGES:
                if not closed[e[0] == "V"]:
                    try:
                        S = self.sc.surface_extend(S, e, max(self.width, 2.0 * by))
                    except ValueError:
                        pass
            self.longer[i] = S, max(self.width, 2.0 * by)
        return self.longer[i][0]

    @staticmethod
    def _on_border(_d, S, u, v, _i=None):
        return u in (S[2][0], S[2][-1]) or v in (S[3][0], S[3][-1])

    def at(self, p, side):
        """[(gap, unit normal)] of the inputs in `side` as near to p as the nearest one (within `near`), nearest first. Several
        where they meet: which of them the closest point belongs to is chance there."""
        q = tuple(map(float, p))
        box = np.linalg.norm(np.maximum(0.0, np.maximum(self.lo[side] - p, p - self.hi[side])), axis=1)     # (a surface lies within its CVs)
        best, found = math.inf, []
        for k in np.argsort(box):
            if box[k] > best + self.near:
                break
            S = self.surfs[side[k]]
            u, v, d = self.sc.surface_closest(S, q)
            found.append((d, S, u, v, side[k]))
            best = min(best, d)
        if 0.1 * self.near < best < self.reach and self._on_border(*min(found, key=lambda f: f[0])):
            # beyond the inputs' ends (over the middle of one it is off that one, whatever another's extension does there)
            for k in np.flatnonzero(box < self.reach):
                S = self.surfs[side[k]]
                u, v, d = self.sc.surface_closest(S, q)
                if d < self.reach and self._on_border(d, S, u, v):
                    E = self._extended(side[k], d)
                    u, v, d = self.sc.surface_closest(E, q)
                    found.append((d, E, u, v, side[k]))
                    best = min(best, d)
        found = sorted((f for f in found if f[0] <= best + self.near), key=lambda f: f[0])
        return [(d, np.asarray(self.sc.surface_eval(S, [(u, v)])[1][0]), i) for d, S, u, v, i in found]


def _angle(a, b):
    """Degrees between two unit normals whose sense does not matter; 0 where there is none (a point)."""
    if not (np.any(a) and np.any(b)):
        return 0.0
    return math.degrees(math.atan2(float(np.linalg.norm(np.cross(a, b))), abs(float(a @ b))))


def _domain(S):
    return S[2][S[0]], S[2][-S[0] - 1], S[3][S[1]], S[3][-S[1] - 1]


def _edge_uv(S, edge, t):
    """(u, v) at t (0 .. 1) on an edge."""
    u0, u1, v0, v1 = _domain(S)
    if edge[0] == "V":
        return float(u0 + (u1 - u0) * t), float(v0 if edge == "V0" else v1)
    return float(u0 if edge == "U0" else u1), float(v0 + (v1 - v0) * t)


def _joints(ends):
    """The pairs of edges [(piece, edge, points, reach)] that belong together: each the other's nearest by its corners and middle,
    within the smaller reach."""
    n, d = len(ends), {}
    for a in range(n):
        for b in range(a + 1, n):
            P, Q = ends[a][2], ends[b][2]
            same = np.linalg.norm(P[0] - Q[0]) + np.linalg.norm(P[-1] - Q[-1])
            turned = np.linalg.norm(P[0] - Q[-1]) + np.linalg.norm(P[-1] - Q[0])
            d[a, b] = d[b, a] = min(same, turned) + np.linalg.norm(P[len(P) // 2] - Q[len(Q) // 2])
    out = []
    for a in range(n):
        near = [(d[a, b], b) for b in range(n) if (a, b) in d]
        if not near:
            continue
        g, b = min(near)
        size = min(ends[a][3], ends[b][3])
        if a < b and min((d[b, c], c) for c in range(n) if (b, c) in d)[1] == a and g < size:
            out.append((ends[a], ends[b]))
    return out


def measure(pieces, inputs, joints=True, sides=None, tangent=True, near=1e-5, limit=0.1, sc=None):
    """How far the fillet surfaces `pieces` (U along, V across) are from the surfaces `inputs` along both long edges, and from each
    other where they meet. World surfaces (surfedit.sworld), lengths in scene units, angles in degrees:
    {"gap", "gap_at", "gap_piece", "angle", "angle_at", "angle_piece"}, the same with "joint_" where two pieces meet (the piece is the
    pair (i, j) then) and with "seam_" where a piece that runs round meets itself; None where nothing was measured.
    sides: (indices of the inputs along V0, along V1), None for an edge that touches no input; without it every input for both.
    tangent False: position only (a chamfer promises no more). near, limit: the tolerances looked for (position, angle); they set
    where it is measured more closely, and how close to each other two inputs count as meeting.
    An edge is compared with the nearest input and the tangent plane there. Beyond the inputs' borders their natural extension counts
    (a fillet's end with Flow Control Extend).
    Where two inputs meet in a crease the fillet's surfaces may meet in one as well: only what is over it is "joint_angle".
    The inputs' trims are not looked at."""
    if sc is None:
        from . import sc
    every = list(range(len(inputs)))
    sides = [every if s is None and sides is None else s for s in (sides or (None, None))]
    out = {}
    for k in _KINDS:
        out.update({k: 0.0, k + "_at": None, k + "_piece": None})

    def keep(what, value, p, who):
        if out[what + "_at"] is None or value > out[what]:
            out[what], out[what + "_at"], out[what + "_piece"] = float(value), tuple(map(float, p)), who
    if not pieces or not inputs:
        return out
    shape = []                                                       # of each piece: its edges' points, length and width
    for S in pieces:
        e = {x: np.asarray(sc.surface_eval(S, [_edge_uv(S, x, t) for t in np.linspace(0.0, 1.0, 9)])[0]) for x in _EDGES}
        along = {x: float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) for x, P in e.items()}
        shape.append((e, max(along["V0"], along["V1"]), max(along["U0"], along["U1"])))
    width = max(w for _e, _l, w in shape)
    ins = _Inputs(sc, inputs, near, width, max(width, sum(ln for _e, ln, _w in shape)))       # (no end is longer than the fillet)
    inner = set()                                                    # long edges that lie on another piece's (Bezier surfaces across)
    if joints:
        ends = [(i, x, e[x], 0.5 * min(ln, w)) for i, (e, ln, w) in enumerate(shape) for x in ("U0", "U1")]
        pairs = _joints(ends)
        if len(pieces) > 1:
            lines = [(i, x, e[x], 0.02 * w) for i, (e, _l, w) in enumerate(shape) for x in ("V0", "V1")]
            longs = [p for p in _joints(lines) if p[0][0] != p[1][0]]
            inner = {(i, x) for p in longs for i, x, _P, _s in p}
            pairs += longs
        for a, b in pairs:
            _joint(sc, pieces, ins, sides, a, b, tangent, lambda what, v, p, ij=(a[0], b[0]): keep(
                *(("seam_" + what, v, p, ij[0]) if ij[0] == ij[1] else ("joint_" + what, v, p, ij))))
    for i, S in enumerate(pieces):
        for x, side in zip(("V0", "V1"), sides):
            if not side or (i, x) in inner:
                continue
            _edge(sc, S, x, ins, side, tangent, near, limit, lambda what, v, p, i=i: keep(what, v, p, i), shape[i])
    return out


def _edge(sc, S, x, ins, side, tangent, near, limit, keep, shape):
    """One long edge against its inputs: three points per span, and closer ones round the largest values."""
    e, _length, width = shape
    u0, u1 = _domain(S)[:2]
    knots = [(k - u0) / (u1 - u0) for k in sorted(set(S[2])) if u0 <= k <= u1]
    knots = [knots[0]] + [b for a, b in zip(knots, knots[1:]) if b - a > 1e-9]
    n = max(3, math.ceil(9 / (len(knots) - 1)))
    ts = [a + (b - a) * k / n for a, b in zip(knots, knots[1:]) for k in range(n)] + [knots[-1]]
    other = "V1" if x == "V0" else "V0"
    got = {}

    def look(new):
        P, N = sc.surface_eval(S, [_edge_uv(S, x, t) for t in new])
        Q = sc.surface_eval(S, [_edge_uv(S, other, t) for t in new])[0] if tangent else P
        for t, p, nr, q in zip(new, P, N, Q):
            p = np.asarray(p)
            hits = ins.at(p, side)
            flat = tangent and np.linalg.norm(p - np.asarray(q)) > 1e-3 * width          # (no section there: no tangent either)
            got[t] = (hits[0][0], min(_angle(np.asarray(nr), h[1]) for h in hits) if flat else 0.0, p)
    look(ts)
    for step in range(5):
        order, new = sorted(got), set()
        for k, tol in ((0, near), (1, limit)):
            vals = [got[t][k] for t in order]
            top = max(vals)
            if top < 0.4 * tol:
                continue
            for i in sorted(range(len(vals)), key=lambda i: -vals[i])[:1 if top < tol else 3]:
                new |= {0.5 * (order[i] + order[j]) for j in (i - 1, i + 1) if 0 <= j < len(order)}
        new -= set(got)
        if not new:
            break
        look(sorted(new))
    for g, a, p in got.values():
        keep("gap", g, p)
        if tangent:
            keep("angle", a, p)


def _joint(sc, pieces, ins, sides, a, b, tangent, keep):
    """Two edges that meet: the gap from one to the other surface, and the angle there beyond the crease of the inputs."""
    i, x, P, j, y = *a[:3], *b[:2]
    A, B = pieces[i], pieces[j]
    pts, nrm = sc.surface_eval(A, [_edge_uv(A, x, t) for t in np.linspace(0.0, 1.0, 9)])
    allowed = 0.0
    if tangent and x[0] == "U":
        for p, side in ((P[0], sides[0]), (P[-1], sides[1])):
            N = [h[1] for h in ins.at(p, side)] if side else []
            allowed = max([allowed] + [_angle(m, n) for m in N for n in N])
    size = max(float(np.linalg.norm(np.ptp(P, axis=0))), 1e-300)
    other = np.asarray(sc.surface_eval(B, [_edge_uv(B, y, t) for t in np.linspace(0.0, 1.0, 9)])[0])
    turned = np.linalg.norm(P[0] - other[0]) + np.linalg.norm(P[-1] - other[-1]) > np.linalg.norm(P[0] - other[-1]) + np.linalg.norm(P[-1] - other[0])
    more = sc.surface_eval(B, [_edge_uv(B, y, t) for t in np.linspace(*((1.0, 0.0) if turned else (0.0, 1.0)), 9)])
    for k, (p, n) in enumerate(zip(pts, nrm)):
        g, m = float(np.linalg.norm(np.subtract(p, more[0][k]))), more[1][k]
        if g > 1e-6 * size:                                          # not the same pace along the edge: the nearest point
            u, v, g = sc.surface_closest(B, tuple(p))
            m = sc.surface_eval(B, [(u, v)])[1][0]
        an = max(0.0, _angle(np.asarray(n), np.asarray(m)) - allowed) if tangent and size > 1e-9 else 0.0
        keep("gap", g, p)
        if tangent:
            keep("angle", an, p)


# ------------------------------------------------------------------------------------------------ a fillet's objects

_TOOLS = ("FILLET", "FILLETSET", "SYMFILLET", "SYMFILLETLINE", "FILLETFLANGE")


def _family(ob, mine=()):
    """The fillet `ob` is a surface of: (its objects, the input objects' names, sides for `measure`, tangent), None for others.
    mine: names to take first (a fillet built twice, or duplicated: both have the same history)."""
    from .surftools import BUILD_KEY
    try:
        spec = json.loads(ob[BUILD_KEY]) if ob is not None and BUILD_KEY in ob else {}
    except ValueError:
        return None
    tool, names = spec.get("tool"), list(spec.get("surfaces", ()))
    obs, every = [ob], list(range(len(names)))
    if tool == "FILLET":
        sides = ([0], [1])
    elif tool == "FILLETSET":
        from .filletradius import set_pieces
        obs = _one_each(set_pieces(spec), ob, mine, "piece")
        names, na = list(spec["set_a"]) + list(spec["set_b"]), len(spec["set_a"])
        sides = (list(range(na)), list(range(na, len(names))))
    elif tool == "SYMFILLETLINE":
        na = spec.get("n_a", 1)
        sides = (every[:na], every[na:])
    elif tool == "SYMFILLET" or (tool == "FILLETFLANGE" and spec.get("piece") == "fillet"):
        sides = (every, None)
    else:
        return None
    if "run" in spec:                                                # a chain of curves (chainrun.py): its other surfaces
        own = ("k", "piece", "part", "retrim", "retrim_sides", "retrim_at", "cutter", "cos", "loops")
        base = {k: v for k, v in spec.items() if k not in own}
        obs = []
        for o in bpy.data.objects:
            sp = json.loads(o[BUILD_KEY]) if BUILD_KEY in o and '"run"' in o[BUILD_KEY] else {}
            if sp.get("piece") == spec.get("piece") and {k: v for k, v in sp.items() if k not in own} == base:
                obs.append(o)
        obs = _one_each(obs, ob, mine, "k")
    return obs, names, sides, not str(spec.get("section", "")).startswith("G0_CHAMFER")


def _one_each(obs, ob, mine, key):
    """One object for each piece number, in order: `ob` itself, those named in `mine`, else the first."""
    from .surftools import BUILD_KEY
    found = {}
    for o in sorted(obs, key=lambda o: (o != ob, o.name not in mine)):
        found.setdefault(json.loads(o[BUILD_KEY]).get(key) or 0, o)
    return [found[k] for k in sorted(found)]


def _state(surfs):
    return zlib.crc32(repr(surfs).encode())


def _measured(ob, mine=()):
    """The numbers of the fillet `ob` belongs to, measured (and written on its surfaces) when they are not of its shape now."""
    from .surftools import surface_world
    from .units import mm_per_unit
    fam = _family(ob, mine)
    if fam is None or any(n not in bpy.data.objects for n in fam[1]):
        for o in fam[0] if fam else [ob]:
            forget(o)
        return None
    obs, names, sides, tangent = fam
    pieces, inputs = [surface_world(o.name) for o in obs], [surface_world(n) for n in names]
    scene, mm = bpy.context.scene, mm_per_unit()
    tol = (max(float(scene.surfcore_tol_position), 1e-12), float(scene.surfcore_tol_angle))
    state = _state((pieces, inputs, tol, mm))
    if KEY in ob:
        old = json.loads(ob[KEY])
        if old.get("state") == state and old["pieces"] == [o.name for o in obs]:
            return old
    if sides[1] is None:                                             # one edge on the surface: the nearer one
        from . import sc
        def far(e):
            P = sc.surface_eval(pieces[0], [_edge_uv(pieces[0], e, t) for t in (0.25, 0.5, 0.75)])[0]
            return min(max(sc.surface_closest(S, tuple(p))[2] for p in P) for S in inputs)
        if far("V1") < far("V0"):
            sides = (None, sides[0])
    r = measure(pieces, inputs, sides=sides, tangent=tangent, near=tol[0], limit=tol[1])
    for k in _KINDS:
        if k.endswith("gap"):
            r[k + "_mm"] = r[k] * mm
    r["ok"] = not any(_over(r, k, tol[0], tol[1]) for k in _KINDS)
    r.update(pieces=[o.name for o in obs], tangent=tangent, tolerance=[tol[0] * mm, tol[1]], state=state)
    text = json.dumps(r)
    for o in obs:
        o[KEY] = text
    return json.loads(text)


def _over(r, kind, position, angle):
    return r[kind] > (SEAM if kind.startswith("seam") else 1.0) * MARGIN * (position if kind.endswith("gap") else angle)


def numbers(ob):
    """What a script reads: the numbers of the fillet the surface `ob` belongs to (all its surfaces hold the same), None for other
    objects. `measure`'s dictionary with "gap_mm", "joint_gap_mm", "seam_gap_mm", "pieces" (the names the piece numbers count), "tolerance"
    [mm, degrees] and "ok". Measured again when the fillet, its inputs or the tolerances are others than then."""
    return _measured(ob)


def forget(ob):
    if KEY in ob:
        del ob[KEY]


def text_of(r):
    """The warning for the numbers `r`; "" when they are within tolerance."""
    if r is None or r["ok"]:
        return ""
    from .units import mm_per_unit
    mm, (tp, ta) = mm_per_unit(), r["tolerance"]
    many = len(r["pieces"]) > 1

    def where(k):
        who = r[k + "_piece"]
        who = " / ".join(r["pieces"][i] for i in who) if isinstance(who, list) else r["pieces"][who] if many else ""
        return "at (" + ", ".join(f"{c * mm:.4g}" for c in r[k + "_at"]) + ") mm" + (f" on {who}" if who else "")
    out = []
    for pre, what in (("", "off its surfaces: "), ("joint_", "between its surfaces: "), ("seam_", "where its ends meet: ")):
        bad = []
        if _over(r, pre + "gap", tp / mm, ta):
            bad.append(f"gap {r[pre + 'gap'] * mm:.3g} mm {where(pre + 'gap')}")
        if _over(r, pre + "angle", tp / mm, ta):
            bad.append(f"tangent {r[pre + 'angle']:.3g}\u00b0 {where(pre + 'angle')}")
        if bad:
            out.append(what + ", ".join(bad))
    return "; ".join(out) + f" (tolerance {tp:.3g} mm, {ta:.3g}\u00b0)"


def check(obs):
    """Measure the fillets the objects `obs` are surfaces of, note the misses in their reports (`sc_report`), and return the
    warnings' text ("" when all are within tolerance)."""
    from . import REPORT_KEY
    out, done, names = [], set(), {o.name for o in obs}
    for ob in obs:
        if ob.name in done:
            continue
        try:
            r = _measured(ob, names)
        except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
            print(f"surfcore: the fillet {ob.name!r} could not be measured: {e!r}")
            continue
        if r is None:
            continue
        done.update(r["pieces"])
        text = text_of(r)
        for n in r["pieces"]:
            o = bpy.data.objects[n]
            note = str(o.get(REPORT_KEY, "")).split(_MARK)[0].rstrip("; ")
            o[REPORT_KEY] = "; ".join(x for x in (note, _MARK + text if text else "") if x)
        if text:
            out.append(text)
    return "; ".join(out)


_MARK = "Out of tolerance: "


def warn(op, obs):
    """The operator's WARNING report when the fillets `obs` it built miss (the last report is the one the status bar shows)."""
    text = check([o for o in obs if o is not None])
    if text:
        op.report({'WARNING'}, f"{op.bl_label}: built, but {text}")


# ------------------------------------------------------------------------------------------------ history

_built = {}                 # fillets built again by history: name -> when last; not measured yet: _open
_open = set()
PAUSE = 0.4                 # built again sooner than this after the last time (a drag): measured once it rests


def rebuilt(ob, spec):
    """History has built the surface `ob` again (surftools.make_or_update): its numbers are old."""
    if spec.get("tool") in _TOOLS:
        forget(ob)
        _open.add(ob.name)


def settle():
    """At the end of a history run: the fillets built in it measured, those of a drag when it rests."""
    now, soon = time.monotonic(), []
    for n in list(_open):
        last, _built[n] = _built.get(n, 0.0), now
        if bpy.app.background or now - last > PAUSE:
            soon.append(n)
    _run(soon)
    if _open and not bpy.app.timers.is_registered(_rest):
        bpy.app.timers.register(_rest, first_interval=PAUSE)


def _run(names):
    obs = [bpy.data.objects.get(n) for n in names]
    _open.difference_update(names)
    check([o for o in obs if o is not None])


def stop():
    """The add-on goes: nothing is measured any more."""
    _open.clear()
    if bpy.app.timers.is_registered(_rest):
        bpy.app.timers.unregister(_rest)


def _rest():
    now = time.monotonic()
    _run([n for n in _open if now - _built.get(n, 0.0) >= PAUSE])
    return PAUSE if _open else None
