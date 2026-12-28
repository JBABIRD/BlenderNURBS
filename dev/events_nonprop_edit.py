# SPDX-License-Identifier: GPL-3.0-or-later
"""The non proportional view with simulated input, second part: CVs 5000 mm from the origin, closed curves, hand changes, a tool that waits for
picks, combs and trims, Four Panes: python dev/run_checks.py --events dev/events_nonprop_edit.py (--mm: a millimetre scene; SHOTS=folder)"""
import json
import math
import os

import bpy
import numpy as np


def steps():
    import sys
    from mathutils import Quaternion, Vector
    np_, nm, vm = (sys.modules[M + "." + n] for n in ("nonprop", "nonpropmath", "viewmath"))
    sc_, sc = bpy.context.scene, root.sc
    k = 0.001 / sc_.unit_settings.scale_length              # one millimetre
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    space.clip_end = 1e7 * k
    space.show_region_ui = False
    count = [0, 0]

    def ok(good, what, *more):
        count[not good] += 1
        print("ok  " if good else "FAIL", what, *more, flush=True)
    new = sys.modules[M + ".curveedit"].new_curve
    front = Quaternion((0.7071068, 0.7071068, 0.0, 0.0))
    st = {"r": region}
    over = lambda: dict(window=win, area=area, region=st["r"])
    pane = lambda: np_._panes.get(st["r"].as_pointer())
    at = lambda p: tuple(pane().map.pixels(p)[0])
    P = lambda ob: np.array(root.to_world(ob, root.cage_points(ob)))

    def send(kind, value, m, **mods):
        r = st["r"]
        win.event_simulate(type=kind, value=value, x=r.x + int(round(m[0])), y=r.y + int(round(m[1])), **mods)

    def drag(a, d, button='LEFTMOUSE', n=4, end=True, **held):
        a = tuple(int(round(x)) for x in a)
        send('MOUSEMOVE', 'NOTHING', a, **held)
        yield 0.05
        send(button, 'PRESS', a, **held)
        yield 0.05
        for i in range(1, n + 1):
            send('MOUSEMOVE', 'NOTHING', (a[0] + d[0] * i / n, a[1] + d[1] * i / n), **held)
            yield 0.04
        if end:
            send(button, 'RELEASE', (a[0] + d[0], a[1] + d[1]), **held)
            yield 0.3

    def click(m, **held):
        yield from drag(m, (0, 0), n=0, **held)

    def key(name, **held):
        m = (st["r"].width / 2, st["r"].height / 2)
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.05
        send(name, 'PRESS', m, **held)
        yield 0.05
        send(name, 'RELEASE', m, **held)
        yield 0.35

    def shot(name):
        if os.environ.get("SHOTS"):
            yield 0.2
            with bpy.context.temp_override(**over()):
                bpy.ops.screen.screenshot_area(filepath=os.path.join(os.environ["SHOTS"], name + ".png"))
            yield 0.2

    def pick(*obs):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        for o in obs:
            o.select_set(True)
        if obs:
            bpy.context.view_layer.objects.active = obs[0]
        root.remember_selection(bpy.context.view_layer)

    def look(p, sx, sy, q=front):
        """The view stretched, the point p in the middle, sx and sy mm per pixel."""
        rv = st["r"].data
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', q, p, 1000 * k
        yield 0.3
        if pane() is None:
            np_.set_box(win, area, st["r"], (300, 300), (500, 400))
        m = pane().map
        pane().show(nm.Map(m.axes, p, sx * k, sy * k, m.at))
        area.tag_redraw()
        yield 0.2

    def edit(ob, tool="surfcore.move_tool"):
        root.set_controls(ob, True)
        pick(ob)
        yield 0.2
        with bpy.context.temp_override(**over()):
            bpy.ops.surfcore.pick_mode(mode="CV")
        yield 0.2
        with bpy.context.temp_override(**over()):
            bpy.ops.wm.tool_set_by_id(name=tool)
        yield 0.2

    def leave():
        with bpy.context.temp_override(**over()):
            bpy.ops.surfcore.pick_mode(mode="OBJECT")
        yield 0.3
    # --- 5000 mm from the object's origin, moves of 0.001 mm
    one = [0.0, 0.0, 1.0, 1.0]
    far = root.create_cage("far", (1, 1, one, one, 2, 2, [(x * k + 1e-5 * k, y * k, 3000.12345 * k) for x in (5000, 5200) for y in (0, 100)], None),
                           [sc_.collection])
    root.rebuild_display(far)
    yield from edit(far)
    P0 = P(far)
    yield from look(P0[0], 0.00025, 0.00025 / 8)
    yield from click(at(P0[0]))
    n = np.nonzero(np_.cv_states(far)[0])[0].tolist()
    ok(len(n) == 1 and n[0] in (0, 1), "a CV 5000 mm away picked", n)
    n = n[0]
    yield from drag(at(P0[n]), (4, 0))
    d = (P(far)[n] - P0[n]) / k
    ok(np.abs(d - (0.001, 0, 0)).max() < 1e-9, "a move of 0.001 mm arrives", d)
    bpy.context.view_layer.update()
    f32 = [float(x) for x in np.array(root._mesh_points(far)[n]) / k]
    print("     the mesh alone would have", (f32[0] - P0[n][0] / k), "mm")
    yield from drag(at(P(far)[n]), (5, 0))
    d = (P(far)[n] - P0[n]) / k
    ok(np.abs(d - (0.00225, 0, 0)).max() < 1e-9, "and 0.00125 more", d)
    P1 = P(far)
    m = pane().map
    pane().show(nm.Map(m.axes, P1[n], 0.00001 * k, m.sy, m.at))
    yield from drag(at(P1[n]), (6, 0))
    ok((P(far) == P1).all(), "0.00006 mm is less than the mesh's step: nothing moves")
    pane().show(nm.Map(m.axes, P1[n], m.sx, m.sy, m.at))
    # (a drag that stayed within the step is a step of undo, too)
    yield from key('Z', ctrl=True)
    yield from key('Z', ctrl=True)
    far = bpy.data.objects["far"]                        # (an undo in Blender 5.3 makes the objects anew)
    d = (P(far)[n] - P0[n]) / k
    ok(np.abs(d - (0.001, 0, 0)).max() < 1e-9, "undo gives back the exact place", d)
    yield from key('Z', ctrl=True, shift=True)
    far = bpy.data.objects["far"]
    ok((P(far) == P1).all(), "redo too", np.abs(P(far) - P1).max() / k)
    yield from leave()
    ok((P(far) == P1).all(), "still so after Edit Mode", np.abs(P(far) - P1).max() / k)
    S = np.array(root.surface_tuple(far, world=True)[6])
    ok((S == P1).all(), "the surface has it")
    # --- a closed curve: a CV and its double
    kn = [i / 7 for i in range(-3, 11)]
    C = [(100 * math.cos(2 * math.pi * i / 7) * k, 0.0, 100 * math.sin(2 * math.pi * i / 7) * k) for i in (0, 1, 2, 3, 4, 5, 6, 0, 1, 2)]
    ring = new(bpy.context, "ring", (3, kn, C, None))
    yield from edit(ring)
    yield from look((0, 0, 0), 0.4, 0.1)
    p0 = P(ring)
    yield from click(at(p0[0]))
    yield from drag(at(p0[0]), (30, 20))
    d = P(ring) - p0
    ok(np.abs(d[0]).max() > k and np.abs(d[0] - d[7]).max() < 1e-12 and np.abs(np.delete(d, [0, 7], axis=0)).max() == 0, "a closed curve stays closed", d[[0, 7]] / k)
    yield from leave()
    np_.end()
    # --- a surface built from curves, one of its CVs moved by hand, then the curve
    a = new(bpy.context, "a", (3, [0.0] * 4 + [1.0] * 4, [(300 * i * k, 0, 0.1 * (i % 2) * k) for i in range(4)], None))
    b = new(bpy.context, "b", (3, [0.0] * 4 + [1.0] * 4, [(300 * i * k, 200 * k, 5 * k) for i in range(4)], None))
    pick(a, b)
    had = set(bpy.data.objects.keys())
    with bpy.context.temp_override(**over()):
        bpy.ops.surfcore.skin()
    skin = next(o for o in bpy.data.objects if o.name not in had and root.is_surface(o))
    yield from edit(skin)
    yield from look((450 * k, 0, 2 * k), 0.8, 0.01)
    p0 = P(skin)
    i = int(np.abs(p0 - np.array([300, 200, 5]) * k).sum(axis=1).argmin())
    yield from click(at(p0[i]))
    yield from drag(at(p0[i]), (0, 50), 'RIGHTMOUSE')
    p1 = P(skin)
    ok(abs((p1 - p0)[i][2] - 0.5 * k) < 1e-9 * k, "a CV of a built surface", (p1 - p0)[i] / k)
    yield from leave()
    root.set_controls(skin, False)                      # (a surface that is in Edit Mode itself follows when that is left; the same in the normal view, compared 2026-12-28)
    yield from edit(a)
    q0 = P(a)
    yield from click(at(q0[2]))
    yield from drag(at(q0[2]), (0, 40), 'RIGHTMOUSE')
    p2 = P(skin)
    ok(abs((P(a) - q0)[2][2] - 0.4 * k) < 1e-9 * k and np.abs(p2 - p1).max() > 0.3 * k, "the curve moved, the surface follows", np.abs(p2 - p1).max() / k)
    ok(np.abs(p2[i] - p1[i]).max() < 1e-6 * k, "and keeps the change made by hand", (p2 - p1)[i] / k)
    s = next(s for s in np_.picture(pane()).shapes if s.name == skin.name)
    ok(np.abs(np.array(s.S[6]) - p2).max() == 0, "the picture shows both")
    yield from leave()
    # --- a tool that waits for its picks
    pick()
    c1 = new(bpy.context, "c1", (1, one, [(0, 0, 8 * k), (900 * k, 0, 8.05 * k)], None))
    c2 = new(bpy.context, "c2", (1, one, [(0, 0, 9 * k), (900 * k, 0, 9.05 * k)], None))
    yield from look((450 * k, 0, 8 * k), 0.8, 0.01)
    with bpy.context.temp_override(**over()):
        bpy.ops.wm.tool_set_by_id(name="surfcore.pick_tool")
        bpy.ops.surfcore.skin('INVOKE_DEFAULT', True)
    yield 0.4
    from_tool = sys.modules[M + ".prompts"].waiting["tool"]
    had = set(bpy.data.objects.keys())
    for c in (c1, c2):
        q = P(c)
        yield from click(at((q[0] + q[1]) / 2))
        yield 0.3
    yield from key('RET')
    yield 0.4
    made = [o.name for o in bpy.data.objects if o.name not in had and root.is_surface(o)]
    ok(from_tool == "surfcore.skin" and len(made) == 1 and pane() is not None, "Skin waits and takes its curves from the stretched view", from_tool, made)
    if sys.modules[M + ".prompts"].waiting["tool"]:        # (it waits for the next curves, as Alias' tools)
        yield from key('ESC')
    # --- combs, a trimmed surface, the picture of a stretched trim
    pick()
    np_.end()
    kn3 = [0.0] * 4 + [1.0] * 4
    dome = root.create_cage("dome", (3, 3, kn3, kn3, 4, 4, [(i * 100 * k, j * 100 * k, (20 + 3 * (i % 3 > 0) + 2 * (j % 3 > 0)) * k) for i in range(4) for j in range(4)],
                                     None), [sc_.collection])
    t = [2 * math.pi * i / 90 for i in range(91)]
    dome["sc_trim"] = json.dumps({"loops": [[(0.5 + 0.3 * math.cos(x), 0.5 + 0.3 * math.sin(x)) for x in t]]})
    root.rebuild_display(dome)
    sc_.surfcore_combs, sc_.surfcore_comb_scale = True, 1000 * k * k if k == 1 else 1e-3
    yield from look((150 * k, 0, 23 * k), 0.3, 0.01)
    pic = np_.picture(pane())
    names = [e for s, e in pic.lines if s.name == "dome"]
    ok(len(names) == 1 and names[0][0] == "T" and (pic.own == [s.name for s, _e in pic.lines].index("dome")).any(), "a trim edge in the picture", names[0][:12])
    ok(len(pic.combs[0]) > 0, "combs in the picture", len(pic.combs[0]))
    yield from shot("trim_combs")
    sc_.surfcore_combs = False
    yield 0.2
    ok(len(np_.picture(pane()).combs[0]) == 0, "and off")
    dome.hide_set(True)
    yield 0.2
    ok(not any(s.name == "dome" for s, _e in np_.picture(pane()).lines), "a hidden surface goes out of the picture")
    np_.end()
    # --- a comb with Auto Scale fits the picture at once; its factor stays while a CV is dragged
    wave = new(bpy.context, "wave", (5, [0.0] * 6 + [0.5] + [1.0] * 6, [(1000 * i / 6 * k, 0, z * k) for i, z in enumerate((0, 3.0, 5.2, 5.1, 5.9, 3.0, 0))], None))
    pick(wave)
    bpy.ops.surfcore.curve_curvature('EXEC_DEFAULT', samples=60)
    comb = next(o for o in bpy.data.objects if "sc_locator" in o and "wave" in o.name)
    long = lambda: max(float(np.abs(b - a)[:, 1].max()) for a, b, c in np_.picture(pane()).loose if c[1] > 0.8 and len(a)) / st["r"].height
    yield from edit(wave)
    yield from look((500 * k, 0, 4 * k), 1000 / 1150, 1000 / 1150 / 50)
    f0, was = dict(np_.picture(pane()).factors), json.loads(comb["sc_locator"])["value"]["scale_mm2"]
    ok(list(f0) == ["CURVATURE"] and 0.15 < long() < 0.41, "Auto Scale at 1 : 50: the longest tooth about a quarter of the view's height", f0, long())
    yield from shot("comb_auto_1_50")
    p = at(P(wave)[3])
    yield from click(p)
    seen, z0 = [], P(wave)[3][2]
    yield from drag(p, (0, 5), 'RIGHTMOUSE', n=1, end=False)
    for j in range(2, 25):
        send('MOUSEMOVE', 'NOTHING', (p[0], p[1] + 5 * j))
        yield 0.05
        seen.append(dict(np_.picture(pane()).factors) == f0 and np_.picture(pane()).held)
    s = json.loads(comb["sc_locator"])["value"]["scale_mm2"]
    ok(all(seen) and P(wave)[3][2] - z0 > k and s != was, "it stays while a CV is dragged", seen.count(True), (P(wave)[3][2] - z0) / k, "mm; the comb's own scale", was, s)
    send('RIGHTMOUSE', 'RELEASE', (p[0], p[1] + 120))
    yield 0.4
    q = np_.picture(pane())
    ok(not q.held and 0.11 < long() < 0.51, "after the drag the comb still fits", q.factors, long())
    yield from leave()
    np_.end()
    bpy.data.objects.remove(comb)
    wave.hide_set(True)
    # --- Four Panes
    with bpy.context.temp_override(**over()):
        bpy.ops.screen.region_quadview()
    yield 0.6
    panes = [r for r in area.regions if r.type == 'WINDOW']
    ok(len(panes) == 4, "Four Panes")
    st["r"] = f = next(r for r in panes if r.data.view_perspective == 'ORTHO' and abs((r.data.view_rotation @ Vector((0, 0, 1))).y) > 0.99)
    top = next(r for r in panes if r.data.view_perspective == 'ORTHO' and abs((r.data.view_rotation @ Vector((0, 0, 1))).z) > 0.99)
    for r in (f, top):
        r.data.view_location, r.data.view_distance = (450 * k, 0, 0), 1500 * k
    yield 0.4
    yield from edit(a)
    with bpy.context.temp_override(**over()):
        bpy.ops.surfcore.set_nonproportional('INVOKE_DEFAULT')
    yield 0.2
    c = vm.location_3d_to_region_2d(f, f.data, Vector((450 * k, 0, 0)))
    yield from drag((c.x - 200, c.y - 10), (400, 20), n=8)
    ok(list(np_._panes) == [f.as_pointer()], "a box in the front pane: only that one")
    yield from shot("four_panes")
    q0 = P(a)
    st["r"] = top
    c = vm.location_3d_to_region_2d(top, top.data, Vector(q0[1]))
    yield from click((c.x, c.y))
    ok(np_.cv_states(a)[0].tolist() == [False, True, False, False], "a CV picked in the top pane as always", np_.cv_states(a)[0].tolist())
    yield from drag((c.x, c.y), (25, 0), n=5, end=False)
    x = P(a)
    s = next(s for s in np_.picture(np_._panes[f.as_pointer()]).shapes if s.name == "a")
    ok(np.abs(x - q0).max() > k and np.abs(s.cvs - x).max() < 1e-9 * k, "moved there: the stretched pane shows it at once", np.abs(x - q0).max() / k)
    send('LEFTMOUSE', 'RELEASE', (c.x + 25, c.y))
    yield 0.3
    st["r"] = f
    yield from key('ESC')
    ok(not np_._panes, "Esc over the pane ends it")
    print(f"{count[0]} ok, {count[1]} FAILED")
