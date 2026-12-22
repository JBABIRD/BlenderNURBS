# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run, file part: a Surface Fillet (inputs trimmed), a Round, a Freeform Blend between closed cylinders and a Bridge Fillet
saved to a .blend in the temp folder and opened again; then inputs move: the results follow (contacts, G1), Query Edit opens them.

    python dev/run_checks.py --both --script dev/stress_fillet_reload.py"""
import json
import os
import tempfile

import bpy
import numpy as np

_src = open(os.path.join(TREE, "dev", "stress_fillets.py"), encoding="utf-8").read()
exec(compile(_src.split("# --------------------------------------------------------------------------- angles")[0], "stress_fillets.py", "exec"))
ed = sys.modules[M + ".edges"]


def g1_on(Fo, A, B, r=None):
    return measure(bpy.data.objects[Fo], bpy.data.objects[A], bpy.data.objects[B], r)


try:
    Fl, W = floor("rl_floor"), wall_at("rl_wall", 70)
    ctx.view_layer.update()
    r, new = fillet(Fl, W, radius=6 * k)
    fil = surfs(new)[0].name
    Fr, Wr = floor("rl_rfloor", x=(0, 150), y=(300, 400)), quad("rl_rwall", [(0, 300, 0), (0, 400, 0), (0, 300, 80), (0, 400, 80)])
    ctx.view_layer.update()
    pick([])
    r2, new2 = run_op(ops.round, radius=5 * k, edges_json=json.dumps([[Fr.name, "U0"]]))
    rnd = surfs(new2)[0].name
    A = srf("rl_cylA", (2, 1, RING, K1, 9, 2, [(40 * x * k, (40 * y + 700) * k, z * k) for x, y in ROUND for z in (0.0, 100.0)],
                        [q for q in RW for _ in range(2)]))
    B = srf("rl_cylB", (2, 1, RING, K1, 9, 2, [(60 * x * k, (60 * y + 700) * k, z * k) for x, y in ROUND for z in (150.0, 250.0)],
                        [q for q in RW for _ in range(2)]))
    ctx.view_layer.update()
    ed.set_picked(ctx.scene, [(A.name, "V1"), (B.name, "V0")])
    pick([A, B])
    r3, new3 = run_op(ops.blend_surface)
    bl = surfs(new3)[0].name
    names = dict(fil=fil, rnd=rnd, bl=bl, Fl=Fl.name, W=W.name, Fr=Fr.name, Wr=Wr.name, A=A.name, B=B.name)
    m0 = {"fil": g1_on(fil, Fl.name, W.name, 6.0), "rnd": g1_on(rnd, Fr.name, Wr.name, 5.0)}
    trims0 = {n: bpy.data.objects[n].get("sc_trim") for n in (Fl.name, W.name, Fr.name, Wr.name)}
    path = os.path.join(tempfile.gettempdir(), "stress_fillet_reload.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = bpy.context
    O = bpy.data.objects
    trims1 = {n: O[n].get("sc_trim") for n in trims0}
    case("Reload: the fillet, round and blend are there with their history, the inputs' trims unchanged",
         all(n in O and ("sc_build" in O[n] or "sc_sblend" in O[n]) and "sc_tool" in O[n] for n in (fil, rnd, bl)) and trims0 == trims1, ({n: sorted(O[n].keys()) for n in (fil, rnd, bl) if n in O}, {n: (str(trims0[n])[:200], str(trims1[n])[:200]) for n in trims0 if trims0[n] != trims1[n]}))
    O[names["W"]].location.x += 5 * k
    O[names["B"]].location.z += 20 * k
    ctx.view_layer.update()
    st.update_builds_using([names["W"], names["B"]])
    ctx.view_layer.update()
    m1 = {"fil": g1_on(fil, names["Fl"], names["W"], 6.0), "rnd": g1_on(rnd, names["Fr"], names["Wr"], 5.0)}
    case("Reload, inputs moved: Surface Fillet (wall moved 5 mm) and Round still on both inputs, G1, radius", good(m1["fil"]) and good(m1["rnd"]), (m0, m1))      # (Round's wall stays: a Round needs the shared edge)
    Fw, Ma, Mb = st.surface_world(bl), st.surface_world(names["A"]), st.surface_world(names["B"])
    cs = []
    for Mo in (Ma, Mb):
        e = min(ed.EDGES, key=lambda e: max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in ed.edge_points(Fw, e, 9)))
        g, ang, _c = sc.face_edge_continuity(Fw, e, Mo, 30)
        cs.append((round(g / k, 5), round(ang, 4)))
    case("Reload, the upper cylinder moved 20 mm: the Freeform Blend still G1 to both", all(g < 0.01 and a_ < 0.1 for g, a_ in cs), cs)
    for key in ("fil", "rnd", "bl"):
        P0 = np.array(st.surface_world(names[key])[6])
        n0 = len(O)
        opened = hi.reopen(ctx, O[names[key]])
        P1 = np.array(st.surface_world(names[key])[6]) if names[key] in O else None
        case(f"Reload: Query Edit opens the {key} unchanged, no new objects", opened and P1 is not None and P1.shape == P0.shape
             and float(np.abs(P1 - P0).max()) / k < 1e-6 and len(O) == n0, (opened, hi._last, len(O) - n0))
    for n in list(names.values()):
        if n in O:
            for ch in list(O[n].children):
                O.remove(ch)
            O.remove(O[n])
    os.remove(path)
except Exception as e:
    case("reload (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}")
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed")
