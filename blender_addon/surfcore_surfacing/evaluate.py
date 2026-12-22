# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate, construction and mesh tools.

Evaluate (Alias Evaluate palette): Deviation (report); Dynamic Section, Check Model and Deviation Map
have their own modules (dynsection.py, checkmodel.py, devmap.py).
Construction: construction point, vector and plane objects; Set Construction Plane (the
curve tools then place points on it in perspective views).
Mesh (last priority, prototypes on Blender's own mesh tools): Mesh Trim (cut a mesh with a
surface) and Mesh Merge (join meshes and weld the seam).
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

CPLANE_KEY = "sc_cplane"      # scene: construction plane as a 4x4 matrix (row-major, 16 floats)


def _sc():
    from . import sc
    return sc


# --------------------------------------------------------------------------- evaluate

def _big_plane(axis, value, lo, hi):
    """A Bezier plane perpendicular to an axis, covering the box lo..hi."""
    pad = (hi - lo) * 0.1 + 1e-6
    lo, hi = lo - pad, hi + pad
    i, j = [(1, 2), (0, 2), (0, 1)][axis]
    pts = []
    for a in (lo[i], hi[i]):
        for b in (lo[j], hi[j]):
            p = [0.0, 0.0, 0.0]
            p[axis], p[i], p[j] = value, a, b
            pts.append(tuple(map(float, p)))
    return _sc().bezier_surface(2, 2, pts)


def clip_chain(S, loops, ch):
    """The parts of a section chain [(point, uv on S, ...)] inside the trim loops of S (empty: untrimmed),
    each run's ends moved onto the trim boundary (bisection in uv, then evaluated on S)."""
    if not loops:
        return [[tuple(p) for p, *_r in ch]]
    from .diagnose import inside
    uv = np.array([tuple(c[1]) for c in ch], dtype=float)
    flags = inside(loops, uv)
    sc = _sc()

    def edge(a, b):                          # a inside, b outside (uv)
        a, b = np.array(a, dtype=float), np.array(b, dtype=float)
        for _ in range(40):
            m = 0.5 * (a + b)
            if inside(loops, m[None])[0]:
                a = m
            else:
                b = m
        return tuple(sc.surface_eval(S, [tuple(map(float, a))])[0][0])
    runs, cur = [], None
    for i, fl in enumerate(flags):
        if fl:
            if cur is None:
                cur = [edge(uv[i], uv[i - 1])] if i > 0 else []
            cur.append(tuple(ch[i][0]))
        elif cur is not None:
            cur.append(edge(uv[i - 1], uv[i]))
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def _distinct(pts):
    """The points without consecutive repeats: a chain clipped at a trim edge can end on a point it already has
    (a chord-length fit rejects a zero-length step)."""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    if len(P) < 2:
        return [tuple(p) for p in P]
    tol = 1e-9 * max(float(np.ptp(P, axis=0).max()), 1e-300)
    keep = [0]
    for i in range(1, len(P)):
        if np.linalg.norm(P[i] - P[keep[-1]]) > tol:
            keep.append(i)
    return [tuple(P[i]) for i in keep]


def _samples(ob, n=30):
    """World sample points of a curve or surface object."""
    from . import is_surface
    from .curveedit import world
    from .curves import is_sc_curve
    sc = _sc()
    if is_surface(ob):                        # grid points inside the trim
        from .diagnose import face_of, inside
        from .surfedit import domain
        s, loops = face_of(ob)
        (u0, u1), (v0, v1) = domain(s)
        uvs = np.array([(u0 + (u1 - u0) * i / (n - 1), v0 + (v1 - v0) * j / (n - 1)) for i in range(n) for j in range(n)])
        uvs = uvs[inside(loops, uvs)]
        if not len(uvs):
            return None
        return np.array(sc.surface_eval(s, [tuple(map(float, q)) for q in uvs])[0])
    if is_sc_curve(ob):
        return np.array(sc.curve_polyline(world(ob), n))
    return None


def _distances(points, ref):
    from . import is_surface
    from .curveedit import world
    sc = _sc()
    out = []
    if is_surface(ref):                       # closest point on the trimmed face
        from .diagnose import face_of
        S, loops = face_of(ref)
        return np.array([r[3] for r in sc.face_closest_many(S, loops, [tuple(map(float, p)) for p in points])])
    C = world(ref)
    for p in points:
        _u, q = sc.curve_closest(C, tuple(p))
        out.append(float(np.linalg.norm(np.array(q) - p)))
    return np.array(out)


class SURFCORE_OT_deviation(bpy.types.Operator):
    """Deviation: distance from the first picked curve/surface to the second (max, mean)"""
    bl_idname = "surfcore.deviation"
    bl_label = "Deviation"
    bl_options = {'REGISTER'}

    def execute(self, context):
        from .surftools import _pick_order
        order = {n: i for i, n in enumerate(_pick_order)}
        obs = sorted([o for o in context.selected_objects if not o.get("sc_display")], key=lambda o: order.get(o.name, -1))
        if len(obs) != 2:
            self.report({'INFO'}, "Pick two objects (curves or surfaces)")
            return {'CANCELLED'}
        pts = _samples(obs[0])
        if pts is None:
            self.report({'INFO'}, "The first object must be a Surfcore curve or surface")
            return {'CANCELLED'}
        d = _distances(pts, obs[1])
        k = int(np.argmax(d))
        context.scene.cursor.location = tuple(pts[k])
        self.report({'INFO'}, f"Deviation {obs[0].name} -> {obs[1].name}: max {d.max():.4g} (cursor placed there), "
                    f"mean {d.mean():.4g}")
        return {'FINISHED'}


class SURFCORE_OT_construction(bpy.types.Operator):
    """Construction objects: point, vector, plane (at the 3D cursor, facing the view)"""
    bl_idname = "surfcore.construction"
    bl_label = "Construction Object"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Kind", items=[("POINT", "Point", ""), ("VECTOR", "Vector", ""), ("PLANE", "Plane", "")],
                       default="POINT")
    size: FloatProperty(name="Size", default=0.2, min=1e-6, unit='LENGTH')

    def execute(self, context):
        ob = bpy.data.objects.new(f"construction {self.kind.lower()}", None)
        ob.empty_display_type = {"POINT": 'SPHERE', "VECTOR": 'SINGLE_ARROW', "PLANE": 'CUBE'}[self.kind]
        ob.empty_display_size = self.size if self.kind != "POINT" else self.size * 0.1
        rv3d = context.region_data
        M = context.scene.cursor.matrix.copy()
        if rv3d is not None and self.kind != "POINT":
            M = rv3d.view_rotation.to_matrix().to_4x4()
            M.translation = context.scene.cursor.location
        ob.matrix_world = M
        if self.kind == "PLANE":
            ob.scale = (1.0, 1.0, 0.001)
        ob["sc_construction"] = self.kind
        if self.kind == "VECTOR":
            from .vecman import set_length
            set_length(ob, self.size)                   # the true length (the display size is kept within 0.0001 .. 1000)
        context.collection.objects.link(ob)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        return {'FINISHED'}


class SURFCORE_OT_set_cplane(bpy.types.Operator):
    """Set Construction Plane: the picked construction plane (or none = back to the ground plane)"""
    bl_idname = "surfcore.set_cplane"
    bl_label = "Set Construction Plane"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ob = context.active_object
        if ob is not None and ob.get("sc_construction") == "PLANE" and ob.select_get():
            M = ob.matrix_world.normalized()
            context.scene[CPLANE_KEY] = [x for row in M for x in row]
            self.report({'INFO'}, f"Construction plane: {ob.name}")
        else:
            if CPLANE_KEY in context.scene:
                del context.scene[CPLANE_KEY]
            self.report({'INFO'}, "Construction plane: ground (world XY)")
        return {'FINISHED'}


CPLANE_SAVED = "sc_cplane_saved"


class SURFCORE_OT_toggle_cplane(bpy.types.Operator):
    """Toggle Construction Plane: switch between the set construction plane and the ground plane (world XY)"""
    bl_idname = "surfcore.toggle_cplane"
    bl_label = "Toggle Construction Plane"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sc_ = context.scene
        if CPLANE_KEY in sc_:
            sc_[CPLANE_SAVED] = list(sc_[CPLANE_KEY])
            del sc_[CPLANE_KEY]
            self.report({'INFO'}, "Construction plane: ground (world XY); toggle again for the set plane")
        elif CPLANE_SAVED in sc_:
            sc_[CPLANE_KEY] = list(sc_[CPLANE_SAVED])
            self.report({'INFO'}, "Construction plane: the set plane again")
        else:
            self.report({'INFO'}, "No construction plane is set (Construction > Set Construction Plane)")
            return {'CANCELLED'}
        return {'FINISHED'}


class SURFCORE_OT_grid_preset(bpy.types.Operator):
    """Grid Preset (Alias): the grid's spacing and subdivisions; grid snapping (Alt) uses the subdivisions too.
    Options and defaults as Alias 2027.1's Preset Grid Options (alias_check/CONSTRUCTION_2027.md)"""
    bl_idname = "surfcore.grid_preset"
    bl_label = "Grid Preset"
    bl_options = {'REGISTER', 'UNDO'}
    windows: EnumProperty(name="Windows", default="ALL",
                          items=[("ALL", "All", "The grid of every 3D view"),
                                 ("CURRENT", "Current", "Only the grid shown in this 3D view (snapping is the same "
                                                        "everywhere)")])
    spacing: FloatProperty(name="Grid Spacing", default=0.1, min=1e-6, unit='LENGTH',
                           description="Distance between the main grid lines")
    subdivisions: IntProperty(name="Subdivisions", default=1, min=1, max=100,
                              description="Each grid square is divided this many times; Alt snaps to these points too")
    extent: FloatProperty(name="Perspective Grid Extent", default=3.2, min=1e-6, unit='LENGTH',
                          description="Size of the grid in perspective views (Blender's own floor grid has no end "
                                      "unless its floor is drawn with lines)")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_popup(self, event)

    def execute(self, context):
        from .units import mm_per_unit
        step = self.spacing / self.subdivisions
        context.scene.surfcore_curve.grid_spacing = step
        for win in context.window_manager.windows:
            for area in win.screen.areas:
                if area.type != 'VIEW_3D' or (self.windows == "CURRENT" and area != context.area):
                    continue
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':                    # Blender shows these only without a unit system
                        sp.overlay.grid_scale = self.spacing
                        sp.overlay.grid_subdivisions = self.subdivisions
                        sp.overlay.grid_lines = max(1, min(1024, round(self.extent / self.spacing)))
                area.tag_redraw()
        mm = mm_per_unit(context.scene)
        self.report({'INFO'}, f"Grid: {self.spacing * mm:g} mm, snapping every {step * mm:g} mm")
        return {'FINISHED'}


def cplane(scene):
    """(origin, normal) of the construction plane, or None for the default."""
    m = scene.get(CPLANE_KEY)
    if not m:
        return None
    M = np.array(list(m)).reshape(4, 4)
    return M[:3, 3], M[:3, 2] / (np.linalg.norm(M[:3, 2]) or 1.0)


# --------------------------------------------------------------------------- mesh (last priority)

class SURFCORE_OT_mesh_trim(bpy.types.Operator):
    """Mesh Trim: remove the part of the picked mesh(es) behind a picked surface (prototype: whole faces)"""
    bl_idname = "surfcore.mesh_trim"
    bl_label = "Mesh Trim"
    bl_options = {'REGISTER', 'UNDO'}
    flip: BoolProperty(name="Keep the other side", default=False)

    def execute(self, context):
        import bmesh
        from . import display_child, is_surface
        meshes = [o for o in context.selected_objects if o.type == 'MESH' and not is_surface(o) and not o.get("sc_display")
                  and "sc_curve" not in o]
        surfs = [o for o in context.selected_objects if is_surface(o)]
        if not meshes or not surfs:
            self.report({'INFO'}, "Pick the mesh(es) and one surface")
            return {'CANCELLED'}
        sc = _sc()
        from .surfedit import sworld
        S = sworld(surfs[0])
        for m in meshes:
            bm = bmesh.new()
            bm.from_mesh(m.data)
            Mw = m.matrix_world
            Mi = Mw.inverted()
            # bisect with the surface's triangles' plane is not enough for curved cutters: classify
            # vertices by the side of the surface and split the faces that straddle it
            side = {}
            for v in bm.verts:
                p = Mw @ v.co
                u, w, _d = sc.surface_closest(S, tuple(p))
                q, n = sc.surface_eval(S, [(u, w)])
                s = float(np.dot(np.array(p) - np.array(q[0]), np.array(n[0])))
                side[v.index] = (s < 0) != self.flip
            drop = [v for v in bm.verts if side[v.index]]
            bmesh.ops.delete(bm, geom=drop, context='VERTS')
            bm.to_mesh(m.data)
            bm.free()
            m.data.update()
        self.report({'INFO'}, f"Mesh trim: {len(meshes)} mesh(es) cut by {surfs[0].name}")
        return {'FINISHED'}


class SURFCORE_OT_mesh_merge(bpy.types.Operator):
    """Mesh Merge (Alias): combine the picked meshes into one mesh; the normals are kept (no vertices are welded:
    Mesh Weld Vertices does that)"""
    bl_idname = "surfcore.mesh_merge"
    bl_label = "Mesh Merge"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        meshes = [o for o in context.selected_objects if o.type == 'MESH' and not o.get("sc_display")
                  and "sc_surface" not in o and "sc_curve" not in o]
        if len(meshes) < 2:
            self.report({'INFO'}, "Pick two or more meshes")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(o in meshes)
        context.view_layer.objects.active = meshes[0]
        n = len(meshes)
        bpy.ops.object.join()
        ob = context.view_layer.objects.active
        ob.select_set(False)                    # Alias 2027.1: nothing is picked afterwards
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Mesh Merge: {n} meshes in {ob.name}")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_deviation,
           SURFCORE_OT_construction, SURFCORE_OT_set_cplane, SURFCORE_OT_toggle_cplane, SURFCORE_OT_grid_preset,
           SURFCORE_OT_mesh_trim, SURFCORE_OT_mesh_merge)


def draw_buttons(layout, which):
    grid = layout.grid_flow(columns=2, align=True)
    if which == "EVALUATE":
        for op, label in (("surfcore.dynamic_section", "Section"), ("surfcore.deviation", "Deviation"),
                          ("surfcore.deviation_map", "Deviation Map"), ("surfcore.check_model", "Check Model")):
            grid.operator(op, text=label)
    elif which == "CONSTRUCTION":
        for k in ("POINT", "VECTOR", "PLANE"):
            grid.operator("surfcore.construction", text=k.title()).kind = k
        grid.operator("surfcore.set_cplane", text="Set Plane")
    else:
        grid.operator("surfcore.mesh_trim", text="Mesh Trim")
        grid.operator("surfcore.mesh_merge", text="Mesh Merge")


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
