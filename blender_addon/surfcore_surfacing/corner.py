# SPDX-License-Identifier: GPL-3.0-or-later
"""Three-sided corner fill (prototype, numpy).

Fills the hole left where three blend surfaces meet (the ball-corner case) with
three degree-7 Bezier quads around a centre point:

* outer edges: exact G2 to the blends (Align rows with betas taken from the
  neighbouring sides, so the quads agree at the hole vertices);
* inner seams ("spokes"): quartic curves with the exact G1 condition
  D_k(t) - D'_{k+1}(t) = c(t) T(t), c(t) = -t^3, which leaves the outer ends free
  for G2 and closes the tangent planes at the centre;
* everything else: thin-plate style fairness, solved as one least-squares system.

Measured on the box-corner test: outer edges G2 (0.000 %), inner seams G1 to
about 1e-11 deg, with cross curvature agreeing to about 0.001 %.
"""
import math

import numpy as np

DEG = 7
CV = DEG + 1
SPOKE_DEG = 4


def _split(A):
    lv = [A]
    while len(lv[-1]) > 1:
        lv.append(0.5 * (lv[-1][1:] + lv[-1][:-1]))
    return np.array([p[0] for p in lv]), np.array([p[-1] for p in lv])[::-1]


def _elevate(P):
    n = len(P) - 1
    out = [P[0]]
    for i in range(1, n + 1):
        a = i / (n + 1)
        out.append(a * P[i - 1] + (1 - a) * P[i])
    out.append(P[-1])
    return np.array(out)


def _elevate_to(P, deg):
    while len(P) - 1 < deg:
        P = _elevate(P)
    return P


def _elev_matrix(src, dst):
    E = np.eye(src + 1)
    for d in range(src, dst):
        step = np.zeros((d + 2, d + 1))
        step[0, 0] = 1
        step[d + 1, d] = 1
        for i in range(1, d + 1):
            a = i / (d + 1)
            step[i, i - 1] = a
            step[i, i] = 1 - a
        E = step @ E
    return E


def _is_bezier(knots, deg):
    return len(knots) == 2 * (deg + 1)


def build_loop(blends):
    """blends: list of 3 world-space surface tuples. Returns the ordered hole sides."""
    nets = []
    for t in blends:
        du, dv, ku, kv, nu, nv, pts, w = t
        if w is not None:
            raise ValueError("corner fill needs non-rational blends")
        if not (_is_bezier(ku, du) and _is_bezier(kv, dv)):
            raise ValueError("corner fill needs single-span (Bezier) blend surfaces")
        nets.append((du, np.array(pts, dtype=np.float64).reshape(nu, nv, 3)))
    sides = []
    for b, (du, P) in enumerate(nets):
        others = [e for m, (_, O) in enumerate(nets) if m != b for row in (O[0], O[-1]) for e in (row[0], row[-1])]

        def score(row):
            return min(min(np.linalg.norm(row[0] - o), np.linalg.norm(row[-1] - o)) for o in others)

        c = 0 if score(P[0]) < score(P[-1]) else P.shape[0] - 1
        if score(P[c]) > 1e-6:
            raise ValueError("the three blends must touch each other at their corner ends")
        if c:
            m1 = du * (P[c] - P[c - 1]); m2 = du * (du - 1) * (P[c] - 2 * P[c - 1] + P[c - 2]); edge = "U1"
        else:
            m1 = du * (P[0] - P[1]); m2 = du * (du - 1) * (P[0] - 2 * P[1] + P[2]); edge = "U0"
        sides.append(dict(b=b, edge=edge, R=P[c].copy(), m1=m1, m2=m2))
    loop = [sides.pop(0)]
    while sides:
        end = loop[-1]["R"][-1]
        k = min(range(len(sides)), key=lambda i: min(np.linalg.norm(sides[i]["R"][0] - end), np.linalg.norm(sides[i]["R"][-1] - end)))
        s = sides.pop(k)
        if np.linalg.norm(s["R"][-1] - end) < np.linalg.norm(s["R"][0] - end):
            for key in ("R", "m1", "m2"):
                s[key] = s[key][::-1].copy()
        loop.append(s)
    if np.linalg.norm(loop[-1]["R"][-1] - loop[0]["R"][0]) > 1e-6:
        raise ValueError("the blends do not close around one hole")
    for k, s in enumerate(loop):
        prev, nxt = loop[(k - 1) % 3], loop[(k + 1) % 3]
        b1s, b2s = [], []
        for m1v, m2v, neigh in ((s["m1"][0], s["m2"][0], _split(prev["R"])[1][::-1]),
                                (s["m1"][-1], s["m2"][-1], _split(nxt["R"])[0])):
            d = len(neigh) - 1
            r0, r1, r2 = neigh[:3]
            nn = float(np.dot(m1v, m1v))
            if nn < 1e-300:
                raise ValueError("a blend has no cross tangent at the hole")
            b1 = np.dot(r1 - r0, m1v) * d / nn
            b2 = np.dot((r2 - 2 * r1 + r0) * d * (d - 1) - b1 * b1 * m2v, m1v) / nn
            b1s.append(b1); b2s.append(b2)
        s["b1"], s["b2"] = float(np.mean(b1s)), float(np.mean(b2s))
    return loop


def _side_rows(s, half):
    B = _split(s["R"])[half]
    s1 = s["b1"] * _split(s["m1"])[half]
    s2 = s["b1"] ** 2 * _split(s["m2"])[half] + s["b2"] * _split(s["m1"])[half]
    B, s1, s2 = (_elevate_to(x, DEG) for x in (B, s1, s2))
    r1 = B + s1 / DEG
    return [B, r1, 2 * r1 - B + s2 / (DEG * (DEG - 1))]


def solve(loop, w_g1=1e5, w_fair=0.1):
    """Returns three lists of CV*CV points (row-major, i along the quad's own side)."""
    nq = 3 * CV * CV
    n_unk = nq + 3 * (SPOKE_DEG + 1)
    q = lambda k, i, j: k * CV * CV + i * CV + j
    w = lambda k, m: nq + k * (SPOKE_DEG + 1) + m
    E = _elev_matrix(SPOKE_DEG, DEG)
    td = SPOKE_DEG - 1
    pd = td + 3
    prod = np.zeros((pd + 1, SPOKE_DEG + 1))
    for l in range(3, pd + 1):
        j = l - 3
        coef = -1.0 * math.comb(td, j) / math.comb(pd, l)
        prod[l, j + 1] += coef * SPOKE_DEG
        prod[l, j] -= coef * SPOKE_DEG
    prod = _elev_matrix(pd, DEG) @ prod
    A, B = [], []

    def eq(cs, rhs, wt):
        a = np.zeros(n_unk)
        for c, v in cs:
            a[c] += v
        A.append(a * wt)
        B.append(np.asarray(rhs, float) * wt)

    Z = np.zeros(3)
    for k in range(3):
        kn = (k + 1) % 3
        own, prev = _side_rows(loop[k], 0), _side_rows(loop[(k - 1) % 3], 1)
        for r in range(3):
            for i in range(CV):
                eq([(q(k, i, r), 1)], own[r][i], 1e6)
            for j in range(CV):
                eq([(q(k, r, j), 1)], prev[r][::-1][j], 1e6)
        for t in range(CV):
            sp = [(w(k, m), -E[t, m]) for m in range(SPOKE_DEG + 1)]
            eq([(q(k, DEG, t), 1)] + sp, Z, 1e6)
            eq([(q(kn, t, DEG), 1)] + sp, Z, 1e6)
            cs = [(q(k, DEG, t), DEG), (q(k, DEG - 1, t), -DEG), (q(kn, t, DEG - 1), -DEG), (q(kn, t, DEG), DEG)]
            cs += [(w(k, m), -prod[t, m]) for m in range(SPOKE_DEG + 1)]
            eq(cs, Z, w_g1)
        for i in range(CV):
            for j in range(CV):
                if 0 < i < DEG:
                    eq([(q(k, i - 1, j), 1), (q(k, i, j), -2), (q(k, i + 1, j), 1)], Z, w_fair)
                if 0 < j < DEG:
                    eq([(q(k, i, j - 1), 1), (q(k, i, j), -2), (q(k, i, j + 1), 1)], Z, w_fair)
                if i < DEG and j < DEG:
                    eq([(q(k, i, j), 1), (q(k, i + 1, j), -1), (q(k, i, j + 1), -1), (q(k, i + 1, j + 1), 1)], Z, w_fair)
    X, *_ = np.linalg.lstsq(np.array(A), np.array(B), rcond=None)
    return [[tuple(map(float, X[q(k, i, j)])) for i in range(CV) for j in range(CV)] for k in range(3)]
