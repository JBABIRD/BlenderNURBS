# SPDX-License-Identifier: GPL-3.0-or-later
"""Unify Object Normals: a turned object after saving and opening the file (geometry, side shown, display, trims, history, the tool again):

    python dev/run_checks.py --both --script dev/unify_reload.py"""
import importlib
import json
import os
import tempfile

import bpy
import numpy as np

uo, vis, se, st, cs, on = (importlib.import_module(M + "." + n) for n in ("unifyobject", "visual", "surfedit", "surftools", "cadshare", "orient"))
k = 0.001 / bpy.context.scene.unit_settings.scale_length
MIDDLE = np.array([50.0, 30.0, 20.0])


def ok(what, good, *info):
    print("ok  " if good else "FAIL", what, *([] if good else info))


def face(name, p, a, b, back, group, loops=None):
    p, a, b = (np.array(x, float) * k for x in (p, a, b))
    net = np.array([[p, p + b], [p + a, p + a + b]])
    if back:
        net = net[::-1]
        loops = loops and [[[1.0 - u, v] for u, v in lp] for lp in loops]
    o = root.create_cage(name, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, [tuple(q) for q in net.reshape(-1, 3)], None), [bpy.context.scene.collection])
    if loops:
        o["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(o)
    o.parent = group


def pick(name):
    bpy.ops.object.select_all(action='DESELECT')
    o = bpy.data.objects[name]
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.context.view_layer.update()
    root.remember_selection(bpy.context.view_layer)


def state():
    """Of each surface: its CVs, the flag, the trim, and the evaluated display (points, winding, shading normals)."""
    bpy.context.view_layer.update()
    out = {}
    for o in sorted((o for o in bpy.data.objects if root.is_surface(o) and not o.get("sc_display")), key=lambda o: o.name):
        me = root.display_child(o).evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        out[o.name] = (np.array(se.sworld(o)[6]) / k, bool(vis.opposite(o)), o.get("sc_trim"), np.array([v.co[:] for v in me.vertices]) / k,
                       np.array([p.normal[:] for p in me.polygons]), np.array([n.vector[:] for n in me.corner_normals]))
    return out


def same(a, b):
    return a.keys() == b.keys() and all(x[1:3] == y[1:3] and all(x[i].shape == y[i].shape and np.abs(x[i] - y[i]).max() < 1e-3 for i in (0, 3, 4, 5))
                                        for x, y in zip(a.values(), b.values()))


def outside(s):
    """How many faces of the box show their front (shading and winding) to the outside / to the inside."""
    n = [0, 0]
    for name, (_cv, _flag, _trim, P, W, S) in s.items():
        if name.startswith("Face"):
            way = P.mean(axis=0) - MIDDLE
            n[0] += (W @ way > 0).all() and (S @ way > 0).all()
            n[1] += (W @ way < 0).all() and (S @ way < 0).all()
    return tuple(n)


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
g = bpy.data.objects.new("Part", None)
bpy.context.scene.collection.objects.link(g)
g[cs.GROUP_KEY] = True
x, y, z = np.diag([100.0, 60.0, 40.0])
hole = [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], [[0.3, 0.3], [0.3, 0.6], [0.6, 0.6], [0.6, 0.3]]]
for i, (p, a, b, back) in enumerate(((z, x, y, True), (0 * x, y, x, False), (0 * x, z, y, True), (x, y, z, True), (0 * x, x, z, False), (y, z, x, True))):
    face(f"Face{i}", p, a, b, back, g, hole if i == 0 else None)
pick("Face3")
bpy.ops.surfcore.surface_offset(distance=5 * k)          # (Face3 has to turn and keeps its geometry: something is built from it)
off = next(o.name for o in bpy.data.objects if "sc_build" in o)
pick("Face1")
bpy.ops.surfcore.unify_object()
was = state()
ok("before: all six outside, the face with an offset only shown from the other side", outside(was) == (6, 0) and [n for n in was if was[n][1]] == ["Face3"],
   outside(was), [n for n in was if was[n][1]])

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    f = os.path.join(tmp, "t.blend")

    def reopen():
        bpy.ops.wm.save_as_mainfile(filepath=f)
        bpy.ops.wm.open_mainfile(filepath=f)
        root.remember_selection(bpy.context.view_layer)
    for turn in (1, 2):
        reopen()
        now = state()
        ok(f"opened again ({turn}): geometry, flags, trims and displays as saved", same(was, now), outside(now))
        ok("   no sides shown, nothing remembered of the last run", on._shade["handle"] is None and uo._last["state"] is None and uo._shown["names"] is None,
           uo._last["state"], uo._shown["names"])
        if turn == 1:
            pick("Face1")
            bpy.ops.surfcore.unify_object()
            ok("   the tool in the opened file: nothing to turn, not the other side", same(was, state()), outside(state()))
    for n in ("Face0", "Face3"):
        root.rebuild_display(bpy.data.objects[n])
    ok("   displays built again: the same", same(was, state()))
    net = was[off][0]
    st.update_builds_using(["Face3"], force=True)
    ok("   the offset built again: the same", np.abs(state()[off][0] - net).max() < 1e-3 and "sc_build" in bpy.data.objects[off])
    pick("Face1")
    bpy.ops.surfcore.unify_object(flip_all=True)
    was = state()
    ok("Flip All: all six inside", outside(was) == (0, 6), outside(was))
    reopen()
    now = state()
    ok("   opened again: still inside", same(was, now) and outside(now) == (0, 6), outside(now))
    pick("Face1")
    bpy.ops.surfcore.unify_object()
    ok("   the tool: outside again", outside(state()) == (6, 0), outside(state()))
