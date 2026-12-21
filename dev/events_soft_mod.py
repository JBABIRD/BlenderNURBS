# SPDX-License-Identifier: GPL-3.0-or-later
"""Soft Proportional Modification with simulated input: python dev/run_checks.py --events dev/events_soft_mod.py"""
import importlib
import os

import bpy
import numpy as np

sm = importlib.import_module(M + ".softmod")
fo = importlib.import_module(M + ".floatopts")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    from mathutils import Quaternion
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0.03, 0.03, 0), 0.15
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4]
    base = np.array([(0.01 * i, 0.01 * j, 0.0) for i in range(7) for j in range(7)])
    ob = root.create_cage("plate", (3, 3, kn, kn, 7, 7, [tuple(p) for p in base], None), [bpy.context.scene.collection])
    root.rebuild_display(ob)
    exact = root.cage_points(ob)
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    root.remember_selection(bpy.context.view_layer)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_push(message="plate")
    yield 0.3
    out, name = [], ob.name

    def ok(what, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", what, got)

    def ev(type, value, at=None, **kw):
        at = at if at is not None else (region.x + 300, region.y + region.height // 2)
        win.event_simulate(type=type, value=value, x=int(round(at[0])), y=int(round(at[1])), **kw)

    def click(at, button='LEFTMOUSE', **kw):
        ev('MOUSEMOVE', 'NOTHING', at, **kw)
        yield 0.1
        ev(button, 'PRESS', at, **kw)
        yield 0.1
        ev(button, 'RELEASE', at, **kw)
        yield 0.2

    def drag(a, d, button='LEFTMOUSE', last=None):
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev(button, 'PRESS', a)
        yield 0.1
        for f in (0.3, 0.7, 1.0):
            ev('MOUSEMOVE', 'NOTHING', (a[0] + d[0] * f, a[1] + d[1] * f))
            yield 0.1
        ev(last or button, 'PRESS' if last else 'RELEASE', (a[0] + d[0], a[1] + d[1]))
        yield 0.2
        if last:
            ev(button, 'RELEASE', (a[0] + d[0], a[1] + d[1]))
            yield 0.1

    def key(n, at=None, **kw):
        ev(n, 'PRESS', at, **kw)
        yield 0.1
        ev(n, 'RELEASE', at, **kw)
        yield 0.15

    def button(label):
        with bpy.context.temp_override(window=win, area=area, region=region):
            b = next(b for b in sm._rects(bpy.context, region, area) if b[0] == label)
        yield from click((region.x + b[2] + b[4] / 2, region.y + b[3] + b[5] / 2))

    def moved():
        o = bpy.data.objects[name]
        return np.array(root.cage_points(o)) - base

    def start(**kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return bpy.ops.surfcore.soft_mod('INVOKE_DEFAULT', True, **kw)

    def shot(tail=""):
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"].replace(".png", tail + ".png"))
    at = lambda i: np.array(sm.ACTIVE["session"].pixels(region, rv)[name][i]) + (region.x, region.y)
    print("invoke", start())
    yield 0.4
    s = sm.ACTIVE["session"]
    ok("running, step 1", s is not None and s.phase == "ACTIVE")
    yield from click(at(24))
    ok("a click picks the active CV", s.sets["a"] == {name: {24}}, s.sets)
    yield from key('SPACE')
    ok("the space bar accepts", s.phase == "PASSIVE", s.phase)
    yield from drag(at(8) - 8, at(40) - at(8) + 16)
    ok("a box picks the passive CVs", len(s.sets["p"].get(name, ())) == 24, s.sets["p"])
    yield from button("Clear")
    ok("Clear", not any(s.sets["p"].values()), s.sets["p"])
    yield from button("Grow")
    yield from button("Grow")
    ok("Grow twice: 12 passive CVs", len(s.sets["p"][name]) == 12, s.sets["p"])
    shot("_pick")
    yield from button("Accept Passive CVs")
    ok("Accept Passive CVs", s.phase == "MOVE", s.phase)
    one = float(np.linalg.norm(at(31) - at(24))) / 0.01                  # pixels per unit
    yield from drag(at(0) + (-60, 0), (80, 40))
    D = moved()
    want = np.zeros(49)
    want[24], want[[17, 23, 25, 31]], want[[10, 38, 22, 26, 16, 18, 30, 32]] = 1, 2 / 3, 1 / 3
    ok("left drag: free, weights 1, 2/3, 1/3, 0", np.abs(D - want[:, None] * (80 / one, 40 / one, 0)).max() < 1e-6, (D[24], 80 / one, 40 / one))
    yield from drag(at(0) + (-60, 0), (50, 50), 'MIDDLEMOUSE')
    ok("middle drag: horizontal only", np.abs(moved()[24] - (130 / one, 40 / one, 0)).max() < 1e-6, moved()[24])
    yield from drag(at(0) + (-60, 0), (50, 50), 'RIGHTMOUSE', last='ESC')
    ok("Esc in a drag takes it back", np.abs(moved()[24] - (130 / one, 40 / one, 0)).max() < 1e-6 and sm.ACTIVE["session"] is s, moved()[24])
    yield from key('Z', ctrl=True)
    ok("Ctrl+Z: one drag back", np.abs(moved()[24] - (80 / one, 40 / one, 0)).max() < 1e-6 and sm.ACTIVE["session"] is s, moved()[24])
    yield from key('TAB')
    for n, c in (('ZERO', "0"), ('SPACE', " "), ('ZERO', "0"), ('SPACE', " "), ('PERIOD', "."), ('ZERO', "0"), ('ONE', "1")):
        win.event_simulate(type=n, value='PRESS', unicode=c, x=region.x + 300, y=region.y + region.height // 2)
        yield 0.05
        win.event_simulate(type=n, value='RELEASE', x=region.x + 300, y=region.y + region.height // 2)
        yield 0.05
    yield from key('RET')
    if abs(moved()[24, 2] - 0.01) > 1e-6:
        yield from key('RET')                                            # (the first one ends the text field)
    ok("Tab, typed 0 0 .01: absolute", np.abs(moved() - want[:, None] * (0, 0, 0.01)).max() < 1e-6, moved()[24])
    sm.settings(bpy.context).exponent = 2.0                             # as from the sidebar
    yield 0.2
    ok("Exponent 2 while the tool runs", np.abs(moved()[:, 2] - want ** 2 * 0.01).max() < 1e-6)
    rv.view_rotation = Quaternion((0.82, 0.42, 0.18, 0.34))
    yield 0.4
    shot()
    yield from button("Preview Original")
    ok("Preview Original", np.abs(moved()).max() == 0.0 and s.preview)
    yield from button("Hide Original")
    ok("Hide Original", abs(moved()[24, 2] - 0.01) < 1e-6)
    yield from key('ESC')
    yield 0.3
    ops = [o.bl_idname for o in bpy.context.window_manager.operators]
    ok("Esc ends the tool, the result stays, it is the last operation", sm.ACTIVE["session"] is None and not sm._handles and ops and
       ops[-1] == "SURFCORE_OT_soft_mod" and abs(moved()[24, 2] - 0.01) < 1e-6, ops)
    op = bpy.context.window_manager.operators[-1]
    op.properties.exponent = 1.0
    op.properties.move = (0.0, 0.0, 0.02)
    fo._redo(bpy.context.window_manager)
    yield 0.5
    ok("changed in the options window: exponent 1, 20 mm", np.abs(moved() - want[:, None] * (0, 0, 0.02)).max() < 1e-6, moved()[24])
    op = bpy.context.window_manager.operators[-1]
    op.properties.falloff_type, op.properties.auto_minimum = "SMOOTHSTEP", False
    fo._redo(bpy.context.window_manager)
    yield 0.5
    t = lambda x: 3 * x * x - 2 * x ** 3
    ok("once more: SmoothStep without Auto Minimum Weight", np.abs(moved()[[24, 17, 10], 2] - 0.02 * np.array([1, 1 - t(0.5), 0])).max() < 1e-6, moved()[[24, 17, 10], 2])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo()
    yield 0.4
    ok("undo: the exact old CVs, no history", root.cage_points(bpy.data.objects[name]) == exact and sm.KEY not in bpy.data.objects[name], np.abs(moved()).max())
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.redo()
    yield 0.4
    ok("redo brings it back", abs(moved()[24, 2] - 0.02) < 1e-6 and sm.KEY in bpy.data.objects[name], moved()[24])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.context.view_layer.objects.active = bpy.data.objects[name]
        bpy.ops.surfcore.history_edit('INVOKE_DEFAULT')
    yield 0.8
    s = sm.ACTIVE["session"]
    ok("Query Edit opens it with its options", s is not None and s.phase == "MOVE" and s.st.falloff_type == "SMOOTHSTEP" and not s.st.auto_minimum)
    if s is not None:
        yield from button("Discard All Changes")
        ok("Discard All Changes: the old CVs", np.abs(moved()).max() < 1e-9, np.abs(moved()).max())
        yield from drag(at(0) + (-60, 0), (30, 0))
        far = moved()[24].copy()
        with bpy.context.temp_override(window=win, area=area, region=region):
            print("another tool", bpy.ops.surfcore.transform_cv('INVOKE_DEFAULT'))
        yield 0.5
        ok("another tool ends it, the result stays", sm.ACTIVE["op"] is None and not sm._handles and np.abs(far).max() > 1e-4
           and np.abs(moved()[24] - far).max() < 1e-6, (far, moved()[24]))
    # ---- started with nothing picked: the click picks the surface, the space bar goes on; the options in the sidebar
    if bpy.context.mode != 'OBJECT':
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.object.mode_set(mode='OBJECT')
    rv.view_rotation = Quaternion((1, 0, 0, 0))
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    yield 0.3
    start()
    yield 0.3
    ok("nothing picked: it waits", sm.ACTIVE["op"] is not None and sm.ACTIVE["session"] is None)
    mid = (region.x + region.width // 2 + 20, region.y + region.height // 2 + 17)
    yield from click(mid)
    yield from key('SPACE', mid)
    s = sm.ACTIVE["session"]
    ok("the surface clicked, space bar: step 1", s is not None and list(s.parts) == [name] and s.phase == "ACTIVE", s and list(s.parts))
    area.spaces.active.show_region_ui = True
    yield 0.3
    ui = next(r for r in area.regions if r.type == 'UI')
    ui.active_panel_category = "Surfacing"
    yield 0.8
    drawn, plain = [], sm.draw_settings
    sm.draw_settings = lambda layout, st, picks=True: (drawn.append(type(layout).__name__), plain(layout, st, picks))[1]
    wm = bpy.context.window_manager
    w = fo.find_window(wm)
    if w is not None:
        w.screen.areas[0].tag_redraw()
        yield 0.5
        ok("the floating Tool Options window shows the tool's control", fo._st["title"] == "Soft Proportional Modification" and "_Layout" in drawn, (fo._st["title"], drawn[:3]))
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=w, area=w.screen.areas[0], region=w.screen.areas[0].regions[-1]):
                bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"].replace(".png", "_float.png"))
    else:
        ok("the floating Tool Options window is open", False)
    fo.prefs().float_options = False
    yield 0.8
    del drawn[:]
    area.tag_redraw()
    yield 0.4
    ok("without it the control stands in the sidebar", fo.find_window(wm) is None and "UILayout" in drawn, drawn[:3])
    shot("_side")
    fo.prefs().float_options = True
    sm.draw_settings = plain
    with bpy.context.temp_override(window=win, area=area, region=region):
        rects = sm._rects(bpy.context, region, area)
    ok("the buttons stand beside the sidebar", max(r[2] + r[4] for r in rects) <= region.width - ui.width, (rects[-1], region.width, ui.width))
    yield from key('ESC', mid)
    ok("Esc without a change", sm.ACTIVE["op"] is None)
    # ---- from Edit Mode: the CVs picked there are the active ones
    o = bpy.data.objects[name]
    root.set_controls(o, True)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode(mode="CV")
        import bmesh
        bm = bmesh.from_edit_mesh(o.data)
        bm.verts.ensure_lookup_table()
        for v in bm.verts:
            v.select_set(v.index == 30)
        bmesh.update_edit_mesh(o.data)
    yield 0.3
    start()
    yield 0.3
    s = sm.ACTIVE["session"]
    ok("from Edit Mode: its picked CV is the active one", s is not None and bpy.context.mode == 'OBJECT' and s.sets["a"] == {name: {30}}, s and s.sets)
    yield from key('ESC', mid)
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
