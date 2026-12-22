# SPDX-License-Identifier: GPL-3.0-or-later
"""Dynamic Section's handles, the Cross Section Editor and the Deviation Table with simulated input (a window opens):
python dev/run_checks.py --events dev/events_evaluate2.py   (SHOT=file.png: pictures of the view)"""
import importlib
import os

import bpy
import numpy as np

D = importlib.import_module(M + ".dynsection")
X = importlib.import_module(M + ".xsections")
T = importlib.import_module(M + ".devtable")
ce = importlib.import_module(M + ".curveedit")


def steps():
    from mathutils import Quaternion
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    area.spaces.active.show_region_ui = True
    ui = next(r for r in area.regions if r.type == 'UI')
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((0.7071068, 0.7071068, 0, 0))            # front
    rv.view_location, rv.view_distance = (0.05, 0.05, 0.02), 0.35
    K4 = [0.0] * 4 + [1.0] * 4
    pts = [(0.1 * i / 3, 0.1 * j / 3, 0.02 * (i % 3 > 0) + 0.005 * j) for i in range(4) for j in range(4)]
    ob = root.create_cage("plate", (3, 3, K4, K4, 4, 4, pts, None), [bpy.context.scene.collection])
    root.rebuild_display(ob)
    yield 0.5
    ui.active_panel_category = "Surfacing"
    ds, xs = bpy.context.scene.surfcore_dynsec, bpy.context.scene.surfcore_xsec
    out = []

    def ok(what, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", what, got)

    def pick(obs):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[-1]
        root.remember_selection(bpy.context.view_layer)

    def ev(type, value, at, **kw):
        win.event_simulate(type=type, value=value, x=int(round(at[0])), y=int(round(at[1])), **kw)

    def drag(a, d, last=None):
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', a)
        yield 0.1
        for f in (0.4, 1.0) if d != (0, 0) else ():
            ev('MOUSEMOVE', 'NOTHING', (a[0] + d[0] * f, a[1] + d[1] * f))
            yield 0.1
        at = (a[0] + d[0], a[1] + d[1])
        if last:
            ev(last, 'PRESS', at)
            yield 0.1
            ev(last, 'RELEASE', at)
            yield 0.1
        ev('LEFTMOUSE', 'RELEASE', at)
        yield 0.2

    def key(n, at, char=None):
        ev(n, 'PRESS', at, **({"unicode": char} if char else {}))
        yield 0.1
        ev(n, 'RELEASE', at)
        yield 0.1

    def shot(tail):
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"].replace(".png", tail + ".png"))

    def run(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def handle(*key_):
        return tuple(np.array(D.layout(ds, region, rv)[key_]) + (region.x, region.y))
    pick([ob])
    print("invoke", run(bpy.ops.surfcore.dynamic_section, 'INVOKE_DEFAULT'))
    yield 0.5
    ok("the tool runs", D.STATE["op"] is not None and ds.shown)
    z0, px = ds.tz, D.planeman._units_per_px(region, rv, D.frame(ds)[0])
    shot("_dyn")
    a = handle("arrow", 2)
    yield from drag(a, (0, 40))
    moved = round(a[1] + 40) - round(a[1])
    ok("arrow", abs(ds.tz - z0 - moved * px) < 1.5 * px, (ds.tz - z0, moved * px))
    at = handle("arrow", 2)
    for n, c in (("MINUS", "-"), ("THREE", "3")):
        yield from key(n, at, c)
    ok("typed -3 mm", abs(ds.tz - z0 + 0.003) < 1e-6, ds.tz - z0)
    yield from key('RET', at)
    ok("Enter takes the amount, the tool goes on", D.STATE["op"] is not None)
    yield from drag(handle("circle", 0), (60, 0))
    ok("ball", abs(np.degrees(ds.rotate[0]) - 15) < 0.6, np.degrees(ds.rotate[:]))
    was = tuple(ds.rotate)
    yield from drag(handle("circle", 0), (60, 0), last='ESC')
    ok("Esc in a drag puts it back, the tool goes on", np.allclose(was, ds.rotate, atol=1e-6) and D.STATE["op"] is not None)
    shot("_turned")
    yield from key('ESC', at)
    ok("Esc ends the tool", D.STATE["op"] is None and not ds.shown)

    print("editor", run(bpy.ops.surfcore.cross_section_editor))
    for i, step in ((0, 0.02), (1, 0.03)):
        xs.index = i
        setattr(xs.groups[i], "step_" + "xyz"[i], step)
        run(bpy.ops.surfcore.xsec_apply)
    run(bpy.ops.surfcore.xsec_new, kind='DISCRETE', axis='Z')
    xs.groups[xs.index].location = 0.01
    run(bpy.ops.surfcore.xsec_value)
    xs.groups[0].curvature = True
    rv.view_rotation = Quaternion((0.82, 0.42, 0.18, 0.34)).normalized()
    yield 0.6
    ok("sections drawn", len(X.STATE["drawn"]) >= 3 and all(h[1] for h in X.STATE["drawn"].values()), len(X.STATE["drawn"]))
    shot("_editor")
    for kind in ("INCREMENT", "PLANAR", "RADIAL", "REFERENCE"):              # every kind's options are drawn once
        run(bpy.ops.surfcore.xsec_new, kind=kind)
        if kind == "INCREMENT":
            xs.groups[xs.index].auto_range = False
        yield 0.4
    run(bpy.ops.surfcore.cross_section_editor)

    sc = root.sc
    a = ce.new_curve(bpy.context, "a", sc.curve_from_cvs([(0, 0.01, 0.03), (0.05, 0.015, 0.03), (0.1, 0.02, 0.03)], 2, "uniform"))
    b = ce.new_curve(bpy.context, "b", sc.curve_from_cvs([(-0.05, 0, 0.03), (0.05, 0, 0.03), (0.15, 0, 0.03)], 2, "uniform"))
    pick([a, b])
    have = set(bpy.data.objects)
    run(bpy.ops.surfcore.dev_curve_curve, 'EXEC_DEFAULT')
    pick([o for o in bpy.data.objects if o not in have])
    print("table", run(bpy.ops.surfcore.deviation_table))
    wm = bpy.context.window_manager
    wm.surfcore_devtab_sort, wm.surfcore_devtab_reverse, wm.surfcore_devtab_index = 'G0', True, 0
    wm.surfcore_devtab_g0_min = 18.0
    yield 0.6
    ok("table", wm.surfcore_devtab_shown and len(wm.surfcore_devtab_rows) > 20 and wm.surfcore_devtab_rows[0].mark_g0)
    shot("_table")
    yield 0.2
    print(f"{sum(out)} of {len(out)} ok")
