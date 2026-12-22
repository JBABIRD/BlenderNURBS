# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig in a window: the constraints' labels and the sampling dots are drawn without an error:
python dev/run_checks.py --events dev/events_transformer.py (SHOT=file.png keeps a picture)"""
import importlib
import os

import bpy

tr = importlib.import_module(M + ".transformerrig")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    from mathutils import Quaternion
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0.05, 0.05, 0), 0.25
    col = bpy.context.scene.collection
    plate = root.create_cage("plate", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x, y, 0.0) for x in (0, 0.1) for y in (0, 0.1)], None), [col])
    new = importlib.import_module(M + ".curveedit").new_curve
    line = lambda n, x: new(bpy.context, n, (1, [0, 0, 1, 1], [(x, 0, 0), (x, 0.1, 0)], None))
    mod, c0, c1 = line("mod", 0.05), line("c0", 0.0), line("c1", 0.1)
    yield 0.4

    def run(op, *obs, **kw):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[0]
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op('EXEC_DEFAULT', **kw)
    run(bpy.ops.surfcore.transformer_rig, plate)
    run(bpy.ops.surfcore.transformer_rig_free_modifier, mod)
    run(bpy.ops.surfcore.transformer_rig_constraint, c0)
    run(bpy.ops.surfcore.transformer_rig_constraint, c1, continuity="TANGENT")
    bpy.context.scene.surfcore_transformer_draw_sampling = True
    rig = tr.rigs()[-1]
    seen, draw = [], tr.constraint_labels
    tr.constraint_labels = lambda r: seen.append(draw(r)) or seen[-1]
    area.tag_redraw()
    yield 0.6
    tr.constraint_labels = draw
    names = sorted(t for t, _p in seen[-1]) if seen else None
    print("ok  " if names == ["Pos", "Tan"] else "FAIL", "labels drawn in the view", names, len(seen))
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    yield 0.2
