# SPDX-License-Identifier: GPL-3.0-or-later
"""Drag Keypoints (Alias Keypoint Curve Toolbox > drag): move the points a keypoint curve was drawn
with (line ends, polyline corners, arc points, circle centre, rectangle corners ...); the curve is
rebuilt from them, so a line stays a line and an arc stays an arc.

    drag a keypoint        it follows the mouse in the view plane
    Alt / Ctrl / Ctrl+Alt  grid / point / curve snap while dragging
    Esc / right button     cancel

Points that were picked on another curve (tangent and perpendicular lines ...) are left alone.
A curve that was changed after it was drawn (CVs moved, rebuilt, trimmed) no longer follows its
keypoints; the tool says so and leaves it unchanged.
"""
import json
import math

import bpy
import gpu
import numpy as np
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

KEYPOINT_KINDS = {"LINE", "POLY", "ARC3", "RECT", "KCIRC", "CIRCLE", "ELLIPSE", "ARC2", "ARCTAN", "LTAN", "LPERP",
                  "LPAR", "LANGLE", "LTAN2", "OFFPT", "LINEARC"}


def _cu():
    from . import curves
    return curves


def keypoint_curves(context):
    cu = _cu()
    out = []
    for ob in context.visible_objects:
        if not cu.is_sc_curve(ob) or cu.INPUT_KEY not in ob or ob.get(cu.ADD_KEY):
            continue
        if cu.curve_def(ob).get("kind") in KEYPOINT_KINDS and len(ob[cu.INPUT_KEY]) >= 6:
            out.append(ob)
    return out


def keypoints(ob):
    flat = list(ob[_cu().INPUT_KEY])
    return [tuple(flat[k:k + 3]) for k in range(0, len(flat), 3)]


def _fixed(ob, kind):
    """Indices of the keypoints that were picked on other curves (not draggable)."""
    steps = _cu().CURVE_STEPS.get(kind, ())
    return set(steps)


def _state(ob):
    from . import CV_KEY
    cu = _cu()
    return (json.dumps(cu.curve_def(ob)), list(ob[CV_KEY]))


def follows_keypoints(context, ob):
    """True when rebuilding from the keypoints gives the curve as it is (it was not edited since)."""
    from . import CV_KEY
    cu = _cu()
    before = _state(ob)
    cu.rebuild_from_input(ob, cu._Opts(context.scene.surfcore_curve, cu.curve_def(ob).get("kind")))
    after = _state(ob)
    same = before[0] == after[0] or json.loads(before[0]).get("knots") == json.loads(after[0]).get("knots")
    same = same and len(before[1]) == len(after[1]) and \
        (not before[1] or float(np.abs(np.array(before[1]) - np.array(after[1])).max()) < 1e-9)
    if not same:                                             # put the edited curve back
        d = json.loads(before[0])
        flat = before[1]
        pts = [tuple(flat[k:k + 3]) for k in range(0, len(flat), 3)]
        cu.write_curve(ob, (d["degree"], d["knots"], pts, None))
        ob[cu.CURVE_KEY] = before[0]
        cu.rebuild_display(ob)
    return same


class SURFCORE_OT_drag_keypoint(bpy.types.Operator):
    """Drag Keypoints: drag a point a keypoint curve was drawn with; the curve is rebuilt"""
    bl_idname = "surfcore.drag_keypoint"
    bl_label = "Drag Keypoint"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        cu = _cu()
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        best, bd = None, cu._snap_radius()
        for ob in keypoint_curves(context):
            kind = cu.curve_def(ob).get("kind")
            fixed = _fixed(ob, kind)
            for i, p in enumerate(keypoints(ob)):
                if i in fixed:
                    continue
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < bd:
                    best, bd = (ob, i), (s - mouse).length
        if best is None:
            self.report({'INFO'}, "Drag Keypoints: drag a keypoint of a line, arc, circle, rectangle ...")
            return {'CANCELLED'}
        ob, i = best
        if not follows_keypoints(context, ob):
            self.report({'WARNING'}, f"Drag Keypoints: {ob.name} was changed after it was drawn; "
                                     "its keypoints no longer define it")
            return {'CANCELLED'}
        self.ob, self.i = ob, i
        self.kind = cu.curve_def(ob).get("kind")
        self.input0 = list(ob[cu.INPUT_KEY])
        self.p0 = Vector(keypoints(ob)[i])
        self.w0 = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _move(self, context, event):
        cu = _cu()
        region, rv3d = context.region, context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        what = ""
        if event.ctrl or event.alt:
            p, what = cu.snap(context, region, rv3d, mouse, event.alt, event.ctrl, exclude={self.ob.name},
                              spacing=context.scene.surfcore_curve.grid_spacing)
        else:
            w = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
            p = tuple(self.p0 + (w - self.w0))
        flat = list(self.input0)
        flat[3 * self.i: 3 * self.i + 3] = [float(p[0]), float(p[1]), float(p[2])]
        self.ob[cu.INPUT_KEY] = flat
        cu.rebuild_from_input(self.ob, cu._Opts(context.scene.surfcore_curve, self.kind))
        try:
            from .surftools import update_builds_using
            update_builds_using(self.ob.name)
        except Exception as e:                # history must never break an edit
            print("Surfcore history:", e)
        snap = f"  [{what} snap]" if what else ""
        context.area.header_text_set(f"Drag Keypoints: {self.ob.name} point {self.i + 1} at "
                                     f"{p[0]:.4f} {p[1]:.4f} {p[2]:.4f}{snap}   Esc / right button: cancel")

    def modal(self, context, event):
        cu = _cu()
        if event.type == 'MOUSEMOVE':
            self._move(context, event)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.ob[cu.INPUT_KEY] = self.input0
            cu.rebuild_from_input(self.ob, cu._Opts(context.scene.surfcore_curve, self.kind))
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_TL_drag_keypoints(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.drag_keypoints_tool"
    bl_label = "Drag Keypoints"
    bl_description = ("Drag the keypoints of lines, arcs, circles and rectangles; the curve is rebuilt from them. "
                      "Alt: grid, Ctrl: point, Ctrl+Alt: curve snap")
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.drag_keypoint", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, None)
         for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
        + [("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
           ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)])

    def draw_settings(context, layout, tool):
        layout.prop(context.scene.surfcore_curve, "grid_spacing")


PROMPT = "Drag Keypoints: drag a keypoint (circles) of a line, arc, circle or rectangle   Alt: grid  Ctrl: point  Ctrl+Alt: curve"


def draw_keypoints():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode or 'OBJECT', create=False)
        if tool is None or tool.idname != "surfcore.drag_keypoints_tool":
            return
        cu = _cu()
        rings = []
        for ob in keypoint_curves(ctx):
            fixed = _fixed(ob, cu.curve_def(ob).get("kind"))
            for i, p in enumerate(keypoints(ob)):
                if i in fixed:
                    continue
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is None:
                    continue
                r = 5.0
                for k in range(12):
                    a0, a1 = 2 * math.pi * k / 12, 2 * math.pi * (k + 1) / 12
                    rings += [(s.x + r * math.cos(a0), s.y + r * math.sin(a0)),
                              (s.x + r * math.cos(a1), s.y + r * math.sin(a1))]
    except (ReferenceError, ValueError, KeyError, AttributeError):
        return
    if not rings:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(2.0)
    shader.uniform_float("color", (0.4, 0.85, 1.0, 1.0))
    batch_for_shader(shader, 'LINES', {"pos": rings}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


_handle = None


def register():
    bpy.utils.register_class(SURFCORE_OT_drag_keypoint)
    bpy.utils.register_tool(SURFCORE_TL_drag_keypoints, after={"surfcore.blend_edit_tool"}, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_keypoints, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_drag_keypoints)
    except (RuntimeError, ValueError):
        pass
    bpy.utils.unregister_class(SURFCORE_OT_drag_keypoint)
