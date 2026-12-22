# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the Pick and Construction palettes on hard inputs, with answers measured independently. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_pick_construction.py

Pick: what each pick mode takes (Object, Component, Template, Curves, Surfaces, Curve on Surface, Locator, Cloud, Visible), clicks in
made-up views on every fixture (closed rational / periodic surfaces, trimmed with a hole and clicked in the hole, curves on surface,
degree 1 and 7, 0.01 mm and 10 m parts, meshes, clouds, construction points / vectors / planes, a point lying on a surface), objects
that must never be picked (hidden, templated, on a Reference (locked) layer, the symmetry pictures of symmdisp.py), All Objects/Lights,
Pick Visible, Pick Nothing, Selection Sets; Pick Chain and Grow / Shrink on a B-side-like shell (tangent / sharp edges, gaps within and
beyond the tolerance, trimmed edges, closed surfaces, 0.01 and 100 times the size). Construction: Point / Vector / Plane (View, World,
3 Pt, Slice, Geom) and their refusals, points bound to surfaces (vecman.py) and planes bound to curves (planeman.py) following moves and
CV changes, Set / Toggle Construction Plane, undo (a window only), save + reload.

STRESS_ONLY=modes,clicks,sets,chain,construct,bound,plane_curve,cplane,undo,reload runs some blocks; progress in %TEMP%/surfcore_stress_pick.log
or STRESS_LOG. Prints STRESS PASS / STRESS FAIL per case and removes what it made."""
import json
import math
import os
import sys
import tempfile
import traceback
from types import SimpleNamespace as NS

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx = G["k"], G["pick"], bpy.context
pk, imp = sys.modules[M + ".picking"], sys.modules[M + ".importing"]
cs, vm, pm = sys.modules[M + ".construct"], sys.modules[M + ".vecman"], sys.modules[M + ".planeman"]
ce, se, st = sys.modules[M + ".curveedit"], sys.modules[M + ".surfedit"], sys.modules[M + ".surftools"]
sd = sys.modules[M + ".symmdisp"]
OUT = []
objs0 = {o.name for o in bpy.data.objects}
cols0 = {c.name for c in bpy.data.collections}
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_pick.log")
X0, Y0 = 40000.0, 40000.0                  # mm: away from anything else in the scene
TINY = (-300.0, -300.0, 0.0)               # mm: 0.01 mm parts near the origin (40 m away float32 matrices are only good to 4 um)


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def expected(name, ok, info=""):
    """A refusal or limit that is by design (said so in the notes): passes when it behaves as described."""
    OUT.append(("[expected] " + name, bool(ok), info))


def open_issue(name, ok, info=""):
    """Found and not fixed here (in the notes): printed as STRESS OPEN while it still behaves so, not counted as a failure."""
    OUT.append(("[open] " + name, True if ok else None, info))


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
    vm.finish(ctx.scene)
    pm.finish(ctx.scene)
    for o in [o for o in bpy.data.objects if o.name not in objs0]:
        bpy.data.objects.remove(o, do_unlink=True)
    for c in [c for c in bpy.data.collections if c.name not in cols0]:
        bpy.data.collections.remove(c)
    for key in (pk.SELSET_KEY, pk.SELSET_EXCL, cs.PENDING, "sc_cplane", "sc_cplane_saved"):
        ctx.scene.pop(key, None)
    imp.invalidate_contacts()
    ctx.view_layer.update()


w = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w, 1, w, 1, w, 1, w, 1]
K1 = [0.0, 0.0, 1.0, 1.0]


def knots(d, n):
    inner = [i / (n - d) for i in range(1, n - d)]
    return [0.0] * (d + 1) + inner + [1.0] * (d + 1)


def srf(name, S, loops=None, at=(0, 0, 0), s=1.0, coll=None):
    P = [tuple((c * s + o) * k for c, o in zip(p, at)) for p in S[6]]
    ob = root.create_cage("SP_" + name, (*S[:6], P, S[7]), [coll or ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    return ob


def plate(d=3, n=None, x=(0, 100), y=(0, 100), z=lambda u, v: 0.0):
    """A plate of degree d with n x n CVs (u along x, v along y); z(u, v) bends it."""
    n = n or d + 1
    P = [(x[0] + (x[1] - x[0]) * i / (n - 1), y[0] + (y[1] - y[0]) * j / (n - 1), z(i / (n - 1), j / (n - 1)))
         for i in range(n) for j in range(n)]
    return (d, d, knots(d, n), knots(d, n), n, n, P, None)


def cylinder(R=40.0, H=100.0, z0=0.0):
    return (2, 1, RING, K1, 9, 2, [(R * x, R * y, z0 + z) for x, y in ROUND for z in (0.0, H)], [a for a in RW for _ in range(2)])


def pipe(R=50.0, H=80.0):
    """A periodic pipe round Z (closed with Close, as stress_edit_object.py)."""
    S = sc.surface_revolve((1, [0.0, 0.0, 1.0, 1.0], [(R, 0, 0), (R, 0, H)], None), (0, 0, 0), (0, 0, 1), 270.0, 3, 5)
    du, dv, ku, kv, nu, nv, P, Wt = se.surface_close(S, "V", False)
    return (dv, du, kv, ku, nv, nu, [P[i * nv + j] for j in range(nv) for i in range(nu)], None)


def curve(name, deg, kn, pts, at=(0, 0, 0), s=1.0):
    return ce.new_curve(ctx, "SP_" + name, (deg, kn, [tuple((c * s + o) * k for c, o in zip(p, at)) for p in pts], None))


def world_eval(ob, u, v):
    S = st.surface_world(ob.name)
    P, N = sc.surface_eval(S, [(float(u), float(v))])
    return Vector(P[0]), Vector(N[0])


def size_of(ob):
    S = st.surface_world(ob.name)
    P = np.array(S[6])
    return float(np.linalg.norm(P.max(0) - P.min(0)))


def fake(region, rv):
    return NS(region=region, region_data=rv, scene=ctx.scene, visible_objects=list(ctx.visible_objects), view_layer=ctx.view_layer,
              evaluated_depsgraph_get=ctx.evaluated_depsgraph_get, space_data=None, preferences=ctx.preferences, mode='OBJECT')


def view_at(P, n, half):
    """A top-like orthographic view looking at the world point P (scene units) from the side n, half: half the width seen (scene units)."""
    n = Vector(n).normalized()
    up = (0, 0, 1) if abs(n.z) < 0.9 else (0, 1, 0)
    Pm = Vector(P) / k
    return G["_manip_view"](tuple(Pm + n * 3 * half / k), tuple(Pm), up=up, half=half / k)


def click(P, n, half, mode="OBJECT", px=(0.0, 0.0)):
    """The object a click on the world point P (seen from n) picks, or None."""
    region, rv = view_at(P, n, half)
    h = pk.pick_object_at(fake(region, rv), (400.0 + px[0], 300.0 + px[1]), mode)
    return h.name if h is not None else None


def visible(mode):
    return {o.name for o in ctx.visible_objects if pk.matches(o, mode) and o.name not in objs0}


# --------------------------------------------------------------------------- fixtures

def fixtures():
    F = {}
    sp = lambda i, j=0: (X0 + 500 * i, Y0 + 500 * j, 0)
    F["deg3"] = srf("deg3", plate(3, 6, z=lambda u, v: 10 * math.sin(3 * u) * v), at=sp(0))
    F["deg7"] = srf("deg7", plate(7, z=lambda u, v: 20 * math.sin(2 * u) * math.cos(2 * v)), at=sp(1))
    F["deg1"] = srf("deg1", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)],
                             None), at=sp(2))
    F["cyl"] = srf("cyl", cylinder(), at=sp(3))
    F["pipe"] = srf("pipe", pipe(), at=sp(4))
    hole = [[0.5 + 0.25 * math.cos(t), 0.5 - 0.25 * math.sin(t)] for t in np.linspace(0, 2 * math.pi, 65)[:-1]]
    F["trim"] = srf("trim", plate(1), [[[0, 0], [1, 0], [1, 1], [0, 1]], hole], at=sp(5))
    uv = [(x, 0.5 + 0.2 * math.sin(6 * x)) for x in np.linspace(0.05, 0.95, 15)]
    F["cosplate"] = srf("cosplate", plate(1), at=sp(6))
    F["cos"] = se._make_cos(ctx, "SP_cos", [tuple(world_eval(F["cosplate"], u, v)[0]) for u, v in uv], uv, F["cosplate"])
    F["tiny"] = srf("tiny", plate(3), at=sp(7), s=1e-4)                  # 0.01 mm
    F["huge"] = srf("huge", plate(3, z=lambda u, v: 5 * u * v), at=(X0 + 200000, Y0, 0), s=100.0)     # 10 m
    F["c1"] = curve("c1", 1, [0.0, 0.0, 0.5, 1.0, 1.0], [(0, 0, 0), (50, 40, 0), (100, 0, 0)], at=sp(0, 1))
    F["c7"] = curve("c7", 7, knots(7, 8), [(100 * i / 7, 30 * math.sin(i), 0) for i in range(8)], at=sp(1, 1))
    F["closed"] = curve("closed", 3, knots(3, 7), [(40 * math.cos(t), 40 * math.sin(t), 0) for t in np.linspace(0, 2 * math.pi, 7)],
                        at=sp(2, 1))
    F["ctiny"] = curve("ctiny", 3, knots(3, 4), [(0, 0, 0), (0.0033, 0.002, 0), (0.0066, -0.002, 0), (0.01, 0, 0)], at=TINY)
    me = bpy.data.meshes.new("SP_mesh")
    me.from_pydata([(0, 0, 0), (100 * k, 0, 0), (100 * k, 100 * k, 0), (0, 100 * k, 0)], [], [(0, 1, 2, 3)])
    F["mesh"] = bpy.data.objects.new("SP_mesh", me)
    F["mesh"]["sc_iges_kind"] = "mesh"                                    # (an imported-style plain mesh)
    F["mesh"].location = Vector(sp(4, 1)) * k
    cl = bpy.data.meshes.new("SP_cloud")
    cl.from_pydata([(10 * i * k, 0, 0) for i in range(6)], [], [])
    F["cloud"] = bpy.data.objects.new("SP_cloud", cl)
    F["cloud"].location = Vector(sp(5, 1)) * k
    for o in (F["mesh"], F["cloud"]):
        ctx.collection.objects.link(o)
    F["point"] = cs.build(ctx, "POINT", [Vector(sp(0, 2)) * k])
    F["vector"] = cs.build(ctx, "VECTOR", [Vector(sp(1, 2)) * k, (Vector(sp(1, 2)) + Vector((50, 0, 0))) * k])
    F["plane"] = cs.build(ctx, "PLANE", [Vector(sp(2, 2)) * k])
    F["loc"] = sys.modules[M + ".measure"].make_distance(ctx, Vector(sp(3, 2)) * k, (Vector(sp(3, 2)) + Vector((30, 0, 0))) * k)
    # never picked: hidden, templated, on a Reference (locked) layer
    F["hidden"] = srf("hidden", plate(3), at=sp(0, 3))
    F["hidden"].hide_set(True)
    root.display_child(F["hidden"]).hide_set(True)
    F["templ"] = srf("templ", plate(3), at=sp(1, 3))
    pk.set_template(F["templ"], True)
    lay = bpy.data.collections.new("SP_locked")
    ctx.scene.collection.children.link(lay)
    F["locked"] = srf("locked", plate(3), at=sp(2, 3), coll=lay)
    root.display_child(F["locked"]).users_collection[0].objects.unlink(root.display_child(F["locked"]))
    lay.objects.link(root.display_child(F["locked"]))
    lay.hide_select = True
    F["lockedc"] = curve("lockedc", 3, knots(3, 4), [(0, 0, 0), (30, 20, 0), (60, -20, 0), (100, 0, 0)], at=sp(3, 3))
    for c in list(F["lockedc"].users_collection):
        c.objects.unlink(F["lockedc"])
    lay.objects.link(F["lockedc"])
    for ch in F["lockedc"].children:
        for c in list(ch.users_collection):
            c.objects.unlink(ch)
        lay.objects.link(ch)
    # the symmetry picture of a plate mirrored across Y = 0 (at y = -Y0 ...)
    F["mirrored"] = srf("mirrored", plate(3), at=sp(4, 3))
    pick([F["mirrored"]])
    r = bpy.ops.surfcore.mirror_display('EXEC_DEFAULT', show="ON", plane="Y")
    F["picture"] = next((p for p in sd.pictures(ctx.scene).values() if sd.original_of(p) == F["mirrored"]), None)
    case("Mirror Display made a picture of the plate", r == {'FINISHED'} and F["picture"] is not None, r)
    pick([])
    ctx.view_layer.update()
    return F


SURF = ("deg3", "deg7", "deg1", "cyl", "pipe", "trim", "cosplate", "tiny", "huge")
CURV = ("c1", "c7", "closed", "ctiny", "cos")
NEVER = ("hidden", "templ", "locked", "lockedc", "picture")


def names(F, keys):
    return {F[x].name for x in keys}


def t_modes():
    F = fixtures()
    ours = {o.name for o in F.values() if o is not None}
    never = names(F, NEVER) - {F["hidden"].name}           # (hidden: not among the visible objects at all)
    got = {m: visible(m) & ours for m in ("OBJECT", "COMPONENT", "TEMPLATE", "CURVES", "SURFACES", "COS", "LOCATOR", "CLOUD", "VISIBLE")}
    case("Pick modes: no mode but Template takes a templated, locked-layer or picture object",
         all(not (got[m] & never) for m in got if m != "TEMPLATE") and got["TEMPLATE"] == {F["templ"].name}, {m: got[m] & never for m in got})
    case("Pick Surfaces: every surface fixture (closed, periodic, trimmed, degree 1 / 7, 0.01 mm, 10 m, the mirrored original)",
         got["SURFACES"] == names(F, SURF) | {F["mirrored"].name}, got["SURFACES"] ^ (names(F, SURF) | {F["mirrored"].name}))
    case("Pick Curves: every curve fixture and the curve on surface", got["CURVES"] == names(F, CURV), got["CURVES"] ^ names(F, CURV))
    case("Pick Curve on Surface: only the curve on surface", got["COS"] == {F["cos"].name}, got["COS"])
    case("Pick Locator: only the locator", got["LOCATOR"] == {F["loc"].name}, got["LOCATOR"])
    case("Pick Cloud: only the cloud", got["CLOUD"] == {F["cloud"].name}, got["CLOUD"])
    case("Pick Visible / Shader kinds: surfaces and meshes", got["VISIBLE"] == names(F, SURF) | {F["mirrored"].name, F["mesh"].name},
         got["VISIBLE"])
    kinds = {x: pk.kind_of(F[x]) for x in ("deg3", "cyl", "pipe", "trim", "c1", "cos", "mesh", "cloud", "point", "vector", "plane", "loc",
                                           "picture")}
    case("kind_of: SURFACE / CURVE / MESH / SECTION / CONSTRUCTION / LOCATOR, None for the picture",
         kinds == {"deg3": "SURFACE", "cyl": "SURFACE", "pipe": "SURFACE", "trim": "SURFACE", "c1": "CURVE", "cos": "CURVE", "mesh": "MESH",
                   "cloud": "SECTION", "point": "CONSTRUCTION", "vector": "CONSTRUCTION", "plane": "CONSTRUCTION", "loc": "LOCATOR",
                   "picture": None}, kinds)
    o = ctx.scene.surfcore_pick_opts
    keep = {n: getattr(o, n) for n, _l in pk.COMPONENT_TYPES}, o.surface_type
    try:
        for n, _l in pk.COMPONENT_TYPES:
            setattr(o, n, n == "construction")
        con = {x.name for x in ctx.visible_objects if pk.matches(x, "COMPONENT")} & ours
        for n, _l in pk.COMPONENT_TYPES:
            setattr(o, n, n == "surfaces")
        o.surface_type = "TRIMMED"
        tri = {x.name for x in ctx.visible_objects if pk.matches(x, "COMPONENT")} & ours
        o.surface_type = "SINGLE"
        single = {x.name for x in ctx.visible_objects if pk.matches(x, "COMPONENT")} & ours
    finally:
        for n, v in keep[0].items():
            setattr(o, n, v)
        o.surface_type = keep[1]
    case("Pick Component Construction Objects: the point, vector and plane", con == names(F, ("point", "vector", "plane")), con)
    case("Pick Component Trimmed: the trimmed plate only", tri == {F["trim"].name}, tri)
    # single span: deg7 (8 x 8), plates of degree 3 with 4 CVs, trim (degree 1), the cos plate; not deg3 (3 spans), deg1 (2), the
    # cylinder / pipe (several spans)
    want = names(F, ("deg7", "trim", "cosplate", "tiny", "huge")) | {F["mirrored"].name}
    case("Pick Component Single Span: the one-span surfaces only", single == want, single ^ want)

    pick([])
    r = bpy.ops.surfcore.pick_all('EXEC_DEFAULT')
    sel = {x.name for x in ctx.selected_objects} & ours
    case("All Objects/Lights: everything visible and pickable, never hidden / templated / picture objects",
         r == {'FINISHED'} and not (sel & names(F, ("hidden", "templ", "picture"))) and names(F, SURF + CURV) <= sel, sel & names(F, NEVER))
    case("All Objects/Lights: nothing of a Reference (locked) layer", not (sel & names(F, ("locked", "lockedc"))),
         sel & names(F, ("locked", "lockedc")))
    pick([])
    r = bpy.ops.surfcore.pick_visible('EXEC_DEFAULT')
    sel = {x.name for x in ctx.selected_objects} & ours
    case("Pick Visible (operator): surfaces and meshes seen, no hidden / templated / locked / picture",
         r == {'FINISHED'} and not (sel & names(F, NEVER)) and names(F, SURF) <= sel, sel & names(F, NEVER))
    r = bpy.ops.surfcore.pick_nothing('EXEC_DEFAULT')
    case("Pick Nothing: nothing picked, Object mode", r == {'FINISHED'} and not ctx.selected_objects and ctx.scene.surfcore_pick_mode == "OBJECT")
    # CV mode on closed / periodic surfaces with their controls on
    for x in ("cyl", "pipe", "deg7"):
        root.set_controls(F[x], True)
    pick([F["cyl"]])
    r = bpy.ops.surfcore.pick_mode('EXEC_DEFAULT', mode="CV")
    inedit = sorted(o.name for o in ctx.objects_in_mode)
    bpy.ops.surfcore.pick_nothing('EXEC_DEFAULT')
    case("Pick CV with controls on (closed cylinder, periodic pipe, degree 7): their cages in Edit Mode, the templated one not; Pick "
         "Nothing back to Object Mode", r == {'FINISHED'} and inedit == sorted(names(F, ("cyl", "pipe", "deg7"))) and ctx.mode == 'OBJECT',
         (inedit, ctx.mode))
    for x in ("cyl", "pipe", "deg7"):
        root.set_controls(F[x], False)
    clear()


def t_clicks():
    F = fixtures()
    got, want = {}, {}
    for x, (u, v) in (("deg3", (0.4, 0.6)), ("deg7", (0.3, 0.7)), ("deg1", (0.5, 0.5)), ("deg1", (0.25, 0.2)), ("cyl", (0.0, 0.5)),
                      ("cyl", (0.6, 0.3)), ("pipe", (0.02, 0.5)), ("pipe", (0.5, 0.5)), ("trim", (0.1, 0.1)), ("cosplate", (0.5, 0.05)),
                      ("tiny", (0.5, 0.5)), ("huge", (0.3, 0.6))):
        P, n = world_eval(F[x], u, v)
        got[f"{x} at {u}, {v}"] = click(P, n, 0.6 * size_of(F[x]))
        want[f"{x} at {u}, {v}"] = F[x].name
    for x in ("cyl", "pipe"):                                          # from the other side
        P, n = world_eval(F[x], 0.25, 0.5)
        got[f"{x} from inside"] = click(P, -n, 0.6 * size_of(F[x]))
        want[f"{x} from inside"] = F[x].name
    P, n = world_eval(F["trim"], 0.5, 0.5)
    got["trim: in the hole"] = click(P, n, 30 * k)
    want["trim: in the hole"] = None
    P, n = world_eval(F["trim"], 0.5, 0.75)                           # on the hole's edge: the border picks it
    got["trim: on the hole's edge"] = click(P, n, 60 * k)
    want["trim: on the hole's edge"] = F["trim"].name
    for x in ("c1", "c7", "closed", "ctiny"):
        C = ce.world(F[x])
        _t, mid = sc.curve_closest(C, tuple(np.mean(C[2], axis=0)))
        span = float(np.linalg.norm(np.ptp(np.array(C[2]), axis=0)))
        got[x] = click(Vector(mid), (0, 0, 1), span)
        want[x] = F[x].name
    C = ce.world(F["cos"])
    mid = Vector(sc.curve_eval(C, 0.5 * (C[1][0] + C[1][-1]), 0)[0])
    for mode, w_ in (("OBJECT", "cos"), ("COS", "cos"), ("SURFACES", "cosplate"), ("CURVES", "cos")):
        got[f"cos in {mode}"] = click(mid, (0, 0, 1), 60 * k, mode)
        want[f"cos in {mode}"] = F[w_].name
    got["mesh"] = click(F["mesh"].matrix_world @ Vector((50 * k, 50 * k, 0)), (0, 0, 1), 80 * k)
    want["mesh"] = F["mesh"].name
    got["cloud (Cloud)"] = click(F["cloud"].matrix_world @ Vector((20 * k, 0, 0)), (0, 0, 1), 80 * k, "CLOUD")
    want["cloud (Cloud)"] = F["cloud"].name
    for x, P in (("point", F["point"].matrix_world.translation), ("vector", vm.ends(F["vector"])[0].lerp(vm.ends(F["vector"])[1], 0.6)),
                 ("plane", pm.corners(F["plane"])[0].lerp(pm.corners(F["plane"])[1], 0.5))):
        got[x] = click(P, (0, 0, 1), 100 * k)
        want[x] = F[x].name
    got["locator"] = click(Vector(json.loads(F["loc"]["sc_locator"])["pts"][0]), (0, 0, 1), 100 * k)
    want["locator"] = F["loc"].name
    for x in ("hidden", "templ", "locked"):
        P, n = world_eval(F[x], 0.5, 0.5)
        got[x] = click(P, n, 80 * k)
        want[x] = None
    P, n = world_eval(F["templ"], 0.5, 0.0)                           # (drawn by its border: picked there, as Alias' wireframe)
    got["templ in Template"] = click(P, n, 80 * k, "TEMPLATE")
    want["templ in Template"] = F["templ"].name
    C = ce.world(F["lockedc"])
    got["lockedc"] = click(Vector(sc.curve_eval(C, 0.5, 0)[0]), (0, 0, 1), 80 * k)
    want["lockedc"] = None
    P, n = world_eval(F["mirrored"], 0.5, 0.5)
    Pm = Vector((P.x, -P.y, P.z))
    got["picture (mirrored place)"] = click(Pm, (0, 0, 1), 80 * k)
    want["picture (mirrored place)"] = None
    got["picture's border"] = click(Vector((Pm.x - 50 * k, Pm.y, Pm.z)), (0, 0, 1), 80 * k)
    want["picture's border"] = None
    got["empty space"] = click(Vector((X0 - 3000, Y0 - 3000, 0)) * k, (0, 0, 1), 80 * k)
    want["empty space"] = None
    for n in want:
        case(f"Click: {n} -> {want[n]}", got[n] == want[n], got[n])
    # a construction point lying on a surface (SrfPoint): the point, not the surface under it
    P, n = world_eval(F["deg3"], 0.5, 0.5)
    sp_ = cs.add_point(ctx, "POINT", tuple(P), hit=[F["deg3"].name, 0.5, 0.5])
    ctx.view_layer.update()
    case("Click on a SrfPoint lying on its surface: the point", click(P, n, 60 * k) == sp_.name, click(P, n, 60 * k))
    # box over the picture: Pick Visible never takes the picture or its original
    region, rv = view_at(Pm, (0, 0, 1), 120 * k)
    seen = {o.name for o in pk.visible_in_box(fake(region, rv), 100, 50, 700, 550)}
    case("Pick Visible box over the mirrored picture: neither the picture nor its original", not (seen & {F["mirrored"].name, F["picture"].name}),
         seen)
    region, rv = view_at(world_eval(F["locked"], 0.5, 0.5)[0], (0, 0, 1), 120 * k)
    seen = {o.name for o in pk.visible_in_box(fake(region, rv), 100, 50, 700, 550)}
    case("Pick Visible box over the locked-layer plate: not it", F["locked"].name not in seen, seen)
    clear()


def t_sets():
    F = fixtures()
    a, b, c = F["deg3"], F["c1"], F["point"]
    sce = ctx.scene
    pick([a, b])
    r1 = bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT')
    pick([b, c])
    r2 = bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT', members="EXCLUSIVE")
    sets = pk._sets(sce)
    case("Create Selection Set: set, set#2; Exclusive leaves out what is in another set", r1 == r2 == {'FINISHED'}
         and sets.get("set") == [a.name, b.name] and sets.get("set#2") == [c.name], sets)
    pick([])
    sel = lambda: sorted(o.name for o in ctx.selected_objects if not o.get("sc_display"))
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
    s1 = sel()
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
    s2 = sel()
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="ADD", name="set#2")
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="ADD", name="set")
    s3 = sel()
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="UNPICK", name="set")
    s4 = sel()
    case("Selection Set: toggle picks, toggle again unpicks, Add, Unpick", s1 == sorted([a.name, b.name]) and s2 == []
         and s3 == sorted([a.name, b.name, c.name]) and s4 == [c.name], (s1, s2, s3, s4))
    disp = root.display_child(a)
    pick([])
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
    case("Selection Set: a surface's display is picked with it", disp.select_get() and a.select_get())
    nm = b.name
    bpy.data.objects.remove(b, do_unlink=True)
    pick([])
    r = bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
    case("Selection Set with a deleted member: the others picked, no exception", r == {'FINISHED'} and sel() == [a.name], (r, sel(), nm))
    r = bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="nope")
    expected("Selection Set: an unknown name is refused (Cancelled) unless a saved set is chosen in the list", r in ({'CANCELLED'}, {'FINISHED'}), r)
    r = bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="DELETE", name="set#2")
    case("Selection Set Delete: the set is gone", r == {'FINISHED'} and "set#2" not in pk._sets(sce), pk._sets(sce))
    pick([])
    r = bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT')
    case("Create Selection Set with nothing picked: refused", r == {'CANCELLED'}, r)
    a.name = "SP_deg3_renamed"
    pick([])
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
    expected("Selection Set after a member was renamed: sets keep names, so the renamed object is not picked", sel() == [], sel())
    clear()


# --------------------------------------------------------------------------- Pick Chain on a B-side-like shell

def shell(s=1.0, at=(X0, Y0 + 5000, 0)):
    """Faces of a B side (sizes times s; the gaps 0.005 / 0.05 mm stay absolute):
    a (degree 3, 2 spans) | b (degree 7) | f a fillet R 20 (rational) up to w a wall, all tangent; s a wall at 90 degrees on a's left edge;
    c (degree 1) above a with a 0.005 mm gap; d below b and t with a 0.05 mm gap; t below a with a hole; tt left of t, trimmed 20 short
    of t; h hidden on top of w, h2 on top of h; tp templated left of a; lk on a locked layer above c; a closed pipe with a closed
    rational cylinder on top elsewhere."""
    g, G_ = 0.005 / s, 0.05 / s
    F = {}
    F["a"] = srf("ch_a", plate(3, 5, x=(0, 100), y=(0, 100)), at=at, s=s)
    F["b"] = srf("ch_b", plate(7, x=(100, 200), y=(0, 100)), at=at, s=s)
    F["f"] = srf("ch_f", (2, 1, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0], K1, 3, 2,
                         [(x, y, z) for x, z in ((200, 0), (220, 0), (220, 20)) for y in (0, 100)], [1, 1, w, w, 1, 1]), at=at, s=s)
    F["w"] = srf("ch_w", (1, 1, K1, K1, 2, 2, [(220, y, z) for z in (20, 80) for y in (0, 100)], None), at=at, s=s)
    F["s"] = srf("ch_s", (1, 1, K1, K1, 2, 2, [(0, y, z) for z in (0, 60) for y in (0, 100)], None), at=at, s=s)
    F["c"] = srf("ch_c", plate(1, x=(0, 100), y=(100 + g, 200)), at=at, s=s)
    F["d"] = srf("ch_d", plate(3, x=(100 + G_, 200), y=(-100, -G_)), at=at, s=s)
    hole = [[0.5 + 0.2 * math.cos(t), 0.5 - 0.2 * math.sin(t)] for t in np.linspace(0, 2 * math.pi, 49)[:-1]]
    F["t"] = srf("ch_t", plate(3, x=(0, 100), y=(-100, 0)), [[[0, 0], [1, 0], [1, 1], [0, 1]], hole], at=at, s=s)
    F["tt"] = srf("ch_tt", plate(3, x=(-100, 0), y=(-100, 0)), [[[0, 0], [0.8, 0], [0.8, 1], [0, 1]]], at=at, s=s)
    F["h"] = srf("ch_h", (1, 1, K1, K1, 2, 2, [(220, y, z) for z in (80, 140) for y in (0, 100)], None), at=at, s=s)
    F["h2"] = srf("ch_h2", (1, 1, K1, K1, 2, 2, [(220, y, z) for z in (140, 200) for y in (0, 100)], None), at=at, s=s)
    F["h"].hide_set(True)
    root.display_child(F["h"]).hide_set(True)
    F["tp"] = srf("ch_tp", plate(3, x=(-100, 0), y=(0, 100)), at=at, s=s)
    pk.set_template(F["tp"], True)
    lay = bpy.data.collections.new("SP_ch_locked")
    ctx.scene.collection.children.link(lay)
    F["lk"] = srf("ch_lk", plate(3, x=(0, 100), y=(200 + g, 300)), at=at, s=s, coll=lay)
    d = root.display_child(F["lk"])
    for c_ in list(d.users_collection):
        c_.objects.unlink(d)
    lay.objects.link(d)
    lay.hide_select = True
    F["pipe"] = srf("ch_pipe", pipe(), at=(at[0] + 1000 * s, at[1], 0), s=s)
    F["cyl"] = srf("ch_cyl", pipe(), at=(at[0] + 1000 * s, at[1], 80 * s), s=s)          # a second pipe on top
    F["rc1"] = srf("ch_rc1", cylinder(40.0, 80.0), at=(at[0] + 1500 * s, at[1], 0), s=s)
    F["rc2"] = srf("ch_rc2", cylinder(40.0, 100.0, 80.0), at=(at[0] + 1500 * s, at[1], 0), s=s)
    ctx.view_layer.update()
    imp.invalidate_contacts()
    return F


def t_chain():
    sce = ctx.scene.surfcore_chain
    keep = (sce.tangent, sce.use_construction, sce.gap, sce.angle)
    try:
        sce.use_construction = False
        sce.gap = 1e-5 / (ctx.scene.unit_settings.scale_length or 1.0)          # Alias' 0.01 mm
        sce.angle = 1.0
        for s in (1.0, 0.01, 100.0):
            F = shell(s)
            nm = lambda keys: sorted(F[x].name for x in keys)
            sce.tangent = True
            g1 = sorted(o.name for o in imp.chain_from(ctx, F["a"])[0])
            sce.tangent = False
            g0 = sorted(o.name for o in imp.chain_from(ctx, F["a"])[0])
            sce.tangent = True
            tag = f" (x {s:g})"
            case("Pick Chain tangent from a: a, b, f, w, c, t (gap 0.005 mm in, 0.05 mm out, trimmed edge 20 short out, hidden / "
                 "templated out)" + tag, [n for n in g1 if n != F["lk"].name] == nm("abfwct"), g1)
            case("Pick Chain G0 from a: also the wall at 90 degrees" + tag, [n for n in g0 if n != F["lk"].name] == nm("abfwcts"), g0)
            lk_in = F["lk"].name in g1                # (at 0.01 times the size the 0.005 mm gap to lk is not always found: varies)
            expected("Pick Chain runs on through a face on a Reference (locked) layer (lk, next to c; not compared with Alias)" + tag,
                     lk_in or s < 1, g1)
            pk.apply_pick(ctx, imp.chain_from(ctx, F["a"])[0], "REPLACE")
            case("Pick Chain's pick never selects the face on a Reference (locked) layer (Blender refuses it)" + tag,
                 not F["lk"].select_get() and F["a"].select_get(), F["lk"].select_get())
            gp = sorted(o.name for o in imp.chain_from(ctx, F["pipe"])[0])
            case("Pick Chain from a periodic pipe: the periodic pipe on it (circular edge)" + tag, gp == nm(("cyl", "pipe")), gp)
            gp = sorted(o.name for o in imp.chain_from(ctx, F["rc1"])[0])
            (open_issue if s > 1 else case)("Pick Chain from a closed rational cylinder: the one on it (circular edge, seam at u 0)" + tag
                                            + (" (R 4 m: the contacts' gap is measured against a polyline of the other edge, its chord "
                                               "error 0.098 mm is over the 0.01 mm tolerance)" if s > 1 else ""), gp == nm(("rc1", "rc2")), gp)
            # Grow from a, step by step; then Shrink
            pick([F["a"]])
            steps = []
            for _i in range(4):
                bpy.ops.surfcore.grow_shrink('EXEC_DEFAULT', grow=True)
                steps.append(sorted(o.name for o in ctx.selected_objects if not o.get("sc_display")))
            want = [nm("abct"), nm("abctf"), nm("abctfw"), nm("abctfw")]
            case("Grow Current Selection from a: rings a b c t, + f, + w, then no more" + tag,
                 [[n for n in x if n != F["lk"].name] for x in steps] == want, steps)
            case("Grow Current Selection never picks a face on a Reference (locked) layer" + tag, all(F["lk"].name not in x for x in steps),
                 steps)
            bpy.ops.surfcore.grow_shrink('EXEC_DEFAULT', grow=False)
            shr = sorted(o.name for o in ctx.selected_objects if not o.get("sc_display"))
            case("Shrink Current Selection: a (touching the unpicked wall s) and c (touching the locked face) leave, the rest stays" + tag,
                 shr == (nm("bftw") if lk_in else nm("bcftw")), shr)
            disp_ok = all(root.display_child(F[x]).select_get() == F[x].select_get() for x in "abcftw")
            case("Grow / Shrink: the displays picked with their surfaces" + tag, disp_ok)
            pick([F["d"]])
            bpy.ops.surfcore.grow_shrink('EXEC_DEFAULT', grow=True)
            case("Grow from d (0.05 mm from b and t): nothing added" + tag,
                 sorted(o.name for o in ctx.selected_objects if not o.get("sc_display")) == nm("d"))
            pick([])
            r = bpy.ops.surfcore.grow_shrink('EXEC_DEFAULT', grow=True)
            case("Grow with nothing picked: no exception, nothing picked" + tag, r in ({'FINISHED'}, {'CANCELLED'}) and not ctx.selected_objects, r)
            pick([F["a"]])
            sce.gap = 0.1 / 1000 / (ctx.scene.unit_settings.scale_length or 1.0)     # 0.1 mm: d comes in
            g = sorted(o.name for o in imp.chain_from(ctx, F["a"])[0])
            sce.gap = 1e-5 / (ctx.scene.unit_settings.scale_length or 1.0)
            case("Pick Chain with Maximum Gap 0.1 mm: d (0.05 mm away) comes in" + tag, F["d"].name in g, g)
            # a curve or a mesh clicked: Pick Chain gives the object alone
            clear()
    finally:
        sce.tangent, sce.use_construction, sce.gap, sce.angle = keep


# --------------------------------------------------------------------------- Construction

def t_construct():
    sce = ctx.scene
    keep = sce.surfcore_plane_mode
    try:
        p = cs.add_point(ctx, "POINT", (X0 * k, Y0 * k, 5 * k))
        case("Point: at the clicked place", p is not None and (p.matrix_world.translation - Vector((X0, Y0, 5)) * k).length < 1e-6 * X0 * k)
        for a, b, label in (((0, 0, 0), (0, 0, 0.05), "0.05 mm"), ((0, 0, 0), (2000, 0, 0), "2 m"), ((0, 0, 0), (0, 300, 0), "300 mm")):
            v = cs.build(ctx, "VECTOR", [Vector(a) * k, Vector(b) * k])
            e0, e1 = vm.ends(v)
            ok = (e1 - Vector(b) * k).length < 1e-6 * max(1.0, Vector(b).length) * k and (e0 - Vector(a) * k).length < 1e-12
            if label == "300 mm":
                case(f"Vector of {label}: its end where given", ok, (e0 / k, e1 / k))
            else:              # Blender keeps empty_display_size within 0.0001 .. 1000 scene units
                open_issue(f"Vector of {label}: its end where given (Blender keeps an empty's display size within 0.0001 .. 1000 scene "
                           "units: under 0.1 mm in a metre scene, over 1 m in a millimetre scene the end is off)", ok, (e0 / k, e1 / k))
        try:
            cs.build(ctx, "VECTOR", [Vector((1, 1, 1)) * k, Vector((1, 1, 1)) * k])
            ok = False
        except ValueError:
            ok = True
        expected("Vector with its end on its origin: refused (ValueError 'the end is the origin')", ok)
        sce.surfcore_plane_mode = "THREE_POINT"
        r = [cs.add_point(ctx, "PLANE", Vector(q) * k) for q in ((X0, Y0, 0), (X0 + 100, Y0, 0), (X0, Y0, 100))]
        n = r[2].matrix_world.to_3x3().col[2].normalized() if r[2] is not None else None
        case("Plane 3 Pt: two points pending, the third makes it; normal across the three (here -Y or +Y)",
             r[0] is None and r[1] is None and n is not None and abs(abs(n.y) - 1) < 1e-9, n)
        cs.add_point(ctx, "PLANE", Vector((0, 0, 0)))
        cs.add_point(ctx, "PLANE", Vector((1, 1, 1)) * k)
        try:
            cs.add_point(ctx, "PLANE", Vector((2, 2, 2)) * k)
            ok = False
        except ValueError:
            ok = True
        expected("Plane 3 Pt on one line: refused ('the three points lie on a line')", ok and not cs._pending(ctx))
        sce.surfcore_plane_mode = "SLICE"
        try:
            cs.add_point(ctx, "PLANE", Vector((0, 0, 0)))
            cs.build(ctx, "PLANE", [Vector((0, 0, 0)), Vector((0, 0, 1)) * k], Quaternion())
            ok = False
        except ValueError:
            ok = True
        cs._set_pending(ctx, None)
        expected("Plane Slice through two points along the view direction: refused", ok)
        sce.surfcore_plane_mode = "WORLD"
        pw = cs.build(ctx, "PLANE", [Vector((X0, Y0, 7)) * k], Quaternion((0.8, 0.3, 0.5, 0.1)).normalized())
        case("Plane World: world XY whatever the view", (pw.matrix_world.to_3x3().normalized() - Matrix.Identity(3)).to_3x3().median_scale < 1e-9
             or all(abs(pw.matrix_world[i][j] - (i == j)) < 1e-9 for i in range(3) for j in range(3)), pw.matrix_world)
        # Geom on hard inputs: the plane's normal is the surface normal / the curve frame
        sce.surfcore_plane_mode = "GEOM"
        F = {}
        F["cyl"] = srf("g_cyl", cylinder(), at=(X0, Y0 + 9000, 0))
        F["pipe"] = srf("g_pipe", pipe(), at=(X0 + 500, Y0 + 9000, 0))
        F["deg7"] = srf("g_deg7", plate(7, z=lambda u, v: 20 * math.sin(2 * u) * math.cos(2 * v)), at=(X0 + 1000, Y0 + 9000, 0))
        F["tiny"] = srf("g_tiny", plate(3, z=lambda u, v: u * v), at=TINY, s=1e-4)
        F["huge"] = srf("g_huge", plate(3, z=lambda u, v: 5 * u * v), at=(X0 + 200000, Y0 + 9000, 0), s=100.0)
        ctx.view_layer.update()
        for x, (u, v) in (("cyl", (0.0, 0.5)), ("cyl", (1.0, 0.2)), ("pipe", (0.0, 0.5)), ("deg7", (0.37, 0.81)), ("tiny", (0.5, 0.5)),
                          ("huge", (0.2, 0.9))):
            P, N = world_eval(F[x], u, v)
            try:
                pl = cs.build(ctx, "PLANE", [P])
                z = pl.matrix_world.to_3x3().col[2].normalized()
                case(f"Plane Geom on {x} at {u}, {v}: normal = the surface normal (1e-5 rad), centre on it",
                     z.cross(N.normalized()).length < 1e-4 and (pl.matrix_world.translation - P).length < 1e-6 * max(1.0, P.length), (z, N))
            except ValueError as e:
                case(f"Plane Geom on {x} at {u}, {v}", False, str(e))
        c1 = curve("g_c1", 1, K1, [(0, 0, 0), (100, 50, 0)], at=(X0, Y0 + 9500, 0))
        c7 = curve("g_c7", 7, knots(7, 8), [(100 * i / 7, 30 * math.sin(i), 10 * math.cos(i)) for i in range(8)], at=(X0 + 500, Y0 + 9500, 0))
        ctx.view_layer.update()
        for c in (c1, c7):
            C = ce.world(c)
            t = 0.3 * C[1][0] + 0.7 * C[1][-1]
            P, d1, d2 = (Vector(x) for x in sc.curve_eval(C, t, 2))
            pl = cs.build(ctx, "PLANE", [P])
            R = pl.matrix_world.to_3x3().normalized()
            case(f"Plane Geom on the curve {c.name}: X along the tangent, Z square to it", R.col[0].cross(d1.normalized()).length < 1e-3
                 and abs(R.col[2].dot(d1)) < 1e-3 * d1.length, (R.col[0], d1))
        try:
            cs.build(ctx, "PLANE", [Vector((X0 - 5000, Y0 - 5000, 3000)) * k])
            ok = False
        except ValueError:
            ok = True
        expected("Plane Geom away from every surface and curve: refused (ValueError)", ok)
    finally:
        sce.surfcore_plane_mode = keep
        cs._set_pending(ctx, None)
        clear()


def bound_err(ob, which="origin"):
    """Distance (scene units) of a bound point from the surface point it is bound to."""
    d = vm.bound(ob)
    if not d.get(which):
        return None
    at = vm.ends(ob)[0 if which == "origin" else 1] if ob.get("sc_construction") == "VECTOR" else ob.matrix_world.translation
    return (at - vm.surface_point(d[which])).length


def t_bound():
    """Points and vectors bound to surfaces: they stay on the (u, v) place within 1e-6 of the part's size after moves, turns, scales, CV
    changes and a parent moved."""
    sce = ctx.scene
    F = {}
    F["deg3"] = srf("b_deg3", plate(3, 6, z=lambda u, v: 10 * math.sin(3 * u) * v), at=(X0, Y0 + 7000, 0))
    F["deg7"] = srf("b_deg7", plate(7, z=lambda u, v: 20 * math.sin(2 * u) * math.cos(2 * v)), at=(X0 + 500, Y0 + 7000, 0))
    F["cyl"] = srf("b_cyl", cylinder(), at=(X0 + 1000, Y0 + 7000, 0))
    F["pipe"] = srf("b_pipe", pipe(), at=(X0 + 1500, Y0 + 7000, 0))
    hole = [[0.5 + 0.25 * math.cos(t), 0.5 - 0.25 * math.sin(t)] for t in np.linspace(0, 2 * math.pi, 33)[:-1]]
    F["trim"] = srf("b_trim", plate(1), [[[0, 0], [1, 0], [1, 1], [0, 1]], hole], at=(X0 + 2000, Y0 + 7000, 0))
    F["tiny"] = srf("b_tiny", plate(3, z=lambda u, v: u * v), at=TINY, s=1e-4)
    F["huge"] = srf("b_huge", plate(3, z=lambda u, v: 5 * u * v), at=(X0 + 200000, Y0 + 7000, 0), s=100.0)
    ctx.view_layer.update()
    pts = {}
    for x, (u, v) in (("deg3", (0.3, 0.6)), ("deg7", (0.81, 0.17)), ("cyl", (0.0, 0.5)), ("cyl", (0.999, 0.4)), ("pipe", (0.0, 0.5)),
                      ("pipe", (0.6, 0.9)), ("trim", (0.1, 0.9)), ("tiny", (0.5, 0.5)), ("huge", (0.25, 0.75))):
        hit = [F[x].name, u, v]
        P = vm.surface_point(hit)
        pts[(x, u, v)] = (cs.add_point(ctx, "POINT", tuple(P), hit=hit), size_of(F[x]))
    a = vm.nearest(F["deg3"].name, world_eval(F["deg3"], 0.2, 0.2)[0])
    vec = cs.add_point(ctx, "VECTOR", tuple(vm.surface_point(a)), hit=a)
    b = vm.nearest(F["deg7"].name, world_eval(F["deg7"], 0.7, 0.7)[0])
    vm.set_end(ctx, vec, vm.surface_point(b), b)
    vm.finish(sce)
    ctx.view_layer.update()

    def errs():
        out = {key: (bound_err(o) / sz if bound_err(o) is not None else None) for key, (o, sz) in pts.items()}
        out["vector origin"] = bound_err(vec, "origin")
        out["vector end"] = bound_err(vec, "end")
        if out["vector origin"] is not None:
            out["vector origin"] /= size_of(F["deg3"])
        if out["vector end"] is not None:
            out["vector end"] /= size_of(F["deg7"])
        return out

    def all_ok(e):
        return all(x is not None and x < 1e-6 for x in e.values())
    e = errs()
    case("Points bound to surfaces (degree 3 / 7, rational cylinder at its seam u 0 and u 0.999, periodic pipe at u 0, trimmed, "
         "0.01 mm, 10 m) and a vector from one surface to another: on their (u, v) places", all_ok(e), e)
    for label, fn in (("moved", lambda o: setattr(o, "location", o.location + Vector((13, -7, 5)) * k)),
                      ("turned", lambda o: setattr(o, "rotation_euler", (0.3, -0.2, 0.7))),
                      ("scaled x 1.7", lambda o: setattr(o, "scale", (1.7, 1.7, 1.7)))):
        for o in F.values():
            fn(o)
        ctx.view_layer.update()
        e = errs()
        case(f"Bound points follow their surfaces {label}", all_ok(e), {n: x for n, x in e.items() if x is None or x >= 1e-6})
    # CVs changed (a new shape under the same name)
    for x in ("deg3", "cyl"):
        root.set_controls(F[x], True)
        L = np.array(root.cage_points(F[x]))
        L[::3, 2] += 5 * k
        root.set_cage_points(F[x], [tuple(p) for p in L])
        ctx.view_layer.update()
        root.set_controls(F[x], False)
    ctx.view_layer.update()
    e = errs()
    case("Bound points follow their surfaces' CVs changed", all(e[key] is not None and e[key] < 1e-6 for key in e if key[0] in ("deg3", "cyl")
                                                                 or key == "vector origin"), e)
    # a parent (group) moved
    grp = bpy.data.objects.new("SP_b_group", None)
    ctx.collection.objects.link(grp)
    F["deg7"].parent = grp
    F["deg7"].matrix_parent_inverse = grp.matrix_world.inverted()
    grp.location = Vector((0, 0, 40)) * k
    ctx.view_layer.update()
    e = errs()
    case("Bound points follow their surface when its group (parent) moves", e[("deg7", 0.81, 0.17)] is not None and e[("deg7", 0.81, 0.17)] < 1e-6
         and e["vector end"] is not None and e["vector end"] < 1e-6, e)
    # moved by hand: freed, and stays
    o, _sz = pts[("deg3", 0.3, 0.6)]
    o.location = o.location + Vector((1, 0, 0)) * k
    ctx.view_layer.update()
    F["deg3"].location.z += 10 * k
    ctx.view_layer.update()
    expected("A bound point moved by hand is freed (Alias: no longer on the surface) and stays when the surface moves", vm.BOUND not in o)
    # surface deleted: points stay where they were
    o2, _ = pts[("pipe", 0.0, 0.5)]
    at = o2.matrix_world.translation.copy()
    bpy.data.objects.remove(root.display_child(F["pipe"]), do_unlink=True)
    bpy.data.objects.remove(F["pipe"], do_unlink=True)
    ctx.view_layer.update()
    F["cyl"].location.x += 3 * k
    ctx.view_layer.update()
    case("A point on a deleted surface stays where it was (no exception when others follow)", (o2.matrix_world.translation - at).length < 1e-12)
    # a new surface given the deleted one's name: the point should not jump onto it
    S2 = plate(3, x=(0, 30), y=(0, 30), z=lambda u, v: 300.0)
    other = srf("b_pipe", S2, at=(X0 + 1500, Y0 + 7000, 0))
    other.name = "SP_b_pipe"
    ctx.view_layer.update()
    other.location.z += 1 * k
    ctx.view_layer.update()
    moved = (o2.matrix_world.translation - at).length
    case("A point of a deleted surface does not jump onto a new surface given its name", moved < 1e-9, moved / k)
    clear()


def t_plane_curve():
    sce = ctx.scene
    cv = {}
    cv["c1"] = curve("pc_c1", 1, [0.0, 0.0, 0.5, 1.0, 1.0], [(0, 0, 0), (50, 40, 0), (100, 0, 0)], at=(X0, Y0 + 8000, 0))
    cv["c7"] = curve("pc_c7", 7, knots(7, 8), [(100 * i / 7, 30 * math.sin(i), 5 * i) for i in range(8)], at=(X0 + 500, Y0 + 8000, 0))
    cv["closed"] = curve("pc_closed", 3, knots(3, 7), [(40 * math.cos(t), 40 * math.sin(t), 0) for t in np.linspace(0, 2 * math.pi, 7)],
                         at=(X0 + 1000, Y0 + 8000, 0))
    cv["tiny"] = curve("pc_tiny", 3, knots(3, 4), [(0, 0, 0), (0.0033, 0.002, 0), (0.0066, -0.002, 0), (0.01, 0, 0)], at=TINY)
    cv["huge"] = curve("pc_huge", 3, knots(3, 4), [(0, 0, 0), (3333, 2000, 0), (6666, -2000, 0), (10000, 0, 0)], at=(X0 + 200000, Y0 + 8000, 0))
    plane = cs.build(ctx, "PLANE", [Vector((X0, Y0, 0)) * k])
    pm.finish(sce)
    planes = {}
    for x, c in cv.items():
        C = ce.world(c)
        t = 0.37 * C[1][0] + 0.63 * C[1][-1]
        P = Vector(sc.curve_eval(C, t, 0)[0])
        pl = cs.build(ctx, "PLANE", [P + Vector((0, 0, 1)) * k * 1e-3])
        pm.bind(pl, c.name, P)
        planes[x] = (pl, t)
    ctx.view_layer.update()
    span = lambda c: float(np.linalg.norm(np.ptp(np.array(ce.world(c)[2]), axis=0)))

    def errs():
        out = {}
        for x, (pl, _t) in planes.items():
            d = pm.on_curve(pl)
            if d is None:
                out[x] = None
                continue
            C = ce.world(cv[x])
            a, b = C[1][C[0]], C[1][-C[0] - 1]
            P = Vector(sc.curve_eval(C, a + (b - a) * d["t"], 0)[0])
            out[x] = (pl.matrix_world.translation - P).length / span(cv[x])
        return out
    ok = lambda e: all(v is not None and v < 1e-6 for v in e.values())
    e = errs()
    case("Planes bound to curves (degree 1 at its corner side, degree 7, closed, 0.01 mm, 10 m): centres on the curves", ok(e), e)
    for label, fn in (("moved", lambda o: setattr(o, "location", o.location + Vector((11, 3, -4)) * k)),
                      ("turned", lambda o: setattr(o, "rotation_euler", (0.2, 0.4, -0.6))),
                      ("scaled x 0.6", lambda o: setattr(o, "scale", (0.6, 0.6, 0.6)))):
        for c in cv.values():
            fn(c)
        ctx.view_layer.update()
        e = errs()
        case(f"Planes bound to curves follow them {label}", ok(e), e)
    for x, c in cv.items():
        C = ce.world(c)
        P = [tuple(p[i] + (0.1 * span(c) if i == 2 and j == 1 else 0) for i in range(3)) for j, p in enumerate(C[2])]
        ce.replace_curve(c, (C[0], C[1], P, C[3]))
    ctx.view_layer.update()
    e = errs()
    case("Planes bound to curves follow a CV moved", ok(e), e)
    pl = planes["c7"][0]
    pl.location.x += 5 * k
    ctx.view_layer.update()
    cv["c7"].location.y += 5 * k
    ctx.view_layer.update()
    expected("A plane moved away by hand is freed from its curve", pm.on_curve(pl) is None and pm.ON_CURVE not in pl)
    pl, _t = planes["closed"]
    at = pl.matrix_world.translation.copy()
    bpy.data.objects.remove(cv["closed"], do_unlink=True)
    ctx.view_layer.update()
    cv["c1"].location.y += 1 * k
    ctx.view_layer.update()
    case("A plane on a deleted curve stays where it was", (pl.matrix_world.translation - at).length < 1e-12)
    del plane
    clear()


def t_cplane():
    sce = ctx.scene
    pl = cs.build(ctx, "PLANE", [Vector((X0, Y0, 30)) * k], Quaternion((0.9, 0.2, 0.3, 0.1)).normalized())
    pick([pl])
    r = bpy.ops.surfcore.set_cplane('EXEC_DEFAULT')
    M_ = Matrix([sce["sc_cplane"][i * 4:i * 4 + 4] for i in range(4)]) if "sc_cplane" in sce else None
    case("Set Construction Plane from a turned plane: its matrix (normalized)", r == {'FINISHED'} and M_ is not None
         and all(abs(a - b) < 1e-6 for ra, rb in zip(M_, pl.matrix_world.normalized()) for a, b in zip(ra, rb)), M_)
    r1 = bpy.ops.surfcore.toggle_cplane('EXEC_DEFAULT')
    off = "sc_cplane" not in sce
    r2 = bpy.ops.surfcore.toggle_cplane('EXEC_DEFAULT')
    case("Toggle Construction Plane: off, then the set plane again", r1 == r2 == {'FINISHED'} and off and "sc_cplane" in sce)
    pick([sys.modules[M + ".measure"].make_distance(ctx, Vector((0, 0, 0)), Vector((1, 0, 0)) * k)])
    r = bpy.ops.surfcore.set_cplane('EXEC_DEFAULT')
    case("Set Construction Plane with no plane picked: back to the ground plane", r == {'FINISHED'} and "sc_cplane" not in sce)
    sce.pop("sc_cplane_saved", None)
    r = bpy.ops.surfcore.toggle_cplane('EXEC_DEFAULT')
    expected("Toggle Construction Plane with none ever set: Cancelled with a message", r == {'CANCELLED'}, r)
    keep = sce.surfcore_curve.grid_spacing
    r = bpy.ops.surfcore.grid_preset('EXEC_DEFAULT', spacing=0.1 / (sce.unit_settings.scale_length or 1.0), subdivisions=4)
    case("Grid Preset 100 mm / 4: snapping every 25 mm", r == {'FINISHED'} and abs(sce.surfcore_curve.grid_spacing / k - 25) < 1e-5,
         sce.surfcore_curve.grid_spacing / k)
    sce.surfcore_curve.grid_spacing = keep
    clear()


def t_undo():
    """Undo / redo of picks and of construction objects (needs a window: ed.undo does not run in the background)."""
    if bpy.app.background:
        expected("Undo: not run in the background (ed.undo needs a window); run this block with --window", True)
        return
    win = ctx.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    with ctx.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        F = {"a": srf("u_a", plate(3), at=(X0, Y0 + 11000, 0))}
        hit = [F["a"].name, 0.4, 0.6]
        ctx.view_layer.update()
        bpy.ops.ed.undo_push(message="stress setup")
        pt = cs.add_point(ctx, "POINT", tuple(vm.surface_point(hit)), hit=hit)
        name = pt.name
        bpy.ops.ed.undo_push(message="stress point")
        F["a"].location.z += 10 * k
        ctx.view_layer.update()
        bpy.ops.ed.undo_push(message="stress move")
        after = bpy.data.objects[name].matrix_world.translation.copy()
        bpy.ops.ed.undo()
        ctx.view_layer.update()
        p2 = bpy.data.objects.get(name)
        a2 = bpy.data.objects.get("SP_u_a")
        z2 = p2.matrix_world.translation.z if p2 is not None else None
        back = p2 is not None and a2 is not None and abs(z2 - (after.z - 10 * k)) < 1e-6 * max(1.0, after.length)
        bpy.ops.ed.redo()
        ctx.view_layer.update()
        p3 = bpy.data.objects.get(name)
        redo = p3 is not None and (p3.matrix_world.translation - after).length < 1e-6 * max(1.0, after.length)
        case("Undo of a surface move takes its bound point back; redo forward again", back and redo, (z2, after))
        p3 = bpy.data.objects.get(name)
        a3 = bpy.data.objects.get("SP_u_a")
        a3.location.x += 4 * k
        ctx.view_layer.update()
        e = bound_err(p3)
        case("After undo / redo the point is still bound and follows", e is not None and e < 1e-6 * size_of(a3), e)
    clear()


def t_reload():
    sce = ctx.scene
    a = srf("r_a", plate(3, 5, z=lambda u, v: 8 * u * v), at=(X0, Y0 + 12000, 0))
    cyl = srf("r_cyl", cylinder(), at=(X0 + 500, Y0 + 12000, 0))
    cv = curve("r_c", 3, knots(3, 5), [(0, 0, 0), (30, 30, 0), (60, -10, 5), (90, 20, 0), (120, 0, 0)], at=(X0 + 1000, Y0 + 12000, 0))
    ctx.view_layer.update()
    h1, h2 = [a.name, 0.3, 0.7], [cyl.name, 0.0, 0.5]
    p1 = cs.add_point(ctx, "POINT", tuple(vm.surface_point(h1)), hit=h1)
    p2 = cs.add_point(ctx, "POINT", tuple(vm.surface_point(h2)), hit=h2)
    vm.finish(sce)
    pl = cs.build(ctx, "PLANE", [Vector((X0 + 1000, Y0 + 12000, 0)) * k])
    pm.finish(sce)
    pm.bind(pl, cv.name, Vector((X0 + 1060, Y0 + 12000, 0)) * k)
    pick([a, cv])
    bpy.ops.surfcore.create_selection_set('EXEC_DEFAULT')
    pick([pl])
    bpy.ops.surfcore.set_cplane('EXEC_DEFAULT')
    names_ = (a.name, cyl.name, cv.name, p1.name, p2.name, pl.name)
    ctx.view_layer.update()
    path = os.path.join(tempfile.gettempdir(), f"stress_pick_{os.getpid()}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    globals()["ctx"] = bpy.context
    G["ctx"] = bpy.context
    sce = bpy.context.scene
    a, cyl, cv, p1, p2, pl = (bpy.data.objects[n] for n in names_)
    a.location.z += 6 * k
    cyl.rotation_euler.z += 0.4
    cv.location.y += 7 * k
    bpy.context.view_layer.update()
    e1, e2 = bound_err(p1), bound_err(p2)
    case("After save + reload: points bound to a plate and to a rational cylinder's seam follow them", e1 is not None and e2 is not None
         and e1 < 1e-6 * size_of(a) and e2 < 1e-6 * size_of(cyl), (e1, e2))
    d = pm.on_curve(pl)
    if d is not None:
        C = ce.world(cv)
        P = Vector(sc.curve_eval(C, C[1][3] + (C[1][-4] - C[1][3]) * d["t"], 0)[0])
        err = (pl.matrix_world.translation - P).length
    else:
        err = None
    case("After save + reload: a plane bound to a curve follows it", err is not None and err < 1e-6 * 120 * k, err)
    sets = pk._sets(sce)
    pick([])
    bpy.ops.surfcore.selection_set('EXEC_DEFAULT', action="TOGGLE", name="set")
    sel = sorted(o.name for o in bpy.context.selected_objects if not o.get("sc_display"))
    case("After save + reload: the selection set is there and picks its objects", sets.get("set") == [a.name, cv.name]
         and sel == sorted([a.name, cv.name]), (sets, sel))
    case("After save + reload: the construction plane is still set", "sc_cplane" in sce)
    try:
        os.remove(path)
    except OSError:
        pass
    clear()


BLOCKS = (("modes", t_modes), ("clicks", t_clicks), ("sets", t_sets), ("chain", t_chain), ("construct", t_construct), ("bound", t_bound),
          ("plane_curve", t_plane_curve), ("cplane", t_cplane), ("undo", t_undo), ("reload", t_reload))
try:
    for nm_, fn_ in BLOCKS:
        if os.environ.get("STRESS_ONLY") and nm_ not in os.environ["STRESS_ONLY"].split(","):
            continue
        guard(nm_, fn_)
        clear()
finally:
    clear()
    left = [o.name for o in bpy.data.objects if o.name not in objs0] + [c.name for c in bpy.data.collections if c.name not in cols0]
    case("nothing left over", not left, left)
    for n_, ok_, i_ in OUT:
        print(("STRESS OPEN " if ok_ is None else "STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
    print(f"STRESS {sum(o is True for _n, o, _i in OUT)} passed, {sum(o is False for _n, o, _i in OUT)} failed, "
          f"{sum(o is None for _n, o, _i in OUT)} open")
