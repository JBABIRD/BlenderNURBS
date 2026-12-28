# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh Patch as Alias 2027.1 (alias_check/MESH_TOOLS_2027.md, "Mesh Patch, solved"): two profiles clicked on either side of a hole; Build
carries the mesh's own section under the first one over to the second; Stitch cuts the mesh along the patch's border, drops everything
inside and puts the patch in.

The patch: the sections under the profiles and the mesh's own sections between their end points, beside the hole, are made smooth curves
(`_Curve`). The profiles are carried along these two sides, turned with them and blended evenly into one another (`_carried`). (Found 2026-12-25 on
a plate bent in one direction only: Alias' rows follow the mesh beside the hole.) Where the mesh has a gap along a side, one flowline between the
middles of the profiles takes their place. The surface is divided cell by cell where it bends, cut at the curves' knots (`_cells`, found 2026-12-28).

`section`, `build` and `stitch` work on arrays in world space and need no window; the step in the view is at the end."""
import bisect
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, StringProperty

from . import dots
from . import meshcore as mc
from .meshselect import _Step, project, start_in_view


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-300)


def _turn(a, b):
    """The shortest turn that takes the direction a to b, as a matrix."""
    a, b = _unit(a), _unit(b)
    v, c = np.cross(a, b), float(a @ b)
    if c < -1.0 + 1e-12:
        raise ValueError("the patch would fold back on itself")
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1.0 + c)


# ---------------------------------------------------------------------------------------- the mesh's section under a profile

def _side_of(V, T, p):
    """(triangle, its corners' weights, all triangles that meet there) at the point p of the mesh."""
    from mathutils.bvhtree import BVHTree
    lo, hi = V[T].min(axis=1), V[T].max(axis=1)
    reach = 1e-3 * float(np.ptp(V, axis=0).max())
    near = np.flatnonzero(((lo <= p + reach) & (hi >= p - reach)).all(axis=1))
    if not len(near):
        raise ValueError("a profile's end is not on the mesh")
    u, t = np.unique(T[near], return_inverse=True)
    q, _n, i, _d = BVHTree.FromPolygons((V[u] - p).tolist(), t.reshape(-1, 3).tolist()).find_nearest((0.0, 0.0, 0.0))
    f = int(near[i])
    a, b, c = V[T[f]]
    w = np.linalg.lstsq(np.column_stack([a - c, b - c]), np.array(q[:], float) + p - c, rcond=None)[0]
    w = np.clip([w[0], w[1], 1.0 - w[0] - w[1]], 0.0, 1.0)
    w /= w.sum()
    on = T[f][w > 1e-6]                              # a corner, two of them (on a side) or all three
    return f, w, [f] + [int(x) for x in near[np.isin(T[near], on).sum(axis=1) == len(on)] if x != f]


def section(V, T, p, q, view):
    """The mesh's section from p to q in the plane along `view`: (its points (n, 3), p and q the first and the last, the triangles it runs
    over). ValueError where the way between them leaves the mesh."""
    (f, w, first), (g, x, last) = _side_of(V, T, p), _side_of(V, T, q)
    p, q = w @ V[T[f]], x @ V[T[g]]
    along = q - p - ((q - p) @ view) * view
    if np.linalg.norm(along) < 1e-9 * float(np.ptp(V, axis=0).max()):
        raise ValueError("a profile's two end points lie behind one another")
    along = _unit(along)
    n = np.cross(view, along)
    s = (V - p) @ n
    s[s == 0.0] = 1e-300                             # a vertex in the plane counts as just beside it
    up = s[T] > 0.0
    over = np.flatnonzero(up.any(axis=1) & ~up.all(axis=1))
    at = {}
    for t in over.tolist():
        a, b, c = T[t].tolist()
        for e in ((a, b), (b, c), (c, a)):
            if (s[e[0]] > 0.0) != (s[e[1]] > 0.0):
                at.setdefault((min(e), max(e)), []).append(t)
    of = {}
    for e, ts in at.items():
        for t in ts:
            of.setdefault(t, []).append(e)

    def cut(e):
        a, b = e
        return V[a] + (V[b] - V[a]) * (s[a] / (s[a] - s[b]))
    both = set(first) & set(last)
    if both:
        return np.array([p, q]), [min(both)]
    ends, size = {x for x in last if x in of}, 1e-9 * float(np.linalg.norm(q - p))
    ways = [(e, t) for t in first if t in of for e in of[t]]           # (an end on a corner or a side: any of its triangles)
    for e, f in sorted(ways, key=lambda w: -float((cut(w[0]) - p) @ along)):   # towards q first; the other way only round a fold
        line, tris, t = [p], [f], f
        while True:
            line.append(cut(e))
            ts = [x for x in at[e] if x != t]
            if len(ts) != 1 or ts[0] == f or len(tris) > len(over):
                break
            t = ts[0]
            tris.append(t)
            if t in ends:
                line = np.array(line + [q])
                return line[np.concatenate([[True], np.linalg.norm(np.diff(line, axis=0), axis=1) > size])], tris
            e = next(x for x in of[t] if x != e)
    raise ValueError("the mesh has a gap under a profile: both must lie beside the hole, on the mesh over their whole length")


def _normal_at(V, T, N, p, radius):
    """The mesh's normal at its point p, between the vertices' normals (the triangles' by their areas); on a mesh so fine that two dozen
    triangles lie within `radius`, the mean of those (a scan's noise)."""
    f, w, _all = _side_of(V, T, p)
    near = np.linalg.norm(V[T[:, 0]] - p, axis=1) <= radius
    near = near & (N @ N[f] > 0.0)
    if int(near.sum()) >= 24:
        return _unit(N[near].sum(axis=0))
    out = np.zeros(3)
    for v, x in zip(T[f].tolist(), w.tolist()):
        out += x * _unit(N[(T == v).any(axis=1)].sum(axis=0))
    return _unit(out)


# ---------------------------------------------------------------------------------------- the patch

def _shares(S):
    """The share of its length at each point of a polyline."""
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(S, axis=0), axis=1))])
    return d / d[-1]


class SidesOff(ValueError):
    """The patch's sides lie farther off the mesh than Stitch tolerance."""

    def __init__(self, off):
        super().__init__(f"the patch's sides are {off:.6g} off the mesh")
        self.off = off


FIT = 0.97             # a side's curve keeps within this share of the scene's position tolerance (0.01 mm, as Alias' Curve Fit Distance) at the section's
                       # own points (Alias' knots come out with 0.0096 to 0.0098 mm)
HOLD = 3e-4            # how strongly a curve is held where its spans have too few points
PULL = 2e-6 / 9.0      # how strongly a section's curve is pulled short, for each of its points and one more (Alias': it grows with their number)
OVER, STRAY = 1.2, 0.025   # see `_Profile` (Surfcore's own numbers, chosen on ten curves recorded in Alias)
SAG, TURN = 0.1, 0.3   # mm, radians: a side of a cell bulging or turning by more is cut
ADVANCE = 0.5          # see `_steady`
MOST_CELLS = 60000


class _Curve:
    """A section of the mesh as Alias' smooth curve: a cubic spline over the share of the length, its ends held, nearest to the points where the
    section crosses the mesh's edges; every span with an error over `tol` is halved, again and again, down to 1/128. (called with parameters: the
    points; with 1: the derivatives)"""

    def __init__(self, S, tol):
        t, knots = _shares(S), [0.0, 1.0]
        while True:
            self._fit(t, S, knots)
            off = np.linalg.norm(self(t) - S, axis=1)
            more = [0.5 * (a + b) for a, b in zip(knots, knots[1:]) if b - a > 1.5 / 128 and off[(t >= a) & (t <= b)].max(initial=0.0) > tol]
            if not more:
                break
            knots = sorted(knots + more)
        # Alias' last span is halved once more when it is a sixteenth or less (seen on six recorded curves, the reason is not known)
        if len(knots) > 4 and knots[-1] - knots[-2] <= 1.0 / 16 and knots[-2] - knots[-3] >= knots[-1] - knots[-2]:
            self._fit(t, S, [*knots[:-1], 0.5 * (knots[-2] + 1.0), 1.0])

    def _fit(self, t, S, knots):
        from .curvefit import Basis
        self.basis = Basis(3, [0.0] * 3 + list(knots) + [1.0] * 3)
        self.knots = np.array(knots[1:-1])
        b = np.array(knots)
        g, w = np.polynomial.legendre.leggauss(3)
        half = 0.5 * np.diff(b)[:, None]
        D = self.basis((0.5 * (b[1:] + b[:-1])[:, None] + half * g).ravel(), 1)
        M = self.basis(t)
        A, r = M.T @ M + HOLD * (D * (half * w).ravel()[:, None]).T @ D, M.T @ S
        self.C = np.empty((M.shape[1], 3))
        self.C[0], self.C[-1] = S[0], S[-1]
        self.C[1:-1] = np.linalg.solve(A[1:-1, 1:-1], r[1:-1] - A[1:-1, [0]] * S[0] - A[1:-1, [-1]] * S[-1])

    def __call__(self, t, order=0):
        return self.basis(np.asarray(t, float), order) @ self.C


class _Profile(_Curve):
    """A profile as Alias 2027.1's smooth curve (compared to 0.000005 mm on ten recorded curves, with Alias' knots); the scene's tolerance has no
    part in it, as in Alias. A cubic spline with its ends held, nearest to the points where the section crosses the mesh's edges and pulled short by
    PULL. It is fitted with four spans, then with more and more, and after every fit each point's parameter (at first its share of the length)
    moves one Newton step towards the curve's nearest point. Which spans Alias halves is known for smooth sections only (sixteen spans); beside a
    bend this is Surfcore's nearest rule: a span is halved while a point in it is farther off than the pull alone explains and the curve strays from
    the section beside it."""

    def __init__(self, S):
        t, knots, n = _shares(S), np.linspace(0.0, 1.0, 5), len(S)
        step = np.diff(S, axis=0)
        long = np.maximum(np.linalg.norm(step, axis=1), 1e-300)
        least, w = 1e-10 * long.sum(), np.linspace(0.0, 1.0, 21)
        while True:
            self._fit(t, S, knots)
            e, d = self(t) - S, self(t, 1)
            gap = np.maximum(np.diff(t), 1e-12)[:, None]
            hold = PULL * (n + 1) * np.linalg.norm(np.diff(step / gap, axis=0), axis=1)
            way = self((t[:-1, None] + gap * w).ravel()).reshape(n - 1, 21, 3) - (S[:-1, None] + step[:, None] * w[:, None])
            stray = np.zeros(n)
            stray[:-1] = np.linalg.norm(way, axis=2).max(axis=1) / long
            stray[1:] = np.maximum(stray[1:], stray[:-1])
            more = np.zeros(n, bool)
            more[1:-1] = np.linalg.norm(e, axis=1)[1:-1] > np.maximum(OVER * hold, least)
            at, wide = np.clip(np.searchsorted(knots, t, side="right") - 1, 0, len(knots) - 2), np.diff(knots)
            # (a straight section with a scan's or rounding noise: none)
            more &= stray > np.where(wide[at] > 1.5 / 16, 0.2 * STRAY, STRAY)
            cut = np.unique(at[more & (wide[at] > 1.5 / 512)])
            if not len(cut):
                break
            t = np.maximum.accumulate(np.clip(t - np.einsum("ij,ij->i", e, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-300), 0.0, 1.0))
            t[0], t[-1] = 0.0, 1.0
            knots = np.sort(np.concatenate([knots, 0.5 * (knots[cut] + knots[cut + 1])]))
        # the cells are cut as if the last short span was halved once more; the curve itself is not (recorded so with three shapes under the same
        # clicks, not with a bow clicked elsewhere; the reason is not known)
        if knots[-1] - knots[-2] <= 1.0 / 16 and knots[-2] - knots[-3] >= knots[-1] - knots[-2]:
            self.knots = np.append(self.knots, 0.5 * (knots[-2] + 1.0))

    def _fit(self, t, S, knots):
        from .curvefit import Basis
        self.basis = Basis(3, [0.0] * 3 + knots.tolist() + [1.0] * 3)
        self.knots = knots[1:-1]
        h = np.diff(knots)
        D = self.basis((knots[:-1, None] + h[:, None] * (np.array([1.0, 3.0, 5.0]) / 6.0)).ravel(), 1)
        M = self.basis(t)
        A, r = M.T @ M + PULL * (len(S) + 1) * (D * np.repeat(h / 3.0, 3)[:, None]).T @ D, M.T @ S
        self.C = np.empty((M.shape[1], 3))
        self.C[0], self.C[-1] = S[0], S[-1]
        self.C[1:-1] = np.linalg.solve(A[1:-1, 1:-1], r[1:-1] - A[1:-1, [0]] * S[0] - A[1:-1, [-1]] * S[-1])


def _carried(a, b, r0, r1, turn=None):
    """The surface of the profiles a and b carried along the two sides r0 and r1 (`_Curve`s), turned with them and blended evenly, as a function
    of the parameters: (n, 2), along the sides and along the profiles, -> (n, 3). turn: two other curves to take the turning from."""
    s0, s1 = turn or (r0, r1)

    def frame(u):
        p, q, d, e = r0(u), r1(u), s0(u, 1), s1(u, 1)

        def unit(v):
            return v / np.maximum(np.linalg.norm(v, axis=1), 1e-300)[:, None]
        across, on = unit(q - p), unit(d) + unit(e)
        on = unit(on - np.einsum("ij,ij->i", on, across)[:, None] * across)
        return p, np.linalg.norm(q - p, axis=1), np.stack([across, on, np.cross(across, on)], axis=1)
    o, wide, F = frame(np.array([0.0, 1.0]))

    def at(uv):
        u, v = uv[:, 0], uv[:, 1]
        p, w, G = frame(u)
        x = (1.0 - u)[:, None] * ((a(v) - o[0]) @ F[0].T / wide[0]) + u[:, None] * ((b(v) - o[1]) @ F[1].T / wide[1])
        return p + w[:, None] * np.einsum("ni,nij->nj", x, G)
    return at


def _advance(at):
    """How fast the surface moves on along its sides at its slowest place, as a share of the sides' own speed: 1 where every line runs with the
    sides, 0 or less where the surface folds back over itself."""
    n, m = 129, 17
    uv = np.stack(np.meshgrid(np.linspace(0.0, 1.0, n), np.linspace(0.0, 1.0, m), indexing="ij"), axis=-1).reshape(-1, 2)
    d = np.diff(at(uv).reshape(n, m, 3), axis=0)
    way = 0.5 * (d[:, 0] + d[:, -1])
    return float((np.einsum("ijk,ik->ij", d, way) / np.maximum(np.einsum("ij,ij->i", way, way), 1e-300)[:, None]).min())


def _steady(a, b, sides, lines, tol):
    """`_carried`; where small waves of the sides (a scan's noise, facets) swing a high profile to and fro so far that the surface moves on at less
    than ADVANCE of the sides' speed, the turning is taken from smoother and smoother sides (Surfcore's own: Alias' recorded patches stay at
    0.57 and more; without it a rough mesh gave patches folded over themselves)."""
    at = _carried(a, b, *sides)
    best, share = (_advance(at), at), 0.003
    while best[0] < ADVANCE and share < 0.1:
        soft = [_Curve(S, max(tol, share * float(np.linalg.norm(np.diff(S, axis=0), axis=1).sum()))) for S in lines]
        at = _carried(a, b, *sides, soft)
        best, share = max(best, (_advance(at), at), key=lambda x: x[0]), 2.0 * share
    return best[1]


def _cuts(knots, a, b, upper):
    """Where the cells from a to b are cut: the middle one of the knots between (of two the upper or the lower), without any the middle; and whether
    there are any."""
    e = 1e-9
    i, j = np.searchsorted(knots, a + e), np.searchsorted(knots, b - e)
    n = j - i
    at = i + (n // 2 if upper else np.maximum(n - 1, 0) // 2)
    return np.where(n > 0, np.append(knots, 0.0)[np.minimum(at, len(knots))], 0.5 * (a + b)), n > 0


def _cells(at, ku, kv, size, mm):
    """The patch's parameter square divided as Alias 2027.1 does: cells (u0, u1, v0, v1), each cut by itself. A cell is cut across a direction
    when one of its sides that way is longer than `size`, bulges by more than SAG (measured at the middle, with knots inside also at the quarters
    and on the middle lines) or turns by more than TURN; one that passes, but whose centre lies more than SAG off the triangles on either
    diagonal, across the direction that bulges more, across both when they bulge alike or one is not enough. ku, kv: the curves' knots, where the
    cuts are made."""
    from .meshtess import _centre
    todo, done, count, tol, g = np.array([[0.0, 1.0, 0.0, 1.0]]), [], 0, SAG * mm, np.linspace(0.0, 1.0, 5)
    most, least = size * (1.0 + 1e-6), 0.01 * mm
    while len(todo):
        n = len(todo)
        if count + n > MOST_CELLS:
            raise ValueError("the patch needs tens of thousands of triangles: a longer Max edge length")
        us, vs = todo[:, :1] + (todo[:, 1:2] - todo[:, :1]) * g, todo[:, 2:3] + (todo[:, 3:] - todo[:, 2:3]) * g
        uv = np.stack([np.repeat(us[:, :, None], 5, axis=2), np.repeat(vs[:, None, :], 5, axis=1)], axis=3)
        p = at(uv.reshape(-1, 2)).reshape(n, 5, 5, 3)
        (mu, inu), (mv, inv) = _cuts(ku, todo[:, 0], todo[:, 1], False), _cuts(kv, todo[:, 2], todo[:, 3], True)

        def look(q, x, y, inner):
            """Bulge, length and turn of the cells' sides along the first axis of q; x, y: their parameters."""
            def sag(i, m, k, j):
                d = q[:, k, j] - q[:, i, j]
                return np.linalg.norm(np.cross(q[:, m, j] - q[:, i, j], d), axis=1) / np.maximum(np.linalg.norm(d, axis=1), 1e-300)
            bulge = np.maximum(sag(0, 2, 4, 0), sag(0, 2, 4, 4))
            more = np.max([sag(i, i + 1, i + 2, j) for i in (0, 2) for j in (0, 2, 4)] + [sag(0, 2, 4, 2)], axis=0)
            length = np.maximum(np.linalg.norm(q[:, 4, 0] - q[:, 0, 0], axis=1), np.linalg.norm(q[:, 4, 4] - q[:, 0, 4], axis=1))
            h, turn = 1e-5 * (x[:, 4] - x[:, 0]), np.zeros(n)
            for j in (0, 4):
                ends = []
                for i, s in ((0, 1.0), (4, -1.0)):
                    z = [x[:, i] + s * h, y[:, j]]
                    ends.append(s * (at(np.column_stack(z if q is p else z[::-1])) - q[:, i, j]))
                turn = np.maximum(turn, np.arctan2(np.linalg.norm(np.cross(*ends), axis=1), np.einsum("ij,ij->i", *ends)))
            return np.where(inner, np.maximum(bulge, more), bulge), length, turn
        (su, lu, tu), (sv, lv, tv) = look(p, us, vs, inu), look(p.transpose(0, 2, 1, 3), vs, us, inv)
        du, dv = ((s > tol) | (x > most) | (t > TURN) for s, x, t in ((su, lu, tu), (sv, lv, tv)))

        def centre(i, k, j, m):
            return _centre(p[:, i, j], p[:, k, j], p[:, k, m], p[:, i, m], p[:, (i + k) // 2, (j + m) // 2], False)
        bad = ~(du | dv) & (centre(0, 4, 0, 4) > tol)
        if bad.any():
            hu, hv = np.maximum(centre(0, 2, 0, 4), centre(2, 4, 0, 4)) <= tol, np.maximum(centre(0, 4, 0, 2), centre(0, 4, 2, 4)) <= tol
            even = np.minimum(su, sv) > 0.5 * np.maximum(su, sv)
            du, dv = du | bad & (even | (su > sv) | ~hv), dv | bad & (even | (sv > su) | ~hu)
        du, dv = du & (lu > least), dv & (lv > least)
        keep = ~(du | dv)
        done.append(todo[keep])
        count += int(keep.sum())
        nxt = []
        for i, j, on in ((0, 0, du | dv), (1, 0, du), (0, 1, dv), (1, 1, du & dv)):
            c = todo.copy()
            if i:
                c[:, 0] = mu
            else:
                c[:, 1] = np.where(du, mu, c[:, 1])
            if j:
                c[:, 2] = mv
            else:
                c[:, 3] = np.where(dv, mv, c[:, 3])
            nxt.append(c[on])
        todo = np.concatenate(nxt)
    return np.concatenate(done)


class Patch:
    """A patch: its points X (n, 3), their parameters uv (along the sides, along the profiles), its triangles F and its border `ring` (point
    numbers in order; it starts with the first side)."""

    def __init__(self, at, cells):
        key = np.round(cells * 2 ** 40).astype(np.int64)
        corner = np.stack([key[:, [0, 2]], key[:, [1, 2]], key[:, [1, 3]], key[:, [0, 3]]], axis=1)
        q, n = np.unique(corner.reshape(-1, 2), axis=0, return_inverse=True)
        n = n.reshape(-1, 4)
        self.uv = q / 2.0 ** 40
        self.X = at(self.uv)
        # the points on each line of the cells: neighbours of different size share all of them
        rows, cols = {}, {}
        for i, (u, v) in enumerate(q.tolist()):                       # (sorted by u, then v)
            cols.setdefault(u, []).append((v, i))
            rows.setdefault(v, []).append((u, i))

        def between(line, a, b):
            return [i for _x, i in line[bisect.bisect_right(line, (a, len(q))):bisect.bisect_left(line, (b, -1))]]
        F = []
        for (u0, u1, v0, v1), (a, b, c, d) in zip(key.tolist(), n.tolist()):
            low, right = between(rows[v0], u0, u1), between(cols[u1], v0, v1)
            top, left = between(rows[v1], u0, u1)[::-1], between(cols[u0], v0, v1)[::-1]
            if low or right or top or left:
                F += _fill([a, *low, b, *right, c, *top, d, *left], self.X, q)
            else:
                F += [(a, b, d), (b, c, d)]                           # (Alias' diagonal)
        self.F = np.array(F, np.int64)
        lo, hi = 0, 2 ** 40
        self.ring = np.array([i for _x, i in rows[lo][:-1]] + [i for _x, i in cols[hi][:-1]] + [i for _x, i in rows[hi][:0:-1]] + [i for _x, i in cols[lo][:0:-1]])

    def sides(self):
        """The points of the two sides that run beside the hole."""
        return self.X[(self.uv[:, 1] == 0.0) | (self.uv[:, 1] == 1.0)]


def _fill(ring, X, q):
    """A cell with further points on its sides (numbers in order) as triangles, none of them flat: the way with the shortest lines across."""
    n = len(ring)
    P, Q = X[ring], q[ring].tolist()
    far = np.linalg.norm(P[:, None] - P[None], axis=2).tolist()
    best, way = {(i, i + 1): 0.0 for i in range(n)}, {}
    for w in range(2, n):
        for i in range(n - w):
            j = i + w
            low, at = math.inf, None
            for m in range(i + 1, j):
                if (Q[m][0] - Q[i][0]) * (Q[j][1] - Q[i][1]) == (Q[m][1] - Q[i][1]) * (Q[j][0] - Q[i][0]):
                    continue
                x = best[i, m] + best[m, j]
                if x < low:
                    low, at = x, m
            best[i, j], way[i, j] = low + (far[i][j] if w < n - 1 else 0.0), at
    out, todo = [], [(0, n - 1)]
    while todo:
        i, j = todo.pop()
        if j - i > 1:
            m = way[i, j]
            out.append((ring[i], ring[m], ring[j]))
            todo += [(i, m), (m, j)]
    return out


def own_limit(V, T, tris):
    """The Max edge length Alias takes while none is typed in: 1.1 x the side of the mesh's cells (recorded on cells of 5 mm: an edge of 5.47 mm
    stays, one of 5.525 is halved; also right for cells of 2.5 and 10 x 5 mm). The cells: the triangles `tris` under the profiles."""
    q = V[T[tris]]
    return 1.1 * float(np.median(np.linalg.norm(q - np.roll(q, -1, axis=1), axis=2)))


def build(V, T, points, view, size=None, mm=None, fit=None):
    """The patch between two profiles (their four end points on the mesh, rows of `points`), seen along `view`: (`Patch`, the triangles the
    profiles run over). size: Max edge length, for the edges along and across, each direction by itself; None: `own_limit`. mm: a millimetre in
    the units of V, fit: how near the curves keep to the mesh's sections (None: the scene's unit and position tolerance)."""
    if mm is None:
        from .units import mm_per_unit
        mm = 1.0 / mm_per_unit(bpy.context.scene)
    if fit is None:
        fit = float(bpy.context.scene.surfcore_tol_position)
    view = _unit(np.asarray(view, float))
    p0, p1, q0, q1 = np.asarray(points, float).reshape(4, 3)

    def flat(x):
        return x - (x @ view) * view
    # drawn opposite ways: the sides between the profiles would cross
    if np.linalg.norm(flat(q0 - p0)) + np.linalg.norm(flat(q1 - p1)) > np.linalg.norm(flat(q1 - p0)) + np.linalg.norm(flat(q0 - p1)):
        q0, q1 = q1, q0
    A, tris = section(V, T, p0, p1, view)
    B, more = section(V, T, q0, q1, view)
    if size is None:
        size = own_limit(V, T, tris + more)
    if np.linalg.norm(0.5 * (B[0] + B[-1]) - 0.5 * (A[0] + A[-1])) < 1e-9 * float(np.ptp(V, axis=0).max()):
        raise ValueError("the two profiles lie on one another")
    tol = FIT * fit
    a, b = _Profile(A), _Profile(B)
    try:
        lines = [section(V, T, *ends, view)[0] for ends in ((p0, q0), (p1, q1))]
        sides = [_Curve(S, tol) for S in lines]
        at, ku = _steady(a, b, sides, lines, tol), np.union1d(sides[0].knots, sides[1].knots)
    except ValueError:                               # a gap beside the hole
        at, ku = _flowline(V, T, a, b, size), np.zeros(0)
    return Patch(at, _cells(at, ku, np.union1d(a.knots, b.knots), size, mm)), sorted(set(tris) | set(more))


def _flowline(V, T, a, b, size):
    """The surface where the mesh has a gap along a side (Surfcore's own): the profiles a and b carried along one flowline between their middles, a
    cubic with the mesh's slope at the profiles' ends. (a function as `_carried`'s)"""
    A, B = a(np.array([0.0, 1.0])), b(np.array([0.0, 1.0]))
    N = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    f0, f1 = 0.5 * (A[0] + A[1]), 0.5 * (B[0] + B[1])
    way = f1 - f0

    def slope(S):
        n = _unit(_normal_at(V, T, N, S[0], 0.25 * size) + _normal_at(V, T, N, S[-1], 0.25 * size))
        t = way - (way @ n) * n
        if t @ way < 1e-3 * way @ way:
            raise ValueError("the mesh stands across the way from one profile to the other")
        return _unit(t)
    t0, t1 = slope(A), slope(B)
    u = np.linspace(0.0, 1.0, 65)[:, None]
    speed = float(np.linalg.norm(way))
    for _ in range(20):                              # as fast as the flowline is long
        F = (2 * u ** 3 - 3 * u ** 2 + 1) * f0 + (u ** 3 - 2 * u ** 2 + u) * speed * t0 + (3 * u ** 2 - 2 * u ** 3) * f1 + (u ** 3 - u ** 2) * speed * t1
        speed = float(np.linalg.norm(np.diff(F, axis=0), axis=1).sum())
    d0, d1 = speed * t0, speed * t1
    w0 = np.cross(d0, 6 * way - 4 * d0 - 2 * d1) / (d0 @ d0)                  # how fast the flowline turns at its ends
    w1 = np.cross(d1, 2 * d0 + 4 * d1 - 6 * way) / (d1 @ d1)
    back, on = _turn(t1, t0), _turn(t0, t1)

    def at(uv):
        u, p, q = uv[:, :1], a(uv[:, 1]), b(uv[:, 1])
        x, y = p - f0, q - f1
        e0, e1 = d0 + np.cross(w0, x) - x + y @ back.T, d1 + np.cross(w1, y) + y - x @ on.T
        return (2 * u ** 3 - 3 * u ** 2 + 1) * p + (u ** 3 - 2 * u ** 2 + u) * e0 + (3 * u ** 2 - 2 * u ** 3) * q + (u ** 3 - u ** 2) * e1
    return at


def grid(P, up=None):
    """A `Patch`'s points and triangles, turned so that they face `up`; its border as a ring of point numbers."""
    X, F = P.X, P.F
    if up is not None and np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]]).sum(axis=0) @ up < 0.0:
        F = F[:, [0, 2, 1]]
    return X, F, P.ring


# ---------------------------------------------------------------------------------------- Stitch

def _inside(Q, ring):
    from .importing import _inside_many
    return _inside_many(Q, [ring])


def _touching(X, T, ring, eps):
    """Masks of the triangles (flat corners X[T]): those a side of the polygon `ring` comes within eps of, and the others it covers."""
    tri = X[T]
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    out, covered = np.zeros(len(T), bool), np.zeros(len(T), bool)
    rest = np.flatnonzero(((hi >= ring.min(axis=0) - eps) & (lo <= ring.max(axis=0) + eps)).all(axis=1))
    covered[rest] = _inside(tri[rest].reshape(-1, 2), ring).reshape(-1, 3).any(axis=1)
    a, b = ring, np.roll(ring, -1, axis=0)
    for i in range(len(ring)):                       # a side of the ring that comes near a triangle: no line of the six parts them
        near = rest[((hi[rest] >= np.minimum(a[i], b[i]) - eps) & (lo[rest] <= np.maximum(a[i], b[i]) + eps)).all(axis=1)]
        if not len(near):
            continue
        q, apart = tri[near], np.zeros(len(near), bool)
        s = np.array([a[i], b[i]])
        d = b[i] - a[i]
        m = np.array([-d[1], d[0]]) / max(float(np.hypot(*d)), 1e-300)
        h = (q - a[i]) @ m
        apart |= (h > eps).all(axis=1) | (h < -eps).all(axis=1)
        for j in range(3):
            e = q[:, (j + 1) % 3] - q[:, j]
            m = np.column_stack([-e[:, 1], e[:, 0]]) / np.maximum(np.hypot(*e.T), 1e-300)[:, None]
            h = np.einsum("nij,nj->ni", s[None] - q[:, j][:, None], m)
            m = np.sign(np.einsum("ij,ij->i", q[:, (j + 2) % 3] - q[:, j], m))
            apart |= (h * m[:, None] < -eps).all(axis=1)
        out[near[~apart]] = True
    return out, covered & ~out


def stitch(V, T, P, seeds, view, tol):
    """The mesh with the patch P (from `build`) in it: cut along the patch's border as seen along `view`, everything inside dropped (only what
    hangs together with the triangles `seeds`, on their side). Returns (points: V, then the patch's, then new ones on its border; triangles; the
    old triangle each comes from, -1 the patch's; border sides of the patch that met no mesh)."""
    from mathutils.geometry import delaunay_2d_cdt
    view = _unit(np.asarray(view, float))
    e1 = _unit(np.cross(view, np.eye(3)[int(np.argmin(np.abs(view)))]))
    E = np.stack([e1, np.cross(view, e1)], axis=1)                 # (view comes towards us: turned below when not)
    N = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    up = N[seeds].sum(axis=0)
    if up @ np.cross(E[:, 0], E[:, 1]) < 0.0:
        E = E[:, ::-1]
    X3, F, ring = grid(P, up)
    mid, scale = X3.mean(axis=0), float(np.ptp(X3 @ E, axis=0).max())
    X, R = (V - mid) @ E / scale, (X3 - mid) @ E / scale           # seen from above the mesh, about 1 across (Blender works in float32)
    Q = R[ring]
    n = len(ring)
    if 0.5 * np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1]) < 0.0:
        ring, Q = ring[::-1], Q[::-1]
    eps = 2e-6
    # the part of the mesh under the patch: facing the same way, hanging together
    front = np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]]) > 1e-14
    zone = np.flatnonzero(front)
    edge, inner = _touching(X, T[zone], Q, 4.0 * eps)
    edge, zone = edge[edge | inner], zone[edge | inner]
    if not np.isin(seeds, zone).any():
        raise ValueError("the patch does not lie on the mesh")
    part = mc.components(T[zone])
    part = np.isin(part, np.unique(part[np.isin(zone, seeds)]))
    edge, zone = edge[part], zone[part]
    rest = np.setdiff1d(np.arange(len(T)), zone)
    zone = zone[edge]                                # (what the patch covers whole is just dropped)
    # how far the patch's sides are off the mesh
    from mathutils.bvhtree import BVHTree
    u, t = np.unique(T[zone], return_inverse=True)
    t = t.reshape(-1, 3)
    tree = BVHTree.FromPolygons((V[u] - mid).tolist(), t.tolist())
    off = max(d if d is not None else math.inf for d in (tree.find_nearest(x)[3] for x in (P.sides() - mid).tolist()))
    if off > tol:
        raise SidesOff(off)
    k = len(u)
    pts = np.concatenate([X[u], Q])
    out = delaunay_2d_cdt([tuple(x) for x in pts.tolist()], [], [tuple(x) for x in t.tolist()] + [tuple(range(k, k + n))], 0, eps)
    co, faces, ov, of = np.array([x[:] for x in out[0]], float).reshape(-1, 2), out[2], out[3], out[5]
    of_ring = len(t)
    keep, src, inner, beside = [], [], set(), set()
    for f, o in zip(faces, of):
        if of_ring in o:
            inner.update(f)
            continue
        beside.update(f)
        if not o:
            continue
        o = [x for x in o if x < of_ring]
        keep.append(list(f))
        src.append(o[0])
    # its points: the ring's, the mesh's, or new ones on a side of the ring
    num, splits = np.full(len(co), -1), {}
    nv = len(V)
    outer = set(np.unique(T[rest]).tolist())
    swap, new = {}, []
    used = np.unique(np.array(keep, int).reshape(-1)) if keep else np.zeros(0, int)
    A, D = Q, np.roll(Q, -1, axis=0) - Q
    for i in used.tolist():
        mine = [x for x in ov[i] if x >= k]
        old = [int(u[x]) for x in ov[i] if x < k]
        if mine:
            r = nv + int(ring[mine[0] - k])
            fixed = next((x for x in old if x in outer), None)
            if fixed is not None:                    # a corner the rest of the mesh uses too: the patch takes its place
                swap[r], r = fixed, fixed
            for x in mine[1:]:
                swap[nv + int(ring[x - k])] = r
            num[i] = r
        elif old and not (i in inner and i in beside):
            num[i] = old[0]
        else:                                        # on a side of the ring: one of the mesh's points, or where a side of the mesh crosses it
            w = co[i] - A
            h = np.clip(np.einsum("ij,ij->i", w, D) / np.maximum(np.einsum("ij,ij->i", D, D), 1e-300), 0.0, 1.0)
            d = np.linalg.norm(w - h[:, None] * D, axis=1)
            j = int(np.argmin(d))
            if d[j] > 20.0 * eps:
                raise ValueError("the mesh folds over itself under the patch, seen from here")
            num[i] = old[0] if old else nv + len(X3) + len(new)
            splits.setdefault(j, []).append((float(h[j]), int(num[i])))
            if not old:
                a, b = X3[ring[j]], X3[ring[(j + 1) % n]]
                new.append(a + h[j] * (b - a))
    K = num[np.array(keep, int).reshape(-1, 3)] if keep else np.zeros((0, 3), np.int64)
    X3n = np.concatenate([X3, np.array(new, float).reshape(-1, 3)])
    # the patch's triangles along its border get the new points too
    G = [tuple(x) for x in (F + nv).tolist()]
    if splits:
        side = {}
        for g, f in enumerate(F.tolist()):
            for j in range(3):
                side[(f[j], f[(j + 1) % 3])] = (g, j)
        gone, extra = set(), []
        cuts = {}
        for j, xs in splits.items():
            a, b = int(ring[j]), int(ring[(j + 1) % n])
            xs = [x for _h, x in sorted(xs)]
            g = side.get((a, b))
            if g is None:
                g, xs = side[(b, a)], xs[::-1]
            cuts.setdefault(g[0], {})[g[1]] = xs
        for g, by in cuts.items():
            gone.add(g)
            extra += _fan([nv + int(x) for x in F[g]], [by.get(j, []) for j in range(3)])
        G = [x for g, x in enumerate(G) if g not in gone] + extra
    G = np.array(G, np.int64).reshape(-1, 3)
    for a, b in swap.items():
        G[G == a] = b
        K[K == a] = b
    out_t = np.concatenate([T[rest], K, G])
    old = np.concatenate([rest, zone[np.array(src, int)] if src else np.zeros(0, np.int64), np.full(len(G), -1)])
    flat = (out_t[:, 0] == out_t[:, 1]) | (out_t[:, 1] == out_t[:, 2]) | (out_t[:, 2] == out_t[:, 0])
    out_t, old = out_t[~flat], old[~flat]
    P_all = np.concatenate([V, X3n])
    _e, inv, count, _u = mc.half_edges(out_t)
    m = len(out_t)
    lone = (count[inv] == 1) & (old[np.arange(3 * m) % m] < 0)
    return P_all, out_t, old, int(lone.sum())


def _fan(corners, sides):
    """A triangle with points on its sides (sides[i]: from corner i to the next) as triangles, none of them flat."""
    i = max(range(3), key=lambda i: len(sides[i]))
    a, b, c = (corners[(i + j) % 3] for j in range(3))
    ab, bc, ca = (sides[(i + j) % 3] for j in range(3))
    if not ab:
        return [(a, b, c)]
    line = [a, *ab, b]
    out = [(c, x, y) for x, y in zip(line[1:-2], line[2:-1])]          # from the corner across, the first and the last with the other sides
    rim = [c, *ca, a]
    out += [(line[1], x, y) for x, y in zip(rim[:-1], rim[1:])]
    rim = [b, *bc, c]
    return out + [(line[-2], x, y) for x, y in zip(rim[:-1], rim[1:])]


# ---------------------------------------------------------------------------------------- the tool

def _length(context, x):
    from .units import mm_per_unit
    return f"{x * mm_per_unit(context.scene):.2f} mm"


def put_in(ob, points, view, size, tol):
    """Build and Stitch on an object's mesh: (triangles of the patch, its border sides that met no mesh). size None: the mesh's own limit."""
    V, T, F = mc.arrays(ob)
    P, seeds = build(V, T, points, view, size)
    W, G, old, lone = stitch(V, T, P, seeds, view, tol)
    used, g = np.unique(G, return_inverse=True)
    g = g.reshape(-1, 3)
    n = len(V)
    new = used >= n
    local = np.empty((len(used), 3))
    local[~new] = mc.positions(ob.data)[used[~new]]
    local[new] = mc.to_local(ob, W[used[new]])
    # maps and colours: a new point takes those of the mesh's point nearest to it, a new triangle those of the first one under the profile
    verts = used.copy()
    if new.any():
        from mathutils.kdtree import KDTree
        near = np.unique(T[seeds])
        tree = KDTree(len(near))
        for i, x in zip(near.tolist(), V[near].tolist()):
            tree.insert(x, i)
        tree.balance()
        verts[new] = [tree.find(x)[1] for x in W[used[new]].tolist()]
    mc.replace_mesh(ob, local, g[:, [0, 2, 1]] if mc.mirrored(ob) else g, F[np.where(old < 0, seeds[0], old)], verts)
    return int((old < 0).sum()), lone


class SURFCORE_OT_mesh_patch(bpy.types.Operator):
    """Mesh Patch: close a hole of a mesh with the shape of the mesh beside it. Click the mesh, then the two ends of a profile on one side of the
    hole and of one on the other side, each longer than the hole; Build shows the patch, Stitch makes it part of the mesh"""
    bl_idname = "surfcore.mesh_patch"
    bl_label = "Mesh Patch"
    bl_options = {'REGISTER', 'UNDO'}
    method: EnumProperty(name="Method", default='PROFILES', options={'HIDDEN', 'SKIP_SAVE'}, items=[
        ('PROFILES', "Between Profiles", "The section under one profile carried over to the other (Alias)"),
        ('HOLES', "Whole Holes", "Every hole of the picked meshes filled following the curvature round it (Surfcore's own)")])
    mesh: StringProperty(name="Mesh", options={'HIDDEN', 'SKIP_SAVE'})
    points: FloatVectorProperty(size=12, options={'HIDDEN', 'SKIP_SAVE'})
    view: FloatVectorProperty(size=3, default=(0.0, 0.0, -1.0), options={'HIDDEN', 'SKIP_SAVE'})
    tessellation_size: FloatProperty(name="Max edge length", default=0.01, min=1e-7, unit='LENGTH', precision=4,
                                     description="No edge of the patch along or across is longer than this (Alias: 10 mm); Whole Holes: the distance "
                                                 "between the patch's vertices")
    mesh_limit: BoolProperty(name="Edges like the mesh's", default=False, options={'HIDDEN', 'SKIP_SAVE'},
                             description="Take the length of the mesh's own cells in place of Max edge length, as Alias until a value is typed in")
    stitch_patch: BoolProperty(name="Stitch Patch", default=False,
                               description="Make the patch part of the mesh (Alias' Stitch button); off: a new mesh beside it")
    stitch_tolerance: FloatProperty(name="Stitch tolerance", default=0.0005, min=0.0, unit='LENGTH', precision=5,
                                    description="How far the patch's sides may lie off the mesh (Alias: 0.5 mm); Whole Holes: border vertices closer "
                                                "than this are welded")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        if self.method == 'HOLES':
            col.label(text="Whole Holes (Surfcore's own)")
        col.prop(self, "tessellation_size")
        col.prop(self, "stitch_patch")
        sub = col.row()
        sub.enabled = self.stitch_patch
        sub.prop(self, "stitch_tolerance")

    def execute(self, context):
        if self.method == 'HOLES':
            return self.holes(context)
        if not self.mesh:
            from .meshtools import _meshes
            ms = list(_meshes(context))
            if ms and not any(len(o.data.polygons) for o in ms):
                self.report({'WARNING'}, "Mesh Patch: the picked mesh has no faces")
                return {'CANCELLED'}
            if start_in_view(bpy.ops.surfcore.mesh_patch_click):
                return {'FINISHED'}
        ob = bpy.data.objects.get(self.mesh)
        if ob is None or ob.type != 'MESH':
            self.report({'INFO'}, "Mesh Patch: click a mesh, then the two end points of a profile on either side of the hole")
            return {'CANCELLED'}
        size = None if self.mesh_limit else self.tessellation_size
        try:
            if self.stitch_patch:
                n, lone = put_in(ob, self.points, self.view, size, self.stitch_tolerance)
                made = ob
            else:
                V, T, _F = mc.arrays(ob)
                P, seeds = build(V, T, self.points, self.view, size)
                N = np.cross(V[T[seeds, 1]] - V[T[seeds, 0]], V[T[seeds, 2]] - V[T[seeds, 0]]).sum(axis=0)
                X, G, _ring = grid(P, N)
                made = mc.new_object(ob.name + " patch", X, G, ob, ob.data.polygons[0].use_smooth)
                n, lone = len(G), 0
        except SidesOff as e:
            self.report({'WARNING'}, f"Mesh Patch: the patch's sides are up to {_length(context, e.off)} off the mesh: profiles longer than the hole on "
                                     "both ends, or a larger Stitch tolerance")
            return {'CANCELLED'}
        except ValueError as e:
            self.report({'WARNING'}, f"Mesh Patch: {e}")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        made.select_set(True)
        context.view_layer.objects.active = made
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'WARNING'} if lone else {'INFO'}, f"Mesh Patch: {ob.name}: {n} triangles" + (" stitched in" if self.stitch_patch else "")
                    + (f"; {lone} sides of the patch lie over a gap and stay open" if lone else "") + mc.modifiers_note(ob))
        return {'FINISHED'}

    def holes(self, context):
        """Every hole of the picked meshes filled whole (Surfcore's own; what this tool did before Alias' way was recorded)."""
        import bmesh
        from . import meshholes as mh
        from .meshtools import _in_world, _meshes
        ms = [o for o in {o.data: o for o in _meshes(context)}.values() if len(o.data.polygons)]       # (objects that share a mesh: it is changed once)
        if not ms:
            bare = [o.name for o in _meshes(context)]
            self.report({'WARNING'} if bare else {'INFO'}, "Mesh Patch: " + ("no faces in " + ", ".join(bare) if bare else "pick one or more meshes"))
            return {'CANCELLED'}
        out, made, total, left = [], [], 0, []
        for ob in ms:
            V, T, _F = mc.arrays(ob)
            P, F, n, why = mh.fill(V, T, 10 ** 9, size=self.tessellation_size)
            left += [f"{ob.name}: {w}" for w in why]
            if mc.unjoined(T):
                self.report({'WARNING'}, f"Mesh Patch: {ob.name}: no two triangles are joined: Mesh Weld Vertices first")
                continue
            total += n
            if not n:
                continue
            out.append(f"{ob.name}: {n} hole(s), {len(F)} triangles")
            if self.stitch_patch:
                try:
                    mh.append(ob, P, F)
                except ValueError as e:
                    left.append(str(e))
                    continue
                if self.stitch_tolerance > 0.0:
                    rim = np.unique(F[F < len(V)])

                    def weld(bm, tol, rim=rim):
                        bm.verts.ensure_lookup_table()
                        bmesh.ops.remove_doubles(bm, verts=[bm.verts[i] for i in rim if bm.verts[i].is_boundary], dist=tol)
                    if rim.size and mc.boundaries(np.concatenate([T, F])) > 1:
                        _in_world(ob, self.stitch_tolerance, weld)
            else:
                used, t = np.unique(F, return_inverse=True)
                made.append(mc.new_object(ob.name + " patch", np.concatenate([V, P])[used], t.reshape(-1, 3), ob,
                                          ob.data.polygons[0].use_smooth))
        if made:
            for o in context.selected_objects:
                o.select_set(False)
            for o in made:
                o.select_set(True)
            context.view_layer.objects.active = made[-1]
        self.report({'INFO'} if total and not left else {'WARNING'},
                    "Mesh Patch: " + ("; ".join(out) if out else "no holes found") + ("; " + "; ".join(left) if left else ""))
        return {'FINISHED'} if total else {'CANCELLED'}


def typed_in(scene):
    """Whether Max edge length was ever set in this scene; until then the patch's edges go with the mesh's (as Alias)."""
    return "surfcore_meshpatch_edge_m" in scene


class SURFCORE_OT_mesh_patch_click(_Step, bpy.types.Operator):
    """Mesh Patch, the clicks in the view (Alias): the mesh, the first profile's two end points, the second one's; points can be moved; Build shows
    the patch, Stitch puts it in. The patch is only shown: leaving the tool without Stitch leaves the mesh as it was"""
    bl_idname = "surfcore.mesh_patch_click"
    bl_label = "Mesh Patch"
    bl_options = {'INTERNAL'}
    TITLE = "Mesh Patch"

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        return self.begin(context)

    def begin(self, context):
        self.ends, self.patch, self.lines, self.view = [], None, [None, None], None
        return _Step.begin(self, context)

    def take(self, context, ob):
        self.mesh, self.ends, self.patch, self.lines = ob.name, [], None, [None, None]
        V, T, _F = mc.arrays(ob)
        self.data = V, T

    def prompt(self, context):
        if not self.mesh:
            say = "select a mesh"
        elif len(self.ends) < 4:
            say = ("place or move first profile end point", "place or move second profile end point",
                   "place or move the second profile's first end point, across the hole", "place or move the second profile's second end point")[len(self.ends)]
        elif self.patch is None:
            say = "move points or press Build (Enter)"
        else:
            say = "Stitch (Enter) puts the patch into the mesh; moving a point takes it away"
        context.workspace.status_text_set("Mesh Patch: " + say + " (Esc ends)")

    def buttons(self):
        on = set()
        if len(self.ends) == 4:
            on = {"Stitch"} if self.patch is not None else {"Build"}
        return ["Done", "Fill Whole Holes", "Build", "Stitch"], on

    def draw_options(self, layout, context):
        box = layout.box()
        box.label(text="Mesh Patch Control", icon='MESH_GRID')
        box.prop(context.scene, "surfcore_meshpatch_edge")
        box.prop(context.scene, "surfcore_meshpatch_tolerance")

    def press(self, context, name):
        s = context.scene
        if name == "Done":
            self.end(context)
            return {'FINISHED'}
        if name == "Fill Whole Holes":
            if not self.mesh:
                return {'RUNNING_MODAL'}
            ob = bpy.data.objects[self.mesh]
            self.end(context)
            for o in context.selected_objects:
                o.select_set(False)
            ob.select_set(True)
            context.view_layer.objects.active = ob
            bpy.ops.surfcore.mesh_patch('EXEC_DEFAULT', True, method='HOLES', tessellation_size=s.surfcore_meshpatch_edge, stitch_patch=True,
                                        stitch_tolerance=s.surfcore_meshpatch_tolerance)
            return {'FINISHED'}
        if len(self.ends) < 4:
            return {'RUNNING_MODAL'}
        if name == "Build":
            try:
                self.patch = build(*self.data, self.ends, self.view, s.surfcore_meshpatch_edge if typed_in(s) else None)[0]
            except ValueError as e:
                self.report({'INFO'}, f"Mesh Patch: {e}")
                return {'RUNNING_MODAL'}
        elif self.patch is not None:
            ob = bpy.data.objects[self.mesh]
            done = bpy.ops.surfcore.mesh_patch('EXEC_DEFAULT', mesh=ob.name, points=[float(x) for p in self.ends for x in p],
                                               view=[float(x) for x in self.view], tessellation_size=s.surfcore_meshpatch_edge,
                                               mesh_limit=not typed_in(s), stitch_patch=True,
                                               stitch_tolerance=s.surfcore_meshpatch_tolerance)
            if done == {'FINISHED'}:
                bpy.ops.ed.undo_push(message="Mesh Patch")
                self.mesh, self.ends, self.patch, self.lines, self.seen = "", [], None, [None, None], None
        self.prompt(context)
        return {'RUNNING_MODAL'}

    def look(self, context, mouse):
        """The direction of sight, towards the middle of the points; the sections are cut along it."""
        rv = self.region.data
        if rv.is_perspective:
            eye = np.array(rv.view_matrix.inverted().translation)
            self.view = _unit(np.mean(self.ends, axis=0) - eye)
        else:
            from . import viewmath as view3d_utils
            self.view = _unit(np.array(view3d_utils.region_2d_to_vector_3d(self.region, rv, mouse), float))

    def trace(self):
        """The mesh's sections under the profiles, for the drawing (a straight line where there is none)."""
        for i in (0, 1):
            e = self.ends[2 * i:2 * i + 2]
            self.lines[i] = None
            if len(e) == 2:
                try:
                    self.lines[i] = section(*self.data, np.array(e[0]), np.array(e[1]), self.view)[0]
                except ValueError:
                    self.lines[i] = np.array(e, float)

    def drag(self, context, event, mouse):
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.hold = None
            self.trace()
            self.prompt(context)
        elif event.type == 'MOUSEMOVE':
            h = self.hit(context, mouse)
            if h is not None:
                self.ends[self.hold] = [float(x) for x in h[1]]
                self.patch, self.lines[self.hold // 2] = None, None
                self.look(context, mouse)
        return {'RUNNING_MODAL'}

    def act(self, context, event, mouse):
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self.press(context, "Stitch" if self.patch is not None else "Build")
        if event.type in {'BACK_SPACE', 'DEL'} and event.value == 'PRESS' and self.ends:
            self.ends.pop()
            self.patch = None
            if self.ends:
                self.trace()
            self.prompt(context)
            return {'RUNNING_MODAL'}
        if event.type != 'LEFTMOUSE':
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if not self.mesh:
            h = self.hit(context, mouse, True)
            if h is not None:
                self.take(context, h[0])
                self.prompt(context)
            return {'RUNNING_MODAL'}
        if self.ends:
            rv = self.region.data
            d = np.linalg.norm(project(np.array(self.ends, float), rv.perspective_matrix, self.region.width, self.region.height)
                               - np.array(mouse, float), axis=1)
            if np.nanmin(d) <= 12.0:
                self.hold = int(np.nanargmin(d))
                return {'RUNNING_MODAL'}
        h = self.hit(context, mouse) if len(self.ends) < 4 else None
        if h is not None:
            self.ends.append([float(x) for x in h[1]])
            self.hold = len(self.ends) - 1                # held down it slides at once
            self.look(context, mouse)
            self.prompt(context)
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        if not self.mesh or not self.ends:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        sh.bind()
        if self.patch is not None:
            X, G, _ring = grid(self.patch)
            X = X.astype(np.float32)
            sh.uniform_float("color", (0.3, 0.75, 1.0, 0.35))
            batch_for_shader(sh, 'TRIS', {"pos": X}, indices=G.tolist()).draw(sh)
            sh.uniform_float("color", (0.1, 0.35, 0.6, 0.8))
            batch_for_shader(sh, 'LINES', {"pos": X}, indices=np.concatenate([G[:, :2], G[:, 1:]]).tolist()).draw(sh)
        sh.uniform_float("color", (0.1, 0.9, 0.2, 1.0))
        gpu.state.line_width_set(2.0)
        for i, line in enumerate(self.lines):
            line = np.array(self.ends[2 * i:2 * i + 2], float) if line is None else line
            if len(line) > 1:
                batch_for_shader(sh, 'LINE_STRIP', {"pos": line.astype(np.float32)}).draw(sh)
        gpu.state.line_width_set(1.0)
        dots.draw(self.ends, 9.0, (1.0, 0.85, 0.1, 1.0))
        gpu.state.blend_set('NONE')


def register_scene():
    from .units import real_length_property
    S = bpy.types.Scene
    S.surfcore_meshpatch_edge = real_length_property("surfcore_meshpatch_edge_m", 0.01, name="Max edge length", min=1e-7, precision=4,
                                                     description="No edge of the patch along or across is longer than this. Until a value is set, the edges are "
                                                                 "about as long as the mesh's (as Alias)")
    S.surfcore_meshpatch_tolerance = real_length_property("surfcore_meshpatch_tolerance_m", 0.0005, name="Stitch tolerance", min=0.0, precision=5,
                                                          description="How far the patch's sides may lie off the mesh (Alias: 0.5 mm)")


def unregister_scene():
    for p in ("edge", "tolerance"):
        if hasattr(bpy.types.Scene, "surfcore_meshpatch_" + p):
            delattr(bpy.types.Scene, "surfcore_meshpatch_" + p)


CLASSES = (SURFCORE_OT_mesh_patch, SURFCORE_OT_mesh_patch_click)
