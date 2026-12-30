# SPDX-License-Identifier: GPL-3.0-or-later
"""carlines.py (Design Helper) against shapes whose contacts can be calculated by hand, and against a brute force search with points only:

    python dev/test_carlines.py"""
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1] / "blender_addon" / "surfcore_surfacing"
spec = importlib.util.spec_from_file_location("carlines", HERE / "carlines.py")
cl = importlib.util.module_from_spec(spec)
sys.modules["carlines"] = cl
spec.loader.exec_module(cl)
count = [0, 0]


def ok(good, what, *more):
    count[not good] += 1
    print("ok  " if good else "FAIL", what, *more)


def patch(f, u, v, nu=12, nv=12, inside=None, role=""):
    """A part from f(u, v) -> (n, 3), its triangles as coarse as asked."""
    U, V = np.meshgrid(np.linspace(*u, nu + 1), np.linspace(*v, nv + 1), indexing='ij')
    uv = np.stack([U.ravel(), V.ravel()], axis=1)
    q = np.arange((nu + 1) * (nv + 1)).reshape(nu + 1, nv + 1)
    a, b, c, d = (x.ravel() for x in (q[:-1, :-1], q[1:, :-1], q[1:, 1:], q[:-1, 1:]))
    T = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])

    def frames(w):
        w = np.asarray(w, float)
        e = 1e-5
        P = f(w[:, 0], w[:, 1])
        return P, (f(w[:, 0] + e, w[:, 1]) - f(w[:, 0] - e, w[:, 1])) / (2 * e), (f(w[:, 0], w[:, 1] + e) - f(w[:, 0], w[:, 1] - e)) / (2 * e)

    def within(w):
        m = (w[:, 0] >= u[0] - 1e-12) & (w[:, 0] <= u[1] + 1e-12) & (w[:, 1] >= v[0] - 1e-12) & (w[:, 1] <= v[1] + 1e-12)
        return m if inside is None else m & inside(w)
    return cl.Part(frames(uv)[0], T, uv, frames, within, role)


def pt(x, y, z):
    return np.stack(np.broadcast_arrays(np.asarray(x, float), y, z), axis=1)


def flat(x, y, z, **k):
    return patch(lambda u, v: pt(u, v, z + 0 * u), x, y, 1, 1, **k)


def side(parts, planes, angle=45.0, length=700.0, s=1):
    segs = cl.cut(*cl.corners(parts), 0, planes)
    return cl.touch(parts, segs, 0, planes, *cl.side_frame(angle, s), length=length, side=s)


xs = np.arange(0.0, 200.0, 20.0) + 3.0
R = math.radians

# ---- a flat bonnet and a wing as a quarter of a circle, coarse triangles
top = flat((0, 400), (-700, 700), 900.0)
ring = lambda y0, z0, a, b: (lambda u, v: pt(u, y0 + a * np.cos(v), z0 + b * np.sin(v)))
wing = patch(ring(700, 800, 100, 100), (0, 400), (0, math.pi / 2), 3, 5)
low = patch(lambda u, v: pt(u, 800.0, v), (0, 400), (300, 800), 1, 1)
for a in (45, 47, 43):
    c = side([top, wing, low], xs, a)
    e = np.abs(c.P[:, 1:] - [700 + 100 * math.cos(R(a)), 800 + 100 * math.sin(R(a))]).max()
    ok(c.found.all() and e < 0.002, f"circle R 100, {a} deg", f"{e:.5f} mm")
c45, c47, c43 = (side([top, wing, low], xs, a).P[0] for a in (45, 47, 43))
ok(c47[1] < c45[1] < c43[1] and c47[2] > c45[2] > c43[2], "leaning in more: the line goes up and to the middle")
# ---- an ellipse
el = patch(ring(500, 700, 300, 150), (0, 400), (0, math.pi / 2), 2, 7)
for a in (45, 47, 43):
    c = side([el], xs, a)
    w = math.hypot(300 * math.cos(R(a)), 150 * math.sin(R(a)))
    e = np.abs(c.P[:, 1:] - [500 + 300 ** 2 * math.cos(R(a)) / w, 700 + 150 ** 2 * math.sin(R(a)) / w]).max()
    ok(c.found.all() and e < 0.002, f"ellipse 300 x 150, {a} deg", f"{e:.5f} mm")
# ---- both sides of an asymmetric model
left = patch(lambda u, v: pt(u, -(650 + 60 * np.cos(v)), 780 + 60 * np.sin(v)), (0, 400), (0, math.pi / 2), 2, 5)
c, d = side([wing, left], xs, s=1), side([wing, left], xs, s=-1)
q = 60 * math.sqrt(0.5)
ok(np.abs(c.P[:, 1:] - [700 + 100 * math.sqrt(.5), 800 + 100 * math.sqrt(.5)]).max() < 0.002 and np.abs(d.P[:, 1:] - [-650 - q, 780 + q]).max() < 0.002, "asymmetric: each side its own")
# ---- a hollow that the edge bridges: two beads whose outermost 45 degree points are the same: the higher one; the upper one 0.5 mm lower: the lower one
def bead(y, z, r=20.0):
    return patch(ring(y - r * math.sqrt(.5), z - r * math.sqrt(.5), r, r), (0, 400), (-0.6, 2.2), 1, 9)
hollow = patch(lambda u, v: pt(u, 760 + v * 80, 850 - v * 80 - 60 * np.sin(math.pi * v)), (0, 400), (0, 1), 1, 14)
c = side([hollow, bead(740, 880), bead(860, 760)], xs)
ok(np.abs(c.P[:, 1:] - [740, 880]).max() < 0.01 and abs(c.spread[0] - 120 * math.sqrt(2)) < 0.02, "a hollow bridged between two beads: the higher one, both reported", f"{c.P[0]} {c.spread[0]:.3f}")
c = side([hollow, bead(740 - .4, 880 - .4), bead(860, 760)], xs)
ok(np.abs(c.P[:, 1:] - [860, 760]).max() < 0.002, "   the upper bead 0.57 mm back: the lower one", str(c.P[0]))
# ---- a face at exactly 45 degrees: its upper end
face = patch(lambda u, v: pt(u, 700 + v, 900 - v), (0, 400), (0, 120), 1, 1)
c = side([flat((0, 400), (0, 700), 900.0), face, patch(lambda u, v: pt(u, 820.0, v), (0, 400), (300, 780), 1, 1)], xs)
ok(np.abs(c.P[:, 1:] - [700, 900]).max() < 0.01 and abs(c.spread[0] - 120 * math.sqrt(2)) < 0.05, "a face at 45 degrees: its upper end", f"{c.P[0]} {c.spread[0]:.3f}")
# ---- the sharp edge of a shut line: bonnet (flat, ending at y 700) a gap of 5 mm, the wing falling away 60 degrees from 4 mm lower
w2 = patch(lambda u, v: pt(u, 705 + v * math.cos(R(60)), 896 - v * math.sin(R(60))), (0, 400), (0, 300), 1, 1)
c = side([flat((0, 400), (0, 700), 900.0), w2], xs)
ok(np.abs(c.P[:, 1:] - [705, 896]).max() < 0.002, "a shut line: the wing's sharp edge (705 + 896 > 700 + 900)", str(c.P[0]))
c = side([flat((0, 400), (0, 703), 900.0), w2], xs)
ok(np.abs(c.P[:, 1:] - [703, 900]).max() < 0.002, "   the bonnet's edge when it stands out more", str(c.P[0]))
# ---- the edge's length: a flare lower down stands out more; 350 mm along the edge from the shoulder it no longer matters
def flare(dist):
    return bead(740 + dist * math.sqrt(.5) + 5, 880 - dist * math.sqrt(.5) + 5)
a, b = side([bead(740, 880), flare(345)], xs), side([bead(740, 880), flare(355)], xs)
ok(a.P[0, 2] < 700 and abs(b.P[0, 2] - 880) < 0.01, "the 700 mm edge: a flare within half its length stops it, one further away does not", f"{a.P[0, 2]:.2f} {b.P[0, 2]:.2f}")
# ---- a power dome on the bonnet with a steep flank does not catch the line
dome = patch(lambda u, v: pt(u, 200 + 40 * v, 940 - 40 * v), (0, 400), (0, 1), 1, 1)
c = side([top, wing, low, dome, flat((0, 400), (0, 200), 940.0)], xs)
ok(np.abs(c.P[:, 1] - (700 + 100 * math.sqrt(.5))).max() < 0.002, "a dome on the bonnet with a flank at 45 degrees does not catch the edge")

# ---- a front: wall x = 0 up to z = 700 - G(y), top z = 700 + x tan(al) - G(y), G a circle's drop from y0 on: all lines can be calculated
Y0, RR = 500.0, 200.0


def front(al, r=RR, parts=(9, 23)):
    G = lambda y: np.where(np.abs(y) > Y0, r - np.sqrt(np.maximum(r * r - (np.minimum(np.abs(y), Y0 + r * 0.999999) - Y0) ** 2, 0)), 0.0)
    t = math.tan(al)
    f = lambda u, v: pt(u, v, 700 + u * t - G(v))
    w = lambda u, v: pt(0 * u, v, u * (700 - G(v)))
    return [patch(f, (0, 2600), y, 1, n) for y, n in (((-Y0, Y0), 1), ((Y0, Y0 + .97 * r), parts[0]), ((-Y0 - .97 * r, -Y0), parts[1]))] + \
        [patch(w, (0, 1), y, 1, n) for y, n in (((-Y0, Y0), 1), ((Y0, Y0 + .97 * r), parts[0]), ((-Y0 - .97 * r, -Y0), parts[1]))], G


for al in (0.0, R(12)):
    parts, G = front(al)
    ys = np.arange(-690, 691, 10.0) + 0.001
    tri = cl.corners(parts)
    segs = cl.cut(*tri, 1, ys)
    W = cl.wrap_around(parts, segs, ys, [1000, 1700, 2100, 2500])
    worst = 0.0
    for L, (found, P) in zip((1000, 1700, 2100, 2500), W):
        m = np.abs(ys) <= Y0 + .96 * RR
        want = (L - 700 + G(ys)) * math.cos(al)
        ok(found[m].all(), f"WAD {L} found")
        worst = max(worst, np.abs(P[m, 0] - want[m]).max(), np.abs(P[m, 2] - (700 + want * math.tan(al) - G(ys))[m]).max())
    ok(worst < 0.01, f"wrap around distances, slope {math.degrees(al):.0f}", f"{worst:.5f} mm")
    xp = np.arange(0, 1500, 10.0) + 0.001
    sx = cl.cut(*tri, 0, xp)
    F = cl.pieces(W[0][1], W[0][0], 10.0)
    for a in (45, 47, 43):
        S = [cl.pieces(c.P, c.found, 10.0) for c in (cl.touch(parts, sx, 0, xp, *cl.side_frame(a, s), length=700.0, side=s) for s in (-1, 1))]
        B = cl.border(*S, F, lambda i, p: cl.exact_corners(parts, tri, [(p, a, 2 * i - 1)], 700.0, 1000.0)[0])
        y = Y0 + RR * math.cos(R(a))
        # (over a slope the section x = const still is the circle: the edge touches where the circle's normal is the edge's)
        want = np.array([(300 + RR * (1 - math.sin(R(a)))) * math.cos(al), y, 0])
        want[2] = 700 + want[0] * math.tan(al) - RR * (1 - math.sin(R(a)))
        e = max(np.abs(B["corners"][1] - want).max(), np.abs(B["corners"][0] - want * [1, -1, 1]).max())
        ok(e < 0.01, f"corners of the border, slope {math.degrees(al):.0f}, {a} deg", f"{e:.5f} mm")
        ok(all(np.array_equal(p, q) for p, q in ((B["left"][0][0], B["corners"][0]), (B["front"][0][0], B["corners"][0]), (B["front"][-1][-1], B["corners"][1]),
                                                 (B["right"][0][0], B["corners"][1]))), "   joined at the same points")
        if al == 0.0:
            for s, side_ in ((1, "right"), (-1, "left")):
                n, d = cl.side_frame(a, s)
                O = cl.offset_line(parts, tri, B[side_][0], d, 82.5)
                g = R(a) + 82.5 / RR                            # the angle on the circle 82.5 mm further
                yy = Y0 + RR * math.cos(g) if g < math.pi / 2 else Y0 - (82.5 - RR * (math.pi / 2 - R(a)))
                zz = 700 - RR * (1 - math.sin(min(g, math.pi / 2)))
                e = np.abs(np.abs(O[0][:, 1]) - yy).max(), np.abs(O[0][:, 2] - zz).max()
                ok(max(e) < 0.01, f"   82.5 mm inside by the tape over the circle, {side_}", f"{max(e):.5f} mm")

# ---- the tape over a flat plate, across a groove 30 wide and deep, over a hollow 60 wide
line = np.stack([np.linspace(0, 400, 41), np.full(41, 700.0), np.full(41, 900.0)], axis=1)
d = cl.side_frame(45, 1)[1]
for name, parts, y in (("a flat plate", [flat((0, 400), (0, 700), 900.0)], 617.5),
                       ("a groove", [flat((0, 400), (660, 700), 900.0), flat((0, 400), (0, 630), 900.0), patch(lambda u, v: pt(u, 660 - 30 * v, 870.0 + 0 * u), (0, 400), (0, 1), 1, 1)], 617.5),
                       ("a hollow", [flat((0, 400), (680, 700), 900.0), flat((0, 400), (0, 620), 900.0),
                                     patch(lambda u, v: pt(u, 680 - 60 * v, 900 - 20 * np.sin(math.pi * v)), (0, 400), (0, 1), 1, 12)], 617.5)):
    O = cl.offset_line(parts, cl.corners(parts), line, d, 82.5)
    e = np.abs(O[0][:, 1] - y).max()
    ok(len(O) == 1 and e < 0.01, f"82.5 mm over {name}", f"{e:.5f} mm")
O = cl.offset_line([flat((-100, 500), (0, 700), 900.0)], cl.corners([flat((-100, 500), (0, 700), 900.0)]),
                   np.stack([np.linspace(0, 400, 41), 600 + 0.25 * np.linspace(0, 400, 41), np.full(41, 900.0)], axis=1), d, 82.5)
a = (O[0][:, 1] - 600 - 0.25 * O[0][:, 0]) / math.hypot(1, .25)
ok(np.abs(a + 82.5).max() < 0.01, "82.5 mm square to a line that runs at an angle", f"{np.abs(a + 82.5).max():.5f}")

# ---- a tape that ends over an opening 90 wide (nothing in it, and a pit): on the straight tape between the edges; beside it: on the skin
for name, pit in (("nothing below", []), ("a pit 150 deep", [flat((1100, 1190), (-300, 300), 550.0)])):
    parts = [patch(lambda u, v: pt(0 * u, v, 700 * u), (0, 1), (-300, 300), 1, 1), flat((0, 1100), (-300, 300), 700.0),
             patch(lambda u, v: pt(1190 + 800 * u, v, 730 + 400 * u), (0, 1), (-300, 300), 1, 1), *pit]
    ys = np.array([-100.0, 0.0, 100.0]) + .5
    L = 1700.0, 1830.0, 1880.0, 2000.0
    W = cl.wrap_around(parts, cl.cut(*cl.corners(parts), 1, ys), ys, L)
    way = np.array([90.0, 0.0, 30.0]) / math.hypot(90, 30)
    gap = math.hypot(90, 30)
    up = np.array([800.0, 0.0, 400.0]) / math.hypot(800, 400)
    # (taut from the front edge over the bonnet's end to the windscreen's lower edge)
    want = [np.array([1000.0, 0, 700.0]), np.array([1100.0, 0, 700.0]) + 30 * way, np.array([1100.0, 0, 700.0]) + 80 * way, None]
    v = np.linspace(0, 300, 300001)                         # (on the glass it is taut from the front edge on, clear of the bonnet)
    G = np.array([1190.0, 0, 730.0]) + v[:, None] * up
    want[3] = G[np.argmin(np.abs(np.hypot(G[:, 0], G[:, 2] - 700) - 1300))]
    e = max(np.abs(P[k] - w - [0, ys[k], 0]).max() for (_f, P), w in zip(W, want) for k in range(3))
    ok(e < 0.5, f"a tape ending over an opening with {name}", f"{e:.4f} mm", *([] if e < 0.5 else [(P[1], w) for (_f, P), w in zip(W, want)]))

# ---- a free end of the skin (a wing's rear edge drawn back to the side) carries no side line, a sharp edge with skin inside of it does
wing = patch(lambda u, v: pt(u * (600 + 300 * (v - 0.5)), 500 + 300 * np.sin(v * math.pi / 2), 600 + 200 * np.cos(v * math.pi / 2)), (0, 1), (0, 1), 1, 24)
xp = np.arange(300.0, 760.0, 20.0) + .5
segs = cl.cut(*cl.corners([wing, flat((0, 450), (-600, 500), 800.0)]), 0, xp)
c = cl.touch([wing, flat((0, 450), (-600, 500), 800.0)], segs, 0, xp, *cl.side_frame(45, 1), length=700.0, side=1)
keep = cl.goes_on(segs, len(xp), c.P, 1)
last = 600.0                                               # (there the rear edge has come to the middle of the circle, where the edge touches)
ok(c.found.sum() > keep.sum() and keep[xp < last - 1].all() and not keep[xp > last + 25].any(), "the side line ends at the wing's rear edge", xp[keep][-1])

# ---- leading edge, bumper lines: a front of circles around (x, z), extruded in y
def bar(x, z, r, a0=math.pi / 2, a1=math.pi * 1.5, y=(-900, 900), **k):
    return patch(lambda u, v: pt(x + r * np.cos(v), u, z + r * np.sin(v)), y, (a0, a1), 1, 11, **k)


ys = np.arange(-300, 301, 100.0) + 0.5
hood = patch(lambda u, v: pt(300 + v, u, 900 + 0.1 * v), (-900, 900), (0, 1500), 1, 1)
nose, bump = bar(300, 700, 200), bar(150, 450, 120, 0.2, 6.0)
parts = [nose, hood, bump]
segs = cl.cut(*cl.corners(parts), 1, ys)
wad = cl.wrap_around(parts, segs, ys, [1000.0])[0]
f, P, note = cl.leading_edge(parts, segs, ys, wad)
want = [300 - 200 * math.cos(R(50)), 700 + 200 * math.sin(R(50))]
e = np.abs(P[:, [0, 2]] - want).max()
ok(f.all() and not note.any() and e < 0.002, "leading edge at 50 degrees on a circle R 200", f"{e:.5f} mm")
u, lw = cl.bumper_line(parts, segs, ys, True, 20.0), cl.bumper_line(parts, segs, ys, False, 25.0)
e = max(np.abs(u.P[:, [0, 2]] - [150 - 120 * math.cos(R(20)), 450 + 120 * math.sin(R(20))]).max(), np.abs(lw.P[:, [0, 2]] - [150 - 120 * math.cos(R(25)), 450 - 120 * math.sin(R(25))]).max())
ok(e < 0.002, "upper and lower bumper lines on a circle R 120", f"{e:.5f} mm")
steep = patch(lambda u, v: pt(100 + v * math.sin(R(50)), u, 700 + v * math.cos(R(50))), (-900, 900), (0, 400), 1, 1)
box = [patch(lambda u, v: pt(100 + 0 * v, u, v), (-900, 900), (0, 700), 1, 1), steep, flat((100 + 400 * math.sin(R(50)), 2000), (-900, 900), 700 + 400 * math.cos(R(50)))]
segs = cl.cut(*cl.corners(box), 1, ys)
wad = cl.wrap_around(box, segs, ys, [1000.0])[0]
f, P, note = cl.leading_edge(box, segs, ys, wad)
ok((note == 1).all() and np.abs(P[:, [0, 2]] - [100, 700]).max() < 0.01, "a bonnet at 50 degrees: the edge at 40 degrees", f"{P[0]} {note[0]}")
tall = [patch(lambda u, v: pt(0 * v, u, v), (-900, 900), (0, 1400), 1, 1), flat((0, 2000), (-900, 900), 1400.0)]
segs = cl.cut(*cl.corners(tall), 1, ys)
wad = cl.wrap_around(tall, segs, ys, [1000.0])[0]
f, P, note = cl.leading_edge(tall, segs, ys, wad)
ok((note == 3).all() and np.abs(P[:, [0, 2]] - [0, 1000]).max() < 0.01, "the upper end of the edge touches first: wrap around distance 1000", f"{P[0]} {note[0]}")
low = [patch(lambda u, v: pt(0 * v, u, v), (-900, 900), (0, 650), 1, 1), patch(lambda u, v: pt(v, u, 650 + .3 * v), (-900, 900), (0, 1500), 1, 1)]
segs = cl.cut(*cl.corners(low), 1, ys)
f, P, note = cl.leading_edge(low, segs, ys, cl.wrap_around(low, segs, ys, [1000.0])[0])
ok(np.abs(P[:, [0, 2]] - [0, 650]).max() < 0.01, "a sharp edge as leading edge", f"{P[0]} {note[0]}")

# ---- corner of bumper: a plan view with a rounded corner of R 250, barrel shaped in z about z 450; the 60 degree plane touches where the normal is its own
barrel = lambda z: (z - 450.0) ** 2 / 4000.0
cor = patch(lambda u, v: pt(250 - (250 - barrel(v)) * np.sin(u), 550 + (250 - barrel(v)) * np.cos(u), v), (0, math.pi / 2), (200, 700), 12, 10)
mir = patch(lambda u, v: cor.frames(np.stack([u, v], 1))[0] * [1, -1, 1], (0, math.pi / 2), (200, 700), 7, 9)
mid = patch(lambda u, v: pt(barrel(v), u, v), (-550, 550), (200, 700), 1, 10)
parts = [cor, mir, mid]
for s in (1, -1):
    p = cl.bumper_corner(parts, cl.corners(parts), s, None, None)
    want = np.array([250 - 250 * math.sin(R(60)), s * (550 + 250 * math.cos(R(60))), 450])
    ok(p is not None and np.abs(p - want)[:2].max() < 0.02 and abs(p[2] - 450) < 1, "corner of bumper, R 250", str(None if p is None else p - want))
# ---- the sphere: a flat bonnet at z 900, a windscreen plane rising at 30 degrees from (x 1200, z 880)
g = R(30)
parts = [flat((0, 1230), (-700, 700), 900.0), patch(lambda u, v: pt(1200 + v * math.cos(g), u, 880 + v * math.sin(g)), (-700, 700), (0, 700), 1, 1, role="WINDSCREEN")]
f, P = cl.rear_line(parts, cl.corners(parts), [1], ys)
# the middle 82.5 above the bonnet and 82.5 from the glass
x = 1200 + (20 + 82.5) / math.tan(g) - 82.5 / math.sin(g)
ok(f.all() and np.abs(P[:, [0, 2]] - [x, 900]).max() < 0.01, "bonnet rear line: the 165 mm sphere", f"{np.abs(P[:, [0, 2]] - [x, 900]).max():.5f}")
parts[0] = flat((0, x - 30), (-700, 700), 900.0)
f, P = cl.rear_line(parts, cl.corners(parts), [1], ys)
ok(f.all() and np.abs(P[:, [0, 2]] - [x - 30, 900]).max() < 0.01, "   on the bonnet's rear edge", str(P[0]))
# ---- the more rearward of two lines
A, B = np.stack([np.arange(-50, 51, 10.0), np.arange(-50, 51, 10.0), np.zeros(11)], 1), np.stack([-np.arange(-50, 51, 10.0) + 5, np.arange(-50, 51, 10.0), np.zeros(11)], 1)
C = cl.rearward([A], [B])
ok(len(C) == 1 and np.allclose(C[0][:, 0], np.maximum(C[0][:, 1], 5 - C[0][:, 1])) and abs(C[0][:, 0].min() - 2.5) < 1e-9, "the more rearward of two lines, with their crossing", str(len(C)))

# ---- brute force: an uneven front, dense points, the edge moved against them in steps
rng = np.random.default_rng(5)


def lumpy(u, v):
    y = 850 * np.sin(v)
    z = 650 + 260 * np.cos(v) ** 0.8 + 0.12 * u + 9 * np.sin(u / 90 + 3 * v) + 7 * np.cos(5 * v + u / 200) - 12 * np.exp(-((v - 0.7) / 0.05) ** 2)
    return pt(u, y, z)


body = patch(lumpy, (0, 600), (-1.45, 1.45), 40, 90)
xb = np.array([57.0, 133.0, 301.0, 444.0, 555.0])
worst = 0.0
for a in (45, 47, 43):
    for s in (1, -1):
        c = side([body], xb, a, s=s)
        n, d = cl.side_frame(a, s)
        for k, x in enumerate(xb):
            v = np.linspace(-1.45, 1.45, 400001)
            P = lumpy(np.full(len(v), x), v)
            h, q = P @ n, P @ d
            valid, best = [], None
            for i in np.flatnonzero((h[1:-1] >= h[:-2]) & (h[1:-1] >= h[2:])) + 1:
                if h[i] >= h[np.abs(q - q[i]) <= 350].max() - 0.01:
                    valid.append(i)
            i = max(valid, key=lambda i: P[i, 2])
            worst = max(worst, np.abs(P[i] - c.P[k]).max())
ok(worst < 0.02, "brute force with 400001 points a section, 30 places", f"{worst:.5f} mm")

# ---- the additions: which way they move the lines, and whether the border with them holds that of a car standing really rolled, higher or lower
def turned(part, roll=0.0, up=0.0):
    """The part of a car rolled by `roll` degrees (y > 0 down) about the ground on the centre plane and raised by up."""
    c, q = math.cos(R(roll)), math.sin(R(roll))
    M, t = np.array([[1, 0, 0], [0, c, -q], [0, q, c]]), np.array([0, 0, up])                # (row vectors: P @ M)
    return cl.Part(part.P @ M + t, part.T, part.uv, lambda w: (lambda X, U, V: (X @ M + t, U @ M, V @ M))(*part.frames(w)), part.inside, part.role)


def back(P, roll):
    c, q = math.cos(R(roll)), math.sin(R(roll))
    return P @ np.array([[1, 0, 0], [0, c, -q], [0, q, c]]).T


def outside(P, B, rear):
    """How far points of a border lie outside of the border B, seen from above (at the sides, at the front)."""
    ring = np.concatenate([np.concatenate(B["left"])[::-1], np.concatenate(B["front"]), np.concatenate(B["right"])])[:, :2]
    far = []
    for p in P[P[:, 0] < rear - 30.0][:, :2]:
        a, b = ring, np.roll(ring, -1, axis=0)
        t = np.clip(((p - a) * (b - a)).sum(1) / np.maximum(((b - a) ** 2).sum(1), 1e-12), 0, 1)
        d = np.linalg.norm(a + t[:, None] * (b - a) - p, axis=1)[:-1].min()
        cross = ((a[:, 1] > p[1]) != (b[:, 1] > p[1])) & (p[0] < (b[:, 0] - a[:, 0]) * (p[1] - a[:, 1]) / np.where(b[:, 1] == a[:, 1], 1, b[:, 1] - a[:, 1]) + a[:, 0])
        far.append(0.0 if cross.sum() % 2 else d)
    return max(far, default=0.0)


def carlike(half=880.0):
    """A front with a crowned, tapered bonnet, rounded wings and a nose drawn back at the sides."""
    def f(u, v):                                            # u along, v over the car (an angle)
        w = half - 90 * np.exp(-u / 350)
        y = w * np.sign(v) * np.abs(np.sin(v)) ** 0.8
        z = 560 + (170 + 0.13 * u) * np.cos(v) ** 0.6
        return pt(u + 260 * (y / half) ** 4, y, z)

    def nose(u, v):
        w = half - 90
        y = w * np.sign(v) * np.abs(np.sin(v)) ** 0.8
        return pt(260 * (y / half) ** 4 - 25 * np.sin(math.pi * u), y, 150 + u * (410 + 170 * np.cos(v) ** 0.6))
    v = -1.5, 1.5
    return [patch(f, (0, 1500), v, 60, 120), patch(nose, (0, 1), v, 24, 120)]


def borders(parts, tol=0.0, legal_only=False):
    kinds = [("LEGAL", 45.0, 0.0, "45")] + ([] if legal_only else [("OUT", 43.0, tol, "out"), ("IN", 47.0, -tol, "in")])
    return cl.run(parts, dict(cl.LEGAL, kinds=kinds, height=0.0, side=True, border=True, inner=[], area_of="LEGAL", want=set(), step=10.0, reach=1100.0))["borders"]


for name, parts in () if "--short" in sys.argv else (("made up of arcs", front(R(6))[0]), ("like a car", carlike())):
    B = {t: borders(parts, t) for t in (0.0, 10.0, 25.0, 31.0)}
    L = {k: {q: np.concatenate(b[q]) for q in ("left", "front", "right")} for k, b in B[0.0].items()}
    wide = [float(np.median(np.abs(L[k][q][:, 1][-60:]) - np.interp(L[k][q][-60:, 0], L["LEGAL"][q][:, 0], np.abs(L["LEGAL"][q][:, 1])))) for k in ("OUT", "IN") for q in ("left", "right")]
    ok(min(wide[:2]) > 0.5 and max(wide[2:]) < -0.5, f"a front {name}: outwards (43 from the vertical) lies further from the middle on both sides, inwards nearer",
       " ".join(f"{w:+.1f}" for w in wide), "mm (out left, right, in left, right)")
    for t in (10.0, 25.0):                                    # the car really higher / lower against the tolerance
        e = 0.0
        for k, up in (("OUT", t), ("IN", -t)):
            real = np.concatenate(borders([turned(p, 0.0, up) for p in parts], legal_only=True)["LEGAL"]["front"])
            Q = np.concatenate(B[t][k]["front"])
            y = np.arange(-600, 601, 50.0)
            e = max(e, np.abs(np.interp(y, real[:, 1], real[:, 0]) - np.interp(y, Q[:, 1], Q[:, 0])).max())
        x = [float(np.interp(0.0, np.concatenate(B[t][k]["front"])[:, 1], np.concatenate(B[t][k]["front"])[:, 0])) for k in ("OUT", "LEGAL", "IN")]
        ok(e < 0.02 and x[0] < x[1] < x[2], f"   {t:g} mm height tolerance = the line on the car really that much higher / lower: higher lies further forward",
           f"{e:.4f} mm, x in the middle {x[0]:.1f} {x[1]:.1f} {x[2]:.1f}")
    # the 2 degrees are for the side lines only: the front line is the regulation's own
    F = {k: np.concatenate(b["front"]) for k, b in B[0.0].items()}
    places = {k: {tuple(q) for q in f} for k, f in F.items()}
    ok(all({tuple(q) for q in F[a][1:-1]} <= places[b] for a, b in (("LEGAL", "OUT"), ("IN", "LEGAL"))) and min(map(len, F.values())) > 100,
       "   the whole front line with 2 degrees is the one with 0 degrees (only its ends, the corners, differ)", [len(f) for f in F.values()])
    rows = []
    for roll in np.arange(-2.0, 2.01, 0.5):
        b = borders([turned(p, roll) for p in parts], legal_only=True)["LEGAL"]
        rear = min(np.concatenate(b[q])[-1, 0] for q in ("left", "right"))
        S = back(np.concatenate(b["left"] + b["right"]), roll)
        S = S[S[:, 0] > max(np.concatenate(B[0.0]["LEGAL"]["front"])[:, 0].max(), 0.0) + 40.0]
        F = back(np.concatenate(b["front"]), roll)
        rows.append((roll, outside(S, B[0.0]["OUT"], rear), *(outside(F, B[t]["OUT"], rear) for t in (0.0, 25.0, 31.0)), outside(S, B[0.0]["LEGAL"], rear)))
        print("     roll %+.1f: outside the border with 2 deg: sides %.3f mm, front %.2f mm (height tolerance 25: %.2f, 31: %.2f); sides outside the 45 deg line %.2f" % rows[-1])
    ok(max(r[1] for r in rows) < 0.05, f"   {name}: the side lines of every roll within 2 degrees lie inside the one outwards")
    # (on a nose drawn back at the sides a few mm are left near the corners: the rolled car's sections cut it elsewhere)
    ok(rows[0][2] > 5.0 and max(r[4] for r in rows) < (0.05 if name != "like a car" else 5.0), "   the front line does not on the side that stands higher; with 31 mm height tolerance",
       f"{max(r[2] for r in rows):.1f} mm outside, with it {max(r[4] for r in rows):.1f} mm")

print(f"{count[0]} ok, {count[1]} failed")
sys.exit(count[1] > 0)
