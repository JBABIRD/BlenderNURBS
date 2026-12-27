# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-Surface Draft: Intersect Flanges and Modify Range.

Alias' help: Intersect Flanges "to handle corner conditions when two flange surfaces meet", the flanges extended and trimmed to their
intersection, with the choice Trim or Trim Convert; corners are where the input curves share end points. Compared with Alias 2027.1 for
ruled flanges on one side (alias_check/DRAFT_2027.md, "Intersect Flanges"; `alias` below, history key "miter_rule"); with a crown, as a Single
Surface and in older histories in the plain geometric sense: each flange runs on past its end (its last span continued), is met with its neighbour running on
likewise, and ends at the line where they meet (a gap is closed, an overlap cut). Trim: the extended surface with a trim boundary
there. Trim Convert: an untrimmed surface with the flange's degree and spans, its end edge between the corner and the place where the
far edges meet, straight on a straight flange, with a crown bent along with it (exact for straight flanges; else the deviation is
reported). Double Sided as a Single Surface: both sides end at the corner's lines."""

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
    """A flange surface (U along the curve, V 0 .. 1 across: ruled, or with a crown): it may be evaluated past its ends."""

    def __init__(self, S):
        du, dv, ku, kv, nu, nv, pts, w = S
        if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
            raise ValueError("rational surfaces are not built")
        self.p, self.k, self.S = du, np.asarray(ku, dtype=np.float64), S
        self.q, self.l = dv, np.asarray(kv, dtype=np.float64)
        self.P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
        self.a, self.b = float(self.k[du]), float(self.k[-du - 1])

    def at(self, u, v):
        row = spline_at(self.p, self.k, self.P, u)
        return spline_at(self.q, self.l, row, self.l[self.q] + v * (self.l[-self.q - 1] - self.l[self.q]))

    def nodes(self):
        """The places across (0 .. 1) that a surface with this V basis is set by."""
        q, n = self.q, self.P.shape[1]
        g = np.array([self.l[i + 1:i + q + 1].mean() for i in range(n)])
        return (g - self.l[q]) / (self.l[-q - 1] - self.l[q])

    def surface(self, P, knots=None):
        _du, dv, ku, kv, _nu, _nv, _pts, _w = self.S
        return (self.p, dv, list(map(float, ku if knots is None else knots)), list(kv), len(P), P.shape[1],
                [tuple(map(float, x)) for x in P.reshape(-1, 3)], None)

    def widened(self, lo, hi):
        """The surface running from lo to hi (the same inner knots; exact)."""
        from .curveedit import basis_matrix
        if lo >= self.a and hi <= self.b:
            return self.S
        p, lo, hi = self.p, min(lo, self.a), max(hi, self.b)
        k = np.concatenate([[lo] * (p + 1), self.k[p + 1:-p - 1], [hi] * (p + 1)])
        g = np.array([k[i + 1:i + p + 1].mean() for i in range(len(k) - p - 1)])
        B = basis_matrix(k, p, g)
        R = np.array([spline_at(p, self.k, self.P, u) for u in g])
        return self.surface(np.linalg.solve(B, R.reshape(len(g), -1)).reshape(R.shape), knots=k)


def meeting_line(A, end_a, B, end_b, vs, start=0.0):
    """Where flange A meets its neighbour B, both continued past their ends (0 start, 1 end) at the common corner: A's parameter u
    at the heights `vs` (0 .. 1); None when they meet in A's own end already. start: the height of the curves they are built on."""
    u0, w0 = (A.a, A.b)[end_a], (B.a, B.b)[end_b]
    size = float(np.linalg.norm(np.ptp(np.vstack([A.P.reshape(-1, 3), B.P.reshape(-1, 3)]), axis=0)))
    if max(np.linalg.norm(A.at(u0, v) - B.at(w0, v)) for v in (0.0, 0.5, 1.0)) <= 1e-7 * size:
        return None
    h = np.array([1e-6 * (A.b - A.a), 1e-6 * (B.b - B.a), 1e-6])

    def meet(x, v):
        def miss(y):
            return A.at(y[0], v) - B.at(y[1], y[2])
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
        return x
    first = np.array([u0, w0, start])
    if np.linalg.norm(A.at(u0, start) - B.at(w0, start)) > 1e-9 * size:     # (a crown lifts the middle off the curve)
        first = meet(first, start)
    out = np.empty(len(vs))
    for order in ([i for i in range(len(vs)) if vs[i] >= start], [i for i in reversed(range(len(vs))) if vs[i] < start]):
        X, V = [first], [start]
        for i in order:
            v = float(vs[i])
            if v == V[-1]:
                out[i] = X[-1][0]
                continue
            x = X[-1] + (X[-1] - X[-2]) * ((v - V[-1]) / (V[-1] - V[-2])) if len(X) > 1 else X[-1] + (0.0, 0.0, v - V[-1])
            X.append(meet(x, v))
            V.append(v)
            out[i] = X[-1][0]
    return out


def _far_end(A, end_a, B, end_b):
    """Where the far edge of flange A ends as in Alias' Trim Convert: the flange whose far edge (continued) meets the other one within its height
    sets a straight line from the corner; the other one's far end is this line carried on by 1 / that height. (A's parameter, the point.)"""
    def meet(P, u, Q, w):
        x, h = np.array([u, w, 1.0]), np.array([1e-6 * (P.b - P.a), 1e-6 * (Q.b - Q.a), 1e-6])
        size = float(np.linalg.norm(np.ptp(np.vstack([P.P.reshape(-1, 3), Q.P.reshape(-1, 3)]), axis=0)))
        for _ in range(40):
            J = np.column_stack([(P.at(y[0], 1.0) - Q.at(y[1], y[2]) - P.at(z[0], 1.0) + Q.at(z[1], z[2])) / (2.0 * h[i])
                                 for i, (y, z) in enumerate((x + e, x - e) for e in np.diag(h))])
            try:
                step = np.linalg.solve(J, Q.at(x[1], x[2]) - P.at(x[0], 1.0))
            except np.linalg.LinAlgError:
                raise ValueError("the flanges do not meet at the corner") from None
            x = x + step
            if np.abs(step / h).max() < 1e-4:
                break
        if not np.isfinite(x).all() or x[2] <= 0.0 or np.linalg.norm(P.at(x[0], 1.0) - Q.at(x[1], x[2])) > 1e-8 * size:
            raise ValueError("the flanges do not meet at the corner")
        return x
    u0, w0 = (A.a, A.b)[end_a], (B.a, B.b)[end_b]
    x = meet(A, u0, B, w0)
    if x[2] <= 1.0 + 1e-9:
        return float(x[0]), A.at(x[0], 1.0)
    y = meet(B, w0, A, u0)
    c = A.at(u0, 0.0)
    X = c + (B.at(y[0], 1.0) - c) / y[2]
    u, h = float(x[0]), 1e-5 * (A.b - A.a)      # A's far edge nearest to it
    for _ in range(40):
        p, q, r = A.at(u - h, 1.0), A.at(u, 1.0), A.at(u + h, 1.0)
        d1, d2 = (r - p) / (2.0 * h), (r - 2.0 * q + p) / (h * h)
        g = float(d1 @ d1 + (q - X) @ d2)
        s = float((q - X) @ d1) / (g if g > 0.1 * float(d1 @ d1) else float(d1 @ d1))
        u -= s
        if abs(s) < 1e-10 * (A.b - A.a):
            break
    return u, X


def intersect_flanges(sc, S, partners, convert, tol, middle=False, alias=False):
    """The flange S ended at its neighbours: partners = [(surface, its end 0 / 1) or None, at S's start and end]; middle: the
    curve runs along the middle of S (Double Sided, Single Surface); alias: ruled flanges as Alias 2027.1 ends them.
    (surface, trim loops or None, note)."""
    from .curveedit import basis_matrix
    A = Flange(S)
    straight = A.P.shape[1] == 2
    nodes = A.nodes()
    vs = np.unique(np.concatenate([np.linspace(0.0, 1.0, 33 if straight else 65), nodes, [0.5]]).round(14))
    start = 0.5 if middle else 0.0
    lines = [meeting_line(A, e, Flange(p[0]), p[1], vs, start) if p else None for e, p in enumerate(partners)]
    if lines[0] is None and lines[1] is None:
        return S, None, ""
    lo, hi = (ln if ln is not None else np.full(len(vs), (A.a, A.b)[e]) for e, ln in enumerate(lines))
    if float((hi - lo).min()) < 1e-3 * (A.b - A.a):
        raise ValueError("the flanges are longer than the corners leave room for")
    alias = alias and straight and not middle
    ends = [float(lo.min()), float(hi.max())]
    if alias and not convert:                   # Alias carries an end that is too short on by half the surface's own length, start first
        a, b = A.a, A.b
        while a > ends[0]:
            a -= 0.5 * (b - a)
        while b < ends[1]:
            b += 0.5 * (b - a)
        ends = [a, b]
    wide = A.widened(*ends)
    v0, v1 = float(wide[3][0]), float(wide[3][-1])
    if not convert:
        up, f = v0 + (v1 - v0) * vs, np.linspace(0.0, 1.0, 33)[1:-1]
        loop = ([(lo[0] + (hi[0] - lo[0]) * t, v0) for t in (0.0, *f)] + list(zip(hi, up))
                + [(hi[-1] + (lo[-1] - hi[-1]) * t, v1) for t in f] + list(zip(lo, up))[:0:-1])
        return wide, [[tuple(map(float, q)) for q in loop]], ""
    n = A.P.shape[0]
    ts = np.linspace(A.a, A.b, max(200, 12 * n))
    B = basis_matrix(A.k, A.p, ts)
    rows = np.empty((n, len(nodes), 3))                 # at each node across: the row between the two lines, as a curve
    for j, v in enumerate(nodes):
        i = int(np.argmin(np.abs(vs - v)))
        a, b = lo[i], hi[i]
        if a == A.a and b == A.b and v == 0.0:
            rows[:, j] = A.P[:, 0]
            continue
        if alias and v == 1.0:
            (a, pa), (b, pb) = ((_far_end(A, e, Flange(p[0]), p[1]) if p and lines[e] is not None else ((A.a, A.b)[e], None))
                                for e, p in enumerate(partners))
        T = np.array([A.at(a + (b - a) * (t - A.a) / (A.b - A.a), v) for t in ts])
        if alias and v == 1.0:                  # (what the end is off the edge fades out toward the other end)
            f = ((ts - A.a) / (A.b - A.a))[:, None]
            T = T + (0.0 if pa is None else (pa - T[0]) * (1.0 - f)) + (0.0 if pb is None else (pb - T[-1]) * f)
        rows[0, j], rows[-1, j] = T[0], T[-1]
        if n > 2:
            rows[1:-1, j] = np.linalg.lstsq(B[:, 1:-1], T - np.outer(B[:, 0], T[0]) - np.outer(B[:, -1], T[-1]), rcond=None)[0]
    across = basis_matrix(A.l, A.q, A.l[A.q] + nodes * (A.l[-A.q - 1] - A.l[A.q]))
    P = np.linalg.solve(across, rows.transpose(1, 0, 2).reshape(len(nodes), -1)).reshape(len(nodes), n, 3).transpose(1, 0, 2)
    new = A.surface(P)
    uv = [(float(u), float(v)) for u in np.linspace(A.a, A.b, 21) for v in np.linspace(new[3][0], new[3][-1], 5 if straight else 9)]
    dev = max(sc.surface_closest(wide, tuple(q))[2] for q in sc.surface_eval(new, uv)[0])
    return new, None, f"Trim Convert: deviation {dev:.3g}" if dev > tol else ""


def draft_sides(sc, curves, pull, tol):
    """The side a positive draft angle tilts to from free curves, as Alias 2027.1 (alias_check/DRAFT_2027.md, "The side"): +1 the left of the curve's
    direction seen against the pull, -1 the right. Curves that meet end to end tilt to one side, away from the way the chain turns: the normal
    of the best plane through it (on the pull's side) and the turn from its first to its last direction about it tell. Straight ones and closed
    ones: the left."""
    pull = np.asarray(pull, dtype=np.float64)
    partner, _sign = corner_partners(curves, tol)
    out, done = [1.0] * len(curves), set()

    def walk(i, e):
        """The chain from curve i, entered at its end e: [(curve, runs along)]; None: closed."""
        way, first = [], i
        while True:
            way.append((i, e == 0))
            p = partner[i][1 - e]
            if p is None:
                return way
            i, e = p
            if i == first:
                return None
    for i in range(len(curves)):
        if i in done:
            continue
        back = walk(i, 1)
        if back is None:                        # (closed: every curve as it is)
            done.update(j for j, _f in walk_closed(partner, i))
            continue
        way = [(j, not f) for j, f in reversed(back)]
        j, f = way[-1]
        p = partner[j][1 if f else 0]
        if p is not None:
            way += walk(*p) or []
        done.update(j for j, _f in way)
        if way[0][0] != min(j for j, _f in way):     # (told along the first curve picked)
            k = next(f for j, f in way if j == min(q for q, _f in way))
            if not k:
                way = [(j, not f) for j, f in reversed(way)]
        Q, T, L = [], [], []
        for j, f in way:
            c = curves[j]
            ts = np.linspace(c[1][c[0]], c[1][-c[0] - 1], 101)
            E = [sc.curve_eval(c, float(t), 1) for t in (ts if f else ts[::-1])]
            q = np.array([e[0] for e in E])
            Q.append(0.5 * (q[1:] + q[:-1]))
            L.append(np.linalg.norm(np.diff(q, axis=0), axis=1))
            T += [np.array(E[0][1]) * (1.0 if f else -1.0), np.array(E[-1][1]) * (1.0 if f else -1.0)]
        a, b = T[0], T[-1]
        size = float(np.linalg.norm(a) * np.linalg.norm(b))
        if size < 1e-300:
            continue
        Q, L = np.vstack(Q), np.concatenate(L)
        mid = (Q * L[:, None]).sum(0) / L.sum()
        n = np.linalg.eigh((Q - mid).T @ ((Q - mid) * L[:, None]))[1][:, 0]
        turn = float(np.cross(a, b) @ n) / size
        s = turn * float(n @ pull) / max(float(np.linalg.norm(pull)), 1e-300)
        if s > 1e-6 and abs(turn) > 0.01745:    # (1 degree: recorded curves in space went left at 0.8, right at 1.3)
            for j, f in way:
                out[j] = -1.0 if f else 1.0
        else:
            for j, f in way:
                out[j] = 1.0 if f else -1.0
    return out


def walk_closed(partner, i):
    """The curves of a closed chain, from curve i on."""
    out, j, e = [], i, 0
    while True:
        out.append((j, e == 0))
        j, e = partner[j][1 - e]
        if j == i:
            return out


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
