# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Symmetric Modeling, Symmetry Plane Align, Mirror (with history), Set Surface Orientation (orient_at) and Conform
Rig on hard inputs: closed (clamped) and periodic, rational, degree 1 and 7, trimmed, 0.01 mm and 10 m parts, a moved / turned /
scaled object in a group; partners followed after a CV move and after save + reload. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_edit_object.py
"""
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
se, sm, orient = sys.modules[M + ".surfedit"], sys.modules[M + ".symmodel"], sys.modules[M + ".orient"]
OUT = []
before = {o.name for o in bpy.data.objects}
ops = bpy.ops.surfcore
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_object.log")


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
    ob = root.create_cage("STRESSO_" + name, S, [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def lopsided(du=3, y0=-37.0, y1=43.0):
    """Across the XZ plane, not symmetric: Symmetric Modeling has something to do."""
    return G["_sw_plate"](lambda u, v: (100 * u, y0 + (y1 - y0) * v, 10 * math.sin(3 * u) + 6 * v), du, du, (0.3, 0.6) if du < 7 else (),
                          (0.5,) if du < 7 else ())


def rcyl():
    """A rational closed cylinder round Z, turned 10 degrees: not symmetric across Y = 0 CV by CV."""
    c, s = math.cos(0.17), math.sin(0.17)
    return (2, 1, RING, K1, 9, 2, [(40 * (x * c - y * s), 40 * (x * s + y * c), z) for x, y in ROUND for z in (0.0, 100.0)], [a for a in RW for _ in range(2)])


def periodic():
    S = sc.surface_revolve((1, [0.0, 0.0, 1.0, 1.0], [(50.0, 0, 0), (50.0, 0, 80.0)], None), (0, 0, 0), (0, 0, 1), 270.0, 3, 5)
    du, dv, ku, kv, nu, nv, P, Wt = se.surface_close(S, "V", False)
    T = [P[i * nv + j] for j in range(nv) for i in range(nu)]
    return (dv, du, kv, ku, nv, nu, T, None)


def folded():
    return (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (-30, 50)], None)


def normal(S, u, v):
    (a, b), (c, d) = se.domain(S)
    hu, hv = 1e-5 * (b - a), 1e-5 * (d - c)
    u, v = min(max(u, a + hu), b - hu), min(max(v, c + hv), d - hv)
    P = np.array(sc.surface_eval(S, [(u + hu, v), (u - hu, v), (u, v + hv), (u, v - hv)])[0])
    n = np.cross(P[0] - P[1], P[2] - P[3])
    return n / np.linalg.norm(n)


def cvs(ob):
    return np.array(se.sworld(ob)[6]) / k


def asym(ob, n=(0.0, 1.0, 0.0)):
    """Largest distance (mm) of a CV's mirror image across Y = 0 from the nearest CV."""
    P = cvs(ob)
    Q = P * np.array([1.0, -1.0, 1.0])
    return float(max(np.linalg.norm(P - q, axis=1).min() for q in Q))


def seam(S, direction="U"):
    (a, b), (c, d) = se.domain(S)
    t = np.linspace(0, 1, 7)
    P = sc.surface_eval(S, [(a, c + (d - c) * x) if direction == "U" else (a + (b - a) * x, c) for x in t])[0]
    Q = sc.surface_eval(S, [(b, c + (d - c) * x) if direction == "U" else (a + (b - a) * x, d) for x in t])[0]
    return float(np.abs(np.array(P) - np.array(Q)).max()) / k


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


def inputs():
    out = [("lopsided", srf("lop", lopsided()), 100.0), ("rational closed cylinder", srf("rcyl", rcyl()), 100.0),
           ("periodic pipe", srf("per", periodic()), 100.0), ("degree 1 folded", srf("fold", folded()), 100.0),
           ("degree 7", srf("d7", lopsided(7)), 100.0), ("0.01 mm", srf("tiny", lopsided(), scale=1e-4), 0.01),
           ("10 m", srf("huge", lopsided(), scale=100.0), 10000.0),
           ("trimmed", srf("trim", lopsided(), [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], [[0.2, 0.3], [0.2, 0.6], [0.5, 0.6], [0.5, 0.3]]]), 100.0)]
    grp = bpy.data.objects.new("STRESSO_group", None)
    ctx.collection.objects.link(grp)
    grp["sc_group"] = True
    grp.matrix_world = Matrix.Translation((30 * k, 0, 10 * k)) @ Matrix.Rotation(0.4, 4, "Z")
    ob = srf("xform", lopsided())
    ob.parent = grp
    ob.matrix_world = grp.matrix_world @ Matrix.Rotation(0.2, 4, "X") @ Matrix.Scale(1.5, 4)
    ctx.view_layer.update()
    out.append(("moved / turned / scaled in a group", ob, 150.0))
    return out


def clean(seen):
    for o in [o for o in bpy.data.objects if o.name not in seen]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass


def move_cv(ob, i, d):
    L = np.array(root.cage_points(ob))
    L[i] += np.array(d) * k
    root.set_cage_points(ob, [tuple(p) for p in L])
    sm.enforce(ob)
    ctx.view_layer.update()


# --------------------------------------------------------------------------- Symmetric Modeling
SYM = []


def t_symmetric():
    for label, ob, size in inputs():
        pick([ob])
        try:
            r = ops.symmetric_modeling('EXEC_DEFAULT', plane="Y")
        except Exception as e:
            case(f"Symmetric Modeling on {label}: no exception", False, f"{type(e).__name__}: {e}")
            continue
        a = asym(ob)
        cl = seam(se.sworld(ob)) if label in ("rational closed cylinder", "periodic pipe") else 0.0
        case(f"Symmetric Modeling across Y = 0 on {label}: every CV has its mirror partner, closed stays closed",
             r == {'FINISHED'} and a < 1e-6 * size and cl < 1e-6 * size, (r, a, cl, sm.KEY in ob))
        if r != {'FINISHED'} or sm.KEY not in ob:
            continue
        P0 = cvs(ob)
        i = int(np.argmax(np.abs(P0[:, 1])))                 # a CV well off the plane
        move_cv(ob, i, (0.0, 0.0, 0.03 * size))
        a2 = asym(ob)
        moved = int((np.linalg.norm(cvs(ob) - P0, axis=1) > 1e-6 * size).sum())
        cl = seam(se.sworld(ob)) if label in ("rational closed cylinder", "periodic pipe") else 0.0
        case(f"Symmetric {label}: a CV moved 3 % up, its partner follows (2 CVs moved, still symmetric, still closed)",
             a2 < 1e-6 * size and moved in (2, 4) and cl < 1e-6 * size, (a2, moved, cl))
        SYM.append((label, ob.name, size))


def t_align():
    seen = {o.name for o in bpy.data.objects}
    for du, label in ((3, "degree 3"), (7, "degree 7"), (1, "degree 1")):
        ob = srf(f"al{du}", G["_sw_plate"](lambda u, v: (100 * u, 5 + 80 * v, 10 * math.sin(3 * u) + 8 * v * v), du, du, (0.5,) if du == 3 else (), ()))
        pick([ob])
        r = ops.symmetry_align('EXEC_DEFAULT', plane="Y", edge="V0")
        S = se.sworld(ob)
        P = np.array(S[6]).reshape(S[4], S[5], 3) / k
        on = float(np.abs(P[:, 0, 1]).max())
        across = float(np.abs(P[:, 1, [0, 2]] - P[:, 0, [0, 2]]).max()) if du > 1 else 0.0
        case(f"Symmetry Plane Align V0 of a {label} plate onto Y = 0: the edge on the plane, the next row straight across it",
             r == {'FINISHED'} and on < 1e-6 and across < 1e-6, (r, on, across))
        if du > 1 and r == {'FINISHED'}:
            L = np.array(root.cage_points(ob))
            j = S[5]                         # the CV at (1, 0): moved along z
            L[j] += np.array((0, 0, 4.0 * k))
            root.set_cage_points(ob, [tuple(p) for p in L])
            sm.enforce(ob)
            S = se.sworld(ob)
            P = np.array(S[6]).reshape(S[4], S[5], 3) / k
            across = float(np.abs(P[:, 1, [0, 2]] - P[:, 0, [0, 2]]).max())
            case(f"Symmetry Plane Align {label}: an edge CV moved, the next row follows (tangent stays across)", across < 1e-6, across)
    clean(seen)


# --------------------------------------------------------------------------- Mirror with history, orientation
def t_mirror_history():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs():
        a0 = area(ob)
        s2 = {o.name for o in bpy.data.objects}
        pick([ob])
        r = ops.mirror('EXEC_DEFAULT', plane="Y", create_history=True)
        nw = [o for o in bpy.data.objects if o.name not in s2 and "sc_surface" in o]
        if len(nw) != 1:
            case(f"Mirror Y with history on {label}: one copy", False, (r, len(nw)))
            continue
        m = nw[0]
        d = float(np.abs(np.sort(cvs(m) * [1, -1, 1], axis=0) - np.sort(cvs(ob), axis=0)).max())
        case(f"Mirror Y with history on {label}: the CVs mirrored, area kept", r == {'FINISHED'} and d < 1e-6 * size and abs(area(m) - a0) < 1e-3 * a0,
             (r, d, a0, area(m)))
        L = np.array(root.cage_points(ob))
        L[0] += np.array((0, 0, 0.02 * size * k)) / (ob.matrix_world.to_scale()[0])
        root.set_cage_points(ob, [tuple(p) for p in L])
        se.replace_surface(ob, se.sworld(ob))
        ctx.view_layer.update()
        d = float(np.abs(np.sort(cvs(m) * [1, -1, 1], axis=0) - np.sort(cvs(ob), axis=0)).max())
        case(f"Mirror with history on {label}: follows a CV edit of the original", d < 1e-6 * size, d)
    clean(seen)


def t_orientation():
    seen = {o.name for o in bpy.data.objects}
    for label, ob, size in inputs():
        S0, a0 = se.sworld(ob), area(ob)
        (a, b), (c, d) = se.domain(S0)
        p = sc.surface_eval(S0, [(0.5 * (a + b), 0.5 * (c + d))])[0][0]
        n0 = normal(S0, 0.5 * (a + b), 0.5 * (c + d))
        view = tuple(float(x) for x in (n0 if n0 is not None else (0, 0, 1)))       # looking along the normal: it faces away
        ch = orient.orient_at(ob, p, view, True, "GEOMETRIC")
        S1 = se.sworld(ob)
        u, v, _ = sc.surface_closest(S1, tuple(p))
        n1 = normal(S1, u, v)
        dd = max(float(np.linalg.norm(np.array(sc.surface_eval(S1, [sc.surface_closest(S1, tuple(q))[:2]])[0][0]) - q)) for q in
                 np.array(sc.surface_eval(S0, [(a + (b - a) * x, c + (d - c) * y) for x in (0.1, 0.5, 0.9) for y in (0.1, 0.5, 0.9)])[0])) / k
        flipped = n1 is None or float(n0 @ n1) < -0.99
        cl = seam(S1, "V") if label in ("rational closed cylinder", "periodic pipe") else 0.0      # (U and V swapped)
        case(f"Set Geometric Orientation on {label}: turned, same shape and area, closed stays closed", ch and flipped and dd < 1e-6 * size
             and abs(area(ob) - a0) < 1e-3 * a0 and cl < 1e-6 * size, (ch, flipped, dd, a0, area(ob), cl))
        ch2 = orient.orient_at(ob, p, view, True, "GEOMETRIC")
        case(f"Set Geometric Orientation on {label} again the same way: nothing to do", not ch2, ch2)
        ch3 = orient.orient_at(ob, p, view, False, "VISUAL")
        case(f"Set Visual Orientation on {label}: the flag set, CVs kept", ch3 and ob.get("sc_opposite") and se.sworld(ob)[6] == S1[6],
             (ch3, ob.get("sc_opposite")))
    clean(seen)


# --------------------------------------------------------------------------- Conform Rig on closed targets
def t_conform_closed():
    seen = {o.name for o in bpy.data.objects}
    kn = [0.0] * 4 + [1.0] * 4
    dome = [(40 * (i - 1.5) * k, 80 / 3 * (j - 1.5) * k, ((24 if i in (1, 2) else 0) + (12 if j in (1, 2) else 0) + 50) * k) for i in range(4) for j in range(4)]
    for label, S in (("periodic pipe", periodic()), ("rational closed cylinder", rcyl())):
        tgt = srf("cf_" + label[:3], (S[0], S[1], S[2], S[3], S[4], S[5], [(x * 0.2, y * 0.2, z * 0.1 + 40) for x, y, z in S[6]], S[7]))
        dest = root.create_cage("STRESSO_cf_dest", (3, 3, kn, kn, 4, 4, dome, None), [ctx.collection])
        root.rebuild_display(dest)
        pick([tgt, dest])
        try:
            r = ops.conform_rig('EXEC_DEFAULT', keep_originals=False)
            e = None
        except Exception as x:
            r, e = None, f"{type(x).__name__}: {x}"
        res = bpy.data.objects.get(tgt.name)
        cl = seam(se.sworld(res)) if res is not None and "sc_surface" in res else None
        case(f"Conform Rig of a {label} onto a dome: no exception, stays closed", e is None and r in ({'FINISHED'}, {'CANCELLED'})
             and (cl is None or cl < 1e-6 * 100), (r, e, cl))
    clean(seen)


# --------------------------------------------------------------------------- save + reload
def t_reload():
    names = [(lab, n, s) for lab, n, s in SYM if n in bpy.data.objects]
    if not names:
        case("Symmetric objects to reload", False)
        return
    path = os.path.join(tempfile.gettempdir(), f"stress_object_{os.getpid()}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    globals()["ctx"] = bpy.context
    G["ctx"] = bpy.context
    for label, n, size in names:
        ob = bpy.data.objects[n]
        P0 = cvs(ob)
        i = int(np.argmax(P0[:, 1]))
        move_cv(ob, i, (0.0, 0.0, -0.02 * size))
        moved = int((np.linalg.norm(cvs(ob) - P0, axis=1) > 1e-6 * size).sum())
        case(f"After save + reload, symmetric {label}: a CV moved, its partner follows", asym(ob) < 1e-6 * size and moved in (2, 4), (asym(ob), moved))
    try:
        os.remove(path)
    except OSError:
        pass
    clean(before)


for nm, fn in (("symmetric", t_symmetric), ("align", t_align), ("mirror_history", t_mirror_history), ("orientation", t_orientation),
               ("conform_closed", t_conform_closed), ("reload", t_reload)):
    if os.environ.get("STRESS_ONLY") and nm not in os.environ["STRESS_ONLY"].split(","):
        continue
    guard(nm, fn)

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for o in [o for o in bpy.data.objects if o.name not in before]:
    try:
        bpy.data.objects.remove(o)
    except ReferenceError:
        pass
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
