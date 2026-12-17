# SPDX-License-Identifier: GPL-3.0-or-later
"""The tangent manipulator of Blend Curve Edit and its maths, after Alias 2027.1 (measured 2026-12-16,
alias_check/BLEND_CURVE_2027.md, "Blend Curve Edit").

The active end blend point shows, at fixed sizes on screen: an arrow along the blend's tangent with a square and a
circle on it, the axis lines of the curve it sits on (U along the curve, the normal across it) and a dotted arc.
- square: the tangent magnitude f (1 = Alias' default length), 1/1280 per pixel dragged right or up;
- circle (G2 or more): the curvature magnitude c (1 = default), 1/1280 per pixel;
- smaller circle behind it (G3, G4): the magnitude t of the curvature's change (1 = default), 1/1280 per pixel;
- arc: the tangent turns to the mouse's direction from the point;
- axis line: the tangent along that axis;
- the point itself: slides along its curve.
A handle is grabbed on its outline and stays active (white): a drag that starts anywhere else goes on with it, Tab types
its value (with the point itself active: its position 0 .. 1 along the curve).
Shift+click picks the other end blend point too (again: unpicks it): the manipulator stays on the first one and its
magnitudes change on both by the same ratio, as Alias. With the arc both tangents turn by the same angle, each from its own curve
(Alias' arc gives no consistent result with two points picked). Shift+click on an end blend point of another blend picks it
as well (MORE_PROP); it changes by the same rule.

The blend with these values: blendform.py. Compared with Alias: every pair of constraints Relaxed at degree 5, G2 / G2 Tight.
"""
import json
import math

import bpy
import numpy as np
from bpy.props import StringProperty
from . import viewmath as view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

HANDLE_PROP = "surfcore_blend_handle"        # scene: the active handle "square" / "circle" / "arc" / "point" or ""
BOTH_PROP = "surfcore_blend_edit_both"       # scene: both end blend points are picked (Shift+click)
MORE_PROP = "surfcore_blend_edit_more"       # scene: end blend points picked on other blends, JSON [[blend, "a" / "b"], ..]
PER_PX = 1.0 / 1280.0
SQUARE_PX, CIRCLE_PX, THIRD_PX, ARROW_PX = 149.0, 173.0, 212.0, (248.0, 287.0)      # along the tangent from the point
SQUARE_R, CIRCLE_R, THIRD_R, ARROW_R = 15.0, 12.0, 7.0, 13.0
RINGS = {"circle": (CIRCLE_PX, CIRCLE_R), "third": (THIRD_PX, THIRD_R)}
KEYS = {"square": "t", "circle": "c", "third": "j"}                # the link's keys (with "a" / "b")
U_PX, V_PX, ARC_PX = (25.0, 124.0), (17.0, 92.0), (93.0, 65.0)
HIT_PX = 7.0
NAMES = {"square": "tangent magnitude", "circle": "curvature magnitude", "third": "curvature change magnitude",
         "arc": "tangent angle", "point": "position on the curve"}

# --------------------------------------------------------------------------- the values of a blend link

def turned(crv, end, rot):
    """The input curve turned about its blend end by rot = [x, y, z, degrees] (None: as it is)."""
    if not rot:
        return crv
    o = np.asarray(crv[2][-1] if end == "end" else crv[2][0], dtype=np.float64)
    n = np.asarray(rot[:3], dtype=np.float64)
    n = n / np.linalg.norm(n)
    a = math.radians(rot[3])
    K = np.array([[0, -n[2], n[1]], [n[2], 0, -n[0]], [-n[1], n[0], 0]])
    R = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)
    return crv[0], crv[1], [tuple(map(float, o + R @ (np.asarray(p, dtype=np.float64) - o))) for p in crv[2]], crv[3]


def changed(link, sides="ab"):
    """Whether an end of the blend has a magnitude other than 1 or a turned tangent."""
    return any(link.get("r" + s) or any(float(link.get(x + s, 1.0)) != 1.0 for x in "tcj") for s in sides)


def levels(link):
    """The continuities ("G0" ..) the blend is built with: a turned tangent counts as G1, as does a G0 end with a magnitude."""
    return ["G1" if link.get("r" + s) or link["l" + s] == "G0" and changed(link, s) else link["l" + s] for s in "ab"]


def edits(link, s):
    """The edits of end `s` as blendform.blend takes them."""
    return {"f": float(link.get("t" + s, 1.0)), "c": float(link.get("c" + s, 1.0)), "j": float(link.get("j" + s, 1.0))}


def handles(link, side):
    """The magnitude handles of an end blend point (Alias: G2 square and circle, G3 and G4 a third one, else the square; a
    turned tangent holds no curvature, so only the square then)."""
    from .blendform import CAP
    level = min(int(link["l" + side][1]), CAP.get(int(link.get("degree", 5)), 4))
    if link.get("r" + side) or link.get("kind") == "ffcurve" or level < 2:
        return ("square",)
    return ("square", "circle") if level == 2 else ("square", "circle", "third")


# --------------------------------------------------------------------------- the manipulator

def tangents(ob, side):
    """(point, the blend's unit tangent into the blend, the input curve's, the unit normal axis) at an end blend point,
    or None. The normal axis lies in the plane of the tangent and the other blend point; positive angles turn towards
    it, counter-clockwise seen from +Z (Alias 2027.1 in the Top view)."""
    from . import blend_end_tuple, blend_input, sc
    link = json.loads(ob["sc_blend"])
    if link.get("kind") == "ffcurve":
        return None
    crv, other = [blend_input(bpy.data.objects.get(link[s]), link["end_" + s], link.get("p" + s),
                              blend_end_tuple(link, s)) for s in ((side, "b") if side == "a" else (side, "a"))]
    end = link["end_" + side]

    def into(t):
        k = t[1]
        r = sc.curve_eval(t, float(k[len(k) - t[0] - 1]) if end == "end" else float(k[t[0]]), 1)
        d = np.asarray(r[1], dtype=np.float64)
        return np.asarray(r[0], dtype=np.float64), d / (np.linalg.norm(d) or 1.0) * (1.0 if end == "end" else -1.0)
    p, u = into(crv)
    t = into(turned(crv, end, link.get("r" + side)))[1]
    oe = link["end_b" if side == "a" else "end_a"]
    q = np.asarray(other[2][-1] if oe == "end" else other[2][0], dtype=np.float64) - p
    v = q - u * float(q @ u)
    if np.linalg.norm(v) < 1e-6 * (np.linalg.norm(q) or 1.0):      # the other point straight ahead: any normal
        v = np.cross(u, np.eye(3)[int(np.argmin(np.abs(u)))])
    v = v / np.linalg.norm(v)
    n = np.cross(u, v)
    big = int(np.argmax(np.abs(n) * (1.0, 1.001, 1.002)))         # seen from + of the axis nearest to the plane's normal
    return p, t, u, v if n[big] > 0 else -v


def layout(context, ob, side):
    """Screen positions: {"o": point, "t": unit direction of the arrow, "u", "v": the axes' unit directions}; a
    direction seen end-on is None."""
    got = tangents(ob, side)
    if got is None:
        return None
    region, rv3d = context.region, context.region_data
    p = Vector(got[0])
    o = view3d_utils.location_3d_to_region_2d(region, rv3d, p)
    if o is None:
        return None
    w = (view3d_utils.region_2d_to_location_3d(region, rv3d, (o.x + 1, o.y), p) -
         view3d_utils.region_2d_to_location_3d(region, rv3d, o, p)).length or 1e-6
    out = {"o": o, "p": got[0], "t3": got[1], "u3": got[2], "v3": got[3]}
    for name, d in zip("tuv", got[1:]):
        s = view3d_utils.location_3d_to_region_2d(region, rv3d, p + Vector(d) * (w * 10))
        e = None if s is None else (s - o) / 10
        out[name] = e.normalized() if e is not None and e.length > 0.05 else None
    out["handles"] = handles(json.loads(ob["sc_blend"]), side)
    out["side"] = -1.0 if value(json.loads(ob["sc_blend"]), side, "arc") < 0 else 1.0     # the arc is on the angle's side
    return out


def _arc(L):
    u, v = L["u"], L["v"]
    if u is None or v is None:
        return []
    v = v * L.get("side", 1.0)
    return [L["o"] + u * (ARC_PX[0] * math.cos(a)) + v * (ARC_PX[1] * math.sin(a))
            for a in (math.pi / 2 * i / 24 for i in range(25))]


def _seg_dist(m, a, b):
    ab = b - a
    f = 0.0 if ab.length_squared == 0 else max(0.0, min(1.0, (m - a).dot(ab) / ab.length_squared))
    return (a + ab * f - m).length


def _square(L):
    c, t = L["o"] + L["t"] * SQUARE_PX, L["t"]
    n = Vector((-t.y, t.x))
    return [c + t * (SQUARE_R * a) + n * (SQUARE_R * b) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def hit(L, mouse):
    """The handle under the mouse: "square", "circle", "third", "arc", "u", "v" or None."""
    m = Vector(mouse)
    if L is None or (m - L["o"]).length < 12.0:              # the point itself
        return None
    if L["t"] is not None:
        q = _square(L)
        d = {"square": min(_seg_dist(m, q[i], q[(i + 1) % 4]) for i in range(4))}
        d.update({h: abs((m - L["o"] - L["t"] * RINGS[h][0]).length - RINGS[h][1]) for h in L["handles"] if h in RINGS})
        k = min(d, key=d.get)
        if d[k] < HIT_PX:
            return k
    arc = _arc(L)
    if arc and min(_seg_dist(m, a, b) for a, b in zip(arc, arc[1:])) < HIT_PX:
        return "arc"
    for k, span in (("u", U_PX), ("v", V_PX)):
        if L[k] is not None and min(_seg_dist(m, L["o"] + L[k] * s * span[0], L["o"] + L[k] * s * span[1])
                                    for s in (1, -1)) < HIT_PX:
            return k
    return None


def inside(L, mouse):
    """The handle whose shape the mouse is in ("square", "circle", "third") or None. Alias grabs a handle on its outline (hit); while no
    handle is active the inside counts here too, where Alias does nothing."""
    if L is None or L["t"] is None:
        return None
    m, q = Vector(mouse), _square(L)
    mid = (q[0] + q[2]) / 2
    r = {h: ((m - L["o"] - L["t"] * RINGS[h][0]).length, RINGS[h][1]) for h in L["handles"] if h in RINGS}
    r["square"] = ((m - mid).length, (q[1] - q[0]).length / 2)
    r = {h: d for h, (d, size) in r.items() if d < size}
    return min(r, key=r.get) if r else None


def bend(got, ob, side):
    """1 or -1: whether the blend's other end point lies on the positive side of the tangents() `got` of end `side`."""
    from .blendedit import blend_points
    q = np.asarray(blend_points(ob)["ba".index(side)], dtype=np.float64) - got[0]
    return -1.0 if float(q @ got[3]) < 0 else 1.0


def value(link, side, kind):
    if kind == "point":
        p = link.get("p" + side)
        return (1.0 if link["end_" + side] == "end" else 0.0) if p is None else float(p)
    if kind == "arc":
        r = link.get("r" + side)
        return float(r[3]) if r else 0.0
    return float(link.get(KEYS[kind] + side, 1.0))


def set_value(link, side, kind, x, L):
    """Set a handle's value in the link: f, c, or the angle in degrees from the curve's tangent towards its normal."""
    if kind == "point":
        link["p" + side] = min(max(float(x), 0.0), 1.0)
    elif kind == "square":
        link["t" + side] = max(0.01, float(x))
    elif kind in RINGS:
        link[KEYS[kind] + side] = float(x)
    elif abs(x) < 1e-9:
        link.pop("r" + side, None)
    else:
        n = np.cross(L["u3"], L["v3"])
        link["r" + side] = [float(c) for c in n / np.linalg.norm(n)] + [float(x)]


def both(context, link):
    """Whether both end blend points are picked."""
    return bool(context.scene.get(BOTH_PROP)) and link.get("kind") != "ffcurve"


def set_picked(context, ob, link, side, kind, x, L, old):
    """set_value on the manipulator's point and, with both end points picked, on the other one: magnitudes by the same
    ratio (Alias 2027.1), the arc by the same angle. `old`: the link before the change."""
    set_value(link, side, kind, x, L)
    if kind == "point" or not both(context, link):
        return
    other = "b" if side == "a" else "a"
    v0, w0 = value(old, side, kind), value(old, other, kind)
    if kind == "arc":
        got = tangents(ob, other)
        if got is not None:
            set_value(link, other, kind, value(link, side, kind), {"u3": got[2], "v3": got[3]})
    elif kind in handles(link, other):
        v1 = value(link, side, kind)
        set_value(link, other, kind, w0 * v1 / v0 if abs(v0) > 1e-9 else v1, L)


def more(context):
    """The end blend points picked on other blends: [(blend object, "a" / "b"), ...]."""
    from .blendedit import edited
    try:
        raw = json.loads(context.scene.get(MORE_PROP) or "[]")
    except ValueError:
        return []
    own, out = edited(context), []
    for name, side in raw:
        ob = context.scene.objects.get(name)
        if ob is not None and ob is not own and "sc_blend" in ob and json.loads(ob["sc_blend"]).get("kind") != "ffcurve":
            out.append((ob, side))
    return out


def set_more(context, picks):
    context.scene[MORE_PROP] = json.dumps([[ob.name, side] for ob, side in picks])


def spread(context, side, kind, old, new, links):
    """The links of the other blends with picked end points after the active point of the edited blend went from link `old`
    to `new`: magnitudes by the same ratio, the arc by the same angle towards the blend's own other end point (Alias 2027.1: -30 and +30,
    -90 and +90 degrees on two blends that bend to opposite sides). `links`: their
    links before, {name: link}. Returns {name: link}."""
    out = {}
    if kind == "point":
        return out
    v0, v1 = value(old, side, kind), value(new, side, kind)
    if kind == "arc":
        from .blendedit import edited
        own = edited(context)
        got = None if own is None else tangents(own, side)
        v1 *= 1.0 if got is None else bend(got, own, side)
    for ob, s in more(context):
        link = out.get(ob.name) or dict(links[ob.name])
        if kind == "arc":
            got = tangents(ob, s)
            if got is not None:
                set_value(link, s, kind, v1 * bend(got, ob, s), {"u3": got[2], "v3": got[3]})
        elif kind in handles(link, s):
            w0 = value(links[ob.name], s, kind)
            set_value(link, s, kind, w0 * v1 / v0 if abs(v0) > 1e-9 else v1, None)
        out[ob.name] = link
    return out


def mouse_angle(context, L, mouse):
    """Angle (degrees, from the curve's tangent towards its normal axis) of the mouse seen from the point, in the plane
    of the two axes; None when that plane is seen edge-on."""
    region, rv3d = context.region, context.region_data
    n = Vector(np.cross(L["u3"], L["v3"]))
    o = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    if abs(d.normalized().dot(n)) < 0.02:
        return None
    q = np.array(o + d * ((Vector(L["p"]) - o).dot(n) / d.dot(n))) - L["p"]
    return math.degrees(math.atan2(float(q @ L["v3"]), float(q @ L["u3"])))


def dragged(context, ob, link0, side, kind, L, m0, m1):
    """The link after dragging handle `kind` from m0 to m1 (region pixels)."""
    link = dict(link0)
    if kind == "arc":
        a = mouse_angle(context, L, m1)
        if a is not None:
            set_picked(context, ob, link, side, kind, a, L, link0)
    else:
        set_picked(context, ob, link, side, kind, value(link0, side, kind) + ((m1[0] - m0[0]) + (m1[1] - m0[1])) * PER_PX, L, link0)
    return link


class SURFCORE_OT_blend_edit_type(bpy.types.Operator):
    """Type the value of the active handle (tangent, curvature or curvature change magnitude, tangent angle in degrees), the place of an
    inner or added blend point, or, while Blend Curve Add Points appends, the next point after the end (Alias: x y z)"""
    bl_idname = "surfcore.blend_edit_type"
    bl_label = "Blend Point Value"
    bl_options = {'REGISTER', 'UNDO'}

    text: StringProperty(name="Value", description="The value, or r and the change (1 = Alias' default magnitude); for a point "
                                                    "x y z, or r dx dy dz from the last one")

    def _target(self, context):
        """(blend, side or blend point index, handle / "append" / "place"), or None."""
        from .blendedit import APPEND_PROP, active_index, edited
        ob, kind = edited(context), context.scene.get(HANDLE_PROP) or ""
        i = active_index(context)
        if ob is not None and context.scene.get(APPEND_PROP) == ob.name:
            return ob, i, "append"
        if ob is not None and i > 1:
            return ob, i, "place"
        return (ob, ("a", "b")[i], kind) if ob is not None and i < 2 and kind in NAMES else None

    def invoke(self, context, event):
        got = self._target(context)
        if got is None:
            self.report({'WARNING'}, "Blend Curve Edit: click the square, a circle or the arc of a blend point first")
            return {'CANCELLED'}
        self.text = ""
        title = {"append": "Enter the next blend point: x y z, or r dx dy dz",
                 "place": "Enter the blend point's position: x y z, or r dx dy dz"}.get(got[2])
        return context.window_manager.invoke_props_dialog(self, title=title or f"Enter {NAMES[got[2]]}")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        from .blendedit import _link, _update
        got = self._target(context)
        if got is None:
            return {'CANCELLED'}
        ob, side, kind = got
        link = _link(ob)
        if kind in ("append", "place"):
            return self._point(context, ob, side, kind, link)
        t = self.text.strip().lower().replace(",", ".")
        try:
            x = float(t[1:]) + value(link, side, kind) if t.startswith("r") else float(t)
            p, t3, u3, v3 = tangents(ob, side)
            old = dict(link)
            set_picked(context, ob, link, side, kind, x, {"u3": u3, "v3": v3}, old)
            others = spread(context, side, kind, old, link, {o.name: _link(o) for o, _s in more(context)})
            _update(ob, link)
            for name, other in others.items():
                _update(bpy.data.objects[name], other)
        except (ValueError, TypeError) as e:
            self.report({'WARNING'}, f"Blend Curve Edit: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


    def _point(self, context, ob, i, kind, link):
        """A typed point: appended after the end (Alias' prompt "Add a new constraint using the mouse OR entering an xyz
        location."), or the new place of the active inner / added point."""
        from .blendedit import ACTIVE_PROP, _update, append_point, blend_points, point_list
        from .curves import _parse_point
        pts = blend_points(ob)
        try:
            if kind == "append":
                last = pts[-1] if link.get("after") else pts[1]
                context.scene[ACTIVE_PROP] = append_point(ob, _parse_point(self.text, last))
            else:
                lst, j = point_list(link, i)
                link[lst][j]["p"] = [float(x) for x in _parse_point(self.text, pts[i])]
                _update(ob, link)
        except (ValueError, TypeError, IndexError) as e:
            self.report({'WARNING'}, f"Blend Curve Edit: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


def _dashes(a, b, on, off):
    d, out = (b - a), []
    n = d.length
    if n < 1e-6:
        return out
    d, s = d / n, 0.0
    while s < n:
        out += [a + d * s, a + d * min(n, s + on)]
        s += on + off
    return out


def draw(context, ob, side, shader):
    """The manipulator of end blend point `side` (called from Blend Curve Edit's draw handler)."""
    L = layout(context, ob, side)
    if L is None:
        return
    active = context.scene.get(HANDLE_PROP) or ""
    blue, white = (0.4, 0.85, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0)
    o = L["o"]
    jobs = []
    for k, span, col in (("u", U_PX, (0.1, 0.75, 0.1, 1.0)), ("v", V_PX, (0.55, 0.55, 0.95, 1.0))):
        if L[k] is not None:
            jobs.append(([q for s in (1, -1) for q in _dashes(o + L[k] * s * span[0], o + L[k] * s * span[1], 6, 3)], col))
    arc = _arc(L)
    if arc:
        jobs.append(([q for q in arc[:24]], white if active == "arc" else (0.55, 0.55, 0.95, 1.0)))
    if L["t"] is not None:
        t = L["t"]
        n = Vector((-t.y, t.x))
        rings = [h for h in L["handles"] if h in RINGS]
        far = sum(RINGS[rings[-1]]) if rings else SQUARE_PX + SQUARE_R
        jobs.append(([o + t * 16, o + t * (SQUARE_PX - SQUARE_R), o + t * far, o + t * ARROW_PX[0]], blue))
        b0, b1, tip = o + t * ARROW_PX[0] + n * ARROW_R, o + t * ARROW_PX[0] - n * ARROW_R, o + t * ARROW_PX[1]
        jobs.append(([b0, b1, b1, tip, tip, b0], blue))
        q = _square(L)
        jobs.append(([x for i in range(4) for x in (q[i], q[(i + 1) % 4])], white if active == "square" else blue))
        for h in rings:
            c = o + t * RINGS[h][0]
            ring = [c + Vector((math.cos(a), math.sin(a))) * RINGS[h][1] for a in (2 * math.pi * i / 24 for i in range(25))]
            jobs.append(([x for a, b in zip(ring, ring[1:]) for x in (a, b)], white if active == h else blue))
    for pts, col in jobs:
        if pts:
            shader.uniform_float("color", col)
            batch_for_shader(shader, 'LINES', {"pos": [(p.x, p.y) for p in pts]}).draw(shader)
