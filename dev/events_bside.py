# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick B-Side with the mouse and keys (simulated input): the palette entry, a click on the inside of a tray, Ctrl+click, right click, the rim itself,
the options of the click changed afterwards, undo, Delete in one go:

    python dev/run_checks.py --events dev/events_bside.py"""
import os
import sys

import bpy


def steps():
    from mathutils import Quaternion, Vector
    sys.path.insert(0, os.path.join(os.environ["SC_TREE"], "dev"))
    import bside_parts as bp
    vm = sys.modules[M + ".viewmath"]
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def click(p, button='LEFTMOUSE', **mods):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.1
        send(button, 'PRESS', m, **mods)
        yield 0.05
        send(button, 'RELEASE', m, **mods)
        yield 0.8

    def in_view(op, *args, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*args, **kw)

    def names():
        return {o.name for o in bpy.context.scene.objects if root.is_surface(o)}

    def look(what, want):
        got = {n for n in names() if bpy.data.objects[n].select_get()}
        odd = [n for n in names() if bpy.data.objects[n].select_get() != root.display_child(bpy.data.objects[n]).select_get()]
        print("ok  " if got == want and not odd else "FAIL", what, len(got), "picked, missing", sorted(want - got)[:3], "too many", sorted(got - want)[:3], odd[:3])

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    first, _g = bp.make(root, bpy, bp.turned_over(bp.tray(ribs=5, bosses=[(60, 40), (140, 80)], holes=[(100, 40, 6.0)])), "tray", k)
    # another tray right under it, touching it
    second, _g = bp.make(root, bpy, bp.placed(bp.tray(ribs=1), (0, 0, -30.0)), "lower", k)
    side = lambda s, w=first: {n for n, x in w.items() if x in s}       # noqa: E731
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
    rv.view_location, rv.view_distance = Vector((100, 60, 0)) * k, 330 * k
    area.spaces.active.shading.type = 'SOLID'
    in_view(bpy.ops.object.select_all, action='DESELECT')
    in_view(bpy.ops.ed.undo_push, message="start")
    yield 0.5
    in_view(bpy.ops.surfcore.pick_bside, 'INVOKE_DEFAULT', True)
    yield 0.5
    print("ok  " if bpy.context.scene.surfcore_pick_mode == "BSIDE" else "FAIL", "the palette entry sets the pick mode")
    floor = (90, 15, 0)
    yield from click(floor)
    look("click on the inside: the inside and the rim, not the tray under it", side("BR"))
    op = bpy.context.window_manager.operators[-1]
    print("ok  " if op.bl_idname == "SURFCORE_OT_pick_bside_from" else "FAIL", "the click is the last operation", op.bl_idname)
    op.rim = False
    in_view(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.5
    look("its option Rim switched off: the inside alone", side("B"))
    op = bpy.context.window_manager.operators[-1]
    op.other_side = True
    in_view(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.5
    look("its option Other Side: the outside", side("A"))
    print("ok  " if bpy.context.scene.surfcore_bside.other_side and not bpy.context.scene.surfcore_bside.rim else "FAIL", "the next click has the options")
    bpy.context.scene.surfcore_bside.other_side = False
    yield from click(floor, ctrl=True)
    look("Ctrl+click adds the inside", side("AB"))
    yield from click(floor, 'RIGHTMOUSE')
    look("right click takes it off again", side("A"))
    yield from click((1.2, 60, 0))
    look("a click on the rim: nothing changes, a warning", side("A"))
    yield from click((250, 60, 0))
    look("a click beside the part: nothing picked", set())
    bpy.context.scene.surfcore_bside.rim = True
    yield from click(floor)
    look("click again, with the rim", side("BR"))
    before = names()
    send('X', 'PRESS', (region.width / 2, region.height / 2))
    yield 0.1
    send('X', 'RELEASE', (region.width / 2, region.height / 2))
    yield 0.8
    if names() == before:                       # (Blender's question, OK under the mouse)
        send('RET', 'PRESS', (region.width / 2, region.height / 2))
        yield 0.1
        send('RET', 'RELEASE', (region.width / 2, region.height / 2))
        yield 0.8
    left = [o.name for o in bpy.data.objects if o.name.endswith(" surface") and o.name[:-8] not in names()]
    print("ok  " if names() == side("A") | set(second) and not left else "FAIL", "Delete: the outside is left", len(names()), left[:3])
    in_view(bpy.ops.ed.undo)
    yield 0.8
    print("ok  " if names() == before else "FAIL", "one undo brings all of it back", len(names()))
    look("   and it is picked", side("BR"))
