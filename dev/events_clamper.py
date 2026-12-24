# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig > Add Clampers with the mouse: a click on a curve and one on the plate place clamp points there, a click on nothing
does not, Shift+click takes one away, Ctrl+Z takes the last click back, Enter ends and the rig is evaluated; when another tool is chosen the clamp
points are a step to undo of their own:
python dev/run_checks.py --events dev/events_clamper.py (SHOT=file.png keeps a picture)"""
import importlib
import os

import bpy

tr = importlib.import_module(M + ".transformerrig")
vm = importlib.import_module(M + ".viewmath")


def steps():
    from mathutils import Quaternion, Vector
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    area.spaces.active.show_region_ui = False
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0.1, 0.05, 0), 0.4
    col = bpy.context.scene.collection
    plate = root.create_cage("plate", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x, y, 0.0) for x in (0, 0.1) for y in (0, 0.1)], None), [col])
    root.rebuild_display(plate)
    new = importlib.import_module(M + ".curveedit").new_curve
    line = lambda n, x, k1=1: new(bpy.context, n, (1, [0, 0, k1, k1], [(x, 0, 0), (x, 0.1, 0)], None))
    far, mod, wall, body = line("far", 0.2, 3), line("mod", 0.05), line("wall", 0.0), line("body", 0.12)
    yield 0.4

    def run(op, *obs, mode='EXEC_DEFAULT', **kw):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[0]
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(mode, **kw)
    run(bpy.ops.surfcore.transformer_rig, plate, far)
    run(bpy.ops.surfcore.transformer_rig_free_modifier, mod)
    run(bpy.ops.surfcore.transformer_rig_constraint, wall)
    run(bpy.ops.surfcore.transformer_rig_rigid, body)
    rig = tr.rigs()[-1]
    rg = importlib.import_module(M + ".rigs")
    rg._write(mod, rg._world_points(mod) + [0, 0, 0.01])
    yield 0.2
    run(bpy.ops.surfcore.transformer_rig_go, rig)
    rest = rg._world_points(far)
    say = lambda good, *what: print("ok  " if good else "FAIL", *what)
    say(abs(rest[:, 2]).max() > 1e-3, "without a clamp point the far curve moves", round(float(abs(rest[:, 2]).max()) * 1000, 3), "mm")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_push(message="before")
    at = lambda p: tuple(int(round(a + b)) for a, b in zip(vm.location_3d_to_region_2d(region, rv, Vector(p)), (region.x, region.y)))

    def click(p, **mods):
        x, y = at(p)
        win.event_simulate('MOUSEMOVE', 'NOTHING', x=x, y=y)
        yield 0.1
        win.event_simulate('LEFTMOUSE', 'PRESS', x=x, y=y, **mods)
        win.event_simulate('LEFTMOUSE', 'RELEASE', x=x, y=y, **mods)
        yield 0.2
    points = lambda: [P[0] for P in tr.data(bpy.data.objects[rig_name])["clampers"].values()]
    rig_name = rig.name
    r = run(bpy.ops.surfcore.transformer_rig_clamper, rig, mode='INVOKE_DEFAULT')
    say(r == {'RUNNING_MODAL'}, "Add Clampers waits for clicks", r)
    z = float(rest[:, 2].mean())
    yield from click((0.2, 0.03, z))
    P = points()
    say(len(P) == 1 and abs(P[0][0] - rest[0][0]) < 2e-3 and abs(P[0][1] - 0.03) < 2e-3 and abs(P[0][2] - z) < 2e-3,
        "a click on the curve: a clamp point on it", P)
    yield from click((0.09, 0.03, 0))
    P = points()
    say(len(P) == 2 and abs(P[1][0] - 0.09) < 2e-3 and abs(P[1][1] - 0.03) < 2e-3, "a click on the plate: a clamp point on it", P)
    yield from click((0.16, 0.12, 0))
    say(len(points()) == 2, "a click on nothing: none")
    yield from click(P[1], shift=True)
    say(len(points()) == 1, "Shift+click on a clamp point: taken away", points())

    def undo_key():
        win.event_simulate('Z', 'PRESS', ctrl=True)
        win.event_simulate('Z', 'RELEASE')
        yield 0.3
    yield from undo_key()
    say(len(points()) == 2 and rig_name in bpy.data.objects, "Ctrl+Z in the tool: the last click only", points())
    yield from click(P[1], shift=True)
    say(len(points()) == 1, "taken away again", points())
    area.tag_redraw()
    yield 0.3
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"])
    win.event_simulate('RET', 'PRESS')
    win.event_simulate('RET', 'RELEASE')
    yield 0.4
    waiting = rig_name in tr._waiting
    say(waiting, "Enter ends; as in Alias the targets wait for Go (Auto Update off)")
    run(bpy.ops.surfcore.transformer_rig_go, bpy.data.objects[rig_name])
    held = float(abs(rg._world_points(bpy.data.objects["far"])[:, 2]).max())
    say(held < 1e-9, "after Go the far curve stays where it was", held * 1000, "mm")
    labels = sorted(t for t, _p, _c in tr.rig_labels(bpy.data.objects[rig_name]))
    say(labels == ["+ Clamp", "Pos", "Rigid(0)"], "labels", labels)
    yield 0.2
    # another tool chosen while clamp points are being placed
    pr = importlib.import_module(M + ".prompts")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_push(message="before the second run")
    run(bpy.ops.surfcore.transformer_rig_clamper, bpy.data.objects[rig_name], mode='INVOKE_DEFAULT')
    yield 0.2
    yield from click((0.09, 0.07, 0))
    say(len(points()) == 2, "a second run: one more clamp point", points())
    with bpy.context.temp_override(window=win, area=area, region=region):
        pr.new_tool(bpy.context)
        bpy.data.objects.new("other tool", None)
        bpy.ops.ed.undo_push(message="other tool")
    yield 0.3
    say(len(points()) == 2, "another tool chosen: the clamp points stay", points())
    for want, what in ((2, "undo takes the other tool back, not the clamp points"), (1, "the next undo takes the clamp point back")):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo()
        yield 0.3
        say(len(points()) == want and "other tool" not in bpy.data.objects, what, points())
