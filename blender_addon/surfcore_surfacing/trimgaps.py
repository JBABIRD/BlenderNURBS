# SPDX-License-Identifier: GPL-3.0-or-later
"""Trim Surface: where the trimming curves leave a gap, when they do not divide the surface.

Looked at are the places where a curve comes near another one, near an edge, or near its own other end without meeting it. All of them bridged,
the curves bound what they can; then bridges are taken away again, the widest first, as long as as many curves still bound something. What is left
are the open places that matter: a curve and its neighbour's neighbour, close to each other round a short curve, are not among them.

Plain numpy, no Blender: `open_places` gets the surface as a function from (u, v) to points. Tested by dev/test_trimgaps.py.
"""
import numpy as np

from .trimregions import Regions, _intersections, extend_open, join_ends

LIMIT = 0.1             # gaps wider than this share of the surface's size are not looked at: there a curve is meant to end
MOST = 60               # places tried, the narrowest first


def _nearest(P, Q):
    """The nearest places of two polylines: (distance, place on P, place on Q) as (segment + share)."""
    a, b = P[:-1, None], P[1:, None]
    c, d = Q[None, :-1], Q[None, 1:]
    best = (np.inf, 0.0, 0.0)

    def foot(p, x, y):                          # of p on the segment x y
        w = y - x
        t = np.clip(((p - x) * w).sum(-1) / np.maximum((w * w).sum(-1), 1e-300), 0.0, 1.0)
        return np.linalg.norm(x + w * t[..., None] - p, axis=-1), t
    for end, of_q in ((0, True), (1, True), (0, False), (1, False)):      # (segments that do not cross are nearest at an end of one)
        h, t = foot((a, b)[end], c, d) if of_q else foot((c, d)[end], a, b)
        i, j = np.unravel_index(int(np.argmin(h)), h.shape)
        if h[i, j] < best[0]:
            best = (float(h[i, j]), i + (end if of_q else t[i, j]), j + (t[i, j] if of_q else end))
    return best


def _at(P, s):
    i = min(int(s), len(P) - 2)
    return P[i] + (P[i + 1] - P[i]) * (s - i)


def _fine(P, n=65):
    """A polyline with at least n points."""
    if len(P) >= n:
        return P
    k = int(np.ceil((n - 1) / (len(P) - 1)))
    t = np.arange(k) / k
    return np.vstack([(P[:-1, None] + (P[1:] - P[:-1])[:, None] * t[None, :, None]).reshape(-1, P.shape[1]), P[-1:]])


def _crossings(P, Q):
    A, B = np.stack([P[:-1], P[1:]], 1), np.stack([Q[:-1], Q[1:]], 1)
    i, _j, t, _s = _intersections(A, B)
    return np.array([A[k, 0] + (A[k, 1] - A[k, 0]) * x for k, x in zip(i, t)]).reshape(-1, 2)


def open_places(loops, curves, domain, space, extend=0.01, limit=LIMIT):
    """The gaps to close so that the curves divide the surface, the narrowest first: [(gap, point, curve i, curve j or -1 for an edge)].
    loops: the surface's trim loops (or its natural border), curves: uv polylines, domain ((u0, u1), (v0, v1)), space(uv points) -> points."""
    o = np.array([domain[0][0], domain[1][0]], float)
    k = np.array([domain[0][1] - domain[0][0], domain[1][1] - domain[1][0]], float)
    unit = lambda P: (np.asarray(P, float)[:, :2] - o) / k
    there = lambda P: np.asarray(space(np.clip(P, 0.0, 1.0) * k + o), float)
    lines = [unit(c) if len(c) > 1 else None for c in curves]
    border = [_fine(unit(list(lp) + [lp[0]])) for lp in loops if len(lp) > 2]
    if not border or not any(ln is not None for ln in lines):
        return []
    size = float(np.linalg.norm(np.ptp(np.vstack([there(b) for b in border]), axis=0)))
    closed = [ln is not None and np.hypot(*(ln[0] - ln[-1])) < 1e-6 for ln in lines]
    long, free = list(lines), [i for i, ln in enumerate(lines) if ln is not None and not closed[i]]      # as Regions takes them: joined, lengthened
    for i, Q, on in zip(free, *join_ends([lines[i] for i in free], min(extend, 0.01))):
        long[i] = extend_open(Q, extend, (not on[0], not on[1]))
    lines = [None if ln is None else _fine(ln) for ln in lines]          # (straight in uv is bent in space)
    L3 = [None if ln is None else there(ln) for ln in lines]
    B3 = [there(b) for b in border]
    found = []

    def add(P, P3, X, X3, longP, longX, i, j):
        lo, hi = np.maximum(P3.min(0), X3.min(0)), np.minimum(P3.max(0), X3.max(0))
        if np.linalg.norm(np.maximum(lo - hi, 0.0)) > limit * size:       # (their boxes are farther apart)
            return
        gap, s, t = _nearest(P3, X3)
        if gap > limit * size:
            return
        a, b, mid = _at(P, s), _at(X, t), 0.5 * (_at(P3, s) + _at(X3, t))
        C = _crossings(longP, longX)
        if len(C) and np.linalg.norm(there(C) - mid, axis=1).min() <= 3.0 * gap + 1e-6 * size:      # they meet right there
            return
        for x in [x for x in found if {i, j} == {x[2], x[3]} and np.linalg.norm(x[1] - mid) <= 3.0 * max(gap, x[0])]:
            if x[0] <= gap:                     # the same place, seen from the other curve: the narrower one stays
                return
            found[:] = [y for y in found if y is not x]
        found.append((gap, mid, i, j, a, b))
    for i, P in enumerate(lines):
        if P is None or closed[i]:
            continue
        n = len(P)
        for e in (0, n - 1):                                            # its ends, to all that is near
            E, E3 = np.repeat(P[e:e + 1], 2, axis=0), np.repeat(L3[i][e:e + 1], 2, axis=0)
            for j, Q in enumerate(lines):
                if j != i and Q is not None:
                    add(E, E3, Q, L3[j], long[i], long[j], i, j)
            for Q, Q3 in zip(border, B3):
                add(E, E3, Q, Q3, long[i], Q, i, -1)
        ends = np.linalg.norm(L3[i][0] - L3[i][-1])
        if ends <= limit * size and ends < 0.2 * np.linalg.norm(np.diff(L3[i], axis=0), axis=1).sum() and not len(_own_crossings(long[i])):
            found.append((float(ends), 0.5 * (L3[i][0] + L3[i][-1]), i, i, P[0], P[-1]))
    for i in range(len(lines)):                                         # two that pass beside each other
        for j in range(i + 1, len(lines)):
            if lines[i] is not None and lines[j] is not None and not len(_crossings(long[i], long[j])):
                add(lines[i], L3[i], lines[j], L3[j], long[i], long[j], i, j)
    found.sort(key=lambda x: x[0])
    found = found[:MOST]
    ready = [np.vstack([ln, ln[:1]]) if c else ln for ln, c in zip(long, closed) if ln is not None]
    flat = [[(np.asarray(q[:2], float) - o) / k for q in lp] for lp in loops]

    def bound(places):
        """How many curves bound a region with these places bridged."""
        bridges = [extend_open(np.array([a, b]), 1e-6) for _g, _m, _i, _j, a, b in places if np.hypot(*(a - b)) > 1e-12]
        R = Regions(flat, ready + bridges, ((0.0, 1.0), (0.0, 1.0)), extend=0.0)
        return len({c for c in R.edges.values() if 0 <= c < len(ready)})
    now = bound([])
    most = bound(found)
    if most <= now:
        return []

    def thin(some, others):
        """Those of `some` that are needed beside the others."""
        if not some or bound(others) >= most:
            return []
        if len(some) == 1:
            return some
        h = len(some) // 2                      # the wide ones first
        wide = thin(some[h:], others + some[:h])
        return thin(some[:h], others + wide) + wide
    found = thin(found, [])
    return [(g, m, i, j) for g, m, i, j, _a, _b in found]


def _own_crossings(P):
    """Where a polyline crosses itself."""
    A = np.stack([P[:-1], P[1:]], 1)
    i, j, _t, _s = _intersections(A, A)
    return [1 for a, b in zip(i, j) if b > a + 1 and not (a == 0 and b == len(A) - 1 and np.hypot(*(P[0] - P[-1])) < 1e-9)]


def words(places, names, surface, mm):
    """The places as text: the narrowest first, three at most. names: of the curves; mm: millimetres per scene unit."""
    out = []
    for gap, p, i, j in places[:3]:
        who = f"{names[i]} and {names[j]}" if j >= 0 and names[i] != names[j] else f"{names[i]} and the edge of {surface}" if j < 0 else f"the ends of {names[i]}"
        g = gap * mm
        out.append(f"{who} leave a gap of {g:.2f} mm at ({', '.join(f'{c * mm:.4g}' if abs(c * mm) < 1000 else f'{c * mm:.0f}' for c in p)})" if g >= 0.005 else
                   f"{who} leave a gap of {g:.2g} mm at ({', '.join(f'{c * mm:.4g}' if abs(c * mm) < 1000 else f'{c * mm:.0f}' for c in p)})")
    if len(places) > 3:
        out.append(f"{len(places) - 3} more open places")
    return "; ".join(out)
