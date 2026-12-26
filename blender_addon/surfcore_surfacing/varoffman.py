# SPDX-License-Identifier: GPL-3.0-or-later
"""Corner manipulators of Variable Surface Offset (Alias: the Variable Surface Offset Control's corner manipulators).

After a Variable Surface Offset is built (or when its tool runs again with one picked), an arrow stands at each
corner of the original surface, along the offset direction, as long as that corner's distance, with its value:

- LMB drag an arrow's tip or line: the distance there (the point on the arrow's line nearest the mouse ray);
- click an arrow and type a distance (mm) + Enter;
- Esc, or starting another tool, ends the manipulators.

Each change rewrites the offset's history spec (corners) and rebuilds it, and writes the corners into the Variable
Surface Offset operator's options (Corner 1 .. 4), so the options window and a redo keep them.
"""

import json

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

PICK_PX = 12.0
ARROW_RGBA = (1.0, 0.85, 0.1, 1.0)
SEL_RGBA = (1.0, 1.0, 1.0, 1.0)
# spec "corners" order (surftools.surface_offset_fit): u0v0, u1v0, u0v1, u1v1; Alias' Corner 1 .. 4: U0V0, U1V0,
# U1V1, U0V1
CORNER_OF_SPEC = (1, 2, 4, 3)
PROP_OF_SPEC = ("d00", "d10", "d01", "d11")

_state = {"offset": None, "base": None, "dirs": None, "corners": None, "sel": None, "typed": "", "drag": None,
          "handlers": [], "running": False, "note": ""}


def is_variable_offset(ob):
    from .surftools import BUILD_KEY
    if ob is None or BUILD_KEY not in ob:
        return False
    try:
        return json.loads(ob[BUILD_KEY]).get("tool") == "VAROFFSET"
    except ValueError:
        return False


def _per_mm(context):
    return 0.001 / (context.scene.unit_settings.scale_length or 1.0)


def corner_frames(S):
    """(point, unit offset direction) at the corners u0v0, u1v0, u0v1, u1v1 of the (world) surface S, the direction
    as the offset takes it (the surface normal)."""
    from . import sc
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    u0, u1, v0, v1 = ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]
    uv = [(u0, v0), (u1, v0), (u0, v1), (u1, v1)]
    pts, nrm = sc.surface_eval(S, [(float(u), float(v)) for u, v in uv])
    pts, nrm = np.asarray(pts, dtype=np.float64), np.asarray(nrm, dtype=np.float64)
    nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-300)
    return pts, nrm


def load(name):
    """Take the variable offset `name` as the one the manipulators edit."""
    from . import surface_tuple
    from .surftools import BUILD_KEY
    ob = bpy.data.objects.get(name)
    if not is_variable_offset(ob):
        return False
    spec = json.loads(ob[BUILD_KEY])
    base = bpy.data.objects.get((spec.get("surfaces") or [""])[0])
    if base is None:
        return False
    pts, nrm = corner_frames(surface_tuple(base, world=True))
    _state.update(offset=name, base=base.name, dirs=(pts, nrm), corners=[float(c) for c in spec["corners"]],
                  sel=None, typed="", drag=None, note="")
    return True


def _arrows():
    pts, nrm = _state["dirs"]
    return [(pts[i], pts[i] + nrm[i] * _state["corners"][i]) for i in range(4)]


def _region_px(region, rv3d, p):
    from .viewmath import location_3d_to_region_2d
    from mathutils import Vector
    q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
    return None if q is None else np.array((q.x, q.y))


def hit(region, rv3d, mouse):
    """Index (spec order) of the arrow under the mouse, or None."""
    m = np.asarray(mouse, dtype=float)
    best, bd = None, PICK_PX
    for i, (a, b) in enumerate(_arrows()):
        pa, pb = _region_px(region, rv3d, a), _region_px(region, rv3d, b)
        if pa is None or pb is None:
            continue
        ab = pb - pa
        t = float(np.clip((m - pa) @ ab / max(ab @ ab, 1e-12), 0.0, 1.0))
        d = float(np.linalg.norm(pa + t * ab - m))
        if d < bd:
            best, bd = i, d
    return best


def distance_at(region, rv3d, mouse, i):
    """The distance along arrow i's line nearest to the mouse ray."""
    from . import viewmath as view3d_utils
    o = np.array(view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse), dtype=float)
    r = np.array(view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse), dtype=float)
    pts, nrm = _state["dirs"]
    p, n = pts[i], nrm[i]
    # closest points of the lines p + s n and o + t r
    a, b, c = n @ n, n @ r, r @ r
    w = p - o
    den = a * c - b * b
    if abs(den) < 1e-12:                       # looking along the arrow: no change
        return _state["corners"][i]
    return float((b * (r @ w) - c * (n @ w)) / den)


# --------------------------------------------------------------------------- drawing

def _draw_view():
    if not _state["running"] or _state["dirs"] is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))
    for i, (a, b) in enumerate(_arrows()):
        sh.uniform_float("lineWidth", 3.0 if _state["sel"] == i else 2.0)
        sh.uniform_float("color", SEL_RGBA if _state["sel"] == i else ARROW_RGBA)
        batch_for_shader(sh, 'LINES', {"pos": [tuple(map(float, a)), tuple(map(float, b))]}).draw(sh)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    if not _state["running"] or _state["dirs"] is None:
        return
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    per_mm = _per_mm(ctx)
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    font = 0
    blf.size(font, 13)
    for i, (a, b) in enumerate(_arrows()):
        pa, pb = _region_px(region, rv3d, a), _region_px(region, rv3d, b)
        if pa is None or pb is None:
            continue
        rgba = SEL_RGBA if _state["sel"] == i else ARROW_RGBA
        d = pb - pa
        ln = float(np.linalg.norm(d))
        if ln > 1e-6:                          # the arrowhead
            d, s = d / ln, np.array((-d[1], d[0])) / ln
            tri = [tuple(pb), tuple(pb - 12 * d + 5 * s), tuple(pb - 12 * d - 5 * s)]
            sh.uniform_float("color", rgba)
            batch_for_shader(sh, 'TRIS', {"pos": tri}).draw(sh)
        txt = f"Corner {CORNER_OF_SPEC[i]}: {_state['corners'][i] / per_mm:.4g}"
        if _state["sel"] == i and _state["typed"]:
            txt = f"Corner {CORNER_OF_SPEC[i]}: {_state['typed']}_"
        blf.color(font, *rgba)
        blf.position(font, pb[0] + 8, pb[1] + 6, 0)
        blf.draw(font, txt)


def _tag_redraw(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- applying a change

def _write_operator_options(context, corners):
    ops = context.window_manager.operators
    if not ops or ops[-1].bl_idname != "SURFCORE_OT_variable_offset":
        return
    p = ops[-1].properties
    for name, d in zip(PROP_OF_SPEC, corners):
        setattr(p, name, d)
    from .floatopts import accept_values
    accept_values(context.window_manager)     # written by code: no redo


def apply_corners(context, corners):
    """Rebuild the offset with these corner distances. False (the old ones kept) when it fails."""
    from .surftools import BUILD_KEY, make_or_update
    ob = bpy.data.objects.get(_state["offset"] or "")
    if ob is None:
        return False
    spec = json.loads(ob[BUILD_KEY])
    old = [float(c) for c in spec["corners"]]
    spec["corners"] = [float(c) for c in corners]
    try:
        make_or_update(ob, spec, ob.name, ob.users_collection)
    except ValueError as e:
        _state["note"] = f"not changed: {e}"
        _state["corners"] = old
        return False
    _state["corners"] = list(spec["corners"])
    _state["note"] = ""
    _write_operator_options(context, spec["corners"])
    return True


# --------------------------------------------------------------------------- the modal operator

STATUS = ("Variable Surface Offset: drag a corner arrow for its distance, or click it and type a distance (mm) + Enter; "
          "Esc: done")


class SURFCORE_OT_variable_offset_corners(bpy.types.Operator):
    """Corner manipulators of a Variable Surface Offset (Alias): drag or type each corner's distance"""
    bl_idname = "surfcore.variable_offset_corners"
    bl_label = "Variable Offset Corners"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps the offset tool
    offset: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        if _state["running"]:
            return {'CANCELLED'} if not load(self.offset) else {'FINISHED'}
        try:
            ok = load(self.offset)
        except (ValueError, RuntimeError) as e:
            self.report({'WARNING'}, f"Variable Surface Offset: {e}")
            return {'CANCELLED'}
        if not ok:
            return {'CANCELLED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)        # another tool chosen: they go at once (not after its prompt is up)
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
        extra = f"   typing: {_state['typed']}" if _state["typed"] else ""
        note = f"   ({_state['note']})" if _state["note"] else ""
        set_status(context, STATUS + extra + note)

    def _end(self, context):
        from .prompts import set_status
        _state.update(running=False, sel=None, typed="", drag=None)
        for h in _state["handlers"]:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
            except ValueError:
                pass
        _state["handlers"] = []
        set_status(context, None)
        _tag_redraw(context)

    def _alive(self, context):
        from . import prompts
        ob = bpy.data.objects.get(_state["offset"] or "")
        if ob is None or not is_variable_offset(ob) or bpy.data.objects.get(_state["base"] or "") is None:
            return False
        if getattr(self, "_sid", None) != prompts._session["id"]:    # another tool was started
            return False
        sel = {o.name for o in context.selected_objects}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and o.parent}
        return ob.name in sel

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
                self._status(context)
                _tag_redraw(context)
                return {'RUNNING_MODAL'}
            self._end(context)
            return {'FINISHED'}
        if _state["sel"] is not None and event.value == 'PRESS' and self._typing(context, event):
            return {'RUNNING_MODAL'}
        if at is None or event.alt or event.ctrl:
            return {'PASS_THROUGH'}
        _win, area, region = at
        rv3d = region.data
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            i = hit(region, rv3d, mouse)
            if i is None:
                if _state["sel"] is not None:
                    _state["sel"], _state["typed"] = None, ""
                    _tag_redraw(context)
                return {'PASS_THROUGH'}
            _state["sel"], _state["typed"] = i, ""
            _state["drag"] = {"i": i, "start": mouse, "moved": False, "pane": region}
            self._status(context)
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def _dragging(self, context, event, at):
        from .prompts import drag_pane
        d = _state["drag"]
        i = d["i"]
        if event.type == 'MOUSEMOVE' and at is not None:
            region = drag_pane(d, at[2])
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            if abs(mouse[0] - d["start"][0]) + abs(mouse[1] - d["start"][1]) > 3:
                d["moved"] = True
            if d["moved"]:
                corners = list(_state["corners"])
                corners[i] = distance_at(region, region.data, mouse, i)
                _state["corners"] = corners
                _tag_redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            _state["drag"] = None
            if d["moved"]:
                apply_corners(context, _state["corners"])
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
        if event.type in keys:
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
                corners = list(_state["corners"])
                corners[_state["sel"]] = x * _per_mm(context)
                apply_corners(context, corners)
        else:
            return False
        self._status(context)
        _tag_redraw(context)
        return True


def start(name):
    """Start the manipulators on offset `name` from a timer (after the operator returned)."""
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
                    bpy.ops.surfcore.variable_offset_corners('INVOKE_DEFAULT', offset=name)
                except RuntimeError as e:
                    print(f"surfcore: variable offset manipulators: {e}")
            return None
    return None


def start_later(name):
    bpy.app.timers.register(lambda: start(name), first_interval=0.05)


CLASSES = (SURFCORE_OT_variable_offset_corners,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    _state["running"] = False
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
