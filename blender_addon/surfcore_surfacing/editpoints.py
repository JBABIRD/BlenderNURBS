# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit points (Alias Pick > Edit Point, then Move): drag the point where a curve passes at a knot.

The curve keeps its degree and knots, the dragged edit point goes exactly where the mouse is and every other
edit point stays where it was. Cubic curves with simple knots as Alias 2027.1 (alias_check/EDIT_POINT_2027.md):
the edit points are interpolated again, the end tangents along the circle through the first / last three edit
points, as long as the end chord was before the move divided by the knot step (exact on Alias' results); when
an end edit point moves, the length at that end is the new chord (Alias' rule there is not known: 1 - 1.5 %
longer or shorter). Quintic curves with simple knots (Alias 2027.1, 2026-12-15): interpolated again too,
the end tangents along the circles with the chords after the move, no second derivative at the ends
(Alias' own end condition is not known: its CVs within 0.4 mm). Other curves: the CVs change as little as
possible (least squares).

    drag an edit point     it follows the mouse in the view plane
    Alt / Ctrl / Ctrl+Alt  grid / point / curve snap
    Esc / right button     cancel
"""
import math

import bpy
import gpu
import numpy as np
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector


def edit_params(crv):
    """The distinct knot values inside the domain (edit points), ends included."""
    deg, k = crv[0], crv[1]
    return sorted(set(float(x) for x in k[deg:len(k) - deg]))


def _circle_tangent(a, b, c):
    """Unit tangent at a of the circle through a, b, c, pointing towards b (the chord if they are collinear)."""
    ab, ac = b - a, c - a
    straight = ab / max(np.linalg.norm(ab), 1e-300)
    nrm = np.cross(ab, ac)
    nn = float(np.dot(nrm, nrm))
    if nn <= 1e-24 * float(np.dot(ab, ab)) * float(np.dot(ac, ac)):
        return straight
    r = (np.cross(nrm, ab) * np.dot(ac, ac) + np.cross(ac, nrm) * np.dot(ab, ab)) / (2.0 * nn)
    t = np.cross(nrm, -r)
    t /= np.linalg.norm(t)
    return t if np.dot(t, ab) >= 0 else -t


def _end_rows(k, deg, m, order):
    """Rows giving the first (order 1) or second (order 2) derivative at the start and at the end of a clamped
    curve with m CVs, from its CVs."""
    p, k = deg, [float(x) for x in k]
    R = np.zeros((2, m))
    a, b = p / (k[p + 1] - k[1]), p / (k[m + p - 1] - k[m - 1])
    if order == 1:
        R[0, 0], R[0, 1] = -a, a
        R[1, m - 2], R[1, m - 1] = -b, b
        return R
    a1, b1 = p / (k[p + 2] - k[2]), p / (k[m + p - 2] - k[m - 2])
    s, e = (p - 1) / (k[p + 1] - k[2]), (p - 1) / (k[m + p - 2] - k[m - 1])
    R[0, 0], R[0, 1], R[0, 2] = s * a, -s * (a + a1), s * a1                  # (p-1)(Q1 - Q0) / (k[p+1] - k[2])
    R[1, m - 3], R[1, m - 2], R[1, m - 1] = e * b1, -e * (b + b1), e * b      # (p-1)(Q[m-2] - Q[m-3]) / ...
    return R


def move_edit_point(crv, index, target):
    """The curve with edit point `index` at `target`, the other edit points kept: Alias' rule for cubic and
    quintic curves with simple knots (see the module text), otherwise the least CV change."""
    from .curveedit import basis_matrix
    deg, k, P, w = crv
    if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
        raise ValueError("rational curves are not supported")
    us = edit_params(crv)
    B = basis_matrix(k, deg, us)                     # rows: edit points, columns: CVs
    P = np.asarray(P, dtype=np.float64)
    cur = B @ P
    n, m = len(us), len(P)
    if deg in (3, 5) and n >= 3 and m == n + deg - 1:   # as Alias: interpolate again with circle end tangents
        new = cur.copy()
        new[index] = np.asarray(target, dtype=np.float64)
        if deg == 3:                                 # the chord before the move (after it at a moved end)
            len0 = np.linalg.norm(cur[1] - cur[0]) if index != 0 else np.linalg.norm(new[1] - new[0])
            len1 = np.linalg.norm(cur[-1] - cur[-2]) if index != n - 1 else np.linalg.norm(new[-1] - new[-2])
        else:                                        # degree 5: the chord after the move
            len0, len1 = np.linalg.norm(new[1] - new[0]), np.linalg.norm(new[-1] - new[-2])
        t0 = _circle_tangent(new[0], new[1], new[2]) * len0 / (us[1] - us[0])
        t1 = -_circle_tangent(new[-1], new[-2], new[-3]) * len1 / (us[-1] - us[-2])
        rows, rhs = [B, _end_rows(k, deg, m, 1)], [new, np.vstack([t0, t1])]
        if deg == 5:                                 # no second derivative at the ends (Alias: 0.4 mm off)
            rows.append(_end_rows(k, deg, m, 2))
            rhs.append(np.zeros((2, 3)))
        Q = np.linalg.solve(np.vstack(rows), np.vstack(rhs))
        return deg, list(k), [tuple(map(float, q)) for q in Q], None
    D = np.zeros_like(cur)
    D[index] = np.asarray(target, dtype=np.float64) - cur[index]
    dP = np.linalg.pinv(B) @ D                       # minimum-norm solution of B dP = D
    return deg, list(k), [tuple(map(float, q)) for q in P + dP], None


def _curves(context):
    from .curves import is_sc_curve
    return [o for o in context.visible_objects if is_sc_curve(o) and not o.get("sc_display")
            and len(o.get("sc_cv", [])) >= 6]


class SURFCORE_OT_edit_point_drag(bpy.types.Operator):
    """Edit Point: drag the point where a curve passes at a knot (the other edit points stay)"""
    bl_idname = "surfcore.edit_point_drag"
    bl_label = "Move Edit Point"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        from .curves import _snap_radius
        from .curveedit import world
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        sc = _sc()
        best, bd = None, _snap_radius()
        for ob in _curves(context):
            crv = world(ob)
            for i, u in enumerate(edit_params(crv)):
                p = sc.curve_eval(crv, u, 0)[0]
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < bd:
                    best, bd = (ob, i, p), (s - mouse).length
        if best is None:
            self.report({'INFO'}, "Edit Point: drag an edit point (small square) of a curve")
            return {'CANCELLED'}
        self.ob, self.i, p = best
        self.base = world(self.ob)
        self.p0 = Vector(p)
        self.w0 = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
        for o in context.selected_objects:
            o.select_set(False)
        self.ob.select_set(True)
        context.view_layer.objects.active = self.ob
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _move(self, context, event):
        from .curves import snap
        from .curveedit import replace_curve
        region, rv3d = context.region, context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        what = ""
        if event.ctrl or event.alt:
            p, what = snap(context, region, rv3d, mouse, event.alt, event.ctrl, exclude={self.ob.name},
                           spacing=context.scene.surfcore_curve.grid_spacing)
        else:
            w = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
            p = tuple(self.p0 + (w - self.w0))
        try:
            replace_curve(self.ob, move_edit_point(self.base, self.i, p))
        except (ValueError, np.linalg.LinAlgError) as e:
            context.area.header_text_set(f"Edit Point: {e}")
            return
        snap_txt = f"  [{what} snap]" if what else ""
        context.area.header_text_set(f"Edit Point {self.i + 1} of {self.ob.name} at {p[0]:.4f} {p[1]:.4f} {p[2]:.4f}"
                                     f"{snap_txt}   Esc / right button: cancel")

    def modal(self, context, event):
        from .curveedit import replace_curve
        if event.type == 'MOUSEMOVE':
            self._move(context, event)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            replace_curve(self.ob, self.base)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


def _sc():
    from . import sc
    return sc


class SURFCORE_TL_edit_point(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.edit_point_tool"
    bl_label = "Edit Point"
    bl_description = ("Drag the edit points (squares) of curves: the curve passes through the new point, the other "
                      "edit points stay. Alt: grid, Ctrl: point, Ctrl+Alt: curve snap")
    bl_icon = "ops.curve.vertex_random"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.edit_point_drag", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, None)
         for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
        + [("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
           ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)])


PROMPT = "Edit Point: drag an edit point (square) of a curve   Alt: grid  Ctrl: point  Ctrl+Alt: curve"


def draw_edit_points():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode or 'OBJECT', create=False)
        if tool is None or tool.idname != "surfcore.edit_point_tool":
            return
        from .curveedit import world
        sc = _sc()
        marks = []
        for ob in _curves(ctx):
            crv = world(ob)
            for u in edit_params(crv):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(sc.curve_eval(crv, u, 0)[0]))
                if s is None:
                    continue
                r = 3.5
                q = [(s.x - r, s.y - r), (s.x + r, s.y - r), (s.x + r, s.y + r), (s.x - r, s.y + r)]
                marks += [q[0], q[1], q[1], q[2], q[2], q[3], q[3], q[0]]
    except (ReferenceError, ValueError, KeyError, AttributeError):
        return
    if not marks:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5)
    shader.uniform_float("color", (0.95, 0.35, 0.35, 1.0))
    batch_for_shader(shader, 'LINES', {"pos": marks}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


_handle = None


def register():
    bpy.utils.register_class(SURFCORE_OT_edit_point_drag)
    bpy.utils.register_tool(SURFCORE_TL_edit_point, after={"surfcore.pick_tool"}, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_edit_points, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_edit_point)
    except (RuntimeError, ValueError):
        pass
    bpy.utils.unregister_class(SURFCORE_OT_edit_point_drag)
