# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run, file part: Contour and Highlights curves (history), an Angular Deviation locator, a Duplicate Object instance, a
comment, a Cross Section Editor group saved to a .blend in the temp folder and opened again; the keys are there and still work.

    python dev/run_checks.py --both --script dev/stress_evaluate_reload.py"""
import json
import math
import os
import sys
import tempfile
import traceback

import bpy
import numpy as np

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick = G["k"], G["pick"]
OUT = []


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


ops = bpy.ops.surfcore
K1 = [0.0, 0.0, 1.0, 1.0]
ctx = bpy.context


def srf(name, pts):
    ob = root.create_cage("STRESS_rl_" + name, (1, 1, K1, K1, 2, 2, [tuple(c * k for c in p) for p in pts], None), [ctx.collection])
    root.rebuild_display(ob)
    return ob


try:
    a = srf("a", [(0, 0, 0), (0, 100, 0), (100, 0, 0), (100, 100, 0)])
    b = srf("b", [(110, 0, 0), (110, 100, 0), (210, 0, 17.6327), (210, 100, 17.6327)])
    r, rows = G["_eval_cos"](ops.contour, [a], origin=(30 * k, 0, 0), normal=(1, 0, 0))
    r2, rows2 = G["_eval_cos"](ops.highlights, [a], origin=(70 * k, 0, 100 * k), direction=(0, 1, 0))
    cont, hil = rows[0][0].name, rows2[0][0].name
    pick([])
    sys.modules[M + ".edges"].set_picked(ctx.scene, [(a.name, "U1"), (b.name, "U0")])
    seen = {o.name for o in bpy.data.objects}
    ops.angular_deviation('EXEC_DEFAULT')
    loc = [o.name for o in bpy.data.objects if o.name not in seen and "sc_locator" in o][0]
    pick([b])
    seen = {o.name for o in bpy.data.objects}
    ops.duplicate_object('EXEC_DEFAULT', geometry_type="INSTANCE", translation=(0, 300 * k, 0))
    inst = [o.name for o in bpy.data.objects if o.name not in seen and o.get("sc_instance")][0]
    pick([a])
    ops.edit_comment('EXEC_DEFAULT', comment="saved comment")
    xs = ctx.scene.surfcore_xsec
    xs.groups.clear()
    ops.cross_section_editor('EXEC_DEFAULT')
    xs.index = 0
    ops.xsec_apply('EXEC_DEFAULT')
    keys = {n: sorted(bpy.data.objects[n].keys()) for n in (a.name, cont, hil, loc, inst)}
    v0 = json.loads(bpy.data.objects[loc]["sc_locator"])["value"]["max"]
    path = os.path.join(tempfile.gettempdir(), "stress_reload.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = bpy.context
    keys2 = {n: sorted(bpy.data.objects[n].keys()) for n in keys if n in bpy.data.objects}
    case("Reload: the keys of the surface, Contour / Highlights curves, the locator and the instance are there", keys == keys2, (keys, keys2))
    a, b = bpy.data.objects[a.name if False else "STRESS_rl_a"], bpy.data.objects["STRESS_rl_b"]
    case("Reload: the comment", a.get("sc_comment") == "saved comment", a.get("sc_comment"))
    xs = ctx.scene.surfcore_xsec
    X = sys.modules[M + ".xsections"]
    case("Reload: the Cross Section Editor group with the surface", len(xs.groups) == 3 and a.name in [n for n, _k, _p in X.sections(xs.groups[0])],
         [(g.name, len(g.objects)) for g in xs.groups])
    # the surface moved after reload: the curves and the locator follow
    a.location.x += 10 * k
    ctx.view_layer.update()
    sys.modules[M + ".surftools"].update_builds_using([a.name])
    sys.modules[M + ".measure"].update_locators(ctx, [a.name])
    se = sys.modules[M + ".surfedit"]
    xc = float(G["_eval_look"](se, bpy.data.objects[cont])[2][:, 0].mean()) / k
    xh = float(G["_eval_look"](se, bpy.data.objects[hil])[2][:, 0].mean()) / k
    case("Reload, the surface moved 10 mm: the Contour stays at x 30, the Highlights line at x 70", abs(xc - 30) < 1e-4 and abs(xh - 70) < 1e-4, (xc, xh))
    # b turned about its edge: the locator follows
    from mathutils import Matrix, Vector
    p = Vector((110 * k, 0, 0))
    b.matrix_world = Matrix.Translation(p) @ Matrix.Rotation(math.radians(5), 4, Vector((0, -1, 0))) @ Matrix.Translation(-p) @ b.matrix_world
    ctx.view_layer.update()
    sys.modules[M + ".measure"].update_locators(ctx, [b.name])
    v1 = json.loads(bpy.data.objects[loc]["sc_locator"])["value"]["max"]
    case("Reload: the Angular Deviation locator follows (10 -> 15 degrees)", abs(v0 - 10) < 1e-3 and abs(v1 - 15) < 1e-3, (v0, v1))
    mt = sys.modules[M + ".menutools"]
    io = bpy.data.objects[inst]
    shown = mt.shown_by(io)
    case("Reload: the instance still shows the original's display", shown is not None and shown.parent == b, shown and shown.name)
    cp = mt.expand_copy_instance(io)
    S = sys.modules[M + ".surfedit"].sworld(cp) if cp is not None else None
    ys = S and sorted({round(p_[1] / k, 4) for p_ in S[6]})     # (the instance's matrix is single precision: 1e-5 mm)
    case("Reload: the instance expanded is a surface 300 mm along Y from the original", ys == [300.0, 400.0], ys)
except Exception as e:
    case("reload (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}")
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed")
