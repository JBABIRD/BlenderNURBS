# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of nurbssubd.py without Blender (numpy only): python dev/test_nurbssubd.py"""
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blender_addon", "surfcore_surfacing"))
import nurbssubd as ns                                                   # noqa: E402
import subdnurbs as sn                                                   # noqa: E402

BAD = []


def check(name, ok, *numbers):
    print("  ok  " if ok else "FAILED", name, *numbers)
    if not ok:
        BAD.append(name)


def clamped(p, inner):
    return [0.0] * (p + 1) + [float(x) for x in inner] + [1.0] * (p + 1)


def surface(du, dv, iu, iv, f):
    """A surface with CVs f(x, y) over the unit square (at the Greville points)."""
    ku, kv = clamped(du, iu), clamped(dv, iv)
    g = lambda p, k: [sum(k[i + 1:i + p + 1]) / p for i in range(len(k) - p - 1)]
    return (du, dv, ku, kv, np.array([[f(x, y) for y in g(dv, kv)] for x in g(du, ku)], float))


def apart(r, S, n=23, levels=4):
    """How far points of the surface are from the cage's limit surface, by brute force: square to its nearest limit point"""
    c = np.zeros(len(r["V"]))
    c[r["corners"]] = 10.0
    m = sn.Mesh(r["V"], r["F"], (r["creases"], [10.0] * len(r["creases"])) if r["creases"] else None, c)
    X, N = (x.reshape(-1, 3) for x in sn.samples(m, np.arange(len(r["F"]) - r["outer"]), levels))
    P = ns.Patch(*S)
    t = np.linspace(0.0, 1.0, n)
    uv = np.stack(np.meshgrid(P.lo[0] + (P.hi[0] - P.lo[0]) * t, P.lo[1] + (P.hi[1] - P.lo[1]) * t, indexing="ij"), axis=-1).reshape(-1, 2)
    Q = P.at(uv, 0)[0]
    i = np.array([np.linalg.norm(X - q, axis=1).argsort()[:4] for q in Q])       # (4: on a crease both sides' normals)
    return float(np.nanmin(np.abs(((Q[:, None] - X[i]) * N[i]).sum(axis=-1)), axis=1).max())


def run(name, S, limit, want=None, coarse=0.1, **kw):
    t = time.time()
    try:
        r = ns.convert(S, **kw)
    except ns.CannotConvert as e:
        check(name, False, e)
        return None
    far = max(apart(r, s) for s in S)
    check(name, r["deviation"] <= limit and far < coarse and (want is None or r["exact"] == want),
          f"{r['deviation']:.2e} exact {r['exact']} faces {len(r['F'])} ring {r['outer']} creases {len(r['creases'])} from outside {far:.3f} {time.time() - t:.2f} s")
    return r


def main():
    # lengths in mm, 100 mm surfaces
    f = lambda x, y: (100 * x, 100 * y, 12 * math.sin(2.5 * x) * math.cos(2 * y) + 8 * x * x)
    P = ns.Patch(5, 3, clamped(5, [0.3]), clamped(3, [0.2, 0.2, 0.7]), np.random.default_rng(1).random((7, 7, 3)),
                 1 + np.random.default_rng(2).random((7, 7)))
    q = np.array([[0.13, 0.4], [0.5, 0.9], [0.0, 0.71]])
    D, h = P.at(q, 2), 1e-5
    e1, e2 = np.array([h, 0]), np.array([0, h])
    q2 = np.clip(q, 2 * h, 1)
    A = P.at(q2, 2)
    num = [(P.at(q2 + e1, 0)[0] - P.at(q2 - e1, 0)[0]) / (2 * h), (P.at(q2 + e2, 0)[0] - P.at(q2 - e2, 0)[0]) / (2 * h),
           (P.at(q2 + e1, 0)[0] - 2 * A[0] + P.at(q2 - e1, 0)[0]) / h ** 2,
           (P.at(q2 + e1 + e2, 0)[0] - P.at(q2 + e1 - e2, 0)[0] - P.at(q2 - e1 + e2, 0)[0] + P.at(q2 - e1 - e2, 0)[0]) / (4 * h * h),
           (P.at(q2 + e2, 0)[0] - 2 * A[0] + P.at(q2 - e2, 0)[0]) / h ** 2]
    off = max(np.abs(a - b).max() / np.abs(b).max() for a, b in zip(num, A[1:]))
    check("derivatives of a rational surface", off < 1e-4 and len(D) == 6, off)

    opt = {"tol": 0.01, "gap": 1.0, "short": 0.3}
    r = run("uniform cubic, 4 x 3 spans", [surface(3, 3, [0.25, 0.5, 0.75], [1 / 3, 2 / 3], f)], 1e-9, True, **opt)
    check("... its cage: 12 faces and a ring", len(r["F"]) - r["outer"] == 12 and r["outer"] == 18 and len(r["V"]) == 7 * 6)
    r = run("... without the ring", [surface(3, 3, [0.25, 0.5, 0.75], [1 / 3, 2 / 3], f)], 0.02, False, border=False, **opt)
    run("bicubic, one span", [surface(3, 3, [], [], f)], 1e-9, True, **opt)
    run("knots 0 1 3 4", [surface(3, 3, [0.25, 0.75], [], f)], 1e-9, True, **opt)
    run("degree 2 x 1", [surface(2, 1, [], [], f)], 1e-9, True, **opt)
    run("uneven knots", [surface(3, 3, [0.137, 0.61], [0.45], f)], 0.01, False, **opt)
    run("degree 5", [surface(5, 5, [], [], f)], 0.01, False, **opt)
    r = run("degree 5, 2 x 2 spans asked for", [surface(5, 5, [], [], f)], 0.1, False, spans=(2, 2), **opt)
    check("... has them", len(r["F"]) - r["outer"] == 4)

    # one surface cut in two: the halves of a cubic with even knots
    even = surface(3, 3, [0.25, 0.5, 0.75], [0.5], f)
    whole = ns.Patch(*even)
    left, right = halves(whole)
    r = run("two halves, C2", [left, right], 1e-9, True, **opt)
    check("... one cage: joined, no crease", len(r["F"]) - r["outer"] == 8 and not r["creases"] and len(r["V"]) == 7 * 5, len(r["V"]))
    back = (right[0], right[1], right[2], right[3], right[4][::-1])
    r = run("... one of them turned round", [left, back], 1e-9, True, **opt)
    turned = (3, 3, right[3], right[2], np.swapaxes(right[4], 0, 1))
    r = run("... u and v exchanged", [left, turned], 1e-9, True, **opt)
    roof = lambda x, y: (100 * x, 100 * y, 60 * x + 5 * y * y)
    roof2 = lambda x, y: (100 + 100 * x, 100 * y, 60 - 60 * x + 5 * y * y)
    r = run("a roof: sharp joint", [surface(3, 3, [], [], roof), surface(3, 3, [], [], roof2)], 1e-9, True, **opt)
    check("... creased", len(r["creases"]) == 3, r["creases"])
    a = surface(3, 3, [], [0.5], lambda x, y: (100 * x, 100 * y, 0.0))
    b, c = (surface(3, 3, [], [], lambda x, y, s=s: (100 + 100 * x, 50 * y + 50 * s, 0.0)) for s in (0, 1))
    r = run("two beside one", [a, b, c], 1e-6, None, **opt)
    check("... 4 faces, 9 points", len(r["F"]) == 4 and len(r["V"]) == 9, len(r["F"]), len(r["V"]))
    b, c = (surface(3, 3, [], [], lambda x, y, p=p, w=w: (100 + 100 * x, p + w * y, 0.0)) for p, w in ((0, 30), (30, 70)))
    run("... not in the middle", [a, b, c], 0.01, None, **opt)

    flat = [surface(1, 1, [], [], lambda x, y, p=p: (100 * (x + p[0]), 100 * (y + p[1]), 0.0)) for p in ((0, 0), (1, 0), (0, 1))]
    r = run("three planes in an L", flat, 1e-9, True, **opt)
    check("... its inner corner kept", len(r["F"]) == 3 and len(r["corners"]) == 1, r["corners"])
    side = lambda a, s: surface(1, 1, [], [], lambda x, y: np.roll([100 * s, 100 * x, 100 * y], a))
    r = run("a box of six planes", [side(a, s) for a in range(3) for s in (0, 1)], 1e-9, True, **opt)
    check("... 8 points, 12 creases", len(r["V"]) == 8 and len(r["F"]) == 6 and len(r["creases"]) == 12)
    five = bezier_halves(surface(5, 5, [], [], f), 0.37)
    r = run("degree 5, cut at 0.37: smooth across", five, 0.01, False, **opt)
    check("... no crease", not r["creases"])

    w = math.sqrt(0.5)
    fil = (2, 1, [0, 0, 0, 1, 1, 1], [0, 0, 1, 1], np.array([[(x, y, z) for y in (0.0, 100.0)] for x, z in ((100, 0), (120, 0), (120, -20))]), np.array([[1, 1], [w, w], [1, 1]]))
    wall = lambda f: surface(1, 1, [], [], f)
    r = run("plane, fillet of 20 mm, plane", [wall(lambda x, y: (100 * x, 100 * y, 0.0)), fil, wall(lambda x, y: (120, 100 * y, -20 - 100 * x))], 0.01, False, **opt)
    check("... no crease, 40 faces at most", not r["creases"] and len(r["F"]) <= 40, len(r["F"]))

    # closed: a quadratic rational cylinder, and an even cubic ring
    w = math.sqrt(0.5)
    ring = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
    X = np.array([[(50 * x, 50 * y, 100.0 * z) for z in (0, 1)] for x, y in ring])
    W = np.array([[w if i % 2 else 1.0] * 2 for i in range(9)])
    cyl = (2, 1, [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1], [0, 0, 1, 1], X, W)
    r = run("a cylinder, rational", [cyl], 0.01, False, **opt)
    V, F = r["V"], r["F"]
    check("... closed, no ring", r["outer"] == 0 and borders(F) == 2, borders(F), len(V))
    n = 6
    P = [(60 * math.cos(2 * math.pi * i / n), 40 * math.sin(2 * math.pi * i / n)) for i in range(-1, n + 2)]
    T, k = sn.clamp_matrix(n)
    X = np.einsum("ia,abk->ibk", T, np.array([[(1.1 * p[0], p[1], 0), (*p, 20), (*p, 60), (1.2 * p[0], p[1], 90)] for p in P]))
    r = run("a periodic cubic", [(3, 3, k, [0, 0, 0, 0, 1, 1, 1, 1], X)], 1e-9, True, **opt)
    check("... 6 faces round", len(r["F"]) - r["outer"] == 6 and borders(r["F"]) == 2, len(r["F"]), r["outer"])
    q = surface(3, 3, [], [], lambda x, y: (100 * x * y, 100 * y, 0.0))
    try:
        ns.convert([q], **opt)
        check("a pole is refused", False)
    except ns.CannotConvert as e:
        check("a pole is refused", "pole" in str(e))
    check("parts", ns.parts([left, right, surface(3, 3, [], [], lambda x, y: (100 * x, 100 * y, 300.0))], 1.0, 0.3) == [[0, 1], [2]])

    # there and back: a cube of 3 x 3 faces a side
    V, F = cube(3)
    V *= 50
    W, H = cube(3)
    W = W * [60, 40, 50]
    for name, G, U, tol, more in (("cube", F, V, 0.01, 1), ("... with star points subdivided again", F, V, 1e-3, 4), ("box", H, W, 0.01, 1), ("grid", *grid(6, 5), 0.01, 1)):
        s = sn.convert(U, G, tol=tol)
        t0 = time.time()
        r = ns.convert(s["surfaces"], tol=0.01, gap=0.5, short=0.3)
        d = np.linalg.norm(U[:, None] - r["V"][None], axis=2).min(axis=1).max()
        check(f"there and back: {name}", len(r["F"]) == more * len(G) and r["deviation"] < 0.01 and (d < 0.03 or more > 1),
              f"{len(s['surfaces'])} surfaces, {len(r['F'])} faces, deviation {r['deviation']:.2e}, vertices {d:.2e}, ring {r['outer']}, {time.time() - t0:.1f} s")
    print("failed:" if BAD else "all passed", *BAD)
    return len(BAD)


def halves(P):
    """An even cubic with a knot at 0.5 cut there."""
    k = P.k[0]
    X, K = P.X, list(k)
    while K.count(0.5) < 3:
        r = max(i for i, x in enumerate(K) if x <= 0.5)
        Q = []
        for i in range(len(X) + 1):
            a = 1.0 if i <= r - 3 else 0.0 if i > r - K.count(0.5) else (0.5 - K[i]) / (K[i + 3] - K[i])
            Q.append((a * X[i] if a else 0) + ((1 - a) * X[i - 1] if a < 1 else 0))
        X, K = np.array(Q), sorted(K + [0.5])
    a, b = ns.split_sharp(ns.Patch(3, 3, K, P.k[1], X))
    return [(3, 3, list(q.k[0]), list(q.k[1]), q.X) for q in (a, b)]


def bezier_halves(S, a):
    Q, left, right = S[4], [S[4][0]], [S[4][-1]]
    while len(Q) > 1:
        Q = (1 - a) * Q[:-1] + a * Q[1:]
        left.append(Q[0])
        right.append(Q[-1])
    return [(*S[:4], np.array(X)) for X in (left, right[::-1])]


def borders(F):
    half = {(int(a), int(b)) for q in F for a, b in zip(q, np.roll(q, -1))}
    nxt = {a: b for a, b in half if (b, a) not in half}
    n = 0
    while nxt:
        a, b = nxt.popitem()
        n += 1
        while b in nxt:
            b = nxt.pop(b)
    return n


def cube(k):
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


def grid(n, m):
    V = np.array([(20 * i, 20 * j, 7 * math.sin(1.1 * i) * math.cos(0.8 * j)) for i in range(n) for j in range(m)])
    return [[i * m + j, (i + 1) * m + j, (i + 1) * m + j + 1, i * m + j + 1] for i in range(n - 1) for j in range(m - 1)], V


if __name__ == "__main__":
    sys.exit(main())
