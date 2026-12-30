# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks of Design Helper's Radar Area maths (radararea.py) without Blender: python dev/test_radararea.py
Planes, cones and barrels whose lean, radius and room can be calculated."""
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
for n in ("carlines", "radararea"):
    spec = importlib.util.spec_from_file_location("helperpack." + n, FOLDER / (n + ".py"))
    m = importlib.util.module_from_spec(spec)
    sys.modules["helperpack." + n] = m
    spec.loader.exec_module(m)
cl, ra = sys.modules["helperpack.carlines"], sys.modules["helperpack.radararea"]
GOOD, BAD = [], []
rad = math.radians


def check(name, got, want=True, tol=0.0):
    ok = abs(got - want) <= tol if tol else got == want
    (GOOD if ok else BAD).append(name)
    if not ok:
        print("FAIL", name, got, "wanted", want)


def patch(f, u, v, nu=16, nv=16, role="BUMPER", name="p"):
    U, V = np.meshgrid(np.linspace(*u, nu + 1), np.linspace(*v, nv + 1), indexing='ij')
    uv = np.stack([U.ravel(), V.ravel()], 1)
    i = (np.arange(nu)[:, None] * (nv + 1) + np.arange(nv)).ravel()
    T = np.concatenate([np.stack([i, i + nv + 1, i + nv + 2], 1), np.stack([i, i + nv + 2, i + 1], 1)])

    def frames(w):
        h = 1e-4
        a, b = w[:, 0], w[:, 1]
        return f(a, b), (f(a + h, b) - f(a - h, b)) / (2 * h), (f(a, b + h) - f(a, b - h)) / (2 * h)
    return cl.Part(f(uv[:, 0], uv[:, 1]), T, uv, frames, None, role, name, lambda: (*u, *v))


def plane(turn, lean, c=(300.0, 700.0, 600.0), size=(400.0, 300.0), end=1, side=1, **k):
    """A flat skin whose normal stands `turn` degrees outwards from the direction of travel and leans up by `lean`; u sideways, v up along it."""
    a, b = rad(turn), rad(lean)
    n = np.array([-end * math.cos(a) * math.cos(b), side * math.sin(a) * math.cos(b), math.sin(b)])
    w = np.array([end * math.sin(a), side * math.cos(a), 0.0])
    h = np.cross(n, w)
    h = h if h[2] > 0 else -h
    x0 = np.array([c[0] if end > 0 else 4500.0 - c[0], side * c[1], c[2]])
    return patch(lambda u, v: x0 + u[..., None] * w + v[..., None] * h, (-size[0] / 2, size[0] / 2), (-size[1] / 2, size[1] / 2), 6, 6, **k)


def corner(parts, end=1, side=1, **k):
    c = ra.Corner(parts, end, side, **k)
    c.find_edges()
    return c


stand = cl.Part([[0.0, 5.0, 300.0], [0.0, 6.0, 300.0], [0.0, 5.0, 301.0]], [[0, 1, 2]], role="IGNORED")     # (says where the car's front is)
only = lambda p: p.role == "BUMPER"

# the beam's axes
for end in (1, -1):
    for side in (1, -1):
        b = ra.Beam(end, side, 50.0, 4.0)
        check(f"axes {end}{side}", bool(np.allclose(np.array([b.d, b.w, b.h]) @ np.array([b.d, b.w, b.h]).T, np.eye(3))))
        check(f"turned outwards {end}{side}", math.degrees(math.atan2(side * b.d[1], -end * b.d[0])), 50.0, 1e-9)
        check(f"outwards is outwards {end}{side}", float(b.w @ (ra.Beam(end, side, 51.0).d - ra.Beam(end, side, 49.0).d)) > 0)

# lean and radius: a cone standing up (lean the same everywhere, the smallest radius r / cos lean), a barrel (lean from the height)
L = 7.0
R = lambda z: 500.0 - (z - 600.0) * math.tan(rad(L))
cone_skin = patch(lambda a, z: np.stack([600.0 - R(z) * np.cos(a), 300 + R(z) * np.sin(a), z], -1), (0.2, 1.5), (450.0, 750.0), 20, 4)
c = corner([cone_skin, stand])
m = ra.look(c, ra.Beam(1, 1, 50.0), 5.0)
ok = m.hit & np.isfinite(m.lean)
check("standing cone: lean", float(np.abs(m.lean[ok] - L).max()), 0.0, 1e-4)
r = 1.0 / m.k[ok]
check("standing cone: radius", float(np.abs(r - R(m.P[ok][:, 2]) / math.cos(rad(L))).max()), 0.0, 0.05)
Rm = 900.0
barrel = lambda Rm, b=0.16: patch(lambda a, b: np.stack([600 - (500 - Rm + Rm * np.cos(b)) * np.cos(a), 300 + (500 - Rm + Rm * np.cos(b)) * np.sin(a), 600 + Rm * np.sin(b)], -1), (0.2, 1.5), (-b, b), 24, 12)
c = corner([barrel(Rm), stand])
m = ra.look(c, ra.Beam(1, 1, 50.0), 4.0)
m.grade = ra.grade(m)
ok = m.hit
check("barrel: lean", float(np.abs(np.sin(np.radians(m.lean[ok])) - (m.P[ok][:, 2] - 600) / Rm).max()), 0.0, 1e-6)
for v in (5.0, -5.0):
    S = ra.level(m, m.lean, v)
    P = np.concatenate(S)
    check(f"barrel: the line of {v} degrees", (len(S), round(float(np.abs(P[:, 2] - 600 - Rm * math.sin(rad(v))).max()), 1)), (1, 0.0))
A, _m = ra.areas(c, (45.0, 50.0, 55.0), pitch=4.0)
check("barrel: two areas, one leaning up, one down", sorted(a["way"] for a in A), [-1, 1])
top = [a for a in A if a["way"] == 1][0]
check("barrel: the upper one begins at +5", top["low"], 600 + Rm * math.sin(rad(5)), 4.1)
check("barrel: least lean", top["lean"], 5.0, 0.3)
check("barrel: smallest radius: the round plan", top["radius"], (500 - Rm + Rm * math.cos(0.16)) / math.cos(0.16), 1.0)
check("barrel 260: good, barrel 240: none", [len(ra.areas(corner([barrel(q, 0.5), stand]), (50.0,), pitch=5.0)[0]) > 0 for q in (260.0, 240.0)], [True, False])

# the skin turned in plan view any way: suggested and passed when it leans enough; the sensor stays at 45 to 55
small = ra.Cone(20, 20, 6, 6, 60, 50, 30)
for turn in (25.0, 50.0, 75.0):
    for end, side in ((1, 1), (-1, -1)):
        c = corner([plane(turn, 8.0, end=end, side=side), cl.Part(stand.P if end > 0 else 4500 - stand.P, stand.T, role="IGNORED")], end, side)
        A, _m = ra.areas(c, (45.0, 50.0, 55.0), pitch=4.0)
        best_angle = min((45.0, 50.0, 55.0), key=lambda a: abs(a - turn))
        check(f"turned {turn:g}: one area", [(a["way"], a["angle"]) for a in A], [(1, best_angle)])
        if A:
            check(f"turned {turn:g}: lean", A[0]["lean"], 8.0, 1e-4)
            check(f"turned {turn:g}: width as seen", A[0]["width"], 400 * math.cos(rad(turn - best_angle)) - 300 * math.sin(rad(8)) * abs(math.sin(rad(turn - best_angle))), 10.0)
            check(f"turned {turn:g}: height", A[0]["height"], 300 * math.cos(rad(8)), 17.0)
            q = ra.place(c, small, (45.0, 50.0, 55.0), area=A[0], deep=False)
            check(f"turned {turn:g}: a cone passes", q["best"]["ok"])
            check(f"turned {turn:g}: skin against sensor in plan view", q["best"]["plan"], abs(turn - q["angle"]), 0.01)
            want = math.degrees(math.atan(math.tan(rad(8)) / math.cos(rad(turn - q["angle"]))))
            check(f"turned {turn:g}: lean along the beam", q["best"]["beam_lean"], want, 0.01)
    c = corner([plane(turn, 4.0), stand])
    check(f"turned {turn:g}, 4 degrees: nothing", ra.areas(c, (45.0, 50.0, 55.0), pitch=5.0)[0], [])

# shut lines: a gap of 3 mm splits, two surfaces that meet tangent do not, a corner between two planes does
f = plane(50.0, 8.0)
half = lambda a, b, **k: patch(lambda u, v: f.frames(np.stack([u, v], -1).reshape(-1, 2))[0].reshape(np.shape(u) + (3,)), (a, b), (-150.0, 150.0), 5, 7, **k)
for name, parts, want in (("joined", [half(-200, 0), half(0, 200, name="q")], 1), ("gap of 3 mm", [half(-200, -1.5), half(1.5, 200, name="q")], 2),
                          ("another part", [half(-200, 0), half(0, 200, role="SKIN", name="q")], 1)):
    c = corner(parts + [stand], allowed=only)
    A, _m = ra.areas(c, (50.0,), pitch=4.0)
    check(f"{name}: areas", len(A), want)
    check(f"{name}: width", A[0]["width"], 400.0 if name == "joined" else 200.0, 17.0)

# what a cone needs: a flat skin square to the beam in plan view, leaning back by 8 degrees; the opening grows with the way
c = corner([plane(50.0, 8.0), stand])
A, _m = ra.areas(c, (50.0,), pitch=4.0)
cone = ra.Cone(35, 25, 12, 10, 70, 50, 40)
q = ra.place(c, cone, (50.0,), area=A[0], pitch=2.0)
b = q["best"]
m, (i, j) = b["map"], b["place"]
# up the skin the way gets shorter by tan 8 for each mm: half heights and the widest place (at the bottom)
t8 = math.tan(rad(8))
up, down = (25 + 40 * math.tan(rad(12))) / (1 + t8 * math.tan(rad(12))), (25 + 40 * math.tan(rad(10))) / (1 - t8 * math.tan(rad(10)))
I, J = np.nonzero(b["foot"])
check("cone: up", (J.max() - j) * 2.0, up, 2.01)
check("cone: down", (j - J.min()) * 2.0, down, 2.01)
far = 40 + down * t8
wide = 35 + far * math.tan(rad(35)), 35 + far * math.tan(rad(25))
check("cone: outwards", (I.max() - i) * 2.0, wide[0], 2.6)
check("cone: inwards", (i - I.min()) * 2.0, wide[1], 2.6)
check("cone: big enough", b["ok"])
s = b["spare"]
check("cone: room sideways", s[0] + s[1], 400 - wide[0] - wide[1], 13.0)
check("cone: room up and down", s[2] + s[3], 300 * math.cos(rad(8)) - up - down, 13.0)
check("cone: in the middle", abs(s[2] - s[3]) < 13.0 or abs(s[0] - s[1]) < 13.0)
# the deepest place: where the opening is as high as the skin (it is wider): solve for the gap
H = 300 * math.cos(rad(8))
need = lambda g: (25 + g * math.tan(rad(12))) / (1 + t8 * math.tan(rad(12))) + (25 + g * math.tan(rad(10))) / (1 - t8 * math.tan(rad(10)))
wneed = lambda g: 70 + (g + (25 + g * math.tan(rad(10))) * t8) * (math.tan(rad(35)) + math.tan(rad(25)))
g = max(x for x in np.arange(0, 600, 0.5) if need(x) <= H and wneed(x) <= 400)
check("deepest", q["deep"], min(g, 300.0), 14.0)
print("deepest", q["deep"], "calculated", g)
# too large: what is missing
big = ra.Cone(35, 25, 45, 45, 70, 50, 180)
q = ra.place(c, big, (50.0,), area=A[0], pitch=2.0, deep=True)
check("too large", q["best"]["ok"], False)
lack = -(q["best"]["spare"][2] + q["best"]["spare"][3])
want = (25 + 180) / (1 + t8) + (25 + 180) / (1 - t8) - H
check("too large: missing up and down", -min(0, q["best"]["spare"][2]) - min(0, q["best"]["spare"][3]), want, 14.0)

# an own place too low: where it fits, higher; through vertical: its own message
c = corner([barrel(Rm), stand])
P = np.array([600 - 500 * math.cos(rad(50)), 300 + 500 * math.sin(rad(50)), 600.0])
q = ra.place(c, ra.Cone(15, 15, 3, 3, 40, 20, 10), (50.0,), at=P)
check("own place at the widest: no", (q["own"]["ok"], q["own"]["through"]), (False, True))
check("own place: too upright all over", q["own"]["band"] <= q["own"]["foot"].any(0).sum() * 4.0 + 4.0)
up = q["free"][1][2] - 600
half_h = 10 + 10 * math.tan(rad(3))
check("free so much higher or lower", abs(up), Rm * math.sin(rad(5)) + half_h, 9.0)
c = corner([patch(lambda a, b: np.stack([600 - (500 - Rm + Rm * np.cos(b)) * np.cos(a), 300 + (500 - Rm + Rm * np.cos(b)) * np.sin(a), 600 + Rm * np.sin(b)], -1), (0.2, 1.5), (-0.1, 0.35), 24, 12), stand])
q = ra.place(c, ra.Cone(15, 15, 20, 20, 40, 20, 60), (50.0,), at=P)
check("band too upright", q["own"]["band"], min(2 * Rm * math.sin(rad(5)), (q["own"]["foot"].any(0).sum()) * 4.0), 9.0)
check("lean noted with its place", abs(q["own"]["lean"]) < 0.3)

c = corner([plane(50.0, 2.0), stand])                    # nothing good anywhere near: the own place is judged all the same
q = ra.place(c, small, (45.0, 50.0), at=np.array([300.0, 700.0, 600.0]))
check("own place without anything good near it", (q["own"] is not None and q["own"]["ok"], q["free"], q["best"], q["deep"]), (False, None, None, None))

# rasters: the largest rectangle and square, the pieces, against the slow way
rng = np.random.default_rng(3)
for t in range(30):
    M = rng.random((12, 14)) < 0.75
    r = ra.largest(M)
    best = max(((i1 - i0 + 1) * (j1 - j0 + 1) for i0 in range(12) for i1 in range(i0, 12) for j0 in range(14) for j1 in range(j0, 14) if M[i0:i1 + 1, j0:j1 + 1].all()), default=0)
    check("rectangle", ((r[1] - r[0] + 1) * (r[3] - r[2] + 1), bool(M[r[0]:r[1] + 1, r[2]:r[3] + 1].all())), (best, True))
    best = max((n for n in range(13) for i in range(13 - n) for j in range(15 - n) if M[i:i + n, j:j + n].all()), default=0)
    check("square", ra.square(M), best)
    N = ra.pieces(M)
    seen, count = np.zeros(M.shape, int), 0
    for i, j in zip(*np.nonzero(M)):
        if not seen[i, j]:
            count += 1
            todo = [(i, j)]
            while todo:
                a, b = todo.pop()
                if 0 <= a < 12 and 0 <= b < 14 and M[a, b] and not seen[a, b]:
                    seen[a, b] = count
                    todo += [(a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)]
    check("pieces", (len(np.unique(N[M])), bool(all(len(np.unique(N[seen == n])) == 1 for n in range(1, count + 1))), bool((N[~M] == 0).all())), (count, True, True))
    D = ra.distances(~M, 2.0)
    Q = np.argwhere(~np.pad(M, 1)) - 1
    want = np.array([[2.0 * np.sqrt(((Q - [i, j]) ** 2).sum(1).min()) for j in range(14)] for i in range(12)])
    check("distances", bool(np.allclose(D, want)))
t = time.perf_counter()
c = corner([barrel(Rm), stand])
ra.areas(c, (45.0, 50.0, 55.0))
print(f"areas of a corner: {time.perf_counter() - t:.2f} s")
print(f"{len(GOOD)} passed, {len(BAD)} failed")
sys.exit(1 if BAD else 0)
