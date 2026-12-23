# SPDX-License-Identifier: GPL-3.0-or-later
"""Project's Single Span: a curve on surface as curves of one span each. Surfcore's own, Alias has no such option (its curves on
surface have as many spans as the projection needs).

The projected line is cut at its sharp corners. Each smooth stretch gets one span of the lowest degree (3 up to the highest allowed)
that is well within tolerance (a third of it), else of the one that comes closest, if that is within tolerance: a span that only just
is has a curvature of its own at the ends, which shows in what is built from it. It is fitted with the line's own end tangents where that is possible, so that lines projected one after the other
still run on tangent. Where one span is not enough the stretch is divided: the fewest spans that are within tolerance, all about
equally close, with one tangent where two meet. If more than the allowed number were needed it gets that number, as close as they
come, and the distance is reported.

Plain numpy, no Blender."""
from math import comb

import numpy as np

CORNER = 30.0           # degrees: a sharper turn of the line cuts it (as surfedit.cos_fit)
SAFE = 0.9              # the part of the tolerance the fit uses (between the points the distance can be a little larger)
LOW = 3                 # the lowest degree
WELL = 1.0 / 3.0        # a lower degree is taken when it is this part of the tolerance off


def _bern(n, t):
    return np.stack([comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)], axis=1)


def _lengths(P):
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    return s / max(s[-1], 1e-300)


def bezier(P, d, a=None, b=None, rounds=12, stop=0.995):
    """One span of degree d through the ends of the points P, tangent to the unit vectors a (start) and b (end) where given.
    At most `rounds` times the points are moved along the span to their nearest places; it ends when a round gains less than `stop`.
    Returns (largest distance of the points, control points); the distance is infinite when a tangent would turn round."""
    t = _lengths(P)
    size = float(np.linalg.norm(np.ptp(P, axis=0)))
    first, last = 1 + (a is not None), d - 1 - (b is not None)      # control points that are quite free
    free = list(range(first, last + 1))
    n, m = len(P), len(free)
    best = (np.inf, None)
    for _ in range(rounds):
        B = _bern(d, t)
        C = np.zeros((d + 1, 3))
        C[0], C[-1] = P[0], P[-1]
        if a is None and b is None:
            C[1:-1] = np.linalg.lstsq(B[:, 1:-1], P - B[:, [0, -1]] @ C[[0, -1]], rcond=None)[0]
        else:
            fixed = np.outer(B[:, 0], P[0]) + np.outer(B[:, -1], P[-1])
            cols = []
            if a is not None:
                fixed += np.outer(B[:, 1], P[0])
                cols.append(np.outer(B[:, 1], a).ravel())
            if b is not None:
                fixed += np.outer(B[:, d - 1], P[-1])
                cols.append(-np.outer(B[:, d - 1], b).ravel())
            A = np.zeros((3 * n, 3 * m + len(cols)))
            for j, i in enumerate(free):
                for x in range(3):
                    A[x::3, 3 * j + x] = B[:, i]
            for j, c in enumerate(cols):
                A[:, 3 * m + j] = c
            X = np.linalg.lstsq(A, (P - fixed).ravel(), rcond=None)[0]
            C[free] = X[:3 * m].reshape(-1, 3)
            h = list(X[3 * m:])
            if min(h) <= 1e-6 * size:
                return best
            if a is not None:
                C[1] = P[0] + h[0] * a
            if b is not None:
                C[d - 1] = P[-1] - h[-1] * b
        R = B @ C - P
        far = float(np.linalg.norm(R, axis=1).max())
        if far < best[0]:
            done = far > stop * best[0]
            best = (far, C)
            if done:
                break
        D = _bern(d - 1, t) @ (d * np.diff(C, axis=0))
        t = np.clip(t - (R * D).sum(1) / np.maximum((D * D).sum(1), 1e-300), 0.0, 1.0)
        t[0], t[-1] = 0.0, 1.0
        if np.any(np.diff(t) < 0):
            t = np.maximum.accumulate(t)
    return best


def tangents(P, closed=False):
    """Unit tangents of a smooth line at its points: a polynomial of degree 4 through the 7 points around each."""
    n = len(P)
    Q = np.concatenate([P[-4:-1], P, P[1:4]]) if closed and n > 8 else P
    off = 3 if len(Q) > n else 0
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    w = min(7, len(Q))
    out = np.zeros((n, 3))
    for i in range(n):
        lo = min(max(i + off - w // 2, 0), len(Q) - w)
        x = s[lo:lo + w] - s[i + off]
        h = max(float(np.abs(x).max()), 1e-300)
        out[i] = np.linalg.lstsq(np.vander(x / h, min(5, w), increasing=True), Q[lo:lo + w] - Q[i + off], rcond=None)[0][1]
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-300)


def _smooth(P, tol, top, most, closed):
    """The spans of one smooth line: [(first point, last point, control points)] and their largest distance."""
    n, T = len(P), tangents(P, closed)
    if closed:
        T[-1] = T[0]
    memo = {}

    def one(i, j, low=top):
        """The span over the points i .. j; low: from this degree up, the first one within tolerance."""
        if j - i < 3 * top:                     # (few points do not hold a high degree)
            low = LOW
        if (i, j, low) not in memo:
            best = (np.inf, None)
            for d in range(low, max(low, min(top, j - i)) + 1):
                got = bezier(P[i:j + 1], d, T[i], T[j])
                best = min(best, got, key=lambda g: g[0])
                if best[0] <= WELL * tol:
                    break
            memo[i, j, low] = best
        return memo[i, j, low]

    whole = one(0, n - 1, LOW)
    if whole[0] > tol:                          # before it is divided: with more rounds, then without the line's end tangents
        for a, b in [(T[0], T[-1])] + ([] if closed else [(None, None)]):
            for d in range(LOW, top + 1):
                whole = min(whole, bezier(P, d, a, b, 60, 1.0), key=lambda g: g[0])
                if whole[0] <= WELL * tol:
                    break
            if whole[0] <= tol:
                break
    if whole[0] <= tol or most < 2 or n < 7:
        return [(0, n - 1, whole[1])], whole[0]

    def run(e, limit):
        """Spans within e, each as long as it can be; None when more than `limit` are needed."""
        cuts = [0]
        while cuts[-1] < n - 1:
            if len(cuts) > limit:
                return None
            a, lo, hi = cuts[-1], cuts[-1] + 3, n - 1
            if lo >= hi or one(a, hi)[0] <= e:
                cuts.append(hi)
                continue
            if one(a, lo)[0] > e:
                return None
            while hi - lo > 1:
                m = (lo + hi) // 2
                lo, hi = (m, hi) if one(a, m)[0] <= e else (lo, m)
            cuts.append(min(lo, n - 4) if n - 1 - lo < 3 else lo)
        return cuts if len(cuts) - 1 <= limit else None

    cuts = run(tol, most)
    hi, lo, count = tol, 0.0, len(cuts or ()) - 1
    if cuts is None:                            # not within tolerance: as close as the most allowed come
        hi = whole[0] if np.isfinite(whole[0]) else float(np.linalg.norm(np.ptp(P, axis=0)))
        lo, cuts, count = tol, run(hi, most), most
        if cuts is None:
            cuts = [round(k * (n - 1) / most) for k in range(most + 1)] if n > 4 * most else [0, n - 1]
    for _ in range(9):                          # the same number, evenly close
        mid = 0.5 * (lo + hi) if lo == 0.0 else (lo * hi) ** 0.5
        got = run(mid, count)
        if got is None:
            lo = mid
        else:
            cuts, hi = got, mid
    out = [(a, b, one(a, b, LOW)) for a, b in zip(cuts, cuts[1:])]
    if any(g[1] is None for _a, _b, g in out):
        return [(0, n - 1, whole[1] if whole[1] is not None else bezier(P, top)[1])], whole[0]
    return [(a, b, g[1]) for a, b, g in out], max(g[0] for _a, _b, g in out)


def spans(points, tol, top=7, most=8):
    """The line through `points` as curves of one span each, at most `most` for each stretch between sharp corners.
    Returns ([(first point, last point, curve tuple)], largest distance of the points from their curve)."""
    P = np.asarray(points, dtype=np.float64)
    ln = np.linalg.norm(np.diff(P, axis=0), axis=1)
    near = 1e-7 * float(ln.sum())
    keep = [0]                                  # points on one place count once
    for i in range(1, len(P)):
        if np.linalg.norm(P[i] - P[keep[-1]]) > near:
            keep.append(i)
    if keep[-1] != len(P) - 1:
        if len(keep) > 1:
            keep.pop()
        keep.append(len(P) - 1)
    Q = P[keep]
    t = np.diff(Q, axis=0)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-300)
    sharp = np.cos(np.radians(CORNER))
    cuts = [0] + [i for i in range(1, len(t)) if t[i - 1] @ t[i] < sharp] + [len(Q) - 1]
    closed = len(cuts) == 2 and len(Q) > 8 and np.linalg.norm(Q[0] - Q[-1]) <= near and t[-1] @ t[0] >= sharp
    out, far = [], 0.0
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 3:                           # two or three points: straight, or an arc of degree 3 through them
            x = np.linspace(0.0, 1.0, 13)
            s = _lengths(Q[a:b + 1])
            R = np.stack([np.interp(x, s, Q[a:b + 1, c]) for c in range(3)], axis=1)
            got, e = [(a, b, bezier(R, LOW)[1])], 0.0
        else:
            got, e = _smooth(Q[a:b + 1], SAFE * tol, max(LOW, top), max(1, most), closed)
            got = [(a + i, a + j, C) for i, j, C in got]
        far = max(far, e)
        for i, j, C in got:
            d = len(C) - 1
            out.append((keep[i], keep[j], (d, [0.0] * (d + 1) + [1.0] * (d + 1), [tuple(map(float, c)) for c in C], None)))
    return out, far
