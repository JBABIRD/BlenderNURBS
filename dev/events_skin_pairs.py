# SPDX-License-Identifier: GPL-3.0-or-later
"""Skin with clicks as Alias 2027.1: every second click builds a surface and the tool goes on waiting; a box drag gives one surface through all
the curves in it: python dev/run_checks.py --events dev/events_skin_pairs.py"""
import importlib
import json

import bpy
import numpy as np

ce, pr, fo, vm, ed = (importlib.import_module(M + "." + n) for n in ("curveedit", "prompts", "floatopts", "viewmath", "edges"))


def steps():
    wm = bpy.context.window_manager
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_location, rv.view_distance, rv.view_rotation = 'ORTHO', (0.05, 0.12, 0), 0.5, (1, 0, 0, 0)
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)

    def ui(run, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return run(*a, **kw)
    cs = [ce.new_curve(bpy.context, f"c{i + 1}", sc.curve_from_cvs([(x * 0.001, 0.04 * i, z * 0.001) for x, z in ((0, 0), (30, 12), (60, 12 - 3 * i), (90, i))], 3, "uniform"))
          for i in range(7)]
    yield 0.4

    def px(x, y):
        q = vm.location_3d_to_region_2d(region, rv, (x, y, 0.0))
        return round(region.x + q[0]), round(region.y + q[1])

    def ev(kind, value, at, **kw):
        win.event_simulate(type=kind, value=value, x=at[0], y=at[1], **kw)

    def click(i, **kw):
        at = px(0.003, 0.04 * (i - 1))              # (near the start: the curves are at height 0 there)
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', at, **kw)
        yield 0.1
        ev('LEFTMOUSE', 'RELEASE', at, **kw)
        yield 0.5

    def key(name, **kw):
        ev(name, 'PRESS', px(0.05, -0.03), **kw)
        yield 0.1
        ev(name, 'RELEASE', px(0.05, -0.03), **kw)
        yield 0.4

    def box(i, j):
        a, b = px(-0.015, 0.04 * (i - 1) - 0.015), px(0.105, 0.04 * (j - 1) + 0.015)
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', a)
        yield 0.1
        for f in (0.02, 0.04, 0.3, 0.7, 1.0):
            ev('MOUSEMOVE', 'NOTHING', tuple(round(p + (q - p) * f) for p, q in zip(a, b)))
            yield 0.1
        ev('LEFTMOUSE', 'RELEASE', b)
        yield 0.1
        ev('MOUSEMOVE', 'NOTHING', (b[0] + 3, b[1] + 3))
        yield 0.6

    def nothing():
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        bpy.context.view_layer.objects.active = None
        ed.set_picked(bpy.context.scene, [])
        root.remember_selection(bpy.context.view_layer)
    skins = lambda: sorted("-".join(json.loads(o["sc_build"])["curves"]) for o in bpy.data.objects if "sc_build" in o)
    picked = lambda: sorted(o.name for o in bpy.context.selected_objects if root.is_curve(o) and not o.get("sc_display"))
    waits = lambda: pr.waiting["tool"] == "surfcore.skin"
    start = lambda: ui(bpy.ops.surfcore.skin, 'INVOKE_DEFAULT', True)
    told, status = [], pr.set_status

    def noted(context, text):
        told.append(text)
        status(context, text)
    pr.set_status = noted
    nothing()
    bpy.ops.ed.undo_push()
    yield 0.3
    start()
    yield 0.4
    yield from click(1)
    ok("one click: nothing built, it waits", not skins() and waits() and picked() == ["c1"], (skins(), picked()))
    yield from click(2)
    for _ in range(30):                         # (the first skin opens the options window too: slow on a busy computer)
        if waits():
            break
        yield 0.1
    ok("the second click builds 1-2, the tool waits for the next two", skins() == ["c1-c2"] and waits() and not picked(), (skins(), waits(), picked()))
    yield from click(3)
    ok("the third waits for its partner", skins() == ["c1-c2"] and waits() and picked() == ["c3"], (skins(), picked()))
    yield from click(3, shift=True)
    yield from click(3)
    ok("taken off and picked again: still one", skins() == ["c1-c2"] and picked() == ["c3"], (skins(), picked()))
    yield from click(4)
    ok("the fourth builds 3-4, nothing between 2 and 3", skins() == ["c1-c2", "c3-c4"] and waits(), skins())
    op = wm.operators[-1] if wm.operators else None
    ok("the last operation is Skin with its options", op is not None and op.bl_idname == "SURFCORE_OT_skin" and fo.current(wm)[1], op and op.bl_idname)
    # an option of the last skin changed while the tool waits: that skin only; the next pair takes it over
    if op is not None:
        op.properties.crown_mode, op.properties.crown_proportional = "PROPORTIONAL", 0.2
        ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.5
    crowned = lambda: sorted("-".join(json.loads(o["sc_build"])["curves"]) for o in bpy.data.objects if "crown" in json.loads(o.get("sc_build", "{}")))
    ok("Crown in the options window: 3-4 has it, 1-2 not; the tool still waits", crowned() == ["c3-c4"] and skins() == ["c1-c2", "c3-c4"] and waits(), (crowned(), skins(), waits()))
    # the same with the third curve picked already: it stays picked, no pair with an old curve
    last = lambda: wm.operators[-1].properties
    P = lambda name: np.array(root.surface_tuple(next(o for o in bpy.data.objects if "sc_build" in o and "-".join(json.loads(o["sc_build"])["curves"]) == name), world=True)[6])
    yield from click(5)
    was = P("c3-c4"), P("c1-c2")
    for h in (0.3, 0.2):
        last().crown_proportional = h
        ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.3
        ev('MOUSEMOVE', 'NOTHING', px(0.05, -0.03 - 0.01 * h))
        yield 0.3
        now = P("c3-c4"), P("c1-c2")
        far = [float(np.abs(a - b).max()) * 1000 for a, b in zip(now, was)]
        ok(f"Crown {h} with the fifth curve picked: 3-4 follows, 1-2 not, the pick is kept", skins() == ["c1-c2", "c3-c4"] and (far[0] > 1) == (h == 0.3) and far[1] < 1e-4
           and picked() == ["c5"] and waits(), (skins(), far, picked(), waits()))
    text = told[-1] if told else None
    ok("the prompt says that one curve is picked", text is not None and "1 of 2" in text, text)
    yield from click(6)
    ok("5-6 with the options changed since", skins() == ["c1-c2", "c3-c4", "c5-c6"] and crowned() == ["c3-c4", "c5-c6"], (skins(), crowned()))
    yield from key('Z', ctrl=True)
    ok("Ctrl+Z takes 5-6 back only", skins() == ["c1-c2", "c3-c4"], skins())
    ev('MOUSEMOVE', 'NOTHING', px(0.05, -0.03))
    yield 0.3
    ok("   nothing is picked then, the prompt says so", not picked() and "0 of 2" in told[-1], (picked(), told[-1]))
    yield from click(7)
    ok("after it one click builds nothing", skins() == ["c1-c2", "c3-c4"] and waits(), (skins(), picked()))
    yield from click(6)
    ok("the next pair in the order of the clicks", "c7-c6" in skins() and len(skins()) == 3, skins())
    yield from click(2)
    yield from click(5)
    ok("a curve on the edge of a skin is picked, not the skin", "c2-c5" in skins() and len(skins()) == 4, (skins(), picked()))
    yield from key('ESC')
    ok("Esc ends it, the skins stay", not waits() and len(skins()) == 4, (pr.waiting["tool"], skins()))
    n = len(skins())
    hi = importlib.import_module(M + ".history")
    ob = next(o for o in bpy.data.objects if "sc_build" in o and json.loads(o["sc_build"])["curves"] == ["c2", "c5"])
    good = ui(hi.reopen, bpy.context, ob)
    yield 0.5
    ok("Query Edit on a skin made by the waiting tool opens it, nothing waits", good and not waits() and len(skins()) == n and "sc_next" not in json.loads(ob["sc_tool"])["options"],
       (good, waits(), skins()))
    wm.operator_properties_last("surfcore.skin").crown_mode = "OFF"
    # four clicks in quick succession: the same pairs, none is lost while a skin is built
    for pause in (0.06, 0.02):
        for o in [o for o in bpy.data.objects if "sc_build" in o]:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
        nothing()
        bpy.ops.ed.undo_push()
        yield 0.3
        start()
        yield 0.4
        for i in (1, 2, 3, 4):
            at = px(0.003, 0.04 * (i - 1))
            ev('MOUSEMOVE', 'NOTHING', at)
            yield pause
            ev('LEFTMOUSE', 'PRESS', at)
            yield pause
            ev('LEFTMOUSE', 'RELEASE', at)
            yield pause
        yield 1.5
        ok(f"four quick clicks, {pause} s between press, release and the next: 1-2 and 3-4", skins() == ["c1-c2", "c3-c4"] and waits() and not picked(), (skins(), waits(), picked()))
        yield from key('ESC')
    # a box inside the tool: one surface through all
    for o in [o for o in bpy.data.objects if "sc_build" in o]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    nothing()
    bpy.ops.ed.undo_push()
    yield 0.3
    start()
    yield 0.4
    yield from box(1, 4)
    one = [o for o in bpy.data.objects if "sc_build" in o]
    spec = json.loads(one[0]["sc_build"]) if one else {}
    ok("a box over four curves: one surface through them, the tool waits", len(one) == 1 and sorted(spec["curves"]) == ["c1", "c2", "c3", "c4"]
       and spec.get("sections") == "ALIAS2027" and waits(), (spec, waits()))
    yield from click(5)
    yield from click(6)
    ok("then two clicks: a skin of their own", "c5-c6" in skins() and len(skins()) == 2, skins())
    # another tool ends it, also between the build and its next start
    ui(bpy.ops.surfcore.curve_fillet, 'INVOKE_DEFAULT', True)
    yield 0.4
    ok("another tool ends it", pr.waiting["tool"] == "surfcore.curve_fillet" and not any(m.bl_idname == "SURFCORE_OT_skin" for m in win.modal_operators),
       (pr.waiting["tool"], [m.bl_idname for m in win.modal_operators]))
    yield from key('ESC')
    # picked before the tool: at once, one surface; Multiple surfaces: any number, Enter
    nothing()
    for i in (4, 5, 6):
        cs_ = bpy.data.objects[f"c{i}"]
        cs_.select_set(True)
        bpy.context.view_layer.objects.active = cs_
    bpy.ops.ed.undo_push()
    n = len(skins())
    start()
    yield 0.5
    ok("three picked before: one surface, the tool is done", len(skins()) == n + 1 and not waits(), skins())
    nothing()
    bpy.ops.ed.undo_push()
    n = len(skins())
    ui(bpy.ops.surfcore.skin, 'INVOKE_DEFAULT', True, multiple=True)
    yield 0.3
    for i in (4, 5, 6):
        yield from click(i)
    ok("Multiple surfaces: the clicks only pick", len(skins()) == n and waits() and picked() == ["c4", "c5", "c6"], (skins(), picked()))
    yield from key('RET')
    ok("   Enter builds 4-5 and 5-6, the tool is done", len(skins()) == n + 2 and not waits(), skins())
    # Chain Select: a click on one curve of each chain; the next two clicks another pair of chains
    for o in [o for o in bpy.data.objects if "sc_build" in o]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    for i in range(4):
        y = 0.04 * i + 0.02
        for j, xs in enumerate(((0.0, 0.03, 0.06), (0.06, 0.08, 0.1))):
            ce.new_curve(bpy.context, f"k{i}{'ab'[j]}", sc.curve_from_cvs([(x - 0.12, y, 0.0) for x in xs], 2, "uniform"))
    nothing()
    bpy.ops.ed.undo_push()
    yield 0.4
    ui(bpy.ops.surfcore.skin, 'INVOKE_DEFAULT', True, chain_select=True)
    yield 0.4
    n = []
    for i in range(4):
        at = px(-0.117, 0.04 * i + 0.02)
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', at)
        yield 0.1
        ev('LEFTMOUSE', 'RELEASE', at)
        yield 0.6
        n.append(len(skins()))
    chains = sorted("-".join(sorted(json.loads(o["sc_build"])["curves"])) + f" {json.loads(o['sc_build']).get('piece')}" for o in bpy.data.objects if "sc_build" in o)
    ok("Chain Select: two chains clicked, two surfaces (one between any two joints), then the next two chains", n == [0, 2, 2, 4] and waits()
       and chains == ["k0a-k0b-k1a-k1b 0", "k0a-k0b-k1a-k1b 1", "k2a-k2b-k3a-k3b 0", "k2a-k2b-k3a-k3b 1"], (n, chains))
    yield from key('ESC')
    wm.operator_properties_last("surfcore.skin").chain_select = False
    for o in [o for o in bpy.data.objects if "sc_build" in o]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    # surface edges (Pick > Edge): two clicks, a surface; the edges of the first are no input of the next
    for i in range(4):
        P = root.create_cage(f"P{i}", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                       [(x, y + 0.06 * i, 0.0) for x in (0.13, 0.17) for y in (0.0, 0.02)], None), [bpy.context.scene.collection])
        root.rebuild_display(P)
    nothing()
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    bpy.ops.ed.undo_push()
    yield 0.4
    made = lambda: sorted("-".join(f"{it[1]}{it[2]}" for it in json.loads(o["sc_build"])["inputs"]) for o in bpy.data.objects if "inputs" in json.loads(o.get("sc_build", "{}")))
    start()
    yield 0.4
    for i, y in ((0, 0.02), (1, 0.06), (2, 0.14), (3, 0.18)):
        at = px(0.15, y)
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', at)
        yield 0.1
        ev('LEFTMOUSE', 'RELEASE', at)
        yield 0.5
    ok("four edges clicked: two skins, 1-2 and 3-4", made() == ["P0V1-P1V0", "P2V1-P3V0"] and waits(), (made(), waits(), ed.picked(bpy.context.scene)))
    yield from key('ESC')
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    # Four Panes: a click in every pane
    start()
    yield 0.4
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.screen.region_quadview()
    yield 0.8
    n0, quads = len(skins()), [r for r in area.regions if r.type == 'WINDOW']
    hit = []
    for i, r in zip((1, 2, 3, 4), (quads[0], quads[1], quads[1], quads[0])):
        rd = r.data
        rd.view_perspective, rd.view_rotation, rd.view_location, rd.view_distance = 'ORTHO', (1, 0, 0, 0), (0.05, 0.06, 0), 0.5
        yield 0.3
        q = vm.location_3d_to_region_2d(r, rd, (0.003, 0.04 * (i - 1), 0.0))
        at = round(r.x + q[0]), round(r.y + q[1])
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.2
        ev('LEFTMOUSE', 'PRESS', at)
        yield 0.1
        ev('LEFTMOUSE', 'RELEASE', at)
        yield 0.6
        hit.append(len(skins()) - n0)
    ok("Four Panes: clicks in two of the panes, 1-2 and 3-4", hit == [0, 1, 1, 2] and {"c1-c2", "c3-c4"} <= set(skins()) and waits(), (hit, skins(), picked(), len(quads)))
    yield from key('ESC')
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.screen.region_quadview()
    yield 0.6
    pr.set_status = status
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
