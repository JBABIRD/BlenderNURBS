# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve (Alias Curves palette): drag to draw; the stroke becomes a smooth curve.

The stroke is drawn on the construction plane (the ground in perspective views, the view plane
through the origin in orthographic views), as the other curve tools. On release it is fitted with
a curve of the set degree (Alias: 3), as Alias 2027.1 does it (sketchfit.py; alias_check/SKETCH_2027.md): the tolerance counts in pixels of the
screen, so it thins a stroke by what the hand did, whatever the zoom; every three points left give a span, up to Maximum Spans (2).
Where that rule gives nothing (strokes nearly straight) the fit is Surfcore's own: least squares with uniform knots.
Pivot Position as Alias (default First CV). Alias' option defaults are from its option window.
"""
import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty, IntProperty
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from .curves import PIVOT_ITEMS, put_pivot
from .units import real_length_property

_stroke = {"pts": []}           # screen points of the stroke being drawn (for the overlay)
_handle = None
RECORDED_PIXEL = 2.4150943      # mm: the view the strokes of alias_check/sketch_2027.json were drawn in


def _sc():
    from . import sc
    return sc


def thin(P, tol):
    """Indices of the stroke's points Alias 2027.1 fits (alias_check/SKETCH_2027.md): one after the other, a point stays when the step
    after it leaves the direction of the step after the last one kept by more than the tolerance, measured square to that direction."""
    keep = [0]
    for i in range(1, len(P) - 1):
        d, r = P[keep[-1] + 1] - P[keep[-1]], P[i + 1] - P[i]
        r = r - d * (float(r @ d) / max(float(d @ d), 1e-300))
        if np.linalg.norm(r) > tol:
            keep.append(i)
    return keep + [len(P) - 1]


def span_points(P, tol):
    """How many points Alias 2027.1 counts for the number of spans: one after the other, a point stays when the next one lies more than
    2.5 times the tolerance beside the line of the first step after the last point kept (116 of 119 recorded fits)."""
    k, n = 0, 2
    for i in range(1, len(P) - 1):
        d, r = P[k + 1] - P[k], P[i + 1] - P[k]
        r = r - d * (float(r @ d) / max(float(d @ d), 1e-300))
        if np.linalg.norm(r) > 2.5 * tol:
            k, n = i, n + 1
    return n


def one_span(P, degree):
    """Alias' one-span fit: least squares of all CVs at chord-length parameters, then the end CVs put on the stroke's ends."""
    from .curvefit import Basis
    t = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    knots = [0.0] * (degree + 1) + [1.0] * (degree + 1)
    C = np.linalg.lstsq(Basis(degree, knots)(t / t[-1]), P, rcond=None)[0]
    C[0], C[-1] = P[0], P[-1]
    return degree, knots, [tuple(map(float, c)) for c in C], None


def fewest_spans(P, degree, tol, max_spans, check):
    """(curve, spans, deviation): least squares with the fewest uniform spans within tol, max_spans at most; None: too few points."""
    sc, best = _sc(), None
    for spans in range(1, max(max_spans, 1) + 1):
        if len(P) < degree + spans:
            break
        crv = sc.curve_fit([tuple(p) for p in P], degree, spans)
        best = (crv, spans, _off(crv, check))
        if best[2] <= tol:
            break
    return best


def _off(crv, points):
    sc = _sc()
    return max(float(np.linalg.norm(np.array(sc.curve_closest(crv, tuple(p))[1]) - p)) for p in points)


def fit_stroke(points, degree, tol, max_spans, pixel=RECORDED_PIXEL, screen=None, size=None):
    """(curve, spans, deviation), as Alias 2027.1 (sketchfit.py). pixel: the size of a screen pixel on the stroke in mm; Alias' tolerance counts
    in pixels. Where its rule leaves too few points: `_own_fit` (nearly straight strokes: Alias makes no curve of some of them, Surfcore does).
    screen, size: the stroke's points on the screen, whole pixels, and the size Alias takes for a pixel (perspective: sketchfit.perspective_size;
    not known: twice the pixel, near what it is in usual views; orthographic: pixel itself).
    Alias gives no curve with a tolerance half as large as the stroke; here from a third."""
    from . import sketchfit
    P = np.asarray(points, dtype=np.float64)
    keep = [0]                                    # drop repeated points (a pause while dragging)
    scale = max(float(np.ptp(P, axis=0).max()), 1e-12)
    for i in range(1, len(P)):
        if np.linalg.norm(P[i] - P[keep[-1]]) > 1e-6 * scale:
            keep.append(i)
    P, screen = P[keep], None if screen is None else np.asarray(screen, dtype=np.float64)[keep]
    if len(P) < 4:                                # as Alias 2027.1: no curve from a stroke of 2 or 3 points
        raise ValueError("the stroke is too short (at least 4 points)")
    u = tol * pixel
    tol = u / RECORDED_PIXEL
    if 3.0 * tol >= scale:
        raise ValueError("the tolerance is too large for a stroke of this size")
    check = P[np.linspace(0, len(P) - 1, min(len(P), 200)).astype(int)]
    mid = P.mean(axis=0)                          # (far from the origin the digits go into the shape)
    if screen is None:
        got = sketchfit.fit(P - mid, degree, u, max_spans)
    else:
        long, short = (float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum()) for q in (P, screen))
        got = sketchfit.fit(P - mid, degree, u * (size / pixel if size else 2.0), max_spans, screen, u * short / long)
    if got is not None and np.isfinite(got[1]).all():
        k, C = got[0].tolist(), got[1] + mid
        C[0], C[-1] = P[0], P[-1]
        crv = degree, [0.0] * degree + k + [1.0] * degree, [tuple(map(float, c)) for c in C], None
        off = _off(crv, check)
        if off < 0.5 * scale:
            return crv, len(k) - 1, off
    return _own_fit(P, degree, tol, max_spans, check)


def _own_fit(P, degree, tol, max_spans, check):
    """(curve, spans, deviation) of the strokes Alias' rule is not used for: one span as Alias from the thinned stroke, more by least squares with
    uniform knots. A stroke drawn in steps shorter than the tolerance loses nearly all its points when it is thinned: where fewer than a third
    stay and one span is farther off than the tolerance, the fewest spans within the tolerance count."""
    T = P[thin(P, tol)]
    best, spans = None, max(1, min(max_spans, span_points(P, tol) // 3, len(P) - degree))
    if len(T) >= 4 or spans > 1:
        crv = one_span(T, min(degree, len(T) - 1)) if spans == 1 else _sc().curve_fit([tuple(p) for p in P], degree, spans)
        best = (crv, spans, _off(crv, check))
    if best is None or spans == 1 and 3 * len(T) < len(P) and best[2] > tol:
        other = fewest_spans(P, degree, tol, max_spans, check)
        if other is not None and (best is None or other[2] < best[2]):
            best = other
    if best is None:                              # very few points, thinned: a curve through them
        crv = one_span(P, min(degree, len(P) - 1))
        best = (crv, 1, _off(crv, check))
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

    def _pixel(self, context):
        """The size of a screen pixel in mm where the stroke was drawn (its length there over its length on the screen)."""
        from .units import mm_per_unit
        long, short = (float(np.linalg.norm(np.diff(np.array(p, dtype=float), axis=0), axis=1).sum()) for p in (self.world, _stroke["pts"]))
        return long * mm_per_unit(context.scene) / short if short > 0.0 else RECORDED_PIXEL

    def _size(self, context):
        """The size of a pixel in mm as Alias takes it in a perspective view (sketchfit.perspective_size)."""
        from . import viewmath
        from .sketchfit import perspective_size
        from .units import mm_per_unit
        region, rv = context.region, context.region_data
        if viewmath.stretched(region) is not None:        # (Set Non Proportional View: not in Alias)
            return None
        if rv.view_perspective == 'CAMERA':               # (a camera has no point it looks at: the stroke's middle)
            middle = rv.view_matrix @ Vector(np.mean(self.world, axis=0))
            distance = abs(middle.z)
        else:
            distance = rv.view_distance
        return perspective_size(distance * mm_per_unit(context.scene), 2.0 / (rv.window_matrix[0][0] * region.width), region.width, region.height)

    def _make(self, context):
        s = context.scene.surfcore_sketch
        _stroke["last"] = list(self.world)            # kept for checks
        if len(self.world) < 2:
            self.report({'INFO'}, "New Sketch Curve: drag to draw")
            return {'CANCELLED'}
        from . import viewmath
        pixel, screen = self._pixel(context), _stroke["pts"]
        if context.region_data.is_perspective:
            size = self._size(context)
        elif viewmath.stretched(context.region) is None:
            size = pixel
        else:                                         # (each side of the view has its own scale: thinned in space)
            screen = size = None
        try:
            crv, spans, dev = fit_stroke(self.world, int(s.degree), s.tolerance, s.max_spans, pixel, screen, size)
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
                                    description="How much of the hand's unevenness goes (Alias: 3). Counts in pixels of the screen, as in Alias: "
                                                "zoomed in, the curve follows finer turns of the stroke")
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
