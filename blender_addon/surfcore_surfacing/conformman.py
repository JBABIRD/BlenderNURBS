# SPDX-License-Identifier: GPL-3.0-or-later
"""Conform Rig's handles in the view (Alias: "Click-drag to slide target along surface." with the buttons Translate, Rotate,
Scale, Elevate and Flip; the toolbox's Change Contact Point with Reset and Done).

After Conform Rig runs from the palette (or its options window) the contact point is drawn on the destination, the buttons beside it:

- click a button, or Tab: what a drag and a typed value change;
- Translate: drag along the destination, the contact point goes with the mouse; typed: Contact U and V, 0 .. 1 (Surfcore's);
- Rotate: drag left or right with any button; typed: degrees, "r 5" 5 more (Alias' ABS and REL);
- Scale: left button in proportion, middle along the surface, right the thickness; a typed number: in proportion;
- Elevate: drag up or down; typed: mm, "r 5" 5 more;
- Flip: the other side of the destination;
- Contact (Alias' Change Contact Point): three arrows and three balls on the original targets move the contact point and turn the
  reference plane (parallel to X-Y at the start); typed: x y z, "r x y z"; Reset: the default position and orientation; Done: back;
- Esc, Enter, or starting another tool ends it (the result stays; undo goes back before the Conform Rig).

Each change conforms the targets again from their shapes before and writes the operator's options. How far a drag turns, scales or
lifts (0.5 degree, a factor 2 per 200 pixels, the contact point's depth) was not compared with Alias.
"""
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from .bendman import DEG_PER_PX, DOUBLE_PX, KEYS as NUMBER_KEYS
from .system import command

MODES = ("TRANSLATE", "ROTATE", "SCALE", "ELEVATE")
LABELS = {"TRANSLATE": "Translate", "ROTATE": "Rotate", "SCALE": "Scale", "ELEVATE": "Elevate", "FLIP": "Flip", "CONTACT": "Contact",
          "RESET": "Reset", "DONE": "Done"}
KEYS = {**NUMBER_KEYS, 'SPACE': " ", 'R': "r ", 'COMMA': " "}
MARK_RGBA = (0.2, 0.85, 1.0, 1.0)
TEXT_RGBA = (1.0, 1.0, 1.0, 1.0)
COLORS = ((0.95, 0.25, 0.2, 1.0), (0.3, 0.85, 0.3, 1.0), (0.35, 0.5, 1.0, 1.0))
BALL_PX, ARROW_PX, REACH_PX = 60.0, 105.0, 12.0
TURN_PER_PX = 0.25                              # as the construction plane's circles

_state = {"targets": None, "bases": None, "S": None, "flat": None, "base": None, "on_surface": False, "parallel": 1.0, "values": None,
          "mode": "TRANSLATE", "typed": "", "drag": None, "handlers": [], "running": False, "seen": None, "note": ""}


def _copy(values):
    return {k: list(x) if hasattr(x, "__len__") else x for k, x in values.items()}


def setup(targets, bases, S, flat, base, values, parallel, on_surface):
    """Remember a Conform Rig run: the targets' names and refined (kind, tuple) before it, the destination (its Flat), the default
    contact point on the targets and the options (conformrig.VALUES)."""
    _state.update(targets=list(targets), bases=bases, S=S, flat=flat, base=np.array(base, dtype=float), parallel=parallel,
                  on_surface=on_surface, values=_copy(values), typed="", drag=None, note="")
    _state["seen"] = _fingerprint()


def _fingerprint():
    from .rigs import _world_points
    obs = [bpy.data.objects.get(n) for n in _state["targets"] or []]
    return [None if o is None else _world_points(o).copy() for o in obs]


# --------------------------------------------------------------------------- geometry

def place():
    """(contact point on the destination, its normal there; flipped: the other way)."""
    from .conformrig import _frame
    v, (du_, dv_) = _state["values"], _state["flat"].dom
    u, w = (np.array([a + (b - a) * t]) for (a, b), t in ((du_, v["contact_u"]), (dv_, v["contact_v"])))
    P, n, _a, _b = _frame(_state["flat"].sc, _state["S"], u, w, du_, dv_)
    return P[0], -n[0] if v["flip"] else n[0]


def under_mouse(region, rv3d, mouse):
    """(u, v) as shares 0 .. 1 of the destination's point under the mouse, nearest to the viewer; None beside it."""
    from .conformrig import _frame
    from .meshman import view_ray
    o, d = view_ray(region, rv3d, (float(mouse[0]), float(mouse[1])))
    F = _state["flat"]
    A, e1, e2 = F.P[:, 0], F.P[:, 1] - F.P[:, 0], F.P[:, 2] - F.P[:, 0]
    h = np.cross(d, e2)
    det = (e1 * h).sum(1)
    edge_on = np.abs(det) < 1e-14 * max(float(np.abs(e1).max() * np.abs(e2).max()), 1e-300)
    f = 1.0 / np.where(edge_on, 1.0, det)
    s = o - A
    a = f * (s * h).sum(1)
    q = np.cross(s, e1)
    b = f * (q @ d)
    t = f * (e2 * q).sum(1)
    on = ~edge_on & (a >= -1e-9) & (b >= -1e-9) & (a + b <= 1 + 1e-9) & (t > 0 if rv3d.is_perspective else True)
    if not on.any():
        return None
    i = int(np.argmin(np.where(on, t, np.inf)))
    uv = F.UV[i, 0] + a[i] * (F.UV[i, 1] - F.UV[i, 0]) + b[i] * (F.UV[i, 2] - F.UV[i, 0])
    m = np.cross(d, np.eye(3)[int(np.argmin(np.abs(d)))])
    m /= np.linalg.norm(m)
    M = np.array([m, np.cross(d, m)])                        # from the triangle onto the surface: Newton across the ray
    for _ in range(8):
        P, _n, Su, Sv = _frame(F.sc, _state["S"], uv[:1], uv[1:], *F.dom)
        J, r = M @ np.stack([Su[0], Sv[0]], 1), M @ (o - P[0])
        if abs(np.linalg.det(J)) < 1e-12 * max(float(np.abs(J).max()) ** 2, 1e-300):
            break
        step = np.linalg.solve(J, r)
        uv = np.array([np.clip(x, *dom) for x, dom in zip(uv + step, F.dom)])
        if float(np.abs(step).max()) < 1e-12:
            break
    return tuple(float((x - lo) / (hi - lo)) for x, (lo, hi) in zip(uv, F.dom))


def _px(region, rv3d, p):
    from mathutils import Vector
    from .viewmath import location_3d_to_region_2d
    q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
    return None if q is None else np.array((q.x, q.y))


def unit_per_px(region, rv3d, p):
    from mathutils import Vector
    from .planeman import _units_per_px
    return _units_per_px(region, rv3d, Vector(tuple(map(float, p)))) or 0.0


def contact():
    """The contact point on the original targets and the reference plane's axes (columns)."""
    from .conformrig import turn_matrix
    return _state["base"] + np.array(_state["values"]["contact_point"]), turn_matrix(_state["values"]["contact_turn"])


def contact_handles(region, rv3d):
    """{(kind, axis): pixels} of the contact point's arrows and balls on the original targets, and ("CENTER", None)."""
    c, R = contact()
    q, w = _px(region, rv3d, c), unit_per_px(region, rv3d, c)
    if q is None or not w:
        return {}
    out = {("CENTER", None): q}
    for i in range(3):
        for kind, d in (("BALL", BALL_PX), ("ARROW", ARROW_PX)):
            p = _px(region, rv3d, c + R[:, i] * d * w)
            if p is not None and np.linalg.norm(p - q) > REACH_PX:          # (an axis seen end-on has none)
                out[(kind, i)] = p
    return out


def contact_hit(region, rv3d, mouse):
    best = None
    for key, p in contact_handles(region, rv3d).items():
        d = float(np.linalg.norm(p - mouse))
        if key[0] != "CENTER" and d <= REACH_PX and (best is None or d < best[0]):
            best = (d, key)
    return best and best[1]


def buttons(region, rv3d):
    """[(name, x, y, width, height)] of the buttons in pixels (kept in the view)."""
    changing = _state["mode"] == "CONTACT"
    names = ("RESET", "DONE") if changing else (*MODES, "FLIP", "CONTACT")
    q = _px(region, rv3d, contact()[0] if changing else place()[0])
    w, h, gap = 72.0, 20.0, 4.0
    n = len(names)
    x, y = (region.width / 2, region.height / 2) if q is None else (q[0] + 24, q[1] - (150 if changing else 40))
    x = min(max(x, 8.0), max(region.width - n * w - (n - 1) * gap - 8, 8.0))
    y = min(max(y, 40.0), max(region.height - h - 60, 40.0))
    return [(m, x + i * (w + gap), y, w, h) for i, m in enumerate(names)]


def button_at(region, rv3d, mouse):
    for m, x, y, w, h in buttons(region, rv3d):
        if x <= mouse[0] <= x + w and y <= mouse[1] <= y + h:
            return m
    return None


# --------------------------------------------------------------------------- changing the rig

def begin_drag(region, rv3d, mouse, button):
    """The drag that starts at the mouse (region pixels), or None where there is nothing to take."""
    mouse = np.array(mouse, dtype=float)
    d = {"button": button, "start": mouse, "values": _copy(_state["values"]), "moved": False}
    if _state["mode"] == "CONTACT":
        d["handle"], d["frame"] = contact_hit(region, rv3d, mouse), contact()
        return d if button == 'LEFTMOUSE' and d["handle"] else None
    p = place()[0]
    q = _px(region, rv3d, p)
    d["off"] = np.zeros(2) if q is None else q - mouse             # the contact point keeps its place beside the mouse
    d["per_px"] = unit_per_px(region, rv3d, p)
    return d


def dragged(d, mouse, region, rv3d):
    """The values after the drag d came to the mouse."""
    v, mouse, mode = _copy(d["values"]), np.array(mouse, dtype=float), _state["mode"]
    dx, dy = mouse - d["start"]
    if mode == "TRANSLATE":
        at = under_mouse(region, rv3d, mouse + d["off"])
        _state["note"] = "" if at else "beside the destination"
        if at is None:
            return _state["values"]
        v["contact_u"], v["contact_v"] = at
    elif mode == "ROTATE":
        v["rotate"] += math.radians(DEG_PER_PX * dx)
    elif mode == "SCALE":
        key = {'LEFTMOUSE': "scale", 'MIDDLEMOUSE': "scale_surface", 'RIGHTMOUSE': "scale_thickness"}[d["button"]]
        v[key] = min(max(v[key] * 2.0 ** (dx / DOUBLE_PX), 1e-3), 1e3)
    elif mode == "ELEVATE":
        v["elevate"] += dy * d["per_px"]
    else:
        from mathutils import Matrix, Vector
        from .planeman import axis_drag
        (kind, i), (c, R) = d["handle"], d["frame"]
        if kind == "ARROW":
            p, a = Vector(c), Vector(R[:, i])
            s = axis_drag(region, rv3d, tuple(d["start"]), tuple(mouse), p, a, ARROW_PX)
            v["contact_point"] = (np.array(v["contact_point"]) + R[:, i] * s).tolist()
        else:
            ang = math.radians(TURN_PER_PX * (dx if abs(dx) >= abs(dy) else dy))
            v["contact_turn"] = list((Matrix.Rotation(ang, 3, Vector(R[:, i])) @ Matrix(R.tolist())).to_euler('XYZ'))
    return v


def typed_values(text, per_mm):
    """The values after typing the text; ValueError with what is wrong."""
    words = text.split()
    rel = bool(words) and words[0] == "r"
    try:
        x = [float(w) for w in words[rel:]]
    except ValueError:
        x = []
    mode, v = _state["mode"], _copy(_state["values"])
    want, what = {"TRANSLATE": (2, "Contact U and V (0 .. 1)"), "CONTACT": (3, "x y z, or r x y z"), "SCALE": (1, "a number")}.get(
        mode, (1, "a number, or r and a number"))
    if len(x) != want or rel and mode in {"TRANSLATE", "SCALE"}:
        raise ValueError(f"{text.strip()!r}: type {what}")
    if mode == "TRANSLATE":
        if not all(0.0 <= a <= 1.0 for a in x):
            raise ValueError("Contact U and V lie in 0 .. 1")
        v["contact_u"], v["contact_v"] = x
    elif mode == "ROTATE":
        v["rotate"] = math.radians(x[0]) + (v["rotate"] if rel else 0.0)
    elif mode == "SCALE":
        if x[0] <= 0:
            raise ValueError("the scale must be above 0")
        v["scale"] = x[0]
    elif mode == "ELEVATE":
        v["elevate"] = x[0] * per_mm + (v["elevate"] if rel else 0.0)
    else:                                                       # the contact point's place (r: from where it is)
        p = np.array(x) * per_mm
        v["contact_point"] = (p + np.array(v["contact_point"]) if rel else p - _state["base"]).tolist()
    return v


def press_button(name):
    """A click on a button. True: the targets change."""
    _state.update(typed="", note="")
    if name == "FLIP":
        _state["values"]["flip"] = not _state["values"]["flip"]
    elif name == "RESET":
        _state["values"].update(contact_point=[0.0, 0.0, 0.0], contact_turn=[0.0, 0.0, 0.0])
    else:
        _state["mode"] = "TRANSLATE" if name == "DONE" else name
        return False
    return True


def apply(context, write_options=True):
    """Conform the targets again with the current values; write the operator's options."""
    from .conformrig import conformed
    from .latticerig import _write_tuple
    v, S, flat = _state["values"], _state["S"], _state["flat"]
    for n, (kind, T) in zip(_state["targets"], _state["bases"]):
        o = bpy.data.objects.get(n)
        if o is not None:
            _write_tuple(o, kind, *conformed(flat.sc, S, kind, T, _state["base"], v, _state["parallel"], flat, _state["on_surface"]))
    context.view_layer.update()
    _state["seen"] = _fingerprint()
    if write_options:
        from . import rigrecord
        rigrecord.update(_state["targets"], **v)
        ops = context.window_manager.operators
        if ops and ops[-1].bl_idname == "SURFCORE_OT_conform_rig":
            for k, x in v.items():
                setattr(ops[-1].properties, k, x)
            from .floatopts import accept_values
            accept_values(context.window_manager)        # written by code: no redo


# --------------------------------------------------------------------------- drawing

def _value_text():
    from .units import mm_per_unit
    v, mm, mode = _state["values"], mm_per_unit(), _state["mode"]
    if mode == "TRANSLATE":
        return f"U {v['contact_u']:.4f} V {v['contact_v']:.4f}"
    if mode == "ROTATE":
        return f"{math.degrees(v['rotate']):.4g} deg"
    if mode == "SCALE":
        return f"{v['scale']:.4f}  surface {v['scale_surface']:.4f}  thickness {v['scale_thickness']:.4f}"
    if mode == "ELEVATE":
        return f"{v['elevate'] * mm:.4f} mm"
    return "  ".join(f"{x * mm:.4f}" for x in contact()[0]) + " mm"


def _square(q, r):
    return [q + np.array(d) * r for d in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _draw_px():
    import blf
    if not _state["running"] or _state["values"] is None:
        return
    region, rv3d = bpy.context.region, bpy.context.region_data
    if region is None or rv3d is None:
        return
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')

    def fill(pts, rgba):
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'TRI_FAN', {"pos": [(float(p[0]), float(p[1])) for p in pts]}).draw(sh)

    def line(a, b, rgba):
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'LINES', {"pos": [tuple(map(float, a)), tuple(map(float, b))]}).draw(sh)
    p, n = place()
    q = _px(region, rv3d, p)
    if q is not None:
        tip = _px(region, rv3d, p + n * 40 * unit_per_px(region, rv3d, p))
        if tip is not None:
            line(q, tip, MARK_RGBA)
        fill(_square(q, 4), MARK_RGBA)
    H = contact_handles(region, rv3d) if _state["mode"] == "CONTACT" else {}
    for (kind, i), e in H.items():
        if kind == "CENTER":
            fill(_square(e, 4), MARK_RGBA)
            continue
        c = H[("CENTER", None)]
        d = (e - c) / np.linalg.norm(e - c)
        if kind == "ARROW":
            line(c, e, COLORS[i])
            m = np.array((-d[1], d[0]))
            fill([e + d * 10, e - d * 8 + m * 6, e - d * 8 - m * 6], COLORS[i])
        else:
            fill([e + 7 * np.array((math.cos(a), math.sin(a))) for a in np.linspace(0, 2 * math.pi, 16, endpoint=False)], COLORS[i])
    row = buttons(region, rv3d)
    on = {_state["mode"]} | ({"FLIP"} if _state["values"]["flip"] else set())
    blf.size(0, 12)
    for m, x, y, w, h in row:
        fill([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], (0.25, 0.45, 0.6, 0.9) if m in on else (0.2, 0.2, 0.2, 0.8))
        blf.color(0, *TEXT_RGBA)
        blf.position(0, x + (w - blf.dimensions(0, LABELS[m])[0]) / 2, y + 6, 0)
        blf.draw(0, LABELS[m])
    blf.position(0, row[0][1], row[0][2] - 16, 0)
    blf.draw(0, _state["typed"] + "_" if _state["typed"] else _value_text())
    gpu.state.blend_set('NONE')


def _tag_redraw(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- the modal operator

STATUS = {"TRANSLATE": "Conform Rig: click-drag to slide target along surface, or type Contact U V + Enter",
          "ROTATE": "Conform Rig: drag left or right to turn the target about the contact point, or type the angle (r: relative) + Enter",
          "SCALE": "Conform Rig: drag sideways to scale: left in proportion, middle along the surface, right the thickness; or type it + Enter",
          "ELEVATE": "Conform Rig: drag up or down to lift the target, or type the elevation in mm (r: relative) + Enter",
          "CONTACT": "Use the manipulator to translate the contact point or rotate the reference frame. Click [Done] to finish, or [Reset] to use "
                     "the default position and orientation"}


class SURFCORE_OT_conform_rig_handles(bpy.types.Operator):
    """Conform Rig handles (Alias): slide, turn, scale, lift and flip the target on the destination, change its contact point"""
    bl_idname = "surfcore.conform_rig_handles"
    bl_label = "Conform Rig Handles"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps the Conform Rig

    def invoke(self, context, event):
        from . import prompts
        if _state["values"] is None:
            return {'CANCELLED'}
        if _state["running"]:                # already running (a redo): it shows the new state
            self._show(context)
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state.update(running=True, seen=_fingerprint())
        prompts.running(self, end)
        if not _state["handlers"]:
            _state["handlers"] = [bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')]
        context.window_manager.modal_handler_add(self)
        return self._show(context)

    def _show(self, context):
        from .prompts import set_status
        note = f"   ({_state['note']})" if _state["note"] else ""
        set_status(context, f"{STATUS[_state['mode']]} ({_value_text()}); Tab: the next button; Esc: done{note}")
        _tag_redraw(context)
        return {'RUNNING_MODAL'}

    def _alive(self, event):
        from . import prompts
        from .twistman import _same
        if any(bpy.data.objects.get(n) is None for n in _state["targets"] or []) or getattr(self, "_sid", None) != prompts._session["id"]:
            return False
        # undone or edited elsewhere: these handles no longer apply
        return not (event.value in {'PRESS', 'RELEASE'} and _state["drag"] is None and _state["seen"] is not None
                    and not _same(_state["seen"], _fingerprint()))

    def modal(self, context, event):
        from .prompts import _viewport_at
        if not _state["running"]:
            return {'CANCELLED'}
        if not self._alive(event):
            end(context)
            return {'CANCELLED', 'PASS_THROUGH'}        # (the click goes on to what it was meant for)
        if command(event) and event.type == 'Z' and event.value == 'PRESS':     # undo / redo: the handles end with it
            end(context)
            return {'PASS_THROUGH'}
        if _state["drag"] is not None:
            return self._dragging(context, event)
        if event.value == 'PRESS' and event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and not _state["typed"]:
            if _state["mode"] == "CONTACT":                      # back to the rig, as its Done
                press_button("DONE")
                return self._show(context)
            end(context)
            return {'FINISHED'}
        at = _viewport_at(context, event)
        if at is None or event.alt or event.ctrl or event.shift or event.value != 'PRESS':
            return {'PASS_THROUGH'}
        if self._typing(context, event):
            return self._show(context)
        if event.type not in {'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE'}:
            return {'PASS_THROUGH'}
        _win, area, region = at
        rv3d = region.data
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        b = button_at(region, rv3d, mouse) if event.type == 'LEFTMOUSE' else None
        if b is not None:
            if press_button(b):
                apply(context)
            return self._show(context)
        if _state["mode"] == "TRANSLATE" and event.type != 'LEFTMOUSE':
            return {'PASS_THROUGH'}
        d = begin_drag(region, rv3d, mouse, event.type)
        if d is None:
            return {'PASS_THROUGH'}
        _state.update(typed="", note="", drag={**d, "view": (region, rv3d), "corner": (region.x, region.y)})
        return self._show(context)

    def _dragging(self, context, event):
        d = _state["drag"]
        if event.type == 'MOUSEMOVE':
            m = np.array((event.mouse_x - d["corner"][0], event.mouse_y - d["corner"][1]), dtype=float)
            d["moved"] = d["moved"] or float(np.abs(m - d["start"]).sum()) > 3
            if d["moved"]:
                _state["values"] = dragged(d, m, *d["view"])
                apply(context, write_options=False)
                return self._show(context)
        elif event.type == 'ESC' and event.value == 'PRESS':          # back to where the drag began
            _state.update(values=d["values"], drag=None, note="")
            apply(context)
            return self._show(context)
        elif event.type == d["button"] and event.value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply(context)
            return self._show(context)
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
        text = _state["typed"]
        if event.type == 'TAB':
            m = _state["mode"]
            _state.update(mode=MODES[(MODES.index(m) + 1) % len(MODES)] if m in MODES else "TRANSLATE", typed="", note="")
        elif event.type in KEYS and (event.type not in {'SPACE', 'COMMA'} or text) and not (event.type == 'R' and text):
            _state["typed"] += KEYS[event.type]
        elif event.type == 'BACK_SPACE' and text:
            _state["typed"] = "" if text == "r " else text[:-1]
        elif event.type == 'ESC' and text:
            _state["typed"] = ""
        elif event.type in {'RET', 'NUMPAD_ENTER'} and text:
            from .units import mm_per_unit
            _state.update(typed="", note="")
            try:
                _state["values"] = typed_values(text, 1.0 / mm_per_unit(context.scene))
                apply(context)
            except ValueError as e:
                _state["note"] = str(e)
        else:
            return False
        return True


def _remove_drawing():
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


def end(context):
    from .prompts import set_status
    _state.update(running=False, typed="", drag=None, mode="TRANSLATE")
    _remove_drawing()
    try:
        set_status(context, None)
        _tag_redraw(context)
    except (AttributeError, ReferenceError):
        pass


def start():
    """Start the handles from a timer (after the Conform Rig returned)."""
    from .history import _view_override
    over = _view_override(bpy.context)
    if over is not None:
        with over:
            try:
                bpy.ops.surfcore.conform_rig_handles('INVOKE_DEFAULT')
            except RuntimeError as e:
                print(f"surfcore: conform rig handles: {e}")
    return None


def start_later():
    bpy.app.timers.register(start, first_interval=0.05)


CLASSES = (SURFCORE_OT_conform_rig_handles,)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """A file was loaded: the modal is gone; the handles' state and drawing must go too."""
    _state.update(running=False, typed="", drag=None, values=None, targets=None, seen=None, flat=None)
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
