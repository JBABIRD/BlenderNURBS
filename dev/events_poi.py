# SPDX-License-Identifier: GPL-3.0-or-later
"""The Point of Interest with simulated input: Shift+Alt clicks, drags and arrows in the 3D view:
python dev/run_checks.py --events dev/events_poi.py (SHOT=file.png keeps a picture of the jack)"""
import os

import bpy


def steps():
    import sys
    from mathutils import Quaternion, Vector
    pi, vm = sys.modules[M + ".poi"], sys.modules[M + ".viewmath"]
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.8, 0.45, 0.15, 0.3)).normalized(), (0.05, 0.05, 0), 0.5
    one = [0.0, 0.0, 1.0, 1.0]
    ob = root.create_cage("plate", (1, 1, one, one, 2, 2, [(x, y, 0.02 * y / 0.1) for x in (0, 0.1) for y in (0, 0.1)], None), [bpy.context.scene.collection])
    root.rebuild_display(ob)
    kn = [0.0] * 4 + [1.0] * 4
    cv = sys.modules[M + ".curveedit"].new_curve(bpy.context, "line", (3, kn, [(0.14 + 0.01 * i, 0.1 * i / 3, 0.0) for i in range(4)], None))
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    yield 0.8
    held = {"shift": True, "alt": True}
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: vm.location_3d_to_region_2d(region, rv, Vector(p))
    eye = lambda: rv.view_location + rv.view_rotation @ Vector((0, 0, rv.view_distance))

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def clicks(m, n=1, button='LEFTMOUSE'):
        send('MOUSEMOVE', 'NOTHING', m, **held)
        yield 0.1
        for _ in range(n):
            send(button, 'PRESS', m, **held)
            yield 0.06
            send(button, 'RELEASE', m, **held)
            yield 0.06
        yield 0.3

    def drag(a, b, button, n=10):
        send('MOUSEMOVE', 'NOTHING', a, **held)
        yield 0.05
        send(button, 'PRESS', a, **held)
        yield 0.05
        for i in range(1, n + 1):
            send('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n), **held)
            yield 0.03
        send(button, 'RELEASE', b, **held)
        yield 0.2
    # a double click on the surface
    q = Vector((0.03, 0.07, 0.014))
    e0, m0 = eye(), px(q)
    yield from clicks(m0, 2)
    p = pi.point()
    ok(p is not None and (p - q).length < 0.0005, "a double click puts the point on the surface", p)
    ok((eye() - e0).length < 1e-6, "the view stays", (eye() - e0).length)
    ok(pi._state["held"], "the jack is shown while the keys are held")
    if os.environ.get("SHOT"):
        yield 0.3
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
        yield 0.3
    p = p.copy()
    d0 = (eye() - p).length
    free = (region.width * 0.35, region.height * 0.3)
    yield from drag(free, (free[0] + 150, free[1] + 60), 'LEFTMOUSE')
    ok(abs((eye() - p).length - d0) < 1e-6 and (eye() - e0).length > 0.05 and (px(p) - m0).length < 1.0, "a drag turns about it: it stays on its pixel",
       (px(p) - m0).length)
    ok((pi.point() - p).length == 0, "a drag does not move the point")
    yield from drag(free, (free[0], free[1] - 40), 'RIGHTMOUSE')
    d1 = (eye() - p).length
    ok(d1 / d0 > 1.5 and (px(p) - m0).length < 1.0, "the dolly out goes along the line to it", d1 / d0, (px(p) - m0).length)
    yield from drag(free, (free[0], free[1] + 40), 'RIGHTMOUSE')
    yield from drag(free, (free[0] + 60, free[1]), 'MIDDLEMOUSE')
    m1 = px(p)
    ok((m1 - m0).length > 5 and pi.point() == p, "the track keeps the point", (m1 - m0).length)
    yield from clicks((12, region.height * 0.2))
    ok(pi.point() == p, "a click beside the geometry leaves it")
    # the normal arrow
    j = pi.jack(region, rv)
    d2 = (eye() - p).length
    yield from clicks(j["heads"]["n"] - (j["heads"]["n"] - j["centre"]).normalized() * 4)
    n = pi._state["at"]["n"]
    ok(((eye() - p).normalized() - n).length < 1e-3 and abs((eye() - p).length - d2) < 1e-5, "a click on the normal arrow looks down the normal",
       ((eye() - p).normalized() - n).length)
    ok((px(p) - Vector((region.width / 2, region.height / 2))).length < 2, "and the point is in the middle")
    # the circle dragged along the surface
    a = px(p)
    yield from drag(a, (a[0] + 40, a[1]), 'LEFTMOUSE')
    ok((pi.point() - p).length > 1e-3 and abs(pi.point().z - 0.2 * pi.point().y) < 1e-6, "the circle dragged: the point moves on the surface", pi.point())
    # a curve, with the right button
    c = Vector(root.sc.curve_eval(root.curves.curve_tuple(cv, world=True), 0.5, 0)[0])
    yield from clicks(px(c) + Vector((3, 0)), 1, 'RIGHTMOUSE')
    ok((pi.point() - c).length < 0.003 and "u" in pi._state["at"], "a click with the right button near a curve puts it on the curve", (pi.point() - c).length)
    # the keys let go, held again, Look At
    send('MOUSEMOVE', 'NOTHING', free)
    yield 0.3
    ok(not pi._state["held"], "keys let go: the jack is hidden")
    send('LEFT_SHIFT', 'PRESS', free, shift=True)
    yield 0.1
    send('LEFT_ALT', 'PRESS', free, shift=True, alt=True)
    yield 0.3
    ok(pi._state["held"], "both keys pressed: shown again")
    send('LEFT_ALT', 'RELEASE', free, shift=True)
    yield 0.1
    send('LEFT_SHIFT', 'RELEASE', free)
    yield 0.3
    ok(not pi._state["held"], "and hidden")
    # a border-drawn surface, orthographic
    ob.select_set(True)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.look_at()
    yield 0.3
    ok(pi.point() is None, "Look At takes it away")
    rv.view_perspective = 'ORTHO'
    yield 0.3
    q = Vector((0.08, 0.03, 0.006))
    m0 = px(q)
    yield from clicks(m0)
    w = rv.view_distance
    yield from drag(free, (free[0], free[1] - 50), 'RIGHTMOUSE')
    ok(pi.point() is not None and (px(pi.point()) - m0).length < 1.0 and rv.view_distance > 1.2 * w, "an orthographic view zooms about it",
       rv.view_distance / w)
    # the other settings (Alias' help): Locked, Show Jack off, Dolly to Mouse, Dynamic, None
    prefs, wm = bpy.context.preferences.addons[M].preferences, bpy.context.window_manager
    p0 = pi.point().copy()
    q2 = Vector((0.03, 0.08, 0.016))
    wm.surfcore_poi_locked = True
    yield from clicks(px(q2))
    a = px(p0)
    yield from drag(a, (a[0] + 40, a[1]), 'LEFTMOUSE')
    ok((pi.point() - p0).length == 0, "Locked: a click on the surface and a drag of the circle leave it", (pi.point() - p0).length)
    wm.surfcore_poi_locked = False
    yield from clicks(px(q2))
    ok((pi.point() - q2).length < 0.0005, "not locked: it goes there again", (pi.point() - q2).length)
    send('MOUSEMOVE', 'NOTHING', free)
    yield 0.3

    def view():
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.8, 0.45, 0.15, 0.3)).normalized(), (0.05, 0.05, 0), 0.5
    view()
    yield 0.3
    prefs.poi_jack = False
    yield from clicks(px(q))
    shown = pi._state["held"]
    send('MOUSEMOVE', 'NOTHING', free, **held)
    send('LEFTMOUSE', 'PRESS', free, **held)
    yield 0.1
    send('MOUSEMOVE', 'NOTHING', (free[0] + 30, free[1]), **held)
    yield 0.2
    turning = pi._state["held"]
    send('LEFTMOUSE', 'RELEASE', (free[0] + 30, free[1]), **held)
    yield 0.2
    send('MOUSEMOVE', 'NOTHING', free)
    yield 0.3
    send('LEFT_SHIFT', 'PRESS', free, shift=True)
    send('LEFT_ALT', 'PRESS', free, shift=True, alt=True)
    yield 0.3
    again = pi._state["held"]
    send('LEFT_ALT', 'RELEASE', free, shift=True)
    send('LEFT_SHIFT', 'RELEASE', free)
    yield 0.3
    ok(shown and not turning and not again, "Show Point of Interest Jack off: shown when placed, not while turning or with the keys held", shown, turning, again)
    prefs.poi_jack = True
    vm3 = lambda m: vm.region_2d_to_vector_3d(region, rv, m)
    mouse = (round(region.width * 0.7), round(region.height * 0.62))
    for what, kw in (("Dolly to Mouse", {"dolly_to_point": False, "dolly_to_mouse": True}), ("None", {"poi_mode": "NONE"}), ("Dynamic", {"poi_mode": "DYNAMIC"})):
        for n, v in kw.items():
            setattr(prefs, n, v)
        view()
        yield 0.3
        yield from clicks(px(q))                    # (None: places nothing)
        ok((pi.point() is None) == (what == "None") and (pi._state["held"] and pi.jack(region, rv) is not None) == (what == "Dolly to Mouse"),
           what + ": a click" + ("" if what == "Dolly to Mouse" else " (no jack)"), pi.point(), pi._state["held"])
        ray, e0, ahead = vm3(mouse), eye(), rv.view_rotation @ Vector((0, 0, -1))
        yield from drag(mouse, (mouse[0], mouse[1] + 40), 'RIGHTMOUSE')
        way = (eye() - e0).normalized()
        want = ahead if what == "Dynamic" else ray
        ok((way - want).length < 2e-4 and (eye() - e0).length > 0.01, what + ": the dolly goes along " + ("the view" if what == "Dynamic" else "the line under the cursor"),
           (way - want).length, (eye() - e0).length)
        about = Vector((0, 0, 0)) if what == "None" else pi.point().copy()
        m0, d0 = rv.view_rotation.inverted() @ (about - eye()), rv.view_rotation.copy()
        yield from drag(free, (free[0] + 90, free[1] + 30), 'LEFTMOUSE')
        ok((rv.view_rotation.inverted() @ (about - eye()) - m0).length < 1e-5 and rv.view_rotation.rotation_difference(d0).angle > 0.05,
           what + ": the view turns about " + ("the origin" if what == "None" else "the point"), (rv.view_rotation.inverted() @ (about - eye()) - m0).length)
        rv.view_perspective = 'ORTHO'
        yield 0.3
        w3 = vm.region_2d_to_location_3d(region, rv, mouse, rv.view_location)
        w = rv.view_distance
        yield from drag(mouse, (mouse[0], mouse[1] - 40), 'RIGHTMOUSE')
        if what != "Dynamic":
            ok((px(w3) - Vector(mouse)).length < 1.0 and rv.view_distance > 1.15 * w, what + ": an orthographic view zooms about the cursor", (px(w3) - Vector(mouse)).length)
        for n, v in {"poi_mode": "PERSISTENT", "dolly_to_point": True, "dolly_to_mouse": False}.items():
            setattr(prefs, n, v)
