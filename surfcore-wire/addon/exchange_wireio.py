# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias .wire files in Surfcore Exchange: import and export through the Alias installed on this computer (see wireio.py)."""
import bpy
from bpy.props import StringProperty

from . import ImportCAD, _Collect, cad
from . import wirefile as wire


class SURFCOREX_OT_import_wire(ImportCAD, bpy.types.Operator):
    """Import Alias .wire files: NURBS surfaces with their trims, curves and meshes, with layers, groups, names and colours. Needs
    Windows and an installed Alias; files saved by its Learning Edition cannot be read"""
    bl_idname = "surfcore_exchange.import_wire"
    bl_label = "Import Alias Wire"

    filter_glob: StringProperty(default="*.wire", options={'HIDDEN'})

    FILE_GROUP = False

    @staticmethod
    def _kind(path):
        return "WIRE"

    def _read(self, path):
        self._wire = wire.read(path)
        return wire.as_import(self._wire)

    def _file_layers(self, context):
        return wire.make_layers(context, self._wire)[0]

    def _flipped(self, k):
        return self._wire["surfs"][k]["opposite"]

    def _rest(self, context, layers, home, place, scale, mats, warnings, count):
        """Meshes, the layers' state, symmetry and visibility."""
        f = self._wire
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
        for k, y in f["layers"].items():
            c = layers.get(k)
            if c is None or y["folder"]:
                continue
            if y["state"] != "PICKABLE":                # (Alias: neither a reference nor an inactive layer can be picked)
                c[wire.STATE_KEY] = y["state"]
                c.hide_select = True
            if y["symmetric"]:                          # (kept for an export; the mirrored half is not shown)
                plane = wire.plane_of(y)
                if plane is None:
                    warnings.append(f"layer {y['name']}: its symmetry plane is not a main plane through the origin")
                else:
                    c[wire.SYMM_KEY] = plane
        context.view_layer.update()
        for k, y in f["layers"].items():
            if k in layers and not y["visible"]:
                lc = wire.layer_of(context.view_layer.layer_collection, layers[k])
                if lc is not None:
                    lc.hide_viewport = True


class SURFCOREX_OT_export_wire(_Collect, wire.ExportWire, bpy.types.Operator):
    """Export an Alias .wire file: NURBS surfaces with their trims and curves, with layers, groups, names and colours. Uses the
    Alias installed on this computer and its licence"""
    bl_idname = "surfcore_exchange.export_wire"
    bl_label = "Export Alias Wire"


class SURFCOREX_FH_wire(bpy.types.FileHandler):
    """Drag .wire files onto the 3D view"""
    bl_idname = "SURFCOREX_FH_wire"
    bl_label = "Alias Wire (Surfcore Exchange)"
    bl_import_operator = "surfcore_exchange.import_wire"
    bl_file_extensions = ".wire"

    @classmethod
    def poll_drop(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'


def menu_import(self, context):
    self.layout.operator(SURFCOREX_OT_import_wire.bl_idname, text="Alias Wire (Surfcore Exchange, .wire)")


def menu_export(self, context):
    self.layout.operator(SURFCOREX_OT_export_wire.bl_idname, text="Alias Wire (Surfcore Exchange, .wire)")


CLASSES = (SURFCOREX_OT_import_wire, SURFCOREX_OT_export_wire, SURFCOREX_FH_wire)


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
