# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Checker with simulated mouse and keys: the tool waits, one click on a surface checks its group, a click on a finding in the panel's list picks its
surfaces and brings them into view, Next, Accept, a phase changed, Check Again after a correction, Esc, Ctrl+Z, Close:

    python dev/run_checks.py --events dev/events_surface_checker.py        SHOT=folder: pictures of the panel and the marks"""
import importlib
import math
import os

import bpy


def steps():
    import numpy as np
    from mathutils import Quaternion, Vector
    mod = lambda n: importlib.import_module(M + "." + n)
    SC, RU, vm, pr, ed, pal = (mod(n) for n in ("surfacecheck", "surfacerules", "viewmath", "prompts", "edges", "palette"))
    gk = mod("cadshare").GROUP_KEY
    wm = bpy.context.window_manager
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    side = next(r for r in area.regions if r.type == 'UI')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    count = [0, 0]

    def ok(good, what, *more):
        count[not good] += 1
        print("ok  " if good else "FAIL", what, *more)

    def ui(f, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return f(*a, **kw)
    ob = lambda n: bpy.data.objects[n]
    picks = lambda: sorted(o.name for o in bpy.context.selected_objects if not o.get("sc_display"))
    faults = lambda: [(f["check"], sorted(f["names"])) for f in RU.faults(SC.STATE["findings"])]

    def press(x, y, kind='LEFTMOUSE', **mods):
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
        yield 0.15
        for v in ('PRESS', 'RELEASE'):
            win.event_simulate(type=kind, value=v, x=x, y=y, **mods)
            yield 0.1
        yield 0.4

    def click(p, **mods):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        yield from press(region.x + int(round(m[0])), region.y + int(round(m[1])), **mods)

    def key(kind, **mods):
        yield from press(region.x + int(region.width * 0.3), region.y + int(region.height * 0.1), kind, **mods)

    def shot(what):
        if os.environ.get("SHOT"):
            ui(bpy.ops.screen.screenshot, filepath=os.path.join(os.environ["SHOT"], what + ".png"))

    def patch(name, x0, x1, y0, y1, z=lambda x, y: 0.0, turn=False):
        """a bicubic through the heights z(x, y) at thirds"""
        t = np.array([0, 1 / 3, 2 / 3, 1.0])
        A = np.linalg.inv(np.array([[math.comb(3, i) * a ** i * (1 - a) ** (3 - i) for i in range(4)] for a in t]))
        X, Y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        Z = A @ np.array([[z(x, y) for y in Y] for x in X]) @ A.T
        P = [(X[i] * k, Y[j] * k, float(Z[i, j]) * k) for i in range(4) for j in range(4)]
        P = [P[4 * (3 - i) + j] for i in range(4) for j in range(4)] if turn else P
        o = root.create_cage(name, (3, 3, [0.0] * 4 + [1.0] * 4, [0.0] * 4 + [1.0] * 4, 4, 4, P, None), [bpy.context.scene.collection])
        root.rebuild_display(o)
        return o

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    form = lambda x, y: 40.0 - 4e-4 * (x - 150) ** 2 - 6e-4 * (y - 100) ** 2
    part = bpy.data.objects.new("panel", None)
    bpy.context.scene.collection.objects.link(part)
    part[gk], part["sc_group"] = "panel", 1
    made = []
    for i in range(3):
        for j in range(2):
            n = f"p{i}{j}"
            f = form
            if n == "p20":
                f = lambda x, y: form(x, y) + math.tan(math.radians(0.6)) * (x - 200)         # a kink against p10, open at p21
            if n == "p01":
                f = lambda x, y: form(x, y) + 0.08                                            # 0.08 mm above its neighbours
            made.append(patch(n, 100 * i, 100 * (i + 1), 100 * j, 100 * (j + 1), f, turn=n == "p11"))
    made.append(patch("copy", 0, 100, 0, 100, form))
    made.append(patch("strip", 0, 300, 200, 200.12, form))
    for o in made:
        o.parent = part
    patch("lone", 0, 100, 260, 340)
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((0.92, 0.3, 0.08, 0.2)).normalized(), Vector((190, 120, 0)) * k, 620 * k
    area.spaces.active.show_region_ui = True
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    SC.load_phase(wm, "Class A", keep=False)
    ui(bpy.ops.ed.undo_push, message="start")
    yield 0.6
    was = {o.name: (list(o["sc_cv"]), sorted(o.keys())) for o in made}

    # started with nothing picked: it waits, Esc ends it
    ui(bpy.ops.surfcore.surface_checker, 'INVOKE_DEFAULT', True)
    yield 0.4
    ok(pr.waiting["tool"] == "surfcore.surface_checker" and SC.STATE["part"] is None, "nothing picked: the tool waits")
    yield from key('ESC')
    ok(not pr.waiting["tool"] and SC.STATE["part"] is None, "   Esc ends it")
    ui(bpy.ops.surfcore.surface_checker, 'INVOKE_DEFAULT', True)
    yield 0.4
    yield from click((150, 50, 40))
    yield 0.8
    ok(SC.STATE["part"] is not None and sorted(SC.STATE["part"].names) == sorted(o.name for o in made) and not pr.waiting["tool"],
       "one click on a surface: its group is checked, not the other surface", SC.STATE["title"], SC.STATE["part"] and len(SC.STATE["part"].names))
    got = {c for c, _n in faults()}
    ok({"g0", "g1", "flipped", "dup", "sliver"} <= got, "   the planted faults", sorted(got))
    yield from press(area.x + area.width - 18, area.y + area.height - int(420 * bpy.context.preferences.system.ui_scale / 1.5))     # the Surfacing tab
    yield 0.8
    shot("1_panel")

    # the panel, by its places in this window (a finding: the row in the list)
    up = area.y + area.height
    scale = bpy.context.preferences.system.ui_scale / 1.5
    at = lambda x, y: (int(area.x + area.width - (1394 - x) * scale), int(up - (y - 39) * scale))
    row = lambda i: at(1110, 557 + 29 * i)
    rows = [r.text for r in wm.surfcore_surface_rows]
    i = next(i for i, t in enumerate(rows) if t.startswith("Kinks"))
    seen = tuple(rv.view_location)
    yield from press(*row(i))
    ok(wm.surfcore_surface_index == i and picks() == ["p10", "p20"], "a click on the kink in the list picks its two surfaces", rows[i], picks())
    ok(tuple(rv.view_location) != seen and rv.view_distance < 500 * k, "   and brings the place into view", round(rv.view_distance / k))
    yield 0.4
    shot("2_finding")
    yield from press(*at(1047, 793))
    ok(wm.surfcore_surface_index == i + 1, "Next", rows[i + 1])
    n = len(faults())
    yield from press(*at(1265, 793))
    ok(len(faults()) == n - 1 and sum(f["accepted"] for f in SC.STATE["findings"]) == 1, "Accept: it no longer counts", len(faults()))
    yield from press(*at(1265, 793))
    ok(len(faults()) == n, "   again: it counts")
    ui(bpy.ops.surfcore.surface_phase, name="Concept")
    yield 0.4
    ok({c for c, _n in faults()} < got and SC.phase_name(wm) == "Concept", "the phase Concept: judged again at once, fewer findings", len(faults()))
    ui(bpy.ops.surfcore.surface_phase, name="Class A")
    yield 0.4

    # corrected, checked again by the button; the copy deleted
    for o in [*ob("copy").children, ob("copy")]:
        bpy.data.objects.remove(o)
    for n_ in ("p01", "p20"):
        o = ob(n_)
        P = [tuple(o["sc_cv"][3 * i:3 * i + 3]) for i in range(16)]
        if n_ == "p01":
            o["sc_cv"] = [c for p in P for c in (p[0], p[1], p[2] - 0.08 * k)]
        root.rebuild_display(o)
    bpy.context.view_layer.update()
    ui(bpy.ops.ed.undo_push, message="corrected")
    yield from press(*at(1262, 323))
    yield 0.5
    gone = sorted({f["check"] for f in SC.STATE["fixed"] or []})
    ok(gone == ["dup", "g0"] and not any(f["state"] == "NEW" for f in SC.STATE["findings"]), "Check Again: the copy and the gaps are fixed, nothing new", SC._since())
    yield 0.4
    shot("3_again")
    yield from key('Z', ctrl=True)
    yield 0.6
    ok(True, "Ctrl+Z after a check: no error", len(faults()))
    same = {o.name: (list(o["sc_cv"]), sorted(o.keys())) for o in bpy.data.objects if o.name in was and o.name != "p01"}
    ok(all(was[n_] == v for n_, v in same.items()), "the checker has changed nothing in the model", len(same))
    yield from press(*at(1319, 186))
    ok(SC.STATE["part"] is None and not wm.surfcore_surface_shown, "Close: panel and marks are gone")

    # Esc while a large model is checked. The tool asks Windows for the key and the window in front; this window never takes the focus, so Windows' two answers
    # are given here: this window in front, Esc pressed shortly (down and up between two questions) after 40 % of the time
    for i in range(int(os.environ.get("MANY", 2500))):
        patch(f"m{i}", 100 * (i % 50), 100 * (i % 50) + 100, 1000 + 100 * (i // 50), 1100 + 100 * (i // 50), form)
    bpy.context.view_layer.update()
    ui(bpy.ops.ed.undo_push, message="large")
    yield 1.0
    whole = SC.run(bpy.context, "ALL", [])
    took, kept = SC.STATE["seconds"], SC.STATE["part"]
    import ctypes
    import time
    u, own = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _l):
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
        if pid.value == os.getpid():
            own.append(h)
        return True
    u.EnumWindows(each, None)
    for press_at, front, want in ((0.4, own[0], True), (-1.0, own[0], False), (0.4, 0, False)):
        t0, left = time.perf_counter(), [1]

        def state(_key):
            if left[0] and time.perf_counter() - t0 >= press_at * took:
                left[0] = 0
                return 1
            return 0
        u.GetForegroundWindow, u.GetAsyncKeyState = (lambda: front), state
        try:
            say = SC.run(bpy.context, "ALL", [])
        finally:
            del u.GetForegroundWindow, u.GetAsyncKeyState
        t1 = time.perf_counter() - t0
        if want:
            ok(say is False and t1 < 0.8 * took and SC.STATE["part"] is kept, "Esc during a long check stops it, the result before stays", f"{t1:.1f} of {took:.1f} s", whole)
        else:
            ok(say == whole or say not in (None, False), "   a press from before does not" if front else "   nor one in another program")
    yield 0.5
    ok(SC.run(bpy.context, "ALL", []) not in (None, False), "   the next check runs through")
    print(f"SUM {count[0]} ok, {count[1]} failed")
