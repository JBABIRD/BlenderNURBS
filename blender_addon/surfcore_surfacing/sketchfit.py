# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve's fit as Alias 2027.1 (alias_check/SKETCH_2027.md, "The fit, found"); numpy only, no Blender (dev/test_sketchfit.py).

Everything is measured in one length u = Tolerance x the size of a screen pixel in mm: points go as long as
none that is gone lies u / 2 or more from the line put in its place; a third as many spans as points are left; spans + degree of these points
become the CVs, moved four times towards the stroke; with enough points up to twelve least-squares fits at the nearest places of the curve
follow. Where many points are left and plain least squares holds the tolerance, that is the curve."""
import numpy as np

from .curvefit import Basis

ROUNDS = 12
PERSPECTIVE = 2.5          # the picking's limit there, times u (a description: 2.19 to 2.97 gives Alias' points on 9 of 12 recorded strokes)
PLENTY = 9                 # points of the thinned stroke a span
EQUAL = 1e-3               # (of the limit: points of a mouse lie on whole pixels, many cost the same)


def heights(P, r):
    """How far each inner point of the row r lies from the line through its two neighbours."""
    a, b, c = P[r[:-2]], P[r[1:-1]], P[r[2:]]
    w, v = c - a, b - a
    L = np.einsum("ij,ij->i", w, w)
    along = np.einsum("ij,ij->i", w, v) / np.where(L > 0.0, L, 1.0)
    return np.linalg.norm(v - along[:, None] * w, axis=1)


def thin(P, limit):
    """Numbers of the stroke's points that stay. A point costs the largest distance, from the line of its two neighbours, of all the stroke's
    points between these, those gone before too; the cheapest goes first (of equal ones the first), until none costs less than limit."""
    r = list(range(len(P)))

    def cost(i):
        a, w = P[r[i - 1]], P[r[i + 1]] - P[r[i - 1]]
        v, L = P[r[i - 1] + 1:r[i + 1]] - a, float(w @ w)
        return float(np.linalg.norm(v - (v @ w / L)[:, None] * w if L > 0.0 else v, axis=1).max())
    costs = np.array([np.inf] + [cost(i) for i in range(1, len(r) - 1)] + [np.inf])
    while len(r) > 2 and costs.min() < limit:
        i = int((costs <= costs.min() + EQUAL * limit).argmax())
        del r[i]
        costs = np.delete(costs, i)
        for j in (i - 1, i):
            if 0 < j < len(r) - 1:
                costs[j] = cost(j)
    return np.array(r)


def _sweep(P, r, limit):
    """Every second inner point goes that lies nearer to its neighbours' line than limit."""
    keep = np.ones(len(r), bool)
    keep[1:-1] = (np.arange(1, len(r) - 1) % 2 == 0) | (heights(P, r) >= limit)
    return r[keep]


def picks(P, T, want, u, least):
    """The points that become the first CVs, `want` at most: three sweeps at 12 u; if fewer than `least` stay, all points again from u; then
    the limit grows by 5 % a sweep."""
    r, limit = T, 12.0 * u
    for _ in range(3):
        r = _sweep(P, r, limit)
    if len(r) < least:
        r, limit = T, u
    else:
        limit *= 1.05
    while len(r) > want:
        r = _sweep(P, r, limit)
        limit *= 1.05
    return r


def knots_of(X, degree):
    """0, inner knots, 1: parameters by the roots of the distances, each inner knot the mean of `degree` inner parameters."""
    w = np.r_[0.0, np.cumsum(np.sqrt(np.linalg.norm(np.diff(X, axis=0), axis=1)))]
    w /= w[-1]
    return np.r_[0.0, [w[i + 1:i + 1 + degree].mean() for i in range(len(w) - 1 - degree)], 1.0]


def _basis(k, degree):
    return Basis(degree, np.r_[[0.0] * degree, k, [1.0] * degree])


def _legs(G):
    D = G[1:] - G[:-1]
    return G[:-1], D, np.maximum(np.einsum("ij,ij->i", D, D), 1e-300)


def _nearest(legs, p):
    """(leg, share of the leg not held to 0 .. 1, distance) of the nearest leg of a polyline."""
    A, D, L = legs
    t = np.einsum("ij,ij->i", p - A, D) / L
    e = np.linalg.norm(A + np.clip(t, 0.0, 1.0)[:, None] * D - p, axis=1)
    j = int(e.argmin())
    return j, float(t[j]), float(e[j])


def _foot(legs, p):
    j, t, _e = _nearest(legs, p)
    return legs[0][j] + min(1.0, max(0.0, t)) * legs[1][j]


def moved(Q, C, k, degree, times=4):
    """The inner CVs moved, all at once, `times` times: from the place of the curve (12 points a CV) nearest to the CV to the stroke Q there,
    0.58 of the way, over the CV's own weight at that place."""
    basis, n = _basis(k, degree), len(C)
    last, stroke = 12 * n - 1, _legs(Q)
    S = basis(np.linspace(0.0, 1.0, last + 1))
    for _ in range(times):
        legs, new = _legs(S @ C), C.copy()
        for a in range(1, n - 1):
            j, t, _e = _nearest(legs, C[a])
            p = legs[0][j] + t * legs[1][j]
            share = float(basis(min(1.0, max(0.0, (j + t) / last)))[0, a])
            if share > 0.1:                          # (less: the place belongs to another CV, the step would fly off)
                new[a] = C[a] + 0.58 * (_foot(stroke, p) - p) / share
        C = new
    return C


def squares(Q, t, k, degree):
    """Least squares of all CVs at the parameters t, then the end CVs on the stroke's ends."""
    C = np.linalg.lstsq(_basis(k, degree)(t), Q, rcond=None)[0]
    C[0], C[-1] = Q[0], Q[-1]
    return C


def _chords(Q):
    w = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    return w / w[-1]


def refitted(Q, C, k, degree):
    """Least squares at the nearest places of the curve, again and again: 12 times, or until the largest distance grows."""
    basis, last, off = _basis(k, degree), 12 * len(C) - 1, None
    S = basis(np.linspace(0.0, 1.0, last + 1))
    for _ in range(ROUNDS):
        legs = _legs(S @ C)
        t = np.clip([(j + s) / last for j, s, _e in (_nearest(legs, q) for q in Q)], 0.0, 1.0)
        t[0], t[-1] = 0.0, 1.0
        C = squares(Q, t, k, degree)
        e = float(np.linalg.norm(basis(t) @ C - Q, axis=1).max())
        if off is not None and e >= off:
            break
        off = e
    return C


def _halved(k, spans):
    while len(k) - 1 < spans:
        i = int(np.diff(k).argmax())
        k = np.insert(k, i + 1, 0.5 * (k[i] + k[i + 1]))
    return k


def _off(Q, C, k, degree):
    """The largest distance of the points Q from the curve."""
    legs = _legs(_basis(k, degree)(np.linspace(0.0, 1.0, 12 * len(C))) @ C)
    return max(_nearest(legs, q)[2] for q in Q)


def _worst(Q, C, k, degree):
    """The span whose points of the stroke lie farthest from the curve (sum of the squared distances)."""
    last = 12 * len(C) - 1
    legs = _legs(_basis(k, degree)(np.linspace(0.0, 1.0, last + 1)) @ C)
    near = [_nearest(legs, q) for q in Q]
    s = np.searchsorted(k, [(j + t) / last for j, t, _e in near], "right") - 1
    return int(np.bincount(np.clip(s, 0, len(k) - 2), [e * e for _j, _t, e in near]).argmax())


def fit(P, degree, u, most, screen=None):
    """(knots 0 .. 1 without the end ones' repeats, CVs) of the curve through the stroke P (n, 3) with `most` spans at most, or None where
    too few points are left (a stroke nearly straight or shorter than some pixels).
    screen: the stroke on the screen (n, 2) if it was drawn in a perspective view; there it is thinned, all else is done in space."""
    wide = u
    if screen is None:
        T = thin(P, 0.5 * u)
    else:
        S = np.asarray(screen, dtype=float)
        length = [np.linalg.norm(np.diff(x, axis=0), axis=1).sum() for x in (S, P)]
        T, wide = thin(S, 0.5 * u * length[0] / length[1]), PERSPECTIVE * u
    if len(T) < 4 or len(T) < degree + 1:
        return None
    Q, one = P[T], np.array([0.0, 1.0])
    spans = max(1, min(most, len(T) // 3))
    n = spans + degree

    def enough(cvs):
        return len(T) >= (cvs + 7 if cvs > 4 else 2 * cvs)
    X = picks(P, T, n, wide, degree + 1)
    if len(X) < degree + 1:
        k = _halved(one, spans)
        return (k, squares(Q, _chords(Q), k, degree)) if len(T) >= n else None
    if spans == 1:
        C = squares(Q, _chords(Q), one, degree)
        if not enough(n) or _off(Q, C, one, degree) <= u:
            return one, C
    if len(T) >= PLENTY * spans:                     # many points: least squares with uniform knots, where they hold the tolerance
        k = np.linspace(0.0, 1.0, spans + 1)         # (a description of the recorded strokes; Alias' own condition may be another)
        C = squares(Q, _chords(Q), k, degree)
        if _off(Q, C, k, degree) <= u:
            return k, C
    k = knots_of(P[X], degree)
    C = moved(Q, P[X].copy(), k, degree)
    # fewer points than wanted: until the curve holds the tolerance the worst span is halved, a CV put in the middle of its longest leg
    while len(k) - 1 < spans and _off(Q, C, k, degree) > u:
        s = _worst(Q, C, k, degree)
        legs = np.linalg.norm(np.diff(C, axis=0), axis=1)[s:s + degree]
        i = s + int(legs.argmax())
        k = np.insert(k, s + 1, 0.5 * (k[s] + k[s + 1]))
        C = moved(Q, np.insert(C, i + 1, 0.5 * (C[i] + C[i + 1]), axis=0), k, degree, 3)
    if enough(len(C)):
        C = refitted(Q, C, k, degree)
    return k, C
