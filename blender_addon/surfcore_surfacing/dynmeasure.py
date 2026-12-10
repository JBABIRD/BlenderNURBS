# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate > Dynamic Measurement, after Alias 2027.

Alias' tool clip: "Quickly measures distances. It is especially useful on shaded models during design reviews."

Press on the model, drag and let go: the distance between the two points (on the shaded geometry under the cursor;
off the model, on the plane through the first point facing the view) is drawn with its X / Y / Z parts while
dragging and stays until the next drag. Nothing is added to the scene (use the Distance locator to keep a
measurement). Esc, Enter or a right click ends the tool.
"""
import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
from bpy_extras import view3d_utils
from mathutils import Vector

_state = {"a": None, "b": None, "handle": None, "live": False}
LINE = (1.0, 0.85, 0.2, 1.0)


def label(a, b, mm):
    """'d mm  (dx, dy, dz)' of the points a, b (scene units) in mm."""
    d = (Vector(b) - Vector(a)) * mm
    return f"{d.length:.4f} mm   dx {d.x:.4f}  dy {d.y:.4f}  dz {d.z:.4f}"


def point_at(context, mouse, plane_point=None, view=None):
    """The point on the shaded geometry under the mouse; else on the plane through plane_point facing the view."""
    region, rv3d = view if view is not None else (context.region, context.region_data)
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, _n, _i, _ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), origin, direction)
    if hit:
        return Vector(loc)
    if plane_point is not None:
        from mathutils.geometry import intersect_line_plane
        n = rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))
        p = intersect_line_plane(origin, origin + direction, Vector(plane_point), n)
        if p is not None:
            return p
    return None


def _draw():
    a, b = _state["a"], _state["b"]
    if a is None or b is None:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    pa = view3d_utils.location_3d_to_region_2d(region, rv3d, a)
    pb = view3d_utils.location_3d_to_region_2d(region, rv3d, b)
    if pa is None or pb is None:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(2.0)
    shader.uniform_float("color", LINE)
    r = 4.0
    pts = [tuple(pa), tuple(pb)]
    for p in (pa, pb):
        pts += [(p.x - r, p.y - r), (p.x + r, p.y + r), (p.x - r, p.y + r), (p.x + r, p.y - r)]
    batch_for_shader(shader, 'LINES', {"pos": pts}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')
    from .units import mm_per_unit
    text = label(a, b, mm_per_unit(ctx.scene))
    m = (pa + pb) / 2
    blf.size(0, 13)
    blf.color(0, 1.0, 1.0, 1.0, 1.0)
    blf.position(0, m.x + 8, m.y + 8, 0)
    blf.draw(0, text)


def _redraw(context):
    for w in context.window_manager.windows:
        for ar in w.screen.areas:
            if ar.type == 'VIEW_3D':
                ar.tag_redraw()


def _start_drawing():
    if _state["handle"] is None:
        _state["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def _stop_drawing():
    if _state["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], 'WINDOW')
        _state["handle"] = None
    _state["a"] = _state["b"] = None


class SURFCORE_OT_dynamic_measurement(bpy.types.Operator):
    """Dynamic Measurement (Alias: Evaluate): press on the model and drag to measure a distance (X / Y / Z parts);
    Esc, Enter or right click ends"""
    bl_idname = "surfcore.dynamic_measurement"
    bl_label = "Dynamic Measurement"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        if not any(a.type == 'VIEW_3D' for a in context.window.screen.areas):
            self.report({'INFO'}, "Dynamic Measurement: needs a 3D view")
            return {'CANCELLED'}
        _start_drawing()
        _state["live"] = False
        context.workspace.status_text_set("Dynamic Measurement: press on the model and drag to measure "
                                          "(Esc / Enter / right click: done)")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _end(self, context):
        _stop_drawing()
        context.workspace.status_text_set(None)
        _redraw(context)

    def modal(self, context, event):
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._end(context)
            return {'FINISHED'}
        from .prompts import view_under_mouse
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and not (event.ctrl or event.alt):
            vm = view_under_mouse(context, event)  # not context.region: from the palette that is the sidebar
            if vm is None:
                return {'PASS_THROUGH'}
            p = point_at(context, vm[1], view=vm[0])
            if p is None:
                return {'RUNNING_MODAL'}
            _state["a"], _state["b"], _state["live"] = p, p.copy(), True
            self.view = vm[0]
            _redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'MOUSEMOVE' and _state["live"]:
            region = self.view[0]
            p = point_at(context, (event.mouse_x - region.x, event.mouse_y - region.y), _state["a"], self.view)
            if p is not None:
                _state["b"] = p
                from .units import mm_per_unit
                context.workspace.status_text_set("Dynamic Measurement: "
                                                  + label(_state["a"], p, mm_per_unit(context.scene)))
                _redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE' and _state["live"]:
            _state["live"] = False                   # the result stays until the next press
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def execute(self, context):
        self.report({'INFO'}, "Dynamic Measurement: drag on the model in a 3D view")
        return {'CANCELLED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_dynamic_measurement)


def unregister():
    _stop_drawing()
    bpy.utils.unregister_class(SURFCORE_OT_dynamic_measurement)
