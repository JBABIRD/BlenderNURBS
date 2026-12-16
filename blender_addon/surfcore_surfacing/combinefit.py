# SPDX-License-Identifier: GPL-3.0-or-later
"""Combine Surfaces as Alias fits it (alias_check/COMBINE_SURFACES_2027.md): the CV layout table, the 30 steps that move
the CVs towards the originals, CV Guide Edge, U / V Smooth and Extend. Plain numpy, no Blender."""
import numpy as np

STEP = 0.05                     # every step closes 1/20 of a CV's distance (divided by its basis value)
EDGE_STEPS, ALL_STEPS, SMOOTH_STEPS = 10, 20, 20
EXTEND_MIN, EXTEND_MAX = -0.25, 3.0

# Spacing of the CVs from each end inward, in span lengths, per degree: key = spans, 0 = more spans than listed (the
# spacings not listed are 1). Read off Alias' results on flat plates.
LAYOUT = {
    2: {1: (.5,), 2: (.66, .68), 0: (.66, .84)},
    3: {1: (.33, .34), 2: (.46, .54), 3: (.46, .65, .78), 0: (.46, .65, .89)},
    4: {1: (.25, .25), 2: (.34, .44, .44), 3: (.34, .53, .63), 4: (.34, .53, .73, .8), 0: (.34, .53, .73, .9)},
    5: {1: (.2, .2, .2), 2: (.28, .34, .38), 3: (.28, .44, .51, .54), 4: (.28, .44, .6, .68), 5: (.28, .44, .6, .78, .8),
        0: (.28, .44, .6, .78, .9)},
    6: {1: (.17, .16, .17), 2: (.22, .3, .32, .32), 3: (.22, .38, .42, .48), 4: (.22, .38, .52, .56, .64),
        5: (.22, .38, .52, .68, .7), 6: (.22, .38, .52, .68, .78, .84), 0: (.22, .38, .52, .68, .78, .92)},
    7: {1: (.14, .15, .14, .14), 2: (.2, .26, .26, .28), 3: (.2, .31, .39, .39, .42), 4: (.2, .31, .45, .52, .52),
        5: (.2, .31, .45, .59, .65, .6), 6: (.2, .31, .45, .59, .73, .72), 7: (.2, .31, .45, .59, .73, .8, .84),
        0: (.2, .31, .45, .59, .73, .8, .92)},
    8: {1: (.13, .12, .13, .12), 2: (.18, .22, .24, .24, .24), 3: (.18, .27, .33, .36, .36),
        4: (.18, .27, .39, .44, .48, .48), 5: (.18, .27, .39, .51, .55, .6), 6: (.18, .27, .39, .51, .63, .66, .72),
        7: (.18, .27, .39, .51, .63, .75, .77), 8: (.18, .27, .39, .51, .63, .75, .87, .8),
        0: (.18, .27, .39, .51, .63, .75, .87, .9)},
    9: {1: (.11, .11, .11, .11, .12), 2: (.16, .2, .2, .22, .22), 3: (.16, .23, .3, .33, .33, .3),
        4: (.16, .23, .37, .4, .4, .44), 5: (.16, .23, .37, .44, .5, .55, .5), 6: (.16, .23, .37, .44, .6, .6, .6),
        7: (.16, .23, .37, .44, .6, .65, .7, .7), 8: (.16, .23, .37, .44, .6, .65, .75, .8),
        9: (.16, .23, .37, .44, .6, .65, .75, .85, .9), 0: (.16, .23, .37, .44, .6, .65, .75, .85, .95)},
}


def layout(deg, spans):
    """The parameters 0 .. 1 at which Alias places the CVs of a uniform clamped direction."""
    n = deg + spans - 1                                    # intervals between CVs
    rows = LAYOUT[deg]
    row = rows[spans] if spans in rows else rows[0]
    d = np.ones(n)
    for i in range((n + 1) // 2):
        if i < len(row):
            d[i] = d[n - 1 - i] = row[i]
    t = np.concatenate([[0.0], np.cumsum(d)])
    return t / t[-1]


def basis(k, p, ts, der=0):
    """B-spline basis (or its derivative) at ts: rows = parameters, columns = CVs."""
    k = np.asarray(k, dtype=np.float64)
    ts = np.atleast_1d(np.asarray(ts, dtype=np.float64))
    if der:
        if p == 0:
            return np.zeros((len(ts), len(k) - 1))
        B = basis(k, p - 1, ts, der - 1)
        n = len(k) - p - 1
        out = np.zeros((len(ts), n))
        for i in range(n):
            a, b = k[i + p] - k[i], k[i + p + 1] - k[i + 1]
            if a > 0:
                out[:, i] += p / a * B[:, i]
            if b > 0:
                out[:, i] -= p / b * B[:, i + 1]
        return out
    m = len(k) - 1
    N = np.zeros((len(ts), m))
    first = int(np.searchsorted(k, k[0], side="right")) - 1
    last = int(np.searchsorted(k, k[-1], side="left")) - 1
    span = np.clip(np.searchsorted(k, ts, side="right") - 1, first, last)
    N[np.arange(len(ts)), span] = 1.0
    for q in range(1, p + 1):
        M = np.zeros((len(ts), m - q))
        for i in range(m - q):
            a, b = k[i + q] - k[i], k[i + q + 1] - k[i + 1]
            if a > 0:
                M[:, i] += (ts - k[i]) / a * N[:, i]
            if b > 0:
                M[:, i] += (k[i + q + 1] - ts) / b * N[:, i + 1]
        N = M
    return N


class Piece:
    """An original turned into the result's directions; parameters 0 .. 1 over its cell."""

    def __init__(self, S, sym, cell):
        du, dv, ku, kv, nu, nv, pts, w = S
        P = np.array(pts, dtype=np.float64).reshape(nu, nv, 3)
        W = np.ones((nu, nv)) if w is None else np.array(w, dtype=np.float64).reshape(nu, nv)
        ku, kv = np.array(ku, dtype=np.float64), np.array(kv, dtype=np.float64)
        ku = (ku - ku[du]) / (ku[-du - 1] - ku[du])
        kv = (kv - kv[dv]) / (kv[-dv - 1] - kv[dv])
        if sym >= 4:                                       # (s, t) -> (t, s), then the flips of sym - 4
            P, W, du, dv, ku, kv = P.transpose(1, 0, 2), W.T, dv, du, kv, ku
        if sym % 4 in (1, 3):
            P, W, ku = P[::-1], W[::-1], 1.0 - ku[::-1]
        if sym % 4 in (2, 3):
            P, W, kv = P[:, ::-1], W[:, ::-1], 1.0 - kv[::-1]
        self.du, self.dv, self.ku, self.kv, self.P, self.W, self.cell = du, dv, ku, kv, P, W, cell
        self.H = np.concatenate([P * W[:, :, None], W[:, :, None]], axis=2)

    def eval(self, u, v, der=2):
        """Points and derivatives [S, Su, Sv, Suu, Suv, Svv] at the local parameters."""
        Bu = [basis(self.ku, self.du, u, d) if d <= self.du else np.zeros((len(u), self.H.shape[0]))
              for d in range(der + 1)]
        Bv = [basis(self.kv, self.dv, v, d) if d <= self.dv else np.zeros((len(v), self.H.shape[1]))
              for d in range(der + 1)]
        h = {(a, b): np.einsum("ni,nj,ijk->nk", Bu[a], Bv[b], self.H)
             for a in range(der + 1) for b in range(der + 1 - a)}
        w = {k: x[:, 3:] for k, x in h.items()}
        S = {(0, 0): h[0, 0][:, :3] / w[0, 0]}
        if der:
            for k in ((1, 0), (0, 1)):
                S[k] = (h[k][:, :3] - w[k] * S[0, 0]) / w[0, 0]
        if der > 1:
            for k, o in (((2, 0), (1, 0)), ((0, 2), (0, 1))):
                S[k] = (h[k][:, :3] - 2 * w[o] * S[o] - w[k] * S[0, 0]) / w[0, 0]
            S[1, 1] = (h[1, 1][:, :3] - w[1, 0] * S[0, 1] - w[0, 1] * S[1, 0] - w[1, 1] * S[0, 0]) / w[0, 0]
        return S

    def closest(self, C, u, v, fix_u, fix_v, steps=10):
        """Closest points to C from the start parameters (fix_u / fix_v: that parameter kept): parameters, points."""
        u, v = u.copy(), v.copy()
        for _ in range(steps):
            S = self.eval(u, v)
            r = S[0, 0] - C
            gu, gv = (r * S[1, 0]).sum(1), (r * S[0, 1]).sum(1)
            guu, gvv = (S[1, 0] ** 2).sum(1), (S[0, 1] ** 2).sum(1)
            huu = guu + (r * S[2, 0]).sum(1)
            hvv = gvv + (r * S[0, 2]).sum(1)
            huv = (S[1, 0] * S[0, 1]).sum(1) + (r * S[1, 1]).sum(1)
            bad = (huu <= 0) | (hvv <= 0) | (huu * hvv - huv ** 2 <= 1e-12 * guu * gvv)
            huu, hvv = np.where(bad, guu, huu), np.where(bad, gvv, hvv)       # Gauss-Newton where not convex
            huv = np.where(bad, (S[1, 0] * S[0, 1]).sum(1), huv)
            hu = fix_u | ((u <= 0) & (gu > 0)) | ((u >= 1) & (gu < 0))       # held at a border
            hv = fix_v | ((v <= 0) & (gv > 0)) | ((v >= 1) & (gv < 0))
            huv = np.where(hu | hv, 0.0, huv)
            gu, gv = np.where(hu, 0.0, gu), np.where(hv, 0.0, gv)
            huu, hvv = np.where(huu > 0, huu, 1.0), np.where(hvv > 0, hvv, 1.0)
            det = huu * hvv - huv ** 2
            det = np.where(np.abs(det) > 1e-300, det, 1.0)
            su, sv = (hvv * gu - huv * gv) / det, (huu * gv - huv * gu) / det
            u, v = np.clip(u - su, 0, 1), np.clip(v - sv, 0, 1)
            if max(np.abs(su).max(), np.abs(sv).max()) < 1e-13:
                break
        return u, v, self.eval(u, v, 0)[0, 0]

    def normal(self, u, v):
        S = self.eval(u, v, 1)
        n = np.cross(S[1, 0], S[0, 1])
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        return n / np.where(ln > 0, ln, 1.0)


class Pieces:
    """The originals in their grid: global parameters 0 .. 1, cells as wide as their CV rows are long
    on average."""

    def __init__(self, surfs, cells, size):
        self.items = [Piece(S, sym, (c, r)) for S, (c, r, sym) in zip(surfs, cells)]
        w, h = np.zeros(size[0]), np.zeros(size[1])
        for p in self.items:
            w[p.cell[0]] += np.linalg.norm(np.diff(p.P, axis=0), axis=2).sum(0).mean()
            h[p.cell[1]] += np.linalg.norm(np.diff(p.P, axis=1), axis=2).sum(1).mean()
        self.X = np.concatenate([[0.0], np.cumsum(w)]) / w.sum()
        self.Y = np.concatenate([[0.0], np.cumsum(h)]) / h.sum()
        self.X[-1] = self.Y[-1] = 1.0

    def _local(self, p, u, v):
        c, r = p.cell
        return ((u - self.X[c]) / (self.X[c + 1] - self.X[c]), (v - self.Y[r]) / (self.Y[r + 1] - self.Y[r]))

    def point(self, u, v):
        u, v = np.asarray(u, dtype=np.float64), np.asarray(v, dtype=np.float64)
        ci = np.clip(np.searchsorted(self.X, u, side="left") - 1, 0, len(self.X) - 2)
        ri = np.clip(np.searchsorted(self.Y, v, side="left") - 1, 0, len(self.Y) - 2)
        out = np.zeros((len(u), 3))
        for p in self.items:
            m = (ci == p.cell[0]) & (ri == p.cell[1])
            if m.any():
                a, b = self._local(p, u[m], v[m])
                out[m] = p.eval(np.clip(a, 0, 1), np.clip(b, 0, 1), 0)[0, 0]
        return out

    def closest(self, C, u, v, side_u, side_v):
        """Closest points of the originals to C (started at the global u, v) and the normals there. side_u / side_v:
        the point belongs to a border u = const / v = const and is looked for on that border only."""
        n = len(C)
        best, S, N = np.full(n, np.inf), np.zeros((n, 3)), np.zeros((n, 3))
        nc, nr = len(self.X) - 1, len(self.Y) - 1
        for p in self.items:
            c, r = p.cell
            m = (u >= self.X[max(c - 1, 0)] - 1e-12) & (u <= self.X[min(c + 2, nc)] + 1e-12)
            m &= (v >= self.Y[max(r - 1, 0)] - 1e-12) & (v <= self.Y[min(r + 2, nr)] + 1e-12)
            m &= ~side_u | ((u < 0.5) & (c == 0)) | ((u > 0.5) & (c == nc - 1))
            m &= ~side_v | ((v < 0.5) & (r == 0)) | ((v > 0.5) & (r == nr - 1))
            if not m.any():
                continue
            a, b = self._local(p, u[m], v[m])
            a, b, Q = p.closest(C[m], np.clip(a, 0, 1), np.clip(b, 0, 1), side_u[m], side_v[m])
            d = np.linalg.norm(Q - C[m], axis=1)
            ix = np.nonzero(m)[0]
            t = d < best[ix]
            if t.any():
                best[ix[t]], S[ix[t]], N[ix[t]] = d[t], Q[t], p.normal(a[t], b[t])
        return best, S, N


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def _chord(X):
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(X, axis=0), axis=1))])
    return d / d[-1] if d[-1] > 0 else np.linspace(0, 1, len(X))


def _uniform_knots(deg, spans):
    return np.concatenate([np.zeros(deg), np.linspace(0, 1, spans + 1), np.ones(deg)])


class Fit:
    """Alias' fit of (u degree, v degree, u spans, v spans) to Pieces."""

    def __init__(self, pieces, du, dv, su, sv):
        self.g, self.d, self.s = pieces, (du, dv), (su, sv)
        self.k = (_uniform_knots(du, su), _uniform_knots(dv, sv))
        self.L = (layout(du, su), layout(dv, sv))
        self.A = tuple(basis(k, p, t) for k, p, t in zip(self.k, self.d, self.L))
        self.gr = tuple(np.array([k[i + 1:i + p + 1].mean() for i in range(len(k) - p - 1)])
                        for k, p in zip(self.k, self.d))
        nu, nv = len(self.L[0]), len(self.L[1])
        self.n = (nu, nv)
        U, V = np.meshgrid(self.L[0], self.L[1], indexing="ij")
        self.U, self.V = U.ravel(), V.ravel()
        I, J = np.meshgrid(np.arange(nu), np.arange(nv), indexing="ij")
        bu, bv = (I == 0) | (I == nu - 1), (J == 0) | (J == nv - 1)
        self.side_u, self.side_v = (bu & ~bv).ravel(), (bv & ~bu).ravel()
        self.corner, self.inner = (bu & bv).ravel(), (~bu & ~bv).ravel()
        au, av = np.diag(self.A[0]), np.diag(self.A[1])
        self.w = np.where(bu, 1.0, 1.0 / au[:, None]) * np.where(bv, 1.0, 1.0 / av[None, :])
        self.w = self.w.ravel()

    def _step(self, P, which, normal_only):
        C = np.einsum("ia,jb,abk->ijk", self.A[0], self.A[1], P).reshape(-1, 3)[which]
        _d, S, N = self.g.closest(C, self.U[which], self.V[which], self.side_u[which], self.side_v[which])
        D = S - C
        if normal_only:                                    # borders: across the surface only
            e = ~self.inner[which]
            D[e] = (D[e] * N[e]).sum(1, keepdims=True) * N[e]
        Q = P.reshape(-1, 3).copy()
        Q[which] += STEP * self.w[which][:, None] * D
        return Q.reshape(P.shape)

    def _coons(self, P, a, b):
        """The inner CVs from the border CVs; a / b: weights across u / v."""
        U, V = a[:, :, None], b[:, :, None]
        R = ((1 - U) * P[:1] + U * P[-1:] + (1 - V) * P[:, :1] + V * P[:, -1:]
             - ((1 - U) * (1 - V) * P[0, 0] + (1 - U) * V * P[0, -1] + U * (1 - V) * P[-1, 0] + U * V * P[-1, -1]))
        P = P.copy()
        P[1:-1, 1:-1] = R[1:-1, 1:-1]
        return P

    def run(self, guide=None):
        nu, nv = self.n
        P = self.g.point(self.U, self.V).reshape(nu, nv, 3)
        sides = np.nonzero(self.side_u | self.side_v)[0]
        for _ in range(EDGE_STEPS):
            P = self._step(P, sides, False)
        a = np.repeat(self.gr[0][:, None], nv, 1)
        b = np.repeat(self.gr[1][None, :], nu, 0)
        if guide:
            P = self._follow(P, guide)
            if guide in ("U0", "U1"):
                a = np.repeat(0.5 * (_chord(P[:, 0]) + _chord(P[:, -1]))[:, None], nv, 1)
                b = np.repeat(self.L[1][None, :], nu, 0)
            else:
                a = np.repeat(self.L[0][:, None], nv, 1)
                b = np.repeat(0.5 * (_chord(P[0]) + _chord(P[-1]))[None, :], nu, 0)
        P = self._coons(P, a, b)
        rest = np.nonzero(~self.corner)[0]
        for _ in range(ALL_STEPS):
            P = self._step(P, rest, True)
        return P

    def _follow(self, P, guide):
        """CV Guide Edge: the opposite border's CVs placed like the guide's. Each is set off from the guide's CV along
        the line across (between the sides' end points) by the distance the two had, then moved along that line back
        to the opposite border's own curve in ALL_STEPS steps."""
        u_side = guide in ("U0", "U1")
        row = {"U0": lambda X: X[0], "U1": lambda X: X[-1], "V0": lambda X: X[:, 0], "V1": lambda X: X[:, -1]}
        opp = {"U0": "U1", "U1": "U0", "V0": "V1", "V1": "V0"}[guide]
        G, own = row[guide](P).copy(), row[opp](P).copy()
        ax = 1 if u_side else 0
        L, A, k, p = self.L[ax], self.A[ax], self.k[ax], self.d[ax]
        n = len(L)
        t = _unit(own[-1] - own[0])
        lines, R = [], own.copy()
        for i in range(1, n - 1):
            q = _unit((1 - L[i]) * (own[0] - G[0]) + L[i] * (own[-1] - G[-1]))
            lines.append((q, _unit(np.cross(t, q))))
            R[i] = G[i] + np.linalg.norm(own[i] - G[i]) * q
        for _ in range(ALL_STEPS):
            C, Q = A @ R, R.copy()
            for i in range(1, n - 1):
                q, m = lines[i - 1]
                x, z = L[i], np.zeros(3)
                for _n in range(15):                       # C + z0 q + z1 m = own curve at x
                    c = (basis(k, p, [x]) @ own)[0]
                    dc = (basis(k, p, [x], 1) @ own)[0]
                    try:
                        z = np.linalg.solve(np.stack([q, m, -dc], 1), c - C[i])
                    except np.linalg.LinAlgError:
                        z = np.zeros(3)
                        break
                    x1 = min(max(x + z[2], 0.0), 1.0)
                    if abs(x1 - x) < 1e-13:
                        break
                    x = x1
                Q[i] += STEP * z[0] * q / A[i, i]
            R = Q
        P = P.copy()
        row[opp](P)[:] = R
        return P

    def feet(self, P):
        """For smoothing: every CV's closest point on the originals and the normal there."""
        C = P.reshape(-1, 3)
        _d, S, N = self.g.closest(C, self.U, self.V, self.side_u, self.side_v)
        S[self.corner], N[self.corner] = C[self.corner], 0.0
        return S.reshape(P.shape), N.reshape(P.shape)

    def smooth(self, P, feet, s_u, s_v):
        """U / V Smooth 0 .. 1: the CVs' heights over the originals drawn towards their neighbours', along u, then v."""
        if s_u <= 0 and s_v <= 0:
            return P
        S, N = feet
        O = ((P - S) * N).sum(2)
        H = O.copy()
        for s, ax in ((s_u, 0), (s_v, 1)):
            if s <= 0:
                continue
            X, T = np.moveaxis(H, ax, 0), np.moveaxis(S, ax, 0)
            d = np.linalg.norm(np.diff(T, axis=0), axis=2)
            f = d[1:] / np.maximum(d[1:] + d[:-1], 1e-300)
            X = X.copy()
            for _ in range(SMOOTH_STEPS):
                X[1:-1] += 0.75 * s * (f * X[:-2] + (1 - f) * X[2:] - X[1:-1])
            H = np.moveaxis(X, 0, ax)
        return P + (H - O)[:, :, None] * N

    def deviation(self, P):
        """The largest distance of points of the result (6 per span, as Alias' Show Deviation) from the originals."""
        a, b = (np.linspace(0, 1, 6 * n + 1) for n in self.s)
        C = np.einsum("ia,jb,abk->ijk", basis(self.k[0], self.d[0], a), basis(self.k[1], self.d[1], b), P)
        U, V = np.meshgrid(a, b, indexing="ij")
        no = np.zeros(U.size, dtype=bool)
        return float(self.g.closest(C.reshape(-1, 3), U.ravel(), V.ravel(), no, no)[0].max())

    def surface(self, P):
        return (self.d[0], self.d[1], self.k[0].tolist(), self.k[1].tolist(), P.shape[0], P.shape[1],
                [tuple(map(float, x)) for x in P.reshape(-1, 3)], None)


def combine(surfs, cells, size, degrees, spans, guide=None, smooth=(0.0, 0.0), auto=(False, False), limit=None):
    """Alias' Combine Surfaces for originals in a grid (cells = [(column, row, symmetry)], size = (columns, rows)):
    (surface, deviation, (U Smooth, V Smooth) used). auto: the largest smoothing within `limit` (V first)."""
    F = Fit(Pieces(surfs, cells, size), degrees[0], degrees[1], spans[0], spans[1])
    P = F.run(guide)
    s = [0.0 if auto[0] else float(smooth[0]), 0.0 if auto[1] else float(smooth[1])]
    if any(s) or any(auto):
        feet = F.feet(P)
        for ax in (1, 0):                                  # Auto Smooth V takes what the limit allows; with both on
            if not auto[ax] or (ax == 0 and auto[1] and s[1] < 1.0):    # Alias then leaves U at 0
                continue
            lo, hi = 0.0, 1.0
            for x in [1.0] + [None] * 12:
                x = 0.5 * (lo + hi) if x is None else x
                s[ax] = x
                if F.deviation(F.smooth(P, feet, s[0], s[1])) <= limit:
                    lo = x
                    if x == 1.0:
                        break
                else:
                    hi = x
            s[ax] = lo
        P = F.smooth(P, feet, s[0], s[1])
    return F.surface(P), F.deviation(P), (s[0], s[1])


def _blossom(k, p, P, span, args):
    """The polar form of the polynomial piece over knots[span] .. knots[span + 1]."""
    d = [P[span - p + j].copy() for j in range(p + 1)]
    for r in range(1, p + 1):
        for j in range(p, r - 1, -1):
            a, b = k[j + span - p], k[j + 1 + span - r]
            f = (args[r - 1] - a) / (b - a)
            d[j] = (1 - f) * d[j - 1] + f * d[j]
    return d[p]


def extend_ends(S, u0=0.0, u1=0.0, v0=0.0, v1=0.0):
    """Alias' Extend: the ends of the parameter range 0 .. 1 moved out (or in, negative) by these amounts, the first
    and last polynomial pieces carried on; amounts are held to EXTEND_MIN .. EXTEND_MAX."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.array(pts, dtype=np.float64).reshape(nu, nv, 3)
    if w is not None:
        W = np.array(w, dtype=np.float64).reshape(nu, nv, 1)
        P = np.concatenate([P * W, W], axis=2)
    out = []
    for ax, (k, p, lo, hi) in enumerate(((ku, du, u0, u1), (kv, dv, v0, v1))):
        lo, hi = (min(max(float(x), EXTEND_MIN), EXTEND_MAX) for x in (lo, hi))
        k = np.array(k, dtype=np.float64)
        if lo == 0.0 and hi == 0.0:
            out.append(k.tolist())
            continue
        a, b = k[p], k[-p - 1]
        a2, b2 = a - lo * (b - a), b + hi * (b - a)
        inner = [x for x in k[p + 1:-p - 1] if a2 + 1e-12 < x < b2 - 1e-12]
        new = np.array([a2] * (p + 1) + inner + [b2] * (p + 1))
        X = np.moveaxis(P, ax, 0)
        Y = []
        for i in range(len(new) - p - 1):
            j = next(j for j in range(i, i + p + 1) if new[j + 1] > new[j])       # a span this CV acts on
            mid = min(max(0.5 * (new[j] + new[j + 1]), a), b)
            span = int(np.clip(np.searchsorted(k, mid, side="right") - 1, p, len(k) - p - 2))
            Y.append(_blossom(k, p, X, span, new[i + 1:i + p + 1]))
        P = np.moveaxis(np.array(Y), 0, ax)
        out.append(new.tolist())
    if w is not None:
        w = P[:, :, 3].ravel().tolist()
        P = P[:, :, :3] / P[:, :, 3:]
    return (du, dv, out[0], out[1], P.shape[0], P.shape[1], [tuple(map(float, x)) for x in P.reshape(-1, 3)], w)
