# SPDX-License-Identifier: GPL-3.0-or-later
"""Bend Rig's Translate / Rotate / Scale by dragging in the view (Alias: "Click-drag to slide target along curve, or type in
translation", "Click-drag to rotate target, or type in rotation angle", "Click-drag to scale: Left = proportional scale,
Middle = scale target along curve, Right = scale width of target").

After Bend Rig runs from the palette (or its options window) the bend curve and the targets' middle on it are drawn, with the
three buttons beside it:

- click a button, or Tab: which of the three a drag and a typed value change;
- Translate: drag with the left button: the targets slide along the curve; a typed number: the middle's length from the start (mm);
- Rotate: drag sideways (0.5 degree per pixel); a typed number: degrees;
- Scale: left button lengths and width, middle button lengths along the curve, right button width; a typed number: lengths;
- Esc, Enter, or starting another tool ends it (the bend stays; undo goes back before the Bend Rig).

Each change bends the targets again from their shapes before the Bend Rig and writes Slide, Rotate, Scale Length and Scale
Width into the operator's options, so the options window and a redo give the same result. How far a drag moves (0.5 degree,
a factor 2 per 200 pixels) was not compared with Alias.
"""
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from .system import command

DEG_PER_PX = 0.5
DOUBLE_PX = 200.0                              # a drag this long doubles the scale
MODES = ("TRANSLATE", "ROTATE", "SCALE")
LABELS = {"TRANSLATE": "Translate", "ROTATE": "Rotate", "SCALE": "Scale"}
BUTTONS = {"TRANSLATE": {'LEFTMOUSE'}, "ROTATE": {'LEFTMOUSE'}, "SCALE": {'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE'}}
CURVE_RGBA = (0.2, 0.85, 1.0, 0.8)
SEL_RGBA = (1.0, 1.0, 1.0, 1.0)

_state = {"targets": None, "bases": None, "points": None, "fit": None, "axis": "X", "lo": None, "hi": None, "crv": None,
          "frames": None, "fit_length": False, "values": None, "mode": "TRANSLATE", "typed": "", "drag": None, "handlers": [],
          "running": False, "seen": None, "note": ""}


def setup(targets, bases, points, fit, axis, lo, hi, crv, fit_length, slide, rotate, scale, width):
    """Remember a Bend Rig run: the targets' names, their (kind, tuple) and world points before it, the minimums (None:
    only the CVs move), the axis and box, the world bend curve and the options."""
    from .rigs import _curve_frames
    _state.update(targets=list(targets), bases=bases, points=[np.array(p, dtype=float) for p in points], fit=fit, axis=axis,
                  lo=np.array(lo, dtype=float), hi=np.array(hi, dtype=float), crv=crv, frames=_curve_frames(crv, 1000),
                  fit_length=bool(fit_length), typed="", drag=None, note="",
                  values={"slide": float(slide), "rotate": float(rotate), "scale": float(scale), "width": float(width)})
    _state["seen"] = _fingerprint()


def _fingerprint():
    from .rigs import _world_points
    obs = [bpy.data.objects.get(n) for n in _state["targets"] or []]
    return [None if o is None else _world_points(o).copy() for o in obs]


# --------------------------------------------------------------------------- the place on the curve

def place():
    """(the targets' middle on the curve, the curve's unit tangent there); straight on past its ends."""
    L, C, T = _state["frames"]
    s = L[-1] / 2 if _state["fit_length"] else _state["values"]["slide"]
    if s <= 0:
        return C[0] + T[0] * s, T[0]
    if s >= L[-1]:
        return C[-1] + T[-1] * (s - L[-1]), T[-1]
    q = int(np.clip(np.searchsorted(L, s) - 1, 0, len(L) - 2))
    f = (s - L[q]) / max(L[q + 1] - L[q], 1e-300)
    t = T[q] + (T[q + 1] - T[q]) * f
    return C[q] + (C[q + 1] - C[q]) * f, t / np.linalg.norm(t)


def _px(region, rv3d, p):
    from mathutils import Vector
    from .viewmath import location_3d_to_region_2d
    q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
    return None if q is None else np.array((q.x, q.y))


def px_direction(region, rv3d):
    """How the targets' middle runs on screen: (unit direction, pixels per unit of length), or None where the curve
    points at the viewer."""
    p, t = place()
    L = _state["frames"][0][-1] or 1.0
    h = 0.01 * L
    a, b = _px(region, rv3d, p - t * h), _px(region, rv3d, p + t * h)
    if a is None or b is None:
        return None
    d = b - a
    n = float(np.linalg.norm(d))
    if n / (2 * h) * L < 8.0:                       # the whole curve is shorter than a few pixels from here
        return None
    return d / n, n / (2 * h)


def buttons(region, rv3d):
    """[(mode, x, y, width, height)] of the three buttons in pixels, beside the targets' middle (kept in the view)."""
    q = _px(region, rv3d, place()[0])
    w, h, gap = 76.0, 20.0, 4.0
    x, y = (region.width / 2, region.height / 2) if q is None else (q[0] + 24, q[1] - 40)
    x = min(max(x, 8.0), max(region.width - 3 * w - 2 * gap - 8, 8.0))
    y = min(max(y, 40.0), max(region.height - h - 60, 40.0))
    return [(m, x + i * (w + gap), y, w, h) for i, m in enumerate(MODES)]


def button_at(region, rv3d, mouse):
    for m, x, y, w, h in buttons(region, rv3d):
        if x <= mouse[0] <= x + w and y <= mouse[1] <= y + h:
            return m
    return None


# --------------------------------------------------------------------------- changing the bend

def dragged(mode, button, start, delta, direction=None):
    """The values after a drag of delta (pixels) from the values `start`; direction: px_direction at the drag's start."""
    v = dict(start)
    if mode == "TRANSLATE":
        if direction is not None:
            d, per = direction
            v["slide"] = start["slide"] + float(np.dot(delta, d)) / per
    elif mode == "ROTATE":
        v["rotate"] = start["rotate"] + math.radians(DEG_PER_PX * delta[0])
    else:
        f = 2.0 ** (delta[0] / DOUBLE_PX)
        if button in {'LEFTMOUSE', 'MIDDLEMOUSE'}:
            v["scale"] = min(max(start["scale"] * f, 1e-3), 1e3)
        if button in {'LEFTMOUSE', 'RIGHTMOUSE'}:
            v["width"] = min(max(start["width"] * f, 1e-3), 1e3)
    return v


def typed_values(mode, x, per_mm):
    """The values after typing x; ValueError with what is wrong."""
    v = dict(_state["values"])
    if mode == "TRANSLATE":
        v["slide"] = x * per_mm
    elif mode == "ROTATE":
        v["rotate"] = math.radians(x)
    elif x <= 0:
        raise ValueError("the scale must be above 0")
    else:
        v["scale"] = x
    return v


def bend_fn(X):
    from .rigs import bend_points
    v = _state["values"]
    return bend_points(X, _state["axis"], _state["lo"], _state["hi"], _state["crv"], _state["fit_length"], v["slide"],
                       v["rotate"], v["scale"], v["width"])


def apply(context, write_options=True):
    """Bend the targets again with the current values; write the operator's options."""
    from .rigs import _write, move_targets, refined
    obs = [bpy.data.objects.get(n) for n in _state["targets"]]
    keep = [i for i, o in enumerate(obs) if o is not None]
    if _state["fit"] is None:
        for i in keep:
            _write(obs[i], bend_fn(_state["points"][i]))
    else:
        move_targets([obs[i] for i in keep], bend_fn, refined([_state["bases"][i] for i in keep], _state["fit"]))
    context.view_layer.update()
    _state["seen"] = _fingerprint()
    if write_options:
        from . import rigrecord
        v = _state["values"]
        rigrecord.update(_state["targets"], slide=v["slide"], rotate=v["rotate"], scale=v["scale"], scale_width=v["width"])
        ops = context.window_manager.operators
        if ops and ops[-1].bl_idname == "SURFCORE_OT_bend_rig":
            p, v = ops[-1].properties, _state["values"]
            p.slide, p.rotate, p.scale, p.scale_width = v["slide"], v["rotate"], v["scale"], v["width"]
            from .floatopts import accept_values
            accept_values(context.window_manager)        # written by code: no redo


# --------------------------------------------------------------------------- drawing

def _draw_view():
    if not _state["running"] or _state["frames"] is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))
    sh.uniform_float("lineWidth", 2.0)
    sh.uniform_float("color", CURVE_RGBA)
    C = _state["frames"][1]
    batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in C[::10]] + [tuple(map(float, C[-1]))]}).draw(sh)
    gpu.state.blend_set('NONE')


def _value_text(mode):
    from .units import mm_per_unit
    v = _state["values"]
    if mode == "TRANSLATE":
        return f"{v['slide'] * mm_per_unit():.4f} mm"
    if mode == "ROTATE":
        return f"{math.degrees(v['rotate']):.4g} deg"
    return f"L={v['scale']:.4f} W={v['width']:.4f}"


def _draw_px():
    import blf
    if not _state["running"] or _state["frames"] is None:
        return
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    q = _px(region, rv3d, place()[0])
    quads = [(x, y, w, h, (0.25, 0.45, 0.6, 0.9) if m == _state["mode"] else (0.2, 0.2, 0.2, 0.8)) for m, x, y, w, h in buttons(region, rv3d)]
    if q is not None:
        quads.append((q[0] - 4, q[1] - 4, 8, 8, CURVE_RGBA))
    for x, y, w, h, rgba in quads:
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'TRI_FAN', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]}).draw(sh)
    font = 0
    blf.size(font, 12)
    blf.color(font, *SEL_RGBA)
    row = buttons(region, rv3d)
    for m, x, y, w, h in row:
        tw, _th = blf.dimensions(font, LABELS[m])
        blf.position(font, x + (w - tw) / 2, y + 6, 0)
        blf.draw(font, LABELS[m])
    blf.position(font, row[0][1], row[0][2] - 16, 0)
    blf.draw(font, _state["typed"] + "_" if _state["typed"] else _value_text(_state["mode"]))
    gpu.state.blend_set('NONE')


def _tag_redraw(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- the modal operator

STATUS = {"TRANSLATE": "Bend Rig: drag to slide the targets along the curve, or type the translation in mm + Enter",
          "ROTATE": "Bend Rig: drag sideways to turn the targets, or type the angle in degrees + Enter",
          "SCALE": "Bend Rig: drag sideways to scale: left button both, middle along the curve, right the width; or type the scale along the "
                   "curve + Enter"}
KEYS = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6", 'SEVEN': "7", 'EIGHT': "8",
        'NINE': "9", 'PERIOD': ".", 'MINUS': "-", 'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-",
        **{f'NUMPAD_{i}': str(i) for i in range(10)}}


class SURFCORE_OT_bend_rig_handles(bpy.types.Operator):
    """Bend Rig handles (Alias): slide, turn and scale the targets on the bend curve"""
    bl_idname = "surfcore.bend_rig_handles"
    bl_label = "Bend Rig Handles"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps the Bend Rig

    def invoke(self, context, event):
        from . import prompts
        if _state["points"] is None:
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
        set_status(context, f"{STATUS[_state['mode']]} ({_value_text(_state['mode'])}); Tab: the next of Translate / Rotate / Scale; "
                            f"Esc: done{note}")

    def _end(self, context):
        end(context)

    def _alive(self, event):
        from . import prompts
        from .twistman import _same
        if any(bpy.data.objects.get(n) is None for n in _state["targets"] or []):
            return False
        if getattr(self, "_sid", None) != prompts._session["id"]:
            return False
        # undone or edited elsewhere: these handles no longer apply
        return not (event.value in {'PRESS', 'RELEASE'} and _state["drag"] is None and _state["seen"] is not None
                    and not _same(_state["seen"], _fingerprint()))

    def _show(self, context):
        self._status(context)
        _tag_redraw(context)
        return {'RUNNING_MODAL'}

    def _mode(self, context, m):
        _state.update(mode=m, typed="", note="")
        return self._show(context)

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
        if _state["drag"] is not None:
            return self._dragging(context, event, at)
        if event.value == 'PRESS' and event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and not _state["typed"]:
            self._end(context)
            return {'FINISHED'}
        if at is None or event.alt or event.ctrl:
            return {'PASS_THROUGH'}
        if event.value == 'PRESS' and self._typing(context, event):
            return {'RUNNING_MODAL'}
        _win, area, region = at
        rv3d = region.data
        mouse = np.array((event.mouse_x - region.x, event.mouse_y - region.y), dtype=float)
        if event.value != 'PRESS' or event.shift:
            return {'PASS_THROUGH'}
        if event.type == 'LEFTMOUSE':
            m = button_at(region, rv3d, mouse)
            if m is not None:
                return self._mode(context, m)
        if event.type in BUTTONS[_state["mode"]]:
            if _state["mode"] == "TRANSLATE" and _state["fit_length"]:
                _state["note"] = "Fit Length spreads the targets over the whole curve: nothing to slide"
                return self._show(context)
            _state["typed"], _state["note"] = "", ""
            _state["drag"] = {"button": event.type, "start": mouse, "region": (region.x, region.y), "values": dict(_state["values"]),
                              "direction": px_direction(region, rv3d), "moved": False}
            if _state["mode"] == "TRANSLATE" and _state["drag"]["direction"] is None:
                _state["note"] = "the curve points at the viewer here: turn the view, or type the translation"
            return self._show(context)
        return {'PASS_THROUGH'}

    def _dragging(self, context, event, at):
        d = _state["drag"]
        if event.type == 'MOUSEMOVE':
            delta = np.array((event.mouse_x - d["region"][0], event.mouse_y - d["region"][1]), dtype=float) - d["start"]
            d["moved"] = d["moved"] or float(np.abs(delta).sum()) > 3
            if d["moved"]:
                _state["values"] = dragged(_state["mode"], d["button"], d["values"], delta, d["direction"])
                apply(context, write_options=False)
                return self._show(context)
        elif event.type == 'ESC' and event.value == 'PRESS':          # back to where the drag began
            _state["values"], _state["drag"] = d["values"], None
            apply(context)
            return self._show(context)
        elif event.type == d["button"] and event.value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply(context)
            return self._show(context)
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
        if event.type == 'TAB' and not event.shift:
            self._mode(context, MODES[(MODES.index(_state["mode"]) + 1) % 3])
            return True
        if event.type in KEYS and not event.shift:
            _state["typed"] += KEYS[event.type]
        elif event.type == 'BACK_SPACE' and _state["typed"]:
            _state["typed"] = _state["typed"][:-1]
        elif event.type == 'ESC' and _state["typed"]:
            _state["typed"] = ""
        elif event.type in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
            from .units import mm_per_unit
            text, _state["typed"], _state["note"] = _state["typed"], "", ""
            try:
                _state["values"] = typed_values(_state["mode"], float(text), 1.0 / mm_per_unit(context.scene))
                if _state["mode"] == "TRANSLATE" and _state["fit_length"]:
                    _state["note"] = "Fit Length spreads the targets over the whole curve: nothing to slide"
                apply(context)
            except ValueError as e:
                _state["note"] = str(e) if "scale" in str(e) else f"not a number: {text}"
        else:
            return False
        self._show(context)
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
    """Start the handles from a timer (after the Bend Rig returned)."""
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area.type == 'VIEW_3D' else None
            if region is None:
                continue
            with ctx.temp_override(window=win, area=area, region=region):
                try:
                    bpy.ops.surfcore.bend_rig_handles('INVOKE_DEFAULT')
                except RuntimeError as e:
                    print(f"surfcore: bend rig handles: {e}")
            return None
    return None


def start_later():
    bpy.app.timers.register(start, first_interval=0.05)


CLASSES = (SURFCORE_OT_bend_rig_handles,)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """A file was loaded: the modal is gone; the handles' state and drawing must go too."""
    _state.update(running=False, typed="", drag=None, points=None, targets=None, seen=None, frames=None)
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
