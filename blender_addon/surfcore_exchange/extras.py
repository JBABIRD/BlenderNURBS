# SPDX-License-Identifier: GPL-3.0-or-later
"""Switches with Variant Sets and the Shader Library in Surfcore Exchange (user request 2026-12-29): two panels in the sidebar's tab "Surfcore", and the
handler that sees what joins or leaves a switch. The modules are Surfcore Surfacing's own (switches, variants, shaderlib, shadernodes, shaderdrop,
shaderassets); what they need from its tools is here in small modules of the same names: switchhist, picking, cadio, prompts, borders, shadeviews.
With Surfcore Surfacing enabled in the same Blender only its panels and commands are there."""
import bpy
from bpy.app.handlers import persistent

from . import icons, nametable, shaderlib, switches, variants

_on = [False]


class _Panel(bpy.types.Panel):
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', "Surfcore"

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'


class SURFCOREX_PT_variants(_Panel):
    bl_idname, bl_label, bl_order = "SURFCOREX_PT_variants", "Variants", 0

    def draw(self, context):
        variants.draw_body(self.layout, context)


class SURFCOREX_PT_shaders(_Panel):
    bl_idname, bl_label, bl_order = "SURFCOREX_PT_shaders", "Shader Library", 1

    def draw(self, context):
        shaderlib.draw_body(self.layout, context)


def _object_menu(self, context):
    if context.mode == 'OBJECT':
        self.layout.separator()
        self.layout.operator("surfcore.switch_create")
        self.layout.operator("surfcore.switch_new_version")


@persistent
def _updated(scene, depsgraph):
    try:
        ups = [u for u in depsgraph.updates if isinstance(u.id, bpy.types.Object)]
        obs = [u.id.original for u in ups]
        switches.updated(scene, depsgraph, obs, [(o, u.is_updated_geometry, u.is_updated_transform) for o, u in zip(obs, ups)
                                                 if u.is_updated_geometry or u.is_updated_transform])
    except (AttributeError, ReferenceError) as e:
        print(f"Surfcore Exchange: switches: {e!r}")


@persistent
def _other_objects(*_args):
    switches.forget()                               # (an undo or another file: the objects are other ones)


def _handlers():
    h = bpy.app.handlers
    return (h.depsgraph_update_post, _updated), (h.undo_post, _other_objects), (h.redo_post, _other_objects), (h.load_post, _other_objects)


def register():
    if _on[0] or hasattr(bpy.types.Scene, "surfcore_variants"):         # (Surfcore Surfacing has them)
        return
    _on[0] = True
    icons.register()
    nametable.hook()
    shaderlib.register()
    variants.register()
    for c in (SURFCOREX_PT_variants, SURFCOREX_PT_shaders):
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_object.append(_object_menu)
    for hs, f in _handlers():
        hs.append(f)


def unregister():
    if not _on[0]:
        return
    _on[0] = False
    for hs, f in _handlers():
        if f in hs:
            hs.remove(f)
    bpy.types.VIEW3D_MT_object.remove(_object_menu)
    for c in (SURFCOREX_PT_shaders, SURFCOREX_PT_variants):
        bpy.utils.unregister_class(c)
    variants.unregister()
    shaderlib.unregister()
    nametable.unhook()
    icons.unregister()
