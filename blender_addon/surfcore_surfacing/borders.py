# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface borders: the wireframe display and picking by the border (as Alias).

With Hardware Shade off (Toggle Shade) or as a template, Alias draws a surface by its border: the natural edges,
or the trim boundary of a trimmed surface. Blender would draw every edge of the display mesh (the tessellation
grid, the triangles of a trimmed surface), so a wireframe display child gets a Geometry Nodes modifier that keeps
only the mesh's open edges. Its mesh data keeps the faces (ray casts against wireframe surfaces use them).

Picking: a click near a surface's border picks that surface, also when the border lies behind another surface
(Alias picks by the drawn lines, not by what is in front).
"""

import bpy
import numpy as np
from mathutils import Matrix, Vector

GROUP = "Surfcore Borders"
MOD = "Surfcore Borders"


# --------------------------------------------------------------------------- wireframe display

def _group():
    ng = bpy.data.node_groups.get(GROUP)
    if ng is not None and ng.bl_idname == 'GeometryNodeTree' and ng.get("sc_version") == 2 and len(ng.links) == 5:
        return ng
    if ng is not None:                                  # an older or broken one: rebuild it under the same name
        ng.name = GROUP + " (old)"
    ng = bpy.data.node_groups.new(GROUP, 'GeometryNodeTree')
    ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    try:
        ng.is_modifier = True
    except AttributeError:
        pass
    n = ng.nodes
    gi, go = n.new('NodeGroupInput'), n.new('NodeGroupOutput')
    nb = n.new('GeometryNodeInputMeshEdgeNeighbors')
    cmp = n.new('FunctionNodeCompare')
    cmp.data_type, cmp.operation = 'INT', 'NOT_EQUAL'
    dele = n.new('GeometryNodeDeleteGeometry')
    dele.domain, dele.mode = 'EDGE', 'EDGE_FACE'
    def sock(socks, *idents):                           # Blender 5: "A" / "B"; older: "A_INT" / "B_INT"
        return next(x for i in idents for x in socks if x.identifier == i and x.enabled)
    sock(cmp.inputs, "B", "B_INT").default_value = 1     # an open edge has one face
    ng.links.new(nb.outputs["Face Count"], sock(cmp.inputs, "A", "A_INT"))
    ng.links.new(cmp.outputs[0], dele.inputs["Selection"])
    ng.links.new(gi.outputs[0], dele.inputs["Geometry"])
    rest = n.new('GeometryNodeDeleteGeometry')           # a face with open edges only (a flat surface's display is one) has no edge above
    rest.domain, rest.mode = 'FACE', 'ONLY_FACE'
    ng.links.new(dele.outputs[0], rest.inputs["Geometry"])
    ng.links.new(rest.outputs[0], go.inputs[0])
    ng["sc_version"] = 2
    old = bpy.data.node_groups.get(GROUP + " (old)")
    if old is not None:
        for o in bpy.data.objects:
            for m in o.modifiers:
                if m.type == 'NODES' and m.node_group == old:
                    m.node_group = ng
        bpy.data.node_groups.remove(old)
    return ng


def is_wire(disp):
    return disp is not None and disp.display_type == 'WIRE'


def has_border_modifier(disp):
    m = disp.modifiers.get(MOD) if disp is not None and disp.type == 'MESH' else None
    return m is not None and m.show_viewport


def set_wire(disp, on):
    """Draw a surface's display child as its border (on) or shaded."""
    if disp is None or disp.type != 'MESH':
        return
    disp.display_type = 'WIRE' if on else 'TEXTURED'
    sync(disp)


def sync(disp):
    """The border modifier on a wireframe display child, none on a shaded one."""
    m = disp.modifiers.get(MOD)
    if disp.display_type == 'WIRE':
        if m is None:
            m = disp.modifiers.new(MOD, 'NODES')
            m.node_group = _group()
            m.show_in_editmode = False
            m.show_expanded = False
        elif m.node_group is None:
            m.node_group = _group()
    elif m is not None:
        disp.modifiers.remove(m)


def sync_all():
    """Displays drawn as wireframe before this version (no modifier yet), and modifiers left on shaded ones."""
    for ob in bpy.data.objects:
        if ob.get("sc_display") and ob.type == 'MESH' and (ob.display_type == 'WIRE') != (MOD in ob.modifiers):
            sync(ob)


# --------------------------------------------------------------------------- picking by the border

_pairs_cache = {}           # mesh pointer -> ((vertex, edge, loop count, what it was made from), used vertices, segment pairs)


def border_segments(me):
    """(used vertex indices, pairs into them) of the open edges of a display mesh (the surface's border)."""
    key = me.as_pointer()
    ne, nl = len(me.edges), len(me.loops)
    # (a new mesh often stands where the one before it was, and a plane's trim has the same counts with other holes)
    made = (len(me.vertices), ne, nl, me.get("sc_made_from"))
    c = _pairs_cache.get(key)
    if c is not None and c[0] == made:
        return c[1], c[2]
    ev = np.empty(ne * 2, np.int32)
    me.edges.foreach_get("vertices", ev)
    li = np.empty(nl, np.int32)
    me.loops.foreach_get("edge_index", li)
    cnt = np.bincount(li, minlength=ne) if nl else np.zeros(ne, np.int64)
    pairs = ev.reshape(-1, 2)[cnt == 1] if nl else ev.reshape(-1, 2)
    used, inv = np.unique(pairs, return_inverse=True)
    out = (used, inv.reshape(-1, 2))
    if len(_pairs_cache) > 400000:             # every display of a large model (a few kB each)
        _pairs_cache.clear()
    _pairs_cache[key] = (made,) + out
    return out


def _to_screen(region, rv3d, mw, co):
    """Region pixels of world-transformed points; rows behind the viewer are NaN."""
    M = np.array(rv3d.perspective_matrix @ mw, dtype=np.float64)
    h = np.c_[co, np.ones(len(co))] @ M.T
    w = h[:, 3]
    ok = w > 1e-9
    w = np.where(ok, w, 1.0)
    xy = np.stack([(h[:, 0] / w * 0.5 + 0.5) * region.width, (h[:, 1] / w * 0.5 + 0.5) * region.height], 1)
    xy[~ok] = np.nan
    return xy


def segments_on_screen(region, rv3d, A, B):
    """The world segments A[i] .. B[i] as they are drawn: (a, b, at): their ends in region pixels, what lies behind the viewer
    cut off (NaN: nothing left), and at(i, t), the world points at the shares t of the drawn pieces i (perspective shortens
    the far part; an edge of a plane is one segment)."""
    A, B = (np.asarray(x, dtype=np.float64).reshape(-1, 3) for x in (A, B))
    from .viewmath import projection
    M = projection(region, rv3d)
    ha, hb = (np.c_[x, np.ones(len(x))] @ M.T for x in (A, B))
    wa, wb = ha[:, 3], hb[:, 3]
    least = 1e-5 * np.maximum(wa, wb)
    gone = least <= 1e-14
    cut = (least - wa) / np.where(wa != wb, wb - wa, 1.0)
    sa, sb = np.where((wa < least) & ~gone, cut, 0.0), np.where((wb < least) & ~gone, cut, 1.0)
    out, w = [], []
    for s in (sa, sb):
        h = ha + (hb - ha) * s[:, None]
        v = np.where(gone, 1.0, h[:, 3])
        xy = np.stack([(h[:, 0] / v * 0.5 + 0.5) * region.width, (h[:, 1] / v * 0.5 + 0.5) * region.height], 1)
        xy[gone] = np.nan
        out.append(xy)
        w.append(v)

    def at(i, t):
        p, q = (1.0 - t) * w[1][i], t * w[0][i]
        s = sa[i] + (sb[i] - sa[i]) * q / (p + q)
        return A[i] + (B[i] - A[i]) * np.asarray(s)[..., None]
    return out[0], out[1], at


def border_hits(context, mouse, accept, radius, region=None, rv3d=None, near=None, order=None):
    """[(pixel distance, surface, world point)] of the surfaces whose border passes within `radius` pixels of
    the mouse, nearest first; `accept(surface)` filters them. Hidden behind other surfaces or not. (`near`: _near_on_screen for
    a radius at least one pixel larger, `order`: the places of context.visible_objects, when the caller has them.)"""
    from .nametable import objects_by_name
    with objects_by_name():          # every visible surface's display: one name table, not a search each
        return _border_hits(context, mouse, accept, radius, region, rv3d, near, order)


_world_borders = {}         # surface pointer -> (generation, display pointer, mesh pointer, vertex count, points, pairs)
_generation = [0]           # bumped by undo and file load (__init__.py): every cached border is rebuilt


def invalidate(pointers=None, uids=()):
    """Forget the cached world borders of the objects `pointers` (as_pointer() of surfaces or their displays,
    from the depsgraph's geometry / transform updates) and the boxes of the objects with the session ids `uids`, or all of
    them."""
    if pointers is None:
        _generation[0] += 1
        _world_borders.clear()
        _boxes.clear()
        return
    if _boxes:
        _boxes["moved"].update(uids)
    for p in pointers:
        _world_borders.pop(p, None)


def _world_border(ob, disp):
    """(world points, segment pairs) of a surface's border, cached until the next change in the scene."""
    me = disp.data
    key = (_generation[0], disp.as_pointer(), me.as_pointer(), len(me.vertices))
    c = _world_borders.get(ob.as_pointer())
    if c is not None and c[0] == key:
        return c[1], c[2]
    used, pairs = border_segments(me)
    if len(pairs):
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)[used].astype(np.float64)
        M = np.array(disp.matrix_world, dtype=np.float64)
        co = co @ M[:3, :3].T + M[:3, 3]
    else:
        co = np.zeros((0, 3))
    if len(_world_borders) > 400000:
        _world_borders.clear()
    _world_borders[ob.as_pointer()] = (key, co, pairs)
    return co, pairs


_boxes = {}                 # the bounding boxes' corners of the view layer's objects: uids, C, moved (ids to read again)


def _corners(objects):
    """The world corners (n, 8, 3) of the objects' bounding boxes; kept, only those of changed objects are read again
    (reading all took 0.2 s of every click at 60 000 objects)."""
    from .selsync import _at, _uids
    n, uids = len(objects), _uids(objects)

    def world(B, M):                                # M: transposed, as foreach_get gives it
        B, M = B.reshape(-1, 8, 3).astype(np.float64), M.reshape(-1, 4, 4).astype(np.float64)
        return B @ M[:, :3, :3] + M[:, 3:4, :3]

    def read(obs):
        return world(np.array([[tuple(c) for c in o.bound_box] for o in obs], np.float32),
                     np.array([o.matrix_world.transposed() for o in obs], np.float32))
    if len(uids) != n:                              # objects deleted and not updated yet: foreach_get would crash (_uids)
        _boxes.clear()
        return read(_at(objects, len(uids), range(len(uids)))) if len(uids) else np.zeros((0, 8, 3))
    C = todo = None
    if _boxes:
        last = _boxes["uids"]
        if np.array_equal(uids, last):
            C, todo = _boxes["C"], np.zeros(n, bool)
        elif len(last):
            order = np.argsort(last, kind="stable")
            at = order[np.minimum(np.searchsorted(last, uids, sorter=order), len(last) - 1)]
            C, todo = _boxes["C"][at], last[at] != uids
        if C is not None and _boxes["moved"]:
            todo |= np.isin(uids, np.fromiter(_boxes["moved"], np.int64))
    if C is not None and todo.sum() <= 200 + n // 50:
        obs = [objects[int(i)] for i in np.nonzero(todo)[0]]
        if obs:
            C[todo] = read(obs)
    else:
        B, M = np.empty(n * 24, np.float32), np.empty(n * 16, np.float32)
        objects.foreach_get("bound_box", B)
        objects.foreach_get("matrix_world", M)
        C = world(B, M)
        todo = None
    if todo is None or todo.any() or C is not _boxes["C"]:
        _boxes.clear()
        _boxes.update(uids=uids, C=C, moved=set())
    _boxes["moved"].clear()
    return C


def _near_on_screen(objects, region, rv3d, m, radius):
    """Those of the `objects` (a collection, e.g. view_layer.objects) whose world bounding box reaches into the viewing pyramid
    of the square of `radius` pixels around the mouse `m` (a box partly behind the viewer counts as near; some too many may
    come, never one too few). In one go: a Python step per object took most of a click on a large model."""
    from .selsync import _at
    C = _corners(objects)
    mid, half = _boxes.get("mid"), _boxes.get("half")
    if mid is None:
        lo, hi = C.min(axis=1), C.max(axis=1)
        mid, half = (lo + hi) / 2, (hi - lo) / 2
        if _boxes:
            _boxes.update(mid=mid, half=half)
    from .viewmath import projection
    P = projection(region, rv3d)

    def most(h):                                    # the largest value of the plane h over each box
        return mid @ h[:3] + half @ np.abs(h[:3]) + h[3]
    behind = (-most(-P[3]) <= 1e-9) & (most(P[3]) >= 0.0)        # partly: nothing is drawn of what is wholly behind
    inside = np.ones(len(mid), bool)
    for row, size, at in ((P[0], region.width, m[0]), (P[1], region.height, m[1])):
        low, high = (2.0 * (at + r) / size - 1.0 for r in (-radius, radius))
        inside &= (most(row - low * P[3]) >= 0.0) & (most(high * P[3] - row) >= 0.0)
    return _at(objects, len(C), np.nonzero(behind | inside)[0])


_warm = {"names": set(), "all": False, "scheduled": False}


def schedule_warm(names=None):
    """Fill the border cache in the background (40 ms slices) for the surfaces `names`, or all visible surfaces
    (after a file load, an import): the first click after them then finds every border ready."""
    if names is None:
        _warm["all"] = True
    else:
        _warm["names"].update(names)
    if not _warm["scheduled"] and (_warm["all"] or _warm["names"]):
        _warm["scheduled"] = True
        bpy.app.timers.register(_warm_step, first_interval=0.5)


def reset_warm():
    """A file was loaded: its timers are gone (load_post)."""
    _warm["names"].clear()
    _warm["scheduled"] = False
    schedule_warm(None)


DRAGS = ("TRANSFORM_OT_", "VIEW3D_OT_rotate", "VIEW3D_OT_move", "VIEW3D_OT_zoom", "VIEW3D_OT_dolly", "SURFCORE_OT_mouse", "SURFCORE_OT_view_")


def _dragging():
    """Is something moved, or the view turned, by the mouse just now?"""
    wm = bpy.context.window_manager
    return any(op.bl_idname.startswith(DRAGS) for w in (wm.windows if wm else ()) for op in w.modal_operators)


def _warm_step():
    import time
    from . import display_child, is_surface
    from .nametable import object_named, objects_by_name
    t0 = time.perf_counter()
    if _dragging():                          # (each step held a mouse move up by 45 ms; a pick reads what is missing itself)
        return 0.25
    try:
        if _warm["all"]:
            _warm["all"] = False
            vl = bpy.context.view_layer
            if vl is not None:
                _warm["names"].update(o.name for o in vl.objects if o is not None and is_surface(o))
        with objects_by_name():
            while _warm["names"] and time.perf_counter() - t0 < 0.04:
                ob = object_named(_warm["names"].pop())
                if ob is None or not is_surface(ob) or not ob.visible_get():
                    continue
                disp = display_child(ob)
                if disp is not None and disp.type == 'MESH' and disp.visible_get():
                    _world_border(ob, disp)
    except Exception as e:                   # never let a background fill disturb the user's work
        print(f"surfcore: border cache fill stopped: {e!r}")
        _warm["names"].clear()
    if _warm["names"] or _warm["all"]:
        return 0.05
    _warm["scheduled"] = False
    return None


def places_of(objects):
    """{object: its place in the list}."""
    return dict(zip(objects, range(len(objects))))


def _border_hits(context, mouse, accept, radius, region, rv3d, close=None, order=None):
    """All surfaces' borders at once: one projection and one distance pass over every border segment (a click on
    a model of 20000 faces used to cost about a minute: one name search, one numpy pass per surface)."""
    from . import display_child, is_surface
    region = region or context.region
    rv3d = rv3d or context.region_data
    m = np.array(mouse, dtype=np.float64)
    obs, pts, segs, owner_of = [], [], [], []
    base = 0
    near = []
    for disp in _near_on_screen(context.view_layer.objects, region, rv3d, m, radius + 1.0) if close is None else close:
        ob = disp.parent if disp is not None and disp.type == 'MESH' and disp.get("sc_display") else None
        if ob is not None and is_surface(ob) and disp.visible_get():
            near.append((ob, disp))
    if not near:
        return []
    if order is None:
        order = places_of(context.visible_objects)
    near = sorted(((order[ob], ob, disp) for ob, disp in near if ob in order),
                  key=lambda t: t[0])
    for _i, ob, disp in near:
        if not accept(ob) or display_child(ob) != disp:
            continue
        co, pairs = _world_border(ob, disp)
        if not len(pairs):
            continue
        pts.append(co)
        segs.append(pairs + base)
        owner_of.append(np.full(len(pairs), len(obs), np.int32))
        obs.append(ob)
        base += len(co)
    if not obs:
        return []
    P = np.concatenate(pts)
    S = np.concatenate(segs)
    own = np.concatenate(owner_of)
    a, b, at = segments_on_screen(region, rv3d, P[S[:, 0]], P[S[:, 1]])
    # quick reject: segments whose screen box is farther than `radius` from the mouse
    near = ~((np.minimum(a, b) > m + radius).any(1) | (np.maximum(a, b) < m - radius).any(1))
    idx = np.nonzero(near)[0]
    if not len(idx):
        return []
    a, b = a[idx], b[idx]
    ab = b - a
    L = (ab * ab).sum(1)
    t = np.clip(np.where(L > 0, ((m - a) * ab).sum(1) / np.where(L > 0, L, 1.0), 0.0), 0.0, 1.0)
    d = np.linalg.norm(a + ab * t[:, None] - m, axis=1)
    d = np.where(np.isfinite(d), d, np.inf)
    out = {}
    for j in np.nonzero(d <= radius)[0]:
        k = int(own[idx[j]])
        if k not in out or d[j] < out[k][0]:
            out[k] = (float(d[j]), at(idx[j], t[j]))
    hits = [(dist, obs[k], Vector(p)) for k, (dist, p) in out.items()]
    hits.sort(key=lambda h: round(h[0], 6))         # an edge two surfaces share: the first in the scene, not rounding
    return hits


def choose_border(hits, front, front_at, origin, direction, see_through, hidden_radius):
    """The border hit a click picks, or None. `front` is the surface the click ray meets first (at `front_at`), if
    any: on a border it shares that surface wins; a border hidden behind it counts only within `hidden_radius`
    pixels unless the view is see-through (X-ray)."""
    if not hits:
        return None
    own = next((h for h in hits if front is not None and h[1] == front), None)
    if own is not None and own[0] <= hits[0][0] + 2.0:
        return own
    o, d = Vector(origin), Vector(direction).normalized()
    wall = (Vector(front_at) - o).dot(d) if front_at is not None else None
    # a border on the front surface (a shared edge) is not behind it: 0.1 mm (an absolute tolerance; the ray origin
    # of an orthographic view lies far away, so a relative one would hide nothing)
    from .units import mm_per_unit
    tol = 0.1 / mm_per_unit(bpy.context.scene)
    for h in hits:
        behind = wall is not None and not see_through and (h[2] - o).dot(d) > wall + tol
        if not behind or h[0] <= hidden_radius:
            return h
    return None


# --------------------------------------------------------------------------- ray casts that see wireframe surfaces

_bvh_cache = {}             # mesh pointer -> (key, BVHTree)


def _bvh(me):
    from mathutils.bvhtree import BVHTree
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    key = (len(me.vertices), len(me.polygons), hash(co.tobytes()))
    c = _bvh_cache.get(me.as_pointer())
    if c is not None and c[0] == key:
        return c[1]
    polys = [tuple(p.vertices) for p in me.polygons]
    t = BVHTree.FromPolygons([tuple(v) for v in co.reshape(-1, 3)], polys)
    if len(_bvh_cache) > 256:
        _bvh_cache.clear()
    _bvh_cache[me.as_pointer()] = (key, t)
    return t


def ray_cast_display(disp, origin, direction):
    """(location, normal) where a world ray meets a display child's faces (its mesh data, also when it is drawn
    as its border), or None."""
    mw = disp.matrix_world
    mi = mw.inverted()
    o = mi @ Vector(origin)
    d = (mi.to_3x3() @ Vector(direction)).normalized()
    loc, nrm, _i, _dist = _bvh(disp.data).ray_cast(o, d)
    if loc is None:
        return None
    return mw @ loc, (mi.to_3x3().transposed() @ nrm).normalized()


def ray_cast(scene, depsgraph, origin, direction):
    """scene.ray_cast, which goes through the pictures of Layer Symmetry, Mirror Display and Wheel Instances: they are
    no geometry to pick or to put points on."""
    from .symmdisp import picture_hit
    o, d = Vector(origin), Vector(direction).normalized()
    for n in range(1000):
        res = scene.ray_cast(depsgraph, o, d)
        if not res[0]:
            return res
        picture, disp = picture_hit(res[4], res[5])
        if not picture:
            return res
        if n == 1:                              # many pictures one behind the other (a wheel): leave them all out
            cast = _cast_real(scene, depsgraph)
            if cast is not None:
                return cast(origin, direction)
        tol = 1e-6 * max(1.0, res[1].length)
        if disp is not None and disp.visible_get() and disp.type == 'MESH' and disp.data.polygons:
            # the original may lie in its own picture (a wheel's disc, a face across the symmetry plane)
            h = ray_cast_display(disp, o, d)
            if h is not None and (h[0] - o).length <= (res[1] - o).length + 4 * tol:
                return (True, h[0], h[1], 0, disp, disp.matrix_world.copy())
        o = res[1] + d * tol
    return (False, Vector(), Vector(), -1, None, Matrix.Identity(4))


def ray_caster(scene, depsgraph):
    """ray_cast(origin, direction) for many rays with nothing changed in between (a box full of them): with symmetry
    pictures shown, the real objects are gathered once."""
    from .symmdisp import any_shown
    cast = _cast_real(scene, depsgraph) if any_shown(scene) else None
    return cast or (lambda o, d: ray_cast(scene, depsgraph, o, d))


def solid_objects():
    """The visible meshes with faces and their bounding boxes' world corners (n, 8, 3), symmetry pictures left out. None
    when the scene shows instances or kinds of objects that only scene.ray_cast knows."""
    obs, boxes = [], []
    for ob in bpy.context.view_layer.objects:
        if ob is None or ob.get("sc_symm_of") or not ob.visible_get():
            continue
        if ob.type == 'MESH':
            if not ob.data.polygons and not ob.modifiers:
                continue
            M = np.array(ob.matrix_world, dtype=np.float64)
            obs.append(ob)
            boxes.append(np.array(ob.bound_box, dtype=np.float64) @ M[:3, :3].T + M[:3, 3])
        elif ob.type in {'SURFACE', 'FONT', 'META'} or (ob.type == 'CURVE' and (
                ob.data.dimensions == '2D' or ob.data.bevel_depth or ob.data.extrude or ob.data.bevel_object)):
            return None
        if ob.instance_type != 'NONE':
            return None
    return obs, np.array(boxes).reshape(-1, 8, 3)


def _cast_real(scene, depsgraph):
    """A ray cast on the visible objects' own faces only, no instances: every object whose bounding box the ray meets,
    nearest box first. None when solid_objects says so."""
    solid = solid_objects()
    if solid is None:
        return None
    obs, B = solid
    lo, hi = (B.min(axis=1), B.max(axis=1)) if len(B) else (np.zeros((0, 3)), np.zeros((0, 3)))
    pad = 1e-6 * np.maximum(1.0, np.abs(B).max(axis=(1, 2)) if len(B) else 0.0)
    lo, hi = lo - pad[:, None] if len(B) else lo, hi + pad[:, None] if len(B) else hi

    def cast(origin, direction):
        o, d = Vector(origin), Vector(direction).normalized()
        on, dn = np.array(o, dtype=np.float64), np.array(d, dtype=np.float64)
        dn = np.where(np.abs(dn) < 1e-12, 1e-12, dn)
        t0, t1 = (lo - on) / dn, (hi - on) / dn
        near = np.minimum(t0, t1).max(axis=1) if len(obs) else np.zeros(0)
        far = np.maximum(t0, t1).min(axis=1) if len(obs) else near
        idx = np.nonzero((near <= far) & (far >= 0.0))[0]
        best, res = None, (False, Vector(), Vector(), -1, None, Matrix.Identity(4))
        for i in idx[np.argsort(near[idx])]:
            if best is not None and near[i] > best:
                break
            ob = obs[i]
            mw = ob.matrix_world
            try:
                mi = mw.inverted()
            except ValueError:
                continue
            hit, loc, nrm, face = ob.ray_cast(mi @ o, mi.to_3x3() @ d, depsgraph=depsgraph)
            if not hit:
                continue
            loc = mw @ loc
            t = (loc - o).length
            if best is None or t < best:
                best = t
                res = (True, loc, (mi.to_3x3().transposed() @ nrm).normalized(), face, ob, mw.copy())
        return res
    return cast


def scene_ray_cast(context, depsgraph, origin, direction):
    """ray_cast, which also meets the surfaces drawn as their border (their evaluated mesh has no faces)."""
    res = ray_cast(context.scene, depsgraph, origin, direction)
    best = (res[1] - Vector(origin)).length if res[0] else None
    if not any(g.users for g in bpy.data.node_groups if g.name.startswith(GROUP) or "sc_version" in g):
        return res                                       # nothing is drawn as its border (the loop asks every object: 0.1 s at 44 000)
    for disp in context.visible_objects:
        if not disp.get("sc_display") or not has_border_modifier(disp):
            continue
        h = ray_cast_display(disp, origin, direction)
        if h is None:
            continue
        dist = (h[0] - Vector(origin)).length
        if best is None or dist < best:
            best = dist
            res = (True, h[0], h[1], 0, disp, disp.matrix_world.copy())
    return res


@bpy.app.handlers.persistent
def _on_load(_dummy=None):
    _pairs_cache.clear()
    _bvh_cache.clear()
    try:
        sync_all()
    except (AttributeError, RuntimeError):
        pass


def _later():
    _on_load()
    return None


def register():
    from .nametable import hook
    hook()
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_later, first_interval=0.5)


def unregister():
    from .nametable import unhook
    unhook()
    if bpy.app.timers.is_registered(_warm_step):
        bpy.app.timers.unregister(_warm_step)
    _warm["scheduled"] = False
    for h in [h for h in bpy.app.handlers.load_post if getattr(h, "__module__", "") == __name__
              and getattr(h, "__name__", "") == "_on_load"]:
        bpy.app.handlers.load_post.remove(h)
    if bpy.app.timers.is_registered(_later):
        bpy.app.timers.unregister(_later)
