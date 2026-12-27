# SPDX-License-Identifier: GPL-3.0-or-later
"""Combine Surfaces for pieces that do not meet corner to corner: a long edge beside several short ones, star points inside
(the surfaces of Surface From Subdiv and Settle Area). The outer border comes from the shell topology; the four sides are fitted
first, each on its own, so that they stay on the neighbours' edges; the CVs inside then follow the pieces, the row beside a side
also their tangent planes there. Surfcore's own fit: Alias' for such pieces is not recorded."""
import numpy as np

from . import dense
from .combinefit import Piece, basis

SIDE = 161                      # points along a side
INSIDE = 7                      # points per span and direction of a piece
ROUNDS = 4                      # closest points and CVs in turn
ALONG, TANGENT = 0.1, 0.03      # weights: a point's place along the surface, the slope against the tangent planes at the sides


def border(surfs, gap):
    """The edges (curves) that one piece has for itself, also parts of a natural edge."""
    from . import sc
    from .breptopo import native
    from .edges import edge_curve
    loops = []
    for S in surfs:
        a, b, c, d = S[2][S[0]], S[2][-S[0] - 1], S[3][S[1]], S[3][-S[1] - 1]
        loops.append([[(a, c), (b, c), (b, d), (a, d)]])
    P = np.concatenate([np.asarray(S[6], dtype=np.float64) for S in surfs])
    gap = max(gap, 1e-4 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))))     # (below, its samples along curved edges miss)
    topo = native(sc.shell_topology, surfs, loops, gap, True)
    count, out = {}, []
    for f in topo["faces"]:
        for u in (u for lp in (f or {}).get("loops", ()) for u in lp if not u["vertex"]):
            count[u["index"]] = count.get(u["index"], 0) + 1
    for S, f, lp0 in zip(surfs, topo["faces"], loops):
        (a, c), (b, d) = lp0[0][0], lp0[0][2]
        for u in (u for lp in (f or {}).get("loops", ()) for u in lp if not u["vertex"] and count[u["index"]] == 1):
            q = [((x - a) / (b - a), (y - c) / (d - c)) for x, y in u["uv"]]
            for p, r in zip(q, q[1:]):
                ax = 0 if abs(r[0] - p[0]) > abs(r[1] - p[1]) else 1            # along u, along v
                lo, hi = sorted((p[ax], r[ax]))
                if hi - lo < 1e-9:
                    continue
                crv = edge_curve(S, ("V" if ax == 0 else "U") + ("1" if p[1 - ax] > 0.5 else "0"))
                if hi < 1.0 - 1e-9:
                    crv = sc.curve_split(crv, hi)[0]
                if lo > 1e-9:
                    crv = sc.curve_split(crv, lo / hi if hi < 1.0 - 1e-9 else lo)[1]
                out.append(crv)
    return out


def _side_points(c):
    """Points evenly along a curve, by arc length."""
    from . import sc
    d, k = c[0], c[1]
    t = np.unique(np.concatenate([np.linspace(a, b, 40) for a, b in zip(k[d:-d - 1], k[d + 1:len(k) - d]) if b > a]))
    P = np.array([sc.curve_eval(c, float(x), 0)[0] for x in t])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    at = np.interp(np.linspace(0.0, s[-1], SIDE), s, t)
    return np.array([sc.curve_eval(c, float(x), 0)[0] for x in at])


def _knots(p, s):
    return np.concatenate([np.zeros(p), np.linspace(0.0, 1.0, s + 1), np.ones(p)])


def _side_fit(P, p, s, normals):
    """CVs of a curve through the ends of P and closest to the points between, its ends' tangents square to the two normals (so
    that the surface has the pieces' tangent planes in its corners)."""
    k, t = _knots(p, s), np.linspace(0.0, 1.0, len(P))
    fine = np.linspace(0.0, 1.0, 1201)
    F = basis(k, p, fine)
    C = None
    for i in range(6):
        B = basis(k, p, t)
        X = np.zeros((B.shape[1], 3))
        X[0], X[-1] = P[0], P[-1]
        if len(X) > 2:
            n = len(X) - 2
            A = np.concatenate([np.kron(np.eye(3), B[:, 1:-1]), np.zeros((2, 3 * n))])
            r = np.concatenate([(P - B[:, [0, -1]] @ X[[0, -1]]).T.ravel(), np.zeros(2)])
            for row, (at, e, N) in enumerate(((0, 0, normals[0]), (n - 1, -1, normals[1]))):
                A[len(P) * 3 + row, at + n * np.arange(3)] = 10.0 * len(P) * N
                r[len(P) * 3 + row] = 10.0 * len(P) * (N @ X[e])
            X[1:-1] = np.linalg.lstsq(A, r, rcond=None)[0].reshape(3, n).T
        C = X
        if i == 5:
            break
        Q = F @ X                                               # the points' closest places on it
        j = np.argmin(((P[:, None] - Q[None]) ** 2).sum(axis=2), axis=1).clip(1, len(fine) - 2)
        D = Q[j + 1] - Q[j - 1]
        t = fine[j] + ((P - Q[j]) * D).sum(1) / np.maximum((D * D).sum(1), 1e-300) * (fine[j + 1] - fine[j - 1])
        t = np.maximum.accumulate(t.clip(0.0, 1.0))
        t[0], t[-1] = 0.0, 1.0
    return C


class Run:
    """The pieces' points, and the points and normals along the four sides (curves one after the other round the border)."""

    def __init__(self, surfs, sides):
        self.pieces = [Piece(S, 0, (0, 0)) for S in surfs]
        P = []
        for S, x in zip(surfs, self.pieces):
            u, v = (np.linspace(0.0, 1.0, INSIDE * (len(set(k[d:len(k) - d])) - 1) + 1) for k, d in ((S[2], S[0]), (S[3], S[1])))
            U, V = np.meshgrid(u, v, indexing="ij")
            P.append(x.eval(U.ravel(), V.ravel(), 0)[0, 0])
        self.P = np.concatenate(P)
        s = [_side_points(c) for c in sides]
        self.sides = [s[0], s[1], s[2][::-1], s[3][::-1]]       # v = 0, u = 1, v = 1, u = 0
        self.normals = [self.on(p, True)[1] for p in self.sides]
        self.fitted = {}

    def side(self, i, p, s):
        if (i, p, s) not in self.fitted:
            self.fitted[i, p, s] = _side_fit(self.sides[i], p, s, self.normals[i][[0, -1]])
        return self.fitted[i, p, s]

    def on(self, C, normals=False):
        """The pieces' closest points to C (distances), and the normals there."""
        best, N = np.full(len(C), np.inf), np.zeros((len(C), 3))
        no = np.zeros(len(C), dtype=bool)
        for x in self.pieces:
            g = np.linspace(0.0, 1.0, 9)
            U, V = (a.ravel() for a in np.meshgrid(g, g, indexing="ij"))
            G = x.eval(U, V, 0)[0, 0]
            j = np.argmin(((C[:, None] - G[None]) ** 2).sum(axis=2), axis=1)
            u, v, Q = x.closest(C, U[j], V[j], no, no)
            d = np.linalg.norm(Q - C, axis=1)
            m = d < best
            best[m] = d[m]
            if normals and m.any():
                N[m] = x.normal(u[m], v[m])
        return best, N

    def fit(self, dd, spans, smooth, tol=np.inf):
        """(CVs, knots, deviation) of one surface with these degrees and spans; the deviation both ways, only the pieces' when that
        is over `tol` already."""
        (p, q), (su, sv) = dd, spans
        ku, kv = _knots(p, su), _knots(q, sv)
        nu, nv = p + su, q + sv
        X = np.zeros((nu, nv, 3))
        X[:, 0], X[:, -1] = self.side(0, p, su), self.side(2, p, su)
        X[-1], X[0] = self.side(1, q, sv), self.side(3, q, sv)
        a = np.array([ku[i + 1:i + p + 1].mean() for i in range(nu)])[:, None, None]
        b = np.array([kv[i + 1:i + q + 1].mean() for i in range(nv)])[None, :, None]
        ruled = ((1 - a) * X[:1] + a * X[-1:] + (1 - b) * X[:, :1] + b * X[:, -1:]
                 - ((1 - a) * (1 - b) * X[0, 0] + (1 - a) * b * X[0, -1] + a * (1 - b) * X[-1, 0] + a * b * X[-1, -1]))
        X[1:-1, 1:-1] = ruled[1:-1, 1:-1]
        inner = np.zeros((nu, nv), dtype=bool)
        inner[1:-1, 1:-1] = True
        inner = inner.ravel()
        no = np.zeros(len(self.P), dtype=bool)
        g = np.linspace(0.0, 1.0, 33)
        U, V = (x.ravel() for x in np.meshgrid(g, g, indexing="ij"))
        D2 = []
        for n, m, w, ax in ((nu, nv, smooth[0], 0), (nv, nu, smooth[1], 1)):
            d = np.diff(np.eye(n), 2, axis=0)
            D2.append(np.kron(d, np.eye(m)) * np.sqrt(w) if ax == 0 else np.kron(np.eye(m), d) * np.sqrt(w))
        D2 = np.concatenate(D2)
        fair2 = dense.gram(D2) if max(smooth) > 0 else 0.0
        u = v = kept = None
        for turn in range(ROUNDS + 1):
            S = Piece((p, q, ku.tolist(), kv.tolist(), nu, nv, X.reshape(-1, 3), None), 0, (0, 0))
            if u is None:
                j = np.argmin(((self.P[:, None] - S.eval(U, V, 0)[0, 0][None]) ** 2).sum(axis=2), axis=1)
                u, v = U[j], V[j]
            u, v, Q = S.closest(self.P, u, v, no, no, 10 if turn in (0, ROUNDS) else 3)
            dev = float(np.linalg.norm(Q - self.P, axis=1).max())
            if kept is None or dev < kept[0]:                   # (few spans: the CVs can slide too far in a round)
                kept = dev, X, S
            if turn == ROUNDS or not inner.any():
                break
            N = S.normal(u, v)
            W = (basis(ku, p, u)[:, :, None] * basis(kv, q, v)[:, None, :]).reshape(len(u), -1)
            n = len(u)
            K = (N[:, :, None] * N[:, None, :] + ALONG ** 2 * np.eye(3)) / n
            m = nu * nv
            A = np.zeros((3 * m, 3 * m))
            for i in range(3):
                for j in range(i, 3):
                    A[i * m:(i + 1) * m, j * m:(j + 1) * m] = dense.tdot(W, K[:, i, j, None] * W)
                    A[j * m:(j + 1) * m, i * m:(i + 1) * m] = A[i * m:(i + 1) * m, j * m:(j + 1) * m]
            r = (W.T @ (K @ self.P[:, :, None])[:, :, 0]).T.ravel()
            t = np.linspace(0.0, 1.0, SIDE)
            Bu, Bv = basis(ku, p, t), basis(kv, q, t)
            for M, cross in zip(self.normals, (np.einsum("ai,j->aij", Bu, basis(kv, q, [0.0], 1)[0]), np.einsum("i,aj->aij", basis(ku, p, [1.0], 1)[0], Bv),
                                               np.einsum("ai,j->aij", Bu, basis(kv, q, [1.0], 1)[0]), np.einsum("i,aj->aij", basis(ku, p, [0.0], 1)[0], Bv))):
                J = (M[:, :, None] * cross.reshape(SIDE, 1, m)).reshape(SIDE, 3 * m) * (TANGENT / np.sqrt(SIDE))
                A += dense.gram(J)
            fair = fair2 * (np.trace(A[:m, :m]) / max(np.trace(fair2), 1e-300)) * max(smooth) if max(smooth) > 0 else 0.0
            for i in range(3):
                A[i * m:(i + 1) * m, i * m:(i + 1) * m] += fair + 1e-12 * np.eye(m)
            f3, x = np.tile(inner, 3), X.reshape(-1, 3).T.ravel()
            x[f3] = dense.solve(A[np.ix_(f3, f3)], r[f3] - A[np.ix_(f3, ~f3)] @ x[~f3])
            X = x.reshape(3, m).T.reshape(nu, nv, 3)
        dev, X, S = kept
        if dev > tol:
            return X, (ku.tolist(), kv.tolist()), dev
        g = [np.linspace(0.0, 1.0, 5 * n + 1) for n in (su, sv)]
        G = [x.ravel() for x in np.meshgrid(*g, indexing="ij")]
        return X, (ku.tolist(), kv.tolist()), max(dev, float(self.on(S.eval(*G, 0)[0, 0])[0].max()))


    def rim(self, S):
        """Along the four sides: the largest distance of S from the pieces' edges, and the largest angle to their tangent planes."""
        gap = angle = 0.0
        no = np.zeros(SIDE, dtype=bool)
        t = np.linspace(0.0, 1.0, SIDE)
        for P, N, (u, v), held in zip(self.sides, self.normals, ((t, 0 * t), (0 * t + 1, t), (t, 0 * t + 1), (0 * t, t)), (1, 0, 1, 0)):
            u, v, Q = S.closest(P, u, v, no | (not held), no | bool(held))
            gap = max(gap, float(np.linalg.norm(Q - P, axis=1).max()))
            x = np.linalg.norm(np.cross(N, S.normal(u, v)), axis=1)
            angle = max(angle, float(np.degrees(np.arcsin(x.clip(0.0, 1.0))).max()))
        return gap, angle


def combine_run(surfs, sides, tol, dd, spans, smooth, max_spans):
    """One surface for the pieces: (SurfT, (u spans, v spans), deviation, (gap, angle) at the outer edges). spans: given, or None: few spans within tol: the same
    number both ways first, then as few as will do along u, then along v."""
    run = Run(surfs, sides)
    if spans is not None:
        best = run.fit(dd, spans, smooth)
    else:
        cap = max(1, min(max_spans, int(np.sqrt(len(run.P)) / 3)))
        best, below = None, 0
        for n in sorted({min(n, cap) for n in (1, 2, 3, 4, 6, 8, 12, 16, 24)}):
            new = run.fit(dd, (n, n), smooth, tol)
            if best is None or new[2] < best[2]:
                best, spans = new, (n, n)
            if new[2] <= tol:
                break
            below = n
        if best[2] <= tol:
            for ax in (0, 1):
                lo, hi = below if ax and spans[0] == spans[1] else 0, spans[ax]
                while hi - lo > 1:
                    n = (lo + hi) // 2
                    x = (n, spans[1]) if ax == 0 else (spans[0], n)
                    new = run.fit(dd, x, smooth, tol)
                    if new[2] <= tol:
                        hi, spans, best = n, x, new
                    else:
                        lo = n
    X, (ku, kv), dev = best
    S = (dd[0], dd[1], ku, kv, X.shape[0], X.shape[1], [tuple(map(float, x)) for x in X.reshape(-1, 3)], None)
    return S, spans, dev, run.rim(Piece(S, 0, (0, 0)))
