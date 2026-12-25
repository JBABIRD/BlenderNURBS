# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig with Show Pick Mask: an isoparm, a trim edge and a point clicked in the view (pick mode Object):
python dev/run_checks.py --events dev/events_rig_mask.py"""
import importlib

import bpy
from mathutils import Vector

tr, ed, vm, rm, cs = (importlib.import_module(M + "." + n) for n in ("transformerrig", "edges", "viewmath", "rigmask", "construct"))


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
    T = root.create_cage("mask_target", (3, 1, [0] * 4 + [1] * 4, [0, 0, 1, 1], 4, 2, [(x * mm, y * mm, 0.0) for x in (0, 33, 67, 100) for y in (0, 100)], None),
                         [bpy.context.collection])
    T["sc_patch_precision"] = 3
    root.rebuild_display(T)
    B = root.create_cage("mask_trimmed", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x * mm, y * mm, 0.0) for x in (120, 200) for y in (0, 100)], None),
                         [bpy.context.collection])
    B["sc_trim"] = '{"loops": [[[0, 0], [0.5, 0], [0.5, 1], [0, 1]]]}'
    root.rebuild_display(B)
    P = cs.imported_point(bpy.context, "mask_point", (0.02, -0.03, 0.0), bpy.context.collection)
    yield 0.3
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', (1, 0, 0, 0), (0.09, 0.03, 0), 0.4

    def none():
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
    none()
    T.select_set(True)
    bpy.context.view_layer.objects.active = T
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.surfcore.transformer_rig, 'EXEC_DEFAULT')
    name = tr.current(bpy.context).name
    none()
    ui(bpy.ops.ed.undo_push, message="before")
    yield 0.4
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    at = lambda x, y: vm.location_3d_to_region_2d(region, rv, Vector((x, y, 0.0)))
    away = (region.width * 0.5, region.height * 0.9)
    cons = lambda: [(n, c[0], c[2]) for n, c in tr.data(bpy.data.objects[name])["constraints"].items()]
    m = rm.mask()
    r = ui(bpy.ops.surfcore.transformer_rig_constraint, 'INVOKE_DEFAULT')
    ok("Add Constraints waits", r == {'RUNNING_MODAL'}, r)
    yield from tap('LEFTMOUSE', at(0.02, -0.03))
    ok("a point is not picked at first", not P.select_get())
    m.points = m.isoparams = m.trim_edges = True
    yield from tap('LEFTMOUSE', at(0.02, -0.03))
    ok("Point on: picked", P.select_get())
    yield from tap('LEFTMOUSE', at(0.0505, 0.07))
    got = ed.picked(bpy.context.scene)
    ok("Surface Isoparam on: the click picks the drawn isoparm", len(got) == 1 and got[0][0] == "mask_target" and got[0][1].startswith("ISO U 0.5"), got)
    yield from tap('LEFTMOUSE', at(0.0, 0.03))
    ok("the natural edge of an untrimmed surface is one too", ed.picked(bpy.context.scene)[-1] == ("mask_target", "U0"), ed.picked(bpy.context.scene))
    yield from tap('LEFTMOUSE', at(0.16, 0.03))
    ok("Surface Trim Edge on: the trim edge", len(ed.picked(bpy.context.scene)) == 3 and ed.picked(bpy.context.scene)[-1][0] == "mask_trimmed" and ed.picked(bpy.context.scene)[-1][1][0] == "T", ed.picked(bpy.context.scene))
    ev('LEFT_SHIFT', 'PRESS', at(0.0, 0.03))
    win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=round(region.x + at(0.0, 0.03)[0]), y=round(region.y + at(0.0, 0.03)[1]), shift=True)
    yield 0.2
    for v in ('PRESS', 'RELEASE'):
        win.event_simulate(type='LEFTMOUSE', value=v, x=round(region.x + at(0.0, 0.03)[0]), y=round(region.y + at(0.0, 0.03)[1]), shift=True)
        yield 0.2
    ev('LEFT_SHIFT', 'RELEASE', at(0.0, 0.03))
    yield 0.3
    ok("Shift+click un-picks it", len(ed.picked(bpy.context.scene)) == 2, ed.picked(bpy.context.scene))
    ok("no surface was picked by these clicks", not T.select_get() and not B.select_get())
    yield from tap('RET', away)
    c = cons()
    ok("Enter: three constraints", sorted(x[1] for x in c) == ["C", "C", "P"] and {x[2] for x in c} == {"POSITION"}, c)
    ok("nothing stays yellow", ed.picked(bpy.context.scene) == [], ed.picked(bpy.context.scene))
    ops = bpy.context.window_manager.operators
    if len(ops) and ops[-1].bl_idname == "SURFCORE_OT_transformer_rig_constraint":
        ops[-1].continuity = "TANGENT"
        ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.5
        ok("its option changed: the same three, tangential", len(cons()) == 3 and {x[2] for x in cons()} == {"TANGENT"} and sorted(x[0] for x in cons()) == sorted(x[0] for x in c), cons())
        ok("and nothing yellow", ed.picked(bpy.context.scene) == [], ed.picked(bpy.context.scene))
    else:
        ok("the tool is the last operation", False, [o.bl_idname for o in ops])
    none()
    r = ui(bpy.ops.surfcore.transformer_rig_constraint, 'INVOKE_DEFAULT')
    yield from tap('LEFTMOUSE', at(0.0505, 0.07))
    n = len(ed.picked(bpy.context.scene))
    yield from tap('ESC', away)
    ok("Esc: the clicked isoparm is let go", n == 1 and ed.picked(bpy.context.scene) == [], (n, ed.picked(bpy.context.scene)))
    r = ui(bpy.ops.surfcore.transformer_rig_remove, 'INVOKE_DEFAULT')
    yield from tap('LEFTMOUSE', at(0.0505, 0.07))
    yield from tap('RET', away)
    ok("Remove From Rig: the isoparm clicked again leaves", sorted(x[1] for x in cons()) == ["C", "P"] and not any("ISO" in x[0] for x in cons()), cons())
    none()
    for o in ("points", "isoparams", "trim_edges"):
        m.property_unset(o)
    r = ui(bpy.ops.surfcore.transformer_rig_free_modifier, 'INVOKE_DEFAULT')
    m.isoparams = True
    yield from tap('LEFTMOUSE', at(0.0505, 0.07))
    ok("a modifier is no isoparm: the surface is picked", ed.picked(bpy.context.scene) == [], ed.picked(bpy.context.scene))
    yield from tap('ESC', away)
    m.isoparams = False
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
