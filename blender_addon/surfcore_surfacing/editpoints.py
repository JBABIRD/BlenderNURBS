# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit points (Alias Pick > Edit Point, then Move): pick the points where a curve passes at a knot and move them.

The moved edit points go exactly where the mouse is and every other edit point stays where it was. Curves with simple knots
as Alias 2027.1 (alias_check/EDIT_POINT_2027.md, exact on 385 of its results): the edit points are interpolated again, on the
curve's own knots when these are one apart, else on new knots at the chord lengths. The end tangents run along the circle through
the first / last three edit points and are as long as the end chord. Degree 3: that chord goes to where the old CVs would
put the neighbour on the knots used, and an end that moves itself first takes its second CV along (a third of the chord down the
tangent). Degree 4 and higher: the second derivatives at the ends come from the cubic through the edit points, higher ones are
zero. Degree 2 has the start tangent only, degree 4 the start's second derivative only. A curve with one span becomes the straight
line, as in Alias. Cubics with corners (triple knots): the single spans beside a moved edit point keep their tangents' directions, each a
third of the chord long, and get knots at the chord length, the rest stays (Alias, two curves). Other multiple knots and closed
curves: the CVs change as little as possible (least squares; Alias gives unusable curves for double knots in cubics).
Rational curves with simple knots, as seven of Alias' results: a cubic keeps the weights of its first two and last two CVs, the edit
points get weight 1 and the weights between follow from the interpolation; degree 5 keeps all weights and gets the plain rule's
end derivatives as its own; with an end weight other than 1 it loses all its weights first, so that the whole curve changes, as Alias'
(one curve). Degrees 2, 4, 6 and 7 go the way of degree 5 with the weights kept (not recorded). Closed rational curves and those with multiple knots (circles):
the weights stay, least change (not recorded). Only curves given to `move_edit_points` can be rational: Surfcore's curve objects are
not (curves.write_curve stores a rational curve as a plain one with more spans), so the tool itself never gets there.

    click an edit point      pick / unpick it (middle: add, right: unpick), as Alias' Pick > Edit Point
    drag on empty space      with nothing picked, or with Shift: a box; left toggles, middle adds, right unpicks (Alias' box)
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
from . import viewmath as view3d_utils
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
    """Rows giving the derivative of the given order at the start and at the end of a clamped curve with m CVs, from its
    CVs."""
    D, t = np.eye(m), np.asarray(k, dtype=np.float64)
    for r in range(order):                           # the CVs of the derivative: p (Q[i + 1] - Q[i]) / (k[i + p + 1] - k[i + 1])
        p = deg - r
        D = p * np.diff(D, axis=0) / (t[p + 1:p + len(D)] - t[1:len(D)])[:, None]
        t = t[1:-1]
    return D[[0, -1]]


def move_edit_point(crv, index, target, cm=None):
    """The curve with edit point `index` at `target` (see move_edit_points)."""
    return move_edit_points(crv, {index: target}, cm)


def _clamped_knots(steps, deg):
    k = np.r_[0.0, np.cumsum(steps)]
    return [0.0] * deg + [float(x) for x in k] + [float(k[-1])] * deg


def move_edit_points(crv, targets, cm=None):
    """The curve with the edit points of `targets` ({index: point}) there, the other edit points kept: Alias' rule for
    curves with simple knots (see the module text), otherwise the least CV change. cm: a centimetre in the curve's units
    (None: the scene's)."""
    from .curveedit import basis_matrix
    from .wrapcv import _wraps
    deg, k, P, w = crv
    w = None if w is None or max(w) - min(w) <= 1e-12 * max(w) else np.asarray(w, dtype=np.float64)
    us = edit_params(crv)
    B = basis_matrix(k, deg, us)                     # rows: edit points, columns: CVs
    if w is not None:
        B = B * w / (B @ w)[:, None]
    same_w = None if w is None else [float(x) for x in w]
    P = np.asarray(P, dtype=np.float64)
    cur = B @ P
    new = cur.copy()
    for i, p in targets.items():
        new[i] = np.asarray(p, dtype=np.float64)
    n, m = len(us), len(P)
    if (_wraps(deg, k, m) and np.abs(P[:deg] - P[-deg:]).max() <= 1e-6 * float(np.ptp(P, axis=0).max())
            and (w is None or np.abs(w[:deg] - w[-deg:]).max() <= 1e-9 * w.max())):
        new[0] = new[-1] = new[-1] if n - 1 in targets and 0 not in targets else new[0]      # closed: one point, one set of CVs
        R = np.vstack([np.eye(m - deg), np.eye(m - deg)[:deg]])
        dP = R @ (np.linalg.pinv(B @ R) @ (new - cur))
        return deg, list(k), [tuple(map(float, q)) for q in P + dP], same_w
    chord = np.linalg.norm(np.diff(new, axis=0), axis=1)
    eps = 1e-9 * (abs(us[-1]) + abs(us[0]))
    if deg >= 2 and n >= 2 and m == n + deg - 1 and chord.min() > 0 and abs(k[1] - us[0]) <= eps and abs(k[-2] - us[-1]) <= eps:
        moved = {i % n for i in targets}
        if w is not None and deg == 5 and max(abs(w[0] - 1.0), abs(w[-1] - 1.0)) > 1e-9:
            plain = basis_matrix(k, deg, us) @ P     # Alias: the weights are dropped, the CVs taken as a plain curve's
            return move_edit_points((deg, k, P, None), {i % n: plain[i % n] + new[i % n] - cur[i % n] for i in targets}, cm)
        if w is not None:
            return _rational(deg, k, P, w, us, new, moved, chord, cm)
        return _interpolated(deg, k, P, us, new, moved, chord, cm)
    if w is None and deg == 3 and n > 2 and m == 3 * n - 2 and chord.min() > 0:        # every inner edit point a corner, every span on its own
        return _corners(P, us, new, {i % n for i in targets}, chord, cm)
    dP = np.linalg.pinv(B) @ (new - cur)             # minimum-norm solution of B dP = the moves
    return deg, list(k), [tuple(map(float, q)) for q in P + dP], same_w


def _corners(P, us, new, moved, chord, cm):
    """A cubic of single spans joined at triple knots with the edit points of `moved` at `new` (see the module text)."""
    Q, steps = P.copy(), np.diff(us)
    Q[::3] = new
    for s in range(len(us) - 1):
        if s in moved or s + 1 in moved:
            steps[s] = chord[s] / _cm(cm)
            for cv, end, way in ((3 * s + 1, 3 * s, P[3 * s + 1] - P[3 * s]), (3 * s + 2, 3 * s + 3, P[3 * s + 2] - P[3 * s + 3])):
                size = float(np.linalg.norm(way))
                if size > 0.0:
                    Q[cv] = new[end // 3] + way / size * (chord[s] / 3.0)
                else:                                                   # (no tangent: the CV stays on its end)
                    Q[cv] = new[end // 3]
    at = us[0] + np.r_[0.0, np.cumsum(steps)]
    return 3, [float(at[0])] + [float(x) for x in np.repeat(at, 3)] + [float(at[-1])], [tuple(map(float, q)) for q in Q], None


def _cm(cm):
    """A centimetre in the curve's units (None: the scene's)."""
    if cm is not None:
        return cm
    from .units import mm_per_unit
    return 10.0 / mm_per_unit(bpy.context.scene)


def edit_point_curve(points, degree, spacing, cm=None):
    """New Edit Point Curve through `points`, spacing "UNIFORM" or "CHORD" (knots at the chord lengths in cm), as Alias 2027.1 (degree 2, 3, 5
    and 7 compared, alias_check/EDIT_POINT_2027.md): the rule of move_edit_points, the end chords as they are."""
    new = np.asarray(points, dtype=np.float64)
    n = len(new)
    chord = np.linalg.norm(np.diff(new, axis=0), axis=1)
    if n < 2 or degree < 2 or not chord.min() > 0:
        raise ValueError("edit points coincide" if n > 1 else "a curve needs at least 2 edit points")
    return _interpolated(degree, _clamped_knots(np.ones(n - 1), degree), np.zeros((n + degree - 1, 3)), None, new, None, chord, cm,
                         spacing == "UNIFORM")


def _end_tangents(new):
    """Unit tangents at the ends, both pointing into the curve: along the circle through the first / last three edit points."""
    if len(new) > 2:
        return _circle_tangent(new[0], new[1], new[2]), _circle_tangent(new[-1], new[-2], new[-3])
    t = (new[1] - new[0]) / np.linalg.norm(new[1] - new[0])
    return t, -t


def _cubic_ends(at, P, new, moved, t0):
    """The end tangents' lengths of a cubic: the chords to the neighbours as the old CVs P give them on the new knots; at(C): the
    edit points of the curve with the CVs C there. A moved end first takes its first two CVs along: the end CV to the new place,
    the next one a third of the chord along the tangent; that shifts the edit points next to it (the last end goes first)."""
    C = P.copy()
    for end in [e for e in (len(new) - 1, 0) if e in moved]:
        a, b, c, cv0, cv1 = (0, 1, 2, 0, 1) if end == 0 else (-1, -2, -3, -1, -2)
        C[cv0], E = new[a], at(C)
        C[cv1] = new[a] + _circle_tangent(new[a], E[b], E[c]) * np.linalg.norm(E[b] - new[a]) / 3.0
    l0 = np.linalg.norm(at(C)[1] - new[0])
    C[0], C[1] = new[0], new[0] + t0 * l0 / 3.0      # the start is settled first (it counts for the end with two spans)
    return l0, np.linalg.norm(at(C)[-2] - new[-1])


def _rational(deg, k, P, w, us, new, moved, chord, cm):
    """`_interpolated` for a curve with the weights w (see the module text; alias_check/edit_point_rule.py, move_rational)."""
    from math import comb
    from .curveedit import basis_matrix
    n, m = len(new), len(P)
    unit = bool(np.abs(np.diff(us) - 1.0).max() < 1e-9)
    steps = np.ones(n - 1) if unit else chord / _cm(cm)
    kn = _clamped_knots(steps, deg)
    B = basis_matrix(kn, deg, np.r_[0.0, np.cumsum(steps)])
    if deg == 3:
        t0, t1 = _end_tangents(new)
        l0, l1 = chord[0], chord[-1]
        if n > 2:
            l0, l1 = _cubic_ends(lambda C: B @ (C * w[:, None]) / (B @ w)[:, None], P, new, moved, t0)
        ends = np.array([np.r_[new[0] + t0 * l0 / 3.0, 1.0] * w[1], np.r_[new[-1] + t1 * l1 / 3.0, 1.0] * w[-2]])
        X = np.linalg.solve(np.vstack([B, np.eye(m)[[1, m - 2]]]), np.vstack([np.c_[new, np.ones(n)], ends]))
        if X[:, 3].min() <= 1e-6 * w.max():
            raise ValueError("the curve's weights would not stay positive")
        Q, v = X[:, :3] / X[:, 3:], X[:, 3].copy()
        v[0], v[-1] = w[0], w[-1]                    # (the end CVs keep theirs, as in Alias)
        return deg, list(k) if unit else kn, [tuple(map(float, q)) for q in Q], [float(x) for x in v]
    E = np.array(_interpolated(deg, k, P, us, new, moved, chord, cm)[2])
    R = [_end_rows(kn, deg, m, r) for r in range(deg)]
    rows, rhs, left = [B * w / (B @ w)[:, None]], [new], deg - 1
    for r in range(1, deg):                          # derivative r of the sum of N w Q = that of the weights' sum times the curve
        if left <= 0:
            break
        rows.append((R[r] * w)[:left])
        rhs.append(sum(comb(r, j) * (R[j] @ w)[:, None] * (R[r - j] @ E) for j in range(r + 1))[:left])
        left -= 2
    Q = np.linalg.solve(np.vstack(rows), np.vstack(rhs))
    return deg, list(k) if unit else kn, [tuple(map(float, q)) for q in Q], [float(x) for x in w]


def _interpolated(deg, k, P, us, new, moved, chord, cm, unit=None):
    """Alias' curve through its edit points `new` (chords `chord` apart) after a move of those in `moved` (None: a new curve)."""
    from .curveedit import basis_matrix
    cm = _cm(cm)
    n, m = len(new), len(P)
    if unit is None:
        unit = bool(np.abs(np.diff(us) - 1.0).max() < 1e-9)
    steps = np.ones(n - 1) if unit else chord / cm
    kn = _clamped_knots(steps, deg)
    ks = np.r_[0.0, np.cumsum(steps)]
    B = basis_matrix(kn, deg, ks)
    t0, t1 = _end_tangents(new)
    l0, l1 = chord[0], chord[-1]
    if deg == 3 and n > 2 and moved is not None:
        l0, l1 = _cubic_ends(lambda C: B @ C, P, new, moved, t0)
    # conditions beside the edit points, start before end: tangents (degree 2: the start's only), second derivatives
    # (degree 4: the start's only), then zero higher ones
    tan = [t0 * l0 / steps[0], -t1 * l1 / steps[-1]]
    order = [np.vstack(tan)]
    if deg >= 4:
        # the second derivatives of the cubic through the edit points on chord-length knots (cm) with unit end tangents; on
        # unit knots times the end chord in cm (Alias' own lengths: the result depends on the curve's size)
        kc = _clamped_knots(chord / cm, 3)
        C3 = np.linalg.solve(np.vstack([basis_matrix(kc, 3, np.r_[0.0, np.cumsum(chord / cm)]), _end_rows(kc, 3, n + 2, 1)]),
                             np.vstack([new, t0 * cm, -t1 * cm]))
        d2 = _end_rows(kc, 3, n + 2, 2) @ C3
        order.append(d2 * (np.array([[chord[0]], [chord[-1]]]) / cm if unit else 1.0))
    rows, rhs = [B], [new]
    left = deg - 1
    for r in range(1, deg):
        if left <= 0:
            break
        R = _end_rows(kn, deg, m, r)
        v = order[r - 1] if r <= len(order) else np.zeros((2, 3))
        rows.append(R[:left])
        rhs.append(v[:left])
        left -= 2
    Q = np.linalg.solve(np.vstack(rows), np.vstack(rhs))
    return deg, list(k) if unit else kn, [tuple(map(float, q)) for q in Q], None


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


def points_in_box(context, region, rv3d, a, b, project=view3d_utils.location_3d_to_region_2d):
    """The edit points [(object, index)] whose place on screen lies in the box with the corners a, b."""
    from .curveedit import world
    sc = _sc()
    lo, hi = (min(a[0], b[0]), min(a[1], b[1])), (max(a[0], b[0]), max(a[1], b[1]))
    out = []
    for ob in _curves(context):
        crv = world(ob)
        for i, u in enumerate(edit_params(crv)):
            s = project(region, rv3d, Vector(sc.curve_eval(crv, u, 0)[0]))
            if s is not None and lo[0] <= s[0] <= hi[0] and lo[1] <= s[1] <= hi[1]:
                out.append((ob, i))
    return out


def picked_with(eps, hits, button):
    """The picks after a click or box on `hits`: left toggles them, middle adds, right unpicks (Alias)."""
    out = [e for e in eps if e not in hits]
    if button == 'MIDDLEMOUSE':
        out += hits
    elif button == 'LEFTMOUSE':
        out += [h for h in hits if h not in eps]
    return out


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


_box = []                        # the two corners of the box being dragged (region pixels)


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
        self.box = self.hit is None and (event.shift or not self.eps)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _begin(self, context, event):
        from .curveedit import world
        if self.hit is not None and self.hit not in self.eps:
            self.eps = [self.hit]
            set_picks(context, self.eps)
        ob, i = self.hit or self.eps[-1]
        self.p0 = _point(ob, i)
        self.bases = {o.name: world(o) for o, _ in self.eps}
        self.dragging = True

    def _move(self, context, event):
        from .curves import snap
        from .picking import snapped_move
        from .planeman import _move
        region, rv3d = context.region, context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        what = ""
        t = np.array(_move(self.p0, region, rv3d, self.start, mouse, self.button))
        if event.ctrl and event.alt and "name" not in self.lock:      # curve snap: the curve under the press (Alias)
            snap(context, region, rv3d, self.start, True, True, exclude=set(self.bases), lock=self.lock)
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
            if not self.eps:
                self.report({'INFO'}, "Edit Point: click or drag an edit point (small square) of a curve")
            return {'CANCELLED'}
        return self._pick(context, [self.hit])

    def _pick(self, context, hits):
        eps = picked_with(self.eps, hits, self.button)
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
                if self.box:
                    self.dragging = True
                else:
                    self._begin(context, event)
            if self.box:
                _box[:] = [self.start, (event.mouse_region_x, event.mouse_region_y)]
                context.area.tag_redraw()
            else:
                self._move(context, event)
            return {'RUNNING_MODAL'}
        if event.type == self.button and event.value == 'RELEASE':
            context.area.header_text_set(None)
            if self.dragging and self.box:
                _box.clear()
                end = (event.mouse_region_x, event.mouse_region_y)
                return self._pick(context, points_in_box(context, context.region, context.region_data, self.start, end))
            return {'FINISHED'} if self.dragging else self._click(context)
        if event.type == 'ESC' and event.value == 'PRESS':
            _box.clear()
            context.area.tag_redraw()
            if self.dragging and not self.box:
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
    bl_description = ("Click edit points (squares) of curves to pick them (Shift+drag: a box), drag to move the picked ones: the curve passes "
                      "through the new points, the other edit points stay. Perspective: left = X, middle = Y, right = "
                      "Z; orthographic: left free, middle horizontal, right vertical. Alt: grid, Ctrl: point, "
                      "Ctrl+Alt: curve snap, Tab: type")
    bl_icon = "ops.curve.vertex_random"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.edit_point_drag", {"type": b, "value": 'PRESS', **m}, {"properties": [("button", b)]})
         for b in ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')
         for m in ({}, {"shift": True}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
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
    frame = []
    if len(_box) == 2:
        (x0, y0), (x1, y1) = _box
        frame = [(x0, y0), (x1, y0), (x1, y0), (x1, y1), (x1, y1), (x0, y1), (x0, y1), (x0, y0)]
    if not marks and not picked and not frame:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5)
    for pts, col in ((marks, (0.95, 0.35, 0.35, 1.0)), (picked, (1.0, 1.0, 0.0, 1.0)), (frame, (1.0, 1.0, 1.0, 0.8))):
        # picked: yellow, as Alias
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
