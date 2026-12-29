# SPDX-License-Identifier: GPL-3.0-or-later
"""Blend Curve Edit (Alias Blend Curve Toolbox > edit): change a live blend curve after it is made.

    click a blend curve       its two blend points get handles (the white one is active)
    square / circle / arc     of the active blend point (Alias' manipulator, blendmanip.py): tangent magnitude,
                              curvature magnitude, tangent angle; an axis line sets the tangent along it; Tab types
                              the active handle's value
    Shift+click               picks end blend points together, of this blend or others: they change together (where two lie at one
                              place: the other blend's too)
    drag a box                picks the end blend points in it (Shift: too), as Alias' Pick > Blend Point
    drag a blend point        it slides along its curve; the blend follows
    Shift+drag a blend point  the shape at that end: up = fuller, down = flatter (tangent scale)
    0 .. 4                    continuity of the picked end blend points: G0 .. G4
    inner blend points        (Blend Curve Add Points) drag in the view plane, Shift+drag turns the direction,
                              Delete / X removes the active one; Tab types its position, or (Add Points with
                              the blend picked) the next point after the end
    Enter                     done

The blend keeps its links (history): moving the input curves still updates it.
"""
import json
import math

import bpy
import gpu
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, StringProperty
from . import viewmath as view3d_utils
from .tips import tip
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

EDIT_PROP = "surfcore_blend_edit"         # scene: the blend being edited
ACTIVE_PROP = "surfcore_blend_edit_end"   # scene: 0 = side a, 1 = side b, 2.. the inner blend points
ADD_PROP = "surfcore_blend_add"           # scene: Blend Curve Add Points is on (clicks on blend curves add points)
APPEND_PROP = "surfcore_blend_append"     # scene: the blend picked at Add Points' start: clicks append points after it
LEVELS = ("G0", "G1", "G2", "G3")
BLEND_LEVELS = LEVELS + ("G4",)                  # Blend Curve Create's blends (blendform.py); Freeform Curve Blend: up to G3


def _root():
    from . import BLEND_KEY, make_or_update_blend, sc
    return BLEND_KEY, make_or_update_blend, sc


def edited(context):
    BLEND_KEY, _m, _sc = _root()
    name = context.scene.get(EDIT_PROP, "")
    ob = bpy.data.objects.get(name) if name else None
    return ob if ob is not None and BLEND_KEY in ob and ob.name in context.scene.objects else None


def _link(ob):
    BLEND_KEY, _m, _sc = _root()
    return json.loads(ob[BLEND_KEY])


def _update(ob, link):
    BLEND_KEY, make_or_update_blend, _sc = _root()
    import sys
    mod = sys.modules[__package__]
    mod._busy = True                     # the depsgraph handler skips its own updates meanwhile
    try:
        make_or_update_blend(ob, link)
    finally:
        mod._busy = False


def active_index(context):
    """Blend Curve Edit's active blend point: 0 / 1 the start / end blend point, 2.. the inner ones."""
    return int(context.scene.get(ACTIVE_PROP, 1))


def active_end(context):
    """"a" / "b" for the active end blend point; ValueError when an inner one is active."""
    i = active_index(context)
    if i > 1:
        raise ValueError("the active blend point is an inner one (Blend Curve Add Points): it is always G1")
    return ("a", "b")[i]


def other_blends(context, limit=50):
    """The other visible blends whose end blend points can be picked too (Shift+click); at most `limit` of them."""
    BLEND_KEY, _m, _sc = _root()
    own = edited(context)
    out = []
    for ob in context.visible_objects:
        if BLEND_KEY in ob and ob is not own and _link(ob).get("kind") != "ffcurve":
            out.append(ob)
            if len(out) >= limit:
                break
    return out


def edit_tool_on(context):
    """Whether Blend Curve Edit is the active tool (its picked blend points count then, not the picked curves)."""
    ws = getattr(context, "workspace", None)
    tool = ws.tools.from_space_view3d_mode(context.mode, create=False) if ws is not None else None
    return tool is not None and tool.idname == "surfcore.blend_edit_tool"


def picked_ends(context):
    """The picked end blend points [(blend, "a" / "b"), ...], the active one first; empty with an inner one active."""
    from . import blendmanip as bm
    ob, i = edited(context), active_index(context)
    if ob is None or i > 1:
        return []
    out = [(ob, "ab"[i])]
    if bm.both(context, _link(ob)):
        out.append((ob, "ab"[1 - i]))
    return out + bm.more(context)


def blend_points(ob):
    """World points of the blend points: the two end blend points (side a, side b), then the inner ones, then the
    ones appended after the end blend point."""
    from . import _planarized, blend_end_tuple
    _B, _m, sc = _root()
    link = _link(ob)
    try:
        link = _planarized(link)
    except ValueError:
        pass
    out = []
    for side in ("a", "b"):
        src = bpy.data.objects.get(link[side])
        end = link["end_" + side]
        t = _whole_curve(src) if link.get("kind") == "ffcurve" else blend_end_tuple(link, side)
        frac = link.get("p" + side)
        if frac is None:
            frac = 1.0 if end == "end" else 0.0
        k = t[1]
        lo, hi = float(k[t[0]]), float(k[len(k) - t[0] - 1])
        out.append(tuple(map(float, sc.curve_eval(t, lo + (hi - lo) * frac, 0)[0])))
    return out + [tuple(map(float, q["p"])) for q in link.get("inner") or []] + \
        [tuple(map(float, q["p"])) for q in link.get("after") or []]


def point_list(link, i):
    """("inner" | "after", index in that list) for blend point i (2..), or (None, None) for the end blend points."""
    if i < 2:
        return None, None
    n = len(link.get("inner") or [])
    return ("inner", i - 2) if i - 2 < n else ("after", i - 2 - n)


def append_location(ob, location):
    """Where Alias 2027.1 puts a blend point appended by a click (Blend Curve Add Points with the blend picked): the
    click's point on the construction plane moved onto the plane through the last blend point normal to the blend's
    end tangent (two Alias tests, alias_check/BLEND_CURVE_2027.md)."""
    from . import blend_world
    _B, _m, sc = _root()
    crv = blend_world(_link(ob))[0]
    r = sc.curve_eval(crv, crv[1][-1], 1)
    last, T = np.asarray(r[0], dtype=np.float64), np.asarray(r[1], dtype=np.float64)
    T = T / (np.linalg.norm(T) or 1.0)
    P = np.asarray(location, dtype=np.float64)
    return tuple(map(float, P - T * float(np.dot(P - last, T))))


def append_point(ob, location):
    """Blend Curve Add Points with the blend picked (Alias 2027.1): a free blend point appended after the last one;
    the blend goes on through the end blend point to it. Returns its index among the blend points."""
    link = _link(ob)
    if link.get("kind") == "ffcurve":
        raise ValueError("a Freeform Curve Blend has no blend points to add")
    after = list(link.get("after") or [])
    after.append({"p": [float(x) for x in location], "type": "LOCATION"})
    link["after"] = after
    _update(ob, link)
    return 2 + len(link.get("inner") or []) + len(after) - 1


def add_inner_point(ob, location):
    """Blend Curve Add Points: a new inner blend point (Interp Location) on the blend at the curve point nearest
    to `location`, kept in order along the curve. Returns its index among the blend points (2..)."""
    from . import blend_world
    _B, _m, sc = _root()
    link = _link(ob)
    if link.get("kind") == "ffcurve":
        raise ValueError("a Freeform Curve Blend has no blend points to add")
    crv = blend_world(link)[0]
    u, q = sc.curve_closest(crv, tuple(map(float, location)))
    after = list(link.get("after") or [])
    if after and u > sc.curve_closest(crv, blend_points(ob)[1])[0]:    # past the end blend point: among the
        us = [sc.curve_closest(crv, tuple(p["p"]))[0] for p in after]  # appended ones
        i = sum(1 for x in us if x < u)
        after.insert(i, {"p": [float(x) for x in q], "type": "LOCATION"})
        link["after"] = after
        _update(ob, link)
        return 2 + len(link.get("inner") or []) + i
    inner = list(link.get("inner") or [])
    us = [sc.curve_closest(crv, tuple(p["p"]))[0] for p in inner]
    i = sum(1 for x in us if x < u)
    inner.insert(i, {"p": [float(x) for x in q], "type": "LOCATION"})
    link["inner"] = inner
    _update(ob, link)
    return 2 + i


def _tangent_at(ob, i):
    """The blend's current unit tangent at inner blend point i (0-based among the inner points)."""
    from . import curve_segments_world, sc
    crv = curve_segments_world(ob)[0]
    u = sc.curve_closest(crv, tuple(_link(ob)["inner"][i]["p"]))[0]
    d = sc.curve_eval(crv, u, 1)[1]
    n = math.sqrt(sum(c * c for c in d)) or 1.0
    return [c / n for c in d]


def _side_curve(ob, side):
    from . import blend_end_tuple
    link = _link(ob)
    if link.get("kind") == "ffcurve":                  # Freeform Curve Blend: positions along the whole curve
        return _whole_curve(bpy.data.objects.get(link[side]))
    return blend_end_tuple(link, side)


def _frac_under_mouse(context, crv, mouse):
    """Normalized parameter (0..1) of the point of `crv` nearest to the mouse on screen."""
    _B, _m, sc = _root()
    region, rv3d = context.region, context.region_data
    pts = sc.curve_polyline(crv, 64)
    m = Vector(mouse)
    best, bd = None, None
    for i in range(len(pts) - 1):
        a = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(pts[i]))
        b = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(pts[i + 1]))
        if a is None or b is None:
            continue
        ab = b - a
        L2 = ab.length_squared
        f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - a).dot(ab) / L2))
        d = (a + ab * f - m).length
        if bd is None or d < bd:
            bd, best = d, Vector(pts[i]).lerp(Vector(pts[i + 1]), f)
    if best is None:
        return None
    u, _q = sc.curve_closest(crv, tuple(best))
    k = crv[1]
    lo, hi = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
    return (u - lo) / (hi - lo) if hi > lo else 0.0



def _closest_on_screen(context, ob, mouse):
    """The point of blend `ob` nearest to the mouse on screen (world), or None."""
    from . import blend_world
    crv = blend_world(_link(ob))[0]
    f = _frac_under_mouse(context, crv, mouse)
    if f is None:
        return None
    _B, _m, sc = _root()
    k = crv[1]
    lo, hi = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
    return tuple(map(float, sc.curve_eval(crv, lo + (hi - lo) * f, 0)[0]))

def _blend_under_mouse(context, mouse):
    BLEND_KEY, _m, sc = _root()
    region, rv3d = context.region, context.region_data
    m = Vector(mouse)
    best, bd = None, 20.0 * context.preferences.system.ui_scale
    for ob in context.visible_objects:
        if BLEND_KEY not in ob or ob.type != 'CURVE':
            continue
        sp = ob.data.splines[0]
        M = ob.matrix_world
        pts = [M @ Vector(p.co[:3]) for p in sp.points]
        try:
            from . import CV_KEY
            flat = list(ob[CV_KEY])
            pts = [M @ Vector(flat[i:i + 3]) for i in range(0, len(flat), 3)]
            deg = int(ob.get("sc_blend_deg", sp.order_u - 1))
            spans = max(1, len(pts) - deg)        # clamped uniform knots (degree-3 blends have 3 spans)
            crv = (deg, [0.0] * deg + [float(i) for i in range(spans + 1)] + [float(spans)] * deg, [tuple(p) for p in pts], None)
            poly = [Vector(p) for p in sc.curve_polyline(crv, 32)]
        except (KeyError, ValueError):
            poly = pts
        for a, b in zip(poly, poly[1:]):
            sa = view3d_utils.location_3d_to_region_2d(region, rv3d, a)
            sb = view3d_utils.location_3d_to_region_2d(region, rv3d, b)
            if sa is None or sb is None:
                continue
            ab = sb - sa
            L2 = ab.length_squared
            f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - sa).dot(ab) / L2))
            d = (sa + ab * f - m).length
            if d < bd:
                best, bd = ob, d
    return best


_box = None                                  # the box being drawn: (region pointer, x0, y0, x1, y1)


def pick_box(context, x0, y0, x1, y1, add=False):
    """Pick the end blend points of all visible blends in the box (region pixels); `add`: to the picked ones. Returns the picks."""
    from . import blendmanip as bm
    BLEND_KEY = _root()[0]
    region, rv3d = context.region, context.region_data
    (x0, x1), (y0, y1) = sorted((x0, x1)), sorted((y0, y1))
    picks = picked_ends(context) if add else []
    for ob in context.visible_objects:
        if BLEND_KEY not in ob or _link(ob).get("kind") == "ffcurve":
            continue
        for side, p in zip("ab", blend_points(ob)):
            s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
            if s is not None and x0 <= s.x <= x1 and y0 <= s.y <= y1 and (ob, side) not in picks:
                picks.append((ob, side))
    if not picks:
        return []
    ob, side = picks[0]
    twin = (ob, "b" if side == "a" else "a")
    context.scene[EDIT_PROP] = ob.name
    context.scene[ACTIVE_PROP] = "ab".index(side)
    context.scene[bm.BOTH_PROP] = twin in picks
    context.scene[bm.HANDLE_PROP] = ""
    bm.set_more(context, [x for x in picks[1:] if x != twin])
    for o in context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob
    return picks


class SURFCORE_OT_blend_edit_click(bpy.types.Operator):
    """Blend Curve Edit: click a blend curve, drag its blend points (Shift: shape)"""
    bl_idname = "surfcore.blend_edit_click"
    bl_label = "Edit Blend Point"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        context.area.tag_redraw()                   # the picked point or handle turns white at once
        ob = edited(context)
        near = None
        from . import blendmanip as bm
        self.handle = self.box = None
        act = active_index(context)
        adding = ob is not None and (context.scene.get(ADD_PROP) or context.scene.get(APPEND_PROP) == ob.name)
        if ob is not None and act < 2 and not event.shift:
            side, link = ("a", "b")[act], _link(ob)
            L = bm.layout(context, ob, side)
            kind = bm.hit(L, mouse)
            if kind is None and context.scene.get(bm.HANDLE_PROP) not in (*bm.handles(link, side), "arc"):
                kind = bm.inside(L, mouse)
            if kind in ("u", "v"):                       # an axis line: the tangent along it
                old = dict(link)
                bm.set_picked(context, ob, link, side, "arc", 0.0 if kind == "u" else 90.0, L, old)
                others = bm.spread(context, side, "arc", old, link, {o.name: _link(o) for o, _s in bm.more(context)})
                _update(ob, link)
                for name, other in others.items():
                    _update(bpy.data.objects[name], other)
                context.scene[bm.HANDLE_PROP] = ""
                return {'FINISHED'}
            if kind is not None:
                context.scene[bm.HANDLE_PROP] = kind
                self.handle = (kind, side, L)
        if ob is not None and self.handle is None:
            best = 20.0 * context.preferences.system.ui_scale
            for i, p in enumerate(blend_points(ob)):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < best:
                    near, best = i, (s - mouse).length
            on = event.shift and near is not None and near < 2 and (near == act or act < 2 and bm.both(context, _link(ob)))
            got = None if adding else self._other_point(context, mouse, best + (1.0 if on else 0.0))    # (another one at the same place)
            if got is not None:                          # an end blend point of another blend
                r = self._pick_other(context, ob, act, *got, event.shift)
                if r is not None:
                    return r
        if near is None and self.handle is None and ob is not None and act < 2 and not adding and \
                context.scene.get(bm.HANDLE_PROP) in (*bm.handles(_link(ob), ("a", "b")[act]), "arc") and _blend_under_mouse(context, mouse) in (None, ob):
            side = ("a", "b")[act]                       # a drag anywhere goes on with the active handle (Alias)
            L = bm.layout(context, ob, side)
            if L is not None:
                self.handle = (context.scene[bm.HANDLE_PROP], side, L)
        if self.handle is not None:
            self.link0, self.ob, self.m0 = _link(ob), ob, tuple(mouse)
            self.links0 = {o.name: _link(o) for o, _s in bm.more(context)}
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        context.scene[bm.HANDLE_PROP] = ""
        if near is None and ob is not None and context.scene.get(APPEND_PROP) == ob.name:
            # Alias: with the blend picked, Add Points appends a free blend point where the click is; a click on the
            # blend itself does nothing
            if _blend_under_mouse(context, mouse) is ob:
                self.report({'INFO'}, "Blend Curve Add Points: click off the blend curve to add a blend point after "
                                      "its end")
                return {'CANCELLED'}
            from .curves import construction_point, snap
            p, what = snap(context, region, rv3d, mouse, event.alt, event.ctrl, exclude=(ob.name,))
            if not what:
                p = append_location(ob, construction_point(region, rv3d, mouse))
            try:
                idx = append_point(ob, tuple(p))
            except ValueError as e:
                self.report({'WARNING'}, f"Blend Curve Add Points: {e}")
                return {'CANCELLED'}
            context.scene[ACTIVE_PROP] = idx
            return {'FINISHED'}
        if near is None:
            hit = _blend_under_mouse(context, mouse)
            if hit is None:
                if not adding and not context.scene.get(ADD_PROP):      # Pick > Blend Point: a box
                    self.box = (*mouse, *mouse)
                    self.add = bool(event.shift)
                    context.window_manager.modal_handler_add(self)
                    return {'RUNNING_MODAL'}
                self.report({'INFO'}, "Blend Curve Edit: click a blend curve")
                return {'CANCELLED'}
            if context.scene.get(ADD_PROP):     # Blend Curve Add Points: the click adds a blend point there
                loc = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, Vector(blend_points(hit)[0]))
                try:
                    near_q = _closest_on_screen(context, hit, mouse)
                    idx = add_inner_point(hit, near_q if near_q is not None else loc)
                except ValueError as e:
                    self.report({'WARNING'}, f"Blend Curve Add Points: {e}")
                    return {'CANCELLED'}
                context.scene[EDIT_PROP] = hit.name
                context.scene[ACTIVE_PROP] = idx
                return {'FINISHED'}
            context.scene[EDIT_PROP] = hit.name
            context.scene[ACTIVE_PROP] = 1
            context.scene[bm.BOTH_PROP] = False
            bm.set_more(context, [])
            for o in context.selected_objects:
                o.select_set(False)
            hit.select_set(True)
            context.view_layer.objects.active = hit
            return {'FINISHED'}
        self.act0, self.near, self.moved = act, near, False
        was_both = bool(context.scene.get(bm.BOTH_PROP))
        if near > 1 or act > 1 or (not event.shift and near != act and not was_both):
            context.scene[bm.BOTH_PROP] = False     # a plain click on a picked point keeps the picks (Alias)
            bm.set_more(context, [])
        if near < 2 and (near == act or was_both and act < 2) and not event.shift:
            context.scene[bm.HANDLE_PROP] = "point"                     # Tab types its position
        context.scene[ACTIVE_PROP] = near
        self.link0 = _link(ob)
        self.lst, self.inner = point_list(self.link0, near)
        self.ob = ob
        if self.inner is not None:              # an inner blend point: drag it in the view plane (Shift: turn it)
            self.p0 = Vector(self.link0[self.lst][self.inner]["p"])
            self.d0 = Vector(_tangent_at(ob, self.inner)) if self.lst == "inner" else None
            self.shape = bool(event.shift) and self.lst == "inner"  # appended points have no direction
            self.x0 = event.mouse_region_x
            self.m0, self.lock = tuple(mouse), {}
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        self.side = ("a", "b")[near]
        self.crv = _side_curve(ob, self.side)
        self.shape = bool(event.shift)
        self.y0 = event.mouse_region_y
        self.t0 = float(self.link0.get("t" + self.side, 1.0))
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _other_point(self, context, mouse, best):
        """(blend, "a" / "b") of the end blend point of another blend nearer to the mouse than `best` px, or None."""
        region, rv3d, got = context.region, context.region_data, None
        for o in other_blends(context):
            for side, p in zip("ab", blend_points(o)):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < best:
                    got, best = (o, side), (s - mouse).length
        return got

    def _pick_other(self, context, ob, act, other, side, shift):
        """A click on an end blend point of another blend: Shift picks / unpicks it beside the active one; a plain click on
        a picked one keeps the picks and makes it the active one. None: an ordinary click on another blend."""
        from . import blendmanip as bm
        picks = bm.more(context)
        if act > 1:
            return None
        if shift:
            picks = [x for x in picks if x != (other, side)] if (other, side) in picks else picks + [(other, side)]
            bm.set_more(context, picks)
            return {'FINISHED'}
        if (other, side) not in picks:
            return None
        picks = [x for x in picks if x != (other, side)] + [(ob, "ab"[act])]
        if context.scene.get(bm.BOTH_PROP):
            picks.append((ob, "ab"[1 - act]))
        twin = (other, "b" if side == "a" else "a")
        context.scene[EDIT_PROP] = other.name
        context.scene[ACTIVE_PROP] = "ab".index(side)
        context.scene[bm.BOTH_PROP] = twin in picks
        context.scene[bm.HANDLE_PROP] = "point"
        bm.set_more(context, [x for x in picks if x != twin])
        return {'FINISHED'}

    def _apply_inner(self, context, event):
        import copy
        link = copy.deepcopy(self.link0)
        q = link[self.lst][self.inner]
        region, rv3d, what = context.region, context.region_data, ""
        if self.shape:                          # turn the direction about the view axis
            from mathutils import Quaternion
            axis = rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))
            d = Quaternion(axis, (event.mouse_region_x - self.x0) / 100.0) @ self.d0
            q["d"] = list(d)
            if q.get("type", "LOCATION") == "LOCATION":
                q["type"] = "PARALLEL"              # Alias' type for a new direction
        else:
            from .curves import drag_point         # in the view plane, or snapped as the curve tools
            p, what = drag_point(context, region, rv3d, self.p0, self.m0, (event.mouse_region_x, event.mouse_region_y),
                                 event.alt, event.ctrl, self.lock, exclude=(self.ob.name,))
            q["p"] = list(p)
        try:
            _update(self.ob, link)
        except ValueError as e:
            context.area.header_text_set(f"Blend Curve Edit: {e}")
            return
        kind = "inner" if self.lst == "inner" else "appended"
        context.area.header_text_set(f"Blend Curve Edit: {kind} blend point {self.inner + 1} "
                                     f"({q.get('type', 'LOCATION').title()}){f'  [{what} snap]' if what else ''}   Esc / right button: cancel")

    def _apply(self, context, event):
        if self.handle is not None:
            from . import blendmanip as bm
            kind, side, L = self.handle
            link = bm.dragged(context, self.ob, self.link0, side, kind, L, self.m0, (event.mouse_region_x, event.mouse_region_y))
            try:
                _update(self.ob, link)
                for name, other in bm.spread(context, side, kind, self.link0, link, self.links0).items():
                    _update(bpy.data.objects[name], other)
            except (ValueError, np.linalg.LinAlgError) as e:
                context.area.header_text_set(f"Blend Curve Edit: {e}")
                return
            context.area.header_text_set(f"Blend Curve Edit: {bm.NAMES[kind]} {bm.value(link, side, kind):.4f}   "
                                         "Esc / right button: cancel")
            return
        if self.inner is not None:
            return self._apply_inner(context, event)
        link = dict(self.link0)
        if self.shape:
            link["t" + self.side] = max(0.05, min(20.0, self.t0 * math.exp((event.mouse_region_y - self.y0) / 150.0)))
        else:
            f = _frac_under_mouse(context, self.crv, (event.mouse_region_x, event.mouse_region_y))
            if f is None:
                return
            link["p" + self.side] = min(max(f, 0.0), 1.0)
        try:
            _update(self.ob, link)
        except ValueError as e:
            context.area.header_text_set(f"Blend Curve Edit: {e}")
            return
        val = (f"shape {link['t' + self.side]:.2f}" if self.shape else
               f"at {link['p' + self.side]:.3f} of {link[self.side]}")
        context.area.header_text_set(f"Blend Curve Edit: blend point {self.side.upper()} {val}   "
                                     "Esc / right button: cancel")

    def _toggle(self, context):
        """Shift+click on an end blend point: pick it too, or unpick it (Alias)."""
        from .blendmanip import BOTH_PROP, more, set_more
        if self.near > 1 or self.act0 > 1:
            return
        on = bool(context.scene.get(BOTH_PROP))
        picks = more(context)
        if not on and self.near == self.act0 and picks:     # unpicked: the manipulator goes to another blend's point
            ob, side = picks[0]
            context.scene[EDIT_PROP] = ob.name
            context.scene[ACTIVE_PROP] = "ab".index(side)
            twin = (ob, "b" if side == "a" else "a")
            context.scene[BOTH_PROP] = twin in picks
            set_more(context, [x for x in picks[1:] if x != twin])
            context.area.tag_redraw()
            return
        if on:                                          # unpicked: the manipulator goes to the other one
            context.scene[ACTIVE_PROP] = 1 - self.near
        else:
            context.scene[ACTIVE_PROP] = self.act0
        context.scene[BOTH_PROP] = not on and self.near != self.act0
        context.area.tag_redraw()

    def _modal_box(self, context, event):
        global _box
        if event.type == 'MOUSEMOVE':
            self.box = (*self.box[:2], event.mouse_region_x, event.mouse_region_y)
            _box = (context.region.as_pointer(), *self.box)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            _box = None
            x0, y0, x1, y1 = self.box
            if max(abs(x1 - x0), abs(y1 - y0)) < 3:             # a click on nothing
                self.report({'INFO'}, "Blend Curve Edit: click a blend curve, or drag a box over blend points")
                context.area.tag_redraw()
                return {'CANCELLED'}
            before = picked_ends(context) if self.add else []
            picks = pick_box(context, x0, y0, x1, y1, self.add)
            self.report({'INFO'}, f"Blend points picked: {', '.join(f'{o.name} {s.upper()}' for o, s in picks)}" if picks
                        else "Blend Curve Edit: no end blend points in the box")
            context.area.tag_redraw()
            return {'FINISHED'} if picks != before else {'CANCELLED'}
        elif event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            _box = None
            context.area.tag_redraw()
            return {'CANCELLED'}
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if self.box is not None:
            return self._modal_box(context, event)
        if event.type == 'MOUSEMOVE':
            if self.handle is None and not self.moved:          # a click's jitter does not move the point
                if max(abs(event.mouse_x - event.mouse_prev_press_x), abs(event.mouse_y - event.mouse_prev_press_y)) < 3:
                    return {'RUNNING_MODAL'}
                self.moved = True
            self._apply(context, event)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            if self.handle is None and self.shape and not self.moved:
                self._toggle(context)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            _update(self.ob, self.link0)
            if self.handle is not None:
                for name, link in self.links0.items():
                    _update(bpy.data.objects[name], link)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_blend_edit_key(bpy.types.Operator):
    """Blend Curve Edit keys: continuity of the active blend point, or done"""
    bl_idname = "surfcore.blend_edit_key"
    bl_label = "Blend Point Continuity"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[("G0", "G0", ""), ("G1", "G1", ""), ("G2", "G2", ""), ("G3", "G3", ""),
                                ("G4", "G4", ""), ("DELETE", "Delete", "Delete the active inner blend point"),
                                ("DONE", "Done", "")], default="DONE")

    def execute(self, context):
        if self.action == "DONE":
            idle = edited(context) is None
            context.scene[EDIT_PROP] = ""
            context.scene["surfcore_blend_handle"] = ""
            context.scene["surfcore_blend_edit_both"] = False
            context.scene["surfcore_blend_edit_more"] = "[]"
            context.scene[ADD_PROP] = False
            context.scene[APPEND_PROP] = ""
            return {'CANCELLED', 'PASS_THROUGH'} if idle else {'FINISHED'}         # (idle: Repeat Last Tool)
        ob = edited(context)
        if ob is None:
            return {'CANCELLED'}
        link = _link(ob)
        i = active_index(context)
        if self.action == "DELETE":             # Alias: Delete removes the picked (inner) blend point
            if i < 2:
                self.report({'INFO'}, "Blend Curve Edit: the end blend points cannot be deleted")
                return {'CANCELLED'}
            lst, j0 = point_list(link, i)
            link[lst] = [q for j, q in enumerate(link.get(lst) or []) if j != j0]
            _update(ob, link)
            context.scene[ACTIVE_PROP] = 1
            return {'FINISHED'}
        if i > 1:
            self.report({'INFO'}, "Blend Curve Edit: only the end blend points have a continuity")
            return {'CANCELLED'}
        if self.action == "G4" and link.get("kind") == "ffcurve":
            self.report({'INFO'}, "Blend Curve Edit: a Freeform Curve Blend goes up to G3")
            return {'CANCELLED'}
        done, picks = [], picked_ends(context)
        held = [(o, side) for o, side in picks if not _link(o).get("fixed_" + side)]
        for o, side in held or picks:                       # every picked end blend point, as Alias (beside attached ones not a free one)
            link = _link(o)
            old = dict(link)
            link["l" + side] = self.action
            link.pop("r" + side, None)                      # Alias: a new continuity puts a turned tangent back
            try:
                _update(o, link)
            except ValueError as e:
                _update(o, old)
                self.report({'WARNING'}, f"Blend Curve Edit: {o.name}: {e}")
                continue
            done.append(f"{o.name} {side.upper()}")
        if not done:
            return {'CANCELLED'}
        self.report({'INFO'}, f"Blend point {', '.join(done)}: {self.action}")
        return {'FINISHED'}


class SURFCORE_TL_blend_edit(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.blend_edit_tool"
    bl_label = "Blend Curve Edit"
    bl_description = ("Click a blend curve, then drag its blend points along the curves, or the active point's handles: "
                      "square = tangent magnitude, circle = curvature magnitude, arc = tangent angle, axis line = "
                      "tangent along it; Tab types the value. Shift+click: more end points, of other blends too. 0-4: continuity G0-G4. Enter: done")
    bl_icon = "ops.curve.draw"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.blend_edit_click", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, None)
         for m in ({}, {"shift": True}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]    # (Alt, Ctrl: the snap keys)
        + [
         ("surfcore.blend_edit_type", {"type": 'TAB', "value": 'PRESS'}, None),
         ("surfcore.blend_edit_key", {"type": 'RET', "value": 'PRESS'}, {"properties": [("action", 'DONE')]}),
         ("surfcore.blend_edit_key", {"type": 'DEL', "value": 'PRESS'}, {"properties": [("action", 'DELETE')]}),
         ("surfcore.blend_edit_key", {"type": 'X', "value": 'PRESS'}, {"properties": [("action", 'DELETE')]}),
         ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
         ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)]
        + [("surfcore.blend_edit_key", {"type": key, "value": 'PRESS'}, {"properties": [("action", lvl)]})
           for keys, lvl in ((("ZERO", "NUMPAD_0"), "G0"), (("ONE", "NUMPAD_1"), "G1"),
                             (("TWO", "NUMPAD_2"), "G2"), (("THREE", "NUMPAD_3"), "G3"),
                             (("FOUR", "NUMPAD_4"), "G4")) for key in keys])


def prompt(context):
    ob = edited(context)
    if ob is None:
        return "Blend Curve Edit: click a blend curve, or drag a box over blend points"
    link = _link(ob)
    on = {s: "free" if link.get("fixed_" + s) else f"{link['l' + s]} on {link[s]}" for s in "ab"}
    i = active_index(context)
    lst, j = point_list(link, i)
    more = len(json.loads(context.scene.get("surfcore_blend_edit_more") or "[]"))
    act = ("A + B" if context.scene.get("surfcore_blend_edit_both") else ("A", "B")[i]) if i < 2 else f"{lst} {j + 1}"
    add = "   click the blend curve: add a blend point" if context.scene.get(ADD_PROP) else ""
    if context.scene.get(APPEND_PROP) == ob.name:
        add = "   click (off the blend): add a blend point after the end"
    snap = "Alt: grid  Ctrl: point  Ctrl+Alt: curve   " if i > 1 or context.scene.get(APPEND_PROP) == ob.name else ""
    n = len(link.get("inner") or [])
    na = len(link.get("after") or [])
    if more:
        act += f" + {more} on other blends"
    return (f"Blend Curve Edit ({ob.name}): A {on['a']}, B {on['b']}"
            f"{f', {n} inner' if n else ''}{f', {na} appended' if na else ''}; active {act}   drag a blend point, Shift+click or a box: "
            "pick more   "
            f"square / circle / arc: tangent / curvature / angle (Tab: type)   "
            f"0-4: G0-G4   Delete: inner point{add}   {snap}Enter: done")


def draw_points():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode or 'OBJECT', create=False)
        if tool is None or tool.idname != "surfcore.blend_edit_tool":
            return
        if _box is not None and _box[0] == region.as_pointer():
            x0, y0, x1, y1 = _box[1:]
            sh = gpu.shader.from_builtin('UNIFORM_COLOR')
            sh.uniform_float("color", (1.0, 1.0, 1.0, 1.0))
            batch_for_shader(sh, 'LINE_LOOP', {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}).draw(sh)
        ob = edited(ctx)
        if ob is None:
            return
        pts = blend_points(ob)
        act = int(ctx.scene.get(ACTIVE_PROP, 1))
        both = bool(ctx.scene.get("surfcore_blend_edit_both"))
        from .blendmanip import more
        chosen = {(o.name, s) for o, s in more(ctx)}
        rest = [((o.name, s) in chosen, p) for o in other_blends(ctx) for s, p in zip("ab", blend_points(o))] if act < 2 else []
    except (ReferenceError, ValueError, KeyError, AttributeError, TypeError):
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(2.0)
    r = 7.0
    marks = [(i == act or (i < 2 and act < 2 and both), p) for i, p in enumerate(pts)] + rest
    for white, p in marks:
        s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
        if s is None:
            continue
        ring = []
        for k in range(16):
            a0, a1 = 2 * math.pi * k / 16, 2 * math.pi * (k + 1) / 16
            ring += [(s.x + r * math.cos(a0), s.y + r * math.sin(a0)), (s.x + r * math.cos(a1), s.y + r * math.sin(a1))]
        shader.uniform_float("color", (1.0, 1.0, 1.0, 1.0) if white else (0.3, 0.9, 0.6, 1.0))
        batch_for_shader(shader, 'LINES', {"pos": ring}).draw(shader)
    if act < 2:
        from . import blendmanip
        try:
            blendmanip.draw(ctx, ob, ("a", "b")[act], shader)
        except (ReferenceError, ValueError, KeyError, AttributeError, TypeError):
            pass
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


from .blendmanip import SURFCORE_OT_blend_edit_type              # noqa: E402

CLASSES = (SURFCORE_OT_blend_edit_click, SURFCORE_OT_blend_edit_key, SURFCORE_OT_blend_edit_type)
_handle = None


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_tool(SURFCORE_TL_blend_edit, after={"surfcore.cos_tool"}, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_points, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_blend_edit)
    except (RuntimeError, ValueError):
        pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


# --------------------------------------------------------------------------- Freeform Curve Blend

FF_PROP = "surfcore_ffblend_first"       # scene: JSON of the first pick {"curve", "frac"}


def _pick_on_curve(context, mouse):
    """(curve object, normalized parameter 0..1 of its whole length) under the mouse, or None."""
    from .curves import pick_curve
    from .curveedit import world, _norm_param
    hit = pick_curve(context, context.region, context.region_data, mouse)
    if hit is None:
        return None
    ob, u, _p = hit
    return ob, _norm_param(world(ob), u)


def _elevate(P, n):
    P = np.asarray(P, dtype=np.float64)
    while len(P) - 1 < n:
        m = len(P) - 1
        Q = [P[0]] + [(i / (m + 1)) * P[i - 1] + (1 - i / (m + 1)) * P[i] for i in range(1, m + 1)] + [P[-1]]
        P = np.array(Q)
    return P


def ffcurve_cvs(da, db, ga, gb, sa=1.0, sb=1.0, form_factor=None, turned=False):
    """Alias' Freeform Curve Blend (alias_check/FREEFORM_CURVE_BLEND_2027.md): the Bezier CVs of the blend.
    da / db: (point, first, second derivative) of side 1 / side 2's curve at the blend point, the first
    derivative already pointing the way the blend leaves side 1 / arrives at side 2. ga / gb: 0..3 (G0..G3).
    sa / sb: the Shape values; form_factor: Blend Control Form Factor (None: Shape). turned: one side was flipped; Alias' handles keep the
    length they have without the flip."""
    p0, p3 = np.asarray(da[0], float), np.asarray(db[0], float)
    chord = p3 - p0
    L = float(np.linalg.norm(chord))
    if L < 1e-15:
        raise ValueError("the two blend points coincide")
    if ga == 0 and gb == 0:
        return np.array([p0, p3])
    ta = np.asarray(da[1], float) / np.linalg.norm(da[1]) if ga else chord / L
    tb = np.asarray(db[1], float) / np.linalg.norm(db[1]) if gb else chord / L
    th = float(np.arccos(np.clip(ta @ tb, -1.0, 1.0)))
    if form_factor is not None and np.linalg.norm(np.cross(ta, tb)) > 1e-9:
        # the rational quadratic (P0, X, P3) with weight cos(theta / 2) / F, raised to a cubic, weights dropped
        (a, b), *_ = np.linalg.lstsq(np.column_stack([ta, tb]), chord, rcond=None)
        w = np.cos(th / 2) / max(form_factor, 1e-9)
        k = 2 * w / (2 * w + 1)
        C = np.array([p0, p0 + k * a * ta, p3 - k * b * tb, p3])
    else:
        # the circular-arc handle between the two tangents (chord / 3 when parallel); a G0 side: chord / 3 (Alias)
        h = L / (3 * np.cos((np.pi - th if turned else th) / 4) ** 2) if ga and gb else L / 3
        C = np.array([p0, p0 + sa * h * ta, p3 - sb * h * tb, p3])
    n = max(3, ga + gb + 1)
    P = _elevate(C, n)
    for side, g, d in ((0, ga, da), (1, gb, db)):
        if g < 2:
            continue
        Q = P if side == 0 else P[::-1].copy()
        c1 = np.asarray(d[1], float) * (1 if side == 0 else -1)      # the curve's derivative leaving this end
        c2 = np.asarray(d[2], float)
        tv = Q[1] - Q[0]
        tu = tv / np.linalg.norm(tv)
        lam = n * np.linalg.norm(tv) / np.linalg.norm(c1)
        want = lam ** 2 * c2
        want_n = want - (want @ tu) * tu
        cur = Q[2] - 2 * Q[1] + Q[0]
        Q[2] = Q[2] + want_n / (n * (n - 1)) - (cur - (cur @ tu) * tu)
        if g >= 3:                          # Alias' G3: no normal part in the third derivative
            c3 = Q[3] - 3 * Q[2] + 3 * Q[1] - Q[0]
            Q[3] = Q[3] - (c3 - (c3 @ tu) * tu)
        P = Q if side == 0 else Q[::-1].copy()
    return P


def _whole_curve(ob):
    from .curves import is_sc_curve
    from . import curve_end_tuple
    if is_sc_curve(ob):
        from .curveedit import world
        return world(ob)
    return curve_end_tuple(ob, "end")


def _at(crv, f, nd=2):
    _B, _m, sc = _root()
    k = crv[1]
    lo, hi = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
    d = sc.curve_eval(crv, lo + (hi - lo) * f, nd)
    return [np.array(v, dtype=np.float64) for v in d]


def _surface_of(ob):
    """The world surface a curve on surface lies on (None for a free curve)."""
    import json
    if ob is None or "sc_cos" not in ob:
        return None
    name = json.loads(ob["sc_cos"]).get("surface", "")
    if name not in bpy.data.objects:
        return None
    from .surftools import surface_world
    return surface_world(name)


def _surface_flow(d, sg, surf, chord):
    """Alias' Surface Flow alignment (2027 help: the blend aligned to the isoparm least parallel to the curve on
    surface at the blend point): the surface's U or V direction there, whichever is further from the curve's
    tangent, turned toward the other side; the curve's speed kept, no curvature. None without a surface."""
    if surf is None:
        return None
    _B, _m, sc = _root()
    p = d[0]
    u, v = sc.surface_closest(surf, tuple(map(float, p)))[:2]
    D = sc.surface_derivs(surf, float(u), float(v), 1)
    su, sv = np.array(D[1][0], dtype=np.float64), np.array(D[0][1], dtype=np.float64)
    t = sg * d[1]
    m = float(np.linalg.norm(t)) or 1.0

    def cosang(w):
        n = float(np.linalg.norm(w))
        return abs(float(w @ t)) / (n * m) if n > 0 else 2.0
    w = su if cosang(su) <= cosang(sv) else sv
    w = w / (np.linalg.norm(w) or 1.0)
    if w @ np.asarray(chord, dtype=np.float64) < 0:
        w = -w
    return p, m * w, np.zeros(3)


def _aligned(d, sg, align, chord, surf=None):
    """Freeform Curve Blend's Side Alignment (Alias 2027 help): (point, first, second derivative) the blend leaves
    with. FLOW (Curve Flow, the default): along the curve (sg: the way facing the other side). PERPENDICULAR:
    across the curve, in the plane of its tangent and the chord, toward the other side. CONNECT: straight toward
    the other blend point. The curve's curvature only holds along its flow (else none)."""
    p, d1, d2 = d[0], sg * d[1], d[2]
    if align == "SURFACE":
        r = _surface_flow(d, sg, surf, chord)
        return r if r is not None else (p, d1, d2)          # a free curve: Curve Flow
    if align == "FLOW":
        return p, d1, d2
    m = float(np.linalg.norm(d1)) or 1.0
    t = d1 / m
    c = np.asarray(chord, dtype=np.float64)
    if align == "PERPENDICULAR":
        v = c - (c @ t) * t
        if np.linalg.norm(v) < 1e-12 * max(1.0, np.linalg.norm(c)):
            return p, d1, d2                              # the chord runs along the curve: no perpendicular
        v = v / np.linalg.norm(v)
    else:
        v = c / (np.linalg.norm(c) or 1.0)
    return p, m * v, np.zeros(3)


def _planar_from_a(P, da, chord):
    """Alias' Planar: the blend's CVs projected onto the plane through side 1's blend point holding its tangent
    and the chord (unchanged when they are parallel)."""
    n = np.cross(np.asarray(da[1], dtype=np.float64), np.asarray(chord, dtype=np.float64))
    if np.linalg.norm(n) < 1e-12 * max(1.0, float(np.linalg.norm(da[1]) * np.linalg.norm(chord))):
        return P
    n /= np.linalg.norm(n)
    P = np.asarray(P, dtype=np.float64)
    return P - np.outer((P - np.asarray(da[0], dtype=np.float64)) @ n, n)


def _meet(ta, tb, chord):
    """Do the lines from the two blend points along ta and against tb meet in one corner between them?"""
    L = float(np.linalg.norm(chord))
    ta, tb = ta / np.linalg.norm(ta), tb / np.linalg.norm(tb)
    if np.linalg.norm(np.cross(ta, tb)) < 1e-6:
        return False
    (a, b), *_ = np.linalg.lstsq(np.column_stack([ta, tb]), chord, rcond=None)
    return bool(a > 0.0 and b > 0.0 and np.linalg.norm(a * ta + b * tb - chord) < 1e-4 * L)


def ffcurve_build(link):
    """(degree, knots, CVs, side-1 piece, side-2 piece) of an Alias Freeform Curve Blend link."""
    _B, _m, sc = _root()
    ca = _whole_curve(bpy.data.objects[link["a"]])
    cb = _whole_curve(bpy.data.objects[link["b"]])
    fa, fb = float(link["pa"]), float(link["pb"])
    da, db = _at(ca, fa), _at(cb, fb)
    chord = db[0] - da[0]
    sga = 1.0 if da[1] @ chord >= 0 else -1.0             # Curve Flow: leave side 1 towards side 2
    sgb = 1.0 if db[1] @ chord >= 0 else -1.0             # ... and arrive at side 2 along its flow
    if link.get("flip_a"):
        sga = -sga
    if link.get("flip_b"):
        sgb = -sgb
    sa_, sb_ = sga, sgb
    da = _aligned(da, sga, link.get("align_a", "FLOW"), chord, _surface_of(bpy.data.objects.get(link["a"]))
                  if link.get("align_a") == "SURFACE" else None)
    db = _aligned(db, sgb, link.get("align_b", "FLOW"), chord, _surface_of(bpy.data.objects.get(link["b"]))
                  if link.get("align_b") == "SURFACE" else None)
    sga = sgb = 1.0                                       # _aligned turned the derivatives already
    lv = {"G0": 0, "G1": 1, "G2": 2, "G3": 3}
    sa = float(link.get("ta", 1.0))
    sb = sa if link.get("lock", True) else float(link.get("tb", 1.0))
    ga, gb = lv[link["la"]], lv[link["lb"]]
    form = link.get("form_factor") if link.get("control") == "FORM_FACTOR" else None
    if link.get("rule") == "ALIAS2027":
        # Connect runs straight at the other point: no more than G1 there (Alias)
        ga, gb = (min(g, 1) if link.get(n) == "CONNECT" else g for g, n in ((ga, "align_a"), (gb, "align_b")))
        if form is not None and ga and gb and not _meet(da[1], db[1], chord):
            raise ValueError("Form Factor: the tangents at the blend points do not run towards a common corner (use Shape)")
    fl = [bool(link.get("flip_" + n)) and link.get("align_" + n, "FLOW") == "FLOW" for n in "ab"]
    P = ffcurve_cvs((da[0], sga * da[1], da[2]), (db[0], sgb * db[1], db[2]), ga, gb, sa, sb, form,
                    link.get("flip_rule") == "ALIAS2027" and fl[0] != fl[1])
    if link.get("planar"):          # Alias' Planar: built from side 1's blend point, every CV on one plane
        P = _planar_from_a(P, da, chord)
    n = len(P) - 1
    knots = [0.0] * (n + 1) + [1.0] * (n + 1)

    def piece(crv, f, keep_left):
        if f <= 1e-9:
            return crv if not keep_left else None
        if f >= 1 - 1e-9:
            return crv if keep_left else None
        left, right = sc.curve_split(crv, f)
        return left if keep_left else right
    pa_ = piece(ca, fa, sa_ > 0) or ca
    pb_ = piece(cb, fb, sb_ < 0) or cb
    link["end_a"] = "end" if sa_ > 0 else "start"
    link["end_b"] = "start" if sb_ > 0 else "end"
    return n, knots, [tuple(map(float, p)) for p in P], pa_, pb_


def ffblend_link(a, fa, b, fb, la="G1", lb="G1"):
    """Blend link between points of two curves: each side leaves its curve in the direction that faces
    the other point (Alias: Curve Flow alignment, Flip to reverse)."""
    from .curveedit import world
    _B, _m, sc = _root()
    ca, cb = world(a), world(b)

    def at(c, f):
        k = c[1]
        lo, hi = float(k[c[0]]), float(k[len(k) - c[0] - 1])
        d = sc.curve_eval(c, lo + (hi - lo) * f, 1)
        return np.array(d[0]), np.array(d[1])

    pa, ta = at(ca, fa)
    pb, tb = at(cb, fb)
    end_a = "end" if np.dot(ta, pb - pa) >= 0 else "start"      # leave a forwards or backwards
    end_b = "start" if np.dot(tb, pb - pa) >= 0 else "end"      # arrive along b's direction or against it
    return {"kind": "ffcurve", "a": a.name, "end_a": end_a, "b": b.name, "end_b": end_b, "la": la, "lb": lb,
            "ta": 1.0, "tb": 1.0, "pa": float(fa), "pb": float(fb)}


_ALIGN = [("FLOW", "Curve Flow", "Along the curve at the blend point (Alias' default)"),
          ("PERPENDICULAR", "Perpendicular", "Across the curve at the blend point"),
          ("SURFACE", "Surface Flow", "Along the surface's isoparm least parallel to the curve on surface at the "
                                      "blend point (a free curve: Curve Flow)"),
          ("CONNECT", "Connect", "Toward the other blend point")]


class SURFCORE_OT_ffblend_click(bpy.types.Operator):
    """Freeform Curve Blend (Alias): click the first curve, then the second; the blend joins their middles
    (parameter 0.5, as Alias; Closest Point: side 2 at the point nearest side 1's); Blend Curve Edit moves them"""
    bl_idname = "surfcore.ffblend_click"
    bl_label = "Freeform Curve Blend"
    bl_options = {'REGISTER', 'UNDO'}
    continuity_a: EnumProperty(name="Side 1 Continuity", items=[(l, l, "") for l in LEVELS], default="G1")
    flip_a: BoolProperty(name="Flip 1", default=False, description="Leave side 1 the other way")
    continuity_b: EnumProperty(name="Side 2 Continuity", items=[(l, l, "") for l in LEVELS], default="G1")
    flip_b: BoolProperty(name="Flip 2", default=False, description="Arrive at side 2 the other way")
    align_a: EnumProperty(name="Side 1 Alignment", items=_ALIGN, default="FLOW")
    align_b: EnumProperty(name="Side 2 Alignment", items=_ALIGN, default="FLOW")
    planar: BoolProperty(name="Planar", default=False,
                         description="The blend is built from side 1's blend point with all its CVs on one plane "
                                     "(side 1's tangent and the chord)")
    closest_point: BoolProperty(name="Closest Point", default=False,
                                description="Side 2's point is the point of its curve nearest to side 1's point")
    control: EnumProperty(name="Blend Control", items=[("FORM_FACTOR", "Form Factor", ""), ("SHAPE", "Shape", "")],
                          default="SHAPE")
    lock: BoolProperty(name="Lock Shape Controls", default=True)
    shape_a: FloatProperty(name="Side 1 Shape", default=1.0, min=0.01, soft_max=5.0)
    shape_b: FloatProperty(name="Side 2 Shape", default=1.0, min=0.01, soft_max=5.0)
    form_factor: FloatProperty(name="Form Factor", default=1.0, min=0.01, soft_max=5.0)
    # the picks, kept so that the options window can re-run the tool
    a: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    b: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    fa: bpy.props.FloatProperty(default=0.5, options={'HIDDEN', 'SKIP_SAVE'})
    fb: bpy.props.FloatProperty(default=0.5, options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "continuity_a")
        lay.prop(self, "align_a")
        lay.prop(self, "flip_a", toggle=True)
        lay.separator()
        lay.prop(self, "continuity_b")
        lay.prop(self, "align_b")
        lay.prop(self, "flip_b", toggle=True)
        lay.prop(self, "planar")
        lay.prop(self, "closest_point")
        if self.continuity_a == "G0" and self.continuity_b == "G0":
            return
        lay.separator()
        lay.prop(self, "control")
        if self.control == "FORM_FACTOR":
            lay.prop(self, "form_factor")
        else:
            lay.prop(self, "lock")
            lay.prop(self, "shape_a")
            row = lay.row()
            row.enabled = not self.lock
            row.prop(self, "shape_b")

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        hit = _pick_on_curve(context, (event.mouse_region_x, event.mouse_region_y))
        if hit is None:
            self.report({'INFO'}, "Freeform Curve Blend: click a point on a curve")
            return {'CANCELLED'}
        first = context.scene.get(FF_PROP, "")
        if not first:
            context.scene[FF_PROP] = json.dumps({"curve": hit[0].name, "frac": 0.5})
            self.report({'INFO'}, f"Freeform Curve Blend: side 1 on {hit[0].name}; click the second curve")
            return {'FINISHED'}
        f = json.loads(first)
        context.scene[FF_PROP] = ""
        a = bpy.data.objects.get(f["curve"])
        if a is None or a == hit[0]:
            self.report({'WARNING'}, "Freeform Curve Blend: pick two different curves")
            return {'CANCELLED'}
        self.a, self.fa, self.b, self.fb = a.name, 0.5, hit[0].name, 0.5     # Alias: the middle of each curve
        return self.execute(context)

    def execute(self, context):
        BLEND_KEY, make_or_update_blend, _sc = _root()
        context.scene[FF_PROP] = ""                 # a re-run from the options window restores the first pick
        a, b = bpy.data.objects.get(self.a), bpy.data.objects.get(self.b)
        if a is None or b is None:
            return {'CANCELLED'}
        fb = self.fb
        if self.closest_point:
            _B, _m, sc = _root()
            ca, cb = _whole_curve(a), _whole_curve(b)
            u, _q = sc.curve_closest(cb, tuple(map(float, _at(ca, self.fa, 0)[0])))
            k = cb[1]
            lo, hi = float(k[cb[0]]), float(k[len(k) - cb[0] - 1])
            fb = (u - lo) / (hi - lo) if hi > lo else 0.0
        link = ffblend_link(a, self.fa, b, fb, self.continuity_a, self.continuity_b)
        link.update({"align_a": self.align_a, "align_b": self.align_b, "planar": self.planar})
        link["rule"] = link["flip_rule"] = "ALIAS2027"         # (older blends keep their handles with one side flipped)
        link.update({"flip_a": self.flip_a, "flip_b": self.flip_b, "control": self.control, "lock": self.lock,
                     "ta": self.shape_a, "tb": self.shape_b, "form_factor": self.form_factor})
        import sys
        mod = sys.modules[__package__]
        mod._busy = True
        try:
            bl = make_or_update_blend(None, link)
        except ValueError as e:
            self.report({'WARNING'}, f"Freeform Curve Blend: {e}")
            return {'CANCELLED'}
        finally:
            mod._busy = False
        for o in context.selected_objects:
            o.select_set(False)
        bl.select_set(True)
        context.view_layer.objects.active = bl
        self.report({'INFO'}, f"Freeform Curve Blend {a.name} -> {b.name}: {bl.get('sc_report', '')} "
                              "(Blend Curve Edit moves the blend points)")
        return {'FINISHED'}


class SURFCORE_TL_ffblend(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.ffblend_tool"
    bl_label = "Freeform Curve Blend"
    bl_description = "Click a point on one curve, then on another: a blend curve joins them (Alias: G1 Tangent)"
    bl_icon = "ops.curve.draw"
    bl_widget = None
    bl_keymap = (
        ("surfcore.ffblend_click", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None),
    )


def ff_prompt(context):
    first = context.scene.get(FF_PROP, "")
    if first:
        return f"Freeform Curve Blend: side 1 on {json.loads(first)['curve']}; click a point on the second curve"
    return "Freeform Curve Blend: click a point on the first curve"


_reg_ff = (SURFCORE_OT_ffblend_click,)
_orig_register, _orig_unregister = register, unregister


def register():
    _orig_register()
    for c in _reg_ff:
        bpy.utils.register_class(c)
    bpy.utils.register_tool(SURFCORE_TL_ffblend, after={"surfcore.blend_edit_tool"}, separator=False, group=False)


def unregister():
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_ffblend)
    except (RuntimeError, ValueError):
        pass
    for c in reversed(_reg_ff):
        bpy.utils.unregister_class(c)
    _orig_unregister()


# --------------------------------------------------------------------------- Blend Curve Toolbox settings
# Alias' BlendCrv Tools buttons that change picked blend curves (Alias 2027 help, Blend Curve Toolbox):
# Curve Degree 1 / 2 / 3 / 5 / 7, Curve Shape Type Relaxed / Tight, Constraint Continuity G0 .. G4
# (G4 at degree 5). Pick the blend curves first, then the button (as Alias); without picks the blend
# being edited in Blend Curve Edit is used, and the continuity then goes to its active blend point.

def _blend_targets(context):
    """The picked blend curves (Blend Curve Create's, not Freeform Curve Blend's), or the edited one."""
    BLEND_KEY, _m, _sc = _root()
    obs = [o for o in context.selected_objects if BLEND_KEY in o]
    if obs:
        return obs, False
    ob = edited(context)
    return ([ob] if ob is not None else []), ob is not None


class _BlendSetting:
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return self.execute(context)

    def change(self, link, from_edit, context):
        raise NotImplementedError

    def execute(self, context):
        obs, from_edit = _blend_targets(context)
        if not obs:
            self.report({'INFO'}, f"{self.bl_label}: pick blend curves first (or edit one with Blend Curve Edit)")
            return {'CANCELLED'}
        done, skipped = [], []
        for ob in obs:
            link = _link(ob)
            if link.get("kind") == "ffcurve":
                skipped.append(ob.name)             # Freeform Curve Blend: its own options
                continue
            old = dict(link)
            self._ob = ob
            try:
                self.change(link, from_edit, context)
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {ob.name}: {e}")
                continue
            try:
                _update(ob, link)
            except ValueError as e:
                _update(ob, old)
                self.report({'WARNING'}, f"{self.bl_label}: {ob.name}: {e}")
                continue
            done.append(ob.name)
        if not done:
            if skipped:
                self.report({'INFO'}, f"{self.bl_label}: Freeform Curve Blends keep their own options "
                                      f"({', '.join(skipped)})")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{self.bl_label}: {', '.join(done)}")
        return {'FINISHED'}


class SURFCORE_OT_blend_curve_degree(_BlendSetting, bpy.types.Operator):
    """Blend Curve Degree (Alias): change the degree of the picked blend curves"""
    bl_idname = "surfcore.blend_curve_degree"
    bl_label = "Blend Curve Degree"
    degree: EnumProperty(name="Curve Degree", items=[(d, d, f"Degree {d}") for d in ("1", "2", "3", "5", "7")],
                         default="5")

    def change(self, link, from_edit, context):
        link["degree"] = int(self.degree)


class SURFCORE_OT_blend_curve_shape(_BlendSetting, bpy.types.Operator):
    """Blend Curve Shape Type (Alias): Relaxed (longer, looser; the default) or Tight (shorter, for sharp
    direction changes) for the picked blend curves"""
    bl_idname = "surfcore.blend_curve_shape"
    bl_label = "Blend Curve Shape Type"
    description = classmethod(tip)
    shape: EnumProperty(name="Shape Type", items=[("RELAXED", "Relaxed", "Alias' default"),
                                                  ("TIGHT", "Tight", "Shorter, tighter curve")], default="RELAXED")

    def change(self, link, from_edit, context):
        link["shape"] = self.shape


class SURFCORE_OT_blend_constraint_continuity(_BlendSetting, bpy.types.Operator):
    """Blend Constraint Continuity (Alias): G0 position, G1 tangent, G2 curvature, G3, G4 at the blend points
    of the picked blend curves (both ends; in Blend Curve Edit the active blend point)"""
    bl_idname = "surfcore.blend_constraint_continuity"
    bl_label = "Blend Constraint Continuity"
    level: EnumProperty(name="Continuity", items=[(g, g, "") for g in BLEND_LEVELS], default="G2")
    side: EnumProperty(name="Blend Point", items=[("BOTH", "Both", "Both blend points"),
                                                  ("A", "Start", "The start blend point"),
                                                  ("B", "End", "The end blend point"),
                                                  ("ACTIVE", "Active", "Blend Curve Edit's active blend point")],
                       default="BOTH", options={'SKIP_SAVE'})

    def execute(self, context):
        if self.side == "BOTH" and edit_tool_on(context) and picked_ends(context):
            return bpy.ops.surfcore.blend_edit_key('EXEC_DEFAULT', action=self.level)   # the picked blend points, as Alias
        return super().execute(context)

    def change(self, link, from_edit, context):
        side = self.side
        if from_edit and side == "BOTH":
            side = "ACTIVE"
        if side == "ACTIVE":
            side = active_end(context).upper()
            self.side = side
        for s in (("a", "b") if side == "BOTH" else (side.lower(),)):
            link["l" + s] = self.level
            link.pop("r" + s, None)                         # Alias: a new continuity puts a turned tangent back


class SURFCORE_OT_blend_curve_planarize(_BlendSetting, bpy.types.Operator):
    """Blend Curve Planarize (Alias): lock the picked blend curves to a reference plane (a picked construction
    plane, or a new one through both end blend points): their inner and added blend points go onto it and follow it; the ends
    stay on their curves. It holds the view direction (it is seen from its edge). With a dissociated end the plane faces the view in the middle of the blend points and the
    other end slides along its curve onto it. Choose it again on a locked curve to unlock it"""
    bl_idname = "surfcore.blend_curve_planarize"
    bl_label = "Blend Curve Planarize"
    sc_view: bpy.props.FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    sc_eye: bpy.props.FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    persp: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        rv3d = getattr(context, "region_data", None)
        if rv3d is not None:
            self.sc_view = tuple(rv3d.view_rotation @ __import__("mathutils").Vector((0.0, 0.0, -1.0)))
            self.persp = bool(rv3d.is_perspective)
            self.sc_eye = tuple(rv3d.view_matrix.inverted().translation)
        return self.execute(context)

    def change(self, link, from_edit, context):
        if link.get("plane"):                       # Alias: the tool again on a locked curve unlocks it
            link.pop("plane")
            link.pop("plane_at", None)
            return
        picked = [o for o in context.selected_objects if o.get("sc_construction") == "PLANE"]
        if picked:
            link["plane"] = picked[0].name
            return
        pl = self._new_plane(context, link)
        link["plane"] = pl.name
        try:
            from . import _planarized
            context.view_layer.update()
            _planarized(link)
        except ValueError:
            link.pop("plane")
            bpy.data.objects.remove(pl)
            raise

    def _new_plane(self, context, link):
        """A construction plane at the first blend point, its outline twice as long along the chord as across. Alias 2027.1
        (alias_check/BLEND_CURVE_2027.md, 2026-12-17, seven cases): both ends on curves: through both and along the view
        direction (perspective: through the eye), so it is seen from its edge; one end dissociated: facing the view, through the
        mean of all blend points."""
        from mathutils import Matrix, Vector
        ob = self._ob
        pts = [np.array(p, dtype=np.float64) for p in blend_points(ob)]
        a, b = pts[:2]
        view = np.array(self.sc_view if any(self.sc_view) else (0.0, 0.0, -1.0), dtype=np.float64)
        view /= np.linalg.norm(view)
        free = bool(link.get("fixed_a") or link.get("fixed_b"))
        if free:                                    # onto the plane across the view through the points' mean
            a, b = (p - view * float((p - np.mean(pts, axis=0)) @ view) for p in (a, b))
        x = b - a
        L = float(np.linalg.norm(x))
        if L < 1e-12:
            raise ValueError("the blend points coincide")
        x /= L
        n = x * float(view @ x) - view
        if not free:
            n = np.cross(np.array(self.sc_eye, dtype=np.float64) - a if self.persp else -view, x)
        if np.linalg.norm(n) < 1e-9:                # looking along the blend points' line: any plane through it
            n = np.cross(x, [0.0, 0.0, 1.0] if abs(x[2]) < 0.9 else [1.0, 0.0, 0.0])
        n /= np.linalg.norm(n)
        y = np.cross(n, x)
        M = Matrix([[x[0], y[0], n[0], 0.0], [x[1], y[1], n[1], 0.0], [x[2], y[2], n[2], 0.0], [0, 0, 0, 1.0]])
        M.translation = Vector(a.tolist())
        pl = bpy.data.objects.new("blend plane", None)
        pl.empty_display_type = 'CUBE'
        pl.empty_display_size = 0.6 * L
        pl.matrix_world = M
        pl.scale = (1.0, 0.5, 0.001)
        pl["sc_construction"] = "PLANE"
        for coll in ob.users_collection:
            coll.objects.link(pl)
        return pl



class SURFCORE_OT_blend_curve_knot_spacing(_BlendSetting, bpy.types.Operator):
    """Curve Knot Spacing (Alias): the parameterization of the picked blend curves: Uniform (parameters 0 .. 1
    between the blend points, Alias' default) or Chord (the chord length between them, in millimetres)"""
    bl_idname = "surfcore.blend_curve_knot_spacing"
    bl_label = "Curve Knot Spacing"
    description = classmethod(tip)
    spacing: EnumProperty(name="Knot Spacing", items=[("UNIFORM", "Uniform", "Parameters 0, 1 at the blend points"),
                                                      ("CHORD", "Chord", "The chord length between the blend points")],
                          default="UNIFORM")

    def change(self, link, from_edit, context):
        link["knots"] = self.spacing


def free_point(link, s):
    """The link with end blend point `s` ("a" / "b") freed from its curve: where it is, its position only (as Alias)."""
    from . import curve_end_tuple
    if link.get("fixed_" + s):
        return link
    src = bpy.data.objects.get(link[s])
    if src is None:
        raise ValueError(f"the curve of blend point {s.upper()} is missing")
    t = curve_end_tuple(src, link["end_" + s])
    return dict(link, **{"fixed_" + s: [int(t[0]), [float(x) for x in t[1]], [list(map(float, p)) for p in t[2]],
                                        None if t[3] is None else [float(w) for w in t[3]]], "l" + s: "G0"})


class SURFCORE_OT_blend_constraint_dissociate(_BlendSetting, bpy.types.Operator):
    """Blend Constraint Dissociate (Alias' Blend Constraint Detach): free the blend points of the picked blend
    curves from the curves they are attached to. As Alias 2027.1 (read over its MCP): the point stays where it is
    and becomes a G0 point (position only), the blend is rebuilt at once with the G0 rule and no longer follows
    that curve"""
    bl_idname = "surfcore.blend_constraint_dissociate"
    bl_label = "Blend Constraint Dissociate"
    side: EnumProperty(name="Blend Point", items=[("BOTH", "Both", "Both blend points"),
                                                  ("A", "Start", "The start blend point"),
                                                  ("B", "End", "The end blend point"),
                                                  ("ACTIVE", "Active", "Blend Curve Edit's active blend point")],
                       default="BOTH", options={'SKIP_SAVE'})

    def change(self, link, from_edit, context):
        side = self.side
        if from_edit and side == "BOTH":
            side = "ACTIVE"
        if side == "ACTIVE":
            side = active_end(context).upper()
            self.side = side
        for s in (("a", "b") if side == "BOTH" else (side.lower(),)):
            link.update(free_point(link, s))


class SURFCORE_OT_blend_constraint_type(_BlendSetting, bpy.types.Operator):
    """Inner blend point constraints as Alias: Interp Location (the curve passes through the point), Interp Direction (and along
    a direction: the curve's present one, until Shift+drag in Blend Curve Edit turns it); such a point is then Parallel
    (either way, Alias' default) or Directed (that way, with a fixed speed). Blend Curve Edit's active inner blend point,
    else every inner blend point of the picked blend curves"""
    bl_idname = "surfcore.blend_constraint_type"
    bl_label = "Blend Constraint Type"
    description = classmethod(tip)
    kind: EnumProperty(name="Constraint", items=[("LOCATION", "Interp Location", "Through the point"),
                                                 ("DIRECTION", "Interp Direction", "Through the point, along the curve's present direction"),
                                                 ("DIRECTED", "Directed", "Through the point in a direction"),
                                                 ("PARALLEL", "Parallel", "Through the point along a line")],
                       default="LOCATION")

    def change(self, link, from_edit, context):
        inner = link.get("inner") or []
        if not inner:
            raise ValueError("no inner blend points (Blend Curve Add Points)")
        idx = range(len(inner))
        if from_edit:
            i = active_index(context)
            if i < 2 or point_list(link, i)[0] != "inner":
                raise ValueError("pick an inner blend point in Blend Curve Edit (appended ones have no direction)")
            idx = [i - 2]
        have = [i for i in idx if inner[i].get("type", "LOCATION") != "LOCATION"]
        if self.kind in ("DIRECTED", "PARALLEL"):           # Alias: only where Interp Direction is on
            if not have:
                raise ValueError("the blend point has no direction yet: Blend Constraint Interp Direction first")
            idx = have
        for i in idx:
            q = inner[i]
            if self.kind == "LOCATION":
                q.pop("d", None)                            # Alias: the direction is the curve's own again next time
            elif not q.get("d") or self.kind == "DIRECTION" and i not in have:
                q["d"] = [float(x) for x in _tangent_at(self._ob, i)]
            q["type"] = self.kind if self.kind != "DIRECTION" else q["type"] if i in have else "PARALLEL"
        link["inner"] = inner


class SURFCORE_OT_blend_curve_add_points(bpy.types.Operator):
    """Blend Curve Add Points (Alias): click a blend curve to add a blend point the curve passes through (Interp
    Location); Blend Curve Edit then drags it, Shift+drag turns its direction, Delete removes it. With a blend
    curve picked (as Alias 2027.1) clicks off it append free blend points after its end blend point instead"""
    bl_idname = "surfcore.blend_curve_add_points"
    bl_label = "Blend Curve Add Points"
    bl_options = {'REGISTER', 'UNDO'}
    blend: StringProperty(name="Blend", options={'SKIP_SAVE'}, description="Scripts: the blend curve")
    location: FloatVectorProperty(name="Location", size=3, subtype='XYZ', options={'SKIP_SAVE'},
                                  description="Scripts: the point the new blend point goes nearest to")
    append: BoolProperty(name="Append", options={'SKIP_SAVE'},
                         description="Scripts: append the point after the end blend point (at Location exactly)")

    def execute(self, context):
        BLEND_KEY = _root()[0]
        ob = bpy.data.objects.get(self.blend) if self.blend else None
        if ob is not None:                      # from a script: add the point at once
            try:
                idx = (append_point if self.append else add_inner_point)(ob, tuple(self.location))
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {e}")
                return {'CANCELLED'}
            context.scene[EDIT_PROP] = ob.name
            context.scene[ACTIVE_PROP] = idx
            return {'FINISHED'}
        context.scene[ADD_PROP] = True          # Alias: the tool waits for clicks on blend curves
        picked = [o for o in context.selected_objects if BLEND_KEY in o and o.type == 'CURVE'
                  and _link(o).get("kind") != "ffcurve"]
        try:
            bpy.ops.wm.tool_set_by_id(name="surfcore.blend_edit_tool")
        except RuntimeError:
            pass
        if picked:                              # Alias 2027.1: with the blend picked, points go after its end
            ob = context.view_layer.objects.active if context.view_layer.objects.active in picked else picked[0]
            context.scene[EDIT_PROP] = ob.name
            context.scene[APPEND_PROP] = ob.name
            self.report({'INFO'}, "Blend Curve Add Points: click where the next blend point goes (after the end of "
                                  f"{ob.name})")
            return {'FINISHED'}
        context.scene[APPEND_PROP] = ""
        self.report({'INFO'}, "Blend Curve Add Points: click a blend curve where the new blend point goes")
        return {'FINISHED'}


def attach_end(ob, side, target):
    """Blend Pt Make Master: blend point `side` ("a" / "b") of blend `ob` attached to curve `target` at the curve
    point nearest to it; the end of the curve it leaves from is the one that keeps the blend's direction there."""
    from . import blend_world, curve_end_tuple
    _B, _m, sc = _root()
    link = _link(ob)
    crv = blend_world(link)[0]
    k = crv[1]
    lo, hi = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
    at = lo if side == "a" else hi
    r = sc.curve_eval(crv, at, 1)
    P = np.array(r[0], dtype=np.float64)
    D = np.array(r[1], dtype=np.float64) * (1.0 if side == "a" else -1.0)       # into the blend
    best = None
    for end in ("start", "end"):
        t = curve_end_tuple(target, end)
        u, q = sc.curve_closest(t, tuple(P))
        d = float(np.linalg.norm(np.subtract(q, P)))
        if best is None or d < best[0] - 1e-12:
            best = (d, end, t, u)
    d, end, t, u = best
    tk = t[1]
    tlo, thi = float(tk[t[0]]), float(tk[len(tk) - t[0] - 1])
    Tc = np.array(sc.curve_eval(t, u, 1)[1], dtype=np.float64)
    end = "end" if float(np.dot(Tc, D)) >= 0 else "start"     # the blend continues the curve's direction
    t = curve_end_tuple(target, end)
    u = sc.curve_closest(t, tuple(P))[0]
    tk = t[1]
    tlo, thi = float(tk[t[0]]), float(tk[len(tk) - t[0] - 1])
    link[side] = target.name
    link["end_" + side] = end
    link["p" + side] = (u - tlo) / (thi - tlo) if thi > tlo else 0.0
    link.pop("fixed_" + side, None)
    _update(ob, link)
    return d


def built_from(ob, skip=""):
    """The objects `ob` is made from (names in its links and history); `skip`: a blend's side ("a" / "b") left out."""
    out = set()
    for key, v in ob.items():
        if not key.startswith("sc_") or not isinstance(v, str) or v[:1] not in "{[":
            continue
        if key == _root()[0]:
            link = json.loads(v)
            out.update(link.get(s) for s in "ab" if s != skip and not link.get("fixed_" + s))
            out.add(link.get("plane"))
            continue
        try:
            todo = [json.loads(v)]
        except ValueError:
            continue
        while todo:
            x = todo.pop()
            if isinstance(x, (dict, list)):
                todo += x.values() if isinstance(x, dict) else x
            elif isinstance(x, str):
                out.add(x)
    return [o for o in (bpy.data.objects.get(n) for n in out if n) if o is not None and o is not ob]


def follows(ob, other, skip=""):
    """Whether `ob` is made from `other`, directly or through others (without the blend `ob`'s side `skip`)."""
    todo, seen = built_from(ob, skip), set()
    while todo:
        o = todo.pop()
        if o is other:
            return True
        if o.name not in seen:
            seen.add(o.name)
            todo += built_from(o)
    return False


def overlapping(picks):
    """The pairs among the picked end blend points [(blend, "a" / "b"), ...] of two blends that lie at one place."""
    from . import mm_per_unit
    tol = 0.01 / mm_per_unit(bpy.context.scene)
    at = [(ob, s, np.array(blend_points(ob)["ab".index(s)])) for ob, s in picks]
    return [((o1, s1), (o2, s2)) for i, (o1, s1, p1) in enumerate(at) for o2, s2, p2 in at[i + 1:]
            if o1 is not o2 and float(np.linalg.norm(p1 - p2)) < tol and "ffcurve" not in (_link(o1).get("kind"), _link(o2).get("kind"))]


def exchange(p, q):
    """Blend Pt Make Master on two overlapping end blend points (blend, side): the one attached to the other blend becomes a free
    point where it is, the other one, free until now, is attached to it with G2 (Alias 2027.1, alias_check/BLEND_TOOLBOX_2027.md).
    Returns (the new leading blend, side, the new dependent one, side); ValueError where Alias' button is grey."""
    for (dep, s), (lead, t) in ((p, q), (q, p)):
        if _link(dep)[s] == lead.name and not _link(dep).get("fixed_" + s):
            break
    else:
        raise ValueError(f"neither {p[0].name} nor {q[0].name} is attached to the other one there")
    old_dep, old_lead = _link(dep), _link(lead)
    if not old_lead.get("fixed_" + t):
        raise ValueError(f"the leading blend point ({lead.name} {t.upper()}) is attached to {old_lead[t]}: Blend Constraint "
                         "Dissociate it first")
    if follows(dep, lead, s):
        raise ValueError(f"{dep.name} follows {lead.name} in another way too")
    # the two run through the joint or fold back there: so they do afterwards
    fold = (old_dep["end_" + s] == "end") == (t == "a")
    end = "end" if fold == (s == "a") else "start"
    ld, lm = free_point(old_dep, s), dict(old_lead)
    lm.pop("fixed_" + t)
    for link, x in ((ld, s), (lm, t)):                  # the points' edited magnitudes and turned tangents are gone
        for key in "rtcj":
            link.pop(key + x, None)
        link["t" + x] = 1.0
    lm.update({t: dep.name, "end_" + t: end, "p" + t: 0.0 if s == "a" else 1.0, "l" + t: "G2"})
    try:
        _update(dep, ld)
        if ld.get("after") and s == "b":                # the curve goes on past its end blend point
            _set_frac(lm, t, dep, blend_points(dep)[1])
        _update(lead, lm)
    except ValueError:
        _update(dep, old_dep)
        _update(lead, old_lead)
        raise
    return dep, s, lead, t


def _set_frac(link, side, target, P):
    """Put blend point `side` of `link` at the point of `target` nearest to P."""
    from . import curve_end_tuple
    t = curve_end_tuple(target, link["end_" + side])
    lo, hi = float(t[1][t[0]]), float(t[1][len(t[1]) - t[0] - 1])
    link["p" + side] = (_root()[2].curve_closest(t, tuple(P))[0] - lo) / (hi - lo)


class SURFCORE_OT_blend_pt_make_master(bpy.types.Operator):
    """Blend Pt Make Master (Alias): exchange two overlapping blend points, one attached to the other: pick both in Pick > Blend Point
    (a box over them, or Shift+click). The attached one becomes a free point, the leading one, which must be free, is attached to it
    with G2 and follows from now on. With a blend curve and another curve picked instead, Surfcore attaches the nearer blend point to
    that curve; a point freed by Dissociate is attached again"""
    bl_idname = "surfcore.blend_pt_make_master"
    bl_label = "Blend Pt Make Master"
    bl_options = {'REGISTER', 'UNDO'}

    def _exchange(self, context, pairs):
        why = ""
        done = []
        for p, q in pairs:
            try:
                done.append(exchange(p, q))
            except ValueError as e:
                why = why or str(e)
        if not done:                            # (Alias: the button is grey, nothing is said)
            self.report({'INFO'}, f"{self.bl_label}: {why}")
            return {'CANCELLED'}
        self.report({'INFO'}, "Exchanged master and dependent points. " + ", ".join(
            f"{d.name} {t.upper()} now follows {m.name} {s.upper()}" for m, s, d, t in done))
        return {'FINISHED'}

    def execute(self, context):
        from . import is_curve
        BLEND_KEY, _m, sc = _root()
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        blends = [o for o in sel if BLEND_KEY in o]
        ob = edited(context)
        if ob is not None and (edit_tool_on(context) or not sel or sel == [ob]):
            picks = picked_ends(context)        # Pick > Blend Point: the picked points, as Alias
            pairs = overlapping(picks)
            if pairs:
                return self._exchange(context, pairs)
            if not any(is_curve(o) and BLEND_KEY not in o for o in sel):
                self.report({'INFO'}, f"{self.bl_label}: pick both overlapping blend points (a box over them, or Shift+click)")
                return {'CANCELLED'}
        if len(blends) == 2 == len(sel) and all(_link(o).get("kind") != "ffcurve" for o in blends):
            pairs = overlapping([(o, s) for o in blends for s in "ab"])
            if not pairs:
                self.report({'INFO'}, f"{self.bl_label}: the two blend curves have no blend points at one place")
                return {'CANCELLED'}
            return self._exchange(context, pairs)
        from_edit = ob is not None and not blends
        if not from_edit:
            ob = blends[0] if blends else None
        targets = [o for o in sel if o is not ob and is_curve(o) and BLEND_KEY not in o]
        if ob is None or not targets:
            self.report({'INFO'}, f"{self.bl_label}: pick the blend curve and the curve to attach its blend point to")
            return {'CANCELLED'}
        if _link(ob).get("kind") == "ffcurve":
            self.report({'INFO'}, f"{self.bl_label}: a Freeform Curve Blend keeps its own points")
            return {'CANCELLED'}
        target = targets[0]
        if follows(target, ob):
            self.report({'INFO'}, f"{self.bl_label}: {target.name} is made from {ob.name}")
            return {'CANCELLED'}
        if from_edit:
            try:
                side = active_end(context)
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {e}")
                return {'CANCELLED'}
        else:
            from . import curve_segments_world
            segs = curve_segments_world(target)
            pts = blend_points(ob)[:2]
            dist = [min(float(np.linalg.norm(np.subtract(sc.curve_closest(s, tuple(p))[1], p))) for s in segs)
                    for p in pts]
            side = "a" if dist[0] <= dist[1] else "b"
        old = _link(ob)
        try:
            d = attach_end(ob, side, target)
        except ValueError as e:
            _update(ob, old)
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}
        from .surfedit import _mm
        self.report({'INFO'}, f"{self.bl_label}: blend point {side.upper()} of {ob.name} on {target.name} "
                              f"(moved {_mm(d)})")
        return {'FINISHED'}


_reg_settings = (SURFCORE_OT_blend_pt_make_master, SURFCORE_OT_blend_constraint_type,
                 SURFCORE_OT_blend_curve_add_points,
                 SURFCORE_OT_blend_curve_degree, SURFCORE_OT_blend_curve_shape,
                 SURFCORE_OT_blend_constraint_continuity, SURFCORE_OT_blend_curve_planarize,
                 SURFCORE_OT_blend_curve_knot_spacing, SURFCORE_OT_blend_constraint_dissociate)
_ff_register, _ff_unregister = register, unregister


def register():
    _ff_register()
    for c in _reg_settings:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(_reg_settings):
        bpy.utils.unregister_class(c)
    _ff_unregister()
