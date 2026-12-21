# SPDX-License-Identifier: GPL-3.0-or-later
"""Conform Rig's handles, Query Edit on the three rigs and Lattice Rig's Commit with simulated input:
python dev/run_checks.py --events dev/events_conform_rig.py"""
import importlib
import math
import os

import bpy
import numpy as np

cm, bm, tm, rr, lr, pr = (importlib.import_module(M + "." + n) for n in ("conformman", "bendman", "twistman", "rigrecord", "latticerig", "prompts"))


def steps():
    from mathutils import Quaternion
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0, 0, 0), 0.3
    col, kn = bpy.context.scene.collection, [0.0] * 4 + [1.0] * 4
    dome = [(0.04 * (i - 1.5), 0.08 / 3 * (j - 1.5), (24 if i in (1, 2) else 0) / 1000 + (12 if j in (1, 2) else 0) / 1000) for i in range(4) for j in range(4)]
    flat = [(x / 1000, y / 1000, 0.04) for x in (-15, -5, 5, 15) for y in (-10, -10 / 3, 10 / 3, 10)]
    dest, plate = (root.create_cage(n, (3, 3, kn, kn, 4, 4, P, None), [col]) for n, P in (("dome", dome), ("plate", flat)))
    strip = root.create_cage("strip", (3, 1, [0, 0, 0, 0, 1, 2, 2, 2, 2], [0, 0, 1, 1], 5, 2,
                                       [(x / 1000, y / 1000, 0.0) for x in (0, 25, 50, 75, 100) for y in (-70, -60)], None), [col])
    for o in (dest, plate, strip):
        root.rebuild_display(o)
    axis = importlib.import_module(M + ".curveedit").new_curve(bpy.context, "axis", sc.curve_from_cvs([(-0.05, 0.07, 0), (0, 0.07, 0), (0.05, 0.08, 0)], 2, "uniform"))
    yield 0.5
    out, vl = [], bpy.context.view_layer

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got)

    def ev(type, value, at, **kw):
        win.event_simulate(type=type, value=value, x=int(at[0]), y=int(at[1]), **kw)
    mid = (region.x + region.width // 2, region.y + region.height // 2 - 200)

    def key(*names, **kw):
        for n in names:
            ev(n, 'PRESS', mid, **kw)
            yield 0.05
            ev(n, 'RELEASE', mid, **kw)
            yield 0.05

    def drag(button, a, d):
        ev('MOUSEMOVE', 'NOTHING', a)
        yield 0.1
        ev(button, 'PRESS', a)
        yield 0.1
        for f in (0.5, 1.0):
            ev('MOUSEMOVE', 'NOTHING', (a[0] + d[0] * f, a[1] + d[1] * f))
            yield 0.15
        ev(button, 'RELEASE', (a[0] + d[0], a[1] + d[1]))
        yield 0.2

    def click(man, name):
        _n, x, y, w, h = next(b for b in man.buttons(region, rv) if b[0] == name)
        at = (region.x + int(x + w / 2), region.y + int(y + h / 2))
        ev('MOUSEMOVE', 'NOTHING', at)
        yield 0.1
        ev('LEFTMOUSE', 'PRESS', at)
        yield 0.1
        ev('LEFTMOUSE', 'RELEASE', at)
        yield 0.2

    def wait(test):
        for _ in range(100):
            if test():
                return
            yield 0.05

    def pick(obs):
        for o in vl.objects:
            o.select_set(o in obs)
        vl.objects.active = obs[-1]
        root.remember_selection(vl)
        bpy.ops.ed.undo_push(message="picked")

    def start(op, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return getattr(bpy.ops.surfcore, op)('INVOKE_DEFAULT', True, **kw)

    def shot(n):
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot_area(filepath=os.environ["SHOT"] + n + ".png")
    cvs = lambda o: np.array(root.surface_tuple(o, world=True)[6]) * 1000

    pick([plate, dest])
    yield 0.3
    start("conform_rig")
    yield from wait(lambda: cm._state["running"])
    ok("handles running after the tool", cm._state["running"])
    made = vl.objects.active.name
    S, L = cm._state["S"], lambda: cm._state["values"]
    at = lambda: np.array(sc.surface_eval(S, [(L()["contact_u"], L()["contact_v"])])[0][0]) * 1000
    far = (mid[0] - 150, mid[1] + 60)
    per = cm.unit_per_px(region, rv, (0, 0, 0)) * 1000
    p0 = at()
    yield from drag('LEFTMOUSE', far, (70, 45))
    ok("Translate: the contact point goes with the mouse", np.abs((at() - p0)[:2] - (70 * per, 45 * per)).max() < 0.01, ((at() - p0)[:2], (70 * per, 45 * per)))
    yield from key('PERIOD', 'FIVE', 'SPACE', 'PERIOD', 'FIVE', 'RET')
    ok(".5 .5 + Enter: the middle", (L()["contact_u"], L()["contact_v"]) == (0.5, 0.5), L())
    shot("_translate")
    yield from click(cm, "ROTATE")
    yield from drag('RIGHTMOUSE', far, (60, 10))
    ok("Rotate: 60 px, 30 degrees", abs(math.degrees(L()["rotate"]) - 30) < 1e-6, L()["rotate"])
    yield from key('R', 'ONE', 'FIVE', 'RET')
    ok("r 15 + Enter: 45 degrees", abs(math.degrees(L()["rotate"]) - 45) < 1e-6, L()["rotate"])
    yield from key('TAB')
    yield from drag('MIDDLEMOUSE', far, (100, 0))
    ok("Tab, Scale, middle button: along the surface", abs(L()["scale_surface"] - 2 ** 0.5) < 1e-6 and L()["scale"] == 1.0, L())
    yield from click(cm, "ELEVATE")
    yield from key('FIVE', 'RET')
    ok("Elevate: 5 mm typed", abs(L()["elevate"] - 0.005) < 1e-9, L()["elevate"])
    yield from click(cm, "FLIP")
    ok("Flip", L()["flip"] is True)
    yield from click(cm, "FLIP")
    yield from click(cm, "CONTACT")
    ok("Contact: Reset and Done", [b[0] for b in cm.buttons(region, rv)] == ["RESET", "DONE"])
    shot("_contact")
    e = cm.contact_handles(region, rv)[("ARROW", 0)]
    was = cvs(bpy.data.objects[made])
    yield from drag('LEFTMOUSE', (region.x + round(e[0]), region.y + round(e[1])), (50, 0))
    ok("the X arrow moves the contact point", abs(L()["contact_point"][0] * 1000 - 50 * per) < 0.01 and np.abs(cvs(bpy.data.objects[made]) - was).max() > 1,
       (L()["contact_point"], 50 * per))
    yield from click(cm, "RESET")
    ok("Reset", L()["contact_point"] == [0.0, 0.0, 0.0] and cm._state["mode"] == "CONTACT")
    yield from click(cm, "DONE")
    op = bpy.context.window_manager.operators[-1]
    ok("the options are in the last operation", op.bl_idname == "SURFCORE_OT_conform_rig" and abs(op.properties.elevate - 0.005) < 1e-6, op.bl_idname)
    yield from key('ESC')
    ok("Esc ends the handles", not cm._state["running"] and not cm._state["handlers"])
    shape = cvs(bpy.data.objects[made])

    # Query Edit: the rig and its handles again
    pick([bpy.data.objects[made]])
    start("query_edit")
    yield from wait(lambda: cm._state["running"])
    ok("Query Edit: Conform Rig's handles again, nothing moved", cm._state["running"] and np.abs(cvs(bpy.data.objects[made]) - shape).max() < 1e-4
       and abs(L()["elevate"] - 0.005) < 1e-6, np.abs(cvs(bpy.data.objects[made]) - shape).max())
    yield from click(cm, "ELEVATE")
    yield from key('EIGHT', 'RET')
    op = bpy.context.window_manager.operators[-1]
    ok("its drag goes into the opened tool", op.properties.sc_again == made and abs(op.properties.elevate - 0.008) < 1e-6, op.properties.sc_again)
    op.properties.elevate = 0.002                           # an option changed in the options window
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    yield 0.5
    ok("the options window's redo", abs(L()["elevate"] - 0.002) < 1e-6 and cm._state["running"], L()["elevate"])
    lifted = cvs(bpy.data.objects[made])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo()
    yield 0.4
    ok("undo: as before Query Edit", np.abs(cvs(bpy.data.objects[made]) - shape).max() < 1e-4 and np.abs(lifted - shape).max() > 1,
       np.abs(cvs(bpy.data.objects[made]) - shape).max())
    yield from key('ESC')
    for name, man, others in (("twist_rig", tm, []), ("bend_rig", bm, [bpy.data.objects["axis"]])):
        strip = bpy.data.objects["strip"]
        pick([strip, *others])
        start(name, **({"axis": "X"} if name == "twist_rig" else {}))
        if name == "twist_rig" and not man._state["running"]:          # (it waits for an axis curve: Alias asks for one)
            yield 0.2
            if pr.waiting["tool"]:
                yield from key('ESC')
                with bpy.context.temp_override(window=win, area=area, region=region):
                    bpy.ops.surfcore.twist_rig('EXEC_DEFAULT', True, axis="X")
        yield from wait(lambda: man._state["running"])
        yield from key('ESC')
        yield from wait(lambda: not man._state["running"])
        was = cvs(bpy.data.objects["strip"])
        pick([bpy.data.objects["strip"]])
        start("query_edit")
        yield from wait(lambda: man._state["running"])
        ok(f"Query Edit: {name}'s handles again, nothing moved", man._state["running"] and np.abs(cvs(bpy.data.objects["strip"]) - was).max() < 1e-4)
        yield from key('ESC')
    yield 0.2

    # Lattice Rig: Commit asks, then the tool asks for new targets
    pick([bpy.data.objects["strip"]])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.lattice_rig('EXEC_DEFAULT', True)
    yield 0.2
    shot("_lattice")
    ev('MOUSEMOVE', 'NOTHING', mid)
    yield 0.1
    start("lattice_commit")
    yield 0.5
    yield from key('RET')
    yield from wait(lambda: pr.waiting["tool"] == "surfcore.lattice_rig")
    ok("Commit: confirmed, nothing picked, Lattice Rig asks for new targets", lr.current(bpy.context) is None and not bpy.context.selected_objects
       and pr.waiting["tool"] == "surfcore.lattice_rig", (pr.waiting["tool"], bpy.context.selected_objects))
    yield from key('ESC')
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
