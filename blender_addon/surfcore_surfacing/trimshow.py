# SPDX-License-Identifier: GPL-3.0-or-later
"""The displayed mesh of a surface, whole or cut to its trim loops. Shared with Surfcore Exchange (import / export only):
nothing here may need the rest of the add-on, except the native core as `sc` of the package."""
import numpy as np
from mathutils import geometry


def _core():
    from . import sc
    return sc


_GRID_QUADS = {}


def _grid_mesh(me, verts, n, m=None):
    """Fill an empty mesh with the (n + 1) x (m + 1) grid of verts (row by row, as tessellate gives them) and
    its n x m quads, smooth shaded; numpy arrays instead of from_pydata's Python tuples (faster on imports)."""
    m = n if m is None else m
    g = _GRID_QUADS.get((n, m))
    if g is None:
        r = m + 1
        i, j = np.meshgrid(np.arange(n), np.arange(m), indexing="ij")
        a = (i * r + j).reshape(-1)
        g = _GRID_QUADS[(n, m)] = (np.stack([a, a + r, a + r + 1, a + 1], 1).astype(np.int32).reshape(-1),
                                   np.arange(0, 4 * n * m, 4, dtype=np.int32))
    quads, starts = g
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", np.asarray(verts, dtype=np.float32).reshape(-1))
    me.loops.add(len(quads))
    me.polygons.add(len(starts))
    me.polygons.foreach_set("loop_start", starts)
    me.polygons.foreach_set("vertices", quads)
    me.update(calc_edges=True)


# --------------------------------------------------------------------------- trimmed display

def _inside(pt, loops):
    """Even-odd rule over all loops (outer + holes)."""
    x, y = pt
    c = False
    for lp in loops:
        n = len(lp)
        j = n - 1
        for i in range(n):
            xi, yi = lp[i]
            xj, yj = lp[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi:
                c = not c
            j = i
    return c


def _inside_many(pts, loops, budget=2_000_000):
    """Even-odd rule for many points at once (numpy). A horizontal ray from a point can only cross the
    loop edges that span the point's height, so the edges are sorted into height bands and each point is
    tested against its band only (exact, and dozens of times faster on the long trim loops of IGES
    files: a face with a 4000-point loop took 80 ms). Within a band the points go in blocks so that a
    block times the band's edges stays within `budget` values."""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    inside = np.zeros(len(P), dtype=bool)
    if not len(P):
        return inside
    px, py = P[:, 0], P[:, 1]
    for lp in loops:
        L = np.asarray(lp, dtype=np.float64)
        if len(L) < 3:
            continue
        xi, yi = L[:, 0], L[:, 1]
        xj, yj = np.roll(xi, 1), np.roll(yi, 1)
        lo_e, hi_e = np.minimum(yi, yj), np.maximum(yi, yj)
        y0, y1 = float(lo_e.min()), float(hi_e.max())
        cand = np.nonzero((py >= y0) & (py <= y1))[0]        # outside the loop's height: no crossing
        if not len(cand):
            continue
        nb = int(min(256, max(1, len(L) // 16)))
        h = (y1 - y0) / nb or 1.0
        band = np.clip(((py[cand] - y0) / h).astype(np.int64), 0, nb - 1)
        e_lo = np.clip(((lo_e - y0) / h).astype(np.int64), 0, nb - 1)
        e_hi = np.clip(((hi_e - y0) / h).astype(np.int64), 0, nb - 1)
        order = np.argsort(band, kind="stable")
        cuts = np.searchsorted(band[order], np.arange(nb + 1))
        for b in range(nb):
            sel = cand[order[cuts[b]:cuts[b + 1]]]
            if not len(sel):
                continue
            ed = np.nonzero((e_lo <= b) & (e_hi >= b))[0]
            if not len(ed):
                continue
            Xi, Yi, Xj, Yj = xi[ed][None, :], yi[ed][None, :], xj[ed][None, :], yj[ed][None, :]
            step = max(1, budget // len(ed))
            for a in range(0, len(sel), step):
                part = sel[a:a + step]
                x, y = px[part][:, None], py[part][:, None]
                cond = (Yi > y) != (Yj > y)
                with np.errstate(divide='ignore', invalid='ignore'):
                    xc = (Xj - Xi) * (y - Yi) / (Yj - Yi) + Xi
                inside[part] ^= (np.count_nonzero(cond & (x < xc), axis=1) % 2).astype(bool)
    return inside


def trim_regions(loops):
    """Group trim loops into regions [(outer, [holes])] by nesting depth (even-odd rule): a surface
    trimmed by Tubular Offset (Automatic) keeps two separate outer loops in one surface, as in Alias."""
    loops = [lp for lp in loops if len(lp) >= 3]
    if len(loops) <= 1:
        return [(lp, []) for lp in loops]
    arrays = [np.asarray(lp, dtype=np.float64) for lp in loops]      # (once: files carry loops of 60 000 points)
    firsts = np.array([lp[0][:2] for lp in loops], dtype=np.float64)
    hit = [_inside_many(firsts, [L]) for L in arrays]
    inside = [[j for j in range(len(loops)) if j != i and hit[j][i]] for i in range(len(loops))]
    outers = [i for i in range(len(loops)) if len(inside[i]) % 2 == 0]
    regions = {i: [] for i in outers}
    for i in range(len(loops)):
        if i in regions:
            continue
        hosts = [j for j in inside[i] if j in regions]
        if hosts:      # the innermost containing outer loop
            regions[max(hosts, key=lambda j: len(inside[j]))].append(loops[i])
    return [(loops[i], regions[i]) for i in outers]


DISPLAY_LOOP_POINTS = 4000


def _thin(lp, most=DISPLAY_LOOP_POINTS):
    """At most `most` points of a trim loop for the display (files can carry 60 000); the stored
    loop is not changed."""
    n = len(lp)
    if n <= most:
        return lp
    idx = sorted(set(int(round(k * (n - 1) / (most - 1))) for k in range(most)))
    return [lp[i] for i in idx]


DISPLAY_LOOP_TOL = 5e-5      # display only: how far the drawn trim edge may leave the file's trim polyline, in the
                             # surface's parameter range scaled to 0..1 (finer than the 32-step display grid)


def _simplify(lp, tol=DISPLAY_LOOP_TOL):
    """A closed trim loop thinned for the display: files carry thousands of points per loop, most of them on
    straight or gently curved stretches, and each one cost time in every step of the display (inside tests,
    triangulation, evaluation). Passes over the whole loop at once (numpy): every other point lying within tol / 3
    of the line between its neighbours goes, until none does (the loop then stays within tol of the original)."""
    P = np.asarray(lp, dtype=np.float64)
    n = len(P)
    if n <= 8:
        return lp
    idx = np.arange(n)
    t2 = (tol / 3.0) ** 2
    idle = 0
    for k in range(64):
        m = len(idx)
        if m <= 8:
            break
        C = P[idx]
        A, B = np.roll(C, 1, axis=0), np.roll(C, -1, axis=0)
        d = B - A
        L = (d * d).sum(1)
        tt = np.clip(np.where(L > 0, ((C - A) * d).sum(1) / np.where(L > 0, L, 1.0), 0.0), 0.0, 1.0)
        dist = ((C - (A + tt[:, None] * d)) ** 2).sum(1)
        rem = (dist <= t2) & (np.arange(m) % 2 == k % 2)
        rem[0] = False
        if not rem.any():
            idle += 1
            if idle >= 2:                       # neither parity drops anything more
                break
            continue
        idle = 0
        idx = idx[~rem]
    return [lp[i] for i in idx]


def _densify(lp, h):
    """A closed loop with points added so that no edge is longer than `h` (in 0..1 parameter units): a straight
    trim edge in u, v is mostly curved on the surface, and the display must follow it as closely as the grid
    inside does (the thinning and the reader's corners-only polylines leave long edges)."""
    P = np.asarray(lp, dtype=np.float64)
    if len(P) < 2:
        return lp
    Q = np.roll(P, -1, axis=0)
    n = np.maximum(1, np.ceil(np.hypot(*(Q - P).T) / h).astype(np.int64))
    if int(n.max()) == 1:
        return lp
    seg = np.repeat(np.arange(len(P)), n)
    f = (np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n, n)
    out = P[seg] + (Q[seg] - P[seg]) * f[:, None]
    return [tuple(q) for q in out.tolist()]


def face_steps(surf, loops, scale, steps=32):
    """The steps of a trimmed face's display (trimmed_mesh_arrays): they go over the whole surface, so a small face on a
    large curved surface gets more, else its edge is drawn with chords (1.1 mm off on a strip 32 mm long)."""
    sc = _core()
    if min(scale) < 1.0 and max(scale) < 1.0 or not hasattr(sc, "face_steps"):
        return steps
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    return sc.face_steps(surf, (ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]), loops, steps, scale)


def trimmed_mesh_arrays(surf, loops, steps=32, scale=(1.0, 1.0)):
    """The trimmed display as numpy arrays: points (n, 3), unit normals (n, 3), triangles (t, 3) int32, uvs (n, 2).
    The steps around Blender's constrained triangulation run in the Rust core (surfcore/src/trimmesh.rs, a port of
    `_trimmed_mesh_py` below): in Python they were most of an IGES import's time (42 of 66 s for 2614 faces).
    scale: the core's display_scale, for a display without points along a surface's straight directions."""
    sc = _core()
    if not hasattr(sc, "trim_mesh_prepare"):
        pts, nrm, tris, uvs = _trimmed_mesh_py(surf, loops, steps)
        return (np.asarray(pts, dtype=np.float64).reshape(-1, 3), np.asarray(nrm, dtype=np.float64).reshape(-1, 3),
                np.asarray(tris, dtype=np.int32).reshape(-1, 3), np.asarray(uvs, dtype=np.float64).reshape(-1, 2))
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    dom = (ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1])
    verts2d, edges = sc.trim_mesh_prepare(dom, loops, steps, scale)
    out = geometry.delaunay_2d_cdt(verts2d, edges, [], 0, 1e-9)
    p, n, t, uv = sc.trim_mesh_finish(surf, dom, loops, steps, verts2d, out[0], out[3], out[2], scale)
    return (np.frombuffer(p, dtype=np.float64).reshape(-1, 3), np.frombuffer(n, dtype=np.float64).reshape(-1, 3),
            np.frombuffer(t, dtype=np.uint32).astype(np.int32).reshape(-1, 3), np.frombuffer(uv, dtype=np.float64).reshape(-1, 2))


BATCH = 512          # faces whose displays are made at once (an import): enough for all cores, little memory


def trimmed_mesh_many(faces):
    """The displays of many trimmed faces [(surf, loops, steps)], made on all cores: for each (points, normals, triangles, uvs,
    scale) as trimmed_mesh_arrays gives them, or None for a face to be made by that one: its loops cross (Blender's
    triangulation adds the crossing points), or the surface is no good. `steps` is raised as by face_steps."""
    sc = _core()
    if not hasattr(sc, "trim_displays") or not faces:
        return [None] * len(faces)
    try:
        made = sc.trim_displays(faces)
    except (ValueError, TypeError):             # one bad surface: each by itself, so that only that one fails
        return [None] * len(faces)
    return [None if d is None else
            (np.frombuffer(d[0], dtype=np.float64).reshape(-1, 3), np.frombuffer(d[1], dtype=np.float64).reshape(-1, 3),
             np.frombuffer(d[2], dtype=np.uint32).astype(np.int32).reshape(-1, 3), np.frombuffer(d[3], dtype=np.float64).reshape(-1, 2),
             d[4]) for d in made]


def faces_with_displays(faces, scale, steps=lambda surf: 32):
    """The faces of a file (label, surface, loops, natural, colour) in the scene's units, each with the display of a trimmed
    one made ahead (trimmed_mesh_many; None: to be made by itself), BATCH at a time."""
    for a in range(0, len(faces), BATCH):
        part = []
        for label, surf, loops, natural, color in faces[a:a + BATCH]:
            if scale != 1.0:
                surf = (*surf[:6], [tuple(p) for p in (np.asarray(surf[6], dtype=np.float64) * scale).tolist()], surf[7])
            part.append((label, surf, loops, natural, color))
        cut = [k for k, f in enumerate(part) if not f[3]]
        made = dict(zip(cut, trimmed_mesh_many([(part[k][1], part[k][2], steps(part[k][1])) for k in cut])))
        for k, f in enumerate(part):
            yield (*f, made.get(k))


def trimmed_mesh(surf, loops, steps=32):
    """(verts, normals, triangles, uvs) of the surface cut to its trim loops, as lists."""
    P, N, T, UV = trimmed_mesh_arrays(surf, loops, steps)
    return P.tolist(), N.tolist(), [tuple(t) for t in T.tolist()], [tuple(q) for q in UV.tolist()]


def fill_triangles(me, P, T):
    """An empty mesh filled with points P (n, 3) and triangles T (t, 3) through raw arrays (Mesh.from_pydata
    flattens Python tuples: a third of a trimmed display's time)."""
    nt = len(T)
    me.vertices.add(len(P))
    me.vertices.foreach_set("co", np.ascontiguousarray(P, dtype=np.float32).reshape(-1))
    me.loops.add(3 * nt)
    me.polygons.add(nt)
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * nt, 3, dtype=np.int32))
    corners = np.ascontiguousarray(T, dtype=np.int32).reshape(-1)
    a = me.attributes.get(".corner_vert")           # (where Blender keeps them: half the time of the polygons' own setter)
    if a is not None and a.data_type == 'INT' and len(a.data) == len(corners):
        a.data.foreach_set("value", corners)
    else:
        me.polygons.foreach_set("vertices", corners)
    if nt:
        me.update(calc_edges=True)


def _trimmed_mesh_py(surf, loops, steps=32):
    """(verts, normals, triangles, uvs) of the surface cut to its trim loops (Python; the reference for the Rust path)."""
    sc = _core()
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    u0, u1 = ku[du], ku[len(ku) - du - 1]
    v0, v1 = kv[dv], kv[len(kv) - dv - 1]
    su, sv = (u1 - u0) or 1.0, (v1 - v0) or 1.0
    norm = lambda p: ((p[0] - u0) / su, (p[1] - v0) / sv)
    nl = [_densify(_thin(_simplify([norm(p) for p in lp])), 1.0 / steps) for lp in loops if len(lp) >= 3]
    verts2d, edges = [], []
    for lp in nl:
        base = len(verts2d)
        pts = lp[:-1] if lp[0] == lp[-1] else lp
        verts2d += pts
        n = len(pts)
        edges += [(base + k, base + (k + 1) % n) for k in range(n)]
    # inner points in rows along u, every other row shifted half a step (a square grid has four points on a
    # circle in every cell: the triangulation then depends on the order of the points, and a mirrored surface's
    # display came out different; this lattice has no such ties, and is symmetric in u and in v)
    g = np.linspace(0.0, 1.0, steps + 1)
    mid = 0.5 * (g[:-1] + g[1:])
    grid = np.concatenate([np.stack([g if j % 2 == 0 else mid, np.full(len(g) - j % 2, b)], 1)
                           for j, b in enumerate(g)])
    verts2d += [tuple(q) for q in grid[_inside_many(grid, nl)].tolist()]
    out = geometry.delaunay_2d_cdt(verts2d, edges, [], 0, 1e-9)
    vco, _e, faces, orig = out[0], out[1], out[2], out[3]
    # the triangles inside the trim and their vertices, renumbered (numpy: the Python loops here were half
    # of a trimmed surface's display time)
    V = np.array([tuple(v) for v in vco], dtype=np.float64).reshape(-1, 2)
    src = np.array([o[0] if len(o) else -1 for o in orig], dtype=np.int64)
    if len(src) == len(V) and (src >= 0).any():    # the CDT's coordinates are float32: back to the input's
        W = np.asarray(verts2d, dtype=np.float64).reshape(-1, 2)
        V[src >= 0] = W[src[src >= 0]]
    F = np.array([f for f in faces if len(f) == 3], dtype=np.int64).reshape(-1, 3)
    if len(F):
        F = F[_inside_many(V[F].mean(axis=1), nl)]
        e1, e2 = V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]
        F = F[np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) > 1e-14]     # flat ones along a straight trim
        # edge (its points in a row, float32 in the CDT) cover nothing and came and went with rounding
    used, inv = np.unique(F, return_inverse=True)
    tris = [tuple(t) for t in inv.reshape(-1, 3).tolist()]
    uvs = [tuple(p) for p in np.stack([u0 + V[used, 0] * su, v0 + V[used, 1] * sv], 1).tolist()]
    pts, nrm = sc.surface_eval(surf, uvs)
    return pts, nrm, tris, uvs


def set_point_normals(me, N):
    """The display's normals per point, as Blender 5's float custom normal attribute (written from a buffer:
    normals_split_custom_set_from_vertices took 0.9 ms per surface). Points without a surface normal (zero
    vector, e.g. a degenerate corner) take the mesh's own vertex normal, as that call did."""
    N = np.ascontiguousarray(N, dtype=np.float32).reshape(-1, 3)
    if len(N) != len(me.vertices):
        return
    zero = (N * N).sum(1) < 0.25
    if zero.any():
        auto = np.zeros(3 * len(N), np.float32)
        me.vertices.foreach_get("normal", auto)
        N = N.copy()
        N[zero] = auto.reshape(-1, 3)[zero]
    a = me.attributes.get("custom_normal")
    if a is not None:
        me.attributes.remove(a)
    a = me.attributes.new("custom_normal", 'FLOAT_VECTOR', 'POINT')
    a.data.foreach_set("vector", N.reshape(-1))
