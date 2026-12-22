# SPDX-License-Identifier: GPL-3.0-or-later
"""Renaming with simulated input (F2 in the 3D view, Ctrl+Z, Ctrl+Shift+Z): what is built from the renamed curve still follows it:
python dev/run_checks.py --events dev/events_rename.py"""
import json

import bpy


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    ce, st = root.curveedit, root.surftools
    crv = ce.new_curve(bpy.context, "rail", root.sc.curve_from_cvs([(0, 0, 0), (0.05, 0.02, 0), (0.1, 0, 0), (0.15, 0.03, 0)], 3, "uniform"))
    for o in bpy.context.view_layer.objects:
        o.select_set(o == crv)
    bpy.context.view_layer.objects.active = crv
    root.remember_selection(bpy.context.view_layer)
    bpy.ops.surfcore.extrude()
    built = next(o.name for o in bpy.data.objects if "sc_build" in o)
    yield 0.4
    out = []

    def ok(what, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", what, got)

    def ev(type, value, **kw):
        win.event_simulate(type=type, value=value, x=region.x + region.width // 2, y=region.y + region.height // 2, **kw)

    def key(n, **kw):
        ev(n, 'PRESS', **kw)
        yield 0.1
        ev(n, 'RELEASE', **{a: b for a, b in kw.items() if a != "unicode"})
        yield 0.15

    def follows(name):
        """How far the surface goes when the curve goes 10 mm."""
        top = lambda: max(p[1] for p in st.surface_world(built)[6])
        a = top()
        bpy.data.objects[name].location.y += 0.01
        bpy.context.view_layer.update()
        b = top()
        bpy.data.objects[name].location.y -= 0.01
        bpy.context.view_layer.update()
        return round(b - a, 6)

    def source():
        return json.loads(bpy.data.objects[built]["sc_build"])["curves"][0]

    def pick():
        c = bpy.data.objects[source()]
        for o in bpy.context.view_layer.objects:
            o.select_set(o == c)
        bpy.context.view_layer.objects.active = c
        root.remember_selection(bpy.context.view_layer)
    pick()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.ed.undo_push(message="built")
    yield 0.3
    ev('MOUSEMOVE', 'NOTHING')
    yield 0.2
    yield from key('F2')
    yield 0.4
    yield from key('A', ctrl=True)
    for ch in "hood":
        yield from key(ch.upper(), unicode=ch)
    yield from key('RET')
    yield 0.6
    ok("F2: the curve has its new name", "hood" in bpy.data.objects, [o.name for o in bpy.data.objects])
    ok("its extrusion names it and follows", source() == "hood" and follows("hood") == 0.01, source())
    yield from key('ESC')
    ev('MOUSEMOVE', 'NOTHING')
    yield 0.2
    yield from key('Z', ctrl=True)
    yield 0.6
    ok("Ctrl+Z: the old name, still followed", "rail" in bpy.data.objects and source() == "rail" and follows("rail") == 0.01, source())
    yield from key('Z', ctrl=True, shift=True)
    yield 0.6
    ok("Ctrl+Shift+Z: the new name, still followed", "hood" in bpy.data.objects and source() == "hood" and follows("hood") == 0.01, source())
    print(f"{sum(out)} of {len(out)} ok" if all(out) else "FAIL some")
