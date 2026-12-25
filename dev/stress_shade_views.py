# SPDX-License-Identifier: GPL-3.0-or-later
"""Every diagnostic shade switched off gives the views their own look back: at once, after a reload of the file, and views opened
since. python dev/run_checks.py --script dev/stress_shade_views.py"""
import json
import os
import sys
import tempfile

import bpy

M = "bl_ext.user_default.surfcore_surfacing"
root = sys.modules[M]
bad = []


def check(what, ok, info=""):
    print("PASS" if ok else "FAIL", what, "" if ok else info, flush=True)
    if not ok:
        bad.append(what)


def views():
    return [a.spaces.active.shading for w in bpy.context.window_manager.windows for a in w.screen.areas if a.type == 'VIEW_3D']


OWN = [('SOLID', 'OBJECT', 'STUDIO'), ('SOLID', 'SINGLE', 'MATCAP'), ('WIREFRAME', None, None)]


def look(sh):
    return (sh.type, sh.color_type, sh.light) if sh.type == 'SOLID' else (sh.type, None, None)


def start():
    """A file of one surface with three 3D views, each with a look of its own."""
    bpy.ops.wm.read_homefile(use_empty=True)
    areas = list(bpy.context.window_manager.windows[0].screen.areas)
    for a in areas[:3]:
        a.type = 'VIEW_3D'
    for a in areas[3:]:
        a.type = 'OUTLINER'
    K = [0.0, 0.0, 1.0, 1.0]
    names = []
    for i in range(2):
        S = (1, 1, K, K, 2, 2, [(x, y, i * 0.3 + 0.1 * x * y) for x in (0.0, 1.0) for y in (0.0, 1.0)], None)
        ob = root.create_cage(f"V{i}", S, [bpy.context.scene.collection])
        root.rebuild_display(ob)
        names.append(ob.name)
    for sh, (t, c, l) in zip(views(), OWN):
        sh.type = 'SOLID'
        if c:
            sh.color_type, sh.light = c, l
        sh.type = t
    return names


def switch(p, on, names):
    sc = bpy.context.scene
    if on and p == "surfcore_devmap":
        sys.modules[M + ".devmap"].show(sc, names[:1], names[1:])
        return
    if on and p == "surfcore_contact":
        sc.surfcore_contact_set = json.dumps(names)
    setattr(sc, p, on)


path = os.path.join(tempfile.mkdtemp(), "shade.blend")
for p in root.DIAG_SHADES:
    names = start()
    want = [look(s) for s in views()]
    if len(want) < 3:
        check(f"{p}: three views", False, want)
        continue
    switch(p, True, names)
    during = [look(s) for s in views()]
    switch(p, False, names)
    check(f"{p}: off at once", [look(s) for s in views()] == want, (want, during, [look(s) for s in views()]))
    switch(p, True, names)
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    switch(p, False, names)
    check(f"{p}: off after a reload", [look(s) for s in views()] == want, (want, during, [look(s) for s in views()]))
    names = start()
    want = [look(s) for s in views()]
    switch(p, True, names)
    more = next((a for a in bpy.context.window_manager.windows[0].screen.areas if a.type != 'VIEW_3D'), None)
    if more is not None and during[0] != want[0]:       # a view opened since, with the shade's look
        more.type = 'VIEW_3D'
        sh = more.spaces.active.shading
        sh.type = during[0][0]
        if during[0][1]:
            sh.color_type, sh.light = during[0][1:]
        switch(p, False, names)
        check(f"{p}: off with a view opened since", [look(s) for s in views()][:3] == want and views()[3].type == want[0][0]
              and (during[0][1] is None or look(views()[3]) == want[0]),
              (want, during, [look(s) for s in views()]))
print(f"STRESS {'FAILED ' + str(len(bad)) if bad else 'all passed'}")
