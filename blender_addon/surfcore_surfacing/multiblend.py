# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi Blend (Alias Surfaces palette), four-sided: the surface that fills a hole bounded by four
surface edges, tangent (G1) to all four surfaces.

Method: the Square surface through the four edge curves is the start. Its boundary CVs stay; all
inner CVs are solved at once by least squares so that along every side the cross-boundary
derivative lies in the neighbour's tangent plane (a linear condition: n . dS/dcross = 0 at sample
points), while the rest of the net stays close to the Square surface and fair. Aligning the sides
one after another (the first attempt) fails because each alignment moves CVs of the neighbouring
sides; the joint solve does not. Spans are added (uniformly, both directions) until the tangent
angle along the sides is within the tolerance (Alias: 0.1 degree), away from the corners: where
the four surfaces themselves are not tangent to each other at a corner, no surface can be G1 there.
"""

import numpy as np

EDGES = ("U0", "U1", "V0", "V1")


def basis(knots, p, t):
    """All B-spline basis function values of degree p at t (clamped knot vector)."""
    k = np.asarray(knots, dtype=np.float64)
    n = len(k) - p - 1
    t = min(max(t, k[p]), k[n])
    N = np.zeros(len(k) - 1)
    for i in range(len(k) - 1):
        if k[i] <= t < k[i + 1]:
            N[i] = 1.0
    if t >= k[n]:                      # the end of the domain belongs to the last non-empty span
        i = max(i for i in range(len(k) - 1) if k[i] < k[i + 1])
        N[:] = 0.0
        N[i] = 1.0
    for d in range(1, p + 1):
        M = np.zeros(len(k) - 1 - d)
        for i in range(len(M)):
            a = 0.0 if k[i + d] == k[i] else (t - k[i]) / (k[i + d] - k[i]) * N[i]
            b = 0.0 if k[i + d + 1] == k[i + 1] else (k[i + d + 1] - t) / (k[i + d + 1] - k[i + 1]) * N[i + 1]
            M[i] = a + b
        N = M
    return N[:n]


def _edge_samples(sc, S, e, n):
    from .edges import edge_curve
    return _curve_samples(sc, edge_curve(S, e), n)


def _curve_samples(sc, c, n):
    d, k = c[0], c[1]
    return np.array([sc.curve_eval(c, float(t), 0)[0] for t in np.linspace(k[d], k[-d - 1], n)])


def _sides(masters):
    """The surroundings as multiblend_n.Side: such sides, or (SurfT, edge) (edge None: only the surface matters)."""
    from .multiblend_n import Side
    return [Side.of(x) for x in masters]


def match_sides(sc, Q, masters):
    """For each of the masters (multiblend_n.Side) the edge of Q lying on it."""
    out = []
    used = set()
    for side in _sides(masters):
        mp = _curve_samples(sc, side.curve, 9)
        cand = [e for e in EDGES if e not in used]
        best = min(cand, key=lambda e: max(np.min(np.linalg.norm(_edge_samples(sc, Q, e, 33) - p, axis=1)) for p in mp))
        used.add(best)
        out.append(best)
    return out


def _refined(sc, Q, spans):
    """Q with knots inserted so that each direction has at least `spans` uniform spans."""
    for d, (deg, kn) in (("u", (Q[0], Q[2])), ("v", (Q[1], Q[3]))):
        a, b = kn[deg], kn[-deg - 1]
        for s in range(1, spans):
            t = a + (b - a) * s / spans
            have = Q[2] if d == "u" else Q[3]
            if min(abs(t - x) for x in have) > 1e-9 * (b - a):
                Q = sc.surface_insert_knot(Q, d, t)
    return Q


def _solve(sc, Q, masters, sides, w_g1=1e2, w_keep=1.0, w_fair=0.1, fade=0.1):
    du, dv, ku, kv, nu, nv, pts, w = Q
    P0 = np.array(pts, dtype=np.float64).reshape(nu, nv, 3)
    fixed = np.zeros((nu, nv), bool)
    fixed[0, :] = fixed[-1, :] = fixed[:, 0] = fixed[:, -1] = True
    free = np.argwhere(~fixed)
    nf = len(free)
    if nf == 0:
        return Q
    idx = -np.ones((nu, nv), int)
    for m, (i, j) in enumerate(free):
        idx[i, j] = m
    A, b = [], []

    def add(coeffs, wgt):
        row = np.zeros(3 * nf)
        c0 = 0.0
        for (i, j), vec in coeffs:
            if fixed[i, j]:
                c0 += vec @ P0[i, j]
            else:
                row[3 * idx[i, j]:3 * idx[i, j] + 3] += vec
        A.append(row * wgt)
        b.append(-c0 * wgt)

    spans = max(len(set(ku)) - 1, len(set(kv)) - 1)
    samples = 12 * spans + 30
    for side, e in zip(_sides(masters), sides):
        if not side.on:                     # a free curve: only met
            continue
        along_u = e in ("V0", "V1")
        kn, p = (ku, du) if along_u else (kv, dv)
        if along_u:
            r0, r1 = (0, 1) if e == "V0" else (nv - 1, nv - 2)

            def cp(a, r):
                return (a, r)
        else:
            r0, r1 = (0, 1) if e == "U0" else (nu - 1, nu - 2)

            def cp(a, r):
                return (r, a)
        for t in np.linspace(kn[p], kn[-p - 1], samples):
            N = basis(kn, p, t)
            pb = sum(N[a] * P0[cp(a, r0)] for a in range(len(N)) if N[a])
            Sm, uu, vv = side.foot(sc, pb)
            nrm = np.array(sc.surface_eval(Sm, [(uu, vv)])[1][0])
            tt = (t - kn[p]) / (kn[-p - 1] - kn[p])
            f = min(1.0, min(tt, 1.0 - tt) / fade) if fade > 0 else 1.0
            coeffs = []
            for a in range(len(N)):
                if N[a]:
                    coeffs.append((cp(a, r1), N[a] * nrm))
                    coeffs.append((cp(a, r0), -N[a] * nrm))
            add(coeffs, w_g1 * f)
    for (i, j) in free:                     # stay near the Square surface
        for c in range(3):
            row = np.zeros(3 * nf)
            row[3 * idx[i, j] + c] = w_keep
            A.append(row)
            b.append(w_keep * P0[i, j, c])
    eye = np.eye(3)
    for i in range(nu):                     # fair: small second differences of the net
        for j in range(nv):
            for di, dj in ((1, 0), (0, 1)):
                if not (0 < i < nu - 1 if di else 0 < j < nv - 1):
                    continue
                nb = [((i - di, j - dj), 1.0), ((i, j), -2.0), ((i + di, j + dj), 1.0)]
                if all(fixed[q] for q, _ in nb):
                    continue
                for c in range(3):
                    add([(q, s * eye[c]) for q, s in nb], w_fair)
    X = np.linalg.lstsq(np.array(A), np.array(b), rcond=None)[0].reshape(nf, 3)
    P = P0.copy()
    for m, (i, j) in enumerate(free):
        P[i, j] = X[m]
    return (du, dv, list(ku), list(kv), nu, nv, [tuple(map(float, q)) for q in P.reshape(-1, 3)], w)


def _bending(D):
    """(first and second derivatives, unit normal) of a surface at a point from its derivatives D, for `_bend`."""
    (Su, Sv), second = np.array((D[1][0], D[0][1])), np.array((D[2][0], D[1][1], D[0][2]))
    n = np.array((Su[1] * Sv[2] - Su[2] * Sv[1], Su[2] * Sv[0] - Su[0] * Sv[2], Su[0] * Sv[1] - Su[1] * Sv[0]))
    n /= max(np.linalg.norm(n), 1e-300)
    return np.array((Su, Sv)), second @ n, n


def _bend(b, d):
    """Normal curvature in the direction d (3D, projected on the tangent plane)."""
    T, second, _n = b
    x, y = np.linalg.lstsq(T.T, np.asarray(d, dtype=np.float64), rcond=None)[0]
    w = x * T[0] + y * T[1]
    return float(x * x * second[0] + 2 * x * y * second[1] + y * y * second[2]) / max(float(w @ w), 1e-300)


def normal_curvature(sc, S, uv, d):
    """Normal curvature of S at (u, v) in the tangent direction d (3D, projected on the tangent plane), and the normal."""
    b = _bending(sc.surface_derivs(S, float(uv[0]), float(uv[1]), 2))
    return _bend(b, d), b[2]


def _cross_rows(e, ku, kv, du, dv, nu, nv):
    """For side e: (along knots, along degree, cross knots seen from the side, cross degree, rows r0 r1 r2,
    cv index function)."""
    along_u = e in ("V0", "V1")
    kn, p = (ku, du) if along_u else (kv, dv)
    kc, q, n = (kv, dv, nv) if along_u else (ku, du, nu)
    start = e in ("U0", "V0")
    rows = (0, 1, 2) if start else (n - 1, n - 2, n - 3)
    if not start:
        kc = [kc[0] + kc[-1] - x for x in reversed(kc)]
    cp = (lambda a, r: (a, r)) if along_u else (lambda a, r: (r, a))
    return list(kn), p, [float(x) for x in kc], q, rows, cp


def _solve_g2(sc, Q, masters, sides, w_g1=1e4, w_g2=1e2, w_keep=1.0, w_fair=0.01, fade=0.1, passes=2):
    """G1 and G2 together (Alias' Curvature continuity): all inner CVs free; along each side the next row
    keeps the tangent plane (n . (P1 - P0) = 0) and the third row makes the normal curvature across the side
    equal the master's in that direction: n . S_ww = k_M(S_w) |S_w|^2, linear once |S_w| and k_M are taken
    from the previous pass. Corners, where two sides' rows meet, are faded out (fade)."""
    du, dv, ku, kv, nu, nv, pts, w = Q
    if min(du, dv) < 2:
        return Q
    fixed = np.zeros((nu, nv), bool)
    fixed[0, :] = fixed[-1, :] = fixed[:, 0] = fixed[:, -1] = True
    nf = int((~fixed).sum())
    if nf == 0:
        return Q
    spans = max(len(set(ku)) - 1, len(set(kv)) - 1)
    samples = 12 * spans + 30
    P0 = np.array(pts, dtype=np.float64).reshape(nu, nv, 3)
    # Every row is a scalar row over the CVs times the master's normal, n . sum(C[a] P[a]), or the same for x, y and z
    # (near the start, fair). So the normal equations are summed from such rows, inverted once (only the curvatures change
    # between the passes) and the rounding is taken out with the rows themselves. The sides only reach the CVs next to them:
    # the others, with the same equations in x, y and z, are eliminated first (Blender's numpy has no fast matrix products).
    still = P0.reshape(-1, 3) * fixed.reshape(-1, 1)
    feet, rows, sets = [], [], []
    for side, e in zip(_sides(masters), sides):
        if not side.on:
            continue
        kn, p, U, q, (r0, r1, r2), cp = _cross_rows(e, ku, kv, du, dv, nu, nv)
        c1 = q / (U[q + 1] - U[1])
        c2 = q * (q - 1) / (U[q + 1] - U[2])
        e1, e2 = 1.0 / (U[q + 1] - U[1]), 1.0 / (U[q + 2] - U[2])
        g = e1 / e2
        line = [np.array([np.ravel_multi_index(cp(a, r), (nu, nv)) for a in range(nu if e in ("V0", "V1") else nv)])
                for r in (r0, r1, r2)]
        for t in np.linspace(kn[p], kn[-p - 1], samples):
            N = basis(kn, p, t)
            Sm, uu, vv = side.foot(sc, N @ P0.reshape(-1, 3)[line[0]])
            tt = (t - kn[p]) / (kn[-p - 1] - kn[p])
            f = min(1.0, min(tt, 1.0 - tt) / fade) if fade > 0 else 1.0
            first, g1, g2 = np.zeros((3, nu * nv))
            first[line[0]] -= c1 * N            # S_w
            first[line[1]] += c1 * N
            g1[line[0]] -= N                    # G1: n . (X1 - X0) = 0
            g1[line[1]] += N
            g2[line[0]] += g * N                # G2 (divided by c2 e2): n . X2 - (1 + g) n . X1 + g n . X0 = k |Sw|^2 / (c2 e2)
            g2[line[1]] -= (1.0 + g) * N
            g2[line[2]] += N
            feet.append((sc.surface_derivs(Sm, float(uu), float(vv), 2), first, 1.0 / (c2 * e2), w_g2 * f))
            rows += [w_g1 * f * g1, w_g2 * f * g2]
        sets.append(len(rows))
    fair = []
    for i in range(nu):                         # fair: small second differences of the net
        for j in range(nv):
            for di, dj in ((1, 0), (0, 1)):
                if not (0 < i < nu - 1 if di else 0 < j < nv - 1):
                    continue
                nb = [((i - di, j - dj), 1.0), ((i, j), -2.0), ((i + di, j + dj), 1.0)]
                if not all(fixed[x] for x, _ in nb):
                    row = np.zeros((nu, nv))
                    for x, sgn in nb:
                        row[x] = sgn * w_fair
                    fair.append(row.reshape(-1))
    here = ~fixed.reshape(-1)                   # (the free CVs, in the order of the net)
    fair = np.array(fair).reshape(-1, nu * nv)
    E = np.concatenate([w_keep * np.eye(nf), fair[:, here]])                                   # the same in x, y, z
    h = np.concatenate([w_keep * P0.reshape(-1, 3)[here], -fair @ still])
    K, near = E.T @ E, np.zeros(nf, bool)
    if rows:
        bend = [_bending(D) for D, *_ in feet]
        nrm = np.repeat([x[2] for x in bend], 2, axis=0)
        first, size, wgt = (np.array([x[c] for x in feet]) for c in (1, 2, 3))
        rows = np.array(rows)
        C = rows[:, here]
        c0 = np.einsum("ij,ij->i", nrm, rows @ still)
        near = C.any(axis=0)
    far, no = ~near, int(near.sum())
    Kf = np.linalg.inv(K[np.ix_(far, far)])
    back = Kf @ K[np.ix_(far, near)]
    G = np.kron(np.eye(3), K[np.ix_(near, near)] - K[np.ix_(near, far)] @ back).reshape(3, no, 3, no)
    for m0, m1 in zip([0] + sets, sets):
        on = np.flatnonzero(C[m0:m1].any(axis=0))
        D, m, to = C[m0:m1, on], nrm[m0:m1], np.cumsum(near)[on] - 1
        for c in range(3):
            for d in range(3):
                G[c, to[:, None], d, to] += (D * (m[:, c] * m[:, d])[:, None]).T @ D
    inv = np.linalg.inv(G.reshape(3 * no, 3 * no))

    def solved(r):
        x, y = np.zeros((nf, 3)), Kf @ r[far]
        x[near] = (inv @ (r[near] - K[np.ix_(near, far)] @ y).T.reshape(-1)).reshape(3, no).T
        x[far] = y - back @ x[near]
        return x
    Pk = P0.copy()
    for _pass in range(passes):
        if len(rows):
            Sw = first @ Pk.reshape(-1, 3)
            r = -c0
            r[1::2] += wgt * size * [_bend(b, x) * float(x @ x) for b, x in zip(bend, Sw)]
        X = np.zeros((nf, 3))
        for _ in range(4):
            res = E.T @ (h - E @ X)
            if len(rows):
                res += C.T @ ((r - np.einsum("ij,ij->i", nrm, C @ X))[:, None] * nrm)
            X += solved(res)
        Pk = P0.copy()
        Pk.reshape(-1, 3)[here] = X
    return (du, dv, list(ku), list(kv), nu, nv, [tuple(map(float, x)) for x in Pk.reshape(-1, 3)], w)


def side_curvatures(sc, F, masters, sides, n=41, skip=0.1):
    """Largest normal-curvature difference across each side (away from the corners), relative to the
    largest curvature found on either side of any edge (a flat master is judged against the others)."""
    du, dv, ku, kv = F[:4]
    pairs = []
    for side, e in zip(_sides(masters), sides):
        if not side.on:
            pairs.append([(0.0, 0.0)])
            continue
        row = []
        for t in np.linspace(skip, 1.0 - skip, n):
            if e in ("V0", "V1"):
                uv = (ku[du] + (ku[-du - 1] - ku[du]) * t, kv[dv] if e == "V0" else kv[-dv - 1])
                D = sc.surface_derivs(F, uv[0], uv[1], 1)[0][1]
            else:
                uv = (ku[du] if e == "U0" else ku[-du - 1], kv[dv] + (kv[-dv - 1] - kv[dv]) * t)
                D = sc.surface_derivs(F, uv[0], uv[1], 1)[1][0]
            kS, nS = normal_curvature(sc, F, uv, D)
            p = sc.surface_eval(F, [uv])[0][0]
            Sm, uu, vv = side.foot(sc, p)
            kM, nM = normal_curvature(sc, Sm, (uu, vv), D)
            row.append((kS, -kM if float(np.dot(nS, nM)) < 0 else kM))
        pairs.append(row)
    kref = max([abs(x) for row in pairs for pr in row for x in pr] + [1e-300])
    return [max(abs(a - b) / max(abs(a), abs(b), kref) for a, b in row) for row in pairs]


def side_angles(sc, F, masters, sides, n=41, skip=0.03):
    """Largest tangent-plane angle (degrees) along each side, away from the corners (skip), and at
    the corners themselves."""
    du, dv, ku, kv = F[0], F[1], F[2], F[3]
    out, corner = [], 0.0
    for side, e in zip(_sides(masters), sides):
        if not side.on:
            out.append(0.0)
            continue
        worst = 0.0
        for t in np.linspace(0.0, 1.0, n):
            if e in ("V0", "V1"):
                uv = (ku[du] + (ku[-du - 1] - ku[du]) * t, kv[dv] if e == "V0" else kv[-dv - 1])
            else:
                uv = (ku[du] if e == "U0" else ku[-du - 1], kv[dv] + (kv[-dv - 1] - kv[dv]) * t)
            p, nf = sc.surface_eval(F, [uv])
            Sm, uu, vv = side.foot(sc, p[0])
            nm = sc.surface_eval(Sm, [(uu, vv)])[1][0]
            ang = float(np.degrees(np.arccos(min(1.0, abs(float(np.dot(nf[0], nm)))))))
            if skip <= t <= 1.0 - skip:
                worst = max(worst, ang)
            else:
                corner = max(corner, ang)
        out.append(worst)
    return out, corner


G2_TOL = 0.05                   # Edge Continuity G2: curvature difference relative to the largest met


LEAST_DEG = 5                  # Single Surface: Alias 2027.1's degree (the U / V Degree options are least values)


def one_span(sc, masters, degree=(3, 3), continuity="G1"):
    """Single Surface as Alias 2027.1 builds it (alias_check/MULTI_BLEND_2027.md): one span, degree 5 (or more when asked
    for, `degree`: in u and v), its borders the sides exactly. Across a side it leaves along the mean of the neighbouring sides' tangents at the
    side's two ends, written in the surrounding surface's own directions and running evenly from one end to the other
    (measured); Edge Continuity G2: with the surroundings' curvature in that direction. The rest, which Alias' rule is not known
    for: as even as possible (0.05 mm from Alias' surface on the measured part, 600 mm wide). None when a side has more spans or is rational."""
    from .multiblend_n import ends, loop_order, side_frame, turned
    masters = _sides(masters)
    order = loop_order([x.curve for x in masters])
    around = [masters[j] for j, _rev in order]
    run = [turned(masters[j].curve) if rev else masters[j].curve for j, rev in order]
    m = [max(LEAST_DEG, degree[a], run[a][0], run[a + 2][0]) for a in (0, 1)]         # u runs along side 0, v along side 1
    if any(len(set(c[1])) != 2 or c[3] is not None and max(c[3]) - min(c[3]) > 1e-12 * max(c[3]) for c in run):
        return None
    B = [np.array((sc.curve_change_degree(c, m[i % 2])[0] if c[0] < m[i % 2] else c)[2], dtype=np.float64)
         for i, c in enumerate(run)]
    P = np.zeros((m[0] + 1, m[1] + 1, 3))
    P[:, 0], P[-1, :], P[::-1, -1], P[0, ::-1] = B
    size = float(np.linalg.norm(np.ptp(np.concatenate(B), axis=0))) or 1.0
    P /= size
    plane = np.linalg.svd(np.concatenate(B) - np.concatenate(B).mean(axis=0))[2][2]
    x, w = np.polynomial.legendre.leggauss(max(m) + 5)
    x, w = 0.5 * (x + 1.0), np.sqrt(0.5 * w)

    def bern(a, t, k=0):
        q = m[a]
        c = np.eye(q + 1)
        for r in range(k):
            c = (q - r) * np.diff(c, axis=0)
        return basis([0.0] * (q - k + 1) + [1.0] * (q - k + 1), q - k, float(t)) @ c
    inside = np.zeros(P.shape[:2], bool)
    inside[1:-1, 1:-1] = True
    free, A, b = np.flatnonzero(inside.ravel()), [], []

    def ask(ru, rv, N, value, weight):
        """N @ (the derivative with these rows) = N @ value"""
        r = np.outer(ru, rv).ravel()
        at = r[~inside.ravel()] @ P.reshape(-1, 3)[~inside.ravel()]
        A.append(weight * np.kron(r[free], N).reshape(len(N), -1))
        b.append(weight * (N @ (value - at)))
    ends_ = [(np.array(sc.curve_eval(c, float(c[1][c[0]]), 1)[1]) * (c[1][-1] - c[1][0]),
              np.array(sc.curve_eval(c, float(c[1][-1]), 1)[1]) * (c[1][-1] - c[1][0])) for c in run]
    for i, (side, c) in enumerate(zip(around, run)):
        point = lambda t: np.array(sc.curve_eval(c, float(c[1][0] + (c[1][-1] - c[1][0]) * t), 0)[0], dtype=np.float64)
        e0, e1 = (np.linalg.lstsq(side_frame(sc, side, point(t), plane), d, rcond=None)[0]
                  for t, d in ((0.0, -ends_[i - 1][1]), (1.0, ends_[(i + 1) % 4][0])))
        for t, wt in zip(x, w):
            p = point(t)
            D = side_frame(sc, side, p, plane) @ ((1.0 - t) * e0 + t * e1)
            at = side.foot(sc, p)
            n = np.array(sc.surface_eval(at[0], [at[1:]])[1][0], dtype=np.float64) if at else None
            rows = {0: lambda k: (bern(0, t), bern(1, 0.0, k)), 1: lambda k: (bern(0, 1.0, k), bern(1, t)),
                    2: lambda k: (bern(0, 1.0 - t), bern(1, 1.0, k)), 3: lambda k: (bern(0, 0.0, k), bern(1, 1.0 - t))}[i]
            into = 1.0 if i in (0, 3) else -1.0
            ask(*rows(1), np.eye(3), into * D / size, wt * (1.0 if at else 0.1))
            if at:
                ask(*rows(1), n[None], np.zeros(3), wt * 1e3)
                if continuity == "G2":
                    S = [[np.array(y, dtype=np.float64) for y in r] for r in sc.surface_derivs(*at, 2)]
                    f, g = np.linalg.lstsq(np.stack([S[1][0], S[0][1]], 1), D, rcond=None)[0]
                    ask(*rows(2), n[None], (f * f * S[2][0] + 2.0 * f * g * S[1][1] + g * g * S[0][2]) / size, wt)
    for du, dv, f in ((2, 0, 1.0), (1, 1, 2.0 ** 0.5), (0, 2, 1.0)):
        U, V = [bern(0, t, du) for t in x], [bern(1, t, dv) for t in x]
        for ru, wu in zip(U, w):
            for rv, wv in zip(V, w):
                ask(ru, rv, np.eye(3), np.zeros(3), 1e-3 * f * wu * wv)
    X = np.linalg.lstsq(np.concatenate(A), np.concatenate(b), rcond=None)[0].reshape(-1, 3)
    P.reshape(-1, 3)[free] = X
    if not np.isfinite(P).all():
        return None
    gap = max(float(np.linalg.norm(ends(run[i - 1])[1] - ends(run[i])[0])) for i in range(4))
    return (*m, *([0.0] * (q + 1) + [1.0] * (q + 1) for q in m), m[0] + 1, m[1] + 1,
            [tuple(map(float, p)) for p in P.reshape(-1, 3) * size], None), gap


def multi_blend(sc, masters, degree=3, tol_deg=0.1, max_spans=8, continuity="G1"):
    """masters: four sides, (SurfT, edge) or multiblend_n.Side; degree: one or (u, v), least values. Returns (surface, spans, worst side angle, corner angle, gap, sides,
    worst curvature difference or None). One span of degree 5 as Alias where the sides allow it (one_span), else `degree`
    with as many spans as it takes. Edge Continuity G2 solves G1 and G2 together (_solve_g2)."""
    masters = _sides(masters)
    curves = [x.curve for x in masters]
    both = tuple(degree) if isinstance(degree, (tuple, list)) else (degree, degree)
    degree = max(both)
    # how far a result is from what is asked (1: within the tolerances)
    off = lambda b: max(b[2] / tol_deg, b[6] / G2_TOL if b[6] is not None else 0.0)
    best, offs = None, []
    one = one_span(sc, masters, both, continuity)
    if one:
        R, gap = one
        sides = match_sides(sc, R, masters)
        worst, corner = side_angles(sc, R, masters, sides)
        curv = max(side_curvatures(sc, R, masters, sides)) if continuity == "G2" else None
        best = (R, 1, max(worst), corner, gap, sides, curv)
        if off(best) <= 1.0:
            return best
    Q0, gap = sc.surface_square(curves, min(degree, 3))
    for spans in range(1, max_spans + 1):
        Q = _refined(sc, Q0, spans)
        for d in ("u", "v"):
            if (Q[0] if d == "u" else Q[1]) < degree:
                Q, _dev = sc.surface_change_degree(Q, d, degree)
        sides = match_sides(sc, Q, masters)
        curv = None
        if continuity == "G2":
            R = _solve_g2(sc, Q, masters, sides)
            curv = max(side_curvatures(sc, R, masters, sides))
        else:
            R = _solve(sc, Q, masters, sides)
        worst, corner = side_angles(sc, R, masters, sides)
        got = (R, spans, max(worst), corner, gap, sides, curv)
        best = got if best is None or off(got) < off(best) else best
        offs.append(off(best))
        # more spans no longer help (surroundings that do not fit each other at a corner): not on up to max_spans, which takes minutes
        if offs[-1] <= 1.0 or len(offs) > 3 and offs[-1] > 0.9 * offs[-4]:
            break
    return best
