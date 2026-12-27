# SPDX-License-Identifier: GPL-3.0-or-later
"""Two tools of v0.486.0 used with the mouse (simulated input): Trim Surface with lines that leave a gap (named in the status bar, red mark in the view),
Fit Scan with three surfaces and a scan picked one after the other, its options changed in the options window, one undo:

    python dev/run_checks.py --events dev/events_net_and_gaps.py   (SHOT=folder keeps pictures)"""
import json
import math
import os
import tempfile

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, ce, pr = (sys.modules[M + "." + n] for n in ("viewmath", "curveedit", "prompts"))
    sc, win = root.sc, bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    folder = os.environ.get("SHOT") or tempfile.mkdtemp(prefix="sc_ng_")
    told = {}
    plain = pr.set_status
    pr.set_status = lambda context, text, *a, **kw: (told.update(text=text), plain(context, text, *a, **kw))[1]

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def sheet(name, x0, x1, y0, y1, n=2):
        kn = [0.0] * n + [1.0] * n
        o = root.create_cage(name, (n - 1, n - 1, kn, kn, n, n, [((x0 + (x1 - x0) * i / (n - 1)) * k, (y0 + (y1 - y0) * j / (n - 1)) * k, 0.0) for i in range(n) for j in range(n)], None),
                             [bpy.context.scene.collection])
        root.rebuild_display(o)
        return o

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def click(p, **mods):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        for a in (('MOUSEMOVE', 'NOTHING'), ('LEFTMOUSE', 'PRESS'), ('LEFTMOUSE', 'RELEASE')):
            send(*a, m, **mods)
            yield 0.12
        yield 0.3

    def key(kind):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (300, 300))
            yield 0.1
        yield 0.3

    def picture(name):
        path = os.path.join(folder, name + ".png")
        ui(bpy.ops.screen.screenshot, filepath=path)
        im = bpy.data.images.load(path)
        A = np.empty(im.size[0] * im.size[1] * 4, np.float32)
        im.pixels.foreach_get(A)
        A = A.reshape(im.size[1], im.size[0], 4)
        bpy.data.images.remove(im)
        return A

    def look(x, y, d):
        rv = region.data
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), Vector((x, y, 0)) * k, d * k

    def unpick():
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        bpy.context.view_layer.objects.active = None
        root.remember_selection(bpy.context.view_layer)

    def red_at(p):
        """How many red pixels lie within 12 pixels of the place."""
        A, m = picture("gap"), vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        x, y = int(region.x + m[0]), int(region.y + m[1])
        B = A[y - 12:y + 13, x - 12:x + 13]
        return int(((B[..., 0] > 0.7) & (B[..., 1] < 0.35) & (B[..., 2] < 0.35)).sum())
    # ------------------------------------------------------------ Trim Surface
    sheet("plate", 0, 200, 0, 200)
    lines = {"right": ((150, 40), (150, 160)), "top": ((160, 150), (40, 150)), "left": ((50, 160), (50, 40)), "low": ((50, 50), (146, 50))}
    for n, ab in lines.items():
        ce.new_curve(bpy.context, n, sc.curve_from_cvs([(x * k, y * k, 0.0) for x, y in ab], 1, "uniform"))
    unpick()
    look(130, 100, 330)
    yield 0.8
    ui(bpy.ops.ed.undo_push, message="trim")
    sys.modules[M + ".trimtool"].settings(bpy.context).three_d = True
    ui(bpy.ops.surfcore.trim, 'INVOKE_DEFAULT')
    yield 0.4
    yield from click((20, 20, 0))
    yield from key('RET')
    for p in ((150, 100, 0), (100, 150, 0), (50, 100, 0), (100, 50, 0)):
        yield from click(p)
    yield from key('RET')
    red = red_at((148, 50, 0))
    ok("gap" not in told.get("text", "") and red < 20, "before a region is picked: no gap told or marked", told.get("text"), red)
    yield from click((100, 100, 0))
    yield 0.4
    text, red = told.get("text", ""), red_at((148, 50, 0))
    ok("low" in text and "right" in text and "4.00 mm" in text, "the status bar names the lines and the gap", text)
    ok(red > 60, "a red mark at the gap", red)
    yield from key('ESC')
    yield from key('ESC')
    ok(not any(m.bl_idname == "SURFCORE_OT_trim" for m in win.modal_operators), "Esc ends the tool")
    # ------------------------------------------------------------ Fit Scan
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    for n, a, b in (("p_a", 0, 120), ("p_b", 120, 160), ("p_c", 160, 300)):
        sheet(n, a, b, 0, 100, 4)
    X, Y = np.linspace(0, 300, 61), np.linspace(-30, 130, 33)           # (the scan reaches past the plates, so that it can be clicked)
    me = bpy.data.meshes.new("scan")
    me.from_pydata([(x * k, y * k, (8 * math.sin(math.pi * x / 300) + y * y / 1000 - 40) * k) for x in X for y in Y], [],
                   [(i * 33 + j, i * 33 + 33 + j, i * 33 + 34 + j, i * 33 + 1 + j) for i in range(60) for j in range(32)])
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("scan", me))
    unpick()
    look(150, 50, 420)
    yield 0.8
    ui(bpy.ops.ed.undo_push, message="fit")
    had = set(bpy.data.objects.keys())
    ui(bpy.ops.surfcore.fit_scan, 'INVOKE_DEFAULT')
    yield 0.4
    for p in ((60, 50, 0), (140, 50, 0), (230, 50, 0)):
        yield from click(p)
    ok(set(bpy.data.objects.keys()) == had, "three surfaces picked: it waits for the scan", told.get("text"))
    yield from click((150, 120, 0))
    yield 0.8
    last = lambda: bpy.context.window_manager.operators[-1]
    new = lambda: sorted(o.name for o in bpy.data.objects if o.name not in had and "sc_surface" in o)
    if new() == [] :
        yield from key('RET')
        yield 1.0
    ok(last().bl_idname == "SURFCORE_OT_fit_scan" and len(new()) == 3, "with the scan it runs: three fitted surfaces", new(), last().bl_idname)
    kind = lambda: [json.loads(bpy.data.objects[n]["sc_build"]).get("continuity") for n in new()]
    cvs = lambda: np.concatenate([np.array(bpy.data.objects[n]["sc_cv"]) for n in new()])
    was = cvs()
    picture("fit")
    for prop, value, count in (("auto_update", True, 3), ("continuity", "TANGENT", 3), ("continuity", "POSITION", 3), ("continuity", "CURVATURE", 3), ("stay", (False, True) + (False,) * 30, 2), ("smoother", 5.0, 2)):
        setattr(last(), prop, value)
        r = ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.5
        ok(r == {'FINISHED'} and len(new()) == count, f"{prop} = {value if prop != 'stay' else 'the middle one'}: {count} surfaces", new())
        ok(prop != "continuity" or set(kind()) == {value}, "   the history holds it", kind())
        if (prop, value) == ("continuity", "CURVATURE"):
            ok(np.abs(cvs() - was).max() < 1e-6 * k, "   as at the start again", np.abs(cvs() - was).max() / k)
    picture("fit_options")
    ui(bpy.ops.ed.undo)
    yield 0.5
    ok(set(bpy.data.objects.keys()) == had, "one undo takes it back", set(bpy.data.objects.keys()) ^ had)
    pr.set_status = plain
