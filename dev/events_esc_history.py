# SPDX-License-Identifier: GPL-3.0-or-later
"""A surface built from a curve and then changed by hand (its edge pulled with GExtrap): a tool that shows the curve changed and is left with Esc
must not cost that change (nothing was changed, so nothing may be lost); GExtrap, Extend Free, 2 Planes, Adjust; also what is built from the built
surface, also with a new name for it meanwhile, and with Suspend Rebuilds:
python dev/run_checks.py --events dev/events_esc_history.py"""
import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ms, ce = (sys.modules[M + "." + n] for n in ("viewmath", "meshselect", "curveedit"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'PERSP', Quaternion((0.86, 0.36, 0.13, 0.32)).normalized(), (0.12, 0.05, 0.02), 0.7
    one = [0.0, 0.0, 1.0, 1.0]
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    px = lambda p: vm.location_3d_to_region_2d(region, rv, Vector(p))
    obj = lambda n: bpy.data.objects[n]
    cvs = lambda n: np.array(root.surface_tuple(obj(n), world=True)[6])
    op = lambda: ms.STEP["op"]
    same = lambda n, P: cvs(n).shape == P.shape and float(np.abs(cvs(n) - P).max()) < 1e-7

    def sheet(name, P):
        ob = root.create_cage(name, (1, 1, one, one, 2, 2, P, None), [bpy.context.scene.collection])
        root.rebuild_display(ob)
        return ob

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def click(p, **mods):
        m = px(p) if len(p) == 3 else p
        for kind, value in (('MOUSEMOVE', 'NOTHING'), ('LEFTMOUSE', 'PRESS'), ('LEFTMOUSE', 'RELEASE')):
            send(kind, value, m, **mods)
            yield 0.06
        yield 0.2

    def key(kind, text=None):
        send(kind, 'PRESS', (300, 300), **({"unicode": text} if text else {}))
        yield 0.05
        send(kind, 'RELEASE', (300, 300))
        yield 0.15

    def start(tool, obs):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in obs)
        bpy.context.view_layer.objects.active = obs[0] if obs else None
        root.remember_selection(bpy.context.view_layer)
        yield 0.2
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_push(message="test")
            print("start", tool, getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT'))
        yield 0.3

    def rename(a, b):
        """As a double click in the outliner: the name, an undo step, the depsgraph."""
        obj(a).name = b
        bpy.ops.ed.undo_push(message="Rename")
        yield 0.3
        send('MOUSEMOVE', 'NOTHING', (305, 310))
        yield 0.2
    sheet("wall", [(0.25, y, z) for y in (-0.05, 0.12) for z in (-0.02, 0.12)])
    line = ce.new_curve(bpy.context, "foot", (3, [0.0] * 4 + [1.0] * 4, [(0.03 * i, 0.12, 0.004 * i) for i in range(4)], None))
    yield 0.5

    def only(o):
        for x in bpy.context.view_layer.objects:
            x.select_set(x == o)
        bpy.context.view_layer.objects.active = o
        root.remember_selection(bpy.context.view_layer)
    only(line)
    before = set(bpy.data.objects.keys())
    bpy.ops.surfcore.extrude(direction='Z', distance=0.03)
    built = next(o for o in bpy.data.objects if o.name not in before and root.is_surface(o))
    built.name = "rise"
    yield 0.6
    only(obj("rise"))
    before = set(bpy.data.objects.keys())
    print("offset", bpy.ops.surfcore.surface_offset(distance=0.01))
    second = next(o for o in bpy.data.objects if o.name not in before and root.is_surface(o))
    second.name = "skin"
    yield 0.6
    S = lambda n: root.surface_tuple(obj(n), world=True)
    fresh = {n: S(n) for n in ("rise", "skin")}
    # both changed by hand: the upper edge 7 mm longer, one CV of the offset moved
    T = fresh["rise"]
    edge = max(("U0", "U1", "V0", "V1"), key=lambda e: float(np.mean(sys.modules[M + ".extendfree"].edge_points(T, e), axis=0)[2]))
    bpy.ops.surfcore.gextrap(picks='[{"o": "rise", "e": "%s", "t": 0.5}]' % edge, amount=0.007)
    yield 0.5
    T = S("skin")
    P = [tuple(p) for p in T[6]]
    P[5] = (P[5][0], P[5][1] + 0.004, P[5][2])
    sys.modules[M + ".surfedit"].replace_surface(obj("skin"), (*T[:6], P, T[7]))
    yield 0.5
    home = {n: cvs(n) for n in ("rise", "skin")}
    ok(not same("rise", np.array(fresh["rise"][6])) and not same("skin", np.array(fresh["skin"][6])), "both were changed by hand")
    foot = lambda: np.array(ce.world(obj("foot"))[2])
    base = foot()

    def kept(what, name="rise"):
        ok(op() is None and float(np.abs(foot() - base).max()) < 1e-7, f"{what}, Esc: the curve is back", float(np.abs(foot() - base).max()))
        ok(same(name, home["rise"]) and same("skin", home["skin"]), f"{what}, Esc: the changes made by hand are still there",
           [round(float(np.abs(cvs(a) - home[b]).max()) * 1000, 4) if cvs(a).shape == home[b].shape else "other CVs" for a, b in ((name, "rise"), ("skin", "skin"))])
        # and they stay with the next update of the scene
        bpy.context.view_layer.update()
        yield 0.3
        ok(same(name, home["rise"]) and same("skin", home["skin"]), "also a moment later")

    def moved():
        return float(np.abs(foot() - base).max()) > 1e-4 if len(foot()) == len(base) else True
    end = tuple(base[-1])
    for how in ("typed", "renamed", "suspended"):
        if how == "suspended":
            bpy.context.scene.surfcore_history_suspended = True
        yield from start("gextrap", [])
        yield from click(end)
        for c, n in (("1", 'ONE'), ("0", 'ZERO')):
            yield from key(n, c)
        ok(op() is not None and moved(), f"GExtrap ({how}): the curve is longer", op() and op().list)
        name = "rise"
        if how == "renamed":
            obj("rise").name = name = "front"
            yield 0.3
        yield from key('ESC')
        yield from key('ESC')
        yield from kept(f"GExtrap ({how})", name)
        if how == "renamed":
            obj("front").name = "rise"
            yield 0.3
        if how == "suspended":
            hist = sys.modules[M + ".history"]
            ok(hist.pending() == [], "nothing waits for Resume Rebuilds", hist.pending())
            hist.resume()
            yield 0.3
            yield from kept("Resume Rebuilds")
    # Extend Free: Esc while the button is down
    with bpy.context.temp_override(window=win, area=area, region=region):
        print("start extend_free", bpy.ops.surfcore.extend_free('INVOKE_DEFAULT'))
    yield 0.3
    a, b = px(end), px((end[0] + 0.02, end[1], end[2]))
    for kind, value, m in (('MOUSEMOVE', 'NOTHING', a), ('LEFTMOUSE', 'PRESS', a), ('MOUSEMOVE', 'NOTHING', (a + b) / 2), ('MOUSEMOVE', 'NOTHING', b)):
        send(kind, value, m)
        yield 0.1
    ok(moved(), "Extend Free: the curve is longer")
    yield from key('ESC')
    send('LEFTMOUSE', 'RELEASE', b)
    yield 0.1
    yield from kept("Extend Free")
    yield from key('ESC')
    for tool in ("two_planes", "adjust"):
        yield from start(tool, [obj("foot")])
        yield from click(end, ctrl=True) if tool == "adjust" else click(tuple(base[0]))
        yield from click((0.25, 0.03, 0.05))
        ok(op() is not None and moved(), f"{tool}: the curve is moved", op() and (op().stage, op().note))
        yield from key('ESC')
        yield from kept(tool)
    # its controls shown and hidden again (Blender reports the curve as changed)
    for n in ("foot", "rise"):
        root.set_controls(obj(n), True)
        yield 0.3
        ok(same("rise", home["rise"]) and same("skin", home["skin"]), f"controls of {n} shown: the changes made by hand are still there")
        root.set_controls(obj(n), False)
        yield 0.3
        ok(same("rise", home["rise"]) and same("skin", home["skin"]), f"controls of {n} hidden again: the same")
    # a real change of the curve builds both again, the change made by hand on them
    obj("foot").location.y += 0.01
    yield 0.5
    P = home["rise"] + (0, 0.01, 0)
    ok(same("rise", P), "a real change of the curve: the surface goes with it, with the change made by hand (handchange.py)", np.ptp(cvs("rise"), axis=0).round(4).tolist(),
       float(np.abs(cvs("rise") - P).max()) if cvs("rise").shape == P.shape else "other CVs")
