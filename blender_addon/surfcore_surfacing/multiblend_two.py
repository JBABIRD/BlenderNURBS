# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi Blend for a hole with two sides, after Alias 2027.1 (alias_check/MULTI_BLEND_2027.md, "Two sides: the rule").

Both sides are cut at a third and two thirds; four patches, degree 3 x 3: one in each of the two corners and two in the
middle, between two star points. All five seams are quadratic curves. With T the tangent of the other side at a corner (over a
third of it), written in the surrounding surface's own two directions, a seam leaves its side along 1/2 of T across the side and
3/5 of T along it, each corner counting by the rule in `_into`. At a star point the tangents of its three seams add
up to zero. The patches' insides follow from the conditions at their corners: along the middle thirds they leave the sides
as the seams do; each seam has the tangents on its two sides differ by its own, in a share that runs evenly along it (tangent
plane across it); at the hole's corners the mean of what the two surroundings say.

Compared with four holes of Alias (one symmetric and curved, three unsymmetric: two flat, one curved). Alias' patches are only roughly tangent to the surroundings beside the corners (0.5 and 0.6 degree there)."""

import numpy as np

from .multiblend_g2 import CORNER_FADE, _ders, _jacobian, _normal, _rim_residuals, _seam_residuals, elevate
from .multiblend_n import Side, loop_order, side_frame, turned

ACROSS, ALONG = 0.5, 0.6         # the shares of T across and along the side
MOST = 4.0                       # the largest ratio of T across the side at the two corners that is followed
MAX_DEG = 9


def _piece(sc, crv, a, b, deg):
    """The curve between its parameters a and b as degree-deg Bezier CVs: exact where it can be, else fitted with its ends and end
    tangents kept. Returns (CVs, the largest distance)."""
    ts = np.linspace(a, b, 41)
    Q = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in ts], dtype=np.float64)
    D = [np.array(sc.curve_eval(crv, float(t), 1)[1], dtype=np.float64) * (b - a) / deg for t in (a, b)]
    from math import comb
    s = np.linspace(0.0, 1.0, 41)
    B = np.stack([comb(deg, i) * s ** i * (1 - s) ** (deg - i) for i in range(deg + 1)], 1)
    P = np.zeros((deg + 1, 3))
    P[0], P[1], P[-2], P[-1] = Q[0], Q[0] + D[0], Q[-1] - D[1], Q[-1]
    if deg > 3:
        P[2:-2] = np.linalg.lstsq(B[:, 2:-2], Q - B[:, [0, 1, -2, -1]] @ P[[0, 1, -2, -1]], rcond=None)[0]
    return P, float(np.linalg.norm(B @ P - Q, axis=1).max())


def multi_blend_two(sc, masters, tol=None):
    """masters: the two sides ((SurfT, edge) or multiblend_n.Side). Returns the four patches (SurfT) and the two star points.
    tol: the degree goes up (at most 9) until the patches' borders are within it of the sides."""
    masters = [Side.of(x) for x in masters]
    if len(masters) != 2:
        raise ValueError("two sides are needed")
    order = loop_order([x.curve for x in masters])
    # both run from the hole's corner P to its corner Q
    run = [turned(masters[j].curve) if rev != bool(i) else masters[j].curve for i, (j, rev) in enumerate(order)]
    masters = [masters[j] for j, _rev in order]
    lo = [float(c[1][c[0]]) for c in run]
    size = [float(c[1][-c[0] - 1]) - a for c, a in zip(run, lo)]
    at = lambda i, t, k=0: np.array(sc.curve_eval(run[i], lo[i] + size[i] * t, k)[k], dtype=np.float64) * size[i] ** k
    chord = [at(i, 1.0) - at(i, 0.0) for i in (0, 1)]
    short = min(float(np.linalg.norm(c)) for c in chord)
    if short <= 0.0 or float(chord[0] @ chord[1]) <= 0.0:
        raise ValueError("two sides: both must run from one corner of the hole to the other")
    both = np.array([at(i, t) for i in (0, 1) for t in np.linspace(0, 1, 9)])
    if max(float(np.linalg.norm(at(0, t) - at(1, t))) for t in np.linspace(0.1, 0.9, 9)) < 1e-6 * short:
        raise ValueError("the two sides lie on each other: there is no hole")
    plane = np.linalg.svd(both - both.mean(axis=0))[2][2]

    ends = []                                           # T at P and at Q (there the other side is run back), per side
    for i in (0, 1):
        ends.append([np.linalg.lstsq(side_frame(sc, masters[i], at(i, float(e)), plane), s * at(1 - i, float(e), 1) / 3.0,
                                     rcond=None)[0] for e, s in ((0, 1.0), (1, -1.0))])

    third = (1.0 / 3.0, 2.0 / 3.0)
    # T across the side at Q over the one at P, per side (held where a corner has hardly any angle)
    ratio = [min(max(float(b[0] / a[0]), 1.0 / MOST), MOST) if a[0] * b[0] > 0.0 else 1.0 for a, b in ends]
    grow = [np.mean([(3.0 + r) / 4.0 for r in ratio]), np.mean([(3.0 + 1.0 / r) / 4.0 for r in ratio])]
    cuts = []                                           # per side: (across, along) at the two cuts
    for a, b in ends:
        cuts.append([np.array([ACROSS * (w * a[0] + (1.0 - w) * b[0]),
                               ALONG * ((1.0 - t) ** 2 * grow[0] * a[1] + t * t * grow[1] * b[1])])
                     for t, w in zip(third, (0.75, 0.25))])

    def into(i, t):
        """The tangent with which the patches leave side i at t (1/3 .. 2/3)."""
        return side_frame(sc, masters[i], at(i, t), plane) @ ((2.0 - 3.0 * t) * cuts[i][0] + (3.0 * t - 1.0) * cuts[i][1])
    M = np.array([[at(i, t) for t in third] for i in (0, 1)])                    # side, cut
    I = np.array([[into(i, t) for t in third] for i in (0, 1)])
    h = 1e-4
    turn = np.array([[(into(i, t + h) - into(i, t - h)) / (2.0 * h) / 3.0 for t in third] for i in (0, 1)])   # over a third
    bend = sum(at(i, t, 2) for i in (0, 1) for t in third) / 9.0
    # the star points: their difference because the seam between them is quadratic, their sum by its bend
    h2 = 0.02
    curl = sum(into(i, t + h2) + into(i, t - h2) - 2.0 * into(i, t) for i in (0, 1) for t in third) / (3.0 * h2) ** 2
    c = bend / 24.0 + curl / 36.0 - I.sum(axis=(0, 1)) / 18.0
    total = (2.0 * M + I).sum(axis=(0, 1)) / 4.0 - c / 2.0
    apart = (2.0 * (M[:, 1] - M[:, 0]).sum(axis=0) + (I[:, 1] - I[:, 0]).sum(axis=0)) / 6.0
    S = np.array([(total - apart) / 2.0, (total + apart) / 2.0])
    out = 2.0 * (M - S[None]) + I                                                # side, star: the seams' tangents there
    mid = -out.sum(axis=0)                                                       # the seam to the other star point
    bow = 2.0 * (M - S[None] - out)                                              # second derivatives
    mm = 2.0 * (S[1] - S[0] - mid[0])
    res = []
    corner = np.array([[at(i, e) for i in (0, 1)] for e in (0.0, 1.0)]).mean(axis=1)
    star_twist = (-3.0 * mid - bow.sum(axis=0) + mm) / 2.0
    for q in (0, 1):                                    # the corner patches: from the star point, u to side 0, v to side 1
        e, s = float(q), (1.0 if q == 0 else -1.0)
        T = [s * at(i, e, 1) / 3.0 for i in (0, 1)]     # from the corner along the two sides
        W = []
        for i in (0, 1):                                # how the other side's tangent is carried along side i by its surroundings
            x = np.linalg.lstsq(side_frame(sc, masters[i], at(i, e), plane), T[1 - i], rcond=None)[0]
            f = lambda t: side_frame(sc, masters[i], at(i, t), plane) @ x
            W.append((4.0 * f(abs(e - h)) - f(abs(e - 2.0 * h)) - 3.0 * f(e)) / (2.0 * h) / 3.0)
        less = [(5.0 - (r if q == 0 else 1.0 / r)) / 4.0 for r in ratio]
        twist = (sum(W) - less[0] * T[1] - less[1] * T[0]) / 2.0
        G = np.zeros((4, 4, 3))
        G[0, 0], G[3, 0], G[0, 3], G[3, 3] = S[q], M[0][q], M[1][q], corner[q]
        G[1, 0], G[2, 0] = S[q] + out[0][q] / 3.0, M[0][q] + I[0][q] / 3.0
        G[0, 1], G[0, 2] = S[q] + out[1][q] / 3.0, M[1][q] + I[1][q] / 3.0
        G[3, 1], G[3, 2] = M[0][q] - s * at(0, third[q], 1) / 9.0, corner[q] + T[0] / 3.0
        G[1, 3], G[2, 3] = M[1][q] - s * at(1, third[q], 1) / 9.0, corner[q] + T[1] / 3.0
        G[1, 1] = G[1, 0] + G[0, 1] - G[0, 0] + star_twist[q] / 9.0
        G[2, 1] = G[2, 0] + G[3, 1] - G[3, 0] + (I[0][q] - s * turn[0][q]) / 9.0
        G[1, 2] = G[0, 2] + G[1, 3] - G[0, 3] + (I[1][q] - s * turn[1][q]) / 9.0
        G[2, 2] = G[2, 3] + G[3, 2] - G[3, 3] + twist / 9.0
        res.append((G, ((0, third[q], e), (1, third[q], e))))
    for i in (1, 0):                                    # the middle patches: u from the star points to side i
        a, b = (0, 1) if i == 1 else (1, 0)             # v from star point a to b
        s = 1.0 if i == 1 else -1.0
        G = np.zeros((4, 4, 3))
        m = [mid[a], mid[b]]
        G[0] = S[a], S[a] + m[0] / 3.0, S[b] + m[1] / 3.0, S[b]
        G[3] = M[i][a], M[i][a] + s * at(i, third[a], 1) / 9.0, M[i][b] - s * at(i, third[b], 1) / 9.0, M[i][b]
        for j, x in ((0, a), (3, b)):
            G[1, j], G[2, j] = S[x] + out[i][x] / 3.0, M[i][x] + I[i][x] / 3.0
        for j, x, d in ((0, a, 1), (3, b, -1)):
            G[1, j + d] = G[0, j + d] + G[1, j] - G[0, j] + (-star_twist[x] + out[i][x] - bow[i][x]) / 9.0
            G[2, j + d] = G[3, j + d] + G[2, j] - G[3, j] + d * s * turn[i][x] / 9.0
        res.append((G, ((i, third[a], third[b]),)))
    deg = 3
    while True:                                         # the borders: exact, or in the degree they need
        parts = [[_piece(sc, run[i], lo[i] + size[i] * a, lo[i] + size[i] * b, deg) for i, a, b in on] for _G, on in res]
        if deg == MAX_DEG or not tol or max(d for row in parts for _P, d in row) <= tol:
            break
        deg += 1
    kn = [0.0] * (deg + 1) + [1.0] * (deg + 1)
    made = []
    w = np.arange(deg + 1)[:, None, None] / deg
    for (G, on), row in zip(res, parts):
        G = elevate(elevate(G, deg).transpose(1, 0, 2), deg).transpose(1, 0, 2)
        du = row[0][0] - G[deg]                         # what the border differs by, less and less away from it
        dv = row[1][0] - G[:, deg] if len(row) == 2 else np.zeros_like(du)
        G = G + w * du[None] + w.transpose(1, 0, 2) * dv[:, None] - w * w.transpose(1, 0, 2) * du[deg]
        made.append((deg, deg, kn, kn, deg + 1, deg + 1, [tuple(map(float, p)) for p in G.reshape(-1, 3)], None))
    return made, [tuple(map(float, p)) for p in S]


# the seams of the four patches: (patch, its row at the seam), (the patch on the other side, its row), the second row run back or not. Rows:
# "u0" = the CVs [0, :], "v0" = [:, 0], "v1" = [:, -1]
SEAMS = ((0, "v0", 3, "v1", False), (0, "u0", 2, "v0", False), (1, "v0", 3, "v0", False), (1, "u0", 2, "v1", False), (2, "u0", 3, "u0", True))
# how much the curvature along the sides, even patches and staying near the start's layout along the surface count, and how far from the hole's
# corners (share of the outer third) the curvature fades out: chosen for no folds and the least distance to Alias' curved lens
W_CURVE, W_FAIR, W_LAY, CORNER_WIDTH = 5.0, 5.0, 10.0, 1.0
G2_DEG = 4                       # Alias' degree with Edge Continuity G2


def curved(sc, masters, patches):
    """Edge Continuity G2 (_curved); in a very thin hole the patches are kept nearer to the start's when they would fold else."""
    from .filletcheck import turns_back
    for near in (1.0, 5.0, 25.0, 125.0):
        made = _curved(sc, masters, patches, near)
        if not any(turns_back(P, sc) for P in made):
            break
    return made


def _curved(sc, masters, patches, near=1.0, deg=G2_DEG, rounds=25, samples=17):
    """Edge Continuity G2: the four patches of multi_blend_two with the curvature of the surroundings along the sides too, degree 4 as
    Alias' (or the patches' own, when that is higher). Their borders, the star points and the ends of the seams stay; the inner CVs are solved for:
    tangent plane and curvature square to the side along the sides (both faded out toward the hole's corners, where the
    surroundings may contradict each other), a common tangent plane along the seams, small third differences and as little sliding along the
    surface as that leaves (near: how much more the last counts). Surfcore's own way: how Alias finds its inner CVs is not known (alias_check/MULTI_BLEND_2027.md)."""
    from .multiblend import normal_curvature
    masters = [Side.of(x) for x in masters]
    deg = max(deg, patches[0][0])
    N = deg + 1
    Ps = [elevate(elevate(np.array(P[6], dtype=np.float64).reshape(P[4], P[5], 3), deg).transpose(1, 0, 2), deg).transpose(1, 0, 2)
          for P in patches]
    allp = np.concatenate([G.reshape(-1, 3) for G in Ps])
    o, size = allp.mean(axis=0), float(np.linalg.norm(np.ptp(allp, axis=0))) or 1.0
    Ps = [(G - o) / size for G in Ps]
    ids = np.arange(4 * N * N).reshape(4, N, N)
    row = lambda i, e: ids[i, 0] if e == "u0" else ids[i, :, 0 if e == "v0" else -1]
    for a, ea, b, eb, back in SEAMS:                    # a seam's CVs belong to both patches
        for x, y in zip(row(a, ea).copy(), row(b, eb)[::-1 if back else 1].copy()):
            ids[ids == max(x, y)] = min(x, y)
    held = set(ids[:, -1].ravel()) | set(ids[:2, :, -1].ravel()) | set(ids[:, 0, 0].ravel())
    names = sorted(set(ids.ravel()) - held)
    count = len(names)
    ids = np.vectorize({x: names.index(x) if x not in held else -1 for x in set(ids.ravel())}.get)(ids)
    X = np.zeros((count, 3))
    for i in range(4):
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

    def across(i, e, t, back=False):
        """The patch's five derivatives at t of its row e; the curve run back: S_e and S_ec change sign."""
        t = 1.0 - t if back else t
        W = _ders(deg, *((0.0, t) if e == "u0" else (1.0, t) if e == "u1" else (t, 0.0 if e == "v0" else 1.0)))
        sign = (-1.0, 1.0, 1.0, -1.0, 1.0) if back else (1.0,) * 5
        return [(i, s * W[q]) for s, q in zip(sign, along_v if e[0] == "u" else along_u)]

    def outward(vecs, e):
        """S_c turned so that it points at the curve from inside the patch."""
        return vecs if e.endswith("1") else [(i, -W if m in (1, 3) else W) for m, (i, W) in enumerate(vecs)]
    ts = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, samples))
    parts = []
    Ls, Cs = functional([outward(across(a, ea, t), ea) + outward(across(b, eb, t, back), eb) for a, ea, b, eb, back in SEAMS for t in ts])
    parts.append((Ls, Cs, lambda D: _seam_residuals(D, False)))
    rows, nr, kr, fr = [], [], [], []
    for i, e in ((0, "u1"), (0, "v1"), (1, "u1"), (1, "v1"), (2, "u1"), (3, "u1")):
        around = masters[{(0, "u1"): 0, (1, "u1"): 0, (3, "u1"): 0}.get((i, e), 1)]
        if not around.on:                                # a free curve: only met
            continue
        turn = np.zeros(3)
        if i < 2:                                        # the hole's corner: the patch's normal there is the one of its two border curves
            corner = np.cross(Ps[i][-2, -1] - Ps[i][-1, -1], Ps[i][-1, -2] - Ps[i][-1, -1])
            corner /= np.linalg.norm(corner) or 1.0
            S, u, v = around.foot(sc, Ps[i][-1, -1] * size + o)
            m = np.array(sc.surface_eval(S, [(u, v)])[1][0], dtype=np.float64)
            turn = (corner if float(corner @ m) >= 0 else -corner) - m
            if float(np.linalg.norm(turn)) > 0.2:        # (a real edge there: left alone)
                turn = np.zeros(3)
        for t in ts:
            vecs = across(i, e, t)
            at = lambda k: np.tensordot(vecs_w[k], Ps[i], axes=([0, 1], [0, 1]))
            vecs_w = [W for _i, W in vecs]
            spot = _ders(deg, *((1.0, t) if e == "u1" else (t, 1.0)))[0, 0]
            S, u, v = around.foot(sc, np.tensordot(spot, Ps[i], axes=([0, 1], [0, 1])) * size + o)
            m = np.array(sc.surface_eval(S, [(u, v)])[1][0], dtype=np.float64)
            m = m + (t ** CORNER_FADE if i < 2 else 0.0) * turn
            m /= np.linalg.norm(m)
            d = np.cross(m, at(0))
            rows.append(vecs)
            nr.append(m)
            kr.append(normal_curvature(sc, S, (u, v), d / (np.linalg.norm(d) or 1.0))[0] * size)
            fr.append(min(1.0, (1.0 - t) / CORNER_WIDTH) if i < 2 else 1.0)
    if rows:
        nr, kr, fr = np.array(nr), np.array(kr), np.array(fr)
        parts.append((*functional(rows), lambda D: _rim_residuals(D, nr, kr, fr, True) * np.array([1.0, W_CURVE])))
    rows = []
    for i in range(4):                                   # third differences: no pull toward flat
        for a in range(N):
            for b in range(N):
                for da, db in ((1, 0), (0, 1)):
                    if a + 3 * da <= deg and b + 3 * db <= deg:
                        W = np.zeros((N, N))
                        for q, c in enumerate((-1.0, 3.0, -3.0, 1.0)):
                            W[a + q * da, b + q * db] = c
                        rows.append([(i, W_FAIR * W)])
    Lf, Cf = functional(rows)
    Lf, Cf = Lf[:, 0], Cf[:, 0]
    X0, nk = X.copy(), np.zeros((count, 3))
    for i in range(4):
        for a in range(N):
            for b in range(N):
                if ids[i, a, b] >= 0:
                    m = _normal(_ders(deg, a / deg, b / deg), Ps[i])
                    nk[ids[i, a, b]] += m if float(m @ nk[ids[i, a, b]]) >= 0 else -m
    nk /= np.maximum(np.linalg.norm(nk, axis=1), 1e-300)[:, None]
    tie = (near * W_LAY) ** 2 * (np.eye(3)[None] - nk[:, :, None] * nk[:, None, :])
    where = 3 * np.arange(count)[:, None] + np.arange(3)

    def cost(X):
        return sum(float(np.sum(fun(np.einsum('qmk,kc->qmc', L, X) + C) ** 2)) for L, C, fun in parts) \
            + float(np.sum((Lf @ X + Cf) ** 2)) + float(np.einsum('kc,kcd,kd->', X - X0, tie, X - X0))
    now, lam = cost(X), 1e-4
    for _r in range(rounds):
        H, g = np.zeros((3 * count, 3 * count)), np.zeros(3 * count)
        for c in range(3):
            H[c::3, c::3] += Lf.T @ Lf
        H[where[:, :, None], where[:, None, :]] += tie
        g += (Lf.T @ (Lf @ X + Cf) + np.einsum('kcd,kd->kc', tie, X - X0)).reshape(-1)
        for L, C, fun in parts:
            r, J = _jacobian(fun, np.einsum('qmk,kc->qmc', L, X) + C)
            J = np.einsum('qrmc,qmk->qrkc', J, L).reshape(-1, 3 * count)
            H += J.T @ J
            g += J.T @ r.reshape(-1)
        dg = np.diag(H)
        for _try in range(12):
            new = X + np.linalg.solve(H + lam * np.diag(dg + 1e-6 * dg.max()), -g).reshape(count, 3)
            c = cost(new)
            if np.isfinite(c) and c < now:
                break
            lam *= 10.0
        else:
            break
        gain, now, X, lam = (now - c) / max(now, 1e-300), c, new, max(lam * 0.1, 1e-12)
        if gain < 1e-4:
            break
    kn, made = [0.0] * N + [1.0] * N, []
    for i in range(4):
        G = Ps[i].copy()
        G[ids[i] >= 0] = X[ids[i][ids[i] >= 0]]
        made.append((deg, deg, kn, kn, N, N, [tuple(map(float, p)) for p in (G * size + o).reshape(-1, 3)], None))
    return made


def rim_angle(sc, masters, patches, n=13):
    """The largest angle (degrees) between the patches and the surroundings along the sides."""
    masters, worst = [Side.of(x) for x in masters], 0.0
    for k, P in enumerate(patches):
        for uv in [(1.0, t) for t in np.linspace(0.0, 1.0, n)] + ([(t, 1.0) for t in np.linspace(0.0, 1.0, n)] if k < 2 else []):
            (p,), (m,) = sc.surface_eval(P, [(float(uv[0]), float(uv[1]))])
            near = [(float(np.linalg.norm(np.subtract(sc.surface_eval(a[0], [a[1:]])[0][0], p))), a)
                    for a in (x.foot(sc, p) for x in masters) if a]
            on = min(near, key=lambda x: x[0], default=None)
            if on and not any(not x.on and float(np.linalg.norm(np.subtract(sc.curve_closest(x.curve, tuple(p))[1], p))) < on[0]
                              for x in masters):
                c = abs(float(np.dot(m, sc.surface_eval(on[1][0], [on[1][1:]])[1][0])))
                worst = max(worst, float(np.degrees(np.arccos(min(1.0, c)))))
    return worst
