# SPDX-License-Identifier: GPL-3.0-or-later
"""The manipulator of Construction > Plane, after Alias 2027.1 (compared 2026-12-16, alias_check/CONSTRUCTION_2027.md).

Once a plane is made the Plane tool waits in "Modify plane or move point": X red, Y green, the normal Z blue, all at a
fixed size on screen. Per axis, from the centre outwards:
- the small icon (X and Y only): a click makes that axis the normal (the axes change places in a circle, no mirroring);
- the circle: drag to turn the plane about the axis, 0.25 degree per pixel (the larger of the horizontal and the
  vertical movement counts; right and up turn positively);
- the square (X and Y only): drag to stretch the plane along the axis, both sides by the distance dragged;
- the arrow: drag to move the plane along the axis.
The centre or an edge of the plane moves it as Move does: perspective views left button X, middle Y, right Z (world);
orthographic views left free, middle horizontal, right vertical (the centre takes the Alt / Ctrl snaps); a typed
position (Tab) moves the centre there. Ctrl+Alt on a curve binds the centre to it (2026-12-17, alias_check/SNAP_2027.md): the plane
follows the curve, drags without keys slide the centre along it, Ctrl takes the curve's nearer end, Alt or a typed position frees it.
A click elsewhere does nothing. Next Plane (or Enter) ends this plane, Set
Construction Plane makes it the construction plane.
"""
import json
import math

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector

MODIFY = "sc_plane_modify"             # scene key: the plane being modified (a scene key, so undo takes it along)
ON_CURVE = "sc_on_curve"               # object key: JSON {"curve": name, "t": share of its range, "at": the centre as put there}
TOOL = "surfcore.cons_plane_tool"
ICON_PX, CIRCLE_PX, SQUARE_PX, ARROW_PX = 38.0, 84.0, 112.0, 146.0      # from the centre, as Alias
DEG_PER_PX = 0.25
HIDE_PX = 12.0                         # an axis seen end-on: its handles would lie on the centre
COLORS = ((0.85, 0.05, 0.05, 1.0), (0.05, 0.6, 0.05, 1.0), (0.1, 0.15, 1.0, 1.0))
LINE_RGBA = (0.85, 0.68, 0.58, 1.0)      # Alias: dark brown on its light grey background

DARK = (0.08, 0.06, 0.05, 1.0)           # the tangent and normal of the curve the centre lies on
TICK_PX = 22.0

_draw = {"handler": None}
_curve_of = {}                         # session uid of a bound plane -> of its curve (None: not in the file): another curve that gets
#                                        the name of a deleted one is not followed


def modified(context):
    """The plane in the modify state, or None."""
    ob = bpy.data.objects.get(context.scene.get(MODIFY) or "")
    if ob is None or ob.get("sc_construction") != "PLANE" or ob.name not in context.view_layer.objects:
        return None
    return ob


def begin(context, ob):
    context.scene[MODIFY] = ob.name


def finish(scene):
    if MODIFY in scene:
        del scene[MODIFY]


# --------------------------------------------------------------------------- the centre on a curve

def _curve(name):
    from .curves import is_sc_curve
    ob = bpy.data.objects.get(name or "")
    return ob if ob is not None and is_sc_curve(ob) else None


def _raw(ob):
    try:
        d = json.loads(ob.get(ON_CURVE) or "{}")
        return d if {"curve", "t", "at"} <= set(d) else None
    except (ValueError, TypeError):
        return None


def _near(a, b):
    return (Vector(a) - Vector(b)).length <= 1e-5 * max(1.0, *map(abs, a))


def _owner(ob, d):
    """The curve a plane is bound to; None: deleted, or another one has its name now."""
    c = _curve(d["curve"])
    if c is None or _curve_of.setdefault(ob.session_uid, c.session_uid) != c.session_uid:
        return None
    return c


def on_curve(ob):
    """{"curve", "t", "at"} of a plane whose centre lies on a curve, or None (also when it was moved away by hand or the curve is gone)."""
    d = _raw(ob) if ON_CURVE in ob else None
    if d is None or _owner(ob, d) is None or not _near(ob.matrix_world.translation, d["at"]):
        return None
    return d


def unbind(ob):
    if ON_CURVE in ob:
        del ob[ON_CURVE]
    _curve_of.pop(ob.session_uid, None)


def _eval(d, order=0):
    """Place (and derivatives) of the curve at a binding's share of its range."""
    from . import sc
    from .curves import curve_tuple
    crv = curve_tuple(_curve(d["curve"]), world=True)
    a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
    return [Vector(v) for v in sc.curve_eval(crv, a + (b - a) * min(1.0, max(0.0, d["t"])), order)]


def _put(ob, d):
    ob.matrix_world.translation = _eval(d)[0]
    d["at"] = list(ob.matrix_world.translation)
    ob[ON_CURVE] = json.dumps(d)


def bind(ob, name, p):
    """The plane's centre at the place nearest p of the curve `name`, and bound to it there."""
    from . import sc
    from .curves import curve_tuple
    c = _curve(name)
    crv = curve_tuple(c, world=True)
    a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
    u = float(sc.curve_closest(crv, tuple(map(float, p)))[0])
    _curve_of[ob.session_uid] = c.session_uid
    _put(ob, {"curve": c.name, "t": (u - a) / (b - a)})


def follow(names):
    """The planes whose centre lies on one of the changed curves `names` go with them."""
    names = set(names)
    for ob in bpy.data.objects if names else ():
        if ob.type != 'EMPTY' or ON_CURVE not in ob:
            continue
        d = _raw(ob)
        if d is not None and d["curve"] not in names:
            continue
        if d is None or _owner(ob, d) is None:
            unbind(ob)
            continue
        now, to = ob.matrix_world.translation, _eval(d)[0]
        if _near(now, d["at"]):
            if (now - to).length > 1e-7 * max(1.0, *map(abs, to)):
                _put(ob, d)
        elif _near(now, to):                          # plane and curve were moved together
            d["at"] = list(now)
            ob[ON_CURVE] = json.dumps(d)
        else:                                         # moved by hand since: no longer on the curve
            unbind(ob)


@persistent
def _on_load(*_):
    _curve_of.clear()
    for ob in bpy.data.objects:
        d = _raw(ob) if ON_CURVE in ob else None
        if d is not None:
            c = _curve(d["curve"])
            _curve_of[ob.session_uid] = c.session_uid if c is not None else None


def _slide(context, ob, on, key, M, m0, m1, button, to_end):
    """The bound centre after a drag to m1: the place of its curve nearest the mouse (Ctrl: the curve's nearer end); by an edge or an
    arrow: nearest to where that takes it (M)."""
    from .curves import _snap
    region, rv3d = context.region, context.region_data
    if not rv3d.is_perspective:
        m1 = (m1[0] if button != 'RIGHTMOUSE' else m0[0], m1[1] if button != 'MIDDLEMOUSE' else m0[1])
    if key[0] == "center" and to_end:
        ends = [_eval({**on, "t": t})[0] for t in (0.0, 1.0)]
        seen = [(p, q) for p, q in ((p, _px(region, rv3d, p)) for p in ends) if q is not None]
        p = min(seen, key=lambda x: (x[1] - Vector(m1)).length)[0] if seen else M.translation
    else:
        p, what = M.translation, ""
        if key[0] == "center":
            q, what = _snap(context, region, rv3d, m1, True, True, {ob.name}, 1.0, {"name": on["curve"]})
        if what == "curve":
            p = q
    ob.matrix_world = M
    bind(ob, on["curve"], p)


# --------------------------------------------------------------------------- geometry

def _px(region, rv3d, p):
    from .viewmath import location_3d_to_region_2d
    return location_3d_to_region_2d(region, rv3d, p)


def _units_per_px(region, rv3d, p):
    from .viewmath import region_2d_to_location_3d
    q = _px(region, rv3d, p)
    if q is None:
        return None
    a = region_2d_to_location_3d(region, rv3d, q, p)
    b = region_2d_to_location_3d(region, rv3d, (q.x + 100.0, q.y), p)
    return (b - a).length / 100.0


def _axes(M):
    R = M.to_3x3().normalized()
    return [R.col[i].copy() for i in range(3)]


def corners(ob):
    """The four corners of the plane's drawn square in the world."""
    h = ob.empty_display_size / 2
    return [ob.matrix_world @ Vector((x * h, y * h, 0.0)) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def layout(ob, region, rv3d):
    """{(kind, axis): position in the region} of the handles seen, and the centre; None behind the view."""
    c = ob.matrix_world.translation
    q = _px(region, rv3d, c)
    w = _units_per_px(region, rv3d, c)
    if q is None or not w:
        return None
    out = {("center", None): q}
    for i, a in enumerate(_axes(ob.matrix_world)):
        tip = _px(region, rv3d, c + a * (CIRCLE_PX * w))
        if tip is None or (tip - q).length < HIDE_PX:
            continue
        for kind, d in (("icon", ICON_PX), ("circle", CIRCLE_PX), ("square", SQUARE_PX), ("arrow", ARROW_PX)):
            if i == 2 and kind in ("icon", "square"):
                continue
            p = _px(region, rv3d, c + a * (d * w))
            if p is not None:
                out[(kind, i)] = p
    return out


def _seg_dist(m, a, b):
    d = b - a
    t = max(0.0, min(1.0, (m - a).dot(d) / d.length_squared)) if d.length_squared > 0 else 0.0
    return (a + d * t - m).length


def hit(ob, region, rv3d, mouse):
    """(kind, axis) of the handle under the mouse, or None."""
    L = layout(ob, region, rv3d)
    if L is None:
        return None
    m = Vector(mouse)
    reach = {"center": 8.0, "circle": 12.0, "square": 10.0, "arrow": 15.0, "icon": 10.0}
    best = None
    for key, p in L.items():
        d = (p - m).length / reach[key[0]]
        if d <= 1.0 and (best is None or d < best[0]):
            best = (d, key)
    if best is not None:
        return best[1]
    q = [_px(region, rv3d, p) for p in corners(ob)]
    if all(p is not None for p in q) and min(_seg_dist(m, q[i - 1], q[i]) for i in range(4)) < 6.0:
        return ("edge", None)
    return None


def _axis_param(region, rv3d, mouse, c, a):
    """The position along the line c + t a nearest the mouse's view ray."""
    from .viewmath import region_2d_to_origin_3d, region_2d_to_vector_3d
    o = region_2d_to_origin_3d(region, rv3d, mouse)
    d = region_2d_to_vector_3d(region, rv3d, mouse).normalized()
    b = a.dot(d)
    den = 1.0 - b * b
    if den < 1e-9:
        return 0.0
    r = o - c
    return (r.dot(a) - b * r.dot(d)) / den


def axis_drag(region, rv3d, m0, m1, c, a, px=0.0):
    """How far c goes along the axis a when the mouse takes its handle, drawn `px` pixels' worth from c, from m0 to m1. In perspective the handle
    itself is followed on the screen: a pixel is worth more the further away it gets (2026-12-26: the arrow lagged behind the mouse)."""
    if not rv3d.is_perspective:
        return _axis_param(region, rv3d, m1, c, a) - _axis_param(region, rv3d, m0, c, a)
    from .extendfree import drag_length

    def shown(d):
        q = c + a * d
        w = _units_per_px(region, rv3d, q) if px else 0.0
        return None if w is None else _px(region, rv3d, q + a * (px * w))
    d, way = drag_length(m0, m1, c, a, None, (region, rv3d)), shown(0.0)
    step = 1e-3 * abs(d)
    if way is None or not step:
        return d
    want, best = way + Vector(m1) - Vector(m0), d
    for _ in range(12):                              # (the tip's own distance on the screen changes with its place as well)
        p, q = shown(d), shown(d + step)
        if p is None or q is None or (q - p).length < 1e-9:
            return best
        best, t = d, (q - p) / step
        more = (want - p).dot(t) / t.length_squared
        if abs(more) < 1e-3 * step:
            break
        d += max(-0.5 * abs(d) - step, min(0.5 * abs(d) + step, more))
    return best


def make_normal(M, axis):
    """M with the axis (0: X, 1: Y) as the normal, the axes changing places in a circle (Alias' icons)."""
    x, y, z = _axes(M)
    R = Matrix((y, z, x) if axis == 0 else (z, x, y)).transposed()
    return Matrix.LocRotScale(M.translation, R, M.to_scale())


def _move(c, region, rv3d, m0, m1, button):
    """Move's rule for the mouse buttons (Alias 2027.1 for the plane's centre, in perspective and in Top)."""
    from .viewmath import region_2d_to_location_3d
    k = {'LEFTMOUSE': 0, 'MIDDLEMOUSE': 1, 'RIGHTMOUSE': 2}[button]
    if not rv3d.is_perspective:
        m1 = (m1[0] if k != 2 else m0[0], m1[1] if k != 1 else m0[1])
        return region_2d_to_location_3d(region, rv3d, m1, c) - region_2d_to_location_3d(region, rv3d, m0, c)
    d = Vector((m1[0] - m0[0], m1[1] - m0[1]))
    w = _units_per_px(region, rv3d, c)
    e = Vector([float(i == k) for i in range(3)])
    s = (_px(region, rv3d, c + e * (10 * w)) - _px(region, rv3d, c)) / 10           # pixels per (w along the axis)
    if s.length < 0.05:                              # the axis points at the viewer: the vertical movement
        return e * (d.y * w)
    return e * (d.dot(s) / s.length_squared * w)


def dragged(M0, size, key, region, rv3d, m0, m1, button='LEFTMOUSE'):
    """The plane's matrix after dragging the handle `key` from m0 to m1 (region pixels); M0: its matrix before,
    size: the side of its drawn square unscaled."""
    kind, i = key
    c, R, s = M0.translation.copy(), M0.to_3x3().normalized(), M0.to_scale()
    if kind == "circle":
        dx, dy = m1[0] - m0[0], m1[1] - m0[1]
        ang = math.radians(DEG_PER_PX * (dx if abs(dx) >= abs(dy) else dy))
        R = Matrix.Rotation(ang, 3, R.col[i]) @ R
    elif kind in ("square", "arrow"):
        a = R.col[i].copy()
        if kind == "arrow":
            c = c + a * axis_drag(region, rv3d, m0, m1, c, a, ARROW_PX)
        else:
            d = _axis_param(region, rv3d, m1, c, a) - _axis_param(region, rv3d, m0, c, a)
            s[i] = max(abs(size / 2 * s[i] + d), size * 1e-3) / (size / 2)
    elif kind in ("center", "edge"):
        c = c + _move(c, region, rv3d, m0, m1, button)
    return Matrix.LocRotScale(c, R, s)


# --------------------------------------------------------------------------- the drag (run by construct_click)

def press(op, context, event):
    """A click of the Plane tool in the modify state: starts a drag, turns an axis into the normal, or nothing."""
    ob = modified(context)
    region, rv3d = context.region, context.region_data
    mouse = (event.mouse_region_x, event.mouse_region_y)
    key = hit(ob, region, rv3d, mouse)
    if event.type != 'LEFTMOUSE' and (key is None or key[0] not in ("center", "edge")):
        return {'CANCELLED'}
    if key is None:
        op.report({'INFO'}, "Plane: drag its handles, or Next Plane (Enter) for another plane")
        return {'CANCELLED'}
    if key[0] == "icon":
        ob.matrix_world = make_normal(ob.matrix_world, key[1])
        return {'FINISHED'}
    op._pm, op._lock, op._on0 = (ob.name, ob.matrix_world.copy(), key, mouse, event.type), {}, ob.get(ON_CURVE)
    context.window_manager.modal_handler_add(op)
    return {'RUNNING_MODAL'}


def modal(op, context, event):
    name, M0, key, m0, button = op._pm
    ob = bpy.data.objects.get(name)
    if ob is None:
        return {'CANCELLED'}
    on0 = getattr(op, "_on0", None)
    if event.type == 'ESC' and event.value == 'PRESS':
        ob.matrix_world = M0
        unbind(ob)
        if on0 is not None:
            ob[ON_CURVE] = on0
        return {'CANCELLED'}
    if event.type == 'MOUSEMOVE':
        m1, name_on = (event.mouse_region_x, event.mouse_region_y), None
        on = on_curve(ob)
        to_end = key[0] == "center" and event.ctrl and not event.alt
        if on is not None and key[0] in ("center", "edge", "arrow") and (to_end or key[0] != "center" or not (event.alt or event.ctrl)):
            M = dragged(M0, ob.empty_display_size, key, context.region, context.region_data, m0, m1, button)
            _slide(context, ob, on, key, M, m0, m1, button, to_end)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if key[0] == "center" and (event.alt or event.ctrl):
            from .curves import drag_point
            p, what = drag_point(context, context.region, context.region_data, M0.translation, m0, m1, event.alt, event.ctrl,
                                 op._lock, exclude={name})
            from .picking import snapped_move
            import numpy as np
            V = context.region_data.view_rotation.to_matrix()
            c = np.array(M0.translation)
            M = M0.copy()
            M.translation = c + snapped_move(np.array(p, dtype=float) - c, not context.region_data.is_perspective, button,
                                             np.array(V.col[0]), np.array(V.col[1]))
            if what == "curve" and _curve(op._lock.get("name")) and _near(M.translation, p):      # (middle / right: only across or up)
                name_on = op._lock["name"]
        else:
            M = dragged(M0, ob.empty_display_size, key, context.region, context.region_data, m0, m1, button)
        if key[0] in ("center", "edge", "arrow"):
            unbind(ob)
        ob.matrix_world = M
        if name_on is not None:
            bind(ob, name_on, M.translation)
        context.area.tag_redraw()
    elif event.type == button and event.value == 'RELEASE':
        return {'FINISHED'} if ob.matrix_world != M0 or ob.get(ON_CURVE) != on0 else {'CANCELLED'}
    return {'RUNNING_MODAL'}


def _redraw(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class SURFCORE_OT_plane_next(bpy.types.Operator):
    """Next Plane (Alias): this plane is done; the Plane tool waits for the next one"""
    bl_idname = "surfcore.plane_next"
    bl_label = "Next Plane"
    bl_options = {'UNDO'}

    def execute(self, context):
        if modified(context) is None:
            return {'CANCELLED', 'PASS_THROUGH'}
        finish(context.scene)
        _redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_plane_set(bpy.types.Operator):
    """Set Construction Plane (Alias' button in the Plane tool): this plane becomes the construction plane"""
    bl_idname = "surfcore.plane_set"
    bl_label = "Set Construction Plane"
    bl_options = {'UNDO'}

    def execute(self, context):
        from .evaluate import CPLANE_KEY
        ob = modified(context)
        if ob is None:
            return {'CANCELLED'}
        context.scene[CPLANE_KEY] = [x for row in ob.matrix_world.normalized() for x in row]
        finish(context.scene)
        self.report({'INFO'}, f"Construction plane: {ob.name}")
        _redraw(context)
        return {'FINISHED'}


def draw_buttons(context, row):
    """Alias' two buttons in place of the mode buttons; False when no plane is being modified."""
    if modified(context) is None:
        return False
    row.operator("surfcore.plane_next")
    row.operator("surfcore.plane_set")
    return True


# --------------------------------------------------------------------------- drawing

def _draw_px():
    import gpu
    from gpu_extras.batch import batch_for_shader
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None or MODIFY not in ctx.scene:
        return
    tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode, create=False)
    ob = modified(ctx)
    if ob is None or tool is None or tool.idname != TOOL:
        return
    L = layout(ob, region, rv3d)
    if L is None:
        return
    draw_handles(ob, L, region, rv3d)
    on = on_curve(ob)
    if on is not None:                                # Alias: two short dark lines, the curve's tangent and normal
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        c = ob.matrix_world.translation
        w = _units_per_px(region, rv3d, c)
        _p, d1, d2 = _eval(on, 2)
        if d1.length > 0.0:
            t = d1.normalized()
            n = d2 - t * d2.dot(t)
            if n.length < 1e-9 * d1.length:
                n = t.cross(rv3d.view_rotation @ Vector((0.0, 0.0, 1.0)))
            for v in (t, n):
                ends = [_px(region, rv3d, c + v.normalized() * (s * TICK_PX * w)) for s in (-1, 1)] if v.length > 0.0 else [None]
                if None not in ends:
                    sh.uniform_float("color", DARK)
                    batch_for_shader(sh, 'LINES', {"pos": [(p[0], p[1], 0.0) for p in ends]}).draw(sh)


def draw_handles(ob, L, region, rv3d, sel=None, centre="Center"):
    """The handles of `layout` of a plane (also Dynamic Section's); sel: the one to show white; centre: the name at the centre."""
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')

    def fill(pts, rgba):
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'TRI_FAN', {"pos": [(p[0], p[1], 0.0) for p in pts]}).draw(sh)

    def lines(pts, rgba):
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'LINES', {"pos": [(p[0], p[1], 0.0) for p in pts]}).draw(sh)

    q = L[("center", None)]
    c, ax = ob.matrix_world.translation, _axes(ob.matrix_world)
    w = _units_per_px(region, rv3d, c)
    for i in range(3):                                # the dashed quarter circles, in the colour of their axis
        a, b = ax[(i + 1) % 3], ax[(i + 2) % 3]
        pts = [_px(region, rv3d, c + (a * math.cos(t) + b * math.sin(t)) * (CIRCLE_PX * w))
               for t in (math.pi / 2 * j / 31 for j in range(32))]
        if all(p is not None for p in pts):
            lines(pts, COLORS[i])
    for (kind, i), p in L.items():
        if kind == "arrow":
            lines([q, p], LINE_RGBA)
    for (kind, i), p in L.items():
        d = (p - q).normalized() if i is not None else None
        rgba = (1.0, 1.0, 1.0, 1.0) if (kind, i) == sel else COLORS[i] if i is not None else LINE_RGBA
        if kind == "circle":
            fill([p + Vector((math.cos(t), math.sin(t))) * 8 for t in (math.pi / 8 * j for j in range(16))], rgba)
        elif kind == "square":
            fill([p + Vector(v) * 6 for v in ((-1, -1), (1, -1), (1, 1), (-1, 1))], rgba)
        elif kind in ("arrow", "offset"):
            n = Vector((-d.y, d.x))
            fill([p + d * 12, p - d * 12 + n * 8, p - d * 12 - n * 8], rgba)
        elif kind == "icon":                          # a small square across the axis: the plane a click gives
            a, b = ax[(i + 1) % 3] * (9 * w), ax[(i + 2) % 3] * (9 * w)
            m = c + ax[i] * (ICON_PX * w)
            r = [_px(region, rv3d, m + a * x + b * y) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            if all(v is not None for v in r):
                lines([v for j in range(4) for v in (r[j - 1], r[j])], LINE_RGBA)
    fill([q + Vector(v) * 4 for v in ((-1, 0), (0, -1), (1, 0), (0, 1))], LINE_RGBA)
    blf.size(0, 13)
    blf.color(0, *LINE_RGBA)
    blf.position(0, q.x + 10, q.y + 6, 0)
    blf.draw(0, centre)
    gpu.state.blend_set('NONE')


CLASSES = (SURFCORE_OT_plane_next, SURFCORE_OT_plane_set)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    _draw["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if _draw["handler"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw["handler"], 'WINDOW')
        _draw["handler"] = None
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
