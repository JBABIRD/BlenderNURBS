# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' curve fitter (Fit Curve; Project > Create Curves > Curve Fit), rebuilt from measured results
(alias_check/FIT_CURVE_2027.md). Plain Python and numpy, no Blender: tested by dev/test_curvefit.py.

The fit has fixed end points and uniform knots. Stages, each on 25 samples of the source:
 A  least squares with the end tangents of the source fixed (only their lengths free), then 10 passes of
    "one Gauss-Newton step of the parameters toward the closest points, least squares again";
 B  10 passes of a pull: at the peak of every inner basis function (rounded to 0.01 span) the curve is compared with
    the closest source point and the CV moves by 0.5 / (basis value) times the difference;
 A and B run from three sets of start parameters: the source's own, its arc length, and an arc length weighted with
 the turning (only for a source that turns by a degree or more). The result with the smallest largest distance wins, measured
 from the closest points that two Newton steps find from the samples' even parameters (far_seen).
 When the last start's result is farther than the tolerance (Construction Options > Curve Fit Distance, 0.01 mm; the true
 largest distance, not that of the samples), blocks
 of 500 such passes with all inner CVs free follow from the best B result, each followed by a B, until the distance is within the
 tolerance, a block lowers it by less than 0.005 % or 500 blocks are done.
Fits made before the rule of 2026-12-29 ("" instead of RULE) went to the closest points in every pass, had one pass less in a block
and compared the samples' distance with the tolerance; their histories keep that."""
import math

import numpy as np

SAMPLES = 25                    # measured up to 7 inner CVs; more CVs get 4 samples each (not measured)
PASSES = 10
BLOCK = 500                     # passes of a block (with the older rule its first least squares is one of them)
RULE = "ALIAS2027"              # what new histories hold (key "fit_rule"); missing or "": the rule before 2026-12-29
GAIN = 5e-5                     # a block must lower the largest distance by this fraction
TURN = 0.1                      # weight of one degree of turning against the whole parameter range
MIN_TURN = 1.0                  # degrees of turning from which the weighted start is tried
WHOLE = True                    # the present rule's whole fit by the Rust core (curve_alias_fit) when it is there; None: here, in numpy
NATIVE = True                   # for fits made here: the Rust core's curve_free_passes when it is there, the same passes, 100 times faster


def _native():
    """The Rust core's loop of passes, or None (no core, as in dev/test_curvefit.py, or an older one): numpy then."""
    if NATIVE is not True:
        return NATIVE or None
    try:
        from . import sc
    except ImportError:
        return None
    return getattr(sc, "curve_free_passes", None)


_done = {}                      # the core's last fits by all that they depend on


def _whole():
    """The Rust core's fit as a whole (present rule; the same results but for rounding), or None: this module's own, the reference."""
    if WHOLE is not True:
        return WHOLE or None
    try:
        from . import sc
    except ImportError:
        return None
    return getattr(sc, "curve_alias_fit", None)


class Basis:
    """B-spline basis functions as polynomials per span, evaluated for many parameters at once."""

    def __init__(self, degree, knots):
        d, k = degree, [float(x) for x in knots]
        n = len(k) - d - 1
        self.n = n
        cuts = [i for i in range(d, n) if k[i + 1] > k[i]]
        self.a = np.array([k[i] for i in cuts])
        self.end = k[n]
        C = np.zeros((len(cuts), n, d + 1))     # span, basis function, power of (u - span start)
        for s, i in enumerate(cuts):
            N = {i: np.array([1.0])}            # degree 0: one on this span
            for p in range(1, d + 1):
                M = {}
                for j in range(i - p, i + 1):
                    q = np.zeros(p + 1)
                    if j in N and k[j + p] > k[j]:
                        c = N[j] / (k[j + p] - k[j])
                        q[:p] += c * (k[i] - k[j])
                        q[1:] += c
                    if j + 1 in N and k[j + p + 1] > k[j + 1]:
                        c = N[j + 1] / (k[j + p + 1] - k[j + 1])
                        q[:p] += c * (k[j + p + 1] - k[i])
                        q[1:] -= c
                    M[j] = q
                N = M
            for j, q in N.items():
                C[s, j] = q
        pw = np.arange(1, d + 1)
        self.C = [C, C[:, :, 1:] * pw if d > 0 else np.zeros((len(cuts), n, 1))]
        self.C.append(self.C[1][:, :, 1:] * pw[:-1] if d > 1 else np.zeros((len(cuts), n, 1)))

    def __call__(self, u, der=0):
        """Matrix (parameters, basis functions) of the der-th derivative (0, 1, 2)."""
        u = np.atleast_1d(u)
        C = self.C[der]
        if len(self.a) == 1:
            x = u - self.a[0]
            R = np.repeat(C[:1, :, -1], len(u), 0)
            for p in range(C.shape[2] - 2, -1, -1):
                R = R * x[:, None] + C[0, :, p]
            return R
        s = np.clip(np.searchsorted(self.a, u, side='right') - 1, 0, len(self.a) - 1)
        x = (u - self.a[s])[:, None]
        R = C[s, :, -1]
        for p in range(C.shape[2] - 2, -1, -1):
            R = R * x + C[s, :, p]
        return R


class _Pieces:
    """A curve as polynomials per span (`starts`, C: span, power of (u - start), coordinate): value, first and half the second
    derivative at once, for the many small evaluations of the present rule."""

    def __init__(self, starts, C):
        self.a, self.C = starts, C

    def __call__(self, u):
        if len(self.a) == 1:
            x, C = (u - self.a[0])[:, None], self.C[0]
            row = C.__getitem__
        else:
            s = np.maximum(self.a.searchsorted(u, side='right') - 1, 0)
            x, C = (u - self.a[s])[:, None], self.C[s]
            row = lambda p: C[:, p]                     # noqa: E731
        c0 = row(-1)
        c1 = c2 = 0.0
        for p in range(self.C.shape[1] - 2, -1, -1):
            c2 = c2 * x + c1
            c1 = c1 * x + c0
            c0 = c0 * x + row(p)
        return c0, c1, c2

    def nearest(self, q, u, steps, low=0.0, high=1.0):
        """Newton steps from u toward the points closest to q, ended when nothing changes any more. Returns (u, points)."""
        for _ in range(steps):
            c0, c1, c2 = self(u)
            r = c0 - q
            h = (c1 * c1).sum(1)
            e = h + 2.0 * (r * c2).sum(1)
            e = np.where(e > 1e-9 * h, e, h + 1e-300)
            v = np.minimum(np.maximum(u - np.minimum(np.maximum((r * c1).sum(1) / e, -0.2), 0.2), low), high)
            still = np.abs(v - u).max() < 1e-15
            u = v
            if still:
                break
        return u, self(u)[0]


class CurveSource:
    """A NURBS curve (degree, knots, points, weights) or a part of it as the fit's source, parameter 0 .. 1."""

    def __init__(self, crv, rng=(0.0, 1.0)):
        d, k, P, w = crv
        self.B = Basis(d, k)
        self.P = np.asarray(P, dtype=np.float64)
        w = None if w is None or not len(w) or np.allclose(w, w[0]) else np.asarray(w, dtype=np.float64)
        self.w = w
        a, b = float(k[d]), float(k[len(k) - d - 1])
        self.a, self.f = a + (b - a) * rng[0], (b - a) * (rng[1] - rng[0])

    def __call__(self, t, der=0):
        u = self.a + self.f * np.asarray(t, dtype=np.float64)
        if self.w is None:
            return self.B(u, der) @ self.P * self.f ** der
        H = np.concatenate([self.P * self.w[:, None], self.w[:, None]], 1)
        h = [self.B(u, i) @ H * self.f ** i for i in range(der + 1)]
        w = h[0][:, -1:]
        c = h[0][:, :-1] / w
        if der == 0:
            return c
        c1 = (h[1][:, :-1] - h[1][:, -1:] * c) / w
        return c1 if der == 1 else (h[2][:, :-1] - 2.0 * h[1][:, -1:] * c1 - h[2][:, -1:] * c) / w


    def pieces(self):
        """The source as _Pieces in the parameter 0 .. 1, or None (rational)."""
        if self.w is not None or not self.f > 0.0:
            return None
        C = np.einsum('sip,ij->spj', self.B.C[0], self.P) * (self.f ** np.arange(self.B.C[0].shape[2]))[None, :, None]
        return _Pieces((self.B.a - self.a) / self.f, C)

    def table(self):
        """(starts, coefficients: span, power, x y z w; rational) for the Rust core."""
        w = np.ones(len(self.P)) if self.w is None else self.w
        H = np.concatenate([self.P * w[:, None], np.zeros((len(self.P), 3 - self.P.shape[1])), w[:, None]], 1)
        C = np.einsum('sip,ij->spj', self.B.C[0], H) * (self.f ** np.arange(self.B.C[0].shape[2]))[None, :, None]
        return (self.B.a - self.a) / self.f, C, self.w is not None


class PointSource:
    """Points along a curve as the fit's source: a cubic spline through them, parameter 0 .. 1 = chord length, or the
    points' own rising parameters `at`."""

    def __init__(self, pts, most=800, at=None):
        P = np.asarray(pts, dtype=np.float64)
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        use = np.flatnonzero(np.r_[True, seg > 1e-12 * max(float(seg.sum()), 1e-300)])
        if len(use) > most:
            use = use[np.round(np.linspace(0, len(use) - 1, most)).astype(int)]
        P = P[use]
        if len(P) < 2:
            raise ValueError("the points to fit are all at one place")
        h = np.linalg.norm(np.diff(P, axis=0), axis=1)
        if at is not None:
            h = np.diff(np.asarray(at, dtype=np.float64)[use])
            if not (h > 0.0).all():
                raise ValueError("the parameters of the points do not rise")
        x = np.r_[0.0, np.cumsum(h)]
        h, self.x, self.P = h / x[-1], x / x[-1], P
        n = len(P)
        if n < 4:                       # a line or a parabola through three points
            M = np.zeros_like(P)
            if n == 3:
                s = np.diff(P, axis=0) / h[:, None]
                M[:] = 2.0 * (s[1] - s[0]) / (h[0] + h[1])
        else:
            A = np.zeros((n, n))
            r = np.zeros_like(P)
            i = np.arange(1, n - 1)
            A[i, i - 1], A[i, i], A[i, i + 1] = h[:-1], 2.0 * (h[:-1] + h[1:]), h[1:]
            s = np.diff(P, axis=0) / h[:, None]
            r[1:-1] = 6.0 * np.diff(s, axis=0)
            A[0, :3] = h[1], -(h[0] + h[1]), h[0]               # the third derivative runs on (not-a-knot)
            A[-1, -3:] = h[-1], -(h[-2] + h[-1]), h[-2]
            M = np.linalg.solve(A, r)
        self.M, self.h = M, h

    def __call__(self, t, der=0):
        t = np.asarray(t, dtype=np.float64)
        i = np.clip(np.searchsorted(self.x, t, side='right') - 1, 0, len(self.h) - 1)
        h = self.h[i][:, None]
        b = (t - self.x[i])[:, None] / h
        a = 1.0 - b
        P0, P1, M0, M1 = self.P[i], self.P[i + 1], self.M[i], self.M[i + 1]
        if der == 0:
            return a * P0 + b * P1 + ((a ** 3 - a) * M0 + (b ** 3 - b) * M1) * h * h / 6.0
        if der == 1:
            return (P1 - P0) / h + ((3.0 * b * b - 1.0) * M1 - (3.0 * a * a - 1.0) * M0) * h / 6.0
        return a * M0 + b * M1

    def pieces(self):
        """The spline as _Pieces."""
        h, P0, P1, M0, M1 = self.h[:, None], self.P[:-1], self.P[1:], self.M[:-1], self.M[1:]
        return _Pieces(self.x[:-1], np.stack([P0, (P1 - P0) / h - (2.0 * M0 + M1) * h / 6.0, 0.5 * M0, (M1 - M0) / (6.0 * h)], 1))

    def table(self):
        """(starts, coefficients: span, power, x y z w; rational) for the Rust core."""
        p = self.pieces()
        return p.a, np.pad(p.C, ((0, 0), (0, 0), (0, 4 - p.C.shape[2]))), False


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-300)


class _Fitter:
    def __init__(self, src, degree, spans, by_arc, rule=RULE):
        self.src, self.d, self.s, self.rule = src, degree, spans, rule
        self.k = [0.0] * (degree + 1) + [i / spans for i in range(1, spans)] + [1.0] * (degree + 1)
        self.B = Basis(degree, self.k)
        n = self.n = self.B.n
        self.T = np.linspace(0.0, 1.0, 2001)
        self.D = src(self.T)
        self.DD = (self.D ** 2).sum(1)
        arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(self.D, axis=0), axis=1))]
        self.length = float(arc[-1])
        self.arc = arc / max(self.length, 1e-300)
        self.t = np.linspace(0.0, 1.0, max(SAMPLES, 4 * (n - 2) + 1))             # the fit's parameters of the samples at the start
        at = np.interp(self.t, self.arc, self.T) if by_arc else self.t
        self.by_arc = by_arc
        self.Q = src(at)
        self.l = np.interp(at, self.T, self.arc)                # arc length of the samples, 0 .. 1
        e = src(np.array([0.0, 1.0]), 1)
        self.T0, self.T1 = _unit(e[0]), _unit(e[1])
        self.G = np.linspace(0.0, 1.0, 100 * spans * max(degree, 2) + 1)
        self.BG = self.B(self.G)
        # B's parameters: the peaks of the inner basis functions, rounded to 0.01 span (two of Alias' are 0.01 off)
        g = np.linspace(0.0, spans, 2000 * spans + 1)
        pk = g[self.B(g / spans).argmax(0)][1:-1]
        odd = {(3, 1): 0.46, (5, 1): 0.28, (5, 2): 0.62} if spans > 1 else {}
        u = np.round(pk + 1e-9, 2)
        for i in range(1, (n - 2) // 2 + 1):
            v = odd.get((degree, i), u[i - 1])
            u[i - 1], u[n - 2 - i] = v, spans - v
        self.U = self.B(u / spans)
        self.pull = 0.5 / np.diag(self.U[:, 1:-1])
        self.pieces = src.pieces() if rule and hasattr(src, "pieces") else None
        self.last = None                        # the fit whose closest points were sought last, and those

    # ---- closest points
    def feet(self, F, p, passes):
        """Newton steps of the samples' parameters p toward the closest points on the fit F."""
        for _ in range(passes):
            r = self.B(p) @ F - self.Q
            c1 = self.B(p, 1) @ F
            g = (r * c1).sum(1)
            h = (c1 * c1).sum(1)
            e = h + (r * (self.B(p, 2) @ F)).sum(1)
            e = np.where(e > 1e-9 * h, e, h + 1e-300)
            p = np.clip(p - np.clip(g / e, -0.2, 0.2), 0.0, 1.0)
        return p

    def gauss(self, F, p):
        """One Gauss-Newton step of the parameters p toward the closest points on F, as Alias in every pass."""
        r = self.B(p) @ F - self.Q
        a = self.B(p, 1) @ F
        h = (a * a).sum(1)
        return np.clip(p - (r * a).sum(1) / np.where(h > 0.0, h, 1e300), 0.0, 1.0)

    def closest(self, F):
        if self.rule:
            if self.last is None or self.last[0] is not F:
                C = self.BG @ F
                d = (self.Q ** 2).sum(1)[:, None] - 2.0 * self.Q @ C.T + (C ** 2).sum(1)
                C = _Pieces(self.B.a, np.einsum('sip,ij->spj', self.B.C[0], F))
                self.last = F, *C.nearest(self.Q, self.G[d.argmin(1)], 6)
            return self.last[1]
        C = self.BG @ F
        d = ((self.Q[:, None] - C[None]) ** 2).sum(-1)
        return self.feet(F, self.G[d.argmin(1)], 6)

    def far(self, F):
        if self.rule:
            self.closest(F)
            return float(np.sqrt(((self.last[2] - self.Q) ** 2).sum(1).max()))
        return float(np.linalg.norm(self.B(self.closest(F)) @ F - self.Q, axis=1).max())

    def far_true(self, F):
        """The largest distance of the fit from the source, also between the samples."""
        u = np.linspace(0.0, 1.0, 201)
        for _ in range(3):
            c = self.B(u) @ F
            d = np.linalg.norm(self.on_source(c) - c, axis=1)
            i = int(d.argmax())
            u = np.linspace(u[max(i - 1, 0)], u[min(i + 1, len(u) - 1)], 21)
        return float(d.max())

    def far_seen(self, F):
        """The largest distance as Alias takes it to choose between the starts (2026-12-17): the closest points are looked for by two
        Newton steps from the samples' own even parameters, so a fit that runs unevenly along the source counts as far."""
        return float(np.linalg.norm(self.B(self.feet(F, self.t, 2)) @ F - self.Q, axis=1).max())

    def on_source(self, c):
        """The source points closest to the points c."""
        if self.pieces is not None:
            return self.pieces.nearest(c, self.T[(self.DD - 2.0 * c @ self.D.T).argmin(1)], 6)[1]
        t = self.T[((self.D[None] - c[:, None]) ** 2).sum(-1).argmin(1)]
        for _ in range(6):
            r = self.src(t) - c
            a = self.src(t, 1)
            h = (a * a).sum(1)
            e = h + (r * self.src(t, 2)).sum(1)
            e = np.where(e > 1e-9 * h, e, h + 1e-300)
            t = np.clip(t - (r * a).sum(1) / e, 0.0, 1.0)
        return self.src(t)

    # ---- the stages
    def solve_tangent(self, p):
        """Least squares with the CVs next to the ends on the source's end tangents."""
        b, Q, n = self.B(p), self.Q, self.n
        F = np.zeros((n, Q.shape[1]))
        F[0], F[-1] = Q[0], Q[-1]
        if n < 4:                       # one inner CV can't follow both tangents: it is free
            return self.solve_free(p)
        R = Q - np.outer(b[:, 0] + b[:, 1], Q[0]) - np.outer(b[:, -1] + b[:, -2], Q[-1])
        dim = Q.shape[1]
        cols = [np.outer(b[:, 1], self.T0).ravel(), np.outer(b[:, -2], -self.T1).ravel()]
        for i in range(2, n - 2):
            for j in range(dim):
                v = np.zeros_like(Q)
                v[:, j] = b[:, i]
                cols.append(v.ravel())
        x = np.linalg.lstsq(np.stack(cols, 1), R.ravel(), rcond=None)[0]
        F[1], F[-2] = Q[0] + x[0] * self.T0, Q[-1] - x[1] * self.T1
        if n > 4:
            F[2:-2] = x[2:].reshape(n - 4, dim)
        return F

    def solve_free(self, p):
        b, Q = self.B(p), self.Q
        F = np.empty((self.n, Q.shape[1]))
        F[0], F[-1] = Q[0], Q[-1]
        M = b[:, 1:-1]
        R = Q - b[:, :1] * Q[0] - b[:, -1:] * Q[-1]
        try:
            F[1:-1] = np.linalg.solve(M.T @ M, M.T @ R)
        except np.linalg.LinAlgError:
            F[1:-1] = np.linalg.lstsq(M, R, rcond=None)[0]
        return F

    def stage_a(self, p):
        F = self.solve_tangent(p)
        for _ in range(PASSES):
            p = self.gauss(F, p) if self.rule else self.feet(F, p, 6)
            F = self.solve_tangent(p)
        return F

    def stage_b(self, F):
        F = F.copy()
        for _ in range(PASSES):
            c = self.U @ F
            F[1:-1] += self.pull[:, None] * (self.on_source(c) - c)
        return F

    def block(self, F):
        p = self.closest(F)
        dim, native, passes = self.Q.shape[1], _native(), BLOCK + bool(self.rule)         # (least squares)
        if native is not None and dim <= 3:
            Q = np.pad(self.Q, ((0, 0), (0, 3 - dim)))
            args = self.d, self.n, self.B.a.tolist(), self.B.C[0].ravel().tolist(), Q.tolist(), p.tolist(), passes
            X = native(*args, 1, True) if self.rule else native(*args, 2)
            if X is not None:                   # None: a singular system, solved below by lstsq
                return np.array(X)[:, :dim]
        if self.s == 1:
            return self._block_one_span(p, passes)
        F = self.solve_free(p)
        for _ in range(passes - 1):
            p = self.gauss(F, p) if self.rule else self.feet(F, p, 2)
            F = self.solve_free(p)
        return F

    def _block_one_span(self, p, passes):
        """block for one span: the same passes on the polynomial's coefficients (several times faster)."""
        Q, C, d = self.Q, self.B.C[0][0], self.d               # C: basis function, power
        pw, dot = np.arange(1.0, d + 1), np.einsum
        Cin, e0, e1 = C[1:-1].T, np.outer(C[0], Q[0]), np.outer(C[-1], Q[-1])
        ends = e0 + e1
        x = None
        for i in range(passes):
            if i and self.rule:
                V = np.vander(p, d + 1, increasing=True)
                r = V @ c - Q
                a = V[:, :d] @ c1
                h = dot('ij,ij->i', a, a)
                p = np.clip(p - dot('ij,ij->i', r, a) / np.where(h > 0.0, h, 1e300), 0.0, 1.0)
            elif i:
                for _ in range(2):
                    V = np.vander(p, d + 1, increasing=True)
                    r = V @ c - Q
                    a = V[:, :d] @ c1
                    h = dot('ij,ij->i', a, a)
                    e = h + dot('ij,ij->i', r, V[:, :d - 1] @ c2)
                    e = np.where(e > 1e-9 * h, e, h + 1e-300)
                    p = np.clip(p - np.clip(dot('ij,ij->i', r, a) / e, -0.2, 0.2), 0.0, 1.0)
            V = np.vander(p, d + 1, increasing=True)
            M = V @ Cin
            try:
                x = np.linalg.solve(M.T @ M, M.T @ (Q - V @ ends))
            except np.linalg.LinAlgError:
                x = np.linalg.lstsq(M, Q - V @ ends, rcond=None)[0]
            c = ends + Cin @ x
            c1 = c[1:] * pw[:, None]
            c2 = c1[1:] * pw[:-1, None]
        return np.concatenate([Q[:1], x, Q[-1:]])

    def weighted_start(self):
        """Start parameters that follow the arc length through a function in the fit's own basis: its CV values are
        the arc lengths where the parameter plus the turning (0.1 per degree, measured over nine equal steps)
        reaches the Greville points. None when the source turns by less than a degree."""
        v = self.src(self.T[::20], 1)
        v /= np.maximum(np.linalg.norm(v, axis=1), 1e-300)[:, None]
        if math.degrees(float(np.arccos(np.clip((v[1:] * v[:-1]).sum(1), -1.0, 1.0)).sum())) < MIN_TURN:
            return None
        t = np.linspace(0.0, 1.0, 10)
        at = np.interp(t, self.arc, self.T) if self.by_arc else t
        v = self.src(at, 1)
        v /= np.maximum(np.linalg.norm(v, axis=1), 1e-300)[:, None]
        turn = np.degrees(np.arccos(np.clip((v[1:] * v[:-1]).sum(1), -1.0, 1.0)))
        w = np.r_[0.0, np.cumsum(np.diff(t) + TURN * turn)]
        g = [sum(self.k[i + 1:i + self.d + 1]) / self.d for i in range(self.n)]         # Greville points
        s = np.linspace(0.0, 1.0, 5001)
        m = np.maximum.accumulate(self.B(s) @ np.interp(g, w / w[-1], np.interp(at, self.T, self.arc)))
        return np.interp(self.l, m, s)

    def run(self, tol, blocks):
        one = self.n == 3                       # one inner CV (degree 2, 1 span): Alias makes no pulls (stage B)
        starts = [self.t]
        if np.abs(self.l - self.t).max() > 1e-6:
            starts.append(self.l)
        w = self.weighted_start()
        if w is not None:
            starts.append(w)
        best, pulled, seen = None, None, None
        for p in starts:
            F = self.stage_a(p)
            e = self.far(F)
            if best is None or e < best[1]:
                best = (F, e)
            if not one:
                F = self.stage_b(F)
                e = self.far(F)
                if e < best[1]:
                    best = (F, e)
            x = e if one else self.far_seen(F)
            if pulled is None or x < seen:
                pulled, seen = (F, e), x
        if self.rule and e <= tol:              # (bracketed by two recordings: 0.1000008 mm ended here, 0.1000037 went on)
            e = self.far_true(F) / (1.0 + 2e-5)
        if e <= tol or blocks <= 0:             # e: the last start's result after B, as Alias (not the best one)
            return best
        F, d = pulled
        if one and not self.rule:               # slow along the tangents: up to 216 blocks seen in Alias
            blocks *= 2
        for _ in range(blocks if self.n <= 9 else min(blocks, 5)):              # many CVs: bounded time
            X = self.block(F)
            e = self.far(X)
            if not e < d * (1.0 - GAIN):
                break
            F, d = X, e
            if d <= tol:
                break
            if one:
                continue
            X = self.stage_b(F)
            e = self.far(X)
            if e < d * (1.0 - GAIN):
                F, d = X, e
                if d <= tol:
                    break
        return (F, d) if d < best[1] else best


def fit(src, degree, spans, tol, blocks=500, by_arc=False, rule=RULE):
    """Alias' fit of a source (CurveSource / PointSource) with one curve of the given degree and uniform spans.
    tol: Alias' Curve Fit Distance in the source's units; blocks: how many blocks of 500 free passes at most (Alias: 500);
    by_arc: samples at equal arc lengths (Project) instead of equal parameters (Fit Curve); rule: "" for histories without it. Returns (curve with knots 0 .. 1, largest
    distance of the samples)."""
    whole = _whole() if rule and hasattr(src, "table") else None
    if whole is not None:
        a, C, rational = src.table()
        key = (a.tobytes(), C.tobytes(), rational, int(degree), int(spans), float(tol), int(blocks), bool(by_arc))
        r = _done.pop(key) if key in _done else whole(a.tolist(), C.ravel().tolist(), C.shape[1], *key[2:])
        _done[key] = r                                       # (the same fit is often asked for again: leaving Edit Mode, the options window)
        while len(_done) > 32:
            del _done[next(iter(_done))]
        if r is not None:
            n = src.P.shape[1]
            k = [0.0] * (int(degree) + 1) + [i / int(spans) for i in range(1, int(spans))] + [1.0] * (int(degree) + 1)
            return (int(degree), k, [tuple(q[:n]) for q in r[0]], None), r[1]
    f = _Fitter(src, int(degree), int(spans), by_arc, rule)
    blocks = blocks if rule else min(blocks, 200)
    if f.length <= 0.0:
        raise ValueError("the curve to fit has no length")
    if f.n < 3:
        F = np.stack([f.Q[0], f.Q[-1]])
        e = f.far(F)
    else:
        F, e = f.run(float(tol), int(blocks))
    return (int(degree), list(f.k), [tuple(map(float, q)) for q in F], None), e


# --------------------------------------------------------------------------- Combine Curves
def through_points(pts):
    """Alias' Combine Curves interpolation (alias_check/COMBINE_2027.md): the cubic through the points at chord-length
    knots whose end directions are those of the parabola through the first (last) three points,
    run through at unit speed. Returns (chord lengths, derivatives at the points)."""
    Q = np.asarray(pts, dtype=np.float64)
    h = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    n = len(Q)

    def end(a, b, c):
        r = np.linalg.norm(b - a) / np.linalg.norm(c - a)
        return _unit((b - a) / (r * (1.0 - r)) - (c - a) * r / (1.0 - r))

    if n == 2:
        D = np.array([_unit(Q[1] - Q[0])] * 2)
    else:
        A, R = np.zeros((n, n)), np.zeros_like(Q)
        A[0, 0] = A[-1, -1] = 1.0
        R[0], R[-1] = end(Q[0], Q[1], Q[2]), -end(Q[-1], Q[-2], Q[-3])
        s = np.diff(Q, axis=0) / h[:, None]
        for i in range(1, n - 1):
            A[i, i - 1], A[i, i], A[i, i + 1] = h[i], 2.0 * (h[i - 1] + h[i]), h[i - 1]
            R[i] = 3.0 * (h[i] * s[i - 1] + h[i - 1] * s[i])
        D = np.linalg.solve(A, R)
    return h, D


def _cubic_curve(Q, h, D, scale):
    """The interpolation as a NURBS curve (degree, knots, points, weights) with simple inner knots."""
    n = len(Q)
    t = np.r_[0.0, np.cumsum(h)] / scale
    k = [0.0] * 4 + [float(x) for x in t[1:-1]] + [float(t[-1])] * 4
    B = Basis(3, k)
    A, R = np.zeros((n + 2, n + 2)), np.zeros((n + 2, Q.shape[1]))
    A[:n], R[:n] = B(t), Q
    A[n], R[n] = B(t[:1], 1)[0], D[0] * scale
    A[n + 1], R[n + 1] = B(t[-1:], 1)[0], D[-1] * scale
    P = np.linalg.solve(A, R)
    P[0], P[-1] = Q[0], Q[-1]
    return (3, k, [tuple(map(float, q)) for q in P], None)


class _View:
    """One input of Combine Curves: a curve seen along its direction n, s = position along the shared axis d."""

    def __init__(self, crv, n, d):
        self.c, self.n, self.d = CurveSource(crv), n, d
        self.t = np.linspace(0.0, 1.0, 2001)
        self.P = self.c(self.t)
        self.s = self.P @ d
        step = np.diff(self.s)
        self.one_way = bool((step > 0).all() or (step < 0).all())

    def at(self, s):
        """The curve's point whose position along d is s (the curve runs one way along d)."""
        o = slice(None) if self.s[-1] > self.s[0] else slice(None, None, -1)
        t = np.array([np.interp(s, self.s[o], self.t[o])])
        for _ in range(6):
            t = np.clip(t - (self.c(t)[0] @ self.d - s) / (self.c(t, 1)[0] @ self.d), 0.0, 1.0)
        return self.c(t)[0]

    def foot(self, p):
        """(position along d, distance) of the point closest to p as seen along n."""
        flat = lambda v: v - np.outer(v @ self.n, self.n)
        q = flat(p[None])
        t = self.t[((flat(self.P) - q) ** 2).sum(1).argmin()][None]
        for _ in range(8):
            r, a = flat(self.c(t)) - q, flat(self.c(t, 1))
            e = (a * a).sum() + (r * flat(self.c(t, 2))).sum()
            e = e if e > 1e-9 * (a * a).sum() else (a * a).sum() + 1e-300
            t = np.clip(t - (r * a).sum() / e, 0.0, 1.0)
        c = self.c(t)
        return float(c[0] @ self.d), float(np.linalg.norm(flat(c) - q))


def _trial(A, B, exact, lo, hi):
    """How Alias' Combine Curves starts (found 2026-12-17, alias_check/COMBINE_2027.md): one cubic span between the ends is
    compared with the first curve at 1/5 .. 4/5. Its end directions are those of the interpolation through the exact points at 1/5 ..
    4/5 of both curves, its handles as long as those of the cubic through the ends and the exact points at 1/3 and 2/3 (chord-length
    parameters). Returns [(position along the shared axis, distance)]. Recorded starts: within 0.004 mm up to a height of 20 on 300."""
    s = []
    for V in (A, B):
        t0, t1 = (V.t[np.abs(V.s - v).argmin()] for v in (lo, hi))
        s += [float(V.c(np.array([t0 + (t1 - t0) * f]))[0] @ V.d) for f in (0.2, 0.4, 0.6, 0.8)]
    S = [lo]
    for v in sorted(s):
        if v - S[-1] > 1e-6 * (hi - lo) and hi - v > 1e-6 * (hi - lo):
            S.append(v)
    D = through_points([exact(v) for v in S + [hi]])[1]
    P = np.array([exact(lo + (hi - lo) * f) for f in (0.0, 1 / 3, 2 / 3, 1.0)])
    t = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t /= t[-1]
    C = np.linalg.solve(np.stack([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3], axis=1), P)
    H, K = D[0] * np.linalg.norm(C[1] - C[0]), D[-1] * np.linalg.norm(C[3] - C[2])
    return [A.foot(P[0] * (1 + 2 * f) * (1 - f) ** 2 + P[3] * f * f * (3 - 2 * f) + 3 * f * (1 - f) * (H * (1 - f) - K * f))
            for f in (0.2, 0.4, 0.6, 0.8)]


def combine(a, b, na, nb, tol, first=None, most=200):
    """Combine Curves as Alias 2027.1 builds it: an interpolation of points on the exact combined curve. From its two
    ends on, every span is compared at 1/5 .. 4/5 with the first curve in that curve's view; where the largest distance
    exceeds tol (Alias: 0.1 mm) the exact point above the closest point there is added, in all spans at once, until no
    span is farther; then the same with the second curve. na, nb: the view directions. first: an inner position along
    the shared axis, or several, to start from; None: Alias' own start (_trial), (): the plain ends. Returns (curve,
    largest distance from the two curves in their views, note), or None when a curve does not run one way along the
    shared axis or the two do not overlap."""
    d = _unit(np.cross(na, nb))
    if CurveSource(a)(np.array([1.0]))[0] @ d < CurveSource(a)(np.array([0.0]))[0] @ d:
        d = -d                                              # the result runs as the first curve
    A, B = _View(a, na, d), _View(b, nb, d)
    lo, hi = max(A.s.min(), B.s.min()), min(A.s.max(), B.s.max())
    if not (A.one_way and B.one_way) or hi - lo <= 1e-9 * max(abs(hi), abs(lo), 1e-300):
        return None
    M = np.column_stack([na, -nb])

    def exact(s):
        pa, pb = A.at(s), B.at(s)
        return pa + na * np.linalg.lstsq(M, pb - pa, rcond=None)[0][0]

    follow = (A, B)
    if first is None:
        T = _trial(A, B, exact, lo, hi)
        far = max(e for _s, e in T)
        if far > tol:
            first = next((s for s, e in T if e > far * (1.0 - 1e-6) and lo < s < hi), None)
        else:
            follow = (B,)                                   # the first curve counts as followed, the second starts from the plain ends
    S = [lo, hi] if first is None else [lo, *np.sort(np.atleast_1d(first)).tolist(), hi]
    Q = [exact(s) for s in S]
    for V in follow:
        while len(S) < most:
            h, D = through_points(Q)
            new = []
            for i in range(len(S) - 1):
                worst = (tol, None)
                for f in (0.2, 0.4, 0.6, 0.8):
                    g = 1.0 - f
                    p = (Q[i] * (1 + 2 * f) * g * g + Q[i + 1] * f * f * (3 - 2 * f)
                         + h[i] * (D[i] * f * g * g - D[i + 1] * f * f * g))
                    s, e = V.foot(p)
                    if e > worst[0] * (1.0 + 1e-9) and S[i] < s < S[i + 1]:
                        worst = (e, s)
                if worst[1] is not None:
                    new.append(worst[1])
            if not new:
                break
            S = sorted(S + new)
            Q = [exact(s) for s in S]
    h, D = through_points(Q)
    c = _cubic_curve(np.array(Q), h, D, hi - lo)
    P = CurveSource(c)(np.linspace(0.0, 1.0, 10 * len(h) + 1))
    if len(follow) == 1 and max(A.foot(p)[1] for p in P) > 5.0 * tol:       # Alias leaves such a curve as it is (recorded: 4.5 mm off a flat arch)
        return combine(a, b, na, nb, tol, (), most)
    beyond = float(np.ptp(A.s)) > (hi - lo) * (1.0 + 1e-6)
    return (c, max(V.foot(p)[1] for p in P for V in (A, B)),
            "interpolated as Alias" + (", a part of the first curve lies beyond the second" if beyond else ""))
