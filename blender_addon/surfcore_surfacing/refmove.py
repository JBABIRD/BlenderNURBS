# SPDX-License-Identifier: GPL-3.0-or-later
"""2 Planes and Adjust (Transform palette; Surfcore's own, there are no such tools in Alias): the picked objects moved by references
clicked in the view.

    2 Planes   a plane on the objects and a target plane: the objects move so that the first comes to lie in the second. A plane is a click
               on a surface or mesh (tangent there), on a planar curve (its plane), on another curve (square to it), on a construction
               plane or vector, or three snapped points (origin, X direction, side).
    Adjust     pairs of points, a point on the objects and where it should go, in turn: one pair moves, more also turn (and scale) the
               objects; with more pairs than needed the best fit, and the view shows what is left at each pair.

`two_planes` and `fit_pairs` are the maths (plain numpy). The step in the view shows the result at once; Done runs the operator's
`execute`, which the options window runs again."""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, StringProperty
from mathutils import Matrix, Vector

from .history import Built
from .meshselect import STEP, _layout_buttons, _overlay, _Step, _view

LAST = "sc_last_move"                # scene: the last move of either tool, 16 numbers, lengths in metres
START, TARGET, LEFT = (1.0, 0.8, 0.1, 1.0), (0.8, 0.4, 1.0, 1.0), (1.0, 0.35, 0.3, 1.0)
CORNER_PX = 40.0                     # Ctrl: corners of surfaces whose box is this near the mouse are snapped to


# --------------------------------------------------------------------------- maths

def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(v))
    if not n > 1e-12:
        raise ValueError("a direction has no length")
    return v / n


def turn_about(axis, angle):
    """3 x 3 rotation about a unit axis (radians)."""
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


def frame(n, x=None):
    """Columns X, Y, Z of a plane: Z the normal, X as near x as it can be."""
    n = _unit(n)
    x = np.zeros(3) if x is None else np.asarray(x, dtype=np.float64)
    x = x - n * (x @ n)
    if np.linalg.norm(x) < 1e-9:
        x = np.eye(3)[int(np.argmin(np.abs(n)))]
        x = x - n * (x @ n)
    x = _unit(x)
    return np.column_stack([x, np.cross(n, x), n])


def _about(R, p):
    """4 x 4: the turn R about the point p."""
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, p - R @ p
    return M


def two_planes(start, target, way="POINT", flip=False, offset=0.0, rotation=0.0, inverse=False):
    """4 x 4 rigid move that brings the plane `start` into the plane `target`, each (point, normal, X direction or None).
    way "POINT": the start point comes onto the target point, with the smallest turn (either side of the target); "SHORTEST": the
    planes only, turned about the line in which they cross (parallel: moved along the normal); "AXES": point, normal and X direction.
    Then flip (a half turn, the other side), rotation (degrees about the target's normal) and offset along it."""
    a, b = np.asarray(start[0], dtype=np.float64), np.asarray(target[0], dtype=np.float64)
    F, G = frame(*start[1:]), frame(*target[1:])
    n, m = F[:, 2], G[:, 2]
    at = b                                              # where the start point comes to
    if way == "AXES":
        R = G @ F.T
    else:
        side = m if n @ m >= 0.0 else -m                # (a plane has no front of its own: the smaller turn)
        k = np.cross(n, side)
        s, c = float(np.linalg.norm(k)), float(n @ side)
        R = turn_about(k / s, math.atan2(s, c)) if s > 1e-15 else np.eye(3)
        if way == "SHORTEST":                           # about the planes' common line, written so that nearly parallel planes are exact
            slide = np.cross(k / s, n) * (s / (1.0 + c)) if s > 1e-15 else 0.0
            at = a + float((b - a) @ side) * (n + slide)
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, at - R @ a
    if flip:
        M = _about(turn_about(G[:, 0], math.pi), at) @ M
    if rotation:
        M = _about(turn_about(m, math.radians(rotation)), at) @ M
    M[:3, 3] += offset * m
    if inverse:
        R = M[:3, :3].T
        M[:3, :3], M[:3, 3] = R, -R @ M[:3, 3]
    return M


def fit_pairs(A, B, mode="ROTATE", fit="SHARED"):
    """4 x 4 move of the points A onto B: mode "MOVE", "ROTATE" (move and turn) or "SCALE" (and one scale for all directions). fit "SHARED":
    least squares; "FIRST": the first pair exact, the others as near as they get."""
    from .meshposition import fit_points
    A, B = (np.asarray(x, dtype=np.float64).reshape(-1, 3) for x in (A, B))
    if not len(A) or len(A) != len(B):
        raise ValueError("click a point and its target first")
    a, b = (A[0], B[0]) if fit == "FIRST" else (A.mean(axis=0), B.mean(axis=0))
    U, V = A - a, B - b
    if fit == "FIRST":                                  # each point with its mirror image: the middle stays at the first pair
        R = fit_points(np.vstack([U, -U]), np.vstack([V, -V]))[:3, :3]
    else:
        R = fit_points(U, V)[:3, :3]
    if mode == "MOVE" or len(A) < 2:
        R = np.eye(3)
    f = 1.0
    if mode == "SCALE" and len(A) > 1:
        size = float((U * U).sum())
        if size <= 1e-24 * max(1.0, float((A * A).sum())):
            raise ValueError("the points on the objects lie on one spot: no scale")
        f = float((V * (U @ R.T)).sum()) / size
        if not f > 1e-6:
            raise ValueError("the targets lie on one spot: no scale")
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = f * R, b - f * R @ a
    return M


def apply(M, P):
    return np.asarray(P, dtype=np.float64) @ M[:3, :3].T + M[:3, 3]


# --------------------------------------------------------------------------- objects

def _state(ob):
    """What says where an object is, to put it back exactly."""
    return (ob.location.copy(), ob.rotation_euler.copy(), ob.rotation_quaternion.copy(), tuple(ob.rotation_axis_angle), ob.scale.copy(),
            ob.matrix_parent_inverse.copy(), ob.matrix_world.copy())


def _put_back(ob, s):
    ob.location, ob.rotation_euler, ob.rotation_quaternion, ob.rotation_axis_angle, ob.scale = s[:5]
    ob.matrix_parent_inverse = s[5]


def move(context, obs, M):
    """The objects moved by the 4 x 4 M. The names of those that something else holds (a constraint, a driver, an animation)."""
    from .meshposition import put
    context.view_layer.update()
    want = [(ob, Matrix((M @ np.array(ob.matrix_world, dtype=np.float64)).tolist())) for ob in obs]
    was = [(ob.matrix_basis.copy(), max(abs(x) for x in ob.matrix_world.translation)) for ob in obs]
    for ob, W in want:
        ob.matrix_world = W
    context.view_layer.update()
    held = []
    for (ob, W), (b, far) in zip(want, was):
        E = np.abs(np.array(ob.matrix_world) - np.array(W))
        size = far + max(abs(x) for x in W.translation) + max(abs(x) for x in ob.matrix_basis.translation)
        if E[:3, :3].max() > 1e-5 * np.abs(np.array(W)[:3, :3]).max() or E[:3, 3].max() > 1e-5 * size:
            ob.matrix_basis = b                         # (under a parent scaled unevenly the move goes into its parent inverse)
            if not put(context, ob, W):
                held.append(ob.name)
    return held


def _planar(crv):
    """(normal of a planar curve's plane or None, straight)."""
    P = np.asarray(crv[2], dtype=np.float64)
    _u, s, v = np.linalg.svd(P - P.mean(axis=0), full_matrices=True)
    s = [*s, 0.0, 0.0][:3]
    if s[1] <= 1e-5 * s[0]:
        return None, True
    return (v[2] if s[2] <= 1e-5 * s[0] else None), False


# --------------------------------------------------------------------------- what is under the mouse

def _ray(context, mouse, keep):
    """(object, point, normal) of the first shaded thing under the mouse for which keep(object), or None: a click goes past the others."""
    from . import viewmath as view3d_utils
    from .borders import scene_ray_cast
    from .picking import owner
    region, rv = context.region, context.region_data
    o, d = view3d_utils.region_2d_to_origin_3d(region, rv, mouse), view3d_utils.region_2d_to_vector_3d(region, rv, mouse).normalized()
    dg = context.evaluated_depsgraph_get()
    for _ in range(500):
        hit, p, n, _i, ob, _m = scene_ray_cast(context, dg, o, d)
        if not hit:
            return None
        ob = owner(ob.original if hasattr(ob, "original") else ob)
        if keep(ob):
            return ob, Vector(p), Vector(n)
        o = p + d * (1e-6 * max(1.0, p.length))
    return None


def under(context, mouse, keep):
    """{"p": point, "n": normal, "x": direction, "axes": the X direction means something, "what"} under the mouse, or None."""
    from . import is_surface, picking, sc
    from .borders import border_hits
    from .curves import is_sc_curve
    from .poi import GRAB, _on_surface
    past = {o.session_uid for o in context.visible_objects if not keep(picking.owner(o))}
    picking.out_of_reach.update(past)
    try:
        ob = picking.pick_object_at(context, mouse, "OBJECT")
    finally:
        picking.out_of_reach.clear()
    kind = ob.get("sc_construction") if ob is not None else None
    if kind:
        M = ob.matrix_world.to_3x3().normalized()
        out = {"p": ob.matrix_world.translation.copy(), "what": ob.name, "axes": kind == "PLANE"}
        return out if kind == "POINT" else {**out, "n": M.col[2], "x": M.col[0]}
    if ob is not None and is_sc_curve(ob):
        from .curveedit import world
        from .measure import _curve_param_under
        t = _curve_param_under(context, ob, mouse)
        if t is not None:
            crv = world(ob)
            p, d = sc.curve_eval(crv, t, 1)[:2]
            n, _straight = _planar(crv)
            return {"p": Vector(p), "n": Vector(d if n is None else n), "x": None if n is None else Vector(d), "axes": False,
                    "what": f"{'square to' if n is None else 'plane of'} {ob.name}"}
    got = _ray(context, mouse, keep)
    if got is None:                                     # a surface seen only by its border
        got = next(((cage, Vector(p), None) for _d, cage, p in border_hits(context, mouse, keep, GRAB)), None)
    if got is None:
        return None
    ob, p, n = got
    if is_surface(ob):
        try:
            p, a = _on_surface(ob, p)
            return {"p": p, "n": a["n"], "x": a["u"], "axes": False, "what": ob.name}
        except (ValueError, RuntimeError):
            pass
    return {"p": p, "axes": False, "what": ob.name, **({"n": n, "x": None} if n is not None else {})}


def _corners_near(context, mouse, keep):
    """Corners of untrimmed surfaces near the mouse and the nearest vertex of the mesh under it (Ctrl; the curve tools' snapping
    knows CVs, edit points and pivots only)."""
    from . import is_surface
    from .borders import _near_on_screen
    from .picking import owner
    from .surfedit import sworld
    near = {owner(o) for o in _near_on_screen(context.view_layer.objects, context.region, context.region_data, np.array(mouse, dtype=np.float64), CORNER_PX)}
    out = []
    for ob in near:
        if ob is not None and is_surface(ob) and "sc_trim" not in ob and ob.visible_get() and keep(ob):
            S = sworld(ob)
            nu, nv = S[4], S[5]
            out += [Vector(S[6][i]) for i in (0, nv - 1, (nu - 1) * nv, nu * nv - 1)]
    got = _ray(context, mouse, keep)
    if got is not None and not is_surface(got[0]) and got[0].type == 'MESH' and len(got[0].data.vertices):
        ob = got[0]
        V = np.zeros(3 * len(ob.data.vertices))
        ob.data.vertices.foreach_get("co", V)
        W = apply(np.array(ob.matrix_world, dtype=np.float64), V.reshape(-1, 3))
        out.append(Vector(W[int(np.argmin(((W - np.array(got[1])) ** 2).sum(axis=1)))]))
    return out


def snapped(context, mouse, alt, ctrl, keep):
    """(point, what) with Alias' snapping keys: Alt grid, Ctrl point, Ctrl+Alt curve. what "": nothing to snap to."""
    from . import viewmath as view3d_utils
    from .curves import snap
    out = {o.name for o in context.visible_objects if not keep(o)}
    p, what = snap(context, context.region, context.region_data, mouse, alt, ctrl, exclude=out,
                   spacing=context.scene.surfcore_curve.grid_spacing)
    if ctrl and not alt:
        best = [(Vector(p), what)] if what else []
        best += [(q, "point") for q in _corners_near(context, mouse, keep)]
        far = []
        for q, w in best:
            s = view3d_utils.location_3d_to_region_2d(context.region, context.region_data, q)
            far.append(((s - Vector(mouse)).length if s is not None else math.inf, w))
        if best:
            i = min(range(len(best)), key=lambda i: far[i][0])
            return best[i]
    return Vector(p), what


# --------------------------------------------------------------------------- the step in the view

KEYS = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6", 'SEVEN': "7", 'EIGHT': "8", 'NINE': "9",
        'PERIOD': ".", 'MINUS': "-", 'COMMA': ",", 'SPACE': " ", 'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-", 'R': "r",
        **{f"NUMPAD_{i}": str(i) for i in range(10)}}
SNAPS = "   Ctrl: point  Ctrl+Alt: curve  Alt: grid"


class _Move(_Step):
    """What the two tools share: waiting for the picks, keys and buttons, the objects shown at their new place and put back. A tool gives
    FIRST (its first stage), buttons(), press(context, name), click(context, mouse, event), typed_point, remove, ask() and matrix(context)."""
    SETS = {"objects", "again", "move"}                 # options the step fills in for the run

    def start(self, context):
        self.area, self.region = _view(context)
        if bpy.app.background or self.region is None or STEP["op"] is not None:
            return self.execute(context)
        self.mesh, self.hold, self.typed, self.note = "", None, "", ""
        self.names, self.was, self.M, self.built = [], {}, None, Built()
        self.stage = "pick"
        STEP["op"] = self
        from .prompts import running
        running(self, self.stop)
        _overlay(True)
        self.take_picks(context)
        self.prompt(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def take_picks(self, context):
        from .picking import to_transform
        obs = to_transform(context)
        if obs:
            context.view_layer.update()
            self.names, self.was = [o.name for o in obs], {o.name: _state(o) for o in obs}
            self.built = Built()
            self.built.take([o.name for ob in obs for o in (ob, *ob.children_recursive)])
            self.stage = self.FIRST
            P = np.array([o.matrix_world @ Vector(c) for ob in obs for o in (ob, *ob.children_recursive) for c in o.bound_box])
            self.size = 0.15 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0       # half the side of a plane's square
        return bool(obs)

    def own(self, ob):
        """Is it one of the picked objects, or in a picked group?"""
        while ob is not None:
            if ob.name in self.was:
                return True
            ob = ob.parent
        return False

    def renamed(self, names):
        self.names, self.was = [names.get(n, n) for n in self.names], {names.get(n, n): w for n, w in self.was.items()}
        self.built.renamed(names)

    def objects_now(self):
        return [o for o in (bpy.data.objects.get(n) for n in self.names) if o is not None]

    def restore(self, context):
        for ob in self.objects_now():
            _put_back(ob, self.was[ob.name])
        self.M = None
        context.view_layer.update()

    def show(self, context):
        """The objects at the place the clicks so far give."""
        self.restore(context)
        self.note = ""
        try:
            M = self.matrix(context)
        except ValueError as e:
            self.note = str(e)
            return
        held = move(context, self.objects_now(), M)
        self.M = M
        if held:
            self.note = f"{held[0]} is held by a constraint or an animation"

    def stop(self, context):
        """Another tool was chosen, or Esc: everything back."""
        moved = self.M is not None
        self.restore(context)
        if moved:
            self.built.back()                           # (what is built from them, with what was changed on it by hand)
        self.end(context)

    def done(self, context):
        self.restore(context)
        self.end(context)
        self.objects = json.dumps(self.names)
        return self.execute(context)

    def prompt(self, context):
        if self.stage == "pick":
            text = "pick the objects to move, then Enter"
        else:
            text = (f"{self.typed}_   Enter: take it" if self.typed else self.ask()) + (f"   ({self.note})" if self.note else "")
        context.workspace.status_text_set(f"{self.bl_label}: {text}   Esc: cancel")

    def last_move(self, context):
        return len(context.scene.get(LAST, ())) == 16

    def take_last(self, context):
        self.move, self.again = json.dumps(_from_metres(context, context.scene[LAST]).ravel().tolist()), True

    def picking(self, context, event):
        """Before the objects are picked: a click adds, as in every waiting tool."""
        from . import prompts
        if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            if not self.take_picks(context):
                self.report({'INFO'}, f"{self.bl_label}: pick the objects to move first")
            self.prompt(context)
            return {'RUNNING_MODAL'}
        if prompts.ctrl_click_adds(context, event):
            return {'RUNNING_MODAL'}
        if prompts._box_pick[0] and (event.value == 'RELEASE' or event.type == 'MOUSEMOVE'):
            prompts._box_done(context)
        return {'PASS_THROUGH'}

    def modal(self, context, event):
        from .prompts import _viewport_at, stopped
        from .renames import here
        if stopped(self) or STEP["op"] is not self:
            return {'CANCELLED'}
        if not here(lambda: self.names):                                    # deleted or undone meanwhile
            self.stop(context)
            return {'CANCELLED'}
        press = event.value == 'PRESS'
        if event.type == 'ESC' and press:
            if self.typed:
                self.typed = ""
                self.prompt(context)
                return {'RUNNING_MODAL'}
            self.stop(context)
            return {'CANCELLED'}
        if self.stage == "pick":
            return self.picking(context, event)
        view = _viewport_at(context, event)
        if event.type == 'LEFTMOUSE':
            if view is None or event.alt and event.shift:                   # (the sidebar, another editor; Alias' camera keys)
                return {'PASS_THROUGH'}
            if press or event.value == 'DOUBLE_CLICK':
                return self.mouse(context, event, view)
            return {'RUNNING_MODAL'}
        if view is None or event.alt and event.shift or event.ctrl and event.shift:
            return {'PASS_THROUGH'}
        if event.type == 'RIGHTMOUSE' or event.type == 'MIDDLEMOUSE' and _mouse_tool(context):
            return {'RUNNING_MODAL'}                                        # (Move, Rotate, Scale: the buttons would move the objects)
        if not press:
            return {'PASS_THROUGH'}
        return self.key(context, event)

    def mouse(self, context, event, view):
        win, area, region = view
        m = (event.mouse_x - region.x, event.mouse_y - region.y)
        if area == self.area:
            for n, x, y, w, h in _layout_buttons(context, region, area, self.buttons()[0]):
                if x <= m[0] <= x + w and y <= m[1] <= y + h:
                    r = self.press(context, n)
                    if r is None:
                        self.prompt(context)
                        self.redraw(context)
                    return r or {'RUNNING_MODAL'}
        self.area, self.region = area, region
        self.note = ""
        with context.temp_override(window=win, area=area, region=region):
            self.click(bpy.context, m, event)
        self.prompt(context)
        self.redraw(context)
        return {'RUNNING_MODAL'}

    def key(self, context, event):
        back = event.type == 'BACK_SPACE' or event.type == 'Z' and (event.ctrl or event.oskey)
        typing = event.type in KEYS and not event.ctrl and self.stage != "ready" and not self.again and \
            (self.typed or event.type != 'SPACE' and not event.type.startswith("NUMPAD"))       # (the number pad turns the view until something is typed)
        if event.type in {'RET', 'NUMPAD_ENTER'} and self.typed or typing:
            if typing:
                self.typed += KEYS[event.type]
            else:
                self.take_typed(context)
        elif event.type in {'RET', 'NUMPAD_ENTER'}:
            return self.press(context, "Done") or {'RUNNING_MODAL'}
        elif back and self.typed:
            self.typed = self.typed[:-1]
        elif back:
            self.remove(context)
        elif len(event.type) == 1 and event.type not in "NTF" or event.type in {'DEL', 'TAB', 'SPACE'}:
            return {'RUNNING_MODAL'}                                        # (Blender's own commands would change the objects under the step)
        else:
            return {'PASS_THROUGH'}
        self.prompt(context)
        self.redraw(context)
        return {'RUNNING_MODAL'}

    def take_typed(self, context):
        from .curves import _parse_point
        text, self.typed, self.note = self.typed, "", ""
        try:
            self.typed_point(context, Vector(_parse_point(text, self.last_point())))
        except ValueError as e:
            self.note = str(e)

    def redraw(self, context):
        from .poi import redraw
        redraw()

    # drawing
    def spot(self, sh, p, colour, text=""):
        import blf
        from gpu_extras.batch import batch_for_shader
        from . import viewmath as view3d_utils
        q = view3d_utils.location_3d_to_region_2d(bpy.context.region, bpy.context.region_data, Vector(p))
        if q is None:
            return
        scale = bpy.context.preferences.system.ui_scale
        r = 3.5 * scale
        b = batch_for_shader(sh, 'TRI_FAN', {"pos": [(q[0] - r, q[1] - r), (q[0] + r, q[1] - r), (q[0] + r, q[1] + r), (q[0] - r, q[1] + r)]})
        sh.bind()
        sh.uniform_float("color", colour)
        b.draw(sh)
        if text:
            blf.size(0, 12 * scale)
            blf.position(0, q[0] + 7 * scale, q[1] + 5 * scale, 0)
            blf.color(0, *colour)
            blf.draw(0, text)

    def lines(self, pairs, colour):
        import gpu
        from gpu_extras.batch import batch_for_shader
        if not pairs or bpy.context.region is None:
            return
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        sh.uniform_float("viewportSize", (bpy.context.region.width, bpy.context.region.height))
        sh.uniform_float("lineWidth", 2.0)
        sh.uniform_float("color", colour)
        batch_for_shader(sh, 'LINES', {"pos": [tuple(p) for p in pairs]}).draw(sh)


def _mouse_tool(context):
    try:
        tool = context.workspace.tools.from_space_view3d_mode('OBJECT', create=False)
    except (AttributeError, RuntimeError):
        return False
    return tool is not None and tool.idname in {f"surfcore.{t}_tool" for t in ("move", "rotate", "scale", "scale_np")}


def _to_metres(context, M):
    from .units import to_metres
    return [to_metres(x, context.scene) if i in (3, 7, 11) else x for i, x in enumerate(np.asarray(M, dtype=np.float64).ravel().tolist())]


def _from_metres(context, flat):
    from .units import to_units
    return np.array([to_units(x, context.scene) if i in (3, 7, 11) else x for i, x in enumerate(flat)], dtype=np.float64).reshape(4, 4)


def _run(op, context):
    """The move done for good: on the objects named in op.objects (else the picked ones), or on copies. None: nothing done."""
    from .picking import to_transform
    context.view_layer.update()                         # (stale after the options window's undo)
    names = json.loads(op.objects) if op.objects else [o.name for o in to_transform(context)]
    obs = [o for o in (bpy.data.objects.get(n) for n in names) if o is not None]
    if not obs:
        op.report({'INFO'}, f"{op.bl_label}: pick the objects to move")
        return None
    try:
        M = op.matrix(context)
    except ValueError as e:
        op.report({'INFO'}, f"{op.bl_label}: {e}")
        return None
    op.objects = json.dumps(names)
    if op.keep_original:
        from .arrays import _transform_input_points, duplicate
        obs = [duplicate(o) for o in obs]
        for o in obs:
            _transform_input_points(o, M)
    held = move(context, obs, M)
    if held:
        op.report({'WARNING'}, f"{op.bl_label}: {', '.join(held)} held by a constraint, a driver or an animation")
    if len(held) == len(obs):
        for o in [x for c in obs for x in (*c.children_recursive, c)] if op.keep_original else ():
            bpy.data.objects.remove(o)
        return None
    context.scene[LAST] = _to_metres(context, M)
    return M, len(obs) - len(held)


def _said(M):
    """The turn of a move in words."""
    R = M[:3, :3]
    f = float(np.cbrt(np.linalg.det(R)))
    s = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / (2.0 * f)
    a = math.degrees(math.atan2(float(np.linalg.norm(s)), (float(np.trace(R)) / f - 1.0) / 2.0))
    return f"turned {a:.4g} degrees" + (f", scaled {f:.6g}" if abs(f - 1.0) > 1e-9 else "")


OBJECTS = {"options": {'HIDDEN', 'SKIP_SAVE'}}


class SURFCORE_OT_two_planes(_Move, bpy.types.Operator):
    """2 Planes: move the picked objects so that a plane on them comes to lie in a target plane. Click the start plane, then the target
    plane: a surface or mesh (tangent there), a planar curve, a construction plane, or three snapped points (Ctrl). Not an Alias tool"""
    bl_idname = "surfcore.two_planes"
    bl_label = "2 Planes"
    bl_options = {'REGISTER', 'UNDO'}
    FIRST = "start"
    WAYS = {"Point": "POINT", "Axes": "AXES", "Shortest": "SHORTEST"}

    way: EnumProperty(name="Fit", default="POINT", options={'SKIP_SAVE'}, items=[
        ("POINT", "Point", "The start point comes onto the target point, the planes together, with the smallest turn"),
        ("AXES", "Axes", "Point onto point, normal onto normal and X direction onto X direction (construction planes, three points)"),
        ("SHORTEST", "Shortest", "Only the planes come together: the objects turn about the line in which the planes cross, or move along "
                                 "the normal when they are parallel")])
    flip: BoolProperty(name="Flip", default=False, options={'SKIP_SAVE'}, description="The other side of the objects against the target plane (a half turn)")
    offset: FloatProperty(name="Offset", default=0.0, unit='LENGTH', description="Distance from the target plane, along its normal")
    rotation: FloatProperty(name="Rotation", default=0.0, options={'SKIP_SAVE'}, description="Turn in the target plane about the target point (degrees)")
    inverse: BoolProperty(name="Inverse", default=False, options={'SKIP_SAVE'}, description="The opposite move: from the target plane to the start plane")
    keep_original: BoolProperty(name="Keep Original", default=False, description="Move a copy; the objects stay where they are")
    start_point: FloatVectorProperty(name="Start Point", size=3, subtype='TRANSLATION', unit='LENGTH', options={'SKIP_SAVE'})
    start_normal: FloatVectorProperty(name="Start Normal", size=3, subtype='XYZ', options={'SKIP_SAVE'})
    start_axis: FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    target_point: FloatVectorProperty(name="Target Point", size=3, subtype='TRANSLATION', unit='LENGTH', options={'SKIP_SAVE'})
    target_normal: FloatVectorProperty(name="Target Normal", size=3, subtype='XYZ', options={'SKIP_SAVE'})
    target_axis: FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    objects: StringProperty(default="", **OBJECTS)
    again: BoolProperty(default=False, **OBJECTS)       # the last move once more (`move`), without planes
    move: StringProperty(default="", **OBJECTS)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        given = any(self.start_normal) and any(self.target_normal)
        if not self.again:
            col.prop(self, "way")
            for n in ("flip", "offset", "rotation"):
                col.prop(self, n)
        col.prop(self, "inverse")
        col.prop(self, "keep_original")
        if given and not self.again:
            for n in ("start_point", "start_normal", "target_point", "target_normal"):
                col.column().prop(self, n)

    def matrix(self, context):
        if self.again:
            M = np.array(json.loads(self.move), dtype=np.float64).reshape(4, 4)
            return np.linalg.inv(M) if self.inverse else M
        if not any(self.start_normal) or not any(self.target_normal):
            raise ValueError("click the start plane and the target plane")
        return two_planes((self.start_point, self.start_normal, self.start_axis), (self.target_point, self.target_normal, self.target_axis),
                          self.way, self.flip, self.offset, self.rotation, self.inverse)

    def execute(self, context):
        got = _run(self, context)
        if got is None:
            return {'CANCELLED'}
        self.report({'INFO'}, f"2 Planes: {got[1]} object(s) {'copied and ' if self.keep_original else ''}moved, {_said(got[0])}")
        return {'FINISHED'}

    def invoke(self, context, event):
        from .units import filled
        if filled(self, "offset"):                      # (an offset belongs to one result)
            self.offset = 0.0
        self.pts, self.axes, self.said = [], {}, {}
        self.chosen = self.properties.is_property_set("way")
        return self.start(context)

    def modal(self, context, event):
        return _Move.modal(self, context, event)

    # the step
    def ask(self):
        if self.stage == "ready":
            return ("the last move again" if self.again else "planes picked") + "; choose how they fit, Enter: done   Backspace: another target"
        n = len(self.pts)
        side = "start plane on the objects" if self.stage == "start" else "target plane"
        if n:
            return f"{side}: snap {('', 'a point in the X direction', 'a third point of the plane')[n]}" + SNAPS
        return f"click the {side} (surface, mesh, curve, construction plane), or snap three points" + SNAPS

    def buttons(self):
        if self.stage == "pick":
            return [], set()
        if self.stage != "ready":
            last = ["Same Move"] if self.stage == "start" and self.last_move(bpy.context) else []
            return last + ["Construction Plane"], set()
        on = {n for n, v in (("Flip", self.flip), ("Inverse", self.inverse), ("Keep Original", self.keep_original)) if v} | {"Done"}
        if self.again:
            return ["Inverse", "Keep Original", "Done"], on
        on |= {n for n, v in self.WAYS.items() if v == self.way}
        return ["Start Plane", "Target Plane", *self.WAYS, "Flip", "Inverse", "Keep Original", "Done"], on

    def press(self, context, name):
        self.note = ""
        if name == "Done":
            if self.stage == "ready" and self.M is not None:
                return self.done(context)
            self.report({'INFO'}, f"2 Planes: {self.ask()}")
            return None
        if name in {"Start Plane", "Target Plane"}:
            self.restore(context)
            self.stage, self.pts = name.split()[0].lower(), []
            setattr(self, self.stage + "_normal", (0.0, 0.0, 0.0))
            return None
        if name == "Construction Plane":
            from .evaluate import CPLANE_KEY
            M = np.array(context.scene.get(CPLANE_KEY, np.eye(4).ravel()), dtype=np.float64).reshape(4, 4)
            self.plane(context, M[:3, 3], M[:3, 2], M[:3, 0], True, "construction plane" if CPLANE_KEY in context.scene else "ground plane")
            return None
        if name == "Same Move":
            self.take_last(context)
            self.stage = "ready"
        elif name in self.WAYS:
            self.way, self.chosen = self.WAYS[name], True
        else:
            key = name.lower().replace(" ", "_")
            setattr(self, key, not getattr(self, key))
            if key == "keep_original":
                return None
        self.show(context)
        return None

    def plane(self, context, p, n, x, axes, what):
        """The plane of this stage is known: on to the next."""
        s = self.stage
        try:
            n = _unit(n)
        except ValueError:
            self.note = "nothing with a plane there"    # (a curve's end where its CVs lie on one spot)
            return
        for k, v in (("point", p), ("normal", n), ("axis", x if x is not None else (0.0, 0.0, 0.0))):
            setattr(self, f"{s}_{k}", tuple(float(q) for q in v))
        self.axes[s], self.said[s], self.pts = axes, what, []
        self.stage = "ready" if any(self.start_normal) and any(self.target_normal) else "target" if s == "start" else "start"
        if self.stage == "ready":
            if not self.chosen:                         # both have an X direction of their own: use it
                self.way = "AXES" if all(self.axes.get(k) for k in ("start", "target")) else "POINT"
            self.show(context)

    def click(self, context, mouse, event):
        if self.stage == "ready":
            return
        keep = (lambda o: o is not None)
        if event.ctrl or event.alt:
            p, what = snapped(context, mouse, event.alt, event.ctrl, keep)
            if not what:
                self.note = "nothing to snap to there"
                return
            self.typed_point(context, p)
            return
        if self.pts:
            self.note = "hold Ctrl to snap the plane's next point, Backspace takes the last one back"
            return
        got = under(context, mouse, keep)
        if got is None or got.get("n") is None:
            self.note = "nothing with a plane there"
            return
        self.plane(context, got["p"], got["n"], got.get("x"), got["axes"], got["what"])

    def typed_point(self, context, p):
        if self.stage == "ready":
            return
        P = [np.array(q, dtype=np.float64) for q in (*self.pts, p)]
        size = max(float(np.abs(q).max()) for q in P)
        if len(P) == 2 and np.linalg.norm(P[1] - P[0]) <= 1e-6 * size:
            self.note = "that is the first point again"
            return
        if len(P) == 3:
            n = np.cross(P[1] - P[0], P[2] - P[0])
            if np.linalg.norm(n) <= 1e-6 * np.linalg.norm(P[1] - P[0]) * max(np.linalg.norm(P[2] - P[0]), size * 1e-6):
                self.note = "the three points lie in a line"
                return
            self.plane(context, P[0], n, P[1] - P[0], True, "3 points")
            return
        self.pts.append(Vector(p))

    def last_point(self):
        return self.pts[-1] if self.pts else None

    def remove(self, context):
        if self.pts:
            self.pts.pop()
        elif self.again:
            self.again, self.inverse, self.stage = False, False, "start"
            self.restore(context)
        elif self.stage == "ready":
            self.press(context, "Target Plane")
        elif self.stage == "target":
            self.press(context, "Start Plane")

    def draw_3d(self):
        if self.stage == "pick":
            return
        r = self.size
        for s, colour in (("start", START), ("target", TARGET)):
            n = getattr(self, s + "_normal")
            if not any(n) or s == "start" and self.M is not None:
                continue
            p, F = np.array(getattr(self, s + "_point")), frame(n, getattr(self, s + "_axis"))
            c = [p + r * (a * F[:, 0] + b * F[:, 1]) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            self.lines([q for i in range(4) for q in (c[i], c[(i + 1) % 4])] + [p, p + 0.7 * r * F[:, 2]], colour)
            if self.axes.get(s):
                self.lines([p, p + 0.7 * r * F[:, 0]], (1.0, 0.3, 0.3, 1.0))

    def draw_2d(self, sh):
        for s, colour, name in (("start", START, "Start"), ("target", TARGET, "Target")):
            if any(getattr(self, s + "_normal")) and not (s == "start" and self.M is not None):
                self.spot(sh, getattr(self, s + "_point"), colour, f"{name}: {self.said.get(s, '')}")
        for i, p in enumerate(self.pts):
            self.spot(sh, p, START if self.stage == "start" else TARGET, str(i + 1))


class SURFCORE_OT_adjust(_Move, bpy.types.Operator):
    """Adjust: move the picked objects by pairs of points, a point on them and where it should go. One pair moves, more also turn and, if
    wanted, scale; with more pairs than needed the best fit, with what is left at each pair. Not an Alias tool"""
    bl_idname = "surfcore.adjust"
    bl_label = "Adjust"
    bl_options = {'REGISTER', 'UNDO'}
    FIRST = "from"
    MODES = {"Move": "MOVE", "Rotate": "ROTATE", "Scale": "SCALE"}

    mode: EnumProperty(name="Mode", default="ROTATE", items=[
        ("MOVE", "Move", "Only move"),
        ("ROTATE", "Move + Rotate", "Move, and turn from two pairs on"),
        ("SCALE", "Move + Rotate + Scale", "Also one scale for all directions, from two pairs on")])
    fit: EnumProperty(name="Deviation", default="SHARED", items=[
        ("SHARED", "Shared", "What does not fit is shared by all pairs (least squares)"),
        ("FIRST", "First Pair Exact", "The first point comes exactly onto its target, the others as near as they get")])
    keep_original: BoolProperty(name="Keep Original", default=False, description="Move a copy; the objects stay where they are")
    pairs: StringProperty(default="", description='{"from": [[x, y, z], ...], "to": [...]} in scene units', **OBJECTS)
    objects: StringProperty(default="", **OBJECTS)
    again: BoolProperty(default=False, **OBJECTS)
    move: StringProperty(default="", **OBJECTS)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        if not self.again:
            col.prop(self, "mode")
            col.prop(self, "fit")
        col.prop(self, "keep_original")
        for i, d in enumerate(self.left(context)):
            col.label(text=f"Pair {i + 1}: {d:.4g} mm left")

    def points(self):
        q = json.loads(self.pairs) if self.pairs else {"from": [], "to": []}
        n = min(len(q["from"]), len(q["to"]))
        return q["from"][:n], q["to"][:n]

    def matrix(self, context):
        if self.again:
            return np.array(json.loads(self.move), dtype=np.float64).reshape(4, 4)
        return fit_pairs(*self.points(), self.mode, self.fit)

    def left(self, context):
        """What is left at each pair, in mm."""
        from .units import mm_per_unit
        if self.again or not self.pairs:
            return []
        try:
            A, B = self.points()
            return (np.linalg.norm(apply(self.matrix(context), A) - np.asarray(B), axis=1) * mm_per_unit(context.scene)).tolist()
        except ValueError:
            return []

    def execute(self, context):
        got = _run(self, context)
        if got is None:
            return {'CANCELLED'}
        d = self.left(context)
        text = f", {len(d)} pair(s), largest deviation {max(d):.4g} mm, mean {sum(d) / len(d):.4g} mm" if d else ""
        self.report({'INFO'}, f"Adjust: {got[1]} object(s) {'copied and ' if self.keep_original else ''}moved, {_said(got[0])}{text}")
        return {'FINISHED'}

    def invoke(self, context, event):
        self.A, self.B = [], []
        return self.start(context)

    def modal(self, context, event):
        return _Move.modal(self, context, event)

    # the step
    def ask(self):
        if self.again:
            return "the last move again; Enter: done   Backspace: back to the points"
        n, d = len(self.B), self.left(bpy.context)
        have = f"   Enter: done, {n} pair(s), largest deviation {max(d):.4g} mm" if d else ""
        if self.stage == "to":
            return f"click where point {n + 1} should go (or type x y z)" + SNAPS + have
        return f"click point {n + 1} on the objects" + SNAPS + have

    def buttons(self):
        if self.stage == "pick":
            return [], set()
        on = {n for n, v in self.MODES.items() if v == self.mode} | ({"First Pair Exact"} if self.fit == "FIRST" else set()) | \
            ({"Keep Original"} if self.keep_original else set())
        if self.again:
            return ["Keep Original", "Done"], on | {"Done"}
        last = ["Same Move"] if not self.A and self.last_move(bpy.context) else []
        return last + [*self.MODES, "First Pair Exact", "Keep Original", "Remove Last", "Done"], on | ({"Done"} if self.B else set())

    def press(self, context, name):
        self.note = ""
        if name == "Done":
            if self.M is not None:
                return self.done(context)
            self.report({'INFO'}, f"Adjust: {self.ask()}")
            return None
        if name == "Remove Last":
            self.remove(context)
            return None
        if name == "Keep Original":
            self.keep_original = not self.keep_original
            return None
        if name == "Same Move":
            self.take_last(context)
        elif name == "First Pair Exact":
            self.fit = "SHARED" if self.fit == "FIRST" else "FIRST"
        else:
            self.mode = self.MODES[name]
        if self.again or self.B:
            self.show(context)
        return None

    def click(self, context, mouse, event):
        if self.again:
            return
        own = self.stage == "from"
        keep = (lambda o: self.own(o)) if own else (lambda o: o is not None and not self.own(o))      # (a target is never on the objects)
        if event.ctrl or event.alt:
            p, what = snapped(context, mouse, event.alt, event.ctrl, keep)
            if not what:
                self.note = "nothing to snap to there"
                return
        else:
            got = under(context, mouse, keep)
            if got is None and own:
                self.note = "click on the picked objects"
                return
            p = got["p"] if got is not None else snapped(context, mouse, False, False, keep)[0]
        self.typed_point(context, p)

    def typed_point(self, context, p):
        if self.again:
            return
        if self.stage == "from":                        # clicked on the objects where they are shown: back to where they were
            q = np.array(p, dtype=np.float64)
            self.A.append((q if self.M is None else apply(np.linalg.inv(self.M), q)).tolist())
            self.stage = "to"
            return
        self.B.append([float(x) for x in p])
        self.stage = "from"
        self.refresh(context)

    def refresh(self, context):
        self.pairs = json.dumps({"from": self.A[:len(self.B)], "to": self.B})
        if self.B:
            self.show(context)
        else:
            self.restore(context)

    def last_point(self):
        P = self.A if self.stage == "to" else self.B
        return (self.shown_at(P[-1]) if self.stage == "to" else P[-1]) if P else None

    def shown_at(self, a):
        return a if self.M is None else apply(self.M, a).tolist()

    def remove(self, context):
        if self.again:
            self.again = False
            self.restore(context)
        elif self.stage == "to":
            self.A.pop()
            self.stage = "from"
        elif self.B:
            self.B.pop()
            self.stage = "to"
            self.refresh(context)

    def draw_3d(self):
        if self.stage == "pick" or self.again:
            return
        self.lines([q for a, b in zip(self.A, self.B) for q in (self.shown_at(a), b)], LEFT)

    def draw_2d(self, sh):
        if self.stage == "pick" or self.again:
            return
        d = self.left(bpy.context)
        for i, a in enumerate(self.A):
            self.spot(sh, self.shown_at(a), START, "" if i < len(self.B) else str(i + 1))
        for i, b in enumerate(self.B):
            self.spot(sh, b, TARGET, f"{i + 1}" + (f"   {d[i]:.3g} mm" if i < len(d) and d[i] > 1e-3 else ""))


CLASSES = (SURFCORE_OT_two_planes, SURFCORE_OT_adjust)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
