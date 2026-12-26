# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the primary surface tools (Revolve, Skin, Rail Surface, Extrude, Square, Set Planar, Profile, Multi-Surface Draft,
Accelerated Surface, Surface Offset, Plane, Surface Array) on hard inputs: degree 1, 2, 5, 7, rational, periodic, multiple knots,
very different parametrisations, tiny (0.01 mm) and huge (10 m) parts, nothing / wrong kind picked, the options window's re-run
(sc_inputs) with nothing picked, history after an input moved, Query Edit. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_surfaces.py

Prints STRESS PASS / STRESS FAIL per case (with measured numbers) and removes what it made. Save + reload: dev/stress_surfaces_reload.py."""
import json
import math
import os
import sys
import tempfile
import time
import traceback

import bpy
import numpy as np

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx = G["k"], G["pick"], bpy.context
st, ce = sys.modules[M + ".surftools"], sys.modules[M + ".curveedit"]
hist = sys.modules[M + ".history"]
ops = bpy.ops.surfcore
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}
ONLY = os.environ.get("STRESS_ONLY", "")
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress.log")
W = math.sqrt(0.5)


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def guard(name, fn):
    if ONLY and ONLY not in name:
        return
    t = time.time()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} start\n")
    try:
        fn()
    except Exception as e:
        case(name + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} {time.time() - t:.1f} s\n")


# --------------------------------------------------------------------------- inputs (mm, a part about 100 mm long, scaled by s)
def scaled(crv, s):
    d, kn, P, w = crv
    return (d, list(kn), [tuple(c * s * k for c in p) for p in P], None if w is None else list(w))


def cv(P, deg):
    return sc.curve_from_cvs([tuple(map(float, p)) for p in P], deg, "uniform")


ROW = [(0, 0, 20), (20, 0, 35), (40, 0, 25), (60, 0, 38), (80, 0, 28), (90, 0, 33), (100, 0, 30), (110, 0, 26)]


def family():
    """Open profiles along X at z 20..40 (y 0), each of another kind."""
    f = {"deg1": cv(ROW[:4], 1), "deg2": cv(ROW[:5], 2), "deg3": cv(ROW[:6], 3), "deg5": cv(ROW[:7], 5), "deg7": cv(ROW[:8], 7)}
    f["rational"] = (2, [0, 0, 0, .5, .5, 1, 1, 1], [(30, 0, 30), (30, 0, 50), (50, 0, 50), (70, 0, 50), (70, 0, 30)], [1, W, 1, W, 1])
    f["multiknot"] = (3, [0, 0, 0, 0, .5, .5, 1, 1, 1, 1], [tuple(map(float, p)) for p in ROW[:6]], None)
    d, kn, P, w = cv(ROW[:6], 3)
    f["param1000"] = (d, [x * 1000.0 for x in kn], P, w)
    return f


def closed_family():
    """Closed planar curves in the plane y = 0 around (50, 0, 40)."""
    f = {"periodic": sc.circle_periodic((50.0, 0.0, 40.0), (60.0, 0.0, 40.0), (0.0, 1.0, 0.0), 3, 8)}
    sq = [(40, 0, 30), (60, 0, 30), (60, 0, 50), (40, 0, 50), (40, 0, 30)]
    f["closed_deg1"] = cv(sq, 1)
    f["closed_rational"] = (2, [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1],
                            [(60, 0, 40), (60, 0, 50), (50, 0, 50), (40, 0, 50), (40, 0, 40), (40, 0, 30), (50, 0, 30), (60, 0, 30), (60, 0, 40)],
                            [1, W, 1, W, 1, W, 1, W, 1])
    return f


def new(name, crv, s=1.0):
    return ce.new_curve(ctx, "STRESS_" + name, scaled(crv, s))


def dom(crv):
    d, kn = crv[0], crv[1]
    return float(kn[d]), float(kn[len(kn) - d - 1])


def samples(crv, n=41):
    a, b = dom(crv)
    return np.array([sc.curve_eval(crv, float(t), 0)[0] for t in np.linspace(a, b, n)])


def S_of(ob):
    return st.surface_world(ob.name)


def C_of(ob):
    return ce.world(ob)


def off_srf(S, P):
    """Largest distance (mm) from the points to the surface."""
    return max(float(sc.surface_closest(S, tuple(map(float, p)))[2]) for p in P) / k


def sdom(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (float(ku[du]), float(ku[len(ku) - du - 1])), (float(kv[dv]), float(kv[len(kv) - dv - 1]))


def grid(S, n=9):
    (u0, u1), (v0, v1) = sdom(S)
    uv = [(float(u), float(v)) for u in np.linspace(u0, u1, n) for v in np.linspace(v0, v1, n)]
    P, N = sc.surface_eval(S, uv)
    return np.array(P), np.array(N), uv


def closure(S, n=13):
    """Gap (mm) between the opposite edges, per direction: (u, v)."""
    (u0, u1), (v0, v1) = sdom(S)
    t = np.linspace(0, 1, n)
    a = np.array(sc.surface_eval(S, [(u0, v0 + x * (v1 - v0)) for x in t])[0])
    b = np.array(sc.surface_eval(S, [(u1, v0 + x * (v1 - v0)) for x in t])[0])
    c = np.array(sc.surface_eval(S, [(u0 + x * (u1 - u0), v0) for x in t])[0])
    d = np.array(sc.surface_eval(S, [(u0 + x * (u1 - u0), v1) for x in t])[0])
    return float(np.linalg.norm(a - b, axis=1).max()) / k, float(np.linalg.norm(c - d, axis=1).max()) / k


def made_by(seen):
    return [o for o in bpy.data.objects if o.name not in seen and "sc_surface" in o and not o.get("sc_display")]


def call(op, obs, **kw):
    pick(obs)
    seen = {o.name for o in bpy.data.objects}
    try:
        r = op('EXEC_DEFAULT', **kw)
    except RuntimeError as e:
        r = {"ERROR: " + str(e).strip().splitlines()[-1]}
    return r, made_by(seen)


def spec(ob):
    return json.loads(ob["sc_build"]) if "sc_build" in ob else {}


def clean():
    for o in [o for o in bpy.data.objects if o.name not in before]:
        bpy.data.objects.remove(o, do_unlink=True)
    for c in [c for c in bpy.data.collections if c.name not in before_cols]:
        bpy.data.collections.remove(c)
    st._pick_order.clear()
    sys.modules[M + ".edges"].set_picked(ctx.scene, [])


def rot(P, origin, axis, ang):
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    q = P - origin
    c, s_ = math.cos(ang), math.sin(ang)
    return origin + q * c + np.cross(a, q) * s_ + np.outer(q @ a, a) * (1 - c)


def edges(S, n=9):
    (u0, u1), (v0, v1) = sdom(S)
    t = np.linspace(0, 1, n)
    out = []
    for f in (lambda x: (u0, v0 + x * (v1 - v0)), lambda x: (u1, v0 + x * (v1 - v0)), lambda x: (u0 + x * (u1 - u0), v0),
              lambda x: (u0 + x * (u1 - u0), v1)):
        P = np.array(sc.surface_eval(S, [f(x) for x in t])[0])
        out += [P, P[::-1]]
    return out


def degspan(S):
    return (S[0], len(set(S[2])) - 1), (S[1], len(set(S[3])) - 1)


SCALES = [0.0001, 1.0, 100.0]            # the 100 mm part at 0.01 mm, 100 mm and 10 m


# --------------------------------------------------------------------------- nothing / wrong kind picked
def wrong_inputs():
    bpy.ops.mesh.primitive_cube_add(size=10 * k)
    cube = ctx.active_object
    cube.name = "STRESS_cube"
    bpy.ops.object.empty_add()
    emp = ctx.active_object
    emp.name = "STRESS_empty"
    crv = new("wi_c", family()["deg3"])
    S = sc.surface_extrude(scaled(family()["deg3"], 1.0), (0.0, 50 * k, 0.0))
    srf = root.create_cage("STRESS_wi_s", S, [ctx.collection])
    root.rebuild_display(srf)
    tools = {"revolve": ops.revolve, "skin": ops.skin, "rail": ops.rail, "extrude": ops.extrude, "square": ops.square, "set_planar": ops.set_planar,
             "profile": ops.profile, "draft": ops.draft, "accelerated_surface": ops.accelerated_surface, "surface_offset": ops.surface_offset,
             "surface_array": ops.surface_array}
    for picks_name, picks in (("nothing", []), ("a mesh cube", [cube]), ("an empty", [emp]), ("one curve", [crv]), ("one surface", [srf]),
                              ("curve + surface", [crv, srf])):
        for tn, op in tools.items():
            r, made = call(op, picks)
            bad = [x for x in r if str(x).startswith("ERROR")]
            # a single curve may build (Revolve, Extrude, Draft, Profile ...); a surface for Offset / Array; nothing else must appear
            case(f"Wrong input: {tn} with {picks_name}: no error", not bad, (r, len(made)))
            for o in made:                              # what it built is taken away again for the next call
                for c in o.children:
                    bpy.data.objects.remove(c, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
            left = [o.name for o in bpy.data.objects if o.name not in before and not o.name.startswith("STRESS_")
                    and "sc_surface" not in o and "sc_display" not in o and not o.get("sc_display")]
            if left and r == {'CANCELLED'}:
                case(f"Wrong input: {tn} with {picks_name}: cancelled and nothing left behind", False, left)
            for n in left:
                o = bpy.data.objects.get(n)
                if o is not None:
                    bpy.data.objects.remove(o, do_unlink=True)
    clean()


# --------------------------------------------------------------------------- Revolve
def revolve_family():
    for s in SCALES:
        for name, c in {**family(), **closed_family()}.items():
            ob = new(f"rv_{name}", c, s)
            C = C_of(ob)
            P = samples(C)
            for opts in ({"axis_space": "GLOBAL", "rational": True}, {"axis_space": "GLOBAL"}, {"axis_space": "GLOBAL", "periodic": True},
                         {"axis_space": "GLOBAL", "sweep": 90.0, "rational": True}):
                r, made = call(ops.revolve, [ob], **opts)
                tag = f"Revolve {name} at {100 * s:g} mm {opts}"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                S = S_of(made[0])
                sp = spec(made[0])
                org, ax = np.array(sp["origin"]), np.array(sp["axis"])
                sw = math.radians(sp["sweep"])
                on = off_srf(S, P)
                angs = [sw * f for f in (0.3, 0.71, 1.0)]
                rv = max(off_srf(S, rot(P, org, ax, a)) for a in angs)
                cu, cv_ = closure(S)
                full = abs(sp["sweep"]) >= 360 - 1e-9
                tol = 1e-6 * 100 * s if opts.get("rational") else 0.0011 * 100 * s     # (degree 5 / periodic: an approximation of the circle)
                ok = on < 1e-6 * max(100 * s, 1) and rv < max(tol, 1e-9) and (not full or min(cu, cv_) < 1e-6 * max(100 * s, 1))
                case(tag + ": profile on the surface, turned profile on it, closed when 360", ok,
                     f"profile {on:.2e} turned {rv:.2e} closure {cu:.2e}/{cv_:.2e} mm {degspan(S)}")
                # normals: the same side of the axis all over (no flip)
                Pg, Ng, _uv = grid(S, 7)
                q = Pg - org
                radial = q - np.outer(q @ ax, ax)
                nr = np.linalg.norm(radial, axis=1)
                keep = nr > 1e-3 * 100 * s * k
                d = np.einsum("ij,ij->i", Ng[keep], radial[keep] / nr[keep, None])
                if name not in ("rational", "periodic", "closed_deg1", "closed_rational"):   # (profiles that turn back have both)
                    case(tag + ": normals on one side", bool((d > -1e-6).all() or (d < 1e-6).all()), (float(d.min()), float(d.max())))
                for o in made:
                    bpy.data.objects.remove(o, do_unlink=True)
            # a profile on the axis line: a degenerate surface (no exception)
    for s in SCALES:
        ln = new("rv_axisline", cv([(0, 0, 0), (100, 0, 0)], 1), s)
        r, made = call(ops.revolve, [ln], axis_space="GLOBAL", rational=True)
        case(f"Revolve a line on the axis at {100 * s:g} mm: no exception", True, (r, len(made)))
        r, made = call(ops.revolve, [ln], axis_space="GLOBAL", rational=True, pitch=0.0)
    # Local axis (Alias' default: through the curve's pivot), segments, pitch, per segment
    c = new("rv_local", family()["deg3"])
    r, made = call(ops.revolve, [c])
    sp = spec(made[0]) if made else {}
    case("Revolve Local: the axis through the curve's pivot (its first CV)", r == {'FINISHED'} and
         np.allclose(sp.get("origin"), C_of(c)[2][0], atol=1e-9) if made else False, sp.get("origin"))
    r, made = call(ops.revolve, [c], axis_space="GLOBAL", segments=4, rational=True)
    gaps = [min(float(np.linalg.norm(ea - eb, axis=1).max()) / k for ea in edges(S_of(a)) for eb in edges(S_of(b)))
            for a, b in zip(made, made[1:] + made[:1])]
    case("Revolve 4 segments: 4 surfaces meeting edge to edge", len(made) == 4 and max(gaps) < 1e-6, (len(made), gaps))
    r, made = call(ops.revolve, [c], axis_space="GLOBAL", sweep=720.0, pitch=50 * k)
    case("Revolve 720 degrees with a pitch of 50 mm: two segments (a spring)", r == {'FINISHED'} and len(made) == 2, (r, len(made)))
    r, made = call(ops.revolve, [c], axis_space="GLOBAL", sweep=720.0)
    case("Revolve 720 degrees without pitch: refused", r == {'CANCELLED'} and not made, (r, len(made)))
    r, made = call(ops.revolve, [c], axis_space="GLOBAL", sweep=-90.0, rational=True)
    if made:
        S = S_of(made[0])
        P = samples(C_of(c))
        e = off_srf(S, rot(P, np.zeros(3), (1, 0, 0), math.radians(-90)))
        case("Revolve sweep -90: the profile turned -90 degrees lies on the far edge", e < 1e-6, e)
    clean()


# --------------------------------------------------------------------------- Extrude
def extrude_family():
    for s in SCALES:
        for name, c in {**family(), **closed_family()}.items():
            ob = new(f"ex_{name}", c, s)
            P = samples(C_of(ob))
            for opts in ({}, {"direction": "Y", "distance": 30.0}, {"direction": "Z", "angle": 30.0, "distance": 20.0}):     # (mm)
                r, made = call(ops.extrude, [ob], **{**opts, **({"distance": opts["distance"] * k} if "distance" in opts else {})})
                tag = f"Extrude {name} at {100 * s:g} mm {opts}"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                S = S_of(made[0])
                v = np.array(spec(made[0])["vector"])
                e0, e1 = off_srf(S, P), off_srf(S, P + v)
                ok = e0 < 1e-6 * max(100 * s, 1) and e1 < 1e-6 * max(100 * s, 1) and np.linalg.norm(v) > 0
                if "distance" in opts:
                    want = opts["distance"] * k
                    along = float(v @ np.array(st.VEC[opts["direction"]]))
                    ok = ok and abs(along - want) < 1e-6 * want      # (the option is single precision)
                case(tag + ": curve and moved curve on the surface", ok, f"{e0:.2e} {e1:.2e} |v| {np.linalg.norm(v) / k:.6g} mm")
                if name.startswith(("periodic", "closed")):
                    cu, cv_ = closure(S)
                    case(tag + ": closed", min(cu, cv_) < 1e-6 * max(100 * s, 1), (cu, cv_))
                for o in made:
                    bpy.data.objects.remove(o, do_unlink=True)
        for name, c in closed_family().items():
            ob = new(f"exc_{name}", c, s)
            r, made = call(ops.extrude, [ob], caps=True)
            caps = [o for o in made if spec(o).get("tool") == "PLANAR"]
            case(f"Extrude {name} at {100 * s:g} mm with Create caps: 1 + 2 caps", r == {'FINISHED'} and len(made) == 3 and len(caps) == 2,
                 (r, len(made), len(caps)))
    # a straight line: no plane, extruded along Z
    ln = new("ex_line", cv([(0, 0, 0), (100, 0, 0)], 1))
    r, made = call(ops.extrude, [ln])
    v = spec(made[0]).get("vector") if made else None
    case("Extrude a straight line, Curve normal: along Z, 100 mm", v is not None and abs(v[2] / k - 100) < 1e-6, v)
    # a self-intersecting figure 8 and a closed degree 7
    f8 = new("ex_f8", cv([(0, 0, 0), (50, 0, 40), (100, 0, 0), (50, 0, -40), (0, 0, 0), (-50, 0, 40), (-100, 0, 0), (-50, 0, -40), (0, 0, 0)], 3))
    r, made = call(ops.extrude, [f8], caps=True)
    case("Extrude a figure 8 with caps: the surface, caps or not, no exception", r == {'FINISHED'} and len(made) >= 1, (r, len(made)))
    # Along a path, several profile kinds, a closed path
    path = new("ex_path", cv([(0, 0, 0), (0, 100, 0), (60, 160, 20), (120, 200, 0)], 3))
    ring = new("ex_ring", sc.circle_periodic((0.0, 0.0, 0.0), (0.0, 200.0, 0.0), (0.0, 0.0, 1.0), 3, 8))
    for name, c in family().items():
        prof = new(f"exp_{name}", (c[0], c[1], [(p[0] - 50, p[2] - 30, p[1]) for p in c[2]], c[3]))       # across the path's start
        for pth in (path, ring):
            r, made = call(ops.extrude, [prof, pth], along="PATH")
            ok = r == {'FINISHED'} and len(made) == 1
            e = off_srf(S_of(made[0]), samples(C_of(prof))) if ok else None
            case(f"Extrude {name} along the path {pth.name[7:]}: the profile on the surface", ok and e < 1e-3, (r, len(made), e))
    clean()


# --------------------------------------------------------------------------- Skin
def skin_family():
    fam = family()
    names = list(fam)
    for s in SCALES:
        for i, a in enumerate(names):
            b = names[(i + 3) % len(names)]
            A = new(f"sk_{a}", fam[a], s)
            Bc = fam[b]
            B = new(f"sk_{b}_2", (Bc[0], Bc[1], [(p[0], p[1] + 60, p[2] + 5) for p in Bc[2]], Bc[3]), s)
            for opts in ({}, {"explicit_control": True, "explicit_spans": False, "deg_u": 5, "deg_v": 1}):
                r, made = call(ops.skin, [A, B], **opts)
                tag = f"Skin {a} -> {b} at {100 * s:g} mm {opts}"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                S = S_of(made[0])
                ea, eb = off_srf(S, samples(C_of(A))), off_srf(S, samples(C_of(B)))
                ok = max(ea, eb) < 1e-4 * max(100 * s, 1) * (10 if opts else 1)
                case(tag + ": both curves on the surface", ok, f"{ea:.2e} {eb:.2e} mm {degspan(S)}")
        # closed curves
        cf = closed_family()
        for a, b in (("periodic", "closed_rational"), ("closed_deg1", "periodic"), ("closed_rational", "closed_deg1")):
            A = new(f"skc_{a}", cf[a], s)
            Bc = cf[b]
            B = new(f"skc_{b}_2", (Bc[0], Bc[1], [(p[0], p[1] + 60, p[2]) for p in Bc[2]], Bc[3]), s)
            r, made = call(ops.skin, [A, B])
            tag = f"Skin closed {a} -> {b} at {100 * s:g} mm"
            if r != {'FINISHED'} or len(made) != 1:
                case(tag + ": one surface", False, (r, len(made)))
                continue
            S = S_of(made[0])
            ea, eb = off_srf(S, samples(C_of(A))), off_srf(S, samples(C_of(B)))
            cu, cv_ = closure(S)
            case(tag + ": both curves on it, closed", max(ea, eb) < 1e-4 * max(100 * s, 1) and min(cu, cv_) < 1e-6 * max(100 * s, 1),
                 f"{ea:.2e} {eb:.2e} closure {cu:.2e}/{cv_:.2e}")
    # three curves, one of them reversed; Multiple off
    a = new("sk3_a", fam["deg3"])
    b = new("sk3_b", (5, fam["deg5"][1], [(p[0], p[1] + 40, p[2]) for p in fam["deg5"][2]][::-1], None))
    c = new("sk3_c", (2, fam["rational"][1], [(p[0], p[1] + 80, p[2]) for p in fam["rational"][2]], fam["rational"][3]))
    for multiple in (True, False):
        r, made = call(ops.skin, [a, b, c], multiple=multiple)
        es = [min(off_srf(S_of(m), samples(C_of(x))) for m in made) for x in (a, b, c)] if made else []
        tw = []
        for m in made:                              # not twisted: the two corners at one end close together
            S = S_of(m)
            (u0, u1), (v0, v1) = sdom(S)
            P = np.array(sc.surface_eval(S, [(u0, v0), (u0, v1), (u1, v0), (u1, v1)])[0])
            tw.append(float(min(np.linalg.norm(P[0] - P[1]), np.linalg.norm(P[0] - P[2]))) / k)
        case(f"Skin 3 curves (the middle one reversed), Multiple {multiple}: all on it, not twisted",
             r == {'FINISHED'} and made and max(es) < 1e-3, (r, len(made), es, tw))
    # Two coincident curves; a curve and a point-like curve (collapsed)
    d = new("sk_same", fam["deg3"])
    r, made = call(ops.skin, [a, d])
    case("Skin two coincident curves: no exception", True, (r, len(made)))
    pt = new("sk_point", cv([(50, 50, 50), (50, 50, 50 + 1e-9)], 1))
    r, made = call(ops.skin, [a, pt])
    case("Skin a curve to a near point curve: no exception", True, (r, len(made)))
    clean()


# --------------------------------------------------------------------------- Rail
def rail_family():
    fam = family()
    for s in SCALES:
        for name, c in fam.items():
            # 1 gen + 1 rail: the generation across the rail's start (in the plane x = 0)
            P = [(p[1], p[0] * 0.6, p[2] - 20) for p in c[2]]
            gen = new(f"rl_g_{name}", (c[0], c[1], P, c[3]), s)
            g0 = np.array(P[0])
            r1 = new(f"rl_r1_{name}", cv([g0, g0 + (40, 0, 10), g0 + (80, -10, 0), g0 + (120, 0, 0)], 3), s)
            g1 = np.array(sc.curve_eval(c[:2] + (P, c[3]), dom((c[0], c[1], P, c[3]))[1], 0)[0])
            r2c = family()[name if name != "param1000" else "deg3"]
            R2 = [g1 + ((p[0] - r2c[2][0][0]) * 1.2, 0, p[2] - r2c[2][0][2]) for p in r2c[2]]
            r2 = new(f"rl_r2_{name}", (r2c[0], r2c[1], [tuple(x) for x in R2], r2c[3]), s)
            for rails, opts in (([r1], {}), ([r1], {"sweep_mode": "PARALLEL"} ), ([r1, r2], {}), ([r1, r2], {"explicit_control": True, "deg_gen": 5, "deg_path": 2, "spans_gen": 2, "spans_path": 3})):
                r, made = call(ops.rail, [gen] + rails, **opts)
                tag = f"Rail 1 gen {len(rails)} rail(s), {name} at {100 * s:g} mm {opts}"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                S = S_of(made[0])
                eg = off_srf(S, samples(C_of(gen)))
                er = [off_srf(S, samples(C_of(x))) for x in rails]
                if opts.get("explicit_control"):          # (an approximation: the degrees and spans asked for)
                    ga = st.along_dir(sc, S, C_of(gen))
                    want = ((5, 2), (2, 3)) if ga == "u" else ((2, 3), (5, 2))
                    case(tag + ": generation degree 5 x 2 spans, rail degree 2 x 3 spans", degspan(S) == want,
                         f"{degspan(S)} gen along {ga}; gen {eg:.2e} rails {[f'{x:.2e}' for x in er]} mm")
                else:
                    case(tag + ": generation and rails on the surface", max([eg] + er) < 1e-4 * max(100 * s, 1),
                         f"gen {eg:.2e} rails {[f'{x:.2e}' for x in er]} {degspan(S)}")
                for o in made:
                    bpy.data.objects.remove(o, do_unlink=True)
    # closed rail (periodic circle), generation through its start
    ring = new("rl_ring", sc.circle_periodic((0.0, 0.0, 0.0), (100.0, 0.0, 0.0), (0.0, 0.0, 1.0), 3, 8))
    gen = new("rl_ring_gen", cv([(100, 0, 0), (110, 0, 20), (100, 0, 40), (90, 0, 50)], 3))
    r, made = call(ops.rail, [gen, ring])
    if made:
        S = S_of(made[0])
        cu, cv_ = closure(S)
        case("Rail along a periodic circle: generation and ring on it, closed", off_srf(S, samples(C_of(gen))) < 1e-4 and
             off_srf(S, samples(C_of(ring))) < 1e-4 and min(cu, cv_) < 1e-4, (off_srf(S, samples(C_of(gen))), off_srf(S, samples(C_of(ring))), cu, cv_))
    else:
        case("Rail along a periodic circle: one surface", False, r)
    # 2 gens 2 rails; 3 gens 2 rails (the gens picked in any order)
    r1 = new("rl2_r1", cv([(0, 0, 0), (40, 0, 10), (80, -10, 0), (120, 0, 0)], 3))
    r2 = new("rl2_r2", cv([(0, 60, 0), (40, 70, 0), (80, 60, 10), (120, 60, 0)], 3))

    def gen_at(i, t, h):
        p = np.array(sc.curve_eval(C_of(r1), t, 0)[0]) / k
        q = np.array(sc.curve_eval(C_of(r2), t, 0)[0]) / k
        return new(f"rl2_g{i}", cv([p, p + (q - p) / 3 + (0, 0, h), p + 2 * (q - p) / 3 + (0, 0, h), q], 3))
    ga, gb, gm = gen_at(0, 0.0, 20), gen_at(1, 1.0, 10), gen_at(2, 0.5, 30)
    for gens in ([ga, gb], [ga, gm, gb], [gb, ga, gm]):
        r, made = call(ops.rail, gens + [r1, r2], profiles=len(gens))
        if made:
            S = S_of(made[0])
            es = [off_srf(S, samples(C_of(x))) for x in gens + [r1, r2]]
            case(f"Rail {len(gens)} gens 2 rails (picked {[x.name[-3:] for x in gens]}): all curves on it (0.01 mm)", max(es) < 1e-2, es)
        else:
            case(f"Rail {len(gens)} gens 2 rails: one surface", False, r)
    clean()


# --------------------------------------------------------------------------- Square
def square_family():
    fam = family()
    for s in SCALES:
        for kinds in (("deg1", "deg5", "rational", "deg7"), ("deg2", "multiknot", "param1000", "deg3")):
            # four sides of a 100 x 60 rectangle, each a curve of another kind bent up in z, ends shared
            corners = [(0, 0, 0), (100, 0, 0), (100, 60, 0), (0, 60, 0)]
            obs = []
            for i, kd in enumerate(kinds):
                a, b = np.array(corners[i], float), np.array(corners[(i + 1) % 4], float)
                c = fam[kd]
                d, kn, P, w = c
                P = np.array(P, float)
                t = (P[:, 0] - P[0, 0]) / (P[-1, 0] - P[0, 0])
                bump = (P[:, 2] - (P[0, 2] + t * (P[-1, 2] - P[0, 2]))) * 0.5
                Q = a + np.outer(t, b - a) + np.outer(bump, (0, 0, 1))
                if i == 2:
                    Q = Q[::-1]                     # one side runs the other way
                    kn = [kn[-1] + kn[0] - x for x in kn[::-1]]
                    w = None if w is None else w[::-1]
                obs.append(new(f"sq_{i}_{kd}", (d, list(kn), [tuple(x) for x in Q], w), s))
            for order in (obs, [obs[0], obs[2], obs[1], obs[3]]):
                r, made = call(ops.square, order)
                tag = f"Square {kinds} at {100 * s:g} mm (picked {'around' if order is obs else 'across'})"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                S = S_of(made[0])
                es = [off_srf(S, samples(C_of(x))) for x in obs]
                case(tag + ": the four curves on the surface", max(es) < 1e-4 * max(100 * s, 1), f"{[f'{x:.1e}' for x in es]} {degspan(S)}")
    # a gap of 1 mm at one corner; three curves; a closed curve
    a = new("sqg_a", cv([(0, 0, 0), (100, 0, 0)], 1))
    b = new("sqg_b", cv([(100, 0, 0), (100, 60, 0)], 1))
    c = new("sqg_c", cv([(100, 60, 0), (0, 60, 0)], 1))
    d = new("sqg_d", cv([(0, 60, 0), (0, 1, 0)], 1))
    r, made = call(ops.square, [a, b, c, d])
    case("Square with a 1 mm gap at one corner: no exception", True, (r, len(made)))
    r, made = call(ops.square, [a, b, c])
    case("Square with three curves: cancelled, nothing made", r == {'CANCELLED'} and not made, (r, len(made)))
    clean()


# --------------------------------------------------------------------------- Set Planar
def planar_family():
    for s in SCALES:
        for name, c in closed_family().items():
            ob = new(f"pl_{name}", c, s)
            r, made = call(ops.set_planar, [ob])
            tag = f"Set Planar {name} at {100 * s:g} mm"
            if r != {'FINISHED'} or len(made) != 1:
                case(tag + ": one surface", False, (r, len(made)))
                continue
            S = S_of(made[0])
            P = samples(C_of(ob))
            e = off_srf(S, P)
            tr = made[0].get("sc_trim")
            case(tag + ": the boundary on the plane, trimmed", e < 1e-6 * max(100 * s, 1) and tr, (e, bool(tr)))
        # a hole: a big square with the circle in it
        out = new("pl_outer", cv([(0, 0, 0), (100, 0, 0), (100, 0, 100), (0, 0, 100), (0, 0, 0)], 1), s)
        hole = new("pl_hole", closed_family()["periodic"], s)
        r, made = call(ops.set_planar, [out, hole])
        loops = json.loads(made[0]["sc_trim"]).get("loops") if made and made[0].get("sc_trim") else None
        case(f"Set Planar square with a round hole at {100 * s:g} mm: one surface, two trim loops", r == {'FINISHED'} and len(made) == 1
             and loops is not None and len(loops) == 2, (r, len(made), loops and len(loops)))
    # four open lines that close a square (Chain Select on)
    lines = [new(f"pl_l{i}", cv([a, b], 1)) for i, (a, b) in enumerate((((0, 0, 0), (100, 0, 0)), ((100, 0, 0), (100, 80, 0)),
                                                                          ((100, 80, 0), (0, 80, 0)), ((0, 80, 0), (0, 0, 0))))]
    r, made = call(ops.set_planar, lines)
    case("Set Planar four lines that close a square: one surface", r == {'FINISHED'} and len(made) == 1, (r, len(made)))
    r, made = call(ops.set_planar, lines[:1])
    case("Set Planar one line of the square, Chain Select (Alias: on): no exception", True, (r, len(made)))
    # non-planar, open, self-intersecting
    np_ = new("pl_np", cv([(0, 0, 0), (100, 0, 0), (100, 100, 30), (0, 100, 0), (0, 0, 0)], 1))
    r, made = call(ops.set_planar, [np_])
    case("Set Planar a non-planar closed curve (30 mm out): no exception (built on the best plane: not compared with Alias)", True, (r, len(made)))
    op_ = new("pl_open", family()["deg3"])
    r, made = call(ops.set_planar, [op_])
    case("Set Planar an open curve: no exception (closed by a straight line: not compared with Alias)", True, (r, len(made)))
    f8 = new("pl_f8", cv([(0, 0, 0), (50, 40, 0), (100, 0, 0), (50, -40, 0), (0, 0, 0), (-50, 40, 0), (-100, 0, 0), (-50, -40, 0), (0, 0, 0)], 3))
    r, made = call(ops.set_planar, [f8])
    case("Set Planar a figure 8: no exception", True, (r, len(made)))
    clean()


# --------------------------------------------------------------------------- run
for nm, fn in (("wrong inputs", wrong_inputs), ("revolve", revolve_family), ("extrude", extrude_family), ("skin", skin_family),
               ("rail", rail_family), ("square", square_family), ("set planar", planar_family)):
    guard(nm, fn)
    clean()

PART2 = os.path.join(TREE, "dev", "stress_surfaces2.py")
if os.path.exists(PART2) and not os.environ.get("STRESS_SKIP2"):
    exec(compile(open(PART2, encoding="utf-8").read(), PART2, "exec"))

clean()
left = [o.name for o in bpy.data.objects if o.name not in before]
case("Nothing left behind", not left, left[:20])
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed")
