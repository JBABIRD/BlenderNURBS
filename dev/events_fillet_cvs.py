# SPDX-License-Identifier: GPL-3.0-or-later
"""CVs of a fillet and of its masters moved with the mouse, Controls ON on all of them (Pick CV puts them into Edit Mode together): the fillet follows
its masters before and after its own CVs were moved, in Edit Mode and after it (user report 2027-01-01):
python dev/run_checks.py --events dev/events_fillet_cvs.py"""
import bpy


def steps():
    import sys
    import bmesh
    import numpy as np
    from mathutils import Quaternion
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.86, 0.36, 0.13, 0.32)).normalized(), (0.05, 0.05, 0.0), 0.5
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    bad = []

    def ok(good, what, *more):
        print("ok  " if good else "FAIL", what, *more)
        if not good:
            bad.append(what)
    obj = lambda n: bpy.data.objects[n]

    def run(name, *a, **o):
        with bpy.context.temp_override(window=win, area=area, region=region):
            mod, fn = name.split(".")
            return getattr(getattr(bpy.ops, mod), fn)(*a, **o)

    def cvs(n):
        return np.array(root.surface_tuple(obj(n), world=True)[6], float) / k

    def drag(name, index, dy=6, end='LEFTMOUSE'):
        """One CV picked, moved along Z with the mouse."""
        for n in names:
            if obj(n).mode == 'EDIT':
                bm = bmesh.from_edit_mesh(obj(n).data)
                bm.verts.ensure_lookup_table()
                for v in bm.verts:
                    v.select = n == name and v.index in index
                bm.select_flush(False)
                bmesh.update_edit_mesh(obj(n).data)
        yield 0.1
        x, y = region.x + 300, region.y + 300
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
        yield 0.1
        run("transform.translate", 'INVOKE_DEFAULT', True, constraint_axis=(False, False, True))
        yield 0.1
        for i in range(1, 5):
            win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y + dy * i // 4)
            yield 0.08
        win.event_simulate(type=end, value='PRESS', x=x, y=y + dy)
        yield 0.05
        win.event_simulate(type=end, value='RELEASE', x=x, y=y + dy)
        yield 0.5

    def on_masters():
        """The largest distance (mm) of the fillet's contact edges from floor and wall (both stay planes here)."""
        P = cvs(names[2]).reshape(nu, nv, 3)
        planes = []
        for n in names[:2]:
            Q = cvs(n)
            c = Q.mean(0)
            planes.append((c, np.linalg.svd(Q - c)[2][2]))
        return min(max(min(np.abs((e - c) @ m).max() for e in pair) for c, m in planes) for pair in ((P[0], P[-1]), (P[:, 0], P[:, -1])))

    def bump():
        """Where along the fillet (y) its CVs are off the others' row the most."""
        P = cvs(fil).reshape(nu, nv, 3)
        P = P if np.ptp(P[:, 0, 1]) > 50 else P.transpose(1, 0, 2)
        D = np.linalg.norm((P - np.median(P, axis=0))[:, :, [0, 2]], axis=2)
        i = np.unravel_index(D.argmax(), D.shape)
        return float(P[i][1]), float(D.max())

    K = [0.0, 0.0, 1.0, 1.0]
    made = []
    for n, P in (("floor", [(x, y, 0) for x in (0, 100) for y in (0, 100)]), ("wall", [(40, y, z) for y in (0, 100) for z in (-40, 60)])):
        o = root.create_cage(n, (1, 1, K, K, 2, 2, [tuple(c * k for c in p) for p in P], None), [bpy.context.collection])
        root.rebuild_display(o)
        made.append(o)
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(o in made)
    bpy.context.view_layer.objects.active = made[0]
    root.remember_selection(bpy.context.view_layer)
    yield 0.2
    there = {o.name for o in bpy.data.objects}
    print(run("surfcore.surface_fillet", 'EXEC_DEFAULT', True, radius=10 * k))
    yield 0.4
    fil = next(o.name for o in bpy.data.objects if o.name not in there and "sc_surface" in o)
    names = ["floor", "wall", fil]
    d = root.surf_def(obj(fil))
    nu, nv = d["nu"], d["nv"]
    ok(on_masters() < 1e-3, "the fillet on its masters", nu, nv, on_masters())
    for n in names:
        root.set_controls(obj(n), True)
    yield 0.3
    mid = nv + nv // 2 if np.ptp(cvs(fil).reshape(nu, nv, 3)[:, 0, 1]) > 50 else (nu // 2) * nv + 1         # (near one end: not to be found at the other)
    for shown in ("all three", "the masters"):
        if shown == "the masters":
            bpy.ops.surfcore.pick_mode(mode="OBJECT")
            yield 0.3
            root.set_controls(obj(fil), False)
            yield 0.3
        bpy.ops.surfcore.pick_mode(mode="CV")
        yield 0.4
        run("ed.undo_push", message="start")
        states, at = [("start", cvs(fil), cvs("floor"))], -1
        print("--- controls on:", shown, "modes", [obj(n).mode for n in names])
        for what, name, index in (("a master's CVs", "floor", (0, 1, 2, 3)), ("the fillet's own CV", fil, (mid,)), ("the master again", "floor", (0, 1, 2, 3)), ("the fillet again", fil, (mid,)),
                                  ("the wall", "floor", (0, 1))):
            if obj(name).mode != 'EDIT':
                continue
            A = cvs(fil), cvs(name)
            yield from drag(name, index, 6 if what != "the master again" else -9)
            moved = np.abs(cvs(name) - A[1]).max()
            ok(moved > 0.3 and on_masters() < 0.01, f"{what} moved in Edit Mode: the contact edges on the masters", "moved %.3g" % moved, "off %.4g mm" % on_masters(),
               "fillet moved %.3g" % np.abs(cvs(fil) - A[0]).max(), "hand change at y = %.0f, %.3g mm" % bump(), obj(fil).get("sc_report"))
            states.append((what, cvs(fil), cvs("floor")))
        # ---- undo and redo in Edit Mode: the fillet and its master as they were, and the history goes on from there
        for step in ("ed.undo", "ed.undo", "ed.redo", "ed.redo", "ed.undo", "ed.undo"):
            at += -1 if step == "ed.undo" else 1
            run(step)
            yield 0.5
            what, F, L = states[at]
            ok(np.abs(cvs(fil) - F).max() < 1e-3 and np.abs(cvs("floor") - L).max() < 1e-3, f"{step}: as after '{what}'", "fillet off %.4g" % np.abs(cvs(fil) - F).max(), "floor off %.4g" % np.abs(cvs("floor") - L).max())
        H = cvs(fil)
        yield from drag("floor", (0, 1, 2, 3))
        d1 = np.sort(np.linalg.norm(cvs(fil) - H, axis=1))
        ok(on_masters() < 0.01 and d1[-1] < 8, "the master moved after the undo", "off %.4g mm" % on_masters(), "fillet moved %.3g" % d1[-1], obj(fil).get("sc_report"))
        bpy.ops.surfcore.pick_mode(mode="OBJECT")
        yield 0.5
        ok(on_masters() < 0.01, "Edit Mode left", "off %.4g mm" % on_masters(), obj(fil).get("sc_report"), "history", "sc_build" in obj(fil))
        A = cvs(fil)
        obj("floor").location.z += 3 * k
        yield 0.5
        ok(on_masters() < 0.01 and np.abs(cvs(fil) - A).max() > 1, "then a master moved as a whole", "off %.4g mm" % on_masters(), obj(fil).get("sc_report"))
    # ---- the same with a Freeform Blend: its ends on the two edges (G1)
    for o in list(bpy.data.objects):
        if "sc_surface" in o or o.get("sc_display"):
            bpy.data.objects.remove(o)
    made = []
    for n, x, z in (("left", (0, 40), 0), ("right", (80, 120), 20)):
        o = root.create_cage(n, (1, 1, K, K, 2, 2, [tuple(c * k for c in p) for p in [(a, y, z) for a in x for y in (0, 100)]], None), [bpy.context.collection])
        root.rebuild_display(o)
        made.append(o)
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(o in made)
    bpy.context.view_layer.objects.active = made[1]
    root.remember_selection(bpy.context.view_layer)
    yield 0.2
    print(run("surfcore.blend_surface", 'EXEC_DEFAULT', True))
    yield 0.4
    bl = next(o.name for o in bpy.data.objects if "sc_sblend" in o)
    names = ["left", "right", bl]
    for n in names:
        root.set_controls(obj(n), True)
    yield 0.2

    def gaps():
        """The largest distance (mm) of the blend's end corners from the corners of the two surfaces."""
        P, Q = cvs(bl), np.concatenate([cvs("left")[2:], cvs("right")[:2]])
        return max(np.linalg.norm(P - q, axis=1).min() for q in Q)
    bpy.ops.surfcore.pick_mode(mode="CV")
    yield 0.4
    run("ed.undo_push", message="start")
    states = [("start", cvs(bl), cvs("left"))]
    inner = len(cvs(bl)) // 2
    for what, name, index in (("a surface's edge", "left", (2, 3)), ("the blend's own CV", bl, (inner,)), ("the edge again", "left", (2, 3))):
        A = cvs(bl)
        yield from drag(name, index)
        ok(gaps() < 0.01 and np.abs(cvs(bl) - A).max() > 1, f"Freeform Blend, {what} moved in Edit Mode: its ends on the edges", obj(bl).mode, "off %.4g mm" % gaps(), obj(bl).get("sc_report"))
        states.append((what, cvs(bl), cvs("left")))
    at = len(states) - 1
    for step in ("ed.undo", "ed.undo", "ed.redo"):
        at += -1 if step == "ed.undo" else 1
        run(step)
        yield 0.5
        what, F, L = states[at]
        ok(np.abs(cvs(bl) - F).max() < 1e-3 and np.abs(cvs("left") - L).max() < 1e-3, f"{step}: as after '{what}'", "blend off %.4g" % np.abs(cvs(bl) - F).max())
    bpy.ops.surfcore.pick_mode(mode="OBJECT")
    yield 0.5
    ok(gaps() < 0.01 and "hand" in obj(bl)["sc_report"], "Edit Mode left", "off %.4g mm" % gaps(), obj(bl).get("sc_report"))
    print(f"{len(bad)} failed")
