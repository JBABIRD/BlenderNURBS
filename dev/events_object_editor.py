# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Editor's handles with simulated input: python dev/run_checks.py --events dev/events_object_editor.py
(SHOT=file.png saves a picture of the view)"""
import importlib
import math
import os

import bpy
import numpy as np

om = importlib.import_module(M + ".objeditman")
se = importlib.import_module(M + ".surfedit")


def steps():
    from mathutils import Quaternion
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_location, rv.view_distance = 'PERSP', (0.0, 0.0, 0.0), 0.35
    rv.view_rotation = Quaternion((0.85, 0.42, 0.13, 0.28)).normalized()
    kn = [0, 0, 0, 0, 1 / 3, 2 / 3, 1, 1, 1, 1]
    S0 = (3, 3, kn, kn, 6, 6, [((3 * i - 7.5) / 100, (2.5 * j - 6.25) / 100, (1.2 * math.sin(1.1 * i) + math.cos(0.9 * j + 0.3 * i)) / 100)
                               for i in range(6) for j in range(6)], None)
    ob = root.create_cage("oe_srf", S0, [bpy.context.collection])
    root.rebuild_display(ob)
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.ed.undo_push()
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        print("invoke", bpy.ops.surfcore.object_editor('INVOKE_DEFAULT', True, point=1, u=0.5, v=0.5))
    for _ in range(100):                             # a timer starts them
        if om._state["running"]:
            break
        yield 0.05
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)
    ok("handles running after the tool", om._state["running"])

    def world(u, v):
        return np.array(sc.surface_eval(se.sworld(bpy.data.objects["oe_srf"]), [(u, v)])[0][0])

    def px(p):
        q = om._px(region, rv, np.asarray(p))
        return region.x + float(q[0]), region.y + float(q[1])

    def ev(type, value, at, **kw):
        win.event_simulate(type=type, value=value, x=round(at[0]), y=round(at[1]), **kw)

    def click(button, at, **kw):
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev(button, 'PRESS', at, **kw)
        yield 0.1
        ev(button, 'RELEASE', at, **kw)
        yield 0.3

    def drag(button, a, b):
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev(button, 'PRESS', a)
        yield 0.1
        for f in (0.5, 1.0):
            ev('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
            yield 0.1
        ev(button, 'RELEASE', b)
        yield 0.3
    ok("one point, its tangent held", len(om._state["points"]) == 1 and om._state["points"][0]["hold_tangent"], om._state["points"])
    d0 = [np.array(x) for x in (sc.surface_derivs(S0, 0.5, 0.5, 1)[1][0], sc.surface_derivs(S0, 0.5, 0.5, 1)[0][1])]
    for i, button in enumerate(('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')):
        was, a = np.array(om._state["points"][0]["move"]), px(world(0.5, 0.5))
        view = (tuple(rv.view_location), tuple(rv.view_rotation), rv.view_distance)
        yield from drag(button, a, (a[0] + 30, a[1] + 25))
        d = np.array(om._state["points"][0]["move"]) - was
        ok(f"{button} drags along {'XYZ'[i]} only, the view stays", abs(d[i]) > 1e-3 and np.abs(np.delete(d, i)).max() < 1e-9
           and view == (tuple(rv.view_location), tuple(rv.view_rotation), rv.view_distance), d)
    S1 = se.sworld(bpy.data.objects["oe_srf"])
    D = sc.surface_derivs(S1, 0.5, 0.5, 1)
    ok("both derivatives as before (1e-6)", max(np.abs(np.array(D[1][0]) - d0[0]).max(), np.abs(np.array(D[0][1]) - d0[1]).max()) < 1e-6)
    for n, word in ((1, "Position"), (2, "Tangent")):
        yield from click('LEFTMOUSE', px(world(1.0, 0.3)))
        ok(f"a click on the edge: {word}", om._state["edges"].get("u1") == n, om._state["edges"])
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    yield from click('MIDDLEMOUSE', px(world(0.25, 0.7)), shift=True)
    ok("Shift + middle button adds a point", len(om._state["points"]) == 2, om._state["points"][-1])
    yield from click('RIGHTMOUSE', px(world(om._state["points"][-1]["u"], om._state["points"][-1]["v"])), shift=True)
    ok("Shift + right button removes it", len(om._state["points"]) == 1)
    ev('ESC', 'PRESS', (region.x + 300, region.y + 60))
    yield 0.1
    ev('ESC', 'RELEASE', (region.x + 300, region.y + 60))
    yield 0.3
    ok("Esc ends them", not om._state["running"] and not om._state["handlers"])
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
