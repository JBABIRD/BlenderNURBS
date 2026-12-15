# SPDX-License-Identifier: GPL-3.0-or-later
"""Isoparm display and Object Edit > Patch Precision, after Alias 2027.

Alias draws a surface with its isoparametric curves: the span boundaries (knot lines) and, between them, as many more
as the surface's patch precision asks. Alias' tool clip for Patch Precision: "Increases or decreases the number of
descriptive isoparametric curves drawn on the picked surface."

Here: Show Isoparms (scene switch, palette Settings) draws the isoparms of every visible surface over the shaded
display. Each surface keeps its own precision in `sc_patch_precision`: Alias' "curves per patch", counting the two
span boundaries, so a span is cut into precision - 1 parts (1 and 2 draw the span boundaries only; 3 adds a mid-span
line; default 2, a new surface's precision in Alias 2027.1). Compared in Alias 2027.1 (2026-12-15, a 3 x 2-span
bicubic, shaded and wireframe): precision 2 and 1 showed only the span lines, 3 one more line in each span, 4 two;
shaded surfaces show them too: span lines solid (84, 84, 117), the lines between them dotted in that colour, the
surface edges dark blue (0, 4, 96), everything white while picked. Patch Precision sets it on the picked surfaces.
Alias' Control Panel buttons Isoparm Display U / V (both on) hide a surface's isoparms of constant u / v (its edges
stay): Isoparm Display here, keys `sc_isoparm_u` / `sc_isoparm_v`.
Trimmed surfaces show only the parts of the isoparms inside their trim.
"""
import json

import bpy
import numpy as np
from bpy.props import IntProperty

KEY = "sc_patch_precision"
KEY_DIR = {"U": "sc_isoparm_u", "V": "sc_isoparm_v"}     # Alias' Control Panel: Isoparm Display U / V
COLOR = (84 / 255, 84 / 255, 117 / 255, 1.0)       # Alias 2027.1: isoparms of an unpicked shaded surface
COLOR_EDGE = (0.0, 4 / 255, 96 / 255, 1.0)          # its edges
COLOR_PICKED = (1.0, 1.0, 1.0, 1.0)                 # picked: white
DASHES = 24                         # dash pairs per span along the dotted (mid-span) lines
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


def _parts(precision):
    """Alias' curves per patch count both span boundaries: a span is cut into precision - 1 parts (at least one)."""
    return max(1, int(precision) - 1)


def iso_values(knots, deg, precision, kinds=False):
    """The parameters of the drawn isoparms in one direction: the distinct knots of the domain, each span cut into
    precision - 1 parts (Alias' curves per patch). With kinds: (value, 'edge' / 'span' / 'mid') pairs."""
    ks = sorted(set(round(float(x), 12) for x in knots[deg:len(knots) - deg]))
    n = _parts(precision)
    out = []
    for a, b in zip(ks[:-1], ks[1:]):
        out += [(a + (b - a) * i / n, "mid" if i else ("edge" if a == ks[0] else "span")) for i in range(n)]
    out.append((ks[-1], "edge"))
    return out if kinds else [x for x, _k in out]


def _steps(knots, deg, per_span):
    """Evenly spaced parameters, per_span to each span."""
    ks = sorted(set(round(float(x), 12) for x in knots[deg:len(knots) - deg]))
    out = []
    for a, b in zip(ks[:-1], ks[1:]):
        out += [a + (b - a) * i / per_span for i in range(per_span)]
    out.append(ks[-1])
    return out


def _clip(lines, loops):
    """The parts of uv polylines inside the trim loops ((kind, line) pairs in, the same out)."""
    from .diagnose import inside
    out = []
    for kind, ln in lines:
        flags = inside(loops, np.array(ln, dtype=float))
        run = []
        for q, f in zip(ln, flags):
            if f:
                run.append(q)
            elif run:
                if len(run) > 1:
                    out.append((kind, run))
                run = []
        if len(run) > 1:
            out.append((kind, run))
    return out


def iso_uv_lines(S, loops=None, precision=2, per_span=8, kinds=False, show=(True, True)):
    """uv polylines of the isoparms (constant u, then constant v), split at the trim loops (inside parts only).
    With kinds: (kind, polyline) pairs, kind 'edge' / 'span' / 'mid' (Alias draws the mid-span lines dotted).
    show: (U, V), Alias' Isoparm Display: a direction switched off keeps only its edges."""
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    us, vs = iso_values(ku, du, precision, True), iso_values(kv, dv, precision, True)
    us = [(x, k) for x, k in us if show[0] or k == "edge"]
    vs = [(x, k) for x, k in vs if show[1] or k == "edge"]
    n = per_span * _parts(precision)
    fine_u, fine_v = _steps(ku, du, n), _steps(kv, dv, n)
    lines = [(k, [(u, v) for v in fine_v]) for u, k in us] + [(k, [(u, v) for u in fine_u]) for v, k in vs]
    if loops:
        lines = _clip(lines, loops)
    return lines if kinds else [ln for _k, ln in lines]


def shown(ob):
    """(U, V): Alias' Isoparm Display switches of a surface object (both on by default)."""
    return tuple(bool(ob.get(KEY_DIR[d], True)) for d in ("U", "V"))


def world_lines(ob, kinds=False):
    """World-space isoparm segments of a surface object (a flat list of segment end points; cached, invalidate()
    when it changes). With kinds: a dict 'edge' / 'span' / 'mid' -> segments; the mid-span lines dashed (every
    other piece of DASHES pairs per span), as Alias dots them."""
    key = (precision_of(ob), shown(ob), hash(ob.get("sc_trim", "")), hash(ob.get("sc_surface", "")))
    hit = _cache.get(ob.name)
    if not (hit and hit[0] == key):        # changed geometry clears the entry (invalidate, depsgraph handler)
        from .diagnose import face_of
        S, loops = face_of(ob)
        prec = precision_of(ob)
        per = 2 * DASHES // _parts(prec) if prec > 2 else 8
        out = {"edge": [], "span": [], "mid": []}
        sc = _sc()
        for kind, ln in iso_uv_lines(S, loops, prec, per_span=max(per, 2), kinds=True, show=shown(ob)):
            P = sc.surface_eval(S, [tuple(map(float, q)) for q in ln])[0]
            segs = list(zip(P[:-1], P[1:]))
            if kind == "mid":
                segs = segs[::2]
            for a, b in segs:
                out[kind] += [tuple(a), tuple(b)]
        hit = (key, out)
        _cache[ob.name] = hit
    if kinds:
        return hit[1]
    return hit[1]["edge"] + hit[1]["span"] + hit[1]["mid"]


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
    plain, edges, picked = [], [], []
    for ob in bpy.context.visible_objects:
        if not is_surface(ob):
            continue
        try:
            lines = world_lines(ob, kinds=True)
        except Exception as e:                 # never break drawing (malformed data): nothing drawn for it
            if ob.name not in _failed:
                _failed.add(ob.name)
                print(f"surfcore: isoparms of {ob.name!r}: {e!r}")
            continue
        if ob.select_get():
            picked += lines["edge"] + lines["span"] + lines["mid"]
        else:
            edges += lines["edge"]
            plain += lines["span"] + lines["mid"]
    if not plain and not picked and not edges:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('LESS_EQUAL')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    for coords, col, w in ((edges, COLOR_EDGE, 1.0), (plain, COLOR, 1.0), (picked, COLOR_PICKED, 1.5)):
        if coords:
            shader.uniform_float("lineWidth", w)
            shader.uniform_float("color", col)
            batch_for_shader(shader, 'LINES', {"pos": coords}).draw(shader)
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('NONE')


class SURFCORE_OT_patch_precision(bpy.types.Operator):
    """Patch Precision (Alias: Object Edit): the number of isoparametric curves drawn on each span of the picked
    surfaces, its two boundaries counted (1 and 2: the span boundaries only); turns Show Isoparms on"""
    bl_idname = "surfcore.patch_precision"
    bl_label = "Patch Precision"
    bl_options = {'REGISTER', 'UNDO'}
    precision: IntProperty(name="Curves Per Patch", default=2, min=1, max=32,
                           description="Alias' \"number of curves per patch\", the span's two boundaries counted: "
                                       "2 (Alias' default) draws the span boundaries only, 3 adds a mid-span line")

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


class SURFCORE_OT_isoparm_display(bpy.types.Operator):
    """Isoparm Display (Alias' Control Panel buttons U / V): show or hide the isoparms of constant u (or v) on the
    picked surfaces; their edges stay. Turns Show Isoparms on"""
    bl_idname = "surfcore.isoparm_display"
    bl_label = "Isoparm Display"
    bl_options = {'REGISTER', 'UNDO'}
    direction: bpy.props.EnumProperty(name="Direction", items=(("U", "U", "Isoparms of constant u"),
                                                                ("V", "V", "Isoparms of constant v")))

    def execute(self, context):
        from . import is_surface
        obs = [o for o in context.selected_objects if is_surface(o)]
        if not obs:
            self.report({'INFO'}, "Isoparm Display: pick surfaces")
            return {'CANCELLED'}
        key = KEY_DIR[self.direction]
        on = not bool(obs[0].get(key, True))
        for o in obs:
            o[key] = on
        invalidate([o.name for o in obs])
        context.scene.surfcore_isoparms = True
        _redraw(self, context)
        self.report({'INFO'}, f"Isoparm Display {self.direction} {'on' if on else 'off'} on {len(obs)} surface(s)")
        return {'FINISHED'}


def draw_display_row(layout, context):
    """The U / V buttons (Alias' Control Panel > Isoparm Display), pressed while the active surface shows them."""
    from . import is_surface
    ob = context.active_object
    row = layout.row(align=True)
    row.label(text="Isoparm Display")
    for d in ("U", "V"):
        on = bool(ob.get(KEY_DIR[d], True)) if ob is not None and is_surface(ob) else True
        row.operator("surfcore.isoparm_display", text=d, depress=on).direction = d


def _redraw(self, context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def register():
    bpy.utils.register_class(SURFCORE_OT_patch_precision)
    bpy.utils.register_class(SURFCORE_OT_isoparm_display)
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
    bpy.utils.unregister_class(SURFCORE_OT_isoparm_display)
    bpy.utils.unregister_class(SURFCORE_OT_patch_precision)
    _cache.clear()
