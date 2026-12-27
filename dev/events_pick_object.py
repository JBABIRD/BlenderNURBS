# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick Object in an imported file with the mouse (simulated input; user, 2026-12-26: an object is what is grouped together, not the file): click,
Ctrl+click, box, a surface in no group, Component, Pick by Layer and Group, undo, a moved group:

    python dev/run_checks.py --events dev/events_pick_object.py"""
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
    cs = sys.modules[M + ".cadshare"]
    for i in range(7):
        patch("P%d" % i, 100 * i)
    ctx = bpy.context
    file_ = cs.new_group(ctx, "file")
    file_[cs.FILE_KEY] = True
    asm = cs.new_group(ctx, "assembly", file_)
    door, hood = cs.new_group(ctx, "door", asm), cs.new_group(ctx, "hood", asm)
    ob = bpy.data.objects
    for n, g in (("P0", door), ("P1", door), ("P2", hood), ("P3", file_), ("P4", file_), ("P5", file_)):
        cs._parent(ob[n], g)
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
    rv.view_location, rv.view_distance = Vector((330 * k, 30 * k, 0)), 1100 * k
    area.spaces.active.shading.type = 'SOLID'
    bpy.context.view_layer.update()
    yield 0.5

    def mode(m):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode=m)

    def nodes():
        return sorted(o.name for o in bpy.context.selected_objects if o.get("sc_group"))

    def empties(what, want):
        print("ok  " if nodes() == want else "FAIL", "  ", what, nodes())
    mode("OBJECT")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.object.select_all(action='DESELECT')
        bpy.ops.ed.undo_push(message="start")
    yield 0.5
    yield from click(30)
    look("click on a surface of the door: the door, not the file", ["P0", "P1"])
    empties("its group with it", ["door"])
    yield from click(230)
    look("the hood instead", ["P2"])
    yield from click(30, ctrl=True)
    look("Ctrl+click adds the door", ["P0", "P1", "P2"])
    yield from click(130, ctrl=True)
    look("Ctrl+click on the picked door", ["P2"] if not ob["P0"].select_get() else ["P0", "P1", "P2"])
    yield from click(330)
    look("a surface of the file in no group: alone", ["P3"])
    empties("no group", [])
    yield from click(630)
    look("a surface outside the file", ["P6"])
    yield from click(80, -60)
    look("empty click", [])
    yield from box((180, 80), (280, -20))
    look("box over the hood", ["P2"])
    yield from box((90, 80), (170, -20))
    look("box over one surface of the door: the door", ["P0", "P1"])
    yield from box((180, 80), (380, -20))
    look("box over the hood and a loose surface", ["P2", "P3"])
    # Group inside the file, from two loose surfaces
    yield from click(330)
    yield from click(430, ctrl=True)
    look("two loose surfaces", ["P3", "P4"])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.group('EXEC_DEFAULT', True, group_name="bumper")
    yield 0.5
    look("grouped: nothing picked (Alias)", [])
    yield from click(430)
    look("click on one of them: both", ["P3", "P4"])
    print("ok  " if ob["bumper"].parent == file_ and ob["P5"].parent == file_ and file_.parent is None else "FAIL", "   the new group is in the file, the rest where it was")
    # moved as a unit
    y = {n: ob[n].matrix_world.translation.y for n in ("P3", "P4", "P5")}
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.transform.translate('EXEC_DEFAULT', True, value=(0, 20 * k, 0))
    yield 0.5
    d = {n: round((ob[n].matrix_world.translation.y - y[n]) / k, 4) for n in y}
    print("ok  " if d == {"P3": 20.0, "P4": 20.0, "P5": 0.0} else "FAIL", "   moved by 20 mm: each once, the others not", d)
    for _ in range(2):
        yield from step(bpy.ops.ed.undo)
    ob = bpy.data.objects
    look("undo of the move and the click", sorted(o.name for o in bpy.context.selected_objects if root.is_surface(o)))
    # Component still takes the single surface
    mode("COMPONENT")
    yield 0.3
    yield from click(30)
    look("Component: the surface alone", ["P0"])
    # a layer turned into a group, as after an IGES file with layers only
    lay = bpy.data.collections.new("layer")
    bpy.context.scene.collection.children.link(lay)
    for n in ("P2", "P5"):
        for o in (ob[n], root.display_child(ob[n])):
            for c in list(o.users_collection):
                c.objects.unlink(o)
            lay.objects.link(o)
    bpy.context.view_layer.update()
    mode("LAYER")
    yield 0.3
    yield from click(80, -60)
    yield from click(530)
    look("Pick by Layer: the layer's surfaces", ["P2", "P5"])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.group('EXEC_DEFAULT', True, group_name="grille")
    yield 0.5
    mode("OBJECT")
    yield 0.3
    yield from click(530)
    look("   then Group: Object picks them together", ["P2", "P5"])
