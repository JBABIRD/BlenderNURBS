# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_more.igs: the rarer IGES geometry, at places that can be computed by hand (mm).

    SPL114    114 parametric spline surface, 2 x 1 patches on u 0, 2, 5 and v 0, 4: z = 0.01 u^3 + 0.02 u v + 0.1 v^2,
              x = 10 u, y = 10 v (with the filler patches of the entity's definition)
    TRM114    144 on a second copy of it (y + 100), trimmed to u 1..4, v 1..3 by a curve in the file's parameters
    OFFCYL    140 offset by +5 of a cylinder (120, radius 20 about z at x 200, height 0..30), indicator outwards: radius 25
    OFFIN     140 of the same kind at x 300, indicator inwards, distance +5: radius 15
    OFFNEG    140 at x 400, indicator outwards, distance -5: radius 15
    OFCLIN    130 offset by 3 of the line (0, 200, 0) - (100, 200, 0), normal +z: V x T = +y
    OFCTAP    130 of the same line, tapered over the arc length from 0 at 0 to 10 at 100
    OFCARC    130 offset by 4 of a half circle of radius 20 about (200, 200), normal +z: V x T points to the centre, radius 16
    POLY12    106 form 12: (0, 300, 0) (10, 300, 5) (10, 310, 5)
    PLAN11    106 form 11: (0, 320) (10, 320) (10, 330) at z 7
    AREA63    106 form 63: the square 0..10 x 340..350 at z 0 (first point repeated)
    PNTS1     106 form 1: three points (30, 300) (40, 305) (50, 300) at z 1
    COMP      102: line (100, 300, 0) - (120, 300, 0), quarter arc about (120, 310) to (130, 310), line to (130, 330), moved
              up by 2 (its own matrix)
    CORNER    102 with a corner: lines (100, 350, 0) - (120, 350, 0) - (120, 370, 0)
    PNT       116: (77, 88, 99)
    REVCOMP   120 of a composite curve (line x = 10, z 0..8, then a quarter circle of radius 4 about (14, 8) (x, z), turned
              about z, quarter turn), at x 500; as a 144 trimmed to the generatrix' parameters 1.25 .. 1 + pi / 4 (inside the
              arc) and angles 0.2 .. 1.2
    PART128   128 plane x 600..700, y 0..100, u and v on 0..1, of which it uses u 0.25..0.75, v 0..0.5
    PART126   126 line (0, 400, 0) - (100, 400, 0) on 0..1, of which it uses 0.2..0.7
    CYL192    144 on an analytic cylinder (192, radius 8 about z at x 800), trimmed by its model curves: angles 0 .. 90
              degrees, z 0..10
    BREP120   510 on a cylinder given as a surface of revolution (120, radius 10 about z at x 900, full turn), its loop
              from the model curves: angles 0 .. 90 degrees, z 2..8

    python dev/make_iges_more.py
"""
import math
import os

ents = []
PI = math.pi


def add(etype, params, form=0, status="00000000", label="", matrix=0):
    ents.append((etype, form, status, label, params, matrix))
    return 2 * len(ents) - 1


def line(a, b, **k):
    return add(110, [*map(float, a), *map(float, b)], status="00010000", **k)


def moved(x, y, z):
    return add(124, [1., 0., 0., float(x), 0., 1., 0., float(y), 0., 0., 1., float(z)], status="00010000")


def spline114(y0, **k):
    tu, tv = [0., 2., 5.], [0., 4.]
    prm = [3, 1, 2, 1, *tu, *tv]
    for i in range(3):
        for j in range(2):
            if i == 2 or j == 1:
                prm += [0.] * 48                      # filler patches
                continue
            u0, v0 = tu[i], tv[j]
            # x, y, z about (u0, v0): c[k][l] s^k t^l
            x, y, z = ({(0, 0): 10 * u0, (1, 0): 10.}, {(0, 0): 10 * v0 + y0, (0, 1): 10.},
                       {(0, 0): .01 * u0 ** 3 + .02 * u0 * v0 + .1 * v0 ** 2, (1, 0): .03 * u0 ** 2 + .02 * v0,
                        (2, 0): .03 * u0, (3, 0): .01, (0, 1): .02 * u0 + .2 * v0, (1, 1): .02, (0, 2): .1})
            for c in (x, y, z):
                prm += [float(c.get((kk, ll), 0.)) for ll in range(4) for kk in range(4)]
    return add(114, prm, **k)


def poly126(pts, status="00010500", **k):
    n = len(pts)
    kn = [0., *[float(i) for i in range(n)], float(n - 1)]
    prm = [n - 1, 1, 0, 0, 1, 0, *kn, *[1.] * n]
    for q in pts:
        prm += [*map(float, q), 0.]
    return add(126, prm + [0., float(n - 1), 0., 0., 1.], status=status, **k)


def trimmed(srf, uv, label):
    b = poly126(uv)
    c142 = add(142, [0, srf, b, 0, 1], status="00010000")
    return add(144, [srf, 1, 0, c142], label=label)


spline114(0., label="SPL114")
s = spline114(100., status="00010000")
trimmed(s, [(1, 1), (4, 1), (4, 3), (1, 3), (1, 1)], "TRM114")


def cylinder120(x, r, h, a0=0., a1=2 * PI):
    ax = line((x, 0, 0), (x, 0, 1))
    g = line((x + r, 0, 0), (x + r, 0, h))
    return add(120, [ax, g, a0, a1], status="00010000")


add(140, [1., 0., 0., 5., cylinder120(200, 20, 30, -PI / 4, PI / 4)], label="OFFCYL")
add(140, [-1., 0., 0., 5., cylinder120(300, 20, 30, -PI / 4, PI / 4)], label="OFFIN")
add(140, [1., 0., 0., -5., cylinder120(400, 20, 30, -PI / 4, PI / 4)], label="OFFNEG")

l1 = line((0, 200, 0), (100, 200, 0))
add(130, [l1, 1, 0, 0, 0, 3., 0., 0., 0., 0., 0., 1., 0., 1.], label="OFCLIN")
l2 = line((0, 200, 0), (100, 200, 0))
add(130, [l2, 2, 0, 0, 1, 0., 0., 10., 100., 0., 0., 1., 0., 1.], label="OFCTAP")
a1 = add(100, [0., 200., 200., 220., 200., 180., 200.], status="00010000")
add(130, [a1, 1, 0, 0, 0, 4., 0., 0., 0., 0., 0., 1., 0., PI], label="OFCARC")

add(106, [2, 3, 0., 300., 0., 10., 300., 5., 10., 310., 5.], form=12, label="POLY12")
add(106, [1, 3, 7., 0., 320., 10., 320., 10., 330.], form=11, label="PLAN11")
add(106, [1, 5, 0., 0., 340., 10., 340., 10., 350., 0., 350., 0., 340.], form=63, label="AREA63")
add(106, [1, 3, 1., 30., 300., 40., 305., 50., 300.], form=1, label="PNTS1")

c1 = line((100, 300, 0), (120, 300, 0))
c2 = add(100, [0., 120., 310., 120., 300., 130., 310.], status="00010000")
c3 = line((130, 310, 0), (130, 330, 0))
add(102, [3, c1, c2, c3], label="COMP", matrix=moved(0, 0, 2))
c1 = line((100, 350, 0), (120, 350, 0))
c2 = line((120, 350, 0), (120, 370, 0))
add(102, [2, c1, c2], label="CORNER")
add(116, [77., 88., 99., 0], label="PNT")

# the generatrix in the x-z plane: a circular arc lies in z = ZT of its own system; that system's y is the model's z
xz = add(124, [1., 0., 0., 500., 0., 0., -1., 0., 0., 1., 0., 0.], status="00010000")
g1 = line((510, 0, 0), (510, 0, 8))
g2 = add(100, [0., 14., 8., 14., 4., 18., 8.], status="00010000", matrix=xz)   # from (14, 4) ... turned below
# the arc from (10, 8) has to run counter-clockwise: centre (6, 8), from (10, 8) to (6, 12)
ents[-1] = (100, 0, "00010000", "", [0., 6., 8., 10., 8., 6., 12.], xz)
g = add(102, [2, g1, g2], status="00010000")
ax = line((500, 0, 0), (500, 0, 1))
rv = add(120, [ax, g, 0., PI / 2], status="00010000")
u0, u1 = 1.25, 1 + PI / 4
trimmed(rv, [(u0, .2), (u1, .2), (u1, 1.2), (u0, 1.2), (u0, .2)], "REVCOMP")

add(128, [1, 1, 1, 1, 0, 0, 1, 0, 0, 0., 0., 1., 1., 0., 0., 1., 1., 1., 1., 1., 1.,
          600., 0., 0., 700., 0., 0., 600., 100., 0., 700., 100., 0., .25, .75, 0., .5], label="PART128")
add(126, [1, 1, 1, 0, 1, 0, 0., 0., 1., 1., 1., 1., 0., 400., 0., 100., 400., 0., .2, .7, 0., 0., 1.], label="PART126")


def arc3(cx, r, z, a0, a1, **k):
    return add(100, [float(z), float(cx), 0., cx + r * math.cos(a0), r * math.sin(a0), cx + r * math.cos(a1),
                     r * math.sin(a1)], status="00010000", **k)


# an analytic cylinder bounded by its curves
pt = add(116, [800., 0., 0., 0], status="00010000")
dr = add(123, [0., 0., 1.], status="00010000")
cyl = add(192, [pt, dr, 8.], status="00010000")
e1 = arc3(800, 8, 0, 0, PI / 2)
e2 = line((800, 8, 0), (800, 8, 10))
# back along the top: an arc from 90 to 0 degrees runs counter-clockwise about -z: the arc turned over
fl = add(124, [-1., 0., 0., 800., 0., 1., 0., 0., 0., 0., -1., 10.], status="00010000")
e3 = add(100, [0., 0., 0., 0., 8., -8., 0.], status="00010000", matrix=fl)
e4 = line((808, 0, 10), (808, 0, 0))
cc = add(102, [4, e1, e2, e3, e4], status="00010000")
c142 = add(142, [0, cyl, 0, cc, 2], status="00010000")
add(144, [cyl, 1, 0, c142], label="CYL192")

# a B-rep face on a cylinder given as a surface of revolution
srf = cylinder120(900, 10, 10)
b1 = arc3(900, 10, 2, 0, PI / 2)
b2 = line((900, 10, 2), (900, 10, 8))
b3 = arc3(900, 10, 8, 0, PI / 2)
b4 = line((910, 0, 2), (910, 0, 8))
vl = add(502, [4, 910., 0., 2., 900., 10., 2., 900., 10., 8., 910., 0., 8.], form=1, status="00010000")
el = add(504, [4, b1, vl, 1, vl, 2, b2, vl, 2, vl, 3, b3, vl, 4, vl, 3, b4, vl, 1, vl, 4], form=1, status="00010000")
lp = add(508, [4, 0, el, 1, 1, 0, 0, el, 2, 1, 0, 0, el, 3, 0, 0, 0, el, 4, 0, 0], form=1, status="00010000")
add(510, [srf, 1, 1, lp], form=1, label="BREP120")


def fmt(x):
    return repr(float(x)) if isinstance(x, float) else str(x)


def write(path, title):
    S = [title]
    G = ("1H,,1H;,8Hsurfcore,13Hdata_more.igs,8Hsurfcore,3H0.1,32,38,6,308,15,8Hsurfcore,1.0,2,2HMM,1,1.0,"
         "15H20261216.120000,1.0E-6,1000.0,8Hsurfcore,8Hsurfcore,11,0,15H20261216.120000;")
    D, P = [], []
    for i, (etype, form, status, label, params, matrix) in enumerate(ents):
        de = 2 * i + 1
        text = ",".join([str(etype)] + [fmt(x) for x in params]) + ";"
        chunks = []
        while text:
            cut = 64
            if len(text) > cut:
                cut = text.rfind(",", 0, 64) + 1
            chunks.append(text[:cut])
            text = text[cut:]
        start = len(P) + 1
        for c in chunks:
            P.append(f"{c:<64}{de:>8}P{len(P) + 1:>7}")
        D.append(f"{etype:>8}{start:>8}{0:>8}{0:>8}{0:>8}{0:>8}{matrix:>8}{0:>8}{status:>8}D{de:>7}")
        D.append(f"{etype:>8}{0:>8}{0:>8}{len(chunks):>8}{form:>8}{'':>8}{'':>8}{label:>8}{0:>8}D{de + 1:>7}")
    Gl = [G[k:k + 72] for k in range(0, len(G), 72)]
    out = [f"{s:<72}S{k + 1:>7}" for k, s in enumerate(S)] + [f"{g:<72}G{k + 1:>7}" for k, g in enumerate(Gl)] + D + P
    out.append(f"S{len(S):>7}G{len(Gl):>7}D{len(D):>7}P{len(P):>7}{'':>40}T{1:>7}")
    with open(path, "w", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print(os.path.basename(path), len(ents), "entities")


write(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "surfcore", "tests", "data_more.igs"),
      "Surfcore test: 114, 140, 130, 106, 102, 116 and parts of B-splines")
