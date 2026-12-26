# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfaces picked with the mouse (simulated input): click, Ctrl+click, box, box again over picked ones, empty click, Pick Visible, undo and
redo, a pick right after a move and after a deletion. After every step cage and display are picked alike, the active object is a cage, and
exactly the surfaces expected are picked:

    python dev/run_checks.py --events dev/events_picks.py"""
import bpy


def steps():
    import sys
    from mathutils import Quaternion, Vector
    vm = sys.modules[M + ".viewmath"]
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length

    def patch(name, x, z=0.0):
        o = root.create_cage(name, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                    [((x + 60 * a) * k, 60 * b * k, z * k) for a in (0, 1) for b in (0, 1)], None), [bpy.context.scene.collection])
        root.rebuild_display(o)

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def spot(x, y=30.0):
        return vm.location_3d_to_region_2d(region, region.data, Vector((x * k, y * k, 0.0)))

    def click(x, y=30.0, **mods):
        m = spot(x, y)
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.4

    def box(a, b, **mods):
        p, q = spot(*a), spot(*b)
        send('MOUSEMOVE', 'NOTHING', p, **mods)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', p, **mods)
        yield 0.05
        for i in range(1, 7):
            send('MOUSEMOVE', 'NOTHING', p + (q - p) * i / 6, **mods)
            yield 0.05
        send('LEFTMOUSE', 'RELEASE', q, **mods)
        yield 0.5

    def step(op):
        """(Not by simulated Ctrl+Z: after any simulated key the next simulated drag is lost.)"""
        with bpy.context.temp_override(window=win, area=area, region=region):
            op()
        yield 0.5

    def look(what, want):
        out, odd = set(), []
        for o in bpy.context.scene.objects:
            if root.is_surface(o):
                d = root.display_child(o)
                if o.select_get() != d.select_get():
                    odd.append(o.name)
                if o.select_get():
                    out.add(o.name)
        act = bpy.context.view_layer.objects.active
        good = out == set(want) and not odd and (act is None or not act.get("sc_display"))
        print("ok  " if good else "FAIL", what, sorted(out), odd, act and act.name)

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for i in range(4):
        patch("P%d" % i, 100 * i)
    patch("Hidden", 100, -50.0)                                 # under P1, seen from above
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
    rv.view_location, rv.view_distance = Vector((180 * k, 30 * k, 0)), 700 * k
    area.spaces.active.shading.type = 'SOLID'
    bpy.context.view_layer.update()
    yield 0.5
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="OBJECT")
        bpy.ops.object.select_all(action='DESELECT')
        bpy.ops.ed.undo_push(message="start")
    yield 0.5
    look("nothing picked", [])
    yield from click(30)
    look("click", ["P0"])
    yield from click(230)
    look("another click replaces", ["P2"])
    yield from click(330, ctrl=True)
    look("Ctrl+click adds", ["P2", "P3"])
    yield from click(230, ctrl=True)
    a = {o.name for o in bpy.context.selected_objects if root.is_surface(o)}
    look("Ctrl+click on a picked one", a)
    yield from click(80, -60)
    look("empty click", [])
    yield from box((-20, 80), (80, -20))
    look("box over one", ["P0"])
    yield from box((180, 80), (390, -20))
    look("box over two", ["P2", "P3"])
    yield from box((180, 80), (390, -20))
    look("the same box again", ["P2", "P3"])
    yield from box((-20, 80), (390, -20))
    look("box over all", ["P0", "P1", "P2", "P3", "Hidden"])
    yield from step(bpy.ops.ed.undo)
    look("undo", ["P2", "P3"])
    yield from step(bpy.ops.ed.redo)
    look("redo", ["P0", "P1", "P2", "P3", "Hidden"])
    yield from box((90, -30), (270, -70))
    look("box over nothing", [])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="VISIBLE")
    yield 0.4
    yield from box((90, 80), (270, -20))
    yield 1.5                                                   # (the hidden ones are dropped by a timer)
    look("Pick Visible: a box without the hidden one", ["P1", "P2"])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="OBJECT")
    yield 0.4
    bpy.data.objects["P3"].location.y += 100 * k                # moved and picked in one go
    yield from click(330, 130)
    look("click on a moved one", ["P3"])
    for n in ("P0", "Hidden"):                                  # deleted by a script, then a pick before anything is updated
        o = bpy.data.objects[n]
        bpy.data.objects.remove(root.display_child(o))
        bpy.data.objects.remove(o)
    root.display_child(bpy.data.objects["P1"]).select_set(True)
    yield 0.4
    look("display picked right after a deletion", ["P1", "P3"])
    yield from click(230)
    look("click after it", ["P2"])
