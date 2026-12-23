# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run: the smoke checks of the fillet and blend tools again with every part (and every length option) made STRESS_SCALE
times larger or smaller (default 0.01 and 100: parts of about 1 mm and of 10 m). The checks measure in mm / k, so the ones that do
not count spans within Alias' fixed 0.01 mm tolerance should still pass. Not a smoke check:

    python dev/run_checks.py --script dev/stress_fillet_scale.py
    (STRESS_SCALE=0.001,1000 to choose; STRESS_CHECKS=t_a,t_b to choose the checks)

Prints STRESS PASS / FAIL per check and scale, and what each scale left behind; STRESS_LOG=file: each check as it starts and ends
(run_checks.py prints only when Blender has quit)."""
import os
import time

import bpy

CHECKS = ("t_bridge_fillet t_symmetric_fillet t_symmetric_fillet_line t_round_options t_freeform_blend_alias t_profile_blend "
          "t_profile_blend_two t_multi_blend t_multi_blend_three t_multi_blend_five t_multi_blend_sides t_ball_corner_alias "
          "t_ball_corner_shapes t_corner_blend_alias t_corner_blend_four_alias t_fillet_flange_alias t_tube_flange_alias "
          "t_tubular_offset_alias t_tubular_offset_groove t_panel_gap t_panel_gap_alias t_stitch_seam_alias t_stitch_seam_types "
          "t_chamfer_crown_alias t_fillet_curved_alias t_fillet_trimmed_input t_fillet_retrim t_fillet_again t_fillet_trim_types").split()
if os.environ.get("STRESS_CHECKS"):
    CHECKS = os.environ["STRESS_CHECKS"].split(",")
SCALES = [float(x) for x in os.environ.get("STRESS_SCALE", "0.01,100").split(",")]

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k0 = G["k"]


def note(text):
    if os.environ.get("STRESS_LOG"):
        with open(os.environ["STRESS_LOG"], "a", encoding="utf-8") as f_:
            f_.write(text + "\n")


for f in SCALES:
    G["k"] = k0 * f
    before = {o.name for o in bpy.data.objects}
    for name in CHECKS:
        fn = G.get(name)
        if fn is None:
            print(f"STRESS FAIL x{f} {name}: no such check")
            continue
        n0 = len(G["results"])
        t = time.time()
        note(f"x{f} {name} start")
        G["run"](name, fn)
        for n_, ok_, i_ in G["results"][n0:]:
            print(("STRESS PASS " if ok_ else "STRESS FAIL ") + f"x{f} {name}: {n_}" + ("" if ok_ else f"  [{str(i_)[:900]}]"))
        print(f"STRESS TIME x{f} {name} {time.time() - t:.1f} s")
        note(f"x{f} {name} {time.time() - t:.1f} s")
    left = sorted(o.name for o in bpy.data.objects if o.name not in before)
    print(f"STRESS x{f}: left behind {len(left)}: {left[:40]}")
    for o in [o for o in bpy.data.objects if o.name not in before]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass
G["k"] = k0
res = G["results"]
print(f"STRESS {sum(o for _n, o, _i in res)} passed, {sum(not o for _n, o, _i in res)} failed")
