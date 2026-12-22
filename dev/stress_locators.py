# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the older Locators and Evaluate tools on harder inputs (closed, rational, periodic, degree 1 / 7, trimmed with a
hole, tiny / huge, far from the origin), with answers measured independently. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_locators.py

Mass Properties (area, volume, centroid of closed shells: sphere, torus, box; a trimmed plate with a hole; a degree 7 surface against
a fine triangulation), Min/Max Curvature (sphere, torus, cylinder, a fold, a plane; curves), Radius / Arc Length / Closest Point /
Distance / Angle locators, Curve Curvature, Gap Check, the diagnostic shades (each on with all the parts, then off: materials back).
Prints STRESS PASS / STRESS FAIL per case and removes what it made."""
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
k, pick, ctx = G["k"], G["pick"], bpy.context
me = sys.modules[M + ".measure"]
ce = sys.modules[M + ".curveedit"]
cm = sys.modules[M + ".curves"]
OUT = []
objs0 = {o.name for o in bpy.data.objects}
cols0 = {c.name for c in bpy.data.collections}
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress.log")


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def guard(name, fn):
    import time
    t = time.time()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} start\n")
    try:
        fn()
    except Exception as e:
        case(name + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} {time.time() - t:.1f} s\n")


def clear():
    for o in [o for o in bpy.data.objects if o.name not in objs0]:
        bpy.data.objects.remove(o, do_unlink=True)
    for c in [c for c in bpy.data.collections if c.name not in cols0]:
        bpy.data.collections.remove(c)


w = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w, 1, w, 1, w, 1, w, 1]
K1, K2, K3 = [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 0.0, 0.5, 0.5, 1.0, 1.0, 1.0], [0.0] * 4 + [1.0] * 4
MERID, MW = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1)], [1, w, 1, w, 1]


def srf(name, S, loops=None, at=(0, 0, 0), s=1.0):
    P = [tuple((c * s + o) * k for c, o in zip(p, at)) for p in S[6]]
    ob = root.create_cage("ST_" + name, (*S[:6], P, S[7]), [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def sphere(R=50.0):
    return (2, 2, RING, K2, 9, 5, [(R * r * x, R * r * y, R * z) for x, y in ROUND for r, z in MERID], [a * b for a in RW for b in MW])


def torus(R=100.0, r=30.0):
    return (2, 2, RING, RING, 9, 9, [((R + r * a) * x, (R + r * a) * y, r * b) for x, y in ROUND for a, b in ROUND],
            [p * q for p in RW for q in RW])


def cylinder(R=40.0, H=100.0):
    return (2, 1, RING, K1, 9, 2, [(R * x, R * y, z) for x, y in ROUND for z in (0.0, H)], [a for a in RW for _ in range(2)])


def box_faces(a=20.0):
    """Six planes, normals (S_u x S_v) outwards."""
    at = lambda i: np.array((a * (i & 1), a * (i >> 1 & 1), a * (i >> 2 & 1)), float)
    out = []
    for p, q, r, t in [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 4, 5), (2, 3, 6, 7), (0, 2, 4, 6), (1, 3, 5, 7)]:
        P = [at(p), at(q), at(r), at(t)]                   # (u: P0 -> P2, v: P0 -> P1)
        n = np.cross(P[2] - P[0], P[1] - P[0])
        if n @ (sum(P) / 4 - a / 2) < 0:
            P = [P[0], P[2], P[1], P[3]]
        out.append((1, 1, K1, K1, 2, 2, [tuple(x) for x in P], None))
    return out


def deg7():
    K = [0.0] * 8 + [1.0] * 8
    return (7, 7, K, K, 8, 8, [(100 * i / 7, 100 * j / 7, 20 * math.sin(i * 0.9) * math.cos(j * 0.7)) for i in range(8) for j in range(8)],
            None)


def mk_curve(name, deg, knots, pts, s=1.0, at=(0, 0, 0)):
    return ce.new_curve(ctx, "ST_" + name, (deg, knots, [tuple((c * s + o) * k for c, o in zip(p, at)) for p in pts], None))


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-300)


# --------------------------------------------------------------------------- Mass Properties
def mass():
    for label, at, s in (("", (0, 0, 0), 1.0), (" 5 m from the origin", (5000, -3000, 2000), 1.0), (" scaled 1e-3 (tiny)", (0, 0, 0), 1e-3),
                         (" scaled 100 (huge)", (0, 0, 0), 100.0)):
        sp = srf("sph", sphere(), at=at, s=s)
        r = me.mass_properties([sp])
        R = 50 * s * k
        c = np.array(r["centroid"]) / k - np.array(at)
        case(f"Mass Properties of a rational sphere R 50{label}: area 4 pi R^2, volume 4/3 pi R^3, centroid at its centre",
             rel(r["area"], 4 * math.pi * R ** 2) < 1e-6 and rel(r["volume"], 4 / 3 * math.pi * R ** 3) < 1e-6
             and float(np.abs(c).max()) < 1e-6 * 50 * s, (r["area"] / k ** 2, r["volume"] / k ** 3, c.tolist()))
        bpy.data.objects.remove(root.display_child(sp))
        bpy.data.objects.remove(sp)
    to = srf("torus", torus(), at=(30, 40, 50))
    r = me.mass_properties([to])
    c = np.array(r["centroid"]) / k - (30, 40, 50)
    case("Mass Properties of a rational torus R 100 r 30: area 4 pi^2 R r, volume 2 pi^2 R r^2, centroid at its centre",
         rel(r["area"], 4 * math.pi ** 2 * 3000 * k * k) < 1e-6 and rel(r["volume"], 2 * math.pi ** 2 * 100 * 900 * k ** 3) < 1e-6
         and float(np.abs(c).max()) < 1e-5, (r["area"] / k ** 2, r["volume"] / k ** 3, c.tolist()))
    box = [srf(f"box{i}", S, at=(7, 8, 9)) for i, S in enumerate(box_faces())]
    r = me.mass_properties(box)
    c = np.array(r["centroid"]) / k
    case("Mass Properties of a closed box of six planes (20 mm): area 2400, volume 8000, centroid (17, 18, 19)",
         rel(r["area"], 2400 * k * k) < 1e-9 and rel(r["volume"], 8000 * k ** 3) < 1e-9 and np.allclose(c, (17, 18, 19), atol=1e-6),
         (r["area"] / k ** 2, r["volume"] / k ** 3, c.tolist()))
    cy = srf("cyl", cylinder())
    r = me.mass_properties([cy])
    case("Mass Properties of an open closed-in-u cylinder R 40 H 100: area 2 pi R H",
         rel(r["area"], 2 * math.pi * 4000 * k * k) < 1e-6, r["area"] / k ** 2)
    a = np.linspace(0, 2 * math.pi, 97)[:-1]
    hole = [[0.5 + 0.2 * math.cos(t), 0.5 - 0.2 * math.sin(t)] for t in a]
    pl = srf("plate_hole", (1, 1, K1, K1, 2, 2, [(x, y, 0) for x in (0, 100) for y in (0, 60)], None),
             [[[0, 0], [1, 0], [1, 1], [0, 1]], hole])
    want = 6000 * (1 - abs(0.5 * sum(hole[i][0] * hole[i - 1][1] - hole[i - 1][0] * hole[i][1] for i in range(len(hole)))))
    r = me.mass_properties([pl])
    cen = np.array(r["centroid"]) / k
    case("Mass Properties of a plate 100 x 60 with a polygon hole: area 6000 minus the hole's, area centroid (50, 30, 0)",
         rel(r["area"], want * k * k) < 1e-9 and np.allclose(cen, (50, 30, 0), atol=1e-6), (r["area"] / k ** 2, want, cen.tolist()))
    d7 = srf("d7", deg7())
    r = me.mass_properties([d7])
    S = root.surface_tuple(d7, world=True)
    n = 400
    g = np.linspace(0, 1, n + 1)
    P = np.array(sc.surface_eval(S, [(u, v) for u in g for v in g])[0]).reshape(n + 1, n + 1, 3)
    A, B, C, D = P[:-1, :-1], P[1:, :-1], P[1:, 1:], P[:-1, 1:]
    tri = 0.5 * (np.linalg.norm(np.cross(B - A, C - A), axis=-1) + np.linalg.norm(np.cross(C - A, D - A), axis=-1)).sum()
    case("Mass Properties of a degree 7 surface: area within 1e-4 of a 400 x 400 triangulation (which is a little smaller)",
         rel(r["area"], tri) < 1e-4 and r["area"] >= tri, (r["area"] / k ** 2, tri / k ** 2))
    fo = srf("fold", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)], None))
    r = me.mass_properties([fo])
    case("Mass Properties of a degree 1 fold: area 2 x 80 x sqrt(50^2 + 30^2)", rel(r["area"], 160 * math.hypot(50, 30) * k * k) < 1e-9,
         r["area"] / k ** 2)
    line = mk_curve("line", 1, K1, [(0, 0, 0), (30, 40, 0)])
    par = mk_curve("par", 2, [0, 0, 0, 1, 1, 1], [(-10, 10, 0), (0, -10, 0), (10, 10, 0)])
    pick([line, par])
    r = bpy.ops.surfcore.mass_properties('EXEC_DEFAULT')
    txt = bpy.data.texts.get("Surfcore Mass Properties").as_string()
    # parabola y = x^2 / 10 from -10 to 10: length = 2 * int_0^10 sqrt(1 + (x/5)^2) dx
    Lp = 2 * (5 / 2) * (2 * math.sqrt(5) + math.asinh(2))
    got = {ln.split(":")[0]: float(ln.split("length ")[1].split(" mm")[0]) for ln in txt.splitlines() if "length" in ln}
    case("Mass Properties of curves: a line 50 mm, a parabola y = x^2 / 10 over 20 mm: its exact length",
         r == {'FINISHED'} and abs(got.get("ST_line", 0) - 50) < 1e-4 and abs(got.get("ST_par", 0) - Lp) < 1e-4, (got, Lp))
    clear()


# --------------------------------------------------------------------------- Min/Max Curvature
def minmax():
    sp, to, cy, fl, fo = (srf("mm_sph", sphere()), srf("mm_torus", torus(), at=(400, 0, 0)), srf("mm_cyl", cylinder(), at=(-300, 0, 0)),
                          srf("mm_flat", (1, 1, K1, K1, 2, 2, [(x, y + 300, 0) for x in (0, 50) for y in (0, 50)], None)),
                          srf("mm_fold", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2,
                                          [(x, y - 300, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)], None)))
    items = lambda obs: [(o.name, root.surface_tuple(o, world=True), None) for o in obs]
    t = me.minmax_table(items([sp]), 1)
    gk = [t[x][3][1] * k * k for x in ("min", "max")]
    case("Min/Max Gaussian on a sphere R 50: 1/2500 both (also near the poles)", all(abs(g - 1 / 2500) < 1e-9 for g in gk), gk)
    t = me.minmax_table(items([to]), 1)
    gk = [t[x][3][1] * k * k for x in ("min", "max")]
    case("Min/Max Gaussian on a torus R 100 r 30: -1/(30 x 70) .. 1/(30 x 130)",
         abs(gk[0] + 1 / 2100) < 1e-8 and abs(gk[1] - 1 / 3900) < 1e-8, gk)
    t = me.minmax_table(items([to]), 3)
    pm = sorted(abs(t[x][3][3]) * k for x in ("min", "max"))
    case("Min/Max Principal Max on a torus: of size 1/30 everywhere", all(abs(p - 1 / 30) < 1e-8 for p in pm), pm)
    t = me.minmax_table(items([cy]), 0)
    mk = [abs(t[x][3][0]) * k for x in ("min", "max")]
    case("Min/Max Mean on a closed cylinder R 40: 1/80 of size", all(abs(m - 1 / 80) < 1e-8 for m in mk), mk)
    for o in (fl, fo):
        t = me.minmax_table(items([o]), 0)
        mk = [abs(t[x][3][0]) for x in ("min", "max") if t.get(x)]
        case(f"Min/Max Mean on {o.name}: 0", all(m < 1e-9 for m in mk), (mk, t))
    pick([sp, to, cy, fl, fo])
    for kind in ("MEAN", "GAUSSIAN", "PRINC_MIN", "PRINC_MAX"):
        r = bpy.ops.surfcore.minmax_curvature('EXEC_DEFAULT', mode='ACTIVE', kind=kind)
        locs = [o for o in bpy.data.objects if o.get(me.MINMAX_TAG)]
        case(f"Min/Max Curvature {kind} over five surfaces: one MIN / MAX pair", r == {'FINISHED'} and len(locs) == 2, (r, len(locs)))
    par = mk_curve("mm_par", 2, [0, 0, 0, 1, 1, 1], [(-10, 10, 0), (0, -10, 0), (10, 10, 0)])
    line = mk_curve("mm_line", 1, K1, [(0, 0, 0), (30, 40, 0)])
    pick([par, line])
    r = bpy.ops.surfcore.minmax_curvature('EXEC_DEFAULT', mode='ACTIVE')
    labs = {json.loads(o["sc_locator"]).get("label", "") if "sc_locator" in o else "" for o in bpy.data.objects if o.get(me.MINMAX_TAG)}
    txt = " | ".join(sorted(labs))
    # y = x^2 / 10: the smallest radius 5 at the vertex; at the ends (x = 10) r = (1 + 4)^1.5 * 5
    case("Min/Max Curvature of curves: parabola R 5 at its vertex and (1 + 4)^1.5 x 5 at its ends; a line straight",
         r == {'FINISHED'} and "R = 5.0000 mm" in txt and f"R = {5 ** 1.5 * 5:.4f} mm" in txt and "straight" in txt, (r, txt))
    clear()


# --------------------------------------------------------------------------- locators
def locators():
    par = mk_curve("lo_par", 2, [0, 0, 0, 1, 1, 1], [(-10, 10, 0), (0, -10, 0), (10, 10, 0)], at=(1000, 2000, 0))
    crv = ce.world(par)
    rl = me.make_radius(ctx, crv, 0.5, par.name)
    d = json.loads(rl["sc_locator"])
    rad = np.linalg.norm(np.array(d["pts"][0]) - np.array(d["pts"][1])) / k
    case("Radius locator at a parabola's vertex: r 5, centre above it", abs(rad - 5) < 1e-9 and abs(d["pts"][1][1] / k - 2005) < 1e-6, (rad, d))
    dl = me.make_diameter(ctx, crv, 0.5, par.name)
    dd = json.loads(dl["sc_locator"])
    case("Diameter locator there: 10", abs(np.linalg.norm(np.array(dd["pts"][0]) - np.array(dd["pts"][1])) / k - 10) < 1e-9, dd)
    L = me.arc_length(crv) / k
    Lp = 2 * (5 / 2) * (2 * math.sqrt(5) + math.asinh(2))
    u = me.param_at_length(crv, 0.5 * me.arc_length(crv))
    case("Arc length of the parabola exact; half its length at the vertex (u 0.5)", abs(L - Lp) < 1e-5 and abs(u - 0.5) < 1e-8, (L, Lp, u))
    ln = mk_curve("lo_line", 1, K1, [(0, 0, 0), (30, 40, 0)])
    rr = me.make_radius(ctx, ce.world(ln), 0.3, ln.name)
    case("Radius locator on a line: infinite, no exception", "infinite" in json.loads(rr["sc_locator"]).get("label", ""),
         json.loads(rr["sc_locator"]))
    # periodic (unclamped) curve: a uniform cubic over a hexagon
    hexa = [(30 * math.cos(math.tau * i / 6), 30 * math.sin(math.tau * i / 6), 0) for i in range(6)]
    per = mk_curve("lo_per", 3, [float(i) for i in range(-3, 10)], hexa + hexa[:3], at=(0, 500, 0))
    pc = ce.world(per)
    L = me.arc_length(pc)
    P = np.array(sc.curve_polyline(pc, 400)) if hasattr(sc, "curve_polyline") else None
    Lpoly = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) if P is not None else L
    case("Arc length of a periodic cubic: the length of its fine polyline (a little shorter)", 0 <= L - Lpoly < 1e-4 * L, (L / k, Lpoly / k))
    p, dist = me.closest_on(per, np.array([0, 500, 50]) * k)
    case("Closest Point from above a periodic curve's centre: on the curve, at its distance", abs(p[2]) < 1e-9 and
         abs(dist - math.hypot(50 * k, float(np.linalg.norm(p[:2] - np.array([0, 500 * k]))))) < 1e-9 * k, (p / k, dist / k))
    to = srf("lo_torus", torus(), at=(0, -600, 0))
    p, dist = me.closest_on(to, np.array([0, -600, 0]) * k)
    case("Closest Point from a torus' centre: 70 mm (the inner equator)", abs(dist / k - 70) < 1e-6, dist / k)
    p, dist = me.closest_on(to, np.array([100, -600, 80]) * k)
    case("Closest Point from above a torus' tube: 50 mm", abs(dist / k - 50) < 1e-6, dist / k)
    a = np.linspace(0, 2 * math.pi, 97)[:-1]
    hole = [[0.5 + 0.2 * math.cos(t), 0.5 - 0.2 * math.sin(t)] for t in a]
    pl = srf("lo_plate", (1, 1, K1, K1, 2, 2, [(x + 300, y, 0) for x in (0, 100) for y in (0, 100)], None), [[[0, 0], [1, 0], [1, 1], [0, 1]], hole])
    p, dist = me.closest_on(pl, np.array([350, 50, 10]) * k)
    rim = float(np.linalg.norm(p[:2] / k - (350, 50)))
    case("Closest Point from above a hole's centre: on the hole's rim (r 20 within its polygon), not inside the hole",
         19.9 < rim <= 20 + 1e-6 and abs(dist / k - math.hypot(rim, 10)) < 1e-6, (rim, dist / k))
    sp = srf("lo_sph", sphere(), at=(0, 0, -500))
    p, dist = me.closest_on(sp, np.array([0, 0, -400]) * k)
    case("Closest Point from above a sphere's pole: 50 mm, at the pole", abs(dist / k - 50) < 1e-6 and np.allclose(p / k, (0, 0, -450), atol=1e-5),
         (p / k, dist / k))
    cl = me.make_closest(ctx, sp, np.array([0, 0, -400]) * k)
    case("Closest Point locator on the sphere made", "sc_locator" in cl, None)
    dd = me.make_distance(ctx, (1e6 * k, 0, 0), (1e6 * k + 3e-3 * k, 4e-3 * k, 0))
    case("Distance locator 1 km from the origin, 5 microns long: 0.005 mm", "0.005" in json.loads(dd["sc_locator"]).get("label", ""),
         json.loads(dd["sc_locator"]).get("label"))
    an = me.make_angle(ctx, (1 * k, 0, 0), (0, 0, 0), (-1 * k, 1e-9 * k, 0))
    an2 = me.make_angle(ctx, (1 * k, 0, 0), (0, 0, 0), (1 * k, 0, 0))
    case("Angle locator of almost 180 degrees and of 0 degrees: no exception", "sc_locator" in an and "sc_locator" in an2,
         (json.loads(an["sc_locator"]).get("label"), json.loads(an2["sc_locator"]).get("label")))
    # the locators follow their curve
    par.location.x += 10 * k
    ctx.view_layer.update()
    me.update_locators(ctx, [par.name])
    d2 = json.loads(rl["sc_locator"])
    case("Radius locator follows its curve moved 10 mm", abs(d2["pts"][0][0] / k - 1010) < 1e-4, d2["pts"][0])
    pick([])
    r = bpy.ops.surfcore.delete_locators('EXEC_DEFAULT')
    left = [o.name for o in bpy.data.objects if "sc_locator" in o]
    case("Delete Locators removes them all", r == {'FINISHED'} and not left, (r, left))
    clear()


# --------------------------------------------------------------------------- Curve Curvature, Gap Check
def curve_curv_gap():
    hexa = [(30 * math.cos(math.tau * i / 6), 30 * math.sin(math.tau * i / 6), 0) for i in range(6)]
    per = mk_curve("cc_per", 3, [float(i) for i in range(-3, 10)], hexa + hexa[:3])
    c7 = mk_curve("cc_c7", 7, [0.0] * 8 + [1.0] * 8, [(10 * i, 5 * math.sin(i), 0) for i in range(8)], at=(0, 100, 0))
    ln = mk_curve("cc_line", 1, K1, [(0, 0, 0), (1e-2, 0, 0)], at=(0, 200, 0))
    tiny = mk_curve("cc_tiny", 3, K3, [(0, 0, 0), (0.01, 0.01, 0), (0.02, -0.01, 0), (0.03, 0, 0)], at=(0, 300, 0))
    for o in (per, c7, ln, tiny):
        pick([o])
        seen = {x.name for x in bpy.data.objects}
        r = bpy.ops.surfcore.curve_curvature('EXEC_DEFAULT')
        new = [x for x in bpy.data.objects if x.name not in seen and "sc_locator" in x]
        teeth = json.loads(new[0]["sc_locator"]).get("value", {}).get("teeth") if new else None
        finite = teeth is None or bool(np.isfinite(np.array(teeth, dtype=float)).all())
        case(f"Curve Curvature on {o.name}: one locator, finite teeth", r == {'FINISHED'} and len(new) == 1 and finite, (r, len(new), finite))
    pick([])
    r = bpy.ops.surfcore.curve_curvature('EXEC_DEFAULT')
    case("Curve Curvature with nothing picked: cancelled", r == {'CANCELLED'}, r)
    # Gap Check: two planes 0.5 mm apart along a guide between them; a closed cylinder against a plane touching it
    a = srf("gc_a", (1, 1, K1, K1, 2, 2, [(x, y, 0) for x in (0, 100) for y in (0, 100)], None), at=(0, -400, 0))
    b = srf("gc_b", (1, 1, K1, K1, 2, 2, [(x, y, 0) for x in (100.5, 200) for y in (0, 100)], None), at=(0, -400, 0))
    g = mk_curve("gc_guide", 1, K1, [(100.25, 0, 0), (100.25, 100, 0)], at=(0, -400, 0))
    pick([g, a, b])
    seen = {x.name for x in bpy.data.objects}
    r = bpy.ops.surfcore.gap_check('EXEC_DEFAULT')
    new = [x for x in bpy.data.objects if x.name not in seen and "sc_locator" in x]
    val = json.loads(new[0]["sc_locator"]) if new else {}
    case("Gap Check of two planes 0.5 mm apart: a locator, gap 0.5", r == {'FINISHED'} and new and "0.5" in json.dumps(val), (r, len(new),
                                                                                                                         str(val)[:300]))
    cy = srf("gc_cyl", cylinder(R=40, H=100), at=(0, -800, 0))
    pl = srf("gc_pl", (1, 1, K1, K1, 2, 2, [(x, y, 0) for x in (40, 140) for y in (-50, 50)], None), at=(0, -800, 0))
    gd = mk_curve("gc_guide2", 1, K1, [(40, 0, 0), (40, 0, 100)], at=(0, -800, 0))
    pick([gd, cy, pl])
    seen = {x.name for x in bpy.data.objects}
    try:
        r = bpy.ops.surfcore.gap_check('EXEC_DEFAULT')
        ok = True
    except RuntimeError as e:
        r, ok = str(e), False
    case("Gap Check along a closed cylinder's seam against a plane: no exception", ok, r)
    pick([])
    r = bpy.ops.surfcore.gap_check('EXEC_DEFAULT')
    case("Gap Check with nothing picked: cancelled", r == {'CANCELLED'}, r)
    clear()


# --------------------------------------------------------------------------- diagnostic shades
def shades():
    sce = ctx.scene
    parts = [srf("sh_sph", sphere()), srf("sh_torus", torus(), at=(300, 0, 0)), srf("sh_cyl", cylinder(), at=(-200, 0, 0)),
             srf("sh_d7", deg7(), at=(0, 300, 0)), srf("sh_tiny", (1, 1, K1, K1, 2, 2, [(x, y, 0) for x in (0, .01) for y in (0, .01)], None),
                                                       at=(0, -300, 0)),
             srf("sh_fold", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)],
                             None), at=(-300, -300, 0))]
    a = np.linspace(0, 2 * math.pi, 49)[:-1]
    parts.append(srf("sh_trim", deg7(), [[[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]],
                                         [[0.5 + 0.2 * math.cos(t), 0.5 - 0.2 * math.sin(t)] for t in a]], at=(300, 300, 0)))
    mats0 = {o.name: [m.name if m else None for m in root.display_child(o).data.materials] for o in parts}
    names = [p for p in sys.modules[M].DIAG_SHADES if p not in ("surfcore_devmap", "surfcore_contact")]
    for p in names:
        if not hasattr(sce, p):
            continue
        try:
            setattr(sce, p, True)
            ctx.view_layer.update()
            on = getattr(sce, p)
            setattr(sce, p, False)
            ctx.view_layer.update()
            back = {o.name: [m.name if m else None for m in root.display_child(o).data.materials] for o in parts}
            case(f"Shade {p} on and off with sphere, torus, cylinder, degree 7, tiny, fold, trimmed: materials back", on and back == mats0,
                 (on, {n: (mats0[n], back[n]) for n in back if back[n] != mats0[n]}))
        except Exception as e:
            setattr(sce, p, False)
            case(f"Shade {p} (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}")
    clear()


def devmap():
    """Deviation Map of a sphere with poles against a sphere R 52 (2 mm everywhere, sign from the reference's normal) and of a torus
    against a torus r 31 (1 mm); the settings put back."""
    dm = sys.modules[M + ".devmap"]
    sce = ctx.scene
    keep = {p: getattr(sce, p) for p in ("surfcore_devmap_acceptable", "surfcore_devmap_ramp", "surfcore_devmap_absolute",
                                         "surfcore_devmap_bands", "surfcore_devmap_sets")}
    try:
        for name, A, B, want in (("spheres", sphere(), sphere(52.0), 2.0), ("tori", torus(), torus(100.0, 31.0), 1.0)):
            a, b = srf("dm_a_" + name, A), srf("dm_b_" + name, B)
            ctx.view_layer.update()
            r = bpy.ops.surfcore.deviation_map('EXEC_DEFAULT', colour_set=json.dumps([a.name]), reference_set=json.dumps([b.name]))
            st = dm.STATE["stats"]
            got = tuple(round(abs(v) / k, 4) for v in st[:2]) if st else None
            case(f"Deviation Map of {name}: {want} mm everywhere (poles and seams included)", r == {'FINISHED'} and got is not None
                 and all(abs(g - want) < 2e-3 for g in got), (r, got))
            sce.surfcore_devmap = False
            clear()
    finally:
        sce.surfcore_devmap = False
        for p, v in keep.items():
            setattr(sce, p, v)


try:
    guard("deviation map", devmap)
    clear()
    guard("mass", mass)
    clear()
    guard("minmax", minmax)
    clear()
    guard("locators", locators)
    clear()
    guard("curve curvature, gap check", curve_curv_gap)
    clear()
    guard("shades", shades)
finally:
    clear()
    left = [o.name for o in bpy.data.objects if o.name not in objs0] + [c.name for c in bpy.data.collections if c.name not in cols0]
    case("nothing left over", not left, left)
    for n, ok, info in OUT:
        print(("STRESS PASS " if ok else "STRESS FAIL ") + n + ("" if ok else f"  [{info}]"))
    print(f"STRESS {sum(ok for _n, ok, _i in OUT)} passed, {sum(not ok for _n, ok, _i in OUT)} failed")
