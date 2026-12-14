# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore smoke test: run inside the live Blender (e.g. over the MCP socket: python bl.py dev/smoke_test.py).

Creates SMOKE_* objects in the active scene, runs the tools by script, checks the results against values
recorded in Alias (alias_check/*_2027.md) where there are any, removes everything again and prints
PASS / FAIL per check. It does not switch scenes, save, or touch other objects.
Lengths are written in metres; the checks assume Unit Scale 1.0 (a default scene)."""
import json
import math
import os
import sys
import re
import traceback

import bpy
import mathutils
import numpy as np

M = "bl_ext.user_default.surfcore_surfacing"
root = sys.modules[M]
sc = root.sc
ce = sys.modules[M + ".curveedit"]
cu = sys.modules[M + ".curves"]
st = sys.modules[M + ".surftools"]
hd = sys.modules[M + ".handles"]
sk = sys.modules[M + ".sketch"]
ctx = bpy.context
k = 0.001 / bpy.context.scene.unit_settings.scale_length   # mm -> scene units (m in a default scene)
results = []
SMOKE_ONLY = globals().get("SMOKE_ONLY") or []


def check(name, ok, info=""):
    results.append((name, bool(ok), info))


def mk(name, cvs_mm, deg=3, spacing="uniform"):
    return ce.new_curve(ctx, "SMOKE_" + name, sc.curve_from_cvs([tuple(v * k for v in p) for p in cvs_mm], deg, spacing))


def pick(obs, where=None):
    for o in ctx.selected_objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    st._pick_order[:] = [o.name for o in obs]
    st._pick_where.clear()
    if where:
        st._pick_where.update(where)
    if obs:
        ctx.view_layer.objects.active = obs[-1]
    root.remember_selection(ctx.view_layer)   # a script's selection is the reference (else the sync undoes it)


def spans(crv):
    return len(set(crv[1])) - 1


def run(name, fn):
    try:
        fn()
    except Exception as e:                       # a crash is a failure of that block, the rest goes on
        check(name + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}")


def t_add_points():
    a = mk("add", [(0, 2000, 0), (100, 2000, 0), (200, 2100, 0), (300, 2100, 0)])
    cu.start_add(ctx, a)
    cu.add_point(ctx, "ADD", (400 * k, 2000 * k, 0))
    ref = sc.curve_from_cvs([tuple(v * k for v in p) for p in [(0, 2000, 0), (100, 2000, 0), (200, 2100, 0),
                                                                 (300, 2100, 0), (400, 2000, 0)]], 3, "uniform")
    got = ce.world(a)
    check("Add Points = New CV Curve with the CV appended (Alias)",
          np.allclose(got[1], ref[1]) and np.abs(np.array(got[2]) - np.array(ref[2])).max() < 1e-12)
    cu.finish(ctx)


def t_combine():
    A = mk("plan", [(0, 3000, 0), (100, 3060, 0), (200, 2940, 0), (300, 3000, 0)])
    B = mk("elev", [(0, 3300, 0), (80, 3300, 90), (250, 3300, 40), (300, 3300, 0)])
    crv, dev, _n = ce.combine_curves(ce.world(A), ce.world(B), 0.01 * k)
    check("Combine Curves: degree 3, 11 spans (Alias)", crv[0] == 3 and spans(crv) == 11, f"{crv[0]} / {spans(crv)}")


def t_stretch_transform():
    c = sc.curve_from_cvs([(0, 0, 0), (100 * k, 0, 0), (200 * k, 100 * k, 0), (300 * k, 100 * k, 0)], 3, "uniform")
    r = hd.stretch(c, [0.0, 1.0], [(0, 0, 0), (0, -50 * k, 0)])
    check("Stretch 2 handles: u1 = (100, -16.6667) (Alias)", abs(r[2][1][1] / k + 16.6667) < 1e-3)
    hp = [(0, 0, 0), (300 * k, 50 * k, 0)]
    s2 = hd.stretch(c, [0.0, 1.0], [(0, 0, 0), (0, -50 * k, 0)])      # the stretched curve of the Alias test
    r = hd.transform_curve(s2, hp, 0, "ROTATE_SCALE", (0, -50 * k, 0), (0, 0, 1))
    check("Transform Curve Rotate_Scale: u1 = (105.4054, -50.9009) (Alias)",
          abs(r[2][1][0] / k - 105.4054) < 1e-3 and abs(r[2][1][1] / k + 50.9009) < 1e-3)
    # Stretch Parameter Floating (Alias help: inner handles slide along the curve so it changes least; not compared
    # in Alias): the middle handle dragged to a point beside the curve takes the parameter of the curve's closest
    # point, so the curve moves less than with Locked; the handle ends at the target either way
    ob = ce.new_curve(ctx, "SMOKE_stf", c)
    try:
        base = ce.world(ob)
        res = {}
        for mode in ("LOCKED", "FLOATING"):
            ctx.scene.surfcore_stretch_param = mode
            st_ = {"tool": "STRETCH", "t": [0.0, 0.5, 1.0], "active": 1, "last": None}
            hp = [tuple(sc.curve_eval(base, t, 0)[0]) for t in st_["t"]]
            target = (60 * k, 40 * k, 0.0)
            new = hd.apply_move(ctx, ob, base, hp, st_, target, (0, 0, 1))
            moved = max(float(np.linalg.norm(np.subtract(a, b))) for a, b in zip(new[2], base[2])) / k
            at = float(np.linalg.norm(np.subtract(sc.curve_eval(new, st_["t"][1], 0)[0], target))) / k
            res[mode] = (round(st_["t"][1], 4), round(moved, 4), round(at, 6))
        ctx.scene.surfcore_stretch_param = "LOCKED"
        lk, fl = res["LOCKED"], res["FLOATING"]
        check("Stretch Floating: the middle handle slides to the closest parameter, the curve moves less, the handle "
              "reaches the target", lk[0] == 0.5 and fl[0] != 0.5 and fl[1] < lk[1] and lk[2] < 1e-6 and fl[2] < 1e-6,
              res)
    finally:
        ctx.scene.surfcore_stretch_param = "LOCKED"
        bpy.data.objects.remove(ob)


def t_section_sort():
    a = mk("sa", [(0, 380, 0), (200, 420, 0), (400, 380, 0), (500, 400, 0)])
    b = mk("sb", [(0, 200, 0), (100, 200, 0), (200, 300, 0), (300, 300, 0), (400, 200, 0), (500, 200, 0)])
    line = mk("sl", [(150, -100, 0), (150, 450, 0)], 1)
    pick([a, b, line], {a.name: (400 * k, 390 * k, 0.0), b.name: (20 * k, 200 * k, 0.0)})
    r = bpy.ops.surfcore.curve_section('EXEC_DEFAULT', mode="TRIM", sc_view=(0, 0, 1))
    ea, eb = ce.world(a)[2], ce.world(b)[2]
    check("Curve Section Trim keeps the picked parts", r == {'FINISHED'} and abs(ea[0][0] / k - 150) < 1e-3
          and abs(eb[-1][0] / k - 150) < 1e-3)
    pick([a, line])
    r = bpy.ops.surfcore.sort_sections('EXEC_DEFAULT')
    check("Sort Sections puts a flat curve in Z_sections", r == {'FINISHED'} and
          any(c.name == "Z_sections" for c in a.users_collection))


def t_rebuild_planarize_offset():
    P3 = [(0, 200, 0), (100, 208.3333, 0), (200, 315.7407, 0), (300, 299.0741, 0), (400, 169.4444, 0), (500, 150, 0)]
    c3 = sc.curve_from_cvs([tuple(v * k for v in p) for p in P3], 3, "uniform")
    check("Rebuild Reduce spans 1 mm keeps 3 spans (Alias)", spans(ce.reduce_spans(c3, 1 * k)) == 3)
    P = [(520, 250, 0), (620, 250, 30), (720, 350, -20), (800, 350, 10)]
    o_, n = ce.planarize_plane([tuple(v * k for v in p) for p in P], "BEST", True)
    Q = np.array([tuple(v * k for v in p) for p in P])
    Q = Q - np.outer((Q - o_) @ n, n)
    t = (Q[1] - Q[0]) / np.linalg.norm(Q[1] - Q[0])
    check("Curve Planarize Best + Lock Ends: tangent (0.9996, 0.0297, 0.0030) (Alias)",
          np.abs(t - np.array([0.9996, 0.0297, 0.0030])).max() < 2e-4)
    A1 = sc.curve_from_cvs([(800 * k, -480 * k, 0), (850 * k, -480 * k, 0), (900 * k, -460 * k, 0), (930 * k, -430 * k, 0)], 3, "uniform")
    B3 = sc.curve_from_cvs([tuple(v * k for v in p) for p in [(1000, -640, 0), (1020, -640, 0), (1040, -600, 0),
                                                              (1060, -600, 0), (1080, -640, 0), (1100, -640, 0)]], 3, "uniform")
    s1 = ce.offset_fit(A1, 5 * k, (0, 0, 1), 0.1 * k)[1]
    s3 = ce.offset_fit(B3, 5 * k, (0, 0, 1), 0.1 * k)[1]
    check("Curve & COS Offset spans 1 and 6 (Alias)", (s1, s3) == (1, 6), f"{s1}, {s3}")


def t_blend():
    A = sc.curve_from_cvs([(150 * k, -150 * k, 0), (250 * k, -150 * k, 0)], 1, "uniform")
    B = sc.curve_from_cvs([(350 * k, -50 * k, 0), (450 * k, -50 * k, 0)], 1, "uniform")
    d, kn, P, w = sc.blend_curve(A, "end", B, "start", "G2", "G2", 1.0, 1.0)
    check("Blend Curve G2 between parallel lines: tangent lengths 20 mm (Alias 20.000164)", d == 5 and abs(P[1][0] / k - 270.000164) < 1e-4,
          f"{P[1][0] / k:.6f}")
    # Alias 2027.1's Relaxed G2 blends, read over its Python API (alias_check/BLEND_CURVE_2027.md): a 90 degree corner,
    # a curved end, and lines 1 degree off parallel (the tangents then run backwards, 244 mm)
    line = lambda a, b: sc.curve_from_cvs([(a[0] * k, a[1] * k, 0), (b[0] * k, b[1] * k, 0)], 1, "uniform")
    c1 = sc.curve_from_cvs([(430 * k, 0, 0), (480 * k, 0, 0), (530 * k, 10 * k, 0), (560 * k, 10 * k, 0)], 3, "uniform")
    a1 = math.radians(1)
    worst = 0.0
    for A, B, al in ((line((500, -150), (600, -150)), line((750, -50), (750, 50)),
                      [(600, -150), (659.981609, -150), (707.911256, -150), (750, -121.940837), (750, -89.98774), (750, -50)]),
                     (c1, line((620, 60), (620, 100)),
                      [(560, 10), (583.992644, 10), (603.164502, 4.669936), (620, 22.987876), (620, 40.00613), (620, 60)]),
                     (line((60, 100), (120, 100)), line((220, 160), (220 + 60 * math.cos(a1), 160 + 60 * math.sin(a1))),
                      [(120, 100), (-123.8529, 100), (-235.8859, 100), (-216.2375, 152.3854), (-64.0194, 155.0424), (220, 160)])):
        d, kn, P, w = sc.blend_curve(A, "end", B, "start", "G2", "G2", 1.0, 1.0)
        worst = max([worst] + [math.hypot(p[0] / k - q[0], p[1] / k - q[1]) for p, q in zip(P, al)])
    check("Blend Curve Relaxed G2 as Alias 2027.1 (corner, curved end, near-parallel with backward tangents): within 0.005 mm",
          worst < 0.005, f"{worst:.5f} mm")
    d, kn, P, w = sc.blend_curve(c1, "end", line((620, 60), (620, 120)), "start", "G2", "G2", 1.0, 1.0, tight=True)
    al = [(560, 10), (580.536437, 10), (599.00321, 6.094951), (620, 26.926237), (620, 42.886302), (620, 60)]
    worst = max(math.hypot(p[0] / k - q[0], p[1] / k - q[1]) for p, q in zip(P, al))
    check("Blend Curve Shape Type Tight as Alias 2027.1 (from a curved end): within 0.001 mm", worst < 0.001, f"{worst:.5f} mm")
    # the operator's option reaches the result (history link)
    ca = ce.new_curve(ctx, "SMOKE_tight_a", sc.curve_from_cvs([(60 * k, 100 * k, 0), (120 * k, 100 * k, 0)], 1, "uniform"))
    cb = ce.new_curve(ctx, "SMOKE_tight_b", sc.curve_from_cvs([(200 * k, 160 * k, 0), (200 * k, 220 * k, 0)], 1, "uniform"))
    pick([ca, cb])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.blend_curve('EXEC_DEFAULT', shape="TIGHT")
    new = [o for o in bpy.data.objects if o.name not in seen and o.type == 'CURVE']
    x1 = (new[0].matrix_world @ new[0].data.splines[0].points[1].co.xyz).x / k if len(new) == 1 else None
    for o in new:
        bpy.data.objects.remove(o)
    check("Blend Curve operator, Shape Type Tight: tangent 27.382 mm as Alias", x1 is not None and abs(x1 - 147.381916) < 1e-3, f"{x1}")
    pick([ca, cb])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.blend_curve('EXEC_DEFAULT', degree="7")
    new = [o for o in bpy.data.objects if o.name not in seen and o.type == 'CURVE']
    flat = list(new[0].get("sc_cv", [])) if len(new) == 1 else []
    pts = [(new[0].matrix_world @ mathutils.Vector(flat[i:i + 3])) / k for i in range(0, len(flat), 3)]
    deg7 = len(new) == 1 and new[0].get("sc_blend_deg") == 7 and new[0].data.splines[0].type == 'POLY'
    for o in new:
        bpy.data.objects.remove(o)
    al = [(120, 100), (142.8500993, 100), (162.2980952, 100), (178.6771916, 109.0228644), (187.9695141, 115.9921063),
          (200, 128.2764286), (200, 142.8624256), (200, 160)]
    err = max((math.hypot(p.x - q[0], p.y - q[1]) for p, q in zip(pts, al)), default=1e9) if len(pts) == 8 else 1e9
    check("Blend Curve operator, Curve Degree 7: Alias' 8 CVs (Relaxed G2) within 1e-4 mm, shown as a polyline", deg7 and err < 1e-4,
          f"{len(pts)} CVs, {err}")
    pick([ca, cb])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.blend_curve('EXEC_DEFAULT', degree="3")
    new = [o for o in bpy.data.objects if o.name not in seen and o.type == 'CURVE']
    sp = new[0].data.splines[0] if len(new) == 1 else None
    pts = [(new[0].matrix_world @ p.co.xyz) / k for p in sp.points] if sp else []
    deg3 = sp is not None and sp.type == 'NURBS' and sp.order_u == 4 and sp.use_endpoint_u and "sc_blend_deg" not in new[0]
    for o in new:
        bpy.data.objects.remove(o)
    al = [(120, 100), (137.697873, 100), (170.5625945, 100), (200, 122.2140825), (200, 146.7271302), (200, 160)]
    err = max((math.hypot(p.x - q[0], p.y - q[1]) for p, q in zip(pts, al)), default=1e9) if len(pts) == 6 else 1e9
    check("Blend Curve operator, Curve Degree 3: Alias' 3 spans, 6 CVs (Relaxed G2) within 1e-4 mm", deg3 and err < 1e-4,
          f"{len(pts)} CVs, {err}")
    for dg, al in (("2", [(120, 100), (139.3373689, 100), (174.3449933, 120.0745138), (200, 146.0102354), (200, 160)]),
                   ("1", [(120, 100), (200, 160)])):
        pick([ca, cb])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.blend_curve('EXEC_DEFAULT', degree=dg)
        new = [o for o in bpy.data.objects if o.name not in seen and o.type == 'CURVE']
        sp = new[0].data.splines[0] if len(new) == 1 else None
        pts = [(new[0].matrix_world @ p.co.xyz) / k for p in sp.points] if sp else []
        ok = sp is not None and sp.type == 'NURBS' and sp.order_u == int(dg) + 1
        for o in new:
            bpy.data.objects.remove(o)
        err = max((math.hypot(p.x - q[0], p.y - q[1]) for p, q in zip(pts, al)), default=1e9) if len(pts) == len(al) else 1e9
        check(f"Blend Curve operator, Curve Degree {dg}: Alias' {len(al)} CVs within 1e-4 mm", ok and err < 1e-4, f"{len(pts)} CVs, {err}")


def t_extend():
    c = mk("ext", [(1240, -520, 0), (1260, -520, 0), (1280, -510, 0), (1300, -490, 0)])
    pick([c], {c.name: (1295 * k, -495 * k, 0.0)})
    r = bpy.ops.surfcore.curve_extend('EXEC_DEFAULT', length=20 * k)
    P = ce.world(c)[2]
    check("Extend Extrapolate 20 mm: degree 3, 1 span, CV1 x 1264.46 (Alias 1264.6 read)", r == {'FINISHED'}
          and len(P) == 4 and abs(P[1][0] / k - 1264.457) < 0.01, f"{[round(p[0] / k, 3) for p in P]}")
    pick([c], {c.name: (1245 * k, -520 * k, 0.0)})
    bpy.ops.surfcore.curve_extend('EXEC_DEFAULT', length=10 * k, extend_type="LINEAR")
    P = ce.world(c)[2]
    check("Extend Linear at the start (picked there)", abs(P[0][0] / k - 1230) < 1e-6, f"first {[round(v / k, 3) for v in P[0]]}, last {[round(v / k, 3) for v in P[-1]]}")


def t_attach():
    A = sc.curve_from_cvs([(800 * k, -340 * k, 0), (820 * k, -330 * k, 0), (840 * k, -350 * k, 0), (860 * k, -340 * k, 0)], 3, "uniform")
    B = sc.curve_from_cvs([(860 * k, -340 * k, 0), (880 * k, -330 * k, 0), (900 * k, -350 * k, 0), (920 * k, -340 * k, 0)], 3, "uniform")
    j, g = sc.curve_join(A, B)
    check("Attach two touching curves: degree 3, 2 spans, 7 CVs (Alias)", (j[0], spans(j), len(j[2])) == (3, 2, 7))


def t_sketch():
    pts = [(np.cos(np.pi * (1 - i / 60)) * 0.3, np.sin(np.pi * i / 60) * 0.25, 0.0) for i in range(61)]
    crv, n, dev = sk.fit_stroke(pts, 3, 0.003, 2)
    check("Sketch: degree 3, at most 2 spans", crv[0] == 3 and n <= 2)


def t_surfaces():
    circ = ce.new_curve(ctx, "SMOKE_circle", sc.circle_open((1.18, -0.38, 0), (1.23, -0.38, 0), (0, 0, 1), 6, 1))
    pick([circ])
    r = bpy.ops.surfcore.set_planar('EXEC_DEFAULT')
    s = ctx.view_layer.objects.active
    d = json.loads(s["sc_surface"])
    check("Set Planar: degree 1 x 1, trimmed (Alias)", r == {'FINISHED'} and (d["du"], d["dv"]) == (1, 1) and "sc_trim" in s)
    # Set Planar as Alias 2027.1 (alias_check/SET_PLANAR_2027.md): a rectangle 80 x 50 tilted 30 degrees about X with a
    # hole, and a counter-clockwise 100 mm square: the plane 0.5 % larger, v along projected Y, clockwise normal
    c30, s30 = np.cos(np.radians(30)), np.sin(np.radians(30))
    def lin(P):
        return (1, [0.0] + [float(i) for i in range(len(P))] + [float(len(P) - 1)], [(x, y * c30, y * s30) for x, y in P], None)
    out = lin([(0, 0), (80, 0), (80, 50), (0, 50), (0, 0)])
    hole = lin([(20, 10), (40, 10), (40, 30), (20, 30), (20, 10)])
    S1, _n, loops = st._planar(sc, [out, hole])
    sq = (1, [0.0, 0, 1, 2, 3, 4, 4], [(0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0), (0, 0, 0)], None)
    S2, _n, _l = st._planar(sc, [sq])
    w1 = [(80.4, -0.2165, -0.125), (80.4, 43.5178, 25.125), (-0.4, -0.2165, -0.125), (-0.4, 43.5178, 25.125)]
    w2 = [(100.5, -0.5, 0), (100.5, 100.5, 0), (-0.5, -0.5, 0), (-0.5, 100.5, 0)]
    e1 = float(np.abs(np.array(S1[6]) - w1).max())
    e2 = float(np.abs(np.array(S2[6]) - w2).max())
    check("Set Planar as Alias: 0.5 % margin, v along projected Y, the outer curve clockwise about the normal, hole loop",
          e1 < 1e-4 and e2 < 1e-9 and len(loops) == 2, (e1, e2, len(loops)))
    s.name = "SMOKE_planar"
    prof = mk("prof", [(0, 0, 0), (0, 50, 20), (0, 100, 0)], 2)
    pick([prof])
    r = bpy.ops.surfcore.extrude('EXEC_DEFAULT') if hasattr(bpy.ops.surfcore, "extrude") else {'CANCELLED'}
    check("Extrude runs", r == {'FINISHED'})
    if ctx.view_layer.objects.active is not None and not ctx.view_layer.objects.active.name.startswith("SMOKE_"):
        ctx.view_layer.objects.active.name = "SMOKE_extrude"


def t_extrude_tilt():
    prof = mk("tiltprof", [(0, 0, 0), (50, 0, 0), (100, 0, 0)], 1)
    for ang, dx in ((0.0, 0.0), (30.0, 100 * np.tan(np.radians(30.0)))):
        pick([prof])
        r, new = _new_surface(bpy.ops.surfcore.extrude, direction="Z", distance=100 * k, angle=ang, tilt_toward="X")
        ok = r == {'FINISHED'} and len(new) == 1
        info = ""
        if ok:
            lo, hi = _surf_box(new[0])
            ok = (abs(lo[2]) < 1e-3 and abs(hi[2] - 100) < 1e-3 and abs(lo[0]) < 1e-3 and abs(hi[0] - (100 + dx)) < 1e-3)
            info = f"box {lo.round(4).tolist()} .. {hi.round(4).tolist()}"
            vec = json.loads(new[0]["sc_build"]).get("vector") if "sc_build" in new[0] else None
            if ang == 0.0:
                ok = ok and vec is not None and np.allclose(np.array(vec) / k, [0, 0, 100], atol=1e-3)
        check(f"Extrude Z 100 mm, tilt {ang:g} deg toward X: top shifted {dx:.4f} mm in x, 100 in z", ok, info)


def t_history_rebuilds():
    """Suspend / Resume Rebuilds (Alias' Construction History Functions): an extrusion keeps its shape while its
    profile moves, Resume brings it up to date."""
    hist = sys.modules[M + ".history"]
    sut = sys.modules[M + ".surftools"]
    prof = mk("histprof", [(0, 0, 0), (50, 0, 0), (100, 0, 0)], 1)
    pick([prof])
    r, new = _new_surface(bpy.ops.surfcore.extrude, direction="Z", distance=100 * k)
    if r != {'FINISHED'} or len(new) != 1:
        check("Suspend / Resume Rebuilds", False, f"extrude {r}")
        return
    ext = new[0]
    before = _surf_box(ext)[0][0]
    bpy.ops.surfcore.history_rebuilds(action="SUSPEND")
    try:
        prof.location.x += 10 * k
        ctx.view_layer.update()
        sut.update_builds_using(prof.name)           # what the depsgraph handler calls
        held = _surf_box(ext)[0][0]
        waiting = hist.pending(ctx.scene)
        bpy.ops.surfcore.history_rebuilds(action="TOGGLE")  # resumes
    finally:                                         # never leave the user's scene suspended
        if hist.suspended(ctx.scene):
            hist.resume(ctx.scene)
    after = _surf_box(ext)[0][0]
    ok = (abs(held - before) < 1e-6 and prof.name in waiting and abs(after - before - 10) < 1e-6
          and not hist.suspended(ctx.scene) and not hist.pending(ctx.scene))
    check("Suspend Rebuilds: the extrusion keeps its place while its profile moves 10 mm; Resume (Toggle) moves it "
          "10 mm", ok, f"x min {before:.4f} / suspended {held:.4f} (waiting {waiting}) / resumed {after:.4f}")


def _surf_box(ob):
    P = np.array(ob["sc_cv"]).reshape(-1, 3) if "sc_cv" in ob else np.array([v.co[:] for v in ob.data.vertices])
    M = np.array(ob.matrix_world)
    P = P @ M[:3, :3].T + M[:3, 3]
    return P.min(axis=0) / k, P.max(axis=0) / k


def _new_surface(op, **kw):
    seen = {o.name for o in bpy.data.objects}
    r = op('EXEC_DEFAULT', **kw)
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
    return r, new


def t_rail_draft():
    gen = mk("gen", [(0, 0, 0), (0, 100, 100), (0, 200, 100), (0, 300, 0)])
    r1 = mk("rail1", [(0, 0, 0), (200, 0, 50), (400, 0, -50), (600, 0, 0)])
    r2 = mk("rail2", [(0, 300, 0), (200, 350, 0), (400, 250, 0), (600, 300, 0)])
    pick([gen, r1, r2])
    r, new = _new_surface(bpy.ops.surfcore.rail)
    ok = r == {'FINISHED'} and len(new) == 1
    if ok:
        d = json.loads(new[0]["sc_surface"])
        lo, hi = _surf_box(new[0])
        ok = (d["du"], d["dv"]) in ((3, 3),) and abs(hi[2] - 145.8595) < 1e-3 and abs(hi[1] - 350) < 1e-3
        info = f"deg {d['du']}x{d['dv']} box max {hi.round(4)}"
    else:
        info = f"{r} {len(new)}"
    check("Rail 1 gen 2 rails: 3 x 3, CV box z max 145.8595 (Alias)", ok, info)
    c2 = mk("draftc", [(300, 0, 0), (300, 100, 30), (300, 200, 30), (300, 300, 0)])
    pick([c2])
    r, new = _new_surface(bpy.ops.surfcore.draft)
    ok = r == {'FINISHED'} and len(new) == 1
    if ok:
        d = json.loads(new[0]["sc_surface"])
        lo, hi = _surf_box(new[0])
        ok = (d["du"], d["dv"]) in ((3, 1), (1, 3)) and abs(hi[2] - 40) < 1e-3 and abs(lo[0] - 300) < 1e-3
        info = f"deg {d['du']}x{d['dv']} box {lo.round(4)} {hi.round(4)}"
    else:
        info = f"{r} {len(new)}"
    check("Multi-Surface Draft angle 0: 3 x 1, box (300,0,0)..(300,300,40) (Alias)", ok, info)
    # Explicit Control (v0.106.0): Rail generation degree 5 / 2 spans, rail degree 2 / 4 spans
    pick([gen, r1, r2])
    r, new = _new_surface(bpy.ops.surfcore.rail, explicit_control=True, deg_gen=5, deg_path=2, spans_gen=2,
                          spans_path=4)
    info = f"{r} {len(new)}"
    ok = r == {'FINISHED'} and len(new) == 1
    if ok:
        d = json.loads(new[0]["sc_surface"])
        S = st.surface_world(new[0].name)
        g_dir = st.along_dir(sc, S, sys.modules[M + ".curveedit"].world(gen))
        dg = (d["du"], d["nu"]) if g_dir == "u" else (d["dv"], d["nv"])
        dp = (d["dv"], d["nv"]) if g_dir == "u" else (d["du"], d["nu"])
        ok = dg == (5, 7) and dp == (2, 6)
        info = f"gen {g_dir} {dg} rail {dp}"
    check("Rail, Explicit Control: generation degree 5 x 2 spans, rail degree 2 x 4 spans", ok, info)
    pick([c2])
    r, new = _new_surface(bpy.ops.surfcore.draft, explicit_control=True)
    info = f"{r} {len(new)}"
    ok = r == {'FINISHED'} and len(new) == 1
    if ok:
        d = json.loads(new[0]["sc_surface"])
        lo, hi = _surf_box(new[0])
        ok = sorted([(d["du"], d["nu"]), (d["dv"], d["nv"])]) == [(1, 2), (5, 6)] and abs(hi[2] - 37) < 1e-3
        info = f"{d['du']}x{d['dv']} cvs {d['nu']}x{d['nv']} box {hi.round(4)}"
    check("Draft, Explicit Control (Alias defaults U 5, V 1): degree 5 x 1, one span, the cubic raised exactly (CV z max 27 + 10)", ok, info)


def t_skin_revolve_square():
    a = mk("sk1", [(0, 0, 0), (100, 0, 30), (200, 0, 0)], 2)
    b = mk("sk2", [(0, 100, 0), (100, 100, 50), (200, 100, 0)], 2)
    pick([a, b])
    r, new = _new_surface(bpy.ops.surfcore.skin)
    check("Skin two curves gives one surface", r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}")
    # Surface Structure Closed (Alias 2027 help): three curves give three skins, the last back to the first
    c3 = mk("sk3", [(0, 50, 80), (100, 50, 90), (200, 50, 80)], 2)
    pick([a, b, c3])
    r, new = _new_surface(bpy.ops.surfcore.skin, structure="CLOSED")
    builds = sorted(tuple(json.loads(o["sc_build"])["curves"]) for o in new if "sc_build" in o)
    check("Skin Surface Structure Closed: three curves, three skins (the last back to the first)",
          r == {'FINISHED'} and len(new) == 3 and (c3.name, a.name) in builds, (r, builds))
    pick([a])
    r, new = _new_surface(bpy.ops.surfcore.revolve)
    check("Revolve runs (one surface)", r == {'FINISHED'} and len(new) >= 1, f"{r} {len(new)}")
    e1 = mk("q1", [(0, 0, 0), (100, 0, 0)], 1)
    e2 = mk("q2", [(100, 0, 0), (100, 100, 0)], 1)
    e3 = mk("q3", [(100, 100, 0), (0, 100, 0)], 1)
    e4 = mk("q4", [(0, 100, 0), (0, 0, 0)], 1)
    pick([e1, e2, e3, e4])
    r, new = _new_surface(bpy.ops.surfcore.square)
    check("Square four edges gives one surface", r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}")



def t_surface_offset():
    ku = [0, 0, 0, 0, 1, 2, 2, 2, 2]; kv = [0, 0, 0, 0, 1, 1, 1, 1]
    pts = [(i * 75 * k, j * 66.67 * k, (30 * k if (i, j) in ((1, 1), (2, 2), (3, 1)) else 0.0)) for i in range(5) for j in range(4)]
    S = (3, 3, ku, kv, 5, 4, pts, None)
    r, (su, sv), dev = st.surface_offset_fit(S, 5 * k, 0.1 * k)
    uv = [(u, v) for u in np.linspace(0, 2, 21) for v in np.linspace(0, 1, 11)]
    fp, _n = sc.surface_eval(r, uv)
    g = max(abs(sc.surface_closest(S, tuple(p))[2] - 5 * k) for p in fp)
    A_ = sc.curve_from_cvs([(820 * k, -370 * k, 0), (845 * k, -370 * k, 15 * k), (875 * k, -370 * k, -10 * k), (900 * k, -370 * k, 0)], 3, "uniform")
    B_ = sc.curve_from_cvs([(820 * k, -410 * k, 0), (845 * k, -410 * k, -12 * k), (875 * k, -410 * k, 8 * k), (900 * k, -410 * k, 0)], 3, "uniform")
    r1, _sp, _d = st.surface_offset_fit(sc.surface_skin([A_, B_]), 5 * k, 1000 * k)
    P1 = np.array(r1[6]) / k
    box = np.array([P1.min(0), P1.max(0)])
    alias = np.array([[817.8364, -412.2340, -17.1257], [901.8569, -366.7125, 9.6816]])
    check("Surface offset of Alias' ruled skin (1 x 1): CV box within 0.03 mm of Alias", np.abs(box - alias).max() < 0.03,
          f"{np.abs(box - alias).max():.4f} mm")
    check("Surface offset 5 mm: degree 3 x 3 kept, within 0.1 mm, few spans", (r[0], r[1]) == (3, 3) and g <= 0.1 * k
          and su * sv <= 8, f"{su} x {sv}, {g / k:.4f} mm")



def t_surface_offset_alias():
    """Surface Offset against Alias 2027.1 (alias_check/OFFSET_2027.md, defaults 5 mm / 0.1 mm): a bicubic patch and
    a ruled skin stay 1 x 1 with Alias' CVs; a 2 x 2-span surface gets 3 x 3 spans (the second span split each way)
    with Alias' mapped knot at the old break."""
    A = [[(400, 200, -0.0), (400, 233, 0.0), (400, 267, 0.0), (400, 300, 0.0)], [(433, 200, -1.107051), (433, 233, 1.876532), (433, 267, 3.928197), (433, 300, 3.877786)], [(467, 200, -1.903325), (467, 233, 3.226275), (467, 267, 6.753652), (467, 300, 6.666981)], [(500, 200, -2.108273), (500, 233, 3.573676), (500, 267, 7.480877), (500, 300, 7.384874)]]
    S1 = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
          [tuple(c * k for c in A[i][j]) for i in range(4) for j in range(4)], None)
    r0 = [(820, -370, 0), (845, -370, 15), (875, -370, -10), (900, -370, 0)]
    r1 = [(820, -410, 0), (845, -410, -12), (875, -410, 8), (900, -410, 0)]
    S2 = (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2,
          [tuple(c * k for c in q) for i in range(4) for q in (r0[i], r1[i])], None)
    errs = []
    for S, ref in ((S1, [[[400.16764, 200.0, 4.99719], [399.71349, 233.0606, 5.01141], [399.40809, 267.07571, 4.96258], [399.41647, 300.0, 4.96583]], [[433.15536, 199.546, 3.88974], [432.79694, 232.71132, 6.89071], [432.55275, 266.87434, 8.90974], [432.55913, 300.00759, 8.86037]], [[467.11951, 199.23065, 3.03574], [466.88144, 232.46426, 8.20554], [466.71194, 266.72574, 11.74929], [466.7161, 300.01312, 11.66199]], [[500.0306, 199.1516, 2.81913], [499.94824, 232.40141, 8.54466], [499.88982, 266.68718, 12.4807], [499.89125, 300.01454, 12.38367]]]), (S2, [[[822.57248, -370.0, -4.28746], [817.83634, -410.0, -4.50762]], [[843.49984, -366.71251, 9.68159], [847.15685, -406.70259, -17.12575]], [[873.03213, -372.22938, -15.11453], [877.46418, -412.23399, 3.06169]], [[901.85695, -370.0, -4.64238], [898.47612, -410.0, -4.76212]]])):
        R, sp, _d = st.surface_offset_fit(S, 5 * k, 0.1 * k)
        Q = np.array(R[6]).reshape(R[4], R[5], 3) / k
        errs.append((sp, float(np.abs(Q - np.array(ref)).max()) if Q.shape == np.array(ref).shape else None))
    check("Surface Offset Alias: bicubic patch and ruled skin 1 x 1, CVs as Alias",
          all(sp == (1, 1) and e is not None and e < 2e-3 for sp, e in errs), errs)
    zf = [[0, 5, 10, 5, 0], [8, 25, 0, 20, 6], [0, -15, 30, -10, 2], [10, 20, 5, 25, 4], [0, 6, -4, 8, 0]]
    kk = [0, 0, 0, 0, 1, 2, 2, 2, 2]
    S3 = (3, 3, kk, kk, 5, 5, [((300 + 40 * i) * k, (500 + 35 * j) * k, zf[i][j] * k) for i in range(5) for j in range(5)],
          None)
    R, sp, _d = st.surface_offset_fit(S3, 5 * k, 0.1 * k)
    ku = sorted(set(float(x) for x in R[2]))
    kv = sorted(set(float(x) for x in R[3]))
    ok = sp == (3, 3) and abs(ku[1] - 0.991848) < 2e-5 and abs(kv[1] - 0.993902) < 2e-5 and ku[2] > 1.0 and kv[2] > 1.0
    check("Surface Offset Alias: 2 x 2 spans give 3 x 3 (Alias), the old break mapped as Alias", ok,
          (sp, [round(x, 6) for x in ku], [round(x, 6) for x in kv]))


def t_surface_offset_modes():
    """Surface Offset's Offset Mode Original and Explicit against Alias 2027.1 (alias_check/OFFSET_2027.md)."""
    zf = [[0, 5, 10, 5, 0], [8, 25, 0, 20, 6], [0, -15, 30, -10, 2], [10, 20, 5, 25, 4], [0, 6, -4, 8, 0]]
    kk = [0, 0, 0, 0, 1, 2, 2, 2, 2]
    S3 = (3, 3, kk, kk, 5, 5, [((300 + 40 * i) * k, (500 + 35 * j) * k, zf[i][j] * k) for i in range(5) for j in range(5)],
          None)
    R, sp, _d = st.surface_offset_fit(S3, 5 * k, 0.1 * k, mode="ORIGINAL")
    e = float(np.abs(np.array(R[6]).reshape(R[4], R[5], 3) / k - np.array([[[299.0289, 499.30636, 4.85549], [297.66028, 535.23917, 9.71779], [301.14254, 570.47417, 15.22684], [298.20981, 604.64723, 9.83049], [299.26559, 640.69944, 4.89606]], [[339.79386, 497.64633, 12.71812], [341.40719, 537.07476, 30.34921], [338.01258, 571.2053, 4.3763], [341.27527, 602.72578, 25.43611], [339.41283, 641.89982, 10.70599]], [[380.49273, 502.08493, 5.23039], [381.57081, 532.88337, -10.44702], [379.44233, 569.80251, 35.82684], [380.14417, 606.9896, -5.55206], [381.12995, 638.46033, 7.39637]], [[420.02011, 498.58156, 14.93007], [417.90703, 537.12948, 25.57007], [423.2452, 569.26396, 9.2649], [418.45076, 603.69323, 30.7254], [420.13557, 642.82333, 8.47313]], [[461.19625, 499.17972, 4.78499], [461.68753, 536.6474, 10.80662], [461.04198, 570.14613, 0.64901], [462.04196, 603.32248, 12.78174], [460.48513, 641.10887, 4.85129]]])).max())
    check("Surface Offset Original: the original's 2 x 2 spans, CVs as Alias", sp == (2, 2) and e < 3e-3, f"{sp} {e:.4f} mm")
    ex = {'explicit_1x1': [[[299.0289, 499.30636, 4.85549], [298.67816, 571.67389, 14.93991], [299.54844, 569.1208, 15.00266], [299.26559, 640.69944, 4.89606]], [[381.3136, 498.76299, 11.08946], [383.30782, 574.46433, 23.36016], [380.74074, 567.61228, 7.92794], [380.66979, 640.19031, 12.80585]], [[379.54225, 500.76076, 15.41052], [379.22118, 567.762, 12.26721], [377.95256, 570.70632, 42.12449], [380.85148, 641.61455, 8.27859]], [[461.19625, 499.17972, 4.78499], [461.1894, 574.49125, 7.079], [462.59018, 565.89398, 10.86946], [460.48513, 641.10887, 4.85129]]], 'explicit_2x1': [[[299.0289, 499.30636, 4.85549], [298.67816, 571.67389, 14.93991], [299.54844, 569.1208, 15.00266], [299.26559, 640.69944, 4.89606]], [[339.79386, 497.64633, 12.71812], [340.28909, 577.37039, 26.61426], [340.38903, 564.34935, 18.60121], [339.41283, 641.89982, 10.70599]], [[380.49273, 502.08493, 5.23039], [381.85579, 563.90764, 5.27868], [378.37169, 575.8942, 12.96579], [381.12995, 638.46033, 7.39637]], [[420.02011, 498.58156, 14.93007], [419.55335, 575.43132, 17.22054], [420.53907, 564.27753, 33.75874], [420.13557, 642.82333, 8.47313]], [[461.19625, 499.17972, 4.78499], [461.1894, 574.49125, 7.079], [462.59018, 565.89398, 10.86946], [460.48513, 641.10887, 4.85129]]], 'explicit_u5_1x1': [[[299.0289, 499.30636, 4.85549], [298.67816, 571.67389, 14.93991], [299.54844, 569.1208, 15.00266], [299.26559, 640.69944, 4.89606]], [[347.75718, 496.96506, 15.55292], [347.5337, 579.70865, 31.4044], [347.98373, 562.17299, 21.03656], [347.97096, 642.64749, 12.5175]], [[374.04832, 501.06959, 5.9937], [377.52675, 566.77512, 8.9593], [373.86622, 574.00222, 10.52942], [372.38274, 638.57067, 8.06226]], [[386.821, 501.69188, 7.3399], [385.5458, 565.47587, 7.23361], [383.74777, 573.65591, 19.98303], [389.49578, 639.74595, 7.35522]], [[412.76563, 498.0877, 18.13555], [412.95725, 576.68234, 20.70707], [413.8254, 563.08249, 40.121], [412.20818, 643.39523, 9.53537]], [[461.19625, 499.17972, 4.78499], [461.1894, 574.49125, 7.079], [462.59018, 565.89398, 10.86946], [460.48513, 641.10887, 4.85129]]]}
    errs = []
    for name, opt in (("explicit_1x1", (3, 3, 1, 1)), ("explicit_2x1", (3, 3, 2, 1)), ("explicit_u5_1x1", (5, 3, 1, 1))):
        R, sp, _d = st.surface_offset_fit(S3, 5 * k, 0.1 * k, mode="EXPLICIT", explicit=opt)
        Q = np.array(R[6]).reshape(R[4], R[5], 3) / k
        A = np.array(ex[name])
        errs.append(round(float(np.abs(Q - A).max()), 4) if Q.shape == A.shape and (R[0], R[1]) == opt[:2] else None)
    check("Surface Offset Explicit: 1 x 1, 2 x 1 and degree 5 x 3 as Alias (CVs within 0.02 mm)",
          all(x is not None and x < 0.02 for x in errs), errs)
    R, sp, _d = st.surface_offset_fit(S3, 5 * k, 0.1 * k, mode="CV")
    e = float(np.abs(np.array(R[6]).reshape(R[4], R[5], 3) / k - np.array([[[299.0289, 499.30636, 4.85549], [298.13952, 534.38821, 9.65841], [300.11732, 569.99488, 15.11499], [298.64478, 605.63147, 9.80114], [299.26559, 640.69944, 4.89606]], [[339.70134, 498.25323, 12.76879], [339.86409, 534.49802, 30.07398], [339.793, 570.15414, 5.06487], [339.84441, 605.50863, 25.02772], [339.7141, 641.39831, 10.8292]], [[379.86256, 500.91447, 5.08676], [380.09635, 534.5015, -9.98758], [379.84188, 569.81945, 35.05815], [379.82252, 605.6686, -4.99253], [380.13737, 639.66584, 7.13065]], [[420.36886, 499.06447, 14.94745], [420.18696, 534.73386, 25.09071], [420.7432, 569.71073, 10.0354], [420.2489, 605.68074, 30.07573], [420.21619, 642.19207, 8.57146]], [[461.19625, 499.17972, 4.78499], [461.5591, 534.9052, 10.77542], [461.47268, 569.8634, 0.77961], [461.81483, 605.16295, 12.74896], [460.48513, 641.10887, 4.85129]]])).max())
    check("Surface Offset CV Offset: the original's knots, CVs as Alias (within 0.001 mm)",
          sp == (2, 2) and list(R[2]) == kk and e < 1e-3, f"{sp} {e:.5f} mm")
    ctx = bpy.context
    o = root.create_cage("SMOKE_offmodes", S3, [ctx.collection])
    root.rebuild_display(o)
    got = []
    for kw in ({"mode": 'CV'}, {"mode": 'EXPLICIT', "u_degree": 5, "u_spans": 2}, {"mode": 'ORIGINAL'}):
        seen = {x.name for x in bpy.data.objects}
        pick([o])
        r = bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=5 * k, **kw)
        new = [x for x in bpy.data.objects if x.name not in seen and root.is_surface(x)]
        t = root.surface_tuple(new[0], True) if r == {'FINISHED'} and len(new) == 1 else None
        got.append((t[0], t[1], len(set(t[2])) - 1, len(set(t[3])) - 1) if t else None)
    check("Surface Offset operator: Offset Mode CV / Explicit (degree 5, 2 spans) / Original reach the build",
          got == [(3, 3, 2, 2), (5, 3, 2, 1), (3, 3, 2, 2)], got)


def t_symmetric_fillet():
    pts = []
    for i in range(4):
        for j in range(4):
            y = -20 + j * 220 / 3
            pts.append((i * 100 * k, y * k, (100 - 0.4 * y + (8 if i in (1, 2) else 0)) * k))
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    ob = root.create_cage("SMOKE_roof", S, [ctx.collection])
    root.rebuild_display(ob)
    pick([ob])
    r, new = _new_surface(bpy.ops.surfcore.symmetric_fillet, center_radius=10 * k)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        ys = [abs(p[1]) for p in sc.surface_eval(F, [(u, F[3][-F[1] - 1]) for u in np.linspace(0, 1, 7)])[0]]
        ys0 = [abs(p[1]) for p in sc.surface_eval(F, [(u, F[3][F[1]]) for u in np.linspace(0, 1, 7)])[0]]
        on_plane = min(max(ys), max(ys0))
        ok = (F[0], F[1]) == (5, 5) and on_plane < 1e-9 and "sc_trim" in ob
        info = f"deg {F[0]}x{F[1]}, edge off plane {on_plane:.2e}, trimmed {'sc_trim' in ob}"
    check("Symmetric Fillet: degree 5 x 5, one edge on the symmetry plane, input trimmed", ok, info)



def t_measure():
    me = sys.modules[M + ".measure"]
    d = me.make_distance(ctx, (0, 0, 0), (3 * k, 4 * k, 0))
    a = me.make_angle(ctx, (1 * k, 0, 0), (0, 0, 0), (0, 2 * k, 0))
    check("Locators: distance 3-4-5, right angle", json.loads(d[me.LOC_KEY])["label"] == "5.0"
          and json.loads(a[me.LOC_KEY])["label"] == "90.0")
    hid = me.make_distance(ctx, (0, 9 * k, 0), (3 * k, 9 * k, 0))
    hid.hide_set(True)
    hidden_name = hid.name
    before_hidden = {o.name for o in ctx.scene.objects if me.LOC_KEY in o and not o.visible_get()}
    r = bpy.ops.surfcore.delete_locators('EXEC_DEFAULT')
    left = [o.name for o in ctx.scene.objects if me.LOC_KEY in o and o.visible_get()]
    kept = {o.name for o in ctx.scene.objects if me.LOC_KEY in o and not o.visible_get()}
    check("Delete Locators as Alias 2027.1 (defaults): the visible locators go, hidden ones stay",
          r == {'FINISHED'} and not left and hidden_name in kept and before_hidden <= kept, f"{left} {kept}")
    p1 = me.make_distance(ctx, (0, 0, 0), (1 * k, 0, 0))
    u1 = me.make_distance(ctx, (0, 3 * k, 0), (1 * k, 3 * k, 0))
    for o in ctx.view_layer.objects.selected:
        o.select_set(False)
    p1.select_set(True)
    hid.hide_set(False)
    hid.select_set(True)
    hid.hide_set(True)                           # picked but hidden: stays (Alias 2027.1)
    names = (p1.name, u1.name, hid.name)
    r = bpy.ops.surfcore.delete_locators('EXEC_DEFAULT', active=True)
    there = [n for n in names if bpy.data.objects.get(n) is not None]
    check("Delete Locators, Delete Active Locators as Alias: only the picked visible locators go",
          there == [names[1], names[2]], f"{there}")
    for n in there:
        o = bpy.data.objects.get(n)
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 0, 0), (0, 50 * k, 0), (100 * k, 0, 0), (100 * k, 50 * k, 0)], None)
    pl = root.create_cage("SMOKE_plane2", S, [ctx.collection])
    root.rebuild_display(pl)
    area, _v, cen = me._mesh_area_volume(root.display_child(pl))
    check("Mass Properties: a 100 x 50 mm plane has 5000 mm^2, centroid (50, 25)",
          abs(area / k ** 2 - 5000) < 1e-2 and abs(cen[0] / k - 50) < 1e-4 and abs(cen[1] / k - 25) < 1e-4)   # float32 mesh



def t_pick_modes():
    me = sys.modules[M + ".measure"]
    c = mk("pc", [(0, 0, 0), (100, 0, 0)], 1)
    cos = mk("pcos", [(0, 100, 0), (100, 100, 0)], 1)
    cos["sc_cos"] = json.dumps({"surface": "x", "uv": []})
    loc = me.make_distance(ctx, (0, 0, 0), (0.01, 0, 0))
    got = {}
    for mode in ("COS", "LOCATOR"):
        ctx.scene.surfcore_pick_mode = mode
        bpy.ops.surfcore.pick_visible('EXEC_DEFAULT')
        got[mode] = {o.name for o in ctx.selected_objects}
    ctx.scene.surfcore_pick_mode = "OBJECT"
    check("Pick modes Curve on Surface / Locator with Pick Visible", cos.name in got["COS"] and c.name not in got["COS"]
          and loc.name in got["LOCATOR"] and all("sc_locator" in bpy.data.objects[n] for n in got["LOCATOR"]), str(got))



def t_surface_from_mesh():
    import bmesh
    win = ctx.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(window=win, area=area, region=region):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.1, location=(0, 0, 0))
        sph = ctx.active_object
        sph.name = "SMOKE_sphere"
        bpy.ops.object.mode_set(mode='EDIT')
        bm = bmesh.from_edit_mesh(sph.data)
        for f in bm.faces:
            f.select_set(f.calc_center_median().z > 0.06)
        bmesh.update_edit_mesh(sph.data)
        r = bpy.ops.surfcore.surface_from_mesh('EXEC_DEFAULT')
    s = ctx.view_layer.objects.active
    S = st.surface_world(s.name)
    P = np.array(sc.surface_eval(S, [(u, v) for u in np.linspace(0.05, 0.95, 15) for v in np.linspace(0.05, 0.95, 15)])[0])
    inside = np.linalg.norm(P[:, :2], axis=1) < 0.075
    err = float(np.abs(np.linalg.norm(P[inside], axis=1) - 0.1).max())
    check("Surface From Mesh: a sphere cap within 0.1 mm, trimmed", r == {'FINISHED'} and err < 1e-4 and "sc_trim" in s,
          f"{err / k:.4f} mm")



def t_edit_point():
    ep = sys.modules[M + ".editpoints"]
    C = sc.curve_from_cvs([(0, 0, 0), (1, 0, 0), (2, 1, 0), (3, 1, 0), (4, 0, 0), (5, 0, 0)], 3, "uniform")
    us = ep.edit_params(C)
    R = ep.move_edit_point(C, 1, (1.5, 0.8, 0.2))
    moved = np.linalg.norm(np.array(sc.curve_eval(R, us[1], 0)[0]) - np.array((1.5, 0.8, 0.2)))
    kept = max(np.linalg.norm(np.array(sc.curve_eval(R, u, 0)[0]) - np.array(sc.curve_eval(C, u, 0)[0]))
               for i, u in enumerate(us) if i != 1)
    check("Edit Point move: exact, the other edit points stay, knots kept", moved < 1e-12 and kept < 1e-12
          and list(R[1]) == list(C[1]))
    # Alias 2027.1 (alias_check/EDIT_POINT_2027.md): a 3-span cubic, edit point 2 moved by (0, 0, 10) and back,
    # then the first edit point by (5, -5, 8) and back (Move, typed relative values); CVs read over the API, mm
    A = [[(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 30, -5), (120, 0, 0), (150, 20, 0)],
         [(0, 0, 0), (16.869738, -1.56844, 9.069803), (67.674666, 2.919251, 16.038935), (82.834063, 17.135279, -7.240978),
          (131.604077, 21.404848, -5.463675), (150, 20, 0)],
         [(0, 0, 0), (19.423059, -1.548048, 1.301842), (66.40214, 2.927772, 1.379653), (83.457922, 17.07487, -4.281547),
          (130.996755, 21.540121, -2.596158), (150, 20, 0)],
         [(5, -5, 8), (22.812119, -3.506008, 4.92616), (64.820578, 3.841487, -0.311696), (83.909797, 16.813809, -3.798305),
          (130.996755, 21.540121, -2.596158), (150, 20, 0)],
         [(0, 0, 0), (18.821359, -1.500091, 1.261513), (66.682933, 2.905392, 1.398473), (83.377696, 17.081265, -4.286925),
          (130.996755, 21.540121, -2.596158), (150, 20, 0)]]
    errs = []
    for i, (ix, mv) in enumerate(((1, (0, 0, 10)), (1, (0, 0, -10)), (0, (5, -5, 8)), (0, (-5, 5, -8)))):
        Ci = (3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], A[i], None)
        e = np.array(sc.curve_eval(Ci, float(ix), 0)[0]) + np.array(mv)
        R = ep.move_edit_point(Ci, ix, tuple(e))
        errs.append(round(float(np.abs(np.array(R[2]) - np.array(A[i + 1])).max()), 6))
    check("Edit Point move as Alias: inner edit point exact, end edit point (tangent length not known) within 1 mm",
          errs[0] < 1e-5 and errs[1] < 1e-5 and errs[2] < 1.0 and errs[3] < 1.0, errs)



def t_curve_close_alias():
    """Object Edit > Close for curves against Alias 2027.1 (alias_check/CLOSE_2027.md)."""
    P1 = [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-10, 20, 0)]
    kn1 = [0.0] * 4 + [1.0, 2.0, 3.0] + [4.0] * 4
    C = ce.close_curve((3, kn1, P1, None))
    reopened = ce.open_curve(C)
    ok = (ce._is_periodic(C) and len(C[2]) == 10 and np.abs(np.array(C[2][:7]) - np.array(P1)).max() == 0
          and list(np.diff(C[1])) == [1.0] * 13 and list(reopened[1]) == kn1
          and np.abs(np.array(reopened[2]) - np.array(P1)).max() == 0)
    check("Close as Alias: the same CVs periodic on uniform knots (7 spans); Close again opens it to the original",
          ok, C[1])
    alias = {  # Preserve Shape: Alias' CVs and closing step h
        "c1": (P1, 1.0, 0.05, [(-6.075, 3.15, 0.0125), (38.75, -20.5, -0.125), (-1.25, 59.5, 0.125),
                               (-11.425, 13.85, -0.0125)]),
        "c3": ([(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-30, 40, 0)], 2.0, 0.25,
               [(-15.46875, 8.4375, 0.078125), (36.875, -21.25, -0.3125), (-3.125, 58.75, 0.3125),
                (-41.40625, 32.1875, -0.078125)]),
        "c4": ([(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-33.81, 45.08, 0)], 1.0,
               0.15625, [(-19.482422, 10.839844, 0.12207), (36.09375, -21.5625, -0.390625), (-3.90625, 58.4375, 0.390625),
                         (-50.088613, 37.846016, -0.12207)])}
    exact, approx, shape = [], [], []
    for name, (P, sp, h, want) in alias.items():
        kn = [0.0] * 4 + [sp * i for i in (1, 2, 3)] + [4 * sp] * 4
        for hh, out in ((h, exact), (None, approx)):
            R = ce.close_curve((3, kn, P, None), True, hh)
            Q = np.array(R[2])
            out.append(round(float(np.abs(Q[[0, 1, 5, 6]] - np.array(want)).max()), 6))
            dev = max(float(np.linalg.norm(np.array(sc.curve_eval(R, u, 0)[0]) - np.array(sc.curve_eval((3, kn, P, None), u, 0)[0])))
                      for u in np.linspace(0, 4 * sp, 41))
            shape.append(dev)
    check("Close Preserve Shape as Alias: CVs exact for Alias' closing step; the old range unchanged",
          max(exact) < 1e-5 and max(shape) < 1e-9, (exact, max(shape)))
    check("Close Preserve Shape: Surfcore's closing step (Alias' rule not known) within 2.2 mm of Alias' CVs",
          max(approx) < 2.2, approx)
    # Insert (Type Span) as Alias: knots 0 0 0 1 2 2 2, inserted at parameter 0.5 (typed, ABS)
    R = ce.insert_knot((3, [0.0] * 4 + [1.0] + [2.0] * 4, [(0, 0, 0), (30, 25, 5), (70, -15, 0), (110, 30, -5), (140, 0, 0)],
                        None), 0.5)
    want = [(0, 0, 0), (15, 12.5, 2.5), (40, 15, 3.75), (80, -3.75, -1.25), (110, 30, -5), (140, 0, 0)]
    check("Insert as Alias: knot at the curve's own parameter, the knots and range kept, Alias' CVs",
          list(R[1]) == [0.0] * 4 + [0.5, 1.0] + [2.0] * 4 and np.abs(np.array(R[2]) - np.array(want)).max() < 1e-9, R[1])
    # Detach as Alias: that curve after the insert, split at u = 1.512926 (a click): both pieces exact, the
    # range scaled to the span count (2 -> 3), each piece from 0
    C = (3, [0.0] * 4 + [0.5, 1.0] + [2.0] * 4, want, None)
    t = 1.512926 / 2.0
    pa, pb = ce.alias_pieces(C, *sc.curve_split(C, t))
    A2 = [(0, 0, 0), (15, 12.5, 2.5), (40, 15, 3.75), (70.258516, 0.816321, -0.032315), (90.517032, 13.123038, -2.564629),
          (102.12502, 14.993292, -2.83484)]
    A1 = [(102.12502, 14.993292, -2.83484), (113.147961, 16.769285, -3.091432), (125.387774, 14.612226, -2.435371), (140, 0, 0)]
    ka = sorted(set(round(x, 5) for x in pa[1]))
    kb = sorted(set(round(x, 5) for x in pb[1]))
    errs = (float(np.abs(np.array(pa[2]) - np.array(A2)).max()), float(np.abs(np.array(pb[2]) - np.array(A1)).max()))
    check("Detach as Alias: two exact pieces, knots 0 .75 1.5 2.269389 and 0 .730611, CVs as Alias",
          ka == [0.0, 0.75, 1.5, 2.26939] and kb == [0.0, 0.73061] and max(errs) < 1e-4, (ka, kb, errs))
    # Attach as Alias (alias_check/ATTACH_2027.md): a (2 spans) and b (1 span), 20 mm apart / touching
    ca = (3, [0.0] * 4 + [1.0] + [2.0] * 4, [(0, 0, 0), (20, 20, 5), (50, -10, 0), (70, 10, 0), (90, 0, 0)], None)
    cb = (3, [0.0] * 4 + [1.0] * 4, [(110, 5, 0), (130, -10, 0), (150, 20, -5), (170, 0, 0)], None)
    cases = [("Blend", dict(), [0, 1, 2, 3], [(0, 0, 0), (20, 20, 5), (50, -10, 0), (100, 2.5, 0), (150, 20, -5), (170, 0, 0)]),
             ("Bias 1", dict(bias=1.0), [0, 1, 2, 3], [(0, 0, 0), (20, 20, 5), (50, -10, 0), (90, 0, 0), (150, 20, -5), (170, 0, 0)]),
             ("Insert Spans", dict(insert_spans=True), [0, 1, 1.9, 2, 2.1, 3],
              [(0, 0, 0), (20, 20, 5), (48.5, -8.5, 0.25), (69, 9, 0), (100, 2.5, 0), (132, -7, -0.5), (152, 18, -4.5), (170, 0, 0)]),
             ("Connect", dict(mode="CONNECT"), [0, 1, 2, 3, 4],
              [(0, 0, 0), (20, 20, 5), (50, -10, 0), (70, 10, 0), (90, 0, 0), (96.666667, 1.666667, 0), (103.333333, 3.333333, 0),
               (110, 5, 0), (130, -10, 0), (150, 20, -5), (170, 0, 0)])]
    errs = []
    for nm, kw, brk, want in cases:
        R = ce.attach_curves(ca, cb, **kw)
        ok = sorted(set(round(x, 6) for x in R[1])) == brk and len(R[2]) == len(want)
        errs.append((nm, float(np.abs(np.array(R[2]) - np.array(want)).max()) if ok else -1.0))
    # unequal spans: a's knots 0 2 5, b's 0 4 (Blend keeps them, Connect scales each curve to its span count)
    ua = (3, [0.0] * 4 + [2.0] + [5.0] * 4, ca[2], None)
    ub = (3, [0.0] * 4 + [4.0] * 4, cb[2], None)
    R = ce.attach_curves(ua, ub)
    errs.append(("Blend unequal", float(np.abs(np.array(R[2]) - np.array(cases[0][3])).max())
                 if sorted(set(round(x, 6) for x in R[1])) == [0, 2, 5, 9] else -1.0))
    R = ce.attach_curves(ua, ub, mode="CONNECT")
    errs.append(("Connect unequal", float(np.abs(np.array(R[2]) - np.array(cases[3][3])).max())
                 if sorted(set(round(x, 6) for x in R[1])) == [0, 0.8, 2, 3.1, 4.1] else -1.0))
    R = ce.attach_curves(ce._reverse_curve(cb), ce._reverse_curve(ca))          # picked the other way round
    errs.append(("reversed", float(np.abs(np.array(R[2])[::-1] - np.array(cases[0][3])).max())))
    check("Attach as Alias: Blend (bias 0.5 / 1, Insert Spans) and Connect, Alias' knots and CVs",
          all(0 <= e < 1e-5 for _, e in errs), errs)
    # Insert / Detach on a surface isoparm as Alias: bicubic, u knots 0 1 3 (2 spans), v 0 1
    se = sys.modules[M + ".surfedit"]
    Zs = [[0, 5, 8, 3], [4, 12, 10, 6], [2, 9, 14, 8], [0, 6, 10, 5], [1, 4, 7, 2]]
    S = (3, 3, [0.0] * 4 + [1.0] + [3.0] * 4, [0.0] * 4 + [1.0] * 4, 5, 4,
         [(30.0 * i, 30.0 * j, float(Zs[i][j])) for i in range(5) for j in range(4)], None)
    R = se.surface_insert(S, "U", 2.0)
    xs = [round(R[6][i * 4][0], 4) for i in range(R[4])]
    z1 = [round(q[2], 4) for q in R[6][8:12]]
    check("Surface Insert as Alias: knot at u = 2 with the knots kept, Alias' CVs",
          sorted(set(R[2])) == [0, 1, 2, 3] and xs == [0, 30, 50, 80, 105, 120] and z1 == [2.6667, 10.0, 12.6667, 7.3333],
          (R[2], xs, z1))
    t = 1.369567 / 3.0
    A, B = se.surface_detach(S, "U", t)
    ka, kb = sorted(set(round(x, 5) for x in A[2])), sorted(set(round(x, 5) for x in B[2]))
    ea = max(abs(A[6][i * 4][0] - x) + abs(A[6][i * 4][2] - z) for i, (x, z) in
             enumerate([(0, 0), (30, 4), (43.69567, 3.08696), (57.39134, 2.17391), (61.1501, 1.94225)]))
    eb = max(abs(B[6][i * 4][0] - x) + abs(B[6][i * 4][2] - z) for i, (x, z) in
             enumerate([(61.1501, 1.94225), (77.73279, 0.92025), (95.5435, 0.18478), (120, 1)]))
    check("Surface Detach as Alias: knots 0 1 1.369567 and 0 1.630433 (not scaled), Alias' CVs",
          ka == [0, 1, 1.36957] and kb == [0, 1.63043] and max(ea, eb) < 1e-4, (ka, kb, ea, eb))
    # Attach for surfaces (Blend defaults): two bicubic patches 20 mm apart, Alias' result
    z1 = [[0, 5, 8, 3], [4, 12, 10, 6], [2, 9, 14, 8], [0, 6, 10, 5]]
    z2 = [[1, 4, 9, 4], [-3, 4, 9, 4], [1, 7, 12, 6], [0, 3, 6, 2]]
    k1 = [0.0] * 4 + [1.0] * 4
    S1 = (3, 3, k1, k1, 4, 4, [(30.0 * i, 30.0 * j, float(z1[i][j])) for i in range(4) for j in range(4)], None)
    S2 = (3, 3, k1, k1, 4, 4, [(110 + 30.0 * i, 30.0 * j, float(z2[i][j])) for i in range(4) for j in range(4)], None)
    want = [[0, 5, 8, 3], [4, 12, 10, 6], [0.5, 5, 9.5, 4.5], [1, 7, 12, 6], [0, 3, 6, 2]]
    xs = [0, 30, 100, 170, 200]
    errs = []
    for nm, a_, b_ in (("as picked", S1, S2), ("the other way", S2, S1)):
        R = se.attach_surfaces(a_, b_)
        G = np.array(R[6]).reshape(R[4], R[5], 3)
        if nm == "the other way":
            G = G[::-1]
        W = np.array([[(xs[i], 30.0 * j, want[i][j]) for j in range(4)] for i in range(5)])
        errs.append((nm, R[4], sorted(set(R[2])), float(np.abs(G - W).max()) if G.shape == W.shape else -1.0))
    check("Surface Attach as Alias: Blend joins the edge rows (one middle row, knots 0 1 2), Alias' CVs",
          all(e[1] == 5 and e[2] == [0, 1, 2] and 0 <= e[3] < 1e-9 for e in errs), errs)
    R = se.attach_surfaces(S1, S2, "CONNECT")
    G = np.array(R[6]).reshape(R[4], R[5], 3)
    ok = (R[4] == 10 and sorted(set(R[2])) == [0, 1, 2, 3] and
          np.abs(G[4, :, 2] - [1 / 3, 16 / 3, 29 / 3, 14 / 3]).max() < 1e-9 and np.abs(G[5, :, 0] - 103.33333).max() < 1e-4 and
          np.abs(G[6:] - np.array(S2[6]).reshape(4, 4, 3)).max() < 1e-12)
    check("Surface Attach as Alias: Connect, a straight span (CVs at thirds), knots 0 1 2 3, Alias' CVs", ok, R[2])
    # Close for surfaces: the curve rule on every row (Alias: c1's CVs with z + 0 / 8 / 22 / 30 along v)
    Sc = (3, 3, kn1, [0.0] * 4 + [1.0] * 4, 7, 4, [(P1[i][0], P1[i][1], P1[i][2] + zv) for i in range(7) for zv in (0, 8, 22, 30)],
          None)
    R = se.surface_close(Sc, "U")
    Ro = se.surface_close(R, "U")
    Rp = se.surface_close(Sc, "U", preserve=True)
    G = np.array(Rp[6]).reshape(Rp[4], Rp[5], 3)
    ok = (sorted(set(R[2])) == [float(x) for x in range(-3, 11)] and R[4] == 10 and
          np.abs(np.array(R[6][:28]) - np.array(Sc[6])).max() == 0 and Ro[2] == kn1 and Ro[6] == Sc[6] and
          np.abs(G[:, 3] - G[:, 0] - [0, 0, 30]).max() < 1e-9)
    check("Surface Close as Alias: the same CVs periodic in U (uniform knots), opened back, Preserve Shape on all rows",
          ok, (R[2], R[4], Ro[2]))
    # Extend for surfaces (Extrapolate, 20 mm on the U end) as Alias: one step for all rows from the two corners
    zA = [[0, 5, 8, 3], [4, 12, 10, 6], [2, 9, 14, 8], [0, 6, 10, 5]]
    zB = [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 10, 20, 30]]
    errs = []
    for z, xe, ze in ((zA, 109.92822, [-1.26341, 4.11574, 6.05765, 2.22832]), (zB, 107.07107, [0, 16.83794, 33.67587, 50.51381])):
        Se = (3, 3, k1, k1, 4, 4, [(30.0 * i, 30.0 * j, float(z[i][j])) for i in range(4) for j in range(4)], None)
        R = sc.surface_extend(Se, "U1", 20.0)
        G = np.array(R[6]).reshape(R[4], R[5], 3)
        errs.append(float(max(abs(G[-1, 0, 0] - xe), np.abs(G[-1, :, 2] - ze).max())) if R[4] == 4 else -1.0)
    check("Surface Extend as Alias: Extrapolate 20 mm, the step from the two corners, Alias' CVs", all(0 <= e < 1e-4 for e in errs), errs)
    Se = (3, 3, k1, k1, 4, 4, [(30.0 * i, 30.0 * j, float(zA[i][j])) for i in range(4) for j in range(4)], None)
    R = se.surface_extend_linear(Se, "U1", 20.0)
    G = np.array(R[6]).reshape(R[4], R[5], 3)
    ok = (R[4] == 7 and sorted(set(round(x, 5) for x in R[2])) == [0, 1, 1.22173] and R[2].count(1.0) == 3 and
          np.abs(G[-1, :, 0] - 109.89533).max() < 1e-4 and abs(G[-1, 0, 2] + 1.32636) < 1e-4 and abs(G[-1, 3, 2] - 3.01047) < 1e-4
          and np.abs(G[5] - (G[3] + 2 * (G[6] - G[3]) / 3)).max() < 1e-9)
    Rb = se.surface_extend_linear(Se, "U0", 20.0)
    Gb = np.array(Rb[6]).reshape(Rb[4], Rb[5], 3)
    ok = ok and Rb[4] == 7 and np.abs(Gb[3:] - G[:4]).max() < 1e-12 and Gb[0, 0, 0] < -19.0
    SeB = (3, 3, k1, k1, 4, 4, [(30.0 * i, 30.0 * j, float(zB[i][j])) for i in range(4) for j in range(4)], None)
    RB = se.surface_extend_linear(SeB, "U1", 20.0)
    GB = np.array(RB[6]).reshape(7, 4, 3)
    ok = ok and abs(RB[2][-1] - 1.222222) < 1e-6 and np.abs(GB[-1, :, 0] - 107.13005).max() < 1e-4 and         np.abs(GB[-1, :, 2] - [0, 15.71002, 31.42003, 47.13005]).max() < 1e-4
    check("Surface Extend Linear as Alias: a triple knot, a straight span, the rows' common step (end x 109.89533)",
          ok, (R[2], G[-1, :, 0].round(5).tolist()))
    zM = [[0, 5, 8, 3], [4, 12, 10, 6], [2, 9, 14, 8], [0, 6, 10, 5], [1, 4, 7, 2]]
    SeM = (3, 3, [0.0, 0, 0, 0, 1, 2, 2, 2, 2], k1, 5, 4, [(30.0 * i, 30.0 * j, float(zM[i][j])) for i in range(5) for j in range(4)], None)
    R = sc.surface_extend(SeM, "U1", 20.0)
    G = np.array(R[6]).reshape(R[4], R[5], 3)
    want = [[(63.32414, 1.77839), (63.32414, 8.66759), (63.32414, 14.44322), (63.32414, 8.22161)],
            [(96.64827, -0.44322), (96.64827, 5.33517), (96.64827, 9.01534), (96.64827, 4.27378)],
            [(142.31805, 1.98126), (142.31805, 2.59124), (142.31805, 4.86907), (142.31805, -0.2182)]]
    kin = sorted(set(R[2]))
    ok = (R[4] == 5 and np.abs(G[2:, :, [0, 2]] - np.array(want)).max() < 1e-4 and np.abs(G[:2] - np.array(SeM[6]).reshape(5, 4, 3)[:2]).max() < 1e-12
          and len(kin) == 3 and abs(kin[1] / kin[2] - 0.5 / 1.110805) < 1e-5)
    check("Surface Extend as Alias on two spans: only the last span carried on, Alias' CVs, knot ratio 0.5 : 1.110805",
          ok, kin)
    # Bevel as Alias (alias_check/BEVEL_2027.md): a 60 x 40 mm counter-clockwise rectangle, degree 1, defaults
    rect = (1, [0.0, 0.0, 1.0, 2.0, 3.0, 4.0, 4.0], [(0, 0, 0), (60, 0, 0), (60, 40, 0), (0, 40, 0), (0, 0, 0)], None)
    pcs, fr, bk = se.bevel_pieces(rect, (0, 0, 1), 1.0, 1.0, 10.0)
    P = {nm: np.array(S[6]).reshape(S[4], S[5], 3) for nm, S in pcs}
    Wb = np.array(pcs[0][1][7]).reshape(pcs[0][1][4], 4) if pcs[0][1][7] is not None else None
    fb_want = [[(0, 0, 0), (0, -1 / 3, 1 / 3), (0, -2 / 3, 2 / 3), (0, -1, 1)], [(60, 0, 0), (60, -1, 1)][0:0]]
    ok = (len(pcs) == 3 and P["FrontBevel"].shape == (25, 4, 3) and
          np.abs(P["FrontBevel"][0] - np.array(fb_want[0])).max() < 1e-9 and
          np.abs(P["FrontBevel"][4:7, 3] - [(60.5858, -1, 1), (61, -0.5858, 1), (61, 0, 1)]).max() < 1e-4 and
          np.abs(P["FrontBevel"][4:7, 0] - [60, 0, 0]).max() < 1e-12 and
          Wb is not None and abs(Wb[5, 0] - 0.804738) < 1e-6 and
          np.abs(P["Extrusion"][0] - [(0, -1, 1), (0, -1, 13 / 3), (0, -1, 23 / 3), (0, -1, 11)]).max() < 1e-9 and
          np.abs(P["BackBevel"][0, 3] - [0, 0, 12]).max() < 1e-12 and abs(bk[2][0][2] - 12) < 1e-12)
    check("Bevel as Alias: front bevel out by the width, arcs at the corners, extrusion on the offset, total 12 mm",
          ok, [P[k].shape for k in P])
    notch = (1, [0.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 5.0], [(0, 0, 0), (60, 0, 0), (60, 40, 0), (30, 20, 0), (0, 40, 0), (0, 0, 0)], None)
    pcs, fr, bk = se.bevel_pieces(notch, (0, 0, 1), 1.0, 1.0, 10.0)
    F = np.array(pcs[0][1][6]).reshape(pcs[0][1][4], 4, 3)
    Wn = np.array(pcs[0][1][7]).reshape(pcs[0][1][4], 4)
    v3 = [(61, 40.3784), (60.8055, 40.7031), (60.4719, 40.8817), (60.1382, 41.0602), (59.7602, 41.042), (59.4453, 40.8321)]
    v0 = [(30.5547, 20.3698), (30.3698, 20.2465), (30.1849, 20.1233), (30, 20), (30, 20), (30, 20), (30, 20), (29.8151, 20.1233)]
    ok = (F.shape == (43, 4, 3) and np.abs(F[10:16, 3, :2] - v3).max() < 1e-4 and np.abs(Wn[10:12, 0] - 0.905242).max() < 1e-6
          and np.abs(F[18:26, 0, :2] - v0).max() < 1e-4 and np.abs(F[18:28, 3, :2] - [30, 21.2019]).max() < 1e-4)
    check("Bevel as Alias: obtuse corners in two arcs, a concave corner fanned to the miter point (Alias' 43 x 4 CVs)",
          ok, F.shape)
    pcs, fr, bk = se.bevel_pieces(notch, (0, 0, 1), 1.0, 1.0, 10.0, double=False, corner="LINE")
    D = {nm: S for nm, S in pcs}
    L = np.array(D["FrontBevel"][6]).reshape(6, 4, 3)
    want = [(-1, -1), (61, -1), (61, 41.8685), (30, 21.2019), (-1, 41.8685), (-1, -1)]
    ok = (sorted(D) == ["Extrusion", "FrontBevel"] and D["FrontBevel"][:2] == (1, 3) and D["Extrusion"][:2] == (1, 1)
          and D["Extrusion"][4:6] == (6, 2) and np.abs(L[:, 3, :2] - want).max() < 1e-4 and abs(bk[2][0][2] - 11) < 1e-12
          and np.abs(np.array(bk[2])[:, :2] - want).max() < 1e-4)
    check("Bevel as Alias: Corner Type Line mitres every corner, degree 1 stays 1; Sides Single ends on the offset at 11 mm",
          ok, {nm: S[:2] + S[4:6] for nm, S in pcs})
    # Extend Linear for curves as Alias (alias_check/EXTEND_2027.md): 20 / 30 mm along the end tangent, CVs at thirds,
    # a full knot at the old end, the knots kept, the new span 2 / 3 long (the length in cm)
    c4 = (3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-10, 20, 0)], None)
    R2, _x = ce.extend_curve(c4, True, 20.0, "LINEAR", True, span=2.0)
    R3, _x = ce.extend_curve(c4, True, 30.0, "LINEAR", True, span=3.0)
    ok = (R2[1] == [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 6, 6, 6, 6] and R3[1][-1] == 7.0 and
          np.abs(np.array(R2[2][7:]) - [(-11.616904, 13.532383, 0), (-13.233808, 7.064767, 0), (-14.850713, 0.59715, 0)]).max() < 1e-5
          and np.abs(np.array(R3[2][-1]) - (-17.276069, -9.104275, 0)).max() < 1e-5 and R2[2][:7] == c4[2])
    check("Curve Extend Linear as Alias: a cubic straight span after a full knot, knots kept, span = length in cm", ok, R2[1])
    R, _x = ce.extend_curve(c4, True, 20.0, "EXTRAPOLATE", True)
    want = [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (47.544806, 81.473116, -5.245519), (-7.456002, 56.83676, 0.781768),
            (-13.381545, 0.305603, -0.177407)]
    kin = sorted(set(R[1]))
    ok = float(np.abs(np.array(R[2]) - want).max()) < 5e-4 and len(kin) == 5 and abs(kin[1] / kin[-1] - 0.25 / 1.036828) < 1e-5
    check("Curve Extend Extrapolate as Alias on 4 spans: the last span carried on 20 mm of arc, Alias' CVs, knot ratios", ok, kin)
    R, X = ce.extend_curve(c4, True, 20.0, "EXTRAPOLATE", False)
    want = [(-10, 20, 0), (-11.473116, 14.107534, 0), (-12.620722, 7.564047, -0.054252), (-13.381545, 0.305603, -0.177407)]
    ok = R == c4 and X[1] == [0.0] * 4 + [1.0] * 4 and float(np.abs(np.array(X[2]) - want).max()) < 5e-4
    check("Curve Extend Merge off as Alias: the curve kept, the extension one span on 0 .. 1 with Alias' CVs", ok, X[1])
    Ls = ce.end_span_length(c4, True)
    R, _x = ce.extend_curve(c4, True, 0.1 * Ls, "EXTRAPOLATE", True)
    want = [(48.942309, 80.634614, -5.105769), (-3.189853, 58.690498, 0.325698), (-11.717714, 12.017054, -0.031377)]
    ok = abs(Ls - 81.6714) < 1e-3 and float(np.abs(np.array(R[2][-3:]) - want).max()) < 5e-4
    check("Curve Extend Percentage as Alias: 10 % of the end span's arc length (8.1671 mm), Alias' CVs", ok, Ls)
    # Insert on a closed (periodic) curve as Alias: still periodic, 8 CVs, knot 2.5 added, Alias' CVs; also near the seam
    perc = ce.close_curve((3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-10, 20, 0)], None))
    R = ce.insert_knot_periodic(perc, 2.5)
    want = [(0, 0, 0), (40, -20, 0), (90, 0, 5), (98.333333, 41.666667, 0.833333), (75, 65, -2.5), (41.666667, 76.666667, -4.166667),
            (0, 60, 0), (-10, 20, 0)]
    R2 = ce.insert_knot_periodic(perc, 0.3)
    us = np.linspace(0.0, 7.0, 71)
    dev2 = max(float(np.linalg.norm(np.array(sc.curve_eval(perc, float(u), 0)[0]) - np.array(sc.curve_eval(R2, float(u), 0)[0]))) for u in us)
    ok = (ce._is_periodic(R) and len(R[2]) == 11 and float(np.abs(np.array(R[2][:8]) - want).max()) < 1e-5 and np.allclose(R[2][8:], R[2][:3], atol=1e-9)
          and 2.5 in R[1] and len(R2[2]) == 11 and np.allclose(R2[2][8:], R2[2][:3], atol=1e-9) and dev2 < 1e-9)
    check("Insert on a closed curve as Alias: periodic with one CV more, knot 2.5, Alias' CVs; at 0.3 (the seam) the shape kept",
          ok, (R[1], dev2))
    Spc = se.surface_close((3, 3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], [0.0] * 4 + [1.0] * 4, 7, 4,
                            [(p_[0], p_[1], p_[2] + zv) for p_ in perc[2][:7] for zv in (0, 8, 22, 30)], None), "U")
    Ri = se.surface_insert(Spc, "U", 0.3)
    G = np.array(Ri[6]).reshape(Ri[4], Ri[5], 3)
    check("Insert on a closed surface: still periodic, the wrap rows equal the first rows (the seam kept closed)",
          Ri[4] == Spc[4] + 1 and np.allclose(G[-3:], G[:3], atol=1e-9), (Spc[4], Ri[4]))
    # IGES: a periodic curve / surface gets the closed and periodic flags (126 PROP2 / PROP4, 128 PROP1 / PROP4) and
    # reads back with the same shape; an open curve gets 0 / 0 (Alias 2027.1 reads both as closed, same shape, 7 spans)
    import tempfile as _tf
    iw_ = sys.modules[ce.__name__.rsplit(".", 1)[0] + ".iges_write"]
    ipath = os.path.join(_tf.gettempdir(), "sc_smoke_periodic.igs")
    iw_.write_iges(ipath, curves=[("pc", perc), ("oc", (3, [0.0, 0, 0, 0, 1, 1, 1, 1], [(0, 0, 0), (1, 0, 0), (2, 1, 0), (3, 1, 0)], None))],
                   surfaces=[("ps", Spc)])
    txt = open(ipath).read()
    rows = [l[:72] for l in txt.splitlines() if len(l) >= 73 and l[72] == "P"]
    f126 = [r.split(",")[:7] for r in rows if r.startswith("126,")]
    f128 = [r.split(",")[:10] for r in rows if r.startswith("128,")]
    rf, rc, _u, _w, _st = sc.read_iges_structured(ipath)
    os.remove(ipath)
    def flat(x):
        if isinstance(x, (tuple, list)) and len(x) == 4 and isinstance(x[0], int):
            return x
        return next(y for y in x if isinstance(y, (tuple, list)) and len(y) == 4 and isinstance(y[0], int))
    rcv = [flat(c) for c in rc]
    rdev = max(float(np.linalg.norm(np.array(sc.curve_eval(perc, float(t), 0)[0]) - np.array(sc.curve_eval(rcv[0], float(t), 0)[0])))
               for t in np.linspace(0, 7, 29))
    check("IGES export of closed curves / surfaces: closed and periodic flags set, open ones 0, read back unchanged",
          f126[0][4] == "1" and f126[0][6] == "1" and f126[1][4] == "0" and f126[1][6] == "0" and f128[0][5] == "1"
          and f128[0][8] == "1" and f128[0][6] == "0" and f128[0][9] == "0" and rdev < 1e-9, (f126, f128[0], rdev))
    # Detach on a surface closed in U as Alias: one surface opened at the isoparm, knots shifted to 0
    Pc7 = [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-10, 20, 0)]
    Sp = se.surface_close((3, 3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], [0.0] * 4 + [1.0] * 4, 7, 4,
                           [(p_[0], p_[1], p_[2] + zv) for p_ in Pc7 for zv in (0, 8, 22, 30)], None), "U")
    Rd = se.surface_detach_periodic(Sp, "U", 6.0 - 0.002137)   # Alias u 6.997863 (its surface built one knot ahead)
    G = np.array(Rd[6]).reshape(Rd[4], Rd[5], 3)
    want0 = [(4.946649, 0.042735, 0), (4.96441, 0.02849, 0), (13.304843, -6.652422, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0),
             (50, 80, -5), (0, 60, 0), (-9.992877, 20.02849, 0), (-3.347563, 6.695172, 0), (4.946649, 0.042735, 0)]
    ks = sorted(set(round(x, 6) for x in Rd[2]))
    ok = (Rd[4] == 11 and np.abs(G[:, 0] - want0).max() < 2e-3 and np.abs(G[:, 3, 2] - G[:, 0, 2] - 30).max() < 1e-9
          and ks[0] == 0 and abs(ks[1] - 0.002137) < 1e-6 and abs(ks[-1] - 7) < 1e-9)
    check("Detach on a closed surface as Alias: one surface opened at the isoparm, 11 x 4 CVs, knots from 0", ok, ks[:3])
    # Rebuild Uniform on a closed curve as Alias: stays periodic, integer knots; 7 spans gives the curve back
    pr = ce.close_curve((3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-10, 20, 0)], None))
    errs = []
    for S_, want in ((5, [(-8.8972, 5.84254, -0.52619), (34.82889, -24.10838, 0.2024), (115.06899, 13.31522, 5.67582),
                          (63.85013, 90.50968, -6.50812), (-11.80555, 50.04044, 1.11614)]),
                     (4, [(-22.1876, 10.67046, 1.53226), (35.47626, -32.27107, 0.61414), (129.19935, 39.48978, 2.86211),
                          (11.83389, 90.64538, -5.07019)])):
        R = ce.uniform_rebuild_periodic(pr, 3, S_)
        errs.append(round(float(np.abs(np.array(R[2][:S_]) - want).max()), 4) if ce._is_periodic(R) and len(R[2]) == S_ + 3 else -1)
    R7 = ce.uniform_rebuild_periodic(pr, 3, 7)
    check("Rebuild Uniform on a closed curve: periodic, Alias' CVs within 0.45 mm (5 and 4 spans), 7 spans unchanged",
          all(0 <= e < 0.45 for e in errs) and R7 == pr and ce.periodic_spans(pr) == 7, errs)
    # Planarize Hull as Alias (alias_check/HULL_PLANARIZE_2027.md): All U, Best fit, Closest point, edges off / on
    se = sys.modules[M + ".surfedit"]
    Zp = [[0, 3, 5, 2], [4, 9, 12, 6], [2, 10, 14, 7], [5, 8, 9, 3], [1, 2, 4, 0]]
    DXp = [[0, 2, -1, 3], [1, -2, 2, 0], [-2, 1, 3, -1], [2, 0, -3, 1], [0, 1, -1, 2]]
    DYp = [[0, -1, 2, 0], [2, 1, -2, 3], [-1, 3, 0, -2], [1, -2, 1, 2], [0, 2, -1, 1]]
    Sph = (3, 3, [0.0, 0, 0, 0, 1, 2, 2, 2, 2], [0.0] * 4 + [1.0] * 4, 5, 4,
           [(30.0 * i + DXp[i][j], 30.0 * j + DYp[i][j], float(Zp[i][j])) for i in range(5) for j in range(4)], None)
    Hn = np.array(se.planarize_hull(Sph, "ALL_U", False)[6]).reshape(5, 4, 3)
    He = np.array(se.planarize_hull(Sph, "ALL_U", True)[6]).reshape(5, 4, 3)
    wantN = {(1, 1): (30.62028, 31.028, 9.03618), (1, 2): (30.29166, 57.98175, 11.97641), (2, 1): (61.24385, 33.00382, 9.88316),
             (2, 2): (62.8317, 59.99736, 14.08064), (3, 1): (89.41645, 27.98434, 7.57931), (3, 2): (87.33302, 61.00894, 9.24008)}
    wantE = {(0, 1): (0.2006, 29.08531, 1.86004), (0, 2): (-0.45006, 61.97393, 5.3484), (4, 1): (120.19802, 32.01269, 1.5508),
             (4, 2): (119.19271, 58.99695, 4.10794)}
    G0 = np.array(Sph[6]).reshape(5, 4, 3)
    eN = max(float(np.abs(Hn[i, j] - w).max()) for (i, j), w in wantN.items())
    eE = max(float(np.abs(He[i, j] - w).max()) for (i, j), w in list(wantN.items()) + list(wantE.items()))
    same = float(np.abs(Hn[[0, 4]] - G0[[0, 4]]).max()) + float(np.abs(Hn[:, [0, 3]] - G0[:, [0, 3]]).max())
    check("Planarize Hull as Alias: All U rows through their end CVs, least-squares plane, closest point; edges off / on",
          eN < 2e-5 and eE < 2e-5 and same == 0.0, (eN, eE, same))
    Ha = np.array(se.planarize_hull(Sph, "ALL_U", False, None, "ADAPTIVE")[6]).reshape(5, 4, 3)
    wantA = {(1, 1): (30.61829, 31.15868, 9.07934), (1, 2): (30.29384, 57.88993, 11.88993), (2, 1): (61.29106, 32.94982, 9.97993),
             (2, 2): (62.81191, 59.99216, 14.03918), (3, 1): (89.06176, 28.16177, 8.06471), (3, 2): (87.57169, 60.96427, 8.91067)}
    eA = max(float(np.abs(Ha[i, j] - w).max()) for (i, j), w in wantA.items())
    check("Planarize Hull Project Vector Adaptive as Alias: each CV along its hull leg nearest the plane's normal", eA < 2e-5, eA)
    Hb = np.array(se.planarize_hull(Sph, "ALL_U", True, None, "BOUNDARY")[6]).reshape(5, 4, 3)
    Hae = np.array(se.planarize_hull(Sph, "ALL_U", True, None, "ADAPTIVE")[6]).reshape(5, 4, 3)
    wantB = {(1, 1): (30.610612, 31.200816, 9.602449), (1, 2): (30.293929, 58.206796, 11.638106),
             (2, 1): (61.291059, 32.949817, 9.979927), (2, 2): (62.811915, 59.992163, 14.039184),
             (3, 1): (88.973008, 27.867485, 8.198773), (3, 2): (87.57169, 60.964269, 8.910674)}
    wantBE = {(0, 1): (-0.210525, 28.82996, 2.489879), (0, 2): (-0.322976, 61.917936, 5.143611),
              (4, 1): (119.815378, 31.847146, 2.229282), (4, 2): (119.277198, 58.982675, 3.956688)}
    eB = max(float(np.abs(Hb[i, j] - w).max()) for (i, j), w in list(wantB.items()) + list(wantBE.items()))
    eAE = max(float(np.abs(Hae[i, j] - w).max()) for (i, j), w in list(wantA.items()) + list(wantBE.items()))
    check("Planarize Hull Closest boundary and Adaptive with Include Edges as Alias (legs toward the boundary; edge rows inward)",
          eB < 2e-5 and eAE < 2e-5, (eB, eAE))
    # Type Single (Alias' default: one picked hull; the per-row rule of All U, not compared on its own): row 2 as in
    # All U (Closest point / Adaptive), the other rows unchanged; a column (v index 1) through its end CVs
    H1 = np.array(se.planarize_one(Sph, "U", 2, None, "CLOSEST")[6]).reshape(5, 4, 3)
    H1a = np.array(se.planarize_one(Sph, "U", 2, None, "ADAPTIVE")[6]).reshape(5, 4, 3)
    e1 = max(float(np.abs(H1[2, j] - wantN[(2, j)]).max()) for j in (1, 2))
    e1a = max(float(np.abs(H1a[2, j] - wantA[(2, j)]).max()) for j in (1, 2))
    rest = float(np.abs(np.delete(H1, 2, axis=0) - np.delete(G0, 2, axis=0)).max())
    Hc = np.array(se.planarize_one(Sph, "V", 1, None, "CLOSEST")[6]).reshape(5, 4, 3)
    col = Hc[:, 1]
    nrm = np.cross(col[4] - col[0], col[2] - col[0])
    flat = max(abs(float((q - col[0]) @ nrm)) / np.linalg.norm(nrm) for q in col)
    ends = float(np.abs(col[[0, 4]] - G0[[0, 4], 1]).max())
    # the operator in Edit Mode on a picked hull (row 2)
    se_ob = root.create_cage("SMOKE_phull", (3, 3, Sph[2], Sph[3], 5, 4, [tuple(c * k for c in q) for q in Sph[6]], None),
                             [ctx.collection])
    root.rebuild_display(se_ob)
    ops_ok, info = False, None
    try:
        pick([se_ob])
        ctx.view_layer.objects.active = se_ob
        win = ctx.window_manager.windows[0]
        area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
        region = next(r_ for r_ in area.regions if r_.type == 'WINDOW')
        with ctx.temp_override(window=win, area=area, region=region):
            bpy.ops.surfcore.controls(show=True)
            root._busy = True               # no selection sync: the display child stays out of Edit Mode
            try:
                for o_ in list(ctx.selected_objects):
                    if o_ is not se_ob:
                        o_.select_set(False)
                bpy.ops.object.mode_set(mode='EDIT')
            finally:
                root._busy = False
            import bmesh
            bm = bmesh.from_edit_mesh(se_ob.data)
            bm.verts.ensure_lookup_table()
            for v in bm.verts:
                v.select = 8 <= v.index < 12
            bmesh.update_edit_mesh(se_ob.data)
            r = bpy.ops.surfcore.planarize_hull(project="CLOSEST", plane="BEST")
            bpy.ops.object.mode_set(mode='OBJECT')
        Hs = np.array(st.surface_world(se_ob.name)[6]).reshape(5, 4, 3) / k
        info = (r, float(np.abs(Hs[2, 1:3] - [wantN[(2, 1)], wantN[(2, 2)]]).max()),
                float(np.abs(np.delete(Hs, 2, axis=0) - np.delete(G0, 2, axis=0)).max()))
        ops_ok = r == {'FINISHED'} and info[1] < 2e-4 and info[2] < 2e-4
    except Exception as e:  # noqa: BLE001
        info = repr(e)
        if ctx.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
    # Single with several hulls (Alias: Shift picks hulls on several surfaces, all onto one plane; not compared):
    # row 2 of the test surface and row 1 of a copy moved 200 mm in y: one plane through the first and last end CV
    G1 = G0 + np.array([0.0, 200.0, 5.0])
    Q2 = se.planarize_common([(G0.copy(), ("U", 2)), (G1.copy(), ("U", 1))], None, "ADAPTIVE")
    allq = np.vstack(Q2)
    a_, b_ = allq[0], allq[-1]
    e_ = (b_ - a_) / np.linalg.norm(b_ - a_)
    W_ = [(q - a_) - ((q - a_) @ e_) * e_ for q in allq]
    nn = np.linalg.svd(np.array(W_))[2][-1]
    flat2 = max(abs(float(w @ nn)) for w in W_)
    fixed2 = float(np.abs(allq[0] - G0[2, 0]).max()) + float(np.abs(allq[-1] - G1[1, 3]).max())
    lines = (se.hull_lines(list(range(8, 12)), 5, 4), se.hull_lines([1, 5, 9, 13, 17], 5, 4),
             se.hull_lines(list(range(4, 12)), 5, 4), se.hull_lines([0, 5], 5, 4))
    # U And V Iterations (Alias: 1): more passes leave the rows nearer planar after the V pass moved them
    def worst_row(H):
        out = 0.0
        for i in range(1, 4):
            r = H[i]
            e2 = (r[-1] - r[0]) / np.linalg.norm(r[-1] - r[0])
            W2 = np.array([(q - r[0]) - ((q - r[0]) @ e2) * e2 for q in r])
            out = max(out, float(np.linalg.svd(W2)[1][-1]))
        return out
    it1 = worst_row(np.array(se.planarize_hull(Sph, "U_AND_V", False, None, "CLOSEST", 1)[6]).reshape(5, 4, 3))
    it8 = worst_row(np.array(se.planarize_hull(Sph, "U_AND_V", False, None, "CLOSEST", 8)[6]).reshape(5, 4, 3))
    # Check Deviation (Alias: "Maximum deviation is ..."): the largest distance on the same parameters
    Ssh = (*Sph[:6], [(x, y, z + 3.0) for x, y, z in Sph[6]], None)
    Spl = se.planarize_hull(Sph, "ALL_U", False, None, "ADAPTIVE")
    dv = (se.surface_deviation(Sph, Sph), se.surface_deviation(Sph, Ssh), se.surface_deviation(Sph, Spl))
    maxcv = float(np.abs(np.array(Spl[6]) - np.array(Sph[6])).max())
    se.set_proxy([G0])
    nprox = len(se._proxy["lines"])
    se.set_proxy([])
    prox_ok = nprox == 2 * (5 * 3 + 4 * 4) and se._proxy["lines"] == []
    check("Planarize Hull Proxy Display: the original hull's 31 lines drawn, cleared again", prox_ok, nprox)
    check("Planarize Hull Check Deviation: 0 for the same surface, 3 mm for a 3 mm shift, above 0 and below the largest CV "
          "move after planarizing", dv[0] == 0.0 and abs(dv[1] - 3.0) < 1e-9 and 0 < dv[2] < maxcv * 3 ** 0.5, (dv, maxcv))
    check("Planarize Hull Single with two hulls on two surfaces: one plane through the first and last end CV; hull lines "
          "from picked CVs; U And V Iterations converge",
          flat2 < 1e-9 and fixed2 < 1e-12 and lines == ([("U", 2)], [("V", 1)], [("U", 1), ("U", 2)], [])
          and it8 < it1, (flat2, fixed2, lines, it1, it8))
    check("Planarize Hull Single: one hull row as All U (Closest point, Adaptive), the rest unchanged; a column planar "
          "through its end CVs; the operator on a picked hull in Edit Mode",
          e1 < 2e-5 and e1a < 2e-5 and rest == 0.0 and flat < 1e-9 and ends < 1e-9 and ops_ok,
          (e1, e1a, rest, flat, ends, info))
    # Detach on a closed (periodic) curve as Alias: one open curve from the click point round to it, knots kept
    Pc = [(0, 0, 0), (40, -20, 0), (90, 0, 5), (100, 50, 0), (50, 80, -5), (0, 60, 0), (-10, 20, 0)]
    R = ce.detach_periodic(ce.close_curve((3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], Pc, None)), 1.48994)
    want = [(92.83869, 24.76847, 2.329137), (94.199188, 32.197862, 1.7002), (91.834333, 54.8994, -0.816567), (50, 80, -5),
            (0, 60, 0), (-10, 20, 0), (0, 0, 0), (40, -20, 0), (81.499, -3.4004, 4.1499), (91.531859, 17.632139, 2.933265),
            (92.83869, 24.76847, 2.329137)]
    ok = (len(R[2]) == 11 and np.abs(np.array(R[2]) - want).max() < 1e-5 and abs(R[1][0] - 1.48994) < 1e-12
          and abs(R[1][-1] - 8.48994) < 1e-12 and sorted(set(R[1]))[1:-1] == [2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
    check("Detach on a closed curve as Alias: one open curve at the click point, the knot values kept, Alias' CVs", ok, R[1])
    made = []
    try:
        crv = mk("close_c", P1)
        made.append(crv)
        pick([crv])
        r = bpy.ops.surfcore.curve_close('EXEC_DEFAULT', preserve_shape=True)
        R = ce.world(crv)
        dev = max(float(np.linalg.norm(np.array(sc.curve_eval(R, u, 0)[0]) / k - np.array(sc.curve_eval((3, kn1, P1, None), u, 0)[0])))
                  for u in np.linspace(0, 4, 21))
        check("Close operator: Preserve Shape gives a periodic curve through the old shape", r == {'FINISHED'}
              and ce._is_periodic(R) and dev < 1e-6, dev)
    finally:
        for o in made:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)


def t_variable_offset_alias():
    """Variable Surface Offset as Alias 2027.1 (alias_check/OFFSET_2027.md): Corner 1..4 = U0 V0, U1 V0, U1 V1,
    U0 V1 (5 mm each by default); on a bicubic plate all 5 mm gives Alias' 16 CVs within 0.001 mm; 5 / 10 / 15 / 2
    gives 1 x 1 span as Alias, the corners exact, the inside within 0.011 mm (Alias' CV Offset rule with the bilinear
    distance; before 0.094). Alias 2027.1, 2026-12-14: a flat plate gets exactly the bilinear distances at the
    Greville points; a 2 x 1-span surface keeps its knots (0 1 2), CVs within 0.17 mm (before 0.456)."""
    import importlib
    stm = importlib.import_module(root.__name__ + ".surftools")
    names = [stm.SURFCORE_OT_variable_offset.__annotations__[n].keywords["name"] for n in ("d00", "d10", "d11", "d01")]
    check("Variable Surface Offset: Alias' option names Corner 1..4", names == ["Corner 1", "Corner 2", "Corner 3",
                                                                                "Corner 4"], names)
    P = [(1400 + 40 * i, -460 + 80 / 3 * j, 2.0 * (i in (1, 2)) + 1.0 * (j in (1, 2))) for i in range(4) for j in range(4)]
    kv = [0.0] * 4 + [1.0] * 4
    ob = root.create_cage("SMOKE_vo_plate", (3, 3, kv, kv, 4, 4, [tuple(c * k for c in q) for q in P], None),
                          [ctx.collection])
    root.rebuild_display(ob)
    U = [[(1399.75049, -460.18713, 4.99026), (1399.75025, -433.39577, 5.99493), (1399.75025, -406.60423, 5.99493),
          (1399.75049, -379.81287, 4.99026)],
         [(1439.91669, -460.18745, 6.99856), (1439.91661, -433.39587, 8.00325), (1439.91661, -406.60413, 8.00325),
          (1439.91669, -379.81255, 6.99856)],
         [(1480.08331, -460.18745, 6.99856), (1480.08339, -433.39587, 8.00325), (1480.08339, -406.60413, 8.00325),
          (1480.08331, -379.81255, 6.99856)],
         [(1520.24951, -460.18713, 4.99026), (1520.24975, -433.39577, 5.99493), (1520.24975, -406.60423, 5.99493),
          (1520.24951, -379.81287, 4.99026)]]
    V = [[(1399.75049, -460.18713, 4.99026), (1399.80011, -433.38329, 4.99687), (1399.85015, -406.62919, 3.9979),
          (1399.90019, -379.92515, 1.99611)],
         [(1439.88888, -460.24991, 8.66708), (1439.8906, -433.41538, 9.56388), (1439.89238, -406.58595, 9.45714),
          (1439.89421, -379.76225, 8.34721)],
         [(1480.13889, -460.3126, 10.3332), (1480.15203, -433.44735, 12.12157), (1480.16507, -406.54286, 12.90425),
          (1480.17798, -379.59927, 12.67889)],
         [(1520.49903, -460.37427, 9.98053), (1520.58279, -433.47905, 12.65743), (1520.66619, -406.50014, 14.32234),
          (1520.74854, -379.4386, 14.97079)]]
    made = []
    try:
        for label, ds, A, tol_in in (("all 5 mm", (5, 5, 5, 5), U, 0.001), ("5 / 10 / 15 / 2", (5, 10, 15, 2), V, 0.011)):
            seen = {o.name for o in bpy.data.objects}
            pick([ob])
            r = bpy.ops.surfcore.variable_offset('EXEC_DEFAULT', d00=ds[0] * k, d10=ds[1] * k, d11=ds[2] * k,
                                                 d01=ds[3] * k)
            new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
            made.extend(o.name for o in bpy.data.objects if o.name not in seen)
            ok, info = r == {'FINISHED'} and len(new) == 1, r
            if ok:
                W = se_mod().sworld(new[0])
                H = np.array(W[6]).reshape(W[4], W[5], 3) / k
                ok = (W[0], W[1], H.shape) == (3, 3, (4, 4, 3))
                info = (W[0], W[1], H.shape)
                if ok:
                    D = np.linalg.norm(H - np.array(A), axis=2)
                    corner = float(D[[0, 0, -1, -1], [0, -1, 0, -1]].max())
                    info = (round(corner, 6), round(float(D.max()), 5))
                    ok = corner < 1e-3 and D.max() < tol_in
            check(f"Variable Surface Offset as Alias ({label}): 1 x 1 span, corners exact, CVs within {tol_in} mm",
                  ok, info)
        # Alias 2027.1 on a flat bicubic plate (40 mm x 80/3 mm CV steps), corners 5 / 10 / 15 / 2: every CV at
        # the bilinear distance of its Greville point, along the normal (z)
        flat = [[(40 * i, 80 / 3 * j, 0) for j in range(4)] for i in range(4)]
        Sf = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
              [tuple(x * k for x in q) for row in flat for q in row], None)
        rf, _spf, _df = st.surface_offset_fit(Sf, tuple(x * k for x in (5, 10, 2, 15)), 0.1 * k)
        Hf = np.array(rf[6]).reshape(rf[4], rf[5], 3) / k
        want = [[5.0, 4.0, 3.0, 2.0], [6.66667, 6.55556, 6.44444, 6.33333], [8.33333, 9.11111, 9.88889, 10.66667],
                [10.0, 11.66667, 13.33333, 15.0]]
        dz = float(np.abs(np.abs(Hf[:, :, 2]) - np.array(want)).max()) if Hf.shape == (4, 4, 3) else None
        check("Variable Surface Offset as Alias (flat plate 5 / 10 / 15 / 2): the bilinear distance at each CV's "
              "Greville point", dz is not None and dz < 1e-4, (rf[4], rf[5], dz))
        # Alias 2027.1 on a 2 x 1-span bicubic (u knots 0 1 2; CVs 30 mm x 80/3 mm steps, z table), same corners
        Z2 = [[0, 1, 1, 0], [2, 4, 3, 1], [3, 5, 6, 2], [1, 3, 4, 2], [0, 1, 2, 0]]
        S2 = (3, 3, [0, 0, 0, 0, 1, 2, 2, 2, 2], [0, 0, 0, 0, 1, 1, 1, 1], 5, 4,
              [tuple(x * k for x in (2000 + 30 * i, -460 + 80 / 3 * j, Z2[i][j])) for i in range(5) for j in range(4)], None)
        A2 = [[(1999.66764, -460.18695, 4.98544), (1999.5832, -433.3831, 4.98151), (1999.84788, -406.62917, 3.99959),
               (1999.93342, -379.92509, 1.99749)],
              [(2029.70898, -460.42011, 7.82042), (2029.66335, -433.40279, 9.29492), (2029.71898, -406.51214, 7.72326),
               (2029.86675, -379.812, 5.1573)],
              [(2060.12462, -460.56013, 10.47697), (2060.06274, -433.56138, 12.81876), (2059.93376, -406.39141, 14.25789),
               (2059.85881, -378.70273, 10.47173)],
              [(2090.38634, -460.70239, 10.13166), (2090.5744, -433.70028, 13.38363), (2090.62732, -406.50199, 15.59902),
               (2090.50817, -378.97154, 14.7861)],
              [(2120.33291, -460.37453, 9.98744), (2120.73478, -433.62461, 12.6511), (2120.90223, -406.49987, 15.34318),
               (2120.995, -378.88062, 14.92504)]]
        r2, _sp2, _d2 = st.surface_offset_fit(S2, tuple(x * k for x in (5, 10, 2, 15)), 0.1 * k)
        H2 = np.array(r2[6]).reshape(r2[4], r2[5], 3) / k
        e2 = float(np.linalg.norm(H2 - np.array(A2), axis=2).max()) if H2.shape == (5, 4, 3) else None
        check("Variable Surface Offset as Alias (2 x 1 spans): the original's knots, CVs within 0.17 mm of Alias' "
              "(before 0.456)", e2 is not None and e2 < 0.17 and [round(x, 9) for x in r2[2]] == [0, 0, 0, 0, 1, 2, 2, 2, 2],
              (round(e2, 5) if e2 is not None else None, r2[2]))
    finally:
        for n in made + [ob.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_variable_offset():
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 0, 0), (0, 0.1, 0), (0.2, 0, 0), (0.2, 0.1, 0)], None)
    r, _sp, _d = st.surface_offset_fit(S, tuple(x * k for x in (2, 10, 4, 20)), 0.1 * k)
    z = [sc.surface_eval(r, [uv])[0][0][2] / k for uv in ((0, 0), (1, 0), (0, 1), (1, 1), (0.5, 0.5))]
    check("Variable Surface Offset: corner distances 2/10/4/20 mm, bilinear between", np.allclose(z, [2, 10, 4, 20, 9], atol=1e-6),
          str(np.round(z, 4)))



def t_distance_locator_offset():
    """Distance locator as Alias 2027.1: a new one has the offset factor 30 (AlDistanceLocator.offset()); the
    dimension line lies 0.1176 mm per unit beside the points (30 -> 3.528 mm); the factor and the length convert
    both ways; the measured points and the label are not touched."""
    ms = sys.modules[M + ".measure"]
    obs, info, ok = [], {}, False
    try:
        ob = ms.make_distance(ctx, (0.0, 9900 * k, 0.0), (60 * k, 9900 * k, 0.0))
        obs.append(ob)
        d = json.loads(ob[ms.LOC_KEY])
        length = ms.dimension_offset(ctx.scene, d.get("offset", 0))
        info = {"offset": d.get("offset"), "mm": round(length / k, 6), "label": d.get("label"),
                "back": round(ms.offset_factor(ctx.scene, 7.03 * k), 2)}
        ok = (d.get("offset") == 30.0 and abs(length / k - 3.528) < 1e-6 and d.get("label") == "60.0"
              and info["back"] == 59.78 and abs(d["pts"][0][0] / k) < 1e-6 and abs(d["pts"][1][0] / k - 60) < 1e-6)
    finally:
        for o in obs:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o)
    check("Distance locator offset as Alias: factor 30 by default = 3.528 mm beside the points; 7.03 mm = "
          "factor 59.78; points and label unchanged", ok, str(info))


def t_transform_buttons_alias():
    """Mouse buttons of Scale and Rotate as Alias 2027.1 (alias_check/TRANSFORM_2027.md, orthographic window):
    Scale left = uniform, middle = horizontal only, right = vertical only; Rotate 0.1 degree per pixel."""
    from types import SimpleNamespace
    from mathutils import Matrix
    pk = sys.modules[M + ".picking"]
    obs, res, ok = [], {}, False
    try:
        pts = [((50 * i) * k, (9700 + 40 * j) * k, 0.0) for i in range(2) for j in range(2)]
        ob = root.create_cage("SMOKE_xbtn", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
        M0 = ob.matrix_world.copy()
        cx = SimpleNamespace(area=SimpleNamespace(header_text_set=lambda s: None))

        def drag(kind, button, d):
            ob.matrix_world = M0
            f = SimpleNamespace(start=(0.0, 0.0), kind=kind, button=button, ortho=True,
                                pivot=np.array(M0.translation), view_x=np.array([1.0, 0.0, 0.0]),
                                view_y=np.array([0.0, 1.0, 0.0]), pix=1.0, mods=(False, False), edit=False,
                                targets=[(ob, M0.copy())], np_axes=[(0, 1)])
            f._set = lambda A: pk.SURFCORE_OT_mouse._set(f, A)
            pk.SURFCORE_OT_mouse._apply(f, cx, d)
            loc, rot, sca = ob.matrix_world.decompose()
            return [round(v, 6) for v in sca], [round(float(np.degrees(a)), 4) + 0.0 for a in rot.to_euler('XYZ')]

        res["scale_left"] = drag("SCALE", 'LEFTMOUSE', (100.0, 0.0))[0]
        res["scale_middle"] = drag("SCALE", 'MIDDLEMOUSE', (100.0, 0.0))[0]
        res["scale_right"] = drag("SCALE", 'RIGHTMOUSE', (0.0, 100.0))[0]
        res["rotate_left"] = drag("ROTATE", 'LEFTMOUSE', (100.0, 0.0))[1]
        res["rotate_right"] = drag("ROTATE", 'RIGHTMOUSE', (60.0, 0.0))[1]
        ok = (res["scale_left"] == [1.5, 1.5, 1.5] and res["scale_middle"] == [1.5, 1.0, 1.0]
              and res["scale_right"] == [1.0, 1.5, 1.0] and res["rotate_left"] == [10.0, 0.0, 0.0]
              and res["rotate_right"] == [0.0, 0.0, 6.0])
    finally:
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Transform buttons as Alias (orthographic): Scale left uniform, middle horizontal, right vertical; "
          "Rotate 0.1 degree per pixel (100 px = 10 deg X, 60 px right = 6 deg Z)", ok, str(res))


def t_history_edit():
    """Query Edit on an object with construction history (Alias: left click opens the tool with its stored options):
    the history window lists the offset's options (Distance as a length, Tolerance, Create Trim, Edge Accuracy) and a
    changed distance rebuilds the offset from its original."""
    hi = sys.modules[M + ".history"]
    obs, info, ok = [], {}, False
    try:
        pts = [((50 * i) * k, (9500 + 40 * j) * k, 0.0) for i in range(2) for j in range(2)]
        ob = root.create_cage("SMOKE_hed", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
        seen = {o.name for o in bpy.data.objects}
        pick([ob])
        r = bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=5 * k)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        obs += new
        O = new[0] if len(new) == 1 else None
        spec = hi.history_spec(O)
        kinds = {key: kind for key, kind, _v in hi.editable_options(spec)} if spec else {}
        n = hi.fill_options(ctx, O, spec) if spec else 0
        z0 = z1 = None
        if n:
            S = root.surface_tuple(O, world=True)
            z0 = round(float(sc.surface_eval(S, [(0.5, 0.5)])[0][0][2]) / k, 6)
            for it in ctx.window_manager.surfcore_history_options:
                if it.key == "distance":
                    it.length = it.length / 5 * 8
            r2 = bpy.ops.surfcore.history_edit('EXEC_DEFAULT', target=O.name)
            S = root.surface_tuple(O, world=True)
            z1 = round(float(sc.surface_eval(S, [(0.5, 0.5)])[0][0][2]) / k, 6)
            info["r2"] = r2
        d = json.loads(O[st.BUILD_KEY]).get("distance") if O else None
        info.update(r=r, kinds=kinds, z=(z0, z1), distance=None if d is None else round(abs(d) / k, 6),
                    plain=hi.history_spec(ob) is None)
        ok = (r == {'FINISHED'} and spec is not None and spec.get("tool") == "OFFSET"
              and kinds.get("distance") == "LENGTH" and kinds.get("tolerance") == "LENGTH"
              and kinds.get("create_trim") == "BOOL" and "surfaces" not in kinds and "mode" not in kinds
              and abs(abs(z0) - 5) < 1e-5 and abs(abs(z1) - 8) < 1e-5 and abs(info["distance"] - 8) < 1e-5
              and info["plain"] and info.get("r2") == {'FINISHED'})
    finally:
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Query Edit history window: an offset lists Distance / Tolerance / Create Trim; distance 5 -> 8 mm "
          "rebuilds it 8 mm from the original; a plain surface has no history", ok, str(info))


def t_variable_offset_corners():
    """Variable Surface Offset's corner manipulators (Alias' Control window manipulators): an arrow at each corner of
    the original along the offset direction, as long as the corner's distance; a changed distance rebuilds the offset
    (its spec corners) and moves that corner."""
    vm = sys.modules[M + ".varoffman"]
    obs, info, ok = [], {}, False
    try:
        pts = [((50 * i) * k, (9300 + 40 * j) * k, 0.0) for i in range(2) for j in range(2)]
        ob = root.create_cage("SMOKE_vom", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
        seen = {o.name for o in bpy.data.objects}
        pick([ob])
        r = bpy.ops.surfcore.variable_offset('EXEC_DEFAULT', d00=5 * k, d10=5 * k, d01=5 * k, d11=5 * k)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        obs += new
        loaded = r == {'FINISHED'} and len(new) == 1 and vm.load(new[0].name)
        tips0 = [list(np.round(np.array(b) / k, 6)) for _a, b in vm._arrows()] if loaded else None
        changed = loaded and vm.apply_corners(ctx, [5 * k, 10 * k, 2 * k, 15 * k])
        S = root.surface_tuple(new[0], world=True) if new else None
        z = [round(float(sc.surface_eval(S, [uv])[0][0][2]) / k, 6) for uv in ((0, 0), (1, 0), (0, 1), (1, 1))] if S else None
        spec = json.loads(new[0][st.BUILD_KEY]) if new else {}
        info = {"r": r, "tips0": tips0, "z": z, "corners": [round(c / k, 6) for c in spec.get("corners", [])]}
        ok = (loaded and changed and all(abs(t_[2] - 5) < 1e-6 for t_ in tips0) and z == [5, 10, 2, 15]
              and info["corners"] == [5, 10, 2, 15]
              and [round(float(b[2]) / k, 6) for _a, b in vm._arrows()] == [5, 10, 2, 15])
    finally:
        vm._state.update(running=False, offset=None, dirs=None)
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Variable Surface Offset corner manipulators: arrows along the normal as long as the corners (5 mm); "
          "distances 5 / 10 / 2 / 15 rebuild the offset with those corners", ok, str(info))


def t_combine_surfaces():
    mf = sys.modules[M + ".meshfit"]
    pts = []
    for i in range(4):
        for j in range(4):
            z = 40 if (i, j) in ((1, 1), (2, 2)) else (15 if (i, j) == (1, 2) else 0)
            pts.append((i * 100 * k, j * 80 * k, z * k))
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    a, b = sc.surface_split(S, "u", 0.4)
    pieces = []
    for half in (a, b):
        c, d = sc.surface_split(half, "v", 0.55)
        pieces += [c, d]
    pieces[2] = st._transposed(pieces[2])
    F, (su, sv), dev = mf.combine_surfaces(pieces, 0.1 * k)
    fp = sc.surface_eval(F, [(u, v) for u in np.linspace(0, 1, 11) for v in np.linspace(0, 1, 11)])[0]
    d = max(sc.surface_closest(S, tuple(p))[2] for p in fp)
    check("Combine Surfaces: four pieces of one surface give 1 x 1 spans within 0.01 mm", (su, sv) == (1, 1) and d < 0.01 * k,
          f"{su} x {sv}, {d / k:.4f} mm")


    # Extend (Alias 2027 help): Lock U extends Edges 1 and 3 by 10 mm, Edge 2 is cut back by 10 mm
    obs = []
    try:
        for name, x0 in (("SMOKE_cbe1", 0), ("SMOKE_cbe2", 50)):
            pts = [((x0 + 50 * i) * k, (9100 + 100 * j) * k, 0.0) for i in range(2) for j in range(2)]
            ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
            root.rebuild_display(ob)
            obs.append(ob)
        seen = {o.name for o in bpy.data.objects}
        pick(obs)
        r = bpy.ops.surfcore.combine_surfaces('EXEC_DEFAULT', ext_1=10 * k, lock_u=True, ext_2=-10 * k)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        obs += [o for o in bpy.data.objects if o.name not in seen and o.parent is None]
        ext = None
        if r == {'FINISHED'} and len(new) == 1:
            W = se_mod().sworld(new[0])
            uv = [(W[2][0] + (W[2][-1] - W[2][0]) * a, W[3][0] + (W[3][-1] - W[3][0]) * b) for a in (0, 1) for b in (0, 1)]
            P = np.array(sc.surface_eval(W, uv)[0]) / k
            ext = sorted(np.round(P.max(axis=0)[:2] - P.min(axis=0)[:2], 3).tolist())
        check("Combine Surfaces Extend: Lock U +10 mm on Edges 1 and 3, Edge 2 -10 mm: 120 x 90 mm",
              ext is not None and abs(ext[0] - 90) < 1e-3 and abs(ext[1] - 120) < 1e-3, (r, ext))
    finally:
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)



def t_combine_surfaces_alias():
    """Combine Surfaces with Alias 2027.1's defaults (alias_check/COMBINE_SURFACES_2027.md): two bicubic patches
    side by side give one surface of degree 3 x 3 with 3 x 3 spans (Explicit Control), corners kept; Alias showed
    max=0.302 mm."""
    A = [[(400, 200, -0.0), (400, 233, 0.0), (400, 267, 0.0), (400, 300, 0.0)], [(433, 200, -1.107051), (433, 233, 1.876532), (433, 267, 3.928197), (433, 300, 3.877786)], [(467, 200, -1.903325), (467, 233, 3.226275), (467, 267, 6.753652), (467, 300, 6.666981)], [(500, 200, -2.108273), (500, 233, 3.573676), (500, 267, 7.480877), (500, 300, 7.384874)]]
    B = [[(500, 200, -2.108273), (500, 233, 3.573676), (500, 267, 7.480877), (500, 300, 7.384874)], [(533, 200, -2.313221), (533, 233, 3.921077), (533, 267, 8.208102), (533, 300, 8.102766)], [(567, 200, 2.257335), (567, 233, 4.258871), (567, 267, 5.63523), (567, 300, 5.601412)], [(600, 200, -1.596377), (600, 233, -2.68417), (600, 267, -3.432192), (600, 300, -3.413813)]]
    obs = []
    for name, G in (("SMOKE_cba", A), ("SMOKE_cbb", B)):
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
             [tuple(c * k for c in G[i][j]) for i in range(4) for j in range(4)], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
    pick(obs)
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.combine_surfaces('EXEC_DEFAULT')
    new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
    ok, info = False, None
    if r == {'FINISHED'} and len(new) == 1:
        F = root.surface_tuple(new[0], True)
        spans = (len(set(F[2])) - 1, len(set(F[3])) - 1)
        P = np.array(F[6]).reshape(F[4], F[5], 3) / k
        corners = max(float(np.linalg.norm(P[a, b] - np.array(q))) for (a, b), q in
                      (((0, 0), A[0][0]), ((0, -1), A[0][3]), ((-1, 0), B[3][0]), ((-1, -1), B[3][3])))
        Sa = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
              [tuple(c * k for c in A[i][j]) for i in range(4) for j in range(4)], None)
        d = max(sc.surface_closest(F, tuple(p))[2] for p in sc.surface_eval(
            Sa, [(u, v) for u in np.linspace(0, 1, 6) for v in np.linspace(0, 1, 6)])[0]) / k
        ok = (F[0], F[1]) == (3, 3) and spans == (3, 3) and corners < 0.05 and d < 0.31
        info = ((F[0], F[1]), spans, round(corners, 4), round(d, 4))
    check("Combine Surfaces Alias defaults: degree 3 x 3, 3 x 3 spans, within Alias' 0.302 mm", ok, info)


def t_geometry_mapping():
    """Geometry Mapping as Alias 2027.1 (alias_check/GEOMETRY_MAPPING_2027.md): a 10 x 6 mm plate with a bump
    (CV x 0 / 1 / 4 / 10, y 0 / 2 / 4 / 6), a cubic curve with CVs (2, 1) ... (2, 5) mm; Alias' defaults Surface U X,
    V Y, Map Min 0 / 0, Max 10 / 10 mm."""
    made = []

    def plate(name, xs, ku):
        pts = [(x * k, y * k, (1.0 * k if (0 < i < len(xs) - 1 and j in (1, 2)) else 0.0))
               for i, x in enumerate(xs) for j, y in enumerate((0, 2, 4, 6))]
        S = (3, 3, ku, [0, 0, 0, 0, 1, 1, 1, 1], len(xs), 4, pts, None)
        ob = root.create_cage("SMOKE_gm_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        made.append(ob)
        return ob, S

    def run(curve, surf, **kw):
        pick([curve, surf])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.geometry_mapping('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]
        made.extend(new)
        uvs = [c for c in json.loads(new[0]["sc_cos"])["uv_curve"][2]] if new else []
        return r, new, uvs

    try:
        srf, S = plate("srf", (0, 1, 4, 10), [0, 0, 0, 0, 1, 1, 1, 1])
        crv = mk("gm_crv", [(2, 1, 0), (4, 1, 0), (6, 2, 0), (6, 4, 0), (4, 5, 0), (2, 5, 0)])
        made.append(crv)
        r, new, uvs = run(crv, srf)
        off = max(sc.surface_closest(S, tuple(p))[2] for p in sc.curve_polyline(ce.world(new[0]), 10)) if new else 1
        want = [(0.2, 0.1), (0.4, 0.1), (0.6, 0.2), (0.6, 0.4), (0.4, 0.5), (0.2, 0.5)]
        check("Geometry Mapping Parameter Base as Alias 2027.1: each CV at (x / 10, y / 10) in (u, v), the curve's "
              "degree and knots kept, on the surface", r == {'FINISHED'} and len(new) == 1 and off < 0.01 * k
              and np.allclose(uvs, want, atol=1e-9), f"{uvs} {off / k:.4f}")
        # Create History (Alias' option): the source curve moves 1 mm along X, the mapped curve follows (u + 0.1)
        mapped = new[0] if new else None
        crv.location.x += 1 * k
        ctx.view_layer.update()
        st.update_builds_using(crv.name)
        uv2 = json.loads(mapped["sc_cos"])["uv_curve"][2] if mapped is not None else []
        off2 = max(sc.surface_closest(S, tuple(p))[2] for p in sc.curve_polyline(ce.world(mapped), 10)) if mapped else 1
        check("Geometry Mapping Create History: the curve moves 1 mm along X, the mapped curve follows (u + 0.1), "
              "still on the surface", mapped is not None and "sc_build" in mapped and off2 < 0.01 * k
              and np.allclose(uv2, [(a + 0.1, b) for a, b in want], atol=1e-9), f"{uv2} {off2 / k:.4f}")
        crv.location.x -= 1 * k
        ctx.view_layer.update()
        r, new, uvs = run(crv, srf, mapping_type="ARC_LENGTH")
        alias = [(0.370493, 0.097279), (0.583037, 0.097062), (0.745336, 0.197513), (0.744394, 0.4),
                 (0.579476, 0.5), (0.362962, 0.5)]
        err = float(np.max(np.abs(np.array(uvs) - np.array(alias)))) if uvs else 1
        check("Geometry Mapping Arc Length Base as Alias 2027.1: the CVs at their share of the isoparms' arc length "
              "(Alias' (u, v) within 0.0015)", r == {'FINISHED'} and err < 0.0015, f"{err:.6f}")
        srf2, S2 = plate("srf2", (0, 1, 4, 7, 10), [0, 0, 0, 0, 1, 2, 2, 2, 2])
        r, new, uvs = run(crv, srf2)
        check("Geometry Mapping on a 2-span surface as Alias 2027.1: the map range onto the whole parameter range "
              "(u = x / 10 x 2)", r == {'FINISHED'} and np.allclose(uvs, [(2 * a, b) for a, b in want], atol=1e-9),
              str(uvs))
        far = mk("gm_far", [(15, 0, 0), (17, 0, 0), (19, 1, 0), (19, 3, 0), (17, 4, 0), (15, 4, 0)])
        made.append(far)
        r, new, uvs = run(far, srf)
        check("Geometry Mapping: a curve outside the map range is not mapped (Alias builds nothing)",
              r == {'CANCELLED'} and not new, str(r))
    finally:
        for o in made:
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


def t_intersect():
    A = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 0, 0), (0, 0.1, 0), (0.2, 0, 0), (0.2, 0.1, 0)], None)
    pts = [(i * 0.1 / 3 + 0.05, j * 0.12 / 3 - 0.01, (-0.03 + 0.06 * i / 3) + (0.01 if (i, j) in ((1, 1), (2, 2)) else 0)) for i in range(4) for j in range(4)]
    B = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    a = root.create_cage("SMOKE_ia", A, [ctx.collection]); root.rebuild_display(a)
    b = root.create_cage("SMOKE_ib", B, [ctx.collection]); root.rebuild_display(b)
    pick([a, b])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.intersect('EXEC_DEFAULT')
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]
    off = 1.0
    if new:
        cps = [p for o in new for p in sc.curve_polyline(ce.world(o), 10)]
        off = max(max(sc.surface_closest(A, tuple(p))[2], sc.surface_closest(B, tuple(p))[2]) for p in cps)
    check("Intersect: curves on both surfaces, within 0.01 mm of both", r == {'FINISHED'} and len(new) == 2 and off < 1e-5,
          f"{r} {len(new)} curves, {off / k:.4f} mm")



def t_place():
    pl = sys.modules[M + ".place"]
    src = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
    th = 0.7
    R = np.array([[np.cos(th), -np.sin(th), 0], [np.sin(th), np.cos(th), 0], [0, 0, 1]])
    dst = [tuple(R @ np.array(p) + np.array([2, 3, 1])) for p in src]
    err = 0.0
    for n in (1, 2, 3):
        Mx = pl.rigid(src[:n], dst[:n])
        err = max(err, float(np.abs(np.array([Mx[:3, :3] @ np.array(p) + Mx[:3, 3] for p in src[:n]]) - np.array(dst[:n])).max()))
    check("Place: 1, 2 and 3 point pairs land exactly (rigid)", err < 1e-12, f"{err:.2e}")
    # Alias' From / To Origin, Vector, Plane: targets not congruent with the sources (vector 5 long, plane point
    # off): the origin lands exactly, the vector point on the target direction, the plane point in the target plane
    dst2 = [(2, 3, 1), (2, 3, 6), (2, 9, 4)]
    Mx = pl.rigid(src, dst2)
    T = [Mx[:3, :3] @ np.array(p) + Mx[:3, 3] for p in src]
    ok = (np.allclose(T[0], dst2[0], atol=1e-12) and np.allclose(T[1], (2, 3, 2), atol=1e-12)
          and abs(T[2][0] - 2) < 1e-12 and T[2][1] > 3 and np.allclose(Mx[:3, :3] @ Mx[:3, :3].T, np.eye(3), atol=1e-12))
    check("Place with 3 pairs: Alias' Origin / Vector / Plane frame (no scaling)", ok, str(np.round(T, 6).tolist()))
    # Alias' Place Tool Control fields (From / To Origin, Vector): the clicks fill them, the options window re-runs
    # the tool with typed values
    C = mk("place_c", [(0, 7000, 0), (10, 7000, 0), (20, 7000, 0), (30, 7000, 0)])
    try:
        r = bpy.ops.surfcore.place_click('EXEC_DEFAULT', pairs=2, objects=json.dumps([C.name]),
                                         from_origin=(0, 7000 * k, 0), from_vector=(10 * k, 7000 * k, 0),
                                         to_origin=(100 * k, 0, 0), to_vector=(100 * k, 10 * k, 0))
        P = np.array(ce.world(C)[2]) / k
        check("Place with typed From / To Origin and Vector fields: moved to x 100 and turned 90 degrees (along +Y)",
              r == {'FINISHED'} and np.allclose(P[0], (100, 0, 0), atol=1e-6) and np.allclose(P[-1], (100, 30, 0), atol=1e-6),
              (r, np.round(P[[0, -1]], 4).tolist()))
    finally:
        bpy.data.objects.remove(C)



def t_mesh_tools():
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=10, y_segments=10, size=0.5)
    hole = [f for f in bm.faces if abs(f.calc_center_median().x - 0.05) < 0.06 and abs(f.calc_center_median().y - 0.05) < 0.06]
    bmesh.ops.delete(bm, geom=hole, context='FACES')
    me = bpy.data.meshes.new("SMOKE_grid")
    bm.to_mesh(me)
    bm.free()
    g = bpy.data.objects.new("SMOKE_grid", me)
    ctx.collection.objects.link(g)
    pick([g])
    bpy.ops.surfcore.mesh_boundaries('EXEC_DEFAULT')
    nb = len([o for o in ctx.selected_objects if "sc_curve" in o])
    pick([g])
    f0 = len(g.data.polygons)
    bpy.ops.surfcore.mesh_hole_fill('EXEC_DEFAULT', max_sides=20)
    check("Mesh Boundaries finds 2 borders, Mesh Hole Fill closes the hole", nb == 2 and len(g.data.polygons) == f0 + 1,
          f"{nb} borders, {f0} -> {len(g.data.polygons)} faces")



def t_mesh_cut():
    """Mesh palette as Alias' help: Mesh Intersect of a mesh with a surface gives a curve on the mesh, Mesh Cut splits
    the mesh along it into components (still one mesh), a closed curve cuts out a disc; Mesh Merge combines meshes
    without welding; Mesh Weld Vertices merges the coincident vertices."""
    import bmesh
    import math

    def grid(name, shift=(0, 0, 0)):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=20, y_segments=20, size=50 * k)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        for v in bm.verts:
            v.co.x += shift[0] * k
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ctx.collection.objects.link(ob)
        return ob
    g = grid("SMOKE_cutgrid")
    # a vertical plane x = 13.3 mm crossing the grid
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
         [tuple(c * k for c in q) for q in [(13.3, -80, -20), (13.3, 80, -20), (13.3, -80, 20), (13.3, 80, 20)]], None)
    wall = root.create_cage("SMOKE_cutwall", S, [ctx.collection])
    root.rebuild_display(wall)
    ctx.view_layer.update()
    pick([g, wall])
    r1 = bpy.ops.surfcore.mesh_intersect('EXEC_DEFAULT')
    cut1 = [o for o in ctx.selected_objects if "sc_curve" in o]
    xs = [float(p[0]) / k for p in ce.world(cut1[0])[2]] if cut1 else [0]
    pick([g] + cut1)
    r2 = bpy.ops.surfcore.mesh_cut('EXEC_DEFAULT')
    n1 = len({tuple(sorted(i)) for i in _components(g)})
    # a closed polygon (degree 1) round (-20, -20) mm, radius 12 mm
    ring = [(-20 + 12 * math.cos(a), -20 + 12 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 41)]
    c2 = ce.new_curve(ctx, "SMOKE_cutring", sc.curve_from_cvs([tuple(c * k for c in p) for p in ring], 1, "chord"))
    pick([g, c2])
    r3 = bpy.ops.surfcore.mesh_cut('EXEC_DEFAULT')
    comps = _components(g)
    n2 = len(comps)
    # the disc: its border lies on the circle
    disc = min(comps, key=len)
    V = np.array([g.data.vertices[i].co[:] for i in disc]) / k
    rad = np.hypot(V[:, 0] + 20, V[:, 1] + 20)
    ok_cut = r1 == {'FINISHED'} and r2 == {'FINISHED'} and r3 == {'FINISHED'} and n1 == 2 and n2 == 3 \
        and max(abs(x - 13.3) for x in xs) < 1e-4 and rad.max() < 12.0 + 1e-4 and len(g.data.polygons) > 800
    check("Mesh Intersect (mesh x surface) and Mesh Cut: a straight cut gives 2 components, a closed curve cuts out "
          "a disc (3), one mesh", ok_cut, f"{r1} {r2} {r3} comps {n1} {n2}, x {min(xs):.4f}..{max(xs):.4f}, "
          f"disc r max {rad.max():.4f}, faces {len(g.data.polygons)}")
    # a curved mesh: a ring projected onto a turned sphere (Mesh Project Curve, degree 3), then cut
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=50 * k)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    me = bpy.data.meshes.new("SMOKE_cutball")
    bm.to_mesh(me)
    bm.free()
    ball = bpy.data.objects.new("SMOKE_cutball", me)
    ctx.collection.objects.link(ball)
    ball.location = (200 * k, 100 * k, 0)
    ball.rotation_euler = (0.3, 0.2, 0.1)
    ctx.view_layer.update()
    ring2 = [((200 + 30 * math.cos(a)) * k, (100 + 30 * math.sin(a)) * k, 200 * k) for a in np.linspace(0, 2 * math.pi, 9)]
    c3 = ce.new_curve(ctx, "SMOKE_cutring2", sc.curve_from_cvs(ring2, 1, "chord"))
    pick([ball, c3])
    r6 = bpy.ops.surfcore.mesh_project_curve('EXEC_DEFAULT', sc_view=(0, 0, 1))
    pc = [o for o in ctx.selected_objects if "sc_curve" in o]
    pick([ball] + pc)
    r7 = bpy.ops.surfcore.mesh_cut('EXEC_DEFAULT')
    nb = len(_components(ball))
    check("Mesh Cut on a curved mesh along a projected curve: the cap comes off (2 components)",
          r6 == {'FINISHED'} and r7 == {'FINISHED'} and len(pc) == 1 and nb == 2, f"{r6} {r7} {len(pc)} curves, {nb}")
    _smoke_mesh_merge_alias(ctx, k, pick)
    _smoke_mesh_cut_alias(ctx, k, pick)
    _smoke_mesh_project_curve_alias(ctx, k, pick)
    _smoke_mesh_project_normal(ctx, k, pick)
    _smoke_cloud_to_mesh(ctx, k, pick)
    _smoke_mesh_bridge(ctx, k)
    _smoke_mesh_patch(ctx, k)
    _smoke_mesh_collar(ctx, k)
    _smoke_mesh_positioning(ctx, k)
    _smoke_mesh_theoretical(ctx, k)
    _smoke_disp_map_to_mesh(ctx, k, pick)
    _smoke_subdiv_to_mesh(ctx, k)
    h = grid("SMOKE_cutgrid2", (100, 0, 0))
    nv = len(g.data.vertices) + len(h.data.vertices)
    pick([g, h])
    r4 = bpy.ops.surfcore.mesh_merge('EXEC_DEFAULT')
    m = ctx.view_layer.objects.active
    merged = len(m.data.vertices)
    pick([m])
    r5 = bpy.ops.surfcore.mesh_weld_vertices('EXEC_DEFAULT')
    welded = len(m.data.vertices)
    n3 = len(_components(m))
    # the cut seams (doubled vertices) and the shared border at x = 50 mm are welded: one piece
    check("Mesh Merge keeps every vertex, Mesh Weld Vertices merges the coincident ones (cut seams and the shared "
          "border)", r4 == {'FINISHED'} and r5 == {'FINISHED'} and merged == nv and welded < merged and n3 == 1,
          f"{nv} -> {merged} -> {welded}, components {n3}")


def _smoke_mesh_merge_alias(ctx, k, pick):
    """Mesh Merge / Weld Vertices as Alias 2027.1 (alias_check/MESH_MERGE_2027.md): two 10 mm plates of two
    triangles side by side, the second moved 5 mm up: Merge gives 8 vertices and 4 triangles (nothing welded, the
    survivor keeps its transform); two plates sharing an edge, merged: Weld Vertices gives 6; nothing is picked
    after either."""
    def plates(tag, dz):
        obs = []
        for i, z in ((0, 0), (1, dz)):
            x0 = 10 * i * k
            me = bpy.data.meshes.new(f"SMOKE_mm{tag}{i}")
            me.from_pydata([(x0, 0, 0), (x0 + 10 * k, 0, 0), (x0 + 10 * k, 10 * k, 0), (x0, 10 * k, 0)], [],
                           [(0, 1, 2), (0, 2, 3)])
            ob = bpy.data.objects.new(f"SMOKE_mm{tag}{i}", me)
            ctx.collection.objects.link(ob)
            ob.location = (0, 0, z * k)
            obs.append(ob)
        ctx.view_layer.update()
        names = [o.name for o in obs]
        pick(obs)
        r = bpy.ops.surfcore.mesh_merge('EXEC_DEFAULT')
        left = [bpy.data.objects[n] for n in names if n in bpy.data.objects]
        return r, (left[0] if len(left) == 1 else None), len(ctx.selected_objects)
    r1, m, sel1 = plates("a", 5)
    zs = sorted({round((m.matrix_world @ v.co).z / k, 6) for v in m.data.vertices}) if m else None
    n1 = (len(m.data.vertices), len(m.data.polygons)) if m else None
    r0, w, _ = plates("b", 0)
    pick([w] if w else [])
    r2 = bpy.ops.surfcore.mesh_weld_vertices('EXEC_DEFAULT')
    n2 = (len(w.data.vertices), len(w.data.polygons)) if w else None
    sel2 = len(ctx.selected_objects)
    check("Mesh Merge / Weld Vertices as Alias: 8 vertices 4 triangles (the shared border doubled), welded 6; "
          "nothing picked after either",
          r1 == r0 == r2 == {'FINISHED'} and n1 == (8, 4) and zs == [0.0, 5.0] and n2 == (6, 4) and sel1 == sel2 == 0,
          f"{r1} {r2} {n1} {zs} {n2} picked {sel1} {sel2}")


def _smoke_mesh_cut_alias(ctx, k, pick):
    """Mesh Cut as Alias 2027.1 (alias_check/MESH_CUT_2027.md): a 40 x 20 mm plate of two triangles (diagonal
    (0,0)-(40,20)) cut along a line at x = 20 mm: 10 vertices, 6 triangles, 2 components, the curve deleted, nothing
    picked; then the left component Kept (5 / 3, x 0..20), Discarded (x 20..40) or Divided (a new mesh "subset" with
    x 0..20, the rest x 20..40)."""
    import bmesh

    def plate(tag):
        me = bpy.data.meshes.new(f"SMOKE_mc{tag}")
        me.from_pydata([(0, 0, 0), (40 * k, 0, 0), (40 * k, 20 * k, 0), (0, 20 * k, 0)], [], [(0, 1, 2), (2, 3, 0)])
        ob = bpy.data.objects.new(f"SMOKE_mc{tag}", me)
        ctx.collection.objects.link(ob)
        crv = ce.new_curve(ctx, f"SMOKE_mcline{tag}", sc.curve_from_cvs([(20 * k, 0, 0), (20 * k, 10 * k, 0),
                                                                          (20 * k, 20 * k, 0)], 1, "chord"))
        ctx.view_layer.update()
        cname = crv.name
        pick([ob, crv])
        r = bpy.ops.surfcore.mesh_cut('EXEC_DEFAULT')
        return ob, r, cname

    def xs(ob):
        return sorted({round((ob.matrix_world @ v.co).x / k, 4) for v in ob.data.vertices})
    ob, r0, cname = plate("a")
    n0 = (len(ob.data.vertices), len(ob.data.polygons))
    gone = cname not in bpy.data.objects
    sel0 = len(ctx.selected_objects)
    left = json.dumps([[10 * k, 5 * k, 0]])
    got = {}
    for act in ("KEEP", "DISCARD", "DIVIDE"):
        o, r, _c = (ob, r0, cname) if act == "KEEP" else plate(act[:2])
        before = set(bpy.data.objects.keys())
        r2 = bpy.ops.surfcore.mesh_cut_components('EXEC_DEFAULT', mesh=o.name, points=left, action=act)
        new = [bpy.data.objects[n] for n in set(bpy.data.objects.keys()) - before]
        got[act] = (r == r2 == {'FINISHED'}, len(o.data.vertices), len(o.data.polygons), xs(o),
                    [(n.name.split("#")[0], xs(n)) for n in new], len(ctx.selected_objects))
    ok = (r0 == {'FINISHED'} and n0 == (10, 6) and gone and sel0 == 0
          and got["KEEP"] == (True, 5, 3, [0.0, 20.0], [], 0)
          and got["DISCARD"] == (True, 5, 3, [20.0, 40.0], [], 0)
          and got["DIVIDE"] == (True, 5, 3, [20.0, 40.0], [("subset", [0.0, 20.0])], 0))
    for n in [n for n in bpy.data.objects.keys() if n.startswith("subset")]:
        o = bpy.data.objects[n]
        o.name = "SMOKE_" + n                    # the cleanup removes SMOKE_* objects
    check("Mesh Cut as Alias: 10 vertices 6 triangles, the curve deleted, nothing picked; Keep / Discard / Divide "
          "the left component (Divide: a new mesh \"subset\")", ok, f"{r0} {n0} curve gone {gone} picked {sel0} {got}")


def _smoke_mesh_project_curve_alias(ctx, k, pick):
    """Mesh Project Curve as Alias 2027.1 (alias_check/MESH_CUT_2027.md): a line from (20,-5,10) to (20,25,10) mm
    projected down onto a 40 x 20 mm plate of two triangles: degree 1, CVs (20,0,0) (20,10,0) (20,20,0): clipped
    at the border, a vertex where it crosses the diagonal."""
    me = bpy.data.meshes.new("SMOKE_mpc")
    me.from_pydata([(0, 0, 0), (40 * k, 0, 0), (40 * k, 20 * k, 0), (0, 20 * k, 0)], [], [(0, 1, 2), (2, 3, 0)])
    ob = bpy.data.objects.new("SMOKE_mpc", me)
    ctx.collection.objects.link(ob)
    line = ce.new_curve(ctx, "SMOKE_mpcline", sc.curve_from_cvs([(20 * k, -5 * k, 10 * k), (20 * k, 25 * k, 10 * k)],
                                                                 1, "chord"))
    ctx.view_layer.update()
    pick([ob, line])
    r = bpy.ops.surfcore.mesh_project_curve('EXEC_DEFAULT', sc_view=(0, 0, 1))
    pc = [o for o in ctx.selected_objects if "sc_curve" in o]
    cv = [tuple(round(float(x) / k, 4) + 0.0 for x in q) for q in ce.world(pc[0])[2]] if len(pc) == 1 else None
    deg = ce.world(pc[0])[0] if len(pc) == 1 else None
    ok = r == {'FINISHED'} and deg == 1 and cv is not None and sorted(cv) == [(20.0, 0.0, 0.0), (20.0, 10.0, 0.0),
                                                                               (20.0, 20.0, 0.0)]
    check("Mesh Project Curve as Alias: degree 1, clipped at the mesh border, a vertex at the crossed diagonal",
          ok, f"{r} degree {deg} CVs {cv}")


def _smoke_mesh_project_normal(ctx, k, pick):
    """Mesh Project Normal (Alias): a ring above a turned sphere goes to the closest points (radially), a degree 1
    curve with every vertex on the mesh; history follows the ring; Mesh Cut along it takes the cap off."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=192, v_segments=96, radius=50 * k)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    me = bpy.data.meshes.new("SMOKE_pnball")
    bm.to_mesh(me)
    bm.free()
    ball = bpy.data.objects.new("SMOKE_pnball", me)
    ctx.collection.objects.link(ball)
    ball.location = (400 * k, 100 * k, 0)
    ball.rotation_euler = (0.3, 0.2, 0.1)
    ctx.view_layer.update()
    cen = Vector((400 * k, 100 * k, 0))
    ring = [((400 + 30 * math.cos(a)) * k, (100 + 30 * math.sin(a)) * k, 200 * k) for a in np.linspace(0, 2 * math.pi, 9)]
    rc = ce.new_curve(ctx, "SMOKE_pnring", sc.curve_from_cvs(ring, 3, "chord"))
    pick([ball, rc])
    r1 = bpy.ops.surfcore.mesh_project_normal('EXEC_DEFAULT')
    pc = [o for o in ctx.selected_objects if "sc_curve" in o]
    ok1 = r1 == {'FINISHED'} and len(pc) == 1

    def measure(o):
        deg, _kn, pts, _w = ce.world(o)
        Mi = ball.matrix_world.inverted()
        tree = BVHTree.FromObject(ball, ctx.evaluated_depsgraph_get())
        off = max((ball.matrix_world @ tree.find_nearest(Mi @ Vector(p))[0] - Vector(p)).length for p in pts) / k
        rad = [(Vector(p) - cen).length / k for p in pts]
        tilt = max(math.degrees(math.atan2(math.hypot(p[0] - cen.x, p[1] - cen.y), p[2] - cen.z)) for p in pts)
        # out-and-back spikes (a closest point just over an edge, then the same crossing again): Mesh Cut along
        # one cut a sliver triangle off
        spikes = sum((Vector(pts[i - 1]) - Vector(pts[i + 1])).length < 1e-4 * k for i in range(1, len(pts) - 1))
        return deg, len(pts), off, min(rad), max(rad), tilt, spikes
    deg, n, off, rmin, rmax, tilt, sp1 = measure(pc[0]) if ok1 else (0, 0, 1, 0, 0, 0, 0)
    # the closest point to a point at (30, 200) from the centre lies on the ray towards it: atan(30 / 200) = 8.53 deg
    want = math.degrees(math.atan2(30, 200))
    ok1 = ok1 and deg == 1 and n > 4 * 32 and off < 1e-4 and 49.9 < rmin and rmax < 50.0 + 1e-6 and abs(tilt - want) < 1.0         and sp1 == 0
    check("Mesh Project Normal: a ring above a turned sphere goes to the closest points (8.53 deg off the axis), "
          "degree 1, every vertex on the mesh, no out-and-back spikes", ok1,
          f"{r1} deg {deg}, {n} vertices, off {off:.2e} mm, r {rmin:.3f}..{rmax:.3f}, tilt {tilt:.3f} (want {want:.3f}), "
          f"spikes {sp1}")
    # history: a wider ring (r 60 at height 200: 16.70 deg) moves the curve on the mesh
    ring2 = [((400 + 60 * math.cos(a)) * k, (100 + 60 * math.sin(a)) * k, 200 * k) for a in np.linspace(0, 2 * math.pi, 9)]
    ce.replace_curve(rc, sc.curve_from_cvs(ring2, 3, "chord"))
    _d2, _n2, off2, _a, _b, tilt2, sp2 = measure(pc[0]) if ok1 else (0, 0, 1, 0, 0, 0, 0)
    want2 = math.degrees(math.atan2(60, 200))
    check("Mesh Project Normal history: the curve on the mesh follows the ring (16.70 deg)",
          ok1 and abs(tilt2 - want2) < 1.0 and off2 < 1e-4 and sp2 == 0,
          f"tilt {tilt2:.3f} (want {want2:.3f}), off {off2:.2e}, spikes {sp2}")
    pick([ball] + pc)
    r2 = bpy.ops.surfcore.mesh_cut('EXEC_DEFAULT')
    nb = len(_components(ball))
    check("Mesh Cut along the normal projection: the cap comes off (2 components)", r2 == {'FINISHED'} and nb == 2,
          f"{r2}, {nb} components")


def _smoke_mesh_bridge(ctx, k):
    """Mesh Bridge (Alias: bridges across a gap, then Mesh Hole Fill closes the holes left): a border edge on each
    side joined by two triangles, wound like the mesh; across a hole it leaves two holes, across the gap between
    two pieces of one mesh it joins them."""
    import bmesh
    mt = sys.modules[M + ".meshtools"]

    def flat(name, pieces, hole=False):
        bm = bmesh.new()
        for dx in pieces:
            r = bmesh.ops.create_grid(bm, x_segments=20, y_segments=20, size=50 * k)
            for v in r["verts"]:
                v.co.x += dx * k
        if hole:                                   # a 10 x 30 mm hole: |x| < 5, |y| < 15 mm
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if abs(f.calc_center_median().x) < 5 * k
                                       and abs(f.calc_center_median().y) < 15 * k], context='FACES')
        bmesh.ops.triangulate(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ctx.collection.objects.link(ob)
        ob.location = (0, 300 * k, 0)
        ctx.view_layer.update()
        return ob

    def stats(ob):
        nz = [p.normal.z for p in ob.data.polygons]
        return len(ob.data.polygons), len(mt._border_loops(ob)), len(_components(ob)), min(nz) > 0.99

    h = flat("SMOKE_bridgehole", [0], hole=True)
    f0, l0, _c0, _u0 = stats(h)
    r1 = bpy.ops.surfcore.mesh_bridge('EXEC_DEFAULT', mesh=h.name,
                                      points=(-5 * k, 301 * k, 0.1 * k, 5 * k, 301.5 * k, -0.1 * k))
    f1, l1, c1, up1 = stats(h)
    area = sum(p.area for p in h.data.polygons[f0:]) / (k * k)
    pick([h])
    r2 = bpy.ops.surfcore.mesh_hole_fill('EXEC_DEFAULT')
    _f2, l2, _c2, up2 = stats(h)
    left = mt._border_loops(h)
    outer = sum(math.dist(a, b) for a, b in zip(left[0][:-1], left[0][1:])) / k if len(left) == 1 else 0.0
    check("Mesh Bridge across a hole: two triangles (10 x 5 mm) facing like the mesh, two holes left; Mesh Hole Fill "
          "closes them (the outer border stays)", r1 == {'FINISHED'} and f1 == f0 + 2 and (l0, l1, l2) == (2, 3, 1)
          and c1 == 1 and up1 and up2 and abs(area - 50.0) < 1e-3 and r2 == {'FINISHED'} and abs(outer - 400) < 1e-3,
          f"{r1} {r2} faces {f0} -> {f1}, borders {l0}/{l1}/{l2}, outer {outer:.3f} mm, area {area:.4f} mm2, "
          f"normals up {up1} {up2}")
    g = flat("SMOKE_bridgegap", [0, 102])           # two pieces of one mesh, 2 mm apart
    _f, b0, c0, _u = stats(g)
    r3 = bpy.ops.surfcore.mesh_bridge('EXEC_DEFAULT', mesh=g.name,
                                      points=(50 * k, 302 * k, 0, 52 * k, 302 * k, 0))
    _f, b1, c1, up = stats(g)
    check("Mesh Bridge across the gap between two pieces of one mesh: one piece, one border, normals kept",
          r3 == {'FINISHED'} and (c0, c1) == (2, 1) and (b0, b1) == (2, 1) and up,
          f"{r3} components {c0} -> {c1}, borders {b0} -> {b1}, normals up {up}")


def _smoke_mesh_patch(ctx, k):
    """Mesh Patch (Alias: fills holes recognising the curvature round them; Tessellation Size 1 mm, Stitch Patch off,
    Stitch Tolerance 0.05 mm): a 12 mm hole in the side of a 50 mm sphere is patched on the sphere (a flat fill would
    sag 1.4 mm), its vertices about 1 mm apart, facing outwards; stitched, the sphere is closed."""
    import bmesh
    from mathutils import Vector
    mt = sys.modules[M + ".meshtools"]

    def holed(name):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=50 * k)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if (f.calc_center_median() - Vector((50 * k, 0, 0))).length
                                   < 12 * k], context='FACES')
        bmesh.ops.triangulate(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ctx.collection.objects.link(ob)
        ob.location = (0, 500 * k, 0)
        ctx.view_layer.update()
        return ob
    s1 = holed("SMOKE_patchball")
    pick([s1])
    r1 = bpy.ops.surfcore.mesh_patch('EXEC_DEFAULT')
    pt = ctx.view_layer.objects.active
    ok = r1 == {'FINISHED'} and pt is not s1 and pt is not None and pt.type == 'MESH' and len(pt.data.polygons) > 50
    cen = Vector((0, 500 * k, 0))
    if ok:
        Mw = pt.matrix_world
        rad = [((Mw @ v.co) - cen).length / k for v in pt.data.vertices]
        dev = max(abs(r - 50.0) for r in rad)
        out = min((Mw.to_3x3() @ p.normal).dot((Mw @ p.center) - cen) for p in pt.data.polygons) > 0
        el = [(pt.data.vertices[a].co - pt.data.vertices[b].co).length / k for a, b in (e.vertices for e in pt.data.edges)]
        mean_e = sum(el) / len(el)
        nv = len(pt.data.vertices)
    else:
        dev, out, mean_e, nv = 99.0, False, 0.0, 0
    # a flat fill of the same hole: the sagitta of a 12 mm hole in a 50 mm sphere is 1.45 mm
    check("Mesh Patch: a 12 mm hole in a 50 mm sphere patched on the sphere (flat would sag 1.45 mm), vertices about "
          "1 mm apart, facing outwards, a new mesh", ok and dev < 0.08 and out and 0.6 < mean_e < 1.3,
          f"{r1} {nv} vertices, off the sphere {dev:.4f} mm, mean edge {mean_e:.3f} mm, outwards {out}")
    s2 = holed("SMOKE_patchball2")
    pick([s2])
    r2 = bpy.ops.surfcore.mesh_patch('EXEC_DEFAULT', stitch_patch=True, tessellation_size=2 * k)
    loops = len(mt._border_loops(s2))
    comps = len(_components(s2))
    nz = [((s2.matrix_world.to_3x3() @ p.normal).dot((s2.matrix_world @ p.center) - cen)) > 0 for p in s2.data.polygons]
    check("Mesh Patch with Stitch Patch (2 mm): the sphere closed, one piece, every face outwards",
          r2 == {'FINISHED'} and loops == 0 and comps == 1 and all(nz) and ctx.view_layer.objects.active is s2,
          f"{r2} borders {loops}, components {comps}, outwards {sum(nz)}/{len(nz)}")


def _smoke_mesh_collar(ctx, k):
    """Mesh Collar (Alias: Width 2.5 mm, Spans 1, Create History on): a NURBS strip fitted to the mesh along a border
    (into the mesh) or a curve on it (centred), carrying the mesh's tangent; history follows the curve."""
    import bmesh
    from mathutils import Vector

    def mesh_from(name, bm, loc):
        bmesh.ops.triangulate(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ctx.collection.objects.link(ob)
        ob.location = loc
        ctx.view_layer.update()
        return ob

    def collar(crv, mesh):
        pick([crv, mesh])
        r = bpy.ops.surfcore.mesh_collar('EXEC_DEFAULT')
        ob = ctx.view_layer.objects.active
        if r != {'FINISHED'} or ob is None or "sc_surface" not in ob:
            return r, None, None
        S = root.surface_tuple(ob, world=True)
        ku, kv = S[2], S[3]
        uv = [(ku[3] + (ku[-4] - ku[3]) * a, kv[3] + (kv[-4] - kv[3]) * b)
              for a in np.linspace(0, 1, 21) for b in (0.0, 0.5, 1.0)]
        Q = np.array(sc.surface_eval(S, uv)[0]).reshape(21, 3, 3) / k
        return r, ob, (S, Q)
    off = np.array((0, 700, 0))
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=20, y_segments=20, size=50 * k)
    sheet = mesh_from("SMOKE_collarsheet", bm, tuple(off * k))
    line = ce.new_curve(ctx, "SMOKE_collarline", sc.curve_from_cvs(
        [tuple((np.array(p) + off) * k) for p in ((-40, -50, 0), (-10, -50, 0), (20, -50, 0), (40, -50, 0))], 3, "chord"))
    r1, c1, res = collar(line, sheet)
    if res:
        S, Q = res
        Q = Q - off
        ok1 = (S[0], S[1], len(set(S[3])) - 1) == (3, 3, 1) and np.abs(Q[:, :, 2]).max() < 1e-6 \
            and np.abs(Q[:, 0, 1] + 50).max() < 1e-4 and np.abs(Q[:, 2, 1] + 47.5).max() < 0.01 \
            and abs(Q[0, 0, 0] + 40) < 0.01 and abs(Q[-1, 0, 0] - 40) < 0.01
        info1 = (f"deg {S[0]}x{S[1]}, spans across {len(set(S[3])) - 1}, z {np.abs(Q[:, :, 2]).max():.2e}, "
                 f"edge y {Q[:, 0, 1].min():.4f}, far y {Q[:, 2, 1].min():.4f}..{Q[:, 2, 1].max():.4f}, "
                 f"x {Q[0, 0, 0]:.3f}..{Q[-1, 0, 0]:.3f}, {c1.get('sc_report', '')}")
    else:
        ok1, info1 = False, ""
    check("Mesh Collar along a border: degree 3 x 3, 1 span across, 2.5 mm into the flat mesh, from the curve's end to "
          "end", r1 == {'FINISHED'} and ok1, f"{r1} {info1}")
    # history: a shorter border curve
    ce.replace_curve(line, sc.curve_from_cvs([tuple((np.array(p) + off) * k) for p in
                                              ((-40, -50, 0), (-20, -50, 0), (0, -50, 0), (30, -50, 0))], 3, "chord"))
    if c1 is not None:
        S = root.surface_tuple(c1, world=True)
        end = np.array(sc.surface_eval(S, [(S[2][-4], S[3][3])])[0][0]) / k - off
    else:
        end = np.zeros(3)
    check("Mesh Collar history: the collar follows its curve (now ending at x 30 mm)", abs(end[0] - 30) < 0.01,
          f"end {end.round(4)}")
    # a curve inside the mesh: the collar is centred on it
    mid = ce.new_curve(ctx, "SMOKE_collarmid", sc.curve_from_cvs(
        [tuple((np.array(p) + off) * k) for p in ((-30, 0, 0), (-10, 0, 0), (10, 0, 0), (30, 0, 0))], 3, "chord"))
    r2, c2, res = collar(mid, sheet)
    ys = sorted([float(res[1][:, 0, 1].mean() - off[1]), float(res[1][:, 2, 1].mean() - off[1])]) if res else [0, 0]
    check("Mesh Collar along a curve inside the mesh: centred on it (1.25 mm either side)",
          r2 == {'FINISHED'} and abs(ys[0] + 1.25) < 0.01 and abs(ys[1] - 1.25) < 0.01, f"{r2} y {ys}")
    # an open cylinder (r 30 mm), the circle at its top border: the collar runs down its side, closed
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=256, radius1=30 * k, radius2=30 * k, depth=60 * k)
    cyl = mesh_from("SMOKE_collarcyl", bm, tuple((off + (200, 0, 0)) * k))
    ring = [((200 + 30 * math.cos(a)) * k, (700 + 30 * math.sin(a)) * k, 30 * k) for a in np.linspace(0, 2 * math.pi, 65)]
    circ = ce.new_curve(ctx, "SMOKE_collarring", sc.curve_fit(ring, 3, 8))
    r3, c3, res = collar(circ, cyl)
    if res:
        S, Q = res
        Q = Q - off - (200, 0, 0)
        rad = np.hypot(Q[:, :, 0], Q[:, :, 1])
        nrm_out = True
        ku, kv = S[2], S[3]
        um, vm = 0.5 * (ku[3] + ku[-4]), 0.5 * (kv[3] + kv[-4])
        P0 = np.array(sc.surface_eval(S, [(um, vm)])[0][0])
        Pu = np.array(sc.surface_eval(S, [(um + 1e-4 * (ku[-4] - ku[3]), vm)])[0][0]) - P0
        Pv = np.array(sc.surface_eval(S, [(um, vm + 1e-4 * (kv[-4] - kv[3]))])[0][0]) - P0
        radial = (P0 / k - off - (200, 0, 0)) * (1, 1, 0)
        nrm_out = float(np.cross(Pu, Pv) @ radial) > 0
        gap = np.linalg.norm(Q[0, 0] - Q[-1, 0])
        ok3 = np.abs(rad - 30).max() < 0.02 and np.abs(Q[:, 0, 2] - 30).max() < 0.01 \
            and np.abs(Q[:, 2, 2] - 27.5).max() < 0.02 and gap < 1e-3 and nrm_out
        info3 = (f"r {rad.min():.4f}..{rad.max():.4f}, top z {Q[:, 0, 2].min():.4f}, far z {Q[:, 2, 2].min():.4f}.."
                 f"{Q[:, 2, 2].max():.4f}, ends {gap:.1e}, outwards {nrm_out}")
    else:
        ok3, info3 = False, ""
    check("Mesh Collar along a closed border (open cylinder): down the side 2.5 mm, on the cylinder, closed, facing "
          "like the mesh", r3 == {'FINISHED'} and ok3, f"{r3} {info3}")


def _smoke_mesh_positioning(ctx, k):
    """Mesh Positioning (Alias: 5 iterations, pairs over 2 x the mean distance or 30 deg apart in normal left out):
    a scan of part of a wavy sheet, with an area raised 3 mm (modified after the model), moved 2 deg / 2.7 mm off,
    goes back onto the sheet; a locked axis stays."""
    import bmesh
    from mathutils import Matrix, Vector

    def wave(x, y):
        return 4.0 * math.sin(x / 12.0) * math.cos(y / 17.0) + 0.002 * x * x

    def sheet(name, half, n, bump=False):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=n, y_segments=n, size=half * k)
        for v in bm.verts:
            x, y = v.co.x / k, v.co.y / k
            z = wave(x, y) + (3.0 if bump and (x - 20) ** 2 + (y - 20) ** 2 < 64 else 0.0)
            v.co.z = z * k
        bmesh.ops.triangulate(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ctx.collection.objects.link(ob)
        return ob
    dest = sheet("SMOKE_posdest", 50, 60)
    scan = sheet("SMOKE_posscan", 35, 42, bump=True)
    true = [v.co.copy() for v in scan.data.vertices]
    flat = [i for i, v in enumerate(true) if (v.x / k - 20) ** 2 + (v.y / k - 20) ** 2 > 12 ** 2]
    scan.matrix_world = Matrix.Translation(Vector((1.5, -1.0, 2.0)) * k) @ Matrix.Rotation(math.radians(2.0), 4,
                                                                                            Vector((0.3, 0.5, 0.8)))
    ctx.view_layer.update()
    pick([scan, dest])
    ctx.view_layer.objects.active = dest
    r1 = bpy.ops.surfcore.mesh_positioning('EXEC_DEFAULT')
    err = max((scan.matrix_world @ true[i] - true[i]).length for i in flat) / k
    check("Mesh Positioning: a scan 2 deg / 2.7 mm off, with an area raised 3 mm, goes back onto the sheet (5 "
          "iterations, the raised area left out)", r1 == {'FINISHED'} and err < 0.01, f"{r1} off {err:.5f} mm")
    # locked axes: Translate Z off: a scan 1 mm off in x is corrected, its height stays; Translate X off: x stays
    scan2 = sheet("SMOKE_posscan2", 35, 42)
    locs = []
    for tr in ((True, True, False), (False, True, True)):
        scan2.matrix_world = Matrix.Translation(Vector((1.0 * k, 0.0, 0.0)))
        ctx.view_layer.update()
        pick([scan2, dest])
        ctx.view_layer.objects.active = dest
        r2 = bpy.ops.surfcore.mesh_positioning('EXEC_DEFAULT', translate=tr, rotate=(False, False, False))
        locs.append((r2, np.array(scan2.matrix_world.translation) / k))
    (ra, la), (rb, lb) = locs
    check("Mesh Positioning with locked axes: Translate Z off corrects x and keeps the height; Translate X off keeps x",
          ra == rb == {'FINISHED'} and abs(la[0]) < 0.001 and la[2] == 0.0 and abs(lb[0] - 1.0) < 1e-9,
          f"{ra} {la.round(5)}, {rb} {lb.round(5)}")


def _smoke_mesh_theoretical(ctx, k):
    """Mesh Extract Theoretical Intersection and Mesh Edge Reconstruct on a rounded edge (faces 100 deg apart,
    fillet radius 1.5 mm) swept round a 100 mm circle: the theoretical curve is the sharp edge (r 100, z 0), the
    feature curve the rounding's middle (0.458 mm from it); the reconstructed flank surfaces lie on the faces and meet
    at the theoretical curve."""
    import bmesh
    alpha, rf = math.radians(100.0), 1.5
    u1 = np.array((-1.0, 0.0))
    u2 = np.array((math.cos(math.pi - alpha), math.sin(math.pi - alpha)))
    bis = (u1 + u2) / np.linalg.norm(u1 + u2)
    dcen = rf / math.sin(alpha / 2)
    cen = bis * dcen
    tl = rf / math.tan(alpha / 2)
    prof = [u2 * t for t in np.arange(10.0, tl, -0.25)]
    a1 = math.atan2(*(u2 * tl - cen)[::-1])               # the short arc from the u2 face's tangent point to u1's
    a2 = math.atan2(*(u1 * tl - cen)[::-1])
    da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    prof += [cen + rf * np.array((math.cos(a1 + da * t), math.sin(a1 + da * t))) for t in np.linspace(0, 1, 21)]
    prof += [u1 * t for t in np.arange(tl + 0.25, 10.0 + 1e-9, 0.25)]
    phis = np.radians(np.arange(0.0, 60.0 + 1e-9, 0.5))
    bm = bmesh.new()
    grid = [[bm.verts.new((((100 + a) * math.cos(f)) * k, ((100 + a) * math.sin(f)) * k, b * k)) for a, b in prof]
            for f in phis]
    for i in range(len(phis) - 1):
        for j in range(len(prof) - 1):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    bmesh.ops.triangulate(bm, faces=bm.faces)
    me = bpy.data.meshes.new("SMOKE_theomesh")
    bm.to_mesh(me)
    bm.free()
    mob = bpy.data.objects.new("SMOKE_theomesh", me)
    ctx.collection.objects.link(mob)
    ctx.view_layer.update()
    guide = ce.new_curve(ctx, "SMOKE_theoguide", sc.curve_fit(
        [(100 * math.cos(f) * k, 100 * math.sin(f) * k, 0.3 * k) for f in np.radians(np.linspace(5, 55, 41))], 3, 4))
    mid = cen - rf * bis                                  # the rounding's middle in the profile
    pick([guide, mob])
    r1 = bpy.ops.surfcore.mesh_theoretical('EXEC_DEFAULT')
    made = {o.name: o for o in ctx.selected_objects}
    th, fe = made.get("SMOKE_theoguide theoretical"), made.get("SMOKE_theoguide feature")

    def off(o, a, b):
        P = np.array(sc.curve_polyline(ce.world(o), 16)) / k
        r = np.hypot(P[:, 0], P[:, 1])
        return float(np.max(np.hypot(r - 100 - a, P[:, 2] - b)))
    ok1 = r1 == {'FINISHED'} and th is not None and fe is not None
    e_t = off(th, 0.0, 0.0) if ok1 else 99
    e_f = off(fe, mid[0], mid[1]) if ok1 else 99
    deg = ce.world(th)[0] if ok1 else 0
    check("Mesh Extract Theoretical Intersection: the theoretical curve on the sharp edge, the feature curve along the "
          "rounding's middle (0.458 mm from it), degree 5", ok1 and e_t < 0.01 and e_f < 0.01 and deg == 5,
          f"{r1} theoretical off {e_t:.5f} mm, feature off {e_f:.5f} mm, degree {deg}")
    pick([guide, mob])
    r2 = bpy.ops.surfcore.mesh_edge_reconstruct('EXEC_DEFAULT', radius=2 * k)
    surfs = [o for o in ctx.selected_objects if "sc_surface" in o]
    curves = [o for o in ctx.selected_objects if "sc_curve" in o]
    worst, shared = 0.0, 99.0
    for o in surfs:
        S = root.surface_tuple(o, world=True)
        ku, kv = S[2], S[3]
        uv = [(ku[S[0]] + (ku[-S[0] - 1] - ku[S[0]]) * a, kv[1] + (kv[-2] - kv[1]) * b)
              for a in np.linspace(0, 1, 15) for b in np.linspace(0, 1, 5)]
        Q = np.array(sc.surface_eval(S, uv)[0]) / k
        rr = np.hypot(Q[:, 0], Q[:, 1]) - 100
        # on face 1 (b = 0, a < 0) or face 2 (along u2)
        d1 = np.abs(Q[:, 2]).max()
        d2 = np.abs(rr * u2[1] - Q[:, 2] * u2[0]).max()
        worst = max(worst, min(d1, d2))
        E = np.array(sc.surface_eval(S, [(ku[S[0]] + (ku[-S[0] - 1] - ku[S[0]]) * a, kv[1]) for a in np.linspace(0, 1, 15)])[0]) / k
        shared = min(shared, float(np.max(np.hypot(np.hypot(E[:, 0], E[:, 1]) - 100, E[:, 2]))))
    check("Mesh Edge Reconstruct: two flank surfaces on the faces, meeting sharp at the theoretical curve",
          r2 == {'FINISHED'} and len(surfs) == 2 and len(curves) == 1 and worst < 0.01 and shared < 0.01,
          f"{r2} {len(surfs)} surfaces, {len(curves)} curve, off the faces {worst:.5f} mm, edge off {shared:.5f} mm")

def _smoke_disp_map_to_mesh(ctx, k, pick):
    """Displacement Map to Mesh (Alias: "Converts a displacement map on a NURBS surface into mesh geometry"; Detail
    40, Tolerance 0.05 mm): a flat 100 mm surface whose material displaces it by an image ramp (value = pixel column /
    63, Midlevel 0, Scale 10 mm) becomes a mesh lifted by the bilinear ramp along the normal; a wavy image needs a finer
    mesh for a tighter Tolerance."""
    mt = sys.modules[M + ".meshtools"]
    pts = [(0.0, 0.0, 0.0), (0.0, 100 * k, 0.0), (100 * k, 0.0, 0.0), (100 * k, 100 * k, 0.0)]
    ob = root.create_cage("SMOKE_disp", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
    root.rebuild_display(ob)
    W = 64
    img = bpy.data.images.new("SMOKE_disp_img", W, W, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    col = np.tile(np.arange(W, dtype=np.float32) / (W - 1), (W, 1))
    img.pixels.foreach_set(np.dstack([col, col, col, np.ones_like(col)]).ravel())
    mat = bpy.data.materials.new("SMOKE_disp_mat")
    mat.use_nodes = True
    nt = mat.node_tree
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = 'EXTEND'
    dn = nt.nodes.new("ShaderNodeDisplacement")
    dn.inputs["Midlevel"].default_value = 0.0
    dn.inputs["Scale"].default_value = 10 * k
    nt.links.new(tex.outputs["Color"], dn.inputs["Height"])
    nt.links.new(dn.outputs[0], out.inputs["Displacement"])
    disp = root.display_child(ob)
    disp.data.materials.clear()
    disp.data.materials.append(mat)
    pick([ob])
    r = bpy.ops.surfcore.disp_map_to_mesh(detail=40, tolerance=0.05 * k)
    res = ctx.view_layer.objects.active
    P = np.array([res.matrix_world @ v.co for v in res.data.vertices])
    S = root.surface_tuple(ob)
    Nz = np.sign(np.array(sc.tessellate(S, 1, 1)[1])[0, 2])
    u = P[:, 0] / (100 * k)
    want = np.clip((u * W - 0.5) / (W - 1), 0.0, 1.0) * 10 * k * Nz
    dz = float(np.abs(P[:, 2] - want).max()) / k
    nq = len(res.data.polygons)
    made = [res]
    # a wavy image (one cosine bump per 8 pixels across): Tolerance decides the mesh's size
    col2 = (0.5 + 0.5 * np.cos(np.arange(W) * 2 * np.pi / 8)).astype(np.float32)
    col2 = np.tile(col2, (W, 1))
    img.pixels.foreach_set(np.dstack([col2, col2, col2, np.ones_like(col2)]).ravel())
    sizes = []
    for tol in (1.0, 0.01):
        pick([ob])
        bpy.ops.surfcore.disp_map_to_mesh(detail=8, tolerance=tol * k)
        made.append(ctx.view_layer.objects.active)
        sizes.append(len(made[-1].data.polygons))
    for o in made:
        bpy.data.meshes.remove(o.data)
    bpy.data.materials.remove(mat)
    bpy.data.images.remove(img)
    check("Displacement Map to Mesh: the surface lifted along its normal by the image's bilinear ramp x Scale "
          "(40 x 40 quads); a tighter Tolerance refines a wavy map", r == {'FINISHED'} and nq == 1600 and dz < 1e-4
          and sizes[0] < sizes[1], f"{r} {nq} quads, ramp off {dz:.2e} mm, quads for tol 1 / 0.01 mm {sizes}")



def _smoke_subdiv_to_mesh(ctx, k):
    """Subdiv to Mesh (Alias: Subdivisions 3): a cube with a Subdivision Surface modifier (1 level shown) becomes a
    mesh of 6 x 4^3 faces, inside the cube; the original stays."""
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=20 * k)
    me = bpy.data.meshes.new("SMOKE_subdiv")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("SMOKE_subdiv", me)
    ctx.collection.objects.link(ob)
    ob.modifiers.new("Subdivision", 'SUBSURF').levels = 1
    ctx.view_layer.update()
    pick([ob])
    r = bpy.ops.surfcore.subdiv_to_mesh('EXEC_DEFAULT')
    m = ctx.view_layer.objects.active
    ok = r == {'FINISHED'} and m is not ob and m.type == 'MESH' and len(m.data.polygons) == 6 * 4 ** 3 \
        and not m.modifiers and bpy.data.objects.get("SMOKE_subdiv") is ob
    ext = max(abs(c) for v in m.data.vertices for c in v.co) / k if ok else 0
    check("Subdiv to Mesh: a subdivided cube as a mesh of 384 faces (3 subdivisions) inside the cube, the original kept",
          ok and 5.0 < ext < 10.0, f"{r} faces {len(m.data.polygons) if m else 0}, extent {ext:.3f} mm")


def _smoke_cloud_to_mesh(ctx, k, pick):
    """Cloud to Mesh (Alias options): a saddle cloud with a hole; Limit Edge Length keeps the hole open unless Max
    Hole Edges fills it; Vertex Tolerance merges doubled points; the normals face one side."""
    mt = sys.modules[M + ".meshtools"]
    xs = np.linspace(-50, 50, 41)
    P = [(x, y, (x * x - y * y) / 200.0) for x in xs for y in xs if math.hypot(x - 20, y - 20) > 6.0]
    n = len(P)
    P2 = P + [(x + 1e-4, y, z) for x, y, z in P[:50]]        # 50 doubled points 0.0001 mm off
    me = bpy.data.meshes.new("SMOKE_cloud")
    me.from_pydata([tuple(c * k for c in p) for p in P2], [], [])
    cl = bpy.data.objects.new("SMOKE_cloud", me)
    ctx.collection.objects.link(cl)
    ctx.view_layer.update()

    def run(**kw):
        pick([cl])
        r = bpy.ops.surfcore.cloud_to_mesh('EXEC_DEFAULT', **kw)
        m = ctx.view_layer.objects.active
        if r != {'FINISHED'} or m is cl:
            return r, None, 0, 0, False
        loops = len(mt._border_loops(m))
        zs = [p.normal.z for p in m.data.polygons]
        one_side = all(z > 0 for z in zs) or all(z < 0 for z in zs)
        return r, m, len(m.data.vertices), loops, one_side
    r1, m1, v1, l1, s1 = run(vertex_tolerance=0.001 * k)
    r2, m2, v2, l2, _s2 = run(vertex_tolerance=0.001 * k, limit_edge_length=True, max_edge_length=5 * k,
                              max_hole_edges=0)
    r3, m3, v3, l3, s3 = run(vertex_tolerance=0.001 * k, limit_edge_length=True, max_edge_length=5 * k)
    r4, m4, v4, _l4, _s4 = run()
    ok = (r1 == r2 == r3 == r4 == {'FINISHED'} and v1 == n and l1 == 1 and s1 and l2 == 2 and l3 == 1 and s3
          and v4 == n + 50)
    check("Cloud to Mesh: one sheet with consistent normals; Limit Edge Length 5 mm opens the 12 mm hole, Max Hole "
          "Edges 30 fills it; Vertex Tolerance merges the doubled points", ok,
          f"{r1}{r2}{r3}{r4} verts {v1}/{v2}/{v3}/{v4} (points {n} + 50), border loops {l1}/{l2}/{l3}, one side {s1}/{s3}")


def _components(ob):
    """Vertex sets of the mesh's connected parts."""
    me = ob.data
    parent = list(range(len(me.vertices)))

    def root_(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e in me.edges:
        a, b = root_(e.vertices[0]), root_(e.vertices[1])
        if a != b:
            parent[a] = b
    out = {}
    for i in range(len(me.vertices)):
        out.setdefault(root_(i), []).append(i)
    return list(out.values())


def t_bevel():
    c = ce.new_curve(ctx, "SMOKE_logo", sc.circle_open((0, 0, 0), (0.02, 0, 0), (0, 0, 1), 6, 1))
    pick([c])
    r, new = _new_surface(bpy.ops.surfcore.bevel, sc_view=(0, 0, 1))
    zs = [np.array(st.surface_world(o.name)[6])[:, 2] / k for o in new]
    lo, hi = round(float(min(z.min() for z in zs)), 3), round(float(max(z.max() for z in zs)), 3)
    check("Bevel (Alias): 5 surfaces, front at 0, 1 + 10 + 1 = 12 mm deep, caps trimmed", r == {'FINISHED'} and len(new) == 5
          and {lo, hi} in ({0.0, 12.0}, {0.0, -12.0}) and sum("sc_trim" in o for o in new) == 2, (lo, hi))
    # D (alias_check/BEVEL_2027.md): a rectangle (counter-clockwise) with a square inside (clockwise): no hole, each
    # curve bevelled on its own along its right-hand normal, offset outward, its own caps
    kn = [0.0, 0, 1, 2, 3, 4, 4]
    out = ce.new_curve(ctx, "SMOKE_bvout", (1, kn, [(x * k, y * k, 0.0) for x, y in ((0, 0), (60, 0), (60, 40), (0, 40), (0, 0))], None))
    hol = ce.new_curve(ctx, "SMOKE_bvhole", (1, kn, [(x * k, y * k, 0.0) for x, y in ((20, 10), (20, 30), (40, 30), (40, 10), (20, 10))], None))
    pick([out, hol])
    r, new = _new_surface(bpy.ops.surfcore.bevel, sc_view=(0, 0, 1))
    box = {}
    for o in new:
        P_ = np.array(st.surface_world(o.name)[6]) / k
        key = "hole" if o.name.startswith("SMOKE_bvhole") else "out"
        lo_, hi_ = box.get(key, (P_.min(axis=0), P_.max(axis=0)))
        box[key] = (np.minimum(lo_, P_.min(axis=0)), np.maximum(hi_, P_.max(axis=0)))
    bh, bo = box.get("hole"), box.get("out")
    ok = (r == {'FINISHED'} and len(new) == 10 and bh is not None and bo is not None
          and np.abs(bh[0] - (19, 9, -12)).max() < 1e-3 and np.abs(bh[1] - (41, 31, 0)).max() < 1e-3
          and np.abs(bo[0] - (-1, -1, 0)).max() < 1e-3 and np.abs(bo[1] - (61, 41, 12)).max() < 0.35)
    # E: a closed cubic (alias_check/BEVEL_2027.md): the curve refined (knots 2 1/3, 5 5/36, 5 5/6), the offset edge
    # its control polygon moved out by the width (miter points), CVs as Alias
    se = sys.modules[M + ".surfedit"]
    pe = ce.close_curve((3, [0.0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4], [(x * k, y * k, 0.0) for x, y in
                         ((0, 0), (40, -20), (90, 0), (100, 50), (50, 80), (0, 60), (-10, 20))], None))
    pcs, _f, _b = se.bevel_pieces(pe, (0, 0, 1), 1 * k, 1 * k, 10 * k, True, "ARC", 1.0)
    FB = dict(pcs)["FrontBevel"]
    G = np.array(FB[6]).reshape(FB[4], FB[5], 3) / k
    rowA0 = [(11.11111, -5.55556), (40, -20), (90, 0), (97.77778, 38.88889), (77.77778, 63.33333), (44.44444, 77.77778),
             (0, 60), (-7.12963, 31.48148), (-6.28086, 13.99691), (-2.84722, 6.85185)]
    rowA3 = [(10.5456, -6.39083), (39.95444, -21.09526), (90.87434, -0.7273), (98.85106, 39.15628), (78.39806, 64.1544),
             (44.45983, 78.86096), (-0.84613, 60.73858), (-8.13562, 31.58063), (-7.26987, 13.74623), (-3.66161, 6.23779)]
    kin = sorted(set(round(x, 5) for x in FB[2] if 0 < x < 7))
    errE = (float(np.abs(G[:10, 0, :2] - rowA0).max()), float(np.abs(G[:10, 3, :2] - rowA3).max())) if FB[4] == 13 else (-1, -1)
    check("Bevel E as Alias: a closed cubic refined where the hull offset misses 0.1 mm, the offset its moved control polygon",
          FB[4] == 13 and kin == [1, 2, 2.33333, 3, 4, 5, 5.13889, 5.83333, 6] and max(errE) < 2e-4, (kin, errE))
    pcs5, _f, _b = se.bevel_pieces(pe, (0, 0, 1), 5 * k, 1 * k, 10 * k, True, "ARC", 1.0)
    FB5 = dict(pcs5)["FrontBevel"]
    G5 = np.array(FB5[6]).reshape(FB5[4], FB5[5], 3) / k
    want5 = [0.0, 0.5787, 0.69444, 0.83333, 1.0, 1.33333, 1.5, 1.54167, 1.75, 2.0, 2.27778, 2.33333, 2.55556, 3.0, 3.5787,
             3.69444, 3.83333, 4.0, 4.69444, 4.83333, 5.0, 5.13889, 5.83333, 5.97222, 6.0, 6.33333]
    k5 = sorted(set(round(x % 7, 5) for x in FB5[2]))
    e5 = (float(np.abs(G5[0, 0, :2] - (17.77778, -8.88889)).max()), float(np.abs(G5[0, 3, :2] - (15.58694, -13.43758)).max()),
          float(np.abs(G5[25, 3, :2] - (4.52884, -6.06552)).max()), float(np.abs(G5[13, 3, :2] - (70.7511, 71.87945)).max())) \
        if FB5[4] == 29 else (-1,)
    check("Bevel E at width 5 as Alias: 26 knots (0.1 mm, one split at a time, the worst first), offset CVs as Alias",
          k5 == want5 and FB5[4] == 29 and 0 <= max(e5) < 2e-4, (len(k5), e5))
    check("Bevel D as Alias: a curve inside another is bevelled on its own (outward, along -z when clockwise), 10 surfaces",
          ok, (len(new), None if bh is None else (bh[0].round(3).tolist(), bh[1].round(3).tolist())))
    # F: an open cubic (alias_check/BEVEL_2027.md): Alias closes it with the chord back to the start; the concave
    # corner at the end (the offsets meet at (66.36222, 1)) fans, the convex corner at the start: two arcs
    po = (3, [0.0, 0, 0, 0, 1, 1, 1, 1], [(x * k, y * k, 0.0) for x, y in ((0, 0), (30, -15), (60, 10), (90, 0))], None)
    errF, info = (-1,), None
    try:
        pcsF, _f, _b = se.bevel_pieces(po, (0, 0, 1), 1 * k, 1 * k, 10 * k, True, "ARC", 1.0)
        FF = dict(pcsF)["FrontBevel"]
        GF = np.array(FF[6]).reshape(FF[4], FF[5], 3) / k
        kF = [round(x, 9) for x in FF[2]]
        triple = sorted(set(x for x in kF[4:-4] if kF.count(x) == 3))
        info = (FF[4], len(triple))
        if FF[4] == 22:
            # the foot and the miter point within 0.12 mm (Alias' come from its approximate offset, nearly parallel
            # to the chord's offset line there: 0.011 mm across it); the rest as Alias
            r0 = [(0, 0), (22.08421, -11.0421), (44.16841, -0.40811), (66.25262, 1.98327)]
            errF = (float(np.abs(GF[:4, 0, :2] - r0).max()) / 600, float(np.abs(GF[6, 0, :2] - (90, 0)).max()),
                    float(np.abs(GF[9:13, 3, :2] - (66.36222, 1)).max()) / 600, float(np.abs(GF[15, 3, :2] - (0, 1)).max()),
                    float(np.abs(GF[0, 3, :2] - (-0.44721, -0.89443)).max()),
                    float(np.abs(GF[21, 3, :2] - (-0.44721, -0.89443)).max()), float(np.abs(GF[21, 0, :2]).max()),
                    float(abs(GF[0, 3, 2] - 1)), 0.0 if len(triple) == 6 else 1.0)
    except Exception as e:  # noqa: BLE001
        info = repr(e)
    check("Bevel F as Alias: an open cubic closed by the chord, 22 x 4 CVs in 7 pieces, the concave corner's fan to "
          "(66.36222, 1), two arcs at the start", 0 <= max(errF) < 2e-4, (info, errF))
    c2 = ce.new_curve(ctx, "SMOKE_bvopen", (3, [0.0, 0, 0, 0, 1, 1, 1, 1], [(x * k, y * k + 200 * k, 0.0) for x, y in
                                              ((0, 0), (30, -15), (60, 10), (90, 0))], None))
    c3 = ce.new_curve(ctx, "SMOKE_bvopen1", (1, [0.0, 0, 1, 2, 2], [(x * k, y * k - 200 * k, 0.0) for x, y in
                                               ((0, 0), (60, 0), (60, 40))], None))
    pick([c2, c3])
    r, new = _new_surface(bpy.ops.surfcore.bevel, sc_view=(0, 0, 1))
    ext = None
    if len(new) == 10:
        P_ = np.vstack([np.array(st.surface_world(o.name)[6]) / k for o in new if o.name.startswith("SMOKE_bvopen1")])
        ext = (P_.min(axis=0).round(3).tolist(), P_.max(axis=0).round(3).tolist())
    check("Bevel of open curves (operator): a cubic and a degree 1 polyline, each closed by a line, 5 surfaces each, "
          "caps trimmed", r == {'FINISHED'} and len(new) == 10 and sum("sc_trim" in o for o in new) == 4
          and ext is not None and abs(ext[1][0] - 61) < 1e-3 and abs(ext[0][1] + 201) < 1e-3, (r, len(new), ext))


def t_variable_fillet():
    def plane(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plane("SMOKE_floor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    wall = plane("SMOKE_wall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, variable=True, radius=5 * k, end_radius=15 * k)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        radii = []
        for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 7):
            a, b = sc.surface_eval(F, [(u, kv[F[1]]), (u, kv[-F[1] - 1])])[0]
            fl, wa = (a, b) if abs(a[2]) < abs(b[2]) else (b, a)
            radii.append((700 - fl[0] / k, wa[2] / k))
        ok = all(abs(x - y) < 0.05 for x, y in radii) and abs(min(x for x, _ in radii) - 5) < 0.1             and abs(max(x for x, _ in radii) - 15) < 0.1 and "sc_trim" in floor and "sc_trim" in wall
        info = str([(round(x, 2), round(y, 2)) for x, y in radii])
    check("Surface Fillet Variable: radius 5 mm at one end to 15 mm at the other, inputs trimmed", ok, info)


def t_fillet_width():
    """Surface Fillet, Construction Type Arc (Chord) (Alias help: the contact lines are set by a width, the radius
    follows): on a 90 degree corner Chord Length 10 mm puts the contacts 7.071 mm from the corner, Tangent Length
    10 mm 10 mm; G0 Chamfer: a straight section; history keeps the width when the wall moves."""
    def plane(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def contacts(o):
        """Distances of the two contact lines from the corner (x 700, z 0) along the fillet."""
        F = st.surface_world(o.name)
        ku, kv = F[2], F[3]
        out = []
        for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 5):
            a, b = sc.surface_eval(F, [(u, kv[F[1]]), (u, kv[-F[1] - 1])])[0]
            fl, wa = (a, b) if abs(a[2]) < abs(b[2]) else (b, a)
            out.append((700 - fl[0] / k, wa[2] / k))
        return out

    res = {}
    for name, kw in (("chord", dict(chordal_type="CHORD", section="G1_CIRCULAR")),
                     ("tangent", dict(chordal_type="TANGENT", section="G1_CIRCULAR")),
                     ("g2", dict(chordal_type="CHORD", section="G2_CURVATURE"))):
        floor = plane("SMOKE_wfloor_" + name, [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
        wall = plane("SMOKE_wwall_" + name, [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
        pick([floor, wall])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, construction="ARC_CHORD", chord_distance=10 * k, **kw)
        res[name] = (r, new, floor, wall)
    d = 10 / 2 ** 0.5
    r, new, floor, wall = res["chord"]
    c = contacts(new[0]) if r == {'FINISHED'} and len(new) == 1 else []
    check("Surface Fillet Arc (Chord), Chord Length 10 mm on a 90 degree corner: contacts 7.071 mm from the corner, "
          "inputs trimmed", c and all(abs(x - d) < 0.01 and abs(y - d) < 0.01 for x, y in c)
          and "sc_trim" in floor and "sc_trim" in wall, c)
    r, new, _f, _w = res["tangent"]
    c = contacts(new[0]) if r == {'FINISHED'} and len(new) == 1 else []
    check("Arc (Chord), Tangent Length 10 mm: contacts 10 mm from the corner (radius 10)",
          c and all(abs(x - 10) < 0.01 and abs(y - 10) < 0.01 for x, y in c), c)
    r, new, _f, _w = res["g2"]
    c = contacts(new[0]) if r == {'FINISHED'} and len(new) == 1 else []
    check("Arc (Chord) with a G2 Curvature section: the same contacts (7.071 mm)",
          c and all(abs(x - d) < 0.01 and abs(y - d) < 0.01 for x, y in c), c)
    # history: the wall moves 20 mm toward -x and leans; the width stays
    r, new, floor, wall = res["chord"]
    if new:
        wall.location.x -= 20 * k
        ctx.view_layer.update()
        st.update_builds_using(wall.name)
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        a, b = sc.surface_eval(F, [(0.5 * (ku[F[0]] + ku[-F[0] - 1]), kv[F[1]]),
                                   (0.5 * (ku[F[0]] + ku[-F[0] - 1]), kv[-F[1] - 1])])[0]
        fl, wa = (a, b) if abs(a[2]) < abs(b[2]) else (b, a)
        moved = (round(680 - fl[0] / k, 3), round(wa[2] / k, 3), round(np.linalg.norm(np.subtract(a, b)) / k, 3))
        check("Arc (Chord) history: the wall moves 20 mm, the fillet follows with the same width (7.071 / 7.071, "
              "chord 10)", abs(moved[0] - d) < 0.01 and abs(moved[1] - d) < 0.01 and abs(moved[2] - 10) < 0.01, moved)
    # Alias 2027 (alias_check/FILLET_CHORD_2027.md): the corner opening from 90 to 120 degrees, Arc (Chord) with
    # the default G1 Tangent section, Chordal length 10: CV box (1692.9291, 0, 0) .. (1702.8868, 300.0009, 7.0711)
    import math
    K3, K1 = [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1]
    lean = lambda y: math.tan(math.radians(y / 300 * 30))
    def cage(name, rows):
        S = (3, 1, K3, K1, 4, 2, [tuple(c * k for c in p) for pair in rows for p in pair], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    ys = (0, 100, 200, 300)
    fb = cage("SMOKE_bfloor", [((1500, y, 0), (1800, y, 0)) for y in ys])
    wb = cage("SMOKE_bwall", [((1700 + 100 * lean(y), y, 100), (1700 - 50 * lean(y), y, -50)) for y in ys])
    pick([fb, wb])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, construction="ARC_CHORD", chord_distance=10 * k)
    box = None
    if r == {'FINISHED'} and len(new) == 1:
        P = np.array(root.surface_tuple(new[0], True)[6]) / k
        box = (tuple(np.round(P.min(0), 4)), tuple(np.round(P.max(0), 4)))
    check("Arc (Chord) as Alias 2027 on a corner opening from 90 to 120 degrees (G1 Tangent, Chordal length 10): "
          "CV box x 1692.929 .. 1702.887, z 0 .. 7.071", box is not None
          and abs(box[0][0] - 1692.9291) < 0.01 and abs(box[1][0] - 1702.8868) < 0.01
          and abs(box[0][2]) < 0.01 and abs(box[1][2] - 7.0711) < 0.01, box)
    # G0 Chamfer with Construction Type Radius: the contacts of a 10 mm ball, a straight section between them
    floor = plane("SMOKE_cfloor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    wall = plane("SMOKE_cwall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G0_CHAMFER", radius=10 * k)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
    if ok:
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        mids = sc.surface_eval(F, [(0.5 * (ku[F[0]] + ku[-F[0] - 1]), v) for v in np.linspace(kv[F[1]], kv[-F[1] - 1], 7)])[0]
        c = contacts(new[0])
        # straight: every point across lies on x - z = 690 (the line from (690, 0) to (700, 10))
        info = (c, [round(m[0] / k - m[2] / k, 3) for m in mids], F[1])
        ok = all(abs(x - 10) < 0.01 and abs(y - 10) < 0.01 for x, y in c) \
            and all(abs(m[0] / k - m[2] / k - 690) < 0.01 for m in mids)
    check("Surface Fillet G0 Chamfer, Radius 10 mm: contacts 10 mm from the corner, a straight section", ok, info)
    # Alias 2027.1's default G1 Tangent (Center Radius 5, Form Factor 0.5) on a 120 degree corner: contacts 4.2873 mm
    # from the corner, the section's second CV 0.5341 of that along the tangent line (alias_check/FILLET_2027.md)
    floor = plane("SMOKE_tfloor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    e2 = np.array([0.5, 0.0, 3 ** 0.5 / 2])
    w = lambda s, y: tuple(np.array([700.0, y, 0.0]) + s * e2)
    wall = plane("SMOKE_twall", [w(-60, 0), w(-60, 300), w(150, 0), w(150, 300)])
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
    if ok:
        F = st.surface_world(new[0].name)
        nu, nv = F[4], F[5]
        P = np.array(F[6]).reshape(nu, nv, 3) / k
        # across the fillet (the direction whose ends lie at the same y), in the middle along
        sec = P[:, nv // 2] if abs(P[0, 0, 1] - P[-1, 0, 1]) < 1 else P[nu // 2, :]
        corner = np.array([700.0, sec[0][1], 0.0])
        dist = [float(np.linalg.norm(q - corner)) for q in sec]
        info = f"contacts {dist[0]:.4f} / {dist[-1]:.4f} mm (Alias 4.2873), second CV {min(dist[1], dist[-2]) / 4.2873:.4f} (Alias 0.5341)"
        ok = abs(dist[0] - 4.2873) < 0.01 and abs(dist[-1] - 4.2873) < 0.01 and abs(min(dist[1], dist[-2]) / 4.2873 - 0.5341) < 2e-3
    check("Surface Fillet G1 Tangent (defaults) on a 120 degree corner as Alias 2027.1: contacts 4.2873 mm, its own "
          "section shape", ok, info)
    # Form Factor above 1 (Alias takes 0.1 .. 2.0): G1 Tangent form 1.5 at 90 degrees, Alias' measured section (second
    # CV at 0.7377 of the contact distance); the middle radius of curvature is the Center Radius (5 mm) for both
    for section, p_alias in (("G1_TANGENT", 0.7376777), ("G2_CURVATURE", None)):
        floor = plane("SMOKE_ffloor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
        wall = plane("SMOKE_fwall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
        pick([floor, wall])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section=section, form=1.5)
        ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
        if ok:
            F = st.surface_world(new[0].name)
            nu, nv = F[4], F[5]
            P = np.array(F[6]).reshape(nu, nv, 3) / k
            across_u = abs(P[0, 0, 1] - P[-1, 0, 1]) < 1
            sec = P[:, nv // 2] if across_u else P[nu // 2, :]
            corner = np.array([700.0, sec[0][1], 0.0])
            dist = [float(np.linalg.norm(q - corner)) for q in sec]
            ku, kv = F[2], F[3]
            mu, mv = 0.5 * (ku[F[0]] + ku[-F[0] - 1]), 0.5 * (kv[F[1]] + kv[-F[1] - 1])
            h = 1e-3 * ((ku[-1] - ku[0]) if across_u else (kv[-1] - kv[0]))
            uvs = [(mu + s * h, mv) if across_u else (mu, mv + s * h) for s in (-1, 0, 1)]
            a, b, c = (np.array(q) / k for q in sc.surface_eval(F, uvs)[0])
            rad = np.linalg.norm(a - b) * np.linalg.norm(b - c) * np.linalg.norm(c - a) / (2 * np.linalg.norm(np.cross(b - a, c - a)))
            p = min(dist[1], dist[-2]) / dist[0]
            info = f"contacts {dist[0]:.4f} mm, second CV {p:.4f} of it, middle radius {rad:.4f} mm"
            ok = abs(rad - 5.0) < 0.01 and abs(dist[0] - dist[-1]) < 1e-3 and (p_alias is None or abs(p - p_alias) < 1e-3)
        check(f"Surface Fillet {section} Form Factor 1.5 (Alias allows 0.1 .. 2.0): middle radius = Center Radius 5 mm"
              + (f", Alias' section (second CV {p_alias:.4f})" if p_alias else ""), ok, info)
    # G2 Curvature on a curved floor (z = 0.0025 (700 - x)^2) against the flat wall x = 700, ball radius 10 mm
    # (Alias 2027.1 API, alias_check/FILLET_2027.md): Curvature Both, and Side 2 (only the wall's: the floor,
    # picked first, unmatched); Alias' section CVs (x, z)
    zf = lambda x: 0.0025 * (700 - x) ** 2
    for curv, want in (("BOTH", [(689.4744, 0.277), (694.4188, 0.0168), (698.1319, -0.0259), (700.0, 1.5986), (700.0, 5.312), (700.0, 10.2631)]),
                       ("SIDE2", [(689.4744, 0.277), (694.4552, 0.0148), (698.1908, -0.1818), (700.0, 1.5347), (700.0, 5.2755), (700.0, 10.2631)])):
        K2, K1 = [0, 0, 0, 1, 1, 1], [0, 0, 1, 1]
        rows = [((670, y, zf(670)), (690, y, zf(670) - 0.0025 * 2 * 30 * 20), (710, y, zf(710))) for y in (0, 300)]
        S = (2, 1, K2, K1, 3, 2, [tuple(c * k for c in rows[j][i]) for i in range(3) for j in range(2)], None)
        floor = root.create_cage("SMOKE_gfloor", S, [ctx.collection])
        root.rebuild_display(floor)
        wall = plane("SMOKE_gwall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
        pick([floor, wall])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G2_CURVATURE", specify="RADIUS", radius=10 * k,
                              curvature=curv, trim=False)
        ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
        if ok:
            F = st.surface_world(new[0].name)
            P = np.array(F[6]).reshape(F[4], F[5], 3) / k
            across_u = abs(P[0, 0, 1] - P[-1, 0, 1]) < 1
            sec = P[:, F[5] // 2] if across_u else P[F[4] // 2, :]
            sec = sec if sec[0][0] < sec[-1][0] else sec[::-1]
            dev = max(float(np.hypot(q[0] - w[0], q[2] - w[1])) for q, w in zip(sec, want))
            info = f"{dev:.5f} mm from Alias' section CVs"
            ok = len(sec) == 6 and dev < 1e-3
        check(f"Surface Fillet G2 Curvature {curv} on a curved floor, ball radius 10 mm, as Alias 2027.1 (section CVs "
              "within 0.001 mm)", ok, info)
    # Lead (Alias 2027.1 API, alias_check/FILLET_2027.md): Radius 10 mm on a 90 degree corner, a cubic between the
    # ball's contacts (10 mm from the corner), inner CVs 4.4575 (Knee Ratio 1) / 6.4237 mm (2) from the corner
    for knee, x_alias in ((1.0, 4.4575), (2.0, 6.4237)):
        floor = plane("SMOKE_lfloor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
        wall = plane("SMOKE_lwall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
        pick([floor, wall])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="LEAD", radius=10 * k, knee_ratio=knee)
        ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
        if ok:
            F = st.surface_world(new[0].name)
            nu, nv = F[4], F[5]
            P = np.array(F[6]).reshape(nu, nv, 3) / k
            across_u = abs(P[0, 0, 1] - P[-1, 0, 1]) < 1
            sec = P[:, nv // 2] if across_u else P[nu // 2, :]
            corner = np.array([700.0, sec[0][1], 0.0])
            dist = [float(np.linalg.norm(q - corner)) for q in sec]
            deg = F[0] if across_u else F[1]
            info = f"degree across {deg}, CVs {np.round(dist, 4).tolist()} mm from the corner"
            ok = deg == 3 and len(dist) == 4 and abs(dist[0] - 10) < 0.01 and abs(dist[-1] - 10) < 0.01 \
                and abs(dist[1] - x_alias) < 0.01 and abs(dist[2] - x_alias) < 0.01
        check(f"Surface Fillet Lead, Radius 10 mm, Knee Ratio {knee:g} on a 90 degree corner as Alias 2027.1: degree 3, "
              f"contacts 10 mm, inner CVs {x_alias} mm from the corner", ok, info)


def t_inside_fast():
    """The banded point-in-trim test (v0.117.0, 39 x faster on long IGES trim loops) gives the same answers as
    the plain even-odd rule, also for points at vertex heights and with a hole."""
    imp = sys.modules[M + ".importing"]
    rng = np.random.default_rng(7)
    bad = 0
    for trial in range(30):
        n = int(rng.integers(3, 2500))
        ang = np.sort(rng.uniform(0, 2 * np.pi, n))
        r = rng.uniform(0.2, 0.5, n)
        outer = [tuple(p) for p in zip(0.5 + r * np.cos(ang), 0.5 + r * np.sin(ang))]
        hole = [(0.5 + 0.1 * np.cos(t), 0.5 + 0.1 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 40, endpoint=False)]
        loops = [outer, hole] if trial % 2 else [outer]
        P = rng.uniform(-0.1, 1.1, (300, 2))
        P[:20, 1] = [outer[k % n][1] for k in range(20)]
        fast = imp._inside_many(P, loops)
        bad += sum(bool(fast[i]) != imp._inside(tuple(P[i]), loops) for i in range(len(P)))
    check("Point-in-trim test (banded) agrees with the plain even-odd rule on 9000 points", bad == 0, bad)


def t_trimmed_display_core():
    """The trimmed display's steps around Blender's triangulation run in the Rust core since v0.309.0
    (surfcore/src/trimmesh.rs): same mesh as the Python version it replaced (importing._trimmed_mesh_py) on
    random loops with a hole, and the display's normals stored as Blender 5's float custom normal attribute."""
    imp = sys.modules[M + ".importing"]
    rng = np.random.default_rng(11)
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 2, 2, 2, 2], 4, 4,
         [(30.0 * i, 20.0 * j, 3.0 * np.sin(i + j)) for i in range(4) for j in range(4)], None)
    bad, worst = 0, 0.0
    for trial in range(12):
        n = int(rng.integers(5, 3000))
        ang = np.sort(rng.uniform(0, 2 * np.pi, n))
        r = rng.uniform(0.3, 0.45, n)
        outer = [(0.5 + a, 2 * (0.5 + b)) for a, b in zip(r * np.cos(ang), r * np.sin(ang))]
        hole = [(0.5 + 0.1 * np.cos(t), 1.0 + 0.2 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 50, endpoint=False)]
        loops = [outer, hole] if trial % 2 else [outer]
        a, b = imp.trimmed_mesh(S, loops), imp._trimmed_mesh_py(S, loops)
        if len(a[2]) != len(b[2]) or len(a[0]) != len(b[0]) or a[2] != b[2]:
            bad += 1
        else:
            worst = max(worst, float(np.abs(np.array(a[0]) - np.array(b[0])).max()))
    check("Trimmed display from the core equals the Python version (12 random trims, half with a hole)",
          bad == 0 and worst < 1e-9, (bad, worst))
    pts = [(0, 0, 0), (0, 100, 0), (100, 0, 0), (100, 100, 0)]
    so = root.create_cage("SMOKE_tdc", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None),
                          [ctx.collection])
    try:
        so["sc_trim"] = json.dumps({"loops": [[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]]})
        root.rebuild_display(so)
        me = root.display_child(so).data
        a = me.attributes.get("custom_normal")
        cn = np.zeros(3 * len(me.loops), np.float32)
        me.corner_normals.foreach_get("vector", cn)
        ok = (a is not None and a.data_type == 'FLOAT_VECTOR' and a.domain == 'POINT' and len(cn) > 0
              and float(np.abs(np.abs(cn.reshape(-1, 3)[:, 2]) - 1).max()) < 1e-6)
        check("Trimmed display normals: float custom normal attribute per point, plane normals along z", ok,
              (a.data_type, a.domain) if a is not None else None)
    finally:
        for ch in list(so.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(so)


def t_iges_revolve_import():
    """IGES surfaces of revolution (120, also from an arc) and tabulated cylinders (122) are imported (v0.309.0;
    Rhino / CATIA exports carry them): surfcore/tests/data_revolve.igs, a cylinder r 5 whose trim crosses the
    seam, a torus piece (R 10, r 2) and a swept line; every display point lies on its exact surface."""
    path = os.path.join(os.path.expanduser("~"), "Documents", "surfcore", "surfcore", "tests", "data_revolve.igs")
    colls = {c.name for c in bpy.data.collections}
    seen = {o.name for o in bpy.data.objects}
    try:
        r = bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=path)
        surfs = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
        kinds = []
        for o in surfs:
            d = root.display_child(o)
            P = np.array([d.matrix_world @ v.co for v in d.data.vertices]) / k if d is not None else np.zeros((0, 3))
            if not len(P):
                kinds.append("empty")
                continue
            cyl = np.abs(np.hypot(P[:, 0], P[:, 1]) - 5).max()
            tor = np.abs((np.hypot(P[:, 0], P[:, 2]) - 10) ** 2 + P[:, 1] ** 2 - 4).max()
            tab = np.abs(P[:, 1]).max()
            best = min((cyl, "cylinder"), (tor, "torus"), (tab, "tabulated"))
            kinds.append(best[1] if best[0] < 1e-3 else f"off {best[0]:.4f}")
        check("IGES 120 / 122: cylinder, torus piece and tabulated cylinder imported trimmed, displays on the exact "
              "surfaces", r == {'FINISHED'} and sorted(kinds) == ["cylinder", "tabulated", "torus"]
              and all("sc_trim" in o for o in surfs), (r, sorted(kinds)))
    finally:
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in colls and not c.objects]:
            bpy.data.collections.remove(c)
        for m in [m for m in bpy.data.meshes if m.users == 0]:
            bpy.data.meshes.remove(m)


def t_iges_subfigure_import():
    """IGES subfigure instances (308 / 408, nested) and bounded surfaces (143) are imported (v0.310.0; assemblies
    from SolidWorks / CATIA carry them). surfcore/tests/data_subfig.igs: a free 10 x 10 plane; PART placed at scale
    2, x + 100 (label PART-1); ASSY holding PART through PIN (x + 5, then 90 degrees about z and y + 50) placed at
    z 30 and at z 60 (label ASSY). Alias names the groups PART_1, ASSY, ASSY#2 with PIN inside. data_bounded.igs:
    a 143 on a 10 x 10 plane with a 4 x 4 hole."""
    imp = sys.modules[M + ".importing"]
    base = os.path.join(os.path.expanduser("~"), "Documents", "surfcore", "surfcore", "tests")
    colls = {c.name for c in bpy.data.collections}
    seen = {o.name for o in bpy.data.objects}
    try:
        r = bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=os.path.join(base, "data_subfig.igs"))
        new = [o for o in bpy.data.objects if o.name not in seen]
        surfs = [o for o in new if "sc_surface" in o]
        groups = {o.name: o for o in new if o.get(imp.GROUP_KEY)}

        def corner(o):
            d = root.display_child(o)
            P = np.array([d.matrix_world @ v.co for v in d.data.vertices]) / k
            return tuple(np.round(P.max(axis=0), 4))
        by_group = {}
        for o in surfs:
            by_group.setdefault(o.parent.name if o.parent else "", []).append(corner(o))
        par = lambda n: groups[n].parent.name if n in groups and groups[n].parent else None
        check("IGES 308 / 408: instances placed (scale, translation, matrix, nested) and grouped as Alias names them",
              r == {'FINISHED'} and len(surfs) == 4
              and by_group.get("PART_1") == [(120.0, 20.0, 0.0)]
              and sorted(v for g, cs in by_group.items() if g.startswith("PIN") for v in cs)
              == [(0.0, 65.0, 30.0), (0.0, 65.0, 60.0)]
              and par("PIN") == "ASSY" and par("PIN#2") == "ASSY#2" and par("ASSY#2") == "data_subfig"
              and sorted(n for n in groups if n.startswith("PIN")) == ["PIN", "PIN#2"],
              (r, by_group, {n: par(n) for n in groups}))
        seen2 = {o.name for o in bpy.data.objects}
        r2 = bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=os.path.join(base, "data_bounded.igs"))
        b = [o for o in bpy.data.objects if o.name not in seen2 and "sc_surface" in o]
        area = None
        if len(b) == 1:
            d = root.display_child(b[0])
            me = d.data
            area = sum(pg.area for pg in me.polygons) / (k * k) * (d.matrix_world.to_scale()[0] ** 2)
        check("IGES 143: a bounded surface with its hole (outer boundary found among its 141s)",
              r2 == {'FINISHED'} and area is not None and abs(area - 84.0) < 0.5, (r2, area))
    finally:
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in colls and not c.objects]:
            bpy.data.collections.remove(c)
        for m in [m for m in bpy.data.meshes if m.users == 0]:
            bpy.data.meshes.remove(m)


def t_iges_conic_import():
    """IGES conic arcs (104) and free circular arcs (100) are imported (v0.311.0). surfcore/tests/data_conic.igs:
    a half ellipse (a 5, b 2) at z 5, a hyperbola x^2/4 - y^2/9 = 1, a parabola y = x^2 / 2, a full ellipse, an arc
    r 3, and a 10 x 10 plane trimmed to an ellipse (4 x 2) that has only its model-space curve. The core reads them
    as Alias 2027.1 builds them (exact rational degree 2, Rust test); Surfcore curves are not rational, so the
    rational ones are stored within 1e-6 of their size (curves.polynomial), the parabola as it is."""
    path = os.path.join(os.path.expanduser("~"), "Documents", "surfcore", "surfcore", "tests", "data_conic.igs")
    colls = {c.name for c in bpy.data.collections}
    seen = {o.name for o in bpy.data.objects}
    eqs = {"ELLIPSE": lambda P: np.abs(P[:, 0] ** 2 / 25 + P[:, 1] ** 2 / 4 - 1) * 5 + np.abs(P[:, 2] - 5),
           "HYPERBOL": lambda P: np.abs(P[:, 0] ** 2 / 4 - P[:, 1] ** 2 / 9 - 1) + np.abs(P[:, 2]),
           "PARABOLA": lambda P: np.abs(P[:, 1] - 0.5 * P[:, 0] ** 2) + np.abs(P[:, 2]),
           "ELLFULL": lambda P: np.abs(P[:, 0] ** 2 / 9 + P[:, 1] ** 2 - 1) * 3 + np.abs(P[:, 2] + 2),
           "ARC": lambda P: np.abs(np.hypot(P[:, 0] - 10, P[:, 1]) - 3) + np.abs(P[:, 2] - 1)}
    ends = {"ELLIPSE": ([5, 0, 5], [-5, 0, 5]), "HYPERBOL": ([3.0862, -3.5256, 0], [4.7048, 6.3878, 0]),
            "PARABOLA": ([-2, 2, 0], [3, 4.5, 0]), "ELLFULL": ([3, 0, -2], [3, 0, -2]), "ARC": ([13, 0, 1], [10, 3, 1])}
    try:
        r = bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=path)
        new = [o for o in bpy.data.objects if o.name not in seen]
        got = {}
        for o in new:
            if "sc_curve" in o:
                d = root.display_child(o)
                P = np.array([d.matrix_world @ v.co for v in d.data.vertices]) / k
                n = o.name.split(".")[0]
                got[n] = (float(eqs[n](P).max()) if n in eqs else None, np.round(P[0], 3).tolist(), np.round(P[-1], 3).tolist())
        ok = set(got) == set(eqs) and all(
            got[n][0] < 1e-4 and np.allclose(got[n][1], ends[n][0], atol=1e-3) and np.allclose(got[n][2], ends[n][1], atol=1e-3)
            for n in eqs)
        check("IGES 104 / 100: ellipse, hyperbola, parabola, full ellipse and arc imported on their conics",
              r == {'FINISHED'} and ok, (r, got))
        faces = [o for o in new if "sc_surface" in o]
        area = None
        if len(faces) == 1:
            d = root.display_child(faces[0])
            area = sum(pg.area for pg in d.data.polygons) / (k * k) * (d.matrix_world.to_scale()[0] ** 2)
        check("IGES 104 as a trim's model-space curve: the plane trimmed to the ellipse (area 8 pi)",
              area is not None and abs(area - 8 * math.pi) < 0.05, area)
    finally:
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in colls and not c.objects]:
            bpy.data.collections.remove(c)
        for m in [m for m in bpy.data.meshes if m.users == 0]:
            bpy.data.meshes.remove(m)


def t_align_face():
    """Align to a trimmed edge and, with Alignment Type Project, onto an untrimmed surface (v0.118.0, Alias' Align:
    masters can be trimmed edges; Project aligns an edge to the interior along a vector and makes a curve on
    surface). Master z = 0.002 (x - 100)^2 + 0.001 y^2 over x 0..200, y 0..100 (exact bicubic)."""
    cx, cy = [20.0, -20.0 / 3.0, -20.0 / 3.0, 20.0], [0.0, 0.0, 10.0 / 3.0, 10.0]
    fz = lambda x, y: 0.002 * (x - 100.0) ** 2 + 0.001 * y * y

    def master(name):
        pts = [(200.0 * i / 3.0, 100.0 * j / 3.0, cx[i] + cy[j]) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage("SMOKE_af_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def plate(name, z0):
        pts = [(125.0 + 25.0 * i, 100.0 * j / 3.0, z0 + 2.0 * i) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage("SMOKE_af_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def edge_pts(o, edge="U0"):
        S = root.surface_tuple(o, True)
        uv = [(0.0 if edge == "U0" else 1.0, t / 8.0) for t in range(9)]
        return np.array(sc.surface_eval(S, uv)[0]) / k

    # 1. trimmed master (kept x 0..120), the slave beside it; Auto finds the trim edge, G2
    m = master("trimmed")
    m["sc_trim"] = json.dumps({"loops": [[[0, 0], [0.6, 0], [0.6, 1], [0, 1]]]})
    root.rebuild_display(m)
    sl = plate("beside", 5.0)
    pick([sl, m])
    ctx.view_layer.objects.active = m
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G2")
    E = edge_pts(sl)
    rep = sl.get("sc_report", "")
    check("Align to a trimmed edge (Auto: the master is trimmed at x 120), G2: the slave's edge lies on the trim "
          "edge, G2 with the master", r == {'FINISHED'} and np.allclose(E[:, 0], 120.0, atol=1e-4)
          and np.allclose(E[:, 2], [fz(120.0, y) for y in E[:, 1]], atol=1e-4) and rep.startswith("G2"), str((rep, E[:3].round(4).tolist())))
    # 2. untrimmed master, the slave above it: Project along Z, G1; the edge lands at x 125 on the master,
    #    a curve on surface is made on the master
    m2 = master("open")
    sl2 = plate("above", 30.0)
    pick([sl2, m2])
    ctx.view_layer.objects.active = m2
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G1", alignment_type="PROJECT", vector="Z", slave_edge="U0")
    E = edge_pts(sl2)
    rep = sl2.get("sc_report", "")
    cos = [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]
    check("Align Project along Z onto an untrimmed surface, G1: the edge lands on the master at x 125 (y kept), "
          "G1, a curve on surface on the master", r == {'FINISHED'} and np.allclose(E[:, 0], 125.0, atol=1e-4)
          and np.allclose(E[:, 1], np.linspace(0, 100, 9), atol=1e-4)
          and np.allclose(E[:, 2], [fz(125.0, y) for y in E[:, 1]], atol=1e-4) and rep[:2] in ("G1", "G2")
          and len(cos) == 1 and json.loads(cos[0]["sc_cos"])["surface"] == m2.name, str((rep, E[:2].round(4).tolist(), [o.name for o in cos])))
    # 3. history: the master moves up 10 mm, the slave follows
    m2.location.z += 10 * k
    ctx.view_layer.update()
    root.refresh(m2)
    E = edge_pts(sl2)
    check("Align Project history: the master moves 10 mm up, the slave's edge follows onto it",
          np.allclose(E[:, 2], [fz(125.0, y) + 10.0 for y in E[:, 1]], atol=1e-4), str(E[:2].round(4).tolist()))
    for o in cos:
        bpy.data.objects.remove(o)
    # 3b. Project along a picked construction vector (1, 0, 1) / sqrt 2: the edge moves along it onto the master
    #     (x and z change by the same amount, y kept; the cubic edge follows the slanted projection of the master
    #     within 0.003 mm, its CVs moving along the vector only); without a vector the tool refuses
    tt = sys.modules[M + ".trimtool"]
    vob = tt.construction_vector(ctx, (1.0, 0.0, 1.0))
    m3, sl3 = master("picked"), plate("picked", 30.0)
    pick([sl3, m3])
    ctx.view_layer.objects.active = m3
    seen = {o.name for o in bpy.data.objects}
    r0 = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G1", alignment_type="PROJECT", vector="PICKED",
                                picked_vector="", slave_edge="U0", no_cos=True)
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G1", alignment_type="PROJECT", vector="PICKED",
                               picked_vector=vob.name, slave_edge="U0", no_cos=True)
    E = edge_pts(sl3)
    dx, dz = E[:, 0] - 125.0, E[:, 2] - 30.0
    check("Align Project along a picked construction vector (1, 0, 1): the edge moves along it onto the master; "
          "no vector: cancelled", r0 == {'CANCELLED'} and r == {'FINISHED'} and np.all(dx < -1.0)
          and np.allclose(dx, dz, atol=1e-4) and np.allclose(E[:, 1], np.linspace(0, 100, 9), atol=1e-4)
          and np.allclose(E[:, 2], [fz(x, y) for x, y in E[:, :2]], atol=5e-3), str((r0, r, E[:2].round(4).tolist())))
    for o in [o for o in bpy.data.objects if o.name not in seen] + [vob]:
        bpy.data.objects.remove(o)
    # 4. Alias 2027 (alias_check/ALIGN_FACE_2027.md): Project, Vector Z, G2 moves the CVs along Z only
    m3 = master("alias")
    sl3 = plate("alias", 30.0)
    pick([sl3, m3])
    ctx.view_layer.objects.active = m3
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G2", alignment_type="PROJECT", vector="Z", slave_edge="U0")
    P = np.array(root.surface_tuple(sl3, True)[6]) / k
    cv = lambda i, j: tuple(np.round(P[i * 4 + j], 4))
    want = {(1, 1): (150.0, 33.3333, 3.75), (1, 2): (150.0, 66.6667, 7.0833), (2, 0): (175.0, 0.0, 10.0),
            (2, 3): (175.0, 100.0, 20.0)}
    check("Align Project, Vector Z, G2 as Alias 2027: the tangent and curvature rows move along Z only "
          "(u1v1 150 / 33.333 / 3.75, u2v0 175 / 0 / 10)", r == {'FINISHED'}
          and all(np.allclose(cv(*ij), w, atol=1e-3) for ij, w in want.items()), str({ij: cv(*ij) for ij in want}))
    for o in [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]:
        bpy.data.objects.remove(o)
    # 5. a curve on surface as the master (Alias: masters can be curves on surface): x 120 on an untrimmed master
    se_ = sys.modules[M + ".surfedit"]
    m4 = master("cos")
    uv = [(0.6, t / 20.0) for t in range(21)]
    pts = sc.surface_eval(root.surface_tuple(m4, True), uv)[0]
    cob = se_._make_cos(ctx, "SMOKE_af_cosline", pts, uv, m4)
    sl4 = plate("cos", 5.0)
    pick([sl4, cob])
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G1")
    E = edge_pts(sl4)
    rep = sl4.get("sc_report", "")
    check("Align to a curve on surface (x 120 on an untrimmed master), G1: the slave's edge lies on the curve, "
          "G1 with its surface", r == {'FINISHED'} and np.allclose(E[:, 0], 120.0, atol=1e-4)
          and np.allclose(E[:, 2], [fz(120.0, y) for y in E[:, 1]], atol=1e-4) and rep[:2] in ("G1", "G2"),
          str((rep, E[:2].round(4).tolist())))


def t_curvature_eval():
    """Diagnostic Shade > Curvature Evaluation as Alias 2027 (alias_check/CURVATURE_EVAL_2027.md): cylinders and a
    sphere coloured as Alias showed them (Princ. Max / Gaussian / Mean), ramp labels 200 ln(0.5 / s)."""
    import math
    cv = sys.modules[M + ".curveval"]
    sce = ctx.scene
    w = math.sqrt(0.5)

    def cage(name, S):
        du, dv, ku, kv, nu, nv, P, W = S
        ob = root.create_cage("SMOKE_cv_" + name, (du, dv, ku, kv, nu, nv, [tuple(c * k for c in p) for p in P], W),
                              [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def cyl(R, x0, flip=False):
        pts = [(ax, y, az) for (ax, az) in [(x0 - R, R), (x0 - R, 0.0), (x0, 0.0)] for y in (0.0, 100.0)]
        S = (2, 1, [0, 0, 0, 1, 1, 1], [0, 0, 1, 1], 3, 2, pts, [1.0, 1.0, w, w, 1.0, 1.0])
        if flip:
            du, dv, ku, kv, nu, nv, P, W = S
            S = (dv, du, kv, ku, nv, nu, [P[i * nv + j] for j in range(nv) for i in range(nu)],
                 [W[i * nv + j] for j in range(nv) for i in range(nu)])
        return S
    prof = [((100.0, 0.0), 1.0), ((100.0, 100.0), w), ((0.0, 100.0), 1.0)]
    circ = [((1.0, 0.0), 1.0), ((1.0, 1.0), w), ((0.0, 1.0), 1.0)]
    sph = (2, 2, [0, 0, 0, 1, 1, 1], [0, 0, 0, 1, 1, 1], 3, 3,
           [(5000 + rx * cx, rx * cy, z) for (rx, z), _wi in prof for (cx, cy), _wj in circ],
           [wi * wj for _p, wi in prof for _c, wj in circ])
    obs = {n: cage(n, S) for n, S in [("R70", cyl(70, 0)), ("R250", cyl(250, 700)), ("R70n", cyl(70, 1200, True)),
                                      ("sph", sph)]}
    alias = {"PMAX": {"R70": (129, 0, 255), "R250": (0, 205, 223), "R70n": (255, 147, 0)},
             "GAUSS": {"sph": (178, 0, 255), "R70": (0, 255, 100)}, "MEAN": {"R70": (28, 71, 255), "sph": (62, 0, 255)}}

    def srgb(c):
        c = np.asarray(c)
        return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.clip(c, 0, None) ** (1 / 2.4) - 0.055) * 255
    worst, got = 0.0, {}
    saved = (sce.surfcore_curv_type, sce.surfcore_curv_eval)
    for kind, want in alias.items():
        sce.surfcore_curv_type = kind
        sce.surfcore_curv_eval = True
        cv.apply(sce)
        for n, c in want.items():
            me = root.display_child(obs[n]).data
            a = np.empty(4 * len(me.vertices), dtype=np.float32)
            me.color_attributes[cv.COLOR_ATTR].data.foreach_get("color", a)
            mid = srgb(a.reshape(-1, 4)[len(me.vertices) // 2, :3])
            worst = max(worst, float(np.abs(mid - np.array(c)).max()))
            got[f"{kind} {n}"] = tuple(int(round(x)) for x in mid)
    sce.surfcore_curv_eval = False
    mats = {m.name for o in obs.values() for m in root.display_child(o).data.materials}
    sce.surfcore_curv_type = saved[0]
    labels = cv.ramp_labels("PMAX")
    check("Curvature Evaluation as Alias 2027: Princ. Max / Gaussian / Mean colours of cylinders R 70 / 250 / -70 and "
          "a sphere R 100 within 2 / 255; ramp labels 44.629 ... 321.888, flat; off restores the materials",
          worst <= 2.0 and labels[1] == "44.629" and labels[4] == "321.888" and labels[5] == "flat"
          and cv.ramp_labels("GAUSS")[1] == "8925.742" and cv.MAT_NAME not in mats, str((round(worst, 2), got)))


def t_draft_eval():
    """Diagnostic Shade > Surface Evaluation > Draft Angle as Alias 2027 (alias_check/DRAFT_EVAL_2027.md): ten walls
    with draft -10 .. 90 degrees against +Z coloured as Alias, with its defaults, tolerances 1 / 1, Positive off."""
    import math
    cv = sys.modules[M + ".curveval"]
    sce = ctx.scene

    def wall(a_deg, x0):
        a = math.radians(a_deg)
        t = (-math.sin(a), 0.0, math.cos(a))
        pts = [(x0 + t[0] * h, 50.0 * i / 3.0, t[2] * h) for i in range(4) for h in (0.0, 50.0)]
        return (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2, [tuple(c * k for c in p) for p in pts], None)
    angles = [-10, -2, -1, -0.5, 0, 0.5, 1, 2, 10, 90]
    obs = []
    for i, a in enumerate(angles):
        ob = root.create_cage(f"SMOKE_dr_{i}", wall(a, 80 * i), [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)

    def srgb(c):
        c = np.asarray(c)
        return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.clip(c, 0, None) ** (1 / 2.4) - 0.055) * 255

    def letters():
        tab = {(0, 0, 250): "B", (32, 230, 230): "C", (0, 250, 0): "G", (230, 230, 32): "Y", (250, 0, 0): "R"}
        out = ""
        for ob in obs:
            me = root.display_child(ob).data
            a = np.empty(4 * len(me.vertices), dtype=np.float32)
            me.color_attributes[cv.COLOR_ATTR].data.foreach_get("color", a)
            c = tuple(int(round(x)) for x in srgb(a.reshape(-1, 4)[len(me.vertices) // 2, :3]))
            out += tab.get(c, "?")
        return out
    saved = (sce.surfcore_draft_pos_on, sce.surfcore_draft_pos_tol, sce.surfcore_draft_neg_tol)
    sce.surfcore_draft_eval = True
    got = [letters()]
    sce.surfcore_draft_pos_tol, sce.surfcore_draft_neg_tol = 1.0, 1.0
    got.append(letters())
    sce.surfcore_draft_pos_on = False
    got.append(letters())
    sce.surfcore_draft_pos_on, sce.surfcore_draft_pos_tol, sce.surfcore_draft_neg_tol = saved
    sce.surfcore_draft_eval = False
    mats = {m.name for o in obs for m in root.display_child(o).data.materials}
    check("Draft Angle as Alias 2027: walls -10 .. 90 deg coloured GGRRRRRBBB (defaults), GGYYRCCBBB (tolerances 1 / 1), "
          "GGYYRRRRRR (Positive off); off restores the materials",
          got == ["GGRRRRRBBB", "GGYYRCCBBB", "GGYYRRRRRR"] and cv.MAT_NAME not in mats, str(got))


def t_palette_ui():
    """Palette icons (one per tool, also greyed ones and the tab headers) and the floating Tool Options helpers:
    the tool name of an operator, the proxy that lets a tool's own draw() write into the window."""
    pal = sys.modules[M + ".palette"]
    ico = sys.modules[M + ".icons"]
    fo = sys.modules[M + ".floatopts"]
    labels = [e[0] for t in pal.ALL_TABLES for e in t if e[0] != "-"]
    tabs = ["tab_" + c.tab for c in pal._ALL_TABS]
    missing = [n for n in labels + tabs if not ico.icon(n)]
    check("Palette: every tool and tab has its icon", not missing and len(labels) > 150, str(missing[:8]))
    names = (fo._label_of("SURFCORE_OT_surface_offset"), fo._label_of("SURFCORE_OT_curve_join_keypoint"),
             fo._label_of("SURFCORE_OT_align"))
    check("Tool Options window: tool names from the palette (first entry that runs the operator: Offset, "
          "Join Curves, Align)", names == ("Offset", "Join Curves", "Align"), str(names))


def t_isophotes():
    """Diagnostic Shade > Isophotes as Alias 2027 (alias_check/ISOPHOTES_2027.md): lines at n.v = -1 + (2k+1)/Count,
    Thickness x the line spacing wide, Sharpness the faded part; Alias' pixel profiles on a cylinder R 100 seen
    from the top (vector Z, Thickness 0.1, Sharpness 0 / 0.5 / 1) and its line positions with vector X."""
    import math
    iso = sys.modules[M + ".isophotes"]
    vals = iso.line_values(8)
    ok_vals = np.allclose(vals, [-0.875, -0.625, -0.375, -0.125, 0.125, 0.375, 0.625, 0.875])
    # Alias, vector X, Thickness 0.01: line pixels (cylinder centre at pixel 597, 3.676 px/mm)
    pos = [(px - 597.0) / 367.6 for px in (275, 367, 459, 551, 643)]
    ok_pos = all(min(abs(p - v) for v in vals) < 0.003 for p in pos)

    def ndz(px):
        x = (px - 597.0) / 367.6
        return math.sqrt(1.0 - x * x)
    prof = {0.0: (411, [212, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 203]),
            0.5: (411, [212, 210, 190, 146, 78, 8, 8, 8, 8, 8, 8, 8, 8, 8, 86, 146, 184, 202, 203]),
            1.0: (411, [212, 211, 206, 194, 177, 153, 125, 90, 50, 18, 61, 98, 130, 155, 175, 190, 199, 203, 203])}
    worst = 0.0
    for sharp, (px0, row) in prof.items():
        for i, v in enumerate(row):
            px = px0 - 1 + i
            base = 213 - (px - 410) * 0.47 if px < 419 else 203 - (px - 428) * 0.5
            meas = min(max((base - v) / (base - 8), 0.0), 1.0)
            worst = max(worst, abs(meas - float(iso.line_darkness(ndz(px), 8, 0.1, sharp))))
    check("Isophotes as Alias 2027: lines at n.v = +-0.125 .. +-0.875 (Count 8), Alias' line positions (vector X) and "
          "pixel profiles (Thickness 0.1, Sharpness 0 / 0.5 / 1) within 0.1", ok_vals and ok_pos and worst < 0.1,
          f"positions {np.round(pos, 4)}, worst profile error {worst:.3f}")

    # the 1-pixel line centres traced on a displayed cylinder R 100 (axis along y): x = -R sqrt(1 - c^2)
    w = math.sqrt(0.5)
    pts = [(ax * k, y * k, az * k) for (ax, az) in ((-100.0, 0.0), (-100.0, 100.0), (0.0, 100.0)) for y in (0.0, 100.0)]
    ob = root.create_cage("SMOKE_iso_cyl", (2, 1, [0, 0, 0, 1, 1, 1], [0, 0, 1, 1], 3, 2, pts,
                                             [1.0, 1.0, w, w, 1.0, 1.0]), [ctx.collection])
    root.rebuild_display(ob)
    disp = root.display_child(ob)
    seg = iso._object_segments(disp, (0.0, 0.0, 1.0), vals)
    xs = seg.reshape(-1, 3)[:, 0] / k
    ok_seg = len(seg) > 0
    for c in (0.125, 0.375, 0.625, 0.875):
        want = -100.0 * math.sqrt(1.0 - c * c)
        near = xs[np.abs(xs - want) < 3.0]
        ok_seg = ok_seg and len(near) > 0 and np.max(np.abs(near - want)) < 0.6
    sce = ctx.scene
    sce.surfcore_iso_eval = True
    on = any(m is not None and m.name == iso.MAT_NAME for m in disp.data.materials)
    sce.surfcore_curv_eval = True                   # another diagnostic shade switches it off
    off = not sce.surfcore_iso_eval
    sce.surfcore_curv_eval = False
    restored = not any(m is not None and m.name == iso.MAT_NAME for m in disp.data.materials)
    check("Isophotes: line centres traced on the display at x = -R sqrt(1 - c^2) within 0.6 mm; the material comes "
          "and goes; one diagnostic shade at a time", ok_seg and on and off and restored,
          f"{len(seg)} segments, on {on}, off {off}, restored {restored}")



def _view3d():
    for a in ctx.window.screen.areas:
        if a.type == 'VIEW_3D':
            return a, [r for r in a.regions if r.type == 'WINDOW'][0]
    return None, None


def t_cv_box():
    """Pick CV with a box (Alias: every CV in the box): on the shared edge of two surfaces the CVs lie on
    each other, and a third surface 5 mm above covers them in the Top view; Blender's box select (X-ray off)
    picks only CVs it sees, one per pixel, here none; the box pick takes all four (and Subtract takes them
    away)."""
    import bmesh
    from mathutils import Quaternion, Vector
    from bpy_extras.view3d_utils import location_3d_to_region_2d as l2r
    area, region = _view3d()
    if area is None:
        check("Pick CV box (no 3D view open)", False)
        return
    r3d = area.spaces.active.region_3d
    keep = (r3d.view_perspective, r3d.view_rotation.copy(), r3d.view_location.copy(), r3d.view_distance)

    def quad(name, x0, y0=0, z=0, w=10, h=10):
        P = [(x0 + w * i, y0 + h * j, z) for i in range(2) for j in range(2)]
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in p) for p in P], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A, B = quad("SMOKE_cvboxA", 0), quad("SMOKE_cvboxB", 10)
    C = quad("SMOKE_cvboxC", -5, y0=-5, z=5, w=30, h=20)          # covers the shared edge, seen from the top
    try:
        r3d.view_perspective = 'ORTHO'
        r3d.view_rotation = Quaternion((1, 0, 0, 0))
        r3d.view_location = Vector((10 * k, 5 * k, 0))
        r3d.view_distance = 60 * k
        r3d.update()
        with ctx.temp_override(area=area, region=region):
            c = bpy.context
            pick([A, B])
            c.view_layer.objects.active = A
            root.set_controls(A, True)
            root.set_controls(B, True)
            bpy.ops.surfcore.pick_mode(mode="CV")
            nv = {o.name: len(o.data.vertices) for o in c.objects_in_mode}

            def sel():
                return {o.name: sorted(v.index for v in bmesh.from_edit_mesh(o.data).verts if v.select)
                        for o in c.objects_in_mode}
            p0 = l2r(region, r3d, Vector((10 * k, -2 * k, 0)))
            p1 = l2r(region, r3d, Vector((10 * k, 12 * k, 0)))
            box = (int(p0.x - 15), int(p0.y), int(p1.x + 15), int(p1.y))
            bpy.ops.view3d.select_box('EXEC_DEFAULT', xmin=box[0], ymin=box[1], xmax=box[2], ymax=box[3], mode='SET',
                                      wait_for_input=False)
            blender = sel()
            root._cv_box[:] = [(box, "SET")]
            root._box_all_cvs()
            ours = sel()
            bpy.ops.view3d.select_box('EXEC_DEFAULT', xmin=box[0], ymin=box[1], xmax=box[2], ymax=box[3], mode='SUB',
                                      wait_for_input=False)
            root._cv_box[:] = [(box, "SUB")]
            root._box_all_cvs()
            gone = sel()
            bpy.ops.object.mode_set(mode='OBJECT')
        ctx.scene.surfcore_pick_mode = "OBJECT"
        root.set_controls(A, False)
        root.set_controls(B, False)
        want = {A.name: [2, 3], B.name: [0, 1]}
        blender = {n: v for n, v in blender.items() if n in want}
        ours = {n: v for n, v in ours.items() if n in want}
        gone = {n: v for n, v in gone.items() if n in want}
        check("Pick CV box: both surfaces' CVs on the shared edge are picked (Blender's box alone keeps one of each "
              "pair, none hidden under another surface), Subtract takes all of them away", ours == want and gone == {A.name: [], B.name: []}
              and blender != want, f"Blender {blender}, box pick {ours}, after Subtract {gone}, CVs {nv}, box {box}, region {region.width}x{region.height}")
    finally:
        r3d.view_perspective, r3d.view_rotation, r3d.view_location, r3d.view_distance = keep
        for o in (A, B, C):
            d = root.display_child(o)
            if d:
                bpy.data.objects.remove(d)
            bpy.data.objects.remove(o)


def t_pick_tools():
    """Pick palette as Alias 2027 (alias_check/PICK_2027.md): Pick Component's types and Surface Types (Multi Span /
    Single Span / Trimmed / All, defaults all on and All), Pick Locator's kinds, All Objects/Lights, Pick by Shader,
    Pick by Layer, Face (four corner CVs), Cloud and Pick Visible (only what is seen)."""
    from mathutils import Quaternion, Vector
    pk = sys.modules[M + ".picking"]
    me = sys.modules[M + ".measure"]
    dg = sys.modules[M + ".diagnose"]
    imp = sys.modules[M + ".importing"]
    X = Y = 30000.0 * k                         # 30 m: away from anything else in the scene

    def patch(name, x0, y0, z=0.0, size=100.0, spans=1):
        n = spans + 1
        kn = [0.0] + [i / spans for i in range(n)] + [1.0]
        pts = [((x0 + size * i / spans) * k + X, (y0 + size * j) * k + Y, z * k) for i in range(n) for j in range(2)]
        ob = root.create_cage("SMOKE_pk_" + name, (1, 1, kn, [0.0, 0.0, 1.0, 1.0], n, 2, pts, [1.0] * (2 * n)),
                              [ctx.collection])
        root.rebuild_display(ob)
        return ob

    s1 = patch("single", 0, 0)
    s2 = patch("multi", 200, 0, spans=3)
    sh = patch("shell", 400, 0)
    sh["sc_shell"] = "SMOKE_pk_shellset"
    circ = ce.new_curve(ctx, "SMOKE_pk_circ", sc.circle_open((X + 650 * k, Y + 50 * k, 0), (X + 700 * k, Y + 50 * k, 0),
                                                             (0, 0, 1), 6, 1))
    pick([circ])
    bpy.ops.surfcore.set_planar('EXEC_DEFAULT')
    tr = ctx.view_layer.objects.active
    tr.name = "SMOKE_pk_trimmed"
    c1 = mk("pk_curve", [(X / k, Y / k - 100, 0), (X / k + 100, Y / k - 100, 0)], 1)
    lamp = bpy.data.objects.new("SMOKE_pk_light", bpy.data.lights.new("SMOKE_pk_light", 'POINT'))
    ctx.collection.objects.link(lamp)
    cme = bpy.data.meshes.new("SMOKE_pk_cloud")
    cme.from_pydata([(X + (900 + 10 * i) * k, Y + 50 * k, 0.0) for i in range(5)], [], [])
    cloud = bpy.data.objects.new("SMOKE_pk_cloud", cme)
    ctx.collection.objects.link(cloud)
    mme = bpy.data.meshes.new("SMOKE_pk_mesh")
    mme.from_pydata([(X + 1100 * k, Y, 0), (X + 1200 * k, Y, 0), (X + 1200 * k, Y + 100 * k, 0), (X + 1100 * k, Y + 100 * k, 0)],
                     [], [(0, 1, 2, 3)])
    mesh = bpy.data.objects.new("SMOKE_pk_mesh", mme)
    ctx.collection.objects.link(mesh)
    cpt = bpy.data.objects.new("SMOKE_pk_cpoint", None)
    cpt["sc_construction"] = "POINT"
    ctx.collection.objects.link(cpt)
    ld = me.make_distance(ctx, (X, Y, 0), (X + 10 * k, Y, 0))
    ldev = dg.new_locator(ctx, "DEVIATION", "SMOKE_pk_dev", {"pts": [[X, Y, 0.0]]})
    lann = dg.new_locator(ctx, "ANNOTATE", "SMOKE_pk_ann", {"pts": [[X, Y, 0.0]]})
    ours = [s1, s2, sh, tr, c1, lamp, cloud, mesh, cpt, ld, ldev, lann]
    sce = ctx.scene

    def allowed(**opts):
        o = sce.surfcore_pick_opts
        for n, _l in pk.COMPONENT_TYPES:
            setattr(o, n, opts.get(n, False))
        o.surface_type = opts.get("surface_type", "ALL")
        return {x.name for x in ours if pk.component_allowed(x, sce)}

    o = sce.surfcore_pick_opts
    defaults = all(getattr(o, n) for n, _l in pk.COMPONENT_TYPES) and o.surface_type == "ALL"
    every = allowed(**{n: True for n, _l in pk.COMPONENT_TYPES})
    cur = allowed(curves=True)
    single = allowed(surfaces=True, surface_type="SINGLE")
    multi = allowed(surfaces=True, shells=True, surface_type="MULTI")
    trimmed = allowed(surfaces=True, surface_type="TRIMMED")
    kinds = allowed(construction=True, lights=True, sections=True, meshes=True)
    others = allowed(others=True)
    bpy.ops.surfcore.pick_component('EXEC_DEFAULT', curves=True, construction=False, shells=False, surfaces=False,
                                    meshes=False, lights=False, sections=False, others=False)
    via_op = sce.surfcore_pick_mode == "COMPONENT" and o.curves and not o.surfaces
    for n, _l in pk.COMPONENT_TYPES:
        setattr(o, n, True)
    o.surface_type = "ALL"
    ok = (defaults and every == {x.name for x in ours} and cur == {c1.name} and single == {s1.name, tr.name}
          and multi == {s2.name} and trimmed == {tr.name}
          and kinds == {cpt.name, lamp.name, cloud.name, mesh.name}
          and others == {ld.name, ldev.name, lann.name} and via_op)
    check("Pick Component as Alias 2027: defaults all on / All; Curves only; Single Span / Multi Span / Trimmed; "
          "construction, lights, sections (clouds), meshes; locators under Others; shells apart from surfaces",
          ok, f"cur {cur}, single {single}, multi {multi}, trimmed {trimmed}, kinds {kinds}, others {others}")

    got = {}
    for name, kw in (("meas", dict(measurement=True, deviation=False, loc_others=False)),
                     ("dev", dict(measurement=False, deviation=True, loc_others=False)),
                     ("oth", dict(measurement=False, deviation=False, loc_others=True))):
        bpy.ops.surfcore.pick_locator('EXEC_DEFAULT', **kw)
        got[name] = {x.name for x in (ld, ldev, lann) if pk.matches(x, "LOCATOR")}
    bpy.ops.surfcore.pick_locator('EXEC_DEFAULT', measurement=True, deviation=True, loc_others=True)
    check("Pick Locator: Measurement / Deviation / Others pick their own locators (Alias' option window)",
          got == {"meas": {ld.name}, "dev": {ldev.name}, "oth": {lann.name}}, str(got))

    pick([])
    bpy.ops.surfcore.pick_all('EXEC_DEFAULT')
    sel = {x.name for x in ctx.selected_objects}
    check("All Objects/Lights picks every object, the light too", {x.name for x in ours} <= sel,
          str({x.name for x in ours} - sel))

    cad = sys.modules[M + ".cadio"]
    red = cad.color_material((1.0, 0.0, 0.0), "SMOKE_pk_red", {})
    cad.set_display_material(s2, red)
    shader = {x.name for x in pk.same_set(ctx, s1, "SHADER") if x in ours}
    shader_red = {x.name for x in pk.same_set(ctx, s2, "SHADER") if x in ours}
    lay = bpy.data.collections.new("SMOKE_pk_layer")
    lay[imp.LAYER_KEY] = True
    ctx.scene.collection.children.link(lay)
    for x in (c1, lamp):
        for c in list(x.users_collection):
            c.objects.unlink(x)
        lay.objects.link(x)
    layer = {x.name for x in pk.same_set(ctx, c1, "LAYER")}
    check("Pick by Shader: the surfaces with the same shader (plain ones together, the red one alone); Pick by "
          "Layer: everything on the clicked object's layer", shader == {s1.name, sh.name, tr.name}
          and shader_red == {s2.name} and layer == {c1.name, lamp.name}, f"{shader} / {shader_red} / {layer}")

    # in a 3D view, top orthographic: Face, Cloud, Pick Visible
    area, region = _view3d()
    if area is None:
        check("Pick tools in a 3D view (no 3D view open)", False)
        return
    r3d = area.spaces.active.region_3d
    keep = (r3d.view_perspective, r3d.view_rotation.copy(), r3d.view_location.copy(), r3d.view_distance)
    top = patch("top", 0, 300, z=10)            # covers `bot` completely, seen from the top
    bot = patch("bot", 0, 300, z=0)
    ours += [top, bot]
    try:
        r3d.view_perspective = 'ORTHO'
        r3d.view_rotation = Quaternion((1, 0, 0, 0))
        r3d.view_location = Vector((X + 600 * k, Y + 200 * k, 0.0))
        r3d.view_distance = 2000 * k
        r3d.update()
        from bpy_extras.view3d_utils import location_3d_to_region_2d as l2r
        with ctx.temp_override(area=area, region=region):
            c = bpy.context
            box = [l2r(region, r3d, Vector(p)) for p in ((X - 50 * k, Y - 50 * k, 0), (X + 1300 * k, Y + 500 * k, 0))]
            vis = {x.name for x in pk.visible_in_box(c, box[0].x, box[0].y, box[1].x, box[1].y)}
            cl = l2r(region, r3d, Vector((X + 920 * k, Y + 50 * k, 0)))
            hit_cloud = pk.pick_object_at(c, (cl.x, cl.y), "CLOUD")
            pick([s2])
            root.set_controls(s2, True)
            bpy.ops.surfcore.pick_mode(mode="FACE")
            fc = l2r(region, r3d, Vector(((200 + 50) * k + X, 50 * k + Y, 0)))   # inside the 2nd span's face
            face = pk.hull_face_at(bpy.context, (fc.x, fc.y))
            bpy.ops.surfcore.pick_mode(mode="FACE_LOOP")
            eu = l2r(region, r3d, Vector(((200 + 50) * k + X, Y, 0)))           # on the hull edge along u, CVs 1-2
            ev = l2r(region, r3d, Vector(((200 + 100 / 3) * k + X, 50 * k + Y, 0)))   # on the edge along v at CV 1
            loop_u = pk.hull_line_at(bpy.context, (eu.x, eu.y), loop=True)
            loop_v = pk.hull_line_at(bpy.context, (ev.x, ev.y), loop=True)
            bpy.ops.object.mode_set(mode='OBJECT')
        sce.surfcore_pick_mode = "OBJECT"
        root.set_controls(s2, False)
        want_vis = {s1.name, s2.name, sh.name, tr.name, mesh.name, top.name}
        check("Pick Visible: a box picks the surfaces and meshes seen, not the one hidden under another",
              vis == want_vis, f"got {vis}, want {want_vis}")
        check("Cloud: a click on a point of a point cloud picks the cloud", hit_cloud is not None
              and hit_cloud.name == cloud.name, str(hit_cloud))
        check("Face: the hull face under the mouse gives its four corner CVs (2nd span of a 3-span patch: 2, 4, 5, 3)",
              face is not None and face[0] is s2 and face[1] == [2, 4, 5, 3], str(face))
        refl = bpy.data.collections.new("SMOKE_pk_reflayer")
        ctx.scene.collection.children.link(refl)
        refl.objects.link(s1)
        refl.hide_select = True                    # a Reference layer
        named = {o.name for o in pk.objects_named(bpy.context, "SMOKE_pk_sing* SMOKE_pk_multi")}
        refl.hide_select = False
        inner = bpy.data.collections.new("SMOKE_pk_reflayer_in")      # a layer inside a Reference folder
        refl.children.link(inner)
        refl.objects.unlink(s1)
        inner.objects.link(s1)
        refl.hide_select = True
        nested_ref = pk.on_reference_layer(s1) and pk._unselectable(s1)
        refl.hide_select = False
        inner.objects.unlink(s1)
        bpy.data.collections.remove(inner)
        bpy.data.collections.remove(refl)
        check("Pick by name (Tab in the Pick tool, Alias' prompt line): wildcards, an object of a Reference layer named "
              "too (Blender then refuses to select it), display children not; a layer inside a Reference folder "
              "counts as Reference", named == {s1.name, s2.name} and nested_ref, f"{named} {nested_ref}")
        check("Face Loop as Alias: a hull edge along u picks the two CV columns at its ends (2, 3, 4, 5), "
              "an edge along v the two rows (all 8 CVs here)",
              loop_u is not None and sorted(loop_u[1]) == [2, 3, 4, 5] and loop_v is not None
              and sorted(loop_v[1]) == list(range(8)), f"{loop_u} {loop_v}")
    finally:
        r3d.view_perspective, r3d.view_rotation, r3d.view_location, r3d.view_distance = keep
        if lay.name in bpy.data.collections:
            for x in list(lay.objects):
                lay.objects.unlink(x)
                ctx.collection.objects.link(x)
            bpy.data.collections.remove(lay)
        bpy.data.materials.remove(red)
        if lamp.data is not None and lamp.data.users <= 1:
            lamp_data = lamp.data
            bpy.data.objects.remove(lamp)
            bpy.data.lights.remove(lamp_data)



def t_iso_angle():
    """Diagnostic Shade > Iso Angle as Alias 2027 (alias_check/ISO_ANGLE_2027.md), measured on a cylinder R 100 seen
    from the top (3.676 px/mm, so x = n . v = pixel offset / 367.6), vector X."""
    ia = sys.modules[M + ".isoangle"]
    bg = 13.0                                       # Alias' black there

    def prof_err(pairs, **kw):
        xs = np.array([d / 367.6 for d, _v in pairs])
        meas = np.array([(v - bg) / (255.0 - bg) for _d, v in pairs])
        got = ia.colour(xs, "SINGLE", **kw)[:, 0]
        return float(np.max(np.abs(np.clip(meas, 0, 1) - got)))

    # Single, Width 8: the band ends at |x| = 8 / 180 (16.3 px); Blur 0.01 and 0.1 tails (mean of both sides)
    b001 = [(15, 255), (16, 250), (17, 166), (18, 111), (19, 81), (20, 59), (21, 45), (22, 34), (23, 26), (24, 19)]
    b01 = [(15, 255), (20, 183), (25, 146), (30, 121), (40, 88), (50, 65), (60, 48), (70, 36), (80, 27), (90, 20)]
    e1, e2 = prof_err(b001, width=8.0, blur=0.01), prof_err(b01, width=8.0, blur=0.1)
    # Width 4 / 16: saturated up to 8 / 32.5 px, black 10 / 41 px out
    w4 = ia.colour([7.5 / 367.6, 17 / 367.6], "SINGLE", width=4.0)[:, 0]
    w16 = ia.colour([32 / 367.6, 41 / 367.6], "SINGLE", width=16.0)[:, 0]
    check("Iso Angle Single as Alias 2027: band |n.v| <= Width / 180 (Width 4 / 8 / 16), its Blur tail (0.01, 0.1) "
          "within 0.1 of Alias' pixels", e1 < 0.1 and e2 < 0.1 and w4[0] == 1 and w4[1] < 0.03 and w16[0] == 1
          and w16[1] < 0.03, f"errors {e1:.3f} / {e2:.3f}, w4 {w4}, w16 {w16}")

    def edges(kind, n):
        xs = np.linspace(0.0005, 0.9995, 4000)
        c = ia.colour(xs, kind, bands=n, blur=0.0)
        ch = np.any(np.abs(np.diff(c, axis=0)) > 0.1, axis=1)
        return [round(float(x), 3) for x in (xs[:-1][ch] + xs[1:][ch]) / 2]

    def near(a, b):
        return len(a) == len(b) and all(abs(p - q) < 0.002 for p, q in zip(a, b))

    def cols(kind, n, xs):
        return [tuple(int(round(v * 255)) for v in c) for c in ia.colour(xs, kind, bands=n, blur=0.0)]

    K, Wh, R = (0, 0, 0), (255, 255, 255), (255, 0, 0)
    ok = (near(edges("DOUBLE", 2), [0.5]) and near(edges("DOUBLE", 3), [0.333, 0.667])
          and near(edges("DOUBLE", 4), [0.25, 0.5, 0.75])
          and cols("DOUBLE", 4, [0.125, 0.375, 0.625, 0.875]) == [Wh, K, Wh, K]
          and cols("DOUBLE", 3, [0.17, 0.5, 0.83]) == [K, Wh, K]
          and near(edges("MULTIPLE", 3), [0.111, 0.333, 0.556, 0.778])
          and cols("MULTIPLE", 3, [0.05, 0.22, 0.44, 0.66, 0.89]) == [Wh, K, R, Wh, K]
          and cols("MULTIPLE", 2, [0.17, 0.5, 0.83]) == [R, Wh, K]
          and cols("MULTIPLE", 4, [0.08, 0.25, 0.42, 0.58, 0.75, 0.92]) == [R, Wh, K, R, Wh, K]
          and near(edges("RAINBOW", 4)[:3], [0.071, 0.143, 0.214])
          and cols("RAINBOW", 4, [0.035, 0.1, 0.18, 0.25, 0.32, 0.39, 0.46, 0.96]) ==
          [(142, 0, 255), (75, 0, 130), (0, 0, 255), (0, 255, 0), (255, 255, 0), (255, 127, 0), (255, 0, 0),
           (255, 0, 0)])
    # Double, 2 bands, Blur 0.1: Alias' edge at n.v = 0.5
    meas = [(0.476, 241), (0.49, 203), (0.503, 80), (0.517, 20), (0.53, 4)]
    got = ia.colour([m[0] for m in meas], "DOUBLE", bands=2, blur=0.1)[:, 0]
    eb = float(np.max(np.abs(got - np.array([m[1] / 255.0 for m in meas]))))
    check("Iso Angle Double / Multiple / Rainbow as Alias 2027: stripe edges at Alias' n.v (2 / 3 / 4 bands), colours "
          "from the edge (black, white / black, white, red / red .. violet); Blur 0.1 edge within 0.12",
          ok and eb < 0.12, f"double {edges('DOUBLE', 3)}, multiple {edges('MULTIPLE', 3)}, "
                            f"rainbow {edges('RAINBOW', 4)[:3]}, blur edge error {eb:.3f}")

    # the material on the displays, Material Preview + Standard, one diagnostic shade at a time
    sce = ctx.scene
    pts = [(-100.0 * k, 0.0, 0.0), (-100.0 * k, 100.0 * k, 0.0), (0.0, 0.0, 100.0 * k), (0.0, 100.0 * k, 100.0 * k)]
    ob = root.create_cage("SMOKE_isoang", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
    root.rebuild_display(ob)
    disp = root.display_child(ob)
    vt = sce.view_settings.view_transform
    ok = True
    for kind in ("SINGLE", "DOUBLE", "MULTIPLE", "RAINBOW"):
        sce.surfcore_isoang_type = kind
        sce.surfcore_isoang_eval = True
        ok = ok and any(m is not None and m.name == ia.MAT_NAME for m in disp.data.materials)
        sce.surfcore_isoang_eval = False
    sce.surfcore_isoang_type = "SINGLE"
    sce.surfcore_isoang_eval = True
    std = sce.view_settings.view_transform == "Standard"
    sce.surfcore_iso_eval = True                    # Isophotes switches Iso Angle off
    off = not sce.surfcore_isoang_eval
    sce.surfcore_iso_eval = False
    back = sce.view_settings.view_transform == vt and not any(
        m is not None and m.name == ia.MAT_NAME for m in disp.data.materials)
    check("Iso Angle: the material for each Map Type on the displays, Standard view transform while on and put back; "
          "one diagnostic shade at a time", ok and std and off and back, f"materials {ok}, standard {std}, off {off}, "
                                                                          f"restored {back}")


def t_light_tunnel():
    """Diagnostic Shade > Light Tunnel (Alias: "linear reflections ... a cylindrical tunnel of long lights"; settings
    10 bands, Band Width 0.2, Fringe 0, Intensity 1; tunnel r 100, length 1000 along X at the origin): 10 long lights
    36 deg apart round the tunnel (the first overhead), each 7.2 deg wide, seen in the reflection; the material on the
    displays, one diagnostic shade at a time; Center Tunnel."""
    lt = sys.modules[M + ".lighttunnel"]

    def val(x=0.0, phi=0.0, **kw):
        a = dict(centre=(0, 0, 0), axis=(1, 0, 0), radius=100 * k, length=1000 * k, bands=10, width=0.2)
        a.update(kw)
        r = [(0.0, math.sin(math.radians(phi)), math.cos(math.radians(phi)))]
        return float(lt.tunnel_value([(x * k, 0.0, 0.0)], r, **a)[0])
    got = [val(0), val(450), val(600), val(phi=3), val(phi=4), val(phi=18), val(phi=36), val(phi=-36),
           val(phi=4, fringe=0.1), val(intensity=0.5)]
    want = [1.0, 1.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0 - (4 / 36 - 0.1) / 0.1, 0.5]
    check("Light Tunnel: long lights 36 deg apart round the tunnel (the first overhead), 7.2 deg wide, along its "
          "length and dark beyond its ends; Fringe softens the edge, Intensity scales",
          all(abs(g - w) < 1e-9 for g, w in zip(got, want)), f"{[round(g, 4) for g in got]}")
    sce = ctx.scene
    # Alias 2027.1 (alias_check/LIGHT_TUNNEL_2027.md): points and reflected eye rays read off its bands (1 white)
    alias = [((1103.66, -165.13, 0.00), (0.52198, 0.82526, 0.21562), 1), ((1138.41, -165.53, 0.00), (0.54335, 0.81222, 0.21230), 1),
             ((1159.08, 64.00, 0.00), (0.47872, 0.85906, 0.18122), 0), ((1140.77, 73.21, 0.00), (0.46574, 0.86615, 0.18131), 0),
             ((1157.89, 405.05, 57.89), (-0.11500, 0.91181, 0.39419), 1), ((1178.88, 360.09, 78.88), (-0.10466, 0.90366, 0.41526), 1),
             ((1088.55, 457.66, -11.45), (-0.15338, 0.92550, 0.34629), 0), ((1072.47, 336.94, -27.53), (-0.17443, 0.91611, 0.36099), 0),
             ((1013.85, -350.00, 93.72), (0.54743, -0.82017, -0.16626), 0)]
    keys = {kk: sce.pop(kk) for kk in ("sc_tunnel_radius", "sc_tunnel_length") if kk in sce}
    try:
        defaults = (sce.surfcore_tunnel_radius / k, sce.surfcore_tunnel_length / k)
        _c, _a, rad, length, bands, width, fringe, inten = lt.settings(sce)
        vals = [float(lt.tunnel_value([tuple(x * k for x in p)], [r], centre=(0, 0, 0), axis=(1, 0, 0), radius=rad,
                                      length=length, bands=bands, width=width)[0]) for p, r, _w in alias]
    finally:
        for kk, vv in keys.items():
            sce[kk] = vv
    check("Light Tunnel as Alias 2027.1: defaults radius 1000 mm, length 10 m (Alias' prefs in cm); 9 rays read off "
          "Alias' bands (flat, 45 deg and vertical surfaces) white / dark as Alias",
          abs(defaults[0] - 1000) < 1e-3 and abs(defaults[1] - 10000) < 1e-2
          and [round(v) for v in vals] == [w for _p, _r, w in alias], f"{defaults} {vals}")
    pts = [(-100.0 * k, 0.0, 0.0), (-100.0 * k, 100.0 * k, 0.0), (0.0, 0.0, 100.0 * k), (0.0, 100.0 * k, 100.0 * k)]
    ob = root.create_cage("SMOKE_tunnel", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
    root.rebuild_display(ob)
    disp = root.display_child(ob)
    vt = sce.view_settings.view_transform
    sce.surfcore_tunnel = True
    on = any(m is not None and m.name == lt.MAT_NAME for m in disp.data.materials)
    std = sce.view_settings.view_transform == "Standard"
    sce.surfcore_isoang_eval = True                 # Iso Angle switches the tunnel off
    off = not sce.surfcore_tunnel
    sce.surfcore_isoang_eval = False
    back = sce.view_settings.view_transform == vt and not any(
        m is not None and m.name == lt.MAT_NAME for m in disp.data.materials)
    check("Light Tunnel: its material on the displays, Standard view transform while on and put back; one "
          "diagnostic shade at a time", on and std and off and back,
          f"material {on}, standard {std}, off {off}, restored {back}")
    old_c = tuple(sce.surfcore_tunnel_centre)
    pick([ob])
    r = bpy.ops.surfcore.center_tunnel('EXEC_DEFAULT')
    c = np.array(sce.surfcore_tunnel_centre) / k
    sce.surfcore_tunnel_centre = old_c
    check("Center Tunnel: the tunnel's centre at the picked surface's centre", r == {'FINISHED'}
          and np.abs(c - (-50, 50, 50)).max() < 1e-6, f"{r} centre {c.round(4)}")


def t_user_texture_box_mode():
    """Diagnostic Shade > User Defined Texture (Alias: a texture reflected on the selected surfaces; default textures
    or the user's own) and Box Mode (Alias: the subdivision control cage shaded flat, Color 117 grey)."""
    ut = sys.modules[M + ".usertexture"]
    sce = ctx.scene

    def patch(name, dx):
        pts = [((dx - 100.0) * k, 0.0, 0.0), ((dx - 100.0) * k, 100.0 * k, 0.0), (dx * k, 0.0, 100.0 * k),
               (dx * k, 100.0 * k, 100.0 * k)]
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    a, b = patch("SMOKE_utexA", 0), patch("SMOKE_utexB", 300)
    da, db = root.display_child(a), root.display_child(b)

    def has(d):
        return any(m is not None and m.name == ut.MAT_NAME for m in d.data.materials)
    vt = sce.view_settings.view_transform
    pick([a])
    sce.surfcore_usertex_source = "COLOR_GRID"
    sce.surfcore_usertex = True
    only = has(da) and not has(db)
    img = bpy.data.materials[ut.MAT_NAME].node_tree.nodes
    tex = next(n for n in img if n.type == 'TEX_IMAGE').image
    grid = tex is not None and tex.generated_type == 'COLOR_GRID'
    root.rebuild_display(a)                         # a rebuilt display keeps it
    kept = has(root.display_child(a))
    sce.surfcore_usertex_source = "IMAGE"           # no image of one's own yet: the colour grid
    fallback = next(n for n in bpy.data.materials[ut.MAT_NAME].node_tree.nodes if n.type == 'TEX_IMAGE').image == tex
    sce.surfcore_usertex_source = "COLOR_GRID"
    std = sce.view_settings.view_transform == "Standard"
    sce.surfcore_isoang_eval = True                 # another shade switches it off
    off = not sce.surfcore_usertex
    sce.surfcore_isoang_eval = False
    back = not has(root.display_child(a)) and sce.view_settings.view_transform == vt
    check("User Defined Texture: reflected on the picked surface only (default Color Grid), kept when its display is "
          "rebuilt, Image without an image falls back to the grid; one shade at a time, settings put back",
          only and grid and kept and fallback and std and off and back,
          f"only picked {only}, grid {grid}, kept {kept}, fallback {fallback}, standard {std}, off {off}, back {back}")
    # Box Mode: a subdivided cube's subdivision hidden while on, back after; a plain mesh untouched
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=20 * k)
    me = bpy.data.meshes.new("SMOKE_box")
    bm.to_mesh(me)
    bm.free()
    cube = bpy.data.objects.new("SMOKE_box", me)
    ctx.collection.objects.link(cube)
    mod = cube.modifiers.new("Subdivision", 'SUBSURF')
    sce.surfcore_boxmode = True
    hidden = not mod.show_viewport
    bx = sys.modules[M + ".boxmode"]
    try:
        import gpu
        off_ = gpu.types.GPUOffScreen(32, 32)
        with off_.bind():
            bx._draw()
        off_.free()
        drew = True
    except Exception as e:                           # (no GPU in some background runs)
        drew = "no GPU" if "GPU" in str(e) or "gpu" in str(e) else repr(e)
    sce.surfcore_zebra = True                       # another shade switches it off
    off2 = not sce.surfcore_boxmode and mod.show_viewport
    sce.surfcore_zebra = False
    sce.surfcore_boxmode = True
    sce.surfcore_boxmode = False
    restored = mod.show_viewport
    check("Box Mode: the subdivision objects' subdivision hidden while on (their cage drawn flat), put back when off "
          "or when another shade comes on", hidden and off2 and restored and drew in (True, "no GPU"),
          f"hidden {hidden}, off by Zebra {off2}, restored {restored}, overlay {drew}")


def t_pick_reference():
    """Pick Reference (Alias: objects of reference files; its option box: Curves, Surfaces, Shells, Meshes, all on;
    Level): in Blender, objects linked from another .blend file (or an empty instancing a linked collection). Pick
    Reference picks them and nothing else; the other pick modes leave them alone; the type options filter; Level
    Reference File picks every object of the file."""
    import tempfile
    pk = sys.modules[M + ".picking"]
    o = ctx.scene.surfcore_pick_opts
    obs = []
    for nm in ("SMOKE_refsrc", "SMOKE_refsrc2"):
        me = bpy.data.meshes.new(nm)
        me.from_pydata([(0, 0, 0), (k, 0, 0), (0, k, 0)], [], [(0, 1, 2)])
        obs.append(bpy.data.objects.new(nm, me))
    path = os.path.join(tempfile.gettempdir(), "surfcore_smoke_reference.blend")
    bpy.data.libraries.write(path, set(obs), fake_user=True)
    for ob in obs:
        me = ob.data
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(me)
    with bpy.data.libraries.load(path, link=True) as (data_from, data_to):
        data_to.objects = ["SMOKE_refsrc", "SMOKE_refsrc2"]
    ref, ref2 = data_to.objects
    ctx.collection.objects.link(ref)
    ctx.collection.objects.link(ref2)
    local_me = bpy.data.meshes.new("SMOKE_reflocal")
    local = bpy.data.objects.new("SMOKE_reflocal", local_me)
    ctx.collection.objects.link(local)
    ctx.view_layer.update()
    got = (pk.matches(ref, "REFERENCE"), pk.matches(local, "REFERENCE"), pk.matches(ref, "OBJECT"),
           pk.matches(local, "OBJECT"))
    old = (o.ref_meshes, o.ref_level)
    bpy.ops.surfcore.pick_reference(ref_meshes=False)
    filtered = not pk.matches(ref, "REFERENCE")
    mode = ctx.scene.surfcore_pick_mode
    bpy.ops.surfcore.pick_reference(ref_meshes=True, ref_level="FILE")
    whole = sorted(x.name for x in pk.reference_set(ctx, ref, o.ref_level))
    alt = sorted(x.name for x in pk.reference_set(ctx, ref, "ALTERNATIVE"))
    labels = [(i[0], i[1]) for i in pk.REFERENCE_LEVELS]
    default = type(o).bl_rna.properties["ref_level"].default
    o.ref_meshes, o.ref_level = old
    bpy.ops.surfcore.pick_mode(mode="OBJECT")
    lib = ref.library
    for x in (ref, ref2):
        ctx.collection.objects.unlink(x)
    bpy.data.objects.remove(local)
    bpy.data.meshes.remove(local_me)
    if lib is not None:
        bpy.data.libraries.remove(lib)
    try:
        os.remove(path)
    except OSError:
        pass
    check("Pick Reference: a linked object (a reference) is picked by Pick Reference only, a local one by the other "
          "modes only; Meshes off leaves the reference's meshes; Level File picks the whole file, Alternative every "
          "reference (not the local object); Pick Level as Alias 2027.1 (Alternative, File, Layer, Object, Component; "
          "default Component = the clicked object)",
          got == (True, False, False, True) and filtered and mode == "REFERENCE"
          and whole == ["SMOKE_refsrc", "SMOKE_refsrc2"] and alt == whole
          and [l for _i, l in labels] == ["Alternative", "File", "Layer", "Object", "Component"]
          and default == "OBJECT" and labels[-1][0] == "OBJECT",
          f"{got}, filtered {filtered}, mode {mode}, file {whole}, alternative {alt}, {labels}, default {default}")


def t_layer_names_alias():
    """Layers > New Layer / New Folder named as Alias 2027.1 (2026-12-14): L<number>, F<number>, one numbering."""
    import re
    made = []
    act = ctx.view_layer.active_layer_collection         # New Layer makes the new layer active
    try:
        before = {c.name for c in bpy.data.collections}
        bpy.ops.surfcore.layer_new(kind="LAYER")
        lay = [c.name for c in bpy.data.collections if c.name not in before]
        before = {c.name for c in bpy.data.collections}
        bpy.ops.surfcore.layer_new(kind="FOLDER")
        fol = [c.name for c in bpy.data.collections if c.name not in before]
        made = lay + fol
        nl = int(lay[0][1:]) if lay and re.fullmatch(r"L\d+", lay[0]) else None
        nf = int(fol[0][1:]) if fol and re.fullmatch(r"F\d+", fol[0]) else None
        ok = nl is not None and nf is not None and nf != nl
    finally:
        ctx.view_layer.active_layer_collection = act
        for n in set(made):
            c = bpy.data.collections.get(n)
            if c is not None:
                bpy.data.collections.remove(c)
    check("Layers > New Layer / New Folder named as Alias 2027.1: L<number> / F<number>, one numbering",
          ok, f"{lay} {fol}")


def t_symmetric_modeling():
    """Symmetric Modeling (Alias: a symmetric object that follows its original): the mirror image of a trimmed
    bicubic surface across XZ (Y = 0), its trim reflected with it; with history it follows when the original's CVs
    move; without, a plain copy."""
    se = sys.modules[M + ".surfedit"]
    st = sys.modules[M + ".surftools"]
    du = sys.modules[M + ".degree_ui"]
    kn = [0, 0, 0, 0, 1, 1, 1, 1]
    pts = [((i * 30) * k, (20 + j * 25 + 5 * (i % 2)) * k, (8 * math.sin(i + j)) * k) for i in range(4) for j in range(4)]
    ob = root.create_cage("SMOKE_symm", (3, 3, kn, kn, 4, 4, pts, None), [ctx.collection])
    ob["sc_trim"] = json.dumps({"loops": [[(0.1, 0.1), (0.9, 0.2), (0.5, 0.9)]]})
    root.rebuild_display(ob)
    pick([ob])
    r = bpy.ops.surfcore.mirror(plane="Y", create_history=True)
    m = bpy.data.objects.get("SMOKE_symm mirror")

    def agree():
        S = root.surface_tuple(ob, world=True)
        T = root.surface_tuple(m, world=True)
        uv = [(a / 4, b / 4) for a in range(5) for b in range(5)]
        P = np.array(sc.surface_eval(S, uv)[0])
        Q = np.array(sc.surface_eval(T, [(1 - u, v) for u, v in uv])[0])
        P[:, 1] *= -1
        return float(np.abs(P - Q).max()) / k
    d0 = agree() if m is not None else 1e9
    lp = json.loads(m["sc_trim"])["loops"][0] if m is not None and "sc_trim" in m else []
    trim_ok = sorted((round(a, 9), round(b, 9)) for a, b in lp) == sorted([(0.9, 0.1), (0.1, 0.2), (0.5, 0.9)])
    area = lambda o: sum(p.area for p in root.display_child(o).data.polygons)
    a0, a1 = area(ob), area(m)
    S = root.surface_tuple(ob)                      # move the original's CVs: the mirror follows
    moved = [(x, y, z + 6 * k * (x > 40 * k)) for x, y, z in S[6]]
    du.write_surface(ob, (*S[:6], moved, S[7]))
    root.rebuild_display(ob)
    st.update_builds_using(ob.name)
    d1 = agree()
    pick([ob])
    bpy.ops.surfcore.mirror(plane="Y", create_history=False)
    c = ctx.view_layer.objects.active
    plain = c is not None and c is not m and "sc_build" not in c and "sc_trim" in c
    for o in (c, m, ob):
        if o is not None:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    check("Symmetric Modeling: the mirror image across XZ, its trim reflected (same trimmed area), following its "
          "original's CV edits (history); Create History off: a plain trimmed copy",
          r == {'FINISHED'} and d0 < 1e-9 and trim_ok and abs(a0 - a1) < 1e-6 * max(a0, 1e-12) and d1 < 1e-9 and plain,
          f"{r} off {d0:.1e} mm, trim {trim_ok}, areas {a0:.6g} / {a1:.6g}, after the edit {d1:.1e} mm, plain {plain}")


def t_layer_symmetry():
    """Layers > Symmetry (Alias: On / Off, Set Symmetry Plane, Create Symmetric Geometry, Suspend Symmetry Display):
    a collection's symmetrical half is an empty instancing it, scaled -1 across the plane (live, not pickable); Create
    Symmetric Geometry makes real mirrored surfaces (trims kept) and curves and switches the symmetry off."""
    ls = sys.modules[M + ".layersymm"]
    pk = sys.modules[M + ".picking"]
    coll = bpy.data.collections.new("SMOKE_symmlayer")
    ctx.scene.collection.children.link(coll)
    pts = [(0.0, 10 * k, 0.0), (0.0, 60 * k, 0.0), (50 * k, 10 * k, 20 * k), (50 * k, 60 * k, 20 * k)]
    srf = root.create_cage("SMOKE_symmsrf", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [coll])
    srf["sc_trim"] = json.dumps({"loops": [[(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]]})
    root.rebuild_display(srf)
    crv = sys.modules[M + ".curveedit"].new_curve(ctx, "SMOKE_symmcrv",
                                                 (3, [0, 0, 0, 0, 1, 1, 1, 1],
                                                  [(0, 20 * k, 0), (10 * k, 30 * k, 5 * k), (20 * k, 30 * k, 5 * k),
                                                   (30 * k, 20 * k, 0)], None), srf)
    pick([srf])
    r = bpy.ops.surfcore.layer_symmetry(on=True)
    e = ls.half_of(coll)
    on = e is not None and tuple(e.scale) == (1.0, -1.0, 1.0) and e.hide_select and not pk.matches(e, "OBJECT") \
        and pk.kind_of(e) is None and coll.name not in [c.name for c in e.users_collection]
    bpy.ops.surfcore.layer_symmetry_plane(plane="Z")
    zplane = ls.half_of(coll) is e and tuple(e.scale) == (1.0, 1.0, -1.0)
    ctx.scene.surfcore_symm_suspend = True
    sus = e.hide_viewport
    ctx.scene.surfcore_symm_suspend = False
    shown = not e.hide_viewport
    bpy.ops.surfcore.layer_symmetry_plane(plane="Y")
    pick([srf])
    r2 = bpy.ops.surfcore.layer_symmetry_create()
    ms = bpy.data.objects.get("SMOKE_symmsrf_symmetric")
    mc = bpy.data.objects.get("SMOKE_symmcrv_symmetric")
    geo = False
    if ms is not None and mc is not None:
        A = np.array(root.surface_tuple(srf, world=True)[6])
        B = np.array(root.surface_tuple(ms, world=True)[6])
        A[:, 1] *= -1
        C = np.array(sys.modules[M + ".curves"].curve_tuple(crv, world=True)[2])
        D = np.array(sys.modules[M + ".curves"].curve_tuple(mc, world=True)[2])
        C[:, 1] *= -1
        geo = (sorted(map(tuple, np.round(A / k, 6))) == sorted(map(tuple, np.round(B / k, 6)))
               and np.allclose(C, D) and "sc_trim" in ms)
    off = ls.half_of(coll) is None and not ls.is_symmetric(coll)
    pick([srf])
    bpy.ops.surfcore.layer_symmetry(on=True)
    bpy.ops.surfcore.layer_symmetry(on=False)
    off2 = ls.half_of(coll) is None
    for o in list(coll.all_objects):
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(coll)
    h = bpy.data.collections.get(ls.HOLDER)
    if h is not None and not h.objects:
        bpy.data.collections.remove(h)
    check("Layer Symmetry: the half an unpickable instance scaled -1 across XZ (Alias 2027.1's default: normal +Y "
          "through the origin), Set Symmetry Plane XY, Suspend hides it; Create Symmetric Geometry: the mirrored trimmed "
          "surface and curve named <name>_symmetric on the layer, symmetry off (as Alias); Off removes the half",
          r == {'FINISHED'} and on and zplane and sus and shown and r2 == {'FINISHED'} and geo and off and off2,
          f"on {on}, plane Z {zplane}, suspend {sus}/{shown}, create {r2} geometry {geo}, off {off}/{off2}")


def t_layers():
    """Alias' Layers menu on collections: New Layer from Selected Objects (the surface with its display), Pick Objects,
    State Reference (not pickable, Blender's Disable Selection) / Inactive (templated) / Pickable, Duplicate Layer(s)
    and Contents, Merge Duplicate Layers, Random / Clear Layer Colors, Delete (objects to the DefaultLayer), Delete
    Unused, Delete Layer and content."""
    ly = sys.modules[M + ".layers"]
    pk = sys.modules[M + ".picking"]
    sce = ctx.scene
    pts = [(0.0, 0.0, 0.0), (0.0, 30 * k, 0.0), (30 * k, 0.0, 0.0), (30 * k, 30 * k, 0.0)]
    srf = root.create_cage("SMOKE_lay", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
    root.rebuild_display(srf)
    disp = root.display_child(srf)
    pick([srf])
    r = bpy.ops.surfcore.layer_new(kind="FROM_OBJECTS", name="SMOKE_L1")
    L1 = bpy.data.collections.get("SMOKE_L1")
    moved = L1 is not None and srf.name in L1.objects and disp.name in L1.objects and len(srf.users_collection) == 1
    pick([srf])
    bpy.ops.surfcore.layer_pick()
    picked = srf.select_get()
    pick([srf])
    bpy.ops.surfcore.layer_state(state="REFERENCE")
    ref = L1.hide_select and not pk.matches(srf, "OBJECT")
    L1.hide_select = False                      # (to reach it again in the test)
    pick([srf])
    bpy.ops.surfcore.layer_state(state="INACTIVE")
    inact = pk.is_templated(srf) and disp.display_type == 'WIRE' and not L1.hide_select
    ly.set_state(sce, L1, "PICKABLE")
    normal = not pk.is_templated(srf) and not L1.hide_select and pk.matches(srf, "OBJECT")
    pick([srf])
    bpy.ops.surfcore.layer_duplicate()
    L2 = bpy.data.collections.get("SMOKE_L1.001")
    dup = L2 is not None and len(L2.objects) == 2 and any(root.display_child(o) is not None and
                                                          root.display_child(o).name in L2.objects
                                                          for o in L2.objects if not o.get("sc_display"))
    # (the scene-wide commands only on the test's own layers: the live scene's layers stay as they are)
    ly.random_colors(sce, layers=[L1, L2])
    coloured = L1.color_tag != 'NONE'
    ly.clear_colors(sce, layers=[L1, L2])
    cleared = L1.color_tag == 'NONE'
    nmerge = ly.merge_duplicates(sce, layers=[L2])
    merged = bpy.data.collections.get("SMOKE_L1.001") is None and len(L1.objects) == 4
    empty = ly.new_layer(sce, "SMOKE_empty")
    nun = ly.delete_unused(sce, layers=[empty])
    unused = bpy.data.collections.get("SMOKE_empty") is None and nun == 1
    pick([srf])
    bpy.ops.surfcore.layer_cleanup(action="DELETE")
    gone = bpy.data.collections.get("SMOKE_L1") is None and srf.name in sce.collection.objects
    L3 = ly.new_layer(sce, "SMOKE_L3")
    ly.move_to_layer([srf], L3)
    others = [o for o in sce.collection.objects if o.name.startswith("SMOKE_lay") and not o.get("sc_display")]
    for o in others:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    ly.delete_layer(sce, L3, contents=True)
    content = bpy.data.collections.get("SMOKE_L3") is None and "SMOKE_lay" not in bpy.data.objects
    check("Layers: New Layer from Selected Objects, Pick Objects, State Reference / Inactive / Pickable, Duplicate "
          "Layer(s) and Contents, Random / Clear Layer Colors, Merge Duplicate Layers, Delete Unused, Delete (to the "
          "DefaultLayer), Delete Layer and content",
          r == {'FINISHED'} and moved and picked and ref and inact and normal and dup and coloured and cleared
          and nmerge == 1 and merged and unused and gone and content,
          f"moved {moved}, pick {picked}, reference {ref}, inactive {inact}, pickable {normal}, duplicate {dup}, "
          f"colours {coloured}/{cleared}, merged {nmerge} {merged}, unused {unused}, delete {gone}, content {content}")


def t_subdiv_picks():
    """Pick > Subdiv (Alias: picks subdivision objects only), Subdiv Loop From Edge (Alias: the edge loop of a picked
    edge) and Subdiv Edge Loop (Edit Mode, edges): a 4 x 4 grid with a Subdivision Surface modifier; one inner edge
    grows into its loop of 4 edges."""
    import bmesh
    pk = sys.modules[M + ".picking"]
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=20 * k)
    me = bpy.data.meshes.new("SMOKE_subd")
    bm.to_mesh(me)
    bm.free()
    sub = bpy.data.objects.new("SMOKE_subd", me)
    ctx.collection.objects.link(sub)
    sub.modifiers.new("Subdivision", 'SUBSURF')
    me2 = bpy.data.meshes.new("SMOKE_plain")
    me2.from_pydata([(0, 0, 0), (k, 0, 0), (0, k, 0)], [], [(0, 1, 2)])
    plain = bpy.data.objects.new("SMOKE_plain", me2)
    ctx.collection.objects.link(plain)
    modes = (pk.matches(sub, "SUBDIV"), pk.matches(plain, "SUBDIV"))
    pick([sub])
    r1 = bpy.ops.surfcore.subdiv_edge_loop()
    edit = ctx.mode == 'EDIT_MESH' and tuple(ctx.tool_settings.mesh_select_mode) == (False, True, False)
    bm = bmesh.from_edit_mesh(me)
    bm.edges.ensure_lookup_table()
    inner = [e for e in bm.edges if not e.is_boundary and abs(e.verts[0].co.y - e.verts[1].co.y) < 1e-9
             and abs(e.verts[0].co.y) < 1e-9]
    for e in bm.edges:
        e.select = False
    inner[0].select = True
    for v in inner[0].verts:
        v.select = True
    bmesh.update_edit_mesh(me)
    r2 = bpy.ops.surfcore.subdiv_loop_from_edge()
    bm = bmesh.from_edit_mesh(me)
    n = sum(1 for e in bm.edges if e.select)
    bpy.ops.object.mode_set(mode='OBJECT')
    for o, d in ((sub, me), (plain, me2)):
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(d)
    check("Pick Subdiv picks subdivision objects only; Subdiv Edge Loop: Edit Mode with edge picking; Subdiv Loop "
          "From Edge: one inner edge of a 4 x 4 grid grows into its loop of 4 edges",
          modes == (True, False) and r1 == {'FINISHED'} and edit and r2 == {'FINISHED'} and n == 4,
          f"modes {modes}, {r1} edit {edit}, {r2} loop {n} edges")


def t_eval_curves():
    """Draft Angle > Create Curves (Alias: Zero Degree on, Tolerance 0.001 mm, Subdivision Depth 6) and Iso Angle
    curves (Alias' Angle 90): a 240 degree cylinder (radius 40 mm, axis X, top at +Z) with pull / vector +Z: the zero
    lines are its two sides (y = +-40, z = 0), the 1 / -1 degree lines 1 degree beside them (on the side the normals
    say); the
    curves' (u, v) points lie on the contour."""
    ic = sys.modules[M + ".isocurves"]
    se = sys.modules[M + ".surfedit"]
    R = 40 * k
    a = math.radians(120)
    arc = sc.arc_three_points((0.0, -R * math.sin(a), R * math.cos(a)), (0.0, 0.0, R),
                              (0.0, R * math.sin(a), R * math.cos(a)), 6, 4)
    S = sc.surface_extrude(arc, (100 * k, 0.0, 0.0))
    ob = root.create_cage("SMOKE_draftcyl", S, [ctx.collection])
    root.rebuild_display(ob)
    sce = ctx.scene
    old = (tuple(sce.surfcore_draft_vector), sce.surfcore_draft_pos_on, sce.surfcore_draft_neg_on,
           sce.surfcore_draft_pos_angle, sce.surfcore_draft_neg_angle, tuple(sce.surfcore_isoang_vector))
    sce.surfcore_draft_vector = (0.0, 0.0, 1.0)
    sce.surfcore_draft_pos_on = sce.surfcore_draft_neg_on = True
    sce.surfcore_draft_pos_angle, sce.surfcore_draft_neg_angle = 1.0, -1.0
    pick([ob])
    r = bpy.ops.surfcore.draft_curves()
    made = [o for o in bpy.data.objects if o.get("sc_eval_curve", "").startswith("draft")]
    labels = sorted(o["sc_eval_curve"] for o in made)
    Sw = se.sworld(ob)
    top_n = float(np.array(sc.surface_eval(Sw, [(0.5, 0.5)])[1])[0][2])   # (the arc's top is at mid-parameter)
    zero_err, on_err, ang = 0.0, 0.0, {}
    for c in made:
        uv = json.loads(c["sc_cos"])["uv"]
        P, N = sc.surface_eval(Sw, [tuple(q) for q in uv])
        P, N = np.array(P), np.array(N)
        N /= np.linalg.norm(N, axis=1)[:, None]
        want = math.sin(math.radians(float(c["sc_eval_curve"].split()[1])))
        on_err = max(on_err, float(np.abs(N[:, 2] - want).max()))
        theta = np.degrees(np.arctan2(np.abs(P[:, 1]), P[:, 2]))
        ang.setdefault(c["sc_eval_curve"], []).append(float(theta.mean()))
        if c["sc_eval_curve"] == "draft 0":
            zero_err = max(zero_err, float(np.abs(P[:, 2]).max()) / k, float(np.abs(np.abs(P[:, 1]) - R).max()) / k)
    pick([ob])
    sce.surfcore_isoang_vector = (0.0, 0.0, 1.0)
    r2 = bpy.ops.surfcore.isoangle_curves(angle=90.0)
    iso = [o for o in bpy.data.objects if o.get("sc_eval_curve", "").startswith("iso angle")]
    (sce.surfcore_draft_vector, sce.surfcore_draft_pos_on, sce.surfcore_draft_neg_on, sce.surfcore_draft_pos_angle,
     sce.surfcore_draft_neg_angle, sce.surfcore_isoang_vector) = old
    for o in made + iso + [ob]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    up = 1.0 if top_n > 0 else -1.0                 # normals outwards: +1 degree at 89; inwards: at 91
    ok_ang = all(abs(np.mean(ang.get(lb, [0])) - want) < 0.05 for lb, want in
                 (("draft 0", 90.0), ("draft 1", 90.0 - up), ("draft -1", 90.0 + up)))
    check("Draft Angle Create Curves: the zero lines on the cylinder's sides (y = +-40, z = 0), the 1 / -1 degree "
          "lines 1 degree above / below the sides (as the normals face), two of each; the points on the contour; Iso "
          "Angle 90: the two sides",
          r == {'FINISHED'} and labels == ["draft -1"] * 2 + ["draft 0"] * 2 + ["draft 1"] * 2 and zero_err < 0.01
          and on_err < 1e-9 and ok_ang and r2 == {'FINISHED'} and len(iso) == 2,
          f"{r} {labels}, zero line off {zero_err:.4f} mm, on contour {on_err:.1e}, angles "
          f"{ {k_: round(float(np.mean(v)), 3) for k_, v in ang.items()} }, iso {r2} {len(iso)}")
    # a closed ring: Iso Angle 45 on a dome (radius 50 mm, revolved about Z, its pole a degenerate edge): one curve
    # at r = 50 sin 45, closed in space; nothing along the pole
    a = math.radians(80)
    R = 50 * k
    arc = sc.arc_three_points((R * math.sin(a), 0.0, R * math.cos(a)), (R * math.sin(a / 2), 0.0, R * math.cos(a / 2)),
                              (0.0, 0.0, R), 6, 4)
    dome = root.create_cage("SMOKE_dome", sc.surface_revolve(arc, (0, 0, 0), (0, 0, 1), 360.0, 5, 8), [ctx.collection])
    root.rebuild_display(dome)
    pick([dome])
    old_v = tuple(ctx.scene.surfcore_isoang_vector)
    ctx.scene.surfcore_isoang_vector = (0.0, 0.0, 1.0)
    r3 = bpy.ops.surfcore.isoangle_curves(angle=45.0)
    ctx.scene.surfcore_isoang_vector = old_v
    ring = [o for o in bpy.data.objects if o.get("sc_eval_curve", "").startswith("iso angle")]
    rr, gap = [], 1e9
    if len(ring) == 1:
        uv = json.loads(ring[0]["sc_cos"])["uv"]
        P = np.array(sc.surface_eval(root.surface_tuple(dome, world=True), [tuple(q) for q in uv])[0])
        rr = np.linalg.norm(P[:, :2], axis=1) / k
        gap = float(np.linalg.norm(P[0] - P[-1])) / k
    ok = r3 == {'FINISHED'} and len(ring) == 1 and len(rr) and abs(rr.min() - 50 * math.sin(math.radians(45))) < 1e-3 \
        and abs(rr.max() - 50 * math.sin(math.radians(45))) < 1e-3 and gap < 1e-6
    for o in ring + [dome]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    check("Iso Angle curves on a dome (45 deg): one closed ring at r = 50 sin 45 mm, none along the pole",
          ok, f"{r3} {len(ring)} curve(s), r {rr.min() if len(rr) else '-'} .. {rr.max() if len(rr) else '-'}, "
              f"ends {gap:.1e} mm apart")


def t_curve_curvature():
    """Curve Curvature locator (Alias: Locators), as measured in Alias 2027.1 (alias_check/CURVE_CURVATURE_2027.md):
    21 samples even in parameter; Auto Scale: the longest tooth of a lone curve a quarter of its CV box (R 50 arc
    12.5 mm, wave 24.84 mm at t 0.15, 2-span curve 30.0 mm at t 0.5, CV box 220 mm: 49.88 mm at t 0.15); curves
    picked together share the smallest scale, a line counting 100 mm^2 (R 50 arc next to a line: 2.0 mm); Radius
    16.0 mm and Unit Normal 15.625 mm on a lone R 25 arc; the locator follows the curve (R 50 -> 100); the radius
    limit marks every sample outside; min R / max R labels; one inflection point on the wave."""
    w = 0.7071067811865476
    fmt = sys.modules[M + ".diagnose"]._fmt_r

    def arc(name, R, x0=0.0):        # degree 5 (Surfcore keeps curves non-rational; Alias' arc is exact)
        return ce.new_curve(ctx, "SMOKE_" + name, sc.arc_three_points(((x0 + R) * k, 0, 0), ((x0 + R * w) * k, R * w * k, 0),
                                                                      (x0 * k, R * k, 0), 5, 2))

    def run(obs, **kw):
        pick(obs)
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.curve_curvature('EXEC_DEFAULT', **kw)
        return r, {json.loads(o["sc_locator"])["live"]["inputs"][0]: json.loads(o["sc_locator"])
                   for o in bpy.data.objects if o.name not in seen and "sc_locator" in o}

    a50 = arc("cc_a50", 50)
    a25 = arc("cc_a25", 25, 200)
    line = mk("cc_line", [(0, -20, 0), (10, -20, 0)], 1)
    wave = mk("cc_wave", [(80, 0, 0), (110, 40, 0), (150, -20, 0), (180, 20, 0)], 3)
    two = mk("cc_two", [(0, -40, 0), (30, -10, 0), (60, -70, 0), (90, -20, 0), (120, -45, 0)], 3)
    cvb = mk("cc_cvb", [(60, 300, 0), (0, 340, 0), (220, 340, 0), (160, 300, 0)], 3)
    r, d = run([a50])
    t_a50 = d[a50.name]["value"]["teeth"] if a50.name in d else []
    _, d = run([wave])
    t_wave = d[wave.name]["value"]["teeth"] if wave.name in d else []
    _, d = run([two])
    t_two = d[two.name]["value"]["teeth"] if two.name in d else []
    _, d = run([cvb])
    t_cvb = d[cvb.name]["value"]["teeth"] if cvb.name in d else []
    _, d = run([a50, line])
    t_pair = d[a50.name]["value"]["teeth"] if a50.name in d else []
    _, d = run([a25], plot="RADIUS")
    t_rad = d[a25.name]["value"]["teeth"] if a25.name in d else []
    _, d = run([a25], plot="NORMAL")
    t_nrm = d[a25.name]["value"]["teeth"] if a25.name in d else []
    _, d = run([wave], show_min_radius=True, show_max_radius=True, inflection=True)
    dw = d.get(wave.name, {})
    tags = [t[1] for t in dw.get("tags", [])]
    _, d = run([a50], show_min_radius=True, show_max_radius=True)
    tags50 = [t[1] for t in d.get(a50.name, {}).get("tags", [])]
    alias = (len(t_a50) == 21 and all(abs(x - 12.5) < 0.02 for x in t_a50) and len(t_wave) == 21
             and abs(t_wave[3] - 24.84) < 0.1 and abs(t_two[10] - 30.0) < 0.05 and abs(t_cvb[3] - 49.88) < 0.15
             and t_pair and all(abs(x - 2.0) < 0.005 for x in t_pair) and t_rad and abs(t_rad[0] - 16.0) < 0.02
             and t_nrm and abs(t_nrm[0] - 15.625) < 0.02 and dw.get("value", {}).get("inflections") == 1
             and any(t.startswith("min R = 28.3") for t in tags)
             and "max R = infinite" in tags and len(dw.get("dots", [])) == 1 and "Start" in tags50 and "End" in tags50
             and [abs(float(t.split("= ")[1]) - 50) < 0.05 for t in tags50 if " R = " in t] == [True, True]
             and fmt(25.0) == "25.0" and fmt(8.49941) == "8.499")
    # live: the arc scaled 2x about the origin (its first CV is the object's origin, so move it too)
    pick([a50])
    seen = {o.name for o in bpy.data.objects}
    bpy.ops.surfcore.curve_curvature('EXEC_DEFAULT')
    loc = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o][0]
    r0 = json.loads(loc["sc_locator"])["value"]["min_radius"]
    a50.scale = (2.0, 2.0, 2.0)
    a50.location = a50.location * 2.0
    ctx.view_layer.update()
    sys.modules[M + ".measure"].update_locators(ctx, [a50.name])
    r1 = json.loads(loc["sc_locator"])["value"]["min_radius"]
    # radius limit 120 .. 200 mm on the R 100 arc: every sample outside, drawn magenta
    _, d = run([a50], threshold=True, min_radius=120.0 * k, max_radius=200.0 * k)
    dt = d.get(a50.name, {})
    n_out, n_all = dt.get("value", {}).get("outside", -1), dt.get("value", {}).get("samples", 0)
    _, d = run([line])
    dl = d.get(line.name)
    ok = (r == {'FINISHED'} and alias and abs(r0 - 50) < 0.05 and abs(r1 - 100) < 0.1 and dl is not None
          and dl["value"]["min_radius"] is None and n_out == n_all == 21 and not dt.get("segs"))
    for o in [o for o in bpy.data.objects if "sc_locator" in o and json.loads(o["sc_locator"]).get("kind") == "CURVATURE"]:
        bpy.data.objects.remove(o)
    check("Curve Curvature as Alias: 21 samples, Auto Scale (R 50 arc 12.5 mm teeth, wave 24.84, 2-span 30.0, CV box "
          "49.88, with a line 2.0), Radius 16.0 / Unit Normal 15.625 on R 25, min/max R labels, inflection, follows "
          "R 50 -> 100, radius limit marks all", ok,
          f"{r} a50 {t_a50[:1]} wave {t_wave[3:4]} two {t_two[10:11]} cvb {t_cvb[3:4]} pair {t_pair[:1]} rad "
          f"{t_rad[:1]} nrm {t_nrm[:1]} tags {tags} {tags50} R {r0} -> {r1} limit {n_out}/{n_all} line {dl and dl['value']['min_radius']}")


def t_visual_clip():
    """Visual Clip as Alias 2027.1 (compared 2026-12-13 in the Dynamic Section Control, a plate z = x cut at z = 50):
    the side the plane's normal points to stays (Flip: the other side; Clip Offset 20: only the slab 50 < z < 70, with
    Flip 30 < z < 50); Surfcore's own axis plane has its normal along +axis; the section of a surface at the cut, the
    3D views clipped while on and put back when off; the Dynamic Section Control's Visual Clip uses the section plane
    (only while the tool runs, unless Persistent Visual Clip)."""
    vc = sys.modules[M + ".visualclip"]
    sc_ = ctx.scene
    pl = vc.clip_plane("X", 30 * k, False)
    pf = vc.clip_plane("X", 30 * k, True)
    po = vc.clip_plane("X", 30 * k, False, 10 * k)
    pof = vc.clip_plane("X", 30 * k, True, 10 * k)
    rule = (vc.keeps(pl, (40 * k, 0, 0)) and not vc.keeps(pl, (20 * k, 0, 0)) and vc.keeps(pf, (20 * k, 0, 0))
            and not vc.keeps(pf, (40 * k, 0, 0)) and vc.keeps(po, (35 * k, 0, 0)) and not vc.keeps(po, (45 * k, 0, 0))
            and not vc.keeps(po, (25 * k, 0, 0)) and vc.keeps(pof, (25 * k, 0, 0)) and not vc.keeps(pof, (15 * k, 0, 0))
            and not vc.keeps(pof, (35 * k, 0, 0)))
    # the Dynamic Section Control's group: the section plane z = 50 (Rotate 0: normal +Z), Alias' slab 50 .. 70
    ds = sc_.surfcore_dynsec
    keep_ds = (ds.vclip, ds.vclip_flip, ds.vclip_use_offset, ds.vclip_offset, ds.vclip_persistent, ds.tz,
               tuple(ds.rotate))
    dsec = sys.modules[M + ".dynsection"]
    try:
        ds.rotate = (0.0, 0.0, 0.0)
        ds.tz = 50 * k
        ds.vclip_use_offset, ds.vclip_offset, ds.vclip_flip, ds.vclip_persistent = True, 20 * k, False, False
        ds.vclip = True
        idle = vc.current_planes(sc_) if dsec.STATE["op"] is None else "tool running"
        ds.vclip_persistent = True
        slab = vc.current_planes(sc_)
        ds.vclip_flip = True
        slab_f = vc.current_planes(sc_)
        ds_rule = (idle is None and slab is not None and vc.keeps(slab, (0, 0, 60 * k))
                   and not vc.keeps(slab, (0, 0, 40 * k)) and not vc.keeps(slab, (0, 0, 75 * k))
                   and vc.keeps(slab_f, (0, 0, 40 * k)) and not vc.keeps(slab_f, (0, 0, 60 * k))
                   and not vc.keeps(slab_f, (0, 0, 25 * k)))
    finally:
        ds.vclip = False
        (_v, ds.vclip_flip, ds.vclip_use_offset, ds.vclip_offset, ds.vclip_persistent, ds.tz, ds.rotate) = keep_ds
        ds.vclip = keep_ds[0]
    rule = rule and ds_rule
    pts = [(x * k, y * k, 0.0) for x in (0, 100) for y in (0, 100)]
    S = (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None)
    ob = root.create_cage("SMOKE_vclip", S, [ctx.collection])
    root.rebuild_display(ob)
    old = {p: getattr(sc_, p) for p in ("surfcore_vclip_axis", "surfcore_vclip_position", "surfcore_vclip_flip",
                                        "surfcore_vclip_use_offset")}
    try:
        sc_.surfcore_vclip_axis = "X"
        sc_.surfcore_vclip_position = 30 * k
        sc_.surfcore_vclip_flip = False
        sc_.surfcore_vclip_use_offset = False
        lines = vc.section_lines(sc_, obs=[ob])
        P = np.array([p for l in lines for p in l]) / k if lines else np.zeros((0, 3))
        sect = len(P) and np.allclose(P[:, 0], 30, atol=1e-4) and abs(P[:, 1].min()) < 1e-3 \
            and abs(P[:, 1].max() - 100) < 1e-3
        r_on = bpy.ops.surfcore.visual_clip(action="ON")
        views = list(vc._views())
        on_ok = all(rv.use_clip_planes and np.allclose(rv.clip_planes[0], vc.clip_plane("X", 30 * k)[0])
                    for _a, rv in views)
        r_off = bpy.ops.surfcore.visual_clip(action="OFF")
        off_ok = all(not (rv.use_clip_planes and vc.ours(rv)) for _a, rv in views)
    finally:
        sc_.surfcore_vclip = False
        for p, v in old.items():
            setattr(sc_, p, v)
        for ch in list(ob.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(ob)
    check("Visual Clip as Alias: keeps x > 30 (Flip x < 30, Clip Offset 10: 30 < x < 40, flipped 20 < x < 30); "
          "Dynamic Section's group: the slab z 50 .. 70 (flipped 30 .. 50), only with the tool or Persistent; the plane "
          "z = 0 cut along x = 30 from y = 0 to 100; every 3D view clipped while on, not when off",
          rule and sect and r_on == {'FINISHED'} and r_off == {'FINISHED'} and on_ok and off_ok,
          f"rule {rule}, section {len(P)} pts, {len(views)} view(s) on {on_ok} off {off_ok}")


def t_patch_precision():
    """Isoparms (Alias' surface display) and Patch Precision: a 2 x 3 span surface shows 3 + 4 span lines, with
    Patch Precision 2 also the mid-span lines (5 + 7); trimmed, only the parts inside are drawn."""
    ip = sys.modules[M + ".isoparms"]
    ku = [0.0] * 4 + [0.5] + [1.0] * 4
    kv = [0.0] * 4 + [1 / 3, 2 / 3] + [1.0] * 4
    pts = [(i * 20 * k, j * 20 * k, 0.0) for i in range(5) for j in range(6)]
    ob = root.create_cage("SMOKE_isoparms", (3, 3, ku, kv, 5, 6, pts, None), [ctx.collection])
    root.rebuild_display(ob)
    old = ctx.scene.surfcore_isoparms
    try:
        S = root.surface_tuple(ob, world=True)
        n1 = len(ip.iso_uv_lines(S, None, 1))
        new_prec = ip.precision_of(ob)
        pick([ob])
        r = bpy.ops.surfcore.patch_precision(precision=2)
        n2 = len(ip.iso_uv_lines(S, None, ip.precision_of(ob)))
        on = ctx.scene.surfcore_isoparms
        box = [[[0.1, 0.1], [0.6, 0.1], [0.6, 0.6], [0.1, 0.6]]]
        tl = ip.iso_uv_lines(S, box, 1)
        inside = all(0.1 - 1e-9 <= u <= 0.6 + 1e-9 and 0.1 - 1e-9 <= v <= 0.6 + 1e-9 for ln in tl for u, v in ln)
        segs = len(ip.world_lines(ob)) // 2
    finally:
        ctx.scene.surfcore_isoparms = old
        for ch in list(ob.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(ob)
    check("Patch Precision of a new surface is 2 as Alias 2027.1", new_prec == 2, new_prec)
    check("Isoparms / Patch Precision: 3 + 4 span lines, precision 2: 5 + 7, Show Isoparms on; trimmed "
          "(0.1 .. 0.6) only the inside parts of the u = 0.5 and v = 1/3 lines",
          n1 == 7 and r == {'FINISHED'} and n2 == 12 and on and len(tl) == 2 and inside and segs > 0,
          f"{n1} / {r} {n2} on {on} / trimmed {len(tl)} inside {inside}, {segs} world segments")


def t_groups():
    """Group / Ungroup / Delete Null Nodes (Alias: Edit, Delete): two curves grouped (Pick Object then picks both),
    ungrouped in place; a nested empty group removed."""
    gm = sys.modules[M + ".groups"]
    pk = sys.modules[M + ".picking"]
    a = mk("grp_a", [(0, 0, 0), (50, 0, 0)], 1)
    b = mk("grp_b", [(0, 20, 0), (50, 20, 0)], 1)
    b.location.x += 5 * k
    ctx.view_layer.update()
    wa, wb = a.matrix_world.copy(), b.matrix_world.copy()
    pick([a, b])
    r1 = bpy.ops.surfcore.group()
    g = pk.top_group(a)
    grouped = g is not None and pk.top_group(b) is g and g.get("sc_group") and len(g.children) == 2
    members = {o.name for o in pk.group_members(g)} if g else set()
    gname = g.name if g else ""
    sel1 = [a.select_get(), b.select_get()]
    pick([a])
    r2 = bpy.ops.surfcore.ungroup()
    ctx.view_layer.update()
    sel2 = [a.select_get(), b.select_get()]
    apart = a.parent is None and b.parent is None and bpy.data.objects.get(gname) is None
    still = np.allclose(np.array(a.matrix_world), np.array(wa)) and np.allclose(np.array(b.matrix_world), np.array(wb))
    # Alias 2027.1 (alias_check/GROUP_2027.md): names node, node#2 ...; after Group of several objects and after
    # Ungroup nothing is picked; a group made from one object stays picked
    pick([a])
    r4 = bpy.ops.surfcore.group()
    g1 = a.parent
    s4 = a.select_get()
    pick([b])
    r5 = bpy.ops.surfcore.group()
    g2 = b.parent
    names = [g1.name if g1 else None, g2.name if g2 else None]
    alias_names = (None not in names and "." not in names[0] + names[1]
                   and names[1] == (names[0] if "#" not in names[0] else names[0].split("#")[0]) + "#"
                   + str(int(names[0].split("#")[1]) + 1 if "#" in names[0] else 2))
    gm.ungroup([x for x in (g1, g2) if x is not None])
    check("Group / Ungroup picks and names as Alias: nothing picked after grouping two or after Ungroup, a one-object "
          "group picked, names node / node#2", r4 == r5 == {'FINISHED'} and sel1 == [False, False]
          and sel2 == [False, False] and s4 and alias_names, f"{sel1} {sel2} {s4} {names}")
    imp = sys.modules[M + ".importing"]
    outer = imp.new_group(ctx, "SMOKE_null_outer")
    inner = imp.new_group(ctx, "SMOKE_null_inner", outer)
    n = gm.delete_null_nodes(ctx.scene, only={outer.name, inner.name})
    gone = bpy.data.objects.get("SMOKE_null_outer") is None and bpy.data.objects.get("SMOKE_null_inner") is None
    # Expand Instances: a collection with a surface, instanced 200 mm along x and turned 90 deg about Z
    src = bpy.data.collections.new("SMOKE_inst_src")
    ctx.scene.collection.children.link(src)
    pts = [(x * k, y * k, 0.0) for x in (0, 10) for y in (0, 10)]
    so = root.create_cage("SMOKE_inst_srf", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None), [src])
    root.rebuild_display(so)
    inst = bpy.data.objects.new("SMOKE_inst", None)
    inst.instance_type = 'COLLECTION'
    inst.instance_collection = src
    ctx.collection.objects.link(inst)
    inst.location = (200 * k, 0, 0)
    inst.rotation_euler = (0, 0, math.pi / 2)
    ctx.view_layer.update()
    pick([inst])
    seen = {o.name for o in bpy.data.objects}
    r3 = bpy.ops.surfcore.expand_instances()
    ctx.view_layer.update()
    copies = [o for o in bpy.data.objects if o.name not in seen]
    cage = [o for o in copies if "sc_surface" in o]
    box = None
    if len(cage) == 1:
        P = np.array(root.surface_tuple(cage[0], world=True)[6]) / k
        box = (P.min(axis=0).round(4).tolist(), P.max(axis=0).round(4).tolist())
    g = bpy.data.objects.get("SMOKE_inst")
    kept = (g is not None and g.instance_type == 'NONE' and bool(g.get("sc_group")) and len(cage) == 1
            and cage[0].parent is g)
    expanded = (r3 == {'FINISHED'} and kept and len(cage) == 1
                and any(o.get("sc_display") and o.parent is cage[0] for o in copies)
                and box == ([190.0, 0.0, 0.0], [200.0, 10.0, 0.0]))
    for o in copies + [so] + list(so.children) + ([g] if g is not None else []):
        if bpy.data.objects.get(o.name) is not None:
            bpy.data.objects.remove(o)
    bpy.data.collections.remove(src)
    check("Expand Instances: a collection instanced 200 mm along x, turned 90 deg: a real surface (with its display) "
          "at x 190 .. 200, y 0 .. 10; the instance stays as a plain group holding it (Alias 2027.1)", expanded,
          f"{r3} {len(copies)} copies, box {box}, group kept {kept}")
    check("Group / Ungroup / Delete Null Nodes: two curves in one group (picked together), ungrouped where they were, "
          "an empty group of an empty group removed",
          r1 == {'FINISHED'} and grouped and {a.name, b.name} <= members and r2 == {'FINISHED'} and apart and still
          and n == 2 and gone, f"{r1} grouped {grouped} / {r2} apart {apart} in place {still} / null nodes {n}")


def t_object_to_plane():
    """Object to Plane (Alias: Locators > Deviation): a line from z = 3 to z = 13 mm against the ground plane (min 3,
    max 13, mean 8), against a construction plane tilted about X it follows that plane; a plane surface at z = 5."""
    c = mk("otp_line", [(0, 0, 3), (100, 0, 13)], 1)
    pts = [(x * k, y * k, 5 * k) for x in (0, 100) for y in (0, 100)]
    s5 = root.create_cage("SMOKE_otp_plane", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None),
                          [ctx.collection])
    root.rebuild_display(s5)
    had = "sc_cplane" in ctx.scene
    saved = list(ctx.scene["sc_cplane"]) if had else None
    if had:
        del ctx.scene["sc_cplane"]
    res = {}
    try:
        for name, obs in (("line", [c]), ("surface", [s5])):
            pick(obs)
            seen = {o.name for o in bpy.data.objects}
            r = bpy.ops.surfcore.object_to_plane()
            new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
            res[name] = (r, json.loads(new[0]["sc_locator"])["value"] if new else None)
        # a construction plane through (0, 0, 3) along the line: x / z slope 0.1 -> every point on it
        cp = bpy.data.objects.new("SMOKE_otp_cplane", None)
        cp["sc_construction"] = "PLANE"
        ctx.collection.objects.link(cp)
        cp.location = (0, 0, 3 * k)
        cp.rotation_euler = (0.0, -math.atan(0.1), 0.0)
        ctx.view_layer.update()
        pick([c, cp])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.object_to_plane()
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
        res["tilted"] = (r, json.loads(new[0]["sc_locator"])["value"] if new else None)
        bpy.data.objects.remove(cp)
    finally:
        if had:
            ctx.scene["sc_cplane"] = saved
        for o in [o for o in bpy.data.objects if "sc_locator" in o and o.name.startswith("object_to_plane_SMOKE_")]:
            bpy.data.objects.remove(o)
        for ch in list(s5.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(s5)

    def near(v, mn, mx, mean):
        return v is not None and abs(v["min"] - mn) < 1e-3 and abs(v["max"] - mx) < 1e-3 and abs(v["mean"] - mean) < 2e-2
    ok = (near(res["line"][1], 3, 13, 8) and near(res["surface"][1], 5, 5, 5) and res["tilted"][1] is not None
          and res["tilted"][1]["max"] < 1e-3)
    check("Object to Plane: line z 3 .. 13 mm to the ground: min 3, max 13, mean 8; plane z = 5: 5; to a construction "
          "plane along the line: 0", ok, f"{res}")


def t_object_to_plane_alias():
    """Object to Plane as Alias 2027.1 (alias_check/OBJECT_TO_PLANE_2027.md): a cubic line from z = -5 to 15 mm
    crosses the ground plane: min 0 (exact), max 15, mean 6.6364 (Alias: 11 points evenly in the parameter, not the
    length mean 6.25); a bilinear surface rising from z = -5 to 15 along u: max 15, mean 6.6364 (11 x 11 points)."""
    c = mk("otp_cross", [(0, 0, -5), (100 / 3, 0, 5 / 3), (200 / 3, 0, 25 / 3), (100, 0, 15)], 3)
    pts = [(x * k, y * k, (-5 + 0.2 * x) * k) for x in (0, 100) for y in (0, 20)]
    s = root.create_cage("SMOKE_otp_tilt", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None),
                         [ctx.collection])
    root.rebuild_display(s)
    had = "sc_cplane" in ctx.scene
    saved = list(ctx.scene["sc_cplane"]) if had else None
    if had:
        del ctx.scene["sc_cplane"]
    res = {}
    try:
        for name, obs in (("line", [c]), ("surface", [s])):
            pick(obs)
            seen = {o.name for o in bpy.data.objects}
            r = bpy.ops.surfcore.object_to_plane()
            new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
            res[name] = json.loads(new[0]["sc_locator"])["value"] if new and r == {'FINISHED'} else None
        pick([c, s])                            # Pick Curves (Alias' Pick option): only the line is measured
        seen = {o.name for o in bpy.data.objects}
        bpy.ops.surfcore.object_to_plane(pick="CURVES")
        res["curves only"] = sorted(o.name for o in bpy.data.objects if o.name not in seen and "sc_locator" in o)
    finally:
        if had:
            ctx.scene["sc_cplane"] = saved
        for o in [o for o in bpy.data.objects if "sc_locator" in o and o.name.startswith("object_to_plane_SMOKE_")]:
            bpy.data.objects.remove(o)
        for o in (s, c):
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    ln, sf = res.get("line"), res.get("surface")
    ok = (ln is not None and abs(ln["min"]) < 1e-6 and abs(ln["max"] - 15) < 1e-6 and abs(ln["mean"] - 6.6364) < 1e-4
          and sf is not None and abs(sf["max"] - 15) < 1e-6 and abs(sf["mean"] - 6.6364) < 1e-4
          and len(res.get("curves only", [])) == 1 and "otp_cross" in res["curves only"][0])
    check("Object to Plane as Alias: a line z -5 .. 15 mm crossing the plane: min 0, max 15, mean 6.6364 (11 points); "
          "a surface rising -5 .. 15: max 15, mean 6.6364; Pick Curves measures only the line", ok, f"{res}")


def t_orient_normals():
    """Set Geometric / Visual Surface Orientation (Alias: Surface Edit): looking down on a plane whose normal points
    up, 'toward the camera' leaves it, 'away' turns it round (normal down, trim kept), 'toward' turns it back."""
    on = sys.modules[M + ".orient"]
    pts = [(x * k, y * k, 0.0) for x in (0, 100) for y in (0, 100)]
    ob = root.create_cage("SMOKE_orient", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None),
                          [ctx.collection])
    ob["sc_trim"] = json.dumps({"loops": [[[0.1, 0.1], [0.4, 0.1], [0.4, 0.4], [0.1, 0.4]]]})
    root.rebuild_display(ob)
    hit, down = (25 * k, 25 * k, 0.0), (0.0, 0.0, -1.0)
    try:
        up0 = on.faces_camera(ob, hit, down)
        t1 = on.orient_at(ob, hit, down, toward=True)
        t2 = on.orient_at(ob, hit, down, toward=False)
        up2 = on.faces_camera(ob, hit, down)
        loops = json.loads(ob["sc_trim"])["loops"][0]
        trim_ok = sorted(round(p[0], 6) for p in loops) == [0.6, 0.6, 0.9, 0.9]   # mirrored with U
        t3 = on.orient_at(ob, hit, down, toward=True)
        up3 = on.faces_camera(ob, hit, down)
    finally:
        for ch in list(ob.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(ob)
    check("Set Surface Orientation: normal up seen from above: toward leaves it, away turns it (trim kept), toward "
          "turns it back", up0 and not t1 and t2 and not up2 and trim_ok and t3 and up3,
          f"up {up0}, toward {t1}, away {t2} -> up {up2}, trim {trim_ok}, toward {t3} -> up {up3}")


def t_mass_minmax_alias():
    """Mass Properties and Min/Max Curvature as Alias 2027.1 (alias_check/MASS_PROPERTIES_2027.md,
    MINMAX_CURVATURE_2027.md) on its test surfaces: a bicubic Bezier dome (300 x 300 mm, the middle CVs 50 mm up),
    a base plane closing it and a biquadratic saddle (+0.002 / -0.01 1/mm at its centre)."""
    me = sys.modules[M + ".measure"]
    kv3, kv2 = [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 1, 1, 1]
    dome_pts = [((2000 + 100 * i) * k, 100 * j * k, (50 if i in (1, 2) and j in (1, 2) else 0) * k)
                for i in range(4) for j in range(4)]
    a = [1.0, -1.0, 1.0]
    sad_pts = [((2600 + 150 * i) * k, 150 * j * k, (22.5 * a[i] - 112.5 * a[j]) * k) for i in range(3) for j in range(3)]
    dome = root.create_cage("SMOKE_mp_dome", (3, 3, kv3, kv3, 4, 4, dome_pts, None), [ctx.collection])
    base = root.create_cage("SMOKE_mp_base", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                              [(2000 * k, 300 * k, 0), (2000 * k, 0, 0), (2300 * k, 300 * k, 0),
                                               (2300 * k, 0, 0)], None), [ctx.collection])
    sad = root.create_cage("SMOKE_mp_saddle", (2, 2, kv2, kv2, 3, 3, sad_pts, None), [ctx.collection])
    try:
        ctx.view_layer.update()
        r1 = me.mass_properties([dome])
        r2 = me.mass_properties([dome, base])
        base["sc_trim"] = json.dumps({"loops": [[[0, 0], [0.5, 0], [0.5, 1], [0, 1], [0, 0]]]})
        r3 = me.mass_properties([base])
        del base["sc_trim"]
        got = (r1["area"] / k ** 2, r1["volume"] / k ** 3, r1["centroid"][2] / k,
               r2["area"] / k ** 2, r2["volume"] / k ** 3, r2["centroid"][2] / k, r2["centroid"][0] / k,
               r3["area"] / k ** 2)
        want = (92212.7797, 375000.0, 14.5, 182212.7797, 1125000.0, 9.0, 2150.0, 45000.0)
        tol = (0.01, 0.5, 1e-3, 0.01, 0.5, 1e-3, 1e-3, 0.5)
        check("Mass Properties as Alias 2027.1: the dome's area 92212.78 mm^2 (Alias 92212.22, its tessellation), "
              "volume 375000 mm^3 and centroid z 14.5 (Alias 14.51: cones from the CV box centre); with the base "
              "182212.78, 1125000, centroid z 9.0 (Alias 9.0033); a half-trimmed base 45000",
              all(abs(g - w) <= t for g, w, t in zip(got, want, tol)), f"{[round(g, 4) for g in got]}")
        items = [(o.name, root.surface_tuple(o, world=True), None) for o in (dome, sad)]
        sc_ = (k, k * k, k, k)                      # 1 / scene units -> 1 / mm
        res = {}
        for ki in range(4):
            t = me.minmax_table(items, ki)
            res[ki] = {tag: (t[tag][0], round(t[tag][1], 6), round(t[tag][2], 6),
                             tuple(c * f for c, f in zip(t[tag][3], sc_))) for tag in ("min", "max")}
        ok = []
        m = res[0]["min"]
        ok.append(m[0] == sad.name and m[1:3] == (0.5, 0.5) and abs(m[3][0] + 0.004) < 1e-9
                  and abs(m[3][2] - 0.002) < 1e-9 and abs(m[3][3] + 0.01) < 1e-9)
        m = res[0]["max"]
        ok.append(m[0] == dome.name and abs(m[3][0]) < 1e-9 and m[1] in (0, 1) and m[2] in (0, 1))
        m = res[1]["min"]
        ok.append(m[0] == dome.name and abs(m[3][1] + 0.000025) < 1e-12 and m[1] in (0, 1) and m[2] in (0, 1))
        m = res[1]["max"]
        ok.append(m[0] == dome.name and m[1:3] == (0.5, 0.5) and abs(m[3][1] - 0.00000625) < 1e-12)
        m = res[2]["min"]                           # Alias: the dome at (0, 1), -0.005
        ok.append(m[0] == dome.name and abs(m[3][2] + 0.005) < 1e-9 and (m[1], m[2]) in ((0, 1), (1, 0)))
        m = res[2]["max"]                           # Alias: (0, 0), +0.005 (Principal Max -0.005 there)
        ok.append(m[0] == dome.name and abs(m[3][2] - 0.005) < 1e-9 and (m[1], m[2]) in ((0, 0), (1, 1))
                  and abs(m[3][3] + 0.005) < 1e-9)
        m = res[3]["min"]                           # Alias: the saddle's centre, -0.01
        ok.append(m[0] == sad.name and m[1:3] == (0.5, 0.5) and abs(m[3][3] + 0.01) < 1e-9)
        m = res[3]["max"]                           # Alias: the dome at (0, 1), +0.005
        ok.append(m[0] == dome.name and abs(m[3][3] - 0.005) < 1e-9 and (m[1], m[2]) in ((0, 1), (1, 0)))
        check("Min/Max Curvature as Alias 2027.1 (dome + saddle, every tab): Mean min -0.004 at the saddle's centre "
              "(Principal Min 0.002, Max -0.01: by size), max 0 at a dome corner; Gaussian -0.000025 at a corner, "
              "0.00000625 at the dome's centre; Princ. Min -0.005 / +0.005 at the corners (ties as Alias); Princ. "
              "Max -0.01 at the saddle, +0.005 at a corner", all(ok), f"{ok} {res}")
        for o in list(ctx.selected_objects):
            o.select_set(False)
        sad.select_set(True)
        ctx.view_layer.objects.active = sad
        root.remember_selection(ctx.view_layer)
        r = bpy.ops.surfcore.minmax_curvature('EXEC_DEFAULT', mode='ACTIVE', kind='PRINC_MAX')
        txt = bpy.data.texts["Surfcore Min/Max Curvature"].as_string()

        def _pmax_ok(t):                        # the first Principal Max row (Minimum Curvature): -0.01, radius -100
            rows_ = [ln.split() for ln in t.splitlines() if ln.strip().startswith("Principal Max")]
            try:                                # (float32 CVs in a mm scene print -99.999995)
                return abs(float(rows_[0][2]) + 0.01) < 1e-6 and abs(float(rows_[0][3]) + 100.0) < 1e-3
            except (IndexError, ValueError):
                return False
        locs = [o for o in ctx.scene.objects if o.get(me.MINMAX_TAG)]
        labels = sorted(json.loads(o[me.LOC_KEY])["label"] for o in locs)
        check("Min/Max Curvature operator: Mode Active on the saddle, Princ. Max: the table text (-0.010000, radius "
              "-100.000000) and one MIN / MAX locator pair",
              r == {'FINISHED'} and _pmax_ok(txt) and labels == ["MAX", "MIN"],
              f"{r} {labels} {txt[:300]}")
        for o in locs:
            bpy.data.objects.remove(o)
    finally:
        for o in (dome, base, sad):
            if bpy.data.objects.get(o.name) is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_construction_alias():
    """Construction Point / Vector / Plane as Alias 2027.1's tools (2026-12-14): the palette starts click tools; a
    point makes Point there; a vector from its origin and end (Z along it, its length the size); a plane View through
    the centre facing the view, 3 Pt through three points; Set Construction Plane takes it."""
    cs = sys.modules[M + ".construct"]
    pal = sys.modules[M + ".palette"]
    ev = sys.modules[M + ".evaluate"]
    sce = ctx.scene
    tools = {e[0]: e[2].get("tool") for e in pal.CONSTRUCTION if e[0] in ("Point", "Vector", "Plane")}
    keep_mode, keep_cp = sce.surfcore_plane_mode, sce.get(ev.CPLANE_KEY)
    seen = {o.name for o in bpy.data.objects}
    res = {}
    try:
        cs._set_pending(ctx, None)
        sce.surfcore_plane_mode = "VIEW"
        pt = cs.add_point(ctx, "POINT", (10 * k, 20 * k, 5 * k))
        res["point"] = (pt.name.split(".")[0], [round(x / k, 4) for x in pt.matrix_world.translation])
        p0 = cs.prompt(ctx, "surfcore.cons_vector_tool")
        first = cs.add_point(ctx, "VECTOR", (0, 0, 0))
        p1 = cs.prompt(ctx, "surfcore.cons_vector_tool")
        vec = cs.add_point(ctx, "VECTOR", (30 * k, 40 * k, 0))
        res["vector"] = (first is None, vec.name.split(".")[0], [round(x, 6) for x in vec.matrix_world.col[2][:3]],
                         round(vec.empty_display_size / k, 4), "origin" in p0 and "end" in p1)
        front = mathutils.Euler((math.pi / 2, 0.0, 0.0)).to_quaternion()      # Blender's Front view
        pl = cs.build(ctx, "PLANE", [(5 * k, 0, 7 * k)], front)
        res["plane view"] = (pl.name.split(".")[0], [round(x, 6) for x in pl.matrix_world.normalized().col[2][:3]],
                             [round(x / k, 4) for x in pl.matrix_world.translation])
        sce.surfcore_plane_mode = "THREE_POINT"
        a = cs.add_point(ctx, "PLANE", (0, 0, 0))
        b = cs.add_point(ctx, "PLANE", (10 * k, 0, 0))
        p3 = cs.add_point(ctx, "PLANE", (0, 0, 10 * k))
        M3 = p3.matrix_world.normalized()
        res["plane 3pt"] = (a is None and b is None, [round(x, 6) for x in M3.col[2][:3]],
                            [round(x, 6) for x in M3.col[0][:3]])
        pick([p3])
        ctx.view_layer.objects.active = p3
        r = bpy.ops.surfcore.set_cplane()
        res["set cplane"] = r == {'FINISHED'} and ev.CPLANE_KEY in sce
    finally:
        sce.surfcore_plane_mode = keep_mode
        if keep_cp is None:
            if ev.CPLANE_KEY in sce:
                del sce[ev.CPLANE_KEY]
        else:
            sce[ev.CPLANE_KEY] = keep_cp
        cs._set_pending(ctx, None)
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
    want = {"point": ("Point", [10.0, 20.0, 5.0]),
            "vector": (True, "Vector", [0.6, 0.8, 0.0], 50.0, True),
            "plane view": ("InfinitePlane", [0.0, -1.0, 0.0], [5.0, 0.0, 7.0]),
            "plane 3pt": (True, [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]),
            "set cplane": True}
    check("Construction Point / Vector / Plane as Alias 2027.1's click tools (palette: the tools; Point at the point; "
          "Vector from origin to end; Plane View facing the view, 3 Pt through three points; Set Construction Plane)",
          res == want and tools == {"Point": "surfcore.cons_point_tool", "Vector": "surfcore.cons_vector_tool",
                                    "Plane": "surfcore.cons_plane_tool"}, f"{res} {tools}")


def t_drag_keypoints_alias():
    """Drag Keypoints as Alias 2027.1 (2026-12-14, rationals off): Arc (three Point) (0,-400) (40,-370) (80,-400);
    the picked middle keypoint typed to (40,-360): a degree-6 arc, 1 span, knots 0 .. pi (the sweep in radians),
    the ends kept, middle CV y -348.6577 in Alias; then 'r 0 10 0' moves the same keypoint to (40,-350): knots
    0 .. 3.5842, middle CV y -334.187 in Alias (Surfcore's degree-6 circle fit is within 0.35 mm of Alias')."""
    cu = sys.modules[M + ".curves"]
    kp = sys.modules[M + ".keypoints"]
    sce = ctx.scene
    seen = {o.name for o in bpy.data.objects}
    keep_active = sce.get(kp.ACTIVE_KEY)
    res = {}
    try:
        ob = None
        for q in ((0, -400, 0), (40, -370, 0), (80, -400, 0)):
            ob = cu.add_point(ctx, "ARC3", (q[0] * k, q[1] * k, q[2] * k))
        sce[cu.BUILD_PROP] = ""
        r0 = bpy.ops.surfcore.keypoint_type('EXEC_DEFAULT', text="0 0 0")      # nothing picked yet: refused
        sce[kp.ACTIVE_KEY] = json.dumps([ob.name, 1])

        def state():
            d = cu.curve_def(ob)
            cv = np.array(ob["sc_cv"], float).reshape(-1, 3)
            mw = np.array(ob.matrix_world)
            w = (mw[:3, :3] @ cv.T).T + mw[:3, 3]
            kps = [round(v / k, 4) for v in ob[cu.INPUT_KEY]]
            return d["degree"], len(w), round(d["knots"][-1], 4), round(float(w[3][1]) / k, 4), kps

        r1 = bpy.ops.surfcore.keypoint_type('EXEC_DEFAULT', text=f"{40 * k} {-360 * k} 0")
        res["semicircle"] = (r1, state())
        r2 = bpy.ops.surfcore.keypoint_type('EXEC_DEFAULT', text=f"r 0 {10 * k} 0")
        res["205 deg"] = (r2, state())
        res["follows"] = kp.follows_keypoints(ctx, ob)
    finally:
        if keep_active is None:
            sce.pop(kp.ACTIVE_KEY, None)
        else:
            sce[kp.ACTIVE_KEY] = keep_active
        sce[cu.BUILD_PROP] = ""
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
    a, b = res.get("semicircle"), res.get("205 deg")
    ok = (r0 == {'CANCELLED'} and a and b and res.get("follows")
          and a[0] == {'FINISHED'} and a[1][:3] == (6, 7, 3.1416) and abs(a[1][3] + 348.6577) < 0.35
          and a[1][4] == [0.0, -400.0, 0.0, 40.0, -360.0, 0.0, 80.0, -400.0, 0.0]
          and b[0] == {'FINISHED'} and b[1][:3] == (6, 7, 3.5842) and abs(b[1][3] + 334.187) < 0.35
          and b[1][4] == [0.0, -400.0, 0.0, 40.0, -350.0, 0.0, 80.0, -400.0, 0.0])
    check("Drag Keypoints as Alias 2027.1 (a picked keypoint takes a typed position, absolute or r relative, again "
          "and again; the arc stays a degree-6 1-span arc through the keypoints, knots 0 .. sweep in radians)",
          ok, f"{r0} {res}")


def t_dynamic_measurement():
    """Dynamic Measurement as Alias 2027.1 (crosshair, then a ruler): the ruler between points 30 / 40 mm apart reads
    "50.00 mm"; the graduation is a power of ten mm at least 50 px apart (100 mm at 2.8 and 1.52 px/mm, as Alias);
    the middle button keeps the first point's screen height, the right button its x."""
    dm = sys.modules[M + ".dynmeasure"]
    from mathutils import Vector as V
    mm = 1.0 / k
    t = dm.ruler_label(V((0, 0, 0)), V((30 * k, 40 * k, 0)), mm)
    s = dm.label(V((0, 0, 0)), V((30 * k, 40 * k, 0)), mm)
    steps = (dm.step_mm(2.8), dm.step_mm(1.52), dm.step_mm(0.2), dm.step_mm(30.0))
    c = (dm.constrained((10, 20), (50, 70), 'LEFTMOUSE'), dm.constrained((10, 20), (50, 70), 'MIDDLEMOUSE'),
         dm.constrained((10, 20), (50, 70), 'RIGHTMOUSE'))
    check("Dynamic Measurement as Alias: ruler 30 / 40 mm reads 50.00 mm, graduation 100 mm at 2.8 / 1.52 px/mm, "
          "middle button horizontal, right vertical",
          t == "50.00 mm" and "dx 30.00" in s and steps == (100.0, 100.0, 1000.0, 10.0)
          and c == ((50, 70), (50, 20), (10, 70)) and hasattr(bpy.ops.surfcore, "dynamic_measurement"),
          f"{t} | {s} | {steps} | {c}")


def t_mesh_surface_deviation():
    """Mesh to Surface (Alias: Locators > Deviation): a mesh grid 2 mm above a plane with one vertex at 6 mm:
    min 2, max 6; moving the mesh 1 mm up re-measures (3 / 7)."""
    me = bpy.data.meshes.new("SMOKE_msd")
    V = [(x * 10 * k, y * 10 * k, 2 * k) for x in range(1, 10) for y in range(1, 10)]
    V[40] = (V[40][0], V[40][1], 6 * k)
    me.from_pydata(V, [], [])
    mo = bpy.data.objects.new("SMOKE_msd", me)
    ctx.collection.objects.link(mo)
    pts = [(x * k, y * k, 0.0) for x in (0, 100) for y in (0, 100)]
    pl = root.create_cage("SMOKE_msd_plane", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None),
                          [ctx.collection])
    root.rebuild_display(pl)
    pick([mo, pl])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.dev_mesh_surface()
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
    d1 = json.loads(new[0]["sc_locator"])["value"] if new else None
    mo.location.z += 1 * k
    ctx.view_layer.update()                          # the depsgraph handler measures again (a plain mesh moved)
    d2 = json.loads(new[0]["sc_locator"])["value"] if new else None
    for o in new + [mo, pl] + list(pl.children):
        bpy.data.objects.remove(o)
    ok = (r == {'FINISHED'} and d1 and abs(d1["min"] - 2) < 1e-6 and abs(d1["max"] - 6) < 1e-6
          and d2 and abs(d2["min"] - 3) < 1e-6 and abs(d2["max"] - 7) < 1e-6)
    check("Mesh to Surface: mesh 2 mm above a plane, one vertex at 6: min 2, max 6; moved up 1 mm: 3 / 7", ok,
          f"{r} {d1} / {d2}")


def t_rigs():
    """Twist Rig / Bend Rig (Alias: Object Edit): a strip along X (0 .. 100, y -10 .. 10) twisted 0 .. 90 deg about X:
    its far edge stands up (y 0, z -10 .. 10), the near edge stays; a centre line bent onto a quarter circle R 100 mm
    (Fit Length) lies on the circle."""
    pts = [(x * k, y * k, 0.0) for x in (0, 25, 50, 75, 100) for y in (-10, 10)]
    S = (3, 1, [0.0] * 4 + [0.5] + [1.0] * 4, [0.0, 0.0, 1.0, 1.0], 5, 2, pts, None)
    ob = root.create_cage("SMOKE_twist", S, [ctx.collection])
    root.rebuild_display(ob)
    pick([ob])
    r1 = bpy.ops.surfcore.twist_rig(axis="X", start_angle=0.0, end_angle=math.radians(90))
    P = np.array(root.surface_tuple(ob, world=True)[6]) / k
    near, far = P[:2], P[-2:]
    twist_ok = (r1 == {'FINISHED'} and np.allclose(near, [(0, -10, 0), (0, 10, 0)], atol=1e-6)
                and np.allclose(far, [(100, 0, -10), (100, 0, 10)], atol=1e-6))
    for ch in list(ob.children):
        bpy.data.objects.remove(ch)
    bpy.data.objects.remove(ob)
    line = mk("bend_line", [(0, 0, 0), (25, 0, 0), (50, 0, 0), (75, 0, 0), (100, 0, 0)], 1)
    R = 100.0
    arc = ce.new_curve(ctx, "SMOKE_bend_arc", sc.arc_three_points((0, 0, 0), (R * k * math.sin(math.pi / 4),
                                                                              R * k * (1 - math.cos(math.pi / 4)), 0),
                                                                  (R * k, R * k, 0), 5, 2))
    pick([line, arc])
    r2 = bpy.ops.surfcore.bend_rig(axis="X", fit_length=True)
    Q = np.array(sys.modules[M + ".curves"].curve_tuple(line, True)[2]) / k
    rad = np.linalg.norm(Q[:, :2] - np.array([0.0, R]), axis=1)
    bend_ok = r2 == {'FINISHED'} and np.allclose(rad, R, atol=0.05) and np.allclose(Q[-1, :2], [R, R], atol=0.05)
    check("Twist Rig 0 .. 90 deg about X: near edge kept, far edge upright; Bend Rig: a line onto a quarter circle "
          "R 100 mm, its CVs on the circle, its end at the circle's end",
          twist_ok and bend_ok, f"twist {r1} far {far.round(4).tolist()} / bend {r2} radii {rad.round(4).tolist()}")


def t_personal_marking_menus():
    """Personal marking menus (user request 2026-12-06): set, rename, add to the list, move, clear; saved at once
    and read back from the file; export, reset to the Alias layout, import. Written to a temporary file, never to the
    user's own."""
    import tempfile
    me_ = sys.modules[M + ".mmedit"]
    mm_ = sys.modules[M + ".mmenus"]
    tmp = tempfile.mkdtemp()
    me_._path_override[0] = os.path.join(tmp, "marking_menus.json")
    try:
        me_._changed()
        orig = [x and x["label"] for x in mm_.current_layout()["left"][0]]
        cmds = me_.commands()
        names = [c[1] for c in cmds]
        missing = [c[0] for c in cmds if not me_._op_exists(c[2])]
        it, ib = names.index("Twist Rig"), names.index("Bend Rig")
        me_.assign("left", 0, me_.entry_for(it))
        saved = os.path.isfile(me_._path_override[0])
        a = mm_.current_layout()["left"][0][0]["label"]
        me_.rename("left", 0, "Twist!")
        n_extra = len(mm_.current_layout()["left"][1])
        me_.assign("left", 8 + n_extra, me_.entry_for(ib))
        me_.move("left", 0, 1)
        me_._changed()                               # read back from the file
        lay = mm_.current_layout()["left"]
        moved = lay[0][1] and lay[0][1]["label"] == "Twist!" and lay[0][1]["op"] == "surfcore.twist_rig"
        listed = lay[1] and lay[1][-1]["label"] == "Bend Rig"
        me_.clear("left", 1)
        cleared = mm_.current_layout()["left"][0][1] is None
        exp = os.path.join(tmp, "export.json")
        me_.save(me_.editable(), exp)
        me_.reset()
        back = [x and x["label"] for x in mm_.current_layout()["left"][0]] == orig and mm_._layout["source"] != "personal"
        me_.import_file(exp)
        imported = mm_._layout["menus"] is None and mm_.current_layout()["left"][1][-1]["label"] == "Bend Rig"
        me_.reset()
    finally:
        me_._path_override[0] = None
        me_._changed()
    check("Personal marking menus: a slot set (saved to the file at once), renamed, moved, a list entry added, "
          "cleared, read back; export, reset to the Alias layout, import; every listed command exists",
          saved and a == "Twist Rig" and moved and listed and cleared and back and imported and not missing,
          f"{len(cmds)} commands, missing {missing[:5]}, saved {saved}, moved {moved}, listed {listed}, "
          f"cleared {cleared}, back {back}, imported {imported}")


def t_extend_free():
    """Extend Free (user request 2026-12-06: drag a curve's end or a surface's edge longer or shorter, the change
    shown): +20 / -30 mm at either end of a line and of a quarter arc R 50, and across each edge of a 100 x 100 mm
    surface whose parameters do not run 0 .. 1, change the length by exactly that; cutting everything away is refused."""
    ef = sys.modules[M + ".extendfree"]
    line = sc.curve_from_cvs([(0, 0, 0), (50 * k, 0, 0), (100 * k, 0, 0)], 2, "uniform")
    r = 50 * k
    arc = sc.arc_three_points((r, 0, 0), (r * math.sqrt(0.5), r * math.sqrt(0.5), 0), (0, r, 0), 5, 2)
    got = []
    for c in (line, arc):
        L = ef.curve_length(c)
        for at_end in (True, False):
            for d in (20, -30):
                got.append((ef.curve_length(ef.curve_change(c, at_end, d * k)) - L) / k - d)
    pts = [(x * k, y * k, 0.0) for x in (0, 50, 100) for y in (0, 100)]
    S = (2, 1, [0, 0, 0, 7, 7, 7], [2, 2, 5, 5], 3, 2, pts, None)
    for edge in ("U0", "U1", "V0", "V1"):
        L = ef.surface_across_length(S, edge)
        for d in (20, -30):
            got.append((ef.surface_across_length(ef.surface_change(S, edge, d * k), edge) - L) / k - d)
    try:
        ef.curve_change(line, True, -100 * k)
        refused = False
    except ValueError:
        refused = True
    check("Extend Free: +20 / -30 mm at both ends of a line and an arc, across all four edges of a surface: the "
          "length changes by exactly that; cutting the whole curve away is refused",
          max(abs(g) for g in got) < 1e-3 and refused and hasattr(bpy.ops.surfcore, "extend_free"),
          f"worst {max(abs(g) for g in got):.2e} mm, refused {refused}")


def t_extend_free_view():
    """Extend Free in a Top view: a press next to a curve's end finds that end, next to a surface's edge that edge;
    a drag of 50 px along the end tangent reads the view's length of 50 px (positive), back the same negative."""
    from mathutils import Quaternion, Vector
    from bpy_extras.view3d_utils import location_3d_to_region_2d as l2r
    ef = sys.modules[M + ".extendfree"]
    area, region = _view3d()
    if area is None:
        check("Extend Free picking (no 3D view open)", False)
        return
    r3d = area.spaces.active.region_3d
    keep = (r3d.view_perspective, r3d.view_rotation.copy(), r3d.view_location.copy(), r3d.view_distance)
    X = 20000.0                                      # far from the user's own objects
    crv = mk("extfree_line", [(X, 0, 0), (X + 50, 0, 0), (X + 100, 0, 0)], 2)
    P = [(X + x, y, 0.0) for x in (0, 100) for y in (40, 140)]
    srf = root.create_cage("SMOKE_extfree_srf", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                                  [tuple(c * k for c in p) for p in P], None), [ctx.collection])
    root.rebuild_display(srf)
    try:
        r3d.view_perspective = 'ORTHO'
        r3d.view_rotation = Quaternion((1, 0, 0, 0))
        r3d.view_location = Vector(((X + 50) * k, 70 * k, 0))
        r3d.view_distance = 400 * k
        r3d.update()
        ctx.view_layer.update()
        with ctx.temp_override(area=area, region=region):
            c = bpy.context
            end = l2r(region, r3d, Vector(((X + 100) * k, 0, 0)))
            edge = l2r(region, r3d, Vector(((X + 50) * k, 140 * k, 0)))
            t1 = ef.find_target(c, (end.x + 4, end.y + 3))
            t2 = ef.find_target(c, (edge.x + 2, edge.y + 5))
            t3 = ef.find_target(c, (end.x + 200, end.y + 200))
            px = (l2r(region, r3d, Vector(((X + 1) * k, 0, 0))) - l2r(region, r3d, Vector((X * k, 0, 0)))).x
            p3, d3 = np.array([(X + 100) * k, 0, 0]), np.array([1.0, 0, 0])
            out = ef.drag_length((end.x, end.y), (end.x + 50, end.y + 7), p3, d3, c) / k
            back = ef.drag_length((end.x, end.y), (end.x - 50, end.y), p3, d3, c) / k
    finally:
        r3d.view_perspective, r3d.view_rotation, r3d.view_location, r3d.view_distance = keep
        for ch in list(srf.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(srf)
    ok = (t1 and t1[0] == "CURVE" and t1[1] == crv and t1[2] is True and t2 and t2[0] == "SURFACE"
          and t2[1] == srf and t2[2] == "V1" and t3 is None
          and abs(out - 50 / px) < 0.01 * 50 / px and abs(back + 50 / px) < 0.01 * 50 / px)
    check("Extend Free picking: the curve's end and the surface's top edge found from the cursor, nothing far away; "
          "a 50 px drag along the end tangent is +50 px of length, back -50 px",
          ok, f"{t1 and t1[::2]} {t2 and t2[::2]} {t3} out {out:.3f} back {back:.3f} mm, 50 px = {50 / px:.3f} mm")


def t_shade_transparency():
    """Transparency of the diagnostic shades (Alias: Zebra, Iso Angle, Surface Evaluation; default 0): 0.5 mixes the
    shade half with a transparent shader in a blended material; 0 restores the opaque material."""
    sce = ctx.scene
    res = {}
    for flag, prop, name in (("surfcore_zebra", "surfcore_zebra_transp", "Surfcore Zebra"),
                             ("surfcore_isoang_eval", "surfcore_isoang_transp", "Surfcore Iso Angle"),
                             ("surfcore_curv_eval", "surfcore_eval_transp", "Surfcore Curvature"),
                             ("surfcore_tunnel", "surfcore_tunnel_transp", "Surfcore Light Tunnel"),
                             ("surfcore_usertex", "surfcore_usertex_transp", "Surfcore User Texture")):
        setattr(sce, flag, True)
        setattr(sce, prop, 0.5)
        mat = bpy.data.materials.get(name)
        mix = mat.node_tree.nodes.get("SC transparency") if mat else None
        half = mix is not None and abs(mix.inputs["Fac"].default_value - 0.5) < 1e-9 and \
            mat.surface_render_method == 'BLENDED'
        setattr(sce, prop, 0.0)
        mat = bpy.data.materials.get(name)
        out = next(n for n in mat.node_tree.nodes if n.type == 'OUTPUT_MATERIAL')
        opaque = mat.node_tree.nodes.get("SC transparency") is None and out.inputs["Surface"].is_linked and \
            out.inputs["Surface"].links[0].from_node.type == 'EMISSION' and mat.surface_render_method == 'DITHERED'
        setattr(sce, flag, False)
        res[" ".join(name.split()[1:])] = (half, opaque)
    check("Diagnostic shade Transparency: 0.5 a blended half-transparent shade, 0 opaque again (Zebra, Iso Angle, "
          "Curvature / Draft, Light Tunnel, User Defined Texture)", all(a and b for a, b in res.values()), f"{res}")



ZEBRA_SPHERE = [(0.4317, 0.5046, 0), (0.9703, 0.2054, 0), (0.5732, 0.374, 0), (0.0998, 0.0258, 0), (0.3229, 0.0748, 0),
                (0.0073, 0.2435, 0), (0.4045, 0.1347, 0), (0.1053, 0.7059, 1), (0.2794, 0.4448, 1), (0.6602, 0.0585, 1),
                (0.4589, 0.6733, 1), (0.6439, 0.2652, 1), (0.448, 0.7875, 1), (0.3719, 0.9127, 0), (0.8017, 0.151, 0),
                (0.6004, 0.0911, 1), (0.1542, 0.1619, 1), (0.6766, 0.5318, 0), (0.7146, 0.5264, 0), (0.2413, 0.4937, 1),
                (0.1053, 0.1619, 1), (0.6602, 0.238, 1), (0.5024, 0.5917, 1), (0.6711, 0.3904, 1), (0.2903, 0.6134, 0),
                (0.7582, 0.3686, 0), (0.5732, 0.7875, 0), (0.7473, 0.1727, 0), (0.5569, 0.0095, 0), (0.2467, 0.7603, 0),
                (0.6766, 0.5101, 0), (0.2739, 0.3632, 1), (0.8942, 0.3632, 0), (0.7962, 0.5917, 0), (0.3229, 0.0585, 0),
                (0.4698, 0.2326, 1), (0.1216, 0.6352, 1), (0.8833, 0.3795, 1), (0.4154, 0.1564, 0), (0.546, 0.4883, 1),
                (0.1107, 0.1836, 1), (0.9595, 0.1619, 0), (0.1814, 0.6406, 0), (0.8779, 0.0258, 1), (0.6493, 0.053, 1),
                (0.4045, 0.1945, 0), (0.7473, 0.423, 0), (0.9703, 0.1891, 0), (0.6657, 0.1782, 0), (0.4807, 0.0639, 0),
                (0.1923, 0.7603, 1), (0.9323, 0.1891, 0), (0.2576, 0.2544, 1), (0.2576, 0.0639, 0), (0.1379, 0.8256, 0),
                (0.0781, 0.4937, 1), (0.2032, 0.7495, 1), (0.2413, 0.7821, 0), (0.2576, 0.2924, 1), (0.8126, 0.2816, 0)]


def t_zebra():
    """Diagnostic Shade > Horizontal/Vertical as Alias 2027 (alias_check/ZEBRA_2027.md): a sphere map in eye space
    with 16 stripe pairs, Thickness / Repeats, rainbow bands, the light at the eye. Alias' Top view used an eye at
    about (0, 0, 50 m); with it the rule gives Alias' black / white on a sphere octant R 100 at x 120300 and Alias'
    one white line on a cylinder."""
    zb = sys.modules[M + ".zebra"]

    def at(nrm, pos, eye=(0.0, 0.0, 50000.0)):
        n = np.asarray(nrm, dtype=float)
        d = np.asarray(pos, dtype=float) - np.asarray(eye)
        d /= np.linalg.norm(d)
        return zb.sphere_map([d - 2 * d.dot(n) * n])

    good = 0
    for nx, ny, white in ZEBRA_SPHERE:
        nz = math.sqrt(max(0.0, 1 - nx * nx - ny * ny))
        s_, t_ = at((nx, ny, nz), (120300 + 100 * nx, 100 * ny, 100 * nz))
        good += int(round(zb.colour(s_, t_)[0][0])) == white
    cyl = []
    for nx in np.arange(-0.99, 0.991, 0.01):
        nz = math.sqrt(1 - nx * nx)
        s_, t_ = at((nx, 0.0, nz), (120000 + 100 * nx, 50.0, 100 * nz))
        cyl.append(int(round(zb.colour(s_, t_)[0][0])))
    white_at = [round(float(x), 2) for x, c in zip(np.arange(-0.99, 0.991, 0.01), cyl) if c]
    check("Zebra (Horizontal/Vertical) as Alias 2027: Alias' black / white on a sphere octant (60 pixels) and its one "
          "white line on a cylinder at n.x 0.83, from the sphere-map rule", good == len(ZEBRA_SPHERE)
          and white_at == [0.83], f"{good} / {len(ZEBRA_SPHERE)} sphere pixels, cylinder white at {white_at}")

    def edges(**kw):
        tt = np.linspace(0.0005, 0.6, 6000)
        c = zb.colour(np.zeros_like(tt), tt, **kw)
        ch = np.any(np.abs(np.diff(c, axis=0)) > 0.1, axis=1)
        return [round(float(x), 3) for x in (tt[:-1][ch] + tt[1:][ch]) / 2]

    e1, e05, e2, rb = edges(), edges(thickness=0.5), edges(repeats=2.0), edges(kind="RB_HORZ")
    ok = (np.allclose(e1[:4], [0.0156, 0.0469, 0.0781, 0.1094], atol=0.002)          # Alias 0.0151 0.0463 0.0794 0.1125
          and np.allclose(e05[:4], [0.0469, 0.0625, 0.1094, 0.125], atol=0.002)      # Alias 0.0468 0.0627 0.1139 0.1299
          and np.allclose(e2[:3], [0.0078, 0.0234, 0.0391], atol=0.002)               # Alias 0.0076 0.0229 0.0381
          and np.allclose(rb[:4], [1 / 7, 2 / 7, 3 / 7, 4 / 7], atol=0.002)           # Alias ~0.15 0.30 0.44 0.575
          and zb.colour([0.5], [0.05], kind="RB_HORZ").tolist() == [[1.0, 0.0, 0.0]])
    check("Zebra options as Alias: stripe edges for Thickness 1 / 0.5 and Repeats 2, rainbow bands of 1/7 from red",
          ok, f"{e1[:4]} / {e05[:4]} / {e2[:3]} / {rb[:4]}")

    sce = ctx.scene
    pts = [(0.0, 0.0, 0.0), (0.0, 100.0 * k, 0.0), (100.0 * k, 0.0, 50.0 * k), (100.0 * k, 100.0 * k, 50.0 * k)]
    ob = root.create_cage("SMOKE_zebra", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
    root.rebuild_display(ob)
    disp = root.display_child(ob)
    vt = sce.view_settings.view_transform
    ok = True
    for kind in ("BW_HORZ", "BW_VERT", "RB_HORZ", "RB_VERT"):
        sce.surfcore_zebra_type = kind
        sce.surfcore_zebra = True
        ok = ok and disp.data.materials[0].name == zb.MAT_NAME
        sce.surfcore_zebra = False
    sce.surfcore_zebra_type = "BW_HORZ"
    sce.surfcore_zebra = True
    std = sce.view_settings.view_transform == "Standard"
    sce.surfcore_isoang_eval = True                 # another shade switches the zebra off
    off = not sce.surfcore_zebra
    sce.surfcore_isoang_eval = False
    back = sce.view_settings.view_transform == vt and disp.data.materials[0].name != zb.MAT_NAME
    check("Zebra: the material for each Map Type, Standard view transform while on and put back, one shade at a time",
          ok and std and off and back, f"materials {ok}, standard {std}, off {off}, restored {back}")



def t_orientation():
    """Diagnostic Shade > Multi Color > Show Orientation (Alias 2027, alias_check/MULTI_COLOR_2027.md): the side against
    the normals in red; export keeps the surface's own colour while any diagnostic shade is on."""
    orn = sys.modules[M + ".orientation"]
    cad = sys.modules[M + ".cadio"]
    sce = ctx.scene
    pts = [(0.0, 0.0, 0.0), (0.0, 100.0 * k, 0.0), (100.0 * k, 0.0, 0.0), (100.0 * k, 100.0 * k, 0.0)]
    ob = root.create_cage("SMOKE_orient", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, [1.0] * 4), [ctx.collection])
    root.rebuild_display(ob)
    disp = root.display_child(ob)
    red = cad.color_material((0.9, 0.1, 0.1), "SMOKE_orient_red", {})
    cad.set_display_material(ob, red)
    sce.surfcore_orient = True
    on = disp.data.materials[0].name == orn.MAT_NAME and abs(disp.color[0] - red.node_tree.nodes[
        "Principled BSDF"].inputs["Base Color"].default_value[0]) < 1e-6 if "Principled BSDF" in red.node_tree.nodes         else disp.data.materials[0].name == orn.MAT_NAME
    col = cad.object_color(ob)
    sce.surfcore_iso_eval = True                    # another shade takes over
    off = not sce.surfcore_orient
    col_iso = cad.object_color(ob)
    sce.surfcore_iso_eval = False
    back = disp.data.materials[0].name == red.name
    check("Show Orientation: the orientation material with the surface's colour, one shade at a time, the colour "
          "material back afterwards; IGES export keeps the surface's colour while a shade is on",
          on and off and back and col is not None and col[1] == red.name and col_iso is not None
          and col_iso[1] == red.name, f"on {on}, off {off}, back {back}, export {col} / {col_iso}")
    # Random Color: a stable colour per surface, the orientation off, both shades share one switch-over
    ob2 = root.create_cage("SMOKE_orient2", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                            [(x + 200.0 * k, y, z) for x, y, z in pts], [1.0] * 4), [ctx.collection])
    root.rebuild_display(ob2)
    d2 = root.display_child(ob2)
    sce.surfcore_orient = True
    sce.surfcore_random_color = True
    parts = (not sce.surfcore_orient, disp.data.materials[0].name == orn.RANDOM_MAT,
             np.allclose(tuple(disp.color), orn.random_colour(ob.name, 0.8, sce.get(orn.SEED_KEY, 0)), atol=1e-6),
             not np.allclose(tuple(disp.color), tuple(d2.color), atol=1e-3))
    seed1, col1 = sce.get(orn.SEED_KEY), tuple(disp.color)
    sce.surfcore_random_color = False
    sce.surfcore_random_color = True                # Alias: new colours each time it is switched on
    renew = sce.get(orn.SEED_KEY) != seed1 and np.allclose(
        tuple(disp.color), orn.random_colour(ob.name, 0.8, sce.get(orn.SEED_KEY, 0)), atol=1e-6)
    parts = parts + (renew,)
    rnd = all(parts)
    sce.surfcore_random_color = False
    back2 = disp.data.materials[0].name == red.name and sce.view_settings.view_transform is not None
    check("Random Color: every surface in its own colour (name and a seed drawn when it comes on: new colours each "
          "time, as Alias 2027.1), Show Orientation switched off, the "
          "colour materials back afterwards", rnd and back2, f"random {parts}, back {back2}")
    bpy.data.materials.remove(red)



def t_locator_labels_alias():
    """Locator labels as Alias 2027.1 draws them (2026-12-14, alias_check/LOCATORS_2027.md): Distance (0, -400, 0)
    to (100, -320, 0) "128.0625", (5, -395, 0) to (85, -335, 0) "100.0"; Angle at (30, -300, 0) between (0, -400, 0)
    and (70, -400, 0) "38.5007"; Diameter on circles of radius 10 and 6.1234 mm "D20.0", "D12.2468"; Radius on the
    cubic (0, -400, 0) (30, -300, 0) (70, -400, 0) (100, -320, 0) at u 0.5 "r189.4036" (AlRadialLocator 18.940360 cm);
    Arc Length on it: the length from the start (Alias: Parameter 0.5075, Arc Length 78.2607, the parameter shown
    rounded; exact at 0.5075: 78.2619). Annotate: the point (40, -350, 0), the note at (70, -320, 0), "Note A"."""
    me = sys.modules[M + ".measure"]
    made, res = [], {}
    try:
        def lab(ob):
            made.append(ob.name)
            return json.loads(ob[me.LOC_KEY])["label"]
        P = lambda *q: np.array(q, dtype=float) * k
        res["dist"] = lab(me.make_distance(ctx, P(0, -400, 0), P(100, -320, 0)))
        res["dist100"] = lab(me.make_distance(ctx, P(5, -395, 0), P(85, -335, 0)))
        res["angle"] = lab(me.make_angle(ctx, P(0, -400, 0), P(30, -300, 0), P(70, -400, 0)))
        w = math.sqrt(0.5)
        for r_ in (10.0, 6.1234):
            q = (2, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0], [tuple(P(r_, 0, 0)), tuple(P(r_, r_, 0)), tuple(P(0, r_, 0))],
                 [1.0, w, 1.0])
            res[f"D{r_}"] = lab(me.make_diameter(ctx, q, 0.3))
        cub = (3, [0.0] * 4 + [1.0] * 4, [tuple(P(0, -400, 0)), tuple(P(30, -300, 0)), tuple(P(70, -400, 0)),
                                         tuple(P(100, -320, 0))], None)
        res["radius"] = lab(me.make_radius(ctx, cub, 0.5))
        res["arclen"] = lab(me.make_arclen(ctx, cub, 0.5075))
        an = me.make_annotation(ctx, P(40, -350, 0), P(70, -320, 0), "Note A")
        res["annotate"] = [lab(an), [round(c / k, 6) for p_ in json.loads(an[me.LOC_KEY])["pts"] for c in p_]]
        ok = (res["dist"] == "128.0625" and res["dist100"] == "100.0" and res["angle"] == "38.5007"
              and res["D10.0"] == "D20.0" and res["D6.1234"] == "D12.2468" and res["radius"] == "r189.4036"
              and res["arclen"] == "Parameter 0.5075  Arc Length 78.2619"
              and res["annotate"] == ["Note A", [40, -350, 0, 70, -320, 0]])
    finally:
        for n in made:
            o = bpy.data.objects.get(n)
            if o is not None:
                bpy.data.objects.remove(o)
    check("Locator labels as Alias 2027.1: Distance 128.0625 / 100.0, Angle 38.5007, Diameter D20.0 / D12.2468, "
          "Radius r189.4036, Arc Length from the start", ok, str(res))


def t_locators_follow():
    """Locators belong to their geometry (Alias 2027: a distance locator moved with the surfaces it was put on):
    a distance from a curve point to a surface point and a radius locator follow a moved surface and a changed curve."""
    me = sys.modules[M + ".measure"]
    cv = sys.modules[M + ".curveedit"]
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 3000 * k, 0), (0, 3100 * k, 0), (100 * k, 3000 * k, 0),
                                                 (100 * k, 3100 * k, 0)], None)
    pl = root.create_cage("SMOKE_locplane", S, [ctx.collection])
    root.rebuild_display(pl)
    c = mk("loccurve", [(0, 2800, 0), (50, 2850, 0), (100, 2800, 0)], 2)
    ctx.view_layer.update()
    a = me.ref_point({"obj": c.name, "u": 0.5})
    b = me.ref_point({"obj": pl.name, "uv": [0.5, 0.5]})
    d = me.make_distance(ctx, a, b)
    dd = json.loads(d[me.LOC_KEY])
    dd["refs"] = [{"obj": c.name, "u": 0.5}, {"obj": pl.name, "uv": [0.5, 0.5]}]
    d[me.LOC_KEY] = json.dumps(dd)
    r = me.make_radius(ctx, cv.world(c), 0.5, c.name)
    r0 = json.loads(r[me.LOC_KEY])["label"]
    pl.location.z += 10 * k                         # move the surface 10 mm up
    ctx.view_layer.update()
    got = json.loads(d[me.LOC_KEY])
    moved = abs(got["pts"][1][2] / k - 10) < 1e-6 and abs(got["pts"][0][2] / k) < 1e-6
    want = math.dist(a, (b[0], b[1], b[2] + 10 * k))
    lab = abs(float(got["label"]) - want / k) < 1e-4
    c.scale.y = 2.0                                 # the curve changes shape (twice as high)
    ctx.view_layer.update()
    r1 = json.loads(r[me.LOC_KEY])["label"]
    check("Locators follow their geometry (Alias): the distance end on a surface moved 10 mm up with it and the value "
          "was measured again; a radius locator changed with its curve", moved and lab and r1 != r0,
          f"pts {np.round(np.array(got['pts']) / k, 3).tolist()}, label {got['label'][:20]} (want {want / k:.4f}), radius {r0} -> {r1}")



def t_cos_offset():
    """Curve & COS Offset on a curve on surface: new curves on the same surface at the distance, side n x t
    (Flip / Both Sides), on a plane and along a cylinder (chord distance from the curve, on the surface)."""
    import math as _m
    sfe = sys.modules[M + ".surfedit"]
    Y = 4000.0

    def cos_on(surf, uv, name):
        S = sfe.sworld(surf)
        pts = [sc.surface_eval(S, [tuple(q)])[0][0] for q in uv]
        return sfe._make_cos(ctx, "SMOKE_" + name, pts, uv, surf)

    def new_cos(before):
        return [o for o in bpy.data.objects if o.name not in before and "sc_cos" in o]

    pl = root.create_cage("SMOKE_cosplane", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                            [(0, Y * k, 0), (0, (Y + 100) * k, 0), (100 * k, Y * k, 0),
                                             (100 * k, (Y + 100) * k, 0)], [1.0] * 4), [ctx.collection])
    root.rebuild_display(pl)
    c = cos_on(pl, [(0.5, 0.0), (0.5, 0.5), (0.5, 1.0)], "cosline")
    before = {o.name for o in bpy.data.objects}
    pick([c])
    bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=5 * k, history=False)
    one = new_cos(before)
    xs1 = [round(float(np.mean(np.array(o["sc_cv"]).reshape(-1, 3)[:, 0] + o.location.x)) / k, 3) for o in one]         if one and "sc_cv" in one[0] else [round(float(np.mean([p[0] for p in sys.modules[M + ".curveedit"].world(o)[2]])) / k, 3) for o in one]
    before = {o.name for o in bpy.data.objects}
    pick([c])
    bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=5 * k, both=True, history=False)
    two = new_cos(before)
    cw = sys.modules[M + ".curveedit"].world
    xs2 = sorted(round(float(np.mean([p[0] for p in cw(o)[2]])) / k, 3) for o in two)
    on_pl = all(json.loads(o["sc_cos"])["surface"] == pl.name for o in one + two)
    check("COS Offset on a plane: one curve on surface 5 mm to the side n x t (x 45), Both Sides x 45 and 55",
          len(one) == 1 and on_pl and abs(float(np.mean([p[0] for p in cw(one[0])[2]])) / k - 45) < 1e-3
          and len(two) == 2 and np.allclose(xs2, [45, 55], atol=1e-3), f"one {len(one)}, both {xs2}, on plane {on_pl}")
    # a quarter cylinder R 100 (axis along y), the curve along its top; offset 10: chord 10 from the curve
    w = _m.sqrt(0.5)
    P = [(ax * k, (y + Y + 300) * k, az * k) for (ax, az) in ((-100.0, 0.0), (-100.0, 100.0), (0.0, 100.0))
         for y in (0.0, 100.0)]
    cyl = root.create_cage("SMOKE_coscyl", (2, 1, [0, 0, 0, 1, 1, 1], [0, 0, 1, 1], 3, 2, P, [1.0, 1.0, w, w, 1.0, 1.0]),
                           [ctx.collection])
    root.rebuild_display(cyl)
    S = sfe.sworld(cyl)
    u_top = sc.surface_closest(S, (0.0, (Y + 350) * k, 100 * k))[0]
    ct = cos_on(cyl, [(u_top, 0.0), (u_top, 0.5), (u_top, 1.0)], "costop")
    before = {o.name for o in bpy.data.objects}
    pick([ct])
    bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=10 * k, both=True, history=False, measure="CHORD")
    res = new_cos(before)
    ok, info = len(res) >= 1, []
    for o in res:
        Q = np.array(cw(o)[2])
        for q in Q[[0, len(Q) // 2, -1]]:
            d_curve = _m.hypot(q[0] / k, q[2] / k - 100)                 # chord distance to the top line
            d_axis = _m.hypot(q[0] / k, q[2] / k)                        # on the cylinder: 100
            ok = ok and abs(d_curve - 10) < 0.05 and abs(d_axis - 100) < 0.05
            info.append((round(d_curve, 3), round(d_axis, 3)))
    check("COS Offset along a cylinder: the offset curve on surface lies on the cylinder 10 mm (chord) from the curve",
          ok, f"{len(res)} curves, (distance, radius) {info[:4]}")
    # Offset Measure Arc Length (Alias default): 10 mm along the cylinder, an angle of 0.1 rad from the top
    before = {o.name for o in bpy.data.objects}
    pick([ct])
    bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=10 * k, both=True, history=False)
    res = new_cos(before)
    angs = []
    for o in res:
        Q = np.array(cw(o)[2])
        angs += [abs(_m.atan2(q[0] / k, q[2] / k)) * 100 for q in Q[[0, len(Q) // 2, -1]]]
    check("COS Offset Arc Length (Alias default) along a cylinder: the curve 10 mm from the top along the surface "
          "(the other side leaves the quarter cylinder)", len(res) == 1 and max(abs(a - 10) for a in angs) < 2e-3,
          [round(a, 4) for a in angs])
    # Alias 2027.1 (2026-12-09): bicubic bulge x 0 / 33.3 / 66.7 / 100, z 0 / 90 / 90 / 0, y 20 .. 80 mm, a curve on
    # surface along V at u = 0.5: Arc Length 5 mm gives u 0.4505809 (along the surface 5, chord 4.9857), Chordal
    # Length u 0.45044169 (chord 5)
    bul = root.create_cage("SMOKE_cosbulge", (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
                                              [(x * k, (y + Y + 600) * k, z * k)
                                               for x, z in ((0, 0), (100 / 3, 90), (200 / 3, 90), (100, 0))
                                               for y in (20, 40, 60, 80)], None), [ctx.collection])
    root.rebuild_display(bul)
    cb = cos_on(bul, [(0.5, 0.1), (0.5, 0.5), (0.5, 0.9)], "cosbulge")
    us = {}
    for meas in ("ARC", "CHORD"):
        before = {o.name for o in bpy.data.objects}
        pick([cb])
        bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=5 * k, both=True, history=False, measure=meas)
        r_ = new_cos(before)
        Sb = sfe.sworld(bul)
        us[meas] = sorted(round(abs(sc.surface_closest(Sb, tuple(p))[0] - 0.5), 7)
                          for o in r_ for p in np.array(cw(o)[2])[[0, -1]])
    check("COS Offset as Alias 2027.1 on a strongly curved surface: Arc Length u 0.5 - 0.4505809, Chordal Length "
          "u 0.5 - 0.45044169 (1e-5)", len(us["ARC"]) == 4 and len(us["CHORD"]) == 4
          and max(abs(x - 0.0494191) for x in us["ARC"]) < 1e-5
          and max(abs(x - 0.04955831) for x in us["CHORD"]) < 1e-5, us)
    # history (Alias' Create History): the offset follows when the plane is moved
    before = {o.name for o in bpy.data.objects}
    pick([c])
    bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=5 * k, history=True)
    h = new_cos(before)
    pl.location.z += 20 * k
    ctx.view_layer.update()
    zs = [round(float(np.mean([p[2] for p in cw(o)[2]])) / k, 3) for o in h]
    check("COS Offset with history: the offset curve on surface follows when its surface moves 20 mm",
          len(h) == 1 and abs(zs[0] - 20) < 1e-3, f"{len(h)} curves, z {zs}")



def t_rebuild_match():
    """Rebuild Curve > Match knots (Alias option): the picked curve refitted to the last picked curve's degree and
    knot spacing, ends kept."""
    A = mk("rbm_a", [(0, 5000, 0), (100, 5008.3333, 0), (200, 5115.7407, 0), (300, 5099.0741, 0), (400, 4969.4444, 0),
                     (500, 4950, 0)])
    kn = [0.0, 0.0, 0.0, 0.0, 1.0, 3.5, 5.0, 5.0, 5.0, 5.0]
    B = ce.new_curve(ctx, "SMOKE_rbm_b", (3, kn, [(x * k, 5300 * k, 0.0) for x in (0, 60, 150, 260, 380, 500)], None))
    seen = {o.name for o in bpy.data.objects}
    pick([A, B])
    r = bpy.ops.surfcore.curve_rebuild('EXEC_DEFAULT', rebuild_type="MATCH")
    new = [o for o in bpy.data.objects if o.name not in seen and o.name.startswith("rebuildcurve") and not o.get("sc_display") and not o.name.endswith(" curve")]
    ok, info = r == {'FINISHED'} and len(new) == 1, ""
    if ok:
        c = ce.world(new[0])
        a0, a1 = c[1][c[0]], c[1][-c[0] - 1]
        rel = [round((x - a0) / (a1 - a0), 6) for x in sorted(set(c[1]))]
        ends = np.allclose(c[2][0], ce.world(A)[2][0], atol=1e-9) and np.allclose(c[2][-1], ce.world(A)[2][-1], atol=1e-9)
        ok = c[0] == 3 and rel == [0.0, 0.2, 0.7, 1.0] and ends
        info = f"degree {c[0]}, knots {rel}, ends {ends}"
    check("Rebuild Curve, Match knots: degree 3 and the reference's knot spacing (0, 0.2, 0.7, 1), ends kept", ok, info)



def t_rebuild_uniform_alias():
    """Rebuild Curve > Uniform knots as Alias 2027.1 (alias_check/REBUILD_2027.md, CVs read over the API): the
    old and the new curve on the union of their knots, the control points fitted (ends kept). Test curve#3 to
    2 spans (degree 3) and a curve with unit CVs to 2 spans degree 5."""
    C3 = [(0, 200, 0), (100, 208.3333, 0), (200, 315.7407, 0), (300, 299.0741, 0), (400, 169.4444, 0), (500, 150, 0)]
    K0 = [0, 0, 0, 0, 1, 2, 3, 3, 3, 3]
    al3 = [(0, 200, 0), (143.75, 218.990318, 0), (250, 407.051324, 0), (356.25, 185.657012, 0), (500, 150, 0)]
    A = ce.new_curve(ctx, "SMOKE_rbu_a", (3, K0, [tuple(np.array(q) * k) for q in C3], None))
    seen = {o.name for o in bpy.data.objects}
    pick([A])
    r = bpy.ops.surfcore.curve_rebuild('EXEC_DEFAULT', rebuild_type="UNIFORM", change_cvs=True, spans=2)
    new = [o for o in bpy.data.objects if o.name not in seen and o.name.startswith("rebuildcurve") and not o.get("sc_display") and not o.name.endswith(" curve")]
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        c = ce.world(new[0])
        d = float(np.abs(np.array(c[2]) / k - np.array(al3, dtype=float)).max()) if len(c[2]) == 5 else 1e9
        ok, info = d < 1e-4, f"{len(c[2])} CVs, largest difference to Alias {d:.2e} mm"
        for o in new:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
    check("Rebuild Curve, Uniform knots, 2 spans: Alias' CVs (within 0.0001 mm)", ok, info)
    Ci = [(i * 100.0, 100.0 if i == 1 else 0.0, 100.0 if i == 2 else 0.0) for i in range(6)]
    al5 = [(0, 0, 0), (91.090799, 96.09459, -5.416879), (196.525119, 32.906725, 97.68967), (250, -43.405961, 76.459697),
           (303.474881, 19.180658, -23.584263), (408.909201, -3.722604, 4.400314), (500, 0, 0)]
    r = ce.uniform_rebuild((3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], Ci, None), 5, 2)
    d = float(np.abs(np.array(r[2]) - np.array(al5)).max())
    check("Rebuild Curve, Uniform knots, 2 spans degree 5: Alias' CVs", r[0] == 5 and d < 1e-4, f"{d:.2e} mm")
    ref = [(x, 300.0, 0.0) for x in (0, 60, 150, 260, 380, 500)]
    Cz = [(i * 100.0, 0.0, 100.0 if i == 1 else 0.0) for i in range(6)]
    alm = [(0, 0, 0), (61.082176, 0, 69.592515), (201.278089, 0, 30.453824), (277.346272, 0, -20.130829),
           (410.181605, 0, 3.922041), (500, 0, 0)]
    r = ce.match_knots((3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], Cz, None), (3, [0, 0, 0, 0, 1, 3.5, 5, 5, 5, 5], ref, None))
    d = float(np.abs(np.array(r[2]) - np.array(alm)).max())
    check("Rebuild Curve, Match knots (knots 0 1 3.5 5): Alias' CVs and knots", d < 1e-4 and list(r[1])[3:7] == [0, 1, 3.5, 5],
          f"{d:.2e} mm, knots {list(r[1])}")


ALIAS_REBUILD_SURFACE = {"UV":[[[0.0,0.0,0.0],[1.315789,143.421053,1.841719],[1.315789,250.0,9.407145],[1.315789,356.578947,-5.481688],[0.0,500.0,0.0]],[[143.75,1.859818,-8.214118],[143.421053,143.421053,40.505901],[143.421053,250.0,95.181255],[143.421053,356.578947,-11.692852],[143.75,498.140182,7.089526]],[[250.0,0.607287,7.21913],[250.0,143.421053,-35.752211],[250.0,250.0,-27.012282],[250.0,356.578947,-45.225895],[250.0,499.392713,-8.084514]],[[356.25,1.859818,-0.558644],[356.578947,143.421053,2.830485],[356.578947,250.0,34.406677],[356.578947,356.578947,-27.865499],[356.25,498.140182,-0.353684]],[[500.0,0.0,0.0],[498.684211,143.421053,-0.566097],[498.684211,250.0,-6.881335],[498.684211,356.578947,5.5731],[500.0,500.0,0.0]]],"U":[[[0.0,0.0,0.0],[1.315789,100.0,0.0],[1.315789,200.0,7.571996],[1.315789,300.0,0.0],[1.315789,400.0,-3.128103],[0.0,500.0,0.0]],[[143.75,0.0,0.0],[143.421053,100.0,0.0],[143.421053,200.0,112.14002],[143.421053,300.0,0.0],[143.421053,400.0,15.640516],[143.75,500.0,0.0]],[[250.0,0.0,0.0],[250.0,100.0,0.0],[250.0,200.0,-71.226415],[250.0,300.0,0.0],[250.0,400.0,-56.886792],[250.0,500.0,0.0]],[[356.25,0.0,0.0],[356.578947,100.0,0.0],[356.578947,200.0,21.350546],[356.578947,300.0,0.0],[356.578947,400.0,-19.885799],[356.25,500.0,0.0]],[[500.0,0.0,0.0],[498.684211,100.0,0.0],[498.684211,200.0,-4.270109],[498.684211,300.0,0.0],[498.684211,400.0,3.97716],[500.0,500.0,0.0]]],"V":[[[0.0,0.0,0.0],[0.0,143.421053,0.0],[0.0,250.0,0.0],[0.0,356.578947,0.0],[0.0,500.0,0.0]],[[100.0,1.315789,-6.6286],[100.0,143.421053,33.142999],[100.0,250.0,94.811321],[100.0,356.578947,-26.067527],[100.0,498.684211,5.213505]],[[200.0,1.315789,0.0],[200.0,143.421053,0.0],[200.0,250.0,0.0],[200.0,356.578947,0.0],[200.0,498.684211,0.0]],[[300.0,1.315789,2.562066],[300.0,143.421053,-12.810328],[300.0,250.0,42.735849],[300.0,356.578947,-67.284012],[300.0,498.684211,-4.543198]],[[400.0,1.315789,0.0],[400.0,143.421053,0.0],[400.0,250.0,0.0],[400.0,356.578947,0.0],[400.0,498.684211,0.0]],[[500.0,0.0,0.0],[500.0,143.421053,0.0],[500.0,250.0,0.0],[500.0,356.578947,0.0],[500.0,500.0,0.0]]],"UV53":[[[0.0,0.0,0.0],[-0.150382,143.421053,-0.18723],[-0.150382,250.0,-1.029089],[-0.150382,356.578947,0.628172],[0.0,500.0,0.0]],[[91.090799,1.934242,-6.256987],[91.151154,143.421053,31.363487],[91.151154,250.0,93.40883],[91.151154,356.578947,-28.26206],[91.090799,498.065758,4.809982]],[[196.525119,0.327604,-2.785499],[196.465997,143.421053,13.836126],[196.465997,250.0,20.680618],[196.465997,356.578947,7.536154],[196.525119,499.672396,2.787074]],[[250.0,2.464441,4.836155],[250.0,143.421053,-24.137445],[250.0,250.0,-8.392268],[250.0,356.578947,-40.127186],[250.0,497.535559,-5.736687]],[[303.474881,0.327604,1.231464],[303.534003,143.421053,-6.140504],[303.534003,250.0,60.226072],[303.534003,356.578947,-70.980481],[303.474881,499.672396,-3.43825]],[[408.909201,1.934242,0.107973],[408.848846,143.421053,-0.571756],[408.848846,250.0,-6.171781],[408.848846,356.578947,4.870297],[408.909201,498.065758,0.052021]],[[500.0,0.0,0.0],[500.150382,143.421053,0.08796],[500.150382,250.0,0.832529],[500.150382,356.578947,-0.635285],[500.0,500.0,0.0]]]}


ALIAS_REDUCE = {"c1":{"knots":[0,0,0,0,1,1.5,2,3,3,3,3],"cvs":[[0.0,200.0,0.0],[100.0,208.3333,0.0],[175.0,288.88885,0.0],[250.0,307.9074,0.0],[325.0,266.666675,0.0],[400.0,169.4444,0.0],[500.0,150.0,0.0]]},"c2":{"knots":[0,0,0,0,1,1.3,2,3,3,3,3],"cvs":[[0.0,200.0,0.0],[100.0,208.3333,0.0],[165.0,278.54811,0.0],[243.333333,308.318507,0.0],[315.0,279.629645,0.0],[400.0,169.4444,0.0],[500.0,150.0,0.0]]},"ord":{"knots":[0.0,0.0,0.0,0.0,1.0,1.3,1.7,2.0,3.0,3.0,3.0,3.0],"cvs":[[0.0,200.0,0.0],[100.0,208.3333,0.0],[165.0,279.533082,0.0],[231.583333,304.637317,0.0],[268.416667,298.531086,0.0],[335.0,253.034379,0.0],[400.0,169.4444,0.0],[500.0,150.0,0.0]]},"srf":{"ku":[0.0,0,0,0,1,1.5,2,3,3,3,3],"kv":[0.0,0,0,0,1,1.3,2,3,3,3,3],"G":[[[0.0,0.0,0.0],[0.0,100.0,0.0],[0.0,165.0,0.0],[0.0,243.333333,0.0],[0.0,315.0,0.0],[0.0,400.0,0.0],[0.0,500.0,0.0]],[[100.0,0.0,0.0],[100.0,100.0,0.0],[100.0,165.0,65.0],[100.0,243.333333,56.666667],[100.0,315.0,0.0],[100.0,400.0,0.0],[100.0,500.0,0.0]],[[175.0,0.0,0.0],[175.0,100.0,0.0],[175.0,165.0,16.25],[175.0,243.333333,13.766667],[175.0,315.0,0.0],[175.0,400.0,0.0],[175.0,500.0,0.0]],[[250.0,0.0,0.0],[250.0,100.0,0.0],[250.0,165.0,0.5],[250.0,243.333333,0.0],[250.0,315.0,-4.5],[250.0,400.0,-30.0],[250.0,500.0,0.0]],[[325.0,0.0,0.0],[325.0,100.0,0.0],[325.0,165.0,0.0],[325.0,243.333333,0.0],[325.0,315.0,-6.75],[325.0,400.0,-45.0],[325.0,500.0,0.0]],[[400.0,0.0,0.0],[400.0,100.0,0.0],[400.0,165.0,0.0],[400.0,243.333333,0.0],[400.0,315.0,0.0],[400.0,400.0,0.0],[400.0,500.0,0.0]],[[500.0,0.0,0.0],[500.0,100.0,0.0],[500.0,165.0,0.0],[500.0,243.333333,0.0],[500.0,315.0,0.0],[500.0,400.0,0.0],[500.0,500.0,0.0]]]},"srf6":[[[0.0,0.0,0.0],[0.0,100.0,0.0],[0.0,165.0,0.0],[0.0,243.333333,0.0],[0.0,315.0,0.0],[0.0,400.0,0.0],[0.0,500.0,0.0]],[[100.0,0.0,0.0],[100.0,100.0,0.0],[100.0,165.0,65.0],[100.0,243.333333,56.666667],[100.0,315.0,0.0],[100.0,400.0,0.0],[100.0,500.0,0.0]],[[200.0,0.0,0.0],[200.0,100.0,0.0],[200.0,165.0,0.0],[200.0,243.333333,-0.533333],[200.0,315.0,0.0],[200.0,400.0,0.0],[200.0,500.0,0.0]],[[300.0,0.0,0.0],[300.0,100.0,0.0],[300.0,165.0,1.0],[300.0,243.333333,0.533333],[300.0,315.0,-9.0],[300.0,400.0,-60.0],[300.0,500.0,0.0]],[[400.0,0.0,0.0],[400.0,100.0,0.0],[400.0,165.0,0.0],[400.0,243.333333,0.0],[400.0,315.0,0.0],[400.0,400.0,0.0],[400.0,500.0,0.0]],[[500.0,0.0,0.0],[500.0,100.0,0.0],[500.0,165.0,0.0],[500.0,243.333333,0.0],[500.0,315.0,0.0],[500.0,400.0,0.0],[500.0,500.0,0.0]]]}


def t_reduce_spans_alias():
    """Reduce spans as Alias 2027.1 (alias_check/REBUILD_2027.md, REBUILD_SURFACE_2027.md): knot removal from the
    left, error |Q_last - P_last+1|, knots tried from the left (restart after each removal), surfaces u then v
    with the largest error of the lines. Thresholds and CVs recorded in Alias' option box."""
    se = sys.modules[M + ".surfedit"]
    A = ALIAS_REDUCE

    def crv(d):
        return (3, [float(x) for x in d["knots"]], [tuple(v * k for v in p) for p in d["cvs"]], None)

    def sp(c):
        return len(set(c[1])) - 1
    # curve 1: removed between 3.00 and 3.01 mm (kept at 3.0), the CVs of Alias at 10 mm
    c1 = crv(A["c1"])
    r = ce.reduce_spans(c1, 10 * k)
    want = [(0.0, 200.0), (100.0, 208.3333), (200.0, 315.740633), (300.0, 300.074167), (400.0, 169.4444), (500.0, 150.0)]
    d = max(abs(p[i] / k - w[i]) for p, w in zip(r[2], want) for i in (0, 1)) if sp(r) == 3 else None
    check("Reduce spans: Alias' CVs (curve 1, 10 mm)", d is not None and d < 2e-4, f"{sp(r)} spans, {d}")
    check("Reduce spans: Alias' threshold 3.0-3.01 mm (curve 1)",
          sp(ce.reduce_spans(c1, 2.99 * k)) == 4 and sp(ce.reduce_spans(c1, 3.01 * k)) == 3)
    c2 = crv(A["c2"])
    check("Reduce spans: Alias' threshold 7.0-7.5 mm (curve 2, knot off centre)",
          sp(ce.reduce_spans(c2, 7.0 * k)) == 4 and sp(ce.reduce_spans(c2, 7.5 * k)) == 3)
    r = ce.reduce_spans(crv(A["ord"]), 1.64 * k)
    want = [(0.0, 200.0), (100.0, 208.3333), (200.0, 317.8714), (300.0, 297.5546), (400.0, 169.4444), (500.0, 150.0)]
    d = max(abs(p[i] / k - w[i]) for p, w in zip(r[2], want) for i in (0, 1)) if sp(r) == 3 else None
    check("Reduce spans: knots tried from the left as Alias (3 spans and its CVs at 1.64 mm)",
          d is not None and d < 2e-4, f"{sp(r)} spans, {d}")
    G = np.array(A["srf"]["G"], dtype=float) * k
    S = (3, 3, A["srf"]["ku"], A["srf"]["kv"], 7, 7, [tuple(p) for p in G.reshape(-1, 3)], None)
    out = {}
    for tol in (2.9, 6.0, 7.1):
        R = se.reduce_surface_spans(S, "UV", tol * k)
        out[tol] = (len(set(R[2])) - 1, len(set(R[3])) - 1, R)
    R = out[6.0][2]
    d = float(np.abs(np.array(R[6]).reshape(R[4], R[5], 3) / k - np.array(A["srf6"])).max()) if R[4:6] == (6, 7) else None
    check("Rebuild Surface Reduce spans: Alias' spans (2.9 mm 4 x 4, 6 mm 3 x 4, 7.1 mm 3 x 3) and CVs at 6 mm",
          [out[x][:2] for x in (2.9, 6.0, 7.1)] == [(4, 4), (3, 4), (3, 3)] and d is not None and d < 1e-4,
          f"{[out[x][:2] for x in (2.9, 6.0, 7.1)]}, {d}")


ALIAS_MULTI = {"knots":[0.0,0,0,0,1,1.5,1.5,2,3,3,3,3],"bump":[[0.0,200.0,0.0],[100.0,208.3333,0.0],[175.0,288.88885,0.0],[231.25,302.777762,0.0],[268.75,297.522219,0.0],[325.0,266.666675,0.0],[400.0,169.4444,0.0],[500.0,150.0,0.0]],"half":[[0.0,200.0,0.0],[100.0,208.3333,0.0],[175.0,288.88885,0.0],[231.25,303.152762,0.0],[268.75,297.597219,0.0],[325.0,266.666675,0.0],[400.0,169.4444,0.0],[500.0,150.0,0.0]]}


def t_multi_knots_alias():
    """Double knots in Rebuild Curve as Alias 2027.1 (alias_check/REBUILD_2027.md): curve #3 with the knot 1.5 inserted
    twice, CV 4 y + 0.3 ("bump") or with the knot inserted once more into the 4-span test curve ("half")."""
    A = ALIAS_MULTI
    K = [float(x) for x in A["knots"]]

    def crv(P):
        return (3, K, [tuple(v * k for v in p) for p in P], None)

    def inner(c):
        return [round(float(x), 6) for x in c[1][4:-4]]
    lo, hi = ce.reduce_spans(crv(A["bump"]), 1.19 * k), ce.reduce_spans(crv(A["bump"]), 1.21 * k)
    shape = max(float(np.linalg.norm(np.array(sc.curve_eval(lo, t_, 0)[0]) - np.array(sc.curve_eval(crv(A["bump"]), t_, 0)[0])))
                for t_ in (0.3, 1.2, 1.5, 1.7, 2.6)) / k
    check("Reduce spans: a double knot that cannot go becomes triple (1.19 mm), shape kept; gone at 1.21 mm (Alias)",
          inner(lo) == [1.0, 1.5, 1.5, 1.5, 2.0] and shape < 1e-6 and inner(hi) == [1.0, 2.0], f"{inner(lo)} {shape} {inner(hi)}")
    r = ce.reduce_spans(crv(A["half"]), 1 * k)
    want = [(0.0, 200.0), (100.0, 208.3333), (175.0, 288.88885), (250.0, 307.907399), (325.0, 266.666675), (400.0, 169.4444), (500.0, 150.0)]
    d = max(abs(p[i] / k - w[i]) for p, w in zip(r[2], want) for i in (0, 1)) if len(r[2]) == 7 else None
    check("Reduce spans: one copy of a double knot goes, the simple knot stays (Alias' CVs)",
          inner(r) == [1.0, 1.5, 2.0] and d is not None and d < 1e-4, f"{inner(r)} {d}")
    r = ce.delete_multi_knots(crv(A["bump"]))
    want = [(0.0, 200.0), (100.0, 208.3333), (175.0, 288.853556), (250.0, 307.6074), (325.0, 266.701969), (400.0, 169.4444), (500.0, 150.0)]
    d = max(abs(p[i] / k - w[i]) for p, w in zip(r[2], want) for i in (0, 1)) if len(r[2]) == 7 else None
    check("Del multi-knots: Alias' CVs (double knot made simple, refitted)", inner(r) == [1.0, 1.5, 2.0] and d is not None
          and d < 1e-4, f"{inner(r)} {d}")
    P = [(i * 100.0 * k, (100.0 if i == 1 else 0.0) * k, (100.0 if i == 2 else 0.0) * k) for i in range(6)]
    r = ce.delete_multi_knots((3, [0.0, 0, 0, 0, 1, 1, 3, 3, 3, 3], P, None))
    want = [(0, 0, 0), (119.354839, 74.193548, 38.709677), (274.193548, -32.258065, 48.387097), (395.16129, 6.451613, -9.677419), (500, 0, 0)]
    d = max(abs(p[i] / k - w[i]) for p, w in zip(r[2], want) for i in range(3)) if len(r[2]) == 5 else None
    check("Del multi-knots: Alias' CVs (unit CVs, knots 0 1 1 3)", d is not None and d < 1e-4, str(d))


ALIAS_SRF_TYPES = {"ku":[0.0,0,0,0,1,1.5,1.5,2,3,3,3,3],"kv":[0.0,0,0,0,1,2,3,3,3,3],"cvs":[[[0.0,0.0,0.0],[0.0,100.0,0.0],[0.0,200.0,0.0],[0.0,300.0,0.0],[0.0,400.0,0.0],[0.0,500.0,0.0]],[[100.0,0.0,0.0],[100.0,100.0,0.0],[100.0,200.0,100.0],[100.0,300.0,0.0],[100.0,400.0,0.0],[100.0,500.0,0.0]],[[175.0,0.0,0.0],[175.0,100.0,0.0],[175.0,200.0,25.0],[175.0,300.0,0.0],[175.0,400.0,0.0],[175.0,500.0,0.0]],[[231.25,0.0,0.0],[231.25,100.0,0.0],[231.25,200.0,6.25],[231.25,300.0,-0.5],[231.25,400.0,-22.5],[231.25,500.0,0.0]],[[268.75,0.0,0.0],[268.75,100.0,0.0],[268.75,200.0,0.3],[268.75,300.0,0.0],[268.75,400.0,-33.75],[268.75,500.0,0.0]],[[325.0,0.0,0.0],[325.0,100.0,0.0],[325.0,200.0,0.0],[325.0,300.0,0.0],[325.0,400.0,-45.0],[325.0,500.0,0.0]],[[400.0,0.0,0.0],[400.0,100.0,0.0],[400.0,200.0,0.0],[400.0,300.0,0.0],[400.0,400.0,0.0],[400.0,500.0,0.0]],[[500.0,0.0,0.0],[500.0,100.0,0.0],[500.0,200.0,0.0],[500.0,300.0,0.0],[500.0,400.0,0.0],[500.0,500.0,0.0]]],"del":[[[0.0,0.0,0.0],[0.0,100.0,0.0],[0.0,200.0,0.0],[0.0,300.0,0.0],[0.0,400.0,-0.0],[0.0,500.0,0.0]],[[100.0,0.0,0.0],[100.0,100.0,0.0],[100.0,200.0,100.0],[100.0,300.0,0.0],[100.0,400.0,0.0],[100.0,500.0,0.0]],[[175.0,0.0,0.0],[175.0,100.0,0.0],[175.0,200.0,24.964706],[175.0,300.0,-0.058824],[175.0,400.0,-0.0],[175.0,500.0,0.0]],[[250.0,0.0,0.0],[250.0,100.0,0.0],[250.0,200.0,0.2],[250.0,300.0,-0.333333],[250.0,400.0,-30.0],[250.0,500.0,0.0]],[[325.0,0.0,0.0],[325.0,100.0,0.0],[325.0,200.0,0.035294],[325.0,300.0,0.058824],[325.0,400.0,-45.0],[325.0,500.0,0.0]],[[400.0,0.0,0.0],[400.0,100.0,0.0],[400.0,200.0,0.0],[400.0,300.0,0.0],[400.0,400.0,0.0],[400.0,500.0,0.0]],[[500.0,0.0,0.0],[500.0,100.0,0.0],[500.0,200.0,0.0],[500.0,300.0,0.0],[500.0,400.0,0.0],[500.0,500.0,0.0]]],"match":[[[0.0,0.0,0.0],[0.0,184.126984,0.0],[0.0,246.031746,0.0],[0.0,400.793651,0.0],[0.0,500.0,0.0]],[[60.788068,3.174603,-12.790681],[60.788068,184.126984,63.953406],[60.788068,246.031746,16.658905],[60.788068,400.793651,-4.342485],[60.788068,500.0,0.0]],[[202.057819,3.174603,-7.14708],[202.057819,184.126984,35.735402],[202.057819,246.031746,4.589979],[202.057819,400.793651,5.741509],[202.057819,500.0,0.0]],[[276.962926,3.174603,6.354783],[276.962926,184.126984,-31.773915],[276.962926,246.031746,25.336208],[276.962926,400.793651,-65.020938],[276.962926,500.0,0.0]],[[410.297903,3.174603,-0.858155],[410.297903,184.126984,4.290775],[410.297903,246.031746,1.093639],[410.297903,400.793651,-0.192159],[410.297903,500.0,0.0]],[[500.0,0.0,0.0],[500.0,184.126984,0.0],[500.0,246.031746,0.0],[500.0,400.793651,0.0],[500.0,500.0,0.0]]]}


def t_rebuild_surface_types_alias():
    """Rebuild Surface > Del multi-knots and Match knots as Alias 2027.1 (alias_check/rebuild_surface_2027_types.json):
    sdm_srf (u knot 1.5 double, two CVs moved); the reference ref_srf (knots 0 1 3.5 5 / 0 2 3) picked last."""
    A = ALIAS_SRF_TYPES
    G = [tuple(v * k for v in p) for row in A["cvs"] for p in row]
    so = root.create_cage("SMOKE_sdm_srf", (3, 3, A["ku"], A["kv"], len(A["cvs"]), len(A["cvs"][0]), G, None), [ctx.collection])
    root.rebuild_display(so)
    xs, ys = [700, 760, 850, 960, 1080, 1200], [0, 120, 300, 400, 500]
    R = [(x * k, y * k, 0.0) for x in xs for y in ys]
    ro = root.create_cage("SMOKE_ref_srf", (3, 3, [0, 0, 0, 0, 1, 3.5, 5, 5, 5, 5], [0, 0, 0, 0, 2, 3, 3, 3, 3], 6, 5, R, None),
                          [ctx.collection])
    root.rebuild_display(ro)

    def run(obs, **kw):
        pick(obs)
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.surface_rebuild('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
        S = root.surface_tuple(new[0], world=True) if r == {'FINISHED'} and len(new) == 1 else None
        for o in new:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
        return S
    for name, kw, obs, want, knots in (
            ("Del multi-knots", {"rebuild_type": "DEL_MULTI"}, [so], A["del"], [1.0, 1.5, 2.0]),
            ("Match knots", {"rebuild_type": "MATCH"}, [so, ro], A["match"], [1.0, 3.5])):
        S = run(obs, **kw)
        ref = np.array(want, dtype=float)
        ok, info = False, "no result"
        if S is not None and (S[4], S[5]) == ref.shape[:2]:
            d = float(np.abs(np.array(S[6]).reshape(ref.shape) / k - ref).max())
            ku = [round(float(x), 6) for x in S[2][4:-4]]
            ok, info = d < 1e-4 and ku == knots, f"u knots {ku}, {d:.2e} mm from Alias"
        elif S is not None:
            info = f"{S[4]} x {S[5]} CVs"
        check(f"Rebuild Surface {name}: Alias' knots and CVs", ok, info)


def t_rebuild_surface_alias():
    """Rebuild Surface as Alias 2027.1 (alias_check/REBUILD_SURFACE_2027.md, CVs read over the API): a bicubic
    3 x 3 span surface (CVs 100 mm apart, z 100 at CV (1, 2), -60 at (3, 4)) rebuilt with Uniform rebuild to
    2 spans: U and V, U Only, V Only and U and V with degree 5 x 3; Reduce spans takes inserted knots out again."""
    se = sys.modules[M + ".surfedit"]
    K = [0, 0, 0, 0, 1, 2, 3, 3, 3, 3]
    pts = []
    for i in range(6):
        for j in range(6):
            z = 100.0 if (i, j) == (1, 2) else (-60.0 if (i, j) == (3, 4) else 0.0)
            pts.append((i * 100.0 * k, j * 100.0 * k, z * k))
    so = root.create_cage("SMOKE_rbs_surf", (3, 3, K, K, 6, 6, pts, None), [ctx.collection])
    root.rebuild_display(so)

    def run(**kw):
        pick([so])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.surface_rebuild('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and o.name.startswith("rebuild") and "sc_surface" in o]
        if r != {'FINISHED'} or len(new) != 1:
            return None, f"{r} {[o.name for o in new]}"
        S = root.surface_tuple(new[0], world=True)
        for o in new:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
        return S, ""

    for key, kw in (("UV", {}), ("U", {"direction": "U"}), ("V", {"direction": "V"}),
                    ("UV53", {"change_degree": True, "du": 5, "dv": 3})):
        S, info = run(rebuild_type="UNIFORM", change_cvs=True, su=2, sv=2, **kw)
        ref = np.array(ALIAS_REBUILD_SURFACE[key], dtype=float)
        ok = S is not None and (S[4], S[5]) == ref.shape[:2]
        if ok:
            d = float(np.abs(np.array(S[6]).reshape(ref.shape) / k - ref).max())
            ok, info = d < 1e-4, f"degree {S[0]} x {S[1]}, {S[4]} x {S[5]} CVs, {d:.2e} mm from Alias"
        check(f"Rebuild Surface, Uniform rebuild {key}: Alias' CVs (within 0.0001 mm)", ok, info)
    # Reduce spans: a 1 x 1 span patch with knots inserted comes back to 1 x 1 (its CVs exactly)
    B = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
         [(i * 0.1, j * 0.1, 0.03 * ((i in (1, 2)) and (j in (1, 2)))) for i in range(4) for j in range(4)], None)
    R = sc.surface_insert_knot(sc.surface_insert_knot(B, "U", 0.4), "V", 0.7)
    back = se.reduce_surface_spans(R, "UV", 1e-6)
    d = float(np.abs(np.array(back[6]) - np.array(B[6])).max()) if back[4:6] == (4, 4) else None
    check("Rebuild Surface, Reduce spans: inserted knots removed again (1 x 1 spans, the original CVs)",
          d is not None and d < 1e-9, f"{back[4]} x {back[5]} CVs, {d}")


def t_clay():
    """Diagnostic Shade > Clay w/ AO: Solid shading in the clay colour with cavity, the views' own settings back."""
    sce = ctx.scene
    views = [a.spaces.active for a in ctx.window.screen.areas if a.type == 'VIEW_3D']
    if not views:
        check("Clay w/ AO (no 3D view open)", False)
        return
    sh = views[0].shading
    before = (sh.type, sh.color_type, sh.show_cavity)
    sce.surfcore_clay = True
    on = sh.type == 'SOLID' and sh.color_type == 'SINGLE' and sh.show_cavity and         abs(sh.single_color[0] - ((126 / 255 + 0.055) / 1.055) ** 2.4) < 1e-3
    sce.surfcore_zebra = True                       # another shade takes over
    off = not sce.surfcore_clay
    sce.surfcore_zebra = False
    back = (sh.type, sh.color_type, sh.show_cavity) == before
    check("Clay w/ AO: Solid shading in Alias' clay colour with cavity, switched off by another shade, the view's "
          "own shading back", on and off and back, f"on {on}, off {off}, back {back}")


def t_rotational_scale():
    """Rotational Scale (v0.307.0 as Alias: the curve fitted again to its moved points): x 2 about Z, then 5 into 6
    divisions; the end CVs' angles exactly scaled, radii and heights kept, the curve within 1 mm of its moved
    points (one span over 120 degrees keeps its knots, as Alias: 0.63 mm)."""
    import math
    pts = [(100 * math.cos(math.radians(a)), 100 * math.sin(math.radians(a)), 7) for a in (-30, -10, 10, 30)]
    c = mk("rotscale", pts)
    W0 = ce.world(c)
    pick([c])
    r = bpy.ops.surfcore.rotational_scale('EXEC_DEFAULT', scale=2.0, axis="Z", pivot=(0, 0, 0), reference=(1, 0, 0))

    def state(W):
        P = np.array(W[2]) / k
        return [round(math.degrees(math.atan2(p[1], p[0])), 6) for p in P[[0, -1]]], P

    def off(W_before, W_after, s_):
        ts = np.linspace(0, 1, 41)

        def pts_of(W):
            d, kn = W[0], W[1]
            t0, t1 = float(kn[d]), float(kn[-d - 1])
            return np.array([sc.curve_eval(W, t0 + (t1 - t0) * float(t), 0)[0] for t in ts]) / k
        a, b = pts_of(W_before), pts_of(W_after)
        ang = np.arctan2(a[:, 1], a[:, 0]) * s_
        rr = np.hypot(a[:, 0], a[:, 1])
        moved = np.column_stack([rr * np.cos(ang), rr * np.sin(ang), a[:, 2]])
        return float(np.linalg.norm(moved - b, axis=1).max())
    W1 = ce.world(c)
    ang, P = state(W1)
    e1 = off(W0, W1, 2.0)
    ok = (r == {'FINISHED'} and ang == [-60, 60] and np.allclose(np.hypot(P[[0, -1], 0], P[[0, -1], 1]), 100)
          and np.allclose(P[:, 2], 7) and e1 < 1.0)
    r2 = bpy.ops.surfcore.rotational_scale('EXEC_DEFAULT', mode="DIVISIONS", div_from=5, div_to=6, axis="Z",
                                           pivot=(0, 0, 0), reference=(1, 0, 0))
    W2 = ce.world(c)
    ang2, _P = state(W2)
    e2 = off(W1, W2, 5 / 6)
    ok = ok and r2 == {'FINISHED'} and ang2 == [-50, 50] and e2 < 1.0
    check("Rotational Scale: x 2 about Z, then 5 into 6 divisions (x 5/6); ends exact, heights kept, the curve on "
          "its moved points", ok, f"{ang} {ang2} {e1:.5f} {e2:.5f}")


def t_rotational_scale_alias():
    """Rotational Scale as Alias 2027.1 (alias_check/ROTATIONAL_SCALE_2027.md): pivot (1600, -420, 0), second point
    (1600, -390, 0), scale 2 in the Top view. A 3-span cubic curve (CVs on a circle, rising) within 0.02 mm of
    Alias' CVs (CVs moved one by one: 1.3 mm); a bicubic sector plate within 0.3 mm (one by one: 14.7 mm)."""
    import math
    pts = [(1600 + 30 * math.cos(math.radians(60 + 12 * i)), -420 + 30 * math.sin(math.radians(60 + 12 * i)), 0.2 * i)
           for i in range(6)]
    c = ce.new_curve(ctx, "SMOKE_rs_alias_c", (3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], [tuple(v * k for v in q) for q in pts],
                                              None))
    A = np.array([(1625.98076, -405.0, 0.0), (1618.54085, -394.79871, 0.2), (1606.04005, -389.95097, 0.4),
                  (1593.95995, -389.95097, 0.6), (1581.45915, -394.79871, 0.8), (1574.01924, -405.0, 1.0)])
    SP = [(1600 + (40 + 10 * j) * math.cos(math.radians(60 + 20 * i)), -420 + (40 + 10 * j) * math.sin(math.radians(60 + 20 * i)),
           1.0 * j) for i in range(4) for j in range(4)]
    kv = [0.0] * 4 + [1.0] * 4
    ob = root.create_cage("SMOKE_rs_alias_s", (3, 3, kv, kv, 4, 4, [tuple(v * k for v in q) for q in SP], None),
                          [ctx.collection])
    root.rebuild_display(ob)
    AS = np.array([[(1634.64102, -400.0, 0.0), (1643.29559, -395.1037, 1.0), (1651.94773, -390.25069, 2.0), (1660.62178, -385.0, 3.0)],
                   [(1619.11259, -375.99471, 0.0), (1623.88464, -364.93336, 1.0), (1628.65037, -353.8497, 2.0), (1633.44885, -342.98943, 3.0)],
                   [(1580.88741, -375.99471, 0.0), (1576.11536, -364.93336, 1.0), (1571.34963, -353.8497, 2.0), (1566.55115, -342.98943, 3.0)],
                   [(1565.35898, -400.0, 0.0), (1556.70441, -395.1037, 1.0), (1548.05227, -390.25069, 2.0), (1539.37822, -385.0, 3.0)]])
    try:
        pick([c, ob])
        r = bpy.ops.surfcore.rotational_scale('EXEC_DEFAULT', scale=2.0, axis="Z", pivot=(1600 * k, -420 * k, 0),
                                              reference=(1600 * k, -390 * k, 0))
        P = np.array(ce.world(c)[2]) / k
        e = float(np.linalg.norm(P - A, axis=1).max()) if P.shape == A.shape else None
        check("Rotational Scale as Alias (curve): CVs within 0.02 mm", r == {'FINISHED'} and e is not None and e < 0.02,
              (r, e))
        W = se_mod().sworld(ob)
        H = np.array(W[6]).reshape(4, 4, 3) / k
        es = float(np.linalg.norm(H - AS, axis=2).max())
        corners = float(np.linalg.norm(H - AS, axis=2)[[0, 0, -1, -1], [0, -1, 0, -1]].max())
        check("Rotational Scale as Alias (surface): corners exact, CVs within 0.3 mm", es < 0.3 and corners < 1e-3,
              (round(es, 4), round(corners, 6)))
    finally:
        for n in (c.name, ob.name):
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_multi_blend():
    import importlib
    mb = importlib.import_module(M + ".multiblend")
    rng = np.random.default_rng(4)
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]
    pts = []
    for i in range(9):
        for j in range(9):
            x, y = -100 + 200 * i / 8, -100 + 200 * j / 8
            pts.append((x * k, y * k, (30 - 0.003 * (x * x + y * y) + 3 * rng.standard_normal()) * k))
    B = (3, 3, kn, kn, 9, 9, pts, None)
    a, rest = sc.surface_split(B, "u", 1 / 3)
    mid, c = sc.surface_split(rest, "u", 0.5)

    def cut_v(X):
        lo, r = sc.surface_split(X, "v", 1 / 3)
        m, hi = sc.surface_split(r, "v", 0.5)
        return lo, m, hi
    west, south, north, east = cut_v(a)[1], cut_v(mid)[0], cut_v(mid)[2], cut_v(c)[1]
    obs = []
    for name, S in (("south", south), ("north", north), ("west", west), ("east", east)):
        ob = root.create_cage("SMOKE_mb_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
    pick(obs)
    r, new = _new_surface(bpy.ops.surfcore.multi_blend)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        masters = list(zip([st.surface_world(o.name) for o in obs], st._hole_edges(obs)))
        sides = mb.match_sides(sc, F, masters)
        angs = [sc.surface_continuity(Sm, em, F, e, 50)[2] for (Sm, em), e in zip(masters, sides)]
        ok = (F[0], F[1]) == (3, 3) and max(angs) <= 0.1 and json.loads(new[0]["sc_build"])["tool"] == "MULTIBLEND"
        info = f"deg {F[0]}x{F[1]}, angles {[round(x, 4) for x in angs]}"
    check("Multi Blend: four-sided hole filled, degree 3 x 3, G1 within 0.1 deg on all four sides", ok, info)


def t_multi_blend_g2():
    """Multi Blend Edge Continuity G2 (Alias' edge_continuity; not compared in Alias): four pieces of one bumpy
    surface around a hole; G2 keeps G1 within 0.1 deg and brings the curvature across the sides within 5 %
    (G1 leaves much more)."""
    import importlib
    mb = importlib.import_module(M + ".multiblend")
    rng = np.random.default_rng(4)
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]
    pts = []
    for i in range(9):
        for j in range(9):
            x, y = -100 + 200 * i / 8, -100 + 200 * j / 8
            pts.append((x * k, (y + 9800) * k, (30 - 0.003 * (x * x + y * y) + 3 * rng.standard_normal()) * k))
    B = (3, 3, kn, kn, 9, 9, pts, None)
    a, rest = sc.surface_split(B, "u", 1 / 3)
    mid, c = sc.surface_split(rest, "u", 0.5)

    def cut_v(X):
        lo, r = sc.surface_split(X, "v", 1 / 3)
        m, hi = sc.surface_split(r, "v", 0.5)
        return lo, m, hi
    obs = []
    for name, S in (("south", cut_v(mid)[0]), ("north", cut_v(mid)[2]), ("west", cut_v(a)[1]), ("east", cut_v(c)[1])):
        ob = root.create_cage("SMOKE_mbg2_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
    names = [o.name for o in obs]
    res = {}
    for cont in ("G1", "G2"):
        pick([bpy.data.objects[n] for n in names])
        r, new = _new_surface(bpy.ops.surfcore.multi_blend, edge_continuity=cont)
        if r != {'FINISHED'} or len(new) != 1:
            res[cont] = (r, len(new))
            continue
        F = st.surface_world(new[0].name)
        hole = [bpy.data.objects[n] for n in names]
        masters = list(zip([st.surface_world(n) for n in names], st._hole_edges(hole)))
        sides = mb.match_sides(sc, F, masters)
        ang = max(mb.side_angles(sc, F, masters, sides)[0])
        cv = max(mb.side_curvatures(sc, F, masters, sides))
        res[cont] = (round(ang, 4), round(cv, 4), F[4], F[5], new[0].get("sc_report", ""))
    ok = all(len(v) == 5 for v in res.values())
    if ok:
        ok = res["G2"][0] <= 0.1 and res["G2"][1] <= 0.05 and res["G1"][1] > 0.1 and "curvature within" in res["G2"][4]
    check("Multi Blend Edge Continuity G2: G1 kept, curvature across the sides within 5 % (G1 much more)", ok, res)


def t_bridge_fillet():
    def quad(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    wa = quad("SMOKE_rib_a", [(0, 0, 0), (0, 100, 0), (0, 0, 60), (0, 100, 60)])
    top = quad("SMOKE_rib_top", [(-10, 0, 50), (-10, 100, 50), (25, 0, 50), (25, 100, 50)])
    wc = quad("SMOKE_rib_c", [(10, 0, 0), (14, 100, 0), (10, 0, 60), (14, 100, 60)])
    pick([wa, top, wc])
    r, new = _new_surface(bpy.ops.surfcore.bridge_fillet)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        rows = []
        for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 5):
            pts = np.array(sc.surface_eval(F, [(u, v) for v in np.linspace(kv[F[1]], kv[-F[1] - 1], 3)])[0]) / k
            pa, pm, pc = sorted(pts, key=lambda p: p[0]) if pts[1][2] > max(pts[0][2], pts[2][2]) else (pts[0], pts[1], pts[2])
            w = 10 + 4 * pm[1] / 100
            rows.append((abs(pa[0]), abs(pm[2] - 50), abs(pa[2] - (50 - w / 2))))
        ok = (F[0], F[1]) == (5, 5) and max(max(x) for x in rows) < 0.2 and "radius 5" in new[0].get("sc_report", "")
        info = f"deg {F[0]}x{F[1]} {[tuple(round(v, 3) for v in x) for x in rows]} {new[0].get('sc_report')}"
    check("Bridge Fillet: full round on a tapered rib (walls, top), radius 5 to 7 mm, degree 5 x 5", ok, info)
    if r == {'FINISHED'} and len(new) == 1:
        zmax = max(q[2] for q in st.surface_world(new[0].name)[6]) / k
        check("Bridge Fillet: section as Alias 2027.1 (highest CV z 52.0004 on the tapered rib)", abs(zmax - 52.0004) < 0.01, f"{zmax:.4f}")


def t_panel_gap():
    se = sys.modules[M + ".surfedit"]
    pts = []
    for i in range(4):
        for j in range(4):
            x, y = -100 + 200 * i / 3, -100 + 200 * j / 3
            pts.append((x * k, y * k, (20 - 0.001 * (x * x + y * y)) * k))
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    so = root.create_cage("SMOKE_panel", S, [ctx.collection])
    root.rebuild_display(so)
    uv = [(0.45 + 0.1 * t, t) for t in np.linspace(0, 1, 41)]
    se._make_cos(ctx, "SMOKE_gapline", sc.surface_eval(S, uv)[0], uv, so)
    c = [o for o in bpy.data.objects if o.name.startswith("SMOKE_gapline") and "sc_cos" in o][0]
    pick([c])
    r, new = _new_surface(bpy.ops.surfcore.panel_gap, gap=5 * k,
                          center_radius=5 * k, length=10 * k)
    ok, info = r == {'FINISHED'} and len(new) == 5, f"{r} {[o.name for o in new]}"
    if ok:
        F = {o.name: st.surface_world(o.name) for o in new}
        fa = [X for n, X in F.items() if "flange A" in n][0]
        fb = [X for n, X in F.items() if "flange B" in n][0]
        gaps = [sc.surface_closest(fa, tuple(sc.surface_eval(fb, [(u, v)])[0][0]))[2] / k
                for u in (0.2, 0.5, 0.8) for v in (0.0, 1.0)]
        fil_b = [X for n, X in F.items() if "fillet B" in n][0]
        ends = [sc.surface_closest(S, tuple(sc.surface_eval(fil_b, [(u, 0.0)])[0][0]))[2] / k for u in (0.0, 1.0)]
        gaps += [5.0 + e for e in ends]          # the fillet's ends lie on the panel (its edges)
        fil = [X for n, X in F.items() if "fillet A" in n][0]
        p, nf = sc.surface_eval(fil, [(0.5, 0.0)])
        uu, vv, _d = sc.surface_closest(S, tuple(p[0]))
        ang = float(np.degrees(np.arccos(min(1.0, abs(float(np.dot(nf[0], sc.surface_eval(S, [(uu, vv)])[1][0])))))))
        ok = all(abs(g - 5) < 5e-3 for g in gaps) and ang < 0.01 and (fil[0], fil[1]) == (5, 5)             and "sc_trim" in so and all("sc_trim" in o for o in new if o.name.endswith(" B") and "fillet" not in o.name and "flange" not in o.name)
        info = f"gaps {[round(g, 4) for g in gaps]}, G1 {ang:.4f} deg, fillet {fil[0]}x{fil[1]}"
    check("Panel Gap: walls 5 mm apart, fillets G1 to the panel and ending on its edges, degree 5 x 5, the panel cut into two trimmed pieces", ok, info)
    # Closeout Flanges (Alias 2027 help, default off) and Create Flange per side (on): not compared in Alias
    if ok:
        pick([c])
        r2, new2 = _new_surface(bpy.ops.surfcore.panel_gap, gap=5 * k, center_radius=5 * k, length=10 * k,
                                closeout=True, trim=False)
        clo = [o for o in new2 if o.name.endswith("closeout")]
        ok2 = r2 == {'FINISHED'} and len(new2) == 5 and len(clo) == 1
        info2 = (r2, [o.name for o in new2])
        if ok2:
            fa = [st.surface_world(o.name) for o in new2 if "flange A" in o.name][0]
            fb = [st.surface_world(o.name) for o in new2 if "flange B" in o.name][0]
            C = st.surface_world(clo[0].name)
            ends = [np.array(sc.surface_eval(X, [(0.5, 1.0)])[0][0]) for X in (fa, fb)]
            dists = [sc.surface_closest(C, tuple(map(float, e)))[2] / k for e in ends]
            ok2 = max(dists) < 0.01
            info2 = (dists, C[0], C[1])
        pick([c])
        r3, new3 = _new_surface(bpy.ops.surfcore.panel_gap, gap=5 * k, center_radius=5 * k, length=10 * k,
                                flange_b=False, closeout=True, trim=False)
        ok2 = ok2 and r3 == {'FINISHED'} and len(new3) == 3 and not any("flange B" in o.name or "closeout" in o.name
                                                                         for o in new3)
        check("Panel Gap Closeout Flanges: a fifth surface through both flanges' bottom edges; Create Flange B off: "
              "no flange B and no closeout", ok2, (info2, [o.name for o in new3]))


def t_profile_blend():
    def quad(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A = quad("SMOKE_pb_floor", [(0, 0, 0), (0, 200, 0), (100, 0, 0), (100, 200, 0)])
    B = quad("SMOKE_pb_step", [(160, 0, 40), (180, 200, 40), (260, 0, 40), (280, 200, 40)])
    prof = mk("pb_prof", [(100, 100, 0), (125, 100, 5), (135, 100, 35), (170, 100, 40)])
    pick([A, B, prof])
    r, new = _new_surface(bpy.ops.surfcore.profile_blend)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        _u, _v, d = sc.surface_closest(F, tuple(c * k for c in (131.25, 100, 20)))
        rep = new[0].get("sc_report", "")
        ok = (F[0], F[1]) == (5, 3) and d / k < 0.05 and rep.count("G1") == 2
        info = f"deg {F[0]}x{F[1]}, through the profile within {d / k:.4f} mm, {rep}"
    check("Profile Blend: degree 5 x 3 through the (tangent-corrected) profile, G1 to both surfaces", ok, info)
    if new:
        # Alias 2027.1's Profile Blend on the same inputs (alias_check/PROFILE_BLEND_2027.md)
        x2 = [122.8035059, 123.8560097, 124.9354758, 126.0357124, 127.1529290, 128.2842691]
        x3 = [128.3772425, 130.9174606, 133.4204340, 135.8947044, 138.3455076, 140.7767889]
        y2 = [-0.0109002, 39.9946601, 79.9995109, 120.0037919, 160.0075999, 200.0110084]
        y3 = [0.0347692, 40.0169678, 80.0015325, 119.9878759, 159.9756600, 199.9646308]
        rows = [[(100, 40 * i, 0), (x2[i], y2[i], 0), (x3[i], y3[i], 40), (160 + 4 * i, 40 * i, 40)] for i in range(6)]
        AL = (5, 3, [0.0] * 6 + [1.0] * 6, [0.0] * 4 + [1.0] * 4, 6, 4, [tuple(c * k for c in p) for r in rows for p in r], None)
        F = st.surface_world(new[0].name)
        pts = sc.surface_eval(AL, [(u, v) for u in np.linspace(0, 1, 9) for v in np.linspace(0, 1, 9)])[0]
        worst = max(sc.surface_closest(F, tuple(map(float, p)))[2] for p in pts) / k
        check("Profile Blend as Alias: the blend lies on Alias' (tangent CVs turned into the tangent plane, length kept)",
              worst < 1e-3, f"largest distance {worst:.5f} mm")
        se = sys.modules[M + ".surfedit"]
        S = se.sworld(B)
        se.replace_surface(B, (*S[:6], [(x, y, z + 10 * k) for x, y, z in S[6]], S[7]))
        top = max(p[2] for p in st.surface_world(new[0].name)[6]) / k
        check("Profile Blend history: moving the second surface up 10 mm rebuilds the blend", abs(top - 50.0) < 1e-6, f"{top}")


def t_freeform_blend_alias():
    """Freeform Blend with its defaults (G1 / G1) on Alias 2027.1's test part (alias_check/FREEFORM_BLEND_2027.md):
    a floor whose edge bulges 15 mm (degree 3) and a step at z 40 with a slanted edge."""
    b = [0, 15, 15, 0]
    fpts = [(0, 400 + 200 * j / 3, 0) for j in range(4)] + [(100 + b[j], 400 + 200 * j / 3, 0) for j in range(4)]
    F = (1, 3, [0, 0, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 2, 4, [tuple(c * k for c in q) for q in fpts], None)
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
         [tuple(c * k for c in q) for q in [(160, 400, 40), (180, 600, 40), (260, 400, 40), (280, 600, 40)]], None)
    A = root.create_cage("SMOKE_ffb_floor", F, [ctx.collection])
    root.rebuild_display(A)
    B = root.create_cage("SMOKE_ffb_step", S, [ctx.collection])
    root.rebuild_display(B)
    pick([A, B])
    r, new = _new_surface(bpy.ops.surfcore.blend_surface)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        W = st.surface_world(new[0].name)
        y = [400 + 200 * j / 3 for j in range(4)]
        alias = [(100, y[0], 0), (124.0370085, y[0], 0), (135.9629915, y[0], 40), (160, y[0], 40),
                 (115, y[1], 0), (144.8753176, y[1], 0), (140.7039144, y[1], 40), (166.6666667, y[1], 40),
                 (115, y[2], 0), (147.0536179, y[2], 0), (145.4448374, y[2], 40), (173.3333333, y[2], 40),
                 (100, y[3], 0), (129.8142397, y[3], 0), (150.1857603, y[3], 40), (180, y[3], 40)]
        P = np.array(W[6]) / k
        worst = max(float(np.min(np.linalg.norm(P - np.array(q), axis=1))) for q in alias)
        rep = new[0].get("sc_report", "")
        ok = (sorted((W[0], W[1])) == [3, 3]) and len(P) == 16 and worst < 1e-4 and rep.count("G1") == 2
        info = f"deg {W[0]}x{W[1]}, {len(P)} CVs, largest CV distance to Alias' {worst:.6f} mm, {rep}"
    check("Freeform Blend as Alias: G1 / G1 by default, degree 3 x 3, tangent lengths a third of the chord at the ends, "
          "along the edge's control polygon between (Alias' CVs)", ok, info)


def t_fillet_curved_alias():
    """Alias 2027.1's default Surface Fillet (G1 Tangent, Center Radius 5) between the wall x = 200 and the
    floor curved along y (alias_check/FILLET_2027.md): one surface 5 x 5, 1 x 1 span, within 0.03 mm of Alias' (its
    CVs below); each end lies in the plane of the input edges (y = 0 / 300)."""
    ALIAS = [[[200.0, 300.0, 7.7588], [200.0, 300.0, 4.5149], [199.0601, 300.0264, 2.1742], [197.9094, 300.0465, 0.9673], [195.6737, 300.0, -0.0], [192.5641, 300.0, 0.0]], [[200.0, 241.6317, 25.0213], [200.0, 241.6157, 21.8859], [199.06, 241.6352, 19.6252], [197.9102, 241.66, 18.4569], [195.6742, 241.6465, 17.506], [192.5641, 241.6587, 17.5024]], [[200.0, 180.8878, 34.5846], [200.0, 180.8856, 31.5151], [199.0599, 180.9024, 29.3097], [197.9104, 180.9227, 28.1734], [195.6743, 180.9345, 27.2433], [192.5641, 180.955, 27.2447]], [[200.0, 119.1122, 34.5846], [200.0, 119.1144, 31.5151], [199.0599, 119.0976, 29.3097], [197.9104, 119.0773, 28.1734], [195.6743, 119.0655, 27.2433], [192.5641, 119.045, 27.2447]], [[200.0, 58.3683, 25.0213], [200.0, 58.3843, 21.8859], [199.06, 58.3648, 19.6252], [197.9102, 58.34, 18.4569], [195.6742, 58.3535, 17.506], [192.5641, 58.3413, 17.5024]], [[200.0, 0.0, 7.7588], [200.0, 0.0, 4.5149], [199.0601, -0.0264, 2.1742], [197.9094, -0.0465, 0.9673], [195.6737, 0.0, 0.0], [192.5641, 0.0, 0.0]]]
    K3, K1 = [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1]
    c1 = [(0, 0, 0), (0, 100, 30), (0, 200, 30), (0, 300, 0)]
    def cage(name, pts):
        ob = root.create_cage(name, (3, 1, K3, K1, 4, 2, [tuple(c * k for c in q) for q in pts], None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = cage("SMOKE_cf_floor", [q for p in c1 for q in (p, (300, p[1], p[2]))])
    wall = cage("SMOKE_cf_wall", [q for y in (0, 100, 200, 300) for q in ((200, y, 100), (200, y, -50))])
    pick([wall, floor])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
    if ok:
        F = st.surface_world(new[0].name)
        nu, nv = F[4], F[5]
        P = np.array(F[6]).reshape(nu, nv, 3) / k
        spans = (len(F[2]) - 2 * F[0] - 1, len(F[3]) - 2 * F[1] - 1)
        # the end rows: the CV rows whose y is (nearly) constant
        rows = (P[0], P[-1]) if np.ptp(P[0][:, 1]) < np.ptp(P[:, 0][:, 1]) else (P[:, 0], P[:, -1])
        off = max(min(abs(rw[:, 1]).max(), abs(rw[:, 1] - 300).max()) for rw in rows)
        lo, hi = P.reshape(-1, 3).min(0), P.reshape(-1, 3).max(0)
        B = [0.0] * 6 + [1.0] * 6
        A = (5, 5, B, B, 6, 6, [tuple(c * k for c in q) for row in ALIAS for q in row], None)
        uv = [(a, b) for a in np.linspace(0, 1, 11) for b in np.linspace(0, 1, 11)]
        dev = max(sc.surface_closest(F, tuple(q))[2] for q in sc.surface_eval(A, uv)[0]) / k
        info = f"degree {F[0]}x{F[1]}, spans {spans}, Alias' fillet up to {dev:.4f} mm from it, end CVs off their plane {off:.4f} mm"
        ok = (F[0], F[1]) == (5, 5) and spans == (1, 1) and abs(lo[0] - 192.5641) < 0.01 and dev < 0.03 \
            and off < 0.1
    check("Surface Fillet on the curved floor as Alias 2027.1: 1 x 1 span, within 0.03 mm of Alias' fillet, ends in the "
          "planes of the input edges", ok, info)


def t_duplicate_curve_trim_edge():
    """Duplicate Curve on a trimmed surface (Isoparm Auto): a click nearer to a trim edge than to a drawn isoparm
    duplicates that trim edge (a loop split at its corners; fitted within the Fit Tolerance), a closed trim loop
    without corners gives a closed curve, a click in the open area still the isoparm."""
    import math
    ce = sys.modules[M + ".curveedit"]
    pts = []
    for i in range(4):
        for j in range(4):
            z = 30.0 if (i in (1, 2) and j in (1, 2)) else 0.0
            pts.append((200.0 * i / 3 * k, 100.0 * j / 3 * k, z * k))
    K = [0, 0, 0, 0, 1, 1, 1, 1]
    so = root.create_cage("SMOKE_dct_surf", (3, 3, K, K, 4, 4, pts, None), [ctx.collection])
    outer = [(0, 0), (0.6, 0), (1, 0.4), (1, 1), (0, 1), (0, 0)]
    hole = [(0.3 + 0.15 * math.cos(a), 0.6 + 0.15 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 65)]
    so["sc_trim"] = json.dumps({"loops": [[list(q) for q in outer], [list(q) for q in hole]]})
    root.rebuild_display(so)
    S = root.surface_tuple(so, world=True)

    def run(uv):
        pick([so], where={so.name: tuple(sc.surface_eval(S, [uv])[0][0])})
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.curve_duplicate('EXEC_DEFAULT')
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        return (ce.world(new[0]), new[0].name) if r == {'FINISHED'} and len(new) == 1 else (None, f"{r} {len(new)}")

    c, name = run((0.82, 0.19))
    ok, info = c is not None, name
    if ok:
        a, b = (np.array(q) for q in sc.surface_eval(S, [(0.6, 0.0), (1.0, 0.4)])[0])
        ends = sorted([np.array(c[2][0]), np.array(c[2][-1])], key=lambda q: q[0])
        line = [tuple(a + (b - a) * s) for s in np.linspace(0, 1, 41)]
        uvl = [(0.6 + 0.4 * s, 0.4 * s) for s in np.linspace(0, 1, 41)]
        true = sc.surface_eval(S, uvl)[0]
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(q))[1]) - np.array(q))) for q in true) / k
        e = max(np.linalg.norm(ends[0] - a), np.linalg.norm(ends[1] - b)) / k
        ok = "trim edge" in name and c[0] == 3 and e < 1e-3 and dev <= 0.1
        info = f"{name}: degree {c[0]}, ends {e:.2e} mm from the corners, {dev:.4f} mm from the trim edge"
    check("Duplicate Curve of a trim edge (click near it): degree 3 between the trim's corners, within 0.1 mm", ok, info)
    c, name = run((0.3, 0.77))
    ok = c is not None and "trim edge" in name and np.linalg.norm(np.subtract(c[2][0], c[2][-1])) / k < 1e-3
    check("Duplicate Curve of a round trim hole: one closed curve", ok, name)
    c, name = run((0.5, 0.3))
    check("Duplicate Curve on a trimmed surface away from its trim edges: the isoparm", c is not None and " iso " in name, name)


def t_duplicate_curve_types():
    """Duplicate Curve's Duplicate Types on Alias 2027.1's trim-edge test (alias_check/DUPLICATE_CURVE_2027.md): a
    domed bicubic 200 x 300 mm trimmed by a circular fillet; Alias' trim curve (uv) is the sc_trim loop. Alias:
    No rebuild 2 spans, Reduce spans (1 mm) 1, Curvature 2 at 1 mm and 4 at 0.01 mm, Uniform knots (3 spans) the
    curve below."""
    ce = sys.modules[M + ".curveedit"]
    ka = [0.0, 0.7382131, 0.7382131, 0.7382131, 1.4728328, 1.4728328, 1.4728328, 2.1966215, 2.1966215, 2.1966215,
          2.9073813, 2.9073813, 2.9073813, 3.6218162, 3.6218162, 3.6218162, 4.3384351, 4.3384351, 4.3384351,
          5.0485633, 5.0485633, 5.0485633, 5.7521654, 5.7521654, 5.7521654, 8.6348353, 8.6348353, 8.6348353,
          11.635082, 11.635082, 11.635082, 17.401736, 17.401736, 17.401736, 21.0926159]
    cv = [(1.0, 0.5777856), (0.9921139, 0.5700878), (0.9874104, 0.5654982), (0.9795214, 0.5578034),
          (0.9727694, 0.5512176), (0.9658715, 0.5444889), (0.9591178, 0.5379049), (0.9524175, 0.531373),
          (0.945684, 0.5248127), (0.9389825, 0.5182821), (0.9323443, 0.5118131), (0.9258207, 0.5054546),
          (0.9191806, 0.4989876), (0.9125327, 0.492513), (0.9058849, 0.486043), (0.899237, 0.4795684),
          (0.8925576, 0.4730631), (0.8858849, 0.4665601), (0.8792047, 0.4600557), (0.8725243, 0.4535511),
          (0.8659911, 0.447196), (0.859309, 0.4406931), (0.8525836, 0.4341482), (0.8462927, 0.4280221),
          (0.8395705, 0.4214738), (0.8132262, 0.3958108), (0.7847946, 0.3681242), (0.7584698, 0.3424411),
          (0.7303581, 0.3150148), (0.7020696, 0.2873444), (0.6740369, 0.2598373), (0.6197943, 0.2066116),
          (0.5675721, 0.1550281), (0.5138763, 0.1012494), (0.4801251, 0.0674462), (0.447117, 0.0341061),
          (0.4136718, 0.0)]
    K = [ka[0]] * 4 + ka[1:-1] + [ka[-1]] * 4
    uvs = [tuple(q[:2]) for q in sc.curve_polyline((3, K, [(u, v, 0.0) for u, v in cv], None), 40)]
    loop = [(0.0, 0.0), (uvs[-1][0], 0.0)] + list(reversed(uvs))[1:-1] + [(1.0, uvs[0][1]), (1.0, 1.0), (0.0, 1.0),
                                                                        (0.0, 0.0)]
    pts = []
    for i in range(4):
        for j in range(4):
            z = 30.0 if (i in (1, 2) and j in (1, 2)) else 0.0
            pts.append((200.0 * i / 3 * k, 300.0 * j / 3 * k, z * k))
    KK = [0, 0, 0, 0, 1, 1, 1, 1]
    so = root.create_cage("SMOKE_dtt_surf", (3, 3, KK, KK, 4, 4, pts, None), [ctx.collection])
    so["sc_trim"] = json.dumps({"loops": [[list(map(float, q)) for q in loop]]})
    root.rebuild_display(so)
    S = root.surface_tuple(so, world=True)
    at = tuple(sc.surface_eval(S, [cv[18]])[0][0])

    def run(**kw):
        pick([so], where={so.name: at})
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.curve_duplicate('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        if r != {'FINISHED'} or len(new) != 1 or "trim edge" not in new[0].name:
            return None, f"{r} {[o.name for o in new]}"
        c = ce.world(new[0])
        return c, len(set(c[1])) - 1

    got = [run()[1], run(duplicate_type="REDUCE", tolerance=1.0 * k)[1],
           run(duplicate_type="CURVATURE", tolerance=1.0 * k)[1], run(duplicate_type="CURVATURE", tolerance=0.01 * k)[1]]
    check("Duplicate Curve types on a trim edge as Alias: No rebuild 2, Reduce spans 1, Curvature 2 / 4 spans",
          got == [2, 1, 2, 4], got)
    AU = [(82.73437, 0.0, 0.0), (95.327, 19.26166, 4.19901), (121.06454, 57.9003, 11.9813),
          (160.75112, 116.01194, 12.10243), (187.08349, 154.42285, 4.25588), (200.0, 173.33568, 0.0)]
    alias_u = (3, [0, 0, 0, 0, 1 / 3, 2 / 3, 1, 1, 1, 1], [tuple(np.array(q) * k) for q in AU], None)
    c, n = run(duplicate_type="UNIFORM", spans=3)
    d = ce.curve_deviation(alias_u, c, 60) / k if c is not None else None
    check("Duplicate Curve > Uniform knots (3 spans): within 0.03 mm of Alias' curve",
          c is not None and n == 3 and d < 0.03, f"{n} spans, {d if d is None else round(d, 4)} mm")


def t_duplicate_curve_alias():
    """Duplicate Curve on Alias 2027.1's test part (alias_check/DUPLICATE_CURVE_2027.md): a domed bicubic
    200 x 100 mm with a curve on surface; the curve on surface, the edge v = 1 and the isoparm v = 0.52018788."""
    from math import comb
    ce = sys.modules[M + ".curveedit"]
    se = sys.modules[M + ".surfedit"]
    ed = sys.modules[M + ".edges"]
    pts = []
    for i in range(4):
        for j in range(4):
            z = 30.0 if (i in (1, 2) and j in (1, 2)) else (10.0 if i in (1, 2) else 0.0)
            pts.append((200.0 * i / 3 * k, 100.0 * j / 3 * k, z * k))
    so = root.create_cage("SMOKE_dc_surf", (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None),
                          [ctx.collection])
    root.rebuild_display(so)
    bern = lambda n, t: np.array([comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)])
    C = np.array([(20, 20), (80, 80), (130, 20), (180, 70)], float)
    uv = [tuple(map(float, bern(3, t) @ C / np.array([200.0, 100.0]))) for t in np.linspace(0, 1, 201)]
    P3 = sc.surface_eval(se.sworld(so), uv)[0]
    cos = se._make_cos(ctx, "SMOKE_dc_cos", P3, uv, so)

    def run(obs, **kw):
        pick(obs)
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.curve_duplicate('EXEC_DEFAULT', **kw)
        return r, [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]

    r, new = run([cos])
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        c = ce.world(new[0])
        dense = sc.surface_eval(se.sworld(so), [tuple(map(float, bern(3, t) @ C / np.array([200.0, 100.0])))
                                                for t in np.linspace(0, 1, 801)])[0]
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(map(float, q)))[1]) - np.array(q)))
                  for q in dense) / k
        ok = c[0] == 3 and spans(c) == 4 and dev <= 0.1 and "sc_cos" not in new[0]
        info = f"degree {c[0]}, {spans(c)} spans (Alias 4), {dev:.4f} mm from the curve on surface (Alias 0.083)"
    check("Duplicate Curve of a curve on surface as Alias: a free curve, degree 3, 4 spans within 0.1 mm", ok, info)

    def cvs_match(new, want):
        if len(new) != 1:
            return False, f"{len(new)} curves"
        c = ce.world(new[0])
        got = [tuple(x / k for x in p) for p in c[2]]
        d = max(np.linalg.norm(np.array(g) - np.array(w)) for g, w in zip(got, want)) if len(got) == len(want) else 1e9
        return c[0] == 3 and len(got) == len(want) and d < 1e-4, f"degree {c[0]}, {len(got)} CVs, largest CV difference {d:.2e} mm"

    r, new = run([so], isoparm="V", parameter=0.52018788)
    ok, info = cvs_match(new, [(0, 52.018788, 0), (66.666667, 52.018788, 24.975547), (133.333333, 52.018788, 24.975547),
                               (200, 52.018788, 0)])
    check("Duplicate Curve of an isoparm as Alias: the exact isoparm (Alias' CVs)", ok, info)
    ed.set_picked(ctx.scene, [(so.name, "V1")])
    r, new = run([so])
    ed.set_picked(ctx.scene, [])
    ok, info = cvs_match(new, [(0, 100, 0), (66.666667, 100, 10), (133.333333, 100, 10), (200, 100, 0)])
    check("Duplicate Curve of a surface edge (Pick > Edge) as Alias: the exact edge (Alias' CVs)", ok, info)


def _sb_shells():
    """A 10 mm cube and a box (x 5..15, y and z 2..8) whose x = 5 face bulges to x = 3, as shells."""
    def stitch(obs):
        pick(obs)
        bpy.ops.surfcore.shell_stitch('EXEC_DEFAULT', keep_originals=False)

    def quad(name, P):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in p) for p in P], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    x0, x1 = 0, 10
    A = [quad("SMOKE_sbA_" + n, P) for n, P in {
        "xm": [(x0, x0, x0), (x0, x1, x0), (x0, x0, x1), (x0, x1, x1)],
        "xp": [(x1, x0, x0), (x1, x0, x1), (x1, x1, x0), (x1, x1, x1)],
        "ym": [(x0, x0, x0), (x0, x0, x1), (x1, x0, x0), (x1, x0, x1)],
        "yp": [(x0, x1, x0), (x1, x1, x0), (x0, x1, x1), (x1, x1, x1)],
        "zm": [(x0, x0, x0), (x1, x0, x0), (x0, x1, x0), (x1, x1, x0)],
        "zp": [(x0, x0, x1), (x0, x1, x1), (x1, x0, x1), (x1, x1, x1)]}.items()]
    stitch(A)
    b0, b1, y0, y1 = 5, 15, 2, 8
    B = [quad("SMOKE_sbB_" + n, P) for n, P in {
        "xp": [(b1, y0, y0), (b1, y0, y1), (b1, y1, y0), (b1, y1, y1)],
        "ym": [(b0, y0, y0), (b0, y0, y1), (b1, y0, y0), (b1, y0, y1)],
        "yp": [(b0, y1, y0), (b1, y1, y0), (b0, y1, y1), (b1, y1, y1)],
        "zm": [(b0, y0, y0), (b1, y0, y0), (b0, y1, y0), (b1, y1, y0)],
        "zp": [(b0, y0, y1), (b0, y1, y1), (b1, y0, y1), (b1, y1, y1)]}.items()]
    pts = [((b0 - (2.0 if i in (1, 2) and j in (1, 2) else 0.0)) * k, (y0 + 2 * j) * k, (y0 + 2 * i) * k)
           for i in range(4) for j in range(4)]
    ob = root.create_cage("SMOKE_sbB_xm", (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None),
                          [ctx.collection])
    root.rebuild_display(ob)
    B.append(ob)
    stitch(B)
    return A, B


def t_shell_iges_brep():
    """IGES export of shells as B-rep (Shells as B-rep): a closed shell becomes a manifold solid 186 around a
    shell 514 of faces 510 with shared edges (504) and vertices (502); importing the file gives the same
    shells back, faces turned outwards (volumes positive and as before)."""
    import tempfile
    me = sys.modules[M + ".measure"]
    seen = {o.name for o in bpy.data.objects}
    seen_c = {c.name for c in bpy.data.collections}
    out = os.path.join(tempfile.gettempdir(), "surfcore_smoke_brep.igs")

    def vol(obs):
        ctx.view_layer.update()
        return sum(me._mesh_area_volume(root.display_child(o))[1] for o in obs) / k ** 3
    try:
        A, B = _sb_shells()
        va, vb = vol(A), vol(B)
        pick(A + B)
        r = bpy.ops.surfcore.export_iges('EXEC_DEFAULT', filepath=out, scope="SELECTED", shells=True)
        types = {}
        lines = open(out, encoding="ascii").read().splitlines()
        dl = [ln for ln in lines if len(ln) >= 73 and ln[72] == "D"]
        for a in dl[0::2]:
            t = int(a[:8])
            types[t] = types.get(t, 0) + 1
        el = [int(x) for ln in lines if len(ln) >= 73 and ln[72] == "P" and ln.startswith("504,")
              for x in ln[:64].split(",")[1:2]]
        ok_file = (r == {'FINISHED'} and types.get(186) == 2 and types.get(514) == 2 and types.get(510) == 12
                   and types.get(502) == 2 and types.get(504) == 2 and types.get(144, 0) == 0 and sorted(el) == [12, 12])
        check("IGES export, Shells as B-rep: two closed shells as solids 186 / shells 514 with 12 faces 510, "
              "12 shared edges each, no trimmed surfaces 144", ok_file, f"{r} {types} edges {el}")
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in seen_c]:
            bpy.data.collections.remove(c)
        seen2 = {o.name for o in bpy.data.objects}
        r2 = bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=out)
        new = [o for o in bpy.data.objects if o.name not in seen2 and root.is_surface(o)]
        shells = {}
        for o in new:
            shells.setdefault(o.get("sc_shell"), []).append(o)
        sizes = sorted(len(v) for n, v in shells.items() if n)
        vols = sorted(round(vol(v), 3) for n, v in shells.items() if n)
        want = sorted([round(abs(va), 3), round(abs(vb), 3)])
        check("IGES import of the B-rep: two shells of six surfaces, faces outwards (volumes as before)",
              r2 == {'FINISHED'} and sizes == [6, 6] and len(vols) == 2       # display meshes: 1e-4 apart
              and all(abs(a - b) <= 1e-4 * abs(b) for a, b in zip(vols, want)) and None not in shells,
              f"{r2} shells {sizes}, volumes {vols} (want {want})")
    finally:
        if os.path.exists(out):
            os.remove(out)
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in seen_c]:
            bpy.data.collections.remove(c)


def t_shell_boolean():
    me = sys.modules[M + ".measure"]

    def vol(obs):
        ctx.view_layer.update()
        return sum(me._mesh_area_volume(root.display_child(o))[1] for o in obs) / k ** 3
    got = {}
    for op in ("UNION", "INTERSECT", "SUBTRACT"):
        A, B = _sb_shells()
        vb = vol(B)
        pick([A[0], B[0]])
        r = bpy.ops.surfcore.shell_boolean('EXEC_DEFAULT', op=op, keep_originals=False)
        res = [o for o in ctx.selected_objects if "sc_surface" in o]
        got[op] = (r == {'FINISHED'}, round(vol(res), 3), round(vb, 3))
        for o in res:
            d = root.display_child(o)
            if d:
                bpy.data.objects.remove(d)
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name.startswith("shell") and not c.objects]:
            bpy.data.collections.remove(c)
    vb = got["UNION"][2]
    want = {"UNION": 1180.0, "INTERSECT": vb - 180.0, "SUBTRACT": 1000.0 - (vb - 180.0)}
    ok = all(got[o][0] and abs(got[o][1] - want[o]) < 0.01 for o in want)
    check("Shell Union / Intersect / Subtract of a cube and a bulged box: volumes exact (1180, B - 180, 1000 - (B - 180))",
          ok, f"{got}")


def _cube_shell(prefix, a, b):
    """A cube from a to b (mm) on every axis, six bilinear faces stitched into a shell (keep originals off)."""
    def quad(name, P):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in p) for p in P], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    x0, x1 = a, b
    F = [quad(prefix + n, P) for n, P in {
        "xm": [(x0, x0, x0), (x0, x1, x0), (x0, x0, x1), (x0, x1, x1)],
        "xp": [(x1, x0, x0), (x1, x0, x1), (x1, x1, x0), (x1, x1, x1)],
        "ym": [(x0, x0, x0), (x0, x0, x1), (x1, x0, x0), (x1, x0, x1)],
        "yp": [(x0, x1, x0), (x1, x1, x0), (x0, x1, x1), (x1, x1, x1)],
        "zm": [(x0, x0, x0), (x1, x0, x0), (x0, x1, x0), (x1, x1, x0)],
        "zp": [(x0, x0, x1), (x0, x1, x1), (x1, x0, x1), (x1, x1, x1)]}.items()]
    pick(F)
    bpy.ops.surfcore.shell_stitch('EXEC_DEFAULT', keep_originals=False)
    return F


def t_shell_boolean_alias():
    """Shell Union / Intersect / Subtract as Alias 2027.1 (alias_check/SHELL_BOOLEAN_2027.md): two 10 mm cubes (0..10,
    5..15) give 1875 / 125 / 875 mm^3; Keep Originals (Alias default on) leaves both shells as they were and the result
    is a new shell named as a copy of the first (shell#2), picked."""
    me = sys.modules[M + ".measure"]
    seen = {o.name for o in bpy.data.objects}
    seen_c = {c.name for c in bpy.data.collections}

    def vol(obs):
        ctx.view_layer.update()
        return sum(me._mesh_area_volume(root.display_child(o))[1] for o in obs) / k ** 3
    got = {}
    try:
        A = _cube_shell("SMOKE_sbcA_", 0, 10)
        B = _cube_shell("SMOKE_sbcB_", 5, 15)
        sa, sb = A[0]["sc_shell"], B[0]["sc_shell"]
        for op in ("UNION", "INTERSECT", "SUBTRACT"):
            exp = sys.modules[M + ".shellbool"]._copy_coll_name(sa)
            pick([A[0], B[0]])
            r = bpy.ops.surfcore.shell_boolean('EXEC_DEFAULT', op=op)
            res = [o for o in ctx.selected_objects if "sc_surface" in o]
            names = {o.get("sc_shell") for o in res}
            same = (all(o.get("sc_shell") == sa for o in A) and all(o.get("sc_shell") == sb for o in B)
                    and len(bpy.data.collections[sa].objects) == len(bpy.data.collections[sb].objects) == 12
                    and abs(vol(A) - 1000) < 1e-3 and abs(vol(B) - 1000) < 1e-3)
            got[op] = (r == {'FINISHED'}, round(vol(res), 4), names == {exp}, same)
            for o in res:
                d = root.display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
            c = bpy.data.collections.get(exp)
            if c is not None and not c.objects:
                bpy.data.collections.remove(c)
        want = {"UNION": 1875.0, "INTERSECT": 125.0, "SUBTRACT": 875.0}
        check("Shell Union / Intersect / Subtract as Alias: two cubes 1875 / 125 / 875 mm^3, the shells kept, the "
              "result a new shell named as a copy of the first (shell#N)", all(got[o][0] and abs(got[o][1] - want[o]) < 1e-3 and got[o][2] and got[o][3]
                                                for o in want), f"{got}")
    finally:
        for o in [o for o in bpy.data.objects if o.name not in seen and o.get("sc_display")]:
            bpy.data.objects.remove(o)
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in seen_c]:
            bpy.data.collections.remove(c)


def t_shell_boolean_pole():
    """A sphere whose axis lies in a face of the cube (the cut runs through both poles)."""
    me = sys.modules[M + ".measure"]
    A, _B = _sb_shells()
    for o in _B:
        d = root.display_child(o)
        if d:
            bpy.data.objects.remove(d)
        bpy.data.objects.remove(o)
    for c in [c for c in bpy.data.collections if c.name.startswith("shell") and not c.objects]:
        bpy.data.collections.remove(c)
    old = tuple(ctx.scene.cursor.location)
    ctx.scene.cursor.location = (10 * k, 5 * k, 5 * k)
    seen = {o.name for o in bpy.data.objects}
    bpy.ops.surfcore.primitive('EXEC_DEFAULT', kind="SPHERE", size=4 * k)
    ctx.scene.cursor.location = old
    sph = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
    coll = bpy.data.collections.new("shell")
    ctx.scene.collection.children.link(coll)
    for o in sph:
        o.name = "SMOKE_sphere"
        o["sc_shell"] = coll.name
    ctx.view_layer.update()
    vs = sum(me._mesh_area_volume(root.display_child(o))[1] for o in sph) / k ** 3
    pick([A[0], sph[0]])
    r = bpy.ops.surfcore.shell_boolean('EXEC_DEFAULT', op="UNION", keep_originals=False)
    res = [o for o in ctx.selected_objects if "sc_surface" in o]
    ctx.view_layer.update()
    v = sum(me._mesh_area_volume(root.display_child(o))[1] for o in res) / k ** 3
    for o in res:
        d = root.display_child(o)
        if d:
            bpy.data.objects.remove(d)
        bpy.data.objects.remove(o)
    for c in [c for c in bpy.data.collections if c.name.startswith("shell") and not c.objects]:
        bpy.data.collections.remove(c)
    check("Shell Union of a cube and a sphere cut through its poles: volume 1000 + half the sphere",
          r == {'FINISHED'} and abs(v - (1000 + vs / 2)) < 1.2, f"{v:.3f} vs {1000 + vs / 2:.3f}")


def t_profile_blend_two():
    def quad(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A = quad("SMOKE_pb2_floor", [(0, 0, 0), (0, 200, 0), (100, 0, 0), (100, 200, 0)])
    B = quad("SMOKE_pb2_step", [(160, 0, 40), (180, 200, 40), (260, 0, 40), (280, 200, 40)])
    Q1 = [(100, 20, 0), (110, 20, 0), (150, 20, 40), (162, 20, 40)]
    Q2 = [(100, 180, 0), (140, 180, 0), (138, 180, 40), (178, 180, 40)]
    p1, p2 = mk("pb2_prof1", Q1), mk("pb2_prof2", Q2)
    pick([A, B, p1, p2])
    r, new = _new_surface(bpy.ops.surfcore.profile_blend)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        d = []
        for Q in (Q1, Q2):
            Q = np.array(Q, float)
            mid = (Q[0] + 3 * Q[1] + 3 * Q[2] + Q[3]) / 8
            d.append(sc.surface_closest(F, tuple(mid * k))[2] / k)
        spans = len(set(F[2])) - 1
        ok = max(d) < 0.01 and spans <= 2 and new[0].get("sc_report", "").count("G1") == 2
        info = f"through the profiles within {[round(x, 4) for x in d]} mm, {spans} span(s) along"
    check("Profile Blend with two profiles: through both, G1, few spans along", ok, info)


def t_fillet_flange_alias():
    """Fillet Flange as Alias 2027.1 (alias_check/FILLET_FLANGE_2027.md): flat 200 mm plate, curve on surface at
    x = 100 along +y; the first CV row (x, z) of Fillet_srf and the flange's far end for seven option sets; a doubly
    curved plate with Alias' own curve on surface (first row, surface within 0.1 mm); the operator with history."""
    ff = sys.modules[M + ".fflange"]
    se = sys.modules[M + ".surfedit"]
    pts = [(200 * i / 3 * k, 200 * j / 3 * k, 0.0) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    line = (1, [0.0, 0.0, 1.0, 1.0], [(100 * k, 0.0, 0.0), (100 * k, 200 * k, 0.0)], None)
    cases = [
        ("defaults", dict(), [(110, 0), (106.85841, 0), (103.70968, 1.2337), (101.2337, 3.70968), (100, 6.85841), (100, 10)], (100, 20)),
        ("G1 Circular r 15, 60 deg, length 20", dict(radius=15, sweep=60, length=20), [(122.990381, 0), (119.848788, 0), (116.705842, 0.822467), (113.854547, 2.468663), (111.570796, 4.779301), (110, 7.5)], (100, 24.820508)),
        ("G1 Tangent 60 deg Fillet Only", dict(continuity="G1_TANGENT", sweep=60, length=20, shift="FILLET"), [(106.43101, 0), (104.43357, 0), (102.961964, 0.396718), (102.078091, 0.907023), (100.99872, 1.983111), (100, 3.712945)], (90, 21.033453)),
        ("G1 Tangent 90 deg Off", dict(continuity="G1_TANGENT", length=20, shift="OFF"), [(107.435942, 0), (104.326287, 0), (102.090561, 0.939913), (100.939913, 2.090561), (100, 4.326287), (100, 7.435942)], (100, 27.435942)),
        ("G2 Curvature 60 deg Off", dict(continuity="G2_CURVATURE", sweep=60, length=20, shift="OFF"), [(112.702766, 0), (109.456317, 0), (107.021479, 0), (105.615726, .811612), (104.398307, 2.920243), (102.775082, 5.731751)], (92.775082, 23.052259)),
        ("G2 Fillet Flip", dict(continuity="G2_CURVATURE", sweep=60, length=20, shift="OFF", fillet_flip=True), [(87.297234, 0), (90.543683, 0), (92.978521, 0), (94.384274, .811612), (95.601693, 2.920243), (97.224918, 5.731751)], (107.224918, 23.052259)),
        ("G2 Wall Flip", dict(continuity="G2_CURVATURE", sweep=60, length=20, shift="OFF", wall_flip=True), [(112.702766, 0), (109.456317, 0), (107.021479, 0), (105.615726, -.811612), (104.398307, -2.920243), (102.775082, -5.731751)], (92.775082, -23.052259)),
    ]
    errs = []
    for name, o, want, fend in cases:
        o = dict(o)
        for key in ("radius", "length"):
            if key in o:
                o[key] *= k
        o.setdefault("radius", 10 * k), o.setdefault("center_radius", 5 * k), o.setdefault("length", 10 * k)
        r = ff.fillet_flange(sc, S, line, o, 0.01 * k)
        F, Fl = r["fillet"], r["flange"]
        C = np.array(F[6]).reshape(F[4], F[5], 3) / k
        G = np.array(Fl[6]).reshape(Fl[4], Fl[5], 3) / k
        e = max(float(np.abs(C[i][:, [0, 2]] - np.array(want, float)).max()) for i in range(F[4]))
        e = max(e, float(np.abs(G[:, 1][:, [0, 2]] - np.array(fend, float)).max()))
        errs.append((name, F[4], round(e, 7)))
    check("Fillet Flange as Alias on a flat plate: 7 option sets (G1 Circular / G1 Tangent / G2 Curvature, shift Off / "
          "Fillet Only / Flange+Fillet, both flips), every CV row and the flange's end within 1e-5 mm, 1 span",
          all(n == 6 and e < 1e-5 for _n, n, e in errs), errs)
    # doubly curved plate, Alias' curve on surface (uv cubic, 7 pieces); Alias: first row, 2 spans 0.08 mm from exact
    ZX, ZY = [0, 18, 18, 0], [0, 6, -6, 0]
    S2 = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
          [(200 * i / 3 * k, 200 * j / 3 * k, (ZX[i] + ZY[j]) * k) for i in range(4) for j in range(4)], None)
    kc = [-20.408716060555413, -17.849684491936376, -17.849684491936376, -17.849684491936376, -15.301247489278557, -15.301247489278557, -15.301247489278557, -12.778855143888135, -12.778855143888135, -12.778855143888135, -10.302193498523804, -10.302193498523804, -10.302193498523804, -7.758452686450062, -7.758452686450062, -7.758452686450062, -5.210621100029054, -5.210621100029054, -5.210621100029054, -0.0]
    kc = [kc[0]] * 3 + kc + [kc[-1]] * 3
    uvc = (3, kc, [(a, b, 0.0) for a, b in [[0.481861, 0.0], [0.469585, 0.041024], [0.463309, 0.082668], [0.461801, 0.12537], [0.460298, 0.167895], [0.463565, 0.21028], [0.469547, 0.252291], [0.475468, 0.293872], [0.484113, 0.33548], [0.493526, 0.376361], [0.502769, 0.416501], [0.513514, 0.459083], [0.523041, 0.499152], [0.532827, 0.540307], [0.542035, 0.581645], [0.549192, 0.623369], [0.556361, 0.665161], [0.561448, 0.707197], [0.563006, 0.749634], [0.56619, 0.836423], [0.554305, 0.918688], [0.522312, 1.0]]], None)
    uv = [sc.curve_eval(uvc, float(t), 0)[0][:2] for t in np.linspace(kc[3], kc[-4], 1501)]
    crv = sc.curve_fit([tuple(p) for p in sc.surface_eval(S2, [tuple(map(float, q)) for q in uv])[0]], 3, 60)
    r = ff.fillet_flange(sc, S2, crv, {"radius": 10 * k, "length": 10 * k}, 0.01 * k)
    F = r["fillet"]
    C = np.array(F[6]).reshape(F[4], F[5], 3) / k
    AC = np.array([[[105.704964, 2.77638, 13.695626], [102.694756, 1.877784, 13.667763], [99.696646, 0.875592, 14.869204], [97.36222, -0.036434, 17.314526], [96.228445, -0.648508, 20.441254], [96.276667, -0.907117, 23.571813]], [[100.044503, 21.702416, 15.346256], [96.822824, 21.510344, 15.378635], [93.594057, 21.276918, 16.64577], [91.055422, 21.043423, 19.149216], [89.790857, 20.863567, 22.313129], [89.791441, 20.759375, 25.457177]], [[101.214512, 61.83966, 16.007914], [98.126215, 63.015429, 16.033932], [95.034924, 64.25238, 17.294685], [92.60902, 65.296463, 19.793167], [91.406512, 65.907518, 22.954673], [91.416752, 66.05651, 26.098833]], [[116.44621, 99.189378, 13.790502], [113.628567, 100.069044, 13.765292], [110.85919, 101.03365, 14.968815], [108.748238, 101.893404, 17.415029], [107.781273, 102.450544, 20.541254], [107.920478, 102.661762, 23.670258]], [[127.433287, 139.013497, 9.505327], [124.134601, 139.676626, 9.811231], [120.919668, 140.402208, 11.349069], [118.503004, 141.047152, 14.06122], [117.440494, 141.463109, 17.323831], [117.672848, 141.618303, 20.459199]], [[121.7858, 180.806098, 11.195174], [118.669146, 180.169881, 11.375434], [115.617824, 179.48492, 12.788615], [113.306825, 178.888572, 15.404272], [112.267728, 178.518009, 18.620748], [112.452119, 178.397561, 21.759305]], [[114.934809, 200.0, 13.198885], [111.995552, 198.890936, 13.217591], [109.099126, 197.668856, 14.464085], [106.881973, 196.573009, 16.942853], [105.854086, 195.855463, 20.083726], [105.980156, 195.574085, 23.210152]]])
    e0 = float(np.abs(C[0] - AC[0]).max())
    ku = [0.0] + [x / [0.0, 0.0, 0.0, 0.0, 0.0, 10.016841791703136, 20.033683583406273, 20.033683583406273, 20.033683583406273, 20.033683583406273, 20.033683583406273][-1] for x in [0.0, 0.0, 0.0, 0.0, 0.0, 10.016841791703136, 20.033683583406273, 20.033683583406273, 20.033683583406273, 20.033683583406273, 20.033683583406273]] + [1.0]
    AS = (5, 5, ku, [0.0] * 6 + [1.0] * 6, len(AC), 6, [tuple(p * k) for row in AC for p in row], None)
    P = sc.surface_eval(AS, [(u, v) for u in np.linspace(0, 1, 21) for v in np.linspace(0, 1, 5)])[0]
    dmax = max(sc.surface_closest(F, tuple(map(float, p)))[2] for p in P) / k
    check("Fillet Flange as Alias on a doubly curved plate: first section within 0.005 mm, Alias' surface within "
          "0.1 mm (its 2 spans lie 0.08 mm from the exact sections)", e0 < 5e-3 and dmax < 0.1, (round(e0, 5), round(dmax, 4), r["spans"]))
    # the operator: two surfaces and the contact curve on surface; history follows the plate
    so = root.create_cage("SMOKE_ffplate", S, [ctx.collection])
    root.rebuild_display(so)
    uvl = [(0.5, t) for t in np.linspace(0, 1, 21)]
    se._make_cos(ctx, "SMOKE_ffline", sc.surface_eval(S, uvl)[0], uvl, so)
    c = [o for o in bpy.data.objects if o.name.startswith("SMOKE_ffline") and "sc_cos" in o][0]
    pick([c])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.fillet_flange('EXEC_DEFAULT', radius=10 * k, length=10 * k)
    new = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
    surfs = [o for o in new if "sc_surface" in o]
    coss = [o for o in new if "sc_cos" in o]
    ok = r == {'FINISHED'} and len(surfs) == 2 and len(coss) == 1
    info = (r, [o.name for o in new])
    if ok:
        fil = [o for o in surfs if o.name.startswith("Fillet_srf")][0]
        C = np.array(st.surface_world(fil.name)[6]).reshape(6, 6, 3) / k
        ok = float(np.abs(C[0][:, [0, 2]] - np.array(cases[0][2], float)).max()) < 1e-5
        So = se.sworld(so)
        se.replace_surface(so, (*So[:6], [(x, y, z + 5 * k) for x, y, z in So[6]], So[7]))
        z = np.vstack([np.array(st.surface_world(o.name)[6]) for o in surfs])[:, 2] / k
        ok = ok and abs(z.min() - 5) < 1e-4 and abs(z.max() - 25) < 1e-4
        info = (round(float(z.min()), 5), round(float(z.max()), 5))
    check("Fillet Flange operator: Fillet_srf, Flange_srf and the contact curve on surface; history: the plate 5 mm "
          "higher moves both up 5 mm", ok, info)


def t_fillet_flange_wall_alias():
    """Fillet Flange Wall Angle / Draft and the shift fallback as Alias 2027.1 (alias_check/FILLET_FLANGE_2027.md,
    2026-12-14; Alias' plate had its normal along -z, mirrored here): first CV, fillet end and flange end (x, z)."""
    ff = sys.modules[M + ".fflange"]
    pts = [(200 * i / 3 * k, 200 * j / 3 * k, 0.0) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    line = (1, [0.0, 0.0, 1.0, 1.0], [(100 * k, 0.0, 0.0), (100 * k, 200 * k, 0.0)], None)
    cases = [
        ("Normal 20, 90", dict(wall_angle=20), (107.002075, 0), (97.002075, 10), (97.002075, 20)),
        ("Normal 40, 90", dict(wall_angle=40), (104.663077, 0), (94.663077, 10), (94.663077, 20)),
        ("Normal 20, 60, length 20", dict(wall_angle=20, sweep=60, length=20), (110.536253, 0), (101.875999, 5), (91.875999, 22.320508)),
        ("Normal 0, 60, length 1", dict(sweep=60, length=1), (109.160254, 0), (100.5, 5), (100, 5.866025)),
        ("Normal 20, 60, Fillet Only", dict(wall_angle=20, sweep=60, length=20, shift="FILLET"), (106.840403, 0), (98.180149, 5), (88.180149, 22.320508)),
        ("Normal 0, 120 (falls back to Off)", dict(sweep=120), (110, 0), (101.339746, 15), (106.339746, 23.660254)),
        ("Normal -20, 60, length 20", dict(wall_angle=-20, sweep=60, length=20), (126.784255, 0), (118.124001, 5), (108.124001, 22.320508)),
        ("Draft Z 20, 60, length 20", dict(wall_type="DRAFT", draft_angle=20, draft_vector="Z", sweep=60, length=20), (110.536253, 0), (101.875999, 5), (91.875999, 22.320508)),
        ("Parting line, draft 10", dict(flange_type="PARTING", parting_angle=10), (111.584558, 0), (101.736481, 8.263519), (100, 18.111597)),
    ]
    errs = []
    for name, o, a, b, c in cases:
        o = dict(o)
        o["length"] = o.get("length", 10) * k
        o["radius"] = 10 * k
        r = ff.fillet_flange(sc, S, line, o, 0.01 * k)
        F, Fl = r["fillet"], r["flange"]
        C = np.array(F[6]).reshape(F[4], F[5], 3) / k
        G = np.array(Fl[6]).reshape(Fl[4], Fl[5], 3) / k
        got = np.array([C[0][0][[0, 2]], C[0][-1][[0, 2]], G[0][1][[0, 2]]])
        errs.append((name, round(float(np.abs(got - np.array([a, b, c], float)).max()), 6)))
    # Parting line on a plate tilted 20 degrees about the curve (Alias' coordinates): the flange along Z tilted by
    # the draft (sweep 60 there), its end on the wall along the normal
    ta = math.tan(math.radians(20))
    St = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
          [(80 * i / 3 * k, (-310 - 80 * j / 3) * k, (80 * i / 3 - 40) * ta * k) for i in range(4) for j in range(4)], None)
    lt = (1, [0.0, 0.0, 1.0, 1.0], [(40 * k, -310 * k, 0.0), (40 * k, -390 * k, 0.0)], None)
    r = ff.fillet_flange(sc, St, lt, {"radius": 10 * k, "length": 10 * k, "flange_type": "PARTING",
                                       "parting_angle": 10}, 0.01 * k)
    C = np.array(r["fillet"][6]).reshape(r["fillet"][4], r["fillet"][5], 3) / k
    G = np.array(r["flange"][6]).reshape(r["flange"][4], r["flange"][5], 3) / k
    got = np.array([C[0][0][[0, 2]], C[0][-1][[0, 2]], G[0][1][[0, 2]]])
    want = np.array([(52.83644, 4.672082), (46.408564, -2.988363), (44.672082, -12.83644)])
    errs.append(("Parting line, tilted plate", round(float(np.abs(got - want).max()), 6)))
    check("Fillet Flange Wall Angle / Draft and Parting line as Alias (10 cases: the ball touching the tilted wall, "
          "the fillet's or the flange's end on it, the fallback to Off when the section would cross it, the flange "
          "along Z tilted by the draft) within 2e-5 mm", all(e < 2e-5 for _n, e in errs), errs)


def t_tube_flange_parting_range_alias():
    """Tube Flange Parting line and Range as Alias 2027.1 (alias_check/TUBE_FLANGE_2027.md, 2026-12-14): a plate
    tilted 20 degrees about the curve (Alias' coordinates), the tube's end and the flange's end (x, z)."""
    ff = sys.modules[M + ".fflange"]
    ta = math.tan(math.radians(20))
    St = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
          [(80 * i / 3 * k, (-310 - 80 * j / 3) * k, (80 * i / 3 - 40) * ta * k) for i in range(4) for j in range(4)], None)
    lt = (1, [0.0, 0.0, 1.0, 1.0], [(40 * k, -310 * k, 0.0), (40 * k, -390 * k, 0.0)], None)
    cases = [("Sweep angle 90", None, (34.023275, -12.817128), (37.443477, -22.214054), (-310, -390)),
             ("Parting line, draft 0", {"flange_type": "PARTING", "parting_angle": 0.0}, (33.420201, -9.396927), (33.420202, -19.396927), (-310, -390)),
             ("Parting line, draft 10", {"flange_type": "PARTING", "parting_angle": 10.0}, (33.572124, -7.660445), (31.835642, -17.508522), (-310, -390)),
             ("Range 0.25 .. 0.6", {"range": True, "range_start": 0.25, "range_end": 0.6}, (34.023275, -12.817128), (37.443477, -22.214054), (-330, -358))]
    errs = []
    for name, extra, te, fe, ys in cases:
        r = ff.tube_flange(sc, St, lt, 10 * k, 90.0, 10 * k, True, False, 1.0, 0.01 * k, None, extra)
        C = np.array(r["fillet"][6]).reshape(r["fillet"][4], r["fillet"][5], 3) / k
        G = np.array(r["flange"][6]).reshape(r["flange"][4], r["flange"][5], 3) / k
        e = max(float(np.abs(C[0][0][[0, 2]] - np.array([40, 0])).max()), float(np.abs(C[0][-1][[0, 2]] - np.array(te)).max()),
                float(np.abs(G[0][1][[0, 2]] - np.array(fe)).max()), abs(float(C[0][0][1]) - ys[0]), abs(float(C[-1][0][1]) - ys[1]))
        errs.append((name, round(e, 6)))
    check("Tube Flange Parting line (the flange along Z tilted by the draft) and Range as Alias, 4 cases within 2e-5 mm",
          all(e < 2e-5 for _n, e in errs), errs)


def t_fillet_flange_explicit_alias():
    """Fillet Flange Explicit Control as Alias 2027.1 (alias_check/FILLET_FLANGE_2027.md) on the doubly curved
    plate: V Degree 3 sections are the cubic arc (arms 4/3 tan(22.5 deg) r to 1e-6 mm; first row within 0.005 mm
    as the degree-5 test, the curve being refitted), V Degree 6 within 0.005 mm of Alias' CVs; spans along are halved from one (U 3 with Max Spans 3: breaks 1/4, 1/2; Max 4: quarters; U 5: Alias' 2)."""
    ff = sys.modules[M + ".fflange"]
    ZX, ZY = [0, 18, 18, 0], [0, 6, -6, 0]
    S2 = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
          [(200 * i / 3 * k, 200 * j / 3 * k, (ZX[i] + ZY[j]) * k) for i in range(4) for j in range(4)], None)
    kc = [-20.408716060555413, -17.849684491936376, -17.849684491936376, -17.849684491936376, -15.301247489278557, -15.301247489278557, -15.301247489278557, -12.778855143888135, -12.778855143888135, -12.778855143888135, -10.302193498523804, -10.302193498523804, -10.302193498523804, -7.758452686450062, -7.758452686450062, -7.758452686450062, -5.210621100029054, -5.210621100029054, -5.210621100029054, -0.0]
    kc = [kc[0]] * 3 + kc + [kc[-1]] * 3
    uvc = (3, kc, [(a, b, 0.0) for a, b in [[0.481861, 0.0], [0.469585, 0.041024], [0.463309, 0.082668], [0.461801, 0.12537], [0.460298, 0.167895], [0.463565, 0.21028], [0.469547, 0.252291], [0.475468, 0.293872], [0.484113, 0.33548], [0.493526, 0.376361], [0.502769, 0.416501], [0.513514, 0.459083], [0.523041, 0.499152], [0.532827, 0.540307], [0.542035, 0.581645], [0.549192, 0.623369], [0.556361, 0.665161], [0.561448, 0.707197], [0.563006, 0.749634], [0.56619, 0.836423], [0.554305, 0.918688], [0.522312, 1.0]]], None)
    uv = [sc.curve_eval(uvc, float(t), 0)[0][:2] for t in np.linspace(kc[3], kc[-4], 1501)]
    crv = sc.curve_fit([tuple(p) for p in sc.surface_eval(S2, [tuple(map(float, q)) for q in uv])[0]], 3, 60)
    base = {"radius": 10 * k, "length": 10 * k, "explicit": True}
    A3 = np.array([[105.704964, 2.77638, 13.695626], [100.413087, 1.196669, 13.646643], [96.191895, -0.452489, 18.068362], [96.276667, -0.907117, 23.571813]])
    A6 = np.array([[105.704964, 2.77638, 13.695626], [103.196457, 2.02755, 13.672407], [100.699589, 1.210722, 14.468756], [98.527967, 0.419409, 16.088782], [96.984332, -0.240652, 18.359113], [96.236482, -0.69161, 20.963014], [96.276667, -0.907117, 23.571813]])
    got = {}
    for name, o in (("v3", dict(u_degree=3, v_degree=3, max_spans=3)), ("v6", dict(u_degree=5, v_degree=6, max_spans=1)),
                    ("m4", dict(u_degree=3, v_degree=5, max_spans=4)), ("u5", dict(u_degree=5, v_degree=5, max_spans=100))):
        r = ff.fillet_flange(sc, S2, crv, {**base, **o}, 0.01 * k)
        F = r["fillet"]
        got[name] = (F, np.array(F[6]).reshape(F[4], F[5], 3)[0] / k, sorted(set(round(x, 9) for x in F[2]))[1:-1])
    e3 = float(np.abs(got["v3"][1] - A3).max())
    e6 = float(np.abs(got["v6"][1] - A6).max())
    F3 = got["v3"][0]
    R3 = got["v3"][1]
    ka = 4.0 / 3.0 * math.tan(math.pi / 8) * 10
    earm = max(abs(np.linalg.norm(R3[1] - R3[0]) - ka), abs(np.linalg.norm(R3[3] - R3[2]) - ka))
    ok = (F3[0] == 3 and F3[1] == 3 and got["v3"][2] == [0.25, 0.5] and got["m4"][2] == [0.25, 0.5, 0.75]
          and got["v6"][0][1] == 6 and got["v6"][2] == [] and got["u5"][2] == [0.5] and e3 < 5e-3 and e6 < 5e-3 and earm < 1e-6)
    check("Fillet Flange Explicit Control as Alias: cubic and degree-6 sections, spans halved from the left "
          "(Max Spans 3 / 4), degree 5 along gives Alias' 2 spans", ok,
          (round(e3, 5), round(e6, 5), earm, got["v3"][2], got["m4"][2], got["u5"][2], F3[:2], got["v6"][0][:2]))


def t_tube_flange_alias():
    """Tube Flange as Alias 2027.1 (alias_check/TUBE_FLANGE_2027.md): flat plate, curve on surface x = 100 (+y): the
    tube's CV rows and the flange; the doubly curved plate with Alias' curve on surface (first row, Tube Flip, the
    surface within 0.1 mm); the operator."""
    ff = sys.modules[M + ".fflange"]
    se = sys.modules[M + ".surfedit"]
    pts = [(200 * i / 3 * k, 200 * j / 3 * k, 0.0) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    line = (1, [0.0, 0.0, 1.0, 1.0], [(100 * k, 0.0, 0.0), (100 * k, 200 * k, 0.0)], None)
    want = [(100, 0), (96.858407, 0), (93.709679, 1.233701), (91.233701, 3.709679), (90, 6.858407), (90, 10)]
    r = ff.tube_flange(sc, S, line, 10 * k, 90.0, 10 * k, True, False, 1.0, 0.01 * k)
    C = np.array(r["fillet"][6]).reshape(r["fillet"][4], 6, 3) / k
    G = np.array(r["flange"][6]).reshape(r["flange"][4], 2, 3) / k
    e = max(float(np.abs(C[i][:, [0, 2]] - np.array(want, float)).max()) for i in range(len(C)))
    e = max(e, float(np.abs(G[:, 1][:, [0, 2]] - (90, 20)).max()))
    check("Tube Flange as Alias on a flat plate: tube rows (Alias' degree-5 arc from the curve toward n x t) and the "
          "flange within 1e-5 mm, 1 span", e < 1e-5 and len(C) == 6, round(e, 7))
    ZX, ZY = [0, 18, 18, 0], [0, 6, -6, 0]
    S2 = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
          [(200 * i / 3 * k, 200 * j / 3 * k, (ZX[i] + ZY[j]) * k) for i in range(4) for j in range(4)], None)
    kc = [-20.408716060555413, -17.849684491936376, -17.849684491936376, -17.849684491936376, -15.301247489278557, -15.301247489278557, -15.301247489278557, -12.778855143888135, -12.778855143888135, -12.778855143888135, -10.302193498523804, -10.302193498523804, -10.302193498523804, -7.758452686450062, -7.758452686450062, -7.758452686450062, -5.210621100029054, -5.210621100029054, -5.210621100029054, -0.0]
    kc = [kc[0]] * 3 + kc + [kc[-1]] * 3
    uvc = (3, kc, [(a, b, 0.0) for a, b in [[0.481861, 0.0], [0.469585, 0.041024], [0.463309, 0.082668], [0.461801, 0.12537], [0.460298, 0.167895], [0.463565, 0.21028], [0.469547, 0.252291], [0.475468, 0.293872], [0.484113, 0.33548], [0.493526, 0.376361], [0.502769, 0.416501], [0.513514, 0.459083], [0.523041, 0.499152], [0.532827, 0.540307], [0.542035, 0.581645], [0.549192, 0.623369], [0.556361, 0.665161], [0.561448, 0.707197], [0.563006, 0.749634], [0.56619, 0.836423], [0.554305, 0.918688], [0.522312, 1.0]]], None)
    uv = [sc.curve_eval(uvc, float(t), 0)[0][:2] for t in np.linspace(kc[3], kc[-4], 1501)]
    crv = sc.curve_fit([tuple(p) for p in sc.surface_eval(S2, [tuple(map(float, q)) for q in uv])[0]], 3, 60)
    r = ff.tube_flange(sc, S2, crv, 10 * k, 90.0, 10 * k, True, False, 1.0, 0.01 * k)
    Fs = r["fillet"]
    C = np.array(Fs[6]).reshape(Fs[4], 6, 3) / k
    AC = np.array([[[96.372205, 0.0, 13.482233], [93.361698, -0.8913, 13.372528], [90.332318, -1.895206, 14.491249], [87.935498, -2.819595, 16.870681], [86.722559, -3.45184, 19.963504], [86.691912, -3.733431, 23.092301]], [[90.539748, 19.491158, 15.179308], [87.334813, 19.249644, 15.125663], [84.09116, 18.961157, 16.306171], [81.502164, 18.677643, 18.741004], [80.16335, 18.464317, 21.8701], [80.083293, 18.346101, 25.013117]], [[90.731043, 61.902413, 16.015285], [87.598142, 62.997539, 15.963473], [84.427198, 64.156621, 17.146009], [81.895999, 65.143084, 19.582726], [80.586775, 65.73002, 22.713126], [80.508018, 65.886544, 25.856745]], [[106.071899, 99.059571, 14.062137], [103.283123, 99.963407, 13.950003], [100.508195, 100.951293, 15.067313], [98.350786, 101.8282, 17.446844], [97.307145, 102.392421, 20.541253], [97.358538, 102.601234, 23.672571]], [[118.247302, 139.624, 10.05242], [114.928387, 140.304129, 10.281686], [111.66277, 141.04679, 11.744759], [109.169137, 141.705214, 14.400622], [108.021074, 142.127949, 17.63837], [108.175995, 142.283244, 20.77896]], [[111.909104, 181.074057, 11.680059], [108.793331, 180.407716, 11.774914], [105.710052, 179.691589, 13.103945], [103.333839, 179.069547, 15.655195], [102.211273, 178.684672, 18.841825], [102.312038, 178.561749, 21.984065]], [[104.462496, 200.0, 13.473116], [101.537553, 198.85557, 13.405359], [98.620769, 197.597963, 14.566095], [96.345249, 196.47408, 16.978527], [95.234409, 195.742439, 20.087746], [95.272106, 195.460854, 23.216467]]])
    e0 = float(np.abs(C[0] - AC[0]).max())
    e1 = float(np.abs(C[-1] - AC[-1]).max())
    ku = [0.0] + [x / [0.0, 0.0, 0.0, 0.0, 0.0, 10.177646147151002, 20.355292294302004, 20.355292294302004, 20.355292294302004, 20.355292294302004, 20.355292294302004][-1] for x in [0.0, 0.0, 0.0, 0.0, 0.0, 10.177646147151002, 20.355292294302004, 20.355292294302004, 20.355292294302004, 20.355292294302004, 20.355292294302004]] + [1.0]
    AS = (5, 5, ku, [0.0] * 6 + [1.0] * 6, len(AC), 6, [tuple(p * k) for row in AC for p in row], None)
    P = sc.surface_eval(AS, [(u, v) for u in np.linspace(0, 1, 21) for v in np.linspace(0, 1, 5)])[0]
    dmax = max(sc.surface_closest(Fs, tuple(map(float, p)))[2] for p in P) / k
    # Explicit Control (Alias 2027.1, 2026-12-09): U 3 / V 3 gives Alias' cubic section; Max Spans 3: breaks 1/4, 1/2
    rx = ff.tube_flange(sc, S2, crv, 10 * k, 90.0, 10 * k, True, False, 1.0, 0.01 * k,
                        {"explicit": True, "u_degree": 3, "v_degree": 3, "max_spans": 3})
    Fx = rx["fillet"]
    X0 = np.array(Fx[6]).reshape(Fx[4], Fx[5], 3)[0] / k
    AX = np.array([[96.372205, 0.0, 13.482233], [91.079803, -1.566885, 13.289374], [86.745788, -3.238399, 17.591948], [86.691912, -3.733431, 23.092301]])
    ka = 4.0 / 3.0 * math.tan(math.pi / 8) * 10
    ex = float(np.abs(X0 - AX).max())
    earm = max(abs(np.linalg.norm(X0[1] - X0[0]) - ka), abs(np.linalg.norm(X0[3] - X0[2]) - ka))
    brk = sorted(set(round(x, 9) for x in Fx[2]))[1:-1]
    check("Tube Flange Explicit Control as Alias: U 3 / V 3 cubic section (arms exact, first row within 0.005 mm), "
          "Max Spans 3 breaks 1/4 and 1/2", Fx[:2] == (3, 3) and brk == [0.25, 0.5] and ex < 5e-3 and earm < 1e-6
          and rx["flange"][0] == 3, (Fx[:2], brk, round(ex, 5), earm))
    rf = ff.tube_flange(sc, S2, crv, 10 * k, 90.0, 10 * k, True, True, 1.0, 0.01 * k)
    Cf = np.array(rf["fillet"][6]).reshape(rf["fillet"][4], 6, 3) / k
    ef = float(np.abs(Cf[0] - np.array([[96.37221, 0.0, 13.48223], [93.3617, -0.8913, 13.37253], [90.35639, -1.67404, 12.0339], [88.00788, -2.15457, 9.48154], [86.85637, -2.22235, 6.30256], [86.88701, -1.94076, 3.17376]])).max())
    check("Tube Flange as Alias on a doubly curved plate: first and last sections within 0.005 mm, Tube Flip's first "
          "section too, Alias' surface (2 spans, about 0.1 mm from the exact sections) within 0.12 mm", max(e0, e1, ef) < 5e-3 and dmax < 0.12,
          (round(e0, 5), round(e1, 5), round(ef, 5), round(dmax, 4), r["spans"]))
    c1 = [(0, 0, 0), (0, 100 * k, 30 * k), (0, 200 * k, 30 * k), (0, 300 * k, 0)]
    Sf = (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2, [(x + dx, y, z) for (x, y, z) in c1 for dx in (0, 300 * k)], None)
    ce = (3, [0, 0, 0, 0, 1, 1, 1, 1], c1, None)
    side = st._tube_side(sc, ce, Sf)
    re_ = ff.tube_flange(sc, Sf, ce, 10 * k, 90.0, 10 * k, True, False, side, 0.01 * k)
    P = np.vstack([np.array(re_["fillet"][6]), np.array(re_["flange"][6])]) / k
    lo, hi = P.min(axis=0), P.max(axis=0)
    check("Tube Flange on a surface edge (Alias 2027.0.1, alias_check/TUBE_FLANGE_2027.md): outward, 1 span, box "
          "(-10, 0, -19.1565) .. (0, 300, 27.2466) within 0.02 mm",
          side < 0 and re_["spans"] == 1 and np.allclose(lo, (-10, 0, -19.1565), atol=2e-3)
          and np.allclose(hi, (0, 300, 27.2466), atol=0.02), (side, re_["spans"], lo.round(4).tolist(), hi.round(4).tolist()))
    so = root.create_cage("SMOKE_tfplate", S, [ctx.collection])
    root.rebuild_display(so)
    uvl = [(0.5, t) for t in np.linspace(0, 1, 21)]
    se._make_cos(ctx, "SMOKE_tfline", sc.surface_eval(S, uvl)[0], uvl, so)
    c = [o for o in bpy.data.objects if o.name.startswith("SMOKE_tfline") and "sc_cos" in o][0]
    pick([c, so])
    r, new = _new_surface(bpy.ops.surfcore.tube_flange, radius=10 * k, length=10 * k)
    ok, info = r == {'FINISHED'} and len(new) == 2, (r, [o.name for o in new])
    if ok:
        P = np.vstack([np.array(st.surface_world(o.name)[6]) for o in new]) / k
        lo, hi = P.min(axis=0), P.max(axis=0)
        ok = np.allclose(lo, (90, 0, 0), atol=1e-5) and np.allclose(hi, (100, 200, 20), atol=1e-5)
        info = (lo.round(5).tolist(), hi.round(5).tolist())
    check("Tube Flange operator: tube and flange as Alias, box (90, 0, 0) .. (100, 200, 20)", ok, info)


# Alias 2027.1 Ball Corner in a 105-degree corner (wall A turned 15 degrees about the corner line), three 10 mm
# fillets, Edge Ratio 0.7 (alias_check/BALL_CORNER_2027.md): U knots and the 9 x 6 CVs (U0 the top)
BALL_CORNER_105_ALIAS = ([0, 0, 0, 0, 0, 0, 0.2332, 0.49546, 0.79161, 1, 1, 1, 1, 1, 1], [
    [201.98598, 192.58823, 10.0], [201.30839, 195.11699, 10.0], [199.80444, 197.42548, 10.0], [197.56383, 199.14477, 10.0], [194.94474, 199.99999, 10.0], [192.32677, 200.0, 10.0],
    [201.98598, 192.58823, 9.18206], [201.30839, 195.11699, 9.18206], [199.80444, 197.42548, 9.18216], [197.56383, 199.14477, 9.1822], [194.94474, 199.99999, 9.1823], [192.32677, 200.0, 9.1823],
    [201.81645, 192.54923, 7.45748], [201.17279, 194.9514, 7.45748], [199.75806, 197.32309, 7.45638], [197.46626, 199.05894, 7.45542], [194.82, 199.82564, 7.45431], [192.33291, 199.82564, 7.45431],
    [201.03, 191.98239, 4.71489], [200.46578, 194.08807, 4.71489], [199.21835, 196.5808, 4.71641], [196.87417, 198.32504, 4.71775], [194.17201, 198.91987, 4.71928], [191.98861, 198.91987, 4.71928],
    [199.35046, 189.82282, 2.11361], [198.7643, 192.01041, 2.11361], [197.64506, 194.47722, 2.113], [195.2333, 196.23588, 2.11246], [192.61354, 196.74138, 2.11184], [190.34008, 196.74138, 2.11184],
    [197.39627, 187.23842, 0.67063], [196.7701, 189.57533, 0.67063], [195.76861, 191.98431, 0.67052], [193.29266, 193.75037, 0.67043], [190.77975, 194.17804, 0.67032], [188.34418, 194.17804, 0.67032],
    [195.74229, 185.14698, 0.10762], [195.10162, 187.53799, 0.10762], [194.21237, 189.92881, 0.10774], [191.69792, 191.69668, 0.10784], [189.25392, 192.04516, 0.10796], [186.75656, 192.04516, 0.10796],
    [194.60745, 183.79737, 0.0], [193.97407, 186.16117, -0.0], [193.1746, 188.56554, 0.0], [190.6397, 190.32618, -0.0], [188.21855, 190.59787, 0.0], [185.74531, 190.59787, 0.0],
    [194.13847, 183.23852, 0.0], [193.50788, 185.59191, 0.0], [192.72979, 187.9711, 0.0], [190.18191, 189.74314, 0.0], [187.79084, 190.0, 0.0], [185.32673, 190.0, 0.0]])


# Alias 2027.1 Ball Corner with fillets of 10 (floor - wall A), 15 (floor - wall B) and 10 mm (walls), Edge Ratio 0.7
# (alias_check/BALL_CORNER_2027.md): knots U, V and the 10 x 10 CVs (U0 the top, from wall A)
BALL_CORNER_MIXED_ALIAS = ([0, 0, 0, 0, 0, 0, 0.25832, 0.38929, 0.52027, 0.81711, 1, 1, 1, 1, 1, 1], [0, 0, 0, 0, 0, 0, 0.1995, 0.41417, 0.64972, 0.85301, 1, 1, 1, 1, 1, 1], [
    [200.0, 190.0, 10.0], [200.0, 190.66578, 10.0], [199.88689, 192.04116, 10.00242], [199.32282, 194.19673, 10.22252], [197.88727, 196.53675, 11.48082],
    [195.77606, 198.4168, 13.21445], [193.56774, 199.52257, 14.48908], [191.65702, 199.92832, 14.93229], [190.49012, 200.0, 15.0], [190.0, 200.0, 15.0],
    [200.0, 190.0, 8.92839], [200.0, 190.66578, 8.92839], [199.88689, 192.04116, 8.9135], [199.32282, 194.19673, 9.1076], [197.88727, 196.53675, 10.31931],
    [195.77606, 198.4168, 12.00181], [193.56774, 199.52257, 13.23232], [191.65702, 199.92832, 13.65638], [190.49012, 200.0, 13.71133], [190.0, 200.0, 13.71133],
    [199.79274, 190.03329, 7.29781], [199.79274, 190.40427, 7.29781], [199.68846, 191.84947, 7.29461], [199.15199, 194.02202, 7.4906], [197.74271, 196.36935, 8.61616],
    [195.64756, 198.25458, 10.17189], [193.45071, 199.3472, 11.31361], [191.56049, 199.72954, 11.71599], [190.38624, 199.79408, 11.77781], [190.00439, 199.79408, 11.77781],
    [199.00327, 189.35622, 5.22099], [199.00327, 189.40815, 5.22099], [198.94154, 190.93542, 5.238], [198.48978, 193.15162, 5.42718], [197.17474, 195.54864, 6.42637],
    [195.16835, 197.49463, 7.79895], [193.03619, 198.61731, 8.80727], [191.20137, 199.00638, 9.16592], [190.03048, 199.08882, 9.22548], [189.83068, 199.08882, 9.22548],
    [197.35577, 187.28762, 2.9124], [197.35577, 187.3294, 2.9124], [197.34706, 188.8549, 2.86689], [197.00792, 191.05252, 2.94667], [195.82104, 193.47335, 3.65022],
    [193.93997, 195.48657, 4.63902], [191.9113, 196.64698, 5.36212], [190.18181, 197.0481, 5.59539], [189.05803, 197.16105, 5.61344], [188.98871, 197.16105, 5.61344],
    [195.06912, 184.18738, 1.18074], [195.06912, 184.44419, 1.18074], [195.07098, 185.78643, 1.11138], [194.79261, 187.80245, 1.08603], [193.67261, 190.1093, 1.43838],
    [191.85392, 192.07576, 1.95372], [189.90359, 193.19086, 2.3182], [188.30204, 193.54567, 2.3864], [187.29158, 193.65929, 2.34344], [187.09641, 193.65929, 2.34344],
    [193.27281, 181.71582, 0.4166], [193.27281, 182.17768, 0.4166], [193.26593, 183.36812, 0.33628], [193.01012, 185.21251, 0.27281], [191.91275, 187.37801, 0.43139],
    [190.11252, 189.2398, 0.6836], [188.20135, 190.26334, 0.85708], [186.68369, 190.53688, 0.86309], [185.75822, 190.61959, 0.8158], [185.4283, 190.61959, 0.8158],
    [191.72855, 179.7234, 0.07499], [191.72855, 180.2292, 0.07499], [191.71992, 181.30823, 0.03207], [191.48896, 183.01121, -0.01216], [190.41584, 185.04666, 0.03921],
    [188.63585, 186.80031, 0.12923], [186.75466, 187.72864, 0.18794], [185.29318, 187.91597, 0.17535], [184.41627, 187.95935, 0.14608], [184.03951, 187.95935, 0.14608],
    [190.47699, 178.16828, 0.0], [190.47699, 178.65003, 0.0], [190.47433, 179.66166, -0.0], [190.2717, 181.26159, 0.0], [189.22684, 183.19307, -0.0],
    [187.47275, 184.85526, 0.0], [185.61716, 185.70148, -0.0], [184.18993, 185.80981, 0.0], [183.33542, 185.8167, -0.0], [182.9797, 185.8167, -0.0],
    [190.0, 177.57554, 0.0], [190.0, 178.04818, 0.0], [189.9983, 179.03558, 0.0], [189.80315, 180.59197, 0.0], [188.76782, 182.48583, 0.0],
    [187.00937, 184.09844, 0.0], [185.15584, 184.89954, 0.0], [183.75936, 184.99572, 0.0], [182.92344, 185.0, 0.0], [182.57538, 185.0, 0.0]])


BALL_CORNER_ALIAS = {0.7: ([0, 0, 0, 0, 0, 0, 0.23319754088634895, 0.4954626744700931, 0.7916136546228024, 1, 1, 1, 1, 1, 1], [
    [190.00004, 200.0, 10.0], [193.1413, 199.99999, 10.0], [196.28688, 198.77045, 10.0], [198.77045, 196.28688, 10.0], [199.99999, 193.1413, 10.0], [200.0, 190.00004, 10.0],
    [190.00004, 200.0, 9.18206], [193.1413, 199.99999, 9.18206], [196.28688, 198.77045, 9.18216], [198.77045, 196.28688, 9.1822], [199.99999, 193.1413, 9.1823], [200.0, 190.00004, 9.1823],
    [190.00625, 199.82615, 7.45748], [193.00454, 199.82615, 7.45748], [196.14295, 198.65496, 7.45638], [198.65532, 196.14383, 7.45542], [199.82564, 193.00407, 7.45431], [199.82564, 190.00618, 7.45431],
    [189.66227, 198.91979, 4.71489], [192.29151, 198.91979, 4.71489], [195.4243, 197.92257, 4.71641], [197.92436, 195.42611, 4.71775], [198.91987, 192.29119, 4.71928], [198.91987, 189.66188, 4.71928],
    [188.01098, 196.73854, 2.11361], [190.57558, 196.73854, 2.11361], [193.48729, 195.91659, 2.113], [195.92044, 193.49102, 2.11246], [196.74138, 190.57666, 2.11184], [196.74138, 188.01335, 2.11184],
    [186.02043, 194.18205, 0.67063], [188.56445, 194.18205, 0.67063], [191.21146, 193.54847, 0.67052], [193.55093, 191.21529, 0.67043], [194.17804, 188.55924, 0.67032], [194.17804, 186.01745, 0.67032],
    [184.42834, 192.04312, 0.10762], [186.88182, 192.04312, 0.10762], [189.34625, 191.59547, 0.10774], [191.60127, 189.35193, 0.10784], [192.04516, 186.88062, 0.10796], [192.04516, 184.42983, 0.10796],
    [183.41843, 190.59765, 0.0], [185.74471, 190.59765, 0.0], [188.11044, 190.29402, 0.0], [190.29977, 188.1165, 0.0], [190.59787, 185.74157, 0.0], [190.59787, 183.41858, 0.0],
    [183.0, 190.0, 0.0], [185.27456, 190.0, 0.0], [187.5838, 189.74806, 0.0], [189.7537, 187.58979, 0.0], [190.0, 185.27103, 0.0], [190.0, 183.0, 0.0]]),
    0.4: ([0, 0, 0, 0, 0, 0, 0.3238479224490146, 0.703377031952597, 1, 1, 1, 1, 1, 1], [
    [190.000014, 200.0, 10.0], [193.141284, 199.999996, 10.0], [196.286874, 198.770455, 10.0], [198.770455, 196.286874, 10.0], [199.999996, 193.141284, 10.0], [200.0, 190.000014, 10.0],
    [190.00002, 200.0, 8.946753], [193.141284, 199.999998, 8.946753], [196.286874, 198.770455, 8.946787], [198.770455, 196.286874, 8.946804], [199.999998, 193.141284, 8.946838], [200.0, 190.00002, 8.946838],
    [190.006794, 199.69822, 6.665973], [192.965225, 199.69822, 6.665973], [195.955923, 198.420233, 6.665905], [198.420563, 195.956588, 6.665846], [199.698145, 192.965074, 6.665778], [199.698145, 190.006776, 6.665778],
    [189.612239, 198.348211, 3.556028], [192.17763, 198.348211, 3.556028], [194.873947, 197.174953, 3.5562], [197.17599, 194.87527, 3.556351], [198.348534, 192.177233, 3.556523], [198.348534, 189.612362, 3.556523],
    [188.434796, 195.78182, 1.29887], [190.680403, 195.78182, 1.29887], [192.891192, 194.87804, 1.298697], [194.879193, 192.89307, 1.298545], [195.781346, 190.67863, 1.298372], [195.781346, 188.43458, 1.298372],
    [187.177459, 192.937979, 0.23352], [189.021315, 192.937979, 0.23352], [190.743368, 192.376318, 0.233535], [192.378135, 190.745757, 0.233548], [192.937797, 189.018701, 0.233564], [192.937797, 187.177392, 0.233564],
    [186.357826, 190.894381, 0.0], [187.829086, 190.894381, 0.0], [189.233465, 190.60116, 0.0], [190.603479, 189.23618, 0.0], [190.89438, 187.825853, 0.0], [190.89438, 186.357825, 0.0],
    [186.0, 190.0, 0.0], [187.307307, 190.0, 0.0], [188.587872, 189.853431, 0.0], [189.855709, 188.590617, 0.0], [190.0, 187.303757, 0.0], [190.0, 186.0, 0.0]])}


def t_ball_corner_alias():
    """Ball Corner as Alias 2027.1 (alias_check/BALL_CORNER_2027.md): three 10 mm circular fillets in a box corner
    (floor, wall A at x 200, wall B at y 200, trimmed as Alias' automatic trim), then Ball Corner with the fillets
    and the floor as primary, Edge Ratio 0.7 and 0.4: Alias' surface within 0.06 mm, its 4th edge's ends exact,
    tangent within 0.1 deg; the two floor fillets and the floor trimmed (the corner piece cut away). Also covers
    the third fillet between the two trimmed walls (v0.212.0: a cut through a loop corner, a station on the trim
    boundary)."""
    imp = sys.modules[M + ".importing"]

    def plate(name, f):
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
        ob = root.create_cage("SMOKE_bc_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    for ratio in (0.7, 0.4):
        floor = plate("floor", lambda a, b: (80 + 120 * a, 80 + 120 * b, 0))
        wa = plate("wallA", lambda a, b: (200, 80 + 120 * b, 120 * a))
        wb = plate("wallB", lambda a, b: (80 + 120 * a, 200, 120 * b))
        F = []
        for a, b in ((floor, wa), (floor, wb), (wa, wb)):
            pick([a, b])
            r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k, trim=True)
            F += new
        if len(F) != 3:
            check(f"Ball Corner Alias (ratio {ratio}): the three fillets", False, f"{len(F)} fillets")
            continue
        pick([F[1], F[0], F[2], floor])
        r, new = _new_surface(bpy.ops.surfcore.ball_corner, start_ratio=ratio)
        ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
        if ok:
            B = st.surface_world(new[0].name)
            kn, cv = BALL_CORNER_ALIAS[ratio]
            A = (5, 5, kn, [0] * 6 + [1] * 6, len(cv) // 6, 6, [tuple(c * k for c in p) for p in cv], None)
            uv = [(a, b) for a in np.linspace(0, 1, 15) for b in np.linspace(0, 1, 15)]
            d = max(sc.surface_closest(B, tuple(map(float, p)))[2] / k for p in sc.surface_eval(A, uv)[0])
            P = np.array(B[6]).reshape(B[4], B[5], 3) / k
            ends = np.array([P[-1, 0], P[-1, -1]])
            want = np.array([[190 - 10 * ratio, 190, 0], [190, 190 - 10 * ratio, 0]])
            rep = new[0].get("sc_report", "")
            ang = float(rep.split("within ")[1].split(" deg")[0]) if "within" in rep else 99.0
            cut = []
            for o, pin, pout in ((F[0], (197.07, 150, 2.93), (197.07, 199, 2.93)),
                                 (F[1], (150, 197.07, 2.93), (189.5, 197.07, 2.93)), (floor, (150, 150, 0), (189, 189, 0))):
                S = st.surface_world(o.name)
                L = [[tuple(q[:2]) for q in lp] for lp in json.loads(o["sc_trim"])["loops"]] if "sc_trim" in o else None
                cut.append(L is not None and imp._inside(sc.surface_closest(S, tuple(c * k for c in pin))[:2], L)
                           and not imp._inside(sc.surface_closest(S, tuple(c * k for c in pout))[:2], L))
            ok = d < 0.06 and np.allclose(ends, want, atol=1e-3) and ang <= 0.1 and all(cut) and B[0] == B[1] == 5
            info = f"Alias -> Surfcore {d:.4f} mm, 4th edge ends {ends.round(4).tolist()}, {rep}, trims {cut}"
        check(f"Ball Corner as Alias 2027.1, Edge Ratio {ratio}: one degree 5 x 5 surface within 0.06 mm of Alias', "
              "tangent within 0.1 deg, the fillets and the floor trimmed", ok, info)


def t_ball_corner_mixed_alias():
    """Ball Corner as Alias 2027.1 with fillets of different radii (10 mm floor - wall A, 15 mm floor - wall B, 10 mm
    between the walls; alias_check/BALL_CORNER_2027.md): the fillets run as far as either input's trimmed region
    reaches (the wall fillet from z 10, the 15 mm one to x 200, as Alias); the top edge runs on the wall fillet
    from z 10 to z 15, the 4th edge's ends 0.7 x 10.607 mm from the contact lines' corner; Alias' surface within
    0.15 mm, tangent within 0.1 deg; the wall fillet trimmed below the top edge."""
    imp = sys.modules[M + ".importing"]

    def plate(name, f):
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
        ob = root.create_cage("SMOKE_bcm_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    floor = plate("floor", lambda a, b: (80 + 120 * a, 80 + 120 * b, 0))
    wa = plate("wallA", lambda a, b: (200, 80 + 120 * b, 120 * a))
    wb = plate("wallB", lambda a, b: (80 + 120 * a, 200, 120 * b))
    F = []
    for (a, b), rad in (((floor, wa), 10), ((floor, wb), 15), ((wa, wb), 10)):
        pick([a, b])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=rad * k, trim=True)
        F += new
    if len(F) != 3:
        check("Ball Corner Alias, mixed radii: the three fillets", False, f"{len(F)} fillets")
        return
    box = [np.array(st.surface_world(f.name)[6]) / k for f in F]
    ext = (round(float(box[1][:, 0].max()), 3), round(float(box[2][:, 2].min()), 3))
    check("Surface Fillet between trimmed surfaces runs as far as either trimmed region reaches (Alias 2027.1): the "
          "15 mm floor - wall B fillet to x 200, the wall fillet from z 10", ext == (200.0, 10.0), ext)
    pick([F[1], F[0], F[2], floor])
    r, new = _new_surface(bpy.ops.surfcore.ball_corner)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
    if ok:
        B = st.surface_world(new[0].name)
        ku, kv, cv = BALL_CORNER_MIXED_ALIAS
        A = (5, 5, ku, kv, 10, 10, [tuple(c * k for c in p) for p in cv], None)
        uv = [(a, b) for a in np.linspace(0, 1, 15) for b in np.linspace(0, 1, 15)]
        d = max(sc.surface_closest(B, tuple(map(float, p)))[2] / k for p in sc.surface_eval(A, uv)[0])
        P = np.array(B[6]).reshape(B[4], B[5], 3) / k
        corners = sorted(tuple(np.round(q, 3)) for q in (P[0, 0], P[0, -1], P[-1, 0], P[-1, -1]))
        want = sorted([(190.0, 200.0, 15.0), (200.0, 190.0, 10.0), (182.575, 185.0, 0.0), (190.0, 177.575, 0.0)])
        rep = new[0].get("sc_report", "")
        ang = float(rep.split("within ")[1].split(" deg")[0]) if "within" in rep else 99.0
        S3 = st.surface_world(F[2].name)
        L = [[tuple(q[:2]) for q in lp] for lp in json.loads(F[2]["sc_trim"])["loops"]] if "sc_trim" in F[2] else None
        probe = []
        for q in ((199.0, 194.0, 10.3), (195.0, 195.0, 60.0)):     # below the top edge, well above it
            v = np.array(q[:2]) - 190.0
            p = np.concatenate([190.0 + 10.0 * v / np.linalg.norm(v), [q[2]]])
            probe.append(L is not None and imp._inside(sc.surface_closest(S3, tuple(float(c) * k for c in p))[:2], L))
        ok = (d < 0.15 and corners == want and ang <= 0.1 and probe == [False, True] and B[0] == B[1] == 5
              and all("sc_trim" in o for o in (F[0], F[1], floor)))
        info = f"Alias -> Surfcore {d:.4f} mm, corners {corners}, {rep}, wall fillet below / above kept {probe}"
    check("Ball Corner as Alias 2027.1, fillets of 10 / 15 / 10 mm: the top edge on the wall fillet from z 10 to 15, "
          "the 4th edge 7.425 mm from the corner, within 0.15 mm of Alias', tangent within 0.1 deg, the wall fillet "
          "trimmed", ok, info)


def t_ball_corner_105_alias():
    """Ball Corner as Alias 2027.1 in a 105-degree corner (wall A turned 15 degrees about the corner line, the
    floor running on past wall B's end, so the floor - wall B fillet has a slanted end and askew isoparms; Ball
    Corner takes its sections square to the contact line): within 0.06 mm of Alias, the 4th edge's ends 7 mm from
    the contact lines' corner, tangent within 0.1 deg, the fillets and the floor trimmed."""
    imp = sys.modules[M + ".importing"]
    s15, c15 = math.sin(math.radians(15)), math.cos(math.radians(15))

    def plate(name, f):
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
        ob = root.create_cage("SMOKE_bc105_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    floor = plate("floor", lambda a, b: (80 + 160 * a, 80 + 120 * b, 0))
    wa = plate("wallA", lambda a, b: (200 + 120 * (1 - b) * s15, 200 - 120 * (1 - b) * c15, 120 * a))
    wb = plate("wallB", lambda a, b: (80 + 120 * a, 200, 120 * b))
    F = []
    for a, b in ((floor, wa), (floor, wb), (wa, wb)):
        pick([a, b])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k, trim=True)
        F += new
    if len(F) != 3:
        check("Ball Corner Alias, 105 degrees: the three fillets", False, f"{len(F)} fillets")
        return
    pick([F[1], F[0], F[2], floor])
    r, new = _new_surface(bpy.ops.surfcore.ball_corner)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
    if ok:
        B = st.surface_world(new[0].name)
        ku, cv = BALL_CORNER_105_ALIAS
        A = (5, 5, ku, [0] * 6 + [1] * 6, 9, 6, [tuple(c * k for c in p) for p in cv], None)
        uv = [(a, b) for a in np.linspace(0, 1, 15) for b in np.linspace(0, 1, 15)]
        d = max(sc.surface_closest(B, tuple(map(float, p)))[2] / k for p in sc.surface_eval(A, uv)[0])
        P = np.array(B[6]).reshape(B[4], B[5], 3) / k
        corners = sorted(tuple(np.round(q, 3)) for q in (P[0, 0], P[0, -1], P[-1, 0], P[-1, -1]))
        want = sorted(tuple(np.round(q, 3)) for q in (cv[0], cv[5], cv[-6], cv[-1]))
        rep = new[0].get("sc_report", "")
        ang = float(rep.split("within ")[1].split(" deg")[0]) if "within" in rep else 99.0
        n = (-c15, -s15)
        W = (200 + 60 * s15, 200 - 60 * c15)
        cut = []
        # (kept, cut away) on each: F1 far along wall A / near the corner, F2 far along wall B / near, the floor
        for o, pin, pout in ((F[0], (W[0] + 2.93 * n[0], W[1] + 2.93 * n[1], 2.93), (193.5, 191.0, 3.0)),
                             (F[1], (120, 197.07, 2.93), (196.0, 199.8, 8.0)), (floor, (150, 150, 0), (191.73, 189.6, 0))):
            S = st.surface_world(o.name)
            L = [[tuple(q[:2]) for q in lp] for lp in json.loads(o["sc_trim"])["loops"]] if "sc_trim" in o else None
            cut.append(L is not None and imp._inside(sc.surface_closest(S, tuple(c * k for c in pin))[:2], L)
                       and not imp._inside(sc.surface_closest(S, tuple(c * k for c in pout))[:2], L))
        ok = d < 0.06 and corners == want and ang <= 0.1 and all(cut) and B[0] == B[1] == 5
        info = f"Alias -> Surfcore {d:.4f} mm, corners {corners == want}, {rep}, trims {cut}"
    check("Ball Corner as Alias 2027.1 in a 105-degree corner: within 0.06 mm of Alias', the corners exact, tangent "
          "within 0.1 deg, the fillets and the floor trimmed", ok, info)


def t_profile_alias():
    """Profile as Alias 2027.1 (alias_check/PROFILE_2027.md): a cubic profile at the path's start swept along five
    planar paths (1, 2 and 3 spans); every CV of Alias' result (U along the path); one-span paths: Alias' 6-sample
    fit, within 0.006 mm; several spans: interpolation at the Greville points, exact. Then the operator."""
    prof = (3, [0, 0, 0, 0, 1, 1, 1, 1], [(0, 0, 0), (0, 100 * k, 100 * k), (0, 200 * k, 100 * k), (0, 300 * k, 0)], None)
    cases = [([(0, 0), (200, 50), (400, -50), (600, 0)], [0, 0, 0, 0, 1, 1, 1, 1],
              [(0, 100), (248.304842, 142.256365), (448.304842, 42.256365), (600, 100)]),
             ([(0, 0), (150, 80), (450, -20), (600, 30)], [0, 0, 0, 0, 1, 1, 1, 1],
              [(0, 100), (222.595401, 165.254424), (521.66104, 55.119311), (616.74147, 128.588656)]),
             ([(0, 0), (200, 80), (400, 80), (600, 0)], [0, 0, 0, 0, 1, 1, 1, 1],
              [(0, 100), (223.051359, 180.88852), (452.885926, 168.954693), (668.965517, 72.413793)]),
             ([(0, 0), (120, 60), (300, -40), (480, 70), (600, 0)], [0, 0, 0, 0, 1, 2, 2, 2, 2],
              [(0, 100), (183.274476, 148.004697), (334.878144, 45.612687), (515.851452, 173.36998), (683.696961, 54.724936)]),
             ([(0, 0), (100, 50), (250, -30), (380, 60), (500, -20), (600, 10)], [0, 0, 0, 0, 1, 2, 3, 3, 3, 3],
              [(0, 100), (159.46349, 138.842865), (300.310012, 53.332762), (427.285022, 147.226221),
               (568.643889, 59.793228), (617.134117, 108.521175)])]
    errs = []
    for P, kn, want in cases:
        path = (3, kn, [(x * k, 0.0, z * k) for x, z in P], None)
        Sx = st._profile_piece(sc, [prof, path], {"profiles": 1, "rule": "ALIAS2027"})
        G = np.array(Sx[6]).reshape(Sx[4], Sx[5], 3) / k
        e = float(np.abs(G[:, 1][:, [0, 2]] - np.array(want, float)).max())
        errs.append((Sx[4], round(e, 6), len(set(kn)) == 2 and e < 6e-3 or e < 1e-5))
    check("Profile as Alias: five paths, U along the path, one span within 0.006 mm, 2 and 3 spans exact",
          all(x[2] for x in errs) and [x[0] for x in errs] == [4, 4, 4, 5, 6], errs)
    pr = mk("pfprof", [(0, 0, 0), (0, 100, 100), (0, 200, 100), (0, 300, 0)])
    pa = mk("pfpath", [(0, 0, 0), (200, 0, 50), (400, 0, -50), (600, 0, 0)])
    pick([pr, pa])
    r, new = _new_surface(bpy.ops.surfcore.profile)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, [o.name for o in new])
    if ok:
        S = st.surface_world(new[0].name)
        G = np.array(S[6]).reshape(S[4], S[5], 3) / k
        ok = S[4] == 4 and S[0] == 3 and float(np.abs(G[1][1] - (248.304842, 100, 142.256365)).max()) < 6e-3
        info = (S[:2], S[4:6], G[1][1].round(4).tolist())
    check("Profile operator: Alias' surface (U along the path, CV (1, 1) within 0.006 mm)", ok, info)
    # Alias 2027.1 (2026-12-09): a profile away from the path's start (plane x = 20) on path 2: attached where the
    # path crosses its plane; Frame travel Parallel exact, Radial within the one-span fit's 0.006 mm
    off = (3, [0, 0, 0, 0, 1, 1, 1, 1], [(20 * k, y * k, z * k) for y, z in ((50, 30), (150, 130), (250, 130), (350, 30))], None)
    path2 = (3, [0, 0, 0, 0, 1, 1, 1, 1], [(x * k, 0.0, z * k) for x, z in ((0, 0), (150, 80), (450, -20), (600, 30))], None)
    par = [[0, 50, 20.71576], [0, 150, 120.71576], [0, 250, 120.71576], [0, 350, 20.71576], [150, 50, 100.71576],
           [150, 150, 200.71576], [150, 250, 200.71576], [150, 350, 100.71576], [450, 50, 0.71576], [450, 150, 100.71576],
           [450, 250, 100.71576], [450, 350, 0.71576], [600, 50, 50.71576], [600, 150, 150.71576], [600, 250, 150.71576],
           [600, 350, 50.71576]]
    rad = [[-2.226155, 50.0, 20.595798], [-12.972346, 150.0, 120.016718], [-12.972346, 250.0, 120.016718],
           [-2.226155, 350.0, 20.595798], [163.053707, 50.0, 99.174915], [226.06712, 150.0, 191.736888],
           [226.06712, 250.0, 191.736888], [163.053707, 350.0, 99.174915], [463.086891, 50.0, -2.933293],
           [526.260492, 150.0, 79.45185], [526.260492, 250.0, 79.45185], [463.086891, 350.0, -2.933293],
           [601.253303, 50.0, 50.677812], [607.303302, 150.0, 150.494632], [607.303302, 250.0, 150.494632],
           [601.253303, 350.0, 50.677812]]
    res = []
    for frame, want, tol in (("PARALLEL", par, 1e-4), ("RADIAL", rad, 7e-3)):
        Sx = st._profile_piece(sc, [off, path2], {"profiles": 1, "rule": "ALIAS2027B", "frame": frame})
        G = np.array(Sx[6], float) / k
        e = float(np.abs(G - np.array(want, float)).max()) if G.shape == (16, 3) else 1e9
        res.append((frame, Sx[4], Sx[5], round(e, 6), e < tol))
    check("Profile as Alias: a profile away from the path's start, Frame travel Parallel (exact) and Radial (0.007 mm)",
          all(x[4] for x in res), res)
    pick([pr, pa])
    r, new = _new_surface(bpy.ops.surfcore.profile, frame_travel="PARALLEL")
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, [o.name for o in new])
    if ok:
        S = st.surface_world(new[0].name)
        G = np.array(S[6]).reshape(S[4], S[5], 3) / k
        ok = S[4] == 4 and float(np.abs(G[1][1] - (200, 100, 150)).max()) < 1e-6
        info = (S[4:6], G[1][1].round(4).tolist())
    check("Profile operator, Frame travel Parallel: the profile translated along the path (CV (1, 1) = (200, 100, 150))", ok, info)


def t_profile_explicit_alias():
    """Profile Explicit control as Alias 2027.1 (alias_check/PROFILE_2027.md, path 2): U 5 / V 5 and U 7 / V 5 with
    Maximum spans 1 (every CV within 0.001 mm: sections at U degree + 3 even steps, least squares), V 2 (the
    profile's middle CV where its end tangents meet: (0, 150, 150)), Maximum spans 2 gives at most 2 spans."""
    prof = (3, [0, 0, 0, 0, 1, 1, 1, 1], [(0, 0, 0), (0, 100 * k, 100 * k), (0, 200 * k, 100 * k), (0, 300 * k, 0)], None)
    path = (3, [0, 0, 0, 0, 1, 1, 1, 1], [(x * k, 0.0, z * k) for x, z in ((0, 0), (150, 80), (450, -20), (600, 30))], None)
    A55 = np.array([[[0.0, 0.0, 0.0], [0.0, 60.0, 60.0], [0.0, 120.0, 90.0], [0.0, 180.0, 90.0], [0.0, 240.0, 60.0], [0.0, 300.0, 0.0]], [[90.0, 0.0, 48.0], [122.996973, 60.0, 106.087506], [139.49546, 120.0, 135.131259], [139.49546, 180.0, 135.131259], [122.996973, 240.0, 106.087506], [90.0, 300.0, 48.0]], [[225.0, 0.0, 42.0], [259.274909, 60.0, 88.042458], [276.412363, 120.0, 111.063687], [276.412363, 180.0, 111.063687], [259.274909, 240.0, 88.042458], [225.0, 300.0, 42.0]], [[375.0, 0.0, 15.0], [407.371812, 60.0, 63.483491], [423.557717, 120.0, 87.725236], [423.557717, 180.0, 87.725236], [407.371812, 240.0, 63.483491], [375.0, 300.0, 15.0]], [[510.0, 0.0, -0.0], [547.892683, 60.0, 52.236394], [566.839024, 120.0, 78.354591], [566.839024, 180.0, 78.354591], [547.892683, 240.0, 52.236394], [510.0, 300.0, -0.0]], [[600.0, 0.0, 30.0], [610.044882, 60.0, 89.153194], [615.067323, 120.0, 118.729791], [615.067323, 180.0, 118.729791], [610.044882, 240.0, 89.153194], [600.0, 300.0, 30.0]]], float)
    A75 = np.array([[[0.0, 0.0, 0.0], [0.0, 60.0, 60.0], [0.0, 120.0, 90.0], [0.0, 180.0, 90.0], [0.0, 240.0, 60.0], [0.0, 300.0, 0.0]], [[64.285714, 0.0, 34.285714], [87.862021, 60.0, 94.183357], [99.650175, 120.0, 124.132178], [99.650175, 180.0, 124.132178], [87.862021, 240.0, 94.183357], [64.285714, 300.0, 34.285714]], [[150.0, 0.0, 42.857143], [182.340756, 60.0, 92.546637], [198.511134, 120.0, 117.391384], [198.511134, 180.0, 117.391384], [182.340756, 240.0, 92.546637], [150.0, 300.0, 42.857143]], [[248.571429, 0.0, 35.142857], [280.796568, 60.0, 85.401065], [296.909137, 120.0, 110.53017], [296.909137, 180.0, 110.53017], [280.796568, 240.0, 85.401065], [248.571429, 300.0, 35.142857]], [[351.428571, 0.0, 20.571429], [387.373781, 60.0, 70.048759], [405.346386, 120.0, 94.787424], [405.346386, 180.0, 94.787424], [387.373781, 240.0, 70.048759], [351.428571, 300.0, 20.571429]], [[450.0, 0.0, 8.571429], [482.066772, 60.0, 56.972232], [498.100159, 120.0, 81.172633], [498.100159, 180.0, 81.172633], [482.066772, 240.0, 56.972232], [450.0, 300.0, 8.571429]], [[535.714286, 0.0, 8.571429], [566.347745, 60.0, 63.940814], [581.664475, 120.0, 91.625507], [581.664475, 180.0, 91.625507], [566.347745, 240.0, 63.940814], [535.714286, 300.0, 8.571429]], [[600.0, 0.0, 30.0], [610.044882, 60.0, 89.153194], [615.067323, 120.0, 118.729791], [615.067323, 180.0, 118.729791], [610.044882, 240.0, 89.153194], [600.0, 300.0, 30.0]]], float)
    tol = 0.01 * k
    res = []
    for du, dv, mx, want in ((5, 5, 1, A55), (7, 5, 1, A75), (3, 2, 1, None), (3, 5, 2, None)):
        Sx = st._profile_piece(sc, [prof, path], {"profiles": 1, "rule": "ALIAS2027B", "frame": "RADIAL",
                                                  "explicit": {"u_degree": du, "v_degree": dv, "max_spans": mx, "tol": tol}})
        G = np.array(Sx[6], float).reshape(Sx[4], Sx[5], 3) / k
        if want is not None:
            e = float(np.abs(G - want).max()) if G.shape == want.shape else 1e9
            res.append((du, dv, Sx[:2], round(e, 6), e < 1e-3 and Sx[:2] == (du, dv)))
        elif dv == 2:
            e = float(np.abs(G[0] - np.array([(0, 0, 0), (0, 150, 150), (0, 300, 0)], float)).max())
            res.append((du, dv, Sx[:2], round(e, 6), e < 1e-6 and Sx[:2] == (3, 2) and Sx[4] == 4))
        else:
            spans = Sx[4] - Sx[0]
            res.append((du, dv, Sx[:2], spans, Sx[:2] == (3, 5) and 1 <= spans <= 2))
    check("Profile Explicit control as Alias: U 5 and U 7 within 0.001 mm (U degree + 3 sections), V 2 tangent "
          "intersection, Maximum spans 2", all(x[4] for x in res), res)
    pr = mk("pxprof", [(0, 0, 0), (0, 100, 100), (0, 200, 100), (0, 300, 0)])
    pa = mk("pxpath", [(0, 0, 0), (150, 0, 80), (450, 0, -20), (600, 0, 30)])
    pick([pr, pa])
    r, new = _new_surface(bpy.ops.surfcore.profile, explicit_control=True, u_degree=5, v_degree=5, max_spans=1)
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, [o.name for o in new])
    if ok:
        S = st.surface_world(new[0].name)
        G = np.array(S[6]).reshape(S[4], S[5], 3) / k
        e = float(np.abs(G - A55).max()) if G.shape == A55.shape else 1e9
        ok, info = S[:2] == (5, 5) and e < 1e-3, (S[:2], S[4:6], round(e, 6))
    check("Profile operator with Explicit control: Alias' 5 x 5 surface within 0.001 mm", ok, info)


def t_panel_gap_sections_alias():
    """Panel Gap per-side sections, sweeps, lengths and Center Line as Alias 2027.1 (alias_check/PANEL_GAP_2027.md,
    2026-12-14): plate x 0 .. 80, y -310 .. -390 (normal -z), curve x = 40 along -y, gap 5; first CV of each
    fillet and the end of each flange (x, z)."""
    pg = sys.modules[M + ".panelgap"]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4,
         [(80 * i / 3 * k, (-310 - 80 * j / 3) * k, 0.0) for i in range(4) for j in range(4)], None)
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]

    def side(kind="G1_TANGENT", sweep=90.0, L=10):
        return {"kind": kind, "radius": 10 * k, "center_radius": 5 * k, "form": 0.5, "sweep": sweep, "length": L * k,
                "flange_type": "SWEEP", "parting_angle": 0.0, "pull_vector": "Z"}
    C, G2 = "G1_CIRCULAR", "G2_CURVATURE"
    cases = [
        ("G1 Circular / G1 Tangent", side(C), side(), False, (50, 0), (40, -20), (27.56406, 0), (35, -17.43594)),
        ("G1 Circular / G2 Curvature", side(C), side(G2), False, (50, 0), (40, -20), (22.297234, 0), (35, -22.702766)),
        ("secondary 60, L20", side(C), side(G2, 60, 20), False, (50, 0), (40, -20), (16.061036, 0), (35.98872, -23.052259)),
        ("primary 60, secondary L20", side(C, 60), side(G2, L=20), False, (50, 0), (36.339746, -13.660254), (18.63698, 0), (31.339746, -32.702766)),
        ("primary 60 L1", side(C, 60, 1), side(G2, L=20), False, (50, 0), (40.839746, -5.866025), (23.684591, 0), (36.387357, -32.702766)),
        ("primary 60 L7", side(C, 60, 7), side(G2, L=20), False, (50, 0), (37.839746, -11.062178), (20.308407, 0), (33.011173, -32.702766)),
        ("Center Line, primary 60 L1", side(C, 60, 1), side(G2, L=20), True, (51.637576, 0), (42.477322, -5.866025), (25.322167, 0), (38.024933, -32.702766)),
        ("primary 60 L5, secondary 120", side(C, 60, 5), side(G2, 120), False, (50, 0), (38.839746, -9.330127), (15.16673, 0), (22.892002, -30.70107)),
    ]
    errs = []
    for name, P, Sd, cen, pc, pe, scn, se in cases:
        out, _cuts, _w = pg.panel_gap(sc, S, uv, 5 * k, 5 * k, 0.5, 10 * k, 1.0, center=cen,
                                      sides={"primary": P, "secondary": Sd})
        d = dict(out)

        def row0(X, j):
            return (np.array(X[6]).reshape(X[4], X[5], 3) / k)[0][j][[0, 2]]
        e = max(np.abs(row0(d["fillet B"], 0) - pc).max(), np.abs(row0(d["flange B"], -1) - pe).max(),
                np.abs(row0(d["fillet A"], 0) - scn).max(), np.abs(row0(d["flange A"], -1) - se).max())
        errs.append((name, round(float(e), 6)))
    check("Panel Gap sections, sweeps, lengths and Center Line as Alias (the gap is Alias' sampled clearance), "
          "8 cases within 1e-5 mm", all(e < 1e-5 for _n, e in errs), errs)


def t_panel_gap_alias():
    """Alias 2027 Panel Gap on a flat 200 mm plate, curve on surface along its middle (+y), defaults:
    all four surfaces in the box (87.5641, 0, 0) .. (107.4359, 200, 17.4359) (alias_check/PANEL_GAP_2027.md)."""
    se = sys.modules[M + ".surfedit"]
    pts = [(200 * i / 3 * k, 200 * j / 3 * k, 0.0) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    so = root.create_cage("SMOKE_plate", S, [ctx.collection])
    root.rebuild_display(so)
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]
    se._make_cos(ctx, "SMOKE_plateline", sc.surface_eval(S, uv)[0], uv, so)
    c = [o for o in bpy.data.objects if o.name.startswith("SMOKE_plateline") and "sc_cos" in o][0]
    pick([c])
    r, new = _new_surface(bpy.ops.surfcore.panel_gap, gap=5 * k, center_radius=5 * k, length=10 * k)
    parts = [o for o in new if "fillet" in o.name or "flange" in o.name]
    ok, info = r == {'FINISHED'} and len(parts) == 4, f"{r} {len(parts)}"
    if ok:
        P = np.vstack([np.array(st.surface_world(o.name)[6]) for o in parts]) / k
        lo, hi = P.min(axis=0), P.max(axis=0)
        ok = np.allclose(lo, (87.5641, 0, 0), atol=2e-3) and np.allclose(hi, (107.4359, 200, 17.4359), atol=2e-3)
        info = f"{lo.round(4).tolist()} .. {hi.round(4).tolist()}"
    check("Panel Gap on a flat plate as Alias: box (87.5641, 0, 0) .. (107.4359, 200, 17.4359)", ok, info)
    if len(parts) == 4:
        So = se.sworld(so)
        se.replace_surface(so, (*So[:6], [(x, y, z + 5 * k) for x, y, z in So[6]], So[7]))
        P = np.vstack([np.array(st.surface_world(o.name)[6]) for o in parts]) / k
        check("Panel Gap history: the plate 5 mm higher moves all four pieces up 5 mm",
              abs(P[:, 2].min() - 5) < 2e-3 and abs(P[:, 2].max() - 22.4359) < 2e-3, f"z {P[:, 2].min():.4f} .. {P[:, 2].max():.4f}")
        copy = [o for o in new if o.name.endswith(" B") and "fillet" not in o.name and "flange" not in o.name]

        def cut_x(o, side):
            So_ = se.sworld(o)
            xs = [sc.surface_eval(So_, [tuple(p)])[0][0][0] / k for p in json.loads(o["sc_trim"])["loops"][0]]
            inner = [x for x in xs if 1e-3 < x < 200 - 1e-3]
            return (max(inner) if side < 0 else min(inner)) if inner else None
        x0 = (cut_x(so, -1), cut_x(copy[0], 1)) if copy else None
        c.location.x += 10 * k
        ctx.view_layer.update()
        x1 = (cut_x(so, -1), cut_x(copy[0], 1)) if copy else None
        ok = bool(copy) and None not in x0 + x1 and abs(x1[0] - x0[0] - 10) < 0.05 and abs(x1[1] - x0[1] - 10) < 0.05
        check("Panel Gap history re-cuts the panel: the curve 10 mm over moves both cut edges 10 mm", ok, f"{x0} -> {x1}")


def t_variable_fillet_mid():
    def plane(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plane("SMOKE_floor3", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    wall = plane("SMOKE_wall3", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, variable=True, radius=5 * k, end_radius=5 * k,
                          mid_radius=12 * k, mid_position=0.5)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        radii = []
        for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 5):
            a, b = sc.surface_eval(F, [(u, kv[F[1]]), (u, kv[-F[1] - 1])])[0]
            fl = a if abs(a[2]) < abs(b[2]) else b
            radii.append(round(700 - fl[0] / k, 2))
        ok = abs(radii[0] - 5) < 0.15 and abs(radii[-1] - 5) < 0.15 and abs(max(radii) - 12) < 0.2
        info = str(radii)
    check("Surface Fillet Variable with Mid Radius: 5 at the ends, 12 in the middle", ok, info)


def t_symmetric_fillet_line():
    """Alias' Symmetric Fillet: tangent line on the floor 7 mm from the wall -> contact 7 mm up the wall."""
    se = sys.modules[M + ".surfedit"]

    def quad(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = quad("SMOKE_sfl_floor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    wall = quad("SMOKE_sfl_wall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
    S = se.sworld(floor)
    uv = [((693 - 500) / 300, t) for t in np.linspace(0, 1, 21)]
    se._make_cos(ctx, "SMOKE_sfl_line", sc.surface_eval(S, uv)[0], uv, floor)
    c = [o for o in bpy.data.objects if o.name.startswith("SMOKE_sfl_line") and "sc_cos" in o][0]
    pick([c, wall])
    r, new = _new_surface(bpy.ops.surfcore.symmetric_fillet_line)
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        P = np.array(F[6]) / k
        ok = (F[0], F[1]) == (5, 5) and np.allclose(P.min(0), (693, 0, 0), atol=1e-3)             and np.allclose(P.max(0), (700, 300, 7), atol=1e-3) and "sc_trim" in floor and "sc_trim" in wall
        info = f"{P.min(0).round(4).tolist()} .. {P.max(0).round(4).tolist()}"
    check("Symmetric Fillet (Alias): from a tangent line 7 mm off the wall to 7 mm up the wall, 5 x 5, trimmed", ok, info)
    if new:
        Sw = se.sworld(wall)
        se.replace_surface(wall, (*Sw[:6], [(x + 3 * k, y, z) for x, y, z in Sw[6]], Sw[7]))
        P = np.array(st.surface_world(new[0].name)[6]) / k
        check("Symmetric Fillet history: the wall 3 mm further away gives the contact 10 mm up", abs(P[:, 2].max() - 10) < 1e-3
              and abs(P[:, 0].max() - 703) < 1e-3, f"{P.max(0).round(4).tolist()}")
        Sw2 = se.sworld(wall)
        lo = json.loads(wall["sc_trim"])["loops"][0]
        zs = [sc.surface_eval(Sw2, [tuple(p)])[0][0][2] / k for p in lo]
        check("Symmetric Fillet history re-trims the wall at the new contact (kept part starts 10 mm up)",
              abs(min(zs) - 10) < 0.05, f"wall trim z from {min(zs):.4f}")


def t_fillet_retrim():
    """Surface Fillet history: moving the wall re-trims the floor at the new contact line."""
    se = sys.modules[M + ".surfedit"]

    def quad(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = quad("SMOKE_rt_floor", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    wall = quad("SMOKE_rt_wall", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
    pick([wall, floor])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k)

    def floor_edge():
        Sf = se.sworld(floor)
        xs = [sc.surface_eval(Sf, [tuple(p)])[0][0][0] / k for p in json.loads(floor["sc_trim"])["loops"][0]]
        return max(xs) if max(xs) < 700 else min(xs)
    ok = r == {'FINISHED'} and len(new) == 1 and "sc_trim" in floor
    x0 = floor_edge() if ok else None
    if ok:
        Sw = se.sworld(wall)
        se.replace_surface(wall, (*Sw[:6], [(x - 20 * k, y, z) for x, y, z in Sw[6]], Sw[7]))
        x1 = floor_edge()
        ok = abs(x0 - 690) < 0.05 and abs(x1 - 670) < 0.05
    check("Surface Fillet history re-trims the floor: contact edge 690 -> 670 when the wall moves 20 mm", ok,
          f"{x0} -> {x1 if ok or x0 is not None else None}")


def t_symmetric_fillet_g3():
    sf = sys.modules[M + ".symfillet"]
    A = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)]], None)
    B = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)]], None)
    uv = [((693 - 500) / 300, t) for t in np.linspace(0, 1, 21)]
    F, _ub, _ua, (r0, r1) = sf.symmetric_fillet_line(sc, A, uv, B, "G3_CURVATURE", 0.5)
    P = np.array(F[6]) / k
    check("Symmetric Fillet G3: degree 5 x 7, contacts at 693 / 7 mm up", (F[0], F[1]) == (5, 7)
          and np.allclose(P.min(0), (693, 0, 0), atol=1e-3) and np.allclose(P.max(0), (700, 300, 7), atol=1e-3),
          f"{F[0]}x{F[1]} {P.min(0).round(3).tolist()} {P.max(0).round(3).tolist()}")


def t_symmetric_fillet_g1_circular_alias():
    """Symmetric Fillet G1 Circular as Alias 2027.1 (alias_check/SYMMETRIC_FILLET_2027.md, 2026-12-14): contacts
    7 mm from the corner, turns 60 / 90 / 120 degrees, Form Factor 0.25 .. 1.5; the six section CVs (x, z)."""
    sf = sys.modules[M + ".symfillet"]
    cases = [
        (60, 1.0, [(53.0, 0.0), (55.568596, 0.0), (58.091798, 0.68021), (60.365022, 1.992656), (62.215702, 3.837708), (63.5, 6.062178)]),
        (60, 0.5, [(53.0, 0.0), (56.261249, 0.0), (58.663959, 0.647727), (60.107072, 1.480909), (61.869376, 3.237854), (63.5, 6.062178)]),
        (60, 0.25, [(53.0, 0.0), (56.769493, 0.0), (59.083791, 0.623893), (59.917797, 1.105407), (61.615253, 2.797701), (63.5, 6.062178)]),
        (60, 1.5, [(53.0, 0.0), (55.118624, 0.0), (57.720102, 0.701312), (60.532595, 2.325105), (62.440688, 4.227396), (63.5, 6.062178)]),
        (90, 1.0, [(53.0, 0.0), (55.256846, 0.0), (57.420296, 0.909528), (59.090472, 2.579704), (60.0, 4.743154), (60.0, 7.0)]),
        (120, 1.0, [(53.0, 0.0), (54.773265, 0.0), (56.408213, 0.972568), (57.361838, 2.624295), (57.386633, 4.526485), (56.5, 6.062178)]),
        (120, 0.5, [(53.0, 0.0), (55.379535, 0.0), (57.024982, 0.978813), (57.664814, 2.087035), (57.689768, 4.00144), (56.5, 6.062178)]),
    ]
    errs = []
    for turn, f, A in cases:
        T = math.radians(turn)
        r = 7.0 / math.tan(T / 2)
        pa = np.array([53.0, 0.0, 0.0]) * k
        c = np.array([53.0, 0.0, r]) * k
        pb = c + np.array([math.sin(T), 0.0, -math.cos(T)]) * r * k
        P = np.array(sf.g1_circular_cvs(pa, pb, c, r * k, f)) / k
        errs.append((turn, f, round(float(np.abs(P[:, [0, 2]] - np.array(A)).max()), 7)))
    check("Symmetric Fillet G1 Circular section as Alias (degree-5 circle, Form Factor scaling), 7 cases within 1e-5 mm",
          all(e < 1e-5 for _t, _f, e in errs), errs)


def t_symmetric_fillet_alias_cvs():
    """Alias' section CVs (symcorner.igs / symcorner3.igs, 2026-11-12): line 7 mm off the wall."""
    import math
    sf = sys.modules[M + ".symfillet"]
    A = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)]], None)
    c, s = 0.5, math.sqrt(3) / 2
    walls = {90: [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)],
             120: [(700 + c * 115.47, 0, s * 115.47), (700 + c * 115.47, 300, s * 115.47),
                   (700 - c * 57.735, 0, -s * 57.735), (700 - c * 57.735, 300, -s * 57.735)]}
    uv = [((693 - 500) / 300, t) for t in np.linspace(0, 1, 21)]
    cases = (("G2 Form Factor 0.5, 90 degrees", 90, "G2_CURVATURE", 0.5, [698.8235], [1.1765, 3.6723]),
             ("G2 Form Factor 1, 90 degrees", 90, "G2_CURVATURE", 1.0, [695.5858, 698.1715], []),
             ("G3 Form Factor 0.5, 90 degrees", 90, "G3_CURVATURE", 0.5, [695.4531, 697.4973, 699.1327], []),
             ("G2 Form Factor 0.5, 120 degrees", 120, "G2_CURVATURE", 0.5, [696.4337, 699.0088], []))
    for name, ang, sec, form, xs, zs in cases:
        B = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(v * k for v in q) for q in walls[ang]], None)
        F = sf.symmetric_fillet_line(sc, A, uv, B, sec, form)[0]
        P = np.array(F[6]) / k
        row = P[np.abs(P[:, 1]) < 1e-6]
        fx = sorted(x for x, _y, z in row if abs(z) < 1e-6 and 693.001 < x < 699.9)
        wz = sorted(z for x, _y, z in row if abs(x - 700) < 1e-6 and 0.001 < z < 6.999)
        ok = len(fx) >= len(xs) and all(min(abs(f - x) for f in fx) < 2e-4 for x in xs) \
            and all(min(abs(w - z) for w in wz) < 2e-4 for z in zs) if wz or not zs else False
        check(f"Symmetric Fillet section CVs as Alias: {name}", ok,
              f"floor x {[round(v, 4) for v in fx]} wall z {[round(v, 4) for v in wz]}")
    # the side follows the first surface's normal (Alias' blue arrow): floor normal down -> fillet below
    Ad = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in [(500, 0, 0), (800, 0, 0), (500, 300, 0), (800, 300, 0)]], None)
    B = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(v * k for v in q) for q in walls[90]], None)
    uvd = [(t, (693 - 500) / 300) for t in np.linspace(0, 1, 21)]
    P = np.array(sf.symmetric_fillet_line(sc, Ad, uvd, B)[0][6]) / k
    check("Symmetric Fillet side as Alias: floor normal down -> fillet below, box (693, 0, -7) .. (700, 300, 0)",
          np.allclose(P.min(0), (693, 0, -7), atol=1e-3) and np.allclose(P.max(0), (700, 300, 0), atol=1e-3),
          f"{P.min(0).round(4).tolist()} .. {P.max(0).round(4).tolist()}")


def t_symmetric_fillet_curvature_sides():
    """Alias' Curvature Side 1 / Side 2 (symcurv2.igs, 2026-12-05): a floor curved to R 20 mm at its edge
    (the tangent line) with Side 1, and a curved wall with Side 2; section CVs at y = 0 as Alias'."""
    sf = sys.modules[M + ".symfillet"]

    def S(pts):
        nu = len(pts)
        return (nu - 1, 1, [0.0] * nu + [1.0] * nu, [0.0, 0.0, 1.0, 1.0], nu, 2,
                [tuple(c * k for c in q) for (x, z) in pts for q in ((x, 0, z), (x, 300, z))], None)
    edge = [(1.0, t) for t in np.linspace(0, 1, 21)]
    cases = (("curved floor, Side 1", S([(683, 2.5), (688, 0), (693, 0)]), S([(700, 100), (700, -50)]), "SIDE1",
              [(693, 0), (696.2236, 0), (698.5527, 0.6495), (700, 1.3586), (700, 3.7763), (700, 7)]),
             ("curved floor, Side 2 (not measured in Alias: the flat wall side only, so the planar section)", S([(683, 2.5), (688, 0), (693, 0)]),
              S([(700, 100), (700, -50)]), "SIDE2",
              [(693, 0), (696.3277, 0), (698.8235, 0), (700, 1.1765), (700, 3.6723), (700, 7)]),
             ("curved wall, Side 2", S([(500, 0), (693, 0)]), S([(700, -50), (700, 25), (690, 100)]), "SIDE2",
              [(693, 0), (695.7930, 0), (697.8867, 0), (698.8452, 1.0156), (698.7500, 3.1079), (698.6113, 5.8971)]))
    for name, A, B, side, want in cases:
        F = sf.symmetric_fillet_line(sc, A, edge, B, "G2_CURVATURE", 0.5, curvature=side)[0]
        P = np.array(F[6]) / k
        row = P[np.abs(P[:, 1]) < 1e-6]
        got = sorted(((x, z) for x, _y, z in row), key=lambda q: (round(q[0], 3), q[1]))
        want_s = sorted(want, key=lambda q: (round(q[0], 3), q[1]))
        ok = len(got) == 6 and all(abs(g[0] - w[0]) < 1e-3 and abs(g[1] - w[1]) < 1e-3 for g, w in zip(got, want_s))
        check(f"Symmetric Fillet Curvature as Alias: {name}", ok, " ".join(f"({x:.4f},{z:.4f})" for x, z in got))


def t_variable_fillet_points():
    def plane(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plane("SMOKE_floor4", [(500, 0, 0), (500, 300, 0), (800, 0, 0), (800, 300, 0)])
    wall = plane("SMOKE_wall4", [(700, 0, 100), (700, 300, 100), (700, 0, -50), (700, 300, -50)])
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, variable=True, radius=5 * k, end_radius=5 * k,
                          radius_points="0.25 10, 0.75 10")
    ok, info = r == {'FINISHED'} and len(new) == 1, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        radii = []
        for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 9):
            a, b = sc.surface_eval(F, [(u, kv[F[1]]), (u, kv[-F[1] - 1])])[0]
            fl = a if abs(a[2]) < abs(b[2]) else b
            radii.append(round(700 - fl[0] / k, 2))
        ok = abs(radii[0] - 5) < 0.15 and abs(radii[-1] - 5) < 0.15 and abs(radii[2] - 10) < 0.3 and abs(radii[6] - 10) < 0.3
        info = str(radii)
    check("Surface Fillet Variable with typed radius points: 5 / 10 / ... / 10 / 5", ok, info)


def t_multi_blend_three():
    """Three-sided hole between three surfaces fitted to one smooth surface: three patches around a star
    point, G1 to the surroundings and to each other within 0.1 degree."""
    f = lambda x, y: 300 - 0.0004 * (x * x + y * y) + 0.0001 * x * y      # mm
    T = np.array([(0.0, 300.0), (-260.0, -150.0), (260.0, -150.0)])
    cen = T.mean(0)
    obs = []
    for a, b in ((T[0], T[1]), (T[1], T[2]), (T[2], T[0])):
        out = (a + b) / 2 - cen
        out /= np.linalg.norm(out)
        pts = []
        for i in range(25):
            for j in range(25):
                p = a + (b - a) * j / 24 + out * 250 * i / 24
                pts.append((p[0] * k, p[1] * k, f(*p) * k))
        S = sc.surface_fit_grid(pts, 25, 25, 3, 3, 3, 3)
        ob = root.create_cage("SMOKE_mb3_%d" % len(obs), S, [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
    pick(obs)
    r, new = _new_surface(bpy.ops.surfcore.multi_blend)
    ok, info = r == {'FINISHED'} and len(new) == 3, f"{r} {len(new)}"
    if ok:
        P = [st.surface_world(o.name) for o in new]
        inner = [sc.surface_continuity(P[i], "U1", P[(i + 1) % 3], "V1", 40)[2] for i in range(3)]
        outer = []
        for i, Q in enumerate(P):
            for e, uvf in (("V0", lambda t: (t, 0.0)), ("U0", lambda t: (0.0, t))):
                for t in np.linspace(0.05, 0.95, 10):
                    pt, nq = sc.surface_eval(Q, [uvf(t)])
                    best = None
                    for o in obs:
                        Sm = st.surface_world(o.name)
                        uu, vv, d = sc.surface_closest(Sm, tuple(pt[0]))
                        if best is None or d < best[0]:
                            best = (d, np.array(sc.surface_eval(Sm, [(uu, vv)])[1][0]))
                    outer.append(float(np.degrees(np.arccos(min(1.0, abs(float(np.dot(nq[0], best[1]))))))))
        ok = max(inner) < 0.1 and max(outer) < 0.1 and (P[0][0], P[0][1]) == (4, 4)
        info = f"inner {[round(x, 4) for x in inner]}, outer max {max(outer):.4f}"
    check("Multi Blend three-sided: 3 patches around a star point, G1 within 0.1 deg (border and seams)", ok, info)
    if len(new) == 3:
        se = sys.modules[M + ".surfedit"]
        z0 = [max(p[2] for p in st.surface_world(o.name)[6]) for o in new]
        for o in obs:
            So = se.sworld(o)
            se.replace_surface(o, (*So[:6], [(x, y, z + 10 * k) for x, y, z in So[6]], So[7]))
        z1 = [max(p[2] for p in st.surface_world(o.name)[6]) for o in new]
        check("Multi Blend three-sided history: the surroundings 10 mm higher lift the three patches 10 mm",
              all(abs((b - a) / k - 10) < 1e-3 for a, b in zip(z0, z1)), str([round((b - a) / k, 4) for a, b in zip(z0, z1)]))


def t_multi_blend_five():
    mbn = sys.modules.get(M + ".multiblend_n")
    if mbn is None:
        import importlib
        mbn = importlib.import_module(M + ".multiblend_n")
    f = lambda x, y: 300 - 0.0004 * (x * x + y * y) + 0.0001 * x * y
    T = np.array([(300 * np.cos(2 * np.pi * i / 5 + 0.3), 300 * np.sin(2 * np.pi * i / 5 + 0.3)) for i in range(5)])
    cen = T.mean(0)
    masters = []
    for i in range(5):
        a, b = T[i], T[(i + 1) % 5]
        out = (a + b) / 2 - cen
        out /= np.linalg.norm(out)
        pts = []
        for r in range(25):
            for c in range(25):
                p = a + (b - a) * c / 24 + out * 200 * r / 24
                pts.append((p[0] * k, p[1] * k, f(*p) * k))
        masters.append((sc.surface_fit_grid(pts, 25, 25, 3, 3, 3, 3), "U0"))
    masters = masters[::2] + masters[1::2]
    patches, _star = mbn.multi_blend_n(sc, masters)
    inner = [sc.surface_continuity(patches[i], "U1", patches[(i + 1) % 5], "V1", 40)[2] for i in range(5)]
    check("Multi Blend five-sided (shuffled input): 5 patches, seams G1 within 0.1 deg", len(patches) == 5 and max(inner) < 0.1,
          str([round(x, 4) for x in inner]))


def _tubular_plate():
    se = sys.modules[M + ".surfedit"]
    pts = [(200 * i / 3 * k, 200 * j / 3 * k, 0.0) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    so = root.create_cage("SMOKE_tubplate", S, [ctx.collection])
    root.rebuild_display(so)
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]
    c = se._make_cos(ctx, "SMOKE_tubline", sc.surface_eval(S, uv)[0], uv, so)
    return so, c


def t_tubular_offset_alias():
    """Alias 2027 Tubular Offset, defaults (Tube, radius 10, Curves On Surface) on a flat 200 mm plate with a
    curve on surface along its middle (+y): one surface degree 5 x 7, 1 x 1 spans, non-rational, CV box
    (85.8959, -1, -14.1041) .. (121.7532, 201, 21.7532); curves on surface at x 90 and 110, degree 1
    (alias_check/TUBULAR_OFFSET_2027.md)."""
    so, c = _tubular_plate()
    pick([c])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.tube('EXEC_DEFAULT')
    new = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
    tubes = [o for o in new if "sc_surface" in o]
    coss = [o for o in new if "sc_cos" in o]
    ok, info = r == {'FINISHED'} and len(tubes) == 1 and len(coss) == 2, f"{r} {len(tubes)} {len(coss)}"
    if ok:
        F = st.surface_world(tubes[0].name)
        P = np.array(F[6]) / k
        lo, hi = P.min(axis=0), P.max(axis=0)
        xs = sorted(round(float(np.mean(np.array(cu.curve_tuple(o, world=True)[2])[:, 0]) / k), 4) for o in coss)
        degs = {cu.curve_tuple(o, world=True)[0] for o in coss}
        ok = ((F[0], F[1], len(set(F[2])) - 1, len(set(F[3])) - 1, F[7]) == (5, 7, 1, 1, None)
              and np.allclose(lo, (85.8959, -1, -14.1041), atol=2e-3) and np.allclose(hi, (121.7532, 201, 21.7532), atol=2e-3)
              and xs == [90.0, 110.0] and degs == {1})
        info = f"deg {F[0]}x{F[1]} box {lo.round(4).tolist()} .. {hi.round(4).tolist()} cos x {xs} deg {degs}"
    check("Tubular Offset as Alias: tube degree 5 x 7, 1 x 1 spans, CV box as Alias, curves on surface at +-10 mm", ok, info)


def t_tubular_offset_groove():
    """Groove, radius 20, Trim Type Automatic: degree 5 x 5, 1 x 1 spans, box close to Alias'
    (79.7785 .. 120.2216, z -25.4501 .. 0.334); the plate keeps one surface with two regions (area 200 x 200
    minus 40 x 200); history: the curve 10 mm over moves the groove and the cut strip with it."""
    imp = sys.modules[M + ".importing"]
    so, c = _tubular_plate()
    pick([c])
    r, new = _new_surface(bpy.ops.surfcore.tube, surface="GROOVE", radius=20 * k, trim_type="AUTOMATIC")
    ok, info = r == {'FINISHED'} and len(new) == 1 and "sc_trim" in so, f"{r} {len(new)}"
    if ok:
        F = st.surface_world(new[0].name)
        P = np.array(F[6]) / k
        lo, hi = P.min(axis=0), P.max(axis=0)
        loops = json.loads(so["sc_trim"])["loops"]
        pp, _n, tris, _uv = imp.trimmed_mesh(st.surface_world(so.name), loops, 64)
        pp = np.array(pp) / k
        area = sum(0.5 * np.linalg.norm(np.cross(pp[b] - pp[a], pp[c_] - pp[a])) for a, b, c_ in tris)
        c.location.x += 10 * k
        ctx.view_layer.update()
        st.update_builds_using(c.name)
        lo2 = np.array(st.surface_world(new[0].name)[6]).min(axis=0) / k
        us = sorted(round(float(np.array(lp)[:, 0].max()), 4) for lp in json.loads(so["sc_trim"])["loops"])
        ok = ((F[0], F[1], len(set(F[2])) - 1, len(set(F[3])) - 1) == (5, 5, 1, 1)
              and abs(lo[0] - 79.7785) < 0.01 and abs(hi[0] - 120.2216) < 0.01 and abs(lo[2] + 25.4501) < 0.02
              and abs(hi[2] - 0.334) < 0.002 and len(imp.trim_regions(loops)) == 2 and abs(area - 32000) < 1
              and abs(lo2[0] - lo[0] - 10) < 1e-3 and us == [0.45, 1.0])
        info = f"box {lo.round(4).tolist()} .. {hi.round(4).tolist()} area {area:.2f} moved {lo2[0] - lo[0]:.4f} cut {us}"
    check("Tubular Offset groove + Automatic: degree 5 x 5 as Alias, gap trimmed (one surface, two regions), history", ok, info)


def _stitch_run(**kw):
    """Stitch And Seam on a fresh 200 mm plate with a curve on surface along x = 100: (result, plate, curve,
    seams, stitch faces, group)."""
    so, c = _tubular_plate()
    pick([c])
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.stitch_seam('EXEC_DEFAULT', **kw)
    new = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
    seams = sorted((o for o in new if "sc_surface" in o and not o.get("sc_shell")), key=lambda o: o.name)
    sts = [o for o in new if o.get("sc_shell")]
    grp = [o for o in new if o.get("sc_stitch")]
    return r, so, c, seams, sts, grp[0] if grp else None


def _stitch_rows(sts):
    """Per shell: the stitches' CV centres (mm), sorted along the seam."""
    rows = {}
    for o in sts:
        rows.setdefault(o["sc_shell"], []).append(np.array(st.surface_world(o.name)[6]).mean(axis=0) / k)
    return {n: sorted(v, key=lambda p: p[1]) for n, v in rows.items()}


def t_stitch_seam_alias():
    """Alias 2027 Stitch And Seam, defaults (French, offset 10, depth 1, groove 2, stitches 1 / 10 / 1, Trim Type
    Automatic) on a flat 200 mm plate, curve on surface along its middle (alias_check/STITCH_SEAM_2027.md):
    two seams degree 5 x 5, 1 x 15 spans, 12 mm wide each (offset + groove size), rolling 1 mm down into the
    seam line, bulge top 0.73 at 3.3 mm from it; 16 stitches per side in the shells stitch / stitch#2, pitch 12
    (length + spacing + diameter), centred (first CV box from y 4.592); the plate trimmed into two regions;
    Stitch Spacing 3: 14 per side; history: the curve 10 mm over moves the seams and the cut."""
    imp = sys.modules[M + ".importing"]
    r, so, c, seams, sts, grp = _stitch_run()
    ok, info = r == {'FINISHED'} and len(seams) == 2 and grp is not None, f"{r} {len(seams)}"
    if ok:
        Fs = [st.surface_world(o.name) for o in seams]
        boxes = [(np.array(F[6]).min(axis=0) / k, np.array(F[6]).max(axis=0) / k) for F in Fs]
        xs = sorted((round(float(lo[0]), 3), round(float(hi[0]), 3)) for lo, hi in boxes)
        F = [F for F, (lo, hi) in zip(Fs, boxes) if hi[0] < 100.01][0]
        um = 0.5 * (F[2][0] + F[2][-1])
        P = np.array(sc.surface_eval(F, [(um, v) for v in np.linspace(F[3][0], F[3][-1], 801)])[0]) / k
        d, z = 100.0 - P[:, 0], P[:, 2]
        o = np.argsort(d)
        z0, z33, z12 = (float(np.interp(x, d[o], z[o])) for x in (0.0, 3.3, 12.0))
        rows = _stitch_rows(sts)
        pitch = [float(np.diff([p[1] for p in v]).mean()) for v in rows.values()]
        first = min(np.array(st.surface_world(o.name)[6])[:, 1].min() for o in sts) / k
        regions = len(imp.trim_regions(json.loads(so["sc_trim"])["loops"])) if "sc_trim" in so else 0
        ok = (all((G[0], G[1], len(set(G[2])) - 1, len(set(G[3])) - 1) == (5, 5, 1, 15) for G in Fs)
              and xs == [(88.0, 100.0), (100.0, 112.0)] and abs(z0 + 1.0) < 1e-3 and abs(z33 - 0.7303) < 0.02
              and abs(z12) < 1e-3 and sorted(rows) == ["stitch", "stitch#2"] and all(len(v) == 16 for v in rows.values())
              and all(abs(p - 12.0) < 1e-3 for p in pitch) and abs(first - 4.592) < 0.01 and regions == 2)
        info = (f"x {xs} z(0) {z0:.4f} z(3.3) {z33:.4f} z(12) {z12:.4f} rows {[(n, len(v)) for n, v in rows.items()]} "
                f"pitch {pitch} first {first:.4f} regions {regions}")
    check("Stitch And Seam as Alias: two seams 5 x 5, 1 x 15 spans, +-12 mm, section, 2 x 16 stitches at pitch 12, "
          "plate trimmed", ok, info)
    r, so, c, seams, sts, grp = _stitch_run(stitch_spacing=3 * k)
    rows = _stitch_rows(sts)
    check("Stitch And Seam: Stitch Spacing 3 gives 14 stitches per side (Alias)",
          r == {'FINISHED'} and len(rows) == 2 and all(len(v) == 14 for v in rows.values()),
          f"{r} {[(n, len(v)) for n, v in rows.items()]}")
    r, so, c, seams, sts, grp = _stitch_run()
    ok, info = r == {'FINISHED'} and grp is not None, str(r)
    if ok:
        c.location.x += 10 * k
        ctx.view_layer.update()
        st.update_builds_using(c.name)
        kids = [o for o in grp.children if "sc_surface" in o]
        xs = sorted(round(float(np.array(st.surface_world(o.name)[6])[:, 0].min() / k), 3)
                    for o in kids if not o.get("sc_shell"))
        n = sum(1 for o in kids if o.get("sc_shell"))
        us = sorted(round(float(np.array(lp)[:, 0].max()), 4) for lp in json.loads(so["sc_trim"])["loops"])
        ok = xs == [98.0, 110.0] and n == 32 and us == [0.49, 1.0]
        info = f"seams x min {xs} stitches {n} cut u max {us}"
    check("Stitch And Seam history: the curve 10 mm over moves the seams, stitches and the cut", ok, info)


def t_pick_cos_over_surface():
    """As Alias, a click on a curve on surface picks the curve (not the surface it lies on); next to it, the
    surface."""
    from mathutils import Quaternion, Vector
    from bpy_extras.view3d_utils import location_3d_to_region_2d as l2r
    pk = sys.modules[M + ".picking"]
    area, region = _view3d()
    if area is None:
        check("Pick curve on surface (no 3D view open)", False)
        return
    r3d = area.spaces.active.region_3d
    keep = (r3d.view_perspective, r3d.view_rotation.copy(), r3d.view_location.copy(), r3d.view_distance)
    so, c = _tubular_plate()
    for o in (so, c):
        o.location += Vector((-4000 * k, -4000 * k, 0.0))     # away from the other tests' plates
    ctx.view_layer.update()
    X = so.matrix_world.translation.copy()
    try:
        r3d.view_perspective = 'PERSP'
        r3d.view_rotation = Quaternion((0.82, 0.42, 0.18, 0.35)).normalized()
        r3d.view_location = Vector((X.x + 100 * k, X.y + 100 * k, X.z))
        r3d.view_distance = 450 * k
        r3d.update()
        ctx.view_layer.update()
        with ctx.temp_override(area=area, region=region):
            on = l2r(region, r3d, Vector((X.x + 100 * k, X.y + 120 * k, X.z)))
            off = l2r(region, r3d, Vector((X.x + 150 * k, X.y + 120 * k, X.z)))
            a = pk.pick_object_at(bpy.context, (on.x, on.y + 2), "OBJECT")
            b = pk.pick_object_at(bpy.context, (off.x, off.y), "OBJECT")
    finally:
        r3d.view_perspective, r3d.view_rotation, r3d.view_location, r3d.view_distance = keep
    check("Pick: a click on a curve on surface picks the curve, next to it the surface (Alias)",
          a == c and b == so, f"{a and a.name} / {b and b.name}")


def t_palette_borders_pick():
    """User report 2026-12-10: (1) opening a palette tab closes the open one (tool boxes inside Curves stay);
    (2) a surface is picked by its border also behind another surface (Alias), the surface in front by a click
    inside it; (3) unshaded (Hardware Shade off) a surface is drawn by its border only, not the tessellation;
    ray casts of the tools still meet it, a click inside it picks nothing, a click on its border picks it."""
    from mathutils import Quaternion, Vector
    from bpy_extras.view3d_utils import location_3d_to_region_2d as l2r
    pk = sys.modules[M + ".picking"]
    bd = sys.modules[M + ".borders"]
    pg = ctx.window_manager.surfcore_palette
    keep_tabs = {t: getattr(pg, t) for t in pg.bl_rna.properties.keys() if t not in ("rna_type", "name")}
    try:
        pg.pick = True
        pg.curves = True
        a = (pg.pick, pg.curves)
        pg.keypoint = True
        pg.mesh = True
        b = (pg.curves, pg.mesh, pg.keypoint)
    finally:
        for t, v in keep_tabs.items():
            setattr(pg, t, False)
        for t, v in keep_tabs.items():
            if v:
                setattr(pg, t, v)
    check("Palette: opening a tab closes the open one (Pick closes when Curves opens), a tool box inside a tab stays",
          a == (False, True) and b == (False, True, True), f"{a} {b}")

    X, Y = -6000.0, -6000.0

    def quad(name, x0, x1, y0, y1, z):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
             [tuple(c * k for c in p) for p in ((X + x0, Y + y0, z), (X + x0, Y + y1, z), (X + x1, Y + y0, z),
                                                (X + x1, Y + y1, z))], None)
        o = root.create_cage("SMOKE_" + name, S, [ctx.collection])
        root.rebuild_display(o)
        return o
    front = quad("bp_front", 0, 300, 0, 300, 0)
    back = quad("bp_back", 100, 400, 50, 250, -100)
    area, region = _view3d()
    if area is None:
        check("Border picking (no 3D view open)", False)
        return
    r3d = area.spaces.active.region_3d
    shading = area.spaces.active.shading
    keep = (r3d.view_perspective, r3d.view_rotation.copy(), r3d.view_location.copy(), r3d.view_distance,
            shading.show_xray)
    W = lambda x, y, z: Vector(((X + x) * k, (Y + y) * k, z * k))
    try:
        r3d.view_perspective = 'ORTHO'
        r3d.view_rotation = Quaternion((1.0, 0.0, 0.0, 0.0))          # Top view
        r3d.view_location = W(200, 150, 0)
        r3d.view_distance = 700 * k
        shading.show_xray = False
        r3d.update()
        ctx.view_layer.update()
        with ctx.temp_override(area=area, region=region):
            c = bpy.context
            px = lambda x, y, z: tuple(l2r(region, r3d, W(x, y, z)))
            hidden_edge = pk.pick_object_at(c, px(100, 150, -100), "OBJECT")       # back's edge under the front
            inside_front = pk.pick_object_at(c, px(200, 150, 0), "OBJECT")
            pe = px(100, 150, -100)
            near_hidden = pk.pick_object_at(c, (pe[0] + 9, pe[1]), "OBJECT")      # 9 px off a hidden edge
            shading.show_xray = True
            near_hidden_xray = pk.pick_object_at(c, (pe[0] + 9, pe[1]), "OBJECT")
            shading.show_xray = False
        check("Pick: a surface border hidden behind another surface picks that surface (Alias); a click inside the "
              "front surface picks it; 9 px off the hidden border only with X-ray",
              hidden_edge == back and inside_front == front and near_hidden == front and near_hidden_xray == back,
              f"{hidden_edge and hidden_edge.name} / {inside_front and inside_front.name} / "
              f"{near_hidden and near_hidden.name} / {near_hidden_xray and near_hidden_xray.name}")

        # Hardware Shade off: drawn by the border only
        pick([back])
        r = bpy.ops.surfcore.toggle_shade()
        disp = root.display_child(back)
        ctx.view_layer.update()
        dg = ctx.evaluated_depsgraph_get()
        ev = disp.evaluated_get(dg)
        me = ev.to_mesh()
        nf, ne = len(me.polygons), len(me.edges)
        ev.to_mesh_clear()
        n_steps = root.TESS_STEPS
        wire_ok = (r == {'FINISHED'} and disp.display_type == 'WIRE' and bd.has_border_modifier(disp)
                   and nf == 0 and ne == 4 * n_steps and len(disp.data.polygons) == n_steps * n_steps)
        check("Hardware Shade off: the surface is drawn by its border only (4 edges of the tessellation, no faces; "
              "its mesh keeps the faces)", wire_ok, f"{r} {disp.display_type} faces {nf} edges {ne} (steps {n_steps})")
        with ctx.temp_override(area=area, region=region):
            c = bpy.context
            o = r3d.view_location + Vector((0, 0, 1000 * k))
            o = W(350, 150, 500)
            plain = ctx.scene.ray_cast(dg, o, Vector((0, 0, -1)))
            rc = bd.scene_ray_cast(c, dg, o, Vector((0, 0, -1)))
            hit_back = rc[0] and pk.owner(rc[4].original if hasattr(rc[4], "original") else rc[4]) == back \
                and abs(rc[1].z / k + 100) < 1e-4
            px = lambda x, y, z: tuple(l2r(region, r3d, W(x, y, z)))
            inside_wire = pk.pick_object_at(c, px(350, 150, -100), "OBJECT")
            on_wire_border = pk.pick_object_at(c, px(400, 150, -100), "OBJECT")
        check("Hardware Shade off: the tools' ray casts still meet the surface, a click inside it picks nothing, a "
              "click on its border picks it", (not plain[0]) and hit_back and inside_wire is None and on_wire_border == back,
              f"plain {plain[0]} border-aware {rc[0]} {rc[1]} / inside {inside_wire and inside_wire.name} / "
              f"border {on_wire_border and on_wire_border.name}")
        r2 = bpy.ops.surfcore.toggle_shade()
        check("Hardware Shade on again: shaded, the border modifier removed",
              r2 == {'FINISHED'} and disp.display_type == 'TEXTURED' and bd.MOD not in disp.modifiers,
              f"{disp.display_type} {list(disp.modifiers.keys())}")
        # a trimmed surface with a hole: its border is the trim boundary, two closed loops
        tr = quad("bp_trim", 500, 800, 0, 300, 0)
        tr["sc_trim"] = json.dumps({"loops": [[(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)],
                                              [(0.4, 0.4), (0.4, 0.6), (0.6, 0.6), (0.6, 0.4)]]})
        root.rebuild_display(tr)
        pick([tr])
        bpy.ops.surfcore.toggle_shade()
        ctx.view_layer.update()
        td = root.display_child(tr)
        ev = td.evaluated_get(ctx.evaluated_depsgraph_get())
        me = ev.to_mesh()
        E = np.array([tuple(e.vertices) for e in me.edges], dtype=np.int64).reshape(-1, 2)
        P = np.array([tuple(v.co) for v in me.vertices]).reshape(-1, 3) / k
        nf = len(me.polygons)
        ev.to_mesh_clear()
        deg = np.bincount(E.reshape(-1), minlength=len(P)) if len(E) else np.zeros(0)
        used = np.nonzero(deg)[0]
        parent = {int(v): int(v) for v in used}

        def find(v):
            while parent[v] != v:
                parent[v] = parent[parent[v]]
                v = parent[v]
            return v
        for a_, b_ in E:
            parent[find(int(a_))] = find(int(b_))
        loops = len({find(int(v)) for v in used})
        xs = (round(float(P[used, 0].min() - X), 3), round(float(P[used, 0].max() - X), 3)) if len(used) else ()
        check("Hardware Shade off on a trimmed surface: its border is the trim boundary (two closed loops, outer "
              "x 530 .. 770 mm, no faces)", nf == 0 and loops == 2 and len(used) and (deg[used] == 2).all()
              and xs == (530.0, 770.0), f"faces {nf} loops {loops} x {xs}")
    finally:
        (r3d.view_perspective, r3d.view_rotation, r3d.view_location, r3d.view_distance,
         shading.show_xray) = keep


def t_variable_fillet_manipulators():
    """Variable fillet radius manipulators (Alias: Variable Fillets): the stations run s 0 .. 1 along the fillet
    with the radius law of the build; a radius point added at 0.5 (12 mm) rebuilds the fillet (contact 12 mm
    from the wall there) and goes into its history spec; removing it gives the plain start-end law; the hit
    test finds a manipulator's arc, its radius lines and the guide line (the theoretical intersection)."""
    from mathutils import Quaternion, Vector
    fr = sys.modules[M + ".filletradius"]
    X = 3000.0

    def quad(name, P):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in p) for p in P], None)
        o = root.create_cage("SMOKE_" + name, S, [ctx.collection])
        root.rebuild_display(o)
        return o
    floor = quad("vf_floor", [(X + 500, 0, 0), (X + 500, 300, 0), (X + 800, 0, 0), (X + 800, 300, 0)])
    wall = quad("vf_wall", [(X + 700, 0, 100), (X + 700, 300, 100), (X + 700, 0, -50), (X + 700, 300, -50)])
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, variable=True, radius=5 * k, end_radius=15 * k)
    ok, info = r == {'FINISHED'} and len(new) == 1 and fr.is_variable_fillet(new[0]), f"{r} {len(new)}"
    if not ok:
        check("Variable fillet manipulators: a variable fillet", False, info)
        return
    fil = new[0]
    keep = dict(fr._state)
    try:
        fr.load(fil.name)
        S = fr._state["stations"]
        law_ok = all(abs(rr - fr.radius_law(fr._state["points"], s)) < 1e-6 * k for s, rr in zip(S["s"], S["r"]))
        G = S["guide"] / k
        ok = (abs(S["s"][0]) < 1e-9 and abs(S["s"][-1] - 1) < 1e-9 and law_ok
              and np.allclose(G[:, 0], X + 700, atol=1e-3) and np.allclose(G[:, 2], 0, atol=1e-3))
        check("Variable fillet manipulators: stations s 0 .. 1 with the build's radius law, guide on the corner line",
              ok, f"s {S['s'][0]} .. {S['s'][-1]} law {law_ok} guide x {G[:, 0].min()} .. {G[:, 0].max()}")
        pts = sorted(fr._state["points"] + [(0.5, 12 * k)])
        applied = fr.apply_points(ctx, pts)
        spec = json.loads(fil["sc_build"])
        F = st.surface_world(fil.name)
        us = np.linspace(F[2][0], F[2][-1], 401)
        P = np.array(sc.surface_eval(F, [(u, v) for u in us for v in (F[3][0], F[3][-1])])[0]) / k
        low = P[np.abs(P[:, 2]) < 0.05]
        y_mid = 0.5 * (G[0, 1] + G[-1, 1])
        r_mid = X + 700 - low[np.argmin(np.abs(low[:, 1] - y_mid))][0]
        ok = applied and spec["mids"] == [[0.5, 12 * k]] and abs(r_mid - 12) < 0.1
        check("Variable fillet manipulators: a 12 mm point at 0.5 rebuilds the fillet (12 mm there) and its history spec",
              ok, f"{applied} {spec['mids']} r {r_mid:.4f} {fr._state['note']}")
        area, region = _view3d()
        hit_ok, hinfo = None, "no 3D view"
        if area is not None:
            r3d = area.spaces.active.region_3d
            view = (r3d.view_perspective, r3d.view_rotation.copy(), r3d.view_location.copy(), r3d.view_distance)
            try:
                r3d.view_perspective = 'PERSP'
                r3d.view_location = Vector(((X + 690) * k, 150 * k, 10 * k))
                r3d.view_rotation = Quaternion((0.6, 0.35, 0.35, 0.6)).normalized()
                r3d.view_distance = 500 * k
                r3d.update()
                arc, c, a, _b = fr.manipulator(fr._state["stations"], 0.5, 12 * k)
                q = fr._to_px(region, r3d, [arc[8], (c + a) / 2, fr._at(fr._state["stations"], 0.25, "guide")])
                hits = [fr.hit(region, r3d, p) for p in q]
                hit_ok = hits[0] == ("R", 1) and hits[1] == ("P", 1) and hits[2][0] == "G" and abs(hits[2][1] - 0.25) < 0.01
                hinfo = str(hits)
            finally:
                r3d.view_perspective, r3d.view_rotation, r3d.view_location, r3d.view_distance = view
        check("Variable fillet manipulators: the hit test finds the arc, the radius lines and the guide line", hit_ok, hinfo)
        removed = fr.apply_points(ctx, [pts[0], pts[-1]])
        spec = json.loads(fil["sc_build"])
        check("Variable fillet manipulators: removing the point gives the start-end fillet again",
              removed and spec["mids"] == [] and abs(spec["end_radius"] - 15 * k) < 1e-6 * k, str(spec.get("mids")))
    finally:
        fr._state.clear()
        fr._state.update(keep)


def t_structured_iges():
    """IGES structure as Alias 2027 imports it (alias_check/STRUCTURED_IGES_2027.md)."""
    imp = sys.modules[M + ".importing"]
    folder = os.path.join(os.path.expanduser("~"), "Documents", "surfcore", "alias_check")
    colls = {c.name for c in bpy.data.collections}
    seen = {o.name for o in bpy.data.objects}
    mats = {m.name for m in bpy.data.materials}
    try:
        for f in ("90_structured.igs", "91_structured_levels.igs"):
            bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=folder + "\\" + f)
        new = {o.name: o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")}

        def kids(n):
            return sorted(c.name for c in new[n].children if not c.get("sc_display")) if n in new else None
        ok = (kids("90_structured") == ["CRVE", "SRFC", "SRFD", "grp_AB"]
              and kids("grp_AB") == ["SRFB", "front_floor_long_name"]
              and kids("GOUTER") == ["INNER", "PLAIN1"] and "GINNER" not in new
              and all(new[n].get(imp.GROUP_KEY) for n in ("90_structured", "grp_AB", "91_structured_levels", "GOUTER")))
        check("Structured IGES: file and 402 groups as Alias (nested group flattened, names from 406/15 or label)",
              ok, f"{kids('90_structured')} {kids('grp_AB')} {kids('GOUTER')}")
        lay = {c[imp.LAYER_KEY]: c for c in bpy.data.collections if c.get(imp.LAYER_KEY)}
        where = {n: sorted(c.name for c in new[n].users_collection) for n in ("SRFB", "SRFC", "CRVE", "NONAME", "PLAIN1")}
        ok = (set(lay) >= {"body", "trims", "plain", "LEVEL40"}
              and where["SRFB"] == [lay["body"].name] and where["SRFC"] == [lay["trims"].name]
              and where["CRVE"] == [lay["trims"].name] and where["NONAME"] == [lay["LEVEL40"].name]
              and where["PLAIN1"] == [lay["plain"].name]
              and list(lay["plain"]["sc_layer_color"]) == [0.0, 0.0, 1.0] and "sc_layer_color" not in lay["LEVEL40"]
              and tuple(new["PLAIN1"].color[:3]) == (0.0, 0.0, 1.0))
        check("Structured IGES: levels as layers (406/3 names, LEVEL40, layer colour from an entity on it)", ok, str(where))
        lo, hi = _surf_box(new["SRFC"])
        ok = new["SRFD"].hide_get() and not new["SRFC"].hide_get() and abs(lo[0] - 300) < 1e-3 and abs(hi[0] - 400) < 1e-3
        check("Structured IGES: blanked entity hidden, geometry in place (SRFC x 300 .. 400 mm)", ok,
              f"{lo.round(4).tolist()} .. {hi.round(4).tolist()}")
    finally:
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for c in [c for c in bpy.data.collections if c.name not in colls and not c.objects]:
            bpy.data.collections.remove(c)
        for m in [m for m in bpy.data.meshes if m.users == 0]:
            bpy.data.meshes.remove(m)
        for m in [m for m in bpy.data.materials if m.name not in mats and m.users == 0]:
            bpy.data.materials.remove(m)


def t_cad_exchange():
    """IGES export with structure (round trip of the Alias structure files), taking over objects of the
    separate Surfcore IGES add-on, inside test of very long trim loops."""
    import os
    import tempfile
    imp = sys.modules[M + ".importing"]
    cadio = sys.modules[M + ".cadio"]
    cm_ = sys.modules[M + ".curves"]
    folder = os.path.join(os.path.expanduser("~"), "Documents", "surfcore", "alias_check")
    colls = {c.name for c in bpy.data.collections}
    seen = {o.name for o in bpy.data.objects}
    mats = {m.name for m in bpy.data.materials}
    out = os.path.join(tempfile.gettempdir(), "surfcore_smoke_export.igs")
    try:
        # 1. a very long trim loop (60 000 points) does not exhaust memory and tests right
        th = np.linspace(0, 2 * np.pi, 60000, endpoint=False)
        loop = np.c_[0.5 + 0.4 * np.cos(th), 0.5 + 0.4 * np.sin(th)]
        grid = np.random.default_rng(1).random((20000, 2))
        got = imp._inside_many(grid, [loop])
        want = np.hypot(grid[:, 0] - 0.5, grid[:, 1] - 0.5) < 0.4
        check("Trim display: inside test of a 60 000-point loop (blocks, no 52 GB matrix)",
              (got != want).sum() <= 2, int((got != want).sum()))
        # 2. structure round trip: import, export everything imported, import again
        for f in ("90_structured.igs", "91_structured_levels.igs"):
            bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=folder + "\\" + f)
        first = [o for o in bpy.data.objects if o.name not in seen]

        def summary(obs):
            d = {}
            for o in obs:
                if root.is_surface(o) or cm_.is_sc_curve(o):
                    col = cadio.object_color(o)
                    d[o.name] = (sorted(c.name for c in o.users_collection), o.hide_get(),
                                 tuple(round(c, 3) for c in col[0]) if col else None,
                                 o.parent.name if o.parent is not None and o.parent.parent is not None else "file")
            return d
        a = summary(first)
        for o in ctx.selected_objects:
            o.select_set(False)
        for o in first:
            o.select_set(True)
        r = bpy.ops.surfcore.export_iges('EXEC_DEFAULT', filepath=out, scope="ALL")   # hidden ones too
        for o in first:
            bpy.data.objects.remove(o)
        seen2 = {o.name for o in bpy.data.objects}
        bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=out)
        b = {n: v for n, v in summary([o for o in bpy.data.objects if o.name not in seen2]).items() if n in a}
        check("IGES export with structure: names, layers, groups, colours, hidden come back the same",
              r == {'FINISHED'} and a == b and len(a) == 10, {n: (a.get(n), b.get(n)) for n in set(a) | set(b)
                                                             if a.get(n) != b.get(n)})
        # 3. objects of the Surfcore IGES add-on become Surfcore surfaces / curves
        lay = next(c for c in bpy.data.collections if c.get(imp.LAYER_KEY) == "body")
        grp = bpy.data.objects.new("SMOKE_iges_group", None)
        lay.objects.link(grp)
        me = bpy.data.meshes.new("SMOKE_iges_face")
        me.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0)], [], [(0, 1, 2)])
        mat = bpy.data.materials.new("SMOKE_iges_mat")
        me.materials.append(mat)
        f = bpy.data.objects.new("SMOKE_iges_face", me)
        lay.objects.link(f)
        f.parent = grp
        pts = [(x * 100 * k, y * 100 * k + 7000 * k, 0.0) for x in (0, 1) for y in (0, 1)]
        f[cadio.FOREIGN_SURF] = json.dumps({"du": 1, "dv": 1, "ku": [0, 0, 1, 1], "kv": [0, 0, 1, 1], "nu": 2, "nv": 2, "w": None})
        f[cadio.FOREIGN_CV] = [c for p in pts for c in p]
        f[cadio.FOREIGN_TRIM] = json.dumps({"loops": [[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]]})
        cme = bpy.data.meshes.new("SMOKE_iges_curve")
        c = bpy.data.objects.new("SMOKE_iges_curve", cme)
        lay.objects.link(c)
        c[cadio.FOREIGN_CURVE] = json.dumps({"degree": 1, "knots": [0, 0, 1, 1], "w": None})
        c[cadio.FOREIGN_CV] = [0.0, 7000 * k, 0.0, 100 * k, 7100 * k, 0.0]
        s_new = cadio.adopt(ctx, f)
        c_new = cadio.adopt(ctx, c)
        disp = root.display_child(s_new)
        ok = (s_new.name == "SMOKE_iges_face" and root.is_surface(s_new) and "sc_trim" in s_new
              and s_new.parent == grp and lay in s_new.users_collection
              and disp is not None and disp.data.materials[0] == mat and "SMOKE_iges_face (IGES)" not in bpy.data.objects
              and cm_.is_sc_curve(c_new) and c_new.name == "SMOKE_iges_curve"
              and np.allclose(np.array(cm_.curve_tuple(c_new, True)[2]) / k, [(0, 7000, 0), (100, 7100, 0)]))
        check("Objects of the Surfcore IGES add-on become Surfcore surfaces / curves (name, layer, group, material, trim)",
              ok, (s_new.name, root.is_surface(s_new), s_new.parent and s_new.parent.name, c_new.name,
                   "trim", "sc_trim" in s_new, "layer", lay in s_new.users_collection,
                   "mat", disp is not None and [m.name for m in disp.data.materials],
                   "leftover", "SMOKE_iges_face (IGES)" in bpy.data.objects, "curve", cm_.is_sc_curve(c_new)
                   and np.round(np.array(cm_.curve_tuple(c_new, True)[2]) / k, 4).tolist()))
        bpy.data.materials.remove(mat)
    finally:
        if os.path.exists(out):
            os.remove(out)
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o)
        for cl in [cl for cl in bpy.data.collections if cl.name not in colls and not cl.objects]:
            bpy.data.collections.remove(cl)
        for m in [m for m in bpy.data.meshes if m.users == 0]:
            bpy.data.meshes.remove(m)
        for m in [m for m in bpy.data.materials if m.name not in mats and m.users == 0]:
            bpy.data.materials.remove(m)


def t_curve_trim():
    """Curve & COS Trim: history (the cutter moves), a curve on surface stays one, trimmed cutters."""
    se = sys.modules[M + ".surfedit"]

    def cage(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in p) for p in pts], None)
        ob = root.create_cage("SMOKE_tr_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def ends(ob):
        p = np.array(ce.world(ob)[2]) / k
        return p[0], p[-1]
    # 1. a line cut by a crossing line (top view), the left part kept; the cutter moves: the result follows
    A = mk("tr_a", [(0, 6000, 0), (100 / 3, 6000, 0), (200 / 3, 6000, 0), (100, 6000, 0)])
    B = mk("tr_b", [(60, 5950, 0), (60, 5980, 0), (60, 6020, 0), (60, 6050, 0)])
    seen = {o.name for o in bpy.data.objects}
    pick([A, B], where={A.name: (20 * k, 6000 * k, 0.0)})
    r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
    res = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
    T = res[0] if res else None
    p0, p1 = ends(T) if T else (None, None)
    check("Curve & COS Trim: the picked part (x 0 .. 60) kept, with history", r == {'FINISHED'} and T is not None
          and np.allclose(p0, (0, 6000, 0), atol=1e-6) and np.allclose(p1, (60, 6000, 0), atol=1e-6)
          and json.loads(T.get("sc_build", "{}")).get("tool") == "TRIM", str((p0, p1)))
    B.location.x += 10 * k
    ctx.view_layer.update()
    st.update_builds_using(B.name)
    p0, p1 = ends(T)
    check("Curve & COS Trim history: the cutter moves 10 mm, the trimmed end follows (x 70)",
          np.allclose(p1, (70, 6000, 0), atol=1e-6), str(p1))
    # 2. a curve on surface cut by a surface: the result stays a curve on the same surface
    pl = cage("plane", [(0, 6200, 0), (0, 6300, 0), (100, 6200, 0), (100, 6300, 0)])
    pts = [(x * k, 6250 * k, 0.0) for x in np.linspace(10, 90, 9)]
    uv = [(x / 100, 0.5) for x in np.linspace(10, 90, 9)]
    C = se._make_cos(ctx, "SMOKE_tr_cos", pts, uv, pl)
    wall = cage("wall", [(50, 6190, -10), (50, 6190, 10), (50, 6310, -10), (50, 6310, 10)])
    seen = {o.name for o in bpy.data.objects}
    pick([C, wall], where={C.name: (20 * k, 6250 * k, 0.0)})
    r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
    T2 = next((o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o), None)
    d = json.loads(T2["sc_cos"]) if T2 is not None and "sc_cos" in T2 else None
    ok = (d is not None and d["surface"] == pl.name and np.allclose(d["uv"][0], (0.1, 0.5), atol=1e-6)
          and np.allclose(d["uv"][-1], (0.5, 0.5), atol=1e-6))
    check("Curve & COS Trim: a curve on surface stays on its surface, its uv cut at the crossing (u 0.1 .. 0.5)",
          ok, d and (d["uv"][0], d["uv"][-1]))
    # 3. the cutter trimmed away where it would cross: no cut
    wall["sc_trim"] = json.dumps({"loops": [[[0.0, 0.0], [0.3, 0.0], [0.3, 1.0], [0.0, 1.0]]]})
    pick([C, wall], where={C.name: (20 * k, 6250 * k, 0.0)})
    r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
    check("Curve & COS Trim: a trimmed surface cuts only inside its trim", r == {'CANCELLED'}, r)


def t_curve_trim_several():
    """Curve & COS Trim with several curves (Alias 2027 help): plain picks are trimmed, Ctrl-picked objects cut;
    each curve keeps the part where it was picked; a curve that is not crossed is left alone."""
    pr = sys.modules[M + ".prompts"]

    def ends(ob):
        p = np.array(ce.world(ob)[2]) / k
        return p[0], p[-1]
    A = mk("trs_a", [(0, 6600, 0), (100 / 3, 6600, 0), (200 / 3, 6600, 0), (100, 6600, 0)])
    B = mk("trs_b", [(0, 6620, 0), (100 / 3, 6620, 0), (200 / 3, 6620, 0), (100, 6620, 0)])
    F = mk("trs_far", [(0, 6700, 0), (100 / 3, 6700, 0), (200 / 3, 6700, 0), (100, 6700, 0)])
    X = mk("trs_x", [(50, 6590, 0), (50, 6600, 0), (50, 6630, 0), (50, 6640, 0)])
    try:
        # A kept left of the cutter, B right of it, F not crossed; the cutter X picked with Ctrl (picked second)
        seen = {o.name for o in bpy.data.objects}
        pick([A, X, B, F], where={A.name: (20 * k, 6600 * k, 0.0), B.name: (80 * k, 6620 * k, 0.0),
                                  F.name: (50 * k, 6700 * k, 0.0)})
        pr.ctrl_picked.clear()
        pr.ctrl_picked.add(X.name)
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
        res = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        got = sorted([tuple(np.round(np.concatenate(ends(o)), 4)) for o in res])
        want = sorted([(0, 6600, 0, 50, 6600, 0), (50, 6620, 0, 100, 6620, 0)])
        check("Curve & COS Trim several: plain picks trimmed by the Ctrl-picked cutter, each at its picked part "
              "(x 0..50 and 50..100), an uncrossed curve left alone",
              r == {'FINISHED'} and len(res) == 2 and np.allclose(got, want, atol=1e-6)
              and all(json.loads(o.get("sc_build", "{}")).get("cutters") == [X.name] for o in res), (r, got))
        # the cutters are kept for the options window's re-run (no Ctrl state needed then)
        for o in res:
            bpy.data.objects.remove(o)
        seen = {o.name for o in bpy.data.objects}
        pick([A, X, B])
        pr.ctrl_picked.clear()
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), cutters=json.dumps([X.name]))
        res = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        check("Curve & COS Trim several: the cutters option trims both curves (no pick point: the longer part)",
              r == {'FINISHED'} and len(res) == 2, (r, len(res)))
        for o in res:
            bpy.data.objects.remove(o)
        # without Ctrl picks: the first pick is trimmed by the others (as before)
        seen = {o.name for o in bpy.data.objects}
        pick([A, X], where={A.name: (20 * k, 6600 * k, 0.0)})
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
        res = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        check("Curve & COS Trim without Ctrl picks: the first curve trimmed by the others",
              r == {'FINISHED'} and len(res) == 1 and np.allclose(ends(res[0])[1], (50, 6600, 0), atol=1e-6),
              res and ends(res[0]))
    finally:
        pr.ctrl_picked.clear()


def t_blend_toolbox():
    """Blend Curve Toolbox buttons (Alias 2027 help): Curve Degree, Shape Type and Constraint Continuity change the
    picked blend curves (or the blend edited in Blend Curve Edit, at its active blend point)."""
    be = sys.modules[M + ".blendedit"]
    ca = ce.new_curve(ctx, "SMOKE_btb_a", sc.curve_from_cvs([(60 * k, 100 * k, 0), (120 * k, 100 * k, 0)], 1, "uniform"))
    cb = ce.new_curve(ctx, "SMOKE_btb_b", sc.curve_from_cvs([(200 * k, 160 * k, 0), (200 * k, 220 * k, 0)], 1, "uniform"))
    pick([ca, cb])
    seen = {o.name for o in bpy.data.objects}
    bpy.ops.surfcore.blend_curve('EXEC_DEFAULT')
    new = [o for o in bpy.data.objects if o.name not in seen and o.type == 'CURVE']
    bl = new[0] if len(new) == 1 else None
    planes = []
    try:
        def cvs():
            flat = list(bl.get("sc_cv", []))
            return [(bl.matrix_world @ mathutils.Vector(flat[i:i + 3])) / k for i in range(0, len(flat), 3)]
        pick([bl])
        r = bpy.ops.surfcore.blend_curve_degree('EXEC_DEFAULT', degree="7")
        al = [(120, 100), (142.8500993, 100), (162.2980952, 100), (178.6771916, 109.0228644), (187.9695141, 115.9921063),
              (200, 128.2764286), (200, 142.8624256), (200, 160)]
        P = cvs()
        err = max((math.hypot(p.x - q[0], p.y - q[1]) for p, q in zip(P, al)), default=1e9) if len(P) == 8 else 1e9
        check("Blend Curve Degree 7 on a picked blend: Alias' 8 CVs (as Blend Curve Create at degree 7)",
              r == {'FINISHED'} and err < 1e-4, (r, len(P), err))
        bpy.ops.surfcore.blend_curve_degree('EXEC_DEFAULT', degree="5")
        r = bpy.ops.surfcore.blend_curve_shape('EXEC_DEFAULT', shape="TIGHT")
        P = cvs()
        check("Blend Curve Shape Type Tight on a picked blend: degree 5 again, tangent 27.382 mm as Alias",
              r == {'FINISHED'} and len(P) == 6 and abs(P[1].x - 147.381916) < 1e-3, (r, len(P), P and P[1].x))
        bpy.ops.surfcore.blend_curve_shape('EXEC_DEFAULT', shape="RELAXED")
        r = bpy.ops.surfcore.blend_constraint_continuity('EXEC_DEFAULT', level="G1")
        link = json.loads(bl["sc_blend"])
        P1 = cvs()
        # Alias 2027.1: G1 / G1 at Curve Degree 5 keeps 6 CVs (one span), P2 / P3 placed by its G1 rule
        _, _, Q1, _ = sc.blend_curve(sc.curve_from_cvs([(60 * k, 100 * k, 0), (120 * k, 100 * k, 0)], 1, "uniform"), "end",
                                     sc.curve_from_cvs([(200 * k, 160 * k, 0), (200 * k, 220 * k, 0)], 1, "uniform"), "start",
                                     "G1", "G1", 1.0, 1.0, tight=False, degree=5)
        dev = lambda R: max(math.dist(p, [c / k for c in q]) for p, q in zip(P1, R))     # either direction
        same = len(P1) == len(Q1) == 6 and min(dev(Q1), dev(Q1[::-1])) < 1e-4
        check("Blend Constraint G1 on a picked blend: both blend points G1, rebuilt with Alias' G1 / G1 rule (6 CVs)",
              r == {'FINISHED'} and (link["la"], link["lb"]) == ("G1", "G1") and same, (link["la"], link["lb"], len(P1)))
        # nothing picked, the blend edited in Blend Curve Edit: the active blend point (start) only
        pick([])
        ctx.scene[be.EDIT_PROP] = bl.name
        ctx.scene[be.ACTIVE_PROP] = 0
        r = bpy.ops.surfcore.blend_constraint_continuity('EXEC_DEFAULT', level="G2")
        link = json.loads(bl["sc_blend"])
        check("Blend Constraint G2 in Blend Curve Edit: only the active blend point (start) changes",
              r == {'FINISHED'} and (link["la"], link["lb"]) == ("G2", "G1"), (r, link["la"], link["lb"]))
        ctx.scene[be.EDIT_PROP] = ""
        r = bpy.ops.surfcore.blend_curve_degree('EXEC_DEFAULT', degree="3")
        check("Blend Curve Degree with nothing picked: cancelled", r == {'CANCELLED'}, r)
        # Blend Curve Planarize (Alias 2027 help): no plane picked, attached at both ends: a new reference plane
        # through the blend points holding the view direction (top view: vertical), the curve locked onto it; the
        # plane turned flat moves the curve back; the tool again unlocks it
        P0 = cvs()
        pick([bl])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.blend_curve_planarize('EXEC_DEFAULT', sc_view=(0.0, 0.0, -1.0))
        link = json.loads(bl["sc_blend"])
        pl = bpy.data.objects.get(link.get("plane", ""))
        planes.append(pl)
        P = cvs()
        d = mathutils.Vector((80, 60, 0)).normalized()
        off = max(abs((p - mathutils.Vector((120, 100, 0))).cross(d).z) for p in P)
        check("Blend Curve Planarize: a reference plane through the blend points along the view (top), every CV on it",
              r == {'FINISHED'} and pl is not None and pl.get("sc_construction") == "PLANE" and pl.name not in seen
              and off < 1e-4 and abs(P[0].x - 120) < 1e-4 and abs(P[-1].y - 160) < 1e-4, (r, off))
        if pl is not None:
            pl.rotation_euler = (pl.matrix_world.to_quaternion() @ mathutils.Quaternion((1, 0, 0), math.pi / 2)).to_euler()
            ctx.view_layer.update()
        P = cvs()
        err = max((p - q).length for p, q in zip(P, P0)) if len(P) == len(P0) else 1e9
        pick([bl])
        r2 = bpy.ops.surfcore.blend_curve_planarize('EXEC_DEFAULT', sc_view=(0.0, 0.0, -1.0))
        check("Blend Curve Planarize: turning the plane flat moves the locked curve back onto the blend's own plane; "
              "the tool again unlocks it",
              err < 1e-4 and r2 == {'FINISHED'} and "plane" not in json.loads(bl["sc_blend"]),
              (err, r2, max((p - q).length for p, q in zip(cvs(), P0)), [tuple(round(c, 5) for c in p) for p in P],
               [tuple(round(c, 5) for c in p) for p in P0], [round(x, 6) for x in pl.matrix_world.col[2]]))
        # Curve Knot Spacing as Alias 2027.1 (read over its MCP): Chord = the square root of the chord between the blend
        # points in cm (100 mm here: sqrt(10)), Uniform = 0 .. 1; tools reading the blend get those knots
        pick([bl])
        r = bpy.ops.surfcore.blend_curve_knot_spacing('EXEC_DEFAULT', spacing="CHORD")
        kc = root.curve_segments_world(bl)[0][1]
        r2 = bpy.ops.surfcore.blend_curve_knot_spacing('EXEC_DEFAULT', spacing="UNIFORM")
        ku = root.curve_segments_world(bl)[0][1]
        check("Curve Knot Spacing: Chord gives the parameter range 0 .. sqrt(10) (Alias: the root of the 10 cm chord), Uniform 0 .. 1",
              r == r2 == {'FINISHED'} and abs(kc[0]) < 1e-12 and abs(kc[-1] - math.sqrt(10.0)) < 1e-6 and abs(ku[-1] - 1.0) < 1e-12,
              (r, r2, kc[-1], ku[-1]))
        # Blend Constraint Dissociate (Alias' Blend Constraint Detach, read over the Alias 2027.1 MCP): the point
        # becomes a G0 point where it is, the blend is rebuilt with Alias' G0 rule and no longer follows that curve
        pick([bl])
        r = bpy.ops.surfcore.blend_constraint_dissociate('EXEC_DEFAULT', side="A")
        link = json.loads(bl["sc_blend"])
        P1 = cvs()
        _, _, Q0, _ = sc.blend_curve(sc.curve_from_cvs([(60 * k, 100 * k, 0), (120 * k, 100 * k, 0)], 1, "uniform"), "end",
                                     sc.curve_from_cvs([(200 * k, 160 * k, 0), (200 * k, 220 * k, 0)], 1, "uniform"), "start",
                                     "G0", link.get("lb", "G2"), 1.0, 1.0, tight=link.get("shape") == "TIGHT", degree=int(link.get("degree", 5)))
        dev = lambda R: max(math.dist(p, [c / k for c in q]) for p, q in zip(P1, R))
        check("Blend Constraint Dissociate (start): the start becomes G0, the blend rebuilt with Alias' G0 rule (as Alias 2027.1)",
              link.get("la") == "G0" and len(P1) == len(Q0) and min(dev(Q0), dev(Q0[::-1])) < 1e-4, (link.get("la"), len(P1)))
        ca.location.y += 10 * k
        ctx.view_layer.update()
        P2 = cvs()
        cb.location.y += 10 * k
        ctx.view_layer.update()
        P3 = cvs()
        ca.location.y -= 10 * k
        cb.location.y -= 10 * k
        ctx.view_layer.update()
        e2 = max((p - q).length for p, q in zip(P2, P1)) if len(P2) == len(P1) else 1e9
        check("Blend Constraint Dissociate (start): the blend stays when that curve moves, still follows the end curve",
              r == {'FINISHED'} and "fixed_a" in link and "fixed_b" not in link and e2 < 1e-6
              and abs((P3[-1] - P1[-1]).y - 10) < 1e-4, (r, e2, (P3[-1] - P1[-1]).y))
    finally:
        ctx.scene[be.EDIT_PROP] = ""
        if bl is not None:
            bpy.data.objects.remove(bl)
        for pl in planes:
            if pl is not None and pl.name in bpy.data.objects:
                bpy.data.objects.remove(pl)


def t_offset_min_span():
    """Curve & COS Offset's Min. Spans Length (Alias 2027 help; default 0.1 mm from Alias' prefs): Automatic splits
    no span into halves shorter than it."""
    A = mk("omin", [(0, 6800, 0), (20, 6812, 0), (40, 6788, 0), (60, 6812, 0), (80, 6788, 0), (100, 6800, 0)])
    out = {}
    try:
        for ms in (0.1, 30.0):
            seen = {o.name for o in bpy.data.objects}
            pick([A])
            r = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=2 * k, tolerance=0.0005 * k, min_span=ms * k,
                                              history=True, sc_view=(0.0, 0.0, 1.0))
            res = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            if r != {'FINISHED'} or len(res) != 1:
                out[ms] = (r, len(res))
                continue
            c = ce.world(res[0])
            ks = sorted(set(c[1][c[0]:len(c[1]) - c[0]]))
            pts = [np.array(sc.curve_eval(c, float(u), 0)[0]) / k for u in np.linspace(ks[0], ks[-1], 400)]
            L = sum(float(np.linalg.norm(b - a)) for a, b in zip(pts, pts[1:]))
            lens = []
            for lo, hi in zip(ks, ks[1:]):
                q = [np.array(sc.curve_eval(c, float(u), 0)[0]) / k for u in np.linspace(lo, hi, 40)]
                lens.append(sum(float(np.linalg.norm(b - a)) for a, b in zip(q, q[1:])))
            out[ms] = (len(ks) - 1, min(lens), L, json.loads(res[0]["sc_build"]).get("min_span"))
            bpy.data.objects.remove(res[0])
        a_, b_ = out.get(0.1), out.get(30.0)
        ok = (isinstance(a_, tuple) and isinstance(b_, tuple) and len(a_) == 4 and len(b_) == 4
              and a_[0] > b_[0] and b_[0] <= int(b_[2] // 30.0) + 3 and abs(b_[3] / k - 30.0) < 1e-6)
        check("Curve & COS Offset Min. Spans Length: 30 mm keeps fewer, longer spans than 0.1 mm (kept in the history)",
              ok, out)
    finally:
        pass


def t_curve_trim_keep_points():
    """Curve & COS Trim extra keep indicators (Alias 2027 help: Shift+click on a picked curve drops another
    indicator): a line cut by two crossing curves keeps the outer pieces clicked (x 0..30 and 70..100), as two
    curves, without history; the indicators are taken once and kept for the options window's re-run."""
    pr = sys.modules[M + ".prompts"]
    st = sys.modules[M + ".surftools"]
    A = mk("tkp_a", [(0, 6900, 0), (100 / 3, 6900, 0), (200 / 3, 6900, 0), (100, 6900, 0)])
    X1 = mk("tkp_x1", [(30, 6880, 0), (30, 6890, 0), (30, 6910, 0), (30, 6920, 0)])
    X2 = mk("tkp_x2", [(70, 6880, 0), (70, 6890, 0), (70, 6910, 0), (70, 6920, 0)])
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([A, X1, X2], where={A.name: (10 * k, 6900 * k, 0.0)})
        pr.ctrl_picked.clear()
        pr.ctrl_picked.update({X1.name, X2.name})
        st._keep_extra.clear()
        st._keep_extra[A.name] = [(90 * k, 6900 * k, 0.0)]
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
        res = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        got = sorted([tuple(np.round(np.concatenate([np.array(ce.world(o)[2])[[0, -1]].ravel() / k]), 4)) for o in res])
        want = sorted([(0, 6900, 0, 30, 6900, 0), (70, 6900, 0, 100, 6900, 0)])
        check("Curve & COS Trim with a Shift+click keep indicator: both outer pieces kept (x 0..30, 70..100), "
              "no history; the indicators used once",
              r == {'FINISHED'} and len(res) == 2 and np.allclose(got, want, atol=1e-6)
              and not any("sc_build" in o for o in res) and not st._keep_extra, (r, got))
    finally:
        st._keep_extra.clear()
        for o in [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]:
            bpy.data.objects.remove(o)
        for o in (A, X1, X2):
            bpy.data.objects.remove(o)


def t_freeform_curve_blend_surface_flow():
    """Freeform Curve Blend Surface Flow (Alias 2027 help; not compared in Alias): side 1 a curve on a flat plate
    running mostly along X: the blend leaves along the plate's other isoparm direction (Y), toward side 2."""
    Y = 11700
    pts = [(0, Y, 0), (0, Y + 100, 0), (100, Y, 0), (100, Y + 100, 0)]
    T = root.create_cage("SMOKE_ffs_plate", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                             [tuple(c * k for c in q) for q in pts], None), [ctx.collection])
    root.rebuild_display(T)
    se = se_mod()
    line = [(10 + 3 * i, Y + 20 + i, 0) for i in range(11)]
    a = se._make_cos(ctx, "SMOKE_ffs_cos", [tuple(c * k for c in q) for q in line],
                     [(q[0] / 100, (q[1] - Y) / 100) for q in line], T)
    b = mk("ffs_b", [(60, Y + 160, 20), (80, Y + 170, 20), (100, Y + 165, 30), (120, Y + 180, 20)])
    made = []
    try:
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.ffblend_click('EXEC_DEFAULT', a=a.name, b=b.name, fa=0.5, fb=0.5, align_a="SURFACE")
        new = [o for o in bpy.data.objects if o.name not in seen]
        made.extend(new)
        bl = next((o for o in new if root.BLEND_KEY in o), None)
        info = r
        ok = False
        if r == {'FINISHED'} and bl is not None:
            flat = list(bl[root.CV_KEY])
            P = np.array(root.to_world(bl, [tuple(flat[i:i + 3]) for i in range(0, len(flat), 3)])) / k
            d = P[1] - P[0]
            d = d / np.linalg.norm(d)
            info = [round(float(x), 6) for x in d]
            ok = abs(d[1] - 1) < 1e-6
        check("Freeform Curve Blend Surface Flow: side 1 leaves along the plate's V isoparm (+Y), toward side 2",
              ok, info)
    finally:
        for o in made + [a, b, T]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_freeform_curve_blend_align():
    """Freeform Curve Blend Side Alignment and Planar (Alias 2027 help; not compared in Alias): Connect on both sides
    gives a straight blend; Perpendicular leaves side 1 at right angles to its curve; Planar puts every CV on the
    plane through side 1's blend point holding its tangent and the chord (curves not in one plane)."""
    a = mk("ffa_a", [(0, 0, 0), (30, 0, 0), (60, 20, 0), (90, 0, 0)])
    b = mk("ffa_b", [(150, 60, 30), (180, 80, 30), (210, 70, 40), (240, 90, 30)])
    made = []

    def run(**kw):
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.ffblend_click('EXEC_DEFAULT', a=a.name, b=b.name, fa=0.5, fb=0.5, **kw)
        new = [o for o in bpy.data.objects if o.name not in seen]
        made.extend(new)
        bl = next((o for o in new if root.BLEND_KEY in o), None)
        if r != {'FINISHED'} or bl is None:
            return None
        flat = list(bl[root.CV_KEY])
        return np.array(root.to_world(bl, [tuple(flat[i:i + 3]) for i in range(0, len(flat), 3)])) / k
    try:
        P = run(align_a="CONNECT", align_b="CONNECT")
        c = (P[-1] - P[0]) / np.linalg.norm(P[-1] - P[0]) if P is not None else None
        off = max(np.linalg.norm(np.cross(p - P[0], c)) for p in P) if P is not None else 1e9
        check("Freeform Curve Blend Alignment Connect on both sides: a straight blend between the blend points",
              off < 1e-6, off)
        ta = np.array(sc.curve_eval(ce.world(a), 0.5 * (ce.world(a)[1][-1] + ce.world(a)[1][0]), 1)[1])
        P = run(align_a="PERPENDICULAR")
        dot = abs(float((P[1] - P[0]) @ ta)) / (np.linalg.norm(P[1] - P[0]) * np.linalg.norm(ta)) if P is not None else 1e9
        check("Freeform Curve Blend Alignment Perpendicular: side 1 leaves at right angles to its curve",
              dot < 1e-9, dot)
        P = run(planar=True, continuity_a="G2", continuity_b="G2")
        n = np.cross(ta, P[-1] - P[0]) if P is not None else None
        n = n / np.linalg.norm(n) if n is not None else None
        dev = max(abs(float((p - P[0]) @ n)) for p in P) if P is not None else 1e9
        P0 = run(continuity_a="G2", continuity_b="G2")
        dev0 = max(abs(float((p - P0[0]) @ n)) for p in P0) if P0 is not None else 0.0
        check("Freeform Curve Blend Planar: every CV on the plane of side 1's tangent and the chord (not planar "
              "without it)", dev < 1e-6 and dev0 > 1e-3, (dev, dev0))
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
        for o in (a, b):
            bpy.data.objects.remove(o)


def t_cos_same_uv():
    """New Curve on Surface (Alias 2027 help): a middle click places the next point with the last point's U, a right
    click with its V (the ray hit is stubbed: the clicks land at given surface points)."""
    cs = sys.modules[M + ".cos"]
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 7200 * k, 0), (0, 7300 * k, 0), (100 * k, 7200 * k, 0),
                                                  (100 * k, 7300 * k, 0)], None)
    surf = root.create_cage("SMOKE_cosuv", S, [ctx.collection])
    root.rebuild_display(surf)
    hits = [(20, 7220), (70, 7260), (40, 7290)]
    orig = cs.surface_under_mouse
    ob = None
    try:
        it = iter(hits)
        cs.surface_under_mouse = lambda c, m, only=None: (surf, (lambda h: (h[0] * k, h[1] * k, 0.0))(next(it)))
        m1 = cs.add_point(ctx, (0, 0))
        ob = cs.building(ctx)
        m2 = cs.add_point(ctx, (0, 0), "SAME_U")
        m3 = cs.add_point(ctx, (0, 0), "SAME_V")
        flat = list(ob[cs.UV_KEY]) if ob is not None else []
        uv = [flat[i:i + 2] for i in range(0, len(flat), 2)]
        su = json.loads(surf["sc_surface"])
        ok = (m1 is None and m2 is None and m3 is None and len(uv) == 3 and abs(uv[1][0] - uv[0][0]) < 1e-12
              and abs(uv[2][1] - uv[1][1]) < 1e-12 and abs(uv[1][1] - uv[0][1]) > 0.1 and abs(uv[2][0] - uv[1][0]) > 0.1)
        check("New Curve on Surface: middle click keeps the last point's U, right click its V", ok, uv)
    finally:
        cs.surface_under_mouse = orig
        ctx.scene[cs.BUILD_PROP] = ""
        if ob is not None and ob.name in bpy.data.objects:
            for ch in list(ob.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(ob)
        for ch in list(surf.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(surf)


def t_offset_plane_3d_alias():
    """Curve & COS Offset Plane Z / Y on a non-planar cubic against Alias 2027.1 (alias_check/OFFSET_2027.md,
    2026-12-12): the offset is the full 5 mm within the plane (it was shorter where the curve rises), the ends as
    Alias exactly, the curve within 0.15 mm of Alias' (both fits within the 0.1 mm tolerance)."""
    sc = ce._sc()
    P = [(60, -30, 0), (80, -10, 15), (105, -60, -10), (130, 0, 20), (150, -40, 5), (160, -20, -15)]
    c = ce.new_curve(ctx, "SMOKE_op3d", (3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], [(x * k, y * k, z * k) for x, y, z in P], None))
    alias = {
        "Z": ([0.0, 0.1881351, 0.7469708, 0.9977882, 1.0719011, 1.0917924, 1.1610272, 1.4270364, 2.0407603, 2.0796035, 2.4261823, 2.5999336, 2.6679345, 2.7752683, 2.8776127, 3.0483641],
              [[56.464466, -26.464466, 0.0], [60.325924, -22.583992, 2.681905], [74.65427, -13.365717, 8.736002], [89.393211, -21.050926, 7.18294], [99.983623, -30.621791, 2.850082], [103.534231, -32.586295, 1.347941], [105.196514, -32.782441, 1.064822], [108.5794, -31.655997, 2.296712], [117.070774, -22.447185, 7.529716], [125.49282, -14.433767, 11.236382], [134.760778, -15.29851, 11.343793], [139.987162, -17.859393, 11.501641], [145.726114, -22.290647, 7.986857], [148.826021, -23.755392, 4.506468], [150.297782, -23.960998, 0.630024], [151.295442, -23.685347, -5.861698], [153.995247, -21.072909, -11.384285], [155.527864, -17.763932, -15.0]]),
        "Y": ([0.0, 0.150871, 0.6135374, 0.932563, 0.945977, 1.0145735, 1.6768093, 1.9796734, 1.9969274, 2.044534, 2.3801552, 2.8335065],
              [[63.0, -30.0, -4.0], [65.779028, -26.844462, -1.833231], [77.375399, -17.761082, 4.475809], [89.627933, -30.565536, 0.395963], [98.578436, -36.841155, -3.252541], [102.924576, -37.582598, -3.778843], [110.437133, -38.876106, -4.511607], [120.995709, -28.946169, 1.681755], [128.8756, -20.048516, 5.976149], [132.278839, -20.007038, 6.38742], [135.651388, -21.677005, 6.407216], [142.866568, -30.799856, 3.094585], [151.209786, -29.298524, -8.40437], [155.527864, -20.0, -17.236068]]),
    }
    try:
        for pl, (kn, cvs) in alias.items():
            seen = {o.name for o in bpy.data.objects}
            pick([c])
            r = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', plane=pl, sc_view=(0.0, 0.0, 1.0), history=False)
            nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            info = [o.name for o in nn]
            ok = False
            if r == {'FINISHED'} and len(nn) == 1:
                mine = ce.world(nn[0])
                Q = np.array(mine[2]) / k
                ac = (3, [kn[0]] * 4 + kn[1:-1] + [kn[-1]] * 4, [tuple(float(v) * k for v in q) for q in cvs], None)
                dmax = 0.0
                for u in np.linspace(kn[0], kn[-1], 160):
                    p = np.array(sc.curve_eval(ac, float(u), 0)[0])
                    q = np.array(sc.curve_closest(mine, tuple(p))[1])
                    dmax = max(dmax, float(np.linalg.norm(p - q)) / k)
                e_end = max(float(np.abs(Q[0] - cvs[0]).max()), float(np.abs(Q[-1] - cvs[-1]).max()))
                ok, info = e_end < 1e-4 and dmax < 0.15, (e_end, dmax)
            check(f"Curve & COS Offset Plane {pl} on a 3D curve as Alias: 5 mm in the plane, ends exact, within 0.15 mm",
                  ok, info)
            for o in nn:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
    finally:
        for ch in list(c.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(c, do_unlink=True)


def t_offset_plane():
    """Curve & COS Offset's Offset Plane (Alias 2027 help): X / Y / Z offset within planes perpendicular to that axis
    (a line along X: Z gives an offset along Y, Y one along Z), whatever the view."""
    A = mk("oplane", [(0, 7400, 0), (100 / 3, 7400, 0), (200 / 3, 7400, 0), (100, 7400, 0)])
    got = {}
    try:
        for pl in ("Z", "Y"):
            seen = {o.name for o in bpy.data.objects}
            pick([A])
            r = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', plane=pl, sc_view=(1.0, 0.0, 0.0), history=False)
            nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            if r == {'FINISHED'} and len(nn) == 1:
                P = np.array(ce.world(nn[0])[2]) / k
                got[pl] = (float(np.ptp(P[:, 0])), float(np.abs(P[:, 1] - 7400).max()), float(np.abs(P[:, 2]).max()),
                           float(np.abs(P[:, 1] - 7400).min()), float(np.abs(P[:, 2]).min()))
            for o in nn:
                bpy.data.objects.remove(o)
        z, y = got.get("Z"), got.get("Y")
        check("Curve & COS Offset Plane Z: a line along X offset 5 mm along Y; Plane Y: along Z (view along X)",
              z is not None and y is not None and abs(z[1] - 5) < 1e-6 and abs(z[3] - 5) < 1e-6 and z[2] < 1e-9
              and abs(y[2] - 5) < 1e-6 and abs(y[4] - 5) < 1e-6 and y[1] < 1e-9, got)
        # Picked: a construction vector along (0, 1, 1) / sqrt 2: the offset within planes square to it (direction
        # (0, 1, -1) / sqrt 2, 5 mm); with history the offset follows when the vector turns to +Z
        from mathutils import Matrix
        tt = sys.modules[M + ".trimtool"]
        vob = tt.construction_vector(ctx, (0.0, 1.0, 1.0))
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', plane="PICKED", picked_vector=vob.name,
                                          sc_view=(1.0, 0.0, 0.0), history=True)
        nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        pk = None
        if r == {'FINISHED'} and len(nn) == 1:
            P = np.array(ce.world(nn[0])[2]) / k
            dv = P[0] - np.array([0, 7400, 0])
            pk = [round(float(x), 4) for x in dv]
            vob.matrix_world = Matrix.Translation(vob.matrix_world.translation)     # arrow along +Z now
            ce.update_offset_build(nn[0], json.loads(nn[0]["sc_build"]))
            P2 = np.array(ce.world(nn[0])[2]) / k
            pk2 = [round(float(x), 4) for x in P2[0] - np.array([0, 7400, 0])]
            for o in nn:
                bpy.data.objects.remove(o)
        bpy.data.objects.remove(vob)
        ok = (pk is not None and abs(abs(pk[1]) - 5 / 2 ** 0.5) < 1e-4 and abs(pk[1] + pk[2]) < 1e-4 and abs(pk[0]) < 1e-6
              and abs(abs(pk2[1]) - 5) < 1e-4 and abs(pk2[2]) < 1e-6)
        check("Curve & COS Offset Plane Picked: square to a construction vector (0, 1, 1); history follows the vector",
              ok, (r, pk, pk2 if pk else None))
    finally:
        bpy.data.objects.remove(A)


def t_revolve_options():
    """Revolve (Alias 2027 help): Segments divide the sweep into surfaces of equal angle that meet edge to edge;
    Pitch lifts the end by pitch x sweep / 360 along the axis (a helix; not compared in Alias); Axis Options Global
    revolves about the world axis instead of the curve's pivot."""
    A = mk("rev_o", [(20, 7600, 0), (20, 7610, 0), (25, 7620, 0), (30, 7630, 0)])
    made = []

    def run(**kw):
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.revolve('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made.extend(o for o in bpy.data.objects if o.name not in seen)
        return r, [np.array(se_mod().sworld(o)[6]).reshape(se_mod().sworld(o)[4], se_mod().sworld(o)[5], 3) / k
                   for o in new]
    try:
        r, S = run(axis="Y", sweep=360.0, segments=4)
        ok = r == {'FINISHED'} and len(S) == 4
        gap = max(float(np.abs(S[i][:, -1] - S[(i + 1) % 4][:, 0]).max()) for i in range(4)) if ok else 1e9
        check("Revolve Segments 4: four surfaces of 90 degrees meeting edge to edge (and closing the turn)",
              ok and gap < 1e-6, (r, len(S), gap))
        r, S = run(axis="Y", sweep=360.0, pitch=10 * k)
        lift = float((S[0][:, -1] - S[0][:, 0])[:, 1].mean()) if S else 1e9
        check("Revolve Pitch 10 mm: the end of a full turn 10 mm along the axis from its start", r == {'FINISHED'}
              and len(S) == 1 and abs(lift - 10) < 1e-6, (r, lift))
        r, S = run(axis="Y", sweep=720.0, segments=1, pitch=10 * k)
        lift = float((S[-1][:, -1] - S[0][:, 0])[:, 1].mean()) if len(S) == 2 else 1e9
        check("Revolve 720 degrees with a pitch: two turns (two segments), 20 mm along the axis", r == {'FINISHED'}
              and len(S) == 2 and abs(lift - 20) < 1e-6, (r, len(S), lift))
        r, S = run(axis="Y", sweep=180.0, axis_space="GLOBAL")
        rad = float(np.hypot(S[0][0, -1][0], S[0][0, -1][2])) if S else 0.0
        check("Revolve Axis Options Global: about the world Y axis (the first CV 20 mm from it ends at x = -20)",
              r == {'FINISHED'} and abs(rad - 20) < 1e-6 and abs(S[0][0, -1][0] + 20) < 1e-6, (r, rad))
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o)
        bpy.data.objects.remove(A)


def t_draft_length_mode():
    """Multi-Surface Draft (Alias 2027 help; not compared in Alias): Length Mode Projected makes the offset along
    the pull direction equal Length with a 20 degree draft; Flip Angle tilts to the other side."""
    C = mk("dlm", [(0, 7900, 0), (40, 7900, 0), (80, 7900, 0), (120, 7900, 0)])
    made = []
    try:
        far = {}
        for key, kw in (("proj", {"length_mode": "PROJECTED"}), ("def", {}), ("flip", {"flip_angle": True})):
            pick([C])
            r, new = _new_surface(bpy.ops.surfcore.draft, pull="Z", angle=20.0, length=10 * k, **kw)
            made.extend(new)
            if r == {'FINISHED'} and len(new) == 1:
                W = se_mod().sworld(new[0])
                P = np.array(W[6]) / k
                off = P[(np.abs(P[:, 2]) > 1e-2) | (np.abs(P[:, 1] - 7900) > 1e-2)]
                far[key] = np.array([0.0, off[:, 1].mean() - 7900, off[:, 2].mean()]) if len(off) else np.zeros(3)
        ok = len(far) == 3
        if ok:
            ok = (abs(far["proj"][2] - 10) < 2e-3 and abs(np.linalg.norm(far["def"]) - 10) < 2e-3
                  and abs(far["def"][1] + far["flip"][1]) < 2e-3 and abs(far["def"][1]) > 1)
        check("Draft Length Mode Projected: 10 mm along the pull with 20 deg; Flip Angle tilts the other way", ok,
              {kk: np.round(v, 4).tolist() for kk, v in far.items()})
        # Double Sided + Single Surface (Alias 2027 help, default off): one surface, degree 1 across, the curve on it
        pick([C])
        r, new = _new_surface(bpy.ops.surfcore.draft, pull="Z", angle=20.0, length=10 * k, double_sided=True,
                              single_surface=True)
        made.extend(new)
        ok2, info2 = r == {'FINISHED'} and len(new) == 1, (r, len(new))
        if ok2:
            W = se_mod().sworld(new[0])
            d_on = max(sc.surface_closest(W, (x * k, 7900 * k, 0.0))[2] / k for x in (10, 60, 110))
            P = np.array(W[6]).reshape(W[4], W[5], 3) / k
            span = float(np.linalg.norm(P[0, -1] - P[0, 0])) if W[5] == 2 else float(np.linalg.norm(P[-1, 0] - P[0, 0]))
            ok2 = 1 in (W[0], W[1]) and 2 in (W[4], W[5]) and d_on < 2e-3 and abs(span - 20) < 2e-3
            info2 = (W[0], W[1], W[4], W[5], d_on, span)
        check("Draft Double Sided + Single Surface: one surface through the curve, 20 mm across, degree 1", ok2, info2)
    finally:
        for o in made:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o)
        for ch in list(C.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(C)


def t_primitive_sphere_cube():
    """Sphere Type Self Inflated Cube (Alias 2024 help: six quartic single-span surfaces stitched into a shell) and
    Object Degree 3 for Plane / Cube (Alias: 1 or 3); not compared in Alias (Surfcore's fit). Radius 50 mm."""
    res = {}
    seen = {o.name for o in bpy.data.objects}
    r = bpy.ops.surfcore.primitive('EXEC_DEFAULT', kind="SPHERE", sphere_type="CUBE", size=50 * k)
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
    c = np.array(ctx.scene.cursor.location) / k
    if r == {'FINISHED'} and len(new) == 6:
        Ss = [root.surface_tuple(o, True) for o in new]
        uv = [(i / 20.0, j / 20.0) for i in range(21) for j in range(21)]
        err, outward = 0.0, True
        for S in Ss:
            pts, nrm = sc.surface_eval(S, uv)
            d = np.array(pts) / k - c
            err = max(err, float(np.abs(np.linalg.norm(d, axis=1) - 50.0).max()))
            outward &= bool(np.all(np.einsum('ij,ij->i', d, np.array(nrm)) > 0))
        edges = []
        for S in Ss:
            G = np.array(S[6]).reshape(5, 5, 3)
            edges += [G[0], G[-1], G[:, 0], G[:, -1]]
        shared = sum(1 for i in range(24) for j in range(i + 1, 24)
                     if np.allclose(edges[i], edges[j], atol=1e-12) or np.allclose(edges[i], edges[j][::-1], atol=1e-12))
        shells = {o.get("sc_shell") for o in new}
        res["cube"] = ([tuple(S[:2]) + tuple(S[4:6]) for S in Ss][0], round(err, 4), outward, shared,
                       len(shells) == 1 and None not in shells)
    else:
        res["cube"] = (r, len(new))
    for o in new:
        coll = bpy.data.collections.get(o.get("sc_shell", ""))
        for ch in list(o.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)
        if coll is not None and not coll.objects:
            bpy.data.collections.remove(coll)
    for kind, n in (("PLANE", 1), ("CUBE", 6)):
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.primitive('EXEC_DEFAULT', kind=kind, object_degree="3", size=50 * k)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
        Ss = [root.surface_tuple(o, True) for o in new]
        flat = all(float(np.ptp(np.array(S[6]) @ np.array(sc.surface_eval(S, [(0.5, 0.5)])[1][0]))) < 1e-9 for S in Ss)
        res[kind] = (r, len(new), sorted({tuple(S[:2]) + tuple(S[4:6]) for S in Ss}), flat)
        for o in new:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
    cu = res["cube"]
    ok = (len(cu) == 5 and cu[0] == (4, 4, 5, 5) and cu[1] < 0.1 and cu[2] and cu[3] == 12 and cu[4]
          and res["PLANE"] == ({'FINISHED'}, 1, [(3, 3, 4, 4)], True) and res["CUBE"] == ({'FINISHED'}, 6, [(3, 3, 4, 4)], True))
    check("Primitives: Self Inflated Cube six quartic 1-span patches in a shell (within 0.1 mm of r 50, outward, 12 "
          "shared edges); Plane / Cube Object Degree 3: bicubic, flat", ok, res)


def t_primitive_options():
    """Primitives (Alias defaults: degree 3, 8 sections, sweep 360, cylinder caps 2) and their options from the
    Alias 2027 help (not compared in Alias): a half cylinder of degree 2 with 4 sections and no caps; a cone without
    its cap; a sphere of degree 5 with 6 sections (3 spans along)."""
    cur = tuple(ctx.scene.cursor.location)
    ctx.scene.cursor.location = (0.0, 8100 * k, 0.0)
    made, res = [], {}
    try:
        for key, kw in (("cyl", dict(kind="CYLINDER")), ("half", dict(kind="CYLINDER", degree=2, sections=4, sweep=180.0,
                                                                     caps=0)),
                        ("cone", dict(kind="CONE", caps=0)), ("sph", dict(kind="SPHERE", degree=5, sections=6))):
            seen = {o.name for o in bpy.data.objects}
            bpy.ops.surfcore.primitive('EXEC_DEFAULT', size=50 * k, height=100 * k, **kw)
            new = [o for o in bpy.data.objects if o.name not in seen]
            made.extend(new)
            srf = [o for o in new if root.is_surface(o)]
            res[key] = [(d["du"], d["dv"], d["nu"], d["nv"]) for d in (json.loads(o["sc_surface"]) for o in srf)]
            if key == "half":
                P = np.array(se_mod().sworld(srf[0])[6]) / k
                res["half_y"] = (round(float(P[:, 1].min() - 8100), 4), round(float(P[:, 0].min()), 4),
                                 round(float(P[:, 0].max()), 4))
        ok = (len(res["cyl"]) == 3 and res["cyl"][0][:2] == (3, 3) and res["cyl"][0][2] == 11
              and res["half"] == [(2, 2, 6, 3)] and len(res["cone"]) == 1 and res["sph"][0][:2] == (5, 5)
              and res["sph"][0][3] == 8 and abs(res["half_y"][0]) < 1e-3 and abs(res["half_y"][1] + 50) < 1e-3
              and abs(res["half_y"][2] - 50) < 1e-3)
        check("Primitives: cylinder 3 x 3 with 8 spans and two caps (Alias defaults); half cylinder degree 2, 4 "
              "sections, no caps; cone without cap; sphere degree 5, 6 sections", ok, res)
        # Torus Relative Size (Alias' Axis Ratio 0.2): major 50 mm -> minor 10 mm (outer radius 60, height 20)
        seen = {o.name for o in bpy.data.objects}
        bpy.ops.surfcore.primitive('EXEC_DEFAULT', kind="TORUS", size=50 * k, relative=True)
        new = [o for o in bpy.data.objects if o.name not in seen]
        made.extend(new)
        tor = [o for o in new if root.is_surface(o)]
        ext = None
        if len(tor) == 1:
            S = se_mod().sworld(tor[0])
            uv = [(S[2][S[0]] + (S[2][-S[0] - 1] - S[2][S[0]]) * a, S[3][S[1]] + (S[3][-S[1] - 1] - S[3][S[1]]) * b)
                  for a in np.linspace(0, 1, 97) for b in np.linspace(0, 1, 97)]
            Q = np.array(sc.surface_eval(S, uv)[0]) / k - np.array([0.0, 8100.0, 0.0])
            ext = (round(float(np.hypot(Q[:, 0], Q[:, 1]).max()), 3), round(float(Q[:, 2].max() - Q[:, 2].min()), 3))
        check("Primitive Torus Relative Size: minor radius 0.2 x 50 mm (outer radius 60 mm, height 20 mm)",
              ext is not None and abs(ext[0] - 60) < 0.05 and abs(ext[1] - 20) < 0.05, ext)
    finally:
        ctx.scene.cursor.location = cur
        for o in made:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o)


def t_extrude_path():
    """Extrude along a path (Alias' Extrude, 2027 help; not compared in Alias): a 20 mm line across the start of a
    path turning from +X to +Y. Tube: the profile turns with the path (the last row along X, 20 mm long, on the
    path's end); Flat: translated (the last row along Y); the profile picked nearer the path's end reverses it."""
    path = mk("ep_path", [(0, 8300, 0), (50, 8300, 0), (100, 8350, 0), (100, 8400, 0)])
    prof = mk("ep_prof", [(0, 8290, 0), (0, 8310, 0)], 1)
    made, res = [], {}
    try:
        for style in ("TUBE", "FLAT"):
            pick([prof, path])
            r, new = _new_surface(bpy.ops.surfcore.extrude, along="PATH", style=style)
            made.extend(new)
            if r == {'FINISHED'} and len(new) == 1:
                W = se_mod().sworld(new[0])
                H = np.array(W[6]).reshape(W[4], W[5], 3) / k
                res[style] = (H[0], H[-1])
        ok = len(res) == 2
        if ok:
            t0, t1 = res["TUBE"]
            f0, f1 = res["FLAT"]
            ok = (np.allclose(t0[[0, -1]], [[0, 8290, 0], [0, 8310, 0]], atol=1e-3)
                  and np.allclose(sorted(t1[[0, -1], 0]), [90, 110], atol=0.01) and np.allclose(t1[[0, -1], 1], 8400, atol=0.01)
                  and np.allclose(f1[[0, -1]], [[100, 8390, 0], [100, 8410, 0]], atol=1e-3))
        check("Extrude along a path: Tube turns the profile with the path, Flat translates it", ok,
              {kk: np.round(np.array(v)[:, [0, -1]], 3).tolist() for kk, v in res.items()})
    finally:
        for o in made:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o)
        for o in (prof, path):
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)


def t_fit_scan_refit():
    """Fit Scan (Alias defaults Keep Originals on, Match Surface on, Proximity 0) and Refit Surfaces (Minimum Degree,
    Keep Originals off), Alias 2027 help, not compared in Alias: a flat bicubic patch fitted to scan points on a
    tilted plane z = x / 10; outliers 500 mm above are ignored with a proximity limit of 50 mm; a bilinear patch
    refitted with Minimum Degree 3 becomes bicubic on the plane."""
    def patch(name, deg):
        n = deg + 1
        pts = [(100 * i / deg * k, (8500 + 100 * j / deg) * k, 0.0) for i in range(n) for j in range(n)]
        kn = [0.0] * n + [1.0] * n
        ob = root.create_cage(name, (deg, deg, kn, kn, n, n, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    verts = [(x * k, (8500 + y) * k, x / 10 * k) for x in np.linspace(1, 99, 15) for y in np.linspace(1, 99, 15)]
    verts += [(50 * k, 8550 * k, 500 * k), (30 * k, 8520 * k, 500 * k)]
    me = bpy.data.meshes.new("SMOKE_scan")
    me.from_pydata(verts, [], [])
    scan = bpy.data.objects.new("SMOKE_scan", me)
    ctx.collection.objects.link(scan)
    A = patch("SMOKE_fit_a", 3)
    B = patch("SMOKE_fit_b", 1)
    made = []

    def z_err(ob):
        W = se_mod().sworld(ob)
        P = np.array(W[6]) / k
        return float(np.abs(P[:, 2] - P[:, 0] / 10).max()), W[0], W[1]
    try:
        res = {}
        for key, kw in (("near", {"proximity": 50 * k}), ("all", {})):
            seen = {o.name for o in bpy.data.objects}
            pick([A, scan])
            r = bpy.ops.surfcore.fit_scan('EXEC_DEFAULT', **kw)
            new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
            made.extend(o.name for o in bpy.data.objects if o.name not in seen)
            res[key] = (r == {'FINISHED'}, len(new), z_err(new[0])[0] if new else None)
        a_flat = float(np.abs(np.array(se_mod().sworld(A)[6])[:, 2]).max()) < 1e-9
        me.clear_geometry()                     # Refit has no proximity limit: the scan without the outliers
        me.from_pydata(verts[:-2], [], [])
        pick([B, scan])
        r = bpy.ops.surfcore.refit_surfaces('EXEC_DEFAULT', min_degree=3, max_points=225)
        eb, du, dv = z_err(B)
        ok = (res["near"][:2] == (True, 1) and res["near"][2] < 0.01 and res["all"][2] > 1.0 and a_flat
              and r == {'FINISHED'} and (du, dv) == (3, 3) and eb < 0.01)
        check("Fit Scan: proximity limit ignores outliers, Keep Originals leaves the original; Refit Surfaces "
              "raises to Minimum Degree 3 and fits in place", ok, (res, a_flat, r, eb, du, dv))
    finally:
        for n in made + [A.name, B.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
        bpy.data.objects.remove(scan)
        bpy.data.meshes.remove(me)


def t_project_curves_intersect_first():
    """Project Create Curves (Alias 2027 help, prefs: Match Original on; Curve Fit degree 3, 1 span) and Intersect
    On First Surface (not compared in Alias)."""
    def plate(name, pts):
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(x * k for x in p) for p in pts],
                                     None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A = plate("SMOKE_pj_a", [(0, 8700, 0), (0, 8800, 0), (100, 8700, 0), (100, 8800, 0)])
    B = plate("SMOKE_pj_b", [(50, 8700, -50), (50, 8800, -50), (50, 8700, 50), (50, 8800, 50)])
    C = mk("pj_c", [(10, 8720, 30), (30, 8760, 30), (50, 8740, 30), (70, 8780, 30), (90, 8750, 30)])
    made, res = [], {}
    try:
        for key, op, kw, objs in (
                ("match", bpy.ops.surfcore.project, dict(direction="Z", create="CURVES"), [C, A]),
                ("fit", bpy.ops.surfcore.project, dict(direction="Z", create="CURVES", curve_method="FIT", degree=5,
                                                        spans=1), [C, A]),
                ("first", bpy.ops.surfcore.intersect, dict(on="FIRST"), [A, B]),
                ("both", bpy.ops.surfcore.intersect, dict(), [A, B])):
            seen = {o.name for o in bpy.data.objects}
            pick(objs)
            r = op('EXEC_DEFAULT', **kw)
            new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            made.extend(o.name for o in bpy.data.objects if o.name not in seen)
            info = []
            for o in new:
                d = json.loads(o["sc_curve"])
                info.append((d.get("degree", d.get("deg")), "sc_cos" in o))
            res[key] = (r == {'FINISHED'}, info)
            if key in ("match", "fit") and new:
                W = ce.world(new[0])
                res[key] += (round(float(np.abs(np.array(W[2])[:, 2]).max() / k), 4), len(W[2]))
        ok = (res["match"][0] and res["match"][1] == [(3, False)] and res["match"][2] < 0.01 and res["match"][3] == 5
              and res["fit"][1] == [(5, False)] and res["fit"][3] == 6
              and res["first"][0] and len(res["first"][1]) == 1 and len(res["both"][1]) == 2)
        check("Project Create Curves (Match Original: degree 3, 2 spans, on the plate; Curve Fit 5 / 1); Intersect "
              "On First Surface: one curve, On Both: two", ok, res)
    finally:
        for n in made + [A.name, B.name, C.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_tube_periodic():
    """Tubular Offset Surface Structure Periodic (Alias 2027 help, prefs: V degree 5, V spans 8, Seam Angle 0; not
    compared in Alias): around a free straight curve the tube is degree 5 around with 8 spans, every point at the
    radius (10 mm) from the axis; Seam Angle 90 turns the seam by 90 degrees."""
    C = mk("tp_c", [(0, 8900, 0), (100, 8900, 0)], 1)
    made, res = [], {}
    try:
        for key, kw in (("p0", {}), ("p90", {"seam_angle": 90.0})):
            pick([C])
            r, new = _new_surface(bpy.ops.surfcore.tube, radius=10 * k, periodic=True, **kw)
            made.extend(o.name for o in new)
            if r == {'FINISHED'} and len(new) == 1:
                W = se_mod().sworld(new[0])
                ku, kv = W[2], W[3]
                uv = [(ku[0] + (ku[-1] - ku[0]) * a, kv[0] + (kv[-1] - kv[0]) * b)
                      for a in (0.3, 0.6) for b in np.linspace(0, 1, 37)]
                P = np.array(sc.surface_eval(W, uv)[0]) / k
                rad = np.hypot(P[:, 1] - 8900, P[:, 2])
                seam = np.array(sc.surface_eval(W, [(ku[0] + 0.5 * (ku[-1] - ku[0]), kv[0])])[0][0]) / k
                res[key] = (W[1], W[5], float(np.abs(rad - 10).max()), seam[1:] - np.array([8900, 0]))
        ok = len(res) == 2
        if ok:
            a0, a1 = res["p0"][3], res["p90"][3]
            ang = float(np.degrees(np.arccos(np.clip(a0 @ a1 / np.linalg.norm(a0) / np.linalg.norm(a1), -1, 1))))
            ok = (res["p0"][:2] == (5, 13) and res["p0"][2] < 0.02 and res["p90"][2] < 0.02 and abs(ang - 90) < 0.5)
        check("Tubular Offset Periodic: degree 5 x 8 spans around, on the 10 mm radius; Seam Angle 90 turns the seam",
              ok, {kk: (v[0], v[1], round(v[2], 5), np.round(v[3], 3).tolist()) for kk, v in res.items()})
    finally:
        for n in made + [C.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_tube_periodic_alias():
    """Tubular Offset Periodic as Alias 2027.1 (alias_check/TUBULAR_OFFSET_2027.md, 2026-12-11): a flat plate
    (normal +z) and a curve on surface at x 100 running +y (Alias: the plate's isoparam) (side = n x t = -x). Radius 10, V Degree 5, V Spans 8: the
    tube runs exactly the line's length (no 1 mm extension, unlike the single-span tube); V = 0 lies on minus the
    normal (Seam Angle 0) turned by the Seam Angle toward the normal (30: at -60 degrees in (side, normal)),
    V grows toward +side; at the knots the section lies on the radius (Alias' periodic circle)."""
    P, C = _tubular_plate()             # plate x, y 0 .. 200 (normal +z), curve on surface at x 100 running +y
    made, res, bad = [], {}, []
    try:
        for key, seam in (("s0", 0.0), ("s30", 30.0)):
            pick([C])
            r, new = _new_surface(bpy.ops.surfcore.tube, radius=10 * k, periodic=True, seam_angle=seam,
                                  trim_type="OFF")
            made.extend(o.name for o in new)
            if not (r == {'FINISHED'} and len(new) == 1):
                bad.append((key, r, len(new)))
                continue
            W = se_mod().sworld(new[0])
            ku, kv = W[2], W[3]
            u0, u1, v0, v1 = ku[0], ku[-1], kv[0], kv[-1]
            ends = np.array(sc.surface_eval(W, [(u0, v0), (u1, v0)])[0]) / k
            a = math.radians(-90.0 + seam)
            want0 = np.array([100 - 10 * math.cos(a), 0.0, 10 * math.sin(a)])     # side = -x, normal = +z
            p0 = ends[0]
            nxt = np.array(sc.surface_eval(W, [(u0, v0 + 0.02 * (v1 - v0))])[0][0]) / k
            a1 = math.radians(-90.0 + seam + 0.02 * 360.0)
            want1 = np.array([100 - 10 * math.cos(a1), 0.0, 10 * math.sin(a1)])
            knots = sorted(set(round(x, 9) for x in kv if v0 <= x <= v1))
            ring = np.array(sc.surface_eval(W, [(0.5 * (u0 + u1), x) for x in knots])[0]) / k
            rad = np.hypot(ring[:, 0] - 100, ring[:, 2])
            res[key] = (W[1], len(knots) - 1, round(float(ends[0][1]), 4), round(float(ends[1][1]), 4),
                        round(float(np.abs(p0 - want0).max()), 4), round(float(np.abs(nxt - want1).max()), 3),
                        round(float(np.abs(rad - 10).max()), 5))
        ok = not bad and all(v[0] == 5 and v[1] == 8 and abs(v[2]) < 1e-3 and abs(v[3] - 200) < 1e-3 and v[4] < 1e-3
                             and v[5] < 0.05 and v[6] < 1e-4 for v in res.values()) and len(res) == 2
        check("Tubular Offset Periodic as Alias 2027.1: degree 5 x 8 spans around, the line's length (no extension), "
              "V = 0 on minus the normal turned by the Seam Angle, V toward +side, on the radius at the knots",
              ok, (res, bad))
    finally:
        for n in made + [C.name, P.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_tube_groove_offset_alias():
    """Tubular Offset Groove with Normal Offset as Alias 2027.1 (alias_check/TUBULAR_OFFSET_2027.md): radius 10 on a
    flat plate, curve on surface at x 100 (+y; side -x, normal +z). Alias cuts the groove out of a degree-5 arc
    fitted from 10 degrees past where the offset circle meets the plate, 0.0045 in its parameter before the
    intersections, and keeps that V range: the first three section CVs (relative to the offset centre) and the V
    range against Alias' for Normal Offset -3, 3 and 5 (within 0.015 mm, 2e-4)."""
    want = {-3: (0.034255, [(9.47601, 3.19451), (12.11955, -4.64921), (6.22118, -13.99651)]),
            3: (0.053638, [(9.57804, -2.87405), (8.04683, -7.97581), (3.21765, -11.72513)]),
            5: (0.064975, [(8.71357, -4.90642), (6.57709, -8.70032), (2.47211, -11.15946)])}
    so, c = _tubular_plate()
    made, res, worst = [], {}, 0.0
    try:
        for noff, (a, al) in want.items():
            pick([c])
            r, new = _new_surface(bpy.ops.surfcore.tube, surface="GROOVE", radius=10 * k, normal_offset=noff * k,
                                  trim_type="OFF")
            made.extend(o.name for o in new)
            if not (r == {'FINISHED'} and len(new) == 1):
                res[noff] = (r, len(new))
                worst = 1e9
                continue
            W = st.surface_world(new[0].name)
            G = np.array(W[6]).reshape(W[4], W[5], 3) / k
            ring = [(float(q[0]) - 100.0, float(q[2]) - noff) for q in G[0]]
            err = max(max(abs(p_[0] - w[0]), abs(p_[1] - w[1])) for p_, w in zip(ring[:3], al))
            kv = W[3]
            rerr = max(abs(kv[0] - a), abs(kv[-1] - (1 - a)))
            res[noff] = (W[0], W[1], round(err, 5), round(rerr, 6))
            worst = max(worst, err / 0.015, rerr / 2e-4)
    finally:
        for n in made + [c.name, so.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Tubular Offset Groove with Normal Offset -3 / 3 / 5 as Alias 2027.1: section within 0.015 mm, V range as Alias",
          worst < 1.0, res)


def t_tube_curved_alias():
    """Tubular Offset on a curved floor as Alias 2027.1 (alias_check/TUBULAR_OFFSET_2027.md): floor degree 2
    (z = 120 t (1 - t), x 5500 .. 5800, 307.8 mm along), a curve on surface at y 150 running +x (side +y). Tube
    and Groove, radius 10: both run past the curve's ends by 0.5 % of its length (1.54 mm; was a fixed 1 mm), so
    the first section CVs lie within 0.1 mm of Alias' (seam, then up the side as Alias'); the tube's normals point
    toward its axis as Alias' (du x dv at the middle CV along Alias' (-1.1949, 44.7791, -10.6547))."""
    pts = [(5500, 0, 0), (5500, 300, 0), (5650, 0, 60), (5650, 300, 60), (5800, 0, 0), (5800, 300, 0)]
    S = (2, 1, [0, 0, 0, 1, 1, 1], [0, 0, 1, 1], 3, 2, [tuple(c * k for c in q) for q in pts], None)
    se = sys.modules[M + ".surfedit"]
    want = {"TUBE": [(5501.1842, 157.0685, -7.0598), (5498.5499, 164.1041, -0.5405), (5493.1658, 162.1475, 12.7852)],
            "GROOVE": [(5498.4721, 140.0008, -0.3455), (5501.0024, 139.8875, -6.6081), (5503.3037, 145.4912, -12.3035)]}
    res, worst, made = {}, 0.0, []
    for kind, al in want.items():
        so = root.create_cage("SMOKE_tcfloor", S, [ctx.collection])
        root.rebuild_display(so)
        uv = [(t, 0.5) for t in np.linspace(0, 1, 41)]
        c = se._make_cos(ctx, "SMOKE_tcline", sc.surface_eval(S, uv)[0], uv, so)
        ctx.view_layer.update()
        new = []
        try:
            pick([c])
            r, new = _new_surface(bpy.ops.surfcore.tube, surface=kind, radius=10 * k, trim_type="OFF")
            if not (r == {'FINISHED'} and len(new) == 1):
                res[kind] = (r, len(new))
                worst = 1e9
                continue
            W = st.surface_world(new[0].name)
            G = np.array(W[6]).reshape(W[4], W[5], 3) / k
            err = max(float(np.abs(G[0][j] - np.array(q)).max()) for j, q in enumerate(al))
            res[kind] = round(err, 4)
            worst = max(worst, err / 0.1)
            if kind == "TUBE":
                i, j = W[4] // 2, W[5] // 2
                nrm = np.cross(G[i + 1, j] - G[i - 1, j], G[i, j + 1] - G[i, j - 1])
                a = np.array([-1.1949, 44.7791, -10.6547])
                cos_ = float(nrm @ a / np.linalg.norm(nrm) / np.linalg.norm(a))
                res["normal"] = round(cos_, 5)
                if cos_ < 0.999:
                    worst = 1e9
        finally:
            for o in new + [c, so]:
                if o.name in bpy.data.objects:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
    check("Tubular Offset on a curved floor as Alias 2027.1: ends 0.5 % of the curve past its ends (first section "
          "CVs within 0.1 mm), tube normals toward the axis", worst < 1.0, res)


def t_measure_alias():
    """Measuring as Alias 2027.1 (alias_check/LOCATORS_2027.md; Alias' AlRadialLocator, AlMinmaxLocator,
    AlDeviationLocator, AlCurve.length over the MCP): two cubic curves A (2 spans) and B, a degree-2 bump S1 and a
    bilinear S2. Radius (curvature radius and centre), Curve to Curve both ways, Curve to Surface, Surface to Surface
    both ways (min and max exact, not the samples'), the deviation of a point of A to B, and Mass Properties' curve
    length (exact, not a polyline): all within 1e-4 mm of Alias'."""
    msr = sys.modules[M + ".measure"]

    def surf(name, du, rows):
        pts = [tuple(c * k for c in q) for row in rows for q in row]
        S = (du, 1, [0.0] * (du + 1) + [1.0] * (du + 1), [0, 0, 1, 1], du + 1, 2, pts, None)
        ob = root.create_cage("SMOKE_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def P(q):
        return [tuple(c * k for c in p) for p in q]
    a = ce.new_curve(ctx, "SMOKE_msA", (3, [0, 0, 0, 0, 1, 2, 2, 2, 2], P([(9000, 0, 0), (9080, 50, 0), (9160, -30, 20),
                                                                           (9240, 40, 10), (9300, 0, 0)]), [1.0] * 5))
    b = ce.new_curve(ctx, "SMOKE_msB", (3, [0, 0, 0, 0, 1, 1, 1, 1], P([(9000, 20, 10), (9120, 80, 5), (9220, 10, 30),
                                                                        (9300, 30, -10)]), [1.0] * 4))
    s1 = surf("msS1", 2, [[(9000, -50, -40), (9000, 350, -40)], [(9150, -50, 20), (9150, 350, 20)],
                          [(9300, -50, -40), (9300, 350, -40)]])
    s2 = surf("msS2", 1, [[(9000, -50, 60), (9000, 350, 80)], [(9300, -50, 100), (9300, 350, 90)]])
    ctx.view_layer.update()
    made, res, bad = [], {}, []

    def cmp(tag, got, want, tol=1e-4):
        res[tag] = got
        if not all(abs(g - w) < tol for g, w in zip(np.ravel(got), np.ravel(want))):
            bad.append(tag)
    try:
        wa, wb = ce.world(a), ce.world(b)
        for tag, c, u, R, C in (("R A 0.4", wa, 0.4, 112.022632, (9074.72125, -86.03964, 18.05473)),
                                ("R A 1.3", wa, 1.3, 404.394296, (9150.41418, 139.056, -368.4549)),
                                ("R B 0.55", wb, 0.55, 581.186099, (9130.11104, -235.80575, -497.25944))):
            kk, _p, cen = msr.curvature_at(c, u)
            cmp(tag, [round(1 / kk / k, 6)] + [round(float(x) / k, 5) for x in cen], [R, *C], 2e-4)
        for tag, op, obs, want in (("CC AB", bpy.ops.surfcore.dev_curve_curve, [a, b], (8.145823, 33.123511)),
                                   ("CC BA", bpy.ops.surfcore.dev_curve_curve, [b, a], (8.145823, 33.123511)),
                                   ("CS A S1", bpy.ops.surfcore.dev_curve_surface, [a, s1], (19.043565, 37.359604)),
                                   ("SS S1 S2", bpy.ops.surfcore.dev_surface_surface, [s1, s2], (85.906418, 138.743464)),
                                   ("SS S2 S1", bpy.ops.surfcore.dev_surface_surface, [s2, s1], (85.906418, 132.300015))):
            pick(obs)
            seen = {o.name for o in bpy.data.objects}
            r = op('EXEC_DEFAULT')
            new = [o for o in bpy.data.objects if o.name not in seen]
            made.extend(o.name for o in new)
            d = [json.loads(o["sc_locator"])["value"] for o in new if "sc_locator" in o]
            if r != {'FINISHED'} or not d:
                bad.append(tag)
                res[tag] = r
                continue
            cmp(tag, (round(d[0]["min"], 6), round(d[0]["max"], 6)), want)
        q = np.array(sc.curve_eval(wa, 0.7, 0)[0])
        ub, pb = sc.curve_closest(wb, tuple(q))
        cmp("deviation A 0.7", (round(float(np.linalg.norm(np.array(pb) - q)) / k, 6), round(ub, 6)), (28.179299, 0.367997))
        pick([a, b])
        bpy.ops.surfcore.mass_properties('EXEC_DEFAULT')
        txt = bpy.data.texts["Surfcore Mass Properties"].as_string()
        got = [float(x) for x in re.findall(r"length ([0-9.]+) mm", txt)]
        cmp("Mass Properties lengths", sorted(got), sorted([313.765702, 308.832391]))
    finally:
        for n in made + [a.name, b.name, s1.name, s2.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Radius, Curve to Curve / Curve to Surface / Surface to Surface (exact min / max), point deviation and "
          "Mass Properties length as Alias 2027.1 (1e-4 mm)", not bad, f"off: {bad} {res}")



def t_closest_point_alias():
    """Locators > Closest Point as Alias 2027.1 (2026-12-13; Bezier curve CVs (0, -400, 0) (30, -300, 0)
    (70, -400, 0) (100, -320, 0) mm): from (50, -300, 0) "T52.1345" (the exact minimum 52.134499 at t 0.4538);
    from (70, -300, 40) the global minimum at the end point, "T53.8516", Projected in the Top view "P36.0555";
    Alias' option box: Length True (default) / Projected."""
    msr = sys.modules[M + ".measure"]
    made, res = [], {}
    try:
        c = ce.new_curve(ctx, "SMOKE_cpa", (3, [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
                                            [(0.0, -400 * k, 0.0), (30 * k, -300 * k, 0.0), (70 * k, -400 * k, 0.0),
                                             (100 * k, -320 * k, 0.0)], None))
        made.append(c.name)
        ctx.view_layer.update()
        for q in ((50, -300, 0), (70, -300, 40)):
            ob = msr.make_closest(ctx, c, np.array(q, dtype=float) * k)
            made.append(ob.name)
            res[q] = json.loads(ob[msr.LOC_KEY])["label"]
        d = json.loads(ob[msr.LOC_KEY])
        d["length"] = "PROJECTED"
        ob[msr.LOC_KEY] = json.dumps(d)

        class _RV:
            view_rotation = __import__("mathutils").Quaternion()
            is_perspective = False
        res["projected"] = msr._projected(ob, d, _RV(), ctx.scene)[1]
    finally:
        for n in made:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Closest Point as Alias 2027.1 (T52.1345, the global minimum T53.8516, Projected P36.0555)",
          res.get((50, -300, 0)) == "T52.1345" and res.get((70, -300, 40)) == "T53.8516"
          and res.get("projected") == "P36.0555", res)


def t_line_tangent_two():
    """Line Tangent From/to Curve as Alias 2027.1 (compared 2026-12-13 on two keypoint circles, centre (20, -350)
    r 15 and (80, -350) r 10, mm): both picked at the top: the outer tangent (21.25, -335.05217) - (80.83333,
    -340.03478); the first at the top, the second at the bottom: the inner tangent (26.25, -336.36411) - (75.83333,
    -359.09059); Alias' line runs exactly between the tangent points (degree 1, 1 span)."""
    cv_ = sys.modules[M + ".curves"]
    sc = root.sc
    obs, res, bad = [], {}, []
    try:
        c1 = ce.new_curve(ctx, "SMOKE_lt_c1", sc.circle_open((20 * k, -350 * k, 0.0), (35 * k, -350 * k, 0.0),
                                                              (0.0, 0.0, 1.0), 6, 4))
        c2 = ce.new_curve(ctx, "SMOKE_lt_c2", sc.circle_open((80 * k, -350 * k, 0.0), (90 * k, -350 * k, 0.0),
                                                              (0.0, 0.0, 1.0), 6, 4))
        obs += [c1, c2]
        ctx.view_layer.update()
        w1 = cv_.curve_tuple(c1, world=True)
        w2 = cv_.curve_tuple(c2, world=True)
        cases = {"outer": ((20, -335), (80, -340), ((21.25, -335.05217), (80.83333, -340.03478))),
                 "inner": ((20, -335), (80, -360), ((26.25, -336.36411), (75.83333, -359.09059)))}
        for name, (p1, p2, want) in cases.items():
            ln = ce.new_curve(ctx, "SMOKE_lt_" + name, (1, [0.0, 0.0, 1.0, 1.0],
                                                        [(p1[0] * k, p1[1] * k, 0.0), (p2[0] * k, p2[1] * k, 0.0)],
                                                        None))
            obs.append(ln)
            ctx.view_layer.update()
            u1 = sc.curve_closest(w1, (p1[0] * k, p1[1] * k, 0.0))[0]
            u2 = sc.curve_closest(w2, (p2[0] * k, p2[1] * k, 0.0))[0]
            cv_.set_ref(ln, 0, c1.name, u1)
            cv_.set_ref(ln, 1, c2.name, u2)
            loc = [tuple(ln.matrix_world.inverted() @ mathutils.Vector((p[0] * k, p[1] * k, 0.0))) for p in (p1, p2)]
            crv = cv_._construct(ln, "LTAN2", loc, {"normal": [0.0, 0.0, 1.0]}, None, sc)
            got = [tuple(round(c / k, 5) for c in (ln.matrix_world @ mathutils.Vector(p))[:2]) for p in crv[2]]
            res[name] = (crv[0], got)
            if crv[0] != 1 or len(got) != 2 or any(abs(a - b) > 1e-4 for g, w in zip(got, want)
                                                   for a, b in zip(g, w)):
                bad.append(name)
    finally:
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Line Tangent From/to Curve as Alias 2027.1 (outer and inner tangent of two circles by the pick sides)",
          not bad, f"off: {bad} {res}")



def t_place_alias():
    """Place as Alias 2027.1 (2026-12-13, Place Tool Control fields typed, defaults Delete points on, Set Local
    Axis of From Object on, Keep original off): the cubic (0, -400, 0) (40, -400, 0) (40, -380, 0) (20, -370, 0) mm,
    From (0, -400, 0) / (40, -400, 0) / (40, -380, 0), To (100, -300, 20) / (100, -270, 60) / (130, -300, 20):
    Alias moved it (no copy) to (100, -300, 20) (100, -276, 52) (120, -276, 52) (130, -288, 36) and set its local
    axes to the rows (0, .6, .8) (1, 0, 0) (0, .8, -.6) (rotation 180, -53.13, 90), pivot at the To origin."""
    pts = [(0, -400, 0), (40, -400, 0), (40, -380, 0), (20, -370, 0)]
    want = [(100, -300, 20), (100, -276, 52), (120, -276, 52), (130, -288, 36)]
    c = ce.new_curve(ctx, "SMOKE_place_a", (3, [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
                                            [tuple(x * k for x in p) for p in pts], None))
    res = {}
    try:
        ctx.view_layer.update()
        v = lambda p: tuple(x * k for x in p)
        r = bpy.ops.surfcore.place_click('EXEC_DEFAULT', pairs=3, objects=json.dumps([c.name]),
                                         from_origin=v((0, -400, 0)), from_vector=v((40, -400, 0)),
                                         from_plane=v((40, -380, 0)), to_origin=v((100, -300, 20)),
                                         to_vector=v((100, -270, 60)), to_plane=v((130, -300, 20)))
        ctx.view_layer.update()
        got = [tuple(round(x / k, 5) for x in p) for p in ce.world(c)[2]]
        R = c.matrix_world.to_3x3()
        axes = [tuple(round(R[i][j], 6) for i in range(3)) for j in range(3)]      # local X, Y, Z in world
        org = tuple(round(x / k, 5) for x in c.matrix_world.translation)
        copies = [o.name for o in bpy.data.objects if o.name.startswith("SMOKE_place_a") and o.name != c.name
                  and o.get("sc_curve")]
        res = {"r": r, "cvs": got, "axes": axes, "origin": org, "copies": copies}
        ok = (r == {'FINISHED'} and all(abs(a - b) < 1e-4 for g, w in zip(got, want) for a, b in zip(g, w))
              and all(abs(a - b) < 1e-6 for g, w in zip(axes, [(0, .6, .8), (1, 0, 0), (0, .8, -.6)])
                      for a, b in zip(g, w))
              and all(abs(a - b) < 1e-4 for a, b in zip(org, (100, -300, 20))) and not copies)
    finally:
        for nm in [o.name for o in bpy.data.objects if o.name.startswith("SMOKE_place_a") and o.parent is None]:
            o = bpy.data.objects.get(nm)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Place as Alias 2027.1 (three point pairs: CVs, local axes and pivot of the placed curve, moved not copied)",
          ok, res)



def t_insert_cos_alias():
    """Insert Type Curve On Surface as Alias 2027.1 (2026-12-13): on INSERT_2027.md's bicubic surface (u knots
    0 0 0 1 3 3 3, 5 x 4 CVs) a click on the u = 0 edge and U = 2 (ABS) gave a curve on surface of degree 1 from
    (u 2, v 0) to (u 2, v 1), not in a trim, and left the surface as it was. Surfcore's At is a fraction of the
    range: 2/3."""
    Z = [[0, 5, 8, 3], [4, 12, 10, 6], [2, 9, 14, 8], [0, 6, 10, 5], [1, 4, 7, 2]]
    pts = [((10 + 30 * i) * k, (-410 + 30 * j) * k, Z[i][j] * k) for i in range(5) for j in range(4)]
    S0 = (3, 3, [0, 0, 0, 0, 1, 3, 3, 3, 3], [0, 0, 0, 0, 1, 1, 1, 1], 5, 4, pts, None)
    ob = root.create_cage("SMOKE_inscos", S0, [ctx.collection])
    root.rebuild_display(ob)
    res, made = {}, [ob.name]
    try:
        ctx.view_layer.update()
        before = root.surface_tuple(ob, world=True)
        seen = {o.name for o in bpy.data.objects}
        for o in ctx.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        ctx.view_layer.objects.active = ob
        r = bpy.ops.surfcore.surface_insert('EXEC_DEFAULT', direction="U", at=2.0 / 3.0, insert_type="COS")
        new = [o for o in bpy.data.objects if o.name not in seen and o.get("sc_cos")]
        made += [o.name for o in new]
        after = root.surface_tuple(ob, world=True)
        uv = json.loads(new[0]["sc_cos"])["uv"] if len(new) == 1 else []
        res = {"r": r, "n": len(new), "uv0": uv[0] if uv else None, "uv1": uv[-1] if uv else None,
               "same": list(before[2]) == list(after[2]) and np.allclose(before[6], after[6], atol=1e-9)}
        ok = (r == {'FINISHED'} and len(new) == 1 and res["same"]
              and np.allclose(uv[0], (2.0, 0.0), atol=1e-6) and np.allclose(uv[-1], (2.0, 1.0), atol=1e-6)
              and all(abs(p[0] - 2.0) < 1e-6 for p in uv))        # At is a float32 option
    finally:
        for nm in made:
            o = bpy.data.objects.get(nm)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Insert Type Curve On Surface as Alias 2027.1 (the isoparm u = 2 as a curve on surface from v 0 to 1, the "
          "surface unchanged)", ok, res)



def t_pick_by_name_alias():
    """Pick by name as Alias 2027.1 (2026-12-13, Pick Object prompt, cc_ka picked): typing cc_kb picked it too (2 picked
    curves), typing cc_kb again unpicked it, "cc_k*" toggled each of the four (cc_ka off, the other three on)."""
    pk = sys.modules[M + ".picking"]
    obs = [mk(f"pbn_{c}", [(0, 10 * i, 0), (10, 10 * i, 0)], 1) for i, c in enumerate("abcd")]
    res = []
    try:
        ctx.view_layer.update()
        pick(obs[:1])
        state = lambda: "".join("1" if o.select_get() else "0" for o in obs)
        for text in ("SMOKE_pbn_b", "SMOKE_pbn_b", "SMOKE_pbn_*"):
            bpy.ops.surfcore.pick_by_name('EXEC_DEFAULT', text=text)
            res.append(state())
    finally:
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Pick by name as Alias 2027.1: a typed name toggles (adds, then unpicks); a wildcard toggles each match",
          res == ["1100", "1000", "0111"], res)



def t_selection_set_alias():
    """Selection Set as Alias 2027.1 (2026-12-13): Create Selection Set from cc_ka + cc_kb gave "set" (Multiple,
    2 members), from cc_kc "set#2"; Pick > Selection Set with the name typed picked both, typed again unpicked them;
    Exclusive left out an object already in another set."""
    pk = sys.modules[M + ".picking"]
    sc = ctx.scene
    saved = {k: sc.get(k) for k in (pk.SELSET_KEY, pk.SELSET_EXCL)}
    obs = [mk(f"sst_{c}", [(0, 10 * i, 0), (10, 10 * i, 0)], 1) for i, c in enumerate("abc")]
    res = {}
    try:
        for k in saved:
            if k in sc:
                del sc[k]
        ctx.view_layer.update()
        pick(obs[:2])
        bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT')
        pick(obs[2:])
        bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT')
        pick(obs[1:2])
        bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT', members="EXCLUSIVE")
        sets = pk._sets(sc)
        res["sets"] = {k: sorted(v) for k, v in sets.items()}
        pick([])
        state = lambda: "".join("1" if o.select_get() else "0" for o in obs)
        bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
        res["t1"] = state()
        bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
        res["t2"] = state()
        bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="ADD", name="set#2")
        res["add"] = state()
    finally:
        for k, v in saved.items():
            if v is None:
                sc.pop(k, None)
            else:
                sc[k] = v
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    a, b, c = (o for o in ("SMOKE_sst_a", "SMOKE_sst_b", "SMOKE_sst_c"))
    check("Selection Set as Alias 2027.1: sets named set, set#2, set#3; Exclusive leaves out an object of another set",
          res.get("sets") == {"set": [a, b], "set#2": [c], "set#3": []}, res.get("sets"))
    check("Selection Set: the typed name picks the set, typed again unpicks it; Add adds",
          (res.get("t1"), res.get("t2"), res.get("add")) == ("110", "000", "001"), res)



def t_untrim_alias():
    """Untrim as Alias 2027.1 (2026-12-13, alias_check/TRIM_2027.md): a plane trimmed twice (curve on surface at
    u 0.375, then one at v 0.5455). Last (default): back to the first trim, the second curve stays, free; Last with
    Used in Trim: only the second curve is deleted, the first stays in the trim; All with Used in Trim: the surface is
    whole and the first curve is deleted."""
    tt = sys.modules[M + ".trimtool"]
    se = sys.modules[M + ".surfedit"]
    st = ctx.scene.surfcore_trim
    saved = (st.three_d, st.method, st.vector, st.trim_type)
    made = []
    res = {}
    try:
        st.three_d, st.trim_type = False, "KEEP"
        pts = [(200 * i, y, 0) for i in range(2) for y in (7000, 7110)]
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        d = root.create_cage("SMOKE_ut_plane", S, [ctx.collection])
        root.rebuild_display(d)
        made.append(d.name)

        def cos_line(name, uv):
            c = se._make_cos(ctx, name, sc.surface_eval(root.surface_tuple(d, True), uv)[0], uv, d)
            made.append(c.name)
            return c.name

        def trim(keep_uv):
            T = tt.TrimSession()
            T.add_surface(ctx, d)
            T.add_selector(d.name, keep_uv, "KEEP")
            return T.apply(ctx, "KEEP")[0]

        def box():
            dc = root.display_child(d)
            vs = np.array([dc.matrix_world @ v.co for v in dc.data.vertices]) / k
            return tuple(np.round(vs.min(axis=0)[:2], 1)) + tuple(np.round(vs.max(axis=0)[:2], 1))

        c1 = cos_line("SMOKE_ut_c1", [(0.375, t) for t in np.linspace(0, 1, 5)])
        trim((0.8, 0.5))
        c2 = cos_line("SMOKE_ut_c2", [(t, 0.5455) for t in np.linspace(0, 1, 5)])
        trim((0.8, 0.8))
        res["two"] = box()
        used = lambda n: bpy.data.objects.get(n) is not None and bool(bpy.data.objects[n].get("sc_cos_used"))
        alive = lambda n: bpy.data.objects.get(n) is not None
        pick([d])
        bpy.ops.surfcore.untrim('EXEC_DEFAULT')
        res["last"] = (box(), used(c1), alive(c2), used(c2))
        trim((0.8, 0.8))
        pick([d])
        bpy.ops.surfcore.untrim('EXEC_DEFAULT', delete_used=True)
        res["last_used"] = (box(), used(c1), alive(c2))
        pick([d])
        bpy.ops.surfcore.untrim('EXEC_DEFAULT', stages="ALL", delete_used=True)
        res["all_used"] = ("sc_trim" in d, alive(c1))
    finally:
        st.three_d, st.method, st.vector, st.trim_type = saved
        for n in reversed(made):
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    first = (75.0, 7000.0, 200.0, 7110.0)
    check("Untrim as Alias 2027.1: two trims leave x 75 .. 200 above y 7060",
          res.get("two") == (75.0, 7060.0, 200.0, 7110.0), res.get("two"))
    check("Untrim Last: back to the first trim; the second curve on surface stays, free again",
          res.get("last") == (first, True, True, False), res.get("last"))
    check("Untrim Last with Used in Trim: only the last stage's curve is deleted, the first stays in the trim",
          res.get("last_used") == (first, True, False), res.get("last_used"))
    check("Untrim All with Used in Trim: the surface is whole and the first curve is deleted",
          res.get("all_used") == (False, False), res.get("all_used"))


def t_closest_deviation_locators():
    """Closest Point and Deviation locators as Alias 2027 (help pages: Closest Point measures from a point to the
    closest point on a curve, surface or mesh, Length True / Projected; Deviation from a point on the first curve to
    the closest point on the second, slid along the first). Deviation of A at 0.7 to B = Alias' AlDeviationLocator
    (28.179299, B at 0.367997, alias_check/LOCATORS_2027.md), measured again when A moves and when the locator
    slides; Closest Point to a curve, a surface and a mesh: the true minimum (perpendicular, not above dense samples),
    Projected along z: the distance in the xy plane (0 over the mesh)."""
    msr = sys.modules[M + ".measure"]
    pk = sys.modules[M + ".picking"]

    def P(q):
        return [tuple(c * k for c in p) for p in q]
    a = ce.new_curve(ctx, "SMOKE_dlA", (3, [0, 0, 0, 0, 1, 2, 2, 2, 2], P([(9000, 0, 0), (9080, 50, 0), (9160, -30, 20),
                                                                           (9240, 40, 10), (9300, 0, 0)]), [1.0] * 5))
    b = ce.new_curve(ctx, "SMOKE_dlB", (3, [0, 0, 0, 0, 1, 1, 1, 1], P([(9000, 20, 10), (9120, 80, 5), (9220, 10, 30),
                                                                        (9300, 30, -10)]), [1.0] * 4))
    rows = [[(9000, -50, -40), (9000, 350, -40)], [(9150, -50, 20), (9150, 350, 20)], [(9300, -50, -40), (9300, 350, -40)]]
    S = (2, 1, [0.0] * 3 + [1.0] * 3, [0, 0, 1, 1], 3, 2, [tuple(c * k for c in q) for row in rows for q in row], None)
    s1 = root.create_cage("SMOKE_dlS1", S, [ctx.collection])
    root.rebuild_display(s1)
    me = bpy.data.meshes.new("SMOKE_dlMesh")
    me.from_pydata([(9000 * k, 0, -5 * k), (9100 * k, 0, -5 * k), (9100 * k, 100 * k, -5 * k), (9000 * k, 100 * k, -5 * k)],
                   [], [(0, 1, 2, 3)])
    mo = bpy.data.objects.new("SMOKE_dlMesh", me)
    ctx.collection.objects.link(mo)
    ctx.view_layer.update()
    made, res, bad = [], {}, []

    def cmp(tag, got, want, tol=1e-4):
        res[tag] = got
        if not all(abs(g - w) < tol for g, w in zip(np.ravel(got), np.ravel(want))):
            bad.append(tag)

    def val(ob):
        d = json.loads(ob[msr.LOC_KEY])
        return float(d["label"].replace("Deviation ", "").split(" mm")[0]), d
    try:
        # Deviation: Alias' value, then A moved, then the locator slid along A
        dv = msr.make_devpt(ctx, a, 0.7, b)
        made.append(dv.name)
        v0, d0 = val(dv)
        ub, _q = sc.curve_closest(ce.world(b), tuple(d0["pts"][0]))
        cmp("deviation A 0.7 to B (Alias)", (round(v0, 6), round(ub, 6)), (28.179299, 0.367997))
        res["group"] = pk.LOCATOR_GROUP.get(d0["kind"])
        if res["group"] != "deviation":
            bad.append("group")
        a.location.y += 40 * k
        ctx.view_layer.update()
        msr.update_locators(ctx, [a.name])
        v1, d1 = val(dv)
        p, q, dd = msr.deviation_at(a, 0.7, b)
        cmp("A moved", (v1, *(np.array(d1["pts"][0]) / k)), (dd / k, *(p / k)), 1e-4)
        if abs(v1 - v0) < 1.0:
            bad.append("A moved: same value")
        d1["refs"][0]["u"] = 1.3
        d2 = msr.relabel(ctx, d1)
        p, q, dd = msr.deviation_at(a, 1.3, b)
        cmp("slid to 1.3", (float(d2["label"].split()[1]), *(np.array(d2["pts"][1]) / k)), (dd / k, *(q / k)), 1e-4)
        a.location.y -= 40 * k
        ctx.view_layer.update()
        # Closest Point: true minimum on a curve, a surface and a mesh
        qc = np.array((9150, 200, 0)) * k
        ob = msr.make_closest(ctx, b, qc)
        made.append(ob.name)
        d = json.loads(ob[msr.LOC_KEY])
        pc = np.array(d["pts"][0])
        Ub = np.linspace(0, 1, 40001)
        Pb = np.array([sc.curve_eval(ce.world(b), float(u), 0)[0] for u in Ub[::40]])
        brute = np.min(np.linalg.norm(Pb - qc, axis=1))
        tb = np.array(sc.curve_eval(ce.world(b), float(sc.curve_closest(ce.world(b), tuple(pc))[0]), 1)[1])
        res["curve"] = (float(np.linalg.norm(pc - qc) / k), float(brute / k),
                        float(abs(np.dot(qc - pc, tb)) / (np.linalg.norm(qc - pc) * np.linalg.norm(tb))))
        if not (res["curve"][0] <= res["curve"][1] + 1e-9 and res["curve"][2] < 1e-6 and d["length"] == "TRUE"):
            bad.append("closest curve")
        qs = np.array((9100, 100, 100)) * k
        ps, ds = msr.closest_on(s1, qs)
        G = np.array([sc.surface_eval(root.surface_tuple(s1, world=True), [(u, v)])[0][0]
                      for u in np.linspace(0, 1, 201) for v in np.linspace(0, 1, 21)])
        res["surface"] = (ds / k, float(np.min(np.linalg.norm(G - qs, axis=1)) / k))
        if not ds / k <= res["surface"][1] + 1e-6 or abs(ds / k - res["surface"][1]) > 0.5:
            bad.append("closest surface")
        pm, dm = msr.closest_on(mo, np.array((9050, 50, 20)) * k)
        pm2, dm2 = msr.closest_on(mo, np.array((9130, 140, -5)) * k)
        cmp("closest mesh", (dm / k, pm[2] / k, dm2 / k), (25.0, -5.0, 50.0), 1e-3)   # the mesh is float32
        # Projected along z: the distance in the view plane, the point on the object
        _pp, dpz = msr.closest_on(b, qc, view=np.array((0.0, 0.0, 1.0)))
        cmp("projected curve", dpz / k, float(np.min(np.linalg.norm((Pb - qc)[:, :2], axis=1)) / k), 2e-3)
        _pm, dmz = msr.closest_on(mo, np.array((9050, 50, 20)) * k, view=np.array((0.0, 0.0, 1.0)))
        cmp("projected mesh", dmz / k, 0.0, 1e-3)
        d["length"] = "PROJECTED"
        ob[msr.LOC_KEY] = json.dumps(d)

        class _RV:
            view_rotation = __import__("mathutils").Quaternion()
            is_perspective = False
        dview, label = msr._projected(ob, d, _RV(), ctx.scene)
        res["label"] = label
        if not label.startswith("P") or abs(float(label[1:]) - dpz / k) > 1e-3:
            bad.append("projected label")
    finally:
        for n in made + [a.name, b.name, s1.name, mo.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
        if bpy.data.meshes.get("SMOKE_dlMesh") is not None and not bpy.data.meshes["SMOKE_dlMesh"].users:
            bpy.data.meshes.remove(bpy.data.meshes["SMOKE_dlMesh"])
    check("Closest Point (curve, surface, mesh; True / Projected) and Deviation locators as Alias", not bad,
          f"off: {bad} {res}")


def t_dynamic_section_alias():
    """Dynamic Section as Alias 2027.1 (alias_check/DYNAMIC_SECTION_2027.md, test surface dsTest: a bicubic Bezier
    300 x 200 mm): the first start centres the plane on the CV box (150, 100, 35), Rotate 0 is a horizontal plane,
    planes k Step apart on the normal side (z 10 / 20 / 30: 3 + 1 + 1 pieces), Rotate X 90 -> planes y 100 / 90 / 80,
    X 90 + Z 90 -> x 150 / 160 / 170, Y 90 + Z 90 -> y 100 / 110 / 120; Geom: a group xsec_group with degree-3 curves
    xsec ... on the section within 1e-4 mm (Alias 1e-5), the z 10 pieces ending where Alias' do."""
    ds_mod = sys.modules[M + ".dynsection"]
    ds = ctx.scene.surfcore_dynsec
    keep = {p: getattr(ds, p) for p in ("surfaces", "number", "step", "tx", "ty", "tz", "curvature", "started",
                                        "shown", "persistent")}
    keep["rotate"] = tuple(ds.rotate)
    Z = [[0, 10, 10, 0], [20, 60, 50, 15], [15, 55, 70, 20], [0, 10, 20, 5]]
    pts = [(i * 100 * k, j * 200 / 3 * k, Z[i][j] * k) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    s = root.create_cage("SMOKE_dsTest", S, [ctx.collection])
    root.rebuild_display(s)
    ctx.view_layer.update()

    def bern(t):
        return [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3]

    def zs(x, y):
        bu, bv = bern(x / 300.0), bern(y / 200.0)
        return sum(bu[i] * bv[j] * Z[i][j] for i in range(4) for j in range(4))
    made, res, bad = [], {}, []
    try:
        ds.started = False
        ds.number, ds.step = 1, 10 * k
        pick([s])
        r = bpy.ops.surfcore.dynamic_section('EXEC_DEFAULT')
        res["start"] = (r, round(ds.tx / k, 6), round(ds.ty / k, 6), round(ds.tz / k, 6), tuple(ds.rotate))
        if r != {'FINISHED'} or max(abs(a - b) for a, b in zip(res["start"][1:4], (150, 100, 35))) > 1e-4 or \
                any(ds.rotate):
            bad.append("start")
        secs = ds_mod.sections(ds)
        res["z35"] = [(round(min(p[2] for p in q) / k, 6), len(q)) for _n, _k, q in secs]
        if len(secs) != 1 or abs(secs[0][2][0][2] / k - 35) > 1e-4:
            bad.append("z35")
        ds.tz, ds.number = 10 * k, 3
        secs = ds_mod.sections(ds)
        res["z10"] = sorted(round(q[0][2] / k, 4) for _n, _k, q in secs)
        if res["z10"] != [10.0, 10.0, 10.0, 20.0, 30.0]:
            bad.append("z10")
        ends = sorted(tuple(round(c / k, 2) for c in p) for _n, kk, q in secs if kk == 0 for p in (q[0], q[-1]))
        want = sorted([(83.67, 200.0, 10.0), (300.0, 171.2, 10.0), (215.01, 0.0, 10.0)])
        res["ends"] = ends
        if not all(any(max(abs(a - b) for a, b in zip(w, e)) < 0.02 for e in ends) for w in want):
            bad.append("z10 ends")
        made += [o.name for o in ds_mod.make_geom(ctx, ds)]
        g = bpy.data.objects[made[0]].parent if made else None
        res["geom"] = (g.name if g else None, sorted(n.split("#")[0] for n in made))
        if g is None or not g.name.startswith("xsec_group") or len(made) != 5 or \
                any(n.split("#")[0] != "xsec" for n in made):
            bad.append("geom")
        worst = 0.0
        for n in made:
            c = ce.world(bpy.data.objects[n])
            if c[0] != 3:
                bad.append("degree")
            for t in np.linspace(c[1][0], c[1][-1], 1500):
                x, y, z = (v / k for v in sc.curve_eval(c, float(t), 0)[0])
                worst = max(worst, abs(z - zs(x, y)), abs(z - round(z)))
        res["geom dz"] = worst
        if worst > 1e-4:
            bad.append("geom accuracy")
        if g is not None:
            made.append(g.name)
        for rot, want_axis, vals in (((90, 0, 0), 1, [100, 90, 80]), ((90, 0, 90), 0, [150, 160, 170]),
                                     ((0, 90, 90), 1, [100, 110, 120])):
            ds.rotate = tuple(math.radians(a) for a in rot)
            got = sorted({round(q[0][want_axis] / k, 4) for _n, _k, q in ds_mod.sections(ds)})
            res[str(rot)] = got
            if got != sorted(vals):
                bad.append(str(rot))
        ds.rotate = (0.0, 0.0, 0.0)
        ds.tz, ds.number = 35 * k, 1
        ds.curvature = True
        combs = ds_mod._comb_lines(ds, ds_mod.sections(ds))
        res["comb segs"] = len(combs) // 2
        if len(combs) // 2 != 50 + 49:
            bad.append("combs")
    finally:
        for p, v in keep.items():
            try:
                setattr(ds, p, v)
            except Exception:
                pass
        ds.shown = False
        for n in made + [s.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    if ch.get("sc_display"):
                        bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Dynamic Section as Alias 2027.1 (plane centre, rotation order, steps, Geom curves within 1e-4 mm)",
          not bad, f"off: {bad} {res}")


def t_check_model():
    """Check Model as Alias 2027 (help page, prefs ModelCheckCmd): default options (Copies, Multiple Knots, Internal
    Tangent Discontinuity, Short Edges 0.1 mm; Report Errors) on picked test surfaces: the exact copy, a double knot,
    a triple knot with a 30 deg fold, a 0.05 mm patch with 4 short edges; Report All lists every object (the original
    marked); G0 / G1 between surfaces 0.05 mm apart / meeting at 10 deg (P / T marks), a reversed neighbour flagged
    Flipped Normal; Duplicates Within Tolerance; curves: Non-Planar and Maximum Degree; Pick Copies; Export Text.
    Compared in Alias 2027.1 (2026-12-13) on the same surfaces: default rows b Copies X, c / d Multiple Knots
    'u=1, v=0', d Int Tan Discont X, e Short Edges 4; 9 topologies; G1 without custom tolerances: only h / i (the
    0.05 mm gap stays two topologies with the 0.01 mm construction tolerance); Use Custom Tolerances (Topology
    Distance 0.2 mm): f / g G0, h / i G1, 8 topologies. Alias flagged no flipped surface in any test (pairs, a 3 x 3
    grid, a box, a stitched shell); Surfcore keeps flagging the reversed neighbour."""
    cm = sys.modules[M + ".checkmodel"]
    wm = ctx.window_manager
    obs, res, bad = [], {}, []
    K4 = [0, 0, 0, 0, 1, 1, 1, 1]

    def surf(name, nu, nv, ku, kv, f):
        pts = [tuple(c * k for c in f(i, j)) for i in range(nu) for j in range(nv)]
        o = root.create_cage("SMOKE_cm_" + name, (3, 3, ku, kv, nu, nv, pts, None), [ctx.collection])
        root.rebuild_display(o)
        obs.append(o)
        return o

    def plate(name, x0, y0, size=100.0, z=lambda x: 0.0, flip=False):
        def f(i, j):
            x = x0 + size * ((3 - i) if flip else i) / 3
            return (x, y0 + size * j / 3, z(x))
        return surf(name, 4, 4, K4, K4, f)

    def rows():
        out = {}
        for r in wm.surfcore_check_rows:
            v = json.loads(r.vals)
            v.pop(cm.TOPO, None)
            out[r.obj[len("SMOKE_cm_"):]] = v
        return out

    def topologies():
        m = re.search(r"(\d+) topologies found", wm.surfcore_check_summary)
        return int(m.group(1)) if m else None

    def run(**kw):
        pick(surfs if kw.get("check_type", "SURFACES") != "CURVES" else crvs)
        r = bpy.ops.surfcore.check_model('EXEC_DEFAULT', objects="PICKED", **kw)
        if r != {'FINISHED'}:
            bad.append(f"run {kw}")
        return rows()
    try:
        plate("a", 0, 0)
        plate("b", 0, 0)
        plate("a2", 20, 20, 20.0)
        surf("c", 6, 4, [0, 0, 0, 0, 0.5, 0.5, 1, 1, 1, 1], K4, lambda i, j: (200 + 20 * i, 100 * j / 3, 0))
        surf("d", 7, 4, [0, 0, 0, 0, 0.5, 0.5, 0.5, 1, 1, 1, 1], K4,
             lambda i, j: (400 + 20 * i, 100 * j / 3, 0 if i <= 3 else 20 * (i - 3) * math.tan(math.radians(30))))
        plate("e", 600, 0, 0.05)
        plate("f", 0, 200)
        plate("g", 100.05, 200)
        plate("h", 0, 400)
        plate("i", 100, 400, z=lambda x: (x - 100) * math.tan(math.radians(10)))
        plate("j", 0, 600)
        plate("k", 100, 600, flip=True)
        surfs = list(obs)
        line = [(0, 800, 0), (30, 800, 0), (60, 820, 0), (90, 820, 0)]
        crvs = [ce.new_curve(ctx, "SMOKE_cm_c1", (3, K4, [tuple(c * k for c in p) for p in line], None)),
                ce.new_curve(ctx, "SMOKE_cm_c2", (3, K4, [tuple(c * k for c in (x, y + 100, (0, 10, 10, 0)[n]))
                                                           for n, (x, y, _z) in enumerate(line)], None))]
        obs += crvs
        ctx.view_layer.update()

        got = run()
        res["default"] = got
        want = {"b": {"copies": "X"}, "c": {"multiknot": "u=1, v=0"},
                "d": {"multiknot": "u=1, v=0", "tandisc": "X"}, "e": {"short": "4"}}
        if got != want:
            bad.append("default rows")
        res["topologies"] = topologies()
        names = [r.obj for r in wm.surfcore_check_rows]
        shown = [cm.shown_name(r.obj, json.loads(r.vals)) for r in wm.surfcore_check_rows]
        if res["topologies"] != 9 or not all(t.endswith(": " + n) for t, n in zip(shown, names)):
            bad.append("topologies")
        cols = json.loads(wm.surfcore_check_cols)
        res["cols"] = cols
        if cols != ["copies", "short", "multiknot", "tandisc"]:
            bad.append("default columns")
        head = cm.results_text(wm).splitlines()[0]
        res["export"] = head
        if head != "Name|Copies|Short Edges 0.1000 mm|Multiple Knots|Int Tan Discont":
            bad.append("export header")
        bpy.ops.surfcore.check_model_pick(what="COPIES")
        res["pick copies"] = sorted(o.name for o in ctx.selected_objects if not o.get("sc_display"))
        if res["pick copies"] != ["SMOKE_cm_b"]:
            bad.append("pick copies")

        got = run(report_mode="ALL")
        res["all"] = (len(got), got.get("a"))
        if len(got) != len(surfs) or got.get("a") != {"copies": "Original"}:
            bad.append("report all")

        got = run(g1=True, geometric_normals=True, duplicates="OFF", multi_knots=False, tangent_discont=False,
                  short_edges=False)
        res["continuity"] = got
        flip = [n for n, v in got.items() if v.get("flipped")]
        if got.get("h", {}).get("g1") != "X" or got.get("i", {}).get("g1") != "X" or flip != ["k"] or \
                len(cm.STATE["arrows"]) != 1 or set(got) != {"h", "i", "k"}:
            bad.append("continuity / normals")

        got = run(g0=True, g1=True, g2=True, custom_tol=True, duplicates="OFF", multi_knots=False,
                  tangent_discont=False, short_edges=False)
        res["custom"] = (got, topologies())
        res["letters"] = sorted({l for _p, l in cm.STATE["labels"]})
        if got != {"f": {"g0": "X"}, "g": {"g0": "X"}, "h": {"g1": "X"}, "i": {"g1": "X"}} or \
                res["letters"] != ["P", "T"] or topologies() != 8:
            bad.append("custom tolerances")

        got = run(duplicates="TOLERANCE", multi_knots=False, tangent_discont=False, short_edges=False)
        res["tolerance"] = got
        if got.get("b", {}).get("toldup") != "1: SMOKE_cm_a" or \
                got.get("a2", {}).get("embedded") not in ("SMOKE_cm_a", "SMOKE_cm_b") or set(got) != {"a2", "b"}:
            bad.append("tolerance duplicates")

        got = run(check_type="CURVES", non_planar=True, max_degree_on=True, max_degree=2, duplicates="OFF")
        res["curves"] = got
        if got != {"c1": {"degree": "3"}, "c2": {"degree": "3", "nonplanar": "X"}}:
            bad.append("curves")
    finally:
        cm.clear(ctx)
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Check Model as Alias 2027 (defaults, Report All, G0 / G1 marks, flipped normal, tolerance duplicates, "
          "curves, Pick Copies, Export Text)", not bad, f"off: {bad} {res}")


def t_check_model_pdq():
    """Check Model's other checks, each on a surface made to fail it (and a plain plate that fails none): Degenerate
    Surfaces (a collapsed edge: Singular Edge; two CVs on one point: Duplicate CVs), Waviness (a wave with 4
    inflections), Minimum Radius of Curvature, Tiny Spans and Indistinct Knots (a 1e-5 span), Rationals, Periodics,
    Multiple Trim Regions (two outer loops), Curve or Surf-Boundary Self-Intersect (a figure-eight loop),
    Trimmed-Surf Boundary Intersect (a hole touching the outer loop)."""
    cm = sys.modules[M + ".checkmodel"]
    TRIM_KEY = sys.modules[M + ".importing"].TRIM_KEY
    wm = ctx.window_manager
    obs, res, bad = [], {}, []
    K4 = [0, 0, 0, 0, 1, 1, 1, 1]

    def surf(name, nu, nv, ku, kv, f, w=None, loops=None):
        pts = [tuple(c * k for c in f(i, j)) for i in range(nu) for j in range(nv)]
        o = root.create_cage("SMOKE_cq_" + name, (3, 3, ku, kv, nu, nv, pts, w), [ctx.collection])
        if loops:
            o[TRIM_KEY] = json.dumps({"loops": loops})
        root.rebuild_display(o)
        obs.append(o)
        return o

    def flat(x0, y0):
        return lambda i, j: (x0 + 100 * i / 3, y0 + 100 * j / 3, 0)
    sq = lambda a, b, c, d: [[a, c], [b, c], [b, d], [a, d]]
    try:
        surf("ok", 4, 4, K4, K4, flat(0, 0))
        surf("sing", 4, 4, K4, K4, lambda i, j: (200 + 100 * i / 3 * (j / 3), 100 * j / 3, 0))
        surf("dupcv", 4, 4, K4, K4, lambda i, j: (400 + 100 * (i if i != 1 or j != 0 else 0) / 3, 100 * j / 3, 0))
        surf("wavy", 7, 4, [0, 0, 0, 0, 0.25, 0.5, 0.75, 1, 1, 1, 1], K4,
             lambda i, j: (600 + 100 * i / 6, 100 * j / 3, (0, 10, -10, 10, -10, 10, 0)[i]))
        surf("bump", 4, 4, K4, K4, lambda i, j: (800 + 100 * i / 3, 100 * j / 3, (0, 50, 50, 0)[i]))
        surf("tiny", 6, 4, [0, 0, 0, 0, 0.5, 0.50001, 1, 1, 1, 1], K4, lambda i, j: (1000 + 20 * i, 100 * j / 3, 0))
        surf("rat", 4, 4, K4, K4, flat(0, 200), w=[1.0] * 5 + [2.0] + [1.0] * 10)
        surf("per", 4, 4, [0, 1, 2, 3, 4, 5, 6, 7], K4, flat(200, 200))
        surf("multi", 4, 4, K4, K4, flat(400, 200), loops=[sq(0.1, 0.4, 0.1, 0.9), sq(0.6, 0.9, 0.1, 0.9)])
        surf("eight", 4, 4, K4, K4, flat(600, 200), loops=[[[0.1, 0.1], [0.9, 0.9], [0.9, 0.1], [0.1, 0.9]]])
        surf("touch", 4, 4, K4, K4, flat(800, 200), loops=[sq(0.1, 0.9, 0.1, 0.9), sq(0.1, 0.5, 0.3, 0.6)])
        ctx.view_layer.update()
        pick(obs)
        r = bpy.ops.surfcore.check_model('EXEC_DEFAULT', objects="PICKED", duplicates="OFF", multi_knots=False,
                                         tangent_discont=False, short_edges=False, degenerate=True, waviness=True,
                                         min_radius=True, min_radius_tol=1000 * k, tiny_spans=True,
                                         indistinct_knots=True, indistinct_tol=1e-3, rationals=True, periodics=True,
                                         multi_trim=True, self_intersect=True, trim_intersect=True)
        got = {r_.obj[len("SMOKE_cq_"):]: json.loads(r_.vals) for r_ in wm.surfcore_check_rows}
        res["rows"] = got
        want = {"sing": {"degenerate": "Singular Edge"}, "dupcv": {"degenerate": "Duplicate CVs"},
                "wavy": {"wavy": "X"}, "tiny": {"tiny": "1", "indistinct": "1"}, "rat": {"rational": "X"},
                "per": {"periodic": "X"}, "multi": {"multitrim": "X"}, "eight": {"selfx": "X"}, "touch": {"trimx": "X"}}
        if r != {'FINISHED'} or "ok" in got:
            bad.append("plain plate flagged")
        for n, w in want.items():
            if any(got.get(n, {}).get(c) != v for c, v in w.items()):
                bad.append(n)
        if "minr" not in got.get("bump", {}) or "minr" in got.get("tiny", {}):
            bad.append("min radius")
    finally:
        cm.clear(ctx)
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Check Model PDQ checks (degenerate, waviness, min radius, tiny spans, indistinct knots, rational, periodic, "
          "trim regions and loops)", not bad, f"off: {bad} {res}")


def t_deviation_map():
    """Deviation Map as Alias 2027 (help page; prefs DeviationMap): a plate coloured by its distance to a plate tilted
    by 0.1 (signed: the reference's normal side positive, so the plate below is negative: min -9.950 mm exact at
    x = 100, max 0); within Acceptable Distance 1 mm green, beyond Ramp Distance 10 mm the solid end colour; Absolute
    Value Ramp: all positive; Use Bands: 5 bands per side; a mesh plane 2 mm above as the reference: -2 mm
    everywhere; the map follows a moved reference (5 mm up: -5 mm at the reference's edge); another diagnostic shade switches it off."""
    dm = sys.modules[M + ".devmap"]
    scene = ctx.scene
    obs, res, bad = [], {}, []
    K4 = [0, 0, 0, 0, 1, 1, 1, 1]

    def plate(name, z):
        pts = [((100 * i / 3) * k, (100 * j / 3) * k, z(100 * i / 3) * k) for i in range(4) for j in range(4)]
        o = root.create_cage("SMOKE_dm_" + name, (3, 3, K4, K4, 4, 4, pts, None), [ctx.collection])
        root.rebuild_display(o)
        obs.append(o)
        return o
    keep = {p: getattr(scene, p) for p in ("surfcore_devmap_acceptable", "surfcore_devmap_ramp",
                                           "surfcore_devmap_absolute", "surfcore_devmap_bands", "surfcore_devmap_sets")}
    try:
        a = plate("a", lambda x: 0.0)
        b = plate("b", lambda x: 0.1 * x)
        ctx.view_layer.update()
        r = bpy.ops.surfcore.deviation_map('EXEC_DEFAULT', colour_set=json.dumps([a.name]),
                                           reference_set=json.dumps([b.name]))
        st = dm.STATE["stats"]
        res["signed"] = (r, scene.surfcore_devmap, tuple(round(v / k, 3) for v in st[:2]) if st else None)
        if r != {'FINISHED'} or not scene.surfcore_devmap or st is None or abs(st[0] / k + 9.950) > 2e-3 or \
                abs(st[1] / k) > 1e-4 or round(scene.surfcore_devmap_acceptable / k, 6) != 1.0 or \
                round(scene.surfcore_devmap_ramp / k, 6) != 10.0:
            bad.append("signed")
        disp = root.display_child(a)
        me = disp.data
        col = np.empty(4 * len(me.vertices), dtype=np.float32)
        me.color_attributes[dm.COLOR_ATTR].data.foreach_get("color", col)
        col = col.reshape(-1, 4)[:, :3]
        x = np.array([(disp.matrix_world @ v.co).x / k for v in me.vertices])
        green = dm.colours([0.0], 1, 10)[0]
        end = dm.colours([-20.0], 1, 10)[0]
        near = x < 9.0                                  # within 1 mm (0.1 x / sqrt(1.01))
        far = x > 99.9
        res["colours"] = (int(near.sum()), int(far.sum()))
        if not near.any() or not np.allclose(col[near], green, atol=1e-4) or \
                (far.any() and not np.allclose(col[far], dm.colours([-9.95], 1, 10)[0], atol=2e-2)):
            bad.append("colours")
        if not np.allclose(dm.colours([-30.0, 30.0], 1, 10), [end, dm.colours([30.0], 1, 10)[0]]) or \
                np.allclose(end, dm.colours([30.0], 1, 10)[0]):
            bad.append("ramp ends")
        def srgb(d, **kw):
            return [tuple(int(round(v * 255)) for v in c) for c in dm.colours(d, 1, 10, linear=False, **kw)]
        # pixels read in Alias 2027.1 (2026-12-13) on the same plates (tilt 0.1 / -0.3): blue (R rises) to magenta
        # below the reference, yellow (G falls) to red above, solid ends beyond 10 mm
        alias = {-1.493: (14, 0, 255), -4.975: (112, 0, 255), -9.851: (250, 0, 255), 1.437: (255, 242, 0),
                 5.747: (255, 120, 0), 8.62: (255, 39, 0), 14.367: (255, 0, 0), -20.0: (255, 0, 255),
                 0.575: (0, 255, 0), -0.9: (0, 255, 0)}
        got = dict(zip(alias, srgb(list(alias))))
        res["alias colours"] = {k: v for k, v in got.items() if max(abs(a - b) for a, b in zip(v, alias[k])) > 1}
        if res["alias colours"]:
            bad.append("alias colours")
        bands = srgb([3.0, 5.5, 8.0, -3.0, -5.5, -8.0, 0.5], bands=True)
        res["bands"] = bands
        if bands != [(255, 255, 0), (255, 128, 0), (255, 0, 0), (0, 0, 255), (128, 0, 255), (255, 0, 255),
                     (0, 255, 0)]:
            bad.append("bands")
        absw = [(255, 142, 0), (255, 198, 0)]                 # Alias, Absolute Value Ramp (d = -4.975, -2.985)
        if any(max(abs(a - b) for a, b in zip(g, w)) > 1 for g, w in zip(srgb([-4.975, -2.985], absolute=True), absw)):
            bad.append("absolute colours")
        scene.surfcore_devmap_absolute = True
        st = dm.STATE["stats"]
        res["absolute"] = tuple(round(v / k, 3) for v in st[:2])
        if abs(st[0] / k) > 1e-4 or abs(st[1] / k - 9.950) > 2e-3:
            bad.append("absolute")
        scene.surfcore_devmap_absolute = False
        b.location.z += 5 * k                           # the reference moves: the map follows
        ctx.view_layer.update()
        dm.changed([b.name])
        res["follow"] = dm.STATE["timer"]
        dm._recolour()
        st = dm.STATE["stats"]
        res["moved"] = tuple(round(v / k, 3) for v in st[:2])
        if abs(st[1] / k + 5.0) > 1e-3:            # nearest at x = 0: the reference's edge
            bad.append("follow")
        bpy.ops.mesh.primitive_plane_add(size=200 * k, location=(50 * k, 50 * k, 2 * k))
        m = ctx.active_object
        m.name = "SMOKE_dm_mesh"
        obs.append(m)
        bpy.ops.surfcore.deviation_map('EXEC_DEFAULT', colour_set=json.dumps([a.name]),
                                       reference_set=json.dumps([m.name]))
        st = dm.STATE["stats"]
        res["mesh"] = tuple(round(v / k, 4) for v in st[:2])
        if abs(st[0] / k + 2) > 1e-4 or abs(st[1] / k + 2) > 1e-4:
            bad.append("mesh")
        scene.surfcore_zebra = True                     # one diagnostic shade at a time
        res["zebra"] = scene.surfcore_devmap
        if scene.surfcore_devmap or any(mt.name == dm.MAT_NAME for mt in me.materials):
            bad.append("shade switch")
        scene.surfcore_zebra = False
    finally:
        scene.surfcore_devmap = False
        for p, v in keep.items():
            setattr(scene, p, v)
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    check("Deviation Map as Alias 2027 (signed, colours, ramp ends, bands, absolute, follows, mesh reference, "
          "one shade at a time)", not bad, f"off: {bad} {res}")


def t_profile_surface_normal():
    """Profile Orientation Surface Normal (Alias 2027 help; not compared in Alias): a straight path along x on the
    saddle z = x (y - 9300) / 100, whose normal turns 45 degrees about x over 100 mm; a 20 mm profile across the
    path's start turns with it (Natural keeps it flat)."""
    pts = [(0, 9250, 0), (0, 9350, 0), (100, 9250, -50), (100, 9350, 50)]
    sad = root.create_cage("SMOKE_psn", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                         None), [ctx.collection])
    root.rebuild_display(sad)
    path = mk("psn_path", [(0, 9300, 0), (100, 9300, 0)], 1)
    prof = mk("psn_prof", [(0, 9290, 0), (0, 9310, 0)], 1)
    made, res = [], {}
    try:
        for key, kw, objs in (("sn", {"orientation": "SURFACE_NORMAL"}, [prof, path, sad]), ("nat", {}, [prof, path])):
            pick(objs)
            r, new = _new_surface(bpy.ops.surfcore.profile, **kw)
            made.extend(o.name for o in new)
            if r == {'FINISHED'} and len(new) == 1:
                W = se_mod().sworld(new[0])
                kv = W[3]
                ends = np.array(sc.surface_eval(W, [(W[2][-1], kv[0]), (W[2][-1], kv[-1])])[0]) / k
                res[key] = np.round(ends, 3)
        ok = len(res) == 2
        if ok:
            e = res["sn"]
            d = e[1] - e[0]
            ok = (np.allclose(np.abs(d), [0, 14.142, 14.142], atol=0.01) and np.allclose(e[:, 0], 100, atol=1e-3)
                  and np.allclose(res["nat"][:, 2], 0, atol=1e-3))
        check("Profile Surface Normal: the profile turns 45 degrees with the saddle's normal; Natural keeps it flat",
              ok, {kk: v.tolist() for kk, v in res.items()})
    finally:
        for n in made + [sad.name, path.name, prof.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_draft_type_normal():
    """Multi-Surface Draft Type Normal (Alias 2027 help; not compared in Alias): from a curve on a flat plate the
    draft stands along the plate's normal (angle 0: 10 mm high), the angle tilts it (20 deg: 9.397 high, 3.420
    across); Double Sided adds one against the normal."""
    pts = [(0, 9500, 0), (0, 9600, 0), (100, 9500, 0), (100, 9600, 0)]
    pl = root.create_cage("SMOKE_dtn", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                        None), [ctx.collection])
    root.rebuild_display(pl)
    S = se_mod().sworld(pl)
    uv = [(0.5, t) for t in np.linspace(0.1, 0.9, 11)]
    se_mod()._make_cos(ctx, "SMOKE_dtn_cos", sc.surface_eval(S, uv)[0], uv, pl)
    cos = [o for o in bpy.data.objects if o.name.startswith("SMOKE_dtn_cos") and "sc_cos" in o][0]
    made, res = [], {}
    try:
        for key, kw in (("a0", {}), ("a20", {"angle": 20.0}), ("both", {"double_sided": True})):
            pick([cos])
            r, new = _new_surface(bpy.ops.surfcore.draft, draft_type="NORMAL", length=10 * k, **kw)
            made.extend(o.name for o in new)
            offs = []
            for o in new:
                P = np.array(se_mod().sworld(o)[6]) / k
                far = P[np.abs(P[:, 2]) > 1e-3]
                offs.append((round(float(far[:, 2].mean()), 3), round(float(np.abs(far[:, 0] - 50).mean()), 3))
                            if len(far) else None)
            res[key] = (r == {'FINISHED'}, offs)
        ok = (res["a0"][1] and abs(abs(res["a0"][1][0][0]) - 10) < 2e-3 and res["a0"][1][0][1] < 2e-3
              and res["a20"][1] and abs(abs(res["a20"][1][0][0]) - 9.397) < 2e-3 and abs(res["a20"][1][0][1] - 3.420) < 2e-3
              and len(res["both"][1]) == 2 and res["both"][1][0][0] * res["both"][1][1][0] < 0)
        check("Draft Type Normal: along the plate's normal (10 mm), 20 deg tilts it (9.397 / 3.420), Double Sided "
              "both ways", ok, res)
    finally:
        for n in made + [cos.name, pl.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_smooth_detach_options():
    """Smooth (surfaces) Smooth U / V, Fixed Edges, Keep Originals and Detach Keep Originals (Alias 2027 help, Alias
    default off; not compared in Alias): a 5 x 5 hull with a bump at the middle CV; Smooth U only leaves the CV
    rows along V straight in V untouched (the middle CV's V neighbours keep their height), Keep Originals leaves the
    bump; Detach with Keep Originals gives two new pieces and keeps the original."""
    pts = [(25 * i, 9700 + 25 * j, 20.0 if (i, j) == (2, 2) else 0.0) for i in range(5) for j in range(5)]
    kn = [0, 0, 0, 0, 0.5, 1, 1, 1, 1]
    ob = root.create_cage("SMOKE_smd", (3, 3, kn, kn, 5, 5, [tuple(c * k for c in q) for q in pts], None),
                          [ctx.collection])
    root.rebuild_display(ob)
    made = []
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([ob])
        r1 = bpy.ops.surfcore.smooth_hull('EXEC_DEFAULT', smooth_v=False, keep_originals=True, factor=1.0)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made += [o.name for o in new]
        H0 = np.array(se_mod().sworld(ob)[6]).reshape(5, 5, 3) / k
        ok = r1 == {'FINISHED'} and len(new) == 1 and abs(H0[2, 2, 2] - 20) < 1e-6
        info = [r1, len(new)]
        if ok:
            H = np.array(se_mod().sworld(new[0])[6]).reshape(5, 5, 3) / k
            # along U only: the middle CV becomes the mean of its U neighbours (0), its U neighbours take half
            ok = abs(H[2, 2, 2]) < 1e-6 and abs(H[1, 2, 2] - 10) < 1e-6 and abs(H[2, 1, 2]) < 1e-6
            info.append(np.round(H[:, :, 2], 3).tolist())
        seen = {o.name for o in bpy.data.objects}
        pick([ob])
        r2 = bpy.ops.surfcore.surface_detach('EXEC_DEFAULT', keep_originals=True)
        new2 = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made += [o.name for o in new2]
        ok = ok and r2 == {'FINISHED'} and len(new2) == 2 and se_mod().sworld(ob)[4] == 5
        info.append((r2, len(new2)))
        check("Smooth U only with Keep Originals; Detach Keep Originals: two new pieces, the original kept", ok, info)
    finally:
        for n in made + [ob.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_extend_merge_off():
    """Extend (surfaces) Merge off (Alias 2027 help, default on; not compared in Alias): a 100 x 100 plate extended
    20 mm at V1 gives a separate 100 x 20 surface touching the old edge, the plate unchanged; Combine Surfaces'
    extend_edge cuts back by the length also on a surface whose parameter range is not 0..1."""
    pts = [(0, 9900, 0), (0, 10000, 0), (100, 9900, 0), (100, 10000, 0)]
    ob = root.create_cage("SMOKE_exm", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                        None), [ctx.collection])
    root.rebuild_display(ob)
    made = []

    def box(W):
        uv = [(W[2][0] + (W[2][-1] - W[2][0]) * a, W[3][0] + (W[3][-1] - W[3][0]) * b) for a in (0, 1) for b in (0, 1)]
        P = np.array(sc.surface_eval(W, uv)[0]) / k
        return np.round(P.min(axis=0), 3).tolist(), np.round(P.max(axis=0), 3).tolist()
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([ob])
        r = bpy.ops.surfcore.surface_extend('EXEC_DEFAULT', edge="V1", length=20 * k, merge=False)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made += [o.name for o in new]
        b0 = box(se_mod().sworld(ob))
        b1 = box(se_mod().sworld(new[0])) if len(new) == 1 else None
        S = se_mod().sworld(ob)
        S2 = (S[0], S[1], S[2], [2.0, 2.0, 5.0, 5.0], S[4], S[5], S[6], S[7])   # v from 2 to 5
        cut = box(sys.modules[M + ".meshfit"].extend_edge(sc, S2, "V1", -30 * k))
        ok = (r == {'FINISHED'} and b0 == ([0, 9900, 0], [100, 10000, 0]) and b1 is not None
              and b1 == ([0, 10000, 0], [100, 10020, 0]) and cut == ([0, 9900, 0], [100, 9970, 0]))
        check("Extend Merge off: the 20 mm extension a surface of its own, the plate unchanged; extend_edge cuts 30 mm "
              "back on a v range 2..5", ok, (r, b0, b1, cut))
    finally:
        for n in made + [ob.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_insert_cos():
    """Insert Type Curve on surface (Alias 2027 help; not compared in Alias): the isoparm at the middle of U becomes a
    curve on surface lying on the surface, which keeps its CVs."""
    pts = [(25 * i, 10100 + 25 * j, 5.0 * ((i * j) % 3)) for i in range(4) for j in range(4)]
    kn = [0, 0, 0, 0, 1, 1, 1, 1]
    ob = root.create_cage("SMOKE_ins", (3, 3, kn, kn, 4, 4, [tuple(c * k for c in q) for q in pts], None),
                          [ctx.collection])
    root.rebuild_display(ob)
    made = []
    try:
        before = se_mod().sworld(ob)
        seen = {o.name for o in bpy.data.objects}
        pick([ob])
        r = bpy.ops.surfcore.surface_insert('EXEC_DEFAULT', direction="U", at=0.5, insert_type="COS")
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]
        made += [o.name for o in bpy.data.objects if o.name not in seen]
        after = se_mod().sworld(ob)
        d = None
        if len(new) == 1:
            W = ce.world(new[0])
            q = [sc.curve_eval(W, W[1][W[0]] + (W[1][-W[0] - 1] - W[1][W[0]]) * x, 0)[0] for x in (0, 0.3, 0.7, 1)]
            cl = [sc.surface_closest(before, tuple(p)) for p in q]   # on the surface, at u = 0.5
            d = max(max(c[2] / k for c in cl), max(abs(c[0] - 0.5) for c in cl) * 100)
        ok = r == {'FINISHED'} and len(new) == 1 and after[4] == before[4] and d is not None and d < 0.01
        check("Insert Type Curve on surface: the U = 0.5 isoparm as a curve on surface, the surface unchanged",
              ok, (r, len(new), after[4], d))
    finally:
        for n in made + [ob.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_round_options():
    """Round (Alias 2027 help; not compared in Alias): between a floor and a wall meeting at a right angle, Trim Type
    Curves on Surface makes two curves on surface at the contacts (10 mm from the edge) and trims nothing; Continuity
    G2 Curvature builds the G2 section (degree 5 across)."""
    def plate(name, pts):
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                     None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A = plate("SMOKE_rnd_a", [(0, 10200, 0), (0, 10300, 0), (100, 10200, 0), (100, 10300, 0)])
    B = plate("SMOKE_rnd_b", [(100, 10200, 0), (100, 10300, 0), (100, 10200, 100), (100, 10300, 100)])
    ctx.view_layer.update()
    made, res = [], {}
    try:
        for key, kw in (("cos", {"trim_type": "COS"}), ("g2", {"section": "G2_CURVATURE", "trim_type": "OFF"})):
            seen = {o.name for o in bpy.data.objects}
            r = bpy.ops.surfcore.round('EXEC_DEFAULT', radius=10 * k, edges_json=json.dumps([[A.name, "U1"]]), **kw)
            new = [o for o in bpy.data.objects if o.name not in seen]
            made += [o.name for o in new]
            fil = [o for o in new if root.is_surface(o)]
            cos = [o for o in new if "sc_cos" in o]
            info = {"r": r, "fil": [(json.loads(o["sc_surface"])["du"], json.loads(o["sc_surface"])["dv"]) for o in fil],
                    "cos": len(cos), "trimmed": ["sc_trim" in A, "sc_trim" in B]}
            if cos:
                d = []
                for c in cos:
                    P = np.array(ce.world(c)[2]) / k
                    d.append(round(float(max(np.abs(100 - P[:, 0]).max(), np.abs(P[:, 2]).max())), 3))
                info["dist"] = sorted(d)
            res[key] = info
        c, g = res["cos"], res["g2"]
        ok = (c["r"] == {'FINISHED'} and c["cos"] == 2 and c["trimmed"] == [False, False]
              and c.get("dist") and all(abs(x - 10) < 0.01 for x in c["dist"])
              and g["r"] == {'FINISHED'} and len(g["fil"]) == 1 and 5 in g["fil"][0] and g["cos"] == 0)
        check("Round Trim Type Curves on Surface (two contact curves 10 mm from the edge, nothing trimmed); "
              "G2 Curvature (degree 5 across)", ok, res)
    finally:
        for n in made + [A.name, B.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_symmetry_align_project():
    """Symmetry Plane Align Project For Position (Alias 2027 help, default on; not compared in Alias): a plate whose
    edge ends 5 mm short of the plane Y = 0: on, the edge lands on the plane and the next row straight across it;
    off, the edge stays 5 mm away and only the next row is made straight across (tangent normal to the plane)."""
    res = {}
    made = []
    try:
        for flag in (True, False):
            pts = [(40 * i, -50 + 22.5 * j, 3.0 * j * (i + 1)) for i in range(3) for j in range(3)]
            kn = [0, 0, 0, 1, 1, 1]
            ob = root.create_cage("SMOKE_sya", (2, 2, kn, kn, 3, 3, [tuple(c * k for c in q) for q in pts], None),
                                  [ctx.collection])
            root.rebuild_display(ob)
            made.append(ob.name)
            pick([ob])
            r = bpy.ops.surfcore.symmetry_align('EXEC_DEFAULT', plane="Y", project_for_position=flag)
            H = np.array(se_mod().sworld(ob)[6]).reshape(3, 3, 3) / k
            edge, nxt = H[:, -1], H[:, -2]
            res[flag] = (r, round(float(np.abs(edge[:, 1]).max()), 4),
                         round(float(np.abs(nxt[:, [0, 2]] - edge[:, [0, 2]]).max()), 6))
        on, off = res[True], res[False]
        ok = (on[0] == {'FINISHED'} and on[1] < 1e-4 and on[2] < 1e-6
              and off[0] == {'FINISHED'} and abs(off[1] - 5) < 1e-3 and off[2] < 1e-6)
        check("Symmetry Plane Align Project For Position: on puts the edge on the plane, off keeps it 5 mm away; "
              "both make the tangent normal to the plane", ok, res)
    finally:
        for n in made:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_curve_fillet_g3():
    """Curve Fillet Section Type G3 Curvature (Alias 2027 help; Alias' G3 section of the Symmetric Fillet, degree 7;
    not compared in Alias): between a cubic whose curvature changes and a line, the fillet takes the cubic's
    curvature and curvature derivative (d kappa / ds) at its contact, curvature 0 and its derivative 0 at the line,
    the middle radius of curvature the Center Radius 5 mm. G2 there matches the curvature only."""
    cub = ce.new_curve(ctx, "SMOKE_cg3_cub", (3, [0.0] * 4 + [1.0] * 4,
                                             [(0.0, 0.0, 0.0), (40 * k, 0.0, 0.0), (70 * k, 20 * k, 0.0),
                                              (80 * k, 60 * k, 0.0)], None))
    lin = ce.new_curve(ctx, "SMOKE_cg3_lin", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 0.0, 0.0), (0.0, 100 * k, 0.0)], None))
    made, res = [], {}

    def curv(C, u):
        d = sc.curve_eval(C, u, 2)
        d1, d2 = np.array(d[1]), np.array(d[2])
        return float(np.cross(d1, d2)[2] / np.linalg.norm(d1) ** 3)

    def dkds(C, u):                             # exact: d kappa / ds of a plane curve from its first 3 derivatives
        d = sc.curve_eval(C, u, 3)
        d1, d2, d3 = np.array(d[1]), np.array(d[2]), np.array(d[3])
        sp = float(np.linalg.norm(d1))
        cr = float(np.cross(d1, d2)[2])
        dk = float(np.cross(d1, d3)[2]) / sp ** 3 - 3.0 * cr * float(np.dot(d1, d2)) / sp ** 5
        return dk / sp
    try:
        for sec in ("G3", "G2"):
            seen = {o.name for o in bpy.data.objects}
            pick([cub, lin])
            r = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), section=sec, radius=5 * k)
            nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            made += [o.name for o in bpy.data.objects if o.name not in seen]
            if r != {'FINISHED'} or len(nn) != 1:
                res[sec] = (r, len(nn))
                continue
            C, W = ce.world(nn[0]), ce.world(cub)
            ends = {}
            for u in (C[1][0], C[1][-1]):
                q = sc.curve_eval(C, u, 0)[0]
                uc, pc = sc.curve_closest(W, tuple(q))[:2]
                on_cub = float(np.linalg.norm(np.array(pc) - np.array(q))) < 1e-6 * k
                # the fillet and the cubic may run opposite ways: kappa and dk/ds compared in magnitude
                tf = np.array(sc.curve_eval(C, u, 1)[1])
                tc = np.array(sc.curve_eval(W, uc, 1)[1])
                same = 1.0 if np.dot(tf, tc) > 0 else -1.0
                if on_cub:
                    ends["cub"] = (round(abs(curv(C, u)) * k, 7), round(abs(curv(W, uc)) * k, 7),
                                   round(dkds(C, u) * k * k, 7), round(dkds(W, uc) * k * k, 7))
                else:
                    ends["lin"] = (round(abs(curv(C, u)) * k, 8), round(abs(dkds(C, u)) * k * k, 8))
            mid = 0.5 * (C[1][0] + C[1][-1])
            res[sec] = (C[0], round(1.0 / abs(curv(C, mid)) / k, 4), ends)
        g3, g2 = res.get("G3"), res.get("G2")
        ok = g3 is not None and len(g3) == 3 and g2 is not None and len(g2) == 3
        if ok:
            c3, l3, c2 = g3[2].get("cub"), g3[2].get("lin"), g2[2].get("cub")
            ok = (g3[0] == 7 and abs(g3[1] - 5) < 1e-3 and g2[0] == 5 and c3 is not None and l3 is not None
                  and abs(c3[0] - c3[1]) < 1e-6 and abs(abs(c3[2]) - abs(c3[3])) < 1e-3 * max(abs(c3[3]), 1e-9) + 1e-7
                  and l3[0] < 1e-7 and l3[1] < 1e-6
                  and c2 is not None and abs(c2[0] - c2[1]) < 1e-6 and abs(abs(c2[2]) - abs(c2[3])) > 1e-4)
        check("Curve Fillet G3 Curvature: degree 7, middle radius 5 mm, the cubic's curvature and its derivative at the "
              "contact, 0 / 0 at the line (G2 matches the curvature only)", ok, res)
    finally:
        for n in made + [cub.name, lin.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_curve_fillet_tangent_offset():
    """Curve Fillet Construction Type Chord, Specify Tangent Offset (Alias 2027 help; not compared in Alias): two
    perpendicular lines meeting at (0, 300) mm, Tangent Offset 10 mm: both contacts 10 mm from the corner (Chordal
    Length 10 mm: 7.07 mm)."""
    L1 = ce.new_curve(ctx, "SMOKE_cto_l1", (1, [0.0, 0.0, 1.0, 1.0], [(100 * k, 300 * k, 0.0), (0.0, 300 * k, 0.0)], None))
    L2 = ce.new_curve(ctx, "SMOKE_cto_l2", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 300 * k, 0.0), (0.0, 400 * k, 0.0)], None))
    made, res = [], {}
    try:
        for spec in ("TANGENT_OFFSET", "CHORDAL"):
            seen = {o.name for o in bpy.data.objects}
            pick([L1, L2])
            r = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), construction="CHORD",
                                              chord=10 * k, specify=spec)
            nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            made += [o.name for o in bpy.data.objects if o.name not in seen]
            if r != {'FINISHED'} or len(nn) != 1:
                res[spec] = (r, len(nn))
                continue
            C = ce.world(nn[0])
            ends = [np.array(sc.curve_eval(C, u, 0)[0]) / k for u in (C[1][0], C[1][-1])]
            res[spec] = sorted(round(float(np.hypot(q[0], q[1] - 300)), 4) for q in ends)
        t, c = res.get("TANGENT_OFFSET"), res.get("CHORDAL")
        ok = (isinstance(t, list) and isinstance(c, list) and all(abs(x - 10) < 1e-3 for x in t)
              and all(abs(x - 10 / 2 ** 0.5) < 1e-3 for x in c))
        check("Curve Fillet Specify Tangent Offset 10 mm: contacts 10 mm from the corner (Chordal Length: 7.07)", ok, res)
    finally:
        for n in made + [L1.name, L2.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_curve_fillet_g2():
    """Curve Fillet Section Type G2 Curvature (Alias 2027 help; Surfcore's construction, not compared in Alias):
    degree 5, the middle radius of curvature the Center Radius 5 mm; between two lines its end curvature is 0,
    between a 50 mm arc and a line it takes the arc's curvature 1/50 at the arc's contact and 0 at the line's."""
    w = 0.5 ** 0.5
    arc = ce.new_curve(ctx, "SMOKE_cg2_arc", (2, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
                                             [(0.0, 0.0, 0.0), (50 * k, 0.0, 0.0), (50 * k, -50 * k, 0.0)], [1.0, w, 1.0]))
    L1 = ce.new_curve(ctx, "SMOKE_cg2_l1", (1, [0.0, 0.0, 1.0, 1.0], [(100 * k, 300 * k, 0.0), (0.0, 300 * k, 0.0)], None))
    L2 = ce.new_curve(ctx, "SMOKE_cg2_l2", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 300 * k, 0.0), (0.0, 400 * k, 0.0)], None))
    L3 = ce.new_curve(ctx, "SMOKE_cg2_l3", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 0.0, 0.0), (0.0, 100 * k, 0.0)], None))
    made, res = [], {}

    def curv(C, u):
        d = sc.curve_eval(C, u, 2)
        d1, d2 = np.array(d[1]), np.array(d[2])
        return float(np.linalg.norm(np.cross(d1, d2)) / np.linalg.norm(d1) ** 3) * k
    try:
        for key, pair in (("lines", [L1, L2]), ("arc", [arc, L3])):
            seen = {o.name for o in bpy.data.objects}
            pick(pair)
            r = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), section="G2", radius=5 * k)
            nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            made += [o.name for o in bpy.data.objects if o.name not in seen]
            if r == {'FINISHED'} and len(nn) == 1:
                C = ce.world(nn[0])
                ends = []
                for u in (0.0, 1.0):
                    p = np.array(sc.curve_eval(C, u, 0)[0]) / k
                    ends.append((round(curv(C, u), 6), round(float(np.hypot(p[0], p[1] - (300 if key == "lines" else 0))), 3)))
                res[key] = (C[0], round(1.0 / curv(C, 0.5), 5), sorted(ends, key=lambda e: e[0]))
                if key == "arc":                # the stored arc is a non-rational fit: its own curvature there
                    Wa = ce.world(arc)
                    ends_p = [sc.curve_eval(C, u, 0)[0] for u in (0.0, 1.0)]
                    cl = min(((sc.curve_closest(Wa, tuple(q)), q) for q in ends_p),
                             key=lambda cq: float(np.linalg.norm(np.array(cq[0][1]) - np.array(cq[1]))))[0]
                    want_k = curv(Wa, cl[0])
                    got_k = max(curv(C, 0.0), curv(C, 1.0))
                    res["arc_k"] = (round(want_k, 7), round(got_k, 7))
            else:
                res[key] = (r, len(nn))
        li, ar = res.get("lines"), res.get("arc")
        ok = (li is not None and len(li) == 3 and li[0] == 5 and abs(li[1] - 5) < 1e-3
              and max(e[0] for e in li[2]) < 1e-6
              and ar is not None and len(ar) == 3 and ar[0] == 5 and abs(ar[1] - 5) < 1e-3
              and ar[2][0][0] < 1e-6 and abs(ar[2][1][0] - 1 / 50) < 5e-5
              and abs(res["arc_k"][0] - res["arc_k"][1]) < 1e-6)
        check("Curve Fillet G2 Curvature: degree 5, middle radius 5 mm, curvature 0 at a line, 1/50 at a 50 mm arc", ok, res)
        # Construction Type Chord (Alias default 10 mm): the contacts 10 mm apart (G1 Tangent between the lines)
        seen = {o.name for o in bpy.data.objects}
        pick([L1, L2])
        r = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), construction="CHORD", chord=10 * k)
        nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += [o.name for o in bpy.data.objects if o.name not in seen]
        d = None
        if len(nn) == 1:
            C = ce.world(nn[0])
            d = float(np.linalg.norm(np.array(C[2][0]) - np.array(C[2][-1]))) / k
        # Curvature Side 2 (the line): the arc's contact no longer takes its curvature
        seen = {o.name for o in bpy.data.objects}
        pick([arc, L3])
        r3 = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), section="G2", radius=5 * k,
                                           curvature_side="SIDE2")
        n3 = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += [o.name for o in bpy.data.objects if o.name not in seen]
        ks = None
        if len(n3) == 1:
            C3 = ce.world(n3[0])
            ks = (round(curv(C3, 0.0), 7), round(curv(C3, 1.0), 7))
        check("Curve Fillet Curvature Side 2: no curvature at either contact (the second curve is a line)",
              r3 == {'FINISHED'} and ks is not None and max(ks) < 1e-6, (r3, ks))
        check("Curve Fillet Construction Type Chord: the contacts 10 mm apart", r == {'FINISHED'} and d is not None
              and abs(d - 10) < 1e-3, (r, d))
    finally:
        for n in made + [arc.name, L1.name, L2.name, L3.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_revolve_periodic():
    """Revolve Periodic (Alias 2027 help; prefs: off, degree 5, 12 spans; not compared in Alias): a line 30 mm from
    the X axis revolved about it with Periodic gives one surface, degree 5 with 12 spans around, its points 30 mm
    from the axis, smooth across the seam (equal first derivatives on both sides)."""
    L = ce.new_curve(ctx, "SMOKE_rvp", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 30 * k, 0.0), (40 * k, 30 * k, 0.0)], None))
    ctx.view_layer.update()
    made = []
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([L])
        r = bpy.ops.surfcore.revolve('EXEC_DEFAULT', axis_space="GLOBAL", axis="X", periodic=True)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made += [o.name for o in bpy.data.objects if o.name not in seen]
        info = [r, len(new)]
        ok = r == {'FINISHED'} and len(new) == 1
        if ok:
            S = se_mod().sworld(new[0])
            dv = S[1]
            spans = len(set(S[3][dv:-dv])) - 1
            v0, v1 = S[3][dv], S[3][-dv - 1]
            Q = np.array(sc.surface_eval(S, [(0.5, v0 + (v1 - v0) * t) for t in np.linspace(0, 1, 49)])[0]) / k
            rad = np.hypot(Q[:, 1], Q[:, 2])
            e = 1e-6 * (v1 - v0)
            pa, pb = np.array(sc.surface_eval(S, [(0.5, v0 + e), (0.5, v1 - e)])[0])
            p0 = np.array(sc.surface_eval(S, [(0.5, v0)])[0][0])
            seam = float(np.linalg.norm((pa - p0) / e + (pb - p0) / e)) / float(np.linalg.norm((pa - p0) / e))
            info += [dv, spans, round(float(np.abs(rad - 30).max()), 4), round(seam, 5)]
            ok = dv == 5 and spans == 12 and np.abs(rad - 30).max() < 0.05 and seam < 1e-3
        check("Revolve Periodic: one surface, degree 5 with 12 spans around, 30 mm from the axis, smooth at the seam",
              ok, info)
        # Axis Options Picked Vector: a construction vector at (0, 10 mm, 0) along X: the radius is 30 - 10 = 20 mm
        from mathutils import Matrix
        vo = bpy.data.objects.new("SMOKE_rvp_vec", None)
        vo["sc_construction"] = "VECTOR"
        ctx.collection.objects.link(vo)
        made.append(vo.name)
        vo.matrix_world = Matrix(((0, 0, 1, 0), (0, 1, 0, 10 * k), (-1, 0, 0, 0), (0, 0, 0, 1)))  # z axis -> world X
        ctx.view_layer.update()
        seen = {o.name for o in bpy.data.objects}
        pick([L])
        r2 = bpy.ops.surfcore.revolve('EXEC_DEFAULT', axis_space="PICKED", picked_vector=vo.name)
        n2 = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made += [o.name for o in bpy.data.objects if o.name not in seen]
        rr = None
        if len(n2) == 1:
            S2 = se_mod().sworld(n2[0])
            Q2 = np.array(sc.surface_eval(S2, [(0.5, S2[3][0] + (S2[3][-1] - S2[3][0]) * t)
                                               for t in np.linspace(0, 1, 25)])[0]) / k
            rr = round(float(np.abs(np.hypot(Q2[:, 1] - 10, Q2[:, 2]) - 20).max()), 4)
        check("Revolve Axis Options Picked Vector: about the construction vector's line (radius 20 mm)",
              r2 == {'FINISHED'} and rr is not None and rr < 0.05, (r2, rr))   # degree 5, 1 span: 0.03 mm off
    finally:
        for n in made + [L.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_extrude_picked_vector():
    """Extrude Direction Picked Vector (Alias 2027 help; not compared in Alias): a line extruded 30 mm along a
    construction vector pointing along (0, 0.6, 0.8): the far edge is the line moved by (0, 18, 24) mm."""
    from mathutils import Matrix, Vector
    L = mk("epv_line", [(0, 8600, 0), (20, 8600, 0)], 1)
    vo = bpy.data.objects.new("SMOKE_epv_vec", None)
    vo["sc_construction"] = "VECTOR"
    ctx.collection.objects.link(vo)
    z = Vector((0.0, 0.6, 0.8))
    x = Vector((1.0, 0.0, 0.0))
    vo.matrix_world = Matrix((x, z.cross(x), z)).transposed().to_4x4()
    ctx.view_layer.update()
    made = []
    try:
        pick([L])
        r, new = _new_surface(bpy.ops.surfcore.extrude, direction="PICKED", picked_vector=vo.name, distance=30 * k)
        made.extend(new)
        mv = None
        if r == {'FINISHED'} and len(new) == 1:
            P = np.array(se_mod().sworld(new[0])[6]) / k
            mv = np.round(P.max(axis=0) - np.array([20, 8600, 0]), 4).tolist()
        check("Extrude Direction Picked Vector: 30 mm along the construction vector (0, 0.6, 0.8)",
              mv is not None and np.allclose(mv, [0, 18, 24], atol=2e-3), (r, mv))
    finally:
        for o in made + [L, vo]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_crown_options():
    """Crown Options of Skin and Multi-Surface Draft (Alias 2027 help, Surface Tool Common Parameters: Crown Shape 1 =
    degree 2, one centre CV row; not compared in Alias): two parallel lines 40 mm apart skinned with Proportional
    0.1 bulge 4 mm in the middle (degree 2 across); Absolute 3 mm with Flip the other way; a 10 mm draft with
    Absolute 2 mm bulges 2 mm."""
    A = mk("crw_a", [(0, 8700, 0), (60, 8700, 0)], 1)
    B = mk("crw_b", [(0, 8740, 0), (60, 8740, 0)], 1)
    made, res = [], {}

    def bulge(S):
        du, dv = S[0], S[1]
        uv = (0.5 * (S[2][du] + S[2][-du - 1]), 0.5 * (S[3][dv] + S[3][-dv - 1]))
        return round(float(sc.surface_eval(S, [uv])[0][0][2]) / k, 4)
    try:
        for key, kw in (("prop", dict(crown_mode="PROPORTIONAL", crown_proportional=0.1)),
                        ("abs", dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_flip=True))):
            pick([A, B])
            r, new = _new_surface(bpy.ops.surfcore.skin, **kw)
            made.extend(new)
            if r == {'FINISHED'} and len(new) == 1:
                S = se_mod().sworld(new[0])
                res[key] = (min(S[0], S[1]), max(S[0], S[1]), abs(bulge(S)), bulge(S))
        pick([A])
        r, new = _new_surface(bpy.ops.surfcore.draft, pull="Z", length=10 * k, crown_mode="ABSOLUTE",
                              crown_absolute=2 * k)
        made.extend(new)
        if r == {'FINISHED'} and len(new) == 1:
            S = se_mod().sworld(new[0])
            du, dv = S[0], S[1]
            uv = (0.5 * (S[2][du] + S[2][-du - 1]), 0.5 * (S[3][dv] + S[3][-dv - 1]))
            q = np.array(sc.surface_eval(S, [uv])[0][0]) / k
            res["draft"] = (sorted((du, dv)), round(abs(q[1] - 8700), 4), round(q[2], 4))
        pr, ab, dr = res.get("prop"), res.get("abs"), res.get("draft")
        ok = (pr is not None and pr[1] == 2 and abs(pr[2] - 4) < 1e-3 and ab is not None and abs(ab[2] - 3) < 1e-3
              and np.sign(ab[3]) == -np.sign(pr[3]) and dr is not None and 2 in dr[0] and abs(dr[1] - 2) < 1e-3
              and abs(dr[2] - 5) < 1e-3)
        check("Crown: Skin Proportional 0.1 (4 mm over 40), Absolute 3 mm flipped, Draft Absolute 2 mm", ok, res)
    finally:
        for o in made + [A, B]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_crown_shape_position():
    """Crown Shape / Crown Position (Alias 2023 help, Skin: Shape other than 1 gives degree 3 with two centre CV rows,
    closer to the edges below 1, closer to the centre above; Position moves the crown from the middle toward an
    edge; prefs mo_vsrskin_crown_shape 1.0, crown_bias 0; not compared in Alias): two lines 40 mm apart, Absolute
    4 mm. Shape 1: degree 2; shape 0.5 / 3: degree 3, centre rows at 1/6 and 1/2 of the width, middle still 4 mm;
    Position 0.5: degree 2, the middle CV at 3/4 of the width (as Alias 2027.1's chamfer crown)."""
    A = mk("crs_a", [(0, 8800, 0), (60, 8800, 0)], 1)
    B = mk("crs_b", [(0, 8840, 0), (60, 8840, 0)], 1)
    made, res = [], {}
    try:
        for key, kw in (("s1", {}), ("s05", {"crown_shape": 0.5}), ("s3", {"crown_shape": 3.0}),
                        ("p05", {"crown_position": 0.5})):
            pick([A, B])
            r, new = _new_surface(bpy.ops.surfcore.skin, crown_mode="ABSOLUTE", crown_absolute=4 * k, **kw)
            made.extend(new)
            if r != {'FINISHED'} or len(new) != 1:
                continue
            S = se_mod().sworld(new[0])
            du, dv, ku, kv, nu, nv = S[:6]
            G = np.asarray(S[6]).reshape(nu, nv, 3) / k
            across = "v" if abs(G[0, -1, 1] - G[0, 0, 1]) > abs(G[-1, 0, 1] - G[0, 0, 1]) else "u"
            deg = dv if across == "v" else du
            sec = G[0] if across == "v" else G[:, 0]        # one section's CVs across
            fr = [round(float((q[1] - 8800) / 40), 4) for q in sec]
            ts = np.linspace(0, 1, 201)
            uvs = [(0.5 * (ku[du] + ku[-du - 1]), kv[dv] + (kv[-dv - 1] - kv[dv]) * t) if across == "v" else
                   (ku[du] + (ku[-du - 1] - ku[du]) * t, 0.5 * (kv[dv] + kv[-dv - 1])) for t in ts]
            P = np.array(sc.surface_eval(S, uvs)[0]) / k
            top = P[int(np.argmax(np.abs(P[:, 2])))]
            mid = P[100]
            res[key] = (deg, fr, round(abs(float(mid[2])), 4), round(float((top[1] - 8800) / 40), 3),
                        json.loads(new[0]["sc_build"])["crown"])
        ok = len(res) == 4
        if ok:
            s1, s05, s3, p05 = res["s1"], res["s05"], res["s3"], res["p05"]
            ok = (s1[0] == 2 and abs(s1[2] - 4) < 1e-3 and s05[0] == 3 and abs(min(s05[1][1], 1 - s05[1][1]) - 1 / 6) < 1e-3
                  and abs(s05[2] - 4) < 1e-3 and s3[0] == 3 and abs(min(s3[1][1], 1 - s3[1][1]) - 0.5) < 1e-3 and abs(s3[2] - 4) < 1e-3
                  and p05[0] == 2 and abs(min(p05[1][1], 1 - p05[1][1]) - 0.25) < 1e-3 and s05[4].get("shape") == 0.5
                  and "shape" not in s1[4])
        check("Crown Shape / Position (Alias 2027.1's rule, alias_check/CROWN_2027.md): shape 1 degree 2, 0.5 / 3 degree "
              "3 with centre rows at 1/6 / 1/2 (middle 4 mm), Position 0.5: degree 2, middle CV at 3/4", ok, res)
    finally:
        for o in made + [A, B]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_draft_crown_type():
    """Multi-Surface Draft Crown Type (Alias 2023 help: Central, both edges follow the draft angle and the surface
    crowns in the middle; End, the first CV follows the draft angle and the height is measured at the last CV; not
    compared in Alias): a 20 mm draft straight up (pull Z) from a line, Absolute 3 mm. Central: the far edge on the
    draft line, the middle 3 mm off; End: the far edge 3 mm off, the surface leaves the curve along the draft."""
    A = mk("dct", [(0, 10100, 0), (60, 10100, 0)], 1)
    res = {}
    for ct in ("CENTRAL", "END"):
        pick([A])
        r, new = _new_surface(bpy.ops.surfcore.draft, pull="Z", length=20 * k, crown_mode="ABSOLUTE",
                              crown_absolute=3 * k, crown_type=ct)
        if r != {'FINISHED'} or len(new) != 1:
            res[ct] = (r, len(new))
            continue
        S = se_mod().sworld(new[0])
        du, dv, ku, kv, nu, nv = S[:6]
        G = np.asarray(S[6]).reshape(nu, nv, 3) / k
        sec = G[0] if np.ptp(G[0][:, 2]) > np.ptp(G[:, 0][:, 2]) else G[:, 0]     # one section across
        if sec[0][2] > sec[-1][2]:
            sec = sec[::-1]                     # from the curve (z 0) upward
        off = [round(float(q[1] - 10100), 4) for q in sec]
        res[ct] = (len(sec), off, json.loads(new[0]["sc_build"])["crown"].get("type"))
    c, e = res.get("CENTRAL"), res.get("END")
    ok = (c is not None and len(c) == 3 and e is not None and len(e) == 3 and abs(c[1][-1]) < 1e-6
          and abs(abs(c[1][1]) - 6) < 1e-4 and abs(abs(e[1][-1]) - 3) < 1e-4 and abs(e[1][1]) < 1e-6 and c[2] is None
          and e[2] == "END")
    check("Draft Crown Type: Central bulges in the middle (far edge on the draft), End moves the far edge 3 mm", ok, res)


def t_draft_picked_vector():
    """Multi-Surface Draft Draft Vector Picked / Retain Vector (Alias 2023 help; not compared in Alias): a draft
    along a construction vector (0, 1, 1) / sqrt 2 runs 20 mm along it (angle 0); Retain Vector with pull X leaves a
    construction vector along X; Picked without a vector is cancelled."""
    tt = sys.modules[M + ".trimtool"]
    A = mk("dpv", [(0, 10300, 0), (60, 10300, 0)], 1)
    vob = tt.construction_vector(ctx, (0.0, 1.0, 1.0))
    seen = {o.name for o in bpy.data.objects}
    pick([A])
    r0 = bpy.ops.surfcore.draft('EXEC_DEFAULT', pull="PICKED", picked_vector="", length=20 * k)
    pick([A])
    r, new = _new_surface(bpy.ops.surfcore.draft, pull="PICKED", picked_vector=vob.name, length=20 * k)
    d = None
    if r == {'FINISHED'} and len(new) == 1:
        G = np.asarray(se_mod().sworld(new[0])[6]) / k
        far = G[np.argmax(G[:, 2])]
        d = [round(float(x), 4) for x in far - np.array([far[0], 10300.0, 0.0])]
    pick([A])
    seen2 = {o.name for o in bpy.data.objects}
    r2, new2 = _new_surface(bpy.ops.surfcore.draft, pull="X", length=20 * k, retain_vector=True)
    vec = [o for o in bpy.data.objects if o.name not in seen2 and o.get("sc_construction") == "VECTOR"]
    ax = [round(float(x), 6) for x in vec[0].matrix_world.col[2][:3]] if len(vec) == 1 else None
    for o in [o for o in bpy.data.objects if o.name not in seen] + [vob]:
        bpy.data.objects.remove(o)
    s2 = 20 / 2 ** 0.5
    ok = (r0 == {'CANCELLED'} and d is not None and abs(d[1] - s2) < 1e-3 and abs(d[2] - s2) < 1e-3
          and r2 == {'FINISHED'} and ax == [1.0, 0.0, 0.0])
    check("Draft Vector Picked: 20 mm along the construction vector (0, 1, 1); Retain Vector keeps pull X as one; "
          "no vector: cancelled", ok, (r0, d, r2, ax))


def t_ball_corner_build_off():
    """Ball Corner Build Surface off (Alias 2027 help: only the hole; not compared in Alias): the box corner of the
    Alias test, the floor and the two floor fillets trimmed, no corner surface left."""
    def plate(name, f):
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
        ob = root.create_cage("SMOKE_bco_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plate("floor", lambda a, b: (80 + 120 * a, 80 + 120 * b, 0))
    wa = plate("wallA", lambda a, b: (200, 80 + 120 * b, 120 * a))
    wb = plate("wallB", lambda a, b: (80 + 120 * a, 200, 120 * b))
    F = []
    try:
        for a, b in ((floor, wa), (floor, wb), (wa, wb)):
            pick([a, b])
            r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k, trim=True)
            F += new
        ok, info = len(F) == 3, len(F)
        if ok:
            before = {o.name: o.get("sc_trim") for o in (floor, F[0], F[1])}
            pick([F[1], F[0], F[2], floor])
            r, new = _new_surface(bpy.ops.surfcore.ball_corner, build_surface=False)
            changed = [o.get("sc_trim") != before[o.name] for o in (floor, F[0], F[1])]
            ok = r == {'FINISHED'} and new == [] and all(changed)
            info = (r, [o.name for o in new], changed)
        check("Ball Corner Build Surface off: the floor and the two floor fillets trimmed, no surface", ok, info)
    finally:
        names = [o.name for o in F + [floor, wa, wb]]
        for n in names:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_profile_blend_g2():
    """Profile Blend Continuity G2 (Alias 2027 help: degree 4 across for G2 on one side; not compared in Alias): a
    floor curving up as the parabola z = x^2 / 400 (curvature 0.003578 / mm at its edge x = 100) and a flat step at
    z 60: with G2 first the blend is degree 4 across and its section's curvature at the floor edge is the floor's."""
    def srf(name, du, ku, nu, pts):
        S = (du, 1, ku, [0, 0, 1, 1], nu, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A = srf("SMOKE_pbg2_floor", 2, [0, 0, 0, 1, 1, 1], 3,
            [(0, 9800, 0), (0, 10000, 0), (50, 9800, 0), (50, 10000, 0), (100, 9800, 25), (100, 10000, 25)])
    B = srf("SMOKE_pbg2_step", 1, [0, 0, 1, 1], 2,
            [(160, 9800, 60), (160, 10000, 60), (260, 9800, 60), (260, 10000, 60)])
    prof = mk("pbg2_prof", [(100, 9900, 25), (125, 9900, 37), (140, 9900, 58), (170, 9900, 60)])
    made = []
    try:
        pick([A, B, prof])
        r, new = _new_surface(bpy.ops.surfcore.profile_blend, continuity_a="G2")
        made += new
        ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
        if ok:
            F = st.surface_world(new[0].name)
            u = 0.5 * (F[2][F[0]] + F[2][-F[0] - 1])
            v0, v1 = F[3][F[1]], F[3][-F[1] - 1]
            ends = sc.surface_eval(F, [(u, v0), (u, v1)])[0]
            sgn = 1 if abs(ends[0][0] / k - 100) < abs(ends[1][0] / k - 100) else -1
            h = 1e-3 * (v1 - v0)
            vs = [v0 + i * h for i in range(4)] if sgn > 0 else [v1 - i * h for i in range(4)]
            q = [np.array(x) / k for x in sc.surface_eval(F, [(u, v) for v in vs])[0]]
            d1 = (-3 * q[0] + 4 * q[1] - q[2]) / (2 * h)
            d2 = (2 * q[0] - 5 * q[1] + 4 * q[2] - q[3]) / h ** 2
            kv = float(np.linalg.norm(np.cross(d1, d2)) / np.linalg.norm(d1) ** 3)
            want = (1 / 200) / (1 + 0.25) ** 1.5
            info = (F[0], F[1], round(kv, 6), round(want, 6))
            ok = F[1] == 4 and abs(kv - want) < 0.02 * want
        check("Profile Blend Continuity G2: degree 4 across, the section's curvature at the floor edge is the floor's "
              "(0.003578 / mm)", ok, info)
    finally:
        for o in made + [A, B, prof]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_combine_smooth():
    """Combine Surfaces U / V Smooth and Auto Smooth (Alias 2027 help; not compared in Alias): two wavy pieces
    combined explicitly (degree 3, 6 x 3 spans): U Smooth 1 deviates more than 0; Auto Smooth U with Max Smoothing
    Deviation halfway between the two finds a value in (0, 1) and keeps the deviation within it."""
    def piece(name, x0):
        pts = [((x0 + 25 * i), 10500 + 25 * j, 3.0 * math.sin((x0 + 25 * i) / 9.0) * (1 + 0.2 * j)) for i in range(5)
               for j in range(4)]
        kn_u = [0, 0, 0, 0, 0.5, 1, 1, 1, 1]
        kn_v = [0, 0, 0, 0, 1, 1, 1, 1]
        ob = root.create_cage(name, (3, 3, kn_u, kn_v, 5, 4, [tuple(c * k for c in q) for q in pts], None),
                              [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A, B = piece("SMOKE_cms_a", 0), piece("SMOKE_cms_b", 100)
    mf = sys.modules[M + ".meshfit"]
    made, res = [], {}
    try:
        for key, kw in (("s0", {}), ("s1", {"u_smooth": 1.0}), ("auto", {"auto_u": True})):
            if key == "auto":                   # the limit halfway between the two
                if len(res) < 2:
                    break
                res["mid"] = round(0.5 * (res["s0"] + res["s1"]), 4)
                kw = {**kw, "max_smooth_dev": res["mid"] * k}
            seen = {o.name for o in bpy.data.objects}
            pick([A, B])
            r = bpy.ops.surfcore.combine_surfaces('EXEC_DEFAULT', spans_mode="EXPLICIT", u_spans=6, v_spans=3, **kw)
            new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
            made += [o.name for o in bpy.data.objects if o.name not in seen]
            if r == {'FINISHED'} and len(new) == 1:
                S = se_mod().sworld(new[0])
                pts = []
                for o in (A, B):
                    W = se_mod().sworld(o)
                    pts += sc.surface_eval(W, [(a, b) for a in np.linspace(0, 1, 13) for b in np.linspace(0, 1, 7)])[0]
                res[key] = round(max(sc.surface_closest(S, tuple(p))[2] for p in pts) / k, 4)
        ok = (len(res) == 4 and res["s1"] > res["s0"] + 0.05 and res["s0"] + 0.01 < res["auto"] <= res["mid"] + 0.05)
        check("Combine Surfaces U Smooth (1 smoother, less accurate than 0) and Auto Smooth U within the limit "
              "halfway between", ok, res)
    finally:
        for n in made + [A.name, B.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_chamfer_crown_alias():
    """Surface Fillet G0 Chamfer Crown as Alias 2027.1 (alias_check/CROWN_2027.md): corner C (floor z 0, wall x 3700),
    Tangent Offset 10; every CV in the chord frame (fraction along the chamfer from the floor contact, distance toward
    the corner) equal to Alias' section, for Proportional / Absolute / Flip, Shape 0.5 / 1.2 / 3 and Position."""
    def plate(name, pts):
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                     None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    want = {"prop0.1": [(0, 0), (0.5, 2.8284), (1, 0)], "abs3": [(0, 0), (0.5, 6), (1, 0)],
            "flip": [(0, 0), (0.5, -6), (1, 0)], "s0.5": [(0, 0), (0.16667, 4), (0.83333, 4), (1, 0)],
            "s1.2": [(0, 0), (0.4, 4), (0.6, 4), (1, 0)], "s3": [(0, 0), (0.5, 4), (1, 0)],
            "p0.5": [(0, 0), (0.75, 6), (1, 0)], "p-0.5": [(0, 0), (0.25, 6), (1, 0)],
            "s0.5p0.5": [(0, 0), (0.25, 4), (0.91667, 4), (1, 0)]}
    opts = {"prop0.1": dict(crown_mode="PROPORTIONAL", crown_proportional=0.1),
            "abs3": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k),
            "flip": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_flip=True),
            "s0.5": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_shape=0.5),
            "s1.2": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_shape=1.2),
            "s3": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_shape=3.0),
            "p0.5": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_position=0.5),
            "p-0.5": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_position=-0.5),
            "s0.5p0.5": dict(crown_mode="ABSOLUTE", crown_absolute=3 * k, crown_shape=0.5, crown_position=0.5)}
    L = 10 * math.sqrt(2)
    worst, res = 0.0, {}
    for key, kw in opts.items():
        F = plate("SMOKE_cca_floor", [(3500, 0, 0), (3500, 300, 0), (3800, 0, 0), (3800, 300, 0)])
        W = plate("SMOKE_cca_wall", [(3700, 0, -50), (3700, 300, -50), (3700, 0, 100), (3700, 300, 100)])
        ctx.view_layer.update()
        new = []
        try:
            pick([F, W])
            r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G0_CHAMFER", radius=10 * k, trim=False,
                                  **kw)
            if r == {'FINISHED'} and len(new) == 1:
                S = st.surface_world(new[0].name)
                Q = np.array(S[6]) / k
                x, z = Q[:, 0] - 3690.0, Q[:, 2]
                got = sorted({(round(float((a + b) / math.sqrt(2) / L), 5), round(float((a - b) / math.sqrt(2)), 4))
                              for a, b in zip(x, z)})
                ref = sorted((float(a), float(b)) for a, b in want[key])
                err = (max(max(abs(g[0] - w[0]), abs(g[1] - w[1])) for g, w in zip(got, ref))
                       if len(got) == len(ref) else 1e9)
                res[key] = (min(S[0], S[1]), round(err, 5))
                worst = max(worst, err)
            else:
                res[key] = (r, len(new))
                worst = 1e9
        finally:
            for o in new + [F, W]:
                if o.name in bpy.data.objects:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
    check("Surface Fillet G0 Chamfer Crown as Alias 2027.1: sections for Proportional, Absolute, Flip, Shape, Position "
          "within 1e-4 (along, fraction) / 1e-4 mm", worst < 1.5e-4, res)


def t_fillet_build_theoretical_alias():
    """Surface Fillet Construction Type Arc (Chord) and Build Theoretical as Alias 2027.1
    (alias_check/FILLET_THEO_2027.md). Curved floor (degree 2 across x, z up to 30) and a wall at x 5700, the
    theoretical edge at z 26.6667: Build Theoretical's contacts both 10 mm (straight) from it (Tangent Length) or
    equally far and 10 apart (Chordal Length); Arc (Chord) measures from the tangent lines' corner. A planar 60 degree
    corner (floor z 0, wall through x 7700 leaning over it). G1 Tangent (Form 0.5) and G1 Circular: under these
    construction types Alias draws the cubic circle raised to degree 5, for G1 Tangent with its arms set by the
    Form Factor (core arc_g1_shape). Section CVs at y = 0 against Alias': within 0.002 mm, except Build
    Theoretical's inner CVs (its tangent legs differ, 9.985 / 9.869, and Alias keeps equal arms by a rule not found:
    within 0.05 mm, 0.033 found)."""
    def surf(name, pts, du):
        ku = [0.0] * (du + 1) + [1.0] * (du + 1)
        ob = root.create_cage(name, (du, 1, ku, [0, 0, 1, 1], du + 1, 2, [tuple(c * k for c in q) for q in pts], None),
                              [ctx.collection])
        root.rebuild_display(ob)
        return ob
    curved = ([(5500, 0, 0), (5500, 300, 0), (5650, 0, 60), (5650, 300, 60), (5800, 0, 0), (5800, 300, 0)], 2,
              [(5700, 0, -50), (5700, 300, -50), (5700, 0, 150), (5700, 300, 150)], 5700)
    planar60 = ([(7500, 0, 0), (7500, 300, 0), (7800, 0, 0), (7800, 300, 0)], 1,
                [(7725, 0, -43.30127), (7725, 300, -43.30127), (7625, 0, 129.90381), (7625, 300, 129.90381)], None)
    cases = [
        ("theo TL", curved, "BUILD_THEO", "G1_TANGENT", "TANGENT",
         [(5690.0713, 27.859), (5694.161, 27.422), (5697.0698, 28.4488), (5698.6276, 29.7912), (5700.0, 32.5538),
          (5700.0, 36.6667)]),
        ("theo CD", curved, "BUILD_THEO", "G1_TANGENT", "CHORD",
         [(5692.5086, 27.5907), (5695.593, 27.2411), (5697.7903, 28.0103), (5698.964, 29.0258), (5700.0, 31.1107),
          (5700.0, 34.2148)]),
        ("arc TL", curved, "ARC_CHORD", "G1_TANGENT", "TANGENT",
         [(5690.0566, 27.8606), (5694.1762, 27.4206), (5697.0983, 28.4773), (5698.6389, 29.8621), (5700.0, 32.6554),
          (5700.0, 36.7985)]),
        ("arc CD", curved, "ARC_CHORD", "G1_TANGENT", "CHORD",
         [(5692.541, 27.587), (5695.6254, 27.2371), (5697.8183, 28.0189), (5698.976, 29.0527), (5700.0, 31.1435),
          (5700.0, 34.2476)]),
        ("arc TL 60", planar60, "ARC_CHORD", "G1_TANGENT", "TANGENT",
         [(7690.0, 0.0), (7693.5157, 0.0), (7695.7101, 1.4619), (7696.589, 2.9842), (7696.7578, 5.6156),
          (7695.0, 8.6603)]),
        ("arc TL 60 circular", planar60, "ARC_CHORD", "G1_CIRCULAR", "TANGENT",
         [(7690.0, 0.0), (7692.66667, 0.0), (7694.83333, 1.44338), (7696.16667, 3.75278), (7696.33333, 6.35085),
          (7695.0, 8.66025)]),
    ]
    res, worst = {}, 0.0
    for tag, (fpts, fdeg, wpts, wall_x), construction, section, mode, want in cases:
        F = surf("SMOKE_fbt_floor", fpts, fdeg)
        W = surf("SMOKE_fbt_wall", wpts, 1)
        ctx.view_layer.update()
        new = []
        try:
            pick([F, W])
            r, new = _new_surface(bpy.ops.surfcore.surface_fillet, construction=construction, section=section,
                                  chordal_type=mode, chord_distance=10 * k, form=0.5, trim=False)
            if r == {'FINISHED'} and len(new) == 1:
                S = st.surface_world(new[0].name)
                nu, nv = S[4], S[5]
                G = np.array(S[6]).reshape(nu, nv, 3) / k
                across_u = abs(G[0][0][1] - G[0][-1][1]) < 1e-6
                row = G[0] if across_u else G[:, 0]                 # the section at one end
                if row[0][1] > 150:
                    row = G[-1] if across_u else G[:, -1]
                sec = [(float(q[0]), float(q[2])) for q in row]
                if abs(sec[0][1]) > abs(sec[-1][1]):                # start on the floor
                    sec = sec[::-1]
                if len(sec) == 6:
                    e = [max(abs(a[0] - b[0]), abs(a[1] - b[1])) for a, b in zip(sec, want)]
                    ce, ie = max(e[0], e[-1]), max(e[1:-1])
                else:
                    ce = ie = 1e9
                res[tag] = (S[0], S[1], round(ce, 5), round(ie, 5))
                # Build Theoretical's unequal legs: Alias' inner CVs follow a rule not found (0.033 mm off)
                worst = max(worst, ce, ie / 25.0 if tag.startswith("theo") else ie)
            else:
                res[tag] = (r, len(new))
                worst = 1e9
        finally:
            for o in new + [F, W]:
                if o.name in bpy.data.objects:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
    check("Surface Fillet Arc (Chord) / Build Theoretical as Alias 2027.1 (curved floor, planar 60 degrees; G1 Tangent "
          "and Circular): section CVs within 0.002 mm (Build Theoretical's inner CVs 0.05 mm)", worst < 2e-3, res)


def t_fillet_curved_radius_alias():
    """Surface Fillet, Construction Type Radius, on a curved floor as Alias 2027.1 (alias_check/FILLET_2027.md): floor
    degree 2 (z = 120 t (1 - t), x 5500 .. 5800), wall at x 5700. G1 Tangent Center Radius 5 (Form 0.5), G1 Circular
    radius 10, G1 Tangent Tangent Offset 10, G2 Curvature Tangent Offset 10 (the floor's curvature taken at the
    contact): every section CV at y = 0 within 0.002 mm of Alias'."""
    def surf(name, pts, du):
        ku = [0.0] * (du + 1) + [1.0] * (du + 1)
        ob = root.create_cage(name, (du, 1, ku, [0, 0, 1, 1], du + 1, 2, [tuple(c * k for c in q) for q in pts], None),
                              [ctx.collection])
        root.rebuild_display(ob)
        return ob
    cases = [
        ("G1 tangent CR5", dict(section="G1_TANGENT", specify="CENTER", center_radius=5 * k),
         [(5691.742, 27.6768), (5695.0831, 27.3049), (5697.5896, 28.1246), (5698.908, 29.3044), (5700, 31.7048),
          (5700, 35.0666)]),
        ("G1 circular r10", dict(section="G1_CIRCULAR", radius=10 * k),
         [(5688.9665, 27.9755), (5692.3968, 27.619), (5695.818, 28.7584), (5698.5132, 31.188), (5700, 34.4731),
          (5700, 37.9219)]),
        ("G1 tangent TO10", dict(section="G1_TANGENT", specify="RADIUS", radius=10 * k),
         [(5688.9665, 27.9755), (5693.4409, 27.5105), (5696.7877, 28.6251), (5698.5455, 30.2097), (5700, 33.4234),
          (5700, 37.9219)]),
        ("G2 TO10", dict(section="G2_CURVATURE", specify="RADIUS", radius=10 * k),
         [(5688.96646, 27.97549), (5694.18664, 27.43305), (5698.09141, 26.93647), (5700, 28.73742), (5700, 32.67364),
          (5700, 37.92193)]),
    ]
    res, worst = {}, 0.0
    for tag, kw, want in cases:
        F = surf("SMOKE_fcr_floor", [(5500, 0, 0), (5500, 300, 0), (5650, 0, 60), (5650, 300, 60), (5800, 0, 0),
                                     (5800, 300, 0)], 2)
        W = surf("SMOKE_fcr_wall", [(5700, 0, -50), (5700, 300, -50), (5700, 0, 150), (5700, 300, 150)], 1)
        ctx.view_layer.update()
        new = []
        try:
            pick([F, W])
            r, new = _new_surface(bpy.ops.surfcore.surface_fillet, construction="RADIUS", form=0.5, trim=False, **kw)
            if r == {'FINISHED'} and len(new) == 1:
                S = st.surface_world(new[0].name)
                G = np.array(S[6]).reshape(S[4], S[5], 3) / k
                across_u = abs(G[0][0][1] - G[0][-1][1]) < 1e-6
                row = G[0] if across_u else G[:, 0]
                if row[0][1] > 150:
                    row = G[-1] if across_u else G[:, -1]
                sec = [(float(q[0]), float(q[2])) for q in row]
                if abs(sec[0][1]) > abs(sec[-1][1]):
                    sec = sec[::-1]
                err = (max(max(abs(a[0] - b[0]), abs(a[1] - b[1])) for a, b in zip(sec, want))
                       if len(sec) == 6 else 1e9)
                res[tag] = round(err, 5)
                worst = max(worst, err)
            else:
                res[tag] = (r, len(new))
                worst = 1e9
        finally:
            for o in new + [F, W]:
                if o.name in bpy.data.objects:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
    check("Surface Fillet Radius on a curved floor as Alias 2027.1 (G1 Tangent CR / TO, G1 Circular, G2 TO): section "
          "CVs within 0.002 mm", worst < 2e-3, res)


def t_chamfer_crown():
    """Surface Fillet G0 Chamfer with Crown (Alias 2027 help: Crown Options for G0 Chamfer only; not compared in
    Alias): a floor and a wall at a right angle, chamfer Tangent Offset 10 mm: plain it is ruled (degree 1 across),
    with Crown Absolute 2 mm degree 2 across and its middle 2 mm off the straight chamfer."""
    def plate(name, pts):
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                     None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    made, res = [], {}
    for key, kw in (("plain", {}), ("crown", {"crown_mode": "ABSOLUTE", "crown_absolute": 2 * k})):
        A = plate("SMOKE_chc_a", [(0, 10700, 0), (0, 10800, 0), (100, 10700, 0), (100, 10800, 0)])
        B = plate("SMOKE_chc_b", [(100, 10700, 0), (100, 10800, 0), (100, 10700, 100), (100, 10800, 100)])
        ctx.view_layer.update()
        new = []
        try:
            pick([A, B])
            r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G0_CHAMFER", radius=10 * k, trim=False,
                                  **kw)
            if r == {'FINISHED'} and len(new) == 1:
                S = st.surface_world(new[0].name)
                du, dv = S[0], S[1]
                uv = (0.5 * (S[2][du] + S[2][-du - 1]), 0.5 * (S[3][dv] + S[3][-dv - 1]))
                q = np.array(sc.surface_eval(S, [uv])[0][0]) / k
                # off the straight chamfer x + (-z) = 100 - ... : the line from (90, 0) to (100, 10) in x, z
                off = abs((q[0] - 90) - q[2]) / math.sqrt(2)
                res[key] = (S[1], round(off, 4))
            else:
                res[key] = (r, len(new))
        finally:
            for o in new:
                if o.name in bpy.data.objects:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
            for o in (A, B):
                if o.name in bpy.data.objects:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
    pl, cr = res.get("plain"), res.get("crown")
    ok = (pl is not None and len(pl) == 2 and pl[0] == 1 and pl[1] < 1e-3 and cr is not None and cr[0] == 2
          and abs(cr[1] - 2) < 1e-3)
    check("Surface Fillet G0 Chamfer Crown Absolute 2 mm: degree 2 across, its middle 2 mm off the straight chamfer",
          ok, res)


def t_draft_to_surface():
    """Multi-Surface Draft To Surface (Alias 2027 help; not compared in Alias): a line along X drafted along Z up to
    a tilted plate z = 20 + 0.2 x: the far edge lies on the plate; moving the plate up 10 mm rebuilds it (history)."""
    L = mk("dts_line", [(0, 8800, 0), (100, 8800, 0)], 1)
    pts = [(-20, 8750, 16), (-20, 8850, 16), (120, 8750, 44), (120, 8850, 44)]
    T = root.create_cage("SMOKE_dts_plate", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                             [tuple(c * k for c in q) for q in pts], None), [ctx.collection])
    root.rebuild_display(T)
    made = []

    def off(S, dz=0.0):
        du, dv = S[0], S[1]
        worst = 0.0
        for t in np.linspace(0, 1, 11):
            for vv in (S[3][dv], S[3][-dv - 1]):
                q = np.array(sc.surface_eval(S, [(S[2][du] + (S[2][-du - 1] - S[2][du]) * t, vv)])[0][0]) / k
                if q[2] > 1.0:                  # the far edge (the near one is on z = 0)
                    worst = max(worst, abs(q[2] - (20 + dz + 0.2 * q[0])))
        return round(worst, 5)
    try:
        pick([L, T])
        r, new = _new_surface(bpy.ops.surfcore.draft, pull="Z", to_surface=True)
        new = [o for o in new if o.name != T.name]
        made += new
        d1 = off(st.surface_world(new[0].name)) if len(new) == 1 else None
        d2 = None
        if len(new) == 1:
            se = sys.modules[M + ".surfedit"]
            S = se.sworld(T)
            se.replace_surface(T, (*S[:6], [(x, y, z + 10 * k) for x, y, z in S[6]], S[7]))
            d2 = off(st.surface_world(new[0].name), 10.0)
        check("Draft To Surface: the far edge on the tilted plate; history follows the plate",
              r == {'FINISHED'} and d1 is not None and d1 < 1e-3 and d2 is not None and d2 < 1e-3, (r, d1, d2))
    finally:
        for o in made + [L, T]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_accelerated_explicit():
    """Accelerated Surface Explicit Control (Alias 2027 help, Surface Tool Common Parameters; not compared in Alias):
    U Degree 3, U Spans 4 along a curve on a plate gives degree 3 with 4 uniform spans along."""
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 10900 * k, 0), (0, 11000 * k, 0), (100 * k, 10900 * k, 0),
                                                  (100 * k, 11000 * k, 0)], None)
    plate = root.create_cage("SMOKE_acx_plate", S, [ctx.collection])
    root.rebuild_display(plate)
    C = mk("acx_c", [(50, 10920, 0), (55, 10940, 0), (45, 10960, 0), (50, 10980, 0)])
    made = []
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([C, plate])
        r = bpy.ops.surfcore.accelerated_surface('EXEC_DEFAULT', explicit=True, u_degree=3, u_spans=4)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made += [o.name for o in bpy.data.objects if o.name not in seen]
        info = (r, len(new))
        ok = r == {'FINISHED'} and len(new) == 1
        if ok:
            W = se_mod().sworld(new[0])
            spans = len(set(W[2][W[0]:len(W[2]) - W[0]])) - 1
            info = (W[0], spans, [round(x, 4) for x in W[2]])
            ok = W[0] == 3 and spans == 4
        check("Accelerated Surface Explicit Control: U degree 3, 4 spans along", ok, info)
    finally:
        for n in made + [plate.name, C.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_accelerated_surface_alias():
    """Accelerated Surface as Alias 2027.1 (alias_check/ACCELERATED_2027.md): from the edge of a flat bicubic plate
    (picked as a curve), the CVs across for G2 / G3 / G1 and Form Factor 5 / 2 / 1, Normal Distance 5 / 10, exact;
    the side into the plate; from the edge of a curved plate (defaults) all 16 CVs within 0.01 mm of Alias'."""
    def plate(name, x0, z):
        P = [(x0 + 40 * i, -460 + 80 / 3 * j, z(i, j)) for i in range(4) for j in range(4)]
        kv = [0.0] * 4 + [1.0] * 4
        S = (3, 3, kv, kv, 4, 4, [tuple(c * k for c in q) for q in P], None)
        ob = root.create_cage("SMOKE_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    made = []

    def run(ob, C, **kw):
        seen = {o.name for o in bpy.data.objects}
        pick([C, ob])
        r = bpy.ops.surfcore.accelerated_surface('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        made.extend(o.name for o in bpy.data.objects if o.name not in seen)
        if r != {'FINISHED'} or len(new) != 1:
            return None
        W = se_mod().sworld(new[0])
        return W[0], W[1], np.array(W[6]).reshape(W[4], W[5], 3) / k
    flat = plate("acc_flat", 1250, lambda i, j: 0.0)
    fc = mk("acc_fc", [(1250, -460 + 80 / 3 * j, 0) for j in range(4)])
    bent = plate("acc_bent", 1100, lambda i, j: 2.0 * (i in (1, 2)) + 1.0 * (j in (1, 2)))
    bc = mk("acc_bc", [(1100, -460 + 80 / 3 * j, 1.0 * (j in (1, 2))) for j in range(4)])
    try:
        # Alias' rows across (x of the CVs on the plate, then the height of the last one), flat plate
        cases = [({}, [1270, 1256.18034, 1250], 5),
                 (dict(normal_distance=0.01, form=2.0), [1270, 1258.28427, 1250], 10),
                 (dict(normal_distance=0.01, form=2.0, continuity="G3"), [1270, 1261.748021, 1255.198421, 1250], 10),
                 (dict(normal_distance=0.01, form=1.0, continuity="G3"), [1270, 1263.333333, 1256.666667, 1250], 10),
                 (dict(normal_distance=0.01, form=2.0, continuity="G1"), [1270, 1250], 10)]
        for kw, xs, hz in cases:
            kw = {key: (v * k * 1000 if key == "normal_distance" else v) for key, v in kw.items()}
            res = run(flat, fc, **kw)
            ok, info = res is not None, res
            if ok:
                du, dv, H = res
                want = np.array([(x, 0.0) for x in xs] + [(1250, hz)])
                got = H[:, :, [0, 2]]
                err = float(np.abs(got - want[None]).max())
                info = (du, dv, H.shape, round(err, 7), np.round(H[0, :, [0, 2]].T, 6).tolist())
                ok = du == 3 and H.shape[0] == 4 and dv == len(xs) and err < 2e-5 and np.allclose(H[:, :, 1], H[:, :1, 1])
            check(f"Accelerated Surface as Alias (flat plate edge, {kw or 'defaults'}): CVs across", ok, info)
        # curved plate, defaults: Alias' 16 CVs (rows along the edge)
        A = np.array([
            [(1119.98268, -460.0, 0.83276), (1106.17192, -459.98267, 0.37285), (1100.00808, -459.96601, -0.0705),
             (1099.75049, -460.15583, 4.99144)],
            [(1119.98265, -433.33333, 1.83275), (1106.17171, -433.32761, 1.37197), (1100.00779, -433.32207, 0.92778),
             (1099.75025, -433.38545, 5.99454)],
            [(1119.98265, -406.66667, 1.83275), (1106.17171, -406.67239, 1.37197), (1100.00779, -406.67793, 0.92778),
             (1099.75025, -406.61455, 5.99454)],
            [(1119.98268, -380.0, 0.83276), (1106.17192, -380.01733, 0.37285), (1100.00808, -380.03399, -0.0705),
             (1099.75049, -379.84417, 4.99144)]])
        res = run(bent, bc)
        ok, info = res is not None, res
        if ok:
            du, dv, H = res
            err = float(np.linalg.norm(H - A, axis=2).max()) if H.shape == A.shape else None
            info = (du, dv, H.shape, err, np.round(H[0], 5).tolist())
            ok = du == 3 and dv == 3 and err is not None and err < 0.01
        check("Accelerated Surface as Alias (curved plate edge, defaults): 16 CVs within 0.01 mm", ok, info)
    finally:
        for n in made + [flat.name, fc.name, bent.name, bc.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_combine_gap():
    """Combine Surfaces Maximum Gap G0 (Alias 2027 help; not compared in Alias): two plates 2 mm apart do not
    combine with the construction tolerance (1 mm), and do with Use Construction Options off and Maximum Gap G0 3 mm."""
    def plate(name, x0, x1):
        pts = [(x0, 11100, 0), (x0, 11200, 0), (x1, 11100, 0), (x1, 11200, 0)]
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                     None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A, B = plate("SMOKE_cgp_a", 0, 100), plate("SMOKE_cgp_b", 102, 200)
    made, res = [], {}
    try:
        for key, kw in (("tol", {}), ("gap", {"use_construction": False, "max_gap": 3.0 * k})):
            seen = {o.name for o in bpy.data.objects}
            pick([A, B])
            r = bpy.ops.surfcore.combine_surfaces('EXEC_DEFAULT', spans_mode="EXPLICIT", u_spans=2, v_spans=1, **kw)
            new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
            made += [o.name for o in bpy.data.objects if o.name not in seen]
            res[key] = (r, len(new))
        ok = res["tol"][1] == 0 and res["gap"] == ({'FINISHED'}, 1)
        check("Combine Surfaces Maximum Gap G0: plates 2 mm apart combine only with the gap raised to 3 mm", ok, res)
    finally:
        for n in made + [A.name, B.name]:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_freeform_blend_crown():
    """Freeform Blend Crown (Alias 2027 help: Crown Options with G0 on both sides; not compared in Alias): a floor
    and a raised plate 60 mm apart, 40 mm up: G0 / G0 with Crown Absolute 5 mm is degree 2 across, its middle 5 mm
    off the straight ruling between the edges."""
    def plate(name, pts):
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts],
                                     None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    A = plate("SMOKE_ffc_a", [(0, 11300, 0), (0, 11400, 0), (100, 11300, 0), (100, 11400, 0)])
    B = plate("SMOKE_ffc_b", [(160, 11300, 40), (160, 11400, 40), (260, 11300, 40), (260, 11400, 40)])
    made = []
    try:
        pick([A, B])
        ctx.view_layer.objects.active = B
        r, new = _new_surface(bpy.ops.surfcore.blend_surface, continuity_a="G0", continuity_b="G0",
                              crown_mode="ABSOLUTE", crown_absolute=5 * k)
        made += new
        info = (r, len(new))
        ok = r == {'FINISHED'} and len(new) == 1
        if ok:
            S = st.surface_world(new[0].name)
            du, dv = S[0], S[1]
            q = np.array(sc.surface_eval(S, [(0.5 * (S[2][du] + S[2][-du - 1]), 0.5 * (S[3][dv] + S[3][-dv - 1]))])[0][0]) / k
            # the straight ruling from (100, 0) to (160, 40) in x, z: distance of the middle point to that line
            d = abs((q[0] - 100) * 40 - q[2] * 60) / math.hypot(60, 40)
            info = (min(du, dv), max(du, dv), round(d, 4))
            ok = max(du, dv) >= 2 and 2 in (du, dv) and abs(d - 5) < 1e-3
        check("Freeform Blend G0 / G0 Crown Absolute 5 mm: degree 2 across, its middle 5 mm off the ruling", ok, info)
    finally:
        for o in made + [A, B]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_rail_transform_blend():
    """Rail Transform Control and Gen. Blend Value (Alias 2027 help; not compared in Alias). Non-Prop Scale: a
    profile 20 mm high between rails 100 mm apart that narrow to 50 mm keeps its height (Scale: halved to 10 mm).
    Gen. Blend Value: profiles 20 mm and 0 mm high at both ends of parallel rails: the middle is 10 mm high at 0.5
    and 16 mm at 0.8 (the first curve's shape holds longer)."""
    Y = 11500
    made = []

    def top(S, x):
        du, dv = S[0], S[1]
        us = np.linspace(S[2][du], S[2][-du - 1], 41)
        vs = np.linspace(S[3][dv], S[3][-dv - 1], 41)
        P = np.array(sc.surface_eval(S, [(u, v) for u in us for v in vs])[0]) / k
        near = P[np.abs(P[:, 0] - x) < 1.3]
        return round(float(near[:, 2].max()), 3) if len(near) else None

    def run(objs, **kw):
        pick(objs)
        r, new = _new_surface(bpy.ops.surfcore.rail, **kw)
        made.extend(new)
        return st.surface_world(new[0].name) if r == {'FINISHED'} and len(new) == 1 else None
    try:
        g = mk("rtb_g", [(0, Y, 0), (0, Y + 50, 40), (0, Y + 100, 0)], 2)
        ra = mk("rtb_ra", [(0, Y, 0), (100, Y, 0)], 1)
        rb = mk("rtb_rb", [(0, Y + 100, 0), (100, Y + 50, 0)], 1)
        made += [g, ra, rb]
        S1 = run([g, ra, rb])
        S2 = run([g, ra, rb], transform_control="NONPROP")
        h = (top(S1, 100) if S1 else None, top(S2, 100) if S2 else None)
        check("Rail Transform Control: Scale halves the 20 mm profile where the rails narrow to half, Non-Prop "
              "Scale keeps it", h[0] is not None and h[1] is not None and abs(h[0] - 10) < 0.05 and abs(h[1] - 20) < 0.05, h)
        g2 = mk("rtb_g2", [(100, Y, 0), (100, Y + 50, 0), (100, Y + 100, 0)], 2)
        rc = mk("rtb_rc", [(x, Y + 100, 0) for x in np.linspace(0, 100, 8)], 3)
        rd = mk("rtb_rd", [(x, Y, 0) for x in np.linspace(0, 100, 8)], 3)
        made += [g2, rc, rd]
        S3 = run([g, g2, rd, rc], profiles=2)
        S4 = run([g, g2, rd, rc], profiles=2, gen_blend=0.8)
        m = (top(S3, 50) if S3 else None, top(S4, 50) if S4 else None)
        check("Rail Gen. Blend Value: the middle 10 mm high at 0.5, 16 mm at 0.8",
              m[0] is not None and m[1] is not None and abs(m[0] - 10) < 0.3 and abs(m[1] - 16) < 0.3, m)
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_rail_rotate_xform():
    """Rail Rotate Xform (Alias 2027 help; not compared in Alias): a 20 mm line across a straight rail, Rotate Xform
    90: it leaves along +Y and ends turned to the Z axis, 45 degrees halfway."""
    Y = 11900
    made = []
    try:
        g = mk("rrx_g", [(0, Y, 0), (0, Y + 20, 0)], 1)
        r = mk("rrx_r", [(0, Y, 0), (30, Y, 0), (60, Y, 0), (100, Y, 0)])
        made += [g, r]
        pick([g, r])
        res, new = _new_surface(bpy.ops.surfcore.rail, rotate_xform=90.0)
        made += new
        info = (res, len(new))
        ok = res == {'FINISHED'} and len(new) == 1
        if ok:
            S = st.surface_world(new[0].name)
            du, dv = S[0], S[1]
            ang = []
            for f in (0.0, 0.5, 1.0):
                v = S[3][dv] + f * (S[3][-dv - 1] - S[3][dv])
                a, b = (np.array(q) for q in sc.surface_eval(S, [(S[2][du], v), (S[2][-du - 1], v)])[0])
                d = (b - a) / np.linalg.norm(b - a)
                ang.append(round(math.degrees(math.atan2(abs(d[2]), d[1])), 3))
            info = ang
            ok = abs(ang[0]) < 0.05 and abs(ang[1] - 45) < 0.2 and abs(ang[2] - 90) < 0.2
        check("Rail Rotate Xform 90: the generation line turns from Y to Z along the rail (45 halfway)", ok, info)
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_rail_sweep_parallel():
    """Rail Sweep Mode Parallel (Alias 2027 help; not compared in Alias): a tilted line swept along a quarter
    turn: Natural turns it with the rail, Parallel keeps its direction to the end (exact translation of the curve),
    End Scale 0.5 halves it there."""
    Y = 12100
    made = []

    def end_dir(S):
        du, dv = S[0], S[1]
        v = S[3][-dv - 1]
        a, b = (np.array(q) for q in sc.surface_eval(S, [(S[2][du], v), (S[2][-du - 1], v)])[0])
        return (b - a) / k
    try:
        g = mk("rsp_g", [(0, Y, 0), (0, Y + 20, 10)], 1)
        r = mk("rsp_r", [(0, Y, 0), (40, Y, 0), (80, Y - 40, 0), (80, Y - 80, 0)])
        made += [g, r]
        out = {}
        for key, kw in (("nat", {}), ("par", {"sweep_mode": "PARALLEL"}),
                        ("half", {"sweep_mode": "PARALLEL", "end_scale": 0.5})):
            pick([g, r])
            res, new = _new_surface(bpy.ops.surfcore.rail, **kw)
            made += new
            out[key] = end_dir(st.surface_world(new[0].name)) if res == {'FINISHED'} and len(new) == 1 else None
        ok = all(v is not None for v in out.values())
        info = {k_: None if v is None else [round(float(x), 4) for x in v] for k_, v in out.items()}
        if ok:
            ok = (np.linalg.norm(out["par"] - (0, 20, 10)) < 1e-6 and np.linalg.norm(out["half"] - (0, 10, 5)) < 1e-6
                  and np.linalg.norm(out["nat"] - (0, 20, 10)) > 5)
        check("Rail Sweep Mode Parallel: the line keeps its direction (Natural turns it), End Scale 0.5 halves it",
              ok, info)
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)


def t_accelerated_surface():
    """Accelerated Surface (as Alias 2027.1, v0.306.0): from a line on a flat plate, G2 (default): degree 3 across,
    the first three CV rows on the plate (leaving it Length 20 mm from the curve), the last row Normal Distance
    (5 mm) above the curve; G1: degree 2; history follows the curve."""
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(0, 7700 * k, 0), (0, 7800 * k, 0), (100 * k, 7700 * k, 0),
                                                  (100 * k, 7800 * k, 0)], None)
    plate = root.create_cage("SMOKE_acc_plate", S, [ctx.collection])
    root.rebuild_display(plate)
    C = mk("acc_c", [(50, 7720, 0), (50, 7740, 0), (50, 7760, 0), (50, 7780, 0)])
    made = []
    try:
        res = {}
        for cont in ("G2", "G1"):
            seen = {o.name for o in bpy.data.objects}
            pick([C, plate])
            r = bpy.ops.surfcore.accelerated_surface('EXEC_DEFAULT', continuity=cont)
            new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
            made.extend(o for o in bpy.data.objects if o.name not in seen)
            if r == {'FINISHED'} and len(new) == 1:
                W = se_mod().sworld(new[0])
                H = np.array(W[6]).reshape(W[4], W[5], 3) / k
                res[cont] = (W[1], H, new[0])
        ok = "G2" in res and "G1" in res
        if ok:
            dv2, H2, ob2 = res["G2"]
            dv1, H1, _o = res["G1"]
            far = H2[:, -1]
            ok = (dv2 == 3 and dv1 == 2 and np.abs(H2[:, :3, 2]).max() < 1e-6 and np.abs(H1[:, :2, 2]).max() < 1e-6
                  and np.allclose(far[:, 0], 50, atol=1e-4) and np.allclose(np.abs(far[:, 2]), 5, atol=1e-4)
                  and np.allclose(np.abs(H2[:, 0, 0] - 50), 20, atol=1e-6))
        check("Accelerated Surface: G2 degree 3 across with three rows on the plate from 20 mm across, the last "
              "row 5 mm above the curve; G1 degree 2", ok, {c: (v[0], np.round(v[1][[0, -1]][:, [0, -1]], 4).tolist()) for c, v in res.items()})
        # Offset Curve on Surface: a curve on the plate 5 mm from the curve
        seen = {o.name for o in bpy.data.objects}
        pick([C, plate])
        r = bpy.ops.surfcore.accelerated_surface('EXEC_DEFAULT', offset_cos=True)
        cs = [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]
        made.extend(o for o in bpy.data.objects if o.name not in seen)
        xs = None
        if len(cs) == 1:
            W = ce.world(cs[0])
            P = np.array(W[2]) / k
            xs = (round(float(np.abs(P[:, 0] - 50).min()), 4), round(float(np.abs(P[:, 0] - 50).max()), 4),
                  round(float(np.abs(P[:, 2]).max()), 6))
        check("Accelerated Surface Offset Curve on Surface: on the plate, 20 mm from the curve", r == {'FINISHED'}
              and xs is not None and abs(xs[0] - 20) < 1e-3 and abs(xs[1] - 20) < 1e-3 and xs[2] < 1e-4, (r, xs))
        if "G2" in res:
            C.location.x += 5 * k
            ctx.view_layer.update()
            W = se_mod().sworld(res["G2"][2])
            H = np.array(W[6]).reshape(W[4], W[5], 3) / k
            check("Accelerated Surface history: the curve moved 5 mm, the surface ends above it again",
                  np.allclose(H[:, -1, 0], 55, atol=1e-6), float(H[0, -1, 0]))
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o)
        for o in (C, plate):
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)


def t_planarize_hull_user():
    """Planarize Hull Plane User Defined (Alias 2027 help: the construction plane made before the tool): All U puts each
    row onto a plane parallel to the construction plane through the middle of its end CVs; without a construction
    plane the tool refuses."""
    old = ctx.scene.get("sc_cplane")
    rows = []
    for i in range(4):
        x0 = 10 * i
        rows += [((x0 + (1.0 if j in (1, 2) else 0.0) + (0.5 * i if j == 3 else 0.0)) * k, 20 * j * k,
                  (3.0 if j in (1, 2) else 0.0) * k) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, rows, None)
    ob = root.create_cage("SMOKE_phu", S, [ctx.collection])
    root.rebuild_display(ob)
    try:
        if "sc_cplane" in ctx.scene:
            del ctx.scene["sc_cplane"]
        pick([ob])
        r0 = bpy.ops.surfcore.planarize_hull('EXEC_DEFAULT', kind="ALL_U", plane="USER", project="CLOSEST")
        # construction plane: normal X (its z axis), through x = 3
        Mx = [[0, 0, 1, 3 * k], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1]]
        ctx.scene["sc_cplane"] = [float(v) for row in Mx for v in row]
        pick([ob])
        r = bpy.ops.surfcore.planarize_hull('EXEC_DEFAULT', kind="ALL_U", plane="USER", project="CLOSEST",
                                            include_edges=True)
        H = np.array(se_mod().sworld(ob)[6]).reshape(4, 4, 3) / k
        want = [(H0 := np.array(rows).reshape(4, 4, 3)[i] / k)[[0, -1], 0].mean() for i in range(4)]
        spread = max(float(np.ptp(H[i, :, 0])) for i in range(4))
        mid = max(abs(float(H[i, 0, 0]) - want[i]) for i in range(4))
        yz = np.allclose(H[:, :, 1:], (np.array(rows).reshape(4, 4, 3) / k)[:, :, 1:], atol=1e-9)
        check("Planarize Hull Plane User Defined: refused without a construction plane; All U rows each on a plane "
              "parallel to it (x constant) through the middle of their end CVs, closest point",
              r0 == {'CANCELLED'} and r == {'FINISHED'} and spread < 1e-9 and mid < 1e-9 and yz, (r0, r, spread, mid, yz))
    finally:
        if old is None:
            if "sc_cplane" in ctx.scene:
                del ctx.scene["sc_cplane"]
        else:
            ctx.scene["sc_cplane"] = old
        for ch in list(ob.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(ob)


def se_mod():
    return sys.modules[M + ".surfedit"]


def t_offset_history():
    """Curve & COS Offset keeps history (Alias default): the original moves, the offset follows on the same side."""
    A = mk("off_h", [(0, 6400, 0), (40, 6440, 0), (80, 6400, 0), (120, 6440, 0)])
    seen = {o.name for o in bpy.data.objects}
    pick([A])
    r = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=5 * k)
    O = next((o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o), None)
    before = np.array(ce.world(O)[2]) / k if O is not None else None
    A.location.x += 10 * k
    ctx.view_layer.update()
    st.update_builds_using(A.name)
    after = np.array(ce.world(O)[2]) / k if O is not None else None
    ok = (r == {'FINISHED'} and O is not None and json.loads(O.get("sc_build", "{}")).get("tool") == "OFFSET_CURVE"
          and np.allclose(after - before, [10, 0, 0], atol=1e-6))
    check("Curve & COS Offset history: the original moves 10 mm, the offset moves with it (same side)", ok,
          str(None if after is None else (after - before).round(6).tolist()[:2]))


def t_offset_trim():
    """Surface Offset, Create Trim (Alias default): the offset of a trimmed surface is trimmed the same way;
    Untrim on the original untrims the offset (history)."""
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
         [tuple(c * k for c in p) for p in [(0, 6600, 0), (0, 6700, 0), (100, 6600, 0), (100, 6700, 0)]], None)
    pl = root.create_cage("SMOKE_offtrim", S, [ctx.collection])
    loops = [[[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]]
    pl["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(pl)
    seen = {o.name for o in bpy.data.objects}
    pick([pl])
    r = bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=5 * k)
    O = next((o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)), None)
    got = json.loads(O["sc_trim"])["loops"] if O is not None and "sc_trim" in O else None
    vs = np.array([O.matrix_world @ v.co for v in root.display_child(O).data.vertices]) / k if O is not None else None
    ok = (r == {'FINISHED'} and got is not None and np.allclose(got, loops)
          and np.allclose([vs[:, 0].min(), vs[:, 0].max()], [20, 80], atol=1e-6) and np.allclose(np.abs(vs[:, 2]), 5))
    check("Surface Offset keeps the trim (Create Trim): x 20 .. 80 at 5 mm", ok,
          str(None if vs is None else [vs[:, 0].min(), vs[:, 0].max(), vs[:, 2].min()]))
    pick([pl])
    bpy.ops.surfcore.untrim('EXEC_DEFAULT')
    check("Untrim on the original untrims its offset (history)", O is not None and "sc_trim" not in O,
          str(O and O.get("sc_trim")))


def t_batch_trim_offset():
    """Curve & COS Trim by the construction plane; its pick wait takes a curve and a surface; Surface
    Offset Both Sides."""
    pr = sys.modules[M + ".prompts"]
    A = mk("cp_a", [(0, 6800, 0), (100 / 3, 6800, 0), (200 / 3, 6800, 0), (100, 6800, 0)])
    old = ctx.scene.get("sc_cplane")
    # construction plane x = 50 (its z axis is the normal)
    Mx = [[0, 0, 1, 50 * k], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1]]
    ctx.scene["sc_cplane"] = [float(v) for row in Mx for v in row]
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([A], where={A.name: (20 * k, 6800 * k, 0.0)})
        ok_wait = pr.satisfied("surfcore.curve_trim", ctx)[0]
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
        T = next((o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o), None)
        p = np.array(ce.world(T)[2]) / k if T is not None else None
        check("Curve & COS Trim by the construction plane (x = 50): x 0 .. 50 kept, one curve is enough",
              ok_wait and r == {'FINISHED'} and p is not None and np.allclose(p[[0, -1]], [(0, 6800, 0), (50, 6800, 0)], atol=1e-6),
              str(None if p is None else p[[0, -1]].tolist()))
    finally:
        if old is None:
            del ctx.scene["sc_cplane"]
        else:
            ctx.scene["sc_cplane"] = old
    S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
         [tuple(c * k for c in q) for q in [(0, 6900, 0), (0, 7000, 0), (100, 6900, 0), (100, 7000, 0)]], None)
    pl = root.create_cage("SMOKE_both", S, [ctx.collection])
    root.rebuild_display(pl)
    pick([A, pl])
    check("Curve & COS Trim waits for a curve and a cutting surface (not two curves)",
          pr.satisfied("surfcore.curve_trim", ctx)[0], pr.picked_counts(ctx))
    seen = {o.name for o in bpy.data.objects}
    pick([pl])
    r = bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=5 * k, both=True)
    zs = sorted(round(float(np.mean([p[2] for p in root.surface_tuple(o, True)[6]])) / k, 6)
                for o in bpy.data.objects if o.name not in seen and root.is_surface(o))
    check("Surface Offset Both Sides: two offsets, at -5 and +5 mm", r == {'FINISHED'} and zs == [-5.0, 5.0], zs)


def t_align_compatible():
    """Align makes the boundaries compatible itself (Alias): slave of degree 2 with 2 spans along the edge,
    master bicubic with 1 span; G2 reached, the slave raised to degree 3 along the edge."""
    mp, sp = [], []
    for i in range(4):
        for j in range(4):
            x, y = i * 20.0, 7200 + j * 15.0
            mp.append((x * k, y * k, (8 * (1 - ((x - 30) / 40) ** 2) + 0.004 * (y - 7200) ** 2) * k))
    for i in range(4):
        for j in range(6):
            x, y = i * 20.0, 7246 + j * 9.0
            sp.append((x * k, y * k, (3 - 0.01 * (y - 7246) ** 2 + 0.2 * i) * k))
    M_ = root.create_cage("SMOKE_al_master", (3, 3, [0] * 4 + [1] * 4, [0] * 4 + [1] * 4, 4, 4, mp, None), [ctx.collection])
    S_ = root.create_cage("SMOKE_al_slave", (2, 5, [0, 0, 0, 2.5, 5, 5, 5], [0] * 6 + [1] * 6, 4, 6, sp, None),
                          [ctx.collection])
    for o in (M_, S_):
        root.rebuild_display(o)
    pick([S_, M_])
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G2")
    d = root.surf_def(S_)
    rep = S_.get("sc_report", "")
    check("Align: boundaries of different degree / spans made compatible (slave degree 3 along the edge), G2",
          r == {'FINISHED'} and d["du"] == 3 and rep[:2] in ("G2", "G3"), (d["du"], d["nu"], rep))


def t_rail_three_generations():
    """Rail with three generation curves on two rails (v0.107.0): the surface runs through each arch
    (apex 10, 40, 10 at x 0, 150, 300) and between them follows the cubic blend (apex 28.75 at x 75)."""
    a1 = mk("r3_g1", [(300, 0, 0), (300, 50, 20), (300, 100, 0)], 2)
    a2 = mk("r3_g2", [(0, 0, 0), (0, 50, 20), (0, 100, 0)], 2)
    a3 = mk("r3_g3", [(150, 0, 0), (150, 50, 80), (150, 100, 0)], 2)
    ra = mk("r3_ra", [(0, 0, 0), (300, 0, 0)], 1)
    rb = mk("r3_rb", [(0, 100, 0), (300, 100, 0)], 1)
    pick([a1, a2, a3, ra, rb])
    r, new = _new_surface(bpy.ops.surfcore.rail, profiles=3)
    info = f"{r} {len(new)}"
    ok = r == {'FINISHED'} and len(new) == 1
    if ok:
        S = st.surface_world(new[0].name)
        (u0, u1), (v0, v1) = (S[2][0], S[2][-1]), (S[3][0], S[3][-1])
        P = np.array(sc.surface_eval(S, [(u0 + (u1 - u0) * i / 300, v0 + (v1 - v0) * j / 40)
                                         for i in range(301) for j in range(41)])[0]) / k

        def apex(x):
            i = int(np.argmin(np.abs(P[:, 0] - x) + np.abs(P[:, 1] - 50)))
            return float(P[i, 2])
        got = [round(apex(x), 2) for x in (0, 75, 150, 300)]
        ok = all(abs(g - w) < 0.3 for g, w in zip(got, (10, 28.75, 40, 10)))
        info = got
    check("Rail, 3 generation curves on 2 rails: through each arch (apex 10 / 40 / 10), cubic blend 28.75 at x 75",
          ok, info)


def t_rail_continuity():
    """Rail Surface continuity to a neighbouring surface (Alias' boundary continuity): rail 1 lies on the
    edge of a sloped surface; G0 leaves a kink, G1 makes the joint tangent. Also with the edge itself
    picked as rail (Pick > Edge)."""
    ed = sys.modules[M + ".edges"]
    pts = [tuple(c * k for c in q) for q in [(0, 8000, -50), (0, 8100, 0), (100, 8000, -50), (100, 8100, 0)]]
    N = root.create_cage("SMOKE_rl_nb", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
    root.rebuild_display(N)
    gen = mk("rl_gen", [(0, 8100, 0), (0, 8100 + 50 / 3, 0), (0, 8100 + 100 / 3, 0), (0, 8150, 0)])
    r1 = mk("rl_r1", [(0, 8100, 0), (100 / 3, 8100, 0), (200 / 3, 8100, 0), (100, 8100, 0)])
    r2 = mk("rl_r2", [(0, 8150, 0), (100 / 3, 8150, 0), (200 / 3, 8150, 0), (100, 8150, 0)])
    tols = (ctx.scene.surfcore_tol_position, 0.1, 0.01)

    def level_at_nb(R):
        Rt, Nt = root.surface_tuple(R, True), root.surface_tuple(N, True)
        best = None
        for e in ("U0", "U1", "V0", "V1"):
            lv, gap, ang, _c = sc.surface_continuity(Nt, "V1", Rt, e, 20, *tols)
            if gap < 1e-6 * (1 / k) * k and (best is None or ang < best[1]):
                best = (lv, ang)
        return best

    def run(level, edge_input=False):
        seen = {o.name for o in bpy.data.objects}
        if edge_input:
            pick([gen])
            ed.set_picked(ctx.scene, [(N.name, "V1")])
            r2.select_set(True)
            st.note_keys([r2.name])
            root.remember_selection(ctx.view_layer)
        else:
            pick([gen, r1, r2])
        r = bpy.ops.surfcore.rail('EXEC_DEFAULT', cont_rail1=level)
        ed.set_picked(ctx.scene, [])
        R = next((o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)), None)
        return r, R
    r, R = run("G0", edge_input=True)
    b0 = level_at_nb(R) if R else None
    r, R = run("G1")
    note = R.get("sc_report", "") if R else ""
    check("Rail continuity: G0 at a sloped surface's edge is a kink (26.6 deg); a plain curve as rail gets a note "
          "instead of G1", b0 is not None and b0[0] == "G0" and abs(b0[1] - 26.565) < 0.01 and "surface edge" in note,
          (b0, note))
    r, R = run("G1", edge_input=True)
    b2 = level_at_nb(R) if R else None
    check("Rail continuity with the surface edge picked as rail 1 (Pick > Edge): G1", r == {'FINISHED'}
          and b2 is not None and b2[0] in ("G1", "G2"), (r, b2))


def t_square_continuity():
    """Square's boundary continuity (Alias 2027 help: per boundary, G1 / G2 to the surface whose edge it is;
    not compared in Alias): four pieces of one bumpy surface around a hole, their edges picked (Pick > Edge).
    G0 leaves kinks, G1 and G2 meet all four within 0.1 deg (G2 also in curvature, a span inserted)."""
    ed = sys.modules[M + ".edges"]
    rng = np.random.default_rng(4)
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]
    pts = []
    for i in range(9):
        for j in range(9):
            x, y = -100 + 200 * i / 8, -100 + 200 * j / 8
            pts.append((x * k, (y + 9000) * k, (30 - 0.003 * (x * x + y * y) + 3 * rng.standard_normal()) * k))
    B = (3, 3, kn, kn, 9, 9, pts, None)
    a, rest = sc.surface_split(B, "u", 1 / 3)
    mid, c = sc.surface_split(rest, "u", 0.5)

    def cut_v(X):
        lo, r = sc.surface_split(X, "v", 1 / 3)
        m, hi = sc.surface_split(r, "v", 0.5)
        return lo, m, hi
    names = []
    for name, S in (("south", cut_v(mid)[0]), ("north", cut_v(mid)[2]), ("west", cut_v(a)[1]), ("east", cut_v(c)[1])):
        ob = root.create_cage("SMOKE_sqc_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        names.append(ob.name)
    edges = st._hole_edges([bpy.data.objects[n] for n in names])
    res = {}
    for lv in ("G0", "G1", "G2"):
        pick([])
        ed.set_picked(ctx.scene, list(zip(names, edges)))
        r, new = _new_surface(bpy.ops.surfcore.square, cont_b1=lv, cont_b2=lv, cont_b3=lv, cont_b4=lv)
        ed.set_picked(ctx.scene, [])
        if r != {'FINISHED'} or len(new) != 1:
            res[lv] = (r, len(new))
            continue
        F = st.surface_world(new[0].name)
        out = []
        for n, e in zip(names, edges):
            Sm = st.surface_world(n)
            out.append(sc.face_edge_continuity(F, st.edge_along(sc, F, ed.edge_curve(Sm, e)), Sm, 60))
        res[lv] = (max(o[1] for o in out), max(o[2] for o in out), max(o[0] for o in out), F[4], F[5],
                   json.loads(new[0]["sc_build"]).get("cont_b1"), new[0].get("sc_report", ""))
    ok = all(len(v) == 7 for v in res.values())
    if ok:
        g0, g1, g2 = res["G0"], res["G1"], res["G2"]
        ok = (g0[0] > 1.0 and max(g1[0], g2[0]) <= 0.1 and g2[1] <= 0.005 and max(g0[2], g1[2], g2[2]) < 0.001 * k
              and g1[5] == "G1" and not g1[6] and not g2[6])
    check("Square continuity: four surface edges, G0 kinks (6 deg), G1 and G2 within 0.1 deg (G2 curvature 0.5%)",
          ok, {kk: tuple(round(x, 4) if isinstance(x, float) else x for x in v) for kk, v in res.items()})
    # a plain curve as boundary: G1 gives a note (no surface to be tangent to)
    crv = [mk(f"sqc_c{i}", q) for i, q in enumerate([
        [(0, 9300, 0), (33, 9300, 0), (66, 9300, 0), (100, 9300, 0)],
        [(100, 9300, 0), (100, 9333, 0), (100, 9366, 0), (100, 9400, 0)],
        [(0, 9400, 0), (33, 9400, 0), (66, 9400, 0), (100, 9400, 0)],
        [(0, 9300, 0), (0, 9333, 0), (0, 9366, 0), (0, 9400, 0)]])]
    pick(crv)
    r, new = _new_surface(bpy.ops.surfcore.square, cont_b1="G1")
    note = new[0].get("sc_report", "") if new else ""
    check("Square continuity: G1 on a plain curve boundary builds the surface with a note", r == {'FINISHED'}
          and len(new) == 1 and "surface edge" in note, (r, note))


def t_square_blend():
    """Square Blend Type / Boundary Blend / Influence (Alias 2027 help; prefs mo_square_*: blend points 0.5,
    influence 1.0; not compared in Alias). Boundary 1 bumped (middle 15 mm high), boundary 2 bumped 7.5 mm,
    3 and 4 flat (one span, 4 x 4 CVs): the Coons middle is 11.25 mm; 2-4 Influence 0 takes the inner CVs
    from the loft between 1 and 3 only (middle 8.4375: the boundary CVs are kept and count 7/16), 1-3
    Influence 0 from the loft between 2 and 4 (5.625); the 1-3 Boundary Blend moves the point of equal influence (0.3:
    boundary 1 fades sooner). Cubic = Linear with free boundaries. On the four-piece hole with G1 all round,
    Cubic follows the neighbours' tangents into the interior: closer to the piece that was cut out."""
    y = 9600
    b1 = mk("sqb_b1", [(0, y, 0), (33, y, 20), (66, y, 20), (100, y, 0)])
    b2 = mk("sqb_b2", [(100, y, 0), (100, y + 33, 10), (100, y + 66, 10), (100, y + 100, 0)])
    b3 = mk("sqb_b3", [(0, y + 100, 0), (33, y + 100, 0), (66, y + 100, 0), (100, y + 100, 0)])
    b4 = mk("sqb_b4", [(0, y, 0), (0, y + 33, 0), (0, y + 66, 0), (0, y + 100, 0)])

    def build(**kw):
        pick([b1, b2, b3, b4])
        r, new = _new_surface(bpy.ops.surfcore.square, **kw)
        if r != {'FINISHED'} or len(new) != 1:
            return None
        F = st.surface_world(new[0].name)
        ku, kv = F[2], F[3]
        u, v = 0.5 * (ku[F[0]] + ku[-F[0] - 1]), 0.5 * (kv[F[1]] + kv[-F[1] - 1])
        return F, sc.surface_eval(F, [(u, v)])[0][0][2] / k, json.loads(new[0]["sc_build"])
    res = {}
    for name, kw in (("cubic", {}), ("linear", {"blend_type": "LINEAR"}), ("i24_0", {"influence_24": 0.0}),
                     ("i13_0", {"influence_13": 0.0}), ("b13_03", {"blend_13": 0.3}),
                     ("b13_07", {"blend_13": 0.7})):
        res[name] = build(**kw)
    ok = all(res.values())
    info = {n: round(v[1], 4) for n, v in res.items() if v}
    if ok:
        same = max(float(np.linalg.norm(np.subtract(a, b))) for a, b in zip(res["cubic"][0][6], res["linear"][0][6]))
        info["cubic-linear CVs"] = round(same / k, 9)
        ok = (same < 1e-9 * k and abs(res["cubic"][1] - 11.25) < 0.01 and abs(res["i24_0"][1] - 8.4375) < 0.01
              and abs(res["i13_0"][1] - 5.625) < 0.01 and res["b13_03"][1] < res["cubic"][1] - 1.0
              and res["b13_07"][1] > res["cubic"][1] + 1.0 and res["cubic"][2].get("blend_type") == "CUBIC"
              and res["b13_03"][2].get("blend_13") == 0.3)
    check("Square Blend: Coons middle 11.25 mm, Influence 2-4 / 1-3 at 0 give 8.44 / 5.63, Boundary Blend 0.3 / "
          "0.7 lower / raise it, Cubic = Linear with free boundaries", ok, info)
    # four pieces of one bumpy surface, the middle cut out: G1 all round, Linear and Cubic
    ed = sys.modules[M + ".edges"]
    rng = np.random.default_rng(4)
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]
    pts = []
    for i in range(9):
        for j in range(9):
            x, yy = -100 + 200 * i / 8, -100 + 200 * j / 8
            pts.append((x * k, (yy + 12000) * k, (30 - 0.003 * (x * x + yy * yy) + 3 * rng.standard_normal()) * k))
    B = (3, 3, kn, kn, 9, 9, pts, None)
    a, rest = sc.surface_split(B, "u", 1 / 3)
    mid, c = sc.surface_split(rest, "u", 0.5)

    def cut_v(X):
        lo, r = sc.surface_split(X, "v", 1 / 3)
        m, hi = sc.surface_split(r, "v", 0.5)
        return lo, m, hi
    names = []
    for name, S in (("south", cut_v(mid)[0]), ("north", cut_v(mid)[2]), ("west", cut_v(a)[1]), ("east", cut_v(c)[1])):
        ob = root.create_cage("SMOKE_sqb_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        names.append(ob.name)
    hole = cut_v(mid)[1]
    edges = st._hole_edges([bpy.data.objects[n] for n in names])
    res = {}
    for bt in ("LINEAR", "CUBIC"):
        pick([])
        ed.set_picked(ctx.scene, list(zip(names, edges)))
        r, new = _new_surface(bpy.ops.surfcore.square, blend_type=bt, cont_b1="G1", cont_b2="G1", cont_b3="G1",
                              cont_b4="G1")
        ed.set_picked(ctx.scene, [])
        if r != {'FINISHED'} or len(new) != 1:
            res[bt] = (r, len(new))
            continue
        F = st.surface_world(new[0].name)
        ang = max(sc.face_edge_continuity(F, st.edge_along(sc, F, ed.edge_curve(st.surface_world(n), e)),
                                          st.surface_world(n), 40)[1] for n, e in zip(names, edges))
        ku, kv = F[2], F[3]
        uvs = [(ku[F[0]] + (ku[-F[0] - 1] - ku[F[0]]) * i / 10, kv[F[1]] + (kv[-F[1] - 1] - kv[F[1]]) * j / 10)
               for i in range(11) for j in range(11)]
        P = sc.surface_eval(F, uvs)[0]
        dev = max(sc.surface_closest(hole, tuple(p))[2] for p in P) / k
        res[bt] = (round(ang, 4), round(dev, 4), F[4], F[5], new[0].get("sc_report", ""))
    ok = all(len(v) == 5 for v in res.values())
    if ok:
        ok = max(res["LINEAR"][0], res["CUBIC"][0]) <= 0.1 and res["CUBIC"][1] < res["LINEAR"][1]
    check("Square Blend Cubic: G1 all round as Linear, closer to the cut-out piece (deviation in mm)", ok, res)


def t_square_explicit():
    """Square Explicit Control (Alias 2027 help; prefs mo_square_explicit_control off, srfDegreeU / V 3,
    explicitSpansU / V 1; not compared in Alias): two-span boundaries give 5 x 5 CVs; Explicit 3 / 3 / 1 / 1
    gives 4 x 4 with a note on how far the boundaries are missed, 2 x 2 spans meets them; with G1 to the
    four-piece hole (two-span neighbours) no spans are added (Continuity Options are off): 1 x 1 misses G1 by
    5.2 deg, 3 x 3 by 0.86 deg, each with a note."""
    y = 9800
    bs = [mk("sqe_b1", [(0, y, 0), (25, y, 15), (50, y, -10), (75, y, 15), (100, y, 0)]),
          mk("sqe_b2", [(100, y, 0), (100, y + 25, 5), (100, y + 50, 12), (100, y + 75, 5), (100, y + 100, 0)]),
          mk("sqe_b3", [(0, y + 100, 0), (25, y + 100, 0), (50, y + 100, 8), (75, y + 100, 0), (100, y + 100, 0)]),
          mk("sqe_b4", [(0, y, 0), (0, y + 25, 0), (0, y + 50, -6), (0, y + 75, 0), (0, y + 100, 0)])]
    res = {}
    for name, kw in (("auto", {}), ("ex11", {"explicit_control": True}),
                     ("ex22", {"explicit_control": True, "spans_u": 2, "spans_v": 2}),
                     ("ex5", {"explicit_control": True, "deg_u": 5, "spans_u": 1, "spans_v": 2})):
        pick(bs)
        r, new = _new_surface(bpy.ops.surfcore.square, **kw)
        if r != {'FINISHED'} or len(new) != 1:
            res[name] = (r, len(new))
            continue
        F = st.surface_world(new[0].name)
        res[name] = (F[0], F[1], F[4], F[5], new[0].get("sc_report", ""), json.loads(new[0]["sc_build"]).get("explicit"))
    ok = all(len(v) == 6 for v in res.values())
    if ok:
        a, e1, e2, e5 = res["auto"], res["ex11"], res["ex22"], res["ex5"]
        ok = (a[:4] == (3, 3, 5, 5) and e1[:4] == (3, 3, 4, 4) and "boundaries are met within" in e1[4]
              and e2[:4] == (3, 3, 5, 5) and not e2[4] and e5[:4] == (5, 3, 6, 5)
              and e1[5] == {"deg_u": 3, "deg_v": 3, "spans_u": 1, "spans_v": 1})
    check("Square Explicit Control: degree and spans as set (3 x 3, 1 x 1 misses the two-span boundaries, with a "
          "note; 2 x 2 meets them; U = along boundary 1)", ok, res)
    # G1 to the four pieces of one surface around a hole: no spans added with Explicit Control
    ed = sys.modules[M + ".edges"]
    rng = np.random.default_rng(4)
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]
    pts = []
    for i in range(9):
        for j in range(9):
            x, yy = -100 + 200 * i / 8, -100 + 200 * j / 8
            pts.append((x * k, (yy + 12500) * k, (30 - 0.003 * (x * x + yy * yy) + 3 * rng.standard_normal()) * k))
    B = (3, 3, kn, kn, 9, 9, pts, None)
    a, rest = sc.surface_split(B, "u", 1 / 3)
    mid, c = sc.surface_split(rest, "u", 0.5)

    def cut_v(X):
        lo, r = sc.surface_split(X, "v", 1 / 3)
        m, hi = sc.surface_split(r, "v", 0.5)
        return lo, m, hi
    names = []
    for name, S in (("south", cut_v(mid)[0]), ("north", cut_v(mid)[2]), ("west", cut_v(a)[1]), ("east", cut_v(c)[1])):
        ob = root.create_cage("SMOKE_sqe_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        names.append(ob.name)
    edges = st._hole_edges([bpy.data.objects[n] for n in names])
    res = {}
    for name, kw in (("ex11", {}), ("ex33", {"spans_u": 3, "spans_v": 3})):
        pick([])
        ed.set_picked(ctx.scene, list(zip(names, edges)))
        r, new = _new_surface(bpy.ops.surfcore.square, explicit_control=True, cont_b1="G1", cont_b2="G1",
                              cont_b3="G1", cont_b4="G1", **kw)
        ed.set_picked(ctx.scene, [])
        if r != {'FINISHED'} or len(new) != 1:
            res[name] = (r, len(new))
            continue
        F = st.surface_world(new[0].name)
        ang = max(sc.face_edge_continuity(F, st.edge_along(sc, F, ed.edge_curve(st.surface_world(n), e)),
                                          st.surface_world(n), 40)[1] for n, e in zip(names, edges))
        res[name] = (round(ang, 4), F[4], F[5], new[0].get("sc_report", ""))
    ok = all(len(v) == 4 for v in res.values())
    if ok:
        e1, e3 = res["ex11"], res["ex33"]
        ok = (e1[1:3] == (4, 4) and (e1[0] <= 0.1 or "with these spans" in e1[3]) and e3[1:3] == (6, 6)
              and e3[0] < 0.5 * e1[0])
    check("Square Explicit Control with G1 edges: the spans as set (none added), a note where G1 is not reached",
          ok, res)


def t_implied_tangent():
    """Implied Tangent (Alias 2027 help, Square / Rail continuity; not compared in Alias): a boundary on the
    symmetry plane y = 9500 mm; the surface leaves it at right angles to the plane, so its mirror image
    joins smoothly. G0 leaves it tilted."""
    y0 = 9500

    def tilt(F, crv):                           # largest angle (deg) between F's normals on that edge and the plane
        se = st.edge_along(sc, F, crv)
        ed = sys.modules[M + ".edges"]
        P = ed.edge_points(F, se, 21)
        uvs = [sc.surface_closest(F, tuple(q))[:2] for q in P]
        N = sc.surface_eval(F, [(float(u), float(v)) for u, v in uvs])[1]
        return max(math.degrees(math.asin(min(1.0, abs(n[1])))) for n in N)
    b1 = mk("it_b1", [(0, y0, 0), (33, y0, 20), (66, y0, 20), (100, y0, 0)])
    b2 = mk("it_b2", [(100, y0, 0), (100, y0 + 20, 0), (110, y0 + 40, -5), (100, y0 + 60, -10)])
    b3 = mk("it_b3", [(0, y0 + 60, -10), (33, y0 + 60, 30), (66, y0 + 60, 30), (100, y0 + 60, -10)])
    b4 = mk("it_b4", [(0, y0, 0), (0, y0 + 20, 0), (-10, y0 + 40, -5), (0, y0 + 60, -10)])
    c1 = st.curve_world(b1)
    res = {}
    for lv in ("G0", "IMPLIED"):
        pick([b1, b2, b3, b4])
        r, new = _new_surface(bpy.ops.surfcore.square, cont_b1=lv)
        res[lv] = (round(tilt(st.surface_world(new[0].name), c1), 4), new[0].get("sc_report", "")) if len(new) == 1 \
            else (r, len(new))
    check("Square Implied Tangent: the surface leaves the symmetry plane at right angles (G0 tilted)",
          isinstance(res["G0"][0], float) and res["G0"][0] > 3.0 and res["IMPLIED"][0] < 0.1 and not res["IMPLIED"][1],
          res)
    # Rail: one rail on the plane, the generation curve leaving it at 45 degrees
    rail = mk("it_rail", [(0, y0, 200), (33, y0, 220), (66, y0, 220), (100, y0, 200)])
    gen = mk("it_gen", [(0, y0, 200), (0, y0 + 15, 215), (0, y0 + 30, 225), (0, y0 + 45, 230)])
    cr = st.curve_world(rail)
    res = {}
    for lv in ("G0", "IMPLIED"):
        pick([gen, rail])
        r, new = _new_surface(bpy.ops.surfcore.rail, cont_rail1=lv)
        res[lv] = (round(tilt(st.surface_world(new[0].name), cr), 4), new[0].get("sc_report", "")) if len(new) == 1 \
            else (r, len(new))
    check("Rail Implied Tangent at rail 1: at right angles to the rail's plane (G0 tilted 40.7 deg)",
          isinstance(res["G0"][0], float) and res["G0"][0] > 30 and res["IMPLIED"][0] < 0.1
          and not res["IMPLIED"][1], res)
    # a straight boundary has no plane: a note
    pick([gen, mk("it_line", [(0, y0, 300), (33, y0, 300), (66, y0, 300), (100, y0, 300)])])
    r, new = _new_surface(bpy.ops.surfcore.rail, cont_rail1="IMPLIED")
    note = new[0].get("sc_report", "") if new else ""
    check("Implied Tangent on a straight boundary: built with a note", "straight" in note, (r, note))


def t_ball_corner_curvature():
    """Ball Corner Continuity Curvature (Alias 2027 help: Tangent / Curvature, default Tangent; not compared in
    Alias): the box corner with 10 mm fillets; Curvature keeps G1 and matches the curvature across all four
    edges (away from the corners; 3 spans across) far better than Tangent."""
    import importlib
    mb = importlib.import_module(M + ".multiblend")
    bcm = importlib.import_module(M + ".ballcorner")

    def plate(name, f):
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
        ob = root.create_cage("SMOKE_bcc_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plate("floor", lambda a, b: (80 + 120 * a, 80 + 120 * b, 0))
    wa = plate("wallA", lambda a, b: (200, 80 + 120 * b, 120 * a))
    wb = plate("wallB", lambda a, b: (80 + 120 * a, 200, 120 * b))
    F = []
    for a, b in ((floor, wa), (floor, wb), (wa, wb)):
        pick([a, b])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k, trim=True)
        F += new
    if len(F) != 3:
        check("Ball Corner Curvature: the three fillets", False, f"{len(F)} fillets")
        return
    surfs = [st.surface_world(o.name) for o in (F[1], F[0], F[2], floor)]
    res = {}
    for cont in ("TANGENT", "CURVATURE"):
        R = bcm.ball_corner(sc, surfs[:3], surfs[3], continuity=cont)
        ia, ib, i3 = R["order"]
        masters = [(surfs[i3], None), (surfs[ia], None), (surfs[3], None), (surfs[ib], None)]
        S = R["surface"]
        cv = mb.side_curvatures(sc, S, masters, ["U0", "V0", "U1", "V1"])
        res[cont] = (round(R["angle"], 4), [round(x, 4) for x in cv], R["spans"])
    pick([F[1], F[0], F[2], floor])
    r, new = _new_surface(bpy.ops.surfcore.ball_corner, continuity="CURVATURE")
    rep = new[0].get("sc_report", "") if new else ""
    t, c = res["TANGENT"], res["CURVATURE"]
    check("Ball Corner Continuity Curvature: G1 kept, curvature across the edges within 5% of the fillets' "
          "(Tangent: 100%+)", r == {'FINISHED'} and len(new) == 1 and c[0] <= 0.1 and max(c[1]) <= 0.05
          and max(t[1]) > 0.5
          and "curvature within" in rep, (res, rep))


def t_ball_corner_explicit():
    """Ball Corner Explicit Control (Alias 2027 help; prefs mo_ballcorner_explicit_control off, degree sides /
    pivot 3, spans 1; not compared in Alias): the box corner with 10 mm fillets; the degrees and spans as set
    (U along the sides, V from side to side), no spans added, the angle reached reported."""
    def plate(name, f):
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(4) for j in range(4)]
        S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
        ob = root.create_cage("SMOKE_bce_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plate("floor", lambda a, b: (80 + 120 * a, 80 + 120 * b, 0))
    wa = plate("wallA", lambda a, b: (200, 80 + 120 * b, 120 * a))
    wb = plate("wallB", lambda a, b: (80 + 120 * a, 200, 120 * b))
    F = []
    for a, b in ((floor, wa), (floor, wb), (wa, wb)):
        pick([a, b])
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k, trim=True)
        F += new
    if len(F) != 3:
        check("Ball Corner Explicit Control: the three fillets", False, f"{len(F)} fillets")
        return
    names = [o.name for o in (F[1], F[0], F[2], floor)]
    res = {}
    for name, kw in (("auto", {}), ("ex", {"explicit_control": True}),
                     ("ex5", {"explicit_control": True, "deg_sides": 5, "deg_pivot": 5, "spans_sides": 3})):
        before = {o.name for o in bpy.data.objects}
        pick([bpy.data.objects[n] for n in names])
        r = bpy.ops.surfcore.ball_corner(trim=False, **kw)
        new = [o for o in bpy.data.objects if o.name not in before and "sc_surface" in o]
        if r != {'FINISHED'} or len(new) != 1:
            res[name] = (r, len(new))
            continue
        S = st.surface_world(new[0].name)
        res[name] = (S[0], S[1], S[4], S[5], new[0].get("sc_report", ""), json.loads(new[0]["sc_build"]).get("explicit"))
        for ch in list(new[0].children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(new[0])
    ok = all(len(v) == 6 for v in res.values())
    if ok:
        a, e, e5 = res["auto"], res["ex"], res["ex5"]
        ok = (a[:2] == (5, 5) and e[:4] == (3, 3, 4, 4) and "Explicit Control" in e[4] and e[5] == [3, 3, 1, 1]
              and e5[:4] == (5, 5, 8, 6) and "tangent within" in e5[4])
    check("Ball Corner Explicit Control: degree 3 x 3, 1 x 1 spans (4 x 4 CVs); 5 x 5 with 3 spans along the "
          "sides (8 x 6); the angle reached in the report", ok, res)


def t_fillet_min_radius():
    """Surface Fillet Use Minimum Radius (Alias help: Arc (Chord); the Form Factor is raised so that the section
    never drops below Minimum Radius, at most 2; not compared in Alias): G2 Curvature, Chord 10 mm on a 90 degree
    corner, Form Factor 0.5 gives 2.78 mm; Minimum 3.14 mm raises it, 2 mm keeps it, 8 mm is out of reach."""
    def plane(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def minrad(o):
        F = st.surface_world(o.name)
        ku, kv = F[2], F[3]
        uvs = [(u, v) for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 5) for v in np.linspace(kv[F[1]], kv[-F[1] - 1], 101)]
        return 1.0 / max(abs(x) for x in sc.surface_curvature(F, uvs, "V")) / k
    res = {}
    for name, mr in (("off", None), ("raise", 3.14), ("keep", 2.0), ("far", 8.0)):
        floor = plane("SMOKE_mrfloor_" + name, [(500, 400, 0), (500, 700, 0), (800, 400, 0), (800, 700, 0)])
        wall = plane("SMOKE_mrwall_" + name, [(700, 400, 100), (700, 700, 100), (700, 400, -50), (700, 700, -50)])
        pick([floor, wall])
        kw = dict(construction="ARC_CHORD", chord_distance=10 * k, section="G2_CURVATURE", form=0.5, trim=False)
        if mr:
            kw.update(use_min_radius=True, min_radius=mr * k)
        r, new = _new_surface(bpy.ops.surfcore.surface_fillet, **kw)
        res[name] = (round(minrad(new[0]), 3), new[0].get("sc_report", "")) if r == {'FINISHED'} and len(new) == 1 \
            else (r, len(new))
    ok = all(isinstance(v[0], float) for v in res.values())
    if ok:
        ok = (abs(res["off"][0] - 2.783) < 0.01 and 3.14 <= res["raise"][0] < 3.3 and "Required Form Factor" in res["raise"][1]
              and res["keep"][0] == res["off"][0] and not res["keep"][1]
              and "not reached" in res["far"][1] and 5.9 < res["far"][0] < 6.1)
    check("Surface Fillet Use Minimum Radius: Form Factor raised to keep 3.14 mm, unchanged at 2 mm, 8 mm out of reach "
          "(note, 5.98 mm at Form Factor 2)", ok, res)


def t_trim_alias():
    """Trim Surface as Alias (v0.108.0, alias_check/TRIM_2027.md): regions bounded by all trim curves together;
    3D Trimming projects free curves (here along Z); Keep / Discard / Divide on the selected regions; Revert."""
    tt = sys.modules[M + ".trimtool"]
    se = sys.modules[M + ".surfedit"]
    st = ctx.scene.surfcore_trim
    saved = (st.three_d, st.method, st.vector, st.trim_type)

    def plate(name, x0, y0=7000):
        pts = [(x0 + 200 * i / 3, y, 0) for i in range(4) for y in (y0, y0 + 100)]
        S = (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage("SMOKE_ta_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def circle(name, cx, cy, r, z):
        w = 0.5 ** 0.5
        P = [(cx + r, cy), (cx + r, cy + r), (cx, cy + r), (cx - r, cy + r), (cx - r, cy), (cx - r, cy - r),
             (cx, cy - r), (cx + r, cy - r), (cx + r, cy)]
        crv = (2, [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1], [(x * k, y * k, z * k) for x, y in P],
               [1, w, 1, w, 1, w, 1, w, 1])
        return ce.new_curve(ctx, "SMOKE_ta_" + name, crv)

    def area(ob):                                 # trimmed area in mm^2 from the trim loops (plates: x = 200 u, y = 100 v)
        trg = sys.modules[M + ".trimregions"]
        return sum(trg.signed_area(lp) for lp in json.loads(ob["sc_trim"])["loops"]) * 20000

    def box(ob):
        vs = np.array([root.display_child(ob).matrix_world @ v.co for v in root.display_child(ob).data.vertices]) / k
        return tuple(np.round(vs.min(axis=0)[:2], 2)), tuple(np.round(vs.max(axis=0)[:2], 2))

    st.three_d, st.method, st.vector, st.trim_type = True, "PROJECT", "Z", "KEEP"
    a = plate("A", 0)
    line = mk("ta_line", [(80, 6980, 20), (80, 7120, 20)], 1)
    circ = circle("circ", 140, 7050, 25, 20)
    cw = ce.world(circ)
    rad = [float(np.hypot(*(np.array(sc.curve_eval(cw, t, 0)[0][:2]) / k - (140, 7050)))) for t in np.linspace(0, 1, 33)]
    check("A rational circle (IGES arcs) is stored as a non-rational curve within 1e-6 of its size: radius 25",
          max(abs(r_ - 25) for r_ in rad) < 1e-3 and cw[3] is None, (min(rad), max(rad)))
    S = tt.TrimSession()
    S.add_surface(ctx, a)
    S.add_curve(ctx, line)
    S.add_curve(ctx, circ)
    nreg = len(S.regions(ctx, a.name).faces())
    check("Trim (3D, Project Z): plate, line and circle give 3 regions", nreg == 3, nreg)
    S.add_selector(a.name, (0.7, 0.5), "DISCARD")
    n, made = S.apply(ctx, "DISCARD")
    hole = 20000 - math.pi * 25 * 25
    loops = json.loads(a["sc_trim"])["loops"]
    check("Discard the circle: one surface with a hole, the line does not cut (as Alias)",
          n == 1 and len(loops) == 2 and abs(area(a) - hole) < 15 and st.trim_type == "DISCARD",
          (n, len(loops), round(area(a), 1)))
    S.revert(ctx)
    check("Revert: untrimmed again, the picks and the selector are back",
          "sc_trim" not in a and S.surfs == [a.name] and len(S.curves) == 2 and len(S.selectors) == 1,
          ("sc_trim" in a, S.surfs, len(S.curves), len(S.selectors)))
    S.add_selector(a.name, (0.2, 0.5), "DIVIDE")
    n, made = S.apply(ctx, "DIVIDE")
    news = [bpy.data.objects[nm] for nm in made]
    ok = n == 1 and len(news) == 2 and all(o.name.startswith(a.name + "#") and o.name.endswith("_trimdivide")
                                           for o in news)
    areas = sorted(round(area(o)) for o in news)
    check("Divide the left part and the circle: two new surfaces <name>#N_trimdivide (8000, 1963 mm^2); "
          "the rest stays", ok and areas == sorted([8000, round(math.pi * 625)])
          and abs(area(a) - (12000 - math.pi * 625)) < 15, (made, areas, round(area(a))))
    se.replace_surface(a, (*se.sworld(a)[:6], [(x, y, z + 5 * k) for x, y, z in se.sworld(a)[6]], se.sworld(a)[7]))
    st_mod = sys.modules[M + ".surftools"]
    st_mod.update_builds_using(a.name)
    zs = [round(float(np.array(se.sworld(o)[6])[:, 2].max()) / k, 3) for o in news]
    check("Trim Divide History (Alias default on): the original moves up 5 mm, the divided pieces follow, "
          "keeping their trims", zs == [5.0, 5.0] and all("sc_trim" in o for o in news), zs)
    for o in news:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    # Keep with a line only: the left part
    b = plate("B", 300)
    lb = mk("ta_lineb", [(380, 6980, 20), (380, 7120, 20)], 1)
    S = tt.TrimSession()
    S.add_surface(ctx, b)
    S.add_curve(ctx, lb)
    S.add_selector(b.name, (0.1, 0.5), "KEEP")
    n, _m = S.apply(ctx, "KEEP")
    check("Keep the left of a projected line: x 300 .. 380", n == 1 and box(b) == ((300.0, 7000.0), (380.0, 7100.0)),
          box(b))
    # Create History: the same with history; the line moves 20 mm, the trim follows
    b2 = plate("B2", 300, 7150)
    lb2 = mk("ta_lineb2", [(380, 7130, 20), (380, 7270, 20)], 1)
    st.create_history = True
    S = tt.TrimSession()
    S.add_surface(ctx, b2)
    S.add_curve(ctx, lb2)
    S.add_selector(b2.name, (0.1, 0.5), "KEEP")
    S.apply(ctx, "KEEP")
    st.create_history = False
    lb2.location.x += 20 * k
    ctx.view_layer.update()
    sys.modules[M + ".surftools"].update_builds_using(lb2.name)
    check("Create History (3D Trimming): the projected line moves 20 mm, the trim follows (x 300 .. 400)",
          box(b2) == ((300.0, 7150.0), (400.0, 7250.0)) and "sc_trim_history" in b2, box(b2))
    # Limit Projection: a closed part's far side is not reached (top plate 10 mm below the line, bottom 60 mm)
    top = plate("TOP", 1300)
    bot = plate("BOT", 1300)
    se_ = sys.modules[M + ".surfedit"]
    se_.replace_surface(top, (*se_.sworld(top)[:6], [(x, y, z + 50 * k) for x, y, z in se_.sworld(top)[6]],
                              se_.sworld(top)[7]))
    lt = mk("ta_linet", [(1380, 6980, 60), (1380, 7120, 60)], 1)
    st.limit_projection, st.positive_distance, st.negative_distance = True, 0.0, 20 * k
    S = tt.TrimSession()
    S.add_surface(ctx, top)
    S.add_surface(ctx, bot)
    S.add_curve(ctx, lt)
    on = sorted(S.curves[0]["per"]) if S.curves else []
    st.limit_projection, st.negative_distance = False, 0.0
    check("Limit Projection (negative 20 mm): the line lands on the top plate only, not on the far side",
          on == [top.name], on)
    # Intersect: a wall crossing plate C
    c = plate("C", 600)
    wall_pts = [(720, 6980 + 140 * i / 3, z) for i in range(4) for z in (-30, 40)]
    W = (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2, [tuple(v * k for v in q) for q in wall_pts], None)
    wall = root.create_cage("SMOKE_ta_wall", W, [ctx.collection])
    root.rebuild_display(wall)
    st.method = "INTERSECT"
    S = tt.TrimSession()
    S.add_surface(ctx, c)
    S.add_intersect(ctx, wall)
    S.add_selector(c.name, (0.2, 0.5), "KEEP")
    n, _m = S.apply(ctx, "KEEP")
    check("Intersect with a wall at x 720: keep x 600 .. 720; the wall is not trimmed",
          n == 1 and box(c) == ((600.0, 7000.0), (720.0, 7100.0)) and "sc_trim" not in wall, box(c))
    # 3D Trimming off: only surfaces with curves on surface; the COS becomes a trim edge
    st.three_d = False
    d = plate("D", 900)
    S = tt.TrimSession()
    refused = not S.add_surface(ctx, d)
    uv = [(0.5, t) for t in np.linspace(0, 1, 11)]
    cos = se._make_cos(ctx, "SMOKE_ta_cos", sc.surface_eval(root.surface_tuple(d, True), uv)[0], uv, d)
    took = S.add_surface(ctx, d) and len(S.curves) == 1
    S.add_selector(d.name, (0.8, 0.5), "KEEP")
    n, _m = S.apply(ctx, "KEEP")
    check("3D Trimming off: a surface without curves on surface is refused; with one, its curve trims "
          "(keep x 1000 .. 1100) and becomes a trim edge", refused and took and n == 1
          and box(d) == ((1000.0, 7000.0), (1100.0, 7100.0)) and cos.get("sc_cos_used") is True,
          (refused, took, box(d)))
    ch1 = mk("ta_ch1", [(0, 7500, 0), (50, 7500, 0)], 1)
    ch2 = mk("ta_ch2", [(50, 7500, 0), (100, 7500, 0)], 1)
    ch3 = mk("ta_ch3", [(100, 7500, 0), (100, 7550, 0)], 1)
    chain = [o.name for o in tt.chain_of(ctx, ch1)]
    check("Chain Select: the collinear neighbour joins the chain, the one at 90 degrees does not",
          chain == [ch2.name], chain)
    pick([d])
    bpy.ops.surfcore.untrim('EXEC_DEFAULT')
    check("Untrim (Last): the surface is whole again and its curve on surface is free again",
          "sc_trim" not in d and not cos.get("sc_cos_used"), ("sc_trim" in d, cos.get("sc_cos_used")))
    S = tt.TrimSession()
    S.add_surface(ctx, d)
    S.add_selector(d.name, (0.8, 0.5), "KEEP")
    S.apply(ctx, "KEEP")
    cos_name = cos.name
    pick([d])
    bpy.ops.surfcore.untrim('EXEC_DEFAULT', stages="ALL", delete_used=True)
    check("Untrim All with Delete Curves on Surface: Used in Trim: the trim edge's curve is deleted",
          "sc_trim" not in d and bpy.data.objects.get(cos_name) is None, bpy.data.objects.get(cos_name))
    # Retain Vector, then Picked with that construction vector
    st.three_d, st.vector = True, "Y"
    S = tt.TrimSession()
    vob = tt.retain_vector(ctx, S)
    st.vector, st.picked_vector_object = "PICKED", vob
    dvec = S._direction(ctx, {"dir": None})
    check("Retain Vector (along Y) makes a construction vector; Picked with it projects along Y",
          vob is not None and vob.get("sc_construction") == "VECTOR" and np.allclose(dvec, (0, 1, 0), atol=1e-9), dvec)
    st.picked_vector_object = None
    if vob is not None:
        bpy.data.objects.remove(vob)
    st.three_d, st.method, st.vector, st.trim_type = saved


def t_trim_convert_alias():
    """Trim Convert as Alias (v0.109.0): a trimmed surface converts at once with its own structure and the window
    shows it; Update refits with the window's values; Revert; with 3D Trimming the region is picked
    (Convert / Divide); a region that is not four-sided fails with Alias' message."""
    tt = sys.modules[M + ".trimtool"]
    st = ctx.scene.surfcore_trim
    keys = ("cv_three_d", "cv_method", "cv_vector", "cv_udeg", "cv_vdeg", "cv_uspans", "cv_vspans",
            "cv_show_surface_dev", "cv_keep_originals", "cv_type", "cv_switch_uv")
    saved = {kk: getattr(st, kk) for kk in keys}

    def plate(name, x0, y0=7300):
        pts = [(x0 + 200 * i / 3, y, 0) for i in range(4) for y in (y0, y0 + 100)]
        S = (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage("SMOKE_tc_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def struct(o):
        d = json.loads(o["sc_surface"])
        se = sys.modules[M + ".surfedit"]
        return d["du"], d["dv"], se._spans(d["ku"], d["du"]), se._spans(d["kv"], d["dv"])

    def box(o):
        P = np.array(root.surface_tuple(o, True)[6]) / k
        return tuple(np.round(P.min(0)[:2], 2)), tuple(np.round(P.max(0)[:2], 2))

    st.cv_three_d, st.cv_keep_originals, st.cv_switch_uv, st.cv_show_surface_dev = False, True, False, False
    st.cv_udeg, st.cv_vdeg, st.cv_uspans, st.cv_vspans = 3, 3, 5, 5          # Alias' defaults before the pick
    e = plate("E", 0)
    e["sc_trim"] = json.dumps({"loops": [[[0, 0], [0.6, 0], [0.6, 1], [0, 1]]]})
    root.rebuild_display(e)
    S = tt.TrimSession("CONVERT")
    S.add_surface(ctx, e)
    made = S.last_convert["made"] if S.last_convert else []
    new = bpy.data.objects.get(made[0]) if made else None
    check("Trim Convert, a trimmed plate (x 0..120 of 200): converted at once, its structure 3 x 1, 1 x 1 span "
          "(Alias); the window shows 3 / 1 / 1 / 1", new is not None and struct(new) == (3, 1, 1, 1)
          and box(new) == ((0.0, 7300.0), (120.0, 7400.0))
          and (st.cv_udeg, st.cv_vdeg, st.cv_uspans, st.cv_vspans) == (3, 1, 1, 1),
          (made, new and struct(new), (st.cv_udeg, st.cv_vdeg, st.cv_uspans, st.cv_vspans)))
    st.cv_vdeg, st.cv_uspans, st.cv_vspans = 3, 2, 2
    S.update_convert(ctx)
    new2 = bpy.data.objects.get(S.last_convert["made"][0])
    check("Update with 3 / 3 / 2 / 2: refitted to degree 3 x 3, 2 x 2 spans, same box", new2 is not None
          and struct(new2) == (3, 3, 2, 2) and box(new2) == ((0.0, 7300.0), (120.0, 7400.0)) and new is not new2,
          new2 and (struct(new2), box(new2)))
    nm2 = new2.name
    S.revert(ctx)
    check("Revert: the converted surface is gone", bpy.data.objects.get(nm2) is None, nm2)
    # 3D Trimming: two crossing lines projected along Z, four regions
    st.cv_three_d, st.cv_method, st.cv_vector = True, "PROJECT", "Z"
    f = plate("F", 300)
    l1 = mk("tc_l1", [(380, 7280, 20), (380, 7420, 20)], 1)
    l2 = mk("tc_l2", [(280, 7360, 20), (520, 7360, 20)], 1)
    S = tt.TrimSession("CONVERT")
    S.add_surface(ctx, f)
    S.add_curve(ctx, l1)
    S.add_curve(ctx, l2)
    S.add_selector(f.name, (0.1, 0.2), "CONVERT")
    ok = S.apply_convert(ctx, "CONVERT")
    m = [bpy.data.objects[n] for n in S.last_convert["made"]] if ok else []
    check("Trim Convert with 3D Trimming: lines at x 380 and y 7360, the lower left region becomes "
          "x 300..380, y 7300..7360", ok and len(m) == 1 and box(m[0]) == ((300.0, 7300.0), (380.0, 7360.0))
          and "sc_trim" not in f, m and box(m[0]))
    S.revert(ctx)
    S.add_selector(f.name, (0.1, 0.2), "DIVIDE")
    S.add_selector(f.name, (0.8, 0.8), "DIVIDE")
    ok = S.apply_convert(ctx, "DIVIDE")
    m = sorted((box(bpy.data.objects[n]) for n in S.last_convert["made"])) if ok else []
    check("Divide: two regions, two surfaces (300..380 x 7300..7360 and 380..500 x 7360..7400)",
          m == [((300.0, 7300.0), (380.0, 7360.0)), ((380.0, 7360.0), (500.0, 7400.0))], m)
    for n in (S.last_convert or {}).get("made", []):
        o = bpy.data.objects.get(n)
        if o is not None:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    # a region that is not four-sided (inside a circle): Alias' failure
    g = plate("G", 600)
    w = 0.5 ** 0.5
    P = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
    circ = ce.new_curve(ctx, "SMOKE_tc_circ", (2, [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1],
                                               [((700 + 25 * x) * k, (7350 + 25 * y) * k, 20 * k) for x, y in P],
                                               [1, w, 1, w, 1, w, 1, w, 1]))
    S = tt.TrimSession("CONVERT")
    S.add_surface(ctx, g)
    S.add_curve(ctx, circ)
    S.add_selector(g.name, (0.5, 0.5), "CONVERT")
    ok = S.apply_convert(ctx, "CONVERT")
    check("Trim Convert inside a circle: 'Trimmed region does not have 4 edges. Trim convert failed.'",
          not ok and S.message == tt.NOT_FOUR, (ok, S.message))
    # Show Surface Deviation: a deviation locator
    st.cv_three_d, st.cv_show_surface_dev = False, True
    seen = {o.name for o in bpy.data.objects}
    h = plate("H", 900)
    h["sc_trim"] = json.dumps({"loops": [[[0, 0], [0.6, 0], [0.6, 1], [0, 1]]]})
    root.rebuild_display(h)
    S = tt.TrimSession("CONVERT")
    S.add_surface(ctx, h)
    locs = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
    check("Show Surface Deviation: a deviation locator (0 on an isoparm region)", len(locs) == 1
          and json.loads(locs[0]["sc_locator"])["value"]["max"] < 1e-6, [o.name for o in locs])
    for o in locs:
        bpy.data.objects.remove(o)
    for kk, v in saved.items():
        setattr(st, kk, v)


def t_trim_types():
    """Trim: keep, divide (Alias trim types), several surfaces in one run; Untrim Last Stage steps back one trim."""
    se = sys.modules[M + ".surfedit"]

    def plane(name, y0):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
             [tuple(c * k for c in q) for q in [(0, y0, 0), (0, y0 + 100, 0), (100, y0, 0), (100, y0 + 100, 0)]], None)
        ob = root.create_cage("SMOKE_tt_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def xbox(ob):
        vs = np.array([ob.matrix_world @ v.co for v in root.display_child(ob).data.vertices]) / k
        return round(float(vs[:, 0].min()), 4), round(float(vs[:, 0].max()), 4), round(float(vs[:, 1].min()), 4),             round(float(vs[:, 1].max()), 4)

    def cos_line(pl, uv0, uv1, name):
        uv = [tuple(np.array(uv0) + (np.array(uv1) - np.array(uv0)) * t) for t in np.linspace(0, 1, 11)]
        pts = sc.surface_eval(root.surface_tuple(pl, True), uv)[0]
        return se._make_cos(ctx, "SMOKE_tt_" + name, pts, uv, pl)
    a, b = plane("a", 8400), plane("b", 8550)
    ca, cb = cos_line(a, (0.5, 0.0), (0.5, 1.0), "ca"), cos_line(b, (0.5, 0.0), (0.5, 1.0), "cb")
    # one run, two surfaces: keep the left half of a, divide b
    n1, _ = se.trim_click(ctx, a, (0.25, 0.5), [ca.name, cb.name], "KEEP")
    n2, copy = se.trim_click(ctx, b, (0.25, 0.5), [ca.name, cb.name], "DIVIDE")
    ok = n1 >= 1 and xbox(a)[:2] == (0.0, 50.0) and copy is not None and xbox(b)[:2] == (0.0, 50.0)         and xbox(copy)[:2] == (50.0, 100.0)
    check("Trim: keep the clicked half; Divide gives two surfaces (x 0..50 and 50..100)", ok,
          (xbox(a), xbox(b), copy and xbox(copy)))
    # a second trim on a (keep the lower half), then Untrim Last Stage twice
    cv = cos_line(a, (0.0, 0.5), (1.0, 0.5), "cv")
    se.trim_click(ctx, a, (0.25, 0.25), [cv.name], "KEEP")
    two = xbox(a)
    pick([a])
    bpy.ops.surfcore.untrim('EXEC_DEFAULT')
    one = xbox(a)
    pick([a])
    bpy.ops.surfcore.untrim('EXEC_DEFAULT')
    zero = xbox(a)
    check("Untrim Last Stage: back one trim at a time (quarter -> half -> whole)",
          np.allclose(two, (0, 50, 8400, 8450), atol=0.01) and np.allclose(one, (0, 50, 8400, 8500), atol=0.01)
          and np.allclose(zero, (0, 100, 8400, 8500), atol=0.01) and "sc_trim" not in a, (two, one, zero))


def t_trim_convert():
    """Trim Convert as Alias (alias_check/TRIM_CONVERT_2027.md): the floor skin trimmed at x = 190 becomes
    the exact sub-surface, degree 3 x 1, spans 1 x 1, CV box (0,0,0)..(190,300,30); two regions become two
    surfaces; Switch U/V swaps the degrees."""
    c = [(0, 0, 0), (0, 100, 30), (0, 200, 30), (0, 300, 0)]
    pts = [tuple(v * k for v in (x, q[1] + 9000, q[2])) for q in c for x in (0, 300)]
    fl = root.create_cage("SMOKE_tc_floor", (3, 1, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1], 4, 2, pts, None),
                          [ctx.collection])
    e = 190 / 300
    fl["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, e], [0, e]]]})
    root.rebuild_display(fl)

    def convert(**kw):
        seen = {o.name for o in bpy.data.objects}
        pick([fl])
        r = bpy.ops.surfcore.trim_convert('EXEC_DEFAULT', **kw)
        return r, [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]

    def box(o):
        P = np.array(root.surface_tuple(o, True)[6]) / k - (0, 9000, 0)
        return P.min(0).round(4).tolist(), P.max(0).round(4).tolist()
    r, new = convert()
    d = root.surf_def(new[0]) if new else None
    ok = (r == {'FINISHED'} and len(new) == 1 and (d["du"], d["dv"]) == (3, 1) and spans((3, d["ku"], [], None)) == 1
          and box(new[0]) == ([0, 0, 0], [190, 300, 30]))
    check("Trim Convert as Alias: degree 3 x 1, 1 x 1 spans, CV box (0,0,0)..(190,300,30)", ok,
          (d and (d["du"], d["dv"]), new and box(new[0])))
    r, new = convert(switch_uv=True)
    d = root.surf_def(new[0]) if new else None
    check("Trim Convert, Switch U/V: degree 1 x 3", d is not None and (d["du"], d["dv"]) == (1, 3), d and (d["du"], d["dv"]))
    fl["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 0.3], [0, 0.3]], [[0, 0.5], [1, 0.5], [1, 1], [0, 1]]]})
    root.rebuild_display(fl)
    r, new = convert()
    xs = sorted((round(box(o)[0][0], 3), round(box(o)[1][0], 3)) for o in new)
    check("Trim Convert: a surface trimmed into two regions gives two surfaces (x 0..90 and 150..300)",
          r == {'FINISHED'} and xs == [(0.0, 90.0), (150.0, 300.0)], xs)


def t_draft_options():
    """Multi-Surface Draft: a typed pull vector; Double Sided gives a draft up and one down, tilting to one side."""
    L = mk("dr_line", [(0, 9500, 0), (100 / 3, 9500, 0), (200 / 3, 9500, 0), (100, 9500, 0)])

    def run(**kw):
        seen = {o.name for o in bpy.data.objects}
        pick([L])
        r = bpy.ops.surfcore.draft('EXEC_DEFAULT', **kw)
        return r, [np.array(root.surface_tuple(o, True)[6]) / k for o in bpy.data.objects
                   if o.name not in seen and root.is_surface(o)]
    r, P = run(pull="VECTOR", pull_vector=(0.0, 1.0, 0.0), length=10 * k)
    ok = r == {'FINISHED'} and len(P) == 1 and np.allclose([P[0][:, 1].min(), P[0][:, 1].max()], [9500, 9510])         and np.allclose(P[0][:, 2], 0)
    check("Draft with a pull vector (0 1 0): the surface goes 10 mm along +y", ok, P and P[0][:, 1:].min(0).tolist())
    r, P = run(double_sided=True, angle=10.0, length=10 * k)
    zs = sorted((round(float(p[:, 2].min()), 4), round(float(p[:, 2].max()), 4)) for p in P)
    ys = [round(float(p[:, 1].max() - 9500 + p[:, 1].min() - 9500), 4) for p in P]
    ok = r == {'FINISHED'} and len(P) == 2 and zs == [(-9.8481, 0.0), (0.0, 9.8481)] and ys[0] * ys[1] < 0
    check("Draft Double Sided, 10 deg: one draft up, one down (9.8481 mm each), the rulings reversed (as Alias)",
          ok, (zs, ys))


def t_draft_alias_fit():
    """Multi-Surface Draft against Alias 2027.1 (alias_check/DRAFT_2027.md): a planar cubic, pull Z, length 10:
    10 deg Double Sided gives 4 spans each (rulings reversed), 31 deg 7 spans (knots at eighths, [0.75, 1] kept)."""
    L = mk("dr_alias", [(180, -60, 0), (210, -20, 0), (250, -70, 0), (290, -30, 0)])
    up10 = [(178.61081, -58.95811, 9.84808), (186.28255, -48.62085, 9.84808), (203.62283, -39.38834, 9.84808),
            (231.35749, -43.35487, 9.84808), (259.84944, -46.91064, 9.84808), (278.98375, -38.52133, 9.84808),
            (288.77212, -28.77212, 9.84808)]
    dn10 = [(181.38919, -61.04189, -9.84808), (188.71745, -51.37915, -9.84808), (203.87717, -43.11166, -9.84808),
            (230.51751, -46.64513, -9.84808), (260.15056, -50.58936, -9.84808), (281.01625, -41.47867, -9.84808),
            (291.22788, -31.22788, -9.84808)]
    up31 = [(175.8797, -56.90977, 8.57167), (179.93778, -51.49819, 8.57167), (188.72484, -43.31375, 8.57167),
            (203.31535, -38.1639, 8.57167), (217.81047, -37.9911, 8.57167), (231.96705, -39.90548, 8.57167),
            (245.8927, -41.74093, 8.57167), (263.88896, -41.34936, 8.57167), (276.99798, -35.62574, 8.57167),
            (286.35813, -26.35813, 8.57167)]

    def run(**kw):
        seen = {o.name for o in bpy.data.objects}
        pick([L])
        r = bpy.ops.surfcore.draft('EXEC_DEFAULT', length=10 * k, **kw)
        out = []
        for o in bpy.data.objects:
            if o.name not in seen and root.is_surface(o):
                S = root.surface_tuple(o, True)
                out.append((S[2], np.array(S[6])[1::2] / k))
        return r, out
    r, out = run(double_sided=True, angle=10.0)
    errs = []
    for K, top in out:
        ref = np.array(up10 if top[0][2] > 0 else dn10)
        errs.append(float(np.abs(top - ref).max()) if len(top) == len(ref) else 99.0)
    ok = r == {'FINISHED'} and len(out) == 2 and all(np.allclose(K, [0, 0, 0, 0, .25, .5, .75, 1, 1, 1, 1])
                                                     for K, _ in out) and max(errs) < 2e-4
    check("Draft Alias fit, 10 deg Double Sided: 4 spans each, far edges as Alias", ok, errs)
    r, out = run(angle=31.0)
    K, top = out[0] if out else ([], [])
    ok = (r == {'FINISHED'} and len(out) == 1
          and np.allclose(K, [0, 0, 0, 0, .125, .25, .375, .5, .625, .75, 1, 1, 1, 1])
          and float(np.abs(top - np.array(up31)).max()) < 2e-4)
    check("Draft Alias fit, 31 deg: 7 spans (the last quarter not split), far edge as Alias", ok,
          (list(map(float, K)), float(np.abs(top - np.array(up31)).max()) if len(top) == len(up31) else None))


def t_draft_explicit_alias():
    """Multi-Surface Draft Explicit Control against Alias 2027.1 (alias_check/DRAFT_2027.md, 2026-12-13): the planar
    cubic of the Alias fit check, pull Z, U Degree 5 / V Degree 1. -10 deg, length 10: Uniform Spans Explicit 1 span and
    3 spans (uniform knots), the far edge the least-squares fit of the exact edge (Alias within 3e-5 mm); 40 deg, length
    50, Maximum 100: 4 uniform spans (1 -> 2 -> 4 by the 0.1 deg rule), Alias' CVs within 0.08 mm."""
    L = mk("dr_expl", [(180, -60, 0), (210, -20, 0), (250, -70, 0), (290, -30, 0)])
    far1 = [(181.389185, -61.041889, 9.848078), (198.907038, -38.029762, 9.848078), (217.786858, -40.736443, 9.848078),
            (241.395589, -52.595704, 9.848078), (266.623452, -56.011626, 9.848078), (291.227878, -31.227878, 9.848078)]
    far3 = [(181.389185, -61.041889, 9.848078), (187.269874, -53.248163, 9.848078), (199.160349, -43.927414, 9.848078),
            (218.848693, -42.61683, 9.848078), (241.819621, -50.707456, 9.848078), (266.405195, -49.846694, 9.848078),
            (283.080968, -39.400966, 9.848078), (291.227878, -31.227878, 9.848078)]
    near3 = [(180.0, -60.0, 0.0), (186.0, -52.0, 0.0), (198.666664, -42.000128, 0.0), (219.444469, -40.999834, 0.0),
             (242.222198, -49.000166, 0.0), (266.000016, -47.999872, 0.0), (282.0, -38.0, 0.0), (290.0, -30.0, 0.0)]
    far40 = [(154.288496, -40.716372, 38.302222), (161.109029, -31.859228, 38.302222),
             (177.350766, -14.581879, 38.302222), (212.753434, -6.434359, 38.302222), (237.96237, -16.097243, 38.302222),
             (256.483918, -14.786083, 38.302222), (258.200363, -13.807636, 38.302222),
             (263.885764, -10.790395, 38.302222), (267.274026, -7.274026, 38.302222)]

    def run(length, **kw):
        seen = {o.name for o in bpy.data.objects}
        pick([L])
        r = bpy.ops.surfcore.draft('EXEC_DEFAULT', length=length * k, explicit_control=True, **kw)
        out = [root.surface_tuple(o, True) for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        return r, out

    def rows(S):
        P = np.array(S[6]) / k
        return P[0::2], P[1::2]
    res = []
    for kw, length, knots, refs, tol, label in (
            (dict(angle=-10.0), 10, [0] * 6 + [1] * 6, (None, far1), 2e-4, "Explicit 1 span"),
            (dict(angle=-10.0, spans=3), 10, [0] * 6 + [1 / 3, 2 / 3] + [1] * 6, (near3, far3), 2e-4,
             "Explicit 3 spans"),
            (dict(angle=40.0, span_mode="MAXIMUM", max_spans=100), 50, [0] * 6 + [.25, .5, .75] + [1] * 6,
             (None, far40), 0.08, "Maximum 100 at 40 deg: 4 spans")):
        r, out = run(length, **kw)
        ok = r == {'FINISHED'} and len(out) == 1
        err = None
        if ok:
            S = out[0]
            near, far = rows(S)
            ok = S[0] == 5 and S[1] == 1 and len(S[2]) == len(knots) and np.allclose(S[2], knots, atol=1e-6)
            err = max(float(np.abs(got - np.array(ref)).max()) if ref is not None and len(got) == len(ref) else
                      (0.0 if ref is None else 99.0) for got, ref in zip((near, far), refs))
            ok = ok and err < tol
        res.append(err)
        check(f"Draft Explicit Control as Alias: {label}", ok, (err, [len(o[2]) for o in out]))
    r, out = run(10, angle=-10.0, v_degree=3)
    ok = r == {'FINISHED'} and len(out) == 1 and out[0][1] == 3 and out[0][5] == 4
    if ok:
        P = np.array(out[0][6]).reshape(-1, 4, 3) / k
        ok = float(np.abs(P[:, 3] - np.array(far1)).max()) < 2e-4 and \
            float(np.abs(P[:, 1] - (2 * P[:, 0] + P[:, 3]) / 3).max()) < 1e-6
    check("Draft Explicit Control: V Degree 3 keeps the straight rulings (rows evenly spaced)", ok,
          [(o[1], o[5]) for o in out])
    # Double Sided + Single Surface, 10 deg (Alias 2027.1): one 3 x 1 surface, 4 spans, from the -pull far edge
    # (the rulings reversed) to the +pull one, v knots -1 .. 1
    dn = [(181.38919, -61.04189, -9.84808), (188.71745, -51.37915, -9.84808), (203.87717, -43.11166, -9.84808),
          (230.51751, -46.64513, -9.84808), (260.15056, -50.58936, -9.84808), (281.01625, -41.47867, -9.84808),
          (291.22788, -31.22788, -9.84808)]
    up = [(178.61081, -58.95811, 9.84808), (186.28255, -48.62085, 9.84808), (203.62283, -39.38834, 9.84808),
          (231.35749, -43.35487, 9.84808), (259.84944, -46.91064, 9.84808), (278.98375, -38.52133, 9.84808),
          (288.77212, -28.77212, 9.84808)]
    seen = {o.name for o in bpy.data.objects}
    pick([L])
    r = bpy.ops.surfcore.draft('EXEC_DEFAULT', length=10 * k, angle=10.0, double_sided=True, single_surface=True)
    out = [root.surface_tuple(o, True) for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
    ok, err = r == {'FINISHED'} and len(out) == 1, None
    if ok:
        S = out[0]
        a_, b_ = rows(S)
        err = max(float(np.abs(a_ - np.array(dn)).max()), float(np.abs(b_ - np.array(up)).max())) \
            if len(a_) == 7 else 99.0
        ok = (S[0], S[1]) == (3, 1) and np.allclose(S[3], [-1, -1, 1, 1]) and \
            np.allclose(S[2], [0, 0, 0, 0, .25, .5, .75, 1, 1, 1, 1]) and err < 2e-4
    check("Draft Double Sided + Single Surface as Alias: one 3 x 1 surface, 4 spans, rows -pull .. +pull, v -1 .. 1",
          ok, (err, [(o[0], o[1], list(o[3])) for o in out]))
    # Crown Mode Proportional 0.2, 10 deg (Alias 2027.1): degree 2 across, the middle row 0.4 x each CV ruling off its
    # middle, along the surface normal at the near CV's closest point
    mid = [(182.45679, -61.84259, 5.61863), (189.33931, -52.40526, 5.62274), (204.38937, -44.20477, 5.61879),
           (230.62692, -48.07996, 5.6155), (260.50287, -51.73451, 5.62084), (281.60013, -42.59286, 5.62),
           (292.17152, -32.17152, 5.61863)]
    seen = {o.name for o in bpy.data.objects}
    pick([L])
    r = bpy.ops.surfcore.draft('EXEC_DEFAULT', length=10 * k, angle=10.0, crown_mode="PROPORTIONAL",
                               crown_proportional=0.2)
    out = [root.surface_tuple(o, True) for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
    ok, err = r == {'FINISHED'} and len(out) == 1 and out[0][1] == 2 and out[0][5] == 3, None
    if ok:
        Pm = (np.array(out[0][6]).reshape(-1, 3, 3) / k)[:, 1]
        err = float(np.abs(Pm - np.array(mid)).max()) if len(Pm) == 7 else 99.0
        ok = err < 1e-3
    check("Draft Crown Proportional 0.2 as Alias: middle row along the surface normal (within 0.001 mm)", ok,
          (err, [(o[1], o[5]) for o in out]))
    # Angle Calculation on a curve rising along the pull (Alias 2027.1, 10 deg, length 10, 4 spans): 3D Rotation
    # (default: the surface's draft is 10 deg) and 2D Rotation (the build before v0.304.0)
    L3 = mk("dr_3d", [(190, -110, 0), (220, -80, 15), (250, -120, 5), (280, -90, 25)])
    far_3d = [(188.851057, -108.697963, 9.848078), (196.580414, -100.953532, 13.598078),
              (212.490212, -94.414073, 17.973078), (235.486001, -98.36771, 20.316828),
              (257.517478, -101.918594, 23.598078), (271.615677, -95.93342, 29.848078),
              (278.878434, -88.674308, 34.848078)]
    far_2d = [(188.772122, -108.772122, 9.848078), (196.489473, -101.004743, 13.598078),
              (212.431351, -94.403859, 17.973078), (235.468297, -98.365175, 20.316828),
              (257.431236, -101.903578, 23.598078), (271.489149, -96.003957, 29.848078),
              (278.772122, -88.772122, 34.848078)]
    for calc, ref in (("ROT3D", far_3d), ("ROT2D", far_2d)):
        seen = {o.name for o in bpy.data.objects}
        pick([L3])
        r = bpy.ops.surfcore.draft('EXEC_DEFAULT', length=10 * k, angle=10.0, angle_calc=calc)
        out = [root.surface_tuple(o, True) for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        ok, err = r == {'FINISHED'} and len(out) == 1, None
        if ok:
            near, far = rows(out[0])
            err = float(np.abs(far - np.array(ref)).max()) if len(far) == 7 else 99.0
            ok = np.allclose(out[0][2], [0, 0, 0, 0, .25, .5, .75, 1, 1, 1, 1]) and err < 0.01
        check(f"Draft Angle Calculation {calc[3:]} Rotation as Alias on a rising curve (within 0.01 mm)", ok,
              (err, [len(o[2]) for o in out]))
    # To Surface, 10 deg, up to the plane z = 6 + 0.04 (x - 180) + 0.02 (y + 40) (Alias 2027.1): 3 x 1, 4 spans,
    # the far row on the plane (Alias' CVs; Surfcore within 0.01 mm)
    def zf(x, y):
        return 6.0 + 0.04 * (x - 180.0) + 0.02 * (y + 40.0)
    T = root.create_cage("SMOKE_dr_bound", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
                                            [(x * k, y * k, zf(x, y) * k) for x in (150.0, 320.0) for y in (-100.0, 20.0)],
                                            None), [ctx.collection])
    root.rebuild_display(T)
    far_ts = [(179.212831, -59.409623, 5.580321), (186.728462, -49.173255, 6.085672), (203.61233, -39.933283, 6.945822),
              (231.281672, -43.666331, 7.977941), (259.901448, -47.063708, 9.054792), (278.991617, -38.480234, 9.990063),
              (288.681658, -28.681658, 10.573633)]
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([L, T])
        r = bpy.ops.surfcore.draft('EXEC_DEFAULT', length=10 * k, angle=10.0, to_surface=True, bound=T.name)
        out = [root.surface_tuple(o, True) for o in bpy.data.objects if o.name not in seen and root.is_surface(o)]
        ok, err = r == {'FINISHED'} and len(out) == 1, None
        if ok:
            S = out[0]
            near, far = rows(S)
            err = float(np.abs(far - np.array(far_ts)).max()) if len(far) == 7 else 99.0
            ok = (S[0], S[1]) == (3, 1) and np.allclose(S[2], [0, 0, 0, 0, .25, .5, .75, 1, 1, 1, 1]) and err < 0.01
        check("Draft To Surface as Alias: 4 spans, the far row on the plane within 0.01 mm of Alias' CVs", ok,
              (err, [len(o[2]) for o in out]))
    finally:
        for ch in list(T.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(T)


def t_curve_curve_alias():
    """Curve to Curve deviation against Alias 2027.1 (alias_check/DIAGNOSTICS_2027.md, 2026-12-13): two cubic curves,
    measured from the first: Alias clamps Start to 0.0571 (where the closest point on the other curve leaves its
    start; Surfcore 0.0566), min 9.1034 (API 9.10343), max 13.0498 (API 13.04980504), mean 12.0752 (41 points evenly
    by arc length; Surfcore's clamp gives 12.0736)."""
    A = mk("dv_a", [(180, -200, 0), (210, -170, 0), (250, -210, 0), (290, -180, 0)])
    B = mk("dv_b", [(180, -190, 5), (215, -160, 8), (245, -195, 2), (290, -170, 6)])
    seen = {o.name for o in bpy.data.objects}
    pick([A, B])
    r = bpy.ops.surfcore.dev_curve_curve('EXEC_DEFAULT', show_mean=True)
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
    ok, info = r == {'FINISHED'} and len(new) == 1, (r, len(new))
    if ok:
        data = json.loads(new[0]["sc_locator"])
        v, rng = data["value"], data.get("range", [0, 1])
        info = (round(v["min"], 5), round(v["max"], 6), round(v["mean"], 5), [round(x, 5) for x in rng])
        ok = (abs(v["min"] - 9.1034) < 0.01 and abs(v["max"] - 13.049805) < 1e-4 and abs(v["mean"] - 12.0752) < 0.003
              and abs(rng[0] - 0.0571) < 1e-3 and abs(rng[1] - 1.0) < 1e-9)
    check("Curve to Curve as Alias: range clamped to the perpendicular feet, min / max / mean (41 points by arc "
          "length)", ok, info)
    for o in new:
        bpy.data.objects.remove(o)
    # Curve to Surface and Surface to Surface on a bicubic patch (Alias 2027.1, AlMinmaxLocator values)
    kv = [0, 0, 0, 0, 1, 1, 1, 1]

    def patch(name, xs, ys, zz):
        pts = [(xs[i] * k, ys[j] * k, zz[i][j] * k) for i in range(4) for j in range(4)]
        ob = root.create_cage("SMOKE_" + name, (3, 3, kv, kv, 4, 4, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    S1 = patch("dv_srf", [170.0, 213.0, 257.0, 300.0], [-230.0, -203.0, -177.0, -150.0],
               [[-6, -4, -5, -7], [-3, 4, 2, -5], [-5, 3, 6, -2], [-8, -4, -3, -6]])
    S2 = patch("ss_top", [175.0, 215.0, 255.0, 295.0], [-225.0, -200.0, -180.0, -155.0],
               [[12, 15, 14, 11], [16, 22, 19, 13], [14, 20, 23, 16], [10, 13, 15, 12]])
    C = mk("cs_c", [(175, -222, 10), (215, -212, 14), (255, -228, 8), (295, -218, 12)])
    try:
        ctx.view_layer.update()
        for tag, op, obs, want in (("Curve to Surface", bpy.ops.surfcore.dev_curve_surface, [C, S1],
                                    (13.448919875, 17.656962187)),
                                   ("Surface to Surface", bpy.ops.surfcore.dev_surface_surface, [S2, S1],
                                    (16.463492732, 17.943300384))):
            seen = {o.name for o in bpy.data.objects}
            pick(obs)
            r = op('EXEC_DEFAULT')
            new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
            v = json.loads(new[0]["sc_locator"])["value"] if new else None
            ok = r == {'FINISHED'} and v is not None and abs(v["min"] - want[0]) < 1e-4 and abs(v["max"] - want[1]) < 1e-5
            check(f"{tag} as Alias: min {want[0]:.4f}, max {want[1]:.4f} mm (Alias' locator values)", ok,
                  v and (round(v["min"], 7), round(v["max"], 7)))
            for o in new:
                bpy.data.objects.remove(o)
    finally:
        for o in (S1, S2):
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)


def t_surface_continuity_alias():
    # Alias 2027.1's Surface Continuity on bicubic pairs (values read with AlContinuityCheckerSurface, 2026-12-13,
    # alias_check/DIAGNOSTICS_2027.md): Construction Options' tolerances 0.01 mm / 0.1 deg / curvature 0.1
    # (|k1 - k2| / (|k1| + |k2|)), 5 check points per span plus the ends; the curvature across the edge normal to
    # the exact edge tangent
    import json
    sc = sys.modules[M].sc
    kv = [0, 0, 0, 0, 1, 1, 1, 1]
    ys = [-440.0, -427.0, -413.0, -400.0]
    c = [0.0, 2.0, 1.0, 0.0]

    def patch(name, x0, zrow):
        pts = [(x0 * k + 20 * i * k, ys[j] * k, zrow(i, j) * k + c[j] * k) for i in range(4) for j in range(4)]
        ob = root.create_cage("SMOKE_" + name, (3, 3, kv, kv, 4, 4, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    a_ = patch("scont_a", 480.0, lambda i, j: [20.0, 25.0, 28.5, 30.0][i])
    pairs = (("G0", patch("scont_r", 540.0, lambda i, j: [30.0 + 0.003 * j, 32.0 + 0.3 * j, 31.0 - 0.6 * j, 27.0][i]),
              "a 0.009 mm gap and up to 3.9 deg"),
             ("G2", patch("scont_s", 540.0, lambda i, j: [30.0, 31.5, 30.79, 28.0][i]), "curvature 0.0499 (Alias G2)"),
             ("G1", patch("scont_t", 540.0, lambda i, j: [30.0, 31.5, 30.55, 28.0][i]), "curvature 0.1011 (Alias G1)"))
    made = [a_] + [p[1] for p in pairs]
    try:
        ctx.view_layer.update()
        for want, other, note in pairs:
            seen = {o.name for o in bpy.data.objects}
            pick([a_, other])
            r = bpy.ops.surfcore.surface_continuity('EXEC_DEFAULT')
            new = [o for o in bpy.data.objects if o.name not in seen]
            d = None
            for o in new:
                if "sc_locator" in o:
                    d = json.loads(o["sc_locator"])
                bpy.data.objects.remove(o)
            check(f"Surface Continuity as Alias: {note} is {want}, 7 points on the edge", r == {'FINISHED'} and d is not None
                  and d["lowest"] == want and len(d["dots"]) == 7, d and (d["lowest"], len(d["dots"])))
        # the curvatures across at the edge's corners and at v = 1/6 (Alias' kappa, 1/cm)
        Sa, Sr = root.surface_tuple(a_, True), root.surface_tuple(pairs[0][1], True)
        rows = sc.edge_match(Sa, [(1.0, 0.0), (1.0, 1 / 6), (1.0, 1.0)], Sr, [])
        want = [(-0.03269156468581416, -0.04906391280254442), (-0.032949930962533985, -0.058959768742972825),
                (-0.03295841212495123, -0.10595831243613502)]
        got = [(r_[4] * k * 10, r_[5] * k * 10) for r_ in rows]
        check("Surface Continuity values as Alias: curvature across the edge on both sides at v 0, 1/6, 1 "
              "(1e-5 relative)", all(abs(g0 - w0) < 1e-5 * abs(w0) + 1e-9 and abs(g1 - w1) < 1e-5 * abs(w1) + 1e-9
                                    for (g0, g1), (w0, w1) in zip(got, want)), [tuple(round(x, 8) for x in g) for g in got])
        # Curve Continuity (Alias' labels: 0.286 deg on a kink, 0.333 on a G1 joint with curvature 1 : 2)
        for nm, b_pts, want, txt in (("kb", [(840, -424, 30), (860, -422.9, 30), (880, -424, 30), (900, -428, 30)],
                                      "G0", "0.2857 deg"),
                                     ("kd", [(840, -424, 30), (860, -423, 30), (880, -424, 30), (900, -428, 30)],
                                      "G1", "curvature 33.333 %")):
            ca = mk("cc_ka", [(780, -440, 30), (800, -430, 30), (820, -425, 30), (840, -424, 30)])
            cb = mk("cc_" + nm, b_pts)
            made += [ca, cb]
            seen = {o.name for o in bpy.data.objects}
            pick([ca, cb])
            r = bpy.ops.surfcore.curve_continuity('EXEC_DEFAULT')
            d = None
            for o in [o for o in bpy.data.objects if o.name not in seen]:
                if "sc_locator" in o:
                    d = json.loads(o["sc_locator"])
                bpy.data.objects.remove(o)
            check(f"Curve Continuity as Alias: {txt} ({want})", r == {'FINISHED'} and d is not None and d["lowest"] == want
                  and any(txt in t for _p, t in d["tags"]), d and (d["lowest"], [t for _p, t in d["tags"]]))
    finally:
        for o in made:
            if o.name not in bpy.data.objects:
                continue
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)


def t_rebuild_3d_alias():
    """Rebuild Curve against Alias 2027.1 on a non-planar cubic (alias_check/REBUILD_2027.md, 2026-12-12): Curvature
    at 1 mm (8 spans) and 0.5 mm (11 spans), Match knots with a reference picked after Go (Alias' second step: the
    reference's knot values 0 .5 2 5, the curve's own range 0 .. 3 not kept)."""
    import types
    P = [(60, -30, 0), (80, -10, 15), (105, -60, -10), (130, 0, 20), (150, -40, 5), (160, -20, -15)]
    R = [(60, -90, 0), (75, -70, 0), (100, -100, 0), (125, -75, 0), (145, -95, 0), (160, -80, 0)]
    c = ce.new_curve(ctx, "SMOKE_rb3d", (3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], [(x * k, y * k, z * k) for x, y, z in P], None))
    ref = ce.new_curve(ctx, "SMOKE_rb3d_ref", (3, [0, 0, 0, 0, 0.5, 2, 5, 5, 5, 5],
                                               [(x * k, y * k, z * k) for x, y, z in R], None))
    runs = [
        (dict(rebuild_type="CURVATURE", tolerance=1.0 * k, max_spans_factor=5.0), [c],
         [0.525765, 0.9414722, 1.2465675, 1.5619019, 1.8904761, 2.1334168, 2.4735724],
         [[60.0, -30.0, 0.0], [64.397058, -25.602942, 3.297793], [79.829813, -18.582569, 9.918526], [92.509025, -31.814722, 4.112079], [107.347207, -40.531667, -0.305566], [117.967049, -29.667668, 5.335303], [125.162675, -18.758662, 10.927719], [140.14501, -22.742745, 11.572728], [150.751469, -33.013028, 1.22432], [157.662024, -24.675953, -10.324047], [160.0, -20.0, -15.0]],
         "Curvature 1 mm: 8 spans"),
        (dict(rebuild_type="CURVATURE", tolerance=0.5 * k, max_spans_factor=5.0), [c],
         [0.3170449, 0.5276063, 0.9404996, 1.2435298, 1.5567297, 1.7325176, 1.8839864, 2.0037104, 2.1392825, 2.4771357],
         [[60.0, -30.0, 0.0], [62.834057, -27.165943, 2.125543], [68.329214, -22.288652, 5.905255], [83.256055, -22.15458, 8.347898], [92.446591, -31.681409, 4.168216], [107.376755, -40.750307, -0.393168], [116.218816, -30.748931, 4.694101], [122.062666, -24.812503, 7.964309], [126.662551, -20.552447, 10.419472], [132.963968, -19.582648, 11.770571], [140.496149, -24.499671, 10.180447], [151.200015, -32.493669, 1.493201], [157.625424, -24.749151, -10.250849], [160.0, -20.0, -15.0]],
         "Curvature 0.5 mm: 11 spans"),
        (dict(rebuild_type="MATCH", reference=ref.name), [ref, c], [0.5, 2.0],
         [[60.0, -30.0, 0.0], [65.971052, -22.351657, 4.95987], [87.514214, -28.397738, 9.196959], [118.728456, -32.054336, -7.58121], [140.85191, -19.096211, 28.12993], [160.0, -20.0, -15.0]],
         "Match knots, the reference named (picked after Go), not the last pick"),
    ]
    try:
        for kw, picks, want_k, want_p, what in runs:
            seen = {o.name for o in bpy.data.objects}
            pick(picks)
            res = bpy.ops.surfcore.curve_rebuild('EXEC_DEFAULT', **kw)
            new = [o for o in bpy.data.objects if o.name not in seen and o.get("sc_curve")]
            ok, info = False, [o.name for o in new]
            if len(new) == 1:
                d, kn, Q, _w = ce.world(new[0])
                K = [float(x) for x in kn[d:len(kn) - d]]
                Q = np.array(Q) / k
                info = K
                if d == 3 and len(K) == len(want_k) + 2 and Q.shape == (len(want_p), 3):
                    lo = 0.0
                    hi = 5.0 if kw["rebuild_type"] == "MATCH" else 3.0
                    ek = float(np.abs(np.array(K) - np.array([lo] + want_k + [hi])).max())
                    ep = float(np.abs(Q - np.array(want_p)).max())
                    ok, info = ek < 1e-5 and ep < 1e-4, (ek, ep)
            check(f"Rebuild Curve 3D as Alias: {what}, knots and CVs as Alias", res == {'FINISHED'} and ok, info)
            for o in new:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
        # Alias' second step: Match knots asks for the reference after Go; the other types run at once
        op = ce.SURFCORE_OT_curve_rebuild
        fake = types.SimpleNamespace(rebuild_type="MATCH", reference="", bl_label="Rebuild Curve")
        t1 = op.sc_then_pick(fake, ctx)
        took = op.sc_second_picked(fake, ctx, ref)
        t2 = op.sc_then_pick(fake, ctx)
        t3 = op.sc_then_pick(types.SimpleNamespace(rebuild_type="REDUCE", reference=""), ctx)
        check("Rebuild Match knots waits for the reference after Enter (Alias' second pick), takes a picked curve",
              bool(t1) and took and fake.reference == ref.name and t2 is None and t3 is None, (t1, took, t2, t3))
    finally:
        for o in (c, ref):
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)


def t_rebuild_curvature_alias():
    """Rebuild Curve > Curvature against Alias 2027.1 (alias_check/REBUILD_2027.md): a planar cubic of 3 spans at
    tolerances 2 / 1 / 0.5 mm (factor 5) and 0.1 mm (factor 10): spans 7 / 8 / 11 / 21, knots and CVs as Alias;
    0.1 mm with factor 5 fails."""
    c = ce.new_curve(ctx, "SMOKE_rbcurv", (3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3],
                                          [(x * k, y * k, 0.0) for x, y in [(300, -100), (320, -80), (345, -130), (370, -70), (390, -110), (400, -90)]], None))
    runs = [{'tol': 2.0, 'factor': 5, 'spans': 7, 'knots': [0.0, 0.555612, 1.012974, 1.349836, 1.68829, 2.033139, 2.305916, 3.0], 'cvs': [[300.0, -100.0], [304.89349, -95.10651], [320.01287, -88.881], [332.55328, -101.79259], [347.18816, -110.5443], [357.71843, -99.81131], [365.82685, -88.66273], [383.70322, -94.02391], [393.34372, -103.31256], [400.0, -90.0]]}, {'tol': 1.0, 'factor': 5, 'spans': 8, 'knots': [0.0, 0.553723, 1.009532, 1.345248, 1.682552, 2.026229, 2.298078, 2.617697, 3.0], 'cvs': [[300.0, -100.0], [304.89408, -95.10592], [320.01089, -88.88298], [332.55774, -101.7881], [347.17637, -110.55617], [357.76345, -99.76599], [365.67039, -88.82024], [379.09704, -92.01231], [388.71696, -102.84329], [398.01789, -93.96423], [400.0, -90.0]]}, {'tol': 0.5, 'factor': 5, 'spans': 11, 'knots': [0.0, 0.32228, 0.554575, 1.007084, 1.340371, 1.675234, 2.016424, 2.148036, 2.297962, 2.615267, 2.761607, 3.0], 'cvs': [[300.0, -100.0], [302.93147, -97.06853], [308.88375, -92.18623], [323.11961, -92.18866], [332.5349, -101.70918], [347.16251, -110.62716], [357.8419, -99.54229], [364.28773, -91.04099], [372.97269, -89.59397], [379.80975, -93.87892], [386.21313, -99.94317], [396.11501, -97.68792], [398.66418, -92.67165], [400.0, -90.0]]}, {'tol': 0.1, 'factor': 5, 'result': 'failed'}, {'tol': 0.1, 'factor': 10, 'spans': 21, 'knots': [0.0, 0.319523, 0.54983, 0.775207, 1.000649, 1.103382, 1.193929, 1.27163, 1.343567, 1.49909, 1.678385, 1.859946, 2.017707, 2.085049, 2.150409, 2.299052, 2.463927, 2.615111, 2.685456, 2.763239, 2.863413, 3.0], 'cvs': [[300.0, -100.0], [302.92933, -97.07067], [308.93098, -92.21868], [319.83107, -92.11574], [327.77676, -96.76347], [333.34459, -101.46566], [337.69161, -104.89522], [340.71565, -106.83003], [343.78441, -107.86629], [347.90378, -107.50829], [352.59922, -104.51855], [357.38887, -99.69138], [362.05893, -94.69743], [366.22939, -91.1755], [369.92413, -89.87384], [373.72503, -90.19653], [378.11744, -92.88431], [382.9925, -96.46669], [387.66246, -98.94106], [391.72807, -98.91508], [394.75878, -97.42129], [397.62672, -94.33328], [399.19319, -91.61363], [400.0, -90.0]]}]
    for r in runs:
        seen = {o.name for o in bpy.data.objects}
        pick([c])
        res = bpy.ops.surfcore.curve_rebuild('EXEC_DEFAULT', rebuild_type="CURVATURE", tolerance=r["tol"] * k,
                                            max_spans_factor=float(r["factor"]))
        new = [o for o in bpy.data.objects if o.name not in seen and o.get("sc_curve")]
        if "knots" not in r:
            check(f"Rebuild Curvature Alias, tol {r['tol']} factor {r['factor']}: fails as Alias", not new, len(new))
            continue
        ok, info = False, None
        if len(new) == 1:
            d, kn, P, w = ce.world(new[0])
            K = [float(x) for x in kn[3:-3]]
            P = np.array(P)[:, :2] / k
            if len(K) == len(r["knots"]):
                ek = float(np.abs(np.array(K) - r["knots"]).max())
                ep = float(np.abs(P - np.array(r["cvs"])).max())
                ok, info = d == 3 and ek < 1e-5 and ep < 1e-4, (ek, ep)
            else:
                info = len(K) - 1
        check(f"Rebuild Curvature Alias, tol {r['tol']} mm: {r['spans']} spans, knots and CVs as Alias",
              res == {'FINISHED'} and ok, info)


def t_fillet_trimmed_input():
    """Surface Fillet with trimmed inputs: the fillet runs as far as either input's trimmed region reaches (Alias
    2027.1, alias_check/BALL_CORNER_2027.md; floor trimmed to y 0 .. 150 of 300, wall to y 0 .. 100: the fillet runs
    y 0 .. 150, not to the natural edge); history keeps it."""
    def plane(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    floor = plane("SMOKE_tfloor", [(500, 9700, 0), (500, 10000, 0), (800, 9700, 0), (800, 10000, 0)])
    floor["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 0.5], [0, 0.5]]]})
    root.rebuild_display(floor)
    wall = plane("SMOKE_twall", [(700, 9700, 100), (700, 10000, 100), (700, 9700, -50), (700, 10000, -50)])
    wall["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 1 / 3], [0, 1 / 3]]]})
    root.rebuild_display(wall)
    pick([floor, wall])
    r, new = _new_surface(bpy.ops.surfcore.surface_fillet, radius=10 * k)

    def yrange(o):
        P = np.array(sc.surface_eval(st.surface_world(o.name), [(u, v) for u in np.linspace(0, 1, 21)
                                                                  for v in (0.0, 0.5, 1.0)])[0]) / k
        return round(float(P[:, 1].min()), 3), round(float(P[:, 1].max()), 3)
    y = yrange(new[0]) if new else None
    ok = r == {'FINISHED'} and len(new) == 1 and y is not None and abs(y[0] - 9700) < 0.01 and abs(y[1] - 9850) < 0.01
    check("Surface Fillet on a trimmed floor (y 0..150 of 300) and wall (y 0..100): the fillet ends where the "
          "further trim ends (y 9700 .. 9850)", ok, y)
    if new:
        wall.location.x += 10 * k                   # history: the wall moves, the fillet still ends at the trim
        ctx.view_layer.update()
        st.update_builds_using(wall.name)
        y2 = yrange(new[0])
        check("Surface Fillet history on a trimmed floor: still ends at the trim", abs(y2[1] - 9850) < 0.01, y2)


def t_fillet_sets():
    """Surface Fillet with two surfaces per side: G2, one surface per pair, ends at the edges, trims,
    history; Single and Bezier surface types; explicit control."""
    se = sys.modules[M + ".surfedit"]

    def quad(name, pts):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def inputs():
        f1 = quad("SMOKE_fs_floor1", [(500, 0, 0), (500, 120, 0), (800, 0, 0), (800, 120, 0)])
        f2 = quad("SMOKE_fs_floor2", [(500, 120, 0), (500, 300, 0), (800, 120, 0), (800, 300, 0)])
        w1 = quad("SMOKE_fs_wall1", [(700, 0, 100), (700, 200, 100), (700, 0, -50), (700, 200, -50)])
        w2 = quad("SMOKE_fs_wall2", [(700, 200, 100), (700, 300, 100), (700, 200, -50), (700, 300, -50)])
        return f1, f2, w1, w2

    def run_fillet(A, B, **kw):
        return _new_surface(bpy.ops.surfcore.surface_fillet, set_a=json.dumps([o.name for o in A]),
                            set_b=json.dumps([o.name for o in B]), **kw)

    def edge_x(ob):
        Sf = se.sworld(ob)
        xs = [sc.surface_eval(Sf, [tuple(p)])[0][0][0] / k for p in json.loads(ob["sc_trim"])["loops"][0]]
        return max(xs) if max(xs) < 700 else min(xs)

    def clear(obs):
        for o in obs:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)

    # Multiple (Alias default): pieces y 0..120, 120..200, 200..300 (where an input ends), G2 section
    f1, f2, w1, w2 = inputs()
    r, new = run_fillet([f1, f2], [w1, w2], section="G2_CURVATURE", specify="RADIUS", radius=10 * k)
    ys = sorted((round(float(_surf_box(o)[0][1]), 3), round(float(_surf_box(o)[1][1]), 3)) for o in new)
    ok = r == {'FINISHED'} and ys == [(0.0, 120.0), (120.0, 200.0), (200.0, 300.0)]
    if ok:
        d = json.loads(new[0]["sc_surface"])
        ok = d["dv"] == 5 and all("sc_trim" in o for o in (f1, f2, w1, w2))
    x0 = [edge_x(f) for f in (f1, f2)] if ok else None
    ok = ok and all(abs(x - 690) < 0.05 for x in x0)
    check("Surface Fillet, 2 + 2 surfaces, G2: one fillet per pair (y 0..120, 120..200, 200..300 mm), "
          "both floors trimmed at x 690", ok, f"{r} {ys} {x0}")
    if ok:   # history: the walls move 20 mm, the fillets follow and the floors are trimmed again
        for w in (w1, w2):
            Sw = se.sworld(w)
            se.replace_surface(w, (*Sw[:6], [(x - 20 * k, y, z) for x, y, z in Sw[6]], Sw[7]))
        x1 = [edge_x(f) for f in (f1, f2)]
        box = [_surf_box(o) for o in new]
        ok = all(abs(x - 670) < 0.05 for x in x1) and all(abs(b[1][0] - 680) < 1e-3 for b in box)
        check("Surface Fillet sets history: walls moved 20 mm, floors re-trimmed at x 670", ok, f"{x1}")
    clear(new + [f1, f2, w1, w2])

    # Single surface: one fillet y 0..300; G3: degree 7 across
    f1, f2, w1, w2 = inputs()
    r, new = run_fillet([f1, f2], [w1, w2], section="G3_CURVATURE", specify="RADIUS", radius=10 * k,
                        surface_type="SINGLE", trim=False)
    ok = r == {'FINISHED'} and len(new) == 1
    if ok:
        lo, hi = _surf_box(new[0])
        d = json.loads(new[0]["sc_surface"])
        ok = abs(lo[1]) < 1e-3 and abs(hi[1] - 300) < 1e-3 and abs(lo[0] - 690) < 2e-3 and d["dv"] == 7
    check("Surface Fillet sets, Single surface, G3: one surface y 0..300 mm, degree 7 across", ok,
          f"{r} {len(new)}")
    clear(new)

    # Bezier surfaces with explicit control: U degree 3 along, V degree 6 across, 2 spans per pair
    r, new = run_fillet([f1, f2], [w1, w2], section="G1_CIRCULAR", radius=10 * k, surface_type="BEZIER",
                        explicit_control=True, u_degree=3, v_degree=6, uniform=True, spans=2, trim=False)
    ok = r == {'FINISHED'} and len(new) == 6
    if ok:
        ds = {(d["du"], d["dv"], d["nu"], d["nv"]) for d in (json.loads(o["sc_surface"]) for o in new)}
        ok = ds == {(3, 6, 4, 7)}
    check("Surface Fillet sets, Bezier surfaces, explicit control: 3 pairs x 2 spans = 6 single-span "
          "surfaces, degree 3 along x 6 across", ok, f"{r} {len(new)}")
    clear(new + [f1, f2, w1, w2])

    # trimmed input (v0.103.0): floor 2 trimmed to y 120..230: the chain ends at the trim on the floor side
    f1, f2, w1, w2 = inputs()
    f2["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 110 / 180], [0, 110 / 180]]]})
    root.rebuild_display(f2)
    r, new = run_fillet([f1, f2], [w1, w2], section="G1_CIRCULAR", radius=10 * k)

    def floor_contact_y():
        ys = []
        for o in new:
            S = st.surface_world(o.name)
            P = np.array(sc.surface_eval(S, [(u, v) for u in np.linspace(S[2][0], S[2][-1], 41)
                                             for v in np.linspace(S[3][0], S[3][-1], 11)])[0]) / k
            ys += [float(p[1]) for p in P if abs(p[2]) < 1e-3]
        return (round(min(ys), 3), round(max(ys), 3)) if ys else None
    yc = floor_contact_y() if r == {'FINISHED'} else None
    loops = json.loads(f2["sc_trim"])["loops"] if "sc_trim" in f2 else []
    vmax = max((q[1] for lp in loops for q in lp), default=None)
    ok = yc is not None and abs(yc[0]) < 0.01 and abs(yc[1] - 230) < 0.01 and vmax is not None \
        and abs(vmax - 110 / 180) < 1e-3
    check("Surface Fillet sets on a trimmed floor (y 120..230 of 300): the fillet's floor contact ends at "
          "the trim (y 0 .. 230), the floor keeps its trim", ok, f"{r} {yc} {vmax}")
    if ok:   # history: the walls move 20 mm; the floor's trim from before the fillet still counts
        for w in (w1, w2):
            Sw = se.sworld(w)
            se.replace_surface(w, (*Sw[:6], [(x - 20 * k, y, z) for x, y, z in Sw[6]], Sw[7]))
        yc2 = floor_contact_y()
        check("Surface Fillet sets history on a trimmed floor: still ends at the trim (y 230)",
              yc2 is not None and abs(yc2[1] - 230) < 0.01 and len([o for o in new if o.name in bpy.data.objects]) == len(new),
              yc2)
    clear(new + [f1, f2, w1, w2])


def t_four_point_surface():
    pts = [(0, 0, 0), (100, 0, 0), (100, 100, 20), (0, 100, 0)]
    r, new = _new_surface(bpy.ops.surfcore.four_point_surface,
                          points=json.dumps([[c * k for c in q] for q in pts]))
    ok = r == {'FINISHED'} and len(new) == 1
    info = f"{r} {len(new)}"
    if ok:
        d = json.loads(new[0]["sc_surface"])
        S = st.surface_world(new[0].name)
        P = np.array(sc.surface_eval(S, [(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5)])[0]) / k
        ok = (d["du"], d["dv"], d["nu"], d["nv"]) == (3, 3, 4, 4) and np.allclose(P[:4], pts, atol=1e-6) \
            and np.allclose(P[4], (50, 50, 5), atol=1e-6)
        info = f"{d['du']} x {d['dv']}, {P.round(4).tolist()}"
    check("4 Point Surface: 1 x 1 spans, degree 3, corners at the clicked points, middle (50, 50, 5) mm", ok, info)


def t_alias_ids():
    pal = sys.modules[M + ".palette"]
    bad = [k for k in pal.ALIAS_IDS if pal.alias_command(k) is None]
    check(f"Marking menus: all {len(pal.ALIAS_IDS)} Alias command names reach a tool", not bad, str(bad[:5]))


def t_curve_align():
    """Align for curves against Alias 2027 (alias_check/ALIGN_CURVE_2027.md), default G0, history."""
    import json as _j
    m_cvs = [(0, 5000, 0), (30, 5000, 0), (60, 5010, 0), (90, 5030, 0)]
    s_cvs = [(95, 5040, 0), (105, 5055, 0), (120, 5065, 0), (135, 5070, 0), (150, 5072, 0), (165, 5072, 0)]
    alias = [(90, 5030, 0), (105, 5040, 0), (116.5385, 5052.6923, 0), (142.1006, 5036.8491, 0)]
    for level, n in (("G1", 2), ("G2", 3), ("G3", 4)):
        M, S = mk("al_m" + level, m_cvs), mk("al_s" + level, s_cvs)
        pick([S, M], where={S.name: (95 * k, 5040 * k, 0.0)})
        r = bpy.ops.surfcore.curve_align('EXEC_DEFAULT', continuity=level)
        got = np.array(ce.world(S)[2]) / k
        err = max(np.linalg.norm(got[i] - np.array(alias[i])) for i in range(n))
        still = np.abs(got[n:] - np.array(s_cvs[n:])).max()
        check(f"Curve Align {level}: CVs as Alias within 1e-4 mm, the rest unmoved", r == {'FINISHED'} and err < 1e-4
              and still < 1e-9, (err, still))
    # history: the master moves 10 mm in x, the G3 slave follows and stays G3
    M.location.x += 10 * k
    ctx.view_layer.update()
    st.update_builds_using(M.name)
    got = np.array(ce.world(S)[2]) / k
    check("Curve Align history: the slave's end follows the master (100, 5030)",
          np.linalg.norm(got[0] - np.array((100, 5030, 0))) < 1e-6 and S.get("sc_report", "").startswith("G3"),
          (got[0].tolist(), S.get("sc_report")))
    # default G0: only the end CV moves; the slave picked near its far end is aligned there
    M2, S2 = mk("al_m0", m_cvs), mk("al_s0", s_cvs)
    pick([S2, M2], where={S2.name: (95 * k, 5040 * k, 0.0)})
    r = bpy.ops.surfcore.align('EXEC_DEFAULT')            # the palette's Align: two curves -> curve align
    got = np.array(ce.world(S2)[2]) / k
    check("Curve Align default G0 (Alias): only u0 moves", np.linalg.norm(got[0] - np.array((90, 5030, 0))) < 1e-9
          and np.abs(got[1:] - np.array(s_cvs[1:])).max() < 1e-9, got[:2].tolist())
    spec = _j.loads(S2.get("sc_build", "{}"))
    check("Curve Align keeps history (Create History on)", spec.get("tool") == "ALIGN" and spec.get("curves") == [M2.name],
          spec)
    # the same operator with two surfaces: a kinked neighbour made G1 to a plane
    def surf(name, du, xz):
        n = len(xz)
        ku = [0.0] * (du + 1) + [1.0] * (du + 1)
        pts = [(x * k, (y + 5200) * k, z * k) for x, z in xz for y in (0.0, 100.0)]
        ob = root.create_cage("SMOKE_al_" + name, (du, 1, ku, [0.0, 0.0, 1.0, 1.0], n, 2, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        return ob
    pl = surf("plane", 1, [(0, 0), (100, 0)])
    kink = surf("kink", 3, [(100, 0), (130, 15), (160, 30), (200, 50)])
    pick([kink, pl])
    r = bpy.ops.surfcore.align('EXEC_DEFAULT', continuity="G1")
    rep = kink.get("sc_report", "")
    check("Align with two surfaces (same operator): the kinked edge becomes G1", r == {'FINISHED'}
          and rep[:2] in ("G1", "G2", "G3"), rep)


def t_evaluate_trims():
    """Dynamic Section and Deviation respect trims: a plane trimmed to x 0..50 of 100 is cut only there;
    the deviation to a reference trimmed to x 50..100 is measured to the trimmed face."""
    ev = sys.modules[M + ".evaluate"]

    def plane(name, x0, x1, z, trim=None):
        pts = [(x0, 0, z), (x0, 100, z), (x1, 0, z), (x1, 100, z)]
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        if trim:
            ob["sc_trim"] = json.dumps({"loops": [[[trim[0], 0], [trim[1], 0], [trim[1], 1], [trim[0], 1]]]})
        root.rebuild_display(ob)
        return ob
    a = plane("SMOKE_ev_a", 0, 100, 0, trim=(0.0, 0.5))
    dsm = sys.modules[M + ".dynsection"]
    ds = ctx.scene.surfcore_dynsec
    keep = (ds.surfaces, ds.tx, ds.ty, ds.tz, tuple(ds.rotate), ds.number)
    dsm.set_surfaces(ds, [a])
    ds.tx, ds.ty, ds.tz, ds.number = 0.0, 50 * k, 0.0, 1
    ds.rotate = (math.radians(-90), 0.0, 0.0)            # normal +Y: the plane y = 50
    xs = []
    for _n, _k, q in dsm.sections(ds):
        P = np.array(q) / k
        xs.append((round(float(P[:, 0].min()), 3), round(float(P[:, 0].max()), 3)))
    ds.surfaces, ds.tx, ds.ty, ds.tz, ds.rotate, ds.number = keep
    check("Dynamic Section on a plane trimmed to x 0..50 of 100: one section x 0 .. 50",
          len(xs) == 1 and abs(xs[0][0]) < 1e-3 and abs(xs[0][1] - 50) < 1e-3, xs)

    m = plane("SMOKE_ev_m", 0, 40, 5)                  # 5 above, but the reference is trimmed to x 50..100
    ref = plane("SMOKE_ev_ref", 0, 100, 0, trim=(0.5, 1.0))
    d = ev._distances(ev._samples(m), ref) / k
    want = float(np.hypot(50, 5))
    check("Deviation to a reference trimmed to x 50..100: measured to the trimmed face (max 50.249, min 11.18)",
          abs(d.max() - want) < 1e-3 and abs(d.min() - float(np.hypot(10, 5))) < 1e-3, (round(float(d.max()), 4),
                                                                                       round(float(d.min()), 4)))
    pts = ev._samples(a) / k                          # samples of a trimmed surface: inside its trim only
    check("Deviation samples of a trimmed surface lie inside its trim (x <= 50)", float(pts[:, 0].max()) <= 50 + 1e-6,
          float(pts[:, 0].max()))
    for o in (a, m, ref):
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)


def t_diagnostics():
    """Curve to Curve / Curve to Surface / Surface to Surface deviation and Surface / Curve Continuity
    against exact values (lines and planes)."""
    def loc(op, **kw):
        seen = {o.name for o in bpy.data.objects}
        r = op('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
        return r, (json.loads(new[0]["sc_locator"]) if new else None)

    def surf(name, du, xz, y0=0.0, y1=100.0, dz=0.0):
        n = len(xz)
        ku = [0.0] * (du + 1) + [1.0] * (du + 1) if n == du + 1 else None
        pts = [(x * k, y * k, (z + dz) * k) for x, z in xz for y in (y0, y1)]
        S = (du, 1, ku, [0.0, 0.0, 1.0, 1.0], n, 2, pts, None)
        ob = root.create_cage("SMOKE_dg_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob

    def close(d, key, want, tol=1e-3):
        return d is not None and abs(d["value"][key] - want) < tol

    # Curve to Curve: A along x (0..100), B from (0, 5) to (100, 15): max 15/sqrt(1.01); the range starts at x = 0.5
    # where the foot on B leaves B's start (Alias 2027.1 clamps it so, v0.304.0), min 5 sqrt(1.01) there
    a = mk("dg_a", [(0, 0, 0), (100 / 3, 0, 0), (200 / 3, 0, 0), (100, 0, 0)])
    b = mk("dg_b", [(0, 5, 0), (100 / 3, 5 + 10 / 3, 0), (200 / 3, 5 + 20 / 3, 0), (100, 15, 0)])
    pick([a, b])
    r, d = loc(bpy.ops.surfcore.dev_curve_curve)
    check("Curve to Curve: min 5 sqrt(1.01) (range clamped as Alias), max 15/sqrt(1.01) mm", r == {'FINISHED'}
          and close(d, "min", 5.0 * 1.01 ** 0.5)
          and close(d, "max", 15 / 1.01 ** 0.5), d and d["value"])
    # live: B moved 5 mm along y, the locator measured again (min 10 sqrt(1.01), max 20/sqrt(1.01))
    lob = [o for o in bpy.data.objects if "sc_locator" in o and o.name.startswith("curve_curve_deviation")][-1]
    b.location.y += 5 * k
    ctx.view_layer.update()
    sys.modules[M + ".measure"].update_locators(ctx, [b.name])
    d2 = json.loads(lob["sc_locator"])
    b.location.y -= 5 * k
    ctx.view_layer.update()
    sys.modules[M + ".measure"].update_locators(ctx, [b.name])
    d3 = json.loads(lob["sc_locator"])
    check("Curve to Curve live: B moved 5 mm, the locator reads min 10 sqrt(1.01), max 20/sqrt(1.01) mm; moved back, "
          "as before", close(d2, "min", 10.0 * 1.01 ** 0.5) and close(d2, "max", 20 / 1.01 ** 0.5)
          and close(d3, "min", 5.0 * 1.01 ** 0.5)
          and close(d3, "max", 15 / 1.01 ** 0.5), f"{d2['value']} / {d3['value']}")
    pick([a, b])
    r, d = loc(bpy.ops.surfcore.dev_curve_curve, start=0.5)
    check("Curve to Curve, range 0.5..1: min 10/sqrt(1.01) mm", close(d, "min", 10 / 1.01 ** 0.5), d and d["value"])
    b2 = mk("dg_b2", [(0, 5, 30), (100 / 3, 5 + 10 / 3, 30), (200 / 3, 5 + 20 / 3, 30), (100, 15, 30)])
    pick([a, b2])
    r, d = loc(bpy.ops.surfcore.dev_curve_curve, length="PROJECTED", sc_view=(0.0, 0.0, 1.0))
    check("Curve to Curve, Projected along Z: the curve 30 mm above measures as in plan",
          close(d, "min", 5.0) and close(d, "max", 15 / 1.01 ** 0.5), d and d["value"])
    # Curve to Surface: plane z = 0, line from (10, 50, 3) to (90, 50, 13)
    pl = surf("plane", 1, [(0, 0), (100, 0)])
    c = mk("dg_c", [(10, 50, 3), (110 / 3 , 50, 3 + 10 / 3), (190 / 3, 50, 3 + 20 / 3), (90, 50, 13)])
    pick([c, pl])
    r, d = loc(bpy.ops.surfcore.dev_curve_surface)
    check("Curve to Surface: min 3, max 13 mm", close(d, "min", 3.0) and close(d, "max", 13.0), d and d["value"])
    pl["sc_trim"] = json.dumps({"loops": [[[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]]})
    pick([c, pl])
    r, d = loc(bpy.ops.surfcore.dev_curve_surface)
    # as Alias' Min/Max (v0.321.0): the max only over curve points with a foot on the face (x 75: 3 + 65/8); the min
    # also from the face's points (its trim edge x = 25 to the line: 4.875 * 8/sqrt(65) = sqrt(23.4))
    check("Curve to Surface, trimmed to 25..75: max 11.125 over the trim (perpendicular feet), min sqrt(23.4)",
          close(d, "max", 11.125) and close(d, "min", 23.4 ** 0.5), d and d["value"])
    del pl["sc_trim"]
    # Surface to Surface: plane z = 0 to the plane z = 2 + 0.05 x: min 2 (at its edge), max 7/sqrt(1.0025)
    tilt = surf("tilt", 1, [(0, 2), (100, 7)])
    pick([pl, tilt])
    r, d = loc(bpy.ops.surfcore.dev_surface_surface)
    check("Surface to Surface: min 2, max 7/sqrt(1.0025) mm", close(d, "min", 2.0)
          and close(d, "max", 7 / 1.0025 ** 0.5), d and d["value"])
    # Surface Continuity: plane z = 0 (x 0..100) and its neighbours from x = 100
    g2 = surf("g2", 3, [(100, 0), (400 / 3, 0), (500 / 3, 0), (200, 50)])
    g1 = surf("g1", 2, [(100, 0), (150, 0), (200, 50)], y0=0, y1=100)
    g0 = surf("g0", 1, [(100, 0), (200, 50)])
    gap = surf("gap", 1, [(100, 0), (200, 0)], dz=0.1)
    for other, want in ((g2, "G2"), (g1, "G1"), (g0, "G0"), (gap, "gap")):
        pick([pl, other])
        r, d = loc(bpy.ops.surfcore.surface_continuity)
        check(f"Surface Continuity: plane / {other.name[9:]} edge is {want}", r == {'FINISHED'} and d is not None
              and d["lowest"] == want, d and (d["lowest"], d["summary"]))
    pick([pl, g1])
    r, d = loc(bpy.ops.surfcore.surface_continuity, find="G1")
    check("Surface Continuity, Find G1: the G1 edge is all green", d is not None and
          all(c == [0.2, 0.9, 0.3] for _p, c in d["dots"]) and len(d["dots"]) == 7, d and len(d["dots"]))
    # Curve Continuity: collinear lines (G2), a kink (G0)
    l1 = mk("dg_l1", [(0, 300, 0), (100 / 3, 300, 0), (200 / 3, 300, 0), (100, 300, 0)])
    l2 = mk("dg_l2", [(100, 300, 0), (400 / 3, 300, 0), (500 / 3, 300, 0), (200, 300, 0)])
    l3 = mk("dg_l3", [(100, 300, 0), (100, 330, 0), (100, 360, 0), (100, 400, 0)])
    pick([l1, l2])
    r, d = loc(bpy.ops.surfcore.curve_continuity)
    check("Curve Continuity: collinear lines meet G2", d is not None and d["lowest"] == "G2", d and d["summary"])
    pick([l1, l3])
    r, d = loc(bpy.ops.surfcore.curve_continuity)
    check("Curve Continuity: a right-angle corner is G0", d is not None and d["lowest"] == "G0", d and d["summary"])
    # Gap Check (v0.105.0): plane z = 0 up to x 100; a plate from x 100.5 rising 1 in 10; guide along the gap
    tb = surf("gc_b", 1, [(100.5, 0), (200, 9.95)])
    gd = mk("dg_gc", [(100.25, 0, 0), (100.25, 100 / 3, 0), (100.25, 200 / 3, 0), (100.25, 100, 0)])
    pick([gd, pl, tb])
    r, d = loc(bpy.ops.surfcore.gap_check)
    v = d and d["value"]
    ang = float(np.degrees(np.arctan(0.1)))
    check("Gap Check: 10 sections, gap 0.5 mm everywhere, angle 5.711 deg, all above the G0 / G1 tolerances",
          r == {'FINISHED'} and close(d, "min", 0.5) and close(d, "max", 0.5) and abs(v["angle_max"] - ang) < 1e-3
          and v["sections"] == 10 and v["over_g0"] == 10 and v["over_g1"] == 10, v)
    pick([gd, pl, tb])
    r, d = loc(bpy.ops.surfcore.gap_check, num_sections=5, clip=True, clip_start=0.5, tol_g0=1 * k)
    v = d and d["value"]
    check("Gap Check, 5 sections on the clipped half, G0 tolerance 1 mm: none above it", d is not None and
          v["sections"] == 5 and v["over_g0"] == 0 and all(t[0][1] >= 50 * k - 1e-9 for t in d["tags"]), v)


def t_transform_alias():
    """Transform palette as Alias 2027.1 (alias_check/TRANSFORM_2027.md): Center Pivot, typed Rotate / Move /
    Non-p Scale / Scale (ABS and REL), Zero Transforms, Set Local Axes; the curve zt_crv's CVs after each step."""
    from mathutils import Matrix
    cvs = [(10, 20, 30), (52.426407, 62.426407, 30), (66.568542, 133.137085, 30), (137.279221, 147.279221, 50)]
    a = mk("tr_zt", cvs)
    b = mk("tr_two", [(0, 0, 0), (10, 0, 0), (20, 10, 0), (30, 0, 0)])

    def W(o):
        return np.array(ce.world(o)[2]) / k

    def origin(o):
        return np.array(o.matrix_world.translation) / k
    pick([a])
    r = bpy.ops.surfcore.center_pivot('EXEC_DEFAULT')
    ok = r == {'FINISHED'} and np.allclose(origin(a), (66.56854, 90.71068, 35), atol=1e-4) and np.allclose(W(a), cvs, atol=1e-4)
    check("Center Pivot: the pivot at the average of the CVs (Alias 66.56854 90.71068 35), CVs kept", ok, f"{origin(a)}")
    bpy.ops.surfcore.center_pivot('EXEC_DEFAULT', method="CV_BOX")
    ok = np.allclose(origin(a), (73.639611, 83.639611, 40), atol=1e-4) and np.allclose(W(a), cvs, atol=1e-4)
    bpy.ops.surfcore.center_pivot('EXEC_DEFAULT', method="CV_CENTROID")
    check("Center Pivot CV Bounding Box: the CV box centre, CVs kept", ok, f"{origin(a)}")

    def typed(kind, text, obs=(a,)):
        pick(list(obs))
        return bpy.ops.surfcore.type_transform('EXEC_DEFAULT', kind=kind, text=text)
    sc_ = lambda *v: " ".join(repr(x * k) for x in v)
    r = typed("ROTATE", "0 0 90", (a, b))
    want = [(137.27922, 34.142136, 30), (94.852814, 76.568542, 30), (24.142136, 90.710678, 30), (10, 161.421356, 50)]
    ok = r == {'FINISHED'} and np.allclose(W(a), want, atol=1e-4) and np.allclose(origin(b), (0, 0, 0), atol=1e-9)
    check("Typed Rotate ABS 0 0 90: each object about its own pivot, CVs as Alias", ok, f"{W(a).round(4).tolist()}")
    typed("MOVE", sc_(1, 2, 0), (a, b))
    ok = np.allclose(origin(a), (1, 2, 0), atol=1e-6) and np.allclose(origin(b), (1, 2, 0), atol=1e-6)
    typed("SCALE_NP", "2 1 1")
    want = [(71.710678, -111.137085, -5), (29.284271, -26.284271, -5), (-41.426407, 2, -5), (-55.568542, 143.421356, 15)]
    ok = ok and np.allclose(W(a), want, atol=1e-4)
    check("Typed Move ABS (pivots to the point) and Non-p Scale ABS 2 1 1 (own axes): CVs as Alias", ok,
          f"{W(a).round(4).tolist()}")
    typed("SCALE", "3")
    typed("SCALE", "r 2")
    typed("MOVE", "r " + sc_(10, 0, 0))
    typed("ROTATE", "r 0 0 10")
    e = a.matrix_world.to_euler('XYZ')
    ok = (np.allclose(np.array(a.matrix_world.to_scale()), 6, atol=1e-5) and abs(np.degrees(e.z) - 100) < 1e-3
          and np.allclose(origin(a), (11, 2, 0), atol=1e-4))
    mid = (tuple(round(x, 7) for x in a.matrix_world.to_scale()), round(float(np.degrees(e.z)), 6),
           origin(a).round(5).tolist())
    typed("ROTATE", "30 40 50")
    Ma = np.array([[2.9544232590366244, 3.520944533000791, -3.8567256581192355],
                   [-2.740955955514026, 4.817234024876829, 2.2981333293569337],
                   [4.445058341168943, 0.6302427667977117, 3.9804836890136306]])
    ta = np.array([-9.261471879004123, -69.14172076580866, -9.104555596475294])
    loc0 = np.array([(1, 2, 3), (5.242641, 6.242641, 3), (6.656854, 13.313708, 3), (13.727922, 14.727922, 5)])
    want = (loc0 @ Ma + ta) * 10                  # Alias' global matrix (cm, row vectors) on the zeroed CVs
    ok = ok and np.allclose(W(a), want, atol=2e-3)
    check("Typed Scale ABS 3, REL x2, Move REL, Rotate REL +10, Rotate ABS 30 40 50: CVs as Alias' matrix", ok,
          f"{np.abs(W(a) - want).max():.2e} mm; before: scale {mid}")
    before, o0 = W(a), origin(a)
    pick([a])
    r = bpy.ops.surfcore.zero_transforms('EXEC_DEFAULT')
    M = np.array(a.matrix_world)
    ok = (r == {'FINISHED'} and np.allclose(W(a), before, atol=1e-6) and np.allclose(M[:3, :3], np.eye(3), atol=1e-12)
          and np.allclose(origin(a), o0, atol=1e-9))
    check("Zero Transforms: rotation and scale reset, CVs and pivot stay (Alias)", ok, f"{origin(a)} {o0}")
    a.matrix_world = Matrix.LocRotScale(a.matrix_world.translation, Matrix.Rotation(0.5, 3, 'X').to_quaternion(), None)
    ctx.view_layer.update()
    before = W(a)
    R0 = np.array(a.matrix_world.to_3x3())
    pick([a])
    r = bpy.ops.surfcore.set_local_axes('EXEC_DEFAULT', align="INTERACTIVE", angles=(0, 0, 30))
    R1 = np.array(a.matrix_world.to_3x3())
    Rz = np.array(Matrix.Rotation(np.radians(30), 3, 'Z'))
    d1, d2 = float(np.abs(W(a) - before).max()), float(np.abs(R1 - R0 @ Rz).max())
    pick([a])
    bpy.ops.surfcore.set_local_axes('EXEC_DEFAULT', align="WORLD")
    d3, d4 = float(np.abs(W(a) - before).max()), float(np.abs(np.array(a.matrix_world.to_3x3()) - np.eye(3)).max())
    ok = r == {'FINISHED'} and max(d1, d3) < 1e-4 and max(d2, d4) < 1e-6
    check("Set Local Axes Interactive 0 0 30 (axes turn, geometry stays), Reset (world axes)", ok,
          f"CVs {d1:.1e} {d3:.1e} mm, axes {d2:.1e} {d4:.1e}")
    ts = ctx.scene.tool_settings
    was = ts.use_transform_data_origin
    try:
        ts.use_transform_data_origin = True             # Set Pivot on: Move takes the pivot only
        before = W(a)
        r = typed("MOVE", sc_(4, 5, 6))
        ok = r == {'FINISHED'} and np.allclose(origin(a), (4, 5, 6), atol=1e-4) and np.allclose(W(a), before, atol=1e-4)
        o1 = origin(a)
        typed("MOVE", "r " + sc_(1, 0, 0))
        ok = ok and np.allclose(origin(a), o1 + (1, 0, 0), atol=1e-4) and np.allclose(W(a), before, atol=1e-4)
    finally:
        ts.use_transform_data_origin = was
    check("Set Pivot on: typed Move ABS / REL takes the pivot, the CVs stay", ok, f"{origin(a)}")
    for o in (a, b):
        for ch in list(o.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)


def t_line_arc_alias():
    """Line-arc as Alias 2027.1 (alias_check/KEYPOINT_LINES_2027.md): start, then line and arc ends in turn; one
    degree-5 curve, lines of parameter width 1, arcs of 8 C2 pieces over their angle; Alias' knots and CVs."""
    cv = sys.modules[M + ".curves"]
    pts = [(0, 0), (100, 0), (150, 50), (150, 150), (100, 200), (0, 250), (-44.72136, 160.55728),
           (44.72136, 115.83592), (82.892786, 113.122993)]
    res = cv._line_arc([np.array((x * k, y * k, 0.0)) for x, y in pts], np.array((0.0, 0.0, 1.0)), root.sc)
    a1 = [(0.0, 0.0), (20.0, 0.0), (40.0, 0.0), (60.0, 0.0), (80.0, 0.0), (100.0, 0.0), (101.963495, 0.0),
          (103.926976, 0.096693), (105.884161, 0.289459), (109.773376, 0.865901), (113.58715, 1.821682),
          (115.469129, 2.392574), (119.171175, 3.716691), (122.725206, 5.398138), (124.459646, 6.325215),
          (127.832231, 8.346122), (130.989938, 10.688617), (132.510188, 11.936254), (135.423711, 14.576289),
          (138.063746, 17.489812), (139.311383, 19.010062), (141.653878, 22.167769), (143.674785, 25.540354),
          (144.601862, 27.274794), (146.283309, 30.828825), (147.607426, 34.530871), (148.178318, 36.41285),
          (149.134099, 40.226624), (149.710541, 44.115839), (149.903307, 46.073024), (150.0, 48.036505),
          (150.0, 50.0), (150.0, 70.0), (150.0, 90.0), (150.0, 110.0), (150.0, 130.0), (150.0, 150.0)]
    a180 = [(0.0, 250.0), (-3.512402, 251.756201), (-7.19904, 253.162916), (-11.0111, 254.206815),
            (-18.788434, 255.542325), (-26.676936, 255.319938), (-30.598542, 254.825599), (-38.295588, 253.083292),
            (-45.498555, 249.85904), (-48.932407, 247.901587), (-55.376624, 243.346345), (-60.79742, 237.61107),
            (-63.220818, 234.488545), (-67.431327, 227.813964), (-70.244686, 220.440809), (-71.288667, 216.628575),
            (-72.624411, 208.850773), (-72.402074, 200.962255), (-71.907725, 197.040702), (-70.165346, 189.343776),
            (-66.940965, 182.140755), (-64.983472, 178.706867), (-60.428281, 172.262633), (-54.693473, 166.842072),
            (-51.571117, 164.418763), (-48.233762, 162.313481), (-44.721361, 160.55728)]
    q8, q16 = np.pi / 16, np.pi / 8
    want_k = ([0.0] * 6 + [1.0] * 5 + [1 + q8 * i for i in range(1, 8) for _ in range(3)] + [1 + np.pi / 2] * 5
              + [2 + np.pi / 2] * 5 + [2 + np.pi / 2 + q8 * i for i in range(1, 8) for _ in range(3)] + [2 + np.pi] * 5
              + [3 + np.pi] * 5 + [3 + np.pi + q16 * i for i in range(1, 8) for _ in range(3)] + [3 + 2 * np.pi] * 5
              + [4 + 2 * np.pi] * 5 + [4 + 2 * np.pi + np.pi / 32 * i for i in range(1, 8) for _ in range(3)]
              + [4 + 2.25 * np.pi] * 6)
    Q = np.array(res[2])[:, :2] / k
    kn_ok = res[0] == 5 and len(res[1]) == len(want_k) and np.allclose(res[1], want_k, atol=1e-6)
    err = max(float(np.abs(Q[:37] - np.array(a1)).max()), float(np.abs(Q[67:94] - np.array(a180)).max()))
    check("Line-arc as Alias: lines and tangent arcs, degree 5, Alias' knots (125 CVs), CVs as Alias'",
          kn_ok and len(Q) == 125 and err < 1e-2,
          f"knots {kn_ok}, {len(Q)} CVs, CVs within {err:.1e} mm (Surfcore's pieces are exact quintic Hermite "
          f"pieces of the circle; Alias' lie 2e-4 mm off it)")


def t_project_tangent_alias():
    """Project Tangent as Alias 2027.1 with its default handles (alias_check/PROJECT_TANGENT_2027.md): the curve's
    end tangent projected into the surface's tangent plane at the end, its length kept (the next-to-end CV moves)."""
    made = []
    try:
        errs = []
        for nm, deg_u, zx, end_z, want in (("plane", 1, [0, 0], 0.0, (20.790627, 34.387503, 0.0)),
                                           ("bent", 2, [0, 40, 0], 19.2, (24.086013, 32.336636, 16.653762))):
            nu = deg_u + 1
            ku = [0.0] * nu + [1.0] * nu
            pts = [((100 * i / deg_u) * k, (100 * j) * k, zx[i] * k) for i in range(nu) for j in range(2)]
            srf = root.create_cage("SMOKE_pt_" + nm, (deg_u, 1, ku, [0, 0, 1, 1], nu, 2, pts, None), [ctx.collection])
            root.rebuild_display(srf)
            crv = mk("pt_c_" + nm, [(-20, -30, end_z + 30 + 10 * (nm == "bent")), (0, 10, end_z + 40 + 10 * (nm == "bent")),
                                     (25, 40, end_z + 20), (40, 60, end_z)])
            made += [srf, crv]
            pick([crv, srf])
            bpy.ops.surfcore.curve_project_tangent()
            q = np.array(ce.world(crv)[2][2]) / k
            errs.append(round(float(np.abs(q - np.array(want)).max()), 6))
        check("Project Tangent as Alias: tangent into the tangent plane, length kept (plane, bent surface)",
              max(errs) < 1e-3, f"third CV off Alias' by {errs} mm")
    finally:
        for o in made:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)


def t_project_tangent_alias_options():
    """Project Tangent's options against Alias 2027.1 on a doubly curved surface (alias_check/PROJECT_TANGENT_2027.md):
    Scale 1.5, Rotation 30, Tangent Angle 10 / 20 / 45. Alias' frame at the end is about 0.5 deg off the exact one,
    so the tangents are compared by direction (within 1.5 deg) and length."""
    made = []
    try:
        Zt = [[0, 10, 0], [20, 40, 10], [0, 30, 20]]
        kk = [0.0] * 3 + [1.0] * 3
        pts = [((50 * i) * k, (50 * j) * k, Zt[i][j] * k) for i in range(3) for j in range(3)]
        srf = root.create_cage("SMOKE_pta_s", (2, 2, kk, kk, 3, 3, pts, None), [ctx.collection])
        root.rebuild_display(srf)
        made.append(srf)
        E = np.array([40, 60, 17.664])
        alias = {(): (26.037187, 31.191216, 17.489133), (("scale", 1.5),): (19.055781, 16.786824, 17.4017),
                 (("rotation", 30.0),): (41.969024, 28.214963, 20.945936),
                 (("tangent_angle", 10.0),): (27.115973, 31.18323, 12.564314),
                 (("tangent_angle", 20.0),): (28.177277, 32.050827, 7.712655),
                 (("tangent_angle", 45.0),): (30.546376, 37.814372, -3.146558),
                 (("align", "U"),): (8.60802, 60.052055, 11.380874), (("align", "V"),): (39.997959, 91.883247, 14.766536)}
        res = {}
        for opts, want in alias.items():
            crv = mk("pta_c", [(-20, -30, 47.664), (0, 10, 57.664), (25, 40, 37.664), (40, 60, 17.664)])
            made.append(crv)
            pick([crv, srf])
            bpy.ops.surfcore.curve_project_tangent('EXEC_DEFAULT', **dict(opts))
            t = np.array(ce.world(crv)[2])[2] / k - E
            w = np.array(want) - E
            ang = math.degrees(math.acos(min(1.0, float(np.dot(t, w) / np.linalg.norm(t) / np.linalg.norm(w)))))
            res["%s=%s" % opts[0] if opts else "default"] = (round(ang, 3), round(float(np.linalg.norm(t) / np.linalg.norm(w)), 4))
        check("Project Tangent options as Alias on a doubly curved surface: Scale, Rotation, Tangent Angle, Align U / V",
              all(a < 1.5 and abs(r - 1) < 0.006 for a, r in res.values()), res)
    finally:
        for o in made:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)


def t_curve_trim_create_vector():
    """Curve & COS Trim Project with Create Vector (Alias' Retain / Create Vector; not compared in Alias): a curve cut
    by another seen along Z; the projection vector is kept as a construction vector along +Z, and Picked with it
    trims the same."""
    a = mk("ctv_a", [(0, 9950, 0), (100, 9950, 0)], 1)
    b = mk("ctv_b", [(50, 9900, 30), (50, 10000, 30)], 1)
    res = {}
    seen = {o.name for o in bpy.data.objects}
    pick([a, b], {a.name: (20 * k, 9950 * k, 0.0)})
    r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', project=True, vector="Z", create_vector=True)
    vecs = [o for o in bpy.data.objects if o.name not in seen and o.get("sc_construction") == "VECTOR"]
    trims = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
    res["z"] = (r == {'FINISHED'}, len(vecs), [round(float(x), 6) for x in vecs[0].matrix_world.col[2][:3]] if vecs
                else None, [round(float(np.ptp(np.array(ce.world(t)[2])[:, 0])) / k, 3) for t in trims])
    if vecs:
        seen = {o.name for o in bpy.data.objects}
        pick([a, b], {a.name: (20 * k, 9950 * k, 0.0)})
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', project=True, vector="PICKED", picked_vector=vecs[0].name)
        trims = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        res["picked"] = (r == {'FINISHED'}, [round(float(np.ptp(np.array(ce.world(t)[2])[:, 0])) / k, 3) for t in trims])
    z, pk = res["z"], res.get("picked")
    ok = (z[0] and z[1] == 1 and z[2] == [0.0, 0.0, 1.0] and z[3] == [50.0] and pk is not None and pk[0]
          and pk[1] == [50.0])
    check("Curve & COS Trim Create Vector: the projection vector kept (+Z), Picked with it trims the same", ok, res)


def t_project_tangent_crossing():
    """Project Tangent with two intersecting curves as the tangent-plane input (Alias 2027 help; not compared in
    Alias): a curve ending at (0, 9900, 0) mm leaving upward, and two lines crossing there (along X and along
    (0, 1, 1)): its end tangent is laid into their plane (normal (0, -1, 1) / sqrt 2), its length kept; Tangent
    Align U lays it along the first line."""
    y = 9900
    crv = mk("ptc_c", [(0, y, 0), (5, y + 3, 20), (20, y + 10, 40), (40, y + 10, 50)])
    l1 = mk("ptc_l1", [(-30, y, 0), (30, y, 0)], 1)
    l2 = mk("ptc_l2", [(0, y - 30, -30), (0, y + 30, 30)], 1)
    res = {}
    n = np.array([0.0, -1.0, 1.0]) / 2 ** 0.5
    for key, kw in (("normal", {}), ("u", {"align": "U"})):
        before = [tuple(q) for q in ce.world(crv)[2]]
        pick([crv, l1, l2])
        r = bpy.ops.surfcore.curve_project_tangent('EXEC_DEFAULT', **kw)
        P = np.array(ce.world(crv)[2]) / k
        t = P[1] - P[0]
        t0 = (np.array(before[1]) - np.array(before[0])) / k
        res[key] = (r == {'FINISHED'}, round(float(np.dot(t, n)), 6), round(float(np.linalg.norm(t)), 4),
                    round(float(np.linalg.norm(t0)), 4), [round(float(x), 4) for x in t / np.linalg.norm(t)],
                    [round(float(x), 4) for x in P[0]])
        replace = ce.replace_curve
        replace(crv, (3, ce.world(crv)[1], before, None))
    a, u = res["normal"], res["u"]
    ok = (a[0] and abs(a[1]) < 1e-6 and abs(a[2] - a[3]) < 1e-4 and u[0] and abs(abs(u[4][0]) - 1) < 1e-6
          and abs(u[5][1] - y) < 1e-6)
    check("Project Tangent with two intersecting curves: the end tangent in their plane, length kept; Align U "
          "along the first", ok, res)



def t_project_tangent_crossing_alias():
    """Project Tangent with two intersecting curves, Alias 2027.1 (2026-12-13, alias_check/PROJECT_TANGENT_2027.md):
    a cubic ending at (60, -350, 0) on lines along X and Y crossing there. Normal: the tangent projected, length kept;
    Align U: along the first line with the old tangent's sense; Align V: along the second line as it runs."""
    left = [(20, -400, 30), (30, -380, 30), (45, -365, 15), (60, -350, 0)]
    right = [(100, -400, 30), (90, -380, 30), (75, -365, 15), (60, -350, 0)]
    fwd = ([(30, -350, 0), (90, -350, 0)], [(60, -390, 0), (60, -310, 0)])
    rev = ([(90, -350, 0), (30, -350, 0)], [(60, -310, 0), (60, -390, 0)])
    cases = (("left, lines +x / +y", left, fwd, {"NORMAL": (41.62883, -368.37117), "U": (34.01924, -350.0),
                                                 "V": (60.0, -375.98076)}),
             ("left, lines -x / -y", left, rev, {"U": (34.01924, -350.0), "V": (60.0, -324.01924)}),
             ("right, lines -x / -y", right, rev, {"NORMAL": (78.37117, -368.37117), "U": (85.98076, -350.0),
                                                   "V": (60.0, -324.01924)}))
    for label, cvs, (a, b), want in cases:
        made = []
        got = {}
        try:
            crv = mk("ptca_c", cvs)
            l1 = mk("ptca_l1", a, 1)
            l2 = mk("ptca_l2", b, 1)
            made = [crv.name, l1.name, l2.name]
            before = [tuple(q) for q in ce.world(crv)[2]]
            for align in want:
                ce.replace_curve(crv, (3, ce.world(crv)[1], before, None))
                pick([crv, l1, l2])
                bpy.ops.surfcore.curve_project_tangent('EXEC_DEFAULT', align=align)
                P = np.array(ce.world(crv)[2]) / k
                got[align] = tuple(round(float(x), 4) for x in P[2])
        finally:
            for n in made:
                o = bpy.data.objects.get(n)
                if o is not None:
                    for ch in list(o.children):
                        bpy.data.objects.remove(ch)
                    bpy.data.objects.remove(o)
        ok = all(abs(got[al][0] - w[0]) < 1e-3 and abs(got[al][1] - w[1]) < 1e-3 and abs(got[al][2]) < 1e-3
                 for al, w in want.items() if al in got)
        check(f"Project Tangent with two curves as Alias 2027.1 ({label}): the third CV", ok and len(got) == len(want),
              (got, want))



def t_deviation_feet_alias():
    """Curve / Surface to Surface deviation as Alias 2027.1's Min/Max locators (2026-12-13, over the MCP): a plate
    80 x 110 mm 5 mm above a reference plate trimmed to x 50..90 (or a plain plate x 50..90): min = max = 5 (only
    points with a perpendicular foot on the face are measured); a curve 5 mm above: 5 / 5; a plate only over the
    trimmed-away part: no result."""
    dg = sys.modules[M + ".diagnose"]

    def plate(name, x0, x1, z, trim=None):
        pts = [(x0, -410, z), (x0, -300, z), (x1, -410, z), (x1, -300, z)]
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in q) for q in pts], None)
        ob = root.create_cage(name, S, [ctx.collection])
        if trim:
            ob["sc_trim"] = json.dumps({"loops": [[[trim[0], 0], [trim[1], 0], [trim[1], 1], [trim[0], 1]]]})
        root.rebuild_display(ob)
        return ob
    made = []
    res = {}
    try:
        ref = plate("SMOKE_dvf_ref", 10, 90, 0, trim=(0.5, 1.0))      # x 50..90 kept
        small = plate("SMOKE_dvf_small", 50, 90, 0)
        meas = plate("SMOKE_dvf_meas", 10, 90, 5)
        off = plate("SMOKE_dvf_off", 10, 40, 5)
        crv = mk("dvf_crv", [(10, -350, 5), (90, -350, 5)], 1)
        made = [o.name for o in (ref, small, meas, off, crv)]
        ctx.view_layer.update()
        for key, tool, a, b in (("SS trimmed", "SS", meas, ref), ("SS smaller", "SS", meas, small),
                                ("CS trimmed", "CS", crv, ref), ("CS smaller", "CS", crv, small),
                                ("SS off", "SS", off, ref)):
            r = dg.measured(ctx, {"tool": tool, "inputs": [a.name, b.name], "opts": {}})
            if isinstance(r, str):
                res[key] = "none"
            else:
                v = r[0]["value"]
                res[key] = (round(v["min"], 4), round(v["max"], 4))
    finally:
        for n in made:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
    five = (5.0, 5.0)
    check("Deviation Curve / Surface to Surface as Alias 2027.1's Min/Max locators: only points with a perpendicular "
          "foot (5 / 5 over a trimmed or smaller reference; nothing when no point lies over it)",
          res == {"SS trimmed": five, "SS smaller": five, "CS trimmed": five, "CS smaller": five, "SS off": "none"}, res)


def t_project_tangent_options():
    """Project Tangent Adjustment options (named as Alias' window; Curvature compared with Alias 2027.1 below):
    Align U, Reverse, Scale, Rotation, Tangent Angle, and Curvature (the curve's normal curvature at the end equals
    the surface's). Surface z = 80 u (1 - u) along x (x = 100 u), so z = f(x) with f'' = -0.016 / mm."""
    made = []
    try:
        ku = [0.0] * 3 + [1.0] * 3
        pts = [((50 * i) * k, (100 * j) * k, [0, 40, 0][i] * k) for i in range(3) for j in range(2)]
        srf = root.create_cage("SMOKE_pto_s", (2, 1, ku, [0, 0, 1, 1], 3, 2, pts, None), [ctx.collection])
        root.rebuild_display(srf)
        made.append(srf)
        x0 = 40.0
        fp, fpp = 0.8 - 0.016 * x0, -0.016
        nrm = np.array([-fp, 0.0, 1.0]) / math.hypot(fp, 1.0)
        su = np.array([1.0, 0.0, fp]) / math.hypot(1.0, fp)

        def run_opts(**opts):
            crv = mk("pto_c", [(-20, -30, 59.2), (0, 10, 69.2), (25, 40, 39.2), (40, 60, 19.2)])
            made.append(crv)
            pick([crv, srf])
            r = bpy.ops.surfcore.curve_project_tangent('EXEC_DEFAULT', **opts)
            P = np.array(ce.world(crv)[2]) / k
            return r, crv, P

        r0, c0, P0 = run_opts()
        t0 = P0[2] - P0[3]
        L = float(np.linalg.norm(np.array([25 - 40, 40 - 60, 39.2 - 19.2])))
        info, ok = {}, r0 == {'FINISHED'}
        _r, _c, P = run_opts(align="U")
        t = P[2] - P[3]
        info["U"] = (float(np.linalg.norm(np.cross(t / np.linalg.norm(t), su))), float(np.linalg.norm(t) - L))
        ok = ok and info["U"][0] < 1e-6 and abs(info["U"][1]) < 1e-6
        _r, _c, P = run_opts(reverse=True)
        info["reverse"] = float(np.abs((P[2] - P[3]) + t0).max())
        ok = ok and info["reverse"] < 1e-6
        _r, _c, P = run_opts(scale=2.0)
        info["scale"] = float(np.abs((P[2] - P[3]) - 2 * t0).max())
        ok = ok and info["scale"] < 1e-6
        _r, _c, P = run_opts(rotation=90.0)
        t = P[2] - P[3]
        info["rotation"] = (float(np.dot(t, t0) / L ** 2), float(np.dot(t, nrm) / L))
        ok = ok and abs(info["rotation"][0]) < 1e-6 and abs(info["rotation"][1]) < 1e-6
        _r, _c, P = run_opts(tangent_angle=30.0)
        t = P[2] - P[3]
        a30 = math.radians(30.0)                      # as Alias: a right-handed turn of the tangent about U
        want = t0 * math.cos(a30) + np.cross(su, t0) * math.sin(a30) + su * np.dot(su, t0) * (1 - math.cos(a30))
        info["angle"] = float(np.abs(t - want).max())
        ok = ok and info["angle"] < 1e-6
        _r, crv, P = run_opts(control="CURVATURE")
        c = ce.world(crv)
        b = ce._domain(c)[1]
        ev = sc.curve_eval(c, b, 2)
        c1, c2 = np.array(ev[1]) / k, np.array(ev[2]) / k
        t_unit = c1 / np.linalg.norm(c1)
        kn_surface = fpp / math.hypot(1.0, fp) * (np.dot(t_unit, [1.0, 0, 0]) ** 2)   # dx^2 / |t|^2 with |t| = 1
        kn_curve = float(np.dot(nrm, c2) / np.dot(c1, c1))
        info["curvature"] = (round(kn_surface, 8), round(kn_curve, 8),
                             float(np.abs(P[2:] - P0[2:]).max()))                 # end and tangent CV unchanged
        ok = ok and abs(kn_surface - kn_curve) < 1e-7 and info["curvature"][2] < 1e-9 and abs(kn_surface) > 1e-4
        # Alias 2027.1 on this setup (alias_check/PROJECT_TANGENT_2027.md): second CV (10.858938, 9.343943, 8.459311),
        # the same along the normal; Alias adds 1.30 mm sideways (n x t), not modelled
        P1a = np.array([10.858938, 9.343943, 8.459311])
        P1s = np.array(c[2])[1] / k
        info["curvature_alias"] = (round(float(np.dot(P1s - P1a, nrm)), 6), round(float(np.linalg.norm(P1s - P1a)), 3))
        ok = ok and abs(info["curvature_alias"][0]) < 1e-3 and info["curvature_alias"][1] < 1.4
        check("Project Tangent options: Align U, Reverse, Scale, Rotation, Tangent Angle, Curvature (G2 to the surface)",
              ok, info)
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_fit_curve_history():
    """Fit Curve on one curve as Alias' defaults: a new fit_curve, degree 3, 1 span, on the source's parameter range
    (Alias: knots 0 3 for its 3-span test curve), Create History on: moving the source refits."""
    made = []
    try:
        A = mk("fit_src", [(620, 420, 0), (680, 500, 0), (740, 420, 0), (800, 500, 0), (860, 420, 0), (900, 480, 0)])
        made.append(A)
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.curve_fit('EXEC_DEFAULT')
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += [o for o in bpy.data.objects if o.name not in seen]      # the fit and its deviation locator
        ok = r == {'FINISHED'} and len(new) == 1 and new[0].name.startswith("fit_curve")
        info = [r, [o.name for o in new]]
        if ok:
            F = new[0]
            d, kn, P, _w = ce.world(F)
            ok = d == 3 and len(P) == 4 and abs(ce._domain(ce.world(F))[1] - ce._domain(ce.world(A))[1]) < 1e-12
            info.append((d, len(P), ce._domain(ce.world(F)), ce._domain(ce.world(A))))
            p0 = np.array(P[0]) / k
            A.location.z += 7 * k
            ctx.view_layer.update()
            p1 = np.array(ce.world(F)[2][0]) / k
            info.append(list(np.round(p1 - p0, 6)))
            ok = ok and np.abs(p1 - p0 - np.array([0, 0, 7])).max() < 1e-6
        check("Fit Curve as Alias: fit_curve on the source's range, history follows the source (+7 mm)", ok, info)
    finally:
        names = []
        for o in made:
            try:
                names.append(o.name)
            except ReferenceError:
                pass
        for n in names:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_text_font():
    """Text (Curves palette): the outlines of "HI" as closed cubic curves (two outlines), in Blender's font and in an
    installed font picked in the Font option (Arial: other outlines, a different width)."""
    se = sys.modules[M + ".surfedit"]
    made = []

    def run(**kw):
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.text('EXEC_DEFAULT', text="HI", **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made.extend(o.name for o in new)
        P = np.concatenate([np.array(ce.world(o)[2]) for o in new]) / k if new else np.zeros((0, 3))
        closed = all(np.allclose(ce.world(o)[2][0], ce.world(o)[2][-1]) and ce.world(o)[0] == 3 for o in new)
        return r, len(new), (P.max(0) - P.min(0)) if len(P) else None, closed
    try:
        r0, n0, ext0, c0 = run()
        info = [r0, n0, None if ext0 is None else np.round(ext0, 3).tolist(), c0]
        ok = r0 == {'FINISHED'} and n0 == 2 and c0 and 4.0 < ext0[1] < 10.0
        if se.font_path("arial.ttf") is not None:
            r1, n1, ext1, c1 = run(font="arial.ttf")
            info += [r1, n1, None if ext1 is None else np.round(ext1, 3).tolist(), c1]
            ok = ok and r1 == {'FINISHED'} and n1 == 2 and c1 and abs(ext1[0] - ext0[0]) > 0.05
        else:
            info.append("arial.ttf not installed: font choice not checked")
        check("Text: the outlines as closed cubic curves in Blender's font and in an installed font (Font option)",
              ok, info)
    finally:
        for n in made:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_fit_curve_options():
    """Fit Curve's control window as Alias (help: Curve Name, Curvature locator off, Deviation locator on, Degree,
    Spans, Create History; arrow manipulators at the ends fit a part of the target): Start 0.25 / End 0.75 fit the
    middle half of the source (ends on the source there, knots over that part's parameters 0.75 .. 2.25), a live
    deviation locator shows the largest distance (max only), Curvature adds a comb locator on the fit, the name is
    taken; moving the source refits and the locator follows."""
    made = []
    LK = sys.modules[M + ".diagnose"].LOC_KEY
    try:
        A = mk("fit_src2", [(620, 420, 0), (680, 500, 0), (740, 420, 0), (800, 500, 0), (860, 420, 0), (900, 480, 0)])
        made.append(A)
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.curve_fit('EXEC_DEFAULT', start=0.25, end=0.75, curvature=True, curve_name="SMOKE_fitpart")
        new = [o for o in bpy.data.objects if o.name not in seen]
        made += new
        fits = [o for o in new if "sc_curve" in o]
        locs = {json.loads(o[LK])["kind"]: o for o in new if LK in o}
        ok = r == {'FINISHED'} and len(fits) == 1 and fits[0].name.startswith("SMOKE_fitpart") and \
            set(locs) == {"DEVIATION", "CURVATURE"}
        info = [r, [o.name for o in new]]
        if ok:
            F = fits[0]
            Fw, Aw = ce.world(F), ce.world(A)
            dom = ce._domain(Fw)
            e0 = np.array(sc.curve_eval(Aw, 0.75, 0)[0]) / k
            e1 = np.array(sc.curve_eval(Aw, 2.25, 0)[0]) / k
            P = np.array(Fw[2]) / k
            ends = max(np.abs(P[0] - e0).max(), np.abs(P[-1] - e1).max())
            dv = json.loads(locs["DEVIATION"][LK])
            mx = dv["value"]["max"]
            # the largest distance from the source's middle half to the fit, measured here independently
            us = np.linspace(0.75, 2.25, 301)
            far = max(float(np.linalg.norm(np.array(sc.curve_closest(Fw, tuple(sc.curve_eval(Aw, float(u), 0)[0]))[1])
                                           - np.array(sc.curve_eval(Aw, float(u), 0)[0]))) for u in us) / k
            ok = abs(dom[0] - 0.75) < 1e-12 and abs(dom[1] - 2.25) < 1e-12 and ends < 1e-6 and \
                abs(mx - far) < 0.01 and "min" not in dv.get("label", "").lower()
            info += [dom, round(float(ends), 9), round(mx, 4), round(far, 4)]
            if ok:
                A.location.z += 7 * k
                ctx.view_layer.update()
                dv2 = json.loads(locs["DEVIATION"][LK])
                p_fit = np.array(ce.world(F)[2][0]) / k
                moved = abs(p_fit[2] - 7.0) < 1e-6 and abs(dv2["value"]["max"] - mx) < 1e-4 and \
                    abs(dv2["pts"][0][2] / k - 7.0) < 1e-6
                ok = ok and moved
                info.append(("follows", moved, round(dv2["value"]["max"], 4)))
        check("Fit Curve options as Alias: Start/End fit the middle half (ends on the source, knots 0.75 .. 2.25), the "
              "Deviation locator's max equals the largest distance, Curvature comb, Curve Name; history moves both",
              ok, info)
    finally:
        names = []
        for o in made:
            try:
                names.append(o.name)
            except ReferenceError:
                pass
        for n in names:
            o = bpy.data.objects.get(n)
            if o is not None:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


G2_OFFSET_BLENDS = {'10': [[100.0, -5.0], [100.174975, -5.0], [100.34995, -5.0], [100.523608, -4.984807], [100.695924, -4.954423], [100.868241, -4.924039]], '20': [[100.0, -5.0], [100.352573, -5.0], [100.705145, -5.0], [101.047481, -4.939637], [101.378791, -4.81905], [101.710101, -4.698463]], '30': [[100.0, -5.0], [100.535276, -5.0], [101.070552, -5.0], [101.572874, -4.865403], [102.036437, -4.597765], [102.5, -4.330127]], '45': [[100.0, -5.0], [100.823627, -5.0], [101.647254, -5.0], [102.37075, -4.700318], [102.953142, -4.117926], [103.535534, -3.535534]], '60': [[100.0, -5.0], [101.133975, -5.0], [102.267949, -5.0], [103.196152, -4.464102], [103.76314, -3.482051], [104.330127, -2.5]], '75': [[100.0, -5.0], [101.46912, -5.0], [102.93824, -5.0], [104.069157, -4.132217], [104.449393, -2.713156], [104.829629, -1.294095]], '90': [[100.0, -5.0], [101.828427, -5.0], [103.656854, -5.0], [105.0, -3.656854], [105.0, -1.828427], [105.0, 0.0]], '105': [[100.0, -5.0], [102.207488, -5.0], [104.414975, -5.0], [105.972309, -2.970443], [105.400969, -0.838174], [104.829629, 1.294095]], '120': [[100.0, -5.0], [102.598076, -5.0], [105.196152, -5.0], [106.928203, -2.0], [105.629165, 0.25], [104.330127, 2.5]], '135': [[100.0, -5.0], [102.988411, -5.0], [105.976823, -5.0], [107.761786, -0.690718], [105.64866, 1.422408], [103.535534, 3.535534]], '150': [[100.0, -5.0], [103.363703, -5.0], [106.727407, -5.0], [108.326105, 0.966424], [105.413053, 2.648275], [102.5, 4.330127]], '160': [[100.0, -5.0], [103.597211, -5.0], [107.194422, -5.0], [108.470646, 2.237826], [105.090373, 3.468145], [101.710101, 4.698463]], '170': [[100.0, -5.0], [103.811131, -5.0], [107.622261, -5.0], [108.374703, 3.600447], [104.621472, 4.262243], [100.868241, 4.924039]]}
G2_CURVED = [[101.436739, -4.789131], [102.790562, -4.361614], [104.131817, -3.896167], [105.0, -2.859792], [105.0, -1.429896], [105.0, 0.0]]


OFFSET_LOOPS = {"curve_a":[[0,10],[10,-10],[15,-10],[25,10]],"curve_b":[[0,10],[8,-10],[16,-8],[25,12]],"a5_off":{"knots":[0.31605,0.3307,0.64675],"cvs":[[[4.4721,12.2361],[7.6186,6.0285],[10.3054,1.3997],[12.6652,-0.0198]],[[12.6652,-0.0198],[12.5545,0.0073],[12.4455,0.0073],[12.3348,-0.0198]],[[12.3348,-0.0198],[14.6946,1.3997],[17.3814,6.0285],[20.5279,12.2361]]]},"a8_off":{"knots":[0.26129,0.39743,0.65873],"cvs":[[[7.1554,13.5777],[9.7555,8.4349],[12.0471,4.3744],[14.0431,2.6351]],[[14.0431,2.6351],[12.9942,3.1372],[12.0058,3.1372],[10.9569,2.6351]],[[10.9569,2.6351],[12.9529,4.3744],[15.2445,8.4349],[17.8446,13.5777]]]},"a8_cut":{"knots":[0.19628,0.39256],"cvs":[[[7.1554,13.5777],[9.1175,9.6599],[10.8799,6.5145],[12.5,4.3435]],[[12.5,4.3435],[14.1201,6.5145],[15.8825,9.6599],[17.8446,13.5777]]]},"a65_cut":{"knots":[0.25125,0.5025],"cvs":[[[5.8138,12.9069],[8.3241,7.9078],[10.5146,4.1038],[12.5,2.0131]],[[12.5,2.0131],[14.4854,4.1038],[16.6759,7.9078],[19.1862,12.9069]]]},"b715_cut":{"cvs":[[[6.6386,12.6554],[8.2898,8.5502],[9.9408,5.362],[11.6019,3.543]],[[11.6019,3.543],[13.8188,5.6587],[16.1163,9.7131],[18.4798,14.9341]]]},"cut_on_pieces":{"a":{"5":3,"6":3,"6.3":3,"6.35":3,"6.4":2,"6.5":2,"7":2,"8":2},"b":{"6":3,"6.5":3,"7":3,"7.08":3,"7.12":2,"7.15":2}}}


def t_offset_loops_alias():
    """Curve & COS Offset of a tight U (radius 4.2 mm) as Alias 2027.1 (alias_check/offset_loops_2027.json): split at
    the cusps into 3 curves (Cut Curve Loops off, Alias default), Alias' CVs and chained knots; Cut Curve Loops on: 2
    curves cut at the exact self-crossing; small loops are not cut (fitted threshold), on two curves."""
    D = OFFSET_LOOPS
    Z = (0.0, 0.0, 1.0)
    C = {key: sc.curve_from_cvs([(x * k, y * k, 0.0) for x, y in D["curve_" + key]], 3, "uniform") for key in "ab"}

    def err(res, want):
        if len(res) != len(want["cvs"]):
            return 1e9
        e = max(float(np.abs(np.array(r[0][2])[:, :2] / k - np.array(W)).max()) for r, W in zip(res, want["cvs"]))
        if "knots" in want:                      # Alias' knots: cm on a curve with parameters 0 .. 1
            e = max(e, max(abs(r[0][1][-1] - w) for r, w in zip(res, want["knots"])) * 10)
        return e

    info, ok = [], True
    for key, dist, cut, want in (("a", 5, False, D["a5_off"]), ("a", 8, False, D["a8_off"]),
                                 ("a", 8, True, D["a8_cut"]), ("a", 6.5, True, D["a65_cut"]),
                                 ("b", 7.15, True, D["b715_cut"])):
        res = ce.offset_curve_pieces(C[key], dist * k, Z, 0.1 * k, cut_loops=cut)
        e = err(res, want)
        info.append((key, dist, cut, len(res), round(e, 5)))
        ok = ok and e < 2e-3
    check("Curve Offset past the radius as Alias 2027.1: split at the cusps (3 curves), Cut Curve Loops cut at the "
          "self-crossing (2 curves), Alias' CVs (and knots x 10) within 0.002", ok, info)
    bad = []
    for key in "ab":
        for ds, n in D["cut_on_pieces"][key].items():
            m = len(ce.offset_pieces(C[key], float(ds) * k, Z, True))
            if m != n:
                bad.append((key, ds, m, n))
    check("Cut Curve Loops: Alias 2027.1's pieces at 14 distances on two curves (small loops are not cut)", not bad,
          bad or "all")
    ob = ce.new_curve(ctx, "SMOKE_oloop", C["a"])
    made = [ob]
    try:
        pick([ob])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=8 * k, sc_view=Z)
        made += [o for o in bpy.data.objects if o.name not in seen]
        new = [o for o in made[1:] if "sc_curve" in o]
        new.sort(key=lambda o: json.loads(o["sc_build"])["piece"])
        e1 = err([(ce.world(o), "") for o in new], D["a8_off"])
        check("Curve & COS Offset (operator): 3 offset curves at the cusps, Alias' CVs", r == {'FINISHED'}
              and len(new) == 3 and e1 < 2e-3, (r, len(new), round(e1, 5)))
    finally:
        for o in made:
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


OFFSET_KEEP = {"inputs":"kc_a: x 0 / 16.667 / 33.333 / 50, z 0 / 10 / 15 / 15; kc_b: x 50 / 66.667 / 83.333 / 100, z 15 / 15 / 5 / 0; rows y 0 / 20 / 40 / 60 with z scaled by 1.0 / 1.2 / 1.5 / 1.3 (bicubic, one span)","off_b":[[[50.0,-0.7417,19.94468],[50.0,19.42689,22.97575],[50.0,39.92857,27.57015],[50.0,60.7417,24.44468]],[[66.71799,-0.72557,20.17311],[67.05333,19.47497,23.24773],[67.6912,39.95967,27.77031],[67.25692,60.70311,24.68923]],[[84.06069,-0.25808,10.20588],[84.45882,20.09723,11.1985],[84.81825,40.25415,12.51178],[84.55614,60.23935,11.61343]],[[101.43674,0.0,4.78913],[101.71275,20.42033,4.70892],[102.05353,40.40069,4.5616],[101.81673,60.0,4.65827]]],"off_a":[[[-2.57248,0.0,4.28746],[-2.97661,20.52357,4.04812],[-3.35105,40.49583,3.71519],[-3.07516,60.0,3.94251]],[[15.13006,-0.44286,14.89968],[14.75129,19.97635,16.90027],[14.29342,40.25242,19.57984],[14.61571,60.40452,17.73899]],[[32.63581,-0.74751,19.93635],[32.45223,19.51981,22.99545],[32.05188,40.02618,27.55424],[32.32291,60.74816,24.43723]],[[50.0,-0.7417,19.94468],[50.0,19.52902,23.00071],[50.0,40.02975,27.5646],[50.0,60.7417,24.44468]]],"keep_b_row1":[[66.71874,-0.70946,20.06613],[67.05426,19.49838,23.12575],[67.69183,39.97003,27.66707],[67.25773,60.68602,24.5756]],"keep_a_row2":[[32.63659,-0.73078,19.82523],[32.45319,19.54385,22.86964],[32.05253,40.03673,27.44967],[32.32374,60.73066,24.32083]]}


def t_surface_offset_keep_alias():
    """Surface Offset Keep Continuity G1 as Alias 2027.1 (alias_check/offset_keep_continuity_2027.json): two bicubic
    patches tangent along x = 50, offset 5 mm together: without the option the offsets are Alias' (kink 0.75 deg); with
    it the rows next to the shared edge move as Alias' (corners exact, between them within 0.006 mm)."""
    D = OFFSET_KEEP
    sj = [1.0, 1.2, 1.5, 1.3]

    def patch(name, xs, zs):
        P = [(xs[i] * k, (ys + 9000) * k, zs[i] * sj[j] * k) for i in range(4) for j, ys in enumerate((0, 20, 40, 60))]
        ob = root.create_cage(name, (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, P, None),
                              [ctx.collection])
        root.rebuild_display(ob)
        return ob

    A = patch("SMOKE_kc_a", (0, 50 / 3, 100 / 3, 50), (0, 10, 15, 15))
    B = patch("SMOKE_kc_b", (50, 200 / 3, 250 / 3, 100), (15, 15, 5, 0))
    made = [A, B]
    try:
        res = {}
        for keep in (False, True):
            pick([A, B])
            seen = {o.name for o in bpy.data.objects}
            r = bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=5 * k, keep_continuity=keep)
            new = [o for o in bpy.data.objects if o.name not in seen]
            made += new
            offs = {json.loads(o["sc_build"])["surfaces"][0]: o for o in new if "sc_build" in o}
            res[keep] = (r, {n: np.array(st.surface_world(o.name)[6]).reshape(4, 4, 3) / k - [0, 9000, 0]
                             for n, o in offs.items()})
        r0, g0 = res[False]
        r1, g1 = res[True]
        e0 = max(float(np.abs(g0[A.name] - np.array(D["off_a"])).max()), float(np.abs(g0[B.name] - np.array(D["off_b"])).max()))
        ea = np.abs(g1[A.name][2] - np.array(D["keep_a_row2"])).max(axis=1)
        eb = np.abs(g1[B.name][1] - np.array(D["keep_b_row1"])).max(axis=1)
        rest = max(float(np.abs(np.delete(g1[A.name], 2, axis=0) - np.delete(np.array(D["off_a"]), 2, axis=0)).max()),
                   float(np.abs(np.delete(g1[B.name], 1, axis=0) - np.delete(np.array(D["off_b"]), 1, axis=0)).max()))
        corners = max(ea[0], ea[3], eb[0], eb[3])
        check("Surface Offset Keep Continuity G1 as Alias 2027.1: the rows next to the shared edge move (corners within "
              "1e-4, between them 0.006 mm), the rest unchanged", r0 == r1 == {'FINISHED'} and e0 < 2e-4 and
              rest < 2e-4 and corners < 1e-4 and max(ea.max(), eb.max()) < 6e-3,
              (round(e0, 6), round(rest, 6), round(float(corners), 6), round(float(max(ea.max(), eb.max())), 5)))
    finally:
        for o in made:
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


def t_offset_min_degree_alias():
    """Curve & COS Offset, Explicit with Degree Min as Alias 2027.1 (alias_check/OFFSET_2027.md): the original's degree,
    raised to Min when lower; 1 span, 5 mm."""
    Z = (0.0, 0.0, 1.0)
    cub = sc.curve_from_cvs([(x * k, y * k, 0.0) for x, y in ((0, 0), (20, 30), (40, -20), (60, 25), (80, -10), (100, 0))],
                            3, "uniform")
    par = (2, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0], [(0.0, -40 * k, 0.0), (50 * k, -10 * k, 0.0), (100 * k, -40 * k, 0.0)], None)
    info, ok = [], True
    for crv, mn, want_deg, want in ((cub, 2, 3, [(-4.1603, 2.7735), (57.7214, 18.744), (42.9814, 6.1804), (97.7639, 4.4721)]),
                                    (cub, 1, 3, None), (cub, 5, 5, [(-4.1603, 2.7735), (33.8713, 77.4163),
                                                                     (43.2456, -105.4827), (57.9385, 101.6122),
                                                                     (62.5601, -19.5518), (97.7639, 4.4721)]),
                                    (par, 1, 2, None),
                                    (par, 3, 3, [(-2.5725, -35.7125), (32.4779, -14.7501), (67.5221, -14.7501),
                                                 (102.5725, -35.7125)])):
        r, _n = ce.offset_curve(crv, 5 * k, Z, 0.1 * k, "EXPLICIT", -mn, 1)
        e = 0.0
        if want is not None:
            P = np.array(r[2])[:, :2] / k
            e = float(np.abs(P - np.array(want)).max()) if P.shape == np.array(want).shape else 1e9
        info.append((crv[0], mn, r[0], round(e, 4)))
        ok = ok and r[0] == want_deg and e < 0.03
    check("Curve & COS Offset Explicit, Degree Min as Alias 2027.1: the original's degree raised to Min (Alias' CVs "
          "within 0.03 mm; degree 5 sampled with 10 points per span as Alias)", ok, info)


SOFF_MINUV = {"minuv5":[[[-2.8573,-1.5239,3.8097],[-2.9641,11.1305,8.7929],[-3.0322,23.7321,11.2228],[-3.0322,36.2679,11.2228],[-2.9641,48.8695,8.7929],[-2.8573,61.5239,3.8097]],[[18.3389,-1.7182,19.652],[18.2365,10.9947,24.6848],[18.1682,23.6803,27.1488],[18.1682,36.3197,27.1488],[18.2365,49.0053,24.6848],[18.3389,61.7182,19.652]],[[39.5417,-1.9584,27.2242],[39.4473,10.8082,32.3644],[39.3658,23.5934,34.9295],[39.3658,36.4066,34.9295],[39.4473,49.1918,32.3644],[39.5417,61.9584,27.2242]],[[60.4583,-1.9584,27.2242],[60.5527,10.8082,32.3644],[60.6342,23.5934,34.9295],[60.6342,36.4066,34.9295],[60.5527,49.1918,32.3644],[60.4583,61.9584,27.2242]],[[81.6611,-1.7182,19.652],[81.7635,10.9947,24.6848],[81.8318,23.6803,27.1488],[81.8318,36.3197,27.1488],[81.7635,49.0053,24.6848],[81.6611,61.7182,19.652]],[[102.8573,-1.5239,3.8097],[102.9641,11.1305,8.7929],[103.0322,23.7321,11.2228],[103.0322,36.2679,11.2228],[102.9641,48.8695,8.7929],[102.8573,61.5239,3.8097]]]}


def t_surface_offset_min_uv_alias():
    """Surface Offset Explicit, Min UV as Alias 2027.1: a bicubic patch (x 0 / 33.3 / 66.7 / 100, z 0 / 25 / 25 / 0,
    + 8 on the two middle rows, y 0 .. 60), 5 mm, 1 x 1 span: Min 2 keeps 3 x 3, Min 5 gives 5 x 5 with Alias' CVs."""
    xs = [0, 100 / 3, 200 / 3, 100]; zs = [0, 25, 25, 0]; ys = [0, 20, 40, 60]
    P = [(xs[i] * k, ys[j] * k, (zs[i] + (8 if j in (1, 2) else 0)) * k) for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, P, None)
    r2 = st.surface_offset_fit(S, 5 * k, 0.1 * k, mode="EXPLICIT", explicit=[-2, -2, 1, 1])[0]
    r5 = st.surface_offset_fit(S, 5 * k, 0.1 * k, mode="EXPLICIT", explicit=[-5, -5, 1, 1])[0]
    Q = np.array(r5[6]).reshape(r5[4], r5[5], 3) / k
    W = np.array(SOFF_MINUV["minuv5"])
    e = float(np.abs(Q - W).max()) if Q.shape == W.shape else 1e9
    check("Surface Offset Explicit Min UV as Alias 2027.1: Min 2 keeps the bicubic's 3 x 3, Min 5 gives 5 x 5 (Alias' "
          "CVs within 0.001 mm)", r2[:2] == (3, 3) and r5[:2] == (5, 5) and e < 1e-3, (r2[:2], r5[:2], round(e, 5)))


SOFF_MAXUV = {"surface_cvs":[[[0,0,0],[0,20,30],[0,40,30],[0,60,0]],[[33.3333,0,70],[33.3333,20,100],[33.3333,40,100],[33.3333,60,70]],[[66.6667,0,70],[66.6667,20,100],[66.6667,40,100],[66.6667,60,70]],[[100,0,0],[100,20,30],[100,40,30],[100,60,0]]],"max2":[[[-3.793806,-2.709859,1.806572],[-4.217895,9.385367,18.540148],[-4.818336,30.0,30.771866],[-4.217895,50.614633,18.540148],[-3.793806,62.709859,1.806572]],[[15.385021,-3.2473,40.273037],[14.685291,9.039983,57.168785],[12.606714,30.0,68.77616],[14.685291,50.960017,57.168785],[15.385021,63.2473,40.273037]],[[50.0,-5.087912,70.465563],[50.0,5.46347,87.813255],[50.0,30.0,106.295883],[50.0,54.53653,87.813255],[50.0,65.087912,70.465563]],[[84.614979,-3.2473,40.273037],[85.314709,9.039983,57.168785],[87.393286,30.0,68.77616],[85.314709,50.960017,57.168785],[84.614979,63.2473,40.273037]],[[103.793806,-2.709859,1.806572],[104.217895,9.385367,18.540148],[104.818336,30.0,30.771866],[104.217895,50.614633,18.540148],[103.793806,62.709859,1.806572]]]}


def t_surface_offset_max_uv_alias():
    """Surface Offset Explicit Max UV as Alias 2027.1 (alias_check/offset_maxuv_2027.json): Automatic capped at
    Max spans; Max 2 on a strongly curved bicubic patch: 2 x 2, breaks at 0.5, Alias' 25 CVs; Max 1: 1 x 1."""
    d = SOFF_MAXUV
    P = [tuple(c * k for c in p) for row in d["surface_cvs"] for p in row]
    S = (3, 3, [0.0] * 4 + [1.0] * 4, [0.0] * 4 + [1.0] * 4, 4, 4, P, None)
    r, sp, _dev = st.surface_offset_fit(S, 5 * k, 0.1 * k, mode="EXPLICIT", explicit=(3, 3, -2, -2))
    Q = np.array(r[6]).reshape(r[4], r[5], 3) / k
    A = np.array(d["max2"])
    e = float(np.abs(Q - A).max()) if Q.shape == A.shape else 1e9
    r1, sp1, _d1 = st.surface_offset_fit(S, 5 * k, 0.1 * k, mode="EXPLICIT", explicit=(3, 3, -1, -1))
    check("Surface Offset Explicit Max UV as Alias 2027.1: Max 2 gives 2 x 2 with Alias' CVs (within 0.002 mm), "
          "Max 1 gives 1 x 1", sp == (2, 2) and e < 2e-3 and sp1 == (1, 1), (sp, round(e, 5), sp1))


def t_offset_keep_curves_alias():
    """Curve & COS Offset Keep Continuity as Alias 2027.1: two cubics meeting tangent at (50, 15), 5 mm: the offsets'
    CVs next to the joint move 0.0378 mm along the normal, the offsets become tangent (Alias' CVs)."""
    Z = (0.0, 0.0, 1.0)
    A = sc.curve_from_cvs([(x * k, y * k, 0.0) for x, y in ((0, 0), (20, 25), (40, 20), (50, 15))], 3, "uniform")
    B = sc.curve_from_cvs([(x * k, y * k, 0.0) for x, y in ((50, 15), (70, 5), (85, 20), (100, 0))], 3, "uniform")
    want = {False: ([(-3.90434, 3.12348), (18.60691, 30.91669), (40.95419, 24.95611), (52.23607, 19.47214)],
                    [(52.23607, 19.47214), (59.92007, 15.66638), (78.43086, 16.68464), (94.00926, 16.10727), (104.0, 3.0)]),
            True: ([(-3.90434, 3.12348), (18.60691, 30.91669), (40.9708, 24.99001), (52.23607, 19.47214)],
                   [(52.23607, 19.47214), (59.93668, 15.70028), (78.43086, 16.68464), (94.00926, 16.10727), (104.0, 3.0)])}
    r = ce.offset_chain([A, B], 5 * k, Z, 0.1 * k)
    e0 = float(np.abs(np.array(r[0][0][2])[:, :2] / k - np.array(want[False][0])).max()) if len(r) == 2 else 1e9

    def crv(pts, kn):
        return (3, kn, [(x * k, y * k, 0.0) for x, y in pts], None)

    Ao = crv(want[False][0], [0.0] * 4 + [0.37478] * 4)
    Bo = crv(want[False][1], [0.37478] * 4 + [0.63046] + [1.07262] * 4)
    A2, B2 = ce._keep_joint(Ao, Bo, None, (A, B), Z, 1e-6 * k)
    e1 = max(float(np.abs(np.array(A2[2])[:, :2] / k - np.array(want[True][0])).max()),
             float(np.abs(np.array(B2[2])[:, :2] / k - np.array(want[True][1])).max()))
    check("Curve & COS Offset Keep Continuity as Alias 2027.1: on Alias' own offsets the CVs next to the tangent joint "
          "move as Alias' (within 0.0005 mm); the one-span offset as Alias'", e0 < 2e-3 and e1 < 5e-4,
          (round(e0, 5), round(e1, 6)))


def t_surface_offset_wall_alias():
    """Surface Offset Create Wall as Alias 2027.1 (2026-12-09): a bicubic patch x 0 / 33.3 / 66.7 / 100, z 0 / 25 / 25 / 0,
    y 0 .. 60 mm, offset 5 mm (Automatic): the offset and four ruled walls, degree 3 x 1, the edge's knots, V range the
    mean CV distance in cm (0.52262 along the curved edges, 0.5 along the straight ones)."""
    pts = [(x * k, (y + 9000) * k, z * k) for x, z in ((0, 0), (100 / 3, 25), (200 / 3, 25), (100, 0))
           for y in (0, 20, 40, 60)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    ob = root.create_cage("SMOKE_owall", S, [ctx.collection])
    root.rebuild_display(ob)
    made = [ob]
    try:
        pick([ob])
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.surface_offset('EXEC_DEFAULT', distance=5 * k, create_wall=True)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]
        made += [o for o in bpy.data.objects if o.name not in seen]
        walls = [o for o in new if json.loads(o.get("sc_build", "{}")).get("tool") == "OFFSETWALL"]
        info, ok = [], r == {'FINISHED'} and len(new) == 5 and len(walls) == 4
        want = {"V1": ([(0, 60, 0), (33.33333, 60, 25), (66.66667, 60, 25), (100, 60, 0)],
                       [(-3, 60, 4), (32.33752, 60, 30.36068), (67.66248, 60, 30.36068), (103, 60, 4)], 0.52262),
                "U0": ([(0, 0, 0), (0, 20, 0), (0, 40, 0), (0, 60, 0)], [(-3, 0, 4), (-3, 20, 4), (-3, 40, 4), (-3, 60, 4)],
                       0.5)}
        for w in walls:
            e = json.loads(w["sc_build"])["edge"]
            if e not in want:
                continue
            Sw = st.surface_world(w.name)
            P = np.array(Sw[6]) / k - [0, 9000, 0]
            A, B, L = want[e]
            err = float(np.abs(P[0::2] - np.array(A)).max() + np.abs(P[1::2] - np.array(B)).max())
            lerr = abs(Sw[3][-1] - Sw[3][0] - L)
            info.append((e, Sw[0], Sw[1], round(err, 5), round(lerr, 5)))
            ok = ok and Sw[0] == 3 and Sw[1] == 1 and err < 2e-4 and lerr < 1e-4
        check("Surface Offset Create Wall as Alias 2027.1: the offset and four ruled walls (degree 3 x 1, Alias' CVs, "
              "V range the mean CV distance in cm)", ok and len(info) == 2, (r, len(new), info))
    finally:
        for o in made:
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


def t_offset_chain_alias():
    """Curve & COS Offset of two connected curves as Alias 2027.1 (alias_check/offset_chain_2027.json): an L of two
    straight cubics (0,0)-(100,0) and (100,0)-(100,80), 5 mm: inside the corner both trimmed at (95, 5); outside a G1
    blend (100,-5) (103.047379,-5) (105,-3.047379) (105,0); Blend off: both extended to (105,-5); the blend's tangent
    lengths at 10 .. 170 degrees; a curved first curve; Attach: one curve through the three pieces."""
    data = {'inside_90': {'a': [[0, 5], [31.666657, 5], [63.333314, 5], [94.999972, 5]], 'b': [[95, 5.000017], [95, 30.000011], [95, 55.000006], [95, 80]]}, 'outside_blend_by_phi': {'10': [[100.0, -5.0], [100.291625, -5.0], [100.581047, -4.974679], [100.868241, -4.924039]], '20': [[100.0, -5.0], [100.587621, -5.0], [101.157918, -4.899441], [101.710101, -4.698463]], '30': [[100.0, -5.0], [100.892127, -5.0], [101.727395, -4.776191], [102.5, -4.330127]], '45': [[100.0, -5.0], [101.372712, -5.0], [102.56488, -4.506188], [103.535534, -3.535534]], '60': [[100.0, -5.0], [101.889958, -5.0], [103.385148, -4.136751], [104.330127, -2.5]], '75': [[100.0, -5.0], [102.448533, -5.0], [104.195902, -3.659197], [104.829629, -1.294095]], '90': [[100.0, -5.0], [103.047379, -5.0], [105.0, -3.047379], [105.0, 0.0]], '105': [[100.0, -5.0], [103.679146, -5.0], [105.781862, -2.259687], [104.829629, 1.294095]], '120': [[100.0, -5.0], [104.330127, -5.0], [106.495191, -1.25], [104.330127, 2.5]], '135': [[100.0, -5.0], [104.980686, -5.0], [107.05741, 0.013657], [103.535534, 3.535534]], '150': [[100.0, -5.0], [105.606172, -5.0], [107.355088, 1.527041], [102.5, 4.330127]], '160': [[100.0, -5.0], [105.995351, -5.0], [107.343888, 2.647932], [101.710101, 4.698463]], '170': [[100.0, -5.0], [106.351884, -5.0], [107.123626, 3.821046], [100.868241, 4.924039]]}, 'outside_90_blend_off': {'a': [[0, -5], [35, -5], [70, -5], [105, -5]], 'b': [[105, -5], [105, 23.33333], [105, 51.66667], [105, 80]]}, 'outside_90_attach': {'knots': [0, 0, 0, 0.555556, 0.555556, 0.555556, 1.555556, 1.555556, 1.555556, 2, 2, 2], 'cvs': [[0, -5], [33.33333, -5], [66.66667, -5], [100, -5], [103.04738, -5], [105, -3.04738], [105, 0], [105, 26.66667], [105, 53.33333], [105, 80]]}, 'curved_a': [[0, 0], [33.3333333, 10], [66.6666667, -10], [100, 0]], 'curved_inside_90': {'a': [[-1.436739, 4.789131], [30.707452, 14.879588], [62.853629, -3.153996], [94.999968, 3.840946]], 'b': [[95, 3.840977], [95, 29.227318], [95, 54.613659], [95, 80]]}, 'curved_outside_90': {'a': [[1.436739, -4.789131], [34.771529, 4.636883], [68.104805, -15.314857], [101.436739, -4.789131]], 'blend': [[101.436739, -4.789131], [103.693111, -4.076603], [105, -2.38316], [105, 0]], 'b': [[105, 0], [105, 26.666667], [105, 53.333333], [105, 80]]}}

    def line(p, q):
        return sc.curve_from_cvs([tuple(v * k for v in (p[0] + (q[0] - p[0]) * i / 3, p[1] + (q[1] - p[1]) * i / 3, 0))
                                  for i in range(4)], 3, "uniform")

    A, B = line((0, 0), (100, 0)), line((100, 0), (100, 80))
    Z = (0, 0, 1)

    def cvs(c):
        return np.array(c[2])[:, :2] / k

    def err(c, want):
        P, W = cvs(c), np.array(want)
        return float(np.abs(P - W).max()) if P.shape == W.shape else 1e9

    r = ce.offset_chain([A, B], 5 * k, Z, 0.1 * k)
    e = max(err(r[0][0], data["inside_90"]["a"]), err(r[1][0], data["inside_90"]["b"])) if len(r) == 2 else 1e9
    check("Curve & COS Offset, connected curves as Alias 2027.1 (Restore Connection): inside the corner both offsets "
          "trimmed where they cross", e < 1e-4, (len(r), e))
    r = ce.offset_chain([A, B], -5 * k, Z, 0.1 * k)
    e = max(err(r[0][0], [(0, -5), (33.333333, -5), (66.666667, -5), (100, -5)]),
            err(r[1][0], data["outside_blend_by_phi"]["90"]),
            err(r[2][0], [(105, 0), (105, 26.666667), (105, 53.333333), (105, 80)])) if len(r) == 3 else 1e9
    check("Curve & COS Offset outside the corner (Blend G1): the offsets kept, Alias' blend curve between them",
          e < 1e-4 and r[1][2] == "blend", (len(r), e))
    worst = 0.0
    for phi, want in data["outside_blend_by_phi"].items():
        f = np.radians(float(phi))
        Bp = line((100, 0), (100 + 80 * np.cos(f), 80 * np.sin(f)))
        rr = ce.offset_chain([A, Bp], -5 * k, Z, 0.1 * k)
        worst = max(worst, err(rr[1][0], want) if len(rr) == 3 else 1e9)
    check("Curve & COS Offset Blend: Alias' G1 blends at 13 corner angles 10 .. 170 degrees (tangent lengths "
          "c (2 - cos a) / 3)", worst < 1e-5, worst)
    worst = 0.0
    for phi, want in G2_OFFSET_BLENDS.items():
        f = np.radians(float(phi))
        Bp = line((100, 0), (100 + 80 * np.cos(f), 80 * np.sin(f)))
        rr = ce.offset_chain([A, Bp], -5 * k, Z, 0.1 * k, blend_g2=True)
        worst = max(worst, err(rr[1][0], want) if len(rr) == 3 and rr[1][0][0] == 5 else 1e9)
    Ac2 = sc.curve_from_cvs([tuple(v * k for v in (x, y, 0)) for x, y in data["curved_a"]], 3, "uniform")
    rr = ce.offset_chain([Ac2, B], -5 * k, Z, 0.1 * k, blend_g2=True)
    ec = err(rr[1][0], G2_CURVED) if len(rr) == 3 else 1e9
    check("Curve & COS Offset Blend G2 as Alias 2027.1: degree 5, tangent lengths c (2 - cos a) / 5 at 13 angles "
          "(1e-5 mm), from a curved end within 0.001 mm", worst < 1e-5 and ec < 1e-3, (worst, ec))
    r = ce.offset_chain([A, B], -5 * k, Z, 0.1 * k, blend=False)
    e = max(err(r[0][0], data["outside_90_blend_off"]["a"]), err(r[1][0], data["outside_90_blend_off"]["b"])) \
        if len(r) == 2 else 1e9
    check("Curve & COS Offset Blend off: both offsets extended to the sharp corner (105, -5) as Alias", e < 1e-4,
          (len(r), e))
    Ac = sc.curve_from_cvs([tuple(v * k for v in (x, y, 0)) for x, y in data["curved_a"]], 3, "uniform")
    r = ce.offset_chain([Ac, B], -5 * k, Z, 0.1 * k)
    e = max(err(r[0][0], data["curved_outside_90"]["a"]), err(r[1][0], data["curved_outside_90"]["blend"])) \
        if len(r) == 3 else 1e9
    r2 = ce.offset_chain([Ac, B], 5 * k, Z, 0.1 * k)
    e2 = max(err(r2[0][0], data["curved_inside_90"]["a"]), err(r2[1][0], data["curved_inside_90"]["b"])) \
        if len(r2) == 2 else 1e9
    check("Curve & COS Offset with a curved first curve: the blend from the fitted offset's end tangent, and inside the "
          "original cut where the offsets cross and offset again, as Alias (0.001 mm)", e < 1e-3 and e2 < 1e-3, (e, e2))
    Br = sc.curve_from_cvs(list(reversed(B[2])), 3, "uniform")
    r = ce.offset_chain([A, Br], 5 * k, Z, 0.1 * k)
    ok_rev = len(r) == 2 and err(r[0][0], data["inside_90"]["a"]) < 1e-4
    r = ce.offset_chain([A, B], -5 * k, Z, 0.1 * k, attach=True)
    P = cvs(r[0][0]) if len(r) == 1 else np.zeros((0, 2))
    want = np.array(data["outside_90_attach"]["cvs"])
    okp = len(P) == len(want) and float(np.abs(P - want).max()) < 1e-4
    check("Curve & COS Offset Attach: one curve through the offsets and the blend (Alias' 10 CVs); a reversed second "
          "curve is offset to the chain's side", okp and ok_rev, (len(r), P.shape, ok_rev))
    a = mk("ochain_a", [(0, 0, 0), (33.3333333, 0, 0), (66.6666667, 0, 0), (100, 0, 0)])
    b = mk("ochain_b", [(100, 0, 0), (100, 26.6666667, 0), (100, 53.3333333, 0), (100, 80, 0)])
    made = [a, b]
    try:
        counts = []
        for flip in (False, True):
            pick([a, b])
            seen = {o.name for o in bpy.data.objects}
            res = bpy.ops.surfcore.curve_offset('EXEC_DEFAULT', distance=5 * k, flip=flip)
            new = [o for o in bpy.data.objects if o.name not in seen]
            made += new
            counts.append(len([o for o in new if "sc_curve" in o]) if res == {'FINISHED'} else -1)
        check("Curve & COS Offset tool on two picked connected curves: two trimmed offsets on one side, two offsets "
              "and the blend on the other", sorted(counts) == [2, 3], counts)
        # history (Alias' Create History): turn the second curve's far end, every piece follows
        pieces = [o for o in made if "sc_curve" in o and json.loads(o.get("sc_build", "{}")).get("tool") == "OFFSET_CHAIN"]
        before = {o.name: np.array(ce.world(o)[2]) / k for o in pieces}
        b.location.x += 10 * k                          # the whole L moves: every piece moves 10 mm
        a.location.x += 10 * k
        ctx.view_layer.update()
        st.update_builds_using(a.name)
        st.update_builds_using(b.name)
        moved = [np.abs(np.array(ce.world(o)[2]) / k - before[o.name] - [10, 0, 0]).max() for o in pieces]
        check("Curve & COS Offset of connected curves keeps history: the originals move 10 mm, all 5 pieces follow",
              len(pieces) == 5 and max(moved) < 1e-4, (len(pieces), max(moved) if moved else None))
    finally:
        for o in made:
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


def t_offset_alias_exact():
    """Curve & COS Offset as Alias 2027.1 (alias_check/OFFSET_2027.md, rule found 2026-12-08): case A, a cubic Bezier
    (0,0) (50,0) (100,20) (130,50) offset 5 mm to the left: one span, knots [0, 0.972301] (on the original's 0..1),
    CVs (0,5) (48.599914,5.01205) (97.264769,24.37641) (126.464466,53.535534); case B (3 uniform spans): 6 spans."""
    A = sc.curve_from_cvs([(0, 0, 0), (50 * k, 0, 0), (100 * k, 20 * k, 0), (130 * k, 50 * k, 0)], 3, "uniform")
    r, spans, dev = ce.offset_fit(A, 5 * k, (0, 0, 1), 0.1 * k)
    a0, a1 = ce._domain(A)
    kn = sorted(set(r[1]))
    want = np.array([(0, 5), (48.599914, 5.01205), (97.264769, 24.37641), (126.464466, 53.535534)])
    P = np.array(r[2])[:, :2] / k
    e = float(np.abs(P - want).max()) if P.shape == want.shape else 1e9
    ke = abs((kn[-1] - kn[0]) / (a1 - a0) - 0.972301) if len(kn) == 2 else 1e9
    B = sc.curve_from_cvs([tuple(v * k for v in p) for p in [(300, 0, 0), (320, 0, 0), (340, 40, 0), (360, 40, 0),
                                                             (380, 0, 0), (400, 0, 0)]], 3, "uniform")
    rb, sb, db = ce.offset_fit(B, 5 * k, (0, 0, 1), 0.1 * k)
    check("Curve & COS Offset as Alias (rule found): 1-span case knots and CVs (1e-4 mm), 3-span case 6 spans",
          spans == 1 and e < 1e-4 and ke < 1e-6 and sb == 6 and db < 0.1 * k, (spans, e, ke, sb, db / k))
    # A at Deviation Tolerance 0.0025 mm (Alias 2027.1 UI, 2026-12-08): 2 spans, split at the original's t = 0.5,
    # CVs read in the Information Window (4 decimals)
    r2, sp2, _d2 = ce.offset_fit(A, 5 * k, (0, 0, 1), 0.0025 * k)
    want2 = np.array([(0, 5), (24.3769, 5.0018), (72.9843, 14.7283), (111.9143, 38.9922), (126.4645, 53.5355)])
    P2 = np.array(r2[2])[:, :2] / k
    e2 = float(np.abs(P2 - want2).max()) if P2.shape == want2.shape else 1e9
    check("Curve & COS Offset at tolerance 0.0025 mm: 2 spans, Alias' CVs (split at the middle of the parameter)",
          sp2 == 2 and e2 < 1.5e-4, (sp2, e2))
    # Offset Mode Original on B (Alias 2027.1 UI, 2026-12-08, B reversed and moved; CVs as read, moved back)
    r3, sp3, _d3 = ce.offset_fit(B, 5 * k, (0, 0, 1), 0.1 * k, mode="ORIGINAL")
    want3 = np.array([(300, 5), (318.1795, 7.0054), (339.3652, 46.6202), (360.6348, 46.6202), (381.8205, 7.0054),
                      (400, 5)])
    P3 = np.array(r3[2])[:, :2] / k
    e3 = float(np.abs(P3 - want3).max()) if P3.shape == want3.shape else 1e9
    check("Curve & COS Offset Mode Original: B keeps its 3 spans, Alias' CVs within 0.003 mm", sp3 == 3 and e3 < 3e-3,
          (sp3, e3))
    # Offset Mode Explicit, degree 3, 2 spans (Alias 2027.1 UI, same session): CVs 1 and 3 (the middle one was off screen)
    r4, sp4, _d4 = ce.offset_fit(B, 5 * k, (0, 0, 1), 0.1 * k, mode="EXPLICIT", degree=3, spans=2)
    P4 = np.array(r4[2])[:, :2] / k
    e4 = float(np.abs(P4[[1, 3]] - np.array([(328.3102, 13.0159), (371.6898, 13.0159)])).max()) if len(P4) == 5 else 1e9
    check("Curve & COS Offset Mode Explicit 3 / 2 spans: 5 CVs, Alias' CVs 1 and 3 within 0.012 mm", sp4 == 2 and e4 < 0.012,
          (sp4, e4))
    # Offset Mode CV Offset (Alias 2027.1 UI and API, 2026-12-08): the original's knots; B's CVs 1 and 2 (4 decimals),
    # A's and C's interior CVs (6 decimals) at 5 and 10 mm
    Ac = sc.curve_from_cvs([(300 * k, -400 * k, 0), (350 * k, -400 * k, 0), (400 * k, -380 * k, 0), (430 * k, -350 * k, 0)],
                           3, "uniform")
    Cc = sc.curve_from_cvs([tuple(v * k for v in p) for p in [(300, -200, 0), (330, -200, 0), (350, -160, 0),
                                                             (370, -200, 0), (400, -200, 0)]], 3, "uniform")
    e5 = []
    for crv5, nsp, dd, idx, want5 in (
            (B, 3, 5, [1, 2], [(318.0790, 5.0), (334.7716, 44.4259)]),
            (B, 3, 10, [1, 2], [(315.8805, 10.0), (329.7701, 48.7756)]),
            (Ac, 1, 5, [1, 2], [(348.761479, -395.0), (397.474326, -375.454606)]),
            (Ac, 1, 10, [1, 2], [(347.522958, -390.0), (394.94866, -370.909204)]),
            (Cc, 2, 5, [1, 2, 3], [(327.880931, -195.0), (350.0, -155.0), (372.119069, -195.0)]),
            (Cc, 2, 10, [1, 2, 3], [(325.746693, -190.0), (350.0, -150.0), (374.253307, -190.0)])):
        r5, sp5, _d5 = ce.offset_cv_mode(crv5, dd * k, (0, 0, 1))
        P5 = np.array(r5[2])[:, :2] / k
        e5.append(float(np.abs(P5[idx] - np.array(want5)).max()) if sp5 == nsp else 1e9)
    check("Curve & COS Offset Mode CV Offset: the original's spans, Alias' CVs within 2e-4 mm on three curves at 5 and "
          "10 mm", max(e5) < 2e-4, e5)
    # Explicit with Spans "Max" (Alias 2027.1 UI, 2026-12-08, Flip Offset = -5 mm, tolerance 0.1): Max 4 and 5 give
    # 4 spans (the worst, middle span split at t = 1.5), Max 6 and 8 the 6-span Automatic result
    want6 = np.array([(300.0, -5.0), (321.685072, -5.475275), (336.785514, 22.345731), (350.0, 34.870878),
                      (363.214486, 22.345731), (378.314928, -5.475275), (400.0, -5.0)])
    sp6, e6 = [], 1e9
    for mx in (4, 5, 6, 8):
        r6, s6, _d6 = ce.offset_fit(B, -5 * k, (0, 0, 1), 0.1 * k, mode="EXPLICIT", degree=3, spans=mx, max_spans=True)
        sp6.append(s6)
        if mx == 4 and len(r6[2]) == 7:
            e6 = float(np.abs(np.array(r6[2])[:, :2] / k - want6).max())
    check("Curve & COS Offset Explicit Max 4 / 5 / 6 / 8 spans: 4 / 4 / 6 / 6 spans, Max 4 Alias' CVs within 0.001 mm",
          sp6 == [4, 4, 6, 6] and e6 < 1e-3, (sp6, e6))


def t_cos_cos_trim():
    """Curve & COS Trim between two curves on the same surface: they cross where their (u, v) lines cross, whatever
    the view (here a side view along x, in which the curve to trim is seen end on)."""
    se = sys.modules[M + ".surfedit"]
    made = []
    try:
        pts = [(0, 7000 * k, 0), (0, 7100 * k, 0), (100 * k, 7000 * k, 0), (100 * k, 7100 * k, 0)]
        pl = root.create_cage("SMOKE_cc_pl", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(pl)
        made.append(pl)
        xs = np.linspace(10, 90, 9)
        C1 = se._make_cos(ctx, "SMOKE_cc_1", [(x * k, 7050 * k, 0.0) for x in xs], [(x / 100, 0.5) for x in xs], pl)
        ys = np.linspace(10, 90, 9)
        C2 = se._make_cos(ctx, "SMOKE_cc_2", [(30 * k, (7000 + y) * k, 0.0) for y in ys], [(0.3, y / 100) for y in ys], pl)
        made += [C1, C2]
        seen = {o.name for o in bpy.data.objects}
        pick([C1, C2], where={C1.name: (60 * k, 7050 * k, 0.0)})
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(1.0, 0.0, 0.0))
        T = next((o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o), None)
        if T is not None:
            made.append(T)
        d = json.loads(T["sc_cos"]) if T is not None and "sc_cos" in T else None
        ok = (r == {'FINISHED'} and d is not None and np.allclose(d["uv"][0], (0.3, 0.5), atol=1e-6)
              and np.allclose(d["uv"][-1], (0.9, 0.5), atol=1e-6))
        check("Curve & COS Trim: two curves on one surface cross in (u, v), whatever the view (u 0.3 .. 0.9 kept)",
              ok, (r, d and (d["uv"][0], d["uv"][-1])))
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_pick_chain_far_part():
    """Pick Chain (importing.chain_from): three flat faces in a row and a fourth at 90 degrees chain as G0, the
    tangent chain stops at the 90-degree edge; a face 50 m away (it made every face one coarse cell before v0.170.0,
    so nothing chained) stays out."""
    imp = sys.modules[M + ".importing"]
    made = []

    def face(name, P):
        ob = root.create_cage(name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(c * k for c in p) for p in P], None),
                              [ctx.collection])
        root.rebuild_display(ob)
        made.append(ob)
        return ob

    sv = (ctx.scene.surfcore_chain.tangent, ctx.scene.surfcore_chain.use_construction)
    try:
        a = face("SMOKE_ch_a", [(0, 8000, 0), (0, 8045, 0), (45, 8000, 0), (45, 8045, 0)])
        face("SMOKE_ch_b", [(45, 8000, 0), (45, 8045, 0), (90, 8000, 0), (90, 8045, 0)])
        face("SMOKE_ch_c", [(90, 8000, 0), (90, 8045, 0), (135, 8000, 0), (135, 8045, 0)])
        face("SMOKE_ch_w", [(135, 8000, 0), (135, 8045, 0), (135, 8000, 40), (135, 8045, 40)])
        face("SMOKE_ch_far", [(50000, 50000, 0), (50000, 60000, 0), (60000, 50000, 0), (60000, 60000, 0)])
        ctx.view_layer.update()
        imp.invalidate_contacts()
        ctx.scene.surfcore_chain.use_construction = False
        ctx.scene.surfcore_chain.tangent = True
        g1 = sorted(o.name for o in imp.chain_from(ctx, a)[0])
        ctx.scene.surfcore_chain.tangent = False
        g0 = sorted(o.name for o in imp.chain_from(ctx, a)[0])
        check("Pick Chain with a part 50 m away: tangent chain a, b, c; G0 chain also the wall at 90 degrees",
              g1 == ["SMOKE_ch_a", "SMOKE_ch_b", "SMOKE_ch_c"] and g0 == g1 + ["SMOKE_ch_w"], (g1, g0))
    finally:
        ctx.scene.surfcore_chain.tangent, ctx.scene.surfcore_chain.use_construction = sv
        imp.invalidate_contacts()
        for o in made:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)


def t_reverse_curve_alias():
    """Reverse Curve as Alias 2027.1 (alias_check/REVERSE_CURVE_2027.md): CVs reversed, knots mirrored about the
    domain, in place (uneven knots 0 1 2.5 4 became 0 1.5 3 4)."""
    cvs = [(0, 0, 0), (20, 10, 0), (40, -5, 0), (70, 20, 0), (90, 0, 0), (110, 15, 0)]
    kn = [0.0, 0.0, 0.0, 0.0, 1.0, 2.5, 4.0, 4.0, 4.0, 4.0]
    o = ce.new_curve(ctx, "SMOKE_rev", (3, kn, [tuple(v * k for v in p) for p in cvs], None))
    try:
        pick([o])
        bpy.ops.surfcore.curve_reverse()
        d, kk, pp, _w = ce.world(o)
        Q = np.array(pp) / k
        ok_k = np.allclose(kk, [0, 0, 0, 0, 1.5, 3, 4, 4, 4, 4], atol=1e-9)
        ok_p = np.allclose(Q, np.array(cvs[::-1], float), atol=1e-6)
        check("Reverse Curve as Alias: CVs reversed, knots mirrored, same object", d == 3 and ok_k and ok_p
              and bpy.data.objects.get("SMOKE_rev") is o, f"knots {list(np.round(kk, 6))}")
    finally:
        for ch in list(o.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)


def t_curve_fillet_alias():
    """Curve Fillet as Alias 2027.1 (alias_check/FILLET_ARC_2027.md): defaults (Center Radius 5 mm) between two lines
    at 90 degrees: degree 5, one span, Alias' CVs (the circle scaled so that the middle radius is 5 mm)."""
    A = ce.new_curve(ctx, "SMOKE_cfa_a", (1, [0.0, 0.0, 1.0, 1.0], [(100 * k, 0.0, 0.0), (0.0, 0.0, 0.0)], None))
    B = ce.new_curve(ctx, "SMOKE_cfa_b", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 0.0, 0.0), (0.0, 100 * k, 0.0)], None))
    seen = {o.name for o in bpy.data.objects}
    pick([A, B])
    r = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
    want = [(5.0006226, 0.0), (3.3883889, 0.0), (1.8428749, 0.6497435), (0.6497435, 1.8428749), (0.0, 3.3883889), (0.0, 5.0006226)]
    err = 1e9
    if len(new) == 1:
        C = ce.world(new[0])
        Q = np.array(C[2])[:, :2] / k
        if C[0] == 5 and Q.shape == (6, 2):
            err = min(float(np.abs(Q - np.array(want)).max()), float(np.abs(Q[::-1] - np.array(want)).max()))
    check("Curve Fillet as Alias: defaults (Center Radius 5 mm), degree 5, one span, Alias' CVs",
          r == {'FINISHED'} and len(new) == 1 and err < 1e-4, (r, [o.name for o in new], err))
    # Section Type (Alias 2027 help): G1 Circular on the circle of radius 5 (contacts 5 mm from the corner, the
    # middle on the circle); G0 Chamfer a line between those contacts
    got = {}
    for sec in ("CIRCULAR", "CHAMFER"):
        seen = {o.name for o in bpy.data.objects}
        pick([A, B])
        r2 = bpy.ops.surfcore.curve_fillet('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), section=sec)
        nn = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        new += nn
        if r2 == {'FINISHED'} and len(nn) == 1:
            C = ce.world(nn[0])
            lo, hi = C[1][0], C[1][-1]
            m = np.array(sc.curve_eval(C, 0.5 * (lo + hi), 0)[0]) / k
            ends = sorted([tuple(np.round(np.array(C[2][0])[:2] / k, 6)), tuple(np.round(np.array(C[2][-1])[:2] / k, 6))])
            got[sec] = (C[0], len(C[2]), ends, float(np.hypot(m[0] - 5, m[1] - 5)))
    ci, ch = got.get("CIRCULAR"), got.get("CHAMFER")
    check("Curve Fillet Section Type: G1 Circular on the 5 mm circle (contacts 5 mm from the corner, the middle on "
          "it), G0 Chamfer a straight line between those contacts",
          ci is not None and ch is not None and ci[:2] == (5, 6) and np.allclose(ci[2], [(0, 5), (5, 0)], atol=1e-5)
          and abs(ci[3] - 5) < 1e-5 and ch[:2] == (1, 2) and np.allclose(ch[2], [(0, 5), (5, 0)], atol=1e-5), got)
    for o in new + [A, B]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)


def t_curve_trim_alias():
    """Curve & COS Trim as Alias 2027.1 (alias_check/CURVE_TRIM_2027.md): the picked part up to the crossing, a new
    curve "trim_curve" (Keep Originals), its CVs those of a plain split at the crossing (Alias' numbers)."""
    A = ce.new_curve(ctx, "SMOKE_tra_a", (3, [0.0, 0.0, 0.0, 0.0, 1.0, 3.0, 3.0, 3.0, 3.0],
                                          [(x * k, y * k, 0.0) for x, y in [(0, 0), (30, 40), (60, -10), (90, 30), (120, 0)]], None))
    B = ce.new_curve(ctx, "SMOKE_tra_b", (1, [0.0, 0.0, 1.0, 1.0], [(50 * k, -40 * k, 0.0), (70 * k, 60 * k, 0.0)], None))
    seen = {o.name for o in bpy.data.objects}
    pick([A, B], where={A.name: (22.14 * k, 22.5 * k, 0.0)})
    r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
    want = [(0.0, 0.0), (30.0, 40.0), (43.503572, 17.494047), (57.007144, 13.222739), (60.564473, 12.822367)]
    err = 1e9
    if len(new) == 1:
        Q = np.array(ce.world(new[0])[2])[:, :2] / k
        err = float(np.abs(Q - np.array(want)).max()) if Q.shape == (5, 2) else 1e9
    check("Curve & COS Trim as Alias: new trim_curve, Alias' CVs (split at u = 1.350357)",
          r == {'FINISHED'} and len(new) == 1 and new[0].name.startswith("trim_curve") and err < 1e-5,
          (r, [o.name for o in new], err))
    for o in new + [A, B]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)


def t_curve_trim_multi_alias():
    """Curve & COS Trim as Alias 2027.1 (alias_check/CURVE_TRIM_2027.md, 2026-12-12): two curves trimmed at once by one
    Ctrl-picked line, and one curve cut by two lines with a Shift+click keep indicator (two pieces kept); each piece
    keeps the source's parameters (knots u0 .. u1 of the original, not from 0)."""
    import json
    mk = lambda n, kn, P: ce.new_curve(ctx, n, (3, [kn[0]] * 4 + kn[1:-1] + [kn[-1]] * 4,
                                                [(x * k, y * k, 0.0) for x, y in P], None))
    ln = lambda n, a, b: ce.new_curve(ctx, n, (1, [0.0, 0.0, 1.0, 1.0], [(a[0] * k, a[1] * k, 0.0),
                                                                        (b[0] * k, b[1] * k, 0.0)], None))
    A = mk("SMOKE_trm_a", [0.0, 1.0, 3.0], [(60, 30), (80, 40), (100, 20), (115, 35), (130, 30)])
    B = mk("SMOKE_trm_b", [0.0, 2.0, 3.0], [(60, -20), (80, -10), (100, -30), (115, -15), (130, -20)])
    C = mk("SMOKE_trm_c", [0.0, 1.0, 2.0], [(60, 50), (80, 60), (100, 45), (115, 58), (130, 50)])
    L, M, N = ln("SMOKE_trm_l", (95, -50), (95, 45)), ln("SMOKE_trm_m", (80, 40), (80, 65)), ln("SMOKE_trm_n", (110, 40), (110, 65))
    made = []

    def got(o):
        d, kn, P, _w = ce.world(o)
        return [float(x) for x in kn[d:len(kn) - d]], np.array(P)[:, :2] / k

    def same(o, kn, P):
        g_kn, g_P = got(o)
        return (len(g_kn) == len(kn) and np.abs(np.array(g_kn) - kn).max() < 1e-6 and g_P.shape == (len(P), 2)
                and float(np.abs(g_P - np.array(P)).max()) < 1e-5)
    try:
        seen = {o.name for o in bpy.data.objects}
        pick([A, B, L], where={A.name: (72 * k, 34.54 * k, 0.0), B.name: (122 * k, -18.07 * k, 0.0)})
        r1 = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', cutters=json.dumps([L.name]), sc_view=(0.0, 0.0, 1.0))
        new1 = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new1
        wa = ([0.0, 1.0, 1.1224855], [(60, 30), (80, 40), (87.483237, 32.516763), (94.266488, 29.933424),
                                      (95, 29.702856)])
        wb = ([1.4668146, 2.0, 3.0], [(95, -20.308553), (98.362225, -21.190408), (107.334073, -22.665927),
                                      (115, -15), (130, -20)])
        ok1 = (r1 == {'FINISHED'} and len(new1) == 2 and any(same(o, *wa) for o in new1)
               and any(same(o, *wb) for o in new1))
        check("Curve & COS Trim several curves as Alias: two trim_curves, Alias' CVs and knots (original parameters)",
              ok1, (r1, [got(o)[0] for o in new1]))
        seen = {o.name for o in bpy.data.objects}
        pick([C, M, N], where={C.name: (72 * k, 54.35 * k, 0.0)})
        r2 = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', cutters=json.dumps([M.name, N.name]),
                                         keeps=json.dumps({C.name: [[122 * k, 53.19 * k, 0.0]]}), sc_view=(0.0, 0.0, 1.0))
        new2 = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new2
        w1 = ([0.0, 0.4059875], [(60, 50), (68.11975, 54.059875), (74.591241, 55.235298), (80, 55.16574)])
        w2 = ([1.4285714, 2.0], [(110, 53.521866), (115.306122, 54.408163), (121.428571, 54.571429), (130, 50)])
        ok2 = (r2 == {'FINISHED'} and len(new2) == 2 and any(same(o, *w1) for o in new2)
               and any(same(o, *w2) for o in new2))
        check("Curve & COS Trim keep indicator as Alias: two pieces of one curve, Alias' CVs and knots",
              ok2, (r2, [got(o)[0] for o in new2]))
        # Range: Alias' start arrow dragged to u = 0.4040611 (of 0 .. 3), end left at the curve's end
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r3 = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', trim_type="RANGE", range_start=0.4040611 / 3, range_end=1.0)
        new3 = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new3
        w3 = ([0.4040611, 1.0, 3.0], [(78.555991, 35.314598), (85.296778, 35.24744), (102.020305, 22.020305),
                                      (115, 35), (130, 30)])
        check("Curve & COS Trim Range as Alias: the piece from u = 0.404 keeps Alias' CVs and original knots",
              r3 == {'FINISHED'} and len(new3) == 1 and same(new3[0], *w3), (r3, [got(o)[0] for o in new3]))
    finally:
        for o in made + [A, B, C, L, M, N]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_curve_trim_range_project():
    """Curve & COS Trim, Alias 2026/2027 help: Trim Type Range (the part between Start and End, fractions of the
    parameter range; Segment: the three pieces; history), Project (cutting curves seen along the Vector, whatever
    the view) and Display Original (Template / Invisible)."""
    import json
    sc = ce._sc()
    pts = [(x * k, y * k, 0.0) for x, y in [(0, 0), (30, 40), (60, -10), (90, 30), (120, 0)]]
    A = ce.new_curve(ctx, "SMOKE_trr_a", (3, [0.0, 0.0, 0.0, 0.0, 1.0, 3.0, 3.0, 3.0, 3.0], pts, None))
    made = []
    try:
        Aw = ce.world(A)
        lo, hi = ce._domain(Aw)
        at = lambda c, u: np.array(sc.curve_eval(c, float(u), 0)[0])
        # Range 0.2 .. 0.6: one new curve from A(0.2) to A(0.6), lying on A
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', trim_type="RANGE", range_start=0.2, range_end=0.6,
                                        sc_view=(0.0, 0.0, 1.0))
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new
        err = 1e9
        if len(new) == 1:
            C = ce.world(new[0])
            a, b = ce._domain(C)
            e0 = np.linalg.norm(at(C, a) - at(Aw, lo + 0.2 * (hi - lo)))
            e1 = np.linalg.norm(at(C, b) - at(Aw, lo + 0.6 * (hi - lo)))
            pm = at(C, 0.5 * (a + b))
            em = np.linalg.norm(np.array(sc.curve_closest(Aw, tuple(pm))[1]) - pm)
            err = max(e0, e1, em) / k
        check("Curve Trim Range: the part between Start and End, on the curve",
              r == {'FINISHED'} and len(new) == 1 and new[0].name.startswith("trim_curve") and err < 1e-5,
              (r, [o.name for o in new], err))
        # history: the original changes, the trimmed piece follows (same fractions)
        hist_err = 1e9
        if len(new) == 1 and "sc_build" in new[0]:
            ce.replace_curve(A, (3, [0.0, 0.0, 0.0, 0.0, 1.0, 3.0, 3.0, 3.0, 3.0],
                                 [(x, y + (10 * k if i == 2 else 0.0), z) for i, (x, y, z) in enumerate(pts)], None))
            bpy.context.view_layer.update()
            ce.update_curve_build(new[0], json.loads(new[0]["sc_build"]))
            Aw2, C = ce.world(A), ce.world(new[0])
            a, b = ce._domain(C)
            hist_err = max(np.linalg.norm(at(C, a) - at(Aw2, lo + 0.2 * (hi - lo))),
                           np.linalg.norm(at(C, b) - at(Aw2, lo + 0.6 * (hi - lo)))) / k
            ce.replace_curve(A, (3, [0.0, 0.0, 0.0, 0.0, 1.0, 3.0, 3.0, 3.0, 3.0], pts, None))
            bpy.context.view_layer.update()
        check("Curve Trim Range history: the piece follows the changed curve", hist_err < 1e-5, hist_err)
        # Segment: three pieces, end to end
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', trim_type="RANGE", range_start=0.6, range_end=0.2,
                                        segment=True, sc_view=(0.0, 0.0, 1.0))
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new
        check("Curve Trim Range Segment: three pieces (Start / End in either order)",
              r == {'FINISHED'} and len(new) == 3, (r, len(new)))
        # Project along Z from a side view; the cutter is 50 mm above the curve; Display Original Template
        B = ce.new_curve(ctx, "SMOKE_trr_b", (1, [0.0, 0.0, 1.0, 1.0], [(50 * k, -40 * k, 50 * k), (70 * k, 60 * k, 50 * k)], None))
        made.append(B)
        seen = {o.name for o in bpy.data.objects}
        pick([A, B], where={A.name: (22.14 * k, 22.5 * k, 0.0)})
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', project=True, vector="Z", display_original="TEMPLATE",
                                        sc_view=(1.0, 0.0, 0.0))
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new
        want = [(0.0, 0.0), (30.0, 40.0), (43.503572, 17.494047), (57.007144, 13.222739), (60.564473, 12.822367)]
        err = 1e9
        if len(new) == 1:
            Q = np.array(ce.world(new[0])[2])[:, :2] / k
            err = float(np.abs(Q - np.array(want)).max()) if Q.shape == (5, 2) else 1e9
        from bl_ext.user_default.surfcore_surfacing.picking import is_templated, set_template
        check("Curve Trim Project along Z (side view): Alias' split at the crossing seen from above; original "
              "templated", r == {'FINISHED'} and len(new) == 1 and err < 1e-5 and is_templated(A),
              (r, len(new), err, is_templated(A)))
        set_template(A, False)
        # Display Original Invisible
        seen = {o.name for o in bpy.data.objects}
        pick([A])
        r = bpy.ops.surfcore.curve_trim('EXEC_DEFAULT', trim_type="RANGE", range_start=0.0, range_end=0.5,
                                        display_original="INVISIBLE", sc_view=(0.0, 0.0, 1.0))
        made += [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        check("Curve Trim Display Original Invisible: the original is hidden", r == {'FINISHED'} and A.hide_get(),
              (r, A.hide_get()))
        A.hide_set(False)
        # waiting for picks: one curve is enough with Trim Type Range
        from bl_ext.user_default.surfcore_surfacing import prompts as pr
        last = bpy.context.window_manager.operator_properties_last("surfcore.curve_trim")
        old = last.trim_type
        pick([A])
        last.trim_type = "RANGE"
        ok_range = pr.satisfied("surfcore.curve_trim", ctx)[0]
        last.trim_type = "GEOMETRY"
        from bl_ext.user_default.surfcore_surfacing.evaluate import cplane
        ok_geo = pr.satisfied("surfcore.curve_trim", ctx)[0] == (cplane(bpy.context.scene) is not None)
        last.trim_type = old
        check("Curve Trim waits for one curve with Range, for cutters with Geometry", ok_range and ok_geo,
              (ok_range, ok_geo))
    finally:
        for o in made + [A]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_duplicate_chain_combine_axes():
    """Alias 2026 help: Duplicate Curve's Chain Select (the curves tangent-continuous with a picked one come too) and
    Combine Curves' Automatic Direction off (each curve seen along a given axis)."""
    made = []
    try:
        # away from the origin: other curves of the scene (or of earlier checks) must not touch the chain
        o3 = np.array([731.3, -517.9, 263.1]) * k
        P = lambda x, y: tuple(map(float, o3 + np.array([x, y, 0.0]) * k))
        L1 = ce.new_curve(ctx, "SMOKE_dch_1", (1, [0.0, 0.0, 1.0, 1.0], [P(0, 0), P(10, 0)], None))
        L2 = ce.new_curve(ctx, "SMOKE_dch_2", (1, [0.0, 0.0, 1.0, 1.0], [P(10, 0), P(20, 0)], None))
        L3 = ce.new_curve(ctx, "SMOKE_dch_3", (1, [0.0, 0.0, 1.0, 1.0], [P(20, 0), P(20, 10)], None))
        made += [L1, L2, L3]
        counts = []
        for chain in (False, True):
            seen = {o.name for o in bpy.data.objects}
            pick([L1])
            r = bpy.ops.surfcore.curve_duplicate('EXEC_DEFAULT', chain_select=chain)
            new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            mids = sorted(round(float((np.array(ce.world(o)[2][0]) - o3)[0] / k + (np.array(ce.world(o)[2][-1]) - o3)[0] / k) / 2, 3)
                          for o in new)
            counts.append((r == {'FINISHED'}, len(new), mids))
            for o in new:                       # a copy lying on L1 would join the next chain
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
        check("Duplicate Curve Chain Select: off 1 curve, on the tangent chain (2; the corner stops it)",
              counts == [(True, 1, [5.0]), (True, 2, [5.0, 15.0])], counts)
        # Combine Curves: two straight lines (Automatic Direction cannot place them); seen along Z and Y they
        # give the line (0,0,0) - (10,10,5)
        A = ce.new_curve(ctx, "SMOKE_cmb_a", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 0.0, 0.0), (10 * k, 10 * k, 0.0)], None))
        B = ce.new_curve(ctx, "SMOKE_cmb_b", (1, [0.0, 0.0, 1.0, 1.0], [(0.0, 0.0, 0.0), (10 * k, 0.0, 5 * k)], None))
        made += [A, B]
        seen = {o.name for o in bpy.data.objects}
        pick([A, B])
        r_auto = bpy.ops.surfcore.combine_curves('EXEC_DEFAULT')
        made += [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        seen = {o.name for o in bpy.data.objects}
        pick([A, B])
        r = bpy.ops.surfcore.combine_curves('EXEC_DEFAULT', automatic_direction=False, direction_1="Z", direction_2="Y")
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        made += new
        err = 1e9
        if len(new) == 1:
            C = ce.world(new[0])
            P = np.array(ce._sc().curve_polyline(C, 10)) / k
            err = float(max(np.linalg.norm(p - np.array([p[0], p[0], p[0] / 2])) for p in P))
            ends = (P[0], P[-1])
            err = max(err, float(min(np.linalg.norm(ends[0]), np.linalg.norm(ends[1]))),
                      float(min(np.linalg.norm(e - np.array([10, 10, 5])) for e in ends)))
        check("Combine Curves Automatic Direction off (Z, Y): two lines give the 3D line; Auto refuses them",
              r_auto == {'CANCELLED'} and r == {'FINISHED'} and err < 1e-4, (r_auto, r, err))
    finally:
        for o in made:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_curve_slice_alias():
    """Curve Section > Slice > Create Curve as Alias 2027.1 (alias_check/CURVE_SECTION_2027.md): the curve through
    the crossings at unit parameter steps, the sliced curves' degree, least integral of D2^2 + 60/11 D1^2."""
    cases = [(3, (0, 40, 160, 400), [0, 9.346405, 26.688453, 132.570806, 312.875817, 400]),
             (3, (0, 40, 160, 250, 400), [0, 7.504946, 14.17682, 179.123711, 229.328335, 345.484744, 400]),
             (2, (0, 100, 160, 400), [0, 93.333333, 106.666667, 213.333333, 400]),
             (1, (0, 40, 160, 400), [0, 40, 160, 400])]
    info, ok = [], True
    for deg, ys, want in cases:
        made = []
        try:
            for i, y in enumerate(ys):
                made.append(mk(f"slc_{i}", [(-250 + 100 * t / deg, y, 0) for t in range(deg + 1)], deg))
            line = mk("slc_L", [(-200, -100, 0), (-200, 450, 0)], 1)
            made.append(line)
            seen = {o.name for o in bpy.data.objects}
            pick(made)
            r = bpy.ops.surfcore.curve_section('EXEC_DEFAULT', mode="SLICE", slice_type="CURVE", criterion="GEOMETRY",
                                               sc_view=(0.0, 0.0, 1.0))
            new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            made += new
            err = 1e9
            if r == {'FINISHED'} and len(new) == 1:
                d, kk, pp, _w = ce.world(new[0])
                Q = np.array(pp) / k
                if d == deg and len(Q) == len(want):
                    err = max(float(np.abs(Q[:, 1] - np.array(want)).max()), float(np.abs(Q[:, 0] + 200).max()))
            ok = ok and err < 1e-4
            info.append((deg, len(ys), round(err, 7)))
        finally:
            for o in made:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
    check("Curve Section Slice as Alias: crvSection degree of the sliced curves, Alias' CVs (4 cases)", ok, info)


def t_curve_section_trimmed():
    """Curve Section with a trimmed surface as the section geometry: it cuts only inside its trim (as Curve Trim);
    a crossing in the trimmed-away region is no section. A line along X through a plane at x = 40 (U along Y from
    -50 to 60, the line crosses at u = 0.4545)."""
    res = {}
    for case, loop in (("untrimmed", None), ("outside", [[0.6, 0], [1, 0], [1, 1], [0.6, 1]]),
                       ("inside", [[0, 0], [0.6, 0], [0.6, 1], [0, 1]])):
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2,
             [tuple(c * k for c in q) for q in [(40, -50, -10), (40, -50, 10), (40, 60, -10), (40, 60, 10)]], None)
        pl = root.create_cage("SMOKE_cst_plane", S, [ctx.collection])
        if loop:
            pl["sc_trim"] = json.dumps({"loops": [loop]})
        root.rebuild_display(pl)
        A = mk("cst_line", [(0, 0, 0), (100, 0, 0)], 1)
        seen = {o.name for o in bpy.data.objects}
        pick([A, pl])
        r = bpy.ops.surfcore.curve_section('EXEC_DEFAULT', mode="SEGMENT", criterion="GEOMETRY",
                                           sc_view=(0.0, 0.0, 1.0))
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
        ends = round(float(ce.world(A)[2][-1][0]) / k, 4)
        res[case] = (r, len(new), ends)
        for o in new + [A, pl]:
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
    ok = (res["untrimmed"] == ({'FINISHED'}, 1, 40.0) and res["outside"][0] == {'CANCELLED'}
          and res["inside"] == ({'FINISHED'}, 1, 40.0))
    check("Curve Section: a trimmed surface cuts only inside its trim (crossing outside: no section)", ok, res)


def t_curve_section_surface_alias():
    """Curve Section (Trim) with a surface as Alias 2027.1 (alias_check/CURVE_SECTION_2027.md, 2026-12-12): in an
    orthographic view the surface stands for the isoparm or edge clicked on it, crossed as seen in the view; in a
    perspective view (exact) the curve is cut at its 3D intersection with the surface. Alias' CVs (mm, 4 decimals)."""
    cvs = [(0, 0, 0), (30, 40, 10), (60, -20, 20), (90, 30, 30), (120, 0, 10), (150, 10, 0)]
    K = lambda q: tuple(c * k for c in q)

    def plane(name, du, ku, nu, pts):
        S = (du, 1, ku, [0, 0, 1, 1], nu, 2, [K(q) for q in pts], None)
        ob = root.create_cage("SMOKE_" + name, S, [ctx.collection])
        root.rebuild_display(ob)
        return ob
    P1 = plane("csS_P1", 1, [0, 0, 1, 1], 2, [(65, -50, -20), (65, 60, -20), (105, -50, 60), (105, 60, 60)])
    P2 = plane("csS_P2", 1, [0, 0, 1, 1], 2, [(40, -50, 100), (40, 60, 100), (40, -50, 200), (40, 60, 200)])
    P3 = plane("csS_P3", 1, [0, 0, 0.5, 1, 1], 3, [(100, -40, -30), (100, 40, -30), (120, -40, -30), (120, 40, -30),
                                                    (140, -40, -30), (140, 40, -30)])
    cases = [  # surface, clicked point (mm), exact, Alias' CVs of the kept piece
        ("P1 edge x=105", P1, (105, -28.8, 60), False,
         [(0, 0, 0), (30, 40, 10), (60, -20, 20), (83.0522, 18.4204, 27.6841), (100.3635, 13.2003, 20.6774),
          (105, 11.6657, 18.6075)]),
        ("P1 edge x=65", P1, (65, -28.8, -20), False,
         [(0, 0, 0), (30, 40, 10), (48.1112, 3.7776, 16.0371), (62.5778, 1.5716, 20.8593), (65, 1.847, 21.5997)]),
        ("P2 above the curve", P2, (40, 30, 100), False,
         [(0, 0, 0), (17.6984, 23.5978, 5.8995), (30.1762, 22.8331, 10.0587), (40, 16.8694, 13.3333)]),
        ("P3 interior isoparm x=120", P3, (120, -30, -30), False,
         [(0, 0, 0), (30, 40, 10), (60, -20, 20), (85.9331, 23.2219, 28.6444), (108.2128, 9.5819, 17.0311),
          (120, 7.4574, 11.7522)]),
        ("P1 perspective (3D)", P1, (105, -28.8, 60), True,
         [(0, 0, 0), (30, 40, 10), (57.8192, -15.6384, 19.2731), (77.0394, 8.9803, 25.6798), (87.1912, 12.9196, 24.3824)]),
    ]
    res, ok = {}, True
    try:
        for label, srf, at, exact, want in cases:
            A = mk("csS_A", cvs, 3)
            pick([A, srf], {A.name: K((23.29, 19.62, 7.76)), srf.name: K(at)})
            r = bpy.ops.surfcore.curve_section('EXEC_DEFAULT', mode="TRIM", criterion="GEOMETRY", exact=exact,
                                               sc_view=(0.0, 0.0, 1.0))
            Q = np.array(ce.world(A)[2]) / k
            e = float(np.abs(Q - np.array(want, dtype=float)).max()) if Q.shape == (len(want), 3) else 1e9
            res[label] = (r == {'FINISHED'}, round(e, 5))
            ok = ok and r == {'FINISHED'} and e < 2e-4
            for ch in list(A.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(A, do_unlink=True)
    finally:
        for o in (P1, P2, P3):
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
    check("Curve Section with a surface as Alias: orthographic = the clicked isoparm/edge as seen (4 cases), "
          "perspective = the 3D intersection", ok, res)


def t_curve_section_modes_alias():
    """Curve Section Segment, Parameter, Insert Edit Points, Insert Points as Alias 2027.1
    (alias_check/CURVE_SECTION_2027.md): cubic (0,0) (30,40) (60,-20) (90,30) (120,0) (150,10), uniform."""
    cvs = [(0, 0, 0), (30, 40, 0), (60, -20, 0), (90, 30, 0), (120, 0, 0), (150, 10, 0)]
    m = mk
    want_l = [(0, 0), (17.698356, 23.597808), (30.176182, 22.833142), (40, 16.869369)]
    want_r = [(40, 16.869369), (46.828268, 12.724113), (65.899452, -10.16758), (90, 30), (120, 0), (150, 10)]
    want_ep = [(0, 0), (17.698356, 23.597808), (38.849178, 22.301644), (65.899452, -10.16758), (90, 30), (120, 0),
               (150, 10)]
    want_pl = [(0, 0), (30, 40), (52.5, -5), (69.375, 2.5), (75, 5.9375)]
    want_pr = [(75, 5.9375), (80.625, 9.375), (97.5, 22.5), (120, 0), (150, 10)]

    def err(ob, want):
        Q = np.array(ce.world(ob)[2])[:, :2] / k
        return float(np.abs(Q - np.array(want, dtype=float)).max()) if Q.shape == (len(want), 2) else 1e9

    def run_case(opts, with_line=True):
        A = m("sec_A", cvs, 3)
        made = [A]
        if with_line:
            made.append(m("sec_M", [(40, -50, 0), (40, 60, 0)], 1))
        seen = {o.name for o in bpy.data.objects}
        pick(made)
        r = bpy.ops.surfcore.curve_section('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0), **opts)
        new = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
        return r, A, new, made

    def clean(obs):
        for o in obs:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)

    def kerr(ob, want, width):
        d, kn, _P, _W = ce.world(ob)
        inner = np.array(sorted(set(kn)), dtype=float)
        w = np.array(want, dtype=float) * width / 3.0          # Alias' knots on its 0..3 curve, scaled
        return float(np.abs(inner - w).max()) / max(width, 1e-300) if inner.shape == w.shape else 1e9

    width = float(np.ptp(np.array(sorted(set(ce.world(m("sec_W", cvs, 3))[1])))))
    clean([bpy.data.objects.get("SMOKE_sec_W")])
    r, A, new, made = run_case({"mode": "SEGMENT", "criterion": "GEOMETRY"})
    try:
        e1, e2 = err(A, want_l), (err(new[0], want_r) if len(new) == 1 else 1e9)
        ke = max(kerr(A, [0, 0.5899452], width),
                 kerr(new[0], [0, 0.4100548, 1.4100548, 2.4100548], width) if len(new) == 1 else 1e9)
        check("Curve Section Segment as Alias: the first piece stays, the other is CrvSection, Alias' CVs and knots "
              "(the original spacing, shifted to 0)",
              r == {'FINISHED'} and len(new) == 1 and new[0].name.startswith("CrvSection") and max(e1, e2) < 1e-5
              and ke < 1e-6, (r, [o.name for o in new], e1, e2, ke))
    finally:
        clean(made + new)
    r, A, new, made = run_case({"mode": "SEGMENT", "criterion": "PARAMETER"}, with_line=False)
    try:
        e1, e2 = err(A, want_pl), (err(new[0], want_pr) if len(new) == 1 else 1e9)
        check("Curve Section Parameter as Alias: cut at the middle of the parameter range",
              r == {'FINISHED'} and len(new) == 1 and max(e1, e2) < 1e-5, (r, len(new), e1, e2))
    finally:
        clean(made + new)
    r, A, new, made = run_case({"mode": "SEGMENT", "criterion": "DISTANCE"}, with_line=False)
    try:
        e1, e2 = err(A, want_pl), (err(new[0], want_pr) if len(new) == 1 else 1e9)
        ok = r == {'FINISHED'} and len(new) == 1 and max(e1, e2) < 1e-5
        clean(made + new)
        r, A, new, made = run_case({"mode": "SEGMENT", "criterion": "DISTANCE", "distance": 50 * k}, with_line=False)
        L = float(sum(np.linalg.norm(np.diff(np.array(sc.curve_polyline(ce.world(A), 400)), axis=0), axis=1))) / k
        check("Curve Section Distance: 0 (default) cuts at the parameter middle as Alias 2027.1; 50 mm: the first piece "
              "is 50 mm long", ok and r == {'FINISHED'} and abs(L - 50) < 1e-3, (e1, e2, r, L))
    finally:
        clean(made + new)
    r, A, new, made = run_case({"mode": "SLICE", "slice_type": "EDIT_POINTS", "criterion": "GEOMETRY"})
    try:
        e1 = err(A, want_ep)
        ke = kerr(A, [0, 0.5899452, 1, 2, 3], width)
        check("Curve Section Insert Edit Points as Alias: a knot at the crossing, shape and knot values kept",
              r == {'FINISHED'} and not new and e1 < 1e-5 and ke < 1e-6, (r, len(new), e1, ke))
    finally:
        clean(made + new)
    r, A, new, made = run_case({"mode": "SLICE", "slice_type": "POINTS", "criterion": "GEOMETRY"})
    try:
        ok = r == {'FINISHED'} and len(new) == 1 and new[0].type == 'EMPTY'
        e1 = e2 = 1e9
        if ok:
            p = new[0]
            e1 = float(np.abs(np.array(p.location)[:2] / k - np.array([40, 16.869369])).max())
            A.location.y += 5 * k                       # the curve point stays on the curve (Alias' curve point)
            ctx.view_layer.update()
            e2 = float(np.abs(np.array(p.location)[:2] / k - np.array([40, 21.869369])).max())
        check("Curve Section Insert Points as Alias: a curve point at the crossing that follows the curve",
              ok and e1 < 1e-5 and e2 < 1e-5, (r, len(new), e1, e2))
    finally:
        clean(made + new)


def t_concentric_arc_alias():
    """Concentric Arc as Alias 2027.1 (alias_check/KEYPOINT_LINES_2027.md): an arc, the start point (radius),
    the end point (end angle); same turning sense as the arc, degree 6, 1 span; Alias' CVs."""
    cv = sys.modules[M + ".curves"]
    K = lambda q: tuple(v * k for v in q)
    base = root.sc.arc_three_points(K((-1600, -800, 0)), K((-1500, -700, 0)), K((-1429.289322, -729.289322, 0)), 6, 1)
    want0 = [(-1600.0, -800.0), (-1600.0, -758.754805), (-1579.586443, -720.137484), (-1543.621684, -694.687939),
             (-1500.195214, -687.25256), (-1458.454079, -700.124565), (-1429.289322, -729.289322)]
    e0 = float(np.abs(np.array(base[2])[:, :2] / k - np.array(want0)).max())
    cases = [((-1402.404734, -699.624884), [(-1640.0, -800.0), (-1640.0, -742.627332), (-1611.78687, -688.872994),
              (-1562.011573, -653.214057), (-1501.746549, -642.385073), (-1443.538936, -659.629878),
              (-1402.404734, -699.624884)]),
             ((-1400.585, -898.5731), [(-1640.0, -800.0), (-1640.0, -703.4111), (-1560.0199, -613.4729),
              (-1421.0856, -608.3323), (-1326.0469, -709.8054), (-1332.5774, -829.9847), (-1400.585, -898.5731)])]
    # Alias' degree-6 arcs space their CVs slightly differently (its own circle fit, up to ~2 mm, not known):
    # compare the geometry: ends, the middle point C(0.5) and the radius along the arc
    def ev(crv, t):
        kk = crv[1]
        lo, hi = kk[crv[0]], kk[len(kk) - crv[0] - 1]
        return np.array(root.sc.curve_eval(crv, lo + (hi - lo) * t, 0)[0])[:2] / k
    from math import comb
    bz = lambda P, t: sum(comb(6, i) * t ** i * (1 - t) ** (6 - i) * np.array(P[i]) for i in range(7))
    worst, degs, rad = 0.0, [base[0]], 0.0
    for end, want in cases:
        r = cv._concentric_arc(root.sc, base, np.array(K((-1640, -800, 0))), np.array(K(end + (0,))))
        degs.append(r[0] if r else None)
        if r is None:
            worst = 1e9
            continue
        for t in (0.0, 0.5, 1.0):
            worst = max(worst, float(np.abs(ev(r, t) - bz(want, t)).max()))
        rad = max(rad, max(abs(np.linalg.norm(ev(r, t) - (-1500, -800)) - 140) for t in np.linspace(0, 1, 41)))
    check("Concentric Arc as Alias: radius from the start, end angle, the arc's turning sense (225 deg too)",
          worst < 2e-3 and rad < 0.02 and degs == [6, 6, 6],
          f"ends/middle {worst:.1e} mm, radius {rad:.1e} mm, degrees {degs} (CVs differ: base {e0:.2f} mm)")
    # Alias' Concentric Arc Options (Degree 6, Spans 1 by default) act like Arc (3 Point)'s
    r = cv._concentric_arc(root.sc, base, np.array(K((-1640, -800, 0))), np.array(K(cases[0][0] + (0,))), 5, 2)
    inner = sorted(set(r[1][r[0] + 1:len(r[1]) - r[0] - 1])) if r else []
    rad2 = max(abs(np.linalg.norm(ev(r, t) - (-1500, -800)) - 140) for t in np.linspace(0, 1, 41)) if r else 1e9
    end2 = float(np.abs(ev(r, 1.0) - np.array(cases[0][0])).max()) if r else 1e9
    s = bpy.context.scene.surfcore_curve
    check("Concentric Arc options Degree / Spans (Alias' option box; defaults 6 / 1)",
          r is not None and r[0] == 5 and len(inner) == 1 and rad2 < 0.05 and end2 < 1e-3
          and (s.bl_rna.properties["concentric_degree"].default, s.bl_rna.properties["concentric_spans"].default) == (6, 1),
          f"degree {r[0] if r else None}, inner knots {len(inner)}, radius {rad2:.1e} mm, end {end2:.1e} mm")

    # Arc (3 Point) with Spans 2 as Alias 2027.1 (alias_check/arc6_2027.json, 135 deg, r 100): ONE degree-6
    # B-spline, 8 CVs, a simple interior knot, knots in radians; Alias' fit not known (CVs within 0.4 mm)
    want = [(100.0, 0.0), (100.0, 20.041998), (90.359562, 59.617559), (62.356639, 92.684602),
            (21.445108, 109.630712), (-21.737879, 106.049839), (-56.538845, 84.882511), (-70.710678, 70.710678)]
    at = lambda a: (100 * k * math.cos(math.radians(a)), 100 * k * math.sin(math.radians(a)), 0.0)
    a2 = root.sc.arc_three_points(at(0), at(67.5), at(135), 6, 2)
    d2 = float(np.abs(np.array(a2[2])[:, :2] / k - np.array(want)).max()) if len(a2[2]) == 8 else 1e9
    knots_ok = len(a2[1]) == 15 and abs(a2[1][7] - a2[1][14] / 2) < 1e-12 and abs(a2[1][14] - math.radians(135)) < 1e-9
    check("Arc (3 Point) Spans 2 as Alias: one degree-6 B-spline, 8 CVs, simple knot in radians",
          a2[0] == 6 and knots_ok and d2 < 0.4, f"{len(a2[2])} CVs, knots ok {knots_ok}, CVs within {d2:.3f} mm of Alias'")

    # Alias refuses Concentric Arc in a perspective window ("You cannot use the PERSP window.")
    class _Fake:
        kind = "OFFPT"
        msgs = []
        def report(self, lvl, msg):
            self.msgs.append(msg)
    class _NS:
        def __init__(self, **kw):
            self.__dict__.update(kw)
    fake = _Fake()
    ctx = _NS(area=_NS(type='VIEW_3D'), mode='OBJECT', region_data=_NS(is_perspective=True))
    res = cv.SURFCORE_OT_place_point.invoke(fake, ctx, _NS(mouse_region_x=0, mouse_region_y=0))
    check("Concentric Arc refused in a perspective view (as Alias)",
          res == {'CANCELLED'} and fake.msgs and "perspective" in fake.msgs[0], f"{res} {fake.msgs}")


def t_line_at_angle_alias():
    """Line at Angle as Alias 2027.1 (alias_check/KEYPOINT_LINES_2027.md): the line starts at the picked curve's
    point and runs at the typed angle to its tangent (counter-clockwise from above); degree 1, 1 span."""
    import types
    cv = sys.modules[M + ".curves"]
    ref = mk("lang_ref", [(100, 20, 0), (200, 20, 0), (300, 60, 0), (400, 40, 0)])
    hold = mk("lang_line", [(0, 0, 0), (10, 0, 0)])
    try:
        ok, info = True, []
        crv = cv.curve_tuple(ref, world=True)
        for ang, start, end in ((45.0, (250.17082, 37.52561), (553.46019, 447.76243)),
                                (0.0, (340.2087, 45.5999), (633.9641, 45.5999))):
            u, _q = root.sc.curve_closest(crv, (start[0] * k, start[1] * k, 0.0))
            cv.set_ref(hold, 0, ref.name, u)
            local = root.to_local(hold, [(start[0] * k, start[1] * k, 0.0), (end[0] * k + 7 * k, end[1] * k, 0.0)])
            res = cv._construct(hold, "LANGLE", local, {"normal": [0.0, 0.0, 1.0]},
                                types.SimpleNamespace(line_angle=ang), root.sc)
            W = np.array(root.to_world(hold, res[2])) / k
            want = np.array([start, end])
            # the end click was moved 7 mm along x: only its projection onto the line counts
            d = (want[1] - want[0]) / np.linalg.norm(want[1] - want[0])
            e_exp = want[0] + d * np.dot(np.array(end) + (7, 0) - want[0], d)
            err = max(np.abs(W[0, :2] - want[0]).max(), np.abs(W[1, :2] - e_exp).max())
            # 0 deg: Alias' line is exactly along X, the tangent at its start is 0.03 deg off (0.17 mm at the
            # end): Alias may take the tangent at the click; that pick cannot tell
            ok = ok and res[0] == 1 and len(res[2]) == 2 and err < (2e-3 if ang else 0.2)
            info.append((ang, res[0], round(float(err), 5)))
        check("Line at Angle as Alias: from the picked curve, angle to its tangent (45 / 0 deg)", ok, info)
    finally:
        for o in (ref, hold):
            for ch in list(o.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)


def t_freeform_curve_blend_alias():
    """Freeform Curve Blend as Alias 2027.1 (alias_check/FREEFORM_CURVE_BLEND_2027.md): two cubic curves, the
    blend at the middle of each; G0..G3, Shape 2, Closest Point and Form Factor 0.5 / 1 / 2 give Alias' CVs."""
    a = mk("ffc_a", [(0, 0, 0), (30, 0, 0), (60, 20, 0), (90, 0, 0)])
    b = mk("ffc_b", [(150, 60, 0), (180, 80, 0), (210, 70, 0), (240, 90, 0)])
    cases = [
        ({}, [(45.0, 7.5), (99.083269, 16.513878), (140.916731, 65.986122), (195.0, 75.0)]),
        ({"continuity_a": "G2"}, [(45.0, 7.5), (85.562452, 14.260409), (126.081081, 4.763514), (154.437548, 68.239591), (195.0, 75.0)]),
        ({"continuity_a": "G2", "continuity_b": "G2"}, [(45.0, 7.5), (77.449961, 12.908327), (109.873629, 8.562272), (131.707452, 64.451242), (162.550039, 69.591673), (195.0, 75.0)]),
        ({"continuity_a": "G3", "continuity_b": "G3"}, [(45.0, 7.5), (68.178544, 11.363091), (91.344567, 10.581237), (114.804236, 5.205468), (127.454451, 63.742409), (149.408329, 67.401388), (171.821456, 71.136909), (195.0, 75.0)]),
        ({"continuity_a": "G0", "continuity_b": "G0"}, [(45.0, 7.5), (195.0, 75.0)]),
        ({"continuity_a": "G0"}, [(45.0, 7.5), (95.0, 30.0), (140.916731, 65.986122), (195.0, 75.0)]),
        ({"shape_a": 2.0}, [(45.0, 7.5), (153.166538, 25.527756), (86.833462, 56.972244), (195.0, 75.0)]),
        ({"continuity_a": "G2", "continuity_b": "G2", "shape_a": 2.0}, [(45.0, 7.5), (109.899923, 18.316654), (130.841853, -17.193024), (115.482471, 61.747078), (130.100077, 64.183346), (195.0, 75.0)]),
        ({"closest_point": True}, [(45.0, 7.5), (84.033356, 14.005559), (117.074295, 38.04953), (150.0, 60.0)]),
        ({"closest_point": True, "control": "FORM_FACTOR"}, [(45.0, 7.5), (68.157532, 11.359589), (103.684937, 29.123291), (150.0, 60.0)]),
        ({"closest_point": True, "control": "FORM_FACTOR", "form_factor": 0.5}, [(45.0, 7.5), (72.87304, 12.145507), (94.25392, 22.835947), (150.0, 60.0)]),
        ({"closest_point": True, "control": "FORM_FACTOR", "form_factor": 2.0}, [(45.0, 7.5), (62.302965, 10.383828), (115.39407, 36.92938), (150.0, 60.0)]),
    ]
    worst, bad, made = 0.0, [], []
    try:
        for kw, want in cases:
            seen = {o.name for o in bpy.data.objects}
            r = bpy.ops.surfcore.ffblend_click('EXEC_DEFAULT', a=a.name, b=b.name, fa=0.5, fb=0.5, **kw)
            new = [o for o in bpy.data.objects if o.name not in seen]
            made += new
            bl = next((o for o in new if root.BLEND_KEY in o), None)
            if r != {'FINISHED'} or bl is None:
                bad.append((kw, r))
                continue
            flat = list(bl[root.CV_KEY])
            M = np.array(bl.matrix_world)
            P = np.array([flat[i:i + 3] for i in range(0, len(flat), 3)]) @ M[:3, :3].T + M[:3, 3]
            W = np.array([(x * k, y * k, 0.0) for x, y in want])
            if P.shape != W.shape:
                bad.append((kw, "degree", len(P) - 1))
                continue
            err = float(np.abs(P - W).max()) / k
            worst = max(worst, err)
            if err > 1e-4:
                bad.append((kw, round(err, 6)))
        check("Freeform Curve Blend as Alias: middles, G0..G3, Shape, Closest Point, Form Factor (12 cases)",
              not bad, f"worst {worst:.1e} mm {bad}")
    finally:
        for o in made + [a, b]:
            if o.name in bpy.data.objects:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)


def t_prop_mod_alias():
    """Proportional Mod as Alias 2027.1 (alias_check/TRANSFORM_2027.md): a flat 10 x 10 CV surface, primary CV
    (4, 4), Preceding# / Succeeding# - U 3: the CVs along U follow by 0.75 0.5 0.25 (Falloff 1) and 0.5625 0.25
    0.0625 (Falloff 2); nothing along V."""
    se = sys.modules[M + ".surfedit"]
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 7, 7, 7]
    G = [(i * 10 * k, j * 10 * k, 0.0) for i in range(10) for j in range(10)]
    so = root.create_cage("SMOKE_pm_srf", (3, 3, kn, kn, 10, 10, G, None), [ctx.collection])
    try:
        got = []
        for f in (1.0, 2.0):
            w = se.prop_mod_targets(so, 4 * 10 + 4, {"prec_u": 3, "succ_u": 3, "prec_v": 0, "succ_v": 0,
                                                     "fall_u": f, "fall_v": 1.0})
            got.append({divmod(i, 10): round(x, 12) for i, x in w.items()})
        want1 = {(1, 4): 0.25, (2, 4): 0.5, (3, 4): 0.75, (4, 4): 1.0, (5, 4): 0.75, (6, 4): 0.5, (7, 4): 0.25}
        want2 = {(1, 4): 0.0625, (2, 4): 0.25, (3, 4): 0.5625, (4, 4): 1.0, (5, 4): 0.5625, (6, 4): 0.25, (7, 4): 0.0625}
        check("Proportional Mod weights as Alias (n = 3 along U, Falloff 1 and 2)", got == [want1, want2], str(got))
    finally:
        for ch in list(so.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(so, do_unlink=True)


def t_unify_alias():
    """Unify Surface Orientation as Alias 2027.1 (alias_check/UNIFY_2027.md, AlToolUnifyNormals): sets connected by
    shared edges (gap < 0.2 mm, a corner alone does not connect) follow their first picked surface. Box and flat
    strip as measured in Alias; a trimmed surface turned with each operation keeps its trimmed region."""
    se = sys.modules[M + ".surfedit"]
    obs = []

    def quad(name, p00, p10, p01, p11, loops=None):
        pts = [tuple(c * k for c in p) for p in (p00, p01, p10, p11)]
        ob = root.create_cage("SMOKE_" + name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        if loops:
            ob["sc_trim"] = json.dumps({"loops": loops})
        root.rebuild_display(ob)
        obs.append(ob)
        return ob

    def nrm(ob):
        s = se.sworld(ob)
        P = np.array(s[6]).reshape(s[4], s[5], 3)
        n = np.cross(P[1, 0] - P[0, 0], P[0, 1] - P[0, 0])
        return tuple(int(round(x)) for x in n / np.linalg.norm(n))
    try:
        P = lambda x, y, z: (500 + x, y, z)
        B = {"yp": quad("ub_yp", P(0, 100, 0), P(100, 100, 0), P(0, 100, 100), P(100, 100, 100)),
             "ym": quad("ub_ym", P(0, 0, 0), P(100, 0, 0), P(0, 0, 100), P(100, 0, 100)),
             "xp": quad("ub_xp", P(100, 0, 0), P(100, 0, 100), P(100, 100, 0), P(100, 100, 100)),
             "xm": quad("ub_xm", P(0, 0, 0), P(0, 0, 100), P(0, 100, 0), P(0, 100, 100)),
             "top": quad("ub_top", P(0, 0, 100), P(0, 100, 100), P(100, 0, 100), P(100, 100, 100)),
             "bot": quad("ub_bot", P(0, 0, 0), P(0, 100, 0), P(100, 0, 0), P(100, 100, 0))}
        A = [quad("ua3", (200, 0, 0), (300, 0, 0), (200, 100, 0), (300, 100, 0)),
             quad("ua2", (100, 0, 0), (100, 100, 0), (200, 0, 0), (200, 100, 0)),
             quad("ua1", (0, 0, 0), (100, 0, 0), (0, 100, 0), (100, 100, 0))]
        g = [quad("ug_a", (0, 300, 0), (100, 300, 0), (0, 400, 0), (100, 400, 0)),
             quad("ug_b", (100.19, 300, 0), (100.19, 400, 0), (200.19, 300, 0), (200.19, 400, 0)),
             quad("ug_c", (0, 500, 0), (100, 500, 0), (0, 600, 0), (100, 600, 0)),
             quad("ug_d", (100.21, 500, 0), (100.21, 600, 0), (200.21, 500, 0), (200.21, 600, 0)),
             quad("uk_a", (0, 700, 0), (100, 700, 0), (0, 800, 0), (100, 800, 0)),
             quad("uk_b", (100, 800, 0), (100, 900, 0), (200, 800, 0), (200, 900, 0))]
        ctx.view_layer.update()
        pick(list(B.values()) + A + g)
        bpy.ops.surfcore.unify_normals()
        want = {"yp": (0, -1, 0), "ym": (0, 1, 0), "xp": (-1, 0, 0), "xm": (1, 0, 0), "top": (0, 0, -1), "bot": (0, 0, 1)}
        got = {n: nrm(o) for n, o in B.items()}
        check("Unify as Alias: closed box follows its first pick (inward)", got == want, str(got))
        check("Unify as Alias: flat strip follows its first pick", [nrm(o) for o in A] == [(0, 0, 1)] * 3,
              str([nrm(o) for o in A]))
        check("Unify as Alias: 0.19 mm gap connects, 0.21 mm and a corner do not",
              [nrm(o) for o in g] == [(0, 0, 1), (0, 0, 1), (0, 0, 1), (0, 0, -1), (0, 0, 1), (0, 0, -1)],
              str([nrm(o) for o in g]))
        ok = True
        for op in ("SWAP_UV", "REVERSE_U", "REVERSE_V"):
            a = quad("ut_ref_" + op, (0, 1000, 0), (100, 1000, 0), (0, 1100, 0), (100, 1100, 0))
            t = quad("ut_" + op, (100, 1000, 0), (100, 1100, 0), (200, 1000, 0), (200, 1100, 0),
                     loops=[[[0.0, 0.0], [0.6, 0.0], [0.6, 1.0], [0.0, 1.0]]])
            S0 = se.sworld(t)
            before = np.array(sc.surface_eval(S0, [tuple(p) for p in se.current_loops(t)[0]])[0])
            ctx.view_layer.update()
            pick([a, t])
            bpy.ops.surfcore.unify_normals(op=op)
            after = np.array(sc.surface_eval(se.sworld(t), [tuple(p) for p in se.current_loops(t)[0]])[0])
            same = all(np.min(np.linalg.norm(after - p, axis=1)) < 1e-9 for p in before)
            ok = ok and nrm(t) == (0, 0, 1) and same
        check("Unify: Swap UV / Reverse U / Reverse V keep the trimmed region", ok)
    finally:
        for ob in obs:
            for ch in list(ob.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(ob, do_unlink=True)


def t_shell_stitch_alias():
    """Shell Stitch as Alias 2027.1 (alias_check/SHELL_STITCH_2027.md, AlToolStitch with the UI's tolerance 0.2 mm):
    one shell per set connected along edges; a 0.3 mm gap and a lone surface give shells of their own."""
    obs = []

    def quad(name, p00, p10, p01, p11):
        pts = [tuple(c * k for c in p) for p in (p00, p01, p10, p11)]
        ob = root.create_cage("SMOKE_" + name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        obs.append(ob)
        return ob
    colls = set()
    try:
        a1 = quad("st_a1", (0, 0, 0), (100, 0, 0), (0, 100, 0), (100, 100, 0))
        a2 = quad("st_a2", (100, 0, 0), (100, 100, 0), (200, 0, 0), (200, 100, 0))
        b1 = quad("st_b1", (0, 300, 0), (100, 300, 0), (0, 400, 0), (100, 400, 0))
        b2 = quad("st_b2", (100.3, 300, 0), (100.3, 400, 0), (200.3, 300, 0), (200.3, 400, 0))
        c = quad("st_c", (0, 600, 0), (100, 600, 0), (0, 700, 0), (100, 700, 0))
        ctx.view_layer.update()
        pick([a1, a2, b1, b2, c])
        bpy.ops.surfcore.shell_stitch(keep_originals=False)
        sh = [o.get("sc_shell") for o in (a1, a2, b1, b2, c)]
        colls = {x for x in sh if x}
        check("Shell Stitch as Alias: one shell per connected set (4 shells; 0.3 mm gap apart, a lone surface its own)",
              len(colls) == 4 and sh[0] == sh[1] and len({sh[0], sh[2], sh[3], sh[4]}) == 4, str(sh))
        # Keep Originals (Alias default on): the shells are made of copies, the picked surfaces stay as they were
        d1 = quad("st_d1", (0, 900, 0), (100, 900, 0), (0, 1000, 0), (100, 1000, 0))
        d2 = quad("st_d2", (100, 900, 0), (100, 1000, 0), (200, 900, 0), (200, 1000, 0))
        home = {o.name: [c_.name for c_ in o.users_collection] for o in (d1, d2)}
        seen = {o.name for o in bpy.data.objects}
        pick([d1, d2])
        r = bpy.ops.surfcore.shell_stitch()
        new = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o) and not o.get("sc_display")]
        obs.extend(new)
        nsh = {o.get("sc_shell") for o in new}
        colls |= {x for x in nsh if x}
        ok = (r == {'FINISHED'} and len(new) == 2 and len(nsh) == 1 and None not in nsh
              and all("sc_shell" not in o for o in (d1, d2))
              and all([c_.name for c_ in o.users_collection] == home[o.name] for o in (d1, d2))
              and sorted(o.name for o in new) == sorted([d1.name + "#2", d2.name + "#2"])
              and all(o.select_get() for o in new) and not d1.select_get())
        check("Shell Stitch Keep Originals (Alias default): one shell of copies (name#2), the originals untouched",
              ok, (r, [o.name for o in new], nsh, home, [o.select_get() for o in new], d1.select_get()))
        # Shell Unstitch Keep Originals (Alias 2027 help): the shell stays, its surfaces come out as copies
        shell_surf = new[0]
        sname = shell_surf.get("sc_shell")
        seen = {o.name for o in bpy.data.objects}
        pick([shell_surf])
        r = bpy.ops.surfcore.shell_unstitch(keep_originals=True)
        out = [o for o in bpy.data.objects if o.name not in seen and root.is_surface(o) and not o.get("sc_display")]
        obs.extend(out)
        ok = (r == {'FINISHED'} and len(out) == 2 and all("sc_shell" not in o for o in out)
              and all(o.get("sc_shell") == sname for o in new) and sname in bpy.data.collections
              and all(sname not in [c_.name for c_ in o.users_collection] for o in out))
        check("Shell Unstitch Keep Originals: the shell kept, two copies out of it", ok,
              (r, [o.name for o in out], [o.get("sc_shell") for o in new]))
        # Shell Unstitch as Alias 2027.1 (alias_check/SHELL_UNSTITCH_2027.md, Keep Originals off): the shell goes, its
        # surfaces come out in a new group <shell>#2 (picked), named <shell>_xshell, <shell>_xshell#2 in shell order
        sa = sh[0]
        order = [o for o in bpy.data.collections[sa].objects if o.get("sc_shell") == sa]
        cv0 = [tuple(round(x, 9) for row in o.matrix_world for x in row) for o in (a1, a2)]
        pick([a1])
        r = bpy.ops.surfcore.shell_unstitch()
        g = bpy.data.objects.get(sa + "#2")
        if g is not None:
            obs.append(g)
        ctx.view_layer.update()
        cv1 = [tuple(round(x, 9) for row in o.matrix_world for x in row) for o in (a1, a2)]
        ok = (r == {'FINISHED'} and g is not None and g.get("sc_group") and sa not in bpy.data.collections
              and [o.name for o in order] == [sa + "_xshell", sa + "_xshell#2"]
              and all(o.parent == g and "sc_shell" not in o and o.select_get() for o in (a1, a2))
              and g.select_get() and cv0 == cv1)
        check("Shell Unstitch as Alias: shell gone, group shell#2 picked, surfaces shell_xshell / shell_xshell#2",
              ok, (r, g and g.name, [o.name for o in order], [o.parent and o.parent.name for o in (a1, a2)],
                   sa in bpy.data.collections, cv0 == cv1))
    finally:
        for ob in obs:
            for ch in list(ob.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(ob, do_unlink=True)
        for n in colls:
            cl = bpy.data.collections.get(n)
            if cl is not None and not cl.objects and not cl.children:
                bpy.data.collections.remove(cl)


def t_duplicate_mirror_alias():
    """Edit > Duplicate > Mirror as Alias 2027.1 (alias_check/MIRROR_2027.md, AlToolMirror defaults = the UI's: across
    XZ, Reverse Normals None): CVs reflected, knots and parametrisation kept, copies named name#2."""
    se = sys.modules[M + ".surfedit"]
    grid = [((10 + 30 * i + 3 * j), (20 + 25 * j + (5 if i == 2 else 0)), (4 * i * j % 7)) for i in range(4) for j in range(5)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 2.5, 2.5, 2.5, 2.5], 4, 5,
         [tuple(c * k for c in p) for p in grid], None)
    so = root.create_cage("SMOKE_mi_srf", S, [ctx.collection])
    root.rebuild_display(so)
    P = [(10, 20, 0), (40, 60, 10), (80, 50, 5), (120, 90, 0)]
    co = ce.new_curve(ctx, "SMOKE_mi_crv", (3, [0, 0, 0, 0, 2, 2, 2, 2], [tuple(v * k for v in p) for p in P], None))
    obs = [so, co]
    try:
        ctx.view_layer.update()
        pick([so, co])
        bpy.ops.surfcore.duplicate_mirror()
        ms, mc = bpy.data.objects.get("SMOKE_mi_srf#2"), bpy.data.objects.get("SMOKE_mi_crv#2")
        obs += [o for o in (ms, mc) if o is not None]
        ok = ms is not None and mc is not None
        if ok:
            T = se.sworld(ms)
            want = np.array([(x, -y, z) for x, y, z in grid], float)
            ok_s = (T[0], T[1], list(T[2]), list(T[3]), T[4], T[5]) == (3, 3, list(S[2]), list(S[3]), 4, 5) and                 np.allclose(np.array(T[6]) / k, want, atol=1e-6)
            C = ce.world(mc)
            ok_c = list(C[1]) == [0, 0, 0, 0, 2, 2, 2, 2] and np.allclose(np.array(C[2]) / k, [(x, -y, z) for x, y, z in P], atol=1e-6)
            ok = ok_s and ok_c
        check("Duplicate Mirror as Alias: XZ, CVs reflected, knots and parametrisation kept, names #2", ok,
              f"{[o.name for o in obs]}")
    finally:
        for ob in obs:
            for ch in list(ob.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(ob, do_unlink=True)


def t_nurbs_to_bezier_alias():
    """NURBS to Bezier as Alias 2027.1 (alias_check/NURBS_TO_BEZIER_2027.md, UI, 2026-12-08): a 2 x 2 span bicubic
    gives 4 surfaces named surface, surface#2 ... in the order (u0, v0), (u1, v0), (u0, v1), (u1, v1), each keeping its
    span's knot range; the original is kept (Keep Originals on)."""
    K = [0, 0, 0, 0, 1, 2, 2, 2, 2]
    grid = [(250 + 50 * i, -300 + 50 * j, 20 * math.sin(1.1 * i) * math.cos(0.9 * j)) for i in range(5) for j in range(5)]
    so = root.create_cage("SMOKE_bz_srf", (3, 3, K, K, 5, 5, [tuple(c * k for c in p) for p in grid], None),
                          [ctx.collection])
    root.rebuild_display(so)
    obs = [so]
    try:
        ctx.view_layer.update()
        pick([so])
        before_bz = set(bpy.data.objects.keys())
        bpy.ops.surfcore.to_bezier()
        made = [o for o in ctx.selected_objects if o.name not in before_bz and o.get("sc_surface")]
        obs += made
        # Alias: (knots u, knots v, first CV, last CV) per patch, in creation order
        want = [((0, 1), (0, 1), (250, -300, 0.0), (350, -200, -2.165)),
                ((1, 2), (0, 1), (350, -300, 11.7523), (450, -200, 3.506)),
                ((0, 1), (1, 2), (250, -200, 0.0), (350, -100, -10.5389)),
                ((1, 2), (1, 2), (350, -200, -2.165), (450, -100, 17.0671))]
        made.sort(key=lambda o: 1 if o.name == "surface" else int(o.name.split("#")[1]) if "#" in o.name else 99)
        ok = len(made) == 4 and bpy.data.objects.get("SMOKE_bz_srf") is not None and             all(o.name.startswith("surface") for o in made)
        err = 0.0
        if ok:
            for o, (wu, wv, c0, c1) in zip(made, want):
                T = se_mod().sworld(o)
                ok = ok and (T[2][0], T[2][-1]) == wu and (T[3][0], T[3][-1]) == wv and T[4] == 4 and T[5] == 4
                P = np.array(T[6]) / k
                err = max(err, float(np.abs(P[0] - c0).max()), float(np.abs(P[-1] - c1).max()))
        check("NURBS to Bezier as Alias: 4 patches named surface..., Alias' order and knot ranges, original kept",
              ok and err < 1e-3, (ok, err, [o.name for o in made]))
    finally:
        for ob in obs:
            for ch in list(ob.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(ob, do_unlink=True)


def se_mod():
    return sys.modules[M + ".surfedit"]


def t_blend_continuity_alias():
    """Blend Curve Create's constraint pairs as Alias 2027.1 (alias_check/blend_continuity_2027.json, Relaxed, Curve
    Degree 5, Uniform): degree 5, 1 span up to G2 / G2, 2 spans with one G3 side, 3 with two; the CVs as Alias'."""
    CASES = (
        ([(60, 100, 0), (78.20705, 100, 0), (96.414101, 100, 0), (114.621151, 103.017788, 0)],
         [(200.215523, 164.247805, 0), (201.275382, 182.83187, 0), (203.870208, 201.415935, 0), (208, 220, 0)]),
        ([(60, 100, 0), (78.20705, 100, 0), (96.414101, 100, 0), (114.621151, 102.263341, 3.772235)],
         [(200.188583, 162.548683, 33.290483), (201.115959, 173.699122, 47.627805), (203.386432, 184.849561, 61.197644), (207, 196, 74)]),
    )
    ALIAS = {
        "G0G1": ([(114.621151, 103.017788, 0), (148.097242, 114.331039, 0), (173.397674, 126.110421, 0), (190.523514, 138.355856, 0), (199.463886, 151.068261, 0), (200.215523, 164.247805, 0)], [(114.621151, 102.263341, 3.772235), (148.179264, 118.454101, 5.397478), (173.518029, 132.578714, 9.161091), (190.638519, 144.637443, 15.062785), (199.529799, 154.627711, 23.105634), (200.188583, 162.548683, 33.290483)]),
        "G1G3": ([(114.621151, 103.017788, 0), (131.175091, 105.761577, 0), (163.584447, 112.754597, 0), (200.105121, 122.443823, 0), (199.339342, 137.177038, 0), (199.674073, 154.75377, 0), (200.215523, 164.247805, 0)], [(114.621151, 102.263341, 3.772235), (131.108692, 104.312928, 7.188214), (163.426479, 114.336121, 10.516897), (199.883237, 140.064557, 3.486128), (199.443936, 148.225225, 14.61805), (199.774343, 157.568014, 26.886299), (200.188583, 162.548683, 33.290483)]),
        "G3G3": ([(114.621151, 103.017788, 0), (125.626685, 104.841937, 0), (146.338506, 110.112613, 0), (175.361924, 123.742657, 0), (199.769968, 132.156311, 0), (199.479428, 146.147007, 0), (199.854887, 157.924247, 0), (200.215523, 164.247805, 0)], [(114.621151, 102.263341, 3.772235), (125.581117, 103.625788, 6.042981), (145.896397, 107.51811, 12.530184), (173.427281, 117.26218, 28.7703), (199.771568, 146.899344, 12.66299), (199.606665, 153.163281, 21.109137), (199.912311, 159.226898, 29.019305), (200.188583, 162.548683, 33.290483)]),
        "G3G0": ([(114.621151, 103.017788, 0), (123.939819, 104.562342, 0), (142.364132, 108.933688, 0), (160.261132, 116.48152, 0), (176.972629, 131.181784, 0), (192.647047, 152.143919, 0), (200.215523, 164.247805, 0)], [(114.621151, 102.263341, 3.772235), (123.992185, 103.428266, 5.713777), (142.290365, 106.702233, 11.170389), (159.531376, 112.225516, 20.37586), (176.278283, 127.059408, 26.379803), (192.325484, 149.389651, 31.267213), (200.188583, 162.548683, 33.290483)]),
        "G0G0": ([(114.621151, 103.017788, 0), (131.740166, 115.263892, 0), (148.85901, 127.509874, 0), (165.977664, 139.755719, 0), (183.096508, 152.001701, 0), (200.215523, 164.247805, 0)], [(114.621151, 102.263341, 3.772235), (131.734777, 114.320509, 9.675933), (148.848234, 126.377556, 15.579572), (165.961499, 138.434469, 21.483146), (183.074956, 150.491516, 27.386785), (200.188583, 162.548683, 33.290483)]),
    }
    cu = lambda pts: sc.curve_from_cvs([tuple(c * k for c in p) for p in pts], 3, "uniform")
    worst, shapes = 0.0, []
    for pair, rows in ALIAS.items():
        for (a, b), want in zip(CASES, rows):
            d, kn, P, w = sc.blend_curve(cu(a), "end", cu(b), "start", pair[:2], pair[2:], 1.0, 1.0, tight=False, degree=5)
            shapes.append((d, len(P)) == (5, len(want)))
            if len(P) == len(want):
                worst = max([worst] + [math.dist([c / k for c in p], q) for p, q in zip(P, want)])
            else:
                worst = 1e9
    check("Blend Curve G0/G1, G1/G3, G3/G3, G3/G0, G0/G0 as Alias 2027.1 (curved, planar and spatial ends): degree 5, "
          "Alias' spans, CVs within 1e-4 mm", all(shapes) and worst < 1e-4, f"{worst:.2e} mm")
    # Alias' Blend Curve Toolbox buttons on its G2 / G2 blend (read over the MCP): Degree 7 / 3 / 2, Shape Type Tight
    TBX = (
        (7, False, [(114.621151, 100.0), (139.00759, 100.0), (159.763184, 100.0), (177.243539, 109.661654), (187.160637, 117.124296), (200.0, 130.278308), (200.0, 145.896946), (200.0, 164.247805)]),
        (3, False, [(114.621151, 100.0), (133.508951, 100.0), (168.583352, 100.0), (200.0, 123.786767), (200.0, 150.035259), (200.0, 164.247805)]),
        (2, False, [(114.621151, 100.0), (135.258679, 100.0), (172.620063, 121.495724), (200.0, 149.267611), (200.0, 164.247805)]),
        (5, True, [(114.621151, 100.0), (143.844107, 100.0), (170.121971, 100.0), (200.0, 122.483295), (200.0, 142.257455), (200.0, 164.247805)]),
    )
    A = sc.curve_from_cvs([(60 * k, 100 * k, 0), (114.621151 * k, 100 * k, 0)], 1, "uniform")
    B = sc.curve_from_cvs([(200 * k, 164.247805 * k, 0), (200 * k, 220 * k, 0)], 1, "uniform")
    worst = 0.0
    for dg, tight, want in TBX:
        d, kn, P, w = sc.blend_curve(A, "end", B, "start", "G2", "G2", 1.0, 1.0, tight=tight, degree=dg)
        worst = max([worst] + [math.dist((p[0] / k, p[1] / k), q) for p, q in zip(P, want)]) if len(P) == len(want) else 1e9
    check("Blend Curve Toolbox Degree 7 / 3 / 2 and Shape Type Tight as Alias 2027.1's buttons: within 1e-5 mm", worst < 1e-5, f"{worst:.2e} mm")
    # the operator's continuity options reach the rule: G0 / G1 between the first case's curves
    ca = ce.new_curve(ctx, "SMOKE_bc_a", cu(CASES[0][0]))
    cb = ce.new_curve(ctx, "SMOKE_bc_b", cu(CASES[0][1]))
    pick([ca, cb])
    seen = {o.name for o in bpy.data.objects}
    bpy.ops.surfcore.blend_curve('EXEC_DEFAULT', continuity_a="G0", continuity_b="G1")
    new = [o for o in bpy.data.objects if o.name not in seen and o.type == 'CURVE']
    flat = list(new[0].get("sc_cv", [])) if len(new) == 1 else []
    pts = [(new[0].matrix_world @ mathutils.Vector(flat[i:i + 3])) / k for i in range(0, len(flat), 3)]
    for o in new:
        bpy.data.objects.remove(o)
    want = ALIAS["G0G1"][0]
    err = max((math.dist(p, q) for p, q in zip(pts, want)), default=1e9) if len(pts) == len(want) else 1e9
    check("Blend Curve operator, Start G0 / End G1: Alias' 6 CVs within 1e-4 mm", err < 1e-4, f"{len(pts)} CVs, {err:.2e}")


def t_break_join_keypoint():
    """Keypoint Curve Toolbox > Break Curve at Keypoint / Join Curves (Alias 2027 help): a click on a curve breaks it at
    the nearest keypoint (a polyline's corner, a regular curve's edit point); a click on the point where two curves
    end joins them into one."""
    pts = [(0, 3000, 0), (100, 3000, 0), (100, 3100, 0), (200, 3150, 0)]
    for p in pts:
        cu.add_point(ctx, "POLY", tuple(v * k for v in p))
    a = cu.building(ctx)
    cu.finish(ctx)
    a.name = "SMOKE_kp_poly"
    pick([a], {a.name: (100 * k, 3090 * k, 0.0)})        # clicked near the corner (100, 3100)
    bpy.ops.surfcore.curve_break_keypoint('EXEC_DEFAULT')
    b = bpy.data.objects.get(a.name + "#2")              # Alias 2027.1 names the second piece name#2
    ca = ce.world(a)
    ok = b is not None and len(ca[2]) == 3 and np.allclose(np.array(ca[2][-1]) / k, (100, 3100, 0), atol=1e-9)
    ok = ok and np.allclose(np.array(ce.world(b)[2][0]) / k, (100, 3100, 0), atol=1e-9) and len(ce.world(b)[2]) == 2
    check("Break Curve at Keypoint: the polyline splits at the clicked corner", ok)
    pick([a], {a.name: (100 * k, 3100 * k, 0.0)})
    bpy.ops.surfcore.curve_join_keypoint('EXEC_DEFAULT')
    j = bpy.data.objects.get("SMOKE_kp_poly")
    cj = ce.world(j) if j else None
    check("Join Curves: clicking the shared point joins the two pieces into one (degree 3, the corners kept)",
          cj is not None and cj[0] == 3 and len(cj[2]) == 10 and "SMOKE_kp_poly#2" not in bpy.data.objects
          and np.allclose(np.array(cj[2][::3]) / k, np.array(pts, dtype=float), atol=1e-9))
    # Alias 2027.1 (alias_check/KEYPOINT_JOIN_2027.md): two lines joined at their shared point, the second one picked:
    # degree 3, starts at the picked line's free end, each line one span (knots 0 1 2), C0 at the joint
    J = (114.621151 * k, 100 * k, 0.0)
    la = (1, [0.0, 0.0, 1.0, 1.0], [(60 * k, 100 * k, 0.0), J], None)
    lb = (1, [0.0, 0.0, 1.0, 1.0], [J, (150 * k, 130 * k, 0.0)], None)
    d_, kn_, P_, w_ = ce.keypoint_join(lb, la, J)
    al = [(150, 130), (138.20705, 120), (126.414101, 110), (114.621151, 100), (96.414101, 100), (78.20705, 100), (60, 100)]
    check("Join Curves as Alias 2027.1: degree 3, Alias' 7 CVs and knots 0 1 2 (full at the joint)",
          d_ == 3 and len(P_) == 7 and np.allclose([kn_[i] for i in range(len(kn_))], [0, 0, 0, 0, 1, 1, 1, 2, 2, 2, 2])
          and max(math.dist((p[0] / k, p[1] / k), q) for p, q in zip(P_, al)) < 1e-5, (d_, kn_, len(P_)))
    # Alias 2027.1: that joined curve broken at the joint: two cubic lines, each with knots 0 .. 1
    pa_, pb_ = ce.alias_pieces((d_, kn_, P_, w_), *sc.curve_split((d_, kn_, P_, w_), 0.5))
    al_a = [(150, 130), (138.20705, 120), (126.414101, 110), (114.621151, 100)]
    al_b = [(114.621151, 100), (96.414101, 100), (78.20705, 100), (60, 100)]
    ok = all(abs(x[1][0]) < 1e-12 and abs(x[1][-1] - 1) < 1e-12 and len(x[2]) == 4 for x in (pa_, pb_))
    ok = ok and max(math.dist((p[0] / k, p[1] / k), q) for x, al_ in ((pa_, al_a), (pb_, al_b)) for p, q in zip(x[2], al_)) < 1e-5
    check("Break Curve at Keypoint as Alias 2027.1: two pieces with Alias' CVs, each with parameters 0 .. 1", ok)
    r = mk("kp_reg", [(0, 3200, 0), (50, 3260, 0), (100, 3200, 0), (150, 3260, 0), (200, 3200, 0)])
    knots = ce.world(r)[1]
    want = sc.curve_eval(ce.world(r), float(knots[4]), 0)[0]        # the edit point at the 2nd interior knot
    pick([r], {r.name: tuple(np.array(want) + np.array((0, 2 * k, 0)))})
    bpy.ops.surfcore.curve_break_keypoint('EXEC_DEFAULT')
    check("Break Curve at Keypoint: a regular curve splits at the clicked edit point",
          np.allclose(ce.world(r)[2][-1], want, atol=1e-9 * k + 1e-12) and (r.name + "#2") in bpy.data.objects)


def t_new_cos_alias():
    """New Curve on Surface as Alias 2027.1 (alias_check/NEW_COS_2027.md, uv points typed in its prompt line): degree 3
    through the points in (u, v), knots at the uv chord lengths (or 0 1 2 ...), natural ends; Alias' uv CVs."""
    cs = sys.modules[M + ".cos"]
    errs = []
    for pts, sp, want in (
            ([(0.3, 0.4), (0.8, 0.9), (1.3, 0.7), (1.7, 1.5)], "CHORD",
             [(0.3, 0.4), (0.444924, 0.65846), (0.700218, 1.113758), (1.486589, 0.427821), (1.617985, 1.087953), (1.7, 1.5)]),
            ([(0.002476, 0.814045), (0.2, 1.6), (1.0, 1.2), (1.8, 1.7)], "CHORD",
             [(0.002476, 0.814045), (0.022917, 1.189523), (0.065918, 1.979413), (1.069027, 0.865794), (1.552052, 1.417035),
              (1.8, 1.7)]),
            ([(0.3, 0.4), (0.8, 0.9), (1.3, 0.7), (1.7, 1.5)], "UNIFORM",
             [(0.3, 0.4), (0.464444, 0.651111), (0.793333, 1.153333), (1.326667, 0.386667), (1.575556, 1.128889), (1.7, 1.5)])):
        c = cs.uv_curve(pts, 3, sp)
        errs.append(max(abs(p[i] - w[i]) for p, w in zip(c[2], want) for i in (0, 1)) if len(c[2]) == len(want) else 1e9)
    c = cs.uv_curve([(0.3, 0.4), (0.8, 0.9), (1.3, 0.7), (1.7, 1.5)], 3, "CHORD")
    kn_ok = [round(x, 6) for x in sorted(set(c[1]))] == [0.0, 0.707107, 1.245623, 2.14005]
    check("New Curve on Surface as Alias: uv chord knots, natural ends, Alias' uv CVs (Chord x 2, Uniform) within 1e-6",
          kn_ok and max(errs) < 1e-6, (kn_ok, errs))


def t_navigate_alias():
    """Shift+Alt navigation with Alias' Mouse Button Mapping (navigate.py; alias_check/NAVIGATE_2027.md): the turn axes
    and angles of 200 px drags measured in Alias 2027.1 from one camera (eye, view, up in cm), the twist and the dolly."""
    nv = sys.modules[M + ".navigate"]
    V = mathutils.Vector
    eye, view, up = V((102.08091, 171.08443, 383.06009)), V((74.03107, 37.46396, 45.37207)), V((102.05922, 172.01378, 381.91986))
    f = (view - eye).normalized()
    r = f.cross(up - eye).normalized()
    u = r.cross(f)
    q0 = mathutils.Matrix((r, u, -f)).transposed().to_quaternion()      # Blender's view rotation: columns right, up, back

    def turn(q1):
        d = q1 @ q0.inverted()
        ang, ax = math.degrees(d.angle), d.axis
        if ang > 180.0:
            ang, ax = 360.0 - ang, -ax
        return ang, ax
    w = 180.0 * 200 / 15.67                 # Alias: 180 deg per view width / height (its view about 2300 x 1400 px)
    h = 180.0 * 200 / 25.77
    errs = {}
    for name, q1, ang_a, ax_a in (
            ("Azimuth/Twist horizontal", nv.tumble(q0, 200, 0, w, h, "AZIMUTH_TWIST"), 15.67, (-0.026, -0.929, 0.37)),
            ("Tumble/Zoom horizontal", nv.tumble(q0, 200, 0, w, h, "TUMBLE_ZOOM"), 15.67, (0.0, 0.0, -1.0)),
            ("vertical (both)", nv.tumble(q0, 0, -200, w, h, "TUMBLE_ZOOM"), 25.77, (-0.997, 0.053, 0.062)),
            ("Azimuth/Twist vertical", nv.tumble(q0, 0, -200, w, h, "AZIMUTH_TWIST"), 25.77, (-0.997, 0.053, 0.062)),
            ("twist", nv.twist(q0, 200), 28.21, (-0.218, -0.396, -0.892))):
        ang, ax = turn(q1)
        errs[name] = (round(abs(ang - ang_a), 3), round((ax - V(ax_a)).length, 3))
    turns_ok = all(e[0] < 0.05 for e in errs.values()) and all(
        e[1] < (0.16 if n == "twist" else 0.01) for n, e in errs.items())
    d = 364.25
    dl = {"AT horizontal": nv.dolly(d, nv.dolly_amount(200, 0, "AZIMUTH_TWIST")),
          "AT down": nv.dolly(d, nv.dolly_amount(0, -200, "AZIMUTH_TWIST")),
          "TZ right": nv.dolly(d, nv.dolly_amount(200, 0, "TUMBLE_ZOOM")),
          "TZ down": nv.dolly(d, nv.dolly_amount(0, -200, "TUMBLE_ZOOM"))}
    dolly_ok = dl["AT horizontal"] == d and dl["AT down"] > d and dl["TZ right"] < d and dl["TZ down"] > d
    p = ctx.preferences.addons[M].preferences
    pref_ok = p.bl_rna.properties["navigate"].default == "AZIMUTH_TWIST" and \
        [i.identifier for i in p.bl_rna.properties["navigate"].enum_items] == ["AZIMUTH_TWIST", "TUMBLE_ZOOM"]
    km = ctx.window_manager.keyconfigs.addon.keymaps.get("3D View")
    binds = {(i.type, i.shift, i.alt, i.ctrl): i.idname for i in km.keymap_items} if km else {}
    keys_ok = binds.get(('LEFTMOUSE', True, True, False)) == "surfcore.view_tumble" and \
        binds.get(('RIGHTMOUSE', True, True, False)) == "surfcore.view_dolly" and \
        binds.get(('MIDDLEMOUSE', True, True, False)) == "view3d.move"
    check("Navigate as Alias: Azimuth/Twist turns about the view's up axis, Tumble/Zoom about world Z, vertical about "
          "the view's right axis (Alias' axes within 0.01, angles 0.05 deg), twist about the view axis (Alias within 0.16)",
          turns_ok, errs)
    # orthographic views tumble too (user request 2026-12-13), a turned Top view becomes a user view, still orthographic
    area = next((a for a in ctx.screen.areas if a.type == 'VIEW_3D'), None)
    ortho_ok = None
    if area:
        rv = area.spaces.active.region_3d
        keep = (rv.view_perspective, rv.view_rotation.copy(), rv.view_distance, rv.is_orthographic_side_view)
        rv.view_perspective = 'ORTHO'
        rv.view_rotation = mathutils.Quaternion()           # looking down -Z: Top
        rv.is_orthographic_side_view = True
        Ctx = type("Ctx", (), {})
        c = Ctx()
        c.region_data = rv
        ortho_ok = nv._orbitable(c)
        nv._leave_side_view(rv)
        rv.view_rotation = nv.tumble(rv.view_rotation, 200, 0, w, h, "TUMBLE_ZOOM")
        ortho_ok = ortho_ok and not rv.is_orthographic_side_view and rv.view_perspective == 'ORTHO' and \
            abs(math.degrees(rv.view_rotation.angle) - 15.67) < 0.05
        rv.view_perspective = 'CAMERA'
        ortho_ok = ortho_ok and not nv._orbitable(c)
        rv.view_perspective, rv.view_rotation, rv.view_distance = keep[0], keep[1], keep[2]
        rv.is_orthographic_side_view = keep[3]
    check("Navigate: orthographic views tumble too and stay orthographic (Top becomes a user view); camera views "
          "keep Blender's rotate", ortho_ok, ortho_ok)
    check("Navigate: Shift+Alt+right dollies (Azimuth/Twist vertical only; Tumble/Zoom right / up = in, down = out), "
          "the preference (default Azimuth/Twist) and the Shift+Alt binds", dolly_ok and pref_ok and keys_ok,
          (dl, pref_ok, keys_ok))


def t_arrays():
    """Transform > Array, Path Array, Surface Array (arrays.py; Alias' option boxes and results in
    alias_check/ARRAY_2027.md): positions, orientation, scales, copies as real Surfcore objects, history."""
    made = []

    def plate(name, x0, x1, y0, y1, slope=0.0):
        pts = [(x * k, y * k, slope * x * k) for x in (x0, x1) for y in (y0, y1)]
        ob = root.create_cage("SMOKE_arr_" + name, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(ob)
        made.append(ob)
        return ob

    def run_tool(op, obs, where=None, **kw):
        seen = {o.name for o in bpy.data.objects}
        pick(obs, where)
        r = op('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
        made.extend(new)
        return r, new

    def at(o):
        return np.array(o.matrix_world.translation, dtype=float) / k

    def drop(obs):
        for o in obs:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
            made.remove(o)

    try:
        src = plate("src", -2, 2, -1, 1)
        # Array, linear, Alias' defaults (alias_check/ARRAY_2027.md): Axis 1 / 2 Number 5, Spacing 100 mm; the original
        # is the first corner: 24 copies
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src])
        got = sorted((round(float(at(o)[0]), 4), round(float(at(o)[1]), 4)) for o in cps)
        want = sorted((100.0 * i, 100.0 * j) for i in range(5) for j in range(5) if (i, j) != (0, 0))
        real = all(root.is_surface(o) and root.display_child(o) is not None
                   and root.display_child(o).data is not root.display_child(src).data
                   and json.loads(o.get("sc_build", "{}")).get("tool") == "ARRAYCOPY" for o in cps)
        check("Array linear (Alias defaults: Number 5 x 5, Spacing 100 mm): 24 copies, the original at the corner",
              r == {'FINISHED'} and len(cps) == 24 and np.allclose(got, want, atol=1e-3), f"{len(cps)} {got[:3]}")
        check("Array copies are Surfcore surfaces with their own display and an ARRAYCOPY history link", real)
        src.location.x += 5 * k
        ctx.view_layer.update()
        st.update_builds_using(src.name)
        got2 = sorted((round(float(at(o)[0]), 4), round(float(at(o)[1]), 4)) for o in cps)
        check("Array history: the original moves 5 mm in X, every copy moves with it",
              np.allclose(np.array(got2) - np.array(want), [[5.0, 0.0]] * 24, atol=1e-3), str(got2[:2]))
        src.location.x -= 5 * k
        ctx.view_layer.update()
        drop(cps)
        # Array linear with Alias 2027.1's other options (alias_check/ARRAY_2027.md): Axis 1 Number 3, Offset 30,
        # Scale 1.5, Mirror; Axis 2 Number 3, Offset 20, Scale 2; Scale Position: Alias' 14 copies (x, y, scale)
        sv = (src.matrix_world.translation.x, src.matrix_world.translation.y)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], number_1=3, offset_1=30 * k, scale_1=1.5, mirror_1=True,
                          number_2=3, offset_2=20 * k, scale_2=2.0, scale_position=True)
        got = sorted((round(float(at(o)[0]) - sv[0] / k, 3), round(float(at(o)[1]) - sv[1] / k, 3),
                      round(float(o.matrix_world.to_scale().x), 4)) for o in cps)
        want = sorted([(-250.0, 40.0, 1.5), (-220.0, 165.0, 2.25), (-190.0, 340.0, 3.0), (-112.5, 20.0, 1.25),
                       (-82.5, 145.0, 1.875), (-52.5, 320.0, 2.5), (30.0, 125.0, 1.5), (60.0, 300.0, 2.0),
                       (112.5, 20.0, 1.25), (142.5, 145.0, 1.875), (172.5, 320.0, 2.5), (250.0, 40.0, 1.5),
                       (280.0, 165.0, 2.25), (310.0, 340.0, 3.0)])
        check("Array linear Offset / Scale / Mirror / Scale Position as Alias 2027.1 (14 copies, positions and scales)",
              r == {'FINISHED'} and len(cps) == 14 and np.allclose(got, want, atol=2e-3), f"{len(cps)} {got[:3]}")
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], stagger_1=True, number_1=3, offset_1=30 * k, scale_1=1.5)
        got = sorted((round(float(at(o)[0]) - sv[0] / k, 3), round(float(at(o)[1]) - sv[1] / k, 3)) for o in cps)
        want = sorted((100.0 * i + (30.0 if j % 2 else 0.0), 100.0 * j) for i in range(3) for j in range(5) if (i, j) != (0, 0))
        check("Array Stagger as Alias 2027.1: Offset moves every other row", r == {'FINISHED'} and len(cps) == 14
              and np.allclose(got, want, atol=2e-3), f"{got[:3]}")
        drop(cps)
        # Array, radial, Alias' defaults: Center Original, Radial Number 5 (the centre + 4 rings 100 mm apart),
        # Angular Number 5 at 72 deg: 20 copies
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL")
        rad = sorted(round(float(np.linalg.norm(at(o))), 3) for o in cps)
        ang = {round(math.degrees(math.atan2(at(o)[1], at(o)[0])) % 360.0, 3) % 360.0 for o in cps}
        check("Array radial (Alias defaults): 20 copies, 5 on each ring R 100, 200, 300, 400 at 0, 72 ... 288 deg",
              len(cps) == 20 and np.allclose(rad, sorted([100.0, 200, 300, 400] * 5), atol=1e-3)
              and sorted(ang) == [0.0, 72.0, 144.0, 216.0, 288.0], f"{rad[:6]} {sorted(ang)}")
        drop(cps)
        # Array radial as Alias 2027.1 (alias_check/ARRAY_2027.md, the original at the origin)

        def polar(cps):
            return sorted((round(float(np.hypot(*at(o)[:2])), 3), round(math.degrees(math.atan2(at(o)[1], at(o)[0])) % 360.0, 3),
                           round(float(o.matrix_world.to_scale().x), 4)) for o in cps)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL", radial_spacing=80 * k, radial_offset=30 * k,
                          radial_scale=2.0, angular_offset=10.0, angular_scale=3.0)
        want = sorted([(80, 10, 1.25), (160, 20, 1.5), (240, 30, 1.75), (320, 40, 2), (110, 82, 1.875), (190, 92, 2.25),
                       (270, 102, 2.625), (350, 112, 3), (140, 154, 2.5), (220, 164, 3), (300, 174, 3.5), (380, 184, 4),
                       (170, 226, 3.125), (250, 236, 3.75), (330, 246, 4.375), (410, 256, 5), (200, 298, 3.75),
                       (280, 308, 4.5), (360, 318, 5.25), (440, 328, 6)])
        got = polar(cps)
        check("Array radial Offset / Scale as Alias 2027.1: radius 80 m + 30 k, angle 72 k + 10 m, scales linear and multiplied",
              len(cps) == 20 and np.allclose(got, want, atol=2e-3), f"{got[:3]}")
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL", radial_stagger=True, angular_stagger=True,
                          radial_spacing=80 * k, radial_offset=30 * k, radial_scale=2.0, angular_offset=36.0, angular_scale=3.0)
        want = sorted([(80, 36, 2), (160, 0, 1), (240, 36, 2), (320, 0, 1), (110, 108, 6), (190, 72, 3), (270, 108, 6),
                       (350, 72, 3), (80, 180, 2), (160, 144, 1), (240, 180, 2), (320, 144, 1), (110, 252, 6), (190, 216, 3),
                       (270, 252, 6), (350, 216, 3), (80, 324, 2), (160, 288, 1), (240, 324, 2), (320, 288, 1)])
        got = polar(cps)
        check("Array radial with both Staggers as Alias 2027.1 (every other copy / ring, scales 1 and Scale in turn)",
              len(cps) == 20 and np.allclose(got, want, atol=2e-3), f"{got[:3]}")
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL", grow_radially=True)
        got = polar(cps)
        rings = [sorted(g[1] for g in got if abs(g[0] - 100 * m) < 1e-3) for m in (1, 2, 3, 4)]
        check("Array Grow Radially as Alias 2027.1: ring m has 5 m copies, 72 / m deg apart (50 copies)",
              len(cps) == 50 and all(np.allclose(rg, [72.0 / m * q for q in range(5 * m)], atol=2e-3)
                                     for m, rg in zip((1, 2, 3, 4), rings)), f"{[len(rg) for rg in rings]}")
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL", radial_scale=2.0, scale_position=True)
        got = sorted({g[0] for g in polar(cps)})
        check("Array radial Scale Position as Alias 2027.1: rings at 112.5, 250, 412.5, 600 mm",
              np.allclose(got, [112.5, 250.0, 412.5, 600.0], atol=2e-3), str(got))
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL", rotate_duplicates=True)
        rot = sorted({round(math.degrees(o.matrix_world.to_euler().z) % 360.0, 3) for o in cps})
        check("Array Rotate Duplicates as Alias 2027.1: each copy turned by its angle (0, 72 ... 288)",
              np.allclose(rot, [0, 72, 144, 216, 288], atol=2e-3), str(rot))
        drop(cps)
        # Center Original off (Alias 2027.1): the centre 100 mm along +X from the original, which is copy 0 of ring 1
        # (at 180 deg); 5 rings x 5 - 1 = 24 copies
        r, cps = run_tool(bpy.ops.surfcore.array_tool, [src], mode="RADIAL", center_original=False)
        got = sorted((round(float(at(o)[0]), 3), round(float(at(o)[1]), 3)) for o in cps)
        want = sorted((round(100 + 100 * m * math.cos(math.radians(180 + 72 * q)), 3),
                       round(100 * m * math.sin(math.radians(180 + 72 * q)), 3))
                      for m in range(1, 6) for q in range(5) if (m, q) != (1, 0))
        alias = [(-100.0, 0.0), (-400.0, 0.0), (69.098, -95.106), (504.508, 293.893), (-54.508, 475.528)]
        check("Array radial, Center Original off, as Alias 2027.1: 24 copies about (100, 0), the original on ring 1",
              len(cps) == 24 and np.allclose(got, want, atol=2e-3)
              and all(min(np.hypot(g[0] - a_[0], g[1] - a_[1]) for g in got) < 2e-3 for a_ in alias), f"{got[:3]}")
        drop(cps)
        # Path Array along a straight 400 mm line: Alias' default Spacing 100 mm -> 5 copies, 100 mm apart
        line = mk("arr_line", [(0, 0, 0), (400, 0, 0)], 1)
        made.append(line)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, line])
        xs = sorted(float(at(o)[0]) for o in cps)
        check("Path Array, straight 400 mm path, Spacing 100 mm (Alias default): 5 copies at x = 0, 100 ... 400",
              r == {'FINISHED'} and len(cps) == 5 and np.allclose(xs, np.arange(0, 401, 100), atol=1e-3), str(xs))
        line.location.y += 7 * k
        ctx.view_layer.update()
        st.update_builds_using(line.name)
        ys = [float(at(o)[1]) for o in cps]
        check("Path Array history: the path moves 7 mm in Y, the copies follow", np.allclose(ys, 7, atol=1e-3),
              str(ys[:3]))
        drop(cps)
        # Path Array along a curved path: Number 5 with Range Fit -> equal arc lengths, X along the tangent
        arc = mk("arr_arc", [(100, 0, 0), (100, 55.2285, 0), (55.2285, 100, 0), (0, 100, 0)])
        made.append(arc)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, arc], specify="NUMBER", number=5, range_fit=True)
        crv = ce.world(arc)
        a0 = crv[1][crv[0]]

        def arclen(u):                      # independent of arrays.py: trapezoids on the speed, 2000 steps
            ts = np.linspace(a0, u, 2001)
            sp = [np.linalg.norm(sc.curve_eval(crv, float(t), 1)[1]) for t in ts]
            return float(np.sum((np.array(sp[1:]) + np.array(sp[:-1])) * 0.5 * np.diff(ts)))
        ss = []
        ok_frame = len(cps) == 5
        for o in cps:
            u, p = sc.curve_closest(crv, tuple(at(o) * k))
            ok_frame &= float(np.linalg.norm(np.array(p) / k - at(o))) < 1e-3
            t = np.array(sc.curve_eval(crv, u, 1)[1])
            ok_frame &= float(np.dot(np.array(o.matrix_world.to_3x3().col[0]), t / np.linalg.norm(t))) > 1 - 1e-6
            ok_frame &= abs(o.matrix_world.to_3x3().col[1].z + 1.0) < 1e-6
            ss.append(arclen(u) / k)
        ss.sort()
        L = arclen(crv[1][-crv[0] - 1]) / k
        check("Path Array, curved path, Number 5, Range Fit: copies on the curve at 0, 1/4 ... 1 of its arc length",
              ok_frame and np.allclose(ss, [0, L / 4, L / 2, 3 * L / 4, L], atol=2e-3), f"{[round(s, 4) for s in ss]} L {L:.4f}")
        check("Path Array, Orientation Normal (Alias default): X along the curve tangent, Y against the plane normal "
              "(rotation-minimising frame)", ok_frame)
        drop(cps)
        # Path Array as Alias 2027.1 (alias_check/ARRAY_2027.md): path (0,0) (100,100) (250,-50) (400,50), 418.47 mm
        pth = mk("arr_pth", [(0, 0, 0), (100, 100, 0), (250, -50, 0), (400, 50, 0)])
        made.append(pth)

        def frame_ok(cps, pos, angles, ycol=(0, 0, -1)):
            ok = len(cps) == len(pos)
            for o, q, a in zip(sorted(cps, key=lambda o: float(at(o)[0])), pos, angles):
                M3 = o.matrix_world.to_3x3().normalized()          # the columns without the copy's scale
                ok &= bool(np.allclose(at(o)[:2], q, atol=1.5e-3))
                ok &= bool(np.allclose(M3.col[0], (math.cos(math.radians(a)), math.sin(math.radians(a)), 0), atol=1e-5))
                ok &= bool(np.allclose(M3.col[1], ycol, atol=1e-5))
            return ok
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth])
        check("Path Array as Alias 2027.1 (Spacing 100): 5 copies 100 mm apart along the curve from its start, "
              "X on the tangent, Y down", frame_ok(cps, [(0, 0), (90.3379, 36.1583), (189.3747, 23.5318),
                                                         (288.7121, 14.0812), (384.2368, 40.3888)],
                                                   [45, 0.852, -10.158, 2.532, 28.995]), str([tuple(at(o)[:2]) for o in cps][:3]))
        drop(cps)
        # Path Array on a non-planar path as Alias 2027.1 (2026-12-13, Spacing 10, 11 copies read over the API): the
        # Frenet frame, X the tangent, Y the binormal signed to point down, Z = X x Y (it turns fast near the low
        # curvature between copies 4 and 5)
        pth3 = mk("arr_pth3", [(0, -395, 0), (25, -370, 12.5), (62.5, -407.5, -7.5), (100, -382.5, 20)])
        made.append(pth3)
        alias3 = [[[0.666667, 0.666667, 0.333333], [-0.014805, 0.45897, -0.888329], [-0.745209, 0.587284, 0.31585], [0.0, -395.0, 0.0]], [[0.868826, 0.443822, 0.219463], [0.001523, 0.440855, -0.897577], [-0.495116, 0.780172, 0.38235], [7.69073, -389.33701, 2.81197]], [[0.985701, 0.147453, 0.081549], [0.015564, 0.402225, -0.915408], [-0.167781, 0.903589, 0.394179], [17.07623, -386.39216, 4.29889]], [[0.997978, -0.063533, -0.001594], [0.017936, 0.305619, -0.951985], [0.060969, 0.950032, 0.30614], [27.04383, -386.07828, 4.63841]], [[0.986846, -0.160351, -0.020546], [-0.039682, -0.117068, -0.992331], [0.156716, 0.980093, -0.121891], [36.96625, -387.27769, 4.48266]], [[0.984141, -0.177261, 0.006675], [0.170319, 0.933747, -0.314815], [0.049571, 0.310959, 0.94913], [46.81201, -389.02155, 4.37998]], [[0.988563, -0.132988, 0.071113], [0.146566, 0.736182, -0.660723], [0.035516, 0.663589, 0.747254], [56.6742, -390.6204, 4.73974]], [[0.98526, -0.03422, 0.167605], [0.147555, 0.665704, -0.731482], [-0.086543, 0.745431, 0.660941], [66.55842, -391.499, 5.91005]], [[0.95322, 0.106489, 0.2829], [0.154606, 0.632457, -0.759009], [-0.259748, 0.76724, 0.586407], [76.28236, -391.16254, 8.1562]], [[0.882771, 0.258884, 0.392039], [0.163086, 0.613717, -0.772498], [-0.440588, 0.745875, 0.499552], [85.49145, -389.32987, 11.54694]], [[0.78874, 0.390478, 0.47478], [0.17137, 0.602056, -0.779846], [-0.590357, 0.696459, 0.40795], [93.85836, -386.05696, 15.90659]]]
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth3], spacing=10 * k)
        ok3, worst = len(cps) == len(alias3), 0.0
        for o, a in zip(sorted(cps, key=lambda o: float(at(o)[0])), alias3):
            M3 = o.matrix_world.to_3x3().normalized()
            worst = max(worst, float(np.max(np.abs(at(o) - np.array(a[3])))) / 100.0,
                        *(float(np.max(np.abs(np.array(M3.col[j]) - np.array(a[j])))) for j in range(3)))
        check("Path Array on a non-planar path as Alias 2027.1 (Frenet frame, Y down; 11 copies, Spacing 10)",
              ok3 and worst < 1e-5, f"{len(cps)} copies, worst {worst:.2e}")
        drop(cps)
        # Range Fit with Spacing (Alias 2027.1 on the same path, 108.198 mm): floor(length / Spacing) equal gaps, ends
        # included: Spacing 30 -> 4 copies at 0, 1/3, 2/3, 1 of the length; Spacing 40 -> 3 (rounding would give 5 / 4)
        for spc, want in ((30, [(0.0, -395.0, 0.0), (33.0767, -386.6954, 4.5638), (68.6555, -391.5433, 6.2926),
                                (100.0, -382.5, 20.0)]),
                          (40, [(0.0, -395.0, 0.0), (50.849, -389.7285, 4.4507), (100.0, -382.5, 20.0)])):
            r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth3], spacing=spc * k, range_fit=True)
            got = [tuple(at(o)) for o in sorted(cps, key=lambda o: float(at(o)[0]))]
            check(f"Path Array Range Fit, Spacing {spc} as Alias 2027.1: {len(want)} copies, equal gaps end to end",
                  len(got) == len(want) and np.allclose(got, want, atol=2e-3), str(np.round(got, 4).tolist()))
            drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth], start=0.25, end=0.75)
        xs = sorted(tuple(np.round(at(o)[:2], 3)) for o in cps)
        check("Path Array Start / End as Alias 2027.1: curve parameters 0.25 .. 0.75 (3 copies)", len(cps) == 3 and
              np.allclose(xs, [(83.5937, 35.9375), (182.7339, 24.7304), (281.9675, 13.8692)], atol=1.5e-3), str(xs))
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth], specify="NUMBER", number=5, scale=2.0)
        sc_ = sorted(round(float(o.matrix_world.to_scale().x), 4) for o in cps)
        n_pos = [(0, 0), (94.9545, 36.1739), (198.4678, 21.9278), (302.5249, 15.0736), (399.9997, 49.9998)]
        check("Path Array Number 5 as Alias 2027.1: from end to end at equal arc lengths, Scale linear 1 .. 2",
              frame_ok(cps, n_pos, [45, -0.449, -9.819, 5.736, 33.69])
              and np.allclose(sc_, [1, 1.25, 1.5, 1.75, 2], atol=1e-4),
              str([(tuple(np.round(at(o)[:2], 4)), round(math.degrees(math.atan2(o.matrix_world[1][0], o.matrix_world[0][0])), 3),
                    tuple(np.round(o.matrix_world.to_3x3().col[1], 4))) for o in sorted(cps, key=lambda o: float(at(o)[0]))]))
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth], specify="NUMBER", number=5, orientation="TANGENT")
        tan_ok = len(cps) == 5
        for o, a in zip(sorted(cps, key=lambda o: float(at(o)[0])), [0, -45.449, -54.819, -39.264, -11.31]):
            M3 = o.matrix_world.to_3x3()
            tan_ok &= bool(np.allclose(M3.col[0], (math.cos(math.radians(a)), math.sin(math.radians(a)), 0), atol=1e-5))
            tan_ok &= bool(np.allclose(M3.col[2], (0, 0, 1), atol=1e-6))
        check("Path Array Orientation Tangent as Alias 2027.1: turned by the tangent's change since the start", tan_ok)
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, pth], specify="NUMBER", number=5, pos_x=10 * k, pos_y=20 * k,
                          pos_z=5 * k, rot_z=30.0, inc_x=15.0)
        got = sorted(tuple(np.round(at(o), 3)) for o in cps)
        want = [(3.5355, 10.6066, -20), (104.9934, 41.0954, -20), (209.174, 25.1492, -20), (311.9751, 21.0481, -20),
                (405.5467, 59.707, -20)]
        rot_ok = True
        for o, a in zip(sorted(cps, key=lambda o: float(at(o)[0])), range(5)):
            th = [45, -0.449, -9.819, 5.736, 33.69][a]
            Rw = (np.array(mathutils.Matrix.Rotation(math.radians(th), 3, 'Z')) @ np.array(mathutils.Matrix.Rotation(math.radians(30), 3, 'Y'))
                  @ np.array(mathutils.Matrix.Rotation(math.radians(-90 + 15 * a), 3, 'X')))
            rot_ok &= bool(np.allclose(np.array(o.matrix_world.to_3x3()), Rw, atol=1e-4))
        check("Path Array Position / Rotation / Incremental Rotation as Alias 2027.1 (Normal frame, copy axes)",
              len(cps) == 5 and np.allclose(got, want, atol=2e-3) and rot_ok, f"{got[:2]} {rot_ok}")
        drop(cps)
        # Chain Select as Alias 2027.1 (2026-12-13): only the first of two tangent-joined cubics picked, Spacing 30:
        # one path over both (53.848 + 53.848 mm), copies at 0, 30, 60, 90 across the joint
        ca = mk("arr_ca", [(0, -395, 0), (15, -380, 0), (35, -410, 0), (50, -395, 0)])
        cb = mk("arr_cb", [(50, -395, 0), (65, -380, 0), (85, -410, 0), (100, -395, 0)])
        made.extend([ca, cb])
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, ca], spacing=30 * k, chain_select=True)
        got = [tuple(at(o)) for o in sorted(cps, key=lambda o: float(at(o)[0]))]
        xa = [tuple(o.matrix_world.to_3x3().normalized().col[0]) for o in sorted(cps, key=lambda o: float(at(o)[0]))]
        want = [(0.0, -395.0, 0.0), (27.8322, -396.2003, 0.0), (55.0642, -391.5847, 0.0), (83.6097, -398.3059, 0.0)]
        wx = [(0.70711, 0.70711, 0), (0.92386, -0.38273, 0), (0.93087, 0.36536, 0), (0.95956, -0.28151, 0)]
        check("Path Array Chain Select as Alias 2027.1: one picked curve brings the tangent-joined next one (4 copies "
              "30 mm apart across the joint)", len(got) == 4 and np.allclose(got, want, atol=2e-3)
              and np.allclose(xa, wx, atol=1e-4), str(np.round(got, 4).tolist()))
        drop(cps)
        # Chain Select: two lines (the second drawn backwards) as one path, Spacing 50 mm -> 0, 50 ... 200
        l1 = mk("arr_c1", [(0, 500, 0), (100, 500, 0)], 1)
        l2 = mk("arr_c2", [(200, 500, 0), (100, 500, 0)], 1)
        made.extend([l1, l2])
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, l1, l2], spacing=50 * k)
        n_each = len(cps)
        drop(cps)
        r, cps = run_tool(bpy.ops.surfcore.path_array, [src, l1, l2], spacing=50 * k, chain_select=True)
        xs = sorted(float(at(o)[0]) for o in cps)
        fx = all(float(o.matrix_world.to_3x3().col[0].x) > 1 - 1e-6 for o in cps)
        check("Path Array Chain Select: two lines as one path, 5 copies at x = 0, 50 ... 200 all facing +X "
              "(without: 3 on each line)", n_each == 6 and len(cps) == 5 and fx
              and np.allclose(xs, [0, 50, 100, 150, 200], atol=1e-3), f"{n_each} {xs} {fx}")
        drop(cps)
        # Surface Array as Alias 2027.1 (alias_check/ARRAY_2027.md): a 10 x 6 mm plate z = x / 2 (U along X), the
        # edge y = 6 picked: the primary row along it, the secondary rows across the plate to y = 0
        tgt = plate("tgt", 0, 10, 0, 6, 0.5)
        nrm = np.array([-0.5, 0.0, 1.0]) / np.linalg.norm([-0.5, 0.0, 1.0])
        xu = np.array([1.0, 0.0, 0.5]) / np.linalg.norm([1.0, 0.0, 0.5])

        def sa(**kw):
            kw.setdefault("edge", "V_END")
            r, cps = run_tool(bpy.ops.surfcore.surface_array, [src, tgt], **kw)
            P = sorted((round(float(at(o)[0]), 3), round(float(at(o)[1]), 3)) for o in cps)
            return r, cps, P

        def near(P, want, tol=2e-3):
            return len(P) == len(want) and np.allclose(P, sorted(want), atol=tol)
        x4 = (0.0, 10 / 3, 20 / 3, 10.0)
        r, cps, P = sa()
        zs = all(abs(float(at(o)[2]) - float(at(o)[0]) / 2) < 1e-3 for o in cps)
        nz = all(np.allclose(np.array(o.matrix_world.to_3x3().normalized().col[2]), nrm, atol=1e-6) for o in cps)
        nx = all(np.allclose(np.array(o.matrix_world.to_3x3().normalized().col[0]), xu, atol=1e-6) for o in cps)
        check("Surface Array as Alias 2027.1 (defaults, edge y = 6 picked): 3 along the edge x 0 / 5 / 10, 3 rows "
              "y 6 / 3 / 0 (Number Per Side counts the primary row)", r == {'FINISHED'} and zs
              and near(P, [(x, y) for x in (0, 5, 10) for y in (0, 3, 6)]), f"{len(cps)} {P[:4]}")
        check("Surface Array, Orientation Normal: X along the edge, Z on the surface normal (as Alias: Ry -26.565)",
              nz and nx)
        drop(cps)
        r, cps, P = sa(number_1=4, scale_1=2.0)
        scl = sorted({(round(float(at(o)[0]), 3), round(float(o.matrix_world.to_scale().x), 4)) for o in cps})
        check("Surface Array Scale as Alias 2027.1: linear along the primary row (1, 1.333, 1.667, 2), the rows "
              "the same", near(P, [(x, y) for x in x4 for y in (0, 3, 6)])
              and np.allclose([v for _x, v in scl], [1, 4 / 3, 5 / 3, 2], atol=1e-4), str(scl))
        drop(cps)
        r, cps, P = sa(number_1=4, offset_1=1 * k)
        check("Surface Array primary Offset as Alias 2027.1: the secondary copies of copy i i mm back toward the edge",
              near(P, [(x, 6) for x in x4] + [(x4[i], 3 + i) for i in range(4)] + [(x4[i], 0 + i) for i in range(4)]),
              str(P))
        drop(cps)
        r, cps, P = sa(number_1=4, offset_2=1 * k)
        d = 2 / np.sqrt(5)                                 # 1 mm along the sloped plate, in x
        check("Surface Array secondary Offset as Alias 2027.1: row k k mm on along the edge, held at the plate's end",
              near(P, [(x, 6) for x in x4] + [(min(x + d, 10), 3) for x in x4] + [(min(x + 2 * d, 10), 0) for x in x4]),
              str(P))
        drop(cps)
        r, cps, P = sa(number_1=4, stagger_2=True)
        h = 5 / 3
        check("Surface Array secondary Stagger as Alias 2027.1: Offset half the primary gap (1.8634 mm), the rows "
              "y 6 and 0 moved on", near(P, [(min(x + h, 10), y) for x in x4 for y in (0, 6)] + [(x, 3) for x in x4]),
              str(P))
        drop(cps)
        r, cps, P = sa(number_1=4, stagger_1=True, offset_1=50 * k)
        check("Surface Array primary Stagger as Alias 2027.1 (Offset 50 mm, Alias' half the secondary Spacing): the "
              "rows of every other copy pulled back to the edge",
              near(P, [(x, y) for x in (x4[0], x4[2]) for y in (0, 3, 6)] + [(x, 6) for x in (x4[1], x4[3]) for _ in "abc"]),
              str(P))
        drop(cps)
        r, cps, P = sa(number_1=4, negative_end=0.5)
        check("Surface Array Negative End 0.5 as Alias 2027.1: the rows to half way (y 6 / 4.5 / 3)",
              near(P, [(x, y) for x in x4 for y in (3, 4.5, 6)]), str(P))
        drop(cps)
        got = []
        for kw in ({"specify_2": "SPACING", "spacing_2": 2.5 * k}, {"specify_2": "SPACING", "spacing_2": 2.5 * k,
                                                                     "range_fit_2": True},
                   {"specify_2": "NUMBER_SPACING", "spacing_2": 2.5 * k, "number_2": 1},
                   {"specify_2": "NUMBER_SPACING", "spacing_2": 2.5 * k, "number_2": 5}):
            r, cps, P = sa(number_1=4, **kw)
            got.append(sorted({y for _x, y in P}))
            drop(cps)
        check("Surface Array secondary Spacing / Range Fit / Number+Spacing (1, 5) as Alias 2027.1",
              got == [[1.0, 3.5, 6.0], [0.0, 3.0, 6.0], [3.5, 6.0], [1.0, 3.5, 6.0]], str(got))
        r, cps, P = sa(number_1=4, scale_2=2.0)
        scl = sorted({(round(float(at(o)[1]), 3), round(float(o.matrix_world.to_scale().x), 4)) for o in cps})
        check("Surface Array secondary Scale as Alias 2027.1: linear over the rows (y 6 / 3 / 0: 1, 1.5, 2)",
              scl == [(0.0, 2.0), (3.0, 1.5), (6.0, 1.0)], str(scl))
        drop(cps)
        r, cps, P = sa(number_1=4, pos_n=1 * k, pos_u=1 * k, pos_v=1 * k, rot_z=30.0)
        Rw = (np.array(mathutils.Matrix.Rotation(math.radians(-26.565051), 3, 'Y'))
              @ np.array(mathutils.Matrix.Rotation(math.radians(30), 3, 'Z')))
        rot_ok = all(np.allclose(np.array(o.matrix_world.to_3x3()), Rw, atol=1e-5) for o in cps)
        zs = all(abs(float(at(o)[2]) - (float(at(o)[0]) - 0.4472136) / 2 - 1.3416408) < 1e-3 for o in cps)
        check("Surface Array Position N / U / V 1 mm and Rotation Z 30 as Alias 2027.1 (surface frame, then the "
              "copy's own axes)", rot_ok and zs and near(P, [(x + 0.4472136, y + 1) for x in x4 for y in (0, 3, 6)]),
              f"{rot_ok} {zs} {P[:3]}")
        drop(cps)
        r, cps, P = sa(number_1=4, rotation_1=True, inc_z_1=10.0)
        rot_ok = len(cps) == 12
        for o in cps:
            i = int(round(float(at(o)[0]) * 3 / 10))
            Rw = (np.array(mathutils.Matrix.Rotation(math.radians(-26.565051), 3, 'Y'))
                  @ np.array(mathutils.Matrix.Rotation(math.radians(10 * i), 3, 'Z')))
            rot_ok &= bool(np.allclose(np.array(o.matrix_world.to_3x3()), Rw, atol=1e-5))
        check("Surface Array primary Incremental Rotation Z 10 as Alias 2027.1: copy i and its rows turned 10 i "
              "about their Z", rot_ok)
        drop(cps)
        r, cps, P = sa(direction="PERPENDICULAR")
        check("Surface Array Direction Perpendicular (UV Space) as Alias 2027.1: the same rows as V on this plate",
              near(P, [(x, y) for x in (0, 5, 10) for y in (0, 3, 6)]), str(P))
        drop(cps)
        # Perpendicular, 3D Space, on a slanted plate (U along X, V along (30, 60)): the primary row on the edge y = 0
        # from 0.25 to 0.75, the rows straight along +Y (not along V) to the plate's edge
        pts = [(0, 0, 0), (30 * k, 60 * k, 0), (100 * k, 0, 0), (130 * k, 60 * k, 0)]
        skew = root.create_cage("SMOKE_arr_skew", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, pts, None), [ctx.collection])
        root.rebuild_display(skew)
        made.append(skew)
        r, cps = run_tool(bpy.ops.surfcore.surface_array, [src, skew], edge="V_START", direction="PERPENDICULAR",
                          perp_space="3D", start_1=0.25, end_1=0.75)
        P = sorted(tuple(round(float(x), 3) for x in at(o)[:2]) for o in cps)
        want = sorted([(25.0, 0.0), (25.0, 25.0), (25.0, 50.0)] + [(x, y) for x in (50.0, 75.0) for y in (0, 30, 60)])
        check("Surface Array, Direction Perpendicular 3D Space: rows at right angles to the edge in the surface, to "
              "its edge (x 25 / 50 / 75)", len(cps) == 9 and np.allclose(P, want, atol=1e-3), f"{len(cps)} {P[:4]}")
        drop(cps)
        # Picked: the edge nearest the pick point (here x = 0: the primary row along V, X on +V)
        r, cps = run_tool(bpy.ops.surfcore.surface_array, [src, tgt],
                          where={tgt.name: (0.2 * k, 3.0 * k, 0.1 * k)})
        P = sorted((round(float(at(o)[0]), 3), round(float(at(o)[1]), 3)) for o in cps)
        xv = all(np.allclose(np.array(o.matrix_world.to_3x3().normalized().col[0]), [0, 1, 0], atol=1e-6) for o in cps)
        check("Surface Array picked near the edge x = 0: the primary row along it (y 0 / 3 / 6), rows x 0 / 5 / 10, "
              "X along V", xv and near(P, [(x, y) for x in (0, 5, 10) for y in (0, 3, 6)]), f"{xv} {P[:3]}")
        drop(cps)
        # a hole trimmed out of the middle: no copy there unless Ignore Internal Trim
        tgt["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 1], [0, 1]],
                                               [[0.4, 0.4], [0.4, 0.6], [0.6, 0.6], [0.6, 0.4]]]})
        r, cps, P = sa()
        n1 = len(cps)
        drop(cps)
        r, cps, P = sa(ignore_internal_trim=True)
        check("Surface Array: no copy in a trimmed hole (8), all 9 with Ignore Internal Trim",
              (n1, len(cps)) == (8, 9), f"{n1}, {len(cps)}")
        drop(cps)
    finally:
        for o in made:
            try:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


before = {o.name for o in bpy.data.objects}
before_colls = {c.name for c in bpy.data.collections}
# the user's own Surfcore scene settings (diagnostic shades, Draft Angle values ...) must not change the results:
# remember them, run with the defaults, put them back afterwards
_user_settings = {}
for _p in [p for p in dir(ctx.scene) if p.startswith("surfcore_")]:
    try:
        _v = getattr(ctx.scene, _p)
    except Exception:
        continue
    if isinstance(_v, (bool, int, float, str)):
        _user_settings[_p] = _v
    elif hasattr(_v, "__len__") and hasattr(_v, "__getitem__") and not isinstance(_v, bpy.types.bpy_struct):
        try:
            _user_settings[_p] = tuple(_v)
        except TypeError:
            pass
root.shades_off(ctx.scene, None)
for _p in _user_settings:
    try:
        ctx.scene.property_unset(_p)
    except Exception:
        pass
for name, fn in (("Add Points", t_add_points), ("Combine", t_combine), ("Stretch/Transform", t_stretch_transform),
                 ("Section/Sort", t_section_sort), ("Curve section trimmed", t_curve_section_trimmed), ("Curve section surface Alias", t_curve_section_surface_alias), ("Rebuild/Planarize/Offset", t_rebuild_planarize_offset),
                 ("Blend", t_blend), ("Extend", t_extend), ("Attach", t_attach), ("Sketch", t_sketch), ("Surfaces", t_surfaces), ("Extrude tilt", t_extrude_tilt), ("History rebuilds", t_history_rebuilds),("Rail/Draft", t_rail_draft), ("Skin/Revolve/Square", t_skin_revolve_square), ("Surface offset", t_surface_offset), ("Surface offset Alias", t_surface_offset_alias), ("Surface offset modes", t_surface_offset_modes), ("Symmetric fillet", t_symmetric_fillet), ("Symmetric fillet line", t_symmetric_fillet_line), ("Symmetric fillet G3", t_symmetric_fillet_g3), ("Symmetric fillet Alias CVs", t_symmetric_fillet_alias_cvs), ("Symmetric fillet G1 Circular Alias", t_symmetric_fillet_g1_circular_alias), ("Symmetric fillet curvature sides", t_symmetric_fillet_curvature_sides),("Measure", t_measure), ("Pick modes", t_pick_modes), ("Surface from mesh", t_surface_from_mesh), ("Edit point", t_edit_point), ("Curve close Alias", t_curve_close_alias), ("Variable offset", t_variable_offset), ("Variable offset Alias", t_variable_offset_alias), ("Variable offset corners", t_variable_offset_corners), ("History edit (Query Edit)", t_history_edit), ("Transform buttons Alias", t_transform_buttons_alias), ("Distance locator offset", t_distance_locator_offset), ("Combine surfaces", t_combine_surfaces), ("Combine surfaces Alias", t_combine_surfaces_alias), ("Geometry mapping", t_geometry_mapping), ("Intersect", t_intersect), ("Place", t_place), ("Mesh tools", t_mesh_tools), ("Bevel", t_bevel), ("Variable fillet", t_variable_fillet), ("Fillet retrim", t_fillet_retrim), ("Variable fillet mid", t_variable_fillet_mid), ("Variable fillet points", t_variable_fillet_points), ("Rotational scale", t_rotational_scale), ("Rotational scale Alias", t_rotational_scale_alias), ("Multi blend", t_multi_blend), ("Multi blend G2", t_multi_blend_g2), ("Multi blend three", t_multi_blend_three), ("Multi blend five", t_multi_blend_five), ("Bridge fillet", t_bridge_fillet), ("Panel gap", t_panel_gap), ("Panel gap Alias", t_panel_gap_alias), ("Panel Gap sections Alias", t_panel_gap_sections_alias), ("Fillet Flange Alias", t_fillet_flange_alias), ("Fillet Flange Explicit Alias", t_fillet_flange_explicit_alias), ("Fillet Flange Wall Alias", t_fillet_flange_wall_alias), ("Tube Flange Parting Range Alias", t_tube_flange_parting_range_alias), ("Tube Flange Alias", t_tube_flange_alias), ("Profile Alias", t_profile_alias), ("Profile Explicit Alias", t_profile_explicit_alias), ("Ball Corner Alias", t_ball_corner_alias), ("Ball Corner mixed Alias", t_ball_corner_mixed_alias), ("Ball Corner 105 Alias", t_ball_corner_105_alias), ("Tubular offset Alias", t_tubular_offset_alias), ("Tubular offset groove", t_tubular_offset_groove), ("Stitch And Seam Alias", t_stitch_seam_alias), ("Pick COS over surface", t_pick_cos_over_surface), ("Palette borders pick", t_palette_borders_pick), ("Variable fillet manipulators", t_variable_fillet_manipulators), ("Profile blend", t_profile_blend), ("Profile blend two", t_profile_blend_two), ("Freeform blend Alias", t_freeform_blend_alias), ("Duplicate curve Alias", t_duplicate_curve_alias), ("Duplicate curve trim edge", t_duplicate_curve_trim_edge), ("Duplicate curve types", t_duplicate_curve_types), ("Fillet curved Alias", t_fillet_curved_alias), ("Shell boolean", t_shell_boolean), ("Shell boolean pole", t_shell_boolean_pole), ("Shell booleans as Alias", t_shell_boolean_alias), ("Alias ids", t_alias_ids), ("Structured IGES", t_structured_iges), ("Fillet sets", t_fillet_sets), ("4 Point Surface", t_four_point_surface), ("Diagnostics", t_diagnostics), ("Curve align", t_curve_align), ("CAD exchange", t_cad_exchange), ("Curve trim", t_curve_trim), ("Curve trim several", t_curve_trim_several), ("Blend toolbox", t_blend_toolbox), ("Offset min span", t_offset_min_span), ("Planarize hull user", t_planarize_hull_user), ("Curve trim keep points", t_curve_trim_keep_points), ("Freeform blend align", t_freeform_curve_blend_align), ("COS same UV", t_cos_same_uv), ("Offset plane", t_offset_plane), ("Offset plane 3D Alias", t_offset_plane_3d_alias), ("Revolve options", t_revolve_options), ("Accelerated surface", t_accelerated_surface), ("Rail sweep parallel", t_rail_sweep_parallel), ("Rail rotate xform", t_rail_rotate_xform), ("Freeform blend surface flow", t_freeform_curve_blend_surface_flow), ("Rail transform blend", t_rail_transform_blend), ("Freeform blend crown", t_freeform_blend_crown), ("Combine gap", t_combine_gap), ("Accelerated explicit", t_accelerated_explicit), ("Accelerated surface Alias", t_accelerated_surface_alias), ("Draft to surface", t_draft_to_surface), ("Chamfer crown", t_chamfer_crown), ("Chamfer crown Alias", t_chamfer_crown_alias), ("Fillet Build Theoretical Alias", t_fillet_build_theoretical_alias), ("Fillet curved radius Alias", t_fillet_curved_radius_alias), ("Combine smooth", t_combine_smooth), ("Profile blend G2", t_profile_blend_g2), ("Ball corner build off", t_ball_corner_build_off), ("Crown options", t_crown_options), ("Crown shape position", t_crown_shape_position), ("Draft crown type", t_draft_crown_type), ("Draft picked vector", t_draft_picked_vector), ("Extrude picked vector", t_extrude_picked_vector), ("Revolve periodic", t_revolve_periodic), ("Curve fillet G2", t_curve_fillet_g2), ("Curve fillet G3", t_curve_fillet_g3), ("Curve fillet tangent offset", t_curve_fillet_tangent_offset), ("Symmetry align project", t_symmetry_align_project), ("Round options", t_round_options), ("Insert COS", t_insert_cos), ("Extend merge off", t_extend_merge_off), ("Smooth detach options", t_smooth_detach_options), ("Draft type normal", t_draft_type_normal), ("Profile surface normal", t_profile_surface_normal), ("Tube periodic", t_tube_periodic), ("Tube periodic Alias", t_tube_periodic_alias), ("Tube groove offset Alias", t_tube_groove_offset_alias), ("Tube curved Alias", t_tube_curved_alias), ("Measure Alias", t_measure_alias), ("Project curves intersect first", t_project_curves_intersect_first), ("Fit scan refit", t_fit_scan_refit), ("Extrude path", t_extrude_path), ("Primitive options", t_primitive_options), ("Primitive sphere cube", t_primitive_sphere_cube), ("Draft length mode", t_draft_length_mode), ("Offset history", t_offset_history), ("Offset trim", t_offset_trim), ("Trim and offset batch", t_batch_trim_offset), ("Align compatible", t_align_compatible), ("Rail continuity", t_rail_continuity), ("Square continuity", t_square_continuity), ("Square blend", t_square_blend), ("Square explicit", t_square_explicit), ("Implied tangent", t_implied_tangent), ("Ball corner curvature", t_ball_corner_curvature), ("Ball corner explicit", t_ball_corner_explicit), ("Fillet min radius", t_fillet_min_radius), ("Trim types", t_trim_types), ("Trim convert", t_trim_convert), ("Draft options", t_draft_options), ("Draft Alias fit", t_draft_alias_fit), ("Draft Explicit Alias", t_draft_explicit_alias), ("Curve to Curve Alias", t_curve_curve_alias), ("Surface Continuity Alias", t_surface_continuity_alias), ("Rebuild Curvature Alias", t_rebuild_curvature_alias), ("Rebuild 3D Alias", t_rebuild_3d_alias), ("Fillet trimmed input", t_fillet_trimmed_input), ("Evaluate trims", t_evaluate_trims), ("Rail three generations", t_rail_three_generations), ("Trim Alias", t_trim_alias), ("Trim Convert Alias", t_trim_convert_alias), ("Fillet width", t_fillet_width), ("Inside fast", t_inside_fast), ("Align face", t_align_face), ("Curvature eval", t_curvature_eval), ("Draft eval", t_draft_eval), ("Palette UI", t_palette_ui), ("Isophotes", t_isophotes), ("Pick tools", t_pick_tools), ("Iso Angle", t_iso_angle), ("Zebra", t_zebra), ("Orientation", t_orientation), ("Locators follow", t_locators_follow), ("COS offset", t_cos_offset), ("Rebuild match", t_rebuild_match), ("Rebuild uniform Alias", t_rebuild_uniform_alias), ("Rebuild surface Alias", t_rebuild_surface_alias), ("Reduce spans Alias", t_reduce_spans_alias), ("Multi knots Alias", t_multi_knots_alias), ("Rebuild surface types Alias", t_rebuild_surface_types_alias), ("Clay", t_clay), ("Light tunnel", t_light_tunnel), ("User texture box mode", t_user_texture_box_mode), ("Pick reference", t_pick_reference), ("Symmetric modeling", t_symmetric_modeling), ("Layer symmetry", t_layer_symmetry), ("Layers", t_layers), ("Subdiv picks", t_subdiv_picks), ("Evaluation curves", t_eval_curves), ("Shade transparency", t_shade_transparency), ("Curve curvature", t_curve_curvature), ("Visual clip", t_visual_clip), ("Patch precision", t_patch_precision), ("Groups", t_groups), ("Object to plane", t_object_to_plane), ("Object to plane Alias", t_object_to_plane_alias), ("Orient normals", t_orient_normals), ("Dynamic measurement", t_dynamic_measurement), ("Mass Min/Max Alias", t_mass_minmax_alias), ("Mesh to surface deviation", t_mesh_surface_deviation), ("Rigs", t_rigs), ("Personal marking menus", t_personal_marking_menus), ("Extend Free", t_extend_free), ("Extend Free picking", t_extend_free_view), ("Mesh cut", t_mesh_cut), ("Shell IGES B-rep", t_shell_iges_brep), ("Pick CV box", t_cv_box), ("Arrays", t_arrays), ("Transform Alias", t_transform_alias), ("Prop Mod Alias", t_prop_mod_alias), ("Freeform Curve Blend Alias", t_freeform_curve_blend_alias), ("Line at Angle Alias", t_line_at_angle_alias), ("Concentric Arc Alias", t_concentric_arc_alias), ("Line-arc Alias", t_line_arc_alias), ("Project Tangent Alias", t_project_tangent_alias), ("Reverse Curve Alias", t_reverse_curve_alias), ("Curve Trim Alias", t_curve_trim_alias), ("Curve Trim several Alias", t_curve_trim_multi_alias), ("Curve Trim Range Project", t_curve_trim_range_project), ("Duplicate chain, Combine axes", t_duplicate_chain_combine_axes), ("Curve Fillet Alias", t_curve_fillet_alias), ("Curve Slice Alias", t_curve_slice_alias), ("Curve Section modes Alias", t_curve_section_modes_alias), ("Project Tangent crossing", t_project_tangent_crossing), ("Curve trim create vector", t_curve_trim_create_vector), ("Project Tangent options", t_project_tangent_options), ("Project Tangent Alias options", t_project_tangent_alias_options), ("Fit Curve history", t_fit_curve_history), ("Fit Curve options", t_fit_curve_options), ("Text font", t_text_font), ("Offset Alias exact", t_offset_alias_exact), ("Offset chain Alias", t_offset_chain_alias), ("Surface offset wall Alias", t_surface_offset_wall_alias), ("Offset keep curves Alias", t_offset_keep_curves_alias), ("Surface offset Max UV Alias", t_surface_offset_max_uv_alias), ("Surface offset min UV Alias", t_surface_offset_min_uv_alias), ("Offset min degree Alias", t_offset_min_degree_alias), ("Surface offset keep Alias", t_surface_offset_keep_alias), ("Offset loops Alias", t_offset_loops_alias), ("COS COS trim", t_cos_cos_trim), ("Pick Chain far part", t_pick_chain_far_part), ("Unify Alias", t_unify_alias), ("Shell Stitch Alias", t_shell_stitch_alias), ("Duplicate Mirror Alias", t_duplicate_mirror_alias), ("NURBS to Bezier Alias", t_nurbs_to_bezier_alias), ("New COS Alias", t_new_cos_alias), ("Break Join keypoint", t_break_join_keypoint), ("Blend continuity Alias", t_blend_continuity_alias), ("Navigate Alias", t_navigate_alias), ("Trimmed display core", t_trimmed_display_core), ("IGES revolve import", t_iges_revolve_import), ("IGES subfigures and 143", t_iges_subfigure_import), ("IGES conics", t_iges_conic_import), ("Closest Point and Deviation locators", t_closest_deviation_locators), ("Closest Point Alias", t_closest_point_alias), ("Line Tangent From/to Alias", t_line_tangent_two), ("Place Alias", t_place_alias), ("Insert COS Alias", t_insert_cos_alias), ("Pick by name Alias", t_pick_by_name_alias), ("Selection Set Alias", t_selection_set_alias), ("Layer names Alias", t_layer_names_alias), ("Construction Alias", t_construction_alias), ("Drag Keypoints Alias", t_drag_keypoints_alias), ("Locator labels Alias", t_locator_labels_alias), ("Untrim Alias", t_untrim_alias), ("Project Tangent crossing Alias", t_project_tangent_crossing_alias), ("Deviation feet Alias", t_deviation_feet_alias), ("Dynamic Section Alias", t_dynamic_section_alias), ("Check Model", t_check_model), ("Check Model PDQ", t_check_model_pdq), ("Deviation Map", t_deviation_map)):
    if SMOKE_ONLY and name not in SMOKE_ONLY:      # a runner may pass SMOKE_ONLY = [names] to run some checks
        continue
    run(name, fn)
# clean up: everything this test made (new objects), the section collections it created, the build state
for o in [o for o in bpy.data.objects if o.name not in before]:
    try:
        bpy.data.objects.remove(o)
    except ReferenceError:
        pass
for n in ("X_sections", "Y_sections", "Z_sections", "Other_sections"):
    c = bpy.data.collections.get(n)
    if c is not None and not c.objects:
        bpy.data.collections.remove(c)
for c in [c for c in bpy.data.collections if c.name not in before_colls and not c.all_objects and not c.children]:
    bpy.data.collections.remove(c)      # e.g. Stitch And Seam's shells
ctx.scene[cu.BUILD_PROP] = ""
root.shades_off(ctx.scene, None)
for _p, _v in _user_settings.items():          # the user's settings back (shades last: they read the others)
    if _p not in root.DIAG_SHADES:
        try:
            _now = getattr(ctx.scene, _p)
            if (tuple(_now) if isinstance(_v, tuple) else _now) != _v:
                setattr(ctx.scene, _p, _v)
        except Exception:
            pass
for _p in root.DIAG_SHADES:
    if _user_settings.get(_p):
        setattr(ctx.scene, _p, True)
for m in [m for m in bpy.data.meshes if m.users == 0]:
    bpy.data.meshes.remove(m)
fails = [r for r in results if not r[1]]
for name, ok, info in results:
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info and not ok else ""))
print(f"{len(results) - len(fails)} passed, {len(fails)} failed; objects left: "
      f"{sorted(o.name for o in bpy.data.objects if o.name not in before)}")
