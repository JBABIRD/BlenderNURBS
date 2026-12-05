# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick > Subdiv, Subdiv Edge Loop, Subdiv Loop From Edge, after Alias 2027.

Alias' tool clips: Subdiv "Picks or unpicks subdivision objects ... to quickly differentiate between subdivision and
NURBS objects"; Subdiv Edge Loop "Picks or unpicks subdivision edge loops. This tool does not select NURBS
components"; Subdiv Loop From Edge "Picks or unpicks the edge loop of a pre-selected subdivision edge".

Blender's subdivision objects are meshes with a Subdivision Surface modifier (as Box Mode and Subdiv to Mesh). Subdiv
is a pick mode (picking.py). Subdiv Edge Loop puts the subdivision objects (the picked ones, else all shown) into
Edit Mode with edge picking and starts a tool where a click picks the clicked edge's loop (Ctrl+click adds one,
Shift+click picks or unpicks one); Subdiv Loop From Edge extends the picked edges to their loops.
"""
import sys

import bpy


def is_subdiv(ob):
    return ob is not None and ob.type == 'MESH' and any(m.type == 'SUBSURF' for m in ob.modifiers)


def _enter_edit(context, obs):
    from . import remember_selection
    if context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for o in context.view_layer.objects:
        if o.select_get():
            o.select_set(False)
    for o in obs:
        o.select_set(True)
    remember_selection(context.view_layer)
    context.view_layer.objects.active = obs[0]
    pkg = sys.modules[__package__]
    pkg._busy = True                 # no selection sync during the mode change
    try:
        bpy.ops.object.mode_set(mode='EDIT')
    finally:
        pkg._busy = False
    bpy.ops.mesh.select_mode(type='EDGE')


class SURFCORE_OT_subdiv_edge_loop(bpy.types.Operator):
    """Subdiv Edge Loop (Alias: Pick): pick edge loops of subdivision objects; a click picks the loop of the clicked
    edge, Ctrl+click adds one, Shift+click picks or unpicks one"""
    bl_idname = "surfcore.subdiv_edge_loop"
    bl_label = "Subdiv Edge Loop"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = [o for o in context.selected_objects if is_subdiv(o)] or \
              [o for o in context.visible_objects if is_subdiv(o)]
        if not obs:
            self.report({'INFO'}, "Subdiv Edge Loop: no subdivision objects (meshes with a Subdivision Surface "
                                  "modifier)")
            return {'CANCELLED'}
        _enter_edit(context, obs)
        bpy.ops.mesh.select_all(action='DESELECT')
        try:
            bpy.ops.wm.tool_set_by_id(name="surfcore.subdiv_loop_tool")
        except (RuntimeError, TypeError):
            pass
        self.report({'INFO'}, "Subdiv Edge Loop: click an edge (Ctrl+click adds a loop, Shift+click picks or "
                              "unpicks one)")
        return {'FINISHED'}


class SURFCORE_OT_subdiv_loop_from_edge(bpy.types.Operator):
    """Subdiv Loop From Edge (Alias: Pick): the edge loops of the picked subdivision edges"""
    bl_idname = "surfcore.subdiv_loop_from_edge"
    bl_label = "Subdiv Loop From Edge"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode != 'EDIT_MESH' or not any(is_subdiv(o) for o in context.objects_in_mode):
            self.report({'INFO'}, "Subdiv Loop From Edge: pick edges of a subdivision object first (Subdiv Edge "
                                  "Loop, or Edit Mode)")
            return {'CANCELLED'}
        for o in context.objects_in_mode:
            o.update_from_editmode()
        if not any(e.select for o in context.objects_in_mode for e in o.data.edges):
            self.report({'INFO'}, "Subdiv Loop From Edge: pick an edge first")
            return {'CANCELLED'}
        bpy.ops.mesh.select_edge_loop_multi()      # (Blender 5.2: Select > Select Loops > Edge Loops)
        return {'FINISHED'}


class SURFCORE_TL_subdiv_loop(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'EDIT_MESH'
    bl_idname = "surfcore.subdiv_loop_tool"
    bl_label = "Subdiv Edge Loop"
    bl_description = "Click an edge: its loop is picked (Ctrl+click adds a loop, Shift+click picks or unpicks one)"
    bl_icon = "ops.mesh.loopcut_slide"
    bl_widget = None
    bl_keymap = (
        ("mesh.loop_select", {"type": 'LEFTMOUSE', "value": 'CLICK'},
         {"properties": [("extend", False), ("deselect", False), ("toggle", False)]}),
        ("mesh.loop_select", {"type": 'LEFTMOUSE', "value": 'CLICK', "ctrl": True},
         {"properties": [("extend", True), ("deselect", False), ("toggle", False)]}),
        ("mesh.loop_select", {"type": 'LEFTMOUSE', "value": 'CLICK', "shift": True},
         {"properties": [("extend", False), ("deselect", False), ("toggle", True)]}),
    )


CLASSES = (SURFCORE_OT_subdiv_edge_loop, SURFCORE_OT_subdiv_loop_from_edge)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_tool(SURFCORE_TL_subdiv_loop, separator=False, group=False)


def unregister():
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_subdiv_loop)
    except (ValueError, RuntimeError):
        pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
