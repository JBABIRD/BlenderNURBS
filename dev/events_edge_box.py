# SPDX-License-Identifier: GPL-3.0-or-later
"""A box drag with the mouse (simulated input) in the pick mode Edge while a tool waits, as Alias 2027.1 (alias_check/ANSWERS_2027-12-28.md): it
adds every edge and trim edge it touches; one inside a surface adds nothing; Shift takes away; Esc leaves the picks; Skin builds from the two
edges in the box:

    python dev/run_checks.py --events dev/events_edge_box.py   (BOX_MM=1: in a millimetre scene)"""
import json
import math
import os

import bpy


def steps():
    import sys
    from mathutils import Quaternion, Vector
    vm, ed, pr = (sys.modules[M + "." + n] for n in ("viewmath", "edges", "prompts"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    if os.environ.get("BOX_MM"):
        bpy.context.scene.unit_settings.scale_length = 0.001
        area.spaces.active.clip_start, area.spaces.active.clip_end = 1.0, 100000.0
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    picked = lambda: sorted(ed.picked(bpy.context.scene))
    surfaces = lambda: {o.name for o in bpy.data.objects if root.is_surface(o)}

    def plate(name, x0, y0, w, h, loops=None):
        o = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(x * k, y * k, 0.0) for x in (x0, x0 + w) for y in (y0, y0 + h)], None), [bpy.context.scene.collection])
        if loops:
            o["sc_trim"] = json.dumps({"loops": loops})
        root.rebuild_display(o)

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def drag(a, b, stop=None, **mods):
        a, b = (vm.location_3d_to_region_2d(region, region.data, Vector((*p, 0)) * k) for p in (a, b))
        if mods:                                            # (a drag has the keys that were held at the press)
            send('LEFT_SHIFT', 'PRESS', a, **mods)
        send('MOUSEMOVE', 'NOTHING', a, **mods)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', a, **mods)
        yield 0.05
        for i in range(1, 6):
            send('MOUSEMOVE', 'NOTHING', a + (b - a) * i / 5, **mods)
            yield 0.05
        if stop:
            send(stop, 'PRESS', b)
            yield 0.05
            send(stop, 'RELEASE', b)
            yield 0.05
        send('LEFTMOUSE', 'RELEASE', b, **mods)
        yield 0.1
        if mods:
            send('LEFT_SHIFT', 'RELEASE', b)
        send('MOUSEMOVE', 'NOTHING', b + Vector((3, 3)))
        yield 0.4

    def key(kind):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (300, 300))
            yield 0.1
        yield 0.3

    def start(tool, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT', **kw)

    plate("a", 0, 0, 100, 100)
    plate("b", 140, 0, 100, 100)
    ring = [[0.5 + 0.2 * math.cos(2 * math.pi * i / 60), 0.5 - 0.2 * math.sin(2 * math.pi * i / 60)] for i in range(60)]
    plate("c", 0, 160, 100, 100, [[[0, 0], [1, 0], [1, 1], [0, 1]], ring])
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), Vector((120, 130, 0)) * k, 700 * k
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    bpy.context.scene.surfcore_pick_mode = "EDGE"
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_push(message="test")
    yield 0.8

    start("draft")                                          # (takes any number of edges)
    yield 0.4
    yield from drag((30, 30), (70, 70))
    ok(picked() == [], "a box inside a surface that touches no edge: nothing", picked())
    yield from drag((115, 40), (90, 60))
    ok(picked() == [("a", "U1")], "a box over an edge: the edge, which runs out of it on both sides", picked())
    yield from drag((-20, -20), (20, 20))
    ok(picked() == [("a", "U0"), ("a", "U1"), ("a", "V0")], "a box over a corner adds its two edges", picked())
    yield from drag((-20, 40), (20, 60), shift=True)
    ok(picked() == [("a", "U1"), ("a", "V0")], "Shift: the box takes away", picked())
    yield from drag((120, 40), (150, 60), stop='ESC')
    ok(picked() == [("a", "U1"), ("a", "V0")] and pr.waiting["tool"] == "surfcore.draft", "Esc in the box: nothing added, the tool goes on waiting", picked(), pr.waiting["tool"])
    yield from drag((40, 200), (85, 220))
    more = [e for e in picked() if e[0] == "c"]
    ok(len(more) == 1 and more[0][1].startswith("T"), "a box over the edge of a hole: that trim edge", more)
    yield from key('ESC')
    ok(pr.waiting["tool"] is None, "Esc: the tool ends", pr.waiting["tool"])

    ed.set_picked(bpy.context.scene, [])
    before = surfaces()
    start("skin")
    yield 0.4
    yield from drag((85, 40), (155, 60))
    new = surfaces() - before
    if not new:                                             # (Skin that waits for more picks: Enter)
        yield from key('RET')
        new = surfaces() - before
    box = [round(c / k, 3) for n in new for c in (*map(min, zip(*root.surface_tuple(bpy.data.objects[n], True)[6])), *map(max, zip(*root.surface_tuple(bpy.data.objects[n], True)[6])))]
    ok(len(new) == 1 and box == [100, 0, 0, 140, 100, 0], "Skin: a box over the two edges that face each other, one surface between them", box)
