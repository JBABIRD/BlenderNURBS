# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh palette (Alias, last priority): mostly Blender's own mesh functions with Alias' names and defaults.

    NURBS to Mesh        the picked surfaces (trimmed) as meshes within a tolerance and an edge length, a stitched
                         shell as one mesh (meshtess.py)
    Cloud to Mesh        point clouds to meshes (Delaunay in the cloud's best-fit plane; Alias' edge length limit,
                         hole filling, vertex tolerance, unified normals)
    Subdiv to Mesh       meshes with a Subdivision Surface modifier (Blender's subdivision objects) as a mesh
                         subdivided Subdivisions times (Alias: 3)
    Mesh Subset          moves the faces selected in Edit Mode into a mesh of their own
    Mesh Project Curve   picked curves projected onto the picked mesh along the view: degree 1 curves on the mesh
                         (a vertex at every crossed triangle edge, ends clipped at the border; Alias 2027.1)
    Mesh Project Normal  picked curves projected perpendicular onto the picked meshes: degree 1 curves on the mesh
                         (vertices at the closest points and at every crossed triangle edge), with history
    Mesh Boundaries      the open borders of the picked meshes as curves
    Mesh Smooth          Laplacian smoothing (Alias: 4 iterations, borders fixed)
    Mesh Reduce          fewer triangles (Alias: to 75 %)
    Mesh Hole Fill       closes holes up to a number of border edges
    Mesh Patch           fills holes following the curvature around them (a quadratic fitted to the rings round the
                         hole, corrected harmonically to meet the border; Alias' Tessellation Size, Stitch Patch)
    Mesh Collar          a NURBS strip (Width wide, Spans across) fitted to the mesh along a border or a curve on
                         it: into the mesh from a border, centred on an inner curve; with history
    Mesh Positioning     moves a scan onto a destination mesh or surface (point-to-plane ICP over the faces selected
                         on either; Alias' iterations, distance and normal culling, axis locks)
    Mesh Extract Theoretical Intersection   the sharp edge a rounded mesh edge stands for: sections across a guide
                         curve, a line fitted to each flank outside Radius, their crossing; also the feature curve
    Mesh Edge Reconstruct   the same theoretical curve plus a NURBS skin surface along each flank, meeting sharp
    Mesh Bridge          a click tool: a border edge on each side of a gap are joined by two triangles, so that
                         Mesh Hole Fill can close the smaller holes left
    Mesh Repair          deletes duplicate, degenerate and surplus triangles, parts vertices where pieces only touch,
                         turns every part one way
    Mesh Offset          a copy moved along the vertex normals (Alias: 1 mm)
    Mesh Stitch          closes gaps between borders up to the tolerance (Alias: 0.5 mm)
    Reverse Mesh Orientation   flips the normals (the mesh, or the components with selected faces)
    Mesh Intersect       curves where two meshes cross, or meshes and surfaces (triangle pairs from a BVH tree,
                         segments chained)
    Mesh Cut             splits a mesh into components along curves on it (Alias: "components ... do not
                         constitute separate meshes"); the curves are used up; then Keep / Discard / Divide the
                         clicked components (Alias 2027.1)
    Mesh Weld Vertices   merges coincident vertices (Alias: "normals are averaged at the merged vertices")
"""
import json
import math

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, BoolVectorProperty, EnumProperty, FloatProperty, IntProperty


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


def stitch_borders(bm, weld, tol, parts_only=False):
    """Close gaps between borders as Alias 2027.1 (alias_check/MESH_TOOLS_2027.md): border vertices within `weld` of an
    earlier one become that one; then a border vertex within `tol` of another border edge is put into that edge (the later
    part moves onto the earlier one). `parts_only`: only between different parts of the mesh.
    Returns (welded, inserted)."""
    from mathutils.kdtree import KDTree
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    bm.faces.index_update()
    part = {}
    for f in bm.faces:
        if f in part:
            continue
        n, stack = f.index, [f]
        part[f] = n
        while stack:
            for e in stack.pop().edges:
                for g in e.link_faces:
                    if g not in part:
                        part[g] = n
                        stack.append(g)
    of = {v: min((part[f] for f in v.link_faces), default=-1) for v in bm.verts}
    border = [v for v in bm.verts if v.is_boundary]

    def tree(vs):
        t = KDTree(max(len(vs), 1))
        for k, v in enumerate(vs):
            t.insert(v.co, k)
        t.balance()
        return t
    welds = {}
    if border and weld > 0.0:
        kd, targets = tree(border), set()
        for k, v in enumerate(border):
            if v in welds:
                continue
            for _co, m, _d in kd.find_range(v.co, weld):
                w = border[m]
                if m <= k or w in welds or w in targets or (parts_only and of[w] == of[v]):
                    continue
                if any(e.other_vert(v) is w for e in v.link_edges):
                    continue
                welds[w] = v
                targets.add(v)
    # vertices beside an edge, measured before anything moves
    best = {}
    if border and tol > 0.0:
        left = [v for v in border if v not in welds]
        kd = tree(left)
        for e in [e for e in bm.edges if e.is_boundary]:
            a, b = (welds.get(v, v) for v in e.verts)
            d = b.co - a.co
            ll = d.length
            if a is b or ll < 1e-12:
                continue
            f = e.link_faces[0]
            for _co, m, _d in kd.find_range((a.co + b.co) * 0.5, 0.5 * ll + tol):
                v = left[m]
                if v is a or v is b or v in f.verts or (parts_only and of[v] == part[f]):
                    continue
                t = (v.co - a.co).dot(d) / (ll * ll)
                if not min(weld / ll, 0.25) < t < 1.0 - min(weld / ll, 0.25):
                    continue
                q = a.co + d * t
                dist = (v.co - q).length
                if dist <= tol and (v not in best or dist < best[v][0]):
                    best[v] = (dist, e, t if e.verts[0] is a or welds.get(e.verts[0]) is a else 1.0 - t, q,
                               of[v] > part[f])
    per_edge = {}
    for v, (_dist, e, t, q, move) in best.items():
        per_edge.setdefault(e, []).append((t, v))
        if move:
            v.co = q
    for w, v in welds.items():
        w.co = v.co
    faces = set()
    for e, vs in per_edge.items():
        vs.sort(key=lambda x: x[0])
        f, a, t0 = e.link_faces[0], e.verts[0], 0.0
        for t, v in vs:
            nxt = e.other_vert(a)
            ne, nv = bmesh.utils.edge_split(e, a, min(max((t - t0) / (1.0 - t0), 1e-6), 1.0 - 1e-6))
            nv.co = v.co
            welds[nv] = v
            e = ne if nxt in ne.verts else e
            a, t0 = nv, t
        faces.add(f)
    if faces:
        bmesh.ops.triangulate(bm, faces=[f for f in faces if len(f.verts) > 3])
    if welds:
        bmesh.ops.weld_verts(bm, targetmap=welds)
    return len(welds) - len(best), len(best)


class SURFCORE_OT_nurbs_to_mesh(bpy.types.Operator):
    """NURBS to Mesh: every picked surface (trimmed) as a mesh, a stitched shell as one, within a tolerance and an edge
    length (Alias 2027.1)"""
    bl_idname = "surfcore.nurbs_to_mesh"
    bl_label = "NURBS to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    tolerance: FloatProperty(name="Tolerance", default=0.001, min=1e-9, unit='LENGTH', precision=5,
                             description="Greatest distance of the triangles from the surface (Alias: 1 mm)")
    limit_edge: BoolProperty(name="Limit edge length", default=True)
    max_edge: FloatProperty(name="Max edge length", default=0.05, min=1e-9, unit='LENGTH', precision=5,
                            description="Alias: 50 mm")
    shells: BoolProperty(name="Tessellate shells", default=True,
                         description="The surfaces of a stitched shell become one mesh, joined along their edges")
    join: BoolProperty(name="Join all", default=False,
                       description="All picked surfaces as one mesh, joined along shared edges (not in Alias)")

    def draw(self, context):
        self.layout.prop(self, "tolerance")
        self.layout.prop(self, "limit_edge")
        if self.limit_edge:
            self.layout.prop(self, "max_edge")
        self.layout.prop(self, "shells")
        self.layout.prop(self, "join")

    def _mesh(self, surfs):
        from . import surface_tuple
        from .importing import TRIM_KEY
        from .meshtess import tessellate
        P, T, n = [], [], 0
        for o in surfs:
            loops = json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None
            p, t = tessellate(surface_tuple(o, True), self.tolerance, self.max_edge if self.limit_edge else 0.0, loops)
            P.append(p)
            T.append(t + n)
            n += len(p)
        P, T = np.concatenate(P), np.concatenate(T)
        if not len(T):
            return None
        org = P[0].copy()
        me = bpy.data.meshes.new("fromNurbs")
        me.from_pydata((P - org).tolist(), [], T.tolist())
        bm = bmesh.new()
        bm.from_mesh(me)
        # poles and closed surfaces' seams (coincident points), then neighbours' shared edges
        bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v.is_boundary], dist=self.tolerance * 1e-3)
        if len(surfs) > 1:
            stitch_borders(bm, 0.1 * self.tolerance, self.tolerance, parts_only=True)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=self.tolerance * 1e-4)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new("fromNurbs", me)
        ob.location = org
        for c in surfs[0].users_collection:
            c.objects.link(ob)
        return ob

    def execute(self, context):
        from . import is_surface
        surfs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        if not surfs:
            self.report({'INFO'}, "NURBS to Mesh: pick surfaces")
            return {'CANCELLED'}
        sets = {}
        for o in surfs:
            shell = o.get("sc_shell") if self.shells else None
            sets.setdefault("all" if self.join else ("shell", shell) if shell else o.name, []).append(o)
        made = [ob for ob in (self._mesh(s) for s in sets.values()) if ob is not None]
        if not made:
            self.report({'WARNING'}, "NURBS to Mesh: no triangles")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for ob in made:
            ob.select_set(True)
        context.view_layer.objects.active = made[-1]
        self.report({'INFO'}, f"NURBS to Mesh: {len(surfs)} surface(s), {len(made)} mesh(es), "
                              f"{sum(len(o.data.polygons) for o in made)} triangles")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Displacement Map to Mesh

LUMA = (0.2126, 0.7152, 0.0722)               # Blender's colour-to-value weights (Rec. 709, linear)


def _srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def surface_material(ob):
    """The surface's own material (not a diagnostic shade's): its display's, else its colour material."""
    from . import display_child
    from .cadio import COLOR_MAT_KEY, SURFCORE_MATERIALS
    d = display_child(ob)
    for m in (list(d.data.materials) if d is not None else []):
        if m is not None and m.name not in SURFCORE_MATERIALS:
            return m
    return bpy.data.materials.get(ob.get(COLOR_MAT_KEY, "") or "")


def displacement_spec(mat):
    """The material's displacement map: a Displacement node into the Material Output's Displacement, its Height from
    an Image Texture (Color as its value, or Alpha), optionally through a Mapping node (Point). Returns (sampler,
    midlevel, scale) or a reason (str) when there is none Surfcore can read. sampler(st) takes (n, 2) texture
    coordinates (the surface's normalised parameters) and gives (n,) heights."""
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return "no material with nodes"
    nt = mat.node_tree
    outs = [n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL' and n.inputs["Displacement"].is_linked]
    if not outs:
        return "no displacement on the Material Output"
    out = next((n for n in outs if n.is_active_output), outs[0])
    disp = out.inputs["Displacement"].links[0].from_node
    if disp.type != 'DISPLACEMENT':
        return f"displacement from a {disp.bl_label} node (needs a Displacement node)"
    mid = disp.inputs["Midlevel"].default_value
    scale = disp.inputs["Scale"].default_value
    h = disp.inputs["Height"]
    if not h.is_linked:
        const = h.default_value
        return (lambda st: np.full(len(st), const)), mid, scale
    link = h.links[0]
    tex = link.from_node
    if tex.type != 'TEX_IMAGE' or tex.image is None:
        return f"height from a {tex.bl_label} node (needs an Image Texture)"
    alpha = link.from_socket.name == "Alpha"
    img = tex.image
    w, hh = img.size
    if w == 0 or hh == 0:
        return f"image {img.name} has no pixels"
    px = np.empty(w * hh * img.channels, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(hh, w, img.channels).astype(np.float64)
    if alpha:
        val = px[:, :, 3] if img.channels == 4 else np.ones((hh, w))
    else:
        rgb = px[:, :, :3] if img.channels >= 3 else np.repeat(px[:, :, :1], 3, axis=2)
        if not img.is_float and img.colorspace_settings.name == "sRGB":
            rgb = _srgb_to_linear(rgb)
        val = rgb @ np.array(LUMA)
    mapping = None
    vin = tex.inputs["Vector"]
    if vin.is_linked:
        mp = vin.links[0].from_node
        if mp.type == 'MAPPING' and mp.vector_type in ('POINT', 'TEXTURE'):
            from mathutils import Euler
            loc = np.array(mp.inputs["Location"].default_value)
            rot = np.array(Euler(mp.inputs["Rotation"].default_value).to_matrix())
            sca = np.array(mp.inputs["Scale"].default_value)
            mapping = (mp.vector_type, loc, rot, sca)
            src = mp.inputs["Vector"].links[0].from_node if mp.inputs["Vector"].is_linked else None
        else:
            src = mp
        if src is not None and src.type not in ('UVMAP', 'TEX_COORD'):
            return f"texture coordinates from a {src.bl_label} node (needs UV)"
    ext, interp = tex.extension, tex.interpolation

    def sample(st):
        v = np.column_stack([st, np.zeros(len(st))])
        if mapping is not None:
            kind, loc, rot, sca = mapping
            if kind == 'POINT':
                v = (v * sca) @ rot.T + loc
            else:                                   # Texture: the inverse
                v = ((v - loc) @ rot) / np.where(sca == 0, 1e-30, sca)
        x, y = v[:, 0] * w - 0.5, v[:, 1] * hh - 0.5
        if ext == 'REPEAT':
            wrap_x, wrap_y = (lambda i: i % w), (lambda j: j % hh)
        else:
            wrap_x, wrap_y = (lambda i: np.clip(i, 0, w - 1)), (lambda j: np.clip(j, 0, hh - 1))
        if interp == 'Closest':
            out = val[wrap_y(np.floor(y + 0.5).astype(int)), wrap_x(np.floor(x + 0.5).astype(int))]
        else:
            x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
            fx, fy = x - x0, y - y0
            a = val[wrap_y(y0), wrap_x(x0)]
            b = val[wrap_y(y0), wrap_x(x0 + 1)]
            c = val[wrap_y(y0 + 1), wrap_x(x0)]
            d = val[wrap_y(y0 + 1), wrap_x(x0 + 1)]
            out = (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy
        if ext == 'CLIP':
            out = np.where((v[:, 0] < 0) | (v[:, 0] > 1) | (v[:, 1] < 0) | (v[:, 1] > 1), 0.0, out)
        return out
    return sample, mid, scale


def displaced_grid(ob, spec, n):
    """The surface tessellated n x n (cage space), each point moved along the normal by (height - midlevel) x scale;
    returns (points (n+1)^2 x 3, normalised (s, t))."""
    from . import sc, surface_tuple
    sample, mid, scale = spec
    S = surface_tuple(ob)
    P, N = sc.tessellate(S, n, n)
    P, N = np.array(P), np.array(N)
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]
    r = n + 1
    st = np.array([(i / n, j / n) for i in range(r) for j in range(r)])
    return P + N * ((sample(st) - mid) * scale)[:, None], st


def _grid_error(Pn, P2n, n):
    """How far the n-grid's quads are from the 2n-grid's points between them (edge midpoints and centres)."""
    A = Pn.reshape(n + 1, n + 1, 3)
    B = P2n.reshape(2 * n + 1, 2 * n + 1, 3)
    e = np.linalg.norm(B[1::2, ::2] - (A[:-1] + A[1:]) / 2, axis=2).max()
    e = max(e, np.linalg.norm(B[::2, 1::2] - (A[:, :-1] + A[:, 1:]) / 2, axis=2).max())
    c = (A[:-1, :-1] + A[1:, :-1] + A[:-1, 1:] + A[1:, 1:]) / 4
    return max(e, np.linalg.norm(B[1::2, 1::2] - c, axis=2).max())


def displacement_to_mesh(ob, spec, detail=40, tol=5e-5, most=1280):
    """Displacement Map to Mesh for one surface: the displaced tessellation, Displacement Detail quads across each
    direction, doubled while the mesh is more than Tolerance from the displaced surface sampled twice as finely
    (at most `most`); trimmed surfaces keep the quads whose centres lie in the trimmed region. Returns (mesh object,
    quads across, error)."""
    from . import master_trim_loops
    n = max(1, int(detail))
    P, st = displaced_grid(ob, spec, n)
    while True:
        P2, st2 = displaced_grid(ob, spec, 2 * n)
        err = _grid_error(P, P2, n)
        if err <= tol or 2 * n > most:
            break
        n, P, st = 2 * n, P2, st2
    r = n + 1
    faces = [(i * r + j, (i + 1) * r + j, (i + 1) * r + j + 1, i * r + j + 1) for i in range(n) for j in range(n)]
    loops = master_trim_loops(ob)
    if loops:
        from . import surface_tuple
        S = surface_tuple(ob)
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        u0, u1, v0, v1 = ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]
        C = np.array([((i + 0.5) / n, (j + 0.5) / n) for i in range(n) for j in range(n)])
        C = np.column_stack([u0 + (u1 - u0) * C[:, 0], v0 + (v1 - v0) * C[:, 1]])
        inside = np.zeros(len(C), dtype=int)
        for lp in loops:
            inside += _in_polygon(C, np.asarray(lp[:-1], dtype=np.float64)).astype(int)
        faces = [f for f, k in zip(faces, inside) if k % 2 == 1]
    me = bpy.data.meshes.new(ob.name + " displaced")
    me.from_pydata([tuple(p) for p in P], [], faces)
    uv = me.uv_layers.new(name="UVMap")              # the texture's coordinates: the surface's normalised parameters
    vi = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", vi)
    uv.data.foreach_set("uv", st[vi].astype(np.float32).ravel())
    used = {v for f in faces for v in f}
    if len(used) < len(P):                          # drop the trimmed-away points
        import bmesh as _bm
        bm = _bm.new()
        bm.from_mesh(me)
        _bm.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
        bm.to_mesh(me)
        bm.free()
    me.shade_smooth()
    res = bpy.data.objects.new(ob.name + " displaced", me)
    res.matrix_world = ob.matrix_world.copy()
    for c in ob.users_collection:
        c.objects.link(res)
    return res, n, err


class SURFCORE_OT_disp_map_to_mesh(bpy.types.Operator):
    """Displacement Map to Mesh: the picked surfaces' displacement maps (their material's Displacement node fed by
    an image texture over the surface's parameters) as meshes; the surfaces stay"""
    bl_idname = "surfcore.disp_map_to_mesh"
    bl_label = "Displacement Map to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    detail: IntProperty(name="Displacement Detail", default=40, min=1, max=1000,
                        description="Quads across each direction to start with (Alias: 40)")
    tolerance: FloatProperty(name="Tolerance", default=0.0005, min=0.0, unit='LENGTH', precision=5,
                             description="The mesh is refined (doubled) until it is within this of the displaced "
                                         "surface (Alias: 0.05 mm)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import is_surface
        surfs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        if not surfs:
            self.report({'INFO'}, "Displacement Map to Mesh: pick surfaces with a displacement map")
            return {'CANCELLED'}
        made, skipped = [], []
        for o in surfs:
            spec = displacement_spec(surface_material(o))
            if isinstance(spec, str):
                skipped.append(f"{o.name}: {spec}")
                continue
            res, n, err = displacement_to_mesh(o, spec, self.detail, self.tolerance)
            made.append((res, n, err))
        if not made:
            self.report({'WARNING'}, "Displacement Map to Mesh: nothing made (" + "; ".join(skipped) + ")")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for res, _, _ in made:
            res.select_set(True)
        context.view_layer.objects.active = made[-1][0]
        from . import remember_selection
        remember_selection(context.view_layer)
        from . import mm_per_unit
        k = 1.0 / mm_per_unit(context.scene)
        msg = ", ".join(f"{r.name}: {n} x {n} quads, {e / k:.3f} mm" for r, n, e in made)
        if skipped:
            msg += " (skipped " + "; ".join(skipped) + ")"
        self.report({'INFO'}, "Displacement Map to Mesh: " + msg)
        return {'FINISHED'}


class SURFCORE_OT_subdiv_to_mesh(bpy.types.Operator):
    """Subdiv to Mesh: the picked subdivision objects (meshes with a Subdivision Surface modifier) as meshes,
    subdivided Subdivisions times; the originals stay"""
    bl_idname = "surfcore.subdiv_to_mesh"
    bl_label = "Subdiv to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    subdivisions: IntProperty(name="Subdivisions", default=3, min=0, max=6, description="Alias: 3")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        subs = [o for o in _meshes(context) if any(m.type == 'SUBSURF' for m in o.modifiers)]
        if not subs:
            self.report({'INFO'}, "Subdiv to Mesh: pick meshes with a Subdivision Surface modifier")
            return {'CANCELLED'}
        made = []
        for ob in subs:
            tmp = bpy.data.objects.new("_sc_subdiv_tmp", ob.data)
            context.scene.collection.objects.link(tmp)
            try:
                src = next(m for m in ob.modifiers if m.type == 'SUBSURF')
                mod = tmp.modifiers.new("Subdivision", 'SUBSURF')
                mod.subdivision_type = src.subdivision_type
                mod.boundary_smooth = src.boundary_smooth
                mod.levels = mod.render_levels = self.subdivisions
                context.view_layer.update()
                ev = tmp.evaluated_get(context.evaluated_depsgraph_get())
                me = bpy.data.meshes.new_from_object(ev)
            finally:
                bpy.data.objects.remove(tmp, do_unlink=True)
            me.name = ob.name + " mesh"
            new = bpy.data.objects.new(ob.name + " mesh", me)
            new.matrix_world = ob.matrix_world.copy()
            for col in ob.users_collection:
                col.objects.link(new)
            made.append(new)
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        self.report({'INFO'}, f"Subdiv to Mesh: {len(made)} mesh(es), {sum(len(o.data.polygons) for o in made)} faces")
        return {'FINISHED'}


class SURFCORE_OT_mesh_subset(_MeshOp, bpy.types.Operator):
    """Mesh Subset: move the faces selected in Edit Mode into a mesh of their own, `subset` (as Alias: the picked mesh
    keeps the rest)"""
    bl_idname = "surfcore.mesh_subset"
    bl_label = "Mesh Subset"
    invisible: BoolProperty(name="Make subsets invisible", default=False)

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and ob.mode == 'EDIT'

    def execute(self, context):
        ob = context.active_object
        bm = bmesh.from_edit_mesh(ob.data)
        n = sum(1 for f in bm.faces if f.select)
        if not n or n == len(bm.faces):
            self.report({'INFO'}, "Mesh Subset: select a part of the faces in Edit Mode")
            return {'CANCELLED'}
        bpy.ops.object.mode_set(mode='OBJECT')
        me = ob.data.copy()
        me.name = "subset"

        def keep(mesh, chosen):
            b = bmesh.new()
            b.from_mesh(mesh)
            gone = [f for f in b.faces if f.select != chosen]
            verts = {v for f in gone for v in f.verts if all(g.select != chosen for g in v.link_faces)}
            if chosen:
                verts |= {v for v in b.verts if not v.link_faces}
            edges = [e for e in b.edges if e.link_faces and all(f.select != chosen for f in e.link_faces)]
            bmesh.ops.delete(b, geom=gone, context='FACES_ONLY')
            bmesh.ops.delete(b, geom=[e for e in edges if e.is_valid], context='EDGES_FACES')
            bmesh.ops.delete(b, geom=[v for v in verts if v.is_valid], context='VERTS')
            b.to_mesh(mesh)
            b.free()
            mesh.update()
        keep(me, True)
        keep(ob.data, False)
        sub = bpy.data.objects.new("subset", me)
        sub.matrix_world = ob.matrix_world
        for c in ob.users_collection:
            c.objects.link(sub)
        for o in context.selected_objects:
            o.select_set(False)
        if self.invisible:
            sub.hide_set(True)
        else:
            sub.select_set(True)
            context.view_layer.objects.active = sub
        self.report({'INFO'}, f"Mesh Subset: {n} faces moved to {sub.name}")
        return {'FINISHED'}


def _border_loops(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    border = {e for e in bm.edges if len(e.link_faces) == 1}
    loops = []
    while border:
        e = min(border, key=lambda x: (min(v.index for v in x.verts), x.link_loops[0].vert.index))
        border.discard(e)
        ends = [lp.vert for lp in e.link_loops] + [lp.link_loop_next.vert for lp in e.link_loops]
        loop = [ends[0], ends[-1]]                   # along the face's direction, as Alias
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
                else:                                # as Alias: knots 0, 1, 2 ..., closed by the first point again
                    n = len(lp)
                    crv = (1, [0.0] + [float(i) for i in range(n)] + [float(n - 1)], lp, None)
                made.append(new_curve(context, "boundary", crv, ob))
        if not made:
            self.report({'INFO'}, "Mesh Boundaries: no open borders")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Mesh Boundaries: {len(made)} curve(s)")
        return {'FINISHED'}


def project_view(bm, tree, samples, d, keep=None):
    """Alias' Mesh Project Curve: the samples (world points) projected onto the mesh along direction d (the view);
    each run of samples that hits the mesh becomes a polyline on it: its ends clipped at the mesh's border, the
    path between two samples followed across the triangles (a vertex at every crossed edge). Returns the polylines."""
    from mathutils import Vector
    if not bm.verts:
        return []
    lo = [min(v.co[k] for v in bm.verts) for k in range(3)]
    hi = [max(v.co[k] for v in bm.verts) for k in range(3)]
    size = max(h - l for h, l in zip(hi, lo)) or 1.0
    d = Vector(d).normalized()
    centre = Vector([(h + l) * 0.5 for h, l in zip(hi, lo)])

    def hit(p):
        # from just outside the mesh's box (a far start loses float precision: 0.008 mm at 1000 sizes)
        p = Vector(p)
        back = (p - centre).dot(d) + size
        return tree.ray_cast(p - d * back, d)[0]

    def border(a, b):
        """Between input points a (hits) and b (misses): the last point that hits, by bisection."""
        a, b = Vector(a), Vector(b)
        best = hit(a)
        for _ in range(48):
            m = (a + b) * 0.5
            q = hit(m)
            if q is not None:
                a, best = m, q
            else:
                b = m
        return best
    keep = [True] * len(samples) if keep is None else keep
    runs, cur = [], []                           # runs of (point on the mesh, kept)
    prev = None
    for p, kp in zip(samples, keep):
        q = hit(p)
        if q is not None and prev is not None and prev[1] is None:
            cur = [(border(p, prev[0]), True)]   # entering the mesh
        if q is not None:
            cur.append((q, kp))
        elif prev is not None and prev[1] is not None:
            cur.append((border(prev[0], p), True))   # leaving it
            runs.append(cur)
            cur = []
        prev = (p, q)
    if cur:
        runs.append(cur)
    out = []
    tol = 1e-6 * size
    for on in runs:
        on = [x for i, x in enumerate(on) if i == 0 or (x[0] - on[i - 1][0]).length > tol]
        if len(on) < 2:
            continue
        pl = [on[0]]
        for (a, _ka), (b, kb) in zip(on[:-1], on[1:]):
            cr, lost = _trace(bm, tree, [a, b], 3.7e-9 * size)
            if not lost:
                pl += [(x.verts[0].co.lerp(x.verts[1].co, fac), True) for x, fac in cr]
            pl.append((b, kb))
        pl[-1] = (pl[-1][0], True)
        pts = _drop_spikes([x[0] for x in pl if x[1]], tol)
        if len(pts) >= 2:
            out.append([tuple(map(float, q)) for q in pts])
    return out


def mesh_view_curves(context, crv_world, meshes, d, samples, evaluated=True):
    """The degree-1 curves of Mesh Project Curve for one curve (a degree 1 curve is projected through its CVs)."""
    from mathutils.bvhtree import BVHTree
    from . import sc
    from mathutils import Vector
    deg, _k, P, _w = crv_world
    keep = None
    if deg == 1:          # samples along each leg find the mesh; only the CVs, border ends and crossings stay
        P = [Vector(tuple(map(float, q))) for q in P]
        pts = [tuple(a.lerp(b, j / samples)) for a, b in zip(P[:-1], P[1:]) for j in range(samples)] + [tuple(P[-1])]
        keep = [j == 0 for _a in P[:-1] for j in range(samples)] + [True]
    else:
        pts = sc.curve_polyline(crv_world, samples)
    bm = _world_bmesh(context, meshes, evaluated)
    try:
        tree = BVHTree.FromBMesh(bm)
        pls = project_view(bm, tree, pts, d, keep)
    finally:
        bm.free()
    return [sc.curve_from_cvs(pl, 1, "chord") for pl in pls]


class SURFCORE_OT_mesh_project_curve(bpy.types.Operator):
    """Mesh Project Curve (Alias): project the picked curves onto the picked meshes along the view; the result is
    a degree 1 curve on the mesh (a vertex at every crossed triangle edge, ends clipped at the mesh's border)"""
    bl_idname = "surfcore.mesh_project_curve"
    bl_label = "Mesh Project Curve"
    bl_options = {'REGISTER', 'UNDO'}
    samples: IntProperty(name="Samples per span", default=32, min=4, max=400,
                         description="Points taken on each span of a curved input before projecting (Surfcore "
                                     "option; a degree 1 curve is projected through its CVs; the crossings with the "
                                     "mesh's edges are added)")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from mathutils import Vector
        from .curveedit import _select, new_curve, picked_curves, view_axis, world
        cs, ms = picked_curves(context), _meshes(context)
        if not cs or not ms:
            self.report({'INFO'}, "Mesh Project Curve: pick curves and a mesh")
            return {'CANCELLED'}
        d = -Vector(view_axis(self, context))
        made = []
        for c in cs:
            for j, crv in enumerate(mesh_view_curves(context, world(c), ms, d, self.samples)):
                made.append(new_curve(context, f"{c.name} on {ms[0].name}" + (f" {j + 1}" if j else ""), crv, c))
        if not made:
            self.report({'INFO'}, "Mesh Project Curve: the curves miss the mesh along the view")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Mesh Project Curve: {len(made)} degree 1 curve(s) on the mesh")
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
    max_edge_length: FloatProperty(name="Max Edge Length", default=0.005, min=0.0, unit='LENGTH', precision=4,
                                   description="Longest triangle edge when Limit Edge Length is on (Alias 5 mm)")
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


def edge_normals(V, T):
    """Alias' vertex normals (Mesh Offset; exact on the test mesh): the sum over the edges between two triangles of
    the angle between their normals x (normal + normal); where that vanishes, the triangles' mean normal."""
    U = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    U /= np.maximum(np.linalg.norm(U, axis=1), 1e-300)[:, None]
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
    F = np.tile(np.arange(len(T)), 3)
    order = np.lexsort((E[:, 1], E[:, 0]))
    E, F = E[order], F[order]
    pair = np.flatnonzero((E[1:] == E[:-1]).all(axis=1))
    u, v = U[F[pair]], U[F[pair + 1]]
    ang = np.arctan2(np.linalg.norm(np.cross(u, v), axis=1), (u * v).sum(axis=1))
    N, M = np.zeros_like(V), np.zeros_like(V)
    for k in (0, 1):
        np.add.at(N, E[pair, k], ang[:, None] * (u + v))
    for k in range(3):
        np.add.at(M, T[:, k], U)
    flat = np.linalg.norm(N, axis=1) < 1e-7
    N[flat] = M[flat]
    return N / np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]


def smooth_mesh(V, T, iterations, radius, fixed):
    """Alias' Mesh Smooth (exact on the test mesh). radius None (Preserve Features off): every vertex goes to the mean
    of its neighbours. Else a bilateral filter: every vertex moves along its normal (the mean of its triangles'
    normals) by the mean height of the vertices within the radius, weighted exp(-d^2 / 2 r^2) x exp(-h^2 / 2 s^2),
    s the spread of their heights. fixed: the vertices that stay."""
    V = V.copy()
    n = len(V)
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    E = np.unique(np.sort(E, axis=1), axis=0)
    deg = np.maximum(np.bincount(E.ravel(), minlength=n), 1)
    used = np.zeros(n, dtype=bool)
    used[T] = True
    move = used & ~fixed
    for _ in range(iterations):
        if radius is None:
            S = np.zeros_like(V)
            np.add.at(S, E[:, 0], V[E[:, 1]])
            np.add.at(S, E[:, 1], V[E[:, 0]])
            V[move] = (S / deg[:, None])[move]
            continue
        from mathutils.kdtree import KDTree
        U = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        U /= np.maximum(np.linalg.norm(U, axis=1), 1e-300)[:, None]
        N = np.zeros_like(V)
        for k in range(3):
            np.add.at(N, T[:, k], U)
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
        kd = KDTree(n)
        for i, p in enumerate(V):
            kd.insert(p, i)
        kd.balance()
        W = V.copy()
        for i in np.flatnonzero(move):
            J = [j for _c, j, _d in kd.find_range(V[i], radius) if j != i and used[j]]
            if not J:
                continue
            D = V[J] - V[i]
            h = D @ N[i]
            w = np.exp(-(D * D).sum(axis=1) / (2.0 * radius * radius))
            s = float(h.std())
            if s > 1e-12 * radius:
                w *= np.exp(-h * h / (2.0 * s * s))
            if w.sum() > 0.0:
                W[i] = V[i] + N[i] * float(w @ h) / float(w.sum())
        V = W
    return V


def _arrays(ob):
    """(V, T, border) of a mesh object in its own space: vertices, triangles, which vertices lie on a border."""
    me = ob.data
    me.calc_loop_triangles()
    V = np.array([v.co[:] for v in me.vertices], dtype=np.float64).reshape(-1, 3)
    T = np.array([t.vertices[:] for t in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
    E, c = np.unique(E, axis=0, return_counts=True)
    border = np.zeros(len(V), dtype=bool)
    border[E[c == 1]] = True
    return V, T, border


class SURFCORE_OT_mesh_smooth(_MeshOp, bpy.types.Operator):
    """Mesh Smooth: smooth the picked meshes (Alias: Preserve Features with Radius 5 mm, 4 iterations, the borders
    fixed)"""
    bl_idname = "surfcore.mesh_smooth"
    bl_label = "Mesh Smooth"
    preserve_features: BoolProperty(name="Preserve Features", default=True,
                                    description="Vertices move along their normals only, by the vertices within the "
                                                "Radius of about their own height (Alias: on); off: every vertex goes "
                                                "to the mean of its neighbours")
    radius: FloatProperty(name="Radius", default=0.005, min=1e-7, unit='LENGTH', precision=4,
                          description="Which vertices count; with none nearer, nothing moves (Alias: 5 mm)")
    fix_boundary: BoolProperty(name="Fix Boundaries", default=True, description="Alias: on")
    iterations: IntProperty(name="Number of Iterations", default=4, min=1, max=200, description="Alias: 4")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "preserve_features")
        if self.preserve_features:
            lay.prop(self, "radius")
        lay.prop(self, "fix_boundary")
        lay.prop(self, "iterations")

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        most = 0.0
        for ob in ms:
            V, T, border = _arrays(ob)
            if not len(T):
                continue
            S = float(np.mean(ob.matrix_world.to_scale())) or 1.0
            W = smooth_mesh(V, T, self.iterations, self.radius / S if self.preserve_features else None,
                            border if self.fix_boundary else np.zeros(len(V), dtype=bool))
            most = max(most, float(np.linalg.norm(W - V, axis=1).max()) * S)
            ob.data.vertices.foreach_set("co", W.ravel())
            ob.data.update()
        self.report({'INFO'} if most > 0.0 else {'WARNING'},
                    f"Mesh Smooth: {len(ms)} mesh(es), {self.iterations} iterations, greatest vertex movement "
                    f"{_mm(context, most):.4f} mm" + ("" if most > 0.0 else " (no vertices within the Radius)"))
        return {'FINISHED'}


class SURFCORE_OT_mesh_reduce(_MeshOp, bpy.types.Operator):
    """Mesh Reduce: fewer triangles, within a deviation (Alias' default: chordal deviation 0.05 mm) or to a share"""
    bl_idname = "surfcore.mesh_reduce"
    bl_label = "Mesh Reduce"
    mode: EnumProperty(name="Mode", default="CHORDAL", items=[
        ("CHORDAL", "Chordal deviation", "As few triangles as keep the old vertices within Max Deviation (Alias' default)"),
        ("PERCENTAGE", "Percentage", "This share of the triangles stays")])
    max_deviation: FloatProperty(name="Max Deviation", default=0.00005, min=1e-9, unit='LENGTH', precision=5,
                                 description="Alias: 0.05 mm")
    percentage: FloatProperty(name="Percentage", default=75.0, min=1.0, max=100.0, subtype='PERCENTAGE')

    def draw(self, context):
        self.layout.prop(self, "mode")
        self.layout.prop(self, "max_deviation" if self.mode == "CHORDAL" else "percentage")

    @staticmethod
    def _decimated(context, ob, ratio):
        mod = ob.modifiers.new("reduce", 'DECIMATE')
        mod.ratio = ratio
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(context.evaluated_depsgraph_get()))
        ob.modifiers.remove(mod)
        return me

    def _within(self, context, ob):
        """The smallest decimation whose surface stays within Max Deviation of the old vertices (ratio halved and
        doubled; one modifier run per step)."""
        from mathutils.bvhtree import BVHTree
        tol = self.max_deviation / (float(np.mean(ob.matrix_world.to_scale())) or 1.0)
        pts = [v.co.copy() for v in ob.data.vertices]
        lo, hi, best = 0.0, 1.0, None
        for _ in range(10):
            r = 0.5 * (lo + hi)
            me = self._decimated(context, ob, r)
            ok = len(me.polygons) > 0
            if ok:
                tree = BVHTree.FromPolygons([v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
                ok = all(tree.find_nearest(p, tol)[0] is not None for p in pts)
            if ok:
                hi = r
                if best is not None:
                    bpy.data.meshes.remove(best)
                best = me
            else:
                lo = r
                bpy.data.meshes.remove(me)
        return best if best is not None else ob.data.copy()

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        out = []
        for ob in ms:
            n0 = len(ob.data.polygons)
            if self.mode == "CHORDAL":
                me = self._within(context, ob)
            else:
                me = self._decimated(context, ob, self.percentage / 100.0)
            old = ob.data
            ob.data = me
            if old.users == 0:
                bpy.data.meshes.remove(old)
            out.append(f"{ob.name} {n0} -> {len(me.polygons)} faces")
        self.report({'INFO'}, "Mesh Reduce: " + "; ".join(out))
        return {'FINISHED'}


def _outer_border(loop):
    """Whether a border loop goes round its sheet (its flat area is most of the sheet's) rather than round a hole."""
    from mathutils import Vector
    c = sum((v.co for v in loop), Vector()) / len(loop)
    flat = sum(((a.co - c).cross(b.co - c) for a, b in zip(loop, loop[1:] + loop[:1])), Vector()).length / 2.0
    seen, todo, area = set(), [f for v in loop for f in v.link_faces], 0.0
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        area += f.calc_area()
        todo += [g for e in f.edges for g in e.link_faces if g not in seen]
    return area < 1.5 * flat


def fill_holes(bm, most, taut):
    """Close the holes with up to `most` border edges (not the outer border of an open sheet). Taut: triangles between
    the border's vertices; Faired: with new vertices 1 / sqrt 2 of a border edge apart, following the mesh round the hole (as many as Alias' on the
    test mesh).
    Returns (holes, triangles)."""
    bm.normal_update()
    loops = [lp for lp in hole_loops(bm, 1e9) if len(lp) <= most and not _outer_border(lp)]
    patches = []
    for lp in loops:
        B = np.array([v.co[:] for v in lp])
        edge = float(np.linalg.norm(B - np.roll(B, -1, axis=0), axis=1).mean())
        patches.append(patch_hole(bm, lp, 1e3 * float(np.ptp(B, axis=0).max()) if taut else edge / math.sqrt(2.0)))
    total = 0
    for P, tris, loop in patches:
        vs = list(loop) + [bm.verts.new(tuple(q)) for q in P[len(loop):]]
        for t in tris:
            try:
                bm.faces.new([vs[i] for i in t])
                total += 1
            except ValueError:
                pass
    bm.normal_update()
    return len(loops), total


class SURFCORE_OT_mesh_hole_fill(_MeshOp, bpy.types.Operator):
    """Mesh Hole Fill: close the holes with up to a number of border edges (Alias: Faired, 150)"""
    bl_idname = "surfcore.mesh_hole_fill"
    bl_label = "Mesh Hole Fill"
    quality: EnumProperty(name="Quality", default="FAIRED", items=[
        ("FAIRED", "Faired", "With new vertices, following the mesh round the hole (Alias' default)"),
        ("TAUT", "Taut", "Triangles between the border's vertices only")])
    max_sides: IntProperty(name="Maximum Hole Size", default=150, min=3, max=100000,
                           description="Border edges (Alias: 150)")

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        holes = tris = 0
        for ob in ms:
            try:
                h, t = _bm_apply(ob, lambda bm: fill_holes(bm, self.max_sides, self.quality == "TAUT"))
            except ValueError as e:
                self.report({'WARNING'}, f"Mesh Hole Fill: {ob.name}: {e}")
                continue
            holes, tris = holes + h, tris + t
        self.report({'INFO'}, f"Mesh Hole Fill: {holes} hole(s) closed, {tris} triangles")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Mesh Patch

def hole_loops(bm, hole_share=0.6):
    """The holes of the bmesh: border loops (BMVerts in the order their faces run along them) whose bounding box
    diagonal is under `hole_share` of the mesh's (the outer border of an open sheet is not a hole)."""
    from mathutils import Vector
    nxt = {}
    for e in bm.edges:
        if e.is_boundary and e.link_faces:
            a, b = _loop_dir(e)
            nxt[a] = b
    if not nxt:
        return []
    lo = Vector([min(v.co[i] for v in bm.verts) for i in range(3)])
    hi = Vector([max(v.co[i] for v in bm.verts) for i in range(3)])
    diag = (hi - lo).length
    loops, seen = [], set()
    for start in list(nxt):
        if start in seen:
            continue
        loop, v = [], start
        while v is not None and v not in seen:
            seen.add(v)
            loop.append(v)
            v = nxt.get(v)
        if v is not start or len(loop) < 3:
            continue                                     # not a simple loop (a bow tie): skipped
        l_lo = Vector([min(u.co[i] for u in loop) for i in range(3)])
        l_hi = Vector([max(u.co[i] for u in loop) for i in range(3)])
        if (l_hi - l_lo).length < hole_share * diag:
            loops.append(loop)
    return loops


def _rings(loop, depth):
    """The vertices up to `depth` edges away from the loop (the loop excluded)."""
    ring, front, seen = [], set(loop), set(loop)
    for _ in range(depth):
        nxt = set()
        for v in front:
            for e in v.link_edges:
                w = e.other_vert(v)
                if w not in seen:
                    seen.add(w)
                    nxt.add(w)
        ring += list(nxt)
        front = nxt
    return ring


def _cg(apply, b, x0, iters=2000, tol=1e-12):
    """Conjugate gradients for a symmetric positive definite operator `apply`."""
    x = x0.copy()
    r = b - apply(x)
    p = r.copy()
    rr = float((r * r).sum())
    if rr == 0.0:
        return x
    stop = tol * max(float((b * b).sum()), 1e-300)
    for _ in range(iters):
        Ap = apply(p)
        den = float((p * Ap).sum())
        if den == 0.0:
            break
        a = rr / den
        x += a * p
        r -= a * Ap
        rn = float((r * r).sum())
        if rn < stop:
            break
        p = r + (rn / rr) * p
        rr = rn
    return x


def _in_polygon(P, poly):
    """Which 2D points P (n, 2) lie inside the closed polygon poly (m, 2) (even-odd rule)."""
    x, y = P[:, 0][:, None], P[:, 1][:, None]
    a, b = poly, np.roll(poly, -1, axis=0)
    cond = (a[:, 1] > y) != (b[:, 1] > y)
    with np.errstate(divide='ignore', invalid='ignore'):
        xs = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return (cond & (x < xs)).sum(axis=1) % 2 == 1


def _dist_to_polygon(P, poly):
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    L2 = np.maximum((ab * ab).sum(axis=1), 1e-300)
    t = np.clip(((P[:, None, :] - a[None]) * ab[None]).sum(axis=2) / L2[None], 0.0, 1.0)
    q = a[None] + t[:, :, None] * ab[None]
    return np.sqrt(((P[:, None, :] - q) ** 2).sum(axis=2)).min(axis=1)


def patch_hole(bm, loop, size, depth=2):
    """Alias' Mesh Patch for one hole (object space; size = the tessellation size): triangles about `size` apart in
    the hole, on a quadratic fitted to the mesh round it, plus the harmonic correction that makes it meet the border
    exactly. Returns (positions (n, 3), triangles [(i, j, k)], the border's BMVerts for indices 0..len(loop)-1),
    wound like the mesh."""
    from mathutils.geometry import delaunay_2d_cdt
    from mathutils import Vector
    B = np.array([v.co[:] for v in loop])
    ring = _rings(loop, depth)
    R = np.array([v.co[:] for v in ring]) if ring else np.zeros((0, 3))
    c = B.mean(axis=0)
    nrm = Vector()
    for v in loop:
        for f in v.link_faces:
            nrm += f.normal * f.calc_area()
    if nrm.length < 1e-30:
        _u, _s, vt = np.linalg.svd(B - c)
        nrm = Vector(vt[2])
    n = np.array(nrm.normalized())
    u = np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    w = np.cross(n, u)
    F = np.stack([u, w, n])                          # rows: the patch frame (x, y, height)
    B2 = (B - c) @ F.T
    poly = B2[:, :2]
    # interior points: a triangular lattice `size` apart, inside the border and over half a step away from it
    lo, hi = poly.min(axis=0), poly.max(axis=0)
    dy = size * math.sqrt(3.0) / 2.0
    pts = []
    j = 0
    y = lo[1] + dy / 2.0
    while y < hi[1]:
        x0 = lo[0] + (size / 2.0 if j % 2 else 0.0)
        xs = np.arange(x0, hi[0], size)
        pts += [(x, y) for x in xs]
        y += dy
        j += 1
    Q = np.array(pts) if pts else np.zeros((0, 2))
    if len(Q):
        Q = Q[_in_polygon(Q, poly)]
    if len(Q):
        Q = Q[_dist_to_polygon(Q, poly) > 0.5 * size]
    nb = len(loop)
    V2 = [Vector(p) for p in poly] + [Vector(q) for q in Q]
    edges = [(i, (i + 1) % nb) for i in range(nb)]
    eps = 1e-9 * max(float((hi - lo).max()), 1e-30)
    vo, _eo, fo, orig, _oe, _of = delaunay_2d_cdt(V2, edges, [], 1, eps)
    idx = [o[0] if o else -1 for o in orig]
    if len(vo) != len(V2) or any(i < 0 for i in idx):
        raise ValueError("the hole's border folds over itself seen from its mean plane")
    tris = [tuple(idx[i] for i in f) for f in fo if len(f) == 3]
    # heights: a quadratic fitted to the border and the rings round it ...
    Fit = np.vstack([B2, (R - c) @ F.T]) if len(R) else B2
    X, Y, Z = Fit[:, 0], Fit[:, 1], Fit[:, 2]
    if len(Fit) >= 10:
        A = np.stack([np.ones_like(X), X, Y, X * X, X * Y, Y * Y], axis=1)
    else:
        A = np.stack([np.ones_like(X), X, Y], axis=1)
    coef = np.linalg.lstsq(A, Z, rcond=None)[0]
    P2 = np.vstack([poly, Q]) if len(Q) else poly.copy()

    def quad(P):
        x, y = P[:, 0], P[:, 1]
        M = np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], axis=1)[:, :len(coef)]
        return M @ coef
    h = quad(P2)
    # ... plus the harmonic function that is the border's residual on the border
    N = len(P2)
    resid = np.zeros(N)
    resid[:nb] = B2[:, 2] - h[:nb]
    E = set()
    for t in tris:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            E.add((min(a, b), max(a, b)))
    E = np.array(sorted(E)) if E else np.zeros((0, 2), int)
    free = np.ones(N, bool)
    free[:nb] = False
    if free.any() and len(E):
        fi = np.flatnonzero(free)
        pos = -np.ones(N, int)
        pos[fi] = np.arange(len(fi))
        deg = np.zeros(N)
        np.add.at(deg, E[:, 0], 1.0)
        np.add.at(deg, E[:, 1], 1.0)
        # L x = 0 on the free vertices, the border values known: (D - W)_ff x_f = W_fb x_b
        b = np.zeros(len(fi))
        for a_, c_ in ((E[:, 0], E[:, 1]), (E[:, 1], E[:, 0])):
            m = free[a_] & ~free[c_]
            np.add.at(b, pos[a_[m]], resid[c_[m]])
        ff = free[E[:, 0]] & free[E[:, 1]]
        Ea, Eb = pos[E[ff, 0]], pos[E[ff, 1]]
        dg = deg[fi]

        def apply(x):
            y = dg * x
            np.subtract.at(y, Ea, x[Eb])
            np.subtract.at(y, Eb, x[Ea])
            return y
        resid[fi] = _cg(apply, b, np.zeros(len(fi)))
    Z3 = h + resid
    Z3[:nb] = B2[:, 2]
    P3 = c + np.column_stack([P2, Z3]) @ F
    P3[:nb] = B
    # wind the triangles so they face like the mesh (the frame's height axis is the mesh's mean normal there)
    out = []
    for t in tris:
        a, b, cc = P2[t[0]], P2[t[1]], P2[t[2]]
        area = (b[0] - a[0]) * (cc[1] - a[1]) - (b[1] - a[1]) * (cc[0] - a[0])
        out.append(t if area > 0 else (t[0], t[2], t[1]))
    return P3, out, loop


def mesh_patch(ob, size, stitch=False, stitch_tol=0.0):
    """Mesh Patch on the holes of mesh object `ob` (size in object units). Stitch: the patches become part of the
    mesh (their border welded to the hole's within stitch_tol); otherwise a new mesh object holds them.
    Returns (holes patched, triangles, the patch object or None)."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.normal_update()
    loops = hole_loops(bm)
    patches = [patch_hole(bm, lp, size) for lp in loops]
    ntri = sum(len(t) for _p, t, _l in patches)
    new_ob = None
    if stitch:
        for P, tris, loop in patches:
            vs = list(loop) + [bm.verts.new(tuple(q)) for q in P[len(loop):]]
            for t in tris:
                try:
                    bm.faces.new([vs[i] for i in t])
                except ValueError:
                    pass
        if stitch_tol > 0.0:
            border = [v for P, _t, loop in patches for v in loop]
            bmesh.ops.remove_doubles(bm, verts=border, dist=stitch_tol)
        bm.normal_update()
        bm.to_mesh(ob.data)
        ob.data.update()
    elif patches:
        pb = bmesh.new()
        for P, tris, _loop in patches:
            vs = [pb.verts.new(tuple(q)) for q in P]
            for t in tris:
                pb.faces.new([vs[i] for i in t])
        me = bpy.data.meshes.new(ob.name + " patch")
        pb.to_mesh(me)
        pb.free()
        new_ob = bpy.data.objects.new(ob.name + " patch", me)
        new_ob.matrix_world = ob.matrix_world.copy()
        for col in ob.users_collection:
            col.objects.link(new_ob)
    bm.free()
    return len(patches), ntri, new_ob


class SURFCORE_OT_mesh_patch(_MeshOp, bpy.types.Operator):
    """Mesh Patch: fill the holes of the picked meshes following the curvature round them (Alias: the boundary must
    be closed)"""
    bl_idname = "surfcore.mesh_patch"
    bl_label = "Mesh Patch"
    tessellation_size: FloatProperty(name="Max Edge Length", default=0.01, min=1e-7, unit='LENGTH', precision=4,
                                     description="Distance between the patch's vertices (Alias: 10 mm)")
    stitch_patch: BoolProperty(name="Stitch Patch", default=False,
                               description="Make the patch part of the mesh (off: a new mesh)")
    stitch_tolerance: FloatProperty(name="Stitch Tolerance", default=0.0005, min=0.0, unit='LENGTH', precision=5,
                                    description="Border vertices closer than this are welded (Alias: 0.5 mm)")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "tessellation_size")
        col.prop(self, "stitch_patch")
        sub = col.row()
        sub.enabled = self.stitch_patch
        sub.prop(self, "stitch_tolerance")

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        out, made, total = [], [], 0
        for ob in ms:
            S = float(np.mean(ob.matrix_world.to_scale())) or 1.0
            try:
                nh, nt, new = mesh_patch(ob, self.tessellation_size / S, self.stitch_patch, self.stitch_tolerance / S)
            except ValueError as e:
                self.report({'WARNING'}, f"Mesh Patch: {ob.name}: {e}")
                continue
            total += nh
            out.append(f"{ob.name}: {nh} hole(s), {nt} triangles")
            if new is not None:
                made.append(new)
        if made:
            for o in context.selected_objects:
                o.select_set(False)
            for o in made:
                o.select_set(True)
            context.view_layer.objects.active = made[-1]
        self.report({'INFO'} if total else {'WARNING'},
                    "Mesh Patch: " + ("; ".join(out) if out else "no holes found"))
        return {'FINISHED'}


# --------------------------------------------------------------------------- Mesh Collar

def _resample_even(P, n):
    """n points evenly spaced along the polyline P (n, 3)."""
    P = np.asarray(P, dtype=np.float64)
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.linspace(0.0, d[-1], n)
    return np.column_stack([np.interp(t, d, P[:, i]) for i in range(3)]), d[-1]


def _near_border(bm, tree_pts, tol):
    """Share of the points lying within tol of a border edge of the bmesh."""
    border = [(e.verts[0].co, e.verts[1].co) for e in bm.edges if e.is_boundary]
    if not border:
        return 0.0
    A = np.array([a[:] for a, _b in border])
    B = np.array([b[:] for _a, b in border])
    AB = B - A
    L2 = np.maximum((AB * AB).sum(axis=1), 1e-300)
    hits = 0
    for p in tree_pts:
        t = np.clip(((p - A) * AB).sum(axis=1) / L2, 0.0, 1.0)
        d = np.linalg.norm(A + t[:, None] * AB - p, axis=1).min()
        hits += d <= tol
    return hits / max(len(tree_pts), 1)


def _periodic_grid_fit(G, spans_u, spans_v, p=3):
    """A surface periodic in u fitted to the closed grid G (n rows along u, the last equal to the first, m points
    across; even in u and in v): uniform periodic knots in u (spans_u spans), clamped uniform knots across."""
    from .curveedit import basis_matrix
    n, m = G.shape[0] - 1, G.shape[1]
    S = max(int(spans_u), p + 1)
    ku = [float(j) for j in range(-p, S + p + 1)]
    ss = np.arange(n) * S / n
    A = basis_matrix(ku, p, ss)
    F = A[:, :S].copy()
    F[:, :p] += A[:, S:S + p]                        # the wrapped CVs are the first p again
    sv = max(int(spans_v), 1)
    kv = [0.0] * (p + 1) + [j / sv for j in range(1, sv)] + [1.0] * (p + 1)
    B = basis_matrix(kv, p, np.linspace(0.0, 1.0, m))
    Q = np.linalg.lstsq(F, G[:n].reshape(n, -1), rcond=None)[0].reshape(S, m, 3)     # along u, each column
    R = np.stack([np.linalg.lstsq(B, Q[i], rcond=None)[0] for i in range(S)])         # across, each row
    R = np.concatenate([R, R[:p]], axis=0)
    nv = R.shape[1]
    return (p, p, ku, kv, S + p, nv, [tuple(map(float, q)) for row in R for q in row], None)


def mesh_collar(crv, meshes, width, spans=1, periodic=False):
    """Alias' Mesh Collar: a NURBS strip fitted to the meshes along the curve `crv` (world CurveT, a curve on the
    mesh or its border). From a border it runs `width` into the mesh; along an inner curve it is centred on it.
    u runs along the curve (degree 3, the curve's spans), v across (degree 3, `spans`); v = 0 is the curve for a
    border collar. The surface's normal follows the mesh's. Returns (surface, largest distance of the surface from
    the mesh, 'border' or 'centred')."""
    from . import sc
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    bm = _world_bmesh(bpy.context, meshes, evaluated=False)
    try:
        if not bm.faces:
            raise ValueError("the meshes have no faces")
        tree = BVHTree.FromBMesh(bm)
        su = max(1, len(set(crv[1])) - 1)
        n_along = max(8 * su + 1, 25)
        P, length = _resample_even(sc.curve_polyline(crv, 32), n_along)
        if length <= 0.0:
            raise ValueError("the curve has no length")
        closed = np.linalg.norm(P[0] - P[-1]) < 1e-6 * length
        T = np.gradient(P, axis=0)
        if closed:
            T[0] = T[-1] = P[1] - P[-2]
        T /= np.maximum(np.linalg.norm(T, axis=1), 1e-300)[:, None]
        X0, N0 = [], []
        for p in P:
            loc, nrm, _i, _d = tree.find_nearest(Vector(p))
            if loc is None:
                raise ValueError("the curve is not on the meshes")
            X0.append(np.array(loc))
            N0.append(np.array(nrm))
        X0, N0 = np.array(X0), np.array(N0)
        far = float(np.max(np.linalg.norm(X0 - P, axis=1)))
        if far > 0.25 * width:
            raise ValueError(f"the curve is {far:.4g} off the meshes: project it onto them first")
        border = _near_border(bm, X0, 1e-3 * width + 1e-6 * length) > 0.5
        B0 = np.cross(N0, T)
        B0 /= np.maximum(np.linalg.norm(B0, axis=1), 1e-300)[:, None]
        sign = 1.0
        if border:                                    # into the mesh: where a step stays a step
            votes = 0
            for x, b in zip(X0, B0):
                q = np.array(tree.find_nearest(Vector(x + 0.3 * width * b))[0])
                votes += 1 if np.linalg.norm(q - x) > 0.15 * width else -1
            sign = 1.0 if votes >= 0 else -1.0
        m = 4 * (spans + 3) + 1                        # points across

        def march(x, b, t, dist, steps):
            row = [x]
            ds = dist / steps
            for _ in range(steps):
                q, nrm, _i, _d = tree.find_nearest(Vector(row[-1] + ds * b))
                q, nrm = np.array(q), np.array(nrm)
                bn = np.cross(nrm, t)
                bn /= max(np.linalg.norm(bn), 1e-300)
                b = bn if bn @ b >= 0 else -bn
                row.append(q)
            return row
        rows = []
        for x, b, t in zip(X0, B0 * sign, T):
            if border:
                row = march(x, b, t, width, m - 1)
            else:
                half = (m - 1) // 2
                row = march(x, -b, t, 0.5 * width, half)[::-1] + march(x, b, t, 0.5 * width, half)[1:]
            rows.append(row)
        G = np.array(rows)                             # (n_along, m, 3)
        if closed:
            G[-1] = G[0]
        # the surface's normal (u x v) along the mesh's: else run u the other way
        i = n_along // 2
        j = m // 2
        du_ = G[i + 1, j] - G[i - 1, j]
        dv_ = G[i, j + 1] - G[i, j - 1]
        if np.cross(du_, dv_) @ N0[i] < 0:
            G = G[::-1]
        if periodic and closed:                        # Alias' Periodic: smooth across the seam
            S = _periodic_grid_fit(G, su, spans)
        else:
            pts = [tuple(map(float, q)) for row in G for q in row]
            S = sc.surface_fit_grid(pts, n_along, m, 3, 3, su, spans)
        # how far the surface is from the meshes
        ku, kv = S[2], S[3]
        uvs = [(ku[3] + (ku[-4] - ku[3]) * a, kv[3] + (kv[-4] - kv[3]) * b)
               for a in np.linspace(0, 1, 4 * n_along) for b in np.linspace(0, 1, 9)]
        Q = sc.surface_eval(S, uvs)[0]
        dev = max((Vector(q) - tree.find_nearest(Vector(q))[0]).length for q in Q)
        return S, dev, "border" if border else "centred"
    finally:
        bm.free()


def collar_build(spec, curves):
    """surftools._compute's part for tool MESHCOLLAR: (surface, note)."""
    meshes = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    if not meshes or any(m is None for m in meshes):
        raise ValueError("a mesh of the collar is missing")
    S, dev, kind = mesh_collar(curves[0], meshes, spec["width"], spec.get("spans", 1), spec.get("periodic", False))
    from .units import mm_per_unit
    k = mm_per_unit(bpy.context.scene)
    return S, f"Mesh Collar ({kind}): {dev * k:.4f} mm from the mesh at most"


class SURFCORE_OT_mesh_collar(bpy.types.Operator):
    """Mesh Collar: a NURBS collar fitted to the mesh along a border or a curve on the mesh (pick the curves and the
    meshes); it carries the mesh's tangent along the curve, to build further surfaces from"""
    bl_idname = "surfcore.mesh_collar"
    bl_label = "Mesh Collar"
    bl_options = {'REGISTER', 'UNDO'}
    width: FloatProperty(name="Width", default=0.025, min=1e-7, unit='LENGTH', precision=4,
                         description="The collar's width across the curve (Alias: 2.5 mm)")
    spans: IntProperty(name="Spans", default=1, min=1, max=50, description="Spans across the collar (Alias: 1)")
    periodic: BoolProperty(name="Periodic", default=False,
                           description="Alias' Periodic (off): a closed curve gives a periodic collar, smooth across "
                                       "its seam (off: open with the seam's edges meeting)")
    create_history: BoolProperty(name="Create History", default=True)
    auto_update: BoolProperty(name="Auto Update", default=True,
                              description="Alias' Auto Update (on): with history the collar is fitted again when its "
                                          "mesh changes (moved, or edited: on leaving Edit Mode)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .curves import is_sc_curve
        from .surftools import BUILD_KEY, make_or_update
        from . import REPORT_KEY
        sel = context.selected_objects
        curves = [o for o in sel if is_sc_curve(o)]
        meshes = _meshes(context)
        if not curves or not meshes:
            self.report({'INFO'}, "Mesh Collar: pick the curves on the mesh (or Mesh Boundaries' curves) and the mesh")
            return {'CANCELLED'}
        made = []
        for c in curves:
            spec = {"tool": "MESHCOLLAR", "curves": [c.name], "surfaces": [], "meshes": [m.name for m in meshes],
                    "width": self.width, "spans": self.spans, **({"periodic": True} if self.periodic else {}),
                    **({} if self.auto_update else {"auto_update": False})}
            try:
                ob = make_or_update(None, spec, c.name + " collar", c.users_collection)
            except ValueError as e:
                self.report({'WARNING'}, f"Mesh Collar: {c.name}: {e}")
                continue
            if not self.create_history:
                del ob[BUILD_KEY]
            made.append(ob)
        if not made:
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'INFO'}, "; ".join(str(o.get(REPORT_KEY, o.name)) for o in made))
        return {'FINISHED'}


# --------------------------------------------------------------------------- Mesh Positioning

def _region_verts(me):
    """Vertex indices of the faces selected in Edit Mode, or all when none (or all) are selected."""
    sel = [p for p in me.polygons if p.select]
    if not sel or len(sel) == len(me.polygons):
        return np.arange(len(me.vertices))
    return np.array(sorted({i for p in sel for i in p.vertices}))


def _target_tree(ob):
    """BVH tree (world space) of the destination: a mesh's selected faces (all when none), or a surface's display."""
    from mathutils.bvhtree import BVHTree
    from . import display_child, is_surface
    src = display_child(ob) if is_surface(ob) else ob
    if src is None or src.type != 'MESH':
        raise ValueError(f"{ob.name} is not a mesh or a surface")
    me = src.data
    sel = [p for p in me.polygons if p.select]
    polys = sel if sel and len(sel) < len(me.polygons) and src is ob else list(me.polygons)
    M = src.matrix_world
    V = [M @ v.co for v in me.vertices]
    return BVHTree.FromPolygons(V, [tuple(p.vertices) for p in polys])


def position_mesh(src, tree, iterations=5, cull_dist=2.0, cull_angle=30.0, translate=(True, True, True),
                  rotate=(True, True, True), pivot=None, samples_pct=1.0, min_samples=1000):
    """Alias' Mesh Positioning: the rigid move (a world matrix) that brings mesh object `src` (its selected faces'
    vertices, or all) onto the destination tree, point-to-plane ICP: each iteration pairs the samples with their
    closest destination points, drops pairs further than cull_dist x the mean distance and pairs whose normals differ
    by more than cull_angle (0 turns a cull off), and solves the small move; locked axes stay. pivot: the rotation
    centre (None: the samples' centre). Returns (matrix, mean distance before, after, pairs used)."""
    from mathutils import Matrix, Vector
    me = src.data
    idx = _region_verts(me)
    n_all = len(idx)
    n = min(n_all, max(min_samples, int(math.ceil(samples_pct / 100.0 * n_all))))
    if n < n_all:
        idx = np.random.default_rng(1).choice(idx, n, replace=False)
    Mw = src.matrix_world.copy()
    P0 = np.array([(Mw @ me.vertices[int(i)].co)[:] for i in idx])
    Nm = Mw.to_3x3().inverted().transposed()
    N0 = np.array([(Nm @ me.vertices[int(i)].normal).normalized()[:] for i in idx])
    c = np.array(pivot) if pivot is not None else P0.mean(axis=0)
    total = Matrix.Identity(4)
    cos_cut = math.cos(math.radians(cull_angle)) if cull_angle > 0 else -2.0
    free = [i for i, f in enumerate(tuple(rotate) + tuple(translate)) if f]
    first = None
    used = 0
    mean = 0.0
    for _it in range(max(1, iterations) + 1):
        R3 = np.array(total.to_3x3())
        t3 = np.array(total.translation)
        P = P0 @ R3.T + t3
        N = N0 @ R3.T
        Q = np.zeros_like(P)
        NQ = np.zeros_like(P)
        ok = np.ones(len(P), bool)
        for i, p in enumerate(P):
            loc, nrm, _f, _d = tree.find_nearest(Vector(p))
            if loc is None:
                ok[i] = False
                continue
            Q[i] = loc
            NQ[i] = nrm
        d = np.linalg.norm(P - Q, axis=1)
        mean = float(d[ok].mean()) if ok.any() else 0.0
        if first is None:
            first = mean
        if _it == max(1, iterations):
            break                                       # the last pass only measures
        keep = ok.copy()
        if cull_dist > 0 and mean > 0:
            keep &= d <= cull_dist * mean
        if cull_angle > 0:
            keep &= np.abs((N * NQ).sum(axis=1)) >= cos_cut
        used = int(keep.sum())
        if used < 6 or not free:
            break
        p, q, nq = P[keep], Q[keep], NQ[keep]
        A = np.hstack([np.cross(p - c, nq), nq])[:, free]
        b = ((q - p) * nq).sum(axis=1)
        x = np.zeros(6)
        x[free] = np.linalg.lstsq(A, b, rcond=None)[0]
        w, t = x[:3], x[3:]
        ang = float(np.linalg.norm(w))
        R = Matrix.Rotation(ang, 4, Vector(w / ang)) if ang > 1e-15 else Matrix.Identity(4)
        step = Matrix.Translation(Vector(c + t)) @ R @ Matrix.Translation(Vector(-c))
        total = step @ total
    return total, first, mean, used


class SURFCORE_OT_mesh_positioning(bpy.types.Operator):
    """Mesh Positioning: move a scanned mesh onto a destination mesh or surface where they match (pick the scan,
    then the destination; faces selected in Edit Mode on either limit the matching regions)"""
    bl_idname = "surfcore.mesh_positioning"
    bl_label = "Mesh Positioning"
    bl_options = {'REGISTER', 'UNDO'}
    iterations: IntProperty(name="Iterations", default=5, min=1, max=200, description="Alias: 5")
    cull_by_distance: BoolProperty(name="Cull by Mean Distance", default=True)
    cull_distance_factor: FloatProperty(name="Mean Distance Factor", default=2.0, min=1.0, max=100.0,
                                        description="Pairs further apart than this times the mean are left out "
                                                    "(Alias: 2)")
    cull_by_angle: BoolProperty(name="Cull by Normal Angle", default=True)
    cull_angle: FloatProperty(name="Normal Angle", default=30.0, min=0.1, max=180.0,
                              description="Pairs whose normals differ by more are left out (Alias: 30 degrees)")
    translate: BoolVectorProperty(name="Translate", size=3, default=(True, True, True), subtype='XYZ')
    rotate: BoolVectorProperty(name="Rotate", size=3, default=(True, True, True), subtype='XYZ')
    sampling_percent: FloatProperty(name="Sampling Percent", default=1.0, min=0.01, max=100.0,
                                    description="Share of the scan's vertices used (at least 1000; Alias: 1)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "iterations")
        row = col.row()
        row.prop(self, "cull_by_distance")
        sub = row.row()
        sub.enabled = self.cull_by_distance
        sub.prop(self, "cull_distance_factor", text="Factor")
        row = col.row()
        row.prop(self, "cull_by_angle")
        sub = row.row()
        sub.enabled = self.cull_by_angle
        sub.prop(self, "cull_angle", text="Angle")
        col.row().prop(self, "translate", toggle=True)
        col.row().prop(self, "rotate", toggle=True)
        col.prop(self, "sampling_percent")

    def execute(self, context):
        from . import is_surface
        dest = context.view_layer.objects.active
        scans = [o for o in _meshes(context) if o is not dest]
        if dest is None or not (dest.type == 'MESH' or is_surface(dest)) or not scans or not dest.select_get():
            self.report({'INFO'}, "Mesh Positioning: pick the scanned mesh, then the destination mesh or surface")
            return {'CANCELLED'}
        try:
            tree = _target_tree(dest)
        except ValueError as e:
            self.report({'WARNING'}, f"Mesh Positioning: {e}")
            return {'CANCELLED'}
        k = _mm(context, 1.0)
        out = []
        for src in scans:
            M, before, after, used = position_mesh(
                src, tree, self.iterations, self.cull_distance_factor if self.cull_by_distance else 0.0,
                self.cull_angle if self.cull_by_angle else 0.0, tuple(self.translate), tuple(self.rotate),
                samples_pct=self.sampling_percent)
            src.matrix_world = M @ src.matrix_world
            out.append(f"{src.name}: mean distance {before * k:.4f} -> {after * k:.4f} mm ({used} pairs)")
        context.view_layer.update()
        self.report({'INFO'}, "Mesh Positioning: " + "; ".join(out))
        return {'FINISHED'}


# --------------------------------------------------------------------------- theoretical intersection / edge reconstruct

FLANK_OUT = 3.0          # a flank is fitted from Radius to FLANK_OUT x Radius from the edge, along the section


def edge_stations(bm, tree, guide, step, radius, samples):
    """Sections of the (world, triangulated) bmesh across the guide curve every `step`: for each a tuple
    (theoretical point, feature point, flank direction A, flank direction B), or None where it found no edge. Each
    section is the mesh cut by the plane normal to the guide; the line through `samples` points of each flank
    (from radius to FLANK_OUT x radius either side of the guide point, along the section) is fitted; the lines'
    crossing is the theoretical point, the section's point closest to it the feature point."""
    from . import sc
    P, length = _resample_even(sc.curve_polyline(guide, 32), 3)
    n = int(min(2000, max(5, round(length / step) + 1)))
    P, length = _resample_even(sc.curve_polyline(guide, 32), n)
    T = np.gradient(P, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1), 1e-300)[:, None]
    from mathutils import Vector
    reach = FLANK_OUT * radius
    out = []
    for p, t in zip(P, T):
        near = tree.find_nearest_range(Vector(p), 1.5 * reach)
        segs = []
        d = float(t @ p)
        for _loc, _n, i, _dist in near:
            Tri = np.array([v.co[:] for v in bm.faces[i].verts])
            seg = _tri_plane_cut(Tri, t, d)
            if seg:
                segs.append(seg)
        lines = _chain(segs, 1e-7 * reach) if segs else []
        best = None
        for ln in lines:
            L = np.array(ln)
            if len(L) < 2:
                continue
            ab = np.diff(L, axis=0)
            l2 = np.maximum((ab * ab).sum(axis=1), 1e-300)
            u = np.clip(((p - L[:-1]) * ab).sum(axis=1) / l2, 0.0, 1.0)
            q = L[:-1] + u[:, None] * ab
            dist = np.linalg.norm(q - p, axis=1)
            i = int(np.argmin(dist))
            if best is None or dist[i] < best[0]:
                sl = np.concatenate([[0.0], np.cumsum(np.sqrt(l2))])
                best = (dist[i], L, sl, sl[i] + u[i] * math.sqrt(l2[i]))
        if best is None:
            out.append(None)
            continue
        _d, L, sl, s0 = best
        if s0 - reach < sl[0] - 1e-9 * reach or s0 + reach > sl[-1] + 1e-9 * reach:
            out.append(None)                                # the section is too short for the flanks
            continue

        def flank(a, b):
            ss = np.linspace(a, b, max(2, samples))
            F = np.column_stack([np.interp(ss, sl, L[:, j]) for j in range(3)])
            c = F.mean(axis=0)
            _u, _s, vt = np.linalg.svd(F - c)
            return c, vt[0]
        ca, da = flank(s0 - reach, s0 - radius)
        cb, db = flank(s0 + radius, s0 + reach)
        if abs(float(da @ db)) > math.cos(math.radians(3.0)):
            out.append(None)                                # the flanks are in line: no edge here
            continue
        # the lines' closest points (they lie in one plane: their crossing)
        w0 = ca - cb
        a_, b_, c_ = da @ da, da @ db, db @ db
        dd, e_ = da @ w0, db @ w0
        den = a_ * c_ - b_ * b_
        X = 0.5 * ((ca + (b_ * e_ - c_ * dd) / den * da) + (cb + (a_ * e_ - b_ * dd) / den * db))
        ua = ca - X
        ub = cb - X
        ua /= max(np.linalg.norm(ua), 1e-300)
        ub /= max(np.linalg.norm(ub), 1e-300)
        ab = np.diff(L, axis=0)
        l2 = np.maximum((ab * ab).sum(axis=1), 1e-300)
        u = np.clip(((X - L[:-1]) * ab).sum(axis=1) / l2, 0.0, 1.0)
        q = L[:-1] + u[:, None] * ab
        F = q[int(np.argmin(np.linalg.norm(q - X, axis=1)))]
        out.append((X, F, ua, ub))
    return out


def fit_curve_tol(points, degree, spans=None, tol=0.0):
    """Degree `degree` least-squares curve through the points: with `spans` given exactly those, else the fewest
    spans (up to 64) within tol. Returns (curve, largest deviation)."""
    from . import sc
    pts = [tuple(map(float, q)) for q in points]
    P = np.array(pts)

    def dev(c):
        Q = np.array(sc.curve_polyline(c, 64))
        return float(max(np.linalg.norm(Q - p, axis=1).min() for p in P))
    if spans is not None:
        c = sc.curve_fit(pts, degree, max(1, min(spans, len(pts) - degree)))
        return c, dev(c)
    best = None
    for su in range(1, max(1, min(64, len(pts) - degree)) + 1):
        c = sc.curve_fit(pts, degree, su)
        e = dev(c)
        best = (c, e)
        if e <= tol:
            break
    return best


def theoretical_edge(guide, meshes, step, radius, samples, degree, spans, tol):
    """The theoretical and feature curves along the guide (world CurveT): (theoretical curve, its deviation from
    the points, feature curve, stations used, stations, the stations' (X, F, ua, ub))."""
    from mathutils.bvhtree import BVHTree
    bm = _world_bmesh(bpy.context, meshes, evaluated=False)
    try:
        tree = BVHTree.FromBMesh(bm)
        st = edge_stations(bm, tree, guide, step, radius, samples)
    finally:
        bm.free()
    good = [x for x in st if x is not None]
    if len(good) < degree + 2:
        raise ValueError(f"an edge was found in {len(good)} of {len(st)} sections: put the guide curve along the "
                         "rounded edge, and Radius about the rounding's width")
    theo, dev = fit_curve_tol([g[0] for g in good], degree, spans, tol)
    feat, _dv = fit_curve_tol([g[1] for g in good], degree, spans, tol)
    return theo, dev, feat, len(good), len(st), good


def _guides_and_meshes(op, context):
    from .curves import is_sc_curve
    curves = [o for o in context.selected_objects if is_sc_curve(o)]
    meshes = _meshes(context)
    if not curves or not meshes:
        op.report({'INFO'}, f"{op.bl_label}: pick a curve along the rounded edge (a guide) and the mesh")
        return None, None
    return curves, meshes


def _select_made(context, made):
    for o in context.selected_objects:
        o.select_set(False)
    for o in made:
        o.select_set(True)
    context.view_layer.objects.active = made[-1]
    from . import remember_selection
    remember_selection(context.view_layer)


class SURFCORE_OT_mesh_theoretical(bpy.types.Operator):
    """Mesh Extract Theoretical Intersection: the sharp edge a rounded edge of a mesh (a scan) stands for, from a
    guide curve along it; also the feature curve (on the mesh, along the rounding)"""
    bl_idname = "surfcore.mesh_theoretical"
    bl_label = "Mesh Extract Theoretical Intersection"
    bl_options = {'REGISTER', 'UNDO'}
    radius: FloatProperty(name="Radius", default=0.02, min=1e-7, unit='LENGTH', precision=4,
                          description="Half width of the rounded zone left out of the flank fits (Alias: 20 mm)")
    samples: IntProperty(name="Samples", default=20, min=2, max=1000,
                         description="Points of each flank fitted per section (Alias: 20)")
    sampling_factor: FloatProperty(name="Sampling Factor", default=0.5, min=0.01, max=100.0,
                                   description="Sections every Sampling Factor x Radius along the guide (Alias: 0.5)")
    degree: IntProperty(name="Curve Degree", default=5, min=1, max=9, description="Alias: 5")
    rebuild: BoolProperty(name="Rebuild", default=False,
                          description="Exactly Spans spans (off: the fewest within the fit tolerance)")
    spans: IntProperty(name="Spans", default=2, min=1, max=64, description="Alias: 2")
    create_theoretical: BoolProperty(name="Theoretical Curve", default=True)
    create_feature: BoolProperty(name="Feature Curve", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .curveedit import new_curve
        from .units import mm_per_unit
        curves, meshes = _guides_and_meshes(self, context)
        if not curves:
            return {'CANCELLED'}
        k = mm_per_unit(context.scene)
        made, notes = [], []
        for g in curves:
            from .surftools import curve_world
            try:
                theo, dev, feat, ng, ns, _st = theoretical_edge(
                    curve_world(g), meshes, self.sampling_factor * self.radius, self.radius, self.samples,
                    self.degree, self.spans if self.rebuild else None, 0.01 / k)
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {g.name}: {e}")
                continue
            if self.create_theoretical:
                made.append(new_curve(context, g.name + " theoretical", theo))
            if self.create_feature:
                made.append(new_curve(context, g.name + " feature", feat))
            notes.append(f"{g.name}: {ng}/{ns} sections, {len(set(theo[1])) - 1} span(s), fit {dev * k:.4f} mm")
        if not made:
            return {'CANCELLED'}
        _select_made(context, made)
        self.report({'INFO'}, "Theoretical Intersection: " + "; ".join(notes))
        return {'FINISHED'}


class SURFCORE_OT_mesh_edge_reconstruct(bpy.types.Operator):
    """Mesh Edge Reconstruct: rebuild a rounded edge of a mesh (a scan) sharp, as a NURBS skin surface along each
    flank meeting at the theoretical intersection (pick a guide curve along the edge and the mesh)"""
    bl_idname = "surfcore.mesh_edge_reconstruct"
    bl_label = "Mesh Edge Reconstruct"
    bl_options = {'REGISTER', 'UNDO'}
    radius: FloatProperty(name="Radius", default=0.01, min=1e-7, unit='LENGTH', precision=4,
                          description="Half width of the rounded zone left out of the flank fits (Alias: 10 mm)")
    samples: IntProperty(name="Samples", default=20, min=2, max=1000, description="Alias: 20")
    cross_curve_distance: FloatProperty(name="Cross Curve Distance", default=0.005, min=1e-7, unit='LENGTH',
                                        precision=4, description="Sections every this far along the guide "
                                                                 "(Alias: 5 mm)")
    degree: IntProperty(name="Curve Degree", default=5, min=1, max=9, description="Alias: 5")
    rebuild: BoolProperty(name="Rebuild", default=True, description="Exactly Spans spans along (Alias: on)")
    spans: IntProperty(name="Spans", default=2, min=1, max=64, description="Alias: 2")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import create_cage, rebuild_display, sc
        from .curveedit import new_curve
        from .surftools import curve_world
        from .units import mm_per_unit
        curves, meshes = _guides_and_meshes(self, context)
        if not curves:
            return {'CANCELLED'}
        k = mm_per_unit(context.scene)
        made, notes = [], []
        for g in curves:
            try:
                theo, dev, _feat, ng, ns, st = theoretical_edge(
                    curve_world(g), meshes, self.cross_curve_distance, self.radius, self.samples, self.degree,
                    self.spans if self.rebuild else None, 0.01 / k)
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {g.name}: {e}")
                continue
            made.append(new_curve(context, g.name + " theoretical", theo))
            w = FLANK_OUT * self.radius
            su = len(set(theo[1])) - 1
            for side, j in (("A", 2), ("B", 3)):
                pts = [tuple(map(float, q)) for x in st for q in (x[0], x[0] + w * x[j])]
                try:
                    S = sc.surface_fit_grid(pts, len(st), 2, min(self.degree, len(st) - su), 1, su, 1)
                except ValueError as e:
                    self.report({'WARNING'}, f"{self.bl_label}: {g.name}: {e}")
                    continue
                ob = create_cage(g.name + " edge " + side, S, g.users_collection)
                rebuild_display(ob)
                made.append(ob)
            notes.append(f"{g.name}: {ng}/{ns} sections, fit {dev * k:.4f} mm")
        if not made:
            return {'CANCELLED'}
        _select_made(context, made)
        self.report({'INFO'}, "Mesh Edge Reconstruct: " + "; ".join(notes))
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
    from .borders import ray_cast
    hit, loc, _n, _i, ob, _m = ray_cast(context.scene, context.evaluated_depsgraph_get(), origin, direction)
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


def repair_mesh(V, T):
    """Mesh Repair's steps as Alias 2027.1 (alias_check/MESH_TOOLS_2027.md): duplicate and degenerate triangles deleted;
    at an edge with more than two triangles the surplus ones deleted (those with most open sides, then the last); a vertex
    where parts only touch doubled (the new one at the end); every part turned the way of its first triangle.
    Vertices that only deleted triangles used go as well. Returns (V, T, counts)."""
    V, T = np.asarray(V, float), np.asarray(T, int).reshape(-1, 3)
    n = {}

    def sides(T):
        e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
        u, inv, count = np.unique(np.sort(e, axis=1), axis=0, return_inverse=True, return_counts=True)
        return e, inv.reshape(-1), count, len(u)
    used0 = np.zeros(len(V), bool)
    used0[T.reshape(-1)] = True
    flat = (T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 2] == T[:, 0])
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    longest = np.max([((b - a) ** 2).sum(1), ((c - b) ** 2).sum(1), ((a - c) ** 2).sum(1)], axis=0)
    flat |= area <= 1e-7 * longest
    _, first = np.unique(np.sort(T, axis=1), axis=0, return_index=True)
    twice = np.ones(len(T), bool)
    twice[first] = False
    n["bad"] = int((flat | twice).sum())
    T = T[~(flat | twice)]
    # edges with more than two triangles
    n["fins"] = 0
    for _ in range(20):
        _e, inv, count, _m = sides(T)
        many = np.nonzero(count > 2)[0]
        if not len(many):
            break
        m = len(T)
        open_sides = (count[inv] == 1).reshape(3, m).sum(0)
        order = np.argsort(inv, kind="stable")
        starts = np.searchsorted(inv[order], many)
        drop = set()
        for k, at in zip(many, starts):
            fs = sorted({int(f) % m for f in order[at:at + count[k]]}, key=lambda f: (open_sides[f], f))
            drop.update(fs[2:])
        keep = np.ones(m, bool)
        keep[list(drop)] = False
        n["fins"] += len(drop)
        T = T[keep]
    # vertices where fans of triangles only touch
    n["vertices"] = 0
    if len(T):
        m = len(T)
        _e, inv, count, ne = sides(T)
        order = np.argsort(inv, kind="stable")
        at = np.concatenate([[0], np.cumsum(count)])
        # corners (3 per triangle) joined across every inner edge: what stays apart at one vertex are its fans
        parent = np.arange(3 * m)
        e0, e1 = order[at[:-1]][count == 2], order[at[:-1] + np.minimum(1, count - 1)][count == 2]

        def corner(h, v):
            f = h % m
            return 3 * f + np.argmax(T[f] == v[:, None], axis=1)
        E = np.sort(_e, axis=1)
        x = np.concatenate([corner(e0, E[e0, 0]), corner(e0, E[e0, 1])])
        y = np.concatenate([corner(e1, E[e0, 0]), corner(e1, E[e0, 1])])
        for _ in range(200):
            lo = np.minimum(parent[x], parent[y])
            new = parent.copy()
            np.minimum.at(new, x, lo)
            np.minimum.at(new, y, lo)
            new = new[new]
            if np.array_equal(new, parent):
                break
            parent = new
        C = T.reshape(-1).copy()
        roots = np.unique(parent)
        _, head = np.unique(C[roots], return_index=True)
        extra = np.ones(len(roots), bool)
        extra[head] = False
        extra = roots[extra]
        if len(extra):
            n["vertices"] = len(extra)
            at_new = np.full(3 * m, -1)
            at_new[extra] = len(V) + np.arange(len(extra))
            V = np.concatenate([V, V[C[extra]]])
            used0 = np.concatenate([used0, np.ones(len(extra), bool)])
            moved = at_new[parent] >= 0
            C[moved] = at_new[parent[moved]]
            T = C.reshape(-1, 3)
    # one direction per part, its first triangle's
    n["turned"] = 0
    if len(T):
        m = len(T)
        e, inv, count, _ne = sides(T)
        order = np.argsort(inv, kind="stable")
        at = np.concatenate([[0], np.cumsum(count)])[:-1][count == 2]
        h0, h1 = order[at], order[at + 1]
        same = e[h0, 0] == e[h1, 0]
        if same.any():
            near = [[] for _ in range(m)]
            for f, g, q in zip((h0 % m).tolist(), (h1 % m).tolist(), same.tolist()):
                near[f].append((g, q))
                near[g].append((f, q))
            turn = [None] * m
            for f in range(m):
                if turn[f] is not None:
                    continue
                turn[f], stack = False, [f]
                while stack:
                    x = stack.pop()
                    for g, q in near[x]:
                        if turn[g] is None:
                            turn[g] = turn[x] != q
                            stack.append(g)
            turn = np.array(turn, bool)
            n["turned"] = int(turn.sum())
            T = np.where(turn[:, None], T[:, [0, 2, 1]], T)
    used = np.zeros(len(V), bool)
    used[T.reshape(-1)] = True
    keep = used | ~used0
    return V[keep], (np.cumsum(keep) - 1)[T], n


class SURFCORE_OT_mesh_repair(_MeshOp, bpy.types.Operator):
    """Mesh Repair: delete duplicate, degenerate and surplus triangles, part vertices where pieces only touch, and turn
    every part one way (Alias' Repair All)"""
    bl_idname = "surfcore.mesh_repair"
    bl_label = "Mesh Repair"

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        out = []
        for ob in ms:
            if any(len(p.vertices) != 3 for p in ob.data.polygons):
                _bm_apply(ob, lambda bm: bmesh.ops.triangulate(bm, faces=bm.faces))
            V = np.zeros(3 * len(ob.data.vertices), np.float32)
            T = np.zeros(3 * len(ob.data.polygons), np.int32)
            ob.data.vertices.foreach_get("co", V)
            ob.data.polygons.foreach_get("vertices", T)
            V2, T2, n = repair_mesh(V.reshape(-1, 3), T.reshape(-1, 3))
            if any(n.values()):
                me = bpy.data.meshes.new(ob.data.name)
                me.from_pydata(V2.tolist(), [], T2.tolist())
                for m in ob.data.materials:
                    me.materials.append(m)
                if len(ob.data.polygons) and ob.data.polygons[0].use_smooth:
                    me.shade_smooth()
                old, name = ob.data, ob.data.name
                ob.data = me
                if old.users == 0:
                    bpy.data.meshes.remove(old)
                    me.name = name
            out.append(f"{ob.name}: {n['bad']} bad and {n['fins']} surplus triangles deleted, {n['vertices']} vertices "
                       f"parted, {n['turned']} triangles turned")
        self.report({'INFO'}, "Mesh Repair: " + "; ".join(out))
        return {'FINISHED'}


class SURFCORE_OT_mesh_offset(_MeshOp, bpy.types.Operator):
    """Mesh Offset: each picked mesh moved along its vertex normals, as a solid or as a mesh of its own (Alias: solid,
    10 mm, to the side the triangles face away from)"""
    bl_idname = "surfcore.mesh_offset"
    bl_label = "Mesh Offset"
    distance: FloatProperty(name="Distance", default=0.01, unit='LENGTH',
                            description="To the side the triangles face away from; negative: the other (Alias: 10 mm)")
    output: EnumProperty(name="Output", default="SOLID", items=[
        ("SOLID", "Solid", "The mesh, its offset turned round and walls along the borders, closed (Alias' default)"),
        ("OFFSET", "Offset", "The offset alone")])

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        made = []
        for ob in ms:
            V, T, _border = _arrays(ob)
            if not len(T):
                continue
            k = self.distance / (float(np.mean(ob.matrix_world.to_scale())) or 1.0)
            W = V - k * edge_normals(V, T)
            if self.output == "SOLID":
                n = len(V)
                E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
                code, back = E[:, 0] * n + E[:, 1], E[:, 1] * n + E[:, 0]
                B = E[~np.isin(code, back)]
                a, b = B[:, 0], B[:, 1]
                F = np.concatenate([T, T[:, ::-1] + n, np.stack([b, a, a + n], axis=1),
                                    np.stack([a + n, b + n, b], axis=1)])
                P = np.concatenate([V, W])
            else:
                P, F = W, T
            me = bpy.data.meshes.new("MeshOffset")
            me.from_pydata(P.tolist(), [], F.tolist())
            me.update()
            new = bpy.data.objects.new("MeshOffset", me)
            new.matrix_world = ob.matrix_world.copy()
            for c in ob.users_collection:
                c.objects.link(new)
            made.append(new)
        if not made:
            self.report({'WARNING'}, "Mesh Offset: the picked meshes have no faces")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        self.report({'INFO'}, f"Mesh Offset: {len(made)} mesh(es), {_mm(context, self.distance):.3f} mm")
        return {'FINISHED'}


class SURFCORE_OT_mesh_stitch(_MeshOp, bpy.types.Operator):
    """Mesh Stitch: close gaps between borders up to the tolerance (Alias: 0.5 mm): vertices welded, or put into the
    border edge opposite"""
    bl_idname = "surfcore.mesh_stitch"
    bl_label = "Mesh Stitch"
    tolerance: FloatProperty(name="Tolerance", default=0.0005, min=0.0, unit='LENGTH', precision=5)

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        total = added = 0
        for ob in ms:
            tol = self.tolerance / (float(np.mean(ob.matrix_world.to_scale())) or 1.0)
            w, n = _bm_apply(ob, lambda bm: stitch_borders(bm, tol, tol))
            total += w
            added += n
        self.report({'INFO'}, f"Mesh Stitch: {total} vertices welded, {added} put into a border edge opposite")
        return {'FINISHED'}


class SURFCORE_OT_mesh_reverse(_MeshOp, bpy.types.Operator):
    """Reverse Mesh Orientation: flip the normals of the picked meshes"""
    bl_idname = "surfcore.mesh_reverse"
    bl_label = "Reverse Mesh Orientation"
    component: BoolProperty(name="Reverse Component", default=False, options={'SKIP_SAVE'},
                            description="Only the connected parts with faces selected in Edit Mode (Alias' Reverse Component)")

    def execute(self, context):
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        n = 0
        for ob in ms:
            def fn(bm):
                faces = list(bm.faces)
                if self.component:
                    seen = {f for f in bm.faces if f.select}
                    stack = list(seen)
                    while stack:
                        for e in stack.pop().edges:
                            for g in e.link_faces:
                                if g not in seen:
                                    seen.add(g)
                                    stack.append(g)
                    faces = list(seen)
                bmesh.ops.reverse_faces(bm, faces=faces)
                return len(faces)
            n += _bm_apply(ob, fn)
        if not n:
            self.report({'WARNING'}, "Reverse Component: select a face of the component in Edit Mode first")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Reverse Mesh Orientation: {n} triangles")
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
    surfaces (a degree 1 curve on each mesh, a curve on surface on each surface)"""
    bl_idname = "surfcore.mesh_intersect"
    bl_label = "Mesh Intersect"
    bl_options = {'REGISTER', 'UNDO'}
    smooth: BoolProperty(name="Smooth (degree 3)", default=False)

    @staticmethod
    def _on_mesh(context, lines, m, tol):
        """The lines that lie on mesh m (several meshes crossed with surfaces)."""
        from mathutils import Vector
        Mi = m.matrix_world.inverted()
        out = []
        for P in lines:
            p = Vector(tuple(map(float, 0.5 * (P[0] + P[1]))))
            ok, co, _n, _i = m.closest_point_on_mesh(Mi @ p)
            if ok and (m.matrix_world @ co - p).length <= 100.0 * tol:
                out.append(P)
        return out

    def execute(self, context):
        from . import sc
        from .curveedit import _select, new_curve
        from . import display_child, is_surface
        from .importing import GROUP_KEY, _parent
        from .surfedit import _make_cos, sworld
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
        lines = []
        for line in _chain(segs, 1e-6 * scale):
            ded = [line[0]]
            for p in line[1:]:                        # segments meeting at a triangle edge repeat a point
                if np.linalg.norm(p - ded[-1]) > 1e-9 * scale:
                    ded.append(p)
            if len(ded) >= 2:
                lines.append(np.array(ded))
        made, on_srf = [], []
        for m in ms:                                  # Alias: the curve once on each mesh, each in a group `isect`
            mine = lines if len(ms) == 2 and not srfs else self._on_mesh(context, lines, m, 1e-6 * scale)
            if not mine:
                continue
            group = bpy.data.objects.new("isect", None)
            group.empty_display_size = 0.0
            group[GROUP_KEY] = True
            (list(m.users_collection) or [context.scene.collection])[0].objects.link(group)
            for P in mine:
                pts = [tuple(map(float, p)) for p in P]
                if self.smooth and len(pts) >= 8:
                    crv = sc.curve_fit(pts, 3, max(2, min(64, len(pts) // 4)))
                else:                                 # as Alias: degree 1 through every crossed edge, knots 0, 1, 2 ...
                    n = len(pts)
                    crv = (1, [0.0] + [float(i) for i in range(n)] + [float(n - 1)], pts, None)
                ob = new_curve(context, "meshCrv", crv, m)
                _parent(ob, group)
                made.append((m, ob))
        for so in srfs:                               # and a curve on surface on each surface
            S = sworld(so)
            for P in lines:
                near = [sc.surface_closest(S, tuple(map(float, p))) for p in P]
                if len(srfs) > 1 and max(c[2] for c in near) > 0.02 * scale:      # it lies on another surface
                    continue
                uv = [(float(c[0]), float(c[1])) for c in near]
                on_srf.append(_make_cos(context, f"{so.name}_isect", sc.surface_eval(S, uv)[0], uv, so))
        _select(context, [ob for m, ob in made if m == made[0][0]] if made else on_srf)
        self.report({'INFO'}, f"Mesh Intersect: {len(lines)} crossing(s), {len(made)} curve(s) on meshes"
                              + (f", {len(on_srf)} on surfaces" if on_srf else ""))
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
    all_cut, missed, nudged = [], 0, []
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
            q = loc.lerp(bm.faces[i].calc_center_median(), 1e-5)
            moved.append(q)
            if (q - p).length > 0.0:
                nudged.append((q, p.copy()))
        pts = moved
        cr, lost = _trace(bm, tree, pts, 3.7e-9 * size)
        cut, miss = _cut_in(bm, cr, closed)
        all_cut += cut
        missed += miss + lost
    # the vertices made at the nudged points go back onto the curve's own points (Alias: exactly on the curve)
    if nudged:
        from mathutils.kdtree import KDTree
        bm.verts.index_update()
        bm.verts.ensure_lookup_table()
        kd = KDTree(len(bm.verts))
        for v in bm.verts:
            kd.insert(v.co, v.index)
        kd.balance()
        for q, p in nudged:
            _co, i, dist = kd.find(q)
            if i is not None and dist <= 4.0 * (q - p).length:
                bm.verts[i].co = p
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
        out, bad, split = [], 0, []
        for m in ms:
            n0, n1, ne, missed = mesh_cut(m, lines)
            bad += missed
            out.append(f"{m.name}: {n0} -> {n1} components")
            if n1 > 1:
                split.append(m.name)
        # Alias 2027.1: the curves on the mesh are used up (deleted with their group); nothing stays picked
        _delete_curves(cs)
        for o in context.selected_objects:
            o.select_set(False)
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'WARNING'} if bad else {'INFO'}, "Mesh Cut: " + "; ".join(out)
                    + (f" ({bad} pieces of the curves are not on the mesh)" if bad else ""))
        # then, as Alias: "There are N components. Select components to subset the mesh." (Keep / Discard /
        # Divide); only when run from the UI, not on redo or from scripts
        if split and self.options.is_invoke and not self.options.is_repeat:
            _start_components_step(context, split[0])
        return {'FINISHED'}


def _delete_curves(cs):
    from .curves import _display_child
    for c in cs:
        try:
            d = _display_child(c)
        except ReferenceError:
            continue
        group = c.parent
        for o in ([d] if d is not None else []) + [c]:
            data = o.data
            bpy.data.objects.remove(o)
            if data is not None and data.users == 0 and isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
        if group is not None and group.type == 'EMPTY' and group.name.split(".")[0] == "isect" and not group.children:
            bpy.data.objects.remove(group)


# --------------------------------------------------------------------------- Mesh Cut: the components step

def face_components(me):
    """Each polygon's component (connected through shared vertices) as 0 .. n-1, and n."""
    parent = list(range(len(me.vertices)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for p in me.polygons:
        vs = p.vertices
        r0 = find(vs[0])
        for v in vs[1:]:
            r = find(v)
            if r != r0:
                parent[r] = r0
    ids, out = {}, []
    for p in me.polygons:
        out.append(ids.setdefault(find(p.vertices[0]), len(ids)))
    return out, len(ids)


def components_at(ob, points):
    """The components of mesh object `ob` under the world points (the nearest face of each)."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    me = ob.data
    labels, _n = face_components(me)
    tree = BVHTree.FromPolygons([v.co[:] for v in me.vertices], [list(p.vertices) for p in me.polygons])
    Mi = ob.matrix_world.inverted()
    picked = set()
    for p in points:
        _loc, _nrm, i, _d = tree.find_nearest(Mi @ Vector(p))
        if i is not None:
            picked.add(labels[i])
    return picked, labels


def mesh_subset_components(context, ob, points, action):
    """Alias' Mesh Cut, after the cut: the components under the world points are kept (KEEP: the rest deleted),
    deleted (DISCARD) or moved into a new mesh "subset" (DIVIDE). Returns (components picked, components, the new
    object or None)."""
    picked, labels = components_at(ob, points)
    if not picked:
        raise ValueError("no component picked")
    n = len(set(labels))
    inside = [i for i, c in enumerate(labels) if c in picked]
    outside = [i for i, c in enumerate(labels) if c not in picked]

    def drop(mesh, faces):
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in faces], context='FACES')
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
    new = None
    if action == "DIVIDE":
        from .groups import alias_name
        me2 = ob.data.copy()
        drop(me2, outside)
        new = bpy.data.objects.new(alias_name("subset"), me2)
        me2.name = new.name
        for c in ob.users_collection:
            c.objects.link(new)
        new.matrix_world = ob.matrix_world.copy()
        drop(ob.data, inside)
    elif action == "KEEP":
        drop(ob.data, outside)
    else:
        drop(ob.data, inside)
    return len(picked), n, new


SUBSET_ACTIONS = [("KEEP", "Keep", "Keep the picked components, delete the rest"),
                  ("DISCARD", "Discard", "Delete the picked components"),
                  ("DIVIDE", "Divide", "The picked components become a new mesh (Alias: \"subset\")")]
CUTSTEP = {"op": None}


def _start_components_step(context, name):
    win = context.window
    area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else \
        next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None) if win else None
    if area is None:
        return

    def run():
        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        try:
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.surfcore.mesh_cut_components('INVOKE_DEFAULT', mesh=name)
        except (RuntimeError, ReferenceError, TypeError):
            pass
        return None
    bpy.app.timers.register(run, first_interval=0.05)


def _step_buttons(context, region, area):
    """[(label, action, x, y, w, h)] at the bottom right of the view (as Trim's)."""
    s = context.preferences.system.ui_scale
    w, h, gap = int(64 * s), int(24 * s), int(6 * s)
    right = region.width - int(12 * s)
    for r in area.regions:
        if r.type == 'UI' and r.width > 1 and area.spaces.active.show_region_ui:
            right -= r.width
    x = right - 3 * (w + gap) + gap
    out = []
    for act, label, _d in SUBSET_ACTIONS:
        out.append((label, act, x, int(14 * s), w, h))
        x += w + gap
    return out


def _draw_step_view():
    op = CUTSTEP["op"]
    if op is None:
        return
    try:
        tris = op.picked_tris()
    except ReferenceError:
        return
    if not tris:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    b = batch_for_shader(sh, 'TRIS', {"pos": tris})
    sh.uniform_float("color", (1.0, 0.9, 0.1, 0.4))
    b.draw(sh)
    gpu.state.blend_set('NONE')


def _draw_step_pixel():
    op = CUTSTEP["op"]
    context = bpy.context
    if op is None or context.area != op.area or context.region is None:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    scale = context.preferences.system.ui_scale
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    blf.size(0, 11 * scale)
    en = bool(op.picks)
    for label, act, x, y, w, h in _step_buttons(context, context.region, op.area):
        hi = en and act == "KEEP"
        col = (0.26, 0.6, 0.86, 1.0) if hi else ((0.88, 0.88, 0.88, 1.0) if en else (0.62, 0.62, 0.62, 1.0))
        b = batch_for_shader(sh, 'TRIS', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)]})
        sh.uniform_float("color", col)
        b.draw(sh)
        tw, th = blf.dimensions(0, label)
        blf.position(0, x + (w - tw) / 2, y + (h - th) / 2 + 1, 0)
        blf.color(0, *((1, 1, 1, 1) if hi else ((0.1, 0.1, 0.1, 1) if en else (0.4, 0.4, 0.4, 1))))
        blf.draw(0, label)
    gpu.state.blend_set('NONE')


_step_handles = []


def _step_overlay(on):
    global _step_handles
    if on and not _step_handles:
        _step_handles = [bpy.types.SpaceView3D.draw_handler_add(_draw_step_view, (), 'WINDOW', 'POST_VIEW'),
                         bpy.types.SpaceView3D.draw_handler_add(_draw_step_pixel, (), 'WINDOW', 'POST_PIXEL')]
    elif not on and _step_handles:
        bpy.types.SpaceView3D.draw_handler_remove(_step_handles[0], 'WINDOW')
        bpy.types.SpaceView3D.draw_handler_remove(_step_handles[1], 'WINDOW')
        _step_handles = []


class SURFCORE_OT_mesh_cut_components(bpy.types.Operator):
    """Mesh Cut, after the cut (Alias): click the components, then Keep / Discard / Divide (Enter: Keep;
    Shift+click un-picks; Esc or right-click: leave them as they are)"""
    bl_idname = "surfcore.mesh_cut_components"
    bl_label = "Mesh Cut Components"
    bl_options = {'REGISTER', 'UNDO'}
    mesh: bpy.props.StringProperty(name="Mesh", options={'HIDDEN', 'SKIP_SAVE'})
    points: bpy.props.StringProperty(name="Points", options={'HIDDEN', 'SKIP_SAVE'},
                                     description="The clicked world points (JSON)")
    action: bpy.props.EnumProperty(name="Action", items=SUBSET_ACTIONS, default="KEEP")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        ob = bpy.data.objects.get(self.mesh)
        try:
            pts = json.loads(self.points or "[]")
        except ValueError:
            pts = []
        if ob is None or ob.type != 'MESH' or not pts:
            self.report({'INFO'}, "Mesh Cut: click the components to keep, discard or divide")
            return {'CANCELLED'}
        try:
            k, n, new = mesh_subset_components(context, ob, pts, self.action)
        except ValueError as e:
            self.report({'WARNING'}, f"Mesh Cut: {e}")
            return {'CANCELLED'}
        for o in context.selected_objects:          # Alias: nothing is picked afterwards
            o.select_set(False)
        from . import remember_selection
        remember_selection(context.view_layer)
        what = {"KEEP": "kept", "DISCARD": "discarded", "DIVIDE": f"divided into {new.name}" if new else "divided"}
        self.report({'INFO'}, f"Mesh Cut: {k} of {n} components {what[self.action]}")
        return {'FINISHED'}

    # ---- the click step
    def picked_tris(self):
        ob = bpy.data.objects.get(self.mesh)
        if ob is None or not self.picks:
            return []
        if self._tris is None:
            M = ob.matrix_world
            me = ob.data
            V = [M @ v.co for v in me.vertices]
            out = []
            for p, c in zip(me.polygons, self.labels):
                if c in self.picks:
                    vs = p.vertices
                    for j in range(1, len(vs) - 1):
                        out += [V[vs[0]][:], V[vs[j]][:], V[vs[j + 1]][:]]
            self._tris = out
        return self._tris

    def invoke(self, context, event):
        ob = bpy.data.objects.get(self.mesh)
        if ob is None or ob.type != 'MESH' or CUTSTEP["op"] is not None or context.area is None:
            return {'CANCELLED'}
        self.labels, self.n = face_components(ob.data)
        if self.n < 2:
            return {'CANCELLED'}
        self.picks, self.pts, self._tris, self.area = {}, [], None, context.area
        CUTSTEP["op"] = self
        _step_overlay(True)
        self._prompt(context)
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _prompt(self, context):
        context.workspace.status_text_set(
            f"Mesh Cut: there are {self.n} components. Select components to subset the mesh "
            "(click picks, Shift+click un-picks), then Keep / Discard / Divide (Enter: Keep; Esc: leave them)")

    def _end(self, context):
        CUTSTEP["op"] = None
        _step_overlay(False)
        context.workspace.status_text_set(None)
        if self.area is not None:
            self.area.tag_redraw()

    def modal(self, context, event):
        if context.area is not None:
            context.area.tag_redraw()
        if CUTSTEP["op"] is not self:            # ended elsewhere (another start, a reload)
            return {'CANCELLED'}
        if bpy.data.objects.get(self.mesh) is None:
            self._end(context)
            return {'CANCELLED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._end(context)
            return {'CANCELLED'}
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS' and self.picks:
            return self._apply(context, "KEEP")
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and context.area == self.area:
            region = next((r for r in self.area.regions if r.type == 'WINDOW'), None)
            if region is None:
                return {'PASS_THROUGH'}
            mx, my = event.mouse_x - region.x, event.mouse_y - region.y
            if not (0 <= mx < region.width and 0 <= my < region.height):
                return {'PASS_THROUGH'}
            for label, act, x, y, w, h in _step_buttons(context, region, self.area):
                if x <= mx <= x + w and y <= my <= y + h:
                    return self._apply(context, act) if self.picks else {'RUNNING_MODAL'}
            hit = self._hit(context, region, (mx, my))
            if hit is not None:
                c, p = hit
                if event.shift:
                    self.picks.pop(c, None)
                else:
                    self.picks[c] = p
                self._tris = None
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def _hit(self, context, region, mouse):
        """(component, world point) of the mesh under the mouse, or None."""
        from bpy_extras import view3d_utils
        ob = bpy.data.objects.get(self.mesh)
        rv3d = self.area.spaces.active.region_3d
        origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
        direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
        Mi = ob.matrix_world.inverted()
        o, d = Mi @ origin, (Mi.to_3x3() @ direction).normalized()
        from mathutils.bvhtree import BVHTree
        me = ob.data
        tree = BVHTree.FromPolygons([v.co[:] for v in me.vertices], [list(p.vertices) for p in me.polygons])
        loc, _n, i, _dist = tree.ray_cast(o, d)
        if i is None:
            return None
        return self.labels[i], tuple(ob.matrix_world @ loc)

    def _apply(self, context, act):
        self._end(context)
        self.action = act
        self.points = json.dumps([list(p) for p in self.picks.values()])
        return self.execute(context)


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
        for ob in ms:                           # Alias 2027.1: the meshes are no longer picked afterwards
            ob.select_set(False)
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Mesh Weld Vertices: {total} vertices merged")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mesh_intersect, SURFCORE_OT_mesh_cut, SURFCORE_OT_mesh_cut_components, SURFCORE_OT_mesh_weld_vertices, SURFCORE_OT_nurbs_to_mesh, SURFCORE_OT_subdiv_to_mesh, SURFCORE_OT_disp_map_to_mesh, SURFCORE_OT_mesh_subset, SURFCORE_OT_mesh_boundaries,
           SURFCORE_OT_mesh_project_curve, SURFCORE_OT_mesh_project_normal, SURFCORE_OT_cloud_to_mesh,
           SURFCORE_OT_mesh_smooth, SURFCORE_OT_mesh_reduce,
           SURFCORE_OT_mesh_hole_fill, SURFCORE_OT_mesh_patch, SURFCORE_OT_mesh_collar, SURFCORE_OT_mesh_positioning, SURFCORE_OT_mesh_theoretical,
           SURFCORE_OT_mesh_edge_reconstruct, SURFCORE_OT_mesh_bridge, SURFCORE_OT_mesh_bridge_click,
           SURFCORE_OT_mesh_bridge_reset, SURFCORE_OT_mesh_repair, SURFCORE_OT_mesh_offset, SURFCORE_OT_mesh_stitch,
           SURFCORE_OT_mesh_reverse)


_handle = None


def register():
    from .prompts import PICKS, prepare
    from .units import real_lengths
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c.bl_idname in PICKS else real_lengths(c))   # length options in real units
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
