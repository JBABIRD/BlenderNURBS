# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-Surface Draft's manipulators with simulated input: python dev/run_checks.py --events dev/events_draft_manip.py"""
import importlib
import json
import math

import bpy

dm = importlib.import_module(M + ".draftman")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    from mathutils import Quaternion
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_location, rv.view_distance = 'ORTHO', (0.05, 0.0, 0.005), 0.16
    rv.view_rotation = Quaternion((0.8, 0.5, 0.2, 0.25)).normalized()
    ce = importlib.import_module(M + ".curveedit")
    c = ce.new_curve(bpy.context, "draft_line", sc.curve_from_cvs([(0.0, 0, 0), (0.1 / 3, 0, 0), (0.2 / 3, 0, 0), (0.1, 0, 0)], 3, "uniform"))
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(o == c)
    bpy.context.view_layer.objects.active = c
    bpy.ops.ed.undo_push()
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        print("invoke", bpy.ops.surfcore.draft('INVOKE_DEFAULT', True, pull="Z", angle=0.0, length=0.01))
    for _ in range(100):                             # a timer starts them
        if dm._state["running"]:
            break
        yield 0.05
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)
    ok("manipulators running after the tool", dm._state["running"])

    def px(p):
        q = dm._to_px(region, rv, [p])[0]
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
            ev(n, 'PRESS', (region.x + 20, region.y + 20))
            yield 0.05
            ev(n, 'RELEASE', (region.x + 20, region.y + 20))
            yield 0.05
    rail = dm._state["rail"]
    D = bpy.data.objects[dm._state["name"]]
    spec = lambda: json.loads(D["sc_build"])
    yield from click('LEFTMOUSE', px(dm.at(rail, 0.85, "p")), shift=True)
    ok("Shift+click on the curve adds one", len(dm._state["points"]) == 2 and abs(dm._state["points"][1][0] - 0.85) < 0.01,
       dm._state["points"])
    B, _m, E = dm._parts(1)
    yield from drag(px(E), px(B + (E - B) * 2.0))
    ok("dragging its arrow head: about 20 mm", abs(dm._state["points"][1][2] - 0.02) < 0.001, dm._state["points"])
    yield from click('LEFTMOUSE', px(dm._parts(1)[1]))
    yield from key('ONE', 'FIVE', 'RET')
    ok("its middle dot, 15 + Enter: 15 deg", abs(dm._state["points"][1][1] - 15.0) < 1e-9 and abs(spec()["points"][1][1] - 15.0) < 1e-9,
       spec().get("points"))
    yield from drag(px(dm._parts(1)[0]), px(dm.at(rail, 0.7, "p")))
    ok("dragging its base dot: position 0.7", abs(dm._state["points"][1][0] - 0.7) < 0.01, dm._state["points"])
    op = next((o for o in reversed(bpy.context.window_manager.operators) if o.bl_idname == "SURFCORE_OT_draft"), None)
    ok("the manipulators are in the tool's options", op and len(json.loads(op.properties.draft_points or "[]")) == 2,
       op and op.properties.draft_points)
    S = importlib.import_module(M + ".surftools").surface_world(D.name)
    u, _v, _d = sc.surface_closest(S, (0.1, 0.0, 0.0))
    a, b = sc.surface_eval(S, [(u, S[3][0]), (u, S[3][-1])])[0]
    tilt = math.degrees(math.atan2(abs(b[1] - a[1]), b[2] - a[2]))
    ok("the draft at the curve's end: 15 deg, 20 mm (beyond the last manipulator: constant)",
       abs(tilt - 15) < 0.1 and abs(math.dist(a, b) - 0.02) < 1e-4, (tilt, math.dist(a, b)))
    import os
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    yield from click('LEFTMOUSE', px(dm._parts(1)[0]), shift=True)
    ok("Shift+click on its base dot deletes it", len(dm._state["points"]) == 1 and "points" not in spec(), dm._state["points"])
    yield from click('RIGHTMOUSE', px(dm._parts(0)[0]), shift=True)
    ok("the last one stays", len(dm._state["points"]) == 1, dm._state["note"])
    yield from key('ESC')
    ok("Esc ends them", not dm._state["running"] and not dm._state["handlers"])
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
