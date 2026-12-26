# SPDX-License-Identifier: GPL-3.0-or-later
"""Feature Modifier's vector in the view: the Manip vector's manipulator and Create Vector (Alias 2027's help, Surface Tool
Common Parameters > Axis and Vector Options; NOT compared with Alias, the help gives no sizes or mouse buttons):

- "Click an axis line to set the pull direction." (X, Y, Z: the lines through the manipulator's centre);
- "Click the pull direction arrow to reverse its direction.";
- "Click one of the arcs, then drag the mouse left and right to change the pull direction." (turned about that arc's axis,
  0.25 degree per pixel as the construction plane's circles);
- "Click the free rotation handle to rotate freely in all directions." (here the ball at the arrow's tip: left / right turns
  about the view's up axis, up / down about its right axis, 0.25 degree per pixel);
- "Click an existing reference vector to align the manipulator with it." (then Picked);
- Manip: "This option is selected automatically when you manually modify a manipulator in the view.";
- Create Vector: "create a vector by selecting two points, or select an existing vector, followed by the 'Accept' button"
  (here: two clicks, on a surface where one is under the mouse, else in the plane through the centre facing the view;
  Enter accepts, then Picked with the new construction vector).

The manipulator sits at the middle of the source reference, 80 pixels long. Every change rewrites the history of all copies
of the run (vector, dir, picked_vector) and builds them again. `step` and the hit tests need no window.
"""
import json
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

SIZE_PX = 80.0              # the axis lines' length (the arrow 1.5 times, the arcs' radius 0.6 times)
PICK_PX = 8.0
DEG_PER_PX = 0.25
AXES = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
AXIS_RGBA = ((0.85, 0.05, 0.05, 1.0), (0.05, 0.6, 0.05, 1.0), (0.1, 0.15, 1.0, 1.0))
ARROW_RGBA = (1.0, 0.85, 0.1, 1.0)
CREATE_RGBA = (1.0, 1.0, 1.0, 1.0)

_state = {"name": None, "origin": None, "dir": None, "vector": None, "drag": None, "create": False, "pts": [],
          "handlers": [], "running": False, "note": ""}


def _spec(ob):
    from .surftools import BUILD_KEY
    try:
        return json.loads(ob[BUILD_KEY]) if ob is not None and BUILD_KEY in ob else {}
    except ValueError:
        return {}


def is_feature(ob):
    """A copy of Feature Modifier with history and a single vector (not Normal)."""
    s = _spec(ob)
    return s.get("tool") in ("FEATUREMOD", "FEATUREMOD_CURVE") and s.get("vector", "NORMAL") != "NORMAL"


def members(ob):
    """All copies of the same run: the same feature, source reference and options (one per target and source)."""
    key = lambda s: json.dumps({k: v for k, v in s.items() if k not in ("own", "target", "surfaces", "curves")}, sort_keys=True)
    want = key(_spec(ob))
    return [o for o in bpy.data.objects if _spec(o).get("tool") in ("FEATUREMOD", "FEATUREMOD_CURVE") and key(_spec(o)) == want]


def direction(spec):
    from .featuremod import VECTORS
    v = spec.get("vector", "NORMAL")
    if v in VECTORS:
        return np.array(VECTORS[v])
    if v == "PICKED":
        from .curveedit import picked_vector_axis
        try:
            return np.array(picked_vector_axis(spec.get("picked_vector")))
        except ValueError:
            pass
    d = np.asarray(spec.get("dir") or (0.0, 0.0, -1.0), dtype=np.float64)
    return d / max(np.linalg.norm(d), 1e-300)


def origin(spec):
    """The middle of the source reference (surface or curve)."""
    from .featuremod import reference, target_world
    R = reference(target_world(spec["reference"]))
    if getattr(R, "is_curve", False):
        return R.frame(float(np.interp(0.5 * R.L, R.cum, R.ts)))[0]
    return R.frame(R.u(0.5), R.v(0.5))[0]


def load(name, create=False):
    ob = bpy.data.objects.get(name)
    s = _spec(ob)
    if s.get("tool") not in ("FEATUREMOD", "FEATUREMOD_CURVE"):
        return False
    _state.update(name=name, origin=np.asarray(origin(s), dtype=np.float64), dir=direction(s), vector=s.get("vector", "NORMAL"),
                  drag=None, create=bool(create), pts=[], note="")
    return True


# --------------------------------------------------------------------------- the handles

def _px(region, rv3d, p):
    from .viewmath import location_3d_to_region_2d
    q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
    return None if q is None else np.array((q.x, q.y))


def _per_px(region, rv3d, p):
    from .viewmath import region_2d_to_location_3d
    q = _px(region, rv3d, p)
    if q is None:
        return None
    a = region_2d_to_location_3d(region, rv3d, tuple(q), Vector(tuple(p)))
    b = region_2d_to_location_3d(region, rv3d, (q[0] + 100.0, q[1]), Vector(tuple(p)))
    return (b - a).length / 100.0


def layout(region, rv3d):
    """The handles in the world: {"axis": [3 segments], "arrow": segment, "tip": point, "arc": [3 polylines]}."""
    O, d = _state["origin"], _state["dir"]
    if O is None or d is None:
        return None
    u = _per_px(region, rv3d, O)
    if u is None:
        return None
    L = SIZE_PX * u
    arcs = []
    for a in AXES:
        a = np.array(a)
        e1 = np.cross(a, (0.0, 0.0, 1.0) if abs(a[2]) < 0.9 else (1.0, 0.0, 0.0))
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(a, e1)
        arcs.append([O + 0.6 * L * (math.cos(t) * e1 + math.sin(t) * e2) for t in np.linspace(0, 2 * math.pi, 33)])
    return {"axis": [(O, O + L * np.array(a)) for a in AXES], "arrow": (O, O + 1.5 * L * d), "tip": O + 1.5 * L * d,
            "arc": arcs, "len": L}


def _seg(m, a, b):
    d = b - a
    t = max(0.0, min(1.0, float(np.dot(m - a, d) / np.dot(d, d)))) if np.dot(d, d) > 0 else 0.0
    return float(np.linalg.norm(a + t * d - m))


def _poly(region, rv3d, m, P):
    q = [_px(region, rv3d, p) for p in P]
    return min((_seg(m, a, b) for a, b in zip(q, q[1:]) if a is not None and b is not None), default=1e9)


def hit(region, rv3d, mouse):
    """("TIP",), ("ARROW",), ("ARC", i), ("AXIS", i), ("VECTOR", name) under the mouse, or None."""
    L = layout(region, rv3d)
    if L is None:
        return None
    m = np.asarray(mouse, dtype=np.float64)
    t = _px(region, rv3d, L["tip"])
    if t is not None and np.linalg.norm(t - m) < PICK_PX:
        return ("TIP",)
    if _poly(region, rv3d, m, L["arrow"]) < PICK_PX:
        return ("ARROW",)
    best = None
    for kind, group in (("ARC", L["arc"]), ("AXIS", L["axis"])):
        for i, P in enumerate(group):
            d = _poly(region, rv3d, m, P)
            if d < PICK_PX and (best is None or d < best[0]):
                best = (d, (kind, i))
        if best is not None:
            return best[1]
    from .vecman import ends
    for ob in bpy.data.objects:
        if ob.get("sc_construction") == "VECTOR" and ob.visible_get():
            a, b = ends(ob)
            d = _poly(region, rv3d, m, [np.array(a), np.array(b)])
            if d < PICK_PX and (best is None or d < best[0]):
                best = (d, ("VECTOR", ob.name))
    return None if best is None else best[1]


def _turn(d, axis, deg):
    """d turned about axis (Rodrigues, in double precision)."""
    k = np.asarray(axis, dtype=np.float64)
    k = k / max(np.linalg.norm(k), 1e-300)
    d = np.asarray(d, dtype=np.float64)
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return d * c + np.cross(k, d) * s + k * float(np.dot(k, d)) * (1.0 - c)


def dragged(region, rv3d, drag, mouse):
    """The pull direction for a drag of an arc (about its axis by the way left / right) or of the tip (freely)."""
    dx, dy = mouse[0] - drag["from"][0], mouse[1] - drag["from"][1]
    d = drag["dir"]
    if drag["key"][0] == "ARC":
        return _turn(d, AXES[drag["key"][1]], dx * DEG_PER_PX)
    R = np.array(rv3d.view_matrix.to_3x3())     # rows: the view's right, up, back
    d = _turn(d, R[1], dx * DEG_PER_PX)
    return _turn(d, R[0], -dy * DEG_PER_PX)


def point_at(context, region, rv3d, mouse):
    """Create Vector's point: on a surface under the mouse, else in the plane through the centre facing the view."""
    from .viewmath import region_2d_to_location_3d, region_2d_to_origin_3d, region_2d_to_vector_3d
    try:
        from .borders import scene_ray_cast
        o, v = region_2d_to_origin_3d(region, rv3d, mouse), region_2d_to_vector_3d(region, rv3d, mouse)
        r = scene_ray_cast(context, context.evaluated_depsgraph_get(), o, v)
        if r[0]:
            return np.array(r[1], dtype=np.float64)       # (a display mesh: single precision)
    except (AttributeError, TypeError, RuntimeError):
        pass
    return np.array(region_2d_to_location_3d(region, rv3d, mouse, Vector(tuple(_state["origin"]))))


# --------------------------------------------------------------------------- applying a change

def apply(context, vector, d=None, picked=""):
    """Every copy of the run built again with this vector. False (and the copies as before) when that fails."""
    from .featuremod import update_curve
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    ob = bpy.data.objects.get(_state["name"] or "")
    if ob is None:
        return False
    obs = members(ob)
    old = {o.name: o[BUILD_KEY] for o in obs}
    try:
        for o in obs:
            spec = json.loads(old[o.name])
            spec["vector"] = vector
            spec.pop("picked_vector", None)
            spec.pop("dir", None)
            if vector in ("MANIP", "VIEW", "PICKED") and d is not None:
                spec["dir"] = [float(x) for x in d]
            if vector == "PICKED":
                spec["picked_vector"] = picked
            if spec["tool"] == "FEATUREMOD":
                make_or_update(o, spec, o.name, o.users_collection)
            else:
                update_curve(o, spec)
                o[BUILD_KEY] = json.dumps(spec)
    except (ValueError, np.linalg.LinAlgError) as e:
        for o in obs:
            o[BUILD_KEY] = old[o.name]
        update_builds_using([], build=[o.name for o in obs])
        _state["note"] = f"not changed: {e}"
        return False
    update_builds_using([], build=[o.name for o in obs])
    _state.update(vector=vector, dir=np.asarray(d if d is not None else direction(_spec(ob)), dtype=np.float64), note="")
    _write_operator_options(context, vector, _state["dir"], picked)
    return True


def _write_operator_options(context, vector, d, picked):
    """The vector as the options of the last Feature Modifier, for its window and a redo."""
    ops = context.window_manager.operators if context.window_manager else []
    if not ops or ops[-1].bl_idname != "SURFCORE_OT_feature_modifier":
        return
    from .floatopts import accept_values
    p = ops[-1].properties
    p.vector = vector
    if vector == "MANIP":
        p.sc_manip = tuple(map(float, d))
    if vector == "PICKED":
        p.picked_vector = picked
    accept_values(context.window_manager)


def accept(context):
    """Create Vector's Accept: the two points as a construction vector, then Picked."""
    from .construct import build
    a, b = _state["pts"][:2]
    if np.linalg.norm(b - a) <= 0:
        _state["note"] = "the two points are the same"
        return False
    v = build(context, "VECTOR", [tuple(a), tuple(b)])
    _state.update(create=False, pts=[])
    return apply(context, "PICKED", (b - a) / np.linalg.norm(b - a), v.name)


def step(context, kind, value, mouse, region, rv3d, shift=False, ctrl=False, alt=False):
    """One event (Blender's event type and value; mouse in the region, None outside a 3D view): 'USED', 'PASS' or 'END'."""
    drag = _state["drag"]
    if drag is not None:
        if kind == 'MOUSEMOVE' and mouse is not None:
            drag["moved"] = drag["moved"] or math.dist(mouse, drag["from"]) > 2
            if drag["moved"]:
                _state["dir"] = dragged(region, rv3d, drag, mouse)
            return 'USED'
        if kind == 'LEFTMOUSE' and value == 'RELEASE':
            _state["drag"] = None
            if drag["moved"]:
                apply(context, "MANIP", _state["dir"])
            return 'USED'
        return 'USED'
    if value != 'PRESS' or ctrl or alt:
        return 'PASS'
    if kind == 'ESC':
        if _state["create"]:
            _state.update(create=False, pts=[])
            return 'USED'
        return 'END'
    if kind in {'RET', 'NUMPAD_ENTER'}:
        if _state["create"] and len(_state["pts"]) >= 2:
            accept(context)
            return 'USED'
        return 'END'
    if kind != 'LEFTMOUSE' or shift or mouse is None:
        return 'PASS'
    h = hit(region, rv3d, mouse)
    if _state["create"]:
        if h is not None and h[0] == "VECTOR":          # "or select an existing vector"
            from .vecman import ends
            a, b = ends(bpy.data.objects[h[1]])
            _state["pts"] = [np.array(a), np.array(b)]
        else:
            _state["pts"] = (_state["pts"] + [point_at(context, region, rv3d, mouse)])[-2:]
        return 'USED'
    if h is None:
        return 'PASS'
    if h[0] == "AXIS":
        apply(context, "XYZ"[h[1]], AXES[h[1]])
    elif h[0] == "ARROW":
        apply(context, "MANIP", -_state["dir"])
    elif h[0] == "VECTOR":
        from .curveedit import picked_vector_axis
        apply(context, "PICKED", picked_vector_axis(h[1]), h[1])
    else:
        _state["drag"] = {"key": h, "from": tuple(mouse), "dir": np.array(_state["dir"]), "moved": False}
    return 'USED'


# --------------------------------------------------------------------------- drawing and the modal operator

def _draw_view():
    if not _state["running"]:
        return
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    L = layout(region, rv3d) if region is not None and rv3d is not None else None
    if L is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])

    def strip(P, rgba, width):
        sh.uniform_float("lineWidth", width)
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in P]}).draw(sh)
    for i in range(3):
        strip(L["axis"][i], AXIS_RGBA[i], 2.0)
        strip(L["arc"][i], AXIS_RGBA[i], 1.5)
    strip(L["arrow"], ARROW_RGBA, 3.0)
    t, n = L["tip"], 0.06 * L["len"]
    strip([t + n * np.array(a) * s for a in AXES for s in (-1, 1)], ARROW_RGBA, 4.0)
    if _state["create"] and _state["pts"]:
        P = _state["pts"]
        strip(P if len(P) > 1 else [P[0], P[0] + 1e-9], CREATE_RGBA, 3.0)
    gpu.state.blend_set('NONE')


STATUS = ("Feature Modifier vector: click an axis line, the arrow (reverse), an arc and drag left / right, the ball at the tip "
          "(free rotation) or a construction vector; Esc: done")
CREATE = "Feature Modifier: Create Vector: click two points (or a construction vector), then Enter: Accept; Esc: cancel"


class SURFCORE_OT_feature_vector(bpy.types.Operator):
    """Feature Modifier's vector manipulator (Alias' Manip) and Create Vector in the view"""
    bl_idname = "surfcore.feature_vector"
    bl_label = "Feature Modifier Vector"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps Feature Modifier
    copy: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    create: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        try:
            ok = load(self.copy, self.create)
        except (ValueError, KeyError) as e:
            self.report({'WARNING'}, f"Feature Modifier: {e}")
            ok = False
        if not ok:
            return {'CANCELLED'}
        if _state["running"]:
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)
        if not _state["handlers"]:
            _state["handlers"] = [bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')]
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        from .filletradius import _tag_redraw
        from .prompts import set_status
        set_status(context, (CREATE if _state["create"] else STATUS) + (f"   ({_state['note']})" if _state["note"] else ""))
        _tag_redraw(context)

    def _end(self, context):
        from .filletradius import _tag_redraw
        from .prompts import set_status
        _state.update(running=False, drag=None, create=False, pts=[])
        _remove_handlers()
        set_status(context, None)
        _tag_redraw(context)

    def modal(self, context, event):
        from . import prompts
        if not _state["running"]:
            return {'CANCELLED'}
        if bpy.data.objects.get(_state["name"] or "") is None or getattr(self, "_sid", None) != prompts._session["id"]:
            self._end(context)
            return {'CANCELLED'}
        where = prompts._viewport_at(context, event)
        region = rv3d = mouse = None
        if where is not None:
            region = where[2] if _state["drag"] is None else prompts.drag_pane(_state["drag"], where[2])
            rv3d, mouse = region.data, (event.mouse_x - region.x, event.mouse_y - region.y)
        if where is None and _state["drag"] is None:
            return {'PASS_THROUGH'}
        r = step(context, event.type, event.value, mouse, region, rv3d, event.shift, event.ctrl, event.alt)
        if r == 'END':
            self._end(context)
            return {'FINISHED'}
        if r == 'USED':
            if _state["drag"] is not None:
                prompts.drag_pane(_state["drag"], region)
            self._status(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}


def start(name, create=False):
    from .history import _view_override
    over = _view_override(bpy.context)
    if over is not None:
        with over:
            try:
                bpy.ops.surfcore.feature_vector('INVOKE_DEFAULT', copy=name, create=create)
            except RuntimeError as e:
                print(f"surfcore: Feature Modifier's vector manipulator: {e}")


def start_later(name, create=False):
    bpy.app.timers.register(lambda: start(name, create), first_interval=0.05)


def _remove_handlers():
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


CLASSES = (SURFCORE_OT_feature_vector,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    _state["running"] = False
    _remove_handlers()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
