# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the curve tools, file part: Curve & COS Offset, Curve Fillet, Blend Curve, Fit Curve, Curve & COS Trim results
(history) and a curve on surface saved to a .blend in the temp folder and opened again; the keys are there, history follows an
input moved after the reload, Query Edit opens them.

    python dev/run_checks.py --script dev/stress_curves_reload.py      (and --mm; --both is not meaningful: the second pass
                                                                        runs in the file the first one opened)"""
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
ops = bpy.ops.surfcore
ctx = bpy.context


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def cv(name, pts, deg=3):
    return sys.modules[M + ".curveedit"].new_curve(ctx, "STRESS_rl_" + name, sc.curve_from_cvs([tuple(c * k for c in p) for p in pts], deg,
                                                                                             "uniform"))


def made(seen):
    return [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]


def W_(o):
    ce = sys.modules[M + ".curveedit"]
    return ce.world(o) if "sc_curve" in o else root.curve_end_tuple(o, "end")


def ends(o):
    c = W_(o)
    return np.array(sc.curve_eval(c, c[1][c[0]], 0)[0]) / k, np.array(sc.curve_eval(c, c[1][len(c[1]) - c[0] - 1], 0)[0]) / k


try:
    ce, se = sys.modules[M + ".curveedit"], sys.modules[M + ".surfedit"]
    a = cv("a", [(0, 0, 0), (30, 20, 0), (60, -10, 0), (90, 25, 0), (120, 0, 0)])
    ln = cv("line", [(60, -40, 0), (60, 40, 0)], 1)
    names = {}
    for key, op, obs, where, kw in (
            ("offset", ops.curve_offset, [a], None, dict(distance=4 * k, sc_view=(0.0, 0.0, 1.0))),
            ("fillet", ops.curve_fillet, [a, ln], {a.name: tuple(np.array(sc.curve_eval(ce.world(a), 0.4, 0)[0])), ln.name: (60 * k, 20 * k, 0.0)},
             dict(radius=3 * k, sc_view=(0.0, 0.0, 1.0))),
            ("blend", ops.blend_curve, [a, ln], None, {}),
            ("fit", ops.curve_fit, [a], None, dict(spans=2)),
            ("trim", ops.curve_trim, [a, ln], {a.name: (5 * k, 2 * k, 0.0)}, dict(sc_view=(0.0, 0.0, 1.0)))):
        pick(obs, where)
        seen = {o.name for o in bpy.data.objects}
        r = op('EXEC_DEFAULT', **kw)
        new = [o for o in made(seen) if "sc_curve" in o or o.get("sc_blend")]
        names[key] = new[0].name if new else None
    pl = root.create_cage("STRESS_rl_plane", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                              [(x * 100 * k, y * 100 * k + 200 * k, 0.0) for x in (0, 1) for y in (0, 1)], None), [ctx.collection])
    root.rebuild_display(pl)
    uv = [(x, 0.5 + 0.2 * math.sin(6 * x)) for x in np.linspace(0.05, 0.95, 15)]
    c = se._make_cos(ctx, "STRESS_rl_cos", [(u * 100 * k, v * 100 * k + 200 * k, 0.0) for u, v in uv], uv, pl)
    case("Before saving: Offset, Fillet, Blend, Fit, Trim made", all(names.values()), names)
    keys = {n: sorted(q for q in bpy.data.objects[n].keys() if q != "sc_own_name") for n in list(names.values()) + [a.name, c.name] if n}
    shape = {n: ends(bpy.data.objects[n]) for n in names.values() if n}
    path = os.path.join(tempfile.gettempdir(), "stress_curves_reload.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = bpy.context
    ce, st, hi = sys.modules[M + ".curveedit"], sys.modules[M + ".surftools"], sys.modules[M + ".history"]
    keys2 = {n: sorted(q for q in bpy.data.objects[n].keys() if q != "sc_own_name") for n in keys if n in bpy.data.objects}
    case("Reload: the keys of the curves, the history results and the curve on surface are there", keys == keys2, (keys, keys2))
    shape2 = {n: ends(bpy.data.objects[n]) for n in shape}
    off = max(float(np.abs(np.array(shape[n]) - np.array(shape2[n])).max()) for n in shape)
    case("Reload: the results unchanged", off < 1e-9, off)
    # the line moved 5 mm in x after the reload: the fillet, blend and trim follow
    L = bpy.data.objects["STRESS_rl_line"]
    L.location.x += 5 * k
    ctx.view_layer.update()
    st.update_builds_using([L.name])
    tr = bpy.data.objects[names["trim"]]
    e = max(ends(tr), key=lambda p: p[0])
    case("Reload, the line moved 5 mm: the trimmed curve ends at x 65", abs(e[0] - 65) < 1e-5, e)      # (the location is single precision)
    fi = bpy.data.objects[names["fillet"]]
    case("Reload, the line moved: the fillet ends on it", min(abs(p[0] - 65) for p in ends(fi)) < 1e-5, ends(fi))
    bl = bpy.data.objects[names["blend"]]
    WL = ce.world(L)
    d = min(float(np.linalg.norm(np.array(sc.curve_closest(WL, tuple(p * k))[1]) / k - p)) for p in ends(bl))
    case("Reload, the line moved: the blend ends on it", d < 1e-6, d)
    # the curve on surface: the surface moved, it follows
    P = bpy.data.objects["STRESS_rl_plane"]
    P.location.z += 7 * k
    ctx.view_layer.update()
    st.update_builds_using([P.name])
    C = bpy.data.objects["STRESS_rl_cos"]
    z = np.array(ce.world(C)[2])[:, 2] / k
    case("Reload: the curve on surface follows its surface (7 mm up)", np.abs(z - 7).max() < 1e-6, (z.min(), z.max()))
    # Query Edit after the reload
    wrong = G["_qe"]([(bpy.data.objects[names["offset"]], {"distance": 6 * k}), (bpy.data.objects[names["fit"]], {"spans": 3})])
    case("Reload: Query Edit reopens Offset and Fit and changes them in place", not wrong, wrong)
except Exception as e:
    case("reload (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}")
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed")
