# SPDX-License-Identifier: GPL-3.0-or-later
"""NURBS to Mesh: surfaces as triangles within a chordal tolerance and an edge length (Alias 2027.1,
alias_check/MESH_TOOLS_2027.md). Displacement Map to Mesh divides by a rule of its own: `displacement_cells`.

Alias halves cells of the parameter rectangle (13 one-span test surfaces, 2026-12-16; 12 come out with Alias' vertices, of
the cubic one 51 of 58): in u and / or v where the middle of a side lies farther than the Tolerance from the middle of its
chord, or a side is longer than Max edge length. A cell whose sides pass and that was halved equally often both ways is
also tested at its centre, against the triangles on either diagonal: where that fails it is halved in the direction with the
larger sag when that is enough, in both otherwise or with equal sags. Cells halved more often one way are not tested at the
centre (so Alias goes past the Tolerance on a twisted strip).
The points are joined by a constrained Delaunay triangulation in the parameter plane, so cells of different sizes meet
without gaps; trim loops are constraints, what lies outside them is dropped."""
import numpy as np

from .importing import _densify, _inside_many, _thin

MOST_CELLS = 400_000


def _seg(p, a, b):
    """Distance of points from segments (rows)."""
    d = b - a
    t = np.clip(np.einsum("ij,ij->i", p - a, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-300), 0.0, 1.0)
    return np.linalg.norm(p - a - t[:, None] * d, axis=1)


def _off_plane(m, a, b, c):
    """Distance of points from the planes of triangles (rows)."""
    n = np.cross(b - a, c - a)
    return np.abs(np.einsum("ij,ij->i", m - a, n)) / np.maximum(np.linalg.norm(n, axis=1), 1e-300)


def _centre(c00, c10, c11, c01, m, both):
    """The centre's distance from the triangles on each diagonal, the larger of the two diagonals'; of the two triangles on
    one the farther (both False) or the nearer (True)."""
    f = np.minimum if both else np.maximum
    return np.maximum(f(_off_plane(m, c00, c10, c11), _off_plane(m, c11, c01, c00)),
                      f(_off_plane(m, c10, c11, c01), _off_plane(m, c01, c00, c10)))


def _inner_knots(knots, deg):
    k = np.asarray(knots, float)
    lo, hi = k[deg], k[len(k) - deg - 1]
    return lo, hi, np.unique(k[(k > lo) & (k < hi)])


def _has_knot(ks, a, b):
    if not len(ks):
        return np.zeros(len(a), bool)
    eps = 1e-9 * (b - a)
    return np.searchsorted(ks, b - eps) > np.searchsorted(ks, a + eps)


def _halve(todo, deep, du, dv):
    """The cells halved in u (mask du) and / or v (dv), the others dropped; `deep`: numbers kept with each cell, the first two
    counting its halvings in u and in v."""
    nxt, lev = [np.zeros((0, 4))], [np.zeros((0, deep.shape[1]), int)]
    um, vm = 0.5 * (todo[:, 0] + todo[:, 1]), 0.5 * (todo[:, 2] + todo[:, 3])
    for mask, parts in ((du & ~dv, ((0, 0), (1, 0))), (dv & ~du, ((0, 0), (0, 1))), (du & dv, ((0, 0), (1, 0), (0, 1), (1, 1)))):
        if not mask.any():
            continue
        in_u, in_v = (1, 0) in parts, (0, 1) in parts
        for a, b in parts:
            c, d = todo[mask].copy(), deep[mask].copy()
            if in_u:
                c[:, 1 - a] = um[mask]
            if in_v:
                c[:, 3 - b] = vm[mask]
            d[:, :2] += [int(in_u), int(in_v)]
            nxt.append(c)
            lev.append(d)
    return np.concatenate(nxt), np.concatenate(lev)


def cells(surf, evaluate, tol, max_edge):
    """The divided parameter rectangle: (n, 4) array of u0, u1, v0, v1. `evaluate`: (n, 2) uv -> (n, 3) points."""
    ulo, uhi, ku = _inner_knots(surf[2], surf[0])
    vlo, vhi, kv = _inner_knots(surf[3], surf[1])
    todo, done, count = np.array([[ulo, uhi, vlo, vhi]]), [], 0
    deep = np.zeros((1, 2), int)                     # how often each cell was halved in u and in v
    g = np.linspace(0.0, 1.0, 5)
    for _level in range(24):
        n = len(todo)
        if n == 0 or count + n > MOST_CELLS:
            break
        us = todo[:, :1] + (todo[:, 1:2] - todo[:, :1]) * g
        vs = todo[:, 2:3] + (todo[:, 3:] - todo[:, 2:3]) * g
        uv = np.stack([np.repeat(us[:, :, None], 5, axis=2), np.repeat(vs[:, None, :], 5, axis=1)], axis=3)
        p = evaluate(uv.reshape(-1, 2)).reshape(n, 5, 5, 3)

        def sag(a, m, b):
            return np.linalg.norm(p[(slice(None), *m)] - 0.5 * (p[(slice(None), *a)] + p[(slice(None), *b)]), axis=1)

        def centre(i0, i1, j0, j1, both=False):
            return _centre(p[:, i0, j0], p[:, i1, j0], p[:, i1, j1], p[:, i0, j1], p[:, (i0 + i1) // 2, (j0 + j1) // 2], both)
        su = np.maximum(sag((0, 0), (2, 0), (4, 0)), sag((0, 4), (2, 4), (4, 4)))
        sv = np.maximum(sag((0, 0), (0, 2), (0, 4)), sag((4, 0), (4, 2), (4, 4)))
        dev = centre(0, 4, 0, 4, True)
        square = deep[:, 0] == deep[:, 1]
        # a cell over several spans can be flat in its middle only: its quarters and middle lines count as well
        mu, mv = _has_knot(ku, todo[:, 0], todo[:, 1]), _has_knot(kv, todo[:, 2], todo[:, 3])
        if mu.any():
            q = np.max([sag((i, j), (i + 1, j), (i + 2, j)) for i in (0, 2) for j in (0, 2, 4)]
                       + [sag((0, 2), (2, 2), (4, 2))], axis=0)
            su = np.where(mu, np.maximum(su, q), su)
        if mv.any():
            q = np.max([sag((j, i), (j, i + 1), (j, i + 2)) for i in (0, 2) for j in (0, 2, 4)]
                       + [sag((2, 0), (2, 2), (2, 4))], axis=0)
            sv = np.where(mv, np.maximum(sv, q), sv)
        du, dv = su > tol, sv > tol
        if max_edge > 0.0:
            most = max_edge * (1.0 - 1e-6)           # a side just as long as the limit is halved too
            du |= np.maximum(np.linalg.norm(p[:, 4, 0] - p[:, 0, 0], axis=1),
                             np.linalg.norm(p[:, 4, 4] - p[:, 0, 4], axis=1)) >= most
            dv |= np.maximum(np.linalg.norm(p[:, 0, 4] - p[:, 0, 0], axis=1),
                             np.linalg.norm(p[:, 4, 4] - p[:, 4, 0], axis=1)) >= most
        bad = ~(du | dv) & (square | mu | mv) & (dev > tol)
        if bad.any():
            hu = np.maximum(centre(0, 2, 0, 4), centre(2, 4, 0, 4)) <= tol
            hv = np.maximum(centre(0, 4, 0, 2), centre(0, 4, 2, 4)) <= tol
            even = np.abs(su - sv) <= 1e-5 * tol
            du |= bad & (even | (su > sv) | ~hv)
            dv |= bad & (even | (sv > su) | ~hu)
        keep = ~(du | dv)
        done.append(todo[keep])
        count += int(keep.sum())
        todo, deep = _halve(todo, deep, du, dv)
    if len(todo):
        done.append(todo)
    return np.concatenate(done)


TURN, TURN_WHOLE = 29.54, 11.478      # degrees; in Alias between 29.5 and 29.85, 11.2 and 11.7


def displacement_limit(surf, detail):
    """The longest side a cell of Displacement Map to Mesh may have: the longest side of the box round all CVs / `detail`."""
    return float(np.ptp(np.asarray(surf[6], float).reshape(-1, 3), axis=0).max()) / max(detail, 1) * (1.0 + 1e-6)


def displacement_cells(surf, evaluate, tol, detail, box=None):
    """Displacement Map to Mesh's cells ((n, 4) array of u0, u1, v0, v1) by Alias 2027.1's rule (alias_check/DISPLACEMENT_2027.md,
    recorded on flat surfaces, on surfaces curved one way and, at Detail 40, both ways): one cell per span, halved in u and / or v while a
    side that way
    - is longer than `displacement_limit`,
    - lies farther than `tol` from its chord, square to it,
    - turns by more than TURN degrees, or by more than TURN_WHOLE while the cell is the whole surface.
    `box` (u0, u1, v0, v1): the part to divide, for a trimmed surface the box round its trim loops.
    Surfcore's own: the same distance on the cell's middle lines, and its centre against the triangles, so that the mesh stays within
    `tol` of the surface. At Detail 40 neither adds a cell on the recorded surfaces."""
    limit = displacement_limit(surf, detail)
    if box is not None:
        limit *= 1.0 - 1e-4                          # Alias' box is a hair larger than the trim: a side just as long as the limit is halved
    tol = tol * (1.0 + 1e-6)
    (ulo, uhi, ku), (vlo, vhi, kv) = _inner_knots(surf[2], surf[0]), _inner_knots(surf[3], surf[1])
    if box is not None:
        ulo, uhi, vlo, vhi = box
        ku, kv = (k[(k > a + 1e-6 * (b - a)) & (k < b - 1e-6 * (b - a))] for k, a, b in ((ku, ulo, uhi), (kv, vlo, vhi)))
    us, vs = np.concatenate([[ulo], ku, [uhi]]), np.concatenate([[vlo], kv, [vhi]])
    todo = np.array([[a, b, c, d] for a, b in zip(us[:-1], us[1:]) for c, d in zip(vs[:-1], vs[1:])])
    deep = np.zeros((len(todo), 3), int)             # halvings in u and v; 1: what it was cut from is so flat that only lengths count
    e = 1e-5
    t = np.array([0.0, e, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0 - e, 1.0])
    done, count = [], 0

    def points(q, a, b):
        """Points at the parts a (u) and b (v) of the cells q: (len(q), len(a), 3)."""
        uv = np.stack([q[:, :1] + (q[:, 1:2] - q[:, :1]) * a, q[:, 2:3] + (q[:, 3:] - q[:, 2:3]) * b], axis=2)
        return evaluate(uv.reshape(-1, 2)).reshape(len(q), len(a), 3)

    def bend(p):
        """Largest distance from the chord and turn (degrees) of the curves p (n, len(t), 3)."""
        a, d = p[:, :1], p[:, -1] - p[:, 0]
        d = d / np.maximum(np.linalg.norm(d, axis=1), 1e-300)[:, None]
        w = p - a
        off = np.linalg.norm(w - np.einsum("nij,nj->ni", w, d)[:, :, None] * d[:, None], axis=2).max(axis=1)
        x, y = p[:, 1] - p[:, 0], p[:, -1] - p[:, -2]
        return off, np.degrees(np.arctan2(np.linalg.norm(np.cross(x, y), axis=1), np.einsum("ij,ij->i", x, y)))
    for level in range(24):
        n = len(todo)
        if n == 0 or count + n > MOST_CELLS:
            break
        p = points(todo, np.array([0.0, 1.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0, 1.0]))

        def side(i, j):
            return np.linalg.norm(p[:, i] - p[:, j], axis=1)
        du, dv = np.maximum(side(0, 1), side(3, 2)) > limit, np.maximum(side(0, 3), side(1, 2)) > limit
        k = np.flatnonzero(deep[:, 2] == 0)
        if len(k):
            most = TURN_WHOLE if n == 1 and level == 0 else TURN
            z = np.ones(len(t))
            lines = [[points(todo[k], *((t, w * z) if in_u else (w * z, t))) for w in (0.0, 1.0, 0.5)] for in_u in (True, False)]
            b = [[bend(q) for q in ls] for ls in lines]
            for ls, d in zip(b, (du, dv)):
                d[k] |= np.any([o > tol for o, _a in ls] + [a > most for _o, a in ls[:2]], axis=0)
            o, a = (np.max([x[i] for ls in b for x in ls], axis=0) for i in (0, 1))
            m = _centre(*(p[k, i] for i in range(4)), lines[0][2][:, 5], False)
            bad = k[(m > tol) & ~du[k] & ~dv[k]]
            du[bad] = dv[bad] = True
            deep[k, 2] = (o <= 0.5 * tol) & (a <= 0.5 * TURN) & (m <= 0.5 * tol)
        keep = ~(du | dv)
        done.append(todo[keep])
        count += int(keep.sum())
        todo, deep = _halve(todo, deep, du, dv)
    return np.concatenate([*done, todo])


def cell_of(c, uv):
    """The number of the cell (rows of c: u0, u1, v0, v1, together a rectangle) each uv point lies in."""
    us, vs = np.unique(c[:, :2]), np.unique(c[:, 2:])
    at = np.zeros((len(us) - 1, len(vs) - 1), np.int64)
    i, j = np.searchsorted(us, c[:, :2]), np.searchsorted(vs, c[:, 2:])
    for n, (a, b, d, e) in enumerate(np.column_stack([i, j]).tolist()):
        at[a:b, d:e] = n
    return at[np.clip(np.searchsorted(us, uv[:, 0], side="right") - 1, 0, len(us) - 2),
              np.clip(np.searchsorted(vs, uv[:, 1], side="right") - 1, 0, len(vs) - 2)]


def _unique(uv, size):
    """Points of the parameter plane once each (rounded to 1e-9 of the rectangle)."""
    _, first = np.unique(np.round(uv / size * 1e9).astype(np.int64), axis=0, return_index=True)
    return uv[np.sort(first)]


def _loop_points(lp, evaluate, tol, max_edge, halve=False):
    """A trim loop (in 0..1 of the rectangle) with as few points as keep it within the tolerance in space, sides up to
    max_edge. Points are put between its own first: an edge straight in u, v is mostly curved on the surface.
    halve: the sides the tolerance leaves are cut into 2, 4, 8 .. equal parts for max_edge (Displacement Map to Mesh)."""
    lp = np.asarray(lp, float)
    if len(lp) > 1 and np.allclose(lp[0], lp[-1], atol=1e-12):
        lp = lp[:-1]
    if len(lp) < 3:
        return lp
    lp = np.asarray(_densify(_thin([tuple(x) for x in lp.tolist()], 20000), 1.0 / 128), float)
    p = evaluate(lp)
    n = len(lp)
    far = int(np.argmax(np.linalg.norm(p - p[0], axis=1)))
    if far == 0:
        return lp
    p = np.concatenate([p, p[:1]])
    # the farthest point on either side is kept: never less than a quadrangle, however small the loop
    keep, stack = {0, far}, []
    for a, b in ((0, far), (far, n)):
        if b - a < 2:
            continue
        q = p[a + 1:b]
        d = _seg(q, np.broadcast_to(p[a], q.shape), np.broadcast_to(p[b], q.shape))
        k = a + 1 + int(np.argmax(d))
        if halve and d.max() < 1e-6 * np.linalg.norm(p[b] - p[a]):
            stack.append((a, b))                     # a straight side stays whole
            continue
        keep.add(k)
        stack += [(a, k), (k, b)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        q = p[a + 1:b]
        d = _seg(q, np.broadcast_to(p[a], q.shape), np.broadcast_to(p[b], q.shape))
        k = int(np.argmax(d))
        if d[k] <= tol:
            if halve or max_edge <= 0.0 or np.linalg.norm(p[b] - p[a]) <= max_edge:
                continue
            k = (b - a) // 2 - 1
        keep.add(a + 1 + k)
        stack += [(a, a + 1 + k), (a + 1 + k, b)]
    # a run along a side closed to a point (all in one place): its ends are kept, without them the loop cuts across the parameter plane there
    ring = np.concatenate([lp, lp[:1]])
    still = (np.linalg.norm(np.diff(p, axis=0), axis=1) <= 1e-9 * np.ptp(p, axis=0).max()) & (np.abs(np.diff(ring, axis=0)).max(axis=1) > 1e-6)
    keep |= {int(i) for i in np.flatnonzero(still & ~np.roll(still, 1))} | {int(i + 1) % n for i in np.flatnonzero(still & ~np.roll(still, -1))}
    if halve and max_edge > 0.0:
        out, ring = [], np.concatenate([lp, lp[:1]])
        ks = sorted(keep | {n})
        for a, b in zip(ks[:-1], ks[1:]):
            s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p[a:b + 1], axis=0), axis=1))])
            m = 2 ** max(0, int(np.ceil(np.log2(max(s[-1] / max_edge, 1e-9)))))
            t = np.arange(m) * s[-1] / m
            out.append(np.column_stack([np.interp(t, s, ring[a:b + 1, i]) for i in (0, 1)]))
        return np.concatenate(out)
    return lp[sorted(k for k in keep if k < n)]


def _tip_points(lp, grid, at, size):
    """The trim loop with the cells' corners put back where it runs along a side closed to a point: that has no length in space and lost its points,
    but the triangles beside it (a cone's tip) need them. size: the surface's, in space."""
    out = []
    for p, q in zip(lp, np.roll(lp, -1, axis=0)):
        out.append(p[None])
        d = q - p
        if np.abs(d).max() > 1e-6 and np.ptp(at(p + d * np.linspace(0.0, 1.0, 5)[:, None]), axis=0).max() <= 1e-9 * size:
            t = (grid - p) @ d / (d @ d)
            on = (np.abs(grid - p - t[:, None] * d).max(axis=1) < 1e-9) & (t > 1e-6) & (t < 1.0 - 1e-6)
            out.append(p + np.sort(t[on])[:, None] * d)
    return np.concatenate(out)


def _crossings(loops, c, lo, size):
    """The loops (in 0..1 of the cells' rectangle) with a point wherever they cross a side of a cell."""
    lines = [(np.unique(c[:, 2 * i:2 * i + 2]) - lo[i]) / size[i] for i in (0, 1)]
    seg, ts, ax = [], [], []
    a = np.concatenate(loops)
    d = np.concatenate([np.roll(lp, -1, axis=0) for lp in loops]) - a
    for i, x in enumerate(lines):
        e = a[:, i] + d[:, i]
        first, last = np.searchsorted(x, np.minimum(a[:, i], e), side="right"), np.searchsorted(x, np.maximum(a[:, i], e))
        n = np.where(np.abs(d[:, i]) < 1e-12, 0, np.maximum(last - first, 0))
        k = np.repeat(np.arange(len(a)), n)
        at = np.repeat(first, n) + np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n)
        seg.append(k)
        ts.append((x[at] - a[k, i]) / d[k, i])
        ax.append(np.full(len(k), i))
    seg, ts, ax = np.concatenate(seg), np.concatenate(ts), np.concatenate(ax)
    # cells differ in size: a line counts only where it parts two cells
    q = a[seg] + ts[:, None] * d[seg]
    e = 1e-9 * np.eye(2)[ax]
    ok = (cell_of(c, (q - e) * size + lo) != cell_of(c, (q + e) * size + lo)) & (ts > 1e-6) & (ts < 1.0 - 1e-6)
    seg, ts = np.concatenate([np.arange(len(a)), seg[ok]]), np.concatenate([np.zeros(len(a)), ts[ok]])
    o = np.lexsort((ts, seg))
    seg, ts = seg[o], ts[o]
    ok = np.concatenate([[True], (seg[1:] != seg[:-1]) | (np.diff(ts) > 1e-6)])
    seg, ts = seg[ok], ts[ok]
    q, of = a[seg] + ts[:, None] * d[seg], np.repeat(np.arange(len(loops)), [len(lp) for lp in loops])[seg]
    return [q[of == i] for i in range(len(loops))]


def evaluator(surf):
    from . import sc
    return lambda uv: np.asarray(sc.surface_eval(surf, list(map(tuple, np.asarray(uv, float).tolist())))[0], float).reshape(-1, 3)


def tessellate(surf, tol, max_edge=0.0, loops=None):
    """(points, triangles) of a surface, trimmed by `loops` (uv polylines); triangles face along du x dv."""
    evaluate = evaluator(surf)
    return triangles(evaluate, cells(surf, evaluate, tol, max_edge), tol, max_edge, loops)[:2]


def triangles(evaluate, c, tol, max_edge=0.0, loops=None, cross=False):
    """The cells c as triangles that meet without gaps: (points, triangles, the points' parameters in 0..1 of the cells' rectangle).
    cross: the trim loops get a point at every side of a cell they cross and the cells alone say how fine the mesh is (Displacement
    Map to Mesh); otherwise points are added where triangles at the trim are too far from the surface (NURBS to Mesh)."""
    from mathutils.geometry import delaunay_2d_cdt
    lo = np.array([c[:, 0].min(), c[:, 2].min()])
    size = np.array([c[:, 1].max(), c[:, 3].max()]) - lo
    grid = _unique(np.concatenate([c[:, [0, 2]], c[:, [1, 2]], c[:, [1, 3]], c[:, [0, 3]]]) - lo, size) / size

    def at(q):
        return evaluate(np.clip(q, 0.0, 1.0) * size + lo)
    # the parameter plane drawn with the surface's proportions: rounder triangles
    q = at(np.array([(0, 0), (1, 0), (0, 1), (0.5, 0), (0, 0.5)], float))
    lu = np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[1] - q[3])
    lv = np.linalg.norm(q[4] - q[0]) + np.linalg.norm(q[2] - q[4])
    # (a side closed to a point says nothing about them, also when rounding left it a length)
    asp = np.array([1.0, min(max(lv / lu, 0.02), 50.0) if lu > 1e-9 * lv and lv > 1e-9 * lu else 1.0])
    edges, rim, ls = [], np.zeros((0, 2)), []
    if loops:
        ls = [_loop_points((np.asarray(lp, float).reshape(-1, 2) - lo) / size, at, 0.5 * tol, max_edge, cross) for lp in loops]
        ls = [lp for lp in ls if len(lp) >= 3]
        room = float(np.ptp(at(grid), axis=0).max())
        ls = [_tip_points(lp, grid, at, room) for lp in ls]
        if cross and ls:
            ls = _crossings(ls, c, lo, size)
        n = 0
        for lp in ls:
            m = len(lp)
            edges += [(n + i, n + (i + 1) % m) for i in range(m)]
            n += m
        rim = np.concatenate(ls) if ls else rim
        grid = grid[_inside_many(grid, ls)]
        # grid points right beside a trim edge only make slivers
        step = (0.005 if cross else 0.15) * np.array([np.min(c[:, 1] - c[:, 0]), np.min(c[:, 3] - c[:, 2])]) / size
        near = np.zeros(len(grid), bool)
        for a, b in edges:
            near |= _seg(grid / step, np.broadcast_to(rim[a] / step, grid.shape),
                         np.broadcast_to(rim[b] / step, grid.shape)) < 1.0
        grid = grid[~near]
    for again in range(8):
        pts = np.concatenate([rim, grid])
        out = delaunay_2d_cdt([tuple(x) for x in (pts * asp).tolist()], edges, [], 0, 1e-9)
        uv = np.array([tuple(x) for x in out[0]], float).reshape(-1, 2) / asp
        src = np.array([o[0] if len(o) else -1 for o in out[3]], int)
        uv[src >= 0] = pts[src[src >= 0]]           # its coordinates are float32
        T = np.array([t for t in out[2] if len(t) == 3], int).reshape(-1, 3)
        a, b, d = uv[T[:, 0]], uv[T[:, 1]], uv[T[:, 2]]
        area = (b[:, 0] - a[:, 0]) * (d[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (d[:, 0] - a[:, 0])
        T = np.where((area < 0.0)[:, None], T[:, [0, 2, 1]], T)
        ok = np.abs(area) > 1e-14
        if loops:
            ok &= _inside_many((a + b + d) / 3.0, ls)
        T = T[ok]
        P = at(uv)
        if not loops or cross or not len(T) or again == 7 or len(T) > 2 * MOST_CELLS:
            break
        # triangles at a trim can reach over more than one cell: points
        # on the sides that are too far from the surface
        e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
        e, count = np.unique(e, axis=0, return_counts=True)
        e = e[count == 2]
        mid = 0.5 * (uv[e[:, 0]] + uv[e[:, 1]])
        far = _seg(at(mid), P[e[:, 0]], P[e[:, 1]]) > tol
        if not far.any():
            break
        grid = np.concatenate([grid, mid[far]])
    used, inv = np.unique(T, return_inverse=True)
    return P[used], inv.reshape(-1, 3), uv[used]
