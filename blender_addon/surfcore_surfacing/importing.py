# SPDX-License-Identifier: GPL-3.0-or-later
"""IGES import (trimmed surfaces) and Pick Chain.

File > Import > IGES (Surfcore): every face becomes a Surfcore surface (its NURBS cage,
controls off, as in Alias) with its trim loops kept in obj["sc_trim"]; the displayed
surface is cut to the trim (holes included). Free curves become Surfcore curves.

IGES structure as Alias reads it (alias_check/STRUCTURED_IGES_2027.md): the file becomes a group
(an empty, the objects parented to it); IGES groups (402) become groups inside it, nested groups
flattened; every level but 0 becomes an Alias layer, here a collection shared by all imports, named
after the level's 406/3 name or "LEVEL<n>" and coloured like a coloured entity on it; objects are
named by their 406/15 name or DE label; blanked entities are hidden.
Subfigure instances (408 of a 308 definition, nested ones too) are copied into place, each copy a group
named like Alias names it (the instance's name or label, repeats numbered Motor, Motor#2 ...), nested
instances as groups inside it.

Pick Chain (pick mode "Chain", as Alias' Pick > Pick Chain): clicking one surface picks
every surface reachable over shared edges whose gap is within the G0 tolerance and, with
"Tangent" on, whose normals agree within the G1 angle. A sharp edge stops the spread,
so one click on the inside of a part picks its whole B side. Ctrl+click adds a chain,
right click removes one. Grow / Shrink add or remove one ring of neighbours.
"""
import json
import os

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, StringProperty
from mathutils import geometry

from .units import real_length_property
from .tips import tip

TRIM_KEY = "sc_trim"
GROUP_KEY = "sc_group"          # on empties: an Alias group (imported file or IGES 402 group)
LAYER_KEY = "sc_layer"          # on collections: an Alias layer (IGES level)

# Blender's collection colour tags, roughly as RGB, to pick the nearest for a layer colour
_TAGS = {"COLOR_01": (0.9, 0.25, 0.2), "COLOR_02": (0.95, 0.6, 0.15), "COLOR_03": (0.95, 0.9, 0.2),
         "COLOR_04": (0.3, 0.75, 0.3), "COLOR_05": (0.2, 0.45, 0.9), "COLOR_06": (0.6, 0.35, 0.85),
         "COLOR_07": (0.9, 0.4, 0.7), "COLOR_08": (0.5, 0.35, 0.25)}


def _color_tag(rgb):
    return min(_TAGS, key=lambda t: sum((a - b) ** 2 for a, b in zip(_TAGS[t], rgb)))


def layer_collection(context, name, color=None):
    """The Alias layer `name` as a collection under the scene (layers are global: reused by later imports)."""
    coll = next((c for c in bpy.data.collections if c.get(LAYER_KEY) == name), None)
    if coll is None:
        coll = bpy.data.collections.new(name)
        coll[LAYER_KEY] = name
    if coll.name not in context.scene.collection.children:
        context.scene.collection.children.link(coll)
    if color is not None and "sc_layer_color" not in coll:
        coll["sc_layer_color"] = list(color)
        coll.color_tag = _color_tag(color)
    return coll


def warning_summary(warnings):
    """(the commonest reason among the import's warnings, how often), without the file name and the entity
    ("<file>: trimmed surface 12: surface type 114 is not supported" -> "surface type 114 is not supported"),
    shown in the report, so a file whose surfaces are skipped says why."""
    from collections import Counter
    count = Counter(w.split(": ", 1)[-1].split(": ", 1)[-1] for w in warnings)
    return count.most_common(1)[0] if count else ("", 0)


def new_group(context, name, parent=None):
    """An Alias group node: an empty at the origin (identity transform)."""
    g = bpy.data.objects.new(name, None)
    g.empty_display_size = 0.0
    g[GROUP_KEY] = True
    context.collection.objects.link(g)
    if parent is not None:
        g.parent = parent
    return g


def _parent(ob, group):
    """Parent `ob` to an identity group without moving it."""
    mw = ob.matrix_world.copy()
    ob.parent = group
    ob.matrix_parent_inverse = group.matrix_world.inverted()
    ob.matrix_world = mw


def _paint(ob, rgb):
    """Object colour on the object and its display child (seen with Viewport Shading > Color > Object)."""
    if rgb is None:
        return
    for o in _with_display(ob):
        o.color = (rgb[0], rgb[1], rgb[2], 1.0)


def _with_display(ob):
    """The object and its display child (fast: see display_child)."""
    from . import display_child
    d = display_child(ob)
    return [ob] if d is None else [ob, d]


def _core():
    from . import sc
    return sc


# --------------------------------------------------------------------------- trimmed display

def _inside(pt, loops):
    """Even-odd rule over all loops (outer + holes)."""
    x, y = pt
    c = False
    for lp in loops:
        n = len(lp)
        j = n - 1
        for i in range(n):
            xi, yi = lp[i]
            xj, yj = lp[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi:
                c = not c
            j = i
    return c


def _inside_many(pts, loops, budget=2_000_000):
    """Even-odd rule for many points at once (numpy). A horizontal ray from a point can only cross the
    loop edges that span the point's height, so the edges are sorted into height bands and each point is
    tested against its band only (exact, and dozens of times faster on the long trim loops of IGES
    files: a face with a 4000-point loop took 80 ms). Within a band the points go in blocks so that a
    block times the band's edges stays within `budget` values."""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    inside = np.zeros(len(P), dtype=bool)
    if not len(P):
        return inside
    px, py = P[:, 0], P[:, 1]
    for lp in loops:
        L = np.asarray(lp, dtype=np.float64)
        if len(L) < 3:
            continue
        xi, yi = L[:, 0], L[:, 1]
        xj, yj = np.roll(xi, 1), np.roll(yi, 1)
        lo_e, hi_e = np.minimum(yi, yj), np.maximum(yi, yj)
        y0, y1 = float(lo_e.min()), float(hi_e.max())
        cand = np.nonzero((py >= y0) & (py <= y1))[0]        # outside the loop's height: no crossing
        if not len(cand):
            continue
        nb = int(min(256, max(1, len(L) // 16)))
        h = (y1 - y0) / nb or 1.0
        band = np.clip(((py[cand] - y0) / h).astype(np.int64), 0, nb - 1)
        e_lo = np.clip(((lo_e - y0) / h).astype(np.int64), 0, nb - 1)
        e_hi = np.clip(((hi_e - y0) / h).astype(np.int64), 0, nb - 1)
        order = np.argsort(band, kind="stable")
        cuts = np.searchsorted(band[order], np.arange(nb + 1))
        for b in range(nb):
            sel = cand[order[cuts[b]:cuts[b + 1]]]
            if not len(sel):
                continue
            ed = np.nonzero((e_lo <= b) & (e_hi >= b))[0]
            if not len(ed):
                continue
            Xi, Yi, Xj, Yj = xi[ed][None, :], yi[ed][None, :], xj[ed][None, :], yj[ed][None, :]
            step = max(1, budget // len(ed))
            for a in range(0, len(sel), step):
                part = sel[a:a + step]
                x, y = px[part][:, None], py[part][:, None]
                cond = (Yi > y) != (Yj > y)
                with np.errstate(divide='ignore', invalid='ignore'):
                    xc = (Xj - Xi) * (y - Yi) / (Yj - Yi) + Xi
                inside[part] ^= (np.count_nonzero(cond & (x < xc), axis=1) % 2).astype(bool)
    return inside


def trim_regions(loops):
    """Group trim loops into regions [(outer, [holes])] by nesting depth (even-odd rule): a surface
    trimmed by Tubular Offset (Automatic) keeps two separate outer loops in one surface, as in Alias."""
    loops = [lp for lp in loops if len(lp) >= 3]
    if len(loops) <= 1:
        return [(lp, []) for lp in loops]
    arrays = [np.asarray(lp, dtype=np.float64) for lp in loops]      # (once: files carry loops of 60 000 points)
    firsts = np.array([lp[0][:2] for lp in loops], dtype=np.float64)
    hit = [_inside_many(firsts, [L]) for L in arrays]
    inside = [[j for j in range(len(loops)) if j != i and hit[j][i]] for i in range(len(loops))]
    outers = [i for i in range(len(loops)) if len(inside[i]) % 2 == 0]
    regions = {i: [] for i in outers}
    for i in range(len(loops)):
        if i in regions:
            continue
        hosts = [j for j in inside[i] if j in regions]
        if hosts:      # the innermost containing outer loop
            regions[max(hosts, key=lambda j: len(inside[j]))].append(loops[i])
    return [(loops[i], regions[i]) for i in outers]


DISPLAY_LOOP_POINTS = 4000


def _thin(lp, most=DISPLAY_LOOP_POINTS):
    """At most `most` points of a trim loop for the display (files can carry 60 000); the stored
    loop is not changed."""
    n = len(lp)
    if n <= most:
        return lp
    idx = sorted(set(int(round(k * (n - 1) / (most - 1))) for k in range(most)))
    return [lp[i] for i in idx]


DISPLAY_LOOP_TOL = 5e-5      # display only: how far the drawn trim edge may leave the file's trim polyline, in the
                             # surface's parameter range scaled to 0..1 (finer than the 32-step display grid)


def _simplify(lp, tol=DISPLAY_LOOP_TOL):
    """A closed trim loop thinned for the display: files carry thousands of points per loop, most of them on
    straight or gently curved stretches, and each one cost time in every step of the display (inside tests,
    triangulation, evaluation). Passes over the whole loop at once (numpy): every other point lying within tol / 3
    of the line between its neighbours goes, until none does (the loop then stays within tol of the original)."""
    P = np.asarray(lp, dtype=np.float64)
    n = len(P)
    if n <= 8:
        return lp
    idx = np.arange(n)
    t2 = (tol / 3.0) ** 2
    idle = 0
    for k in range(64):
        m = len(idx)
        if m <= 8:
            break
        C = P[idx]
        A, B = np.roll(C, 1, axis=0), np.roll(C, -1, axis=0)
        d = B - A
        L = (d * d).sum(1)
        tt = np.clip(np.where(L > 0, ((C - A) * d).sum(1) / np.where(L > 0, L, 1.0), 0.0), 0.0, 1.0)
        dist = ((C - (A + tt[:, None] * d)) ** 2).sum(1)
        rem = (dist <= t2) & (np.arange(m) % 2 == k % 2)
        rem[0] = False
        if not rem.any():
            idle += 1
            if idle >= 2:                       # neither parity drops anything more
                break
            continue
        idle = 0
        idx = idx[~rem]
    return [lp[i] for i in idx]


def _densify(lp, h):
    """A closed loop with points added so that no edge is longer than `h` (in 0..1 parameter units): a straight
    trim edge in u, v is mostly curved on the surface, and the display must follow it as closely as the grid
    inside does (the thinning and the reader's corners-only polylines leave long edges)."""
    P = np.asarray(lp, dtype=np.float64)
    if len(P) < 2:
        return lp
    Q = np.roll(P, -1, axis=0)
    n = np.maximum(1, np.ceil(np.hypot(*(Q - P).T) / h).astype(np.int64))
    if int(n.max()) == 1:
        return lp
    seg = np.repeat(np.arange(len(P)), n)
    f = (np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n, n)
    out = P[seg] + (Q[seg] - P[seg]) * f[:, None]
    return [tuple(q) for q in out.tolist()]


def face_steps(surf, loops, scale, steps=32):
    """The steps of a trimmed face's display (trimmed_mesh_arrays): they go over the whole surface, so a small face on a
    large curved surface gets more, else its edge is drawn with chords (1.1 mm off on a strip 32 mm long)."""
    sc = _core()
    if min(scale) < 1.0 and max(scale) < 1.0 or not hasattr(sc, "face_steps"):
        return steps
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    return sc.face_steps(surf, (ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]), loops, steps, scale)


def trimmed_mesh_arrays(surf, loops, steps=32, scale=(1.0, 1.0)):
    """The trimmed display as numpy arrays: points (n, 3), unit normals (n, 3), triangles (t, 3) int32, uvs (n, 2).
    The steps around Blender's constrained triangulation run in the Rust core (surfcore/src/trimmesh.rs, a port of
    `_trimmed_mesh_py` below): in Python they were most of an IGES import's time (42 of 66 s for 2614 faces).
    scale: the core's display_scale, for a display without points along a surface's straight directions."""
    sc = _core()
    if not hasattr(sc, "trim_mesh_prepare"):
        pts, nrm, tris, uvs = _trimmed_mesh_py(surf, loops, steps)
        return (np.asarray(pts, dtype=np.float64).reshape(-1, 3), np.asarray(nrm, dtype=np.float64).reshape(-1, 3),
                np.asarray(tris, dtype=np.int32).reshape(-1, 3), np.asarray(uvs, dtype=np.float64).reshape(-1, 2))
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    dom = (ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1])
    verts2d, edges = sc.trim_mesh_prepare(dom, loops, steps, scale)
    out = geometry.delaunay_2d_cdt(verts2d, edges, [], 0, 1e-9)
    p, n, t, uv = sc.trim_mesh_finish(surf, dom, loops, steps, verts2d, out[0], out[3], out[2], scale)
    return (np.frombuffer(p, dtype=np.float64).reshape(-1, 3), np.frombuffer(n, dtype=np.float64).reshape(-1, 3),
            np.frombuffer(t, dtype=np.uint32).astype(np.int32).reshape(-1, 3), np.frombuffer(uv, dtype=np.float64).reshape(-1, 2))


def trimmed_mesh(surf, loops, steps=32):
    """(verts, normals, triangles, uvs) of the surface cut to its trim loops, as lists."""
    P, N, T, UV = trimmed_mesh_arrays(surf, loops, steps)
    return P.tolist(), N.tolist(), [tuple(t) for t in T.tolist()], [tuple(q) for q in UV.tolist()]


def fill_triangles(me, P, T):
    """An empty mesh filled with points P (n, 3) and triangles T (t, 3) through raw arrays (Mesh.from_pydata
    flattens Python tuples: a third of a trimmed display's time)."""
    nt = len(T)
    me.vertices.add(len(P))
    me.vertices.foreach_set("co", np.ascontiguousarray(P, dtype=np.float32).reshape(-1))
    me.loops.add(3 * nt)
    me.polygons.add(nt)
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * nt, 3, dtype=np.int32))
    me.polygons.foreach_set("vertices", np.ascontiguousarray(T, dtype=np.int32).reshape(-1))
    if nt:
        me.update(calc_edges=True)


def _trimmed_mesh_py(surf, loops, steps=32):
    """(verts, normals, triangles, uvs) of the surface cut to its trim loops (Python; the reference for the Rust path)."""
    sc = _core()
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    u0, u1 = ku[du], ku[len(ku) - du - 1]
    v0, v1 = kv[dv], kv[len(kv) - dv - 1]
    su, sv = (u1 - u0) or 1.0, (v1 - v0) or 1.0
    norm = lambda p: ((p[0] - u0) / su, (p[1] - v0) / sv)
    nl = [_densify(_thin(_simplify([norm(p) for p in lp])), 1.0 / steps) for lp in loops if len(lp) >= 3]
    verts2d, edges = [], []
    for lp in nl:
        base = len(verts2d)
        pts = lp[:-1] if lp[0] == lp[-1] else lp
        verts2d += pts
        n = len(pts)
        edges += [(base + k, base + (k + 1) % n) for k in range(n)]
    # inner points in rows along u, every other row shifted half a step (a square grid has four points on a
    # circle in every cell: the triangulation then depends on the order of the points, and a mirrored surface's
    # display came out different; this lattice has no such ties, and is symmetric in u and in v)
    g = np.linspace(0.0, 1.0, steps + 1)
    mid = 0.5 * (g[:-1] + g[1:])
    grid = np.concatenate([np.stack([g if j % 2 == 0 else mid, np.full(len(g) - j % 2, b)], 1)
                           for j, b in enumerate(g)])
    verts2d += [tuple(q) for q in grid[_inside_many(grid, nl)].tolist()]
    out = geometry.delaunay_2d_cdt(verts2d, edges, [], 0, 1e-9)
    vco, _e, faces, orig = out[0], out[1], out[2], out[3]
    # the triangles inside the trim and their vertices, renumbered (numpy: the Python loops here were half
    # of a trimmed surface's display time)
    V = np.array([tuple(v) for v in vco], dtype=np.float64).reshape(-1, 2)
    src = np.array([o[0] if len(o) else -1 for o in orig], dtype=np.int64)
    if len(src) == len(V) and (src >= 0).any():    # the CDT's coordinates are float32: back to the input's
        W = np.asarray(verts2d, dtype=np.float64).reshape(-1, 2)
        V[src >= 0] = W[src[src >= 0]]
    F = np.array([f for f in faces if len(f) == 3], dtype=np.int64).reshape(-1, 3)
    if len(F):
        F = F[_inside_many(V[F].mean(axis=1), nl)]
        e1, e2 = V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]
        F = F[np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) > 1e-14]     # flat ones along a straight trim
        # edge (its points in a row, float32 in the CDT) cover nothing and came and went with rounding
    used, inv = np.unique(F, return_inverse=True)
    tris = [tuple(t) for t in inv.reshape(-1, 3).tolist()]
    uvs = [tuple(p) for p in np.stack([u0 + V[used, 0] * su, v0 + V[used, 1] * sv], 1).tolist()]
    pts, nrm = sc.surface_eval(surf, uvs)
    return pts, nrm, tris, uvs


def set_point_normals(me, N):
    """The display's normals per point, as Blender 5's float custom normal attribute (written from a buffer:
    normals_split_custom_set_from_vertices took 0.9 ms per surface). Points without a surface normal (zero
    vector, e.g. a degenerate corner) take the mesh's own vertex normal, as that call did."""
    N = np.ascontiguousarray(N, dtype=np.float32).reshape(-1, 3)
    if len(N) != len(me.vertices):
        return
    zero = (N * N).sum(1) < 0.25
    if zero.any():
        auto = np.zeros(3 * len(N), np.float32)
        me.vertices.foreach_get("normal", auto)
        N = N.copy()
        N[zero] = auto.reshape(-1, 3)[zero]
    a = me.attributes.get("custom_normal")
    if a is not None:
        me.attributes.remove(a)
    a = me.attributes.new("custom_normal", 'FLOAT_VECTOR', 'POINT')
    a.data.foreach_set("vector", N.reshape(-1))


def rebuild_trimmed_display(ob, loops=None, material=None, full=False):
    """Display mesh for a trimmed surface (called by rebuild_display). `loops`: the trim loops when the caller
    has them (the import: no reading back of the JSON just stored); `material`: see rebuild_display."""
    from . import DISPLAY_KEY, display_child, surface_tuple, collections_of, new_cage_collections
    from . import SPARSE_KEY, _prepared, display_scale, emptied_mesh, new_display_mesh, display_material_at_creation
    from mathutils import Matrix
    if loops is None:
        loops = json.loads(ob[TRIM_KEY])["loops"]
    surf = surface_tuple(ob)
    scale = display_scale(surf, full)
    pts, nrm, tris, uvs = trimmed_mesh_arrays(surf, loops, face_steps(surf, loops, scale), scale)
    disp = display_child(ob)
    pre = _prepared.pop(ob.as_pointer(), None) if disp is None else None
    me = (pre.data if pre is not None else
          new_display_mesh(ob.name + " surface", [display_material_at_creation(material)]) if disp is None
          else emptied_mesh(disp, ob.name + " surface"))
    fill_triangles(me, pts, tris)      # smooth (no sharp_face attribute)
    if scale != (1.0, 1.0):
        me[SPARSE_KEY] = tuple(0 if c < 1.0 else 1 for c in scale)
    if disp is None:
        disp = pre or bpy.data.objects.new(ob.name + " surface", me)
        colls = new_cage_collections(ob)
        for coll in (colls if colls is not None else collections_of(ob)):
            coll.objects.link(disp)
        disp.parent = ob
        disp.matrix_parent_inverse = Matrix.Identity(4)
        disp[DISPLAY_KEY] = True
    if disp.name != ob.name + " surface":      # a renamed surface: keep the display findable by name (fast lookup)
        disp.name = ob.name + " surface"
    from . import remember_display
    remember_display(ob, disp)
    from .visual import put_normals
    put_normals(ob, disp, nrm)
    from .curveval import store_uv
    store_uv(me, uvs)
    me.update()
    from . import sign_display
    sign_display(ob, me)
    from . import curveval
    curveval.refresh_object(ob)


# --------------------------------------------------------------------------- import

class _ImportCAD:
    """Shared IGES/STEP import. A mixin, not an Operator: registering a subclass of a registered
    operator class makes Blender lose the parent's callbacks ("could not find function execute")."""
    bl_options = {'REGISTER', 'UNDO', 'PRESET'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'HIDDEN', 'SKIP_SAVE'})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={'HIDDEN', 'SKIP_SAVE'})
    units: EnumProperty(name="Units", items=[
        ("SCENE", "Convert to scene units", "Use the file's unit and the scene's Unit Scale: 1000 mm become 1 m in a "
                                            "default scene, 1000 Blender units with Unit Scale 0.001 (millimetres)"),
        ("KEEP", "Keep numbers", "One file unit becomes one Blender unit, whatever the file's unit")], default="SCENE")
    curves: BoolProperty(name="Curves", default=True, description="Import the free curves of the file")
    structure: BoolProperty(name="Layers and groups", default=True,
                            description="Levels become layer collections, groups become group empties "
                                        "(as Alias reads the file); off: one collection per file")
    materials: BoolProperty(name="Colours as materials", default=True,
                            description="Every IGES colour becomes a material on the surfaces of that colour")

    def invoke(self, context, event):
        dropped = (self.filepath and os.path.isfile(self.filepath)) or (self.directory and any(f.name for f in self.files))
        if dropped:                                     # dragged onto the window: just the options
            return context.window_manager.invoke_props_dialog(self)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        for p in ("units", "curves", "structure", "materials"):
            col.prop(self, p)

    def _paths(self):
        names = [f.name for f in self.files if f.name]
        if names and self.directory:
            return [os.path.join(self.directory, n) for n in names]
        return [self.filepath] if self.filepath else []

    LABEL = "Surfcore IGES:"
    FILE_GROUP = True       # the file's objects in a group named after it (as Alias imports IGES and STEP)

    @staticmethod
    def _kind(path):
        return "STEP" if path.lower().endswith((".stp", ".step")) else "IGES"

    def _read(self, path):
        """(faces, curves, unit_mm, warnings, structure or None, colour names by entity) of one file."""
        from . import iges_info
        sc = _core()
        structure, cnames = None, {}
        if self._kind(path) == "STEP":
            if hasattr(sc, "read_step_structured"):
                # assembly instances as groups, solids as shells (v0.402.0)
                faces, curves, unit_mm, warnings, structure = sc.read_step_structured(path)
                cnames = {m[0]: (tuple(m[3]), m[4]) for m in structure[0] if m is not None and m[3] is not None}
            else:
                faces, curves, unit_mm, warnings = sc.read_step(path)
        else:
            faces, curves, unit_mm, warnings, structure = sc.read_iges_structured(path)
            metas0 = [m for m in list(structure[0]) + list(structure[1]) if m is not None]
            if metas0 and len(metas0[0]) > 4:     # the core names the colours (a second pass over the file took seconds)
                cnames = {m[0]: (tuple(m[3]), m[4]) for m in metas0 if m[3] is not None}
            else:
                cnames = iges_info.colour_names(path)
        return faces, curves, unit_mm, warnings, structure, cnames

    def _finish(self, context, d):
        """What only some formats have, after a file's objects are made (wireio.py)."""

    def execute(self, context):
        # Python's cyclic garbage collector paused: an import makes millions of small lists and tuples (none in
        # cycles), and its collections, each walking all live objects, took 4 of 38 s on 2614 faces
        import gc
        from . import displays_made_here
        was = gc.isenabled()
        gc.disable()
        try:
            with displays_made_here():
                return self._execute(context)
        finally:
            if was:
                gc.enable()

    def _execute(self, context):
        from . import REPORT_KEY, collections_of, create_cage, mm_per_unit, prepare_objects, rebuild_display, to_local
        from . import cadio, construct
        from . import curves as crv_mod
        sc = _core()
        totals, all_warn, made_all, hidden_all, mats = [0, 0, 0], [], [], [], {}
        for path in self._paths():
            try:
                faces, curves, unit_mm, warnings, structure, cnames = self._read(path)
            except Exception as e:  # malformed files must never end in a traceback
                self.report({'ERROR'}, f"{os.path.basename(path)}: cannot read the file ({e})")
                continue
            # IGES: an entity without a colour takes its level's; STEP: what the file marks invisible is shown (as Alias 2027.1)
            is_iges, is_step = self._kind(path) == "IGES", self._kind(path) == "STEP"
            warnings = list(warnings)
            scale = unit_mm / mm_per_unit(context.scene) if self.units == "SCENE" else 1.0
            name = os.path.splitext(os.path.basename(path))[0]
            shells = []
            if structure is not None:
                fmeta, cmeta, groups, level_names = structure[:4]
                shells = list(structure[4]) if len(structure) > 4 else []
                points = list(structure[6]) if len(structure) > 6 else []
                group_parents = list(structure[5]) if len(structure) > 5 else []
            else:
                fmeta, cmeta, groups, level_names = [None] * len(faces), [None] * len(curves), [], []
                points = []
            group_parents = group_parents if structure is not None else []
            if not self.curves:
                curves, cmeta, points = [], [], []
            use_structure = structure is not None and self.structure
            if use_structure:
                coll = context.collection          # level 0: the current collection (Alias: DefaultLayer)
            else:
                coll = bpy.data.collections.new(name)
                context.scene.collection.children.link(coll)
            metas = [m for m in list(fmeta) + list(cmeta) + [p[2] for p in points] if m is not None]
            # a layer's colour: that of a coloured entity on it (Alias), with the file's colour name (STEP's layers have
            # no colour: an item without one stays without)
            layer_col = {}
            for m in metas if is_iges else ():
                if m[1] > 0 and m[3] is not None and m[1] not in layer_col:
                    layer_col[m[1]] = cnames.get(m[0], (tuple(m[3]), ""))
            layers, group_of, file_group = {}, {}, None
            if use_structure:
                names = dict(level_names)
                for m in metas:
                    lv = m[1]
                    if lv > 0 and lv not in layers:
                        c = layer_collection(context, names.get(lv, f"LEVEL{lv}"),
                                             layer_col[lv][0] if lv in layer_col else None)
                        c[cadio.LEVEL_KEY] = int(lv)
                        layers[lv] = c
                # Alias names the file's group with characters other than letters, digits and _ as _
                # (a file "X-Part+1+.igs" gives X_Part_1_, Alias 2027.1)
                if self.FILE_GROUP:
                    file_group = new_group(context, "".join(c if c.isascii() and (c.isalnum() or c == "_") else "_"
                                                            for c in name))
                    file_group[cadio.FILE_KEY] = True
                # subfigure instances nest (group_parents: the index of the group around each, parents first)
                made = []
                group_objects = made
                for k, (gname, members) in enumerate(groups):
                    up = group_parents[k] if k < len(group_parents) else -1
                    g = new_group(context, gname, made[up] if 0 <= up < k else file_group)
                    made.append(g)
                    for de in members:
                        group_of.setdefault(de, g)
            else:
                group_objects = []
            hidden = []

            moved = set()        # pointers of objects moved from the import collection to a layer

            def colour_of(m, own_rgb):
                """(rgb, name) from the file: the entity's own colour, else its layer's; or None."""
                if m is not None:
                    de, lv = m[0], m[1]
                    if de in cnames:
                        return cnames[de]
                    if m[3] is not None:
                        return (tuple(m[3]), "")
                    if lv > 0 and lv in layer_col:
                        return layer_col[lv]
                    return None
                return (tuple(own_rgb), "") if own_rgb is not None else None

            def place(ob, m, own_rgb):
                """Colour (own, else its layer's), layer, group and visibility from the file."""
                col = colour_of(m, own_rgb)
                if col is not None:
                    cadio.apply_color(ob, col[0], col[1], self.materials, mats)
                if m is None:
                    return
                de, lv, hide = m[0], m[1], m[2]
                if use_structure:
                    if lv > 0:
                        for o in _with_display(ob):
                            # made in the import collection only (a lookup of its collections scans them all)
                            try:
                                coll.objects.unlink(o)
                            except RuntimeError:
                                for c in collections_of(o):
                                    c.objects.unlink(o)
                            layers[lv].objects.link(o)
                            moved.add(o.as_pointer())
                    up = group_of.get(de, file_group)
                    if up is not None:
                        _parent(ob, up)
                if hide and not is_step:        # (Alias 2027.1 shows what a STEP file marks INVISIBILITY)
                    hidden.append(ob)

            made, items = [], []
            for k, (label, _surf, _loops, _natural, color) in enumerate(faces):
                col = colour_of(fmeta[k], color)      # the display is made with its colour material (changing
                mat = cadio.color_material(col[0], col[1], mats) if col is not None and self.materials else None
                items.append((label or f"{name} {k + 1}", mat))      # a mesh's materials later walks every object)
            objects = prepare_objects(items)
            for k, (label, surf, loops, natural, color) in enumerate(faces):
                if scale != 1.0:
                    surf = (*surf[:6], [tuple(c * scale for c in p) for p in surf[6]], surf[7])
                ob = create_cage(items[k][0], surf, [coll], objects[k])
                if not natural:
                    ob[TRIM_KEY] = (sc.loops_json(loops) if hasattr(sc, "loops_json")      # json.dumps: seconds
                                    else json.dumps({"loops": loops}))
                try:
                    rebuild_display(ob, None if natural else loops, items[k][1])
                except Exception as e:      # one surface must not stop the import (it stays, without display)
                    ob[REPORT_KEY] = f"Display failed: {e}"
                    warnings.append(f"{label}: display failed ({e})")
                place(ob, fmeta[k], color)
                made.append(ob)
                totals[0] += 1
            # B-rep shells: their faces in a shell collection (as Shell Stitch); faces on a layer stay
            # on it and are linked into the shell too
            obj_of = {fmeta[k][0]: made[k] for k in range(len(faces)) if fmeta[k] is not None}
            in_shell_any = set()
            for sname, members in shells:
                obs = [obj_of[d] for d in members if d in obj_of]
                if not obs:
                    continue
                scoll = bpy.data.collections.new(sname)
                context.scene.collection.children.link(scoll)
                in_shell = set()     # (collections_of and a name test on a collection search: 108 s on 18 000 faces)
                for o in obs:
                    o["sc_shell"] = scoll.name
                    for o2 in _with_display(o):
                        p2 = o2.as_pointer()
                        if p2 not in moved and p2 not in in_shell_any:     # still only in the import collection
                            coll.objects.unlink(o2)
                        if p2 not in in_shell:
                            scoll.objects.link(o2)
                            in_shell.add(p2)
                            in_shell_any.add(p2)
            for k, (label, c) in enumerate(curves):
                deg, knots, pts, w = c
                pts = [tuple(x * scale for x in p) for p in pts]
                ob = crv_mod.new_curve_object(context, label or f"{name} curve {k + 1}", "IMPORT", pts[0])
                for col in list(ob.users_collection):
                    col.objects.unlink(ob)
                coll.objects.link(ob)
                crv_mod.write_curve(ob, (deg, list(knots), to_local(ob, pts), w), controls=False)
                crv_mod.rebuild_display(ob)
                place(ob, cmeta[k] if k < len(cmeta) else None, None)
                made.append(ob)
                totals[1] += 1
            # points (IGES 116, STEP points of geometric sets): construction Points
            for k, (label, p, meta) in enumerate(points):
                ob = construct.imported_point(context, label or f"{name} point {k + 1}", [x * scale for x in p], coll)
                place(ob, meta, None)
                made.append(ob)
                totals[2] += 1
            self._finish(context, {"made": made, "layers": layers, "groups": group_objects, "place": place, "collection": coll,
                                   "scale": scale, "name": name, "totals": totals, "warnings": warnings})
            # blanked entities: invisible, as Alias (after all linking: hide_set needs the view layer)
            for ob in hidden:
                for o in _with_display(ob):
                    o.hide_set(True)
            made_all += made
            hidden_all += hidden
            all_warn += [f"{name}: {w}" for w in warnings]
        from . import fresh_displays           # displays built above: the next depsgraph update leaves them
        fresh_displays.update(o.name for o in made_all)
        invalidate_contacts()
        if not made_all:
            if not all_warn:
                self.report({'WARNING'}, "No surfaces or curves imported")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        shown = [o for o in made_all if o not in hidden_all]
        for o in shown:
            o.select_set(True)
        if shown:
            context.view_layer.objects.active = shown[0]
        from . import remember_selection, sync_display_selection
        sync_display_selection(context.view_layer)
        remember_selection(context.view_layer)
        for w in all_warn[:50]:
            print(self.LABEL, w)
        msg = f"Imported {totals[0]} surfaces and {totals[1]} curves"
        if totals[2]:
            msg = f"Imported {totals[0]} surfaces, {totals[1]} curves and {totals[2]} points"
        files = self._paths()
        if len(files) == 1:
            msg += f" from {os.path.basename(files[0])}"
        if mats:
            msg += f", {len({m.name for m in mats.values()})} colours"
        if all_warn:
            reason, n = warning_summary(all_warn)
            msg += f" ({len(all_warn)} warnings, {n} x {reason}; all in the system console)"
        self.report({'WARNING' if all_warn else 'INFO'}, msg)
        return {'FINISHED'}


class SURFCORE_OT_import_iges(_ImportCAD, bpy.types.Operator):
    """Import IGES or STEP: trimmed NURBS surfaces (with holes) and curves as Surfcore objects, with the
    file's layers, groups, names and colours"""
    bl_idname = "surfcore.import_iges"
    bl_label = "Import IGES / STEP (Surfcore)"

    filter_glob: StringProperty(default="*.igs;*.iges;*.stp;*.step", options={'HIDDEN'})


class SURFCORE_OT_import_step(_ImportCAD, bpy.types.Operator):
    """Import a STEP file: trimmed surfaces, shells, curves and points with the file's assembly, layers and colours"""
    bl_idname = "surfcore.import_step"
    bl_label = "Import STEP (Surfcore)"

    filter_glob: StringProperty(default="*.stp;*.step", options={'HIDDEN'})


class SURFCORE_FH_iges(bpy.types.FileHandler):
    """Drag IGES / STEP files onto the 3D view"""
    bl_idname = "SURFCORE_FH_iges"
    bl_label = "IGES / STEP (Surfcore)"
    bl_import_operator = "surfcore.import_iges"
    bl_file_extensions = ".igs;.iges;.stp;.step"

    @classmethod
    def poll_drop(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'


def menu_import(self, context):
    self.layout.operator(SURFCORE_OT_import_iges.bl_idname, text="IGES / STEP (Surfcore, .igs/.iges/.stp/.step)")


# --------------------------------------------------------------------------- Pick Chain

_contacts = {"key": None, "names": [], "list": []}


def invalidate_contacts():
    _contacts["key"] = None


def _fingerprint(o):
    """What the contacts depend on: a script can make new surfaces under old names before the depsgraph handler
    clears the cache (2026-12-15: the smoke test's Gap Check chained a stale neighbour)."""
    me = getattr(o, "data", None)
    nv = len(me.vertices) if me is not None and hasattr(me, "vertices") else 0
    return (o.name, tuple(round(v, 9) for row in o.matrix_world for v in row), hash(str(o.get("sc_cv", ""))),
            hash(str(o.get("sc_surface", ""))), hash(str(o.get(TRIM_KEY, ""))), nv)


def _faces(context):
    from . import is_surface
    from .picking import is_templated
    return [o for o in context.visible_objects if is_surface(o) and not is_templated(o)]


def _loops_of(ob):
    from . import surface_tuple
    if TRIM_KEY in ob:
        return [[tuple(p) for p in lp] for lp in json.loads(ob[TRIM_KEY])["loops"]]
    s = surface_tuple(ob)
    du, dv, ku, kv = s[0], s[1], s[2], s[3]
    u0, u1 = ku[du], ku[len(ku) - du - 1]
    v0, v1 = kv[dv], kv[len(kv) - dv - 1]
    n = 32
    lp = [(u0 + (u1 - u0) * k / n, v0) for k in range(n)] + [(u1, v0 + (v1 - v0) * k / n) for k in range(n)] + \
         [(u1 - (u1 - u0) * k / n, v1) for k in range(n)] + [(u0, v1 - (v1 - v0) * k / n) for k in range(n)]
    return [lp]


def chain_tolerances(scene):
    s = scene.surfcore_chain
    if s.use_construction:
        return scene.surfcore_tol_position, (scene.surfcore_tol_angle if s.tangent else None)
    return s.gap, (s.angle if s.tangent else None)


def contacts(context, gap):
    """Shared edges of all visible surfaces (cached until surfaces change)."""
    from . import surface_tuple
    obs = _faces(context)
    search = max(gap * 10.0, 1e-9)
    key = (tuple(_fingerprint(o) for o in obs), round(search, 12))
    if _contacts["key"] == key:
        return _contacts["names"], _contacts["list"]
    data = [(surface_tuple(o, world=True), _loops_of(o)) for o in obs]
    lst = _core().face_contacts(data, search)
    _contacts.update(key=key, names=[o.name for o in obs], list=lst)
    return _contacts["names"], lst


def neighbours(names, lst, gap, angle):
    nb = {n: set() for n in names}
    sharp = {n: 0 for n in names}
    for a, b, g, ang, _l in lst:
        ok = g <= gap and (angle is None or ang <= angle)
        if ok:
            nb[names[a]].add(names[b])
            nb[names[b]].add(names[a])
        elif g <= gap:
            sharp[names[a]] += 1
            sharp[names[b]] += 1
    return nb, sharp


def chain_from(context, ob):
    gap, angle = chain_tolerances(context.scene)
    names, lst = contacts(context, gap)
    if ob.name not in names:
        return [ob], 0
    nb, sharp = neighbours(names, lst, gap, angle)
    seen, todo = {ob.name}, [ob.name]
    while todo:
        n = todo.pop()
        for m in nb[n]:
            if m not in seen:
                seen.add(m)
                todo.append(m)
    stops = sum(sharp[n] for n in seen)
    return [bpy.data.objects[n] for n in sorted(seen)], stops


class SURFCORE_OT_grow_shrink(bpy.types.Operator):
    """Grow: pick the neighbours of the picked surfaces that pass the chain tolerances.
    Shrink: unpick the picked surfaces at the border of the selection"""
    bl_idname = "surfcore.grow_shrink"
    bl_label = "Grow / Shrink Selection"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}

    grow: BoolProperty(default=True)

    def execute(self, context):
        from . import is_surface
        gap, angle = chain_tolerances(context.scene)
        names, lst = contacts(context, gap)
        nb, _ = neighbours(names, lst, gap, angle)
        from . import display_child, remember_selection
        sel = {o.name for o in context.selected_objects if is_surface(o)}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and is_surface(o.parent)}

        def setsel(name, state):
            ob = bpy.data.objects[name]
            ob.select_set(state)
            d = display_child(ob)
            if d is not None:
                d.select_set(state)
        if self.grow:
            new = {m for n in sel if n in nb for m in nb[n]} - sel
            for n in sel | new:
                setsel(n, True)
            self.report({'INFO'}, f"Grow: +{len(new)} surfaces")
        else:
            touch, _ = neighbours(names, lst, gap, None)     # the edge of the selection: any touching face
            border = {n for n in sel if n in touch and any(m not in sel for m in touch[n])}
            for n in sel:
                setsel(n, n not in border)
            self.report({'INFO'}, f"Shrink: -{len(border)} surfaces")
        remember_selection(context.view_layer)
        return {'FINISHED'}


class SurfcoreChainSettings(bpy.types.PropertyGroup):
    tangent: BoolProperty(name="Tangent (G1)", default=True,
                          description="Continuity: on = G0 and G1 (stop at sharp edges); off = G0 only (any touching edge)")
    use_construction: BoolProperty(name="Use Construction", default=False,
                                   description="Use the construction tolerances (Position, Tangent) of the Surfacing panel")
    gap: real_length_property("gap_m", 1e-5, name="Maximum Gap G0", min=0.0, precision=5,
                              description="Largest gap between two surfaces that still counts as touching (Alias: 0.01 mm)")
    angle: FloatProperty(name="Tangent Angle G1", default=1.0, min=0.0, max=90.0, precision=3,
                         description="Largest angle (degrees) between the surface normals along the shared edge")


def draw_chain_settings(layout, scene):
    s = scene.surfcore_chain
    col = layout.column(align=True)
    col.prop(s, "tangent")
    col.prop(s, "use_construction")
    sub = col.column(align=True)
    sub.enabled = not s.use_construction
    sub.prop(s, "gap")
    sub.prop(s, "angle")
    row = col.row(align=True)
    row.operator("surfcore.grow_shrink", text="Grow").grow = True
    row.operator("surfcore.grow_shrink", text="Shrink").grow = False


CLASSES = (SurfcoreChainSettings, SURFCORE_OT_import_iges, SURFCORE_OT_import_step, SURFCORE_OT_grow_shrink,
           SURFCORE_FH_iges)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_chain = bpy.props.PointerProperty(type=SurfcoreChainSettings)
    bpy.types.TOPBAR_MT_file_import.append(menu_import)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    if hasattr(bpy.types.Scene, "surfcore_chain"):
        del bpy.types.Scene.surfcore_chain
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
