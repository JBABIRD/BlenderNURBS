# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Smooth as Alias 2027.1 does it (alias_check/SMOOTH_2027.md, 2026-12-16; plain numpy).

One press of Smooth on a curve: the CVs X from (B'WB + c^2 D'D) X = B'WB P, then the end CVs put back.
- B: the basis at the CVs' Greville abscissae (a curve of one span: at degree + 3 even places), W: 1, at both ends 100.
- D: every inner CV less the straight line between its neighbours at its Greville abscissa; c = 4 x Smoothing factor.
Surfaces: the same on every CV row along U, then on every row along V (the edges are curves of their own). Fixed edges
with both directions: one system over the whole net (the border samples weigh 100, the border CVs are put back).
A closed (periodic) curve, and the closed direction of a surface, stay as they are."""
import numpy as np

END_WEIGHT = 100.0


def greville(d, k, n):
    return np.array([sum(k[i + 1:i + d + 1]) / d for i in range(n)], dtype=np.float64)


def _parts(d, k, n):
    """(basis at the samples, weights of the samples, D) for n CVs of degree d on the knots k."""
    from .curveedit import basis_matrix
    g = greville(d, k, n)
    inner = [x for x in k[d + 1:n] if k[d] < x < k[n]]
    s = np.linspace(k[d], k[n], d + 3) if not inner else np.clip(g, k[d], k[n])
    w = np.ones(len(s))
    w[0] = w[-1] = END_WEIGHT
    D = np.zeros((max(n - 2, 0), n))
    for i in range(1, n - 1):
        a = (g[i + 1] - g[i]) / ((g[i + 1] - g[i - 1]) or 1.0)
        D[i - 1, i - 1:i + 2] = a, -1.0, 1.0 - a
    return basis_matrix(k, d, s), w, D


def closed(d, k):
    from .curveedit import _is_periodic
    return _is_periodic((d, k, None, None))


def smooth_rows(d, k, P, factor, weights=None):
    """One press of Smooth on a curve's CVs P (n x 3; n x m x 3: every column on its own; weights n or n x m)."""
    P = np.asarray(P, dtype=np.float64)
    n = len(P)
    if n < 3 or factor <= 0.0 or closed(d, k):
        return P.copy()
    if weights is not None and P.ndim == 3:
        w = np.asarray(weights, dtype=np.float64)
        return np.stack([smooth_rows(d, k, P[:, j], factor, w[:, j]) for j in range(P.shape[1])], axis=1)
    B, w, D = _parts(d, k, n)
    if weights is not None:                     # a rational curve: its own basis
        B = B * np.asarray(weights, dtype=np.float64)[None, :]
        B /= B.sum(1, keepdims=True)
    R = B.T @ (w[:, None] * B)
    X = np.linalg.solve(R + (4.0 * factor) ** 2 * (D.T @ D), R @ P.reshape(n, -1)).reshape(P.shape)
    X[0], X[-1] = P[0], P[-1]
    return X


def smooth_inside(du, dv, ku, kv, P, factor, weights=None):
    """One press with Fixed edges and both directions on the net P (nu x nv x 3)."""
    nu, nv = P.shape[:2]
    (Bu, wu, Du), (Bv, wv, Dv) = _parts(du, ku, nu), _parts(dv, kv, nv)
    W = np.ones((len(wu), len(wv)))
    W[[0, -1]] = W[:, [0, -1]] = END_WEIGHT
    Ku, Kv, c2 = Du.T @ Du, Dv.T @ Dv, (4.0 * factor) ** 2
    h = np.ones((nu, nv)) if weights is None else np.asarray(weights, dtype=np.float64).reshape(nu, nv)
    den = Bu @ h @ Bv.T

    def gram(X):                                # B'WB X, one coordinate at a time
        return h * (Bu.T @ (W / den ** 2 * (Bu @ (h * X) @ Bv.T)) @ Bv)

    def full(X):
        return gram(X) + c2 * (Ku @ X + X @ Kv)
    out = np.empty_like(P)
    if nu * nv <= 900:
        I = np.eye(nu * nv)
        M = np.array([full(e.reshape(nu, nv)).ravel() for e in I]).T
        rhs = np.stack([gram(P[:, :, a]).ravel() for a in range(3)], axis=1)
        out[:] = np.linalg.solve(M, rhs).reshape(nu, nv, 3)
    else:                                       # conjugate gradients from the net itself
        diag = np.einsum("pi,qj,pq->ij", Bu ** 2, Bv ** 2, W / den ** 2) * h ** 2 \
            + c2 * (np.diag(Ku)[:, None] + np.diag(Kv)[None, :])
        for a in range(3):
            X = P[:, :, a].copy()
            r = -c2 * (Ku @ X + X @ Kv)
            z = r / diag
            p, rz, stop = z.copy(), float((r * z).sum()), 1e-26 * float((r * r / diag).sum())
            for _ in range(4 * nu * nv):
                if rz <= stop:
                    break
                q = full(p)
                al = rz / float((p * q).sum())
                X += al * p
                r -= al * q
                z = r / diag
                rz, old = float((r * z).sum()), rz
                p = z + rz / old * p
            out[:, :, a] = X
    out[0], out[-1], out[:, 0], out[:, -1] = P[0], P[-1], P[:, 0], P[:, -1]
    return out


def smooth_net(du, dv, ku, kv, P, factor, along_u=True, along_v=True, fixed_edges=False, weights=None):
    """One press of Smooth on the net P (nu x nv x 3)."""
    P = np.asarray(P, dtype=np.float64)
    cu, cv = closed(du, ku), closed(dv, kv)
    along_u, along_v = along_u and not cu, along_v and not cv
    if fixed_edges and along_u and along_v:
        return smooth_inside(du, dv, ku, kv, P, factor, weights)
    X = P
    w = None if weights is None else np.asarray(weights, dtype=np.float64).reshape(P.shape[:2])
    if along_u:
        X = smooth_rows(du, ku, X, factor, w)
    if along_v:
        X = smooth_rows(dv, kv, X.transpose(1, 0, 2), factor, None if w is None else w.T).transpose(1, 0, 2)
    if fixed_edges:
        X = X.copy()
        if not cu:
            X[0], X[-1] = P[0], P[-1]
        if not cv:
            X[:, 0], X[:, -1] = P[:, 0], P[:, -1]
    return X
