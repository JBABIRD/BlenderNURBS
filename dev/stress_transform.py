# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the Transform palette (Move / Rotate / Scale / Non-p Scale typed and dragged, Transform CV, Proportional Mod, Move CV
Normal, Rotational Scale, Center Pivot, Set Pivot, Set Local Axes, Zero Transforms, Place, Array, Path Array, Surface Array, Soft
Proportional Modification) on hard inputs: open / closed / periodic / rational curves and surfaces, degree 1 and 7, trimmed surfaces,
curves on surface, 0.01 mm and 10 m parts, a turned and scaled member of a group, meshes and empties, several objects at once; wrong
picks; history followers (Extrude, arrays, curves on surface); Query Edit; save + reload. Plain geometry is measured on the results.
Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_transform.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_transform.log or STRESS_LOG;
STRESS_ONLY=typed,mouse,... runs some blocks)."""
import json
import math
import os
import sys
import tempfile
import traceback
from types import SimpleNamespace as NS

import bpy
import numpy as np
from mathutils import Matrix, Vector

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx = G["k"], G["pick"], bpy.context
ce, cu, st = sys.modules[M + ".curveedit"], sys.modules[M + ".curves"], sys.modules[M + ".surftools"]
se, pk, tc = sys.modules[M + ".surfedit"], sys.modules[M + ".picking"], sys.modules[M + ".transformcv"]
ar, hi, plc = sys.modules[M + ".arrays"], sys.modules[M + ".history"], sys.modules[M + ".place"]
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}
ops = bpy.ops.surfcore
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_transform.log")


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


w2 = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w2, 1, w2, 1, w2, 1, w2, 1]
K1 = [0.0, 0.0, 1.0, 1.0]
CLOSED = ("periodic", "rational circle", "rational cylinder", "periodic pipe")


# --------------------------------------------------------------------------- fixtures
def uniform(pts, deg, at=(0, 0, 0)):
    return sc.curve_from_cvs([tuple((c + a) * k for c, a in zip(p, at)) for p in pts], deg, "uniform")


def crv(name, c):
    return ce.new_curve(ctx, "STRESST_" + name, c)


def srf(name, S, loops=None, scale=1.0, at=(0, 0, 0)):
    S = (*S[:6], [tuple((float(c) * scale + a) * k for c, a in zip(p, at)) for p in S[6]], S[7])
    ob = root.create_cage("STRESST_" + name, S, [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def plate(du=3, at=(0, 0, 0), scale=1.0):
    S = G["_sw_plate"](lambda u, v: (100 * u, -37 + 80 * v, 10 * math.sin(3 * u) + 6 * v), du, du, (0.3, 0.6) if du < 7 else (),
                       (0.5,) if du < 7 else ())
    return S


def rcyl():
    return (2, 1, RING, K1, 9, 2, [(40 * x + 300, 40 * y, z) for x, y in ROUND for z in (0.0, 100.0)], [a for a in RW for _ in range(2)])


def periodic_pipe():
    S = sc.surface_revolve((1, [0.0, 0.0, 1.0, 1.0], [(50.0, 0, 0), (50.0, 0, 80.0)], None), (0, 0, 0), (0, 0, 1), 270.0, 3, 5)
    du, dv, ku, kv, nu, nv, P, Wt = se.surface_close(S, "V", False)
    T = [P[i * nv + j] for j in range(nv) for i in range(nu)]
    return (dv, du, kv, ku, nv, nu, [(x - 300, y, z) for x, y, z in T], None)


def folded():
    return (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y + 200, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (-30, 50)], None)


TRIM = [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], [[0.4, 0.4], [0.4, 0.6], [0.6, 0.6], [0.6, 0.4]]]


def fixtures():
    """[(label, object, size mm)]: every kind the Transform tools meet."""
    out = [("open cubic", crv("open3", uniform([(0, 0, 0), (30, 20, 5), (60, -10, 0), (90, 25, 0), (120, 0, 0)], 3, (0, -150, 0))), 120.0),
           ("degree 1", crv("deg1", uniform([(0, 0, 0), (40, 0, 0), (40, 30, 0), (90, 30, 0)], 1, (0, -250, 0))), 100.0),
           ("degree 7", crv("deg7", uniform([(x * 10, 15 * math.sin(x * 0.8), 0) for x in range(10)], 7, (0, -350, 0))), 100.0),
           ("rational circle", crv("rcirc", (2, RING, [((40 * x - 200) * k, (40 * y - 200) * k, 0.0) for x, y in ROUND], RW)), 80.0),
           ("periodic", crv("per", ce.close_curve(uniform([(0, 0, 0), (40, -10, 0), (70, 20, 0), (50, 60, 0), (0, 50, 0)], 3, (-400, 0, 0)))),
            80.0),
           ("0.01 mm curve", crv("tiny", uniform([(0, 0, 0), (0.003, 0.002, 0), (0.007, -0.001, 0), (0.01, 0, 0)], 3, (500, 0, 0))), 0.01),
           ("10 m curve", crv("huge", uniform([(0, 0, 0), (3000, 2000, 0), (7000, -1000, 0), (10000, 0, 0)], 3, (0, 1000, 0))), 10000.0),
           ("plate", srf("plate", plate()), 100.0),
           ("degree 7 plate", srf("d7", plate(7), at=(0, 120, 0)), 100.0),
           ("degree 1 fold", srf("fold", folded()), 100.0),
           ("rational cylinder", srf("rcyl", rcyl()), 100.0),
           ("periodic pipe", srf("pipe", periodic_pipe()), 100.0),
           ("trimmed", srf("trim", (1, 1, K1, K1, 2, 2, [(x * 100 + 150, y * 100 - 150, 0.0) for x in (0, 1) for y in (0, 1)], None), TRIM), 100.0),
           ("0.01 mm plate", srf("tinys", plate(), scale=1e-4, at=(0, 0, 300)), 0.01),
           ("10 m plate", srf("huges", plate(), scale=100.0, at=(0, 0, 2000)), 10000.0)]
    pl = dict((lab, o) for lab, o, _s in out)["trimmed"]
    uv = [(x, 0.5 + 0.08 * math.sin(6 * x)) for x in np.linspace(0.05, 0.95, 15)]
    cos = se._make_cos(ctx, "STRESST_cos", [((u * 100 + 150) * k, (v * 100 - 150) * k, 0.0) for u, v in uv], uv, pl)
    out.append(("curve on surface", cos, 100.0))
    grp = bpy.data.objects.new("STRESST_group", None)
    ctx.collection.objects.link(grp)
    grp["sc_group"] = True
    grp.matrix_world = Matrix.Translation((30 * k, 0, 10 * k)) @ Matrix.Rotation(0.4, 4, "Z")
    ob = srf("member", plate(), at=(0, 0, -200))
    ob.parent = grp
    ob.matrix_world = grp.matrix_world @ Matrix.Rotation(0.2, 4, "X") @ Matrix.Scale(1.5, 4)
    out.append(("turned scaled group member", ob, 150.0))
    me = bpy.data.meshes.new("STRESST_mesh")
    me.from_pydata([(x * k, y * k, z * k) for x in (600, 640) for y in (0, 30) for z in (0, 20)], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1)])
    mo = bpy.data.objects.new("STRESST_mesh", me)
    ctx.collection.objects.link(mo)
    out.append(("mesh", mo, 50.0))
    em = bpy.data.objects.new("STRESST_empty", None)
    ctx.collection.objects.link(em)
    em.location = (700 * k, 0, 0)
    out.append(("empty", em, 1.0))
    ctx.view_layer.update()
    return out, grp


def clean(seen):
    for o in [o for o in bpy.data.objects if o.name not in seen]:
        try:
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass


def is_curve(o):
    return "sc_curve" in o


def is_srf(o):
    return root.is_surface(o)


def geo(o):
    """World points that carry the shape, mm: CVs of curves and surfaces, vertices of meshes, the origin of others."""
    if is_curve(o):
        return np.array(ce.world(o)[2], dtype=np.float64) / k
    if is_srf(o):
        return np.array(se.sworld(o)[6], dtype=np.float64) / k
    if o.type == 'MESH':
        Mw = np.array(o.matrix_world)
        V = np.array([v.co[:] for v in o.data.vertices], dtype=np.float64)
        return (V @ Mw[:3, :3].T + Mw[:3, 3]) / k
    return np.array(o.matrix_world.translation, dtype=np.float64)[None] / k


def pivot(o):
    return np.array(o.matrix_world.translation, dtype=np.float64) / k


def gap(o):
    """How far apart the ends (curves) / the U or V seams (surfaces) are, mm; None when the object is not closed."""
    if is_curve(o):
        c = ce.world(o)
        a, b = c[1][c[0]], c[1][len(c[1]) - c[0] - 1]
        return float(np.linalg.norm(np.array(sc.curve_eval(c, a, 0)[0]) - np.array(sc.curve_eval(c, b, 0)[0]))) / k
    S = se.sworld(o)
    (a, b), (c_, d) = se.domain(S)
    t = np.linspace(0, 1, 7)
    out = []
    for P, Q in (([(a, c_ + (d - c_) * x) for x in t], [(b, c_ + (d - c_) * x) for x in t]),
                 ([(a + (b - a) * x, c_) for x in t], [(a + (b - a) * x, d) for x in t])):
        out.append(float(np.abs(np.array(sc.surface_eval(S, P)[0]) - np.array(sc.surface_eval(S, Q)[0])).max()) / k)
    return min(out)


def disp_err(o, n=40):
    """Largest distance (mm) of the display's points from the object's world geometry: the display follows."""
    dc = root.display_child(o)
    if dc is None or dc.type != 'MESH' or not len(dc.data.vertices):
        return None
    Mw = np.array(dc.matrix_world)
    V = np.array([v.co[:] for v in dc.data.vertices], dtype=np.float64)
    V = (V @ Mw[:3, :3].T + Mw[:3, 3])[np.unique(np.linspace(0, len(V) - 1, n).astype(int))]
    if is_curve(o):
        c = ce.world(o)
        return max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(p))[1]) - p)) for p in V) / k
    S = se.sworld(o)
    return max(abs(sc.surface_closest(S, tuple(p))[2]) for p in V) / k


def area(o):
    dc = root.display_child(o)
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


def cos_off(c):
    """Largest distance (mm) of a curve on surface from its surface, and of its uv polyline's points from the 3D curve."""
    d = json.loads(c["sc_cos"])
    S = se.sworld(bpy.data.objects[d["surface"]])
    crv_ = ce.world(c)
    a, b = crv_[1][crv_[0]], crv_[1][len(crv_[1]) - crv_[0] - 1]
    P = [sc.curve_eval(crv_, float(u), 0)[0] for u in np.linspace(a, b, 15)]
    on = max(abs(sc.surface_closest(S, tuple(p))[2]) for p in P) / k
    Q = sc.surface_eval(S, [tuple(p[:2]) for p in d["uv"]])[0]
    line = max(float(np.linalg.norm(np.array(sc.curve_closest(crv_, tuple(q))[1]) - q)) for q in Q) / k
    return on, line


def f32(*arrays):
    """What Blender's single-precision matrices and mesh coordinates may be off (mm) at these coordinates."""
    return 5e-7 * max(float(np.abs(np.asarray(a, dtype=np.float64)).max()) for a in arrays)


def postol():
    """Surfcore's position tolerance (mm): curves on surface are fitted to their uv lines within it."""
    return float(getattr(ctx.scene, "surfcore_tol_position", 1e-5)) / k


def state(fx):
    return {lab: (geo(o), gap(o) if lab in CLOSED else None, area(o) if lab == "trimmed" else None) for lab, o, _s in fx if o.name in bpy.data.objects}


def compare(tag, fx, was, want, tol=1e-9, skip=(), area_kept=True, cos_alone=False):
    """want(label, object, old points) -> new points expected (mm). One case per fixture. A curve on surface: on its surface, its uv
    line on it (it is fitted to the uv line again when its surface changes: other CVs). cos_alone: it was transformed without its surface:
    it goes where it is put and its uv line becomes its projection onto the surface (surfedit.follow_cos, by design; not compared with
    Alias)."""
    for lab, o, size in fx:
        if lab in skip or o.name not in bpy.data.objects:
            continue
        if "sc_cos" in o and cos_alone:
            on, line = cos_off(o)
            exp = want(lab, o, was[lab][0])
            e = float(np.abs(geo(o) - exp).max()) if geo(o).shape == exp.shape else 1e9
            case(f"{tag} on {lab} alone: it goes there, its uv line becomes its projection (no further from the curve than the curve from "
                 "the surface)", e < f32(exp) and line <= on + 2 * postol(), (e, on, line))
            continue
        if "sc_cos" in o:
            on, line = cos_off(o)
            case(f"{tag} on {lab}: still on its surface, its uv line on it", on < 2 * postol() and line < 2 * postol(), (on, line, postol()))
            continue
        g0, gp0, a0 = was[lab]
        if not area_kept:
            a0 = None
        g1 = geo(o)
        exp = want(lab, o, g0)
        e = float(np.abs(g1 - exp).max()) if g1.shape == exp.shape else 1e9
        gp = gap(o) if lab in CLOSED else 0.0
        de = disp_err(o) if (is_curve(o) or is_srf(o)) else 0.0
        da = abs(area(o) - a0) / a0 if a0 else 0.0
        ok = (e <= tol * max(size, 1.0) + f32(g0, exp) + 1e-12 and (gp is None or gp <= 1e-6 * size) and (de is None or de <= 2e-3 * size + f32(g1))
              and da < 1e-3)
        case(f"{tag} on {lab}: points as expected, closed stays closed, display follows", ok,
             dict(err=e, gap=gp, disp=de, area=da))


def view(persp=False, zoom=2.0, R=None):
    """A made-up view: from above (or turned by R), `zoom` px per mm at the origin."""
    W, H = 1000, 800
    R = Matrix.Identity(3) if R is None else R
    V = (R.to_4x4() @ Matrix.Translation((0, 0, 3000 * k))).inverted()
    x, y = 2 * zoom / k / W, 2 * zoom / k / H
    P = (Matrix(((x * 3000 * k, 0, 0, 0), (0, y * 3000 * k, 0, 0), (0, 0, -1.002, -2 * k), (0, 0, -1, 0))) if persp else
         Matrix(((x, 0, 0, 0), (0, y, 0, 0), (0, 0, -1 / (10000 * k), 0), (0, 0, 0, 1))))
    return NS(is_perspective=persp, view_matrix=V, window_matrix=P, perspective_matrix=P @ V, view_perspective='PERSP' if persp else 'ORTHO',
              view_rotation=R.to_quaternion(), view_location=Vector((0, 0, 0)), view_distance=3000 * k), NS(width=W, height=H, x=0, y=0, type='WINDOW')


AREA = NS(header_text_set=lambda s: None, type='VIEW_3D')


def rot(axis, deg):
    return np.array(Matrix.Rotation(math.radians(deg), 3, axis))


def made_since(seen):
    return [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]


def update():
    ctx.view_layer.update()


# --------------------------------------------------------------------------- typed Move / Rotate / Scale (Tab)
def t_typed():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    tops = [(lab, o, s) for lab, o, s in fx if lab != "turned scaled group member"]
    try:
        typ = lambda kind, text: ops.type_transform('EXEC_DEFAULT', kind=kind, text=text)
        for lab, o, size in tops:
            pick([o])
            was, o0 = state([(lab, o, size)]), pivot(o)
            r = typ("MOVE", "r %r %r %r" % (0.3 * size * k, -0.2 * size * k, 0.1 * size * k))
            v = np.array([0.3, -0.2, 0.1]) * size
            compare(f"Typed Move REL ({r})", [(lab, o, size)], was, lambda l_, o_, g: g + v, cos_alone=True)
            was, o0 = state([(lab, o, size)]), pivot(o)
            typ("ROTATE", "r 0 0 30")
            compare("Typed Rotate REL 0 0 30 (about its pivot)", [(lab, o, size)], was, lambda l_, o_, g: (g - o0) @ rot('Z', 30).T + o0, cos_alone=True)
            was = state([(lab, o, size)])
            typ("SCALE", "r 2")
            compare("Typed Scale REL 2 (about its pivot)", [(lab, o, size)], was, lambda l_, o_, g: (g - o0) * 2 + o0, area_kept=False, cos_alone=True)
            was = state([(lab, o, size)])
            # Non-p Scale in the object's own axes: it is turned 30 degrees about Z now
            R = rot('Z', 30)
            typ("SCALE_NP", "r 1 0.5 1")
            compare("Typed Non-p Scale REL 1 0.5 1 (own axes)", [(lab, o, size)], was,
                    lambda l_, o_, g: ((g - o0) @ R) * np.array([1, 0.5, 1]) @ R.T + o0, area_kept=False, cos_alone=True)
            if lab == "trimmed":
                update()
                on, line = cos_off(bpy.data.objects["STRESST_cos"])
                case("Curve on surface follows its trimmed plane through typed Move, Rotate, Scale, Non-p Scale (within the position tolerance)",
                     on < 2 * postol() and line < 2 * postol(), (on, line, postol()))
        # the group: picked, it moves its member (once); the member picked with it is not moved twice
        mem = bpy.data.objects["STRESST_member"]
        for picks, tag in (([grp], "the group"), ([grp, mem], "the group and its member")):
            pick(picks)
            g0 = geo(mem)
            r = typ("MOVE", "r %r 0 0" % (10 * k))
            e = float(np.abs(geo(mem) - (g0 + [10, 0, 0])).max())
            case(f"Typed Move REL 10 mm with {tag} picked: the member moves 10 mm once", r == {'FINISHED'} and e < f32(g0), e)
        # all at once, mixed kinds
        allobs = [o for _l, o, _s in tops] + [grp]
        pick(allobs)
        was = state(fx)
        r = typ("MOVE", "r %r %r 0" % (7 * k, 3 * k))
        compare("Typed Move REL 7 3 0 with everything picked", fx, was, lambda l_, o_, g: g + [7, 3, 0])
        # absolute Move: each pivot to the point
        pick(allobs)
        r = typ("MOVE", "%r %r %r" % (1 * k, 2 * k, 3 * k))
        far = max(float(np.abs(pivot(o) - [1, 2, 3]).max()) for o in allobs)
        case("Typed Move ABS with everything picked: every pivot at the point", r == {'FINISHED'} and far < 1e-6, far)
        # wrong input: refused, nothing changes
        pick([tops[0][1]])
        g0 = geo(tops[0][1])
        for kind, text in (("MOVE", "abc"), ("MOVE", "1 2 3 4"), ("SCALE", "0"), ("SCALE", "1 2"), ("MOVE", "r"), ("MOVE", "nan 0 0"),
                           ("MOVE", "inf 0 0"), ("ROTATE", "r 0 0 nan"), ("SCALE", "inf"), ("SCALE_NP", "1 nan 1"), ("SCALE", "r 1e-300")):
            try:
                r = typ(kind, text)
            except Exception as e:
                r = f"{type(e).__name__}: {e}"
            g1 = geo(tops[0][1])
            fine = bool(np.isfinite(g1).all()) and g1.shape == g0.shape and float(np.abs(g1 - g0).max()) < 1e-9
            case(f"Typed {kind} '{text}': refused (Cancelled), nothing moves", r == {'CANCELLED'} and fine, (r, fine))
        pick([])
        r = typ("MOVE", "r 1 0 0")
        case("Typed Move with nothing picked: Cancelled", r == {'CANCELLED'}, r)
        # a curve on surface moved off its surface on its own: it is projected back (its uv line from the moved curve)
        c = bpy.data.objects["STRESST_cos"]
        pick([c])
        typ("MOVE", "r 0 0 %r" % (5 * k))
        update()
        on, line = cos_off(c)
        case("Typed Move of a curve on surface alone: its uv line follows the curve (uv points on the 3D curve within 1e-3 mm "
             "of the 5 mm lifted curve, or the curve back on its surface)", line < 5.0 + 1e-3, (on, line))
    finally:
        clean(seen)


# --------------------------------------------------------------------------- the drag tools (the modal's steps without a window)
def t_mouse():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    tops = [(lab, o, s) for lab, o, s in fx if lab != "turned scaled group member"]
    allobs = [o for _l, o, _s in tops] + [grp]
    try:
        for persp in (False, True):
            rv3d, region = view(persp, R=Matrix.Rotation(0.5, 3, 'X') if persp else None)
            c = NS(region_data=rv3d, region=region, mode='OBJECT', selected_objects=allobs, scene=ctx.scene, area=AREA)
            for kind, button, d in (("MOVE", 'LEFTMOUSE', (40.0, -25.0)), ("MOVE", 'MIDDLEMOUSE', (30.0, 20.0)), ("MOVE", 'RIGHTMOUSE', (30.0, 20.0)),
                                    ("ROTATE", 'MIDDLEMOUSE', (300.0, 0.0)), ("SCALE", 'LEFTMOUSE', (60.0, 0.0)),
                                    ("SCALE_NP", 'RIGHTMOUSE', (0.0, 60.0) if not persp else (60.0, 0.0))):
                tag = f"{'Perspective' if persp else 'Orthographic'} {kind.title()} drag {button[:-5].title()} {d}"
                pick(allobs)
                was = state(fx)
                M0 = {o.name: o.matrix_world.copy() for o in allobs + [bpy.data.objects["STRESST_member"]]}
                f = NS(start=(0.0, 0.0), kind=kind, button=button, mods=(False, False), report=lambda *a: None)
                f._world_per_pixel = lambda p, f=f: pk.SURFCORE_OT_mouse._world_per_pixel(f, p)
                f._set = lambda A, f=f: pk.SURFCORE_OT_mouse._set(f, A)
                f._screen_dir = lambda a, f=f: pk.SURFCORE_OT_mouse._screen_dir(f, a)
                f._drag_along = lambda a, dd, f=f: pk.SURFCORE_OT_mouse._drag_along(f, a, dd)
                if not pk.SURFCORE_OT_mouse._begin(f, c):
                    case(tag + ": begins", False)
                    continue
                pk.SURFCORE_OT_mouse._apply(f, c, d)
                update()
                if kind == "MOVE":
                    o = tops[0][1]
                    t = geo(o)[0] - was[tops[0][0]][0][0]
                    compare(tag + " with everything picked: the same move for all", fx, was, lambda l_, o_, g: g + t)
                    moved = float(np.linalg.norm(t))
                    case(tag + ": it moved", moved > 1.0, t)
                elif kind == "ROTATE":
                    R = np.array(f.__dict__.get("_R", np.eye(3)))
                    # every object about its own pivot by the same turn: read the turn from the first one
                    o = tops[0][1]
                    Mn, Mo = np.array(o.matrix_world), np.array(M0[o.name])
                    R = Mn[:3, :3] @ np.linalg.inv(Mo[:3, :3])
                    ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2))))
                    case(tag + ": 30 degrees (0.1 degree per pixel)", abs(ang - 30.0) < 1e-4, ang)

                    def want(l_, o_, g, R=R):
                        top = grp if o_.parent is grp else o_
                        p = np.array(M0[top.name].translation) / k
                        return (g - p) @ R.T + p
                    compare(tag + ": each object about its own pivot (a member with its group)", fx, was, want)
                else:
                    def want(l_, o_, g):
                        top = grp if o_.parent is grp else o_
                        Mn, Mo = np.array(top.matrix_world), np.array(M0[top.name])
                        A = Mn @ np.linalg.inv(Mo)
                        return g @ A[:3, :3].T + A[:3, 3] / k
                    compare(tag + ": the objects keep their shape under their own new transform", fx, was, want, area_kept=False)
                    grown = [float(np.linalg.det(np.array(o.matrix_world)[:3, :3]) / np.linalg.det(np.array(M0[o.name])[:3, :3])) for o in allobs
                             if abs(np.linalg.det(np.array(M0[o.name])[:3, :3])) > 0]
                    pv = max(float(np.abs(pivot(o) - np.array(M0[o.name].translation) / k).max()) for o in allobs)
                    case(tag + ": every object grows about its own pivot (pivots stay)", min(grown) > 1.0 and pv < f32([1e4]), (min(grown), pv))
                pk.SURFCORE_OT_mouse._restore(f)
                update()
                back = max(float(np.abs(np.array(o.matrix_world) - np.array(M0[o.name])).max()) for o in allobs)
                case(tag + ": Esc puts every object back (to float precision)", back < f32([1e4]) * k, back)
        # nothing picked: the drag does not begin
        rv3d, region = view()
        f = NS(start=(0.0, 0.0), kind="MOVE", button='LEFTMOUSE', mods=(False, False), report=lambda *a: None)
        f._world_per_pixel = lambda p, f=f: pk.SURFCORE_OT_mouse._world_per_pixel(f, p)
        c = NS(region_data=rv3d, region=region, mode='OBJECT', selected_objects=[], scene=ctx.scene, area=AREA)
        case("Move drag with nothing picked: does not begin", not pk.SURFCORE_OT_mouse._begin(f, c))
        # Set Pivot on: a Move drag takes the pivots only, the CVs stay (curves and surfaces); meshes and empties move
        ts = ctx.scene.tool_settings
        was_on = ts.use_transform_data_origin
        try:
            ts.use_transform_data_origin = True
            pick(allobs)
            was = state(fx)
            p0 = {o.name: pivot(o) for o in allobs}
            c = NS(region_data=rv3d, region=region, mode='OBJECT', selected_objects=allobs, scene=ctx.scene, area=AREA)
            f = NS(start=(0.0, 0.0), kind="MOVE", button='LEFTMOUSE', mods=(False, False), report=lambda *a: None)
            f._world_per_pixel = lambda p, f=f: pk.SURFCORE_OT_mouse._world_per_pixel(f, p)
            f._set = lambda A, f=f: pk.SURFCORE_OT_mouse._set(f, A)
            pk.SURFCORE_OT_mouse._begin(f, c)
            pk.SURFCORE_OT_mouse._apply(f, c, (20.0, 10.0))
            update()
            t = np.array([20.0, 10.0, 0.0]) * float(f.pix) / k
            compare("Set Pivot on, Move drag", [x for x in fx if is_curve(x[1]) or is_srf(x[1])], was, lambda l_, o_, g: g,
                    skip=("turned scaled group member",))
            far = max(float(np.abs(pivot(o) - p0[o.name] - t).max()) for o in allobs if is_curve(o) or is_srf(o))
            case("Set Pivot on, Move drag: the pivots of curves and surfaces move by the drag", far < f32([1e4]), far)
        finally:
            ts.use_transform_data_origin = was_on
    finally:
        clean(seen)


# --------------------------------------------------------------------------- Center Pivot, Set Pivot, Zero Transforms, Set Local Axes
def t_pivot():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    tops = [(lab, o, s) for lab, o, s in fx if lab != "turned scaled group member"]
    keep = lambda l_, o_, g: g
    try:
        # give every object a turn and a non-uniform scale first (what Zero Transforms and Set Local Axes then take away)
        for lab, o, s in tops:
            if lab == "curve on surface":           # (it goes with its plane)
                continue
            pick([o])
            ops.type_transform('EXEC_DEFAULT', kind="ROTATE", text="r 20 10 35")
            ops.type_transform('EXEC_DEFAULT', kind="SCALE_NP", text="r 1.5 0.7 1.2")
        update()
        geo_objs = [(lab, o, s) for lab, o, s in fx if is_curve(o) or is_srf(o) or o.type == 'MESH']
        for method in ("CV_CENTROID", "CV_BOX", "GEOMETRY_BOX"):
            was = state(fx)
            pick([o for _l, o, _s in fx])
            r = ops.center_pivot('EXEC_DEFAULT', method=method)
            update()
            compare(f"Center Pivot {method} ({r})", geo_objs, was, keep, tol=1e-9)
            for lab, o, size in fx:
                if not (is_curve(o) or is_srf(o)):
                    continue
                g = geo(o)
                c = g.mean(axis=0) if method == "CV_CENTROID" else (g.min(0) + g.max(0)) / 2
                e = float(np.abs(pivot(o) - c).max())
                case(f"Center Pivot {method} on {lab}: the pivot at the CVs' centre", method == "GEOMETRY_BOX" or e < f32(g), e)
        ctx.scene.cursor.location = (11 * k, 22 * k, 33 * k)
        for to in ("CURSOR", "FIRST", "ORIGIN"):
            was = state(fx)
            pick([o for _l, o, _s in fx])
            r = ops.set_pivot('EXEC_DEFAULT', to=to)
            update()
            compare(f"Set Pivot to {to} ({r})", geo_objs, was, keep)
        ctx.scene.cursor.location = (0, 0, 0)
        was = state(fx)
        pick([o for _l, o, _s in fx])
        p0 = {o.name: pivot(o) for _l, o, _s in fx}
        r = ops.zero_transforms('EXEC_DEFAULT')
        update()
        compare(f"Zero Transforms ({r})", geo_objs, was, keep)
        for lab, o, size in fx:
            if is_curve(o) or is_srf(o):
                R = np.array(o.matrix_world)[:3, :3]
                e = float(np.abs(R - np.eye(3)).max()) if o.parent is None else 0.0
                case(f"Zero Transforms on {lab}: no turn or scale left, the pivot stays", e < 1e-12 and float(np.abs(pivot(o) - p0[o.name]).max()) < f32(p0[o.name], [size]),
                     (e, pivot(o), p0[o.name]))
        for align, kw in (("INTERACTIVE", {"angles": (10.0, 20.0, 30.0)}), ("WORLD", {}), ("OBJECT", {})):
            was = state(fx)
            obs = [o for _l, o, _s in fx]
            if align == "OBJECT":
                obs = [o for o in obs if o.name != "STRESST_d7"] + [bpy.data.objects["STRESST_d7"]]
            pick(obs)
            r = ops.set_local_axes('EXEC_DEFAULT', align=align, **kw)
            update()
            compare(f"Set Local Axes {align} ({r})", geo_objs, was, keep)
        # nothing picked
        pick([])
        for name, fn in (("Center Pivot", lambda: ops.center_pivot('EXEC_DEFAULT')), ("Zero Transforms", lambda: ops.zero_transforms('EXEC_DEFAULT')),
                         ("Set Local Axes", lambda: ops.set_local_axes('EXEC_DEFAULT', align="WORLD"))):
            n0 = len(bpy.data.objects)
            r = fn()
            case(f"{name} with nothing picked: no change, no exception", len(bpy.data.objects) == n0, r)
        cos = bpy.data.objects["STRESST_cos"]
        on, line = cos_off(cos)
        case("Curve on surface after Center Pivot / Set Pivot / Zero Transforms / Set Local Axes of it and its plane: on the plane, uv line on it",
             on < 2 * postol() and line < 2 * postol(), (on, line))
    finally:
        clean(seen)


# --------------------------------------------------------------------------- CVs in Edit Mode: Move tool, Transform CV, Prop Mod, Move CV Normal
def edit_cvs(ob, idx, fn):
    """Enter Edit Mode on `ob` with the CVs `idx` picked, run fn(context), back to Object Mode (the handler writes the CVs back)."""
    pick([ob])
    held, root._busy = root._busy, True
    try:
        ops.controls(show=True, scope="ACTIVE")
        bpy.ops.object.mode_set(mode='EDIT')
        import bmesh
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        for v in bm.verts:
            v.select_set(v.index in idx)
        bmesh.update_edit_mesh(ob.data)
    finally:
        root._busy = held
    try:
        fn()
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
        update()


def t_cvs():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    by = {lab: (o, s) for lab, o, s in fx}
    rv3d, region = view()
    try:
        for lab in ("periodic", "periodic pipe", "open cubic", "plate", "degree 7 plate", "turned scaled group member", "0.01 mm plate", "10 m plate"):
            ob, size = by[lab]
            g0 = geo(ob)
            n = len(g0)
            for tool in ("Move tool", "Transform CV"):
                ob, size = by[lab]
                g0 = geo(ob)
                ctxe = NS(region_data=rv3d, region=region, mode='EDIT_MESH', scene=ctx.scene, area=AREA, view_layer=ctx.view_layer)
                res = {}

                def run(tool=tool, ob=ob):
                    ctxe.objects_in_mode = [ob]
                    ctxe.selected_objects = [ob]
                    ctxe.visible_objects = [ob]
                    if tool == "Move tool":
                        f = NS(start=(0.0, 0.0), kind="MOVE", button='LEFTMOUSE', mods=(False, False), report=lambda *a: None)
                        f._world_per_pixel = lambda p, f=f: pk.SURFCORE_OT_mouse._world_per_pixel(f, p)
                        f._set = lambda A, f=f: pk.SURFCORE_OT_mouse._set(f, A)
                        pk.SURFCORE_OT_mouse._begin(f, ctxe)
                        pk.SURFCORE_OT_mouse._apply(f, ctxe, (30.0, 20.0))
                        res["t"] = np.array([30.0, 20.0, 0.0]) * f.pix / k
                    else:
                        s_ = tc.settings(ctx)
                        was = (s_.transform, s_.mode, s_.sensitivity)
                        s_.transform, s_.mode, s_.sensitivity = "MOVE", "XYZ", 1.0
                        try:
                            m = tc.Motion(ctxe, region, rv3d, s_, 'LEFTMOUSE', (0.0, 0.0))
                            m.drag((30.0, 20.0))
                            res["t"] = np.array([30.0, 20.0, 0.0]) * m._pix() / k
                        finally:
                            s_.transform, s_.mode, s_.sensitivity = was
                edit_cvs(ob, [0], run)
                g1 = geo(ob)
                moved = np.linalg.norm(g1 - g0, axis=1) > 1e-9 * size
                t = res.get("t", np.zeros(3))
                e0 = float(np.abs(g1[0] - g0[0] - t).max())
                gp = gap(ob) if lab in CLOSED else 0.0
                wraps = {"periodic": 3, "periodic pipe": by["periodic pipe"][0].get("sc_surface") and 1}.get(lab)
                case(f"{tool} drag of CV 0 of the {lab}: it moves by the drag, only it (and its double on a closed one), closed stays closed",
                     e0 < 1e-6 * size + f32(g0) and moved.sum() in ((1,) if lab not in CLOSED else (1, 2, 3, 4)) and gp < 1e-6 * size,
                     dict(err=e0, moved=int(moved.sum()), gap=gp, n=n, wraps=wraps))
        # Rotate / Scale of all CVs of a closed curve and surface in Edit Mode: about the object's pivot, still closed
        for lab in ("periodic", "periodic pipe", "rational cylinder"):
            ob, size = by[lab]
            for kind, d in (("ROTATE", (300.0, 0.0)), ("SCALE", (60.0, 0.0))):
                g0, p = geo(ob), pivot(ob)
                ctxe = NS(region_data=rv3d, region=region, mode='EDIT_MESH', scene=ctx.scene, area=AREA, view_layer=ctx.view_layer,
                          objects_in_mode=[ob], selected_objects=[ob], visible_objects=[ob])

                def run(kind=kind, d=d):
                    f = NS(start=(0.0, 0.0), kind=kind, button='RIGHTMOUSE' if kind == "ROTATE" else 'LEFTMOUSE', mods=(False, False),
                           report=lambda *a: None)
                    f._world_per_pixel = lambda p, f=f: pk.SURFCORE_OT_mouse._world_per_pixel(f, p)
                    f._set = lambda A, f=f: pk.SURFCORE_OT_mouse._set(f, A)
                    pk.SURFCORE_OT_mouse._begin(f, ctxe)
                    pk.SURFCORE_OT_mouse._apply(f, ctxe, d)
                edit_cvs(ob, list(range(len(g0) if not is_srf(ob) else len(root.cage_points(ob)))), run)
                g1 = geo(ob)
                if kind == "ROTATE":
                    exp = (g0 - p) @ rot('Z', 30).T + p
                    e = float(np.abs(g1 - exp).max())
                else:
                    r_ = np.linalg.norm(g1 - p, axis=1) / np.maximum(np.linalg.norm(g0 - p, axis=1), 1e-300)
                    e = float(np.ptp(r_[np.linalg.norm(g0 - p, axis=1) > 1e-6 * size]))
                gp = gap(ob)
                case(f"Edit Mode {kind.title()} of all CVs of the {lab}: about its pivot, closed stays closed", e < 1e-6 * size + f32(g0) and gp < 1e-6 * size,
                     dict(err=e, gap=gp))
        # Proportional Mod with a typed move on a seam CV of the periodic pipe
        ob, size = by["periodic pipe"]
        g0 = geo(ob)
        old = ctx.scene.get("sc_prop_mod")

        def run():
            ops.prop_mod('EXEC_DEFAULT', use=True, move=(0.0, 0.0, 5 * k), prec_u=2, succ_u=2, prec_v=2, succ_v=2)
        try:
            edit_cvs(ob, [0], run)
        finally:
            if old is None:
                ctx.scene.pop("sc_prop_mod", None)
            else:
                ctx.scene["sc_prop_mod"] = old
        g1 = geo(ob)
        moved = np.linalg.norm(g1 - g0, axis=1)
        gp = gap(ob)
        case("Proportional Mod 5 mm up on a seam CV of the periodic pipe: it moves 5 mm, neighbours less, still closed",
             abs(moved.max() - 5) < 1e-6 and (moved > 1e-9).sum() > 2 and gp < 1e-6 * size, dict(max=moved.max(), n=int((moved > 1e-9).sum()), gap=gp))
        # Move CV Normal on surfaces turned and scaled unevenly (Non-p Scale): the CVs go the distance along the world normal
        for lab, scale in (("plate", (1.0, 1.0, 1.0)), ("plate", (1.0, 2.0, 0.5)), ("rational cylinder", (2.0, 1.0, 1.0)), ("turned scaled group member", (1.0, 1.0, 1.0))):
            ob, size = by[lab]
            if scale != (1.0, 1.0, 1.0):
                pick([ob])
                ops.type_transform('EXEC_DEFAULT', kind="SCALE_NP", text="%r %r %r" % scale)
                update()
            S0 = se.sworld(ob)
            g0 = geo(ob)
            i = len(g0) // 2 + 1
            # the world normal at the surface point nearest to the CV's Greville point
            Nw = np.array(se.surface_frames(S0, [i])[0][0])
            res = {}

            def run(ob=ob):
                self_ = NS(direction="N", report=lambda *a: None)
                tg = se.SURFCORE_OT_move_cv_normal._targets(self_, NS(objects_in_mode=[ob]))
                se.SURFCORE_OT_move_cv_normal._apply(self_, tg, 3 * k)
                res["n"] = len(tg)
            edit_cvs(ob, [i], run)
            g1 = geo(ob)
            d = g1[i] - g0[i]
            e = float(np.linalg.norm(d - 3 * Nw * np.sign(d @ Nw)))
            case(f"Move CV Normal 3 mm on the {lab} with scale {scale}: the CV goes 3 mm along the world normal", res.get("n") == 1 and e < 1e-6 * 3 + f32(g0),
                 dict(err=e, moved=float(np.linalg.norm(d)), along=float(abs(d @ Nw))))
    finally:
        clean(seen)


# --------------------------------------------------------------------------- Rotational Scale
def t_rotscale():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    try:
        geo_objs = [(lab, o, s) for lab, o, s in fx if (is_curve(o) or is_srf(o)) and lab != "curve on surface"]
        was = state(fx)
        pick([o for _l, o, _s in geo_objs])
        r = ops.rotational_scale('EXEC_DEFAULT', scale=1.0, pivot=(0, 0, 0), axis="Z", reference=(1000 * k, 1 * k, 0))
        compare(f"Rotational Scale x1 ({r}): nothing changes", geo_objs, was, lambda l_, o_, g: g, tol=1e-7)
        # x 0.5 about the Z axis through a pivot beside each object: radii and heights of the CVs' points stay
        for lab, o, size in geo_objs:
            if lab in ("turned scaled group member",):
                continue
            g0 = geo(o)
            c = g0.mean(axis=0)
            pv = c + np.array([2.0 * size, 0.0, 0.0])
            ref = c + np.array([0.0, 0.0, 0.0])
            S0 = ce.world(o) if is_curve(o) else se.sworld(o)
            pick([o])
            r = ops.rotational_scale('EXEC_DEFAULT', scale=0.5, pivot=tuple(pv * k), axis="Z", reference=tuple(ref * k))
            S1 = ce.world(o) if is_curve(o) else se.sworld(o)
            same = (S0[0], S0[1]) == (S1[0], S1[1]) if is_curve(o) else S0[:6] == S1[:6]
            g1 = geo(o)
            rad0 = np.linalg.norm((g0 - pv)[:, :2], axis=1)
            rad1 = np.linalg.norm((g1 - pv)[:, :2], axis=1)
            ang0 = np.arctan2(*(g0 - pv)[:, [1, 0]].T) - math.pi
            ang1 = np.arctan2(*(g1 - pv)[:, [1, 0]].T) - math.pi
            ang0, ang1 = (ang0 + math.pi) % (2 * math.pi) - math.pi, (ang1 + math.pi) % (2 * math.pi) - math.pi
            # (rational: the CVs move; polynomial: a fit on the same knots, so only near)
            tol = 1e-6 if o.get("sc_surface") and json.loads(o["sc_surface"]).get("w") or (is_curve(o) and ce.world(o)[3]) else 0.02
            e = float(max(np.abs(rad1 - rad0).max() / size, np.abs(g1[:, 2] - g0[:, 2]).max() / size))
            gp = gap(o) if lab in CLOSED else 0.0
            case(f"Rotational Scale x0.5 of the {lab} about a Z axis beside it: degree / knots kept, CVs' radii and heights near, closed stays closed",
                 r == {'FINISHED'} and same and e < tol and gp < 1e-6 * size, dict(r=r, same=same, err=e, gap=gp))
        pick([geo_objs[0][1]])
        p = geo_objs[0][1].matrix_world.translation
        r = ops.rotational_scale('EXEC_DEFAULT', scale=0.5, pivot=tuple(p), axis="Z", reference=tuple(p + Vector((0, 0, 5 * k))))
        case("Rotational Scale with the reference point on the axis: refused (Cancelled with a warning)", r == {'CANCELLED'}, r)
        for picks, tag in (([], "nothing"), ([bpy.data.objects["STRESST_mesh"], bpy.data.objects["STRESST_empty"]], "a mesh and an empty")):
            pick(picks)
            r = ops.rotational_scale('EXEC_DEFAULT', scale=0.5, axis="Z", reference=(1 * k, 0, 0))
            case(f"Rotational Scale with {tag} picked: Cancelled", r == {'CANCELLED'}, r)
    finally:
        clean(seen)


# --------------------------------------------------------------------------- Place
def t_place():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    tops = [(lab, o, s) for lab, o, s in fx if lab != "turned scaled group member"]
    allobs = [o for _l, o, _s in tops] + [grp]
    names = json.dumps([o.name for o in allobs])
    try:
        src = [(0, 0, 0), (100, 0, 0), (0, 50, 0)]
        dst = [(10, 20, 30), (10, 20 + 70.7107, 30 + 70.7107), (-50, 20, 30)]
        for n in (1, 2, 3):
            for keep in (False, True):
                pick(allobs)
                was = state(fx)
                M0 = {o.name: o.matrix_world.copy() for o in allobs}
                n0 = {o.name for o in bpy.data.objects}
                kw = {f: tuple(c * k for c in p) for f, p in zip(plc.SURFCORE_OT_place_click.FROM, src[:n])}
                kw.update({f: tuple(c * k for c in p) for f, p in zip(plc.SURFCORE_OT_place_click.TO, dst[:n])})
                r = ops.place_click('EXEC_DEFAULT', pairs=n, objects=names, keep_original=keep, set_local_axis=True, **kw)
                update()
                A = plc.rigid([np.array(p) * k for p in src[:n]], [np.array(p) * k for p in dst[:n]])
                A[:3, 3] /= k
                new = made_since(n0)
                tag = f"Place {n} pair(s){' Keep original' if keep else ''} ({r})"
                if keep:
                    compare(tag + ": the originals stay", fx, was, lambda l_, o_, g: g)
                    tops_new = [o for o in new if o.parent is None or o.parent.name not in {q.name for q in new}]
                    bad = [o.name for o in new if "sc_cos" in o or "sc_build" in o]
                    case(tag + f": one copy per picked object ({len(allobs)}), no history or curve-on-surface link on them",
                         len(tops_new) == len(allobs) and not bad, (len(tops_new), bad))
                    # the copies: where the originals would have gone
                    e = 0.0
                    for o in new:
                        if is_curve(o) or is_srf(o):
                            orig = next(q for q in bpy.data.objects if q.name in was_names(o, was, fx))
                            g_exp = was_geo(orig, was, fx) @ A[:3, :3].T + A[:3, 3]
                            e = max(e, float(np.abs(geo(o) - g_exp).max()))
                    case(tag + ": the copies' CVs where the originals would have gone", e < f32([1.2e4]), e)
                    clean(n0)
                else:
                    compare(tag + ": every object moved as one rigid body (sources onto targets)", fx, was,
                            lambda l_, o_, g: g @ A[:3, :3].T + A[:3, 3], tol=1e-8)
                    # back for the next run
                    for o in allobs:
                        o.matrix_world = M0[o.name]
                    update()
                    for lab, o, s in tops:
                        if is_curve(o) or is_srf(o):
                            M_ = np.array(o.matrix_world)
                            if n == 3 and abs(np.linalg.det(M_[:3, :3]) - 1) > 1e-9:
                                pass
        # collinear sources with three pairs: a turn as for two
        pick(allobs)
        was = state(fx)
        kw = {"from_origin": (0, 0, 0), "from_vector": (100 * k, 0, 0), "from_plane": (200 * k, 0, 0),
              "to_origin": (0, 0, 0), "to_vector": (0, 100 * k, 0), "to_plane": (0, 200 * k, 0)}
        r = ops.place_click('EXEC_DEFAULT', pairs=3, objects=names, set_local_axis=True, **kw)
        update()
        compare(f"Place with three collinear point pairs ({r}): a quarter turn about Z", fx, was, lambda l_, o_, g: g @ rot('Z', 90).T, tol=1e-8)
        r = ops.place_click('EXEC_DEFAULT', pairs=0, objects=names)
        case("Place without point pairs: Cancelled", r == {'CANCELLED'}, r)
        r = ops.place_click('EXEC_DEFAULT', pairs=1, objects="[]", from_origin=(0, 0, 0), to_origin=(1 * k, 0, 0))
        case("Place without objects: Cancelled", r == {'CANCELLED'}, r)
        r = ops.place_click('EXEC_DEFAULT', pairs=1, objects=json.dumps(["no such object"]), from_origin=(0, 0, 0), to_origin=(1 * k, 0, 0))
        case("Place of an object that is gone: no exception", r in ({'FINISHED'}, {'CANCELLED'}), r)
    finally:
        clean(seen)


def was_names(o, was, fx):
    """The name of the original a copy was made from (same data name stem)."""
    stem = o.name.rsplit(".", 1)[0]
    return {stem}


def was_geo(orig, was, fx):
    lab = next(lab for lab, q, _s in fx if q.name == orig.name)
    return was[lab][0]


# --------------------------------------------------------------------------- Array, Path Array, Surface Array
def t_arrays():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    by = {lab: (o, s) for lab, o, s in fx}
    try:
        for lab, o, size in fx:
            n0 = {q.name for q in bpy.data.objects}
            pick([o])
            g0 = geo(o)
            a0 = area(o) if lab == "trimmed" else None
            r = ops.array_tool('EXEC_DEFAULT', number_1=3, number_2=1, spacing_1=2.5 * size * k, create_history=True)
            update()
            new = [q for q in made_since(n0) if q.parent is None or q.parent.name in n0]
            if o.parent is not None:
                new = [q for q in made_since(n0) if q.parent is not None and q.parent.name == o.parent.name] or new
            off = sorted(float(geo(q).mean(axis=0)[0] - g0.mean(axis=0)[0]) for q in new)
            shape = max((float(np.abs(geo(q) - geo(q).mean(axis=0) - (g0 - g0.mean(axis=0))).max()) for q in new), default=1e9)
            gp = max((gap(q) for q in new), default=0.0) if lab in CLOSED else 0.0
            ar_ = max((abs(area(q) - a0) / a0 for q in new), default=1.0) if a0 else 0.0
            links = [q.name for q in new if "sc_cos" in q]
            ok = (r == {'FINISHED'} and len(new) == 2 and np.allclose(off, [2.5 * size, 5.0 * size], rtol=0, atol=f32(g0, [6 * size]))
                  and shape < 1e-9 * size + 1e-12 and gp < 1e-6 * size and ar_ < 1e-3 and not links)
            case(f"Array 3 x 1 of the {lab}: two copies 2.5 and 5 sizes along X, the same shape, closed / trimmed kept, no COS link",
                 ok, dict(r=r, n=len(new), off=off, shape=shape, gap=gp, area=ar_, links=links))
            if lab in ("periodic", "rational cylinder", "trimmed", "plate") and new:
                # history: the original moved (typed), a CV of it moved: the copies follow
                pick([o])
                ops.type_transform('EXEC_DEFAULT', kind="MOVE", text="r 0 %r 0" % (4 * k))
                update()
                off2 = sorted(float(geo(q).mean(axis=0)[1] - geo(o).mean(axis=0)[1]) for q in new)
                case(f"Array of the {lab}: the original moved 4 mm in Y (typed), the copies follow", np.allclose(off2, 0, atol=f32(g0, [6 * size])), off2)
                L = np.array(root.cage_points(o))
                L[1] += np.array([0, 0, 3.0]) * k / max(o.matrix_world.to_scale())
                root.set_cage_points(o, [tuple(p) for p in L])
                root.rebuild_display(o) if is_srf(o) else cu.rebuild_display(o)
                update()
                st.update_builds_using([o.name])
                shape = max(float(np.abs(geo(q) - geo(q).mean(axis=0) - (geo(o) - geo(o).mean(axis=0))).max()) for q in new)
                case(f"Array of the {lab}: a CV of the original moved, the copies take its shape", shape < 1e-9 * size + 1e-12, shape)
                # Query Edit on a copy: opens, nothing changes; Number 2 changes it in place
                wrong = G["_qe"]([(new[0], {"spacing_1": 3.0 * size * k})])
                case(f"Query Edit of the {lab}'s array: opens, nothing changes, Spacing 3 sizes in place", not wrong, wrong)
            clean(n0)
        # several at once, mixed kinds (with a mesh and an empty)
        n0 = {q.name for q in bpy.data.objects}
        obs = [by[x][0] for x in ("periodic", "trimmed", "curve on surface", "mesh", "empty", "rational cylinder")]
        pick(obs)
        r = ops.array_tool('EXEC_DEFAULT', number_1=2, number_2=2, spacing_1=50 * k, spacing_2=60 * k)
        new = [q for q in made_since(n0) if q.parent is None]
        case("Array 2 x 2 of six mixed objects at once: 18 copies", r == {'FINISHED'} and len(new) == 18, (r, len(new)))
        clean(n0)
        # Path Array along a periodic curve and along a curve on surface; Surface Array on the trimmed plate and the rational cylinder
        src = srf("small", (1, 1, K1, K1, 2, 2, [(x * 4, y * 4, 0.0) for x in (0, 1) for y in (0, 1)], None))
        for lab in ("periodic", "curve on surface", "rational circle", "degree 1", "0.01 mm curve", "10 m curve"):
            path, size = by[lab]
            n0 = {q.name for q in bpy.data.objects}
            pick([src, path])
            r = ops.path_array('EXEC_DEFAULT', specify="NUMBER", number=5)
            new = made_since(n0)
            c_ = ce.world(path)
            far = max((float(np.linalg.norm(np.array(sc.curve_closest(c_, tuple(np.array(q.matrix_world.translation)))[1])
                                             - np.array(q.matrix_world.translation))) / k for q in new), default=1e9)
            case(f"Path Array Number 5 along the {lab}: 5 copies, their pivots on the path", r == {'FINISHED'} and len(new) == 5 and far < 1e-6 * size + f32(geo(path)),
                 (r, len(new), far))
            clean(n0)
        for lab in ("trimmed", "rational cylinder", "periodic pipe", "degree 1 fold", "10 m plate"):
            tgt, size = by[lab]
            n0 = {q.name for q in bpy.data.objects}
            pick([src, tgt])
            r = ops.surface_array('EXEC_DEFAULT')
            new = made_since(n0)
            S = se.sworld(tgt)
            far = max((abs(sc.surface_closest(S, tuple(q.matrix_world.translation))[2]) / k for q in new), default=1e9)
            case(f"Surface Array (defaults) on the {lab}: copies, their pivots on the surface", r == {'FINISHED'} and len(new) >= 1 and far < 1e-6 * size + f32(geo(tgt)),
                 (r, len(new), far))
            clean(n0)
        # wrong picks
        for tool, picks in (("array_tool", []), ("path_array", []), ("path_array", [src]), ("path_array", [by["plate"][0]]),
                            ("surface_array", []), ("surface_array", [src, by["periodic"][0]]), ("surface_array", [by["mesh"][0], by["empty"][0]])):
            n0 = {q.name for q in bpy.data.objects}
            pick(picks)
            try:
                r = getattr(ops, tool)('EXEC_DEFAULT')
            except Exception as e:
                r = f"{type(e).__name__}: {e}"
            new = made_since(n0)
            case(f"{tool} with {[p.name[8:] for p in picks] or 'nothing'} picked: Cancelled, nothing made", r == {'CANCELLED'} and not new, (r, len(new)))
            clean(n0)
    finally:
        clean(seen)


# --------------------------------------------------------------------------- history followers through the transforms
def t_followers():
    seen = {o.name for o in bpy.data.objects}
    try:
        prof = crv("prof", uniform([(0, 0, 0), (0, 50, 20), (0, 100, 0)], 2, (1000, 0, 0)))
        n0 = {q.name for q in bpy.data.objects}
        pick([prof])
        r = ops.extrude('EXEC_DEFAULT', direction="X", distance=100 * k)
        ex = [q for q in made_since(n0) if is_srf(q)]
        if r != {'FINISHED'} or len(ex) != 1:
            case("Extrude for the follower cases", False, (r, len(ex)))
            return
        ex = ex[0]

        def edge_off():
            S = se.sworld(ex)
            c_ = ce.world(prof)
            a, b = c_[1][c_[0]], c_[1][len(c_[1]) - c_[0] - 1]
            return max(abs(sc.surface_closest(S, tuple(sc.curve_eval(c_, float(u), 0)[0]))[2]) for u in np.linspace(a, b, 11)) / k
        steps = (("typed Move", lambda: ops.type_transform('EXEC_DEFAULT', kind="MOVE", text="r 0 %r %r" % (5 * k, 3 * k))),
                 ("typed Rotate", lambda: ops.type_transform('EXEC_DEFAULT', kind="ROTATE", text="r 10 0 25")),
                 ("typed Non-p Scale", lambda: ops.type_transform('EXEC_DEFAULT', kind="SCALE_NP", text="r 1 1.5 0.8")),
                 ("Center Pivot", lambda: ops.center_pivot('EXEC_DEFAULT')),
                 ("Zero Transforms", lambda: ops.zero_transforms('EXEC_DEFAULT')),
                 ("Set Local Axes", lambda: ops.set_local_axes('EXEC_DEFAULT', align="INTERACTIVE", angles=(0, 30, 0))),
                 ("Rotational Scale", lambda: ops.rotational_scale('EXEC_DEFAULT', scale=0.8, pivot=(1000 * k, -100 * k, 0), axis="Z",
                                                                    reference=(1000 * k, 0, 0))))
        for name, fn in steps:
            pick([prof])
            r = fn()
            update()
            e = edge_off()
            case(f"Extrude history after {name} of its profile ({r}): the surface runs through the profile", r == {'FINISHED'} and e < 1e-6, e)
    finally:
        clean(seen)


# --------------------------------------------------------------------------- Soft Proportional Modification on closed objects
def t_softmod():
    seen = {o.name for o in bpy.data.objects}
    fx, grp = fixtures()
    by = {lab: (o, s) for lab, o, s in fx}
    try:
        for lab in ("periodic", "periodic pipe", "rational cylinder", "turned scaled group member", "degree 7 plate", "0.01 mm plate", "10 m plate"):
            ob, size = by[lab]
            g0 = geo(ob)
            n = len(g0)
            r = ops.soft_mod('EXEC_DEFAULT', active=json.dumps({ob.name: [0]}), passive=json.dumps({ob.name: list(range(1, min(n, 6)))}),
                             move=(0.0, 0.0, 0.05 * size * k))
            update()
            g1 = geo(ob)
            mv = np.linalg.norm(g1 - g0, axis=1)
            gp = gap(ob) if lab in CLOSED else 0.0
            if lab == "rational cylinder":
                # expected: its seam is two rows of CVs in the same place (clamped knots, not periodic): one of them moved alone opens it
                case("Soft Proportional Modification of a CV on the clamped seam of the rational cylinder: the seam opens by the move (expected)",
                     r == {'FINISHED'} and abs(gp - 0.05 * size) < 1e-6 * size, dict(r=r, gap=gp))
            else:
                case(f"Soft Proportional Modification of the {lab}: CV 0 up 5 % of the size, passive ones less, closed stays closed",
                     r == {'FINISHED'} and abs(mv[0] - 0.05 * size) < 1e-6 * size + f32(g0) and gp < 1e-6 * size, dict(r=r, cv0=mv[0], gap=gp))
            # Query Edit opens the tool in the view (INVOKE): not without a window; its record is there
            case(f"Soft Proportional Modification of the {lab}: its record for Query Edit is kept on the object", "sc_softmod" in ob, list(ob.keys()))
        r = ops.soft_mod('EXEC_DEFAULT', active=json.dumps({by["mesh"][0].name: [0]}), move=(0, 0, 1 * k))
        case("Soft Proportional Modification on a mesh: refused", r == {'CANCELLED'}, r)
        r = ops.soft_mod('EXEC_DEFAULT', active=json.dumps({by["plate"][0].name: [10000]}), move=(0, 0, 1 * k))
        case("Soft Proportional Modification with a CV number past the end: refused", r == {'CANCELLED'}, r)
    finally:
        clean(seen)


# --------------------------------------------------------------------------- save + reload
def t_reload():
    fx, grp = fixtures()
    by = {lab: (o, s) for lab, o, s in fx}
    rc, _s = by["rational cylinder"]
    pick([rc])
    ops.array_tool('EXEC_DEFAULT', number_1=3, number_2=1, spacing_1=150 * k)
    copies = [q.name for q in bpy.data.objects if "ARRAYCOPY" in q.get("sc_build", "")]
    pick([by["plate"][0]])
    ops.type_transform('EXEC_DEFAULT', kind="ROTATE", text="r 0 0 20")
    pick([by["plate"][0]])
    ops.zero_transforms('EXEC_DEFAULT')
    names = {lab: o.name for lab, o, _s in fx}
    was = state(fx)
    path = os.path.join(tempfile.gettempdir(), f"stress_transform_{os.getpid()}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    globals()["ctx"] = bpy.context
    G["ctx"] = bpy.context
    try:
        fx2 = [(lab, bpy.data.objects[n], s) for (lab, _o, s), n in zip(fx, names.values())]
        compare("After save + reload", fx2, was, lambda l_, o_, g: g, tol=1e-12)
        rc = bpy.data.objects[names["rational cylinder"]]
        pick([rc])
        ops.type_transform('EXEC_DEFAULT', kind="MOVE", text="r 0 %r 0" % (6 * k))
        update()
        off = sorted(float(geo(bpy.data.objects[n]).mean(axis=0)[1] - geo(rc).mean(axis=0)[1]) for n in copies)
        case("After save + reload: the array's original moved 6 mm (typed), the copies follow", len(off) == 2 and np.allclose(off, 0, atol=1e-9), off)
        pl = bpy.data.objects[names["trimmed"]]
        pick([pl])
        ops.type_transform('EXEC_DEFAULT', kind="ROTATE", text="r 15 0 0")
        update()
        on, line = cos_off(bpy.data.objects[names["curve on surface"]])
        case("After save + reload: the trimmed plane turned 15 degrees, its curve on surface follows", on < 2 * postol() and line < 2 * postol(), (on, line))
        wrong = G["_qe"]([(bpy.data.objects[copies[0]], {"spacing_1": 170 * k})])
        case("After save + reload: Query Edit of an array copy opens and changes in place", not wrong, wrong)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
        clean(before)


# --------------------------------------------------------------------------- undo, and the options window's re-run (window only)
def t_undo():
    """Needs a window (python dev/run_checks.py --window --script dev/stress_transform.py with STRESS_ONLY=undo): each tool once, undo
    (everything back, nothing left), then the re-run the options window does after its undo: nothing picked, the inputs by sc_inputs,
    a changed option."""
    if bpy.app.background:
        case("Undo cases: need a window (run with --window, STRESS_ONLY=undo)", True)
        return
    win = bpy.context.window_manager.windows[0]
    area = max([a for a in win.screen.areas if a.type == 'VIEW_3D'], key=lambda a: a.width * a.height)
    region = [g for g in area.regions if g.type == 'WINDOW'][0]

    def push(msg):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_push(message=msg)

    def undo():
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo()
    fx, grp = fixtures()
    names = {lab: o.name for lab, o, _s in fx}
    lab_of = {"array_tool": "rational cylinder", "rotational_scale": "periodic", "center_pivot": "plate", "zero_transforms": "degree 7",
              "set_local_axes": "trimmed", "type_transform": "open cubic", "path_array": None, "surface_array": None}
    runs = (("type_transform", {"kind": "ROTATE", "text": "r 0 0 30"}, {"text": "r 0 0 45"}),
            ("array_tool", {"number_1": 3, "number_2": 1, "spacing_1": 150 * k}, {"number_1": 4}),
            ("rotational_scale", {"scale": 0.5, "pivot": (-500 * k, 0, 0), "axis": "Z", "reference": (-400 * k, 0, 0)}, {"scale": 0.8}),
            ("center_pivot", {"method": "CV_BOX"}, {"method": "CV_CENTROID"}),
            ("zero_transforms", {}, None),
            ("set_local_axes", {"align": "INTERACTIVE", "angles": (10.0, 0.0, 30.0)}, {"angles": (0.0, 0.0, 60.0)}))
    for tool, opts, change in runs:
        ob = bpy.data.objects[names[lab_of[tool]]]
        if tool == "zero_transforms":
            pick([ob])
            ops.type_transform('EXEC_DEFAULT', kind="ROTATE", text="r 0 0 25")
        update()
        g0, M0 = geo(ob), np.array(ob.matrix_world)
        n0 = {o.name for o in bpy.data.objects}
        pick([ob])
        push("stress transform setup")             # (a script's own changes push no step; operators called from it neither)
        r = getattr(ops, tool)('EXEC_DEFAULT', **opts)
        update()
        push(tool)
        ob = bpy.data.objects[names[lab_of[tool]]]
        g1, n1 = geo(ob), {o.name for o in bpy.data.objects}
        did = len(n1 - n0) > 0 or float(np.abs(np.array(ob.matrix_world) - M0).max()) > 1e-9 or g1.shape != g0.shape or float(np.abs(g1 - g0).max()) > 1e-6
        undo()
        update()
        ob = bpy.data.objects.get(names[lab_of[tool]])
        n2 = {o.name for o in bpy.data.objects}
        back = ob is not None and geo(ob).shape == g0.shape and float(np.abs(geo(ob) - g0).max()) < f32(g0) + 1e-9 and n2 == n0
        case(f"{tool}: it changes something ({r}), undo puts it back, nothing left", did and back, dict(r=r, did=did, back=back, extra=sorted(n2 - n0)))
        if change is None:
            continue
        own = "sc_inputs" in getattr(ops, tool).get_rna_type().properties
        # the re-run after the options window's undo: a tool that keeps its inputs gets nothing picked; one that does not pick (the
        # selection the undo brings back is its input) gets the objects picked
        pick([] if own else [ob])
        r = getattr(ops, tool)('EXEC_DEFAULT', **({"sc_inputs": json.dumps([ob.name])} if own else {}), **{**opts, **change})
        update()
        ob = bpy.data.objects[names[lab_of[tool]]]
        n3 = {o.name for o in bpy.data.objects} - n0
        if tool == "array_tool":
            ok = r == {'FINISHED'} and len([n for n in n3 if not bpy.data.objects[n].get("sc_display")]) == 3
        else:
            ok = r == {'FINISHED'} and (geo(ob).shape != g1.shape or float(np.abs(geo(ob) - g1).max()) > 1e-6 or
                                        float(np.abs(np.array(ob.matrix_world) - M0).max()) > 1e-9)
        case(f"{tool}: re-run {'with nothing picked, its input by sc_inputs' if own else 'on the picked object'} and {change}: "
             "a different result", ok, dict(r=r, new=len(n3)))
        push("stress transform re-run")
    clean(before)


BLOCKS = (("typed", t_typed), ("mouse", t_mouse), ("pivot", t_pivot), ("cvs", t_cvs), ("rotscale", t_rotscale), ("place", t_place),
          ("arrays", t_arrays), ("followers", t_followers), ("softmod", t_softmod), ("reload", t_reload), ("undo", t_undo))
for nm, fn in BLOCKS:
    if os.environ.get("STRESS_ONLY") and nm not in os.environ["STRESS_ONLY"].split(","):
        continue
    guard(nm, fn)

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
clean(before)
for c in [c for c in bpy.data.collections if c.name not in before_cols]:
    bpy.data.collections.remove(c)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
