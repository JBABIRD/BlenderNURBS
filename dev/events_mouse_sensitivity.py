# SPDX-License-Identifier: GPL-3.0-or-later
"""Mouse Sensitivity of Move, Rotate and Scale with a simulated mouse: whole objects and picked CVs, Shift during the drag, Esc, undo.

    python dev/run_checks.py --events dev/events_mouse_sensitivity.py"""
import math

import bpy
from mathutils import Quaternion


def steps():
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    prefs = bpy.context.preferences.addons[M].preferences
    k = 0.001 / bpy.context.scene.unit_settings.scale_length            # 1 mm in scene units
    pts = [((60 * i) * k, (40 * j) * k, 0.0) for i in range(2) for j in range(2)]
    ob = root.create_cage("sens", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [bpy.context.collection])
    root.rebuild_display(ob)
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (30 * k, 20 * k, 0), 300 * k
    yield 0.4
    a = (region.width // 2 - 60, region.height // 2 - 40)

    def send(kind, value, m, **kw):
        win.event_simulate(type=kind, value=value, x=region.x + int(m[0]), y=region.y + int(m[1]), **kw)

    def drag(parts, end='RELEASE', button='LEFTMOUSE'):
        """parts: [(pixels to the right, Shift held)]"""
        send('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        send(button, 'PRESS', a)
        yield 0.1
        x = 0
        for dx, shift in parts:
            for _ in range(4):
                x += dx / 4
                send('MOUSEMOVE', 'NOTHING', (a[0] + x, a[1]), shift=shift)
                yield 0.05
        if end == 'ESC':
            send('ESC', 'PRESS', (a[0] + x, a[1]))
            send('ESC', 'RELEASE', (a[0] + x, a[1]))
            yield 0.1
        send(button, 'RELEASE', (a[0] + x, a[1]))
        yield 0.3

    def tool(name):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.surfcore.use_tool(tool=name)

    def pick():
        for o in bpy.context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        root.remember_selection(bpy.context.view_layer)

    names, was = ("sens_move", "sens_rotate", "sens_scale"), {}
    for n in names:
        was[n] = getattr(prefs, n)
        setattr(prefs, n, 1.0)
    M0 = ob.matrix_world.copy()
    read = {"surfcore.move_tool": lambda: (ob.matrix_world.translation.x - M0.translation.x) / k,
            "surfcore.rotate_tool": lambda: math.degrees(ob.matrix_world.to_euler().x),
            "surfcore.scale_tool": lambda: ob.matrix_world.to_scale().x - 1.0}
    for name, get in read.items():
        pick()
        tool(name)
        yield 0.3
        key = {"surfcore.move_tool": "sens_move", "surfcore.rotate_tool": "sens_rotate", "surfcore.scale_tool": "sens_scale"}[name]
        got = []
        for n, parts, end in ((1.0, [(120, False)], 'RELEASE'), (10.0, [(120, False)], 'RELEASE'), (1.0, [(120, True)], 'RELEASE'),
                              (1.0, [(60, False), (60, True)], 'RELEASE'), (10.0, [(120, False)], 'ESC')):
            setattr(prefs, key, n)
            yield from drag(parts, end)
            got.append(get())
            ob.matrix_world = M0
            yield 0.1
        one = got[0]
        ok(abs(one) > 0.05 and all(abs(g - f * one) < 0.012 * abs(one) for g, f in zip(got, (1, 0.1, 0.1, 0.55, 0.0))),
           name + ": sensitivity 1, 10, Shift, half and half, Esc", got)
        setattr(prefs, key, 1.0)
    # picked CVs
    pick()
    tool("surfcore.move_tool")
    root.set_controls(ob, True)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode(mode="CV")
    yield 0.4
    if bpy.context.mode == 'EDIT_MESH':
        import bmesh
        tool("surfcore.move_tool")
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        got = []
        for n in (1.0, 50.0):
            for v in bm.verts:
                v.select_set(v.index == 3)
            bm.select_flush_mode()
            x0 = bm.verts[3].co.x
            prefs.sens_move = n
            yield from drag([(120, False)])
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            got.append((bm.verts[3].co.x - x0) / k)
        ok(got[0] > 1 and abs(got[1] - got[0] / 50) < 0.002 * got[0], "a picked CV: sensitivity 1 and 50 (mm)", got)
        n0 = bm.verts[3].co.x
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo()
        yield 0.3
        bm = bmesh.from_edit_mesh(bpy.data.objects["sens"].data)
        bm.verts.ensure_lookup_table()
        ok(abs((n0 - bm.verts[3].co.x) / k - got[1]) < 0.002 * got[0], "one undo step takes the fine move back", (n0 - bm.verts[3].co.x) / k)
    else:
        ok(False, "no Edit Mode", bpy.context.mode)
    for n, v in was.items():
        setattr(prefs, n, v)
