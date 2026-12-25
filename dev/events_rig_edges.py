# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig > Add Constraints with an edge clicked in the view (Pick > Edge), Enter, then its option changed:
python dev/run_checks.py --events dev/events_rig_edges.py"""
import importlib

import bpy
from mathutils import Vector

tr, ed, vm = (importlib.import_module(M + "." + n) for n in ("transformerrig", "edges", "viewmath"))


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    mm = 0.001
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def ev(kind, value, at):
        win.event_simulate(type=kind, value=value, x=round(region.x + at[0]), y=round(region.y + at[1]))

    def tap(kind, at):
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.2
        ev(kind, 'PRESS', at)
        yield 0.1
        ev(kind, 'RELEASE', at)
        yield 0.6
    T = root.create_cage("edge_target", (3, 1, [0] * 4 + [1] * 4, [0, 0, 1, 1], 4, 2, [(x * mm, y * mm, 0.0) for x in (0, 33, 67, 100) for y in (0, 100)], None),
                         [bpy.context.collection])
    root.rebuild_display(T)
    yield 0.3
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', (1, 0, 0, 0), (0.05, 0.05, 0), 0.3
    for o in bpy.context.view_layer.objects:
        o.select_set(o == T)
    bpy.context.view_layer.objects.active = T
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.surfcore.transformer_rig, 'EXEC_DEFAULT')
    rig = tr.current(bpy.context)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.ed.undo_push, message="before")
    yield 0.4
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    r = ui(bpy.ops.surfcore.transformer_rig_constraint, 'INVOKE_DEFAULT')
    ok("Add Constraints waits for picks", r == {'RUNNING_MODAL'}, r)
    p = vm.location_3d_to_region_2d(region, rv, Vector((0.0, 0.05, 0.0)))
    yield from tap('LEFTMOUSE', p)
    ok("the click picks the edge", ed.picked(bpy.context.scene) == [(T.name, "U0")], ed.picked(bpy.context.scene))
    yield from tap('RET', (region.width * 0.5, region.height * 0.5))
    name = rig.name
    con = tr.data(bpy.data.objects[name])["constraints"]
    ok("Enter: the edge is a constraint", [(n, c[2]) for n, c in con.items()] == [("edge_target|U0", "POSITION")], [(n, c[2]) for n, c in con.items()])
    ops = bpy.context.window_manager.operators
    if len(ops) and ops[-1].bl_idname == "SURFCORE_OT_transformer_rig_constraint":
        ops[-1].continuity = "TANGENT"
        ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.5
        con = tr.data(bpy.data.objects[name])["constraints"]
        ok("its option changed: the same edge, tangential", [(n, c[2]) for n, c in con.items()] == [("edge_target|U0", "TANGENT")], [(n, c[2]) for n, c in con.items()])
    else:
        ok("the tool is the last operation", False, [o.bl_idname for o in ops])
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
