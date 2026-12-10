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
from mathutils import Vector

GROUP = "Surfcore Borders"
MOD = "Surfcore Borders"


# --------------------------------------------------------------------------- wireframe display

def _group():
    ng = bpy.data.node_groups.get(GROUP)
    if ng is not None and ng.bl_idname == 'GeometryNodeTree' and ng.get("sc_version") == 1 and len(ng.links) == 4:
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
    ng.links.new(dele.outputs[0], go.inputs[0])
    ng["sc_version"] = 1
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

_pairs_cache = {}           # mesh pointer -> (vertex count, edge count, loop count, used vertices, segment pairs)


def border_segments(me):
    """(used vertex indices, pairs into them) of the open edges of a display mesh (the surface's border)."""
    key = me.as_pointer()
    nv, ne, nl = len(me.vertices), len(me.edges), len(me.loops)
    c = _pairs_cache.get(key)
    if c is not None and c[:3] == (nv, ne, nl):
        return c[3], c[4]
    ev = np.empty(ne * 2, np.int32)
    me.edges.foreach_get("vertices", ev)
    li = np.empty(nl, np.int32)
    me.loops.foreach_get("edge_index", li)
    cnt = np.bincount(li, minlength=ne) if nl else np.zeros(ne, np.int64)
    pairs = ev.reshape(-1, 2)[cnt == 1] if nl else ev.reshape(-1, 2)
    used, inv = np.unique(pairs, return_inverse=True)
    out = (used, inv.reshape(-1, 2))
    if len(_pairs_cache) > 4096:
        _pairs_cache.clear()
    _pairs_cache[key] = (nv, ne, nl) + out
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


def border_hits(context, mouse, accept, radius, region=None, rv3d=None):
    """[(pixel distance, surface, world point)] of the surfaces whose border passes within `radius` pixels of
    the mouse, nearest first; `accept(surface)` filters them. Hidden behind other surfaces or not."""
    from . import display_child, is_surface
    region = region or context.region
    rv3d = rv3d or context.region_data
    m = np.array(mouse, dtype=np.float64)
    out = []
    for ob in context.visible_objects:
        if not is_surface(ob) or not accept(ob):
            continue
        disp = display_child(ob)
        if disp is None or not disp.visible_get() or disp.type != 'MESH':
            continue
        me = disp.data
        used, pairs = border_segments(me)
        if not len(pairs):
            continue
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)[used].astype(np.float64)
        mw = disp.matrix_world
        xy = _to_screen(region, rv3d, mw, co)
        if not np.isfinite(xy).any():
            continue                                   # all behind the viewer
        lo, hi = np.nanmin(xy, 0), np.nanmax(xy, 0)
        if (m < lo - radius).any() or (m > hi + radius).any():
            continue                                   # quick reject: the border's screen box is far away
        a, b = xy[pairs[:, 0]], xy[pairs[:, 1]]
        ab = b - a
        L = (ab * ab).sum(1)
        t = np.clip(np.where(L > 0, ((m - a) * ab).sum(1) / np.where(L > 0, L, 1.0), 0.0), 0.0, 1.0)
        d = np.linalg.norm(a + ab * t[:, None] - m, axis=1)
        d = np.where(np.isfinite(d), d, np.inf)
        k = int(np.argmin(d))
        if d[k] <= radius:
            p = co[pairs[k, 0]] * (1.0 - t[k]) + co[pairs[k, 1]] * t[k]
            out.append((float(d[k]), ob, mw @ Vector(p)))
    out.sort(key=lambda h: h[0])
    return out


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


def scene_ray_cast(context, depsgraph, origin, direction):
    """scene.ray_cast, which also meets the surfaces drawn as their border (their evaluated mesh has no faces)."""
    res = context.scene.ray_cast(depsgraph, origin, direction)
    best = (res[1] - Vector(origin)).length if res[0] else None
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
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_later, first_interval=0.5)


def unregister():
    for h in [h for h in bpy.app.handlers.load_post if getattr(h, "__module__", "") == __name__
              and getattr(h, "__name__", "") == "_on_load"]:
        bpy.app.handlers.load_post.remove(h)
    if bpy.app.timers.is_registered(_later):
        bpy.app.timers.unregister(_later)
