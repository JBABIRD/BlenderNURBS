# SPDX-License-Identifier: GPL-3.0-or-later
"""FDesign's maths (fdesign.py): points carried from reference surfaces to modified reference surfaces, and curves and surfaces fitted to the
carried points. Numpy and the Rust core only, no Blender.

A point p has its foot on the reference S at (s, t) (both ranges taken as 0..1) and goes with the modified reference T:
    Rotation on    p = S + a Su + b Sv + c n   ->   T + a Tu + b Tv + c m     (n, m the unit normals; a, b are 0 at a true foot)
    Rotation off   p                           ->   p + T - S
Factor f puts S + f (T - S) in the place of T. Beyond a reference's edge both surfaces go on with their own curvature, which fades out
(`_ahead`): the same continuation on both, so an unchanged reference changes nothing there either, and there is no kink at the edge.

With several pairs each point goes with the reference patch nearest to it. Off the surface, where two patches are about equally near
(the wedge outside a corner, the middle plane inside one), their results are blended, over a width that shrinks to nothing on the surface and
where the patches run smoothly into each other.

The move of a point depends on its place alone, so what met before meets afterwards as far as each surface follows the exact shape: each is
fitted within `tol`, its degree raised as far as needed; where the highest degree is not enough knots are added, one at a time where the error
is, at the reference's own knot lines first, moved and taken out again as far as possible (`build`, `Lines`). A fit is made on the moves of the points, not on
their places: what does not move keeps its CVs, a translation or a turn is exact and raises nothing. Corners are exact, edges are fitted from
their own points alone, and neighbours that share a whole edge get the same structure along it (`groups`): the same edge to the last digit."""
import functools
import math

import numpy as np

from . import dense

FADE = 0.25             # how far the curvature goes on beyond an edge, as a part of the reference's range
BLEND = 0.5             # patches whose distances differ by less than this part of the smaller one are blended
TOP_DEGREE = 15         # the core's evaluation, the display and the IGES / STEP files work up to here (measured; the core stops at 17)
HALVED = 4              # spans of closed directions are halved at most so many times
SMOOTHNESS = (2,)       # added knots are curvature continuous; (2, 1): only tangent continuous ones on lines of the reference as well (measured:
                        # 148 spans added in place of 160, for curvature steps inside the surfaces)
SHORTEST = 0.01         # no added span is shorter than this part of the range
SHARE = 0.9             # the part of the tolerance each direction starts with (both add up)
MOST_ADDED = 31         # knots added to one direction (so many only where Max. Degree is low)
MOST_CVS = 4000         # a surface with so many CVs gets no more spans
ANGLE = 0.04            # surfaces in smooth joints: the largest error of their normals, in degrees
SMOOTH = 0.1            # a joint counts as smooth within this angle (as Feature Modifier)
OPPOSITE = {"U0": "U1", "U1": "U0", "V0": "V1", "V1": "V0"}


def core():
    from . import sc
    return sc


def _dot(x, y):
    return np.einsum("...k,...k->...", x, y)


# --------------------------------------------------------------------------- splines

def basis(k, d, ts, order=0):
    """B-spline basis (order + 1, len(ts), CVs): values and derivatives at ts, which lie in the range of the knots."""
    k, ts = np.asarray(k, dtype=np.float64), np.atleast_1d(np.asarray(ts, dtype=np.float64))
    n = len(k) - d - 1
    at = np.clip(np.searchsorted(k, ts, side='right') - 1, d, n - 1)
    while ((k[at + 1] <= k[at]) & (at > d)).any():          # (the last span at the end of the range; never one of no length)
        at = at - ((k[at + 1] <= k[at]) & (at > d))
    N = [np.zeros((len(ts), len(k) - 1))]
    N[0][np.arange(len(ts)), at] = 1.0

    def over(q):                                            # 1 / (k[i + q] - k[i])
        a = k[q:] - k[:len(k) - q]
        return np.where(a > 0, 1.0 / np.where(a > 0, a, 1.0), 0.0)
    for q in range(1, d + 1):
        m, h, L = len(k) - 1 - q, over(q), N[-1]
        N.append((ts[:, None] - k[:m]) * h[:m] * L[:, :m] + (k[q + 1:q + 1 + m] - ts[:, None]) * h[1:m + 1] * L[:, 1:m + 1])
    out = np.zeros((order + 1, len(ts), n))
    out[0] = N[d]
    for r in range(1, min(order, d) + 1):                   # (the derivative of degree q from the two of degree q - 1, r times)
        X = N[d - r]
        for q in range(d - r + 1, d + 1):
            m, h = len(k) - 1 - q, over(q)
            X = q * (X[:, :m] * h[:m] - X[:, 1:m + 1] * h[1:m + 1])
        out[r] = X
    return out


def span(k, d):
    return float(k[d]), float(k[len(k) - d - 1])


# --------------------------------------------------------------------------- where points go

def _ahead(x):
    """[value, first, second derivative] of the four functions 1, x, q(x), c(x) by which position, tangent, curvature and its change at an edge
    go on over the distance x: q = x^2 / 2 and c = x^3 / 6 there (up to the fifth power: a jump would cost what lies across the edge a span),
    their second derivatives fade out over FADE, later both run straight on."""
    a, f = np.abs(x), FADE / 4.0
    y = a / f
    e, term, total, P = np.exp(-y), np.ones_like(a), np.zeros_like(a), []
    for i in range(7):                                      # P[n] = 1 - exp(-y) (1 + y + ... + y^(n-1) / (n-1)!)
        total = total + term
        term = term * y / (i + 1)
        P.append(1.0 - e * total)
    P4, P5, P6, P7 = P[3:7]
    w = 1.0 - P4
    one, nil, way = np.ones_like(a), np.zeros_like(a), np.where(x < 0, -1.0, 1.0)
    return [[one, x, f * f * (0.5 * y * y * w + 4.0 * y * P5 - 10.0 * P6), way * f ** 3 * (y ** 3 / 6.0 * w + 10.0 * y * P6 - 40.0 * P7)],
            [nil, one, way * f * (y * w + 4.0 * P5), f * f * (0.5 * y * y * w + 10.0 * P6)], [nil, nil, w, x * w]]


class Sheet:
    """A reference surface over 0..1 x 0..1."""

    def __init__(self, S):
        du, dv, ku, kv, nu, nv, P, w = S
        self.S, self.du, self.dv, self.ku, self.kv = S, du, dv, ku, kv
        self.u, self.v = span(ku, du), span(kv, dv)
        P = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
        W = np.ones((nu, nv)) if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
        self.size = float(np.linalg.norm(np.ptp(P.reshape(-1, 3), axis=0)))
        if not (self.u[1] > self.u[0] and self.v[1] > self.v[0] and self.size > 0):
            raise ValueError("a reference surface has no area")
        self.H = np.dstack([P * W[..., None], W])
        self.rational = np.ptp(W) > 1e-12 * abs(W).max()
        s, t = (x.ravel() for x in np.meshgrid(np.linspace(0.03, 0.97, 9), np.linspace(0.03, 0.97, 9)))
        D = self.at(s, t, 1)
        if np.linalg.norm(np.cross(D[1, 0], D[0, 1]), axis=1).max() <= 1e-9 * self.size ** 2:      # (squeezed into a line: it has no normal)
            raise ValueError("a reference surface has no area")

    def at(self, s, t, order=2):
        """The derivatives [i][j] (i, j up to order) at s, t, which lie in 0..1."""
        (u0, u1), (v0, v1) = self.u, self.v
        Bu, Bv = basis(self.ku, self.du, u0 + s * (u1 - u0), order), basis(self.kv, self.dv, v0 + t * (v1 - v0), order)
        n = order + 1
        A = np.empty((n, n, len(s), 4))
        for i in range(n):
            X = np.einsum("ma,abk->mbk", Bu[i], self.H) * (u1 - u0) ** i
            for j in range(n):
                A[i, j] = np.einsum("mbk,mb->mk", X, Bv[j]) * (v1 - v0) ** j
        if not self.rational:
            return A[..., :3] / A[0, 0][:, 3:]
        D = np.empty((n, n, len(s), 3))
        for i in range(n):
            for j in range(n):
                x = A[i, j][:, :3].copy()
                for a in range(i + 1):
                    for b in range(j + 1):
                        if a or b:
                            x -= math.comb(i, a) * math.comb(j, b) * A[a, b][:, 3:] * D[i - a, j - b]
                D[i, j] = x / A[0, 0][:, 3:]
        return D

    def ahead(self, st, which):
        """The derivatives (p, q) of the surface, continued beyond its edges, at (s, t): {(p, q): vectors}."""
        out, a = {q: np.empty((len(st), 3)) for q in which}, np.clip(st, 0.0, 1.0)
        far = (st != a).any(axis=1)
        for on, order in ((~far, 2), (far, 3)):
            if on.any():
                D = self.at(a[on, 0], a[on, 1], order)
                if order == 3:
                    ea, eb = _ahead(st[on, 0] - a[on, 0]), _ahead(st[on, 1] - a[on, 1])
                for p, q in which:
                    out[p, q][on] = D[p, q] if order == 2 else sum((ea[p][i] * eb[q][j])[:, None] * D[i, j] for i in range(p, 4) for j in range(q, 4))
        return out

    def feet(self, P):
        """(s, t) of the closest points on the surface itself, the distances and the normals there."""
        near = core().face_closest_many(self.S, [], [tuple(p) for p in P.tolist()])
        st = np.array([[(c[0] - self.u[0]) / (self.u[1] - self.u[0]), (c[1] - self.v[0]) / (self.v[1] - self.v[0])] for c in near])
        return np.clip(st, 0.0, 1.0), np.array([c[3] for c in near]), np.array([c[4] for c in near])


ORDERS = [(p, q) for p in range(3) for q in range(3 - p)]


def onto(sheet, P, start=None):
    """The feet (s, t) of P on the continued surface: Newton from the closest points of the surface itself."""
    st0 = sheet.feet(P)[0] if start is None else start
    st, f0, step = st0.copy(), np.full(len(P), np.inf), np.zeros_like(st0)
    st0 = st0.copy()
    on = np.arange(len(P))
    tiny = 1e-30 * sheet.size ** 2
    for _ in range(60):
        X = sheet.ahead(st[on], ORDERS)
        r = X[0, 0] - P[on]
        f = _dot(r, r)
        good = f <= f0[on] * (1.0 + 1e-12) + tiny
        E, F, G = _dot(X[1, 0], X[1, 0]), _dot(X[1, 0], X[0, 1]), _dot(X[0, 1], X[0, 1])
        h = np.array([[E + _dot(r, X[2, 0]), F + _dot(r, X[1, 1])], [F + _dot(r, X[1, 1]), G + _dot(r, X[0, 2])]]).transpose(2, 0, 1)
        tr, det = h[:, 0, 0] + h[:, 1, 1], h[:, 0, 0] * h[:, 1, 1] - h[:, 0, 1] ** 2
        bad = ~((det > 1e-10 * tr * tr) & (tr > 0))         # (beyond the centre of curvature: without the curvature)
        h[bad] = np.array([[E, F], [F, G]]).transpose(2, 0, 1)[bad]
        h += (1e-14 * (E + G) + 1e-300)[:, None, None] * np.eye(2)
        new = -np.linalg.solve(h, np.stack([_dot(r, X[1, 0]), _dot(r, X[0, 1])], axis=1)[..., None])[..., 0]
        new *= np.minimum(1.0, 0.5 / np.maximum(np.abs(new).max(axis=1), 1e-300))[:, None]
        yes = on[good]
        st0[yes], f0[yes], step[yes] = st[yes], f[good], new[good]
        step[on[~good]] *= 0.5                              # (a step that led away: half of it)
        st[on] = np.clip(st0[on] + step[on], -8.0, 9.0)
        on = on[np.abs(st[on] - st0[on]).max(axis=1) > 1e-13]
        if not len(on):
            break
    return st0


def _normals(at, st, X, Y):
    n = np.cross(X, Y)
    ln = np.linalg.norm(n, axis=1)
    flat = ln <= 1e-9 * max(np.linalg.norm(X, axis=1).max() * np.linalg.norm(Y, axis=1).max(), 1e-300)
    if flat.any():                                          # a pole: the normal from close by
        a = np.clip(st[flat], 0.0, 1.0)
        D = at(*(a + 1e-5 * (0.5 - a)).T)
        n[flat] = np.cross(D[1, 0], D[0, 1])
        ln = np.linalg.norm(n, axis=1)
    return n / np.maximum(ln, 1e-300)[:, None]


class Pair:
    """A reference and its modified reference."""

    def __init__(self, S, T, factor=1.0):
        self.a, self.b, self.factor = Sheet(S), Sheet(T), float(factor)

    def _new(self, s, t):
        return (1.0 - self.factor) * self.a.at(s, t) + self.factor * self.b.at(s, t)

    def moves(self, P, rotation=True, start=None):
        """How far each point goes with this pair."""
        st = self.st = onto(self.a, P, start)
        which = [(0, 0), (1, 0), (0, 1)]
        X, Y = self.a.ahead(st, which), self.b.ahead(st, which)
        move, dTu, dTv = (self.factor * (Y[q] - X[q]) for q in which)
        if not rotation:
            return move
        Su, Sv = X[1, 0], X[0, 1]
        n, m = _normals(self.a.at, st, Su, Sv), _normals(self._new, st, Su + dTu, Sv + dTv)
        r = P - X[0, 0]
        c = _dot(r, n)
        r = r - c[:, None] * n                              # (what a foot far outside leaves over, in the tangent plane)
        E, F, G, x, y = _dot(Su, Su), _dot(Su, Sv), _dot(Sv, Sv), _dot(r, Su), _dot(r, Sv)
        det = E * G - F * F
        ok = det > 1e-12 * E * G
        det = np.where(ok, det, 1.0)
        al, be = np.where(ok, (G * x - F * y) / det, 0.0), np.where(ok, (E * y - F * x) / det, 0.0)
        return move + al[:, None] * dTu + be[:, None] * dTv + c[:, None] * (m - n)


class Field:
    """Where every point of space goes: pairs [(S, T)], and edges that stay (Fixed)."""

    kinked = False                      # patches that meet at an angle: no number of spans follows the kink, none are added

    def __init__(self, pairs, rotation=True, factor=1.0, fixed=None):
        self.pairs = [Pair(S, T, factor) for S, T in pairs]
        self.rotation, self.fixed = rotation, fixed
        self.size = max(max(p.a.size, p.b.size) for p in self.pairs)

    def moves(self, P):
        P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
        self.feet = [np.full((len(P), 2), np.nan) for _ in self.pairs]          # (of these points, for `crossings`)
        if len(self.pairs) == 1:
            out = self.pairs[0].moves(P, self.rotation)
            self.feet[0] = self.pairs[0].st
        else:
            near = [p.a.feet(P) for p in self.pairs]
            d, n = np.array([x[1] for x in near]), np.array([x[2] for x in near])
            low, first = d.min(axis=0), n[d.argmin(axis=0), np.arange(len(P))]
            turn = np.linalg.norm(np.cross(n, first[None]), axis=2)             # (no blend where the patches run smoothly into each other)
            x = np.clip((d - low) / (BLEND * np.minimum(1.0, (turn / 0.5) ** 2) * low + 1e-9 * self.size), 0.0, 1.0)
            w = 1.0 - x ** 3 * (10.0 - 15.0 * x + 6.0 * x * x)
            w /= w.sum(axis=0)
            out = np.zeros_like(P)
            for p, (st, _d, _n), x, feet in zip(self.pairs, near, w, self.feet):
                on = x > 0
                if on.any():
                    out[on] += x[on, None] * p.moves(P[on], self.rotation, st[on])
                    feet[on] = p.st
        if self.fixed is not None:
            out *= self.fixed.share(P)[:, None]
        return out


# --------------------------------------------------------------------------- Alignment

def _turned(S, how):
    """The surface with U and V exchanged (how[0]), then U and V reversed (how[1], how[2])."""
    du, dv, ku, kv, nu, nv, P, w = S
    P = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    W = None if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    if how[0]:
        du, dv, ku, kv, nu, nv = dv, du, kv, ku, nv, nu
        P, W = P.transpose(1, 0, 2), None if W is None else W.T
    if how[1]:
        ku, P, W = [ku[0] + ku[-1] - x for x in reversed(ku)], P[::-1], None if W is None else W[::-1]
    if how[2]:
        kv, P, W = [kv[0] + kv[-1] - x for x in reversed(kv)], P[:, ::-1], None if W is None else W[:, ::-1]
    return (du, dv, list(ku), list(kv), nu, nv, [tuple(x) for x in P.reshape(-1, 3).tolist()], None if W is None else W.ravel().tolist())


def _after_turn(P, A):
    """What is left of the difference between two centred rows of points when P is turned onto A as well as it goes (sum of the squares)."""
    U, s, V = np.linalg.svd(P.T @ A)
    s = s * (1.0, 1.0, np.sign(np.linalg.det(U @ V)) or 1.0)          # (a turn, no mirroring)
    return max(0.0, float((P * P).sum() + (A * A).sum() - 2.0 * s.sum()))


CLEAR = 0.1             # one reading of the modified reference counts as the right one when what it leaves over is so much less


def aligned(S, T, own=None):
    """T with its U and V the way they run on S (and so its normal): of the eight ways the one with the least difference between the two
    surfaces at the same (s, t), wherever T has been moved to. A reference that was turned round looks much the same as one that runs the other
    way: it stays as it is when it fits S clearly better turned back than the other way round, or when its object was turned (own: T as it is
    without that turn). (T, what was done in words, is it in doubt?)"""
    g = np.linspace(0.0, 1.0, 9)
    s, t = (x.ravel() for x in np.meshgrid(g, g, indexing="ij"))

    def points(R):
        X = Sheet(R).at(s, t)[0, 0]
        return X - X.mean(axis=0)
    A, best = points(S), None
    size = float((A * A).sum())
    for how in [(x, a, b) for x in (0, 1) for a in (0, 1) for b in (0, 1)]:
        R = _turned(T, how) if any(how) else T
        P = points(R)
        e = float(((P - A) ** 2).sum())
        if best is None or e < best[0] * (1.0 - 1e-6) - 1e-18 * size:
            best = (e, how, R, P)
    x, a, b = best[1]
    if not any(best[1]):
        return T, "", False
    as_is, other = (_after_turn(p, A) + 1e-14 * size for p in (points(T), best[3]))
    if as_is < CLEAR * other or own is not None and float(((points(own) - A) ** 2).sum()) < 1.5 * best[0] + 1e-10 * size:
        return T, "", False
    said = (["U and V exchanged"] if x else []) + ([f"{' and '.join(n for n, on in (('U', a), ('V', b)) if on)} reversed"] if a or b else [])
    return best[2], ", ".join(said), not other < CLEAR * as_is


# --------------------------------------------------------------------------- Fixed Edges

class Fixed:
    """Edges that stay where they are: curves [(tuple, across)], across the distance to the other side of their patch. Every move fades to
    nothing toward them: over `reach`, or by itself over their patch (to the middle where another fixed edge lies on the other side).
    tangent: the tangent planes and curvatures along them stay as well."""

    def __init__(self, edges, tangent=False, reach=0.0):
        self.tangent = tangent
        n, X = len(edges), [curve_points(c) for c, _w in edges]
        size = max(float(np.linalg.norm(np.ptp(x, axis=0))) for x in X)
        ends = [[(x[0], x[1] - x[0]), (x[-1], x[-2] - x[-1])] for x in X]
        group, meet = list(range(n)), np.zeros((n, n), dtype=bool)
        for i in range(n):
            for j in range(i + 1, n):
                one = min(np.abs(X[i] - X[j]).max(), np.abs(X[i] - X[j][::-1]).max()) <= 1e-5 * size       # the same edge, picked on both patches
                for p, a in ends[i]:
                    for q, b in ends[j]:
                        if np.linalg.norm(p - q) <= 1e-5 * size:
                            meet[i, j] = meet[j, i] = True
                            one = one or a @ b < -0.87 * np.linalg.norm(a) * np.linalg.norm(b)              # one running on as the other
                if one:
                    group = [group[i] if g == group[j] else g for g in group]
        self.groups = []
        for g in sorted(set(group)):
            mine, r = [i for i in range(n) if group[i] == g], reach
            if not r > 0:
                r = float(np.mean([edges[i][1] for i in mine]))
                for j in range(n):
                    if group[j] != g and not any(meet[i, j] for i in mine):
                        r = min(r, 0.5 * min(float(np.linalg.norm(X[i][:, None] - X[j][None], axis=2).min()) for i in mine))
            self.groups.append(([(edges[i][0], *self._ends(edges[i][0], X[i], [X[j] for j in mine if j != i])) for i in mine], max(r, 1e-9 * size)))
        self.near = 1e-6 * size

    @staticmethod
    def _ends(c, x, others):
        """((end, direction out of the curve there), ...): the free ends, where neither it nor another fixed edge runs on."""
        size = 1e-5 * float(np.ptp(x, axis=0).max())
        if np.linalg.norm(x[0] - x[-1]) <= size:
            return ()
        fine = curve_points(c, 2049)
        return tuple((e, (e - q) / max(float(np.linalg.norm(e - q)), 1e-300)) for e, q in ((fine[0], fine[1]), (fine[-1], fine[-2]))
                     if not any(np.linalg.norm(o[z] - e) <= size for o in others for z in (0, -1)))

    def distance(self, P, curves, soft=0.0):
        """How far points are from the curves. soft: the way past a curve's end counts little at first (over this length), so that the distance
        has no sharp place where the edge ends, right at the corner of the patch."""
        Q, out = [tuple(p) for p in P.tolist()], []
        for c, *ends in curves:
            foot = np.array([q for _t, q in core().curve_closest_many(c, Q)])
            d = np.linalg.norm(foot - P, axis=1)
            for e, way in ends if soft else ():
                at = np.linalg.norm(foot - e, axis=1) <= self.near
                past = np.maximum((P - e) @ way, 0.0)
                aside = np.linalg.norm(P - e - past[:, None] * way, axis=1)
                d = np.where(at & (past > 0.0), np.hypot(aside, past ** 3 / (past ** 2 + soft ** 2)), d)
            out.append(d)
        return np.min(out, axis=0)

    def share(self, P):
        """The part of its move that a point makes: 0 on a fixed edge, 1 beyond the reach."""
        out = np.ones(len(P))
        for curves, r in self.groups:
            d = self.distance(P, curves, 0.25 * r)
            x = np.where(d <= 0.01 * self.near, 0.0, np.minimum(d / r, 1.0))
            out *= x ** 3 * (10.0 - 15.0 * x + 6.0 * x * x) if self.tangent else 1.0 - (1.0 - x) ** 3
        return out

    def on(self, P):
        """Do all these points lie on fixed edges?"""
        return bool((np.min([self.distance(P, c) for c, _r in self.groups], axis=0) <= self.near).all())


def curve_points(c, n=33):
    a, b = span(c[1], c[0])
    return np.array([core().curve_eval(c, a + (b - a) * x, 0)[0] for x in np.linspace(0.0, 1.0, n)])


def patch_edge(S, e):
    """(the curve of a patch's edge, how far the patch reaches from it) for Fixed."""
    from .edges import edge_curve
    c = edge_curve(S, e)
    far = np.linalg.norm(curve_points(c)[:, None] - curve_points(edge_curve(S, OPPOSITE[e]))[None], axis=2)
    return c, float(far.min(axis=0).min())


# --------------------------------------------------------------------------- the fit

def wraps(k, d):
    """A closed direction, whose last d CVs are the first ones again."""
    from .wrapcv import _wraps
    return _wraps(d, list(k), len(k) - d - 1)


def finer(k, d, degree, halved):
    """The knots with the degree raised (the smoothness at the inner knots kept) and every span halved so many times, curvature
    continuous there (the exact shape is no smoother where fades end or meet: with simple knots more spans hardly helped); the ends clamped. A
    closed direction keeps its degree. The original's space lies in the new one."""
    if degree == d and not halved:
        return d, list(k)
    a, b = span(k, d)
    n = len(k) - d - 1
    x, m = np.unique(np.asarray(k[d + 1:n], dtype=np.float64), return_counts=True)
    keep = (x > a) & (x < b)
    x, m = x[keep].tolist(), m[keep].tolist()
    closed = wraps(k, d)
    if closed:
        degree, x, m = d, x + [b], m + [int(np.count_nonzero(np.asarray(k) == b))]
    m = [q + degree - d for q in m]
    for _ in range(halved):
        ends = [a, *(q for q in x if q < b), b]
        mid = [0.5 * (p + q) for p, q in zip(ends, ends[1:])]
        x, m = (list(q) for q in zip(*sorted([*zip(x, m), *((q, max(1, degree - 2)) for q in mid)])))
    inner = [q for q, c in zip(x, m) for _ in range(c)]
    if not closed:
        return degree, [a] * (degree + 1) + inner + [b] * (degree + 1)
    N = len(inner)
    return degree, [inner[(i - d - 1) % N] + ((i - d - 1) // N) * (b - a) for i in range(N + 2 * d + 1)]


def refined(k, d, degree, added):
    """The knots with the degree raised (the smoothness at the inner knots kept) and knots added at parts of the range: [(place, smoothness)]."""
    if degree == d and not added:
        return d, list(k)
    a, b = span(k, d)
    x, m = np.unique(np.asarray(k[d + 1:len(k) - d - 1], dtype=np.float64), return_counts=True)
    inner = [(q, c + degree - d) for q, c in zip(x.tolist(), m.tolist()) if a < q < b] + [(a + q * (b - a), max(1, degree - s)) for q, s in added]
    return degree, [a] * (degree + 1) + [q for q, c in sorted(inner) for _ in range(c)] + [b] * (degree + 1)


class _Dir:
    """One parameter direction of a fit: its points, its basis there, which CVs are free. The points follow from the knots and the degree, so
    two surfaces with the same edge are fitted to the same points of it."""

    def __init__(self, k, d):
        self.d, self.n = d, len(k) - d - 1
        a, b = span(k, d)
        br = np.unique(np.asarray(k[d:self.n + 1], dtype=np.float64))
        self.spans, m = len(br) - 1, 2 * (d + 2)
        x = 0.5 - 0.5 * np.cos(np.pi * np.arange(m + 1) / m)                    # (closer together at a span's ends)
        ts = [p + (q - p) * x for p, q in zip(br, br[1:])]
        self.ts = np.concatenate([ts[0], *(q[1:] for q in ts[1:])])
        self.check = np.concatenate([[a], 0.5 * (self.ts[1:] + self.ts[:-1]), [b]])
        self.B, self.C = basis(k, d, self.ts)[0], basis(k, d, self.check)[0]
        self.slope = basis(k, d, self.ts, 1)[1]
        self.same = np.arange(self.n)
        self.closed = wraps(k, d)
        if self.closed:
            self.same = np.concatenate([np.arange(self.n - d), np.arange(d)])
        self.lo, self.hi = (not self.closed and k[0] == a), (not self.closed and k[-1] == b)
        # the derivative of what is known at the points only (the difference from the exact shape), span by span
        c = np.where(np.arange(m + 1) % m == 0, 2.0, 1.0) * (-1.0) ** np.arange(m + 1)
        y = 2.0 * x - 1.0
        dy = y[:, None] - y[None] + np.eye(m + 1)
        D = np.outer(c, 1.0 / c) / dy
        D -= np.diag(D.sum(axis=1))
        self.part = [(i * m, 2.0 / (br[i + 1] - br[i]) * D) for i in range(self.spans)]
        self._inverse = {}

    def differ(self, R):
        """The largest derivative of R (points x ...) at each point, seen from the spans on either side."""
        out = np.zeros_like(R)
        for i, D in self.part:
            X = np.tensordot(D, R[i:i + len(D)], axes=1)
            Y = out[i:i + len(D)]
            out[i:i + len(D)] = np.where(np.abs(X) > np.abs(Y), X, Y)
        return out

    def free(self, known):
        """(CVs x unknowns: which CVs each unknown moves, its least-squares inverse at the points)."""
        key = known.tobytes()
        if key not in self._inverse:
            take = np.unique(self.same[~known])
            F = np.zeros((self.n, len(take)))
            for j, i in enumerate(take):
                F[(self.same == i) & ~known, j] = 1.0
            self._inverse[key] = (F, np.linalg.pinv(self.B @ F))
        return self._inverse[key]

    def fit(self, Y, out):
        """Least squares B X = Y (points x 3) for the CVs that are not a number in `out`; the others are kept."""
        known = ~np.isnan(out[:, 0])
        if known.all():
            return out
        F, inv = self.free(known)
        return np.where(known[:, None], out, F @ (inv @ (Y - self.B[:, known] @ out[known])))


@functools.lru_cache(maxsize=512)
def _direction(k, d):
    return _Dir(k, d)


@functools.lru_cache(maxsize=512)
def _raise(k, d, k1, d1):
    """The matrix that writes a curve on the knots k in the finer ones k1."""
    if (k, d) == (k1, d1):
        return None
    D = _direction(k1, d1)
    F, inv = D.free(np.zeros(D.n, dtype=bool))
    M = F @ (inv @ basis(k, d, D.ts)[0])
    old = _direction(k, d)
    if D.lo and old.lo:
        M[0] = np.eye(old.n)[0]
    if D.hi and old.hi:
        M[-1] = np.eye(old.n)[-1]
    return M


def _row(D, Y, field, X, w):
    """The moves (times the weights) of the CVs of a curve or an edge: the ends exact, the others by least squares. Where an end stays with
    its tangent (Fixed Edges, Tangent) the CV next to it stays too, on every surface with this edge."""
    out = np.full((D.n, 3), np.nan)
    tangent = field.fixed is not None and field.fixed.tangent
    for on, i, j, q in ((D.lo, 0, 1, 0), (D.hi, D.n - 1, D.n - 2, -1)):
        if on:
            out[i] = Y[q]
            if tangent and D.n > 3 and not Y[q].any() and field.fixed.on(X[q][None]):
                out[j] = 0.0
    return D.fit(Y, out)


def _in_loops(uv, loops):
    """Which points lie inside the trims (outer loops and holes)."""
    out = np.zeros(len(uv), dtype=bool)
    for lp in loops:
        q = np.asarray(lp, dtype=np.float64)[:, :2]
        a, b = q, np.roll(q, -1, axis=0)
        for i in range(0, len(uv), 4096):
            x, y = uv[i:i + 4096, 0:1], uv[i:i + 4096, 1:2]
            cross = (a[:, 1] > y) != (b[:, 1] > y)
            at = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / np.where(cross, b[:, 1] - a[:, 1], 1.0)
            out[i:i + 4096] ^= (np.count_nonzero(cross & (x < at), axis=1) % 2).astype(bool)
    return out


class Part:
    """One curve ("C") or surface ("S") that is carried: its tuple, its trim loops, the structure it has reached and the result."""

    def __init__(self, kind, g, loops=None, name=""):
        self.kind, self.g, self.loops, self.name = kind, g, loops or [], name
        self.old = [(tuple(g[1]), g[0])] if kind == "C" else [(tuple(g[2]), g[0]), (tuple(g[3]), g[1])]
        self.shape = tuple(len(k) - d - 1 for k, d in self.old)
        P, w = np.asarray(g[2 if kind == "C" else 6], dtype=np.float64), g[3 if kind == "C" else 7]
        self.w = np.ones(self.shape) if w is None else np.asarray(w, dtype=np.float64).reshape(self.shape)
        self.H = np.concatenate([P.reshape(*self.shape, 3) * self.w[..., None], self.w[..., None]], axis=-1)
        self.P = P.reshape(*self.shape, 3)
        self.closed = [wraps(k, d) for k, d in self.old]
        self.degree, self.halved = [d for _k, d in self.old], [0] * len(self.old)
        self.added = None                                   # knots added in each direction [(place in 0..1, smoothness)] (`Lines`)
        self.smooth = False                                 # in a smooth joint: its normals count as well
        self.result, self.off, self.angle, self.need = g, 0.0, 0.0, []
        self.short = None                                   # the trims in short pieces (Joints)

    def structure(self):
        if self.added is not None:
            return [refined(k, d, e, x) for (k, d), e, x in zip(self.old, self.degree, self.added)]
        return [finer(k, d, e, h) for (k, d), e, h in zip(self.old, self.degree, self.halved)]

    def raised(self):
        return any(e != d for (_k, d), e in zip(self.old, self.degree)) or any(self.halved) or any(self.added or ())

    def spans(self):
        """[(spans before, spans now)] of each direction."""
        count = lambda k, d: len(np.unique(np.asarray(k[d:len(k) - d], dtype=np.float64))) - 1
        return [(count(k, d), count(q, e)) for (k, d), (e, q) in zip(self.old, self.structure())]

    def fit(self, field):
        """Fit the carried shape in the present structure: self.result, self.off (largest distance from the exact one), self.angle (largest
        error of the normals or tangents, degrees), self.need (the error each direction makes by itself: distance, angle)."""
        new = [(tuple(k), d) for d, k in self.structure()]
        Ds = [_direction(*x) for x in new]
        H = self.H
        for i, (a, b) in enumerate(zip(self.old, new)):
            M = _raise(*a, *b)
            if M is not None:
                H = np.moveaxis(np.tensordot(M, H, axes=(1, i)), 0, i)
        same = [tuple(k) for k, _d in self.old] == [k for k, _d in new]
        w = self.w if same else H[..., 3]
        P = self.P if same else H[..., :3] / w[..., None]
        run = (lambda Bs, X: Bs[0] @ X) if self.kind == "C" else (lambda Bs, X: dense.grid(Bs[0], Bs[1], X))

        def places(Bs):
            Y = run(Bs, H)
            return Y[..., :3] / Y[..., 3:], Y[..., 3]
        X, W = places([D.B for D in Ds])
        Xc, Wc = places([D.C for D in Ds])
        M = field.moves(np.concatenate([X.reshape(-1, 3), Xc.reshape(-1, 3)]))
        M, Mc = M[:X.size // 3].reshape(X.shape), M[X.size // 3:].reshape(Xc.shape)
        Q = (self._curve if self.kind == "C" else self._surface)(Ds, W[..., None] * M, field, X, w)
        N = P + Q / w[..., None]
        points = [tuple(p) for p in N.reshape(-1, 3).tolist()]
        given = self.g[3 if self.kind == "C" else 7]
        weights = None if given is None else given if same else w.ravel().tolist()
        if self.kind == "C":
            self.result = (new[0][1], list(new[0][0]), points, weights)
        else:
            self.result = (new[0][1], new[1][1], list(new[0][0]), list(new[1][0]), Ds[0].n, Ds[1].n, points, weights)
        # the deviation: at the fitted points and between them
        far = np.linalg.norm(Mc - run([D.C for D in Ds], Q) / Wc[..., None], axis=-1)
        self.off = float(far[self._inside([D.check for D in Ds])].max())
        R = M - run([D.B for D in Ds], Q) / W[..., None]
        inside = self._inside([D.ts for D in Ds])
        self.off = max(self.off, float(np.linalg.norm(R, axis=-1)[inside].max()))
        self._errors(Ds, R, inside, W, H, Q, M)

    def _inside(self, ts):
        """The points that count: of a trimmed surface what the trims leave, and the points next to that."""
        shape = tuple(len(t) for t in ts)
        if not self.loops:
            return np.ones(shape, dtype=bool)
        a, b = np.meshgrid(*ts, indexing="ij")
        on = _in_loops(np.column_stack([a.ravel(), b.ravel()]), self.loops).reshape(shape)
        for ax in (0, 1):
            lo, hi = np.roll(on, 1, axis=ax), np.roll(on, -1, axis=ax)
            np.moveaxis(lo, ax, 0)[0] = np.moveaxis(hi, ax, 0)[-1] = False
            on = on | lo | hi
        return on if on.any() else np.ones(shape, dtype=bool)

    def _errors(self, Ds, R, inside, W, H, Q, M):
        """What each direction's structure leaves over, and what that does to the normals (a curve: its tangent)."""
        G = np.concatenate([H[..., :3] + Q, H[..., 3:]], axis=-1)
        self.need, self.angle = [], 0.0
        T = []
        for i, D in enumerate(Ds):
            Bs = [E.slope if j == i else E.B for j, E in enumerate(Ds)]
            Y = Bs[0] @ G if self.kind == "C" else dense.grid(Bs[0], Bs[1], G)
            Z = Ds[0].B @ G if self.kind == "C" else dense.grid(Ds[0].B, Ds[1].B, G)
            T.append((Y[..., :3] - Y[..., 3:] * Z[..., :3] / Z[..., 3:]) / Z[..., 3:])
        if self.kind == "S":
            n = np.cross(T[0], T[1])
            n /= np.maximum(np.linalg.norm(n, axis=-1), 1e-300)[..., None]
        for i, D in enumerate(Ds):
            speed = np.linalg.norm(T[i], axis=-1)
            use = inside & (speed > 1e-6 * speed.max())     # (not at a pole)

            def angle(E):
                Y = np.moveaxis(D.differ(np.moveaxis(E, i, 0)), 0, i)
                if self.kind == "C":
                    t = T[i] / np.maximum(speed, 1e-300)[..., None]
                    Y = np.linalg.norm(Y - _dot(Y, t)[..., None] * t, axis=-1)
                else:
                    Y = np.abs(_dot(Y, n))
                return math.degrees(float((Y[use] / speed[use]).max())) if use.any() else 0.0
            self.angle = max(self.angle, angle(R))
            if self.kind == "C":
                self.need.append((self.off, self.angle))
                continue
            A = np.moveaxis(W[..., None] * M, i, 0)         # the moves fitted in this direction alone
            F, inv = D.free(np.zeros(D.n, dtype=bool))
            E = np.moveaxis(A - np.tensordot(D.B @ (F @ inv), A, axes=1), 0, i) / W[..., None]
            self.need.append((float(np.linalg.norm(E, axis=-1)[inside].max()), angle(E)))

    def _curve(self, Ds, Y, field, X, w):
        return _row(Ds[0], Y, field, X, w)

    def _surface(self, Ds, Y, field, X, w):
        U, V = Ds
        Q = np.full((U.n, V.n, 3), np.nan)
        stay = field.fixed is not None and field.fixed.tangent
        for D, E, q, y, x in ((U, V, Q, Y, X), (V, U, Q.transpose(1, 0, 2), Y.transpose(1, 0, 2), X.transpose(1, 0, 2))):
            for on, i, j, e in ((D.lo, 0, 1, 0), (D.hi, D.n - 1, D.n - 2, -1)):
                if on:
                    q[i] = _row(E, y[e], field, x[e], w)
                    if stay and D.n > 3 and field.fixed.on(x[e]):
                        q[j] = 0.0
        gap = np.isnan(Q[..., 0])
        if gap.any():
            R = Y - dense.grid(U.B, V.B, np.nan_to_num(Q))
            (FU, IU), (FV, IV) = U.free(~gap.any(axis=1)), V.free(~gap.any(axis=0))
            Z = dense.grid(IU, IV, R)
            Q = np.where(gap[..., None], dense.grid(FU, FV, Z), Q)
        return Q

    def fine(self, tol):
        return self.off <= tol and (not self.smooth or self.angle <= ANGLE)

    def solve(self, field, tol, top, spans=True):
        """For closed surfaces and curves: fit, and raise the degree of the open direction, halve the spans, until the shape is within tol."""
        self.fit(field)
        scale, was = (lambda e: max(e[0] / tol, e[1] / ANGLE if self.smooth else 0.0)), {}
        gone = [[scale(e)] for e in self.need]              # what each direction left at each degree
        while not self.fine(tol):                           # (a degree direction ends early where three more degrees did not halve what is left)
            can = [not c and d < top and not (len(g) > 5 and g[-1] > 0.5 * g[-4]) for c, d, g in zip(self.closed, self.degree, gone)]
            size = int(np.prod([_direction(tuple(k), d).n for d, k in self.structure()]))
            more = [spans and h < HALVED and size < MOST_CVS and i not in was.get("stuck", ()) for i, h in enumerate(self.halved)]
            open_ = [a or b for a, b in zip(can, more)]
            if not any(open_):
                return
            worst = max(scale(e) for e, o in zip(self.need, open_) if o)
            for i, e in enumerate(self.need):               # (both when both leave more than half of what is allowed)
                if open_[i] and (scale(e) >= worst or scale(e) > 0.5):
                    if can[i]:
                        self.degree[i] += 1
                    else:
                        self.halved[i] += 1
                        was[i] = scale(e)
            self.fit(field)
            for g, e, d, (_k, d0) in zip(gone, self.need, self.degree, self.old):
                if d - d0 >= len(g):
                    g.append(scale(e))
            for i, e in enumerate(self.need):               # (a kink of the exact shape: more spans do not get it)
                if i in was and scale(e) > 0.4 * was.pop(i):
                    was.setdefault("stuck", set()).add(i)


def borders(g, loops, most=160):
    """(u, v) points along a surface's edges, or its trims."""
    if loops:
        out = []
        for lp in loops:
            q = np.asarray(lp, dtype=np.float64)[:, :2]
            if len(q) < most:                               # (points between the corners of the line as well)
                r = np.roll(q, -1, axis=0)
                f = np.arange(-(-most // max(len(q), 1)))[:, None, None] / -(-most // max(len(q), 1))
                q = (q[None] * (1 - f) + r[None] * f).transpose(1, 0, 2).reshape(-1, 2)
            out.append(q[np.unique(np.linspace(0, len(q) - 1, 2 * most).astype(int))])
        return np.concatenate(out)
    (a, b), (c, d) = span(g[2], g[0]), span(g[3], g[1])
    x = np.linspace(0.0, 1.0, 33)
    one = np.ones_like(x)
    return np.concatenate([np.column_stack(q) for q in ((a * one, c + x * (d - c)), (b * one, c + x * (d - c)),
                                                       (a + x * (b - a), c * one), (a + x * (b - a), d * one))])


def _scaled(q, g):
    """(u, v) as parts of the surface's range."""
    (a, b), (c, d) = span(g[2], g[0]), span(g[3], g[1])
    return (np.asarray(q, dtype=np.float64)[:, :2] - (a, c)) / (b - a, d - c)


def _to_loops(uv, loops, g):
    """The distance of (u, v) points from the trims, in parts of the range."""
    uv, out = _scaled(uv, g), np.full(len(uv), np.inf)
    for lp in loops:
        a = _scaled(lp, g)
        s = np.roll(a, -1, axis=0) - a
        for i in range(0, len(uv), 1024):
            r = uv[i:i + 1024, None] - a[None]
            x = np.clip((r * s).sum(axis=2) / np.maximum((s * s).sum(axis=1), 1e-300), 0.0, 1.0)
            out[i:i + 1024] = np.minimum(out[i:i + 1024], np.linalg.norm(r - x[..., None] * s, axis=2).min(axis=1))
    return out


def _divided(loops, g, most=1.0 / 128):
    """The trims with no piece longer than this part of the range."""
    out = []
    for lp in loops:
        a = _scaled(lp, g)
        n = np.maximum(1, np.ceil(np.linalg.norm(np.roll(a, -1, axis=0) - a, axis=1) / most).astype(int))
        q = np.asarray(lp, dtype=np.float64)[:, :2]
        out.append([tuple(p + (r - p) * i / m) for p, r, m in zip(q, np.roll(q, -1, axis=0), n.tolist()) for i in range(m)])
    return out


class Joints:
    """Where the borders of surfaces lie on other surfaces: natural edges, trim edges, edges ending on a face."""

    def __init__(self, parts, search):
        self.parts, self.at = parts, []                     # [(surface, the other one, (u, v) points, gap, angle)]
        box = [(p.P.reshape(-1, 3).min(axis=0) - search, p.P.reshape(-1, 3).max(axis=0) + search) for p in parts]
        for i, p in enumerate(parts):
            uv = borders(p.g, p.loops)
            X = np.array(core().surface_eval(p.g, [tuple(q) for q in uv.tolist()])[0])
            for j, q in enumerate(parts):
                if i == j:
                    continue
                near = ((X >= box[j][0]) & (X <= box[j][1])).all(axis=1)
                if near.any():
                    gap, angle = self._measure(p, q, False, uv[near])
                    on = gap <= search
                    if on.any():
                        self.at.append((i, j, uv[near][on], gap[on], angle[on]))
        for i, j, _uv, _gap, angle in self.at:
            if np.count_nonzero(angle <= SMOOTH) > 2:
                parts[i].smooth = parts[j].smooth = True

    def _measure(self, p, q, after, uv):
        """Gap and angle at points of p's border against the surface q, as they were or as they are now."""
        g, h, loops = (p.result, q.result, q.loops) if after else (p.g, q.g, q.loops)
        X, N = core().surface_eval(g, [tuple(q) for q in uv.tolist()])
        near = core().face_closest_many(h, [], X)
        if loops:                                           # (the core takes each piece of a trim as straight in space: short ones for it)
            foot = np.array([c[:2] for c in near])
            out = np.flatnonzero(~_in_loops(foot, loops) & (_to_loops(foot, loops, h) > 1e-6))
            if len(out):
                q.short = q.short or _divided(loops, h)
                for i, c in zip(out, core().face_closest_many(h, q.short, [X[i] for i in out])):
                    near[i] = c
        n, m = np.array(N), np.array([c[4] for c in near])
        s = np.linalg.norm(np.cross(n, m), axis=1)
        return np.array([c[3] for c in near]), np.degrees(np.arctan2(s, np.abs(_dot(n, m))))

    def numbers(self):
        """{"gap": (before, after), "angle": (before, after) where the surfaces ran smoothly into each other, "joints": number of pairs}"""
        g0 = g1 = a0 = a1 = 0.0
        for i, j, uv, gap, angle in self.at:
            g, a = self._measure(self.parts[i], self.parts[j], True, uv)
            g0, g1 = max(g0, float(gap.max())), max(g1, float(g.max()))
            on = angle <= SMOOTH
            if np.count_nonzero(on) > 2:
                a0, a1 = max(a0, float(angle[on].max())), max(a1, float(a[on].max()))
        return {"gap": (g0, g1), "angle": (a0, a1), "joints": len({frozenset(x[:2]) for x in self.at})}


def groups(parts, tol):
    """[[(part, direction, runs the other way)]]: the directions along edges that neighbours share at the same parameters. They get the same
    structure, so the shared edge stays the same to the last digit."""
    rows = []                                               # (part, direction along the edge, five points of it)
    for i, p in enumerate(parts):
        if p.kind != "S":
            continue
        (a, b), (c, d) = (span(k, e) for k, e in p.old)
        x = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
        for along, uv in ((1, [(a, c + q * (d - c)) for q in x]), (1, [(b, c + q * (d - c)) for q in x]),
                          (0, [(a + q * (b - a), c) for q in x]), (0, [(a + q * (b - a), d) for q in x])):
            rows.append((i, along, np.array(core().surface_eval(p.g, uv)[0])))
    up = {(i, a): ((i, a), False) for i, p in enumerate(parts) for a in range(len(p.old))}

    def root(x):
        turned = False
        while up[x][0] != x:
            turned ^= up[x][1]
            x = up[x][0]
        return x, turned
    X = np.array([r[2] for r in rows]) if rows else None
    for n, (i, a, pts) in enumerate(rows):
        for back, Y in ((False, X[n + 1:]), (True, X[n + 1:, ::-1])):
            for m in np.flatnonzero(np.abs(Y - pts).max(axis=(1, 2)) <= tol) + n + 1:
                j, b, _ = rows[m]
                e = max(parts[q].old[c][1] for q, c in ((i, a), (j, b)))
                k, h = (np.asarray(refined(*parts[q].old[c], e, ())[1]) for q, c in ((i, a), (j, b)))
                k, h = ((q - q[0]) / (q[-1] - q[0]) for q in (k, h))
                if len(k) == len(h) and np.abs(k - (1.0 - h[::-1] if back else h)).max() < 1e-9:
                    (r, x), (s, y) = root((i, a)), root((j, b))
                    if r != s:
                        up[r] = (s, x ^ y ^ back)
    out = {}
    for x in up:
        r, turned = root(x)
        out.setdefault(r, []).append((*x, turned))
    return list(out.values())


class Lines:
    """One direction (of a surface, with those of its neighbours along shared edges) as a problem of its own: lines of the carried shape along
    it, sampled once, for which the fewest spans and then the lowest degree are looked for."""
    N, ACROSS = 192, 7

    def __init__(self, members, field):
        self.members, self.share, self.known = members, 1.0, {}
        x = 0.5 - 0.5 * np.cos(np.pi * np.arange(self.N + 1) / self.N)
        y = 0.5 - 0.5 * np.cos(np.pi * np.arange(self.ACROSS) / (self.ACROSS - 1))
        c = np.where(np.arange(self.ACROSS) % (self.ACROSS - 1) == 0, 2.0, 1.0) * (-1.0) ** np.arange(self.ACROSS)
        D = np.outer(c, 1.0 / c) / (y[:, None] - y[None] + np.eye(self.ACROSS))
        D -= np.diag(D.sum(axis=1))
        self.ts, sets, at = x, [], []
        for p, i, back in members:
            H = p.H if i == 0 else p.H.transpose(1, 0, 2)
            (k, d), t = p.old[i], x[::-1] if back else x
            a, b = span(k, d)
            H = np.tensordot(basis(k, d, a + t * (b - a))[0], H, axes=1)
            on = np.ones((len(x), 1), dtype=bool)
            if p.kind == "S":
                q, e = p.old[1 - i]
                lo, hi = span(q, e)
                H = np.einsum("aik,bi->abk", H, basis(q, e, lo + y * (hi - lo))[0])
                u, v = np.meshgrid(a + t * (b - a), lo + y * (hi - lo), indexing="ij")
                on = np.ones(u.shape, dtype=bool)
                if p.loops:
                    in_ = _in_loops(np.column_stack([q.ravel() for q in ((u, v) if i == 0 else (v, u))]), p.loops).reshape(u.shape)
                    on = in_ if in_.any() else on
            else:
                H = H[:, None]
            sets.append((p, H, on))
            at.append((H[..., :3] / H[..., 3:]).reshape(-1, 3))
        M = field.moves(np.concatenate(at))
        Y, W, N, S, ON, first = [], [], [], [], [], 0
        self.lines = [[] for _ in field.pairs]
        for (p, H, on), P in zip(sets, at):
            here = slice(first, first + len(P))
            first += len(P)
            m, w = M[here].reshape(*H.shape[:2], 3), H[..., 3]
            Z = P.reshape(m.shape) + m
            T = np.gradient(Z, x, axis=0, edge_order=2)
            speed = np.maximum(np.linalg.norm(T, axis=-1), 1e-300)
            if p.kind == "S":
                n = np.cross(T, np.einsum("ij,ajk->aik", D, Z))
                n /= np.maximum(np.linalg.norm(n, axis=-1), 1e-300)[..., None]
            else:
                n = np.zeros_like(Z)
            Y.append(m * w[..., None]), W.append(w), S.append(np.where(speed > 1e-6 * speed.max(), speed, np.inf)), N.append(n * p.smooth), ON.append(on)
            for lines, feet in zip(self.lines, field.feet):
                lines.append(feet[here].reshape(*H.shape[:2], 2))
        self.Y, self.W, self.S, self.on, self.n = (np.concatenate(q, axis=1) for q in (Y, W, S, ON, N))
        self.smooth = any(p.smooth for p, _i, _b in members)
        p, i, back = members[0]                             # the inner knots there are: their places and smoothness
        (k, d) = p.old[i]
        a, b = span(k, d)
        q, m = np.unique(np.asarray(k[d + 1:len(k) - d - 1], dtype=np.float64), return_counts=True)
        self.old = [((b - z if back else z - a) / (b - a), int(d - c)) for z, c in zip(q, m) if a < z < b]
        self.least = max(p.old[i][1] for p, i, _b in members)
        self.places = self.crossings(field)

    def crossings(self, field):
        """Where all the lines cross a knot line or an edge of a reference, at (nearly) the same parameter."""
        out = []
        for pair, lines in zip(field.pairs, self.lines):
            st = np.concatenate(lines, axis=1)
            for c in (0, 1):
                at = {0.0, 1.0}
                for sheet in (pair.a, pair.b):
                    k, d = (sheet.ku, sheet.du) if c == 0 else (sheet.kv, sheet.dv)
                    a, b = span(k, d)
                    at |= {round((z - a) / (b - a), 9) for z in k if a < z < b}
                for z in at:
                    f = st[..., c] - z
                    with np.errstate(invalid="ignore"):
                        i, j = np.nonzero(f[:-1] * f[1:] < 0)
                    if len(set(j.tolist())) < f.shape[1]:
                        continue
                    t = self.ts[i] + (self.ts[i + 1] - self.ts[i]) * f[i, j] / (f[i, j] - f[i + 1, j])
                    if np.ptp(t) < 0.04 and 0.004 < t.mean() < 0.996:
                        out.append(float(t.mean()))
        return sorted(out)

    def left(self, e, added, tol):
        """What a structure leaves over at every sample, as a part of what is allowed (its `share`)."""
        key = (e, tuple(added))
        if key not in self.known:
            k = [0.0] * (e + 1) + [q for q, s in sorted([*self.old, *added]) for _ in range(max(1, e - s))] + [1.0] * (e + 1)
            B = basis(k, e, self.ts)[0]
            Y = self.Y.reshape(len(self.ts), -1)
            R = Y - np.outer(B[:, 0], Y[0]) - np.outer(B[:, -1], Y[-1])
            if B.shape[1] > 2:
                Q, _r = np.linalg.qr(B[:, 1:-1])
                R = R - Q @ (Q.T @ R)
            R = R.reshape(self.Y.shape) / self.W[..., None]
            out = np.where(self.on, np.linalg.norm(R, axis=-1) / tol, 0.0)
            if self.smooth:
                turn = np.abs(_dot(np.gradient(R, self.ts, axis=0, edge_order=2), self.n)) / self.S
                out = np.maximum(out, np.where(self.on, np.degrees(turn) / ANGLE, 0.0))
            self.known[key] = out.max(axis=1)
        return self.known[key] / self.share

    def split(self, e, most, tol):
        """Knots added one at a time in the span that is worst, where they help most: a list, or None if so many are not enough
        (`self.tried`: those)."""
        added = []
        while True:
            s = self.left(e, added, tol)
            if s.max() <= 1.0:
                return added
            if len(added) >= most:
                self.tried = added
                return None
            ends = [0.0, *sorted(q for q, _s in [*self.old, *added]), 1.0]
            worst = [(float(s[(self.ts >= a) & (self.ts <= b)].max(initial=0.0)), a, b) for a, b in zip(ends, ends[1:]) if b - a > 3.0 * SHORTEST]
            if not worst or max(worst)[0] <= 1.0:           # (what is left lies in spans too short to split: a kink)
                self.tried = added
                return None
            _s, a, b = max(worst, key=lambda x: x[0] * (x[2] - x[1]) ** 0.5)        # (an error reaches over into short spans beside it)
            t = a + float(np.clip((self.ts[int(np.where((self.ts >= a) & (self.ts <= b), s, -1.0).argmax())] - a) / (b - a), 0.15, 0.85)) * (b - a)
            tries = [(q, 2) for q in (0.5 * (a + b), a + 0.35 * (b - a), a + 0.65 * (b - a), t)]
            tries += [(q, c) for q in self.places if a + SHORTEST < q < b - SHORTEST for c in SMOOTHNESS]
            on = (self.ts >= a) & (self.ts <= b)
            best = min((self.left(e, [*added, q], tol)[on].max() * (1.0 if q[1] == 2 else 1.5), q) for q in tries)
            added = sorted([*added, best[1]])

    def shifted(self, e, added, tol, enough=1.0):
        """The knots moved one after the other to where the largest error is smallest, until that is enough: (knots, error)."""
        best = float(self.left(e, added, tol).max())
        for _ in range(3):
            was = best
            for i in range(len(added)):
                if best <= enough:
                    return added, best
                ends = [0.0, *sorted(q for q, _s in [*self.old, *added[:i], *added[i + 1:]]), 1.0]
                q, s = added[i]
                n = int(np.searchsorted(ends, q))
                a, b = ends[max(n - 1, 0)], ends[min(n, len(ends) - 1)]
                tries = [(z, c) for z in self.places for c in SMOOTHNESS]
                tries += [(a + (b - a) * f, 2) for f in (0.2, 0.35, 0.5, 0.65, 0.8)] + [(q + (b - a) * f, 2) for f in (-0.06, 0.06)]
                for x in tries:
                    if a + SHORTEST < x[0] < b - SHORTEST:
                        new = sorted([*added[:i], x, *added[i + 1:]])
                        m = float(self.left(e, new, tol).max())
                        if m < 0.98 * best:
                            added, best = new, m
                            break
            if best > 0.9 * was:
                break
        return added, best

    def fewer(self, e, added, tol):
        """The same with one knot less as long as the others, moved, are enough; curvature continuous ones where that is enough."""
        while added:
            rest = sorted((float(self.left(e, x, tol).max()), x) for x in (added[:i] + added[i + 1:] for i in range(len(added))))
            good = next((x for x, m in (self.shifted(e, y, tol) if len(y) < 10 else (y, m0) for m0, y in rest[:2] if m0 < 60.0) if m <= 1.0), None)
            if good is None:
                break
            added = good
        for i, (q, s) in enumerate(added):
            x = added[:i] + [(q, 2)] + added[i + 1:]
            if s < 2 and self.left(e, x, tol).max() <= 1.0:
                added = x
        return added

    def find(self, tol, top, spans=True):
        """(degree, added knots): the fewest spans that keep within tol, then the lowest degree that needs no more."""
        top = max(top, self.least)
        ok = lambda e, x: self.left(e, x, tol).max() <= 1.0
        degrees = range(self.least, top + 1)
        for e in degrees:
            if ok(e, []):
                return e, []
        added = self.split(top, MOST_ADDED, tol) if spans else None
        if added is None and spans and self.left(top, self.tried, tol).max() < 0.1 * self.left(top, [], tol).max():
            return top, self.tried                          # (not reached, but much nearer)
        if added is None:                                   # (a kink no spans follow: the lowest degree that is about as good as any)
            s = [float(self.left(e, [], tol).max()) for e in degrees]
            return next(e for e, x in zip(degrees, s) if x <= 1.2 * min(s)), []
        added = self.fewer(top, added, tol)
        e = top
        while e > max(self.least, 3):
            less, left = self.shifted(e - 1, added, tol)
            if left > 1.0:
                less = self.split(e - 1, len(added), tol)
            if less is None:
                break
            e, added = e - 1, less
        return e, added

    def give(self, e, added):
        for p, i, back in self.members:
            p.degree[i], p.added[i] = e, sorted((1.0 - q, s) for q, s in added) if back else list(added)


def build(parts, field, tol, top, spans):
    """The parts that are not within tol as they are, in as few spans as that takes."""
    for p in parts:
        p.added = [[] for _ in p.old]
    lines = [Lines([(parts[i], a, back) for i, a, back in g], field) for g in groups(parts, tol)]
    of = {(id(p), i): L for L in lines for p, i, _back in L.members}
    todo = lines
    for L in lines:
        L.share = SHARE
    for _ in range(6):
        for L in todo:
            L.give(*L.find(tol, top, spans))
        again = [p for p in parts if any(of[id(p), i] in todo for i in range(len(p.old)))]
        for p in again:
            p.fit(field)
        todo = []
        for p in again:                                     # (both directions together were too much: a smaller share for the one that has more)
            if not p.fine(tol):
                need = [max(e[0] / tol, e[1] / ANGLE if p.smooth else 0.0) for e in p.need]
                over = max(p.off / tol, p.angle / ANGLE if p.smooth else 0.0)
                if over > 20.0:
                    continue                                # (what no structure follows)
                for i, x in enumerate(need):
                    L = of[id(p), i]
                    if x >= 0.5 * max(need) and L not in todo:
                        L.share = max(0.05, L.share * min(0.8, 0.9 / over))
                        todo.append(L)
        if not todo:
            break


def past_point(part, field, n=17):
    """Whether the part reaches beyond a point the reference comes together in (a side of no length): the way on from there is no surface's, what
    lies beyond has no place of its own on it."""
    from .pointedge import tips_of
    g = part.g
    if part.kind == "C":
        (a, b) = span(g[1], g[0])
        P = [core().curve_eval(g, a + (b - a) * i / (n * n - 1), 0)[0] for i in range(n * n)]
    else:
        (a, b), (c, d) = span(g[2], g[0]), span(g[3], g[1])
        P = core().surface_eval(g, [(a + (b - a) * i / (n - 1), c + (d - c) * j / (n - 1)) for i in range(n) for j in range(n)])[0]
    P = np.array(P, dtype=np.float64)
    for pair in field.pairs:
        tips = tips_of(pair.a.S)
        if not tips:
            continue
        near = core().face_closest_many(pair.a.S, [], [tuple(p) for p in P.tolist()])
        foot = np.array(core().surface_eval(pair.a.S, [(c[0], c[1]) for c in near])[0])
        for _e, tip in tips:
            there = np.linalg.norm(foot - tip, axis=1) <= 1e-6 * pair.a.size
            if (there & (np.linalg.norm(P - tip, axis=1) > 1e-3 * pair.a.size)).sum() > 1:
                return True
    return False


def carry(parts, field, tol, top=9, keep=False, search=0.0):
    """Every part's result; the joints' numbers. keep: in the structure they have."""
    joints = Joints([p for p in parts if p.kind == "S"], search)
    top, spans, open_ = max(1, min(int(top), TOP_DEGREE)), not field.kinked, []
    for p in parts:
        p.fit(field)
        if not keep and not p.fine(tol):
            if any(p.closed):
                p.solve(field, tol, top, spans)
            else:
                open_.append(p)
    if open_:
        build(open_, field, tol, top, spans)
    return joints.numbers()
