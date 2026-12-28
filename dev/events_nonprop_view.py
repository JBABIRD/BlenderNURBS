# SPDX-License-Identifier: GPL-3.0-or-later
"""Set / Toggle Non Proportional View with simulated input: python dev/run_checks.py --events dev/events_nonprop_view.py (--mm: a millimetre
scene; SHOTS=folder keeps pictures)"""
import os

import bpy
import numpy as np


def steps():
    import sys
    from mathutils import Quaternion, Vector
    np_, nm, vm, edges, pk = (sys.modules[M + "." + n] for n in ("nonprop", "nonpropmath", "viewmath", "edges", "picking"))
    sc_, wm = bpy.context.scene, bpy.context.window_manager
    k = 0.001 / sc_.unit_settings.scale_length              # one millimetre
    prefs = bpy.context.preferences.addons[M].preferences
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv, space = area.spaces.active.region_3d, area.spaces.active
    space.clip_end = 1e5 * k * 100
    results = [0, 0]

    def ok(good, what, *more):
        results[not good] += 1
        print("ok  " if good else "FAIL", what, *more, flush=True)
    new = sys.modules[M + ".curveedit"].new_curve
    kn = [0.0] * 4 + [0.25, 0.5, 0.75] + [1.0] * 4
    wave = [0, 0, 0.05, -0.05, 0.05, 0, 0]
    pts = [(1000 * i / 6 * k, 0.0, w * k) for i, w in enumerate(wave)]
    cv = new(bpy.context, "wave", (3, kn, pts, None))
    follower = new(bpy.context, "other", (1, [0, 0, 1, 1], [(0, 300 * k, 40 * k), (1000 * k, 300 * k, 40 * k)], None))
    one = [0.0, 0.0, 1.0, 1.0]
    plate = root.create_cage("plate", (1, 1, one, one, 2, 2, [(x * k, y * k, 60 * k) for x in (0, 1000) for y in (0, 100)], None), [sc_.collection])
    root.rebuild_display(plate)

    def pick(*obs):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        for o in obs:
            o.select_set(True)
        if obs:
            bpy.context.view_layer.objects.active = obs[0]
        root.remember_selection(bpy.context.view_layer)
    pick(cv, follower)
    ov = dict(window=win, area=area, region=region)
    with bpy.context.temp_override(**ov):                   # a surface built from both curves: it follows the moved CV
        r = bpy.ops.surfcore.skin()
    skin = next((o for o in bpy.context.view_layer.objects if o.name not in ("wave", "other", "plate") and root.is_surface(o)), None)
    ok(r == {'FINISHED'} and skin is not None, "a skin of the two curves")
    skin_name = skin.name                                # (an undo in Blender 5.3 makes the objects anew)
    pick()
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((0.7071068, 0.7071068, 0.0, 0.0))        # front
    rv.view_location, rv.view_distance = (500 * k, 0, 0), 1500 * k
    if space.show_region_ui:
        space.show_region_ui = False
    yield 0.8

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def drag(a, b, button='LEFTMOUSE', n=8, end=True, **held):
        send('MOUSEMOVE', 'NOTHING', a, **held)
        yield 0.05
        send(button, 'PRESS', a, **held)
        yield 0.05
        for i in range(1, n + 1):
            send('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n), **held)
            yield 0.03
        if end:
            send(button, 'RELEASE', b, **held)
            yield 0.2

    def click(m, button='LEFTMOUSE', **held):
        send('MOUSEMOVE', 'NOTHING', m, **held)
        yield 0.05
        send(button, 'PRESS', m, **held)
        yield 0.05
        send(button, 'RELEASE', m, **held)
        yield 0.2

    def key(name, m=None, **held):
        m = m or (region.width / 2, region.height / 2)
        send(name, 'PRESS', m, **held)
        yield 0.05
        send(name, 'RELEASE', m, **held)
        yield 0.25

    def shot(name):
        if os.environ.get("SHOTS"):
            yield 0.2
            with bpy.context.temp_override(**ov):
                bpy.ops.screen.screenshot_area(filepath=os.path.join(os.environ["SHOTS"], name + ".png"))
            yield 0.2
    pane = lambda: np_._panes.get(region.as_pointer())
    at = lambda p: tuple(pane().map.pixels(p)[0])
    seen = lambda P: np.array([vm.location_3d_to_region_2d(region, rv, Vector(p)) for p in P])
    W, H = region.width, region.height

    def set_view(a, b, button='LEFTMOUSE'):
        with bpy.context.temp_override(**ov):
            bpy.ops.surfcore.set_nonproportional('INVOKE_DEFAULT')
        yield 0.2
        yield from drag(a, b, button)
    # Toggle before anything was stretched
    with bpy.context.temp_override(**ov):
        r = bpy.ops.surfcore.toggle_nonproportional('INVOKE_DEFAULT')
    ok(r == {'CANCELLED'} and pane() is None, "Toggle does nothing in a view that was never stretched")
    before = np_._place_of(rv)
    # --- the box
    e = seen(pts)
    a, b = (e[0][0] - 30, e[0][1] - 40), (e[-1][0] + 30, e[0][1] + 40)
    m0 = np_.plain_map(area, region)
    p0 = m0.pixels([pts[0], pts[-1]])
    ok(np.abs(p0 - e[[0, -1]]).max() < 0.02, "the plain map is Blender's view", np.abs(p0 - e[[0, -1]]).max(), "px")
    yield from set_view(a, b)
    fx, fy, fw, fh = sys.modules[M + ".histgraph"].free_part(area, region)
    ia, ib = (region.x + int(round(a[0])) - region.x, int(round(a[1]))), (int(round(b[0])), int(round(b[1])))
    want = (m0.sx * (ib[0] - ia[0]) / fw, m0.sy * (ib[1] - ia[1]) / fh)
    ok(pane() is not None and abs(pane().map.sx / want[0] - 1) < 1e-9 and abs(pane().map.sy / want[1] - 1) < 1e-9, "a box: the view shows exactly the box",
       pane() and (pane().map.sx / want[0], pane().map.sy / want[1]))
    ok(pane() is not None and np.abs(pane().map.pixels(m0.place(ia))[0] - (fx, fy)).max() < 1e-6, "its corner is the view's corner")
    ok(np_._place_of(rv) == before, "Blender's own view is as it was")
    # a further box with Shift+Alt+left round the wave: 0.2 mm high
    for _ in range(3):
        y = at((500 * k, 0, 0))[1]
        yield from drag((at(pts[0])[0] - 20, y - 14), (at(pts[-1])[0] + 20, y + 14), shift=True, alt=True)
    ok(len(pane().maps) == 4 and pane().map.ratio() > 1000, "further boxes with Shift+Alt+left", nm.ratio_text(pane().map.ratio()), len(pane().maps))
    yield from shot("wave")
    n = len(pane().maps)
    yield from click((W / 2, H / 2 + 50), shift=True, alt=True)
    ok(len(pane().maps) == n, "a click without a drag does nothing")
    m = pane().map
    yield from key('BACK_SPACE')
    ok(len(pane().maps) == n - 1 and pane().map is not m, "Backspace: the box before")
    # --- wheel, pan, zoom: the scaling stays
    r0, m = pane().map.ratio(), pane().map
    send('WHEELUPMOUSE', 'PRESS', (W / 2, H / 2))
    yield 0.2
    ok(abs(m.sx / pane().map.sx - 1.2) < 1e-9 and abs(pane().map.ratio() / r0 - 1) < 1e-9, "the wheel zooms both directions", m.sx / pane().map.sx)
    q = at(pts[2])
    yield from drag((W / 2, H / 2), (W / 2 + 60, H / 2 - 30), 'MIDDLEMOUSE', shift=True, alt=True)
    d = np.subtract(at(pts[2]), q)
    ok(np.abs(d - (60, -30)).max() < 0.01, "Shift+Alt+middle: the picture follows the mouse", d)
    m = pane().map
    yield from drag((W / 2, H / 2), (W / 2, H / 2 - 50), 'RIGHTMOUSE', shift=True, alt=True)
    ok(abs(pane().map.sx / m.sx - np.exp(0.25)) < 1e-6 and abs(pane().map.ratio() / r0 - 1) < 1e-9, "Shift+Alt+right zooms both directions", pane().map.sx / m.sx)
    # --- picking objects
    curve_at = lambda u, name="wave": tuple(root.sc.curve_eval(root.curves.curve_tuple(bpy.data.objects[name], world=True), u, 0)[0])
    with bpy.context.temp_override(**ov):
        bpy.ops.wm.tool_set_by_id(name="surfcore.pick_tool")
    sc_.surfcore_pick_mode = "OBJECT"
    yield from click(at(curve_at(0.4)))
    ok(cv.select_get(), "a click on the curve picks it", [o.name for o in bpy.context.selected_objects])
    yield from click((W - 60, H - 90))
    ok(not cv.select_get(), "a click beside it picks nothing", [o.name for o in bpy.context.selected_objects])
    x = at(curve_at(0.4))[0]
    yield from drag((x - 40, H * 0.1), (x + 40, H * 0.9))
    ok(cv.select_get(), "a box over it picks it", [o.name for o in bpy.context.selected_objects])
    # Look At keeps the ratio: the plate, 1000 mm wide and flat
    r0 = pane().map.ratio()
    pick(plate)
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.look_at()
    yield 0.2
    w = pane().map.pixels([(0, 0, 60 * k), (1000 * k, 0, 60 * k)])
    ok(abs((w[1][0] - w[0][0]) * 1.25 / fw - 1) < 1e-6 and abs(pane().map.ratio() / r0 - 1) < 1e-9 and abs(w[0][1] - (fy + fh / 2)) < 0.01,
       "Look At: the picked surface + 25 %, the ratio stays", (w[1][0] - w[0][0]) / fw)
    sc_.surfcore_pick_mode = "EDGE"
    yield from click((W / 2, w[0][1] + 2))
    e = edges.picked(sc_)
    ok(len(e) == 1 and e[0][0] in ("plate", skin_name), "Pick > Edge", e)
    edges.set_picked(sc_, [])
    sc_.surfcore_pick_mode = "OBJECT"
    # --- Toggle
    m = pane().map
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.toggle_nonproportional('INVOKE_DEFAULT')
    yield 0.4
    p = np_.plain_map(area, region)
    ok(pane() is None and abs(p.sx / max(m.sx, m.sy) - 1) < 1e-4, "Toggle: proportional with the smaller scale", p.sx / max(m.sx, m.sy))
    c = (W / 2, H / 2)
    ok(np.linalg.norm((p.pixels(m.place(c))[0] - c)) < 0.5, "the middle stays", p.pixels(m.place(c))[0] - c)
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.toggle_nonproportional('INVOKE_DEFAULT')
    yield 0.3
    ok(pane() is not None and (pane().map.sx, pane().map.sy) == (m.sx, m.sy), "Toggle again: the same two scales")
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.toggle_nonproportional('INVOKE_DEFAULT')
    yield 0.3
    rv.view_distance *= 0.5
    yield 0.3
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.toggle_nonproportional('INVOKE_DEFAULT')
    yield 0.3
    ok(abs(pane().map.ratio() / m.ratio() - 1) < 1e-9 and abs(pane().map.sx / m.sx - 0.5) < 1e-4, "the ratio is remembered through a zoom", pane().map.sx / m.sx)
    here = np_._place_of(rv)
    yield from key('ESC')
    ok(pane() is None and np_._place_of(rv) == here and not vm._maps, "Esc ends it, the view behind is unchanged")
    yield 0.2
    ok(not any(o.bl_idname == "SURFCORE_OT_nonprop_watch" for o in win.modal_operators), "its operator has ended")
    # --- CVs at 1 : 100
    rv.view_location, rv.view_distance = (500 * k, 0, 0), 1500 * k
    root.set_controls(cv, True)
    pick(cv)
    yield 0.3
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.pick_mode(mode="CV")
    yield 0.3
    ok(bpy.context.mode == 'EDIT_MESH', "Pick > CV", bpy.context.mode)
    c = seen([(500 * k, 0, 0)])[0]
    yield from set_view((c[0] - W * 0.4, c[1] - H * 0.0045 * 4), (c[0] + W * 0.4, c[1] + H * 0.0045 * 4), 'RIGHTMOUSE')
    m = pane().map
    pane().show(nm.Map(m.axes, (500 * k, 0, 0), m.sx, m.sx / 100, m.at))           # (exactly 1 : 100)
    area.tag_redraw()
    yield 0.2
    m = pane().map
    P = lambda name="wave": np.array(root.to_world(bpy.data.objects[name], root.cage_points(bpy.data.objects[name])))
    picked = lambda: [int(i) for i in np.nonzero(np_.cv_states(cv)[0])[0]]
    yield from click(at(P()[2]))
    ok(picked() == [2], "a click picks the CV", picked())
    yield from click(at(P()[4]), ctrl=True)
    ok(picked() == [2, 4], "Ctrl+click adds", picked())
    q = at(P()[5])
    yield from drag((q[0] - 30, q[1] - 30), (q[0] + 30, q[1] + 30))
    ok(picked() == [5], "a box picks what is in it", picked())
    yield from drag((q[0] - 400, 60), (q[0] + 30, H - 80), ctrl=True)
    ok(5 in picked() and len(picked()) > 1, "with Ctrl it adds", picked())
    yield from click(at(P()[2]))
    yield from shot("cvs")
    with bpy.context.temp_override(**ov):
        bpy.ops.wm.tool_set_by_id(name="surfcore.move_tool")
    yield 0.2
    S0 = P(skin_name)
    P0 = P()
    a, i = at(P0[2]), lambda q: (int(round(q[0])), int(round(q[1])))
    yield from drag(a, (a[0] + 37, a[1] + 64), 'LEFTMOUSE')
    P1 = P()
    d = np.subtract(i((a[0] + 37, a[1] + 64)), i(a))
    want = np.array([d[0] * m.sx, 0.0, d[1] * m.sy])
    ok(np.abs(P1[2] - P0[2] - want).max() < 1e-12 * k + 1e-9 * abs(want).max(), "Move left button: the CV stays under the mouse in both directions",
       (P1[2] - P0[2]) / k, want / k, "mm")
    ok(np.abs(np.delete(P1 - P0, 2, axis=0)).max() == 0, "the other CVs stay")
    yield 0.3
    S1 = P(skin_name)
    ok(np.abs(S1 - S0).max() > 0.9 * abs(want).max(), "what is built from the curve follows", np.abs(S1 - S0).max() / k)
    # a drag held: live
    b = at(P()[2])
    yield from drag(b, (b[0] + 50, b[1] + 30), 'MIDDLEMOUSE', end=False)
    live = P()
    ok(abs(live[2][0] - P1[2][0] - (i((b[0] + 50, 0))[0] - i(b)[0]) * m.sx) < 1e-9 * k and live[2][2] == P1[2][2], "middle button: horizontal only, live",
       (live[2] - P1[2]) / k)
    pic = np_.picture(pane())
    s = next(s for s in pic.shapes if s.name == "wave")
    ok(np.abs(s.cvs - live).max() < 1e-12, "the picture shows it while dragging", np.abs(s.cvs - live).max())
    yield from key('ESC', (b[0] + 50, b[1] + 30))
    ok(np.abs(P() - P1).max() == 0, "Esc puts it back exactly", np.abs(P() - P1).max())
    ok(pane() is not None, "and the view stays")
    send('MIDDLEMOUSE', 'RELEASE', b)
    yield 0.2
    b = at(P()[2])
    yield from drag(b, (b[0] + 50, b[1] - 40), 'RIGHTMOUSE')
    P2 = P()
    ok(abs(P2[2][2] - P1[2][2] - (i((0, b[1] - 40))[1] - i(b)[1]) * m.sy) < 1e-9 * k and P2[2][0] == P1[2][0], "right button: vertical only", (P2[2] - P1[2]) / k)
    # Mouse Sensitivity and Shift count here too (in both directions, each by its own scale)
    prefs = bpy.context.preferences.addons[M].preferences
    was, prefs.sens_move = prefs.sens_move, 10.0
    b = at(P2[2])
    yield from drag(b, (b[0] + 50, b[1] + 60), end=False)
    d = np.subtract(i((b[0] + 50, b[1] + 60)), i(b)) / 10
    got = P()[2] - P2[2]
    ok(np.abs(got - (d[0] * m.sx, 0, d[1] * m.sy)).max() < 1e-9 * k, "sensitivity 10: a tenth of the way, across and up", got / k)
    yield from key('ESC', (b[0] + 50, b[1] + 60))
    send('LEFTMOUSE', 'RELEASE', b)
    yield 0.2
    prefs.sens_move = 1.0
    yield from drag(b, (b[0] + 40, b[1] + 40), end=False)
    for j in range(1, 5):
        send('MOUSEMOVE', 'NOTHING', (b[0] + 40 + 10 * j, b[1] + 40 + 10 * j), shift=True)
        yield 0.05
    d = np.subtract(i((b[0] + 40, b[1] + 40)), i(b)) + 4.0
    got = P()[2] - P2[2]
    ok(np.abs(got - (d[0] * m.sx, 0, d[1] * m.sy)).max() < 1e-9 * k, "Shift during the drag: ten times finer from there on", got / k, d)
    yield from key('ESC', (b[0] + 80, b[1] + 80))
    send('LEFTMOUSE', 'RELEASE', b)
    yield 0.2
    prefs.sens_move = was
    ok(np.abs(P() - P2).max() == 0 and pane() is not None, "Esc puts it back, the view stays")
    # undo, one step each
    yield from key('Z', ctrl=True)
    yield 0.3
    ok(np.abs(P() - P1).max() == 0, "Ctrl+Z takes back one move, exactly", np.abs(P() - P1).max() / k)
    yield from key('Z', ctrl=True)
    yield 0.3
    ok(np.abs(P() - P0).max() == 0, "and the one before", np.abs(P() - P0).max() / k)
    yield from key('Z', ctrl=True, shift=True)
    yield 0.3
    ok(np.abs(P() - P1).max() == 0, "Ctrl+Shift+Z again", np.abs(P() - P1).max() / k)
    yield 0.2
    ok(np.abs(P(skin_name) - S1).max() < 1e-9 * k, "the follower too", np.abs(P(skin_name) - S1).max() / k)
    # snapping: Ctrl onto the end of the curve's own neighbour CV is excluded; the plate's corner is far: the grid with Alt
    sc_ = bpy.context.scene                             # (the scene, too)
    sc_.surfcore_curve.grid_spacing = 0.5 * k
    b = at(P()[2])
    send('MOUSEMOVE', 'NOTHING', b, alt=True)
    yield 0.05
    send('LEFTMOUSE', 'PRESS', b, alt=True)
    yield 0.05
    for j in range(1, 6):
        send('MOUSEMOVE', 'NOTHING', (b[0] + 10 * j, b[1] + 10 * j), alt=True)
        yield 0.05
    send('LEFTMOUSE', 'RELEASE', (b[0] + 50, b[1] + 50), alt=True)
    yield 0.3
    g = P()[2] / sc_.surfcore_curve.grid_spacing
    ok(np.abs(g[[0, 2]] - np.round(g[[0, 2]])).max() < 1e-9 and abs(P()[2][1] - P1[2][1]) < 1e-9 * k, "Alt: onto the grid", P()[2] / k)
    yield from key('Z', ctrl=True)
    # typed
    yield from key('ESC')
    ok(pane() is None and bpy.context.mode == 'EDIT_MESH', "Esc ends the view, the CVs stay shown")
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.pick_mode(mode="OBJECT")
    yield 0.3
    # --- perspective
    rv.view_perspective = 'PERSP'
    rv.view_rotation = Quaternion((0.8, 0.5, 0.2, 0.25)).normalized()
    cv = bpy.data.objects["wave"]
    pick(cv)
    yield 0.3
    e = seen([curve_at(0.0), curve_at(0.5), curve_at(1.0)])
    lo, hi = e.min(axis=0) - 20, e.max(axis=0) + 20
    yield from set_view(np.clip(lo, 5, (W - 5, H - 5)), np.clip(hi, 5, (W - 5, H - 5)))
    c = at(curve_at(0.5))
    ok(pane() is not None and 0 < c[0] < W and 0 < c[1] < H and rv.is_perspective, "from a perspective view: without its perspective, what was in the box is seen", c)
    yield from shot("persp")
    yield from key('ESC')
    rv.view_perspective = 'ORTHO'
    # --- Alias' drag, the option off
    prefs.nonp_scaling_box = False
    yield 0.3
    m0 = np_.plain_map(area, region)
    with bpy.context.temp_override(**ov):
        bpy.ops.surfcore.set_nonproportional('INVOKE_DEFAULT')
    yield 0.2
    yield from drag((300, 300), (400, 340), 'LEFTMOUSE', n=20)
    want = (1 + 2 * 5 / W) ** 20, (1 + 2 * 2 / H) ** 20
    got = m0.sx / pane().map.sx, m0.sy / pane().map.sy
    ok(np.abs(np.array(got) / want - 1).max() < 1e-4, "without the box: Alias' drag", got, want)
    m = pane().map
    yield from drag((400, 340), (300, 300), 'MIDDLEMOUSE', n=20)
    ok(pane().map.sy == m.sy and pane().map.sx > m.sx, "middle: horizontal only")
    yield from key('ESC')
    ok(pane() is not None and np_._setting[0] is None, "Esc ends the tool, the view stays")
    prefs.nonp_scaling_box = True
    yield from key('ESC')
    ok(pane() is None, "the next Esc the view")
    print(f"{results[0]} ok, {results[1]} FAILED")
