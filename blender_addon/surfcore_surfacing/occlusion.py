# SPDX-License-Identifier: GPL-3.0-or-later
"""Visualization > Ambient Occlusion (Alias 2027): Compute, Delete; what Diagnostic Shade > Clay w/ AO shows.

Alias 2027.1 (2026-12-17, alias_check/CLAY_2027.md): Compute stores one value per surface point, the open share of the
directions over its half sphere: every direction counts the same (not weighted by its angle), other objects and the object
itself take directions away at any distance. Measured beside an inside corner of two 200 mm plates; computed the same way the
values are 0.004 above Alias'.

Here the values stand in the point attribute "sc_ao" of the display mesh (or of the mesh itself). A surface with occlusion
(key "sc_occlusion") is shown with points inside its flat parts too, where the value changes. The side that counts is that of
the visual normal, as in Alias, whose tool asks to turn the normals first. Not compared: what Alias keeps when a surface is
changed afterwards (here the values stay until Compute runs again, or go when the display gets other points)."""
import bpy
import numpy as np

from .nametable import objects_by_name

KEY = "sc_occlusion"
ATTR = "sc_ao"
DIRECTIONS = 256


@objects_by_name()
def canvases(scene):
    """The mesh objects that can show occlusion: the surfaces' displays and plain meshes."""
    from . import display_child, is_surface
    from .devmap import plain_mesh
    out = []
    for o in scene.objects:
        if is_surface(o):
            d = display_child(o)
            if d is not None and d.type == 'MESH':
                out.append(d)
        elif plain_mesh(o):
            out.append(o)
    return out


def values(me):
    """The open shares of a mesh's points, or None."""
    a = me.attributes.get(ATTR)
    if a is None or a.domain != 'POINT' or a.data_type != 'FLOAT' or len(a.data) != len(me.vertices):
        return None
    v = np.empty(len(me.vertices), np.float32)
    a.data.foreach_get("value", v)
    return v.astype(float)


def computed(scene):
    return any(ATTR in o.data.attributes for o in canvases(scene))


def _world(me, M):
    """(points, triangles, unit normals per point: the display's own) in world space."""
    co = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", co)
    me.calc_loop_triangles()
    t = np.empty(3 * len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("vertices", t)
    ln = np.empty(3 * len(me.loops), np.float32)
    me.corner_normals.foreach_get("vector", ln)
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    N = np.zeros((len(me.vertices), 3))
    np.add.at(N, lv, ln.reshape(-1, 3))
    A = M[:3, :3]
    if abs(np.linalg.det(A)) > 1e-300:
        N = N @ np.linalg.inv(A)                     # (normals turn with the inverse transposed)
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
    return co.reshape(-1, 3) @ A.T + M[:3, 3], t.reshape(-1, 3), N


def _inside_border(P, T):
    """The points; those on a border moved a little into one of their triangles (in the corner of two surfaces the other one
    passes through them)."""
    at = P.copy()
    if not len(T):
        return at
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1).astype(np.int64)
    key, n = np.unique(E[:, 0] * len(P) + E[:, 1], return_counts=True)
    rim = key[n == 1]
    border = np.zeros(len(P), bool)
    border[rim // len(P)] = border[rim % len(P)] = True
    C = P[T].mean(axis=1)
    mean, count = np.zeros_like(P), np.zeros(len(P))
    for k in range(3):
        np.add.at(mean, T[:, k], C)
        np.add.at(count, T[:, k], 1)
    mean = mean / np.maximum(count, 1)[:, None] - P
    best = np.full(len(P), -np.inf)
    for k in range(3):
        v = T[:, k]
        d = C - P[v]
        s = np.einsum("ij,ij->i", d, mean[v]) / np.maximum(np.linalg.norm(d, axis=1), 1e-300)
        order = np.argsort(s, kind="stable")          # (the last one written is the best)
        o = order[border[v[order]]]
        better = s[o] > best[v[o]]
        o = o[better]
        at[v[o]] = P[v[o]] + 0.02 * d[o]
        best[v[o]] = s[o]
    return at


def compute(context, obs):
    """Occlusion of the surfaces and meshes `obs` among everything visible. Returns the number of points."""
    from . import display_child, is_surface, rebuild_display, sc
    scene = context.scene
    for o in obs:
        if is_surface(o):
            o[KEY] = 1
            rebuild_display(o)
    context.view_layer.update()
    dg = context.evaluated_depsgraph_get()
    pts, tris, n = [], [], 0
    for o in canvases(scene):
        if not o.visible_get() or (o.get("sc_display") and o.parent is not None and not o.parent.visible_get()):
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        try:
            if me is not None and len(me.polygons):
                P, T, _n = _world(me, np.array(ev.matrix_world))
                pts.append(P)
                tris.append(T + n)
                n += len(P)
        finally:
            ev.to_mesh_clear()
    if not n:
        return 0
    P, T = np.concatenate(pts), np.concatenate(tris)
    lo, hi = P.min(axis=0), P.max(axis=0)
    o0 = (lo + hi) / 2
    size = float(np.linalg.norm(hi - lo))
    meshes, ats, normals = [], [], []
    for me, M in {c.data: np.array(c.matrix_world) for c in (display_child(o) if is_surface(o) else o for o in obs)
                  if c is not None and c.type == 'MESH' and len(c.data.polygons)}.items():
        V, t, N = _world(me, M)
        meshes.append(me)
        ats.append(_inside_border(V, t) - o0)
        normals.append(N)
    if not meshes:
        return 0
    # (all points in one call: the search tree over the scene is made once)
    got = np.frombuffer(sc.open_share((P - o0).astype("<f8").tobytes(), T.astype("<u4").tobytes(),
                                      np.concatenate(ats).astype("<f8").tobytes(), np.concatenate(normals).astype("<f8").tobytes(),
                                      DIRECTIONS, 1e-5 * size), "<f8").astype(np.float32)
    n = 0
    for me in meshes:
        a = me.attributes.get(ATTR)
        if a is not None and (a.domain != 'POINT' or a.data_type != 'FLOAT'):
            me.attributes.remove(a)
            a = None
        if a is None:
            a = me.attributes.new(ATTR, 'FLOAT', 'POINT')
        a.data.foreach_set("value", got[n:n + len(me.vertices)])
        n += len(me.vertices)
        me.update()
    return n


def delete(obs):
    """Occlusion taken away again. Returns the number of objects that had some."""
    from . import display_child, is_surface, rebuild_display
    n = 0
    for o in obs:
        c = display_child(o) if is_surface(o) else o
        had = KEY in o
        if c is not None and c.type == 'MESH' and ATTR in c.data.attributes:
            c.data.attributes.remove(c.data.attributes[ATTR])
            had = True
        if KEY in o:
            del o[KEY]
            rebuild_display(o)
        n += had
    return n


def _targets(context, names):
    """The surfaces and meshes named, else the picked ones, else all visible ones."""
    from . import is_surface
    from .devmap import plain_mesh
    ok = [o for o in context.scene.objects if (is_surface(o) or plain_mesh(o)) and o.visible_get() and o.library is None]
    if names:
        return [o for o in ok if o.name in names]
    over = {c.parent for c in context.view_layer.objects.selected}          # (o.children walks through the whole file for each surface)
    picked = [o for o in ok if o.select_get() or (is_surface(o) and o in over)]
    return picked or ok


def _show(scene):
    from . import clayshade
    if scene.surfcore_clay:
        clayshade._apply_views(scene)


class _Occlusion:
    bl_options = {'REGISTER', 'UNDO'}
    targets: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def _obs(self, context):
        obs = _targets(context, set(self.targets.split("\n")) if self.targets else None)
        self.targets = "\n".join(o.name for o in obs)
        return obs


class SURFCORE_OT_occlusion_compute(_Occlusion, bpy.types.Operator):
    """Compute the ambient occlusion of the picked surfaces and meshes (none picked: all visible ones) for Clay w/ AO.
    The side of the visual normal counts: turn it with Set Visual Surface Orientation first"""
    bl_idname = "surfcore.occlusion_compute"
    bl_label = "Compute Occlusion"

    def execute(self, context):
        context.view_layer.update()
        obs = self._obs(context)
        n = compute(context, obs) if obs else 0
        if not n:
            self.report({'INFO'}, "Compute Occlusion: no visible surface or mesh")
            return {'CANCELLED'}
        _show(context.scene)
        self.report({'INFO'}, f"Compute Occlusion: {len(obs)} object(s), {n} points")
        return {'FINISHED'}


class SURFCORE_OT_occlusion_delete(_Occlusion, bpy.types.Operator):
    """Delete the ambient occlusion of the picked surfaces and meshes (none picked: of all visible ones)"""
    bl_idname = "surfcore.occlusion_delete"
    bl_label = "Delete Occlusion"

    def execute(self, context):
        n = delete(self._obs(context))
        _show(context.scene)
        self.report({'INFO'}, f"Delete Occlusion: {n} object(s)")
        return {'FINISHED'} if n else {'CANCELLED'}


class SURFCORE_OT_occlusion_pick(bpy.types.Operator):
    """Pick the visible surfaces and meshes without ambient occlusion"""
    bl_idname = "surfcore.occlusion_pick"
    bl_label = "Pick Uncalculated"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import display_child, is_surface, remember_selection
        bpy.ops.object.select_all(action='DESELECT')
        n = 0
        with objects_by_name():
            for o in _targets(context, None):
                c = display_child(o) if is_surface(o) else o
                if c is not None and c.type == 'MESH' and ATTR not in c.data.attributes:
                    o.select_set(True)
                    context.view_layer.objects.active = o
                    n += 1
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Pick Uncalculated: {n} object(s)")
        return {'FINISHED'}


def draw(layout, scene):
    """Ambient Occlusion's buttons in Clay w/ AO's settings."""
    layout.operator("surfcore.occlusion_compute")
    row = layout.row(align=True)
    row.operator("surfcore.occlusion_delete")
    row.operator("surfcore.occlusion_pick")
    layout.prop(scene, "surfcore_clay_ao_only")


CLASSES = (SURFCORE_OT_occlusion_compute, SURFCORE_OT_occlusion_delete, SURFCORE_OT_occlusion_pick)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
