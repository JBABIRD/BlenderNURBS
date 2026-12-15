# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_seam.igs: B-rep faces (510) on a cylinder that closes on itself (a 128 surface: u the
height 0 .. 10, v once round, radius 10, the seam at angle 0, x = 10, y = 0), with no parameter-space curves: the
reader projects the model curves (as Inventor's B-rep files, speedWay.igs).

    SEAMX   a patch across the seam: angles -30 .. 30 degrees, z 2 .. 8 (cut into two parts at the seam)
    BAND    a band z 3 .. 7: two full circles and the seam line between them, used up and down
    WHOLE   one loop: the seam line z 0 .. 10 up and down (encloses nothing: the face is the whole surface)

    python dev/make_iges_seam.py
"""
import math
import os

ents = []
R = 10.0
S2 = math.sqrt(0.5)


def add(etype, params, form=0, status="00000000", label=""):
    ents.append((etype, form, status, label, params))
    return 2 * len(ents) - 1


def circle_cvs(z):
    """A full circle at height z as 4 rational quadratic quarters: 9 CVs from angle 0, weights."""
    pts, ws = [], []
    for k in range(9):
        a = math.radians(45 * k)
        r = R if k % 2 == 0 else R / S2
        pts.append((r * math.cos(a), r * math.sin(a), z))
        ws.append(1.0 if k % 2 == 0 else S2)
    return pts, ws


VKN = [0, 0, 0, 0.5 * math.pi, 0.5 * math.pi, math.pi, math.pi, 1.5 * math.pi, 1.5 * math.pi, 2 * math.pi, 2 * math.pi, 2 * math.pi]


def b126(deg, knots, pts, ws, t0, t1, label=""):
    k = len(pts) - 1
    planar = 1 if len({p[2] for p in pts}) == 1 else 0
    prm = [k, deg, planar, 0, 0 if any(w != 1 for w in ws) else 1, 0, *knots, *ws]
    for p in pts:
        prm += list(p)
    prm += [t0, t1, 0.0, 0.0, 1.0 if planar else 0.0]
    return add(126, prm, label=label)


def line(a, b):
    return b126(1, [0.0, 0.0, 1.0, 1.0], [a, b], [1.0, 1.0], 0.0, 1.0)


def arc(z, a0, a1):
    """One rational quadratic arc from angle a0 to a1 (degrees, under 180) at height z."""
    t0, t1 = math.radians(a0), math.radians(a1)
    h = (t1 - t0) / 2
    m = (t0 + t1) / 2
    pts = [(R * math.cos(t0), R * math.sin(t0), z), (R / math.cos(h) * math.cos(m), R / math.cos(h) * math.sin(m), z),
           (R * math.cos(t1), R * math.sin(t1), z)]
    return b126(2, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0], pts, [1.0, math.cos(h), 1.0], 0.0, 1.0)


def circle(z):
    pts, ws = circle_cvs(z)
    return b126(2, VKN, pts, ws, 0.0, 2 * math.pi)


# the surface: u (first index, fastest) the height, v the angle
prm = [1, 8, 1, 2, 0, 1, 0, 0, 0, 0.0, 0.0, 10.0, 10.0, *VKN]
ring, wring = circle_cvs(0.0)
w = []
cv = []
for j in range(9):
    for i in range(2):
        w.append(wring[j])
        x, y, _ = ring[j]
        cv += [x, y, 10.0 * i]
prm += w + cv + [0.0, 10.0, 0.0, 2 * math.pi]
srf = add(128, prm, label="CYL")


def pt(a, z):
    t = math.radians(a)
    return (R * math.cos(t), R * math.sin(t), z)


def face(label, uses):
    """uses: (curve DE, forward). One edge list (504) for the face's distinct curves, one loop, one face."""
    curves = []
    for c, _ in uses:
        if c not in curves:
            curves.append(c)
    vl = add(502, [1, 0.0, 0.0, 0.0])
    el = add(504, [len(curves)] + sum([[c, vl, 1, vl, 1] for c in curves], []))
    loop = add(508, [len(uses)] + sum([[0, el, curves.index(c) + 1, 1 if f else 0, 0] for c, f in uses], []))
    return add(510, [srf, 1, 1, loop], label=label)


# SEAMX: arc z 2 from -30 to 30, line up at 30, arc z 8 back, line down at -30
a_lo, a_hi = arc(2.0, -30, 30), arc(8.0, -30, 30)
l_r, l_l = line(pt(30, 2.0), pt(30, 8.0)), line(pt(-30, 2.0), pt(-30, 8.0))
face("SEAMX", [(a_lo, True), (l_r, True), (a_hi, False), (l_l, False)])
# BAND: circle z 3 (angle 0 round to 360), seam line up, circle z 7 back, seam line down
c3, c7 = circle(3.0), circle(7.0)
s37 = line(pt(0, 3.0), pt(0, 7.0))
face("BAND", [(c3, True), (s37, True), (c7, False), (s37, False)])
# WHOLE: the seam line z 0 .. 10 up and down
s010 = line(pt(0, 0.0), pt(0, 10.0))
face("WHOLE", [(s010, True), (s010, False)])


def fmt(x):
    return repr(float(x)) if isinstance(x, float) else str(x)


S = ["Surfcore test: B-rep faces on a closed cylinder (seam crossing, band, whole)"]
G = ("1H,,1H;,8Hsurfcore,13Hdata_seam.igs,8Hsurfcore,3H0.1,32,38,6,308,15,8Hsurfcore,1.0,2,2HMM,1,1.0,"
     "15H20261215.120000,1.0E-6,1000.0,8Hsurfcore,8Hsurfcore,11,0,15H20261215.120000;")
D, P = [], []
for i, (etype, form, status, label, params) in enumerate(ents):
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
    D.append(f"{etype:>8}{start:>8}{0:>8}{0:>8}{0:>8}{0:>8}{0:>8}{0:>8}{status:>8}D{de:>7}")
    D.append(f"{etype:>8}{0:>8}{0:>8}{len(chunks):>8}{form:>8}{'':>8}{'':>8}{label:>8}{0:>8}D{de + 1:>7}")
Gl = [G[k:k + 72] for k in range(0, len(G), 72)]
out = [f"{s:<72}S{k + 1:>7}" for k, s in enumerate(S)] + [f"{g:<72}G{k + 1:>7}" for k, g in enumerate(Gl)] + D + P
out.append(f"S{len(S):>7}G{len(Gl):>7}D{len(D):>7}P{len(P):>7}{'':>40}T{1:>7}")
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "surfcore", "tests", "data_seam.igs")
with open(path, "w", newline="\n") as f:
    f.write("\n".join(out) + "\n")
print(path, len(ents), "entities")
