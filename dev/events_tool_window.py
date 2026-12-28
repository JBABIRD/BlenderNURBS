# SPDX-License-Identifier: GPL-3.0-or-later
"""The Tool Options window as Alias' control windows (simulated input; alias_check/TOOL_WINDOWS_2027.md): it opens when the tool starts, a value
changed before the pick is the run's, another tool takes the window over, closed it stays closed for that tool until the option box is opened:

    python dev/run_checks.py --events dev/events_tool_window.py            (UNITS=mm: in millimetres)"""
import os
import sys

import bpy


def steps():
    from mathutils import Quaternion, Vector
    vm, fo, pr = (sys.modules[M + n] for n in (".viewmath", ".floatopts", ".prompts"))
    wm = bpy.context.window_manager
    NAME = bpy.types.SURFCORE_OT_surface_offset.bl_label
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    if os.environ.get("UNITS") == "mm":
        bpy.context.scene.unit_settings.scale_length = 0.001
    k = 0.001 / bpy.context.scene.unit_settings.scale_length

    def ok(what, good, *info):
        print("ok  " if good else "FAIL", what, *([] if good else info))

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def click(x, y=40.0):
        p = vm.location_3d_to_region_2d(region, region.data, Vector((x * k, y * k, 0.0)))
        x, y = int(region.x + p[0]), int(region.y + p[1])
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
        yield 0.15
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type='LEFTMOUSE', value=v, x=x, y=y)
            yield 0.15
        yield 0.5

    def key(name):
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type=name, value=v, x=region.x + region.width // 2, y=region.y + region.height // 3)
            yield 0.15
        yield 0.5

    def shown():
        return fo._st.get("title") if fo.find_window(wm) is not None else None

    def height(name):
        o = bpy.data.objects[name]
        return round((o.matrix_world @ Vector(o["sc_cv"][:3])).z / k, 3)

    def surfaces():
        return {o.name for o in bpy.data.objects if root.is_surface(o)}
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for i in range(3):
        o = root.create_cage(f"P{i}", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                       [((100 * i + 80 * a) * k, 80 * b * k, 0.0) for a in (0, 1) for b in (0, 1)], None), [bpy.context.scene.collection])
        root.rebuild_display(o)
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
    rv.view_location, rv.view_distance = Vector((140 * k, 40 * k, 0)), 500 * k
    bpy.context.view_layer.update()
    ui(bpy.ops.surfcore.pick_nothing)
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.ed.undo_push, message="start")
    yield 0.6
    ok("no window before a tool", shown() is None, shown())
    ui(bpy.ops.surfcore.surface_offset, 'INVOKE_DEFAULT')
    yield 1.5
    ok("the window opens with the tool, before a pick", shown() == NAME and pr.waiting["tool"] == "surfcore.surface_offset", shown(), pr.waiting)
    last = wm.operator_properties_last("surfcore.surface_offset")
    ok("with the tool's values", abs(last.distance / k - 5) < 1e-3, last.distance / k)
    last.distance = 7 * k
    yield 0.4
    b4 = surfaces()
    yield from click(40)
    if pr.waiting["tool"]:
        yield from key('RET')
    new = sorted(surfaces() - b4)
    ok("a value changed before the pick is the run's", len(new) == 1 and abs(abs(height(new[0])) - 7) < 1e-3, new, [height(n) for n in new])
    yield 0.5
    op, live = fo.current(wm)
    ok("after the run: its options, live", shown() == NAME and live and abs(op.properties.distance / k - 7) < 1e-3, shown(), live)
    op.properties.distance = 9 * k
    yield 1.5
    new = sorted(surfaces() - b4)
    ok("a value changed afterwards changes the result", len(new) == 1 and abs(abs(height(new[0])) - 9) < 1e-3, new, [height(n) for n in new])
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    yield 0.5
    ui(bpy.ops.surfcore.skin, 'INVOKE_DEFAULT')
    yield 1.2
    ok("another tool takes the window over at its start", shown() == "Skin", shown())
    yield from key('ESC')
    ui(bpy.ops.surfcore.surface_offset, 'INVOKE_DEFAULT')
    yield 1.2
    last = wm.operator_properties_last("surfcore.surface_offset")
    ok("started again: the last value", shown() == NAME and abs(last.distance / k - 9) < 1e-3, shown(), last.distance / k)
    last.distance = 4 * k
    yield 0.3
    yield from key('ESC')
    ui(bpy.ops.surfcore.surface_offset, 'INVOKE_DEFAULT')
    yield 1.2
    last = wm.operator_properties_last("surfcore.surface_offset")
    ok("a value changed and the tool ended without a run: kept", abs(last.distance / k - 4) < 1e-3, last.distance / k)
    w = fo.find_window(wm)
    with bpy.context.temp_override(window=w):
        bpy.ops.wm.window_close()
    yield 0.8
    ok("closed: the tool goes on", shown() is None and pr.waiting["tool"] == "surfcore.surface_offset", shown(), pr.waiting)
    b4 = surfaces()
    yield from click(240)
    if pr.waiting["tool"]:
        yield from key('RET')
    yield 0.8
    ok("closed: the result is built and no window comes", len(surfaces() - b4) == 1 and shown() is None, surfaces() - b4, shown())
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    ui(bpy.ops.surfcore.surface_offset, 'INVOKE_DEFAULT')
    yield 1.2
    ok("closed: started again without it", shown() is None, shown())
    yield from key('ESC')
    ui(bpy.ops.surfcore.skin, 'INVOKE_DEFAULT')
    yield 1.5
    ok("another tool has its window", shown() == "Skin", shown())
    yield from key('ESC')
    fo.reopen("surfcore.surface_offset")                    # (what the option circle in the palette does)
    ui(bpy.ops.surfcore.surface_offset, 'INVOKE_DEFAULT')
    yield 1.5
    ok("after its option box: it opens with the tool again", shown() == NAME, shown())
    yield from key('ESC')
    yield 0.5
    with bpy.context.temp_override(window=fo.find_window(wm)):
        bpy.ops.wm.window_close()
    yield 0.5
    ui(bpy.ops.surfcore.extrude, 'INVOKE_DEFAULT')
    yield 1.5
    ok("a tool with an option box only (Extrude) opens none", shown() is None, shown())
    yield from key('ESC')
