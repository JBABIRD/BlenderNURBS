# SPDX-License-Identifier: GPL-3.0-or-later
"""Handle tools of Alias' Curve Edit palette: Stretch and Transform Curve.

Both put handles on one curve (at its ends to start with) and change the curve when a
handle is dragged. Click a curve to put the handles on it, drag a handle to change the curve.

    drag a handle         it follows the mouse in the view plane
    Alt / Ctrl / Ctrl+Alt the handle goes to the grid / a point / a curve (a "rail")
    Shift+drag a handle   slide it along the curve (Alias' purple arrow)
    Tab                   type the active handle's new position ("x y z" or "r dx dy dz")
    Enter                 done

Stretch (parameter Locked, Alias' default): each CV moves by the polynomial that runs
through the handle displacements over the curve parameter (degree = handles - 1), so the
curve keeps its knots and moves exactly by that polynomial. Two handles: a linear blend.
Up to degree + 1 handles (+ / - keys); they are spaced evenly in the parameter.
Checked in Alias 2027 (alias_check/STRETCH_TRANSFORM_2027.md).

Transform Curve: Translate moves the curve with the active handle; Rotate turns it about the
other handle in its own plane (with a snap key: until the curve itself passes through the snapped
point, a grid point, a point or a place on a rail curve, as Alias 2027.1; a curve that is not
plane: to where the circle of the handle meets the rail); Rotate_Scale turns and scales it uniformly about the other handle so
that the active handle reaches the point. The shape does not change. T / R / S switch.
"""
import json
import math

import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty, StringProperty
from . import viewmath as view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

HANDLE_KEY = "sc_handles"            # {"tool", "t": handle parameters, "active", "last"}
HANDLE_PROP = "surfcore_handle_curve"
TITLES = {"STRETCH": "Stretch", "XFORM": "Transform Curve"}
TOOL_IDS = {"STRETCH": "surfcore.stretch_tool", "XFORM": "surfcore.transform_curve_tool"}
XFORM_TYPES = [("TRANSLATE", "Translate", "Move the curve so that the active handle goes to the point"),
               ("ROTATE", "Rotate", "Turn the curve about the other handle, in the curve's plane "
                                    "(with a snap key: until the curve passes through the snapped point, e.g. on a "
                                    "rail curve with Ctrl+Alt)"),
               ("ROTATE_SCALE", "Rotate_Scale", "Turn and scale the curve about the other handle so that "
                                                "the active handle reaches the point")]
XFORM_LABELS = {k: lab for k, lab, _d in XFORM_TYPES}


def _sc():
    from . import sc
    return sc


def _world(ob):
    from .curves import curve_tuple
    return curve_tuple(ob, world=True)


def _domain(crv):
    deg, k = crv[0], crv[1]
    return float(k[deg]), float(k[len(k) - deg - 1])


def even_params(crv, n):
    """n handle parameters spaced evenly over the curve (Alias: ends, then 1/2, then 1/3 and 2/3)."""
    a, b = _domain(crv)
    return [a + (b - a) * i / (n - 1) for i in range(n)]


# --------------------------------------------------------------------------- state

def state(ob):
    return json.loads(ob[HANDLE_KEY])


def set_state(ob, st):
    ob[HANDLE_KEY] = json.dumps(st)


def handle_curve(context, tool=None):
    """The curve that carries the handles (one at a time, as in Alias)."""
    from .curves import is_sc_curve
    name = context.scene.get(HANDLE_PROP, "")
    ob = bpy.data.objects.get(name) if name else None
    if not is_sc_curve(ob) or HANDLE_KEY not in ob or ob.name not in context.scene.objects:
        return None
    if tool is not None and state(ob).get("tool") != tool:
        return None
    return ob


def clear_handles(context):
    ob = handle_curve(context)
    if ob is not None:
        del ob[HANDLE_KEY]
    context.scene[HANDLE_PROP] = ""


def start_handles(context, ob, tool):
    """Handles at the ends of the curve; returns an error text or None."""
    from .curves import _clamped, curve_tuple, write_curve
    crv = _world(ob)
    if not _clamped(crv[0], crv[1]):
        return f"{TITLES[tool]}: {ob.name} is periodic (closed); the tool works on open curves"
    old = handle_curve(context)
    if old is not None and old != ob:
        del old[HANDLE_KEY]
    set_state(ob, {"tool": tool, "t": even_params(crv, 2), "active": 1, "last": None})
    context.scene[HANDLE_PROP] = ob.name
    write_curve(ob, curve_tuple(ob), controls=True)      # CVs shown, as in Alias
    for o in context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob
    return None


def handle_points(ob, crv=None):
    crv = crv if crv is not None else _world(ob)
    sc = _sc()
    return [tuple(map(float, sc.curve_eval(crv, t, 0)[0])) for t in state(ob)["t"]]


# --------------------------------------------------------------------------- Stretch

def _esym(u):
    """Elementary symmetric polynomials e_0..e_n of the values u."""
    e = [1.0] + [0.0] * len(u)
    for x in u:
        for k in range(len(e) - 1, 0, -1):
            e[k] += x * e[k - 1]
    return e


def stretch(crv, params, disps):
    """The curve moved by the polynomial D(t) through the handle displacements (D(params[j]) =
    disps[j]); degree len(params) - 1 <= curve degree, so it is exact: each CV moves by the
    blossom of D at its knots (Alias Stretch, parameter Locked)."""
    deg, k, P, w = crv
    n = len(params)
    if n - 1 > deg:
        raise ValueError(f"at most {deg + 1} handles on a degree {deg} curve")
    a, b = _domain(crv)
    L = (b - a) or 1.0
    s = [(t - a) / L for t in params]
    D = np.asarray(disps, dtype=np.float64).reshape(n, 3)
    coef = np.zeros((n, 3))
    for j in range(n):
        c = np.array([1.0])
        for m in range(n):
            if m != j:
                c = np.convolve(c, [-s[m], 1.0]) / (s[j] - s[m])
        coef[:len(c)] += np.outer(c, D[j])
    out = np.array(P, dtype=np.float64)
    for i in range(len(out)):
        e = _esym([(k[i + r] - a) / L for r in range(1, deg + 1)])
        out[i] += sum(coef[m] * (e[m] / math.comb(deg, m)) for m in range(n))
    return deg, list(k), [tuple(map(float, p)) for p in out], w


# --------------------------------------------------------------------------- Transform Curve

def _rodrigues(axis, ang):
    x, y, z = axis
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]], dtype=np.float64)
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)


def _rot_between(a, b, hint=None):
    """Smallest rotation taking direction a to direction b."""
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    s, c = np.linalg.norm(v), float(np.dot(a, b))
    if s < 1e-12:
        if c > 0:
            return np.eye(3)
        ax = np.asarray(hint, dtype=np.float64) if hint is not None else np.cross(a, [1.0, 0.0, 0.0])
        if np.linalg.norm(ax) < 1e-9:
            ax = np.cross(a, [0.0, 1.0, 0.0])
        return _rodrigues(ax / np.linalg.norm(ax), math.pi)
    return _rodrigues(v / s, math.atan2(s, c))


def _transform(crv, M, pivot, shift):
    deg, k, P, w = crv
    P = np.array(P, dtype=np.float64)
    out = pivot + (P - pivot) @ M.T + shift
    return deg, list(k), [tuple(map(float, p)) for p in out], w


def _circle_on_rail(rail, u0, centre, R):
    """Point of the rail curve at distance R from centre, nearest to the rail parameter u0."""
    sc = _sc()
    a, b = _domain(rail)
    us = np.linspace(a, b, 401)
    f = lambda u: float(np.linalg.norm(np.array(sc.curve_eval(rail, float(u), 0)[0]) - centre)) - R
    fs = [f(u) for u in us]
    roots = []
    for i in range(len(us) - 1):
        if fs[i] == 0.0 or fs[i] * fs[i + 1] < 0:
            lo, hi, flo = us[i], us[i + 1], fs[i]
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fm = f(mid)
                if (fm < 0) == (flo < 0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            roots.append(0.5 * (lo + hi))
    if not roots:
        return None
    u = min(roots, key=lambda r: abs(r - u0))
    return np.array(sc.curve_eval(rail, float(u), 0)[0], dtype=np.float64)


def _turned_through(crv, c, h, q, normal):
    """The point of the curve that a turn about c (axis `normal`) can bring to the point q, as Alias 2027.1's Rotate does with a
    snapped point: as far from c as q is; of several the one nearest to the active handle h along the curve. False: q lies further
    from c than the whole curve (Alias leaves the curve then). None: the curve or q does not lie in the plane through c."""
    sc = _sc()
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)
    a, b = _domain(crv)
    us = np.linspace(a, b, 40 * max(4, len(crv[2])) + 1)
    at = lambda u: np.array(sc.curve_eval(crv, float(u), 0)[0], dtype=np.float64) - c
    X = np.array([at(u) for u in us])
    size = float(np.linalg.norm(X, axis=1).max())
    if size < 1e-12 or max(float(np.abs(X @ n).max()), abs(float((q - c) @ n))) > 1e-5 * size:
        return None
    r = float(np.linalg.norm(q - c))
    f = np.linalg.norm(X, axis=1) - r
    f[np.abs(f) < 1e-9 * size] = 0.0
    uh = float(sc.curve_closest(crv, tuple(map(float, h)))[0])
    roots = [float(us[i]) for i in np.flatnonzero(f == 0.0)]
    for i in np.flatnonzero(f[:-1] * f[1:] < 0):
        lo, hi, up = float(us[i]), float(us[i + 1]), f[i + 1] > 0
        for _ in range(60):
            m = 0.5 * (lo + hi)
            if (np.linalg.norm(at(m)) > r) == up:
                hi = m
            else:
                lo = m
        roots.append(0.5 * (lo + hi))
    return at(min(roots, key=lambda u: abs(u - uh))) if roots else False


def transform_curve(crv, hp, active, mode, target, normal, rail=None, snapped=False):
    """Transform Curve: the curve after the active handle went to target (see the module doc). snapped: the target is a snapped
    point (or on the rail). None: the curve stays where it is."""
    q = np.asarray(target, dtype=np.float64)
    h = np.asarray(hp[active], dtype=np.float64)
    c = np.asarray(hp[1 - active], dtype=np.float64)
    if mode == "TRANSLATE":
        return _transform(crv, np.eye(3), h, q - h)
    v0 = h - c
    if np.linalg.norm(v0) < 1e-12:
        return crv
    if mode == "ROTATE_SCALE":
        v1 = q - c
        if np.linalg.norm(v1) < 1e-12:
            return crv
        M = (np.linalg.norm(v1) / np.linalg.norm(v0)) * _rot_between(v0, v1, normal)
        return _transform(crv, M, c, 0.0)
    # Rotate
    if snapped or rail is not None:
        if np.linalg.norm(q - c) < 1e-12:
            return None
        x = _turned_through(crv, c, h, q, normal)
        if x is False:
            return None
        if x is not None:
            return _transform(crv, _rot_between(x, q - c, normal), c, 0.0)
    if rail is not None:
        x = _circle_on_rail(rail[0], rail[1], c, float(np.linalg.norm(v0)))
        if x is not None:
            return _transform(crv, _rot_between(v0, x - c, normal), c, 0.0)
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)
    a = v0 - n * np.dot(v0, n)
    b = (q - c) - n * np.dot(q - c, n)
    if np.linalg.norm(a) < 1e-12 or np.linalg.norm(b) < 1e-12:
        return crv
    ang = math.atan2(float(np.dot(n, np.cross(a, b))), float(np.dot(a, b)))
    return _transform(crv, _rodrigues(n, ang), c, 0.0)


# --------------------------------------------------------------------------- applying a move

def floating_param(base, t, i, target):
    """Stretch Parameter Floating (Alias: handles slide along the curve while dragged, which changes the curve least;
    the first and last stay locked): the inner handle i takes the parameter of the original curve's point closest to
    the target, kept between its neighbours. Returns the new parameter."""
    if i <= 0 or i >= len(t) - 1:
        return t[i]
    u, _p = _sc().curve_closest(base, tuple(map(float, target)))
    a, b = _domain(base)
    eps = 1e-6 * (b - a)
    return min(max(float(u), t[i - 1] + eps), t[i + 1] - eps)


def apply_move(context, ob, base, hp, st, target, normal, rail=None, snapped=False):
    """The curve (from base) with the active handle moved to target; written into ob. None: the target can not be reached,
    the curve was left as it is."""
    from .curveedit import replace_curve
    if st["tool"] == "STRETCH":
        i = st["active"]
        if getattr(context.scene, "surfcore_stretch_param", "LOCKED") == "FLOATING" and 0 < i < len(st["t"]) - 1:
            st["t"][i] = floating_param(base, st["t"], i, target)     # Esc restores the parameters (st0)
            hp = list(hp)
            hp[i] = tuple(_sc().curve_eval(base, st["t"][i], 0)[0])
            set_state(ob, st)
        d = [(0.0, 0.0, 0.0)] * len(st["t"])
        d[st["active"]] = tuple(np.asarray(target, dtype=np.float64) - np.asarray(hp[st["active"]]))
        crv = stretch(base, st["t"], d)
    else:
        crv = transform_curve(base, hp, st["active"], context.scene.surfcore_xform_type, target, normal, rail, snapped)
        if crv is None:
            return None
    replace_curve(ob, crv)
    return crv


def _normal(context, crv):
    from .curveedit import _plane_normal
    return np.array(_plane_normal(crv, context), dtype=np.float64)


# --------------------------------------------------------------------------- operators

TOOL_ITEMS = [("STRETCH", "Stretch", ""), ("XFORM", "Transform Curve", "")]


class SURFCORE_OT_handle_click(bpy.types.Operator):
    """Click a curve to put handles on it; drag a handle to change the curve"""
    bl_idname = "surfcore.handle_click"
    bl_label = "Drag Handle"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    tool: EnumProperty(items=TOOL_ITEMS, default="STRETCH", options={'HIDDEN'})

    def invoke(self, context, event):
        from .curves import _snap_radius, pick_curve
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        ob = handle_curve(context, self.tool)
        near = None
        if ob is not None:
            best = _snap_radius()
            for i, p in enumerate(handle_points(ob)):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < best:
                    near, best = i, (s - mouse).length
        snapping = event.ctrl or event.alt
        if near is None and not (ob is not None and snapping):
            hit = pick_curve(context, region, rv3d, mouse)
            if hit is not None and hit[0] != ob:
                msg = start_handles(context, hit[0], self.tool)
                if msg:
                    self.report({'WARNING'}, msg)
                    return {'CANCELLED'}
                self.report({'INFO'}, f"{TITLES[self.tool]}: {hit[0].name}, drag a handle")
                return {'FINISHED'}
            if ob is None:
                self.report({'WARNING'}, f"{TITLES[self.tool]}: click the curve")
                return {'CANCELLED'}
        st = state(ob)
        if near is not None:
            st["active"] = near
            set_state(ob, st)
        self.ob = ob
        self.st0 = dict(st, t=list(st["t"]))
        self.base = _world(ob)
        self.hp = handle_points(ob, self.base)
        self.slide = bool(event.shift and near is not None)
        self.h0 = Vector(self.hp[st["active"]])
        self.m0, self.lock = tuple(mouse), {}
        self.normal = _normal(context, self.base)
        self.what = ""
        if snapping and not self.slide:
            self._apply(context, event)              # the active handle goes to the snapped point
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _target(self, context, event):
        from .curves import drag_point, is_sc_curve
        free = self.slide
        p, what = drag_point(context, context.region, context.region_data, self.h0, self.m0,
                             (event.mouse_region_x, event.mouse_region_y), event.alt and not free, event.ctrl and not free,
                             self.lock, exclude={self.ob.name})
        owner = bpy.data.objects.get(self.lock.get("name") or "") if what == "curve" else None
        if owner is not None and is_sc_curve(owner):
            return p, what, (owner, _sc().curve_closest(_world(owner), tuple(p))[0], p)
        return p, what, None

    def _apply(self, context, event):
        q, what, hit = self._target(context, event)
        self.what = what
        if q is None:
            return
        st = state(self.ob)
        i = st["active"]
        if self.slide:
            u, _p = _sc().curve_closest(self.base, tuple(q))
            a, b = _domain(self.base)
            t = st["t"]
            lo = t[i - 1] if i > 0 else a
            hi = t[i + 1] if i + 1 < len(t) else b
            eps = 1e-6 * (b - a)
            t[i] = min(max(float(u), lo + eps if i > 0 else a), hi - eps if i + 1 < len(t) else b)
            set_state(self.ob, st)
            self.q = _sc().curve_eval(self.base, t[i], 0)[0]
            return
        rail = (_world(hit[0]), hit[1]) if hit is not None else None
        apply_move(context, self.ob, self.base, self.hp, st, q, self.normal, rail, bool(what))
        self.q = q

    def _header(self, context):
        st = state(self.ob)
        q = getattr(self, "q", None)
        mode = f" [{XFORM_LABELS[context.scene.surfcore_xform_type]}]" if self.tool == "XFORM" else ""
        what = f"  [{self.what} snap]" if self.what else ""
        pos = f" at {q[0]:.4f} {q[1]:.4f} {q[2]:.4f}" if q is not None else ""
        act = "slide handle" if self.slide else "handle"
        context.area.header_text_set(f"{TITLES[self.tool]}{mode}: {act} {st['active'] + 1}{pos}{what}   "
                                     "Esc / right button: cancel")

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            self._apply(context, event)
            self._header(context)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            st = state(self.ob)
            if self.tool == "XFORM" and context.scene.surfcore_xform_type == "TRANSLATE" and not self.slide:
                st["last"] = st["active"]
                set_state(self.ob, st)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            from .curveedit import replace_curve
            replace_curve(self.ob, self.base)
            set_state(self.ob, self.st0)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_handle_type(bpy.types.Operator):
    """Type the new position of the active handle: x y z (absolute) or r dx dy dz (relative to the handle)"""
    bl_idname = "surfcore.handle_type"
    bl_label = "Handle Position"
    bl_options = {'REGISTER', 'UNDO'}

    tool: EnumProperty(items=TOOL_ITEMS, default="STRETCH", options={'HIDDEN'})
    text: StringProperty(name="x y z", description="x y z, or r dx dy dz relative to the active handle")

    def invoke(self, context, event):
        if handle_curve(context, self.tool) is None:
            self.report({'WARNING'}, f"{TITLES[self.tool]}: click the curve first")
            return {'CANCELLED'}
        self.text = ""
        return context.window_manager.invoke_props_dialog(self, title="Handle position (x y z, or r dx dy dz)")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        from .curves import _parse_point
        ob = handle_curve(context, self.tool)
        if ob is None:
            return {'CANCELLED'}
        base = _world(ob)
        hp = handle_points(ob, base)
        st = state(ob)
        try:
            q = _parse_point(self.text, hp[st["active"]])
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        apply_move(context, ob, base, hp, st, q, _normal(context, base))
        if self.tool == "XFORM" and context.scene.surfcore_xform_type == "TRANSLATE":
            st["last"] = st["active"]
            set_state(ob, st)
        return {'FINISHED'}


class SURFCORE_OT_handle_key(bpy.types.Operator):
    """Keys of the handle tools: more / fewer handles, transform type, done"""
    bl_idname = "surfcore.handle_key"
    bl_label = "Handle Tool Key"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(items=[("MORE", "+ Handles", ""), ("LESS", "- Handles", ""),
                                ("TRANSLATE", "Translate", ""), ("ROTATE", "Rotate", ""),
                                ("ROTATE_SCALE", "Rotate_Scale", ""), ("DONE", "Done", "")], default="DONE", options={'HIDDEN'})

    def execute(self, context):
        if self.action == "DONE":
            if handle_curve(context) is None:
                return {'CANCELLED', 'PASS_THROUGH'}         # (Enter: Repeat Last Tool)
            clear_handles(context)
            self.report({'INFO'}, "Done")
            return {'FINISHED'}
        if self.action in XFORM_LABELS:
            context.scene.surfcore_xform_type = self.action
            ob = handle_curve(context, "XFORM")
            if ob is not None and self.action != "TRANSLATE":
                st = state(ob)
                if st.get("last") is not None:       # the translated handle becomes the pivot
                    st["active"] = 1 - st["last"]
                    set_state(ob, st)
            self.report({'INFO'}, f"Transform Curve: {XFORM_LABELS[self.action]}")
            return {'FINISHED'}
        ob = handle_curve(context, "STRETCH")
        if ob is None:
            return {'CANCELLED'}
        crv = _world(ob)
        st = state(ob)
        n = len(st["t"]) + (1 if self.action == "MORE" else -1)
        if not 2 <= n <= crv[0] + 1:
            self.report({'WARNING'}, f"Stretch: 2 to {crv[0] + 1} handles on a degree {crv[0]} curve")
            return {'CANCELLED'}
        st["t"] = even_params(crv, n)
        st["active"] = min(st["active"], n - 1)
        set_state(ob, st)
        self.report({'INFO'}, f"Stretch: {n} handles")
        return {'FINISHED'}


def _palette_op(tool, idname, label, doc):
    def execute(self, context):
        from .curveedit import picked_curves
        cs = picked_curves(context)
        if cs:
            msg = start_handles(context, cs[-1], tool)
            if msg:
                self.report({'WARNING'}, msg)
                return {'CANCELLED'}
        try:
            bpy.ops.wm.tool_set_by_id(name=TOOL_IDS[tool], space_type='VIEW_3D')
        except RuntimeError as e:
            self.report({'WARNING'}, f"{label}: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{label}: {cs[-1].name}, drag a handle" if cs else f"{label}: click the curve")
        return {'FINISHED'}

    return type("SURFCORE_OT_" + tool.lower(), (bpy.types.Operator,), {
        "__doc__": doc, "bl_idname": idname, "bl_label": label, "bl_options": {'REGISTER'},
        "poll": classmethod(lambda cls, context: context.mode == 'OBJECT'), "execute": execute})


SURFCORE_OT_stretch = _palette_op("STRETCH", "surfcore.stretch", "Stretch",
                                  "Stretch: drag handles on a curve; the curve stretches between them "
                                  "(its shape changes smoothly, knots stay)")
SURFCORE_OT_transform_curve = _palette_op("XFORM", "surfcore.transform_curve", "Transform Curve",
                                          "Transform Curve: move, turn or scale a curve by its end handles, "
                                          "e.g. so that it meets two rail curves")


# --------------------------------------------------------------------------- tools

def _handle_keymap(tool):
    km = [("surfcore.handle_click", {"type": 'LEFTMOUSE', "value": 'PRESS', **mods},
           {"properties": [("tool", tool)]})
          for mods in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True}, {"shift": True})]
    km += [("surfcore.handle_type", {"type": 'TAB', "value": 'PRESS'}, {"properties": [("tool", tool)]}),
           ("surfcore.handle_key", {"type": 'RET', "value": 'PRESS'}, {"properties": [("action", 'DONE')]}),
           ("surfcore.handle_key", {"type": 'NUMPAD_ENTER', "value": 'PRESS'}, {"properties": [("action", 'DONE')]}),
           ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
           ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)]
    if tool == "STRETCH":
        for key, act in (("NUMPAD_PLUS", "MORE"), ("PLUS", "MORE"), ("EQUAL", "MORE"),
                         ("NUMPAD_MINUS", "LESS"), ("MINUS", "LESS")):
            km.append(("surfcore.handle_key", {"type": key, "value": 'PRESS'}, {"properties": [("action", act)]}))
    else:
        for key, act in (("T", "TRANSLATE"), ("R", "ROTATE"), ("S", "ROTATE_SCALE")):
            km.append(("surfcore.handle_key", {"type": key, "value": 'PRESS'}, {"properties": [("action", act)]}))
    return tuple(km)


class SURFCORE_TL_stretch(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = TOOL_IDS["STRETCH"]
    bl_label = "Stretch"
    bl_description = ("Click a curve, then drag its handles: the curve stretches between them. "
                      "+/-: more or fewer handles. Shift+drag: slide a handle. Tab: type. Enter: done")
    bl_icon = "ops.transform.shear"
    bl_widget = None
    bl_keymap = _handle_keymap("STRETCH")

    def draw_settings(context, layout, tool):
        layout.prop(context.scene, "surfcore_stretch_param", expand=True)
        layout.prop(context.scene.surfcore_curve, "grid_spacing")


class SURFCORE_TL_transform_curve(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = TOOL_IDS["XFORM"]
    bl_label = "Transform Curve"
    bl_description = ("Click a curve, then drag a handle: Translate / Rotate / Rotate_Scale (T / R / S). "
                      "Ctrl+Alt: onto a rail curve. Tab: type. Enter: done")
    bl_icon = "ops.transform.transform"
    bl_widget = None
    bl_keymap = _handle_keymap("XFORM")

    def draw_settings(context, layout, tool):
        layout.prop(context.scene, "surfcore_xform_type", expand=True)
        layout.prop(context.scene.surfcore_curve, "grid_spacing")


TOOLS = (SURFCORE_TL_transform_curve, SURFCORE_TL_stretch)


# --------------------------------------------------------------------------- prompt and overlay

SNAP_HINT = "   Alt: grid  Ctrl: point  Ctrl+Alt: curve  Tab: type  Enter: done"


def prompt(context, idname):
    tool = {v: k for k, v in TOOL_IDS.items()}.get(idname)
    if tool is None:
        return None
    ob = handle_curve(context, tool)
    if tool == "STRETCH":
        if ob is None:
            return "Stretch: click the curve to stretch"
        n, deg = len(state(ob)["t"]), curve_degree(ob)
        return (f"Stretch ({ob.name}): drag a handle   +/-: handles ({n}, 2 to {deg + 1})   "
                "Shift+drag: slide a handle" + SNAP_HINT)
    mode = context.scene.surfcore_xform_type
    title = f"Transform Curve [{XFORM_LABELS[mode]}]"
    if ob is None:
        return f"{title}: click the curve to transform"
    what = {"TRANSLATE": "drag a handle, the curve moves with it",
            "ROTATE": "drag the white handle, the curve turns about the other one",
            "ROTATE_SCALE": "drag a handle, the curve turns and scales about the other one"}[mode]
    return f"{title} ({ob.name}): {what}   T / R / S: Translate / Rotate / Rotate_Scale" + SNAP_HINT


def curve_degree(ob):
    from .curves import curve_def
    return int(curve_def(ob)["degree"])


def draw_handles():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode or 'OBJECT', create=False)
        if tool is None or tool.idname not in TOOL_IDS.values():
            return                       # handles show only while Stretch / Transform Curve is active
        ob = handle_curve(ctx)
        if ob is None:
            return
        st = state(ob)
        hp = handle_points(ob)
    except (ReferenceError, ValueError, KeyError, AttributeError):
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(2.0)
    r = 7.0
    for i, p in enumerate(hp):
        s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
        if s is None:
            continue
        ring = []
        for k in range(16):
            a0, a1 = 2 * math.pi * k / 16, 2 * math.pi * (k + 1) / 16
            ring += [(s.x + r * math.cos(a0), s.y + r * math.sin(a0)), (s.x + r * math.cos(a1), s.y + r * math.sin(a1))]
        tri = [(s.x, s.y - r), (s.x - r * 0.6, s.y - r * 2.6), (s.x - r * 0.6, s.y - r * 2.6),
               (s.x + r * 0.6, s.y - r * 2.6), (s.x + r * 0.6, s.y - r * 2.6), (s.x, s.y - r)]
        active = i == st["active"]
        shader.uniform_float("color", (1.0, 1.0, 1.0, 1.0) if active else (0.95, 0.85, 0.25, 1.0))
        batch_for_shader(shader, 'LINES', {"pos": ring}).draw(shader)
        shader.uniform_float("color", (0.75, 0.3, 0.85, 1.0))
        batch_for_shader(shader, 'LINES', {"pos": tri}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


# --------------------------------------------------------------------------- registration

CLASSES = (SURFCORE_OT_handle_click, SURFCORE_OT_handle_type, SURFCORE_OT_handle_key,
           SURFCORE_OT_stretch, SURFCORE_OT_transform_curve)
_handle = None


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_xform_type = EnumProperty(name="Transform type", items=XFORM_TYPES, default="TRANSLATE",
                                                       description="Transform Curve mode (Alias default: Translate)")
    bpy.types.Scene.surfcore_stretch_param = EnumProperty(
        name="Parameter", default="LOCKED", description="Stretch: how the handles sit on the curve (Alias' Parameter)",
        items=[("LOCKED", "Locked", "The handles keep their parameter on the curve (Alias' default)"),
               ("FLOATING", "Floating", "A dragged inner handle slides along the curve to the point nearest its "
                                        "new place, so the curve changes least (the first and last stay locked)")])
    for t in TOOLS:
        bpy.utils.register_tool(t, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_handles, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    for t in reversed(TOOLS):
        try:
            bpy.utils.unregister_tool(t)
        except (RuntimeError, ValueError):
            pass
    if hasattr(bpy.types.Scene, "surfcore_xform_type"):
        del bpy.types.Scene.surfcore_xform_type
    if hasattr(bpy.types.Scene, "surfcore_stretch_param"):
        del bpy.types.Scene.surfcore_stretch_param
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
