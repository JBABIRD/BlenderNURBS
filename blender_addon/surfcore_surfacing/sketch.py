# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve (Alias Curves palette): drag to draw; the stroke becomes a smooth curve.

The stroke is drawn on the construction plane (the ground in perspective views, the view plane
through the origin in orthographic views), as the other curve tools. On release it is fitted with
a curve of the set degree (Alias: 3) and the fewest uniform spans, up to Maximum Spans (Alias: 2),
that stays within the tolerance (Alias: 3 mm); if none does, Maximum Spans is used.
Pivot Position as Alias (default First CV). Alias' option defaults are from its option window. Alias 2027.1's own fit
(alias_check/SKETCH_2027.md) is an iteration that is not reproduced: on the test strokes it needs as many or more spans
and is farther from the stroke than this least-squares fit.
"""
import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty, IntProperty
from gpu_extras.batch import batch_for_shader

from .curves import PIVOT_ITEMS, put_pivot
from .units import real_length_property

_stroke = {"pts": []}           # screen points of the stroke being drawn (for the overlay)
_handle = None


def _sc():
    from . import sc
    return sc


def fit_stroke(points, degree, tol, max_spans):
    """(curve, spans, deviation): the fewest uniform spans within tol (max_spans at most)."""
    sc = _sc()
    P = np.asarray(points, dtype=np.float64)
    keep = [0]                                    # drop repeated points (a pause while dragging)
    scale = max(float(np.ptp(P, axis=0).max()), 1e-12)
    for i in range(1, len(P)):
        if np.linalg.norm(P[i] - P[keep[-1]]) > 1e-6 * scale:
            keep.append(i)
    P = P[keep]
    if len(P) < 2:
        raise ValueError("the stroke is too short")
    if len(P) == 2 or float(np.linalg.norm(P[-1] - P[0])) < 1e-9 * scale and len(P) < 4:
        return (1, [0.0, 0.0, 1.0, 1.0], [tuple(P[0]), tuple(P[-1])], None), 1, 0.0
    check = P[np.linspace(0, len(P) - 1, min(len(P), 200)).astype(int)]
    best = None
    for spans in range(1, max(max_spans, 1) + 1):
        if len(P) < degree + spans:
            break
        crv = sc.curve_fit([tuple(p) for p in P], degree, spans)
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(crv, tuple(p))[1]) - p)) for p in check)
        best = (crv, spans, dev)
        if dev <= tol:
            break
    if best is None:                              # very few points: a curve through them
        d = min(degree, len(P) - 1)
        return sc.curve_from_cvs([tuple(p) for p in P], d, "uniform"), 1, 0.0
    return best


class SURFCORE_OT_sketch_curve(bpy.types.Operator):
    """New Sketch Curve: drag to draw a curve (fitted to the stroke on release)"""
    bl_idname = "surfcore.sketch_curve"
    bl_label = "New Sketch Curve"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        self.world = []
        _stroke["pts"] = []
        self._add(context, event)
        context.window_manager.modal_handler_add(self)
        context.area.header_text_set("New Sketch Curve: drag to draw, release to finish   Esc: cancel")
        return {'RUNNING_MODAL'}

    def _add(self, context, event):
        from .curves import construction_point
        m = (event.mouse_region_x, event.mouse_region_y)
        if _stroke["pts"] and (abs(m[0] - _stroke["pts"][-1][0]) + abs(m[1] - _stroke["pts"][-1][1])) < 2:
            return
        _stroke["pts"].append(m)
        p = construction_point(context.region, context.region_data, m)
        self.world.append((float(p[0]), float(p[1]), float(p[2])))
        context.area.tag_redraw()

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            self._add(context, event)
            return {'RUNNING_MODAL'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            return self._end(context, {'CANCELLED'})
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self._add(context, event)
            return self._end(context, self._make(context))
        return {'RUNNING_MODAL'}

    def _end(self, context, result):
        _stroke["pts"] = []
        context.area.header_text_set(None)
        context.area.tag_redraw()
        return result

    def _make(self, context):
        s = context.scene.surfcore_sketch
        _stroke["last"] = list(self.world)            # kept for checks
        if len(self.world) < 2:
            self.report({'INFO'}, "New Sketch Curve: drag to draw")
            return {'CANCELLED'}
        try:
            crv, spans, dev = fit_stroke(self.world, int(s.degree), s.tolerance, s.max_spans)
        except ValueError as e:
            self.report({'WARNING'}, f"New Sketch Curve: {e}")
            return {'CANCELLED'}
        from .curveedit import _select, new_curve
        ob = new_curve(context, "curve", crv)
        put_pivot(ob, s.pivot)
        _select(context, [ob])
        from .units import mm_per_unit
        self.report({'INFO'}, f"New Sketch Curve: degree {crv[0]}, {spans} span(s), "
                              f"deviation {dev * mm_per_unit(context.scene):.3f} mm")
        return {'FINISHED'}


class SurfcoreSketchSettings(bpy.types.PropertyGroup):
    degree: EnumProperty(name="Curve Degree", items=[("1", "1", ""), ("2", "2", ""), ("3", "3", ""), ("5", "5", ""),
                                                     ("7", "7", "")], default="3")
    tolerance: real_length_property("tolerance_m", 0.003, name="Tolerance", min=1e-7,
                                    description="Largest distance of the curve from the stroke (Alias: 3 mm)")
    max_spans: IntProperty(name="Maximum Spans", default=2, min=1, max=100,
                           description="Most spans the fitted curve may have (Alias: 2)")
    pivot: EnumProperty(name="Pivot Position", items=PIVOT_ITEMS, default="FIRST",
                        description="Where the new curve's pivot goes (Alias: First CV)")


class SURFCORE_TL_sketch(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.sketch_tool"
    bl_label = "New Sketch Curve"
    bl_description = "Drag to draw a curve; on release it is fitted (degree, tolerance and maximum spans below)"
    bl_icon = "ops.gpencil.draw"
    bl_widget = None
    bl_keymap = (
        ("surfcore.sketch_curve", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None),
    )

    def draw_settings(context, layout, tool):
        s = context.scene.surfcore_sketch
        layout.prop(s, "degree")
        layout.prop(s, "tolerance")
        layout.prop(s, "max_spans")
        layout.prop(s, "pivot")


def draw_stroke():
    pts = _stroke["pts"]
    if len(pts) < 2:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(2.0)
    shader.uniform_float("color", (1.0, 0.85, 0.3, 0.9))
    batch_for_shader(shader, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in pts]}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


def register():
    bpy.utils.register_class(SurfcoreSketchSettings)
    bpy.types.Scene.surfcore_sketch = bpy.props.PointerProperty(type=SurfcoreSketchSettings)
    bpy.utils.register_class(SURFCORE_OT_sketch_curve)
    bpy.utils.register_tool(SURFCORE_TL_sketch, after={"surfcore.ep_curve_tool"}, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_stroke, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_sketch)
    except (RuntimeError, ValueError):
        pass
    bpy.utils.unregister_class(SURFCORE_OT_sketch_curve)
    if hasattr(bpy.types.Scene, "surfcore_sketch"):
        del bpy.types.Scene.surfcore_sketch
    bpy.utils.unregister_class(SurfcoreSketchSettings)
