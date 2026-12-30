# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper's Pendulum Test, Lamp Visibility and Radar Area with simulated mouse and keys on a made-up car (dev/carfront_parts.py): they appear, follow a
dragged surface, come back with undo, areas are chosen, an own place is clicked on the skin, Esc and another tool end that, Remove Helpers:

    python dev/run_checks.py --events dev/events_design_tools.py          (SHOT=folder: pictures of the window)"""
import importlib
import os
import sys
import time

import bpy

sys.path.insert(0, TREE + "/dev")


def steps():
    import carfront_parts as cf
    import numpy as np
    from mathutils import Euler, Vector
    mod = lambda n: importlib.import_module(M + "." + n)
    dh, vm = mod("designhelper"), mod("viewmath")
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    side = next(r for r in area.regions if r.type == 'UI')
    s = bpy.context.scene
    k, h, count = 0.001 / s.unit_settings.scale_length, s.surfcore_helper, [0, 0]

    def ok(good, what, *more):
        count[not good] += 1
        print("ok  " if good else "FAIL", what, *more)

    def ui(f, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return f(*a, **kw)

    def at(p):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        return region.x + int(round(m[0])), region.y + int(round(m[1]))

    def move(x, y):
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)

    def click(x, y):
        move(x, y)
        yield 0.1
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type='LEFTMOUSE', value=v, x=x, y=y)
            yield 0.1
        yield 0.4

    def drag(x, y, x1, y1):
        move(x, y)
        yield 0.3
        win.event_simulate(type='LEFTMOUSE', value='PRESS', x=x, y=y)
        yield 0.1
        for i in range(1, 9):
            move(x + (x1 - x) * i // 8, y + (y1 - y) * i // 8)
            yield 0.05
        win.event_simulate(type='LEFTMOUSE', value='RELEASE', x=x1, y=y1)
        yield 0.3

    def key(kind, **mods):
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type=kind, value=v, x=region.x + int(region.width * 0.4), y=region.y + int(region.height * 0.3), **mods)
            yield 0.05
        yield 0.3

    def shot(name):
        if os.environ.get("SHOT"):
            ui(bpy.ops.screen.screenshot, filepath=os.path.join(os.environ["SHOT"], name + ".png"))

    def view(turn, place, far):
        rv = region.data
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Euler(turn).to_quaternion(), Vector(place) * k, far * k

    def settled():
        """Waits until nothing is worked out any more."""
        t = time.time()
        yield 0.15
        while (dh.STATE["dirty"] or dh.STATE["maybe"] or dh.STATE["work"] is not None) and time.time() - t < 60:
            yield 0.05

    pt, lt, rt = mod("pendulumtool"), mod("lamptool"), mod("radartool")
    area.spaces.active.show_region_ui = True
    yield 0.3
    side.active_panel_category = "Surfacing"
    area.spaces.active.clip_end = 100000 * k
    obs = cf.build(root, k, lamps=True)
    view((1.25, 0, 0.75), (300, 500, 500), 2300)
    ui(bpy.ops.ed.undo_push, message="start")
    yield 0.4
    n0, res = len(bpy.data.objects), lambda t: dh.tool_state(t.KEY).get("result")
    ui(bpy.ops.surfcore.pendulum_test, 'INVOKE_DEFAULT', True)
    yield from settled()
    r = res(pt)
    ok(r and len(r["tests"]) == 3 and dh.STATE.get("error") is None, "Pendulum Test: straight and both corners", dh.STATE.get("error"))

    def near():
        """The travel to the lamps, for each impact."""
        return {t["hit"].side: min([d for d, g, _f in t["rows"] if g[0] == "LAMP"], default=1e9) for t in res(pt)["tests"]}
    a = near()
    yield 0.4
    shot("1_pendulum")
    # a lamp dragged forward: less way to it
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    lamps = [o for n, o in obs.items() if o.get("surfcore_part") in ("LAMP", "LENS") and "Right" in n]      # (the lens lies in front)
    for o in lamps:
        o.select_set(True)
    bpy.context.view_layer.objects.active = lamps[0]
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.transform.translate, 'EXEC_DEFAULT', True, value=(-10.0 * k, 0, 0))
    yield from settled()
    b = near()
    ok(1 in a and 1 in b and 5.0 < a[1] - b[1] < 10.5 and abs(a.get(-1, 0) - b.get(-1, 0)) < 0.05, "   a lamp 10 mm further forward on the right: less travel there only", a, b)
    yield from key('Z', ctrl=True)
    yield from settled()
    ok(near() and abs(near()[1] - a[1]) < 0.05 and bpy.context.scene.surfcore_pendulum.on, "   Ctrl+Z: as before, still on", near())
    # the arrow at the straight impactor: dragged, then undone (an undo makes the scene anew: the arrow must not keep the old one)
    t = next(t for t in res(pt)["tests"] if not t["hit"].side)
    p = (t["first"].g - 60.0) * t["hit"].w + np.array([0.0, 0.0, t["hit"].height + 680.0])
    x, y = at(p + [0.0, 40.0, 0.0])
    yield from drag(x, y, *at(p + [0.0, 240.0, 0.0]))
    yield from settled()
    y1 = bpy.context.scene.surfcore_pendulum.y_front / k
    ok(100.0 < y1 < 300.0, "   its arrow dragged sideways by about 200 mm", y1)
    yield from key('Z', ctrl=True)
    yield from settled()
    y2 = bpy.context.scene.surfcore_pendulum.y_front / k
    ok(bpy.context.scene.surfcore_pendulum.on and abs(y2) < 1.0, "   Ctrl+Z: the arrow's place as before", y2)
    ui(bpy.ops.surfcore.pendulum_test, 'INVOKE_DEFAULT', True)
    yield from settled()
    ok(not bpy.context.scene.surfcore_pendulum.on, "   chosen again: off")
    ui(bpy.ops.surfcore.lamp_visibility, 'INVOKE_DEFAULT', True)
    yield from settled()
    r = res(lt)
    ok(r and len(r["lamps"]) >= 2 and dh.STATE.get("error") is None, "Lamp Visibility: the lamps", r and [(q["kind"], q["side"]) for q in r["lamps"]], dh.STATE.get("error"))
    yield 0.4
    shot("2_lamps")
    ui(bpy.ops.surfcore.lamp_visibility, 'INVOKE_DEFAULT', True)
    ui(bpy.ops.surfcore.radar_area, 'INVOKE_DEFAULT', True)
    yield from settled()
    q = bpy.context.scene.surfcore_radar
    r = res(rt)
    ok(r and any(c["areas"] for c in r["corners"]) and r["cone"] is None and not q.cones and dh.STATE.get("error") is None, "Radar Area: areas without a cone",
       r and [(c["end"], c["side"], len(c["areas"])) for c in r["corners"]], dh.STATE.get("error"))
    yield 0.4
    shot("3_radar_areas")
    ui(bpy.ops.surfcore.radar_choose, which="1|1|0")
    ui(bpy.ops.surfcore.radar_cone, 'INVOKE_DEFAULT', True, do="ADD")
    q = bpy.context.scene.surfcore_radar
    c = q.cones[0]
    c.out = c.into = np.radians(20.0)
    c.up = c.down = np.radians(5.0)
    c.width, c.height, c.gap = 50 * k, 30 * k, 20 * k
    yield from settled()
    j = rt.judged(res(rt))
    ok(j is not None and j["map"].beam.side == 1 and j["ok"], "   a sensor in the chosen area", rt.verdict(res(rt)))
    yield 0.4
    shot("4_radar_cone")
    # the own place: Esc leaves everything, a click puts it there, another tool ends it
    skin = j["at"].copy()
    view((1.25, 0, -2.35), (300, 500, 500), 2300)            # (the front right corner from outside)
    yield 0.4
    ui(bpy.ops.surfcore.radar_place, 'INVOKE_DEFAULT', True)
    yield 0.2
    yield from key('ESC')
    ok(q.place == "AREA", "   Click on the Skin, Esc: as it was", q.place)
    ui(bpy.ops.surfcore.radar_place, 'INVOKE_DEFAULT', True)
    yield 0.2
    yield from click(*at(dh.STATE["inverse"][:3, :3] @ skin / k + dh.STATE["inverse"][:3, 3] / k))
    yield from settled()
    q = bpy.context.scene.surfcore_radar
    j = rt.judged(res(rt))
    p = j["at"] if j else skin + 1e6
    ok(q.place == "OWN" and np.linalg.norm(p - skin) < 15.0, "   a click on the skin: the sensor looks through there", q.place, p - skin, dh.STATE.get("error"), q.on)
    ui(bpy.ops.surfcore.radar_place, 'INVOKE_DEFAULT', True)
    yield 0.2
    with bpy.context.temp_override(window=win, area=area, region=region):
        mod("prompts").new_tool(bpy.context)
    yield 0.2
    z = q.own_z
    yield from click(*at((60, 300, 420)))
    ok(q.own_z == z, "   another tool ends it")
    ui(bpy.ops.surfcore.helper_remove, 'INVOKE_DEFAULT', True)
    yield 0.4
    q = bpy.context.scene.surfcore_radar
    ok(not q.on and len(q.cones) == 1 and len(bpy.data.objects) == n0, "Remove Helpers: off, the sensor is kept, no object made", len(bpy.data.objects) - n0)
    ok(dh.STATE.get("error") is None, "no error in the timer", dh.STATE.get("error"))
    print(f"{count[0]} ok, {count[1]} failed")
