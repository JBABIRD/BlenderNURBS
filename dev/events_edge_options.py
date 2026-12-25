# SPDX-License-Identifier: GPL-3.0-or-later
"""Edges picked while a tool waits, then an option changed in its options window: the tool runs again with the same edges (prompts._edges_again):
python dev/run_checks.py --events dev/events_edge_options.py"""
import importlib

import bpy

ed = importlib.import_module(M + ".edges")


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

    def plate(n, x0):
        o = root.create_cage(n, (3, 1, [0] * 4 + [1] * 4, [0, 0, 1, 1], 4, 2, [((x0 + x) * mm, y * mm, 0.0) for x in (0, 33, 67, 100) for y in (0, 100)], None),
                             [bpy.context.collection])
        root.rebuild_display(o)
        return o
    plate("A", 0), plate("B", 200)
    importlib.import_module(M + ".curveedit").new_curve(bpy.context, "other", sc.curve_from_cvs([(0, -50 * mm, 0), (100 * mm, -50 * mm, 0)], 1, "uniform"))
    yield 0.4
    crown = [e.identifier for e in bpy.ops.surfcore.skin.get_rna_type().properties["crown_mode"].enum_items]
    for label, op, edges, prop, value in (("Skin", "skin", [("A", "U1"), ("B", "U0")], "crown_mode", crown[1]), ("Draft", "draft", [("A", "U1")], "angle", 0.3),
                                          ("Rail", "rail", [("A", "U1"), ("A", "V0")], "gen_count", 1), ("Blend Surface", "blend_surface", [("A", "U1"), ("B", "U0")], None, None)):
        fn = getattr(bpy.ops.surfcore, op)
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        ed.set_picked(bpy.context.scene, [])
        root.remember_selection(bpy.context.view_layer)
        ui(bpy.ops.ed.undo_push, message="before " + label)
        had = {o.name for o in bpy.data.objects}
        ui(fn, 'INVOKE_DEFAULT')
        yield 0.3
        ed.set_picked(bpy.context.scene, edges)
        yield 0.3
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type='RET', value=v, x=region.x + region.width // 2, y=region.y + region.height // 2)
            yield 0.2
        yield 0.5
        new = sorted(o.name for o in bpy.data.objects if o.name not in had and not o.get("sc_display"))
        ops = bpy.context.window_manager.operators
        last = ops[-1] if len(ops) else None
        if last is None or last.bl_idname != "SURFCORE_OT_" + op or not new:
            ok(f"{label}: runs", False, (last and last.bl_idname, new))
            continue

        def state():
            return [str(o.get("sc_build", "")) + str(o.get("sc_blend", "")) + str(list(o.get("sc_cv", ()))) for o in map(bpy.data.objects.get, new) if o is not None]
        was, left = state(), ed.picked(bpy.context.scene)              # (Blend Surface lets go of its edges)
        if prop and hasattr(last, prop):
            setattr(last, prop, value)
        r = ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.5
        now = sorted(o.name for o in bpy.data.objects if o.name not in had and not o.get("sc_display"))
        ok(f"{label}: runs again with its edges", r == {'FINISHED'} and now == new and ed.picked(bpy.context.scene) == left and ((state() != was) == bool(prop and hasattr(last, prop))
                                                                                                                                       or label == "Rail"), (r, new, now, state() != was))
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
