# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of the other fillet and blend tools: nothing / the wrong kind picked for each of them, Round at sharp and shallow
corners, Freeform Blend between closed (rational) edges and from a degree 7 surface, Bridge Fillet and Freeform Blend history after an
input moves and Query Edit. Not a smoke check (uses the helpers of dev/stress_fillets.py):

    python dev/run_checks.py --both --script dev/stress_blends.py"""
import json
import math
import os

import bpy
import numpy as np

_src = open(os.path.join(TREE, "dev", "stress_fillets.py"), encoding="utf-8").read()
exec(compile(_src.split("# --------------------------------------------------------------------------- angles")[0], "stress_fillets.py", "exec"))
ed = sys.modules[M + ".edges"]

TOOLS = ("bridge_fillet", "symmetric_fillet", "symmetric_fillet_line", "round", "blend_surface", "profile_blend", "multi_blend",
         "ball_corner", "corner_blend", "fillet_flange", "tube_flange", "tube", "panel_gap", "stitch_seam", "surface_fillet")


# --------------------------------------------------------------------------- nothing / the wrong kind picked
def bad_picks():
    F = floor("bp_floor")
    crv = G["mk"]("STRESS_f_bp_crv", [(0, 0, 50), (50, 0, 60), (100, 0, 50)], 2)
    MADE.append(crv.name)
    me = bpy.data.meshes.new("STRESS_f_bp_mesh")
    mo = bpy.data.objects.new("STRESS_f_bp_mesh", me)
    ctx.collection.objects.link(mo)
    MADE.append(mo.name)
    emp = bpy.data.objects.new("STRESS_f_bp_empty", None)
    ctx.collection.objects.link(emp)
    MADE.append(emp.name)
    ctx.view_layer.update()
    bad = {}
    for tool in TOOLS:
        op = getattr(ops, tool)
        for key, obs in (("nothing", []), ("mesh", [mo]), ("empty", [emp]), ("curve", [crv]), ("surface", [F]),
                         ("curve+mesh", [crv, mo])):
            pick(obs)
            ed.set_picked(ctx.scene, [])
            n0 = {o.name for o in bpy.data.objects}
            r, new = run_op(op)
            made = [o.name for o in bpy.data.objects if o.name not in n0]
            if "ERROR" in r or made and not (tool == "tube" and key.startswith("curve")):    # (Tubular Offset takes a free curve)
                bad[f"{tool}/{key}"] = (r, made)
            clean(made)
    case(f"{len(TOOLS)} fillet / blend tools with nothing, a mesh, an empty, a curve, one surface or a curve and a mesh picked: "
         "no exception, nothing made (Tubular Offset builds its tube round a free curve)", not bad, bad)
    clean([F, crv, mo, emp])


# --------------------------------------------------------------------------- Round at sharp and shallow corners
def rounds():
    for a in (20, 60, 90, 120, 160):
        Fl = floor(f"rd_floor{a}", x=(0, 150))
        W = wall_at(f"rd_wall{a}", a, lo=0.0)
        ctx.view_layer.update()
        pick([])
        r, new = run_op(ops.round, radius=5 * k, edges_json=json.dumps([[Fl.name, "U0"]]))
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            info.update(measure(S[0], Fl, W, 5.0))
            ok = good(info)
        case(f"Round r 5 on the edge of two plates meeting at {a} deg: contacts, G1, radius", ok, info)
        clean([Fl, W] + new)


# --------------------------------------------------------------------------- Freeform Blend from closed and degree 7 edges
def blends():
    def cont(Fo, pairs):
        F = st.surface_world(Fo.name)
        out = []
        for o, _e in pairs:
            Mo = st.surface_world(o.name)
            best = None
            for e in ed.EDGES:
                P = np.array(ed.edge_points(F, e, 9))
                d = max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in P) / k
                if best is None or d < best[0]:
                    best = (d, e)
            g, ang, _c = sc.face_edge_continuity(F, best[1], Mo, 30)
            out.append((round(g / k, 5), round(ang, 4)))
        return out
    A = cylinder("bl_cylA", R=40, H=100, z0=-30)
    B = srf("bl_cylB", (2, 1, RING, K1, 9, 2, [(60 * x * k, 60 * y * k, z * k) for x, y in ROUND for z in (120.0, 220.0)],
                        [q for q in RW for _ in range(2)]))
    ctx.view_layer.update()
    ed.set_picked(ctx.scene, [(A.name, "V1"), (B.name, "V0")])
    pick([A, B])
    r, new = run_op(ops.blend_surface)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    ok = r == {'FINISHED'} and len(S) >= 1
    if ok:
        info["c"] = [cont(s, [(A, "V1"), (B, "V0")]) for s in S]
        ok = all(g < 0.01 and a_ < 0.1 for c in info["c"] for g, a_ in c)
        if len(S) == 1:          # closed: the blend's seam meets itself
            Fw = st.surface_world(S[0].name)
            gaps = []
            for a_, b_ in (("U0", "U1"), ("V0", "V1")):
                pa, pb = np.array(ed.edge_points(Fw, a_, 9)), np.array(ed.edge_points(Fw, b_, 9))
                gaps.append(float(np.linalg.norm(pa - pb, axis=1).max()) / k)
            info["seam"] = round(min(gaps), 6)
            ok = ok and min(gaps) < 1e-3
    case("Freeform Blend between two closed rational cylinder edges (R 40 top, R 60 bottom): G1 to both, closed", ok, info)
    hist = S[0] if ok and len(S) == 1 else None
    if hist is not None:
        B.location.z += 15 * k
        ctx.view_layer.update()
        st.update_builds_using([B.name])
        ctx.view_layer.update()
        c2 = cont(hist, [(A, "V1"), (B, "V0")])
        case("Freeform Blend history: the upper cylinder moved 15 mm, the blend still G1 to both", all(g < 0.01 and a_ < 0.1 for g, a_ in c2), c2)
        P0 = np.array(st.surface_world(hist.name)[6])
        n0 = len(bpy.data.objects)
        opened = hi.reopen(ctx, hist)
        P1 = np.array(st.surface_world(hist.name)[6]) if hist.name in bpy.data.objects else None
        case("Freeform Blend Query Edit after the history update: opens, unchanged, no new objects",
             opened and P1 is not None and P1.shape == P0.shape and float(np.abs(P1 - P0).max()) / k < 1e-6 and len(bpy.data.objects) == n0,
             (opened, hi._last, None if P1 is None else float(np.abs(P1 - P0).max()) / k, len(bpy.data.objects) - n0))
    clean([A, B] + new)
    # degree 7 dome edge to a degree 1 plate edge, both G2
    D = dome("bl_dome7", deg=7, n=8)
    P = quad("bl_plate", [(-100, 130, 40), (-100, 200, 40), (100, 130, 40), (100, 200, 40)])
    ctx.view_layer.update()
    Sd = st.surface_world(D.name)
    e_d = min(ed.EDGES, key=lambda e: -float(np.mean(np.array(ed.edge_points(Sd, e, 5))[:, 1])))
    ed.set_picked(ctx.scene, [(D.name, e_d), (P.name, "V0")])
    pick([D, P])
    r, new = run_op(ops.blend_surface)
    S = surfs(new)
    info = {"r": r, "n": len(S), "edge": e_d}
    ok = r == {'FINISHED'} and len(S) == 1
    if ok:
        info["c"] = cont(S[0], [(D, e_d), (P, "V0")])
        ok = all(g < 0.01 and a_ < 0.1 for g, a_ in info["c"])
    case("Freeform Blend from a degree 7 dome edge to a plate edge: G1 to both", ok, info)
    clean([D, P] + new)


# --------------------------------------------------------------------------- Bridge Fillet: angled walls, history, Query Edit
def bridge():
    wa = quad("br_a", [(0, 0, 0), (0, 100, 0), (-15, 0, 60), (-15, 100, 60)])
    top = quad("br_top", [(-40, 0, 50), (-40, 100, 50), (40, 0, 50), (40, 100, 50)])
    wc = quad("br_c", [(14, 0, 0), (14, 100, 0), (20, 0, 60), (20, 100, 60)])
    ctx.view_layer.update()
    pick([wa, top, wc])
    r, new = run_op(ops.bridge_fillet)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    ok = r == {'FINISHED'} and len(S) == 1
    if ok:
        info.update(measure(S[0], wa, wc))
        ok = info["onA"] < 0.01 and info["onB"] < 0.01 and info["g1"] < 0.05
    case("Bridge Fillet between walls leaning 14 deg apart under a top: on both walls, G1", ok, info)
    if ok:
        wc.location.x += 4 * k
        ctx.view_layer.update()
        st.update_builds_using([wc.name])
        ctx.view_layer.update()
        m = measure(S[0], wa, wc)
        case("Bridge Fillet history: one wall moved 4 mm, still on both walls and G1", m["onA"] < 0.01 and m["onB"] < 0.01
             and m["g1"] < 0.05, m)
        P0 = np.array(st.surface_world(S[0].name)[6])
        n0 = len(bpy.data.objects)
        opened = hi.reopen(ctx, S[0])
        P1 = np.array(st.surface_world(S[0].name)[6]) if S[0].name in bpy.data.objects else None
        case("Bridge Fillet Query Edit: opens, unchanged, no new objects",
             opened and P1 is not None and P1.shape == P0.shape and float(np.abs(P1 - P0).max()) / k < 1e-6 and len(bpy.data.objects) == n0,
             (opened, hi._last, len(bpy.data.objects) - n0))
    clean([wa, top, wc] + new)


# --------------------------------------------------------------------------- closed curves on surface (a circle on a plate, a dome)
def closed_cos():
    se = sys.modules[M + ".surfedit"]
    res = {}
    for base in ("plate", "dome"):
        for tool, kw in (("fillet_flange", {}), ("tube_flange", dict(radius=5 * k, length=10 * k)), ("tube", {}),
                         ("panel_gap", dict(gap=4 * k, center_radius=3 * k, length=8 * k))):
            P = floor("cc_plate", x=(-100, 100), y=(-100, 100)) if base == "plate" else dome("cc_dome", h=25.0)
            S = st.surface_world(P.name)
            uv = [(0.5 + 0.25 * math.cos(t), 0.5 + 0.25 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 81)]
            uv[-1] = uv[0]
            c = se._make_cos(ctx, "STRESS_f_cc_circle", sc.surface_eval(S, uv)[0], uv, P)
            MADE.append(c.name)
            ctx.view_layer.update()
            pick([c, P] if tool == "tube_flange" else [c])
            r, new = run_op(getattr(ops, tool), **kw)
            Ss = surfs(new)
            info = {"r": r, "n": len(Ss)}
            ok = r == {'FINISHED'} and len(Ss) >= 1
            if ok:
                # every piece closed round the circle (its two ends meet) or meeting the next one; displays not empty
                open_ends = []
                for o in Ss:
                    Fw = st.surface_world(o.name)
                    E = boundary(Fw, 9)
                    g = min(float(np.linalg.norm(np.array(sc.surface_eval(Fw, E[a_])[0]) - np.array(sc.surface_eval(Fw, E[b_])[0]), axis=1).max())
                            for a_, b_ in (("u0", "u1"), ("v0", "v1"))) / k
                    open_ends.append(round(g, 5))
                info["closure"] = open_ends
                empty = [o.name for o in Ss if not any(ch.type == 'MESH' and len(ch.data.polygons) for ch in o.children)]
                info["empty displays"] = empty
                # pieces that touch the base surface: tangent there (fillet / tube flange's fillet, panel gap's fillets)
                touch = []
                for o in Ss:
                    Fw = st.surface_world(o.name)
                    for e, uvs in boundary(Fw, 9).items():
                        Q, N = sc.surface_eval(Fw, uvs)
                        d = [sc.surface_closest(S, tuple(q)) for q in Q]
                        if max(x[2] for x in d) / k < 0.01:
                            ang = max(math.degrees(math.acos(min(1.0, abs(float(np.dot(n_, sc.surface_eval(S, [(x[0], x[1])])[1][0]))))))
                                      for n_, x in zip(N, d))
                            touch.append((o.name.split(" ")[-1][:12], e, round(ang, 3)))
                info["on base"] = touch
                ok = not empty and min(open_ends) < 1e-3
            res[f"{tool} on a {base}"] = (ok, info)
            case(f"{tool} on a closed curve on surface (circle) on a {base}: no exception, a closed result, displays", ok, info)
            clean([P, c] + new)


# --------------------------------------------------------------------------- the options window's re-run (sc_inputs, nothing picked)
def reruns():
    def multi():
        kn = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]
        pts = [((-100 + 200 * i / 8) * k, (-100 + 200 * j / 8) * k, (30 - 0.003 * ((-100 + 200 * i / 8) ** 2 + (-100 + 200 * j / 8) ** 2)) * k)
               for i in range(9) for j in range(9)]
        B = (3, 3, kn, kn, 9, 9, pts, None)
        a, rest = sc.surface_split(B, "u", 1 / 3)
        mid, c = sc.surface_split(rest, "u", 0.5)

        def cut_v(X):
            lo, r = sc.surface_split(X, "v", 1 / 3)
            m, hi_ = sc.surface_split(r, "v", 0.5)
            return lo, m, hi_
        return [srf("mb_" + n, S) for n, S in (("s", cut_v(mid)[0]), ("n", cut_v(mid)[2]), ("w", cut_v(a)[1]), ("e", cut_v(c)[1]))]

    def bridge_in():
        return [quad("rr_a", [(0, 0, 0), (0, 100, 0), (0, 0, 60), (0, 100, 60)]),
                quad("rr_top", [(-10, 0, 50), (-10, 100, 50), (25, 0, 50), (25, 100, 50)]),
                quad("rr_c", [(10, 0, 0), (14, 100, 0), (10, 0, 60), (14, 100, 60)])]

    def blend_in():
        return [quad("rr_fl", [(0, 0, 0), (0, 200, 0), (100, 0, 0), (100, 200, 0)]),
                quad("rr_st", [(160, 0, 40), (180, 200, 40), (260, 0, 40), (280, 200, 40)])]

    def profile_in():
        obs = blend_in()
        prof = G["mk"]("STRESS_f_rr_prof", [(100, 100, 0), (125, 100, 5), (135, 100, 35), (170, 100, 40)])
        MADE.append(prof.name)
        return obs + [prof]
    for tool, make, kw in (("bridge_fillet", bridge_in, {}), ("blend_surface", blend_in, {}), ("profile_blend", profile_in, {}),
                           ("multi_blend", multi, {"single_surface": True})):
        obs = make()
        ctx.view_layer.update()
        ed.set_picked(ctx.scene, [])
        trims = {o.name: o.get("sc_trim") for o in obs}
        pick(obs)
        r, new = run_op(getattr(ops, tool), **kw)
        S0 = sorted([np.array(st.surface_world(o.name)[6]) for o in surfs(new)], key=lambda a: float(a.sum()))
        clean(new)
        for o in obs:                               # the options window's undo: the inputs as before, nothing picked
            if trims[o.name] is None and "sc_trim" in o:
                del o["sc_trim"]
            if "sc_surface" in o:
                root.rebuild_display(o)
        pick([])
        has = "sc_inputs" in getattr(ops, tool).get_rna_type().properties
        r2, new2 = run_op(getattr(ops, tool), sc_inputs=json.dumps([o.name for o in obs]), **kw) if has else ({"NO sc_inputs"}, [])
        S1 = sorted([np.array(st.surface_world(o.name)[6]) for o in surfs(new2)], key=lambda a: float(a.sum()))
        same = len(S0) == len(S1) and len(S0) > 0 and all(a.shape == b.shape and float(np.abs(a - b).max()) / k < 1e-6 for a, b in zip(S0, S1))
        case(f"{tool} re-run by the options window (nothing picked, sc_inputs): the same result", r == {'FINISHED'} and same,
             (r, r2, len(S0), len(S1)))
        clean(obs + new2)


# --------------------------------------------------------------------------- Ball Corner in corners of 45 .. 150 deg
def ball_corners():
    for phi in (45, 60, 90, 120, 150):
        a = math.radians(phi)
        d = (math.cos(a), math.sin(a), 0.0)
        fl = quad(f"bc_floor{phi}", [(-150, -150, 0), (-150, 150, 0), (150, -150, 0), (150, 150, 0)])
        wa = quad(f"bc_wa{phi}", [(0, 0, -10), (120, 0, -10), (0, 0, 90), (120, 0, 90)])
        wb = quad(f"bc_wb{phi}", [(0, 0, -10), (0, 0, 90), (120 * d[0], 120 * d[1], -10), (120 * d[0], 120 * d[1], 90)])
        ctx.view_layer.update()
        F, made = [], []
        for pair in ((fl, wa), (fl, wb), (wa, wb)):
            pick(list(pair))
            r, new = run_op(ops.surface_fillet, section="G1_CIRCULAR", radius=10 * k)
            F += surfs(new)
            made += new
        pick([*F, fl])
        r, new = run_op(ops.ball_corner)
        S = surfs(new)
        info = {"fillets": len(F), "r": r, "n": len(S)}
        ok = len(F) == 3 and r == {'FINISHED'} and len(S) == 1
        if ok:
            C = st.surface_world(S[0].name)
            res = []
            for Fo in F + [fl]:
                Mo = st.surface_world(Fo.name)
                best = min(ed.EDGES, key=lambda e: max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in ed.edge_points(C, e, 9)))
                dmax = max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in ed.edge_points(C, best, 9)) / k
                g, ang, _c = sc.face_edge_continuity(C, best, Mo, 30)
                res.append((Fo.name.split("_")[-1], best, round(dmax, 4), round(g / k, 4), round(ang, 3)))
            info["edges"] = res
            info["report"] = S[0].get("sc_report", "")[:200]
            ok = sum(1 for x in res[:3] if x[2] < 0.01 and x[4] < 0.3) >= 3      # (corners included: the tool measures 5 % in from them)
        case(f"Ball Corner in a {phi} deg corner (floor, two walls, three G1 Circular r 10 fillets): on and G1 to the three fillets", ok, info)
        clean([fl, wa, wb] + made + new)


# --------------------------------------------------------------------------- Symmetric Fillet: plates at 10 .. 80 deg to the symmetry plane
def symmetric():
    for al in (10, 30, 45, 60, 80):
        a = math.radians(al)
        e = (0.0, math.sin(a), -math.cos(a))
        P = quad(f"sy_plate{al}", [(0, -30 * e[1], 50 - 30 * e[2]), (0, 120 * e[1], 50 + 120 * e[2]),
                                   (100, -30 * e[1], 50 - 30 * e[2]), (100, 120 * e[1], 50 + 120 * e[2])])
        ctx.view_layer.update()
        pick([P])
        r, new = run_op(ops.symmetric_fillet, center_radius=10 * k)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            F = st.surface_world(S[0].name)
            SP = st.surface_world(P.name)
            E = boundary(F, 11)
            res = {}
            for nm_, uvs in E.items():
                Q, N = sc.surface_eval(F, uvs)
                Q, N = np.array(Q), np.array(N)
                res[nm_] = (round(float(np.abs(Q[:, 1]).max()) / k, 5), round(max(dist(SP, q) for q in Q), 5),
                            round(float(np.degrees(np.arcsin(np.clip(np.abs(N[:, 1]), 0, 1))).max()), 4))
            plane = min(res, key=lambda x: res[x][0])
            on = min(res, key=lambda x: res[x][1])
            m = measure(S[0], P, P)
            info.update(plane_edge=(plane, res[plane]), plate_edge=(on, res[on]), g1_plate=m["g1"])
            # on the plane: normal in the plane (tangent to the mirror image: |n.y| = sin of 0)
            ok = res[plane][0] < 1e-6 and res[plane][2] < 0.05 and res[on][1] < 0.01 and plane != on and m["onA"] < 0.01
        case(f"Symmetric Fillet (center radius 10) on a plate at {al} deg to the symmetry plane: one edge on the plane, one on the plate",
             ok, info)
        clean([P] + new)


# --------------------------------------------------------------------------- Multi Blend with a degree 7 side, single and default
def multi_mixed():
    kn = [0, 0, 0, 0, 1, 1, 1, 1]               # one span (the pieces Bezier, so that degree 7 is exact)
    pts = [((-100 + 200 * i / 3) * k, (-100 + 200 * j / 3) * k,
            (30 - 0.003 * ((-100 + 200 * i / 3) ** 2 + (-100 + 200 * j / 3) ** 2) + 8 * math.sin(i + 2 * j)) * k)
           for i in range(4) for j in range(4)]
    B = (3, 3, kn, kn, 4, 4, pts, None)
    a, rest = sc.surface_split(B, "u", 1 / 3)
    mid, c = sc.surface_split(rest, "u", 0.5)

    def cut_v(X):
        lo, r = sc.surface_split(X, "v", 1 / 3)
        m, hi_ = sc.surface_split(r, "v", 0.5)
        return lo, m, hi_
    east = cut_v(c)[1]
    for d_ in ("u", "v"):
        east = sc.surface_change_degree(east, d_, 7)[0]
    for kw in ({"single_surface": True}, {"single_surface": True, "edge_continuity": "G2"}, {}):
        obs = [srf("mm_" + n, S) for n, S in (("s", cut_v(mid)[0]), ("n", cut_v(mid)[2]), ("w", cut_v(a)[1]), ("e", east))]
        ctx.view_layer.update()
        pick(obs)
        r, new = run_op(ops.multi_blend, **kw)
        S = surfs(new)
        info = {"r": r, "n": len(S), "deg_e": (east[0], east[1])}
        ok = r == {'FINISHED'} and len(S) >= 1
        if ok:
            angs = []
            for o in obs:
                Mo = st.surface_world(o.name)
                best = None
                for f_ in S:
                    Fw = st.surface_world(f_.name)
                    for e in ed.EDGES:
                        dd = max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in ed.edge_points(Fw, e, 9)) / k
                        if best is None or dd < best[0]:
                            best = (dd, Fw, e)
                if best[0] < 0.01:
                    g, ang, _c = sc.face_edge_continuity(best[1], best[2], Mo, 30)
                    angs.append((o.name[-1], round(best[0], 4), round(ang, 3)))
                else:
                    angs.append((o.name[-1], round(best[0], 4), None))
            info["sides"] = angs
            ok = all(x[2] is not None and x[2] < 0.2 for x in angs)
        case(f"Multi Blend {kw or 'defaults'} with one side degree 7 x 7: every side met and G1", ok, info)
        clean(obs + new)


# --------------------------------------------------------------------------- Profile Blend from a doubly curved and a rational edge
def profile_curved():
    for base in ("dome", "cylinder"):
        if base == "dome":
            A = dome("pc_dome", h=30.0)                  # edge x = 100 (z 0), sloping down across it
        else:                                            # a quarter of a rational cylinder (axis y), its edge at x = 100, z 0
            A = srf("pc_cyl", (2, 1, [0, 0, 0, 1, 1, 1], K1, 3, 2,
                               [(x * k, y * k, z * k) for x, z in ((0, 100), (100, 100), (100, 0)) for y in (-100, 100)],
                               [1.0, 1.0, w, w, 1.0, 1.0]))
        B = quad("pc_step", [(160, -100, 40), (160, 100, 40), (260, -100, 40), (260, 100, 40)])
        prof = G["mk"]("STRESS_f_pc_prof", [(100, 0, 0), (125, 0, -5), (135, 0, 35), (160, 0, 40)])
        MADE.append(prof.name)
        ctx.view_layer.update()
        ed.set_picked(ctx.scene, [])
        pick([A, B, prof])
        r, new = run_op(ops.profile_blend)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            F = st.surface_world(S[0].name)
            res = []
            for o in (A, B):
                Mo = st.surface_world(o.name)
                e = min(ed.EDGES, key=lambda e: max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in ed.edge_points(F, e, 9)))
                dmax = max(sc.surface_closest(Mo, tuple(map(float, p)))[2] for p in ed.edge_points(F, e, 9)) / k
                g, ang, _c = sc.face_edge_continuity(F, e, Mo, 30)
                res.append((round(dmax, 4), round(ang, 3)))
            info["sides"] = res
            info["report"] = S[0].get("sc_report", "")[:160]
            ok = all(d_ < 0.01 and a_ < 0.1 for d_, a_ in res)
        case(f"Profile Blend from a {base} edge to a step through a profile: on and G1 to both", ok, info)
        clean([A, B, prof] + new)


# --------------------------------------------------------------------------- Panel Gap on a closed curve: history, Query Edit
def panel_ring_history():
    se = sys.modules[M + ".surfedit"]
    P = floor("pr_plate", x=(-100, 100), y=(-100, 100))
    S = st.surface_world(P.name)
    uv = [(0.5 + 0.25 * math.cos(t), 0.5 + 0.25 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 81)]
    uv[-1] = uv[0]
    c = se._make_cos(ctx, "STRESS_f_pr_circle", sc.surface_eval(S, uv)[0], uv, P)
    MADE.append(c.name)
    ctx.view_layer.update()
    pick([c])
    r, new = run_op(ops.panel_gap, gap=4 * k, center_radius=3 * k, length=8 * k)
    pieces = [o for o in surfs(new) if any(o.name.endswith(n) for n in ("fillet A", "flange A", "fillet B", "flange B"))]

    def state():
        out = {}
        for o in pieces:
            Fw = st.surface_world(o.name)
            C = np.array(Fw[6]).reshape(Fw[4], Fw[5], 3) / k
            out[o.name[-8:]] = (round(float(np.linalg.norm(C[0] - C[-1], axis=1).max()), 6),
                                round(float(np.mean(C[:, 0, 0])), 3), round(float(np.mean(C[:, 0, 1])), 3))
        return out
    s0 = state()
    P.location.z += 5 * k                              # the panel moves: every piece follows, still closed
    ctx.view_layer.update()
    st.update_builds_using([P.name])
    ctx.view_layer.update()
    s1 = state()
    zs = [float(np.array(st.surface_world(o.name)[6])[:, 2].min()) / k for o in pieces]
    ok = r == {'FINISHED'} and len(pieces) == 4 and all(v[0] < 1e-6 for v in s1.values()) and min(zs) > 4.99
    case("Panel Gap on a closed curve, history: the panel 5 mm up, the four pieces follow and stay closed", ok, (r, s0, s1, [round(z, 3) for z in zs]))
    if pieces:
        P0 = np.array(st.surface_world(pieces[0].name)[6])
        n0 = len(bpy.data.objects)
        opened = hi.reopen(ctx, pieces[0])
        P1 = np.array(st.surface_world(pieces[0].name)[6])
        case("Panel Gap on a closed curve: Query Edit opens it unchanged, no new objects", opened and P1.shape == P0.shape
             and float(np.abs(P1 - P0).max()) / k < 1e-6 and len(bpy.data.objects) == n0, (opened, hi._last, len(bpy.data.objects) - n0))
    clean([P, c] + new)


# --------------------------------------------------------------------------- G0 Chamfer with Crown on a curved floor
def chamfer_curved():
    for mode, kw, want in (("plain", {}, 0.0), ("crown 3", {"crown_mode": "ABSOLUTE", "crown_absolute": 3 * k}, 3.0)):
        D = dome("ch_dome", h=30.0)
        W = wall_at("ch_wall", 80, lo=-60, hi_=80, y=(-120, 120))
        ctx.view_layer.update()
        r, new = fillet(D, W, section="G0_CHAMFER", radius=8 * k, **kw)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            m = measure(S[0], D, W)
            F = st.surface_world(S[0].name)
            across_v = len(set(F[3])) == 2 and F[1] <= 3      # (the section is degree 1 .. 3 across)
            peaks = []
            for t in (0.3, 0.5, 0.7):
                if across_v:
                    uv = [(F[2][0] + t * (F[2][-1] - F[2][0]), v) for v in np.linspace(F[3][0], F[3][-1], 41)]
                else:
                    uv = [(u, F[3][0] + t * (F[3][-1] - F[3][0])) for u in np.linspace(F[2][0], F[2][-1], 41)]
                Q = np.array(sc.surface_eval(F, uv)[0]) / k
                ch = (Q[-1] - Q[0]) / np.linalg.norm(Q[-1] - Q[0])
                off = Q - Q[0] - np.outer((Q - Q[0]) @ ch, ch)
                peaks.append(round(float(np.linalg.norm(off, axis=1).max()), 4))
            info.update(onA=m["onA"], onB=m["onB"], deg=m["deg"], crown=peaks)
            ok = m["onA"] < 0.01 and m["onB"] < 0.01 and all(abs(x - want) < 0.05 for x in peaks)
        case(f"Surface Fillet G0 Chamfer ({mode}) between a dome and a leaning wall: on both, crown height {want}", ok, info)
        clean([D, W] + new)


for nm, fn in (("bad_picks", bad_picks), ("rounds", rounds), ("blends", blends), ("bridge", bridge), ("closed_cos", closed_cos),
               ("reruns", reruns), ("ball_corners", ball_corners), ("symmetric", symmetric), ("multi_mixed", multi_mixed), ("profile_curved", profile_curved),
               ("panel_ring_history", panel_ring_history), ("chamfer_curved", chamfer_curved)):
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
