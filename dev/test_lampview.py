# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks of Design Helper's Lamp Visibility maths (lampview.py) without Blender: python dev/test_lampview.py
Lamps and walls whose hidden angles can be calculated, and single rays by brute force."""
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
for n in ("carlines", "pendulum", "lampview"):
    spec = importlib.util.spec_from_file_location("helperpack." + n, FOLDER / (n + ".py"))
    m = importlib.util.module_from_spec(spec)
    sys.modules["helperpack." + n] = m
    spec.loader.exec_module(m)
lv = sys.modules["helperpack.lampview"]
GOOD, BAD = [], []


def check(name, got, want=True, tol=0.0):
    ok = abs(got - want) <= tol if tol else got == want
    (GOOD if ok else BAD).append(name)
    if not ok:
        print("FAIL", name, got, "wanted", want)


def quad(a, b, c, d):
    a, b, c, d = (np.array(q, float) for q in (a, b, c, d))
    return np.array([[a, b, c], [a, c, d]])


def lamp(y0=600, y1=700, z0=700, z1=760, x=0.0):
    return quad((x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1))


# directions: longitude and latitude with the equator parallel to the ground
for end, side, axis in (("F", 1, (-1, 0, 0)), ("F", -1, (-1, 0, 0)), ("R", 1, (1, 0, 0)), ("S", 1, (0, 1, 0)), ("S", -1, (0, -1, 0))):
    aim = lv.Aim(end, side)
    check(f"axis {end}{side}", aim.way(0.0, 0.0).tolist(), [float(v) for v in axis])
    d = aim.way(80.0, 15.0)
    check(f"up {end}{side}", math.degrees(math.asin(d[2])), 15.0, 1e-9)
    out = (0, side, 0) if end != "S" else (-1, 0, 0)
    check(f"out {end}{side}", math.degrees(math.atan2(d @ np.array(out), d @ np.array(axis))), 80.0, 1e-9)

# the tables
f, need = lv.angles_of("FRONT_INDICATOR", "UN", 800.0)
check("indicator", (f.tuple(), need), ((80, 45, 15, 15, 45), None))
check("indicator below 750", lv.angles_of("FRONT_INDICATOR", "UN", 749.0)[0].tuple(), (80, 45, 15, 5, 20))
check("indicator below 750, not used", lv.angles_of("FRONT_INDICATOR", "UN", 749.0, low=False)[0].tuple(), (80, 45, 15, 15, 45))
f, need = lv.angles_of("REAR_POSITION", "UN", 800.0, marker=True)
check("with side marker", (f.tuple(), need), ((45, 45, 15, 15, 45), 1250.0))
check("stop has no such alternative", lv.angles_of("STOP", "UN", 800.0, marker=True)[1], None)
check("reflector below 750", lv.angles_of("REFLECTOR", "UN", 700.0)[0].tuple(), (30, 30, 10, 5, 30))
check("third stop", lv.angles_of("THIRD_STOP", "UN", 900.0)[0].tuple(), (10, 10, 10, 5, 10))
check("dipped below 750: nothing reduced", lv.angles_of("DIPPED", "UN", 650.0)[0].tuple(), (45, 10, 15, 10, 10))
check("reversing one, two", [lv.angles_of("REVERSING", "UN", 900.0, pair=p)[0].into for p in (False, True)], [45.0, 30.0])
check("US", [lv.angles_of(k, "US", 800.0) is None for k in ("STOP", "DIPPED")], [False, True])
check("US below 750", lv.angles_of("STOP", "US", 700.0)[0].tuple(), (45, 45, 15, 5, 45))

# a flat lamp facing ahead: its area falls with the cosine
aim = lv.Aim("F", 1)
L = lv.Lit(lamp(), aim.axis)
check("area", L.area, 6000.0, 1e-6)
none = np.zeros((0, 3, 3))
for b, a in ((0, 0), (60, 0), (45, 15), (80, -15)):
    t, s, touched, _r = lv.view(L, none, aim.way(b, a))
    check(f"area {b} {a}", s, 6000.0 * math.cos(math.radians(b)) * math.cos(math.radians(a)), 1e-6)
    check(f"nothing hides {b} {a}", (touched, t == s), (False, True))
check("centre", L.centre(aim.axis).tolist(), [0.0, 650.0, 730.0])
check("from behind it is not seen", lv.view(L, none, aim.way(100, 0))[1], 0.0)

# a wall beside the lamp (the wing's edge): 200 ahead of it, 50 further out: hides the outer edge from atan(50 / 200) on
wall = quad((-200, 750, 0), (0, 750, 0), (0, 750, 2000), (-200, 750, 2000))
first = math.degrees(math.atan2(50, 200))
r = lv.look(L, wall, aim, lv.Angles(80, 45, 15, 15), step=5.0)
check("wall: free outwards", r["free"][0], first, 0.3)
check("wall: free inwards", r["free"][1], 75.0, 1e-9)
st = {(round(b), round(a)): r["states"][i, j] for i, b in enumerate(r["b"]) for j, a in enumerate(r["a"])}
gone = math.degrees(math.atan2(150, 200))
check(f"wall: partly from {first:.1f}, hidden from {gone:.1f}", [int(st[q, 0]) for q in (10, 15, 35, 40, 80)], [lv.FREE, lv.PARTLY, lv.PARTLY, lv.HIDDEN, lv.HIDDEN])
# area left: at b the wall hides the outer strip of 200 tan b - 50 mm
i = {round(b): i for i, b in enumerate(r["b"])}
j = {round(a): j for j, a in enumerate(r["a"])}
want = (100 - (200 * math.tan(math.radians(25)) - 50)) * 60 * math.cos(math.radians(25))
check("wall: area left at 25", r["area"][i[25], j[0]], want, 0.05 * want)
check("wall: which triangles", sorted(r["by"]), [0, 1])
# the same mirrored, and at the rear
for end, side in (("F", -1), ("R", 1), ("R", -1)):
    m = np.array([1.0 if end == "F" else -1.0, float(side), 1.0])
    q = lv.look(lv.Lit(lamp() * m, lv.Aim(end, side).axis), wall * m, lv.Aim(end, side), lv.Angles(80, 45, 15, 15))
    check(f"wall {end}{side}", bool((q["states"] == r["states"]).all()))
# 12.5 cm2 is enough: hidden strips may be as wide as leaves that much
r2 = lv.look(L, wall, aim, lv.Angles(45, 45, 15, 15), need=1250.0)
left = lambda b: (150 - 200 * math.tan(math.radians(b))) * 60 * math.cos(math.radians(b)) * math.cos(math.radians(15))
lo, hi = 14.0, 40.0
while hi - lo > 1e-6:
    m = 0.5 * (lo + hi)
    lo, hi = (m, hi) if left(m) >= 1250 else (lo, m)
check("wall: 1250 mm2 outwards", r2["free"][0], lo, 0.8)
# a lid above, 100 ahead, 30 over the upper edge: in longitude b the way to its front edge is 100 / cos b, so tan a = 30 cos b / 100
lid = quad((-100, 0, 790), (0, 0, 790), (0, 2000, 790), (-100, 2000, 790))
r = lv.look(L, lid, aim, lv.Angles(10, 10, 15, 15))
check("lid: free up", r["free"][2], math.degrees(math.atan(0.3)), 0.3)
r = lv.look(L, lid, aim, lv.Angles(80, 45, 15, 15), step=1.0)
A, B = np.meshgrid(np.tan(np.radians(r["a"])), 0.3 * np.cos(np.radians(r["b"])))
k = np.abs(A - B) > 0.01
check("lid: hidden above tan a = 0.3 cos b", bool(((r["states"].T.T > 0) == (A > B))[k].all()))
# reserve: free in the field, hidden in the reserve
r = lv.look(L, wall, aim, lv.Angles(12, 45, 15, 15), reserve=5.0)
check("reserve: the field itself", bool((r["states"][r["legal"]] == 0).all()))
check("reserve: hidden in it", bool((r["states"][~r["legal"] & (r["states"] >= 0)] > 0).any()))
check("reserve: wide", (r["b"].max(), r["a"].min()), (17.0, -20.0))
# below 750: inwards 20 only under the H plane
r = lv.look(L, none, aim, lv.Angles(80, 45, 15, 5, 20))
B, A = np.meshgrid(r["b"], r["a"], indexing='ij')
check("under the H plane", bool((r["states"][(A < 0) & (B < -20)] == -1).all() and (r["states"][(A >= 0) & (B < -20)] == 0).all()))

# a curved lamp and many random triangles about it: single rays by brute force
rng = np.random.default_rng(5)
u, v = np.meshgrid(np.linspace(-0.6, 0.9, 13), np.linspace(-0.5, 0.5, 9), indexing='ij')
P = np.stack([300 - 300 * np.cos(u) * np.cos(v), 600 + 300 * np.sin(u), 700 + 120 * np.sin(v)], -1)
Q = np.concatenate([np.stack([P[:-1, :-1], P[1:, :-1], P[1:, 1:]], 2).reshape(-1, 3, 3), np.stack([P[:-1, :-1], P[1:, 1:], P[:-1, 1:]], 2).reshape(-1, 3, 3)])
L = lv.Lit(Q, aim.axis)
c = rng.uniform((-900, -300, 200), (500, 2200, 1500), (6000, 3))
O = c[:, None] + rng.uniform(-60, 60, (6000, 3, 3))
O = O[(O.max(1)[:, 0] < -5) | (O.min(1)[:, 1] > 1000)]


def ray(p, d):
    """Does a ray meet one of the triangles further than CLEAR ahead (Moeller and Trumbore)?"""
    e1, e2 = O[:, 1] - O[:, 0], O[:, 2] - O[:, 0]
    h = np.cross(d, e2)
    a = (e1 * h).sum(1)
    s = p - O[:, 0]
    x = (s * h).sum(1) / a
    q = np.cross(s, e1)
    y, t = (q @ d) / a, (e2 * q).sum(1) / a
    return bool(((x >= 0) & (y >= 0) & (x + y <= 1) & (t > lv.CLEAR)).any())


bad = 0
field = lv.Angles(80, 45, 15, 15)
keep = lv.near(O, L, aim, field)
print(f"{len(keep)} of {len(O)} triangles can lie ahead")
for b, a in ((0, 0), (80, 15), (80, -15), (-45, 15), (-45, -15), (33, 7), (60, -10), (-20, 3)):
    d = aim.way(b, a)
    on = L.N @ d > 1e-4
    hid = np.array([ray(p, d) for p in L.P[on]])
    t, s, touched, rows = lv.view(L, O[keep], d)
    want = float((L.W[on] * (L.N[on] @ d) * ~hid).sum())
    bad += abs(want - s) > 1e-6 * t or touched != bool(hid.any())
check("random triangles: as single rays", bad, 0)
t = time.perf_counter()
r = lv.look(L, O, aim, field)
print(f"{int((r['states'] >= 0).sum())} directions, {len(L.P)} points: {time.perf_counter() - t:.2f} s")

# where it stands
L = lv.Lit(lamp(), aim.axis)
c = L.centre(aim.axis)
p = {q[0]: (round(q[1], 6), q[2]) for q in lv.place("FRONT_INDICATOR", "UN", L, c, 900.0, None, None, 900.0)}
check("place", p, {"Lowest point": (700.0, True), "Highest point": (760.0, True), "From the car's widest place": (200.0, True), "Between the two lamps": (1200.0, True)})
p = {q[0]: q[2] for q in lv.place("DIPPED", "UN", lv.Lit(lamp(300, 450, 480, 520), aim.axis), np.array([0, 375.0, 500.0]), 900.0)}
check("dipped too low and too far in", p, {"Lowest point": False, "Highest point": True, "From the car's widest place": False})
other = lv.Lit(lamp(-300, -250), aim.axis)
p = {q[0]: (q[1], q[2]) for q in lv.place("DRL", "UN", lv.Lit(lamp(290, 400), aim.axis), np.array([0, 345.0, 730.0]), 900.0, other, None, 900.0)}
check("between two different ones", p["Between the two lamps"], (540.0, False))
p = lv.place("THIRD_STOP", "UN", lv.Lit(lamp(-100, 100, 840, 850), aim.axis), np.array([0, 0.0, 845.0]), 900.0, stop_top=760.0)
check("third stop", [q[2] for q in p], [False, True, True])
check("US height", lv.place("STOP", "US", L, c, 900.0)[0][1:3], (730.0, True))

print(f"{len(GOOD)} passed, {len(BAD)} failed")
sys.exit(1 if BAD else 0)
