# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' camera navigation (Shift+Alt + mouse) with its Mouse Button Mapping preference.

Alias 2027.1, Preferences > General Preferences > Navigation > Mouse Button Mapping > Navigate, measured
2026-12-13 (alias_check/NAVIGATE_2027.md), Shift+Alt held:
  Azimuth/Twist: left horizontal turns about the camera's own up axis, left vertical about its right axis;
                 right horizontal twists (rolls about the view axis, the eye fixed), right vertical dollies.
  Tumble/Zoom:   left horizontal turns about world Z (the up axis), left vertical about the camera's right
                 axis; right dollies both ways (right / up = in, left / down = out).
  Middle tracks in both.
Rates: 180 deg per view width (horizontal) and per view height (vertical) for the turns (Alias: 15.7 deg and
25.8 deg for 200 px in its 2300 x 1400 px view), the twist 0.141 deg per pixel.
Measured 2026-12-17:
  turns go about the point looked at (the last Look At), also after a dolly or a track has moved the view;
  the dolly in perspective moves eye and view 0.004 x D per pixel, D = the distance at that Look At: it does not slow down near
  the model and goes through it;
  an orthographic view zooms about its centre, its width times 1 + 0.005 per pixel of each mouse step.
Here the point looked at is where the view was put last by something else than these tools or a track (Look At, View Selected,
the numpad, the wheel): `look` compares the view with how it was left. Blender's view distance ends at that point's depth, but
not nearer than a tenth of D (it cannot lie behind the eye).
The track (Shift+Alt+middle) moves eye and view in the view plane by 1.5 x D over the view's whole width and as much over its whole height,
however near the model is. In an orthographic view it follows the cursor across, and moves 0.46875 of the view's width over its height
(Alias' Top window, seen in one window shape only). The point looked at and D stay as they are.
The preference Dolly and Track = "Slower near the model" (Surfcore's own, not Alias) makes the distance to that point e times smaller
per 150 px in perspective views: ever smaller steps that never reach it; the track then keeps what lies at that point's depth under the
cursor.
Orthographic views tumble, twist and dolly the same way and stay orthographic (user request 2026-12-13; a Top /
Front / Side view becomes a user view, as after Blender's own rotate); in an orthographic view the dolly zooms.
Camera views keep Blender's own rotate / zoom.
Measured 2026-12-23, with a Point of Interest (poi.py: a Shift+Alt+left or right click on geometry): the view turns about it, also after a
track; the dolly in perspective moves the eye on its line to the point, which stays where it is on the screen: the distance times
1 + (0.01605 per pixel + 0.0004) of each mouse step (- for in), so it never gets past the point; an orthographic view zooms about it at
the usual rate. Its settings from Alias' help, not measured (poi.py): None: turns about the scene's origin, dolly and zoom to the mouse; Dynamic: turns
about the point, no Dolly to Point; Dolly to Mouse: the dolly goes along the line of sight under the cursor (where the drag began, at the
usual rate along the view's axis), Dolly to Point first when the point is there. Allow Axis Constrained Tumble (on, as in Alias): from the
help's text, its thresholds are Surfcore's own (`Constraint`). The track over the whole view was 0.28 to 0.43 of the distance to the point in five recordings (no rule found): TRACK_POI.
"""

import math

import bpy
from mathutils import Quaternion, Vector

from . import poi
from . import viewmath as view3d_utils

TWIST_DEG_PER_PX = 28.21 / 200.0
DOLLY_PER_PX = 0.004                # of the distance at the last Look At
SLOWING_PX = 150.0                  # "Slower near the model": e times nearer for so many pixels
ZOOM_PER_PX = 0.005                 # orthographic: of the view's width, for every mouse step
TRACK = 1.5                         # of the distance at the last Look At, for a drag over the whole view
TRACK_UP = 0.46875                  # orthographic: of the view's width, for a drag over the view's whole height
NEAREST = 0.1                       # Blender's view distance is at least this part of that distance
DOLLY_POI, DOLLY_POI_STEP = 0.016052, 0.0004        # to the Point of Interest: of the distance, for a pixel and for a mouse step
POI_STEP_PX = 10.0                  # longer mouse steps count as several (Alias recorded for 2, 5 and 10 px)
CLOSEST = 1e-4                      # the dolly stops at this part of the distance the view had at the point
TRACK_POI = 0.35                    # of the distance to the Point of Interest, for a drag over the whole view
CLICK_PX = 3                        # moved less: a click, not a drag
# Axis Constrained Tumble; Alias' help gives no numbers, so these are Surfcore's own, for each step of Constraint Sensitivity (Alias' default: 3)
CONSTRAIN_AFTER_PX = 10.0           # the first so many pixels of a drag say whether it is constrained
CONSTRAIN_DEG = 4.0                 # constrained when they lie within so many degrees x sensitivity of level or upright
CONSTRAIN_LEAVE_PX = 10.0           # free again when the mouse goes so many pixels x sensitivity aside
_looks = {}                         # view -> {"pivot", "size": the point looked at and its distance, "left": the view as left}


def mode(context):
    try:
        return context.preferences.addons[__package__].preferences.navigate
    except (KeyError, AttributeError):
        return "AZIMUTH_TWIST"


def slowing(context):
    """The preference Dolly and Track is "Slower near the model"."""
    try:
        return context.preferences.addons[__package__].preferences.dolly == "SLOWING"
    except (KeyError, AttributeError):
        return False


def tumble(q, dx, dy, width, height, nav):
    """The view rotation after a Shift+Alt+left drag of dx, dy pixels (y up, Blender's events)."""
    q = Quaternion(q)
    right = q @ Vector((1.0, 0.0, 0.0))
    up = q @ Vector((0.0, 1.0, 0.0))
    h = math.radians(180.0 * dx / max(width, 1))
    v = math.radians(180.0 * dy / max(height, 1))
    axis = up if nav == "AZIMUTH_TWIST" else Vector((0.0, 0.0, 1.0))
    r = Quaternion(axis, -h) @ Quaternion(right, v)
    return (r @ q).normalized()


class Constraint:
    """Allow Axis Constrained Tumble (Alias' preference): a tumble that begins level or upright turns about one axis only until the mouse goes
    clearly aside; then it is free for the rest of the drag. step(dx, dy): the pixels to tumble by for a mouse step of dx, dy pixels."""

    def __init__(self, sensitivity):
        self.sens = sensitivity
        self.way = None if sensitivity else "FREE"      # None: not decided yet; 0 / 1: only dx / dy counts; "FREE"
        self.sum = [0.0, 0.0]
        self.used = [0.0, 0.0]
        self.aside = 0.0

    def _spread(self):
        return math.tan(math.radians(min(CONSTRAIN_DEG * self.sens, 44.0)))

    def step(self, dx, dy):
        if self.way == "FREE":
            return dx, dy
        d = (dx, dy)
        if self.way is None:
            self.sum = [a + b for a, b in zip(self.sum, d)]
            m = 0 if abs(self.sum[0]) >= abs(self.sum[1]) else 1
            if math.hypot(*self.sum) >= CONSTRAIN_AFTER_PX:
                self.way = m if abs(self.sum[1 - m]) <= self._spread() * abs(self.sum[m]) else "FREE"
            want = list(self.sum)                       # (the smaller part waits until it is decided)
            if self.way != "FREE":
                want[1 - m] = 0.0
            out = [a - b for a, b in zip(want, self.used)]
            self.used = want
            return tuple(out)
        # aside counts what the mouse goes beyond the spread, so that a long drag that is a little slanted stays constrained
        along, over = abs(d[self.way]) * self._spread(), self.aside + d[1 - self.way]
        self.aside = math.copysign(max(abs(over) - along, 0.0), over)
        if abs(self.aside) > CONSTRAIN_LEAVE_PX * self.sens:
            self.way = "FREE"                           # (from here on: what was not turned so far stays so, the view does not jump)
        return (d[0], 0.0) if self.way == 0 else (0.0, d[1]) if self.way == 1 else d


def constraint(context):
    """The Constraint of a new tumble, by the preferences."""
    try:
        p = context.preferences.addons[__package__].preferences
        return Constraint(p.tumble_sensitivity if p.constrain_tumble else 0)
    except (KeyError, AttributeError):
        return Constraint(3)


def twist(q, dx):
    """The view rotation after a twist of dx pixels: a roll about the view axis (right = clockwise camera)."""
    q = Quaternion(q)
    back = q @ Vector((0.0, 0.0, 1.0))
    return (Quaternion(back, -math.radians(TWIST_DEG_PER_PX * dx)) @ q).normalized()


def dolly_amount(dx, dy, nav):
    """Pixels of dolly (positive = in) for a Shift+Alt+right drag."""
    return dy if nav == "AZIMUTH_TWIST" else dx + dy


def _as_is(rv3d):
    return rv3d.view_location.copy(), rv3d.view_rotation.copy(), rv3d.view_distance


def look(rv3d):
    """The view's {"pivot", "size"}: as before when the view was only tracked since, else the point and distance it has now."""
    at = _as_is(rv3d)
    s = _looks.get(rv3d.as_pointer())
    if s is not None:
        (p0, q0, d0), (p1, q1, d1) = s["left"], at
        along = (p1 - p0).dot(q1 @ Vector((0.0, 0.0, 1.0)))
        if abs(q0.dot(q1)) < 1.0 - 1e-6 or abs(d1 - d0) > 1e-5 * d0 or abs(along) > 1e-4 * d0:
            s = None
    if s is None:
        s = _looks[rv3d.as_pointer()] = {"pivot": at[0], "size": at[2]}
    s["left"], s["poi"] = at, poi.point()
    return s


def about(s):
    """The point the view turns about: the Point of Interest, else the point looked at (Point of Interest None: the scene's origin)."""
    if s.get("none"):
        return Vector((0.0, 0.0, 0.0))
    return s["pivot"] if s.get("poi") is None else s["poi"]


def focus(s, rv3d, mouse):
    """What the next drag's dolly goes to, by the preferences: s["at"] = "POINT", "VIEW" (along its axis) or "MOUSE" (s["ray"], a point of the
    view plane under the mouse). mouse(): (region, its pixel there)."""
    kind = poi.setting("poi_mode")
    s["none"] = kind == "NONE"
    if s.get("poi") is not None and kind == "PERSISTENT" and poi.setting("dolly_to_point"):
        s["at"] = "POINT"
    elif kind == "NONE" or poi.setting("dolly_to_mouse"):
        s["at"], s["ray"] = "MOUSE", _in_view(rv3d, *mouse())
    else:
        s["at"] = "VIEW"
    return s


def _in_view(rv3d, region, mouse):
    """The point under the mouse in the view's own axes, over the distance to the view plane it lies in (perspective: x, y at depth 1)."""
    p = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, rv3d.view_location) - rv3d.view_location
    p = rv3d.view_rotation.inverted() @ Vector(p)
    return Vector((p.x, p.y)) / rv3d.view_distance


def sit(rv3d):
    """The same perspective view with Blender's view distance ending at the Point of Interest's depth."""
    p = poi.point()
    if p is None or not rv3d.is_perspective:
        return
    ahead = rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))
    _aim(rv3d, rv3d.view_location - ahead * rv3d.view_distance, p)


def _aim(rv3d, eye, p):
    """Eye there, the view's direction kept, the view distance ending at the depth of p (at least a tenth of its distance)."""
    ahead = rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))
    depth = max((p - eye).dot(ahead), NEAREST * (p - eye).length, 1e-6)
    rv3d.view_location, rv3d.view_distance = eye + ahead * depth, depth


def to_point(amount):
    """What a mouse step of amount pixels (positive = in) makes of the distance to the Point of Interest."""
    n = max(math.ceil(abs(amount) / POI_STEP_PX), 1)
    return (1.0 - math.copysign(DOLLY_POI * abs(amount) / n + DOLLY_POI_STEP, amount)) ** n if amount else 1.0


def forget(rv3d):
    """The next navigation starts from a new Look At."""
    _looks.pop(rv3d.as_pointer(), None)


def turn(rv3d, q, pivot):
    """The view turned to the rotation q about the point pivot."""
    r = q @ rv3d.view_rotation.inverted()
    rv3d.view_location = pivot + r @ (rv3d.view_location - pivot)
    rv3d.view_rotation = q


def dolly(rv3d, amount, s, slow=False):
    """The view moved amount pixels in (perspective: along its axis, else its zoom); s: its `look`; slow: see `slowing`."""
    p, at = s.get("poi"), s.get("at", "POINT")
    if at != "POINT":
        p = None
    if at == "MOUSE":
        if not rv3d.is_perspective or slow:
            p = rv3d.view_location + rv3d.view_rotation @ Vector((*(s["ray"] * rv3d.view_distance), 0.0))
        else:                                       # eye and view aside, so that the eye moves along the line of sight there
            rv3d.view_location = rv3d.view_location + rv3d.view_rotation @ Vector((*(s["ray"] * DOLLY_PER_PX * s["size"] * amount), 0.0))
    if not rv3d.is_perspective:
        f = max(1.0 - ZOOM_PER_PX * amount, 0.1)
        rv3d.view_distance = s["size"] = rv3d.view_distance * f
        if p is not None:
            rv3d.view_location = p + (rv3d.view_location - p) * f
        return
    if p is not None:
        eye = rv3d.view_location + rv3d.view_rotation @ Vector((0.0, 0.0, rv3d.view_distance))
        f = math.exp(-amount / SLOWING_PX) if slow else to_point(amount)
        if f < 1.0:                                 # (never onto the point: there is no way back from there)
            f = max(f, min(CLOSEST * s["size"] / max((eye - p).length, 1e-30), 1.0))
        _aim(rv3d, p + (eye - p) * f, p)
        return
    if slow:
        rv3d.view_distance *= math.exp(-amount / SLOWING_PX)
        return
    ahead = rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))
    eye = rv3d.view_location + ahead * (DOLLY_PER_PX * s["size"] * amount - rv3d.view_distance)
    depth = max((s["pivot"] - eye).dot(ahead), NEAREST * s["size"])
    rv3d.view_location, rv3d.view_distance = eye + ahead * depth, depth


def track(rv3d, dx, dy, width, height, s, slow=False):
    """The view moved in its plane for a drag of dx, dy pixels (y up) in a region of width x height; s, slow: as in `dolly`."""
    span = 2.0 / abs(rv3d.window_matrix[0][0])           # the view's width; in perspective at depth 1
    if slow:
        a = b = span * (rv3d.view_distance if rv3d.is_perspective else 1.0) / width
    elif rv3d.is_perspective and s.get("poi") is not None:
        eye = rv3d.view_location + rv3d.view_rotation @ Vector((0.0, 0.0, rv3d.view_distance))
        a = TRACK_POI * (eye - s["poi"]).length / width
        b = a * width / height
    elif rv3d.is_perspective:
        a, b = TRACK * s["size"] / width, TRACK * s["size"] / height
    else:
        a, b = span / width, TRACK_UP * span / height
    rv3d.view_location = rv3d.view_location - rv3d.view_rotation @ Vector((dx * a, dy * b, 0.0))


def _orbitable(context):
    """Perspective and orthographic views; not a camera view, nor one locked in a Quad View (Blender moves those together)."""
    rv3d = context.region_data
    return rv3d is not None and rv3d.view_perspective != 'CAMERA' and not rv3d.lock_rotation


def _leave_side_view(rv3d):
    """A turned Top / Front / Side view is a user view (Blender's rotate does the same); it stays orthographic."""
    if rv3d.is_orthographic_side_view:
        rv3d.is_orthographic_side_view = False


def click(context, mouse):
    """A Shift+Alt+click: on an arrow of the jack the view looks from there, else the Point of Interest goes to the geometry there."""
    rv3d = context.region_data
    k = poi.grabbed(context.region, rv3d, mouse)
    if k in {"n", "u", "v"}:
        _leave_side_view(rv3d)
        poi.look_along(rv3d, k)
        forget(rv3d)
        context.area.tag_redraw()
    elif poi.place(context, mouse):
        poi.show(placed=True)


class _NavBase:
    bl_options = {'BLOCKING'}
    button = 'LEFTMOUSE'
    places = True                                   # a click without a drag puts the Point of Interest

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D' and context.region_data is not None

    def invoke(self, context, event):
        if not _orbitable(context):
            self.fallback()             # Blender's own modal rotate / zoom runs on by itself
            return {'FINISHED'}
        rv3d = context.region_data
        sit(rv3d)
        self.look = look(rv3d)
        self.moved = self.moves_point = False
        self.view0 = (*_as_is(rv3d), self.look["size"])
        self.side0 = rv3d.is_orthographic_side_view
        self.start = (event.mouse_x, event.mouse_y)
        self.last = self.start
        self.nav, self.slow = mode(context), slowing(context)
        focus(self.look, rv3d, lambda: (context.region, (event.mouse_region_x, event.mouse_region_y)))
        if self.look["poi"] is not None:
            poi.show()
            self.moves_point = self.places and poi.grabbed(context.region, rv3d, (event.mouse_region_x, event.mouse_region_y)) == "centre"
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        rv3d = context.region_data
        if event.type == 'MOUSEMOVE':
            if not self.moved and max(abs(event.mouse_x - self.start[0]), abs(event.mouse_y - self.start[1])) < CLICK_PX:
                return {'RUNNING_MODAL'}
            if not self.moved:
                poi.hide()
            self.moved = True
            if self.moves_point:                    # (a drag that starts on the jack's circle)
                poi.place(context, (event.mouse_region_x, event.mouse_region_y))
                return {'RUNNING_MODAL'}
            dx, dy = event.mouse_x - self.last[0], event.mouse_y - self.last[1]
            self.last = (event.mouse_x, event.mouse_y)
            self.step(context, rv3d, dx, dy)
            self.look["left"] = _as_is(rv3d)
            context.area.tag_redraw()
        elif event.type == self.button and event.value == 'RELEASE':
            if self.places and not self.moved:
                click(context, (event.mouse_region_x, event.mouse_region_y))
            return {'FINISHED'}
        elif event.type == 'ESC':
            rv3d.view_location, rv3d.view_rotation, rv3d.view_distance, self.look["size"] = self.view0
            self.look["left"] = _as_is(rv3d)
            rv3d.is_orthographic_side_view = self.side0
            context.area.tag_redraw()
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_view_tumble(_NavBase, bpy.types.Operator):
    """Tumble the view as Alias (Shift+Alt+left) about the Point of Interest (a Shift+Alt+click on a surface or curve puts it there), else
    about the point looked at: horizontal about the view's up axis (Azimuth/Twist) or world Z
    (Tumble/Zoom), vertical about the view's right axis; Settings > Navigate. A drag that begins level or upright turns about that one
    axis until the mouse goes clearly aside; Settings > Allow Axis Constrained Tumble"""
    bl_idname = "surfcore.view_tumble"
    bl_label = "Tumble"
    button = 'LEFTMOUSE'

    def fallback(self):
        return bpy.ops.view3d.rotate('INVOKE_DEFAULT')

    def step(self, context, rv3d, dx, dy):
        r = context.region
        self.constraint = getattr(self, "constraint", None) or constraint(context)      # (one for each drag)
        dx, dy = self.constraint.step(dx, dy)
        _leave_side_view(rv3d)
        turn(rv3d, tumble(rv3d.view_rotation, dx, dy, r.width, r.height, self.nav), about(self.look))


class SURFCORE_OT_view_dolly(_NavBase, bpy.types.Operator):
    """Dolly the view as Alias (Shift+Alt+right); with Navigate Azimuth/Twist a horizontal drag twists the view
    (rolls it about the view axis) and a vertical one dollies, with Tumble/Zoom both dolly; to the Point of Interest when there is one
    (a Shift+Alt+click on a surface or curve); Settings > Navigate"""
    bl_idname = "surfcore.view_dolly"
    bl_label = "Dolly / Twist"
    button = 'RIGHTMOUSE'

    def fallback(self):
        return bpy.ops.view3d.zoom('INVOKE_DEFAULT')

    def step(self, context, rv3d, dx, dy):
        if self.nav == "AZIMUTH_TWIST" and dx:
            _leave_side_view(rv3d)
            rv3d.view_rotation = twist(rv3d.view_rotation, dx)
        a = dolly_amount(dx, dy, self.nav)
        if a:
            dolly(rv3d, a, self.look, self.slow)


class SURFCORE_OT_view_track(_NavBase, bpy.types.Operator):
    """Track the view as Alias (Shift+Alt+middle): by the distance at the last Look At, however near the model is;
    Settings > Dolly and Track"""
    bl_idname = "surfcore.view_track"
    bl_label = "Track"
    button = 'MIDDLEMOUSE'
    places = False

    def fallback(self):
        return bpy.ops.view3d.move('INVOKE_DEFAULT')

    def step(self, context, rv3d, dx, dy):
        track(rv3d, dx, dy, context.region.width, context.region.height, self.look, self.slow)


def picked_box(context):
    """(lowest, highest corner) of what is seen of the picked objects, when a Surfcore object is among them; else None. Blender
    takes a cage without vertices (Controls off) for a cube of 2 units round its origin, so it frames far too much."""
    from . import DISPLAY_KEY, is_curve, is_surface
    obs = list(context.selected_objects)
    if context.mode != 'OBJECT' or not any(is_surface(o) or is_curve(o) for o in obs):
        return None
    dg, pts, own = context.evaluated_depsgraph_get(), [], set(obs)
    for o in own | {c for c in bpy.data.objects.values() if DISPLAY_KEY in c and c.parent in own}:       # (o.children: the whole file each time)
        if not o.visible_get():
            continue
        if o.type != 'MESH':
            pts.append(o.matrix_world.translation)
        elif len(o.data.vertices):
            e = o.evaluated_get(dg)
            pts += [e.matrix_world @ Vector(c) for c in (e.bound_box if len(e.data.vertices) else o.bound_box)]
    return tuple(Vector(f(p[i] for p in pts) for i in range(3)) for f in (min, max)) if pts else None


def frame(rv3d, lo, hi):
    """The view on the middle of a box, with the ball round the box just inside it (its direction stays)."""
    W, size = rv3d.window_matrix, max((hi - lo).length / 2, 1e-6)
    half = min(1.0 / abs(W[0][0]), 1.0 / abs(W[1][1]))       # perspective: the tangent of half the angle; else half the height
    if rv3d.is_perspective:
        rv3d.view_distance = size * math.sqrt(1.0 + 1.0 / half ** 2)
    else:
        rv3d.view_distance *= size / half
    rv3d.view_location = (lo + hi) / 2


class SURFCORE_OT_look_at(bpy.types.Operator):
    """Look At: frame the picked objects; the view then turns about their centre, and its dolly goes by their distance"""
    bl_idname = "surfcore.look_at"
    bl_label = "Look At"

    @classmethod
    def poll(cls, context):
        return bpy.ops.view3d.view_selected.poll()

    def execute(self, context):
        from . import nonprop
        if nonprop.look_at(context):                # (Set Non Proportional View: the ratio of its scales stays)
            return {'FINISHED'}
        rv3d = context.region_data
        poi.clear()                                 # (as Alias)
        forget(rv3d)
        box = None if rv3d.view_perspective == 'CAMERA' or rv3d.lock_rotation else picked_box(context)
        if box is None:
            return bpy.ops.view3d.view_selected('INVOKE_DEFAULT')
        frame(rv3d, *box)
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_view_tumble, SURFCORE_OT_view_dolly, SURFCORE_OT_view_track, SURFCORE_OT_look_at)


def register():
    poi.register()
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    poi.unregister()
