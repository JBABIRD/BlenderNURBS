# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig Toolbox > Show Pick Mask: which types of objects the toolbox's tools pick.

As Alias 2027.1's window (alias_check/TRANSFORMER_RIG_2027.md): "Transformer Rig Pick Mask", a header that names what is picked, one mask for all
tools (a type switched off for constraints is off for targets too), types the running tool does not take greyed out; Surface, Mesh
and Curve on by default; Reset, Clear All. Alias' types that the rig here does not take (Point, Group / Instance, Surface Isoparam, Surface Trim Edge,
Subdivision Body and Vertex, Selection Sets, Chain Select) are left out; curves on surface go with Curve, a shell's surfaces with Surface.
"""
import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty

TYPES = [("surfaces", "Surface"), ("meshes", "Mesh"), ("curves", "Curve")]
MODES = {"targets": ("Select Target Geometry By", ("transformer_rig", "transformer_rig_flexible", "transformer_rig_rigid")),
         "modifiers": ("Select Modifier Geometry By", ("transformer_rig_free_modifier", "transformer_rig_predefined_modifier")),
         "constraints": ("Select Constraint Geometry By", ("transformer_rig_constraint",)),
         "remove": ("Select Geometry To Remove By", ("transformer_rig_remove",))}
OF_TOOL = {"surfcore." + op: mode for mode, (_t, ops) in MODES.items() for op in ops}


def takes(mode, name):
    """Does a tool of that mode take the type? (Alias: no meshes as modifiers and constraints.)"""
    return name != "meshes" or mode in ("targets", "remove")


class SurfcoreRigPickMask(bpy.types.PropertyGroup):
    surfaces: BoolProperty(name="Surface", default=True, description="Surfaces, also those of a shell")
    meshes: BoolProperty(name="Mesh", default=True, description="Meshes")
    curves: BoolProperty(name="Curve", default=True, description="Curves, also curves on surface")


def mask():
    return bpy.context.window_manager.surfcore_rig_mask


def allows(ob):
    """May a click or box pick ob now? Always, unless a tool of the toolbox waits for picks and the mask leaves ob's type out."""
    from .prompts import waiting
    mode = OF_TOOL.get(waiting["tool"])
    if mode is None:
        return True
    from .picking import KIND_OPTION, kind_of
    name = KIND_OPTION.get(kind_of(ob))
    name = "surfaces" if name == "shells" else name
    return name not in dict(TYPES) or not takes(mode, name) or bool(getattr(mask(), name))


def note(op):
    """For the status bar: what the mask leaves the tool op to pick ("" when nothing is left out)."""
    mode = OF_TOOL.get(op)
    if mode is None:
        return ""
    can = [(name, label) for name, label in TYPES if takes(mode, name)]
    on = [label for name, label in can if getattr(mask(), name)]
    return "" if len(on) == len(can) else f"   Pick Mask: {', '.join(on) or 'nothing'}"


class SURFCORE_OT_transformer_rig_pick_mask_set(bpy.types.Operator):
    bl_idname = "surfcore.transformer_rig_pick_mask_set"
    bl_label = "Transformer Rig Pick Mask"
    bl_options = {'INTERNAL'}

    clear: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        return "All types off" if properties.clear else "The types as at first: Surface, Mesh and Curve on"

    def execute(self, context):
        for name, _label in TYPES:
            if self.clear:
                setattr(mask(), name, False)
            else:
                mask().property_unset(name)
        return {'FINISHED'}


class SURFCORE_OT_transformer_rig_pick_mask(bpy.types.Operator):
    """Show Pick Mask (Alias' Transformer Rig Toolbox): the types of objects that can be picked for the rig; the tool that waits for
    picks goes on"""
    bl_idname = "surfcore.transformer_rig_pick_mask"
    bl_label = "Show Pick Mask"

    mode: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from .prompts import waiting
        self.mode = OF_TOOL.get(waiting["tool"], "targets")
        return context.window_manager.invoke_popup(self, width=260)

    def draw(self, context):
        mode = self.mode if self.mode in MODES else "targets"
        col = self.layout.column(align=True)
        col.label(text="Transformer Rig Pick Mask")
        col.label(text=MODES[mode][0])
        for name, _label in TYPES:
            row = col.row()
            row.enabled = takes(mode, name)
            row.prop(mask(), name)
        row = col.row(align=True)
        row.operator(SURFCORE_OT_transformer_rig_pick_mask_set.bl_idname, text="Reset").clear = False
        row.operator(SURFCORE_OT_transformer_rig_pick_mask_set.bl_idname, text="Clear All").clear = True

    def execute(self, context):
        return {'FINISHED'}


CLASSES = (SurfcoreRigPickMask, SURFCORE_OT_transformer_rig_pick_mask_set, SURFCORE_OT_transformer_rig_pick_mask)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.surfcore_rig_mask = PointerProperty(type=SurfcoreRigPickMask)


def unregister():
    del bpy.types.WindowManager.surfcore_rig_mask
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
