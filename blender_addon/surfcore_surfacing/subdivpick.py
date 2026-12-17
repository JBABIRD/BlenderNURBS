# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick > Subdiv, Subdiv Edge Loop, Subdiv Loop From Edge, after Alias 2027.

Alias' tool clips: Subdiv "Picks or unpicks subdivision objects ... to quickly differentiate between subdivision and
NURBS objects"; Subdiv Edge Loop "Picks or unpicks subdivision edge loops. This tool does not select NURBS
components"; Subdiv Loop From Edge "Picks or unpicks the edge loop of a pre-selected subdivision edge".

Blender's subdivision objects are meshes with a Subdivision Surface modifier (as Box Mode and Subdiv to Mesh). Subdiv
is a pick mode (picking.py). Subdiv Edge Loop puts all shown subdivision objects into Edit Mode with edge picking and
starts a tool with Alias' mouse buttons (alias_check/SUBDIV_LOOPS_2027.md): left toggles the edges of the clicked edge's
loop one by one, middle adds the loop, right unpicks it, a box picks the loops of its edges; what was picked stays.
Subdiv Loop From Edge extends the picked edges to their loops. The loops are Alias' (`edge_loop`), not Blender's: these
run along a whole border and past other vertices.
"""
import sys

import bpy


def is_subdiv(ob):
    return ob is not None and ob.type == 'MESH' and any(m.type == 'SUBSURF' for m in ob.modifiers)


def edge_loop(edge):
    """The edges of Alias' loop through a BMesh edge (Alias 2027.1, all 287 edges of four cages): from both ends, an inner
    edge goes straight on (to the edge it shares no face with) at vertices inside the mesh with exactly 4 edges, a border
    edge along the border at vertices with exactly 3; all other vertices end it."""
    loop = {edge}
    border = len(edge.link_faces) == 1
    if not border and len(edge.link_faces) != 2:
        return loop
    for v in edge.verts:
        e = edge
        while True:
            rim = [x for x in v.link_edges if len(x.link_faces) == 1]
            if border:
                on = [x for x in rim if x is not e] if len(v.link_edges) == 3 else []
            else:
                faces = set(e.link_faces)
                on = [x for x in v.link_edges if x is not e and not faces & set(x.link_faces)] \
                    if len(v.link_edges) == 4 and not rim else []
            if len(on) != 1 or on[0] in loop:
                break
            e = on[0]
            loop.add(e)
            v = e.other_vert(v)
    return loop


def _meshes(context):
    """[(mesh, its BMesh)] of the subdivision objects in Edit Mode."""
    import bmesh
    out = {}
    for o in context.objects_in_mode:
        if is_subdiv(o):
            out[o.data.name] = (o.data, bmesh.from_edit_mesh(o.data))
    return list(out.values())


def picked(context):
    return [{e.index for e in bm.edges if e.select and not e.hide} for _me, bm in _meshes(context)]


def show_picked(context, sets):
    """Exactly these edges picked (by index, one set per mesh of _meshes)."""
    import bmesh
    for (me, bm), on in zip(_meshes(context), sets):
        for x in (*bm.faces, *bm.edges, *bm.verts):
            x.select = False
        bm.edges.ensure_lookup_table()
        for i in on:
            bm.edges[i].select_set(True)
        bm.select_history.clear()
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)


def pick_loops(context, hit, before, mode):
    """The loops of the edges `hit` (sets as show_picked takes) with the picks `before`: 'TOGGLE' edge by edge, 'ADD',
    'UNPICK'."""
    out = []
    for (_me, bm), h, old in zip(_meshes(context), hit, before):
        bm.edges.ensure_lookup_table()
        loops = {e.index for i in h for e in edge_loop(bm.edges[i]) if not e.hide}
        out.append(old ^ loops if mode == 'TOGGLE' else old | loops if mode == 'ADD' else old - loops)
    show_picked(context, out)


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
    """Subdiv Edge Loop (Alias: Pick): pick edge loops of subdivision objects. Left mouse button: pick or unpick the loop
    of the clicked edge, middle: add it, right: unpick it; a box picks the loops of its edges"""
    bl_idname = "surfcore.subdiv_edge_loop"
    bl_label = "Subdiv Edge Loop"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = [o for o in context.visible_objects if is_subdiv(o)]          # (Alias: all shown ones, picked or not)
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
        self.report({'INFO'}, "Use mouse to pick / unpick: [Left Toggle] [Middle Add] [Right Unpick]")
        return {'FINISHED'}


class SURFCORE_OT_subdiv_loop_from_edge(bpy.types.Operator):
    """Subdiv Loop From Edge (Alias: Pick): the edge loops of the picked subdivision edges"""
    bl_idname = "surfcore.subdiv_loop_from_edge"
    bl_label = "Subdiv Loop From Edge"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sets = picked(context) if context.mode == 'EDIT_MESH' else []
        if not any(sets):
            self.report({'INFO'}, "Cannot select loop(s): pick edges of a subdivision object first (Subdiv Edge Loop, or "
                                  "Edit Mode)")
            return {'CANCELLED'}
        pick_loops(context, sets, sets, 'ADD')
        return {'FINISHED'}


class SURFCORE_OT_subdiv_loop_click(bpy.types.Operator):
    """Pick or unpick the loop of the clicked edge"""
    bl_idname = "surfcore.subdiv_loop_click"
    bl_label = "Subdiv Edge Loop"
    bl_options = {'UNDO', 'INTERNAL'}

    mode: bpy.props.EnumProperty(items=[(m, m.title(), "") for m in ("TOGGLE", "ADD", "UNPICK")], options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH' and context.region_data is not None

    def invoke(self, context, event):
        before = picked(context)
        show_picked(context, [set() for _ in before])
        try:                                 # Blender finds the edge under the mouse
            bpy.ops.view3d.select('EXEC_DEFAULT', location=(event.mouse_region_x, event.mouse_region_y))
            hit = picked(context)
        except RuntimeError:
            hit = [set() for _ in before]
        if len(hit) != len(before) or not any(hit):
            show_picked(context, before)     # beside every edge: the picks stay
            return {'CANCELLED'}
        pick_loops(context, hit, before, self.mode)
        return {'FINISHED'}


_before_box = []


class SURFCORE_OT_subdiv_loop_box_start(bpy.types.Operator):
    """Remember the picked edges before a box"""
    bl_idname = "surfcore.subdiv_loop_box_start"
    bl_label = "Box Start"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        _before_box[:] = picked(context)
        return {'FINISHED'}


class SURFCORE_OT_subdiv_loop_box_end(bpy.types.Operator):
    """Pick the loops of the edges in the box beside those picked before"""
    bl_idname = "surfcore.subdiv_loop_box_end"
    bl_label = "Box End"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        hit = picked(context)
        if len(hit) == len(_before_box):
            pick_loops(context, hit, list(_before_box), 'ADD')
        return {'FINISHED'}


class SURFCORE_OT_subdiv_loop_box(bpy.types.Macro):
    """Pick the loops of the edges in a box"""
    bl_idname = "surfcore.subdiv_loop_box"
    bl_label = "Subdiv Edge Loop Box"
    bl_options = {'UNDO', 'INTERNAL'}


class SURFCORE_TL_subdiv_loop(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'EDIT_MESH'
    bl_idname = "surfcore.subdiv_loop_tool"
    bl_label = "Subdiv Edge Loop"
    bl_description = "Click an edge: left picks or unpicks its loop, middle adds it, right unpicks it; a box picks loops"
    bl_icon = "ops.mesh.loopcut_slide"
    bl_widget = None
    bl_keymap = (
        ("surfcore.subdiv_loop_click", {"type": 'LEFTMOUSE', "value": 'CLICK'}, {"properties": [("mode", 'TOGGLE')]}),
        ("surfcore.subdiv_loop_click", {"type": 'LEFTMOUSE', "value": 'CLICK', "ctrl": True},
         {"properties": [("mode", 'ADD')]}),
        ("surfcore.subdiv_loop_click", {"type": 'LEFTMOUSE', "value": 'CLICK', "shift": True},
         {"properties": [("mode", 'UNPICK')]}),
        ("surfcore.subdiv_loop_click", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, {"properties": [("mode", 'ADD')]}),
        ("surfcore.subdiv_loop_click", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, {"properties": [("mode", 'UNPICK')]}),
        ("surfcore.subdiv_loop_box", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG'}, None),
    )


CLASSES = (SURFCORE_OT_subdiv_edge_loop, SURFCORE_OT_subdiv_loop_from_edge, SURFCORE_OT_subdiv_loop_click,
           SURFCORE_OT_subdiv_loop_box_start, SURFCORE_OT_subdiv_loop_box_end, SURFCORE_OT_subdiv_loop_box)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    SURFCORE_OT_subdiv_loop_box.define("SURFCORE_OT_subdiv_loop_box_start")
    box = SURFCORE_OT_subdiv_loop_box.define("VIEW3D_OT_select_box")
    box.properties.mode, box.properties.wait_for_input = 'SET', False
    SURFCORE_OT_subdiv_loop_box.define("SURFCORE_OT_subdiv_loop_box_end")
    bpy.utils.register_tool(SURFCORE_TL_subdiv_loop, separator=False, group=False)


def unregister():
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_subdiv_loop)
    except (ValueError, RuntimeError):
        pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
