# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile's in-canvas manipulators (Alias 2027 help, Profile Sweep; compared in Alias 2027.1 on 2026-12-16,
alias_check/PROFILE_2027.md).

After a single profile is swept (Profile Orientation Natural), copies of the profile (green) stand along the rail,
each with a manipulator:

- dot, or the rectangular frame: drag moves it along the rail; Shift+click the dot removes it (the last one stays);
- blue arc (its arrows or the circle in its middle): drag turns the profile about the rail;
- red square: scales along the line from the profile's start to its farthest point;
- green squares: scale across it;
- blue squares (the corners): scale both ways;
- click on the rail: one more manipulator there, with the plain profile (scale 1, 0 degrees), as Alias.

A picked handle (white) also takes a typed value + Enter: the position (0 .. 1), the angle (degrees) or the scale.
Esc, or starting another tool, ends them; Query Edit on the surface brings them back.

The manipulators are kept in the surface's history ("manips", see surftools.manip_stations) and in the Profile
operator's options, so the options window and a redo keep them. Transition type blends between them.
"""

import json
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

PICK_PX = 9.0                  # how near (pixels) the mouse must be to a handle
SIDE_PX = 36.0                 # the frame's smallest side
ARC_PX = 60.0                  # half the arc's length
BLUE = (0.25, 0.5, 1.0, 1.0)
RED = (1.0, 0.2, 0.15, 1.0)
GREEN = (0.2, 0.85, 0.25, 1.0)
DOT = (1.0, 0.85, 0.1, 1.0)
PICKED = (1.0, 1.0, 1.0, 1.0)
FRAME = (0.7, 0.7, 0.7, 0.6)
ALONG = 161                    # points of the rail for drawing and picking
KEYS = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6", 'SEVEN': "7",
        'EIGHT': "8", 'NINE': "9", 'PERIOD': ".", 'MINUS': "-", 'NUMPAD_0': "0", 'NUMPAD_1': "1", 'NUMPAD_2': "2",
        'NUMPAD_3': "3", 'NUMPAD_4': "4", 'NUMPAD_5': "5", 'NUMPAD_6': "6", 'NUMPAD_7': "7", 'NUMPAD_8': "8",
        'NUMPAD_9': "9", 'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-"}
KINDS = {"DOT": "position", "ARC": "rotation", "S1": "scale", "S2": "scale", "BOTH": "scale"}

_state = {"names": [], "rail": None, "manips": None, "sel": None, "typed": "", "drag": None, "handlers": [],
          "running": False, "note": ""}


# --------------------------------------------------------------------------- the sweep's data

def _spec(ob):
    from .history import history_spec
    return history_spec(ob)


def is_profile(ob):
    """A Profile surface the manipulators can change: Natural, one profile set, plain (not rational) curves."""
    spec = _spec(ob)
    return bool(spec) and spec.get("tool") == "PROFILE" and spec.get("rule") == "ALIAS2027B" \
        and spec.get("sets", 1) == 1 and "orientation" not in spec


def siblings(ob):
    """The surfaces of the same sweep (one per profile and path curve)."""
    mine = {k: v for k, v in _spec(ob).items() if k != "piece"}
    out = []
    for o in bpy.data.objects:
        if o == ob:
            out.append(o.name)
        elif is_profile(o) and {k: v for k, v in _spec(o).items() if k != "piece"} == mine:
            out.append(o.name)
    return out


class Rail:
    """The joined profile and rail of a Profile spec with what the manipulators need along the rail."""

    def __init__(self, spec):
        from . import sc
        from . import surftools as st
        self.sc, self.st = sc, st
        cs = [st.curve_world(bpy.data.objects[n]) for n in spec["curves"]]
        n = spec.get("profiles", 1)
        prof, _pj = st._join_chain(sc, cs[:n])
        self.path, _qj = st._path_chain(sc, cs[n:])
        if prof[3] is not None or self.path[3] is not None:
            raise ValueError("no manipulators on rational curves")
        self.frame = spec.get("frame", "RADIAL")
        self.kind = spec.get("transition", "GLOBAL")
        deg, kn = self.path[0], self.path[1]
        self.ta, self.tb = float(kn[deg]), float(kn[-deg - 1])
        self.anchor = (st._profile_anchor(sc, prof, self.path) - self.ta) / (self.tb - self.ta)
        self.prof = st._profile_on_path_start(sc, prof, self.path, self.frame)
        self.at = st.natural_frames(sc, self.path, self.frame)
        pk = self.prof[1]
        us = np.linspace(pk[self.prof[0]], pk[-self.prof[0] - 1], 65)
        x0, _t, f0 = self.at(self.ta)
        self.local = (np.array([sc.curve_eval(self.prof, float(u), 0)[0] for u in us], float) - x0) @ f0
        self.k = st.manip_axis(self.local[:, 1:])
        q = np.array([-self.k[1], self.k[0]])
        P = np.column_stack([self.local[:, 1:] @ self.k, self.local[:, 1:] @ q])
        self.box = P.min(axis=0), P.max(axis=0)            # the profile's box along and across the axis
        self.fs = np.linspace(0.0, 1.0, ALONG)
        self.line = np.array([sc.curve_eval(self.path, float(self.t(f)), 0)[0] for f in self.fs], float)

    def t(self, f):
        return self.ta + f * (self.tb - self.ta)

    def axes(self, m):
        """The manipulator's point, rail tangent and its two axes in the world (turned with the rotation)."""
        x, tg, F = self.at(self.t(m[0]))
        k = self.k
        c, s = math.cos(math.radians(m[3])), math.sin(math.radians(m[3]))
        e1 = F[:, 1] * k[0] + F[:, 2] * k[1]
        e2 = -F[:, 1] * k[1] + F[:, 2] * k[0]
        return x, tg, c * e1 + s * e2, -s * e1 + c * e2, (e1, e2)

    def copy_at(self, m):
        """The profile's copy at the manipulator (points)."""
        x, tg, a1, a2, (e1, e2) = self.axes(m)
        F = self.at(self.t(m[0]))[2]
        P = self.local[:, 1:] @ np.vstack([F[:, 1], F[:, 2]])
        return x + np.outer(self.local[:, 0], F[:, 0]) + m[1] * np.outer(P @ e1, a1) + m[2] * np.outer(P @ e2, a2)


# --------------------------------------------------------------------------- the handles on the screen

def _to_px(region, rv3d, P):
    from .viewmath import location_3d_to_region_2d
    from mathutils import Vector
    out = []
    for p in P:
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
        out.append(None if q is None else (q.x, q.y))
    return out


def _px_size(region, rv3d, x):
    """World length of one pixel at x."""
    from .viewmath import region_2d_to_location_3d
    from mathutils import Vector
    a = region_2d_to_location_3d(region, rv3d, (region.width / 2, region.height / 2), Vector(tuple(map(float, x))))
    b = region_2d_to_location_3d(region, rv3d, (region.width / 2 + 10, region.height / 2), Vector(tuple(map(float, x))))
    return max((b - a).length / 10.0, 1e-12)


def handles(m, px):
    """A manipulator's handles in the world for a pixel size px: {"DOT": point, "S1": [point], "S2": 2 points,
    "BOTH": 4 corners, "FRAME": closed loop, "ARC": points, "KNOB": the arc's middle}. The frame is the box around
    the profile's copy, the red square on its far side, the green ones beside, the arc through its middle."""
    rail = _state["rail"]
    x, _tg, a1, a2, _e = rail.axes(m)
    lo, hi = (np.array(b, float) * np.array([m[1], m[2]]) for b in rail.box)
    mid, half = 0.5 * (lo + hi), np.maximum(0.5 * (hi - lo), 0.5 * SIDE_PX * px)
    if abs(lo[0]) < 1e-9 * (abs(hi[0]) or 1.0):              # a small profile's frame grows away from the dot
        mid[0] = half[0]
    at = lambda u, v: x + (mid[0] + u * half[0]) * a1 + (mid[1] + v * half[1]) * a2
    cor = [at(1, 1), at(-1, 1), at(-1, -1), at(1, -1)]
    r, w = float(np.hypot(*mid)), math.atan2(mid[1], mid[0])
    if r < 2.0 * SIDE_PX * px:
        r = 2.0 * SIDE_PX * px
    span = min(0.7, ARC_PX * px / r)
    arc = [x + r * (math.cos(w + b) * a1 + math.sin(w + b) * a2) for b in np.linspace(-span, span, 17)]
    return {"DOT": x, "S1": [at(1, 0)], "S2": [at(0, 1), at(0, -1)], "BOTH": cor, "FRAME": cor + cor[:1], "ARC": arc,
            "KNOB": arc[8]}


def _poly_dist(m, pts):
    """(distance, segment, t on it) of the mouse to a screen polyline."""
    best = (float("inf"), -1, 0.0)
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if a is None or b is None:
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((m[0] - a[0]) * dx + (m[1] - a[1]) * dy) / L2))
        d = math.hypot(m[0] - a[0] - t * dx, m[1] - a[1] - t * dy)
        if d < best[0]:
            best = (d, i, t)
    return best


def rail_f(region, rv3d, mouse):
    """(pixels away, the rail's share of its parameter range nearest the mouse)."""
    rail = _state["rail"]
    d, i, t = _poly_dist(mouse, _to_px(region, rv3d, rail.line))
    return d, (0.0 if i < 0 else float(rail.fs[i] + t * (rail.fs[i + 1] - rail.fs[i])))


def hit(region, rv3d, mouse):
    """What is under the mouse: (kind, index) of a handle, ("RAIL", share) or None. The squares and the dot come
    before the arc, then the frame, then the rail."""
    ms = _state["manips"]
    if not ms or _state["rail"] is None:
        return None
    near = {}
    for i, m in enumerate(ms):
        H = handles(m, _px_size(region, rv3d, _state["rail"].axes(m)[0]))
        for kind, P in (("DOT", [H["DOT"]]), ("S1", H["S1"]), ("S2", H["S2"]), ("BOTH", H["BOTH"]),
                        ("ARC", [H["KNOB"], H["ARC"][0], H["ARC"][-1]])):
            for q in _to_px(region, rv3d, P):
                if q is not None:
                    d = math.hypot(q[0] - mouse[0], q[1] - mouse[1])
                    if d < PICK_PX and d < near.get(0, (PICK_PX,))[0]:
                        near[0] = (d, (kind, i))
        for rank, kind, P in ((1, "ARC", H["ARC"]), (2, "FRAME", H["FRAME"])):
            d = _poly_dist(mouse, _to_px(region, rv3d, P))[0]
            if d < 0.7 * PICK_PX and d < near.get(rank, (PICK_PX,))[0]:
                near[rank] = (d, (kind, i))
    if near:
        return near[min(near)][1]
    d, f = rail_f(region, rv3d, mouse)
    return ("RAIL", f) if d < PICK_PX else None


def _ray(region, rv3d, mouse):
    """The view ray under the mouse (point, unit direction). In double precision: Blender's region_2d_to_origin_3d
    rounds (single precision), which turned the arc's angle by up to 0.02 degrees."""
    I = np.linalg.inv(np.array(rv3d.window_matrix, float) @ np.array(rv3d.view_matrix, float))
    x, y = 2.0 * mouse[0] / region.width - 1.0, 2.0 * mouse[1] / region.height - 1.0
    a, b = (I @ np.array([x, y, z, 1.0]) for z in (-1.0, 1.0))
    a, b = a[:3] / a[3], b[:3] / b[3]
    return a, (b - a) / np.linalg.norm(b - a)


def angle_at(region, rv3d, m, mouse):
    """The mouse's angle (degrees) about the rail in the manipulator's plane; None when the plane is seen on edge."""
    x, tg, _a1, _a2, (e1, e2) = _state["rail"].axes(m)
    o, v = _ray(region, rv3d, mouse)
    den = float(v @ tg)
    if abs(den) < 0.12:
        return None
    p = o + v * (float((x - o) @ tg) / den) - x
    return math.degrees(math.atan2(float(p @ e2), float(p @ e1)))


def dragged(m, kind, start, mouse, region, rv3d):
    """The manipulator m (its values when the drag began) changed by dragging `kind` from start to mouse."""
    out = list(m)
    if kind in ("DOT", "FRAME"):
        out[0] = rail_f(region, rv3d, mouse)[1]
        return out
    if kind == "ARC":
        a, b = angle_at(region, rv3d, m, start), angle_at(region, rv3d, m, mouse)
        turn = 0.5 * (mouse[0] - start[0]) if a is None or b is None else (b - a + 180.0) % 360.0 - 180.0
        out[3] = m[3] + turn
        return out
    x, _tg, a1, a2, _e = _state["rail"].axes(m)
    px = _px_size(region, rv3d, x)
    c = _to_px(region, rv3d, [x])[0]
    if c is None:
        return out
    if kind == "BOTH":
        d0, d1 = (math.hypot(q[0] - c[0], q[1] - c[1]) for q in (start, mouse))
        f = max(d1, 1.0) / max(d0, 10.0) if d0 >= 10.0 else math.exp((d1 - d0) / 100.0)
    else:
        e = _to_px(region, rv3d, [x + 2 * SIDE_PX * px * (a1 if kind == "S1" else a2)])[0]
        ax = (e[0] - c[0], e[1] - c[1]) if e is not None else (1.0, 0.0)
        n = math.hypot(*ax)
        if n < 4.0:                              # the axis points at the viewer: up and down
            f = math.exp((mouse[1] - start[1]) / 150.0)
        else:
            d0, d1 = (((q[0] - c[0]) * ax[0] + (q[1] - c[1]) * ax[1]) / n for q in (start, mouse))
            f = d1 / d0 if abs(d0) >= 10.0 else math.exp((d1 - d0) / 100.0)      # (a square on the axis)
    f = max(f, 0.01)
    if kind in ("S1", "BOTH"):
        out[1] = m[1] * f
    if kind in ("S2", "BOTH"):
        out[2] = m[2] * f
    return out


# --------------------------------------------------------------------------- drawing

def _draw_view():
    rail, ms = _state["rail"], _state["manips"]
    ctx = bpy.context
    if not _state["running"] or rail is None or not ms or ctx.region_data is None:
        return
    region, rv3d = ctx.region, ctx.region_data
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))

    def strip(P, rgba, width):
        sh.uniform_float("lineWidth", width)
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in P]}).draw(sh)
    strip(rail.line, BLUE, 1.5)
    sel = _state["sel"]
    for i, m in enumerate(ms):
        strip(rail.copy_at(m), GREEN, 2.5)
        x = rail.axes(m)[0]
        px = _px_size(region, rv3d, x)
        H = handles(m, px)
        on = (lambda kind: sel == (kind, i))
        strip(H["FRAME"], PICKED if on("FRAME") else FRAME, 1.0)
        strip(H["ARC"], PICKED if on("ARC") else BLUE, 2.5)
        a = H["ARC"]
        for tip, nxt in ((a[0], a[1]), (a[-1], a[-2])):      # the arrow heads
            d = np.array(nxt) - np.array(tip)
            d /= np.linalg.norm(d) or 1.0
            side = np.array(tip) - np.array(x)
            side /= np.linalg.norm(side) or 1.0
            strip([tip + px * 9 * (d + 0.5 * side), tip, tip + px * 9 * (d - 0.5 * side)],
                  PICKED if on("ARC") else BLUE, 2.5)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    rail, ms = _state["rail"], _state["manips"]
    ctx = bpy.context
    if not _state["running"] or rail is None or not ms or ctx.region_data is None:
        return
    region, rv3d = ctx.region, ctx.region_data
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')

    def blob(q, r, rgba, sides=4):
        if q is None:
            return
        off = math.pi / 4 if sides == 4 else 0.0
        P = [(q[0] + r * math.cos(off + 2 * math.pi * k / sides), q[1] + r * math.sin(off + 2 * math.pi * k / sides))
             for k in range(sides)]
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'TRIS', {"pos": P}, indices=[(0, k, k + 1) for k in range(1, sides - 1)]).draw(sh)
    sel = _state["sel"]
    for i, m in enumerate(ms):
        H = handles(m, _px_size(region, rv3d, rail.axes(m)[0]))
        for kind, rgba, P in (("BOTH", BLUE, H["BOTH"]), ("S1", RED, H["S1"]), ("S2", GREEN, H["S2"])):
            for q in _to_px(region, rv3d, P):
                blob(q, 6.5, PICKED if sel == (kind, i) else rgba)
        blob(_to_px(region, rv3d, [H["KNOB"]])[0], 5.0, PICKED if sel == ("ARC", i) else BLUE, 16)
        c = _to_px(region, rv3d, [H["DOT"]])[0]
        blob(c, 5.5, PICKED if sel == ("DOT", i) else DOT, 16)
        if c is None:
            continue
        text = f"{m[0]:.3f}"
        if abs(m[1] - 1) > 1e-9 or abs(m[2] - 1) > 1e-9:
            text += f"  x {m[1]:.3g} / {m[2]:.3g}"
        if abs(m[3]) > 1e-9:
            text += f"  {m[3]:.1f}°"
        if sel is not None and sel[1] == i and _state["typed"]:
            text = f"{KINDS.get(sel[0], '')} {_state['typed']}_"
        blf.size(0, 13)
        blf.color(0, *DOT)
        blf.position(0, c[0] + 12, c[1] + 10, 0)
        blf.draw(0, text)
    gpu.state.blend_set('NONE')


def _tag_redraw(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


# --------------------------------------------------------------------------- applying a change

def _write_operator_options(context, spec, manips):
    """Keep the manipulators in the last Profile's options (if it built this sweep), for the options window."""
    ops = context.window_manager.operators
    if not ops or ops[-1].bl_idname != "SURFCORE_OT_profile":
        return
    p = ops[-1].properties
    try:
        names = json.loads(p.sc_inputs or "[]")
    except (AttributeError, TypeError, ValueError):
        names = []
    if names and not set(spec["curves"]) <= {str(n) for n in names}:
        return
    p.manips = json.dumps(manips)
    from .floatopts import accept_values
    accept_values(context.window_manager)      # written by code: no redo


def apply_manips(context, manips):
    """Rebuild the sweep's surfaces with these manipulators; False (and the old ones kept) when it fails."""
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    obs = [o for o in (bpy.data.objects.get(n) for n in _state["names"]) if o is not None]
    if not obs:
        return False
    manips = sorted(([float(x) for x in m] for m in manips), key=lambda m: m[0])
    old = [(o, o[BUILD_KEY]) for o in obs]
    was = json.loads(obs[0][BUILD_KEY]).get("manips") or _state["manips"]
    try:
        for o in obs:
            make_or_update(o, {**json.loads(o[BUILD_KEY]), "manips": manips}, o.name, o.users_collection)
    except ValueError as e:
        for o, text in old:
            if o[BUILD_KEY] != text:
                make_or_update(o, json.loads(text), o.name, o.users_collection)
        _state["note"], _state["manips"] = f"not changed: {e}", [list(m) for m in was]
        return False
    for o in obs:
        update_builds_using(o.name)
    _state["manips"], _state["note"] = manips, ""
    _write_operator_options(context, json.loads(obs[0][BUILD_KEY]), manips)
    return True


def load(name):
    """Take the sweep of the surface `name` as the one the manipulators edit."""
    ob = bpy.data.objects.get(name)
    if not is_profile(ob):
        return False
    spec = _spec(ob)
    rail = Rail(spec)
    ms = [list(map(float, m)) for m in spec.get("manips") or [[rail.anchor, 1.0, 1.0, 0.0]]]
    _state.update(names=siblings(ob), rail=rail, manips=ms, sel=None, typed="", drag=None, note="")
    return True


# --------------------------------------------------------------------------- the modal operator

STATUS = ("Profile: drag a copy's dot (along the rail), arc (turn), red / green square (scale one way), blue square "
          "(both); click the rail: another one; Shift+click a dot: remove; type a value + Enter; Esc: done")


class SURFCORE_OT_profile_manip(bpy.types.Operator):
    """Profile's in-canvas manipulators (Alias): move, turn and scale copies of the profile along the rail"""
    bl_idname = "surfcore.profile_manip"
    bl_label = "Profile Manipulators"
    bl_options = {'INTERNAL'}                  # not the last operation: the options window keeps Profile
    surface: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        try:
            ok = load(self.surface)
        except (ValueError, KeyError) as e:
            self.report({'INFO'}, f"Profile: {e}")
            return {'CANCELLED'}
        if not ok:
            return {'CANCELLED'}
        if _state["running"]:                   # already on: just take this sweep
            _tag_redraw(context)
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)        # another tool chosen: they go at once (not after its prompt is up)
        _state["handlers"] = [bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW'),
                              bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')]
        self._status(context)
        context.window_manager.modal_handler_add(self)
        _tag_redraw(context)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        from .prompts import set_status
        extra = f"   typing: {_state['typed']}" if _state["typed"] else ""
        note = f"   ({_state['note']})" if _state["note"] else ""
        set_status(context, STATUS + extra + note)

    def _end(self, context):
        from .prompts import set_status
        stop()
        set_status(context, None)
        _tag_redraw(context)

    def _alive(self, context):
        from . import prompts
        if getattr(self, "_sid", None) != prompts._session["id"]:     # another tool was started
            return False
        spec = None
        for n in _state["names"]:
            ob = bpy.data.objects.get(n)
            if ob is None or not is_profile(ob):
                return False
            spec = _spec(ob)
        if spec is None or any(bpy.data.objects.get(n) is None for n in spec["curves"]):
            return False
        sel = {o.name for o in context.selected_objects}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and o.parent}
        return bool(sel & set(_state["names"]))

    def modal(self, context, event):
        from .prompts import _viewport_at
        if not _state["running"]:
            return {'CANCELLED'}
        if not self._alive(context):
            self._end(context)
            return {'CANCELLED'}
        at = _viewport_at(context, event)
        if _state["drag"] is not None:
            return self._dragging(context, event, at)
        if event.type == 'ESC' and event.value == 'PRESS':
            if _state["typed"]:
                _state["typed"] = ""
                self._refresh(context)
                return {'RUNNING_MODAL'}
            self._end(context)
            return {'FINISHED'}
        if _state["sel"] is not None and event.value == 'PRESS' and self._typing(context, event):
            return {'RUNNING_MODAL'}
        if at is None or event.alt or event.ctrl or event.type != 'LEFTMOUSE' or event.value != 'PRESS':
            return {'PASS_THROUGH'}
        _win, area, region = at
        rv3d = region.data
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        h = hit(region, rv3d, mouse)
        if h is None:
            if _state["sel"] is not None:
                _state["sel"], _state["typed"] = None, ""
                self._refresh(context)
            return {'PASS_THROUGH'}
        self.pressed(context, h, mouse, event.shift)
        if _state["drag"] is not None:
            _state["drag"]["pane"] = region
        return {'RUNNING_MODAL'}

    def pressed(self, context, h, mouse, shift=False):
        """A click on the handle h: select it and start its drag; the rail: a new manipulator; Shift+dot: remove."""
        ms = [list(m) for m in _state["manips"]]
        if h[0] == "RAIL":
            if all(abs(h[1] - m[0]) > 0.005 for m in ms):
                new = [float(h[1]), 1.0, 1.0, 0.0]          # the plain profile, as Alias
                ms = sorted(ms + [new], key=lambda m: m[0])
                if apply_manips(context, ms):
                    _state["sel"] = ("DOT", min(range(len(ms)), key=lambda i: abs(ms[i][0] - new[0])))
        elif shift and h[0] == "DOT":
            if len(ms) > 1:
                del ms[h[1]]
                _state["sel"] = None
                apply_manips(context, ms)
            else:
                _state["note"] = "the last manipulator stays"
        else:
            _state["sel"] = h
            _state["drag"] = {"kind": h[0], "i": h[1], "start": mouse, "m": list(ms[h[1]]), "moved": False}
        _state["typed"] = ""
        self._refresh(context)

    def _refresh(self, context):
        self._status(context)
        _tag_redraw(context)

    def _dragging(self, context, event, at):
        from .prompts import drag_pane
        d = _state["drag"]
        if event.type == 'MOUSEMOVE' and at is not None:
            region = drag_pane(d, at[2])
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            if not d["moved"] and math.hypot(mouse[0] - d["start"][0], mouse[1] - d["start"][1]) < 3:
                return {'RUNNING_MODAL'}
            d["moved"] = True
            ms = [list(m) for m in _state["manips"]]
            ms[d["i"]] = dragged(d["m"], d["kind"], d["start"], mouse, region, region.data)
            lo = ms[d["i"] - 1][0] + 0.005 if d["i"] > 0 else 0.0      # the order along the rail stays
            hi = ms[d["i"] + 1][0] - 0.005 if d["i"] + 1 < len(ms) else 1.0
            ms[d["i"]][0] = min(max(ms[d["i"]][0], lo), hi)
            _state["manips"] = ms                                      # the copy follows; the surface on release
            _tag_redraw(context)
        elif event.type == 'ESC' and event.value == 'PRESS':           # the drag undone
            _state["manips"][d["i"]] = list(d["m"])
            _state["drag"] = None
            self._refresh(context)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply_manips(context, _state["manips"])
            self._refresh(context)
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
        """Typed values for the picked handle: digits, '.', '-', Backspace, Enter. True: used."""
        if event.ctrl or event.alt:
            return False
        if event.type in KEYS:
            _state["typed"] += KEYS[event.type]
        elif event.type == 'BACK_SPACE' and _state["typed"]:
            _state["typed"] = _state["typed"][:-1]
        elif event.type in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
            text, _state["typed"] = _state["typed"], ""
            typed(context, text)
        else:
            return False
        self._refresh(context)
        return True


def typed(context, text):
    """Give the picked handle the typed value. False (with a note) when it does not fit."""
    kind, i = _state["sel"]
    try:
        x = float(text)
    except ValueError:
        _state["note"] = f"not a number: {text}"
        return False
    ms = [list(m) for m in _state["manips"]]
    if kind in ("DOT", "FRAME"):
        lo = ms[i - 1][0] if i > 0 else -1.0
        hi = ms[i + 1][0] if i + 1 < len(ms) else 2.0
        if not (0.0 <= x <= 1.0 and lo < x < hi):
            _state["note"] = "the position goes from 0 to 1, between the neighbours"
            return False
        ms[i][0] = x
    elif kind == "ARC":
        ms[i][3] = x
    else:
        if x <= 0.0:
            _state["note"] = "the scale must be positive"
            return False
        if kind in ("S1", "BOTH"):
            ms[i][1] = x
        if kind in ("S2", "BOTH"):
            ms[i][2] = x
    return apply_manips(context, ms)


def stop():
    _state.update(running=False, sel=None, typed="", drag=None)
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


def start(name):
    """Start the manipulators on the surface `name` from a timer (after the Profile operator returned)."""
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area.type == 'VIEW_3D' else None
            if region is None:
                continue
            with ctx.temp_override(window=win, area=area, region=region):
                try:
                    bpy.ops.surfcore.profile_manip('INVOKE_DEFAULT', surface=name)
                except RuntimeError as e:
                    print(f"surfcore: Profile manipulators: {e}")
            return None
    return None


def start_later(name):
    bpy.app.timers.register(lambda: start(name), first_interval=0.05)


CLASSES = (SURFCORE_OT_profile_manip,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    stop()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
