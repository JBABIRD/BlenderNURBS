# SPDX-License-Identifier: GPL-3.0-or-later
"""Four uses of v0.488.0 with the mouse (simulated input): Attach joins the edges that were clicked, Curve Planarize takes a construction plane picked
with the curve (User Defined Plane), Transform Curve's Rotate with the curve snap turns the curve until it passes through the place on the other curve,
Multi Blend's Edge Continuity G2 with two sides; options changed in the options window, one undo:

    python dev/run_checks.py --events dev/events_edges_and_planes.py"""
import json
import math

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Matrix, Quaternion, Vector
    vm, ce, se, ed, hd = (sys.modules[M + "." + n] for n in ("viewmath", "curveedit", "surfedit", "edges", "handles"))
    sc, win = root.sc, bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    kn = [0.0] * 4 + [1.0] * 4

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def srf(name, f):
        I = np.linalg.inv(np.array([[math.comb(3, j) * (i / 3) ** j * (1 - i / 3) ** (3 - j) for j in range(4)] for i in range(4)]))
        V = np.array([[f(i / 3, j / 3) for j in range(4)] for i in range(4)], dtype=float)
        o = root.create_cage(name, (3, 3, kn, kn, 4, 4, [tuple(map(float, p)) for p in (np.einsum("ia,jb,abc->ijc", I, I, V) * k).reshape(-1, 3)], None),
                             [bpy.context.scene.collection])
        root.rebuild_display(o)
        return o

    def crv(name, P):
        return ce.new_curve(bpy.context, name, (3, kn, [tuple(float(x) * k for x in p) for p in P], None))

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def at(p):
        return vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)

    def click(p, **mods):
        for a in (('MOUSEMOVE', 'NOTHING'), ('LEFTMOUSE', 'PRESS'), ('LEFTMOUSE', 'RELEASE')):
            send(*a, at(p), **mods)
            yield 0.12
        yield 0.3

    def key(kind, **mods):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (300, 300), **mods)
            yield 0.1
        yield 0.4

    def look(x, y, d):
        rv = region.data
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), Vector((x, y, 0)) * k, d * k

    def clear():
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.context.view_layer.update()

    def unpick():
        ed.set_picked(bpy.context.scene, [])
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        bpy.context.view_layer.objects.active = None
        root.remember_selection(bpy.context.view_layer)
    last = lambda: bpy.context.window_manager.operators[-1]
    again = lambda: ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    # ------------------------------------------------------------ Attach: A's far left edge and B's far right one, not the two that lie together
    clear()
    srf("A", lambda u, v: (100 * u, 100 * v, 0))
    srf("B", lambda u, v: (102 + 100 * u, 100 * v, 0))
    unpick()
    look(100, 50, 330)
    yield 0.8
    ui(bpy.ops.ed.undo_push, message="attach")
    for near, places in (("the two far edges", ((1, 55, 0), (201, 55, 0))), ("inside both: the two that lie together", ((50, 55, 0), (150, 55, 0)))):
        had = set(bpy.data.objects.keys())
        ui(bpy.ops.surfcore.surface_attach, 'INVOKE_DEFAULT', True)
        yield 0.4
        for p in places:
            yield from click(p)
        yield 0.4
        ob = bpy.context.view_layer.objects.active
        ok(last().bl_idname == "SURFCORE_OT_surface_attach" and ob is not None, "Attach, clicked " + near, last().bl_idname, ob and ob.name)
        for mode in ("CONNECT", "BLEND"):
            last().mode = mode
            r = again()
            yield 0.4
            ob = bpy.context.view_layer.objects.active
            S = se.sworld(ob)
            (u0, u1), (v0, v1) = se.domain(S)
            E = np.array(sc.surface_eval(S, [(u0, 0.5 * (v0 + v1)), (u1, 0.5 * (v0 + v1))])[0])[:, 0] / k
            want = {100.0, 102.0} if "far" in near else {0.0, 202.0}
            ok(r == {'FINISHED'} and all(min(abs(x - w) for x in E) < 0.01 for w in want), f"   {mode}: its free ends are the edges not clicked", E.round(3))
        yield from key('Z', ctrl=True)
        ok({"A", "B"} <= set(bpy.data.objects.keys()) and len(bpy.data.objects) == len(had), "   undone: A and B again", sorted(bpy.data.objects.keys()))
        unpick()
    # ------------------------------------------------------------ Curve Planarize with a picked construction plane
    clear()
    crv("C", [(0, 0, 0), (40, 30, 25), (80, -30, -20), (120, 0, 15)])
    had = set(bpy.data.objects.keys())
    ui(bpy.ops.surfcore.construct_type, 'EXEC_DEFAULT', kind="PLANE", text="0 0 0")
    yield 0.3
    plane = next((o for o in bpy.data.objects if o.name not in had and o.get("sc_construction") == "PLANE"), None)
    ok(plane is not None, "a construction plane is there", sorted(set(bpy.data.objects.keys()) - had))
    T = Matrix.Translation(Vector((60, 70, 10)) * k) @ Matrix.Rotation(math.radians(20), 4, 'X') @ Matrix.Rotation(math.radians(-15), 4, 'Y')
    plane.matrix_world = T @ Matrix.Diagonal(plane.matrix_world.to_scale().to_4d())
    from importlib import import_module
    akey = import_module(M + ".evaluate").CPLANE_KEY
    if akey in bpy.context.scene:
        del bpy.context.scene[akey]
    unpick()
    look(60, 30, 260)
    yield 0.8
    P = np.array(ce.world(bpy.data.objects["C"])[2]) / k
    n, o = np.array(T.to_3x3().col[2]), np.array(T.translation) / k
    want = P - ((P - o) @ n)[:, None] * n
    from_plane = lambda: np.array(ce.world(bpy.data.objects["C"])[2]) / k
    plane.select_set(True)
    bpy.context.view_layer.objects.active = plane
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.ed.undo_push, message="planarize")
    ui(bpy.ops.surfcore.curve_planarize, 'INVOKE_DEFAULT', True)
    yield 0.4
    mid = np.array(sc.curve_eval(ce.world(bpy.data.objects["C"]), 0.3, 0)[0]) / k
    yield from click(tuple(mid))
    yield from key('RET')
    ok(last().bl_idname == "SURFCORE_OT_curve_planarize", "Curve Planarize, the plane picked before, the curve clicked: it runs", last().bl_idname)
    if last().bl_idname == "SURFCORE_OT_curve_planarize":
        last().keep_originals = False
        last().plane = "USER"
        r = again()
        yield 0.4
        ok(r == {'FINISHED'} and np.abs(from_plane() - want).max() < 1e-4, "   User Defined Plane in the options window: onto the picked plane", np.abs(from_plane() - want).max())
        last().plane = "BEST"
        again()
        yield 0.4
        last().plane = "USER"
        again()
        yield 0.4
        ok(np.abs(from_plane() - want).max() < 1e-4, "   Best and back again: the same", np.abs(from_plane() - want).max())
        yield from key('Z', ctrl=True)
        ok(np.abs(from_plane() - P).max() < 1e-6, "   undone: the curve as it was", np.abs(from_plane() - P).max())
    # ------------------------------------------------------------ Transform Curve: Rotate, the curve snap on a rail
    clear()
    crv("R", [(0, 0, 0), (30, 25, 0), (60, 25, 0), (90, 0, 0)])
    crv("Rail", [(60, 60, 0), (66, 60, 0), (72, 60, 0), (110, 60, 0)])
    unpick()
    look(55, 35, 230)
    bpy.context.scene.surfcore_xform_type = "ROTATE"
    yield 0.6
    bpy.data.objects["R"].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["R"]
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.surfcore.transform_curve, 'EXEC_DEFAULT')
    yield 0.5
    ui(bpy.ops.ed.undo_push, message="xform")
    R = lambda: ce.world(bpy.data.objects["R"])
    st = hd.state(bpy.data.objects["R"])
    st["active"] = 1
    hd.set_state(bpy.data.objects["R"], st)
    was = np.array(R()[2]) / k
    q = (66.0, 60.0, 0.0)                                       # 89.2 from the pivot: the curve's end reaches it
    size = lambda C: float(np.linalg.norm(np.diff(np.array(C[2]) / k, axis=0), axis=1).sum())
    yield from click(q, ctrl=True, alt=True)
    d = float(np.linalg.norm(np.array(sc.curve_closest(R(), tuple(x * k for x in q))[1]) / k - q))
    now = np.array(R()[2]) / k
    ok(d < 0.6 and np.abs(now - was).max() > 5, "Transform Curve, Rotate, Ctrl+Alt on the rail: the curve passes through the place", round(d, 4), now.round(2).tolist())
    ok(np.abs(now[0] - was[0]).max() < 1e-6 and abs(size(R()) - np.linalg.norm(np.diff(was, axis=0), axis=1).sum()) < 1e-6, "   turned about the other handle, its shape kept")
    there = now
    yield from click((108.0, 60.0, 0.0), ctrl=True, alt=True)   # 123 from the pivot, the curve reaches 90
    now = np.array(R()[2]) / k
    ok(np.abs(now - there).max() < 1e-6, "   a place out of reach: the curve stays", np.abs(now - there).max())
    ui(bpy.ops.wm.tool_set_by_id, name="surfcore.pick_tool", space_type='VIEW_3D')
    # ------------------------------------------------------------ Multi Blend, two sides, Edge Continuity
    clear()
    f = lambda x, y: -0.0004 * (x * x + y * y) + 0.0001 * x * y
    e = lambda t: -240 * t * (1 - t) * (1 + 0.8 * t)
    srf("M1", lambda s, t: (360 * t, 200 * s, f(360 * t, 200 * s)))
    srf("M2", lambda s, t: (360 * t, e(t) - 200 * s, f(360 * t, e(t) - 200 * s)))
    unpick()
    look(180, 0, 700)
    yield 0.8
    had = set(bpy.data.objects.keys())
    ed.set_picked(bpy.context.scene, [("M1", "U0"), ("M2", "U0")])
    ui(bpy.ops.ed.undo_push, message="blend")
    ui(bpy.ops.surfcore.multi_blend, 'INVOKE_DEFAULT', True)
    yield 0.6
    new = lambda: sorted(o.name for o in bpy.data.objects if o.name not in had and "sc_surface" in o)
    if not new():
        yield from key('RET')
        yield 0.6
    kind = lambda: [json.loads(bpy.data.objects[x]["sc_surface"])["du"] for x in new()]
    ok(last().bl_idname == "SURFCORE_OT_multi_blend" and kind() == [3] * 4, "Multi Blend with two picked edges: four patches of degree 3", last().bl_idname, kind())
    for c, deg in (("G2", 4), ("G1", 3), ("G2", 4)):
        last().edge_continuity = c
        r = again()
        yield 0.6
        ok(r == {'FINISHED'} and kind() == [deg] * 4, f"   Edge Continuity {c}: four patches of degree {deg}", r, kind())
    z = np.array(se.sworld(bpy.data.objects[new()[0]])[6])
    bpy.data.objects["M1"].location.z += 4 * k
    bpy.data.objects["M2"].location.z += 4 * k
    bpy.context.view_layer.update()
    yield 0.8
    up = (np.array(se.sworld(bpy.data.objects[new()[0]])[6]).reshape(-1, 3)[:, 2] - z.reshape(-1, 3)[:, 2]) / k
    ok(np.abs(up - 4).max() < 0.01, "   the sides moved up 4 mm: the patches follow", up.min(), up.max())
