# SPDX-License-Identifier: GPL-3.0-or-later
"""Repeat Last Tool (Enter, user request 2026-12-29) with simulated mouse and keys: the last tool again for new picks, with its options; what does not
count as a tool; new picks as input; drawing tools that use Enter themselves; handles of a finished tool; every tool started with nothing picked:

    python dev/run_checks.py --events dev/events_repeat_tool.py"""
import importlib
import json

import bpy


def steps():
    import numpy as np
    from mathutils import Quaternion, Vector
    mod = lambda n: importlib.import_module(M + "." + n)
    rt, vm, pr, hist, ed, pal = (mod(n) for n in ("repeattool", "viewmath", "prompts", "history", "edges", "palette"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    count = [0, 0]

    def ok(good, what, *more):
        count[not good] += 1
        print("ok  " if good else "FAIL", what, *more)
    ob = lambda n: bpy.data.objects[n]
    link = lambda n: json.loads(ob(n).get("sc_align", "{}"))
    surfaces = lambda: {o.name for o in bpy.data.objects if root.is_surface(o)}
    label = lambda: rt._last["entry"][0] if rt._last["entry"] else None
    modals = lambda: [o.bl_idname for o in win.modal_operators]
    picks = lambda: sorted(o.name for o in bpy.context.selected_objects if not o.get("sc_display"))

    def state():
        return {o.name: (json.dumps(hist.keys_of(o), sort_keys=True, default=str), tuple(map(tuple, o.matrix_world))) for o in bpy.data.objects}

    def ui(f, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return f(*a, **kw)

    def begin(name, **kw):
        ui(getattr(bpy.ops.surfcore, name), 'INVOKE_DEFAULT', True, **kw)

    def click(p, **mods):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        x, y = region.x + int(round(m[0])), region.y + int(round(m[1]))
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y, **mods)
        yield 0.1
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type='LEFTMOUSE', value=v, x=x, y=y, **mods)
            yield 0.1
        yield 0.3

    def key(kind, wait=0.35, **mods):
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type=kind, value=v, x=region.x + int(region.width * 0.4), y=region.y + int(region.height * 0.3), **mods)
            yield 0.05
        yield wait

    def nothing():
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
        ed.set_picked(bpy.context.scene, [])

    def empty():
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        ed.set_picked(bpy.context.scene, [])

    def plate(name, x, y, z=0.0):
        P = [((x[0] + (x[1] - x[0]) * a / 3) * k, (y[0] + (y[1] - y[0]) * b / 3) * k, z * k) for a in range(4) for b in range(4)]
        o = root.create_cage(name, (3, 3, [0.0] * 4 + [1.0] * 4, [0.0] * 4 + [1.0] * 4, 4, 4, P, None), [bpy.context.scene.collection])
        root.rebuild_display(o)

    def ready():
        bpy.context.view_layer.update()
        nothing()
        ui(bpy.ops.ed.undo_push, message="start")
        return 0.4
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((0.92, 0.3, 0.08, 0.2)).normalized(), Vector((100, 100, 0)) * k, 700 * k

    def pairs():
        empty()
        plate("s1", (0, 100), (0, 80))
        plate("m1", (104, 200), (0, 80), 6)
        plate("s2", (0, 100), (120, 200))
        plate("m2", (104, 200), (120, 200), 6)

    # nothing was started yet
    pairs()
    yield ready()
    ui(bpy.ops.surfcore.pick_object, 'INVOKE_DEFAULT')
    was = state()
    yield from key('RET')
    ok(label() is None and not pr.waiting["tool"] and state() == was, "Enter before any tool: nothing", label(), modals())

    # Align, Enter, Enter, the next one
    begin("align", continuity="G1")
    yield 0.4
    yield from click((85, 40, 0))
    yield from key('RET')
    ok(link("s1").get("master") == "m1" and not pr.waiting["tool"], "Align: click, Enter", link("s1").get("level"))
    yield 0.5
    ok("Enter: Align again" in (pr._shown["text"] or ""), "   the status bar says what Enter starts", pr._shown["text"])
    n_ops, was = len(bpy.context.window_manager.operators), state()
    yield from key('RET')
    ok(pr.waiting["tool"] == "surfcore.align" and picks() == [] and state() == was, "   Enter again: Align waits, nothing of the last run is picked", pr.waiting["tool"], picks())
    yield from click((85, 160, 0))
    yield from key('RET')
    ok(link("s2").get("master") == "m2" and link("s2").get("level") == "G1", "   click, Enter: the next pair, Continuity G1 kept", link("s2").get("level"))
    op = bpy.context.window_manager.operators[-1]
    ok(op.bl_idname == "SURFCORE_OT_align" and len(bpy.context.window_manager.operators) == n_ops + 1, "   it is the last operation (its options window works)", op.bl_idname)
    yield from key('Z', ctrl=True)
    ok("sc_align" not in ob("s2") and link("s1").get("master") == "m1", "   Ctrl+Z takes back only the second one")

    # what is no tool; Esc
    begin("diagnostic_shade", shade="ZEBRA_H") if "ZEBRA_H" in bpy.ops.surfcore.diagnostic_shade.get_rna_type().properties["shade"].enum_items.keys() else \
        begin("diagnostic_shade", shade=bpy.ops.surfcore.diagnostic_shade.get_rna_type().properties["shade"].enum_items.keys()[1])
    yield 0.3
    begin("diagnostic_shade", shade="OFF")
    yield 0.2
    ui(bpy.ops.surfcore.use_tool, 'INVOKE_DEFAULT', tool="surfcore.move_tool")
    yield from click((150, 40, 6))
    ok(label() == "Align", "a shade, Move, a pick: the last tool is still Align", label())
    ui(bpy.ops.surfcore.use_tool, 'INVOKE_DEFAULT', tool="surfcore.pick_tool")
    nothing()
    was = state()
    yield from key('NUMPAD_ENTER')
    ok(pr.waiting["tool"] == "surfcore.align", "   Enter on the number pad too")
    yield from key('ESC')
    ok(not pr.waiting["tool"] and state() == was, "   Esc: nothing changed")

    # picked anew since: that is the input
    pairs()
    yield ready()
    begin("surface_offset")
    yield 0.4
    yield from click((50, 40, 0))
    yield from key('RET', 0.6)
    first = surfaces()
    ok(len(first) == 5 and not pr.waiting["tool"], "Surface Offset of one surface", first)
    yield from click((50, 160, 0))
    yield from key('RET', 0.6)
    ok(len(surfaces()) == 6 and not pr.waiting["tool"], "   another one picked, Enter: only that one is offset", surfaces() - first)
    yield from key('RET')
    ok(pr.waiting["tool"] == "surfcore.surface_offset" and picks() == [], "   Enter: it waits, with nothing picked", picks())
    yield from key('RET')
    ok(pr.waiting["tool"] == "surfcore.surface_offset" and len(surfaces()) == 6, "   Enter while it waits: the tool's own, it still waits")
    yield from key('ESC')

    # the entries that share an operator, and those for curves or surfaces
    begin("shell_boolean", op="INTERSECT")
    yield 0.2
    yield from key('ESC')
    ok(label() == "Shell Intersect", "Shell Intersect is remembered as such", label())
    nothing()
    ui(bpy.ops.surfcore.palette_tool, 'INVOKE_DEFAULT', op="surfcore.alias_dispatch", label="Extend", props=json.dumps({"name": "Extend"}))
    yield 0.2
    yield from key('ESC')
    ok(label() == "Extend" and "SURFCORE_OT_palette_tool" not in modals(), "Extend (curve or surface)", label())
    yield from key('RET')
    ok("SURFCORE_OT_palette_tool" in modals(), "   Enter: it waits for either", modals())
    yield from key('ESC')

    # a drawing tool uses Enter itself; when it has nothing to end, the key repeats
    n = len(bpy.data.objects)
    ui(bpy.ops.surfcore.use_tool, 'INVOKE_DEFAULT', tool="surfcore.cv_curve_tool")
    yield 0.3
    for p in ((-60, 0, 0), (-60, 40, 0), (-40, 80, 0), (-60, 120, 0)):
        yield from click(p)
    ok(mod("curves").building(bpy.context) is not None and label() == "New CV Curve", "New CV Curve: being drawn", label())
    yield from key('RET')
    ok(mod("curves").building(bpy.context) is None and len(bpy.data.objects) > n and not pr.waiting["tool"], "   Enter ends the curve, no more")
    begin("align")
    yield 0.2
    yield from key('ESC')
    ok(rt.active_tool(bpy.context) == "surfcore.cv_curve_tool", "   Align chosen, Esc: the drawing tool is still the view's", rt.active_tool(bpy.context))
    yield from key('RET')
    ok(pr.waiting["tool"] == "surfcore.align", "   Enter: Align again", pr.waiting["tool"], modals())
    yield from key('ESC')
    ui(bpy.ops.surfcore.use_tool, 'INVOKE_DEFAULT', tool="surfcore.pick_tool")

    # a finished tool that shows handles
    c = next(o for o in bpy.data.objects if mod("curves").is_sc_curve(o))
    nothing()
    c.select_set(True)
    bpy.context.view_layer.objects.active = c
    root.remember_selection(bpy.context.view_layer)
    begin("draft")
    yield 0.8
    shown, built = modals(), surfaces()
    yield from key('RET', 0.5)
    ok(pr.waiting["tool"] == "surfcore.draft" and picks() == [] and surfaces() == built, "Multi-Surface Draft built, its handles shown; Enter: the next draft", shown, pr.waiting["tool"], picks())
    yield from key('ESC')

    # every tool that counts, started with nothing picked
    yield ready()
    was, bad = state(), []
    entries = {e[0]: e for es in rt.table().values() for e in es}
    for name, e in entries.items():
        rt._last["entry"] = e
        nothing()
        try:
            ui(bpy.ops.surfcore.repeat_tool, 'INVOKE_DEFAULT')
        except RuntimeError as x:
            bad.append((name, str(x).strip().splitlines()[-1]))
        yield 0.12
        for _ in range(3):
            if not pr.waiting["tool"] and not any(m.startswith("SURFCORE_OT_") for m in modals()):
                break
            yield from key('ESC', 0.08)
        now = state()
        if now != was:
            bad.append((name, "changed", sorted(set(now) ^ set(was))[:3] or [n for n in was if now[n] != was[n]][:3]))
            was = now
    ok(not bad, f"{len(entries)} tools started by the key with nothing picked, Esc: nothing changed", bad)
    print(f"SUM {count[0]} ok, {count[1]} failed")
