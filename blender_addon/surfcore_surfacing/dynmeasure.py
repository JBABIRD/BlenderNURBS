# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate > Dynamic Measurement, after Alias 2027.1 (compared 2026-12-13 and -17, alias_check/DYNAMIC_MEASUREMENT_2027.md).

Alias' tool clip: "Quickly measures distances. It is especially useful on shaded models during design reviews."

As in Alias: a click puts a crosshair at the point: thin lines across the view, graduated in mm (ticks at the smallest
power of ten at least 29 px apart, a label on each, on every second one where they are nearer than 130 px), "0" at
the point. The next click makes a ruler from the crosshair to that point (left button free, middle button horizontal,
right button vertical on the screen): labels, a tick at them and halfway, the length ("142.84 mm") at its end. The next
click starts a new crosshair; the rulers stay until Clear (C) or the end of the tool (Esc / Enter), as Alias drops them
when the tool ends. Nothing is added to the scene (use the Distance locator to keep a measurement).

The ruler measures the picture, not the model: in a perspective view on the plane 100 mm in front of the eye, whatever
lies under the cursor, so the length depends on the pixels and the angle of view only, and crosshair and ruler stay at
their pixels when the view is turned (Alias: measured for the crosshair). In an orthographic view the length is the one
across the view (concluded for geometry at different depths).

On Geometry (scene setting `surfcore_measure_geometry`, G while the tool runs; Surfcore's own, off as Alias): the points lie on the
shaded geometry under the cursor, the length is the straight distance between them in space, and crosshair and ruler stay there
when the view is turned.
"""
import math

import bpy
from . import viewmath as view3d_utils
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
from mathutils import Vector

_state = {"cross": None, "rulers": [], "handle": None}
LINE = (1.0, 1.0, 1.0, 0.95)
CROSS = (0.75, 0.75, 0.75, 0.6)
MIN_TICK_PX = 29.0               # Alias: 28.4 px are too near, 29.5 are taken
EVERY_LABEL_PX = 130.0           # (between 119 and 140)
PLANE_MM = 100.0                 # perspective: the measured plane's distance from the eye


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
    """The graduation's ticks: the smallest power of ten mm at least MIN_TICK_PX apart on the screen."""
    if px_per_mm <= 0:
        return 100.0
    return 10.0 ** math.ceil(math.log10(MIN_TICK_PX / px_per_mm) - 1e-9)


def label_mm(px_per_mm):
    """The step of the labels: every tick, or every second one where the ticks are near each other."""
    st = step_mm(px_per_mm)
    return st if st * px_per_mm >= EVERY_LABEL_PX else 2.0 * st


def constrained(first2d, mouse2d, button):
    """The second click's screen point: MIDDLE keeps the first point's height (horizontal), RIGHT its x (vertical)."""
    x, y = mouse2d
    if button == 'MIDDLEMOUSE':
        y = first2d[1]
    elif button == 'RIGHTMOUSE':
        x = first2d[0]
    return x, y


def point_at(mouse, view, mm):
    """The measured point under the mouse: perspective: on the plane PLANE_MM in front of the eye; orthographic: on the view plane
    through the view's centre."""
    region, rv3d = view
    if not rv3d.is_perspective:
        return Vector(view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, rv3d.view_location))
    way = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    ahead = -rv3d.view_matrix.inverted().to_3x3().col[2].normalized()
    return view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse) + way * (PLANE_MM / mm / way.dot(ahead))


def px_per_mm(view, mm, at=None):
    """Pixels for one mm on the measured plane (at: on the view plane through this point)."""
    x, y = view[0].width / 2, view[0].height / 2
    a, b = (point_at(q, view, mm) if at is None else view3d_utils.region_2d_to_location_3d(*view, q, at)
            for q in ((x - 50.0, y), (x + 50.0, y)))
    d = (b - a).length
    return 100.0 / (d * mm) if d > 0.0 else 0.0


def on_geometry(context, mouse, view, at=None):
    """The point of the shaded geometry under the mouse, else of the view plane through `at` (None: the view's centre)."""
    region, rv3d = view
    start = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    way = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, *_ = scene_ray_cast(context, context.evaluated_depsgraph_get(), start, way)
    if hit:
        return Vector(loc)
    return Vector(view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, rv3d.view_location if at is None else at))


def marked(mouse, view, mm, context=None):
    """What is kept of a click: in perspective its pixel (and the view it belongs to), else its point; with a context
    its point on the geometry."""
    if context is not None:
        return {"p": on_geometry(context, mouse, view), "geometry": True}
    return {"px": tuple(mouse), "view": view[0].as_pointer()} if view[1].is_perspective else {"p": point_at(mouse, view, mm)}


def pixel_of(mark, view):
    """Where a click kept by `marked` is on the screen; None: not in this view."""
    if "px" in mark:
        return Vector(mark["px"]) if mark["view"] == view[0].as_pointer() else None
    return view3d_utils.location_3d_to_region_2d(view[0], view[1], mark["p"])


def ruler(first, mouse, view, mm, context=None):
    """The ruler from a pixel, or a click kept by `marked`, to a pixel of a view: its ends as `marked` and the points
    measured; with a context between points on the geometry (a crosshair from before that setting: at its pixel)."""
    first = first if isinstance(first, dict) else marked(first, view, mm, context)
    if context is not None:
        a = first["p"] if "geometry" in first else on_geometry(context, tuple(pixel_of(first, view)), view)
        b = on_geometry(context, mouse, view, a)
        return {"ends": [{"p": p, "geometry": True} for p in (a, b)], "points": (a, b)}
    ends = [tuple(pixel_of(first, view)), mouse]
    return {"ends": [marked(q, view, mm) for q in ends], "points": tuple(point_at(q, view, mm) for q in ends)}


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
    view = (region, rv3d)
    lines, faint, texts = [], [], []
    c = _state["cross"]
    pc, scale = None if c is None else pixel_of(c, view), 0.0 if c is None else px_per_mm(view, mm, c.get("p"))
    if pc is not None and scale:
        faint += [(0, pc.y), (region.width, pc.y), (pc.x, 0), (pc.x, region.height)]
        r = 4.0
        lines += [(pc.x - r, pc.y - r), (pc.x + r, pc.y - r), (pc.x + r, pc.y - r), (pc.x + r, pc.y + r),
                  (pc.x + r, pc.y + r), (pc.x - r, pc.y + r), (pc.x - r, pc.y + r), (pc.x - r, pc.y - r)]
        st = step_mm(scale)
        gap, every = st * scale, int(round(label_mm(scale) / st))
        texts.append(((pc.x + 2, pc.y - 16), "0"))
        for sgn in (-1, 1):
            i = 1
            while 0 < pc.x + sgn * i * gap < region.width and i < 1000:
                x = pc.x + sgn * i * gap
                lines += [(x, pc.y - 6), (x, pc.y + 6)]
                if sgn > 0 and i % every == 0:
                    texts.append(((x + 2, pc.y - 16), f"{i * st:g}"))
                i += 1
            i = 1
            while 0 < pc.y + sgn * i * gap < region.height and i < 1000:
                y = pc.y + sgn * i * gap
                lines += [(pc.x - 6, y), (pc.x + 6, y)]
                i += 1
    for q in _state["rulers"]:
        ends = q["ends"]
        pa, pb = (pixel_of(e, view) for e in ends)
        if pa is None or pb is None:
            continue
        a, b = q["points"]
        lines += [tuple(pa), tuple(pb)]
        d = pb - pa
        length_mm = (b - a).length * mm
        if d.length > 1e-6 and length_mm > 0.0:
            u = d.normalized()
            nrm = Vector((-u.y, u.x))
            st = label_mm(d.length / length_mm)          # (as the view shows it now)
            for j in range(1, min(int(length_mm / (st / 2) + 1e-9), 2000) + 1):
                part = j * st / 2 / length_mm
                p = pa + d * part
                if "p" in ends[0]:                       # (seen in perspective: nearer ticks farther apart)
                    p = view3d_utils.location_3d_to_region_2d(region, rv3d, a + (b - a) * part) or p
                h = 8.0 if j % 2 == 0 else 4.0
                lines += [tuple(p), tuple(p + nrm * h)]
                if j % 2 == 0:
                    texts.append((tuple(p + nrm * 12), f"{j * st / 2:g}"))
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


def _redraw(context, every=False):
    """The 3D views drawn again; every: all areas, also the options window."""
    for w in context.window_manager.windows:
        for ar in w.screen.areas:
            if every or ar.type == 'VIEW_3D':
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


def geometry_context(context):
    """The context to measure on the geometry with; None: Alias' way."""
    return context if context.scene.surfcore_measure_geometry else None


def _prompt(context, last=""):
    on = context.scene.surfcore_measure_geometry
    context.workspace.status_text_set((PROMPT_CROSS if _state["cross"] is None else PROMPT_RULER)
                                      + f"   G: On Geometry ({'on' if on else 'off'})" + last)


def draw_control(layout, context):
    """The tool's setting, at the top of the Surfacing sidebar (or in the Tool Options window) while it runs. True when drawn."""
    if _state["handle"] is None:
        return False
    L = layout.box()
    L.label(text="Dynamic Measurement", icon='SETTINGS')
    L.prop(context.scene, "surfcore_measure_geometry")
    return True


class SURFCORE_OT_dynamic_measurement(bpy.types.Operator):
    """Dynamic Measurement (Alias: Evaluate): click for a crosshair, click again for a ruler (left free, middle
    horizontal, right vertical); G switches On Geometry, C clears, Esc / Enter ends"""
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
        _prompt(context)
        _redraw(context)                             # the sidebar shows the setting
        from .prompts import running
        running(self, self._end)                     # another tool chosen: the rulers go as with Esc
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
            _state["cross"], self.view = marked(vm[1], vm[0], mm_per_unit(context.scene), geometry_context(context)), vm[0]
            _prompt(context)
        else:
            if vm[0][0] != self.view[0]:
                return False                         # Alias: the same modelling window
            mm = mm_per_unit(context.scene)
            first = pixel_of(_state["cross"], self.view)
            if first is None:                        # turned out of sight
                return False
            q = ruler(_state["cross"], constrained(first, vm[1], button), self.view, mm, geometry_context(context))
            _state["rulers"].append(q)
            _state["cross"] = None
            _prompt(context, "   last: " + label(*q["points"], mm))
        _redraw(context)
        return True

    def modal(self, context, event):
        from .prompts import stopped
        if stopped(self):                            # another tool was chosen
            return {'CANCELLED'}
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._end(context)
            return {'FINISHED'}
        if event.type == 'C' and event.value == 'PRESS' and not (event.ctrl or event.alt or event.shift or event.oskey):
            _state["rulers"] = []
            _state["cross"] = None
            _prompt(context)
            _redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'G' and event.value == 'PRESS' and not (event.ctrl or event.alt or event.shift or event.oskey):
            context.scene.surfcore_measure_geometry = not context.scene.surfcore_measure_geometry
            _prompt(context)
            _redraw(context, every=True)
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
    bpy.types.Scene.surfcore_measure_geometry = bpy.props.BoolProperty(
        name="On Geometry", default=False, options=set(),
        description="Off (as Alias): the ruler measures the picture, in perspective on the plane 100 mm in front of the eye, whatever "
                    "lies under the cursor. On: the straight distance in space between the points of the shaded geometry under the "
                    "cursor (beside it: on the plane facing the view through the crosshair). Key while the tool runs: G")
    bpy.utils.register_class(SURFCORE_OT_dynamic_measurement)


def unregister():
    _stop_drawing()
    bpy.utils.unregister_class(SURFCORE_OT_dynamic_measurement)
    del bpy.types.Scene.surfcore_measure_geometry
