# SPDX-License-Identifier: GPL-3.0-or-later
"""Import Alias Marking Menus with simulated input: the file browser, the dialog with the sets, Import, then the menu itself:
python dev/run_checks.py --events dev/events_mm_alias.py (SHOT=folder keeps pictures; PROFILE=file: another profile than the made-up one)"""
import json
import os
import tempfile

import bpy


def steps():
    import sys
    ma, me, mm = (sys.modules[M + "." + n] for n in ("mmalias", "mmedit", "mmenus"))
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)
    tmp, shots = tempfile.mkdtemp(), os.environ.get("SHOT")
    path = os.environ.get("PROFILE")
    if not path:
        it = lambda cmd, title: {"__type__": "layout.menuitem", "instanceOf": cmd, "title": title}
        menu = lambda n, names: {"__type__": "layout.menu", "__name__": n, "__children__": [it(c, t) for c, t in names]}
        path = os.path.join(tmp, "User Profile.json")
        sets = [{"__type__": "layout.menulevel", "__name__": n, "title": t, "MmLeft": "L", "MmMiddle": "M", "MmRight": "R", "__children__": [
            menu("L", first), menu("M", [("Move", "Move")]), menu("R", [("TglShade", "Shade")])]}
            for n, t, first in (("Default_MMenus", "Default Marking Menus", [("Nothing", "Pick Nothing")]),
                                ("Anna", "Anna Class A", [("Nothing", "Nothing"), ("CV", "CVs"), ("TglModel", "Model"), ("Hull", "Hulls")]))]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"__children__": [{"__name__": "Workspaces", "active_workspace": "A", "__children__": [
                {"__name__": "A", "Name": "Class A", "__children__": [{"__name__": "Config", "MarkingMenu": "Anna"}]}]}, {"__children__": sets}]}, f)
    sets, active = ma.read_sets(path)
    want = [i and i["label"] for i in ma.items_of(ma.pick_set(sets, active))["left"][0]]
    me._path_override[0] = os.path.join(tmp, "marking_menus.json")
    wm = bpy.context.window_manager
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    cx, cy = region.x + region.width // 2, region.y + region.height // 2

    def shot(name):
        if shots:
            with bpy.context.temp_override(window=win):
                bpy.ops.screen.screenshot(filepath=os.path.join(shots, name + ".png"))

    def key(kind, value='PRESS', **mods):
        win.event_simulate(type=kind, value=value, x=cx, y=cy, **mods)
    key('MOUSEMOVE', 'NOTHING')
    yield 0.3
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.mm_import_alias('INVOKE_DEFAULT', filepath=path)
    yield 1.5
    browser = [(w, a) for w in wm.windows for a in w.screen.areas if a.type == 'FILE_BROWSER']
    ok(len(browser) == 1, "the file browser opens")
    w, a = browser[0]
    ok(os.path.basename(path) == a.spaces.active.params.filename, "at the profile", a.spaces.active.params.filename)
    with bpy.context.temp_override(window=w, area=a, region=next(r for r in a.regions if r.type == 'WINDOW')):
        bpy.ops.file.execute()
    yield 1.5
    shot("dialog")
    ok(not os.path.isfile(me.personal_path()), "nothing is written before Import is pressed")
    key('RET')
    yield 0.1
    key('RET', 'RELEASE')
    yield 0.8
    ok(os.path.isfile(me.personal_path()), "Import writes the personal marking menus")
    ok([i and i["label"] for i in mm.current_layout()["left"][0]] == want, "the workspace's set was preselected", want)
    shot("after")
    for button, name in (('LEFTMOUSE', "left"), ('RIGHTMOUSE', "right")):
        key('MOUSEMOVE', 'NOTHING')
        yield 0.2
        key(button, shift=True, ctrl=True)
        yield 0.8
        shot("menu_" + name)
        key(button, 'RELEASE')
        yield 0.2
        key('ESC')
        yield 0.1
        key('ESC', 'RELEASE')
        yield 0.3
    me._path_override[0] = None
    me._changed()
