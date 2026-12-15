# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi Blend for holes with 3 or more sides (Surfcore uses it for all but 4): one four-sided degree-4 Bezier patch per corner (Alias: degree 4) of the hole,
all meeting at a star point in the middle (as Alias' star point). The G1 conditions across the inner
seams and at the star point are linearized with the current shape's tangent planes and solved again
a few times (6). On three pieces fitted to one smooth surface around a triangular hole: the border
G1 within 0.0001 degree, the inner seams within 0.009 degree.

Patch i sits at corner C_i (where side i-1 ends and side i starts): its edge v = 0 is the first half of
side i (C_i -> M_i), its edge u = 0 the second half of side i-1 (C_i -> M_(i-1)), and its inner edges
run from the side midpoints to the star point. All CVs that are not on the hole's border are solved at
once by least squares: G1 to the surrounding surfaces along the border (as Multi Blend), the shared
inner edges equal and C1 across them, close to a start shape and fair.
"""

import numpy as np

DEG = 4
N = DEG + 1


def split_param(sc, crv, split="PARAMETER", at=0.5):
    """Where a side is split (Alias' Edge Split Type): the middle of its parameter range (Parameter, Alias'
    default), the middle of its arc length (Arc Length), or the fraction `at` of its arc length (User Defined:
    Alias drags a handle on the edge)."""
    d, k = crv[0], crv[1]
    a, b = float(k[d]), float(k[-d - 1])
    if split not in ("ARC_LENGTH", "USER"):
        return 0.5 * (a + b)
    frac = 0.5 if split == "ARC_LENGTH" else min(0.95, max(0.05, float(at)))
    ts = np.linspace(a, b, 401)
    P = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in ts], dtype=np.float64)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return float(np.interp(frac * s[-1], s, ts))


def _split_half(sc, crv, first, split="PARAMETER", at=0.5):
    """The first or second part (Edge Split Type: by parameter, arc length or a fraction of it) of a curve, as
    degree-DEG Bezier CVs."""
    lo, hi = sc.curve_split(crv, split_param(sc, crv, split, at)) if hasattr(sc, "curve_split") else (None, None)
    half = lo if first else hi
    if half[0] < DEG:
        half, _dev = sc.curve_change_degree(half, DEG)
    P = np.array(half[2], dtype=np.float64)
    if len(P) != N:
        # more than one span: refit as one Bezier through samples (approximate)
        ts = np.linspace(half[1][half[0]], half[1][-half[0] - 1], 41)
        Q = np.array([sc.curve_eval(half, float(t), 0)[0] for t in ts])
        from math import comb
        s = np.linspace(0, 1, 41)
        B = np.stack([comb(DEG, i) * s ** i * (1 - s) ** (DEG - i) for i in range(N)], 1)
        P = np.linalg.lstsq(B, Q, rcond=None)[0]
        P[0], P[-1] = Q[0], Q[-1]
    return P


def multi_blend_n(sc, masters, w_g1=1e2, w_eq=1e4, w_c1=1.0, w_keep=0.01, w_fair=None, samples=80, iterations=6,
                  split="PARAMETER", star_height=0.0, star_shift=(0.0, 0.0), star_view=None, split_at=None):
    """masters: [(SurfT, edge)] in loop order (side i ends where side i+1 starts). Returns the
    patches (SurfT list) and the star point. split: Alias' Edge Split Type (PARAMETER / ARC_LENGTH);
    star_height: Alias' Star Point Modification Normal (the automatic star point moved this far along its normal,
    toward the side the surrounding surfaces' normals face; 0 = Automatic); star_shift: Star Point Modification
    Planar (the star point moved within its tangent plane: along the direction to the first side's middle, and
    square to it (normal x that direction)); star_view: Star Point Modification View (a view direction: star_shift
    then moves it along the view's horizontal and vertical instead); split_at: Edge Split Type User Defined, the
    seam's place on each side (in the order given) as a fraction of its arc length from where it starts."""
    from .edges import edge_curve
    n = len(masters)
    if w_fair is None:      # four sides: opposite seams run straight through the star point and leave the cross
        w_fair = 0.1 if n == 4 else 0.001     # CVs a free zig-zag (14 deg off G1 with 0.001); more fairing there
    # put the sides in loop order (each starts where the previous one ends, either direction)
    curves = [edge_curve(S, e) for S, e in masters]
    endp = [(np.array(c[2][0]), np.array(c[2][-1])) for c in curves]
    order = [0]
    tail = endp[0][1]
    while len(order) < n:
        rest = [k for k in range(n) if k not in order]
        k = min(rest, key=lambda q: min(np.linalg.norm(endp[q][0] - tail), np.linalg.norm(endp[q][1] - tail)))
        a_, b_ = endp[k]
        tail = b_ if np.linalg.norm(a_ - tail) <= np.linalg.norm(b_ - tail) else a_
        order.append(k)
    masters = [masters[k] for k in order]
    sides = [curves[k] for k in order]
    at = [float(split_at[k]) if split_at is not None and k < len(split_at) else 0.5 for k in order]
    # orient the sides as a loop
    ends = lambda c: (np.array(c[2][0]), np.array(c[2][-1]))
    rev = lambda c: (c[0], [c[1][0] + c[1][-1] - x for x in reversed(c[1])], list(reversed(c[2])),
                     None if c[3] is None else list(reversed(c[3])))
    a0, b0 = ends(sides[0])
    a1, b1 = ends(sides[1])
    if min(np.linalg.norm(a0 - a1), np.linalg.norm(a0 - b1)) < min(np.linalg.norm(b0 - a1), np.linalg.norm(b0 - b1)):
        sides[0] = rev(sides[0])
        at[0] = 1.0 - at[0]
    for i in range(1, n):
        prev_end = ends(sides[i - 1])[1]
        a, b = ends(sides[i])
        if np.linalg.norm(b - prev_end) < np.linalg.norm(a - prev_end):
            sides[i] = rev(sides[i])
            at[i] = 1.0 - at[i]
    first = [_split_half(sc, c, True, split, f) for c, f in zip(sides, at)]     # C_i -> M_i
    second = [_split_half(sc, c, False, split, f) for c, f in zip(sides, at)]   # M_i -> C_(i+1)
    M = [f[-1] for f in first]
    # star point: the corner average, lifted by the mean bulge of the sides (start shape)
    C = [f[0] for f in first]
    # start of the star point: exact for a quadratic (dome-like) surface over a regular n-gon, whose
    # side midpoints lie cos(pi / n) as far from the centre as its corners
    cc = np.cos(np.pi / n) ** 2
    star = (np.mean(M, axis=0) - cc * np.mean(C, axis=0)) / (1.0 - cc)
    # start shape: bilinear Coons patches
    P0 = []
    for i in range(n):
        A = first[i]                       # v = 0 row, u = 0..1
        Bc = second[(i - 1) % n][::-1]     # u = 0 column, v = 0..1 (C_i -> M_(i-1))
        G = np.zeros((N, N, 3))
        G[:, 0] = A
        G[0, :] = Bc
        G[-1, :] = [M[i] + (star - M[i]) * t for t in np.linspace(0, 1, N)]
        G[:, -1] = [M[(i - 1) % n] + (star - M[(i - 1) % n]) * t for t in np.linspace(0, 1, N)]
        for a in range(1, N - 1):
            for b in range(1, N - 1):
                u, v = a / DEG, b / DEG
                G[a, b] = ((1 - v) * G[a, 0] + v * G[a, -1] + (1 - u) * G[0, b] + u * G[-1, b]
                           - ((1 - u) * (1 - v) * G[0, 0] + u * (1 - v) * G[-1, 0] + (1 - u) * v * G[0, -1] + u * v * G[-1, -1]))
        P0.append(G)
    # the start shape's normal at the star point (average over the patches)
    def star_normal(Ps):
        acc = np.zeros(3)
        for G in Ps:
            d1, d2 = G[-1, -1] - G[-2, -1], G[-1, -1] - G[-1, -2]
            nn = np.cross(d1, d2)
            nn = nn / (np.linalg.norm(nn) or 1.0)
            acc += nn * (np.sign(nn @ acc) if acc.any() and abs(nn @ acc) > 0 else 1.0)
        return acc / (np.linalg.norm(acc) or 1.0)

    def solve(seam_n, n_star):
        # unknowns: every CV not on the border rows of a patch
        idx = {}
        for i in range(n):
            for a in range(N):
                for b in range(N):
                    if a == 0 or b == 0:
                        continue
                    idx[(i, a, b)] = len(idx)
        nf = len(idx)
        A_, b_ = [], []

        def add(coeffs, const, wgt):
            row = np.zeros(3 * nf)
            c0 = const
            for key, vec in coeffs:
                if key in idx:
                    row[3 * idx[key]:3 * idx[key] + 3] += vec
                else:
                    c0 = c0 + vec @ P0[key[0]][key[1], key[2]]
            A_.append(row * wgt)
            b_.append(-c0 * wgt)
        eye = np.eye(3)
        from math import comb
        for i in range(n):
            # G1 to the surrounding surfaces along both border edges of patch i
            for which, (S, _e) in (("v0", masters[i]), ("u0", masters[(i - 1) % n])):
                for t in np.linspace(0.0, 1.0, samples):
                    Bt = np.array([comb(DEG, j) * t ** j * (1 - t) ** (DEG - j) for j in range(N)])
                    if which == "v0":
                        row0 = [((i, j, 0), Bt[j]) for j in range(N)]
                        row1 = [((i, j, 1), Bt[j]) for j in range(N)]
                    else:
                        row0 = [((i, 0, j), Bt[j]) for j in range(N)]
                        row1 = [((i, 1, j), Bt[j]) for j in range(N)]
                    pb = sum(w * P0[k[0]][k[1], k[2]] for k, w in row0)
                    uu, vv, _d = sc.surface_closest(S, tuple(map(float, pb)))
                    nrm = np.array(sc.surface_eval(S, [(uu, vv)])[1][0])
                    f = min(1.0, min(t, 1 - t) / 0.1)
                    add([(k, w * nrm) for k, w in row1] + [(k, -w * nrm) for k, w in row0], 0.0, w_g1 * f)
            # the shared inner edge with the next patch: patch i's u = 1 edge equals patch (i+1)'s v = 1 edge
            j = (i + 1) % n
            for s in range(N):
                for c in range(3):
                    add([((i, DEG, s), eye[c]), ((j, s, DEG), -eye[c])], 0.0, w_eq)
                    # a little C1 across it (smoothness)
                    add([((i, DEG - 1, s), eye[c]), ((i, DEG, s), -eye[c]), ((j, s, DEG - 1), eye[c]), ((j, s, DEG), -eye[c])],
                        0.0, w_c1)

            # G1 across it at sample points: both cross-boundary derivatives in the seam's tangent plane
            for t, ns in seam_n[i]:
                Bt = np.array([comb(DEG, q) * t ** q * (1 - t) ** (DEG - q) for q in range(N)])
                add([((i, DEG - 1, q), Bt[q] * ns) for q in range(N)] + [((i, DEG, q), -Bt[q] * ns) for q in range(N)], 0.0, w_g1)
                add([((j, q, DEG - 1), Bt[q] * ns) for q in range(N)] + [((j, q, DEG), -Bt[q] * ns) for q in range(N)], 0.0, w_g1)
            # one tangent plane at the star point (G1 there): the CVs next to it lie in the start shape's plane
            for key in ((i, DEG - 1, DEG), (i, DEG, DEG - 1)):
                add([(key, n_star), ((i, DEG, DEG), -n_star)], 0.0, w_eq)
            # all patches share the star point
            for c in range(3):
                add([((i, DEG, DEG), eye[c]), ((j, DEG, DEG), -eye[c])], 0.0, w_eq)
        if star_target[0] is not None:          # Star Point Modification Normal: the star point held there
            for c in range(3):
                add([((0, DEG, DEG), eye[c])], -float(star_target[0][c]), w_eq)
        for (i, a, b), m in idx.items():
            for c in range(3):
                row = np.zeros(3 * nf)
                row[3 * m + c] = w_keep
                A_.append(row)
                b_.append(w_keep * P0[i][a, b, c])
            for da, db in ((1, 0), (0, 1)):
                if 0 < a < DEG if da else 0 < b < DEG:
                    nb = [((i, a - da, b - db), 1.0), ((i, a, b), -2.0), ((i, a + da, b + db), 1.0)]
                    for c in range(3):
                        add([(k, s * eye[c]) for k, s in nb], 0.0, w_fair)
        X = np.linalg.lstsq(np.array(A_), np.array(b_), rcond=None)[0].reshape(nf, 3)
        sols = []
        for i in range(n):
            G = P0[i].copy()
            for a in range(N):
                for b in range(N):
                    if (i, a, b) in idx:
                        G[a, b] = X[idx[(i, a, b)]]
            sols.append(G)
        return sols

    def seam_normals(Ps):
        """(t, normal) samples along the shared edge of patch i and i+1: the average of both sides'
        normals in the current shape."""
        from math import comb as _c
        out = []
        for i in range(n):
            G, H = Ps[i], Ps[(i + 1) % n]
            row = []
            for t in np.linspace(0.0, 1.0, samples // 2):
                Bt = np.array([_c(DEG, q) * t ** q * (1 - t) ** (DEG - q) for q in range(N)])
                dB = np.array([DEG * (_c(DEG - 1, q - 1) * t ** (q - 1) * (1 - t) ** (DEG - q) if q > 0 else 0.0)
                               - DEG * (_c(DEG - 1, q) * t ** q * (1 - t) ** (DEG - 1 - q) if q < DEG else 0.0)
                               for q in range(N)])
                e = dB @ G[DEG, :]                       # along the seam
                c1 = Bt @ (G[DEG, :] - G[DEG - 1, :])    # across, patch i
                c2 = Bt @ (H[:, DEG - 1] - H[:, DEG])    # across, patch i+1 (same direction)
                nn = np.cross(e, c1 + c2)
                ln = np.linalg.norm(nn)
                if ln > 1e-15:
                    row.append((float(t), nn / ln))
            out.append(row)
        return out

    star_target = [None]
    Ps = P0
    for _it in range(iterations):
        Ps = solve(seam_normals(Ps), star_normal(Ps))
    if abs(star_height) > 0 or any(abs(float(x)) > 0 for x in star_shift):
        nrm = star_normal(Ps)
        up = np.zeros(3)                        # the side the surrounding surfaces' normals face
        for (S, _e), m in zip(masters, M):
            uu, vv, _d = sc.surface_closest(S, tuple(map(float, m)))
            up += np.array(sc.surface_eval(S, [(uu, vv)])[1][0])
        if float(nrm @ up) < 0:
            nrm = -nrm
        star_target[0] = Ps[0][DEG, DEG] + star_height * nrm
        e1 = np.asarray(M[0], dtype=np.float64) - Ps[0][DEG, DEG]
        e1 = e1 - nrm * float(e1 @ nrm)
        if star_view is not None and any(abs(float(x)) > 0 for x in star_shift):
            vd = np.asarray(star_view, dtype=np.float64)
            vd /= np.linalg.norm(vd) or 1.0
            up0 = np.array([0.0, 0.0, 1.0]) if abs(vd[2]) < 0.999 else np.array([0.0, 1.0, 0.0])
            right = np.cross(up0, vd)
            right /= np.linalg.norm(right)
            up = np.cross(vd, right)
            star_target[0] = star_target[0] + float(star_shift[0]) * right + float(star_shift[1]) * up
        elif np.linalg.norm(e1) > 1e-15 and any(abs(float(x)) > 0 for x in star_shift):
            e1 /= np.linalg.norm(e1)
            star_target[0] = star_target[0] + float(star_shift[0]) * e1 + float(star_shift[1]) * np.cross(nrm, e1)
        for _it in range(iterations):
            Ps = solve(seam_normals(Ps), star_normal(Ps))
    out = []
    for i in range(n):
        G = Ps[i]
        kn = [0.0] * N + [1.0] * N
        out.append((DEG, DEG, kn, kn, N, N, [tuple(map(float, p)) for p in G.reshape(-1, 3)], None))
    return out, out[0][6][-1]
