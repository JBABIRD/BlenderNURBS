# SPDX-License-Identifier: GPL-3.0-or-later
"""Allow Axis Constrained Tumble with simulated input: Shift+Alt+left drags in the 3D view:
python dev/run_checks.py --events dev/events_tumble_lock.py"""
import bpy


def steps():
    import math
    import sys
    from mathutils import Quaternion, Vector
    p = bpy.context.preferences.addons[M].preferences
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    q0 = Quaternion((0.8, 0.45, 0.15, 0.3)).normalized()
    held = {"shift": True, "alt": True}
    mid = region.width // 2 - 100, region.height // 2 - 100
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    yield 0.8

    def send(kind, value, x, y, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(x)), y=region.y + int(round(y)), **mods)

    def drag(*legs, by=5):
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', q0, (0, 0, 0), 1.0
        x, y = mid
        send('MOUSEMOVE', 'NOTHING', x, y, **held)
        yield 0.05
        send('LEFTMOUSE', 'PRESS', x, y, **held)
        yield 0.05
        for dx, dy in legs:
            n = max(1, round(math.hypot(dx, dy) / by))
            for i in range(1, n + 1):
                send('MOUSEMOVE', 'NOTHING', x + dx * i / n, y + dy * i / n, **held)
                yield 0.02
            x, y = x + dx, y + dy
        send('LEFTMOUSE', 'RELEASE', x, y, **held)
        yield 0.3

    def turned():
        """Degrees turned across (about the view's up axis) and up (about its right axis); small angles add up."""
        d = rv.view_rotation @ q0.inverted()
        v = d.axis * math.degrees(d.angle if d.angle <= math.pi else d.angle - 2 * math.pi)
        return round(-v.dot(q0 @ Vector((0, 1, 0))), 2), round(v.dot(q0 @ Vector((1, 0, 0))), 2)
    a, b = 180 / region.width, 180 / region.height          # (degrees per pixel)
    yield from drag((100, 8))
    t = turned()
    ok(abs(t[0] - 100 * a) < 0.5 and abs(t[1]) < 0.02, "a nearly level drag turns about the up axis only", t)
    yield from drag((-6, 100))
    t = turned()
    ok(abs(t[0]) < 0.02 and abs(t[1] - 100 * b) < 0.5, "a nearly upright one about the right axis only", t)
    yield from drag((60, 50))
    t = turned()
    ok(abs(t[0] - 60 * a) < 1 and abs(t[1] - 50 * b) < 1, "a slanted one about both", t)
    yield from drag((80, 0), (0, 90))
    t = turned()
    ok(t[1] > 40 * b, "level, then clearly up: free from there on", t)
    p.constrain_tumble = False
    yield from drag((100, 8))
    t = turned()
    p.constrain_tumble = True
    ok(abs(t[1] - 8 * b) < 0.3, "switched off: both axes at once", t)
