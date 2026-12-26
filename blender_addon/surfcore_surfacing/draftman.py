# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-Surface Draft's manipulators (Alias help, Create Draft and Flange surfaces): one or more on the curve, each a dot at its
base (its place on the curve), a dot in the middle of the ruling (the Draft Angle there) and an arrow head at its end (the Length
there). With two or more the angle and the length vary along the curve ("Only G1 (or greater) input curves allow you to create a
flange or draft surface of variable height or angle").

- drag the base dot along the curve, the middle dot for the angle, the arrow head for the length;
- click one and type a value + Enter (the position 0 .. 1, the angle in degrees, the length in mm);
- Shift+click on the curve: another manipulator; Shift+click on a manipulator's base dot (Alias 2024 help) or Shift+right click on
  it (as Tubular Offset): deleted (one always stays);
- Esc, or starting another tool, ends them.

The history keeps them as "points" [[position 0 .. 1 by arc length of the part built, angle, length], ...] in the history's own
terms (Type Normal: the flange angle; Length Mode Projected: the projected length). The law between them is NOT recorded in Alias
for the draft: Tubular Offset's measured radius law (tuboffset.radius_law, alias_check/TUBULAR_OFFSET_2027.md) is used for both
values; two points at the ends give the straight (linear) change of the older Variable option (end_angle / end_length), which
becomes those two points."""

import json
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from .filletradius import GUIDE_RGBA, MANIP_RGBA, SEL_RGBA, _per_mm, _poly_dist, _tag_redraw, _to_px

PICK_PX = 10.0
BALL_PX = 6.0
NEAR = 0.005                    # the closest two manipulators come on the curve
G1_DEG = 0.1                    # a corner sharper than this (degrees) makes the curve not G1 (Alias' tangent tolerance)

_state = {"name": None, "rail": None, "points": None, "rulings": None, "sel": None, "typed": "", "drag": None, "handlers": [],
          "running": False, "note": ""}


# --------------------------------------------------------------------------- the history's points and their law

def value_law(points):
    """The value along the curve through [(position 0 .. 1, value)]: Tubular Offset's radius law (the draft's own law is not
    recorded), shifted so that it also takes zero and negative values (the law does not change under a shift)."""
    v = [float(b) for _a, b in points]
    c = 1.0 + 10.0 * (max(v) - min(v)) + max(abs(x) for x in v)
    from .tuboffset import radius_law
    law = radius_law([(float(a), float(b) + c) for a, b in points])
    return lambda x: law(x) - c


def draft_points(spec):
    """The manipulators of a draft history: [(position, angle, length)], [] for one angle and length. The older Variable option
    (end_angle / end_length, straight from the start to the end) is two points at the ends."""
    p = spec.get("points") or []
    if len(p) >= 2:
        return [tuple(map(float, q)) for q in p]
    if "end_angle" in spec or "end_length" in spec:
        a, ln = float(spec["angle"]), float(spec["length"])
        return [(0.0, a, ln), (1.0, float(spec.get("end_angle", a)), float(spec.get("end_length", ln)))]
    return []


def _spec(ob):
    from .surftools import BUILD_KEY
    try:
        return json.loads(ob[BUILD_KEY]) if ob is not None and BUILD_KEY in ob else {}
    except ValueError:
        return {}


def is_draft(ob):
    """A Multi-Surface Draft (Type Draft or Normal) with history."""
    s = _spec(ob)
    return s.get("tool") == "DRAFT" and s.get("fit") == "ALIAS" or s.get("tool") == "FLANGE" and "radius" not in s \
        and "angle" in s and "length" in s     # (the Flange tool's histories have a radius)


def _points(spec):
    """The manipulators of a history; one angle and length: one manipulator in the middle (where Alias puts it was not recorded)."""
    return draft_points(spec) or [(0.5, float(spec["angle"]), float(spec["length"]))]


def _key(s):
    """What one run of the tool shares on one curve (both sides of Double Sided too: the flange angle's sign left out)."""
    pts = [[p[0], abs(p[1]), p[2]] for p in draft_points(s)]
    return json.dumps([s.get("tool"), s.get("curves", [])[:1], s.get("surfaces", [])[:1], s.get("edge"), s.get("range"),
                       abs(s.get("angle", 0.0)), s.get("length"), pts, s.get("bound")])


def members(ob):
    want = _key(_spec(ob))
    return [o for o in bpy.data.objects if is_draft(o) and _key(_spec(o)) == want]


def draft_angle(spec, a):
    """The angle as the Draft angle option shows it (Type Normal keeps the flange angle 90 - angle in the history)."""
    return a if spec.get("tool") == "DRAFT" else 90.0 - abs(a)


def spec_angle(spec, a):
    return a if spec.get("tool") == "DRAFT" else math.copysign(90.0 - a, spec["angle"])


def is_g1(sc, crv, tol_deg=G1_DEG):
    """No corner along the curve: the tangents on both sides of every inner knot within tol_deg."""
    p, kn = crv[0], [float(k) for k in crv[1]]
    a, b = kn[p], kn[-p - 1]
    for k in sorted(set(kn[p + 1:-p - 1])):
        h = 1e-7 * (b - a)
        t0 = np.array(sc.curve_eval(crv, max(a, k - h), 1)[1])
        t1 = np.array(sc.curve_eval(crv, min(b, k + h), 1)[1])
        n0, n1 = np.linalg.norm(t0), np.linalg.norm(t1)
        if n0 < 1e-300 or n1 < 1e-300:
            return False
        if math.degrees(math.acos(max(-1.0, min(1.0, float(t0 @ t1) / (n0 * n1))))) > tol_deg:
            return False
    return True


def curve_of(spec):
    """The part of the curve the draft is built on (as the history builds it)."""
    from . import sc
    from .surftools import curve_world
    if "edge" in spec:
        from .trimedge import curve
        crv = curve(spec["surfaces"][0], spec["edge"])
    else:
        crv = curve_world(bpy.data.objects[spec["curves"][0]])
    if spec.get("range"):
        from .draftcorner import curve_range
        crv = curve_range(sc, crv, *spec["range"])
    return crv


def rail_of(spec, n=129):
    """Positions 0 .. 1 (by arc length), points and tangents of the curve the draft is built on."""
    from . import sc
    crv = curve_of(spec)
    a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
    tt = np.linspace(a, b, 4 * n + 1)
    r = [sc.curve_eval(crv, float(t), 1) for t in tt]
    P, T = np.array([q[0] for q in r]), np.array([q[1] for q in r])
    T /= np.maximum(np.linalg.norm(T, axis=1), 1e-300)[:, None]
    sl = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    return {"s": sl / sl[-1], "p": P, "t": T, "crv": crv}


def at(rail, s, key):
    return np.array([np.interp(s, rail["s"], rail[key][:, i]) for i in range(3)])


def rulings(name, rail, pts):
    """(base, end) of the built surface's ruling at each manipulator."""
    from . import sc
    from .surftools import surface_world
    S = surface_world(name)
    v1 = float(S[3][-1])
    out = []
    for s, _a, _l in pts:
        B = at(rail, s, "p")
        u, _v, _d = sc.surface_closest(S, tuple(map(float, B)))
        out.append((B, np.array(sc.surface_eval(S, [(u, v1)])[0][0])))
    return out


def _parts(i):
    """Base dot, middle dot, arrow head of manipulator i (during a drag: as dragged)."""
    B, E = _state["rulings"][i]
    d = _state["drag"]
    if d is not None and d["i"] == i and d.get("ruling") is not None:
        B, E = d["ruling"]
    return B, 0.5 * (B + E), E


# --------------------------------------------------------------------------- picking

def hit(region, rv3d, mouse):
    """What is under the mouse: ("P", i) a base dot, ("A", i) a middle dot, ("L", i) an arrow head, ("G", s) the curve, or None."""
    rail, pts = _state["rail"], _state["points"]
    if rail is None or pts is None or _state["rulings"] is None:
        return None
    best = (PICK_PX, None)
    for i in range(len(pts)):
        for kind, q in zip("PAL", _to_px(region, rv3d, _parts(i))):
            if q is not None and math.dist(q, mouse) < best[0]:
                best = (math.dist(q, mouse), (kind, i))
    if best[1] is not None:
        return best[1]
    d, s = rail_s(region, rv3d, mouse)
    return ("G", s) if d < PICK_PX else None


def rail_s(region, rv3d, mouse):
    rail = _state["rail"]
    d, k, t = _poly_dist(mouse, _to_px(region, rv3d, rail["p"]))
    if k < 0:
        return float("inf"), None
    return d, float(rail["s"][k] + t * (rail["s"][k + 1] - rail["s"][k]))


def _ray(region, rv3d, mouse):
    from . import viewmath
    o = np.array(viewmath.region_2d_to_origin_3d(region, rv3d, mouse), dtype=float)
    v = np.array(viewmath.region_2d_to_vector_3d(region, rv3d, mouse), dtype=float)
    return o, v / np.linalg.norm(v)


def along_line(region, rv3d, mouse, B, u):
    """The parameter (length along the unit vector u from B) of the line's point nearest the mouse ray; None when seen end-on."""
    o, v = _ray(region, rv3d, mouse)
    w, b = B - o, float(u @ v)
    den = 1.0 - b * b
    if den < 1e-6:
        return None
    return float((b * float(v @ w) - float(u @ w)) / den)


def in_plane_angle(region, rv3d, mouse, B, t, e1):
    """The angle (degrees) about t of the mouse's place in the plane through B normal to t, from e1; None when seen edge-on."""
    o, v = _ray(region, rv3d, mouse)
    den = float(v @ t)
    if abs(den) < 0.05:
        return None
    q = o + v * (float((B - o) @ t) / den) - B
    return math.degrees(math.atan2(float(q @ np.cross(t, e1)), float(q @ e1)))


# --------------------------------------------------------------------------- drawing

def _draw_view():
    rail, pts = _state["rail"], _state["points"]
    if not _state["running"] or rail is None or pts is None or _state["rulings"] is None:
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
    for i in range(len(pts)):
        B, _M, E = _parts(i)
        on = _state["sel"] is not None and _state["sel"][1] == i
        strip([B, E], SEL_RGBA if on else MANIP_RGBA, 3.0)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    rail, pts, ctx = _state["rail"], _state["points"], bpy.context
    if not _state["running"] or rail is None or pts is None or ctx.region is None or ctx.region_data is None \
            or _state["rulings"] is None:
        return
    per_mm, sel, font, spec = _per_mm(ctx), _state["sel"], 0, _state["spec"]
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    blf.size(font, 13)
    for i, (s, a, ln) in enumerate(pts):
        B, M, E = _to_px(ctx.region, ctx.region_data, _parts(i))
        for kind, q, txt in (("P", B, f"{s:.3f}"), ("A", M, f"{draft_angle(spec, a):.4g}\u00b0"), ("L", E, f"{ln / per_mm:.4g}")):
            if q is None:
                continue
            on = sel == (kind, i)
            rgba = SEL_RGBA if on else MANIP_RGBA
            if kind == "L":                                 # the arrow head: a triangle pointing away from the base
                d = np.array(q) - np.array(B if B is not None else q)
                d = d / (np.linalg.norm(d) or 1.0)
                nrm = np.array([-d[1], d[0]])
                tri = [tuple(np.array(q) + 2 * BALL_PX * d), tuple(np.array(q) + BALL_PX * nrm), tuple(np.array(q) - BALL_PX * nrm)]
            else:
                ring = [(q[0] + BALL_PX * math.cos(t), q[1] + BALL_PX * math.sin(t)) for t in np.linspace(0.0, 2.0 * math.pi, 17)]
                tri = [p for r0, r1 in zip(ring, ring[1:]) for p in (q, r0, r1)]
            sh.uniform_float("color", rgba)
            batch_for_shader(sh, 'TRIS', {"pos": tri}).draw(sh)
            blf.color(font, *rgba)
            blf.position(font, q[0] + 9, q[1] + 7, 0)
            blf.draw(font, f"{_state['typed']}_" if on and _state["typed"] else txt)


# --------------------------------------------------------------------------- applying a change

def option_rows(spec, pts, flip_angle, length_mode):
    """The manipulators in the Draft tool's own terms: [[position, Draft angle, Length]] (Length in scene units)."""
    proj = length_mode == "PROJECTED" and not spec.get("projected")

    def op(a, ln):
        a = draft_angle(spec, a)
        a = -a if flip_angle else a
        return a, ln * math.cos(math.radians(a)) if proj else ln
    return [[s, *op(a, ln)] for s, a, ln in pts]


def _write_operator_options(context, spec, pts):
    """The manipulators as the options of the last Draft (if it built this one), for its window and a redo."""
    from .floatopts import accept_values
    ops = context.window_manager.operators
    if not ops or ops[-1].bl_idname != "SURFCORE_OT_draft":
        return
    p = ops[-1].properties
    try:
        ins = json.loads(p.sc_inputs or "[]")
    except ValueError:
        return
    if not any(n in ins for n in spec.get("curves", [])[:1] + spec.get("surfaces", [])[:1]):
        return
    rows = option_rows(spec, pts, p.flip_angle, p.length_mode)
    p.angle, p.length = rows[0][1], rows[0][2]
    p.variable = "OFF"
    p.draft_points = json.dumps(rows) if len(rows) > 1 else ""
    accept_values(context.window_manager)           # written by code: no redo


def _write_records(obs, pts):
    """The tool written down on each surface (Query Edit opens it from there) with the manipulators' values."""
    from .history import TOOL_KEY
    from .units import to_metres
    for o in obs:
        try:
            rec = json.loads(o[TOOL_KEY]) if TOOL_KEY in o else None
        except ValueError:
            continue
        if not rec or rec.get("op") != "surfcore.draft":
            continue
        opt, spec = rec["options"], _spec(o)
        rows = option_rows(spec, _points(spec), opt.get("flip_angle", False), opt.get("length_mode", "DEFAULT"))
        opt.update(angle=rows[0][1], length=to_metres(rows[0][2]), variable="OFF", draft_points=json.dumps(rows) if len(rows) > 1 else "")
        o[TOOL_KEY] = json.dumps(rec)


def apply_points(context, pts):
    """Everything this run built on the curve, built again with these manipulators. False (and all as before) when that fails."""
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    ob = bpy.data.objects.get(_state["name"] or "")
    if ob is None:
        return False
    obs, pts = members(ob), sorted(pts)
    old = {o.name: o[BUILD_KEY] for o in obs}
    sg0 = math.copysign(1.0, _spec(ob)["angle"])
    try:
        for o in obs:
            spec = json.loads(old[o.name])
            f = math.copysign(1.0, spec["angle"]) * sg0 if spec["tool"] == "FLANGE" else 1.0
            for k in ("points", "end_angle", "end_length"):
                spec.pop(k, None)
            spec["angle"], spec["length"] = float(pts[0][1]) * f, float(pts[0][2])
            if len(pts) > 1:
                spec["points"] = [[float(s), float(a) * f, float(ln)] for s, a, ln in pts]
            make_or_update(o, spec, o.name, o.users_collection)
    except (ValueError, np.linalg.LinAlgError) as e:
        for o in obs:
            o[BUILD_KEY] = old[o.name]
        update_builds_using([], build=[o.name for o in obs])
        _state["note"], _state["points"] = f"not changed: {e}", _points(json.loads(old[ob.name]))
        _state["rulings"] = rulings(ob.name, _state["rail"], _state["points"])
        return False
    update_builds_using([], build=[o.name for o in obs])
    _write_records(obs, pts)
    _state["points"], _state["note"], _state["spec"] = pts, "", _spec(ob)
    _state["rulings"] = rulings(ob.name, _state["rail"], pts)
    _write_operator_options(context, _state["spec"], pts)
    return True


def load(name):
    """Take the draft `name` as the one the manipulators edit."""
    ob = bpy.data.objects.get(name)
    if not is_draft(ob):
        return False
    spec = _spec(ob)
    if any(bpy.data.objects.get(n) is None for n in spec.get("curves", [])[:1] + spec.get("surfaces", [])[:1]):
        return False
    rail, pts = rail_of(spec), _points(spec)
    _state.update(name=name, points=pts, rail=rail, spec=spec, rulings=rulings(name, rail, pts), sel=None, typed="", drag=None,
                  note="")
    return True


def add_point(sc, pts, s):
    """A manipulator added at s with the angle and length there (the shape is kept or nearly so); refused on a curve with a corner
    (Alias: only G1 curves)."""
    if any(abs(s - p[0]) < NEAR for p in pts):
        return None, "too near another manipulator"
    if len(pts) == 1 and not is_g1(sc, _state["rail"]["crv"]):
        return None, "only G1 (or greater) input curves allow a variable angle or length"
    if len(pts) > 1:
        a, ln = float(value_law([(p[0], p[1]) for p in pts])(s)), float(value_law([(p[0], p[2]) for p in pts])(s))
    else:
        a, ln = pts[0][1], pts[0][2]
    new = (float(s), a, ln)
    return sorted(pts + [new]), new


def _between(pts, i, s):
    lo = pts[i - 1][0] + NEAR if i > 0 else 0.0
    hi = pts[i + 1][0] - NEAR if i < len(pts) - 1 else 1.0
    return min(max(s, lo), hi)


def _tilt(spec, a):
    """The ruling's angle to the pull (Type Draft) or to the surface (Type Normal: the flange angle)."""
    return math.radians(draft_angle(spec, a))


def _clamp_angle(spec, a):
    if spec.get("tool") == "DRAFT":
        return min(max(a, -89.0), 89.0)
    return math.copysign(min(max(abs(a), 1.0), 179.0), a)


def dragged(region, rv3d, mouse, d, pts):
    """The manipulator of the drag `d` with the mouse here; also d["ruling"] for drawing it while dragging."""
    i, spec = d["i"], _state["spec"]
    s, a, ln = pts[i]
    B, E = _state["rulings"][i]
    if d["kind"] == "P":
        new = rail_s(region, rv3d, mouse)[1]
        return (s if new is None else _between(pts, i, new), a, ln)
    u = (E - B) / max(np.linalg.norm(E - B), 1e-300)
    if d["kind"] == "L":
        now = along_line(region, rv3d, mouse, B, u)
        if now is None or d["from_val"] is None:
            return pts[i]
        grow = now - d["from_val"]
        k = math.cos(_tilt(spec, a)) if spec.get("projected") and spec.get("tool") == "DRAFT" else 1.0
        new = d["len"] + grow * k
        d["ruling"] = (B, B + u * (np.linalg.norm(E - B) + grow))
        return (s, a, new)
    t = at(_state["rail"], s, "t")
    now = in_plane_angle(region, rv3d, mouse, B, t, u)
    if now is None or d["from_val"] is None:
        return pts[i]
    turn = now - d["from_val"]
    side = float(spec.get("side", 1.0))
    sgn = -side if spec.get("tool") == "DRAFT" else side        # how the history's angle turns the ruling about the tangent
    new = _clamp_angle(spec, d["ang"] + sgn * turn)
    r = math.radians(sgn * (new - d["ang"]))
    w = u * math.cos(r) + np.cross(t, u) * math.sin(r)
    d["ruling"] = (B, B + w * np.linalg.norm(E - B))
    return (s, new, ln)


def apply_typed(context, text):
    """A typed value for the active part: the position, the draft angle (degrees) or the length (mm)."""
    (kind, i), pts, spec = _state["sel"], list(_state["points"]), _state["spec"]
    try:
        x = float(text)
    except ValueError:
        _state["note"] = f"not a number: {text}"
        return False
    s, a, ln = pts[i]
    if kind == "P":
        if abs(_between(pts, i, x) - x) > 1e-9:
            _state["note"] = "the position must lie between its neighbours, in 0 .. 1"
            return False
        pts[i] = (x, a, ln)
    elif kind == "A":
        if not -89.0 <= x <= 89.0:
            _state["note"] = "the draft angle must lie in -89 .. 89"
            return False
        pts[i] = (s, spec_angle(spec, x), ln)
    else:
        pts[i] = (s, a, x * _per_mm(context))
    return apply_points(context, pts)


def delete_point(context, i):
    pts = list(_state["points"])
    if len(pts) < 2:
        _state["note"] = "one manipulator stays"
        return False
    del pts[i]
    _state["sel"], _state["typed"] = None, ""
    if len(pts) == 1:                               # one left: the angle and length are constant again, at its values
        pts = [(0.5, pts[0][1], pts[0][2])]
    return apply_points(context, pts)


# --------------------------------------------------------------------------- the modal operator

STATUS = ("Draft: drag a manipulator's base dot along the curve, its middle dot for the angle, its arrow head for the length, or "
          "click one and type a value + Enter; Shift+click on the curve adds a manipulator, Shift+click on a base dot deletes it; "
          "Esc: done")
_KEYS = {**{k: str(i) for i, k in enumerate(("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"))},
         **{f"NUMPAD_{i}": str(i) for i in range(10)}, "PERIOD": ".", "NUMPAD_PERIOD": ".", "MINUS": "-", "NUMPAD_MINUS": "-"}


class SURFCORE_OT_draft_manip(bpy.types.Operator):
    """Multi-Surface Draft's manipulators (Alias): add, drag, type and delete angle / length manipulators along the curve"""
    bl_idname = "surfcore.draft_manip"
    bl_label = "Draft Manipulators"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps the Draft
    draft: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        try:
            ok = load(self.draft)
        except (ValueError, KeyError) as e:
            self.report({'WARNING'}, f"Draft: {e}")
            ok = False
        if not ok:
            return {'CANCELLED'}
        if _state["running"]:
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)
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
        if not is_draft(ob) or getattr(self, "_sid", None) != prompts._session["id"]:
            return False
        sel = {o.name for o in context.selected_objects}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and o.parent}
        return bool(sel & {o.name for o in members(ob)})

    def modal(self, context, event):
        from .prompts import _viewport_at, drag_pane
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
        click(context, region, rv3d, mouse, event.type, event.shift)
        if _state["drag"] is not None:
            drag_pane(_state["drag"], region)
        self._status(context)
        return {'RUNNING_MODAL'} if _state["drag"] is not None or _state["sel"] is not None or event.shift else {'PASS_THROUGH'}

    def _dragging(self, context, event, where):
        from .prompts import drag_pane
        if event.type == 'MOUSEMOVE' and where is not None:
            _win, area, region = where
            region = drag_pane(_state["drag"], region)
            rv3d, mouse = region.data, (event.mouse_x - region.x, event.mouse_y - region.y)
            move(region, rv3d, mouse)
            _tag_redraw(context)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            release(context)
            self._status(context)
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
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


def click(context, region, rv3d, mouse, button, shift):
    """A press: delete, add, or pick a part to drag / type."""
    from . import sc
    h = hit(region, rv3d, mouse)
    pts = list(_state["points"])
    if button == 'RIGHTMOUSE':
        if shift and h is not None and h[0] != "G":
            delete_point(context, h[1])
        return
    if shift:
        if h is not None and h[0] == "P":
            delete_point(context, h[1])
            return
        s = rail_s(region, rv3d, mouse)
        if s[1] is None or s[0] >= PICK_PX:
            return
        new_pts, new = add_point(sc, pts, s[1])
        if new_pts is None:
            _state["note"] = new
            return
        _state["sel"], _state["typed"] = ("A", new_pts.index(new)), ""
        apply_points(context, new_pts)
        return
    if h is None or h[0] == "G":
        _state["sel"], _state["typed"] = None, ""
        _tag_redraw(context)
        return
    i = h[1]
    _state["sel"], _state["typed"] = h, ""
    B, E = _state["rulings"][i]
    u = (E - B) / max(np.linalg.norm(E - B), 1e-300)
    start = None
    if h[0] == "L":
        start = along_line(region, rv3d, mouse, B, u)
    elif h[0] == "A":
        start = in_plane_angle(region, rv3d, mouse, B, at(_state["rail"], pts[i][0], "t"), u)
    _state["drag"] = {"kind": h[0], "i": i, "from": mouse, "moved": False, "from_val": start, "ang": pts[i][1],
                      "len": pts[i][2], "ruling": None}


def move(region, rv3d, mouse):
    """A drag goes on: the dragged manipulator as the mouse is now (built on release)."""
    d = _state["drag"]
    d["moved"] = d["moved"] or math.dist(mouse, d["from"]) > 2
    if d["moved"]:
        pts = list(_state["points"])
        pts[d["i"]] = dragged(region, rv3d, mouse, d, pts)
        _state["points"] = pts


def release(context):
    d = _state["drag"]
    _state["drag"] = None
    if d is not None and d["moved"]:
        return apply_points(context, list(_state["points"]))
    return False


def start(name):
    from .history import _view_override
    over = _view_override(bpy.context)
    if over is not None:
        with over:
            try:
                bpy.ops.surfcore.draft_manip('INVOKE_DEFAULT', draft=name)
            except RuntimeError as e:
                print(f"surfcore: Draft's manipulators: {e}")


def start_later(name):
    bpy.app.timers.register(lambda: start(name), first_interval=0.05)


def _remove_handlers():
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


CLASSES = (SURFCORE_OT_draft_manip,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    _state["running"] = False
    _remove_handlers()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
