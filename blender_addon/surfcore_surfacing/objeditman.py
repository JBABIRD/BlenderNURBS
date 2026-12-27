# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Editor's handles in the view (Alias 2027's help; how far a drag moves and how the handles look were not compared
with Alias).

After Object Editor runs from the palette (or its options window, or Query Edit) the object's control points stand on it:

- Shift + middle button on the object: a new control point there; Shift + right button on a control point removes it;
- left button on a control point: it is the current one; drag it: it moves, in perspective views along X, Y or Z
  with the left, middle or right button, in orthographic views freely, across or up and down (as Move);
- the current point's handles (the help's): the tangent scale handle (the end of a line from the point, on surfaces along
  the normal: drag it along the line to scale the tangent), the tangent slide handle (along the tangent; surfaces: along U:
  drag it to move the point along its tangent line), the parameter handle (on the tangent line behind the point: drag it
  to move the point along the object; the object keeps its shape at the new place), the dotted rotation arc (in the view
  plane: drag along it to turn the tangent, surfaces the normal, about the view direction) and the axis lines X Y Z
  (click one: the tangent snapped to that axis);
- surfaces: left button on an edge cycles it Free, Position, Tangent, Curvature (drawn grey, blue, green, red, as Alias; orange:
  the continuity is not met); curves: the end CVs likewise;
- the buttons beside the current point: U- U+ V- V+ (curves: -Influence +Influence) how many CVs it controls; X Y Z: the
  tangent snapped to that axis (surfaces: the normal); Free: the tangent no longer held;
- "Click any of the handles and type exact values" + Enter: the point "dx dy dz" (mm, how far it is moved), the parameter
  handle "u" or "u v" (0 .. 1), the slide handle the slide (mm), the scale handle the scale, the rotation arc an angle
  (degrees about the view direction) or a direction "x y z";
- Simple Mode: only the control points (and the edges);
- the Information Window shows each control point as a locator with its position; a position typed there waits until the next
  click in a view ("The curve does not automatically update when you change a locator position using the Information window.
  Click in any modeling window to make the curve update."), then the control point goes there;
- Esc, Enter or another tool ends it (the edit stays; undo goes back before the Object Editor).

How far a drag moves, where the handles stand and how they look were not compared with Alias.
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
EDGE_RGBA = {0: (0.6, 0.6, 0.6, 0.8), 1: (0.0, 0.0, 1.0, 1.0), 2: (0.3, 1.0, 0.6, 1.0), 3: (0.8, 0.0, 0.0, 1.0)}   # as Alias 2027.1
EDGE_WORDS = {0: "Free", 1: "Position", 2: "Tangent", 3: "Curvature"}
POINT_RGBA, ACTIVE_RGBA, TANGENT_RGBA = (0.2, 0.85, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0), (1.0, 0.55, 0.15, 1.0)
NOT_MET_RGBA, SLIDE_RGBA, PARAM_RGBA = (1.0, 0.5, 0.0, 1.0), (0.4, 1.0, 0.4, 1.0), (1.0, 0.9, 0.2, 1.0)
AXIS_RGBA = {"X": (1.0, 0.25, 0.25, 1.0), "Y": (0.35, 1.0, 0.35, 1.0), "Z": (0.35, 0.5, 1.0, 1.0)}
ARC_DEG = 40.0                  # the rotation arc: this far to each side of the tangent
EDGE_NAMES = {"u0": "U Start", "u1": "U End", "v0": "V Start", "v1": "V End"}

_state = {"name": None, "kind": None, "base": None, "points": [], "edges": {}, "active": 0, "drag": None, "typed": "",
          "note": "", "handlers": [], "running": False, "seen": None, "size": 1.0, "links": {}, "nbdata": {}, "met": {},
          "focus": "POINT", "axis": None, "simple": False, "places": [], "pending": {}}


def setup(name, kind, base, points, edges, active=0, links=None, simple=False):
    """Remember an Object Editor run: the object, its (kind, world tuple) before it, the control points, the edge levels,
    the neighbours edges follow ({edge: {"name", "t"}})."""
    from .objeditor import edge_names, neighbour_data
    T = tuple(base[1])
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    size = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0
    names = edge_names(kind, T)
    links = {e: dict(v) for e, v in (links or {}).items()}
    _state.update(name=name, kind=kind, base=(kind, T), points=[dict(p) for p in points],
                  edges={e: int(L) for e, L in edges.items() if e in names}, links=links, nbdata=neighbour_data(links),
                  active=active if 0 < active <= len(points) else len(points), drag=None, typed="", note="", size=size,
                  focus="POINT", axis=None, simple=bool(simple), pending={})
    _state["met"] = measure()
    _locators()
    _state["seen"] = _fingerprint()


def measure(per_mm=None):
    """{edge: met} of the edges with a continuity on the current shape."""
    from .objeditor import edge_report
    if per_mm is None:
        from .units import mm_per_unit
        per_mm = 1.0 / mm_per_unit(bpy.context.scene)
    kind, T, _m = current()
    return {e: r[0] for e, r in edge_report(kind, T, _state["base"][1], _state["edges"], _state["nbdata"], per_mm).items()}


def _locators():
    """Where the control points are on the current shape, for the Information Window: an entry each in the window manager's list."""
    kind, T, _m = current()
    _state["places"] = [tuple(map(float, evaluate(kind, T, [pt["u"] if kind == "C" else (pt["u"], pt.get("v", 0.5))])[0])) for pt in _state["points"]]
    rows = getattr(bpy.context.window_manager, "surfcore_object_editor_locators", None)
    if rows is None:
        return
    while len(rows) > len(_state["points"]):
        rows.remove(len(rows) - 1)
    while len(rows) < len(_state["points"]):
        rows.add()
    for i, r in enumerate(rows):
        r.index = i


def locators_of(ob, context):
    """The control points of ob as locators, while the Object Editor works on it."""
    if ob is None or not _state["running"] or _state["base"] is None or ob.name != _state["name"]:
        return []
    return list(context.window_manager.surfcore_object_editor_locators)[:len(_state["points"])]


def take_locators(context):
    """The positions typed into the Information Window: each control point goes there (its move is what is missing)."""
    from .objeditor import requests
    todo, _state["pending"] = _state["pending"], {}
    kind, T = _state["base"]
    for i, p in todo.items():
        if i < len(_state["points"]):
            pt = _state["points"][i]
            wanted = np.asarray(requests(kind, T, pt)[0][0][1], dtype=float)
            pt["move"] = [float(x) for x in np.asarray(pt.get("move", [0, 0, 0]), dtype=float) + np.asarray(p) - wanted]
    apply(context)


class SurfcoreObjectEditorLocator(bpy.types.PropertyGroup):
    """A control point of the running Object Editor in the Information Window."""

    def _get(self):
        i, places = self.index, _state["places"]
        return _state["pending"].get(i) or (places[i] if i < len(places) else (0.0, 0.0, 0.0))

    def _set(self, value):
        _state["pending"][self.index] = tuple(map(float, value))

    index: bpy.props.IntProperty()
    position: bpy.props.FloatVectorProperty(name="Position", size=3, subtype='TRANSLATION', unit='LENGTH', precision=4, get=_get, set=_set,
                                            description="Where the control point is; a new position is taken with the next click in a view")


def _fingerprint():
    from .rigs import _world_points
    o = bpy.data.objects.get(_state["name"] or "")
    return None if o is None else _world_points(o).copy()


def current():
    """The object's (kind, tuple) now: the base with the solved CVs."""
    from .objeditor import solve
    kind, T = _state["base"]
    P, miss, _n = solve(kind, T, _state["points"], _state["edges"], _state["nbdata"])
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


def slide_dir(pt):
    """The unit direction the tangent slide moves along (objeditor.requests: the tangent, surfaces the U direction, of the
    shape before the Object Editor)."""
    from .objeditor import _unit, curve_rows, surface_rows
    kind, T = _state["base"]
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    if kind == "C":
        return _unit(curve_rows(T, pt["u"])[1] @ P)
    return _unit(surface_rows(T, pt["u"], pt.get("v", 0.5))[1] @ P)


def view_axis(rv3d):
    """The unit direction toward the viewer."""
    from .objeditor import _unit
    return _unit(np.array(rv3d.view_matrix)[2, :3])


def arc_points(p, d, z, n=17):
    """The rotation arc around p in the view plane (z: toward the viewer), ARC_DEG to each side of d."""
    from .objeditor import _perp, _unit
    dv = d - (d @ z) * z
    dv = _unit(dv) if float(np.linalg.norm(dv)) > 1e-9 else _perp(z)[0]
    w = np.cross(z, dv)
    r = 0.75 * handle_length()
    return [p + r * (np.cos(a) * dv + np.sin(a) * w) for a in np.radians(np.linspace(-ARC_DEG, ARC_DEG, n))]


def handle_places(kind, T, pt, z):
    """World places of a point's handles: {"POINT", "TANGENT" (scale), "SLIDE", "PARAM": point; "ROTATE": [points],
    "X", "Y", "Z": (start, end)}."""
    p, d, _L = frame(kind, T, pt)
    h, sd = handle_length(), slide_dir(pt)
    out = {"POINT": p, "TANGENT": p + d * h, "SLIDE": p + sd * 0.45 * h, "PARAM": p - sd * 0.45 * h, "ROTATE": arc_points(p, d, z)}
    for a, e in zip("XYZ", np.eye(3)):
        out[a] = (p + e * 0.12 * h, p + e * 0.35 * h)
    return out


def handles(region, rv3d):
    """Screen places: {("POINT", i): px, and of the current point ("TANGENT" | "SLIDE" | "PARAM", i): px, ("ROTATE", i):
    [px], ("AXIS", "X" ..): [px, px]}; and the current shape's (kind, tuple). Simple Mode: only the points."""
    kind, T, _m = current()
    out = {}
    z = view_axis(rv3d)
    for i, pt in enumerate(_state["points"]):
        if i != _state["active"] - 1 or _state["simple"]:
            q = _px(region, rv3d, frame(kind, T, pt)[0])
            if q is not None:
                out[("POINT", i)] = q
            continue
        hp = handle_places(kind, T, pt, z)
        for what in ("POINT", "TANGENT", "SLIDE", "PARAM"):
            q = _px(region, rv3d, hp[what])
            if q is not None:
                out[(what, i)] = q
        arc = [_px(region, rv3d, x) for x in hp["ROTATE"]]
        out[("ROTATE", i)] = [q for q in arc if q is not None]
        for a in "XYZ":
            ab = [_px(region, rv3d, x) for x in hp[a]]
            if all(q is not None for q in ab):
                out[("AXIS", a)] = ab
    return out, (kind, T)


def edges_px(region, rv3d, kind, T, n=40):
    """{edge: [px]} of a surface's edges (a closed direction has none)."""
    from .objeditor import edge_names
    if kind != "S":
        return {}
    s = np.linspace(0, 1, n)
    rows = {"u0": [(0.0, t) for t in s], "u1": [(1.0, t) for t in s], "v0": [(t, 0.0) for t in s], "v1": [(t, 1.0) for t in s]}
    out = {}
    names = edge_names(kind, T)
    for e, uv in rows.items():
        if e not in names:
            continue
        q = [_px(region, rv3d, p) for p in evaluate(kind, T, uv)]
        out[e] = [x for x in q if x is not None]
    return out


def _seg_dist(p, a, b):
    ab = b - a
    t = min(max(float((p - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0), 1.0)
    return float(np.linalg.norm(p - (a + t * ab)))


def hit(region, rv3d, mouse):
    """What is under the mouse: ("POINT" | "TANGENT" | "SLIDE" | "PARAM" | "ROTATE", i), ("AXIS", "X" ..), ("EDGE", name)
    or None."""
    m = np.asarray(mouse, dtype=float)
    hs, (kind, T) = handles(region, rv3d)
    for what in ("POINT", "TANGENT", "SLIDE", "PARAM"):           # a point before a handle seen over it
        near = [(float(np.linalg.norm(q - m)), key) for key, q in hs.items() if key[0] == what]
        if near and min(near)[0] <= PICK_PX:
            return min(near)[1]
    for what in ("AXIS", "ROTATE"):
        for key, q in hs.items():
            if key[0] == what and any(_seg_dist(m, a, b) <= PICK_PX / 2 for a, b in zip(q, q[1:])):
                return key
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
          "hold_tangent": True, "tangent": [0.0, 0.0, 0.0], "scale": 1.0, "influence": [0, 0]}         # held, as Alias
    _state["points"].append(pt)
    _state["active"] = len(_state["points"])
    return pt


def remove_point(i):
    del _state["points"][i]
    _state["active"] = min(_state["active"], len(_state["points"]))


def cycle_edge(e, per_mm=None):
    """Free, Position, Tangent, Curvature in turn; an edge given a continuity looks for the neighbour it lies on (once)."""
    from .objeditor import link_edges, neighbour_data
    _state["edges"][e] = (int(_state["edges"].get(e, 0)) + 1) % 4
    ob = bpy.data.objects.get(_state["name"] or "")
    if _state["edges"][e] and e not in _state["links"] and ob is not None:
        if per_mm is None:
            from .units import mm_per_unit
            per_mm = 1.0 / mm_per_unit(bpy.context.scene)
        kind, T = _state["base"]
        link_edges(ob, kind, T, {e: _state["edges"][e]}, _state["links"], per_mm)
        _state["nbdata"] = neighbour_data(_state["links"])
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


def drag_point(i, start_move, start_px, mouse, region, rv3d, depth, button='LEFTMOUSE'):
    """The point i dragged from start_px to mouse; `depth`: its place when the drag began. As Move: in perspective views the
    left / middle / right button moves along X / Y / Z (Alias 2027.1: left and middle seen), in orthographic views the left
    one freely in the view plane, the middle one across, the right one up and down."""
    from mathutils import Vector
    from .planeman import _move
    t = _move(Vector(map(float, depth)), region, rv3d, tuple(map(float, start_px)), tuple(map(float, mouse)), button)
    _state["points"][i]["move"] = list(np.asarray(start_move, dtype=float) + np.array(t, dtype=float))


def along(region, rv3d, mouse, origin, d):
    """How far along the line origin + t d (d a unit vector) the mouse is: the place on it nearest the mouse on screen
    (exact in orthographic views)."""
    q = _under(region, rv3d, mouse, origin)
    z = view_axis(rv3d)
    dv = d - (d @ z) * z
    return float((q - origin) @ dv) / max(float(dv @ dv), 1e-12)


def drag_scale(i, t0, t1, start_scale):
    """The tangent scale handle moved from t0 to t1 along its line: the tangent scaled by t1 / t0 (the help: "Drag the
    tangent scale handle to scale the tangent at the current point"; held from then on)."""
    pt = _state["points"][i]
    pt["scale"], pt["hold_tangent"] = max(start_scale * t1 / max(t0, 1e-12), 1e-3), True


def drag_slide(i, t0, t1, start_slide):
    """The tangent slide handle moved along the tangent line: the point slides as far ("move the control point along its
    current tangent line")."""
    _state["points"][i]["slide"] = float(start_slide + t1 - t0)


def set_param(i, prm, T_now):
    """The parameter handle: the control point moved along the object to prm ((u,) or (u, v), 0 .. 1); the object keeps the
    shape T_now there (Surfcore's reading of "move the control point along the object": its move is what lies between the
    shape before the Object Editor and T_now at the new place)."""
    from .objeditor import _unit, curve_rows, surface_rows
    pt = _state["points"][i]
    kind, Tb = _state["base"]
    pt["u"] = min(max(float(prm[0]), 0.0), 1.0)
    if kind == "S":
        pt["v"] = min(max(float(prm[1]), 0.0), 1.0)
    Pb = np.asarray(Tb[6] if kind == "S" else Tb[2], dtype=float)
    Pn = np.asarray(T_now[6] if kind == "S" else T_now[2], dtype=float)
    if kind == "C":
        (Rb, Db), Rn = curve_rows(Tb, pt["u"]), curve_rows(T_now, pt["u"])[0]
    else:
        Rb, Db, _r = surface_rows(Tb, pt["u"], pt["v"])
        Rn = surface_rows(T_now, pt["u"], pt["v"])[0]
    pt["move"] = list(map(float, Rn @ Pn - Rb @ Pb - float(pt.get("slide", 0.0)) * _unit(Db @ Pb)))


def param_jacobian(region, rv3d, kind, T, pt):
    """Pixels per unit of u (and v) at the point on the shape T: (2, 1) or (2, 2) (the derivatives taken to the screen over a
    handle's length: the view's single-precision matrices make a short difference useless)."""
    from .objeditor import curve_rows, surface_rows
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    prm = [pt["u"]] + ([pt.get("v", 0.5)] if kind == "S" else [])
    rows = curve_rows(T, pt["u"]) if kind == "C" else surface_rows(T, pt["u"], pt.get("v", 0.5))
    p, cols = rows[0] @ P, []
    for r in rows[1:]:
        d = r @ P
        s = handle_length() / max(float(np.linalg.norm(d)), 1e-300)
        cols.append((_px(region, rv3d, p + d * s) - _px(region, rv3d, p)) / s)
    return np.column_stack(cols), prm


def drag_param(i, d, mouse):
    """The parameter handle dragged: the pixels moved taken back to parameters by the Jacobian at the press."""
    dp = np.linalg.lstsq(d["J"], np.asarray(mouse, dtype=float) - d["from"], rcond=None)[0]
    set_param(i, np.asarray(d["prm"]) + dp, d["T"])


def rotate(v, axis, ang):
    from .objeditor import _unit
    a = _unit(axis)
    return v * np.cos(ang) + np.cross(a, v) * np.sin(ang) + a * (a @ v) * (1 - np.cos(ang))


def turn_tangent(i, d0, z, ang):
    """The tangent (surfaces: normal) d0 turned by ang (radians) about the view direction z ("Drag a dotted rotation arc to
    rotate the control point's tangent direction")."""
    pt = _state["points"][i]
    pt["tangent"], pt["hold_tangent"] = list(map(float, rotate(np.asarray(d0, dtype=float), z, ang))), True


def screen_angle(c, m):
    return float(np.arctan2(m[1] - c[1], m[0] - c[0]))


def typed_move(text, per_mm):
    """'dx dy dz' in mm: the current point's move; ValueError."""
    xs = [float(x) for x in text.replace(",", " ").split()]
    if len(xs) != 3:
        raise ValueError("type dx dy dz")
    _state["points"][_state["active"] - 1]["move"] = [x * per_mm for x in xs]


TYPE_HINT = {"POINT": "dx dy dz (mm)", "PARAM": "u, or u v (0 .. 1)", "SLIDE": "the slide (mm)", "TANGENT": "the scale",
             "ROTATE": "an angle (deg), or a direction x y z"}


def typed(text, per_mm):
    """Typed values into the handle clicked last ("Click any of the handles and type exact values"); ValueError."""
    i = _state["active"] - 1
    pt, focus = _state["points"][i], _state["focus"]
    xs = [float(x) for x in text.replace(",", " ").split()]
    n = len(xs)
    if focus == "POINT":
        return typed_move(text, per_mm)
    if focus == "PARAM" and n in ((1, 2) if _state["kind"] == "S" else (1,)):
        kind, T, _m = current()
        return set_param(i, xs + [pt.get("v", 0.5)] if n == 1 and kind == "S" else xs, T)
    if focus == "SLIDE" and n == 1:
        pt["slide"] = xs[0] * per_mm
        return None
    if focus == "TANGENT" and n == 1 and xs[0] > 0:
        pt["scale"], pt["hold_tangent"] = max(xs[0], 1e-3), True
        return None
    if focus == "ROTATE" and n == 3 and float(np.linalg.norm(xs)) > 0:
        pt["tangent"], pt["hold_tangent"] = list(xs), True
        return None
    if focus == "ROTATE" and n == 1 and _state["axis"] is not None:
        kind, T, _m = current()
        return turn_tangent(i, frame(kind, T, pt)[1], _state["axis"], np.radians(xs[0]))
    raise ValueError("type " + TYPE_HINT.get(focus, ""))


def buttons(region, rv3d):
    """[(name, x, y, w, h)] beside the current control point."""
    if not _state["active"] or _state["simple"]:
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
    _locators()
    from .units import mm_per_unit
    _state["met"] = measure(1.0 / mm_per_unit(context.scene))
    unmet = [EDGE_NAMES.get(e, e) for e, ok in _state["met"].items() if not ok]
    _state["note"] = (f"the control points miss by {miss * mm_per_unit(context.scene):.4g} mm: remove constraints, or add spans or degree"
                      if miss * mm_per_unit(context.scene) > 1e-6 else
                      f"continuity not met: {', '.join(unmet)}" if unmet else "")
    if write_options:
        write_options_now(context)


def write_options_now(context):
    from . import rigrecord
    from .objeditor import EDGES
    names = {0: "FREE", 1: "POSITION", 2: "TANGENT", 3: "CURVATURE"}
    pts, a = _state["points"], _state["active"]
    vals = {"control_points": json.dumps(pts), "point": a, "neighbours": json.dumps(_state["links"]),
            **{"edge_" + e: names[L] for e, L in _state["edges"].items() if e in EDGES}}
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
                what, i = d["what"], d["i"]
                if what == "POINT":
                    drag_point(i, d["move"], d["from"], mouse, region, rv3d, d["depth"], d["button"])
                elif what == "TANGENT":
                    drag_scale(i, d["t0"], along(region, rv3d, mouse, d["depth"], d["dir"]), d["scale"])
                elif what == "SLIDE":
                    drag_slide(i, d["t0"], along(region, rv3d, mouse, d["depth"], d["dir"]), d["slide"])
                elif what == "PARAM":
                    drag_param(i, d, mouse)
                else:
                    turn_tangent(i, d["dir"], d["z"], screen_angle(d["c"], mouse) - screen_angle(d["c"], d["from"]))
                apply(context, write_options=False)
            return 'USED'
        if kind == 'ESC' and value == 'PRESS':
            _state["points"][d["i"]].update(d["was"])
            _state["drag"] = None
            apply(context)
            return 'USED'
        if kind == d["button"] and value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply(context)
            return 'USED'
        return 'USED'
    if mouse is None or value != 'PRESS':
        return 'PASS'
    if _state["pending"] and kind in {'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE'}:     # the click that brings the object up to date
        take_locators(context)
        return 'USED'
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
    if shift or kind != 'LEFTMOUSE' and not (kind in {'MIDDLEMOUSE', 'RIGHTMOUSE'} and h is not None and h[0] == "POINT"):
        return 'PASS'
    b = button_at(region, rv3d, mouse)
    if b is not None:
        press_button(b)
        apply(context)
        return 'USED'
    if h is None:
        return 'PASS'
    if h[0] == "EDGE":
        from .units import mm_per_unit
        cycle_edge(h[1], 1.0 / mm_per_unit(context.scene))
        apply(context)
        return 'USED'
    if h[0] == "AXIS":                                  # "Click one of the axis lines to snap the tangent direction to an axis"
        _state["focus"] = "ROTATE"
        snap_tangent(h[1])
        apply(context)
        return 'USED'
    what, i = h
    _state["active"], _state["focus"], _state["typed"] = i + 1, what, ""
    _state["axis"] = view_axis(rv3d)
    kind_, T, _m = current()
    pt = _state["points"][i]
    p, dirn, _L = frame(kind_, T, pt)
    m = np.asarray(mouse, dtype=float)
    d = {"what": what, "i": i, "button": kind, "from": m, "moved": False, "depth": p, "dir": dirn, "move": list(pt.get("move", [0, 0, 0])),
         "scale": float(pt.get("scale", 1.0)), "slide": float(pt.get("slide", 0.0)),
         "was": {k_: (list(v) if isinstance(v, list) else v) for k_, v in pt.items()}}
    if what == "SLIDE":
        d["dir"] = slide_dir(pt)
    if what in {"TANGENT", "SLIDE"}:
        d["t0"] = along(region, rv3d, m, p, d["dir"])
    elif what == "PARAM":
        d["J"], d["prm"] = param_jacobian(region, rv3d, kind_, T, pt)
        d["T"] = T
    elif what == "ROTATE":
        d["z"], d["c"] = _state["axis"], _px(region, rv3d, p)
    _state["drag"] = d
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
            typed(text, 1.0 / mm_per_unit(context.scene))
            apply(context)
        except ValueError:
            _state["note"] = f"type {TYPE_HINT.get(_state['focus'], '')}, not {text}"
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
        from .objeditor import edge_names
        s = np.linspace(0, 1, 40)
        rows = {"u0": [(0.0, t) for t in s], "u1": [(1.0, t) for t in s], "v0": [(t, 0.0) for t in s], "v1": [(t, 1.0) for t in s]}
        for e in edge_names(kind, T):
            L = int(_state["edges"].get(e, 0))
            sh.uniform_float("color", EDGE_RGBA[L] if not L or _state["met"].get(e, True) else NOT_MET_RGBA)
            batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in evaluate(kind, T, rows[e])]}).draw(sh)
    sh.uniform_float("lineWidth", 2.0)
    a = _state["active"]
    rv3d = bpy.context.region_data
    hp = None
    if a and not _state["simple"] and rv3d is not None:
        hp = handle_places(kind, T, _state["points"][a - 1], view_axis(rv3d))
        tup = lambda x: tuple(map(float, x))
        sh.uniform_float("color", TANGENT_RGBA)
        batch_for_shader(sh, 'LINES', {"pos": [tup(hp["POINT"]), tup(hp["TANGENT"])]}).draw(sh)
        sh.uniform_float("color", SLIDE_RGBA)
        batch_for_shader(sh, 'LINES', {"pos": [tup(hp["PARAM"]), tup(hp["SLIDE"])]}).draw(sh)
        arc = hp["ROTATE"]                              # dotted: every other piece
        sh.uniform_float("color", TANGENT_RGBA)
        batch_for_shader(sh, 'LINES', {"pos": [tup(x) for j in range(0, len(arc) - 1, 2) for x in (arc[j], arc[j + 1])]}).draw(sh)
        for ax in "XYZ":
            sh.uniform_float("color", AXIS_RGBA[ax])
            batch_for_shader(sh, 'LINES', {"pos": [tup(x) for x in hp[ax]]}).draw(sh)
    pts = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
    gpu.state.point_size_set(9.0)
    for i, pt in enumerate(_state["points"]):
        p, d, _L = frame(kind, T, pt)
        pts.uniform_float("color", ACTIVE_RGBA if i == a - 1 else POINT_RGBA)
        batch_for_shader(pts, 'POINTS', {"pos": [tuple(map(float, p))]}).draw(pts)
    if hp is not None:
        for what, rgba in (("TANGENT", TANGENT_RGBA), ("SLIDE", SLIDE_RGBA), ("PARAM", PARAM_RGBA)):
            pts.uniform_float("color", rgba)
            batch_for_shader(pts, 'POINTS', {"pos": [tuple(map(float, hp[what]))]}).draw(pts)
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
    if _state["base"][0] == "S":                         # each edge's constraint in words at its middle, as Alias
        from .objeditor import edge_names
        T = current()[1]
        mid = {"u0": (0.0, 0.5), "u1": (1.0, 0.5), "v0": (0.5, 0.0), "v1": (0.5, 1.0)}
        es = list(edge_names("S", T))
        blf.color(font, 1.0, 1.0, 0.0, 1)
        for e, p in zip(es, evaluate("S", T, [mid[e] for e in es]) if es else ()):
            q = _px(region, rv3d, p)
            if q is not None:
                blf.position(font, float(q[0]) + 6, float(q[1]) + 4, 0)
                blf.draw(font, EDGE_WORDS[int(_state["edges"].get(e, 0))])
        blf.color(font, 1, 1, 1, 1)
    if row or _state["typed"]:
        hs, _s = handles(region, rv3d)
        q = hs.get(("POINT", _state["active"] - 1))
        x, y = (row[0][1], row[0][2] - 16) if row else ((q[0] + 20, q[1] - 20) if q is not None else (20, 60))
        blf.position(font, x, y, 0)
        blf.draw(font, f"{_state['focus'].lower()}: {_state['typed']}_" if _state["typed"] else _value_text(ctx))
    gpu.state.blend_set('NONE')


def _value_text(context):
    from .units import mm_per_unit
    a = _state["active"]
    if not a:
        return ""
    p = _state["points"][a - 1]
    mv = np.asarray(p.get("move", [0, 0, 0])) * mm_per_unit(context.scene)
    infl = p.get("influence", [0, 0])
    return (f"move {mv[0]:.3f} {mv[1]:.3f} {mv[2]:.3f} mm, slide {p.get('slide', 0.0) * mm_per_unit(context.scene):.3f} mm, "
            f"scale {p.get('scale', 1.0):.3f}, influence {infl[0] or 'most'}" + (f" / {infl[1] or 'most'}" if _state["kind"] == "S" else ""))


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
                            "drag a control point or its handles (tangent scale, slide, parameter, rotation arc; click an axis line); "
                            f"click a handle and type values + Enter{edge}; Esc: done{note}")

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
            return {'CANCELLED', 'PASS_THROUGH'}        # (the click goes on to what it was meant for)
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
            region = at[2] if _state["drag"] is None else self._drag_view[0]          # (a drag goes on in the view it began in)
            rv3d = region.data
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
    _state.update(running=False, typed="", drag=None, pending={})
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


CLASSES = (SurfcoreObjectEditorLocator, SURFCORE_OT_object_editor_handles)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """A file was loaded: the modal is gone; the handles' state and drawing must go too."""
    _state.update(running=False, typed="", drag=None, base=None, name=None, points=[], seen=None, places=[], pending={})
    _remove_drawing()


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.surfcore_object_editor_locators = bpy.props.CollectionProperty(type=SurfcoreObjectEditorLocator)
    if _on_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    _state["running"] = False
    _remove_drawing()
    if hasattr(bpy.types.WindowManager, "surfcore_object_editor_locators"):
        del bpy.types.WindowManager.surfcore_object_editor_locators
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
