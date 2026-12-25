# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig's stress as drawn in a window (rigstress.py): python dev/run_checks.py --events dev/events_rig_stress.py
(SHOT=file.png keeps a picture of the view)"""
import importlib
import os

import bpy
import numpy as np

tr, rg = importlib.import_module(M + ".transformerrig"), importlib.import_module(M + ".rigs")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    ce = importlib.import_module(M + ".curveedit")
    mm = 0.001
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)

    def pick(o):
        for x in bpy.context.view_layer.objects:
            x.select_set(x == o)
        bpy.context.view_layer.objects.active = o
        root.remember_selection(bpy.context.view_layer)

    def run(op, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return getattr(bpy.ops.surfcore, op)('EXEC_DEFAULT', **kw)

    def line(name, x):
        return ce.new_curve(bpy.context, name, sc.curve_from_cvs([(x * mm, y * mm, 0.0) for y in (-20, 27, 73, 120)], 3, "uniform"))
    for o in list(bpy.data.objects):
        o.hide_set(True)
    T = root.create_cage("rig_target", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x * mm, y * mm, 0.0) for x in (0, 100) for y in (0, 100)], None),
                         [bpy.context.collection])
    root.rebuild_display(T)
    con, mod = line("rig_constraint", 50), line("rig_modifier", 70)
    yield 0.3
    pick(T)
    run("transformer_rig")
    pick(con)
    run("transformer_rig_constraint", continuity="POSITION")
    pick(mod)
    run("transformer_rig_free_modifier")
    rig = tr.current(bpy.context)
    bpy.context.scene.surfcore_transformer_draw_sampling = True
    P = rg._world_points(mod)

    def lift(up):
        rg._write(mod, P + np.array((0, 0, up * mm)))
        bpy.context.view_layer.update()
        pick(rig)
        run("transformer_rig_go")
        return np.array(root.surface_tuple(T, world=True)[6])
    A = lift(40)
    ok("40 mm up: the target follows", tr._stats[rig.name][1] == "Done" and np.abs(A[:, 2]).max() > 0.01, tr._stats[rig.name])
    B = lift(400)
    ok("400 mm up: failed, the target stays", tr._stats[rig.name][1] == tr.FAILED and np.array_equal(A, B), tr._stats[rig.name])
    rv = area.spaces.active.region_3d
    rv.view_perspective = 'PERSP'
    rv.view_rotation = (0.82, 0.42, 0.18, 0.35)
    rv.view_location = (0.05, 0.05, 0.12)
    rv.view_distance = 0.75
    area.tag_redraw()
    yield 1.0
    ok("one arrow, one label", len(tr._stress[rig.name]) == 1 and [t for t, _p, _c in tr.rig_labels(rig)].count("Max stress") == 1)
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
        yield 0.5
    lift(40)
    yield 0.5
    ok("back at 40 mm: no arrow", rig.name not in tr._stress and tr._stats[rig.name][1] == "Done")
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
