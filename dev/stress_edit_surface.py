# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the Surface Edit / Object Edit tools (Insert, Rebuild, Detach, Extend, Close, Smooth, Planarize Hull, Reverse,
Mirror, Object Offset, Untrim, Trim Convert) on hard inputs: closed (clamped) and periodic, rational, degree 1 and 7, multiple
knots, trimmed with a hole, 0.01 mm and 10 m parts, a moved / turned / scaled object in a group; nothing / the wrong kind picked,
the options window's re-run by sc_inputs. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_edit_surface.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made."""
import json
import math
import os
import sys
import tempfile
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
before_cols = {c.name for c in bpy.data.collections}
ops = bpy.ops.surfcore
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_edit.log")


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


w = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w, 1, w, 1, w, 1, w, 1]
K1 = [0.0, 0.0, 1.0, 1.0]


def srf(name, S, loops=None, scale=1.0):
    S = (*S[:6], [tuple(float(c) * k * scale for c in p) for p in S[6]], S[7])
    ob = root.create_cage("STRESS_" + name, S, [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def bumpy(du=3, iu=(0.3, 0.6), iv=(0.5,)):
    return G["_sw_plate"](lambda u, v: (100 * u, 80 * v, 15 * math.sin(3 * u) * math.cos(2 * v)), du, du, iu, iv)


def rcyl():
    return (2, 1, RING, K1, 9, 2, [(40 * x, 40 * y, z) for x, y in ROUND for z in (0.0, 100.0)], [a for a in RW for _ in range(2)])


def periodic():
    """An open 270 degree pipe (degree 3) closed by Close: periodic in U."""
    S = sc.surface_revolve((1, [0.0, 0.0, 1.0, 1.0], [(50.0, 0, 0), (50.0, 0, 80.0)], None), (0, 0, 0), (0, 0, 1), 270.0, 3, 5)
    du, dv, ku, kv, nu, nv, P, Wt = se.surface_close(S, "V", False)          # (V runs round the axis: closed there, then U and V swapped)
    T = [P[i * nv + j] for j in range(nv) for i in range(nu)]
    return (dv, du, kv, ku, nv, nu, T, None if Wt is None else [Wt[i * nv + j] for j in range(nv) for i in range(nu)])


def folded():
    return (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)], None)


def deg7():
    K = [0.0] * 8 + [1.0] * 8
    return (7, 7, K, K, 8, 8, [(100 * i / 7, 100 * j / 7, 20 * math.sin(i * 0.9) * math.cos(j * 0.7)) for i in range(8) for j in range(8)], None)


HOLE = [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        [[0.3, 0.3], [0.3, 0.7], [0.7, 0.7], [0.7, 0.3]]]
EDGE_CUT = [[[0.0, 0.0], [0.6, 0.0], [0.6, 1.0], [0.0, 1.0]]]           # a trim along three boundary edges


def inputs():
    """(label, object, size in mm) of the hard inputs; fresh objects every call."""
    out = [("bumpy", srf("bumpy", bumpy()), 100.0), ("double knot", srf("mult", bumpy(3, (0.5, 0.5), ())), 100.0),
           ("rational closed cylinder", srf("rcyl", rcyl()), 100.0), ("periodic pipe", srf("per", periodic()), 100.0),
           ("degree 1 folded", srf("fold", folded()), 100.0), ("degree 7", srf("d7", deg7()), 100.0),
           ("0.01 mm", srf("tiny", bumpy(), scale=1e-4), 0.01), ("10 m", srf("huge", bumpy(), scale=100.0), 10000.0),
           ("trimmed with a hole", srf("hole", bumpy(), HOLE), 100.0), ("trim on the edges", srf("edgecut", bumpy(), EDGE_CUT), 100.0)]
    grp = bpy.data.objects.new("STRESS_group", None)
    ctx.collection.objects.link(grp)
    grp["sc_group"] = True
    grp.matrix_world = Matrix.Translation((30 * k, -20 * k, 10 * k)) @ Matrix.Rotation(0.4, 4, "Z")
    ob = srf("xform", bumpy())
    ob.parent = grp
    ob.matrix_world = grp.matrix_world @ Matrix.Rotation(0.7, 4, "X") @ Matrix.Scale(1.5, 4)
    ctx.view_layer.update()
    out.append(("moved / turned / scaled in a group", ob, 150.0))
    return out, grp


def W(ob):
    return se.sworld(ob)


def grid(S, n=9, inset=0.0):
    (a, b), (c, d) = se.domain(S)
    t = np.linspace(inset, 1 - inset, n)
    return [(a + (b - a) * x, c + (d - c) * y) for x in t for y in t]


def pts(S, n=9, inset=0.0):
    return np.array(sc.surface_eval(S, grid(S, n, inset))[0])


def dist_to(P, surfaces):
    """Largest distance (mm) of points P (world, units) from the nearest of the surfaces."""
    worst = 0.0
    for p in P:
        best = 9e99
        for S in surfaces:
            u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
            q = np.array(sc.surface_eval(S, [(u, v)])[0][0])
            best = min(best, float(np.linalg.norm(q - p)))
        worst = max(worst, best)
    return worst / k


def true_area(S, n=101):
    """Area (mm2) of an untrimmed world surface from a fine grid (not its display)."""
    (a, b), (c, d) = se.domain(S)
    P = np.array(sc.surface_eval(S, [(x, y) for x in np.linspace(a, b, n) for y in np.linspace(c, d, n)])[0]).reshape(n, n, 3)
    p, q, r, s_ = P[:-1, :-1], P[1:, :-1], P[1:, 1:], P[:-1, 1:]
    return float((np.linalg.norm(np.cross(q - p, r - p), axis=2).sum() + np.linalg.norm(np.cross(r - p, s_ - p), axis=2).sum()) / 2) / k ** 2


def area(ob):
    dc = root.display_child(ob)
    if dc is None:
        return 0.0
    mw = dc.matrix_world
    V = [mw @ v.co for v in dc.data.vertices]
    tot = 0.0
    for p in dc.data.polygons:
        a = V[p.vertices[0]]
        for i in range(1, len(p.vertices) - 1):
            tot += ((V[p.vertices[i]] - a).cross(V[p.vertices[i + 1]] - a)).length / 2
    return tot / k ** 2


def seam(S, direction="U"):
    """Gap (mm) between the two ends of a surface in a direction (0 for closed)."""
    (a, b), (c, d) = se.domain(S)
    t = np.linspace(0, 1, 7)
    if direction == "U":
        P = sc.surface_eval(S, [(a, c + (d - c) * x) for x in t])[0]
        Q = sc.surface_eval(S, [(b, c + (d - c) * x) for x in t])[0]
    else:
        P = sc.surface_eval(S, [(a + (b - a) * x, c) for x in t])[0]
        Q = sc.surface_eval(S, [(a + (b - a) * x, d) for x in t])[0]
    return float(np.abs(np.array(P) - np.array(Q)).max()) / k


def new_objs(seen):
    return [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o]


def clean(seen):
    for o in [o for o in bpy.data.objects if o.name not in seen]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass


def run(op, obs, **kw):
    pick(obs)
    return op('EXEC_DEFAULT', **kw)


def closed_u(label):
    return label in ("rational closed cylinder", "periodic pipe")


# --------------------------------------------------------------------------- shape-keeping edits
def t_insert():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        S0, a0 = W(ob), area(ob)
        r = run(ops.surface_insert, [ob], direction="U", at=0.37)
        S1 = W(ob)
        d = dist_to(pts(S0), [S1])
        case(f"Insert U 0.37 on {label}: shape kept, one more CV row, trimmed area kept", r == {'FINISHED'} and d < 1e-6 * size and S1[4] == S0[4] + 1
             and abs(area(ob) - a0) < 1e-3 * a0, (r, d, S0[4], S1[4], a0, area(ob)))
        r = run(ops.surface_insert, [ob], direction="V", at=0.5)
        d = dist_to(pts(S0), [W(ob)])
        case(f"Insert V 0.5 on {label}: shape kept", r == {'FINISHED'} and d < 1e-6 * size, (r, d))
    clean(seen)


def t_rebuild():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        S0, a0 = W(ob), area(ob)
        r = run(ops.surface_rebuild, [ob])
        d = dist_to(pts(S0, 7), [W(ob)])
        case(f"Rebuild (default) on {label}: within its tolerance, area kept", r == {'FINISHED'} and d <= 1.0 + 1e-6 and abs(area(ob) - a0) < 0.02 * a0,
             (r, d, a0, area(ob)))
        S0 = W(ob)
        r = run(ops.surface_rebuild, [ob], rebuild_type="UNIFORM", change_cvs=True, su=6, sv=5)
        S1 = W(ob)
        d = dist_to(pts(S0, 7), [S1])
        cl = seam(S1) if closed_u(label) else 0.0
        case(f"Rebuild Uniform 6 x 5 on {label}: runs, closed stays closed", r == {'FINISHED'} and cl < 1e-6 * size, (r, d, cl, S1[4], S1[5]))
    clean(seen)


def t_detach():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        trimmed = "sc_trim" in ob
        S0, a0 = W(ob), (area(ob) if trimmed else true_area(W(ob)))       # (a display cuts a degree 1 fold off between its points)
        s2 = {o.name for o in bpy.data.objects}
        r = run(ops.surface_detach, [ob], direction="U", at=0.4)
        parts = [o for o in [ob] + new_objs(s2) if o.name in bpy.data.objects]
        d = dist_to(pts(S0), [W(o) for o in parts])
        at = sum(area(o) if trimmed else true_area(W(o)) for o in parts)
        case(f"Detach U 0.4 on {label}: the pieces cover the surface, area kept", r == {'FINISHED'} and d < 1e-6 * size and abs(at - a0) < 2e-3 * a0
             and len(parts) == (1 if label == "periodic pipe" else 2), (r, d, len(parts), a0, at))
    clean(seen)


def t_extend():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        S0, a0 = W(ob), area(ob)
        L = 0.1 * size
        r = run(ops.surface_extend, [ob], edge="V1", length=L * k)
        S1 = W(ob)
        d = dist_to(pts(S0), [S1])
        trimmed = "sc_trim" in ob
        grown = area(ob) - a0
        case(f"Extend V1 by 10 % on {label}: old part kept, area {'kept (trimmed)' if trimmed else 'grown'}", r == {'FINISHED'} and d < 1e-5 * size
             and (abs(grown) < 2e-3 * a0 if trimmed else grown > 0.03 * a0), (r, d, a0, area(ob)))
        S0 = W(ob)
        s2 = {o.name for o in bpy.data.objects}
        r = run(ops.surface_extend, [ob], edge="U0", extend_type="LINEAR", length=L * k, merge=False)
        nw = new_objs(s2)
        d = dist_to(pts(S0), [W(ob)])
        if closed_u(label):
            case(f"Extend Linear U0 merge off on the closed {label}: no piece, nothing changed", r == {'FINISHED'} and not nw and d < 1e-9 * size, (r, len(nw), d))
        else:
            P5 = pts(W(nw[0]), 5) if nw else None
            touch = min(dist_to(P5[:5], [S0]), dist_to(P5[-5:], [S0])) if nw else 9       # (one of its two U edges)
            case(f"Extend Linear U0 merge off on {label}: one piece touching the edge, original kept", r == {'FINISHED'} and len(nw) == 1 and d < 1e-9 * size
                 and touch < 1e-5 * size, (r, len(nw), d, touch))
    clean(seen)


def t_close_reverse_mirror():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        S0 = W(ob)
        if "sc_trim" not in ob:
            r = run(ops.surface_close, [ob], direction="U")
            S1 = W(ob)
            case(f"Close U on {label}: closed afterwards (opened if it was periodic)", r == {'FINISHED'} and
                 (seam(S1) > 1e-3 * size if label == "periodic pipe" else seam(S1) < 1e-6 * size), (r, seam(S1)))
            run(ops.surface_close, [ob], direction="U")
            d = dist_to(pts(S0, 5), [W(ob)])
            case(f"Close twice on {label}: runs", True, d)
        S0 = W(ob)
        a0 = area(ob)
        r = run(ops.surface_reverse, [ob])
        d = dist_to(pts(S0), [W(ob)])
        case(f"Reverse Direction on {label}: same shape, area kept", r == {'FINISHED'} and d < 1e-6 * size and abs(area(ob) - a0) < 1e-3 * a0, (r, d, a0, area(ob)))
        s2 = {o.name for o in bpy.data.objects}
        r = run(ops.mirror, [ob], plane="Y", create_history=False)
        nw = new_objs(s2)
        P = pts(S0) * np.array([1.0, -1.0, 1.0])
        piv = None
        if nw:
            d = dist_to(P, [W(nw[0])])
            if d > 1e-6 * size:                  # mirrored across the object's pivot plane?
                piv = d
        case(f"Mirror Y on {label}: one mirrored copy, area kept", r == {'FINISHED'} and len(nw) == 1 and abs(area(nw[0]) - a0) < 1e-3 * a0,
             (r, len(nw), piv, a0, [area(o) for o in nw]))
    clean(seen)


def t_hull_edits():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        S0 = W(ob)
        r = run(ops.smooth_hull, [ob], factor=0.2)
        S1 = W(ob)
        cl = seam(S1) if closed_u(label) else 0.0
        d = dist_to(pts(S0, 5), [S1])
        case(f"Smooth on {label}: runs, closed stays closed, moves less than the part", r == {'FINISHED'} and cl < 1e-6 * size and d < 0.5 * size,
             (r, cl, d))
        S0 = W(ob)
        r = run(ops.planarize_hull, [ob], kind="ALL_U", plane="BEST")
        S1 = W(ob)
        cl = seam(S1) if closed_u(label) else 0.0
        case(f"Planarize Hull All U Best fit on {label}: runs, closed stays closed", r in ({'FINISHED'}, {'CANCELLED'}) and cl < 1e-6 * size,
             (r, cl, dist_to(pts(S0, 5), [S1])))
    clean(seen)


def t_offset():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        S0 = W(ob)
        s2 = {o.name for o in bpy.data.objects}
        D = 0.02 * size
        try:
            r = run(ops.object_offset, [ob], distance=D * k)
        except RuntimeError as e:          # (poll failed)
            r = str(e)
        nw = new_objs(s2)
        if label == "periodic pipe":            # (refused: "a closed (periodic) surface: use Surface Offset")
            case(f"Object Offset on the {label}: refused, nothing made", r == {'CANCELLED'} and not nw, (r, len(nw)))
            continue
        if not nw:
            case(f"Object Offset {D:g} mm on {label}: a result", False, r)
            continue
        P = np.concatenate([pts(W(o), 7, 0.05) for o in nw])
        dd = []
        for p in P:
            u, v, _d = sc.surface_closest(S0, tuple(map(float, p)))
            dd.append(float(np.linalg.norm(np.array(sc.surface_eval(S0, [(u, v)])[0][0]) - p)) / k)
        err = max(abs(x - D) for x in dd)
        rel = {"degree 1 folded": 0.3, "degree 7": 0.01}.get(label, 5e-3)    # (the original's knots kept: 0.58 mm at the fold, 0.014 mm on degree 7)
        case(f"Object Offset {D:g} mm on {label}: the offset lies {D:g} mm away ({rel * 100:g} %)", r == {'FINISHED'} and err < rel * D, (r, len(nw), err, D))
    clean(seen)


def t_trim_tools():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs()[0]:
        if "sc_trim" not in ob:
            continue
        a0 = area(ob)
        s2 = {o.name for o in bpy.data.objects}
        r = run(ops.trim_convert, [ob])
        nw = new_objs(s2)
        at = sum(area(o) for o in nw)
        if label == "trimmed with a hole":      # (refused with Alias' message: "Trimmed region does not have 4 edges")
            case(f"Trim Convert on {label}: refused, nothing made", r == {'CANCELLED'} and not nw, (r, len(nw)))
        else:
            case(f"Trim Convert on {label}: new surface(s) of the trimmed area", r == {'FINISHED'} and nw and abs(at - a0) < 0.01 * a0, (r, len(nw), a0, at))
        S0 = W(ob)
        r = run(ops.untrim, [ob])
        case(f"Untrim on {label} (loops only, no trim stages): untrimmed, full area", r == {'FINISHED'} and "sc_trim" not in ob
             and area(ob) > a0 * 1.05, (r, "sc_trim" in ob, area(ob), a0))
    clean(seen)


# --------------------------------------------------------------------------- nothing / the wrong kind picked; sc_inputs
def t_picks():
    seen = {o.name for o in bpy.data.objects}
    crv = G["mk"]("STRESS_crv", [(0, 0, 0), (50, 20, 0), (100, 0, 0)], 2)
    me = bpy.data.meshes.new("STRESS_mesh")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    mo = bpy.data.objects.new("STRESS_mesh", me)
    ctx.collection.objects.link(mo)
    emp = bpy.data.objects.new("STRESS_empty", None)
    ctx.collection.objects.link(emp)
    tools = [("surface_insert", {}), ("surface_rebuild", {}), ("surface_detach", {}), ("surface_extend", {}), ("surface_close", {}),
             ("smooth_hull", {}), ("planarize_hull", {}), ("surface_reverse", {}), ("mirror", {}), ("duplicate_mirror", {}),
             ("object_offset", {}), ("untrim", {}), ("trim_convert", {}), ("symmetric_modeling", {}), ("symmetry_align", {}),
             ("orient_normals", {}), ("to_bezier", {}), ("surface_attach", {})]
    for name, kw in tools:
        op = getattr(ops, name)
        for what, obs in (("nothing", []), ("a mesh", [mo]), ("an empty", [emp]), ("a curve", [crv])):
            n0 = len(bpy.data.objects)
            try:
                r = run(op, obs, **kw)
                e = None
            except RuntimeError as x:
                r, e = None, str(x).splitlines()[0]
            except Exception as x:
                r, e = None, f"{type(x).__name__}: {x}\n{traceback.format_exc(limit=6)}"
            bad = e is not None and not ("poll" in e or "context is incorrect" in e)
            made = len(bpy.data.objects) - n0
            if name in ("mirror", "duplicate_mirror", "object_offset", "symmetric_modeling", "symmetry_align") and what == "a curve":
                continue
            case(f"{name} with {what} picked: no exception, nothing made", not bad and made == 0, (r, e, made))
    clean(seen)
    me = bpy.data.meshes.get("STRESS_mesh")
    if me:
        bpy.data.meshes.remove(me)


def t_sc_inputs():
    seen = {o.name for o in bpy.data.objects}
    for name, kw, check in (("surface_insert", {"direction": "U", "at": 0.37}, lambda S0, S1: S1[4] == S0[4] + 1),
                            ("surface_extend", {"length": 10 * k}, lambda S0, S1: True),
                            ("smooth_hull", {}, lambda S0, S1: True), ("surface_reverse", {}, lambda S0, S1: True)):
        a = srf("in_a", bumpy())
        b = srf("in_b", bumpy())
        b.location.z += 50 * k
        ctx.view_layer.update()
        props = getattr(ops, name).get_rna_type().properties.keys()
        if "sc_inputs" not in props:
            case(f"{name}: has sc_inputs for the options window's re-run", False, props)
            continue
        S0 = [W(a), W(b)]
        pick([])
        r = getattr(ops, name)('EXEC_DEFAULT', sc_inputs=json.dumps([a.name, b.name]), **kw)
        S1 = [W(a), W(b)]
        changed = [S0[i][6] != S1[i][6] or S0[i][2] != S1[i][2] for i in range(2)]
        case(f"{name} re-run with sc_inputs, nothing picked: both surfaces edited", r == {'FINISHED'} and all(changed)
             and all(check(S0[i], S1[i]) for i in range(2)), (r, changed))
        clean(seen)


for nm, fn in (("insert", t_insert), ("rebuild", t_rebuild), ("detach", t_detach), ("extend", t_extend),
               ("close_reverse_mirror", t_close_reverse_mirror), ("hull_edits", t_hull_edits), ("offset", t_offset),
               ("trim_tools", t_trim_tools), ("picks", t_picks), ("sc_inputs", t_sc_inputs)):
    if os.environ.get("STRESS_ONLY") and nm not in os.environ["STRESS_ONLY"].split(","):
        continue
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
