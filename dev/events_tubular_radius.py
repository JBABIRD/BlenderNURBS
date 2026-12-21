# SPDX-License-Identifier: GPL-3.0-or-later
"""Tubular Offset's radius manipulators with simulated input: python dev/run_checks.py --events dev/events_tubular_radius.py"""
import importlib
import json

import bpy
import numpy as np

tm = importlib.import_module(M + ".tubeman")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    from mathutils import Quaternion
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_location, rv.view_distance = 'ORTHO', (0.1, 0.1, 0), 0.4
    rv.view_rotation = Quaternion((0.85, 0.45, 0.15, 0.2)).normalized()
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, [(0.2 * i / 3, 0.2 * j / 3, 0.0) for i in range(4) for j in range(4)], None)
    so = root.create_cage("plate", S, [bpy.context.scene.collection])
    root.rebuild_display(so)
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]
    c = importlib.import_module(M + ".surfedit")._make_cos(bpy.context, "line", sc.surface_eval(S, uv)[0], uv, so)
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(o == c)
    bpy.context.view_layer.objects.active = c
    bpy.ops.ed.undo_push()
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        print("invoke", bpy.ops.surfcore.tube('INVOKE_DEFAULT', True))
    for _ in range(100):                             # a timer starts them
        if tm._state["running"]:
            break
        yield 0.05
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)
    ok("manipulators running after the tool", tm._state["running"])

    def px(p):
        q = tm._to_px(region, rv, [p])[0]
        return region.x + q[0], region.y + q[1]

    def ev(type, value, at, **kw):
        win.event_simulate(type=type, value=value, x=round(at[0]), y=round(at[1]), **kw)

    def click(button, at, **kw):
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev(button, 'PRESS', at, **kw)
        yield 0.1
        ev(button, 'RELEASE', at, **kw)
        yield 0.3

    def drag(a, b):
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', a)
        yield 0.1
        for f in (0.5, 1.0):
            ev('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
            yield 0.1
        ev('LEFTMOUSE', 'RELEASE', b)
        yield 0.3

    def key(*names):
        for n in names:
            ev(n, 'PRESS', px(tm.at(tm._state["rail"], 0.5, "p")))
            yield 0.05
            ev(n, 'RELEASE', px(tm.at(tm._state["rail"], 0.5, "p")))
            yield 0.05
    rail = tm._state["rail"]
    tube = bpy.data.objects[tm._state["name"]]
    spec = lambda: json.loads(tube["sc_build"])
    yield from click('LEFTMOUSE', px(tm.at(rail, 0.9, "p")), shift=True)
    ok("Shift+click on the rail adds one", len(tm._state["points"]) == 2 and abs(tm._state["points"][1][0] - 0.9) < 0.01, tm._state["points"])
    s, r = tm._state["points"][1]
    yield from drag(px(tm.handle(rail, s, r)[12]), px(tm.handle(rail, s, 0.02)[12]))
    ok("dragging its section: about 20 mm", abs(tm._state["points"][1][1] - 0.02) < 0.001, tm._state["points"])
    yield from key('TWO', 'FIVE', 'RET')
    ok("25 + Enter: 25 mm", abs(tm._state["points"][1][1] - 0.025) < 1e-9 and abs(spec()["radii"][1][1] - 0.025) < 1e-9, spec().get("radii"))
    yield from drag(px(tm.at(rail, s, "p")), px(tm.at(rail, 0.75, "p")))
    ok("dragging its ball: position 0.75", abs(tm._state["points"][1][0] - 0.75) < 0.01, tm._state["points"])
    op = next((o for o in reversed(bpy.context.window_manager.operators) if o.bl_idname == "SURFCORE_OT_tube"), None)
    ok("the points are in the tool's options", op and op.properties.radius_points.count(",") == 1, op and op.properties.radius_points)
    P = np.array(root.surface_tuple(tube, world=True)[6])
    ok("the tube is wide at its end only", np.ptp(P[-1]) >= 0 and float(P[:, 2].max()) > 0.04, float(P[:, 2].max()))
    import os
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    s, r = tm._state["points"][1]
    yield from click('RIGHTMOUSE', px(tm.handle(rail, s, r)[12]), shift=True)
    ok("Shift+right click deletes it", len(tm._state["points"]) == 1 and "radii" not in spec(), tm._state["points"])
    yield from click('RIGHTMOUSE', px(tm.at(rail, 0.5, "p")), shift=True)
    ok("the last one stays", len(tm._state["points"]) == 1, tm._state["note"])
    yield from key('ESC')
    ok("Esc ends them", not tm._state["running"] and not tm._state["handlers"])
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
