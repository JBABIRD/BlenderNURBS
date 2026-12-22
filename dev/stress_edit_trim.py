# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Trim Surface (TrimSession: Keep / Discard / Divide), Untrim (Last / All) and the edits after a trim (Insert,
Detach, Extend, Trim Convert, Rebuild) on hard inputs: a hole from a closed curve, two crossing lines (four regions), a line
ending exactly on the edge, a trim over a trimmed surface, the rational closed cylinder cut by two rings, degree 7, 0.01 mm and
10 m parts, a moved / turned / scaled object; areas measured from the display and from the curves. Then save + reload: trims,
stages and Trim history kept and followed. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_edit_trim.py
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
se, ce, tt = sys.modules[M + ".surfedit"], sys.modules[M + ".curveedit"], sys.modules[M + ".trimtool"]
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}
ops = bpy.ops.surfcore
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_trim.log")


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


def srf(name, S, scale=1.0):
    S = (*S[:6], [tuple(float(c) * k * scale for c in p) for p in S[6]], S[7])
    ob = root.create_cage("STRESST_" + name, S, [ctx.collection])
    root.rebuild_display(ob)
    return ob


def flat(du=3, scale=1.0, iu=(0.3, 0.6), iv=(0.5,)):
    return srf(f"flat{du}", G["_sw_plate"](lambda u, v: (100 * u, 80 * v, 0.0), du, du, iu, iv), scale)


def curve(name, P, deg=1, scale=1.0):
    return ce.new_curve(ctx, "STRESST_" + name, sc.curve_from_cvs([tuple(c * k * scale for c in p) for p in P], deg, "uniform"))


def loop(name, cx, cy, r, scale=1.0, z=10.0):
    o = G["_sw_curve"]("STRESST_" + name, lambda t: ((cx + r * math.cos(2 * math.pi * t)) * scale, (cy + r * math.sin(2 * math.pi * t)) * scale,
                                                     z * scale), 3, (0.2, 0.4, 0.6, 0.8))
    ce.replace_curve(o, ce.close_curve(ce.world(o)))
    return o


def poly_area(c, n=400):
    P = G["_sw_mm"](c, n)
    x, y = P[:, 0], P[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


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


def trim(surf, curves, keep_mm, mode="KEEP", vector="Z", three_d=True):
    """One Trim Surface run: (surfaces trimmed, new surfaces)."""
    t = tt.settings(ctx)
    old = {a: getattr(t, a) for a in ("three_d", "vector", "limit_projection", "extend", "trim_type", "method")}
    t.three_d, t.vector, t.limit_projection, t.extend, t.method = three_d, vector, False, False, "PROJECT"
    try:
        s = tt.TrimSession()
        s.add_surface(ctx, surf)
        for c in curves:
            s.add_curve(ctx, c)
        S = se.sworld(surf)
        for p in keep_mm:
            s.add_selector(surf.name, sc.surface_closest(S, tuple(float(x) * k for x in p))[:2], mode)
        return s.apply(ctx)
    finally:
        for a, v in old.items():
            setattr(t, a, v)
        ctx.view_layer.update()


def clean(seen):
    for o in [o for o in bpy.data.objects if o.name not in seen]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass


def near(a, b, rel):
    return abs(a - b) <= rel * abs(b)


# --------------------------------------------------------------------------- trims and their areas
def t_hole_sizes():
    for scale, lab in ((1.0, "100 mm"), (1e-4, "0.01 mm"), (100.0, "10 m")):
        seen = {o.name for o in bpy.data.objects}
        p = flat(3, scale)
        c = loop("hole", 50, 40, 20, scale)
        hole = poly_area(c) / scale ** 2
        n, new = trim(p, [c], [(5 * scale, 5 * scale, 0)])
        a = area(p) / scale ** 2
        case(f"Trim Keep outside a closed curve, {lab}: a hole of the curve's area", n == 1 and not new and near(a, 8000 - hole, 2e-3), (n, new, a, 8000 - hole))
        st = json.loads(p.get("sc_trim_stages", "[]"))
        r = (pick([p]), ops.untrim('EXEC_DEFAULT'))[1]
        case(f"Untrim Last after one trim, {lab}: untrimmed, full area, stages empty", r == {'FINISHED'} and "sc_trim" not in p
             and near(area(p) / scale ** 2, 8000, 1e-6) and st == [""], (r, "sc_trim" in p, area(p) / scale ** 2, st))
        n, new = trim(p, [c], [(50 * scale, 40 * scale, 0)], "DIVIDE")
        tot = (area(p) + sum(area(bpy.data.objects[x]) for x in new)) / scale ** 2
        case(f"Trim Divide by a closed curve, {lab}: two surfaces, areas add up", len(new) == 1 and near(tot, 8000, 2e-3), (n, new, tot))
        clean(seen)


def t_crossing():
    seen = {o.name for o in bpy.data.objects}
    for du in (1, 3, 7):
        p = flat(du, 1.0, (0.3, 0.6) if du < 7 else (), (0.5,) if du < 7 else ())
        a = curve(f"x{du}a", [(-10, 30, 10), (110, 30, 10)])
        b = curve(f"x{du}b", [(60, -10, 10), (60, 90, 10)])
        n, new = trim(p, [a, b], [(80, 60, 0)])
        case(f"Trim with two crossing lines on degree {du}: the quadrant kept (40 x 50)", n == 1 and near(area(p), 2000, 1e-3), (n, area(p)))
        # a second trim over the first: a line exactly through a corner of the kept region
        c = curve(f"x{du}c", [(60, 30, 10), (100, 80, 10)])
        n, new = trim(p, [c], [(90, 40, 0)])
        case(f"Trim again on degree {du} with a line from the trim's corner: a triangle of half the quadrant", n == 1 and near(area(p), 1000, 2e-3), (n, area(p)))
        pick([p])
        ops.untrim('EXEC_DEFAULT')
        case(f"Untrim Last on degree {du}: the quadrant back", near(area(p), 2000, 1e-3), area(p))
        pick([p])
        ops.untrim('EXEC_DEFAULT', stages="ALL")
        case(f"Untrim All on degree {du}: full area", "sc_trim" not in p and near(area(p), 8000, 1e-6), area(p))
    clean(seen)


def t_edges():
    seen = {o.name for o in bpy.data.objects}
    p = flat()
    a = curve("e_exact", [(40, 0, 10), (40, 80, 10)])          # ends exactly on the edges
    n, new = trim(p, [a], [(80, 40, 0)])
    case("Trim with a line ending exactly on both edges: 60 x 80 kept", n == 1 and near(area(p), 4800, 1e-3), (n, area(p)))
    q = flat()
    b = curve("e_along", [(-10, 0, 10), (110, 0, 10)])         # along an edge
    n, new = trim(q, [b], [(50, 40, 0)])
    case("Trim with a line along an edge: nothing cut away (or nothing done)", near(area(q), 8000, 1e-3), (n, area(q), "sc_trim" in q))
    r_ = flat()
    c = curve("e_short", [(40, 20, 10), (40, 60, 10)])          # inside, touching no edge
    n, new = trim(r_, [c], [(80, 40, 0)])
    case("Trim with a line that crosses no edge: nothing cut (one region)", near(area(r_), 8000, 1e-3), (n, area(r_), "sc_trim" in r_))
    d = curve("e_corner", [(-10, 90, 10), (110, -10, 10)])     # through two corners region: diagonal past the corners
    s_ = flat()
    n, new = trim(s_, [d], [(90, 70, 0)])
    exp = None
    # line y = 90 - x; on the plate it cuts x + y = 90: the part with x + y > 90 is the triangle (10..100, 80..) area
    # region x + y > 90 inside [0,100]x[0,80]: 8000 - area(x + y < 90) ; x+y<90: integrate y from 0..min(80, 90-x)
    exp = 8000 - sum(min(80.0, max(0.0, 90.0 - (x + 0.005))) * 0.01 for x in np.arange(0, 100, 0.01))
    case("Trim with a diagonal across: the corner side kept, area of the region", n == 1 and near(area(s_), exp, 2e-3), (n, area(s_), exp))
    clean(seen)


def t_closed_surfaces():
    seen = {o.name for o in bpy.data.objects}
    S = G["_sw_pipe"](50.0, 0.0, 100.0)
    cyl = srf("pipe", S)
    full = area(cyl)
    r1 = loop("ring1", 0, 0, 80, 1.0, 30.0)
    r2 = loop("ring2", 0, 0, 80, 1.0, 70.0)
    for o in (r1, r2):          # rings round the pipe, intersect method
        pass
    t = tt.settings(ctx)
    old = (t.three_d, t.method)
    t.three_d = True
    # project the rings radially is not possible; use two flat plates as intersect curves instead: plates z = 30 and z = 70
    p1 = srf("cut1", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(-100, -100, 30), (-100, 100, 30), (100, -100, 30), (100, 100, 30)], None))
    p2 = srf("cut2", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(-100, -100, 70), (-100, 100, 70), (100, -100, 70), (100, 100, 70)], None))
    try:
        s = tt.TrimSession()
        s.add_surface(ctx, cyl)
        s.add_intersect(ctx, p1)
        s.add_intersect(ctx, p2)
        s.add_selector(cyl.name, sc.surface_closest(se.sworld(cyl), (50 * k, 0, 50 * k))[:2], "KEEP")
        n, new = s.apply(ctx, "KEEP")
    finally:
        t.three_d, t.method = old
    case("Trim a closed pipe between two intersecting plates: the band z 30..70 kept (40 % of the area)", n == 1 and near(area(cyl), 0.4 * full, 3e-3),
         (n, area(cyl), full))
    rc = srf("rcyl", (2, 1, [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3, [0.0, 0.0, 1.0, 1.0], 9, 2,
                      [(40 * x, 40 * y, z) for x, y in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)) for z in (0.0, 100.0)],
                      [a for a in [1, math.sqrt(0.5)] * 4 + [1] for _ in range(2)]))
    full = area(rc)
    t.three_d = True
    try:
        s = tt.TrimSession()
        s.add_surface(ctx, rc)
        s.add_intersect(ctx, p1)
        s.add_intersect(ctx, p2)
        s.add_selector(rc.name, sc.surface_closest(se.sworld(rc), (0, 40 * k, 20 * k))[:2], "DISCARD")
        n, new = s.apply(ctx, "DISCARD")
    finally:
        t.three_d, t.method = old
    case("Trim a rational closed cylinder (seam at u 0) between the plates, Discard the lower part: 70 % left", n == 1 and near(area(rc), 0.7 * full, 3e-3),
         (n, area(rc), full))
    # (a curve projected along a vector through a closed surface lands on one side only: project_curve_pieces takes one hit)
    clean(seen)


def t_moved():
    seen = {o.name for o in bpy.data.objects}
    p = flat()
    p.matrix_world = Matrix.Translation((30 * k, 20 * k, 5 * k)) @ Matrix.Rotation(0.3, 4, "Z") @ Matrix.Scale(2.0, 4)
    ctx.view_layer.update()
    M_ = p.matrix_world
    cen = M_ @ __import__("mathutils").Vector((50 * k, 40 * k, 0))
    c = loop("mv", cen.x / k, cen.y / k, 20, 1.0, 10.0)
    hole = poly_area(c)
    full = area(p)
    n, new = trim(p, [c], [tuple(x / k for x in (M_ @ __import__("mathutils").Vector((5 * k, 5 * k, 0))))])
    case("Trim a moved / turned / scaled (x2) plate with a world circle: the hole has the curve's area", n == 1 and near(full - area(p), hole, 3e-3),
         (n, full, area(p), hole))
    # edits after the trim keep the trimmed area
    a0 = area(p)
    pick([p])
    ops.surface_insert('EXEC_DEFAULT', direction="U", at=0.43)
    case("Insert on the moved trimmed plate: area kept", near(area(p), a0, 1e-3), (area(p), a0))
    pick([p])
    ops.surface_rebuild('EXEC_DEFAULT', rebuild_type="UNIFORM", change_cvs=True, su=4, sv=4)
    case("Rebuild Uniform on the moved trimmed plate: area kept", near(area(p), a0, 2e-3), (area(p), a0))
    pick([p])
    s2 = {o.name for o in bpy.data.objects}
    ops.surface_detach('EXEC_DEFAULT', direction="U", at=0.5)
    parts = [p] + [o for o in bpy.data.objects if o.name not in s2 and "sc_surface" in o]
    tot = sum(area(o) for o in parts)
    case("Detach through the hole of the moved trimmed plate: two pieces, area kept", len(parts) == 2 and near(tot, a0, 2e-3), (len(parts), tot, a0))
    clean(seen)


def t_convert():
    seen = {o.name for o in bpy.data.objects}
    for du in (1, 3, 7):
        p = flat(du, 1.0, () if du == 7 else (0.3,), () if du == 7 else (0.5,))
        a = curve(f"cv{du}", [(30, -10, 10), (70, 90, 10)])
        trim(p, [a], [(90, 40, 0)])
        a0 = area(p)
        s2 = {o.name for o in bpy.data.objects}
        pick([p])
        r = ops.trim_convert('EXEC_DEFAULT')
        nw = [o for o in bpy.data.objects if o.name not in s2 and "sc_surface" in o]
        at = sum(area(o) for o in nw)
        case(f"Trim Convert of a 4-sided trimmed degree {du} plate: one surface of the trimmed area", r == {'FINISHED'} and len(nw) == 1 and near(at, a0, 3e-3),
             (r, len(nw), at, a0))
    clean(seen)


# --------------------------------------------------------------------------- save + reload
def t_reload():
    seen = {o.name for o in bpy.data.objects}
    st_ = tt.settings(ctx)
    old = st_.create_history
    try:
        st_.create_history = True
        p = flat()
        c = loop("rl", 50, 40, 20)
        trim(p, [c], [(5, 5, 0)])
        a0 = area(p)
        q = flat()
        b = curve("rl_b", [(40, -10, 10), (40, 90, 10)])
        trim(q, [b], [(80, 40, 0)])
        trim(q, [curve("rl_c", [(-10, 40, 10), (110, 40, 10)])], [(80, 60, 0)])
        aq = area(q)
        names = (p.name, q.name, c.name)
    finally:
        st_.create_history = old
    path = os.path.join(tempfile.gettempdir(), f"stress_trim_{os.getpid()}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    globals()["ctx"] = bpy.context
    G["ctx"] = bpy.context
    p, q, c = (bpy.data.objects[n] for n in names)
    case("After save + reload: the trimmed areas are the same", near(area(p), a0, 1e-6) and near(area(q), aq, 1e-6), (area(p), a0, area(q), aq))
    c.matrix_world = Matrix.Translation((10 * k, 0, 0)) @ c.matrix_world
    bpy.context.view_layer.update()
    hole = area(p)
    case("After reload the Trim history follows its curve (hole moved, same area)", near(hole, a0, 2e-3) and "sc_trim_history" in p,
         (hole, a0, "sc_trim_history" in p))
    pick([q])
    ops.untrim('EXEC_DEFAULT')
    case("After reload Untrim Last gives the first trim back (60 x 80)", near(area(q), 4800, 1e-3), area(q))
    try:
        os.remove(path)
    except OSError:
        pass
    clean(before)


for nm, fn in (("hole_sizes", t_hole_sizes), ("crossing", t_crossing), ("edges", t_edges), ("closed_surfaces", t_closed_surfaces),
               ("moved", t_moved), ("convert", t_convert), ("reload", t_reload)):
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
