# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi Blend's curvature continuity (Alias 2027 help, Multi-Edge Blend: Seam Continuity G2, Inner Curvature, Edge
Continuity G2 for holes of any number of sides; not compared in Alias).

The patches of multiblend_n (degree 4, G1) are raised to degree 7 with the hole's border refitted in that degree, then
all inner CVs are solved together again by damped Gauss-Newton steps on the exact conditions at sample points: along
every seam the shared edge and both cross derivatives in one plane (G1) and the same normal curvature square to the
seam on both sides (with the shared curve and tangent plane that is G2); along the border the same against the
surrounding surface; and, far weaker, small third differences of the CVs.

Patch i: u = 1 is its seam with patch i + 1 (that one's v = 1), v = 0 lies on side i, u = 0 on side i - 1.
"""

from math import comb

import numpy as np

DEG = 7
W_G1, W_G2, W_FAIR, W_LAY = 30.0, 1.0, 0.1, 0.1
CORNER_FADE, CORNER_WIDTH, CORNER_FLOOR = 6, 0.25, 0.05     # as Alias' error dies out along a side
RIM_FADE = 2
W_ENDS = 3.0      # the seams' measured end tangents


def _bern(d, t, der=0):
    """The Bernstein polynomials of degree d at t, or their der-th derivatives."""
    if der:
        B = _bern(d - 1, t, der - 1)
        return d * (np.concatenate([[0.0], B]) - np.concatenate([B, [0.0]]))
    return np.array([comb(d, i) * t ** i * (1 - t) ** (d - i) for i in range(d + 1)])


def elevate(P, d):
    """Bezier CVs (n + 1, ...) raised to degree d along the first axis."""
    P = np.asarray(P, dtype=np.float64)
    while len(P) - 1 < d:
        m = len(P)
        f = (np.arange(m + 1) / m).reshape((-1,) + (1,) * (P.ndim - 1))
        z = np.zeros((1,) + P.shape[1:])
        P = f * np.concatenate([z, P]) + (1 - f) * np.concatenate([P, z])
    return P


def _ders(d, u, v):
    """Weights over the CVs (N x N) of S, Su, Sv, Suu, Suv, Svv at (u, v)."""
    U = [_bern(d, u, k) for k in range(3)]
    V = [_bern(d, v, k) for k in range(3)]
    return {(a, b): np.outer(U[a], V[b]) for a, b in ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2))}


def _second(W, G, e_is_u, n):
    """(weights of the normal curvature square to the curve along e, its value, the cross direction's length in the
    plane, the direction w) for the patch G at the point of W; e: the curve's parameter (u or v), n: the normal."""
    e1, c1 = ((1, 0), (0, 1)) if e_is_u else ((0, 1), (1, 0))
    e2, c2 = ((2, 0), (0, 2)) if e_is_u else ((0, 2), (2, 0))
    S = lambda k: np.tensordot(W[k], G, axes=([0, 1], [0, 1]))
    e, c = S(e1), S(c1)
    w = np.cross(n, e)
    w /= np.linalg.norm(w) or 1.0
    cw = float(c @ w)
    if abs(cw) < 1e-12:
        cw = 1e-12
    be = 1.0 / cw
    al = -be * float(c @ e) / max(float(e @ e), 1e-300)
    Q = al * al * W[e2] + 2 * al * be * W[(1, 1)] + be * be * W[c2]
    return Q, float(n @ np.tensordot(Q, G, axes=([0, 1], [0, 1]))), abs(cw), w


def _normal(W, G):
    S = lambda k: np.tensordot(W[k], G, axes=([0, 1], [0, 1]))
    n = np.cross(S((1, 0)), S((0, 1)))
    ln = float(np.linalg.norm(n))
    return n / ln if ln > 1e-300 else n


def seam_check(Ps, samples=41):
    """(largest angle in degrees, largest difference of the normal curvature across the seams, the largest such
    curvature met) over the seams of the patches."""
    n, d = len(Ps), len(Ps[0]) - 1
    ang = dif = top = 0.0
    for i in range(n):
        G, H = Ps[i], Ps[(i + 1) % n]
        for t in np.linspace(0.0, 1.0, samples):
            A, B = _ders(d, 1.0, t), _ders(d, t, 1.0)
            na, nb = _normal(A, G), _normal(B, H)
            c = float(na @ nb)
            if c < 0:
                nb, c = -nb, -c
            ang = max(ang, float(np.degrees(np.arccos(min(1.0, c)))))
            ka, kb = _second(A, G, False, na)[1], _second(B, H, True, nb)[1]
            dif, top = max(dif, abs(ka - kb)), max(top, abs(ka), abs(kb))
    return ang, dif, top


def _dot(a, b):
    return np.sum(a * b, axis=-1)


def _cross(a, b):
    return np.stack([a[..., 1] * b[..., 2] - a[..., 2] * b[..., 1], a[..., 2] * b[..., 0] - a[..., 0] * b[..., 2],
                     a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]], axis=-1)


def _square_curvature(D, n):
    """The normal curvature square to the curve from D = (S_e, S_c, S_ee, S_ec, S_cc) (..., 5, 3) and the unit normal
    n; plain sums and roots only, so that complex steps give its derivatives."""
    e, c, ee, ec, cc = (D[..., k, :] for k in range(5))
    le = _dot(e, e)
    w = _cross(n, e) / np.sqrt(le)[..., None]
    be = 1.0 / _dot(c, w)
    al = -be * _dot(c, e) / le
    return _dot(n, (al * al)[..., None] * ee + (2 * al * be)[..., None] * ec + (be * be)[..., None] * cc)


def _seam_residuals(D, g2):
    """D (samples, 10, 3): S_e .. S_cc of the patch, then of the next one. (samples, 1 or 2)."""
    e, c1, c2 = D[:, 0], D[:, 1], D[:, 6]
    n1, n2 = _cross(e, c1), _cross(c2, e)               # the cross derivatives point at the seam from both sides
    r = [W_G1 * _dot(n1, c2) / np.sqrt(_dot(n1, n1) * _dot(c2, c2))]
    if g2:
        n = n1 / np.sqrt(_dot(n1, n1))[:, None] + n2 / np.sqrt(_dot(n2, n2))[:, None]
        n = n / np.sqrt(_dot(n, n))[:, None]
        r.append(W_G2 * (_square_curvature(D[:, :5], n) - _square_curvature(D[:, 5:], n)))
    return np.stack(r, axis=1)


def _rim_residuals(D, nr, k, f, g2):
    """D (samples, 5, 3) along the border; nr, k: the surroundings' normal and curvature there, f: a fade to the
    corners."""
    r = [W_G1 * np.maximum(f, CORNER_FLOOR) * _dot(D[:, 1], nr) / np.sqrt(_dot(D[:, 1], D[:, 1]))]
    if g2:
        r.append(W_G2 * f ** RIM_FADE * (_square_curvature(D, nr) - k))
    return np.stack(r, axis=1)


def _jacobian(fun, D):
    """(fun(D), its derivatives (samples, residuals, vectors, 3)) by complex steps."""
    r = fun(D)
    J = np.zeros((*r.shape, *D.shape[1:]))
    for a in range(D.shape[1]):
        for c in range(3):
            Z = D.astype(np.complex128)
            Z[:, a, c] += 1e-30j
            J[:, :, a, c] = fun(Z).imag / 1e-30
    return r, J


def refine(sc, patches, masters, borders, seam_g2=True, edge_g2=False, rounds=25, star=None, samples=25,
           deg=DEG, w_fair=W_FAIR, w_lay=W_LAY, info=None, ends=None, seams=None):
    """patches: the G1 patches' CVs (each 5 x 5 x 3, multiblend_n's layout); masters: the sides (multiblend_n.Side) in loop
    order; borders(deg): per side its first and second part's CVs in that degree. star: hold the star point there.
    ends: (the seams' tangents at the star point, where they leave the sides), kept nearly. seams: the seams' CVs from
    the sides to the star point, kept (the start patches' inside moves along with them).
    Returns the patches' CVs (8 x 8 x 3)."""
    from .multiblend import normal_curvature
    n, N = len(patches), deg + 1
    Ps = [elevate(elevate(G, deg).transpose(1, 0, 2), deg).transpose(1, 0, 2) for G in patches]
    first, second = borders(deg)
    for i in range(n):
        Ps[i][:, 0], Ps[i][0, :] = first[i], np.asarray(second[(i - 1) % n])[::-1]
    allp = np.concatenate([G.reshape(-1, 3) for G in Ps])
    o, size = allp.mean(axis=0), float(np.linalg.norm(np.ptp(allp, axis=0))) or 1.0
    Ps = [(G - o) / size for G in Ps]
    if seams is not None:
        new = [(np.asarray(c, dtype=np.float64) - o) / size for c in seams]
        w = (np.arange(N) / deg)[:, None]
        for i in range(n):
            du, dv = new[i] - Ps[i][deg], new[i - 1] - Ps[i][:, deg]
            Ps[i] = Ps[i] + w[:, None] * du[None] + w[None] * dv[:, None] - w[:, None] * w[None] * du[deg]
    if star is not None:
        for G in Ps:
            G[deg, deg] = (np.asarray(star, dtype=np.float64) - o) / size
    # one number per free CV: seams and the star point are shared
    if ends is not None and seams is None:
        for i in range(n):
            out, into = (np.asarray(x[i], dtype=np.float64) / size / deg for x in ends)
            Ps[i][deg, deg - 1] = Ps[(i + 1) % n][deg - 1, deg] = Ps[i][deg, deg] + out
            Ps[i][deg, 1] = Ps[(i + 1) % n][1, deg] = Ps[i][deg, 0] + into
    ids = -np.ones((n, N, N), dtype=int)
    count = 0
    for i in range(n):
        for a in range(1, N if seams is None else deg):
            for b in range(1, deg):
                ids[i, a, b] = count
                count += 1
    if star is None:
        ids[:, deg, deg] = count
        count += 1
    for i in range(n):
        ids[i, 1:deg, deg] = ids[(i - 1) % n, deg, 1:deg]
    X = np.zeros((count, 3))
    for i in range(n):
        X[ids[i][ids[i] >= 0]] = Ps[i][ids[i] >= 0]

    def functional(rows):
        """rows: per sample and vector the part (patch, N x N weights). (L, C): vectors = L @ X + C."""
        L, C = np.zeros((len(rows), len(rows[0]), count)), np.zeros((len(rows), len(rows[0]), 3))
        for q, vecs in enumerate(rows):
            for m, (i, W) in enumerate(vecs):
                free = ids[i] >= 0
                np.add.at(L[q, m], ids[i][free], W[free])
                C[q, m] = W[~free] @ Ps[i][~free]
        return L, C
    along_u = ((1, 0), (0, 1), (2, 0), (1, 1), (0, 2))   # S_e, S_c, S_ee, S_ec, S_cc for a curve along u
    along_v = ((0, 1), (1, 0), (0, 2), (1, 1), (2, 0))
    ts = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, samples))           # denser toward the ends
    rows = []
    for i in range(n):
        for t in ts:
            A, B = _ders(deg, 1.0, t), _ders(deg, t, 1.0)
            rows.append([(i, A[q]) for q in along_v] + [((i + 1) % n, B[q]) for q in along_u])
    Ls, Cs = functional(rows)
    rows, nr, kr, fr = [], [], [], []
    for i in range(n):
        # where the surroundings meet at an angle the patch can follow neither: its normal at the corner is the one of
        # its two border curves, and the surroundings' normals are turned toward it, less and less away from the corner
        corner = np.cross(Ps[i][1, 0] - Ps[i][0, 0], Ps[i][0, 1] - Ps[i][0, 0])
        corner /= np.linalg.norm(corner) or 1.0
        for side, around in ((along_u, masters[i]), (along_v, masters[(i - 1) % n])):
            if not around.on:                                               # a free curve: only met
                continue
            S, u, v = around.foot(sc, Ps[i][0, 0] * size + o)
            m = np.array(sc.surface_eval(S, [(u, v)])[1][0], dtype=np.float64)
            turn = (corner if float(corner @ m) >= 0 else -corner) - m
            if float(np.linalg.norm(turn)) > 0.2:                           # (a real edge there: left alone)
                turn *= 0.0
            for t in ts:
                W = _ders(deg, t, 0.0) if side is along_u else _ders(deg, 0.0, t)
                at = lambda q: np.tensordot(W[q], Ps[i], axes=([0, 1], [0, 1]))
                S, u, v = around.foot(sc, at((0, 0)) * size + o)
                m = np.array(sc.surface_eval(S, [(u, v)])[1][0], dtype=np.float64)
                m = m + (1.0 - t) ** CORNER_FADE * turn
                m /= np.linalg.norm(m)
                d = np.cross(m, at(side[0]))
                k = normal_curvature(sc, S, (u, v), d / (np.linalg.norm(d) or 1.0))[0] * size if edge_g2 else 0.0
                rows.append([(i, W[q]) for q in side])
                nr.append(m)
                kr.append(k)
                fr.append(min(1.0, min(t, 1.0 - t) / CORNER_WIDTH))
    Lr, Cr = functional(rows) if rows else (np.zeros((0, 5, count)), np.zeros((0, 5, 3)))
    nr, kr, fr, rows_r = np.array(nr), np.array(kr), np.array(fr), len(nr)
    rows = []
    for i in range(n):                                  # third differences: no pull toward flat
        for a in range(N):
            for b in range(N):
                for da, db in ((1, 0), (0, 1)):
                    if a + 3 * da <= deg and b + 3 * db <= deg:
                        W = np.zeros((N, N))
                        for q, c in enumerate((-1.0, 3.0, -3.0, 1.0)):
                            W[a + q * da, b + q * db] = c
                        rows.append([(i, w_fair * W)])
    Lf, Cf = functional(rows)
    Lf, Cf = Lf[:, 0], Cf[:, 0]
    parts = [(Ls, Cs, lambda D: _seam_residuals(D, seam_g2))]
    if rows_r:
        parts.append((Lr, Cr, lambda D: _rim_residuals(D, nr, kr, fr, edge_g2)))
    flat = Lf.T @ Lf
    # the CVs stay near the start's layout along the surface (across the start's normals): that leaves the shape free
    # and keeps the patches from folding over where the conditions alone would allow it
    X0, nk = X.copy(), np.zeros((count, 3))
    for i in range(n):
        for a in range(1, N):
            for b in range(1, N):
                if ids[i, a, b] >= 0:
                    m = _normal(_ders(deg, a / deg, b / deg), Ps[i])
                    nk[ids[i, a, b]] += m if float(m @ nk[ids[i, a, b]]) >= 0 else -m
    nk /= np.maximum(np.linalg.norm(nk, axis=1), 1e-300)[:, None]
    tie = w_lay ** 2 * (np.eye(3)[None] - nk[:, :, None] * nk[:, None, :])
    if ends is not None and seams is None:
        for i in range(n):
            tie[ids[i, deg, [1, deg - 1]]] = W_ENDS ** 2 * np.eye(3)
    spot = 3 * np.arange(count)[:, None] + np.arange(3)

    def cost(X):
        return sum(float(np.sum(fun(np.einsum('qmk,kc->qmc', L, X) + C) ** 2)) for L, C, fun in parts) \
            + float(np.sum((Lf @ X + Cf) ** 2)) + float(np.einsum('kc,kcd,kd->', X - X0, tie, X - X0))
    now, lam = cost(X), 1e-4
    for _r in range(rounds):
        H, g = np.zeros((3 * count, 3 * count)), np.zeros(3 * count)
        for c in range(3):
            H[c::3, c::3] += flat
        H[spot[:, :, None], spot[:, None, :]] += tie
        g += (Lf.T @ (Lf @ X + Cf) + np.einsum('kcd,kd->kc', tie, X - X0)).reshape(-1)
        for L, C, fun in parts:
            r, J = _jacobian(fun, np.einsum('qmk,kc->qmc', L, X) + C)
            J = np.einsum('qrmc,qmk->qrkc', J, L).reshape(-1, 3 * count)
            H += J.T @ J
            g += J.T @ r.reshape(-1)
        dg = np.diag(H)
        for _try in range(12):
            step = np.linalg.solve(H + lam * np.diag(dg + 1e-6 * dg.max()), -g).reshape(count, 3)
            new = cost(X + step)
            if np.isfinite(new) and new < now:
                break
            lam *= 10.0
        else:
            break
        gain, now, X, lam = (now - new) / max(now, 1e-300), new, X + step, max(lam * 0.1, 1e-12)
        if gain < 1e-4:
            break
    if info is not None:
        info.update(rounds=_r + 1, cost=now)
    out = []
    for i in range(n):
        G = Ps[i].copy()
        G[ids[i] >= 0] = X[ids[i][ids[i] >= 0]]
        out.append(G * size + o)
    return out
