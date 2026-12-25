# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Contact Analysis (Evaluate > Contact Analysis, contact.py) on harder inputs: trimmed floors and ceilings, closed and
periodic surfaces, poles, reversed visual orientation, turned / scaled / mirrored / parented objects, surfaces and meshes mixed, meshes with
flipped, missing or modified normals, symmetric layers, Mirror Display, hidden and templated objects, objects deleted, renamed, moved,
trimmed again, undone while the shade is on, other shades, a second scene, save and reload, very large and very small values:

    python dev/run_checks.py --both --script dev/stress_contact.py          (STRESS_ONLY=trims,poles: some blocks)
    python dev/run_checks.py --both --window --script dev/stress_contact.py  (the undo block needs a window)

The colours are read from the displays; what they should be is worked out here from plain geometry (distances to rectangles with holes,
spheres, tori, cylinders). Prints STRESS PASS / STRESS FAIL per case and removes what it made. Speed: dev/speed_contact.py."""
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
k = G["k"]
ops = bpy.ops.surfcore
ca = sys.modules[M + ".contact"]
visual = sys.modules[M + ".visual"]
OUT = []
ONLY = [s for s in os.environ.get("STRESS_ONLY", "").split(",") if s]
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress.log")
PROPS = ("surfcore_contact_set", "surfcore_contact_sphere", "surfcore_contact_radius", "surfcore_contact_angle")
K1 = [0.0, 0.0, 1.0, 1.0]
w = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w, 1, w, 1, w, 1, w, 1]
HALF, HALF_W = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1)], [1, w, 1, w, 1]          # a half circle from pole to pole
HALF_K = [0.0] * 3 + [0.5] * 2 + [1.0] * 3
KEEP = {p: getattr(bpy.context.scene, p) for p in PROPS}
BEFORE = {o.name for o in bpy.data.objects}


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def scene():
    return bpy.context.scene


# --------------------------------------------------------------------------- parts (all lengths in mm)

def srf(name, S, M4=None, loops=None):
    du, dv, ku, kv, nu, nv, P, W = S
    ob = root.create_cage("SC_" + name, (du, dv, ku, kv, nu, nv, [tuple(c * k for c in p) for p in P], W), [bpy.context.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    if M4 is not None:
        place(ob, M4)
    return ob


def place(ob, M4):
    """matrix_world from a matrix in mm."""
    M4 = np.array(M4, dtype=float).copy()
    M4[:3, 3] *= k
    ob.matrix_world = Matrix(M4.tolist())


def frame(o, x, y):
    x, y = np.array(x, float), np.array(y, float)
    M4 = np.eye(4)
    M4[:3, 0], M4[:3, 1], M4[:3, 2], M4[:3, 3] = x, y, np.cross(x, y), o
    return M4


def rect(name, x0, x1, y0, y1, z, holes=(), up=True, M4=None):
    """A flat surface with its normal up (or down); holes: polygons in mm. Returns (object, distance function of world points in mm)."""
    P = [(x, y, z) for x in (x0, x1) for y in (y0, y1)]
    uv = lambda p: ((p[0] - x0) / (x1 - x0), (p[1] - y0) / (y1 - y0))
    if not up:
        P = [(x, y, z) for y in (y0, y1) for x in (x0, x1)]
        uv = lambda p: ((p[1] - y0) / (y1 - y0), (p[0] - x0) / (x1 - x0))
    outer = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    loops = [[uv(p) for p in lp] for lp in [outer] + [list(h) for h in holes]] if holes else None
    ob = srf(name, (1, 1, K1, K1, 2, 2, P, None), M4, loops)
    return ob, flat([outer] + [list(h) for h in holes], z, M4)


def flat(loops, z=0.0, M4=None):
    """Distance to a flat region (even-odd of its loops) in the plane z of the frame M4 (turned, moved, scaled evenly, mirrored)."""
    M4 = np.eye(4) if M4 is None else np.array(M4, float)
    s = abs(np.linalg.det(M4[:3, :3])) ** (1 / 3)
    A = [np.array(lp, float) for lp in loops]

    def dist(C):
        Q = np.linalg.solve(M4[:3, :3], (np.asarray(C, float) - M4[:3, 3]).T).T
        x, y = Q[:, 0], Q[:, 1]
        ins, d = np.zeros(len(Q), bool), np.full(len(Q), np.inf)
        for lp in A:
            for a, b in zip(lp, np.roll(lp, -1, axis=0)):
                if a[1] != b[1]:
                    ins ^= ((a[1] > y) != (b[1] > y)) & (x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0])
                e = b - a
                t = np.clip(((x - a[0]) * e[0] + (y - a[1]) * e[1]) / (e @ e), 0, 1)
                d = np.minimum(d, np.hypot(x - a[0] - t * e[0], y - a[1] - t * e[1]))
        return s * np.hypot(np.where(ins, 0.0, d), Q[:, 2] - z)
    return dist


def ball(name, r, M4=None):
    """A sphere, normal outwards (rational, poles at both ends of V)."""
    P = [(r * a * x, r * a * y, r * b) for x, y in ROUND for a, b in HALF]
    return srf(name, (2, 2, RING, HALF_K, 9, 5, P, [p * q for p in RW for q in HALF_W]), M4)


def torus(name, R, r, M4=None):
    P = [((R + r * a) * x, (R + r * a) * y, r * b) for x, y in ROUND for a, b in ROUND]
    return srf(name, (2, 2, RING, RING, 9, 9, P, [p * q for p in RW for q in RW]), M4)


def tube(name, r, h, M4=None):
    P = [(r * x, r * y, z) for x, y in ROUND for z in (0.0, h)]
    return srf(name, (2, 1, RING, K1, 9, 2, P, [a for a in RW for _ in range(2)]), M4)


def mesh(name, V, F, M4=None, E=()):
    me = bpy.data.meshes.new("SC_" + name)
    me.from_pydata([tuple(c * k for c in v) for v in V], list(E), F)
    me.update()
    ob = bpy.data.objects.new("SC_" + name, me)
    scene().collection.objects.link(ob)
    if M4 is not None:
        place(ob, M4)
    return ob


def grid(name, x0, x1, y0, y1, z, nx=1, ny=1, up=True, M4=None):
    V = [(x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny, z) for i in range(nx + 1) for j in range(ny + 1)]
    F = [(i * (ny + 1) + j, (i + 1) * (ny + 1) + j, (i + 1) * (ny + 1) + j + 1, i * (ny + 1) + j + 1) for i in range(nx) for j in range(ny)]
    return mesh(name, V, F if up else [f[::-1] for f in F], M4)


# --------------------------------------------------------------------------- running and reading

def flush():
    """The view layer updated and the analysis' pause over (timers do not run while a script does)."""
    bpy.context.view_layer.update()
    if ca.STATE["timer"]:
        if bpy.app.timers.is_registered(ca._again):
            bpy.app.timers.unregister(ca._again)
        ca._again()
        bpy.context.view_layer.update()


def pick(obs):
    G["pick"](obs)


def analysis(obs, sphere=100.0, radius=1.0, angle=None):
    bpy.context.view_layer.update()
    pick(obs)
    kw = {} if angle is None else {"angle": angle}
    r = ops.contact_analysis('EXEC_DEFAULT', sphere=sphere * k, radius=radius * k, **kw)
    if r != {'FINISHED'}:
        raise RuntimeError(f"Contact Analysis: {r}")
    flush()
    return r


def shown(ob):
    """(points in mm, class per point: 0 blue-gray, 1 green, 2 red) as shown on the display or mesh."""
    disp = root.display_child(ob) if "sc_surface" in ob else ob
    me = disp.data
    c = np.empty(4 * len(me.vertices), np.float32)
    me.color_attributes[ca.COLOR_ATTR].data.foreach_get("color", c)
    if not ca_shows(ob):
        raise RuntimeError(f"{ob.name} does not show the analysis")
    ref = ca._lin(np.array([ca.NO_FIT, ca.FIT, ca.SHARP]))
    cls = np.argmin(((c.reshape(-1, 4)[:, None, :3] - ref[None]) ** 2).sum(2), axis=1)
    A = np.array(disp.matrix_world)
    co = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", co)
    return (co.reshape(-1, 3) @ A[:3, :3].T + A[:3, 3]) / k, cls


def ca_shows(ob):
    disp = root.display_child(ob) if "sc_surface" in ob else ob
    return any(s.material is not None and s.material.name == ca.MAT_NAME for s in disp.material_slots)


def agrees(ob, normal, sphere, dists, both=True, tol=0.03):
    """Do the colours of a flat part agree with a sphere resting on its side `normal`, kept off by the parts `dists`?
    both: some points fit and some do not. (ok, numbers)"""
    P, cls = shown(ob)
    C = P + sphere * np.array(normal, float)
    d = np.full(len(P), 1e30)
    for f in dists:
        d = np.minimum(d, f(C))
    sure = np.abs(d - sphere) > tol
    off = int(np.count_nonzero((cls > 0)[sure] != (d > sphere)[sure]))
    n = (len(P), int(np.count_nonzero(cls == 0)), int(np.count_nonzero(cls == 1)), int(np.count_nonzero(cls == 2)))
    return off == 0 and (not both or (n[1] > 0 and n[2] + n[3] > 0)), {"off": off, "points, 0, 1, 2": n}


def all_are(ob, c):
    _P, cls = shown(ob)
    return bool(np.all(cls == c)), {i: int(np.count_nonzero(cls == i)) for i in range(3)}


def wipe():
    """Switch the shade off, remove what a block made, the settings as they were."""
    sc_ = scene()
    if sc_.surfcore_contact:
        sc_.surfcore_contact = False
    for p, v in KEEP.items():
        setattr(sc_, p, v)
    for o in [o for o in bpy.data.objects if o.name not in BEFORE]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass
    if ca.STATE["timer"] and bpy.app.timers.is_registered(ca._again):
        bpy.app.timers.unregister(ca._again)
    ca.STATE["timer"] = False


SQUARE = lambda x0, x1, y0, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# --------------------------------------------------------------------------- blocks
def trims():
    disc = [(150 + 40 * math.cos(a), 150 + 40 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 48, endpoint=False)]
    floor, _ = rect("t_floor", 0, 300, 0, 300, 0)
    for nm, holes in (("a square hole 260 x 240", [SQUARE(20, 280, 30, 270)]), ("a round hole r 40", [disc]),
                      ("two holes", [SQUARE(10, 140, 10, 290), SQUARE(160, 290, 10, 290)])):
        roof, d = rect("t_roof", -40, 320, -20, 320, 150, holes)
        analysis([floor, roof])
        ok, info = agrees(floor, (0, 0, 1), 100, [d], both=nm[0:3] == "a s")
        case(f"A floor under a ceiling with {nm}: the part cut away does not block", ok, info)
        ok, info = all_are(roof, 1)
        case(f"... the ceiling with {nm} itself fits", ok, info)
        root.display_child(roof) and bpy.data.objects.remove(root.display_child(roof))
        bpy.data.objects.remove(roof)
    # a ceiling trimmed to a small island: only the island blocks
    P = [(x, y, 150) for x in (-40, 320) for y in (-40, 320)]
    isl = SQUARE(100, 180, 60, 90)
    roof = srf("t_island", (1, 1, K1, K1, 2, 2, P, None), None, [[((x + 40) / 360, (y + 40) / 360) for x, y in isl]])
    analysis([floor, roof])
    ok, info = agrees(floor, (0, 0, 1), 100, [flat([isl], 150)])
    case("A floor under a ceiling trimmed to an island 80 x 30: only the island blocks", ok, info)
    # a trimmed floor over a lower one: the sphere passes the hole where the hole is far enough on every side
    top, d_top = rect("t_top", 1000, 1300, 0, 300, 0, [SQUARE(1060, 1250, 50, 260)])
    low, d_low = rect("t_low", 1000, 1300, 0, 300, -20)
    analysis([top, low])
    ok, info = agrees(low, (0, 0, 1), 100, [d_top])
    case("A floor 20 below a hole of 190 x 210: a 100 mm sphere fits 60 mm from the hole's border", ok, info)
    ok, info = agrees(top, (0, 0, 1), 100, [d_low], both=False)
    case("... and rests on the hole's border without meeting the floor below", ok, info)
    # trim border against another surface: a plug 0 / 0.2 mm off in height in the hole, and at 5 degrees
    plug, _ = rect("t_plug", 1060, 1250, 50, 260, 0)
    analysis([top, plug])
    a, i1 = all_are(top, 1)
    b, i2 = all_are(plug, 1)
    case("A plug flush in the hole: no sharp edge along the trim", a and b, (i1, i2))
    t = math.tan(math.radians(5))
    bpy.data.objects.remove(root.display_child(plug))
    bpy.data.objects.remove(plug)
    bent = srf("t_bent", (1, 1, K1, K1, 2, 2, [(1060, 50, 0), (1060, 260, 0), (1250, 50, -190 * t), (1250, 260, -190 * t)], None))
    analysis([top, bent])
    P, cls = shown(top)
    on = (np.abs(P[:, 0] - 1060) < 1e-3) & (P[:, 1] > 49.999) & (P[:, 1] < 260.001)
    near = np.hypot(np.maximum(0, np.maximum(50 - P[:, 1], P[:, 1] - 260)), P[:, 0] - 1060) < 0.5
    case("A plug bent down by 5 degrees along one side of the hole: red along that side only", on.any() and np.all(cls[on] == 2)
         and np.all(cls[~near] != 2), (int(on.sum()), int((cls == 2).sum())))


def closed():
    b = ball("c_ball", 50)
    n = lambda P, c=(0, 0, 0): (P - c) / np.linalg.norm(P - c, axis=1)[:, None]
    _d, P, N, *_ = ca.samples(b)
    outward = bool(np.mean(np.einsum("ij,ij->i", N, n(P / k))) > 0)
    case("(the test's sphere has its normal outwards, also at its poles)", outward and np.all(np.einsum("ij,ij->i", N, n(P / k)) > 0.999),
         float(np.einsum("ij,ij->i", N, n(P / k)).min()))
    analysis([b], 100, 40)
    r1 = all_are(b, 1)
    analysis([b], 100, 60)
    r2 = all_are(b, 2)
    case("A sphere r 50 from outside: fits everywhere, also at the poles; Radius 40 green, 60 red", r1[0] and r2[0], (r1, r2))
    visual.set_opposite(b, True)
    res = {}
    for s in (20.0, 49.0, 51.0, 100.0, 400.0):
        analysis([b], s, 40)
        res[s] = all_are(b, 1 if s < 50 else 0)
    case("The same from inside (visual orientation reversed): spheres up to 50 fit, larger ones do not", all(r[0] for r in res.values()), res)
    analysis([b], 49, 50.5)
    r = all_are(b, 2)
    case("... Radius 50.5 from inside: red everywhere", r[0], r)
    # turned and mirrored: the poles stay on the side of the rest
    for nm, S in (("mirrored", (-1, 1, 1)), ("mirrored and scaled by 2", (2, -2, 2)), ("turned by scale -1 in all axes", (-1, -1, -1))):
        c = ball("c_mirr", 50, np.diag([*S, 1.0]) + np.array([[0, 0, 0, 500.0], [0] * 4, [0] * 4, [0] * 4]))
        bpy.context.view_layer.update()
        _d, P, N, *_ = ca.samples(c)
        s = np.einsum("ij,ij->i", N, n(P / k, np.array([500.0, 0, 0])))
        case(f"A {nm} sphere: all its points on one side of it, along its radius", np.all(s > 0.999) or np.all(s < -0.999), (float(s.min()), float(s.max())))
        for ch in list(c.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(c)
    # a torus R 100, r 30: the distance of any point to it
    t = torus("c_torus", 100, 30, frame((1000, 0, 0), (1, 0, 0), (0, 1, 0)))

    def d_torus(C):
        q = C - np.array([1000.0, 0, 0])
        return np.abs(np.hypot(np.hypot(q[:, 0], q[:, 1]) - 100, q[:, 2]) - 30)
    bpy.context.view_layer.update()
    _d, P, N, *_ = ca.samples(t)
    q = P / k - np.array([1000.0, 0, 0])
    ring = np.stack([q[:, 0], q[:, 1], 0 * q[:, 0]], 1)
    ring *= 100 / np.linalg.norm(ring, axis=1)[:, None]
    sgn = np.sign(np.einsum("ij,ij->i", N, q - ring).mean())
    res = {}
    for s in (20.0, 60.0, 80.0, 150.0, 2000.0):
        for side in (1, -1):
            visual.set_opposite(t, side != sgn)
            analysis([t], s, 0)
            _Pd, cls = shown(t)
            nn = side * (q - ring) / 30.0
            d = d_torus(P / k + s * nn)
            sure = np.abs(d - s) > 0.05
            res[(s, side)] = (int(np.count_nonzero((cls > 0)[sure] != (d > s)[sure])), int((cls == 0).sum()), int((cls == 1).sum()))
    case("A torus R 100 r 30 from outside and inside, spheres 20 to 2000: as its distance function", all(r[0] == 0 for r in res.values())
         and res[(80.0, 1)][1] and res[(80.0, 1)][2], res)
    # a closed cylinder from inside with a hole in its wall, open at the ends
    y = tube("c_tube", 60, 400, frame((0, 1000, 0), (1, 0, 0), (0, 1, 0)))
    bpy.context.view_layer.update()
    _d, P, N, *_ = ca.samples(y)
    q = P / k - np.array([0, 1000.0, 0])
    if np.einsum("ij,ij->i", N, q * (1, 1, 0)).mean() > 0:
        visual.set_opposite(y, True)
    res = {}
    for s, c in ((40.0, 1), (59.0, 1), (61.0, 0), (90.0, 0)):
        analysis([y], s, 1)
        res[s] = all_are(y, c)
    case("A closed cylinder r 60 from inside: spheres below 60 fit, above do not", all(r[0] for r in res.values()), res)


def periodic():
    K = [float(i) - 3 for i in range(12)]              # cubic, 5 + 3 CVs, uniform, unclamped: a closed ring
    ang = [2 * math.pi * i / 5 for i in range(5)]
    ring = [(80 * math.cos(a), 80 * math.sin(a)) for a in ang]
    ring += ring[:3]
    P = [(x, y, z) for x, y in ring for z in (0.0, 200.0)]
    p = srf("p_ring", (3, 1, K, K1, 8, 2, P, None))
    analysis([p], 10, 0)
    _P, c0 = shown(p)
    visual.set_opposite(p, True)
    analysis([p], 10, 0)
    _P, c1 = shown(p)
    # inside the ring its smallest radius decides; measured on a dense polygon of its section
    u = np.linspace(0, 5, 4001)
    c = np.array([root.sc.surface_eval((3, 1, K, K1, 8, 2, P, None), [(float(x), 0.5)])[0][0] for x in u])[:, :2]
    d1, d2 = np.gradient(c, u, axis=0), np.gradient(np.gradient(c, u, axis=0), u, axis=0)
    rad = np.linalg.norm(d1, axis=1) ** 3 / np.maximum(np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]), 1e-12)
    rmin = float(rad[5:-5].min())
    analysis([p], 0.95 * rmin, 0)
    ok1 = all_are(p, 1)
    visual.set_opposite(p, False)
    analysis([p], 1000, 0)
    ok2 = all_are(p, 1)
    case("An unclamped (periodic) ring: convex outside fits any sphere, inside one just below its smallest radius",
         np.all(c0 == 1) and np.all(c1 == 1) and ok1[0] and ok2[0], (rmin, ok1, ok2))
    visual.set_opposite(p, True)
    analysis([p], 1.2 * float(rad[5:-5].max()), 0)
    r = all_are(p, 0)
    case("... inside, one larger than its largest radius: nowhere", r[0], r)


def placed():
    """A floor and a ceiling with a hole in objects that are turned, scaled, mirrored, parented: the same picture as in place."""
    c, s = math.cos(0.6), math.sin(0.6)
    turn = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    for nm, A in (("turned and moved", turn), ("scaled by 2.5", 2.5 * np.eye(3)), ("scaled by 0.01", 0.01 * np.eye(3)),
                  ("mirrored", np.diag([-1.0, 1, 1])), ("mirrored, turned, scaled by 3", 3 * turn @ np.diag([1.0, 1, -1]))):
        M4 = np.eye(4)
        M4[:3, :3], M4[:3, 3] = A, (700, -300, 90)
        f, d_f = rect("p_floor", 0, 300, 0, 300, 0, M4=M4)
        r, d_r = rect("p_roof", -40, 320, -20, 320, 150, [SQUARE(20, 280, 30, 270)], M4=M4)
        g = grid("p_mesh", 400, 500, 0, 100, 150, 2, 2, M4=M4)
        d_g = flat([SQUARE(400, 500, 0, 100)], 150, M4)
        size = abs(np.linalg.det(A)) ** (1 / 3)
        flip = np.sign(np.linalg.det(A))
        nrm = flip * A[:, 2] / np.linalg.norm(A[:, 2])         # du x dv of the mirrored CVs
        n0 = nrm if flip > 0 else -nrm                          # towards the ceiling
        if flip < 0:
            visual.set_opposite(f, True)
        analysis([f, r, g], 100 * size, 1 * size)
        ok, info = agrees(f, n0, 100 * size, [d_r, d_g], tol=0.03 * size)
        case(f"A floor, a ceiling with a hole and a mesh ceiling {nm}: as measured by hand", ok, info)
        # the mesh as the floor: its side is the one Blender shows (a mirrored mesh keeps it)
        fm = grid("p_fmesh", 0, 300, 0, 300, 0, 12, 12, M4=M4)
        analysis([fm, r], 100 * size, 1 * size)
        ok, info = agrees(fm, A[:, 2] / np.linalg.norm(A[:, 2]), 100 * size, [d_r], tol=0.03 * size)
        case(f"... a mesh floor {nm}", ok, info)
        for o in (f, r, g, fm):
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    # parented, the parent turned and scaled, and moved afterwards
    e = bpy.data.objects.new("SC_empty", None)
    scene().collection.objects.link(e)
    f, d_f = rect("p_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("p_roof", 0, 100, 0, 300, 150)
    f.parent, r.parent = e, e
    e.scale = (2, 2, 2)
    e.rotation_euler = (0.4, 0.2, 1.0)
    analysis([f, r], 200)
    M4 = np.array(f.matrix_world)
    M4[:3, 3] /= k
    ok, info = agrees(f, M4[:3, 2] / 2, 200, [flat([SQUARE(0, 100, 0, 300)], 150, M4)])
    case("Floor and ceiling under a turned parent scaled by 2", ok, info)
    e.scale = (1, 1, 1)
    flush()
    M4 = np.array(f.matrix_world)
    M4[:3, 3] /= k
    ok, info = agrees(f, M4[:3, 2], 200, [flat([SQUARE(0, 100, 0, 300)], 150, M4)])
    case("... the parent's scale back to 1: analysed again", ok, info)
    # a mesh sphere scaled unevenly: an ellipsoid, convex: fits everywhere outside
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=50 * k, location=(0, 0, 2000 * k))
    m = bpy.context.active_object
    m.name = "SC_ell"
    m.scale = (3, 1, 0.5)
    analysis([m], 100)
    r0 = all_are(m, 1)
    m.scale = (-3, 1, 0.5)
    analysis([m], 100)
    r1 = all_are(m, 1)
    case("A mesh ellipsoid (scale 3, 1, 0.5; also mirrored) from outside: fits everywhere", r0[0] and r1[0], (r0, r1))


def meshes():
    f = grid("m_floor", 0, 300, 0, 300, 0, 30, 30)
    # an L-shaped face (one polygon with a corner inwards)
    ell = [(0, 0), (260, 0), (260, 60), (60, 60), (60, 280), (0, 280)]
    r = mesh("m_ell", [(x, y, 150) for x, y in ell], [tuple(range(6))])
    analysis([f, r])
    ok, info = agrees(f, (0, 0, 1), 100, [flat([ell], 150)])
    case("A mesh floor under one L-shaped face: only the L blocks", ok, info)
    s, d_s = rect("m_srf", 0, 300, 0, 300, 0.0)
    f.location.z = 1000 * k
    analysis([s, r])
    ok, info = agrees(s, (0, 0, 1), 100, [flat([ell], 150)])
    case("A surface under the same mesh face", ok, info)
    f.location.z = 0
    # flipped normals: the sphere lies below
    f.data.flip_normals()
    analysis([f, r])
    a = all_are(f, 1)
    case("The mesh floor with its normals flipped: the sphere lies below, fits everywhere", a[0], a)
    f.data.flip_normals()
    flush()
    ok, info = agrees(f, (0, 0, 1), 100, [flat([ell], 150)])
    case("... flipped back while the shade is on: analysed again", ok, info)
    # broken geometry: zero-area faces, loose points and edges, nothing but points, an empty mesh
    V = [(0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0), (50, 50, 60), (50, 50, 60), (50, 50, 60), (300, 0, 0), (310, 0, 0), (500, 0, 0)]
    bad = mesh("m_bad", V, [(0, 1, 2, 3), (4, 5, 6)], E=[(7, 8)])
    dots = mesh("m_dots", [(0, 0, 50), (10, 0, 50)], [])
    none = mesh("m_none", [], [])
    err = None
    try:
        analysis([bad, dots, none, s], 40)
        _P, c = shown(bad)
    except Exception as e:
        err, c = traceback.format_exc(limit=5), None
    case("A mesh with a face of no area, loose edges and points, one of points only, an empty one: no exception", err is None, err)
    if c is not None:
        case("... the four corners of its good face fit", np.all(c[:4] == 1), c.tolist())
    for o in (bad, dots, none):
        bpy.data.objects.remove(o)
    # modifiers: what is shown counts
    bpy.ops.mesh.primitive_cube_add(size=300 * k, location=(1000 * k, 0, 0))
    q = bpy.context.active_object
    q.name = "SC_sub"
    q.data.flip_normals()
    q.modifiers.new("s", 'SUBSURF').levels = 6              # (facets below 1 degree: a sphere resting in a mesh's hollow meets the facets beside it)
    bpy.context.view_layer.update()
    ev = q.evaluated_get(bpy.context.evaluated_depsgraph_get())
    E = np.array([tuple(q.matrix_world @ v.co) for v in ev.data.vertices]) / k
    c0 = np.array([1000.0, 0, 0])
    inner = float(np.linalg.norm(E - c0, axis=1).min())
    analysis([q], 0.6 * inner, 0)
    a = all_are(q, 1)
    case("A cube with Subdivision Surface from inside: a sphere 0.6 of its size fits at every point of the shown surface", a[0], (inner, a))
    analysis([q], 1.5 * inner, 0)
    a = all_are(q, 0)
    case("... one of 1.5 times its size nowhere", a[0], a)
    m = grid("m_mirr", 0, 100, 0, 300, 150, 1, 3)
    m.modifiers.new("m", 'MIRROR').use_axis = (True, False, False)
    m.location.x = 400 * k
    m.data.update()
    wide = grid("m_wide", 0, 800, 0, 300, 0, 80, 10)
    analysis([wide, m])
    ok, info = agrees(wide, (0, 0, 1), 100, [flat([SQUARE(300, 500, 0, 300)], 150)])
    case("A mesh ceiling with a Mirror modifier: both halves block", ok, info)
    m.modifiers["m"].show_viewport = False
    m.update_tag()
    flush()
    ok, info = agrees(wide, (0, 0, 1), 100, [flat([SQUARE(400, 500, 0, 300)], 150)])
    case("... the modifier switched off while the shade is on: analysed again", ok, info)


def mesh_edges():
    """Sharp edges between meshes and surfaces, mirrored ones too."""
    res = {}
    mir = np.diag([-1.0, 1, 1, 1])
    for nm, make in (("surface | mesh", lambda: (rect("e_a", 0, 100, 0, 100, 0)[0], grid("e_b", 100, 200, 0, 100, 0, 4, 4))),
                     ("mesh | mesh", lambda: (grid("e_a", 0, 100, 0, 100, 0, 4, 4), grid("e_b", 100, 200, 0, 100, 0, 4, 4))),
                     ("mesh | mirrored mesh", lambda: (grid("e_a", 0, 100, 0, 100, 0, 4, 4), grid("e_b", -200, -100, 0, 100, 0, 4, 4, M4=mir))),
                     ("surface | mirrored mesh", lambda: (rect("e_a", 0, 100, 0, 100, 0)[0], grid("e_b", -200, -100, 0, 100, 0, 4, 4, M4=mir)))):
        a, b = make()
        analysis([a, b], 20, 1)
        res[nm] = (all_are(a, 1), all_are(b, 1))
        for o in (a, b):
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    case("Two flat parts side by side in one plane (surface, mesh, mirrored mesh): no sharp edge", all(x[0] and y[0] for x, y in res.values()), res)
    a, _ = rect("e_a", 0, 100, 0, 100, 0)
    t = math.radians(30)
    b = mesh("e_b", [(100, 0, 0), (100 + 100 * math.cos(t), 0, -100 * math.sin(t)), (100 + 100 * math.cos(t), 100, -100 * math.sin(t)), (100, 100, 0)],
             [(0, 1, 2, 3)])
    analysis([a, b], 20, 1)
    P, c = shown(a)
    on = np.abs(P[:, 0] - 100) < 1e-3
    _P, cb = shown(b)
    case("A surface and a mesh meeting at 30 degrees: red along the common edge, on both", np.all((c == 2) == on) and cb.tolist() == [2, 1, 1, 2],
         (int((c == 2).sum()), int(on.sum()), cb.tolist()))
    scene().surfcore_contact_angle = 31.0
    a1, a2 = all_are(a, 1), all_are(b, 1)
    case("... Triangulation Angle Tolerance 31: none", a1[0] and a2[0], (a1, a2))
    scene().surfcore_contact_angle = 0.0
    P, c = shown(a)
    case("... tolerance 0: the same edge, nothing else", np.all((c == 2) == on), int((c == 2).sum()))


def symmetry():
    ls, sd = sys.modules[M + ".layersymm"], sys.modules[M + ".symmdisp"]
    col = bpy.data.collections.new("SC_layer")
    scene().collection.children.link(col)
    f, _ = rect("s_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("s_roof", 0, 100, 0, 300, 150)
    for o in (f, r, root.display_child(f), root.display_child(r)):
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    analysis([f, r])
    was = shown(f)[1]
    err = None
    try:
        ls.symmetry_on(scene(), col, "Y")
        flush()
        same = np.array_equal(was, shown(f)[1])
        r.location.x += 100 * k
        flush()
        ok, info = agrees(f, (0, 0, 1), 100, [flat([SQUARE(100, 200, 0, 300)], 150)])
        ls.symmetry_off(col)
        flush()
    except Exception:
        err, same, ok, info = traceback.format_exc(limit=5), False, False, None
    case("Symmetry switched on and off on the layer: the colours stay, a moved ceiling is followed", same and ok and err is None, (err, same, info))
    r.location.x = 0
    flush()
    try:
        pick([f, r])
        ops.mirror_display('EXEC_DEFAULT')
        flush()
        same = np.array_equal(was, shown(f)[1])
        disp = root.display_child(f)
        pic = [p for p in sd.pictures(scene()).values()]
        r.location.x += 100 * k
        flush()
        ok, info = agrees(f, (0, 0, 1), 100, [flat([SQUARE(100, 200, 0, 300)], 150)])
        in_mesh = [m.name for m in disp.data.materials if m is not None]
        pick([f, r])
        r2 = ops.contact_analysis('EXEC_DEFAULT', sphere=100 * k)
        names = ca.names_of(scene())
        scene().surfcore_contact = False
        after = [m.name for m in disp.data.materials if m is not None]
        pick([f, r])
        ops.mirror_display('EXEC_DEFAULT')
        err = None
    except Exception:
        err, same, ok, info, pic, in_mesh, names, after = traceback.format_exc(limit=5), False, False, None, [], [], [], []
    case("Mirror Display with the shade on: the picture shows it too (material in the mesh), goes with it; the pictures are not analysed",
         err is None and same and ok and len(pic) == 2 and in_mesh == [ca.MAT_NAME] and ca.MAT_NAME not in after and sorted(names) == sorted([f.name, r.name]),
         (err, same, info, len(pic), in_mesh, after, names))
    bpy.data.collections.remove(col)


def hidden():
    f, _ = rect("h_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("h_roof", 0, 100, 0, 300, 150)
    analysis([f, r])
    res = {}
    r.hide_set(True)
    root.display_child(r).hide_set(True)
    flush()
    res["hidden"] = agrees(f, (0, 0, 1), 100, [d_r])
    r.hide_set(False)
    root.display_child(r).hide_set(False)
    pick([r])
    ops.toggle_template('EXEC_DEFAULT')
    flush()
    res["template"] = agrees(f, (0, 0, 1), 100, [d_r])
    pick([r])
    ops.toggle_template('EXEC_DEFAULT')
    flush()
    res["back"] = agrees(f, (0, 0, 1), 100, [d_r])
    case("The ceiling hidden, a template, shown again: it was picked, so it still blocks; no exception", all(v[0] for v in res.values()), res)


def life():
    f, _ = rect("l_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("l_roof", 0, 100, 0, 300, 150)
    m = grid("l_mesh", 200, 300, 0, 100, 150, 3, 3)
    d_m = flat([SQUARE(200, 300, 0, 100)], 150)
    up = (0, 0, 1)
    analysis([f, r, m])
    ok, info = agrees(f, up, 100, [d_r, d_m])
    case("A floor, a surface and a mesh above it", ok, info)
    r.location.x += 50 * k
    m.location.z += 20 * k
    flush()
    ok, info = agrees(f, up, 100, [flat([SQUARE(50, 150, 0, 300)], 150), flat([SQUARE(200, 300, 0, 100)], 170)])
    case("Both moved: analysed again", ok, info)
    r.name = "SC_l_roof renamed"
    m.name = "SC_l_mesh renamed"
    flush()
    names = sorted(ca.names_of(scene()))
    r.location.x -= 50 * k
    m.location.z -= 20 * k
    flush()
    ok, info = agrees(f, up, 100, [d_r, d_m])
    case("Both renamed, then moved back: followed under their new names", ok and names == sorted([f.name, r.name, m.name]), (names, info))
    r["sc_trim"] = json.dumps({"loops": [[(0, 0), (1, 0), (1, 1), (0, 1)], [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]]})
    root.rebuild_display(r)
    flush()
    d_t = flat([SQUARE(0, 100, 0, 300), SQUARE(10, 90, 30, 270)], 150)
    ok, info = agrees(f, up, 100, [d_t, d_m])
    case("The ceiling trimmed while the shade is on: its hole counts", ok, info)
    del r["sc_trim"]
    root.rebuild_display(r)
    flush()
    ok, info = agrees(f, up, 100, [d_r, d_m])
    case("... untrimmed again", ok, info)
    # the orientation reversed: the sphere changes sides although no point has moved
    visual.set_opposite(f, True)
    flush()
    a = all_are(f, 1)
    visual.set_opposite(f, False)
    flush()
    ok, info = agrees(f, up, 100, [d_r, d_m])
    case("The floor's visual orientation reversed while the shade is on: fits everywhere below; set back: as before", a[0] and ok, (a, info))
    # controls on and off, a CV moved
    pick([f])
    ops.controls('EXEC_DEFAULT', show=True)
    flush()
    ok1, i1 = agrees(f, up, 100, [d_r, d_m])
    S = root.surface_tuple(r)
    sys.modules[M + ".degree_ui"].write_surface(r, (*S[:6], [(x * 2, y, z) for x, y, z in S[6]], S[7]))
    flush()
    ok2, i2 = agrees(f, up, 100, [flat([SQUARE(0, 200, 0, 300)], 150), d_m])
    S = root.surface_tuple(r)
    sys.modules[M + ".degree_ui"].write_surface(r, (*S[:6], [(x / 2, y, z) for x, y, z in S[6]], S[7]))
    flush()
    pick([f])
    ops.controls('EXEC_DEFAULT', show=False)
    flush()
    ok3, i3 = agrees(f, up, 100, [d_r, d_m])
    case("Controls on the floor; the ceiling's CVs moved to twice its width and back", ok1 and ok2 and ok3, (i1, i2, i3))
    # deleted: it no longer blocks
    for ch in list(r.children):
        bpy.data.objects.remove(ch)
    bpy.data.objects.remove(r)
    flush()
    ok, info = agrees(f, up, 100, [d_m])
    case("The ceiling deleted: the floor is analysed again without it", ok, info)
    pick([m])
    bpy.ops.object.delete('EXEC_DEFAULT')
    flush()
    a = all_are(f, 1)
    case("... the mesh too (Blender's Delete): fits everywhere; the set and the statistics hold the floor only",
         a[0] and ca.names_of(scene()) == [f.name] and ca.STATE["stats"] and ca.STATE["stats"][2] == len(shown(f)[1]),
         (a, ca.names_of(scene()), ca.STATE["stats"]))
    new, _ = rect("l_roof renamed", 0, 100, 0, 300, 150)
    flush()
    a = all_are(f, 1)
    case("... a new surface with the deleted one's name is not part of the analysis", a[0] and not ca_shows(new), a)
    for o in (f, new):
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    flush()
    err = None
    try:
        scene().surfcore_contact_radius = 2 * k
        scene().surfcore_contact = False
    except Exception:
        err = traceback.format_exc(limit=4)
    case("Everything deleted, a setting changed, the shade off: no exception", err is None and ca.STATE["stats"] is None, err)


def shades():
    f, _ = rect("x_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("x_roof", 0, 100, 0, 300, 150)
    m = grid("x_mesh", 0, 300, 400, 700, 0, 10, 10)
    mats = [bpy.data.materials.new("SC_own_a"), bpy.data.materials.new("SC_own_b")]
    for x in mats:
        m.data.materials.append(x)
    m.data.polygons[5].material_index = 1
    own = m.data.color_attributes.new("SC_own", 'FLOAT_COLOR', 'POINT')
    own.data.foreach_set("color", np.tile(np.array([0.2, 0.4, 0.6, 1.0], np.float32), len(m.data.vertices)))
    m.data.color_attributes.active_color = own
    bare = grid("x_bare", 0, 300, 800, 900, 0, 2, 2)
    obs = [f, r, m, bare]

    def as_before():
        return ([s.material.name if s.material else None for s in m.material_slots], [s.link for s in m.material_slots],
                m.data.color_attributes.active_color.name if m.data.color_attributes.active_color else None,
                sorted(a.name for a in m.data.color_attributes), len(bare.material_slots), len(bare.data.color_attributes),
                [ca_shows(o) for o in obs], sorted(x for x in list(m.keys()) + list(bare.keys()) if x.startswith("sc_")))
    was = as_before()
    res = {}
    for other in root.DIAG_SHADES:
        if other == "surfcore_contact" or not hasattr(scene(), other):
            continue
        try:
            analysis(obs)
            on = all(ca_shows(o) for o in obs) and agrees(f, (0, 0, 1), 100, [d_r])[0]
            setattr(scene(), other, True)
            flush()
            off = not scene().surfcore_contact and not any(ca_shows(o) for o in obs)
            scene().surfcore_contact = True
            flush()
            back = not getattr(scene(), other) and all(ca_shows(o) for o in obs) and agrees(f, (0, 0, 1), 100, [d_r])[0]
            scene().surfcore_contact = False
            now = as_before()
            if not (on and off and back and now == was):
                res[other] = (on, off, back, now)
        except Exception:
            res[other] = traceback.format_exc(limit=4)
    case(f"Every other diagnostic shade ({len(root.DIAG_SHADES) - 1}) and back, then off: colours right, materials, slots and the mesh's own active "
         "colours as before", not res, (was, res))
    analysis(obs)
    m.name = "SC_x_mesh renamed"
    flush()
    scene().surfcore_contact = False
    now = as_before()
    case("A coloured mesh renamed, then the shade off: its materials come back", now == was, (was, now))
    analysis([f, m])
    cp = m.copy()
    cp.data = m.data.copy()
    cp.name = "SC_x_copy"
    scene().collection.objects.link(cp)
    flush()
    scene().surfcore_contact = False
    case("A copy of a coloured mesh made while the shade is on: it loses the shade as well", not ca_shows(cp)
         and [s.material.name for s in cp.material_slots] == ["SC_own_a", "SC_own_b"], [s.material.name if s.material else None for s in cp.material_slots])
    analysis([f, m, bare])
    analysis([f, r])
    now = as_before()
    case("Run again with other picks: a mesh no longer in the set gets its materials back", now[:6] == was[:6] and now[6] == [True, True, False, False]
         and now[7] == was[7], (was, now))
    scene().surfcore_contact = False
    for x in mats:
        bpy.data.materials.remove(x)


def surfaces_dropped():
    f, _ = rect("y_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("y_roof", 0, 100, 0, 300, 150)
    analysis([f, r])
    analysis([r])
    case("Run again without a surface of the set before: it gets its own look back", ca_shows(r) and not ca_shows(f), (ca_shows(r), ca_shows(f)))
    # a display made again although nothing has changed: its colours come back
    analysis([f, r])
    root.rebuild_display(f, full=False)
    flush()
    ok, info = agrees(f, (0, 0, 1), 100, [d_r])
    case("A display made again (with fewer points) while the shade is on: coloured again", ok, info)
    # flat because of its scale
    m = grid("y_flat", 0, 100, 0, 100, 0, 3, 3)
    err = None
    try:
        m.scale = f.scale = (1, 1, 0)
        analysis([m, f, r])
        m.scale = f.scale = (0, 0, 0)
        analysis([m, f, r])
    except Exception:
        err = traceback.format_exc(limit=5)
    case("A surface and a mesh scaled to nothing: no exception", err is None, err)
    # Duplicate Object's instances have no geometry of their own: left out, and said so
    f.scale = (1, 1, 1)
    pick([r])
    seen = {o.name for o in bpy.data.objects}
    ops.duplicate_object('EXEC_DEFAULT', geometry_type="INSTANCE", translation=(200 * k, 0, 0))
    inst = [o for o in bpy.data.objects if o.name not in seen and "sc_instance" in o]
    scene().surfcore_contact = False
    analysis([f, r] + inst)
    ok, info = agrees(f, (0, 0, 1), 100, [d_r])
    names = ca.names_of(scene())
    scene().surfcore_contact = False
    pick(inst)
    alone = ops.contact_analysis('EXEC_DEFAULT', sphere=100 * k)
    case("A picked instance is left out of the set (alone: nothing to examine)", len(inst) == 1 and ok and names == sorted([f.name, r.name])
         and alone == {'CANCELLED'}, (len(inst), info, names, alone))
    scene().surfcore_contact = False


def scenes():
    f, _ = rect("n_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("n_roof", 0, 100, 0, 300, 150)
    analysis([f, r])
    s1 = scene()
    s2 = bpy.data.scenes.new("SC_second")
    s2.unit_settings.scale_length = s1.unit_settings.scale_length
    win = bpy.context.window_manager.windows[0] if len(bpy.context.window_manager.windows) else None
    res = {}
    try:
        win.scene = s2
        with bpy.context.temp_override(window=win, scene=s2, view_layer=s2.view_layers[0]):
            res["other scene has its own switch"] = not s2.surfcore_contact and s2.surfcore_contact_set == "[]"
            g, _ = rect("n_floor2", 0, 300, 0, 300, 0)
            q, d_q = rect("n_roof2", 200, 300, 0, 300, 150)
            bpy.context.view_layer.update()
            pick([g, q])
            res["run"] = ops.contact_analysis('EXEC_DEFAULT', sphere=100 * k) == {'FINISHED'}
            flush()
            res["second"] = agrees(g, (0, 0, 1), 100, [d_q])[0]
            res["first keeps"] = agrees(f, (0, 0, 1), 100, [d_r])[0]
            # the switch of the scene that is not shown
            s1.surfcore_contact = False
            res["first off, second stays"] = not ca_shows(f) and not ca_shows(r) and ca_shows(g) and ca_shows(q) and s2.surfcore_contact
            s2.surfcore_contact = False
            res["second off"] = not ca_shows(g)
    except Exception:
        res["error"] = traceback.format_exc(limit=6)
    finally:
        win.scene = s1
    case("Two scenes, each with its analysis and its switch", "error" not in res and all(v is True for v in res.values()), res)
    for o in list(s2.collection.all_objects):
        bpy.data.objects.remove(o)
    bpy.data.scenes.remove(s2)


def extremes():
    f, _ = rect("v_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("v_roof", 0, 100, 0, 300, 150)
    far = grid("v_far", 5000, 5300, 5000, 5300, 0, 5, 5)
    res = {}
    for s in (0.0, 1e-4, 0.01, 1.0, 74.0):
        analysis([f, r, far], s, 0)
        res[s] = (all_are(f, 1), all_are(r, 1), all_are(far, 1))
    case("Spheres 0, 0.0001, 0.01, 1 and 74 mm under a ceiling 150 mm above: fit everywhere", all(x[0] for v in res.values() for x in v), res)
    res = {}
    for s in (1e4, 1e6, 1e8):
        analysis([f, r, far], s, 0)
        res[s] = (agrees(f, (0, 0, 1), s, [d_r], both=False, tol=0.02 + 1e-6 * s), all_are(r, 1),
                  agrees(far, (0, 0, 1), s, [d_r], both=False, tol=0.02 + 1e-6 * s))
    case("Spheres of 10 m, 1 km, 100 km: the floor and the mesh as measured, the ceiling fits", all(x[0] for v in res.values() for x in v), res)
    b = ball("v_ball", 50, frame((2000, 0, 0), (1, 0, 0), (0, 1, 0)))
    res = {}
    for rad, c in ((0.0, 1), (1e-6, 1), (49.99, 1), (50.01, 2), (1e6, 2)):
        analysis([b], 100, rad)
        res[rad] = all_are(b, c)
    case("Radius 0, tiny, just below and above 50, 1 km on a sphere r 50", all(v[0] for v in res.values()), res)
    analysis([f], 100, 1e9)
    a = all_are(f, 1)
    case("Radius 1000 km on a plane: never red", a[0], a)
    analysis([f, r], 100, 1, 180.0)
    ok, info = agrees(f, (0, 0, 1), 100, [d_r])
    case("Triangulation Angle Tolerance 180: no edge is sharp", ok, info)
    res = {}
    for size in (0.02, 20000.0):
        t = size / 300.0
        a_, _ = rect("v_a", 0, size, 0, size, 0, M4=frame((0, 0, 50000), (1, 0, 0), (0, 1, 0)))
        b_, d_b = rect("v_b", 0, size / 3, 0, size, size / 2, M4=frame((0, 0, 50000), (1, 0, 0), (0, 1, 0)))
        analysis([a_, b_], 100 * t, 1 * t)
        res[size] = agrees(a_, (0, 0, 1), 100 * t, [d_b], tol=max(0.03 * t, 0.012 if size < 1 else 0.03))
        if size < 1:
            res[size] = (res[size][0] or res[size][1]["off"] == 0, res[size][1])
    case("A floor and ceiling of 0.02 mm and of 20 m, 50 m from the origin: as measured", all(v[0] for v in res.values()), res)


def edit_mode():
    f = grid("d_floor", 0, 300, 0, 300, 0, 30, 30)
    r, d_r = rect("d_roof", 0, 100, 0, 300, 150)
    analysis([f, r])
    err = None
    try:
        pick([f])
        bpy.context.view_layer.objects.active = f
        bpy.ops.object.mode_set(mode='EDIT')
        r.location.x += 100 * k
        flush()
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.subdivide()
        flush()
        bpy.ops.object.mode_set(mode='OBJECT')
        flush()
        f.update_tag()
        flush()
        ok, info = agrees(f, (0, 0, 1), 100, [flat([SQUARE(100, 200, 0, 300)], 150)])
        ok = ok and len(f.data.vertices) == 61 * 61
    except Exception:
        err, ok, info = traceback.format_exc(limit=5), False, None
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
    case("A mesh of the set in Edit Mode while the ceiling moves, subdivided, back in Object Mode: analysed again", ok, (err, info))


def undo():
    if bpy.app.background:
        return
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    sp = area.spaces.active
    up = (0, 0, 1)
    with bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        f, _ = rect("u_floor", 0, 300, 0, 300, 0)
        r, d_r = rect("u_roof", 0, 100, 0, 300, 150)
        d_2 = flat([SQUARE(100, 200, 0, 300)], 150)
        bpy.context.view_layer.update()
        look = (sp.shading.color_type, sp.shading.light)
        bpy.ops.ed.undo_push(message="built")
        analysis([f, r])
        bpy.ops.ed.undo_push(message="contact")
        on = (sp.shading.color_type, sp.shading.light)
        r.location.x += 100 * k
        bpy.context.view_layer.update()
        bpy.ops.ed.undo_push(message="moved")               # (Blender's step is made before the analysis' pause is over)
        flush()
        ob = lambda n: bpy.data.objects["SC_" + n]
        a = agrees(ob("u_floor"), up, 100, [d_2])
        e = bpy.data.objects.new("SC_u_empty", None)
        scene().collection.objects.link(e)
        bpy.ops.ed.undo_push(message="something else")

        def step(redo=False):
            (bpy.ops.ed.redo if redo else bpy.ops.ed.undo)()
            flush()
        step()
        b = agrees(ob("u_floor"), up, 100, [d_2])
        step()
        c = agrees(ob("u_floor"), up, 100, [d_r])
        step(True)
        d = agrees(ob("u_floor"), up, 100, [d_2])
        case("A move with the shade on, something else, undo, undo, redo: the colours go with the ceiling", a[0] and b[0] and c[0] and d[0],
             (a, b, c, d))
        step()
        step()
        off = not scene().surfcore_contact and not ca_shows(ob("u_floor")) and (sp.shading.color_type, sp.shading.light) == look
        step(True)
        again = scene().surfcore_contact and (sp.shading.color_type, sp.shading.light) == on
        g = agrees(ob("u_floor"), up, 100, [d_r]) if scene().surfcore_contact else (False, "off")
        scene().surfcore_contact = False
        end = (sp.shading.color_type, sp.shading.light) == look
        case("Undo of the analysis: the views' shading back; redo: the shade and its view settings again; off: back", off and again and g[0] and end,
             (off, again, g, end, look, on))


def reload_():
    f, _ = rect("r_floor", 0, 300, 0, 300, 0)
    r, d_r = rect("r_roof", 0, 100, 0, 300, 150)
    m = grid("r_mesh", 0, 300, 0, 300, -10, 10, 10)
    mat = bpy.data.materials.new("SC_r_own")
    own = mat.name
    m.data.materials.append(mat)
    ca_views = [(sp.shading.color_type, sp.shading.light) for _a, sp in ca._views()]
    analysis([f, r, m], 90, 2)
    path = os.path.join(tempfile.gettempdir(), f"stress_contact_{os.getpid()}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    sc_ = scene()
    f, r, m = (bpy.data.objects["SC_" + n] for n in ("r_floor", "r_roof", "r_mesh"))
    bpy.context.view_layer.update()
    ok, info = agrees(f, (0, 0, 1), 90, [d_r])
    case("Reload: the shade is on with its settings and colours", ok and sc_.surfcore_contact and abs(sc_.surfcore_contact_sphere / k - 90) < 1e-4
         and abs(sc_.surfcore_contact_radius / k - 2) < 1e-5, (info, sc_.surfcore_contact_sphere / k))
    r.location.x += 100 * k
    flush()
    ok, info = agrees(f, (0, 0, 1), 90, [flat([SQUARE(100, 200, 0, 300)], 150)])
    case("... the ceiling moved after it: followed", ok, info)
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    sc_ = scene()
    f, r, m = (bpy.data.objects["SC_" + n] for n in ("r_floor", "r_roof", "r_mesh"))
    sc_.surfcore_contact = False
    views = [(sp.shading.color_type, sp.shading.light) for _a, sp in ca._views()]
    case("Reload, then the shade off at once: a mesh gets its material back, the views their shading", not any(ca_shows(o) for o in (f, r, m))
         and [s.material.name for s in m.material_slots] == [own] and views == ca_views, ([s.material.name if s.material else None for s in m.material_slots],
                                                                                                 ca_views, views))
    for o in (f, r, m):
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    os.remove(path)


BLOCKS = {"trims": trims, "closed": closed, "periodic": periodic, "placed": placed, "meshes": meshes, "mesh_edges": mesh_edges, "symmetry": symmetry,
          "hidden": hidden, "life": life, "shades": shades, "dropped": surfaces_dropped, "scenes": scenes, "extremes": extremes, "edit_mode": edit_mode, "undo": undo,
          "reload": reload_}
for name, fn in BLOCKS.items():
    if ONLY and name not in ONLY:
        continue
    t0 = time.time()
    try:
        fn()
    except Exception:
        case(name + " (no exception)", False, traceback.format_exc(limit=8))
    try:
        wipe()
    except Exception:
        case(name + " (cleaned up)", False, traceback.format_exc(limit=8))
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(f"{name} {time.time() - t0:.1f} s\n")
    print(f"block {name}: {time.time() - t0:.1f} s", flush=True)

left = sorted(o.name for o in bpy.data.objects if o.name not in BEFORE)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}"
      + ("" if not bpy.app.background or (ONLY and "undo" not in ONLY) else "; not run: undo (needs --window)"))
