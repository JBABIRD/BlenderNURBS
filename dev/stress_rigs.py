# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the Object Edit rigs and shape tools (Twist Rig, Bend Rig, Conform Rig, Lattice Rig, Transformer Rig, Feature Modifier,
Object Editor, Symmetric Modeling, Symmetry Plane Align) on hard inputs: curves and surfaces of degree 1, 3 and 7, rational, closed,
periodic, trimmed with a hole and with a curve on surface, 0.01 mm and 10 m parts, a turned and unevenly scaled member of a group, a
mirrored object, meshes; wrong picks; values at the ends of the ranges and nan / inf; history, Query Edit, revert / remove / commit,
inputs deleted, save + reload. Plain geometry is measured on the results (no tool's own function is used as the answer). Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_rigs.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_rigs.log or STRESS_LOG;
STRESS_ONLY=twist,bend,... runs some blocks; the blocks do not need each other)."""
import json
import math
import os
import sys
import tempfile
import time
import traceback

import bpy
import numpy as np
from mathutils import Matrix

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx, ops = G["k"], G["pick"], bpy.context, bpy.ops.surfcore
ce, se, st = (sys.modules[M + "." + n] for n in ("curveedit", "surfedit", "surftools"))
hi, rr = sys.modules[M + ".history"], sys.modules[M + ".rigrecord"]
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_rigs.log")
NAN, INF, rad = float("nan"), float("inf"), math.radians


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def guard(name, fn):
    t = time.time()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} start\n")
    try:
        fn()
    except Exception as e:
        case(name + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
    clean()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} {time.time() - t:.1f} s\n")


def clean(keep=()):
    for o in [o for o in bpy.data.objects if o.name not in before and o.name not in keep]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass
    ctx.view_layer.update()


def run(op, **kw):
    """The operator's answer; ("ERROR", text) when it raises (an operator that reports an ERROR raises too: a refusal)."""
    try:
        r = getattr(ops, op)('EXEC_DEFAULT', **kw)
    except RuntimeError as e:
        t = str(e).strip()
        r = ("ERROR", ("Traceback .. " if "Traceback" in t else "") + t[-300:])
    ctx.view_layer.update()
    return r


def crashed(r):
    return isinstance(r, tuple) and "Traceback" in r[1]


# --------------------------------------------------------------------------- fixtures (mm, within about 100 mm of the origin)
w2 = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w2, 1, w2, 1, w2, 1, w2, 1]
K1 = [0.0, 0.0, 1.0, 1.0]
CLOSED = ("rational circle", "periodic curve", "periodic uneven curve", "closed clamped curve", "rational cylinder", "periodic pipe")
TRIM = [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], [[0.4, 0.4], [0.4, 0.6], [0.6, 0.6], [0.6, 0.4]]]


def uniform(pts, deg):
    return sc.curve_from_cvs([tuple(float(c) * k for c in p) for p in pts], deg, "uniform")


def crv(name, c):
    return ce.new_curve(ctx, "STRESSR_" + name, c)


def srf(name, S, loops=None, scale=1.0, at=(0, 0, 0)):
    S = (*S[:6], [tuple((float(c) * scale + a) * k for c, a in zip(p, at)) for p in S[6]], S[7])
    ob = root.create_cage("STRESSR_" + name, S, [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def bent(d=3, z=1.0):
    return G["_sw_plate"](lambda u, v: (100 * u, -37 + 80 * v, z * (10 * math.sin(3 * u) + 6 * v)), d, d, (0.3, 0.6) if d < 7 else (), (0.5,) if d < 7 else ())


def flat(x=(0, 100), y=(-40, 40), z=0.0, d=1):
    n = d + 1
    kn = [0.0] * n + [1.0] * n
    return (d, d, kn, kn, n, n, [(x[0] + (x[1] - x[0]) * i / d, y[0] + (y[1] - y[0]) * j / d, z) for i in range(n) for j in range(n)], None)


def rcyl():
    return (2, 1, RING, K1, 9, 2, [(40 * x, 40 * y, z) for x, y in ROUND for z in (0.0, 100.0)], [a for a in RW for _ in range(2)])


def periodic_pipe():
    S = sc.surface_revolve((1, [0.0, 0.0, 1.0, 1.0], [(50.0, 0, 0), (50.0, 0, 80.0)], None), (0, 0, 0), (0, 0, 1), 270.0, 3, 5)
    du, dv, ku, kv, nu, nv, P, _w = se.surface_close(S, "V", False)
    return (dv, du, kv, ku, nv, nu, [P[i * nv + j] for j in range(nv) for i in range(nu)], None)


def periodic_uneven():
    """Knots, CVs and weights of a periodic cubic with spans 1, 2, 1, 3, 1, 1."""
    d = [1.0, 2.0, 1.0, 3.0, 1.0, 1.0]
    kn = np.r_[0.0, np.cumsum([d[i % 6] for i in range(-3, 9)])]
    P = [(50 * math.cos(t) * k, 40 * math.sin(t) * k, 5 * math.sin(2 * t) * k) for t in np.linspace(0, 2 * math.pi, 7)[:6]]
    return (kn - kn[3]).tolist(), P + P[:3], None


def member():
    grp = bpy.data.objects.new("STRESSR_group", None)
    ctx.collection.objects.link(grp)
    grp["sc_group"] = True
    grp.matrix_world = Matrix.Translation((30 * k, 0, 10 * k)) @ Matrix.Rotation(0.4, 4, "Z")
    ob = srf("member", bent())
    ob.parent = grp
    ob.matrix_world = grp.matrix_world @ Matrix.Rotation(0.2, 4, "X") @ Matrix.Diagonal((1.5, 0.7, 1.2, 1.0))
    ctx.view_layer.update()
    return ob


def mirrored():
    ob = srf("mirrored", bent())
    ob.matrix_world = Matrix.Diagonal((1.0, -1.0, 1.0, 1.0)) @ Matrix.Rotation(0.3, 4, "Z")
    ctx.view_layer.update()
    return ob


MAKE = {
    "degree 1 curve": (lambda: crv("deg1", uniform([(0, 0, 0), (40, 0, 0), (40, 30, 0), (90, 30, 10)], 1)), 100.0),
    "degree 3 curve": (lambda: crv("deg3", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0), (120, 0, 0)], 3)), 120.0),
    "degree 7 curve": (lambda: crv("deg7", uniform([(x * 10, 15 * math.sin(x * 0.8), 0.3 * x) for x in range(10)], 7)), 100.0),
    "rational circle": (lambda: crv("rcirc", (2, RING, [(40 * x * k, 40 * y * k, 0.0) for x, y in ROUND], RW)), 80.0),
    "periodic curve": (lambda: crv("per", ce.close_curve(uniform([(0, 0, 0), (40, -10, 5), (70, 20, 0), (50, 60, 0), (0, 50, 9)], 3))), 80.0),
    "closed clamped curve": (lambda: crv("clo", uniform([(0, 0, 0), (40, -10, 5), (70, 20, 0), (50, 60, 0), (0, 50, 9), (-20, 5, 3), (0, 0, 0)], 3)), 80.0),
    "straight line along X": (lambda: crv("line", uniform([(0, 0, 0), (100, 0, 0)], 1)), 100.0),
    "periodic uneven curve": (lambda: crv("peru", (3, *periodic_uneven())), 100.0),
    "plate": (lambda: srf("plate", bent()), 100.0),
    "degree 7 plate": (lambda: srf("d7", bent(7)), 100.0),
    "degree 1 fold": (lambda: srf("fold", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2,
                                           [(x, y, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (-30, 50)], None)), 100.0),
    "rational cylinder": (lambda: srf("rcyl", rcyl()), 100.0),
    "periodic pipe": (lambda: srf("pipe", periodic_pipe()), 100.0),
    "trimmed": (lambda: srf("trim", flat(), TRIM), 100.0),
    "0.01 mm curve": (lambda: crv("tinyc", uniform([(0, 0, 0), (0.003, 0.002, 0), (0.007, -0.001, 0), (0.01, 0, 0)], 3)), 0.01),
    "0.01 mm plate": (lambda: srf("tinys", bent(), scale=1e-4), 0.01),
    "10 m plate": (lambda: srf("huges", bent(), scale=100.0), 10000.0),
    "turned uneven member": (member, 150.0),
    "mirrored": (mirrored, 100.0),
}


def each(labels=None):
    for lab, (make, size) in MAKE.items():
        if labels is None or lab in labels:
            clean()
            yield lab, make(), size


# --------------------------------------------------------------------------- measuring
def is_curve(o):
    return "sc_curve" in o


def tup(o):
    return ("C", ce.world(o)) if is_curve(o) else ("S", se.sworld(o))


def geo(o):
    """The CVs in world space, mm (a mesh: its vertices)."""
    if is_curve(o):
        return np.array(ce.world(o)[2], dtype=np.float64) / k
    if root.is_surface(o):
        return np.array(se.sworld(o)[6], dtype=np.float64) / k
    Mw = np.array(o.matrix_world)
    V = np.array([v.co[:] for v in o.data.vertices], dtype=np.float64)
    return (V @ Mw[:3, :3].T + Mw[:3, 3]) / k


def pts(T, n=15):
    """Points (mm) at even fractions of the parameter range(s): the same places on a shape that was only refined."""
    kind, S = T
    t = np.linspace(0, 1, n)
    if kind == "C":
        a, b = S[1][S[0]], S[1][len(S[1]) - S[0] - 1]
        return np.array([sc.curve_eval(S, float(a + (b - a) * x), 0)[0] for x in t]) / k
    (a, b), (c, d) = se.domain(S)
    return np.array(sc.surface_eval(S, [(float(a + (b - a) * x), float(c + (d - c) * y)) for x in t for y in t])[0]) / k


def gap(o):
    """How far apart the ends (curves) / the U or V seams (surfaces) are, mm."""
    kind, S = tup(o)
    if kind == "C":
        P = pts((kind, S), 2)
        return float(np.linalg.norm(P[0] - P[1]))
    P = pts((kind, S), 9).reshape(9, 9, 3)
    return min(float(np.abs(P[0] - P[-1]).max()), float(np.abs(P[:, 0] - P[:, -1]).max()))


def disp_err(o, n=30):
    """Largest distance (mm) of the display's points from the object's geometry."""
    dc = root.display_child(o)
    if dc is None or dc.type != 'MESH' or not len(dc.data.vertices):
        return 0.0
    Mw = np.array(dc.matrix_world)
    V = np.array([v.co[:] for v in dc.data.vertices], dtype=np.float64)
    V = (V @ Mw[:3, :3].T + Mw[:3, 3])[np.unique(np.linspace(0, len(V) - 1, n).astype(int))]
    kind, S = tup(o)
    if kind == "C":
        return max(float(np.linalg.norm(np.array(sc.curve_closest(S, tuple(p))[1]) - p)) for p in V) / k
    d = np.array([abs(sc.surface_closest(S, tuple(p))[2]) for p in V]) / k
    far = np.flatnonzero(d > 0.1 * d.max()) if d.max() > 1e-3 * float(np.ptp(V, axis=0).max()) / k else []
    if len(far):                                                       # (a folded surface: the closest point found may be another sheet's)
        m = 201
        (a, b), (c, e) = se.domain(S)
        Q, t = pts((kind, S), m) * k, np.linspace(0, 1, m)
        for i in far:
            r = np.linalg.norm(Q - V[i], axis=1)
            for q in np.argsort(r)[:8]:                                # the nearest places of a grid, each made finer
                x, h, best = np.array([t[q // m], t[q % m]]), 1.0 / (m - 1), r[q]
                for _ in range(8):
                    g = [(min(1.0, max(0.0, x[0] + h * y / 4)), min(1.0, max(0.0, x[1] + h * z / 4))) for y in range(-4, 5) for z in range(-4, 5)]
                    l = np.linalg.norm(np.array(sc.surface_eval(S, [(a + (b - a) * y, c + (e - c) * z) for y, z in g])[0]) - V[i], axis=1)
                    best, x, h = min(best, l.min()), np.array(g[int(l.argmin())]), h / 3
                d[i] = min(d[i], float(best) / k)
    return float(d.max())


def f32(*arrays):
    """What single-precision matrices may be off (mm) at these coordinates."""
    return 5e-7 * max(float(np.abs(np.asarray(a, dtype=np.float64)).max()) for a in arrays)


def off(A, B):
    A, B = np.asarray(A), np.asarray(B)
    return float(np.abs(A - B).max()) if A.shape == B.shape and np.isfinite(A).all() else 1e9


def sound(tag, lab, o, size):
    """Finite, a closed one still closed, the display on the geometry."""
    P = geo(o)
    fin = bool(np.isfinite(P).all())
    g = gap(o) if fin and lab in CLOSED else 0.0
    de = disp_err(o) if fin else 1e9
    case(f"{tag} on {lab}: finite, closed stays closed, display follows", fin and g <= 1e-6 * size + f32(P) and de <= 4e-3 * size + f32(P),
         dict(finite=fin, gap=g, disp=de))
    return fin


def refused(tag, r, obs, was, size=100.0):
    """A refusal: CANCELLED or an error message (no exception inside), nothing changed or left."""
    same = all(o.name in bpy.data.objects and off(geo(o), g) <= 1e-9 * size for o, g in zip(obs, was))
    case(f"{tag}: refused, nothing changed", (r == {'CANCELLED'} or isinstance(r, tuple)) and not crashed(r) and same, (r, same))


def finite_or_refused(tag, r, obs):
    fin = all(o.name in bpy.data.objects and np.isfinite(geo(o)).all() for o in obs)
    case(f"{tag}: refused, or finite geometry", fin and not crashed(r), (r, fin))


def dists(P):
    P = P[np.unique(np.linspace(0, len(P) - 1, 24).astype(int))]
    return np.linalg.norm(P[:, None] - P[None], axis=2)


def turned(P, axis, lo, hi, a0, a1):
    """P turned about the axis through the middle of lo .. hi by an angle growing evenly from a0 to a1 along it."""
    i = "XYZ".index(axis)
    c, out = (lo + hi) / 2, []
    for p in P:
        t = (p[i] - lo[i]) / ((hi[i] - lo[i]) or 1.0)
        R = np.array(Matrix.Rotation(a0 + (a1 - a0) * min(max(t, 0.0), 1.0), 3, axis), dtype=np.float64)
        out.append(c + R @ (p - c))
    return np.array(out)


ONES = dict(min_degree_u=1, min_degree_v=1, min_spans_u=1, min_spans_v=1)


# --------------------------------------------------------------------------- Twist Rig
def t_twist():
    for lab, o, size in each():
        was, P0 = pts(tup(o)), geo(o)
        pick([o])
        r = run("twist_rig", axis="X", start_angle=0.0, end_angle=0.0, axis_curve=False)
        if r != {'FINISHED'}:
            case(f"Twist Rig on {lab}: runs", False, r)
            continue
        case(f"Twist Rig 0 deg on {lab}: the shape stays", off(pts(tup(o)), was) <= 1e-8 * size + f32(P0), (off(pts(tup(o)), was),))
        sound("Twist Rig 0 deg", lab, o, size)
    for lab, o, size in each():
        P0 = geo(o)
        pick([o])
        r = run("twist_rig", axis="Y", start_angle=rad(-20), end_angle=rad(70), handles="none", axis_curve=False, **ONES)
        want = turned(P0, "Y", P0.min(0), P0.max(0), rad(-20), rad(70))
        e = off(geo(o), want)
        case(f"Twist Rig -20 .. 70 deg about Y on {lab}, CVs only: every CV turned by its share", r == {'FINISHED'} and e <= 2e-7 * size + f32(P0), (r, e))
        sound("Twist Rig CVs only", lab, o, size)
    for lab, o, size in each():                                        # about a straight axis curve and back
        P0 = geo(o)
        ax = crv("axis", uniform([(-20 * size / 100, 3 * size / 100, 0), (130 * size / 100, 3 * size / 100, 0)], 1))
        for a in (50, -50):
            pick([o, ax])
            r = run("twist_rig", start_angle=rad(10 * a / 50), end_angle=rad(a), handles="none", **ONES)
        e = off(geo(o), P0)
        case(f"Twist Rig on {lab} about an axis curve by a, then by -a: back", r == {'FINISHED'} and e <= 1e-6 * size + 4 * f32(P0), (r, e))
    for lab, o, size in each():                                        # defaults: the ends' corners exact, the refit near the exact map
        P0, was = geo(o), pts(tup(o), 9)
        S = tup(o)[1]
        rational = (S[3] if is_curve(o) else S[7]) is not None
        pick([o])
        r = run("twist_rig", axis="X", start_angle=0.0, end_angle=rad(45), handles="none", axis_curve=False)
        want = turned(was, "X", P0.min(0), P0.max(0), 0.0, rad(45))
        e = off(pts(tup(o), 9), want)
        lim = 1e9 if rational or lab in CLOSED else 1e-2 * size
        case(f"Twist Rig 45 deg on {lab}, defaults: within 1 % of the exact map (rational / periodic: CVs mapped, only finite)",
             r == {'FINISHED'} and e <= lim and np.isfinite(geo(o)).all(), (r, e))
        sound("Twist Rig 45 deg", lab, o, size)


def t_twist_wrong():
    o = MAKE["plate"][0]()
    P0 = geo(o)
    pick([])
    refused("Twist Rig with nothing picked", run("twist_rig"), [o], [P0])
    em = bpy.data.objects.new("STRESSR_empty", None)
    ctx.collection.objects.link(em)
    pick([em])
    refused("Twist Rig on an empty", run("twist_rig"), [o], [P0])
    for h in ("0.5", "x:3", "nan:30", "0.5:nan", "0.5:inf", "-inf:4", "1.5:20", "0.5:", ":", "0.5:1e400"):
        pick([o])
        refused(f"Twist Rig handles {h!r}", run("twist_rig", handles=h, axis_curve=False), [o], [P0])
    for a in (NAN, INF, -INF):
        pick([o])
        refused(f"Twist Rig End Angle {a}", run("twist_rig", end_angle=a, axis_curve=False), [o], [P0])
        pick([o])
        refused(f"Twist Rig Start Angle {a}", run("twist_rig", start_angle=a, axis_curve=False), [o], [P0])
    for h in ("0:10", "1:10", "0:10,0:20,1:5", "0.5:20,0.5:20", "0.5:20 0.5000000001:90", "0.2:0;0.4:0;0.6:90"):
        clean()
        o = MAKE["plate"][0]()
        pick([o])
        r = run("twist_rig", handles=h, axis_curve=False)
        case(f"Twist Rig handles {h!r}: finite, no larger than a turn allows", r == {'FINISHED'} and np.isfinite(geo(o)).all()
             and np.abs(geo(o)).max() < 300, (r, float(np.abs(geo(o)).max())))
    for name, c in (("no length", [(10, 0, 0)] * 4), ("half without length", [(0, 0, 0), (0, 0, 0), (0, 0, 0), (100, 0, 0)])):
        clean()
        o = MAKE["plate"][0]()
        P0 = geo(o)
        ax = crv("ax0", uniform(c, 3))
        pick([o, ax])
        r = run("twist_rig", end_angle=rad(30))
        if name == "no length":
            refused("Twist Rig about an axis curve of no length", r, [o], [P0])
        else:
            finite_or_refused(f"Twist Rig about an axis curve {name}", r, [o])
    for lab in CLOSED[:4]:                                              # closed axis curves
        clean()
        o, ax = MAKE["plate"][0](), MAKE[lab][0]()
        pick([o, ax])
        finite_or_refused(f"Twist Rig about a {lab}", run("twist_rig", end_angle=rad(30)), [o])
    clean()
    o = MAKE["plate"][0]()                                              # minimums at the ends of their ranges
    pick([o])
    r = run("twist_rig", end_angle=rad(720), min_degree_u=9, min_degree_v=9, min_spans_u=64, min_spans_v=1, axis_curve=False)
    case("Twist Rig 720 deg, degree 9, 64 spans: finite", r == {'FINISHED'} and np.isfinite(geo(o)).all(), r)


# --------------------------------------------------------------------------- Bend Rig
def t_bend():
    for lab, o, size in each():                                        # onto a straight curve: a rigid motion
        P0 = geo(o)
        s = size / 100
        ln = crv("bend", uniform([(0, 0, 0), (60 * s, 30 * s, 50 * s), (120 * s, 60 * s, 100 * s)], 2))
        D0 = dists(P0)
        pick([o, ln])
        r = run("bend_rig", slide=50 * s * k, **ONES)
        e = off(dists(geo(o)), D0)
        case(f"Bend Rig of {lab} onto a straight curve: a rigid motion (CV distances kept)", r == {'FINISHED'} and e <= 1e-6 * size + 4 * f32(P0), (r, e))
        mid = np.array([60.0, 30.0, 50.0]) * s
        mid = mid / np.linalg.norm(mid) * 50 * s                       # the box's middle goes to the curve's point at Slide
        c0 = (P0.min(0) + P0.max(0)) / 2
        i = int(np.argmin(np.abs(P0[:, 0] - c0[0])))
        want = np.linalg.norm(P0[i] - c0)
        case(f"Bend Rig of {lab}: the box's middle at Slide", abs(np.linalg.norm(geo(o)[i] - mid) - want) <= 1e-5 * size + 4 * f32(P0),
             (float(np.linalg.norm(geo(o)[i] - mid)), float(want)))
        sound("Bend Rig straight", lab, o, size)
    R = 80.0
    for lab, o, size in each():                                        # onto a circle in X-Y: distances from its axis
        P0, s = geo(o), size / 100
        c0 = (P0.min(0) + P0.max(0)) / 2
        arc = crv("bend", (2, RING, [(R * s * x * k, R * s * y * k, 0.0) for x, y in ROUND], RW))
        pick([o, arc])
        r = run("bend_rig", slide=200 * s * k, **ONES)
        P = geo(o)
        # across: (a, b) = (y, z) from the middle; first along the binormal (+Z of the circle), second against the normal (outward)
        on = np.abs(P0[:, 0] - c0[0]) < 190 * s
        e = max(float(np.abs(P[on, 2] - (P0[on, 1] - c0[1])).max()), float(np.abs(np.hypot(P[on, 0], P[on, 1]) - (R * s + P0[on, 2] - c0[2])).max()))
        case(f"Bend Rig of {lab} onto a circle R 80: heights and radii of the CVs as across the axis", r == {'FINISHED'} and e <= 2e-5 * size + 4 * f32(P0),
             (r, e))
        sound("Bend Rig circle", lab, o, size)
    for lab, o, size in each(("plate", "trimmed", "degree 1 fold", "0.01 mm plate", "rational cylinder", "periodic pipe", "mirrored")):
        for bl in ("degree 1 curve", "degree 7 curve", "periodic curve", "closed clamped curve", "0.01 mm curve"):
            b = MAKE[bl][0]()
            g = [o, b]
            pick(g)
            r = run("bend_rig", fit_length=True, rotate=rad(30), scale=0.5, scale_width=1.5)
            finite_or_refused(f"Bend Rig of {lab} along a {bl}, Fit Length", r, [o])
            sound(f"Bend Rig along a {bl}", lab, o, max(size, 100.0))


def t_bend_wrong():
    o, b = MAKE["plate"][0](), MAKE["degree 3 curve"][0]()
    P0, B0 = geo(o), geo(b)
    for tag, obs in (("nothing picked", []), ("only the surface", [o]), ("only the curve", [b])):
        pick(obs)
        refused(f"Bend Rig with {tag}", run("bend_rig"), [o, b], [P0, B0])
    for n in ("slide", "rotate", "scale", "scale_width"):
        for v in (NAN, INF):
            pick([o, b])
            refused(f"Bend Rig {n} {v}", run("bend_rig", **{n: v}), [o, b], [P0, B0])
    z = crv("point", uniform([(10, 0, 0)] * 4, 3))
    pick([o, z])
    refused("Bend Rig along a curve of no length", run("bend_rig"), [o], [P0])
    for n, v in (("slide", 1e4 * k), ("slide", -1e4 * k), ("scale", 1e-3), ("scale_width", 1e-3), ("scale", 0.0)):
        clean()
        o, b = MAKE["plate"][0](), MAKE["degree 3 curve"][0]()
        pick([o, b])
        finite_or_refused(f"Bend Rig {n} {v}", run("bend_rig", **{n: v}), [o])
    clean()                                                            # a sequence of tangent curves is one path
    o = srf("strip", flat((0, 100), (-10, 10)))
    c1 = crv("s1", uniform([(0, 0, 0), (50, 0, 0)], 1))
    c2 = crv("s2", uniform([(50, 0, 0), (100, 0, 0), (100, 50, 0)], 2))
    o2 = srf("strip2", flat((0, 100), (-10, 10)))
    whole = ce.new_curve(ctx, "STRESSR_whole", sc.curve_join(ce.world(c1), ce.world(c2))[0])
    pick([o2, whole])
    run("bend_rig", slide=50 * k)
    bpy.data.objects.remove(whole)
    pick([o, c1])
    r = run("bend_rig", slide=50 * k, sequence=True)
    case("Bend Rig along a sequence of two tangent curves: as along the curves joined", r == {'FINISHED'} and off(geo(o), geo(o2)) < 1e-5, (r, off(geo(o), geo(o2))))


# --------------------------------------------------------------------------- Conform Rig
def t_conform():
    made = lambda n0: [o for o in bpy.data.objects if o.name not in n0 and not o.get("sc_display")]
    for lab, o, size in each():                                        # onto a flat destination: a rigid motion, heights kept
        P0, s = geo(o), size / 100
        dest = srf("dest", flat((0, 800), (-200, 200), 7.0, 3), scale=s, at=(0, 0, 0))
        n0 = {q.name for q in bpy.data.objects}
        pick([o, dest])
        r = run("conform_rig", parallel=0.0, curves_on_surface=True, **ONES)
        new = made(n0)
        if r != {'FINISHED'} or len(new) != 1:
            case(f"Conform Rig of {lab}: one copy", False, (r, [q.name for q in new]))
            continue
        P = geo(new[0])
        e = off(dists(P), dists(P0))
        h = off(P[:, 2] - 7.0 * s, P0[:, 2] - P0[:, 2].min())
        case(f"Conform Rig of {lab} onto a flat destination: a rigid motion, heights kept, the target stays",
             e <= 2e-5 * size + 4 * f32(P0) and h <= 1e-5 * size + 4 * f32(P0) and off(geo(o), P0) == 0, (e, h))
        sound("Conform Rig flat", lab, new[0], size)
    for dl in ("rational cylinder", "periodic pipe", "degree 1 fold", "trimmed", "turned uneven member", "mirrored", "degree 7 plate"):
        clean()
        dest = MAKE[dl][0]()
        o = srf("stamp", flat((-10, 10), (-6, 6), 0.0, 3))
        n0 = {q.name for q in bpy.data.objects}
        pick([o, dest])
        r = run("conform_rig", parallel=0.0, elevate=2.0 * k)
        new = made(n0)
        d = [abs(sc.surface_closest(se.sworld(dest), tuple(p * k))[2]) / k for p in pts(tup(new[0]), 7)] if r == {'FINISHED'} and new else [1e9]
        lim = 2.0 if dl == "degree 1 fold" else 0.12                    # (its crease: the normal jumps there)
        case(f"Conform Rig of a stamp onto a {dl}, Elevate 2: 2 mm above it all over", max(abs(x - 2.0) for x in d) < lim, (r, min(d), max(d)))


def t_conform_wrong():
    o, dest = srf("stamp", flat((-10, 10), (-6, 6), 0.0, 3)), srf("dest", bent())
    c = MAKE["degree 3 curve"][0]()
    P0, D0 = geo(o), geo(dest)
    n0 = {q.name for q in bpy.data.objects}
    left = lambda: sorted({q.name for q in bpy.data.objects} - n0)
    for tag, obs in (("nothing picked", []), ("one surface", [o]), ("a curve as destination", [o, c])):
        pick(obs)
        refused(f"Conform Rig with {tag}", run("conform_rig"), [o, dest], [P0, D0])
    for n in ("contact_u", "rotate", "scale", "scale_surface", "scale_thickness", "elevate", "parallel"):
        for v in (NAN, INF):
            pick([o, dest])
            r = run("conform_rig", **{n: v})
            bad = [q for q in left() if "surface" not in q and not np.isfinite(geo(bpy.data.objects[q])).all()]
            case(f"Conform Rig {n} {v}: refused with nothing left behind, or finite", not bad and not crashed(r) and (r == {'FINISHED'} or not left()), (r, left()))
            clean(n0)
    for n in ("contact_point", "contact_turn"):
        pick([o, dest])
        r = run("conform_rig", **{n: (0.0, NAN, 0.0)})
        case(f"Conform Rig {n} nan: refused, nothing left behind", r != {'FINISHED'} and not crashed(r) and not left(), (r, left()))
        clean(n0)
    z = srf("noarea", (1, 1, K1, K1, 2, 2, [(0, 0, 0), (10, 0, 0), (0, 0, 0), (10, 0, 0)], None))
    n0 = {q.name for q in bpy.data.objects}
    pick([o, z])
    r = run("conform_rig")
    case("Conform Rig onto a surface without area: refused, nothing left behind", r != {'FINISHED'} and not crashed(r) and not left(), (r, left()))
    pick([o, dest])                                                    # targets themselves (Keep Originals off), then far beyond the edge
    r = run("conform_rig", keep_originals=False, contact_u=1.0, contact_v=0.0)
    case("Conform Rig at the destination's corner, Keep Originals off: the target itself moved, finite", r == {'FINISHED'} and not left()
         and np.isfinite(geo(o)).all() and off(geo(o), P0) > 1, (r, left()))


# --------------------------------------------------------------------------- Lattice Rig
def lattice(targets, **kw):
    pick(targets)
    r = run("lattice_rig", **kw)
    return r, ctx.view_layer.objects.active


def set_points(lat, W):
    """The lattice points (mm, world) as moved in Edit Mode."""
    Mi = np.linalg.inv(np.array(lat.matrix_world, dtype=np.float64))
    L = np.asarray(W) * k @ Mi[:3, :3].T + Mi[:3, 3]
    lat.data.vertices.foreach_set("co", L.astype(np.float32).ravel())
    lat.data.update()
    ctx.view_layer.update()


def t_lattice():
    A = np.array([[1.1, 0.2, 0.0], [-0.1, 0.9, 0.15], [0.05, 0.0, 1.2]])
    for lab, o, size in each():
        P0, was = geo(o), pts(tup(o))
        S0 = tup(o)
        r, lat = lattice([o])
        r2 = run("lattice_split", direction="U", position=0.3)
        r3 = run("lattice_engage")
        if not (r == r2 == r3 == {'FINISHED'}):
            case(f"Lattice Rig on {lab}: made, split, engaged", False, (r, r2, r3))
            continue
        case(f"Lattice Rig on {lab}: engaged, nothing moved: the shape stays", off(pts(tup(o)), was) <= 1e-8 * size + f32(P0), off(pts(tup(o)), was))
        V = geo(lat)
        c = np.array([3.0, -2.0, 5.0]) * size / 100
        set_points(lat, V @ A.T + c)
        e = off(pts(tup(o)), was @ A.T + c)
        case(f"Lattice Rig on {lab}: every lattice point through an affine map: the target through the same map", e <= 2e-5 * size + 8 * f32(P0), e)
        sound("Lattice Rig affine", lab, o, size)
        set_points(lat, V)
        e = off(pts(tup(o)), was)
        case(f"Lattice Rig on {lab}: the points put back: the shape back", e <= 1e-6 * size + 8 * f32(P0), e)
        W = V.copy()
        W[-1] += np.array([10, 20, 30]) * size / 100
        set_points(lat, W)
        sound("Lattice Rig corner moved", lab, o, size)
        r = run("lattice_revert")
        S1 = tup(o)
        case(f"Lattice Rig on {lab}, Revert: the CVs, degree and knots from before", r == {'FINISHED'} and off(geo(o), P0) <= 1e-9 * size + f32(P0)
             and list(S1[1][1 if is_curve(o) else 2]) == list(S0[1][1 if is_curve(o) else 2]) and not [q for q in bpy.data.objects if "sc_lattice" in q],
             (r, off(geo(o), P0)))


def t_lattice_wrong():
    o = MAKE["plate"][0]()
    P0 = geo(o)
    for op in ("lattice_engage", "lattice_split", "lattice_delete_edge", "lattice_center_pivot", "lattice_clear", "lattice_revert", "lattice_commit",
               "lattice_go"):
        pick([o])
        refused(f"{op} without a lattice", run(op), [o], [P0])
    pick([])
    refused("Lattice Rig with nothing picked", run("lattice_rig"), [o], [P0])
    _r, lat = lattice([o])
    L0 = geo(lat)
    for v in (0.0, 1.0, NAN, INF, -INF):
        r = run("lattice_split", position=v)
        case(f"Split Lattice Edge at {v}: no belt there, the lattice as before", r != {'FINISHED'} and not crashed(r) and off(geo(lat), L0) == 0, r)
    r = run("lattice_delete_edge")
    case("Delete Lattice Edge without a belt: refused", r == {'CANCELLED'} and off(geo(lat), L0) == 0, r)
    for q in (0.5, 0.25, 0.75):
        run("lattice_split", direction="V", position=q)
    d = json.loads(lat["sc_lattice"])["dims"]
    for q in range(3):
        run("lattice_delete_edge", direction="V", position=0.5)
    case("Three belts across V, deleted again: the box as before", d == [2, 5, 2] and off(geo(lat), L0) < 1e-4, (d, off(geo(lat), L0)))
    run("lattice_engage")
    r = run("lattice_split"), run("lattice_delete_edge")
    case("Split / Delete Lattice Edge while engaged: refused", r == ({'CANCELLED'}, {'CANCELLED'}), r)
    # a lattice moved as an object takes its targets along; a target deleted; commit
    lat.location.z += 12 * k
    ctx.view_layer.update()
    e = off(geo(o)[[0, -1]], P0[[0, -1]] + [0, 0, 12])
    case("Lattice Rig: the lattice object moved 12 mm: the target with it", e < 1e-4, e)
    o2 = MAKE["degree 3 curve"][0]()
    P2 = geo(o2)
    run("lattice_revert")
    _r, lat = lattice([o, o2])
    run("lattice_engage")
    bpy.data.objects.remove(o)
    ctx.view_layer.update()
    V = geo(lat)
    set_points(lat, V + [0, 0, 5])
    e = off(geo(o2)[[0, -1]], P2[[0, -1]] + [0, 0, 5])
    r = run("lattice_commit")
    case("Lattice Rig: one target deleted: the other follows, Commit keeps it", e < 1e-4 and r == {'FINISHED'} and off(geo(o2)[[0, -1]], P2[[0, -1]] + [0, 0, 5]) < 1e-4,
         (e, r))
    # a flat, a straight and a point-like target: the box has a volume
    for lab in ("trimmed", "straight line along X"):
        clean()
        t = MAKE[lab][0]()
        g = geo(t)
        _r, lat = lattice([t])
        V = geo(lat)
        run("lattice_engage")
        set_points(lat, V + [1, 2, 3])
        case(f"Lattice Rig round a {lab}: the lattice has a volume, the target follows", float(np.ptp(V, axis=0).min()) > 0.1 and off(geo(t)[[0, -1]], g[[0, -1]] + [1, 2, 3]) < 1e-4,
             (np.ptp(V, axis=0).tolist(), geo(t)[[0, -1]].tolist()))
    # Auto Update off, Go; Mesh Output of a trimmed plate
    clean()
    t = MAKE["trimmed"][0]()
    g = geo(t)
    _r, lat = lattice([t])
    run("lattice_engage")
    ctx.scene.surfcore_lattice_auto_update = False
    try:
        V = geo(lat)
        set_points(lat, V + [0, 0, 9])
        still = off(geo(t)[[0, -1]], g[[0, -1]])
        run("lattice_go")
        gone = off(geo(t)[[0, -1]], g[[0, -1]] + [0, 0, 9])
        ctx.scene.surfcore_lattice_mesh_output = True
        n = t.name
        r = run("lattice_commit")
        m = bpy.data.objects.get(n)
        case("Lattice Rig: Auto Update off waits for Go; Commit with Mesh Output gives a mesh at the target's place", still < 1e-6 and gone < 1e-4
             and r == {'FINISHED'} and m is not None and not root.is_surface(m) and abs(geo(m)[:, 2].mean() - 9) < 1e-3, (still, gone, r))
    finally:
        ctx.scene.surfcore_lattice_auto_update, ctx.scene.surfcore_lattice_mesh_output = True, False


# --------------------------------------------------------------------------- Transformer Rig
def shift(o, v):
    """The object moved by v (mm) as the Move tool does."""
    o.matrix_world = Matrix.Translation([float(x) * k for x in v]) @ o.matrix_world
    ctx.view_layer.update()


def the_rig():
    return [o for o in bpy.data.objects if "sc_transformer" in o][-1]


def mesh_box(name="mesh"):
    me = bpy.data.meshes.new("STRESSR_" + name)
    me.from_pydata([(x * k, y * k, z * k) for x in (0, 100) for y in (-40, 40) for z in (0, 20)], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1)])
    mo = bpy.data.objects.new("STRESSR_" + name, me)
    ctx.collection.objects.link(mo)
    mo.matrix_world = Matrix.Rotation(0.2, 4, "Z") @ Matrix.Diagonal((1.2, 0.8, 1.0, 1.0))
    ctx.view_layer.update()
    return mo


def t_transformer():
    todo = [(lab, make, size) for lab, (make, size) in MAKE.items()] + [("mesh", mesh_box, 100.0)]
    for lab, make, size in todo:
        clean()
        o = make()
        mesh = lab == "mesh"
        s = size / 100
        P0 = geo(o)
        shape = (lambda: geo(o)) if mesh else (lambda: pts(tup(o)))
        was = shape()
        lo, hi_ = was.min(0), was.max(0)
        mid = (lo + hi_) / 2
        mod = crv("mod", uniform([mid + np.array(q) * s for q in ((-20, 0, 0), (0, 4, 0), (20, 0, 0))], 2))
        con = crv("con", uniform([(lo[0] - 5 * s, y, mid[2]) for y in (lo[1] - s, hi_[1] + s)], 1))
        pick([o])
        r = [run("transformer_rig")]
        rig = the_rig()
        for ob, op in ((mod, "free_modifier"), (con, "constraint")):
            pick([ob])
            r.append(run("transformer_rig_" + op))
        ctx.view_layer.objects.active = rig
        r.append(run("transformer_rig_go"))
        if r != [{'FINISHED'}] * 4:
            case(f"Transformer Rig on {lab}: made with a modifier and a constraint", False, r)
            continue
        e = off(shape(), was)
        case(f"Transformer Rig on {lab}: no modifier moved: the shape stays", e <= 1e-7 * size + 2 * f32(P0), e)
        shift(mod, (0, 0, 10 * s))
        ctx.view_layer.objects.active = rig
        run("transformer_rig_go")
        up = shape() - was
        case(f"Transformer Rig on {lab}: the modifier 10 up: the target rises, no further than six times that", np.isfinite(up).all() and up[:, 2].max() > 0.4 * s
             and np.abs(up).max() < 60 * s,       # (r^3 kernels without a linear part, as Alias: a line's far end swings to -42)
             (float(up[:, 2].max()), float(np.abs(up).max())))
        if not mesh:
            sound("Transformer Rig", lab, o, size)
        shift(mod, (0, 0, -10 * s))
        ctx.view_layer.objects.active = rig
        run("transformer_rig_go")
        e = off(shape(), was)
        case(f"Transformer Rig on {lab}: the modifier put back: the shape back", e <= 1e-6 * size + 4 * f32(P0), e)
        shift(mod, (5 * s, 0, 10 * s))                                  # a rigid target keeps its shape
        pick([o])
        run("transformer_rig_rigid")
        ctx.view_layer.objects.active = rig
        run("transformer_rig_go")
        e, m = off(dists(geo(o)), dists(P0)), off(geo(o), P0)
        case(f"Transformer Rig on {lab} as rigid target: CV distances kept, it moved", e <= 1e-6 * size + 4 * f32(P0) and 0.01 * s < m < 40 * s, (e, m))
        ctx.view_layer.objects.active = rig
        r = run("transformer_rig_revert")
        case(f"Transformer Rig on {lab}, Revert: CVs as before, the rig gone", r == {'FINISHED'} and off(geo(o), P0) <= 1e-9 * size + f32(P0)
             and not [q for q in bpy.data.objects if "sc_transformer" in q], (r, off(geo(o), P0)))


def t_transformer_wrong():
    o = MAKE["plate"][0]()
    a, b = MAKE["degree 3 curve"][0](), MAKE["degree 7 curve"][0]()
    P0 = geo(o)
    for op in ("flexible", "rigid", "free_modifier", "predefined_modifier", "constraint", "clamper", "remove", "go", "revert", "commit"):
        pick([o])
        refused(f"transformer_rig_{op} without a rig", run("transformer_rig_" + op), [o], [P0])
    pick([])
    refused("Transformer Rig with nothing picked", run("transformer_rig"), [o], [P0])
    pick([o])
    run("transformer_rig")
    rig = the_rig()
    d = lambda: json.loads(rig["sc_transformer"])

    def refuse(tag, op, obs):
        was = rig["sc_transformer"]
        pick(obs)
        ctx.view_layer.objects.active = obs[-1] if obs else rig
        r = run("transformer_rig_" + op)
        case(f"{tag}: refused, the rig as before", r == {'CANCELLED'} and rig["sc_transformer"] == was, r)
    refuse("Add Free Modifiers: a target", "free_modifier", [o])
    refuse("Add Constraints: a target", "constraint", [o])
    refuse("Add Flexible Targets: one that is in already", "flexible", [o])
    refuse("Add Predefined Modifiers: one curve", "predefined_modifier", [a])
    q = srf("q", flat())
    refuse("Add Predefined Modifiers: a curve and a surface", "predefined_modifier", [a, q])
    refuse("Add Clampers before constraints", "clamper", [a])
    refuse("Remove From Rig: nothing of the rig", "remove", [a])
    m = mesh_box("m2")
    refuse("Add Free Modifiers: a mesh", "free_modifier", [m])
    # one modifier, moved; then the modifier deleted: back to the shape before; a constraint on the modifier: a contradiction, finite
    was = pts(tup(o))
    mod = crv("mod", uniform([(30, 0, 0), (50, 4, 0), (70, 0, 0)], 2))
    pick([mod])
    run("transformer_rig_free_modifier")
    shift(mod, (0, 0, 10))
    ctx.view_layer.objects.active = rig
    run("transformer_rig_go")
    case("Transformer Rig: raised by its modifier", off(pts(tup(o)), was) > 3, (off(pts(tup(o)), was), d()["free"].keys(), sys.modules[M + ".transformerrig"]._stats))
    con = crv("con", uniform([(30, 0, 0), (50, 4, 0), (70, 0, 0)], 2))
    pick([con])
    run("transformer_rig_constraint")
    ctx.view_layer.objects.active = rig
    r = run("transformer_rig_go")
    finite_or_refused("Transformer Rig: a constraint where the modifier was", r, [o])
    bpy.data.objects.remove(mod)
    ctx.view_layer.objects.active = rig
    r = run("transformer_rig_go")
    case("Transformer Rig: its modifier deleted: Go gives the shape before the rig", r == {'FINISHED'} and off(pts(tup(o)), was) < 1e-4, (r, off(pts(tup(o)), was)))
    bpy.data.objects.remove(o)
    ctx.view_layer.objects.active = rig
    r = run("transformer_rig_go"), run("transformer_rig_commit")
    case("Transformer Rig: its target deleted: Go and Commit still run", r == ({'FINISHED'}, {'FINISHED'}), r)
    # Remove From Rig, Adaptive, a trimmed target shrunk
    clean()
    o = MAKE["trimmed"][0]()
    P0, tr0 = geo(o), o["sc_trim"]
    mod = crv("mod", uniform([(30, 0, 0), (50, 4, 0), (70, 0, 0)], 2))
    pick([o])
    run("transformer_rig", fitting_objective="ADAPTIVE", fitting_effort="LOW")
    rig = the_rig()
    pick([mod])
    run("transformer_rig_free_modifier")
    shift(mod, (0, 0, 10))
    ctx.view_layer.objects.active = rig
    r = run("transformer_rig_go")
    S = se.sworld(o)
    case("Transformer Rig, Accurate, on a trimmed plate: raised, its trim kept", r == {'FINISHED'} and geo(o)[:, 2].max() > 3 and o["sc_trim"] == tr0
         and se.domain(S) == ((0.0, 1.0), (0.0, 1.0)), (r, se.domain(S), S[4], S[5]))
    pick([o])
    r = run("transformer_rig_remove")
    case("Remove From Rig: the target's CVs from before", r == {'FINISHED'} and off(geo(o), P0) < 1e-6, (r, off(geo(o), P0)))


# --------------------------------------------------------------------------- Feature Modifier
def feature(srcs, ref, tgts, **kw):
    n0 = {o.name for o in bpy.data.objects}
    pick(srcs)
    r = run("feature_modifier", source_reference=ref if isinstance(ref, str) else ref.name, targets=json.dumps([t.name for t in tgts]), **kw)
    return r, [o for o in bpy.data.objects if o.name not in n0 and not o.get("sc_display")]


def t_feature():
    MV = np.array(Matrix.Rotation(0.5, 3, "X") @ Matrix.Rotation(-0.7, 3, "Z"), dtype=np.float64)
    for lab, o, size in each():
        s = size / 100
        P0, was = geo(o), pts(tup(o))
        R = bent(3, 0.3)
        big = lambda P: [((p[0] * 3 - 120) * s, (p[1] * 3 - 20) * s, (p[2] - 30) * s) for p in P]
        ref = srf("ref", (*R[:6], big(R[6]), None))
        T = np.array(big(R[6])) @ MV.T + np.array([500, 100, 50]) * s
        tgt = srf("tgt", (*R[:6], [tuple(p) for p in T], None))
        for mode in (False, True):
            r, new = feature([o], ref, [tgt], cv_mode=mode)
            if r != {'FINISHED'} or len(new) != 1:
                case(f"Feature Modifier of {lab}: one copy (CV Mode {mode})", False, (r, [q.name for q in new]))
                continue
            e = off(pts(tup(new[0])), was @ MV.T + np.array([500, 100, 50]) * s)
            # the target is the reference moved: the copy is the source moved alike
            case(f"Feature Modifier of {lab} onto the reference moved and turned (CV Mode {mode}): the source moved alike", e <= 1e-5 * size + 8 * f32(P0, T), e)
            sound("Feature Modifier", lab, new[0], size)
        case(f"Feature Modifier of {lab}: the source stays", off(geo(o), P0) == 0, off(geo(o), P0))
    # uv and distance measured on other references
    for rl in ("rational cylinder", "periodic pipe", "degree 1 fold", "turned uneven member", "mirrored", "plate"):
        clean()
        ref = srf("ref", flat((0, 100), (0, 60), 0, 3))
        tgt = MAKE[rl][0]()
        kn = [0.0] * 4 + [i / 8 for i in range(1, 8)] + [1.0] * 4       # (8 spans each way: the fit can follow the target)
        gr = [sum(kn[i + 1:i + 4]) / 3 for i in range(11)]
        patch = srf("patch", (3, 3, kn, kn, 11, 11, [(40 + 20 * a, 20 + 20 * b, 3.0) for a in gr for b in gr], None))
        r, new = feature([patch], ref, [tgt])
        S = se.sworld(tgt)
        (a, b), (c, d) = se.domain(S)
        bad = 1e9
        if r == {'FINISHED'} and len(new) == 1:
            Q, bad = pts(tup(new[0]), 5), 0.0
            for i in range(5):
                for j in range(5):
                    u, v = 0.4 + 0.2 * i / 4, (20 + 20 * j / 4) / 60
                    P, N = sc.surface_eval(S, [(a + (b - a) * u, c + (d - c) * v)])
                    n = np.array(N[0]) / np.linalg.norm(N[0])
                    want = np.array(P[0]) / k + 3 * n
                    bad = max(bad, float(np.linalg.norm(Q[i * 5 + j] - want)))
        case(f"Feature Modifier onto a {rl}: the copy at the source's (u, v), 3 mm above", bad < (3.0 if rl == "degree 1 fold" else 0.05), (r, bad))


def t_feature_wrong():
    ref, tgt = srf("ref", flat((0, 100), (0, 60), 0, 3)), srf("tgt", flat((0, 200), (100, 160), 0, 3))
    o, c = srf("patch", flat((40, 60), (20, 40), 3.0, 3)), crv("line", uniform([(30, 30, 0), (70, 30, 0)], 1))
    tr = srf("trimref", flat(), TRIM)
    all_ = lambda: {q.name for q in bpy.data.objects}

    def refuse(tag, srcs, rf, tg, **kw):
        n0 = all_()
        was = [geo(x) for x in (o, ref, tgt)]
        r, new = feature(srcs, rf, tg, **kw)
        case(f"Feature Modifier {tag}: refused, nothing made", (r == {'CANCELLED'} or isinstance(r, tuple)) and not crashed(r) and all_() == n0
             and all(off(geo(x), g) == 0 for x, g in zip((o, ref, tgt), was)), (r, sorted(all_() - n0)))
        clean(n0)
    refuse("without a source", [], ref, [tgt])
    refuse("without a target", [o], ref, [])
    refuse("with a missing reference", [o], "no such object", [tgt])
    refuse("with a curve reference and a surface target", [o], c, [tgt])
    refuse("with a trimmed reference", [o], tr, [tgt])
    refuse("with the reference as its only source", [ref], ref, [tgt])
    refuse("with a missing picked vector", [o], ref, [tgt], vector="PICKED")
    for n in ("scale_u", "scale_v", "slide_u", "slide_v"):
        for v in (NAN, INF):
            n0 = all_()
            r, new = feature([o, c], ref, [tgt], **{n: v})
            bad = [q.name for q in new if not np.isfinite(geo(q)).all()]
            case(f"Feature Modifier {n} {v}: refused, or finite copies", not bad and not crashed(r), (r, bad))
            clean(n0)
    n0 = all_()
    r, new = feature([o], ref, [tgt], vector="MANIP", sc_manip=(NAN, 0.0, 1.0))
    case("Feature Modifier along a nan vector: refused, or finite", not crashed(r) and all(np.isfinite(geo(q)).all() for q in new), r)
    clean(n0)
    r, new = feature([o], ref, [tgt], vector="X")                      # the direction lies in the reference's plane
    case("Feature Modifier along X in the reference's own plane: refused, or finite", not crashed(r) and all(np.isfinite(geo(q)).all() for q in new), r)
    clean(n0)
    # history: source, reference and target changed; the copy again as made new
    r, new = feature([o, c], ref, [tgt], keep_ratio=True, slide_u=0.4)
    names = [q.name for q in new]
    for tag, x, v in (("source", o, (5, 3, 1)), ("reference", ref, (-4, 2, 0)), ("target", tgt, (0, 0, 20))):
        shift(x, v)
        n1 = all_()
        _r, twin = feature([o, c], ref, [tgt], keep_ratio=True, slide_u=0.4)
        e = [off(geo(bpy.data.objects[a]), geo(q)) for a, q in zip(names, twin)]
        case(f"Feature Modifier history: the {tag} moved: the copies as made new", max(e) < 1e-4, e)
        clean(n1)
    was = [geo(bpy.data.objects[n]) for n in names]
    bpy.data.objects.remove(ref)
    shift(tgt, (0, 0, 5))
    case("Feature Modifier history: the reference deleted: the copies stay, no error", all(off(geo(bpy.data.objects[n]), g) < 1e-6 for n, g in zip(names, was)))


# --------------------------------------------------------------------------- Object Editor
def deriv(T, u, v=0.5):
    """Point and unit tangent (curves) / normal (surfaces) at a fraction of the range, mm."""
    kind, S = T
    if kind == "C":
        a, b = S[1][S[0]], S[1][len(S[1]) - S[0] - 1]
        p, d = (np.array(x) for x in sc.curve_eval(S, float(a + (b - a) * u), 1)[:2])
        return p / k, d / max(np.linalg.norm(d), 1e-300)
    (a, b), (c, d) = se.domain(S)
    D = sc.surface_derivs(S, float(a + (b - a) * u), float(c + (d - c) * v), 1)
    n = np.cross(D[1][0], D[0][1])
    return np.array(D[0][0]) / k, n / max(np.linalg.norm(n), 1e-300)


def t_editor():
    for lab, o, size in each():
        P0, T0, s = geo(o), tup(o), size / 100
        pick([o])
        r = run("object_editor")
        case(f"Object Editor on {lab} without control points: nothing changes", r == {'FINISHED'} and off(geo(o), P0) <= 1e-9 * size + f32(P0), (r, off(geo(o), P0)))
        for u, v in ((0.37, 0.61), (0.0, 0.5), (1.0, 1.0)):
            clean()
            o = MAKE[lab][0]()
            m = np.array([3.0, -2.0, 6.0]) * s
            q0, n0 = deriv(T0, u, v)
            pick([o])
            r = run("object_editor", control_points=json.dumps([{"u": u, "v": v, "move": (m * k).tolist()}]))
            q1, _n = deriv(tup(o), u, v)
            e = float(np.linalg.norm(q1 - q0 - m))
            case(f"Object Editor on {lab}: the point at ({u}, {v}) moved: met", r == {'FINISHED'} and e <= 1e-6 * size + 4 * f32(P0), (r, e))
            if u in (0.0, 1.0) and lab in CLOSED and not lab.startswith("periodic"):
                continue                                               # (clamped ends on one place: the end alone is moved, it opens; in the notes)
            sound(f"Object Editor ({u}, {v})", lab, o, size)
        clean()
        o = MAKE[lab][0]()                                             # ends / edges held with their tangents, a point inside moved
        if min(len(P0) if is_curve(o) else 99, *(tup(o)[1][4:6] if not is_curve(o) else (99,))) < 5:
            continue
        pick([o])
        r = run("object_editor", endpoints="TANGENT", control_points=json.dumps([{"u": 0.5, "v": 0.5, "move": [0, 0, float(5 * s * k)]}]))
        T1 = tup(o)
        spots = [(0, 0.5), (1, 0.5)] + ([] if is_curve(o) else [(0.3, 0), (0.7, 1), (0, 0.2)])
        if lab in ("periodic curve", "periodic uneven curve"):
            spots = []
        if lab == "periodic pipe":
            spots = [(0.3, 0), (0.7, 1)] if se.sworld(o)[5] >= 5 else []
        e = max([max(float(np.abs(deriv(T1, *q)[0] - deriv(T0, *q)[0]).max()) / size, float(np.abs(deriv(T1, *q)[1] - deriv(T0, *q)[1]).max())) for q in spots] or [0])
        case(f"Object Editor on {lab}, Position and tangent: ends / edges keep place and tangent", e <= 1e-6 + 4 * f32(P0) / size, (r, e))


def t_editor_wrong():
    o = MAKE["plate"][0]()
    P0 = geo(o)
    pick([])
    refused("Object Editor with nothing picked", run("object_editor"), [o], [P0])
    m = mesh_box()
    pick([m])
    refused("Object Editor on a mesh", run("object_editor"), [o, m], [P0, geo(m)])
    for t in ("{", "3", "[1]", '[{"v": 0.5}]', '[{"u": "a", "v": 0.5}]', '[{"u": 0.5, "v": 0.5, "move": [1, 2]}]', '[{"u": 0.5, "v": 0.5, "move": "abc"}]',
              '[{"u": NaN, "v": 0.5, "move": [0, 0, 1]}]', '[{"u": 0.5, "v": 0.5, "move": [0, NaN, 1]}]',
              '[{"u": 0.5, "v": 0.5, "move": [0, 0, Infinity]}]', '[{"u": 0.5, "v": 0.5, "scale": NaN}]', '[{"u": 0.5, "v": 0.5, "tangent": [NaN, 0, 1]}]',
              '[{"u": 0.5, "v": 0.5, "slide": Infinity}]', '[{"u": 0.5, "v": 0.5, "influence": 3}]', '[{"u": 0.5, "v": 0.5, "influence": [null, 1]}]',
              '[{"u": null, "v": 0.5}]'):
        clean((o.name,) + tuple(c.name for c in o.children))
        pick([o])
        refused(f"Object Editor, Control Points {t}", run("object_editor", control_points=t), [o], [P0])
    for n, v in (("u", NAN), ("move", (0.0, NAN, 0.0)), ("slide", INF), ("tangent_scale", NAN), ("tangent", (NAN, 0.0, 0.0))):
        pick([o])
        refused(f"Object Editor field {n} {v}", run("object_editor", point=1, **{n: v}), [o], [P0])
    pick([o])
    r = run("object_editor", point=1, u=0.3, v=0.3, move=(0.0, 0.0, 2 * k), neighbours="[1]")
    finite_or_refused("Object Editor with a broken Neighbours text", r, [o])
    clean()                                                            # two points at one place that want different things: least squares, finite
    o = MAKE["degree 3 curve"][0]()
    pick([o])
    r = run("object_editor", control_points=json.dumps([{"u": 0.5, "move": [0, 0, 3 * k]}, {"u": 0.5, "move": [0, 0, -1 * k]}]))
    z = deriv(tup(o), 0.5)[0][2] - deriv(("C", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0), (120, 0, 0)], 3)), 0.5)[0][2]
    case("Object Editor: two contradicting points: the mean", r == {'FINISHED'} and abs(z - 1) < 1e-4, (r, z))
    # history and Query Edit: opened again nothing changes, another value as a first run with it
    clean()
    o, o2 = MAKE["plate"][0](), MAKE["plate"][0]()
    P0 = geo(o)
    cp = lambda h: json.dumps([{"u": 0.4, "v": 0.6, "move": [0, 0, h * k]}])
    pick([o])
    run("object_editor", create_history=True, control_points=cp(4))
    P1 = geo(o)
    ok = hi.reopen(ctx, o)
    ctx.view_layer.update()
    case("Object Editor, Query Edit: opens, changes nothing", ok and off(geo(o), P1) < 1e-6, (ok, off(geo(o), P1)))
    r = run("object_editor", sc_again=o.name, create_history=True, control_points=cp(-3))
    pick([o2])
    run("object_editor", control_points=cp(-3))
    case("Object Editor, Query Edit with another value: as a first run with it", r == {'FINISHED'} and off(geo(o), geo(o2)) < 1e-6, (r, off(geo(o), geo(o2))))


# --------------------------------------------------------------------------- Symmetric Modeling, Symmetry Plane Align
def asym(o, axis=1):
    """How far the shape's points are from the mirror image of the shape across the axis' plane, mm."""
    kind, S = tup(o)
    P = pts((kind, S), 13)
    P[:, axis] *= -1
    if kind == "C":
        return max(float(np.linalg.norm(np.array(sc.curve_closest(S, tuple(p * k))[1]) - p * k)) for p in P) / k
    return max(abs(sc.surface_closest(S, tuple(p * k))[2]) for p in P) / k


def weights(o):
    S = tup(o)[1]
    w = S[3] if is_curve(o) else S[7]
    return None if w is None else np.array(w)


def t_symmetric():
    for lab, o, size in each():
        W0 = weights(o)
        pick([o])
        r = run("symmetric_modeling", plane="Y")
        if r != {'FINISHED'}:
            case(f"Symmetric Modeling on {lab}: runs", False, r)
            continue
        case(f"Symmetric Modeling on {lab}: its own mirror image across Y = 0", asym(o) <= 1e-5 * size + 4 * f32(geo(o)), asym(o))
        W1 = weights(o)
        case(f"Symmetric Modeling on {lab}: rational stays rational", (W0 is None) == (W1 is None), (W0, W1))
        sound("Symmetric Modeling", lab, o, size)
        P1 = geo(o)
        pick([o])
        run("symmetric_modeling", plane="Y")
        case(f"Symmetric Modeling on {lab} again: nothing changes", off(geo(o), P1) <= 1e-9 * size + f32(P1), off(geo(o), P1))
        if lab == "straight line along X":                             # (both CVs on the plane: each other's image, one point; in the notes)
            continue
        root.set_controls(o, True)
        ctx.view_layer.update()
        L = np.array(root.cage_points(o))
        sz = np.ptp(L, axis=0).max()
        i = min(1, len(L) - 1)
        L[i] += np.array([0.03, 0.02, 0.05]) * sz
        o.data.vertices.foreach_set("co", L.astype(np.float32).ravel())
        o.data.update()
        ctx.view_layer.update()
        ctx.view_layer.update()
        case(f"Symmetric Modeling on {lab}: a CV moved in the view: its partner follows", off(geo(o), P1) > 1e-3 * size and asym(o) <= 1e-5 * size + 8 * f32(P1),
             (off(geo(o), P1), asym(o)))
        g = gap(o) if lab in CLOSED else 0.0
        case(f"Symmetric Modeling on {lab}: closed stays closed after the CV's move", g <= 1e-6 * size + 4 * f32(P1), g)
    C = MAKE["rational circle"][0]
    clean()
    o = C()
    pick([o])
    run("symmetric_modeling", plane="Y")
    R = np.linalg.norm(pts(tup(o), 41), axis=1)
    case("Symmetric Modeling on a circle R 40 that is symmetric already: still that circle", np.abs(R - 40).max() < 1e-4, (float(R.min()), float(R.max())))
    for lab, o, size in each():
        W0, T0 = weights(o), tup(o)
        pick([o])
        r = run("symmetry_align", plane="X", edge="U0")
        P = geo(o)
        n = 1 if is_curve(o) else tup(o)[1][5]
        a, b = P[:n], P[n:2 * n]
        e = max(float(np.abs(a[:, 0]).max()), float(np.abs((b - a)[:, 1:]).max()))
        case(f"Symmetry Plane Align on {lab}: the edge on X = 0, the next row straight across it", r == {'FINISHED'} and e <= 1e-6 * size + 4 * f32(P), (r, e))
        W1 = weights(o)
        case(f"Symmetry Plane Align on {lab}: weights kept", (W0 is None and W1 is None) or (W1 is not None and off(W0, W1) == 0), (W0, W1))
    clean()
    o = MAKE["plate"][0]()
    P0 = geo(o)
    pick([])
    refused("Symmetric Modeling with nothing picked", run("symmetric_modeling"), [o], [P0])
    refused("Symmetry Plane Align with nothing picked", run("symmetry_align"), [o], [P0])


# --------------------------------------------------------------------------- history, Query Edit, delete history, renamed and deleted inputs, reload
def t_history():
    rigs = (("twist_rig", "degree 3 curve", dict(end_angle=rad(40)), dict(end_angle=rad(-25))),
            ("bend_rig", "degree 3 curve", dict(slide=40 * k), dict(slide=70 * k, rotate=rad(20))),
            ("conform_rig", "rational cylinder", dict(elevate=3 * k), dict(elevate=5 * k, rotate=rad(15))))
    for op, other, first, then in rigs:
        for lab in ("plate", "trimmed", "degree 7 curve", "rational circle", "periodic pipe", "turned uneven member"):
            clean()
            a, b, x = MAKE[lab][0](), MAKE[lab][0](), MAKE[other][0]()

            def go(o, kw):
                pick([o, x])
                r = run(op, **kw)
                return (ctx.view_layer.objects.active if op == "conform_rig" else o), r
            t, r = go(a, first)
            P1 = geo(t)
            ok = r == {'FINISHED'} and hi.reopen(ctx, t)
            ctx.view_layer.update()
            case(f"{op} on {lab}, Query Edit: opens, changes nothing", ok and off(geo(t), P1) <= 1e-4, (r, ok, off(geo(t), P1)))
            full = {**first, **then}
            r = run(op, sc_again=t.name, **full)
            u, _r = go(b, full)
            case(f"{op} on {lab}, Query Edit with other values: as a first run with them", r == {'FINISHED'} and off(geo(t), geo(u)) <= 1e-4, (r, off(geo(t), geo(u))))
            nm = t.name                                                 # the other input deleted, the target renamed: still opens
            bpy.data.objects.remove(x)
            t.name = "STRESSR_renamed"
            P1 = geo(t)
            ok = hi.reopen(ctx, t)
            ctx.view_layer.update()
            case(f"{op} on {lab}, Query Edit after its {other} was deleted and the target renamed (was {nm[:12]}..)", ok and off(geo(t), P1) <= 1e-4, (ok, off(geo(t), P1)))
            pick([t])
            r = run("delete_construction_history")
            case(f"{op} on {lab}, Delete History: the shape stays, no record left", "sc_rig" not in t and off(geo(t), P1) == 0, (r, "sc_rig" in t))
    clean()                                                            # an extrusion of a twisted curve follows the twist
    c = MAKE["degree 3 curve"][0]()
    n0 = {o.name for o in bpy.data.objects}
    pick([c])
    r = run("surf_extrude") if hasattr(bpy.types, "SURFCORE_OT_surf_extrude") else run("extrude")
    ex = [o for o in bpy.data.objects if o.name not in n0 and root.is_surface(o)]
    if ex:
        pick([c])
        run("twist_rig", axis="X", end_angle=rad(60), axis_curve=False)
        S = se.sworld(ex[0])
        d = max(abs(sc.surface_closest(S, tuple(p * k))[2]) / k for p in pts(tup(c)))
        case("Twist Rig of a curve with an extrusion built from it: the extrusion follows", d < 1e-3, d)
    else:
        case("an extrusion for the history test was made", False, r)
    clean()                                                            # a curve on surface follows its surface through the rigs
    for op, kw in (("twist_rig", dict(end_angle=rad(30), axis_curve=False)), ("object_editor", dict(point=1, u=0.4, v=0.5, move=(0.0, 0.0, 8 * k)))):
        clean()
        pl = MAKE["trimmed"][0]()
        uv = [(x, 0.2 + 0.08 * math.sin(6 * x)) for x in np.linspace(0.05, 0.95, 15)]
        S = se.sworld(pl)
        cos = se._make_cos(ctx, "STRESSR_cos", [tuple(p) for p in sc.surface_eval(S, uv)[0]], uv, pl)
        pick([pl])
        r = run(op, **kw)
        S = se.sworld(pl)
        d = max(abs(sc.surface_closest(S, tuple(p * k))[2]) / k for p in pts(tup(cos)))
        case(f"{op} of a surface with a curve on it: the curve stays on it", r == {'FINISHED'} and d < 0.02, (r, d))


def t_reload():
    """Save, open again: the rigs go on."""
    a, x = MAKE["plate"][0](), MAKE["degree 3 curve"][0]()
    pick([a, x])
    run("bend_rig", slide=40 * k)
    a.name = "STRESSR_bent"
    b = srf("lat", bent(), at=(0, 200, 0))
    _r, lat = lattice([b])
    run("lattice_engage")
    c = srf("tra", bent(), at=(0, 400, 0))
    mod = crv("mod", uniform([(30, 400, 0), (50, 404, 0), (70, 400, 0)], 2))
    pick([c])
    run("transformer_rig")
    pick([mod])
    run("transformer_rig_free_modifier")
    ref, tgt = srf("ref", flat((0, 100), (0, 60), 0, 3), at=(0, 600, 0)), srf("tgt", flat((0, 200), (100, 160), 0, 3), at=(0, 600, 0))
    p = srf("patch", flat((40, 60), (20, 40), 3.0, 3), at=(0, 600, 0))
    _r, new = feature([p], ref, [tgt])
    sy = srf("sym", flat((0, 100), (-40, 40), 0, 3), at=(0, 0, 900))
    pick([sy])
    run("symmetric_modeling", plane="Y")
    root.set_controls(sy, True)
    names = dict(bent=a.name, lat=b.name, lattice=lat.name, tra=c.name, mod=mod.name, tgt=tgt.name, copy=new[0].name, sym=sy.name)
    was = {q: geo(bpy.data.objects[n]) for q, n in names.items()}
    path = os.path.join(tempfile.gettempdir(), f"stress_rigs_{'mm' if k == 1 else 'm'}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx.view_layer.update()
    ob = lambda q: bpy.data.objects[names[q]]
    case("After reload: every object where it was", max(off(geo(ob(q)), g) for q, g in was.items()) < 1e-3, {q: off(geo(ob(q)), g) for q, g in was.items()})
    ok = hi.reopen(ctx, ob("bent"))
    case("After reload: Query Edit opens the Bend Rig, nothing moves", ok and off(geo(ob("bent")), was["bent"]) < 1e-4, ok)
    set_points(ob("lattice"), geo(ob("lattice")) + [0, 0, 7])
    e = off(geo(ob("lat"))[[0, -1]], was["lat"][[0, -1]] + [0, 0, 7])
    case("After reload: the engaged lattice still moves its target", e < 1e-3, e)
    shift(ob("mod"), (0, 0, 10))
    ctx.view_layer.objects.active = the_rig()
    r = run("transformer_rig_go")
    case("After reload: the Transformer Rig still follows its modifier", r == {'FINISHED'} and off(geo(ob("tra")), was["tra"]) > 3, r)
    shift(ob("tgt"), (0, 0, 15))
    e = off(geo(ob("copy")), was["copy"] + [0, 0, 15])
    case("After reload: the Feature Modifier's copy still follows its target", e < 1e-3, e)
    o = ob("sym")
    L = np.array(root.cage_points(o))
    L[1] += np.array([3, 2, 5]) * k
    o.data.vertices.foreach_set("co", L.astype(np.float32).ravel())
    o.data.update()
    ctx.view_layer.update()
    ctx.view_layer.update()
    case("After reload: the symmetric surface still mirrors a moved CV", off(geo(o), was["sym"]) > 1 and asym(o) < 1e-3, (off(geo(o), was["sym"]), asym(o)))
    os.remove(path)


BLOCKS = (("twist", t_twist), ("twist_wrong", t_twist_wrong), ("bend", t_bend), ("bend_wrong", t_bend_wrong), ("conform", t_conform),
          ("conform_wrong", t_conform_wrong), ("lattice", t_lattice), ("lattice_wrong", t_lattice_wrong), ("transformer", t_transformer),
          ("transformer_wrong", t_transformer_wrong), ("feature", t_feature), ("feature_wrong", t_feature_wrong), ("editor", t_editor),
          ("editor_wrong", t_editor_wrong), ("symmetric", t_symmetric), ("history", t_history), ("reload", t_reload))
for nm, fn in BLOCKS:
    if os.environ.get("STRESS_ONLY") and nm not in os.environ["STRESS_ONLY"].split(","):
        continue
    guard(nm, fn)

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for c in [c for c in bpy.data.collections if c.name not in before_cols]:
    bpy.data.collections.remove(c)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:900]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
