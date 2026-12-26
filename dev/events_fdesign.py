# SPDX-License-Identifier: GPL-3.0-or-later
"""FDesign with simulated input on a grille of 52 surfaces: All Visible, a box drag, everything picked before; references clicked behind the picked
geometry, the buttons, a typed factor, Fixed Edges, Esc, undo, changed options, another tool:
python dev/run_checks.py --events dev/events_fdesign.py (SHOT=folder keeps pictures)"""
import os

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ms = (sys.modules[M + "." + n] for n in ("viewmath", "meshselect"))
    where = {"__name__": "fdesign_grille"}
    path = os.path.join(os.environ["SC_TREE"], "dev", "fdesign_grille.py")
    exec(compile(open(path, encoding="utf-8").read(), path, "exec"), where)
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.86, 0.42, 0.13, 0.26)).normalized(), (0.32, 0.25, 0.0), 1.35
    import json
    k = 0.001

    def cage(name, g, loops=None):
        ob = root.create_cage(name, g, [bpy.context.scene.collection])
        if loops:
            ob["sc_trim"] = json.dumps({"loops": loops})
        root.rebuild_display(ob)
        return ob
    G = where["grille"](k)
    for n, g, lp in G:
        cage(n, g, lp)
    names = {n for n, _g, _l in G}
    S, T = where["references"](k)
    cage("ref", S), cage("mod", T)                                          # (over each other, as such references are)
    yield 1.0
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: vm.location_3d_to_region_2d(region, rv, Vector(p))
    ob = lambda n: bpy.data.objects[n]
    cvs = lambda n: np.array(root.surface_tuple(ob(n), world=True)[6])
    home = {n: cvs(n) for n in names}
    still = lambda: all(cvs(n).shape == home[n].shape and np.abs(cvs(n) - home[n]).max() < 1e-7 for n in names)
    at = lambda g, u, v: tuple(root.sc.surface_eval(g, [(u, v)])[0][0])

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
    op = lambda: ms.STEP["op"]
    corner = lambda g: at(g, 0.012, 0.012)                                  # (outside the grille: the reference is larger)
    # nothing picked: All Visible, the two references clicked, they leave the geometry
    yield from start("fdesign", [])
    ok(stage() == "pick", "waits for the geometry", stage())
    yield from shot("fdesign_pick.png")
    yield from button("All Visible")
    ok(stage() == "reference" and len(op().names) == 54, "All Visible: everything", stage(), len(op().names) if op() else None)
    yield from click(corner(S))
    ok(stage() == "modified" and op().ref == "ref", "the reference clicked", stage(), op().ref, op().note)
    yield from click(corner(T))
    ok(stage() == "reference" and op().done_pairs == [["ref", "mod"]] and set(op().names) == names, "the modified one clicked: both left the geometry", op().done_pairs, len(op().names))
    ok(bool(op().lines_now) and still(), "the new shape is shown as lines, nothing changed yet", len(op().lines_now or ()))
    yield from shot("fdesign_ready.png")
    full = np.array(op().lines_now)
    for c in "0.5":
        yield from key({"0": 'ZERO', "5": 'FIVE', ".": 'PERIOD'}[c])
    yield from key('RET')
    ok(stage() == "reference" and abs(op().factor - 0.5) < 1e-6 and np.abs(np.array(op().lines_now) - full).max() > 0.005, "0.5 Enter: half of the change", op().factor if op() else None)
    yield from key('ONE')
    yield from key('RET')
    ok(np.abs(np.array(op().lines_now) - full).max() < 1e-7, "1 Enter: all of it")
    yield from button("Rotation")
    ok(not op().rotation and np.abs(np.array(op().lines_now) - full).max() > 1e-4, "Rotation off: other lines")
    yield from button("Rotation")
    yield from key('RET')
    ok(stage() is None and not still() and np.abs(cvs("ref") - np.array(S[6])).max() < 1e-7, "Enter: changed, the references not")
    last = bpy.context.window_manager.operators[-1]
    ok(last.bl_idname == "SURFCORE_OT_fdesign", "the options window has it", last.bl_idname)
    print("    ", json.loads(last.said))
    done = cvs("bar0_front")
    yield from shot("fdesign_done.png")
    last.factor = -1.0
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    yield 0.6
    P = cvs("bar0_front")
    ok(np.abs(P[0] + done[0] - 2 * home["bar0_front"][0]).max() > 1e-5 and np.sign(P[0][2] - home["bar0_front"][0][2]) == -np.sign(done[0][2] - home["bar0_front"][0][2]), "Factor -1 afterwards: the other way", P[0].tolist())
    yield from key('Z', ctrl=True)
    yield 0.4
    ok(still(), "one Ctrl+Z: all as it was")
    # all of it picked before, references seen through it; Backspace, Fixed Edges, Esc
    yield from start("fdesign", [ob(n) for n in names])
    ok(stage() == "reference" and set(op().names) == names, "picked before: goes on to the reference at once", stage())
    yield from click(corner(S))
    yield from key('BACK_SPACE')
    ok(stage() == "reference" and op().ref == "", "Backspace: the reference again", stage())
    yield from click(corner(S))
    yield from click(corner(T))
    ok(op().done_pairs == [["ref", "mod"]], "two references", op().done_pairs)
    yield from button("Fixed Edges")
    ob("ref").hide_set(True), ob("mod").hide_set(True)
    B = next(g for n, g, _l in G if n == "bar0_side_lo")
    yield from click(at(B, 0.0, 0.5))
    ok(stage() == "edges" and len(op().edges) == 1 and op().edges[0][1] == "U0", "an edge clicked", op().edges, op().note)
    n, e = op().edges[0] if op().edges else ("bar0_side_lo", "U0")
    ok(op().tangent, "Tangent is on unless switched off")
    yield from button("Tangent")
    ok(not op().tangent, "Tangent off")
    yield from button("Tangent")
    yield from button("Duplicate")
    yield from shot("fdesign_edges.png")
    yield from button("Fixed Edges")
    yield from button("Done")
    new = bpy.data.objects.get(n + "_fdesign")
    ok(stage() is None and still() and new is not None, "Done with Duplicate: copies, the grille stays", stage())
    if new is not None:
        V = [(0.0, v) for v in np.linspace(0, 1, 7)]
        A = next(g for m, g, _l in G if m == n)
        ok(np.abs(np.array(root.sc.surface_eval(root.surface_tuple(new, world=True), V)[0]) - np.array(root.sc.surface_eval(A, V)[0])).max() < 1e-7, "the fixed edge did not move", n)
    yield from key('Z', ctrl=True)
    yield 0.4
    ok(still() and not [o for o in bpy.data.objects if "_fdesign" in o.name], "Ctrl+Z: the copies are gone")
    ob("ref").hide_set(False), ob("mod").hide_set(False)
    # a box drag picks, Esc, another tool
    yield from start("fdesign", [])
    w, h = region.width, region.height
    a, b = (w * 0.02 + 60, h * 0.12), (w * 0.97, h * 0.93)
    send('MOUSEMOVE', 'NOTHING', a)
    yield 0.05
    send('LEFTMOUSE', 'PRESS', a)
    yield 0.05
    for t in (0.02, 0.1, 0.4, 0.8, 1.0):
        send('MOUSEMOVE', 'NOTHING', (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        yield 0.05
    send('LEFTMOUSE', 'RELEASE', b)
    yield 0.5
    yield from key('RET')
    ok(stage() == "reference" and len(op().names) >= 52, "a box drag and Enter: the whole grille", stage(), len(op().names) if op() else None)
    yield from key('ESC')
    ok(stage() is None and still(), "Esc: nothing changed", stage())
    yield from start("fdesign", [ob(n) for n in names])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.two_planes('INVOKE_DEFAULT')
    yield 0.3
    ok(op() is not None and op().bl_idname == "SURFCORE_OT_two_planes" and still(), "another tool ends it", op().bl_idname if op() else None)
    yield from key('ESC')
    ok(stage() is None and not ms.STEP["handles"], "all ended")
