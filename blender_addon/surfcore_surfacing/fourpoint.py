# SPDX-License-Identifier: GPL-3.0-or-later
"""4 Point Surface (not an Alias tool; asked for by the user): click four corner points with the
left mouse button, the surface between them follows (one span each way, degree 3 by default, the CVs
spread evenly over the bilinear patch through the four corners, so a flat or twisted quad).

Clicks snap like the curve tools (Alias): Ctrl to points (CVs, curve ends), Ctrl+Alt to curves and
surface edges, Alt to the grid; otherwise onto the construction plane. Backspace removes the last
point, Esc cancels. The degrees and spans can be changed afterwards in the options window.
"""

import json

import bpy
import gpu
import numpy as np
from bpy.props import IntProperty, StringProperty
from gpu_extras.batch import batch_for_shader

_state = {"points": [], "hover": None, "handle": None}


def _draw():
    pts = list(_state["points"])
    if _state["hover"] is not None and len(pts) < 4:
        pts.append(_state["hover"])
    if not pts:
        return
    gpu.state.depth_test_set('NONE')
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    if len(pts) >= 2:
        ring = pts + ([pts[0]] if len(pts) >= 3 else [])
        coords = []
        for a, b in zip(ring, ring[1:]):
            coords += [a, b]
        if len(pts) == 4:                       # a few lines across, to show the patch
            P = np.array(pts, dtype=np.float64)
            for t in (1 / 3, 2 / 3):
                coords += [tuple(P[0] + (P[1] - P[0]) * t), tuple(P[3] + (P[2] - P[3]) * t),
                           tuple(P[0] + (P[3] - P[0]) * t), tuple(P[1] + (P[2] - P[1]) * t)]
        batch = batch_for_shader(shader, 'LINES', {"pos": coords})
        shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        shader.uniform_float("lineWidth", 2.0)
        shader.uniform_float("color", (1.0, 0.85, 0.1, 1.0))
        batch.draw(shader)
    pshader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.point_size_set(9.0)
    batch = batch_for_shader(pshader, 'POINTS', {"pos": list(_state["points"])})
    pshader.uniform_float("color", (1.0, 1.0, 1.0, 1.0))
    batch.draw(pshader)
    gpu.state.point_size_set(1.0)


def _overlay(on):
    if on and _state["handle"] is None:
        _state["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')
    if not on and _state["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], 'WINDOW')
        _state["handle"] = None
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _view3d_window_at(context, event):
    """(area, region) when the mouse is over a 3D viewport's drawing region (not the sidebar or a header)."""
    x, y = event.mouse_x, event.mouse_y
    for area in context.window.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        if not (area.x <= x < area.x + area.width and area.y <= y < area.y + area.height):
            continue
        for r in area.regions:
            if r.type != 'WINDOW' and r.width > 1 and r.height > 1 and \
                    r.x <= x < r.x + r.width and r.y <= y < r.y + r.height:
                return None                      # sidebar, toolbar, header: not a click in the view
        for r in area.regions:
            if r.type == 'WINDOW' and r.x <= x < r.x + r.width and r.y <= y < r.y + r.height:
                return area, r
    return None


def greville(knots, p):
    return [sum(knots[i + 1:i + p + 1]) / p for i in range(len(knots) - p - 1)]


def uniform_knots(p, spans):
    return [0.0] * (p + 1) + [k / spans for k in range(1, spans)] + [1.0] * (p + 1)


def four_point_surface(P, du=3, dv=3, su=1, sv=1):
    """Surface tuple through the corners P[0] (u0 v0), P[1] (u1 v0), P[2] (u1 v1), P[3] (u0 v1):
    the bilinear patch, CVs at the Greville points (exact for any degree and spans)."""
    P = np.asarray(P, dtype=np.float64)
    ku, kv = uniform_knots(du, su), uniform_knots(dv, sv)
    gu, gv = greville(ku, du), greville(kv, dv)
    pts = []
    for s in gu:
        for t in gv:
            q = P[0] * (1 - s) * (1 - t) + P[1] * s * (1 - t) + P[2] * s * t + P[3] * (1 - s) * t
            pts.append(tuple(map(float, q)))
    return (du, dv, ku, kv, len(gu), len(gv), pts, None)


class SURFCORE_OT_four_point_surface(bpy.types.Operator):
    """4 Point Surface: click four corner points (LMB); the surface between them is built
    (one span each way). Ctrl snaps to points, Ctrl+Alt to curves, Alt to the grid"""
    bl_idname = "surfcore.four_point_surface"
    bl_label = "4 Point Surface"
    bl_options = {'REGISTER', 'UNDO'}

    u_degree: IntProperty(name="U Degree", default=3, min=1, max=7)
    v_degree: IntProperty(name="V Degree", default=3, min=1, max=7)
    u_spans: IntProperty(name="U Spans", default=1, min=1, max=32)
    v_spans: IntProperty(name="V Spans", default=1, min=1, max=32)
    points: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def _status(self, context):
        from .prompts import set_status
        n = len(_state["points"])
        set_status(context, f"4 Point Surface: ► Click corner {n + 1} of 4 (Ctrl: snap to points, Ctrl+Alt: to curves, "
                            "Alt: grid)   Backspace: remove last   Esc: cancel")

    def _end(self, context):
        from .prompts import set_status
        _state["points"], _state["hover"] = [], None
        _overlay(False)
        set_status(context, None)

    def invoke(self, context, event):
        from . import prompts
        if self.points:
            return self.execute(context)
        _state["points"], _state["hover"] = [], None
        prompts._session["id"] += 1
        self._sid = prompts._session["id"]
        prompts.running(self, self._end)
        _overlay(True)
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _snap(self, context, event, hit):
        from .curves import snap
        area, region = hit
        rv3d = area.spaces.active.region_3d
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        with context.temp_override(area=area, region=region):
            p, _what = snap(bpy.context, region, rv3d, mouse, event.alt, event.ctrl,
                            spacing=context.scene.surfcore_curve.grid_spacing)
        return tuple(map(float, p))

    def modal(self, context, event):
        from . import prompts
        if getattr(self, "_sid", None) != prompts._session["id"]:     # another tool was started
            if not prompts.stopped(self):       # (new_tool has run _end; the status bar is the new tool's)
                _state["points"], _state["hover"] = [], None
                _overlay(False)
            return {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            self._end(context)
            return {'CANCELLED'}
        if event.type == 'BACK_SPACE' and event.value == 'PRESS':
            if _state["points"]:
                _state["points"].pop()
            self._status(context)
            _overlay(True)
            return {'RUNNING_MODAL'}
        hit = _view3d_window_at(context, event)
        if event.type == 'MOUSEMOVE':
            _state["hover"] = self._snap(context, event, hit) if hit else None
            _overlay(True)
            return {'PASS_THROUGH'}
        if event.type == 'LEFTMOUSE' and hit is not None:
            if event.value == 'PRESS':
                _state["points"].append(self._snap(context, event, hit))
                _overlay(True)
                if len(_state["points"]) == 4:
                    self.points = json.dumps(_state["points"])
                    self._end(context)
                    return self.execute(context)
                self._status(context)
            return {'RUNNING_MODAL'}             # the click places a point; it picks nothing
        return {'PASS_THROUGH'}

    def execute(self, context):
        from . import create_cage, rebuild_display, remember_selection
        try:
            P = json.loads(self.points)
        except ValueError:
            P = []
        if len(P) != 4:
            self.report({'INFO'}, "4 Point Surface: click the four corners in the viewport")
            return {'CANCELLED'}
        surf = four_point_surface(P, self.u_degree, self.v_degree, self.u_spans, self.v_spans)
        ob = create_cage("surface", surf, [context.collection])
        rebuild_display(ob)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        for ch in ob.children:
            if ch.get("sc_display"):
                ch.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"4 Point Surface: {ob.name}, degree {self.u_degree} x {self.v_degree}, "
                              f"spans {self.u_spans} x {self.v_spans}")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_four_point_surface,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    _overlay(False)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
