# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_spline.igs: IGES conics not in standard position and a parametric spline curve.

    ELLROT   104 ellipse x'^2/25 + y'^2/4 = 1 turned 30 degrees and moved to (3, 4), at z 2, from angle 0 to 90
    PARAROT  104 parabola y' = x'^2 / 4 turned -40 degrees and moved to (10, -5), x' from -2 to 3
    HYPROT   104 hyperbola x'^2/4 - y'^2/9 = 1 turned 15 degrees and moved to (-20, 0), right branch, y' from -3 to 6
    SPL112   112 parametric spline: two cubic segments on breakpoints 0, 2, 5 (X, Y, Z polynomials in s = u - T(i))

    python dev/make_iges_spline.py
"""
import math
import os

ents = []


def add(etype, params, form=0, status="00000000", label=""):
    ents.append((etype, form, status, label, params))
    return 2 * len(ents) - 1


def general(A, C, D, E, F, th, cx, cy):
    """A x'^2 + C y'^2 + D x' + E y' + F = 0 in a frame turned by th about (cx, cy): the file's A..F (x, y)."""
    c, s = math.cos(th), math.sin(th)
    # x' = c (x - cx) + s (y - cy), y' = -s (x - cx) + c (y - cy)
    # write x' = p1 x + q1 y + r1, y' = p2 x + q2 y + r2
    p1, q1, r1 = c, s, -(c * cx + s * cy)
    p2, q2, r2 = -s, c, -(-s * cx + c * cy)
    a = A * p1 * p1 + C * p2 * p2
    b = 2 * (A * p1 * q1 + C * p2 * q2)
    cc = A * q1 * q1 + C * q2 * q2
    d = 2 * (A * p1 * r1 + C * p2 * r2) + D * p1 + E * p2
    e = 2 * (A * q1 * r1 + C * q2 * r2) + D * q1 + E * q2
    f = A * r1 * r1 + C * r2 * r2 + D * r1 + E * r2 + F
    return a, b, cc, d, e, f


def to_file(xp, yp, th, cx, cy):
    c, s = math.cos(th), math.sin(th)
    return cx + c * xp - s * yp, cy + s * xp + c * yp


th = math.radians(30)
co = general(1 / 25, 1 / 4, 0, 0, -1, th, 3, 4)
p0 = to_file(5, 0, th, 3, 4)
p1 = to_file(0, 2, th, 3, 4)
add(104, [*co, 2.0, *p0, *p1], form=1, label="ELLROT")

th = math.radians(-40)
co = general(1, 0, 0, -4, 0, th, 10, -5)      # x'^2 - 4 y' = 0
p0 = to_file(-2, 1, th, 10, -5)
p1 = to_file(3, 9 / 4, th, 10, -5)
add(104, [*co, 0.0, *p0, *p1], form=3, label="PARAROT")

th = math.radians(15)
co = general(1 / 4, -1 / 9, 0, 0, -1, th, -20, 0)
ya, yb = -3.0, 6.0
p0 = to_file(2 * math.sqrt(1 + ya * ya / 9), ya, th, -20, 0)
p1 = to_file(2 * math.sqrt(1 + yb * yb / 9), yb, th, -20, 0)
add(104, [*co, 0.0, *p0, *p1], form=2, label="HYPROT")

# 112: segment 1 on [0, 2]: X = 1 + s, Y = s^2, Z = 0.5 s^3; segment 2 on [2, 5] continues from (3, 4, 4)
seg = [(1, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0.5), (3, 1, 0, 0.1, 4, 4, 1, 0, 4, 6, 3, -0.2)]
T = [0.0, 2.0, 5.0]
prm = [3, 2, 3, 2, *T]
for sg in seg:
    prm += list(map(float, sg))
# terminal point values (X, Y, Z and their derivatives / factorials at the end): not used by readers
prm += [0.0] * 12
add(112, prm, label="SPL112")


def fmt(x):
    return repr(float(x)) if isinstance(x, float) else str(x)


S = ["Surfcore test: IGES conics not in standard position, a 112 spline"]
G = ("1H,,1H;,8Hsurfcore,15Hdata_spline.igs,8Hsurfcore,3H0.1,32,38,6,308,15,8Hsurfcore,1.0,2,2HMM,1,1.0,"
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
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "surfcore", "tests", "data_spline.igs")
with open(path, "w", newline="\n") as f:
    f.write("\n".join(out) + "\n")
print(path, len(ents), "entities")
