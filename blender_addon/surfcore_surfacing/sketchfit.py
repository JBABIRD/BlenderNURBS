# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve's fit as Alias 2027.1 (alias_check/SKETCH_2027.md, "The fit, found"); numpy only, no Blender (dev/test_sketchfit.py).

Everything is measured in one length u = Tolerance x the size of a screen pixel in mm: points go as long as
none that is gone lies u / 2 or more from the line put in its place; a third as many spans as points are left; spans + degree of these points
become the CVs, moved four times towards the stroke; with enough points up to twelve least-squares fits at the nearest places of the curve
follow. Where many points are left and plain least squares holds the tolerance, that is the curve.
Where too few points are picked, spans are halved: which one, on which leg the new CV comes, whether the hull is smoothed first, which moves are
refused, how often the CVs move, when it ends and whether the least squares stay all go by one measure, the largest distance of the curve's
places from the thinned stroke (`gaps`; SKETCH_2027.md, "One measure")."""
import math

import numpy as np

from .curvefit import Basis

ROUNDS = 12
FILM = 0.4 / 0.285         # width over height of Alias' film: in a window wider than this the angle of view goes over the width
WORSE, TOO_BAD = 1.2, 1.5  # a halving that leaves the curve this many times as far off as it was (the recordings: 1.18 .. 1.21, 1.49 .. 1.52)
REACH = 9.63               # times the largest gap: a CV is not moved that far (the recordings: 9.600 .. 9.656)
PLENTY = 9                 # points of the thinned stroke a span
NEARLY = 1e-3              # (of the limit: costs taken for equal in a stroke given in space only, whose digits are rounded; on whole pixels: none)


def perspective_size(distance, tangent, width, height):
    """The size in mm that Alias 2027.1 takes for a pixel in a perspective view (measured 2026-12-28, SKETCH_2027.md): the distance from the eye
    to the point looked at x tan(angle of view) / the window's height in pixels, wherever the stroke lies. (The true size there would be
    2 x distance x tan(angle / 2) / width.) tangent: of the angle of one pixel in the middle of the window. From 90 degrees on infinite:
    Alias makes no curve there; here the fit is then plain least squares."""
    half = tangent * max(width, FILM * height) / 2.0
    return distance * 2.0 * half / (1.0 - half * half) / height if half < 1.0 else np.inf


def heights(P, r):
    """How far each inner point of the row r lies from the line through its two neighbours."""
    a, b, c = P[r[:-2]], P[r[1:-1]], P[r[2:]]
    w, v = c - a, b - a
    L = np.einsum("ij,ij->i", w, w)
    along = np.einsum("ij,ij->i", w, v) / np.where(L > 0.0, L, 1.0)
    return np.linalg.norm(v - along[:, None] * w, axis=1)


def cost(a, b, v):
    """The largest distance of the points a + v from the line a b, with the rounding of Alias 2027.1. On whole pixels many points cost exactly
    the same, and which of them goes first can change the curve; in Alias the last digit of this very formula decides, the unit direction being
    w times 1 / |w| (97 of 97 strokes drawn for it, SKETCH_2027.md, "Equally cheap points"). That is rounding, not geometry, so the steps must
    stay as they are: 64-bit numbers, every product, sum and root rounded on its own. Hence Python's own arithmetic and one plain numpy step at
    a time; no `@`, einsum, norm or hypot (those may join a product and a sum into one rounding, on arm64 more than elsewhere), no sum() (it corrects
    its rounding). dev/test_sketchfit.py checks it against exact fractions."""
    w = [float(q) - float(p) for p, q in zip(a, b)]
    L = w[0] * w[0]
    for q in w[1:]:
        L = L + q * q
    if L > 0.0:
        one = 1.0 / math.sqrt(L)
        w = [q * one for q in w]
        along = v[:, 0] * w[0]
        for i in range(1, len(w)):
            step = v[:, i] * w[i]
            along = along + step
        v = [np.subtract(v[:, i], along * w[i]) for i in range(len(w))]
    else:
        v = [v[:, i] for i in range(len(w))]
    d = v[0] * v[0]
    for q in v[1:]:
        step = q * q
        d = d + step
    return math.sqrt(d.max())


def thin(P, limit, equal=0.0):
    """Numbers of the stroke's points that stay. A point costs the largest distance, from the line of its two neighbours, of all the stroke's
    points between these, those gone before too; the cheapest goes first (of equal ones the first), until none costs less than limit.
    P: whole pixels (their differences are exact, so neither the place in the window nor the scene's scale plays a part); else equal > 0."""
    r = list(range(len(P)))

    def at(i):
        a, b = r[i - 1], r[i + 1]
        return cost(P[a], P[b], P[a + 1:b] - P[a])
    costs = np.array([np.inf] + [at(i) for i in range(1, len(r) - 1)] + [np.inf])
    while len(r) > 2 and costs.min() < limit * (1.0 - 1e-6):       # (exactly the limit, 1.5 pixels, happens: such a point stays)
        i = int((costs <= costs.min() + equal * limit).argmax())
        del r[i]
        costs = np.delete(costs, i)
        for j in (i - 1, i):
            if 0 < j < len(r) - 1:
                costs[j] = at(j)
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
    """(leg, share of the leg not held to 0 .. 1, distance) of the nearest leg of a polyline; of two equally near ones (their common point is
    the nearest place) the first, as in Alias, not the one the last digit favours."""
    A, D, L = legs
    t = np.einsum("ij,ij->i", p - A, D) / L
    e = np.linalg.norm(A + np.clip(t, 0.0, 1.0)[:, None] * D - p, axis=1)
    j = int((e <= e.min() + 1e-9 * float(L.max()) ** 0.5).argmax())
    return j, float(t[j]), float(e[j])


def moved(Q, C, k, degree, times=4, smooth=False, reach=np.inf):
    """The CVs with the inner ones moved, all at once, `times` times: from the place of the curve (12 points a CV) nearest to the CV to the line
    of the nearest leg of the stroke Q (also beyond the leg's ends), 0.58 of the way, over the CV's own weight at that place. smooth: the inner CVs first go 1 / 26 of the way to the middle of their neighbours, once.
    reach: a CV whose whole move (not the 0.58 of it) would be longer than this is refused, it stays for this round."""
    basis, n = _basis(k, degree), len(C)
    last, stroke = 12 * n - 1, _legs(Q)
    S = basis(np.linspace(0.0, 1.0, last + 1))
    for i in range(times):
        legs = _legs(S @ C)                          # (of the hull not smoothed yet: so Alias' numbers want it)
        if smooth and i == 0:
            C = np.r_[C[:1], C[1:-1] + (0.5 * (C[:-2] + C[2:]) - C[1:-1]) / 26.0, C[-1:]]
        new = C.copy()
        for a in range(1, n - 1):
            j, t, _e = _nearest(legs, C[a])
            p = legs[0][j] + t * legs[1][j]
            share = float(basis(min(1.0, max(0.0, (j + t) / last)))[0, a])
            j, t, _e = _nearest(stroke, p)
            step = stroke[0][j] + t * stroke[1][j] - p
            if share > 0.125 and np.linalg.norm(step) <= reach * share:      # (a smaller share: the place belongs to another CV)
                new[a] = C[a] + 0.58 * step / share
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


def refitted(Q, C, k, degree, before=np.inf):
    """The CVs after least squares at the nearest places of the curve, again and again: 12 times, or until the largest distance grows.
    before: the largest distance to begin with: where the first fit does not come below it, C stays as it is."""
    basis, last, off = _basis(k, degree), 12 * len(C) - 1, np.inf
    S = basis(np.linspace(0.0, 1.0, last + 1))
    for i in range(ROUNDS):
        legs = _legs(S @ C)
        t = np.clip([(j + s) / last for j, s, _e in (_nearest(legs, q) for q in Q)], 0.0, 1.0)
        t[0], t[-1] = 0.0, 1.0
        D = squares(Q, t, k, degree)
        e = float(np.linalg.norm(basis(t) @ D - Q, axis=1).max())
        if i == 0 and e >= before:
            break
        C = D
        if e >= off:                                 # (this last one, farther off, is Alias' curve all the same)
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


def gaps(Q, C, k, degree):
    """(places of the curve, 12 a CV, their distances from the stroke Q)"""
    places, legs = _basis(k, degree)(np.linspace(0.0, 1.0, 12 * len(C))) @ C, _legs(Q)
    return places, np.array([_nearest(legs, p)[2] for p in places])


def _split(k, C, degree, places, far):
    """(span to halve, hull leg that gets the new CV): the span of the curve's place farthest from the stroke, and of the legs along this span
    the one nearest to that place."""
    i = int(far.argmax())
    s = int(np.clip(np.searchsorted(k, i / (len(far) - 1), "right") - 1, 0, len(k) - 2))
    return s, min(range(s, s + degree), key=lambda a: _nearest(_legs(C[a:a + 2]), places[i])[2])


def fit(P, degree, u, most, screen=None, pixels=None):
    """(knots 0 .. 1 without the end ones' repeats, CVs) of the curve through the stroke P (n, 3) with `most` spans at most, or None where
    too few points are left (a stroke nearly straight or shorter than some pixels).
    screen, pixels: the stroke on the screen (n, 2) and the tolerance in pixels, where they are known: it is thinned there, all else is done in
    space with u = tolerance x the size of a pixel (in a perspective view: perspective_size)."""
    T = thin(P, 0.5 * u, NEARLY) if screen is None else thin(np.asarray(screen, dtype=float), 0.5 * pixels)
    if len(T) < 4 or len(T) < degree + 1:
        return None
    Q, one = P[T], np.array([0.0, 1.0])
    spans = max(1, min(most, len(T) // 3))
    n = spans + degree

    def enough(cvs):
        return len(T) >= (cvs + 7 if cvs > 4 else 2 * cvs)
    X = picks(P, T, n, u, degree + 1)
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
    # fewer points than wanted: until the curve holds the tolerance a span is halved, a CV put in the middle of one of its legs. Where that left
    # the curve farther off than before, the CVs move twice as often after the next halving; much farther off: there is no next one
    before = np.inf
    while len(k) - 1 < spans:
        places, far = gaps(Q, C, k, degree)
        if far.max() > TOO_BAD * before:
            break
        if far.max() <= u:
            if before == np.inf:
                C = moved(Q, C, k, degree, 3)
            break
        times, before = 6 if far.max() > WORSE * before else 3, float(far.max())
        s, i = _split(k, C, degree, places, far)
        k = np.insert(k, s + 1, 0.5 * (k[s] + k[s + 1]))
        C = moved(Q, np.insert(C, i + 1, 0.5 * (C[i] + C[i + 1]), axis=0), k, degree, times, before > 4.0 * u, REACH * before)
    if enough(len(C)):
        C = refitted(Q, C, k, degree, before)
    return k, C
