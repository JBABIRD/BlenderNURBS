# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile Blend (Alias Surfaces palette): a blend surface between the facing edges of two surfaces
whose cross-section follows a profile curve (Alias: "works in the same way as Freeform Blend, but
with an added curve to define the profile shape").

The profile's CVs are expressed in the frame of the chord between the two edges at the profile's
position (scaled by the chord length) and carried along the edges; at every station the second CV
(and the second-to-last) is turned into the tangent plane of its surface, its distance to the edge
kept (as Alias: alias_check/PROFILE_BLEND_2027.md, identical to 0.0001 mm), which makes the blend
tangent (G1) to both surfaces; the CVs between are led along (`_leaning`), G2 and G3 move the third and fourth. A profile of several spans is made
one span first (`one_span`). All sections share the profile's knots, so the blend is exact across (the profile's degree) and fitted along (degree 5 as Alias' default, the fewest spans within the
tolerance).
"""

import math

import numpy as np

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty


def _middle(sc, S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return np.array(sc.surface_eval(S, [(0.5 * (ku[du] + ku[-du - 1]), 0.5 * (kv[dv] + kv[-dv - 1]))])[0][0])


def _side(sc, S, e):
    """(edge curve, surfaces, joints in 0 .. 1) of a side. A side of several surfaces (Chain Select): S is
    [(SurfT, edge, reversed)] in order along the run and e None; the edges are joined into one curve."""
    from .edges import edge_curve
    if e is not None:
        return edge_curve(S, e), [S], []
    from .multiblend_n import chain_curve, turned
    c = chain_curve(sc, [turned(edge_curve(X, x)) if r else edge_curve(X, x) for X, x, r in S])
    d, k = c[0], c[1]
    inner = sorted({x for x in k[d + 1:-d - 1] if list(k).count(x) >= d})
    return c, [X for X, _e, _r in S], [(x - k[d]) / (k[-d - 1] - k[d]) for x in inner]


def _edge_dirs(sc, S, e, ts, back=False):
    """Points, edge tangents, surface normals and outward cross directions along edge e at
    normalized parameters ts (back: at 1 - ts), and the surface under each station (the nearest of a run's)."""
    c, parts, _j = _side(sc, S, e)
    d, k = c[0], c[1]
    a, b = k[d], k[-d - 1]
    if back:
        ts = [1.0 - float(t) for t in ts]
    mids = [_middle(sc, X) for X in parts]
    P, T, N, O, U = [], [], [], [], []
    for t in ts:
        p, tg = (np.array(x) for x in sc.curve_eval(c, a + (b - a) * float(t), 1)[:2])
        near = [sc.surface_closest(X, tuple(map(float, p))) for X in parts]
        j = min(range(len(parts)), key=lambda i: near[i][2])
        u, v, _d = near[j]
        n = np.array(sc.surface_eval(parts[j], [(u, v)])[1][0])
        tg = tg / np.linalg.norm(tg)
        o = np.cross(tg, n)
        if float(np.dot(o, mids[j] - p)) > 0:
            o = -o
        P.append(p)
        T.append(tg)
        N.append(n)
        O.append(o / np.linalg.norm(o))
        U.append(parts[j])
    return np.array(P), np.array(T), np.array(N), np.array(O), U


def _frame(pa, pb, ta, tb):
    c = pb - pa
    L = float(np.linalg.norm(c))
    e1 = c / L
    t = ta + tb
    e2 = t - e1 * float(t @ e1)
    e2 /= np.linalg.norm(e2)
    return L, e1, e2, np.cross(e1, e2)


def _into_plane(p0, p1, n):
    """p1 turned about p0 into the plane through p0 with normal n, its distance to p0 kept (Alias'
    Profile Blend keeps the profile's tangent length; a plain projection shortened it, 0.16 mm off)."""
    d = p1 - p0
    L = float(np.linalg.norm(d))
    d = d - n * float(d @ n)
    m = float(np.linalg.norm(d))
    return p0 + d * (L / m) if m > 1e-12 * max(L, 1e-300) else p1


def _leaning(deg, knots):
    """What the turned second and second-to-last CV do to the others in Alias 2027.1: the change of the section is one cubic over all of it whose ends
    stay and whose tangents change; its CVs on the profile's degree and knots, for a second (second-to-last) CV moved by one."""
    from .convertfit import basis
    n = len(knots) - deg - 1
    g = np.array([sum(knots[j + 1:j + deg + 1]) / deg for j in range(n)])
    t = (g - knots[0]) / (knots[-1] - knots[0])
    a, b = np.linalg.solve(np.asarray(basis(deg, knots, g)), np.column_stack([t * (1.0 - t) ** 2, t ** 2 * (1.0 - t)])).T
    return a / a[1], b / b[-2]


def _led(deg, j):
    """What the third (j 2: G2) or fourth (j 3: G3) CV of a one-span section of degree `deg`, moved by one, does to the others in Alias 2027.1: the change is
    the polynomial of degree 2 j + 1 whose ends and lower derivatives there stay (a profile of 7 CVs, degree 6, G2: the middle CV takes 3/4 of both changes)."""
    P = np.zeros(2 * j + 2)
    P[j] = 1.0
    while len(P) <= deg:
        n = len(P)
        f = np.arange(n + 1) / n
        P = f * np.r_[0.0, P] + (1.0 - f) * np.r_[P, 0.0]
    return P / P[j] if len(P) == deg + 1 else None


def _with_led(new, cv, deg, j):
    """The section `new` (`_g2_cv`, `_g3_cv`: only CV j moved from cv) with the other CVs led along."""
    lead = _led(deg, j)
    return new if lead is None or len(cv) != deg + 1 else cv + lead[:, None] * (new[j] - cv[j])


MOST_DEGREE = 9


def one_span(sc, prof, least=3):
    """A profile of several spans as the one-span curve that Alias 2027.1 blends with (alias_check/PROFILE_BLEND_2027.md): the least-squares fit
    over the profile's own parameter, its ends and end directions held, before anything is turned into the surfaces' tangent planes. Degree: as many
    CVs as the profile has, at least `least` (5 with G2; both recorded for a profile of 5 CVs), at most MOST_DEGREE. No number here is fitted
    to the recordings."""
    from .fflange import _basis
    d, kn, Q, w = prof
    n = min(max(len(Q) - 1, least), MOST_DEGREE)
    a, b = float(kn[d]), float(kn[-d - 1])
    x, wx = np.polynomial.legendre.leggauss(n + d + 1)          # (exact in every span)
    cuts = sorted({float(q) for q in kn if a <= q <= b})
    t = np.concatenate([(p + q) / 2 + (q - p) / 2 * x for p, q in zip(cuts, cuts[1:])])
    root = np.sqrt(np.concatenate([(q - p) / 2 * wx for p, q in zip(cuts, cuts[1:])]))
    C = np.array([sc.curve_eval(prof, float(q), 0)[0] for q in t], dtype=np.float64)
    (p0, d0), (p1, d1) = ([np.array(y, dtype=np.float64) for y in sc.curve_eval(prof, q, 1)[:2]] for q in (a, b))
    knots = [a] * (n + 1) + [b] * (n + 1)
    M = np.asarray(_basis(knots, n, t), dtype=np.float64)
    size = max(float(np.linalg.norm(np.ptp(np.array(Q, dtype=np.float64), axis=0))), 1e-300)

    def fitted(ways):
        """ways: the directions of the second and second-to-last CV from the ends (None: these CVs are free)."""
        cols, still = [], np.outer(M[:, 0], p0) + np.outer(M[:, -1], p1)
        for j, p, way in ((1, p0, ways[0]), (n - 1, p1, ways[1])):
            if way is None:
                cols += [(j, e) for e in np.eye(3)]
            else:
                still += np.outer(M[:, j], p)
                cols.append((j, way))
        cols += [(j, e) for j in range(2, n - 1) for e in np.eye(3)]
        A = np.stack([(np.outer(M[:, j], e) * root[:, None]).ravel() for j, e in cols], axis=1)
        X = np.linalg.lstsq(A, ((C - still) * root[:, None]).ravel(), rcond=None)[0]
        out = np.zeros((n + 1, 3))
        out[0], out[n] = p0, p1
        out[1] += p0 if ways[0] is not None else 0.0
        out[n - 1] += p1 if ways[1] is not None else 0.0
        for (j, e), v in zip(cols, X):
            out[j] += v * e
        return out, X
    ways = [v / np.linalg.norm(v) if np.linalg.norm(v) * (b - a) > 1e-9 * size else None for v in (d0, -d1)]
    out, X = fitted(ways)
    held = [i for i, v in enumerate(ways) if v is not None]
    lengths = dict(zip(held, X[[0 if i == 0 else (1 if ways[0] is not None else 3) for i in held]]))
    if any(v <= 0.0 for v in lengths.values()):                 # (would leave the end backwards: that end free)
        out, _X = fitted([None if lengths.get(i, 1.0) <= 0.0 else v for i, v in enumerate(ways)])
    return n, knots, [tuple(map(float, q)) for q in out], None


def off_profiles(sc, S, profs):
    """The largest distance of the drawn profiles from the blend S (None: all have one span, the blend goes by them as ever)."""
    many = [q for q in profs if len(q[2]) > q[0] + 1]
    far = [sc.surface_closest(S, tuple(map(float, sc.curve_eval(q, q[1][q[0]] + (q[1][-q[0] - 1] - q[1][q[0]]) * i / 60.0, 0)[0])))[2]
           for q in many for i in range(61)]
    return max(far) if far else None


def _g2_cv(sc, S, cv, knots, deg, n_s):
    """G2 on the start of a section (CVs cv, clamped knots): the third CV moved along the surface normal n_s so the
    section's normal curvature at the start is the surface's in the section's direction (`section_curvature`, the
    plane through the normal and the section's tangent); the first two CVs (position, G1) stay."""
    p0, p1 = cv[0], cv[1]
    t = p1 - p0
    if np.linalg.norm(t) < 1e-300:
        return cv
    u, v, _d = sc.surface_closest(S, tuple(map(float, p0)))
    kvec = np.array(sc.section_curvature(S, [(u, v)], tuple(map(float, np.cross(n_s, t))))[0][1])
    kn = float(kvec @ n_s)
    k = knots
    a1 = deg / (k[deg + 1] - k[1])
    bp = a1 * (p1 - p0)                         # B'(0)
    c2 = deg * (deg - 1) / (k[deg + 1] - k[2])
    # N.B''(0) = c2 * N.(P2 - P1) / (k[p+2] - k[2])  (P1 - P0 lies in the tangent plane)
    want = float(n_s @ p1) + kn * float(bp @ bp) * (k[deg + 2] - k[2]) / c2
    cv = cv.copy()
    cv[2] = cv[2] + n_s * (want - float(n_s @ cv[2]))
    return cv


def _g3_cv(sc, S, cv, knots, deg, n_s):
    """G3 on the start of a section that is G2 there (`_g2_cv`): the fourth CV moved along the surface normal n_s so the section stays on the
    surface to the third order. The surface curve with the section's own first two derivatives in the tangent plane is followed
    (parameter steps w1, w2); its third derivative's normal part is the section's."""
    P0 = tuple(map(float, cv[0]))
    u, v, _d = sc.surface_closest(S, P0)
    D = [[np.array(x) for x in row] for row in sc.surface_derivs(S, u, v, 3)]
    J = np.stack([D[1][0], D[0][1]], axis=1)
    k = list(knots)
    c1, c2, c3 = (np.array(x) for x in sc.curve_eval((deg, k, [tuple(map(float, q)) for q in cv], None), k[deg], 3)[1:4])
    two = lambda a, b: a[0] * b[0] * D[2][0] + (a[0] * b[1] + a[1] * b[0]) * D[1][1] + a[1] * b[1] * D[0][2]      # noqa: E731
    w1 = np.linalg.lstsq(J, c1, rcond=None)[0]
    w2 = np.linalg.lstsq(J, c2 - two(w1, w1), rcond=None)[0]
    three = w1[0] ** 3 * D[3][0] + 3 * w1[0] ** 2 * w1[1] * D[2][1] + 3 * w1[0] * w1[1] ** 2 * D[1][2] + w1[1] ** 3 * D[0][3]
    want = float(n_s @ (three + 3 * two(w1, w2)))
    unit = [(1.0 if j == 3 else 0.0, 0.0, 0.0) for j in range(len(cv))]
    per = float(sc.curve_eval((deg, k, unit, None), k[deg], 3)[3][0])       # c''' per unit of the fourth CV
    cv = cv.copy()
    cv[3] = cv[3] + n_s * ((want - float(n_s @ c3)) / per)
    return cv


def profile_blend(sc, SA, ea, SB, eb, prof, cont_a="G1", cont_b="G1", tol=1e-5, stations=31, explicit=None, rule=None, single=False):
    """prof: one profile curve or a list of them (same degree and number of CVs; the shape is
    interpolated between them along the edges). Returns (surface, along spans, largest CV fit
    deviation). rule "ALIAS2027" (histories from 2026-12-27): G2 and G3 as Alias 2027.1 (alias_check/PROFILE_BLEND_2027.md): degree 5 across with
    G2 on one side as on both, 7 with G3, the tangent CVs turned before the degree is raised and the other CVs led along (`_leaning`).
    single (histories from 2026-12-28, key `one_span`): one span across, profiles of several spans are made one span first (`one_span`). Histories
    without it go through such a profile and keep its spans; without the rule everything is raised first and turned then."""
    profs = prof if isinstance(prof, list) else [prof]
    if single and any(len(q[2]) > q[0] + 1 for q in profs):
        if any(q[3] is not None and any(abs(x - q[3][0]) > 1e-12 * abs(q[3][0]) for x in q[3]) for q in profs):
            raise ValueError("rational profile curves are not supported")
        least = max({"G0": 3, "G1": 3, "G2": 5, "G3": 7}[c] for c in (cont_a, cont_b))
        profs = [one_span(sc, q, least) if len(q[2]) > q[0] + 1 else q for q in profs]
        most = max(q[0] for q in profs)         # (several profiles: all of one degree)
        profs = [sc.curve_change_degree(q, most)[0] if q[0] < most else q for q in profs]
    # the degree across is raised so the surface has enough CVs, before the rule read in Alias: G2 on one side 4, on both 5
    # (G3 on one side 6, on both 7)
    g2 = (cont_a in ("G2", "G3")) + (cont_b in ("G2", "G3"))
    g3 = (cont_a == "G3") + (cont_b == "G3")
    need = {1: 6, 2: 7}[g3] if g3 else {0: 1, 1: 4, 2: 5}[g2]
    raised = None
    if rule == "ALIAS2027" and g2:
        need = 7 if g3 else 5
    if rule == "ALIAS2027" and (cont_a, cont_b) != ("G0", "G0") and all(len(q[2]) == q[0] + 1 for q in profs):
        raised, need = (7 if g3 else 5 if g2 else 3), 3
    profs = [sc.curve_change_degree(q, need)[0] if q[0] < need else q for q in profs]
    ts = np.linspace(0.0, 1.0, stations)
    joints = []
    if ea is None or eb is None:                # Chain Select, a side of several surfaces: stations and knots at its joints
        side_a, side_b = _side(sc, SA, ea), _side(sc, SB, eb)
        (ca, ja), (cb, jb) = (side_a[0], side_a[2]), (side_b[0], side_b[2])
        ends = [[np.array(sc.curve_eval(c, float(t), 0)[0]) for t in (c[1][c[0]], c[1][-c[0] - 1])] for c in (ca, cb)]
        back = np.linalg.norm(ends[0][0] - ends[1][0]) + np.linalg.norm(ends[0][1] - ends[1][1]) > \
            np.linalg.norm(ends[0][0] - ends[1][1]) + np.linalg.norm(ends[0][1] - ends[1][0])
        joints = sorted({round(x, 12) for x in ja + [1.0 - x if back else x for x in jb]})
        ts = np.array(sorted(set(np.round(np.linspace(0.0, 1.0, stations), 12)) | set(joints)))
        stations = len(ts)
        PA, TA, NA, OA, UA = _edge_dirs(sc, SA, ea, ts)
        PB, TB, NB, OB, UB = _edge_dirs(sc, SB, eb, ts, back)
        if back:
            TB = -TB
    else:
        PA, TA, NA, OA, UA = _edge_dirs(sc, SA, ea, ts)
        PB, TB, NB, OB, UB = _edge_dirs(sc, SB, eb, ts)
        if np.linalg.norm(PA[0] - PB[0]) + np.linalg.norm(PA[-1] - PB[-1]) >             np.linalg.norm(PA[0] - PB[-1]) + np.linalg.norm(PA[-1] - PB[0]):
            PB, TB, NB, OB, UB = PB[::-1], -TB[::-1], NB[::-1], OB[::-1], UB[::-1]
    shapes = []                                 # (station, CVs in the chord frame)
    deg = knots = None
    for p in profs:
        d, kn, Q, w = p
        if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
            raise ValueError("rational profile curves are not supported")
        Q = np.array(Q, dtype=np.float64)
        # the profile runs from edge A to edge B
        if min(np.linalg.norm(PA - Q[-1], axis=1)) < min(np.linalg.norm(PA - Q[0], axis=1)):
            Q = Q[::-1]
            kn = [kn[0] + kn[-1] - x for x in reversed(kn)]
        if deg is None:
            deg, knots = d, list(kn)
        elif d != deg or len(Q) != len(shapes[0][1]):
            raise ValueError("the profiles need the same degree and number of CVs")
        i0 = int(np.argmin(np.linalg.norm(PA - Q[0], axis=1)))
        L0, e1, e2, e3 = _frame(PA[i0], PB[i0], TA[i0], TB[i0])
        loc = np.array([[(q - PA[i0]) @ e / L0 for e in (e1, e2, e3)] for q in Q])
        loc[0] = (0.0, 0.0, 0.0)
        loc[-1] = (1.0, 0.0, 0.0)
        shapes.append((float(ts[i0]), loc))
    shapes.sort(key=lambda x: x[0])
    st = np.array([x[0] for x in shapes])
    LOC = np.array([x[1] for x in shapes])      # profiles x CVs x 3

    # tangents of the shape along the stations (Catmull-Rom; one-sided at the outer profiles)
    n = len(st)
    D = np.zeros_like(LOC)
    for k in range(n):
        a, b = max(k - 1, 0), min(k + 1, n - 1)
        if b > a:
            D[k] = (LOC[b] - LOC[a]) / (st[b] - st[a])

    def loc_at(t):
        """The chord-frame CVs at station t: through the profiles (cubic Hermite with Catmull-Rom
        tangents, i.e. linear for two profiles) and straight on beyond the outer ones."""
        if n == 1:
            return LOC[0]
        if t <= st[0]:
            return LOC[0] + D[0] * (t - st[0])
        if t >= st[-1]:
            return LOC[-1] + D[-1] * (t - st[-1])
        k = min(int(np.searchsorted(st, t)) - 1, n - 2)
        h = st[k + 1] - st[k]
        f = (t - st[k]) / h
        h00, h10, h01, h11 = 2 * f ** 3 - 3 * f ** 2 + 1, f ** 3 - 2 * f ** 2 + f, -2 * f ** 3 + 3 * f ** 2, f ** 3 - f ** 2
        return h00 * LOC[k] + h10 * h * D[k] + h01 * LOC[k + 1] + h11 * h * D[k + 1]

    grid, deg0, knots0 = [], deg, knots
    lean = _leaning(deg, knots) if raised else None
    led = _with_led if raised and single else lambda new, cv, deg, j: new
    for i in range(stations):
        L, f1, f2, f3 = _frame(PA[i], PB[i], TA[i], TB[i])
        cv = np.array([PA[i] + L * (x * f1 + y * f2 + z * f3) for x, y, z in loc_at(float(ts[i]))])
        if raised:
            d1 = _into_plane(cv[0], cv[1], NA[i]) - cv[1] if cont_a != "G0" else 0.0 * cv[1]
            d2 = _into_plane(cv[-1], cv[-2], NB[i]) - cv[-2] if cont_b != "G0" else 0.0 * cv[1]
            cv = cv + lean[0][:, None] * d1 + lean[1][:, None] * d2
        elif cont_a != "G0" and len(cv) > 2:    # second CV turned into A's tangent plane
            cv[1] = _into_plane(cv[0], cv[1], NA[i])
        if not raised and cont_b != "G0" and len(cv) > 2:
            cv[-2] = _into_plane(cv[-1], cv[-2], NB[i])
        for to in (5, 7) if raised else ():     # (G3: made G2 at degree 5 on the way)
            if to > raised:
                break
            if to == 5:
                deg, knots = deg0, knots0
            if deg < to:
                deg, knots, cv, _w = sc.curve_change_degree((deg, list(knots), [tuple(map(float, q)) for q in cv], None), to)[0]
                cv = np.array(cv)
            if to < raised:
                rk = [knots[0] + knots[-1] - x for x in reversed(knots)]
                cv = led(_g2_cv(sc, UA[i], cv, knots, deg, NA[i]), cv, deg, 2) if cont_a in ("G2", "G3") else cv
                cv = led(_g2_cv(sc, UB[i], cv[::-1], rk, deg, NB[i]), cv[::-1], deg, 2)[::-1] if cont_b in ("G2", "G3") else cv
        if cont_a in ("G2", "G3") and len(cv) > 4:
            cv = led(_g2_cv(sc, UA[i], cv, knots, deg, NA[i]), cv, deg, 2)
            if cont_a == "G3":
                cv = led(_g3_cv(sc, UA[i], cv, knots, deg, NA[i]), cv, deg, 3)
        if cont_b in ("G2", "G3") and len(cv) > 4:
            rk = [knots[0] + knots[-1] - x for x in reversed(knots)]
            cv = cv[::-1]
            cv = led(_g2_cv(sc, UB[i], cv, rk, deg, NB[i]), cv, deg, 2)
            if cont_b == "G3":
                cv = led(_g3_cv(sc, UB[i], cv, rk, deg, NB[i]), cv, deg, 3)
            cv = cv[::-1]
        grid.append(cv)
    grid = np.array(grid)                       # stations x CVs
    ncv = grid.shape[1]
    pts = [tuple(map(float, p)) for row in grid for p in row]
    best = None
    du, most = (explicit["deg_u"], explicit["max_spans"]) if explicit else (5, 100)
    if joints:
        return _fit_with_joints(sc, ts, grid, joints, du, most, deg, knots, tol)
    for su in range(1, min(most, max(1, (stations - 5) // 2)) + 1):
        F = sc.surface_fit_grid(pts, stations, ncv, du, 1, su, ncv - 1)
        C = np.array(F[6]).reshape(F[4], F[5], 3)
        # the fitted CV columns evaluated at the stations, against the exact section CVs
        cols = []
        for j in range(ncv):
            crv = (F[0], list(F[2]), [tuple(map(float, p)) for p in C[:, j]], None)
            k0, k1 = F[2][F[0]], F[2][-F[0] - 1]
            cols.append([sc.curve_eval(crv, k0 + (k1 - k0) * float(t), 0)[0] for t in ts])
        dev = float(np.max(np.linalg.norm(np.transpose(np.array(cols), (1, 0, 2)) - grid, axis=2)))
        S = (F[0], deg, list(F[2]), list(knots), F[4], ncv, [tuple(map(float, p)) for p in C.reshape(-1, 3)], None)
        best = (S, su, dev)
        if dev <= tol:
            break
    return best


def _fit_with_joints(sc, ts, grid, joints, du, most, deg, knots, tol):
    """The sections (stations ts x CVs) fitted along by degree du with knots of multiplicity du - 1 at the joints of a side of
    several surfaces (the curvature of the edges may jump there) and n uniform spans in every stretch between them, n the
    fewest within tol at the stations (at most `most`). (surface, spans, largest CV deviation)."""
    from .fflange import _basis, _fit_tracks
    cuts = [0.0, *joints, 1.0]
    best = None
    for n in range(1, most + 1):
        inner = []
        for a, b in zip(cuts, cuts[1:]):
            inner += [a + (b - a) * i / n for i in range(1, n)]
            if b < 1.0:
                inner += [b] * max(du - 1, 1)
        if len(ts) < len(inner) + du + 1:
            break
        kn, C = _fit_tracks(np.asarray(ts, dtype=np.float64), grid, inner, du)
        C = np.asarray(C, dtype=np.float64)
        dev = float(np.max(np.linalg.norm(np.einsum("sk,kcx->scx", _basis(kn, du, ts), C) - grid, axis=2)))
        ncv = grid.shape[1]
        S = (du, deg, list(map(float, kn)), list(knots), C.shape[0], ncv, [tuple(map(float, p)) for p in C.reshape(-1, 3)], None)
        best = (S, n * (len(cuts) - 1), dev)
        if dev <= tol:
            break
    return best


LEVELS = [("G0", "G0", "Position only: the profile as it is"), ("G1", "G1", "Tangent (Alias default)"),
          ("G2", "G2", "Curvature: the degree across is raised to 5, the third CV takes "
                       "the surface's normal curvature as Alias 2027.1"),
          ("G3", "G3", "Rate of change of curvature: the degree across is raised to 7")]


class SURFCORE_OT_profile_blend(bpy.types.Operator):
    """Profile Blend (Alias): a blend surface between the facing edges of two surfaces, shaped by a profile curve
    that runs from one surface to the other; tangent (G1) to both"""
    bl_idname = "surfcore.profile_blend"
    bl_label = "Profile Blend"
    bl_options = {'REGISTER', 'UNDO'}
    continuity_a: EnumProperty(name="Continuity first", items=LEVELS, default="G1")
    continuity_b: EnumProperty(name="Continuity second", items=LEVELS, default="G1")
    explicit_control: BoolProperty(name="Explicit Control", default=False, description="Set the degree along the blend (Alias: off)")
    u_degree: IntProperty(name="U Degree", default=5, min=2, max=9, description="Degree along the blend (Alias: 5)")
    max_spans: IntProperty(name="Max. Spans", default=100, min=1, max=100, description="Most spans along the blend (Alias: 100)")
    tol: FloatProperty(name="Tolerance", default=1e-5, min=1e-9, unit='LENGTH',
                       description="Fit along the edges (Alias: 0.01 mm)")
    chain_select: BoolProperty(name="Chain Select", default=False,          # (Alias' mo_profile_blend_pick_chain: off)
                               description="A profile's curves that go on into each other tangentially are one profile: one "
                                           "pick takes them all (Alias: off)")

    span_rule: StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # (one span across; "": v0.488.0 and older)
    META_KEEP = ("span_rule",)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        for p in ("chain_select", "continuity_a", "continuity_b", "explicit_control") + (("u_degree", "max_spans") if self.explicit_control else ()) + ("tol",):
            self.layout.prop(self, p)

    def execute(self, context):
        from . import is_surface, remember_selection
        from .curves import is_sc_curve
        from .surftools import _pick_order, make_or_update
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        order = {n: i for i, n in enumerate(_pick_order)}
        surfs = sorted([o for o in sel if is_surface(o)], key=lambda o: order.get(o.name, -1))
        curves = [o for o in sel if is_sc_curve(o)]
        from . import edges, trimedge
        ends = trimedge.last_two(context, surfs)
        by_edge = any(e for _n, e in ends)      # picked edges (Pick > Edge), also trim edges
        if len(ends) != 2 or not by_edge and len(surfs) != 2 or not curves:
            self.report({'INFO'}, "Profile Blend: pick two surfaces (or two edges) and one or more profile curves")
            return {'CANCELLED'}
        (a, ea), (b, eb) = ((bpy.data.objects[n], e or "AUTO") for n, e in ends)
        if by_edge:
            edges.set_picked(context.scene, [])
        try:
            ea, eb = trimedge.facing(a, b, ea, eb)
        except ValueError as e:
            self.report({'WARNING'}, f"Profile Blend: {e}")
            return {'CANCELLED'}
        spec = {"tool": "PROFILEBLEND", "curves": [c.name for c in curves], "surfaces": [a.name, b.name],
                "edge_a": ea, "edge_b": eb, "ca": self.continuity_a, "cb": self.continuity_b, "tol": self.tol, "rule": "ALIAS2027"}
        if self.span_rule:
            spec["one_span"] = True
        if self.chain_select:                   # each profile the run of tangent curves through a picked one, joined exactly
            chains = profile_chains(context, curves)
            if any(len(ch) > 1 for ch in chains):
                spec.update(curves=[n for ch in chains for n, _r in ch], chains=chains)
            runs = [edge_run(context, x, e, {a.name, b.name}) for x, e in ((a, ea), (b, eb))]
            for key, rn in zip(("run_a", "run_b"), runs):     # a side of several surfaces joined tangentially: the whole run
                if len(rn) > 1:
                    spec[key] = rn
            more = [n for rn in runs if len(rn) > 1 for n, _e, _r in rn if n not in (a.name, b.name)]
            spec["surfaces"] = [a.name, *dict.fromkeys(more), b.name]
        if self.explicit_control:
            spec["explicit"] = {"deg_u": self.u_degree, "max_spans": self.max_spans}
        try:
            ob = make_or_update(None, spec, f"profileblend {a.name}-{b.name}", list(a.users_collection))
        except (ValueError, ZeroDivisionError) as e:
            self.report({'WARNING'}, f"Profile Blend: {e}")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        from .filletcheck import fold
        from .surftools import surface_world
        said = str(ob.get("sc_report", "")).split(", ")[1:3]        # (what each side has come out as: "G1 (0.002 deg)")
        loose = any(want != "G0" and got.startswith("G0 (") for want, got in zip((self.continuity_a, self.continuity_b), said))
        wrong = "the surface folds. " if fold(surface_world(ob.name)) else "not tangent (does the profile have two CVs in one place at its end?). " if loose else ""
        self.report({'WARNING'} if wrong else {'INFO'}, wrong + f"Profile Blend {a.name} {trimedge.label(ea)} -> {b.name} {trimedge.label(eb)}: {ob.get('sc_report', '')}")
        return {'FINISHED'}


def profile_chains(context, curves):
    """Chain Select: for each picked profile the visible curves that go on into it end to end and tangent (trimtool.chain_of),
    as [[name, reversed], ...] in order (surfopts.skin_chains); picked curves of one run give one profile. Not compared with Alias."""
    from . import sc
    from .surftools import curve_world
    from .surfopts import skin_chains
    from .trimtool import chain_of
    pool = {c.name: c for c in curves}
    for c in curves:
        pool.update((o.name, o) for o in chain_of(context, c))
    world = {n: curve_world(o) for n, o in pool.items()}
    return skin_chains(sc, [c.name for c in curves], world)


def edge_run(context, ob, edge, skip):
    """Chain Select of a side: the natural edges of the visible surfaces that go on from `edge` of `ob` end to end and tangent
    (1 degree), the surfaces tangent there and on the same side of the joint, in order along the run: [[surface name, edge,
    reversed]], the picked edge not reversed; surfaces in `skip` (the other side) are left out, each surface counts once. A
    trim edge is not chained. Not compared with Alias."""
    from . import is_surface, sc
    from .edges import EDGES, edge_curve
    from .surftools import surface_world
    from .trimedge import is_trim
    if is_trim(edge):
        return [[ob.name, edge, False]]
    cos = math.cos(math.radians(1.0))

    def ends(S, e):
        """[(point, unit direction out of the edge, surface normal, direction into the surface)] at its start and end."""
        c = edge_curve(S, e)
        out = []
        for t, sgn in ((c[1][c[0]], -1.0), (c[1][-c[0] - 1], 1.0)):
            p, d = (np.array(x, dtype=np.float64) for x in sc.curve_eval(c, float(t), 1)[:2])
            u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
            D = sc.surface_derivs(S, u, v, 1)
            su, sv = np.array(D[1][0], dtype=np.float64), np.array(D[0][1], dtype=np.float64)
            n = np.cross(su, sv)
            w = (su if e[0] == "U" else sv) * (1.0 if e[1] == "0" else -1.0)
            out.append((p, sgn * d / (np.linalg.norm(d) or 1.0), n / (np.linalg.norm(n) or 1.0), w / (np.linalg.norm(w) or 1.0)))
        return out
    S0 = surface_world(ob.name)
    first = ends(S0, edge)
    gap = 1e-4 * max(float(np.linalg.norm(first[0][0] - first[1][0])), 1e-9)
    pool = [(o.name, surface_world(o.name)) for o in context.visible_objects
            if is_surface(o) and not o.get("sc_display") and o.name not in skip and o.name != ob.name]
    # an edge's ends lie in the box of the surface's CVs (with weights above 0): only surfaces whose box holds the place are looked at
    boxes = np.array([(np.min(W[6], axis=0), np.max(W[6], axis=0)) if W[7] is None or min(W[7]) > 0.0 else (np.full(3, -np.inf), np.full(3, np.inf))
                      for _n, W in pool]).reshape(-1, 2, 3)
    known = {}
    run, used = [[ob.name, edge, False, first]], {ob.name}

    def step(at):
        p, d, n, w = at
        room = gap + 1e-9 * (1.0 + float(np.abs(p).max()))
        for i in np.flatnonzero(((boxes[:, 0] <= p + room) & (boxes[:, 1] >= p - room)).all(axis=1)):
            name, W = pool[i]
            if name in used:
                continue
            for e in EDGES:
                if (i, e) not in known:
                    known[i, e] = ends(W, e)
                E = known[i, e]
                for k, (q, f, m, x) in enumerate(E):
                    if np.linalg.norm(p - q) <= gap and float(d @ -f) >= cos and abs(float(n @ m)) >= cos and float(w @ x) > 0.0:
                        used.add(name)
                        return [name, e, k == 1, E]
        return None
    while True:                                         # on from the run's forward end
        last = run[-1]
        nxt = step(last[3][0 if last[2] else 1])
        if nxt is None:
            break
        run.append(nxt)
    while True:                                         # and back from its start
        head = run[0]
        prv = step(head[3][1 if head[2] else 0])
        if prv is None:
            break
        prv[2] = not prv[2]
        run.insert(0, prv)
    return [x[:3] for x in run]


def run_note(sc, parts, S, side):
    """'G1 (0.01 deg)' of the blend's edge `side` (V0, V1) on a run of surfaces [SurfT]: the largest gap and angle to the
    surface under it, by the scene's tolerances."""
    scn = bpy.context.scene
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    v = kv[dv] if side == "V0" else kv[-dv - 1]
    P, N = sc.surface_eval(S, [(float(u), v) for u in np.linspace(ku[du], ku[-du - 1], 101)])
    gap = ang = 0.0
    for p, n in zip(P, N):
        near = min(((sc.surface_closest(X, tuple(p)), X) for X in parts), key=lambda x: x[0][2])
        m = np.array(sc.surface_eval(near[1], [near[0][:2]])[1][0])
        gap = max(gap, near[0][2])
        ang = max(ang, math.degrees(math.asin(min(1.0, float(np.linalg.norm(np.cross(n, m)))))))
    lv = "G1" if gap <= scn.surfcore_tol_position and ang <= scn.surfcore_tol_angle else "G0" if gap <= scn.surfcore_tol_position else "-"
    return f"{lv} ({ang:.3g} deg)"


def joined_profiles(sc, spec, curves):
    """The profile curves of a PROFILEBLEND history (world CurveT in spec["curves"]' order): each chain joined into one."""
    if not spec.get("chains"):
        return list(curves)
    from .curveedit import _reverse_curve
    from .surfopts import join_exact
    cmap = dict(zip(spec["curves"], curves))
    return [join_exact(sc, [_reverse_curve(cmap[n]) if r else cmap[n] for n, r in ch]) for ch in spec["chains"]]


def continuity_note(sc, a, b, S, only=None):
    """'G1 (0 deg), G1 (0 deg)': the blend's continuity to both sides (surface name, edge); only: that side (V0 / V1)."""
    from .surftools import surface_world
    from .trimedge import is_trim, level
    out = []
    scn = bpy.context.scene                     # the scene's tolerances (the core's default gap is a number of units)
    tol = (scn.surfcore_tol_position, scn.surfcore_tol_angle, scn.surfcore_tol_curv / 100.0)
    for (name, e), side in ((a, "V0"), (b, "V1")):
        if only and side != only:
            continue
        try:
            lv = level(name, e, S, side) if is_trim(e) else sc.surface_continuity(surface_world(name), e, S, side, 50, *tol)
            out.append(f"{lv[0]} ({lv[2]:.3g} deg)")
        except ValueError:
            pass
    return ", ".join(out)


CLASSES = (SURFCORE_OT_profile_blend,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
