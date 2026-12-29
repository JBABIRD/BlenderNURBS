# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit Curve's arrows by mouse (simulated input): the tool from its palette operator, an arrow dragged (the fit and its deviation while the button is held),
Esc during a drag, the options window after a drag, undo and redo, a click beside the arrows, another tool, Query Edit; one curve picked while the
tool waits. Then a click on the rest of the target (a second fit), a click on the other fit (it opens), undo of these, Reset; two curves
clicked while the tool waits, each one's arrows; a surface edge. The Four Panes are in dev/events_four_panes.py (PANES_ONLY=fitcurve):

    python dev/run_checks.py --events dev/events_fit_curve.py"""
import importlib
import json

import bpy
import numpy as np


def rest(t):
    """Waits; in several turns, so that the mouse events that queued up behind a slow fit (up to 2 s) have been taken before it goes on."""
    yield t
    for _ in range(4):
        yield 0.15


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
        yield from rest(0.3)

    def arrows():
        """Until the arrows are there (a timer starts them; a busy computer takes longer)."""
        yield from rest(0.4)
        for _i in range(20):
            if not mm._state["running"]:
                yield 0.2

    def key(kind, **kw):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (region.width / 2, region.height / 2), **kw)
            yield 0.1
        yield from rest(0.3)
    c = ce.new_curve(bpy.context, "target", (3, [0.0] * 4 + [1.0] + [2.0] * 4, [tuple(x * k for x in p) for p in
                                                                              ((0, 0, 0), (20, 60, 10), (60, 0, 30), (90, 80, 20), (120, 40, 0))], None))
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', (1, 0, 0, 0), tuple(x * k for x in (60, 40, 0)), 260 * k
    bpy.context.view_layer.update()
    yield from rest(0.4)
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
    yield from rest(0.3)
    ok(not fits(), "nothing picked: the tool waits")
    yield from click(px(at(0.3)))
    yield from arrows()
    ok(len(fits()) == 1 and mm._state["running"] and rng() == [0.0, 1.0], "the curve clicked: fitted, the arrows are there")
    first = shape()
    yield from press(grip(0), px(at(0.3)))
    yield from rest(0.6)
    m = mm._state["model"]
    ok(m.new is not None and abs(m.r[0] - 0.3) < 0.01 and np.array_equal(shape(), first), "button held: the new fit is shown, the curve waits", m.r, m.far and m.far[2] / k)
    shown = m.far[2] / k
    send('LEFTMOUSE', 'RELEASE', px(at(0.3)))
    yield from rest(0.5)
    l0 = locator()
    ok(abs(rng()[0] - 0.3) < 0.01 and ends() < 1e-6 and abs(l0[0] - shown) < 0.002 and l0[1:] == tuple(rng()), "let go: the fit starts there, the Deviation locator measures that part",
       rng(), l0, shown)
    ok(ops[-1].bl_idname == "SURFCORE_OT_curve_fit" and abs(ops[-1].start - rng()[0]) < 1e-6, "Start in the options is the dragged one")
    dragged, r1 = shape(), rng()
    yield from press(grip(1), px(at(0.6)))
    yield from key('ESC')
    send('LEFTMOUSE', 'RELEASE', px(at(0.6)))
    yield from rest(0.3)
    ok(mm._state["running"] and rng() == r1 and np.array_equal(shape(), dragged) and mm._state["model"].r == r1, "Esc during a drag: as before, the arrows stay", rng())
    for prop, value in (("spans", 2), ("degree", 5), ("end", 0.8)):
        setattr(ops[-1], prop, value)
        r = ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield from rest(0.6)
        s = json.loads(fits()[0]["sc_build"]) if len(fits()) == 1 else {}
        ok(len(fits()) == 1 and (prop == "end" or s.get(prop) == value) and abs(rng()[0] - r1[0]) < 1e-6 and ends() < 1e-6
           and mm._state["running"] and mm._state["model"].r == rng() and abs(rng()[1] - (0.8 if prop == "end" else 1.0)) < 1e-6,
           f"options window, {prop} {value}: rebuilt with the dragged Start, the arrows on it", r, s)
    before, r2 = shape(), rng()
    yield from press(grip(1), px(at(0.55)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.55)))
    yield from rest(0.5)
    after, r3 = shape(), rng()
    ok(abs(r3[1] - 0.55) < 0.01 and ends() < 1e-6, "the other arrow dragged", r3)
    ui(bpy.ops.ed.undo)
    yield from rest(0.5)
    ok(np.allclose(shape(), before, atol=1e-6) and np.allclose(rng(), r2) and (not mm._state["running"] or np.allclose(mm._state["model"].r, r2)) and np.allclose(locator()[1:], r2),
       "undo takes that drag back, the arrows and the locator with it", rng(), locator())
    ui(bpy.ops.ed.redo)
    yield from rest(0.5)
    ok(np.allclose(shape(), after, atol=1e-6) and np.allclose(rng(), r3) and np.allclose(locator()[1:], r3), "redo brings it again", rng(), locator())
    name = fits()[0].name
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    yield from rest(0.5)
    ok(not mm._state["running"], "Pick > Nothing: the arrows go")
    bpy.data.objects[name].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects[name]
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.surfcore.history_edit, 'INVOKE_DEFAULT', target=name)
    yield from rest(1.0)
    ok(mm._state["running"] and np.allclose(mm._state["model"].r, r3, atol=1e-6) and len(fits()) == 1, "Query Edit: opened, the arrows at the dragged ends", len(fits()), rng())
    yield from press(grip(1), px(at(0.9)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.9)))
    yield from rest(0.6)
    r4 = rng()
    ok(abs(r4[1] - 0.9) < 0.01 and ends() < 1e-6 and abs(ops[-1].end - r4[1]) < 1e-6 and np.allclose(locator()[1:], r4), "dragged again after Query Edit", r4, locator(), ops[-1].end)
    ops[-1].spans = 3
    ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
    yield from rest(0.6)
    ok(len(fits()) == 1 and np.allclose(rng(), r4, atol=1e-6) and json.loads(fits()[0]["sc_build"])["spans"] == 3 and ends() < 1e-6, "and an option changed after that", rng())
    yield from click((30, 30))
    ok(mm._state["running"], "a click beside: the arrows stay")
    yield from key('ESC')
    ok(not mm._state["running"], "Esc: done")

    # the rest of the target, the other fit, Reset
    def undo():
        ui(bpy.ops.ed.undo)
        yield from rest(0.6)

    def option(prop, value):
        setattr(ops[-1], prop, value)
        ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield from rest(0.5)
        yield from arrows()
    build = lambda o: json.loads(o["sc_build"])
    ranges = lambda: sorted(tuple(np.round(build(o)["range"], 4)) for o in fits())
    model = lambda: mm._state["model"]
    on = lambda: mm._state["name"] if mm._state["running"] else None
    grip2 = lambda i, j=None: px(np.mean((model().fits[j] if j is not None else model()).arrows(region, rv)[i], axis=0))
    one = fits()[0].name
    a, b = rng()
    bpy.data.objects[one].select_set(True)
    ui(bpy.ops.surfcore.history_edit, 'INVOKE_DEFAULT', target=one)
    yield from rest(1.0)
    yield from press(grip(1), px(at(0.6)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.6)))
    yield from rest(0.6)
    b = rng()[1]
    s1 = np.array(ce.world(bpy.data.objects[one])[2])
    yield from click(px(at(0.8)))
    yield from rest(0.8)
    new = [o.name for o in fits() if o.name != one]
    ok(len(new) == 1 and on() == new[0] and np.allclose(build(bpy.data.objects[new[0]])["range"], (b, 1.0), atol=1e-6) and np.array_equal(s1, np.array(ce.world(bpy.data.objects[one])[2])),
       "a click on the rest of the target: a second fit there, the arrows on it, the first one as it was", ranges(), on())
    ok(ops[-1].bl_idname == "SURFCORE_OT_curve_fit" and abs(ops[-1].start - b) < 1e-6 and ops[-1].spans == 3, "the options window is the new fit's", ops[-1].start, ops[-1].spans)
    yield from option("degree", 4)
    ok(len(fits()) == 2 and [build(bpy.data.objects[n])["degree"] for n in (one, new[0])] == [5, 4] and on() == new[0], "Degree 4: only the new fit",
       [build(o)["degree"] for o in fits()], on())
    yield from press(grip(0), px(at(0.8)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.8)))
    yield from rest(0.6)
    ok(abs(build(bpy.data.objects[new[0]])["range"][0] - 0.8) < 0.01 and rng()[1] == b and len([o for o in bpy.data.objects if "sc_locator" in o]) == 2,
       "its own arrow dragged: the first one stays; a locator for each", ranges())
    yield from click(px(at(0.68)))
    yield from rest(0.8)
    third = [o.name for o in fits() if o.name not in (one, *new)]
    ok(len(third) == 1 and on() == third[0], "a click between the two: a third one there", ranges(), on())
    yield from undo()
    ok(len(fits()) == 2 and on() == new[0], "undo: it is gone, the arrows are on the fit before it", ranges(), on())
    yield from click(px(at(0.45)))
    yield 1.2
    ok(on() == one and len(fits()) == 2 and [o.name for o in bpy.context.selected_objects if not o.get("sc_display")] == [one]
       and ops[-1].bl_idname == "SURFCORE_OT_curve_fit" and abs(ops[-1].end - b) < 1e-6 and ops[-1].degree == 5, "a click on the first fit: it opens with its arrows and options", on(), ops[-1].end)
    yield from option("spans", 1)
    ok([build(bpy.data.objects[n])["spans"] for n in (one, new[0])] == [1, 3] and len(fits()) == 2, "Spans 1: only that one", [build(o)["spans"] for o in fits()])
    n0 = {o.name for o in bpy.data.objects}
    ui(bpy.ops.surfcore.curve_fit_reset, 'INVOKE_DEFAULT', True)
    yield from rest(0.6)
    ok(not fits() and on() is None and not [o for o in bpy.data.objects if "sc_locator" in o] and [o.name for o in bpy.context.selected_objects if not o.get("sc_display")] == ["target"],
       "Reset: the target's fits and locators gone, the arrows too, the target is picked", [o.name for o in bpy.data.objects])
    yield from undo()
    ok({o.name for o in bpy.data.objects} == n0 and len(fits()) == 2, "undo brings them back", ranges())
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    yield from rest(0.4)
    for o in fits():
        bpy.data.objects.remove(o)
    for o in [o for o in bpy.data.objects if "sc_locator" in o or "sc_display" in o and o.parent is None]:
        bpy.data.objects.remove(o)
    # two curves and an edge
    c2 = ce.new_curve(bpy.context, "second", (3, [0.0] * 4 + [1.0] * 4, [tuple(x * k for x in p) for p in ((0, -30, 0), (30, -70, 0), (80, 0, 0), (120, -40, 0))], None))
    w2 = ce.world(c2)
    at2 = lambda f: np.array(root.sc.curve_eval(w2, f, 0)[0])
    flat = root.create_cage("sheet", (3, 1, [0.0] * 4 + [1.0] * 4, [0.0, 0.0, 1.0, 1.0], 4, 2,
                                      [tuple(x * k for x in p) for p in ((0, 90, 0), (0, 130, 0), (40, 110, 0), (40, 140, 0), (80, 80, 0), (80, 130, 0), (120, 100, 0), (120, 135, 0))], None),
                            [bpy.context.scene.collection])
    root.rebuild_display(flat)
    te = mod("trimedge")
    ui(bpy.ops.ed.undo_push, message="two")
    yield from rest(0.4)
    # with the arrows showing: another curve, a fitted one again, nothing, a surface edge (as Alias 2027.1)
    of = lambda: {(build(o)["surfaces"][0] if build(o).get("edge") else build(o)["curves"][0]): o.name for o in fits()}
    ui(bpy.ops.surfcore.curve_fit, 'INVOKE_DEFAULT', True, spans=2)
    yield from rest(0.3)
    yield from click(px(at(0.3)))
    yield from rest(0.6)
    yield from click(px(at2(0.5)))
    yield from rest(0.8)
    ok(set(of()) == {"target", "second"} and on() == of().get("second") and [build(o)["spans"] for o in fits()] == [2, 2] and ops[-1].bl_idname == "SURFCORE_OT_curve_fit",
       "arrows showing, a click on another curve: that one fitted too, with the same options, the arrows on it", of(), on())
    yield from click((30, 30))
    yield from rest(0.4)
    ok(len(fits()) == 2 and on() == of()["second"], "a click on nothing: the arrows stay", on())
    yield from click(px(at(0.6)))
    yield 1.2
    ok(len(fits()) == 2 and on() == of()["target"], "a click on the curve fitted before: its arrows again, no new fit", of(), on())
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    yield from click(px(te.points("sheet", "V0", 11)[4]))
    yield from rest(0.8)
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    ok(set(of()) == {"target", "second", "sheet"} and on() == of()["sheet"], "a click on a surface edge (pick mode Edge): fitted", of(), on())
    for _i in range(6):
        if fits():
            yield from undo()
    ok(not fits(), "undo of all of them", of())
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.ed.undo_push, message="two again")
    yield from rest(0.4)
    for n in ("target", "second"):
        bpy.data.objects[n].select_set(True)
    root.remember_selection(bpy.context.view_layer)
    mod("surftools").note_picked([bpy.data.objects["target"], bpy.data.objects["second"]])
    mod("edges").set_picked(bpy.context.scene, [("sheet", "V0")])
    ui(bpy.ops.ed.undo_push, message="three picked")
    ui(bpy.ops.surfcore.curve_fit, 'INVOKE_DEFAULT', True, spans=1)
    yield from rest(0.6)
    yield from arrows()
    names = [o.name for o in fits()]
    kinds = {("edge" if build(o).get("edge") else build(o)["curves"][0]): o.name for o in fits()}
    ok(set(kinds) == {"target", "second", "edge"} and len(names) == 3 and mm._state["running"] and len(model().fits) == 3 and all(tuple(build(o)["range"]) == (0.0, 1.0) for o in fits()),
       "two curves and a surface edge picked before the tool: a fit each, whole again, arrows on all", kinds, ranges())
    j = lambda what: next(i for i, f in enumerate(model().fits) if f.name == kinds[what])
    r = lambda what: tuple(build(bpy.data.objects[kinds[what]])["range"])
    yield from press(grip2(1, j("second")), px(at2(0.7)))
    yield 0.2
    send('LEFTMOUSE', 'RELEASE', px(at2(0.7)))
    yield from rest(0.6)
    yield from press(grip2(0, j("edge")), px(te.points("sheet", "V0", 11)[3]))
    send('LEFTMOUSE', 'RELEASE', px(te.points("sheet", "V0", 11)[3]))
    yield from rest(0.6)
    was = {q: r(q) for q in kinds}
    ok(was["target"] == (0.0, 1.0) and abs(was["second"][1] - 0.7) < 0.01 and was["second"][0] == 0.0 and abs(was["edge"][0] - 0.3) < 0.02, "the arrows of two of them dragged: each its own", was)
    yield from option("degree", 5)
    kinds = {("edge" if build(o).get("edge") else build(o)["curves"][0]): o.name for o in fits()}
    ok(len(fits()) == 3 and all(np.allclose(r(q), was[q], atol=1e-6) and build(bpy.data.objects[kinds[q]])["degree"] == 5 for q in was) and mm._state["running"],
       "Degree 5 in the options window: all three, with their own ranges", {q: r(q) for q in kinds})
    yield from option("end", 0.9)
    ok(np.allclose(r("edge"), (was["edge"][0], 0.9), atol=1e-6) and np.allclose(r("second"), was["second"], atol=1e-6) and r("target") == (0.0, 1.0),
       "End in the options window: the one dragged last", {q: r(q) for q in kinds})
    yield from press(grip2(0, j("target")), px(at(0.4)))
    send('LEFTMOUSE', 'RELEASE', px(at(0.4)))
    yield from rest(0.6)
    now = r("target")
    ok(abs(now[0] - 0.4) < 0.01 and np.allclose(r("edge"), (was["edge"][0], 0.9), atol=1e-6), "an arrow of the third dragged after that", {q: r(q) for q in kinds})
    yield from undo()
    ok(r("target") == (0.0, 1.0) and np.allclose(r("second"), was["second"]) and len(model().fits) == 3 and np.allclose(model().fits[j("target")].r, (0.0, 1.0)),
       "undo: that drag back, the arrows show it", {q: r(q) for q in kinds})
    ui(bpy.ops.ed.redo)
    yield from rest(0.6)
    ok(r("target") == now and np.allclose(model().fits[j("target")].r, now), "redo", {q: r(q) for q in kinds})
    yield from undo()
    yield from undo()
    ok(not fits() and not mm._state["running"], "undo: before the tool (an option changed runs it again, with the dragged arrows)", ranges())
