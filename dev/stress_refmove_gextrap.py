# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of 2 Planes, Adjust and GExtrap on hard inputs: every kind of object of dev/stress_transform.py at once (open / closed /
periodic / rational curves and surfaces, degree 1 and 7, trimmed, a curve on surface, 0.01 mm and 10 m parts, a turned and scaled group
member, a mesh, an empty), children of unevenly scaled parents, mirrored and squashed objects, poles and triangles, held and animated
objects, templates, references and hidden layers, objects with history and what is built from them, nearly matching neighbours connected,
hundreds of surfaces at once, wrong and empty picks, undo, save + reload; the trimmed surfaces of the files in alias_check (or of one's
own: STRESS_FILES=folder). Lengths, distances and what a trim keeps are measured on the results with the core's own evaluation. Not a
smoke check:

    python dev/run_checks.py --both --script dev/stress_refmove_gextrap.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_refmove_gextrap.log or
STRESS_LOG; STRESS_ONLY=moves,parents,... runs some blocks). In a window: dev/events_stress_refmove_gextrap.py."""
import glob
import json
import math
import os
import sys
import tempfile
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

ONLY = os.environ.get("STRESS_ONLY", "").split(",") if os.environ.get("STRESS_ONLY") else None
os.environ["STRESS_ONLY"] = "__none__"                         # (its objects and measuring only)
F = {k_: globals()[k_] for k_ in ("M", "root", "sc", "TREE")} | {"__name__": "__fixtures__"}
exec(compile(open(os.path.join(TREE, "dev", "stress_transform.py"), encoding="utf-8").read(), "stress_transform.py", "exec"), F)
os.environ.pop("STRESS_ONLY")
if ONLY:
    os.environ["STRESS_ONLY"] = ",".join(ONLY)
k, pick, ctx, ops, se, ce, st = (F[n] for n in ("k", "pick", "ctx", "ops", "se", "ce", "st"))
srf, crv, plate, uniform, geo, disp_err, cos_off, clean, f32, postol = (F[n] for n in (
    "srf", "crv", "plate", "uniform", "geo", "disp_err", "cos_off", "clean", "f32", "postol"))
rm, gx, gm = (sys.modules[M + "." + n] for n in ("refmove", "gextrap", "gextrapmath"))
line, length = F["G"]["_gx_line"], F["G"]["_gx_len"]
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_refmove_gextrap.log")
OUT, before, rng = [], {o.name for o in bpy.data.objects}, np.random.default_rng(7)
before_cols = {c.name for c in bpy.data.collections}


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def update():
    ctx.view_layer.update()


def is_geo(o):
    return root.is_surface(o) or "sc_curve" in o


# --------------------------------------------------------------------------- 2 Planes, Adjust
def plane(size=100.0):
    """A random plane: point, normal, X direction."""
    n = rng.normal(size=3)
    n /= np.linalg.norm(n)
    x = np.cross(n, rng.normal(size=3))
    return rng.uniform(-size, size, 3) * k, n, x / np.linalg.norm(x)


def between(a, b):
    """The 4 x 4 that brings the frame of one plane onto the other's: worked out here, not by the tool."""
    A, B = np.eye(4), np.eye(4)
    for X, (p, n, x) in ((A, a), (B, b)):
        X[:3, 0], X[:3, 1], X[:3, 2], X[:3, 3] = x, np.cross(n, x), n, p
    return B @ np.linalg.inv(A)


def planes(a, b, **kw):
    return ops.two_planes('EXEC_DEFAULT', start_point=a[0], start_normal=a[1], start_axis=a[2], target_point=b[0], target_normal=b[1],
                          target_axis=b[2], **{"way": "AXES", **kw})


def went(objs, was, T, also=()):
    """The objects not where T takes them (mm), or whose display did not follow."""
    out = []
    for lab, o in objs:
        want = was[lab] @ T[:3, :3].T + T[:3, 3] / k
        e, tol = float(np.abs(geo(o) - want).max()), 2e-4 + 4 * f32(want, was[lab], *also)
        d = (disp_err(o) or 0.0) if is_geo(o) else 0.0
        if e > tol or d > 5 * tol + postol() + 0.02:
            out.append((lab, round(e, 6), round(tol, 6), d))
    return out


def t_moves():
    fx, grp = F["fixtures"]()
    obs = [(lab, o) for lab, o, _s in fx]
    top = [o for lab, o in obs if lab != "turned scaled group member"] + [grp]
    cos = dict(obs)["curve on surface"]
    was = {lab: geo(o) for lab, o in obs}
    a, b = plane(), plane()
    T = between(a, b)
    for what, kw, X in (("2 Planes, Axes", {}, T), ("2 Planes, Inverse: back", {"inverse": True}, np.eye(4))):
        pick(top)
        r = planes(a, b, **kw)
        update()
        bad = went(obs, was, X)
        on = cos_off(cos)
        case(f"{what}: every kind of object at once lies where the planes say, displays and the curve on surface with it",
             r == {'FINISHED'} and not bad and on[0] < 0.01 and on[1] < 0.05, (r, bad, on))
    n0 = {o.name for o in bpy.data.objects}
    pick(top)
    r = planes(a, b, keep_original=True)
    update()
    new = [o for o in bpy.data.objects if o.name not in n0]
    own = [o for o in new if not o.get("sc_display")]
    bad = went(obs, was, np.eye(4))
    far = []
    for lab, o in obs:                                         # each copy found by its place
        want = was[lab] @ T[:3, :3].T + T[:3, 3] / k
        d = min((float(np.abs(geo(c) - want).max()) for c in own if geo(c).shape == want.shape), default=9e9)
        if d > 2e-4 + 4 * f32(want, was[lab]):
            far.append((lab, d))
    case("2 Planes, Keep Original: a moved copy of each, the originals stay", r == {'FINISHED'} and not bad and not far and len(own) == len(obs) + 1,
         (r, bad, far, len(own), len(obs) + 1))
    clean(n0)
    P, f = rng.uniform(-100, 100, (5, 3)) * k, 1.7
    X = T.copy()
    X[:3, :3] *= f
    Q = P @ X[:3, :3].T + X[:3, 3]
    pick(top)
    r = ops.adjust('EXEC_DEFAULT', mode="SCALE", pairs=json.dumps({"from": P.tolist(), "to": Q.tolist()}))
    update()
    on = cos_off(cos)
    bad = went(obs, was, X)
    case("Adjust by five pairs, turned and scaled 1.7: every kind of object", r == {'FINISHED'} and not bad and on[0] < 0.02 and on[1] < 0.05, (r, bad, on))
    clean(before)
    # the last move once more on something else, its inverse; far away and in tiny
    o = srf("far", plate(), at=(2e5, -3e5, 1e5))
    small = srf("small", plate(), scale=1e-4)
    was = {"far": geo(o), "small": geo(small)}
    a2, b2 = (np.array([2e5, -3e5, 1e5]) * k, *plane()[1:]), (np.array([2e5, -3e5, 1.001e5]) * k, *plane()[1:])
    pick([o])
    planes(a2, b2)
    update()
    case("2 Planes 370 m from the origin: within single precision there", not went([("far", o)], was, between(a2, b2)), went([("far", o)], was, between(a2, b2)))
    a3, b3 = plane(0.01), plane(0.01)
    pick([small])
    planes(a3, b3)
    update()
    X = between(a3, b3)
    e = float(np.abs(geo(small) - (was["small"] @ X[:3, :3].T + X[:3, 3] / k)).max())
    case("2 Planes on a 0.01 mm surface: to 1e-7 mm", e < 1e-7, e)
    clean(before)


def t_parents():
    a, b = plane(), plane()
    T = between(a, b)
    top, sub = srf("parent", plate(), at=(0, 0, 900)), srf("child", plate(), at=(0, 0, 1000))
    sub.parent, sub.matrix_parent_inverse = top, top.matrix_world.inverted()
    top.scale, top.rotation_euler = (1, 2, 1), (0.3, 0.2, 0.5)
    mir, thin = srf("mirrored", plate(), at=(0, 0, 1200)), crv("thin", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0)], 3))
    mir.scale, thin.scale, thin.rotation_euler = (-1, 1, 1), (1, 0.01, 30), (1, 2, 3)
    dlt = srf("delta", plate(), at=(0, 0, 1400))
    dlt.delta_location, dlt.delta_rotation_euler, dlt.rotation_mode = (3 * k, 0, 0), (0.1, 0.4, 0), 'QUATERNION'
    update()
    all_ = [("parent", top), ("child", sub), ("mirrored", mir), ("squashed curve", thin), ("delta transform", dlt)]
    was = {lab: geo(o) for lab, o in all_}
    for what, sel, seen, rest in (("a parent, its child, mirrored, squashed and delta-moved objects together", [o for _l, o in all_], all_, []),
                                  ("only the child of an unevenly scaled turned parent", [sub], all_[1:2], all_[:1])):
        pick(sel)
        r = planes(a, b)
        update()
        bad = went(seen, was, T) + went(rest, was, np.eye(4))
        case(f"2 Planes: {what}", r == {'FINISHED'} and not bad, (r, bad))
        pick(sel)
        planes(a, b, inverse=True)
        update()
        bad = went(all_, was, np.eye(4))
        case("   and back", not bad, bad)
    # held and animated ones: said, not moved, the others are; copies of only held ones are taken away again
    held, free = srf("held", plate()), srf("free", plate())
    goal = bpy.data.objects.new("STRESST_goal", None)
    ctx.collection.objects.link(goal)
    c = held.constraints.new('COPY_LOCATION')
    c.target = goal
    update()
    was = {"held": geo(held), "free": geo(free)}
    pick([held, free])
    r = planes(a, b)
    update()
    case("2 Planes with an object held by a constraint: the other one moves, the held one stays", r == {'FINISHED'} and not went([("free", free)], was, T),
         (r, went([("free", free)], was, T)))
    n0 = {o.name for o in bpy.data.objects}
    pick([held])
    r = planes(a, b, keep_original=True)
    case("2 Planes, Keep Original on a held object only: refused, no copy left", r == {'CANCELLED'} and {o.name for o in bpy.data.objects} == n0,
         (r, {o.name for o in bpy.data.objects} - n0))
    clean(before)


def t_followers():
    """History: what is built from a moved curve or surface follows, what is moved with its inputs lands where it should."""
    a, b = plane(), plane()
    T = between(a, b)
    c = crv("profile", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0)], 3))
    pick([c])
    ops.extrude('EXEC_DEFAULT')
    ex = next(o for o in bpy.data.objects if o.name not in before and "sc_build" in o)

    def on(o, cu):
        S = se.sworld(o)
        return max(sc.surface_closest(S, tuple(p))[2] for p in (sc.curve_eval(ce.world(cu), float(t), 0)[0] for t in np.linspace(0, 1, 9))) / k
    was = {"c": geo(c), "ex": geo(ex)}
    pick([c])
    planes(a, b)
    update()
    case("2 Planes on a curve: its extrusion follows", on(ex, c) < 1e-2 and np.abs(geo(ex) - was["ex"]).max() > 1, on(ex, c))
    pick([c])
    planes(a, b, inverse=True)
    update()
    pick([c, ex])
    planes(a, b)
    update()
    case("2 Planes on a curve and its extrusion: the curve where the planes say, the extrusion on it", not went([("c", c)], was, T) and on(ex, c) < 1e-2,
         (went([("c", c)], was, T), on(ex, c)))
    n0 = {o.name for o in bpy.data.objects}
    now = geo(ex)
    pick([ex])
    planes(a, b, keep_original=True)
    update()
    cp = next(o for o in bpy.data.objects if o.name not in n0 and not o.get("sc_display"))
    g0 = geo(cp)
    pick([c])
    planes(a, b, inverse=True)
    update()
    case("A copy of a built surface stays when the source moves", np.abs(geo(cp) - g0).max() < 1e-3 and np.abs(geo(ex) - now).max() > 1,
         (np.abs(geo(cp) - g0).max(), np.abs(geo(ex) - now).max()))
    # GExtrap: what is built from a curve follows it, also one that is trimmed
    L = length(np.array([sc.curve_eval(ce.world(c), float(t), 0)[0] for t in np.linspace(0, 1, 2001)])) / k
    r = extrap([(c, "1", 0.5)], amount=12 * k)
    update()
    X = ce.world(c)
    L2 = length(np.array([sc.curve_eval(X, float(t), 0)[0] for t in np.linspace(X[1][X[0]], X[1][-X[0] - 1], 2001)])) / k
    end = tuple(X[2][-1])
    d = sc.surface_closest(se.sworld(ex), end)[2] / k
    case("GExtrap on the curve of an extrusion: 12 mm longer, the extrusion too", r == {'FINISHED'} and abs(L2 - L - 12) < 2e-3 and d < 1e-2, (r, L2 - L, d))
    clean(before)


def t_wrong_moves():
    o = srf("w", plate())
    g = geo(o)
    z = (0.0, 0.0, 0.0)
    pick([o])
    rs = {"no planes": ops.two_planes('EXEC_DEFAULT'),
          "one plane": ops.two_planes('EXEC_DEFAULT', start_normal=(0, 0, 1)),
          "no pairs": ops.adjust('EXEC_DEFAULT'),
          "a lone point": ops.adjust('EXEC_DEFAULT', pairs=json.dumps({"from": [z], "to": []})),
          "scale from one spot": ops.adjust('EXEC_DEFAULT', mode="SCALE", pairs=json.dumps({"from": [z, z], "to": [z, (k, 0, 0)]})),
          "scale onto one spot": ops.adjust('EXEC_DEFAULT', mode="SCALE", pairs=json.dumps({"from": [z, (k, 0, 0)], "to": [z, z]})),
          "scale onto the mirror image": ops.adjust('EXEC_DEFAULT', objects=json.dumps(["not there"]), pairs=json.dumps({"from": [z], "to": [(k, 0, 0)]}))}
    pick([])
    rs["nothing picked"] = ops.two_planes('EXEC_DEFAULT', start_normal=(0, 0, 1), target_normal=(0, 1, 0))
    case("2 Planes and Adjust with wrong or no inputs: refused, nothing moved", all(r == {'CANCELLED'} for r in rs.values()) and np.abs(geo(o) - g).max() == 0, rs)
    # pairs on one spot, in a line, twice the same: a rigid move all the same
    bad = []
    for lab, A, B in (("one spot", [z, z, z], [(9, 0, 0)] * 3), ("a line", [(0, 0, 0), (10, 0, 0), (20, 0, 0)], [(0, 0, 0), (0, 10, 0), (0, 20, 0)]),
                      ("a line turned round", [(0, 0, 0), (10, 0, 0)], [(0, 0, 0), (-10, 0, 0)]), ("mirrored", [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)],
                                                                                               [(0, 0, 0), (-10, 0, 0), (0, 10, 0), (0, 0, 10)])):
        X = rm.fit_pairs(np.array(A) * k, np.array(B) * k)
        R = X[:3, :3]
        if np.abs(R @ R.T - np.eye(3)).max() > 1e-12 or np.linalg.det(R) < 0.999 or not np.isfinite(X).all():
            bad.append((lab, X.tolist()))
    case("Adjust with pairs on one spot, in a line, turned round or mirrored: always a rigid move", not bad, bad)
    # planes nearly parallel, turned round by nearly 180 degrees, crossing far away
    bad = []
    for eps in (0.0, 1e-9, 1e-6, 1e-3):
        for s in (1.0, -1.0):
            for way in ("POINT", "SHORTEST", "AXES"):
                n, m = np.array([0.0, 0.0, 1.0]), np.array([math.sin(eps), 0.0, s * math.cos(eps)])
                p, q = np.array([100.0, 20.0, 0.0]), np.array([-50.0, 0.0, 30.0])
                X = rm.two_planes((p, n, None), (q, m, None), way)
                R = X[:3, :3]
                a = X[:3, :3] @ p + X[:3, 3]
                in_plane = abs((a - q) @ m)
                if np.abs(R @ R.T - np.eye(3)).max() > 1e-12 or np.linalg.det(R) < 0.999 or in_plane > 1e-9 or abs(abs((R @ n) @ m) - 1) > 1e-12:
                    bad.append((eps, s, way, in_plane))
    case("2 Planes with (nearly) parallel planes, either way round: rigid, the planes lie in each other", not bad, bad)
    clean(before)


# --------------------------------------------------------------------------- GExtrap
def extrap(picks, **kw):
    return ops.gextrap('EXEC_DEFAULT', picks=json.dumps([{"o": o.name, "e": e, "t": t} for o, e, t in picks]), **kw)


def sphere():
    ring, w = F["ROUND"], F["RW"]
    prof, q = [(0, -50), (50, -50), (50, 0), (50, 50), (0, 50)], F["w2"]
    return (2, 2, F["RING"], [0, 0, 0, 1, 1, 2, 2, 2.0], 9, 5, [(x * r, y * r, z) for x, y in ring for r, z in prof], [a * b for a in w for b in (1, q, 1, q, 1)])


def octant():
    q = F["w2"]
    return (2, 2, [0, 0, 0, 1, 1, 1.0], [0, 0, 0, 1, 1, 1.0], 3, 3, [(x * r, y * r, z) for x, y in ((1, 0), (1, 1), (0, 1)) for r, z in ((50, 0), (50, 50), (0, 50))],
            [a * b for a in (1, q, 1) for b in (1, q, 1)])


def triangle():
    K1 = F["K1"]
    return (1, 1, K1, K1, 2, 2, [(0, 0, 0), (0, 0, 0), (50, 0, 0), (50, 40, 0)], None)


def across(S, e, v=0.5, n=1501):
    return length(line(S, e, v, n))


def off_old(S0, S1, e):
    """Largest distance of the new surface S1 from the old one, on the part that both have (mm)."""
    (u0, u1), (v0, v1) = se.domain(S1)
    P = np.array(sc.surface_eval(S1, [(u0 + (u1 - u0) * float(x), v0 + (v1 - v0) * float(y)) for x in np.linspace(0, 1, 9) for y in np.linspace(0, 1, 9)])[0])
    (a0, a1), (b0, b1) = se.domain(S0)
    out = 0.0
    for p in P:
        u, v, d = sc.surface_closest(S0, tuple(p))
        x = ((u - a0) / (a1 - a0) if e[0] == "U" else (v - b0) / (b1 - b0))
        if (x if e[1] == "1" else 1 - x) < 0.999:              # (not beyond the old edge)
            out = max(out, abs(d))
    return out / k


def t_shapes():
    """Every kind of surface at every edge, evenly and unevenly, + and -; at 0.1 mm, 100 mm and 10 m."""
    kinds = (("plate", plate(), 0), ("degree 7", plate(7), 0), ("degree 1 fold", F["folded"](), 0), ("rational cylinder", F["rcyl"](), 0),
             ("periodic pipe", F["periodic_pipe"](), 0), ("sphere", sphere(), 1), ("octant with a pole", octant(), 1), ("triangle", triangle(), 1))
    for scale in (1e-3, 1.0, 100.0):
        for lab, S, poles in kinds:
            bad, refused = [], 0
            for e in ("U0", "U1", "V0", "V1"):
                for sp in ("EVEN", "UNEVEN"):
                    for pc in (10, -10):
                        o = srf("shape", S, scale=scale)
                        S0 = se.sworld(o)
                        r = extrap([(o, e, 0.95)], measure='PERCENT', percent=pc, spread=sp)
                        S1 = se.sworld(o)
                        P, size = np.array(S1[6]), float(np.linalg.norm(np.ptp(np.array(S0[6]), axis=0))) / k
                        if r == {'FINISHED'}:
                            g = 100 * (across(S1, e) / across(S0, e) - 1)
                            closed = lab in ("rational cylinder", "periodic pipe", "sphere") and e[0] == "V" or \
                                (lab, e) in (("octant with a pole", "V1"), ("triangle", "U0"))       # (no ends, or one point: evenly)
                            want = pc if sp == "EVEN" or closed else pc / 2       # (uneven, Other End 0: half of it in the middle)
                            loose = (0.01 if "fold" in lab else 1e-3) if sp == "EVEN" else 0.15 if lab in ("plate", "degree 7") else 2.0
                            off = off_old(S0, S1, e) / size if not poles else 0.0
                            if not np.isfinite(P).all() or abs(g - want) > loose or off > (1e-6 if sp == "EVEN" else 1e-4 if loose < 1 else 0.03):
                                bad.append((e, sp, pc, round(g, 4), off))
                        else:
                            refused += 1
                            if np.abs(np.array(S1[6]) - np.array(S0[6])).max() != 0:
                                bad.append((e, sp, pc, "refused but changed"))
                        clean(before)
            want = {"periodic pipe": 8, "sphere": 4, "octant with a pole": 4}.get(lab, 0)       # (closed across; pulled at a pole)
            case(f"GExtrap, {lab} x {scale:g}: the middle line's length by 10 % (uneven: half), on the old surface; {want} of 16 refused", not bad and refused == want,
                 (refused, bad))


def t_places():
    """Mirrored, squashed, turned objects and members of a scaled group: world lengths count, the object's own place stays."""
    grp = bpy.data.objects.new("STRESST_g", None)
    ctx.collection.objects.link(grp)
    grp["sc_group"], grp.scale, grp.rotation_euler = True, (2, 0.5, -1), (0.4, 0.3, 0)
    bad = []
    for lab, put in (("mirrored", lambda o: setattr(o, "scale", (-1, 1, 1))), ("squashed", lambda o: setattr(o, "scale", (1, 3, 0.2))),
                     ("a thousandth", lambda o: setattr(o, "scale", (1e-3,) * 3)), ("turned", lambda o: setattr(o, "rotation_euler", (1, 2, 3))),
                     ("in a scaled group", lambda o: setattr(o, "parent", grp))):
        for sp in ("EVEN", "UNEVEN"):
            o, c = srf("place", plate()), crv("placec", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0)], 3))
            put(o), put(c)
            update()
            S, C, W = se.sworld(o), ce.world(c), (o.matrix_world.copy(), c.matrix_world.copy())
            d = 0.05 * across(S, "U1", 1.0)
            r = extrap([(o, "U1", 0.95), (c, "1", 0.0)], amount=d, spread=sp)
            update()
            g = (across(se.sworld(o), "U1", 1.0 if sp == "UNEVEN" else 0.5) - across(S, "U1", 1.0 if sp == "UNEVEN" else 0.5)) / d
            h = (gx.curve_length(ce.world(c)) - gx.curve_length(C)) / d
            same = o.matrix_world == W[0] and c.matrix_world == W[1]
            if r != {'FINISHED'} or abs(g - 1) > 2e-3 or abs(h - 1) > 1e-3 or not same or (disp_err(o) or 0) > 0.05:
                bad.append((lab, sp, r, g, h, same, disp_err(o)))
            bpy.data.objects.remove(o), bpy.data.objects.remove(c)
    case("GExtrap on mirrored, squashed, tiny, turned objects and in a scaled group: the world length, the object's place stays", not bad, bad)
    o = srf("flat", plate())
    o.scale = (1, 1, 0)
    update()
    cv = list(o["sc_cv"])
    r = extrap([(o, "U1", 0.5)], amount=5 * k)
    case("GExtrap on an object scaled to nothing: refused, unchanged", r == {'CANCELLED'} and list(o["sc_cv"]) == cv, r)
    clean(before)


def t_grooves():
    """What is left is measured right on surfaces of many short spans with bends: against the nearest of many points."""
    n = 40
    P = [(x * 250.0 / (n - 1), 40.0 * y + 3 * math.sin(x), 12 * math.sin(x * 1.1) * (1 + 0.1 * y)) for x in range(n) for y in range(4)]
    kn = [0.0] * 4 + list(np.linspace(0, 1, n - 2)[1:-1]) + [1.0] * 4
    S = (3, 3, kn, [0.0] * 4 + [1.0] * 4, n, 4, [tuple(c * k for c in p) for p in P], None)
    bad = []
    for d in (0.1, -0.1):
        G = gm.turned(S, "U1")
        geo_ = {"a": S}
        t = time.time()
        made = gx.plan(geo_, [{"o": "a", "e": "U1", "t": 0.95}], None, 100 * d, "UNEVEN")
        t = time.time() - t
        X = made["new"]["a"]
        uv = [(float(x), float(y)) for x in np.linspace(0, 1, 121) for y in np.linspace(0, 1, 5)]
        Q = np.array(sc.surface_eval(X, uv)[0])
        D = np.array(sc.surface_eval(sc.surface_extend(S, "U1", 40 * k), [(float(x), float(y)) for x in np.linspace(0, 1, 2401) for y in np.linspace(0, 1, 41)])[0])
        true = max(float(np.sqrt(((D - q) ** 2).sum(axis=1).min())) for q in Q) / k
        said = max(made["off"]) / k
        if not true - 0.75 <= said <= true + 0.5 or t > 6.0:   # (the points lie up to 0.7 mm apart)
            bad.append((d, said, true, t))
        assert G is not None
    case("GExtrap unevenly on a surface of 37 spans: the deviation it tells is the real one, in under 6 s", not bad, bad)


def t_builtin():
    """GExtrap on a surface that has history itself, on a templated one, on names that are gone."""
    c = crv("src", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0)], 3))
    pick([c])
    ops.extrude('EXEC_DEFAULT')
    ex = next(o for o in bpy.data.objects if o.name not in before and "sc_build" in o)
    S = se.sworld(ex)
    r = extrap([(ex, "V1", 0.5)], amount=10 * k)
    case("GExtrap on a surface with history: 10 mm longer", r == {'FINISHED'} and abs(across(se.sworld(ex), "V1") - across(S, "V1") - 10 * k) < 2e-3 * k, r)
    S = se.sworld(ex)
    rs = {"nothing": ops.gextrap('EXEC_DEFAULT'), "no picks": ops.gextrap('EXEC_DEFAULT', amount=k), "gone": ops.gextrap(
        'EXEC_DEFAULT', amount=k, picks=json.dumps([{"o": "no such object", "e": "U1", "t": 0.5}])), "amount 0": extrap([(ex, "V1", 0.5)]),
        "more than there is": extrap([(ex, "V1", 0.5)], amount=-1000 * k)}
    case("GExtrap with nothing, a name that is gone, 0 or more than there is: refused, unchanged", all(r == {'CANCELLED'} for r in rs.values())
         and np.abs(np.array(se.sworld(ex)[6]) - np.array(S[6])).max() == 0, rs)
    clean(before)


def inside(loops, q):
    """Even-odd: which of the uv points lie inside the trim loops."""
    c = np.zeros(len(q), dtype=bool)
    for lp in loops:
        a = np.array(lp, dtype=np.float64)[:, :2]
        for (x0, y0), (x1, y1) in zip(a, np.roll(a, -1, axis=0)):
            m = (y0 > q[:, 1]) != (y1 > q[:, 1])
            if m.any():
                c ^= m & (q[:, 0] < x0 + (q[:, 1] - y0) * (x1 - x0) / (y1 - y0 if y1 != y0 else 1.0))
    return c


def rim(loops, q):
    """Distance of each uv point from the trim loops."""
    d = np.full(len(q), np.inf)
    for lp in loops:
        a = np.array(lp, dtype=np.float64)[:, :2]
        ab = np.roll(a, -1, axis=0) - a
        e = np.maximum((ab * ab).sum(axis=1), 1e-300)
        t = np.clip(((q[:, None] - a) * ab).sum(axis=2) / e, 0.0, 1.0)
        d = np.minimum(d, np.linalg.norm(a + ab * t[..., None] - q[:, None], axis=2).min(axis=1))
    return d


def t_files():
    """The trimmed surfaces of real files: what was inside the trim stays inside, what was cut away stays away."""
    k0, folder = {o.name for o in bpy.data.objects}, os.environ.get("STRESS_FILES") or os.path.join(TREE, "alias_check")
    most, tested, bad, dark, refused, slowest = int(os.environ.get("STRESS_MOST", "40")), 0, [], 0, 0, 0.0
    for path in sorted(glob.glob(os.path.join(folder, "*.igs"))):
        bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=path)
        new = sorted((o for o in bpy.data.objects if o.name not in k0 and "sc_trim" in o and "sc_surface" in o), key=lambda o: o.name)
        for o in new[:most]:
            S0, L0 = se.sworld(o), json.loads(o["sc_trim"])["loops"]
            keys = {q: o[q].to_list() if hasattr(o[q], "to_list") else o[q] for q in o.keys() if q.startswith("sc_")}
            (a, b), (c, d) = se.domain(S0)
            q = np.stack([rng.uniform(a, b, 120), rng.uniform(c, d, 120)], axis=1)
            q = q[rim(L0, q) > 0.01 * min(b - a, d - c)]
            in0, P = inside(L0, q), np.array(sc.surface_eval(S0, [tuple(map(float, x)) for x in q])[0])
            size = float(np.linalg.norm(np.ptp(np.array(S0[6]), axis=0)))
            for e in ("U0", "U1", "V0", "V1"):
                for pc, sp in ((10, "EVEN"), (-10, "EVEN"), (10, "UNEVEN"), (-10, "UNEVEN")):
                    t = time.time()
                    r = extrap([(o, e, 0.95)], measure='PERCENT', percent=pc, spread=sp)
                    slowest = max(slowest, time.time() - t)
                    if r == {'FINISHED'}:
                        tested += 1
                        S1, L1 = se.sworld(o), json.loads(o["sc_trim"])["loops"]
                        got = [sc.surface_closest(S1, tuple(p)) for p in P]
                        uv, far = np.array([g[:2] for g in got]), np.array([abs(g[2]) for g in got])
                        (a1, b1), (c1, d1) = se.domain(S1)
                        edge = np.minimum(np.minimum(uv[:, 0] - a1, b1 - uv[:, 0]) / (b1 - a1), np.minimum(uv[:, 1] - c1, d1 - uv[:, 1]) / (d1 - c1))
                        ok = (far < 0.003 * size) & (edge > 0.01)
                        wrong = int((inside(L1, uv) != in0)[ok].sum())
                        if wrong > max(1, 0.02 * ok.sum()) or pc > 0 and sp == "EVEN" and (far >= 1e-5 * size).any():
                            bad.append((os.path.basename(path)[:2], e, pc, sp, wrong, int(ok.sum()), float(far.max()) / size))
                        ch = root.display_child(o)
                        dark += ch is None or not len(ch.data.polygons)
                    else:
                        refused += 1
                    for n in [n for n in o.keys() if n.startswith("sc_") and n not in keys]:
                        del o[n]
                    for n, v in keys.items():
                        o[n] = v
        clean(k0)
    case(f"GExtrap on the trimmed surfaces of files ({tested} runs, {refused} refused, slowest {slowest:.1f} s): the trims keep and cut away the same places, all shown",
         tested > 100 and not bad and not dark, (tested, dark, bad[:20]))


def t_joints():
    """Neighbours that nearly match, some mirrored, trimmed, with a curve on surface: connected only when asked."""
    S = plate(5)
    a, b = sc.surface_split(tuple([*S[:6], [tuple(c * k for c in p) for p in S[6]], None]), "V", 0.45)
    for lab, mirror in (("plain", False), ("one of them mirrored", True)):
        A = root.create_cage("STRESST_ja", a, [ctx.collection])
        P = [(x, y + 0.02 * k, z + 0.03 * k) for x, y, z in b[6]]
        if mirror:                                             # the same shape in an object mirrored in X
            P = [(-x, y, z) for x, y, z in P]
        B = root.create_cage("STRESST_jb", (*b[:6], P, None), [ctx.collection])
        if mirror:
            B.scale = (-1, 1, 1)
        (u0, u1), (v0, v1) = se.domain(a)
        A["sc_trim"] = json.dumps({"loops": [[[u0, v0], [u1, v0], [u1, v1], [u0, v1]], [[u0 + x * (u1 - u0), v0 + y * (v1 - v0)] for x, y in ((.4, .3), (.4, .6), (.6, .6), (.6, .3))]]})
        root.rebuild_display(A), root.rebuild_display(B)
        update()

        def gap():
            X, Y = line(se.sworld(A), "U1", 1.0, 401), line(se.sworld(B), "U1", 0.0, 401)
            return max(F["G"]["_gx_far"](X[::20], Y), F["G"]["_gx_far"](Y[::20], X)) / k
        g0 = gap()
        cv = (list(A["sc_cv"]), list(B["sc_cv"]))
        r = extrap([(A, "U1", 0.5), (B, "U1", 0.5)], amount=20 * k)
        g1 = gap()
        A["sc_cv"], B["sc_cv"] = cv
        se.replace_surface(A, a)
        se.replace_surface(B, (*b[:6], [(-x, y, z) for x, y, z in P] if mirror else P, None))
        r2 = extrap([(A, "U1", 0.5), (B, "U1", 0.5)], amount=20 * k, connect=True)
        g2 = gap()
        hole = np.array(json.loads(A["sc_trim"])["loops"][1])
        case(f"GExtrap over neighbours 0.036 mm apart, {lab}: left open unasked ({g1:.3f} mm), closed with Connect Joints ({g2:.5f} mm), the hole stays",
             r == r2 == {'FINISHED'} and g1 > 0.5 * g0 and g2 < 1.5e-3 and len(hole) >= 4, (r, r2, g0, g1, g2))
        clean(before)


def t_many():
    """Hundreds of surfaces: times, and that each one gets what it should."""
    n, c4 = 600, [0.0] * 4 + [1.0] * 4
    obs = []
    for i in range(n):
        S = (3, 3, c4, c4, 4, 4, [(((i % 25) * 60 + a * 15) * k, ((i // 25) * 60 + b * 15) * k, 3 * math.sin(a + b + i) * k) for a in range(4) for b in range(4)], None)
        obs.append(root.create_cage(f"STRESST_m{i}", S, [ctx.collection]))
        root.rebuild_display(obs[-1])
    update()
    was, a, b = {o.name: geo(o) for o in obs}, plane(), plane()
    pick(obs)
    t = time.time()
    r = planes(a, b)
    update()
    t1 = time.time() - t
    bad = went([(o.name, o) for o in obs], was, between(a, b), was.values())
    pick(obs)
    planes(a, b, inverse=True)
    update()
    case(f"2 Planes on {n} surfaces: all in place ({t1:.2f} s)", r == {'FINISHED'} and not bad and t1 < 5, (r, t1, bad[:5]))
    S = [se.sworld(o) for o in obs[:300]]
    t = time.time()
    r = extrap([(o, "U1", 0.5) for o in obs[:300]], amount=5 * k)
    t2 = time.time() - t
    g = [(across(se.sworld(o), "U1", 0.5, 401) - across(s, "U1", 0.5, 401)) / k for o, s in zip(obs, S)]
    case(f"GExtrap on 300 separate edges: 5 mm each ({t2:.2f} s)", r == {'FINISHED'} and max(abs(x - 5) for x in g) < 5e-3 and t2 < 15, (r, t2, min(g), max(g)))
    clean(before)


def t_layers():
    """Members of layers that are hidden for the view or excluded; a linked object is never changed."""
    col = bpy.data.collections.new("STRESST_layer")
    ctx.scene.collection.children.link(col)
    o, seen = srf("onlayer", plate()), srf("seen", plate(), at=(0, 200, 0))
    for c in list(o.users_collection):
        c.objects.unlink(o)
    col.objects.link(o)
    update()
    a, b = plane(), plane()
    was = {"o": geo(o), "s": geo(seen)}
    lay = ctx.view_layer.layer_collection.children[col.name]
    lay.hide_viewport = True
    update()
    pick([seen])
    planes(a, b)
    update()
    lay.hide_viewport = False
    update()
    case("2 Planes with a hidden layer: what lies on it stays", not went([("o", o)], was, np.eye(4)) and not went([("s", seen)], was, between(a, b)), "")
    # linked from another file
    path = os.path.join(tempfile.mkdtemp(prefix="sc_stress_"), "lib.blend")
    bpy.data.libraries.write(path, {o, *o.children})
    clean(before)
    with bpy.data.libraries.load(path, link=True) as (src, dst):
        dst.objects = list(src.objects)
    got = [x for x in dst.objects if x is not None]
    for x in got:
        ctx.collection.objects.link(x)
    update()
    ref = next(x for x in got if "sc_surface" in x)
    g, n0 = geo(ref), len(bpy.data.objects)
    pick([ref])
    r1 = planes(a, b)
    try:
        r2 = extrap([(ref, "U1", 0.5)], amount=5 * k)
    except RuntimeError as e:
        r2 = str(e)[-200:]
    case("2 Planes and GExtrap on a reference (linked) object: refused, unchanged", r1 == r2 == {'CANCELLED'} and np.abs(geo(ref) - g).max() == 0
         and len(bpy.data.objects) == n0, (r1, r2))
    for x in got:
        bpy.data.objects.remove(x)
    for lib in [x for x in bpy.data.libraries if x.filepath == path]:
        bpy.data.libraries.remove(lib)
    clean(before)


def t_undo():
    bpy.context.preferences.edit.use_global_undo = True
    o = srf("u", plate(), F["TRIM"])
    name, a, b = o.name, plane(), plane()
    g, trim = geo(o), o["sc_trim"]
    bpy.ops.ed.undo_push(message="made")
    pick([o])
    planes(a, b)
    bpy.ops.ed.undo_push(message="moved")
    g1 = geo(bpy.data.objects[name])
    extrap([(bpy.data.objects[name], "U1", 0.95)], amount=15 * k, spread="UNEVEN")
    bpy.ops.ed.undo_push(message="longer")
    g2 = geo(bpy.data.objects[name])
    got = []
    for step, want in ((bpy.ops.ed.undo, g1), (bpy.ops.ed.undo, g), (bpy.ops.ed.redo, g1), (bpy.ops.ed.redo, g2), (bpy.ops.ed.undo, g1), (bpy.ops.ed.undo, g)):
        step()
        update()
        x = bpy.data.objects[name]
        got.append((float(np.abs(geo(x) - want).max()), disp_err(x)))
    case("Undo and redo of 2 Planes and GExtrap: every state exactly, displays and trims too",
         all(e < 1e-9 + f32(g1) and d < 0.05 for e, d in got) and bpy.data.objects[name]["sc_trim"] == trim, got)
    clean(before)


def t_reload():
    """Saved and opened again: shapes, places, trims, and history still follows."""
    global ctx
    o = srf("r", plate(), F["TRIM"])
    c = crv("rc", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0)], 3, (0, 300, 0)))
    pick([c])
    ops.extrude('EXEC_DEFAULT')
    ex = next(x for x in bpy.data.objects if x.name not in before and "sc_build" in x).name
    pick([o, c])
    planes(plane(), plane())
    extrap([(o, "U1", 0.95), (c, "1", 0.5)], amount=15 * k, spread="UNEVEN")
    update()
    was = {n: geo(bpy.data.objects[n]) for n in (o.name, c.name, ex)}
    trim, last = o["sc_trim"], list(ctx.scene[rm.LAST])
    path = os.path.join(tempfile.mkdtemp(prefix="sc_stress_"), "r.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = F["ctx"] = F["G"]["ctx"] = bpy.context
    update()
    e = {n: float(np.abs(geo(bpy.data.objects[n]) - g).max()) for n, g in was.items()}
    case("Saved and opened again: the same shapes, places, trim and last move", max(e.values()) < 1e-9 and bpy.data.objects["STRESST_r"]["sc_trim"] == trim
         and list(ctx.scene[rm.LAST]) == last, e)
    pick([bpy.data.objects["STRESST_rc"]])
    r = ops.adjust('EXEC_DEFAULT', pairs=json.dumps({"from": [(0, 0, 0)], "to": [(0, 0, 50 * k)]}))
    update()
    d = geo(bpy.data.objects[ex]) - was[ex]
    case("   after that the extrusion still follows its curve", r == {'FINISHED'} and np.abs(d - (0, 0, 50)).max() < 1e-2, np.abs(d - (0, 0, 50)).max())
    clean(before)


BLOCKS = (("moves", t_moves), ("parents", t_parents), ("followers", t_followers), ("wrong", t_wrong_moves), ("layers", t_layers), ("shapes", t_shapes),
          ("places", t_places), ("grooves", t_grooves), ("builtin", t_builtin), ("files", t_files), ("joints", t_joints), ("many", t_many), ("undo", t_undo),
          ("reload", t_reload))
for nm, fn in BLOCKS:
    if ONLY and nm not in ONLY:
        continue
    t0 = time.time()
    try:
        fn()
    except Exception as e:
        import traceback
        case(nm + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
        clean(before)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{nm} {time.time() - t0:.1f} s\n")

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
clean(before)
for c in [c for c in bpy.data.collections if c.name not in before_cols]:
    bpy.data.collections.remove(c)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
