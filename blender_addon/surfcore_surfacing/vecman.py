# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction > Vector after its origin, and construction points bound to a surface, after Alias 2027.1 (compared
2026-12-16, alias_check/CONSTRUCTION_2027.md, "Vector after its origin, points on a surface").

Vector: the first click makes the vector at once, 8 mm along X, and the tool waits in "Adjust manipulator or select/enter
end vector position": circles at the origin turn it (as the plane's, 0.25 degree per pixel), a click anywhere else or a
typed position puts the end there. Then the end has a move manipulator (arrows X, Y, Z; its centre moves by Move's rule
for the buttons; Tab types its position) until Next Vector (or Enter).

A click on a surface (Point, or either end of a Vector) binds the point to the surface at its u, v: it follows the
surface; a bound end has the arrows du and dv, its centre slides over the surface, Tab types u v. Moving the object
itself away from its place frees it.

Surfcore's own: what Alias' XYZ button and the arrow N of a surface point do was not recorded (not built); the sizes of
the handles are those of the plane's manipulator.
"""
import json

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector

from .planeman import (ARROW_PX, CIRCLE_PX, COLORS, HIDE_PX, LINE_RGBA, _axis_param, _move, _px, _redraw, _seg_dist,
                       _units_per_px, dragged)

MODIFY = "sc_vector_modify"            # scene key: JSON {"name", "stage": "end" | "adjust"} (undo takes it along)
BOUND = "sc_on_surface"                # object key: JSON {"origin" | "end": [surface, u, v], "at": [matrix rows]}
ANY = "sc_has_bound_points"             # scene key: some point was bound here (else no search when a surface changes)
TOOL = "surfcore.cons_vector_tool"
START_LENGTH = 0.008                   # metres: the vector a first click makes, along X
LENGTH = "sc_length"                   # object key: the vector's length in scene units, as its matrix (Blender keeps an empty's
#                                        display size within 0.0001 .. 1000 scene units: that is only the drawn arrow then)
MIN_SIZE, MAX_SIZE = 1e-4, 1000.0       # those limits (Object.empty_display_size hard_min / hard_max in Blender 5.2)

_draw = {"handler": None}
_surface_of = {}                       # session uid of a bound object -> {"origin" / "end": session uid of its surface (None: not in the
#                                        file)}: a new surface that gets the name of a deleted one is not followed (as planeman._curve_of)


# --------------------------------------------------------------------------- the state

def state(context):
    """(the vector being made, its stage), or (None, None)."""
    try:
        d = json.loads(context.scene.get(MODIFY) or "{}")
    except ValueError:
        d = {}
    ob = bpy.data.objects.get(d.get("name") or "")
    if ob is None or ob.get("sc_construction") != "VECTOR" or ob.name not in context.view_layer.objects:
        return None, None
    return ob, d.get("stage", "adjust")


def begin(context, ob, stage="end"):
    context.scene[MODIFY] = json.dumps({"name": ob.name, "stage": stage})


def finish(scene):
    if MODIFY in scene:
        del scene[MODIFY]


def length(ob):
    """The vector's length in its own (unscaled) frame, scene units: its key `sc_length`; the display size for vectors of
    older files, and when the display size was changed by hand since (it no longer is the stored length's clamped size)."""
    s = ob.empty_display_size
    L = ob.get(LENGTH)
    if L is None:
        return s
    try:
        L = float(L)
    except (TypeError, ValueError):
        return s
    shown = min(max(L, MIN_SIZE), MAX_SIZE)
    return L if L > 0 and abs(shown - s) <= 1e-5 * shown else s


def set_length(ob, L):
    """The vector's length (scene units); the drawn arrow is as long as Blender allows."""
    ob.empty_display_size = L
    ob[LENGTH] = float(L)


def ends(ob):
    """The vector's origin and end in the world."""
    M = ob.matrix_world
    return M.translation.copy(), M @ Vector((0.0, 0.0, length(ob)))


def set_ends(ob, a, b):
    """Origin and end; raises ValueError when they are one point."""
    from .construct import _frame
    a, b = Vector(a), Vector(b)
    if (b - a).length < 1e-9:
        raise ValueError("the end is the origin")
    M = _frame(b - a, ob.matrix_world.to_3x3().col[0]).to_4x4()
    M.translation = a
    ob.matrix_world = M
    set_length(ob, (b - a).length)


# --------------------------------------------------------------------------- points on a surface

def bound(ob):
    try:
        return json.loads(ob.get(BOUND) or "{}")
    except ValueError:
        return {}


def _matrix_list(ob):
    return [x for row in ob.matrix_world for x in row]


def bind(ob, which, hit):
    """Bind the point `which` ("origin" / "end") of a construction point or vector to (surface, u, v); None: free it."""
    d = bound(ob)
    d.pop(which, None)
    _surface_of.setdefault(ob.session_uid, {}).pop(which, None)
    if hit is not None:
        d[which] = [hit[0], float(hit[1]), float(hit[2])]
        s = bpy.data.objects.get(hit[0])
        if s is not None:
            _surface_of[ob.session_uid][which] = s.session_uid
    _store(ob, d)


def _same_surface(ob, which, name):
    """Whether the surface named `name` is the one the point `which` was bound to (not another one given its name since)."""
    s = bpy.data.objects.get(name)
    return s is not None and _surface_of.setdefault(ob.session_uid, {}).setdefault(which, s.session_uid) == s.session_uid


def _store(ob, d):
    d.pop("at", None)
    if d:
        d["at"] = _matrix_list(ob) + [length(ob)]
        ob[BOUND] = json.dumps(d)
        for sce in ob.users_scene:
            if ANY not in sce:
                sce[ANY] = True
    elif BOUND in ob:
        del ob[BOUND]


def surface_point(hit):
    """The world position of (surface, u, v)."""
    from . import sc
    from .surftools import surface_world
    return Vector(sc.surface_eval(surface_world(hit[0]), [(float(hit[1]), float(hit[2]))])[0][0])


def nearest(name, p):
    """(surface, u, v) of the surface's point nearest p."""
    from . import sc
    from .surftools import surface_world
    u, v, _d = sc.surface_closest(surface_world(name), tuple(map(float, p)))
    return [name, float(u), float(v)]


def under_mouse(context, region, rv3d, mouse):
    """(surface, u, v) of the surface under the mouse, or None."""
    from .viewmath import region_2d_to_origin_3d, region_2d_to_vector_3d
    from . import is_surface
    from .borders import scene_ray_cast
    o = region_2d_to_origin_3d(region, rv3d, mouse)
    d = region_2d_to_vector_3d(region, rv3d, mouse)
    ok, p, _n, _i, ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), o, d)
    if not ok or ob is None:
        return None
    ob = bpy.data.objects.get(ob.name)
    if ob is not None and ob.get("sc_display") and ob.parent is not None:
        ob = ob.parent
    if ob is None or not is_surface(ob):
        return None
    return nearest(ob.name, p)


def place(ob, d=None):
    """Put a bound object at its points' places on their surfaces."""
    d = bound(ob) if d is None else d
    try:
        if ob.get("sc_construction") == "VECTOR":
            a, b = ends(ob)
            a2 = surface_point(d["origin"]) if d.get("origin") else a
            b2 = surface_point(d["end"]) if d.get("end") else b
            set_ends(ob, a2, b2)
        elif d.get("origin"):
            ob.matrix_world.translation = surface_point(d["origin"])
    except (ValueError, KeyError, RuntimeError):
        return                                        # the surface is gone: the point stays where it is
    _store(ob, d)


def follow(names):
    """The construction points and vectors on the surfaces `names` go with them."""
    if not any(ANY in sce for sce in bpy.data.scenes):
        return
    names = set(names)
    for ob in bpy.data.objects:
        if ob.type != 'EMPTY' or BOUND not in ob:
            continue
        d = bound(ob)
        if not names & {d[w][0] for w in ("origin", "end") if d.get(w)}:
            continue
        now, at = _matrix_list(ob) + [length(ob)], d.get("at") or []
        if len(at) == len(now) and max(abs(x - y) for x, y in zip(at, now)) > 1e-5 * max(1.0, max(map(abs, now))):
            del ob[BOUND]                             # moved by hand since: no longer on the surface
            continue
        other = [w_ for w_ in ("origin", "end") if d.get(w_) and d[w_][0] in names and not _same_surface(ob, w_, d[w_][0])]
        if other:                                     # its surface was deleted and another one has its name now: free
            for w_ in other:
                d.pop(w_)
                _surface_of[ob.session_uid].pop(w_, None)
            _store(ob, d)
            if BOUND not in ob:
                continue
        place(ob, d)


@persistent
def _on_load(*_):
    _surface_of.clear()
    for ob in bpy.data.objects:
        if ob.type == 'EMPTY' and BOUND in ob:
            d = bound(ob)
            for w_ in ("origin", "end"):
                if d.get(w_):
                    s = bpy.data.objects.get(d[w_][0])
                    _surface_of.setdefault(ob.session_uid, {})[w_] = s.session_uid if s is not None else None


# --------------------------------------------------------------------------- the manipulators

def _end_axes(ob):
    """[(key, direction)] of the end's arrows: du, dv on a surface, else the world axes."""
    hit = bound(ob).get("end")
    if hit:
        from . import sc
        from .surftools import surface_world
        try:
            D = sc.surface_derivs(surface_world(hit[0]), hit[1], hit[2], 1)
            return [(0, Vector(D[1][0]).normalized()), (1, Vector(D[0][1]).normalized())]
        except (ValueError, RuntimeError):
            pass
    return [(i, Vector([float(i == j) for j in range(3)])) for i in range(3)]


def layout(ob, stage, region, rv3d):
    """{(kind, axis): region position} of the handles; None behind the view."""
    a, b = ends(ob)
    c = a if stage == "end" else b
    q, w = _px(region, rv3d, c), _units_per_px(region, rv3d, c)
    if q is None or not w:
        return None
    out = {("center", None): q}
    kind, px = ("circle", CIRCLE_PX) if stage == "end" else ("arrow", ARROW_PX)
    axes = [(i, Vector([float(i == j) for j in range(3)])) for i in range(3)] if stage == "end" else _end_axes(ob)
    for i, d in axes:
        p = _px(region, rv3d, c + d * (px * w))
        if p is not None and (p - q).length >= HIDE_PX:
            out[(kind, i)] = p
    return out


def hit_handle(ob, stage, region, rv3d, mouse):
    L = layout(ob, stage, region, rv3d)
    if L is None:
        return None
    m = Vector(mouse)
    best = None
    for key, p in L.items():
        if stage == "end" and key[0] == "center":
            continue                                  # the origin itself: the click is the end's
        d = (p - m).length / {"center": 8.0, "circle": 10.0, "arrow": 15.0}[key[0]]
        if d <= 1.0 and (best is None or d < best[0]):
            best = (d, key)
    return best[1] if best else None


def turned(M0, size, axis, region, rv3d, m0, m1):
    """The vector's matrix after dragging a circle at its origin: turned about the world axis."""
    W = Matrix.Translation(M0.translation)            # the circles stand on the world axes
    T = dragged(W, size, ("circle", axis), region, rv3d, m0, m1).to_3x3()
    M = (T @ M0.to_3x3()).to_4x4()
    M.translation = M0.translation
    return M


def set_end(context, ob, p, hit=None):
    """The vector's end at p (or at a surface's u, v), then its move manipulator."""
    set_ends(ob, ends(ob)[0], surface_point(hit) if hit else p)
    bind(ob, "end", hit)
    begin(context, ob, "adjust")


def press(op, context, event):
    """A click of the Vector tool while a vector is being made."""
    ob, stage = state(context)
    region, rv3d = context.region, context.region_data
    mouse = (event.mouse_region_x, event.mouse_region_y)
    key = hit_handle(ob, stage, region, rv3d, mouse)
    if event.type != 'LEFTMOUSE' and key != ("center", None):
        return {'CANCELLED'}
    if key is None:
        if stage == "adjust":
            op.report({'INFO'}, "Vector: drag the end's handles, or Next Vector (Enter) for another vector")
            return {'CANCELLED'}
        p, hit = clicked(context, region, rv3d, mouse, event)
        try:
            set_end(context, ob, p, hit)
        except ValueError as e:
            op.report({'WARNING'}, f"Vector: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}
    op._pm = (ob.name, ob.matrix_world.copy(), length(ob), bound(ob), key, stage, mouse, event.type)
    op._lock = {}
    context.window_manager.modal_handler_add(op)
    return {'RUNNING_MODAL'}


def clicked(context, region, rv3d, mouse, event):
    """(point, (surface, u, v) or None) of a click: a surface under the mouse unless a snap key is held."""
    if not (event.alt or event.ctrl):
        hit = under_mouse(context, region, rv3d, mouse)
        if hit is not None:
            return surface_point(hit), hit
    from .curves import snap
    p, _what = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                    spacing=context.scene.surfcore_curve.grid_spacing)
    return Vector(p), None


def drag(context, ob, M0, size, B0, key, stage, region, rv3d, m0, m1, button='LEFTMOUSE'):
    """Put the vector where dragging the handle `key` from m0 to m1 takes it."""
    ob.matrix_world = M0
    set_length(ob, size)
    _store(ob, dict(B0))
    if key[0] == "circle":
        ob.matrix_world = turned(M0, size, key[1], region, rv3d, m0, m1)
        _store(ob, dict(B0))
        return
    a, b = ends(ob)
    hit = B0.get("end")
    if key[0] == "arrow":
        d = dict(_end_axes(ob)).get(key[1])
        if d is None:
            return
        p = b + d * (_axis_param(region, rv3d, m1, b, d) - _axis_param(region, rv3d, m0, b, d))
    elif hit:
        h = under_mouse(context, region, rv3d, m1)
        p = surface_point(h) if h and h[0] == hit[0] else None
    else:
        p = b + _move(b, region, rv3d, m0, m1, button)
    if p is None or (p - a).length < 1e-9:
        return
    if hit:                                           # along the surface only
        hit = nearest(hit[0], p)
        if key[0] == "arrow":                         # du keeps v, dv keeps u
            hit[2 - key[1]] = B0["end"][2 - key[1]]
        p = surface_point(hit)
    set_ends(ob, a, p)
    bind(ob, "end", hit)


def modal(op, context, event):
    name, M0, size, B0, key, stage, m0, button = op._pm
    ob = bpy.data.objects.get(name)
    if ob is None:
        return {'CANCELLED'}
    if event.type == 'ESC' and event.value == 'PRESS':
        ob.matrix_world = M0
        set_length(ob, size)
        _store(ob, dict(B0))
        return {'CANCELLED'}
    if event.type == 'MOUSEMOVE':
        m1 = (event.mouse_region_x, event.mouse_region_y)
        region, rv3d = context.region, context.region_data
        if key[0] == "center" and (event.alt or event.ctrl):
            from .curves import drag_point
            p, _what = drag_point(context, region, rv3d, M0 @ Vector((0.0, 0.0, size)), m0, m1, event.alt, event.ctrl, op._lock,
                                  exclude={name})
            hit = B0.get("end")
            hit = nearest(hit[0], p) if hit else None
            try:
                set_ends(ob, ends(ob)[0], surface_point(hit) if hit else p)
                bind(ob, "end", hit)
            except ValueError:
                pass
        else:
            drag(context, ob, M0, size, B0, key, stage, region, rv3d, m0, m1, button)
        context.area.tag_redraw()
    elif event.type == button and event.value == 'RELEASE':
        return {'FINISHED'} if ob.matrix_world != M0 or length(ob) != size else {'CANCELLED'}
    return {'RUNNING_MODAL'}


def typed(context, text):
    """A position typed while a vector is being made: the end goes there (u v when the end is on a surface)."""
    from .curves import _parse_point
    ob, stage = state(context)
    a, b = ends(ob)
    hit = bound(ob).get("end")
    if wants_uv(context):
        v = text.replace(",", " ").split()
        if len(v) != 2:
            raise ValueError("type two numbers: u v")
        S = _domain(hit[0])
        new = [hit[0]] + [float(x) for x in v]
        if not (S[0] <= new[1] <= S[1] and S[2] <= new[2] <= S[3]):
            raise ValueError("u v is outside the surface (u %g .. %g, v %g .. %g)" % S)
        set_end(context, ob, None, new)
    else:
        set_end(context, ob, _parse_point(text, a if stage == "end" else b))


def wants_uv(context):
    """A typed position is a u v: the end being moved lies on a surface."""
    ob, stage = state(context)
    return ob is not None and stage == "adjust" and bool(bound(ob).get("end"))


def _domain(name):
    from .surftools import surface_world
    S = surface_world(name)
    return float(S[2][S[0]]), float(S[2][-S[0] - 1]), float(S[3][S[1]]), float(S[3][-S[1] - 1])


def prompt_line(context):
    """Alias' prompts while a vector is being made; None when there is none."""
    ob, stage = state(context)
    if ob is None:
        return None
    if stage == "end":
        return "Vector: adjust the manipulator (drag a circle: turn) or pick / enter the end position (x y z)"
    hit = bound(ob).get("end")
    if hit:
        return f"Vector: enter new UV parameters (u={hit[1]:.4f}, v={hit[2]:.4f}) or drag the end; Enter: next vector"
    return "Vector: enter the end's new position (x y z) or drag its handles; Enter: next vector"


class SURFCORE_OT_vector_next(bpy.types.Operator):
    """Next Vector (Alias): this vector is done; the Vector tool waits for the next origin"""
    bl_idname = "surfcore.vector_next"
    bl_label = "Next Vector"
    bl_options = {'UNDO'}

    def execute(self, context):
        if state(context)[0] is None:
            return {'CANCELLED', 'PASS_THROUGH'}
        finish(context.scene)
        _redraw(context)
        return {'FINISHED'}


def draw_settings(context, layout, tool):
    if state(context)[0] is not None:
        layout.operator("surfcore.vector_next")


def _draw_px():
    import math
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None or MODIFY not in ctx.scene:
        return
    tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode, create=False)
    ob, stage = state(ctx)
    if ob is None or tool is None or tool.idname != TOOL:
        return
    L = layout(ob, stage, region, rv3d)
    if L is None:
        return
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')

    def draw(kind, pts, rgba):
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, kind, {"pos": [(p[0], p[1], 0.0) for p in pts]}).draw(sh)

    q = L[("center", None)]
    if stage == "end":
        c = ends(ob)[0]
        w = _units_per_px(region, rv3d, c)
        for i in range(3):                            # dashed quarter circles in the colour of their axis
            e = [Vector([float(j == (i + n) % 3) for j in range(3)]) for n in (1, 2)]
            pts = [_px(region, rv3d, c + (e[0] * math.cos(t) + e[1] * math.sin(t)) * (CIRCLE_PX * w))
                   for t in (math.pi / 2 * j / 31 for j in range(32))]
            if all(p is not None for p in pts):
                draw('LINES', pts, COLORS[i])
    for (kind, i), p in L.items():
        if kind == "circle":
            draw('TRI_FAN', [p + Vector((math.cos(t), math.sin(t))) * 8 for t in (math.pi / 8 * j for j in range(16))],
                 COLORS[i])
        elif kind == "arrow":
            d = (p - q).normalized()
            n = Vector((-d.y, d.x))
            draw('LINES', [q, p], LINE_RGBA)
            draw('TRI_FAN', [p + d * 12, p - d * 12 + n * 8, p - d * 12 - n * 8], COLORS[i])
    draw('TRI_FAN', [q + Vector(v) * 4 for v in ((-1, 0), (0, -1), (1, 0), (0, 1))], LINE_RGBA)
    if stage == "adjust" and bound(ob).get("end"):
        blf.size(0, 13)
        blf.color(0, *LINE_RGBA)
        for (kind, i), p in L.items():
            if kind == "arrow":
                blf.position(0, p.x + 10, p.y + 8, 0)
                blf.draw(0, ("du", "dv")[i])
    gpu.state.blend_set('NONE')


def register():
    bpy.utils.register_class(SURFCORE_OT_vector_next)
    _draw["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if _draw["handler"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw["handler"], 'WINDOW')
        _draw["handler"] = None
    bpy.utils.unregister_class(SURFCORE_OT_vector_next)
