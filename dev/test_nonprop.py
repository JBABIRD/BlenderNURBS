# SPDX-License-Identifier: GPL-3.0-or-later
"""The maths of the non proportional view (nonpropmath.py) without Blender: python dev/test_nonprop.py
No chord may leave the true line by a quarter pixel and no number noise may show, also at 1 : 1000 and 8000 mm from the origin."""
import importlib.util
import math
import time
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("nonpropmath", Path(__file__).resolve().parents[1] / "blender_addon" / "surfcore_surfacing" / "nonpropmath.py")
nm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nm)
SIZE = (1600, 900)
bad = [0]


def ok(good, what, *more):
    bad[0] += not good
    print("ok  " if good else "FAIL", what, *more)


def clamped(d, spans):
    return [0.0] * (d + 1) + [i / spans for i in range(1, spans)] + [1.0] * (d + 1)


def turned(a, b, c):
    """A rotation as rows."""
    x, y, z = ((math.cos(t), math.sin(t)) for t in (a, b, c))
    return (np.array([[1, 0, 0], [0, x[0], -x[1]], [0, x[1], x[0]]]) @ np.array([[y[0], 0, y[1]], [0, 1, 0], [-y[1], 0, y[0]]])
            @ np.array([[z[0], -z[1], 0], [z[1], z[0], 0], [0, 0, 1]]))


def circle_arc(R, half, middle, axes):
    """A quarter or less of a circle as an exact rational curve of degree 2, its highest point at `middle`."""
    a = np.array([[-R * math.sin(half), R * math.cos(half) - R], [0.0, R / math.cos(half) - R], [R * math.sin(half), R * math.cos(half) - R]])
    return 2, clamped(2, 1), a @ axes[:2] + middle, [1.0, math.cos(half), 1.0]


FAR = np.array([8123.4, -3456.7, 1234.5])
AX = turned(0.4, -0.7, 1.1)
# --- the true circle, R 20 000 mm, 1000 mm of it: the view 1000 mm wide and 1 mm high (1 : 562), then parts of it down to 1 : 1000 and more
R, half = 20000.0, math.asin(500.0 / 20000.0)
tab = nm.beziers([circle_arc(R, half, FAR, AX)])
for wide, high, at in ((1000.0, 7.0, (0.0, -3.1)), (1000.0, 1.0, (0.0, -0.4)), (1000.0, 0.5625, (0.0, -0.2)), (60.0, 0.01, (3.0, None)), (4.0, 0.0001, (111.0, None))):
    at = (at[0], math.sqrt(R * R - at[0] ** 2) - R if at[1] is None else at[1])
    m = nm.Map(AX, FAR + at[0] * AX[0] + at[1] * AX[1], wide / SIZE[0], high / SIZE[1], (SIZE[0] / 2, SIZE[1] / 2))
    A, B, own = nm.lines_in_view(m, tab, SIZE)
    A32, B32 = A.astype(np.float32).astype(float), B.astype(np.float32).astype(float)
    worst = 0.0
    for t in np.linspace(0.0, 1.0, 9):                          # the drawn chords, as 32-bit numbers, against the circle itself
        X = A32 + (B32 - A32) * t
        x = (X[:, 0] - m.at[0]) * m.sx + at[0]
        true = (-x * x / (np.sqrt(R * R - x * x) + R) - at[1]) / m.sy + m.at[1]
        slope = np.abs(x) / R * m.sx / m.sy
        worst = max(worst, float((np.abs(true - X[:, 1]) / np.hypot(1.0, slope)).max()))
    ok(worst < 0.25 and len(A) > 1, f"circle R 20000, view {wide} x {high} mm, {nm.ratio_text(m.ratio())}: off by at most",
       round(worst, 4), "pixels,", len(A), "chords over", round(float(np.ptp(A[:, 0]))), "px")
# --- a straight line of degree 5 with uneven CVs and one of degree 3, 1000 mm long, at 1 : 1000 and at 1 : 1 000 000
for d, f in ((3, (0, 1 / 3, 2 / 3, 1)), (5, (0, 0.1, 0.15, 0.6, 0.61, 1))):
    way = AX[0] + 2e-7 * AX[1]
    tab = nm.beziers([(d, clamped(d, 1), [FAR + (x - 0.5) * 1000.0 * way for x in f], None)])
    for r in (1000.0, 1e6):
        m = nm.Map(AX, FAR, 1000.0 / 1500, 1000.0 / 1500 / r, (800, 450))
        A, B, own = nm.lines_in_view(m, tab, SIZE)
        x = np.r_[A[:, 0], B[:, 0]]
        y = np.r_[A[:, 1], B[:, 1]] - (450 + (x - 800) * 2e-7 * r)
        ok(float(np.abs(y).max()) < 0.01 and np.ptp(x) > 1499, f"a straight line of degree {d} at 1 : {r:.0f}: off by at most", f"{np.abs(y).max():.1e} pixels")
# --- a rational curve with uneven weights, a high degree, many spans: the bound holds at any place
rng = np.random.default_rng(5)
for d, spans, rat in ((3, 1, 1), (5, 6, 0), (7, 3, 1), (9, 1, 0), (2, 12, 1)):
    n = d + spans
    P = np.c_[np.linspace(0, 1000, n), np.cumsum(rng.normal(size=n)) * 3, rng.normal(size=n) * 5] @ AX + FAR
    crv = (d, clamped(d, spans), P, rng.uniform(0.4, 3.0, n) if rat else None)
    tab = nm.beziers([crv])
    worst, count = 0.0, 0
    mid = nm._bernstein(d, [0.37]) @ next(iter(tab.values()))[0][0]
    mid = mid[0, :3] / mid[0, 3]
    for sx, sy in ((0.7, 0.03), (0.01, 0.0001), (1e-4, 1e-6), (0.05, 0.05)):
        m = nm.Map(AX, mid, sx, sy, (800, 450))
        A, B, own = nm.lines_in_view(m, tab, SIZE, 0.1)
        fine = nm.lines_in_view(m, tab, SIZE, 0.0005)            # (200 times finer: the true line)
        Q = (A + B) / 2
        Q = Q[(Q > 0).all(axis=1) & (Q < SIZE).all(axis=1)]
        for q in Q[:: max(1, len(Q) // 150)]:
            worst = max(worst, float(nm.nearest(fine[0], fine[1], q)[0].min()))
        count = max(count, len(A))
    ok(worst <= 0.101, f"degree {d}, {spans} spans{', rational' if rat else ''}: chords off by at most", round(worst, 4), "pixels, up to", count, "chords")


# --- trims: a line of 100 mm, a tangent arc of R 10 stored in steps of 1 mm, another line, on a plane; a point close beside another
def plane(q):
    return np.c_[q, np.zeros(len(q))]


t = np.sort(np.r_[np.linspace(-math.pi / 2, 0.0, 17), -0.85])
line = np.r_[[[-100.0, -10.0]], np.c_[10 * np.cos(t), 10 * np.sin(t)], [[10.0, 60.0]]]


def off(X):
    x, y = X[:, 0], X[:, 1]
    return np.where(x < 0, np.abs(y + 10), np.where(y > 0, np.abs(x - 10), np.abs(np.hypot(x, y) - 10)))


N = nm.through(plane, nm.Path(line, plane(line)), 1e-7)
X = (nm._bernstein(7, np.linspace(0, 1, 11)) @ N)[..., :2].reshape(-1, 2)
chord = off((line[1:] + line[:-1]) / 2).max()
lines = max(off(X[X[:, 0] < -5]).max(), off(X[X[:, 1] > 5]).max())
ok(off(X).max() < 5e-4 and lines < 1e-9 and chord > 0.01, "a trim of lines and a tangent arc: drawn within", f"{off(X).max():.1e} mm (its chords {chord:.1e}), on the lines {lines:.1e}")
t = np.linspace(0, 2 * math.pi, 121)
ring = np.c_[150 * np.cos(t), 150 * np.sin(t)]
ring[-1] = ring[0]
X = (nm._bernstein(7, np.linspace(0, 1, 11)) @ nm.through(plane, nm.Path(ring, plane(ring)), 1e-7))[..., :2].reshape(-1, 2)
e = np.abs(np.hypot(*X.T) - 150).max()
ok(e < 1e-4, "a closed trim, a circle R 150 in 120 pieces: drawn within", f"{e:.1e} mm (its chords {150 * (1 - math.cos(math.pi / 120)):.1e})")
# a kink of half a degree between two arcs of R 300 stored in 2 mm steps stays where it is
a = np.arange(0, 41) / 150.0
one = np.c_[300 * np.sin(a), 300 - 300 * np.cos(a)]
g = a[-1] - math.radians(0.5)
two = one[-1] + np.c_[300 * (np.sin(g + a) - math.sin(g)), 300 * (math.cos(g) - np.cos(g + a))]
uv = np.r_[one, two[1:]]
X = (nm._bernstein(7, np.linspace(0, 1, 11)) @ nm.through(plane, nm.Path(uv, plane(uv)), 1e-7))[..., :2]
c1, c2 = np.array((0.0, 300.0)), one[-1] + 300 * np.array((-math.sin(g), math.cos(g)))
e = max(np.abs(np.hypot(*(X[:40].reshape(-1, 2) - c1).T) - 300).max(), np.abs(np.hypot(*(X[-40:].reshape(-1, 2) - c2).T) - 300).max())
ok(len(X) == 80 and e < 1e-6, "a kink of 0.5 degrees in a trim is drawn as one, the arcs beside it within", f"{e:.1e} mm")
# the place on a curve nearest a pixel
crv = (5, clamped(5, 2), np.c_[np.linspace(0, 1000, 7), rng.normal(size=7), rng.normal(size=7) * 9] @ AX + FAR, None)
tab = nm.beziers([crv])
at = (nm._bernstein(5, [0.61]) @ tab[(5, False)][0][1])[0, :3]
m = nm.Map(AX, at, 0.6, 0.004, (800, 450))
got = nm.nearest_place(m, tab, [0], (800, 450))
ok(got[0] < 1e-4 and np.linalg.norm(got[2] - at) < 1e-3, "the place on a curve under the mouse", f"{got[0]:.1e} px, {np.linalg.norm(got[2] - at):.1e} mm")
# --- the map: there and back, rectangle, drag, zoom about a point, axes of a view
m = nm.Map(AX, FAR, 0.5, 0.002, (800, 450))
p = m.place((123.0, 777.0), 42.0)
r = m.to_rectangle((100, 400), (1500, 420), (50, 20, 1500, 860), 1e-6)
c = [m.place(q) for q in ((100, 400), (1500, 420))]
z = m.zoomed(2.0, (300, 200))
ok(np.abs(m.pixels(p) - (123, 777)).max() < 1e-7 and abs(float(m.depth(p)) - 42) < 1e-9 and np.abs(r.pixels(c) - ((50, 20), (1550, 880))).max() < 1e-7
   and np.abs(z.pixels(m.place((300, 200))) - (300, 200)).max() < 1e-7 and z.sx == 0.25 and z.sy == 0.001
   and np.abs(m.moved(7, -9).pixels(p) - (130, 768)).max() < 1e-7 and np.abs(nm.axes_of((0.8, 0.1, -0.3, 0.5)) @ nm.axes_of((0.8, 0.1, -0.3, 0.5)).T - np.eye(3)).max() < 1e-15
   and np.abs(nm.axes_of((math.sqrt(0.5), math.sqrt(0.5), 0, 0)) - ((1, 0, 0), (0, 0, 1), (0, -1, 0))).max() < 1e-15, "the map there and back, rectangle, drag, zoom")
ok([nm.ratio_text(x) for x in (40.0, 1.0, 562.5, 0.125, 1234567.0)] == ["1 : 40", "1 : 1", "1 : 562", "8 : 1", "1 : 1230000"], "ratio", nm.ratio_text(562.5), nm.ratio_text(1234567.0))
ok([tuple(round(x, 9) for x in nm.bar(*q)) for q in ((0.5, 180.0), (0.002, 100.0), (1.0, 100.0))] == [(50.0, 100.0), (0.2, 100.0), (100.0, 100.0)], "scale bars")
# --- combs against a calculation by hand: an arc of R 20 000 has teeth of scale / R outwards, so their tips lie on the circle R + scale / R
R, h, S = 20000.0, 0.025, 2.0e5
arc = (2, [0.0] * 3 + [1.0] * 3, np.array([(-R * math.sin(h), 0, R * math.cos(h)), (0, 0, R / math.cos(h)), (R * math.sin(h), 0, R * math.cos(h))]) + (5000.0, 0, 3000.0 - R),
       [1.0, math.cos(h), 1.0])
tab = nm.comb_tips(nm.beziers([arc]), S, 1e-6)
X = np.concatenate([(nm._bernstein(d, np.linspace(0, 1, 41)) @ N)[..., :3].reshape(-1, 3) for (d, _r), (N, _own) in tab.items()])
e = np.abs(np.hypot(X[:, 0] - 5000.0, X[:, 2] - 3000.0 + R) - (R + S / R)).max()
ok(e < 2e-4, "comb of an arc R 20000, scale 200 000 mm2: teeth of 10 mm outwards, off by", f"{e:.1e} mm")
# z = c x (x - 500) (x + 500), 1000 mm long: the curvature vector of a plane curve z(x) is z'' / (1 + z'^2)^2 (-z', 1); a second curve with a jump
c, S = 4e-8, 3.0e4
f = lambda x: (c * (x ** 3 - 250000 * x), c * (3 * x * x - 250000), 6 * c * x)
hand = lambda x: np.stack([x + S * f(x)[2] / (1 + f(x)[1] ** 2) ** 2 * f(x)[1], f(x)[0] - S * f(x)[2] / (1 + f(x)[1] ** 2) ** 2], axis=1)
x = np.linspace(-500, 500, 4)
cubic = (3, [0.0] * 4 + [1.0] * 4, np.c_[x, np.zeros(4), np.linalg.solve(nm._bernstein(3, [0, 1 / 3, 2 / 3, 1]), f(x)[0])], None)
base = nm.beziers([cubic])
t = np.linspace(0, 1, 21)
P, K = nm.bends(base[(3, False)][0], np.zeros(21, dtype=int), t)
e1 = max(np.abs(P[:, [0, 2]] - np.stack([1000 * t - 500, f(1000 * t - 500)[0]], axis=1)).max(), np.abs((P - S * K)[:, [0, 2]] - hand(1000 * t - 500)).max())
tab = nm.comb_tips(base, S, 1e-6)
X = (nm._bernstein(7, np.linspace(0, 1, 9)) @ tab[(7, False)][0])[..., [0, 2]].reshape(-1, 2)
H = hand(np.linspace(-500, 500, 20001))
e2 = max(nm.nearest(H[:-1], H[1:], q)[0].min() for q in X)
m = nm.Map(np.array([(1, 0, 0), (0, 0, 1), (0, -1, 0)]), (0, 0, 0), 0.8, 0.016, (800, 450))
A, B, _own = nm.lines_in_view(m, tab, SIZE)
H = hand(np.linspace(-500, 500, 20001)) / (0.8, 0.016) + (800, 450)
e3 = max(nm.nearest(H[:-1], H[1:], q)[0].min() for q in np.r_[A, (A + B) / 2])
tooth = np.linspace(-500, 500, 21)
T = hand(tooth) / (0.8, 0.016) + (800, 450)
corners = max(nm.nearest(T[:-1], T[1:], q)[0].min() for q in H[::200])
ok(e1 < 1e-9 and e2 < 1e-4 and e3 < 0.15, "comb of a cubic with an inflection: feet and tips off by", f"{e1:.1e} mm, the line through the tips {e2:.1e} mm, at 1 : 50 "
   f"{e3:.2f} pixels (straight from tooth to tooth: {corners:.1f})")
two = (2, [0.0] * 3 + [0.5] + [1.0] * 3, np.array([(0, 0, 0), (100, 0, 0), (200, 0, 10), (300, 0, 60.0)]), None)
tab = nm.comb_tips(nm.beziers([two]), 100.0, 1e-6)
ok((1, False) in tab and len(tab[(1, False)][0]) == 1, "where the curvature jumps at a knot the tips' line has a straight piece")
# where a trim meets an isoparm: a circle of 90 pieces, R 0.3
t = np.linspace(0, 2 * math.pi, 91)
ring = np.c_[0.5 + 0.3 * np.cos(t), 0.5 + 0.3 * np.sin(t)]
got = np.sort(nm.crossings(nm.Path(ring, plane(ring) * 1000), [1, 0], [0.9, 0.613])[1])
want = 0.5 + np.array([-1, 1]) * math.sqrt(0.09 - 0.113 ** 2)
ok(len(got) == 2 and np.abs(got - want).max() < 1e-6, "an isoparm cut by a round trim, off by", f"{np.abs(got - want).max():.1e} (by the trim's chords {0.3 * (1 - math.cos(math.pi / 90)):.1e})")
# several sets of curves at once: the tables they give one by one
sets = [[(d, clamped(d, n), rng.normal(size=(d + n, 3)) * 100 + 5000, rng.uniform(0.5, 2, d + n) if r else None) for d, n, r in what]
        for what in ([(3, 1, 0), (5, 3, 0), (3, 2, 1), (3, 4, 0)], [], [(1, 1, 0)], [(5, 2, 1), (3, 1, 0), (5, 1, 0), (3, 3, 0)] * 9)]
one, all_ = [nm.beziers(x) for x in sets], nm.beziers_of(sets)
ok(len(one) == len(all_) and all(list(a) == list(b) and all(np.array_equal(p, q) for k in a for p, q in zip(a[k], b[k])) for a, b in zip(one, all_)),
   "the tables of", len(sets), "sets worked out at once are those of each by itself, number by number")
# --- speed: 600 surfaces' borders
curves = [(5, clamped(5, 3), np.c_[np.linspace(0, 400, 8), rng.normal(size=8) * 20, rng.normal(size=8)] + rng.uniform(-2000, 2000, 3), None) for _ in range(2400)]
t0 = time.perf_counter()
tab = nm.beziers(curves)
t1 = time.perf_counter()
m = nm.Map(np.eye(3), (0, 0, 0), 2.5, 1.5, (800, 450))
got = nm.lines_in_view(m, tab, SIZE)
t2 = time.perf_counter()
ok(t2 - t1 < 0.25, f"2400 edges of three spans: read in {1e3 * (t1 - t0):.0f} ms, a view in {1e3 * (t2 - t1):.0f} ms,", len(got[0]), "chords")
print(bad[0], "failed")
raise SystemExit(bad[0] > 0)
