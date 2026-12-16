# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit points (Alias Pick > Edit Point, then Move): pick the points where a curve passes at a knot and move them.

The curve keeps its degree and knots, the moved edit points go exactly where the mouse is and every other edit point
stays where it was. Cubic curves with simple knots as Alias 2027.1 (alias_check/EDIT_POINT_2027.md): the edit points
are interpolated again, the end tangents along the circle through the first / last three edit points. Their length
is the end chord before the move divided by the knot step (exact on Alias' results); at an end that moves itself it
is |13 c - D| / 12 with c the chord from the moved end to its neighbour before the move and D three times the step
from the moved end to the curve's second CV (exact for straight curves on unit knots, else within 0.1 mm of Alias'
tangent length there; unequal knots up to some mm off: Alias' rule is not known for them). Quintic curves with
simple knots (Alias 2027.1, 2026-12-15): interpolated again too, the end tangents along the circles with the chords
after the move, no second derivative at the ends (Alias' own end condition is not known: its CVs within 0.4 mm).
Other curves: the CVs change as little as possible (least squares).

    click an edit point      pick / unpick it (middle: add, right: unpick), as Alias' Pick > Edit Point
    drag                     moves the picked edit points together as Move does: perspective views left = X,
                             middle = Y, right = Z; orthographic views left free, middle horizontal, right vertical.
                             A drag that starts on an edit point not picked moves that one
    Alt / Ctrl / Ctrl+Alt    grid / point / curve snap (of the edit point dragged, else the last one picked)
    Tab                      type x y z (the last one picked goes there) or r dx dy dz
    Esc                      cancel
"""
import json

import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty, StringProperty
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
    """The curve with edit point `index` at `target` (see move_edit_points)."""
    return move_edit_points(crv, {index: target})


def move_edit_points(crv, targets):
    """The curve with the edit points of `targets` ({index: point}) there, the other edit points kept: Alias' rule for
    cubic and quintic curves with simple knots (see the module text), otherwise the least CV change."""
    from .curveedit import basis_matrix
    deg, k, P, w = crv
    if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
        raise ValueError("rational curves are not supported")
    us = edit_params(crv)
    B = basis_matrix(k, deg, us)                     # rows: edit points, columns: CVs
    P = np.asarray(P, dtype=np.float64)
    cur = B @ P
    new = cur.copy()
    for i, p in targets.items():
        new[i] = np.asarray(p, dtype=np.float64)
    n, m = len(us), len(P)
    if deg in (3, 5) and n >= 3 and m == n + deg - 1:   # as Alias: interpolate again with circle end tangents
        def length(end, nb, cv):
            if deg == 5:                             # degree 5: the chord after the move
                return np.linalg.norm(new[nb] - new[end])
            c = cur[nb] - new[end]                   # the neighbour before the move, also when it moves too
            if end % n not in {i % n for i in targets}:
                return np.linalg.norm(c)
            return np.linalg.norm(13.0 * c - 3.0 * (P[cv] - new[end])) / 12.0
        t0 = _circle_tangent(new[0], new[1], new[2]) * length(0, 1, 1) / (us[1] - us[0])
        t1 = -_circle_tangent(new[-1], new[-2], new[-3]) * length(-1, -2, -2) / (us[-1] - us[-2])
        rows, rhs = [B, _end_rows(k, deg, m, 1)], [new, np.vstack([t0, t1])]
        if deg == 5:                                 # no second derivative at the ends (Alias: 0.4 mm off)
            rows.append(_end_rows(k, deg, m, 2))
            rhs.append(np.zeros((2, 3)))
        Q = np.linalg.solve(np.vstack(rows), np.vstack(rhs))
        return deg, list(k), [tuple(map(float, q)) for q in Q], None
    dP = np.linalg.pinv(B) @ (new - cur)             # minimum-norm solution of B dP = the moves
    return deg, list(k), [tuple(map(float, q)) for q in P + dP], None


def _curves(context):
    from .curves import is_sc_curve
    return [o for o in context.visible_objects if is_sc_curve(o) and not o.get("sc_display")
            and len(o.get("sc_cv", [])) >= 6]


PICKS = "sc_ep_pick"             # scene key: the picked edit points [[curve, index], ...], the last picked one last


def picks(context):
    """The picked edit points [(object, index), ...] that still exist."""
    from .curveedit import world
    try:
        raw = json.loads(context.scene.get(PICKS) or "[]")
    except ValueError:
        raw = []
    shown = {o.name: o for o in _curves(context)}
    out = []
    for name, i in raw:
        ob = shown.get(name)
        if ob is not None and i < len(edit_params(world(ob))):
            out.append((ob, i))
    return out


def set_picks(context, eps):
    if eps:
        context.scene[PICKS] = json.dumps([[ob.name, int(i)] for ob, i in eps])
    elif PICKS in context.scene:
        del context.scene[PICKS]
    from . import remember_selection
    obs = {ob.name for ob, _ in eps}
    for o in context.selected_objects:
        if o.name not in obs:
            o.select_set(False)
    for ob, _ in eps:
        ob.select_set(True)
        context.view_layer.objects.active = ob
    remember_selection(context.view_layer)


def edit_point_at(context, region, rv3d, mouse):
    """The edit point (object, index) under the mouse, or None."""
    from .curveedit import world
    from .curves import _snap_radius
    sc = _sc()
    best, bd, mouse = None, _snap_radius(), Vector(mouse)
    for ob in _curves(context):
        crv = world(ob)
        for i, u in enumerate(edit_params(crv)):
            s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(sc.curve_eval(crv, u, 0)[0]))
            if s is not None and (s - mouse).length < bd:
                best, bd = (ob, i), (s - mouse).length
    return best


def _point(ob, i):
    from .curveedit import world
    crv = world(ob)
    return Vector(_sc().curve_eval(crv, edit_params(crv)[i], 0)[0])


def move_by(bases, eps, t):
    """Move the edit points eps [(object, index)] by the world vector t; bases: the curves before the move by name."""
    from .curveedit import replace_curve
    sc = _sc()
    for name, base in bases.items():
        us = edit_params(base)
        targets = {i: np.array(sc.curve_eval(base, us[i], 0)[0]) + np.array(t) for ob, i in eps if ob.name == name}
        replace_curve(bpy.data.objects[name], move_edit_points(base, targets))


class SURFCORE_OT_edit_point_drag(bpy.types.Operator):
    """Edit Point: click picks or unpicks the points where curves pass at their knots, a drag moves the picked ones"""
    bl_idname = "surfcore.edit_point_drag"
    bl_label = "Move Edit Point"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    button: EnumProperty(items=[(b, b, "") for b in ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')], options={'HIDDEN'})

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D' or context.region_data is None:
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        self.start = (event.mouse_region_x, event.mouse_region_y)
        self.hit = edit_point_at(context, context.region, context.region_data, self.start)
        self.eps = picks(context)
        self.dragging = False
        self.lock = {}
        if self.hit is None and not self.eps:
            self.report({'INFO'}, "Edit Point: click or drag an edit point (small square) of a curve")
            return {'CANCELLED'}
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _begin(self, context, event):
        from .curveedit import world
        from .curves import snap
        if self.hit is not None and self.hit not in self.eps:
            self.eps = [self.hit]
            set_picks(context, self.eps)
        ob, i = self.hit or self.eps[-1]
        self.p0 = _point(ob, i)
        self.bases = {o.name: world(o) for o, _ in self.eps}
        self.dragging = True
        if event.ctrl and event.alt:                 # curve snap: the curve under the press (Alias)
            snap(context, context.region, context.region_data, self.start, True, True, exclude=set(self.bases),
                 lock=self.lock)

    def _move(self, context, event):
        from .curves import snap
        from .picking import snapped_move
        from .planeman import _move
        region, rv3d = context.region, context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        what = ""
        t = np.array(_move(self.p0, region, rv3d, self.start, mouse, self.button))
        if event.ctrl or event.alt:
            q, what = snap(context, region, rv3d, mouse, event.alt, event.ctrl, exclude=set(self.bases),
                           spacing=context.scene.surfcore_curve.grid_spacing, lock=self.lock)
            if what or (event.ctrl and event.alt):
                V = np.array(rv3d.view_rotation.to_matrix())
                t = snapped_move(np.array(q, dtype=float) - np.array(self.p0), not rv3d.is_perspective, self.button,
                                 V[:, 0], V[:, 1])
        try:
            move_by(self.bases, self.eps, t)
        except (ValueError, np.linalg.LinAlgError) as e:
            context.area.header_text_set(f"Edit Point: {e}")
            return
        p = np.array(self.p0) + t
        context.area.header_text_set(f"{len(self.eps)} edit point(s)  {p[0]:.4f} {p[1]:.4f} {p[2]:.4f}"
                                     f"{f'  [{what} snap]' if what else ''}   Esc: cancel")

    def _click(self, context):
        if self.hit is None:
            return {'CANCELLED'}
        eps = [e for e in self.eps if e != self.hit]
        if self.button == 'MIDDLEMOUSE' or (self.button == 'LEFTMOUSE' and len(eps) == len(self.eps)):
            eps.append(self.hit)
        set_picks(context, eps)
        context.area.tag_redraw()
        self.report({'INFO'}, f"Edit Point: {len(eps)} picked")
        return {'FINISHED'}

    def modal(self, context, event):
        from .curveedit import replace_curve
        if event.type == 'MOUSEMOVE':
            if not self.dragging:
                d = abs(event.mouse_region_x - self.start[0]) + abs(event.mouse_region_y - self.start[1])
                if d < context.preferences.inputs.drag_threshold_mouse:
                    return {'RUNNING_MODAL'}
                self._begin(context, event)
            self._move(context, event)
            return {'RUNNING_MODAL'}
        if event.type == self.button and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return {'FINISHED'} if self.dragging else self._click(context)
        if event.type == 'ESC' and event.value == 'PRESS':
            if self.dragging:
                for name, base in self.bases.items():
                    replace_curve(bpy.data.objects[name], base)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_edit_point_type(bpy.types.Operator):
    """Type the position of the last picked edit point (x y z) or the move of all picked ones (r dx dy dz)"""
    bl_idname = "surfcore.edit_point_type"
    bl_label = "Edit Point Position"
    bl_options = {'REGISTER', 'UNDO'}

    text: StringProperty(name="x y z", description="x y z (the last picked edit point goes there, the others move with "
                                                   "it), or r dx dy dz to move all picked edit points")

    def invoke(self, context, event):
        if not picks(context):
            self.report({'WARNING'}, "Edit Point: click an edit point first")
            return {'CANCELLED'}
        self.text = ""
        return context.window_manager.invoke_props_dialog(self, title="Enter MOVE amounts (x y z, or r dx dy dz)")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        from .curveedit import world
        from .curves import _parse_point
        eps = picks(context)
        if not eps:
            return {'CANCELLED'}
        p0 = _point(*eps[-1])
        try:
            q = _parse_point(self.text, tuple(p0))
            move_by({ob.name: world(ob) for ob, _ in eps}, eps, np.array(q, dtype=float) - np.array(p0))
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


def _sc():
    from . import sc
    return sc


class SURFCORE_TL_edit_point(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.edit_point_tool"
    bl_label = "Edit Point"
    bl_description = ("Click edit points (squares) of curves to pick them, drag to move the picked ones: the curve passes "
                      "through the new points, the other edit points stay. Perspective: left = X, middle = Y, right = "
                      "Z; orthographic: left free, middle horizontal, right vertical. Alt: grid, Ctrl: point, "
                      "Ctrl+Alt: curve snap, Tab: type")
    bl_icon = "ops.curve.vertex_random"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.edit_point_drag", {"type": b, "value": 'PRESS', **m}, {"properties": [("button", b)]})
         for b in ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')
         for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
        + [("surfcore.edit_point_type", {"type": 'TAB', "value": 'PRESS'}, None)])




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
        marks, picked = [], []
        chosen = {(ob.name, i) for ob, i in picks(ctx)}
        for ob in _curves(ctx):
            crv = world(ob)
            for i, u in enumerate(edit_params(crv)):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(sc.curve_eval(crv, u, 0)[0]))
                if s is None:
                    continue
                r = 3.5
                q = [(s.x - r, s.y - r), (s.x + r, s.y - r), (s.x + r, s.y + r), (s.x - r, s.y + r)]
                (picked if (ob.name, i) in chosen else marks).extend(
                    [q[0], q[1], q[1], q[2], q[2], q[3], q[3], q[0]])
    except (ReferenceError, ValueError, KeyError, AttributeError):
        return
    if not marks and not picked:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5)
    for pts, col in ((marks, (0.95, 0.35, 0.35, 1.0)), (picked, (1.0, 1.0, 0.0, 1.0))):      # picked: yellow, as Alias
        if pts:
            shader.uniform_float("color", col)
            batch_for_shader(shader, 'LINES', {"pos": pts}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


_handle = None


def register():
    bpy.utils.register_class(SURFCORE_OT_edit_point_drag)
    bpy.utils.register_class(SURFCORE_OT_edit_point_type)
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
    bpy.utils.unregister_class(SURFCORE_OT_edit_point_type)
    bpy.utils.unregister_class(SURFCORE_OT_edit_point_drag)
