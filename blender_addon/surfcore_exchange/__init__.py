# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore Exchange: IGES, STEP and Alias wire files in and out of Blender, without Surfcore's modelling tools.

The readers, writers, the trimmed display and the operators' options are the same files as in Surfcore Surfacing: a package is
put together from this folder and the modules SHARED in dev/release.py. Here is only what differs: an imported surface is one
mesh object with its NURBS stored on it (keys sc_iges*, as the older Surfcore IGES add-on), and nothing runs in the
background. Surfcore Surfacing turns such objects into its own surfaces when it opens the file (cadio.adopt).
"""
import gc
import json
import os
import sys

import bpy
import numpy as np
from bpy.props import IntProperty, StringProperty

from .coreload import load_native

sc = load_native()


def mm_per_unit(scene):
    """Millimetres per Blender unit."""
    return 1000.0 * (scene.unit_settings.scale_length or 1.0)


from . import cadshare as cad  # noqa: E402 - these need `sc` above
from . import trimshow as show  # noqa: E402
from . import wirefile as wire  # noqa: E402

PROGRAM = "Surfcore Exchange"
SHELL_KEY = "sc_shell"                  # the shell a surface belongs to
OWN_MATERIALS = "Surfcore "             # display materials of Surfcore Surfacing begin with this
# keys of Surfcore Surfacing's own surfaces and curves (exported as well, when a file has them)
FULL_SURF, FULL_CURVE, FULL_CV, FULL_TRIM = "sc_surface", "sc_curve", "sc_cv", "sc_trim"


# --------------------------------------------------------------------------- objects

def _steps(surf, density):
    """Display steps in u and v: at least two for every span."""
    out = []
    for deg, knots in ((surf[0], surf[2]), (surf[1], surf[3])):
        spans = len({round(k, 12) for k in knots[deg:len(knots) - deg]}) - 1
        out.append(int(min(256, max(density, 2 * spans))))
    return out


def surface_object(name, surf, loops, density, coll, material=None, flip=False):
    """One mesh object that shows the surface (cut to its trim loops) and keeps its NURBS."""
    du, dv, ku, kv = surf[:4]
    dom = np.array([(ku[du], kv[dv]), (ku[len(ku) - du - 1], kv[len(kv) - dv - 1])], dtype=np.float64)
    scale = sc.display_scale(surf)
    nu, nv = _steps(surf, density)
    me = bpy.data.meshes.new(name)
    if loops:
        steps = show.face_steps(surf, loops, scale, max(nu, nv))
        P, N, T, uv = show.trimmed_mesh_arrays(surf, loops, steps, scale)
        show.fill_triangles(me, P, T[:, ::-1] if flip else T)
    else:
        nu, nv = (n if s == 1.0 else 1 for n, s in zip((nu, nv), scale))
        P, N = (np.asarray(a, dtype=np.float64).reshape(-1, 3) for a in sc.tessellate(surf, nu, nv))
        show._grid_mesh(me, P, nu, nv)
        if flip:
            me.flip_normals()
        g = np.meshgrid(np.linspace(dom[0, 0], dom[1, 0], nu + 1), np.linspace(dom[0, 1], dom[1, 1], nv + 1), indexing="ij")
        uv = np.stack([a.reshape(-1) for a in g], 1)
    if len(me.loops):
        at = np.empty(len(me.loops), dtype=np.int32)
        me.loops.foreach_get("vertex_index", at)
        size = np.where(dom[1] > dom[0], dom[1] - dom[0], 1.0)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", ((uv - dom[0]) / size)[at].astype(np.float32).reshape(-1))
        show.set_point_normals(me, -N if flip else N)
    if material is not None:
        me.materials.append(material)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob[cad.FOREIGN_SURF] = json.dumps({"du": du, "dv": dv, "ku": list(ku), "kv": list(kv), "nu": surf[4], "nv": surf[5],
                                       "w": list(surf[7]) if surf[7] is not None else None})
    ob[cad.FOREIGN_CV] = np.asarray(surf[6], dtype=np.float64).reshape(-1).tolist()
    if loops:
        ob[cad.FOREIGN_TRIM] = sc.loops_json(loops)
    if flip:
        ob[wire.OPPOSITE_KEY] = 1
    cad.remember_points(ob, P)
    coll.objects.link(ob)
    return ob


def curve_object(name, crv, coll):
    """A curve as a mesh of edges that keeps its NURBS."""
    deg, knots, pts, w = crv
    P = np.asarray(sc.curve_polyline((deg, list(knots), [tuple(p) for p in pts], w), 24), dtype=np.float64).reshape(-1, 3)
    me = bpy.data.meshes.new(name)
    me.from_pydata(P.tolist(), [(i, i + 1) for i in range(len(P) - 1)], [])
    ob = bpy.data.objects.new(name, me)
    ob[cad.FOREIGN_CURVE] = json.dumps({"degree": deg, "knots": list(knots), "w": list(w) if w is not None else None})
    ob[cad.FOREIGN_CV] = [float(c) for p in pts for c in p]
    cad.remember_points(ob, P)
    coll.objects.link(ob)
    return ob


# --------------------------------------------------------------------------- import

class SURFCOREX_OT_import(cad.ImportOptions, bpy.types.Operator):
    """Import IGES, STEP and Alias wire files: trimmed NURBS surfaces and curves with their layers, groups, names and colours.
    Wire files need Windows and an installed Alias; files saved by its Learning Edition cannot be read"""
    bl_idname = "surfcore_exchange.import_cad"
    bl_label = "Import CAD"

    filter_glob: StringProperty(default="*.igs;*.iges;*.stp;*.step;*.wire", options={'HIDDEN'})
    density: IntProperty(name="Display Steps", default=32, min=4, max=128,
                         description="Steps of the displayed mesh along a surface (more for surfaces with many spans). Exports "
                                     "are not affected")

    def draw(self, context):
        cad.ImportOptions.draw(self, context)
        col = self.layout.column()
        col.use_property_split = True
        col.prop(self, "density")

    @staticmethod
    def _kind(path):
        return "WIRE" if path.lower().endswith(".wire") else cad.ImportOptions._kind(path)

    def _read(self, path):
        self._wire = None
        if self._kind(path) == "WIRE":
            self._wire = wire.read(path)
            return wire.as_import(self._wire)
        return cad.ImportOptions._read(self, path)

    def execute(self, context):
        # an import makes millions of small tuples, none in cycles: without the pause the collector walks them again and again
        was = gc.isenabled()
        gc.disable()
        try:
            return self._execute(context)
        finally:
            if was:
                gc.enable()

    def _execute(self, context):
        made, hidden, warned, mats, count = [], [], [], {}, {"surfaces": 0, "curves": 0, "points": 0, "meshes": 0}
        files = self._paths()
        for path in files:
            name = os.path.basename(path)
            try:
                data = self._read(path)
            except Exception as e:              # a malformed file must never end in a traceback
                self.report({'ERROR'}, f"{name}: cannot read the file ({e})")
                continue
            warnings = list(data[3])
            self._build(context, path, data, warnings, made, hidden, mats, count)
            warned += [f"{name}: {w}" for w in warnings]
        if not made:
            self.report({'WARNING'}, "No surfaces or curves imported")
            return {'CANCELLED'}
        context.view_layer.update()
        for o in context.selected_objects:
            o.select_set(False)
        off = {o.name for o in hidden}
        shown = [o for o in made if o.name not in off]
        for o in hidden:
            o.hide_set(True)
        for o in shown:
            o.select_set(True)
        if shown:
            context.view_layer.objects.active = shown[0]
        for w in warned[:50]:
            print(PROGRAM + ":", w)
        msg = "Imported " + ", ".join(f"{n} {what}" for what, n in count.items() if n or what == "surfaces")
        if len(files) == 1:
            msg += f" from {os.path.basename(files[0])}"
        if mats:
            msg += f", {len({m.name for m in mats.values()})} colours"
        if warned:
            reason, n = cad.warning_summary(warned)
            msg += f" ({len(warned)} warnings, {n} x {reason}; all in the system console)"
        self.report({'WARNING' if warned else 'INFO'}, msg)
        return {'FINISHED'}

    def _build(self, context, path, data, warnings, made, hidden, mats, count):
        """The objects of one file."""
        faces, curves, unit_mm, _w, structure, cnames = data
        kind, f = self._kind(path), self._wire
        scale = unit_mm / mm_per_unit(context.scene) if self.units == "SCENE" else 1.0
        stem = os.path.splitext(os.path.basename(path))[0]
        fmeta, cmeta, groups, level_names, shells, parents, points = (list(x) for x in structure)
        if not self.curves:
            curves, cmeta, points = [], [], []
        metas = [m for m in fmeta + cmeta + [p[2] for p in points] if m is not None]
        # IGES: what has no colour of its own takes its level's, that of a coloured entity on it (as Alias)
        level_col = {}
        for m in metas if kind == "IGES" else ():
            if m[1] > 0 and m[3] is not None:
                level_col.setdefault(m[1], cnames.get(m[0], (tuple(m[3]), "")))
        layers, group_of, file_group = {}, {}, None
        if self.structure:
            base = context.collection
            names = dict(level_names)
            for lv in dict.fromkeys(m[1] for m in metas):
                if lv > 0:
                    layers[lv] = cad.layer_collection(context, names.get(lv, f"LEVEL{lv}"), level_col.get(lv, (None,))[0])
                    layers[lv][cad.LEVEL_KEY] = int(lv)
            if kind != "WIRE":                  # (as Alias: an imported file is a group, an opened one is not)
                file_group = cad.new_group(context, "".join(c if c.isascii() and (c.isalnum() or c == "_") else "_" for c in stem))
                file_group[cad.FILE_KEY] = True
            nodes = []
            for k, (gname, members) in enumerate(groups):
                up = parents[k] if k < len(parents) else -1
                nodes.append(cad.new_group(context, gname, nodes[up] if 0 <= up < k else file_group))
                for de in members:
                    group_of.setdefault(de, nodes[-1])
        else:
            base = bpy.data.collections.new(stem)
            context.scene.collection.children.link(base)

        def colour(m, own=None):
            if m is None:
                return (tuple(own), "") if own is not None else None
            if m[0] in cnames:
                return cnames[m[0]]
            return (tuple(m[3]), "") if m[3] is not None else level_col.get(m[1])

        def home(m):
            return layers.get(m[1], base) if m is not None else base

        def place(ob, m, col):
            if col is not None:
                ob.color = (*(cad.srgb_to_linear(c) for c in col[0][:3]), 1.0)
            if m is not None:
                up = group_of.get(m[0], file_group)
                if up is not None:
                    ob.parent = up              # (groups lie at the origin, unturned)
                if m[2] and kind != "STEP":     # (Alias shows what a STEP file marks as invisible)
                    hidden.append(ob)
            made.append(ob)

        of_entity = {}
        for k, (label, surf, loops, natural, own) in enumerate(faces):
            m = fmeta[k] if k < len(fmeta) else None
            col = colour(m, own)
            mat = cad.color_material(col[0], col[1], mats) if col is not None and self.materials else None
            if scale != 1.0:
                surf = (*surf[:6], [tuple(c * scale for c in p) for p in surf[6]], surf[7])
            try:
                ob = surface_object(label or f"{stem} {k + 1}", surf, None if natural else loops, self.density, home(m), mat,
                                    f is not None and f["surfs"][k]["opposite"])
            except Exception as e:              # one surface must not stop the import
                warnings.append(f"{label}: surface skipped ({e})")
                continue
            place(ob, m, col)
            if m is not None:
                of_entity[m[0]] = ob
            count["surfaces"] += 1
        taken = {o[SHELL_KEY] for o in bpy.data.objects if SHELL_KEY in o} if shells else set()
        for sname, members in shells:
            unique, n = sname, 1
            while unique in taken:
                n += 1
                unique = f"{sname}#{n}"
            taken.add(unique)
            for de in members:
                if de in of_entity:
                    of_entity[de][SHELL_KEY] = unique
        for k, (label, (deg, knots, pts, w)) in enumerate(curves):
            m = cmeta[k] if k < len(cmeta) else None
            try:
                ob = curve_object(label or f"{stem} curve {k + 1}", (deg, knots, [tuple(x * scale for x in p) for p in pts], w), home(m))
            except Exception as e:
                warnings.append(f"{label}: curve skipped ({e})")
                continue
            place(ob, m, colour(m))
            count["curves"] += 1
        for k, (label, p, m) in enumerate(points):
            ob = bpy.data.objects.new(label or f"{stem} point {k + 1}", None)
            ob.empty_display_size = 5.0 / mm_per_unit(context.scene)
            ob.location = [x * scale for x in p]
            home(m).objects.link(ob)
            place(ob, m, None)
            count["points"] += 1
        if f is not None:
            self._wire_rest(context, f, layers, home, place, scale, mats, warnings, count)

    def _wire_rest(self, context, f, layers, home, place, scale, mats, warnings, count):
        """What only a wire file has: meshes, layer folders, the layers' own colours, symmetry and visibility."""
        for d in f["meshes"]:
            me = bpy.data.meshes.new(d["name"] or "mesh")
            me.from_pydata((d["verts"] * scale).tolist(), [], d["tris"].tolist())
            me.validate()
            me.shade_smooth()
            col = f["shaders"].get(d["shader"])
            if col is not None and self.materials:
                me.materials.append(cad.color_material(col[0], col[1], mats))
            ob = bpy.data.objects.new(d["name"] or "mesh", me)
            m = (d["id"], d["layer"], not d["visible"], None, "")
            home(m).objects.link(ob)
            place(ob, m, None)
            count["meshes"] += 1
        if not self.structure:
            return
        root = context.scene.collection
        for k, y in f["layers"].items():
            if k <= 0:
                continue
            if y["folder"]:
                layers[k] = c = bpy.data.collections.new(y["name"])
                c[wire.FOLDER_KEY] = True
                root.children.link(c)
            elif k not in layers:
                layers[k] = cad.layer_collection(context, y["name"])
            c = layers[k]
            c[cad.LEVEL_KEY] = int(k)
            if y["color"] is not None and "sc_layer_color" not in c:
                c["sc_layer_color"] = list(y["color"])
                c.color_tag = cad._color_tag(y["color"])
            if y["symmetric"] and not y["folder"]:      # (kept for an export; the mirrored half is not shown)
                plane = wire.plane_of(y)
                if plane is None:
                    warnings.append(f"layer {y['name']}: its symmetry plane is not a main plane through the origin")
                else:
                    c[wire.SYMM_KEY] = plane
        for k, y in f["layers"].items():
            c, up = layers.get(k), layers.get(y["parent"])
            if c is not None and up is not None and up is not c and c.name in root.children:
                up.children.link(c)
                root.children.unlink(c)
        context.view_layer.update()
        for k, y in f["layers"].items():
            if k in layers and not y["visible"]:
                lc = wire.layer_of(context.view_layer.layer_collection, layers[k])
                if lc is not None:
                    lc.hide_viewport = True


# --------------------------------------------------------------------------- export

def _full_points(ob):
    """The CVs of a Surfcore Surfacing object: the stored ones, unless a mesh vertex was moved."""
    me = ob.data if ob.type == 'MESH' else None
    P = np.empty(3 * len(me.vertices) if me is not None else 0, dtype=np.float32)
    if len(P):
        me.vertices.foreach_get("co", P)
    stored = np.array(ob.get(FULL_CV, ()), dtype=np.float64)
    if len(stored) and (not len(P) or len(stored) == len(P)):
        if len(P):
            S, Q = stored.reshape(-1, 3), P.reshape(-1, 3)
            same = np.all(S.astype(np.float32) == Q, axis=1)
            return np.where(same[:, None], S, Q.astype(np.float64))
        return stored.reshape(-1, 3)
    return P.astype(np.float64).reshape(-1, 3)


def entries(ob):
    """What an object gives to an export (cadshare.collect_items)."""
    if ob.type == 'EMPTY' or ob.get("sc_display") or ob.get("sc_symm_of"):
        return None
    if FULL_SURF in ob:
        d = json.loads(ob[FULL_SURF])
        loops = json.loads(ob[FULL_TRIM])["loops"] if FULL_TRIM in ob else None
        return [("surface", (d["du"], d["dv"], list(d["ku"]), list(d["kv"]), d["nu"], d["nv"], cad._xform(cad._M(ob), _full_points(ob)),
                             d.get("w")), loops)]
    if FULL_CURVE in ob:
        d = json.loads(ob[FULL_CURVE])
        return [("curve", (d["degree"], list(d["knots"]), cad._xform(cad._M(ob), _full_points(ob)), d.get("w")), None)] \
            if len(d.get("knots", [])) >= 2 else []
    return cad.foreign_entries(ob)


def colour_of(ob):
    """(rgb, name) of an object for an export, or None: its first material, else a non-white object colour."""
    m = bpy.data.materials.get(ob.get("sc_color_material", "") or "")
    for m in [m] if m is not None else [s.material for s in ob.material_slots]:
        if m is not None and not m.name.startswith(OWN_MATERIALS):
            return cad.material_rgb(m), m.name
    col = tuple(ob.color)[:3]
    return (tuple(cad.linear_to_srgb(c) for c in col), "") if any(abs(c - 1.0) > 1e-3 for c in col) else None


class _Collect:
    """What the export operators share."""
    PROGRAM = PROGRAM

    def _collect(self, objects, scene):
        at = {}                                 # (ob.users_collection walks every collection, for every object)
        for c in scene.collection.children_recursive:
            for o in c.objects:
                at.setdefault(o.as_pointer(), []).append(c)
        return cad.collect_items(objects, scene, self.structure, entries, colour_of, lambda o: at.get(o.as_pointer(), []))

    def _colour(self, ob):
        return colour_of(ob)


class SURFCOREX_OT_export_iges(_Collect, cad.ExportIGES, bpy.types.Operator):
    """Export IGES: NURBS surfaces (trimmed included) and curves, with layers, groups, names and colours"""
    bl_idname = "surfcore_exchange.export_iges"
    bl_label = "Export IGES"


class SURFCOREX_OT_export_wire(_Collect, wire.ExportWire, bpy.types.Operator):
    """Export an Alias .wire file: NURBS surfaces with their trims and curves, with layers, groups, names and colours. Uses the
    Alias installed on this computer and its licence"""
    bl_idname = "surfcore_exchange.export_wire"
    bl_label = "Export Alias Wire"


# --------------------------------------------------------------------------- menus

class SURFCOREX_FH_cad(bpy.types.FileHandler):
    """Drag CAD files onto the 3D view"""
    bl_idname = "SURFCOREX_FH_cad"
    bl_label = "CAD (Surfcore Exchange)"
    bl_import_operator = "surfcore_exchange.import_cad"
    bl_file_extensions = ".igs;.iges;.stp;.step;.wire"

    @classmethod
    def poll_drop(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'


def menu_import(self, context):
    self.layout.operator(SURFCOREX_OT_import.bl_idname, text="CAD (Surfcore Exchange: IGES, STEP, Alias wire)")


def menu_export(self, context):
    self.layout.operator(SURFCOREX_OT_export_iges.bl_idname, text="IGES (Surfcore Exchange, .igs)")
    if sys.platform == "win32":
        self.layout.operator(SURFCOREX_OT_export_wire.bl_idname, text="Alias Wire (Surfcore Exchange, .wire)")


CLASSES = (SURFCOREX_OT_import, SURFCOREX_OT_export_iges, SURFCOREX_OT_export_wire, SURFCOREX_FH_cad)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_file_import.append(menu_import)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)


def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
