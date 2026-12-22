# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit Comment with simulated input: started with nothing picked it waits, a pick opens the dialog:
python dev/run_checks.py --events dev/events_edit_comment.py (SHOT=file.png keeps a picture)"""
import os

import bpy


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    from mathutils import Quaternion
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0.05, 0.05, 0), 0.25
    ob = root.create_cage("plate", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x, y, 0.0) for x in (0, 0.1) for y in (0, 0.1)], None),
                          [bpy.context.scene.collection])
    root.rebuild_display(ob)
    ob["sc_comment"] = "first line\nsecond"
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        r = bpy.ops.surfcore.edit_comment('INVOKE_DEFAULT')
    print("ok  " if r == {'RUNNING_MODAL'} else "FAIL", "waits for a pick", r)
    c = (region.x + region.width // 2, region.y + region.height // 2)
    win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=c[0], y=c[1])
    yield 0.2
    win.event_simulate(type='LEFTMOUSE', value='PRESS', x=c[0], y=c[1])
    yield 0.1
    win.event_simulate(type='LEFTMOUSE', value='RELEASE', x=c[0], y=c[1])
    yield 0.8
    lines = [line.text for line in bpy.context.window_manager.surfcore_comment_lines]
    print("ok  " if lines == ["first line", "second", ""] else "FAIL", "the pick opens the dialog with its lines", lines)
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot(filepath=os.environ["SHOT"])
    yield 0.3
    win.event_simulate(type='RET', value='PRESS', x=c[0], y=c[1])
    yield 0.1
    win.event_simulate(type='RET', value='RELEASE', x=c[0], y=c[1])
    yield 0.4
    print("ok  " if ob.get("sc_comment") == "first line\nsecond" else "FAIL", "OK keeps the comment", repr(ob.get("sc_comment")))
