# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi Blend for holes with 3 or more sides (2: multiblend_two.py): one four-sided degree-4 Bezier patch per corner of the hole (Alias:
degree 4), all meeting at a star point in the middle. The patches start as Coons patches between the hole's border and
straight seams; multiblend_g2.refine then makes them tangent to the surroundings and to each other.

Patch i sits at corner C_i (where side i-1 ends and side i starts): its edge v = 0 is the first half of
side i (C_i -> M_i), its edge u = 0 the second half of side i-1 (C_i -> M_(i-1)), and its inner edges
run from the side midpoints to the star point.
"""

import numpy as np

DEG = 4
N = DEG + 1
G2_DEG, INNER_DEG = 7, 5         # Alias: Seam Continuity G2; Inner Curvature with G1 seams
MAX_DEG = 9


def plain_degree(n):
    """The patches' degree with G1 seams (Alias 2027.1: 4 for three and five sides, 5 for four)."""
    return 5 if n == 4 else DEG


CHAIN_ANGLE = 1.0                # Chain Select: edges that run on into each other within this angle are one side


class Side:
    """One side of the hole: its curve and the surfaces it lies on (none: a free curve, only met). edge: "U0" ... when
    the side is one whole surface edge."""

    def __init__(self, curve, on=(), edge=None, narrow=1e-6):
        self.curve, self.on, self.edge, self.narrow, self._tip = curve, list(on), edge, narrow, None

    @staticmethod
    def of(x):
        """x: a Side, or a (SurfT, edge) (edge None: no curve)."""
        if isinstance(x, Side):
            return x
        if x[1] is None:
            return Side(None, [x[0]])
        from .edges import edge_curve
        return Side(edge_curve(*x), [x[0]], x[1].upper())

    def tip(self, sc):
        """Does the surface of this edge close to a point at one of the edge's ends: is it there less than `narrow` times as wide, in its own
        parameter, as in the middle (its own direction across the edge says nothing there: Alias' rule made of it gave surfaces that fold)?"""
        if self._tip is None:
            S, e = self.on[0], self.edge
            (a, b), (c, d) = ((float(k[q]), float(k[-q - 1])) for k, q in ((S[2], S[0]), (S[3], S[1])))
            at = lambda t: ({"U0": a, "U1": b}[e], c + (d - c) * t) if e[0] == "U" else (a + (b - a) * t, {"V0": c, "V1": d}[e])
            across = [float(np.linalg.norm(sc.surface_derivs(S, *at(t), 1)[e[0] == "U"][e[0] == "V"])) for t in (0.0, 0.5, 1.0)]
            self._tip = min(across[0], across[2]) < self.narrow * across[1]
        return self._tip

    def foot(self, sc, p):
        """(surface, u, v) of the surface nearest to p, or None."""
        best = None
        for S in self.on:
            u, v, d = sc.surface_closest(S, tuple(map(float, p)))
            if best is None or d < best[3]:
                best = (S, u, v, d)
        return best[:3] if best else None


def ends(crv):
    return np.array(crv[2][0], dtype=np.float64), np.array(crv[2][-1], dtype=np.float64)


def turned(c):
    """The curve run the other way."""
    return (c[0], [c[1][0] + c[1][-1] - x for x in reversed(c[1])], list(reversed(c[2])),
            None if c[3] is None else list(reversed(c[3])))


def end_tangent(sc, c, at_end):
    d = np.array(sc.curve_eval(c, float(c[1][-c[0] - 1] if at_end else c[1][c[0]]), 1)[1], dtype=np.float64)
    return d / (np.linalg.norm(d) or 1.0)


def chain_curve(sc, crvs):
    """Curves in order and direction, each starting where the one before ends, as one curve: the pieces exact, each
    over its length in the parameter, joined with full knots."""
    deg = max(c[0] for c in crvs)
    size = sum(float(np.linalg.norm(np.ptp(np.array(c[2], dtype=np.float64), axis=0))) for c in crvs)
    knots, pts, wts, at = [0.0] * (deg + 1), [], [], 0.0
    for c in crvs:
        if c[0] < deg:
            c, _dev = sc.curve_change_degree(c, deg)
        a, b = float(c[1][deg]), float(c[1][-deg - 1])
        Q = np.array([sc.curve_eval(c, float(t), 0)[0] for t in np.linspace(a, b, 65)])
        L = float(np.linalg.norm(np.diff(Q, axis=0), axis=1).sum()) / size
        if L <= 0.0:
            raise ValueError("an edge has no length")
        w = [1.0] * len(c[2]) if c[3] is None else [float(x) for x in c[3]]
        f = wts[-1] / w[0] if wts else 1.0
        P, w = [np.array(q, dtype=np.float64) for q in c[2]], [x * f for x in w]
        if pts:
            pts[-1] = 0.5 * (pts[-1] + P[0])
            P, w = P[1:], w[1:]
        pts, wts = pts + P, wts + w
        knots += [at + (float(x) - a) / (b - a) * L for x in c[1][deg + 1:-deg - 1]] + [at + L] * deg
        at += L
    knots.append(knots[-1])
    flat = max(wts) - min(wts) <= 1e-12 * max(wts)
    return deg, knots, [tuple(map(float, p)) for p in pts], None if flat else wts


def loop_order(crvs):
    """The curves as a loop round the hole, from the first one on: [(index, run the other way?)]."""
    order, rest = [(0, False)], list(range(1, len(crvs)))
    tail = ends(crvs[0])[1]
    while rest:
        near = lambda q: [float(np.linalg.norm(e - tail)) for e in ends(crvs[q])]
        j = min(rest, key=lambda q: min(near(q)))
        rev = near(j)[1] < near(j)[0]
        tail = ends(crvs[j])[0 if rev else 1]
        order.append((j, rev))
        rest.remove(j)
    if len(crvs) == 2 and np.linalg.norm(ends(crvs[0])[1] - tail) < np.linalg.norm(ends(crvs[0])[0] - tail):
        order[1] = (order[1][0], not order[1][1])
    return order


def chained(sc, sides, angle=CHAIN_ANGLE):
    """Alias' Chain Select: the sides (any order) with those that run on into each other (tangent) put together, in
    loop order. The sides as they are when fewer than three corners would be left."""
    sides = [Side.of(x) for x in sides]
    if len(sides) < 4:
        return sides
    order = loop_order([x.curve for x in sides])
    run = [turned(sides[j].curve) if rev else sides[j].curve for j, rev in order]
    n = len(run)
    cos = float(np.cos(np.radians(angle)))
    smooth = [float(end_tangent(sc, run[i - 1], True) @ end_tangent(sc, run[i], False)) >= cos for i in range(n)]
    corners = [i for i in range(n) if not smooth[i]]     # corner i: where side i starts
    if len(corners) == n or len(corners) < 3:
        return sides
    out = []
    for a, b in zip(corners, corners[1:] + [corners[0] + n]):
        part = [q % n for q in range(a, b)]
        if len(part) == 1:
            out.append(sides[order[part[0]][0]])
            continue
        on = []
        for q in part:
            on += [S for S in sides[order[q][0]].on if S not in on]
        out.append(Side(chain_curve(sc, [run[q] for q in part]), on))
    return out


def narrow_for(sides):
    """Side.tip's `narrow` for a new blend. Measured on holes of 2 to 4 sides, a neighbour getting narrower and narrower: by the surface's own direction
    the patches turned back on themselves from 0.4 (two sides) or 0.2 (three) of the width in the middle down; without it all were smooth."""
    return 0.45 if len(sides) == 2 else 0.3


def sides_of(sc, items, curves, surfs, chain=False, narrow=1e-6):
    """The sides from what was picked: ["E", surface index, edge] a surface's edge, ["C", curve index, surface index or
    -1] a curve (on that surface, else free). chain: Chain Select. narrow: Side.tip (histories since 2026-12-27: narrow_for)."""
    from .edges import edge_curve
    out = []
    for kind, i, x in items:
        if kind == "E":
            out.append(Side(edge_curve(surfs[i], x), [surfs[i]], x.upper(), narrow))
        else:
            out.append(Side(curves[i], [surfs[x]] if x >= 0 else []))
    return chained(sc, out) if chain else out


def corner_gap(sides):
    """(the largest gap between a side's end and the next side, the shortest side's chord)."""
    crvs = [Side.of(x).curve for x in sides]
    run = [turned(crvs[j]) if rev else crvs[j] for j, rev in loop_order(crvs)]
    gap = max(float(np.linalg.norm(ends(run[i - 1])[1] - ends(run[i])[0])) for i in range(len(run)))
    return gap, min(float(np.linalg.norm(np.subtract(*ends(c)))) for c in run)


def border_gap(sc, sides, patches, n=21):
    """The largest distance between the patches' outer edges and the sides."""
    worst = 0.0
    crvs = [Side.of(x).curve for x in sides]
    for P in patches:
        for t in np.linspace(0.0, 1.0, n):
            for uv in ((float(t), 0.0), (0.0, float(t))):
                q = sc.surface_eval(P, [uv])[0][0]
                worst = max(worst, min(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(q))[1]) - q))
                                       for c in crvs))
    return worst


def split_param(sc, crv, split="PARAMETER", at=0.5):
    """Where a side is split (Alias' Edge Split Type): the middle of its parameter range (Parameter, Alias'
    default), the middle of its arc length (Arc Length), the middle of the integral of sqrt(curvature) over its
    length (Flexure, measured in Alias: more bent parts count more; a straight side: its arc length), or the fraction
    `at` of its arc length (User Defined: Alias drags a handle on the edge)."""
    d, k = crv[0], crv[1]
    a, b = float(k[d]), float(k[-d - 1])
    if split not in ("ARC_LENGTH", "FLEXURE", "USER"):
        return 0.5 * (a + b)
    if split == "FLEXURE":
        ts = np.linspace(a, b, 2001)
        D1, D2 = (np.array([sc.curve_eval(crv, float(t), o)[o] for t in ts], dtype=np.float64) for o in (1, 2))
        # sqrt(k) ds = sqrt(|C' x C''| / |C'|) dt
        f = np.sqrt(np.linalg.norm(np.cross(D1, D2), axis=1) / np.maximum(np.linalg.norm(D1, axis=1), 1e-300))
        s = np.concatenate([[0.0], np.cumsum(0.5 * (f[1:] + f[:-1]))])
        if s[-1] * (ts[1] - ts[0]) > 0.02:                        # (a straight side: below)
            return float(np.interp(0.5 * s[-1], s, ts))
    frac = 0.5 if split in ("ARC_LENGTH", "FLEXURE") else min(0.95, max(0.05, float(at)))
    ts = np.linspace(a, b, 401)
    P = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in ts], dtype=np.float64)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return float(np.interp(frac * s[-1], s, ts))


def _split_half(sc, crv, first, split="PARAMETER", at=0.5, deg=DEG):
    """The first or second part (Edge Split Type: by parameter, arc length or a fraction of it) of a curve, as
    degree-deg Bezier CVs."""
    a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
    u = (split_param(sc, crv, split, at) - a) / (b - a)
    near = min(((float(x) - a) / (b - a) for x in crv[1]), key=lambda x: abs(x - u))      # (a knot there: exactly on it)
    half = sc.curve_split(crv, near if abs(near - u) < 1e-9 else u)[0 if first else 1]
    if half[0] < deg:
        half, _dev = sc.curve_change_degree(half, deg)
    P = np.array(half[2], dtype=np.float64)
    rational = half[3] is not None and max(half[3]) - min(half[3]) > 1e-12 * max(half[3])
    if len(P) != deg + 1 or rational:
        # more than one span (or rational): refit as one Bezier through samples (approximate)
        ts = np.linspace(half[1][half[0]], half[1][-half[0] - 1], 41)
        Q = np.array([sc.curve_eval(half, float(t), 0)[0] for t in ts])
        from math import comb
        s = np.linspace(0, 1, 41)
        B = np.stack([comb(deg, i) * s ** i * (1 - s) ** (deg - i) for i in range(deg + 1)], 1)
        # the ends and the directions there kept (the two halves meet without a kink), the rest by least squares
        T = [np.array(sc.curve_eval(half, float(t), 1)[1], dtype=np.float64) for t in (ts[0], ts[-1])]
        T = [t / (np.linalg.norm(t) or 1.0) for t in T]
        rhs = Q - np.outer(B[:, 0] + B[:, 1], Q[0]) - np.outer(B[:, -1] + B[:, -2], Q[-1])
        A = np.zeros((3 * len(s), 2 + 3 * (deg - 3)))
        A[:, 0], A[:, 1] = np.outer(B[:, 1], T[0]).reshape(-1), np.outer(B[:, -2], -T[1]).reshape(-1)
        for j in range(deg - 3):
            for c in range(3):
                A[c::3, 2 + 3 * j + c] = B[:, 2 + j]
        x = np.linalg.lstsq(A, rhs.reshape(-1), rcond=None)[0]
        P = np.vstack([Q[0], Q[0] + x[0] * T[0], x[2:].reshape(-1, 3), Q[-1] - x[1] * T[1], Q[-1]])
    return P


def side_frame(sc, side, p, plane):
    """At a point p of a side the two directions (columns) its neighbours' tangents are written in: the surrounding
    surface's own, across the side and along it. plane: the hole's normal (for a free curve)."""
    at = side.foot(sc, p)
    if at and side.edge and not side.tip(sc):
        D = sc.surface_derivs(*at, 1)
        across, along = (D[1][0], D[0][1]) if side.edge.startswith("U") else (D[0][1], D[1][0])
        return np.array([across, along], dtype=np.float64).T
    # several surfaces, a curve on a surface, a free curve or an edge that ends in the surface's tip: along the side, and square to it in the surface
    # (a free curve: in the hole's plane)
    along = np.array(sc.curve_eval(side.curve, sc.curve_closest(side.curve, tuple(map(float, p)))[0], 1)[1])
    along = along / (np.linalg.norm(along) or 1.0)
    nrm = np.array(sc.surface_eval(at[0], [at[1:]])[1][0]) if at else plane
    across = np.cross(nrm, along)
    return np.array([across / (np.linalg.norm(across) or 1.0), along]).T


def star_rule(sc, around, first, second, cut, shape_factor=1.0, cross_variation=False):
    """Alias' automatic star point and seams (measured, alias_check/MULTI_BLEND_2027.md). around: the sides (Side) in
    loop order; first / second: the sides' halves (C_i -> M_i -> C_(i+1)); cut: where M_i lies in side i's parameter
    range (0..1). Returns (star, M, out, into):
    into[i], the seam's tangent where it leaves side i at M_i: the neighbouring sides' tangents at the side's two ends,
    written in the surrounding surface's own two directions there, averaged and taken at M_i; the part across the side
    x 1 / (2 sin^2(pi / n)) (Cross Variation, G2 seams: the part along it instead); star = the mean of M_i + s / 2 into_i (s: Shape Factor);
    out[i], the seam's tangent at the star point: what of (2 M_i + s into_i) / (2 - s) turns once around it."""
    n = len(around)
    s = min(1.9, float(shape_factor))
    M = np.array([f[-1] for f in first], dtype=np.float64)
    grow = 1.0 / (2.0 * np.sin(np.pi / n) ** 2)
    grow, grow_along = (1.0, grow) if cross_variation else (grow, 1.0)
    into = np.zeros((n, 3))
    half_speed = []                                     # the sides' tangents at their ends, over half their parameter range
    for x in around:
        c = x.curve
        a, b = float(c[1][c[0]]), float(c[1][-c[0] - 1])
        d0, d1 = (np.array(sc.curve_eval(c, t, 1)[1], dtype=np.float64) * 0.5 * (b - a) for t in (a, b))
        e0, e1 = (float(np.linalg.norm(e - first[len(half_speed)][0])) for e in ends(c))
        fwd = e0 <= e1
        half_speed.append((d0, d1) if fwd else (-d1, -d0))
    plane = np.linalg.svd(M - M.mean(axis=0))[2][2]
    for i, side in enumerate(around):
        def frame(p):
            return side_frame(sc, side, p, plane)
        j = (i + 1) % n
        back, on = -half_speed[i - 1][1], half_speed[j][0]       # at C_i the side before, at C_(i+1) the next side
        a, b = (np.linalg.lstsq(frame(p), w, rcond=None)[0] for p, w in ((first[i][0], back), (second[i][-1], on)))
        c = 0.5 * (a + b)
        into[i] = frame(M[i]) @ (grow * c[0], grow_along * (c[1] + (2.0 * cut[i] - 1.0) * (b - a)[1]))
    star = M.mean(axis=0) + 0.5 * s * into.mean(axis=0)
    turn = np.array([[np.cos(2.0 * np.pi * (i - j) / n) for j in range(n)] for i in range(n)]) * 2.0 / n
    return star, M, turn @ (2.0 * M + s * into) / (2.0 - s), into


def seam_curves(sc, around, star, M, out, into):
    """Alias' seams with Seam Continuity G2 (measured, alias_check/MULTI_BLEND_2027.md), degree 5 CVs from the star point
    to M_i. Their ends and tangents are star_rule's. The second derivative at the side: the surrounding surface's in the
    direction into_i. At the star point: of the second derivatives of the cubics with the same ends the parts that turn
    0 and 2 times once around it, and of the tangents the part that turns once x -c (1 - 2 c) / (1 - c), c = cos(2 pi / n)
    (five sides; three sides have no such part, four a factor of 0)."""
    n = len(around)
    start, end = out, -into                                 # (both as derivatives from the star point outward)
    F = np.fft.fft(6.0 * (M - star) - 4.0 * start - 2.0 * end, axis=0)
    T, c = np.fft.fft(start, axis=0), np.cos(2.0 * np.pi / n)
    keep = {0, 2 % n, -2 % n}
    for q in range(n):
        if q not in keep:
            F[q] = -c * (1.0 - 2.0 * c) / (1.0 - c) * T[q] if q in (1, n - 1) else 0.0
    bend = np.fft.ifft(F, axis=0).real
    res = []
    for i, sd in enumerate(around):
        at = sd.foot(sc, M[i])
        if at:
            D = [[np.array(x, dtype=np.float64) for x in r] for r in sc.surface_derivs(*at, 2)]
            a, b = np.linalg.lstsq(np.stack([D[1][0], D[0][1]], 1), into[i], rcond=None)[0]
            side = a * a * D[2][0] + 2.0 * a * b * D[1][1] + b * b * D[0][2]
        else:                                           # a free curve: as the cubic with these ends
            side = 6.0 * (star - M[i]) + 2.0 * start[i] + 4.0 * end[i]
        p1, p4 = star + start[i] / 5.0, M[i] - end[i] / 5.0
        res.append(np.array([star, p1, 2.0 * p1 - star + bend[i] / 20.0, 2.0 * p4 - M[i] + side / 20.0, p4, M[i]]))
    return res


_last = {}                       # the last solved hole: the history asks for its patches one by one


def patches_of(sc, masters, **options):
    """multi_blend_n, the last result kept."""
    key = repr(([(x.curve, x.on, x.edge, x.narrow) if isinstance(x, Side) else x for x in masters], sorted(options.items())))
    if _last.get("key") != key:
        _last.update(key=key, value=multi_blend_n(sc, masters, **options))
    return _last["value"]


def multi_blend_n(sc, masters, split="PARAMETER", star_height=0.0, star_shift=(0.0, 0.0), star_view=None, split_at=None,
                  seam_g2=False, edge_g2=False, shape_factor=1.0, inner_g2=False, cross_variation=False, tol=None, two_g2=False):
    """masters: the sides ((SurfT, edge) or Side), in any order. Returns the patches (SurfT list) and the star point.
    tol: the degree goes up (at most 9) until the patches' borders are within it of the sides.
    split: Alias' Edge Split Type (PARAMETER / ARC_LENGTH);
    star_height: Alias' Star Point Modification Normal (the automatic star point moved this far along its normal,
    toward the side the surrounding surfaces' normals face; 0 = Automatic); star_shift: Star Point Modification
    Planar (the star point moved within its tangent plane: along the direction to the first side's middle, and
    square to it (normal x that direction)); star_view: Star Point Modification View (a view direction: star_shift
    then moves it along the view's horizontal and vertical instead); split_at: Edge Split Type User Defined, the
    seam's place on each side (in the order given) as a fraction of its arc length from where it starts;
    seam_g2 / edge_g2: curvature continuous across the seams (multiblend_g2, degree 7 as Alias) / to the surroundings;
    inner_g2: Alias' Inner Curvature (degree 5); shape_factor: scales the star point's height (star_rule);
    cross_variation: Alias' Cross Variation, with G2 seams only (with G1 seams Alias' result changes by < 0.5 mm);
    two_g2: edge_g2 for a hole with two sides (its own name: histories of before it hold edge_g2 there without effect)."""
    from .multiblend_g2 import elevate, refine
    masters = [Side.of(x) for x in masters]
    n = len(masters)
    if n == 2:                                          # (the other options are not known for two sides)
        from .multiblend_two import curved, multi_blend_two
        made, stars = multi_blend_two(sc, masters, tol)
        return (curved(sc, masters, made) if two_g2 else made), stars
    if n < 2:
        raise ValueError("two or more sides are needed")
    order = loop_order([x.curve for x in masters])
    sides, at = [], []
    for j, rev in order:
        f = float(split_at[j]) if split_at is not None and j < len(split_at) else 0.5
        sides.append(turned(masters[j].curve) if rev else masters[j].curve)
        at.append(1.0 - f if rev else f)
    masters = [masters[j] for j, _rev in order]
    raised, plain = 0, plain_degree(n)                  # raised: the degree for sides a Bezier of the usual one cannot follow
    if tol:
        usual = (G2_DEG if n == 3 else G2_DEG - 1) if seam_g2 else INNER_DEG if inner_g2 else plain
        for c, f in zip(sides, at):
            t = split_param(sc, c, split, f)
            for half, (x, y) in ((True, (float(c[1][c[0]]), t)), (False, (t, float(c[1][-c[0] - 1])))):
                q = max(usual, raised)
                Q = [np.array(sc.curve_eval(c, float(x + (y - x) * r), 0)[0]) for r in np.linspace(0.0, 1.0, 41)]
                while q < MAX_DEG:
                    B = np.array(_split_half(sc, c, half, split, f, q))
                    z = (q, [0.0] * (q + 1) + [1.0] * (q + 1), [tuple(map(float, p)) for p in B], None)
                    if max(float(np.linalg.norm(np.array(sc.curve_closest(z, tuple(p))[1]) - p)) for p in Q) <= tol:
                        break
                    q += 1
                raised = max(raised, q if q > usual else 0)
    first = [_split_half(sc, c, True, split, f) for c, f in zip(sides, at)]     # C_i -> M_i
    second = [_split_half(sc, c, False, split, f) for c, f in zip(sides, at)]   # M_i -> C_(i+1)
    cut = []
    for c, f in zip(sides, at):
        a, b = float(c[1][c[0]]), float(c[1][-c[0] - 1])
        cut.append((split_param(sc, c, split, f) - a) / (b - a))
    star, M, out, into = star_rule(sc, masters, first, second, cut, shape_factor, cross_variation and seam_g2)
    seams = []
    for i in range(n):                     # M_i -> star: a cubic, as DEG CVs
        c = np.array([M[i], M[i] + into[i] / 3.0, star + out[i] / 3.0, star])
        while len(c) < N:
            c = elevate(c, len(c))
        seams.append(c)
    # start shape: bilinear Coons patches
    P0 = []
    for i in range(n):
        A = first[i]                       # v = 0 row, u = 0..1
        Bc = second[(i - 1) % n][::-1]     # u = 0 column, v = 0..1 (C_i -> M_(i-1))
        G = np.zeros((N, N, 3))
        G[:, 0] = A
        G[0, :] = Bc
        G[-1, :] = seams[i]
        G[:, -1] = seams[(i - 1) % n]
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

    def borders(deg):
        return ([_split_half(sc, c, True, split, f, deg) for c, f in zip(sides, at)],
                [_split_half(sc, c, False, split, f, deg) for c, f in zip(sides, at)])
    around = masters
    star_moved = abs(star_height) > 0 or any(abs(float(x)) > 0 for x in star_shift)
    Ps = P0
    if star_moved or not (seam_g2 or edge_g2 or inner_g2):          # (G2 from the start shape: nearer to Alias)
        Ps = refine(sc, P0, around, borders, seam_g2=False, deg=plain, star=star, ends=(out, into))
    if star_moved:
        nrm = star_normal(Ps)
        up = np.zeros(3)                        # the side the surrounding surfaces' normals face
        for x, m in zip(masters, M):
            f = x.foot(sc, m)
            if f:
                up += np.array(sc.surface_eval(f[0], [f[1:]])[1][0])
        if float(nrm @ up) < 0:
            nrm = -nrm
        star = Ps[0][-1, -1] + star_height * nrm
        e1 = np.asarray(M[0], dtype=np.float64) - Ps[0][-1, -1]
        e1 = e1 - nrm * float(e1 @ nrm)
        if star_view is not None and any(abs(float(x)) > 0 for x in star_shift):
            vd = np.asarray(star_view, dtype=np.float64)
            vd /= np.linalg.norm(vd) or 1.0
            up0 = np.array([0.0, 0.0, 1.0]) if abs(vd[2]) < 0.999 else np.array([0.0, 1.0, 0.0])
            right = np.cross(up0, vd)
            right /= np.linalg.norm(right)
            up = np.cross(vd, right)
            star = star + float(star_shift[0]) * right + float(star_shift[1]) * up
        elif np.linalg.norm(e1) > 1e-15 and any(abs(float(x)) > 0 for x in star_shift):
            e1 /= np.linalg.norm(e1)
            star = star + float(star_shift[0]) * e1 + float(star_shift[1]) * np.cross(nrm, e1)
        Ps = refine(sc, Ps, around, borders, seam_g2=False, deg=plain, star=star, ends=(out, into))
    hold = None
    if seam_g2 and not star_moved:
        hold = [elevate(c[::-1], raised or (G2_DEG if n == 3 else G2_DEG - 1)) for c in seam_curves(sc, masters, star, M, out, into)]
    if seam_g2 or edge_g2 or inner_g2 or raised:
        Ps = refine(sc, Ps, around, borders, seam_g2 or inner_g2, edge_g2, star=star, ends=(out, into),
                    seams=hold, deg=raised or ((G2_DEG if n == 3 else G2_DEG - 1) if seam_g2 else INNER_DEG if inner_g2
                                              else plain))
    res = []
    for i in range(n):
        G = Ps[i]
        d, m = G.shape[0] - 1, G.shape[0]
        kn = [0.0] * m + [1.0] * m
        res.append((d, d, kn, kn, m, m, [tuple(map(float, p)) for p in G.reshape(-1, 3)], None))
    return res, res[0][6][-1]
