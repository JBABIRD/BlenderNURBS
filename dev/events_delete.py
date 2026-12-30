# SPDX-License-Identifier: GPL-3.0-or-later
"""Delete for many picked objects (delpicked.py) against Blender's own Delete, on a file with histories, a shell, mirror pictures, a switch, hidden
objects, an object in two scenes, a fake user, a shared mesh: the whole file is the same afterwards, after undo and after redo; X (with its
question), Del, Shift+X; small picks and linked objects stay Blender's. Then the time for a tray with NX x NY bosses:

    python dev/run_checks.py --events dev/events_delete.py        (BIG="11x9,22x20,30x28": 605, 2650 and 5050 surfaces, with the times of each step)"""
import hashlib
import json
import os
import sys
import time

import bpy


def steps():
    sys.path.insert(0, os.path.join(os.environ["SC_TREE"], "dev"))
    import bside_parts as bp
    dp = sys.modules[M + ".delpicked"]
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length

    def ok(good, what, info=""):
        print("ok  " if good else "FAIL", what, "" if good else info, flush=True)

    def view(op, *args, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*args, **kw)

    def key(kind, **mods):
        m = dict(x=region.x + region.width // 2, y=region.y + region.height // 2, **mods)
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', **m)
        win.event_simulate(type=kind, value='PRESS', **m)
        win.event_simulate(type=kind, value='RELEASE', **m)

    def plain(v):
        if hasattr(v, "to_dict"):
            return repr(v.to_dict())
        return repr(v.to_list() if hasattr(v, "to_list") else v)

    def props(d):
        return {n: plain(d[n]) for n in sorted(d.keys())}

    def dump():
        """Everything in the file that a deletion can touch."""
        vl = bpy.context.view_layer
        out = {}
        for o in bpy.data.objects:
            here = o.name in vl.objects
            m = o.data.vertices if o.type == 'MESH' else ()
            out["object " + o.name] = (o.users, o.use_fake_user, o.parent and o.parent.name, o.data and o.data.name, [c.name for c in o.users_collection],
                                       here and (o.select_get(), o.hide_get(), o.visible_get()), o.hide_viewport, o.hide_render, o.hide_select, props(o),
                                       [(x.name, x.type, x.show_viewport) for x in o.modifiers], [s.material and s.material.name for s in o.material_slots],
                                       [round(x, 9) for r in o.matrix_world for x in r], len(m))
        for c in bpy.data.collections:
            out["collection " + c.name] = (c.users, [o.name for o in c.objects], [x.name for x in c.children], props(c))
        for s in bpy.data.scenes:
            act = s.view_layers[0].objects.active
            out["scene " + s.name] = ([o.name for o in s.collection.objects], act and act.name,
                                      {n: v for n, v in props(s).items() if "time" not in n})
        for n in ("meshes", "materials", "node_groups", "texts", "images"):
            out[n] = sorted((x.name, x.users) for x in getattr(bpy.data, n))
        for me in bpy.data.meshes:
            co = [0.0] * (3 * len(me.vertices))
            me.vertices.foreach_get("co", co)
            out["mesh " + me.name] = hashlib.sha1(repr([round(x, 9) for x in co]).encode()).hexdigest()
        return json.loads(json.dumps(out))

    def differ(a, b):
        return [(n, a.get(n), b.get(n)) for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)][:3]

    def pick(names):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        for n in names:
            for o in (bpy.data.objects[n], root.display_child(bpy.data.objects[n])):
                if o is not None:
                    o.select_set(True)
        bpy.context.view_layer.objects.active = bpy.data.objects[names[0]] if names else None
        root.remember_selection(bpy.context.view_layer)

    def wipe():
        bpy.data.batch_remove([*bpy.data.objects, *[s for s in bpy.data.scenes if s != bpy.context.scene]])
        bpy.data.batch_remove(list(bpy.data.meshes))

    # ---- a file with everything a deletion can touch
    wipe()
    S = bpy.ops.surfcore
    want, g = bp.make(root, bpy, bp.tray(ribs=8, bosses=[(60, 40), (140, 80)], holes=[(100, 40, 6.0)]), "tray", k)
    names, group = list(want), g.name
    yield 0.5
    pick(names[:3])
    view(S.surface_offset, 'EXEC_DEFAULT', distance=5 * k)                      # built from surfaces that go
    yield 0.5
    built = [o.name for o in bpy.data.objects if root.is_surface(o) and o.name not in want]
    pick(built[:1])
    view(S.surface_offset, 'EXEC_DEFAULT', distance=5 * k)                      # ... and a second step on it
    yield 0.5
    pick(names[4:7])
    view(S.mirror_display)
    yield 0.5
    want2, g2 = bp.make(root, bpy, bp.placed(bp.tray(ribs=1), (300, 0, 0)), "other", k)
    names2, group2 = list(want2), g2.name
    pick(names2)
    print("    shell", view(S.shell_stitch, 'EXEC_DEFAULT', keep_originals=False))
    yield 0.5
    want3, g3 = bp.make(root, bpy, bp.placed(bp.tray(ribs=1), (600, 0, 0)), "third", k)
    names3 = list(want3)
    pick(names3[:4])
    print("    switch", view(S.switch_create, switch_name="Versions"))
    yield 0.5
    two = bpy.data.scenes.new("Second")
    for n in names[8:10]:                                                       # in two scenes
        two.collection.objects.link(bpy.data.objects[n])
        two.collection.objects.link(root.display_child(bpy.data.objects[n]))
    bpy.data.objects[names[11]].use_fake_user = True
    twin = bpy.data.objects.new("twin", bpy.data.objects[names[12]].data)       # a shared mesh
    bpy.context.scene.collection.objects.link(twin)
    aim = bpy.data.objects.new("aim", None)                                     # points at one that goes
    bpy.context.scene.collection.objects.link(aim)
    aim.constraints.new('COPY_LOCATION').target = bpy.data.objects[names[13]]
    child = bpy.data.objects.new("child", None)                                 # hangs on one that goes
    bpy.context.scene.collection.objects.link(child)
    child.parent = bpy.data.objects[names[14]]
    sys.modules[M].hide_object(bpy.data.objects[names[15]], True)
    yield 0.5
    gone = [n for n in names if n != names[15]] + [n for n in names2 if n in bpy.data.objects]
    print("    ", len(bpy.data.objects), "objects,", len(gone), "surfaces to go,", len(built), "built from them, history on",
          [o.name for o in bpy.data.objects if "sc_build" in o])
    for what, some in (("all of it, the group too", gone + [group]), ("a part of it", gone[2:]), ("everything visible", None)):
        if some is None:
            view(bpy.ops.object.select_all, action='SELECT')
        else:
            pick(some)
        yield 0.5
        view(bpy.ops.ed.undo_push, message="before")
        n = len(view(lambda: bpy.context.selected_objects))
        fast = len(dp.together(view(lambda: bpy.context.selected_objects)))
        got = {}
        for way, op in (("Blender's", bpy.ops.object.delete), ("Surfcore's", S.delete_picked)):
            for everywhere in (False, True):
                was = dump()
                view(op, 'EXEC_DEFAULT', True, use_global=everywhere)
                yield 0.7
                after = dump()
                got[way, everywhere] = after
                view(bpy.ops.ed.undo)
                yield 0.7
                back = dump()
                view(bpy.ops.ed.redo)
                yield 0.7
                again = dump()
                view(bpy.ops.ed.undo)
                yield 0.7
                if way == "Surfcore's":
                    d = differ(got["Blender's", everywhere], after)
                    ok(not d and after != was, f"{what} ({n} picked, {fast} together, Delete Global {everywhere}): the file as after Blender's Delete", d)
                    ok(back == got["undo", everywhere], "   one undo: as after Blender's", differ(got["undo", everywhere], back))
                    ok(again == got["redo", everywhere], "   redo: as after Blender's", differ(got["redo", everywhere], again))
                else:
                    got["undo", everywhere], got["redo", everywhere] = back, again
    # ---- keys
    def objects():
        return set(bpy.data.objects.keys())

    def last():
        ops = bpy.context.window_manager.operators
        return ops[-1].bl_idname if len(ops) else ""
    for kind, mods, asks in (('DEL', {}, False), ('X', {}, True), ('X', {"shift": True}, None)):
        pick(gone)
        yield 0.5
        view(bpy.ops.ed.undo_push, message="before")
        was = objects()
        key(kind, **mods)
        yield 1.0
        asked = objects() == was
        if asked:
            key('RET')
            yield 1.0
        ok(len(objects()) < len(was) and last() == "SURFCORE_OT_delete_picked" and asks in (asked, None), f"{kind} {mods or ''}: deleted{' after the question' if asked else ''}",
           (len(was), len(objects()), last(), asked))
        view(bpy.ops.ed.undo)
        yield 0.7
        ok(objects() == was, "   one undo", len(objects()))
    pick(gone)
    yield 0.5
    was = objects()
    key('X')
    yield 1.0
    key('ESC')
    yield 0.7
    ok(objects() == was, "X, then Esc: nothing deleted")
    pick(gone[:3])
    yield 0.5
    view(bpy.ops.ed.undo_push, message="before")
    key('DEL')
    yield 1.0
    ok(not set(gone[:3]) & objects() and last() == "OBJECT_OT_delete", "three surfaces: Blender's Delete", last())
    view(bpy.ops.ed.undo)
    yield 0.7
    # ---- large parts
    for size in filter(None, os.environ.get("BIG", "").split(",")):
        nx, ny = map(int, size.split("x"))
        for way, op in (("Surfcore's", S.delete_picked), ("Blender's", bpy.ops.object.delete)):
            wipe()
            want, g = bp.make(root, bpy, bp.tray(size=(60.0 * nx, 40.0 * ny), ribs=40, bosses=[(37 + 60 * i, 20 + 40 * j) for i in range(nx) for j in range(ny)]),
                              "big", k)
            yield 1.0
            side = [n for n, s in want.items() if s != "A"]
            view(S.pick_bside_from, 'EXEC_DEFAULT', True, surface=next(n for n in side if want[n] == "B"))
            yield 1.0
            took = []
            for f in ((lambda: view(op, 'EXEC_DEFAULT', True)), (lambda: view(bpy.ops.ed.undo)), (lambda: view(bpy.ops.ed.redo)), (lambda: view(bpy.ops.ed.undo))):
                t = time.time()
                f()
                took.append(time.time() - t)
                took.append(sum(1 for o in bpy.data.objects if root.is_surface(o)))
                yield 1.0
            n, m = len(want), len(want) - len(side)
            back = [x for x in side if not (bpy.data.objects[x].select_get() and root.display_child(bpy.data.objects[x]).select_get())]
            ok(took[1::2] == [m, n, m, n] and not back, f"{n} surfaces, {len(side)} deleted, {way}: delete {took[0]:.2f} s, undo {took[2]:.2f}, redo {took[4]:.2f}",
               (took[1::2], back[:3]))
