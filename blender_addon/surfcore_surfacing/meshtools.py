# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh palette (Alias, last priority): mostly Blender's own mesh functions with Alias' names and defaults.

    NURBS to Mesh        the picked surfaces' (trimmed) tessellation as one mesh, shared edges welded
    Mesh Subset          the faces selected in Edit Mode as a new mesh
    Mesh Project Curve   picked curves projected onto the picked mesh along the view: curves on the mesh
    Mesh Boundaries      the open borders of the picked meshes as curves
    Mesh Smooth          Laplacian smoothing (Alias: 4 iterations, borders fixed)
    Mesh Reduce          fewer triangles (Alias: to 75 %)
    Mesh Hole Fill       closes holes up to a number of border edges
    Mesh Repair          welds doubles, removes loose and degenerate parts, makes the normals consistent
    Mesh Offset          a copy moved along the vertex normals (Alias: 1 mm)
    Mesh Stitch          welds vertices closer than the tolerance (Alias: 0.05 mm)
    Reverse Mesh Orientation   flips the normals
    Mesh Intersect       curves where two meshes cross (triangle pairs from a BVH tree, segments chained)
"""
import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty


def _meshes(context):
    return [o for o in context.selected_objects if o.type == 'MESH' and not o.get("sc_display")
            and "sc_surface" not in o and "sc_curve" not in o]


def _mm(context, v):
    from .units import mm_per_unit
    return v * mm_per_unit(context.scene)


class _MeshOp:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def meshes(self, context):
        ms = _meshes(context)
        if not ms:
            self.report({'INFO'}, f"{self.bl_label}: pick one or more meshes")
        return ms


def _bm_apply(ob, fn):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    res = fn(bm)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return res


class SURFCORE_OT_nurbs_to_mesh(bpy.types.Operator):
    """NURBS to Mesh: the picked surfaces' tessellation (trimmed) as one mesh object, shared edges welded"""
    bl_idname = "surfcore.nurbs_to_mesh"
    bl_label = "NURBS to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    merge: BoolProperty(name="Merge Vertices", default=True, description="Weld shared edges (Alias default on)")
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=0.0, unit='LENGTH', precision=5,
                             description="Weld distance (Alias' tolerance 0.1 mm)")

    def execute(self, context):
        from . import display_child, is_surface
        surfs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        if not surfs:
            self.report({'INFO'}, "NURBS to Mesh: pick surfaces")
            return {'CANCELLED'}
        bm = bmesh.new()
        for o in surfs:
            d = display_child(o)
            if d is None:
                continue
            me = d.data.copy()
            me.transform(d.matrix_world)
            bm.from_mesh(me)
            bpy.data.meshes.remove(me)
        if self.merge:
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=self.tolerance)
        me = bpy.data.meshes.new("mesh")
        bm.to_mesh(me)
        nf = len(bm.faces)
        bm.free()
        ob = bpy.data.objects.new("mesh", me)
        for c in surfs[0].users_collection:
            c.objects.link(ob)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        self.report({'INFO'}, f"NURBS to Mesh: {len(surfs)} surface(s), {nf} faces")
        return {'FINISHED'}


class SURFCORE_OT_mesh_subset(_MeshOp, bpy.types.Operator):
    """Mesh Subset: the faces selected in Edit Mode as a new mesh object (the original stays)"""
    bl_idname = "surfcore.mesh_subset"
    bl_label = "Mesh Subset"

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and ob.mode == 'EDIT'

    def execute(self, context):
        ob = context.active_object
        bm = bmesh.from_edit_mesh(ob.data)
        faces = [f for f in bm.faces if f.select]
        if not faces:
            self.report({'INFO'}, "Mesh Subset: select faces in Edit Mode")
            return {'CANCELLED'}
        nb = bmesh.new()
        vmap = {}
        for f in faces:
            vs = []
            for v in f.verts:
                if v not in vmap:
                    vmap[v] = nb.verts.new(ob.matrix_world @ v.co)
                vs.append(vmap[v])
            nb.faces.new(vs)
        me = bpy.data.meshes.new(ob.name + " subset")
        nb.to_mesh(me)
        nb.free()
        bpy.ops.object.mode_set(mode='OBJECT')
        sub = bpy.data.objects.new(ob.name + " subset", me)
        for c in ob.users_collection:
            c.objects.link(sub)
        for o in context.selected_objects:
            o.select_set(False)
        sub.select_set(True)
        context.view_layer.objects.active = sub
        self.report({'INFO'}, f"Mesh Subset: {len(faces)} faces")
        return {'FINISHED'}


def _border_loops(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    border = {e for e in bm.edges if len(e.link_faces) == 1}
    loops = []
    while border:
        e = border.pop()
        loop = [e.verts[0], e.verts[1]]
        grew = True
        while grew:
            grew = False
            for e2 in list(loop[-1].link_edges):
                if e2 in border:
                    border.discard(e2)
                    loop.append(e2.other_vert(loop[-1]))
                    grew = True
                    break
        M = ob.matrix_world
        loops.append([tuple(M @ v.co) for v in loop])
    bm.free()
    return loops


class SURFCORE_OT_mesh_boundaries(_MeshOp, bpy.types.Operator):
    """Mesh Boundaries: the open borders of the picked meshes as curves (degree 1 through the border vertices)"""
    bl_idname = "surfcore.mesh_boundaries"
    bl_label = "Mesh Boundaries"
    smooth: BoolProperty(name="Smooth (degree 3)", default=False,
                         description="Fit a smooth curve through the border instead of a polyline")

    def execute(self, context):
        from . import sc
        from .curveedit import _select, new_curve
        made = []
        for ob in self.meshes(context) or []:
            for lp in _border_loops(ob):
                if len(lp) < 3:
                    continue
                if self.smooth and len(lp) >= 8:
                    crv = sc.curve_fit(lp, 3, max(2, min(64, len(lp) // 4)))
                else:
                    crv = sc.curve_from_cvs(lp, 1, "chord")
                made.append(new_curve(context, ob.name + " boundary", crv, ob))
        if not made:
            self.report({'INFO'}, "Mesh Boundaries: no open borders")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Mesh Boundaries: {len(made)} curve(s)")
        return {'FINISHED'}


class SURFCORE_OT_mesh_project_curve(bpy.types.Operator):
    """Mesh Project Curve: project the picked curves onto the picked mesh along the view direction"""
    bl_idname = "surfcore.mesh_project_curve"
    bl_label = "Mesh Project Curve"
    bl_options = {'REGISTER', 'UNDO'}
    samples: IntProperty(name="Samples per span", default=32, min=4, max=400)
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree
        from . import sc
        from .curveedit import _select, new_curve, picked_curves, view_axis, world
        cs, ms = picked_curves(context), _meshes(context)
        if not cs or not ms:
            self.report({'INFO'}, "Mesh Project Curve: pick curves and a mesh")
            return {'CANCELLED'}
        d = -Vector(view_axis(self, context))
        made = []
        dg = context.evaluated_depsgraph_get()
        for m in ms:
            tree = BVHTree.FromObject(m, dg)
            Mi = m.matrix_world.inverted()
            dl = (Mi.to_3x3() @ d).normalized()
            for c in cs:
                pts = []
                for p in sc.curve_polyline(world(c), self.samples):
                    o = Mi @ Vector(p)
                    # from far in front of the mesh along the view: the first hit is the face seen in the view
                    loc, _n, _i, _dist = tree.ray_cast(o - dl * 1e4, dl)
                    if loc is not None:
                        pts.append(tuple(m.matrix_world @ loc))
                if len(pts) >= 4:
                    made.append(new_curve(context, f"{c.name} on {m.name}",
                                          sc.curve_fit(pts, 3, max(2, min(64, len(pts) // 6))), c))
        if not made:
            self.report({'INFO'}, "Mesh Project Curve: the curves miss the mesh along the view")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Mesh Project Curve: {len(made)} curve(s)")
        return {'FINISHED'}


class SURFCORE_OT_mesh_smooth(_MeshOp, bpy.types.Operator):
    """Mesh Smooth: Laplacian smoothing of the picked meshes (Alias: 4 iterations, border vertices fixed)"""
    bl_idname = "surfcore.mesh_smooth"
    bl_label = "Mesh Smooth"
    iterations: IntProperty(name="Iterations", default=4, min=1, max=200)
    factor: FloatProperty(name="Factor", default=0.5, min=0.0, max=1.0)
    fix_boundary: BoolProperty(name="Fix Boundary Vertices", default=True)

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        for ob in ms:
            def fn(bm):
                verts = [v for v in bm.verts if not (self.fix_boundary and v.is_boundary)]
                for _ in range(self.iterations):
                    bmesh.ops.smooth_vert(bm, verts=verts, factor=self.factor,
                                          use_axis_x=True, use_axis_y=True, use_axis_z=True)
            _bm_apply(ob, fn)
        self.report({'INFO'}, f"Mesh Smooth: {len(ms)} mesh(es), {self.iterations} iterations")
        return {'FINISHED'}


class SURFCORE_OT_mesh_reduce(_MeshOp, bpy.types.Operator):
    """Mesh Reduce: fewer triangles (Alias default: to 75 %)"""
    bl_idname = "surfcore.mesh_reduce"
    bl_label = "Mesh Reduce"
    percentage: FloatProperty(name="Percentage", default=75.0, min=1.0, max=100.0, subtype='PERCENTAGE')

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        out = []
        for ob in ms:
            n0 = len(ob.data.polygons)
            mod = ob.modifiers.new("reduce", 'DECIMATE')
            mod.ratio = self.percentage / 100.0
            dg = context.evaluated_depsgraph_get()
            me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
            ob.modifiers.remove(mod)
            old = ob.data
            ob.data = me
            if old.users == 0:
                bpy.data.meshes.remove(old)
            out.append(f"{ob.name} {n0} -> {len(me.polygons)} faces")
        self.report({'INFO'}, "Mesh Reduce: " + "; ".join(out))
        return {'FINISHED'}


class SURFCORE_OT_mesh_hole_fill(_MeshOp, bpy.types.Operator):
    """Mesh Hole Fill: close holes with up to a number of border edges (Alias: 150)"""
    bl_idname = "surfcore.mesh_hole_fill"
    bl_label = "Mesh Hole Fill"
    max_sides: IntProperty(name="Maximum hole size (edges)", default=150, min=3, max=100000)

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        total = 0
        for ob in ms:
            def fn(bm):
                r = bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=self.max_sides)
                return len(r["faces"])
            total += _bm_apply(ob, fn)
        self.report({'INFO'}, f"Mesh Hole Fill: {total} hole(s) closed")
        return {'FINISHED'}


class SURFCORE_OT_mesh_repair(_MeshOp, bpy.types.Operator):
    """Mesh Repair: weld doubles, remove loose vertices/edges and degenerate faces, make the normals consistent"""
    bl_idname = "surfcore.mesh_repair"
    bl_label = "Mesh Repair"
    tolerance: FloatProperty(name="Weld tolerance", default=0.00005, min=0.0, unit='LENGTH', precision=5)

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        out = []
        for ob in ms:
            def fn(bm):
                n0 = len(bm.verts)
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=self.tolerance)
                bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=self.tolerance)
                loose = [v for v in bm.verts if not v.link_faces]
                bmesh.ops.delete(bm, geom=loose, context='VERTS')
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                return n0 - len(bm.verts)
            out.append(f"{ob.name}: {_bm_apply(ob, fn)} vertices removed")
        self.report({'INFO'}, "Mesh Repair: " + "; ".join(out))
        return {'FINISHED'}


class SURFCORE_OT_mesh_offset(_MeshOp, bpy.types.Operator):
    """Mesh Offset: a copy of each picked mesh moved along its vertex normals (Alias: 1 mm)"""
    bl_idname = "surfcore.mesh_offset"
    bl_label = "Mesh Offset"
    distance: FloatProperty(name="Distance", default=0.001, unit='LENGTH')

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        made = []
        for ob in ms:
            me = ob.data.copy()
            S = np.array(ob.matrix_world.to_scale())
            k = self.distance / float(S.mean() or 1.0)
            co = np.array([v.co[:] for v in me.vertices])
            nrm = np.array([v.normal[:] for v in me.vertices])
            co += k * nrm
            me.vertices.foreach_set("co", co.ravel())
            me.update()
            new = bpy.data.objects.new(ob.name + " offset", me)
            new.matrix_world = ob.matrix_world.copy()
            for c in ob.users_collection:
                c.objects.link(new)
            made.append(new)
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        self.report({'INFO'}, f"Mesh Offset: {len(made)} mesh(es), {_mm(context, self.distance):.3f} mm")
        return {'FINISHED'}


class SURFCORE_OT_mesh_stitch(_MeshOp, bpy.types.Operator):
    """Mesh Stitch: weld vertices closer than the tolerance (Alias: 0.05 mm), closing narrow gaps"""
    bl_idname = "surfcore.mesh_stitch"
    bl_label = "Mesh Stitch"
    tolerance: FloatProperty(name="Tolerance", default=0.00005, min=0.0, unit='LENGTH', precision=5)

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        total = 0
        for ob in ms:
            def fn(bm):
                n0 = len(bm.verts)
                bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v.is_boundary], dist=self.tolerance)
                return n0 - len(bm.verts)
            total += _bm_apply(ob, fn)
        self.report({'INFO'}, f"Mesh Stitch: {total} vertices welded")
        return {'FINISHED'}


class SURFCORE_OT_mesh_reverse(_MeshOp, bpy.types.Operator):
    """Reverse Mesh Orientation: flip the normals of the picked meshes"""
    bl_idname = "surfcore.mesh_reverse"
    bl_label = "Reverse Mesh Orientation"

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        for ob in ms:
            _bm_apply(ob, lambda bm: bmesh.ops.reverse_faces(bm, faces=bm.faces))
        self.report({'INFO'}, f"Reverse Mesh Orientation: {len(ms)} mesh(es)")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Mesh Intersect

def _tri_plane_cut(T, n, d):
    """Points where the triangle T's edges cross the plane n.x = d (0 or 2 points)."""
    s = T @ n - d
    pts = []
    for i in range(3):
        a, b = i, (i + 1) % 3
        if (s[a] > 0) != (s[b] > 0) and abs(s[a] - s[b]) > 1e-300:
            t = s[a] / (s[a] - s[b])
            pts.append(T[a] + t * (T[b] - T[a]))
        elif abs(s[a]) < 1e-15:
            pts.append(T[a])
    return pts[:2] if len(pts) >= 2 else []


def tri_tri_segment(A, B):
    """The segment where triangles A and B (3x3 arrays) intersect, or None."""
    na = np.cross(A[1] - A[0], A[2] - A[0])
    nb = np.cross(B[1] - B[0], B[2] - B[0])
    if np.linalg.norm(na) < 1e-30 or np.linalg.norm(nb) < 1e-30:
        return None
    pa = _tri_plane_cut(A, nb, nb @ B[0])          # A cut by B's plane
    pb = _tri_plane_cut(B, na, na @ A[0])          # B cut by A's plane
    if len(pa) < 2 or len(pb) < 2:
        return None
    L = np.cross(na, nb)
    if np.linalg.norm(L) < 1e-30:
        return None
    ta = sorted([(p @ L, i) for i, p in enumerate(pa)])
    tb = sorted([(p @ L, i) for i, p in enumerate(pb)])
    lo = max(ta[0][0], tb[0][0])
    hi = min(ta[1][0], tb[1][0])
    if hi <= lo:
        return None
    P0, P1 = pa[ta[0][1]], pa[ta[1][1]]
    span = ta[1][0] - ta[0][0]
    f = lambda t: P0 + (P1 - P0) * ((t - ta[0][0]) / span if span > 0 else 0.0)
    return f(lo), f(hi)


def _chain(segs, tol):
    """Chain segments into polylines (ends within tol join)."""
    segs = [list(s) for s in segs]
    lines = []
    while segs:
        line = segs.pop()
        grew = True
        while grew:
            grew = False
            for i, (a, b) in enumerate(segs):
                if np.linalg.norm(a - line[-1]) < tol:
                    line.append(b); segs.pop(i); grew = True; break
                if np.linalg.norm(b - line[-1]) < tol:
                    line.append(a); segs.pop(i); grew = True; break
                if np.linalg.norm(b - line[0]) < tol:
                    line.insert(0, a); segs.pop(i); grew = True; break
                if np.linalg.norm(a - line[0]) < tol:
                    line.insert(0, b); segs.pop(i); grew = True; break
        lines.append(line)
    return lines


class SURFCORE_OT_mesh_intersect(bpy.types.Operator):
    """Mesh Intersect: curves where the two picked meshes cross each other"""
    bl_idname = "surfcore.mesh_intersect"
    bl_label = "Mesh Intersect"
    bl_options = {'REGISTER', 'UNDO'}
    smooth: BoolProperty(name="Smooth (degree 3)", default=False)

    def execute(self, context):
        from mathutils.bvhtree import BVHTree
        from . import sc
        from .curveedit import _select, new_curve
        ms = _meshes(context)
        if len(ms) != 2:
            self.report({'INFO'}, "Mesh Intersect: pick two meshes")
            return {'CANCELLED'}
        dg = context.evaluated_depsgraph_get()
        data = []
        for m in ms:
            ev = m.evaluated_get(dg)
            me = ev.to_mesh()
            me.calc_loop_triangles()
            M = np.array(m.matrix_world)
            V = np.array([v.co[:] for v in me.vertices]) @ M[:3, :3].T + M[:3, 3]
            tris = np.array([t.vertices[:] for t in me.loop_triangles])
            ev.to_mesh_clear()
            data.append((V, tris))
        trees = [BVHTree.FromPolygons([tuple(v) for v in V], [tuple(t) for t in T]) for V, T in data]
        pairs = trees[0].overlap(trees[1])
        (VA, TA), (VB, TB) = data
        segs = []
        for i, j in pairs:
            s = tri_tri_segment(VA[TA[i]], VB[TB[j]])
            if s is not None and np.linalg.norm(s[1] - s[0]) > 1e-12:
                segs.append(s)
        if not segs:
            self.report({'INFO'}, "Mesh Intersect: the meshes do not cross")
            return {'CANCELLED'}
        scale = max(float(np.ptp(VA, axis=0).max()), 1e-9)
        made = []
        for line in _chain(segs, 1e-6 * scale):
            if len(line) < 2:
                continue
            pts = [tuple(map(float, p)) for p in line]
            if self.smooth and len(pts) >= 8:
                crv = sc.curve_fit(pts, 3, max(2, min(64, len(pts) // 4)))
            else:
                crv = sc.curve_from_cvs(pts, 1, "chord")
            made.append(new_curve(context, f"{ms[0].name} x {ms[1].name}", crv, ms[0]))
        _select(context, made)
        self.report({'INFO'}, f"Mesh Intersect: {len(made)} curve(s) from {len(segs)} segments")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mesh_intersect, SURFCORE_OT_nurbs_to_mesh, SURFCORE_OT_mesh_subset, SURFCORE_OT_mesh_boundaries,
           SURFCORE_OT_mesh_project_curve, SURFCORE_OT_mesh_smooth, SURFCORE_OT_mesh_reduce,
           SURFCORE_OT_mesh_hole_fill, SURFCORE_OT_mesh_repair, SURFCORE_OT_mesh_offset, SURFCORE_OT_mesh_stitch,
           SURFCORE_OT_mesh_reverse)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
