# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-Surface Draft: Intersect Flanges and Modify Range.

Alias' help: Intersect Flanges "to handle corner conditions when two flange surfaces meet", the flanges extended and trimmed to their
intersection, with the choice Trim or Trim Convert; corners are where the input curves share end points. Built in the plain geometric
sense, not compared with Alias: each flange runs on past its end (its last span continued), is met with its neighbour running on
likewise, and ends at the line where they meet (a gap is closed, an overlap cut). Trim: the extended surface with a trim boundary
there. Trim Convert: an untrimmed surface with the flange's degree and spans, its end edge straight between the corner and the place
where the far edges meet (exact for straight flanges; else the deviation is reported)."""

import numpy as np


def curve_range(sc, crv, f0, f1):
    """The part of a curve between two fractions of its length (Modify Range, as the Tube Flange's)."""
    from .curveedit import _norm_param
    f0, f1 = sorted((min(max(float(f0), 0.0), 1.0), min(max(float(f1), 0.0), 1.0)))
    if f1 - f0 < 1e-6:
        raise ValueError("the range is empty")
    ts = np.linspace(crv[1][crv[0]], crv[1][-crv[0] - 1], 2001)
    P = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in ts])
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    a, b = (float(np.interp(f * sl[-1], sl, ts)) for f in (f0, f1))
    start = np.array(sc.curve_eval(crv, a, 0)[0])
    if f1 < 1.0:
        crv = sc.curve_split(crv, _norm_param(crv, b))[0]
    if f0 > 0.0:                                # (the pieces are parameterized anew)
        crv = sc.curve_split(crv, _norm_param(crv, sc.curve_closest(crv, tuple(map(float, start)))[0]))[1]
    return crv


def spline_at(p, k, P, u):
    """A B-spline's point at u, its end spans continued past its ends (de Boor)."""
    n = len(P)
    j = min(max(int(np.searchsorted(k, u, side="right")) - 1, p), n - 1)
    while k[j] == k[j + 1]:
        j -= 1
    d = [P[j - p + i] for i in range(p + 1)]
    for r in range(1, p + 1):
        for i in range(p, r - 1, -1):
            a = (u - k[j - p + i]) / (k[j + 1 + i - r] - k[j - p + i])
            d[i] = (1.0 - a) * d[i - 1] + a * d[i]
    return d[p]


class Flange:
    """A ruled surface (U along the curve): its near and far rows, which may be evaluated past their ends."""

    def __init__(self, S):
        du, _dv, ku, _kv, nu, nv, pts, w = S
        if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
            raise ValueError("rational surfaces are not built")
        P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
        self.p, self.k, self.S = du, np.asarray(ku, dtype=np.float64), S
        self.near, self.far = P[:, 0], P[:, -1]
        self.a, self.b = float(self.k[du]), float(self.k[-du - 1])

    def at(self, u, v):
        n = spline_at(self.p, self.k, self.near, u)
        return n + v * (spline_at(self.p, self.k, self.far, u) - n)

    def surface(self, near, far, knots=None):
        """The surface with these two rows, the rows between them evenly spaced as they were."""
        _du, dv, ku, kv, _nu, nv, _pts, _w = self.S
        P = [tuple(map(float, n + (f - n) * j / (nv - 1))) for n, f in zip(near, far) for j in range(nv)]
        return (self.p, dv, list(map(float, ku if knots is None else knots)), list(kv), len(near), nv, P, None)

    def widened(self, lo, hi):
        """The surface running from lo to hi (the same inner knots; exact)."""
        from .curveedit import basis_matrix
        if lo >= self.a and hi <= self.b:
            return self.S
        p, lo, hi = self.p, min(lo, self.a), max(hi, self.b)
        k = np.concatenate([[lo] * (p + 1), self.k[p + 1:-p - 1], [hi] * (p + 1)])
        g = np.array([k[i + 1:i + p + 1].mean() for i in range(len(k) - p - 1)])
        B = basis_matrix(k, p, g)
        rows = [np.linalg.solve(B, np.array([spline_at(p, self.k, R, u) for u in g])) for R in (self.near, self.far)]
        return self.surface(*rows, knots=k)


def meeting_line(A, end_a, B, end_b, n=33):
    """Where flange A meets its neighbour B, both continued past their ends (0 start, 1 end) at the common corner: A's parameter u
    at the heights v = 0 .. 1 (n of them); None when they meet in A's own end already."""
    u0, w0 = (A.a, A.b)[end_a], (B.a, B.b)[end_b]
    size = float(np.linalg.norm(np.ptp(np.vstack([A.near, A.far, B.near, B.far]), axis=0)))
    if np.linalg.norm(A.at(u0, 1.0) - B.at(w0, 1.0)) <= 1e-7 * size:
        return None
    h = np.array([1e-6 * (A.b - A.a), 1e-6 * (B.b - B.a), 1e-6])
    X = [np.array([u0, w0, 0.0])]
    for v in np.linspace(0.0, 1.0, n)[1:]:
        def miss(y, v=v):
            return A.at(y[0], v) - B.at(y[1], y[2])
        x = 2.0 * X[-1] - X[-2] if len(X) > 1 else X[-1].copy()
        for _ in range(30):
            J = np.column_stack([(miss(x + e) - miss(x - e)) / (2.0 * e[i]) for i, e in enumerate(np.diag(h))])
            try:
                step = np.linalg.solve(J, -miss(x))
            except np.linalg.LinAlgError:
                raise ValueError("the flanges do not meet at the corner") from None
            x = x + step
            if np.abs(step / h).max() < 1e-4:
                break
        if not np.isfinite(x).all() or np.linalg.norm(miss(x)) > 1e-8 * size or abs(x[0] - u0) > 10.0 * (A.b - A.a) \
                or abs(x[1] - w0) > 10.0 * (B.b - B.a):
            raise ValueError("the flanges do not meet at the corner")
        X.append(x)
    return np.array(X)[:, 0]


def intersect_flanges(sc, S, partners, convert, tol):
    """The flange S ended at its neighbours: partners = [(surface, its end 0 / 1) or None, at S's start and end].
    (surface, trim loops or None, note)."""
    from .curveedit import basis_matrix
    A = Flange(S)
    lines = [meeting_line(A, e, Flange(p[0]), p[1]) if p else None for e, p in enumerate(partners)]
    if lines[0] is None and lines[1] is None:
        return S, None, ""
    lo, hi = (ln if ln is not None else np.full(33, (A.a, A.b)[e]) for e, ln in enumerate(lines))
    if float((hi - lo).min()) < 1e-3 * (A.b - A.a):
        raise ValueError("the flanges are longer than the corners leave room for")
    wide = A.widened(float(lo.min()), float(hi.max()))
    if not convert:
        v0, v1 = float(wide[3][0]), float(wide[3][-1])
        vs, f = np.linspace(v0, v1, 33), np.linspace(0.0, 1.0, 33)[1:-1]
        loop = ([(lo[0] + (hi[0] - lo[0]) * t, v0) for t in (0.0, *f)] + list(zip(hi, vs))
                + [(hi[-1] + (lo[-1] - hi[-1]) * t, v1) for t in f] + list(zip(lo, vs))[:0:-1])
        return wide, [[tuple(map(float, q)) for q in loop]], ""
    ts = np.linspace(A.a, A.b, max(200, 12 * len(A.near)))
    T = np.array([spline_at(A.p, A.k, A.far, lo[-1] + (hi[-1] - lo[-1]) * (t - A.a) / (A.b - A.a)) for t in ts])
    B = basis_matrix(A.k, A.p, ts)
    far = np.zeros_like(A.far)
    far[0], far[-1] = T[0], T[-1]
    if len(far) > 2:
        far[1:-1] = np.linalg.lstsq(B[:, 1:-1], T - np.outer(B[:, 0], far[0]) - np.outer(B[:, -1], far[-1]), rcond=None)[0]
    new = A.surface(A.near, far)
    uv = [(float(u), float(v)) for u in np.linspace(A.a, A.b, 21) for v in np.linspace(new[3][0], new[3][-1], 5)]
    dev = max(sc.surface_closest(wide, tuple(q))[2] for q in sc.surface_eval(new, uv)[0])
    return new, None, f"Trim Convert: deviation {dev:.3g}" if dev > tol else ""


def corner_partners(curves, tol):
    """The corners of a set of curves: for each one's [start, end] the (index, end) of the curve that shares this end point, or
    None; and for each curve +1 / -1: -1 when it runs against the first one of its chain."""
    ends = [(np.asarray(c[2][0], dtype=np.float64), np.asarray(c[2][-1], dtype=np.float64)) for c in curves]
    partner = [[None, None] for _ in curves]
    for i in range(len(curves)):
        for e in (0, 1):
            for j in range(i + 1, len(curves)):
                for f in (0, 1):
                    if partner[i][e] is None and partner[j][f] is None and np.linalg.norm(ends[i][e] - ends[j][f]) <= tol:
                        partner[i][e], partner[j][f] = (j, f), (i, e)
    sign = [0.0] * len(curves)
    for s in range(len(curves)):
        todo = [] if sign[s] else [s]
        sign[s] = sign[s] or 1.0
        while todo:
            i = todo.pop()
            for e, p in enumerate(partner[i]):
                if p and not sign[p[0]]:
                    sign[p[0]] = sign[i] * (1.0 if p[1] != e else -1.0)
                    todo.append(p[0])
    return partner, sign
