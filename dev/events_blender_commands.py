# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender's own Apply, Set Origin and Shift+D on surfaces and curves with controls off, with undo and redo, in a window (keepsafe.py, renames.py):
python dev/run_checks.py --events dev/events_blender_commands.py"""
import importlib

import bpy
import numpy as np


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    ce = importlib.import_module(M + ".curveedit")
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)

    def pick(*obs):
        for x in bpy.context.view_layer.objects:
            x.select_set(x in obs)
        bpy.context.view_layer.objects.active = obs[-1]
        root.remember_selection(bpy.context.view_layer)

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def key(kind, **kw):
        x, y = region.x + region.width // 2, region.y + region.height // 2
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
        yield 0.1
        win.event_simulate(type=kind, value='PRESS', x=x, y=y, **kw)
        yield 0.05
        win.event_simulate(type=kind, value='RELEASE', x=x, y=y, **kw)
        yield 0.6

    def pts(name):
        """World points of the CVs and of what is seen."""
        o = bpy.data.objects[name]
        T = root.surface_tuple(o, world=True)[6]
        disp = root.display_child(o)
        W = np.array(disp.matrix_world)
        V = np.array([v.co for v in disp.data.vertices]) @ W[:3, :3].T + W[:3, 3]
        return np.vstack([np.array(T, dtype=float).reshape(-1, 3), V.min(axis=0), V.max(axis=0)])

    def far(a, b):
        return float(np.abs(a - b).max()) if a.shape == b.shape else 1e9
    mm = 0.001
    cs = [ce.new_curve(bpy.context, n, sc.curve_from_cvs([(x * mm, y * mm, z * mm) for x, z in ((0, 0), (30, 12), (60, 12), (90, 0))], 3, "uniform"))
          for n, y in (("cmd_a", 0), ("cmd_b", 60))]
    yield 0.3
    pick(*cs)
    ui(bpy.ops.surfcore.skin, 'EXEC_DEFAULT')
    S = next(o for o in bpy.data.objects if root.is_surface(o)).name
    yield 0.3
    free = root.create_cage("cmd_free", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x * mm, y * mm, 0.0) for x in (0, 50) for y in (100, 140)], None),
                            [bpy.context.collection])
    root.rebuild_display(free)
    free.location, free.scale, free.rotation_euler = (0.02, 0.01, 0.03), (2, 1.5, 1), (0.2, 0.1, 0.4)
    yield 0.3
    F = free.name
    ok("controls are off", root.cage_array(free).shape == (4, 3) and not len(free.data.vertices), len(free.data.vertices))
    want = pts(F)
    pick(bpy.data.objects[F])
    ui(bpy.ops.ed.undo_push, message="before")
    ui(bpy.ops.object.transform_apply, 'EXEC_DEFAULT', True, location=True, rotation=True, scale=True)
    yield 0.4
    o = bpy.data.objects[F]
    ok("Apply: it stays where it is", far(pts(F), want) < 1e-6 and tuple(o.scale) == (1, 1, 1) and o.location.length == 0, far(pts(F), want))
    yield from key('Z', ctrl=True)
    o = bpy.data.objects[F]
    ok("Ctrl+Z: the transform is back, the place the same", far(pts(F), want) < 1e-6 and abs(o.scale[0] - 2) < 1e-6, (far(pts(F), want), tuple(o.scale)))
    yield from key('Z', ctrl=True, shift=True)
    o = bpy.data.objects[F]
    ok("Shift+Ctrl+Z: applied again", far(pts(F), want) < 1e-6 and abs(o.scale[0] - 1) < 1e-6, (far(pts(F), want), tuple(o.scale)))
    o.location.x += 0.01
    yield 0.4
    ok("then moved: 10 mm", abs(far(pts(F), want) - 0.01) < 1e-6, far(pts(F), want))
    pick(bpy.data.objects[F])
    want = pts(F)
    ui(bpy.ops.object.origin_set, 'EXEC_DEFAULT', True, type='ORIGIN_CURSOR')
    yield 0.4
    ok("Set Origin: it stays", far(pts(F), want) < 1e-6, far(pts(F), want))

    names = set(bpy.data.objects.keys())
    was = pts(S)
    pick(bpy.data.objects[S])
    ui(bpy.ops.ed.undo_push, message="before the copy")
    yield from key('D', shift=True)
    yield from key('RET')
    new = [n for n in set(bpy.data.objects.keys()) - names if root.is_surface(bpy.data.objects[n])]
    ok("Shift+D, Enter: one copy without the original's history", len(new) == 1 and "sc_build" not in bpy.data.objects[new[0]] and "sc_build" in bpy.data.objects[S], new)
    if new:
        bpy.data.objects[new[0]].location.z += 0.05
        yield 0.3
        held = pts(new[0])
        from_ = np.array(bpy.data.objects["cmd_a"].location)
        bpy.data.objects["cmd_a"].location.y -= 0.02
        yield 0.5
        ok("an input moved: the original follows, the copy stays", far(pts(S), was) > 0.01 and far(pts(new[0]), held) < 1e-6, (far(pts(S), was), far(pts(new[0]), held)))
        bpy.data.objects["cmd_a"].location = from_
        yield 0.3
    pick(bpy.data.objects["cmd_a"], bpy.data.objects["cmd_b"], bpy.data.objects[S])
    names = set(bpy.data.objects.keys())
    ui(bpy.ops.ed.undo_push, message="before the copy of all")
    yield from key('D', shift=True)
    yield from key('RET')
    new = {n.split(".")[0] if n.startswith("cmd") else "S": n for n in set(bpy.data.objects.keys()) - names if not bpy.data.objects[n].get("sc_display")}
    b = bpy.data.objects[new["S"]].get("sc_build", "") if "S" in new else ""
    ok("with its curves: the copy's history names the copied ones", set(new) == {"cmd_a", "cmd_b", "S"} and new["cmd_a"] in b and new["cmd_b"] in b, (new, b[:120]))
    yield from key('Z', ctrl=True)
    left = set(bpy.data.objects.keys()) - names
    ok("Ctrl+Z: the copies are gone, the original keeps its history", not {n for n in left if not bpy.data.objects[n].get("sc_display")}
       and "cmd_a" in bpy.data.objects[S].get("sc_build", ""), left)
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
