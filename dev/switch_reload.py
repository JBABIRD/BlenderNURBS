# SPDX-License-Identifier: GPL-3.0-or-later
"""Switches and Variant Sets (switches.py, variants.py) with undo and redo, copy and paste, save and open, append from another file:

    python dev/run_checks.py --both --window --script dev/switch_reload.py"""
import os
import sys
import tempfile

import bpy

sw, va, cs, P = (sys.modules[M + n] for n in (".switches", ".variants", ".cadshare", ".picking"))
go, k = bpy.ops.surfcore, 0.001 / bpy.context.scene.unit_settings.scale_length


def ok(what, good, *info):
    print("ok  " if good else "FAIL", what, *([] if good else info))


def patch(name, x):
    o = root.create_cage(name, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                [((x + 60 * a) * k, 60 * b * k, 0.0) for a in (0, 1) for b in (0, 1)], None), [bpy.context.scene.collection])
    root.rebuild_display(o)
    return o


def pick(*names):
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    if names:
        P.apply_pick(bpy.context, [bpy.data.objects[n] for n in names], "REPLACE")
    bpy.context.view_layer.update()


def seen():
    """The surfaces whose CV object and display are both in the view, and in renders."""
    bpy.context.view_layer.update()
    return sorted(o.name for o in bpy.context.scene.objects if root.is_surface(o)
                  and all(x.visible_get() and not x.hide_render for x in root.with_display(o)))


def show(switch, state):
    o = bpy.data.objects.get(state)
    go.variant_show(switch=switch, state=state if o is None else o[sw.CHILD])
    bpy.context.view_layer.update()


def view():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    return bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == 'WINDOW'))


def state():
    return [(s.name, [c.name for c in sw.children_of(s)], va.state_name(s, sw.record(s)["show"])) for s in sw.switches(bpy.context.scene)]


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
for i in range(6):
    patch(f"P{i}", 100 * i)
for name, inside in (("V1", ("P0", "P1")), ("V2", ("P2", "P3"))):
    g = cs.new_group(bpy.context, name)
    for n in inside:
        cs._parent(bpy.data.objects[n], g)
root.hide_object(bpy.data.objects["P3"])                        # (hidden by hand inside a version)
pick("P0", "P1", "P2")
go.switch_create()
pick("P4", "P5")
go.switch_create(switch_name="Wheels")
ok("start", seen() == ["P0", "P1", "P4"], seen(), state())

# ---- undo and redo
with view():
    bpy.ops.ed.undo_push(message="start")
    show("Switch", "V2")
    bpy.ops.ed.undo_push(message="V2")
    ok("V2", seen() == ["P2", "P4"], seen())
    go.switch_new_version(switch="Switch")
    ok("New Version", seen() == ["P2#2", "P4"] or seen() == ["P2#2", "P3#2", "P4"], seen(), state())
    print("   ", seen(), state())
    bpy.ops.ed.undo_push(message="V3")
    bpy.ops.ed.undo()
    ok("undo New Version", seen() == ["P2", "P4"] and "V3" not in bpy.data.objects, seen(), state())
    bpy.ops.ed.undo()
    ok("undo V2", seen() == ["P0", "P1", "P4"], seen(), state())
    bpy.ops.ed.redo()
    ok("redo V2", seen() == ["P2", "P4"], seen(), state())
    bpy.ops.ed.redo()
    ok("redo New Version", "P2#2" in seen() and "P2" not in seen(), seen(), state())
    bpy.ops.ed.undo()
    o = bpy.data.objects["P0"]                                  # out of the switch by its parent, and back by an undo
    o.parent.parent = None
    ok("V1 left", seen() == ["P0", "P1", "P2", "P4"], seen(), state())
    bpy.ops.ed.undo_push(message="left")
    bpy.ops.ed.undo()
    ok("undo of leaving", seen() == ["P2", "P4"], seen(), state())
    bpy.ops.ed.redo()
    ok("redo of leaving", seen() == ["P0", "P1", "P2", "P4"], seen(), state())
    bpy.ops.ed.undo()

# ---- save and open, with sets and hotkeys
show("Switch", "V2")
go.variant_set_new()
va.give_key(bpy.context.scene, "SET", 0, "", "Ctrl+Alt+F7")
va.give_key(bpy.context.scene, "STATE", "Switch", bpy.data.objects["V1"][sw.CHILD], "Ctrl+Alt+F8")
root.hide_object(bpy.data.objects["P3"], False)
root.hide_object(bpy.data.objects["P3"])
f = os.path.join(tempfile.mkdtemp(), "switch.blend")
bpy.ops.wm.save_as_mainfile(filepath=f)
va._drop_keys()
bpy.ops.wm.open_mainfile(filepath=f)
ok("opened", seen() == ["P2", "P4"], seen(), state())
va.sync_keys()
ok("keys", va._keys["on"] == ["Ctrl+Alt+F7", "Ctrl+Alt+F8"], va._keys)
show("Switch", "V1")
ok("switched after opening", seen() == ["P0", "P1", "P4"], seen(), state())
show("Wheels", "P5")
go.variant_play(index=0)
ok("the set after opening; P3 stays hidden by hand", seen() == ["P2", "P4"], seen(), state())

# ---- copy and paste
with view():
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    s = bpy.data.objects["Switch"]
    for o in [s, *s.children_recursive]:
        if o.visible_get():
            o.select_set(True)
    bpy.ops.view3d.copybuffer()
    bpy.ops.view3d.pastebuffer(autoselect=True)
print("pasted", seen(), state())
new = [x for x in state() if x[0] not in ("Switch", "Wheels")]
ok("pasted: a switch of its own", len(new) == 1 and len({sw.record(x)["id"] for x in sw.switches(bpy.context.scene)}) == 3, state())
b4 = {n for n, *_ in state()}
now = seen()
show("Switch", "V1")
ok("the pasted one stays when the old one is switched", set(now) - {"P2"} <= set(seen()) and "P0" in seen(), now, seen())

# ---- append into another file (all children come with the collection)
bpy.ops.wm.open_mainfile(filepath=f)
g = bpy.data.objects["Switch"]
c = bpy.data.collections.new("Front")
bpy.context.scene.collection.children.link(c)
front = c.name                                                  # (Front.001 in the second run of --both)
for o in [g, *g.children_recursive]:
    for x in list(o.users_collection):
        x.objects.unlink(o)
    c.objects.link(o)
bpy.context.view_layer.update()
bpy.ops.wm.save_as_mainfile(filepath=f)
bpy.ops.wm.read_factory_settings(use_empty=False) if False else bpy.ops.wm.read_homefile(use_empty=True)
bpy.context.scene.unit_settings.scale_length = 0.001 / k
patch("Own", 900)
with bpy.data.libraries.load(f, link=False) as (src, dst):
    dst.collections = [front]
bpy.context.scene.collection.children.link(dst.collections[0])
ok("appended: one version", seen() in (["Own", "P2"], ["Own", "P2", "P3"]), seen(), state())
print("   ", seen())
show("Switch", "V1")
ok("appended: switched", seen() == ["Own", "P0", "P1"], seen(), state())
va.sync_keys()
ok("appended: its hotkey came along", va._keys["on"] == ["Ctrl+Alt+F8"], va._keys["on"])
