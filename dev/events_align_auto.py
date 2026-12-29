# SPDX-License-Identifier: GPL-3.0-or-later
"""Align's Auto Detect (Surfcore's own, user request 2026-12-29) with simulated mouse and keys: one click and Enter; Tab through what was found;
another master clicked; Esc; undo and redo; options changed while it is shown and afterwards; Query Edit; Auto Detect off; a stored Project /
Vector Y with nothing along Y; another tool in between; a curve to change; what is built from the surface; the Four Panes:

    python dev/run_checks.py --events dev/events_align_auto.py   (ALIGN_MM=1: in a millimetre scene; SHOT=folder keeps pictures)"""
import importlib
import json
import os

import bpy

KN = [0.0] * 4 + [1.0] * 4


def steps():
    import numpy as np
    from mathutils import Quaternion, Vector
    mod = lambda n: importlib.import_module(M + "." + n)
    aa, vm, ce, hist, ed, pr = (mod(n) for n in ("autoalign", "viewmath", "curveedit", "history", "edges", "prompts"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    at = {"region": next(r for r in area.regions if r.type == 'WINDOW')}
    if os.environ.get("ALIGN_MM"):
        bpy.context.scene.unit_settings.scale_length = 0.001
        area.spaces.active.clip_start, area.spaces.active.clip_end = 1.0, 100000.0
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    ob = lambda n: bpy.data.objects[n]
    cvs = lambda n: np.array(root.surface_tuple(ob(n), True)[6] if "sc_surface" in ob(n) else ce.world(ob(n))[2]) / k
    link = lambda n: json.loads(ob(n).get("sc_align", "{}"))
    last = lambda: bpy.context.window_manager.operator_properties_last("surfcore.align")
    shown = lambda: aa._now["st"]
    name = lambda: (lambda c: (c["kind"], c["name"], c["edge"][:2]))(shown().cands[shown().i]) if shown() is not None and shown().i is not None else None

    def send(kind, value, m, **mods):
        r = at["region"]
        win.event_simulate(type=kind, value=value, x=r.x + int(round(m[0])), y=r.y + int(round(m[1])), **mods)

    def click(p, **mods):
        m = vm.location_3d_to_region_2d(at["region"], at["region"].data, Vector(p) * k)
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.35

    def key(kind, **mods):
        r = at["region"]
        send(kind, 'PRESS', (r.width * 0.4, r.height * 0.4), **mods)
        yield 0.05
        send(kind, 'RELEASE', (r.width * 0.4, r.height * 0.4), **mods)
        yield 0.35

    def clear():
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
        ed.set_picked(bpy.context.scene, [])

    def start(tool="align", **kw):
        with bpy.context.temp_override(window=win, area=area, region=at["region"]):
            getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT', True, **kw)

    def redo(**kw):
        op = bpy.context.window_manager.operators[-1]
        for a, b in kw.items():
            setattr(op, a, b)
        with bpy.context.temp_override(window=win, area=area, region=at["region"]):
            bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)

    def plate(name, x, y, z=lambda x, y: 0.0):
        pts = [(x[0] + (x[1] - x[0]) * i / 3.0, y[0] + (y[1] - y[0]) * j / 3.0) for i in range(4) for j in range(4)]
        o = root.create_cage(name, (3, 3, KN, KN, 4, 4, [(a * k, b * k, z(a, b) * k) for a, b in pts], None), [bpy.context.scene.collection])
        root.rebuild_display(o)

    def line(name, pts):
        c = ce.new_curve(bpy.context, name, (3, KN, [tuple(q * k for q in p) for p in pts], None))
        c.name = name

    def empty():
        aa._now["last"] = ()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.context.view_layer.update()

    def ready():
        clear()
        bpy.context.view_layer.update()
        with bpy.context.temp_override(window=win, area=area, region=at["region"]):
            bpy.ops.ed.undo_push(message="test")
        return 0.5

    def state():
        """Everything stored on every object, its place, and what is picked."""
        return {o.name: (json.dumps(hist.keys_of(o), sort_keys=True, default=str), tuple(map(tuple, o.matrix_world))) for o in bpy.data.objects}

    picks = lambda: (sorted(o.name for o in bpy.context.selected_objects), ed.picked(bpy.context.scene))
    running = lambda: any(o.bl_idname == "SURFCORE_OT_align" for o in win.modal_operators)

    def shot(what):
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=win, area=area, region=at["region"]):
                bpy.ops.screen.screenshot(filepath=os.path.join(os.environ["SHOT"], f"auto_{what}.png"))

    def panels():
        plate("s", (0, 100), (0, 100), lambda x, y: 0.001 * y * (100 - y))
        plate("b", (104, 200), (0, 100), lambda x, y: 6.0 + 0.0015 * y * (100 - y))
        line("c", [(103, 0, 14), (103, 33, 16), (103, 66, 16), (103, 100, 14)])
        plate("low", (104, 200), (0, 100), lambda x, y: -12.0)

    rv = at["region"].data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((0.92, 0.3, 0.08, 0.2)).normalized(), Vector((100, 50, 0)) * k, 420 * k
    empty()
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="OBJECT")
    if last() is not None:
        for n in ("auto_detect", "alignment_type", "vector", "continuity", "curve_type", "partial"):
            last().property_unset(n)

    # one click and Enter
    panels()
    yield ready()
    was, before = state(), cvs("s")
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    ok(shown() is not None and shown().me["edge"] == "U1", "one click inside the surface near its right edge: that edge is to be changed", shown() and shown().me["edge"])
    ok(name() == ("EDGE", "b", "U0") and np.abs(cvs("s")[-4:, 0] - 104).max() < 1e-3, "   the neighbour's edge is found and the surface is shown aligned to it", name(), str(getattr(aa, "_now").get("seconds")))
    shot("one_click")
    n_ops = len(bpy.context.window_manager.operators)
    yield from key('RET')
    now = cvs("s")
    ok(shown() is None and not running() and link("s").get("master") == "b" and link("s")["master_edge"] == "U0" and np.abs(now[-4:, 0] - 104).max() < 1e-3, "Enter: accepted, with history, the tool has ended")
    op = bpy.context.window_manager.operators[-1]
    ok(op.bl_idname == "SURFCORE_OT_align" and len(bpy.context.window_manager.operators) == n_ops + 1, "   Align is the last operation")
    redo(continuity="G1")
    yield 0.4
    ok(link("s").get("level") == "G1" and ob("s")["sc_report"][:2] in ("G1", "G2"), "   afterwards Continuity G1 in the options window", ob("s").get("sc_report"))
    redo(master_edge="V0")
    yield 0.4
    ok(link("s").get("master_edge") == "V0" and link("s")["slave_edge"] == "U1", "   afterwards Master edge V0")
    redo(master_edge="AUTO", continuity="G0")
    yield 0.4
    ok(np.abs(cvs("s") - now).max() < 1e-6 and link("s").get("master_edge") == "U0", "   back to Auto and G0: as it was accepted", f"{np.abs(cvs('s') - now).max():.1e}")
    for _ in range(9):
        if np.abs(cvs("s") - before).max() < 1e-9:
            break
        yield from key('Z', ctrl=True)
    ok(state() == was, "Ctrl+Z: everything as before the tool")
    yield from key('Z', ctrl=True, shift=True)
    ok(link("s").get("master") == "b", "redo: aligned again in one step")
    ob("b").location.z += 5 * k
    bpy.context.view_layer.update()
    yield 0.3
    ok(abs(cvs("s")[-4, 2] - 11) < 1e-3, "the master moves: the surface follows", f"{cvs('s')[-4, 2]:.3f}")
    # Query Edit
    clear()
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        opened = hist.reopen(bpy.context, ob("s"))
    yield 0.4
    same = np.abs(cvs("s")[-4:, 0] - 104).max()
    redo(continuity="G1")
    yield 0.4
    ok(opened and same < 1e-3 and link("s").get("level") == "G1" and link("s")["master"] == "b", "Query Edit opens it; its options work", hist._last)

    # Tab
    empty()
    panels()
    yield ready()
    was = state()
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    seen = [name()]
    for _ in range(12):
        yield from key('TAB')
        if name() == seen[0]:
            break
        seen.append(name())
    ok(bpy.context.mode == 'OBJECT' and len(seen) >= 3 and name() == seen[0] and {("EDGE", "b", "U0"), ("CURVE", "c", ""), ("EDGE", "low", "U0")} <= set(seen), "Tab goes through all that was found and round", seen)
    yield from key('TAB', shift=True)
    ok(name() == seen[-1], "Shift+Tab: back", name())
    while name() != ("CURVE", "c", ""):
        yield from key('TAB')
    x = cvs("s")
    ok(np.abs(x[-4:, 0] - 103).max() < 1e-2 and x[-4, 2] > 13.5, "   the curve: the edge lies on it", x[-4].round(2).tolist())
    shot("curve")
    # another master by a click; the slave's other edge by a click
    yield from key('TAB', shift=True)
    yield from click((195, 50, 6.5))
    ok(name() is not None and name()[1] == "b" and name()[2] == "U1", "a click on the master near another of its edges: that edge", name())
    yield from click((150, 50, 9.7))
    ok(name() is not None and name()[1] == "b" and not shown().failed, "a click in its middle: the best it gives", name())
    m = vm.location_3d_to_region_2d(at["region"], rv, Vector((-60, 130, 0)) * k)
    keep = name()
    send('MOUSEMOVE', 'NOTHING', m)
    send('LEFTMOUSE', 'PRESS', m)
    yield 0.05
    send('LEFTMOUSE', 'RELEASE', m)
    yield 0.3
    ok(name() == keep, "a click on empty space changes nothing")
    yield from key('G')
    ok(name() == keep and len(win.modal_operators) == 1, "G (Blender's Move) does nothing while the result is shown", [o.bl_idname for o in win.modal_operators])
    yield from key('ESC')
    ok(shown() is None and not running() and state() == was and picks() == ([], []), "Esc: everything exactly as before", [n for n in was if state().get(n) != was[n]], picks())

    # a T-joint: the master's edge is much longer than the edge to change
    empty()
    plate("s", (0, 100), (0, 100), lambda x, y: 0.0)
    plate("long", (104, 200), (-80, 180), lambda x, y: 5.0)
    yield ready()
    was = state()
    last().property_unset("partial")
    ends = lambda: sorted(float(q[1]) for q in cvs("s")[[-4, -1]])
    start()
    yield 0.4
    yield from click((80, 50, 0))
    ok(name() == ("EDGE", "long", "U0") and last().partial and np.abs(np.subtract(ends(), (0, 100))).max() < 0.01, "a much longer edge: Partial by itself, the surface keeps its width", name(), ends())
    shot("t_joint")
    last().partial = False
    yield 0.5
    ok(np.abs(np.subtract(ends(), (-80, 180))).max() < 0.01, "   Partial switched off by hand: the whole edge, and it stays off", ends(), last().partial)
    yield from key('ESC')
    ok(state() == was and not last().partial, "   Esc: as before")
    start()
    yield 0.4
    yield from click((80, 50, 0))
    yield from key('RET')
    yield 0.3
    ok(link("s").get("opts", {}).get("partial") is True and np.abs(np.subtract(ends(), (0, 100))).max() < 0.01, "   Enter: accepted with Partial", ends())
    ok(not last().partial, "   the next run does not start with Partial", last().partial)
    redo(partial=False)
    yield 0.4
    ok(np.abs(np.subtract(ends(), (-80, 180))).max() < 0.01, "   switched off afterwards in the options window: the whole edge", ends())
    empty()
    panels()
    yield ready()
    was = state()

    # options changed in the window while the result is shown
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    last().continuity = "G2"
    yield 0.5
    ok(shown() is not None and link("s").get("level") == "G2", "Continuity G2 in the options window while it is shown: the shown result has it", link("s").get("level"))
    last().alignment_type = "PROJECT"
    yield 0.5
    ok(name() is not None and name()[0] == "SURFACE", "   Alignment Type Project: the same master, projected", name(), shown() and shown().failed)
    last().alignment_type = "EDGE"
    yield 0.5
    ok(name() == ("EDGE", "b", "U0"), "   back to Edge", name())
    last().continuity = "G0"
    yield 0.4
    last().auto_detect = False
    yield 0.5
    ok(shown() is None and running() and state() == was and "s" in picks()[0], "   Auto Detect switched off meanwhile: put back, it waits for the master by hand", picks())
    yield from key('ESC')
    last().auto_detect = True
    clear()
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    yield from key('BACK_SPACE')
    ok(shown() is None and running() and state() == was, "Backspace: the first click is taken back, the tool waits", running())
    yield from click((20, 50, 2.5))
    ok(shown() is not None and shown().me["edge"] == "U0" and shown().cands == [] and state() == was, "a click near the edge where nothing is: nothing is found, nothing changed", shown() and (shown().me["edge"], len(shown().cands)))
    yield from key('RET')
    ok(running() and state() == was, "   Enter: it still waits for the master")
    yield from click((108, 50, 9.7))
    ok(name() == ("EDGE", "b", "U0"), "   the master clicked by hand, however far", name())
    yield from key('ESC')
    ok(state() == was, "   Esc: as before")

    # another tool in between
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    changed = state() != was
    start("curve_offset")
    yield 0.4
    ok(changed and shown() is None and not running() and state() == was, "another tool is chosen while the result is shown: everything is put back", [o.bl_idname for o in win.modal_operators])
    yield from key('ESC')

    # the next one at once: Align, click, Enter, Align, click, Enter
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    yield from key('RET')
    start()
    yield 0.4
    ok(running() and not link("low"), "Align again: what the last run left picked is no input", picks())
    yield from key('ESC')

    # stored Project / Vector Y, nothing along Y
    empty()
    plate("s", (0, 100), (0, 100), lambda x, y: 10.0)
    plate("floor", (-150, 350), (-150, 250), lambda x, y: 1e-4 * x * x)
    yield ready()
    last().alignment_type, last().vector = "PROJECT", "Y"
    was = state()
    start()
    yield 0.4
    yield from click((80, 50, 10))
    ok(name() == ("SURFACE", "floor", "") and shown().cands[shown().i]["vector"] != "Y" and shown().info["seconds"] < 0.3,
       "stored Project along Y, nothing there: the surface below is found at once in another direction", name() and shown().cands[shown().i]["vector"], shown().info)
    yield from key('RET')
    yield 0.3
    ok(link("s").get("mode") == "PROJECT" and link("s")["vector"] != "Y" and last().vector == "Y" and last().alignment_type == "PROJECT", "   accepted; the stored option stays Y", link("s").get("vector"), last().vector)
    made = [o.name for o in bpy.data.objects if "sc_cos" in o]
    ok(len(made) == 1, "   one curve on surface on the master", made)
    yield from key('Z', ctrl=True)
    ok(state() == was, "   one Ctrl+Z takes it all away", sorted(set(state()) ^ set(was)))
    last().alignment_type, last().vector = "EDGE", "VIEW"
    start()
    yield 0.4
    yield from click((80, 50, 10))
    yield from key('RET')
    yield 0.3
    ok(link("s").get("mode") == "PROJECT" and last().alignment_type == "EDGE", "stored Edge, only a surface below: projected for this run, Edge stays stored", link("s").get("mode"), last().alignment_type)

    # Auto Detect off: as Alias, but the click says the edge
    empty()
    plate("s", (0, 100), (0, 100))
    plate("m", (104, 200), (0, 100))
    yield ready()
    last().auto_detect = False
    start()
    yield 0.4
    yield from click((50, 94, 0))
    ok(shown() is None and running() and not link("s"), "Auto Detect off: the first click only picks")
    yield from click((108, 50, 0))
    ok(not running() and link("s").get("slave_edge") == "V1" and link("s")["master"] == "m", "   the second click aligns the edge that was clicked (V1), not the nearest to the master (U1)", link("s").get("slave_edge"), link("s").get("master_edge"))
    redo(continuity="G1")
    yield 0.4
    ok(link("s").get("slave_edge") == "V1" and link("s")["level"] == "G1", "   also with an option changed afterwards")
    last().auto_detect = True

    # a trimmed master, a hole near the click
    empty()
    plate("s", (0, 100), (0, 100))
    plate("m", (90, 300), (0, 100), lambda x, y: 8.0)
    ob("m")["sc_trim"] = json.dumps({"loops": [[[0.07, 0], [1, 0], [1, 1], [0.07, 1]]]})
    root.rebuild_display(ob("m"))
    yield ready()
    start()
    yield 0.4
    yield from click((94, 50, 0))
    ok(name() is not None and name()[2][:1] == "T" and np.abs(cvs("s")[-4:, 0] - 104.7).max() < 1e-2, "a trimmed neighbour: onto its trim edge", name(), cvs("s")[-4].round(2).tolist())
    yield from key('RET')
    h = link("s")
    ok(h.get("mode") == "TRIM" and h.get("stretch"), "   accepted, the history names that edge")
    clear()
    now = cvs("s")
    del ob("s")["sc_tool"]
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        opened = hist.reopen(bpy.context, ob("s"))
    yield 0.3
    ok(opened and np.abs(cvs("s") - now).max() < 1e-6 and link("s").get("stretch") == h["stretch"], "   Query Edit from the history alone: the same", hist._last)

    # a curve to change
    empty()
    line("q", [(-20, 50, 5), (-50, 55, 5), (-80, 60, 20), (-110, 60, 30)])
    plate("b", (0, 100), (0, 100), lambda x, y: 5.0)
    yield ready()
    was, q0 = state(), cvs("q")
    start()
    yield 0.4
    yield from click(tuple(np.array(root.sc.curve_eval(ce.world(ob("q")), 0.1, 0)[0]) / k))
    ok(name() == ("EDGE", "b", "U0") and np.linalg.norm(cvs("q")[0] - (0, 50, 5)) < 1e-3, "a curve clicked near its end: onto the edge beside that end", name(), cvs("q")[0].round(3).tolist())
    last().attach = 0.25
    yield 0.4
    ok(np.linalg.norm(cvs("q")[0] - (0, 25, 5)) < 1e-3, "   Attach Point 0.25 while it is shown", cvs("q")[0].round(3).tolist())
    shot("curve_end")
    yield from key('RET')
    ok(json.loads(ob("q").get("sc_build", "{}")).get("edge") == "U0" and np.linalg.norm(cvs("q")[0] - (0, 25, 5)) < 1e-3, "   accepted there, with history", cvs("q")[0].round(3).tolist())
    redo(attach=0.75)
    yield 0.4
    ok(np.linalg.norm(cvs("q")[0] - (0, 75, 5)) < 1e-3, "   Attach Point 0.75 afterwards")
    for _ in range(5):
        if state() == was:
            break
        yield from key('Z', ctrl=True)
    ok(state() == was, "   Ctrl+Z: back")

    # what is built from the surface goes with what is shown and comes back
    empty()
    panels()
    plate("t", (-90, -4), (0, 100))
    clear()
    for n in ("t", "s"):
        ob(n).select_set(True)
    bpy.context.view_layer.objects.active = ob("s")
    root.remember_selection(bpy.context.view_layer)
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G1")
    clear()
    ob("s").select_set(True)
    bpy.context.view_layer.objects.active = ob("s")
    root.remember_selection(bpy.context.view_layer)
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=-20 * k)
    built = [o.name for o in bpy.data.objects if "sc_build" in o]
    yield ready()
    was = state()
    off = cvs(built[0]) if built else None
    start()
    yield 0.4
    yield from click((80, 50, 2.5))
    yield 0.3
    ok(built and shown().me["name"] == "s" and name() == ("EDGE", "b", "U0") and np.abs(cvs(built[0]) - off).max() > 1, "an offset built from the surface follows what is shown", built, name(), shown().me["name"], np.abs(cvs(built[0]) - off).max(), cvs(built[0])[-4:].round(1).tolist(), off[-4:].round(1).tolist())
    names = {c["name"] for c in shown().cands}
    ok(not names & {"t", *built}, "   neither it nor the surface aligned to this one is proposed", [(c["name"], c["kind"], c["edge"], c.get("own"), round(c["cost"], 3)) for c in shown().cands])
    yield from key('ESC')
    yield 0.3
    now = state()
    ok(now == was, "   Esc: all of them exactly as before", [n for n in was if now.get(n) != was[n]])

    # other ways to begin
    empty()
    panels()
    yield ready()
    was = state()
    ob("low").select_set(True)
    bpy.context.view_layer.objects.active = ob("low")
    root.remember_selection(bpy.context.view_layer)
    start()
    yield 0.4
    yield from click((80, 12, 1))
    ok(shown() is not None and shown().me["name"] == "s" and shown().me["edge"] == "V0", "one surface picked before: the click decides; near a corner the nearer edge", shown() and (shown().me["name"], shown().me["edge"]))
    yield from click((80, 50, 2.5))
    ok(shown().me["edge"] == "U1" and name() == ("EDGE", "b", "U0"), "   a click near another edge of the same surface: that one is changed instead", shown().me["edge"], name())
    d0 = rv.view_distance
    send('WHEELUPMOUSE', 'PRESS', (400, 400))
    yield 0.4
    ok(rv.view_distance != d0 and name() == ("EDGE", "b", "U0"), "   the view can be zoomed meanwhile")
    rv.view_distance = d0
    yield 0.2
    yield from click((50, 50, 2.5), shift=True)
    ok(shown() is None and running() and state() == was, "   Shift+click on it takes the first click back")
    yield from key('ESC')
    ok([n for n in picks()[0] if ' surface' not in n] == ['low'] and state() == was, "   Esc: what was picked before the tool is picked again", picks())
    clear()
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    start()
    yield 0.4
    edge = np.array(ed.edge_points(root.surface_tuple(ob("s"), True), "U1", 3))[1] / k
    yield from click(edge)
    ok(shown() is not None and shown().me["edge"] == "U1" and name() == ("EDGE", "b", "U0"), "Pick > Edge: the edge itself clicked", name())
    yield from click(np.array(ed.edge_points(root.surface_tuple(ob("b"), True), "V1", 3))[1] / k)
    ok(name() == ("EDGE", "b", "V1"), "   another edge clicked as the master", name())
    yield from key('RET')
    ok(link("s").get("master_edge") == "V1" and link("s")["slave_edge"] == "U1", "   accepted", link("s").get("master_edge"))
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    # a file opened, the add-on's own end: no overlay is left
    empty()
    panels()
    yield ready()
    was = state()

    # the scaled view (Set Non Proportional View)
    np_ = mod("nonprop")
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        bpy.ops.surfcore.set_nonproportional('INVOKE_DEFAULT')
    yield 0.2
    c = vm.location_3d_to_region_2d(at["region"], rv, Vector((100, 50, 0)) * k)
    send('MOUSEMOVE', 'NOTHING', (c.x - 260, c.y - 90))
    yield 0.1
    send('LEFTMOUSE', 'PRESS', (c.x - 260, c.y - 90))
    for f in (0.3, 0.6, 1.0):
        send('MOUSEMOVE', 'NOTHING', (c.x - 260 + 520 * f, c.y - 90 + 180 * f))
        yield 0.05
    send('LEFTMOUSE', 'RELEASE', (c.x + 260, c.y + 90))
    yield 0.5
    stretched = vm.stretched(at["region"]) is not None
    start()
    yield 0.4
    M_ = vm.projection(at["region"], rv)
    h = M_ @ np.array([*(np.array((99.7, 50, 2.5)) * k), 1.0])           # (surfaces are lines there: a click takes the border)
    m = ((h[0] / h[3] + 1) / 2 * at["region"].width, (h[1] / h[3] + 1) / 2 * at["region"].height)
    send('MOUSEMOVE', 'NOTHING', m)
    yield 0.1
    send('LEFTMOUSE', 'PRESS', m)
    yield 0.05
    send('LEFTMOUSE', 'RELEASE', m)
    yield 0.5
    ok(stretched and shown() is not None and shown().me["edge"] == "U1" and name() == ("EDGE", "b", "U0"), "the scaled view: the same", stretched, name(), shown() and shown().me["name"], picks(), pr.waiting["tool"], m)
    shot("scaled")
    yield from key('ESC')
    ok(state() == was, "   Esc: as before")
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        bpy.ops.surfcore.toggle_nonproportional('INVOKE_DEFAULT')
    yield 0.4

    # the Four Panes
    with bpy.context.temp_override(window=win, area=area, region=at["region"]):
        rv.view_perspective = 'PERSP'
        bpy.ops.screen.region_quadview()
    yield 0.8
    panes = [r for r in area.regions if r.type == 'WINDOW' and r.width > 1]
    views = {}
    for i, r in enumerate(panes):
        d = r.data
        if i == len(panes) - 1:
            d.view_perspective, d.view_rotation = 'PERSP', Quaternion((0.92, 0.3, 0.08, 0.2)).normalized()
        d.view_location, d.view_distance = Vector((100, 50, 0)) * k, 420 * k
        M_ = np.array(d.view_rotation.to_matrix())
        views[i] = "perspective" if d.view_perspective == 'PERSP' else "top" if abs(M_[2, 2]) > 0.99 else "side"
    yield 0.6
    done = []
    for i, r in enumerate(panes):
        n = np.array(r.data.view_rotation.to_matrix())[:, 2]
        if abs(n[2]) < 0.3:                             # (from the side the plates are lines)
            continue
        at["region"] = r
        start()
        yield 0.4
        yield from click((80, 50, 2.5))
        good = name() == ("EDGE", "b", "U0") and shown().me["edge"] == "U1"
        yield from key('ESC')
        done.append((views[i], good, state() == was))
    ok(len(done) >= 1 and all(a and b for _n, a, b in done), "Four Panes: in each pane where the surface is seen", done)
    shot("panes")
    at["region"] = panes[0]
    with bpy.context.temp_override(window=win, area=area, region=panes[0]):
        bpy.ops.screen.region_quadview()
    yield 0.5
    print("DONE")
