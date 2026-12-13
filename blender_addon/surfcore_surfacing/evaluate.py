# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate, construction and mesh tools.

Evaluate (Alias Evaluate palette): Dynamic Section, Deviation (report), Deviation Map
(colours on the surface), Check Model.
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


class SURFCORE_OT_dynamic_section(bpy.types.Operator):
    """Dynamic Section: cut the picked surfaces with evenly spaced planes (the section curves are kept in 'Sections';
    only the parts on the trimmed surfaces)"""
    bl_idname = "surfcore.dynamic_section"
    bl_label = "Dynamic Section"
    bl_options = {'REGISTER', 'UNDO'}
    axis: EnumProperty(name="Axis", items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")], default="X")
    count: IntProperty(name="Sections", default=10, min=1, max=200)
    steps: IntProperty(name="Search grid", default=24, min=4, max=100)

    def execute(self, context):
        from .curves import new_curve_object, rebuild_display, write_curve
        from .surfedit import picked_surfaces, sworld
        ss = picked_surfaces(context)
        if not ss:
            self.report({'INFO'}, "Pick surfaces to section")
            return {'CANCELLED'}
        coll = bpy.data.collections.get("Sections")
        if coll is None:
            coll = bpy.data.collections.new("Sections")
            context.scene.collection.children.link(coll)
        for o in list(coll.objects):
            bpy.data.objects.remove(o)
        k = "XYZ".index(self.axis)
        allp = np.vstack([np.array(sworld(o)[6]) for o in ss])
        lo, hi = allp.min(axis=0), allp.max(axis=0)
        n = 0
        sc = _sc()
        from .diagnose import face_of
        faces = {o.name: face_of(o) for o in ss}
        for c in range(self.count):
            val = lo[k] + (hi[k] - lo[k]) * (c + 0.5) / self.count
            plane = _big_plane(k, val, lo, hi)
            for o in ss:
                S, loops = faces[o.name]
                for pts in (r for ch in sc.intersect_surfaces(S, plane, self.steps) for r in clip_chain(S, loops, ch)):
                    pts = _distinct(pts)
                    if len(pts) < 2:
                        continue
                    crv = sc.curve_from_cvs([tuple(p) for p in pts], 1, "chord")
                    ob = new_curve_object(context, f"section {self.axis}{c}", "SECTION", pts[0])
                    for col in list(ob.users_collection):
                        col.objects.unlink(ob)
                    coll.objects.link(ob)
                    from . import to_local
                    write_curve(ob, (crv[0], crv[1], to_local(ob, crv[2]), None), controls=False)
                    disp = rebuild_display(ob)
                    for col in list(disp.users_collection):
                        col.objects.unlink(disp)
                    coll.objects.link(disp)
                    ob.hide_select = True
                    n += 1
        self.report({'INFO'}, f"Dynamic section: {n} section curves")
        return {'FINISHED'}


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


class SURFCORE_OT_deviation_map(bpy.types.Operator):
    """Deviation Map: colour the first picked surface by its distance to the second, trimmed (green within tolerance, red above)"""
    bl_idname = "surfcore.deviation_map"
    bl_label = "Deviation Map"
    bl_options = {'REGISTER', 'UNDO'}
    tolerance: FloatProperty(name="Tolerance", default=0.001, min=0.0, unit='LENGTH')

    def execute(self, context):
        from . import display_child, is_surface
        from .surftools import _pick_order
        order = {n: i for i, n in enumerate(_pick_order)}
        obs = sorted([o for o in context.selected_objects if is_surface(o)], key=lambda o: order.get(o.name, -1))
        if len(obs) != 2:
            self.report({'INFO'}, "Pick the surface to colour, then the reference surface")
            return {'CANCELLED'}
        disp = display_child(obs[0])
        if disp is None:
            return {'CANCELLED'}
        me = disp.data
        M = np.array(disp.matrix_world)
        co = np.array([tuple(v.co) for v in me.vertices])
        world = co @ M[:3, :3].T + M[:3, 3]
        d = _distances(world, obs[1])
        attr = me.color_attributes.get("deviation") or me.color_attributes.new("deviation", 'FLOAT_COLOR', 'POINT')
        tol = self.tolerance or 1e-12
        f = np.clip(d / (3 * tol), 0, 1)
        cols = np.stack([np.where(d <= tol, 0.1, 0.4 + 0.6 * f), np.where(d <= tol, 0.8, 0.8 * (1 - f)),
                         np.full_like(d, 0.1), np.ones_like(d)], axis=1)
        attr.data.foreach_set("color", cols.reshape(-1).tolist())
        me.color_attributes.active_color = attr
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        sp.shading.color_type = 'VERTEX'
        self.report({'INFO'}, f"Deviation map: max {d.max():.4g}, {int((d > tol).sum())} of {len(d)} points above tolerance")
        return {'FINISHED'}


class SURFCORE_OT_check_model(bpy.types.Operator):
    """Check Model: list surfaces with problems (degenerate edges, high degree, tiny size, gaps to neighbours)"""
    bl_idname = "surfcore.check_model"
    bl_label = "Check Model"
    bl_options = {'REGISTER', 'UNDO'}
    gap: FloatProperty(name="Gap tolerance", default=0.001, min=0.0, unit='LENGTH')

    def execute(self, context):
        from . import is_surface
        from .surfedit import current_loops, sworld
        obs = [o for o in (context.selected_objects or context.scene.objects) if is_surface(o)]
        if not obs:
            obs = [o for o in context.scene.objects if is_surface(o)]
        lines = []
        faces = []
        for o in obs:
            s = sworld(o)
            H = np.array(s[6]).reshape(s[4], s[5], 3)
            size = float(np.linalg.norm(np.ptp(H.reshape(-1, 3), axis=0)))
            if s[0] > 9 or s[1] > 9:
                lines.append(f"{o.name}: degree {s[0]} x {s[1]} (above 9, many systems refuse it)")
            if size < 10 * self.gap:
                lines.append(f"{o.name}: tiny surface ({size:.3g})")
            for name, row in (("U start", H[0]), ("U end", H[-1]), ("V start", H[:, 0]), ("V end", H[:, -1])):
                if np.linalg.norm(np.ptp(row, axis=0)) < self.gap:
                    lines.append(f"{o.name}: degenerate edge at {name}")
            faces.append((s, current_loops(o)))
        if len(faces) > 1:
            for a, b, gap, ang, length in _sc().face_contacts(faces, max(self.gap * 20, 1e-6)):
                if gap > self.gap:
                    lines.append(f"{obs[a].name} / {obs[b].name}: gap {gap:.3g}")
                if ang > 1.0:
                    lines.append(f"{obs[a].name} / {obs[b].name}: tangent break {ang:.2f} deg")
        txt = bpy.data.texts.get("Surfcore Check Model") or bpy.data.texts.new("Surfcore Check Model")
        txt.clear()
        txt.write(f"Check Model: {len(obs)} surfaces, {len(lines)} findings\n\n" + "\n".join(lines) + "\n")
        self.report({'WARNING' if lines else 'INFO'},
                    f"Check Model: {len(lines)} findings (text 'Surfcore Check Model')" if lines else "Check Model: no problems found")
        return {'FINISHED'}


# --------------------------------------------------------------------------- construction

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


GRID_PRESETS = [("1", "1 mm", ""), ("5", "5 mm", ""), ("10", "10 mm", ""), ("25", "25 mm", ""), ("50", "50 mm", ""),
                ("100", "100 mm", ""), ("250", "250 mm", ""), ("1000", "1000 mm", "")]


class SURFCORE_OT_grid_preset(bpy.types.Operator):
    """Grid Preset: the grid spacing for grid snapping (Alt) and the viewport grid"""
    bl_idname = "surfcore.grid_preset"
    bl_label = "Grid Preset"
    bl_options = {'REGISTER', 'UNDO'}
    size: EnumProperty(name="Grid Spacing", items=GRID_PRESETS, default="10")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_popup(self, event)

    def execute(self, context):
        from .units import mm_per_unit
        units = float(self.size) / mm_per_unit(context.scene)        # scene units
        context.scene.surfcore_curve.grid_spacing = units
        for win in context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    for sp in area.spaces:
                        if sp.type == 'VIEW_3D':
                            sp.overlay.grid_scale = units
                    area.tag_redraw()
        self.report({'INFO'}, f"Grid: {self.size} mm")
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


CLASSES = (SURFCORE_OT_dynamic_section, SURFCORE_OT_deviation, SURFCORE_OT_deviation_map, SURFCORE_OT_check_model,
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
