# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh palette (Alias, last priority): mostly Blender's own mesh functions with Alias' names and defaults.

    NURBS to Mesh        the picked surfaces (trimmed) as meshes within a tolerance and an edge length, a stitched
                         shell as one mesh (meshtess.py)
    Cloud to Mesh        point clouds to meshes (Delaunay in the cloud's best-fit plane; clouds it does not show whole, closed
                         bodies, flanges, from every point's neighbours; Alias' edge length limit, hole filling, vertex
                         tolerance; the triangles always face one way)
    Subdiv to Mesh       meshes with a Subdivision Surface modifier (Blender's subdivision objects) as a mesh
                         subdivided Subdivision Levels times (Alias: 3), in triangles
    Mesh Subset          moves the faces selected in Edit Mode into a mesh of their own
    Mesh Project Curve   picked curves projected onto the picked mesh along the view: degree 1 curves on the mesh
                         (a vertex at every crossed triangle edge, ends clipped at the border; Alias 2027.1)
    Mesh Project Normal  picked curves projected perpendicular onto the picked meshes: degree 1 curves on the mesh
                         (vertices at the closest points and at every crossed triangle edge), with history
    Mesh Boundaries      the open borders of the picked meshes as curves
    Mesh Smooth          Laplacian smoothing (Alias: 4 iterations, borders fixed)
    Mesh Reduce          fewer triangles (Alias: to 75 %)
    Mesh Hole Fill       closes holes up to a number of border edges
    Mesh Patch           in meshpatch.py: the section under a profile on one side of a hole carried over to the other (Alias);
                         or whole holes (Surfcore's own)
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

from . import meshedge, meshpatch, meshposition, meshselect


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
        """The picked meshes that have faces, with a message about what is missing."""
        ms = _meshes(context)
        if not ms:
            self.report({'INFO'}, f"{self.bl_label}: pick one or more meshes")
        ms = list({o.data: o for o in reversed(ms)}.values())[::-1]      # objects that share a mesh: it is changed once
        bare = [o.name for o in ms if not len(o.data.polygons)]
        if bare:
            self.report({'WARNING'}, f"{self.bl_label}: no faces in " + ", ".join(bare))
        return [o for o in ms if len(o.data.polygons)]


def _bm_apply(ob, fn):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    res = fn(bm)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return res


def _in_world(ob, length, fn):
    """Run fn(bmesh, length) on an object's mesh with a world length: scaled for an evenly scaled object, else on the mesh
    moved into world space and back."""
    M = ob.matrix_world
    s = np.abs(np.array(M.to_scale()))

    def run(bm):
        if s.min() <= 0.0 or s.max() - s.min() < 1e-5 * s.max():
            return fn(bm, length / (float(s.mean()) or 1.0))
        bm.transform(M)
        r = fn(bm, length)
        bm.transform(M.inverted())
        return r
    return _bm_apply(ob, run)


def stitch_borders(bm, weld, tol, parts_only=False, only=None):
    """Close gaps between borders as Alias 2027.1 (alias_check/MESH_TOOLS_2027.md): border vertices within `weld` of an
    earlier one become that one; then a border vertex within `tol` of another border edge is put into that edge (the later
    part moves onto the earlier one). `parts_only`: only between different parts of the mesh; `only`:
    the numbers of the vertices whose borders count.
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
    border = [v for v in bm.verts if v.is_boundary and (only is None or v.index in only)]
    rim = {e for e in bm.edges if e.is_boundary and (only is None or all(v.index in only for v in e.verts))}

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
        for e in [e for e in bm.edges if e in rim]:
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
                if not 1e-4 < t < 1.0 - 1e-4:        # (beside an end, but too far from it to be welded: still into the edge)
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
        made = bmesh.ops.triangulate(bm, faces=[f for f in faces if len(f.verts) > 3])["faces"]
        # a triangle whose three points lie on one straight side is flat: its long side goes the other way across
        for _ in range(8):
            flat = []
            for f in made:
                if f.is_valid:
                    e = max(f.edges, key=lambda e: e.calc_length())
                    if len(e.link_faces) == 2 and 2.0 * f.calc_area() <= 1e-4 * e.calc_length() ** 2:
                        flat.append(e)
            turned = [bmesh.utils.edge_rotate(e) for e in dict.fromkeys(flat) if e.is_valid]
            made = [f for e in turned if e is not None and e.is_valid for f in e.link_faces]
            if not made:
                break
    if welds:
        bmesh.ops.weld_verts(bm, targetmap=welds)
    return len(welds) - len(best), len(best)


class SURFCORE_OT_nurbs_to_mesh(bpy.types.Operator):
    """NURBS to Mesh: every picked surface (trimmed) as a mesh, a stitched shell as one, within a tolerance and an edge
    length (Alias 2027.1)"""
    bl_idname = "surfcore.nurbs_to_mesh"
    bl_label = "NURBS to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    use_existing: BoolProperty(name="Use existing tessellation", default=False,
                               description="Take the triangles the surface is shaded with as they are (Alias: off)")
    tessellator: EnumProperty(name="Tessellator", default="ACCURATE", items=[
        ("FAST", "Fast", "Without a limit on the edge length"),
        ("ACCURATE", "Accurate", "Edges no longer than Max edge length (Alias' default)")])
    tolerance: FloatProperty(name="Tolerance", default=0.001, min=1e-9, unit='LENGTH', precision=5,
                             description="Greatest distance of the triangles from the surface (Alias: 1 mm)")
    limit_edge: BoolProperty(name="Limit edge length", default=True)
    max_edge: FloatProperty(name="Max edge length", default=0.05, min=1e-9, unit='LENGTH', precision=5,
                            description="Alias: 50 mm")
    shells: BoolProperty(name="Tessellate shells", default=True,
                         description="The surfaces of a stitched shell become one mesh, joined along their edges")
    merge_type: EnumProperty(name="Merge Type", default="MODELING", items=[
        ("MODELING", "Modeling", "Shared edges of a shell's surfaces are joined, the shading runs over them"),
        ("VISUALIZE", "Visualize", "Joined only where the surfaces are tangent: sharp edges stay sharp and open")])
    join: BoolProperty(name="Join all", default=False,
                       description="All picked surfaces as one mesh, joined along shared edges (not in Alias)")

    def draw(self, context):
        self.layout.prop(self, "use_existing")
        if not self.use_existing:
            self.layout.prop(self, "tessellator")
            self.layout.prop(self, "tolerance")
            if self.tessellator == "ACCURATE":
                self.layout.prop(self, "limit_edge")
                if self.limit_edge:
                    self.layout.prop(self, "max_edge")
        self.layout.prop(self, "shells")
        if self.shells or self.join:
            self.layout.prop(self, "merge_type")
        self.layout.prop(self, "join")

    def _mesh(self, surfs):
        from . import display_child, meshcore as mc, surface_tuple
        from .importing import TRIM_KEY
        from .meshtess import tessellate
        P, T, n = [], [], 0
        for o in surfs:
            d = display_child(o) if self.use_existing else None
            if d is not None and d.type == 'MESH' and len(d.data.polygons):
                p, t, _f = mc.arrays(d)
            else:
                loops = json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None
                limit = self.max_edge if self.limit_edge and self.tessellator == "ACCURATE" else 0.0
                p, t = tessellate(surface_tuple(o, True), self.tolerance, limit, loops)
            P.append(p)
            T.append(t + n)
            n += len(p)
        P, T_, T = np.concatenate(P), T, np.concatenate(T)
        if not len(T):
            return None
        org = P[0].copy()
        me = bpy.data.meshes.new("fromNurbs")
        mc.fill_mesh(me, P - org, T, True)
        bm = bmesh.new()
        bm.from_mesh(me)
        src = bm.faces.layers.int.new("sc_source")
        ends = np.cumsum([len(t) for t in T_])
        for f, i in zip(bm.faces, np.searchsorted(ends, np.arange(len(bm.faces)), side="right").tolist()):
            f[src] = i
        # poles and closed surfaces' seams (coincident points), then neighbours' shared edges
        bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v.is_boundary], dist=self.tolerance * 1e-3)
        if len(surfs) > 1:
            stitch_borders(bm, 0.1 * self.tolerance, self.tolerance, parts_only=True)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=self.tolerance * 1e-4)
        if len(surfs) > 1 and self.merge_type == "VISUALIZE":
            # flat triangles on a curved surface turn against each other as well: 10 degrees and more count as a sharp edge
            bm.normal_update()
            sharp = [e for e in bm.edges if len(e.link_faces) == 2 and e.link_faces[0][src] != e.link_faces[1][src]
                     and e.calc_face_angle(0.0) > math.radians(10.0)]
            bmesh.ops.split_edges(bm, edges=sharp)
        bm.faces.layers.int.remove(src)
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
LUMA_ALIAS = (0.30, 0.59, 0.11)               # Alias', on the values as stored in the file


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


def displacement_spec(mat, alias=False):
    """The material's displacement map: a Displacement node into the Material Output's Displacement, its Height from
    an Image Texture (Color as its value, or Alpha), optionally through a Mapping node (Point). Returns (sampler,
    midlevel, scale) or a reason (str) when there is none Surfcore can read. sampler(st) takes (n, 2) texture
    coordinates (the surface's normalised parameters) and gives (n,) heights.
    alias: the image read as Alias 2027.1 does (alias_check/DISPLACEMENT_2027.md): pixel column i at u = i / width, row r from the
    top at v = 1 - r / height, bilinear, wrapped round, the stored value (not made linear), its own weights for colours."""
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
        if not alias and not img.is_float and img.colorspace_settings.name == "sRGB":
            rgb = _srgb_to_linear(rgb)
        val = rgb @ np.array(LUMA_ALIAS if alias else LUMA)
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
    ext, interp = ('REPEAT', 'Linear') if alias else (tex.extension, tex.interpolation)
    shift = (0.0, 1.0) if alias else (0.5, 0.5)     # Blender: a pixel's value is at its middle

    def sample(st):
        v = np.column_stack([st, np.zeros(len(st))])
        if mapping is not None:
            kind, loc, rot, sca = mapping
            if kind == 'POINT':
                v = (v * sca) @ rot.T + loc
            else:                                   # Texture: the inverse
                v = ((v - loc) @ rot) / np.where(sca == 0, 1e-30, sca)
        x, y = v[:, 0] * w - shift[0], v[:, 1] * hh - shift[1]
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


def _speed(evaluate, surf, uv):
    """Root of |S_u| |S_v| at the parameters uv, u and v running from 0 to 1 over the whole surface. On a knot the span before it
    counts, as in Alias."""
    out = np.ones(len(uv))
    for i, (knots, deg) in enumerate(((surf[2], surf[0]), (surf[3], surf[1]))):
        k = np.asarray(knots, float)
        ks = np.unique(k[deg:len(k) - deg])
        x = uv[:, i]
        j = np.clip(np.searchsorted(ks, x - 1e-9 * (ks[-1] - ks[0])) - 1, 0, len(ks) - 2)
        h = 1e-4 * (ks[j + 1] - ks[j]) * np.where(x - ks[j] > 0.5 * (ks[j + 1] - ks[j]), -1.0, 1.0)
        q = [uv.copy() for _ in range(3)]
        for n in (1, 2):
            q[n][:, i] = x + n * h
        p = evaluate(np.concatenate(q)).reshape(3, -1, 3)
        out *= np.linalg.norm(-3.0 * p[0] + 4.0 * p[1] - p[2], axis=1) / np.abs(2.0 * h) * (ks[-1] - ks[0])
    return np.sqrt(out)


def displacement_to_mesh(ob, spec, detail=40, tol=5e-4, alias=False):
    """Displacement Map to Mesh for one surface: its cells by Alias' rule (`meshtess.displacement_cells`; the map plays no part in
    it), joined by triangles, each vertex moved along the normal by (height - Midlevel) x Scale, as Blender's Displacement node does,
    or (alias) by Alias' 0.1 x height x root(|S_u| |S_v|). A trimmed surface is divided over the box round its trim loops, the trim's
    border gets a point at every side of a cell it crosses, as in Alias. Returns (mesh object, its distance from the displaced
    surface)."""
    from . import master_trim_loops, meshcore, meshtess as mt, sc, surface_tuple
    sample, mid, scale = spec
    S, W = surface_tuple(ob), surface_tuple(ob, True)
    evaluate = mt.evaluator(W)                       # lengths are the world's, the mesh is made in the surface's own space
    (ulo, uhi, _k), (vlo, vhi, _k) = mt._inner_knots(W[2], W[0]), mt._inner_knots(W[3], W[1])
    lo, size = np.array([ulo, vlo]), np.array([uhi - ulo, vhi - vlo])
    loops = [np.clip(np.asarray(lp, float).reshape(-1, 2), lo, lo + size) for lp in master_trim_loops(ob)]
    box = None
    if loops:
        q = np.concatenate(loops)
        a, b = q.min(axis=0), q.max(axis=0)
        if (b - a > 1e-9 * size).all():
            box = (a[0], b[0], a[1], b[1])
    c = mt.displacement_cells(W, evaluate, tol, detail, box)
    _P, T, st = mt.triangles(evaluate, c, tol, mt.displacement_limit(W, detail), loops, True)
    at = np.array([c[:, 0].min(), c[:, 2].min()])
    st = (st * (np.array([c[:, 1].max(), c[:, 3].max()]) - at) + at - lo) / size     # 0..1 over the whole surface
    own = mt.evaluator(S)

    def moved(st):
        uv = st * size + lo
        P, N = (np.asarray(x, float).reshape(-1, 3) for x in sc.surface_eval(S, list(map(tuple, uv.tolist()))))
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]
        h = 0.1 * sample(st) * _speed(own, S, uv) if alias else (sample(st) - mid) * scale
        return P + N * h[:, None]
    P = moved(st)
    err = 0.0
    for corners in ((0, 1), (1, 2), (2, 0), (0, 1, 2)) if len(T) else ():
        i = T[::len(T) // 100000 + 1, list(corners)]  # (a large mesh: some of them)
        err = max(err, float(np.linalg.norm(moved(st[i].mean(axis=1)) - P[i].mean(axis=1), axis=1).max()))
    me = bpy.data.meshes.new(ob.name + " displaced")
    meshcore.fill_mesh(me, P, T, True)
    uv = me.uv_layers.new(name="UVMap")              # the texture's coordinates: the surface's normalised parameters
    vi = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", vi)
    uv.data.foreach_set("uv", st[vi].astype(np.float32).ravel())
    res = bpy.data.objects.new(ob.name + " displaced", me)
    res.matrix_world = ob.matrix_world.copy()
    for c_ in ob.users_collection:
        c_.objects.link(res)
    return res, err


class SURFCORE_OT_disp_map_to_mesh(bpy.types.Operator):
    """Displacement Map to Mesh: the picked surfaces' displacement maps (their material's Displacement node fed by
    an image texture over the surface's parameters) as meshes; the surfaces stay"""
    bl_idname = "surfcore.disp_map_to_mesh"
    bl_label = "Displacement Map to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    detail: IntProperty(name="Displacement Detail", default=40, min=1, max=1000, soft_min=10, soft_max=512,
                        description="No side of a triangle's cell is longer than the surface's longest side divided by this (Alias: 40); "
                                    "more show finer detail of the map")
    tolerance: FloatProperty(name="Mesh Tolerance", default=0.0005, min=0.0, unit='LENGTH', precision=5,
                             description="How far the tessellation may be from the surface before the displacement "
                                         "(Alias' Mesh Tolerance, 0.5 mm)")
    height: EnumProperty(name="Height", default='ALIAS', items=[
        ('ALIAS', "As Alias", "Alias 2027's height: 0.1 x map value x the surface's size (the root of its lengths in u and v, at that "
                              "place); Midlevel and Scale are not used, and the image is read as Alias reads it"),
        ('MATERIAL', "As Rendered", "(Map value - Midlevel) x Scale of the material's Displacement node, as Blender renders it")],
        description="How high the map lifts the surface (the choice is Surfcore's own: Alias has only its own height)")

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
            spec = displacement_spec(surface_material(o), self.height == 'ALIAS')
            if isinstance(spec, str):
                skipped.append(f"{o.name}: {spec}")
                continue
            made.append(displacement_to_mesh(o, spec, self.detail, self.tolerance, self.height == 'ALIAS'))
        if not made:
            self.report({'WARNING'}, "Displacement Map to Mesh: nothing made (" + "; ".join(skipped) + ")")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for res, _ in made:
            res.select_set(True)
        context.view_layer.objects.active = made[-1][0]
        from . import remember_selection
        remember_selection(context.view_layer)
        from . import mm_per_unit
        k = 1.0 / mm_per_unit(context.scene)
        msg = ", ".join(f"{r.name}: {len(r.data.polygons)} triangles, {e / k:.3f} mm" for r, e in made)
        if skipped:
            msg += " (skipped " + "; ".join(skipped) + ")"
        self.report({'INFO'}, "Displacement Map to Mesh: " + msg)
        return {'FINISHED'}


class SURFCORE_OT_subdiv_to_mesh(bpy.types.Operator):
    """Subdiv to Mesh: the picked subdivision objects (meshes with a Subdivision Surface modifier) as meshes of
    triangles, subdivided Subdivision Levels times: the Catmull-Clark points themselves, as Alias, not moved onto the limit surface
    (which Blender's modifier shows by default); the originals stay"""
    bl_idname = "surfcore.subdiv_to_mesh"
    bl_label = "Subdiv to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    subdivisions: IntProperty(name="Subdivision Levels", default=3, min=0, max=6, description="Alias: 3")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        subs = [o for o in _meshes(context) if any(m.type == 'SUBSURF' for m in o.modifiers)]
        if not subs:
            self.report({'INFO'}, "Subdiv to Mesh: pick meshes with a Subdivision Surface modifier")
            return {'CANCELLED'}
        import bmesh
        made, render = [], context.scene.render
        simplify = render.use_simplify
        for ob in subs:
            tmp = ob.copy()                              # with its other modifiers (Mirror ...), as it is shown
            context.scene.collection.objects.link(tmp)
            try:
                mod = next(m for m in tmp.modifiers if m.type == 'SUBSURF')
                mod.levels = mod.render_levels = self.subdivisions
                mod.show_viewport = True
                mod.use_limit_surface = False
                if simplify:
                    render.use_simplify = False          # (it would cut the levels)
                context.view_layer.update()
                ev = tmp.evaluated_get(context.evaluated_depsgraph_get())
                me = bpy.data.meshes.new_from_object(ev)
            finally:
                bpy.data.objects.remove(tmp, do_unlink=True)
                if simplify:
                    render.use_simplify = True
            bm = bmesh.new()                             # (every quad cut from its first corner, which is towards the cage face's: Alias)
            bm.from_mesh(me)
            bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method='FIXED')
            bm.to_mesh(me)
            bm.free()
            me.name = "from" + ob.name
            new = bpy.data.objects.new("from" + ob.name, me)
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


def _border_loops(ob):
    """The open borders of a mesh object as world polylines, each in the direction of its triangles and from its first
    vertex, closed by it again; borders whose triangles run both ways are followed all the same. Holes that touch each other
    or the outline at a vertex come one by one (user decision 2026-12-27; Alias: one line through that vertex twice)."""
    from . import meshcore as mc, meshholes as mh
    V, T, _F = mc.arrays(ob)
    bs = mh.borders(V, T, True)
    lines = [b.verts.tolist() + [int(b.verts[0])] for b in bs]
    _e, _i, count, u = mc.half_edges(T)
    left = {tuple(x) for x in u[count == 1].tolist()} - {(min(a, b), max(a, b)) for ln in lines for a, b in zip(ln, ln[1:])}
    at = {}
    for a, b in left:
        at.setdefault(a, set()).add(b)
        at.setdefault(b, set()).add(a)
    while left:
        a = min((v for v in at if len(at[v]) == 1), default=None)
        a = min(v for v in at if at[v]) if a is None else a
        ln = [a]
        while at[ln[-1]]:
            b = min(at[ln[-1]])
            at[ln[-1]].discard(b)
            at[b].discard(ln[-1])
            left.discard((min(b, ln[-1]), max(b, ln[-1])))
            ln.append(b)
        lines.append(ln)
    lines.sort(key=min)
    return [[tuple(p) for p in V[ln].tolist()] for ln in lines]


class SURFCORE_OT_mesh_boundaries(_MeshOp, bpy.types.Operator):
    """Mesh Boundaries: the open borders of the picked meshes as curves (degree 1 through the border vertices), one for each hole"""
    bl_idname = "surfcore.mesh_boundaries"
    bl_label = "Mesh Boundaries"
    smooth: BoolProperty(name="Smooth (degree 3)", default=False,
                         description="Fit a smooth curve through the border instead of a polyline")

    def execute(self, context):
        from . import sc
        from .curveedit import _select, new_curve
        from . import meshcore as mc
        ms, made = self.meshes(context), []
        if not ms:
            return {'CANCELLED'}
        for ob in ms:
            say = mc.unjoined(mc.arrays(ob)[1])
            if say:
                self.report({'WARNING'}, f"Mesh Boundaries: {ob.name}{say}")
                continue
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


def projected_inputs(context):
    """What Mesh Project Curve / Normal project: the picked curves, then the picked surface edges; as [(name of the
    object, its edge or None, curve in world space)]."""
    from .curveedit import picked_curves, world
    from .edges import picked
    from .trimedge import curve
    return [(c, None, world(c)) for c in picked_curves(context)] + [
        (ob, e, curve(n, e)) for n, e in picked(context.scene)
        for ob in [bpy.data.objects.get(n)] if ob is not None and "sc_surface" in ob]


def projected_again(spec):
    """(curve in world space, meshes) of a projection's history."""
    from .curveedit import world
    from .trimedge import curve
    name = (spec["curves"] or spec["surfaces"])[0]
    ms = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    ms = [m for m in ms if m is not None and m.type == 'MESH']
    if bpy.data.objects.get(name) is None or not ms:
        raise ValueError("the curve or the meshes are missing")
    return (world(bpy.data.objects[name]) if spec["curves"] else curve(name, spec["edge"])), ms


def _projection_spec(tool, ob, edge, ms, samples):
    return {"tool": tool, "curves": [] if edge else [ob.name], "surfaces": [ob.name] if edge else [], "edge": edge,
            "meshes": [m.name for m in ms], "samples": samples}


def update_project_curve(ob, spec):
    """History of Mesh Project Curve: the input projected again along the same direction."""
    from .curveedit import replace_curve
    crv, ms = projected_again(spec)
    made = mesh_view_curves(bpy.context, crv, ms, spec["dir"], spec.get("samples", 32), evaluated=False)
    if spec["piece"] >= len(made):
        raise ValueError("the curve misses the meshes here")
    replace_curve(ob, made[spec["piece"]])


class SURFCORE_OT_mesh_project_curve(bpy.types.Operator):
    """Mesh Project Curve (Alias): project the picked curves and surface edges onto the picked meshes along the view or
    a picked construction vector; the result is a degree 1 curve on the mesh (a vertex at every crossed triangle edge,
    ends clipped at the mesh's border) that follows its input"""
    bl_idname = "surfcore.mesh_project_curve"
    bl_label = "Mesh Project Curve"
    bl_options = {'REGISTER', 'UNDO'}
    direction: EnumProperty(name="Direction", default="VIEW", items=[
        ("VIEW", "View or Vector", "Along a picked construction vector, else along the view the tool was started in (Alias)"),
        ("X", "X", "Along X"), ("Y", "Y", "Along Y"), ("Z", "Z", "Along Z")])
    samples: IntProperty(name="Samples per span", default=32, min=4, max=400,
                         description="Points taken on each span of a curved input before projecting (Surfcore "
                                     "option; a degree 1 curve is projected through its CVs; the crossings with the "
                                     "mesh's edges are added)")
    history: BoolProperty(name="Create History", default=True,
                          description="The curves on the mesh follow when the input curve changes (Alias)")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        import json
        from .curveedit import _select, new_curve, view_axis
        from .surftools import BUILD_KEY
        cs, ms = projected_inputs(context), _meshes(context)
        if not cs or not ms:
            self.report({'INFO'}, "Mesh Project Curve: pick curves or surface edges and a mesh")
            return {'CANCELLED'}
        vec = next((o for o in context.selected_objects if o.get("sc_construction") == "VECTOR"), None)
        if self.direction != "VIEW":
            d = [-float(self.direction == a) for a in "XYZ"]
        elif vec is not None:
            d = [float(x) for x in vec.matrix_world.col[2][:3]]
        else:
            d = [-float(x) for x in view_axis(self, context)]
        made = []
        for c, edge, crv in cs:
            for j, r in enumerate(mesh_view_curves(context, crv, ms, d, self.samples)):
                ob = new_curve(context, f"{c.name} on {ms[0].name}" + (f" {j + 1}" if j else ""), r, None if edge else c)
                if self.history:
                    ob[BUILD_KEY] = json.dumps(dict(_projection_spec("MESHPROJCURVE", c, edge, ms, self.samples), dir=d, piece=j))
                made.append(ob)
        if not made:
            self.report({'INFO'}, "Mesh Project Curve: the curves miss the mesh along the " + ("vector" if vec else "view"))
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
    from .curveedit import replace_curve
    c, ms = projected_again(spec)
    crv = mesh_normal_curve(bpy.context, c, ms, spec.get("samples", 32), evaluated=False)
    if crv is None:
        raise ValueError("the curve misses the meshes")
    replace_curve(ob, crv)


class SURFCORE_OT_mesh_project_normal(bpy.types.Operator):
    """Mesh Project Normal (Alias): project the picked curves perpendicular onto the picked meshes; the result is
    a degree 1 curve on the mesh (it follows the input curve when Create History is on)"""
    bl_idname = "surfcore.mesh_project_normal"
    bl_label = "Mesh Project Normal"
    bl_options = {'REGISTER', 'UNDO'}
    samples: IntProperty(name="Samples per span", default=16, min=4, max=400,
                         description="Points taken on each span of the curve before projecting (Alias: 16, not an "
                                     "option there); between them the curve crosses the mesh's triangles straight")
    history: BoolProperty(name="Create History", default=True,
                          description="The curve on the mesh follows when the input curve changes (Alias)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        import json
        from .curveedit import _select, new_curve
        from .surftools import BUILD_KEY
        cs, ms = projected_inputs(context), _meshes(context)
        if not cs or not ms:
            self.report({'INFO'}, "Mesh Project Normal: pick curves or surface edges and one or more meshes")
            return {'CANCELLED'}
        made = []
        for c, edge, crv in cs:
            crv = mesh_normal_curve(context, crv, ms, self.samples)
            if crv is None:
                continue
            ob = new_curve(context, f"{c.name} on {ms[0].name}", crv, None if edge else c)
            if self.history:
                ob[BUILD_KEY] = json.dumps(_projection_spec("MESHPROJNORMAL", c, edge, ms, self.samples))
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


def _outline(P, T, N, flat):
    """Mask of the triangles that stay when those go that only close the bays of the outline: from the outline inwards, triangles whose longest
    side lies on it and that stand up from the surface there by 30 degrees or more, and those in the mask `flat`."""
    from . import meshcore as mc
    area = 0.5 * np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
    side = np.stack([np.linalg.norm(P[T[:, i]] - P[T[:, (i + 1) % 3]], axis=1) for i in range(3)], axis=1)
    longest = np.argmax(side, axis=1)
    # the surface's normal at the points: long thin triangles hardly count
    well = N * (area / np.maximum(side.max(axis=1), 1e-300) ** 2)[:, None]
    at = np.stack([np.bincount(T.ravel(), np.repeat(well[:, i], 3), len(P)) for i in range(3)], axis=1)
    at = at[T].sum(axis=1)
    at /= np.maximum(np.linalg.norm(at, axis=1), 1e-300)[:, None]
    stands = (N * at).sum(axis=1) < 0.87
    _e, inv, count, sides = mc.half_edges(T)
    keep, m = np.ones(len(T), bool), len(T)
    inv = inv.reshape(3, m).T
    rim = count == 1                                 # the sides of the outline
    for _ in range(200):
        on = rim[inv]
        go = keep & (flat & on.any(axis=1) | stands & on[np.arange(m), longest])
        if not go.any():
            break
        keep &= ~go
        rim[inv[go]] = True
    for _ in range(10):                              # where the outline would touch itself at a point its triangles stay
        inner = np.bincount(inv[keep].ravel(), minlength=len(count)) == 2
        ends = np.bincount(T[keep].ravel(), minlength=len(P)) - np.bincount(sides[inner].ravel(), minlength=len(P))
        back = ~keep & ~flat & (ends > 1)[T].any(axis=1)
        if not back.any():
            break
        keep |= back
    return keep


def cloud_to_mesh(P):
    """The Delaunay triangulation of the points P (n, 3) seen square to their best-fit plane: (triangles, share of the points and of the
    area that this view does not show, share of the area that stands steeply in it, a scan's noise too). Along its outline triangles
    that stand up from the ones beside them go: they only close the outline's bays. A share of some per cent tells a cloud that folds over itself or stands on edge somewhere, seen from the plane."""
    from mathutils.geometry import delaunay_2d_cdt
    from . import meshcore as mc
    c = P.mean(axis=0)
    Q = P - c
    _u, s, vt = np.linalg.svd(Q if len(Q) < 20000 else Q[::len(Q) // 10000], full_matrices=False)
    if s[1] <= 1e-6 * max(s[0], 1e-300):
        raise ValueError("the points lie on a line")
    n = vt[2] * (1.0 if vt[2][np.argmax(np.abs(vt[2]))] > 0.0 else -1.0)         # (facing up, or along the axis nearest to its normal)
    X = Q @ np.stack([vt[0], np.cross(n, vt[0])]).T
    X /= float(np.ptp(X, axis=0).max()) or 1.0
    _v, _e, fs, orig, _oe, _of = delaunay_2d_cdt(X.tolist(), [], [], 0, 1e-9)
    idx = np.array([o[0] if o else -1 for o in orig])
    T = idx[np.array([f for f in fs if len(f) == 3], np.int64).reshape(-1, 3)]
    T = T[(T >= 0).all(axis=1)]
    twins = [i for o in orig if len(o) > 1 for i in o[1:] if ((P[i] - P[o[0]]) ** 2).sum() > (1e-6 * s[0]) ** 2]       # (one above the other)
    if not len(T):
        raise ValueError("the points lie on a line")
    m = np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]]) < 0.0
    T[m] = T[m][:, [0, 2, 1]]
    N = mc.normals(P, T)
    flat = N @ n < 0.1
    keep = _outline(P, T, N, flat)
    # what stands steeply to the plane by more than a scan's noise: a flange, the way to a second layer behind the first
    area = 0.5 * np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
    high = np.ptp((Q @ n)[T], axis=1) > 0.8 * float(np.median(np.linalg.norm(P[T] - P[np.roll(T, 1, axis=1)], axis=2)))
    steep, total = keep & (N @ n < 0.35), max(float(area[keep].sum()), 1e-300)
    share, rough = float(area[steep & high].sum()) / total, float(area[steep].sum()) / total
    used = np.zeros(len(P), bool)
    used[T[keep].ravel()] = True
    lost = int((~used[idx[idx >= 0]]).sum()) + len(twins)
    return T[keep], max(lost / len(P), share), rough


def cloud_spacing(P):
    """Distance of every point of a cloud to its nearest other one (points at the same place left out)."""
    from mathutils.kdtree import KDTree
    tree = KDTree(len(P))
    for i, p in enumerate(P):
        tree.insert(p, i)
    tree.balance()
    out = []
    for p in P[:: max(1, len(P) // 4000)]:
        out.append(next((d for _c, _i, d in tree.find_n(p, 8) if d > 0.0), 0.0))
    return np.array([d for d in out if d > 0.0])


def cloud_groups(P, tol):
    """The clouds in a cloud (Alias' Grouping Tolerance): index arrays of the points joined by steps of at most `tol`,
    largest first."""
    from . import meshcore as mc
    g = np.floor((P - P.min(axis=0)) / tol).astype(np.int64) + 1
    # cells of the tolerance's size: neighbours lie in the 27 cells round a point's
    span = g.max(axis=0) + 2
    key = (g[:, 0] * span[1] + g[:, 1]) * span[2] + g[:, 2]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    lab = np.arange(len(P))
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                off = (dx * span[1] + dy) * span[2] + dz
                if off < 0:
                    continue
                lo, hi = np.searchsorted(ks, ks + off, "left"), np.searchsorted(ks, ks + off, "right")
                most = int((hi - lo).max(initial=0))
                pa, pb = [], []
                for s_ in range(most):                          # the s-th point of the neighbour cell
                    ok = lo + s_ < hi
                    a, b = order[ok], order[(lo + s_)[ok]]
                    near = np.linalg.norm(P[a] - P[b], axis=1) <= tol
                    pa.append(a[near])
                    pb.append(b[near])
                if pa:
                    a, b = lab[np.concatenate(pa)], lab[np.concatenate(pb)]
                    lab = mc.joined(len(P), a, b)[lab]
    _u, inv, count = np.unique(lab, return_inverse=True, return_counts=True)
    parts = np.split(np.argsort(inv, kind="stable"), np.cumsum(count)[:-1])
    return sorted(parts, key=len, reverse=True)


def cloud_mesh(P, max_edge=0.0, vertex_tol=0.0, grouping=0.0, max_hole_edges=30):
    """Cloud to Mesh for a cloud of any shape: (points, triangles, notes). A cloud that does not fold seen from its best-fit
    plane is triangulated there (`cloud_to_mesh`), any other (a closed object) from the neighbours of every point
    (`meshcore.cloud_triangles`)."""
    from . import meshcore as mc, meshholes as mh
    P = np.asarray(P, float).reshape(-1, 3)
    notes = []
    good = np.isfinite(P).all(axis=1)
    if not good.all():
        notes.append(f"{int((~good).sum())} points without a position left out")
        P = P[good]
    if vertex_tol > 0.0 and len(P):                 # points closer than the tolerance become one
        me = bpy.data.meshes.new("cloud")
        me.vertices.add(len(P))
        me.vertices.foreach_set("co", (P - P[0]).astype(np.float32).ravel())
        bm = bmesh.new()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=vertex_tol)
        P = P[0] + np.array([v.co[:] for v in bm.verts], float).reshape(-1, 3)
        bm.free()
    elif len(P):                                    # several at one place are one vertex
        P = P[np.sort(np.unique(P, axis=0, return_index=True)[1])]
    groups = [np.arange(len(P))]
    if grouping > 0.0 and len(P):
        groups = cloud_groups(P, grouping)
    Vs, Ts, n, few, gaps, parts, rough = [], [], 0, 0, 0, 0, 0.0
    for g in groups:
        V = P[g]
        try:
            T, hidden, steep = cloud_to_mesh(V) if len(V) > 2 else (np.zeros((0, 3), np.int64), 0.0, 0.0)
        except ValueError:
            T, hidden, steep = np.zeros((0, 3), np.int64), 0.0, 0.0
        if hidden > 0.01:
            T, steep = mc.cloud_triangles(V, max_edge), 0.0
        elif max_edge > 0.0 and len(T):
            T = T[np.max([np.linalg.norm(V[T[:, i]] - V[T[:, i - 1]], axis=1) for i in range(3)], axis=0) <= max_edge]
        if max_hole_edges > 2 and len(T) and (hidden > 0.01 or max_edge > 0.0):
            T = np.concatenate([T, mh.fill(V, T, most=max_hole_edges, taut=True, plate=False)[1].reshape(-1, 3)])
        if hidden > 0.01 and len(T):
            T = _outwards(V, T[_outline(V, T, mc.normals(V, T), np.zeros(len(T), bool))])
            gaps += sum(not b.outer for b in mh.borders(V, T, True))
            parts += int(mc.components(T).max())
        used = np.zeros(len(V), bool)
        used[T.ravel()] = True
        few += int((~used).sum())
        if not len(T):
            continue
        rough = max(rough, steep)
        Vs.append(V[used])
        Ts.append((np.cumsum(used) - 1)[T] + n)
        n += len(Vs[-1])
    if len(groups) > 1:
        notes.append(f"{len(Vs)} clouds")
    if few:
        notes.append(f"{few} single points left out")
    if parts:
        notes.append(f"in {parts + len(Vs)} parts that do not hang together (points too far apart for the shape there)")
    if rough > 0.1:
        notes.append(f"{100 * rough:.0f} % of its area jumps up and down: noise, or two layers closer to each other than the points in them")
    if gaps:
        notes.append(f"{gaps} holes of more than {max_hole_edges} edges left open" if max_hole_edges > 2 else f"{gaps} holes left open")
    if not Vs:
        raise ValueError("fewer than 3 points, or all on a line" if grouping <= 0.0 else
                         "no three points are within the Grouping Tolerance")
    return np.concatenate(Vs), np.concatenate(Ts), notes


def _outwards(V, T):
    """Every closed part of a mesh turned so that its triangles face outwards."""
    from . import meshcore as mc
    part = mc.components(T)
    _e, inv, count, _u = mc.half_edges(T)
    open_ = np.zeros(int(part.max()) + 1, bool)
    open_[np.tile(part, 3)[count[inv] != 2]] = True
    X = V[T] - V.mean(axis=0)
    turn = (np.bincount(part, (X[:, 0] * np.cross(X[:, 1], X[:, 2])).sum(axis=1)) < 0.0) & ~open_
    return np.where(turn[part][:, None], T[:, [0, 2, 1]], T)


class SURFCORE_OT_cloud_to_mesh(bpy.types.Operator):
    """Cloud to Mesh (Alias): converts the picked point clouds to meshes for the mesh tools; open scan patches and closed
    objects"""
    bl_idname = "surfcore.cloud_to_mesh"
    bl_label = "Cloud to Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    vertex_tolerance: FloatProperty(name="Vertex Tolerance", default=0.0, min=0.0, unit='LENGTH', precision=4,
                                    description="Points closer than this become one vertex (Alias default 0)")
    estimate: BoolProperty(name="Estimate Tolerances", default=False, options={'SKIP_SAVE'},
                           description="Vertex Tolerance 0 and a Grouping Tolerance from the distances between the points")
    use_grouping: BoolProperty(name="Group", default=False,
                               description="Points further apart than the Grouping Tolerance belong to different clouds")
    grouping_tolerance: FloatProperty(name="Grouping Tolerance", default=0.002, min=0.0, unit='LENGTH', precision=4,
                                      description="How far apart points can be and still be part of the same cloud "
                                                  "(Alias 2 mm)")
    limit_edge_length: BoolProperty(name="Limit Edge Length", default=False,
                                    description="Leave out triangles with a longer edge (Alias default off)")
    max_edge_length: FloatProperty(name="Max Edge Length", default=0.005, min=0.0, unit='LENGTH', precision=4,
                                   description="Longest triangle edge when Limit Edge Length is on (Alias 5 mm)")
    max_hole_edges: IntProperty(name="Max Hole Edges", default=30, min=0, max=100000,
                                description="Holes with up to this many border edges are filled (Alias 30)")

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
        k = _mm(context, 1.0)
        for cl in clouds:
            P = cloud_points(cl)
            if self.estimate and len(P) > 2:
                d = cloud_spacing(P)
                if len(d):
                    self.vertex_tolerance = 0.0
                    self.use_grouping, self.grouping_tolerance = True, 3.0 * float(np.percentile(d, 95))
                    notes.append(f"{cl.name}: points {float(np.median(d)) * k:.3g} mm apart")
            try:
                V, T, say = cloud_mesh(P, self.max_edge_length if self.limit_edge_length else 0.0, self.vertex_tolerance,
                                       self.grouping_tolerance if self.use_grouping else 0.0, self.max_hole_edges)
            except ValueError as e:
                notes.append(f"{cl.name}: {e}")
                continue
            me = bpy.data.meshes.new(cl.name + " mesh")
            from .meshcore import fill_mesh
            fill_mesh(me, V, T)
            ob = bpy.data.objects.new(cl.name + " mesh", me)
            for col in cl.users_collection:
                col.objects.link(ob)
            notes.append(f"{cl.name}: {len(T)} triangles" + "".join(f", {x}" for x in say))
            made.append(ob)
        if not made:
            self.report({'WARNING'}, "Cloud to Mesh: " + "; ".join(notes))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        self.estimate = False
        self.report({'WARNING'} if any(w in x for x in notes for w in ("jumps up", "hang together", "without a position")) or len(made) < len(clouds)
                    else {'INFO'}, "Cloud to Mesh: " + "; ".join(notes))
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


def _region(ob, F):
    """Mask of the triangles whose faces are selected in Edit Mode (F: each triangle's polygon); None when none or all
    are: then the whole mesh counts."""
    n = len(ob.data.polygons)
    sel = np.zeros(n, bool)
    if n:
        ob.data.polygons.foreach_get("select", sel)
    return sel[F] if sel.any() and not sel.all() else None


class SURFCORE_OT_mesh_smooth(_MeshOp, bpy.types.Operator):
    """Mesh Smooth: smooth the picked meshes, or the faces selected in Edit Mode (Alias: Preserve Features with Radius 5 mm,
    4 iterations, the borders fixed)"""
    bl_idname = "surfcore.mesh_smooth"
    bl_label = "Mesh Smooth"
    preserve_features: BoolProperty(name="Preserve Features", default=True,
                                    description="Vertices move along their normals only, by the vertices within the "
                                                "Radius of about their own height (Alias: on); off: every vertex goes "
                                                "to the mean of its neighbours")
    radius: FloatProperty(name="Radius", default=0.005, min=1e-7, unit='LENGTH', precision=4,
                          description="Which vertices count: those within it that are connected to the vertex; with none "
                                      "nearer, nothing moves (Alias: 5 mm)")
    fix_boundary: BoolProperty(name="Fix Boundaries", default=True, description="Alias: on")
    iterations: IntProperty(name="Number of Iterations", default=4, min=1, max=200, soft_max=10, description="Alias: 4")
    restrict: BoolProperty(name="Restrict", default=False,
                           description="The smoothing stops when a vertex has moved by Maximum Permitted (Alias: off)")
    max_permitted: FloatProperty(name="Maximum Permitted", default=0.01, min=1e-9, unit='LENGTH', precision=4,
                                 description="Greatest movement of a vertex")
    region: BoolProperty(name="Selected region only", default=True,
                         description="Smooth only the vertices of the faces selected in Edit Mode (with none or all "
                                     "selected, the whole mesh)")

    show_map: BoolProperty(name="Show Deviation Map", default=False,
                           description="Colours: how far the mesh has moved from the one before (Deviation Map with "
                                       "Auto Ramp; its settings are at the top of the sidebar)")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "preserve_features")
        if self.preserve_features:
            lay.prop(self, "radius")
        lay.prop(self, "fix_boundary")
        lay.prop(self, "iterations")
        lay.prop(self, "restrict")
        if self.restrict:
            lay.prop(self, "max_permitted")
        lay.prop(self, "region")
        lay.prop(self, "show_map")

    def execute(self, context):
        from . import meshcore as mc
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        most, stopped, parts, notes, done = 0.0, False, 0, "", 0
        before = []
        for ob in ms:
            V, T, F = mc.arrays(ob)
            if not len(T):
                notes += f" ({ob.name} has no faces)"
                continue
            fixed = np.zeros(len(V), bool)
            if self.fix_boundary:
                _e, _i, count, u = mc.half_edges(T)
                fixed[u[count == 1]] = True
            sel = _region(ob, F) if self.region else None
            if sel is not None:
                inside = np.zeros(len(V), bool)
                inside[T[sel]] = True
                fixed |= ~inside
                parts += int(sel.sum())
            limit = self.max_permitted if self.restrict else 0.0
            try:
                W, n = mc.smooth(V, T, self.iterations, self.radius if self.preserve_features else None, fixed, limit)
                d = np.linalg.norm(W - V, axis=1)
                mc.move_vertices(ob, W, d > 0.0)
                before.append((ob.name, V, T))
            except ValueError as e:
                self.report({'WARNING'}, f"Mesh Smooth: {ob.name}: {e}")
                continue
            done += 1
            notes += mc.modifiers_note(ob)
            most = max(most, float(d.max()))
            stopped |= self.restrict and float(d.max()) >= limit * (1.0 - 1e-9)
            notes += mc.unjoined(T) if not most else ""
        if not done:
            self.report({'WARNING'}, "Mesh Smooth: nothing to smooth" + notes)
            return {'CANCELLED'}
        if self.show_map:
            from . import devmap
            context.view_layer.update()
            devmap.show(context.scene, [b[0] for b in before], devmap.keep_all_before(before))
        self.report({'INFO'} if most > 0.0 else {'WARNING'},
                    f"Mesh Smooth: {done} mesh(es)" + (f", {parts} selected triangles" if parts else "")
                    + f", {self.iterations} iterations, greatest vertex movement {_mm(context, most):.4f} mm"
                    + (" (stopped at Maximum Permitted)" if stopped else "")
                    + ("" if most > 0.0 else " (no vertices within the Radius)") + notes)
        return {'FINISHED'}


class SURFCORE_OT_mesh_reduce(_MeshOp, bpy.types.Operator):
    """Mesh Reduce: fewer triangles, within a deviation (Alias' default: chordal deviation 0.05 mm) or to a share. The
    vertices that stay keep their places; those on borders all stay"""
    bl_idname = "surfcore.mesh_reduce"
    bl_label = "Mesh Reduce"
    mode: EnumProperty(name="Mode", default="CHORDAL", items=[
        ("CHORDAL", "Chordal Deviation", "Vertices go, the one that changes the mesh least first, until the next would end up farther "
                                          "than Max Deviation from the mesh (Alias' default)"),
        ("PERCENTAGE", "Fraction", "This share of the vertices stays")])
    max_deviation: FloatProperty(name="Max Deviation", default=0.00005, min=1e-9, unit='LENGTH', precision=5,
                                 description="Alias: 0.05 mm")
    percentage: FloatProperty(name="Reduction %", default=75.0, min=1.0, max=100.0, subtype='PERCENTAGE',
                              description="The share of the vertices to keep (Alias: 75)")

    show_map: BoolProperty(name="Show Deviation Map", default=False,
                           description="Colours: how far the mesh before lies from the reduced one (Deviation Map with "
                                       "Auto Ramp; its settings are at the top of the sidebar)")

    def draw(self, context):
        self.layout.prop(self, "mode")
        self.layout.prop(self, "max_deviation" if self.mode == "CHORDAL" else "percentage")
        self.layout.prop(self, "show_map")

    def execute(self, context):
        from . import meshcore as mc
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        out, before = [], []
        for ob in ms:
            V, T, F = mc.arrays(ob)
            if not len(T):
                self.report({'WARNING'}, f"Mesh Reduce: {ob.name} has no faces")
                continue
            chordal = self.mode == "CHORDAL"
            target = 0 if chordal else max(1, int(len(np.unique(T)) * self.percentage / 100.0 + 1e-6))
            try:
                T2, dev = mc.reduce(V, T, self.max_deviation if chordal else 0.0, target)
            except ValueError as e:
                self.report({'WARNING'}, f"Mesh Reduce: {ob.name}: {e}")
                continue
            before.append((ob.name, V, T))
            if len(T2) < len(T):
                used, t = np.unique(T2, return_inverse=True)
                t = t.reshape(-1, 3)
                # a new triangle takes the shading and material of an old one at its first vertex
                src = np.zeros(len(V), np.int64)
                src[T[::-1].ravel()] = np.repeat(F[::-1], 3)
                mc.replace_mesh(ob, mc.positions(ob.data)[used], t[:, [0, 2, 1]] if mc.mirrored(ob) else t, src[T2[:, 0]],
                                used)
            out.append(f"{ob.name}: {len(T)} -> {len(T2)} triangles, {len(ob.data.vertices)} vertices, deviation "
                       f"{_mm(context, dev):.4f} mm" + mc.modifiers_note(ob) + (mc.unjoined(T) if len(T2) == len(T) else ""))
        if not out:
            return {'CANCELLED'}
        if self.show_map:
            from . import devmap
            context.view_layer.update()
            devmap.show(context.scene, [b[0] for b in before], devmap.keep_all_before(before, back=True))
        self.report({'INFO'}, "Mesh Reduce: " + "; ".join(out))
        return {'FINISHED'}


class SURFCORE_OT_mesh_hole_fill(_MeshOp, bpy.types.Operator):
    """Mesh Hole Fill: close the holes with up to a number of border edges (Alias: Faired, 150; its Fill All)"""
    bl_idname = "surfcore.mesh_hole_fill"
    bl_label = "Mesh Hole Fill"
    quality: EnumProperty(name="Quality", default="FAIRED", items=[
        ("FAIRED", "Faired", "With new vertices, following the mesh round the hole (Alias' default)"),
        ("TAUT", "Taut", "Triangles between the border's vertices only")])
    max_sides: IntProperty(name="Maximum Hole Size", default=150, min=3, max=100000,
                           description="Border edges (Alias: 150)")
    which: EnumProperty(name="Fill", default="ALL", items=[
        ("ALL", "All holes", "Alias' Fill All"),
        ("CLICK", "Click them", "The holes to close are clicked in the view")])
    points: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'},
                                     description="World points (JSON): only the borders nearest them are closed")

    def execute(self, context):
        from . import meshcore as mc, meshholes as mh
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        pick = json.loads(self.points) if self.points else None
        if self.which == "CLICK" and pick is None and meshselect.start_in_view(
                bpy.ops.surfcore.mesh_hole_click, quality=self.quality, max_sides=self.max_sides):
            return {'FINISHED'}
        holes = tris = 0
        left = []
        for ob in ms:
            V, T, _F = mc.arrays(ob)
            say = mc.unjoined(T)
            if say:
                left.append(ob.name + say)
                continue
            P, F, n, why = mh.fill(V, T, self.max_sides, self.quality == "TAUT", pick, plate=False)
            left += why
            if n:
                try:
                    mh.append(ob, P, F)
                except ValueError as e:
                    left.append(str(e))
                    continue
            holes, tris = holes + n, tris + len(F)
        self.report({'WARNING'} if left or not holes else {'INFO'},
                    f"Mesh Hole Fill: {holes} hole(s) closed, {tris} triangles"
                    + (f"; left open: {left[0]}" + (f" and {len(left) - 1} more" if len(left) > 1 else "") if left else "")
                    + ("" if holes or left else " (no holes: the outer border of an open sheet is not one)"))
        return {'FINISHED'}


# --------------------------------------------------------------------------- Mesh Patch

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
    """surftools._compute's part for tool MESHCOLLAR: (surface, note); histories from before 2026-12-17 keep the old fit."""
    meshes = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    if not meshes or any(m is None for m in meshes):
        raise ValueError("a mesh of the collar is missing")
    if spec.get("rule") == "ALIAS2027":
        from .meshedge import collar_spec_build
        return collar_spec_build(spec, curves, meshes)
    S, dev, kind = mesh_collar(curves[0], meshes, spec["width"], spec.get("spans", 1), spec.get("periodic", False))
    from .units import mm_per_unit
    k = mm_per_unit(bpy.context.scene)
    return S, f"Mesh Collar ({kind}): {dev * k:.4f} mm from the mesh at most"


def _select_made(context, made):
    for o in context.selected_objects:
        o.select_set(False)
    for o in made:
        o.select_set(True)
    context.view_layer.objects.active = made[-1]
    from . import remember_selection
    remember_selection(context.view_layer)


# --------------------------------------------------------------------------- Mesh Bridge



def border_edge_near(bm, p, L=None):
    """The border edge (one face) of the bmesh closest to point p (object space), or None; distances as the matrix L (3 x 3) makes them."""
    from mathutils import Matrix
    from mathutils.geometry import intersect_point_line
    L = L or Matrix.Identity(3)
    p = L @ p
    best = None
    for e in bm.edges:
        if not e.is_boundary or not e.link_faces:
            continue
        a, b = L @ e.verts[0].co, L @ e.verts[1].co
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


def bridge_edges(bm, e1, e2, L=None):
    """Alias' Mesh Bridge (2027.1, alias_check/MESH_TOOLS_2027.md): border edges e1 and e2 joined by rows of two triangles (one
    triangle when they share a vertex), as many rows as the mean length of the edges fits into the distance of their middles, new
    vertices evenly on the two straight sides; wound like e1's face, every row cut from start to start of its two edges. Lengths as
    the matrix L (3 x 3, the object's scale) makes them. Returns the new faces; ValueError when the edges cannot be bridged."""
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
        from mathutils import Matrix
        L = L or Matrix.Identity(3)

        def long(d):
            return (L @ d).length
        if long(a0.co - b1.co) + long(a1.co - b0.co) > long(a0.co - b0.co) + long(a1.co - b1.co):
            b0, b1 = b1, b0                     # the other side runs the other way (normals not unified): no twist
        far = long((a0.co + a1.co - b0.co - b1.co) / 2)
        size = (long(a0.co - a1.co) + long(b0.co - b1.co)) / 2
        rows = min(10000, max(1, int(far / size + 1e-4))) if size > 0.0 else 1
        one, two = [[p, *(bm.verts.new(p.co.lerp(q.co, r / rows)) for r in range(1, rows)), q] for p, q in ((a1, b0), (a0, b1))]
        tris = [t for r in range(rows) for t in ((one[r], two[r], two[r + 1]), (one[r], two[r + 1], one[r + 1]))]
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
    Mi, L = ob.matrix_world.inverted(), ob.matrix_world.to_3x3()
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    try:
        e1 = border_edge_near(bm, Mi @ Vector(p1), L)
        e2 = border_edge_near(bm, Mi @ Vector(p2), L)
        if e1 is None or e2 is None:
            raise ValueError(f"{ob.name} has no open border")
        n = len(bridge_edges(bm, e1, e2, L))
        bm.to_mesh(ob.data)
    finally:
        bm.free()
    ob.data.update()
    return n


class SURFCORE_OT_mesh_bridge(bpy.types.Operator):
    """Mesh Bridge: join a border edge on each side of a gap in a mesh by rows of triangles of the edges' size: click a boundary of the mesh, then the
    opposite one, slide the two points along them, Go (Alias: build two or more bridges across a gap, then close the holes
    left with Mesh Hole Fill)"""
    bl_idname = "surfcore.mesh_bridge"
    bl_label = "Mesh Bridge"
    bl_options = {'REGISTER', 'UNDO'}
    mesh: bpy.props.StringProperty(name="Mesh", options={'HIDDEN', 'SKIP_SAVE'})
    points: bpy.props.FloatVectorProperty(size=6, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        if not self.mesh and meshselect.start_in_view(bpy.ops.surfcore.mesh_bridge_click):
            return {'FINISHED'}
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


def _one_way(T):
    """Every part turned the way of its first triangle: (mask of the triangles to turn, mask of triangles to delete so that
    a part with a one-sided strip (a Moebius strip) can be turned one way)."""
    from . import meshcore as mc
    m = len(T)
    turn, drop = np.zeros(m, bool), np.zeros(m, bool)
    if not m:
        return turn, drop
    e, inv, count, _u = mc.half_edges(T)
    order = np.argsort(inv, kind="stable")
    at = np.concatenate([[0], np.cumsum(count)])[:-1][count == 2]
    h0, h1 = order[at], order[at + 1]
    same = e[h0, 0] == e[h1, 0]
    if not same.any():
        return turn, drop
    near = [[] for _ in range(m)]
    for f, g, q in zip((h0 % m).tolist(), (h1 % m).tolist(), same.tolist()):
        near[f].append((g, q))
        near[g].append((f, q))
    t = [None] * m
    for f in range(m):
        if t[f] is not None:
            continue
        t[f], stack = False, [f]
        while stack:
            x = stack.pop()
            for g, q in near[x]:
                if t[g] is None:
                    t[g] = t[x] != q
                    stack.append(g)
    turn = np.array(t, bool)
    bad = turn[h0 % m] ^ turn[h1 % m] ^ same
    drop[np.maximum(h0 % m, h1 % m)[bad]] = True
    return turn, drop


def _crossing_or_folded(V, T, crossing, angle):
    """(triangles that cross others, triangles folded onto a neighbour) as index arrays; of a folded pair the smaller one."""
    from . import meshcore as mc
    x = np.unique(mc.crossings(V, T)) if crossing and len(T) else np.zeros(0, np.int64)
    if angle > 0.0 and len(T):
        p = mc.folded(V, T, angle)
        area = np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
        f = np.unique(np.where(area[p[:, 0]] < area[p[:, 1]], p[:, 0], p[:, 1])) if len(p) else np.zeros(0, np.int64)
    else:
        f = np.zeros(0, np.int64)
    return x, f


def check_mesh(V, T, crossing=False, angle=0.0):
    """Alias' Mesh Repair checks: {name: the triangles at fault}. Crossing and folded triangles only when asked for."""
    from . import meshcore as mc
    V, T = np.asarray(V, float), np.asarray(T, np.int64).reshape(-1, 3)
    bad = _bad_triangles(V, T)
    good = np.flatnonzero(~bad)
    out = {"Non-degenerate triangles": np.flatnonzero(bad)}
    G, m = T[good], len(good)
    _e, inv, count, _u = mc.half_edges(G)
    over = np.unique(np.flatnonzero(count[inv] > 2) % max(m, 1))
    _T2, _V2, split = _part_touching(V, G) if not len(over) else (None, None, np.zeros(0, np.int64))
    touch = np.flatnonzero(np.isin(G, split).any(axis=1)) if len(split) else np.zeros(0, np.int64)
    out["Manifold"] = good[np.union1d(over, touch)]
    turn, drop = _one_way(G)
    if turn.any():                                   # at fault are the fewer ones of each part
        part = mc.components(G)
        n, t = np.bincount(part), np.bincount(part, weights=turn)
        turn = turn ^ (2 * t > n)[part]
    out["Consistent triangle orientation"] = good[turn | drop]
    if crossing or angle > 0.0:
        x, f = _crossing_or_folded(V, G, crossing, angle)
        if crossing:
            out["No self-intersecting triangles"] = good[x]
        if angle > 0.0:
            out["No folded edges"] = good[f]
    return out


def _bad_triangles(V, T):
    """Mask: degenerate triangles, and all but the first of those with the same three vertices."""
    if not len(T):
        return np.zeros(0, bool)
    flat = (T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 2] == T[:, 0])
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    longest = np.max([((b - a) ** 2).sum(1), ((c - b) ** 2).sum(1), ((a - c) ** 2).sum(1)], axis=0)
    flat |= area <= 1e-7 * longest
    _, first = np.unique(np.sort(T, axis=1), axis=0, return_index=True)
    twice = np.ones(len(T), bool)
    twice[first] = False
    return flat | twice


def _part_touching(V, T):
    """Vertices where fans of triangles only touch, doubled (the new ones at the end): (V, T, the vertices they were)."""
    from . import meshcore as mc
    m = len(T)
    if not m:
        return V, T, np.zeros(0, np.int64)
    _e, inv, count, _u = mc.half_edges(T)
    order = np.argsort(inv, kind="stable")
    at = np.concatenate([[0], np.cumsum(count)])
    # corners (3 per triangle) joined across every inner edge: what stays apart at one vertex are its fans
    two = count == 2
    e0, e1 = order[at[:-1]][two], order[at[:-1] + np.minimum(1, count - 1)][two]
    E = np.sort(_e, axis=1)

    def corner(h, v):
        f = h % m
        return 3 * f + np.argmax(T[f] == v[:, None], axis=1)
    x = np.concatenate([corner(e0, E[e0, 0]), corner(e0, E[e0, 1])])
    y = np.concatenate([corner(e1, E[e0, 0]), corner(e1, E[e0, 1])])
    fan = mc.joined(3 * m, x, y)
    C = T.reshape(-1).copy()
    _, root = np.unique(fan, return_index=True)          # the first corner of every fan
    _, head = np.unique(C[root], return_index=True)
    extra = np.ones(len(root), bool)
    extra[head] = False
    extra = np.flatnonzero(extra)
    old = C[root[extra]]
    if len(extra):
        new = np.full(len(root), -1)
        new[extra] = len(V) + np.arange(len(extra))
        V = np.concatenate([V, V[old]])
        C = np.where(new[fan] >= 0, new[fan], C)
        T = C.reshape(-1, 3)
    return V, T, old


def repair_mesh(V, T, crossing=False, angle=0.0, origin=None):
    """Mesh Repair's steps as Alias 2027.1 (alias_check/MESH_TOOLS_2027.md): duplicate and degenerate triangles deleted;
    at an edge with more than two triangles the surplus ones deleted (those with most open sides, then the last); a vertex
    where parts only touch doubled (the new one at the end); every part turned the way of its first triangle (a one-sided
    strip is cut first). `crossing`, `angle` (Alias' stereolithography checks, off): crossing triangles deleted, and of two
    folded onto each other under `angle` degrees the smaller one.
    Vertices that only deleted triangles used go as well. Returns (V, T, counts); `origin`: a dict that gets "verts" and
    "tris", the old vertex and the old triangle each one was."""
    from . import meshcore as mc
    V, T = np.asarray(V, float), np.asarray(T, np.int64).reshape(-1, 3)
    n = {"bad": 0, "fins": 0, "vertices": 0, "turned": 0, "crossing": 0, "folded": 0, "cut": 0}
    used0 = np.zeros(len(V), bool)
    used0[T.reshape(-1)] = True
    bad = _bad_triangles(V, T)
    n["bad"] = int(bad.sum())
    rows, frm = np.flatnonzero(~bad), np.arange(len(V))
    T = T[rows]
    for _round in range(12):
        # edges with more than two triangles
        for _ in range(20):
            _e, inv, count, _m = mc.half_edges(T)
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
            T, rows = T[keep], rows[keep]
        k = len(V)
        V, T, old = _part_touching(V, T)
        n["vertices"] += len(V) - k
        frm = np.concatenate([frm, frm[old]])
        used0 = np.concatenate([used0, np.ones(len(V) - k, bool)])
        turn, drop = _one_way(T)
        if drop.any():
            n["cut"] += int(drop.sum())
            T, rows = T[~drop], rows[~drop]
            continue
        n["turned"] += int(turn.sum())
        T = np.where(turn[:, None], T[:, [0, 2, 1]], T)
        x, f = _crossing_or_folded(V, T, crossing, angle)
        if not len(x) and not len(f):
            break
        n["crossing"] += len(x)
        n["folded"] += len(np.setdiff1d(f, x))
        keep = np.ones(len(T), bool)
        keep[x] = keep[f] = False
        T, rows = T[keep], rows[keep]
    used = np.zeros(len(V), bool)
    used[T.reshape(-1)] = True
    keep = used | ~used0
    if origin is not None:
        origin.update(verts=frm[keep], tris=rows)
    return V[keep], (np.cumsum(keep) - 1)[T], n


class SURFCORE_OT_mesh_repair(_MeshOp, bpy.types.Operator):
    """Mesh Repair: delete duplicate, degenerate and surplus triangles, part vertices where pieces only touch, and turn
    every part one way (Alias' Repair All); also crossing triangles and folded edges when asked to"""
    bl_idname = "surfcore.mesh_repair"
    bl_label = "Mesh Repair"
    action: EnumProperty(name="Action", default="REPAIR", options={'SKIP_SAVE'}, items=[
        ("REPAIR", "Repair All", "Put right what the checks find (Alias' Repair All)"),
        ("CHECK", "Check only", "Change nothing: the checks' results here, the triangles at fault selected for Edit Mode")])
    check_intersect: BoolProperty(name="Check self-intersecting triangles", default=False,
                                  description="For stereolithography (Alias: off): triangles that cross others; Repair "
                                              "All deletes them")
    check_angles: BoolProperty(name="Check folded edges", default=False,
                               description="For stereolithography (Alias: off): triangles folded over a neighbour; Repair "
                                           "All deletes the smaller one of each pair")
    min_angle: FloatProperty(name="Minimum edge angle", default=15.0, min=0.0, max=179.0,
                             description="Two triangles at a smaller angle are folded over (degrees; Alias: 15)")
    result: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "action", expand=True)
        lay.prop(self, "check_intersect")
        lay.prop(self, "check_angles")
        if self.check_angles:
            lay.prop(self, "min_angle")
        for ln in self.result.split("\n"):
            if ln:
                lay.label(text=ln)

    def execute(self, context):
        from . import meshcore as mc
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        angle = self.min_angle if self.check_angles else 0.0
        out, lines, failed = [], [], False
        for ob in ms:
            V, T, F = mc.arrays(ob)
            note = ""
            if self.action == "REPAIR":
                was = {}
                V2, T2, n = repair_mesh(V, T, self.check_intersect, angle, was)
                said = [f"{n[k]} {what}" for k, what in (
                    ("bad", "degenerate or duplicate and"), ("fins", "surplus triangles deleted"), ("cut", "one-sided ones cut"),
                    ("crossing", "crossing ones deleted"), ("folded", "folded ones deleted"), ("vertices", "vertices parted"),
                    ("turned", "triangles turned")) if n[k] or k in ("bad", "fins", "vertices", "turned")]
                said = " ".join(said[:2]) + ", " + ", ".join(said[2:])
                if any(n.values()):
                    mc.replace_mesh(ob, mc.positions(ob.data)[was["verts"]], T2[:, [0, 2, 1]] if mc.mirrored(ob) else T2,
                                    F[was["tris"]], was["verts"])
                    note = mc.modifiers_note(ob)
                V, T = V2, T2
                out.append(f"{ob.name}: {said}{note}")
            checks = check_mesh(V, T, self.check_intersect, angle)
            i = mc.info(V, T)
            lines.append(f"{ob.name}: {i['triangles']} triangles, {i['vertices']} vertices, {i['boundaries']} boundaries, "
                         f"{i['components']} components")
            lines += [f"  {k}: {'pass' if not len(v) else f'fail ({len(v)} triangles)'}" for k, v in checks.items()]
            if self.action == "CHECK":
                at = np.concatenate([F[v] for v in checks.values()]) if len(T) else np.zeros(0, np.int64)
                failed |= len(at) > 0
                if len(at):
                    sel = np.zeros(len(ob.data.polygons), bool)
                    sel[at] = True
                    ob.data.vertices.foreach_set("select", np.zeros(len(ob.data.vertices), bool))
                    ob.data.edges.foreach_set("select", np.zeros(len(ob.data.edges), bool))
                    ob.data.polygons.foreach_set("select", sel)
                bad = [f"{len(v)} at '{k}'" for k, v in checks.items() if len(v)]
                out.append(f"{ob.name}: " + ("triangles at fault: " + ", ".join(bad) if bad else "all checks passed")
                           + f"; {i['boundaries']} boundaries, {i['components']} components")
                if i["triangles"] and i["components"] == i["triangles"] > 1:
                    out[-1] += "; no two triangles are joined: Mesh Weld Vertices first"
            elif i["triangles"] and i["components"] == i["triangles"] > 1:
                out[-1] += "; no two triangles are joined: Mesh Weld Vertices first"
        self.result = "\n".join(lines)
        if not out:
            return {'CANCELLED'}
        self.report({'WARNING'} if failed else {'INFO'}, "Mesh Repair: " + "; ".join(out))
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
        from . import meshcore as mc
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        made = []
        for ob in ms:
            V, T, _F = mc.arrays(ob)
            if not len(T):
                continue
            if self.output == "SOLID":               # (where borders only touch at a vertex each gets its own walls)
                V, T, _old = _part_touching(V, T)
            W = V - self.distance * edge_normals(V, T)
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
            new = mc.new_object("MeshOffset", P, F, ob)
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
    which: EnumProperty(name="Boundaries", default="ALL", items=[
        ("ALL", "All", "Every gap within the Tolerance is closed"),
        ("CLICK", "Click them", "Only the gaps between the boundaries clicked in the view (Alias)")])
    borders: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'}, description="JSON: one vertex of each boundary that counts")

    def execute(self, context):
        from . import meshcore as mc, meshholes as mh
        ms = self.meshes(context)
        if not ms:
            return {'CANCELLED'}
        only = None
        if self.borders:
            at = set(json.loads(self.borders))
            V, T, _F = mc.arrays(ms[0])
            only = {int(v) for b in mh.borders(V, T) if at & set(b.verts.tolist()) for v in b.verts}
            ms = ms[:1]
        elif self.which == "CLICK" and meshselect.start_in_view(bpy.ops.surfcore.mesh_stitch_click, tolerance=self.tolerance):
            return {'FINISHED'}
        total = added = over = 0

        def stitch(bm, tol):
            many = sum(len(e.link_faces) > 2 for e in bm.edges)
            return (*stitch_borders(bm, tol, tol, only=only), sum(len(e.link_faces) > 2 for e in bm.edges) - many)
        for ob in ms:
            w, n, m = _in_world(ob, self.tolerance, stitch)
            total += w
            added += n
            over += max(m, 0)
        self.report({'WARNING'} if over else {'INFO'}, f"Mesh Stitch: {total} vertices welded, {added} put into a border edge opposite"
                    + (f"; {over} edges have more than two triangles now: the Tolerance is too large for these triangles (Undo, or Mesh Repair)" if over else ""))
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
        if not any(len(m.data.polygons) for m in ms):
            self.report({'WARNING'}, "Mesh Cut: the picked mesh has no faces")
            return {'CANCELLED'}
        lines = [curve_points(world(c)) for c in cs]
        out, bad, split, cut = [], 0, [], 0
        for m in ms:
            n0, n1, ne, missed = mesh_cut(m, lines)
            bad += missed
            cut += ne
            out.append(f"{m.name}: {n0} -> {n1} components")
            if n1 > 1:
                split.append(m.name)
        if not cut:
            self.report({'WARNING'}, "Mesh Cut: nothing cut: the picked curves do not run across the mesh")
            return {'FINISHED'}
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
    s = context.preferences.system.ui_scale or 1.0      # 0 in a background Blender (no window)
    w, h, gap = int(64 * s), int(24 * s), int(6 * s)
    from .prompts import sidebar_width
    right = region.width - int(12 * s) - sidebar_width(area, region)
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
        from .prompts import running
        running(self, self._end)                 # another tool chosen: the step ends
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
            region = next((r for r in self.area.regions if r.type == 'WINDOW' and 0 <= event.mouse_x - r.x < r.width
                           and 0 <= event.mouse_y - r.y < r.height), None)              # (Four Panes: the one under the mouse)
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
        from . import viewmath as view3d_utils
        ob = bpy.data.objects.get(self.mesh)
        rv3d = region.data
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
            def fn(bm, tol):
                n0 = len(bm.verts)
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=tol)
                return n0 - len(bm.verts)
            n = _in_world(ob, self.tolerance, fn)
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


CLASSES = (SURFCORE_OT_mesh_intersect, SURFCORE_OT_mesh_cut, SURFCORE_OT_mesh_cut_components, SURFCORE_OT_mesh_weld_vertices, SURFCORE_OT_nurbs_to_mesh, SURFCORE_OT_subdiv_to_mesh, SURFCORE_OT_disp_map_to_mesh, SURFCORE_OT_mesh_boundaries,
           SURFCORE_OT_mesh_project_curve, SURFCORE_OT_mesh_project_normal, SURFCORE_OT_cloud_to_mesh,
           SURFCORE_OT_mesh_smooth, SURFCORE_OT_mesh_reduce,
           SURFCORE_OT_mesh_hole_fill, *meshpatch.CLASSES, meshedge.SURFCORE_OT_mesh_collar, *meshposition.CLASSES,
           meshedge.SURFCORE_OT_mesh_theoretical, meshedge.SURFCORE_OT_mesh_edge_reconstruct, SURFCORE_OT_mesh_bridge,
           SURFCORE_OT_mesh_repair, SURFCORE_OT_mesh_offset, SURFCORE_OT_mesh_stitch,
           SURFCORE_OT_mesh_reverse)


def register():
    from .prompts import PICKS, prepare
    from .units import real_lengths
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c.bl_idname in PICKS else real_lengths(c))   # length options in real units
    meshselect.register()
    meshpatch.register_scene()


def unregister():
    meshpatch.unregister_scene()
    meshselect.unregister()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
