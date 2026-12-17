# SPDX-License-Identifier: GPL-3.0-or-later
"""The borders of a triangle mesh and the surfaces that close its holes (Mesh Hole Fill, Mesh Patch; also the borders for
Mesh Boundaries, Mesh Stitch and Mesh Collar). Arrays in world space as meshcore reads them.

A hole is filled on a height field over its border's mean plane: points a given distance apart inside the border, joined by a
constrained Delaunay triangulation; their heights are a quadratic fitted to the border and two rings of vertices round it,
plus the thin plate that takes up what the quadratic leaves on the border and the rings, so that the patch meets the mesh
with its slope and carries a crease or a bend on. A border that folds over itself seen from that plane (a hole round a
corner, a cut pipe) is laid out on a circle instead and the thin plate gives the points themselves."""
import math

import bmesh
import numpy as np

from . import meshcore

PLATE_MOST = 2200            # unknown points a thin plate is solved for; larger patches get the harmonic correction only


class Border:
    """A border: its vertices in the direction its triangles run along it, whether it is the outer one of an open sheet,
    its part (component of the mesh)."""
    __slots__ = ("verts", "outer", "part")

    def __init__(self, verts, part):
        self.verts, self.outer, self.part = np.asarray(verts, np.int64), False, part


def _next_side(T, side, start_side):
    """The border side that follows side (a, b) of a triangle where several fans meet at b: turn round b, over the inner
    sides, to the border side that leaves it. `side`: {(a, b): triangle} for the triangles at b."""
    a, b = start_side
    for _ in range(len(side) + 1):
        t = side.get((a, b))
        if t is None:
            return None
        c = int(next(x for x in T[t] if x != a and x != b))
        if (c, b) not in side:                          # side b -> c of this triangle is a border side
            return b, c
        a = c
    return None


def borders(V, T):
    """Every closed border of the mesh (borders where fans only touch are told apart), the outer ones marked: a part's
    largest border is its outer one when it encloses most of the part's area; all its other borders are holes."""
    if not len(T):
        return []
    e, inv, count, u = meshcore.half_edges(T)
    h = np.flatnonzero(count[inv] == 1)
    if not len(h):
        return []
    part = meshcore.components(T)
    m = len(T)
    A, B, F = e[h, 0], e[h, 1], h % m
    out = {}
    for k, a in enumerate(A.tolist()):
        out.setdefault(a, []).append(k)
    many = {a for a, ks in out.items() if len(ks) > 1}
    sides = {}
    if many:
        for t in np.flatnonzero(np.isin(T, list(many)).any(axis=1)).tolist():
            x = T[t].tolist()
            for i in range(3):
                sides[(x[i], x[(i + 1) % 3])] = t
    where = {(a, b): k for k, (a, b) in enumerate(zip(A.tolist(), B.tolist()))}
    used = np.zeros(len(h), bool)
    res = []
    for first in np.lexsort((A, np.minimum(A, B), part[F])).tolist():
        if used[first]:
            continue
        loop, k = [], first
        while k is not None and not used[k]:
            used[k] = True
            loop.append(int(A[k]))
            b = int(B[k])
            if b in many:
                nxt = _next_side(T, sides, (int(A[k]), b))
                k = where.get(nxt) if nxt else None
            else:
                ks = out.get(b)
                k = ks[0] if ks else None
        if k == first and len(loop) >= 3:
            res.append(Border(loop, int(part[F[first]])))
    # outer borders
    area = 0.5 * np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
    total = np.bincount(part, area)
    by = {}
    for b in res:
        by.setdefault(b.part, []).append(b)
    for p, bs in by.items():
        flat = [flat_area(V[b.verts]) for b in bs]
        k = int(np.argmax(flat))
        if total[p] + sum(flat) - flat[k] < 1.5 * flat[k]:
            bs[k].outer = True
    return res


def flat_area(P):
    """The area a closed polygon encloses seen along its own normal."""
    Q = P - P.mean(axis=0)
    return 0.5 * float(np.linalg.norm(np.cross(Q, np.roll(Q, -1, axis=0)).sum(axis=0)))


def _in_polygon(P, poly):
    from .meshtools import _in_polygon as f
    return f(P, poly)


def _rings(T, loop, depth):
    """(triangles round the loop up to `depth` rows, their vertices without the loop)."""
    v = np.unique(loop)
    tris = np.zeros(0, np.int64)
    for _ in range(depth):
        tris = np.flatnonzero(np.isin(T, v).any(axis=1))
        v = np.unique(T[tris])
    return tris, np.setdiff1d(v, loop)


def _lattice(poly, size):
    """Points of a triangular lattice `size` apart inside the polygon, over half a step from its sides."""
    from .meshtools import _dist_to_polygon
    lo, hi = poly.min(axis=0), poly.max(axis=0)
    dy = size * math.sqrt(3.0) / 2.0
    rows = np.arange(lo[1] + dy / 2.0, hi[1], dy)
    if len(rows) * (hi[0] - lo[0]) / size > 4e6:
        raise ValueError("the hole needs millions of triangles: a longer edge length")
    Q = [np.column_stack([x, np.full(len(x), y)]) for j, y in enumerate(rows)
         for x in [np.arange(lo[0] + (size / 2.0 if j % 2 else 0.0), hi[0], size)]]
    Q = np.concatenate(Q) if Q else np.zeros((0, 2))
    keep = []
    for q in np.array_split(Q, max(1, len(Q) * len(poly) // 2_000_000 + 1)):      # in pieces: len(Q) x len(poly) numbers
        q = q[_in_polygon(q, poly)] if len(q) else q
        keep.append(q[_dist_to_polygon(q, poly) > 0.5 * size] if len(q) else q)
    return np.concatenate(keep) if keep else Q


def _triangulate(poly, Q):
    """The border polygon and the points inside it, triangulated: (k, 3) indices, the border first, counter-clockwise; None
    when the border crosses itself."""
    from mathutils.geometry import delaunay_2d_cdt
    nb = len(poly)
    P = np.concatenate([poly, Q]) if len(Q) else poly
    c, s = P.mean(axis=0), max(float(np.ptp(P, axis=0).max()), 1e-300)
    U = (P - c) / s                                  # Blender works in float32
    vo, _e, fo, orig, _oe, _of = delaunay_2d_cdt([tuple(p) for p in U.tolist()], [(i, (i + 1) % nb) for i in range(nb)], [],
                                                 1, 1e-9)
    idx = np.array([o[0] if o else -1 for o in orig])
    if len(vo) != len(P) or (idx < 0).any() or any(len(f) != 3 for f in fo):
        return None
    t = idx[np.array([list(f) for f in fo], int).reshape(-1, 3)]
    a, b, d = U[t[:, 0]], U[t[:, 1]], U[t[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (d[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (d[:, 0] - a[:, 0])
    t = np.where((area < 0)[:, None], t[:, [0, 2, 1]], t)
    if len(t) != nb - 2 + 2 * len(Q):
        return None
    return t


def _cot_laplacian(X, T):
    """The cotangent Laplacian (rows, columns, weights) of points X (n, 2 or 3) and the vertices' areas."""
    X3 = np.column_stack([X, np.zeros(len(X))]) if X.shape[1] == 2 else X
    I, J, W = [], [], []
    M = np.zeros(len(X))
    for k in range(3):
        o, a, b = T[:, k], T[:, (k + 1) % 3], T[:, (k + 2) % 3]
        u, v = X3[a] - X3[o], X3[b] - X3[o]
        cr = np.linalg.norm(np.cross(u, v), axis=1)
        w = 0.5 * np.clip((u * v).sum(axis=1) / np.maximum(cr, 1e-12 * np.maximum((u * u).sum(axis=1), 1e-300)), 0.02, 50.0)
        I += [a, b]
        J += [b, a]
        W += [w, w]
        np.add.at(M, o, cr / 6.0)
    return np.concatenate(I), np.concatenate(J), np.concatenate(W), np.maximum(M, 1e-12 * max(float(M.max()), 1e-300))


def _plate(X, T, free, values, rows):
    """The thin plate through known values: the unknown ones (mask `free`) that make the Laplacian least at the vertices
    `rows`. values: (n,) or (n, d)."""
    I, J, W, M = _cot_laplacian(X, T)
    Y = values.reshape(len(values), -1)
    pos, at = np.full(len(X), -1), np.full(len(X), -1)
    fi = np.flatnonzero(free)
    pos[fi] = np.arange(len(fi))
    at[rows] = np.arange(len(rows))
    A, B = np.zeros((len(rows), len(fi))), np.zeros((len(rows), Y.shape[1]))
    s = at[I] >= 0
    I, J, W = I[s], J[s], W[s] / np.sqrt(M[I[s]])
    for col, sign in ((I, 1.0), (J, -1.0)):
        f = free[col]
        np.add.at(A, (at[I[f]], pos[col[f]]), sign * W[f])
        np.add.at(B, at[I[~f]], -sign * W[~f][:, None] * Y[col[~f]])
    N = A.T @ A
    N[np.diag_indices_from(N)] += 1e-12 * np.trace(N) / len(N)
    out = Y.copy()
    out[fi] = np.linalg.solve(N, A.T @ B)
    return out.reshape(values.shape)


def _harmonic(T, n, free, values):
    """The harmonic values (graph Laplacian) inside, for patches too large for the plate."""
    from .meshtools import _cg
    E = np.unique(np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1), axis=0)
    fi = np.flatnonzero(free)
    pos = np.full(n, -1)
    pos[fi] = np.arange(len(fi))
    deg = np.bincount(E.ravel(), minlength=n).astype(float)
    b = np.zeros(len(fi))
    for a, c in ((E[:, 0], E[:, 1]), (E[:, 1], E[:, 0])):
        m = free[a] & ~free[c]
        np.add.at(b, pos[a[m]], values[c[m]])
    ff = free[E[:, 0]] & free[E[:, 1]]
    Ea, Eb, dg = pos[E[ff, 0]], pos[E[ff, 1]], deg[fi]

    def apply(x):
        y = dg * x
        np.subtract.at(y, Ea, x[Eb])
        np.subtract.at(y, Eb, x[Ea])
        return y
    out = values.copy()
    out[fi] = _cg(apply, b, np.zeros(len(fi)))
    return out


def close(V, T, loop, size, depth=2, plate=True):
    """The patch for one border (vertex numbers in the direction of its triangles). size: the distance between its new
    points, 0: triangles between the border's vertices only (Alias' Taut). plate False: the
    quadratic's rest on the border spread harmonically, without the slope (what comes nearest Alias' Faired on the test
    mesh). Returns (new points (k, 3), triangles with the
    border as 0 .. n-1 and the new points after it), wound like the mesh."""
    nb = len(loop)
    B = V[loop]
    near, ring = _rings(T, loop, depth)
    first = near[np.isin(T[near], loop).sum(axis=1) >= 2] if len(near) else near
    c = B.mean(axis=0)
    x = T[first]
    n = np.cross(V[x[:, 1]] - V[x[:, 0]], V[x[:, 2]] - V[x[:, 0]]).sum(axis=0) if len(x) else np.zeros(3)
    Q = B - c
    own = -np.cross(Q, np.roll(Q, -1, axis=0)).sum(axis=0)        # the border runs clockwise round the patch
    if np.linalg.norm(n) < 0.3 * np.linalg.norm(own):
        n = own
    if np.linalg.norm(n) < 1e-30:
        n = np.linalg.svd(Q)[2][2]
    n = n / np.linalg.norm(n)
    u = np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    F = np.stack([u, np.cross(n, u), n])                          # rows: the patch's frame (x, y, height)
    B2 = Q @ F.T
    poly = B2[:, :2]
    D = B - np.roll(B, -1, axis=0)
    per = float(np.linalg.norm(D, axis=1).sum())
    new = _lattice(poly, size) if size > 0.0 else np.zeros((0, 2))
    tris = _triangulate(poly, new)
    if tris is not None and np.linalg.norm(poly - np.roll(poly, -1, axis=0), axis=1).sum() > 0.5 * per:
        if not len(new):
            return np.zeros((0, 3)), tris
        R = V[ring]
        RB = (R - c) @ F.T
        Fit = np.vstack([B2, RB])
        X, Y, Z = Fit.T
        cols = [np.ones_like(X), X, Y] + ([X * X, X * Y, Y * Y] if len(Fit) >= 10 else [])
        coef = np.linalg.lstsq(np.stack(cols, axis=1), Z, rcond=None)[0]

        def quad(p):
            a, b = p[:, 0], p[:, 1]
            return np.stack([np.ones_like(a), a, b, a * a, a * b, b * b], axis=1)[:, :len(coef)] @ coef
        P2 = np.vstack([poly, new])
        N = len(P2)
        h = quad(P2)
        free = np.zeros(N, bool)
        free[nb:] = True
        resid = np.zeros(N)
        resid[:nb] = B2[:, 2] - h[:nb]
        if plate and len(new) <= PLATE_MOST:
            # the mesh round the hole in the same plane, so that the plate leaves the border with the mesh's slope
            at = {int(v): i for i, v in enumerate(loop)}
            at.update({int(v): N + i for i, v in enumerate(ring)})
            TT = np.vstack([tris, np.array([[at[int(v)] for v in t] for t in T[near]], int).reshape(-1, 3)])
            XX = np.vstack([P2, RB[:, :2]])
            val = np.concatenate([resid, RB[:, 2] - quad(RB)])
            resid = _plate(XX, TT, np.concatenate([free, np.zeros(len(ring), bool)]), val, np.arange(N))[:N]
        else:
            resid = _harmonic(tris, N, free, resid)
        z = h + resid
        return c + np.column_stack([new, z[nb:]]) @ F, tris
    # the border folds over itself: least-area triangles, or a plate laid out on a circle
    if nb > 1500:
        raise ValueError("a folded border of more than 1500 edges")
    flat = meshcore.border_triangles(B)[:, [0, 2, 1]]             # (the hole is on the other side of the border's triangles)
    flat = _wound(flat, nb)
    if size <= 0.0:
        return np.zeros((0, 3)), flat
    q = B[flat]
    area = 0.5 * float(np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1).sum())
    want = min(area / (size * size * math.sqrt(3.0) / 2.0), PLATE_MOST)
    w = -2.0 * math.pi * np.concatenate([[0.0], np.cumsum(np.linalg.norm(D, axis=1))[:-1]]) / per
    circle = np.column_stack([np.cos(w), np.sin(w)])
    new = _lattice(circle, math.sqrt(math.pi / max(want, 1.0) / (math.sqrt(3.0) / 2.0)))
    tris = _triangulate(circle, new)
    if tris is None or not len(new):
        return np.zeros((0, 3)), flat
    N = nb + len(new)
    free = np.zeros(N, bool)
    free[nb:] = True
    P = np.vstack([B, np.zeros((len(new), 3))])
    for d in range(3):
        P[:, d] = _harmonic(tris, N, free, P[:, d])
    at = {int(v): i for i, v in enumerate(loop)}
    at.update({int(v): N + i for i, v in enumerate(ring)})
    TT = np.vstack([tris, np.array([[at[int(v)] for v in t] for t in T[near]], int).reshape(-1, 3)])
    for _ in range(2):                                            # the weights from the shape of the pass before
        XX = np.vstack([P, V[ring]])
        P = _plate(XX, TT, np.concatenate([free, np.zeros(len(ring), bool)]), XX, np.arange(N))[:N]
    return P[nb:], tris


def _wound(tris, nb):
    """Turn the triangles so that they run against the border (its sides belong to the mesh)."""
    for a, b, c in tris.tolist():
        for x, y in ((a, b), (b, c), (c, a)):
            if (x + 1) % nb == y:
                return tris[:, [0, 2, 1]]
            if (y + 1) % nb == x:
                return tris
    return tris


def fill(V, T, most=150, taut=False, pick=None, size=None, depth=2, plate=True):
    """Close holes: the borders with up to `most` edges that are not the outer border of a sheet, or the one nearest each
    point of `pick`. Faired: new points 1 / sqrt 2 of the mean border edge apart (as many as Alias' on the test mesh), or
    `size` apart. Returns (new points, new triangles with the mesh's vertex numbers, borders closed, [reasons of those left
    open])."""
    bs = borders(V, T)
    if pick is not None:
        chosen = []
        for p in pick:
            b = nearest_border(V, bs, p)
            if b is not None and b not in chosen:
                chosen.append(b)
    else:
        chosen = [b for b in bs if not b.outer]
    P, F, n, left, count = [], [], len(V), [], 0
    for b in chosen:
        if len(b.verts) > most:
            left.append(f"a hole of {len(b.verts)} edges (Maximum Hole Size {most})")
            continue
        B = V[b.verts]
        s = size if size is not None else \
            0.0 if taut else float(np.linalg.norm(B - np.roll(B, -1, axis=0), axis=1).mean()) / math.sqrt(2.0)
        try:
            q, t = close(V, T, b.verts, s, depth, plate)
        except (ValueError, np.linalg.LinAlgError) as e:
            left.append(str(e))
            continue
        F.append(np.concatenate([b.verts, np.arange(n, n + len(q))])[t])
        P.append(q)
        n += len(q)
        count += 1
    return (np.concatenate(P) if P else np.zeros((0, 3)), np.concatenate(F) if F else np.zeros((0, 3), np.int64), count, left)


def nearest_border(V, bs, p):
    """The border nearest a world point (None: no borders)."""
    best = None
    p = np.asarray(p, float)
    for b in bs:
        A = V[b.verts]
        d = np.roll(A, -1, axis=0) - A
        t = np.clip(((p - A) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300), 0.0, 1.0)
        r = float(np.linalg.norm(A + t[:, None] * d - p, axis=1).min())
        if best is None or r < best[0]:
            best = (r, b)
    return best[1] if best else None


def append(ob, W, F):
    """Add world points and triangles (numbered after the mesh's own vertices) to the object's mesh; everything the mesh has
    (UV maps, materials, polygons) stays."""
    if not len(F):
        return
    if meshcore.mirrored(ob):
        F = F[:, [0, 2, 1]]
    me = ob.data
    smooth = len(me.polygons) > 0 and me.polygons[0].use_smooth
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        for p in meshcore.to_local(ob, W).tolist() if len(W) else ():
            bm.verts.new(p)
        bm.verts.ensure_lookup_table()
        for t in F.tolist():
            try:
                f = bm.faces.new([bm.verts[i] for i in t])
            except ValueError:                           # the mesh has this triangle already
                continue
            f.smooth = smooth
            nb = next((g for e in f.edges for g in e.link_faces if g is not f), None)
            if nb is not None:
                f.material_index = nb.material_index
        bm.to_mesh(me)
    finally:
        bm.free()
    me.update()
