# SPDX-License-Identifier: GPL-3.0-or-later
"""Radius manipulators of Tubular Offset (Alias help, Tubular Offset > manipulators): one or more on the rail, each a rail slider
(a ball on the curve: the position 0 .. 1 where the radius applies) and a radius handle (the tube's cross section there).

- drag the radius handle: the radius; drag the slider: the position;
- click a handle and type a radius (mm) or a position (0 .. 1) + Enter;
- Shift+click on the rail: another manipulator (the radius is variable from the second one on);
- Shift+right click on a manipulator: deleted (one always stays);
- Esc, or starting another tool, ends them.

Each change rewrites the history of everything that run built on the curve (the tube or groove and the offset curves on surface),
rebuilds it (a trimmed gap is cut again) and writes the points into the tool's options (Radius, Radius Points). The law between the
points: tuboffset.radius_law."""

import json
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from .filletradius import DRAG_PX, GUIDE_RGBA, MANIP_RGBA, SEL_RGBA, _per_mm, _poly_dist, _tag_redraw, _to_px

PICK_PX = 10.0
BALL_PX = 6.0
NEAR = 0.005                    # the closest two points come on the rail

_state = {"name": None, "rail": None, "points": None, "sel": None, "typed": "", "drag": None, "handlers": [], "running": False,
          "note": ""}


def _spec(ob):
    from .surftools import BUILD_KEY
    try:
        return json.loads(ob[BUILD_KEY]) if ob is not None and BUILD_KEY in ob else {}
    except ValueError:
        return {}


def is_tubular(ob):
    """A tube, a groove or an offset curve of Tubular Offset (not of Curve & COS Offset) with history."""
    s = _spec(ob)
    return s.get("tool") == "TUBOFF" or s.get("tool") == "TUBOFFCOS" and "measure" not in s


def _points(spec):
    """The radius points of a history; one radius: one manipulator in the middle (where Alias puts it was not recorded)."""
    p = spec.get("radii") or []
    return [(float(s), float(r)) for s, r in p] if len(p) > 1 else [(0.5, float(spec["radius"]))]


def members(ob):
    """What one run built on the same curve: the tube and the offset curves, alike in curve, surface, offsets and radius."""
    key = lambda s: json.dumps([s.get(k) for k in ("curves", "surfaces", "toff", "noff", "tfac", "nfac", "radius", "radii")])
    want = key(_spec(ob))
    return [o for o in bpy.data.objects if is_tubular(o) and key(_spec(o)) == want]


def rail_of(spec, n=129):
    """The rail of a history: positions 0 .. 1 (by arc length), its points, tangents, sides, normals; the section's centre: see `centre`."""
    from . import sc
    from .surftools import curve_world, surface_world
    from .tuboffset import frames_free, frames_on_surface, offsets, on_surface
    crv = curve_world(bpy.data.objects[spec["curves"][0]])
    if spec.get("surfaces"):
        S = surface_world(spec["surfaces"][0])
        fr = frames_on_surface(sc, S, on_surface(sc, crv, S, spec["tol"]), 0.0, n)
    else:
        fr = frames_free(sc, crv, 0.0, n)
    ss, C, T, Sd, N = fr
    return {"s": ss / ss[-1], "p": C, "offsets": lambda r: offsets(spec, r), "t": T, "side": Sd, "n": N,
            "groove": spec.get("kind") == "GROOVE", "flip": bool(spec.get("flip"))}


def at(rail, s, key):
    return np.array([np.interp(s, rail["s"], rail[key][:, i]) for i in range(3)])


def centre(rail, s, r):
    """The centre of the section of radius r at s (Tangent and Normal Offset are parts of the radius)."""
    a, b = rail["offsets"](r)
    return at(rail, s, "p") + a * at(rail, s, "side") + b * at(rail, s, "n")


def handle(rail, s, r):
    """The radius handle at s: the tube's circle of radius r, for a groove the half of it that is built."""
    c, d, n = centre(rail, s, r), at(rail, s, "side"), at(rail, s, "n")
    up = 1.0 if rail["flip"] else -1.0
    a = np.linspace(0.0, math.pi, 33) if rail["groove"] else np.linspace(0.0, 2.0 * math.pi, 49)
    return c + r * (np.cos(a)[:, None] * d + up * np.sin(a)[:, None] * n)


def hit(region, rv3d, mouse):
    """What is under the mouse: ("P", i) a slider, ("R", i) a radius handle, ("G", s) the rail at s, or None."""
    rail, pts = _state["rail"], _state["points"]
    if rail is None or pts is None:
        return None
    best = (PICK_PX, None)
    for i, q in enumerate(_to_px(region, rv3d, [at(rail, s, "p") for s, _r in pts])):
        if q is not None and math.dist(q, mouse) < best[0]:
            best = (math.dist(q, mouse), ("P", i))
    if best[1] is not None:
        return best[1]
    for i, (s, r) in enumerate(pts):
        d = _poly_dist(mouse, _to_px(region, rv3d, handle(rail, s, r)))[0]
        if d < best[0]:
            best = (d, ("R", i))
    if best[1] is not None:
        return best[1]
    d, s = rail_s(region, rv3d, mouse)
    return ("G", s) if d < PICK_PX else None


def rail_s(region, rv3d, mouse):
    """(distance in pixels, position) of the rail's point nearest the mouse."""
    rail = _state["rail"]
    d, k, t = _poly_dist(mouse, _to_px(region, rv3d, rail["p"]))
    if k < 0:
        return float("inf"), None
    return d, float(rail["s"][k] + t * (rail["s"][k + 1] - rail["s"][k]))


def section_distance(region, rv3d, mouse, s, r):
    """How far from the centre of the section of radius r at s the mouse is in the section's plane; None when the plane is seen edge-on."""
    from . import viewmath
    o = np.array(viewmath.region_2d_to_origin_3d(region, rv3d, mouse), dtype=float)
    v = np.array(viewmath.region_2d_to_vector_3d(region, rv3d, mouse), dtype=float)
    c, t = centre(_state["rail"], s, r), at(_state["rail"], s, "t")
    t /= np.linalg.norm(t)
    den = float(v @ t) / float(np.linalg.norm(v))
    if abs(den) < 0.1:
        return None
    return float(np.linalg.norm(o + v * (float((c - o) @ t) / float(v @ t)) - c))


# --------------------------------------------------------------------------- drawing

def _draw_view():
    rail, pts = _state["rail"], _state["points"]
    if not _state["running"] or rail is None or pts is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])

    def strip(P, rgba, width):
        sh.uniform_float("lineWidth", width)
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in P]}).draw(sh)
    strip(rail["p"], GUIDE_RGBA, 2.0)
    for i, (s, r) in enumerate(pts):
        strip(handle(rail, s, r), SEL_RGBA if _state["sel"] == ("R", i) else MANIP_RGBA, 3.0)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    rail, pts, ctx = _state["rail"], _state["points"], bpy.context
    if not _state["running"] or rail is None or pts is None or ctx.region is None or ctx.region_data is None:
        return
    per_mm, sel, font = _per_mm(ctx), _state["sel"], 0
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    blf.size(font, 13)
    for i, (s, r) in enumerate(pts):
        ball, top = _to_px(ctx.region, ctx.region_data, [at(rail, s, "p"), handle(rail, s, r)[8]])
        if ball is not None:
            ring = [(ball[0] + BALL_PX * math.cos(a), ball[1] + BALL_PX * math.sin(a)) for a in np.linspace(0.0, 2.0 * math.pi, 17)]
            sh.uniform_float("color", SEL_RGBA if sel == ("P", i) else MANIP_RGBA)
            batch_for_shader(sh, 'TRIS', {"pos": [p for a, b in zip(ring, ring[1:]) for p in (ball, a, b)]}).draw(sh)
        for q, kind, txt in ((top, "R", f"R {r / per_mm:.4g}"), (ball, "P", f"{s:.3f}")):
            if q is None:
                continue
            on = sel == (kind, i)
            blf.color(font, *(SEL_RGBA if on else MANIP_RGBA))
            blf.position(font, q[0] + 9, q[1] + 7, 0)
            blf.draw(font, f"{_state['typed']}_" if on and _state["typed"] else txt)


# --------------------------------------------------------------------------- applying a change

def _write_operator_options(context, spec, pts):
    """The points as the options of the last Tubular Offset (if it built these, on one curve), for its window and a redo."""
    from .floatopts import accept_values
    from .tuboffset import points_text
    ops = context.window_manager.operators
    if not ops or ops[-1].bl_idname != "SURFCORE_OT_tube":
        return
    p = ops[-1].properties
    try:
        crvs = [n for n in json.loads(p.sc_inputs or "[]") if "sc_curve" in bpy.data.objects.get(n, {})]
    except ValueError:
        return
    if crvs != spec["curves"][:1]:
        return
    p.radius, p.radius_points = pts[0][1], points_text(pts, context.scene)
    accept_values(context.window_manager)           # written by code: no redo


def apply_points(context, pts):
    """The tube and the offset curves built again with these radius points. False (and everything as before) when that fails."""
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    from .tuboffset import update_offset_cos
    ob = bpy.data.objects.get(_state["name"] or "")
    if ob is None:
        return False
    obs, pts = members(ob), sorted(pts)
    old = {o.name: o[BUILD_KEY] for o in obs}

    def build(o, spec):
        if spec["tool"] == "TUBOFF":
            make_or_update(o, spec, o.name, o.users_collection)
        else:
            update_offset_cos(o, spec)
            o[BUILD_KEY] = json.dumps(spec)
    try:
        for o in obs:
            spec = json.loads(old[o.name])
            spec["radius"] = float(pts[0][1])
            spec.pop("radii", None)
            if len(pts) > 1:
                spec["radii"] = [[float(s), float(r)] for s, r in pts]
            build(o, spec)
    except (ValueError, np.linalg.LinAlgError) as e:
        for o in obs:
            o[BUILD_KEY] = old[o.name]
        update_builds_using([], build=[o.name for o in obs])
        _state["note"], _state["points"] = f"not changed: {e}", _points(json.loads(old[ob.name]))
        return False
    update_builds_using([], build=[o.name for o in obs])        # what follows them, and later cuts on the same surface
    _state["points"], _state["note"] = pts, ""
    _write_operator_options(context, _spec(ob), pts)
    return True


def load(name):
    """Take the tube (or offset curve) `name` as the one the manipulators edit."""
    ob = bpy.data.objects.get(name)
    if not is_tubular(ob):
        return False
    spec = _spec(ob)
    if any(bpy.data.objects.get(n) is None for n in spec["curves"][:1] + spec["surfaces"][:1]):
        return False
    _state.update(name=name, points=_points(spec), rail=rail_of(spec), sel=None, typed="", drag=None, note="")
    return True


# --------------------------------------------------------------------------- the modal operator

STATUS = ("Tubular Offset: drag a section for its radius, a ball for its position, or click one and type a value + Enter; "
          "Shift+click on the curve adds a radius manipulator, Shift+right click deletes one; Esc: done")
_KEYS = {**{k: str(i) for i, k in enumerate(("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"))},
         **{f"NUMPAD_{i}": str(i) for i in range(10)}, "PERIOD": ".", "NUMPAD_PERIOD": "."}


class SURFCORE_OT_tube_radius(bpy.types.Operator):
    """Radius manipulators of Tubular Offset (Alias): add, drag, type and delete radii along the curve"""
    bl_idname = "surfcore.tube_radius"
    bl_label = "Tubular Offset Radius"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps Tubular Offset
    tube: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        try:
            ok = load(self.tube)
        except ValueError as e:
            self.report({'WARNING'}, f"Tubular Offset: {e}")
            ok = False
        if not ok:
            return {'CANCELLED'}
        if _state["running"]:                 # already on: they have this tube now
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)        # another tool chosen: they go at once (not after its prompt is up)
        if not _state["handlers"]:
            _state["handlers"] = [
                bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW'),
                bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')]
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        from .prompts import set_status
        extra = f"   typing: {_state['typed']}" if _state["typed"] else ""
        set_status(context, STATUS + extra + (f"   ({_state['note']})" if _state["note"] else ""))
        _tag_redraw(context)

    def _end(self, context):
        from .prompts import set_status
        _state.update(running=False, sel=None, typed="", drag=None)
        _remove_handlers()
        set_status(context, None)
        _tag_redraw(context)

    def _alive(self, context):
        from . import prompts
        ob = bpy.data.objects.get(_state["name"] or "")
        if not is_tubular(ob) or getattr(self, "_sid", None) != prompts._session["id"]:     # gone, or another tool was started
            return False
        sel = {o.name for o in context.selected_objects}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and o.parent}
        return ob.name in sel

    def modal(self, context, event):
        from .prompts import _viewport_at
        if not _state["running"]:
            return {'CANCELLED'}
        if not self._alive(context):
            self._end(context)
            return {'CANCELLED'}
        where = _viewport_at(context, event)
        if _state["drag"] is not None:
            return self._dragging(context, event, where)
        press = event.value == 'PRESS'
        if press and event.type == 'ESC':
            if _state["typed"]:
                _state["typed"] = ""
                self._status(context)
                return {'RUNNING_MODAL'}
            self._end(context)
            return {'FINISHED'}
        if press and _state["sel"] is not None and self._typing(context, event):
            return {'RUNNING_MODAL'}
        if where is None or not press or event.alt or event.ctrl or event.type not in {'LEFTMOUSE', 'RIGHTMOUSE'}:
            return {'PASS_THROUGH'}
        _win, area, region = where
        rv3d, mouse = region.data, (event.mouse_x - region.x, event.mouse_y - region.y)
        h = hit(region, rv3d, mouse)
        pts = list(_state["points"])
        if event.type == 'RIGHTMOUSE':
            if not event.shift or h is None or h[0] == "G":
                return {'PASS_THROUGH'}
            if len(pts) > 1:
                del pts[h[1]]
                _state["sel"], _state["typed"] = None, ""
                apply_points(context, pts)
            else:
                _state["note"] = "one radius manipulator stays"
        elif event.shift:
            s = rail_s(region, rv3d, mouse)
            if h is None and s[0] >= PICK_PX or s[1] is None:
                return {'PASS_THROUGH'}
            if s[0] < PICK_PX and all(abs(s[1] - p[0]) >= NEAR for p in pts):
                from .tuboffset import radius_law
                new = (s[1], float(radius_law(pts)(s[1])))          # with the radius there: the shape is kept or nearly so
                pts = sorted(pts + [new])
                _state["sel"], _state["typed"] = ("R", pts.index(new)), ""
                apply_points(context, pts)
        elif h is None or h[0] == "G":
            if _state["sel"] is not None:
                _state["sel"], _state["typed"] = None, ""
                _tag_redraw(context)
            return {'PASS_THROUGH'}
        else:                                       # active; a drag changes it
            i = h[1]
            _state["sel"], _state["typed"] = h, ""
            _state["drag"] = {"kind": h[0], "i": i, "from": mouse, "r": pts[i][1], "moved": False, "pane": region,
                              "d": section_distance(region, rv3d, mouse, *pts[i])}
        self._status(context)
        return {'RUNNING_MODAL'}

    def _dragging(self, context, event, where):
        from .prompts import drag_pane
        d, pts = _state["drag"], list(_state["points"])
        i = d["i"]
        if event.type == 'MOUSEMOVE' and where is not None:
            region = drag_pane(d, where[2])
            rv3d, mouse = region.data, (event.mouse_x - region.x, event.mouse_y - region.y)
            d["moved"] = d["moved"] or math.dist(mouse, d["from"]) > 2
            if d["moved"]:
                pts[i] = dragged(region, rv3d, mouse, d, pts)
                _state["points"] = pts
                _tag_redraw(context)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply_points(context, pts)
            self._status(context)
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
        """Typed values for the active handle. True: the key was used."""
        if event.ctrl or event.alt:
            return False
        if event.type in _KEYS:
            _state["typed"] += _KEYS[event.type]
        elif event.type == 'BACK_SPACE' and _state["typed"]:
            _state["typed"] = _state["typed"][:-1]
        elif event.type in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
            text, _state["typed"] = _state["typed"], ""
            apply_typed(context, text)
        else:
            return False
        self._status(context)
        return True


def _between(pts, i, s):
    """The position s of point i kept between its neighbours and on the rail."""
    lo = pts[i - 1][0] + NEAR if i > 0 else 0.0
    hi = pts[i + 1][0] - NEAR if i < len(pts) - 1 else 1.0
    return min(max(s, lo), hi)


def dragged(region, rv3d, mouse, d, pts):
    """The radius point of the drag `d` with the mouse here: the radius by how far the mouse went from the section's centre, in its
    plane (seen edge-on: by the way to the right); the position by the rail's nearest point."""
    s, r = pts[d["i"]]
    if d["kind"] == "P":
        new = rail_s(region, rv3d, mouse)[1]
        return (s if new is None else _between(pts, d["i"], new), r)
    now = section_distance(region, rv3d, mouse, s, d["r"]) if d["d"] is not None else None
    if now is None:
        return s, d["r"] * math.exp((mouse[0] - d["from"][0]) / DRAG_PX)
    return s, max(d["r"] + now - d["d"], 1e-3 * d["r"])


def apply_typed(context, text):
    """A typed value for the active handle: the radius in mm or the position."""
    (kind, i), pts = _state["sel"], list(_state["points"])
    try:
        x = float(text)
    except ValueError:
        _state["note"] = f"not a number: {text}"
        return False
    if kind == "R":
        if x <= 0.0:
            _state["note"] = "the radius must be positive"
            return False
        pts[i] = (pts[i][0], x * _per_mm(context))
    else:
        if abs(_between(pts, i, x) - x) > 1e-9:
            _state["note"] = "the position must lie between its neighbours, in 0 .. 1"
            return False
        pts[i] = (x, pts[i][1])
    return apply_points(context, pts)


def start(name):
    """Start the manipulators on the tube `name` (from a timer, after the operator returned)."""
    from .history import _view_override
    over = _view_override(bpy.context)
    if over is not None:
        with over:
            try:
                bpy.ops.surfcore.tube_radius('INVOKE_DEFAULT', tube=name)
            except RuntimeError as e:
                print(f"surfcore: Tubular Offset's manipulators: {e}")


def start_later(name):
    bpy.app.timers.register(lambda: start(name), first_interval=0.05)


def _remove_handlers():
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


CLASSES = (SURFCORE_OT_tube_radius,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    _state["running"] = False
    _remove_handlers()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
