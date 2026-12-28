# SPDX-License-Identifier: GPL-3.0-or-later
"""Curvature (Surface Evaluate) and Geometry Mapping where they find nothing, started from the palette operator with the mouse (simulated input):
the options window stays, another value works on the same picks, as in Alias 2027.1 (alias_check/ANSWERS_2027-12-28.md):

    python dev/run_checks.py --events dev/events_nothing_found.py"""
import bpy


def steps():
    import sys
    from mathutils import Quaternion, Vector
    vm, ce = sys.modules[M + ".viewmath"], sys.modules[M + ".curveedit"]
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    ops = bpy.context.window_manager.operators
    cos = lambda: [o.name for o in bpy.data.objects if "sc_cos" in o]

    def send(kind, value, m):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])))

    def click(p):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p) * k)
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', m)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m)
        yield 0.4

    def key(kind):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (300, 300))
            yield 0.1
        yield 0.5

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def option(**kw):
        for a, b in kw.items():
            setattr(ops[-1], a, b)
        ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.6
    dome = [(x, y, z) for x, z in ((0, 0), (33, 20), (67, -20), (100, 0)) for y in (0, 33, 67, 100)]
    dome = [(x, y, z + (8 if 0 < y < 100 else 0)) for x, y, z in dome]
    kn = [0.0] * 4 + [1.0] * 4
    o = root.create_cage("dome", (3, 3, kn, kn, 4, 4, [tuple(c * k for c in p) for p in dome], None), [bpy.context.scene.collection])
    root.rebuild_display(o)
    ce.new_curve(bpy.context, "far", (1, [0.0, 0.0, 1.0, 1.0], [(150 * k, 10 * k, 0.0), (180 * k, 60 * k, 0.0)], None))
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), Vector((90, 50, 0)) * k, 400 * k
    bpy.context.view_layer.update()
    for x in bpy.context.view_layer.objects:
        x.select_set(False)
    root.remember_selection(bpy.context.view_layer)
    ui(bpy.ops.ed.undo_push, message="test")
    yield 0.6

    ui(bpy.ops.surfcore.curvature_curves, 'INVOKE_DEFAULT', True, curvature_type="GAUSS", value=1e9)
    yield 0.4
    yield from click((50, 50, 0))
    if not (ops and ops[-1].bl_idname == "SURFCORE_OT_curvature_curves"):
        yield from key('RET')
    ok(ops and ops[-1].bl_idname == "SURFCORE_OT_curvature_curves" and not cos(), "Curvature at a value the surface does not have: nothing, its options stay", cos())
    yield from option(value=0.0)
    ok(len(cos()) >= 1 and ops[-1].bl_idname == "SURFCORE_OT_curvature_curves", "   another value: the curves on the same surface", cos())
    yield from option(value=1e9)
    ok(not cos(), "   back to the first value: none again", cos())
    ui(bpy.ops.surfcore.pick_nothing, 'INVOKE_DEFAULT')
    yield 0.4

    ui(bpy.ops.surfcore.geometry_mapping, 'INVOKE_DEFAULT', True, map_max_u=100 * k, map_max_v=100 * k)
    yield 0.4
    yield from click((50, 50, 0))
    yield from click((165, 35, 0))
    if not (ops and ops[-1].bl_idname == "SURFCORE_OT_geometry_mapping"):
        yield from key('RET')
    ok(ops[-1].bl_idname == "SURFCORE_OT_geometry_mapping" and not cos(), "Geometry Mapping of a curve outside the map range: nothing, its options stay", cos())
    yield from option(map_max_u=200 * k)
    ok(len(cos()) == 1, "   a wider map range: the curve is mapped", cos())
