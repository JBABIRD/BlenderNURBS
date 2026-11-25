# SPDX-License-Identifier: Apache-2.0
"""Ball corner, degree 7: three 7x7 Bezier quads around a centre point.

Outer edges: exact G2 rows from the edge blends (degree-elevated 5 -> 7).
Spokes (inner seams): quartic curves (degree-elevated to 7); exact G1 condition
    D_k(t) - D'_{k+1}(t) = c(t) T(t),  c(t) = -t^3,
whose product has degree 6 <= 7, and c = c' = c'' = 0 at the outer end where the
blends already make the neighbouring quads continue each other.
"""
import math
import subprocess
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from corner_lab import build_loop, load_blends, split  # noqa: E402

N = 7            # degree
C = N + 1        # CVs per side


def elevate(P):
    n = len(P) - 1
    Q = [P[0]]
    for i in range(1, n + 1):
        a = i / (n + 1)
        Q.append(a * P[i - 1] + (1 - a) * P[i])
    Q.append(P[-1])
    return np.array(Q)


def elevate_to(P, deg):
    while len(P) - 1 < deg:
        P = elevate(P)
    return P


def elev_matrix(src_deg, dst_deg):
    """Matrix E with elevated = E @ original (per coordinate)."""
    E = np.eye(src_deg + 1)
    for d in range(src_deg, dst_deg):
        step = np.zeros((d + 2, d + 1))
        step[0, 0] = 1
        step[d + 1, d] = 1
        for i in range(1, d + 1):
            a = i / (d + 1)
            step[i, i - 1] = a
            step[i, i] = 1 - a
        E = step @ E
    return E


def side_rows(s, half):
    """Rows 0..2 (each C points) of a degree-7 quad along half `half` of side s."""
    B = split(s["R"])[half]
    s1 = s["b1"] * split(s["m1"])[half]
    s2 = s["b1"] ** 2 * split(s["m2"])[half] + s["b2"] * split(s["m1"])[half]
    B, s1, s2 = (elevate_to(x, N) for x in (B, s1, s2))
    r0 = B
    r1 = r0 + s1 / N
    r2 = 2 * r1 - r0 + s2 / (N * (N - 1))
    return [r0, r1, r2]


def solve(loop, w_g1=1e5, w_fair=1.0, w_rows=(1e6, 1e6, 1e6), spoke_deg=4):
    nq = 3 * C * C
    nw = 3 * (spoke_deg + 1)
    n_unk = nq + nw
    q = lambda k, i, j: k * C * C + i * C + j
    w = lambda k, m: nq + k * (spoke_deg + 1) + m
    E = elev_matrix(spoke_deg, N)                         # spoke -> degree 7
    # c(t) T(t): T has degree spoke_deg-1 with CVs spoke_deg*(W[m+1]-W[m]); c = -t^3 (Bernstein [0,0,0,-1])
    td = spoke_deg - 1
    pd = td + 3
    prod = np.zeros((pd + 1, spoke_deg + 1))             # product CVs as combination of W
    for l in range(3, pd + 1):
        j = l - 3
        coef = -1.0 * math.comb(3, 3) * math.comb(td, j) / math.comb(pd, l)
        prod[l, j + 1] += coef * spoke_deg
        prod[l, j] -= coef * spoke_deg
    prod = elev_matrix(pd, N) @ prod                     # -> degree 7, rows t = 0..7
    rows = [None] * 3
    for k in range(3):
        rows[k] = (side_rows(loop[k], 0), side_rows(loop[(k - 1) % 3], 1))
    Ar, Br = [], []

    def eq(cs, rhs, wt):
        if wt <= 0:
            return
        a = np.zeros(n_unk)
        for c, v in cs:
            a[c] += v
        Ar.append(a * wt)
        Br.append(np.asarray(rhs, float) * wt)

    Z = np.zeros(3)
    for k in range(3):
        kn = (k + 1) % 3
        own, prev = rows[k]
        for r in range(3):
            for i in range(C):
                eq([(q(k, i, r), 1)], own[r][i], w_rows[r])
            for j in range(C):
                eq([(q(k, r, j), 1)], prev[r][::-1][j], w_rows[r])
        for t in range(C):
            # spoke k (quartic, elevated) is column i=7 of Q_k and row j=7 of Q_{k+1}
            sp = [(w(k, m), -E[t, m]) for m in range(spoke_deg + 1)]
            eq([(q(k, N, t), 1)] + sp, Z, 1e6)
            eq([(q(kn, t, N), 1)] + sp, Z, 1e6)
            # exact G1: N(Q_k[7]-Q_k[6]) - N(Q_{k+1}[t][6]-Q_{k+1}[t][7]) - (cT)_t = 0
            cs = [(q(k, N, t), N), (q(k, N - 1, t), -N), (q(kn, t, N - 1), -N), (q(kn, t, N), N)]
            cs += [(w(k, m), -prod[t, m]) for m in range(spoke_deg + 1)]
            eq(cs, Z, w_g1)
        for i in range(C):
            for j in range(C):
                if 0 < i < N:
                    eq([(q(k, i - 1, j), 1), (q(k, i, j), -2), (q(k, i + 1, j), 1)], Z, w_fair)
                if 0 < j < N:
                    eq([(q(k, i, j - 1), 1), (q(k, i, j), -2), (q(k, i, j + 1), 1)], Z, w_fair)
                if i < N and j < N:
                    eq([(q(k, i, j), 1), (q(k, i + 1, j), -1), (q(k, i, j + 1), -1), (q(k, i + 1, j + 1), 1)], Z, w_fair)
    X, *_ = np.linalg.lstsq(np.array(Ar), np.array(Br), rcond=None)
    return X[:nq].reshape(3, C * C, 3)


def measure(exe, loop, quads, path="/tmp/quads7.txt"):
    with open(path, "w") as f:
        for k in range(3):
            km = (k - 1) % 3
            f.write(f"{k} V0 {loop[k]['b']} {loop[k]['edge']}\n")
            f.write(f"{k} U0 {loop[km]['b']} {loop[km]['edge']}\n")
        f.write(f"{C}\n")
        for qd in quads:
            for p in qd:
                f.write(f"{float(p[0])!r} {float(p[1])!r} {float(p[2])!r}\n")
    return subprocess.run([exe, "measure", path], capture_output=True, text=True, check=True).stdout.strip()


if __name__ == "__main__":
    exe = sys.argv[1]
    loop = build_loop(load_blends(exe))
    for wg in (1e3, 1e5, 1e6):
        for fair in (1.0, 0.1):
            print(f"degree 7, w_g1={wg:.0e}, fair={fair}: ", measure(exe, loop, solve(loop, w_g1=wg, w_fair=fair)))
