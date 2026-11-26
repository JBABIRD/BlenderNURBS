# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_brep.igs with Surfcore's IGES writer: two B-rep shells, a closed cube
(six planes, two of them with their normals inside) and a closed can (a cylinder, one rational
surface with its seam, and two square caps trimmed round). Used by surfcore/tests/iges_read.rs and
the reader fuzz test.   python dev/make_brep_testfile.py"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "blender_addon", "surfcore_surfacing"))
import iges_write  # noqa: E402


def basis(knots, deg, i, t):
    """Cox-de Boor basis N_i,deg(t), right end included."""
    if deg == 0:
        if knots[i] <= t < knots[i + 1]:
            return 1.0
        if t == knots[-1] and knots[i] < t == knots[i + 1]:
            return 1.0
        return 0.0
    a = 0.0 if knots[i + deg] == knots[i] else (t - knots[i]) / (knots[i + deg] - knots[i]) * basis(knots, deg - 1, i, t)
    b = 0.0 if knots[i + deg + 1] == knots[i + 1] else \
        (knots[i + deg + 1] - t) / (knots[i + deg + 1] - knots[i + 1]) * basis(knots, deg - 1, i + 1, t)
    return a + b


def point(s, u, v):
    du, dv, ku, kv, nu, nv, pts, w = s
    num, den = np.zeros(3), 0.0
    for i in range(nu):
        bu = basis(ku, du, i, u)
        if bu == 0.0:
            continue
        for j in range(nv):
            b = bu * basis(kv, dv, j, v) * (w[i * nv + j] if w else 1.0)
            num += b * np.asarray(pts[i * nv + j])
            den += b
    return num / den


def evaluate(s, uvs):
    P, N = [], []
    (u0, u1), (v0, v1) = (s[2][s[0]], s[2][-s[0] - 1]), (s[3][s[1]], s[3][-s[1] - 1])
    hu, hv = (u1 - u0) * 1e-6, (v1 - v0) * 1e-6
    for u, v in uvs:
        p = point(s, u, v)
        ua, ub = max(u0, u - hu), min(u1, u + hu)
        va, vb = max(v0, v - hv), min(v1, v + hv)
        su = (point(s, ub, v) - point(s, ua, v)) / (ub - ua)
        sv = (point(s, u, vb) - point(s, u, va)) / (vb - va)
        n = np.cross(su, sv)
        P.append(tuple(p))
        N.append(tuple(n / (np.linalg.norm(n) or 1.0)))
    return P, N


def bilinear(O, A, B):
    O, A, B = map(np.asarray, (O, A, B))
    pts = [tuple(O + i * A + j * B) for i in (0, 1) for j in (0, 1)]
    return (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None)


def cylinder(r, h):
    c = math.sqrt(0.5)
    ring = [(1, 0, 1), (1, 1, c), (0, 1, 1), (-1, 1, c), (-1, 0, 1), (-1, -1, c), (0, -1, 1), (1, -1, c), (1, 0, 1)]
    pts, w = [], []
    for x, y, wt in ring:
        for z in (0.0, h):
            pts.append((r * x, r * y, z))
            w.append(wt)
    ku = [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1]
    return (2, 1, [float(k) for k in ku], [0.0, 0.0, 1.0, 1.0], 9, 2, pts, w)


def main():
    s = 10.0
    cube = [((0, 0, 0), (0, s, 0), (s, 0, 0)), ((0, 0, s), (0, s, 0), (s, 0, 0)),   # top: normal inside
            ((0, 0, 0), (s, 0, 0), (0, 0, s)), ((0, s, 0), (s, 0, 0), (0, 0, s)),   # y = s: normal inside
            ((0, 0, 0), (0, 0, s), (0, s, 0)), ((s, 0, 0), (0, s, 0), (0, 0, s))]
    objects = [{"kind": "surface", "geom": bilinear(*f), "name": f"cube_{k}", "level": 0, "color": None,
                "hidden": False, "key": None, "shell": "cube"} for k, f in enumerate(cube)]
    r, h, n = 10.0, 20.0, 48
    circ = [(0.5 + 0.5 * math.cos(2 * math.pi * k / n), 0.5 + 0.5 * math.sin(2 * math.pi * k / n)) for k in range(n)]
    can = [("can_side", "surface", cylinder(r, h), None),
           ("can_bottom", "trimmed", bilinear((-r + 30, -r, 0), (2 * r, 0, 0), (0, 2 * r, 0)), [circ]),
           ("can_top", "trimmed", bilinear((-r + 30, -r, h), (2 * r, 0, 0), (0, 2 * r, 0)), [circ])]
    side = can[0][2]
    side = (*side[:6], [(x + 30, y, z) for x, y, z in side[6]], side[7])
    can[0] = ("can_side", "surface", side, None)
    for name, kind, g, loops in can:
        objects.append({"kind": kind, "geom": g, "loops": loops, "name": name, "level": 0, "color": None,
                        "hidden": False, "key": None, "shell": "can"})
    rep = {}
    out = os.path.join(HERE, "..", "surfcore", "tests", "data_brep.igs")
    iges_write.write_iges(out, objects=objects, evaluate=evaluate, shell_tol=0.05, report=rep,
                          timestamp="20261126.120000", author="surfcore", organization="")
    print(out, rep["shells"])


if __name__ == "__main__":
    main()
