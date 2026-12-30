# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks of Design Helper's Pendulum Test maths (pendulum.py) without Blender: python dev/test_pendulum.py
Made-up shapes with answers known by calculation, and a brute force of many points against the impactor's section."""
import importlib.util
import math
import pathlib
import sys
import time
import types

import numpy as np

FOLDER = pathlib.Path(__file__).resolve().parent.parent / "blender_addon" / "surfcore_surfacing"
pack = types.ModuleType("helperpack")
pack.__path__ = [str(FOLDER)]
sys.modules["helperpack"] = pack
for n in ("carlines", "pendulum"):
    spec = importlib.util.spec_from_file_location("helperpack." + n, FOLDER / (n + ".py"))
    m = importlib.util.module_from_spec(spec)
    sys.modules["helperpack." + n] = m
    spec.loader.exec_module(m)
cl, pe = sys.modules["helperpack.carlines"], sys.modules["helperpack.pendulum"]
GOOD, BAD = [], []


def check(name, got, want=True, tol=0.0):
    ok = abs(got - want) <= tol if tol else got == want
    (GOOD if ok else BAD).append(name)
    if not ok:
        print("FAIL", name, got, "wanted", want)


def grid_part(f, u, v, role="", name="", exact=False):
    """A surface f(u, v) -> (..., 3) as triangles on the grid u x v; exact: with its frames, as from a NURBS surface."""
    U, V = np.meshgrid(u, v, indexing='ij')
    P = f(U.ravel(), V.ravel())
    n, m = len(u), len(v)
    i = (np.arange(n - 1)[:, None] * m + np.arange(m - 1)).ravel()
    T = np.concatenate([np.stack([i, i + m, i + 1], 1), np.stack([i + 1, i + m, i + m + 1], 1)])
    if not exact:
        return cl.Part(P, T, role=role, name=name)
    uv = np.stack([U.ravel(), V.ravel()], 1)

    def frames(w):
        h = 1e-4
        a, b = w[:, 0], w[:, 1]
        return f(a, b), (f(a + h, b) - f(a - h, b)) / (2 * h), (f(a, b + h) - f(a, b - h)) / (2 * h)
    return cl.Part(P, T, uv, frames, None, role, name, lambda: (u[0], u[-1], v[0], v[-1]))


def wall(x, y0, y1, z0, z1, role="", n=2):
    return grid_part(lambda a, b: np.stack([np.full(np.shape(a), float(x)), a, b], -1), np.linspace(y0, y1, n), np.linspace(z0, z1, n), role, role.lower())


def ball(c, r, role="", n=60, exact=True):
    c = np.array(c, float)
    f = lambda a, b: c + r * np.stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)], -1)
    return grid_part(f, np.linspace(0, 2 * math.pi, n + 1), np.linspace(-1.55, 1.55, n // 2 + 1), role, role.lower(), exact)


def brute(P, hit):
    return min(float(hit.value(P, b).min()) for b in (pe.CONTOUR, pe.PLATE))


# the impactor's section against the figure's dimensions
z = np.linspace(-90, 90, 180001)
e = pe.profile(z)
check("nose at 0", float(pe.profile(np.array([0.0]))[0]), 0.0, 1e-12)
check("steady", bool((np.abs(np.diff(e[np.isfinite(e)])) < 0.005).all()))
check("convex", bool((np.diff(e[np.isfinite(e)], 2) > -1e-9).all()))
check("ends at plane A", float(e[np.isfinite(e)].max()), 76.0, 0.005)
check("5 degrees", math.degrees(math.atan((pe.profile(np.array([40.0])) - pe.profile(np.array([20.0])))[0] / 20.0)), 5.0, 1e-9)
check("15 degrees", math.degrees(math.atan(5.0 / (pe.profile(np.array([70.0])) - pe.profile(np.array([65.0])))[0])), 15.0, 1e-9)
check("edge at 57 less its radius", float(pe.profile(np.array([57.0]))[0]) > 57 * math.tan(math.radians(5)) - 0.05)
check("width 610", bool(np.isfinite(pe.behind(np.array([304.99]), np.array([0.0]), 0))[0] and not np.isfinite(pe.behind(np.array([305.01]), np.array([0.0]), 0))[0]))
check("round end 102", float(pe.behind(np.array([203 + 102 * math.sin(0.7)]), np.array([0.0]), 0)[0]), 102 * (1 - math.cos(0.7)), 1e-9)
check("plate 140 to 1055 at 445", [bool(np.isfinite(pe.behind(np.array([0.0]), np.array([h - 445.0]), 1))[0]) for h in (139.9, 140.1, 1054.9, 1055.1)], [False, True, True, False])
check("plane A 76 behind", float(pe.behind(np.array([0.0]), np.array([300.0]), 1)[0]), 76.0, 1e-9)

# flat walls: known by calculation
bumper = wall(0, -800, 800, 300, 550, "BUMPER")
for x, z0, z1, want, face in ((30, 460, 600, 30.0 + pe.profile(np.array([15.0]))[0], 0), (30, 600, 800, 106.0, 1), (10, 500, 700, None, None), (50, 100, 200, 126.0, 1)):
    lamp = wall(x, 100, 250, z0, z1, "LAMP")
    F = pe.field_of([bumper, lamp], 1)
    r = pe.test(F, pe.Hit(1, at=0.0))
    if want is None:
        want = x + float(pe.profile(np.array([z0 - 445.0]))[0])
        face = 0
    check(f"wall {x} {z0} first", r["first"].g, 0.0, 1e-6)
    check(f"wall {x} {z0} travel", r["rows"][0][0], want, 2e-3)
    check(f"wall {x} {z0} face", (r["rows"][0][2].body, r["rows"][0][1]), (face, ("LAMP", 1)))
# beside the impactor: not touched
F = pe.field_of([bumper, wall(5, 310, 500, 420, 470, "LAMP")], 1)
check("beside", pe.test(F, pe.Hit(1))["rows"], [])
check("beside, moved there", pe.test(F, pe.Hit(1, at=150.0))["rows"][0][0], 5.0, 1e-3)
# rear: the same the other way round
F = pe.field_of([wall(4000, -800, 800, 300, 550, "BUMPER"), wall(3950, 100, 250, 600, 800, "LAMP")], -1)
r = pe.test(F, pe.Hit(-1))
check("rear travel", r["rows"][0][0], 126.0, 1e-3)
check("rear first", r["first"].g, -4000.0, 1e-6)
# the bumper is not known: only named parts are listed; else the others, too
F = pe.field_of([wall(0, -800, 800, 300, 550), wall(20, -100, 100, 440, 450, "GRILLE")], 1)
check("bumper not known", [q[1] for q in pe.test(F, pe.Hit(1), named=False)["rows"]], [("GRILLE", 0)])
check("bumper not known, all", [q[1][0] for q in pe.test(F, pe.Hit(1), named=True)["rows"]], ["OTHER", "GRILLE"])

# a ball against the impactor: brute force of its points, straight and at the corners, coarse triangles with the exact surface behind them
rng = np.random.default_rng(4)
a, b = np.meshgrid(np.linspace(0, 2 * math.pi, 2501), np.linspace(-1.55, 1.55, 1601), indexing='ij')
far = 0.0
for i in range(14):
    c, rad = np.array([rng.uniform(100, 250), rng.uniform(-330, 330), rng.uniform(250, 800)]), rng.uniform(30, 90)
    if 0.0 < c[2] < 1055:
        lamp = ball(c, rad, "LAMP", 40)
        Q = c + rad * np.stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)], -1).reshape(-1, 3)
        hit = pe.Hit(1, *((0, 60.0, rng.uniform(-50, 50)) if i % 3 == 0 else (1 if i % 3 == 1 else -1, rng.uniform(55, 65), 0.0)))
        if hit.side:
            hit = hit.moved(at=float(c @ hit.q + rng.uniform(-250, 250)))
        F = pe.Field([lamp])
        got = pe.least(F, np.arange(len(F.X)), hit)
        want = brute(Q, hit)
        if np.isfinite(want):
            far = max(far, abs(got.g - want))
        else:
            check("not reached", np.isfinite(got.g), False)
check("balls against brute force", far, 0.0, 0.02)
print(f"balls: at most {far:.4f} mm off")

# large triangles that only just reach the body, against many points on them
worst = 0.0
for i in range(60):
    X = rng.uniform((-50, -600, 0), (300, 600, 1300), (1, 3, 3))
    F = pe.Field([cl.Part(X[0], [[0, 1, 2]])])
    w = rng.dirichlet((1, 1, 1), 400000)
    hit = pe.Hit(1, int(rng.integers(-1, 2)), 60.0, 0.0)
    for body in (0, 1):
        g = [pe.least(F, np.arange(1), hit, bodies=(body,)).g]
        want = float(hit.value(w @ X[0], body).min())
        if np.isfinite(want):
            worst = max(worst, float(g[0]) - want)
        low = hit.bound(X, body)[0]
        check("bound below", bool(low <= min(want, g[0]) + 1e-9))
check("triangles of a metre: nothing better among 400 000 points", bool(worst < 0.25))      # (a sliver at the plate's upper edge; the others under 0.02)
print(f"triangles: at most {worst:.4f} mm above the best of many points")

# a round front (a cylinder of radius R standing up, the middle at x = R): the corner, the first contact, the travel to a lamp in it
R = 1200.0
f = lambda a, z, r=R: np.stack([R - r * np.cos(a), r * np.sin(a), z], -1)
front = grid_part(f, np.linspace(-1.2, 1.2, 41), np.linspace(200, 560, 7), "BUMPER", "b", True)
lampf = lambda a, z: f(a, z, R - 40.0)
lamps = [grid_part(lampf, np.linspace(*sorted((s * 0.45, s * 0.75)), 7), np.linspace(600, 750, 5), "LAMP", "l", True) for s in (1, -1)]
parts = [front] + lamps
F = pe.field_of(parts, 1)
for s in (1, -1):
    hit, f0 = pe.corner_place(F, pe.Hit(1, s))
    a = s * math.radians(30.0)                                    # the tangent at 60 degrees to the centre plane: the normal 30 degrees off it
    check(f"corner {s} place", float(np.linalg.norm((f0.P - [R - R * math.cos(a), R * math.sin(a), 445.0])[:2])), 0.0, 1.0)
    check(f"corner {s} g", f0.g, float(np.array([R - R * math.cos(a), R * math.sin(a), 0]) @ hit.w), 1e-3)
    c = pe.car_corner(parts, 1, s)
    check(f"corner {s} of 3.1.5", float(np.linalg.norm((c - [R - R * math.cos(a), R * math.sin(a), 0])[:2])), 0.0, 1.0)
    r = pe.test(F, hit)
    # the lamp's front 40 mm further in, the plate 76 mm behind; the lamp lies symmetrically about 34 degrees: its nearest place is at 30
    check(f"corner {s} travel", r["rows"][0][0], 116.0, 2e-3)
    check(f"corner {s} which lamp", r["rows"][0][1], ("LAMP", s))
r = pe.test(F, pe.Hit(1))
y0 = (R - 40) * math.sin(0.45)                                    # the straight one, middle at y = 0: plate reaches 228 mm to the side: no lamp
check("straight at Y0 misses the lamps", r["rows"], [])
lo, hi = pe.limits(-R * math.sin(math.radians(30)), R * math.sin(math.radians(30)))
check("limits", (round(lo), round(hi)), (-295, 295))
t = time.perf_counter()
w = pe.worst(F, pe.Hit(1), lo, hi)
took = time.perf_counter() - t


def travel(y):
    """Of the round front: the lamp's inner upright edge at (x0, y0) and beyond against the plate, the bumper against the contour."""
    h = pe.Hit(1, at=y)
    A = np.linspace(-0.6, 0.6, 24001)
    B = np.linspace(0.45, 0.75, 12001)
    n = lambda a, r, z: np.stack([R - r * np.cos(a), r * np.sin(a), np.full(len(a), z)], -1)
    g0 = float(h.value(n(A, R, 445.0), 0).min())
    return min(float(h.value(n(s * B, R - 40, 650.0), 1).min()) for s in (1, -1)) - g0


T = {y: travel(y) for y in np.arange(-295, 295.5, 1.0)}
check("worst place travel", w[0], min(T.values()), 0.05)
check("worst place is as good as any", travel(w[1].at), min(T.values()), 0.05)
print(f"worst place: y {w[1].at:.1f}, {w[0]:.2f} mm, {took:.2f} s")
low_lamp = grid_part(lampf, np.linspace(0.3, 0.75, 7), np.linspace(570, 750, 5), "LAMP", "l", True)      # (within reach of the contour's flank at 508)
G = pe.field_of([front, low_lamp], 1, pe.US)
t = {z: pe.test(G, pe.Hit(1, at=290.0, height=z))["rows"][0][0] for z in (406.4, 457.0, 508.0)}
w = pe.worst(G, pe.Hit(1, height=457.0), 200, hi, pe.US)
check("heights", w[1].height, 508.0, 0.6)
check("heights: less than at the others", bool(w[0] <= min(t.values()) + 1e-6 and t[508.0] < t[457.0] - 5.0))

# what is covered: a flat wall pushed in by 20 mm is covered where the section lies less than 20 mm behind the nose
c = pe.reached(F := pe.field_of([wall(0, -800, 800, 300, 550, "BUMPER"), wall(10, -100, 100, 300, 550, "GRILLE")], 1), pe.Hit(1), 20.0)
area = lambda X: float(0.5 * np.linalg.norm(np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0]), axis=1).sum())
z = np.linspace(-90, 90, 200001)
wide = lambda d: float((z[1] - z[0]) * (pe.profile(z) <= d).sum())
check("covered: grille", area(c[False]), 200.0 * wide(10.0), 0.01 * 200 * wide(10.0))
check("covered: bumper", bool(406 * wide(20) < area(c[True]) < 610 * wide(20)))

# in another attitude: the car moved, the answer from the moved part is that of a part made there
M = np.eye(4)
c, s = math.cos(0.02), math.sin(0.02)
M[:3, :3], M[:3, 3] = [[c, 0, s], [0, 1, 0], [-s, 0, c]], [3, 0, -25]
one = pe.turned(lamps[0], M)
f2 = lambda a, z: lampf(a, z) @ M[:3, :3].T + M[:3, 3]
two = grid_part(f2, np.linspace(0.45, 0.75, 7), np.linspace(600, 750, 5), "LAMP", "l", True)
g1, g2 = (pe.least(q := pe.Field([p]), np.arange(len(q.X)), pe.Hit(1, at=450.0)).g for p in (one, two))
check("turned", g1, g2, 1e-3)

# the drawn body is the body: every point of it lies on its own surface
hit = pe.Hit(1, 1, 60.0, 120.0)
X, lines = pe.shape(hit, 55.0)
P = X.reshape(-1, 3)
t, z = P @ hit.q - 120.0, P[:, 2] - 445.0
check("drawn: size", (round(np.ptp(t)), round(np.ptp(z)), round(float((P @ hit.w).max()), 6)), (610, 915, 55.0))
front_ones = P @ hit.w > 55.0 - 76.0 + 0.5
d = np.minimum(pe.behind(t, z, 0), pe.behind(t, z, 1))[front_ones]
check("drawn: on the surface", bool((np.abs((55.0 - P @ hit.w)[front_ones] - d) < 1.3)[np.abs(t[front_ones]) < 260].all()))

print(f"{len(GOOD)} passed, {len(BAD)} failed")
sys.exit(1 if BAD else 0)
