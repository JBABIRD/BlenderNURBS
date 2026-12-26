# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit Curve's arrows by mouse (simulated input): the tool from its palette operator, an arrow dragged (the fit and its deviation while the button is held),
Esc during a drag, the options window after a drag, undo and redo, a click beside the arrows, another tool, Query Edit; one curve picked while the
tool waits. The Four Panes are in dev/events_four_panes.py (PANES_ONLY=fitcurve):

    python dev/run_checks.py --events dev/events_fit_curve.py"""
import importlib
import json

import bpy
import numpy as np


def steps():
    mod = lambda n: importlib.import_module(M + "." + n)
    mm, ce, vm = (mod(n) for n in ("meshman", "curveedit", "viewmath"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: np.array(vm.location_3d_to_region_2d(region, region.data, tuple(map(float, p))))
    ops = bpy.context.window_manager.operators

    def send(kind, value, m, **kw):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **kw)

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def press(a, b):
        """The button pressed at a, held at b."""
        send('MOUSEMOVE', 'NOTHING', a)
        yield 0.06
        send('LEFTMOUSE', 'PRESS', a)
        yield 0.06
        for f in (0.3, 0.6, 1.0):
            send('MOUSEMOVE', 'NOTHING', a + f * (b - a))
            yield 0.1

    def click(m):
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.06
        send('LEFTMOUSE', 'PRESS', m)
        yield 0.06
        send('LEFTMOUSE', 'RELEASE', m)
        yield 0.3

    def key(kind, **kw):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (region.width / 2, region.height / 2), **kw)
            yield 0.1
        yield 0.3
    c = ce.new_curve(bpy.context, "target", (3, [0.0] * 4 + [1.0] + [2.0] * 4, [tuple(x * k for x in p) for p in
                                                                              ((0, 0, 0), (20, 60, 10), (60, 0, 30), (90, 80, 20), (120, 40, 0))], None))
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', (1, 0, 0, 0), tuple(x * k for x in (60, 40, 0)), 260 * k
    bpy.context.view_layer.update()
    yield 0.4
    w = ce.world(c)
    at = lambda f: np.array(root.sc.curve_eval(w, 2.0 * f, 0)[0])
    fits = lambda: [o for o in bpy.data.objects if "sc_build" in o]
    rng = lambda: json.loads(fits()[0]["sc_build"])["range"]
    shape = lambda: np.array(ce.world(fits()[0])[2]) / k
    grip = lambda i: px(np.mean(mm._state["model"].arrows(region, rv)[i], axis=0))

    def ends():
        s = shape()
        return max(np.linalg.norm(s[i] - at(f) / k) for i, f in zip((0, -1), rng()))

    def locator():
        """The Deviation locator's value and its range."""
        d = [json.loads(o["sc_locator"]) for o in bpy.data.objects if "sc_locator" in o]
        return (round(d[0]["value"]["max"], 4), d[0]["live"]["t0"], d[0]["live"]["t1"]) if len(d) == 1 else d
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.ed.undo_push, message="before")
    ui(bpy.ops.surfcore.curve_fit, 'INVOKE_DEFAULT', True)
    yield 0.3
    ok(not fits(), "nothing picked: the tool waits")
    yield from click(px(at(0.3)))
    if not fits():
        yield from key('RET')
    yield 0.4
    ok(len(fits()) == 1 and mm._state["running"] and rng() == [0.0, 1.0], "the curve clicked: fitted, the arrows are there")
    first = shape()
    yield from press(grip(0), px(at(0.3)))
    yield 0.6
    m = mm._state["model"]
    ok(m.new is not None and abs(m.r[0] - 0.3) < 0.01 and np.array_equal(shape(), first), "button held: the new fit is shown, the curve waits", m.r, m.far and m.far[2] / k)
    shown = m.far[2] / k
    send('LEFTMOUSE', 'RELEASE', px(at(0.3)))
    yield 0.5
    l0 = locator()
    ok(abs(rng()[0] - 0.3) < 0.01 and ends() < 1e-6 and abs(l0[0] - shown) < 0.002 and l0[1:] == tuple(rng()), "let go: the fit starts there, the Deviation locator measures that part",
       rng(), l0, shown)
    ok(ops[-1].bl_idname == "SURFCORE_OT_curve_fit" and abs(ops[-1].start - rng()[0]) < 1e-6, "Start in the options is the dragged one")
    dragged, r1 = shape(), rng()
    yield from press(grip(1), px(at(0.6)))
    yield from key('ESC')
    send('LEFTMOUSE', 'RELEASE', px(at(0.6)))
    yield 0.3
    ok(mm._state["running"] and rng() == r1 and np.array_equal(shape(), dragged) and mm._state["model"].r == r1, "Esc during a drag: as before, the arrows stay", rng())
    for prop, value in (("spans", 2), ("degree", 5), ("end", 0.8)):
        setattr(ops[-1], prop, value)
        r = ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.6
        s = json.loads(fits()[0]["sc_build"]) if len(fits()) == 1 else {}
        ok(len(fits()) == 1 and (prop == "end" or s.get(prop) == value) and abs(rng()[0] - r1[0]) < 1e-6 and ends() < 1e-6
           and mm._state["running"] and mm._state["model"].r == rng() and abs(rng()[1] - (0.8 if prop == "end" else 1.0)) < 1e-6,
           f"options window, {prop} {value}: rebuilt with the dragged Start, the arrows on it", r, s)
    before, r2 = shape(), rng()
    yield from press(grip(1), px(at(0.55)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.55)))
    yield 0.5
    after, r3 = shape(), rng()
    ok(abs(r3[1] - 0.55) < 0.01 and ends() < 1e-6, "the other arrow dragged", r3)
    ui(bpy.ops.ed.undo)
    yield 0.5
    ok(np.allclose(shape(), before, atol=1e-6) and np.allclose(rng(), r2) and (not mm._state["running"] or np.allclose(mm._state["model"].r, r2)) and np.allclose(locator()[1:], r2),
       "undo takes that drag back, the arrows and the locator with it", rng(), locator())
    ui(bpy.ops.ed.redo)
    yield 0.5
    ok(np.allclose(shape(), after, atol=1e-6) and np.allclose(rng(), r3) and np.allclose(locator()[1:], r3), "redo brings it again", rng(), locator())
    name = fits()[0].name
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    yield 0.5
    ok(not mm._state["running"], "Pick > Nothing: the arrows go")
    bpy.data.objects[name].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects[name]
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.surfcore.history_edit, 'INVOKE_DEFAULT', target=name)
    yield 1.0
    ok(mm._state["running"] and np.allclose(mm._state["model"].r, r3, atol=1e-6) and len(fits()) == 1, "Query Edit: opened, the arrows at the dragged ends", len(fits()), rng())
    yield from press(grip(1), px(at(0.9)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.9)))
    yield 0.6
    r4 = rng()
    ok(abs(r4[1] - 0.9) < 0.01 and ends() < 1e-6 and abs(ops[-1].end - r4[1]) < 1e-6 and np.allclose(locator()[1:], r4), "dragged again after Query Edit", r4, locator(), ops[-1].end)
    ops[-1].spans = 3
    ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield 0.6
    ok(len(fits()) == 1 and np.allclose(rng(), r4, atol=1e-6) and json.loads(fits()[0]["sc_build"])["spans"] == 3 and ends() < 1e-6, "and an option changed after that", rng())
    yield from click((30, 30))
    yield from key('ESC')
    ok(not mm._state["running"], "a click beside and Esc: done")
