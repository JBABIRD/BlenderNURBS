# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh palette (Alias, last priority): mostly Blender's own mesh functions with Alias' names and defaults.

    NURBS to Mesh        the picked surfaces' (trimmed) tessellation as one mesh, shared edges welded
    Cloud to Mesh        point clouds to meshes (Delaunay in the cloud's best-fit plane; Alias' edge length limit,
                         hole filling, vertex tolerance, unified normals)
    Mesh Subset          the faces selected in Edit Mode as a new mesh
    Mesh Project Curve   picked curves projected onto the picked mesh along the view: curves on the mesh
    Mesh Project Normal  picked curves projected perpendicular onto the picked meshes: degree 1 curves on the mesh
                         (vertices at the closest points and at every crossed triangle edge), with history
    Mesh Boundaries      the open borders of the picked meshes as curves
    Mesh Smooth          Laplacian smoothing (Alias: 4 iterations, borders fixed)
    Mesh Reduce          fewer triangles (Alias: to 75 %)
    Mesh Hole Fill       closes holes up to a number of border edges
    Mesh Bridge          a click tool: a border edge on each side of a gap are joined by two triangles, so that
                         Mesh Hole Fill can close the smaller holes left
    Mesh Repair          welds doubles, removes loose and degenerate parts, makes the normals consistent
    Mesh Offset          a copy moved along the vertex normals (Alias: 1 mm)
    Mesh Stitch          welds vertices closer than the tolerance (Alias: 0.05 mm)
    Reverse Mesh Orientation   flips the normals
    Mesh Intersect       curves where two meshes cross, or meshes and surfaces (triangle pairs from a BVH tree,
                         segments chained)
    Mesh Cut             splits a mesh into components along curves on it (Alias: "components ... do not
                         constitute separate meshes")
    Mesh Weld Vertices   merges coincident vertices (Alias: "normals are averaged at the merged vertices")
"""
import json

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


def _world_bmesh(context, meshes, evaluated=True):
    """The picked meshes' triangles in world space as one bmesh (faces looked up by index). History updates pass
    evaluated=False: evaluating the depsgraph there runs the depsgraph handler, which starts the update again."""
    dg = context.evaluated_depsgraph_get() if evaluated else None
    bm = bmesh.new()
    for m in meshes:
        if dg is None:
            me = m.data.copy()
        else:
            ev = m.evaluated_get(dg)
            me = ev.to_mesh().copy()
            ev.to_mesh_clear()
        me.transform(m.matrix_world)
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    return bm


def project_normal(bm, tree, samples):
    """Alias' Mesh Project Normal: each sample (world point) goes to its closest point on the mesh (normal
    projection) and the path between two of them is followed across the triangles; returns the polyline on the
    mesh (the projected samples plus every crossing with a triangle edge), or [] when it misses the mesh."""
    from mathutils import Vector
    if not bm.verts:
        return []
    lo = [min(v.co[k] for v in bm.verts) for k in range(3)]
    hi = [max(v.co[k] for v in bm.verts) for k in range(3)]
    size = max(h - l for h, l in zip(hi, lo)) or 1.0
    on = []
    for p in samples:
        loc = tree.find_nearest(Vector(p))[0]
        if loc is not None:
            on.append(loc)
    if len(on) < 2:
        return []
    out = [on[0]]
    for a, b in zip(on[:-1], on[1:]):
        cr, lost = _trace(bm, tree, [a, b], 3.7e-9 * size)
        if not lost:
            out += [e.verts[0].co.lerp(e.verts[1].co, fac) for e, fac in cr]
        out.append(b)
    # (a sample on an edge also comes back as a crossing, a float hair away; a closest point just over an edge
    # makes the path cross it and come straight back)
    return [tuple(map(float, q)) for q in _drop_spikes(out, 1e-6 * size)]


def _drop_spikes(pts, tol):
    """The polyline (Vectors) without repeated points and out-and-back spikes (a point whose neighbours meet within
    `tol`): followed by Mesh Cut, a spike cuts a sliver off the mesh."""
    out = []
    for p in pts:
        if out and (p - out[-1]).length <= tol:
            continue
        if len(out) >= 2 and (p - out[-2]).length <= tol:
            out.pop()
            continue
        out.append(p)
    return out


def mesh_normal_curve(context, crv_world, meshes, samples, evaluated=True):
    """The degree-1 curve of Mesh Project Normal for one curve, or None."""
    from mathutils.bvhtree import BVHTree
    from . import sc
    bm = _world_bmesh(context, meshes, evaluated)
    try:
        tree = BVHTree.FromBMesh(bm)
        pl = project_normal(bm, tree, sc.curve_polyline(crv_world, samples))
    finally:
        bm.free()
    return sc.curve_from_cvs(pl, 1, "chord") if len(pl) >= 2 else None


def update_project_normal(ob, spec):
    """History of Mesh Project Normal: project the input curve again when it changes."""
    from .curveedit import replace_curve, world
    c = bpy.data.objects.get(spec["curves"][0])
    ms = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    ms = [m for m in ms if m is not None and m.type == 'MESH']
    if c is None or not ms:
        raise ValueError("the curve or the meshes are missing")
    crv = mesh_normal_curve(bpy.context, world(c), ms, spec.get("samples", 32), evaluated=False)
    if crv is None:
        raise ValueError("the curve misses the meshes")
    replace_curve(ob, crv)


class SURFCORE_OT_mesh_project_normal(bpy.types.Operator):
    """Mesh Project Normal (Alias): project the picked curves perpendicular onto the picked meshes; the result is
    a degree 1 curve on the mesh (it follows the input curve when Create History is on)"""
    bl_idname = "surfcore.mesh_project_normal"
    bl_label = "Mesh Project Normal"
    bl_options = {'REGISTER', 'UNDO'}
    samples: IntProperty(name="Samples per span", default=32, min=4, max=400,
                         description="Points taken on each span of the curve before projecting (Surfcore option; "
                                     "the crossings with the mesh's edges are added)")
    history: BoolProperty(name="Create History", default=True,
                          description="The curve on the mesh follows when the input curve changes (Alias)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        import json
        from .curveedit import _select, new_curve, picked_curves, world
        from .surftools import BUILD_KEY
        cs, ms = picked_curves(context), _meshes(context)
        if not cs or not ms:
            self.report({'INFO'}, "Mesh Project Normal: pick curves and one or more meshes")
            return {'CANCELLED'}
        made = []
        for c in cs:
            crv = mesh_normal_curve(context, world(c), ms, self.samples)
            if crv is None:
                continue
            ob = new_curve(context, f"{c.name} on {ms[0].name}", crv, c)
            if self.history:
                ob[BUILD_KEY] = json.dumps({"tool": "MESHPROJNORMAL", "curves": [c.name], "surfaces": [],
                                            "meshes": [m.name for m in ms], "samples": self.samples})
            made.append(ob)
        if not made:
            self.report({'INFO'}, "Mesh Project Normal: nothing to project")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Mesh Project Normal: {len(made)} degree 1 curve(s) on the mesh")
        return {'FINISHED'}


def cloud_points(ob):
    """All world positions of a point cloud (Blender point cloud, or a mesh of vertices only) as an (n, 3) array."""
    if ob.type == 'POINTCLOUD':
        att = ob.data.attributes.get("position")
        n = len(att.data) if att is not None else 0
        co = np.zeros(n * 3, dtype=np.float64)
        if n:
            att.data.foreach_get("vector", co)
    else:
        n = len(ob.data.vertices)
        co = np.zeros(n * 3, dtype=np.float64)
        ob.data.vertices.foreach_get("co", co)
    P = co.reshape(-1, 3)
    M = np.array(ob.matrix_world)
    return P @ M[:3, :3].T + M[:3, 3]


def cloud_to_mesh(P, max_edge=0.0, vertex_tol=0.0, max_hole_edges=30, unify=True):
    """Alias' Cloud to Mesh for points P (n, 3): a Delaunay triangulation in the cloud's best-fit plane; triangles
    with an edge longer than max_edge go (0: none), holes of up to max_hole_edges border edges are filled, points
    closer than vertex_tol are merged, the normals are made consistent. Returns (bmesh, folded share): the share
    of triangles nearly edge-on to the plane tells a cloud that folds over itself seen from it."""
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt
    P = np.asarray(P, dtype=np.float64)
    if len(P) < 3:
        raise ValueError("a cloud needs at least 3 points")
    c = P.mean(axis=0)
    _u, s, vt = np.linalg.svd(P - c, full_matrices=False)
    if s[1] <= 1e-12 * max(s[0], 1e-300):
        raise ValueError("the points lie on a line")
    ex, ey, nz = vt[0], vt[1], vt[2]
    Q = (P - c) @ np.stack([ex, ey]).T
    size = float(np.ptp(Q, axis=0).max()) or 1.0
    vs, _es, fs, orig, _oe, _of = delaunay_2d_cdt([Vector(q) for q in Q], [], [], 0, 1e-9 * size)
    idx = [o[0] if o else -1 for o in orig]
    bm = bmesh.new()
    bv = [bm.verts.new(P[i]) if i >= 0 else bm.verts.new((*(c + v[0] * ex + v[1] * ey),)) for i, v in zip(idx, vs)]
    for f in fs:
        if len(f) < 3:
            continue
        pts = P[[idx[i] for i in f]] if all(idx[i] >= 0 for i in f) else None
        if pts is not None and max_edge > 0.0:
            if np.linalg.norm(pts - np.roll(pts, 1, axis=0), axis=1).max() > max_edge:
                continue
        try:
            bm.faces.new([bv[i] for i in f])
        except ValueError:
            pass
    # triangles standing nearly edge-on to the plane (over 84 deg) come from the projection, e.g. slivers along a
    # border whose points are almost in a line seen from the plane: they go
    nzv = Vector(nz)
    bm.normal_update()
    edge_on =[f for f in bm.faces if abs(f.normal.dot(nzv)) < 0.1]
    folded = len(edge_on) / len(bm.faces) if bm.faces else 0.0
    if edge_on:
        bmesh.ops.delete(bm, geom=edge_on, context='FACES_ONLY')
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context='VERTS')
    if vertex_tol > 0.0:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=vertex_tol)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=vertex_tol)
    if max_hole_edges > 2:
        bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=max_hole_edges)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    if unify and bm.faces:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm, folded


class SURFCORE_OT_cloud_to_mesh(bpy.types.Operator):
    """Cloud to Mesh (Alias): converts the picked point clouds to meshes for the mesh tools (a triangulation in
    the cloud's best-fit plane: for scan patches seen from one side)"""
    bl_idname = "surfcore.cloud_to_mesh"
    bl_label = "Cloud to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    vertex_tolerance: FloatProperty(name="Vertex Tolerance", default=0.0, min=0.0, unit='LENGTH', precision=4,
                                    description="Points closer than this become one vertex (Alias default 0)")
    limit_edge_length: BoolProperty(name="Limit Edge Length", default=False,
                                    description="Leave out triangles with a longer edge (Alias default off)")
    max_edge_length: FloatProperty(name="Max Edge Length", default=0.0005, min=0.0, unit='LENGTH', precision=4,
                                   description="Longest triangle edge when Limit Edge Length is on (Alias 0.5 mm)")
    max_hole_edges: IntProperty(name="Max Hole Edges", default=30, min=0, max=100000,
                                description="Holes with up to this many border edges are filled (Alias 30)")
    unify_normals: BoolProperty(name="Unify Normals", default=True,
                                description="All triangles face the same side (Alias default on)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .picking import is_cloud
        clouds = [o for o in context.selected_objects if is_cloud(o)]
        if not clouds:
            self.report({'INFO'}, "Cloud to Mesh: pick point clouds")
            return {'CANCELLED'}
        made, notes = [], []
        for cl in clouds:
            try:
                bm, folded = cloud_to_mesh(cloud_points(cl),
                                           self.max_edge_length if self.limit_edge_length else 0.0,
                                           self.vertex_tolerance, self.max_hole_edges, self.unify_normals)
            except ValueError as e:
                notes.append(f"{cl.name}: {e}")
                continue
            me = bpy.data.meshes.new(cl.name + " mesh")
            bm.to_mesh(me)
            nf = len(bm.faces)
            bm.free()
            ob = bpy.data.objects.new(cl.name + " mesh", me)
            for col in cl.users_collection:
                col.objects.link(ob)
            made.append(ob)
            notes.append(f"{cl.name}: {nf} triangles")
            if folded > 0.05:
                notes.append(f"{cl.name} folds over itself seen from its plane: those parts are not meshed well")
        if not made:
            self.report({'WARNING'}, "Cloud to Mesh: " + "; ".join(notes))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        self.report({'INFO'}, "Cloud to Mesh: " + "; ".join(notes))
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


# --------------------------------------------------------------------------- Mesh Bridge

BRIDGE_PENDING = "surfcore_bridge_pending"   # scene: the first border edge clicked (mesh, point)


def border_edge_near(bm, p):
    """The border edge (one face) of the bmesh closest to point p (object space), or None."""
    from mathutils.geometry import intersect_point_line
    best = None
    for e in bm.edges:
        if not e.is_boundary or not e.link_faces:
            continue
        a, b = e.verts[0].co, e.verts[1].co
        q, t = intersect_point_line(p, a, b)
        q = a if t <= 0.0 else b if t >= 1.0 else q
        d = (q - p).length
        if best is None or d < best[0]:
            best = (d, e)
    return best[1] if best else None


def _loop_dir(e):
    """The edge's vertices in the order its one face runs along it."""
    lp = next(lp for lp in e.link_loops)
    return lp.vert, lp.link_loop_next.vert


def bridge_edges(bm, e1, e2):
    """Alias' Mesh Bridge: border edges e1 and e2 joined by two triangles (one when they share a vertex), wound
    like e1's face so the normals stay consistent; the quad is split along its shorter diagonal. Returns the new
    faces; ValueError when the edges cannot be bridged."""
    if e1 is e2:
        raise ValueError("pick two different border edges")
    if not (e1.is_boundary and e2.is_boundary):
        raise ValueError("both edges must be on a border (one face)")
    a0, a1 = _loop_dir(e1)                      # the new faces run along e1 as a1 -> a0
    b0, b1 = _loop_dir(e2)
    shared = {a0, a1} & {b0, b1}
    if shared:
        v = shared.pop()
        other = b0 if b1 is v else b1
        tris = [(a1, a0, other)]
    else:
        if (a0.co - b1.co).length + (a1.co - b0.co).length > (a0.co - b0.co).length + (a1.co - b1.co).length:
            b0, b1 = b1, b0                     # the other side runs the other way (normals not unified): no twist
        if (a1.co - b1.co).length <= (a0.co - b0.co).length:
            tris = [(a1, a0, b1), (a1, b1, b0)]
        else:
            tris = [(a1, a0, b0), (a0, b1, b0)]
    made = []
    for t in tris:
        if bm.faces.get(t) is not None:
            raise ValueError("the bridge is there already")
        made.append(bm.faces.new(t))
    bm.normal_update()
    return made


def mesh_bridge(ob, p1, p2):
    """Bridge the border edges of mesh object `ob` nearest the world points p1 and p2; returns the faces added."""
    from mathutils import Vector
    Mi = ob.matrix_world.inverted()
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    try:
        e1 = border_edge_near(bm, Mi @ Vector(p1))
        e2 = border_edge_near(bm, Mi @ Vector(p2))
        if e1 is None or e2 is None:
            raise ValueError(f"{ob.name} has no open border")
        n = len(bridge_edges(bm, e1, e2))
        bm.to_mesh(ob.data)
    finally:
        bm.free()
    ob.data.update()
    return n


def _bridge_pending(context):
    try:
        return json.loads(context.scene.get(BRIDGE_PENDING, "") or "{}")
    except ValueError:
        return {}


def _mesh_hit(context, event):
    """(mesh object, world point) under the mouse, or None."""
    from bpy_extras import view3d_utils
    region, rv3d = context.region, context.region_data
    mouse = (event.mouse_region_x, event.mouse_region_y)
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, _n, _i, ob, _m = context.scene.ray_cast(context.evaluated_depsgraph_get(), origin, direction)
    if not hit or ob.type != 'MESH' or ob.get("sc_display") or "sc_surface" in ob or "sc_curve" in ob:
        return None
    return ob, tuple(loc)


class SURFCORE_OT_mesh_bridge(bpy.types.Operator):
    """Mesh Bridge: join a border edge on each side of a gap in a mesh by two triangles (Alias: build two or more
    bridges across a gap, then close the holes left with Mesh Hole Fill)"""
    bl_idname = "surfcore.mesh_bridge"
    bl_label = "Mesh Bridge"
    bl_options = {'REGISTER', 'UNDO'}
    mesh: bpy.props.StringProperty(name="Mesh", options={'HIDDEN', 'SKIP_SAVE'})
    points: bpy.props.FloatVectorProperty(size=6, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        ob = bpy.data.objects.get(self.mesh)
        if ob is None or ob.type != 'MESH':
            self.report({'INFO'}, "Mesh Bridge: click a border edge of a mesh, then one across the gap")
            return {'CANCELLED'}
        try:
            n = mesh_bridge(ob, self.points[:3], self.points[3:])
        except ValueError as e:
            self.report({'WARNING'}, f"Mesh Bridge: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Mesh Bridge: {ob.name}: {n} triangle(s) across the gap")
        return {'FINISHED'}


class SURFCORE_OT_mesh_bridge_click(bpy.types.Operator):
    """Mesh Bridge tool: click a border edge, then a border edge across the gap"""
    bl_idname = "surfcore.mesh_bridge_click"
    bl_label = "Mesh Bridge"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        hit = _mesh_hit(context, event)
        pend = _bridge_pending(context)
        if hit is None:
            self.report({'INFO'}, "Mesh Bridge: click near a border edge of a mesh")
            return {'CANCELLED'}
        ob, p = hit
        if not pend or pend.get("mesh") != ob.name or bpy.data.objects.get(pend["mesh"]) is None:
            context.scene[BRIDGE_PENDING] = json.dumps({"mesh": ob.name, "point": list(p)})
            self.report({'INFO'}, f"Mesh Bridge: {ob.name}: now click a border edge across the gap")
            return {'FINISHED'}
        context.scene[BRIDGE_PENDING] = ""
        try:
            n = mesh_bridge(ob, pend["point"], p)
        except ValueError as e:
            self.report({'WARNING'}, f"Mesh Bridge: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Mesh Bridge: {ob.name}: {n} triangle(s) across the gap")
        return {'FINISHED'}


class SURFCORE_OT_mesh_bridge_reset(bpy.types.Operator):
    """Mesh Bridge: forget the first edge clicked"""
    bl_idname = "surfcore.mesh_bridge_reset"
    bl_label = "Mesh Bridge: start again"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        context.scene[BRIDGE_PENDING] = ""
        return {'FINISHED'}


class SURFCORE_TL_mesh_bridge(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.mesh_bridge_tool"
    bl_label = "Mesh Bridge"
    bl_description = "Click a border edge of a mesh, then a border edge across the gap: two triangles join them"
    bl_icon = "ops.mesh.loopcut_slide"
    bl_widget = None
    bl_keymap = (
        ("surfcore.mesh_bridge_click", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("surfcore.mesh_bridge_reset", {"type": 'ESC', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None),
    )


def bridge_prompt(context):
    pend = _bridge_pending(context)
    if pend.get("mesh"):
        return f"Mesh Bridge ({pend['mesh']}): click a border edge across the gap   Esc: start again"
    return "Mesh Bridge: click a border edge of a mesh (one side of the gap)"


def _draw_bridge_pending():
    """The first border edge clicked, drawn over the mesh while the tool waits for the second."""
    context = bpy.context
    try:
        pend = _bridge_pending(context)
    except (AttributeError, ReferenceError):
        return
    ob = bpy.data.objects.get(pend.get("mesh", "")) if pend else None
    if ob is None or ob.type != 'MESH':
        return
    from mathutils import Vector
    import gpu
    from gpu_extras.batch import batch_for_shader
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    try:
        e = border_edge_near(bm, ob.matrix_world.inverted() @ Vector(pend["point"]))
        if e is None:
            return
        pts = [tuple(ob.matrix_world @ v.co) for v in e.verts]
    finally:
        bm.free()
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", 4.0)
    sh.uniform_float("color", (1.0, 0.85, 0.1, 1.0))
    gpu.state.depth_test_set('NONE')
    batch_for_shader(sh, 'LINES', {"pos": pts}).draw(sh)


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
    eps = 1e-12 * (np.abs(T @ n).max() + abs(d) + 1e-300)
    s = np.where(np.abs(s) < eps, 0.0, s)
    pts = [T[i] for i in range(3) if s[i] == 0.0]            # vertices on the plane
    for i in range(3):
        a, b = i, (i + 1) % 3
        if s[a] * s[b] < 0.0:
            t = s[a] / (s[a] - s[b])
            pts.append(T[a] + t * (T[b] - T[a]))
    if len(pts) < 2:
        return []
    if len(pts) == 3:                                         # all three on the plane: coplanar, no segment
        return []
    return pts[:2]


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


def candidate_pairs(VA, TA, VB, TB):
    """Pairs (i, j) of triangles of A and B that may meet: every B triangle within the circumradius (plus a hair) of
    an A triangle's centre. Blender's BVH overlap misses triangles that only touch (an edge lying in the other mesh's
    plane, flat bounding boxes), with any epsilon."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    size = max(float(np.ptp(np.vstack([VA, VB]), axis=0).max()), 1e-9)
    tree = BVHTree.FromPolygons([tuple(v) for v in VB], [tuple(t) for t in TB])
    C = VA[TA].mean(axis=1)
    R = np.linalg.norm(VA[TA] - C[:, None, :], axis=2).max(axis=1) + 1e-7 * size
    out = []
    for i in range(len(TA)):
        for _co, _n, j, _d in tree.find_nearest_range(Vector(tuple(map(float, C[i]))), float(R[i])):
            out.append((i, j))
    return out


def _chain(segs, tol):
    """Chain segments into polylines: ends within tol are one point (pieces shorter than tol vanish, a segment
    found twice counts once); lines run between points where they branch or end, closed loops stay closed."""
    from mathutils import Vector
    from mathutils.kdtree import KDTree
    ends = [p for s in segs for p in s]
    kd = KDTree(len(ends))
    for i, p in enumerate(ends):
        kd.insert(Vector(tuple(map(float, p))), i)
    kd.balance()
    node = [-1] * len(ends)
    pos = []
    for i, p in enumerate(ends):
        if node[i] >= 0:
            continue
        nid = len(pos)
        pos.append(np.asarray(p, dtype=np.float64))
        for _co, j, _d in kd.find_range(Vector(tuple(map(float, p))), tol):
            if node[j] < 0:
                node[j] = nid
    adj, edges = {}, set()
    for k in range(len(segs)):
        a, b = node[2 * k], node[2 * k + 1]
        if a == b or (min(a, b), max(a, b)) in edges:
            continue
        edges.add((min(a, b), max(a, b)))
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    used = set()

    def walk(a, b):
        line = [a, b]
        used.add((min(a, b), max(a, b)))
        while len(adj[line[-1]]) == 2:
            nxt = [c for c in adj[line[-1]] if (min(line[-1], c), max(line[-1], c)) not in used]
            if not nxt:
                break
            used.add((min(line[-1], nxt[0]), max(line[-1], nxt[0])))
            line.append(nxt[0])
        return line
    lines = []
    for a in adj:                                   # open lines and branches first
        if len(adj[a]) != 2:
            for b in adj[a]:
                if (min(a, b), max(a, b)) not in used:
                    lines.append(walk(a, b))
    for a in adj:                                   # then closed loops
        for b in adj[a]:
            if (min(a, b), max(a, b)) not in used:
                lines.append(walk(a, b))
    return [[pos[n] for n in line] for line in lines]


class SURFCORE_OT_mesh_intersect(bpy.types.Operator):
    """Mesh Intersect: curves where the two picked meshes cross each other, or the picked meshes and the picked
    surfaces"""
    bl_idname = "surfcore.mesh_intersect"
    bl_label = "Mesh Intersect"
    bl_options = {'REGISTER', 'UNDO'}
    smooth: BoolProperty(name="Smooth (degree 3)", default=False)

    def execute(self, context):
        from . import sc
        from .curveedit import _select, new_curve
        from . import display_child, is_surface
        ms = _meshes(context)
        srfs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        if srfs and ms:
            sets = [ms, [d for d in (display_child(s) for s in srfs) if d is not None]]
        elif len(ms) == 2:
            sets = [[ms[0]], [ms[1]]]
        else:
            self.report({'INFO'}, "Mesh Intersect: pick two meshes, or meshes and surfaces")
            return {'CANCELLED'}
        dg = context.evaluated_depsgraph_get()
        data = []
        for group in sets:
            Vs, Ts, base = [], [], 0
            for m in group:
                ev = m.evaluated_get(dg)
                me = ev.to_mesh()
                me.calc_loop_triangles()
                M = np.array(m.matrix_world)
                V = np.array([v.co[:] for v in me.vertices]).reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
                T = np.array([t.vertices[:] for t in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
                ev.to_mesh_clear()
                Vs.append(V)
                Ts.append(T + base)
                base += len(V)
            data.append((np.vstack(Vs), np.vstack(Ts)))
        pairs = candidate_pairs(*data[0], *data[1])
        (VA, TA), (VB, TB) = data
        segs, seen = [], set()
        q = 1e-9 * max(float(np.ptp(VA, axis=0).max()), 1e-9)
        for i, j in pairs:
            s = tri_tri_segment(VA[TA[i]], VB[TB[j]])
            if s is not None and np.linalg.norm(s[1] - s[0]) > 1e-12:
                # a crossing along a shared triangle edge comes from both triangles: once
                key = tuple(sorted((tuple(np.round(s[0] / q).astype(np.int64)), tuple(np.round(s[1] / q).astype(np.int64)))))
                if key not in seen:
                    seen.add(key)
                    segs.append(s)
        if not segs:
            self.report({'INFO'}, "Mesh Intersect: the meshes do not cross")
            return {'CANCELLED'}
        scale = max(float(np.ptp(VA, axis=0).max()), 1e-9)
        made = []
        for line in _chain(segs, 1e-6 * scale):
            ded = [line[0]]
            for p in line[1:]:                        # segments meeting at a triangle edge repeat a point
                if np.linalg.norm(p - ded[-1]) > 1e-9 * scale:
                    ded.append(p)
            if len(ded) < 2:
                continue
            pts = [tuple(map(float, p)) for p in ded]
            if self.smooth and len(pts) >= 8:
                crv = sc.curve_fit(pts, 3, max(2, min(64, len(pts) // 4)))
            else:
                crv = sc.curve_from_cvs(pts, 1, "chord")
            other = srfs[0] if srfs else ms[1]
            made.append(new_curve(context, f"{ms[0].name} x {other.name}", crv, ms[0]))
        _select(context, made)
        self.report({'INFO'}, f"Mesh Intersect: {len(made)} curve(s) from {len(segs)} segments")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Mesh Cut (Alias)

def _trace(bm, tree, pts, jitter):
    """The crossings of the polyline `pts` (points on the mesh, object space) with the mesh's edges, in order:
    [(edge, fac)], the point at fac from edge.verts[0] to edge.verts[1]. Each segment is followed from the face of
    its start to the face of its end through the plane that holds the segment and the mesh normal there (a hair
    off by `jitter`, so that the plane does not run exactly through vertices). Also returns the number of
    segments that could not be followed (the walk left the mesh)."""
    from mathutils import Vector
    out, lost = [], 0

    def at(f, pn, off, a, d, L2, tgt, skip=None):
        """A crossing of face f's edges with the plane within 1e-3 of parameter tgt (the polyline's own ends,
        when they lie on an edge, e.g. the mesh border)."""
        for e in f.edges:
            if e is skip:
                continue
            v0, v1 = e.verts
            s0, s1 = pn.dot(v0.co) - off, pn.dot(v1.co) - off
            if (s0 >= 0.0) != (s1 >= 0.0):
                fac = s0 / (s0 - s1)
                if abs((v0.co.lerp(v1.co, fac) - a).dot(d) / L2 - tgt) < 1e-3:
                    return (e, fac)
        return None
    nseg = len(pts) - 1
    for k, (a, b) in enumerate(zip(pts[:-1], pts[1:])):
        na, nb = tree.find_nearest(Vector(a)), tree.find_nearest(Vector(b))
        if na[0] is None or nb[0] is None:
            lost += 1
            continue
        a, fa = na[0], bm.faces[na[2]]
        b, fb = nb[0], bm.faces[nb[2]]
        d = b - a
        L2 = d.length_squared
        pn = d.cross(fa.normal + fb.normal)
        if L2 < 1e-30 or pn.length < 1e-30:
            continue
        pn.normalize()
        off = pn.dot(a) + jitter
        # a point on an edge may be given the face behind it: a crossing right at the start counts (the
        # jitter moves it by ~1e-7 of the segment)
        f, came, t, seen, seg = fa, None, -1e-3, {fa}, []
        if k == 0:
            first = at(fa, pn, off, a, d, L2, 0.0)
            if first is not None:
                seg.append(first)
        while f is not fb:                              # (a and b in one face: no crossing in between)
            best = None
            for e in f.edges:
                if e is came:
                    continue
                v0, v1 = e.verts
                s0, s1 = pn.dot(v0.co) - off, pn.dot(v1.co) - off
                if (s0 >= 0.0) == (s1 >= 0.0):
                    continue
                fac = s0 / (s0 - s1)
                tx = (v0.co.lerp(v1.co, fac) - a).dot(d) / L2
                if tx > t - 1e-3 and (best is None or (tx > best[2] if came is None else tx < best[2])):
                    best = (e, fac, tx)
            if best is None or best[2] > 1.5:
                break
            e, fac, t = best
            seg.append((e, fac))
            nxt = [g for g in e.link_faces if g is not f]
            if not nxt or nxt[0] in seen:
                break
            f, came = nxt[0], e
            seen.add(f)
        if f is not fb:
            lost += 1
        elif k == nseg - 1:
            last = at(fb, pn, off, a, d, L2, 1.0, came)
            if last is not None:
                seg.append(last)
        out += seg
    return out, lost


def _cut_in(bm, crossings, closed, eps=1e-4):
    """Put the crossings into the mesh as vertices and connect them through their faces: the cut edges, and the
    number of links that found no common face."""
    import bmesh as _bm
    verts = [None] * len(crossings)
    by_edge = {}
    for i, (e, fac) in enumerate(crossings):
        by_edge.setdefault(e, []).append(i)
    for e, idx in by_edge.items():
        v0, v1 = e.verts
        p0, p1 = v0.co.copy(), v1.co.copy()
        cur, start, done = e, v0, 0.0
        last = None
        for i in sorted(idx, key=lambda i: crossings[i][1]):
            fac = crossings[i][1]
            if fac < eps:
                verts[i] = v0
            elif fac > 1.0 - eps:
                verts[i] = v1
            elif last is not None and fac - last[0] < eps:
                verts[i] = last[1]
            else:
                _ne, nv = _bm.utils.edge_split(cur, start, (fac - done) / (1.0 - done))
                nv.co = p0.lerp(p1, fac)
                cur = next(x for x in nv.link_edges if x.other_vert(nv) is v1)
                start, done = nv, fac
                verts[i] = nv
                last = (fac, nv)
    seq = []
    for v in verts:
        if not seq or seq[-1] is not v:
            seq.append(v)
    if closed and len(seq) > 2 and seq[0] is not seq[-1]:
        seq.append(seq[0])
    cut, missed = [], 0
    for v1, v2 in zip(seq[:-1], seq[1:]):
        e = bm.edges.get((v1, v2))
        if e is None:
            common = set(v1.link_faces) & set(v2.link_faces)
            if not common:
                missed += 1
                continue
            _f, loop = _bm.utils.face_split(next(iter(common)), v1, v2)
            e = loop.edge
        cut.append(e)
    return cut, missed


def islands(bm):
    """Number of components: faces joined by edges they share."""
    parent = {f: f for f in bm.faces}

    def root(f):
        while parent[f] is not f:
            parent[f] = parent[parent[f]]
            f = parent[f]
        return f
    for e in bm.edges:
        fs = e.link_faces
        for g in fs[1:]:
            ra, rb = root(fs[0]), root(g)
            if ra is not rb:
                parent[ra] = rb
    return len({root(f) for f in bm.faces})


def mesh_cut(ob, polylines):
    """Alias' Mesh Cut on mesh object `ob`: every polyline (world points on the mesh; closed when its ends meet)
    becomes a line of edges in the mesh and the mesh is split along it into components (still one mesh).
    Returns (components before, components after, cut edges, links not made)."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    Mi = ob.matrix_world.inverted()
    n0 = islands(bm)
    size = max((max(v.co[k] for v in bm.verts) - min(v.co[k] for v in bm.verts)) for k in range(3)) if bm.verts else 1.0
    all_cut, missed = [], 0
    for pl in polylines:
        pts = [Mi @ Vector(p) for p in pl]
        if len(pts) < 2:
            continue
        closed = (pts[0] - pts[-1]).length < 1e-6 * size
        pts = _drop_spikes(pts, 1e-6 * size)
        if len(pts) < 2:
            continue
        bm.faces.ensure_lookup_table()
        tree = BVHTree.FromBMesh(bm)
        # a point exactly on an edge or a vertex (closest points on a mesh often are: Mesh Project Normal) has no
        # clear face to walk from: move it a hair (1e-5 of the face) into its nearest face
        moved = []
        for p in pts:
            loc, _n, i, _d = tree.find_nearest(p)
            if loc is None:
                moved.append(p)
                continue
            moved.append(loc.lerp(bm.faces[i].calc_center_median(), 1e-5))
        pts = moved
        cr, lost = _trace(bm, tree, pts, 3.7e-9 * size)
        cut, miss = _cut_in(bm, cr, closed)
        all_cut += cut
        missed += miss + lost
    touched = {f for e in all_cut if e.is_valid for v in e.verts for f in v.link_faces if len(f.verts) > 3}
    if touched:
        bmesh.ops.triangulate(bm, faces=list(touched))
    edges = [e for e in set(all_cut) if e.is_valid and not e.is_boundary]
    if edges:
        bmesh.ops.split_edges(bm, edges=edges)
    n1 = islands(bm)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return n0, n1, len(edges), missed


def curve_points(crv_world, samples=32):
    """A curve's points for cutting: the CVs of a degree-1 curve (Mesh Intersect gives those), else samples."""
    from . import sc
    deg, _k, pts, _w = crv_world
    if deg == 1:
        return [tuple(map(float, p)) for p in pts]
    return [tuple(map(float, p)) for p in sc.curve_polyline(crv_world, samples)]


class SURFCORE_OT_mesh_cut(bpy.types.Operator):
    """Mesh Cut (Alias): split the picked mesh into components along the picked curves on it (from Mesh Project
    Curve or Mesh Intersect); the components stay one mesh"""
    bl_idname = "surfcore.mesh_cut"
    bl_label = "Mesh Cut"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .curveedit import picked_curves, world
        ms, cs = _meshes(context), picked_curves(context)
        if not ms or not cs:
            self.report({'INFO'}, "Mesh Cut: pick the mesh and the curves on it")
            return {'CANCELLED'}
        lines = [curve_points(world(c)) for c in cs]
        out, bad = [], 0
        for m in ms:
            n0, n1, ne, missed = mesh_cut(m, lines)
            bad += missed
            out.append(f"{m.name}: {n0} -> {n1} components")
        self.report({'WARNING'} if bad else {'INFO'}, "Mesh Cut: " + "; ".join(out)
                    + (f" ({bad} pieces of the curves are not on the mesh)" if bad else ""))
        return {'FINISHED'}


class SURFCORE_OT_mesh_weld_vertices(_MeshOp, bpy.types.Operator):
    """Mesh Weld Vertices (Alias): merge all coincident vertices of the picked meshes; the normals are averaged
    at the merged vertices"""
    bl_idname = "surfcore.mesh_weld_vertices"
    bl_label = "Mesh Weld Vertices"
    tolerance: FloatProperty(name="Tolerance", default=1e-7, min=0.0, unit='LENGTH', precision=6,
                             description="Vertices closer than this are coincident (0.0001 mm; Alias has no option)")

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        total = 0
        for ob in ms:
            def fn(bm):
                n0 = len(bm.verts)
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=self.tolerance)
                return n0 - len(bm.verts)
            n = _bm_apply(ob, fn)
            if n and ob.data.has_custom_normals:
                try:
                    with context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
                        bpy.ops.mesh.customdata_custom_splitnormals_clear()
                except RuntimeError:
                    pass
            total += n
        self.report({'INFO'}, f"Mesh Weld Vertices: {total} vertices merged")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mesh_intersect, SURFCORE_OT_mesh_cut, SURFCORE_OT_mesh_weld_vertices, SURFCORE_OT_nurbs_to_mesh, SURFCORE_OT_mesh_subset, SURFCORE_OT_mesh_boundaries,
           SURFCORE_OT_mesh_project_curve, SURFCORE_OT_mesh_project_normal, SURFCORE_OT_cloud_to_mesh,
           SURFCORE_OT_mesh_smooth, SURFCORE_OT_mesh_reduce,
           SURFCORE_OT_mesh_hole_fill, SURFCORE_OT_mesh_bridge, SURFCORE_OT_mesh_bridge_click,
           SURFCORE_OT_mesh_bridge_reset, SURFCORE_OT_mesh_repair, SURFCORE_OT_mesh_offset, SURFCORE_OT_mesh_stitch,
           SURFCORE_OT_mesh_reverse)


_handle = None


def register():
    from .units import real_lengths
    for c in CLASSES:
        bpy.utils.register_class(real_lengths(c))     # length options in real units (metres declared)
    bpy.utils.register_tool(SURFCORE_TL_mesh_bridge, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(_draw_bridge_pending, (), 'WINDOW', 'POST_VIEW')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_mesh_bridge)
    except (RuntimeError, ValueError):
        pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
