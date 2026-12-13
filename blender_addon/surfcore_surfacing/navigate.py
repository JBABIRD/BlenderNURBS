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
Orthographic views tumble, twist and dolly the same way and stay orthographic (user request 2026-12-13; a Top /
Front / Side view becomes a user view, as after Blender's own rotate); in an orthographic view the dolly zooms.
Camera views keep Blender's own rotate / zoom.
"""

import math

import bpy
from mathutils import Quaternion, Vector

TWIST_DEG_PER_PX = 28.21 / 200.0
DOLLY_PER_PX = 1.0 / 150.0          # the view distance shrinks by e for 150 px


def mode(context):
    try:
        return context.preferences.addons[__package__].preferences.navigate
    except (KeyError, AttributeError):
        return "AZIMUTH_TWIST"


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


def twist(q, dx):
    """The view rotation after a twist of dx pixels: a roll about the view axis (right = clockwise camera)."""
    q = Quaternion(q)
    back = q @ Vector((0.0, 0.0, 1.0))
    return (Quaternion(back, -math.radians(TWIST_DEG_PER_PX * dx)) @ q).normalized()


def dolly_amount(dx, dy, nav):
    """Pixels of dolly (positive = in) for a Shift+Alt+right drag."""
    return dy if nav == "AZIMUTH_TWIST" else dx + dy


def dolly(dist, amount):
    return dist * math.exp(-DOLLY_PER_PX * amount)


def _orbitable(context):
    """Perspective and orthographic views; not a camera view."""
    rv3d = context.region_data
    return rv3d is not None and rv3d.view_perspective != 'CAMERA'


def _leave_side_view(rv3d):
    """A turned Top / Front / Side view is a user view (Blender's rotate does the same); it stays orthographic."""
    if rv3d.is_orthographic_side_view:
        rv3d.is_orthographic_side_view = False


class _NavBase:
    bl_options = {'BLOCKING'}
    button = 'LEFTMOUSE'

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D' and context.region_data is not None

    def invoke(self, context, event):
        if not _orbitable(context):
            self.fallback()             # Blender's own modal rotate / zoom runs on by itself
            return {'FINISHED'}
        rv3d = context.region_data
        self.q0 = rv3d.view_rotation.copy()
        self.d0 = rv3d.view_distance
        self.side0 = rv3d.is_orthographic_side_view
        self.start = (event.mouse_x, event.mouse_y)
        self.last = self.start
        self.nav = mode(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        rv3d = context.region_data
        if event.type == 'MOUSEMOVE':
            dx, dy = event.mouse_x - self.last[0], event.mouse_y - self.last[1]
            self.last = (event.mouse_x, event.mouse_y)
            self.step(context, rv3d, dx, dy)
            context.area.tag_redraw()
        elif event.type == self.button and event.value == 'RELEASE':
            return {'FINISHED'}
        elif event.type == 'ESC':
            rv3d.view_rotation = self.q0
            rv3d.view_distance = self.d0
            rv3d.is_orthographic_side_view = self.side0
            context.area.tag_redraw()
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_view_tumble(_NavBase, bpy.types.Operator):
    """Tumble the view as Alias (Shift+Alt+left): horizontal about the view's up axis (Azimuth/Twist) or world Z
    (Tumble/Zoom), vertical about the view's right axis; Settings > Navigate"""
    bl_idname = "surfcore.view_tumble"
    bl_label = "Tumble"
    button = 'LEFTMOUSE'

    def fallback(self):
        return bpy.ops.view3d.rotate('INVOKE_DEFAULT')

    def step(self, context, rv3d, dx, dy):
        r = context.region
        _leave_side_view(rv3d)
        rv3d.view_rotation = tumble(rv3d.view_rotation, dx, dy, r.width, r.height, self.nav)


class SURFCORE_OT_view_dolly(_NavBase, bpy.types.Operator):
    """Dolly the view as Alias (Shift+Alt+right); with Navigate Azimuth/Twist a horizontal drag twists the view
    (rolls it about the view axis) and a vertical one dollies, with Tumble/Zoom both dolly; Settings > Navigate"""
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
            rv3d.view_distance = dolly(rv3d.view_distance, a)


CLASSES = (SURFCORE_OT_view_tumble, SURFCORE_OT_view_dolly)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
