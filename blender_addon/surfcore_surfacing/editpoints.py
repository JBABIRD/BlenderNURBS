# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit points (Alias Pick > Edit Point, then Move): drag the point where a curve passes at a knot.

The curve keeps its degree and knots; the CVs change as little as possible (least squares) so that the
dragged edit point goes exactly where the mouse is and every other edit point stays where it was.

    drag an edit point     it follows the mouse in the view plane
    Alt / Ctrl / Ctrl+Alt  grid / point / curve snap
    Esc / right button     cancel
"""
import math

import bpy
import gpu
import numpy as np
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector


def edit_params(crv):
    """The distinct knot values inside the domain (edit points), ends included."""
    deg, k = crv[0], crv[1]
    return sorted(set(float(x) for x in k[deg:len(k) - deg]))


def move_edit_point(crv, index, target):
    """The curve with edit point `index` at `target`, the other edit points kept, minimal CV change."""
    from .curveedit import basis_matrix
    deg, k, P, w = crv
    if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
        raise ValueError("rational curves are not supported")
    us = edit_params(crv)
    B = basis_matrix(k, deg, us)                     # rows: edit points, columns: CVs
    P = np.asarray(P, dtype=np.float64)
    cur = B @ P
    D = np.zeros_like(cur)
    D[index] = np.asarray(target, dtype=np.float64) - cur[index]
    dP = np.linalg.pinv(B) @ D                       # minimum-norm solution of B dP = D
    return deg, list(k), [tuple(map(float, q)) for q in P + dP], None


def _curves(context):
    from .curves import is_sc_curve
    return [o for o in context.visible_objects if is_sc_curve(o) and not o.get("sc_display")
            and len(o.get("sc_cv", [])) >= 6]


class SURFCORE_OT_edit_point_drag(bpy.types.Operator):
    """Edit Point: drag the point where a curve passes at a knot (the other edit points stay)"""
    bl_idname = "surfcore.edit_point_drag"
    bl_label = "Move Edit Point"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        from .curves import _snap_radius
        from .curveedit import world
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        sc = _sc()
        best, bd = None, _snap_radius()
        for ob in _curves(context):
            crv = world(ob)
            for i, u in enumerate(edit_params(crv)):
                p = sc.curve_eval(crv, u, 0)[0]
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < bd:
                    best, bd = (ob, i, p), (s - mouse).length
        if best is None:
            self.report({'INFO'}, "Edit Point: drag an edit point (small square) of a curve")
            return {'CANCELLED'}
        self.ob, self.i, p = best
        self.base = world(self.ob)
        self.p0 = Vector(p)
        self.w0 = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
        for o in context.selected_objects:
            o.select_set(False)
        self.ob.select_set(True)
        context.view_layer.objects.active = self.ob
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _move(self, context, event):
        from .curves import snap
        from .curveedit import replace_curve
        region, rv3d = context.region, context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        what = ""
        if event.ctrl or event.alt:
            p, what = snap(context, region, rv3d, mouse, event.alt, event.ctrl, exclude={self.ob.name},
                           spacing=context.scene.surfcore_curve.grid_spacing)
        else:
            w = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
            p = tuple(self.p0 + (w - self.w0))
        try:
            replace_curve(self.ob, move_edit_point(self.base, self.i, p))
        except (ValueError, np.linalg.LinAlgError) as e:
            context.area.header_text_set(f"Edit Point: {e}")
            return
        snap_txt = f"  [{what} snap]" if what else ""
        context.area.header_text_set(f"Edit Point {self.i + 1} of {self.ob.name} at {p[0]:.4f} {p[1]:.4f} {p[2]:.4f}"
                                     f"{snap_txt}   Esc / right button: cancel")

    def modal(self, context, event):
        from .curveedit import replace_curve
        if event.type == 'MOUSEMOVE':
            self._move(context, event)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            replace_curve(self.ob, self.base)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


def _sc():
    from . import sc
    return sc


class SURFCORE_TL_edit_point(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.edit_point_tool"
    bl_label = "Edit Point"
    bl_description = ("Drag the edit points (squares) of curves: the curve passes through the new point, the other "
                      "edit points stay. Alt: grid, Ctrl: point, Ctrl+Alt: curve snap")
    bl_icon = "ops.curve.vertex_random"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.edit_point_drag", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, None)
         for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
        + [("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
           ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)])


PROMPT = "Edit Point: drag an edit point (square) of a curve   Alt: grid  Ctrl: point  Ctrl+Alt: curve"


def draw_edit_points():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode or 'OBJECT', create=False)
        if tool is None or tool.idname != "surfcore.edit_point_tool":
            return
        from .curveedit import world
        sc = _sc()
        marks = []
        for ob in _curves(ctx):
            crv = world(ob)
            for u in edit_params(crv):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(sc.curve_eval(crv, u, 0)[0]))
                if s is None:
                    continue
                r = 3.5
                q = [(s.x - r, s.y - r), (s.x + r, s.y - r), (s.x + r, s.y + r), (s.x - r, s.y + r)]
                marks += [q[0], q[1], q[1], q[2], q[2], q[3], q[3], q[0]]
    except (ReferenceError, ValueError, KeyError, AttributeError):
        return
    if not marks:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5)
    shader.uniform_float("color", (0.95, 0.35, 0.35, 1.0))
    batch_for_shader(shader, 'LINES', {"pos": marks}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


_handle = None


def register():
    bpy.utils.register_class(SURFCORE_OT_edit_point_drag)
    bpy.utils.register_tool(SURFCORE_TL_edit_point, after={"surfcore.pick_tool"}, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_edit_points, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_edit_point)
    except (RuntimeError, ValueError):
        pass
    bpy.utils.unregister_class(SURFCORE_OT_edit_point_drag)
