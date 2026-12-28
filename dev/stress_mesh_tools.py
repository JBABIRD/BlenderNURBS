# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the Mesh palette on scan-like input: clouds and meshes taken from shapes known exactly (a curved panel, a rounded edge, a box
with rounded edges), with noise, uneven density, holes, islands in holes, holes touching at a corner, duplicate points; parts metres from the
origin, on turned, scaled and mirrored objects. Measured against the exact shape with plain numpy written here, not with the tools' own
numbers. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_mesh_tools.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_mesh_tools.log or STRESS_LOG;
STRESS_ONLY=cloud,patch,... runs some blocks; STRESS_BIG=1 adds the runs on 100 000 to 500 000 triangles)."""
import math
import os
import sys
import tempfile
import time
import traceback

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx, ops = G["k"], G["pick"], bpy.context, bpy.ops.surfcore
OUT = []
before = {o.name for o in bpy.data.objects}
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_mesh_tools.log")
FAR = Matrix.Translation((3000 * k, -2200 * k, 900 * k)) @ Matrix.Rotation(0.7, 4, Vector((1, 2, 0.5)).normalized())
PLAIN = Matrix.Identity(4)


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))
    print(("STRESS PASS " if ok else "STRESS FAIL ") + name, info, flush=True)


# ------------------------------------------------------------------------------------------------ shapes known exactly (mm)

class Panel:
    """A curved panel, 300 x 200 mm: a height field; `off` = the distance along its normal (exact to second order)."""
    size = (300.0, 200.0)

    def f(self, x, y):
        return 18 * np.sin(x / 95.0) + 10 * np.cos(y / 60.0) - 0.0006 * x * y

    def at(self, u, v):
        x, y = (u - 0.5) * self.size[0], (v - 0.5) * self.size[1]
        return np.column_stack([x, y, self.f(x, y)])

    def normal(self, P):
        x, y = P[:, 0], P[:, 1]
        n = np.column_stack([-(18 / 95.0 * np.cos(x / 95.0) - 0.0006 * y), 10 / 60.0 * np.sin(y / 60.0) + 0.0006 * x, np.ones(len(P))])
        return n / np.linalg.norm(n, axis=1)[:, None]

    def off(self, P):
        return (P[:, 2] - self.f(P[:, 0], P[:, 1])) * self.normal(P)[:, 2]


class Edge:
    """Two flat sides at a right angle with a rounded edge of 8 mm between them, 160 mm long: u runs over the edge."""
    R, arm, long = 8.0, 60.0, 160.0

    def at(self, u, v):
        R, a = self.R, self.arm
        arc = 0.5 * math.pi * R
        s = u * (2 * a + arc)
        t = np.clip((s - a) / R, 0.0, 0.5 * math.pi)
        x = np.where(s < a, s - a, np.where(s < a + arc, R * np.sin(t), R))
        z = np.where(s < a, 0.0, np.where(s < a + arc, R * np.cos(t) - R, -R - (s - a - arc)))
        return np.column_stack([x, (v - 0.5) * self.long, z])

    def _d(self, P):
        x, z = P[:, 0], P[:, 2] + self.R             # (from the rounding's axis)
        round_ = (x > 0) & (z > 0)
        n = np.where(round_[:, None], np.column_stack([x, 0 * x, z]), np.where((z > x)[:, None], [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]]))
        n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
        return np.where(round_, np.hypot(x, z), np.maximum(x, z)) - self.R, n

    def off(self, P):
        return self._d(P)[0]

    def normal(self, P):
        return self._d(P)[1]


class Body:
    """A closed box 120 x 80 x 50 mm, all its edges rounded with 10 mm."""
    half, R = np.array([60.0, 40.0, 25.0]), 10.0

    def _d(self, P):
        q = np.abs(P) - (self.half - self.R)
        out = np.maximum(q, 0.0)
        l = np.linalg.norm(out, axis=1)
        inside = l < 1e-9
        i = np.argmax(q, axis=1)
        n = np.where(inside[:, None], np.eye(3)[i], out) * np.where(P < 0, -1.0, 1.0)
        n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
        return np.where(inside, q.max(axis=1), l) - self.R, n

    def off(self, P):
        return self._d(P)[0]

    def normal(self, P):
        return self._d(P)[1]

    def points(self, n, rng):
        """n points spread evenly by area (at random)."""
        a, r = self.half - self.R, self.R
        out = []
        while sum(map(len, out)) < n:
            Q = (rng.random((40 * n, 3)) * 2 - 1) * self.half
            Q = Q[np.abs(self.off(Q)) < 0.25]
            d, N = self._d(Q)
            out.append(Q - d[:, None] * N)
        return np.concatenate(out)[:n]


def spread(P, n, rng):
    """About n of the points, evenly spread (what a scanner's own thinning leaves): one point per cell of a grid."""
    size = (np.ptp(P, axis=0).max()) / math.sqrt(n)
    g = np.floor(P / size).astype(int)
    _u, i = np.unique(g, axis=0, return_index=True)
    return P[i]


def sheet(shape, nx, ny, rng, jitter=0.25, dense=None, keep=None):
    """A triangle mesh over a shape: a grid moved about by `jitter` of a cell; dense: a function 0 .. 1 -> 0 .. 1 that crowds the points;
    keep(u, v): the triangles whose middle it takes."""
    u, v = np.meshgrid(np.linspace(0, 1, nx + 1), np.linspace(0, 1, ny + 1))
    inner = (u > 0) & (u < 1) & (v > 0) & (v < 1)
    u = u + inner * (rng.random(u.shape) - 0.5) * 2 * jitter / nx
    v = v + inner * (rng.random(v.shape) - 0.5) * 2 * jitter / ny
    u, v = u.ravel(), v.ravel()
    if dense is not None:
        u, v = dense(u), dense(v)
    i = (np.arange(ny)[:, None] * (nx + 1) + np.arange(nx)).ravel()
    turn = rng.random(len(i)) < 0.5
    a, b, c, d = i, i + 1, i + nx + 2, i + nx + 1
    T = np.concatenate([np.where(turn[:, None], np.column_stack([a, b, c]), np.column_stack([a, b, d])),
                        np.where(turn[:, None], np.column_stack([a, c, d]), np.column_stack([b, c, d]))])
    if keep is not None:
        T = T[keep(u[T].mean(axis=1), v[T].mean(axis=1))]
    used, T = np.unique(T, return_inverse=True)
    return shape.at(u[used], v[used]), T.reshape(-1, 3)


# ------------------------------------------------------------------------------------------------ measuring

def topo(V, T):
    """What is wrong with a triangle mesh, counted from its triangles alone."""
    T = np.asarray(T, np.int64).reshape(-1, 3)
    if not len(T):
        return {"tris": 0}
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    n = int(T.max()) + 1
    way = e[:, 0] * n + e[:, 1]
    key = e.min(axis=1) * n + e.max(axis=1)
    _u, inv, count = np.unique(key, return_inverse=True, return_counts=True)
    X = V[T]
    cr = np.linalg.norm(np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0]), axis=1)
    longest = np.maximum.reduce([((X[:, i] - X[:, j]) ** 2).sum(axis=1) for i, j in ((0, 1), (1, 2), (2, 0))])
    lone = e[count[inv] == 1]
    # borders: chains of lone sides; a corner where two of them touch counts for `touch`
    deg = np.bincount(lone.ravel(), minlength=n) if len(lone) else np.zeros(n, int)
    # vertices with more than one fan: triangles at a vertex joined over sides that hold it
    fan = _fans(T, n)
    return {"tris": len(T), "verts": len(np.unique(T)), "lone": len(lone), "borders": _loops(lone), "over": int((count > 2).sum()),
            "turned": int(len(way) - len(np.unique(way))), "flat": int((cr <= 1e-9 * longest).sum()),
            "twice": len(T) - len(np.unique(np.sort(T, axis=1), axis=0)), "touch": fan, "parts": _parts(T, n)}


def _join(n, a, b):
    lab = np.arange(n)
    while True:
        m = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, a, m)
        np.minimum.at(new, b, m)
        np.minimum.at(new, lab[a], m)
        np.minimum.at(new, lab[b], m)
        new = new[new]
        if (new == lab).all():
            return lab
        lab = new


def _loops(lone):
    if not len(lone):
        return 0
    ids, x = np.unique(lone, return_inverse=True)
    x = x.reshape(-1, 2)
    return len(np.unique(_join(len(ids), x[:, 0], x[:, 1])))


def _parts(T, n):
    lab = _join(n, np.concatenate([T[:, 0], T[:, 0]]), np.concatenate([T[:, 1], T[:, 2]]))
    return len(np.unique(lab[T[:, 0]]))


def _fans(T, n):
    """Vertices whose triangles are not one fan."""
    m = len(T)
    c = np.arange(3 * m)                               # corner j of triangle t = 3 t + j
    v = T.ravel()
    t, j = c // 3, c % 3
    left, right = T[t, (j + 1) % 3], T[t, (j + 2) % 3]
    a = np.concatenate([v * n + left, v * n + right])
    cc = np.concatenate([c, c])
    o = np.argsort(a, kind="stable")
    same = a[o][1:] == a[o][:-1]
    lab = _join(3 * m, cc[o][:-1][same], cc[o][1:][same])
    fans = np.unique(np.column_stack([v, lab]), axis=0)
    return int((np.bincount(fans[:, 0], minlength=n) > 1).sum())


def sound(t, borders=None, parts=1):
    return bool(t["tris"]) and not (t["over"] or t["turned"] or t["flat"] or t["twice"] or t["touch"]) and t["parts"] == parts \
        and (borders is None or t["borders"] == borders)


def against(shape, V, T, samples=None):
    """The mesh against the shape, mm and degrees: vertices and triangle middles off it, triangles' normals off its normals (99 % and most),
    the share facing out, the greatest angle between neighbours, `gap`: the farthest of the exact points `samples` from the mesh."""
    X = V[T]
    N = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])
    N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
    mid = X.mean(axis=1)
    c = (N * shape.normal(mid)).sum(axis=1)
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    f = np.tile(np.arange(len(T)), 3)
    key = e.min(axis=1) * (int(T.max()) + 1) + e.max(axis=1)
    o = np.argsort(key, kind="stable")
    s = key[o][1:] == key[o][:-1]
    bend = np.degrees(np.arccos(np.clip((N[f[o][1:][s]] * N[f[o][:-1][s]]).sum(axis=1), -1, 1)))
    ang = np.degrees(np.arccos(np.clip(np.abs(c), 0, 1)))
    out = {"off": round(float(np.abs(shape.off(V[np.unique(T)])).max()), 3), "mid": round(float(np.abs(shape.off(mid)).max()), 3),
           "normal99": round(float(np.percentile(ang, 99)), 1), "normal": round(float(ang.max()), 1), "out": round(float((c > 0).mean()), 4),
           "bend": round(float(bend.max(initial=0)), 1)}
    if samples is not None:
        tree = BVHTree.FromPolygons(V.tolist(), T.tolist())
        d = np.array([tree.find_nearest(p)[3] for p in samples.tolist()])
        out["gap"] = round(float(d.max()), 3)
    return out


# ------------------------------------------------------------------------------------------------ objects

def put(name, V, T=(), M=PLAIN, own=None):
    """An object whose world shape is M applied to the points V (mm): `own`, its own matrix (turned, scaled, mirrored), is worked out of them."""
    L = np.asarray(V, float) * k
    if own is not None:
        A = np.array(own.inverted())
        L = L @ A[:3, :3].T + A[:3, 3]
    me = bpy.data.meshes.new(name)
    if len(T):
        F = np.asarray(T)
        if own is not None and own.determinant() < 0:
            F = F[:, [0, 2, 1]]
        me.vertices.add(len(L))
        me.vertices.foreach_set("co", L.astype(np.float32).ravel())
        me.loops.add(3 * len(F))
        me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
        me.polygons.add(len(F))
        me.polygons.foreach_set("loop_start", np.arange(0, 3 * len(F), 3, dtype=np.int32))
        me.update(calc_edges=True)
    else:
        me.vertices.add(len(L))
        me.vertices.foreach_set("co", L.astype(np.float32).ravel())
        me.update()
    o = bpy.data.objects.new(name, me)
    ctx.collection.objects.link(o)
    o.matrix_world = M @ own if own is not None else M
    ctx.view_layer.update()
    return o


def get(o, M=PLAIN):
    """(V in mm in the shape's own frame, T), read from the object with nothing of the add-on."""
    me = o.data
    me.calc_loop_triangles()
    P = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", P)
    T = np.empty(3 * len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("vertices", T)
    T = T.reshape(-1, 3).astype(np.int64)
    ctx.view_layer.update()
    A = np.array(M.inverted(), float) @ np.array(o.matrix_world, float)
    if np.linalg.det(A[:3, :3]) < 0:
        T = T[:, [0, 2, 1]]
    return (P.reshape(-1, 3).astype(float) @ A[:3, :3].T + A[:3, 3]) / k, T


def call(op, *objects, **kw):
    """The operator's answer ('FINISHED', 'CANCELLED' or the error) and the seconds it took."""
    pick(list(objects))
    t = time.time()
    try:
        r = next(iter(op('EXEC_DEFAULT', **kw)))
    except RuntimeError as e:
        r = "ERROR " + str(e).strip()[-200:]
    return r, round(time.time() - t, 2)


def clean():
    for o in [o for o in bpy.data.objects if o.name not in before]:
        d = o.data
        bpy.data.objects.remove(o)
        if isinstance(d, bpy.types.Mesh) and d.users == 0:
            bpy.data.meshes.remove(d)
    ctx.view_layer.update()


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


# ------------------------------------------------------------------------------------------------ the blocks

pa, ed, bo = Panel(), Edge(), Body()
BIG = os.environ.get("STRESS_BIG") == "1"
OWN = Matrix.Diagonal((-0.5, 1.0, 2.0, 1.0))         # (a mirrored object with a scale of its own)
PLACES = {"at the origin": (PLAIN, None), "3 m away, turned, scaled, mirrored": (FAR, OWN)}


def noisy(shape, P, s, rng):
    return P + shape.normal(P) * rng.normal(0.0, s, len(P))[:, None]


def disc(cu, cv, r, w=300.0, h=200.0):
    """keep() of `sheet` for a round hole of radius r mm at (cu, cv) of a sheet w x h mm."""
    return lambda u, v: np.hypot((u - cu) * w, (v - cv) * h) > r


def both(*keeps):
    return lambda u, v: np.logical_and.reduce([q(u, v) for q in keeps])


def curve(name, P):
    """A degree 1 curve through the points P (mm, in the world)."""
    from importlib import import_module
    ce = import_module(root.__name__ + ".curveedit")
    P = [tuple(float(x) * k for x in p) for p in P]
    n = len(P)
    return ce.new_curve(ctx, name, (1, [0.0] + [float(i) for i in range(n)] + [float(n - 1)], P, None), None)


def polyline(o):
    from importlib import import_module
    return np.array(import_module(root.__name__ + ".curveedit").world(o)[2]) / k


def curves_picked():
    return [o for o in ctx.selected_objects if "sc_curve" in o]


def world(P, M):
    A = np.array(M)
    return np.asarray(P, float) @ A[:3, :3].T + A[:3, 3] / k


def t_cloud():
    """Cloud to Mesh: every point used, one sheet with one border or a closed body, no faults, on the shape."""
    rng = np.random.default_rng(1)
    r = pa.at(*rng.random((2, 8000)))
    g = np.meshgrid(np.linspace(0, 1, 100), np.linspace(0, 1, 70))
    b3, b20 = bo.points(3000, rng), spread(bo.points(60000, rng), 9000, rng)
    clouds = [("panel at random", pa, r, 1, 0.5), ("panel on a grid", pa, pa.at(g[0].ravel(), g[1].ravel()), 1, 0.02),
              ("panel, noise 0.1", pa, noisy(pa, spread(pa.at(*rng.random((2, 60000))), 9000, rng), 0.1, rng), 1, 0.6),
              ("panel, crowded on one side", pa, pa.at(rng.random(8000) ** 3, rng.random(8000)), 1, 1.0),
              ("rounded edge", ed, ed.at(*rng.random((2, 8000))), 1, 0.4),
              ("body at random", bo, b3, 0, 1.2), ("body", bo, b20, 0, 0.4), ("body, noise 0.05", bo, noisy(bo, b20, 0.05, rng), 0, 0.5),
              ("body, points twice", bo, np.concatenate([b20, b20[::20]]), 0, 0.4)]
    for name, shape, P, borders, tol in clouds:
        for place, (M, own) in PLACES.items():
            r, s = call(ops.cloud_to_mesh, put("cl", P, (), M, own))
            V, T = get(ctx.view_layer.objects.active, M)
            t = topo(V, T)
            a = against(shape, V, T) if len(T) else {"mid": 1e9, "out": 0}
            case(f"cloud: {name}, {place}", r == 'FINISHED' and sound(t, borders) and t["verts"] >= len(np.unique(P, axis=0)) - 2
                 and a["mid"] < tol and a["out"] > 0.999, f"{s} s {t} {a}")
            clean()


def t_holes():
    """Mesh Hole Fill and Mesh Patch > Whole Holes: every hole closed, the outline left, the filling on the shape."""
    rng = np.random.default_rng(2)

    def cells(*c, nx=40, ny=30):
        return lambda u, v: ~np.logical_or.reduce([(np.floor(u * nx) == i) & (np.floor(v * ny) == j) for i, j in c])
    ring = lambda u, v: (np.hypot((u - .5) * 300, (v - .5) * 200) > 25) | (np.hypot((u - .5) * 300, (v - .5) * 200) < 9)
    sheets = [("hole of 50 mm", 120, 0.25, disc(.5, .5, 25), 0.05), ("island in a hole", 120, 0.25, ring, 0.05),
              ("holes corner to corner", 40, 0.0, cells((10, 10), (11, 11), (12, 10)), 0.05), ("a cell held by its corners", 40, 0.0, cells((11, 10), (10, 11), (12, 11), (11, 12)), 0.05),
              ("holes at the outline", 40, 0.0, cells((0, 0), (1, 1), (20, 0), (21, 1)), 0.05)]
    tools = {"Hole Fill": (ops.mesh_hole_fill, {"max_sides": 100000}), "Taut": (ops.mesh_hole_fill, {"quality": 'TAUT', "max_sides": 100000}),
             "Whole Holes 3 mm": (ops.mesh_patch, {"method": 'HOLES', "tessellation_size": 3 * k, "stitch_patch": True})}
    for name, n, jitter, keep, tol in sheets:
        V, T = sheet(pa, n, n * 3 // 4 if n == 40 else n * 2 // 3, rng, jitter, keep=keep)
        for how, (op, kw) in tools.items():
            for place, (M, own) in PLACES.items():
                o = put("h", V, T, M, own)
                r, s = call(op, o, **kw)
                W, F = get(o, M)
                t, a = topo(W, F), against(pa, W, F)
                case(f"holes: {name}, {how}, {place}", r == 'FINISHED' and sound(t, 1) and a["mid"] < (0.6 if how == "Taut" else tol) and a["out"] == 1.0, f"{s} s {t} {a}")
                clean()


def t_patch():
    """Mesh Patch with its two profiles across a hole, also over a rounded edge."""
    rng = np.random.default_rng(3)

    def run(name, shape, V, T, ends, view, tol, normal):
        for place, (M, own) in PLACES.items():
            o = put("h", V, T, M, own)
            tree = BVHTree.FromPolygons(V.tolist(), T.tolist())
            d = np.array(view, float) / np.linalg.norm(view)
            P = np.array([tree.ray_cast((np.array(e, float) - 200 * d).tolist(), d.tolist())[0] for e in ends])
            r, s = call(ops.mesh_patch, o, mesh=o.name, points=(world(P, M) * k).ravel().tolist(), view=(np.array(M)[:3, :3] @ d).tolist(), stitch_patch=True)
            W, F = get(o, M)
            t, a = topo(W, F), against(shape, W, F)
            case(f"patch: {name}, {place}", r == 'FINISHED' and sound(t, 1) and a["mid"] < tol and a["normal99"] < normal and a["out"] == 1.0, f"{s} s {t} {a}")
            clean()
    Q = [(-40, -40, 0), (-40, 40, 0), (40, -40, 0), (40, 40, 0)]
    for noise in (0.0, 0.05):
        V, T = sheet(pa, 150, 100, rng, keep=disc(.5, .5, 25))
        run(f"panel, noise {noise}", pa, noisy(pa, V, noise, rng), T, Q, (0, 0, -1), 0.05 + 5 * noise, 1 + 200 * noise)
        for r in (12, 30):
            q = r + 6.0
            V, T = sheet(ed, 90, 100, rng, keep=disc(.5, .5, r, 2 * ed.arm + 0.5 * math.pi * ed.R, ed.long))
            run(f"rounded edge, hole {2 * r} mm, noise {noise}", ed, noisy(ed, V, noise, rng), T,
                [(-q, -q, 0), (ed.R, -q, -ed.R - q), (-q, q, 0), (ed.R, q, -ed.R - q)], (-1, 0, -1), 0.15 + 5 * noise, 6 + 200 * noise)      # (Alias divides the patch to a sag of 0.1 mm)


def t_change():
    """Smooth, Reduce, Repair, Offset, Reverse, Weld on a noisy panel with holes and on a noisy body."""
    rng = np.random.default_rng(4)
    V, T = sheet(pa, 120, 80, rng, keep=both(disc(.3, .4, 12), disc(.7, .6, 8)))
    N = noisy(pa, V, 0.05, rng)
    o = put("c", spread(bo.points(60000, rng), 9000, rng))
    call(ops.cloud_to_mesh, o)
    B, Tb = get(ctx.view_layer.objects.active)
    clean()
    Bn = noisy(bo, B, 0.05, rng)
    for place, (M, own) in PLACES.items():
        for name, shape, P, F, borders in (("panel", pa, N, T, 3), ("body", bo, Bn, Tb, 0)):
            was = against(shape, P, F)
            for tool, op, kw, good in (
                    ("Smooth", ops.mesh_smooth, {"radius": 3 * k}, lambda t, a: t["tris"] == len(F) and a["normal99"] < 0.8 * was["normal99"] and a["off"] <= was["off"] + 0.4),
                    ("Reduce", ops.mesh_reduce, {}, lambda t, a: t["tris"] <= len(F) and a["off"] < was["off"] + 0.06),
                    ("Reduce 25 %", ops.mesh_reduce, {"mode": 'PERCENTAGE', "percentage": 25.0}, lambda t, a: t["tris"] < 0.35 * len(F) and a["off"] < was["off"] + 0.5),
                    ("Repair", ops.mesh_repair, {}, lambda t, a: t["tris"] == len(F) and a["off"] == was["off"]),
                    ("Weld", ops.mesh_weld_vertices, {}, lambda t, a: t["tris"] == len(F))):
                o = put("c", P, F, M, own)
                r, s = call(op, o, **kw)
                W, G_ = get(ctx.view_layer.objects.active, M)
                t, a = topo(W, G_), against(shape, W, G_)
                case(f"change: {tool}, {name}, {place}", r == 'FINISHED' and sound(t, borders) and a["out"] > 0.999 and good(t, a), f"{s} s {t} {a} (before: {was})")
                clean()
            for d in (3.0, -3.0):
                o = put("c", P, F, M, own)
                r, s = call(ops.mesh_offset, o, distance=d * k, output='OFFSET')
                W, G_ = get(ctx.view_layer.objects.active, M)
                off = shape.off(W) + d
                case(f"change: Offset {d}, {name}, {place}", r == 'FINISHED' and len(G_) == len(F) and np.abs(off).max() < 1.0, f"{s} s, off by {np.abs(off).max():.3f} mm")
                clean()
                o = put("c", P, F, M, own)
                r, s = call(ops.mesh_offset, o, distance=d * k)
                t = topo(*get(ctx.view_layer.objects.active, M))
                case(f"change: Offset {d} Solid, {name}, {place}", r == 'FINISHED' and sound(t, 0, 1 if name == "panel" else 2), f"{s} s {t}")
                clean()


def t_faults():
    """A mesh as other programs leave it: triangles not joined, some turned, some twice, some flat, a fin, two parts with a gap: Weld, Repair, Stitch."""
    rng = np.random.default_rng(5)
    V, T = sheet(pa, 60, 40, rng, 0.2)
    for place, (M, own) in PLACES.items():
        # one vertex per corner, welded
        o = put("f", V[T.ravel()], np.arange(3 * len(T)).reshape(-1, 3), M, own)
        r, s = call(ops.mesh_weld_vertices, o, tolerance=1e-4 * k)
        t = topo(*get(o, M))
        case(f"faults: Weld triangles not joined, {place}", r == 'FINISHED' and sound(t, 1) and t["verts"] == len(V), f"{s} s {t}")
        clean()
        F = T.copy()
        i = rng.permutation(len(F))
        F[i[:300]] = F[i[:300]][:, [0, 2, 1]]
        F = np.concatenate([F, T[i[300:320]][:, [1, 2, 0]]])
        o = put("f", V, F, M, own)
        r, s = call(ops.mesh_repair, o)
        W, G_ = get(o, M)
        t = topo(W, G_)
        c = against(pa, W, G_)["out"]
        case(f"faults: Repair 300 turned and 20 double triangles, {place}", r == 'FINISHED' and sound(t, 1) and t["tris"] == len(T) and c in (0.0, 1.0), f"{s} s {t} {c}")
        clean()
        # two halves with a gap of 0.2 mm, the points of the second along the border elsewhere
        x = 30.0 / 59 * 300 - 150
        W, U = sheet(pa, 59, 47, rng, 0.2, keep=lambda u, v: u * 59 > 30)
        W2, U2 = sheet(pa, 59, 40, rng, 0.2, keep=lambda u, v: u * 59 < 30)
        for X in (W, W2):
            seam = np.abs(X[:, 0] - x) < 2.0                   # (the seam straight in x: only the gap lies between the two)
            X[seam, 0] = x
            X[seam, 2] = pa.f(x, X[seam, 1])
        o = put("f", np.concatenate([W2, W + (0.2, 0, 0)]), np.concatenate([U2, U + len(W2)]), M, own)
        r, s = call(ops.mesh_stitch, o)
        P, G_ = get(o, M)
        t, a = topo(P, G_), against(pa, P, G_)
        case(f"faults: Stitch two halves 0.2 mm apart, {place}", r == 'FINISHED' and sound(t, 1) and a["mid"] < 0.35 and a["out"] == 1.0, f"{s} s {t} {a}")
        clean()


def t_curves():
    """Boundaries, Intersect, Project Curve, Project Normal, Mesh Cut."""
    rng = np.random.default_rng(6)
    V, T = sheet(pa, 120, 80, rng, keep=both(disc(.3, .4, 12), disc(.7, .6, 8)))
    P = noisy(pa, V, 0.05, rng)
    for place, (M, own) in PLACES.items():
        o = put("c", P, T, M, own)
        r, s = call(ops.mesh_boundaries, o)
        cs = [polyline(c) for c in curves_picked()]
        A = np.array(M.inverted())
        e = max(float(np.abs(pa.off((c * k @ A[:3, :3].T + A[:3, 3]) / k)).max()) for c in cs) if cs else 1e9
        case(f"curves: Boundaries, {place}", r == 'FINISHED' and len(cs) == 3 and e < 0.3 and all(np.linalg.norm(c[0] - c[-1]) < 1e-3 for c in cs), f"{s} s, {[len(c) for c in cs]}, {e:.3f} mm off")
        clean()
        # a plane x = 7 mm (a coarse mesh) crossing it
        o = put("c", P, T, M, own)
        X, F = np.array([[7.03, -150, -60], [7.03, 150, -60], [7.03, 150, 60], [7.03, -150, 60.0]]), np.array([[0, 1, 2], [0, 2, 3]])
        w = put("w", X, F, M)
        r, s = call(ops.mesh_intersect, o, w)
        cs = [(polyline(c) * k @ A[:3, :3].T + A[:3, 3]) / k for c in curves_picked()]
        l = sum(float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum()) for c in cs)
        ok = len(cs) == 1 and np.abs(cs[0][:, 0] - 7.03).max() < 1e-3 and np.abs(pa.off(cs[0])).max() < 0.3 and abs(np.ptp(cs[0][:, 1]) - 200) < 0.1
        case(f"curves: Intersect with a plane, {place}", r == 'FINISHED' and ok, f"{s} s, {[len(c) for c in cs]}, {l:.2f} mm long")
        clean()
        # a circle over the first hole's side and one over nothing but the panel, projected and cut
        for name, c0, R, parts in (("a circle on the panel", (30.0, -40.0), 25.0, 2), ("a circle over a hole's border", (-60.0, -20.0), 14.0, None)):
            a = np.linspace(0, 2 * math.pi, 41)
            ring = np.column_stack([c0[0] + R * np.cos(a), c0[1] + R * np.sin(a), np.full(41, 60.0)])
            for how, op, kw in (("Project Curve", ops.mesh_project_curve, {"sc_view": tuple((np.array(M)[:3, :3] @ np.array([0, 0, -1.0])).tolist())}), ("Project Normal", ops.mesh_project_normal, {})):
                o = put("c", P, T, M, own)
                z = ring if how == "Project Curve" else pa.at(ring[:, 0] / 300 + .5, ring[:, 1] / 200 + .5) + 2.0 * pa.normal(pa.at(ring[:, 0] / 300 + .5, ring[:, 1] / 200 + .5))
                c = curve("ring", world(z, M))
                r, s = call(op, o, c, **kw)
                pc = curves_picked()
                Q = [(polyline(q) * k @ A[:3, :3].T + A[:3, 3]) / k for q in pc]
                e = max((float(np.abs(pa.off(q)).max()) for q in Q), default=1e9)
                case(f"curves: {how}, {name}, {place}", r == 'FINISHED' and len(Q) == 1 and e < 0.3, f"{s} s, {[len(q) for q in Q]}, {e:.3f} mm off")
                if parts and pc:
                    r, s = call(ops.mesh_cut, o, *pc)
                    W, F = get(o, M)
                    t, a_ = topo(W, F), against(pa, W, F)
                    case(f"curves: Mesh Cut along {how}, {place}", r == 'FINISHED' and sound(t, None, 2) and a_["out"] > 0.9999 and a_["mid"] < 0.4, f"{s} s {t} {a_}")
                clean()


def srf_points(o, n=25):
    """Points and unit normals on a surface object, mm."""
    S = root.surface_tuple(o, world=True)
    lo, hi = (S[2][S[0]], S[3][S[1]]), (S[2][-S[0] - 1], S[3][-S[1] - 1])
    uv = [(lo[0] + (hi[0] - lo[0]) * a / (n - 1), lo[1] + (hi[1] - lo[1]) * b / (n - 1)) for a in range(n) for b in range(n)]
    return np.array(root.sc.surface_eval(S, uv)[0]) / k


def t_edges():
    """On a noisy scan of a rounded edge (8 mm; the sharp edge is the line x = 8, z = 0): Theoretical Intersection, Edge Reconstruct; Collar round
    a hole in the panel; Mesh Bridge over it."""
    rng = np.random.default_rng(8)
    m, rows = 8.0 * (1 - math.sqrt(0.5)), {}
    for noise, tol in ((0.0, 0.05), (0.03, 0.4)):
        V, T = sheet(ed, 110, 130, rng)
        V = noisy(ed, V, noise, rng)
        for place, (M, own) in PLACES.items():
            A = np.array(M.inverted())
            back = lambda P: (np.asarray(P) * k @ A[:3, :3].T + A[:3, 3]) / k
            guide = world(np.column_stack([np.full(15, 8 - m), np.linspace(-60, 60, 15), np.full(15, -m)]), M)
            o = put("e", V, T, M, own)
            r, s = call(ops.mesh_theoretical, o, curve("guide", guide), radius=20 * k, sampling_factor=0.5)
            Q = [back(polyline(c)) for c in curves_picked()]
            e = max((float(np.hypot(q[:, 0] - 8, q[:, 2]).max()) for q in Q), default=1e9)
            case(f"edges: Theoretical Intersection, noise {noise}, {place}", r == 'FINISHED' and len(Q) == 1 and e < tol and np.ptp(Q[0][:, 1]) > 110, f"{r} {s} s, {len(Q)} curves, {e:.3f} mm off the sharp edge")
            clean()
            o = put("e", V, T, M, own)
            r, s = call(ops.mesh_edge_reconstruct, o, curve("guide", guide), radius=20 * k, sampling_factor=0.5, meet='SHARP')
            sf = [back(srf_points(x)) for x in ctx.selected_objects if "sc_surface" in x]
            e = max((float(np.minimum(np.abs(q[:, 0] - 8), np.abs(q[:, 2])).max()) for q in sf), default=1e9)
            left = topo(*get(o, M)) if o.name in bpy.data.objects else {}
            case(f"edges: Edge Reconstruct, noise {noise}, {place}", r == 'FINISHED' and len(sf) == 2 and e < tol and left.get("tris", 0) > 0.5 * len(T) and not left["over"], f"{r} {s} s, {len(sf)} surfaces, {e:.3f} mm off the sides, {left}")
            clean()
        V, T = sheet(pa, 120, 80, rng, 0.0, keep=disc(.5, .5, 25))
        V = noisy(pa, V, noise, rng)
        for place, (M, own) in PLACES.items():
            A = np.array(M.inverted())
            o = put("e", V, T, M, own)
            a = np.linspace(0, 2 * math.pi, 41)
            ring = pa.at(0.5 + 32 / 300 * np.cos(a), 0.5 + 32 / 200 * np.sin(a))
            r, s = call(ops.mesh_collar, o, curve("ring", world(ring, M)), width=6 * k)
            sf = [(srf_points(x) * k @ A[:3, :3].T + A[:3, 3]) / k for x in ctx.selected_objects if "sc_surface" in x]
            e = max((float(np.abs(pa.off(q)).max()) for q in sf), default=1e9)
            case(f"edges: Collar, noise {noise}, {place}", r == 'FINISHED' and len(sf) == 1 and e < 0.3 + 4 * noise, f"{r} {s} s, {len(sf)} surfaces, {e:.3f} mm off the panel")
            clean()
            o = put("e", V, T, M, own)
            P = world(pa.at(np.array([.5, .5]), np.array([.5 - 26 / 200, .5 + 26 / 200])), M) * k
            r, s = call(ops.mesh_bridge, o, mesh=o.name, points=P.ravel().tolist())
            t = topo(*get(o, M))
            case(f"edges: Bridge across a hole, noise {noise}, {place}", r == 'FINISHED' and sound(t, 3) and t["tris"] - len(T) == rows.setdefault(noise, t["tris"] - len(T)), f"{r} {s} s {t}")
            clean()


def t_big():
    """400 000 to 500 000 triangles, noisy, with 300 small holes: every tool in under 10 seconds."""
    rng = np.random.default_rng(7)
    P = noisy(pa, spread(pa.at(*rng.random((2, 900000))), 260000, rng), 0.02, rng)
    r, s = call(ops.cloud_to_mesh, put("cl", P))
    t = topo(*get(ctx.view_layer.objects.active))
    case("big: Cloud to Mesh, panel", r == 'FINISHED' and sound(t, 1) and s < 10, f"{s} s {len(P)} points {t}")
    clean()
    P = noisy(bo, spread(bo.points(400000, rng), 60000, rng), 0.02, rng)
    r, s = call(ops.cloud_to_mesh, put("cl", P))
    t = topo(*get(ctx.view_layer.objects.active))
    case("big: Cloud to Mesh, body", r == 'FINISHED' and sound(t, 0) and s < 12, f"{s} s {len(P)} points {t}")
    clean()
    V, T = sheet(pa, 612, 408, rng)
    V = noisy(pa, V, 0.02, rng)
    mid, gone = V[T].mean(axis=1), np.zeros(len(T), bool)
    for c in V[rng.integers(0, len(V), 300)]:
        gone |= ((mid - c) ** 2).sum(axis=1) < rng.uniform(1, 3) ** 2
    T = T[~gone]
    X, F = np.array([[7.03, -150, -60], [7.03, 150, -60], [7.03, 150, 60], [7.03, -150, 60.0]]), np.array([[0, 1, 2], [0, 2, 3]])
    a = np.linspace(0, 2 * math.pi, 41)
    ring = np.column_stack([30 + 25 * np.cos(a), -40 + 25 * np.sin(a), np.full(41, 60.0)])
    for name, op, kw, extra in (("Hole Fill", ops.mesh_hole_fill, {}, None), ("Whole Holes", ops.mesh_patch, {"method": 'HOLES', "tessellation_size": k, "stitch_patch": True}, None),
                                ("Smooth", ops.mesh_smooth, {"radius": 2 * k}, None), ("Reduce", ops.mesh_reduce, {}, None), ("Repair", ops.mesh_repair, {}, None),
                                ("Offset", ops.mesh_offset, {"distance": k}, None), ("Weld", ops.mesh_weld_vertices, {}, None), ("Reverse", ops.mesh_reverse, {}, None),
                                ("Boundaries", ops.mesh_boundaries, {}, None), ("Stitch 0.05 mm", ops.mesh_stitch, {"tolerance": 0.05 * k}, None), ("Intersect", ops.mesh_intersect, {}, "plane"),
                                ("Project Curve", ops.mesh_project_curve, {"sc_view": (0, 0, -1)}, "ring"), ("Mesh Cut", ops.mesh_cut, {}, "cut")):
        o = put("b", V, T)
        more = [put("w", X, F)] if extra == "plane" else [curve("ring", ring)] if extra else []
        if extra == "cut":
            call(ops.mesh_project_curve, o, *more, sc_view=(0, 0, -1))
            more = curves_picked()
        r, s = call(op, o, *more, **kw)
        case(f"big: {name} on {len(T)} triangles", r == 'FINISHED' and s < 10, f"{r} {s} s")
        clean()


BLOCKS = {"cloud": t_cloud, "holes": t_holes, "patch": t_patch, "change": t_change, "faults": t_faults, "curves": t_curves, "edges": t_edges}
if BIG:
    BLOCKS["big"] = t_big
only = [x for x in os.environ.get("STRESS_ONLY", "").split(",") if x]
for n_, f_ in BLOCKS.items():
    if not only or n_ in only:
        guard(n_, f_)
bad = [x for x in OUT if not x[1]]
print(f"STRESS {len(OUT) - len(bad)} passed, {len(bad)} failed")
