# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore Exchange's panels (Variants, Shader Library) with simulated mouse and keys: Create Switch, clicks on states, a shader clicked and dragged
onto a surface, Apply Shaders, a hotkey, undo:

    python dev/run_checks.py --exchange --events dev/events_exchange.py            (EXCHANGE_SHOTS=folder: pictures of the window on the way)"""
import os

import bpy

SHOTS = os.environ.get("EXCHANGE_SHOTS", "")


def steps():
    import sys
    from mathutils import Quaternion, Vector
    ex, vm = sys.modules[M + ".extras"], sys.modules[M + ".viewmath"]
    sw, va, sl, cad = ex.switches, ex.variants, ex.shaderlib, root.cad
    wm = bpy.context.window_manager
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    side = next(r for r in area.regions if r.type == 'UI')
    go = bpy.ops.surfcore

    def ok(what, good, *info):
        print("ok  " if good else "FAIL", what, *([] if good else info), flush=True)

    def shot(name):
        if SHOTS:
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + ".png"))

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=int(round(m[0])), y=int(round(m[1])), **mods)

    def click(m, kind='LEFTMOUSE'):
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.15
        send(kind, 'PRESS', m)
        yield 0.05
        send(kind, 'RELEASE', m)
        yield 0.5

    def drag(a, b):
        send('MOUSEMOVE', 'NOTHING', a)
        yield 0.2
        send('LEFTMOUSE', 'PRESS', a)
        yield 0.2
        for k in range(1, 9):
            send('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * k / 8, a[1] + (b[1] - a[1]) * k / 8))
            yield 0.1
        shot("3_drag")
        send('LEFTMOUSE', 'RELEASE', b)
        yield 0.6

    def step(op):
        with bpy.context.temp_override(window=win, area=area, region=region):
            op()
        yield 0.5

    def spot(ob):
        """The middle of a surface in the window."""
        me = ob.data
        v = ob.matrix_world @ me.polygons[len(me.polygons) // 2].center
        p = vm.location_3d_to_region_2d(region, region.data, v)
        return region.x + p[0], region.y + p[1]

    def button(find, x, first, last):
        """A button is found by clicking down a column of places (from `first` to `last` pixels under the window's top, where only such buttons are)
        until `find()` is true. Returns the place."""
        for y in range(win.height - first, win.height - last, -12):
            yield from click((x, y))
            if find():
                return x, y
        return None

    def seen():
        bpy.context.view_layer.update()
        return sorted(o.name for o in bpy.context.scene.objects if cad.FOREIGN_SURF in o and o.visible_get())
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    folder = os.environ["SC_TREE"].replace("\\", "/") + "/alias_check/"
    for n in ("40_tray_trimmed_test_part", "92_brep_shells"):
        bpy.ops.surfcore_exchange.import_cad('EXEC_DEFAULT', filepath=folder + n + ".igs")
    tops = [o for o in bpy.data.objects if o.get(cad.FILE_KEY)]
    A, B = (sorted(c.name for c in g.children_recursive if cad.FOREIGN_SURF in c) for g in tops)
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((0.85, 0.5, 0.05, 0.1)).normalized()
    sp = area.spaces.active
    sp.shading.type, sp.show_region_ui = 'MATERIAL', True
    sp.overlay.show_floor = sp.overlay.show_axis_x = sp.overlay.show_axis_y = False
    for o in bpy.data.objects:
        o.select_set(True)
    yield 0.8
    side.active_panel_category = "Surfcore"
    yield from step(lambda: bpy.ops.view3d.view_selected())
    yield 1.0
    ok("the sidebar has the tab Surfcore", side.active_panel_category == "Surfcore", side.active_panel_category)
    x0, w = side.x, side.width
    shot("0_start")
    at = (x0 + 0.25 * w, None)
    found = yield from button(lambda: any(sw.is_switch(o) for o in bpy.data.objects), at[0], 172, 196)
    s = next((o for o in bpy.data.objects if sw.is_switch(o)), None)
    ok("a click on Create Switch: the two imported files are its states", s is not None and len(sw.children_of(s)) == 2 and seen() in (A, B), found, seen())
    if s is None:
        return
    first = seen()
    yield from step(lambda: bpy.ops.view3d.view_all())
    shot("1_switch")
    if os.environ.get("EXCHANGE_LOOK"):
        return
    found = yield from button(lambda: seen() not in (first, sorted(A + B), []), x0 + 0.4 * w, 238, 285)
    ok("a click on the other state shows it", seen() == (B if first == A else A), found, len(seen()))
    yield from step(lambda: bpy.ops.ed.undo())
    ok("undo brings the first one back", seen() == first, len(seen()))
    s = next(o for o in bpy.data.objects if sw.is_switch(o))
    ida = next(c[sw.CHILD] for c in sw.children_of(s) if c.name == tops_name(bpy, cad, A))
    yield from step(lambda: go.variant_show('EXEC_DEFAULT', True, switch=s.name, state=ida))
    yield from step(lambda: (bpy.ops.object.select_all(action='DESELECT'), bpy.ops.view3d.view_all()))
    # ---- the shader's swatches
    wm.surfcore_shader_category = "PAINT_METALLIC"
    yield 0.5
    big = max((bpy.data.objects[n] for n in A), key=lambda o: sum(p.area for p in o.data.polygons))
    scene = bpy.context.scene
    was = scene.surfcore_shader
    scene.surfcore_shader = "chrome"
    found = yield from button(lambda: scene.surfcore_shader in ("metallic_black", "metallic_red", "metallic_bronze", "metallic_silver"), x0 + 0.3 * w, 514, 600)
    key = scene.surfcore_shader
    ok("a click on a swatch with nothing picked makes it the current shader", found is not None, was, key)
    if found is not None:
        got = {}
        yield from drag(found, spot(big))
        got = [o.name for o in bpy.data.objects if cad.FOREIGN_SURF in o and sl.shader_on(o) is not None and sl.key_of(sl.shader_on(o)) == key]
        ok("a swatch dragged onto a surface: that one gets the shader", len(got) == 1 and got[0] in A, got, big.name)
        some = [bpy.data.objects[n] for n in A[:4]] + [bpy.data.objects[n] for n in got if n not in A[:4]]
        for o in some:
            o.select_set(True)
        yield 0.3
        scene.surfcore_shader = "chrome"
        yield from click(found)
        got = [o.name for o in bpy.data.objects if cad.FOREIGN_SURF in o and sl.shader_on(o) is not None and sl.key_of(sl.shader_on(o)) == key]
        ok("a click on a swatch: all picked surfaces get it", sorted(got) == sorted(o.name for o in some), got)
        shot("2_shaders")
        # ---- Apply Shaders
        scene.surfcore_shader = "candy_red"
        yield from step(lambda: go.apply_shaders('INVOKE_DEFAULT'))
        yield from click(spot(big))
        red = [o.name for o in bpy.data.objects if cad.FOREIGN_SURF in o and sl.shader_on(o) is not None and sl.key_of(sl.shader_on(o)) == "candy_red"]
        send('ESC', 'PRESS', spot(big))
        yield 0.3
        send('ESC', 'RELEASE', spot(big))
        yield 0.3
        ok("Apply Shaders: a click on a surface gives it the current shader; Esc ends it", len(red) == 1 and not any(
            m.bl_idname == "SURFCORE_OT_apply_shaders" for m in win.modal_operators), red)
        shot("4_applied")
    # ---- a hotkey
    va.give_key(scene, "STATE", s.name, "!Next(Loop)", "Ctrl+Alt+N")
    va.sync_keys()
    a = seen()
    yield 0.3
    m = (region.x + 300, region.y + 200)
    send('MOUSEMOVE', 'NOTHING', m)
    yield 0.2
    send('N', 'PRESS', m, ctrl=True, alt=True)
    yield 0.1
    send('N', 'RELEASE', m)
    yield 0.6
    ok("a hotkey of the file changes the version", seen() != a and seen() in (A, B), len(a), len(seen()))
    shot("5_end")


def tops_name(bpy, cad, names):
    o = bpy.data.objects[names[0]]
    while not o.get(cad.FILE_KEY):
        o = o.parent
    return o.name
