# SPDX-License-Identifier: GPL-3.0-or-later
"""New Curve on Surface (Alias Curves palette): click points on a surface; the curve runs through
them in the surface's parameter space, so it lies exactly on the surface.

    click a surface        the first point (the surface becomes the one to draw on)
    click again            the next points (on the same surface)
    middle / right click   the next point with the same U / the same V as the last one (Alias)
    Backspace              remove the last point
    Enter                  finish (the next click starts a new curve)

Alias' options: Curve Degree 3 (or 1), Knot Spacing Chord (or Uniform). The curve is interpolated
through the points in (u, v); it is stored like the other curves on surface (Project, Intersect):
a 3D curve fitted to it plus the exact (u, v) polyline (key sc_cos), so Trim can use it.
"""
import json

import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
import numpy as np
from bpy.props import EnumProperty
from . import viewmath as view3d_utils

BUILD_PROP = "surfcore_cos_curve"
UV_KEY = "sc_cos_input"          # the clicked (u, v) points


def _sc():
    from . import sc
    return sc


def surface_under_mouse(context, mouse, only=None):
    """(surface object, world point) under the mouse, or None (ray against the displayed surfaces)."""
    from . import is_surface
    region, rv3d = context.region, context.region_data
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    dg = context.evaluated_depsgraph_get()
    start = origin
    for _ in range(16):                      # skip hits on things that are not surfaces
        hit, loc, _n, _i, ob, _m = scene_ray_cast(context, dg, start, direction)
        if not hit:
            return None
        owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
        if is_surface(owner) and (only is None or owner.name == only):
            return owner, tuple(loc)
        start = loc + direction * 1e-6
    return None


def building(context):
    name = context.scene.get(BUILD_PROP, "")
    ob = bpy.data.objects.get(name) if name else None
    return ob if ob is not None and UV_KEY in ob and ob.name in context.scene.objects else None


def uv_curve(uvs, degree, spacing):
    """(u, v) curve through the clicked points (degree lowered when there are few points). Degree 3 as Alias 2027.1
    (alias_check/NEW_COS_2027.md): the points at the knots (cumulative chord lengths in (u, v), or 0, 1, 2 ...) with
    natural ends (second derivative zero at both ends); Alias' CVs to 5e-7."""
    sc = _sc()
    pts = [(float(u), float(v), 0.0) for u, v in uvs]
    d = max(1, min(degree, len(pts) - 1))
    if d == 1:
        return sc.curve_from_cvs(pts, 1, "chord" if spacing == "CHORD" else "uniform")
    if d != 3:
        return sc.curve_interpolate(pts, d, spacing.lower())
    return natural_cubic(pts, spacing)


def natural_cubic(pts, spacing):
    """Clamped cubic through `pts` at its knots, second derivative zero at both ends (n points: n + 2 CVs)."""
    sc = _sc()
    P = np.asarray(pts, dtype=np.float64)
    n = len(P)
    if spacing == "CHORD":
        t = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    else:
        t = np.arange(n, dtype=np.float64)
    knots = [float(t[0])] * 4 + [float(x) for x in t[1:-1]] + [float(t[-1])] * 4
    m = n + 2
    rows = np.zeros((m, m))
    for i in range(m):                    # basis function i: a curve with CV i = (1, 0, 0), the others 0
        cv = [(1.0 if j == i else 0.0, 0.0, 0.0) for j in range(m)]
        crv = (3, knots, cv, None)
        for k in range(n):
            rows[k, i] = sc.curve_eval(crv, float(t[k]), 0)[0][0]
        rows[n, i] = sc.curve_eval(crv, float(t[0]), 2)[2][0]
        rows[n + 1, i] = sc.curve_eval(crv, float(t[-1]), 2)[2][0]
    rhs = np.zeros((m, 3))
    rhs[:n] = P
    Q = np.linalg.solve(rows, rhs)
    return (3, knots, [tuple(map(float, q)) for q in Q], None)


def rebuild(context, ob):
    """3D curve and (u, v) polyline from the clicked points."""
    from .curveedit import replace_curve
    from .surfedit import COS_KEY, sworld
    sc = _sc()
    st = json.loads(ob[COS_KEY])
    surf = bpy.data.objects.get(st["surface"])
    flat = list(ob[UV_KEY])
    uvs = [tuple(flat[k:k + 2]) for k in range(0, len(flat), 2)]
    if len(uvs) < 2 or surf is None:
        return
    s = context.scene.surfcore_cos
    c = uv_curve(uvs, int(s.degree), s.knot_spacing)
    poly = sc.curve_polyline(c, 60)
    uv = [(float(p[0]), float(p[1])) for p in poly]
    pts, _n = sc.surface_eval(sworld(surf), uv)
    # the 3D curve: the fewest spans within the position tolerance (the uv polyline stays exact)
    tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    P = np.asarray(pts, dtype=np.float64)
    spans = max(1, len(set(c[1])) - 1)
    crv3 = None
    while True:
        crv3 = sc.curve_fit([tuple(p) for p in P], 3, spans)
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(crv3, tuple(p))[1]) - p)) for p in P)
        if dev <= tol or spans >= 128 or len(P) < 3 + 2 * spans:
            break
        spans *= 2
    replace_curve(ob, crv3)
    ob[COS_KEY] = json.dumps({"surface": surf.name, "uv": [list(p) for p in uv]})


def add_point(context, mouse, axis="FREE"):
    """Click: a new point on the surface (a new curve when none is being drawn). axis SAME_U / SAME_V (Alias: middle
    / right click): the new point keeps the last point's U / V. Returns a message."""
    from .curveedit import new_curve
    from .surfedit import COS_KEY, sworld
    ob = building(context)
    only = json.loads(ob[COS_KEY])["surface"] if ob is not None else None
    hit = surface_under_mouse(context, mouse, only)
    if hit is None:
        return "New Curve on Surface: click on a surface" if only is None else \
            f"New Curve on Surface: click on {only} (Enter starts a new curve)"
    surf, p = hit
    u, v, _d = _sc().surface_closest(sworld(surf), p)
    if ob is None:
        q = tuple(_sc().surface_eval(sworld(surf), [(u, v)])[0][0])
        ob = new_curve(context, "curve on surface", (1, [0.0, 0.0, 1.0, 1.0], [q, q], None), surf)
        ob[COS_KEY] = json.dumps({"surface": surf.name, "uv": [[u, v]]})
        ob[UV_KEY] = [u, v]
        context.scene[BUILD_PROP] = ob.name
        for o in context.selected_objects:
            o.select_set(False)
        return None
    flat = list(ob[UV_KEY])
    if axis == "SAME_U":
        u = flat[-2]
    elif axis == "SAME_V":
        v = flat[-1]
    ob[UV_KEY] = flat + [u, v]
    rebuild(context, ob)
    return None


def finish(context):
    ob = building(context)
    context.scene[BUILD_PROP] = ""
    if ob is None:
        return
    if len(ob[UV_KEY]) < 4:                  # one point only: no curve
        for ch in list(ob.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(ob)
        return
    del ob[UV_KEY]


class SURFCORE_OT_cos_point(bpy.types.Operator):
    """New Curve on Surface: click points on a surface"""
    bl_idname = "surfcore.cos_point"
    bl_label = "Curve on Surface Point"
    bl_options = {'REGISTER', 'UNDO'}
    axis: EnumProperty(items=[("FREE", "Free", "The clicked point"),
                              ("SAME_U", "Same U", "Alias' middle click: the last point's U"),
                              ("SAME_V", "Same V", "Alias' right click: the last point's V")],
                       default="FREE", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        msg = add_point(context, (event.mouse_region_x, event.mouse_region_y), self.axis)
        if msg:
            self.report({'WARNING'}, msg)
            return {'CANCELLED'}
        return {'FINISHED'}


class SURFCORE_OT_cos_key(bpy.types.Operator):
    """New Curve on Surface keys: remove the last point, or finish the curve"""
    bl_idname = "surfcore.cos_key"
    bl_label = "Curve on Surface Key"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[("BACK", "Remove last point", ""), ("NEXT", "Finish", "")], default="NEXT", options={'HIDDEN'})

    def execute(self, context):
        ob = building(context)
        if self.action == "NEXT":
            if ob is None:
                finish(context)
                return {'CANCELLED', 'PASS_THROUGH'}         # (Enter: Repeat Last Tool)
            finish(context)
            return {'FINISHED'}
        if ob is None:
            return {'CANCELLED'}
        flat = list(ob[UV_KEY])[:-2]
        if len(flat) < 2:
            finish(context)
            return {'FINISHED'}
        ob[UV_KEY] = flat
        if len(flat) >= 4:
            rebuild(context, ob)
        return {'FINISHED'}


class SurfcoreCosSettings(bpy.types.PropertyGroup):
    degree: EnumProperty(name="Curve Degree", items=[("1", "1", ""), ("3", "3", "")], default="3",
                         description="Alias: 3")
    knot_spacing: EnumProperty(name="Knot Spacing", items=[("CHORD", "Chord", ""), ("UNIFORM", "Uniform", "")],
                               default="CHORD", description="Alias: Chord")


class SURFCORE_TL_cos(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.cos_tool"
    bl_label = "New Curve on Surface"
    bl_description = ("Click points on a surface: the curve lies on it. Middle / right click: the same U / V as the "
                      "last point. Backspace: remove last. Enter: finish")
    bl_icon = "ops.curve.draw"
    bl_widget = None
    bl_keymap = (
        ("surfcore.cos_point", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("surfcore.cos_key", {"type": 'BACK_SPACE', "value": 'PRESS'}, {"properties": [("action", 'BACK')]}),
        ("surfcore.cos_key", {"type": 'RET', "value": 'PRESS'}, {"properties": [("action", 'NEXT')]}),
        ("surfcore.cos_key", {"type": 'NUMPAD_ENTER', "value": 'PRESS'}, {"properties": [("action", 'NEXT')]}),
        ("surfcore.cos_point", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, {"properties": [("axis", 'SAME_U')]}),
        ("surfcore.cos_point", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, {"properties": [("axis", 'SAME_V')]}),
    )

    def draw_settings(context, layout, tool):
        s = context.scene.surfcore_cos
        layout.prop(s, "degree")
        layout.prop(s, "knot_spacing")


def prompt(context):
    ob = building(context)
    if ob is None:
        return "New Curve on Surface: click a point on a surface"
    from .surfedit import COS_KEY
    n = len(ob[UV_KEY]) // 2
    return (f"New Curve on Surface ({json.loads(ob[COS_KEY])['surface']}): click point {n + 1}   "
            "Middle / right click: same U / V   Enter: finish   Backspace: remove last")


CLASSES = (SurfcoreCosSettings, SURFCORE_OT_cos_point, SURFCORE_OT_cos_key)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_cos = bpy.props.PointerProperty(type=SurfcoreCosSettings)
    bpy.utils.register_tool(SURFCORE_TL_cos, after={"surfcore.sketch_tool"}, separator=False, group=False)


def unregister():
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_cos)
    except (RuntimeError, ValueError):
        pass
    if hasattr(bpy.types.Scene, "surfcore_cos"):
        del bpy.types.Scene.surfcore_cos
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
