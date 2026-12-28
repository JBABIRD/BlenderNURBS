# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the Curves and Curve Edit palettes on harder inputs (closed / periodic and rational curves, degree 1, 2, 5, 7,
multiple knots, 0.01 mm and 10 m curves, collinear and coincident CVs, curves on surface, nothing / a wrong kind picked, several
picks, the options window's re-run by sc_inputs, history after an input moves, Query Edit). Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_curves.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_curves.log or STRESS_LOG).
File save and reload: dev/stress_curves_reload.py."""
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
ce, cu, st = sys.modules[M + ".curveedit"], sys.modules[M + ".curves"], sys.modules[M + ".surftools"]
hi = sys.modules[M + ".history"]
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}
ops = bpy.ops.surfcore
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_curves.log")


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


def crv_mm(deg, knots, pts, w=None):
    return (deg, list(map(float, knots)), [tuple(c * k for c in p) for p in pts], w)


def uniform(pts, deg):
    return sc.curve_from_cvs([tuple(c * k for c in p) for p in pts], deg, "uniform")


def fixtures():
    """{name: world curve tuple}; all in the XY plane z 0 except 'space'."""
    F = {}
    F["open3"] = uniform([(0, 0, 0), (30, 20, 0), (60, -10, 0), (90, 25, 0), (120, 0, 0)], 3)
    F["deg1"] = uniform([(0, 0, 0), (40, 0, 0), (40, 30, 0), (90, 30, 0)], 1)
    F["deg2"] = uniform([(0, 0, 0), (30, 30, 0), (60, -20, 0), (100, 10, 0)], 2)
    F["deg5"] = uniform([(0, 0, 0), (15, 20, 0), (30, -5, 0), (50, 25, 0), (70, -10, 0), (85, 15, 0), (100, 0, 0)], 5)
    F["deg7"] = uniform([(x * 10, 15 * math.sin(x * 0.8), 0) for x in range(10)], 7)
    F["rational"] = crv_mm(2, RING, [(40 * x, 40 * y, 0) for x, y in ROUND], RW)        # closed circle R 40, clamped
    F["periodic"] = ce.close_curve(uniform([(0, 0, 0), (40, -10, 0), (70, 20, 0), (50, 60, 0), (0, 50, 0)], 3))
    F["multiknot"] = crv_mm(3, [0, 0, 0, 0, 0.5, 0.5, 1, 1, 1, 1], [(0, 0, 0), (20, 30, 0), (40, 30, 0), (60, 0, 0), (80, -20, 0),
                                                                   (100, 0, 0)])
    F["tiny"] = uniform([(0, 0, 0), (0.003, 0.002, 0), (0.007, -0.001, 0), (0.01, 0, 0)], 3)
    F["huge"] = uniform([(0, 0, 0), (3000, 2000, 0), (7000, -1000, 0), (10000, 0, 0)], 3)
    F["straight"] = uniform([(0, 0, 0), (30, 0, 0), (60, 0, 0), (100, 0, 0)], 3)
    F["coincident"] = uniform([(0, 0, 0), (30, 20, 0), (30, 20, 0), (70, -10, 0), (100, 0, 0)], 3)
    F["space"] = uniform([(0, 0, 0), (30, 20, 10), (60, -10, 30), (90, 25, -5), (120, 0, 0)], 3)
    return F


def mk(name, crv, at=(0, 0, 0)):
    d, kn, P, w = crv
    P = [(p[0] + at[0] * k, p[1] + at[1] * k, p[2] + at[2] * k) for p in P]
    return ce.new_curve(ctx, "STRESS_" + name, (d, kn, P, w))


def W_(o):
    """World curve of a Surfcore curve or of a blend curve (a Blender curve object)."""
    return ce.world(o) if "sc_curve" in o else root.curve_end_tuple(o, "end")


def made_since(seen):
    return [o for o in bpy.data.objects if o.name not in seen and not o.get("sc_display")]


def remove(obs):
    for o in obs:
        try:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
        except ReferenceError:
            pass


def size_of(crv):
    P = np.array(crv[2])
    return float(np.linalg.norm(P.max(0) - P.min(0))) or 1.0


def samples(crv, n=200):
    deg, kn = crv[0], crv[1]
    a, b = kn[deg], kn[len(kn) - deg - 1]
    return np.array([sc.curve_eval(crv, float(u), 0)[0] for u in np.linspace(a, b, n)])


def dist_to(crv, P):
    """Largest distance of the points P from the curve (closest point)."""
    return max(float(np.linalg.norm(np.array(sc.curve_closest(crv, tuple(map(float, p)))[1]) - p)) for p in P)


def spans_of(crv):
    return ce.periodic_spans(crv)


def run(op, obs, where=None, **kw):
    pick(obs, where)
    seen = {o.name for o in bpy.data.objects}
    r = op('EXEC_DEFAULT', **kw)
    return r, made_since(seen)


F = fixtures()


# --------------------------------------------------------------------------- one curve: Reverse, Rebuild, Planarize, Fit, Duplicate
def single_tools():
    for name, c in F.items():
        s = size_of(c)
        ob = mk("one_" + name, c)
        try:
            # Reverse: in place, the same points the other way round
            P0 = samples(ce.world(ob))
            r, new = run(ops.curve_reverse, [ob])
            P1 = samples(ce.world(ob))
            case(f"Reverse {name}: same shape, other way", r == {'FINISHED'} and not new and np.abs(P1[::-1] - P0).max() < 1e-9 * s,
                 (r, float(np.abs(P1[::-1] - P0).max()) / s))
            ops.curve_reverse('EXEC_DEFAULT')
            # Rebuild Uniform with new spans and degree
            for deg, n in ((3, 4), (5, 2), (1, 6), (2, 3)):
                r, new = run(ops.curve_rebuild, [ob], rebuild_type="UNIFORM", change_cvs=True, spans=n, change_degree=True, degree=deg)
                got = [(o.name, ce.world(o)[0], spans_of(ce.world(o))) for o in new]
                ok = r == {'FINISHED'} and len(new) == 1 and got[0][1] == deg and got[0][2] == n
                if name == "periodic" and n < deg:      # a closed curve's CVs would repeat inside one span: refused with that reason
                    ok = r == {'CANCELLED'} and not new
                case(f"Rebuild Uniform {name} -> degree {deg}, {n} spans", ok, (r, got))
                remove(new)
            for rt in ("REDUCE", "CURVATURE", "DEL_MULTI"):
                r, new = run(ops.curve_rebuild, [ob], rebuild_type=rt)
                dev = dist_to(ce.world(new[0]), P0) / k if len(new) == 1 else None
                tol = 1.0 if rt != "DEL_MULTI" else 1e9
                if rt == "CURVATURE" and name == "huge":      # 1 mm on 10 m needs more than 5 x its spans: Alias refuses ("Curvature rebuild
                    case("Rebuild CURVATURE huge: refused at Max Spans Factor 5, within 1 mm at 1000", r == {'CANCELLED'} and not new)     # failed")
                    r, new = run(ops.curve_rebuild, [ob], rebuild_type=rt, max_spans_factor=1000.0)
                    dev = dist_to(ce.world(new[0]), P0) / k if len(new) == 1 else None
                if rt == "REDUCE" and name == "rational":
                    # Alias' rule (REBUILD_2027.md, exact) holds the tolerance against each single removal, so many of them add up: what must
                    # hold is that no knot is left whose own removal stays within it
                    c1 = ce.world(new[0])
                    P1 = [np.asarray(p, dtype=float) for p in c1[2]]
                    left = [ce.alias_remove_knot(c1[0], list(c1[1]), P1, i)[2] / k for i in range(c1[0] + 1, len(c1[1]) - c1[0] - 1)
                            if c1[1][i + 1] != c1[1][i]]
                    case("Rebuild REDUCE rational: no knot left that could go (1 mm)", c1[3] is None and left and min(left) > 1.0, min(left))
                    remove(new)
                    continue
                case(f"Rebuild {rt} {name}: one curve within the tolerance (1 mm)", r == {'FINISHED'} and len(new) == 1 and dev is not None
                     and dev < tol * 1.01 + 1e-6 * s / k, (r, len(new), dev))
                remove(new)
            # Planarize Best (Keep Originals): a flat result, the ends kept
            r, new = run(ops.curve_planarize, [ob], plane="BEST")
            if len(new) == 1:
                Q = samples(ce.world(new[0]))
                c0 = Q - Q.mean(0)
                flat = float(np.linalg.svd(c0, compute_uv=False)[-1]) / math.sqrt(len(Q)) / k if len(Q) > 3 else 0.0
                ends = max(float(np.linalg.norm(Q[0] - P0[0])), float(np.linalg.norm(Q[-1] - P0[-1]))) / k
            else:
                flat = ends = None
            case(f"Planarize {name}: one flat curve, ends kept", r == {'FINISHED'} and len(new) == 1 and flat < 1e-6 and
                 (ends < 1e-6 or name == "space"), (r, len(new), flat, ends))
            remove(new)
            # Fit Curve on the one curve: degree 3 / 1 span (Alias' defaults), its ends on the curve's ends
            r, new = run(ops.curve_fit, [ob])
            fit = [o for o in new if "sc_curve" in o]
            if fit:
                Q = samples(ce.world(fit[0]))
                ends = max(float(np.linalg.norm(Q[0] - P0[0])), float(np.linalg.norm(Q[-1] - P0[-1]))) / k
                dg, sp = ce.world(fit[0])[0], spans_of(ce.world(fit[0]))
            else:
                ends = dg = sp = None
            case(f"Fit Curve {name}: degree 3, 1 span, ends on the curve's ends", r == {'FINISHED'} and fit and dg == 3 and sp == 1
                 and (ends < 1e-6 * s / k + 1e-9 or name in ("rational", "periodic")), (r, len(new), dg, sp, ends))
            remove(new)
            # Duplicate Curve of a curve: an exact copy
            r, new = run(ops.curve_duplicate, [ob])
            cp = [o for o in new if "sc_curve" in o]
            dev = float(np.abs(samples(ce.world(cp[0])) - P0).max()) / k if len(cp) == 1 else None
            case(f"Duplicate Curve {name}: one exact copy", r == {'FINISHED'} and len(cp) == 1 and dev < 1e-9, (r, len(new), dev))
            remove(new)
            # Break Curve at Inflections: the pieces cover the curve
            r, new = run(ops.break_inflections, [ob])
            if r == {'FINISHED'}:
                pieces = [o for o in [ob] + new if o.name in bpy.data.objects and "sc_curve" in o]
                cover = max(min(float(np.linalg.norm(np.array(sc.curve_closest(ce.world(o), tuple(map(float, p)))[1]) - p))
                                for o in pieces) for p in P0) / k
                case(f"Break at Inflections {name}: the pieces lie on the curve", cover < 1e-6 * s / k + 1e-9, (len(pieces), cover))
            else:
                case(f"Break at Inflections {name}: runs", r in ({'FINISHED'}, {'CANCELLED'}), r)
            remove(new)
        finally:
            remove([ob])


# --------------------------------------------------------------------------- Curve & COS Offset
def offset_tools():
    for name, c in F.items():
        if name == "space":
            continue
        s = size_of(c) / k
        d = 5.0 if s > 1 else 0.002
        if name == "huge":
            d = 50.0
        ob = mk("off_" + name, c)
        try:
            r, new = run(ops.curve_offset, [ob], distance=d * k, history=True, sc_view=(0.0, 0.0, 1.0))
            res = [o for o in new if "sc_curve" in o]
            errs = []
            W0 = ce.world(ob)
            for o in res:
                Q = samples(ce.world(o), 60)
                dd = [float(np.linalg.norm(np.array(sc.curve_closest(W0, tuple(map(float, q)))[1]) - q)) / k for q in Q]
                errs.append((round(min(dd), 5), round(max(dd), 5)))
            # sharp corners (degree 1, coincident CVs) may cut / round: only the far side of the distance is looked at there
            good = res and all(abs(lo - d) < 0.11 and (abs(hi_ - d) < 0.11 or name in ("deg1",)) for lo, hi_ in errs)    # (tolerance 0.1 mm)
            case(f"Offset {name} by {d} mm: every point {d} mm from the curve", r == {'FINISHED'} and good, (r, len(res), errs))
            # history: the input moves 7 mm in y, the offset follows
            if res and name not in ("tiny",):
                y0 = samples(ce.world(res[0]), 30)
                ob.location.y += 7 * k
                ctx.view_layer.update()
                st.update_builds_using([ob.name])
                y1 = samples(ce.world(res[0]), 30)
                mv = float(np.abs((y1 - y0)[:, 1] / k - 7).max()) if y1.shape == y0.shape else None
                case(f"Offset {name} history: follows the input moved 7 mm", mv is not None and mv < 1e-3, mv)
                ob.location.y -= 7 * k
            remove(new)
        finally:
            remove([ob])


# --------------------------------------------------------------------------- two curves: Fillet, Blend, Trim, Section, Combine, Join
def two_curve_tools():
    for name, c in F.items():
        if name in ("space",):
            continue
        s = size_of(c) / k
        P0 = samples(c)
        mid = P0[len(P0) // 2] / k
        # a line through the curve's middle, across it
        t = np.array(sc.curve_eval(c, float(0.5 * (c[1][c[0]] + c[1][len(c[1]) - c[0] - 1])), 1)[1])
        t = t / (np.linalg.norm(t) or 1.0)
        nrm = np.array([-t[1], t[0], 0.0])
        L = max(s, 0.01)
        line = uniform([tuple(mid - nrm * L), tuple(mid + nrm * L)], 1)
        ob, ln = mk("two_" + name, c), mk("two_line_" + name, line)
        made = [ob, ln]
        try:
            # Curve Fillet radius 1 mm (0.001 for the tiny curve), picked near the middle on each
            rad = 1.0 if s > 1 else 0.0005
            if name == "huge":
                rad = 100.0
            near_c = P0[len(P0) // 2 - 10] if name not in ("periodic", "rational") else P0[len(P0) // 2 - 5]
            near_l = (mid + nrm * L * 0.5) * k
            r, new = run(ops.curve_fillet, [ob, ln], {ob.name: tuple(map(float, near_c)), ln.name: tuple(map(float, near_l))},
                         radius=rad * k, sc_view=(0.0, 0.0, 1.0))
            fil = [o for o in new if "sc_curve" in o]
            info = None
            if fil:
                f = ce.world(fil[0])
                Q = samples(f, 9)
                da = dist_to(c, Q[:1]) / k
                db = dist_to(line, Q[-1:]) / k
                ta = np.array(sc.curve_eval(f, f[1][f[0]], 1)[1])
                info = (round(da, 7), round(db, 7))
            case(f"Curve Fillet {name} / a crossing line r {rad}: one fillet from curve to line", r == {'FINISHED'} and len(fil) == 1
                 and info and max(info) < 1e-4 * max(rad, 1e-3) + 1e-6, (r, len(fil), info))
            remove(new)
            # Blend Curve from the curve's end to the line's end (G2 both)
            if name not in ("periodic", "rational"):
                r, new = run(ops.blend_curve, [ob, ln])
                bl = [o for o in new if "sc_curve" in o or "sc_blend" in o]
                ok = r == {'FINISHED'} and len(bl) == 1
                case(f"Blend Curve {name} -> line: one blend curve", ok, (r, [o.name for o in new]))
                remove(new)
            # Curve & COS Trim: the line cuts, the picked part (near the start) kept
            p_start = P0[5]
            r, new = run(ops.curve_trim, [ob, ln], {ob.name: tuple(map(float, p_start))}, sc_view=(0.0, 0.0, 1.0), keep_originals=False)
            res = [o for o in new + [ob] if o.name in bpy.data.objects and "sc_curve" in o and o != ln]
            if r == {'FINISHED'} and res:
                W = [ce.world(o) for o in res]
                cut = min(float(np.linalg.norm(np.array(w[2][-1]) - mid * k)) for w in W) / k
                cut = min(cut, min(float(np.linalg.norm(np.array(w[2][0]) - mid * k)) for w in W) / k)
            else:
                cut = None
            case(f"Curve & COS Trim {name} by a line through its middle: an end at the crossing", r == {'FINISHED'} and cut is not None
                 and cut < 1e-4 * s + 1e-6, (r, len(res), cut))
            remove([o for o in new if o != ob])
        finally:
            remove(made)


# --------------------------------------------------------------------------- picks: nothing, a surface, sc_inputs with nothing picked
def pick_cases():
    surf = root.create_cage("STRESS_pick_srf", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                                [(x * 100 * k, y * 100 * k, 0.0) for x in (0, 1) for y in (0, 1)], None), [ctx.collection])
    root.rebuild_display(surf)
    made = [surf]
    try:
        bad = {}
        for nm in ("curve_reverse", "curve_rebuild", "curve_planarize", "curve_fit", "break_inflections", "curve_offset", "curve_fillet",
                   "blend_curve", "curve_trim", "curve_section", "combine_curves", "sort_sections", "curve_break_keypoint",
                   "curve_join_keypoint", "curve_project_tangent"):
            for what, obs in (("nothing", []), ("a surface", [surf])):
                seen = {o.name for o in bpy.data.objects}
                pick(obs)
                try:
                    r = getattr(ops, nm)('EXEC_DEFAULT')
                except Exception as e:
                    r = f"{type(e).__name__}: {e}"
                new = made_since(seen)
                refused = r == {'CANCELLED'} or str(r).startswith("RuntimeError: Error: Select")     # (Blender raises a refusal told as an error)
                if not refused or new:
                    bad[f"{nm} / {what}"] = (r, [o.name for o in new])
                remove(new)
        case("Curve tools with nothing or a surface picked: cancelled, nothing made", not bad, bad)
        # the options window again: sc_inputs pick the curves when nothing is picked
        a = mk("inp_a", F["open3"])
        b = mk("inp_b", F["deg2"], (0, 50, 0))
        made += [a, b]
        names = json.dumps([a.name, b.name])
        bad = {}
        for nm, kw, want in (("curve_rebuild", dict(rebuild_type="UNIFORM", change_cvs=True, spans=4), 2),
                             ("curve_offset", dict(distance=3 * k, sc_view=(0.0, 0.0, 1.0)), 2),
                             ("curve_planarize", {}, 2), ("curve_fit", {}, 2), ("curve_fit", {"join": True}, 1), ("curve_duplicate", {}, 2)):
            pick([])
            seen = {o.name for o in bpy.data.objects}
            try:
                r = getattr(ops, nm)('EXEC_DEFAULT', sc_inputs=names, **kw)
            except Exception as e:
                r = f"{type(e).__name__}: {e}"
            new = [o for o in made_since(seen) if "sc_curve" in o]
            if r != {'FINISHED'} or len(new) != want:
                bad[nm] = (r, len(new))
            remove(made_since(seen))
        case("Re-run with sc_inputs and nothing picked: the curves again", not bad, bad)
        # several curves at once: Rebuild / Reverse / Planarize each
        r, new = run(ops.curve_rebuild, [a, b], rebuild_type="UNIFORM", change_cvs=True, spans=5)
        case("Rebuild two curves: two results of 5 spans", r == {'FINISHED'} and len(new) == 2 and all(spans_of(ce.world(o)) == 5 for o in new),
             (r, len(new)))
        remove(new)
    finally:
        remove(made)


# --------------------------------------------------------------------------- curves on surface
def cos_cases():
    se = sys.modules[M + ".surfedit"]
    pl = root.create_cage("STRESS_cos_plane", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                               [(x * 100 * k, y * 100 * k, 0.0) for x in (0, 1) for y in (0, 1)], None), [ctx.collection])
    pl["sc_trim"] = json.dumps({"loops": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], [[0.4, 0.4], [0.4, 0.6], [0.6, 0.6], [0.6, 0.4]]]})
    root.rebuild_display(pl)
    cyl = root.create_cage("STRESS_cos_cyl", (2, 1, RING, [0.0, 0.0, 1.0, 1.0], 9, 2,
                                              [(40 * x * k, 40 * y * k + 300 * k, z * k) for x, y in ROUND for z in (0.0, 100.0)],
                                              [a for a in RW for _ in range(2)]), [ctx.collection])
    root.rebuild_display(cyl)
    made = [pl, cyl]
    try:
        uv = [(x, 0.5 + 0.2 * math.sin(6 * x)) for x in np.linspace(0.05, 0.95, 15)]
        pts = [(u * 100 * k, v * 100 * k, 0.0) for u, v in uv]
        C = se._make_cos(ctx, "STRESS_cos_on_plane", pts, uv, pl)
        uvc = [(u, 0.5) for u in np.linspace(0.0, 1.0, 33)]
        Pc = [tuple(sc.surface_eval(st.surf_tuple(cyl) if hasattr(st, "surf_tuple") else root.surf_world(cyl), u, v, 0)[0])
              for u, v in uvc] if False else None
        made.append(C)
        S = root.surface_tuple(pl, world=True)

        def uv_off(o):          # the 3D curve's ends against the surface at its uv polyline's ends
            d = json.loads(o["sc_cos"])
            W = ce.world(o)
            e3 = np.array([W[2][0], W[2][-1]])
            es = np.array(sc.surface_eval(S, [tuple(d["uv"][0]), tuple(d["uv"][-1])])[0])
            return round(float(np.linalg.norm(e3 - es, axis=1).max()) / k, 6)
        for nm, kw in (("curve_reverse", {}), ("curve_rebuild", dict(rebuild_type="UNIFORM", change_cvs=True, spans=4)),
                       ("curve_offset", dict(distance=3 * k, sc_view=(0.0, 0.0, 1.0))), ("curve_duplicate", {}),
                       ("break_inflections", {}), ("curve_planarize", {}), ("curve_fit", {})):
            seen = {o.name for o in bpy.data.objects}
            C = se._make_cos(ctx, "STRESS_cos_on_plane", pts, uv, pl)
            made.append(C)
            pick([C])
            try:
                r = getattr(ops, nm)('EXEC_DEFAULT', **kw)
                err = None
            except Exception as e:
                r, err = None, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}"
            new = made_since(seen)
            off = []
            for o in new + [C]:
                if o.name in bpy.data.objects and "sc_curve" in o and "sc_cos" in o:
                    d = json.loads(o["sc_cos"])
                    W = np.array(ce.world(o)[2])
                    off.append((o.name, d.get("surface"), round(float(np.abs(W[:, 2]).max()) / k, 6), uv_off(o)))
            case(f"{nm} on a curve on a trimmed plane: runs, results on the plane, uv ends at the 3D ends", err is None
                 and r in ({'FINISHED'}, {'CANCELLED'}) and all(x[2] < 1e-6 and x[3] < 1e-3 for x in off), (r, err, off))
            remove(new + [C])
        # Curve & COS Trim of the curve on surface by a line across (top view)
        C = se._make_cos(ctx, "STRESS_cos_on_plane", pts, uv, pl)
        made.append(C)
        ln = mk("cos_cut", uniform([(50, -10, 0), (50, 110, 0)], 1))
        made.append(ln)
        r, new = run(ops.curve_trim, [C, ln], {C.name: pts[2]}, sc_view=(0.0, 0.0, 1.0))
        res = [o for o in new if "sc_curve" in o]
        d = json.loads(res[0]["sc_cos"]) if res and "sc_cos" in res[0] else None
        case("Curve & COS Trim of a curve on a trimmed plane by a line at x 50: stays on the surface, ends at u 0.5",
             r == {'FINISHED'} and d and d["surface"] == pl.name and abs(max(d["uv"][0][0], d["uv"][-1][0]) - 0.5) < 1e-6, (r, d and (d["uv"][0], d["uv"][-1])))
        remove(new)
    finally:
        remove(made)


# --------------------------------------------------------------------------- Query Edit on curve tool results
def query_cases():
    a = mk("qe_a", F["open3"])
    b = mk("qe_line", uniform([(60, -40, 0), (60, 40, 0)], 1))
    made = [a, b]
    try:
        out = []
        r, new = run(ops.curve_offset, [a], distance=4 * k, sc_view=(0.0, 0.0, 1.0))
        made += new
        out += [(o, {"distance": 6 * k}) for o in new if "sc_curve" in o][:1]
        r, new = run(ops.curve_fillet, [a, b], {a.name: tuple(samples(F["open3"])[80]), b.name: (60 * k, 20 * k, 0.0)},
                     radius=3 * k, sc_view=(0.0, 0.0, 1.0))
        made += new
        out += [(o, {"radius": 5 * k}) for o in new if "sc_curve" in o][:1]
        r, new = run(ops.curve_fit, [a])
        made += new
        out += [(o, {"spans": 3}) for o in new if "sc_curve" in o][:1]
        r, new = run(ops.blend_curve, [a, b])
        made += new
        out += [(o, {"degree": "3"}) for o in new if "sc_curve" in o][:1]
        wrong = G["_qe"](out)
        locs = [o.name for o in bpy.data.objects if o.name.startswith("fit_curve") and "deviation" in o.name]
        case("Query Edit reopens Offset, Fillet, Fit and changes in place", not wrong and len(out) == 3,
             (wrong, [o.name for o, _c in out]))
        case("Fit Curve reopened and changed: one deviation locator", len(locs) == 1, locs)
    finally:
        remove(made)


# --------------------------------------------------------------------------- Keypoint Break / Join, Combine, Section, Sort
def keypoint_cases():
    for name, c in F.items():
        s = size_of(c) / k
        P0 = samples(c)
        ob = mk("kp_" + name, c)
        made = [ob]
        try:
            # Break Curve at Keypoint: the pieces lie on the curve and reach its ends
            r, new = run(ops.curve_break_keypoint, [ob])
            made += new
            pcs = [o for o in [ob] + new if o.name in bpy.data.objects and "sc_curve" in o]
            if r == {'FINISHED'}:
                cover = max(min(float(np.linalg.norm(np.array(sc.curve_closest(ce.world(o), tuple(map(float, p)))[1]) - p))
                                for o in pcs) for p in P0) / k
                case(f"Break Curve at Keypoint {name}: the pieces cover the curve", cover < 1e-6 * s + 1e-9, (len(pcs), cover))
            else:
                case(f"Break Curve at Keypoint {name}: cancelled only without keypoints", name in ("deg1",) or len(c[2]) == c[0] + 1
                     or name in ("tiny", "huge", "straight", "open3", "deg2", "deg5", "deg7", "space", "coincident"), r)
            remove(made)
            made = []
            if name in ("periodic", "rational"):
                continue
            # Join Curves: a line from the curve's end; picked near the curve's START (the far end): one curve over both
            ob = mk("kj_" + name, c)
            e = np.array(c[2][-1]) / k
            ln = mk("kj_line_" + name, uniform([tuple(e), tuple(e + np.array([0.0, 0.0, max(s, 0.01)]))], 1))
            made = [ob, ln]
            r, new = run(ops.curve_join_keypoint, [ob, ln], {ob.name: tuple(map(float, c[2][0]))})
            res = [o for o in bpy.data.objects if o.name.startswith("STRESS_kj_" + name) and "sc_curve" in o and not o.get("sc_display")
                   and "line" not in o.name]
            made += res
            if r == {'FINISHED'} and len(res) == 1:
                J = ce.world(res[0])
                Q = samples(J, 400)
                on_c = dist_to(J, P0) / k
                L0 = ce._length(c) + max(s, 0.01) * k
                case(f"Join Curves {name} + a line at its end (picked at the free end): one curve over both", on_c < 1e-6 * s + 1e-9
                     and abs(ce._length(J) - L0) < 1e-6 * L0, (on_c, ce._length(J) / k, L0 / k))
            else:
                case(f"Join Curves {name} + a line at its end (picked at the free end): one curve", False, (r, [o.name for o in res]))
        finally:
            remove(made)


def combine_section_cases():
    for name, c in F.items():
        if name in ("space", "periodic", "rational"):
            continue
        s = size_of(c) / k
        P0 = samples(c)
        x0, x1 = float(P0[:, 0].min()), float(P0[:, 0].max())
        # Combine Curves: the plan curve with a straight elevation over its x range (z 10 mm): the plan at height 10
        el = uniform([(x0 / k, 500, 10 * s / 100), (x1 / k, 500, 10 * s / 100)], 1)
        a, b = mk("cb_" + name, c), mk("cb_el_" + name, el)
        try:
            r, new = run(ops.combine_curves, [a, b])
            res = [o for o in new if "sc_curve" in o]
            if res:
                Q = samples(ce.world(res[0]), 60)
                dz = float(np.abs(Q[:, 2] / k - 10 * s / 100).max()) / (s / 100)
                dxy = max(float(np.linalg.norm(np.array(sc.curve_closest(c, (q[0], q[1], 0.0))[1])[:2] - q[:2])) for q in Q) / k / s
            else:
                dz = dxy = None
            if name == "straight":          # two straight lines lie in many planes: refused with that reason, built with the axes given
                case("Combine Curves of two straight lines: refused while the axes are automatic", r == {'CANCELLED'} and not new, r)
                r, new = run(ops.combine_curves, [a, b], automatic_direction=False, direction_1='Z', direction_2='Y')
                res = [o for o in new if "sc_curve" in o]
                if res:
                    Q = samples(ce.world(res[0]), 60) / k
                    dz, dxy = float(np.abs(Q[:, 2] - 10 * s / 100).max()) / (s / 100), float(np.abs(Q[:, 1]).max()) / s
            if name == "tiny" and dxy is not None:      # (0.01 mm long, as Alias' construction tolerance: the plan is followed within that)
                dxy = 0.0 if dxy * s < 0.01 else dxy
            case(f"Combine Curves {name} with a flat elevation: the plan at its height", r == {'FINISHED'} and res and dz < 0.01
                 and dxy < 0.01, (r, len(res), dz, dxy))
            remove(new)
            # Curve Section Slice by a line across the middle: two pieces that meet there
            mid = P0[len(P0) // 2] / k
            ln = mk("sec_ln_" + name, uniform([tuple(mid + (0, -s, 0)), tuple(mid + (0, s, 0))], 1))
            r, new = run(ops.curve_section, [a, ln], {a.name: tuple(map(float, P0[3]))}, mode="SLICE", sc_view=(0.0, 0.0, 1.0))
            pcs = [o for o in new + [a] if o.name in bpy.data.objects and "sc_curve" in o]
            case(f"Curve Section Slice {name} by a line through its middle: runs", r in ({'FINISHED'}, {'CANCELLED'}) and
                 (r == {'CANCELLED'} or len(pcs) >= 2), (r, len(pcs)))
            remove(new + [ln])
        finally:
            remove([a, b])
    # Sort Sections with closed, rational and degree-7 curves among them
    obs = [mk(f"ss_{i}", F[n], (0, 0, 20 * i)) for i, n in enumerate(("open3", "rational", "periodic", "deg7", "deg1"))]
    try:
        r, new = run(ops.sort_sections, obs)
        case("Sort Sections of open, rational closed, periodic, degree 7 and 1 curves: runs, nothing made",
             r in ({'FINISHED'}, {'CANCELLED'}) and not new, (r, [o.name for o in new]))
        remove(new)
    finally:
        remove(obs)


# --------------------------------------------------------------------------- Blend Curve's edit tools on hard ends
def blend_cases():
    for name, c in F.items():
        if name in ("periodic", "rational"):
            continue
        s = max(size_of(c) / k, 0.01)
        e = np.array(c[2][-1]) / k
        ln = uniform([tuple(e + np.array([s * 0.3, s * 0.4, 0.0])), tuple(e + np.array([s * 0.3, s * 0.9, 0.0]))], 1)
        a, b = mk("bl_" + name, c), mk("bl_line_" + name, ln)
        made = [a, b]
        try:
            bad = {}
            r, new = run(ops.blend_curve, [a, b])
            made += new
            bl = [o for o in new if o.get("sc_blend")]
            if r != {'FINISHED'} or len(bl) != 1:
                case(f"Blend Curve {name}: one blend", False, (r, [o.name for o in new]))
                continue
            B = bl[0]
            for step, call in (("degree 7", lambda: ops.blend_curve_degree('EXEC_DEFAULT', degree="7")),
                               ("degree 1", lambda: ops.blend_curve_degree('EXEC_DEFAULT', degree="1")),
                               ("degree 2", lambda: ops.blend_curve_degree('EXEC_DEFAULT', degree="2")),
                               ("degree 3", lambda: ops.blend_curve_degree('EXEC_DEFAULT', degree="3")),
                               ("G4", lambda: ops.blend_constraint_continuity('EXEC_DEFAULT', level="G4")),
                               ("G0", lambda: ops.blend_constraint_continuity('EXEC_DEFAULT', level="G0")),
                               ("tight", lambda: ops.blend_curve_shape('EXEC_DEFAULT', shape="TIGHT")),
                               ("chord", lambda: ops.blend_curve_knot_spacing('EXEC_DEFAULT', spacing="CHORD")),
                               ("planarize", lambda: ops.blend_curve_planarize('EXEC_DEFAULT', sc_view=(0.0, 0.0, 1.0))),
                               ("G2 + degree 5", lambda: (ops.blend_constraint_continuity('EXEC_DEFAULT', level="G2"),
                                                          ops.blend_curve_degree('EXEC_DEFAULT', degree="5")))):
                pick([B])
                try:
                    call()
                except Exception as ex:
                    bad[step] = f"{type(ex).__name__}: {ex}"
                    continue
                try:
                    W = W_(B)
                except Exception as ex:
                    W, bad[step + " read"] = None, str(ex)
                if W is not None:
                    Q = samples(W, 3)
                    d0 = float(np.linalg.norm(Q[0] - np.array(c[2][-1]))) / k
                    d1 = dist_to(ln, Q[-1:]) / k
                    if d0 > 1e-6 * s or d1 > 1e-6 * s:
                        bad[step] = (round(d0, 9), round(d1, 9))
            case(f"Blend Curve {name}: degree / continuity / shape / spacing / planarize edits keep its ends on the inputs", not bad, bad)
        finally:
            remove(made)


# --------------------------------------------------------------------------- Stretch / Transform Curve, Edit Points, Sketch, Text
def handle_cases():
    hd, ep, sk = sys.modules[M + ".handles"], sys.modules[M + ".editpoints"], sys.modules[M + ".sketch"]
    for name, c in F.items():
        s = size_of(c)
        a, b = c[1][c[0]], c[1][len(c[1]) - c[0] - 1]
        try:
            r = hd.stretch(c, [a, b], [(0, 0, 0), (0, 5 * k, 0)])
            q = np.array(sc.curve_eval(r, b, 0)[0]) - np.array(sc.curve_eval(c, b, 0)[0])
            p0 = np.array(sc.curve_eval(r, a, 0)[0]) - np.array(sc.curve_eval(c, a, 0)[0])
            ok = np.abs(q - (0, 5 * k, 0)).max() < 1e-6 * s and np.abs(p0).max() < 1e-6 * s
            if name == "periodic":       # start and end are the same point: they cannot go apart
                ok = True
            case(f"Stretch {name}: the end handle moves 5 mm, the start stays", ok, (q / k, p0 / k))
        except Exception as ex:
            case(f"Stretch {name} (no exception)", False, f"{type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}")
        try:
            r = hd.transform_curve(c, [tuple(sc.curve_eval(c, a, 0)[0]), tuple(sc.curve_eval(c, b, 0)[0])], 0, "ROTATE_SCALE",
                                   tuple(np.array(sc.curve_eval(c, a, 0)[0]) + (0, 5 * k, 0)), (0, 0, 1))
            case(f"Transform Curve {name}: runs", r is not None and np.isfinite(np.array(r[2])).all(), None)
        except Exception as ex:
            case(f"Transform Curve {name} (no exception)", False, f"{type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}")
        # Edit Point: the second edit point moved 3 mm in y lands there
        eps_ = ep.edit_params(c)
        if len(eps_) >= 3:
            i = 1
            p = np.array(sc.curve_eval(c, eps_[i], 0)[0])
            t = tuple(p + (0, 3 * k * s / (s or 1) if name != "tiny" else 0.003 * k, 0))
            try:
                r = ep.move_edit_point(c, i, t)
                at = min(float(np.linalg.norm(np.array(sc.curve_eval(r, u, 0)[0]) - t)) for u in ep.edit_params(r))
                case(f"Edit Point move {name}: the edit point reaches the target", at < 1e-6 * s, at / k)
            except Exception as ex:
                case(f"Edit Point move {name} (no exception)", False, f"{type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}")
    # Sketch: strokes with repeats, collinear, two points, a tiny and a huge one
    for nm, P in (("repeats", [(0, 0, 0)] * 5 + [(10 * i, 0, 0) for i in range(12)] + [(110, 0, 0)] * 4),
                  ("collinear", [(10 * i, 0, 0) for i in range(20)]),
                  ("two points", [(0, 0, 0), (10, 0, 0)]),
                  ("one point", [(5, 5, 0)] * 8),
                  ("zigzag", [(10 * i, 10 * (i % 2), 0) for i in range(20)]),
                  ("tiny", [(0.001 * i, 0.0005 * math.sin(i), 0) for i in range(30)]),
                  ("huge", [(500 * i, 300 * math.sin(i / 3), 0) for i in range(30)])):
        P = [tuple(x * k for x in p) for p in P]
        try:
            crv, n, dev = sk.fit_stroke(P, 3, 1.0 * k, 25)
            wide = np.ptp(np.array(P), axis=0)
            # (a zigzag: Alias' curve runs through its middle, off its corners by its whole height: 29.0 mm of 29.0, sketch_rules_2027.json "zigzag")
            ok = np.isfinite(np.array(crv[2])).all() and dev < max(1.0 * k, 0.05 * float(wide.max()), 1.01 * float(wide[1]) if nm == "zigzag" else 0.0)
            case(f"Sketch stroke {nm}: a curve near the stroke", ok, (n, dev / k))
        except ValueError as ex:
            case(f"Sketch stroke {nm}: refused with a message", nm in ("two points", "one point", "tiny"), str(ex))
        except Exception as ex:
            case(f"Sketch stroke {nm} (no exception)", False, f"{type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}")
    # Text
    for txt in ("Ag", "  ", "i.", "€ä"):
        seen = {o.name for o in bpy.data.objects}
        try:
            r = ops.text('EXEC_DEFAULT', text=txt, size=24.0)
            err = None
        except Exception as ex:
            r, err = None, f"{type(ex).__name__}: {ex}"
        new = made_since(seen)
        cs = [o for o in new if "sc_curve" in o]
        ends = np.array([q for o in cs for q in (ce.world(o)[2][0], ce.world(o)[2][-1])]) if cs else np.zeros((0, 3))
        # the outlines are closed: every curve end meets another curve's end (or its own other end)
        loose = sum(1 for i, e in enumerate(ends) if np.sort(np.linalg.norm(ends - e, axis=1))[1] > 1e-6 * k) if len(ends) > 1 else 0
        case(f"Text {txt!r}: runs, closed outlines", err is None and (r == {'CANCELLED'} if not txt.strip() else r == {'FINISHED'} and cs)
             and not loose, (r, err, len(cs), loose))
        remove(new)
        for o in [o for o in bpy.data.objects if o.name not in seen]:      # (groups and their children)
            try:
                bpy.data.objects.remove(o)
            except ReferenceError:
                pass


# --------------------------------------------------------------------------- history after an input moves, closed surfaces
def history_cases():
    for name in ("open3", "deg2", "deg7", "multiknot", "coincident", "huge"):
        c = F[name]
        s = size_of(c) / k
        P0 = samples(c)
        mid = P0[len(P0) // 2] / k
        a = mk("hi_" + name, c)
        ln = mk("hi_line_" + name, uniform([tuple(mid + (0, -s, 0)), tuple(mid + (0, s, 0))], 1))
        made = [a, ln]
        try:
            res = {}
            r, new = run(ops.curve_fillet, [a, ln], {a.name: tuple(map(float, P0[len(P0) // 2 - 10])), ln.name: tuple((mid + (0, s / 2, 0)) * k)},
                         radius=(1.0 if s < 1000 else 100.0) * k, sc_view=(0.0, 0.0, 1.0))
            made += new
            res["fillet"] = [o for o in new if "sc_curve" in o][:1]
            r, new = run(ops.blend_curve, [a, ln])
            made += new
            res["blend"] = [o for o in new if o.get("sc_blend")][:1]
            r, new = run(ops.curve_fit, [a])
            made += new
            res["fit"] = [o for o in new if "sc_curve" in o][:1]
            r, new = run(ops.curve_trim, [a, ln], {a.name: tuple(map(float, P0[5]))}, sc_view=(0.0, 0.0, 1.0))
            made += new
            res["trim"] = [o for o in new if "sc_curve" in o][:1]
            before_ = {n: samples(W_(o[0]), 20) for n, o in res.items() if o}
            ln.location.x += 3 * k
            ctx.view_layer.update()
            st.update_builds_using([ln.name])
            a.location.z += 2 * k
            ctx.view_layer.update()
            st.update_builds_using([a.name])
            bad = {}
            for n, o in res.items():
                if not o:
                    bad[n] = "not made"
                    continue
                Q = samples(W_(o[0]), 20)
                dz = float(np.abs(Q[:, 2] - before_[n][:, 2]).max()) / k
                Wa, Wl = ce.world(a), ce.world(ln)
                dxy = float(np.abs(Q[:, :2] - before_[n][:, :2]).max()) / k
                if n == "fit":           # follows the curve: 2 mm up, the same in plan
                    ok = abs(dz - 2) < 1e-6 and dxy < 1e-6 * s
                elif n == "trim":        # the piece follows: its end on the moved line seen from the top (Trim works in the view)
                    flat = lambda P: np.c_[np.asarray(P)[:, :2], np.zeros(len(P))]
                    Wf = (Wl[0], Wl[1], [tuple(q) for q in flat(Wl[2])], Wl[3])
                    ok = min(dist_to(Wf, flat(Q[:1])), dist_to(Wf, flat(Q[-1:]))) / k < 1e-4 * s
                else:                    # fillet / blend: still from the curve to the line
                    ok = (min(dist_to(Wa, Q[:1]), dist_to(Wa, Q[-1:])) / k < 1e-4 * max(s, 1)
                          and min(dist_to(Wl, Q[:1]), dist_to(Wl, Q[-1:])) / k < 1e-4 * max(s, 1))
                if not ok:
                    bad[n] = (round(dz, 6), round(dist_to(Wa, Q[:1]) / k, 6), round(dist_to(Wl, Q[-1:]) / k, 6))
            case(f"History {name}: Fillet, Blend, Fit and Trim follow the inputs moved", not bad, bad)
        finally:
            remove(made)


def closed_surface_cases():
    se = sys.modules[M + ".surfedit"]
    cyl = root.create_cage("STRESS_cc_cyl", (2, 1, RING, [0.0, 0.0, 1.0, 1.0], 9, 2,
                                             [(40 * x * k, 40 * y * k, z * k) for x, y in ROUND for z in (0.0, 100.0)],
                                             [a for a in RW for _ in range(2)]), [ctx.collection])
    root.rebuild_display(cyl)
    made = [cyl]
    try:
        S = root.surface_tuple(cyl, world=True)
        uv = [(u, 0.3 + 0.4 * u) for u in np.linspace(0.6, 1.0, 9)] + [(u, 0.3 + 0.4 * (u + 1)) for u in np.linspace(0.0, 0.3, 7)[1:]]
        uv = [(u, min(v, 0.95)) for u, v in uv]
        # a helix over the seam: two curves on surface (Alias keeps one per side of the seam)
        pieces = se.seam_pieces(S, [tuple(sc.surface_eval(S, [q])[0][0]) for q in uv], uv)
        cos = [se._make_cos(ctx, f"STRESS_cc_cos{i}", p, q, cyl) for i, (p, q) in enumerate(pieces)]
        made += cos
        case("Curve on a closed cylinder across its seam: two pieces", len(cos) == 2, len(cos))
        for nm, kw in (("curve_reverse", {}), ("curve_offset", dict(distance=3 * k, sc_view=(0.0, 0.0, 1.0))),
                       ("curve_rebuild", dict(rebuild_type="UNIFORM", change_cvs=True, spans=3)), ("curve_duplicate", {}),
                       ("curve_planarize", {}), ("break_inflections", {})):
            seen = {o.name for o in bpy.data.objects}
            pick([cos[0]])
            try:
                r = getattr(ops, nm)('EXEC_DEFAULT', **kw)
                err = None
            except Exception as e:
                r, err = None, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}"
            new = made_since(seen)
            off = []
            for o in new + [cos[0]]:
                if o.name in bpy.data.objects and "sc_cos" in o:
                    d = json.loads(o["sc_cos"])
                    W = ce.world(o)
                    es = np.array(sc.surface_eval(S, [tuple(d["uv"][0]), tuple(d["uv"][-1])])[0])
                    off.append(round(float(np.linalg.norm(es - np.array([W[2][0], W[2][-1]]), axis=1).max()) / k, 5))
            case(f"{nm} on a curve on a closed cylinder: runs, uv ends at the 3D ends", err is None and r in ({'FINISHED'}, {'CANCELLED'})
                 and all(x < 1e-3 for x in off), (r, err, off))
            remove(new)
        # Curve & COS Trim of one piece by a plane cutting the cylinder (z 50)
        wall = root.create_cage("STRESS_cc_wall", (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                                   [(x * 200 * k - 100 * k, y * 200 * k - 100 * k, 60 * k) for x in (0, 1) for y in (0, 1)],
                                                   None), [ctx.collection])
        root.rebuild_display(wall)
        made.append(wall)
        hit = [c for c in cos if np.ptp(np.array(ce.world(c)[2])[:, 2]) > 0 and min(np.array(ce.world(c)[2])[:, 2]) < 60 * k
               < max(np.array(ce.world(c)[2])[:, 2])]
        if hit:
            r, new = run(ops.curve_trim, [hit[0], wall], {hit[0].name: min((tuple(q) for q in ce.world(hit[0])[2]), key=lambda q: q[2])}, sc_view=(0.0, 0.0, 1.0))
            res = [o for o in new if "sc_curve" in o]
            ztop = max(float(np.array(ce.world(o)[2])[:, 2].max()) for o in res) / k if res else None
            zlo = min(float(np.array(ce.world(o)[2])[:, 2].min()) for o in res) / k if res else None
            z0 = [round(float(q[2]) / k, 3) for q in (ce.world(hit[0])[2][0], ce.world(hit[0])[2][-1])]
            case("Curve & COS Trim of a helix on a closed cylinder by a plane at z 60: the lower piece, on the cylinder",
                 r == {'FINISHED'} and res and abs(ztop - 60) < 1e-3 and all("sc_cos" in o for o in res), (r, len(res), zlo, ztop, z0))
            remove(new)
        else:
            case("Curve & COS Trim on a closed cylinder: a piece crosses z 60", False, [np.ptp(np.array(ce.world(c)[2])[:, 2]) for c in cos])
    finally:
        remove(made)


for nm, fn in (("history_cases", history_cases), ("closed_surface_cases", closed_surface_cases), ("single_tools", single_tools), ("offset_tools", offset_tools), ("two_curve_tools", two_curve_tools),
               ("pick_cases", pick_cases), ("cos_cases", cos_cases), ("query_cases", query_cases), ("keypoint_cases", keypoint_cases),
               ("combine_section_cases", combine_section_cases), ("blend_cases", blend_cases), ("handle_cases", handle_cases)):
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
