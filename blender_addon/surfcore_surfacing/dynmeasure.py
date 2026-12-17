# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate > Dynamic Measurement, after Alias 2027.1 (compared 2026-12-13, alias_check/DYNAMIC_MEASUREMENT_2027.md).

Alias' tool clip: "Quickly measures distances. It is especially useful on shaded models during design reviews."

As in Alias: a click puts a crosshair at the point (on the shaded geometry under the cursor, else on the plane
through the view's centre facing the view): thin lines across the view, graduated in the view's units (a power of
ten mm, at least 50 px apart; 100 mm at the zooms checked in Alias), "0" at the point. The next click makes a ruler
from the crosshair to that point (left button free, middle button horizontal, right button vertical on the screen):
ticks at the step (labelled) and half steps, the length ("142.84 mm") at its end. The next click starts a new
crosshair; the rulers stay until Clear (C) or the end of the tool (Esc / Enter), as Alias drops them when the tool
ends. Nothing is added to the scene (use the Distance locator to keep a measurement).
"""
import math

import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
from . import viewmath as view3d_utils
from mathutils import Vector

_state = {"cross": None, "rulers": [], "handle": None}
LINE = (1.0, 1.0, 1.0, 0.95)
CROSS = (0.75, 0.75, 0.75, 0.6)
MIN_STEP_PX = 50.0


def ruler_label(a, b, mm):
    """The ruler's length label of the points a, b (scene units): five significant digits as Alias 2027.1 (its
    rulers read 12.805, 29.485, 142.84, 292.04 mm)."""
    d = (Vector(b) - Vector(a)).length * mm
    places = max(0, 4 - int(math.floor(math.log10(d)))) if d > 0 else 2
    return f"{d:.{places}f} mm"


def label(a, b, mm):
    """'d mm  (dx, dy, dz)' of the points a, b in mm (status bar)."""
    d = (Vector(b) - Vector(a)) * mm
    return f"{d.length:.2f} mm   dx {d.x:.2f}  dy {d.y:.2f}  dz {d.z:.2f}"


def step_mm(px_per_mm):
    """The graduation: the smallest power of ten mm at least MIN_STEP_PX apart on the screen."""
    if px_per_mm <= 0:
        return 100.0
    return 10.0 ** math.ceil(math.log10(MIN_STEP_PX / px_per_mm) - 1e-9)


def constrained(first2d, mouse2d, button):
    """The second click's screen point: MIDDLE keeps the first point's height (horizontal), RIGHT its x (vertical)."""
    x, y = mouse2d
    if button == 'MIDDLEMOUSE':
        y = first2d[1]
    elif button == 'RIGHTMOUSE':
        x = first2d[0]
    return x, y


def point_at(context, mouse, plane_point=None, view=None):
    """The point on the shaded geometry under the mouse; else on the plane through plane_point (default the view's
    centre) facing the view."""
    region, rv3d = view if view is not None else (context.region, context.region_data)
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, _n, _i, _ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), origin, direction)
    if hit:
        return Vector(loc)
    from mathutils.geometry import intersect_line_plane
    n = rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))
    q = Vector(plane_point) if plane_point is not None else rv3d.view_location
    return intersect_line_plane(origin, origin + direction, q, n)


def _px_per_unit(region, rv3d, p):
    right = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
    a = view3d_utils.location_3d_to_region_2d(region, rv3d, p)
    b = view3d_utils.location_3d_to_region_2d(region, rv3d, p + right)
    return None if a is None or b is None else (b - a).length


def _draw():
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    from .units import mm_per_unit
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None or (_state["cross"] is None and not _state["rulers"]):
        return
    mm = mm_per_unit(ctx.scene)
    to2d = view3d_utils.location_3d_to_region_2d
    lines, faint, texts = [], [], []
    c = _state["cross"]
    if c is not None:
        pc = to2d(region, rv3d, c)
        ppu = _px_per_unit(region, rv3d, c)
        if pc is not None and ppu:
            faint += [(0, pc.y), (region.width, pc.y), (pc.x, 0), (pc.x, region.height)]
            r = 4.0
            lines += [(pc.x - r, pc.y - r), (pc.x + r, pc.y - r), (pc.x + r, pc.y - r), (pc.x + r, pc.y + r),
                      (pc.x + r, pc.y + r), (pc.x - r, pc.y + r), (pc.x - r, pc.y + r), (pc.x - r, pc.y - r)]
            st = step_mm(ppu / mm)
            gap = st / mm * ppu
            texts.append(((pc.x + 2, pc.y - 16), "0"))
            i = 1
            while pc.x + i * gap < region.width and i < 1000:
                x = pc.x + i * gap
                lines += [(x, pc.y - 6), (x, pc.y + 6)]
                texts.append(((x + 2, pc.y - 16), f"{i * st:g}"))
                i += 1
            for sgn in (-1, 1):
                i = 1
                while 0 < pc.y + sgn * i * gap < region.height and i < 1000:
                    y = pc.y + sgn * i * gap
                    lines += [(pc.x - 6, y), (pc.x + 6, y)]
                    i += 1
            i = 1
            while pc.x - i * gap > 0 and i < 1000:
                x = pc.x - i * gap
                lines += [(x, pc.y - 6), (x, pc.y + 6)]
                i += 1
    for a, b in _state["rulers"]:
        pa, pb = to2d(region, rv3d, a), to2d(region, rv3d, b)
        ppu = _px_per_unit(region, rv3d, a)
        if pa is None or pb is None or not ppu:
            continue
        lines += [tuple(pa), tuple(pb)]
        d = pb - pa
        if d.length > 1e-6:
            u = d.normalized()
            nrm = Vector((-u.y, u.x))
            length_mm = (Vector(b) - Vector(a)).length * mm
            st = step_mm(ppu / mm)
            n_half = int(length_mm / (st / 2) + 1e-9)
            for j in range(1, n_half + 1):
                q = pa + d * (j * st / 2 / length_mm)
                h = 8.0 if j % 2 == 0 else 4.0
                lines += [tuple(q), tuple(q + nrm * h)]
                if j % 2 == 0:
                    texts.append((tuple(q + nrm * 12), f"{j * st / 2:g}"))
        texts.append(((pb.x + 8, pb.y - 6), ruler_label(a, b, mm)))
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    if faint:
        shader.uniform_float("color", CROSS)
        batch_for_shader(shader, 'LINES', {"pos": faint}).draw(shader)
    if lines:
        gpu.state.line_width_set(1.5)
        shader.uniform_float("color", LINE)
        batch_for_shader(shader, 'LINES', {"pos": lines}).draw(shader)
        gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')
    blf.size(0, 13)
    blf.color(0, 1.0, 1.0, 1.0, 1.0)
    for (x, y), t in texts:
        blf.position(0, x, y, 0)
        blf.draw(0, t)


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
    _state["cross"] = None
    _state["rulers"] = []


PROMPT_CROSS = "Dynamic Measurement: click anywhere in a view to create a crosshair (C: clear, Esc / Enter: done)"
PROMPT_RULER = ("Dynamic Measurement: click again in the same view to create a ruler. LEFT: free, MIDDLE: "
                "horizontally constrained, RIGHT: vertically constrained")


class SURFCORE_OT_dynamic_measurement(bpy.types.Operator):
    """Dynamic Measurement (Alias: Evaluate): click for a crosshair, click again for a ruler (left free, middle
    horizontal, right vertical); C clears, Esc / Enter ends"""
    bl_idname = "surfcore.dynamic_measurement"
    bl_label = "Dynamic Measurement"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        if not any(a.type == 'VIEW_3D' for a in context.window.screen.areas):
            self.report({'INFO'}, "Dynamic Measurement: needs a 3D view")
            return {'CANCELLED'}
        _stop_drawing()
        _start_drawing()
        self.view = None
        self.press = {}
        context.workspace.status_text_set(PROMPT_CROSS)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _end(self, context):
        _stop_drawing()
        context.workspace.status_text_set(None)
        _redraw(context)

    def _click(self, context, event, button):
        from .prompts import view_under_mouse
        from .units import mm_per_unit
        vm = view_under_mouse(context, event)       # not context.region: from the palette that is the sidebar
        if vm is None:
            return False
        if _state["cross"] is None:
            if button != 'LEFTMOUSE':
                return False
            p = point_at(context, vm[1], view=vm[0])
            if p is None:
                return False
            _state["cross"], self.view = p, vm[0]
            context.workspace.status_text_set(PROMPT_RULER)
        else:
            if vm[0][0] != self.view[0]:
                return False                         # Alias: the same modelling window
            region, rv3d = self.view
            first = view3d_utils.location_3d_to_region_2d(region, rv3d, _state["cross"])
            mouse = constrained(first, vm[1], button) if first is not None else vm[1]
            p = point_at(context, mouse, _state["cross"], self.view)
            if p is None:
                return False
            a = _state["cross"]
            _state["rulers"].append((a, p))
            _state["cross"] = None
            context.workspace.status_text_set(PROMPT_CROSS + "   last: " + label(a, p, mm_per_unit(context.scene)))
        _redraw(context)
        return True

    def modal(self, context, event):
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._end(context)
            return {'FINISHED'}
        if event.type == 'C' and event.value == 'PRESS' and not (event.ctrl or event.alt or event.shift):
            _state["rulers"] = []
            _state["cross"] = None
            context.workspace.status_text_set(PROMPT_CROSS)
            _redraw(context)
            return {'RUNNING_MODAL'}
        buttons = ('LEFTMOUSE',) if _state["cross"] is None else ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')
        if event.type in buttons and not (event.ctrl or event.alt or event.shift):
            from .prompts import view_under_mouse
            if event.value == 'PRESS':
                if view_under_mouse(context, event) is None:
                    return {'PASS_THROUGH'}
                self.press[event.type] = (event.mouse_x, event.mouse_y)
                return {'RUNNING_MODAL'}
            if event.value == 'RELEASE' and event.type in self.press:
                x, y = self.press.pop(event.type)
                if abs(event.mouse_x - x) + abs(event.mouse_y - y) <= 6:
                    self._click(context, event, event.type)
                return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def execute(self, context):
        self.report({'INFO'}, "Dynamic Measurement: click in a 3D view")
        return {'CANCELLED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_dynamic_measurement)


def unregister():
    _stop_drawing()
    bpy.utils.unregister_class(SURFCORE_OT_dynamic_measurement)
