# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of subdnurbs.py without Blender (numpy only): python dev/test_subdnurbs.py"""
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blender_addon", "surfcore_surfacing"))
import subdnurbs as sn                                                   # noqa: E402

BAD = []


def check(name, ok, *numbers):
    print("  ok  " if ok else "FAILED", name, *numbers)
    if not ok:
        BAD.append(name)


def evaluate(S, us, vs):
    du, dv, ku, kv, X = S

    def basis(p, k, ts, n):
        B = np.zeros((len(ts), n))
        for r, t in enumerate(ts):
            s = min(max(int(np.searchsorted(k, t, side="right")) - 1, p), n - 1)
            N = [1.0]
            for d in range(1, p + 1):
                M = [0.0] * (d + 1)
                for i in range(d):
                    a, b = k[s + 1 + i - d], k[s + 1 + i]
                    M[i] += N[i] / (b - a) * (b - t)
                    M[i + 1] += N[i] / (b - a) * (t - a)
                N = M
            B[r, s - p:s + 1] = N
        return B
    return np.einsum("ai,bj,ijk->abk", basis(du, ku, us, X.shape[0]), basis(dv, kv, vs, X.shape[1]), X)


def grid(n, m, f):
    V = [(i, j, f(i, j)) for i in range(n) for j in range(m)]
    F = [[i * m + j, (i + 1) * m + j, (i + 1) * m + j + 1, i * m + j + 1] for i in range(n - 1) for j in range(m - 1)]
    return np.array(V, float), F


def cube(k):
    """a cube of k x k quads a side"""
    ids, V, F = {}, [], []

    def at(p):
        if p not in ids:
            ids[p] = len(V)
            V.append([2.0 * x / k - 1.0 for x in p])
        return ids[p]
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for side in (0, k):
            for i in range(k):
                for j in range(k):
                    q = []
                    for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        p = [0, 0, 0]
                        p[a], p[b], p[c] = side, i + di, j + dj
                        q.append(at(tuple(p)))
                    F.append(q if side else q[::-1])
    return np.array(V), F


def limit_cloud(V, F, creases=None, smooth=False, levels=4):
    m = sn.Mesh(V, F, creases, None, smooth)
    return sn.samples(m, np.arange(len(F)), levels)


def alias_cages():
    """The five cages converted in Alias 2027.1 (cm; alias_check/SURFACE_FROM_SUBDIV_2027.md)."""
    def sheet(n, s):
        v = [(i*s, j*s, 1.2*math.sin(i*s*0.35)+0.8*math.cos(j*s*0.3+i*s*0.1)) for j in range(n+1) for i in range(n+1)]
        return v, [(j*(n+1)+i, j*(n+1)+i+1, j*(n+1)+i+n+2, j*(n+1)+i+n+1) for j in range(n) for i in range(n)]
    def box(n, s):
        idx = {}; v = []; f = []
        def p(i, j, k):
            if (i, j, k) not in idx:
                idx[(i, j, k)] = len(v); v.append((i*s, j*s*1.2, k*s*0.8))
            return idx[(i, j, k)]
        for a in range(n):
            for b in range(n):
                f += [(p(a,b,0),p(a,b+1,0),p(a+1,b+1,0),p(a+1,b,0)), (p(a,b,n),p(a+1,b,n),p(a+1,b+1,n),p(a,b+1,n)),
                      (p(a,0,b),p(a+1,0,b),p(a+1,0,b+1),p(a,0,b+1)), (p(a,n,b),p(a,n,b+1),p(a+1,n,b+1),p(a+1,n,b)),
                      (p(0,a,b),p(0,a,b+1),p(0,a+1,b+1),p(0,a+1,b)), (p(n,a,b),p(n,a+1,b),p(n,a+1,b+1),p(n,a,b+1))]
        return v, f
    def star(m, rings, s):
        idx = {}; v = []; f = []
        def p(q, i, j):
            key = ("c",) if i == 0 and j == 0 else (q % m, i, 0) if j == 0 else ((q+1) % m, j, 0) if i == 0 else (q % m, i, j)
            if key not in idx:
                a0 = 2*math.pi*q/m; a1 = 2*math.pi*(q+1)/m
                x = s*(i*math.cos(a0)+j*math.cos(a1)); y = s*(i*math.sin(a0)+j*math.sin(a1))
                idx[key] = len(v); v.append((x, y, 2.0-0.035*(x*x+0.6*y*y)))
            return idx[key]
        for q in range(m):
            for i in range(rings):
                for j in range(rings): f.append((p(q,i,j),p(q,i+1,j),p(q,i+1,j+1),p(q,i,j+1)))
        return v, f
    out = {"sc_sheet": sheet(4, 3.0), "sc_box": box(3, 2.0), "sc_star5": star(5, 3, 2.5), "sc_star6": star(6, 3, 2.5)}
    v, f = box(3, 2.0)
    cr = set()                                                  # the top's border, a full crease
    for x in f:
        for i in range(4):
            a, b = v[x[i]], v[x[(i + 1) % 4]]
            if abs(a[2] - 4.8) < 1e-6 and abs(b[2] - 4.8) < 1e-6 and any(
                    abs(a[q] - l) < 1e-6 and abs(b[q] - l) < 1e-6 for q, l in ((0, 0), (0, 6.0), (1, 0), (1, 7.2))):
                cr.add(tuple(sorted((x[i], x[(i + 1) % 4]))))
    out["sc_boxcr"] = (v, f, sorted(cr))
    return out


def nearest(S, q):
    """Distance of a point from a surface (a grid of 9 x 9 halved about the best)."""
    du, dv, ku, kv, _X = S
    lo, hi = np.array([ku[du], kv[dv]]), np.array([ku[-du - 1], kv[-dv - 1]])
    c, w, best = (lo + hi) / 2, (hi - lo) / 2, 9e9
    for _ in range(26):
        us, vs = (np.clip(np.linspace(c[i] - w[i], c[i] + w[i], 9), lo[i], hi[i]) for i in (0, 1))
        D = np.linalg.norm(evaluate(S, us, vs) - q, axis=2)
        i, j = np.unravel_index(D.argmin(), D.shape)
        best, c, w = min(best, D[i, j]), np.array([us[i], vs[j]]), w * 0.55
    return best


def alias():
    """Surface From Subdiv against the points recorded on Alias 2027.1's surfaces: one surface per face, mm."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "alias_check", "surface_from_subdiv_2027.json")
    with open(path, encoding="utf-8") as fh:
        ref = json.load(fh)
    limit = {"sc_sheet": 0.0001, "sc_box": 0.006, "sc_star5": 0.005, "sc_star6": 0.004, "sc_boxcr": 0.006}
    for name, c in alias_cages().items():
        crease = (np.array(c[2]), np.full(len(c[2]), 10.0)) if len(c) > 2 else None
        r = sn.convert(np.array(c[0], float), [list(x) for x in c[1]], creases=crease, tol=1e-3, angle=0.1, each=True)
        S = r["surfaces"]
        lo, hi = (np.array([getattr(s[4].reshape(-1, 3), m)(0) for s in S]) for m in ("min", "max"))
        far = 0.0
        for q in np.array([p for face in ref[name] for p in face], float):
            near = np.flatnonzero(((lo - 0.1 <= q) & (hi + 0.1 >= q)).all(axis=1))
            far = max(far, min(nearest(S[i], q) for i in near) * 10)
        check(f"Alias 2027.1, {name}: one surface per face, the recorded points", len(S) == len(c[1]) and far < limit[name], len(S), f"{far:.5f} mm")


def main():
    f = lambda i, j: 0.7 * math.sin(1.1 * i) * math.cos(0.8 * j)
    V, F = grid(7, 6, f)
    r = sn.convert(V, F)
    check("a grid is one exact surface", r["kind"] == ["exact"] and r["surfaces"][0][4].shape == (9, 8, 3), r["kind"])
    S = r["surfaces"][0]
    P, N = limit_cloud(V, F)
    P = P.reshape(-1, 3)
    Q = evaluate(S, np.arange(0, S[2][-1] + 1e-9, 0.25), np.arange(0, S[3][-1] + 1e-9, 0.25)).reshape(-1, 3)
    off = max(np.linalg.norm(P - q, axis=1).min() for q in Q)
    check("... on the limit surface", off < 1e-12, off)
    check("... through its corners", abs(Q - V[0]).sum(axis=1).min() < 1e-12)

    V, F = cube(3)
    r = sn.convert(V, F, tol=1e-4)
    check("cube: star points within the limits", r["over"] == 0 and r["gap"] < 1e-4 and r["angle"] < 0.1, r["gap"], r["angle"])
    n = sum((len(s[4]) - 3) * (s[4].shape[1] - 3) if k == "exact" else 1 for s, k in zip(r["surfaces"], r["kind"]))
    check("cube: every face once", n == len(F) and r["again"] == [], n)
    # the edges of all surfaces meet: each border point lies on another surface's border
    E = []
    for s in r["surfaces"]:
        a, b = np.linspace(0, s[2][-1], 13 if s[0] > 3 else int(s[2][-1]) * 12 + 1), np.linspace(0, s[3][-1], 13 if s[0] > 3 else int(s[3][-1]) * 12 + 1)
        X = evaluate(s, a, b)
        E += [X[0], X[-1], X[:, 0], X[:, -1]]                    # (a ring meets itself: every edge by itself)
    gap = 0.0
    for i, e in enumerate(E):
        rest = np.concatenate([x for j, x in enumerate(E) if j != i])
        gap = max(gap, max(np.linalg.norm(rest - q, axis=1).min() for q in e))
    check("cube: the edges meet", gap < 1e-12, gap)

    moved = V * [1.0, 1.4, 0.8]
    a, b = sn.convert(V, F, tol=1e-9, levels=1), None
    b = sn.convert(moved, F, tol=1e-9, levels=1, again=a["again"])
    check("the same surfaces for a moved cage", a["again"] and [s[4].shape for s in a["surfaces"]] == [s[4].shape for s in b["surfaces"]]
          and a["faces"] == b["faces"], len(a["surfaces"]))

    top = [i for i, v in enumerate(V) if v[2] > 0.99 and max(abs(v[0]), abs(v[1])) > 0.99]
    edges = sorted({(min(p, q), max(p, q)) for g in F for p, q in zip(g, g[1:] + g[:1])
                    if p in top and q in top and (abs(V[p][0] - V[q][0]) < 1e-9 or abs(V[p][1] - V[q][1]) < 1e-9)
                    and (max(abs(V[p][0]), abs(V[q][0])) > 0.99 and abs(V[p][0] - V[q][0]) < 1e-9 or abs(V[p][1] - V[q][1]) < 1e-9
                         and abs(V[p][1]) > 0.99)})
    cr = (edges, [10.0] * len(edges))
    r = sn.convert(V, F, cr, tol=1e-4)
    X, _N = limit_cloud(V, F, cr)
    X = X.reshape(-1, 3)
    X = X[~np.isnan(X[:, 0])]
    off = 0.0
    for s, k in zip(r["surfaces"], r["kind"]):
        if k == "exact":
            Q = evaluate(s, np.arange(0, s[2][-1] + 1e-9, 0.5), np.arange(0, s[3][-1] + 1e-9, 0.5)).reshape(-1, 3)
            off = max(off, max(np.linalg.norm(X - q, axis=1).min() for q in Q))
    check("full crease round the top", len(edges) == 12 and off < 1e-12 and r["over"] == 0, len(edges), off)
    r = sn.convert(V, F, (edges, [2.5] * len(edges)), tol=1e-4)
    check("partial crease", r["over"] == 0 and len(r["again"]) == 3 and r["kind"].count("exact") > 12, len(r["surfaces"]))

    V, F = cube(3)
    V = V * [1.0, 1.4, 0.8]
    for tol, levels in ((1e-4, 3), (1e-7, 1)):                              # also with the star points subdivided again
        whole = sn.convert(V, F, tol=tol, levels=levels)
        halves = [sn.convert(V, F, tol=tol, levels=levels, picked=[i for i in range(len(F)) if (i % 7 < 3) == side]) for side in (True, False)]
        one = {s[4].round(12).tobytes() for s, k in zip(whole["surfaces"], whole["kind"]) if k == "fit"}
        two = [s[4].round(12).tobytes() for h in halves for s, k in zip(h["surfaces"], h["kind"]) if k == "fit"]
        check("areas converted one by one have the same star points as the whole", len(two) == len(one) and set(two) == one, len(two))

    V, F = grid(5, 5, f)
    r = sn.convert(V, F, picked=[5, 6, 9, 10])
    check("picked faces only", len(r["surfaces"]) == 1 and r["faces"] == [[5, 6, 9, 10]] and r["surfaces"][0][4].shape == (5, 5, 3))
    tri = [p for q in F for p in ([q[0], q[1], q[2]], [q[0], q[2], q[3]])][:2] + F[1:]
    r = sn.convert(V, tri, tol=1e-3)
    check("a cage with two triangles", r["over"] == 0 and r["kind"].count("exact") >= 1, len(r["surfaces"]), r["angle"])
    one = [s for s, g in zip(r["surfaces"], r["faces"]) if s[0] == 3 and len(g) > 3]
    check("... needless knots taken out where all of it was regular", any(s[4].shape == (6, 6, 3) for s in one), [s[4].shape for s in one])
    r = sn.convert(V, F, smooth_corners=True, tol=1e-3)
    check("round corners", r["over"] == 0 and r["kind"].count("fit") == 4)
    alias()
    print("failed:" if BAD else "all passed", *BAD)
    return len(BAD)


if __name__ == "__main__":
    sys.exit(main())
