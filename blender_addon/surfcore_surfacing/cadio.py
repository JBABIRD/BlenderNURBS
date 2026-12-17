# SPDX-License-Identifier: GPL-3.0-or-later
"""CAD file exchange: colours, IGES export with structure, and objects of the Surfcore IGES add-on.

Colours (as the Surfcore IGES add-on): every IGES colour becomes a material, named by the file's
314 colour name, else the standard colour's name (Red, Blue ...), else "IGES r g b"; it goes on the
displayed surface. The cage remembers it (sc_color_material), so Zebra off brings it back.

File > Export > IGES (Surfcore): surfaces and curves of this add-on (trims included), objects of the
Surfcore IGES add-on, Blender's own NURBS / Poly / Bezier curves and NURBS surfaces. Structure, the
reverse of the import: each collection becomes an IGES level with its name (the scene collection
and Blender's default "Collection" are level 0; a layer keeps its level number), a parent empty a
402 group, the full object name a 406/15 name, the first material (else a non-white object colour)
a 314 colour with the material's name, a hidden object a blanked entity.

The Surfcore IGES add-on (import / export only) keeps its faces and curves as plain meshes with the
NURBS in sc_iges / sc_iges_curve. This add-on turns them into its own surfaces and curves as soon as
they appear (after an import with that add-on, or when a .blend file is opened), so they can be
picked and edited; name, layer, group, colour, material and visibility stay.
"""
import json
import os

import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from . import blender_nurbs, iges_write

COLOR_MAT_KEY = "sc_color_material"     # on a surface cage: its colour material (display child)
PICTURED_KEY = "sc_pictured"            # on a display: a picture shows its mesh (symmdisp.py)
FILE_KEY = "sc_iges_file"               # on the group empty made for an imported file
LEVEL_KEY = "sc_iges_level"             # on layer collections: the IGES level they came from
SURFCORE_MATERIALS = ("Surfcore Surface", "Surfcore Zebra", "Surfcore Isophotes", "Surfcore Iso Angle",
                      "Surfcore Light Tunnel", "Surfcore User Texture",
                      "Surfcore Curvature", "Surfcore Orientation", "Surfcore Random Color",
                      "Surfcore Deviation")   # display and diagnostic-shade materials

# keys of the Surfcore IGES add-on
FOREIGN_SURF, FOREIGN_CURVE, FOREIGN_CV, FOREIGN_TRIM = "sc_iges", "sc_iges_curve", "sc_iges_cv", "sc_iges_trim"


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
    if bsdf is not None:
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


def _displays(ob):
    from . import display_child               # not ob.children: it scans every object of the file
    d = display_child(ob)
    return [] if d is None else [d]


def apply_color(ob, rgb, name="", material=True, cache=None):
    """Colour an imported object: object colour (cage and display) and, for a surface, a material on
    the displayed surface (remembered on the cage for Zebra off)."""
    if rgb is None:
        return
    lin = tuple(srgb_to_linear(c) for c in rgb[:3])
    for o in [ob] + _displays(ob):
        o.color = (*lin, 1.0)
    if not material:
        return
    from . import display_child, is_surface
    if not is_surface(ob):
        return
    disp = display_child(ob)
    if disp is None or not len(disp.data.polygons):
        return
    mat = color_material(rgb, name, {} if cache is None else cache)
    set_display_material(ob, mat)


DIAG_SHADE_PROPS = ("surfcore_zebra", "surfcore_iso_eval", "surfcore_isoang_eval", "surfcore_tunnel",
                    "surfcore_usertex", "surfcore_orient", "surfcore_random_color", "surfcore_devmap")


def diagnostic_shade_on(scene):
    """A shade that replaces the displays' colour materials is on (Zebra, Isophotes ...)."""
    return any(getattr(scene, p, False) for p in DIAG_SHADE_PROPS)


def set_display_material(ob, mat):
    from . import display_child
    ob[COLOR_MAT_KEY] = mat.name
    disp = display_child(ob)
    if disp is None:
        return
    if diagnostic_shade_on(bpy.context.scene):
        return                                  # Zebra / Isophotes on: it shows when they are switched off
    show_material(disp, mat)


def show_material(disp, mat):
    """Draw a display with `mat`. A diagnostic shade is put on the object (its material slot linked to the object), the mesh keeps
    its own material: changing a mesh's materials walks every object of the file (2.6 ms at 60 000 objects, Blender 5.2: a
    shade took 83 s on 29 496 surfaces). The displays of pictures (symmdisp.py: a node group shows their mesh) carry the
    shade in the mesh."""
    mats, slots = disp.data.materials, disp.material_slots
    own = mats[0] if len(mats) == 1 else None
    if own is not None and own != mat and mat.name in SURFCORE_MATERIALS[1:] and len(slots) and PICTURED_KEY not in disp:
        s = slots[0]
        if s.link != 'OBJECT' or s.material != mat:
            s.link = 'OBJECT'
            s.material = mat
        return
    for s in slots:
        if s.link == 'OBJECT':
            s.material = None
            s.link = 'DATA'
    if own is not None:
        if own != mat:
            mats[0] = mat
    else:
        mats.clear()
        mats.append(mat)


def shows(disp, *names):
    """Is the display drawn with one of the materials `names`?"""
    return any(s.material is not None and s.material.name in names for s in disp.material_slots)


def show_zebra(ob):
    """A display was made (again) while Zebra is on."""
    from . import display_child, surface_material
    disp = ob if ob.get("sc_display") else display_child(ob)
    if disp is not None and disp.type == 'MESH':
        show_material(disp, surface_material(True))


def display_material_for(disp, zebra):
    """The material a display child should show: Zebra, else its cage's colour material, else the
    plain Surfcore surface."""
    from . import surface_material
    if not zebra and disp.parent is not None:
        m = bpy.data.materials.get(disp.parent.get(COLOR_MAT_KEY, ""))
        if m is not None:
            return m
    return surface_material(zebra)


def object_color(ob):
    """(rgb sRGB 0..1, name) for export, or None: the first own material (on the object or its
    displayed surface), else a non-white object colour. A surface's colour material (sc_color_material) comes
    first: while a diagnostic shade is on, the display carries the shade's material instead."""
    m = bpy.data.materials.get(ob.get(COLOR_MAT_KEY, "") or "")
    if m is not None:
        return material_rgb(m), m.name
    for o in [ob] + _displays(ob):
        for slot in getattr(o, "material_slots", []):
            m = slot.material
            if m is not None and m.name not in SURFCORE_MATERIALS:
                return material_rgb(m), m.name
    col = tuple(ob.color)[:3]
    if any(abs(c - 1.0) > 1e-3 for c in col):
        return tuple(linear_to_srgb(c) for c in col), ""
    return None


# --------------------------------------------------------------------------- export: collecting

def _M(ob):
    return np.array(ob.matrix_world, dtype=np.float64)


def _xform(M, pts):
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    return [tuple(map(float, r)) for r in P @ M[:3, :3].T + M[:3, 3]]


def _foreign_surface(ob):
    d = json.loads(ob[FOREIGN_SURF])
    pts = _xform(_M(ob), np.array(ob[FOREIGN_CV], dtype=np.float64).reshape(-1, 3))
    loops = json.loads(ob[FOREIGN_TRIM])["loops"] if FOREIGN_TRIM in ob else None
    return (d["du"], d["dv"], list(d["ku"]), list(d["kv"]), d["nu"], d["nv"], pts, d.get("w")), loops


def _foreign_curve(ob):
    d = json.loads(ob[FOREIGN_CURVE])
    pts = _xform(_M(ob), np.array(ob[FOREIGN_CV], dtype=np.float64).reshape(-1, 3))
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


def _level_of(ob, scene, levels):
    """IGES level of an object: its collection, numbered (an imported layer keeps its number)."""
    from .importing import LAYER_KEY
    from . import collections_of               # not ob.users_collection: it copies every collection's objects
    colls = [c for c in collections_of(ob) if c != scene.collection]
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
        levels[c.name] = (lv, c.get(LAYER_KEY) or c.name)
    return levels[c.name][0]


def _group_of(ob):
    """The group of an object: its nearest parent empty that is not an imported file's node."""
    from .importing import GROUP_KEY
    p = ob.parent
    while p is not None:
        if p.type == 'EMPTY':
            if p.get(FILE_KEY):
                return None
            is_top_file = (p.parent is None and p.get(GROUP_KEY)
                           and any(c.type == 'EMPTY' and c.get(GROUP_KEY) for c in p.children))
            return None if is_top_file else p
        p = p.parent
    return None


def collect(objects, scene, structure=True):
    """(items for iges_write.write_iges(objects=...), skipped names, level names)."""
    from . import is_surface, surface_tuple
    from . import curves as cm
    from .importing import TRIM_KEY, trim_regions
    items, skipped, levels = [], [], {}
    for ob in objects:
        if ob.get("sc_display") or ob.type == 'EMPTY' or ob.get("sc_symm_of"):
            continue                            # displayed surfaces, groups and symmetry pictures are not data
        try:
            if is_surface(ob):
                loops = json.loads(ob[TRIM_KEY])["loops"] if TRIM_KEY in ob else None
                entries = [("surface", surface_tuple(ob, world=True), loops)]
            elif cm.is_sc_curve(ob):
                entries = ([("curve", cm.curve_tuple(ob, world=True), None)]
                           if len(cm.curve_def(ob).get("knots", [])) >= 2 else [])
            elif FOREIGN_SURF in ob:
                srf, loops = _foreign_surface(ob)
                entries = [("surface", srf, loops)]
            elif FOREIGN_CURVE in ob:
                entries = [("curve", _foreign_curve(ob), None)]
            elif ob.type == 'CURVE':
                entries = [("curve", c, None) for c in _native_curves(ob)]
            elif ob.type == 'SURFACE':
                entries = [("surface", s, None) for s in _native_surfaces(ob)]
            else:
                entries = []
        except (KeyError, ValueError, TypeError, IndexError, json.JSONDecodeError) as e:
            skipped.append(f"{ob.name} ({e})")
            continue
        if not entries:
            skipped.append(ob.name)
            continue
        if structure:
            level = _level_of(ob, scene, levels)
            color = object_color(ob)
            try:
                hidden = ob.hide_get()
            except RuntimeError:
                hidden = False
            hidden = hidden or ob.hide_viewport
            grp = _group_of(ob)
        else:
            level, color, hidden, grp = 0, None, False, None
        for kind, geom, loops in entries:
            regions = trim_regions(loops) if loops else []
            for reg in (regions or [None]):
                items.append({"kind": "trimmed" if reg else kind, "geom": geom,
                              "loops": [reg[0]] + list(reg[1]) if reg else None,
                              "name": ob.name, "label": ob.name, "level": level, "color": color,
                              "hidden": hidden, "key": grp.name if grp is not None else None,
                              "shell": ob.get("sc_shell")})
    return items, skipped, {lv: nm for lv, nm in levels.values()}


def groups_of(objects):
    seen = []
    for ob in objects:
        g = _group_of(ob)
        if g is not None and g.name not in seen:
            seen.append(g.name)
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


class SURFCORE_OT_export_iges(bpy.types.Operator):
    """Export IGES: NURBS surfaces (trimmed included) and curves, with layers, groups, names and colours"""
    bl_idname = "surfcore.export_iges"
    bl_label = "Export IGES"
    bl_options = {'REGISTER', 'PRESET'}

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
            objects = list(context.view_layer.objects)
        # a picked displayed surface stands for its surface
        objects = list(dict.fromkeys(o.parent if o.get("sc_display") and o.parent is not None else o for o in objects))
        items, skipped, level_names = collect(objects, context.scene, self.structure)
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
                                  report=rep, section=getattr(sc, "iges_param_section", None), author=os.environ.get("USERNAME", ""), organization="",
                                  system=f"Blender {bpy.app.version_string} Surfcore Surfacing")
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


# --------------------------------------------------------------------------- objects of the Surfcore IGES add-on

def is_foreign(ob):
    return ob is not None and ob.type == 'MESH' and (FOREIGN_SURF in ob or FOREIGN_CURVE in ob) \
        and "sc_surface" not in ob and "sc_curve" not in ob


def adopt(context, ob):
    """Turn one object of the Surfcore IGES add-on into a Surfcore surface or curve (same name, layer,
    group, colour, material, visibility, pick state). Returns the new object."""
    from . import create_cage, display_child, rebuild_display, to_local
    from . import curves as cm
    from .importing import TRIM_KEY, _parent
    name, colls, parent = ob.name, list(ob.users_collection), ob.parent
    try:
        hidden, picked = ob.hide_get(), ob.select_get()
    except RuntimeError:
        hidden = picked = False
    color = tuple(ob.color)
    mats = [s.material for s in ob.material_slots if s.material is not None and s.material.name not in SURFCORE_MATERIALS]
    surface = FOREIGN_SURF in ob
    geom = _foreign_surface(ob) if surface else _foreign_curve(ob)
    old_mesh = ob.data
    ob.name = name + " (IGES)"
    if surface:
        srf, loops = geom
        new = create_cage(name, srf, colls)
        if loops:
            new[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p[:2])) for p in lp] for lp in loops]})
        rebuild_display(new)
    else:
        deg, knots, pts, w = geom
        new = cm.new_curve_object(context, name, "IMPORT", pts[0])
        for c in list(new.users_collection):
            c.objects.unlink(new)
        for c in colls:
            c.objects.link(new)
        cm.write_curve(new, (deg, list(knots), to_local(new, pts), w), controls=False)
        cm.rebuild_display(new)
    bpy.data.objects.remove(ob)
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    new.name = name
    from . import fresh_displays
    fresh_displays.add(new.name)                # built just now: the next depsgraph update leaves it
    if parent is not None:
        _parent(new, parent)
    for o in [new] + _displays(new):
        o.color = color
    if surface and mats:
        set_display_material(new, mats[0])
    if hidden:
        for o in [new] + _displays(new):
            try:
                o.hide_set(True)
            except RuntimeError:
                pass
    if picked:
        try:
            new.select_set(True)
            d = display_child(new) if surface else None
            if d is not None:
                d.select_set(True)
        except RuntimeError:
            pass
    return new


_pending = [False]
ADOPT_STEP = 0.5          # seconds of work per timer step; Blender redraws and takes input in between
_progress = {"done": 0, "total": 0}


def _status(win, text):
    try:
        with bpy.context.temp_override(window=win):
            bpy.context.workspace.status_text_set(text)
    except (RuntimeError, AttributeError, ReferenceError) as e:    # no workspace (e.g. background mode)
        print(f"Surfcore: status text: {e!r}")


def _mark_modified(win):
    """An undo step marks the file as modified, so Blender asks to save it: saved, the converted objects
    load at once next time (otherwise every opening converts them again)."""
    try:
        area = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None)
        kw = {"window": win} if area is None else {"window": win, "area": area}
        with bpy.context.temp_override(**kw):
            bpy.ops.ed.undo_push(message="Surfcore: IGES objects converted")
    except (RuntimeError, AttributeError, ReferenceError) as e:
        print(f"Surfcore: could not mark the file as modified: {e!r}")


def _adopt_all():
    """Timer: adopt the objects of the Surfcore IGES add-on in the file, about ADOPT_STEP seconds of work
    per step so that Blender stays usable while a large model is converted (progress in the status bar)."""
    ctx = bpy.context
    wm = ctx.window_manager
    win = wm.windows[0] if wm and wm.windows else None
    obs = [o for o in bpy.data.objects if is_foreign(o)]
    if not obs:
        _pending[0] = False
        _progress.update(done=0, total=0)
        return None
    if _progress["total"] == 0:
        _progress["total"] = len(obs)
    import time
    t0, batch = time.time(), []
    try:
        while len(batch) < len(obs) and time.time() - t0 < ADOPT_STEP:
            chunk = obs[len(batch):len(batch) + 10]
            if win is not None:
                with ctx.temp_override(window=win):
                    _adopt_list(bpy.context, chunk)
            else:
                _adopt_list(ctx, chunk)
            batch += chunk
    except Exception as e:              # never break Blender over this
        print("Surfcore: taking over IGES objects failed:", repr(e))
        _pending[0] = False
        _progress.update(done=0, total=0)
        return None
    _progress["done"] += len(batch)
    if len(obs) > len(batch):
        if win is not None:
            _status(win, f"Surfcore: converting IGES objects {_progress['done']} / {_progress['total']} ...")
        return 0.01
    total = _progress["total"]
    _pending[0] = False
    _progress.update(done=0, total=0)
    if win is not None:
        _status(win, None)
        _mark_modified(win)
    print(f"Surfcore: {total} objects of the Surfcore IGES add-on are now Surfcore surfaces / curves "
          "(save the file to keep them)")
    return None


def _adopt_list(context, obs):
    from . import remember_selection, sync_display_selection
    from . import importing
    was_active = context.view_layer.objects.active
    active_name = was_active.name if was_active is not None else None
    made = []
    for ob in obs:
        try:
            made.append(adopt(context, ob))
        except Exception as e:
            print(f"Surfcore: could not take over {ob.name!r}: {e!r}")
    if active_name and active_name in bpy.data.objects and active_name in context.view_layer.objects:
        context.view_layer.objects.active = bpy.data.objects[active_name]
    importing.invalidate_contacts()
    remember_selection(context.view_layer)
    sync_display_selection(context.view_layer)
    return made


def schedule_adopt():
    if not _pending[0]:
        _pending[0] = True
        bpy.app.timers.register(_adopt_all, first_interval=0.0)


@persistent
def _on_load(_dummy):
    # a conversion still running in the previous file ended with it (its timer is not persistent)
    _pending[0] = False
    _progress.update(done=0, total=0)
    if any(is_foreign(o) for o in bpy.data.objects):
        schedule_adopt()


def menu_export(self, context):
    self.layout.operator(SURFCORE_OT_export_iges.bl_idname, text="IGES (Surfcore, .igs/.iges)")


def register():
    bpy.utils.register_class(SURFCORE_OT_export_iges)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    # objects already in the file (bpy.data is not readable while add-ons register): look a moment later
    bpy.app.timers.register(lambda: _on_load(None), first_interval=0.5)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    bpy.utils.unregister_class(SURFCORE_OT_export_iges)
