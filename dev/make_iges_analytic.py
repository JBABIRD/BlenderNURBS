# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_analytic.igs: one B-rep shell (514) of five faces (510) on IGES 5.3's analytic
surfaces, edges as exact rational arcs (126) and lines (110):

    SPHERE   196 form 0, centre (0, 0, 0), r 10: the north cap above latitude 45 degrees (one circle edge)
    CYL      192 form 1, axis z through (50, 0, 0), r 10, ref. x: angles 0..180, z 0..20
    CONE     194 form 1, (150, 0, 0), axis z, r 10, semi-angle 20 degrees: angles 0..90, height 0..10
    TORUS    198 form 1, (100, 0, 0), axis z, R 20, r 5: theta 0..90, phi 0..90
    PLANE    190 form 0, (0, 100, 0), normal z: the square 0..20 x 100..120

    python dev/make_iges_analytic.py
"""
import math
import os

ents = []      # (type, form, status, label, params)
DEP = "00010000"   # dependent


def add(etype, params, form=0, status=DEP, label=""):
    ents.append((etype, form, status, label, params))
    return 2 * len(ents) - 1


def pt(x, y, z):
    return add(116, [x, y, z])


def dr(x, y, z):
    return add(123, [x, y, z])


def V(*a):
    return list(map(float, a))


def arc(c, e1, e2, r, a0, a1):
    """Rational quadratic arc (126) about c in the plane of unit vectors e1, e2, a0..a1 (radians), at most 90 deg
    per piece; returns (DE, start point, end point)."""
    n = max(1, math.ceil(abs(a1 - a0) / (math.pi / 2) - 1e-9))
    d = (a1 - a0) / n
    wm = math.cos(d / 2)
    P, W = [], []

    def at(a, s=1.0):
        return [c[k] + s * r * (math.cos(a) * e1[k] + math.sin(a) * e2[k]) for k in range(3)]

    for k in range(n):
        a = a0 + d * k
        if k == 0:
            P.append(at(a)); W.append(1.0)
        P.append(at(a + d / 2, 1 / wm)); W.append(wm)
        P.append(at(a + d)); W.append(1.0)
    K = len(P) - 1
    knots = [0.0] * 3 + [kk / n for kk in range(1, n) for _ in (0, 1)] + [1.0] * 3
    prm = [K, 2, 0, 0, 0, 0] + knots + W + [x for p in P for x in p] + [0.0, 1.0, 0.0, 0.0, 0.0]
    return add(126, prm), P[0], P[-1]


def line(a, b):
    return add(110, [*a, *b]), list(a), list(b)


faces = []   # (surface DE, [edge (DE, start, end)], label)
X, Y, Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)

# sphere cap: the circle at latitude 45, counter-clockwise seen from +z (the face to its left: the cap)
r45 = 10 * math.cos(math.pi / 4)
s = add(196, [pt(0, 0, 0), 10.0], label="SPHERE")
faces.append((s, [arc((0, 0, 10 * math.sin(math.pi / 4)), X, Y, r45, 0, 2 * math.pi)], "SPHERE"))

# half cylinder
s = add(192, [pt(50, 0, 0), dr(0, 0, 1), 10.0, dr(1, 0, 0)], form=1)
faces.append((s, [arc((50, 0, 0), X, Y, 10, 0, math.pi), line((40, 0, 0), (40, 0, 20)),
                  arc((50, 0, 20), X, Y, 10, math.pi, 0), line((60, 0, 20), (60, 0, 0))], "CYL"))

# cone quarter
t20 = math.tan(math.radians(20))
s = add(194, [pt(150, 0, 0), dr(0, 0, 1), 10.0, 20.0, dr(1, 0, 0)], form=1)
r2 = 10 + 10 * t20
faces.append((s, [arc((150, 0, 0), X, Y, 10, 0, math.pi / 2), line((150, 10, 0), (150, r2, 10)),
                  arc((150, 0, 10), X, Y, r2, math.pi / 2, 0), line((150 + r2, 0, 10), (160, 0, 0))], "CONE"))

# torus patch
s = add(198, [pt(100, 0, 0), dr(0, 0, 1), 20.0, 5.0, dr(1, 0, 0)], form=1)
faces.append((s, [arc((100, 0, 0), X, Y, 25, 0, math.pi / 2),                # phi 0: theta 0 -> 90
                  arc((100, 20, 0), Y, Z, 5, 0, math.pi / 2),                # theta 90: phi 0 -> 90
                  arc((100, 0, 5), X, Y, 20, math.pi / 2, 0),                # phi 90: theta 90 -> 0
                  arc((120, 0, 0), X, Z, 5, math.pi / 2, 0)], "TORUS"))      # theta 0: phi 90 -> 0

# plane square
s = add(190, [pt(0, 100, 0), dr(0, 0, 1)])
sq = [(0, 100, 0), (20, 100, 0), (20, 120, 0), (0, 120, 0)]
faces.append((s, [line(sq[k], sq[(k + 1) % 4]) for k in range(4)], "PLANE"))

# vertices (502), edges (504), loops (508), faces (510), shell (514)
verts = []


def vid(p):
    for k, q in enumerate(verts):
        if max(abs(a - b) for a, b in zip(p, q)) < 1e-9:
            return k + 1
    verts.append(p)
    return len(verts)


edge_rows = []
for _, edges, _ in faces:
    for e in edges:
        edge_rows.append((e[0], vid(e[1]), vid(e[2])))
vl_params = [len(verts)] + [x for p in verts for x in p]
vl = add(502, vl_params, form=1)
el = add(504, [len(edge_rows)] + [x for (c, a, b) in edge_rows for x in (c, vl, a, vl, b)], form=1)
face_des = []
k = 0
for srf, edges, label in faces:
    uses = []
    for _ in edges:
        k += 1
        uses += [0, el, k, 1, 0]
    lp = add(508, [len(edges)] + uses, form=1)
    face_des.append(add(510, [srf, 1, 1, lp], form=1, label=label))
add(514, [len(face_des)] + [x for f in face_des for x in (f, 1)], form=2, status="00000000", label="ANALYTIC")


def fmt(x):
    return repr(float(x)) if isinstance(x, float) else str(x)


S = ["Surfcore test: IGES 5.3 analytic B-rep faces (190 - 198)"]
G = ("1H,,1H;,8Hsurfcore,17Hdata_analytic.igs,8Hsurfcore,3H0.1,32,38,6,308,15,8Hsurfcore,1.0,2,2HMM,1,1.0,"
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
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "surfcore", "tests", "data_analytic.igs")
with open(path, "w", newline="\n") as f:
    f.write("\n".join(out) + "\n")
print(path, len(ents), "entities,", len(faces), "faces")
