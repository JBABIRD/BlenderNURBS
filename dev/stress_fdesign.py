# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of FDesign on hard inputs: every kind of object of dev/stress_transform.py at once (open / closed / periodic / rational curves and
surfaces, degree 1 and 7, trimmed, a curve on surface, 0.01 mm and 10 m parts, a turned and scaled group member, a mesh, an empty), poles and
triangles, mirrored, squashed and parented objects, references with another structure, too small, rational, degenerate, folded or far away, layers,
templates and linked objects, hundreds of surfaces, copies with history after a rename, a changed reference, undo, save + reload, wrong picks;
the trimmed surfaces of the files in alias_check (or of one's own: STRESS_FILES=folder, STRESS_MOST=n surfaces of each file). What must come out
is worked out here: a reference moved rigidly moves everything with it; else a point goes to the same place of the modified reference, as far
above it as before. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_fdesign.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_fdesign.log or STRESS_LOG;
STRESS_ONLY=kinds,shapes,... runs some blocks)."""
import glob
import json
import math
import os
import sys
import tempfile
import time

import bpy
import numpy as np
from mathutils import Matrix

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
fd = sys.modules[M + ".fdesign"]
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_fdesign.log")
OUT, before, rng = [], {o.name for o in bpy.data.objects}, np.random.default_rng(11)
before_cols = {c.name for c in bpy.data.collections}
K1 = [0.0, 0.0, 1.0, 1.0]
CUB = [0.0] * 4 + [1.0] * 4


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def update():
    ctx.view_layer.update()


def log(text):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(text + "\n")


# --------------------------------------------------------------------------- shapes and measuring (mm)
def is_srf(o):
    return root.is_surface(o)


def world(o):
    return se.sworld(o) if is_srf(o) else ce.world(o)


def at(g, uv=None, n=9):
    """World points (mm) of a curve or surface at fractions of its parameters."""
    if len(g) == 4:
        a, b = g[1][g[0]], g[1][len(g[1]) - g[0] - 1]
        return np.array([sc.curve_eval(g, a + (b - a) * t, 0)[0] for t in np.linspace(0, 1, 4 * n)]) / k
    (a, b), (c, d) = se.domain(g)
    if uv is None:
        uv = [(x, y) for x in np.linspace(0, 1, n) for y in np.linspace(0, 1, n)]
    return np.array(sc.surface_eval(g, [(a + (b - a) * x, c + (d - c) * y) for x, y in uv])[0]) / k


def sheet(f, n=4, m=4):
    """A cubic Bezier-like patch through nothing in particular: its CVs f(u, v) in mm."""
    kn = lambda c: [0.0] * 4 + [i / (c - 3) for i in range(1, c - 3)] + [1.0] * 4
    return (3, 3, kn(n), kn(m), n, m, [tuple(map(float, f(i / (n - 1), j / (m - 1)))) for i in range(n) for j in range(m)], None)


def turned(S, T):
    """A tuple in mm moved by the 4 x 4 T (mm)."""
    P = np.array(S[-2], float) @ T[:3, :3].T + T[:3, 3]
    return (*S[:-2], [tuple(p) for p in P.tolist()], S[-1])


def motion(angle=25.0, move=(40.0, -30.0, 60.0)):
    a = rng.normal(size=3)
    R = np.array(Matrix.Rotation(math.radians(angle), 3, tuple(a / np.linalg.norm(a))))
    X = np.eye(4)
    X[:3, :3], X[:3, 3] = R, move
    return X


def names(obs):
    return json.dumps([o.name for o in obs])


def run(obs, *pairs, **kw):
    r = ops.fdesign('EXEC_DEFAULT', objects=names(obs), pairs=json.dumps([[a.name, b.name] for a, b in pairs]),
                    **{"factor": 1.0, "rotation": True, "alignment": True, "duplicate": False, "history": True, "tolerance": 1e-3 * k, "max_degree": 9,
                       "keep_structure": False, "tangent": True, "fade": 0.0, **kw})
    update()
    return r


def expected(S, T, P):
    """Where points (mm) go: the same place of the modified reference, as far along its normal. Also: is the foot inside the reference?"""
    (a, b), (c, d) = se.domain(S)
    (a1, b1), (c1, d1) = se.domain(T)
    out, inner = [], []
    for p in P:
        u, v, _d = sc.surface_closest(S, tuple(p * k))
        s, t = (u - a) / (b - a), (v - c) / (d - c)
        X, N = sc.surface_eval(S, [(u, v)])
        Y, L = sc.surface_eval(T, [(a1 + s * (b1 - a1), c1 + t * (d1 - c1))])
        n, m = np.array(N[0]) / np.linalg.norm(N[0]), np.array(L[0]) / np.linalg.norm(L[0])
        q = p - np.array(X[0]) / k
        h = float(q @ n)
        out.append(np.array(Y[0]) / k + h * m)
        inner.append(1e-4 < s < 1 - 1e-4 and 1e-4 < t < 1 - 1e-4 and np.linalg.norm(q - h * n) < 1e-4 * (1 + abs(h)))
    return np.array(out), np.array(inner)


def noise(*P):
    """What single precision matrices and displays may cost there (mm)."""
    return 2e-4 + 4 * f32(*P)


def rigid_off(obs, was, T, tol=1e-3):
    out = []
    for lab, o in obs:
        want = was[lab] @ T[:3, :3].T + T[:3, 3]
        g = at(world(o))
        e, d = float(np.abs(g - want).max()) if g.shape == want.shape else 9e9, disp_err(o) or 0.0
        lim = 1.8 * tol + noise(want, was[lab])
        size = float(np.ptp(want, axis=0).max())
        if not e < lim or d > 5 * lim + postol() + 0.02 + 1e-4 * size:
            out.append((lab, e, lim, d))
    return out


# --------------------------------------------------------------------------- the blocks
def t_kinds():
    """Every kind of object with a bent reference that is moved rigidly: all of it goes with it, near or far, beside the reference too."""
    fx, grp = F["fixtures"]()
    geos = [(lab, o) for lab, o, _s in fx if "sc_curve" in o or is_srf(o)]
    cos = dict(geos)["curve on surface"]
    was = {lab: at(world(o)) for lab, o in geos}
    others = {lab: geo(o) for lab, o, _s in fx if lab in ("mesh", "empty")}
    S = sheet(lambda u, v: (-300 + 700 * u, -300 + 600 * v, 25 * math.sin(3 * u) + 20 * v * v - 40), 6, 5)
    for what, X in (("moved", motion(0.0)), ("moved and turned", motion(25.0)), ("turned round", motion(180.0))):
        n0 = {o.name for o in bpy.data.objects}
        R, T = srf("ref", S), srf("mod", turned(S, X))
        near = [(lab, o) for lab, o in geos if "10 m" not in lab]
        # (turned round, Alignment takes the modified reference for one that runs the other way)
        r = run([o for _l, o in near], (R, T), alignment=what != "turned round")
        bad = rigid_off(near, was, X)
        case(f"Every kind of curve and surface, the reference {what}: they go with it", r == {'FINISHED'} and not bad and cos_off(cos)[0] < 0.01, (r, bad, cos_off(cos)))
        case("   a mesh and an empty stay", all(np.abs(geo(o) - others[lab]).max() == 0 for lab, o, _s in fx if lab in others))
        deg = [(lab, world(o)[0]) for lab, o in near if "sc_curve" in o]
        case("   a rigid move raises no degree", dict(deg)["open cubic"] == 3 and dict(deg)["degree 7"] == 7 and dict(deg)["degree 1"] == 1, deg)
        pick([])
        R2, T2 = srf("ref2", turned(S, X)), srf("mod2", S)
        r = run([o for _l, o in near], (R2, T2), alignment=what != "turned round")
        bad = rigid_off(near, was, np.eye(4), 2e-3)
        case("   and back", r == {'FINISHED'} and not bad, (r, bad))
        clean(n0)
    clean(before)


def bent(amount=1.0):
    """A reference and its modified one: 400 x 300 mm, bulged by up to 30 mm and turned a little."""
    f = lambda u, v: (-200 + 400 * u, -150 + 300 * v, 20 * math.sin(2 * u + v))
    g = lambda u, v: np.add(f(u, v), (amount * 10 * v, amount * 6 * u * u, amount * 30 * math.sin(3 * u) * math.sin(3 * v)))
    return sheet(f, 5, 5), sheet(g, 5, 5)


def off_law(o, was, S, T, n=9):
    """(largest distance of the object's points from where they belong, how many points could be judged)"""
    P = at(was, n=n)
    want, inner = expected(tuple(S), tuple(T), P)
    Q = at(world(o), n=n)
    if not inner.any() or not np.isfinite(Q).all():
        return 9e9, int(inner.sum())
    return float(np.linalg.norm(Q - want, axis=1)[inner].max()), int(inner.sum())


SHAPES = {}


def shapes():
    """Surfaces and curves in the middle of `bent`'s reference (mm)."""
    ring, w = F["ROUND"], F["RW"]
    q = F["w2"]
    small = lambda S, s, at_: turned(S, np.diag([s, s, s, 1.0]) + np.array([[0, 0, 0, at_[0]], [0, 0, 0, at_[1]], [0, 0, 0, at_[2]], [0, 0, 0, 0.0]]))
    prof = [(0, -50), (50, -50), (50, 0), (50, 50), (0, 50)]
    sphere = (2, 2, F["RING"], [0, 0, 0, 1, 1, 2, 2, 2.0], 9, 5, [(x * r, y * r, z) for x, y in ring for r, z in prof], [a * b for a in w for b in (1, q, 1, q, 1)])
    octant = (2, 2, [0, 0, 0, 1, 1, 1.0], [0, 0, 0, 1, 1, 1.0], 3, 3, [(x * r, y * r, z) for x, y in ((1, 0), (1, 1), (0, 1)) for r, z in ((50, 0), (50, 50), (0, 50))],
              [a * b for a in (1, q, 1) for b in (1, q, 1)])
    pipe = F["periodic_pipe"]()
    cone = (2, 1, F["RING"], K1, 9, 2, [(x * r, y * r, z) for x, y in ring for r, z in ((40, 0), (0, 60))], [a for a in w for _ in (0, 1)])
    return {"plate": small(plate(), 1.0, (-50, 0, 20)), "degree 7 plate": small(plate(7), 1.0, (-50, 0, 20)), "degree 1 fold": small(F["folded"](), 1.0, (-50, -200, 20)),
            "rational cylinder": small(F["rcyl"](), 0.5, (-150, 0, 10)), "periodic pipe": small(pipe, 0.5, (150, 0, 10)), "sphere": small(sphere, 0.6, (20, 10, 30)),
            "octant with a pole": small(octant, 0.8, (0, 0, 10)), "cone with its tip": small(cone, 0.8, (10, -20, 10)),
            "triangle": (1, 1, K1, K1, 2, 2, [(0, 0, 10), (0, 0, 10), (50, 0, 20), (50, 40, 10)], None),
            "no width": (1, 1, K1, K1, 2, 2, [(0, 0, 10), (0, 0, 10), (50, 0, 20), (50, 0, 20)], None),
            "uneven knots": (3, 3, [0, 0, 0, 0, 0.01, 0.9, 1, 1, 1, 1.0], CUB, 6, 4, [(100 * (i / 5) ** 2 - 40, 20 * j, 10 + 3 * i) for i in range(6) for j in range(4)], None),
            "domain 5 .. 9": (1, 1, [5, 5, 9, 9.0], [-3, -3, -1, -1.0], 2, 2, [(x, y, 12.0) for x in (-40, 40) for y in (-30, 30)], None)}


def t_shapes():
    """Every kind of surface over a bent reference: each point at the same place of the modified reference, within the tolerance; also at a
    1000th and 100 times the size."""
    S, T = bent()
    for scale, tag in ((1.0, ""), (1e-3, ", 0.1 mm large"), (100.0, ", 10 m large")):
        R, X = srf("ref", S, scale=scale), srf("mod", T, scale=scale)
        tol = 1e-3 * max(scale, 1e-2)
        bad, high = [], {}
        for lab, g in shapes().items():
            o = srf("x", g, scale=scale)
            was = world(o)
            r = run([o], (R, X), tolerance=tol * k)
            # (measured where nothing is a pole: the law is per point, so everywhere it can be judged)
            e, n = off_law(o, was, world(R), world(X))
            now = world(o)
            high[lab] = (was[:2], now[:2], was[4:6], now[4:6])
            P = at(now)
            closed = [np.abs(at(was, [(0, y) for y in (0, .3, .7)]) - at(was, [(1, y) for y in (0, .3, .7)])).max() < 1e-6 * scale,
                      np.abs(at(was, [(x, 0) for x in (0, .3, .7)]) - at(was, [(x, 1) for x in (0, .3, .7)])).max() < 1e-6 * scale]
            seam = max([0.0] + [np.abs(at(now, [(0, y) for y in (0, .3, .7)]) - at(now, [(1, y) for y in (0, .3, .7)])).max() if closed[0] else 0.0,
                                np.abs(at(now, [(x, 0) for x in (0, .3, .7)]) - at(now, [(x, 1) for x in (0, .3, .7)])).max() if closed[1] else 0.0])
            if r != {'FINISHED'} or not np.isfinite(P).all() or not e < 2.0 * tol + noise(P) or seam > 2 * tol + noise(P) or max(now[:2]) > 9 or n < 20:
                if lab == "no width" and r == {'CANCELLED'}:
                    continue
                bad.append((lab, r, e, n, seam, high[lab]))
            for x in (*o.children, o):
                bpy.data.objects.remove(x)
        case(f"Every kind of surface over a bent reference{tag}: at its place within the tolerance, closed ones closed", not bad, bad)
        clean(before)


def t_curves():
    S, T = bent()
    R, X = srf("ref", S), srf("mod", T)
    ring = F["ROUND"]
    kinds = {"cubic": uniform([(-90, -80, 30), (-20, 60, 30), (30, -70, 5), (80, 90, 40), (120, 0, 20)], 3), "degree 1": uniform([(-90, 0, 20), (0, 40, 20), (90, -20, 30)], 1),
             "degree 7": uniform([(-90 + 20 * i, 40 * math.sin(i), 20) for i in range(10)], 7),
             "circle": (2, F["RING"], [((60 * x) * k, (60 * y) * k, 25 * k) for x, y in ring], F["RW"]),
             "periodic": ce.close_curve(uniform([(0, 0, 20), (40, -10, 20), (70, 20, 20), (50, 60, 30), (0, 50, 20)], 3)),
             "0.01 mm": uniform([(0, 0, 20), (0.003, 0.002, 20), (0.007, -0.001, 20), (0.01, 0, 20)], 3)}
    bad = []
    for lab, c in kinds.items():
        o = crv("c", c)
        was = world(o)
        r = run([o], (R, X))
        e, n = off_law(o, was, world(R), world(X))
        shut = F["gap"](o) if lab in ("circle", "periodic") else 0.0
        if r != {'FINISHED'} or not e < 2e-3 + noise(at(was)) or shut > 1e-6 + noise(at(was)) or n < 20:
            bad.append((lab, r, e, n, shut, was[0], world(o)[0]))
    case("Every kind of curve over a bent reference: at its place within the tolerance, closed ones closed", not bad, bad)
    # on its surface: alone (nothing to do), with it, copied alone
    p = srf("host", (1, 1, K1, K1, 2, 2, [(x, y, 15.0) for x in (-60, 60) for y in (-50, 50)], None))
    uv = [(x, 0.5 + 0.3 * math.sin(6 * x)) for x in np.linspace(0.05, 0.95, 15)]
    c = se._make_cos(ctx, "STRESST_cos", [((-60 + 120 * u) * k, (-50 + 100 * v) * k, 15 * k) for u, v in uv], uv, p)
    r0, g0 = run([c], (R, X)), geo(c)
    r = run([p, c], (R, X))
    on = cos_off(c)
    case("A curve on surface: alone it stays, with its surface it goes along on it", r0 == {'CANCELLED'} and r == {'FINISHED'} and on[0] < 0.01 and np.abs(geo(c)[:, 2] - g0[:, 2]).max() > 5
         if geo(c).shape == g0.shape else r == {'FINISHED'} and on[0] < 0.01, (r0, r, on))
    n0 = {o.name for o in bpy.data.objects}
    r = run([p, c], (R, X), duplicate=True)
    new = [o for o in bpy.data.objects if o.name not in n0 and not o.get("sc_display")]
    cc = [o for o in new if "sc_cos" in o]
    case("   copied with its surface: the copy lies on the copy", r == {'FINISHED'} and len(new) == 2 and len(cc) == 1 and cos_off(cc[0])[0] < 0.01
         and json.loads(cc[0]["sc_cos"])["surface"] in {o.name for o in new}, (r, [o.name for o in new], [cos_off(o) for o in cc]))
    clean(before)


def t_places():
    """Turned, scaled, mirrored, squashed objects, children of such parents: judged in world space."""
    S, T = bent()
    R, X = srf("ref", S), srf("mod", T)
    L = lambda *d: Matrix.Diagonal((*d, 1.0))
    ways = {"scaled 3": L(3, 3, 3), "mirrored": L(-1, 1, 1), "squashed": L(1, 0.2, 2), "turned and mirrored": Matrix.Rotation(0.7, 4, 'X') @ L(1, -1, 1)}
    bad = []
    for lab, W in ways.items():
        for parented in (False, True):
            g = turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))
            o, c = srf("x", g), crv("c", uniform([(-60, -50, 25), (0, 50, 10), (60, -50, 25), (80, 30, 40)], 3))
            up = None
            if parented:
                up = bpy.data.objects.new("STRESST_up", None)
                ctx.collection.objects.link(up)
                up.matrix_world = Matrix.Translation((5 * k, 3 * k, 0)) @ W
                update()
            for ob in (o, c):
                if parented:
                    ob.parent = up
                    ob.matrix_parent_inverse = Matrix()
                    ob.matrix_basis = up.matrix_world.inverted() @ ob.matrix_basis @ L(1.5, 1, 1)
                else:
                    ob.matrix_world = ob.matrix_world @ W
            update()
            was = {ob.name: world(ob) for ob in (o, c)}
            where = {ob.name: np.array(ob.matrix_world) for ob in (o, c)}
            r = run([o, c], (R, X))
            for ob in (o, c):
                e, n = off_law(ob, was[ob.name], world(R), world(X))
                if r != {'FINISHED'} or not e < 2e-3 + noise(at(was[ob.name])) or np.abs(np.array(ob.matrix_world) - where[ob.name]).max() > 1e-6 or (disp_err(ob) or 0) > 0.05 + postol():
                    bad.append((lab, parented, ob.name, r, e, n, disp_err(ob)))
            for ob in [x for x in (o, c, up) if x is not None]:
                for x in (*ob.children_recursive, ob):
                    if x.name in bpy.data.objects:
                        bpy.data.objects.remove(x)
    case("Scaled, mirrored, squashed and turned objects, also under such parents: right in world space, their own place kept", not bad, bad)
    clean(before)
    # the references themselves turned, scaled and mirrored
    bad = []
    for lab, W in ways.items():
        R, X = srf("ref", S), srf("mod", T)
        R.matrix_world, X.matrix_world = W, W
        update()
        o = srf("x", turned(plate(), np.array(W @ Matrix.Translation((-50, 0, 25)))))
        was = world(o)
        r = run([o], (R, X), alignment=False)
        e, n = off_law(o, was, world(R), world(X))
        if r != {'FINISHED'} or not e < 2e-3 + noise(at(was)) or n < 5:
            bad.append((lab, r, e, n))
        clean(before)
    case("   and references placed so", not bad, bad)


def t_references():
    """References of another structure: raised, more spans, rational, turned round, u and v swapped, too small, trimmed, of another size."""
    S, T = bent()
    g = turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))
    P = np.array(T[6]).reshape(5, 5, 3)
    more = lambda Z: sc.surface_insert_knot(Z, "u", 0.3) if hasattr(sc, "surface_insert_knot") else Z
    base = None
    bad = []
    mods = {"as it is": T, "u turned": (*T[:2], [1 - x for x in reversed(T[2])], T[3], 5, 5, [tuple(p) for p in P[::-1].reshape(-1, 3)], None),
            "v turned": (*T[:3], [1 - x for x in reversed(T[3])], 5, 5, [tuple(p) for p in P[:, ::-1].reshape(-1, 3)], None),
            "u and v swapped": (3, 3, T[3], T[2], 5, 5, [tuple(p) for p in P.transpose(1, 0, 2).reshape(-1, 3)], None),
            "turned a quarter": (3, 3, [1 - x for x in reversed(T[3])], T[2], 5, 5, [tuple(p) for p in P.transpose(1, 0, 2)[::-1].reshape(-1, 3)], None),
            "rational, weights 2": (*T[:7], [2.0] * 25), "other domain": (3, 3, [7 + 3 * x for x in T[2]], [4 * y - 9 for y in T[3]], 5, 5, T[6], None),
            "one more span": more(T)}
    for lab, X in mods.items():
        R, Y, o = srf("ref", S), srf("mod", X), srf("x", g)
        r = run([o], (R, Y))
        Q = at(world(o))
        if base is None:
            base = Q
            e, n = off_law(o, tuple([*g[:6], [tuple(c * k for c in p) for p in g[6]], None]), world(R), world(Y))
            if not e < 2e-3 + 1e-3 or n < 20:
                bad.append(("law", e, n))
        d = float(np.abs(Q - base).max())
        if r != {'FINISHED'} or d > 2.5e-3:
            bad.append((lab, r, d))
        clean(before)
    case("The modified reference with another structure, turned round or swapped: the same result", not bad, bad)
    # too small: a tenth of the geometry lies over it; rigid
    small = sheet(lambda u, v: (-10 + 20 * u, -10 + 20 * v, 10 + u * v))
    X = motion(20.0)
    R, Y, o = srf("ref", small), srf("mod", turned(small, X)), srf("x", g)
    was = at(world(o))
    r = run([o], (R, Y))
    bad = rigid_off([("x", o)], {"x": was}, X)
    case("A reference smaller than the geometry, moved rigidly: the geometry goes with it", r == {'FINISHED'} and not bad, (r, bad))
    clean(before)
    R, Y, o = srf("ref", small), srf("mod", sheet(lambda u, v: (-10 + 20 * u, -10 + 20 * v, 10 + u * v + 2 * math.sin(3 * u)))), srf("x", g)
    r = run([o], (R, Y))
    Q = at(world(o))
    case("   bent: finite, no surface run away", r in ({'FINISHED'}, {'CANCELLED'}) and np.isfinite(Q).all() and np.abs(Q).max() < 3000, (r, np.abs(Q).max(), o.get("sc_report")))
    clean(before)
    # degenerate references: a pole, a triangle, no width, the same one twice, closed ones
    res = {}
    kinds = shapes()
    for lab in ("sphere", "octant with a pole", "cone with its tip", "triangle", "rational cylinder", "periodic pipe", "no width"):
        X = motion(15.0, (10.0, 5.0, 8.0))
        R, Y, o = srf("ref", kinds[lab]), srf("mod", turned(kinds[lab], X)), srf("x", turned(plate(), np.diag([0.2, 0.2, 0.2, 1.0]) + np.array([[0, 0, 0, 70.0]] + [[0] * 4] * 3)))
        was = at(world(o))
        r = run([o], (R, Y))
        res[lab] = (r, rigid_off([("x", o)], {"x": was}, X))
        if r == {'CANCELLED'} and np.abs(at(world(o)) - was).max() == 0:
            res[lab] = (r, [] if lab == "no width" else ["refused"])
        elif lab == "no width":
            res[lab] = (r, ["not refused"])
        clean(before)
    case("References with a pole, closed ones, a triangle: moved rigidly the geometry goes with them; one without width is refused", all(not b for _r, b in res.values()), res)


def body(n, m, size=(40.0, 40.0)):
    """n x m plates in a net, each cut out of one curved sheet: neighbours meet exactly."""
    f = lambda x, y: (x, y, 25 + 8 * math.sin(x / 60) + 6 * math.cos(y / 50))
    out = []
    for i in range(n):
        for j in range(m):
            x0, y0 = (i - n / 2) * size[0], (j - m / 2) * size[1]
            out.append(((i, j), (1, 1, K1, K1, 2, 2, [f(x0 + a * size[0], y0 + b * size[1]) for a in (0, 1) for b in (0, 1)], None)))
    return out


def edge_gap(a, b, side):
    x = np.linspace(0, 1, 23)
    P = at(world(a), [(1.0, t) for t in x] if side == "U" else [(t, 1.0) for t in x])
    Q = at(world(b), [(0.0, t) for t in x] if side == "U" else [(t, 0.0) for t in x])
    return float(np.linalg.norm(P - Q, axis=1).max())


def t_many():
    """400 plates in a net: still tight, in reasonable time; the same as copies with history."""
    S, T = bent()
    big = 2.3
    R, X = srf("ref", S, scale=big), srf("mod", T, scale=big)
    net = {ij: srf(f"p{ij[0]}_{ij[1]}", g) for ij, g in body(20, 20)}
    was = {ij: world(o) for ij, o in net.items()}
    t = time.time()
    r = run(list(net.values()), (R, X))
    t = time.time() - t
    gaps = [edge_gap(net[i, j], net[i + 1, j], "U") for i, j in net if (i + 1, j) in net] + [edge_gap(net[i, j], net[i, j + 1], "V") for i, j in net if (i, j + 1) in net]
    law = [e for e, n in (off_law(net[ij], was[ij], world(R), world(X), 4) for ij in list(net)[::23]) if n]
    case("400 plates in a net: tight afterwards (0.002 mm), at their places, in less than 90 s", r == {'FINISHED'} and max(gaps) < 2.1e-3 and max(law) < 2.5e-3 and t < 90,
         (r, max(gaps), max(law), round(t, 1)))
    log(f"   400 plates: {t:.1f} s, gap {max(gaps):.2e} mm")
    clean(before)


def loops_of(o):
    return json.loads(o["sc_trim"])["loops"] if "sc_trim" in o else []


def t_files():
    """The surfaces of real files: at their places, trims kept, joints as tight as before."""
    folder = os.environ.get("STRESS_FILES") or os.path.join(TREE, "alias_check")
    most = int(os.environ.get("STRESS_MOST", "60"))
    files = sorted(glob.glob(os.path.join(folder, "*.ig*s")) + glob.glob(os.path.join(folder, "*.st*p")), key=os.path.getsize)
    done, bad = 0, []
    for nr, path in enumerate(files):
        n0 = {o.name for o in bpy.data.objects}
        op = ops.import_step if path.lower().endswith(("stp", "step")) else ops.import_iges
        try:
            op('EXEC_DEFAULT', filepath=path)
        except (RuntimeError, AttributeError) as e:
            log(f"   file {nr}: {e}")
            continue
        update()
        obs = [o for o in bpy.data.objects if o.name not in n0 and is_srf(o)]
        obs = ([o for o in obs if "sc_trim" in o] + [o for o in obs if "sc_trim" not in o])[:most]
        if not obs:
            clean(n0)
            continue
        P = np.concatenate([at(world(o), n=5) for o in obs])
        lo, hi = P.min(axis=0), P.max(axis=0)
        size = float((hi - lo).max())
        mid = 0.5 * (lo + hi)
        f = lambda u, v: (mid[0] + 0.7 * size * (2 * u - 1), mid[1] + 0.7 * size * (2 * v - 1), lo[2] - 0.1 * size)
        S = sheet(f, 5, 5)
        g = lambda u, v: np.add(f(u, v), (0, 0, 0.06 * size * math.sin(2.5 * u) * math.cos(2 * v)))
        R, X = srf("ref", S), srf("mod", sheet(g, 5, 5))
        was, trims = {o.name: world(o) for o in obs}, {o.name: loops_of(o) for o in obs}
        rims = {}
        for o in obs:                                          # points of the trimmed borders, to find what met before
            for lp in loops_of(o):
                q = np.array(lp, float)[:: max(1, len(lp) // 12)]
                (a, b), (c, d) = se.domain(was[o.name])
                rims.setdefault(o.name, []).append((q - (a, c)) / (b - a, d - c))
        names_ = list(rims)
        joints = []
        for i, a in enumerate(names_[:25]):
            Pa = at(was[a], np.concatenate(rims[a]))
            for b in names_[:25]:
                if a == b:
                    continue
                for p, q in zip(Pa, np.concatenate(rims[a])):
                    u, v, d = sc.surface_closest(was[b], tuple(p * k))
                    if abs(d) / k < 2e-3:
                        joints.append((a, q, b, (u, v)))
        t = time.time()
        tol = max(1e-3, 1e-6 * size)
        r = run(obs, (R, X), tolerance=tol * k)
        t = time.time() - t
        log(f"   file {nr}: {len(obs)} surfaces, {size:.0f} mm, {t:.1f} s")
        wrong = []
        if r != {'FINISHED'}:
            wrong.append((r,))
        for o in obs:
            e, n = off_law(o, was[o.name], world(R), world(X), 5)
            if n and not e < 2 * tol + noise(P) or not np.isfinite(at(world(o))).all():
                # (a surface may reach far beyond its trim: only what the trim keeps counts)
                q = np.concatenate(rims[o.name]) if o.name in rims else None
                if q is not None:
                    want, inner = expected(world(R), world(X), at(was[o.name], q))
                    e = float(np.linalg.norm(at(world(o), q) - want, axis=1)[inner].max()) if inner.any() else 0.0
                if q is None or not e < 2 * tol + noise(P):
                    wrong.append((o.name, "off", e, n, was[o.name][:2], world(o)[:2]))
            now = loops_of(o)
            if len(now) != len(trims[o.name]):
                wrong.append((o.name, "trim loops", len(trims[o.name]), len(now)))
        apart = 0.0
        for a, q, b, (u, v) in joints:
            if a in bpy.data.objects and b in bpy.data.objects:
                p = at(world(bpy.data.objects[a]), [q])[0]
                apart = max(apart, abs(sc.surface_closest(world(bpy.data.objects[b]), tuple(p * k))[2]) / k)
        if apart > 2e-3 + 2.5 * tol + noise(P):
            wrong.append(("joints apart", apart, len(joints)))
        done += len(obs)
        if wrong:
            bad.append((nr, len(obs), len(wrong), wrong[:4]))
        clean(n0)
    case(f"{done} surfaces of {len(files)} files: at their places, trims kept, joints tight", done > 0 and not bad, bad)
    clean(before)


def t_layers():
    """Groups, hidden, template and linked things among the picked ones and as references."""
    S, T = bent()
    R, X = srf("ref", S), srf("mod", T)
    g = turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))
    col = bpy.data.collections.new("STRESST_hidden")
    ctx.scene.collection.children.link(col)
    hid, seen_ = srf("hid", g), srf("seen", g)
    for c in list(hid.users_collection):
        c.objects.unlink(hid)
    col.objects.link(hid)
    update()
    ctx.view_layer.layer_collection.children[col.name].hide_viewport = True
    update()
    was = world(seen_)
    r = run([seen_, hid], (R, X))
    e = [off_law(o, was, world(R), world(X))[0] for o in (seen_, hid)]
    case("An object on a hidden layer given by name: changed as the others", r == {'FINISHED'} and max(e) < 2.5e-3, (r, e))
    # hidden references: still references
    R.hide_set(True)
    X.hide_set(True)
    o = srf("o", g)
    r = run([o], (R, X))
    case("Hidden references work", r == {'FINISHED'} and off_law(o, was, world(R), world(X))[0] < 2.5e-3, r)
    clean(before)
    # a linked object: refused or copied, never half changed
    path = os.path.join(tempfile.mkdtemp(prefix="sc_stress_"), "lib.blend")
    a = srf("lib", g)
    bpy.data.libraries.write(path, {a, *a.children}, fake_user=True)
    clean(before)
    with bpy.data.libraries.load(path, link=True) as (src, dst):
        dst.objects = list(src.objects)
    linked = [x for x in dst.objects if x is not None]
    for x in linked:
        ctx.collection.objects.link(x)
    update()
    a = next(x for x in linked if is_srf(x))
    R, X, o = srf("ref", S), srf("mod", T), srf("o", g)
    ga, go_ = geo(a), geo(o)
    try:
        r = run([a, o], (R, X))
    except Exception as ex:                                     # noqa: BLE001
        r = f"{type(ex).__name__}: {str(ex)[-300:]}"
    moved = np.abs(geo(a) - ga).max() if geo(a).shape == ga.shape else 9.0
    case("A linked object among the picked ones: said, not half done (all or nothing)", r == {'CANCELLED'} and moved == 0 and geo(o).shape == go_.shape and np.abs(geo(o) - go_).max() == 0,
         (r, moved))
    n0 = {x.name for x in bpy.data.objects}
    try:
        r = run([a], (R, X), duplicate=True)
    except Exception as ex:                                     # noqa: BLE001
        r = f"{type(ex).__name__}: {str(ex)[-300:]}"
    new = [x for x in bpy.data.objects if x.name not in n0 and is_srf(x)]
    case("   Duplicate: a changed copy of it in this file", r == {'FINISHED'} and len(new) == 1 and new[0].library is None and off_law(new[0], was, world(R), world(X))[0] < 2.5e-3,
         (r, [(x.name, x.library, off_law(x, was, world(R), world(X))) for x in new]))
    for x in linked:
        bpy.data.objects.remove(x)
    for lib in list(bpy.data.libraries):
        bpy.data.libraries.remove(lib)
    clean(before)


def t_history():
    """Copies with history: they follow the source, the references, new names; a missing reference is said; undo; save and reload."""
    global ctx
    S, T = bent()
    g = turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))
    R, X, o = srf("ref", S), srf("mod", T), srf("part", g)
    c = crv("line", uniform([(-60, -50, 25), (0, 50, 10), (60, -50, 25), (80, 30, 40)], 3))
    n0 = {x.name for x in bpy.data.objects}
    r = run([o, c], (R, X), duplicate=True)
    new = [x for x in bpy.data.objects if x.name not in n0 and not x.get("sc_display")]
    cs, cc = next(x for x in new if is_srf(x)), next(x for x in new if "sc_curve" in x)
    law = lambda: max(off_law(cs, world(o), world(R), world(X))[0], off_law(cc, world(c), world(R), world(X))[0])
    case("Copies: at their places, the originals unchanged", r == {'FINISHED'} and law() < 2.5e-3 and np.abs(geo(o) - np.array(g[6])).max() < 1e-4, (r, law()))
    o.location.x += 12 * k
    update()
    case("   the source moved: the copy follows", law() < 2.5e-3, law())
    P = [tuple(p) for p in world(X)[6]]
    P[12] = (P[12][0], P[12][1], P[12][2] + 9 * k)
    se.replace_surface(X, (*world(X)[:6], P, None))
    update()
    case("   the modified reference changed: both follow", law() < 2.5e-3, law())
    R.name, X.name, o.name, c.name = "STRESST_a", "STRESST_b", "STRESST_c", "STRESST_d"
    update()
    P = [tuple(p) for p in world(R)[6]]
    P[12] = (P[12][0], P[12][1], P[12][2] + 5 * k)
    se.replace_surface(R, (*world(R)[:6], P, None))
    update()
    case("   four new names, then the reference changed: both follow", law() < 2.5e-3, law())
    was = geo(cs), geo(cc)
    path = os.path.join(tempfile.mkdtemp(prefix="sc_stress_"), "r.blend")
    keep = cs.name, cc.name
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = F["ctx"] = F["G"]["ctx"] = bpy.context
    update()
    cs, cc = (bpy.data.objects[n] for n in keep)
    R, X, o, c = (bpy.data.objects["STRESST_" + n] for n in "abcd")
    case("Saved and opened again: the same", max(np.abs(geo(cs) - was[0]).max(), np.abs(geo(cc) - was[1]).max()) == 0, "")
    c.location.y += 7 * k
    X.location.z += 4 * k
    update()
    case("   and they still follow", law() < 2.5e-3, law())
    was = geo(cs)
    for x in (*X.children, X):
        bpy.data.objects.remove(x)
    o.location.x += 5 * k
    update()
    case("   the modified reference deleted: the copies stay, the report says why", np.abs(geo(cs) - was).max() == 0 and "missing" in cs.get("sc_report", ""), cs.get("sc_report"))
    clean(before)


def t_undo():
    S, T = bent()
    g = turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))
    srf("ref", S), srf("mod", T), srf("part", g, F["TRIM"])
    update()
    bpy.ops.ed.undo_push(message="before")
    o = bpy.data.objects["STRESST_part"]
    was, trim = geo(o), o["sc_trim"]
    r = run([o], (bpy.data.objects["STRESST_ref"], bpy.data.objects["STRESST_mod"]))
    now = geo(o)
    bpy.ops.ed.undo_push(message="FDesign")
    bpy.ops.ed.undo()
    o = bpy.data.objects["STRESST_part"]
    case("Undo: the shape and trim as before", r == {'FINISHED'} and geo(o).shape == was.shape and np.abs(geo(o) - was).max() == 0 and o["sc_trim"] == trim, "")
    bpy.ops.ed.redo()
    o = bpy.data.objects["STRESST_part"]
    case("Redo: changed again", geo(o).shape == now.shape and np.abs(geo(o) - now).max() == 0)
    clean(before)


def t_wrong():
    S, T = bent()
    g = turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))
    R, X, o, c = srf("ref", S), srf("mod", T), srf("o", g), crv("c", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0)], 3))
    me = bpy.data.objects.new("STRESST_m", bpy.data.meshes.new("STRESST_m"))
    ctx.collection.objects.link(me)
    was = geo(o)
    flat = srf("flat", (1, 1, K1, K1, 2, 2, [(5, 5, 5)] * 4, None))
    j = lambda *p: json.dumps([[a, b] for a, b in p])
    res = {"no reference": ops.fdesign('EXEC_DEFAULT', objects=names([o])), "nothing": ops.fdesign('EXEC_DEFAULT', objects="[]", pairs=j((R.name, X.name))),
           "only the references": ops.fdesign('EXEC_DEFAULT', objects=names([R, X]), pairs=j((R.name, X.name))),
           "missing": ops.fdesign('EXEC_DEFAULT', objects=names([o]), pairs=j((R.name, "not there"))), "a curve": ops.fdesign('EXEC_DEFAULT', objects=names([o]), pairs=j((R.name, c.name))),
           "a mesh": ops.fdesign('EXEC_DEFAULT', objects=names([o]), pairs=j((me.name, X.name))), "a point": ops.fdesign('EXEC_DEFAULT', objects=names([o]), pairs=j((flat.name, X.name))),
           "a mesh to change": ops.fdesign('EXEC_DEFAULT', objects=names([me]), pairs=j((R.name, X.name)))}
    case("Wrong or missing inputs: refused, nothing changed", all(r == {'CANCELLED'} for r in res.values()) and np.abs(geo(o) - was).max() == 0, res)
    r = run([o], (R, R))
    e = np.abs(at(world(o)) - at((*g[:6], [tuple(x * k for x in p) for p in g[6]], None))).max()
    case("The same surface as both references: nothing moves, nothing is raised", r == {'FINISHED'} and e < 1e-4 and world(o)[:2] == g[:2], (r, e, world(o)[:2]))
    P = at(world(o))
    r = run([o], (R, X), factor=0.0)
    case("Factor 0: nothing moves", np.abs(at(world(o)) - P).max() < 1e-4 and world(o)[:2] == g[:2], (r, np.abs(at(world(o)) - P).max(), world(o)[:2]))
    r = run([o], (R, X), max_degree=1, tolerance=1e-7 * k)
    case("Max. Degree 1 and a tolerance out of reach: finite", np.isfinite(at(world(o))).all(), (r, o.get("sc_report")))
    # folded reference: finite or refused
    fold = srf("fold", sheet(lambda u, v: (200 * math.sin(3 * u), 300 * v - 150, 100 * math.cos(3 * u))))
    mod = srf("fmod", sheet(lambda u, v: (200 * math.sin(3 * u), 300 * v - 150, 150 * math.cos(3 * u))))
    p = srf("p", g)
    r = run([p], (fold, mod))
    case("A strongly curved reference: finite or refused", np.isfinite(at(world(p))).all() and np.abs(at(world(p))).max() < 3000, (r, np.abs(at(world(p))).max(), p.get("sc_report")))
    clean(before)


def t_far():
    """200 m from the origin: within what single precision leaves there."""
    S, T = bent()
    d = np.array([2e5, -1e5, 5e4])
    far = lambda Z: turned(Z, np.array(Matrix.Translation(tuple(d))))
    R, X, o = srf("ref", far(S)), srf("mod", far(T)), srf("o", far(turned(plate(), np.array(Matrix.Translation((-50, 0, 25))))))
    was = world(o)
    r = run([o], (R, X))
    e, n = off_law(o, was, world(R), world(X))
    case("230 m from the origin: at its place", r == {'FINISHED'} and e < 0.05 and n > 20, (r, e, n))
    clean(before)


BLOCKS = (("kinds", t_kinds), ("shapes", t_shapes), ("curves", t_curves), ("places", t_places), ("references", t_references), ("many", t_many), ("files", t_files),
          ("layers", t_layers), ("history", t_history), ("undo", t_undo), ("wrong", t_wrong), ("far", t_far))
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
    log(f"{nm} {time.time() - t0:.1f} s")

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
clean(before)
for c in [c for c in bpy.data.collections if c.name not in before_cols]:
    bpy.data.collections.remove(c)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
