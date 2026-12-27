# SPDX-License-Identifier: GPL-3.0-or-later
"""Extend Free (user request 2026-12-06): drag a curve's end or a surface's edge to make it longer or shorter.

Press near the end of a curve or an edge of a surface and drag: along the extension direction (the curve's tangent
at that end, across the surface's edge) it gets longer, back it gets shorter; the change and the new length are shown
next to the cursor and in the status bar while dragging. Longer: the curve / surface is extended naturally (the
core's Extend, as Alias' Extend: the last span continued); shorter: it is cut where the length from that end is the
amount (curve: along the curve; surface: along its middle isoparm across that edge). While dragging, type a number
(mm, e.g. -15) for an exact change, Enter keeps it; Ctrl rounds to whole millimetres. Release keeps the result (one
undo step); Esc or right click during the drag puts it back. Esc, Enter or right click otherwise ends the tool.
Trimmed surfaces (v0.398.0): longer, the trim loops (and earlier trim stages, curves on surface) follow the new
parameters and where the trimmed face's boundary runs along the dragged edge it goes out with the edge; shorter, the
trimmed region is cut at the new edge.
"""
import bpy
import numpy as np
from . import viewmath as view3d_utils
from mathutils import Vector

PICK_PX = 30.0
_state = {"handle": None, "info": None}


def _sc():
    import sys
    return sys.modules[__package__].sc


# --------------------------------------------------------------------------- geometry

def _cdomain(crv):
    deg, knots = crv[0], crv[1]
    return float(knots[deg]), float(knots[len(knots) - deg - 1])


def _length_table(crv, n=400):
    """Parameters and cumulative arc length of a world curve (dense samples)."""
    sc = _sc()
    t0, t1 = _cdomain(crv)
    us = np.linspace(t0, t1, n + 1)
    P = np.array([sc.curve_eval(crv, float(u), 0)[0] for u in us], dtype=float)
    L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return us, L


def curve_length(crv):
    return float(_length_table(crv)[1][-1])


def curve_end_frame(crv, at_end):
    """(end point, outward unit tangent) of a world curve."""
    sc = _sc()
    t0, t1 = _cdomain(crv)
    d = sc.curve_eval(crv, t1 if at_end else t0, 1)
    p, tan = np.array(d[0], dtype=float), np.array(d[1], dtype=float)
    tan /= np.linalg.norm(tan) or 1.0
    return p, (tan if at_end else -tan)


def curve_change(crv, at_end, d):
    """The world curve made |d| longer (d > 0, extended) or shorter (d < 0, cut) at one end."""
    sc = _sc()
    if abs(d) < 1e-12:
        return crv
    if d > 0:
        return sc.curve_extend(crv, at_end, float(d))
    us, L = _length_table(crv)
    if -d >= L[-1] * 0.995:
        raise ValueError("that would leave nothing of the curve")
    keep = L[-1] + d                                  # length kept, from the other end
    s = keep if at_end else L[-1] - keep
    t0, t1 = _cdomain(crv)
    t = (float(np.interp(s, L, us)) - t0) / (t1 - t0)          # curve_split takes a fraction of the domain
    a, b = sc.curve_split(crv, t)
    return a if at_end else b


EDGE_DIR = {"U0": ("u", False), "U1": ("u", True), "V0": ("v", False), "V1": ("v", True)}


def _sdomain(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (float(ku[du]), float(ku[len(ku) - du - 1])), (float(kv[dv]), float(kv[len(kv) - dv - 1]))


def _across_table(S, edge, n=400):
    """Parameters across the edge (u for U0 / U1, v for V0 / V1) and the arc length of the middle isoparm."""
    sc = _sc()
    (u0, u1), (v0, v1) = _sdomain(S)
    d, _end = EDGE_DIR[edge]
    if d == "u":
        ts = np.linspace(u0, u1, n + 1)
        uvs = [(float(t), (v0 + v1) / 2) for t in ts]
    else:
        ts = np.linspace(v0, v1, n + 1)
        uvs = [((u0 + u1) / 2, float(t)) for t in ts]
    P = np.array(sc.surface_eval(S, uvs)[0], dtype=float)
    L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return ts, L


def surface_across_length(S, edge):
    return float(_across_table(S, edge)[1][-1])


def edge_points(S, edge, n=16):
    sc = _sc()
    (u0, u1), (v0, v1) = _sdomain(S)
    if edge in ("U0", "U1"):
        u = u0 if edge == "U0" else u1
        uvs = [(u, v0 + (v1 - v0) * i / n) for i in range(n + 1)]
    else:
        v = v0 if edge == "V0" else v1
        uvs = [(u0 + (u1 - u0) * i / n, v) for i in range(n + 1)]
    return np.array(sc.surface_eval(S, uvs)[0], dtype=float)


def surface_edge_frame(S, edge):
    """(middle of the edge, outward unit direction across it)."""
    ts, _L = _across_table(S, edge, n=40)
    sc = _sc()
    (u0, u1), (v0, v1) = _sdomain(S)
    d, at_end = EDGE_DIR[edge]
    t_end, t_in = (ts[-1], ts[-2]) if at_end else (ts[0], ts[1])
    mid = (v0 + v1) / 2 if d == "u" else (u0 + u1) / 2
    uv = [(t_end, mid), (t_in, mid)] if d == "u" else [(mid, t_end), (mid, t_in)]
    P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0], dtype=float)
    out = P[0] - P[1]
    return P[0], out / (np.linalg.norm(out) or 1.0)


def surface_change(S, edge, d):
    """The world surface made |d| longer (d > 0, extended) or shorter (d < 0, cut) across one edge."""
    sc = _sc()
    if abs(d) < 1e-12:
        return S
    if d > 0:
        from .pointedge import no_way_on
        if no_way_on(S, edge):
            raise ValueError("the surface " + no_way_on(S, edge))
        # the core's Extend takes one parameter step from the corners' speeds, exact only on even surfaces: the
        # requested length set again until the middle isoparm grows by d (v0.398.0; a curved test plate got
        # 22.08 mm for 20)
        L0 = surface_across_length(S, edge)
        d = float(d)
        lo, glo, hi, ghi = 0.0, 0.0, None, None
        ask, best = d, None
        for it in range(60):                        # the growth rises with the length asked: bracket, then secant
            X = sc.surface_extend(S, edge, ask)
            got = surface_across_length(X, edge) - L0
            if best is None or abs(got - d) < best[0]:
                best = (abs(got - d), X)
            if abs(got - d) <= 1e-9 * d:
                break
            if got < d:
                lo, glo = ask, got
            else:
                hi, ghi = ask, got
            if hi is None:
                ask = ask * min(max(d / got, 1.1), 4.0) if got > 0 else ask * 2.0
            else:
                ask = lo + (d - glo) * (hi - lo) / (ghi - glo) if ghi > glo else 0.5 * (lo + hi)
                if it % 3 == 2 or not lo < ask < hi:
                    ask = 0.5 * (lo + hi)
        return best[1]
    ts, L = _across_table(S, edge)
    if -d >= L[-1] * 0.995:
        raise ValueError("that would leave nothing of the surface")
    direction, at_end = EDGE_DIR[edge]
    keep = L[-1] + d
    s = keep if at_end else L[-1] - keep
    lo, hi = _sdomain(S)[0 if direction == "u" else 1]
    t = (float(np.interp(s, L, ts)) - lo) / (hi - lo)            # surface_split takes a fraction too
    a, b = sc.surface_split(S, direction, t)
    return a if at_end else b


# --------------------------------------------------------------------------- picking

def _view(context, view=None):
    """(region, region_3d): the given pair, else the context's."""
    return view if view is not None else (context.region, context.region_data)


def _to2d(view, p):
    v = view3d_utils.location_3d_to_region_2d(view[0], view[1], Vector(p))
    return None if v is None else np.array(v, dtype=float)


def find_target(context, mouse, view=None):
    """The curve end or surface edge nearest the mouse (screen distance within PICK_PX):
    ("CURVE", object, at_end) or ("SURFACE", object, edge), or None."""
    from . import is_surface
    from .curves import is_sc_curve
    from .curveedit import world
    from .surfedit import sworld
    view = _view(context, view)
    m = np.array(mouse, dtype=float)
    best, bd = None, PICK_PX
    for ob in context.visible_objects:
        try:
            if is_sc_curve(ob):
                crv = world(ob)
                for at_end in (False, True):
                    q = _to2d(view, curve_end_frame(crv, at_end)[0])
                    if q is not None and np.linalg.norm(q - m) < bd:
                        best, bd = ("CURVE", ob, at_end), float(np.linalg.norm(q - m))
        except (ValueError, RuntimeError, KeyError):
            continue
    if best is not None:                              # a curve end near the cursor wins
        return best
    for ob in context.visible_objects:
        if not is_surface(ob):
            continue
        try:
            S = sworld(ob)
            for edge in ("U0", "U1", "V0", "V1"):
                pts = [_to2d(view, p) for p in edge_points(S, edge)]
                pts = [p for p in pts if p is not None]
                for a, b in zip(pts[:-1], pts[1:]):
                    ab = b - a
                    t = 0.0 if not ab.any() else float(np.clip((m - a) @ ab / (ab @ ab), 0.0, 1.0))
                    dd = float(np.linalg.norm(a + ab * t - m))
                    if dd < bd:
                        best, bd = ("SURFACE", ob, edge), dd
        except (ValueError, RuntimeError, KeyError):
            continue
    return best


def drag_length(press, mouse, p3, dir3, context, view=None):
    """The signed length (scene units) of a drag from `press` to `mouse` along the 3D direction dir3 at p3."""
    view = _view(context, view)
    if view[1].is_perspective:
        return _drag_length_perspective(press, mouse, p3, dir3, view)
    a = _to2d(view, p3)
    ref = max(view[1].view_distance * 0.1, 1e-6)
    b = _to2d(view, np.asarray(p3) + np.asarray(dir3) * ref)
    if a is None or b is None:
        return 0.0
    sd = (b - a) / ref                               # pixels per scene unit along the direction
    k = float(sd @ sd)
    if k < 1e-6:                                     # seen end-on: up / down on the screen
        return (mouse[1] - press[1]) * ref / 100.0
    return float((np.asarray(mouse, dtype=float) - np.asarray(press, dtype=float)) @ sd / k)


def _drag_length_perspective(press, mouse, p3, dir3, view):
    """drag_length in a perspective view: a unit of length gets shorter on the screen the further away it is, so p3 moved
    by the result lies where the mouse went (as far as it moved along the line's direction on the screen)."""
    M = np.array(view[1].perspective_matrix, dtype=float)
    h, g = M @ np.append(np.asarray(p3, dtype=float), 1.0), M[:, :3] @ np.asarray(dir3, dtype=float)
    if h[3] <= 1e-9:                                 # behind the eye
        return 0.0
    half = 0.5 * np.array([view[0].width, view[0].height], dtype=float)
    sd = half * (g[:2] - h[:2] / h[3] * g[3]) / h[3]            # pixels per scene unit at p3
    k = float(np.linalg.norm(sd))
    if k < 1e-3:                                     # seen end-on: up / down on the screen
        return (mouse[1] - press[1]) * max(view[1].view_distance * 0.1, 1e-6) / 100.0
    m = float((np.asarray(mouse, dtype=float) - np.asarray(press, dtype=float)) @ sd) / k
    # at the length s the place is s k / (1 + s c) pixels away; near the line's vanishing point not more than 20 times as far
    return m / max(k - m * g[3] / h[3], 0.05 * k)


# --------------------------------------------------------------------------- drawing

def _draw():
    info = _state["info"]
    if not info:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    ctx = bpy.context
    if ctx.region_data is None:
        return
    if ctx.region != info["region"]:               # the view being dragged in only
        return
    view = (ctx.region, ctx.region_data)
    a, b = _to2d(view, info["from"]), _to2d(view, info["to"])
    if a is not None and b is not None:
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(2.0)
        shader.uniform_float("color", (1.0, 0.85, 0.2, 1.0) if info["d"] >= 0 else (1.0, 0.4, 0.3, 1.0))
        r = 5.0
        pts = [tuple(a), tuple(b), (a[0] - r, a[1]), (a[0] + r, a[1]), (a[0], a[1] - r), (a[0], a[1] + r)]
        batch_for_shader(shader, 'LINES', {"pos": pts}).draw(shader)
        gpu.state.line_width_set(1.0)
        gpu.state.blend_set('NONE')
    mx, my = info["mouse"]
    blf.size(0, 14)
    blf.color(0, 1.0, 1.0, 1.0, 1.0)
    blf.position(0, mx + 18, my + 14, 0)
    blf.draw(0, info["text"])


def label(d_mm, new_mm, old_mm, what, typed=""):
    s = f"{d_mm:+.4f} mm   {what} {new_mm:.4f} mm (was {old_mm:.4f})"
    return s + (f"   typed: {typed}" if typed else "")


# --------------------------------------------------------------------------- the tool

class SURFCORE_OT_extend_free(bpy.types.Operator):
    """Extend Free: drag a curve's end or a surface's edge to make it longer or shorter (the change is shown while
    dragging; type a number for an exact change); Esc, Enter or right click ends"""
    bl_idname = "surfcore.extend_free"
    bl_label = "Extend Free"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        if not any(a.type == 'VIEW_3D' for a in context.window.screen.areas):
            self.report({'INFO'}, "Extend Free: needs a 3D view")
            return {'CANCELLED'}
        self.drag = None
        if _state["handle"] is None:
            _state["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
        self._status(context)
        from .prompts import running
        running(self, self._stop)                    # another tool chosen: ends as with Esc
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _stop(self, context):
        if self.drag is not None:
            self._cancel_drag(context)
        self._finish(context)

    def _status(self, context, text=None):
        context.workspace.status_text_set(text or "Extend Free: press near a curve's end or a surface's edge and "
                                                  "drag (out: longer, back: shorter; type a number for an exact "
                                                  "change; Ctrl: whole mm). Esc / Enter / right click: done")

    def _finish(self, context):
        if _state["handle"] is not None:
            bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], 'WINDOW')
            _state["handle"] = None
        _state["info"] = None
        context.workspace.status_text_set(None)
        for a in context.window.screen.areas:
            a.tag_redraw()

    def _start(self, context, vm):
        from .curveedit import world
        from .surfedit import sworld
        from .units import mm_per_unit
        view, mouse = vm
        area = next(a for a in context.window.screen.areas if any(r == view[0] for r in a.regions))
        target = find_target(context, mouse, view)
        if target is None:
            return False
        kind, ob, where = target
        orig = world(ob) if kind == "CURVE" else sworld(ob)
        if kind == "CURVE":
            p, out = curve_end_frame(orig, where)
            old = curve_length(orig)
        else:
            p, out = surface_edge_frame(orig, where)
            old = surface_across_length(orig, where)
        self.drag = {"kind": kind, "ob": ob, "where": where, "orig": orig, "p": p, "dir": out, "old": old,
                     "press": mouse, "view": view, "area": area, "typed": "", "d": 0.0,
                     "mm": mm_per_unit(context.scene)}
        from .history import Built
        self.drag["built"] = Built()
        self.drag["built"].take([ob.name])
        if kind == "SURFACE":
            from .surfedit import trim_snapshot
            snap = trim_snapshot(ob)
            self.drag["snap"] = snap if (snap["trim"] or snap["cos"]) else None
        return True

    def _apply(self, context, d, mouse):
        from .curveedit import replace_curve
        from .surfedit import replace_surface, trim_restore, trims_after_edge_move
        g = self.drag
        try:
            if g["kind"] == "CURVE":
                new = curve_change(g["orig"], g["where"], d)
                replace_curve(g["ob"], new)
                newlen = curve_length(new)
                end = curve_end_frame(new, g["where"])[0]
                what = "length"
            else:
                new = surface_change(g["orig"], g["where"], d)
                if g.get("snap") is not None:       # trims in the new parameters, before the display is built
                    if abs(d) < 1e-12:
                        trim_restore(g["ob"], g["snap"])
                    else:
                        trims_after_edge_move(g["ob"], g["snap"], g["orig"], new, g["where"], d > 0, True)
                replace_surface(g["ob"], new)
                newlen = surface_across_length(new, g["where"])
                end = surface_edge_frame(new, g["where"])[0]
                what = f"across edge {g['where']}"
        except (ValueError, RuntimeError) as e:
            self._status(context, f"Extend Free: {e}")
            return
        g["d"] = d
        mm = g["mm"]
        text = label(d * mm, newlen * mm, g["old"] * mm, what, g["typed"])
        _state["info"] = {"from": g["p"], "to": end, "mouse": mouse, "text": text, "d": d, "region": g["view"][0]}
        self._status(context, f"Extend Free {g['ob'].name}: {text}")
        g["area"].tag_redraw()

    def _cancel_drag(self, context):
        from .curveedit import replace_curve
        from .surfedit import replace_surface, trim_restore
        g = self.drag
        if g.get("snap") is not None:
            trim_restore(g["ob"], g["snap"])
        (replace_curve if g["kind"] == "CURVE" else replace_surface)(g["ob"], g["orig"])
        g["built"].back()                            # what is built from it: with what was changed on that by hand
        self.drag = None
        _state["info"] = None
        self._status(context)
        g["area"].tag_redraw()

    def _keep(self, context):
        g = self.drag
        self.drag = None
        _state["info"] = None
        if abs(g["d"]) > 1e-12:
            bpy.ops.ed.undo_push(message="Extend Free")
            self.report({'INFO'}, f"Extend Free {g['ob'].name}: {g['d'] * g['mm']:+.4f} mm")
        self._status(context)
        g["area"].tag_redraw()

    def modal(self, context, event):
        from .prompts import stopped, view_under_mouse
        if stopped(self):                            # another tool was chosen
            return {'CANCELLED'}
        if self.drag is None:
            if event.type in {'ESC', 'RET', 'NUMPAD_ENTER', 'RIGHTMOUSE'} and event.value == 'PRESS':
                self._finish(context)
                return {'FINISHED'}
            if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and not event.alt:
                vm = view_under_mouse(context, event)   # not context.region: from the palette that is the sidebar
                if vm is not None and self._start(context, vm):
                    return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        g = self.drag
        region = g["view"][0]
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._cancel_drag(context)
            return {'RUNNING_MODAL'}
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._keep(context)
            return {'RUNNING_MODAL'}
        if event.value == 'PRESS' and (event.unicode and event.unicode in "0123456789.-" or event.type == 'BACK_SPACE'):
            g["typed"] = g["typed"][:-1] if event.type == 'BACK_SPACE' else g["typed"] + event.unicode
            try:
                d = float(g["typed"]) / g["mm"] if g["typed"] not in ("", "-", ".", "-.") else g["d"]
            except ValueError:
                d = g["d"]
            self._apply(context, d, mouse)
            return {'RUNNING_MODAL'}
        if event.type == 'MOUSEMOVE' and not g["typed"]:
            d = drag_length(g["press"], mouse, g["p"], g["dir"], context, g["view"])
            if event.ctrl:
                d = round(d * g["mm"]) / g["mm"]
            self._apply(context, d, mouse)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self._keep(context)
            return {'RUNNING_MODAL'}
        return {'RUNNING_MODAL'}

    def execute(self, context):
        self.report({'INFO'}, "Extend Free: drag a curve's end or a surface's edge in a 3D view")
        return {'CANCELLED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_extend_free)


def unregister():
    if _state["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], 'WINDOW')
        _state["handle"] = None
    bpy.utils.unregister_class(SURFCORE_OT_extend_free)
