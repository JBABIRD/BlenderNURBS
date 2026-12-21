# SPDX-License-Identifier: GPL-3.0-or-later
"""Bend Rig's handles with simulated input: python dev/run_checks.py --events dev/events_bend_rig.py"""
import importlib
import math

import bpy
import numpy as np

bm = importlib.import_module(M + ".bendman")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    from mathutils import Quaternion
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0.05, 0.03, 0), 0.25
    col = bpy.context.scene.collection
    S = (3, 1, [0, 0, 0, 0, 1, 2, 2, 2, 2], [0, 0, 1, 1], 5, 2, [(x / 1000, y / 1000, 0.0) for x in (0, 25, 50, 75, 100) for y in (-10, 10)], None)
    ob = root.create_cage("strip", S, [col])
    ax = importlib.import_module(M + ".curveedit").new_curve(bpy.context, "axis", sc.curve_from_cvs(
        [(0, 0, 0), (0.04, 0, 0), (0.08, 0.02, 0), (0.1, 0.06, 0)], 3, "uniform"))
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(o in (ob, ax))
    bpy.context.view_layer.objects.active = ax
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        print("invoke", bpy.ops.surfcore.bend_rig('INVOKE_DEFAULT'))
    for _ in range(100):                             # its timer starts them
        if bm._state["running"]:
            break
        yield 0.05
    out = []

    def ok(name, good, got=""):
        out.append(good)
        print("ok  " if good else "FAIL", name, got)
    ok("handles running after the tool", bm._state["running"])
    c = (region.x + region.width // 2, region.y + region.height // 2)

    def ev(type, value, at=c, **kw):
        win.event_simulate(type=type, value=value, x=int(at[0]), y=int(at[1]), **kw)

    def drag(button, d):
        a = (c[0] - 100, c[1] + 180)
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev(button, 'PRESS', a)
        yield 0.1
        for f in (0.5, 1.0):
            ev('MOUSEMOVE', 'NOTHING', (a[0] + d[0] * f, a[1] + d[1] * f))
            yield 0.1
        ev(button, 'RELEASE', (a[0] + d[0], a[1] + d[1]))
        yield 0.2

    def key(*names):
        for n in names:
            ev(n, 'PRESS')
            yield 0.05
            ev(n, 'RELEASE')
            yield 0.05
    V = bm._state["values"]
    d, per = bm.px_direction(region, rv)
    yield from drag('LEFTMOUSE', (120, 0))
    V = bm._state["values"]
    ok("left drag slides along the curve", abs(V["slide"] - 120 * d[0] / per) < 1e-6, (V["slide"], 120 * d[0] / per))
    yield from key('SIX', 'ONE', 'RET')
    ok("61 + Enter: translation 61 mm", abs(bm._state["values"]["slide"] - 0.061) < 1e-9, bm._state["values"])
    box = [b for b in bm.buttons(region, rv) if b[0] == "ROTATE"][0]
    at = (region.x + box[1] + 10, region.y + box[2] + 8)
    ev('MOUSEMOVE', 'NOTHING', at)
    yield 0.1
    ev('LEFTMOUSE', 'PRESS', at)
    yield 0.1
    ev('LEFTMOUSE', 'RELEASE', at)
    yield 0.2
    ok("click on Rotate", bm._state["mode"] == "ROTATE" and bm._state["running"], bm._state["mode"])
    yield from drag('LEFTMOUSE', (60, 10))
    ok("60 px sideways: 30 degrees", abs(math.degrees(bm._state["values"]["rotate"]) - 30) < 1e-6, math.degrees(bm._state["values"]["rotate"]))
    yield from key('TAB')
    ok("Tab: Scale", bm._state["mode"] == "SCALE", bm._state["mode"])
    yield from drag('MIDDLEMOUSE', (200, 0))
    yield from drag('RIGHTMOUSE', (-200, 0))
    V = bm._state["values"]
    ok("middle: lengths doubled, right: width halved", abs(V["scale"] - 2) < 1e-6 and abs(V["width"] - 0.5) < 1e-6, V)
    import os
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    P = np.array(root.surface_tuple(ob, world=True)[6])
    rows = np.linalg.norm(P.reshape(5, -1, 3)[:, 0] - P.reshape(5, -1, 3)[:, -1], axis=1)
    ok("the strip is 10 mm wide now", abs(float(rows[0]) - 0.01) < 1e-5, rows.tolist())
    print("options", [(o.bl_idname, round(o.properties.slide, 5), round(o.properties.scale, 4)) for o in bpy.context.window_manager.operators if "bend" in o.bl_idname.lower()])
    yield from key('ESC')
    ok("Esc ends the handles", not bm._state["running"] and not bm._state["handlers"])
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
