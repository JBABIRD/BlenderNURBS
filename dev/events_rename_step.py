# SPDX-License-Identifier: GPL-3.0-or-later
"""Picked objects renamed (as in the outliner) while GExtrap, 2 Planes, Adjust or FDesign run: the tool goes on with them, Esc puts everything back
and Done keeps the result, also the histories; one of two picked objects deleted meanwhile: the other goes back:
python dev/run_checks.py --events dev/events_rename_step.py"""
import json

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
    sheet("left", [(x, y, 0.0) for x in (0, 0.08) for y in (0, 0.06)])
    sheet("right", [(x, y, 0.0) for x in (0.08, 0.16) for y in (0, 0.06)])
    sheet("wall", [(0.25, y, z) for y in (-0.05, 0.12) for z in (-0.02, 0.12)])
    line = ce.new_curve(bpy.context, "foot", (3, [0.0] * 4 + [1.0] * 4, [(0.03 * i, 0.12, 0.004 * i) for i in range(4)], None))
    yield 0.5
    for o in bpy.context.view_layer.objects:
        o.select_set(o == line)
    bpy.context.view_layer.objects.active = line
    root.remember_selection(bpy.context.view_layer)
    before = set(bpy.data.objects.keys())
    bpy.ops.surfcore.extrude(direction='Z', distance=0.03)
    built = next(o for o in bpy.data.objects if o.name not in before and root.is_surface(o))
    built.name = "rise"
    yield 0.6
    home = {n: cvs(n) for n in ("left", "right", "wall", "rise")}

    # GExtrap: two edges pulled by 10 mm, one surface gets another name
    for end in ("Esc", "Done"):
        yield from start("gextrap", [])
        yield from click((0.04, 0.0, 0.0))
        yield from click((0.12, 0.0, 0.0))
        for c, n in (("1", 'ONE'), ("0", 'ZERO')):
            yield from key(n, c)
        shown = {n: cvs(n) for n in ("left", "right")}
        ok(len(op().list) == 2 and all(not same(n, home[n]) for n in shown), f"GExtrap ({end}): both edges are out", op().list)
        yield from rename("left", "port")
        ok(op() is not None and {p["o"] for p in op().list} == {"port", "right"} and same("port", shown["left"]), "renamed: the tool goes on", op() and op().list)
        yield from key('ESC') if end == "Esc" else key('RET')
        if end == "Esc":
            yield from key('ESC')
        want = home if end == "Esc" else {"left": shown["left"], "right": shown["right"]}
        ok(op() is None and same("port", want["left"]) and same("right", want["right"]) and obj("port").get("sc_own_name") == "port",
           f"{end}: {'both are back' if end == 'Esc' else 'both keep the new length'}, the name is known", np.ptp(cvs("port"), axis=0).round(4).tolist())
        yield from rename("port", "left")
    for n in ("left", "right"):                                             # (back for the next ones)
        root.sc and sys.modules[M + ".degree_ui"].write_surface(obj(n), (1, 1, one, one, 2, 2, [tuple(p) for p in home[n]], None))
        root.rebuild_display(obj(n))
    yield 0.3

    # the input of a pulled surface's history gets another name: Esc brings the history back with the new one
    yield from start("gextrap", [])
    top = cvs("rise").reshape(2, -1, 3) if len(cvs("rise")) == 8 else cvs("rise").reshape(-1, 2, 3).transpose(1, 0, 2)
    top = top[int(np.argmax(top[:, 0, 2]))]
    yield from click(tuple(0.125 * (top[0] + 3 * top[1] + 3 * top[2] + top[3])))
    for c, n in (("1", 'ONE'), ("0", 'ZERO')):
        yield from key(n, c)
    ok(op().list and op().list[0]["o"] == "rise" and not same("rise", home["rise"]), "GExtrap on a built surface", op().list)
    yield from rename("foot", "base")
    yield from key('ESC')
    yield from key('ESC')
    ok(op() is None and same("rise", home["rise"]) and "base" in obj("rise").get("sc_build", "") and "foot" not in obj("rise")["sc_build"],
       "its input renamed, Esc: the shape is back, the history has the new name", obj("rise").get("sc_build", "")[:80])
    obj("base").location.y += 0.02
    yield 0.4
    ok(abs(cvs("rise")[:, 1].min() - 0.14) < 1e-6, "and still follows it", cvs("rise")[:, 1].min())

    # one of two is deleted: the other goes back
    yield from start("gextrap", [])
    yield from click((0.04, 0.0, 0.0))
    yield from click((0.12, 0.0, 0.0))
    yield from key('FIVE', "5")
    sheet("extra", [(x, y, -0.1) for x in (0, 0.01) for y in (0, 0.01)])
    for o in (*obj("right").children, obj("right")):
        bpy.data.objects.remove(o)
    yield 0.3
    send('MOUSEMOVE', 'NOTHING', (305, 310))
    yield 0.3
    ok(op() is None and same("left", home["left"]), "one of two deleted: the tool ends, the other is back", np.ptp(cvs("left"), axis=0).round(4).tolist())

    # 2 Planes and Adjust: moved objects
    for tool in ("two_planes", "adjust"):
        yield from start(tool, [obj("left")])
        if tool == "two_planes":
            yield from click((0.04, 0.03, 0.0))
        else:
            yield from click((0.08, 0.06, 0.0), ctrl=True)
        yield from click((0.25, 0.03, 0.05))
        ok(op() is not None and not same("left", home["left"]), f"{tool}: moved", op() and op().stage)
        yield from rename("left", "port")
        ok(op() is not None and op().names == ["port"] and not same("port", home["left"]), "renamed: the tool goes on", op() and op().names)
        yield from key('ESC')
        ok(op() is None and same("port", home["left"]), "Esc: it is back")
        yield from rename("port", "left")

    # FDesign: geometry, references and a fixed edge
    f = lambda x, y, d: 0.05 + 0.4 * x + d * 8 * x * y
    for n, d in (("ref", 0.0), ("mod", 1.0)):
        sheet(n, [(x, y, f(x, y, d)) for x in (0.02, 0.12) for y in (-0.10, -0.02)])
    sheet("feat", [(x, y, f(x, y, 0.0) + 0.01) for x in (0.05, 0.08) for y in (-0.07, -0.05)])
    yield 0.4
    was = cvs("feat")
    yield from start("fdesign", [obj("feat")])
    op().done_pairs, op().edges = [["ref", "mod"]], [["ref", "U0"]]
    with bpy.context.temp_override(window=win, area=area, region=region):
        op().show(bpy.context)
    lines = np.array(op().lines_now)
    for a, b in (("feat", "part"), ("ref", "old"), ("mod", "new")):
        yield from rename(a, b)
    ok(op() is not None and op().names == ["part"] and op().whole == ["part"] and op().done_pairs == [["old", "new"]] and op().edges == [["old", "U0"]],
       "FDesign: three names changed, the tool goes on", op() and (op().names, op().done_pairs, op().edges))
    yield from key('RET')
    C = np.array(root.sc.surface_eval(root.surface_tuple(obj("part"), world=True), [(0.0, 0.0), (1.0, 1.0)])[0])
    d = max(float(np.linalg.norm(lines - c, axis=1).min()) for c in C)
    ok(op() is None and not same("part", was) and d < 1e-5, "Done: the shape that was shown", d)
    print(json.dumps({"objects": sorted(o.name for o in bpy.data.objects if "sc_display" not in o)}))
