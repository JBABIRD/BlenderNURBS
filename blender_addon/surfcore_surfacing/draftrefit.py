# SPDX-FileCopyrightText: 2026 The Surfcore authors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-Surface Draft's Refit for Radial, as Alias 2027.1 (alias_check/DRAFT_2027.md; numpy only).

The surface of a Radial draft has the same slope against the pull everywhere, so it can be rolled out flat. Radial's lines leave the curve square to it; with Refit every
line runs straight on in the rolled-out surface (a geodesic) for the length of the draft, past the curve's ends in the tangent plane there. The result is degree 3 along
and 2 across: the first row is the curve, the last row the least-squares fit of the lines' ends (its ends and its directions there held), the middle row the fit of what
the lines' middles ask for."""
import math

import numpy as np

STEPS = 800                     # pieces of the curve in the table of the rolled-out surface
SAMPLES = 400                   # lines the rows are fitted to (more on short spans)
TOL_MM = 0.01                   # a span further off the exact surface is halved (Alias' fit tolerance; what Alias itself measures was not found)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1), 1e-300)[..., None]


class _Flat:
    """The surface of constant slope through the curve: its frames and the curve and the rulings rolled out."""

    def __init__(self, sc, crv, pull, angle, side):
        p, kn = crv[0], crv[1]
        self.a, self.b = float(kn[p]), float(kn[-p - 1])
        self.crv, self.sc = crv, sc
        brk = np.unique(np.clip(kn, self.a, self.b))
        self.t = t = np.unique(np.concatenate([np.linspace(self.a, self.b, STEPS + 1), brk]))
        h = 1e-9 * (self.b - self.a)
        d = np.asarray(pull, dtype=np.float64) / np.linalg.norm(pull)

        def frames(ts):
            R = [sc.curve_eval(crv, float(x), 2) for x in ts]
            P, D, E = (np.array([r[i] for r in R]) for i in range(3))
            sp = np.linalg.norm(D, axis=1)
            if sp.min() <= 1e-9 * sp.max():
                raise ValueError("the curve stands still at a point")
            T = D / sp[:, None]
            m = d - (T @ d)[:, None] * T
            ce = np.linalg.norm(m, axis=1)
            bn = np.cross(T, d)
            sb = math.sin(math.radians(angle)) * side / np.maximum(ce, 1e-12)
            if np.abs(sb).max() > 1.0 - 1e-9 or ce.min() < 1e-6:
                raise ValueError("the curve is steeper than the draft angle allows")
            n = np.sqrt(1.0 - sb * sb)[:, None] * _unit(bn) + (sb / ce)[:, None] * m
            q = np.cross(n, T)
            q *= np.where(q @ d >= 0.0, 1.0, -1.0)[:, None]
            g = _unit(d - (n @ d)[:, None] * n)
            turn = np.einsum("ij,ij->i", E - np.einsum("ij,ij->i", E, T)[:, None] * T, q) / sp       # (how fast the curve turns in the surface)
            return P, T, q, g, sp, turn
        self.P, self.T, self.q, self.g, self.sp, _turn = frames(t)
        w = np.diff(t)
        x = np.sqrt(3.0 / 5.0)
        G = [frames(np.clip(t[:-1] + w * (0.5 + 0.5 * c), t[:-1] + h, t[1:] - h)) for c in (-x, 0.0, x)]     # (inside the pieces: a kink in the curvature stays between two)
        rate = np.array([f[5] for f in G])
        th = np.concatenate([[0.0], np.cumsum(w * (5.0 * rate[0] + 8.0 * rate[1] + 5.0 * rate[2]) / 18.0)])
        # the angle at the three points, from the parabola through the rates
        c1, c2 = (rate[2] - rate[0]) / (2.0 * x), (rate[2] + rate[0] - 2.0 * rate[1]) / (2.0 * x * x)
        up = lambda s: th[:-1] + 0.5 * w * (rate[1] * (s + 1.0) + c1 * (s * s - 1.0) / 2.0 + c2 * (s ** 3 + 1.0) / 3.0)
        way = np.stack([np.stack([np.cos(up(s)), np.sin(up(s))], axis=1) * f[4][:, None] for s, f in zip((-x, 0.0, x), G)])
        self.c = np.concatenate([np.zeros((1, 2)), np.cumsum(w[:, None] * (5.0 * way[0] + 8.0 * way[1] + 5.0 * way[2]) / 18.0, axis=0)])
        self.th = th
        self.r = th + np.arctan2(np.einsum("ij,ij->i", self.g, self.q), np.einsum("ij,ij->i", self.g, self.T))

    def _between(self, i, f):
        """At the part f of the table's piece i: the curve rolled out, the ruling's angle, the curve, the ruling."""
        w = (self.t[i + 1] - self.t[i])[:, None]
        F = f[:, None]
        h00, h10, h01, h11 = (1 + 2 * F) * (1 - F) ** 2, F * (1 - F) ** 2 * w, F * F * (3 - 2 * F), F * F * (F - 1) * w
        flat = lambda k: np.stack([np.cos(self.th[k]), np.sin(self.th[k])], axis=1) * self.sp[k][:, None]
        c = h00 * self.c[i] + h10 * flat(i) + h01 * self.c[i + 1] + h11 * flat(i + 1)
        P = h00 * self.P[i] + h10 * self.T[i] * self.sp[i][:, None] + h01 * self.P[i + 1] + h11 * self.T[i + 1] * self.sp[i + 1][:, None]
        return c, (1 - f) * self.r[i] + f * self.r[i + 1], P, _unit((1 - F) * self.g[i] + F * self.g[i + 1])

    def ends(self, ts, w):
        """Where the lines that leave the curve square to it at the parameters ts are after the length w."""
        ts = np.asarray(ts, dtype=np.float64)
        i = np.clip(np.searchsorted(self.t, ts, side="right") - 1, 0, len(self.t) - 2)
        f = (ts - self.t[i]) / (self.t[i + 1] - self.t[i])
        c, _r, P, _g = self._between(i, f)
        if abs(w) < 1e-300:
            return P
        th = (1 - f) * self.th[i] + f * self.th[i + 1]
        X = c + w * np.stack([-np.sin(th), np.cos(th)], axis=1)
        G = np.stack([np.cos(self.r), np.sin(self.r)], axis=1)
        D = X[:, None, :] - self.c[None]
        ahead = D[..., 0] * G[None, :, 1] - D[..., 1] * G[None, :, 0]           # > 0: further along than this ruling
        along = np.einsum("ijk,jk->ij", D, G)
        hit = (ahead[:, :-1] * ahead[:, 1:] <= 0.0) & (along[:, :-1] * w > 0.0)
        far = np.where(hit, np.abs(0.5 * (self.t[:-1] + self.t[1:])[None] - ts[:, None]), np.inf)
        k = np.argmin(far, axis=1)
        inside = np.isfinite(far[np.arange(len(ts)), k])
        out = np.empty((len(ts), 3))
        if inside.any():
            k, x = k[inside], X[inside]

            def off(f):
                c, r, P, g = self._between(k, f)
                e = np.stack([np.cos(r), np.sin(r)], axis=1)
                return (x - c)[:, 0] * e[:, 1] - (x - c)[:, 1] * e[:, 0], np.einsum("ij,ij->i", x - c, e), P, g
            lo, hi = np.zeros(len(k)), np.ones(len(k))
            top = off(hi)[0]
            for _ in range(50):
                m = 0.5 * (lo + hi)
                past = off(m)[0] * top > 0.0
                lo, hi = np.where(past, lo, m), np.where(past, m, hi)
            _o, v, P, g = off(0.5 * (lo + hi))
            out[inside] = P + v[:, None] * g
        for j in np.nonzero(~inside)[0]:                        # past an end: in the tangent plane there
            e = 0 if ahead[j, 0] < 0.0 else -1 if ahead[j, -1] > 0.0 else 0 if ts[j] < 0.5 * (self.a + self.b) else -1
            d, a = X[j] - self.c[e], self.th[e]
            out[j] = self.P[e] + (d @ [math.cos(a), math.sin(a)]) * self.T[e] + (d @ [-math.sin(a), math.cos(a)]) * self.q[e]
        return out

    def ways(self, w):
        """The directions along the curve of the lines' ends at its two ends."""
        h = 2e-4 * (self.b - self.a)
        Z = self.ends([self.a, self.a + h, self.a + 2 * h, self.b - 2 * h, self.b - h, self.b], w)
        return _unit(-3 * Z[0] + 4 * Z[1] - Z[2]), _unit(3 * Z[5] - 4 * Z[4] + Z[3])


def _fit(A, Y, wt, ways=None):
    """CVs of the least-squares fit (weights wt) of the points Y with the ends held; ways: the directions there too (their lengths free)."""
    n = A.shape[1]
    Q = np.zeros((n, 3))
    Q[0], Q[-1] = Y[0], Y[-1]
    A, Y = A * wt, Y * wt
    if ways is None or n < 4:
        if n > 2:
            Q[1:-1] = np.linalg.lstsq(A[:, 1:-1], Y - np.outer(A[:, 0], Q[0]) - np.outer(A[:, -1], Q[-1]), rcond=None)[0]
        return Q
    R = Y - np.outer(A[:, 0] + A[:, 1], Q[0]) - np.outer(A[:, -1] + A[:, -2], Q[-1])
    m = n - 4
    M = np.zeros((3 * len(Y), 2 + 3 * m))
    M[:, 0], M[:, 1] = np.outer(A[:, 1], ways[0]).ravel(), -np.outer(A[:, -2], ways[1]).ravel()
    for j in range(m):
        for x in range(3):
            M[x::3, 2 + 3 * j + x] = A[:, 2 + j]
    s = np.linalg.lstsq(M, R.ravel(), rcond=None)[0]
    Q[1], Q[-2] = Q[0] + s[0] * ways[0], Q[-1] - s[1] * ways[1]
    if m:
        Q[2:-2] = s[2:].reshape(m, 3)
    return Q


def radial_refit(sc, crv, pull, angle, length, side, mm, max_spans=100):
    """The refitted Radial draft (degree 3 or the curve's x 2) of a polynomial curve; mm: a millimetre in the units of the points. ValueError where the slope
    cannot be kept (the curve steeper than the angle allows)."""
    from .curveedit import basis_matrix
    p0, kn = crv[0], [float(x) for x in crv[1]]
    flat = _Flat(sc, crv, pull, angle, side)
    a, b = flat.a, flat.b
    p = max(3, p0)
    inner = [x for x in sorted(set(kn[p0 + 1:-p0 - 1])) for _ in range(kn[p0 + 1:-p0 - 1].count(x) + p - p0)]     # (the curve is in this space exactly)
    extra = []
    way = flat.ways(length)
    # (the middle row's directions where one span leaves its CVs to the ends: those of the straight lines square to the curve)
    h = 1e-5 * (b - a)
    sq = [sc.curve_eval(crv, float(x), 0)[0] for x in (a, a + h, b - h, b)]
    qs = [np.array([np.interp(x, flat.t, flat.q[:, c]) for c in range(3)]) for x in (a, a + h, b - h, b)]
    Z = [np.array(o) + 0.5 * length * q for o, q in zip(sq, qs)]
    straight = _unit(Z[1] - Z[0]), _unit(Z[3] - Z[2])
    while True:
        brk = np.array(sorted({a, b, *inner, *extra}))
        K = [a] * (p + 1) + sorted(inner + extra) + [b] * (p + 1)
        per = max(12, int(math.ceil(SAMPLES / (len(brk) - 1))))
        ts = np.concatenate([np.linspace(x, y, per + 1)[1 if i else 0:] for i, (x, y) in enumerate(zip(brk, brk[1:]))])
        wt = np.sqrt(np.gradient(ts))[:, None]                  # (as evenly in the parameter)
        A = np.array(basis_matrix(K, p, ts))
        X = [flat.ends(ts, v * length) for v in (0.0, 0.5, 1.0)]
        N, F = _fit(A, X[0], wt), _fit(A, X[2], wt, way)
        M = _fit(A, 2.0 * X[1] - 0.5 * (X[0] + X[2]), wt, straight if len(brk) == 2 else None)
        if len(brk) - 1 >= max_spans:
            break
        # how far a span is off the exact surface, square to it, at the far edge and in the middle
        row = lambda Q: A @ Q
        far, mid = row(F), 0.25 * row(N) + 0.5 * row(M) + 0.25 * row(F)
        nf = _unit(np.cross(np.gradient(X[2], ts, axis=0), X[2] - X[1]))
        nm = _unit(np.cross(np.gradient(X[1], ts, axis=0), X[2] - X[0]))
        off = np.maximum(np.abs(np.einsum("ij,ij->i", far - X[2], nf)), np.abs(np.einsum("ij,ij->i", mid - X[1], nm))) / mm
        bad = [0.5 * (x + y) for x, y in zip(brk, brk[1:])
               if off[(ts >= x - 1e-12 * (b - a)) & (ts <= y + 1e-12 * (b - a))].max() > TOL_MM]
        if not bad:
            break
        extra += bad[:max_spans - len(brk) + 1]
    P = np.stack([N, M, F], axis=1).reshape(-1, 3)
    return p, 2, K, [0.0] * 3 + [1.0] * 3, len(N), 3, [tuple(map(float, q)) for q in P], None
