# SPDX-License-Identifier: GPL-3.0-or-later
"""Hand changes on a surface with history (handchange.py) in a window: a CV moved with the mouse in Edit Mode, the curve moved with the mouse, undo and
redo of both in every order, the change taken off and that undone, Esc while the curve is being moved:
python dev/run_checks.py --events dev/events_hand_changes.py"""
import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ce, st = (sys.modules[M + "." + n] for n in ("viewmath", "curveedit", "surftools"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.86, 0.36, 0.13, 0.32)).normalized(), (0.06, 0.03, 0.0), 0.5
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: vm.location_3d_to_region_2d(region, rv, Vector(p))
    obj = lambda n: bpy.data.objects[n]
    cvs = lambda n="skin": np.array(root.surface_tuple(obj(n), world=True)[6])
    same = lambda P, tol=1e-6: float(np.abs(cvs() - P).max()) < tol
    k = 0.001

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def pick(obs):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[0]
        root.remember_selection(bpy.context.view_layer)
        yield 0.2

    def run(name, *a, **o):
        with bpy.context.temp_override(window=win, area=area, region=region):
            mod, fn = name.split(".")
            return getattr(getattr(bpy.ops, mod), fn)(*a, **o)

    def push(what):
        run("ed.undo_push", message=what)

    def grab(dy, end='LEFTMOUSE'):
        """Blender's own Move by the mouse, dy pixels up along Z."""
        send('MOUSEMOVE', 'NOTHING', (400, 300))
        yield 0.1
        run("transform.translate", 'INVOKE_DEFAULT', constraint_axis=(False, False, True))
        yield 0.1
        for i in range(1, 6):
            send('MOUSEMOVE', 'NOTHING', (400, 300 + dy * i / 5))
            yield 0.08
        send(end, 'PRESS', (400, 300 + dy))
        yield 0.05
        send(end, 'RELEASE', (400, 300 + dy))
        yield 0.3

    cs = [ce.new_curve(bpy.context, f"line{i}", (3, [0.0] * 4 + [1.0] * 4, [(40 * j * k, 60 * i * k, 12 * (j in (1, 2)) * k) for j in range(4)], None)) for i in range(2)]
    bpy.context.view_layer.update()
    yield from pick(cs)
    st._pick_order[:] = [c.name for c in cs]
    push("curves")
    print(run("surfcore.skin", 'EXEC_DEFAULT', True))
    yield 0.4
    s = next(o for o in bpy.data.objects if "sc_surface" in o)
    s.name = "skin"
    root.set_controls(s, True)
    yield 0.2
    push("skin")
    G = cvs()
    # ---- a CV moved with the mouse in Edit Mode
    yield from pick([obj("skin")])
    run("object.mode_set", mode='EDIT')
    yield 0.3
    import bmesh
    bm = bmesh.from_edit_mesh(obj("skin").data)
    bm.verts.ensure_lookup_table()
    for v in bm.verts:
        v.select = v.index == 2
    bm.select_flush(False)
    bmesh.update_edit_mesh(obj("skin").data)
    yield 0.2
    yield from grab(60)
    run("object.mode_set", mode='OBJECT')
    yield 0.4
    E = cvs()
    ok(np.abs(E - G).max() > 2 * k and (np.abs(E - G).max(axis=1) > 1e-7).sum() == 1, "a CV moved in Edit Mode", np.abs(E - G).max() / k)
    push("CV moved")
    # ---- the curve moved with the mouse
    yield from pick([obj("line1")])
    push("pick")
    yield from grab(50)
    X = cvs()
    up = obj("line1").matrix_world.translation.z
    others = [i for i in range(len(E)) if i != 2]
    D = X - G
    ok(up > 2 * k and abs(D[others][:, 2].max() - up) < 1e-6 and abs(D[2, 2] - (E - G)[2, 2] - (up if abs(D[3, 2] - D[2, 2]) < 0 else 0)) < 2 * up,
       "the curve moved with the mouse: the surface follows with the change", up / k, (D[:, 2] / k).round(3).tolist(), obj("skin")["sc_report"])
    ok(np.linalg.norm(X[2] - E[2]) < 1.2 * up and np.linalg.norm(X[2] - G[2]) > 0.8 * np.linalg.norm(E[2] - G[2]), "   the CV keeps its distance")
    push("curve moved")
    # ---- undo and redo
    z1 = lambda: obj("line1").matrix_world.translation.z
    for what, want, z in (("undo", E, 0.0), ("redo", X, up), ("undo", E, 0.0)):
        for _ in range(3):                               # (Blender's move and the push above are steps of their own)
            run("ed." + what)
            yield 0.5
            if abs(z1() - z) < 1e-7:
                break
        ok(abs(z1() - z) < 1e-7 and same(want), f"{what} of the curve's move", z1() / k, np.abs(cvs() - want).max() / k)
    yield from pick([obj("line1")])
    push("pick")
    yield from grab(50)
    ok(abs(z1() - up) < 0.02 * k and np.abs(cvs() - X).max() < 0.02 * k, "moved again after the undo: the same surface", z1() / k, np.abs(cvs() - X).max() / k)
    X = cvs()
    push("again")
    # ---- Esc in a move
    yield from grab(80, 'ESC')
    ok(same(X), "Esc while the curve is moved: as before", np.abs(cvs() - X).max() / k)
    # ---- the change taken off, undone
    yield from pick([obj("skin")])
    push("pick")
    print(run("surfcore.remove_hand_changes", 'EXEC_DEFAULT', True))
    yield 0.4
    P = cvs()
    ok(np.linalg.norm(P[2] - X[2]) > 2 * k and np.abs(P[others] - X[others]).max() < 1e-7, "Remove Hand Changes: only the CV goes back", np.abs(P - X).max(axis=1).round(6).tolist())
    run("ed.undo")
    yield 0.5
    ok(same(X), "   undone: the change is there again", np.abs(cvs() - X).max() / k)
    yield from pick([obj("line1")])
    push("pick")
    z = z1()
    yield from grab(-50)
    D = cvs() - X
    ok(z1() < z - 2 * k and np.abs(D[[1, 3, 5, 7], 2] - (z1() - z)).max() < 1e-6 and np.abs(D[[0, 4, 6]]).max() < 1e-6 and np.linalg.norm(cvs()[2] - G[2]) > 2 * k,
       "   and goes on following", (z1() - z) / k, (D[:, 2] / k).round(3).tolist())
    # ---- undo back to the plain skin, a new change there
    for _ in range(14):
        if np.abs(cvs() - G).max() < 1e-7:
            break
        run("ed.undo")
        yield 0.35
    ok(same(G), "undone back to the skin as built")
    yield from pick([obj("skin")])
    push("pick")
    yield from grab(40)
    H = cvs()
    yield from pick([obj("line0")])
    push("pick")
    yield from grab(30)
    a, z = cvs(), obj("line0").matrix_world.translation.z
    low = [0, 2, 4, 6]
    ok(np.abs(H - G).max() > 1 * k and z > 1 * k and np.abs((a - H)[low, 2] - z).max() < 1e-5 and np.abs((a - H)[[1, 3, 5, 7]]).max() < 1e-5,
       "then the whole surface moved with the mouse: that stays when a curve is moved", np.abs(H - G).max() / k, z / k, ((a - H)[:, 2] / k).round(3).tolist(), obj("skin")["sc_report"])
