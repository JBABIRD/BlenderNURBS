# SPDX-License-Identifier: GPL-3.0-or-later
"""Align with a curve to change, with the mouse (simulated input): the curve clicked near its end, then a surface edge (the Attach Point is
the edge's point nearest to that end, as in Alias), a trim edge, a surface (Vector) or another curve; options changed after that, Ctrl+Z, Query Edit; an edge left
picked from before does not count:

    python dev/run_checks.py --events dev/events_align_curve.py   (ALIGN_MM=1: in a millimetre scene; SHOT=folder keeps pictures)"""
import json
import math
import os

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, te, ed, ce, hist = (sys.modules[M + "." + n] for n in ("viewmath", "trimedge", "edges", "curveedit", "history"))
    sc, win = root.sc, bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    if os.environ.get("ALIGN_MM"):
        bpy.context.scene.unit_settings.scale_length = 0.001
        area.spaces.active.clip_start, area.spaces.active.clip_end = 1.0, 100000.0
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    ob = lambda n: bpy.data.objects[n]
    P = lambda n: np.array(ce.world(ob(n))[2]) / k

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def click(p, **mods):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.4

    def key(kind, **mods):
        send(kind, 'PRESS', (300, 300), **mods)
        yield 0.05
        send(kind, 'RELEASE', (300, 300), **mods)
        yield 0.4

    def clear():
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)

    def start(tool="align", *mode, **kw):
        if tool == "align":                             # (both picked by hand; Auto Detect: dev/events_align_auto.py)
            kw.setdefault("auto_detect", False)
        with bpy.context.temp_override(window=win, area=area, region=region):
            getattr(bpy.ops.surfcore, tool)(*(mode or ('INVOKE_DEFAULT',)), **kw)

    def redo(**kw):
        op = bpy.context.window_manager.operators[-1]
        for a, b in kw.items():
            setattr(op, a, b)
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)

    def curve(name, pts):
        c = ce.new_curve(bpy.context, name, (3, [0.0] * 4 + [1.0, 2.0] + [3.0] * 4, [tuple(q * k for q in p) for p in pts], None))
        c.name = name
        return np.array(pts, float)

    g = np.linspace(0, 1, 4)
    inv = np.linalg.inv(np.array([[math.comb(3, i) * t ** i * (1 - t) ** (3 - i) for i in range(4)] for t in g]))
    C = np.einsum("ia,jb,abd->ijd", inv, inv, np.array([[(200 * u, 200 * v, 40 * u * (1 - u) + 20 * v * v) for v in g] for u in g], float)) * k
    kn = [0.0] * 4 + [1.0] * 4
    s = root.create_cage("host", (3, 3, kn, kn, 4, 4, [tuple(map(float, q)) for q in C.reshape(-1, 3)], None), [bpy.context.scene.collection])
    t = np.linspace(0, 2 * math.pi, 120)[:-1]
    s["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 1], [0, 1]], [[0.3 + 0.13 * math.cos(x), 0.6 - 0.13 * math.sin(x)] for x in t]]})
    root.rebuild_display(s)
    a0 = curve("a", [(230, 60, 40), (245, 75, 50), (265, 90, 60), (290, 95, 60), (320, 100, 60), (350, 100, 60)])
    b0 = curve("b", [(130, 60, 60), (135, 80, 75), (160, 95, 90), (200, 160, 95), (250, 180, 95), (300, 185, 95)])
    curve("m", [(230, 200, 0), (260, 205, 0), (290, 220, 0), (320, 240, 0), (340, 260, 0), (350, 290, 0)])
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((0.85, 0.42, 0.12, 0.28)).normalized(), Vector((170, 120, 20)) * k, 620 * k
    bpy.context.view_layer.update()
    clear()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="OBJECT")
        bpy.ops.ed.undo_push(message="test")
    yield 0.8
    on = lambda n, x: tuple(np.array(sc.curve_eval(ce.world(ob(n)), x, 0)[0]) / k)
    edge = lambda v: tuple(np.array(sc.surface_eval(root.surface_tuple(ob("host"), world=True), [(1.0, v)])[0][0]) / k)
    ends = lambda n: json.loads(ob(n).get("sc_build", "{}"))

    # the curve near its start, then the edge at v = 0.7
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    start()
    yield 0.4
    yield from click(on("a", 0.15))
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    yield from click(edge(0.7))
    h = ends("a")
    near = np.array(sc.curve_closest(ed.edge_curve(root.surface_tuple(ob("host"), world=True), "U1"), tuple(a0[0] * k))[1]) / k
    off = float(np.linalg.norm(P("a")[0] - near))
    ok(h.get("edge") == "U1" and h["slave_end"] == "start" and off < 1e-4, "the curve, then an edge: it runs at once and meets the edge at the point nearest to its end", f"{off:.3f} mm")
    ok(np.abs(P("a")[1:] - a0[1:]).max() < 1e-4, "   G0 (default): only the first CV moved")
    redo(continuity="G1")
    yield 0.4
    T = np.array(sc.surface_derivs(root.surface_tuple(ob("host"), world=True), 1.0, h.get("attach", 1.0), 1)[0][1])
    L = P("a")[1] - P("a")[0]
    ang = lambda: math.degrees(math.asin(np.linalg.norm(np.cross(T, L)) / np.linalg.norm(T) / np.linalg.norm(L)))
    ok(ang() < 1e-3, "   option Continuity G1: along the edge", f"{ang():.1e} deg")
    redo(attach=0.25)
    yield 0.4
    ok(np.linalg.norm(P("a")[0] - np.array(edge(0.25))) < 1e-4, "   option Attach Point 0.25: there")
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot(filepath=os.path.join(os.environ["SHOT"], "align_edge.png"))
    # Query Edit, another option, undo of both
    clear()
    with bpy.context.temp_override(window=win, area=area, region=region):
        opened = hist.reopen(bpy.context, ob("a"))
    yield 0.4
    same = np.linalg.norm(P("a")[0] - np.array(edge(0.25)))
    redo(curve_type="VECTOR", vector="Z")
    yield 0.4
    ok(opened and same < 1e-4, "Query Edit opens it where it is")
    ok(ends("a").get("type") is None and np.linalg.norm(P("a")[0] - np.array(edge(0.25))) < 1e-4, "   Alignment Type Vector, the curve lies beside the surface: refused, it stays")
    redo(curve_type="UV", tangent_scale=2.0)
    yield 0.4
    own = np.linalg.norm(a0[1] - a0[0])
    ok(abs(np.linalg.norm(P("a")[1] - P("a")[0]) / own - 2) < 1e-4, "   Tangent Scale 2: twice the curve's own tangent")
    for _ in range(8):
        if np.abs(P("a") - a0).max() < 1e-6:
            break
        yield from key('Z', ctrl=True)
    ok(np.abs(P("a") - a0).max() < 1e-6 and not ends("a"), "Ctrl+Z: the curve is back as it was")

    # a trim edge
    clear()
    ed.set_picked(bpy.context.scene, [])
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    start()
    yield 0.4
    yield from click(on("b", 0.1))
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    hole = next(e for e, uv in te.stretches(ob("host")) if te.is_trim(e) and len(uv) > 20)
    at = np.array(te.points("host", hole, 101))[20] / k
    yield from click(at)
    # (the circle itself: the nearest point of the loop's straight pieces is one of their corners, up to 0.7 mm beside it)
    x = np.linspace(0, 2 * math.pi, 40001)
    L = np.array(sc.surface_eval(root.surface_tuple(ob("host"), world=True), [(0.3 + 0.13 * math.cos(q), 0.6 - 0.13 * math.sin(q)) for q in x])[0]) / k
    D = np.linalg.norm(L - b0[0], axis=1)
    off, own = np.linalg.norm(P("b")[0] - L[np.argmin(D)]), np.linalg.norm(P("b")[0] - L, axis=1).min()
    ok(te.is_trim(ends("b").get("edge", "U0")) and off < 0.05 and own < 0.02, "the curve, then the edge of a hole: met at the point nearest to its end",
       f"{off:.4f} mm from it, {own:.4f} mm off the circle, {np.linalg.norm(P('b')[0] - b0[0]) - D.min():.6f} mm further away than it")
    yield from key('Z', ctrl=True)

    # a surface: Vector, the view's direction; the curve looks the same in this view
    clear()
    ed.set_picked(bpy.context.scene, [])
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    start()                                                              # an edge used by the tool before is no input of the next one
    yield 0.4
    yield from click(on("a", 0.15))
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    yield from click(edge(0.7))
    left = ed.picked(bpy.context.scene)
    clear()
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    look = lambda n: np.array([vm.location_3d_to_region_2d(region, region.data, Vector(q) * k) for q in P(n)])
    b1, seen = P("b"), look("b")
    start()
    yield 0.4
    yield from click(on("b", 0.1))
    ok(not ends("b") and left == [("host", "U1")], "the edge of the Align before does not count: it waits for the master", left)
    yield from click(tuple(np.array(sc.surface_eval(root.surface_tuple(ob("host"), world=True), [(0.8, 0.2)])[0][0]) / k))
    h = ends("b")
    ok(h.get("type") == "VECTOR" and h["vector"] == "VIEW" and np.abs(P("b") - b1).max() > 1, "the curve, then the surface: aligned to its inside along the view", f"{np.abs(P('b') - b1).max():.2f} mm moved")
    redo(continuity="G2")
    yield 0.4
    ok(np.abs(look("b") - seen).max() < 0.01 and ob("b")["sc_report"].startswith("G2"), "   G2: it looks the same in this view", f"{np.abs(look('b') - seen).max():.1e} px", ob("b")["sc_report"])
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot(filepath=os.path.join(os.environ["SHOT"], "align_surface.png"))
    clear()
    with bpy.context.temp_override(window=win, area=area, region=region):
        r = hist.reopen(bpy.context, ob("b"))
    yield 0.4
    redo(continuity="G1")
    yield 0.4
    ok(r and np.abs(look("b") - seen).max() < 0.01 and ends("b")["level"] == "G1", "   Query Edit, then G1: still the same in this view", f"{np.abs(look('b') - seen).max():.1e} px")
    for _ in range(8):
        if np.abs(P("b") - b1).max() < 1e-6:
            break
        yield from key('Z', ctrl=True)
    ok(np.abs(P("b") - b1).max() < 1e-6, "Ctrl+Z: back")

    # another curve as before
    clear()
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    ed.set_picked(bpy.context.scene, [])
    start()
    yield 0.4
    near = np.array(sc.curve_closest(ce.world(ob("m")), tuple(P("b")[-1] * k))[1]) / k
    yield from click(on("b", 2.8))
    yield from click(on("m", 0.3))
    h = ends("b")
    ok(h.get("curves") == ["m"] and h["slave_end"] == "end" and np.linalg.norm(P("b")[-1] - near) < 1e-4, "the curve near its end, then another curve: at that one's point nearest to it", h.get("attach"))
    redo(attach=0.5)
    yield 0.4
    mid = np.array(on("m", 1.5))
    ok(np.linalg.norm(P("b")[-1] - mid) < 1e-4, "   Attach Point 0.5: in the middle of the master")
