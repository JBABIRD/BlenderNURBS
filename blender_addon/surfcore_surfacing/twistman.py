# SPDX-License-Identifier: GPL-3.0-or-later
"""Twist Rig handles in the view (Alias: the Twist Rig's twist handles along its axis; Add Twist Angle, Remove Twist
Angles).

After Twist Rig runs from the palette (or its options window), a ring stands on the axis at every twist handle (Alias: at 0,
0.1, 0.9 and 1 of its length, each with its own angle), with a spoke showing that place's twist angle and a label:

- click rings: they are picked (each click adds one, a click on empty space lets go of all);
- LMB drag a ring horizontally: the angle of the picked handles (0.5 degree per pixel), the targets follow live;
- MMB drag a ring along the axis: its position (not the two at the ends);
- type an angle (degrees) + Enter, or Tab, a position (0 .. 1) + Enter for the picked handles;
- Shift+click on the axis: a new twist handle there, at the angle the twist has there (Alias: Add Twist Angle);
- Delete / X: removes the picked handles between the ends (Alias: Remove Twist Angles);
- Esc, Enter, or starting another tool ends the handles (the twist stays; undo goes back before the Twist Rig).

Each change twists the targets again from their points before the Twist Rig and writes Start Angle, End Angle and
Twist Handles into the operator's options, so the options window and a redo give the same result.
"""
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from .system import command

PICK_PX = 14.0
DEG_PER_PX = 0.5
RING_RGBA = (0.2, 0.85, 1.0, 1.0)
SEL_RGBA = (1.0, 1.0, 1.0, 1.0)
AXIS_RGBA = (0.2, 0.85, 1.0, 0.6)

_state = {"targets": None, "orig": None, "axis": None, "lo": None, "hi": None, "crv": None, "frames": None,
          "handles": [], "bases": None, "fit": None, "sel": set(), "typed": "", "place": False, "drag": None, "handlers": [],
          "running": False, "note": "", "radius": 1.0}


def setup(targets, orig, axis, lo, hi, crv, a0, a1, inner, bases=None, fit=None):
    """Remember a Twist Rig run: target names, their world points before it, the axis (X / Y / Z with the bounding
    box, or the world axis curve), the angles at the ends (radians) and the inner handles [(position, radians)] or None;
    bases, fit: the targets' tuples before it and the minimums of rigs.twist_fit (None: only the CVs move)."""
    from .rigs import _curve_frames, all_handles
    _state.update(targets=list(targets), orig=[np.array(p, dtype=float) for p in orig], axis=axis, bases=bases, fit=fit,
                  lo=np.array(lo, dtype=float), hi=np.array(hi, dtype=float), crv=crv,
                  frames=_curve_frames(crv, 4000) if crv is not None else None,
                  handles=[(float(t), float(a)) for t, a in all_handles(a0, a1, inner)], sel=set(),
                  typed="", place=False, drag=None, note="")
    P = np.vstack(_state["orig"])
    if crv is None:
        k = "XYZ".index(axis)
        c = (_state["lo"] + _state["hi"]) / 2
        r = np.delete(P - c, k, axis=1)
        _state["radius"] = max(float(np.linalg.norm(r, axis=1).max()) * 0.6, 1e-6)
    else:
        _state["radius"] = max(float(np.linalg.norm(P - P.mean(0), axis=1).max()) * 0.25, 1e-6)
    _state["seen"] = _fingerprint()                 # the targets as the Twist Rig left them


# --------------------------------------------------------------------------- geometry of the handles

def stations():
    """[(label, position 0..1, angle)] of every handle."""
    n = len(_state["handles"]) - 1
    return [("Start" if i == 0 else "End" if i == n else f"{t:.3g}", t, a) for i, (t, a) in enumerate(_state["handles"])]


def frame_at(t):
    """(point on the axis, unit axis direction, unit reference direction across it) at position t."""
    if _state["crv"] is None:
        k = "XYZ".index(_state["axis"])
        i = [1, 2, 0][k]
        lo, hi = _state["lo"], _state["hi"]
        p = (lo + hi) / 2
        p[k] = lo[k] + (hi[k] - lo[k]) * t
        d, e = np.zeros(3), np.zeros(3)
        d[k], e[i] = 1.0, 1.0
        return p, d, e
    L, C, T = _state["frames"]
    s = t * L[-1]
    q = int(np.clip(np.searchsorted(L, s) - 1, 0, len(L) - 2))
    f = (s - L[q]) / max(L[q + 1] - L[q], 1e-300)
    p = C[q] + (C[q + 1] - C[q]) * f
    d = T[q] + (T[q + 1] - T[q]) * f
    d /= np.linalg.norm(d)
    a = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e = a - d * (a @ d)
    return p, d, e / np.linalg.norm(e)


def spoke(t, ang):
    """The end of the spoke of the ring at t turned by ang about the axis."""
    p, d, e = frame_at(t)
    r = e * math.cos(ang) + np.cross(d, e) * math.sin(ang)
    return p + r * _state["radius"]


def ring(t, n=48):
    p, d, e = frame_at(t)
    f = np.cross(d, e)
    return [p + (e * math.cos(a) + f * math.sin(a)) * _state["radius"] for a in np.linspace(0, 2 * math.pi, n)]


def _region_px(region, rv3d, p):
    from .viewmath import location_3d_to_region_2d
    from mathutils import Vector
    q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
    return None if q is None else np.array((q.x, q.y))


def hit(region, rv3d, mouse):
    """Index into stations() of the ring under the mouse (its centre, spoke end or rim), or None."""
    m = np.asarray(mouse, dtype=float)
    best, bd = None, PICK_PX
    for i, (_lab, t, a) in enumerate(stations()):
        pts = [frame_at(t)[0], spoke(t, a)] + ring(t, 16)
        for p in pts:
            q = _region_px(region, rv3d, p)
            if q is not None and float(np.linalg.norm(q - m)) < bd:
                best, bd = i, float(np.linalg.norm(q - m))
    return best


def axis_position(region, rv3d, mouse):
    """The position 0..1 on the axis nearest the mouse on screen, and its distance in pixels."""
    m = np.asarray(mouse, dtype=float)
    ts = np.linspace(0.0, 1.0, 201)
    best = (None, 1e30)
    for t in ts:
        q = _region_px(region, rv3d, frame_at(float(t))[0])
        if q is not None:
            d = float(np.linalg.norm(q - m))
            if d < best[1]:
                best = (float(t), d)
    return best


# --------------------------------------------------------------------------- applying a change

def twist_fn(X):
    """Points X twisted with the current handles."""
    from .rigs import twist_about_curve, twist_points
    if _state["crv"] is not None:
        return twist_about_curve(X, _state["crv"], _state["handles"], _state["frames"])
    return twist_points(X, _state["axis"], _state["lo"], _state["hi"], _state["handles"])


def twisted(i):
    """Target i's points twisted with the current angles and handles."""
    return twist_fn(_state["orig"][i])


def handles_text():
    """Twist Rig's option for the inner handles ('' for Alias' two)."""
    from . import rigs
    H = _state["handles"]
    return "" if H == rigs.all_handles(H[0][1], H[-1][1]) else rigs.handles_text(H[1:-1])


def _fingerprint():
    """The targets' points as they are now (to see an undo or another edit of them)."""
    from .rigs import _world_points
    out = []
    for n in _state["targets"] or []:
        ob = bpy.data.objects.get(n)
        out.append(None if ob is None else _world_points(ob).copy())
    return out


def _same(a, b):
    if a is None or b is None or len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x is None or y is None or x.shape != y.shape or float(np.abs(x - y).max(initial=0.0)) > 1e-9:
            return False
    return True


def apply(context, write_options=True):
    """Twist the targets again with the current angles; write the operator's options."""
    from .rigs import move_targets, refined, twist_fit
    obs = [bpy.data.objects.get(n) for n in _state["targets"]]
    keep = [i for i, o in enumerate(obs) if o is not None]
    fit = twist_fit(_state["fit"], _state["handles"])
    if fit is None:                          # the CVs only: from their points before the Twist Rig
        for i in keep:
            from .rigs import _write
            _write(obs[i], twisted(i))
    else:                                    # refitted from the refined targets before the Twist Rig
        move_targets([obs[i] for i in keep], twist_fn, refined([_state["bases"][i] for i in keep], fit))
    context.view_layer.update()              # (a target built from another one follows it now, not after the next line)
    _state["seen"] = _fingerprint()
    if write_options:
        from . import rigrecord
        rigrecord.update(_state["targets"], start_angle=_state["handles"][0][1], end_angle=_state["handles"][-1][1], handles=handles_text())
        ops = context.window_manager.operators
        if ops and ops[-1].bl_idname == "SURFCORE_OT_twist_rig":
            p = ops[-1].properties
            p.start_angle, p.end_angle, p.handles = _state["handles"][0][1], _state["handles"][-1][1], handles_text()
            from .floatopts import accept_values
            accept_values(context.window_manager)        # written by code: no redo


def set_angle(i, ang):
    """Handle i to angle ang (radians)."""
    _state["handles"][i] = (_state["handles"][i][0], ang)


def slide(i, t):
    """Handle i to position t, kept in order between its neighbours; the two at the ends stay. True if it moved."""
    H = _state["handles"]
    if not 0 < i < len(H) - 1:
        return False
    H[i] = (float(np.clip(t, H[i - 1][0] + 1e-3, H[i + 1][0] - 1e-3)), H[i][1])
    return True


def add_handle(t):
    """A twist handle at t with the angle the twist has there (the twist between it and its neighbours is now its own);
    its index."""
    from .rigs import angle_profile
    H = _state["handles"]
    t = float(np.clip(t, 0.001, 0.999))
    h = (t, float(angle_profile(t, H)))
    _state["handles"] = sorted(H + [h], key=lambda q: q[0])
    return _state["handles"].index(h)


def remove_handle(i):
    """Remove handle i if it is not at an end; True if removed."""
    if 0 < i < len(_state["handles"]) - 1:
        del _state["handles"][i]
        return True
    return False


# --------------------------------------------------------------------------- drawing

def _draw_view():
    if not _state["running"] or _state["orig"] is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))
    axis = [tuple(map(float, frame_at(float(t))[0])) for t in np.linspace(0, 1, 41)]
    sh.uniform_float("lineWidth", 1.0)
    sh.uniform_float("color", AXIS_RGBA)
    batch_for_shader(sh, 'LINE_STRIP', {"pos": axis}).draw(sh)
    for i, (_lab, t, a) in enumerate(stations()):
        sel = i in _state["sel"]
        sh.uniform_float("lineWidth", 3.0 if sel else 2.0)
        sh.uniform_float("color", SEL_RGBA if sel else RING_RGBA)
        batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in ring(t)]}).draw(sh)
        batch_for_shader(sh, 'LINES', {"pos": [tuple(map(float, frame_at(t)[0])), tuple(map(float, spoke(t, a)))]}).draw(sh)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    if not _state["running"] or _state["orig"] is None:
        return
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    font = 0
    blf.size(font, 13)
    for i, (lab, t, a) in enumerate(stations()):
        q = _region_px(region, rv3d, spoke(t, a))
        if q is None:
            continue
        sel = i in _state["sel"]
        txt = f"{lab}: {math.degrees(a):.4g}"
        if sel and _state["typed"]:
            txt = f"{lab}{' at' if _state['place'] else ':'} {_state['typed']}_"
        blf.color(font, *(SEL_RGBA if sel else RING_RGBA))
        blf.position(font, q[0] + 8, q[1] + 6, 0)
        blf.draw(font, txt)


def _tag_redraw(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- the modal operator

STATUS = ("Twist Rig: click rings to pick them; drag one sideways or type degrees + Enter: their angle; middle button or Tab, "
          "0 .. 1 + Enter: their position; Shift+click the axis: add one; Delete: remove; Esc: done")


class SURFCORE_OT_twist_rig_handles(bpy.types.Operator):
    """Twist Rig handles (Alias): drag or type the twist angle at the start, the end and each twist handle"""
    bl_idname = "surfcore.twist_rig_handles"
    bl_label = "Twist Rig Handles"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps the Twist Rig

    def invoke(self, context, event):
        from . import prompts
        if _state["orig"] is None:
            return {'CANCELLED'}
        if _state["running"]:                # already running (a redo): it shows the new state
            _tag_redraw(context)
            return {'FINISHED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)        # another tool chosen: they go at once (not after its prompt is up)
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
        extra = f"   typing {'position' if _state['place'] else 'angle'}: {_state['typed']}" if _state["typed"] or _state["place"] else ""
        note = f"   ({_state['note']})" if _state["note"] else ""
        set_status(context, STATUS + extra + note)

    def _end(self, context):
        end(context)

    def _alive(self, context, event=None):
        from . import prompts
        if any(bpy.data.objects.get(n) is None for n in _state["targets"] or []):
            return False
        if getattr(self, "_sid", None) != prompts._session["id"]:
            return False
        if event is not None and event.value in {'PRESS', 'RELEASE'} and _state.get("seen") is not None \
                and not _same(_state["seen"], _fingerprint()):
            return False                         # undone or edited elsewhere: these handles no longer apply
        return True

    def modal(self, context, event):
        from .prompts import _viewport_at
        if not _state["running"]:
            return {'CANCELLED'}
        if not self._alive(context, event):
            self._end(context)
            return {'CANCELLED', 'PASS_THROUGH'}        # (the click goes on to what it was meant for)
        if command(event) and event.type == 'Z' and event.value == 'PRESS':     # undo / redo: the handles end with it
            self._end(context)
            return {'PASS_THROUGH'}
        at = _viewport_at(context, event)
        if _state["drag"] is not None:
            return self._dragging(context, event, at)
        if event.value == 'PRESS' and event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and not _state["typed"] and not _state["place"]:
            self._end(context)
            return {'FINISHED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            _state["typed"], _state["place"] = "", False
            self._status(context)
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        if _state["sel"] and event.value == 'PRESS' and self._typing(context, event):
            return {'RUNNING_MODAL'}
        if at is None or event.alt or event.ctrl:
            return {'PASS_THROUGH'}
        _win, area, region = at
        rv3d = region.data
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            i = hit(region, rv3d, mouse)
            if event.shift:
                t, d = axis_position(region, rv3d, mouse)
                if t is not None and d < 3 * PICK_PX:
                    if 0.001 < t < 0.999:
                        _state["sel"] = {add_handle(t)}
                        _state["typed"] = ""
                        apply(context)
                        self._status(context)
                        _tag_redraw(context)
                        return {'RUNNING_MODAL'}
            if i is None:
                if _state["sel"]:
                    _state["sel"], _state["typed"], _state["place"] = set(), "", False
                    _tag_redraw(context)
                return {'PASS_THROUGH'}
            _state["sel"].add(i)
            _state["typed"], _state["place"] = "", False
            _state["drag"] = {"i": i, "start": mouse, "a": {j: stations()[j][2] for j in _state["sel"]}, "moved": False, "pane": region,
                              "button": 'LEFTMOUSE'}
            self._status(context)
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'MIDDLEMOUSE' and event.value == 'PRESS' and not event.shift:
            i = hit(region, rv3d, mouse)
            if i is None:
                return {'PASS_THROUGH'}
            _state["sel"] = {i}
            _state["typed"], _state["place"] = "", False
            _state["drag"] = {"i": i, "start": mouse, "a": {}, "moved": False, "button": 'MIDDLEMOUSE', "pane": region}
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def _dragging(self, context, event, at):
        from .prompts import drag_pane
        d = _state["drag"]
        if event.type == 'MOUSEMOVE' and at is not None:
            region = drag_pane(d, at[2])
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            dx = mouse[0] - d["start"][0]
            if abs(dx) + abs(mouse[1] - d["start"][1]) > 3:
                d["moved"] = True
            if d["moved"]:
                for j, a in d["a"].items():
                    set_angle(j, a + math.radians(DEG_PER_PX * dx))
                if d["button"] == 'MIDDLEMOUSE':
                    t, _far = axis_position(region, region.data, mouse)
                    if t is None or not slide(d["i"], t):
                        _state["note"] = "the handles at the ends stay there"
                apply(context, write_options=False)
                _tag_redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == d["button"] and event.value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply(context)
            self._status(context)
            _tag_redraw(context)
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
        keys = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6",
                'SEVEN': "7", 'EIGHT': "8", 'NINE': "9", 'PERIOD': ".", 'MINUS': "-",
                'NUMPAD_0': "0", 'NUMPAD_1': "1", 'NUMPAD_2': "2", 'NUMPAD_3': "3", 'NUMPAD_4': "4",
                'NUMPAD_5': "5", 'NUMPAD_6': "6", 'NUMPAD_7': "7", 'NUMPAD_8': "8", 'NUMPAD_9': "9",
                'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-"}
        if event.ctrl or event.alt:
            return False
        if event.type in {'DEL', 'X'} and not _state["typed"]:
            gone = [i for i in sorted(_state["sel"], reverse=True) if remove_handle(i)]
            _state["note"] = "" if gone else "the handles at the ends stay"
            if gone:
                _state["sel"] = set()
                apply(context)
        elif event.type == 'TAB' and not event.shift:
            _state["place"], _state["typed"] = not _state["place"], ""
        elif event.type in keys:
            _state["typed"] += keys[event.type]
        elif event.type == 'BACK_SPACE' and _state["typed"]:
            _state["typed"] = _state["typed"][:-1]
        elif event.type in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
            text, _state["typed"] = _state["typed"], ""
            try:
                x = float(text)
            except ValueError:
                _state["note"] = f"not a number: {text}"
            else:
                for i in sorted(_state["sel"]):
                    if _state["place"]:
                        slide(i, x)
                    else:
                        set_angle(i, math.radians(x))
                _state["note"], _state["place"] = "", False
                apply(context)
        else:
            return False
        self._status(context)
        _tag_redraw(context)
        return True


def end(context):
    from .prompts import set_status
    _state.update(running=False, sel=set(), place=False, typed="", drag=None)
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []
    try:
        set_status(context, None)
        _tag_redraw(context)
    except (AttributeError, ReferenceError):
        pass


def start():
    """Start the handles from a timer (after the Twist Rig returned)."""
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region is None:
                continue
            with ctx.temp_override(window=win, area=area, region=region):
                try:
                    bpy.ops.surfcore.twist_rig_handles('INVOKE_DEFAULT')
                except RuntimeError as e:
                    print(f"surfcore: twist rig handles: {e}")
            return None
    return None


def start_later():
    bpy.app.timers.register(start, first_interval=0.05)


CLASSES = (SURFCORE_OT_twist_rig_handles,)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """A file was loaded: the modal is gone; the handles' state and drawing must go too."""
    _state.update(running=False, sel=set(), place=False, typed="", drag=None, orig=None, targets=None, seen=None)
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    if _on_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    _state["running"] = False
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
