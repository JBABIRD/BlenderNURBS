# SPDX-License-Identifier: GPL-3.0-or-later
"""2 Planes, Adjust and GExtrap in a window on what their own event checks leave out: Four Panes and a second 3D view, orthographic views,
templates and Reference layers, a trimmed surface behind another, what is built from a dragged curve after Esc, objects deleted while the
tool runs, Ctrl+Z and Ctrl+Shift+Z afterwards, hundreds of surfaces:

    python dev/run_checks.py --events dev/events_stress_refmove_gextrap.py   (SHOT=folder keeps pictures)"""
import math
import os
import time

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ms, se, ce, pk, rm = (sys.modules[M + "." + n] for n in ("viewmath", "meshselect", "surfedit", "curveedit", "picking", "refmove"))
    sc = root.sc
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    step = lambda: ms.STEP["op"]
    ob = lambda n: bpy.data.objects[n]
    cvs = lambda n: np.array(root.surface_tuple(ob(n), world=True)[6]) * 1000
    one, cub = [0.0, 0.0, 1.0, 1.0], [0.0] * 4 + [1.0] * 4

    def sheet(name, P, d=1):
        K = one if d == 1 else cub
        o = root.create_cage(name, (d, d, K, K, d + 1, d + 1, P, None), [bpy.context.scene.collection])
        root.rebuild_display(o)
        return o

    def panes(a=None):
        return [r for r in (a or area).regions if r.type == 'WINDOW']

    def send(r, kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=r.x + int(round(m[0])), y=r.y + int(round(m[1])), **mods)

    def spot(r, p):
        return vm.location_3d_to_region_2d(r, r.data, Vector(p)) if len(p) == 3 else Vector(p)

    def click(r, p, **mods):
        m = spot(r, p)
        send(r, 'MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.08
        send(r, 'LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send(r, 'LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.25

    def drag(r, p, q, release=True):
        p, q = spot(r, p), spot(r, q)
        send(r, 'MOUSEMOVE', 'NOTHING', p)
        yield 0.08
        send(r, 'LEFTMOUSE', 'PRESS', p)
        yield 0.05
        for i in range(1, 7):
            send(r, 'MOUSEMOVE', 'NOTHING', p.lerp(q, i / 6))
            yield 0.06
        if release:
            send(r, 'LEFTMOUSE', 'RELEASE', q)
            yield 0.3

    def key(r, kind, text=None, **mods):
        send(r, kind, 'PRESS', (200, 200), **mods, **({"unicode": text} if text else {}))
        yield 0.05
        send(r, kind, 'RELEASE', (200, 200), **mods)
        yield 0.2

    def start(tool, obs=(), a=None):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[0] if obs else None
        root.remember_selection(bpy.context.view_layer)
        with bpy.context.temp_override(window=win, area=a or area, region=panes(a)[0]):
            bpy.ops.ed.undo_push(message="test")
            getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT')
        yield 0.3

    def shot(name):
        if os.environ.get("SHOT"):
            yield 0.4
            with bpy.context.temp_override(window=win, area=area, region=panes()[0]):
                bpy.ops.screen.screenshot_area(filepath=os.path.join(os.environ["SHOT"], name))
            yield 0.2

    def button(r, name):
        op = step()
        n, x, y, w, h = next(b for b in ms._layout_buttons(bpy.context, r, op.area, op.buttons()[0]) if b[0].startswith(name))
        yield from click(r, (x + w / 2, y + h / 2))

    # Four Panes: each pane has its own view
    sheet("part", [(x, y, 0.0) for x in (0, 0.1) for y in (0, 0.06)])
    sheet("wall", [(0.16, y, z) for y in (-0.05, 0.12) for z in (-0.02, 0.12)])
    yield 0.5
    with bpy.context.temp_override(window=win, area=area, region=panes()[0]):
        bpy.ops.screen.region_quadview()
    yield 0.5
    for r in panes():
        r.data.view_location, r.data.view_distance = (0.08, 0.03, 0.03), 0.3
    top = next(r for r in panes() if r.data.view_perspective == 'ORTHO' and abs(r.data.view_rotation.w) > 0.99)
    user = next(r for r in panes() if r.data.view_perspective == 'PERSP')
    side = next(r for r in panes() if r not in (top, user) and abs((r.data.view_rotation @ Vector((0, 0, 1))).x) < 0.1)        # (looks along y)
    yield 0.5
    home = cvs("part")
    for what, r in (("top", top), ("perspective", user), ("top again", top)):
        yield from start("gextrap")
        send(r, 'MOUSEMOVE', 'NOTHING', spot(r, (0.1, 0.03, 0)))
        yield 0.3
        over = step().over or []
        ok([(p["o"], p["e"]) for p in over] == [("part", "U1")] and abs(over[0]["t"] - 0.5) < 0.03, f"GExtrap in Four Panes, {what}: the edge under the mouse", over)
        yield from drag(r, (0.1, 0.03, 0), (0.12, 0.03, 0))
        d = cvs("part")[2:, 0] - home[2:, 0]
        ok(np.abs(d - 20).max() < (0.6 if r is top else 2.0), "   the edge follows the mouse: 20 mm", d.tolist())
        yield from shot(f"panes_{what.replace(' ', '_')}.png")
        yield from key(r, 'ESC')
        ok(step() is None and np.abs(cvs("part") - home).max() == 0, "   Esc: back", np.abs(cvs("part") - home).max())
    yield from start("two_planes", [ob("part")])
    yield from click(top, (0.03, 0.02, 0))
    yield from click(side, (0.16, -0.05, 0.06), ctrl=True)              # (the wall is seen on edge there: snapped)
    note = step().note, len(step().pts)
    yield from key(top, 'BACK_SPACE')
    yield from click(user, (0.16, 0.0, 0.08))
    P = cvs("part")
    ok(step().stage == "ready" and np.abs(P[:, 0] - 160).max() < 0.01, "2 Planes with a click in each of three panes: the part lies in the wall", step().stage, note, P[:, 0].tolist())
    yield from shot("panes_planes.png")
    yield from button(side, "Done")
    ok(step() is None and np.abs(cvs("part")[:, 0] - 160).max() < 0.01, "   Done clicked in another pane", step())
    yield from key(top, 'Z', ctrl=True)
    ok(np.abs(cvs("part") - home).max() < 1e-4, "   Ctrl+Z: back", np.abs(cvs("part") - home).max())
    yield from key(top, 'Z', ctrl=True, shift=True)
    ok(np.abs(cvs("part")[:, 0] - 160).max() < 0.01, "   Ctrl+Shift+Z: again in the wall", cvs("part")[:, 0].tolist())
    yield from key(top, 'Z', ctrl=True)
    with bpy.context.temp_override(window=win, area=area, region=panes()[0]):
        bpy.ops.screen.region_quadview()
    yield 0.4

    # two 3D views side by side: a point on the part in one, its target in the other
    with bpy.context.temp_override(window=win, area=area, region=panes()[0]):
        bpy.ops.screen.area_split(direction='VERTICAL', factor=0.5)
    yield 0.5
    both = [a for a in win.screen.areas if a.type == 'VIEW_3D']
    other = next(a for a in both if a != area)
    for a, q in ((area, Quaternion((1, 0, 0, 0))), (other, Quaternion((0.8, 0.4, 0.2, 0.4)).normalized())):
        rv = panes(a)[0].data
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO' if a == area else 'PERSP', q, (0.08, 0.03, 0.03), 0.45
    yield 0.4
    A, B = panes(area)[0], panes(other)[0]
    yield from start("adjust", [ob("part")])
    yield from click(A, (0.1, 0.0, 0), ctrl=True)
    yield from click(B, (0.16, -0.05, -0.02), ctrl=True)
    yield from click(A, tuple(cvs("part")[0] / 1000), ctrl=True)
    yield from click(B, (0.16, -0.05, 0.12), ctrl=True)
    left = step().left(bpy.context)
    P = cvs("part")
    ok(np.abs(P[2] - (160, -50, -20)).max() < 25 and len(left) == 2 and np.abs(P[0, :2] - P[2, :2]).max() < 0.01 and np.linalg.norm(P[0] - P[2]) - 100 < 0.01,
       "Adjust with points clicked in two views: the edge stands on the wall's edge", P[[0, 2]].tolist(), left)
    yield from key(B, 'RET')
    ok(step() is None, "   Enter in the other view: done")
    yield from key(A, 'Z', ctrl=True)
    ok(np.abs(cvs("part") - home).max() < 1e-4, "   Ctrl+Z: back", np.abs(cvs("part") - home).max())
    with bpy.context.temp_override(window=win, area=other, region=B):
        bpy.ops.screen.area_close()
    yield 0.5
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    r = panes()[0]
    r.data.view_perspective, r.data.view_rotation, r.data.view_location, r.data.view_distance = 'ORTHO', (1, 0, 0, 0), (0.08, 0.03, 0.03), 0.45
    yield 0.4

    # what cannot be picked is not taken: a template and a surface on a Reference layer, over the part's edge
    tpl = sheet("template", [(x, y, 0.001) for x in (0.0, 0.1) for y in (0, 0.06)])
    pk.set_template(tpl, True)
    col = bpy.data.collections.new("ref")
    bpy.context.scene.collection.children.link(col)
    ref = sheet("onref", [(x, y, 0.002) for x in (0.0, 0.1) for y in (0, 0.06)])
    for o in (ref, *ref.children):
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    sys.modules[M + ".layers"].set_state(bpy.context.scene, col, "REFERENCE")
    yield 0.5
    was = cvs("template"), cvs("onref")
    yield from start("gextrap")
    got = {(p["o"], p["e"]) for p in step().find(bpy.context, spot(r, (0.1, 0.03, 0)), True)}
    ok(got == {("part", "U1")}, "GExtrap goes past a template and a Reference layer", got, sorted(step().edges))
    yield from drag(r, (0.1, 0.03, 0), (0.12, 0.03, 0))
    yield from key(r, 'RET')
    ok(np.abs(cvs("template") - was[0]).max() == np.abs(cvs("onref") - was[1]).max() == 0 and abs(cvs("part")[2, 0] - 120) < 0.6, "   only the part is longer", cvs("part")[2, 0])
    for o in [x for x in bpy.data.objects if x.name.startswith(("template", "onref"))]:
        bpy.data.objects.remove(o)

    # Esc gives what is built from a dragged curve back as it was
    for o in [x for x in bpy.data.objects if x.name.startswith(("part", "wall"))]:
        bpy.data.objects.remove(o)
    c = ce.new_curve(bpy.context, "profile", (3, cub, [(0.0, 0, 0), (0.03, 0.02, 0), (0.07, -0.02, 0), (0.1, 0, 0)], None))
    for o in bpy.context.view_layer.objects:
        o.select_set(o == c)
    bpy.context.view_layer.objects.active = c
    root.remember_selection(bpy.context.view_layer)
    bpy.ops.surfcore.extrude('EXEC_DEFAULT')
    ex = next(o.name for o in bpy.data.objects if "sc_build" in o)
    yield 0.4
    was = cvs(ex)
    yield from start("gextrap")
    yield from drag(r, (0.1, 0.0, 0), (0.13, 0.0, 0), release=False)
    now = cvs(ex)
    L = [x["o"] for x in step().list]
    yield from key(r, 'ESC')
    yield from key(r, 'ESC')
    ok(step() is None and L == ["profile"] and (now.shape != was.shape or np.abs(now - was).max() > 1), "a curve dragged: the extrusion follows", L)
    ok(cvs(ex).shape == was.shape and np.abs(cvs(ex) - was).max() < 1e-6, "Esc: the extrusion is as it was",
       np.abs(cvs(ex) - was).max() if cvs(ex).shape == was.shape else cvs(ex).shape)

    # an object deleted by something else while the tool runs, wrong keys, empty clicks
    sheet("part", [(x, y - 0.2, 0.0) for x in (0, 0.1) for y in (0, 0.06)])
    r.data.view_location = (0.08, -0.1, 0)
    yield 0.4
    for tool in ("gextrap", "two_planes", "adjust"):
        yield from start(tool, [ob("part")])
        for q in ((5, 60), (r.width * 0.9, r.height * 0.9)):
            yield from click(r, q)
        for kd in ('G', 'X', 'DEL', 'TAB', 'A', 'BACK_SPACE'):
            yield from key(r, kd)
        ok(step() is not None and "part" in bpy.data.objects and bpy.context.mode == 'OBJECT', f"{tool}: empty clicks and Blender's keys do nothing", step().note)
        yield from key(r, 'ESC')
        ok(step() is None and not ms.STEP["handles"], "   Esc ends it")
    sheet("gone", [(x, y - 0.1, 0.0) for x in (0, 0.1) for y in (0, 0.06)])
    yield 0.3
    for tool in ("gextrap", "adjust"):
        if "gone" not in bpy.data.objects:
            sheet("gone", [(x, y - 0.1, 0.0) for x in (0, 0.1) for y in (0, 0.06)])
            yield 0.3
        yield from start(tool, [ob("gone")])
        yield from click(r, (0.1, -0.07, 0))
        for o in [x for x in bpy.data.objects if x.name.startswith("gone")]:
            bpy.data.objects.remove(o)
        send(r, 'MOUSEMOVE', 'NOTHING', (300, 300))
        yield 0.3
        send(r, 'MOUSEMOVE', 'NOTHING', (320, 300))
        yield 0.3
        ok(step() is None and not ms.STEP["handles"], f"{tool}: its object deleted meanwhile: it ends", step())

    # hundreds of surfaces: the times of a hover and of a preview
    for i in range(600):
        sheet(f"n{i}", [((i % 30) * 0.06 + a * 0.015, (i // 30) * 0.06 + b * 0.015, 0.002 * math.sin(a + b + i)) for a in range(4) for b in range(4)], 3)
    r.data.view_location, r.data.view_distance = (0.9, 0.6, 0), 1.9
    yield 1.0
    yield from start("gextrap")
    m = spot(r, (0.345, 0.32, 0))
    step().find(bpy.context, m, True)
    t = time.time()
    for i in range(10):
        step().find(bpy.context, m + Vector((i, 0)), True)
    t = (time.time() - t) / 10
    ok(t < 0.15, f"a hover over 600 surfaces: {1000 * t:.0f} ms")
    yield from key(r, 'ESC')
    yield from start("two_planes", [ob(f"n{i}") for i in range(600)])
    yield from click(r, (0.345, 0.32, 0))
    t = time.time()
    yield from button(r, "Construction Plane")
    t = time.time() - t
    ok(step().stage == "ready" and len(step().names) == 600 and t < 3, f"2 Planes shows 600 surfaces moved: {t:.2f} s with the click")
    yield from key(r, 'ESC')
    ok(step() is None and np.abs(cvs("n5")[0] - np.array([5 * 60, 0, 2 * math.sin(5)])).max() < 1e-3, "Esc: back")
