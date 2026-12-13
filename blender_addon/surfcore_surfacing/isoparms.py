# SPDX-License-Identifier: GPL-3.0-or-later
"""Isoparm display and Object Edit > Patch Precision, after Alias 2027.

Alias draws a surface with its isoparametric curves: the span boundaries (knot lines) and, between them, as many more
as the surface's patch precision asks. Alias' tool clip for Patch Precision: "Increases or decreases the number of
descriptive isoparametric curves drawn on the picked surface."

Here: Show Isoparms (scene switch, palette Settings) draws the isoparms of every visible surface over the shaded
display (picked surfaces brighter). Each surface keeps its own precision in `sc_patch_precision` (isoparms per span:
1 draws the span boundaries only; default 2, as Alias 2027.1: a new surface shows a mid-span line, and the
prompt "Enter number of curves per patch" with 4 gave 4 lines per span). Patch Precision sets it on the picked
surfaces. Trimmed surfaces show
only the parts of the isoparms inside their trim.
"""
import json

import bpy
import numpy as np
from bpy.props import IntProperty

KEY = "sc_patch_precision"
COLOR = (0.55, 0.6, 0.65, 0.85)
COLOR_PICKED = (1.0, 0.85, 0.35, 0.95)
_cache = {}
_failed = set()                     # reported once
_handle = [None]


def _sc():
    import sys
    return sys.modules[__package__].sc


DEFAULT = 2                         # Alias 2027.1's precision of a new surface (AlSurfaceNode.patch_precision)


def precision_of(ob):
    try:
        return max(1, int(ob.get(KEY, DEFAULT)))
    except (TypeError, ValueError):
        return DEFAULT


def iso_values(knots, deg, precision):
    """The parameters of the isoparms in one direction: the distinct knots of the domain, each span cut into
    `precision` parts."""
    ks = sorted(set(round(float(x), 12) for x in knots[deg:len(knots) - deg]))
    out = []
    for a, b in zip(ks[:-1], ks[1:]):
        out += [a + (b - a) * i / precision for i in range(precision)]
    out.append(ks[-1])
    return out


def iso_uv_lines(S, loops=None, precision=1, per_span=8):
    """uv polylines of the isoparms (constant u, then constant v), split at the trim loops (inside parts only)."""
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    us, vs = iso_values(ku, du, precision), iso_values(kv, dv, precision)
    fine_u = iso_values(ku, du, per_span * precision)
    fine_v = iso_values(kv, dv, per_span * precision)
    lines = [[(u, v) for v in fine_v] for u in us] + [[(u, v) for u in fine_u] for v in vs]
    if not loops:
        return lines
    from .diagnose import inside
    out = []
    for ln in lines:
        flags = inside(loops, np.array(ln, dtype=float))
        run = []
        for q, f in zip(ln, flags):
            if f:
                run.append(q)
            elif run:
                if len(run) > 1:
                    out.append(run)
                run = []
        if len(run) > 1:
            out.append(run)
    return out


def world_lines(ob):
    """World-space isoparm polylines of a surface object (cached; invalidate() when it changes)."""
    key = (precision_of(ob), hash(ob.get("sc_trim", "")), hash(ob.get("sc_surface", "")))
    hit = _cache.get(ob.name)
    if hit and hit[0] == key:              # changed geometry clears the entry (invalidate, depsgraph handler)
        return hit[1]
    from .diagnose import face_of
    S, loops = face_of(ob)
    lines = iso_uv_lines(S, loops, precision_of(ob))
    coords = []
    sc = _sc()
    for ln in lines:
        P = sc.surface_eval(S, [tuple(map(float, q)) for q in ln])[0]
        for a, b in zip(P[:-1], P[1:]):
            coords += [tuple(a), tuple(b)]
    _cache[ob.name] = (key, coords)
    return coords


def invalidate(names=None):
    if names is None:
        _cache.clear()
    else:
        for n in names:
            _cache.pop(n, None)


def _draw():
    scene = bpy.context.scene
    if not getattr(scene, "surfcore_isoparms", False):
        return
    from . import is_surface
    plain, picked = [], []
    for ob in bpy.context.visible_objects:
        if not is_surface(ob):
            continue
        try:
            lines = world_lines(ob)
        except Exception as e:                 # never break drawing (malformed data): nothing drawn for it
            if ob.name not in _failed:
                _failed.add(ob.name)
                print(f"surfcore: isoparms of {ob.name!r}: {e!r}")
            lines = []
        (picked if ob.select_get() else plain).extend(lines)
    if not plain and not picked:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('LESS_EQUAL')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    for coords, col, w in ((plain, COLOR, 1.0), (picked, COLOR_PICKED, 1.5)):
        if coords:
            shader.uniform_float("lineWidth", w)
            shader.uniform_float("color", col)
            batch_for_shader(shader, 'LINES', {"pos": coords}).draw(shader)
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('NONE')


class SURFCORE_OT_patch_precision(bpy.types.Operator):
    """Patch Precision (Alias: Object Edit): the number of isoparametric curves drawn on the picked surfaces
    (per span; 1 draws the span boundaries); turns Show Isoparms on"""
    bl_idname = "surfcore.patch_precision"
    bl_label = "Patch Precision"
    bl_options = {'REGISTER', 'UNDO'}
    precision: IntProperty(name="Curves Per Patch", default=2, min=1, max=32,
                           description="Alias' \"number of curves per patch\": 1 draws the span boundaries only, "
                                       "2 (Alias' default) adds a mid-span line")

    def invoke(self, context, event):
        from . import is_surface
        obs = [o for o in context.selected_objects if is_surface(o)]
        if obs and not self.properties.is_property_set("precision"):
            self.precision = precision_of(obs[0])
        return self.execute(context)

    def execute(self, context):
        from . import is_surface
        obs = [o for o in context.selected_objects if is_surface(o)]
        if not obs:
            self.report({'INFO'}, "Patch Precision: pick surfaces")
            return {'CANCELLED'}
        for o in obs:
            o[KEY] = self.precision
        invalidate([o.name for o in obs])
        context.scene.surfcore_isoparms = True
        self.report({'INFO'}, f"Patch Precision {self.precision} on {len(obs)} surface(s)")
        return {'FINISHED'}


def _redraw(self, context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def register():
    bpy.utils.register_class(SURFCORE_OT_patch_precision)
    bpy.types.Scene.surfcore_isoparms = bpy.props.BoolProperty(
        name="Show Isoparms", default=False, update=_redraw,
        description="Draw the surfaces' isoparametric curves (span boundaries, more with Patch Precision), as Alias")
    _handle[0] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')


def unregister():
    if _handle[0] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle[0], 'WINDOW')
        _handle[0] = None
    if hasattr(bpy.types.Scene, "surfcore_isoparms"):
        del bpy.types.Scene.surfcore_isoparms
    bpy.utils.unregister_class(SURFCORE_OT_patch_precision)
    _cache.clear()
