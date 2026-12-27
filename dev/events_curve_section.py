# SPDX-License-Identifier: GPL-3.0-or-later
"""Curve Section's green markers with the mouse (simulated input): a curve clicked near its start and cut at the middle parameter, the
marker dragged, a value typed, the option changed after that, Ctrl+Z step by step; two curves by distance, each with its own place:

    python dev/run_checks.py --events dev/events_curve_section.py   (SECTION_MM=1: in a millimetre scene; SHOT=folder keeps pictures)"""
import math
import os

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ce = (sys.modules[M + "." + n] for n in ("viewmath", "curveedit"))
    sc, win = root.sc, bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    if os.environ.get("SECTION_MM"):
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

    def start(tool="curve_section", *mode, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            getattr(bpy.ops.surfcore, tool)(*(mode or ('INVOKE_DEFAULT',)), **kw)

    def redo(**kw):
        op = bpy.context.window_manager.operators[-1]
        for a, b in kw.items():
            setattr(op, a, b)
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)

    def curve(name, pts):
        c = ce.new_curve(bpy.context, name, (3, [0.0] * 4 + [float(i) for i in range(1, len(pts) - 3)] + [len(pts) - 3.0] * 4, [tuple(q * k for q in p) for p in pts], None))
        c.name = name
        return np.array(pts, float)

    def drag(a, b):
        m, n = (np.array(vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)) for p in (a, b))
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', m)
        yield 0.05
        for f in np.linspace(0, 1, 8)[1:]:
            send('MOUSEMOVE', 'NOTHING', m + f * (n - m))
            yield 0.05
        send('LEFTMOUSE', 'RELEASE', n)
        yield 0.5

    def shot(name):
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot(filepath=os.path.join(os.environ["SHOT"], name))
    a0 = curve("a", [(0, 0, 0), (30, 40, 0), (60, -20, 0), (90, 30, 0), (120, 0, 0), (150, 10, 0)])
    b0 = curve("b", [(0, 60, 0), (40, 90, 0), (80, 30, 0), (120, 80, 0), (150, 60, 0)])
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((0.95, 0.2, 0.1, 0.2)).normalized(), Vector((75, 40, 0)) * k, 260 * k
    bpy.context.view_layer.update()
    clear()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="OBJECT")
        bpy.ops.ed.undo_push(message="test")
    yield 0.8
    A, B = ce.world(ob("a")), ce.world(ob("b"))
    on = lambda C, f: np.array(sc.curve_eval(C, ce._at(C, f), 0)[0]) / k
    last = lambda n: P(n)[-1]
    op = lambda: bpy.context.window_manager.operators[-1]
    dist = lambda n: ce._length(ce.world(ob(n))) / k
    # one curve, Parameter: picked first, then the tool
    yield from click(on(A, 0.06))
    start("curve_section", 'INVOKE_DEFAULT', True, criterion="PARAMETER")
    yield 0.8
    if np.abs(P("a") - a0).max() < 1e-6 if P("a").shape == a0.shape else False:
        yield from key('RET')
    yield 0.5
    ok(np.linalg.norm(last("a") - on(A, 0.5)) < 1e-4, "Parameter: cut in the middle, the part that was picked stays")
    shot("section_param.png")
    yield from drag(on(A, 0.5), on(A, 0.8))
    f = op().parameter
    ok(abs(f - 0.8) < 0.01 and np.linalg.norm(last("a") - on(A, f)) < 1e-4, "the marker dragged to 0.8: the cut lies there, the curve grew again, the option shows it", f"{f:.4f}")
    yield from click(on(A, f))
    for q in ('ZERO', 'PERIOD', 'THREE', 'RET'):
        yield from key(q)
    ok(np.linalg.norm(last("a") - on(A, 0.3)) < 1e-4 and abs(op().parameter - 0.3) < 1e-6, "clicked, 0.3 typed, Enter: there", f"{op().parameter:.4f}")
    redo(parameter=0.6)
    yield 0.6
    ok(np.linalg.norm(last("a") - on(A, op().parameter)) < 1e-4 and abs(op().parameter - 0.6) < 1e-6, "the option Parameter changed to 0.6 after that: cut there")
    yield from drag(on(A, 0.6), on(A, 0.45))
    f = op().parameter
    ok(np.linalg.norm(last("a") - on(A, f)) < 1e-4 and abs(f - 0.45) < 0.01, "   the marker can be dragged again", f"{f:.4f}")
    redo(mode="SEGMENT")
    yield 0.6
    rest = [o.name for o in bpy.data.objects if o.name.startswith("CrvSection") and not o.get("sc_display")]
    ok(len(rest) == 1 and np.linalg.norm(last("a") - on(A, f)) < 1e-4 and np.linalg.norm(P(rest[0])[0] - on(A, f)) < 1e-4, "   Segment: two pieces, cut at the dragged place")
    yield from drag(on(A, f), on(A, 0.2))
    g = op().parameter
    ok(np.linalg.norm(last("a") - on(A, g)) < 1e-4 and np.linalg.norm(P(rest[0])[0] - on(A, g)) < 1e-4 and abs(g - 0.2) < 0.01, "   dragged: both pieces follow")
    yield from key('Z', ctrl=True)
    ok(np.linalg.norm(last("a") - on(A, f)) < 1e-4 and np.linalg.norm(P(rest[0])[0] - on(A, f)) < 1e-4, "Ctrl+Z: the drag taken back")
    yield from drag(on(A, f), on(A, 0.7))
    g = ce._norm_param(A, sc.curve_closest(A, tuple(last("a") * k))[0])                   # (Blender drops the last operations at an undo)
    ok(np.linalg.norm(last("a") - on(A, g)) < 1e-4 and abs(g - 0.7) < 0.01, "   and the marker goes on from there", f"{g:.4f}")
    for _ in range(12):
        if P("a").shape == a0.shape and np.abs(P("a") - a0).max() < 1e-6:
            break
        yield from key('Z', ctrl=True)
    ok(P("a").shape == a0.shape and np.abs(P("a") - a0).max() < 1e-6 and not any(o.name.startswith("CrvSection") for o in bpy.data.objects), "Ctrl+Z to the start: the whole curve is back")
    yield from key('ESC')
    # two curves by distance, each its own place
    clear()
    yield from click(on(A, 0.06))
    yield from click(on(B, 0.06), ctrl=True)
    start("curve_section", 'INVOKE_DEFAULT', True, criterion="DISTANCE", distance=70 * k)
    yield 0.8
    if P("a").shape == a0.shape and np.abs(P("a") - a0).max() < 1e-6:
        yield from key('RET')
        yield 0.5
    ends = [ce.distance_at(C, C[1][-1]) / k for C in (ce.world(ob("a")), ce.world(ob("b")))]
    ok(np.abs(np.array(ends) - 70).max() < 1e-3, "Distance 70 mm on two curves", [round(x, 4) for x in ends])
    b1 = last("b")
    at = last("a")
    yield from click(at)
    shot("section_distance.png")
    for q in ('FIVE', 'ZERO', 'RET'):
        yield from key(q)
    ends = [ce.distance_at(C, C[1][-1]) / k for C in (ce.world(ob("a")), ce.world(ob("b")))]
    ok(abs(ends[0] - 50) < 1e-3 and np.abs(last("b") - b1).max() < 1e-6, "a marker clicked, 50 typed: that curve is cut at 50 mm, the other stays at 70", [round(x, 4) for x in ends])
    redo(mode="SEGMENT")
    yield 0.6
    ends = [ce.distance_at(C, C[1][-1]) / k for C in (ce.world(ob("a")), ce.world(ob("b")))]
    ok(np.abs(np.array(ends) - (50, 70)).max() < 1e-3, "   another option changed: both keep their own place", [round(x, 4) for x in ends])
    clear()
    yield 0.5
    from importlib import import_module
    ok(not import_module(M + ".meshman")._state["running"], "nothing picked: the markers go")
