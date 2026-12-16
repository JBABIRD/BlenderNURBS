# SPDX-License-Identifier: GPL-3.0-or-later
"""NURBS to Mesh: surfaces as triangles within a chordal tolerance and an edge length (Alias 2027.1,
alias_check/MESH_TOOLS_2027.md).

Alias halves cells of the parameter rectangle: a cell is divided when its centre lies farther than the Tolerance from one
of its two diagonals, or when a side is longer than Max edge length. It halves in u, in v or in both; which, is known for
two test surfaces only and not understood: here one halving when that is enough, otherwise both.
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


def _dev(c00, c10, c11, c01, m):
    return np.maximum(_seg(m, c00, c11), _seg(m, c10, c01))


def _inner_knots(knots, deg):
    k = np.asarray(knots, float)
    lo, hi = k[deg], k[len(k) - deg - 1]
    return lo, hi, np.unique(k[(k > lo) & (k < hi)])


def _has_knot(ks, a, b):
    if not len(ks):
        return np.zeros(len(a), bool)
    eps = 1e-9 * (b - a)
    return np.searchsorted(ks, b - eps) > np.searchsorted(ks, a + eps)


def cells(surf, evaluate, tol, max_edge):
    """The divided parameter rectangle: (n, 4) array of u0, u1, v0, v1. `evaluate`: (n, 2) uv -> (n, 3) points."""
    ulo, uhi, ku = _inner_knots(surf[2], surf[0])
    vlo, vhi, kv = _inner_knots(surf[3], surf[1])
    todo, done, count = np.array([[ulo, uhi, vlo, vhi]]), [], 0
    g = np.linspace(0.0, 1.0, 5)
    for _level in range(24):
        n = len(todo)
        if n == 0 or count + n > MOST_CELLS:
            break
        us = todo[:, :1] + (todo[:, 1:2] - todo[:, :1]) * g
        vs = todo[:, 2:3] + (todo[:, 3:] - todo[:, 2:3]) * g
        uv = np.stack([np.repeat(us[:, :, None], 5, axis=2), np.repeat(vs[:, None, :], 5, axis=1)], axis=3)
        p = evaluate(uv.reshape(-1, 2)).reshape(n, 5, 5, 3)

        def quad(i0, i1, j0, j1):
            return _dev(p[:, i0, j0], p[:, i1, j0], p[:, i1, j1], p[:, i0, j1], p[:, (i0 + i1) // 2, (j0 + j1) // 2])
        dev = quad(0, 4, 0, 4)
        # a cell over several spans can be flat in its centre only: its quarters count as well
        multi = _has_knot(ku, todo[:, 0], todo[:, 1]) | _has_knot(kv, todo[:, 2], todo[:, 3])
        if multi.any():
            q = np.max([quad(0, 2, 0, 2), quad(2, 4, 0, 2), quad(0, 2, 2, 4), quad(2, 4, 2, 4)], axis=0)
            dev = np.where(multi, np.maximum(dev, q), dev)
        hu = np.maximum(quad(0, 2, 0, 4), quad(2, 4, 0, 4))
        hv = np.maximum(quad(0, 4, 0, 2), quad(0, 4, 2, 4))
        bad = dev > tol
        one = np.minimum(hu, hv) <= tol
        du = bad & (~one | (hu <= hv))
        dv = bad & (~one | (hv < hu))
        if max_edge > 0.0:
            du |= np.maximum(np.linalg.norm(p[:, 4, 0] - p[:, 0, 0], axis=1),
                             np.linalg.norm(p[:, 4, 4] - p[:, 0, 4], axis=1)) > max_edge
            dv |= np.maximum(np.linalg.norm(p[:, 0, 4] - p[:, 0, 0], axis=1),
                             np.linalg.norm(p[:, 4, 4] - p[:, 4, 0], axis=1)) > max_edge
        keep = ~(du | dv)
        done.append(todo[keep])
        count += int(keep.sum())
        nxt = []
        um, vm = us[:, 2], vs[:, 2]
        for mask, parts in ((du & ~dv, ((0, 0), (1, 0))), (dv & ~du, ((0, 0), (0, 1))),
                            (du & dv, ((0, 0), (1, 0), (0, 1), (1, 1)))):
            both = bool(len(parts) == 4)
            for a, b in parts:
                c = todo[mask].copy()
                if not len(c):
                    continue
                if both or parts[1] == (1, 0):
                    c[:, 1 - a] = um[mask]
                if both or parts[1] == (0, 1):
                    c[:, 3 - b] = vm[mask]
                nxt.append(c)
        todo = np.concatenate(nxt) if nxt else np.zeros((0, 4))
    if len(todo):
        done.append(todo)
    return np.concatenate(done)


def _unique(uv, size):
    """Points of the parameter plane once each (rounded to 1e-9 of the rectangle)."""
    _, first = np.unique(np.round(uv / size * 1e9).astype(np.int64), axis=0, return_index=True)
    return uv[np.sort(first)]


def _loop_points(lp, evaluate, tol, max_edge):
    """A trim loop (in 0..1 of the rectangle) with as few points as keep it within the tolerance in space, sides up to
    max_edge. Points are put between its own first: an edge straight in u, v is mostly curved on the surface."""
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
        k = a + 1 + int(np.argmax(_seg(q, np.broadcast_to(p[a], q.shape), np.broadcast_to(p[b], q.shape))))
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
            if max_edge <= 0.0 or np.linalg.norm(p[b] - p[a]) <= max_edge:
                continue
            k = (b - a) // 2 - 1
        keep.add(a + 1 + k)
        stack += [(a, a + 1 + k), (a + 1 + k, b)]
    return lp[sorted(k for k in keep if k < n)]


def tessellate(surf, tol, max_edge=0.0, loops=None):
    """(points, triangles) of a surface, trimmed by `loops` (uv polylines); triangles face along du x dv."""
    from mathutils.geometry import delaunay_2d_cdt
    from . import sc

    def evaluate(uv):
        return np.asarray(sc.surface_eval(surf, [tuple(x) for x in np.asarray(uv, float).tolist()])[0], float)
    c = cells(surf, evaluate, tol, max_edge)
    lo = np.array([c[:, 0].min(), c[:, 2].min()])
    size = np.array([c[:, 1].max(), c[:, 3].max()]) - lo
    grid = _unique(np.concatenate([c[:, [0, 2]], c[:, [1, 2]], c[:, [1, 3]], c[:, [0, 3]]]) - lo, size) / size

    def at(q):
        return evaluate(np.clip(q, 0.0, 1.0) * size + lo)
    # the parameter plane drawn with the surface's proportions: rounder triangles
    q = at(np.array([(0, 0), (1, 0), (0, 1), (0.5, 0), (0, 0.5)], float))
    lu = np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[1] - q[3])
    lv = np.linalg.norm(q[4] - q[0]) + np.linalg.norm(q[2] - q[4])
    asp = np.array([1.0, min(max(lv / lu, 0.02), 50.0) if lu > 0.0 and lv > 0.0 else 1.0])
    edges, rim, ls = [], np.zeros((0, 2)), []
    if loops:
        ls = [_loop_points((np.asarray(lp, float).reshape(-1, 2) - lo) / size, at, 0.5 * tol, max_edge) for lp in loops]
        ls = [lp for lp in ls if len(lp) >= 3]
        n = 0
        for lp in ls:
            m = len(lp)
            edges += [(n + i, n + (i + 1) % m) for i in range(m)]
            n += m
        rim = np.concatenate(ls) if ls else rim
        grid = grid[_inside_many(grid, ls)]
        # grid points right beside a trim edge only make slivers
        step = 0.15 * np.array([np.min(c[:, 1] - c[:, 0]), np.min(c[:, 3] - c[:, 2])]) / size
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
        if not len(T) or again == 7 or len(T) > 2 * MOST_CELLS:
            break
        # the cells are tested at their centres only, and triangles at a trim can reach over more than one: points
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
    return P[used], inv.reshape(-1, 3)
