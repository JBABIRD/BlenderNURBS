# SPDX-FileCopyrightText: 2026 Surfcore contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blend Curve as Alias 2027.1 solves it (alias_check/BLEND_CURVE_2027.md, "The rule behind all forms"). One curve through the
blend points, its CVs the least of

    sum over the samples of weight^2 x (w3 |C'''|^2 + w2 |C''|^2 + w1 |C'|^2)

at 7 even samples in each span (degree 3: 5, degree 2: 4), weight = the Newton-Cotes number (41 216 27 272 27 216 41) x the span's length; a
knot between two spans is one sample with both weights added, a blend point between two segments a sample of each. A blend point
inside the curve brings one knot for each of its conditions: on the point for an even level, the others beside it (Chord: at 1/3, or 1/5
and 2/5, of the way to each neighbour); with a direction (as G1) it has none on it, and the two parts of its span have 7 samples each.
Relaxed: w3, w2, w1 = 1, 0.01, 0.01; Tight: 1, 10, 1. The parameter: Uniform 1 for each span, Chord the square root of
the chord in cm from blend point to blend point.

It is solved in steps: first every blend point of G1 or more gives the curve its tangent's direction, all else is free; then these
first derivatives are held and the points of G2 or more give the second derivative off the tangent, and so on to G4. Each step is a
linear system. Blend Curve Edit's magnitudes change a derivative along the tangent between two steps."""
from functools import lru_cache

import numpy as np

WEIGHTS = {"RELAXED": (1.0, 0.01, 0.01), "TIGHT": (1.0, 10.0, 1.0)}          # of the third, second, first derivative
SAMPLES = {2: (1 / 8, 3 / 8, 3 / 8, 1 / 8), 3: (7 / 90, 32 / 90, 12 / 90, 32 / 90, 7 / 90)}            # degree + 2 samples, at most 7
SAMPLES7 = (41 / 840, 216 / 840, 27 / 840, 272 / 840, 27 / 840, 216 / 840, 41 / 840)
CAP = {1: 0, 2: 1, 3: 2, 5: 4, 7: 4}                                         # the most continuity a degree holds (Alias)


def extra_spans(degree, level):
    """Spans an end of continuity `level` adds beside the one every segment has: one on the third of the range next to it, two
    on the first two fifths (Uniform: all spans alike)."""
    return max(0, min(level, CAP.get(degree, degree - 1)) - (degree - 1) // 2)


def basis(degree, knots, k, u, span):
    """The k-th derivative at u of every basis function, taken in the span knots[span] .. knots[span + 1]."""
    n, p, s, V = len(knots) - degree - 1, degree, span, knots
    c = np.eye(n)
    if k > degree:
        return np.zeros(n)
    for _ in range(k):
        c = np.array([p * (c[j + 1] - c[j]) / (V[j + p + 1] - V[j + 1]) if V[j + p + 1] > V[j + 1] else np.zeros(n)
                      for j in range(len(c) - 1)])
        p, s, V = p - 1, s - 1, V[1:-1]
    d = [c[j + s - p] for j in range(p + 1)]
    for r in range(1, p + 1):
        for j in range(p, r - 1, -1):
            a = (u - V[j + s - p]) / (V[j + 1 + s - r] - V[j + s - p])
            d[j] = (1 - a) * d[j - 1] + a * d[j]
    return d[p]


@lru_cache(maxsize=64)
def form(degree, knots, shape, cuts=()):
    """The quadratic form of the CVs; cuts: the parameters of the inner blend points. (Both tuples; the result is shared.)"""
    nc = SAMPLES.get(degree, SAMPLES7)
    n, samples, first = len(knots) - degree - 1, [], True
    for s in range(degree, n):
        if knots[s + 1] <= knots[s]:
            continue
        tol = 1e-9 * knots[-1]
        ends = [knots[s], *(c for c in cuts if knots[s] + tol < c < knots[s + 1] - tol), knots[s + 1]]
        for a, b in zip(ends, ends[1:]):
            h = b - a
            for j, w in enumerate(nc):
                if j == 0 and not first:
                    samples[-1][2] = s              # (degree 3: the third derivative of the span after the knot)
                if j == 0 and not first and not any(abs(a - c) < tol for c in cuts):
                    samples[-1][1] += h * w
                else:
                    samples.append([a + h * j / (len(nc) - 1), h * w, s])
            first = False
    F = np.zeros((n, n))
    for u, w, s in samples:
        for k, f in zip((3, 2, 1), WEIGHTS[shape]):
            b = basis(degree, knots, k, u, s)
            F += f * w * w * np.outer(b, b)
    return F


def solve(degree, knots, places, points, shape="RELAXED"):
    """The CVs (n x 3). places: the blend points' knot values (the first and the last one the curve's ends); points: for each
    {"p": place, "level": 0 .. 4, "t": unit tangent along the curve, "k", "r3", "r4": the 2nd to 4th derivative by arc length there,
    "f", "c", "j": the magnitudes, "back": these are seen from the end of the curve, "d1": the first derivative, given as a whole
    (instead of a level)}. Only "p" is needed at level 0."""
    n, cap = len(knots) - degree - 1, CAP.get(degree, degree - 1)
    F = form(degree, tuple(knots), shape, tuple(places[1:-1]))
    F = F / np.abs(F).max()
    o = np.asarray(points[0]["p"], dtype=np.float64)
    size = max(float(np.linalg.norm(np.asarray(q["p"]) - o)) for q in points) or 1.0
    state = []
    for at, q in zip(places, points):
        span = n - 1 if at >= knots[-1] else max(i for i in range(degree, n) if knots[i] <= at)
        lev = min(int(q.get("level", 0)), cap)
        st = {"q": q, "lev": lev, "N": [basis(degree, knots, k, at, span) for k in range(lev + 1)],
              "held": [(np.asarray(q["p"], dtype=np.float64) - o) / size], "a": [0.0] * 5, "b": [0.0] * 5}
        if q.get("d1") is not None:
            st["N"] = [basis(degree, knots, k, at, span) for k in range(2)]
            st["held"].append(np.asarray(q["d1"], dtype=np.float64) / size)
        elif lev:
            st["t"] = np.asarray(q["t"], dtype=np.float64)
            for i, name in enumerate(("k", "r3", "r4")):           # off the tangent only, lengths in `size`
                v = np.asarray(q.get(name, (0.0, 0.0, 0.0)), dtype=np.float64) * size ** (i + 1)
                st[name] = v if name == "k" else v - st["t"] * float(v @ st["t"])
        state.append(st)

    def normal(st, s):
        """The s-th derivative's part off the tangent, from the input's derivatives and the steps before."""
        (v, a2), k = st["a"][1:3], st["k"]
        if s == 1:
            return np.zeros(3)
        if s == 2:
            return v * v * k
        if s == 3:
            return v ** 3 * st["r3"] + 3 * v * st["b"][2] * k
        return v ** 4 * st["r4"] + 6 * v * v * a2 * st["r3"] + (4 * v * (st["b"][3] + v ** 3 * float(k @ k)) + 3 * a2 * a2) * k

    P = None
    for s in range(0 if max(st["lev"] for st in state) == 0 else 1, max(st["lev"] for st in state) + 1):
        free = [st for st in state if st["lev"] >= s > 0]          # unknown: their s-th derivative along the tangent
        rows = [(N, v) for st in state for N, v in zip(st["N"], st["held"])] + [(st["N"][s], normal(st, s)) for st in free]
        C, rhs = np.array([r for r, _ in rows]), np.array([v for _, v in rows])
        m, i0 = len(rows), len(rows) - len(free)
        # the CVs depend on the right-hand sides in the same way in x, y and z: solve once for the unit columns
        K = np.block([[F, C.T], [C, np.zeros((m, m))]])
        X = np.linalg.solve(K, np.vstack([np.zeros((n, m)), np.eye(m)]))
        base, lag = X[:n], X[n:]                                   # P = base @ rhs; the multipliers = lag @ rhs
        if free:                                                   # nothing pulls a free derivative along t: t . multiplier = 0
            T = np.array([st["t"] for st in free])
            A = lag[i0:, i0:] * (T @ T.T)
            b = -np.einsum("ij,ij->i", lag[i0:] @ rhs, T)
            x = np.linalg.solve(A, b)
            for i, st in enumerate(free):
                before = float(x[i])
                st["b"][s] = before
                q = st["q"]
                if s == 1:
                    before *= float(q.get("f", 1.0))
                    st["b"][1] = before
                elif s in (2, 3):
                    way = -1.0 if s == 2 and q.get("back") else 1.0
                    before += way * (float(q.get("cj"[s - 2], 1.0)) - 1.0) * abs(st["a"][1])
                st["a"][s] = before
                rhs[i0 + i] = rhs[i0 + i] + before * st["t"]
                st["held"].append(rhs[i0 + i].copy())
        P = base @ rhs
    if not np.isfinite(P).all():
        raise ValueError("no blend found for these curves")
    return P * size + o


def inner_spans(level):
    """Knots a blend point inside the curve adds on each of its sides; one of even level has one at the point as well (Alias: one
    knot for each condition; a direction counts as G1)."""
    return (level + 1) // 2


def side(sc, crv, end):
    """(point, tangent leaving into the blend, 2nd, 3rd, 4th derivative by arc length) at an end of a curve tuple."""
    k = crv[1]
    u = float(k[len(k) - crv[0] - 1]) if end == "end" else float(k[crv[0]])
    d = [np.asarray(v, dtype=np.float64) for v in sc.curve_eval(crv, u, 4)]
    while len(d) < 5:
        d.append(np.zeros(3))
    v = float(np.linalg.norm(d[1]))
    if v < 1e-12:
        raise ValueError("an input curve has no direction at its blend point")
    t = d[1] / v
    v1 = float(d[2] @ t)
    k2 = (d[2] - v1 * t) / v ** 2
    v2 = float(d[3] @ t) + v ** 3 * float(k2 @ k2)
    r3 = (d[3] - 3 * v * v1 * k2 - v2 * t) / v ** 3
    v3 = float(d[4] @ t) + 3 * v ** 4 * float(k2 @ r3) - 6 * v * v * v1 * float(r3 @ t)
    r4 = (d[4] - 6 * v * v * v1 * r3 - (4 * v * v2 + 3 * v1 * v1) * k2 - v3 * t) / v ** 4
    return (d[0], t, k2, r3, r4) if end == "end" else (d[0], -t, k2, -r3, r4)


def blend(sc, ta, end_a, tb, end_b, levels, degree=5, shape="RELAXED", cm=None, edits=({}, {}), inner=(), after=(),
          one_cm=1.0):
    """(degree, knots, CVs) of the blend from curve tuple ta (at end_a) through the points `inner` to tb (at end_b) and on through
    the points `after`. levels: the continuity 0 .. 4 at both ends; cm: the length of one unit in cm for Curve Knot Spacing Chord,
    None for Uniform; edits: {"f", "c", "j"} of both ends; inner, after: {"p": place, "t": unit direction or None, "ray": True for
    Directed (the first derivative is the direction, 1 cm long), else Parallel (its length and sign are free)}; one_cm: 1 cm in the
    points' unit.

    Measured in Alias: every pair of ends at degree 2 to 7, one and two inner points without and with a direction (Directed) at
    degree 3, 5 and 7, an end G0 to G4 (of a straight input) with a point after it, all with Uniform and Chord; Parallel with Uniform
    at degree 5. Concluded: Parallel with Chord or another degree, a curved input at an end with points after it."""
    cap = CAP.get(degree, degree - 1)
    (pa, da, ka, ra3, ra4), (pb, db, kb, rb3, rb4) = side(sc, ta, end_a), side(sc, tb, end_b)
    if float(np.linalg.norm(pa - pb)) < 1e-12 and not len(inner):      # (through inner points: a closed loop)
        raise ValueError("the two curve ends touch; nothing to blend")
    la, lb = (min(v, cap) for v in levels)
    first = {"p": pa, "t": da, "k": ka, "r3": ra3, "r4": ra4, "level": la, **edits[0]}
    last = {"p": pb, "t": -db, "k": kb, "r3": -rb3, "r4": rb4, "level": lb, "back": True,
            **edits[1]}                                # (side: seen from the end of the blend)

    def free(q):
        e = {"p": np.asarray(q["p"], dtype=np.float64), "level": 0}
        if q.get("t") is not None and cap:
            t = np.asarray(q["t"], dtype=np.float64)
            e.update({"d1": t * one_cm} if q.get("ray") else {"level": 1, "t": t}, mid=True)
        return e

    if after:
        last["mid"] = lb % 2 == 1
    points = [first, *map(free, inner), last, *map(free, after)]
    if degree == 1:
        return 1, [0.0] + [float(i) for i in range(len(points))] + [len(points) - 1.0], np.array([q["p"] for q in points])
    knots, places = [0.0], [0.0]
    for i, (p, q) in enumerate(zip(points, points[1:])):
        own = [extra_spans(degree, e["level"]) if j in (0, len(points) - 1) else inner_spans(1 if "d1" in e else e["level"])
               for j, e in ((i, p), (i + 1, q))]
        half = [0.5 if e.get("mid") else 0.0 for e in (p, q)]           # no knot at the point: it is in the middle of a span
        shares = [j / (2 * own[0] + 1) for j in range(1, own[0] + 1)] + [1 - j / (2 * own[1] + 1) for j in range(own[1], 0, -1)]
        if cm is None:
            size = len(shares) + 1.0 - sum(half)
            shares = [(j - half[0]) / size for j in range(1, len(shares) + 1)]
        else:
            size = float(np.linalg.norm(q["p"] - p["p"]) * cm) ** 0.5
            if size < 1e-9:
                raise ValueError("two blend points lie on each other")
        knots += [places[-1] + size * s for s in shares] + ([] if half[1] else [places[-1] + size])
        places.append(places[-1] + size)
    knots = [0.0] * degree + knots + [knots[-1]] * degree
    try:
        return degree, knots, solve(degree, knots, places, points, shape)
    except np.linalg.LinAlgError:
        raise ValueError("no blend found for these curves") from None
