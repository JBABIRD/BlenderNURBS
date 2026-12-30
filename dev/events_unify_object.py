# SPDX-License-Identifier: GPL-3.0-or-later
"""Unify Object Normals with simulated mouse and keys: one click takes the object, the sides shown and gone again, the options window (Flip All, Visual),
undo and redo, the tool again on the picked object, a surface in no group:

    python dev/run_checks.py --events dev/events_unify_object.py          (SHOT=folder: pictures of the window)"""
import importlib
import os

import bpy


def steps():
    import numpy as np
    from mathutils import Quaternion, Vector
    mod = lambda n: importlib.import_module(M + "." + n)
    vm, pr, uo, on, se, cs, vis = (mod(n) for n in ("viewmath", "prompts", "unifyobject", "orient", "surfedit", "cadshare", "visual"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    count = [0, 0]

    def ok(good, what, *more):
        count[not good] += 1
        print("ok  " if good else "FAIL", what, *more)

    def ui(f, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return f(*a, **kw)

    def click(p, **mods):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        x, y = region.x + int(round(m[0])), region.y + int(round(m[1]))
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y, **mods)
        yield 0.1
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type='LEFTMOUSE', value=v, x=x, y=y, **mods)
            yield 0.1
        yield 0.5

    def key(kind, **mods):
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type=kind, value=v, x=region.x + int(region.width * 0.4), y=region.y + int(region.height * 0.3), **mods)
            yield 0.05
        yield 0.5

    def shot(name):
        if os.environ.get("SHOT"):
            ui(bpy.ops.screen.screenshot, filepath=os.path.join(os.environ["SHOT"], name + ".png"))

    def plate(name, x, y, back, group=None, z=0.0):
        P = np.array([[(x + 100 * a / 3, y + 100 * b / 3, z + 20 - ((x + 100 * a / 3 - 100) ** 2 + (y + 100 * b / 3 - 50) ** 2) / 900) for b in range(4)] for a in range(4)]) * k
        P = P[::-1] if back else P
        o = root.create_cage(name, (3, 3, [0.0] * 4 + [1.0] * 4, [0.0] * 4 + [1.0] * 4, 4, 4, [tuple(p) for p in P.reshape(-1, 3)], None), [bpy.context.scene.collection])
        root.rebuild_display(o)
        o.parent = group

    def up(*names):
        """Of each surface: is its geometric normal up, is the side up that is shown."""
        out = ""
        for n in names:
            o = bpy.data.objects[n]
            P = np.array(se.sworld(o)[6]).reshape(4, 4, 3)
            z = np.cross(P[3, 0] - P[0, 0], P[0, 3] - P[0, 0])[2] > 0
            out += "+" if z else "-"
            out += "+" if z != vis.opposite(o) else "-"
        return out
    picks = lambda: sorted(o.name for o in bpy.context.selected_objects if root.is_surface(o) and not o.get("sc_display"))
    lit = lambda: on._shade["handle"] is not None

    def start():
        ui(bpy.ops.surfcore.unify_object, 'INVOKE_DEFAULT', True)

    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((0.92, 0.3, 0.08, 0.2)).normalized(), Vector((150, 50, 0)) * k, 700 * k
    g = bpy.data.objects.new("Part", None)
    bpy.context.scene.collection.objects.link(g)
    g[cs.GROUP_KEY] = True
    for i, back in enumerate((False, True, True)):
        plate(f"P{i}", 104 * i - 50 * 0, 0, back, g)
    plate("L0", 0, 160, True)
    plate("L1", 100, 160, False)
    bpy.context.view_layer.update()
    ui(bpy.ops.ed.undo_push, message="start")
    yield 0.6

    start()
    yield 0.4
    ok(pr.waiting["tool"] == "surfcore.unify_object", "waits for a click")
    shot("0_before")
    yield from click((50, 50, 20))
    ok(up("P0", "P1", "P2") == "++++++" and picks() == ["P0", "P1", "P2"], "one click: the whole group faces outside and is picked", up("P0", "P1", "P2"), picks())
    ok(up("L0", "L1") == "--++" and not pr.waiting["tool"], "   the surfaces outside the group stay", up("L0", "L1"))
    ok(lit(), "   its sides are shown")
    yield 0.6
    ok(lit(), "   still while it stays picked")
    shot("1_sides")
    op = bpy.context.window_manager.operators[-1]
    ok(op.bl_idname == "SURFCORE_OT_unify_object", "   it is the last operation", op.bl_idname)
    op.flip_all = True
    ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.5
    ok(up("P0", "P1", "P2") == "------" and lit(), "options window: Flip All", up("P0", "P1", "P2"))
    shot("2_flip_all")
    op = bpy.context.window_manager.operators[-1]
    op.flip_all, op.unify_type = False, "VISUAL"
    ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.5
    ok(up("P0", "P1", "P2") == "++-+-+", "   Visual, Flip All off: only what is shown", up("P0", "P1", "P2"))
    bpy.context.window_manager.operators[-1].unify_type = "BOTH"
    ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.5
    ok(up("P0", "P1", "P2") == "++++++", "   Visual And Geometric again", up("P0", "P1", "P2"))
    start()
    yield 0.6
    ok(up("P0", "P1", "P2") == "------", "the tool again on the picked object: everything turned", up("P0", "P1", "P2"), pr.waiting["tool"])
    yield from key('Z', ctrl=True)
    ok(up("P0", "P1", "P2") == "++++++", "Ctrl+Z: back", up("P0", "P1", "P2"))
    yield from key('Z', ctrl=True)
    ok(up("P0", "P1", "P2") == "++----", "   Ctrl+Z: as at the start", up("P0", "P1", "P2"))
    yield 0.5
    ok(not lit(), "   the sides are not shown any more")
    yield from key('Z', ctrl=True, shift=True)
    ok(up("P0", "P1", "P2") == "++++++", "   Ctrl+Shift+Z: done again", up("P0", "P1", "P2"))
    me = root.display_child(bpy.data.objects["P1"]).data
    ok(me.polygons[500].normal.z > 0 and me.corner_normals[me.polygons[500].loop_start].vector.z > 0, "   the display too")

    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    start()
    yield 0.4
    yield from click((50, 210, 0))
    ok(up("L0", "L1") == "++++" or up("L0", "L1") == "----", "a surface in no group: what is joined to it", up("L0", "L1"), picks())
    ok(picks() == ["L0", "L1"] and lit(), "   both picked, sides shown", picks())
    ui(bpy.ops.surfcore.surface_offset, 'INVOKE_DEFAULT', True)
    yield 0.6
    ok(not lit(), "another tool starts: the sides are gone")
    yield from key('ESC')
    start()
    yield 0.4
    yield from key('ESC')
    ok(not pr.waiting["tool"], "Esc while it waits: nothing")
    print(f"{count[0]} ok, {count[1]} failed")
