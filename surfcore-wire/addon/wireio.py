# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias .wire files: import and export through the Alias installed on this computer.

The format is Autodesk's own. Surfcore does not read or write it itself: a small separate program (surfcore_wire.exe, source
in surfcore-wire/, Apache-2.0) uses the OpenModel interface that every Alias brings along, with the licence of that Alias, and
passes plain text to and from this module (the format is described at the top of surfcore_wire.cpp). So it needs Windows and
an installed Alias (made and tested with 2027.1; the interface reads files of older versions too, not of newer ones).

Files saved by the Alias Learning Edition cannot be imported: Autodesk's interface refuses them. Surfcore does not work around
that; it says so (`stamp`).

Import: surfaces (exact, trims as polylines within 0.0005 mm), shells, curves, meshes; layers with their folders, colours,
visibility and symmetry, groups, names, shader colours, hidden objects, the visual orientation. Instances become real copies.
Export: surfaces with their trims, curves, meshes (option), the same structure the other way round.
"""
import bpy
from bpy.props import StringProperty

from .importing import _ImportCAD
from .wirefile import (LEARNING, NEEDS_ALIAS, ExportWire, WireError, _version, as_import, installs, is_plain_mesh, make_layers,  # noqa: F401
                       parse, plane_of, read, run_helper, stamp, write_text)


# --------------------------------------------------------------------------- import

class SURFCORE_OT_import_wire(_ImportCAD, bpy.types.Operator):
    """Import Alias .wire files: surfaces with their trims, shells, curves and meshes, with layers, groups, names and shader
    colours. Uses the Alias installed on this computer and its licence; files saved by the Learning Edition cannot be read"""
    bl_idname = "surfcore.import_wire"
    bl_label = "Import Alias Wire (Surfcore)"

    filter_glob: StringProperty(default="*.wire", options={'HIDDEN'})

    LABEL = "Surfcore wire:"
    FILE_GROUP = False          # as opening a file in Alias: no group around it

    @staticmethod
    def _kind(path):
        return "WIRE"

    def _read(self, path):
        self._file = read(path)
        return as_import(self._file)

    def _make_layers(self, context):
        colls, self._new_layers = make_layers(context, self._file)
        return colls

    def _finish(self, context, d):
        from . import cadio, layers as lay, layersymm, visual
        f, made = self._file, d["made"]
        for s, ob in zip(f["surfs"], made):
            if s["opposite"]:
                visual.set_opposite(ob, True)
        cache = {}
        for m in f["meshes"]:
            me = bpy.data.meshes.new(m["name"] or "mesh")
            me.from_pydata((m["verts"] * d["scale"]).tolist(), [], m["tris"].tolist())
            me.validate()
            me.shade_smooth()
            ob = bpy.data.objects.new(m["name"] or "mesh", me)
            d["collection"].objects.link(ob)
            colour = f["shaders"].get(m["shader"])
            if colour is not None and self.materials:
                me.materials.append(cadio.color_material(colour[0], colour[1], cache))
            if self.structure:
                d["place"](ob, (m["id"], m["layer"], not m["visible"], None, ""), None)
            made.append(ob)
        if f["meshes"]:
            self.report({'INFO'}, f"{len(f['meshes'])} meshes imported")
        if self.structure:
            self._layers(context, f, d, lay, layersymm)

    def _layers(self, context, f, d, lay, layersymm):
        """The layers' numbers, states, symmetry and visibility (after the objects are on them)."""
        colls = {k: c for k, c in d["layers"].items() if k in f["layers"]}
        used = {lay.layer_number(c) for c in bpy.data.collections}
        for k in sorted(self._new_layers):
            if k not in used:                               # (else layers.number_layers gives it a free one)
                lay.give_number(colls[k], k)
        for k, c in colls.items():
            y = f["layers"][k]
            if y["state"] != "PICKABLE" and not y["folder"]:
                lay.set_state(context.scene, c, y["state"])
            if y["symmetric"] and not y["folder"]:
                plane = plane_of(y)
                if plane is None:
                    d["warnings"].append(f"layer {y['name']}: its symmetry plane is not a main plane through the origin")
                else:
                    layersymm.symmetry_on(context.scene, c, plane)
        context.view_layer.update()
        for k, c in colls.items():
            if not f["layers"][k]["visible"]:
                lc = lay._layer_collection(context.view_layer, c)
                if lc is not None:
                    lc.hide_viewport = True


class SURFCORE_FH_wire(bpy.types.FileHandler):
    """Drag .wire files onto the 3D view"""
    bl_idname = "SURFCORE_FH_wire"
    bl_label = "Alias Wire (Surfcore)"
    bl_import_operator = "surfcore.import_wire"
    bl_file_extensions = ".wire"

    @classmethod
    def poll_drop(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'


# --------------------------------------------------------------------------- export

class SURFCORE_OT_export_wire(ExportWire, bpy.types.Operator):
    """Export an Alias .wire file: surfaces with their trims and curves, with layers, groups, names and colours. Uses the Alias
    installed on this computer and its licence"""
    bl_idname = "surfcore.export_wire"
    bl_label = "Export Alias Wire"

    def _collect(self, objects, scene):
        from . import cadio
        return cadio.collect(objects, scene, self.structure)

    def _colour(self, ob):
        from . import cadio
        return cadio.object_color(ob)


# --------------------------------------------------------------------------- menus

def menu_import(self, context):
    self.layout.operator(SURFCORE_OT_import_wire.bl_idname, text="Alias Wire (Surfcore, .wire)")


def menu_export(self, context):
    self.layout.operator(SURFCORE_OT_export_wire.bl_idname, text="Alias Wire (Surfcore, .wire)")


CLASSES = (SURFCORE_OT_import_wire, SURFCORE_OT_export_wire, SURFCORE_FH_wire)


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
