# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Align (surfaces, G0 / G1 / G2) on hard inputs: degree 3 / 7 / 1 slaves and masters, a rational master, a
master with a double knot, 0.01 mm and 10 m parts, a slave moved / turned / scaled in a group; the gap and the angle between
the normals measured along the joint. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_edit_align.py
"""
import math
import os
import sys
import traceback

import bpy
import numpy as np
from mathutils import Matrix

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx = G["k"], G["pick"], bpy.context
se = sys.modules[M + ".surfedit"]
OUT = []
before = {o.name for o in bpy.data.objects}


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def srf(name, S, scale=1.0):
    S = (*S[:6], [tuple(float(c) * k * scale for c in p) for p in S[6]], S[7])
    ob = root.create_cage("STRESSA_" + name, S, [ctx.collection])
    root.rebuild_display(ob)
    return ob


def plate(du, x0, x1, iu=(), iv=(), f=lambda u, v: 0.0):
    return G["_sw_plate"](lambda u, v: (x0 + (x1 - x0) * u, 80 * v, f(u, v)), du, du, iu, iv)


def rational_master():
    """A quarter cylinder (degree 2 rational in U) from (60, z 40) down to its U1 edge, the line x 100, z 0 (tangent straight down)."""
    w = math.sqrt(0.5)
    P = [(x, y, z) for (x, z) in ((60.0, 40.0), (100.0, 40.0), (100.0, 0.0)) for y in (0.0, 80.0)]
    return (2, 1, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 3, 2, P, [1.0, 1.0, w, w, 1.0, 1.0])


def joint(m, s, n=9):
    """(largest gap mm, largest angle in degrees between the normals) along the master's U1 edge and the slave's nearest points."""
    M_, S_ = se.sworld(m), se.sworld(s)
    (a, b), (c, d) = se.domain(M_)
    gap, ang = 0.0, 0.0
    for t in np.linspace(0.02, 0.98, n):
        v = c + (d - c) * t
        p = np.array(sc.surface_eval(M_, [(b, v)])[0][0])
        u2, v2, _ = sc.surface_closest(S_, tuple(map(float, p)))
        q = np.array(sc.surface_eval(S_, [(u2, v2)])[0][0])
        gap = max(gap, float(np.linalg.norm(q - p)) / k)
        nm, ns = normal(M_, b, v), normal(S_, u2, v2)
        ang = max(ang, math.degrees(math.acos(min(1.0, abs(float(nm @ ns))))))
    return gap, ang


def normal(S, u, v):
    (a, b), (c, d) = se.domain(S)
    hu, hv = 1e-6 * (b - a), 1e-6 * (d - c)
    u0, u1 = max(a, u - hu), min(b, u + hu)
    v0, v1 = max(c, v - hv), min(d, v + hv)
    P = np.array(sc.surface_eval(S, [(u1, v), (u0, v), (u, v1), (u, v0)])[0])
    n = np.cross(P[0] - P[1], P[2] - P[3])
    return n / np.linalg.norm(n)


bump = lambda u, v: 8 * math.sin(2.5 * u) * math.cos(1.5 * v) + 10 * u * u
CASES = [("degree 3 slave on degree 3 master", lambda sc_: plate(3, 0, 100, (0.5,), (), bump), lambda sc_: plate(3, 105, 205, (), (0.5,))),
         ("degree 7 slave on degree 3 master", lambda sc_: plate(3, 0, 100, (0.5,), (), bump), lambda sc_: plate(7, 105, 205)),
         ("degree 3 slave on degree 7 master", lambda sc_: plate(7, 0, 100, (), (), bump), lambda sc_: plate(3, 105, 205, (0.3, 0.6))),
         ("degree 3 slave on a master with a double knot", lambda sc_: plate(3, 0, 100, (0.5, 0.5), (0.4, 0.4), bump), lambda sc_: plate(3, 105, 205)),
         ("degree 3 slave on a rational master", lambda sc_: rational_master(), lambda sc_: plate(3, 105, 205))]


def run_case(label, mk_m, mk_s, scale, cont, xform=False):
    m = srf("m", mk_m(scale), scale)
    s = srf("s", mk_s(scale), scale)
    grp = None
    if xform:
        grp = bpy.data.objects.new("STRESSA_group", None)
        ctx.collection.objects.link(grp)
        grp["sc_group"] = True
        S = se.sworld(s)
        s.parent = grp
        T = Matrix.Translation((150 * k, 0, 0)) @ Matrix.Rotation(0.3, 4, "Z") @ Matrix.Scale(1.3, 4) @ Matrix.Translation((-150 * k, 0, 0))
        s.matrix_world = T
        ctx.view_layer.update()
    pick([s, m])
    ctx.view_layer.objects.active = m
    try:
        r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity=cont, master_edge="U1", slave_edge="U0")
        e = None
    except Exception as x:
        r, e = None, f"{type(x).__name__}: {x}\n{traceback.format_exc(limit=5)}"
    ctx.view_layer.update()
    res = joint(m, s) if e is None else (9e9, 90)
    for o in [o for o in bpy.data.objects if o.name not in before]:
        bpy.data.objects.remove(o)
    return r, e, res


for i, (label, mk_m, mk_s) in enumerate(CASES):
    exact = i not in (2, 3)          # (a one-span slave edge on a degree 7 or double-knot master: the slave keeps its spans, as Alias' Align)
    tol, atol = (1e-3, 0.01) if exact else (0.03, 0.3)
    for cont in ("G0", "G1", "G2"):
        r, e, (gap, ang) = run_case(label, mk_m, mk_s, 1.0, cont)
        case(f"Align {cont}, {label}: joined (gap < {tol} mm){'' if cont == 'G0' else f', tangent (< {atol} deg)'}",
             e is None and r == {'FINISHED'} and gap < tol and (cont == "G0" or ang < atol), (r, e, gap, ang))
for scale, lab in ((1e-4, "0.01 mm"), (100.0, "10 m")):
    for cont in ("G0", "G2"):
        r, e, (gap, ang) = run_case(lab, CASES[0][1], CASES[0][2], scale, cont)
        case(f"Align {cont} on {lab} parts: joined, tangent", e is None and r == {'FINISHED'} and gap < 1e-5 * 100 * scale and (cont == "G0" or ang < 0.01),
             (r, e, gap, ang))
for cont in ("G0", "G1", "G2"):
    r, e, (gap, ang) = run_case("moved", CASES[0][1], CASES[0][2], 1.0, cont, xform=True)
    case(f"Align {cont} of a slave moved / turned / scaled in a group: joined{'' if cont == 'G0' else ', tangent'}",
         e is None and r == {'FINISHED'} and gap < 1e-3 and (cont == "G0" or ang < 0.01), (r, e, gap, ang))
for cont in ("G1", "G2"):
    r, e, (gap, ang) = run_case("degree 1 slave", CASES[0][1], lambda sc_: plate(1, 105, 205, (0.5,), ()), 1.0, cont)
    refused = e is not None and "needs slave degree" in e                # (G2: refused with a message)
    case(f"Align {cont} of a degree 1 slave (one span along the edge): refused, or joined as near as its straight edge goes (0.7 mm)",
         refused or (e is None and r == {'FINISHED'} and gap < 0.7), (r, e, gap, ang))

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
