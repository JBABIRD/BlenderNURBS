# SPDX-License-Identifier: GPL-3.0-or-later
"""History Visualizer's node graph (histgraph.py) with simulated input: python dev/run_checks.py --events dev/events_histviz.py
(SHOT=file.png keeps a picture of the view)"""
import importlib
import os
import time

import bpy

hg = importlib.import_module(M + ".histgraph")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    s = bpy.context.window_manager.surfcore_histviz
    ce = importlib.import_module(M + ".curveedit")
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)

    def picks():
        return {o.name for o in bpy.context.selected_objects if not o.get("sc_display")}
    curves = [ce.new_curve(bpy.context, n, sc.curve_from_cvs([(0.0, y, 0), (0.03, y, 0.005), (0.06, y, 0), (0.09, y, 0.005)], 3, "uniform"))
              for n, y in (("viz_a", 0.0), ("viz_b", 0.05))]
    yield 0.3
    for o in bpy.context.view_layer.objects:
        o.select_set(o in curves)
    bpy.context.view_layer.objects.active = curves[0]
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.skin('EXEC_DEFAULT')
    S = next(o for o in bpy.data.objects if root.is_surface(o))
    bpy.ops.ed.undo_push()
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        r = bpy.ops.surfcore.histviz_graph('INVOKE_DEFAULT')
    G = hg._state["board"]
    ok("opens over the view", r == {'RUNNING_MODAL'} and hg.running() and G.rect is not None, G.rect)
    yield 0.5

    def ev(kind, value, at, **kw):
        win.event_simulate(type=kind, value=value, x=round(region.x + at[0]), y=round(region.y + at[1]), **kw)

    def click(at, button='LEFTMOUSE', **kw):
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev(button, 'PRESS', at, **kw)
        yield 0.05
        ev(button, 'RELEASE', at, **kw)
        yield 0.5

    def drag(a, b, button='LEFTMOUSE', **kw):
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev(button, 'PRESS', a, **kw)
        yield 0.1
        for f in (0.5, 1.0):
            ev('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), **kw)
            yield 0.1
        ev(button, 'RELEASE', b, **kw)
        yield 0.5

    def mid(key):
        b = G.boxes[key]
        return G.to_px((b["x"] + b["w"] / 2, b["y"] - 10))

    def button(name):
        r = next(r for i, _l, r in G.bar()[1] if i == name)
        return (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
    tool = "tool:" + S.name
    yield from click(mid("viz_a"))
    ok("a click on an input node picks the curve", picks() == {"viz_a"}, picks())
    yield from click(mid(tool))
    ok("a click on the tool node picks the skin", picks() == {S.name}, picks())
    p, z = (G.boxes[S.name]["x"], G.boxes[S.name]["y"]), G.view[2]
    a = mid(S.name)
    yield from drag(a, (a[0] - 40, a[1] - 40))
    q = (G.boxes[S.name]["x"], G.boxes[S.name]["y"])
    ok("a node is dragged", abs((q[0] - p[0]) * z + 40) < 2 and abs((q[1] - p[1]) * z + 40) < 2, (p, q, z))
    a = mid("viz_a")
    ev('MOUSEMOVE', 'NOTHING', a)
    yield 0.1
    ev('WHEELUPMOUSE', 'PRESS', a)
    yield 0.3
    ok("the wheel zooms the graph", G.view[2] > 1.1 * z, (z, G.view[2]))
    before, dist = mid("viz_a"), area.spaces.active.region_3d.view_distance
    yield from drag(a, (a[0] + 60, a[1] + 20), 'MIDDLEMOUSE', shift=True, alt=True)
    after = mid("viz_a")
    ok("Shift+Alt+middle pans it, not the view", abs(after[0] - before[0] - 60) < 2 and abs(after[1] - before[1] - 20) < 2
       and area.spaces.active.region_3d.view_distance == dist, (before, after))
    yield from click(button("SEARCH"))
    for ch in "zz":
        ev('Z', 'PRESS', button("SEARCH"), unicode=ch)
        yield 0.05
        ev('Z', 'RELEASE', button("SEARCH"))
        yield 0.05
    yield 0.4
    ok("typing goes to Search: every node dimmed", s.filter == "zz" and not G.keep, (s.filter, G.keep))
    yield from click(button("SEARCH"))
    ok("Search closed: all nodes again", s.filter == "" and tool in G.keep, s.filter)
    yield from click(button("FIT"))
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    yield from click(mid(tool), 'RIGHTMOUSE')
    ok("the right button's menu leaves the window open", hg.running())
    ev('ESC', 'PRESS', mid(tool))                    # (the menu)
    yield 0.1
    ev('ESC', 'RELEASE', mid(tool))
    yield 0.3
    ok("Esc closed the menu only", hg.running())
    yield from click(mid(tool))
    a = mid(tool)
    limit = bpy.context.preferences.inputs.mouse_double_click_time / 1000.0
    for _turn in range(10):                          # (Blender's drawing can hold these steps up by half a second: then it was no double-click)
        t0 = time.perf_counter()
        for v in ('PRESS', 'RELEASE', 'PRESS', 'RELEASE'):
            ev('LEFTMOUSE', v, a)
            yield 0.05
        took = time.perf_counter() - t0              # (longer than the time between the two presses)
        yield 1.0
        if took < limit:
            break
    ok("the test's two clicks came within Blender's double-click time", took < limit, (took, limit))
    last = bpy.context.window_manager.operators[-1].bl_idname if bpy.context.window_manager.operators else None
    ok("a double-click opens the skin's tool, the window stays", last == "SURFCORE_OT_skin" and hg.running(), last)
    corner = (region.width - 30, region.height - 30)
    ok("a point beside it is the view's", not G.inside(corner))
    ev('MOUSEMOVE', 'NOTHING', a)
    yield 0.1
    ev('ESC', 'PRESS', a)
    yield 0.05
    ev('ESC', 'RELEASE', a)
    yield 0.3
    ok("Esc on it closes it", not hg.running() and hg._state["handler"] is None)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.histviz_graph('INVOKE_DEFAULT')
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.palette_tool('INVOKE_DEFAULT', label="Skin", op="surfcore.skin")
    yield 0.3
    ok("another tool closes it", not hg.running())
    pr = importlib.import_module(M + ".prompts")
    side = next(r for r in area.regions if r.type == 'UI')                # (the button is in the sidebar)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    with bpy.context.temp_override(window=win, area=area, region=region):
        r = bpy.ops.surfcore.skin('INVOKE_DEFAULT')
    yield 0.3
    ok("Skin waits for its picks", pr.waiting["tool"] == "surfcore.skin", (r, pr.waiting["tool"], picks()))
    with bpy.context.temp_override(window=win, area=area, region=side):
        bpy.ops.surfcore.histviz_graph('INVOKE_DEFAULT')
    yield 0.3
    ok("opened from the sidebar while Skin waits: Skin goes on waiting", hg.running() and pr.waiting["tool"] == "surfcore.skin", pr.waiting["tool"])
    with bpy.context.temp_override(window=win, area=area, region=side):
        bpy.ops.surfcore.histviz_graph('INVOKE_DEFAULT')
    yield 0.3
    ok("the button again: it closes, Skin still waits", not hg.running() and pr.waiting["tool"] == "surfcore.skin", pr.waiting["tool"])
    ev('ESC', 'PRESS', corner)
    yield 0.2
    mt, mm = (importlib.import_module(M + "." + n) for n in ("menutools", "mmenus"))
    seen = []

    class Lay:
        def __getattr__(self, _n):
            return lambda *a, **kw: (seen.append(a[0]) if a and isinstance(a[0], str) and "histor" in a[0].replace("histviz", "history") and "delete" not in a[0] else None, Lay())[1]
    mt.draw_box(Lay(), bpy.context)
    ok("the button, the Windows menu and the marking menu open the graph", seen == ["surfcore.histviz_graph"]
       and mm.map_command("HistoryVisualizer", [])["op"] == "surfcore.histviz_graph", seen)
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
