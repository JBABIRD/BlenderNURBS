# SPDX-License-Identifier: GPL-3.0-or-later
"""Subdiv Align Curve / Surface as recorded in Alias 2027.1 (alias_check/subdiv_align_2027.json) against the rule: python dev/rec_subdiv_align.py
Control Cage: each picked point goes to its target (nearest point / Uniform: equal steps along the curve / along an axis). Limit Surface: the
points are moved so that their limit positions are the targets. Units: cm, as recorded."""
import json, os
import numpy as np

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "alias_check", "subdiv_align_2027.json")))


def basis(k, d, t, n):
    t = min(max(t, k[d]), k[n])
    N = np.array([1.0 if k[i] <= t < k[i + 1] else 0.0 for i in range(len(k) - 1)])
    if t >= k[n]:
        N[:] = 0
        N[n - 1] = 1
    for e in range(1, d + 1):
        N = np.array([(0 if k[i + e] == k[i] else (t - k[i]) / (k[i + e] - k[i]) * N[i])
                      + (0 if k[i + e + 1] == k[i + 1] else (k[i + e + 1] - t) / (k[i + e + 1] - k[i + 1]) * N[i + 1]) for i in range(len(N) - 1)])
    return N


def bezier(d, t):
    from math import comb
    return np.array([comb(d, i) * t ** i * (1 - t) ** (d - i) for i in range(d + 1)])


K, CP = [0, 0, 0, 0, 1, 2, 2, 2, 2], np.array(D["curve"])
curve = lambda t: basis(K, 3, t, 5) @ CP
g = np.array([[i / 5, j / 5] for i in range(6) for j in range(6)])
five = lambda u, v: bezier(5, u) @ SP[..., :].transpose(2, 0, 1) @ bezier(5, v)
SP = np.array([[(10 * u, 20 + 8 * v, 1.5 * np.sin(3 * u) * np.cos(2.5 * v)) for v in np.linspace(0, 1, 6)] for u in np.linspace(0, 1, 6)])


def nearest(f, p, lo, hi, n):
    """nearest point of f to p: a grid, refined"""
    lo, hi = np.array(lo, float), np.array(hi, float)
    a, b = lo.copy(), hi.copy()
    for _ in range(14):
        G = np.stack(np.meshgrid(*[np.linspace(x, y, n) for x, y in zip(a, b)], indexing="ij"), -1).reshape(-1, len(lo))
        q = G[np.argmin([np.linalg.norm(f(*t) - p) for t in G])]
        h = (b - a) / (n - 1) * 1.5
        a, b = np.maximum(lo, q - h), np.minimum(hi, q + h)
    return f(*q)


def limit(P):
    """limit positions of a border's points (ends: corners)"""
    L = P.copy()
    L[1:-1] = (P[:-2] + 4 * P[1:-1] + P[2:]) / 6
    return L


def along(n, arc):
    if not arc:
        return np.array([curve(2 * i / (n - 1)) for i in range(n)])
    t = np.linspace(0, 2, 40001)
    P = np.array([curve(x) for x in t[::20]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    return np.array([curve(np.interp(x, s, t[::20])) for x in np.linspace(0, s[-1], n)])


to_curve = lambda P: np.array([nearest(curve, p, [0], [2], 41) for p in P])
to_srf = lambda P: np.array([nearest(five, p, [0, 0], [1, 1], 9) for p in P])


def down(P):
    """along Z: v from y, u from x (both linear in this surface)"""
    return np.array([five(p[0] / 10, (p[1] - 20) / 8) for p in P])


if __name__ == "__main__":
    bad = 0
    for name, r in D["results"].items():
        P0, P = np.array(D["points"][r["points"]]), np.array(r["after"])
        have = limit(P) if r["align"] == "limit" else P
        f = {"closest": to_curve if r["target"] == "curve" else to_srf, "z": down, "uniform": lambda x: along(len(x), False),
             "uniform arc": lambda x: along(len(x), True)}[r["projection"]]
        out = {"cage points": f(P0), "limit points": f(limit(P0))}
        d = {k: 10 * np.linalg.norm(have - T, axis=1).max() for k, T in out.items()}
        print(f"{name:28s} largest distance to the targets, mm:", ", ".join(f"{k} {v:.5f}" for k, v in d.items()))
        bad += min(d.values()) > 0.002
    print("all within 0.002 mm" if not bad else f"{bad} do not follow the rule")
