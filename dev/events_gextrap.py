# SPDX-License-Identifier: GPL-3.0-or-later
"""GExtrap with simulated input: hovering, clicks and drags on edges and curve ends, typed amounts, the buttons, the question about open joints, Esc, undo and changed options:
python dev/run_checks.py --events dev/events_gextrap.py (SHOT=folder keeps pictures)"""
import json
import math
import os

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ms, se, ce = (sys.modules[M + "." + n] for n in ("viewmath", "meshselect", "surfedit", "curveedit"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.85, 0.42, 0.12, 0.28)).normalized(), (0.1, 0.06, 0.0), 0.55
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    if k > 0.5:                                              # (--mm)
        rv.view_location, rv.view_distance = (100.0, 60.0, 0.0), 550.0
        area.spaces.active.clip_start, area.spaces.active.clip_end = 1.0, 100000.0

    def f(a, b):
        return (100 * a + 8 * b * b, 120 * b - 6 * a * b, 25 * a * (1 - a) + 10 * math.sin(2.2 * b + 0.5) * (1 + 0.4 * a))
    g = [i / 5 for i in range(6)]
    B = np.array([[math.comb(5, j) * t ** j * (1 - t) ** (5 - j) for j in range(6)] for t in g])
    Y = np.array([[f(a, b) for b in g] for a in g]) * k
    X = np.einsum('ia,jb,abc->ijc', np.linalg.inv(B), np.linalg.inv(B), Y)
    kn = [0.0] * 6 + [1.0] * 6
    S = (5, 5, kn, kn, 6, 6, [tuple(map(float, q)) for q in X.reshape(-1, 3)], None)
    a, r = sc.surface_split(S, "V", 0.35)
    b, c = sc.surface_split(r, "V", 0.5)
    parts = {"left": a, "mid": se.reverse_v(b), "right": se.swap_uv(c)}
    edge = {"left": "U1", "mid": "U1", "right": "V1"}
    for n, q in parts.items():
        root.rebuild_display(root.create_cage(n, q, [bpy.context.scene.collection]))
    ce.new_curve(bpy.context, "wire", (3, [0.0] * 4 + [1.0] * 4, [((x) * k, y * k, z * k) for x, y, z in ((0, -50, 0), (30, -60, 20), (70, -40, 0), (100, -50, 10))], None))
    yield 0.8
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: vm.location_3d_to_region_2d(region, rv, Vector(p))
    now = lambda n: root.surface_tuple(bpy.data.objects[n], world=True)
    cvs = lambda n: np.array(now(n)[6]) / k
    home = {n: cvs(n) for n in parts}
    wire = lambda: ce.world(bpy.data.objects["wire"])
    wlen = lambda C: float(np.linalg.norm(np.diff(np.array([sc.curve_eval(C, float(t), 0)[0] for t in np.linspace(C[1][C[0]], C[1][-C[0] - 1], 3001)]), axis=0), axis=1).sum()) / k
    w0 = wlen(wire())

    def at(n, e, across, along, T=None):
        """A point of a surface: how far across the edge (1 = on it), how far along it."""
        T = T or now(n)
        (u0, u1), (v0, v1) = se.domain(T)
        x = across if e[1] == "1" else 1 - across
        q = (u0 + (u1 - u0) * x, v0 + (v1 - v0) * along) if e[0] == "U" else (u0 + (u1 - u0) * along, v0 + (v1 - v0) * x)
        return Vector(sc.surface_eval(T, [tuple(map(float, q))])[0][0])

    def length(n, e, along, T=None):
        P = np.array([at(n, e, x, along, T) for x in np.linspace(0, 1, 401)])
        return float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) / k
    gain = lambda n, e, along: length(n, e, along) - length(n, e, along, parts[n])

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def spot(p):
        return px(p) if len(p) == 3 else Vector(p)

    def click(p, **mods):
        m = spot(p)
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.25

    def drag(p, q, release=True, **mods):
        p, q = spot(p), spot(q)
        send('MOUSEMOVE', 'NOTHING', p)
        yield 0.05
        send('LEFTMOUSE', 'PRESS', p)
        yield 0.05
        for i in range(1, 9):
            send('MOUSEMOVE', 'NOTHING', p.lerp(q, i / 8), **mods)
            yield 0.06
        if release:
            send('LEFTMOUSE', 'RELEASE', q, **mods)
            yield 0.3

    def key(kind, text=None, **mods):
        send(kind, 'PRESS', (300, 300), **mods, **({"unicode": text} if text else {}))
        yield 0.05
        send(kind, 'RELEASE', (300, 300), **mods)
        yield 0.15
    NAMES = dict(zip("0123456789.-", ('ZERO', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX', 'SEVEN', 'EIGHT', 'NINE', 'PERIOD', 'MINUS')))

    def typing(text):
        for ch in text:
            if ch == "%":
                yield from key('FIVE', "%", shift=True)
            else:
                yield from key(NAMES[ch], ch)

    def button(name):
        op = ms.STEP["op"]
        for n, x, y, w, h in ms._layout_buttons(bpy.context, region, area, op.buttons()[0]):
            if n == name or name == "Other End" and n.startswith(name):
                yield from click((x + w / 2, y + h / 2))
                return
        print("FAIL no button", name, op.buttons()[0])

    def start(**kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_push(message="test")
            print("start", bpy.ops.surfcore.gextrap('INVOKE_DEFAULT', **kw))
        yield 0.3

    def shot(name):
        if os.environ.get("SHOT"):
            yield 0.3
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot_area(filepath=os.path.join(os.environ["SHOT"], name))
            yield 0.2
    step = lambda: ms.STEP["op"]
    still = lambda: max(float(np.abs(cvs(n) - home[n]).max()) if cvs(n).shape == home[n].shape else 1e9 for n in parts)

    # the pointer over the edge says what a click there would do
    yield from start()
    for n, along, want in (("mid", 0.5, "EVEN"), ("mid", 0.12, "UNEVEN"), ("right", 0.9, "UNEVEN")):
        send('MOUSEMOVE', 'NOTHING', px(at(n, edge[n], 0.995, along)))
        yield 0.2
        over = step().over
        ok(len(over) == 1 and over[0]["o"] == n and over[0]["e"] == edge[n] and step().zone(bpy.context, over)[0] == want, f"over {n} at {along}: {want}", over)
        lit = step().buttons()[1] & {"Even", "Uneven"}
        ok(lit == {want.capitalize()}, "the lit button says so too", lit)
    yield from shot("hover_uneven.png")
    # one edge in its middle: evenly, the edge follows the mouse, back is shorter, Esc puts it back
    p = at("right", edge["right"], 1.0, 0.5)
    out = (p - at("right", edge["right"], 0.98, 0.5)).normalized()
    yield from drag(p, p + out * 25 * k, release=False)
    d = [gain("right", "V1", t) for t in (0, 0.5, 1)]
    ok(abs(step().amount / k - d[1]) < 1e-2 and 18 < d[1] < 32 and max(d) - min(d) < 0.5 and step().spread == "EVEN", "dragged in the middle: even", [round(x, 3) for x in d], step().amount / k)
    e = (px(at("right", "V1", 1.0, 0.5)) - px(p + out * 25 * k)).length
    ok(e < 6, "the edge is under the mouse", e)
    yield from shot("even_drag.png")
    yield from key('ESC')
    ok(step() is not None and still() < 1e-9, "Esc in the drag: back, the tool goes on", still())
    send('LEFTMOUSE', 'RELEASE', px(p))
    yield 0.1
    yield from drag(p, p - out * 15 * k)
    d = gain("right", "V1", 0.5)
    ok(-22 < d < -9, "dragged back: shorter", d)
    yield from key('BACK_SPACE')
    ok(still() < 1e-9 and step().value() == 0, "Backspace: amount 0")
    # near its end: unevenly
    p = at("right", "V1", 1.0, 0.9)
    out = (p - at("right", "V1", 0.98, 0.9)).normalized()
    yield from drag(p, p + out * 25 * k)
    d = [gain("right", "V1", t) for t in (0, 0.5, 1)]
    ok(step().spread == "UNEVEN" and abs(d[0]) < 1e-3 and abs(d[1] / d[2] - 0.5) < 0.05 and abs(step().amount / k - d[2]) < 1e-2, "dragged near an end: that end most, the other stays", [round(x, 4) for x in d])
    yield from shot("uneven_drag.png")
    yield from button("Uneven")
    d = [gain("right", "V1", t) for t in (0, 0.5, 1)]
    ok(abs(d[2]) < 1e-3 and d[0] > 15, "Uneven again: the other end", [round(x, 4) for x in d])
    yield from button("Even")
    d = [gain("right", "V1", t) for t in (0, 0.5, 1)]
    ok(max(d) - min(d) < 0.5, "Even", [round(x, 4) for x in d])
    # Shift+click takes it out, two more edges, then typed: the run goes as one
    yield from click(at("right", "V1", 1.0, 0.5), shift=True)
    ok(step().list == [] and still() < 1e-9, "Shift+click un-picks, the surface is back", step().list)
    yield from key('BACK_SPACE')
    for n in ("left", "right", "mid"):
        yield from click(at(n, edge[n], 1.0, 0.5))
    ok([q["o"] for q in step().list] == ["left", "right", "mid"] and step().spread == "EVEN", "three edges clicked", step().list)
    yield from typing("20")
    d = [gain(n, edge[n], 0.5) for n in parts]
    ok(all(abs(x - 20) < 0.5 for x in d), "20 typed: shown at once", d)
    ok(step().asked == "" and len(step().made["joints"]) == 2, "good joints: no question", step().asked)
    yield from click(at("right", "V1", 1.0, 0.9))
    d = [gain("left", "U1", 0), gain("left", "U1", 1), gain("mid", "U1", 1), gain("mid", "U1", 0), gain("right", "V1", 0), gain("right", "V1", 1)]
    ok(abs(d[0]) < 1e-3 and abs(d[5] - 20) < 1e-3 and abs(d[1] - d[2]) < 1e-3 and abs(d[3] - d[4]) < 1e-3 and d[0] < d[1] < d[3] < d[5], "a click near the run's free end: "
       "uneven over all three, joints together", [round(x, 4) for x in d])
    yield from shot("run_uneven.png")
    yield from key('RET')
    ok(step() is None and not ms.STEP["handles"] and abs(gain("right", "V1", 1) - 20) < 1e-3, "Enter: done")
    last = bpy.context.window_manager.operators[-1]
    ok(last.bl_idname == "SURFCORE_OT_gextrap" and len(json.loads(last.picks)) == 3, "the options window has it", last.bl_idname, last.said)
    last.amount = -10 * k
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    yield 0.4
    ok(abs(gain("right", "V1", 1) + 10) < 1e-3 and abs(gain("left", "U1", 0)) < 1e-3, "-10 in the options window: from the old shape", gain("right", "V1", 1))
    yield from key('Z', ctrl=True)
    yield 0.3
    ok(still() < 1e-9, "one Ctrl+Z: back", still())
    # a predefined amount, a percentage of the curve, Next, a corner
    yield from start(amount=12 * k)
    ok(step().amount > 0 and step().typed == "", "started with 12 mm")
    yield from click(at("left", "U1", 1.0, 0.5))
    ok(abs(gain("left", "U1", 0.5) - 12) < 1e-3, "a click takes the predefined amount", gain("left", "U1", 0.5))
    yield from button("Next")
    ok(step() is not None and step().list == [] and abs(gain("left", "U1", 0.5) - 12) < 1e-3, "Next: kept, the tool goes on", step() and step().list)
    end = Vector(wire()[2][-1])
    yield from click(end)
    ok(len(step().list) == 1 and step().list[0]["o"] == "wire" and step().list[0]["e"] == "1", "the curve's end clicked", step().list)
    yield from typing("-5%")
    ok(abs(wlen(wire()) / w0 - 0.95) < 1e-5 and step().measure == "PERCENT", "-5% of the whole curve", wlen(wire()) / w0)
    yield from button("Both")
    ok(abs(wlen(wire()) / w0 - 0.9) < 1e-5, "Both: at both ends", wlen(wire()) / w0)
    yield from button("Percent")
    ok(step().measure == "LENGTH" and abs(step().amount / k + 0.05 * w0) < 1e-3 and abs(wlen(wire()) / w0 - 0.9) < 1e-5, "Percent off: the same in mm", step().amount / k)
    yield from button("Both")
    yield from key('ESC')
    ok(step() is None and abs(wlen(wire()) - w0) < 1e-6 and abs(gain("left", "U1", 0.5) - 12) < 1e-3, "Esc: the curve is back, what Next kept stays")
    yield from key('Z', ctrl=True)
    yield 0.3
    ok(still() < 1e-9, "Ctrl+Z takes back what Next kept", still())
    yield from start()
    yield from click(at("left", "U1", 1.0, 0.004))
    ok(sorted(q["e"] for q in step().list) == ["U1", "V0"] and step().spread == "EVEN", "a free corner: both edges", step().list)
    yield from typing("8")
    d = gain("left", "U1", 0.5), gain("left", "V0", 0.5)
    ok(all(7.5 < x < 8.6 for x in d), "8 mm each", d)
    yield from shot("corner.png")
    # another tool ends it and puts back what was shown
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.two_planes('INVOKE_DEFAULT')
    yield 0.3
    ok(still() < 1e-9 and type(step()).__name__ == "SURFCORE_OT_two_planes", "another tool: taken back", still(), type(step()).__name__)
    yield from key('ESC')
    # Chain, too short, Duplicate, an empty click, percentages by dragging
    yield from start(measure='LENGTH')
    yield from button("Chain")
    yield from click(at("left", "U1", 1.0, 0.5))
    ok(sorted(q["o"] for q in step().list) == ["left", "mid", "right"], "Chain: the connected edges too", step().list)
    yield from button("Chain")
    yield from click((region.width * 0.12, region.height * 0.2))
    ok(len(step().list) == 3 and step().note != "", "a click on nothing keeps the picks", step().note)
    yield from typing("-300")
    ok(step().note != "" and abs(gain("mid", "U1", 0.5) + 30) < 0.5, "nothing would be left: said, the last good shape stays", step().note)
    yield from key('ESC')
    ok(step() is not None and step().typed == "", "Esc: the typed text")
    yield from key('BACK_SPACE')
    ok(still() < 1e-9, "Backspace: 0")
    yield from button("Duplicate")
    yield from typing("6")
    names = {o.name for o in bpy.data.objects}
    yield from button("Done")
    new = [o for o in bpy.data.objects if o.name not in names and root.is_surface(o)]
    ok(step() is None and len(new) == 3 and still() < 1e-9, "Duplicate, Done: three longer copies, the originals stay", len(new), still())
    for o in new:
        o.hide_set(True)
        for ch in o.children:
            ch.hide_set(True)
    yield 0.2
    yield from start(duplicate=False)
    yield from button("Percent")
    p = at("right", "V1", 1.0, 0.5)
    out = (p - at("right", "V1", 0.98, 0.5)).normalized()
    yield from drag(p, p + out * 21 * k, ctrl=True)
    pc = step().percent
    ok(step().measure == "PERCENT" and pc == round(pc) and pc > 5 and abs(length("right", "V1", 0.5) / length("right", "V1", 0.5, parts["right"]) - 1 - pc / 100) < 1e-5,
       "dragged in percent, Ctrl: whole ones", pc)
    # a second pull on the other spot starts from the first one
    p = at("right", "V1", 1.0, 0.9)
    out = (p - at("right", "V1", 0.98, 0.9)).normalized()
    one = length("right", "V1", 0.0), length("right", "V1", 1.0)
    yield from drag(p, p + out * 15 * k)
    two = length("right", "V1", 0.0), length("right", "V1", 1.0)
    ok(abs(two[0] - one[0]) < 1e-3 and two[1] - one[1] > 8 and step().spread == "UNEVEN", "then pulled near its end: on top of the first pull", one, two)
    yield from key('ESC')
    ok(abs(length("right", "V1", 1.0) - one[1]) < 1e-6 and step() is None, "Esc: the second pull is back, the first was kept")
    ok(not ms.STEP["handles"], "all ended")

    # Other End from the view: 0 at the start of each run, typed in per cent
    for n in ("left", "mid", "right"):
        se.replace_surface(bpy.data.objects[n], parts[n])
    yield 0.2
    yield from start()
    yield from click(at("right", "V1", 1.0, 0.9))
    yield from typing("20")
    ok(step().other == 0 and abs(gain("right", "V1", 0)) < 1e-3, "Other End starts at 0")
    yield from button("Other End")
    yield from typing("40")
    d = gain("right", "V1", 0), gain("right", "V1", 1)
    ok(step().other == 40 and abs(d[0] - 8) < 1e-2 and abs(d[1] - 20) < 1e-2 and abs(step().amount / k - 20) < 1e-6, "Other End 40 %: 8 mm there, 20 at the pulled end", d)
    yield from shot("other_end.png")
    yield from key('RET')
    ok(step() is not None and step().entry is None, "Enter ends that entry, not the tool")
    yield from button("Other End")
    yield from typing("9")
    yield from key('ESC')
    ok(step() is not None and step().other == 40 and abs(gain("right", "V1", 0) - 8) < 1e-2, "Esc there: as it was", step() and step().other)
    yield from key('RET')
    last = bpy.context.window_manager.operators[-1]
    ok(step() is None and last.other == 40 and abs(gain("right", "V1", 0) - 8) < 1e-2, "Enter: done with it", last.other)
    yield from start()
    ok(step().other == 0, "the next run: 0 again", step().other)
    yield from key('ESC')
    yield from key('Z', ctrl=True)
    yield 0.3

    # panels that only nearly meet: the question
    for o in [o for o in bpy.data.objects if o.name in (*parts, "wire")]:
        for x in (o, *o.children):
            x.hide_set(True)

    def body(x, y):
        return x + 1.5 * math.sin(y / 100), y, 15 * math.exp(-((x - 60) / 105) ** 2) + 6 * math.cos(y / 82) + 0.0001 * x * y

    def panel(y0, y1, du, dv, su, sv, m=31):
        P = [body(10 + (90 + 10 * math.cos(y / 75)) * i / (m - 1), y) for i in range(m) for y in [y0 + (y1 - y0) * j / (m - 1) for j in range(m)]]
        return sc.surface_fit_grid([tuple(q * k for q in p) for p in P], m, m, du, dv, su, sv)
    parts = {"p0": panel(-20, 40, 3, 3, 2, 1), "p1": panel(40, 105, 5, 5, 1, 1), "p2": panel(105, 165, 3, 3, 3, 2)}
    edge = dict.fromkeys(parts, "U1")
    for n, q in parts.items():
        root.rebuild_display(root.create_cage(n, q, [bpy.context.scene.collection]))
    home = {n: cvs(n) for n in parts}
    yield 0.4

    def gaps():
        """Of both joints, from the core's points (mm)."""
        out = []
        for n, m in (("p0", "p1"), ("p1", "p2")):
            P, Q = (np.array([at(x, "U1", t, v) for t in np.linspace(0, 1, 1201)]) for x, v in ((n, 1), (m, 0)))
            for A, B in ((P[::40], Q), (Q[::40], P)):
                a, ab = B[:-1], np.diff(B, axis=0)
                for q in A:
                    t = np.clip(((q - a) * ab).sum(1) / (ab * ab).sum(1), 0, 1)
                    out.append(np.linalg.norm(a + ab * t[:, None] - q, axis=1).min())
        return max(out) / k
    first = gaps()

    def answer(which):
        _box, two = step().question(bpy.context, region)
        n, x, y, w, h = two[which]
        yield from click((x + w / 2, y + h / 2))

    def pick_all():
        for n in ("p0", "p2", "p1"):
            yield from click(at(n, "U1", 1.0, 0.5))
    yield from start()
    ok(step().asked == "" and not step().connect, "a new run: not connected, nothing asked")
    for n in ("p0", "p2"):
        yield from click(at(n, "U1", 1.0, 0.5))
    p = at("p1", "U1", 1.0, 0.5)
    out = (p - at("p1", "U1", 0.98, 0.5)).normalized()
    yield from drag(p, p + out * 40 * k, release=False)
    ok(step().asked == "" and step().value() > 0, "during the drag nothing is asked", step().asked)
    send('LEFTMOUSE', 'RELEASE', px(p + out * 40 * k))
    yield 0.4
    g = gaps()
    ok("Connect them?" in step().asked and f"to {g:.3f} mm" in step().asked and g > first + 0.01, "released: asked, with the numbers", step().asked, first, g)
    yield from shot("question.png")
    (x, y, w, h), _two = step().question(bpy.context, region)
    send('MOUSEMOVE', 'NOTHING', (x + w / 2, y + h - 5))
    yield 0.2
    ok(not step().over, "on the box no edge is under the mouse")
    amount = step().amount
    yield from click((x + 5, y + h - 5))
    ok(len(step().list) == 3 and step().asked != "" and step().hold is None, "a click beside its buttons does nothing")
    yield from button("Done")
    ok(step() is not None and step().pending == "Done" and step().asked != "", "Done with the question open: asked first")
    yield from shot("question_done.png")
    yield from key('ESC')
    ok(step() is not None and step().pending == "" and step().asked != "", "Esc: not done, still open")
    yield from key('RET')
    ok(step() is not None and step().pending == "Done", "Enter: asked first")
    yield from answer(0)
    g = gaps()
    last = bpy.context.window_manager.operators[-1]
    ok(step() is None and g < 1e-3 and last.connect and abs(last.amount - amount) < 1e-9 * k, "Connect: closed, and done", g, last.said)
    yield from shot("connected.png")
    last.connect = False
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    yield 0.4
    g = gaps()
    last = bpy.context.window_manager.operators[-1]
    ok(g > first + 0.01 and f"to {g:.3f} mm" in last.grew, "Connect Joints off in the options window: open, and the warning", g, last.grew)
    last.connect = True
    last.amount = 15 * k
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    yield 0.4
    ok(gaps() < 1e-3 and abs(gain("p1", "U1", 0.5) - 15) < 0.6 and bpy.context.window_manager.operators[-1].grew == "", "on again with 15 mm: closed", gaps(), gain("p1", "U1", 0.5))
    yield from key('Z', ctrl=True)
    yield 0.3
    ok(still() < 1e-9, "one Ctrl+Z: back", still())
    # leave, another amount, the mind changed twice, Esc
    yield from start()
    ok(not step().connect and not step().answered, "the next run asks anew")
    yield from pick_all()
    yield from typing("30")
    ok(step().asked != "", "typed: asked", step().asked)
    yield from answer(1)
    g = gaps()
    ok(step().asked == "" and g > first + 0.01 and not step().connect, "Leave: open, the tool goes on", g)
    yield from key('BACK_SPACE')
    yield from typing("40")
    ok(step().asked == "" and gaps() > g, "another amount: not asked again", gaps())
    yield from button("Connect Joints")
    ok(gaps() < 1e-3 and "Connect Joints" in step().buttons()[1], "the button Connect Joints: closed after all", gaps())
    yield from key('BACK_SPACE')
    yield from typing("-20")
    ok(gaps() < 1e-3 and -21 < gain("p1", "U1", 0.5) < -19, "-20: closed too", gaps())
    yield from button("Connect Joints")
    ok(gaps() > 1e-3 and step().asked == "", "again: left", gaps())
    yield from key('ESC')
    ok(step() is None and still() < 1e-9, "Esc: all back, degrees too", still())
    # Next with the question open, answered by key; then an uneven pull in the same run
    yield from start()
    yield from pick_all()
    yield from typing("25")
    yield from button("Next")
    ok(step().pending == "Next" and len(step().list) == 3, "Next with the question open: asked first")
    yield from key('C', "c")
    ok(step() is not None and step().list == [] and gaps() < 1e-3 and step().connect, "C: connected and kept, the tool goes on", gaps())
    one = length("p2", "U1", 1.0)
    yield from pick_all()
    yield from click(at("p2", "U1", 1.0, 0.9))
    yield from typing("10")
    ok(step().asked == "" and gaps() < 1e-3 and abs(length("p2", "U1", 1.0) - one - 10) < 0.05 and step().spread == "UNEVEN", "then unevenly: connected without asking", gaps(), length("p2", "U1", 1.0) - one)
    yield from key('RET')
    ok(step() is None and gaps() < 1e-3, "Enter: done at once")
    for _ in range(2):
        yield from key('Z', ctrl=True)
        yield 0.3
    ok(still() < 1e-9, "two Ctrl+Z: back", still())
    # a second pull while the question is open
    yield from start()
    yield from pick_all()
    yield from typing("25")
    p = at("p2", "U1", 1.0, 0.9)
    out = (p - at("p2", "U1", 0.98, 0.9)).normalized()
    yield from drag(p, p + out * 10 * k)
    ok(step().pending == "Next" and step().hold is None and abs(step().amount / k - 25) < 1e-4, "another pull with the question open: asked first", step().pending, step().amount / k)
    yield from key('L', "l")
    ok(step().list == [] and gaps() > 1e-3 and step().asked == "", "L: left and kept", gaps())
    yield from key('ESC')
    ok(not ms.STEP["handles"], "all ended again")
