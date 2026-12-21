# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Editor's handles in the view (Alias 2027's help; how far a drag moves and how the handles look were not compared
with Alias).

After Object Editor runs from the palette (or its options window, or Query Edit) the object's control points stand on it:

- Shift + middle button on the object: a new control point there; Shift + right button on a control point removes it;
- left button on a control point: it is the current one; drag it: it moves in the view plane (Ctrl, Alt: Blender's);
- the tangent handle (a line from the current point, on surfaces along the normal): drag its end to turn the tangent
  (curves: and to scale it, by its length);
- surfaces: left button on an edge cycles it Free, Position, Tangent, Curvature (drawn grey, yellow, green, magenta);
- the buttons beside the current point: U- U+ V- V+ (curves: -Influence +Influence) how many CVs it controls; X Y Z: the
  tangent snapped to that axis (surfaces: the normal); Free: the tangent no longer held;
- typed numbers + Enter: how far the current point is moved, "dx dy dz" in mm;
- Esc, Enter or another tool ends it (the edit stays; undo goes back before the Object Editor).

Not built: Alias' parameter handle and tangent slide handle in the view (their values are U / V and Tangent Slide in the
options window), the dotted rotation arc (the tangent end handle turns it), typing into a handle other than the point.
Every change solves the object again from its shape before the Object Editor (objeditor.solve) and writes the control points
into the operator's options, so the options window and a redo give the same result.
"""
import json

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from .system import command

PICK_PX = 10.0
EDGE_RGBA = {0: (0.6, 0.6, 0.6, 0.8), 1: (1.0, 0.85, 0.2, 1.0), 2: (0.3, 0.9, 0.35, 1.0), 3: (0.95, 0.35, 0.9, 1.0)}
POINT_RGBA, ACTIVE_RGBA, TANGENT_RGBA = (0.2, 0.85, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0), (1.0, 0.55, 0.15, 1.0)
EDGE_NAMES = {"u0": "U Start", "u1": "U End", "v0": "V Start", "v1": "V End"}

_state = {"name": None, "kind": None, "base": None, "points": [], "edges": {}, "active": 0, "drag": None, "typed": "",
          "note": "", "handlers": [], "running": False, "seen": None, "size": 1.0}


def setup(name, kind, base, points, edges, active=0):
    """Remember an Object Editor run: the object, its (kind, world tuple) before it, the control points, the edge levels."""
    T = tuple(base[1])
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    size = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0
    _state.update(name=name, kind=kind, base=(kind, T), points=[dict(p) for p in points], edges=dict(edges),
                  active=active if 0 < active <= len(points) else len(points), drag=None, typed="", note="", size=size)
    _state["seen"] = _fingerprint()


def _fingerprint():
    from .rigs import _world_points
    o = bpy.data.objects.get(_state["name"] or "")
    return None if o is None else _world_points(o).copy()


def current():
    """The object's (kind, tuple) now: the base with the solved CVs."""
    from .objeditor import solve
    kind, T = _state["base"]
    P, miss, _n = solve(kind, T, _state["points"], _state["edges"])
    T = list(T)
    T[6 if kind == "S" else 2] = [tuple(map(float, p)) for p in P]
    return kind, tuple(T), miss


def evaluate(kind, T, params):
    """Points of the curve (params: s) or surface (params: (u, v)) at 0 .. 1 parameters."""
    from .objeditor import curve_rows, surface_rows
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    if kind == "C":
        return np.array([curve_rows(T, s)[0] @ P for s in params])
    return np.array([surface_rows(T, u, v)[0] @ P for u, v in params])


def frame(kind, T, pt):
    """(point, unit tangent handle direction, tangent length) of a control point on the current shape: curves the
    derivative, surfaces the normal."""
    from .objeditor import _unit, curve_rows, surface_rows
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    if kind == "C":
        R, Rd = curve_rows(T, pt["u"])
        d = Rd @ P
        return R @ P, _unit(d), float(np.linalg.norm(d))
    R, Ru, Rv = surface_rows(T, pt["u"], pt["v"])
    return R @ P, _unit(np.cross(Ru @ P, Rv @ P)), 1.0


def _px(region, rv3d, p):
    from mathutils import Vector
    from .viewmath import location_3d_to_region_2d
    q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
    return None if q is None else np.array((q.x, q.y))


def _under(region, rv3d, mouse, depth):
    """The place under the mouse at the depth of `depth` (in the view plane through it)."""
    from mathutils import Vector
    from .viewmath import region_2d_to_location_3d
    return np.array(region_2d_to_location_3d(region, rv3d, tuple(map(float, mouse)), Vector(tuple(map(float, depth)))))


def handle_length():
    return 0.15 * _state["size"]


def handles(region, rv3d):
    """Screen places: {("POINT", i): px, ("TANGENT", active): px}; and the current shape's (kind, tuple)."""
    kind, T, _m = current()
    out = {}
    for i, pt in enumerate(_state["points"]):
        p, d, _L = frame(kind, T, pt)
        q = _px(region, rv3d, p)
        if q is not None:
            out[("POINT", i)] = q
        if i == _state["active"] - 1:
            q = _px(region, rv3d, p + d * handle_length())
            if q is not None:
                out[("TANGENT", i)] = q
    return out, (kind, T)


def edges_px(region, rv3d, kind, T, n=40):
    """{edge: [px]} of a surface's four edges."""
    if kind != "S":
        return {}
    s = np.linspace(0, 1, n)
    rows = {"u0": [(0.0, t) for t in s], "u1": [(1.0, t) for t in s], "v0": [(t, 0.0) for t in s], "v1": [(t, 1.0) for t in s]}
    out = {}
    for e, uv in rows.items():
        q = [_px(region, rv3d, p) for p in evaluate(kind, T, uv)]
        out[e] = [x for x in q if x is not None]
    return out


def _seg_dist(p, a, b):
    ab = b - a
    t = min(max(float((p - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0), 1.0)
    return float(np.linalg.norm(p - (a + t * ab)))


def hit(region, rv3d, mouse):
    """What is under the mouse: ("POINT", i), ("TANGENT", i), ("EDGE", name) or None."""
    m = np.asarray(mouse, dtype=float)
    hs, (kind, T) = handles(region, rv3d)
    for what in ("POINT", "TANGENT"):                   # a point before a tangent end seen over it
        near = [(float(np.linalg.norm(q - m)), key) for key, q in hs.items() if key[0] == what]
        if near and min(near)[0] <= PICK_PX:
            return min(near)[1]
    for e, q in edges_px(region, rv3d, kind, T).items():
        if any(_seg_dist(m, a, b) <= PICK_PX / 2 for a, b in zip(q, q[1:])):
            return ("EDGE", e)
    return None


def place_on(region, rv3d, mouse, n=None):
    """The (u, v) (curves: (u,)) of the object's point nearest the mouse on screen, within PICK_PX; None."""
    kind, T, _m = current()
    m = np.asarray(mouse, dtype=float)
    if kind == "C":
        params = [(s,) for s in np.linspace(0, 1, n or 401)]
        pts = evaluate(kind, T, [p[0] for p in params])
    else:
        g = np.linspace(0, 1, n or 61)
        params = [(a, b) for a in g for b in g]
        pts = evaluate(kind, T, params)
    best, far = None, PICK_PX
    for prm, p in zip(params, pts):
        q = _px(region, rv3d, p)
        if q is not None and float(np.linalg.norm(q - m)) <= far:
            best, far = prm, float(np.linalg.norm(q - m))
    return best


# --------------------------------------------------------------------------- changes (no window needed)

def add_point(prm):
    pt = {"u": float(prm[0]), "v": float(prm[1]) if len(prm) > 1 else 0.5, "move": [0.0, 0.0, 0.0], "slide": 0.0,
          "hold_tangent": False, "tangent": [0.0, 0.0, 0.0], "scale": 1.0, "influence": [0, 0]}
    _state["points"].append(pt)
    _state["active"] = len(_state["points"])
    return pt


def remove_point(i):
    del _state["points"][i]
    _state["active"] = min(_state["active"], len(_state["points"]))


def cycle_edge(e):
    _state["edges"][e] = (int(_state["edges"].get(e, 0)) + 1) % 4
    return _state["edges"][e]


def influence(direction, step):
    """U+ / U- (direction 0), V+ / V- (1): one CV more or less, between 1 and the help's limit."""
    from .objeditor import most_influence
    pt = _state["points"][_state["active"] - 1]
    kind, T = _state["base"]
    s = pt["u"] if direction == 0 else pt["v"]
    most = most_influence(T, kind, s, direction)
    infl = list(pt.get("influence", [0, 0]))
    now = infl[direction] or most
    infl[direction] = min(max(now + step, 1), most)
    pt["influence"] = infl
    return infl[direction]


def snap_tangent(axis):
    """The current point's tangent (surfaces: normal) along X, Y or Z, on the side it pointed to."""
    pt = _state["points"][_state["active"] - 1]
    kind, T, _m = current()
    _p, d, _L = frame(kind, T, pt)
    a = np.eye(3)["XYZ".index(axis)]
    pt["tangent"] = list(a * (1.0 if float(d @ a) >= 0 else -1.0))
    pt["hold_tangent"] = True


def free_tangent():
    pt = _state["points"][_state["active"] - 1]
    pt.update(tangent=[0.0, 0.0, 0.0], scale=1.0, hold_tangent=False)


def drag_point(i, start_move, start_px, mouse, region, rv3d, depth):
    """The point i dragged from start_px to mouse in the view plane through `depth` (its place when the drag began)."""
    a, b = _under(region, rv3d, start_px, depth), _under(region, rv3d, mouse, depth)
    _state["points"][i]["move"] = list(np.asarray(start_move, dtype=float) + (b - a))


def drag_tangent(i, mouse, region, rv3d, origin, start_scale, start_len):
    """The tangent end handle under the mouse: the new direction; curves: the scale by the handle's length."""
    end = _under(region, rv3d, mouse, origin + start_len)
    v = end - origin
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        return
    pt = _state["points"][i]
    pt["tangent"], pt["hold_tangent"] = list(v / n), True
    if _state["kind"] == "C":
        pt["scale"] = max(start_scale * n / handle_length(), 1e-3)


def typed_move(text, per_mm):
    """'dx dy dz' in mm: the current point's move; ValueError."""
    xs = [float(x) for x in text.replace(",", " ").split()]
    if len(xs) != 3:
        raise ValueError("type dx dy dz")
    _state["points"][_state["active"] - 1]["move"] = [x * per_mm for x in xs]


def buttons(region, rv3d):
    """[(name, x, y, w, h)] beside the current control point."""
    if not _state["active"]:
        return []
    hs, _s = handles(region, rv3d)
    q = hs.get(("POINT", _state["active"] - 1))
    names = (["U-", "U+", "V-", "V+"] if _state["kind"] == "S" else ["-Influence", "+Influence"]) + ["X", "Y", "Z", "Free"]
    w = [70.0 if n.endswith("Influence") else 30.0 for n in names]
    h, gap = 20.0, 3.0
    x, y = (region.width / 2, region.height / 2) if q is None else (q[0] + 20, q[1] - 40)
    x = min(max(x, 8.0), max(region.width - sum(w) - gap * len(w) - 8, 8.0))
    y = min(max(y, 40.0), max(region.height - h - 60, 40.0))
    out, at = [], x
    for n, wi in zip(names, w):
        out.append((n, at, y, wi, h))
        at += wi + gap
    return out


def button_at(region, rv3d, mouse):
    for n, x, y, w, h in buttons(region, rv3d):
        if x <= mouse[0] <= x + w and y <= mouse[1] <= y + h:
            return n
    return None


def press_button(name):
    if name in {"U-", "U+", "-Influence", "+Influence"}:
        return influence(0, 1 if name.endswith("+") or name == "+Influence" else -1)
    if name in {"V-", "V+"}:
        return influence(1, 1 if name == "V+" else -1)
    if name in {"X", "Y", "Z"}:
        return snap_tangent(name)
    return free_tangent()


def apply(context, write_options=True):
    """Solve the object again from its shape before the Object Editor; write the operator's options."""
    from .latticerig import _write_tuple
    ob = bpy.data.objects.get(_state["name"] or "")
    if ob is None:
        return
    kind, T, miss = current()
    _write_tuple(ob, kind, _state["base"][1], np.asarray(T[6] if kind == "S" else T[2]))
    context.view_layer.update()
    _state["seen"] = _fingerprint()
    from .units import mm_per_unit
    _state["note"] = (f"the control points miss by {miss * mm_per_unit(context.scene):.4g} mm: remove constraints, or add spans or degree"
                      if miss * mm_per_unit(context.scene) > 1e-6 else "")
    if write_options:
        write_options_now(context)


def write_options_now(context):
    from . import rigrecord
    from .objeditor import EDGES
    names = {0: "FREE", 1: "POSITION", 2: "TANGENT", 3: "CURVATURE"}
    pts, a = _state["points"], _state["active"]
    vals = {"control_points": json.dumps(pts), "point": a, **{"edge_" + e: names[L] for e, L in _state["edges"].items() if e in EDGES}}
    if a:
        p = pts[a - 1]
        vals.update(u=p["u"], v=p.get("v", 0.5), move=p.get("move", [0, 0, 0]), slide=p.get("slide", 0.0),
                    hold_tangent=bool(p.get("hold_tangent")), tangent=p.get("tangent", [0, 0, 0]), tangent_scale=p.get("scale", 1.0),
                    influence_u=int(p.get("influence", [0, 0])[0]), influence_v=int(p.get("influence", [0, 0])[1]))
    ob = bpy.data.objects.get(_state["name"] or "")
    if ob is not None and rigrecord.KEY in ob:
        rigrecord.update([ob.name], **{k: v for k, v in vals.items() if k != "move"}, move=list(vals.get("move", [0, 0, 0])))
    ops = context.window_manager.operators
    if ops and ops[-1].bl_idname == "SURFCORE_OT_object_editor":
        p = ops[-1].properties
        for k_, v in vals.items():
            setattr(p, k_, v)
        from .floatopts import accept_values
        accept_values(context.window_manager)            # written by code: no redo


def step(context, kind, value, mouse, region, rv3d, shift=False):
    """One event (Blender's type and value; mouse in the region, None outside a 3D view). Returns 'USED', 'PASS' or 'END'."""
    d = _state["drag"]
    if d is not None:
        if kind == 'MOUSEMOVE' and mouse is not None:
            d["moved"] = d["moved"] or float(np.abs(np.asarray(mouse) - d["from"]).sum()) > 3
            if d["moved"]:
                if d["what"] == "POINT":
                    drag_point(d["i"], d["move"], d["from"], mouse, region, rv3d, d["depth"])
                else:
                    drag_tangent(d["i"], mouse, region, rv3d, d["depth"], d["scale"], d["dir"] * handle_length())
                apply(context, write_options=False)
            return 'USED'
        if kind == 'ESC' and value == 'PRESS':
            _state["points"][d["i"]].update(d["was"])
            _state["drag"] = None
            apply(context)
            return 'USED'
        if kind == 'LEFTMOUSE' and value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply(context)
            return 'USED'
        return 'USED'
    if mouse is None or value != 'PRESS':
        return 'PASS'
    if _typing(context, kind):
        return 'USED'
    if kind in {'ESC', 'RET', 'NUMPAD_ENTER'}:
        return 'END'
    if shift and kind == 'MIDDLEMOUSE':
        prm = place_on(region, rv3d, mouse)
        if prm is None:
            _state["note"] = "Shift + middle button on the object adds a control point"
            return 'USED'
        add_point(prm)
        apply(context)
        return 'USED'
    h = hit(region, rv3d, mouse)
    if shift and kind == 'RIGHTMOUSE':
        if h is not None and h[0] == "POINT":
            remove_point(h[1])
            apply(context)
            return 'USED'
        return 'PASS'
    if kind != 'LEFTMOUSE' or shift:
        return 'PASS'
    b = button_at(region, rv3d, mouse)
    if b is not None:
        press_button(b)
        apply(context)
        return 'USED'
    if h is None:
        return 'PASS'
    if h[0] == "EDGE":
        cycle_edge(h[1])
        apply(context)
        return 'USED'
    i = h[1]
    _state["active"] = i + 1
    kind_, T, _m = current()
    p, dirn, _L = frame(kind_, T, _state["points"][i])
    pt = _state["points"][i]
    _state["drag"] = {"what": h[0], "i": i, "from": np.asarray(mouse, dtype=float), "moved": False, "depth": p, "dir": dirn,
                      "move": list(pt.get("move", [0, 0, 0])), "scale": float(pt.get("scale", 1.0)),
                      "was": {k_: (list(v) if isinstance(v, list) else v) for k_, v in pt.items()}}
    write_options_now(context)
    return 'USED'


KEYS = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6", 'SEVEN': "7", 'EIGHT': "8",
        'NINE': "9", 'PERIOD': ".", 'MINUS': "-", 'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-", 'SPACE': " ", 'COMMA': " ",
        **{f'NUMPAD_{i}': str(i) for i in range(10)}}


def _typing(context, kind):
    if not _state["active"]:
        return False
    if kind in KEYS:
        _state["typed"] += KEYS[kind]
    elif kind == 'BACK_SPACE' and _state["typed"]:
        _state["typed"] = _state["typed"][:-1]
    elif kind == 'ESC' and _state["typed"]:
        _state["typed"] = ""
    elif kind in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
        from .units import mm_per_unit
        text, _state["typed"] = _state["typed"], ""
        try:
            typed_move(text, 1.0 / mm_per_unit(context.scene))
            apply(context)
        except ValueError:
            _state["note"] = f"type dx dy dz (mm), not {text}"
    else:
        return False
    return True


# --------------------------------------------------------------------------- drawing

def _draw_view():
    if not _state["running"] or _state["base"] is None:
        return
    try:
        kind, T, _m = current()
    except (ValueError, IndexError):
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))
    sh.uniform_float("lineWidth", 3.0)
    if kind == "S":
        s = np.linspace(0, 1, 40)
        rows = {"u0": [(0.0, t) for t in s], "u1": [(1.0, t) for t in s], "v0": [(t, 0.0) for t in s], "v1": [(t, 1.0) for t in s]}
        for e, uv in rows.items():
            sh.uniform_float("color", EDGE_RGBA[int(_state["edges"].get(e, 0))])
            batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in evaluate(kind, T, uv)]}).draw(sh)
    sh.uniform_float("lineWidth", 2.0)
    sh.uniform_float("color", TANGENT_RGBA)
    a = _state["active"]
    if a:
        p, d, _L = frame(kind, T, _state["points"][a - 1])
        batch_for_shader(sh, 'LINES', {"pos": [tuple(map(float, p)), tuple(map(float, p + d * handle_length()))]}).draw(sh)
    pts = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
    gpu.state.point_size_set(9.0)
    for i, pt in enumerate(_state["points"]):
        p, d, _L = frame(kind, T, pt)
        pts.uniform_float("color", ACTIVE_RGBA if i == a - 1 else POINT_RGBA)
        batch_for_shader(pts, 'POINTS', {"pos": [tuple(map(float, p))]}).draw(pts)
        if i == a - 1:
            pts.uniform_float("color", TANGENT_RGBA)
            batch_for_shader(pts, 'POINTS', {"pos": [tuple(map(float, p + d * handle_length()))]}).draw(pts)
    gpu.state.point_size_set(1.0)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    if not _state["running"] or _state["base"] is None:
        return
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    row = buttons(region, rv3d)
    for n, x, y, w, h in row:
        sh.uniform_float("color", (0.2, 0.2, 0.2, 0.85))
        batch_for_shader(sh, 'TRI_FAN', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]}).draw(sh)
    font = 0
    blf.size(font, 12)
    blf.color(font, 1, 1, 1, 1)
    for n, x, y, w, h in row:
        tw, _th = blf.dimensions(font, n)
        blf.position(font, x + (w - tw) / 2, y + 6, 0)
        blf.draw(font, n)
    if row:
        blf.position(font, row[0][1], row[0][2] - 16, 0)
        blf.draw(font, _state["typed"] + "_" if _state["typed"] else _value_text(ctx))
    gpu.state.blend_set('NONE')


def _value_text(context):
    from .units import mm_per_unit
    a = _state["active"]
    if not a:
        return ""
    p = _state["points"][a - 1]
    mv = np.asarray(p.get("move", [0, 0, 0])) * mm_per_unit(context.scene)
    infl = p.get("influence", [0, 0])
    return (f"move {mv[0]:.3f} {mv[1]:.3f} {mv[2]:.3f} mm, influence {infl[0] or 'most'}"
            + (f" / {infl[1] or 'most'}" if _state["kind"] == "S" else ""))


def _tag_redraw(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- the modal operator

class SURFCORE_OT_object_editor_handles(bpy.types.Operator):
    """Object Editor handles (Alias): control points on the object, dragged; edges clicked for their continuity"""
    bl_idname = "surfcore.object_editor_handles"
    bl_label = "Object Editor Handles"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps the Object Editor

    def invoke(self, context, event):
        from . import prompts
        if _state["base"] is None:
            return {'CANCELLED'}
        if _state["running"]:                # already running (a redo): it shows the new state
            self._status(context)
            _tag_redraw(context)
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)
        _state["seen"] = _fingerprint()
        if not _state["handlers"]:
            _state["handlers"] = [
                bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW'),
                bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')]
        self._status(context)
        context.window_manager.modal_handler_add(self)
        _tag_redraw(context)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        from .prompts import set_status
        note = f"   ({_state['note']})" if _state["note"] else ""
        edge = "; click an edge: Free / Position / Tangent / Curvature" if _state["kind"] == "S" else ""
        set_status(context, "Object Editor: Shift + middle button on the object adds a control point, Shift + right button removes one; "
                            f"drag a control point or its tangent handle; type dx dy dz + Enter{edge}; Esc: done{note}")

    def _end(self, context):
        end(context)

    def _alive(self, event):
        from . import prompts
        from .twistman import _same
        if bpy.data.objects.get(_state["name"] or "") is None or getattr(self, "_sid", None) != prompts._session["id"]:
            return False
        return not (event.value in {'PRESS', 'RELEASE'} and _state["drag"] is None and _state["seen"] is not None
                    and not _same([_state["seen"]], [_fingerprint()]))

    def modal(self, context, event):
        from .prompts import _viewport_at
        if not _state["running"]:
            return {'CANCELLED'}
        if not self._alive(event):
            self._end(context)
            return {'CANCELLED'}
        if command(event) and event.type == 'Z' and event.value == 'PRESS':     # undo / redo: the handles end with it
            self._end(context)
            return {'PASS_THROUGH'}
        at = _viewport_at(context, event)
        if at is None and _state["drag"] is None:
            return {'PASS_THROUGH'}
        if (event.alt or event.ctrl) and _state["drag"] is None:
            return {'PASS_THROUGH'}
        mouse = region = rv3d = None
        if at is not None:
            _win, area, region = at
            rv3d = area.spaces.active.region_3d
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        elif _state["drag"] is not None:
            region, rv3d = self._drag_view
        if _state["drag"] is None and at is not None:
            self._drag_view = (region, rv3d)
        r = step(context, event.type, event.value, mouse, region, rv3d, shift=event.shift)
        if r == 'END':
            self._end(context)
            return {'FINISHED'}
        if r == 'USED':
            self._status(context)
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}


def _remove_drawing():
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


def end(context):
    from .prompts import set_status
    _state.update(running=False, typed="", drag=None)
    _remove_drawing()
    try:
        set_status(context, None)
        _tag_redraw(context)
    except (AttributeError, ReferenceError):
        pass


def start():
    """Start the handles from a timer (after the Object Editor returned)."""
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area.type == 'VIEW_3D' else None
            if region is None:
                continue
            with ctx.temp_override(window=win, area=area, region=region):
                try:
                    bpy.ops.surfcore.object_editor_handles('INVOKE_DEFAULT')
                except RuntimeError as e:
                    print(f"surfcore: object editor handles: {e}")
            return None
    return None


def start_later():
    bpy.app.timers.register(start, first_interval=0.05)


CLASSES = (SURFCORE_OT_object_editor_handles,)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """A file was loaded: the modal is gone; the handles' state and drawing must go too."""
    _state.update(running=False, typed="", drag=None, base=None, name=None, points=[], seen=None)
    _remove_drawing()


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    if _on_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    _state["running"] = False
    _remove_drawing()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
