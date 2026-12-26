# SPDX-License-Identifier: GPL-3.0-or-later
"""What is built from a curve or surface follows after undo and redo (also over several steps, Edit Mode, Suspend Rebuilds), and what was changed on
it by hand stays when its source ends where it was (Blender's own Move, Rotate, Scale left with Esc, undo). After every step all results are built
again by force and compared with what was there (`stale`): a surface that did not follow shows, whatever the tools report.
python dev/run_checks.py --events dev/events_history.py          (UNITS=mm: in a millimetre scene)"""
import os

import bpy
import numpy as np


def steps():
    import sys
    import bmesh
    from mathutils import Quaternion
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    if os.environ.get("UNITS") == "mm":
        bpy.context.scene.unit_settings.scale_length = 0.001
        area.spaces.active.clip_start, area.spaces.active.clip_end = 1.0, 100000.0
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = ('PERSP', Quaternion((0.86, 0.36, 0.13, 0.32)).normalized(),
                                                                                 (120 * k, 50 * k, 20 * k), 700 * k)
    st, ce, se = (sys.modules[M + "." + n] for n in ("surftools", "curveedit", "surfedit"))
    obj = lambda n: bpy.data.objects[n]
    count = [0, 0]

    def ok(good, what, *more):
        count[not good] += 1
        print("ok  " if good else "FAIL", what, *(() if good else more), flush=True)

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def send(kind, value, m):
        win.event_simulate(type=kind, value=value, x=region.x + int(m[0]), y=region.y + int(m[1]))

    def pick(*names):
        for x in bpy.context.view_layer.objects:
            x.select_set(x.name in names)
        bpy.context.view_layer.objects.active = obj(names[-1])
        root.remember_selection(bpy.context.view_layer)

    def push(what):
        ui(bpy.ops.ed.undo_push, message=what)

    def new(name, op, **kw):
        have = set(bpy.data.objects.keys())
        ui(op, 'EXEC_DEFAULT', **kw)
        next(o for o in bpy.data.objects if o.name not in have and not o.get("sc_display")).name = name

    def cvs(n):
        o = obj(n)
        return np.array(root.surface_tuple(o, world=True)[6] if root.is_surface(o) else [p for s in root.curve_segments_world(o) for p in s[2]])

    def shown(n):
        o = root.display_child(obj(n))
        return np.array([o.matrix_world @ v.co for v in o.data.vertices])
    results = lambda: {n: np.vstack([cvs(n), shown(n)]) for n in ("rise", "skin", "own rise", "copy") if n in bpy.data.objects}
    far = lambda a, b: float(np.abs(a - b).max()) / k if a.shape == b.shape else 1e9

    def stale(what):
        """Are all results as a build from scratch makes them? (The decision what is built stays as it was.)"""
        noted = [d for d in (st._built_from, getattr(st, "_in_edit", None)) if d is not None]          # (v0.473.0 had one)
        keep, a = [dict(d) for d in noted], results()
        for d in noted:
            d.clear()
        for n in ("foot", "own"):
            obj(n).update_tag()
        bpy.context.view_layer.update()
        b = results()
        for d, was in zip(noted, keep):
            d.clear()
            d.update(was)
        getattr(sys.modules[M + ".history"], "forget_changes", int)()
        off = {n: round(far(a[n], b[n]), 4) for n in b}
        ok(max(off.values()) < 0.01, what, off)

    def move(d):
        return ui(bpy.ops.transform.translate, 'EXEC_DEFAULT', True, value=(0, d * k, 0))

    def undo(redo=False):
        ui(bpy.ops.ed.redo if redo else bpy.ops.ed.undo)
    # a curve -> an extruded surface -> its offset; one of Blender's own curves -> an extruded surface
    ce.new_curve(bpy.context, "foot", (3, [0.0] * 4 + [1.0] * 4, [(30 * i * k, 120 * k, 4 * i * k) for i in range(4)], None))
    cu = bpy.data.curves.new("own", 'CURVE')
    cu.dimensions = '3D'
    sp = cu.splines.new('NURBS')
    sp.points.add(3)
    for i, p in enumerate(sp.points):
        p.co = (30 * i * k, -50 * k, 5 * (i % 2) * k, 1)
    sp.use_endpoint_u, sp.order_u = True, 4
    bpy.context.collection.objects.link(bpy.data.objects.new("own", cu))
    yield 0.4
    pick("foot")
    new("rise", bpy.ops.surfcore.extrude, direction='Z', distance=30 * k)
    yield 0.3
    pick("rise")
    new("skin", bpy.ops.surfcore.surface_offset, distance=10 * k)
    yield 0.3
    pick("own")
    new("own rise", bpy.ops.surfcore.extrude, direction='Z', distance=30 * k)
    yield 0.3
    pick("foot")
    new("copy", bpy.ops.surfcore.array_tool, number_1=2, number_2=1)        # (a copy takes its place from the original's: its object is moved)
    yield 0.3
    # Blender's own curve
    obj("own").data.splines[0].points[1].co.z += 10 * k
    obj("own").data.update_tag()
    yield 0.3
    stale("a point of one of Blender's own curves moved: its surface follows")
    pick("own")
    ui(bpy.ops.object.mode_set, mode='EDIT')
    yield 0.2
    obj("own").data.splines[0].points[2].co.z += 10 * k
    obj("own").data.update_tag()
    yield 0.3
    ui(bpy.ops.object.mode_set, mode='OBJECT')
    yield 0.3
    stale("   also in Edit Mode")
    # steps of real tools: Blender makes the undo step before the results follow
    pick("foot")
    push("begin")
    yield 0.2
    move(7)
    yield 0.4
    pick("own")
    push("pick")
    yield 0.2
    move(3)
    yield 0.4
    for i in range(3):
        undo()
        yield 0.4
        stale(f"two moves, undo {i + 1}")
    for i in range(3):
        undo(True)
        yield 0.4
        stale(f"   redo {i + 1}")
    for i in range(3):
        undo()
    yield 0.4
    stale("   three times undo at once")
    pick("foot")
    move(7)
    yield 0.4
    stale("   and the same move again")
    # Edit Mode: there and back, undo in it, undo into it
    root.set_controls(obj("foot"), True)
    push("controls")
    yield 0.2
    ui(bpy.ops.object.mode_set, 'EXEC_DEFAULT', True, mode='EDIT')
    yield 0.2
    ui(bpy.ops.mesh.select_all, 'EXEC_DEFAULT', True, action='SELECT')
    move(6)
    yield 0.4
    stale("Edit Mode, CVs moved")
    undo()
    yield 0.4
    stale("   undone in Edit Mode")
    for d in (6, -6):
        bm = bmesh.from_edit_mesh(obj("foot").data)
        for v in bm.verts:
            v.co.y += d * k
        bmesh.update_edit_mesh(obj("foot").data)
        yield 0.4
    stale("   moved there and back")
    move(5)
    yield 0.4
    ui(bpy.ops.object.mode_set, 'EXEC_DEFAULT', True, mode='OBJECT')
    yield 0.4
    stale("   Edit Mode left")
    for i in range(4):
        undo()
        yield 0.4
        stale(f"   undo {i + 1} after that ({bpy.context.mode})")
    for i in range(4):
        undo(True)
        yield 0.4
        stale(f"   redo {i + 1} ({bpy.context.mode})")
    if bpy.context.mode != 'OBJECT':
        ui(bpy.ops.object.mode_set, 'EXEC_DEFAULT', True, mode='OBJECT')
    root.set_controls(obj("foot"), False)
    yield 0.3
    # Suspend Rebuilds, a change, undone, the same again, Resume
    bpy.context.scene.surfcore_history_suspended = True
    pick("foot")
    push("suspended")
    yield 0.2
    move(9)
    yield 0.3
    undo()
    yield 0.3
    pick("foot")
    move(9)
    yield 0.3
    sys.modules[M + ".history"].resume()
    yield 0.3
    stale("Suspend Rebuilds, moved, undone, moved, Resume Rebuilds")
    # what was changed by hand on the results

    def by_hand(n):
        T = root.surface_tuple(obj(n), world=True)
        P = [tuple(p) for p in T[6]]
        P[3] = (P[3][0], P[3][1] + 4 * k, P[3][2])
        se.replace_surface(obj(n), (*T[:6], P, T[7]))
    by_hand("rise")
    yield 0.3
    by_hand("skin")
    yield 0.3
    push("by hand")
    yield 0.3
    home = {n: (cvs(n), shown(n)) for n in ("foot", "rise", "skin")}

    def kept(what):
        off = {n: round(max(far(cvs(n), home[n][0]), far(shown(n), home[n][1])), 4) for n in home}
        ok(max(off.values()) < 1e-3, what, off)

    def dragged(op):
        send('MOUSEMOVE', 'NOTHING', (600, 400))
        yield 0.2
        ui(op, 'INVOKE_DEFAULT')
        yield 0.2
        for x in (640, 700, 760):
            send('MOUSEMOVE', 'NOTHING', (x, 430))
            yield 0.12
    for name, op in (("Move", bpy.ops.transform.translate), ("Rotate", bpy.ops.transform.rotate), ("Scale", bpy.ops.transform.resize)):
        for both in (False, True):
            pick(*(("skin", "rise", "foot") if both else ("foot",)))
            yield from dragged(op)
            live = far(cvs("rise"), home["rise"][0])
            for v in ('PRESS', 'RELEASE'):
                send('ESC', v, (760, 430))
                yield 0.15
            yield 0.2
            ok(live > 1, f"Blender's {name}{', the results picked too' if both else ''}: the results follow the drag", live)
            kept("   Esc: what was changed on them by hand is still there")
    # the way the tools with a preview go (Drag Keypoints, Stretch, Edit Point ...): they write the curve and have its results built themselves
    base = ce.world(obj("foot"))
    for d in (5, 9):
        ce.replace_curve(obj("foot"), (*base[:2], [(p[0], p[1] + d * k, p[2]) for p in base[2]], base[3]))
        yield 0.15
    ok(far(cvs("rise"), home["rise"][0]) > 1, "a tool's preview: the results follow")
    ce.replace_curve(obj("foot"), base)
    yield 0.3
    kept("   Esc in the tool: the same")
    ce.replace_curve(obj("foot"), (*base[:2], [(p[0], p[1] + 5 * k, p[2]) for p in base[2]], base[3]))
    yield 0.2
    by_hand("skin")
    yield 0.2
    mine = cvs("skin")
    ce.replace_curve(obj("foot"), base)
    yield 0.3
    ok(far(cvs("skin"), home["skin"][0]) > 0.1 and far(cvs("skin"), mine) > 1, "   what is built was changed itself meanwhile: nothing old is put back")
    push("changed")
    undo()
    yield 0.4
    kept("   undo: all as before")
    root.set_controls(obj("foot"), True)
    yield 0.2
    pick("foot")
    ui(bpy.ops.object.mode_set, mode='EDIT')
    yield 0.2
    ui(bpy.ops.mesh.select_all, action='SELECT')
    yield from dragged(bpy.ops.transform.translate)
    for v in ('PRESS', 'RELEASE'):
        send('ESC', v, (760, 430))
        yield 0.15
    ui(bpy.ops.object.mode_set, mode='OBJECT')
    yield 0.3
    root.set_controls(obj("foot"), False)
    yield 0.3
    kept("CVs moved in Edit Mode, Esc, Edit Mode left: the same")
    pick("foot")
    push("before")
    yield from dragged(bpy.ops.transform.translate)
    for v in ('PRESS', 'RELEASE'):
        send('LEFTMOUSE', v, (760, 430))
        yield 0.15
    yield 0.3
    stale("Blender's Move with a click at its end: built again")
    ok(far(cvs("foot"), home["foot"][0]) > 1, "   the curve was moved")
    undo()
    yield 0.4
    kept("   undone: what was changed by hand is back")
    obj("foot").location.y += 5 * k
    yield 0.4
    stale("a place typed in: built again")
    print(f"{count[0]} passed, {count[1]} failed")
