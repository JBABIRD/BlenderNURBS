# SPDX-License-Identifier: GPL-3.0-or-later
"""2 Planes and Adjust with simulated input: clicks on surfaces, snapped points, the buttons, typed points, Esc, undo and changed options:
python dev/run_checks.py --events dev/events_refmove.py (SHOT=folder keeps pictures)"""
import os

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ms, rm = (sys.modules[M + "." + n] for n in ("viewmath", "meshselect", "refmove"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.72, 0.42, 0.28, 0.48)).normalized(), (0.14, 0.03, 0.03), 0.6
    one = [0.0, 0.0, 1.0, 1.0]

    def sheet(name, P):
        ob = root.create_cage(name, (1, 1, one, one, 2, 2, P, None), [bpy.context.scene.collection])
        root.rebuild_display(ob)
        return ob
    part = sheet("part", [(x, y, 0.0) for x in (0, 0.1) for y in (0, 0.06)])
    wall = sheet("wall", [(0.25, y, z) for y in (-0.05, 0.12) for z in (-0.02, 0.12)])
    yield 0.8
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: vm.location_3d_to_region_2d(region, rv, Vector(p))
    cvs = lambda ob: np.array(root.surface_tuple(ob, world=True)[6])
    home = cvs(part)

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def click(p, **mods):
        m = px(p) if len(p) == 3 else p
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.2

    def key(kind, **mods):
        send(kind, 'PRESS', (300, 300), **mods)
        yield 0.05
        send(kind, 'RELEASE', (300, 300), **mods)
        yield 0.15

    def button(name):
        op = ms.STEP["op"]
        for n, x, y, w, h in ms._layout_buttons(bpy.context, region, area, op.buttons()[0]):
            if n == name:
                yield from click((x + w / 2, y + h / 2))
                return
        print("FAIL no button", name, op.buttons()[0])

    def start(tool, obs):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[0] if obs else None
        root.remember_selection(bpy.context.view_layer)
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_push(message="test")
            print("start", tool, getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT'))
        yield 0.3

    def shot(name):
        if os.environ.get("SHOT"):
            yield 0.3
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot_area(filepath=os.path.join(os.environ["SHOT"], name))
            yield 0.2
    stage = lambda: ms.STEP["op"].stage if ms.STEP["op"] is not None else None
    # 2 Planes: nothing picked, the part clicked, two surfaces clicked
    yield from start("two_planes", [])
    ok(stage() == "pick", "2 Planes waits for the objects", stage())
    yield from click((0.02, 0.015, 0))                                      # (more to the right the wall is in front)
    yield from key('RET')
    ok(stage() == "start" and ms.STEP["op"].names == ["part"], "a click and Enter: the part", stage(), ms.STEP["op"].names)
    a, b = Vector((0.03, 0.02, 0)), Vector((0.25, 0.06, 0.06))
    yield from click(a)
    ok(stage() == "target", "the start plane", stage())
    yield from shot("planes_target.png")
    yield from click(b)
    ok(stage() == "ready", "the target plane", stage())
    P = cvs(part)
    ok(np.abs(P[:, 0] - 0.25).max() < 1e-5, "the part lies in the wall at once", np.abs(P[:, 0] - 0.25).max())
    M4 = ms.STEP["op"].M
    ok((Vector(rm.apply(M4, a)) - b).length < 0.001, "the clicked point on the clicked point", (Vector(rm.apply(M4, a)) - b).length)
    yield from button("Shortest")
    Q = cvs(part)
    ok(np.abs(Q[:, 0] - 0.25).max() < 1e-5 and np.abs(Q[:, 1] - home[:, 1]).max() < 1e-5, "Shortest: only turned about the crossing line", np.abs(Q[:, 1] - home[:, 1]).max())
    yield from button("Flip")
    ok(np.abs(cvs(part)[:, 0] - 0.25).max() < 1e-5 and np.abs(cvs(part) - Q).max() > 0.01, "Flip: still in the wall, the other way round")
    yield from button("Flip")
    yield from shot("planes_ready.png")
    yield from button("Done")
    ok(stage() is None and np.abs(cvs(part) - Q).max() < 1e-6, "Done keeps it", np.abs(cvs(part) - Q).max())
    last = bpy.context.window_manager.operators[-1]
    ok(last.bl_idname == "SURFCORE_OT_two_planes", "the options window has it", last.bl_idname)
    last.offset = 0.01
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    yield 0.4
    part, wall = bpy.data.objects["part"], bpy.data.objects["wall"]
    d = np.abs(cvs(part)[:, 0] - 0.25)
    ok(np.abs(d - 0.01).max() < 1e-5, "Offset changed afterwards: 10 mm off the wall", d.tolist())
    yield from key('Z', ctrl=True)
    yield 0.3
    part, wall = bpy.data.objects["part"], bpy.data.objects["wall"]
    ok(np.abs(cvs(part) - home).max() < 1e-7, "one Ctrl+Z: back", np.abs(cvs(part) - home).max())
    # three snapped points, and Esc
    yield from start("two_planes", [part])
    for q in ((0, 0, 0), (0.1, 0, 0), (0, 0.06, 0)):
        yield from click(q, ctrl=True)
    ok(stage() == "target", "three corners snapped with Ctrl: the start plane", stage(), ms.STEP["op"].note)
    for q in ((0.25, -0.05, -0.02), (0.25, 0.12, -0.02), (0.25, -0.05, 0.12)):
        yield from click(q, ctrl=True)
    op = ms.STEP["op"]
    P = cvs(part)
    want = np.array([(0.25, -0.05 + x, -0.02 + y) for x in (0, 0.1) for y in (0, 0.06)])
    ok(stage() == "ready" and op.way == "AXES" and np.abs(P - want).max() < 1e-5, "both with an X direction: corner on corner, edge along edge", np.abs(P - want).max())
    yield from key('BACK_SPACE')
    ok(stage() == "target" and np.abs(cvs(part) - home).max() < 1e-7, "Backspace: another target", stage())
    yield from key('ESC')
    ok(stage() is None and np.abs(cvs(part) - home).max() == 0.0, "Esc: exactly back", np.abs(cvs(part) - home).max())
    # Adjust: corners onto corners, a typed point, a third pair that does not fit
    yield from start("adjust", [part])
    yield from click((0, 0, 0), ctrl=True)
    yield from click((0.25, -0.05, -0.02), ctrl=True)
    ok(np.abs(cvs(part)[0] - (0.25, -0.05, -0.02)).max() < 1e-5 and stage() == "from", "one pair: moved", cvs(part)[0].tolist())
    at = cvs(part)[2]
    yield from click(tuple(at), ctrl=True)                                  # the next corner where it is shown now
    ok(stage() == "to" and np.abs(np.array(ms.STEP["op"].A[1]) - home[2]).max() < 1e-6, "a point clicked on the moved part belongs to the part", stage())
    for c in "0.25 0.05 -0.02":
        yield from key({"0": 'ZERO', "2": 'TWO', "5": 'FIVE', ".": 'PERIOD', " ": 'SPACE', "-": 'MINUS'}[c])
    yield from key('RET')
    P = cvs(part)
    ok(stage() == "from" and np.abs(P[0] - (0.25, -0.05, -0.02)).max() < 1e-5 and np.abs(P[2] - (0.25, 0.05, -0.02)).max() < 1e-5, "a typed target: moved and turned", P[2].tolist())
    yield from click(tuple(cvs(part)[1]), ctrl=True)
    yield from click((0.25, -0.05, 0.12), ctrl=True)
    left = ms.STEP["op"].left(bpy.context)
    ok(len(left) == 3 and max(left) > 10, "a pair that does not fit: what is left is shown", left)
    yield from shot("adjust.png")
    yield from button("First Pair Exact")
    ok(ms.STEP["op"].left(bpy.context)[0] < 0.01, "First Pair Exact", ms.STEP["op"].left(bpy.context))
    yield from button("Remove Last")
    ok(stage() == "to" and len(ms.STEP["op"].B) == 2, "Remove Last: the third target", stage())
    yield from button("Keep Original")
    n = len([o for o in bpy.data.objects if root.is_surface(o)])
    yield from key('RET')
    part = bpy.data.objects["part"]
    obs = [o for o in bpy.data.objects if root.is_surface(o)]
    new = [o for o in obs if o.name not in ("part", "wall")]
    ok(stage() is None and len(obs) == n + 1 and np.abs(cvs(part) - home).max() < 1e-7, "Keep Original, Enter: a copy, the part stays", len(obs) - n)
    ok(bool(new) and np.abs(cvs(new[0])[2] - (0.25, 0.05, -0.02)).max() < 1e-5, "the copy is at the targets")
    # the same move on another part, then another tool ends the step
    yield from start("adjust", [wall])
    w = cvs(wall)
    yield from button("Same Move")
    ok(np.abs(cvs(wall) - w).max() > 0.01, "Same Move shows the last move")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.two_planes('INVOKE_DEFAULT')
    yield 0.3
    ok(np.abs(cvs(wall) - w).max() == 0.0 and stage() == "start", "another tool: the preview is taken back", stage())
    yield from key('ESC')
    ok(stage() is None and not ms.STEP["handles"], "all ended")
    # what a click takes as a plane: curves, a construction plane, a mesh (in an orthographic view)
    for o in (part, wall, *new):
        o.hide_set(True)
        for c in o.children:
            c.hide_set(True)
    rv.view_perspective = 'ORTHO'
    ce, co = sys.modules[M + ".curveedit"], sys.modules[M + ".construct"]
    kn = [0.0] * 4 + [1.0] * 4
    n = Vector((0.0, 0.6, 0.8))
    flat = ce.new_curve(bpy.context, "flat", (3, kn, [Vector((x, 0, 0)) + Vector((0, 0.8, -0.6)) * y for x, y in ((0, 0), (0.03, 0.04), (0.06, 0.04), (0.09, 0))], None))
    ce.new_curve(bpy.context, "straight", (3, kn, [(0.15 + 0.01 * i, -0.02, 0.02 * i) for i in range(4)], None))
    me = bpy.data.meshes.new("block")
    me.from_pydata([(0.2, 0.05, 0), (0.28, 0.05, 0), (0.28, 0.12, 0), (0.2, 0.12, 0)], [], [(0, 1, 2, 3)])
    mesh = bpy.data.objects.new("block", me)
    bpy.context.scene.collection.objects.link(mesh)
    turn = Quaternion((0.9, 0.1, 0.3, 0.2)).normalized().to_matrix().to_4x4()
    turn.translation = (0.05, 0.1, 0.05)
    cp = co._new(bpy.context, "PLANE", turn, 0.03)
    yield 0.5
    mid = Vector(root.sc.curve_eval(ce.world(flat), 0.5, 0)[0])
    edge = sys.modules[M + ".picking"].construction_lines(cp)[0]
    for what, at, want in (("planar curve: its plane", mid, n), ("straight line: square to it", Vector((0.165, -0.02, 0.03)), Vector((0.01, 0, 0.02)).normalized()),
                           ("mesh: its face", Vector((0.23, 0.08, 0)), Vector((0, 0, 1))),
                           ("construction plane: its frame", (Vector(edge[0]) * 0.7 + Vector(edge[1]) * 0.3), turn.col[2].to_3d())):
        yield from start("two_planes", [mesh])
        yield from click(at)
        op = ms.STEP["op"]
        got = Vector(op.start_normal)
        ok(stage() == "target" and abs(abs(got.dot(want)) - 1) < 1e-5, what, op.said, op.note)
        ok(op.axes.get("start") == ("construction" in what), "   an X direction of its own: only the construction plane")
        yield from key('ESC')
    yield from start("adjust", [mesh])
    yield from click((0.215, 0.06, 0), ctrl=True)
    ok(ms.STEP["op"].A and (Vector(ms.STEP["op"].A[0]) - Vector((0.2, 0.05, 0))).length < 1e-6, "Ctrl on a mesh: its nearest vertex", ms.STEP["op"].A)
    q = Vector(root.sc.curve_eval(ce.world(flat), 0.3, 0)[0])
    yield from click(q, ctrl=True, alt=True)
    B = ms.STEP["op"].B
    ok(bool(B) and (Vector(B[0]) - q).length < 0.0006, "Ctrl+Alt: a target on the curve", B)
    yield from click((region.width * 0.2, region.height * 0.25))
    ok(stage() == "from" and ms.STEP["op"].note != "", "a click beside the objects is no point on them", ms.STEP["op"].note)
    yield from key('ESC')
    ok(max(abs(x) for x in mesh.matrix_world.translation) == 0.0, "Esc: the mesh is back")
