# SPDX-License-Identifier: GPL-3.0-or-later
"""Trim Convert's surface as Alias 2027.1 builds it (alias_check/TRIM_CONVERT_2027.md): plain numpy, no Blender.

The trimmed region's four sides run evenly in the surface parameter they follow; between them the (u, v) places are
blended (Coons). That gives F(s, t) = S(uv(s, t)) over the unit square. The new surface has the original's degrees and
numbers of spans on even knots and is fitted to F by rows and columns: the ends keep their place, from degree 3 on also
their tangent, what is left is least squares. Where one of the two degrees is below 3 only the borders keep the tangents."""
import numpy as np


def basis(d, k, t):
    """All basis functions of degree d on the full knots k at the parameters t: (len(t), number of CVs)."""
    k, t = np.asarray(k, dtype=float), np.asarray(t, dtype=float)
    n = len(k) - d - 1
    i = np.clip(np.searchsorted(k, t, side="right") - 1, d, n - 1)
    N = np.zeros((len(t), len(k) - 1))
    N[np.arange(len(t)), i] = 1.0
    for p in range(1, d + 1):
        a, b = k[p:-1] - k[:-p - 1], k[p + 1:] - k[1:-p]
        with np.errstate(divide="ignore", invalid="ignore"):
            left = np.where(a > 0, (t[:, None] - k[:-p - 1]) / a, 0.0)
            right = np.where(b > 0, (k[p + 1:] - t[:, None]) / b, 0.0)
        N = left * N[:, :-1] + right * N[:, 1:]
    return N


def _slope(d, k, P):
    """Degree, knots and CVs (first axis) of the derivative."""
    k = np.asarray(k, dtype=float)
    h = k[d + 1:-1] - k[1:-d - 1]
    f = np.where(h > 0, d / np.where(h > 0, h, 1.0), 0.0)
    return d - 1, k[1:-1], (P[1:] - P[:-1]) * f.reshape((-1,) + (1,) * (P.ndim - 1))


def surface_derivatives(S, u, v):
    """The points and the derivatives u, v, uu, uv, vv of the surface at the parameters (arrays of one length)."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=float).reshape(nu, nv, 3)
    W = np.ones((nu, nv, 1)) if w is None else np.asarray(w, dtype=float).reshape(nu, nv, 1)
    H = np.concatenate([P * W, W], axis=2)

    def at(a, b):
        if a > du or b > dv:
            return np.zeros((len(u), 4))
        d, k, Q = du, ku, H
        for _ in range(a):
            d, k, Q = _slope(d, k, Q)
        Bu = basis(d, k, u)
        d, k, Q = dv, kv, Q.transpose(1, 0, 2)
        for _ in range(b):
            d, k, Q = _slope(d, k, Q)
        return np.einsum("ai,aj,jik->ak", Bu, basis(d, k, v), Q)
    H0, Hu, Hv, Huu, Huv, Hvv = (at(a, b) for a, b in ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2)))
    g = H0[:, 3:]
    X = H0[:, :3] / g
    Xu, Xv = (Hu[:, :3] - X * Hu[:, 3:]) / g, (Hv[:, :3] - X * Hv[:, 3:]) / g
    Xuu = (Huu[:, :3] - 2 * Xu * Hu[:, 3:] - X * Huu[:, 3:]) / g
    Xvv = (Hvv[:, :3] - 2 * Xv * Hv[:, 3:] - X * Hvv[:, 3:]) / g
    Xuv = (Huv[:, :3] - Xu * Hv[:, 3:] - Xv * Hu[:, 3:] - X * Huv[:, 3:]) / g
    return X, Xu, Xv, Xuu, Xuv, Xvv


class Side:
    """One side of the region as a curve over 0..1 that runs evenly in the coordinate `along` (0 u, 1 v), or by
    length where the side turns back in it."""

    def __init__(self, points, along):
        P = np.asarray(points, dtype=float)
        x = P[:, along]
        d = np.diff(x)
        span = abs(x[-1] - x[0])
        if span > 0 and (np.all(d * np.sign(x[-1] - x[0]) > -1e-9 * span)):
            t = (x - x[0]) / (x[-1] - x[0])
        else:
            t = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
            t = t / t[-1]
        keep = [0]
        for i in range(1, len(t) - 1):
            if t[i] - t[keep[-1]] > 1e-6 and 1.0 - t[i] > 1e-6:
                keep.append(i)
        keep.append(len(t) - 1)
        for e, a, b in ((0, 1, 2), (-1, -2, -3)):       # a point hard beside a corner (the cut of two polylines) would
            while len(keep) > 3 and abs(t[keep[a]] - t[keep[e]]) < 0.5 * abs(t[keep[b]] - t[keep[a]]):  # spoil the
                del keep[a]                             # slope there
        self.t, self.P = t[keep], P[keep]
        if len(keep) < 8:
            self.m = self._slopes(self.t, self.P)
        else:                                           # a corner cut out of two polylines is a little off its curve: the
            self.m = np.zeros((len(keep), 2))           # slope there from the points before it, continued
            self.m[1:-1] = self._slopes(self.t[1:-1], self.P[1:-1])
            for e, a, b in ((0, 1, 2), (-1, -2, -3)):
                h, q = self.t[b] - self.t[a], (self.t[e] - self.t[a]) / (self.t[b] - self.t[a])
                s = (self.P[b] - self.P[a]) / h
                self.m[e] = (self.m[a] + q * (2 * (3 * s - 2 * self.m[a] - self.m[b])
                                              + 3 * q * (self.m[a] + self.m[b] - 2 * s)))

    @staticmethod
    def _slopes(t, P):
        """Slopes at the points: cubic spline without a knot at the second and last but one point."""
        n = len(t)
        h = np.diff(t)
        s = np.diff(P, axis=0) / h[:, None]
        if n == 2:
            return np.repeat(s, 2, axis=0)
        if n == 3:                                      # the parabola
            m1 = (h[1] * s[0] + h[0] * s[1]) / (h[0] + h[1])
            return np.array([2 * s[0] - m1, m1, 2 * s[1] - m1])
        a, b, c, r = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros((n, 2))
        b[0], c[0] = h[1], h[0] + h[1]
        r[0] = ((h[0] + 2 * c[0]) * h[1] * s[0] + h[0] ** 2 * s[1]) / c[0]
        a[1:-1], b[1:-1], c[1:-1] = h[1:], 2 * (h[:-1] + h[1:]), h[:-1]
        r[1:-1] = 3 * (h[1:, None] * s[:-1] + h[:-1, None] * s[1:])
        a[-1], b[-1] = h[-1] + h[-2], h[-2]
        r[-1] = (h[-1] ** 2 * s[-2] + (2 * a[-1] + h[-1]) * h[-2] * s[-1]) / a[-1]
        for i in range(1, n):                           # tridiagonal
            f = a[i] / b[i - 1]
            b[i] -= f * c[i - 1]
            r[i] -= f * r[i - 1]
        m = np.zeros((n, 2))
        m[-1] = r[-1] / b[-1]
        for i in range(n - 2, -1, -1):
            m[i] = (r[i] - c[i] * m[i + 1]) / b[i]
        return m

    def __call__(self, x):
        """Points and slopes at x (array)."""
        t, P, m = self.t, self.P, self.m
        i = np.clip(np.searchsorted(t, x, side="right") - 1, 0, len(t) - 2)
        h = (t[i + 1] - t[i])[:, None]
        q = (x - t[i])[:, None] / h
        s = (P[i + 1] - P[i]) / h
        c3 = m[i] + m[i + 1] - 2 * s
        c2 = 3 * s - 2 * m[i] - m[i + 1]
        return P[i] + h * q * (m[i] + q * (c2 + q * c3)), m[i] + q * (2 * c2 + 3 * q * c3)


def region_map(B, T, Lf, R):
    """f(s, t) -> uv, uv_s, uv_t, uv_st between the sides B, T (along s) and Lf, R (along t)."""
    ends = np.array([0.0, 1.0])
    (c00, c10), (c01, c11) = B(ends)[0], T(ends)[0]

    def f(s, t):
        (b, bs), (p, ps), (l, lt), (r, rt) = B(s), T(s), Lf(t), R(t)
        s, t = s[:, None], t[:, None]
        uv = ((1 - t) * b + t * p + (1 - s) * l + s * r
              - ((1 - s) * (1 - t) * c00 + s * (1 - t) * c10 + (1 - s) * t * c01 + s * t * c11))
        us = (1 - t) * bs + t * ps - l + r - ((1 - t) * (c10 - c00) + t * (c11 - c01))
        ut = p - b + (1 - s) * lt + s * rt - ((1 - s) * (c01 - c00) + s * (c11 - c10))
        return uv, us, ut, ps - bs + rt - lt - (c11 - c10 - c01 + c00)
    return f


def even_knots(d, spans):
    return np.concatenate([np.zeros(d), np.linspace(0.0, 1.0, spans + 1), np.ones(d)])


def _operator(d, k, t, slopes=True):
    """The matrix from the values at t (0 .. 1) and the two end slopes to the CVs."""
    slopes = slopes and d >= 3
    n, m = len(k) - d - 1, len(t)
    M = basis(d, k, t)
    A = [M[0], M[-1]]
    R = np.zeros((4 if slopes else 2, m + 2))
    R[0, 0] = R[1, m - 1] = 1.0
    if slopes:
        dd, kk, E = _slope(d, k, np.eye(n))
        A += list(basis(dd, kk, np.array([0.0, 1.0])) @ E)
        R[2, m] = R[3, m + 1] = 1.0
    A = np.array(A)
    c = len(A)
    K = np.block([[M.T @ M, A.T], [A, np.zeros((c, c))]])
    rhs = np.vstack([np.hstack([M.T, np.zeros((n, 2))]), R])
    return np.linalg.lstsq(K, rhs, rcond=None)[0][:n]


def convert(S, sides, du, dv, su, sv, check=33):
    """(the new surface, its largest distance from the region at equal parameters): sides B, T, Lf, R as (u, v)
    points, B and T along the new U, Lf and R along the new V, all in the direction of growing u / v."""
    f = region_map(Side(sides[0], 0), Side(sides[1], 0), Side(sides[2], 1), Side(sides[3], 1))
    (u0, u1), (v0, v1) = (S[2][0], S[2][-1]), (S[3][0], S[3][-1])

    def F(s, t, slopes=False):
        uv, us, ut, ust = f(s, t)
        u, v = np.clip(uv[:, 0], u0, u1), np.clip(uv[:, 1], v0, v1)
        X, Xu, Xv, Xuu, Xuv, Xvv = surface_derivatives(S, u, v)
        if not slopes:
            return X
        a, b, c, d = us[:, :1], us[:, 1:], ut[:, :1], ut[:, 1:]
        return (X, Xu * a + Xv * b, Xu * c + Xv * d,
                Xuu * a * c + Xuv * (a * d + b * c) + Xvv * b * d + Xu * ust[:, :1] + Xv * ust[:, 1:])
    ku, kv = even_knots(du, su), even_knots(dv, sv)
    mu, mv = max(33, 4 * (du + su) + 1), max(33, 4 * (dv + sv) + 1)
    s, t = np.linspace(0.0, 1.0, mu), np.linspace(0.0, 1.0, mv)
    G = np.zeros((mu + 2, mv + 2, 3))
    G[:mu, :mv] = F(np.repeat(s, mv), np.tile(t, mu)).reshape(mu, mv, 3)
    for i, x in enumerate((0.0, 1.0)):
        G[mu + i, :mv] = F(np.full(mv, x), t, True)[1]
        G[:mu, mv + i] = F(s, np.full(mu, x), True)[2]
        for j, y in enumerate((0.0, 1.0)):
            G[mu + i, mv + j] = F(np.array([x]), np.array([y]), True)[3][0]
    o = G[0, 0].copy()                                  # near the origin: 20 m away the fit must not lose digits
    G[:mu, :mv] -= o
    A, D = _operator(du, ku, s), _operator(dv, kv, t)
    C = np.einsum("ia,jb,abk->ijk", A, D, G)
    if du < 3 <= dv and C.shape[0] > 2:
        C[1:-1] = np.einsum("ia,jb,abk->ijk", A[1:-1], _operator(dv, kv, t, False), G)
    if dv < 3 <= du and C.shape[1] > 2:
        C[:, 1:-1] = np.einsum("ia,jb,abk->ijk", _operator(du, ku, s, False), D[1:-1], G)
    g = np.linspace(0.0, 1.0, check)
    N, M = basis(du, ku, g), basis(dv, kv, g)
    Y = np.einsum("ai,bj,ijk->abk", N, M, C)
    X = F(np.repeat(g, check), np.tile(g, check)).reshape(check, check, 3) - o
    dev = float(np.sqrt(((X - Y) ** 2).sum(axis=2).max()))
    return ((du, dv, [float(x) for x in ku], [float(x) for x in kv], C.shape[0], C.shape[1],
             [tuple(map(float, p)) for p in (C + o).reshape(-1, 3)], None), dev)
