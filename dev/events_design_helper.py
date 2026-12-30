# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper with simulated mouse and keys on a made-up car front (dev/carfront_parts.py): the lines appear, follow a dragged surface, come back with undo,
clicks cost nothing, Create Helper Curves with its options window, Remove Helpers:

    python dev/run_checks.py --events dev/events_design_helper.py          (SHOT=folder: pictures of the window)"""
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

    def top(y=0.0):
        """z of the legal border's front at y."""
        F = np.concatenate(dh.STATE["result"]["borders"]["LEGAL"]["front"])
        return float(np.interp(y, F[:, 1], F[:, 2]))
    area.spaces.active.show_region_ui = True
    yield 0.3
    side.active_panel_category = "Surfacing"
    area.spaces.active.clip_end = 100000 * k
    obs = cf.build(root, k)
    view((1.05, 0, -1.0), (650, 0, 600), 3300)
    ui(bpy.ops.ed.undo_push, message="start")
    yield 0.4
    ui(bpy.ops.surfcore.car_setup, 'INVOKE_DEFAULT', True)
    yield 0.4
    ok(h.open_setup and h.show_setup, "Car Setup: its box and the ground")
    shot("1_car_setup")
    ui(bpy.ops.surfcore.car_setup, 'INVOKE_DEFAULT', True)
    ui(bpy.ops.surfcore.bonnet_side_line, 'INVOKE_DEFAULT', True)
    yield from settled()
    r = dh.STATE["result"]
    ok(r is not None and dh.STATE.get("error") is None and list(r["borders"]) == ["LEGAL", "OUT"] and all(c is not None for b in (*r["borders"].values(), *r["inner"].values())
       for c in b["corners"]), "Bonnet Side Line: two borders and the one inside, all corners closed", r and r["notes"], dh.STATE.get("error"))
    ends = [round(float(S[-1][0]), 1) for b in r["borders"].values() for q in ("left", "right") for S in [np.concatenate(b[q])]]
    ok(all(len(b[q]) == 1 for b in r["borders"].values() for q in ("left", "right")) and 1200 < min(ends) and max(ends) < 1245 and all(
        abs(b[q][-1][-1, 1]) > 830 for b in r["borders"].values() for q in ("left", "right")), "   the side lines end where the wing does, nothing runs down its rear edge", ends)
    F = [np.concatenate(b["front"]) for b in r["borders"].values()]
    ok({tuple(p) for p in F[0][1:-1]} <= {tuple(p) for p in F[1]}, "   both borders share the 1000 mm line: the 2 degrees are for the sides only", [len(f) for f in F])
    yield 0.4
    shot("2_borders")
    a, first = top(), r
    # a click on nothing and on a surface: nothing worked out again
    yield from click(*at((700, 0, 905)))
    yield from settled()
    ok(bpy.context.view_layer.objects.active is not None and dh.STATE["result"] is first, "a click on a surface: nothing is worked out again")
    # the bonnet dragged up with G Z and the mouse: the lines follow while it moves
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    o = obs["Bonnet"]
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    root.remember_selection(bpy.context.view_layer)
    x, y = at((500, 0, 880))
    move(x, y)
    yield 0.2
    ui(bpy.ops.transform.translate, 'INVOKE_DEFAULT', True, constraint_axis=(False, False, True))
    yield 0.2
    for i in range(8):
        move(x, y + 3 * (i + 1))
        yield 0.05
    yield from settled()
    b = top()
    ok(b > a + 2.0, "a surface dragged: the lines follow while the mouse button is not yet released", f"{b - a:.2f} mm")
    move(x, y + 30)
    win.event_simulate(type='LEFTMOUSE', value='PRESS', x=x, y=y + 30)
    yield 0.05
    win.event_simulate(type='LEFTMOUSE', value='RELEASE', x=x, y=y + 30)
    yield from settled()
    c, dz = top(), (bpy.data.objects["Bonnet"].matrix_world.translation.z) / k
    ok(c > b - 0.01, "   put down", f"{c - a:.2f} mm, moved by {dz:.2f}")
    yield from key('Z', ctrl=True)
    yield from settled()
    ok(abs(top() - a) < 0.01, "Ctrl+Z: the surface and the lines as before", f"{top() - a:.4f}")
    h = bpy.context.scene.surfcore_helper
    ok(h.side, "   the tool is still on")
    h.height_tolerance = 25.0 * k
    yield from settled()
    r = dh.STATE["result"]
    F = [np.concatenate(r["borders"][q]["front"]) for q in ("LEGAL", "OUT")]
    x0, x1 = (float(np.interp(0.0, f[:, 1], f[:, 0])) for f in F)
    ok(x1 < x0 - 15, "Ride Height Tolerance 25 mm: the front line with the additions further forward", f"{x0:.1f} {x1:.1f}")
    yield 0.3
    shot("3_height_tolerance")
    h.height_tolerance = 0.0
    ui(bpy.ops.surfcore.pedestrian_lines, 'INVOKE_DEFAULT', True)
    yield from settled()
    r = dh.STATE["result"]
    ok(r["ble"] and r["upper"] and r["lower"] and len(r["corners"]) == 2 and r["rear"] and len(r["areas"]) == 2, "Pedestrian Lines: every line and both areas", r["notes"])
    bend, parts = {}, dh.STATE["parts_now"]
    for w, L in r["wads"].items():                          # (the sharpest turn over 8 mm of line, and how far a place lies off the skin)
        for P in L:
            P = P[np.append(True, np.diff((np.append(0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))) // 8.0)) > 0)]
            D = np.diff(P, axis=0)
            D /= np.linalg.norm(D, axis=1)[:, None]
            bend[w] = max(bend.get(w, 0.0), float(np.degrees(np.arccos(np.clip((D[1:] * D[:-1]).sum(1), -1, 1))).max()))
    ok(max(bend.values()) < 30.0 and all(len(L) == 1 for L in r["wads"].values()) and len(parts), "   wrap around lines in one piece, no hooks at the openings",
       {w: round(b, 1) for w, b in bend.items()})
    yield 0.4
    shot("4_pedestrian_lines")
    # the curves
    names = {o.name for o in bpy.data.objects}
    ui(bpy.ops.surfcore.helper_curves, 'INVOKE_DEFAULT', True)
    yield 0.6
    new = lambda: [o for o in bpy.data.objects if o.name not in names and "sc_curve" in o]
    n = len(new())
    op = bpy.context.window_manager.operators[-1]
    ok(op.bl_idname == "SURFCORE_OT_helper_curves" and n > 10, "Create Helper Curves", n)
    op.others = False
    ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.6
    m = len(new())
    ok(0 < m < n, "options window: without the pedestrian lines", m)
    ok(all(o.select_get() for o in new()), "   picked")
    yield 0.4
    shot("5_curves")
    yield from settled()
    yield from key('Z', ctrl=True)
    ok(not new() and bpy.context.scene.surfcore_helper.ped, "Ctrl+Z: the curves are gone, the lines stay", len(new()))
    yield from settled()
    ui(bpy.ops.surfcore.helper_remove, 'INVOKE_DEFAULT', True)
    yield 0.4
    h = bpy.context.scene.surfcore_helper
    ok(not h.side and not h.ped and dh.STATE["result"] is None and len(bpy.data.objects) == len(names), "Remove Helpers: everything off, no object left")
    yield from key('Z', ctrl=True)
    yield from settled()
    ok(bpy.context.scene.surfcore_helper.side and dh.STATE["result"] is not None, "Ctrl+Z: on again")
    ok(dh.STATE.get("error") is None, "no error in the timer", dh.STATE.get("error"))
    print(f"{count[0]} ok, {count[1]} failed")
