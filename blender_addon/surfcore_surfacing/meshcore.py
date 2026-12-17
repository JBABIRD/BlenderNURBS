# SPDX-License-Identifier: GPL-3.0-or-later
"""Meshes as numpy arrays for the Mesh palette: read in world space (so that a scaled, turned or mirrored object is measured
in real lengths), changed, written back; counts of borders and components; picking triangles as Alias (normal angle,
grow); the crossing triangles and folded edges of Mesh Repair. The heavy parts are in the Rust core (meshops.rs)."""
import bpy
import numpy as np


def positions(me):
    """The vertices' positions (n, 3) in the mesh's own space."""
    P = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", P)
    return P.reshape(-1, 3).astype(np.float64)


def triangles(me):
    """(triangles (m, 3), the polygon each comes from)."""
    me.calc_loop_triangles()
    m = len(me.loop_triangles)
    T, F = np.empty(3 * m, np.int32), np.empty(m, np.int32)
    me.loop_triangles.foreach_get("vertices", T)
    me.loop_triangles.foreach_get("polygon_index", F)
    return T.reshape(-1, 3).astype(np.int64), F.astype(np.int64)


def world(ob, P):
    M = np.array(ob.matrix_world)
    return P @ M[:3, :3].T + M[:3, 3]


def to_local(ob, W):
    """World positions in the object's own space (ValueError: an object scaled to nothing)."""
    M = np.array(ob.matrix_world)
    if abs(np.linalg.det(M[:3, :3])) < 1e-30:
        raise ValueError(f"{ob.name} is scaled to nothing")
    return np.linalg.solve(M[:3, :3], (W - M[:3, 3]).T).T


def mirrored(ob):
    return ob.matrix_world.determinant() < 0.0


def arrays(ob):
    """(V in world space, T, the polygon of each triangle). A mirrored object's triangles come turned round: the side
    they face is the one Blender shows."""
    me = ob.data
    T, F = triangles(me)
    if mirrored(ob):
        T = T[:, [0, 2, 1]]
    return world(ob, positions(me)), T, F


def move_vertices(ob, W, moved):
    """Write the world positions of the vertices in the mask `moved`; the others keep their exact coordinates."""
    P = positions(ob.data)
    if moved.any():
        P[moved] = to_local(ob, W[moved])
        ob.data.vertices.foreach_set("co", P.astype(np.float32).ravel())
        ob.data.update()


def fill_mesh(me, P, T, smooth=None, material=None):
    """Put points and triangles into an empty mesh datablock (much faster than from_pydata on a scan)."""
    P, T = np.asarray(P, np.float32), np.asarray(T, np.int32).reshape(-1, 3)
    me.vertices.add(len(P))
    me.vertices.foreach_set("co", P.ravel())
    if len(T):
        me.loops.add(3 * len(T))
        me.loops.foreach_set("vertex_index", T.ravel())
        me.polygons.add(len(T))
        me.polygons.foreach_set("loop_start", np.arange(0, 3 * len(T), 3, dtype=np.int32))
        if smooth is not None:
            me.polygons.foreach_set("use_smooth", np.broadcast_to(np.asarray(smooth, bool), (len(T),)).copy())
        if material is not None:
            me.polygons.foreach_set("material_index", np.asarray(material, np.int32))
    me.update(calc_edges=True)
    me.validate()
    return me


VALUE = {'FLOAT': ("value", 1, np.float32), 'INT': ("value", 1, np.int32), 'BOOLEAN': ("value", 1, bool),
         'INT8': ("value", 1, np.int32), 'FLOAT2': ("vector", 2, np.float32), 'FLOAT_VECTOR': ("vector", 3, np.float32),
         'FLOAT_COLOR': ("color", 4, np.float32), 'BYTE_COLOR': ("color_srgb", 4, np.float32)}


def _corners(old, me, source):
    """For each corner of the triangle mesh `me` the corner of `old` whose values it takes. me's vertices are numbered as
    `source` = (the old vertex of each, the old polygon of each triangle). The corner of the same vertex in an old polygon of
    the same chart (polygons joined across edges where every UV map is continuous); the chart is one that all three vertices
    have, where there is one."""
    n, m = len(old.loops), len(old.polygons)
    lv, start, total = np.empty(n, np.int32), np.empty(m, np.int32), np.empty(m, np.int32)
    old.loops.foreach_get("vertex_index", lv)
    old.polygons.foreach_get("loop_start", start)
    old.polygons.foreach_get("loop_total", total)
    poly = np.repeat(np.arange(m), total)
    after = np.arange(n) + 1
    after[start + total - 1] = start
    a, b = np.arange(n), after                        # each side of a polygon: from the lower vertex to the higher
    swap = lv[a] > lv[b]
    a, b = np.where(swap, b, a), np.where(swap, a, b)
    order = np.lexsort((lv[b], lv[a]))
    x, y = order[:-1], order[1:]
    same = (lv[a[x]] == lv[a[y]]) & (lv[b[x]] == lv[b[y]])
    for layer in old.uv_layers:
        uv = np.empty(2 * n, np.float32)
        layer.uv.foreach_get("vector", uv)
        uv = uv.reshape(-1, 2)
        for c in (a, b):
            same &= np.abs(uv[c[x]] - uv[c[y]]).max(axis=1) < 1e-5
    chart = joined(m, poly[x[same]], poly[y[same]])[poly]
    V = len(old.vertices)
    key = chart.astype(np.int64) * V + lv
    key, at = np.unique(key, return_index=True)
    T = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", T)
    T = source[0][T].reshape(-1, 3)

    def find(c, v):
        k = c * V + v
        i = np.minimum(np.searchsorted(key, k), len(key) - 1)
        return at[i], key[i] == k
    want = chart[start[source[1]]].astype(np.int64)
    good = np.all([find(want, T[:, j])[1] for j in range(3)], axis=0)
    by = np.argsort(lv[at], kind="stable")            # the charts at every vertex
    first = np.searchsorted(lv[at][by], np.arange(V + 1))
    some = chart[at][by]
    for r in range(int(np.diff(first).max(initial=0))):
        todo = np.flatnonzero(~good & (first[T[:, 0]] + r < first[T[:, 0] + 1]))
        c = some[first[T[todo, 0]] + r]
        ok = np.all([find(c, T[todo, j])[1] for j in range(3)], axis=0)
        want[todo[ok]], good[todo[ok]] = c[ok], True
    out = np.empty(T.shape, np.int64)
    for j in range(3):
        i, ok = find(want, T[:, j])
        out[:, j] = np.where(ok, i, at[by][first[T[:, j]]])
    return out.ravel()


def _carry(old, me, verts, source):
    """Custom properties, UV maps, colours and other attributes of the old mesh on the new one."""
    for k in old.keys():
        me[k] = old[k]
    me.use_fake_user = old.use_fake_user
    if verts is None or len(me.polygons) != len(source) or not len(source):
        return                                        # (validate took triangles out: nothing to number by)
    rows = {'POINT': verts, 'FACE': source}
    size = {'POINT': len(old.vertices), 'FACE': len(old.polygons), 'CORNER': len(old.loops)}
    for a in old.attributes:
        if a.domain not in size or a.data_type not in VALUE or a.name.startswith(".") or a.is_internal \
                or a.name in {"position", "material_index", "sharp_face", "custom_normal"}:
            continue
        if a.domain == 'CORNER' and 'CORNER' not in rows:
            rows['CORNER'] = _corners(old, me, (verts, source))
        what, d, kind = VALUE[a.data_type]
        x = np.empty(size[a.domain] * d, kind)
        a.data.foreach_get(what, x)
        b = me.attributes.new(a.name, a.data_type, a.domain)
        if b is not None:
            b.data.foreach_set(what, x.reshape(-1, d)[rows[a.domain]].ravel())
    if old.uv_layers.active is not None and old.uv_layers.active.name in me.uv_layers:
        me.uv_layers.active = me.uv_layers[old.uv_layers.active.name]
    for k in ("active_color_name", "default_color_name"):
        setattr(me.color_attributes, k, getattr(old.color_attributes, k))


def replace_mesh(ob, P, T, source=None, verts=None):
    """Give the object a new mesh: local positions, triangles (their winding in the object's own space), `source` the old
    polygon each triangle comes from (its shading and material are kept), `verts` the old vertex each vertex was: then UV maps,
    colours, other attributes and vertex groups stay too. Other objects that share the mesh get it too, as an instance in
    Alias. Shape keys go."""
    old = ob.data
    n = len(old.polygons)
    sm, mi = np.zeros(max(n, 1), bool), np.zeros(max(n, 1), np.int32)
    if n:
        old.polygons.foreach_get("use_smooth", sm)
        old.polygons.foreach_get("material_index", mi)
    if source is None:
        source = np.zeros(len(T), np.int64)
    me = bpy.data.meshes.new(old.name)
    for m in old.materials:
        me.materials.append(m)
    fill_mesh(me, P, T, sm[source], mi[source])
    _carry(old, me, verts, source)
    name = old.name
    groups = []
    if verts is not None and len(ob.vertex_groups):
        new = {}
        for i, v in enumerate(verts.tolist()):
            for g in old.vertices[v].groups:
                new.setdefault((g.group, g.weight), []).append(i)
        groups = [(g.name, g.lock_weight, [(w, i) for (j, w), i in new.items() if j == g.index]) for g in ob.vertex_groups]
    for o in [o for o in bpy.data.objects if o.data is old]:
        o.data = me
    for gname, lock, weights in groups:
        g = ob.vertex_groups.get(gname) or ob.vertex_groups.new(name=gname)
        for w, i in weights:
            g.add(i, w, 'REPLACE')
        g.lock_weight = lock
    old.use_fake_user = False
    if old.users == 0:
        bpy.data.meshes.remove(old)
        me.name = name
    return me


def new_object(name, W, T, like=None, smooth=False, collections=()):
    """A mesh object from world positions; its origin at the first vertex (a far part keeps its precision)."""
    W = np.asarray(W, float)
    org = W[0].copy() if len(W) else np.zeros(3)
    me = fill_mesh(bpy.data.meshes.new(name), W - org, T, smooth)
    ob = bpy.data.objects.new(name, me)
    ob.location = org
    for c in (like.users_collection if like is not None else collections) or [bpy.context.scene.collection]:
        c.objects.link(ob)
    return ob


# ---------------------------------------------------------------------------------------- topology

def half_edges(T):
    """(directed sides (3m, 2), the unique edge of each, uses per unique edge, unique edges)."""
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]) if len(T) else np.zeros((0, 2), np.int64)
    u, inv, count = np.unique(np.sort(e, axis=1), axis=0, return_inverse=True, return_counts=True)
    return e, inv.reshape(-1), count, u


def joined(n, a, b):
    """Labels 0.. of n things joined in pairs a[i], b[i]."""
    lab = np.arange(n)
    while len(a):
        lo = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, lab[a], lo)
        np.minimum.at(new, lab[b], lo)
        new = new[new]
        while True:
            again = new[new]
            if np.array_equal(again, new):
                break
            new = again
        if np.array_equal(new, lab):
            break
        lab = new
    return np.unique(lab, return_inverse=True)[1].reshape(-1)


def edge_pairs(T):
    """Pairs of triangles that share an edge with no third one: (first, second, their unique edge, the edges)."""
    _e, inv, count, u = half_edges(T)
    m = len(T)
    order = np.argsort(inv, kind="stable")
    at = np.concatenate([[0], np.cumsum(count)])[:-1]
    two = np.flatnonzero(count == 2)
    h0, h1 = order[at[two]], order[at[two] + 1]
    return h0 % max(m, 1), h1 % max(m, 1), two, u


def components(T):
    """The component of each triangle (triangles joined over shared edges), 0 .. n-1."""
    _e, inv, count, _u = half_edges(T)
    m = len(T)
    if not m:
        return np.zeros(0, np.int64)
    order = np.argsort(inv, kind="stable")
    face = order % m
    same = inv[order][1:] == inv[order][:-1]
    return joined(m, face[:-1][same], face[1:][same])


def boundaries(T):
    """Number of borders: connected runs of sides with one triangle."""
    _e, _inv, count, u = half_edges(T)
    b = u[count == 1]
    if not len(b):
        return 0
    ids, x = np.unique(b, return_inverse=True)
    x = x.reshape(-1, 2)
    return int(joined(len(ids), x[:, 0], x[:, 1]).max()) + 1


def info(V, T):
    """Alias' Mesh Information: triangles, vertices, boundaries, components."""
    return {"triangles": len(T), "vertices": len(V), "boundaries": boundaries(T),
            "components": int(components(T).max()) + 1 if len(T) else 0}


def normals(V, T):
    """Unit normals of the triangles (zero for a degenerate one)."""
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]


# ---------------------------------------------------------------------------------------- picking triangles (Alias)

def normal_region(V, T, seed, angle, N=None):
    """Alias' Normal Angle pick: the connected triangles round triangle `seed` whose normals differ from its own by less
    than `angle` (degrees). Returns a mask."""
    N = normals(V, T) if N is None else N
    ok = N @ N[seed] >= np.cos(np.radians(angle)) - 1e-12
    ok[seed] = True
    a, b, _e, _u = edge_pairs(T)
    both = ok[a] & ok[b]
    lab = joined(len(T), a[both], b[both])
    return ok & (lab == lab[seed])


def grow(T, mask, all_=False):
    """Grow Once: one more row of triangles round the picked ones (every triangle at one of their vertices). Grow All: the
    whole components they lie in."""
    if not mask.any():
        return mask.copy()
    if all_:
        c = components(T)
        return np.isin(c, np.unique(c[mask]))
    v = np.zeros(int(T.max()) + 1, bool)
    v[T[mask]] = True
    return v[T].any(axis=1)


# ---------------------------------------------------------------------------------------- the Rust core

def _raw(V, T):
    return np.ascontiguousarray(V, np.float64).tobytes(), np.ascontiguousarray(T, np.uint32).tobytes()


def smooth(V, T, iterations, radius, fixed, limit=0.0):
    """Mesh Smooth: (positions, iterations done). radius None: Preserve Features off."""
    from . import sc
    p, t = _raw(V, T)
    out, n = sc.mesh_smooth(p, t, int(iterations), float(radius or 0.0), np.asarray(fixed, np.uint8).tobytes(), float(limit))
    return np.frombuffer(out, np.float64).reshape(-1, 3).copy(), n


def reduce(V, T, tol, target=0):
    """Mesh Reduce down to `target` vertices (0: no such end) or until the next vertex would be off by more than tol (0: no
    limit): (triangles with the old vertex numbers, the greatest distance of a vertex left out)."""
    from . import sc
    p, t = _raw(V, T)
    out, e = sc.mesh_reduce(p, t, float(tol), int(target))
    return np.frombuffer(out, np.uint32).reshape(-1, 3).astype(np.int64), e


def crossings(V, T):
    """Pairs of triangles that cross or lie over each other."""
    from . import sc
    return np.frombuffer(sc.mesh_crossings(*_raw(V, T)), np.uint32).reshape(-1, 2).astype(np.int64)


def folded(V, T, angle):
    """Pairs of triangles folded over: the angle between their planes at the shared edge is under `angle` degrees (0 lying
    on each other, 180 flat)."""
    a, b, e, u = edge_pairs(T)
    if not len(a):
        return np.zeros((0, 2), np.int64)
    e0, e1 = V[u[e, 0]], V[u[e, 1]]
    d = e1 - e0
    d /= np.maximum(np.linalg.norm(d, axis=1), 1e-300)[:, None]

    def arm(f):
        t = T[f]
        third = np.where((t[:, 0] != u[e, 0]) & (t[:, 0] != u[e, 1]), t[:, 0],
                         np.where((t[:, 1] != u[e, 0]) & (t[:, 1] != u[e, 1]), t[:, 1], t[:, 2]))
        w = V[third] - e0
        w -= (w * d).sum(axis=1)[:, None] * d
        return w / np.maximum(np.linalg.norm(w, axis=1), 1e-300)[:, None]
    bad = (arm(a) * arm(b)).sum(axis=1) > np.cos(np.radians(angle))
    return np.stack([a[bad], b[bad]], axis=1)


def border_triangles(P):
    """Triangles between a closed border's points with the least area."""
    from . import sc
    return np.frombuffer(sc.mesh_border_triangles(np.ascontiguousarray(P, np.float64).tobytes()), np.uint32).reshape(-1, 3)


def cloud_triangles(P, max_edge=0.0):
    """Triangles for a cloud on a surface of any shape."""
    from . import sc
    out = sc.mesh_cloud(np.ascontiguousarray(P, np.float64).tobytes(), float(max_edge))
    return np.frombuffer(out, np.uint32).reshape(-1, 3).astype(np.int64)


def unjoined(T):
    """What to say about triangles of which no two are joined (an imported "soup": every triangle with vertices of its own)."""
    return "; no two triangles are joined: Mesh Weld Vertices first" if len(T) > 1 and half_edges(T)[2].max() == 1 else ""


def modifiers_note(ob):
    """What a tool that changes the mesh below an object's modifiers says about them."""
    if ob.modifiers:
        return f" ({ob.name} has modifiers: the mesh below them was changed)"
    if ob.data.shape_keys is not None:
        return f" ({ob.name} has shape keys, which may hide the change)"
    return ""
