# SPDX-License-Identifier: GPL-3.0-or-later
"""The inner CVs of Alias' Corner Blend (blend_net), measured in Alias 2027.1 (alias_check/CORNER_BLEND_2027.md; the
nets in alias_check/corner_nets_2027.json).

The rule (exact to 0.00001 mm on Alias' own edges: three and four blends, curved base, any degree and spans of
Explicit Control):
1. the raw net: the bilinearly blended Coons patch of the edges' CVs, its two blending functions not straight lines but
   cubics from 0 to 1 that reach 1/2 at U Blend / V Blend (warp);
2. the CVs next to an edge on a blend: moved the shortest way onto the direction the blend runs there;
3. each inner CV: plus the moves of the four neighbouring rows' CVs in its row and column, each times (1 - x)^3, x from 0
   at that row to 1 at the opposite one;
4. the row next to the base stays as in 1 (Align Base Edge off) or is turned into the base's tangent planes (on).
"""

from itertools import combinations

import numpy as np

BLEND_MIN, BLEND_MAX = 0.17, 0.83           # Alias' U / V Blend act within these
W_TANGENT = 400.0               # tangency against moving the CVs: exact where the edges allow it, no wild nets where not


def warp(t):
    """Coefficients (a1, a2, a3) of the cubic s(x) = a1 x + a2 x^2 + a3 x^3 from 0 to 1 that is 1/2 at t, its slopes
    1/g at 0 and g at 1."""
    t = min(max(float(t), BLEND_MIN), BLEND_MAX)
    a, b, c = t * t * (1 - t), 3 * t * t - 2 * t ** 3 - 0.5, t * (1 - t) ** 2
    g = (b + np.sqrt(b * b + 4 * a * c)) / (2 * a)
    return 1 / g, 3 - 2 / g - g, 1 / g + g - 2


def warp_cvs(knots, deg, t):
    """The warp's B-spline coefficients on a clamped knot vector (its blossom)."""
    k = (np.asarray(knots, dtype=np.float64) - knots[0]) / (knots[-1] - knots[0])
    a1, a2, a3 = warp(t)
    out = []
    for i in range(len(k) - deg - 1):
        x = k[i + 1:i + deg + 1]
        out.append(a1 * x.mean() + a2 * np.mean([p * q for p, q in combinations(x, 2)])
                   + a3 * np.mean([p * q * r for p, q, r in combinations(x, 3)]))
    return np.array(out)


def _coons(P, wu, wv):
    u, v = wu[:, None, None], wv[None, :, None]
    return ((1 - u) * P[0][None] + u * P[-1][None] + (1 - v) * P[:, 0][:, None] + v * P[:, -1][:, None]
            - ((1 - u) * (1 - v) * P[0, 0] + u * (1 - v) * P[-1, 0] + (1 - u) * v * P[0, -1] + u * v * P[-1, -1]))


def _ring(S, e):
    """(CV index pairs on the edge, on the row next to it, knots, degree) of the natural edge e."""
    du, dv, ku, kv, nu, nv = S[:6]
    if e in ("V0", "V1"):
        a, b = (0, 1) if e == "V0" else (nv - 1, nv - 2)
        return [(i, a) for i in range(nu)], [(i, b) for i in range(nu)], ku, du
    a, b = (0, 1) if e == "U0" else (nu - 1, nu - 2)
    return [(a, j) for j in range(nv)], [(b, j) for j in range(nv)], kv, dv


def _tangent(S, X, conditions, frozen=()):
    """X with the CVs next to the edges moved as little as possible so that the cross derivatives meet the conditions:
    [(edge, fields)], fields(points) -> (samples, m, 3): directions the cross derivative must have no part along.
    Edge CVs and the CVs in frozen stay."""
    from .multiblend import basis
    nu, nv = S[4], S[5]
    ids, count = -np.ones((nu, nv), dtype=int), 0
    for e, _f in conditions:
        for i, j in _ring(S, e)[1]:
            if 0 < i < nu - 1 and 0 < j < nv - 1 and ids[i, j] < 0 and (i, j) not in frozen:
                ids[i, j] = count
                count += 1
    if not count:
        return X
    size = float(np.linalg.norm(np.ptp(X.reshape(-1, 3), axis=0))) or 1.0
    A, b = [np.eye(3 * count)], [np.zeros(3 * count)]
    for e, fields in conditions:
        edge, beside, kn, deg = _ring(S, e)
        ts = np.linspace(kn[0], kn[-1], 8 * len(edge) + 1)
        N = np.array([basis(kn, deg, float(t)) for t in ts])
        E, B = (np.array([X[q] for q in r]) for r in (edge, beside))
        D = N @ (B - E)
        F = fields(N @ E)                                       # (samples, m, 3)
        rows = np.zeros((*F.shape[:2], 3 * count))
        for k, q in enumerate(beside):
            if ids[q] >= 0:
                rows[:, :, 3 * ids[q]:3 * ids[q] + 3] += N[:, k][:, None, None] * F
        w = W_TANGENT / np.sqrt(len(ts))
        A.append(w * rows.reshape(-1, 3 * count))
        b.append(-w * np.einsum('smc,sc->sm', F, D).reshape(-1))
    x = np.linalg.lstsq(np.vstack(A), np.concatenate(b) / size, rcond=None)[0].reshape(-1, 3) * size
    X = X.copy()
    X[ids >= 0] += x[ids[ids >= 0]]
    return X


def across_blend(sc, F, along_u):
    """Condition along an edge on the blend F: the cross derivative goes the way F runs (along its u or v)."""
    def fields(pts):
        out = []
        for p in pts:
            u, v, _d = sc.surface_closest(F, tuple(map(float, p)))
            D = sc.surface_derivs(F, u, v, 1)
            run, other = (np.array(D[1][0]), np.array(D[0][1])) if along_u else (np.array(D[0][1]), np.array(D[1][0]))
            n = np.cross(run, other)
            m = np.cross(n, run)
            out.append([n / (np.linalg.norm(n) or 1.0), m / (np.linalg.norm(m) or 1.0)])
        return np.array(out, dtype=np.float64)
    return fields


def on_surface(sc, S):
    """Condition along an edge on S: the cross derivative lies in S' tangent plane."""
    def fields(pts):
        out = []
        for p in pts:
            u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
            out.append([sc.surface_eval(S, [(u, v)])[1][0]])
        return np.array(out, dtype=np.float64)
    return fields


def _surface(Q, X):
    return (*Q[:6], [tuple(map(float, p)) for p in X.reshape(-1, 3)], None)


def blend_net(sc, Q, conditions, u_blend=0.5, v_blend=0.7, base=None):
    """Q's edges with Alias' inner CVs. Q: U from the top edge to the base, V from the first
    blend's side to the second's; conditions: [(edge, across_blend(...))] for the edges on blends; base:
    on_surface(...) for Align Base Edge on. Alias' U runs across, from the second blend's side to the first's, its V
    from the top edge to the base."""
    du, dv, ku, kv, nu, nv = Q[:6]
    P = np.array(Q[6], dtype=np.float64).reshape(nu, nv, 3)
    if min(nu, nv) < 4:
        return Q
    kr = [kv[0] + kv[-1] - k for k in reversed(kv)]
    wu, wv = warp_cvs(ku, du, v_blend), 1.0 - warp_cvs(kr, dv, u_blend)[::-1]
    C = _coons(P, wu, wv)
    C[0], C[-1], C[:, 0], C[:, -1] = P[0], P[-1], P[:, 0], P[:, -1]
    X = _tangent(Q, C, conditions)
    M = X - C
    x, y = (np.arange(nu) - 1.0) / (nu - 3), (np.arange(nv) - 1.0) / (nv - 3)
    for i in range(2, nu - 2):
        for j in range(2, nv - 2):
            X[i, j] = C[i, j] + ((1 - x[i]) ** 3 * M[1, j] + x[i] ** 3 * M[-2, j]
                                 + (1 - y[j]) ** 3 * M[i, 1] + y[j] ** 3 * M[i, -2])
    if base is not None:
        X = _tangent(Q, X, [("U1", base)], frozen={(nu - 2, 1), (nu - 2, nv - 2)})
    return _surface(Q, X)
