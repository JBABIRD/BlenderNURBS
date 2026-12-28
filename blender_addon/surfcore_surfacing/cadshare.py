# SPDX-License-Identifier: GPL-3.0-or-later
"""What every CAD import and export needs: layers, groups, colours, reading a file, collecting objects, the operators' options.
Shared with Surfcore Exchange (import / export only, blender_addon/surfcore_exchange): nothing here may need the rest of the
add-on, except `sc` (the native core) and `mm_per_unit` of the package."""
import json
import os
import re

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, StringProperty

from . import blender_nurbs, iges_write
from .trimshow import trim_regions

FILE_KEY = "sc_iges_file"               # on the group empty made for an imported file
LEVEL_KEY = "sc_iges_level"             # on layer collections: the IGES level they came from
# keys of the Surfcore IGES add-on
FOREIGN_SURF, FOREIGN_CURVE, FOREIGN_CV, FOREIGN_TRIM = "sc_iges", "sc_iges_curve", "sc_iges_cv", "sc_iges_trim"
GROUP_KEY = "sc_group"          # on empties: an Alias group (imported file or IGES 402 group)
LAYER_KEY = "sc_layer"          # on collections: an Alias layer (IGES level)
FOLDER_NAME_KEY = "sc_folder_name"      # on collections: an Alias layer folder's name in its file

# Blender's collection colour tags, roughly as RGB, to pick the nearest for a layer colour
_TAGS = {"COLOR_01": (0.9, 0.25, 0.2), "COLOR_02": (0.95, 0.6, 0.15), "COLOR_03": (0.95, 0.9, 0.2),
         "COLOR_04": (0.3, 0.75, 0.3), "COLOR_05": (0.2, 0.45, 0.9), "COLOR_06": (0.6, 0.35, 0.85),
         "COLOR_07": (0.9, 0.4, 0.7), "COLOR_08": (0.5, 0.35, 0.25)}


def _color_tag(rgb):
    return min(_TAGS, key=lambda t: sum((a - b) ** 2 for a, b in zip(_TAGS[t], rgb)))


def layer_name(coll):
    """A collection's name as an Alias layer or folder: the one from its file where Blender only added a number to it ("Hood.001",
    two layers of that name), else the collection's own (renamed since)."""
    key = coll.get(LAYER_KEY) or coll.get(FOLDER_NAME_KEY)
    return key if key and re.fullmatch(re.escape(key) + r"(\.\d{3,})?", coll.name) else coll.name


def layer_collection(context, name, color=None):
    """The Alias layer `name` as a collection under the scene (layers are global: reused by later imports)."""
    coll = next((c for c in bpy.data.collections if LAYER_KEY in c and layer_name(c) == name), None)
    if coll is None:
        coll = bpy.data.collections.new(name)
        coll[LAYER_KEY] = name
    if coll not in context.scene.collection.children_recursive:      # (one in a folder stays there)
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


# --------------------------------------------------------------------------- colours

def srgb_to_linear(c):
    c = max(0.0, min(1.0, float(c)))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c):
    c = max(0.0, min(1.0, float(c)))
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _principled(mat):
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return None
    return next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)


def _ensure_principled(mat):
    bsdf = _principled(mat)
    if bsdf is not None:
        return bsdf
    try:
        mat.use_nodes = True
    except (AttributeError, TypeError):
        pass
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return None
    bsdf = _principled(mat)
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None) or nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs[0], out.inputs[0])
    return bsdf


def material_rgb(mat):
    """Display colour (sRGB 0..1) of a material: the Principled BSDF's Base Color when not driven by
    a texture, else the viewport colour."""
    bsdf = _principled(mat)
    col = None
    node, _s, name = str(mat.get("sc_shader_color", "")).partition("|")      # (Shader Library: the input that holds the paint's colour)
    node = mat.node_tree.nodes.get(node) if node and mat.node_tree is not None else None
    inp = next((s for s in node.inputs if name in (s.identifier, s.name) and s.enabled and not s.is_linked), None) if node is not None else None
    if inp is not None:
        col = tuple(inp.default_value)[:3]
    elif bsdf is not None:
        inp = bsdf.inputs.get("Base Color")
        if inp is not None and not inp.is_linked:
            col = tuple(inp.default_value)[:3]
    if col is None:
        col = tuple(mat.diffuse_color)[:3]
    return tuple(linear_to_srgb(c) for c in col)


def color_material(rgb, name, cache):
    """Material for an IGES colour (sRGB 0..1 as in the file); reuses one of the same name and colour."""
    rgb = tuple(round(float(c), 4) for c in rgb[:3])
    name = name or "IGES %d %d %d" % tuple(int(round(c * 255)) for c in rgb)
    key = (rgb, name)
    if key in cache:
        return cache[key]
    lin = tuple(srgb_to_linear(c) for c in rgb)
    mat = None
    for m in bpy.data.materials:
        if (m.name == name or m.name.startswith(name + ".")) and all(
                abs(a - b) < 2e-3 for a, b in zip(material_rgb(m), rgb)):
            mat = m
            break
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*lin, 1.0)
        bsdf = _ensure_principled(mat)
        if bsdf is not None:
            try:
                bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
            except KeyError:
                pass
    cache[key] = mat
    return mat


# --------------------------------------------------------------------------- import

class ImportOptions:
    """The options and the reading step of an import operator (a mixin)."""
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
    folders: BoolProperty(name="Layer folders from names", default=True,
                          description="STEP: a layer named with a path (Body/Doors/Left) becomes collections in collections; "
                                      "off: one collection of that name")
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
            if p == "structure" and self.structure and any(self._kind(f) == "STEP" for f in self._paths()):
                col.prop(self, "folders")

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
        from . import sc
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


# --------------------------------------------------------------------------- export: collecting

def _M(ob):
    return np.array(ob.matrix_world, dtype=np.float64)


def _xform(M, pts):
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    return [tuple(map(float, r)) for r in P @ M[:3, :3].T + M[:3, 3]]


REF_KEY = "sc_iges_ref"        # on an object of Surfcore Exchange: a few of its mesh's points as imported, [index, x, y, z, ...]


def remember_points(ob, P):
    """Note the outermost points of the mesh (in 13 directions), see followed()."""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    if len(P) < 2:
        return
    dirs = np.array([(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0), (1, 0, 1), (1, 0, -1), (0, 1, 1), (0, 1, -1),
                     (1, 1, 1), (1, 1, -1), (1, -1, 1), (-1, 1, 1)], dtype=np.float64)
    h = P @ dirs.T
    idx = np.unique(np.concatenate([h.argmin(0), h.argmax(0)]))
    ob[REF_KEY] = [float(len(P))] + [float(x) for i in idx for x in (i, *P[i])]


def followed(ob, pts):
    """The CVs `pts` (object space) moved along with the mesh: Blender's Apply Transform and edits that move, turn or
    scale the whole mesh change the mesh, but not the CVs stored beside it."""
    ref = ob.get(REF_KEY)
    if ref is None or ob.type != 'MESH':
        return pts
    ref = np.array(ref, dtype=np.float64)
    R = ref[1:].reshape(-1, 4)
    me = ob.data
    if int(ref[0]) != len(me.vertices):
        print(f"Surfcore: {ob.name}: its mesh was edited; the surface is written as it was imported")
        return pts
    A = R[:, 1:]
    B = np.array([tuple(me.vertices[int(i)].co) for i in R[:, 0]], dtype=np.float64)
    size = float(np.ptp(A, axis=0).max()) or 1.0
    reach = max(size, float(np.abs(A).max()))            # (the mesh's points are single precision)
    if np.abs(A - B).max() <= 1e-6 * reach:
        return pts
    ca, cb = A.mean(0), B.mean(0)
    T = np.linalg.lstsq(A - ca, B - cb, rcond=1e-6)[0]
    if np.abs((A - ca) @ T + cb - B).max() > 1e-5 * max(reach, float(np.abs(B).max())):
        print(f"Surfcore: {ob.name}: its mesh was edited; the surface is written as it was imported")
        return pts
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    return (P - ca) @ T + cb


def _foreign_surface(ob):
    d = json.loads(ob[FOREIGN_SURF])
    pts = _xform(_M(ob), followed(ob, np.array(ob[FOREIGN_CV], dtype=np.float64).reshape(-1, 3)))
    loops = json.loads(ob[FOREIGN_TRIM])["loops"] if FOREIGN_TRIM in ob else None
    return (d["du"], d["dv"], list(d["ku"]), list(d["kv"]), d["nu"], d["nv"], pts, d.get("w")), loops


def _foreign_curve(ob):
    d = json.loads(ob[FOREIGN_CURVE])
    pts = _xform(_M(ob), followed(ob, np.array(ob[FOREIGN_CV], dtype=np.float64).reshape(-1, 3)))
    return d["degree"], list(d["knots"]), pts, d.get("w")


def _native_curves(ob):
    M, out = _M(ob), []
    if "sc_blend_deg" in ob and "sc_cv" in ob:          # a blend above Blender's degree limit: its exact CVs
        deg = int(ob["sc_blend_deg"])
        pts = np.array(ob["sc_cv"], dtype=np.float64).reshape(-1, 3)
        n = len(pts)
        knots = [0.0] * (deg + 1) + [i / (n - deg) for i in range(1, n - deg)] + [1.0] * (deg + 1)
        return [(deg, knots, _xform(M, pts), None)]
    for sp in ob.data.splines:
        if sp.type == 'NURBS' and len(sp.points) >= 2:
            crv = blender_nurbs.nurbs_curve([tuple(p.co) for p in sp.points], sp.order_u, sp.use_cyclic_u,
                                            sp.use_bezier_u, sp.use_endpoint_u)
        elif sp.type == 'POLY' and len(sp.points) >= 2:
            crv = blender_nurbs.poly_curve([tuple(p.co)[:3] for p in sp.points], sp.use_cyclic_u)
        elif sp.type == 'BEZIER' and len(sp.bezier_points) >= 2:
            bp = sp.bezier_points
            crv = blender_nurbs.bezier_curve([tuple(b.co) for b in bp], [tuple(b.handle_left) for b in bp],
                                             [tuple(b.handle_right) for b in bp], sp.use_cyclic_u)
        else:
            continue
        out.append((crv[0], crv[1], _xform(M, crv[2]), crv[3]))
    return out


def _native_surfaces(ob):
    M, out = _M(ob), []
    for sp in ob.data.splines:
        nu, nv = sp.point_count_u, sp.point_count_v
        if sp.type != 'NURBS' or nu < 2 or nv < 2:
            continue
        srf = blender_nurbs.nurbs_surface(
            [tuple(p.co) for p in sp.points], nu, nv, sp.order_u, sp.order_v,
            (sp.use_cyclic_u, sp.use_bezier_u, sp.use_endpoint_u), (sp.use_cyclic_v, sp.use_bezier_v, sp.use_endpoint_v))
        out.append((*srf[:6], _xform(M, srf[6]), srf[7]))
    return out


DEFAULT_COLLECTIONS = ("Collection", "DefaultLayer")


def _level_of(colls, scene, levels):
    """IGES level of an object in the collections `colls`: the first one, numbered (an imported layer keeps its number)."""
    colls = [c for c in colls if c != scene.collection]
    if not colls:
        return 0
    c = colls[0]
    if c.name in DEFAULT_COLLECTIONS and LAYER_KEY not in c:
        return 0
    if c.name not in levels:
        used = {lv for lv, _ in levels.values()}
        lv = int(c.get(LEVEL_KEY, 0) or 0)
        if lv <= 0 or lv in used:
            lv = max(used | {0}) + 1
        levels[c.name] = (lv, layer_name(c))
    return levels[c.name][0]


class LevelNames(dict):
    """{level: layer name}; `levels`: {collection's name: (level, layer name)}, for exports that also write the folders."""

    def __init__(self, levels):
        super().__init__(levels.values())
        self.levels = levels


def _groups_around():
    """The objects that have a group (an empty with GROUP_KEY) as a child. Read once for an export: an object's `children` walks through the whole
    file, and that for every object took 10 s of an IGES export at 5000 surfaces, two minutes at 20 000."""
    return {o.parent for o in bpy.data.objects.values() if o.type == 'EMPTY' and o.parent is not None and o.get(GROUP_KEY)}


def _group_of(ob, around=None):
    """The group of an object: its nearest parent empty that is not an imported file's node; around: _groups_around(), for many objects."""
    p = ob.parent
    while p is not None:
        if p.type == 'EMPTY':
            if p.get(FILE_KEY):
                return None
            is_top_file = p.parent is None and p.get(GROUP_KEY) and p in (_groups_around() if around is None else around)
            return None if is_top_file else p
        p = p.parent
    return None


def foreign_entries(ob):
    """The same for an object of Surfcore Exchange / Surfcore IGES and for Blender's own curves and surfaces."""
    if FOREIGN_SURF in ob:
        srf, loops = _foreign_surface(ob)
        return [("surface", srf, loops)]
    if FOREIGN_CURVE in ob:
        return [("curve", _foreign_curve(ob), None)]
    if ob.type == 'CURVE':
        return [("curve", c, None) for c in _native_curves(ob)]
    if ob.type == 'SURFACE':
        return [("surface", s, None) for s in _native_surfaces(ob)]
    return []


def collect_items(objects, scene, structure, entries_of, colour_of, collections_of):
    """(items for iges_write.write_iges(objects=...), skipped names, level names). entries_of(ob): its
    [(kind, geometry in world space, trim loops or None)], None for an object that is not data (a display, a group)."""
    items, skipped, levels, around = [], [], {}, _groups_around() if structure else ()
    for ob, entries, level, color, hidden in each_object(objects, scene, structure, entries_of, colour_of, collections_of, skipped, levels):
        grp = _group_of(ob, around) if structure else None
        for kind, geom, loops in entries:
            regions = trim_regions(loops) if loops else []
            for reg in (regions or [None]):
                items.append({"kind": "trimmed" if reg else kind, "geom": geom,
                              "loops": [reg[0]] + list(reg[1]) if reg else None,
                              "name": ob.name, "label": ob.name, "level": level, "color": color,
                              "hidden": hidden, "key": grp.name if grp is not None else None,
                              "shell": ob.get("sc_shell")})
    return items, skipped, LevelNames(levels)


def each_object(objects, scene, structure, entries_of, colour_of, collections_of, skipped, levels):
    """Yields (object, its entries, level, colour, hidden) for what has data; adds to `skipped` and `levels` (see collect_items)."""
    for ob in objects:
        try:
            entries = entries_of(ob)
        except (KeyError, ValueError, TypeError, IndexError, json.JSONDecodeError) as e:
            skipped.append(f"{ob.name} ({e})")
            continue
        if entries is None:
            continue
        if not entries:
            skipped.append(ob.name)
            continue
        if structure:
            shell = ob.get("sc_shell")            # (the collection of a shell is no layer)
            level = _level_of([c for c in collections_of(ob) if c.name != shell], scene, levels)
            color = colour_of(ob)
            try:
                hidden = ob.hide_get()
            except RuntimeError:
                hidden = False
            hidden = hidden or ob.hide_viewport
        else:
            level, color, hidden = 0, None, False
        yield ob, entries, level, color, hidden


def every_object(context):
    """All objects of the view layer, each where it belongs: Blender leaves out of its evaluation what is switched off with
    the monitor icon (a collection's or an object's), so that after opening a file such objects lie at the origin, and they
    do not follow a group that was moved. They are switched on for one update."""
    off = [c for c in bpy.data.collections if c.hide_viewport] + [o for o in context.view_layer.objects
                                                                    if o.hide_viewport and "sc_symm_of" not in o]
    if off:
        for x in off:
            x.hide_viewport = False
        try:
            context.view_layer.update()
        finally:
            for x in off:
                x.hide_viewport = True
    return list(context.view_layer.objects)


def groups_of(objects):
    seen, around = {}, _groups_around()
    for ob in objects:
        g = _group_of(ob, around)
        if g is not None:
            seen[g.name] = None
    return [(n, [n]) for n in seen]


# --------------------------------------------------------------------------- export

def dense_loop(sc, srf, loop, tol=0.001, depth=12):
    """A trim loop's (u, v) points with every straight uv segment subdivided until the 3D polyline through their
    surface points stays within tol (file units, mm) of the surface's image of the segment. Alias builds the trim
    from the 3D curve: a 3D chord between two loop points made its trim edge bulge (0.0166 in uv on a 100 mm bump,
    2026-12-15), so the deviation of a trimmed surface came out 0.04 mm off."""
    pts = [tuple(map(float, p[:2])) for p in loop]
    if len(pts) < 2:
        return pts

    def ev(uv):
        return sc.surface_eval(srf, [uv])[0][0]
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        stack = [(a, b, ev(a), ev(b), 0)]
        seg = []
        while stack:
            p, q, P, Q, lvl = stack.pop()
            m = (0.5 * (p[0] + q[0]), 0.5 * (p[1] + q[1]))
            Mp = ev(m)
            err = sum((Mp[i] - 0.5 * (P[i] + Q[i])) ** 2 for i in range(3)) ** 0.5
            if err > tol and lvl < depth:
                stack.append((m, q, Mp, Q, lvl + 1))      # popped second: keeps the order
                stack.append((p, m, P, Mp, lvl + 1))
            else:
                seg.append(q)
        out += seg
    return out


class ExportIGES:
    """The options and the work of an IGES export operator (a mixin; _collect comes from the operator)."""
    bl_options = {'REGISTER', 'PRESET'}
    PROGRAM = "Surfcore Surfacing"          # written into the file

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.igs;*.iges", options={'HIDDEN'})
    scope: EnumProperty(name="Objects", items=[
        ("SELECTED", "Selected", "The picked objects"),
        ("VISIBLE", "Visible", "Every visible object"),
        ("ALL", "All", "Every object of the view layer; hidden ones are written blanked (hidden in Alias too)")],
        default="SELECTED")
    units: EnumProperty(name="Units", items=[
        ("SCENE", "Scene units to mm", "Convert with the scene's Unit Scale: 1 m in a default scene becomes 1000 mm"),
        ("KEEP", "Keep numbers", "Write the numbers as they are (labelled mm)")], default="SCENE")
    structure: BoolProperty(name="Layers, groups, names, colours", default=True,
                            description="Collections as levels (layers), parent empties as groups, object names, "
                                        "materials as colours, hidden objects blanked")
    trim_3d: BoolProperty(name="3D trim curves", default=True,
                          description="Also write each trim loop as a 3D curve (Alias and most CAD readers accept both)")
    shells: BoolProperty(name="Shells as B-rep", default=False,
                         description="Write each shell (Shell Stitch) as an IGES B-rep with shared edges: a "
                                     "manifold solid (186) when it is closed, else an open shell (514); off, its "
                                     "surfaces are written as trimmed surfaces (144)")
    shell_tol: FloatProperty(name="Shell tolerance (mm)", default=0.1, min=1e-6, max=10.0, precision=4,
                             description="Largest gap between two faces' boundaries that still makes a shared edge")

    def invoke(self, context, event):
        if not self.filepath:
            base = os.path.splitext(bpy.data.filepath)[0] if bpy.data.filepath else "surfaces"
            self.filepath = base + ".igs"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, context):
        if not self.filepath.lower().endswith((".igs", ".iges")):
            self.filepath = os.path.splitext(self.filepath)[0] + ".igs"
            return True
        return False

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        for p in ("scope", "units", "structure", "trim_3d", "shells"):
            col.prop(self, p)
        if self.shells:
            col.prop(self, "shell_tol")

    def execute(self, context):
        from . import mm_per_unit, sc
        if self.scope == "SELECTED":
            objects = list(context.selected_objects)
        elif self.scope == "VISIBLE":
            objects = [o for o in context.view_layer.objects if o.visible_get()]
        else:
            objects = every_object(context)
        # a picked displayed surface stands for its surface
        objects = list(dict.fromkeys(o.parent if o.get("sc_display") and o.parent is not None else o for o in objects))
        items, skipped, level_names = self._collect(objects, context.scene)
        if not items:
            self.report({'WARNING'}, "Nothing to export: pick surfaces or curves (Surfcore, imported IGES, "
                                     "or Blender NURBS / Bezier / Poly)")
            return {'CANCELLED'}
        s = mm_per_unit(context.scene) if self.units == "SCENE" else 1.0
        for it in items:
            g = it["geom"]
            if s != 1.0:
                it["geom"] = g = ((g[0], g[1], [tuple(c * s for c in p) for p in g[2]], g[3]) if it["kind"] == "curve"
                                  else (*g[:6], [tuple(c * s for c in p) for p in g[6]], g[7]))
            if it["kind"] == "trimmed" and self.trim_3d:
                try:
                    if hasattr(sc, "dense_loops"):
                        res = sc.dense_loops(g, [[tuple(p[:2]) for p in lp] for lp in it["loops"]], 0.001, 12)
                        it["loops"], it["loops3d"] = [list(q) for q in zip(*res)]
                    else:
                        it["loops"] = [dense_loop(sc, g, lp) for lp in it["loops"]]
                        it["loops3d"] = [sc.surface_eval(g, [tuple(p[:2]) for p in lp])[0] for lp in it["loops"]]
                except Exception:
                    it["loops3d"] = None
        groups = groups_of(objects) if self.structure else []
        rep = {}
        try:
            iges_write.write_iges(self.filepath, objects=items, groups=groups,
                                  level_names=level_names if self.structure else {},
                                  evaluate=sc.surface_eval if self.shells else None, shell_tol=self.shell_tol,
                                  report=rep, section=getattr(sc, "iges_param_section", None),
                                  topology=sc.shell_topology, author=os.environ.get("USERNAME", ""), organization="",
                                  system=f"Blender {bpy.app.version_string} {self.PROGRAM}")
        except OSError as e:
            self.report({'ERROR'}, f"Could not write {self.filepath}: {e}")
            return {'CANCELLED'}
        ns = sum(it["kind"] != "curve" for it in items)
        nt = sum(it["kind"] == "trimmed" for it in items)
        msg = f"Wrote {ns} surfaces ({nt} trimmed) and {len(items) - ns} curves"
        if self.structure:
            ncol = len({it["color"] for it in items if it["color"] is not None})
            msg += f", {len(level_names)} layers, {len(groups)} groups, {ncol} colours"
        if rep.get("shells"):
            closed = sum(1 for x in rep["shells"] if x[1])
            free = sum(x[4] for x in rep["shells"])
            msg += (f", {len(rep['shells'])} shells as B-rep ({closed} closed"
                    + (f", {free} free edges" if free else "") + ")")
        msg += f" to {os.path.basename(self.filepath)} (mm; 1 Blender unit = {s:g} mm)"
        if skipped:
            print("Surfcore export: skipped", ", ".join(skipped))
            msg += f"; skipped {len(skipped)} objects that are not NURBS (e.g. meshes)"
        self.report({'WARNING' if skipped else 'INFO'}, msg)
        return {'FINISHED'}
