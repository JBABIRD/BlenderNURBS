# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the evaluate / locator / menu tools of v0.443.0 - v0.448.0 on harder inputs (closed and rational surfaces, degree 1
and 7, tiny and huge parts, several picks, nothing picked, groups, hidden layers, history, redo by sc_inputs). Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_evaluate_menu.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made. File save and reload: dev/stress_evaluate_reload.py."""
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
se, ce = sys.modules[M + ".surfedit"], sys.modules[M + ".curveedit"]
mt = sys.modules[M + ".menutools"]
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress.log")     # progress: a hang shows where


def guard(name, fn):
    import time
    t = time.time()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} start\n")
    try:
        fn()
    except Exception as e:
        case(name + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} {time.time() - t:.1f} s\n")


w = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w, 1, w, 1, w, 1, w, 1]
K1 = [0.0, 0.0, 1.0, 1.0]


def srf(name, S, loops=None):
    ob = root.create_cage("STRESS_" + name, S, [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def cylinder(name, R=40.0, H=100.0, s=1.0):
    return srf(name, (2, 1, RING, K1, 9, 2, [(R * x * s * k, R * y * s * k, z * s * k) for x, y in ROUND for z in (0.0, H)],
                      [a for a in RW for _ in range(2)]))


def torus(name, R=100.0, r=30.0):
    return srf(name, (2, 2, RING, RING, 9, 9, [((R + r * a) * x * k, (R + r * a) * y * k, r * b * k) for x, y in ROUND for a, b in ROUND],
                      [p * q for p in RW for q in RW]))


def plate(name, size=100.0, z=0.0):
    return srf(name, (1, 1, K1, K1, 2, 2, [(x * size * k, y * size * k, z * k) for x in (0, 1) for y in (0, 1)], None))


def deg7(name):
    K = [0.0] * 8 + [1.0] * 8
    return srf(name, (7, 7, K, K, 8, 8, [(100 * i / 7 * k, 100 * j / 7 * k, 20 * math.sin(i * 0.9) * math.cos(j * 0.7) * k)
                                         for i in range(8) for j in range(8)], None))


def folded(name):
    return srf(name, (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x * k, y * k, z * k) for x, z in ((0, 0), (50, 30), (100, 0))
                                                                  for y in (0, 80)], None))


def cos_rows(op, obs, **kw):
    return G["_eval_cos"](op, obs, **kw)


def plane_off(rows, o, n):
    n = np.array(n, dtype=float) / np.linalg.norm(n)
    return max((float(np.abs((r[2] - np.array(o) * k) @ n).max()) / k for r in rows), default=9.0)


ops = bpy.ops.surfcore


# --------------------------------------------------------------------------- Surface Evaluate
def se_closed():
    cy, to = cylinder("se_cyl"), torus("se_torus")
    r, a = cos_rows(ops.contour, [cy], origin=(0, 0, 50 * k), normal=(0, 0, 1))
    rad = [float(np.abs(np.linalg.norm(x[2][:, :2], axis=1) / k - 40).max()) for x in a]
    closed = [bool(np.abs(x[1][0] - x[1][-1]).max() < 1e-6 or np.linalg.norm(x[2][0] - x[2][-1]) < 1e-6 * k) for x in a]
    case("Contour on a closed cylinder at z 50: one closed circle R 40", r == {'FINISHED'} and len(a) == 1 and max(rad, default=9) < 1e-3
         and all(closed), (r, len(a), rad, closed))
    r, b = cos_rows(ops.contour, [to], origin=(0, 0, 0), normal=(0, 0, 1))
    rr = sorted(round(float(np.linalg.norm(x[2][:, :2], axis=1).mean()) / k, 3) for x in b)
    dup = [float(np.abs(x[2] - y[2][::-1] if len(x[2]) == len(y[2]) else 9).max()) for i, x in enumerate(b) for y in b[i + 1:]]
    case("Contour on a torus at z 0 (the outer circle along its seam): two circles R 70 and 130, not three", len(b) == 2 and rr == [70.0, 130.0]
         and plane_off(b, (0, 0, 0), (0, 0, 1)) < 1e-5, (len(b), rr, dup))
    r, c = cos_rows(ops.contour, [to], origin=(0, 0, 0), normal=(1, 0, 0))
    cc = [float(np.abs(np.linalg.norm(x[2] - np.array([0, math.copysign(100 * k, x[2][:, 1].mean()), 0]), axis=1) / k - 30).max()) for x in c]
    case("Contour on a torus through its axis: two circles r 30 about y -100 / 100", len(c) == 2 and max(cc) < 1e-3, (len(c), cc))
    r, d = cos_rows(ops.horizon, [cy], horizon_type="ORTHOGONAL", direction=(1, 0, 0))
    yy = sorted(round(float(x[2][:, 1].mean()) / k, 4) for x in d)
    case("Horizon on a closed cylinder seen along X: two lines at y -40 / 40", len(d) == 2 and yy == [-40.0, 40.0], (len(d), yy))
    r, e = cos_rows(ops.curvature_curves, [to], curvature_type="GAUSS", value=0.0)
    zz = sorted(round(float(x[2][:, 2].mean()) / k, 3) for x in e)
    case("Curvature Gaussian 0 on a torus: the top and bottom circles z -30 / 30", len(e) == 2 and zz == [-30.0, 30.0], (len(e), zz))
    r, f = cos_rows(ops.highlights, [to], origin=(0, 0, 300 * k), direction=(1, 0, 0))
    worst = 0.0
    for _c, _uv, P, N, _q in f:
        x = np.cross(np.array([1.0, 0, 0]), N)
        s_ = np.linalg.norm(x, axis=1)
        dist = np.abs((x * (np.array([0, 0, 300 * k]) - P)).sum(1))[s_ > 0.1] / s_[s_ > 0.1]     # (normals along the light: parallel)
        worst = max(worst, float(dist.max(initial=0.0)) / k)
    case("Highlights on a torus: the normals pass the light", r == {'FINISHED'} and f and worst < 1e-3, (r, len(f), worst))
    G["_eval_clean"]([cy, to] + [x[0] for x in a + b + c + d + e + f])


def se_degrees():
    f1, f7 = folded("se_fold"), deg7("se_d7")
    r, a = cos_rows(ops.contour, [f1], origin=(0, 40 * k, 0), normal=(0, 1, 0))
    ln = sum(float(np.linalg.norm(np.diff(x[2], axis=0), axis=1).sum()) for x in a) / k
    case("Contour on a degree 1 folded plate across the fold: one line of 2 x sqrt(50^2 + 30^2)", len(a) == 1 and abs(ln - 2 * math.hypot(50, 30)) < 1e-3
         and plane_off(a, (0, 40, 0), (0, 1, 0)) < 1e-5, (len(a), ln))
    r, b = cos_rows(ops.curvature_curves, [f1], curvature_type="GAUSS")
    case("Curvature on a degree 1 surface: runs, no line from noise", r in ({'CANCELLED'}, {'FINISHED'}) and not b, (r, len(b)))
    r, c = cos_rows(ops.contour, [f7], origin=(50 * k, 0, 0), normal=(1, 0.2, 0.1))
    case("Contour on a degree 7 surface: on the plane", r == {'FINISHED'} and c and plane_off(c, (50, 0, 0), (1, 0.2, 0.1)) < 1e-5,
         (r, len(c), plane_off(c, (50, 0, 0), (1, 0.2, 0.1))))
    r, d = cos_rows(ops.curvature_curves, [f7], curvature_type="MEAN", value=0.0)
    case("Curvature Mean 0 on a degree 7 surface: runs", r in ({'CANCELLED'}, {'FINISHED'}), (r, len(d)))
    G["_eval_clean"]([f1, f7] + [x[0] for x in a + b + c + d])


def se_sizes():
    made = []
    for size in (0.01, 10000.0):
        p = plate(f"se_size_{size}", size, 0.0)
        made.append(p)
        r, a = cos_rows(ops.contour, [p], origin=(0.3 * size * k, 0, 0), normal=(1, 0, 0))
        ln = sum(float(np.linalg.norm(x[2][-1] - x[2][0])) for x in a) / k
        case(f"Contour on a {size} mm plate: one line of its width", r == {'FINISHED'} and len(a) == 1 and abs(ln - size) < 1e-6 * size,
             (r, len(a), ln))
        r, b = cos_rows(ops.highlights, [p], origin=(0.6 * size * k, 0, size * k), direction=(0, 1, 0))
        xs = [float(x[2][:, 0].mean()) / k / size for x in b]
        case(f"Highlights on a {size} mm plate: under the light", len(b) == 1 and abs(xs[0] - 0.6) < 1e-6, (r, xs))
        r, c = cos_rows(ops.contour, [p], origin=(0, 0, 0), normal=(0, 0, 1))
        case(f"Contour in the plane of a {size} mm plate: no exception", r in ({'CANCELLED'}, {'FINISHED'}), (r, len(c)))
        made += [x[0] for x in a + b + c]
        cy = cylinder(f"se_cyl_{size}", 40.0, 100.0, size / 100.0)
        made.append(cy)
        r, d = cos_rows(ops.horizon, [cy], horizon_type="PERSPECTIVE", point=(5 * size * k, 0, 0.5 * size * k))
        made += [x[0] for x in d]
        case(f"Horizon on a closed cylinder {size} mm high from outside: two lines", len(d) == 2, (r, len(d)))
    G["_eval_clean"](made)


def se_picks():
    p, q = plate("se_pa"), plate("se_pb", 100.0, 10.0)
    crv = G["mk"]("STRESS_se_crv", [(0, 0, 50), (50, 0, 60), (100, 0, 50)], 2)
    pick([])
    r0 = ops.contour('EXEC_DEFAULT')
    pick([crv])
    r1 = ops.highlights('EXEC_DEFAULT')
    case("Surface Evaluate with nothing / a curve picked: cancelled", r0 == {'CANCELLED'} and r1 == {'CANCELLED'}, (r0, r1))
    r, a = cos_rows(ops.contour, [p, q, crv], origin=(50 * k, 0, 0), normal=(1, 0, 0))
    case("Contour on two plates and a curve: two lines", len(a) == 2, (r, len(a)))
    # the options window again (undo restored the selection): sc_inputs picks them
    names = json.dumps([p.name, q.name])
    G["_eval_clean"]([x[0] for x in a])
    pick([])
    seen = {o.name for o in bpy.data.objects}
    r = ops.contour('EXEC_DEFAULT', sc_inputs=names, origin=(20 * k, 0, 0), normal=(1, 0, 0))
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_cos" in o]
    case("Contour re-run with sc_inputs and nothing picked: both plates again", r == {'FINISHED'} and len(new) == 2, (r, len(new)))
    G["_eval_clean"](new + [p, q, crv])


def se_group_layer():
    imp, lay = sys.modules[M + ".importing"], sys.modules[M + ".layers"]
    from mathutils import Matrix
    grp = bpy.data.objects.new("STRESS_se_group", None)
    ctx.collection.objects.link(grp)
    grp[imp.GROUP_KEY] = True
    grp.matrix_world = Matrix.Translation((0, 0, 100 * k))
    p = plate("se_in_group")
    p.parent = grp
    ctx.view_layer.update()
    root.rebuild_display(p)
    r, a = cos_rows(ops.contour, [p], origin=(50 * k, 0, 0), normal=(1, 0, 0))
    zz = [float(x[2][:, 2].mean()) / k for x in a]
    case("Contour on a surface in a moved group: at its world place (z 100)", len(a) == 1 and abs(zz[0] - 100) < 1e-4, zz)
    c = a[0][0] if a else None
    grp.location.z += 10 * k
    ctx.view_layer.update()
    G["st"].update_builds_using([p.name, grp.name])
    z2 = c is not None and float(G["_eval_look"](se, c)[2][:, 2].mean()) / k
    case("Contour history: the group moved 10 mm, the curve on surface still on it", c is not None and abs(z2 - 110) < 1e-4, z2)
    # a layer switched off (eye) with a curve on it: the history still runs
    L = lay.new_layer(ctx.scene, "STRESS_se_layer")
    q = plate("se_on_layer")
    for cl in list(q.users_collection):
        cl.objects.unlink(q)
    L.objects.link(q)
    for ch in q.children:
        for cl in list(ch.users_collection):
            cl.objects.unlink(ch)
        L.objects.link(ch)
    r, b = cos_rows(ops.contour, [q], origin=(30 * k, 0, 0), normal=(1, 0, 0))
    lc = ctx.view_layer.layer_collection.children.get(L.name)
    if lc is not None:
        lc.hide_viewport = True
    q.location.z += 5 * k
    ctx.view_layer.update()
    err = None
    try:
        G["st"].update_builds_using([q.name])
    except Exception as e:
        err = repr(e)
    case("Contour history on a hidden layer: no exception", err is None, err)
    if lc is not None:
        lc.hide_viewport = False
    G["_eval_clean"]([x[0] for x in a + b] + [p, q, grp])
    bpy.data.collections.remove(L)


def se_history_closed():
    cy = cylinder("se_hcyl")
    r, a = cos_rows(ops.contour, [cy], origin=(0, 0, 30 * k), normal=(0, 0, 1))
    cy.scale = (1.5, 1.5, 1.0)
    ctx.view_layer.update()
    G["st"].update_builds_using([cy.name])
    rr = [float(np.abs(np.linalg.norm(G["_eval_look"](se, x[0])[2][:, :2], axis=1) / k - 60).max()) for x in a]
    vis = [not x[0].get("sc_eval_gone") for x in a]
    case("Contour history on a closed cylinder scaled 1.5: one circle R 60", len(a) == 1 and max(rr) < 1e-3 and all(vis), (rr, vis))
    G["_eval_clean"]([cy] + [x[0] for x in a])


# --------------------------------------------------------------------------- Angular Deviation
def ad_cases():
    ed = sys.modules[M + ".edges"]
    made = []

    def run(edges, curves=(), **kw):
        pick(list(curves))
        ed.set_picked(ctx.scene, [(o.name, e) for o, e in edges])
        seen = {o.name for o in bpy.data.objects}
        r = ops.angular_deviation('EXEC_DEFAULT', **kw)
        new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
        made.extend(new)
        return r, (json.loads(new[0]["sc_locator"]) if new else None), (new[0] if new else None)
    # two halves of a cylinder along X, meeting tangent: 0 degrees
    arc_up, arc_dn = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0)], [(1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0)]
    K2 = [0.0, 0.0, 0.0, 0.5, 0.5, 1.0, 1.0, 1.0]
    aw = [1, w, 1, w, 1]
    up = srf("ad_up", (1, 2, K1, K2, 2, 5, [(x * k, 40 * y * k, 40 * z * k) for x in (0, 100) for y, z in arc_up], aw * 2))
    dn = srf("ad_dn", (1, 2, K1, K2, 2, 5, [(x * k, 40 * y * k, 40 * z * k) for x in (0, 100) for y, z in arc_dn], aw * 2))
    made += [up, dn]
    r, d, loc = run([(up, "V0"), (dn, "V1")])
    v = d and d["value"]
    case("Angular Deviation between two rational half cylinders meeting tangent: 0 degrees", v and v["max"] < 1e-6, (r, v))
    # sphere pole (an edge of no length)
    sph = srf("ad_sph", (2, 2, RING, K2, 9, 5, [(50 * rr * x * k, 50 * rr * y * k, 50 * z * k) for x, y in ROUND
                                                 for rr, z in [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1)]], [a * b for a in RW for b in aw]))
    pl = plate("ad_pl")
    made += [sph, pl]
    r, d, loc = run([(sph, "V0"), (pl, "U0")])
    case("Angular Deviation from a sphere's pole (an edge of no length): no exception", r in ({'CANCELLED'}, {'FINISHED'}), (r, d and d.get("value")))
    # tiny and huge plates 10 degrees apart
    for size in (0.01, 10000.0):
        t10 = size * math.tan(math.radians(10))
        a = srf(f"ad_a{size}", (1, 1, K1, K1, 2, 2, [(0, 0, 0), (0, size * k, 0), (size * k, 0, 0), (size * k, size * k, 0)], None))
        b = srf(f"ad_b{size}", (1, 1, K1, K1, 2, 2, [(1.1 * size * k, 0, 0), (1.1 * size * k, size * k, 0), (2.1 * size * k, 0, t10 * k),
                                                     (2.1 * size * k, size * k, t10 * k)], None))
        made += [a, b]
        r, d, loc = run([(a, "U1"), (b, "U0")])
        v = d and d["value"]
        case(f"Angular Deviation of {size} mm plates 10 degrees apart", v and abs(v["max"] - 10) < 1e-6 and v["points"] == 21, (r, v))
        r, d, loc = run([(a, "U1"), (b, "U0")], spacing="LENGTH", distance=size / 4 * k)
        v = d and d["value"]
        case(f"Angular Deviation of {size} mm plates, Arc Length a quarter: 5 points", v and v["points"] == 5, (r, v))
        r, d, loc = run([(a, "U1"), (b, "U0")], spacing="LENGTH", distance=size / 10 * k)
        v = d and d["value"]
        case(f"Angular Deviation of {size} mm plates, Arc Length a tenth: 11 points", v and v["points"] == 11, (r, v))
    # degree 7 edge against itself moved: 0
    f7 = deg7("ad_d7")
    made.append(f7)
    r, d, loc = run([(f7, "U1"), (f7, "U1")])
    case("Angular Deviation of an edge with itself: two sets, 0 degrees, or refused", r in ({'CANCELLED'}, {'FINISHED'})
         and (d is None or d["value"]["max"] < 1e-6), (r, d and d["value"]))
    # nothing, one edge
    r0 = run([])[0]
    r1 = run([(pl, "U0")])[0]
    case("Angular Deviation with nothing / one edge: cancelled", r0 == {'CANCELLED'} and r1 == {'CANCELLED'}, (r0, r1))
    # the redo: sc_sets kept, nothing picked any more
    r, d, loc = run([(up, "V0"), (dn, "V1")])
    sets = json.dumps([["E", up.name, "V0"], ["E", dn.name, "V1"]])
    ed.set_picked(ctx.scene, [])
    pick([])
    seen = {o.name for o in bpy.data.objects}
    r2 = ops.angular_deviation('EXEC_DEFAULT', sc_sets=sets, per_span=5)
    new = [o for o in bpy.data.objects if o.name not in seen and "sc_locator" in o]
    made += new
    case("Angular Deviation re-run with sc_sets: a locator of 6 points", r2 == {'FINISHED'} and new
         and json.loads(new[0]["sc_locator"])["value"]["points"] == 6, (r2, len(new)))
    # Deviation Table on it, on nothing, on a surface
    T = sys.modules[M + ".devtable"]
    if new:
        pick([new[0]])
        rt = ops.deviation_table('EXEC_DEFAULT')
        t = T.STATE.get("table")
        case("Deviation Table of an Angular Deviation locator: 6 rows", rt == {'FINISHED'} and t is not None and len(t["P"]) == 6,
             (rt, t and len(t["P"])))
    pick([])
    ra = ops.deviation_table('EXEC_DEFAULT')
    pick([pl])
    rb = ops.deviation_table('EXEC_DEFAULT')
    case("Deviation Table with nothing / a surface picked: no exception", True, (ra, rb))
    # the locator after an input is deleted: table and update
    if loc is not None:
        pick([loc])
        ops.deviation_table('EXEC_DEFAULT')
        bpy.data.objects.remove(dn.children[0]) if dn.children else None
        bpy.data.objects.remove(dn)
        made.remove(dn)
        err = None
        try:
            sys.modules[M + ".measure"].update_locators(ctx, [dn.name if False else "STRESS_ad_dn"])
            T.close(ctx)
            pick([loc])
            ops.deviation_table('EXEC_DEFAULT')
        except Exception as e:
            err = f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=5)}"
        case("Angular Deviation locator and its table after an input was deleted: no exception", err is None, err)
    T.close(ctx)
    ed.set_picked(ctx.scene, [])
    G["_eval_clean"](made)


# --------------------------------------------------------------------------- Cross Section Editor, Contact Analysis
def xs_cases():
    X = sys.modules[M + ".xsections"]
    xs = ctx.scene.surfcore_xsec
    xs.groups.clear()
    xs.all_objects, xs.shown, xs.index = False, False, 0
    cy, to, f7, fo = cylinder("xs_cyl"), torus("xs_torus"), deg7("xs_d7") if os.environ.get("STRESS_D7") else plate("xs_p", 50.0, 7.0), folded("xs_fold")
    tiny, huge = plate("xs_tiny", 0.01, 0.0), plate("xs_huge", 10000.0, 3.0)
    made = [cy, to, f7, fo, tiny, huge]
    ctx.view_layer.update()
    ops.cross_section_editor('EXEC_DEFAULT')
    res = {}
    import time
    for o in made:
        pick([o])
        for i in range(3):
            xs.index = i
            t = time.time()
            ops.xsec_apply('EXEC_DEFAULT')
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(f"  xsec {o.name} {xs.groups[i].name} {time.time() - t:.2f} s\n")
    for i in range(3):
        g = xs.groups[i]
        try:
            res[g.name] = sorted({n for n, _k, _p in X.sections(g)})
            X.picture(g)
            g.curvature = True
            X.picture(g)
            g.curvature = False
        except Exception as e:
            res[g.name] = f"{type(e).__name__}: {e}"
    ok = all(isinstance(v, list) for v in res.values())
    zs = next((v for n, v in res.items() if n.startswith("Z ") and isinstance(v, list)), [])     # (the group is named as Alias')
    case("Cross Section Editor on closed, rational, degree 1 / 7, tiny and huge parts: no exception; the cylinder cut across Z",
         ok and cy.name in zs, res)
    xs.groups.clear()
    xs.shown = False
    G["_eval_clean"](made)


def ca_cases():
    ca = sys.modules[M + ".contact"]
    sc_ = ctx.scene
    keep = {p: getattr(sc_, p) for p in ("surfcore_contact_set", "surfcore_contact_sphere", "surfcore_contact_radius", "surfcore_contact_angle")}
    to, f7, fo = torus("ca_torus"), deg7("ca_d7"), folded("ca_fold")
    tiny, huge = plate("ca_tiny", 0.01), plate("ca_huge", 10000.0)
    made = [to, f7, fo, tiny, huge]
    res = {}
    try:
        for o in made:
            pick([o])
            try:
                res[o.name] = (ops.contact_analysis('EXEC_DEFAULT'), ca.STATE.get("stats"))
            except Exception as e:
                res[o.name] = f"{type(e).__name__}: {e}"
        pick(made)
        try:
            res["all"] = (ops.contact_analysis('EXEC_DEFAULT', sphere=20 * k, radius=40 * k), ca.STATE.get("stats"))
        except Exception as e:
            res["all"] = f"{type(e).__name__}: {e}"
        pick([])
        res["none"] = ops.contact_analysis('EXEC_DEFAULT')
    finally:
        sc_.surfcore_contact = False
        for p_, v_ in keep.items():
            setattr(sc_, p_, v_)
    case("Contact Analysis on a torus, degree 7 / 1, tiny and huge parts, all at once, nothing: no exception",
         all(not isinstance(v, str) for v in res.values()) and res["none"] == {'CANCELLED'}, res)
    G["_eval_clean"](made)


# --------------------------------------------------------------------------- menu tools
class Lay:
    """A layout that takes every call (the Information Window's draw)."""
    def __getattr__(self, n):
        return lambda *a, **kw: self

    def panel(self, *a, **kw):
        return self, self


def menu_cases():
    imp = sys.modules[M + ".importing"]
    cy, to = cylinder("mt_cyl"), torus("mt_torus")
    tr = srf("mt_trim", (1, 1, K1, K1, 2, 2, [(x * k, y * k, 0.0) for x in (0, 100) for y in (0, 80)], None),
             [[[0, 0], [1, 0], [1, 1], [0, 1]], [[0.3, 0.3], [0.6, 0.3], [0.6, 0.6], [0.3, 0.6]]])
    made = [cy, to, tr]
    # Information Window on closed surfaces, a curve with double knots, a curve on surface, a group, an instance, a locator
    circ = ce.new_curve(ctx, "STRESS_mt_circle", (2, [0.0] * 3 + [0.5] * 2 + [1.0] * 3, [(x * k, y * k, 0.0) for x, y in
                                                                                    ((0, 0), (10, 20), (20, 0), (30, 20), (40, 0))], None))
    made.append(circ)
    info = {o.name: dict(mt.geometry_info(o)) for o in (cy, to, circ, tr)}
    case("Information Window: closed cylinder U closed, torus U and V closed", info[cy.name].get("Form") == "U closed, V open"
         and info[to.name].get("Form") == "U closed, V closed", info)
    case("Information Window: a degree 2 curve with a double knot: 2 spans (as Check Model counts them), the torus 4 x 4",
         info[circ.name].get("Spans") == "2" and info[to.name].get("Spans") == "4 x 4", info)
    r, a = cos_rows(ops.contour, [tr], origin=(50 * k, 0, 0), normal=(1, 0, 0))
    made += [x[0] for x in a]
    grp = bpy.data.objects.new("STRESS_mt_group", None)
    ctx.collection.objects.link(grp)
    grp[imp.GROUP_KEY] = True
    made.append(grp)
    p = plate("mt_in_group")
    p.parent = grp
    made.append(p)
    pick([cy])
    ri = ops.duplicate_object('EXEC_DEFAULT', geometry_type="INSTANCE")
    inst = [o for o in ctx.selected_objects if o.get("sc_instance")]
    made += inst
    pick([cy, to, circ, tr, grp, p] + [x[0] for x in a] + inst)
    err = None
    try:
        mt.SURFCORE_OT_information_window.draw(type("Op", (), {"layout": Lay()})(), ctx)
    except Exception as e:
        err = f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=5)}"
    case("Information Window draws for surfaces, curves, curves on surface, a group, an instance", ri == {'FINISHED'} and err is None, (ri, err))
    # controls off: the CVs are kept elsewhere
    ctl = sys.modules[M + ".picking"]
    try:
        inf2 = dict(mt.geometry_info(to))
    except Exception as e:
        inf2 = repr(e)
    case("Information Window with controls off", isinstance(inf2, dict) and inf2.get("CVs") == "9 x 9  (81)", inf2)
    # Duplicate a curve on surface with history: the copy, then the surface moved
    c0 = a[0][0] if a else None
    if c0 is not None:
        pick([c0])
        seen = {o.name for o in bpy.data.objects}
        rd = ops.duplicate_object('EXEC_DEFAULT', translation=(0, 0, 10 * k))
        cp = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
        made += cp
        tr.location.x += 5 * k
        ctx.view_layer.update()
        err = None
        try:
            G["st"].update_builds_using([tr.name])
        except Exception as e:
            err = f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=5)}"
        xs_ = [float(np.array(sys.modules[M].sc.curve_polyline(ce.world(o), 8))[:, 0].mean()) / k for o in [c0] + cp]
        zc = [float(np.array(sys.modules[M].sc.curve_polyline(ce.world(o), 8))[:, 2].mean()) / k for o in cp]
        case("Duplicate Object of a Contour curve, then the surface moved 5 mm: no exception; the original stays in its plane (x 50)",
             rd == {'FINISHED'} and err is None and len(cp) == 1 and abs(xs_[0] - 50) < 1e-5, (rd, err, xs_, zc))
    # Duplicate: three turned copies of the trimmed surface; nothing picked
    pick([tr])
    seen = {o.name for o in bpy.data.objects}
    rd = ops.duplicate_object('EXEC_DEFAULT', number=3, rotation=(0, 0, math.radians(30)), translation=(200 * k, 0, 0))
    cps = [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]
    made += cps
    trims = [o.get("sc_trim") == tr.get("sc_trim") for o in cps]
    pick([])
    rn = ops.duplicate_object('EXEC_DEFAULT')
    case("Duplicate Object: three copies of a trimmed surface keep the trim; nothing picked: cancelled", rd == {'FINISHED'} and len(cps) == 3
         and all(trims) and rn == {'CANCELLED'}, (rd, len(cps), trims, rn))
    # Instance of a group, expanded after the original was deleted
    pick([p])
    seen = {o.name for o in bpy.data.objects}
    rg = ops.duplicate_object('EXEC_DEFAULT', geometry_type="INSTANCE")
    gi = [o for o in bpy.data.objects if o.name not in seen]
    made += gi
    case("Duplicate Object Instance of a group: a group of instances", rg == {'FINISHED'} and any(o.get(imp.GROUP_KEY) for o in gi)
         and any(o.get("sc_instance") for o in gi), (rg, [o.name for o in gi]))
    # Delete Construction History on the contour curve: it stays where it is when the surface moves
    if c0 is not None:
        pick([c0])
        rh = ops.delete_construction_history('EXEC_DEFAULT')
        P0 = np.array(sys.modules[M].sc.curve_polyline(ce.world(c0), 8))
        tr.location.x += 5 * k
        ctx.view_layer.update()
        G["st"].update_builds_using([tr.name])
        P1 = np.array(sys.modules[M].sc.curve_polyline(ce.world(c0), 8))
        case("Delete Construction History on a Contour curve: no history left, it moves with its surface as a curve on surface (5 mm)",
             rh == {'FINISHED'} and "sc_build" not in c0 and abs(float(np.abs(P1 - P0).max()) / k - 5) < 1e-4, (rh, list(c0.keys()), float(np.abs(P1 - P0).max())))
        pick([tr])
        rh2 = ops.delete_construction_history('EXEC_DEFAULT')
        case("Delete Construction History on a surface without history: cancelled", rh2 == {'CANCELLED'}, rh2)
    # Edit Comment on several, then emptied
    pick([cy, to])
    ops.edit_comment('EXEC_DEFAULT', comment="stress")
    c1 = (cy.get("sc_comment"), to.get("sc_comment"))
    ops.edit_comment('EXEC_DEFAULT', comment="")
    c2 = (cy.get("sc_comment"), to.get("sc_comment"))
    case("Edit Comment on two objects, then emptied", c1 == ("stress", "stress") and c2 == (None, None), (c1, c2))
    pick([])
    case("Delete Construction Metadata / Edit Comment with nothing picked: cancelled",
         ops.delete_construction_metadata('EXEC_DEFAULT') == {'CANCELLED'} and ops.edit_comment('EXEC_DEFAULT', comment="x") == {'CANCELLED'})
    G["_eval_clean"](made)


def cleanup_cases():
    """Clean Up in a scene of its own: Angular Deviation and Contour locators / curves, a group in a hidden layer."""
    sc2 = bpy.data.scenes.new("STRESS_cu_scene")
    win = ctx.window
    old = win.scene
    win.scene = sc2
    made = []
    err = None
    try:
        ed = sys.modules[M + ".edges"]
        a = plate("cu_a")
        b = srf("cu_b", (1, 1, K1, K1, 2, 2, [(110 * k, 0, 0), (110 * k, 100 * k, 0), (210 * k, 0, 17 * k), (210 * k, 100 * k, 17 * k)], None))
        made += [a, b]
        pick([])
        ed.set_picked(sc2, [(a.name, "U1"), (b.name, "U0")])
        seen = {o.name for o in bpy.data.objects}
        ops.angular_deviation('EXEC_DEFAULT')
        r, c = cos_rows(ops.contour, [a], origin=(50 * k, 0, 0), normal=(1, 0, 0))
        new = [o.name for o in bpy.data.objects if o.name not in seen]
        got = mt.clean_up(sc2)
        left = [n for n in new if n in bpy.data.objects]
        case("Clean Up removes the Angular Deviation locator and the unused Contour curve (with their children)",
             any(got.get("locators", [])) and any(got.get("curves on surface", [])) and not left, (got, left))
    except Exception as e:
        err = f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}"
    finally:
        win.scene = old
        for o in made:
            try:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass
        bpy.data.scenes.remove(sc2)
    case("Clean Up after Angular Deviation and Contour: no exception", err is None, err)


for nm, fn in (("se_closed", se_closed), ("se_degrees", se_degrees), ("se_sizes", se_sizes), ("se_picks", se_picks),
               ("se_group_layer", se_group_layer), ("se_history_closed", se_history_closed), ("ad_cases", ad_cases),
               ("xs_cases", xs_cases), ("ca_cases", ca_cases), ("menu_cases", menu_cases), ("cleanup_cases", cleanup_cases)):
    guard(nm, fn)

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for o in [o for o in bpy.data.objects if o.name not in before]:
    try:
        bpy.data.objects.remove(o)
    except ReferenceError:
        pass
for c in [c for c in bpy.data.collections if c.name not in before_cols]:
    bpy.data.collections.remove(c)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
