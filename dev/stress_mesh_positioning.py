# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Mesh Positioning: scans with outliers, holes and partial overlap; scaled, turned, mirrored and parented scans and
destinations; several destinations, meshes mixed with surfaces; the transform options, Feature Points, pivots, Match Region, By
percentage, Tangent planes; tiny meshes, loose vertices, already in place, far away, wrong picks, hidden and held objects; the
re-run of the options window, the steps in the view (made-up events), undo (a window only). Measured with plain numpy written here
(brute-force closest points), not with the tool's own report. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_mesh_positioning.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_mesh_positioning.log or
STRESS_LOG; STRESS_ONLY=shapes,frames,... runs some blocks; undo needs --window)."""
import json
import math
import os
import sys
import tempfile
import time
import traceback

import bpy
import numpy as np
from mathutils import Matrix, Vector

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx, ops = G["k"], G["pick"], bpy.context, bpy.ops.surfcore
mp, ms, dm = (sys.modules[M + "." + n] for n in ("meshposition", "meshselect", "devmap"))
OUT = []
before = {o.name for o in bpy.data.objects}
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_mesh_positioning.log")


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


def clean():
    ctx.scene.surfcore_devmap = False
    for o in [o for o in bpy.data.objects if o.name not in before]:
        bpy.data.objects.remove(o)
    ctx.view_layer.update()


def run(**kw):
    """The operator's answer; ("ERROR", text) when it raises."""
    try:
        r = ops.mesh_positioning('EXEC_DEFAULT', **kw)
    except RuntimeError as e:
        r = ("ERROR", str(e)[-300:])
    ctx.view_layer.update()
    return r


# --------------------------------------------------------------------------- shapes (mm) and measuring, plain numpy
def wave(x, y):
    return 5 * np.sin(x / 11) * np.cos(y / 13) + 0.004 * x * x


def grid(n, x0, x1, y0, y1, f=wave, quads=False):
    X, Y = np.meshgrid(np.linspace(x0, x1, n + 1), np.linspace(y0, y1, n + 1))
    V = np.column_stack([X.ravel(), Y.ravel(), np.broadcast_to(f(X, Y), X.shape).ravel()]).astype(float)
    q = (np.arange(n)[:, None] * (n + 1) + np.arange(n)).ravel()
    F = np.column_stack([q, q + 1, q + n + 2, q + n + 1])
    return V, F if quads else np.concatenate([F[:, [0, 1, 2]], F[:, [0, 2, 3]]])


def rigid(x=0.0, y=0.0, z=0.0, deg=0.0, axis=(0.3, 0.5, 0.8), at=(0, 0, 0)):
    """A move in mm and degrees as a world matrix in scene units, turning about `at`."""
    c = Vector(at) * k
    return Matrix.Translation(Vector((x, y, z)) * k) @ Matrix.Translation(c) @ Matrix.Rotation(math.radians(deg), 4, Vector(axis)) @ Matrix.Translation(-c)


def obj(name, V, F, W=None, frame=None, parent=None):
    """A mesh whose vertices lie at W @ V (V in mm); `frame`: its object matrix is W @ frame, the vertices undo it."""
    W = Matrix.Identity(4) if W is None else W
    A = Matrix.Identity(4) if frame is None else frame
    inv = np.linalg.inv(np.array(A, float))
    L = np.asarray(V, float) * k @ inv[:3, :3].T + inv[:3, 3]
    me = bpy.data.meshes.new("STRESSP_" + name)
    me.from_pydata(L.tolist(), [], np.asarray(F).tolist())
    o = bpy.data.objects.new("STRESSP_" + name, me)
    ctx.collection.objects.link(o)
    if parent is not None:
        o.parent = parent
        ctx.view_layer.update()
        o.matrix_parent_inverse = parent.matrix_world.inverted() @ W @ A
    else:
        o.matrix_world = W @ A
    ctx.view_layer.update()
    return o


def world(o):
    """The vertices in mm."""
    P = np.array([v.co[:] for v in o.data.vertices], float).reshape(-1, 3)
    A = np.array(o.matrix_world, float)
    return (P @ A[:3, :3].T + A[:3, 3]) / k


def off(o, V):
    return float(np.linalg.norm(world(o) - V, axis=1).max())


def nearest(P, V, T, sides=False):
    """The closest points of the triangles, every one looked at (sides: and those triangles' normals)."""
    a, b, c = (V[T[:, i]][None] for i in range(3))
    n = np.cross(b - a, c - a)
    nn = np.maximum((n * n).sum(-1), 1e-300)
    out, side = np.empty_like(P), np.empty_like(P)
    for s in range(0, len(P), 100):
        p = P[s:s + 100, None]
        q = p - n * (((p - a) * n).sum(-1) / nn)[..., None]
        inside = np.ones(q.shape[:2], bool)
        best, at = np.full(q.shape[:2], np.inf), np.zeros_like(q)
        for u, v in ((a, b), (b, c), (c, a)):
            inside &= (np.cross(v - u, p - u) * n).sum(-1) >= 0
            t = np.clip(((p - u) * (v - u)).sum(-1) / np.maximum(((v - u) ** 2).sum(-1), 1e-300), 0, 1)
            w = u + t[..., None] * (v - u)
            d = ((w - p) ** 2).sum(-1)
            at, best = np.where((d < best)[..., None], w, at), np.minimum(d, best)
        at = np.where(inside[..., None], q, at)
        i = ((at - p) ** 2).sum(-1).argmin(1)
        out[s:s + 100] = at[np.arange(len(i)), i]
        side[s:s + 100] = n[0, i]
    return (out, side / np.linalg.norm(side, axis=1)[:, None]) if sides else out


def one_go(P, F, V, T):
    """What one Go with the defaults should do (Alias 2027.1's rule): up to five times the best rigid move of 200 points onto the closest
    ones, without pairs over 2.5 mean distances or whose normals differ by more than 45 degrees, until none is over 1 mm apart."""
    i = [-(-j * len(P) // 200) for j in range(200)] if len(P) > 200 else list(range(len(P)))
    for _ in range(5):
        N = np.zeros_like(P)
        for f in F:
            N[f] += np.cross(P[f[1]] - P[f[0]], P[f[2]] - P[f[0]])
        N = N[i] / np.linalg.norm(N[i], axis=1)[:, None]
        Q, S = nearest(P[i], V, T, True)
        d = np.linalg.norm(P[i] - Q, axis=1)
        on = abs((N * S).sum(1)) >= np.cos(np.pi / 4)
        on &= d <= 2.5 * d[on].mean()
        p, q = P[i][on], Q[on]
        a, b = p.mean(0), q.mean(0)
        U, _s, Vt = np.linalg.svd((p - a).T @ (q - b))
        R = Vt.T @ np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
        P = (P - a) @ R.T + b
        if np.linalg.norm((p - a) @ R.T + b - q, axis=1).max() <= 1.0:
            break
    return P


def is_rigid(o, was):
    X = np.array(o.matrix_world, float) @ np.linalg.inv(np.array(was, float))
    return np.abs(X[:3, :3].T @ X[:3, :3] - np.eye(3)).max() < 1e-4 and np.linalg.det(X[:3, :3]) > 0


def move_of(o, was):
    """(turn, shift in mm) of the world move since the matrix `was`."""
    X = np.array(o.matrix_world, float) @ np.linalg.inv(np.array(was, float))
    return X[:3, :3], X[:3, 3] / k


def plate(name, f=wave, x0=-60, x1=60):
    """A bicubic surface near f."""
    kv = [0.0] * 4 + [0.25, 0.5, 0.75] + [1.0] * 4
    o = root.create_cage("STRESSP_" + name, (3, 3, kv, kv, 7, 7, [(x * k, y * k, float(f(x, y)) * k) for x in np.linspace(x0, x1, 7)
                                                              for y in np.linspace(-60, 60, 7)], None), [ctx.collection])
    root.rebuild_display(o)
    ctx.view_layer.update()
    return o


NEAR = dict(x=0.8, y=-0.6, z=1.0, deg=1.5)
DV, DF = grid(60, -60, 60, -60, 60)
SV, SF = grid(18, -30, 30, -30, 30)


# --------------------------------------------------------------------------- the blocks
def t_shapes():
    r = np.random.default_rng(5)
    dest = obj("dest", DV, DF)
    scan = obj("scan", SV, SF, rigid(**NEAR))
    want = one_go(world(scan), SF, DV, DF)
    a = run() if not pick([scan, dest]) else None
    e = float(np.linalg.norm(world(scan) - want, axis=1).max())
    case("One Go with the defaults takes Alias' steps (own numpy)", a == {'FINISHED'} and e < 2e-3, (a, e))
    want = one_go(world(scan), SF, DV, DF)
    pick([scan, dest])
    run()
    e = float(np.linalg.norm(world(scan) - want, axis=1).max())
    case("A second Go goes on from there", e < 2e-3, e)
    true = SV.copy()
    true[:, 2] = nearest(SV + [0, 0, 0], DV, DF)[:, 2]
    for name, change, keep in (
            ("outliers (15 % of the points lifted 4 to 9 mm)", "lift", 1.0), ("holes (a third of the triangles gone)", "holes", 1.0),
            ("half of the scan beyond the destination, the overlapping part picked", "over", 0.5), ("noise of 0.02 mm", "noise", 1.0)):
        V, F, T = SV.copy(), SF, np.ones(len(SV), bool)
        x0 = 0.0
        if change == "lift":
            T = r.random(len(V)) > 0.15
            V[~T, 2] += r.uniform(4, 9, (~T).sum())
        elif change == "holes":
            F = SF[r.random(len(SF)) > 0.33]
        elif change == "noise":
            V[:, 2] += 0.02 * r.standard_normal(len(V))
        else:
            V, F = grid(18, 30, 90, -30, 30)
            x0 = 60.0
        o = obj("s", V, F, rigid(x=0.4, y=-0.3, z=0.5, deg=0.5, at=(x0, 0, 0)))
        if change == "over":                        # without a region the part beyond the border pulls the scan along it (as before): not
            ms.store(o, V[F][:, :, 0].max(axis=1) < 55)       # a fault, Match Region is for that
        for _ in range(3):
            pick([o, dest])
            a = run(fit='PLANE', iterations=20, sampling='PERCENT', sampling_percent=100)
        e = float(np.linalg.norm(world(o) - V, axis=1)[T].max())
        case(f"Tangent planes, {name}: back home within 0.2 mm", a == {'FINISHED'} and e < 0.2, (a, e))
        bpy.data.objects.remove(o)


def t_frames():
    """The same scan and destination in other object frames: the same places in the world."""
    dest, scan = obj("dest", DV, DF), obj("scan", SV, SF, rigid(**NEAR))
    base = {}
    for fit in ("CLOSEST", "PLANE"):
        scan.matrix_world = rigid(**NEAR)
        ctx.view_layer.update()
        pick([scan, dest])
        run(fit=fit, acceptable=0.0)
        base[fit] = world(scan)
    clean()
    turned = Matrix.Translation(Vector((40, -25, 12)) * k) @ Matrix.Rotation(1.1, 4, Vector((0.4, -0.2, 0.9)))
    frames = {"turned and moved": turned, "scaled 0.001": turned @ Matrix.Scale(0.001, 4), "scaled unevenly": turned @ Matrix.Diagonal((2, 0.5, 1.5, 1)),
              "mirrored": turned @ Matrix.Diagonal((-1, 1, 1, 1)), "mirrored all ways, unevenly": turned @ Matrix.Diagonal((-2, -0.7, -1.2, 1))}
    for name, A in frames.items():
        for which in ("scan", "destination"):
            d = obj("dest", DV, DF, frame=A if which == "destination" else None)
            s = obj("scan", SV, SF, rigid(**NEAR), A if which == "scan" else None)
            was = s.matrix_world.copy()
            for fit in base:
                s.matrix_world = was
                ctx.view_layer.update()
                pick([s, d])
                a = run(fit=fit, acceptable=0.0)
                e = float(np.linalg.norm(world(s) - base[fit], axis=1).max())
                case(f"{which} {name}, {fit}: as without", a == {'FINISHED'} and e < (0.002 if fit == "CLOSEST" else 0.02), (a, e))
            clean()
    # a parent: turned; scaled unevenly and turned, the child turned too (its place in the world is sheared)
    for name, P, A in (("a turned parent", turned, turned.inverted() @ Matrix.Rotation(0.4, 4, 'X')),
                       ("a parent scaled unevenly", turned @ Matrix.Diagonal((3, 0.5, 1, 1)), Matrix.Rotation(0.7, 4, Vector((1, 1, 0.3))))):
        up = bpy.data.objects.new("STRESSP_up", None)
        ctx.collection.objects.link(up)
        up.matrix_world = P
        ctx.view_layer.update()
        d = obj("dest", DV, DF)
        s = obj("scan", SV, SF)
        s.parent = up
        s.matrix_basis = A
        ctx.view_layer.update()
        L = np.linalg.inv(np.array(s.matrix_world, float))                  # the vertices where they were
        s.data.vertices.foreach_set("co", ((world_of(SV, rigid(**NEAR)) * k) @ L[:3, :3].T + L[:3, 3]).astype(np.float32).ravel())
        s.data.update()
        ctx.view_layer.update()
        e0 = float(np.linalg.norm(world(s) - world_of(SV, rigid(**NEAR)), axis=1).max())
        was = s.matrix_world.copy()
        pick([s, d])
        a = run(acceptable=0.0)
        e = float(np.linalg.norm(world(s) - base["CLOSEST"], axis=1).max())
        case(f"The scan under {name}: as without, no distortion", a == {'FINISHED'} and e0 < 1e-3 and e < 0.003 and is_rigid(s, was) and s.parent == up, (a, e0, e))
        ctx.view_layer.update()
        up.location.x += 7 * k
        ctx.view_layer.update()
        e = float(np.linalg.norm(world(s) - base["CLOSEST"] - [7, 0, 0], axis=1).max())
        case(f"The scan under {name} still goes with it", e < 0.003, e)
        clean()
    # under the destination: the scan is its child
    d = obj("dest", DV, DF, frame=turned)
    s = obj("scan", SV, SF, rigid(**NEAR), parent=d)
    pick([s, d])
    a = run(acceptable=0.0)
    e = float(np.linalg.norm(world(s) - base["CLOSEST"], axis=1).max())
    case("The scan as a child of its destination", a == {'FINISHED'} and e < 0.003, (a, e))


def world_of(V, W):
    A = np.array(W, float)
    return V @ A[:3, :3].T + A[:3, 3] / k


def t_destinations():
    left, right = grid(20, -60, 0, -60, 60), grid(20, 0, 60, -60, 60, quads=True)
    a, b = obj("left", *left), obj("right", *right)
    s = obj("scan", SV, SF, rigid(**NEAR))
    pick([s, a, b])
    r = run(fit='PLANE', iterations=20)
    case("Two meshes, triangles and quads, across their joint", r == {'FINISHED'} and off(s, SV) < 0.15, off(s, SV))
    clean()
    # a surface and a mesh: the mesh continues the surface (both sampled where the surface is)
    sf = plate("srf", x0=-60, x1=0)
    S = root.surface_tuple(sf) if hasattr(root, "surface_tuple") else None
    disp = root.display_child(sf)
    V = np.array([v.co[:] for v in disp.data.vertices])
    A = np.array(disp.matrix_world, float)
    V = (V @ A[:3, :3].T + A[:3, 3]) / k
    disp.data.calc_loop_triangles()
    T = np.array([t.vertices[:] for t in disp.data.loop_triangles])
    P = V[(np.abs(V[:, 1]) < 40) & (V[:, 0] < -5)]
    inside = np.isin(np.arange(len(V)), np.flatnonzero((np.abs(V[:, 1]) < 40) & (V[:, 0] < -5)))
    t = T[inside[T].all(1)]
    new = np.cumsum(inside) - 1
    s = obj("scan", P, new[t], rigid(**NEAR))
    pick([s, sf])
    r = run(fit='PLANE', iterations=25)
    e = off(s, P)
    case("Onto a surface: a scan of its display goes home", r == {'FINISHED'} and e < 0.05, (r, e, S is not None))
    far = obj("far", *grid(4, 500, 560, 0, 60))
    s.matrix_world = rigid(**NEAR)
    pick([s, far, sf])
    r = run(fit='PLANE', iterations=25)
    case("Onto a surface and a mesh far away: the near one counts", r == {'FINISHED'} and off(s, P) < 0.05, (r, off(s, P)))
    s.matrix_world = rigid(**NEAR)
    ctx.view_layer.update()
    pick([s, sf])
    ctx.view_layer.objects.active = s                                      # the surface picked first, the only mesh is the scan
    r = run(fit='PLANE', iterations=25)
    case("The scan active: the only mesh is still the scan", r == {'FINISHED'} and off(s, P) < 0.05, (r, off(s, P)))


def t_options():
    dest = obj("dest", DV, DF)
    s = obj("scan", SV, SF)
    W = rigid(**NEAR)

    def go(**kw):
        s.matrix_world = W
        ctx.view_layer.update()
        pick([s, dest])
        r = run(acceptable=0.0, **kw)
        return r, *move_of(s, W)
    for fit in ("CLOSEST", "PLANE"):
        r, R, t = go(fit=fit, transform_mode='TRANSLATE')
        case(f"{fit}, Translate Only: no turn", r == {'FINISHED'} and np.abs(R - np.eye(3)).max() < 1e-6 and np.abs(t).max() > 0.1, (R.tolist(), t.tolist()))
        for i, ax in enumerate("XYZ"):
            on = [j == i for j in range(3)]
            r, R, t = go(fit=fit, transform_mode='TRANSLATE', translate=on)
            case(f"{fit}, Translate Direction {ax} alone", r == {'FINISHED'} and np.abs(np.delete(t, i)).max() < 1e-3 and np.abs(R - np.eye(3)).max() < 1e-6
                 and abs(t[i]) > 1e-3, t.tolist())
            r, R, t = go(fit=fit, rotation_axis=ax)
            e = np.eye(3)[i]
            case(f"{fit}, Rotational Axis {ax}", r == {'FINISHED'} and np.abs(R @ e - e).max() < 1e-5 and np.abs(R - np.eye(3)).max() > 1e-4, (R @ e).tolist())
            r, R, t = go(fit=fit, transform_mode='ROTATE', rotation_axis=ax)
            c = world_of(SV, W).mean(0)
            case(f"{fit}, Rotate Only about {ax}: the scan's middle stays", r == {'FINISHED'} and np.abs(R @ c + t - c).max() < 2e-3 and np.abs(R @ e - e).max() < 1e-5,
                 (R @ c + t - c).tolist())
        r, R, t = go(fit=fit, transform_mode='TRANSLATE', translate=(False,) * 3)
        case(f"{fit}, nothing free: nothing moves", r == {'FINISHED'} and np.abs(R - np.eye(3)).max() < 1e-6 and np.abs(t).max() < 1e-4, (r, t.tolist()))
    # By percentage
    at = {}
    for p in (0.01, 1, 5, 20, 50, 99.9, 100):
        r, R, t = go(fit='PLANE', sampling='PERCENT', sampling_percent=p, iterations=20)
        at[p] = off(s, SV)
        case(f"By percentage {p}: runs, a rigid move", r == {'FINISHED'} and is_rigid(s, W), (r, at[p]))
    case("By percentage 20 and more: home within 0.15 mm", max(at[p] for p in (20, 50, 99.9, 100)) < 0.15, at)
    r, R, t = go(iterations=200)
    a = off(s, SV)
    r, R, t = go(iterations=1)
    case("Closest points: 200 iterations end nearer than one", a < off(s, SV), (a, off(s, SV)))


def t_points():
    far = rigid(x=300, y=-80, z=120, deg=143, axis=(0.2, -1, 0.4))
    dest = obj("dest", DV, DF)
    s = obj("scan", SV, SF)

    def go(ids, to=None, **kw):
        s.matrix_world = far
        ctx.view_layer.update()
        A = world(s)[ids]
        B = SV[ids if to is None else to]
        pick([s, dest])
        r = run(points=json.dumps({"mesh": (A * k).tolist(), "dest": (B * k).tolist()}), **kw)
        return r, world(s)[ids], B
    r, A, B = go([5])
    R, _t = move_of(s, far)
    case("Feature Points, 1 pair: a shift only", r == {'FINISHED'} and np.abs(A - B).max() < 1e-3 and np.abs(R - np.eye(3)).max() < 1e-5, np.abs(A - B).max())
    r, A, B = go([0, 300])
    case("Feature Points, 2 pairs: both meet", r == {'FINISHED'} and np.abs(A - B).max() < 2e-3 and is_rigid(s, far), np.abs(A - B).max())
    r, A, B = go([0, 18, 342])
    case("Feature Points, 3 pairs: home", r == {'FINISHED'} and off(s, SV) < 5e-3, off(s, SV))
    V, F = grid(18, -30, 30, -30, 30, lambda x, y: 0 * x)
    s.data = obj("flat", V, F).data
    r, A, B = go([0, 9, 18], [0, 9, 18])
    s.data = obj("scan2", SV, SF).data
    r, A, B = go([0, 20, 40, 360])
    case("Feature Points, 4 pairs: home", r == {'FINISHED'} and off(s, SV) < 5e-3, off(s, SV))
    s.matrix_world = far
    ctx.view_layer.update()
    line = np.array([[0, 0, 0], [10, 5, 2], [20, 10, 4], [40, 20, 8]], float)        # in a line, on both sides
    A = world_of(line, far)
    pick([s, dest])
    r = run(points=json.dumps({"mesh": (A * k).tolist(), "dest": (line * k).tolist()}))
    X = np.array(s.matrix_world, float) @ np.linalg.inv(np.array(far, float))
    got = A @ X[:3, :3].T + X[:3, 3] / k
    d = line[3] / np.linalg.norm(line[3])
    u = np.array(far, float)[:3, :3] @ d
    turn = math.degrees(math.acos(min(1.0, (np.trace(X[:3, :3]) - 1) / 2)))
    least = math.degrees(math.acos(max(-1.0, min(1.0, float(u @ d)))))
    case("Feature Points in a line: they meet, by the smallest turn", r == {'FINISHED'} and np.abs(got - line).max() < 5e-3 and abs(turn - least) < 0.05, (np.abs(got - line).max(), turn, least))
    s.matrix_world = far
    ctx.view_layer.update()
    A = world(s)[[0, 18, 342, 200, 77]]
    pick([s, dest])
    r = run(points=json.dumps({"mesh": (A * k).tolist(), "dest": (SV[[0, 18, 342]] * k).tolist()}))
    case("Feature Points, 5 and 3: the first three count", r == {'FINISHED'} and off(s, SV) < 5e-3, off(s, SV))
    for name, pts in (("no point on the destination", {"mesh": (A * k).tolist(), "dest": []}), ("no point on the scan", {"mesh": [], "dest": (SV[:3] * k).tolist()})):
        s.matrix_world = far
        ctx.view_layer.update()
        pick([s, dest])
        r = run(points=json.dumps(pts))
        case(f"Feature Points, {name}: refused, the scan stays", r == {'CANCELLED'} and np.abs(np.array(s.matrix_world) - np.array(far)).max() < 1e-6, r)
    # pivots
    c = SV[171]
    for name, pts in (("a pivot", [c]), ("an axis", [c, c + [0, 0, 10]]), ("an axis of two equal points", [c, c])):
        W = rigid(deg=3.0, axis=(0, 0, 1), at=c)
        s.matrix_world = W
        ctx.view_layer.update()
        pick([s, dest])
        r = run(fit='PLANE', iterations=20, transform_mode='TRANSLATE', points=json.dumps({"pivot": [(p * k).tolist() for p in map(np.asarray, pts)]}))
        X = np.array(s.matrix_world, float) @ np.linalg.inv(np.array(W, float))
        stay = max(np.abs(p @ X[:3, :3].T + X[:3, 3] / k - p).max() for p in map(np.asarray, pts))
        case(f"With {name}: it stays, the scan turns home", r == {'FINISHED'} and stay < 1e-3 and off(s, SV) < 0.1, (r, stay, off(s, SV)))


def t_region():
    # a scan whose right half does not belong to the destination: only the left half is picked
    V = SV.copy()
    V[V[:, 0] > 2, 2] += 6.0
    dest = obj("dest", DV, DF)
    s = obj("scan", V, SF, rigid(x=0.4, y=-0.3, z=0.5, deg=0.5))
    left = V[SF].max(axis=1)[:, 0] < 1
    ms.store(s, left)
    n = V[:, 0] < 1
    for _ in range(2):
        pick([s, dest])
        r = run(fit='PLANE', method='REGION', region_done=True, iterations=20, sampling='PERCENT', sampling_percent=100)
    e = float(np.linalg.norm(world(s) - V, axis=1)[n].max())
    case("Match Region on the scan: the picked half goes home", r == {'FINISHED'} and e < 0.15, (r, e))
    case("Match Region: the picked faces stay picked", int(sum(p.select for p in s.data.polygons)) == int(left.sum()))
    clean()
    # the destination has a second sheet 1.5 mm above, picked is the lower one
    A, B = grid(30, -60, 60, -60, 60), grid(30, -60, 60, -60, 60, lambda x, y: wave(x, y) + 1.5)
    d = obj("two", np.vstack([A[0], B[0]]), np.vstack([A[1], B[1] + len(A[0])]))
    s = obj("scan", SV, SF, rigid(x=0.2, z=1.2, deg=0.3))
    ms.store(d, np.arange(len(d.data.polygons)) < len(A[1]))
    pick([s, d])
    r = run(fit='PLANE', iterations=20)
    case("Match Region on the destination: only its picked sheet counts", r == {'FINISHED'} and off(s, SV) < 0.15, (r, off(s, SV)))
    ms.store(d, np.ones(len(d.data.polygons), bool))
    s.matrix_world = rigid(z=1.2)
    ctx.view_layer.update()
    pick([s, d])
    r = run(fit='PLANE', iterations=20, transform_mode='TRANSLATE')
    case("Everything picked on the destination: as nothing picked (the nearer sheet)", r == {'FINISHED'} and abs(world(s)[:, 2].mean() - SV[:, 2].mean() - 1.5) < 0.1,
         world(s)[:, 2].mean() - SV[:, 2].mean())


def t_edges():
    dest = obj("dest", DV, DF)
    # already in place
    same = obj("same", DV, DF)
    for fit in ("CLOSEST", "PLANE"):
        was = same.matrix_world.copy()
        pick([same, dest])
        r = run(fit=fit)
        case(f"{fit}, already in place: it stays", r == {'FINISHED'} and off(same, DV) < 1e-3 and is_rigid(same, was), (r, off(same, DV)))
    # far away: rigid, nearer than before, no spin about the border
    s = obj("scan", SV, SF, rigid(x=900, y=40, z=30))
    was = s.matrix_world.copy()
    pick([s, dest])
    r = run()
    R, _t = move_of(s, was)
    case("Far away: a rigid move", r == {'FINISHED'} and is_rigid(s, was) and np.isfinite(world(s)).all(), r)
    clean()
    # beside a flat strip: all closest points on its straight border
    fV, fF = grid(12, -60, 0, -60, 60, lambda x, y: 0 * x)
    tilt = rigid(deg=33, axis=(0.3, 1, 0.2))
    d = obj("strip", world_of(fV, tilt), fF)
    V, F = grid(12, 0, 30, -40, 40, lambda x, y: 0 * x + 1.0)
    s = obj("beside", world_of(V + [8, 0, 0], tilt), F)
    was = s.matrix_world.copy()
    pick([s, d])
    r = run()
    R, _t = move_of(s, was)
    turn = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2))))
    case("Beside a flat sheet, all places on its straight border: no spin about it", r == {'FINISHED'} and is_rigid(s, was) and turn < 1.0, (r, turn))
    clean()
    # a tilted flat plate holds a flat scan in three directions only: it does not slide away
    rng = np.random.default_rng(2)
    fV, fF = grid(40, -60, 60, -60, 60, lambda x, y: 0 * x)
    d = obj("flat", world_of(fV, tilt), fF)
    V, F = grid(20, -20, 20, -20, 20, lambda x, y: 0 * x)
    V[:, 2] += 0.02 * rng.standard_normal(len(V))
    s = obj("flats", world_of(V + [0, 0, 0.7], tilt), F)
    was = s.matrix_world.copy()
    pick([s, d])
    r = run(fit='PLANE', iterations=20)
    X = np.array(s.matrix_world, float) @ np.linalg.inv(np.array(was, float))
    c = world_of(np.array([[0, 0, 0.7]]), tilt)[0]
    n = np.array(tilt, float)[:3, 2]
    go = X[:3, :3] @ c + X[:3, 3] / k - c
    along = float(np.linalg.norm(go - (go @ n) * n))
    case("Tangent planes on a tilted flat plate: down by 0.7 mm, no sliding", r == {'FINISHED'} and abs(go @ n + 0.7) < 0.02 and along < 0.05, (float(go @ n), along))
    clean()
    dest = obj("dest", DV, DF)
    # tiny meshes: one triangle, a quad, a tetrahedron; and tiny in size
    for name, V, F in (("one triangle", [[0, 0, 0], [9, 0, 0], [0, 7, 0]], [[0, 1, 2]]), ("a quad", [[0, 0, 0], [9, 0, 0], [9, 7, 0], [0, 7, 0]], [[0, 1, 2, 3]])):
        V = np.array(V, float)
        V[:, 2] = nearest(np.column_stack([V[:, :2], wave(V[:, 0], V[:, 1])]), DV, DF)[:, 2]
        s = obj("tiny", V + [0, 0, 0.5], F)
        was = s.matrix_world.copy()
        a = np.linalg.norm(world(s) - nearest(world(s), DV, DF), axis=1).mean()
        pick([s, dest])
        r = run(acceptable=0.0)
        b = np.linalg.norm(world(s) - nearest(world(s), DV, DF), axis=1).mean()
        case(f"{name}: Closest points brings it nearer", r == {'FINISHED'} and is_rigid(s, was) and b < 0.5 * a, (r, a, b))
        was = s.matrix_world.copy()
        pick([s, dest])
        r = run(fit='PLANE')
        case(f"{name}: Tangent planes refuses, it stays", r == {'CANCELLED'} and np.abs(np.array(s.matrix_world) - np.array(was)).max() == 0.0, r)
    small = 0.01 / 60
    d, s = obj("d001", DV * small, DF), obj("s001", SV * small, SF, rigid(x=0.8 * small, y=-0.6 * small, z=1.0 * small, deg=1.5))
    pick([s, d])
    r = run(fit='PLANE', iterations=20)
    case("A part of 0.01 mm goes home", r == {'FINISHED'} and off(s, SV * small) < 0.15 * small, (r, off(s, SV * small) / small))
    clean()
    dest = obj("dest", DV, DF)
    # loose vertices and edges in both
    V = np.vstack([SV, [[0, 0, 40], [5, 5, 40], [-60, 3, 90]]])
    s = obj("loose", V, SF, rigid(**NEAR))
    d2 = obj("dloose", np.vstack([DV, [[0, 0, 1.0], [1, 1, 1.0]]]), DF)
    pick([s, d2])
    r = run(fit='PLANE', iterations=20)
    e = float(np.linalg.norm(world(s) - V, axis=1)[:len(SV)].max())
    case("Loose vertices in the scan and the destination", r == {'FINISHED'} and e < 0.15, (r, e))
    # triangles without an area, n-gons, concave quads
    s = obj("degenerate", SV, np.vstack([SF, [[0, 0, 1], [5, 6, 7]]]), rigid(**NEAR))
    pick([s, dest])
    case("Triangles without an area", run(fit='PLANE', iterations=20) == {'FINISHED'} and off(s, SV) < 0.15, off(s, SV))
    # shared mesh data: the other instance stays
    s.matrix_world = rigid(**NEAR)
    twin = bpy.data.objects.new("STRESSP_twin", s.data)
    ctx.collection.objects.link(twin)
    twin.location = (500 * k, 0, 0)
    ctx.view_layer.update()
    P = world(twin)
    pick([s, dest])
    run()
    case("An instance of the scan stays where it is", np.abs(world(twin) - P).max() < 1e-6)
    s.matrix_world = rigid(**NEAR)
    ctx.view_layer.update()
    pick([s, twin])
    case("The scan's own instance as destination", run() == {'FINISHED'})


def t_modifiers():
    # a destination seen with a Mirror modifier: the scan lies on its mirrored half
    V, F = grid(20, 0, 60, -60, 60)
    d = obj("half", V, F)
    m = d.modifiers.new("Mirror", 'MIRROR')
    m.use_axis = (True, False, False)
    ctx.view_layer.update()
    Vs, Fs = grid(18, -45, -5, -30, 30)
    s = obj("scan", Vs, Fs, rigid(x=0.4, y=-0.3, z=0.5, deg=0.5))
    seen = Vs.copy()
    seen[:, 2] = 5 * np.sin(-Vs[:, 0] / 11) * np.cos(Vs[:, 1] / 13) + 0.004 * Vs[:, 0] ** 2
    s.data.vertices.foreach_set("co", (seen * k).astype(np.float32).ravel())
    s.data.update()
    ctx.view_layer.update()
    pick([s, d])
    r = run(fit='PLANE', iterations=25)
    case("A destination with a Mirror modifier counts as it is seen", r == {'FINISHED'} and off(s, seen) < 0.2, (r, off(s, seen)))
    clean()
    d = obj("dest", DV, DF)
    s = obj("scan", SV - [0, 0, 4], SF, rigid(x=0.3, z=0.6))
    m = s.modifiers.new("Displace", 'DISPLACE')
    m.direction, m.strength, m.mid_level = 'Z', 4 * k, 0.0
    ctx.view_layer.update()
    pick([s, d])
    r = run(fit='PLANE', iterations=20)
    case("A scan with a Displace modifier is placed as it is seen", r == {'FINISHED'} and off(s, SV - [0, 0, 4]) < 0.15, (r, off(s, SV - [0, 0, 4])))


def t_wrong():
    dest, s = obj("dest", DV, DF), obj("scan", SV, SF, rigid(**NEAR))
    was = s.matrix_world.copy()

    def still():
        return np.abs(np.array(s.matrix_world) - np.array(was)).max() == 0.0
    pick([])
    ctx.view_layer.objects.active = None
    case("Nothing picked: refused", run() == {'CANCELLED'})
    pick([s])
    case("One mesh picked: refused", run() == {'CANCELLED'} and still())
    c = G["ce"].new_curve(ctx, "STRESSP_crv", sc.curve_from_cvs([(x * k, 0.0, 0.0) for x in (0, 5, 10, 20)], 3, "uniform")) if "ce" in G else None
    if c is not None:
        pick([s, c])
        case("A mesh and a curve: refused", run() == {'CANCELLED'} and still())
    sf = plate("only")
    pick([sf])
    case("Only a surface: refused", run() == {'CANCELLED'})
    bare = obj("bare", [[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.zeros((0, 3), int))
    pick([s, bare])
    case("A destination without faces: refused, the scan stays", run() == {'CANCELLED'} and still())
    pick([bare, dest])
    case("A scan without faces: refused", run() == {'CANCELLED'})
    none = obj("empty", np.zeros((0, 3)), np.zeros((0, 3), int))
    pick([none, dest])
    case("An empty mesh as scan: refused", run() == {'CANCELLED'})
    pick([s, none])
    case("An empty mesh as destination: refused", run() == {'CANCELLED'} and still())
    for name, scale in (("flat (one scale 0)", (1, 1, 0)), ("nothing", (0, 0, 0))):
        z = obj("zero", SV, SF)
        z.scale = scale
        ctx.view_layer.update()
        pick([z, dest])
        r = run()
        case(f"A scan scaled to {name}: an answer, no traceback", isinstance(r, set) and np.isfinite(world(z)).all(), r)
        pick([s, z])
        r = run()
        case(f"A destination scaled to {name}: an answer, no traceback", isinstance(r, set) and np.isfinite(world(s)).all(), r)
        s.matrix_world = was
        ctx.view_layer.update()
        was = s.matrix_world.copy()
    bad = obj("nan", SV, SF)
    bad.data.vertices[7].co.z = float("nan")
    for obs in ([bad, dest], [s, bad]):
        pick(obs)
        r = run()
        case(f"A vertex that is not a number in the {'scan' if obs[0] is bad else 'destination'}: refused, nothing moves", r == {'CANCELLED'} and still()
             and np.abs(np.array(bad.matrix_world) - np.eye(4)).max() == 0.0, r)
    for kw in ({"iterations": 1}, {"acceptable": float("nan")}, {"cull_angle": 180.0, "fit": 'PLANE'}, {"cull_by_distance": False, "cull_by_angle": False, "fit": 'PLANE'}):
        s.matrix_world = was
        ctx.view_layer.update()
        pick([s, dest])
        r = run(**kw)
        case(f"{kw}: an answer, all finite", isinstance(r, set) and np.isfinite(world(s)).all(), r)
    # upside down and 90 degrees off: no counterpart by the normals
    s.matrix_world = rigid(deg=90, axis=(1, 0, 0))
    ctx.view_layer.update()
    held = s.matrix_world.copy()
    pick([s, dest])
    r = run(fit='PLANE', cull_angle=0.1)
    case("Tangent planes, no pair within the angle: refused, not reported as done", r == {'CANCELLED'} or is_rigid(s, held), r)
    # held by a constraint
    s.matrix_world = was
    s.constraints.new('LIMIT_LOCATION').use_min_x = True
    s.constraints[0].min_x = 5 * k
    ctx.view_layer.update()
    loc = s.location.copy()
    pick([s, dest])
    r = run()
    case("A scan held by a constraint: refused, its own place unchanged", r == {'CANCELLED'} and (s.location - loc).length < 1e-6 * k, (r, (s.location - loc).length / k))


def t_hidden():
    dest, s, other = obj("dest", DV, DF), obj("scan", SV, SF, rigid(**NEAR)), obj("other", *grid(5, -60, 60, -60, 60, lambda x, y: wave(x, y) + 1.2))
    other.hide_set(True)
    pick([s, dest])
    r = run(fit='PLANE', iterations=20)
    case("A hidden mesh nearby does not count", r == {'FINISHED'} and off(s, SV) < 0.15, off(s, SV))
    s.matrix_world = rigid(**NEAR)
    dest.data.polygons.foreach_set("hide", np.arange(len(DF)) % 7 == 0)
    dest.data.update()
    ctx.view_layer.update()
    pick([s, dest])
    r = run(fit='PLANE', iterations=20)
    case("Faces of the destination hidden in Edit Mode still count", r == {'FINISHED'} and off(s, SV) < 0.15, off(s, SV))


def t_map():
    # the sign: a scan 0.5 mm on the outer side of a mirrored destination is as on that of a plain one
    for name, A in (("plain", None), ("mirrored", Matrix.Diagonal((-1, 1, 1, 1)))):
        V, F = grid(20, -60, 60, -60, 60, lambda x, y: 0 * x)
        d = obj("ref", V, F if A is None else F[:, ::-1], frame=A)
        s = obj("up", *grid(10, -30, 30, -30, 30, lambda x, y: 0 * x + 0.5))
        ctx.view_layer.update()
        up = (d.matrix_world.to_3x3().inverted().transposed() @ d.data.polygons[0].normal).z       # the side Blender shows outside
        pick([s, d])
        ops.deviation_map('EXEC_DEFAULT', colour_set=json.dumps([s.name]), reference_set=json.dumps([d.name]))
        st = dm.STATE["stats"]
        case(f"Deviation Map to a {name} mesh: positive on its outer side", st and abs(st[0] / k - math.copysign(0.5, up)) < 1e-3, (st and st[0] / k, up))
        clean()
    dest = plate("map")
    s = obj("scan", SV, SF, rigid(x=0.2, z=0.5))
    pick([s, dest])
    r = run(show_map=True)
    st = dm.STATE["stats"]
    P = [tuple(map(float, p)) for p in world(s) * k]
    G_, loops = sys.modules[M + ".diagnose"].face_of(dest)
    d = np.array([sc.face_closest_many(G_, loops, [p])[0][3] for p in P]) / k
    case("Show Deviation Map on a surface: the greatest distance as point by point", r == {'FINISHED'} and st and abs(max(abs(st[0]), abs(st[1])) / k - d.max()) < 1e-4,
         (st, d.max()))


def t_rerun():
    """What the options window does: the scan back, the inputs by sc_inputs, nothing picked; another option; twice in a row."""
    dest, s = obj("dest", DV, DF), obj("scan", SV, SF, rigid(**NEAR))
    pick([s, dest])
    run(iterations=2, acceptable=0.0)
    once = world(s)
    for name in ("again", "a third time"):
        s.matrix_world = rigid(**NEAR)
        ctx.view_layer.update()
        pick([])
        r = run(iterations=2, acceptable=0.0, sc_inputs=json.dumps([s.name, dest.name]))
        case(f"The options window's re-run {name}: the same place", r == {'FINISHED'} and np.abs(world(s) - once).max() < 1e-4, (r, np.abs(world(s) - once).max()))
    s.matrix_world = rigid(**NEAR)
    ctx.view_layer.update()
    pick([])
    r = run(iterations=2, acceptable=0.0, transform_mode='TRANSLATE', sc_inputs=json.dumps([s.name, dest.name]))
    case("The options window's re-run with another option changes the result", r == {'FINISHED'} and np.abs(world(s) - once).max() > 0.05)
    a = []
    for _ in range(12):
        pick([s, dest])
        run()
        a.append(np.linalg.norm(world(s) - nearest(world(s), DV, DF), axis=1).mean())
    case("Run again and again: it never gets worse by more than 1 %", all(y <= x * 1.01 + 1e-4 for x, y in zip(a, a[1:])), a)


def t_steps():
    """The steps in the view, with made-up events over a made-up view from above (20 x 20 mm)."""
    V, F = grid(20, 0, 20, 700, 720, lambda x, y: 0.05 * (x - 9) ** 2 + 0.03 * (y - 712) ** 2)
    d, s = obj("dest", V, F), obj("scan", V, F, rigid(x=0.3, y=0.2, z=0.4))
    opts = {"rotation_axis": 'Z', "fit": 'PLANE', "iterations": 7, "transform_mode": 'BOTH', "translate": [True, True, False]}
    seen = []
    real = mp.position_mesh

    def spy(*a, **kw):
        seen.append(a)
        return real(*a, **kw)
    mp.position_mesh = spy
    try:
        pick([s, d])
        with G["_MadeUpView"]([s, d], 700, ms._Step, mp.SURFCORE_OT_mesh_position_points, scan=s.name, dests=json.dumps([d.name]), options=json.dumps(opts),
                              tree=None, stage="mesh", pts={"mesh": [], "dest": [], "pivot": []}) as v:
            v.op.begin(v.cx)
            at = [(100, 100), (300, 120), (200, 320)]
            for x, y in at:
                v.ev('LEFTMOUSE', 'PRESS', x, y)
            v.button("Points On Destination")
            for x, y in at:
                v.ev('LEFTMOUSE', 'PRESS', x, y)
            n = {key: len(p) for key, p in v.op.pts.items()}
            got = np.array(v.op.pts["dest"]) / k
            want = np.array([[x / 20, 700 + y / 20] for x, y in at])
            case("Points step: three clicks on each, where the mouse was", n == {"mesh": 3, "dest": 3, "pivot": 0} and np.abs(got[:, :2] - want).max() < 1e-3
                 and np.abs(got - nearest(got, V, F)).max() < 1e-3, (n, got.tolist()))
            v.button("Add Pivot Constraints")
            v.ev('LEFTMOUSE', 'PRESS', 200, 200)
            case("Points step: a pivot takes the point pairs' place", {key: len(p) for key, p in v.op.pts.items()} == {"mesh": 0, "dest": 0, "pivot": 1})
            v.button("Go")
        a = seen[-1] if seen else ()
        case("Points step: Go runs with the tool's options (Rotational Axis Z, 7 iterations, Tangent planes)", len(a) > 6 and a[2] == 7 and a[6] == (False, False, True)
             and a[-2] is False, a[2:])
        s.matrix_world = rigid(x=0.3, y=0.2, z=0.4)
        ctx.view_layer.update()
        pick([s, d])
        with G["_MadeUpView"]([s, d], 700, ms._Step, ms._RegionStep, mp.SURFCORE_OT_mesh_position_region, scan=s.name, dests=json.dumps([d.name]),
                              options=json.dumps(opts)) as v:
            v.op.begin(v.cx)
            v.button("Go")
        a = seen[-1]
        case("Match Region step: Go runs with the tool's options, nothing picked is the whole scan", len(a) > 6 and a[2] == 7 and a[6] == (False, False, True)
             and a[5] == (True, True, False), a[2:])
    finally:
        mp.position_mesh = real


def t_undo():
    if bpy.app.background:
        case("Undo: not run in the background (ed.undo needs a window; run this block with --window)", True)
        return
    win = ctx.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    dest, s = obj("dest", DV, DF), obj("scan", SV, SF, rigid(**NEAR))
    names = s.name, dest.name

    def there():
        return world(bpy.data.objects[names[0]])
    with ctx.temp_override(window=win, area=area, region=region):
        pick([s, dest])
        bpy.ops.ed.undo_push(message="setup")
        a = there()
        ops.mesh_positioning('EXEC_DEFAULT', True, iterations=2, acceptable=0.0)
        ctx.view_layer.update()
        b = there()
        bpy.ops.ed.undo()
        ctx.view_layer.update()
        c = there()
        bpy.ops.ed.redo()
        ctx.view_layer.update()
        e = there()
    case("Undo puts the scan back, redo moves it again", np.abs(a - b).max() > 0.1 and np.abs(a - c).max() < 1e-4 and np.abs(b - e).max() < 1e-4,
         (np.abs(a - b).max(), np.abs(a - c).max(), np.abs(b - e).max()))


BLOCKS = (("shapes", t_shapes), ("frames", t_frames), ("destinations", t_destinations), ("options", t_options), ("points", t_points), ("region", t_region),
          ("edges", t_edges), ("modifiers", t_modifiers), ("wrong", t_wrong), ("hidden", t_hidden), ("map", t_map), ("rerun", t_rerun), ("steps", t_steps),
          ("undo", t_undo))
for nm, fn in BLOCKS:
    if os.environ.get("STRESS_ONLY") and nm not in os.environ["STRESS_ONLY"].split(","):
        continue
    guard(nm, fn)

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:900]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
