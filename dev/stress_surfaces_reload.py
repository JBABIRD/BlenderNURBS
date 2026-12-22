# SPDX-License-Identifier: GPL-3.0-or-later
"""Save + reload of the primary surface tools' histories (Revolve, Skin, Rail, Extrude, Square, Set Planar, Profile along a
periodic circle, Draft, Accelerated Surface, Surface Offset): after reload each input is moved and its result must follow;
Query Edit opens each one again without a new object. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_surfaces_reload.py"""
import os
import sys
import tempfile
import traceback

import bpy
import numpy as np

os.environ["STRESS_ONLY"] = "__none__"          # only the helpers of dev/stress_surfaces.py
os.environ["STRESS_SKIP2"] = "1"
exec(compile(open(os.path.join(TREE, "dev", "stress_surfaces.py"), encoding="utf-8").read(), "stress_surfaces.py", "exec"))
OUT.clear()
se = sys.modules[M + ".surfedit"]


def cos_line(ob, uv, name):
    S = se.sworld(ob)
    a, b = np.array(uv[0], float), np.array(uv[-1], float)
    uv = [tuple(map(float, a + (b - a) * t)) for t in np.linspace(0, 1, 41)]
    return se._make_cos(ctx, "STRESS_" + name, sc.surface_eval(S, uv)[0], uv, ob)


try:
    fam = family()
    A = new("rl_a", fam["deg5"])
    B = new("rl_b", (3, fam["multiknot"][1], [(p[0], p[1] + 60, p[2]) for p in fam["multiknot"][2]], None))
    R = new("rl_rat", fam["rational"])
    g0 = np.array(C_of(A)[2][0]) / k
    gen = new("rl_gen", cv([g0, g0 + (0, 20, 15), g0 + (0, 40, 10), g0 + (0, 60, 0)], 3))
    ring = new("rl_ring", sc.circle_periodic((0.0, 0.0, -100.0), (0.0, 100.0, -100.0), (0.0, 0.0, 1.0), 3, 8))
    prof = new("rl_prof", cv([(-10, 100, -100), (0, 100, -90), (10, 100, -100)], 2))
    circ = new("rl_circ", closed_family()["periodic"])
    sides = [new(f"rl_sq{i}", cv([a, b], 1)) for i, (a, b) in enumerate((((0, 200, 0), (100, 200, 0)), ((100, 200, 0), (100, 260, 0)),
                                                                          ((100, 260, 0), (0, 260, 0)), ((0, 260, 0), (0, 200, 0))))]
    plate = new("rl_plate_c", cv([(0, -200, 0), (100, -200, 10), (200, -200, 0)], 2))
    r, made = call(ops.extrude, [plate], direction="Y", distance=100 * k)
    base = made[0]
    cs = cos_line(base, [(0.2, 0.2), (0.8, 0.6)], "rl_cos")
    runs = {"Skin": (ops.skin, [A, B], {}), "Revolve": (ops.revolve, [R], {"axis_space": "GLOBAL", "rational": True}),
            "Extrude": (ops.extrude, [A], {"direction": "Y", "distance": 20 * k}), "Rail": (ops.rail, [gen, A], {}),
            "Square": (ops.square, sides, {}), "Set Planar": (ops.set_planar, [circ], {}), "Profile": (ops.profile, [prof, ring], {}),
            "Draft": (ops.draft, [B], {"angle": 5.0}), "Accelerated": (ops.accelerated_surface, [cs], {}),
            "Offset": (ops.surface_offset, [base], {})}
    built = {}
    for nm, (op, obs, kw) in runs.items():
        r, made = call(op, obs, **kw)
        case(f"Reload set-up: {nm} built", r == {'FINISHED'} and made, (r, len(made)))
        if made:
            built[nm] = (made[0].name, [o.name for o in obs])
    keys = {n: sorted(bpy.data.objects[n].keys()) for n, _i in built.values()}
    path = os.path.join(tempfile.gettempdir(), "stress_surfaces_reload.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = bpy.context
    keys2 = {n: sorted(bpy.data.objects[n].keys()) for n in keys if n in bpy.data.objects}
    case("Reload: every result with its keys", keys == keys2, [n for n in keys if keys.get(n) != keys2.get(n)])
    # every input moved 7 mm up (the curve on surface: its surface)
    moved = set()
    for nm, (res, ins) in built.items():
        for n in ins:
            if n not in moved and not (nm == "Accelerated"):
                bpy.data.objects[n].location.z += 7 * k
                moved.add(n)
    ctx.view_layer.update()
    st.update_builds_using(sorted(moved))
    for nm, (res, ins) in built.items():
        ob = bpy.data.objects.get(res)
        if ob is None:
            case(f"Reload, inputs moved: {nm} still there", False, res)
            continue
        S = st.surface_world(res)
        if nm in ("Offset", "Accelerated"):
            continue
        first = bpy.data.objects[ins[0]]
        e = off_srf(S, samples(ce.world(first)))
        case(f"Reload, inputs moved 7 mm: {nm} through its first input again", e < 1e-3, e)
    # Offset follows its moved base (the extrusion followed its curve)
    off = bpy.data.objects[built["Offset"][0]]
    bs = bpy.data.objects[built["Offset"][1][0]]
    d = np.array([sc.surface_closest(st.surface_world(bs.name), tuple(map(float, p)))[2] for p in grid(st.surface_world(off.name), 7)[0]]) / k
    zb = float(np.array(st.surface_world(bs.name)[6])[:, 2].min()) / k
    case("Reload: the extrusion followed its curve 7 mm up, the offset follows it (5 mm)", abs(zb - 7) < 1e-6 and float(np.abs(d - 5).max()) < 0.1,
         (zb, float(d.min()), float(d.max())))
    # Query Edit after reload
    for nm, (res, ins) in built.items():
        ob = bpy.data.objects.get(res)
        if ob is None:
            continue
        S0 = np.array(st.surface_world(res)[6])
        pick([ob])
        n0 = len(bpy.data.objects)
        try:
            ok = hist.reopen(ctx, ob)
        except Exception as e:
            ok = f"{type(e).__name__}: {e}"
        ob = bpy.data.objects.get(res)
        S1 = np.array(st.surface_world(res)[6]) if ob is not None else None
        same = S1 is not None and S1.shape == S0.shape and float(np.abs(S1 - S0).max()) < 1e-9
        case(f"Reload, Query Edit {nm}: opens, nothing new, the same surface", ok is True and len(bpy.data.objects) == n0 and same,
             (ok, hist._last.get("refused"), len(bpy.data.objects) - n0, same))
except Exception as e:
    case("reload (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}")
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed")
