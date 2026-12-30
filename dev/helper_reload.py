# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper: settings, named parts and lines after saving and opening the file; a file without it; nothing of it in the file but settings and names:

    python dev/run_checks.py --both --script dev/helper_reload.py"""
import importlib
import os
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, TREE + "/dev")
import carfront_parts as cf

dh = importlib.import_module(M + ".designhelper")
k = 0.001 / bpy.context.scene.unit_settings.scale_length
bad = 0


def ok(what, good, *info):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, *([] if good else info))


def lines():
    r = dh.update_now(bpy.context.scene)
    return [np.concatenate(b[q]) for g in ("borders", "inner") for b in r[g].values() for q in ("left", "front", "right")] + [np.concatenate(r[q]) for q in ("ble", "upper", "lower", "rear")]


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
cf.build(root, k)
count = len(bpy.data.objects), len(bpy.data.meshes)
h = bpy.context.scene.surfcore_helper
h.side = h.ped = True
h.addition, h.height_tolerance, h.inside, h.normal_pitch, h.spacing = 0.05, 12.5 * k, 90.0 * k, 0.01, 20.0 * k
a = lines()
ok("no object or mesh made for the display", (len(bpy.data.objects), len(bpy.data.meshes)) == count)
path = os.path.join(tempfile.mkdtemp(), "helper.blend")
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.read_homefile(use_empty=True)
ok("another file: off, nothing kept", not dh.on(bpy.context.scene.surfcore_helper) and dh.STATE["result"] is None and not dh.STATE["cache"] and not dh.STATE["memo"])
bpy.ops.wm.open_mainfile(filepath=path)
h = bpy.context.scene.surfcore_helper
ok("settings after opening", h.side and h.ped and abs(h.addition - 0.05) < 1e-6 and abs(h.height_tolerance / k - 12.5) < 1e-3 and abs(h.inside / k - 90) < 1e-3,
   h.addition, h.height_tolerance / k)
ok("the parts keep their names", sorted(o.get(dh.ROLE, "") for o in bpy.data.objects if dh.ROLE in o) == ["BONNET", "BUMPER", "IGNORED", "IGNORED", "SKIN", "SKIN", "WINDSCREEN"])
ok("the lines are worked out by themselves", dh.STATE["dirty"] and bpy.app.timers.is_registered(dh._tick))
b = lines()
e = max(np.abs(x - y).max() if x.shape == y.shape else 1e9 for x, y in zip(a, b)) if len(a) == len(b) else 1e9
ok("the same lines", e < 0.01, e)
print("largest difference", e, "mm;", "all fine" if not bad else f"{bad} FAILED")
