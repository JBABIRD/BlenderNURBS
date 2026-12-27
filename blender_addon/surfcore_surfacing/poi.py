# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' Point of Interest: Shift+Alt+click on geometry, and the view turns about that point and dollies to it.

Alias 2027.1, Preferences > Navigation > Point of Interest Persistent with Dolly to Point (its settings at launch), measured 2026-12-23
(alias_check/NAVIGATE_2027.md, "Point of Interest"):
  a Shift+Alt+click (press and release without a drag; once or twice, the same) puts it on the surface or curve under the cursor. The
  view does not move. A click beside the geometry leaves the point where it is. All windows share it; Look At takes it away;
  its jack (a small circle, arrows along the normal, U and V, the same size at every distance) is shown while Shift+Alt are held.
  Circle and normal arrow are light blue where the geometric normal looks at the viewer, else yellow;
  a click on an arrow looks at the point from that arrow's side: the point in the middle of the view, the distance kept, world Z up;
  a drag that starts on the circle moves the point along the geometry.
What the camera does with it is in navigate.py.
Alias' other settings, from its help (not tried in Alias; preferences `poi_mode`, `poi_jack`, palette Settings):
  Dynamic: the point is set the same way but not drawn, so its arrows and circle are no targets; the dolly does not go to it ("Dolly to Point"
  belongs to Persistent). None: no point; tumble about the scene's origin, zoom to the mouse (navigate.py).
  Show Point of Interest Jack off: drawn only when it is placed. Locked (this session, not saved): clicks and drags do not change it.
Surfcore's own: a locked point also stays at Look At; on a curve the jack has one arrow, the tangent; on a mesh only the normal's (not looked at in Alias).
"""
import math

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Quaternion, Vector

from . import viewmath as view3d_utils

ARROW = 50.0                        # pixels at a user interface scale of 1 (Alias: 76 on a display at 150 %)
CIRCLE = 4.5
HEAD = 9.0
SHORT = 14.0                        # an arrow seen shorter than this points at the viewer: no target for a click
GRAB = 8.0                          # a click this near takes a head or the circle
FACING, AWAY = (0.35, 0.8, 1.0, 1.0), (1.0, 0.95, 0.1, 1.0)
RED, GREEN, DARK = (0.85, 0.05, 0.05, 1.0), (0.05, 0.6, 0.05, 1.0), (0.05, 0.05, 0.2, 1.0)
_state = {"at": None, "held": False, "handle": None, "locked": False}      # at: {"p": point, "n" / "u" / "v": unit vectors (those it has)}


def setting(name):
    """A preference of the point of interest and the dolly (Alias' default when there is none)."""
    try:
        return getattr(bpy.context.preferences.addons[__package__].preferences, name)
    except (KeyError, AttributeError):
        return {"poi_mode": "PERSISTENT", "poi_jack": True, "dolly_to_point": True, "dolly_to_mouse": False}[name]


def point():
    """The Point of Interest, or None (also with the setting None)."""
    return None if _state["at"] is None or setting("poi_mode") == "NONE" else _state["at"]["p"]


def put(p, **axes):
    """Set it at p; axes: n (the normal), u, v."""
    _state["at"] = {"p": Vector(p), **{k: Vector(a).normalized() for k, a in axes.items() if a is not None and Vector(a).length > 1e-12}}
    redraw()


def clear():
    if not _state["locked"]:
        _state["at"] = None
        redraw()


def redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


# --------------------------------------------------------------------------- what is under the cursor

def _on_surface(ob, q):
    """put()'s arguments for the point of a surface nearest to q."""
    from . import sc, surface_tuple
    S = surface_tuple(ob, world=True)
    u, v, _d = sc.surface_closest(S, tuple(map(float, q)))
    D = sc.surface_derivs(S, u, v, 1)
    du, dv = Vector(D[1][0]), Vector(D[0][1])
    return Vector(D[0][0]), {"n": du.cross(dv), "u": du, "v": dv}


def under(context, mouse):
    """(point, {"n", "u", "v"}) of the geometry under the mouse (region pixels), or None. A curve near the cursor goes before the surface
    behind it, as for a pick; a surface is also found by its border."""
    from . import is_surface
    from .borders import border_hits, scene_ray_cast
    from .curves import is_sc_curve
    region, rv3d = context.region, context.region_data
    if context.mode == 'OBJECT':
        from .picking import pick_object_at
        ob = pick_object_at(context, mouse, "CURVES")
        if ob is not None and is_sc_curve(ob):
            from . import sc
            from .curveedit import world
            from .measure import _curve_param_under
            t = _curve_param_under(context, ob, mouse)
            if t is not None:
                p, d = sc.curve_eval(world(ob), t, 1)[:2]
                return Vector(p), {"u": d}
    o, way = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse), view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, normal, _i, ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), o, way)
    if hit:
        cage = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
        if not is_surface(cage):
            return Vector(loc), {"n": normal}
        try:
            return _on_surface(cage, loc)
        except (ValueError, RuntimeError):
            return Vector(loc), {"n": normal}
    if context.mode == 'OBJECT':
        for _d, cage, p in border_hits(context, mouse, lambda s: True, GRAB * _scale()):
            try:
                return _on_surface(cage, p)
            except (ValueError, RuntimeError):
                return Vector(p), {}
    return None


def place(context, mouse):
    """The point goes where the mouse is; False when nothing is there, it is locked or there is none (it stays)."""
    if _state["locked"] and _state["at"] is not None or setting("poi_mode") == "NONE":
        return False
    found = under(context, mouse)
    if found is None:
        return False
    put(found[0], **found[1])
    return True


# --------------------------------------------------------------------------- the jack

def _scale():
    return bpy.context.preferences.system.ui_scale


def jack(region, rv3d):
    """{"centre": pixel, "heads": {"n" / "u" / "v": pixel of the arrow's end}} in a view, or None when the point is not in it."""
    at = _state["at"]
    if at is None or setting("poi_mode") != "PERSISTENT":
        return None
    c = view3d_utils.location_3d_to_region_2d(region, rv3d, at["p"])
    if c is None:
        return None
    W = rv3d.window_matrix
    depth = -(rv3d.view_matrix @ at["p"]).z if rv3d.is_perspective else 1.0
    size = ARROW * _scale() * 2.0 * depth / (abs(W[0][0]) * region.width)          # so long is ARROW there
    heads = {}
    for k in "nuv":
        if k in at:
            e = view3d_utils.location_3d_to_region_2d(region, rv3d, at["p"] + at[k] * size)
            if e is not None:
                heads[k] = Vector(e)
    return {"centre": Vector(c), "heads": heads}


def grabbed(region, rv3d, mouse):
    """What of the jack is under the mouse: "n" / "u" / "v" (an arrow's head), "centre" or None."""
    j = jack(region, rv3d)
    if j is None:
        return None
    m, near = Vector(mouse), GRAB * _scale()
    best = None
    for k, e in j["heads"].items():
        way = e - j["centre"]
        if way.length < SHORT * _scale():
            continue
        d = (e - way.normalized() * HEAD * 0.5 * _scale() - m).length
        if d <= near and (best is None or d < best[0]):
            best = d, k
    if best is not None:
        return best[1]
    return "centre" if (j["centre"] - m).length <= near else None


def looking_from(way, q):
    """The view rotation that looks against the direction way, world Z up (along Z: the up of the rotation q)."""
    back = Vector(way).normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(back.z) < 1.0 - 1e-6 else Quaternion(q) @ Vector((0.0, 1.0, 0.0))
    right = up.cross(back)
    if right.length < 1e-6:
        right = Quaternion(q) @ Vector((1.0, 0.0, 0.0))
    right.normalize()
    return Matrix((right, back.cross(right), back)).transposed().to_quaternion()


def look_along(rv3d, k):
    """A click on the arrow k: the view looks at the point from that side; the distance stays."""
    at = _state["at"]
    if rv3d.is_perspective:
        eye = rv3d.view_location + rv3d.view_rotation @ Vector((0.0, 0.0, rv3d.view_distance))
        rv3d.view_distance = max((eye - at["p"]).length, 1e-6)
    rv3d.view_rotation = looking_from(at[k], rv3d.view_rotation)
    rv3d.view_location = at["p"].copy()


def _draw():
    ctx = bpy.context
    if not _state["held"] or _state["at"] is None or ctx.region_data is None:
        return
    region, rv3d = ctx.region, ctx.region_data
    j = jack(region, rv3d)
    if j is None:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    at, c, s = _state["at"], j["centre"], _scale()
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')

    def shape(kind, pts, colour):
        shader.uniform_float("color", colour)
        batch_for_shader(shader, kind, {"pos": [tuple(p) for p in pts]}).draw(shader)

    def ring(r):
        return [c + Vector((math.cos(a), math.sin(a))) * r for a in (2.0 * math.pi * i / 24 for i in range(25))]
    if rv3d.is_perspective:
        to_eye = rv3d.view_matrix.inverted().translation - at["p"]
    else:
        to_eye = rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))
    blue = "n" not in at or at["n"].dot(to_eye) >= 0.0
    main = FACING if blue else AWAY
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5 * s)
    for k, line, head in (("v", GREEN, GREEN), ("u", RED, RED), ("n", DARK, main)):
        e = j["heads"].get(k)
        if e is None or (e - c).length < HEAD * s * 0.5:
            continue
        way = (e - c).normalized()
        back, side = e - way * min(HEAD * s, (e - c).length), Vector((-way.y, way.x)) * HEAD * s * 0.36
        shape('LINES', (c, back), line)
        shape('TRIS', (e, back + side, back - side), head)
        if k == "n":
            shape('LINE_STRIP', (e, back + side, back - side, e), DARK)
    r = ring(CIRCLE * s)
    shape('TRIS', [p for i in range(24) for p in (c, r[i], r[i + 1])], main)
    shape('LINE_STRIP', r, DARK)
    shape('LINE_STRIP', ring(1.5 * s), DARK)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


class SURFCORE_OT_view_poi(bpy.types.Operator):
    """Show the Point of Interest while Shift+Alt are held"""
    bl_idname = "surfcore.view_poi"
    bl_label = "Point of Interest"
    bl_options = {'INTERNAL'}
    placed: bpy.props.BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return _state["at"] is not None and not _state["held"] and setting("poi_mode") == "PERSISTENT" and context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        if not setting("poi_jack") and not self.placed:
            return {'CANCELLED', 'PASS_THROUGH'}
        _state["held"] = True
        redraw()
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL', 'PASS_THROUGH'}

    def modal(self, context, event):
        if event.shift and event.alt and _state["held"]:
            return {'PASS_THROUGH'}
        self.cancel(context)
        return {'FINISHED', 'PASS_THROUGH'}

    def cancel(self, context):
        _state["held"] = False
        redraw()


def show(placed=False):
    """The jack is drawn until Shift or Alt is let go (called by the Shift+Alt tools); placed: the point was just put there."""
    if bpy.ops.surfcore.view_poi.poll():
        bpy.ops.surfcore.view_poi('INVOKE_DEFAULT', placed=placed)


def hide():
    """A drag starts: with Show Point of Interest Jack off it goes now."""
    if _state["held"] and not setting("poi_jack"):
        _state["held"] = False
        redraw()


@persistent
def _on_load(_dummy=None):
    _state["at"], _state["held"], _state["locked"] = None, False, False      # (a modal tool ends when a file is opened)


def _lock(_self, on):
    _state["locked"] = bool(on)


def register():
    bpy.utils.register_class(SURFCORE_OT_view_poi)
    bpy.types.WindowManager.surfcore_poi_locked = bpy.props.BoolProperty(
        name="Locked", get=lambda _self: _state["locked"], set=_lock, options={'SKIP_SAVE'},
        description="Lock the Point of Interest (Alias' View Panel): Shift+Alt clicks on geometry and drags of its circle do not change it")
    _state["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if _state["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], 'WINDOW')
        _state["handle"] = None
    if hasattr(bpy.types.WindowManager, "surfcore_poi_locked"):
        del bpy.types.WindowManager.surfcore_poi_locked
    bpy.utils.unregister_class(SURFCORE_OT_view_poi)
