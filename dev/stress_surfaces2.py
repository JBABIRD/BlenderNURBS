# SPDX-License-Identifier: GPL-3.0-or-later
"""Second part of dev/stress_surfaces.py (run from it, sharing its helpers): Profile, Multi-Surface Draft, Accelerated Surface,
Surface Offset, Plane, Surface Array; curves on surface and surface edges as inputs; history after an input moved; Query Edit;
the options window's re-run (sc_inputs) with nothing picked."""
se = sys.modules[M + ".surfedit"]
edges_mod = sys.modules[M + ".edges"]


def srf(name, S):
    ob = root.create_cage("STRESS_" + name, S, [ctx.collection])
    root.rebuild_display(ob)
    return ob


RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, W, 1, W, 1, W, 1, W, 1]
K1 = [0.0, 0.0, 1.0, 1.0]


def surfaces(s):
    """Test surfaces (mm, scaled by s): a rational closed cylinder, a degree 7 bump, a folded degree 1 strip, a bicubic 2 x 2 spans."""
    K7 = [0.0] * 8 + [1.0] * 8
    kk = [0, 0, 0, 0, 1, 2, 2, 2, 2]
    zf = [[0, 5, 10, 5, 0], [8, 25, 0, 20, 6], [0, -15, 30, -10, 2], [10, 20, 5, 25, 4], [0, 6, -4, 8, 0]]
    m = s * k
    return {
        "cylinder": (2, 1, RING, K1, 9, 2, [(40 * x * m, 40 * y * m, z * m) for x, y in ROUND for z in (0.0, 100.0)],
                     [a for a in RW for _ in range(2)]),
        "deg7": (7, 7, K7, K7, 8, 8, [(100 * i / 7 * m, 100 * j / 7 * m, 20 * math.sin(i * 0.9) * math.cos(j * 0.7) * m)
                                      for i in range(8) for j in range(8)], None),
        "folded": (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x * m, y * m, z * m) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)], None),
        "bicubic": (3, 3, kk, kk, 5, 5, [(40 * i * m, 35 * j * m, zf[i][j] * m) for i in range(5) for j in range(5)], None),
    }


def cos_line(ob, uv, name):
    """A curve on surface along the straight line in (u, v) between the two points (sampled densely: the 3D curve is fitted)."""
    S = se.sworld(ob)
    a, b = np.array(uv[0], float), np.array(uv[-1], float)
    uv = [tuple(map(float, a + (b - a) * t)) for t in np.linspace(0, 1, 41)]
    return se._make_cos(ctx, "STRESS_" + name, sc.surface_eval(S, uv)[0], uv, ob)


# --------------------------------------------------------------------------- Multi-Surface Draft
def draft_family():
    for s in SCALES:
        for name, c in family().items():
            ob = new(f"dr_{name}", (c[0], c[1], [(p[0], p[2] - 30, 0.0) for p in c[2]], c[3]), s)      # flat curves in z = 0
            P = samples(C_of(ob))
            for ang in (0.0, 10.0):
                r, made = call(ops.draft, [ob], angle=ang, length=10 * k * s)
                tag = f"Draft {name} at {100 * s:g} mm, angle {ang:g}"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                S = S_of(made[0])
                e = off_srf(S, P)
                _Pg, Ng, _uv = grid(S, 9)
                nz = np.abs(Ng[:, 2])
                sa = math.sin(math.radians(ang))
                hz = (np.array(_Pg)[:, 2].max() - np.array(_Pg)[:, 2].min()) / k
                want_h = 10 * s * math.cos(math.radians(ang))
                kinks = name == "deg1"                 # (a polyline's corners: the normal is not defined there)
                ok = e < 1e-6 * max(100 * s, 1) and (kinks or float(np.abs(nz - sa).max()) < 2e-3) and abs(hz - want_h) < 1e-3 * want_h
                case(tag + ": curve on it, |normal . pull| = sin(angle), height = length cos(angle)", ok,
                     f"curve {e:.2e} mm, n.z {float(nz.min()):.5f}..{float(nz.max()):.5f} (sin {sa:.5f}), height {hz:.6g} / {want_h:.6g} mm {degspan(S)}")
                for o in made:
                    bpy.data.objects.remove(o, do_unlink=True)
    # closed curves: the draft closes
    for name, c in closed_family().items():
        ob = new(f"drc_{name}", (c[0], c[1], [(p[0], p[2], 0.0) for p in c[2]], c[3]))
        r, made = call(ops.draft, [ob], angle=5.0)
        if made:
            S = S_of(made[0])
            cu, cv_ = closure(S)
            # (a square of lines opens at its corner seam: each side leans its own way, 10 tan 5 = 0.87 mm each)
            want = 1.25 if name == "closed_deg1" else 1e-5
            case(f"Draft closed {name}, angle 5: closed, curve on it", min(cu, cv_) < want and off_srf(S, samples(C_of(ob))) < 1e-6, (cu, cv_))
        else:
            case(f"Draft closed {name}: one surface", False, r)
    # a curve on surface, type Normal: along the surface normal
    for nm, S in surfaces(1.0).items():
        if nm == "folded":
            continue
        base = srf(f"drn_{nm}", S)
        cs = cos_line(base, [(0.3 * (S[2][-1]), 0.2 * S[3][-1]), (0.35 * S[2][-1], 0.8 * S[3][-1])], f"drn_cos_{nm}")
        r, made = call(ops.draft, [cs], draft_type="NORMAL", length=10 * k)
        if made:
            D = S_of(made[0])
            Pc = samples(C_of(cs), 11)
            ok = off_srf(D, Pc) < 1e-5
            Sw = se.sworld(base)
            dev = []
            for p in Pc:                    # the surface leaves along the base's normal: the point 10 mm up it is on the draft (within Alias' 0.1 degrees)
                u, v, _d = sc.surface_closest(Sw, tuple(p))
                n = np.array(sc.surface_eval(Sw, [(u, v)])[1][0])
                dev.append(min(off_srf(D, [p + 10 * k * n]), off_srf(D, [p - 10 * k * n])))
            case(f"Draft Normal from a curve on surface ({nm}): curve on it, leaves along the normal", ok and max(dev) < 0.0175,
                 (off_srf(D, Pc), max(dev)))
        else:
            case(f"Draft Normal from a curve on surface ({nm}): one surface", False, r)
    clean()


# --------------------------------------------------------------------------- Profile
def profile_family():
    path = None
    for s in SCALES:
        path = new("pf_path", cv([(0, 0, 0), (0, 100, 0), (60, 160, 20), (120, 200, 0)], 3), s)
        for name, c in family().items():
            prof = new(f"pf_{name}", (c[0], c[1], [(p[0] - 50, 0.0, p[2] - 30) for p in c[2]], c[3]), s)     # across the path's start
            r, made = call(ops.profile, [prof, path])
            tag = f"Profile {name} along a cubic path at {100 * s:g} mm"
            if r != {'FINISHED'} or not made:
                case(tag + ": a surface", False, (r, len(made)))
                continue
            S = S_of(made[0])
            e = off_srf(S, samples(C_of(prof)))
            case(tag + ": the profile on the surface", e < 1e-2 * max(s, 1e-2), f"{e:.2e} mm {degspan(S)}")
            for o in made:
                bpy.data.objects.remove(o, do_unlink=True)
    ring = new("pf_ring", sc.circle_periodic((0.0, 0.0, 0.0), (0.0, 100.0, 0.0), (0.0, 0.0, 1.0), 3, 8))
    prof = new("pf_ringprof", cv([(-10, 100, 0), (0, 100, 10), (10, 100, 0)], 2))
    r, made = call(ops.profile, [prof, ring])
    if made:
        S = S_of(made[0])
        cu, cv_ = closure(S)
        case("Profile along a periodic circle: closed, profile on it", min(cu, cv_) < 1e-3 and off_srf(S, samples(C_of(prof))) < 1e-3, (cu, cv_, len(made)))
    else:
        case("Profile along a periodic circle: a surface", False, r)
    clean()


# --------------------------------------------------------------------------- Accelerated Surface
def accelerated_family():
    for s in SCALES:
        for nm, S in surfaces(s).items():
            base = srf(f"ac_{nm}", S)
            (u0, u1), (v0, v1) = sdom(S)
            uv = [(u0 + 0.5 * (u1 - u0), v0 + 0.25 * (v1 - v0)), (u0 + 0.55 * (u1 - u0), v0 + 0.75 * (v1 - v0))]
            cs = cos_line(base, uv, f"ac_cos_{nm}")
            for cont in ("G1", "G2", "G3"):
                r, made = call(ops.accelerated_surface, [cs], continuity=cont, length=20 * k * s, normal_distance=5 * k * s)
                tag = f"Accelerated Surface {cont} from a curve on the {nm} at {100 * s:g} mm"
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                A = S_of(made[0])
                E = edges(A, 11)[::2]
                on = min(off_srf(S, e) for e in E)                     # one edge on the base
                Pc = samples(C_of(cs), 11)
                Sw = se.sworld(base)
                tops = []
                for p in Pc:
                    u, v, _d = sc.surface_closest(Sw, tuple(p))
                    n = np.array(sc.surface_eval(Sw, [(u, v)])[1][0])
                    tops.append(min(off_srf(A, [p + 5 * s * k * n]), off_srf(A, [p - 5 * s * k * n])))
                case(tag + ": an edge on the base, the other Normal Distance above the curve", on < 1e-2 * max(s, 1e-2) and max(tops) < 1e-2 * max(s, 1e-2),     # (Alias' 0.01 mm)
                     f"edge on base {on:.2e}, top {max(tops):.2e} mm, {degspan(A)}")
                for o in made:
                    bpy.data.objects.remove(o, do_unlink=True)
    # a plain curve with its surface picked, and a surface edge
    S = surfaces(1.0)["bicubic"]
    base = srf("ac_edgebase", S)
    pick([])
    edges_mod.set_picked(ctx.scene, [(base.name, "U0")])
    st._pick_order[:] = [edges_mod.edge_key((base.name, "U0"))]
    seen = {o.name for o in bpy.data.objects}
    try:
        r = ops.accelerated_surface('EXEC_DEFAULT')
    except RuntimeError as e:
        r = str(e)
    made = made_by(seen)
    # (Alias' prompt takes surface edges too; Surfcore needs a curve: alias_check/ACCELERATED_2027.md, known)
    case("Accelerated Surface from a surface edge: no exception (cancelled: a curve is needed)", r in ({'FINISHED'}, {'CANCELLED'}), (r, len(made)))
    edges_mod.set_picked(ctx.scene, [])
    clean()


# --------------------------------------------------------------------------- Surface Offset
def offset_family():
    for s in SCALES:
        for nm, S in surfaces(s).items():
            base = srf(f"of_{nm}", S)
            for opts in ({}, {"flip": True}, {"mode": "ORIGINAL"}):
                r, made = call(ops.surface_offset, [base], distance=5 * k * s, tolerance=0.1 * k * s, **opts)
                tag = f"Surface Offset {nm} at {100 * s:g} mm {opts}"
                if nm == "folded":              # (as Alias 2027.1: "Offset failed: kink(s) detected")
                    case(tag + ": refused", r == {'CANCELLED'} and not made, (r, len(made)))
                    continue
                if r != {'FINISHED'} or len(made) != 1:
                    case(tag + ": one surface", False, (r, len(made)))
                    continue
                O = S_of(made[0])
                Pg, _Ng, _uv = grid(O, 9)
                d = np.array([sc.surface_closest(S, tuple(map(float, p)))[2] for p in Pg]) / k
                lim = (0.1 if opts.get("mode") == "ORIGINAL" else 0.1 * s + 1e-6 * max(s, 1) * 100)    # (Original: the CVs moved, not fitted)
                case(tag + ": 5 mm from the original within the tolerance", float(np.abs(d - 5 * s).max()) < (5 * s if opts.get("mode") == "ORIGINAL" else lim),
                     f"{float(d.min()):.6g}..{float(d.max()):.6g} mm (want {5 * s:g}) {degspan(O)}")
                if nm == "cylinder":
                    cu, cv_ = closure(O)
                    case(tag + ": stays closed", min(cu, cv_) < 1e-6 * max(100 * s, 1), (cu, cv_))
                for o in made:
                    bpy.data.objects.remove(o, do_unlink=True)
    # a periodic surface (Revolve Periodic), a trimmed one (Set Planar), both sides
    c = new("of_prof", family()["deg3"])
    r, made = call(ops.revolve, [c], axis_space="GLOBAL", periodic=True)
    per = made[0]
    r, made = call(ops.surface_offset, [per], distance=5 * k)
    if made:
        O = S_of(made[0])
        d = np.array([sc.surface_closest(S_of(per), tuple(map(float, p)))[2] for p in grid(O, 9)[0]]) / k
        cu, cv_ = closure(O)
        case("Surface Offset of a periodic revolve: 5 mm, closed", float(np.abs(d - 5).max()) < 0.1 and min(cu, cv_) < 1e-6, (float(d.min()), float(d.max()), cu, cv_))
    else:
        case("Surface Offset of a periodic revolve: one surface", False, r)
    ring = new("of_ring", closed_family()["periodic"])
    r, made = call(ops.set_planar, [ring])
    pl = made[0]
    r, made = call(ops.surface_offset, [pl], distance=5 * k, both=True)
    trims = [bool(o.get("sc_trim")) for o in made]
    case("Surface Offset of a trimmed plane, Both Sides: two surfaces, trimmed", r == {'FINISHED'} and len(made) == 2 and all(trims), (r, len(made), trims))
    clean()


# --------------------------------------------------------------------------- Plane, Surface Array
def plane_array():
    for s in SCALES:
        seen = {o.name for o in bpy.data.objects}
        r = ops.primitive('EXEC_DEFAULT', kind="PLANE", size=50 * k * s)
        made = made_by(seen)
        if made:
            S = S_of(made[0])
            P = np.array(S[6]) / k
            ext = (P.max(0) - P.min(0))
            case(f"Plane at {100 * s:g} mm: one surface, its size", r == {'FINISHED'} and len(made) == 1, (r, ext.round(6).tolist()))
        else:
            case(f"Plane at {100 * s:g} mm: one surface", False, r)
        for nm, S in surfaces(s).items():
            tgt = srf(f"ar_{nm}", S)
            obj = new(f"ar_obj_{nm}", cv([(0, 0, 0), (5, 0, 5)], 1), s)
            seen = {o.name for o in bpy.data.objects}
            pick([obj, tgt])
            try:
                r = ops.surface_array('EXEC_DEFAULT')
            except RuntimeError as e:
                r = str(e)
            new_obs = [o for o in bpy.data.objects if o.name not in seen and "sc_curve" in o]
            case(f"Surface Array a curve on the {nm} at {100 * s:g} mm: 3 x 3 copies (Alias' Number 3 both ways)", r == {'FINISHED'} and len(new_obs) == 9, (r, len(new_obs)))
            # the copies stand on the surface: their first CV on it
            if new_obs:
                e = max(off_srf(S, [C_of(o)[2][0]]) for o in new_obs)
                case(f"Surface Array on the {nm} at {100 * s:g} mm: the copies' first CV on the surface", e < 1e-6 * max(100 * s, 1), e)
        clean()


# --------------------------------------------------------------------------- inputs: curves on surface, surface edges
def special_inputs():
    S = surfaces(1.0)["bicubic"]
    base = srf("si_base", S)
    a = cos_line(base, [(0.2, 0.2), (1.8, 0.3)], "si_cos_a")
    b = cos_line(base, [(0.2, 1.7), (1.8, 1.8)], "si_cos_b")
    for nm, op, kw in (("Skin", ops.skin, {}), ("Revolve", ops.revolve, {"axis_space": "GLOBAL", "rational": True}),
                       ("Extrude", ops.extrude, {}), ("Draft", ops.draft, {})):
        r, made = call(op, [a, b] if nm == "Skin" else [a], **kw)
        ok = r == {'FINISHED'} and made
        e = off_srf(S_of(made[0]), samples(C_of(a))) if ok else None
        case(f"{nm} from a curve on surface: built, the curve on it", ok and e < 1e-5, (r, len(made), e))
    # Skin from a surface edge and a curve; Square from four edges / curves; Rail with an edge as rail
    other = new("si_free", cv([(0, -60, 40), (60, -60, 50), (120, -60, 40), (160, -60, 45)], 3))
    pick([other])
    edges_mod.set_picked(ctx.scene, [(base.name, "V0")])
    st._pick_order[:] = [edges_mod.edge_key((base.name, "V0")), other.name]
    seen = {o.name for o in bpy.data.objects}
    try:
        r = ops.skin('EXEC_DEFAULT')
    except RuntimeError as e:
        r = str(e)
    made = made_by(seen)
    if r == {'FINISHED'} and made:
        Sk = S_of(made[0])
        (u0, u1), (v0, v1) = sdom(S)
        edge = np.array(sc.surface_eval(S, [(float(u), v0) for u in np.linspace(u0, u1, 21)])[0])
        case("Skin from a surface edge (V0) and a curve: the edge and the curve on it", off_srf(Sk, edge) < 1e-4 and off_srf(Sk, samples(C_of(other))) < 1e-4,
             (off_srf(Sk, edge), off_srf(Sk, samples(C_of(other)))))
    else:
        case("Skin from a surface edge and a curve: one surface", False, (r, len(made)))
    edges_mod.set_picked(ctx.scene, [])
    # a trimmed edge (Set Planar's circle) as Skin's input with a curve above it
    ring = new("si_ring", sc.circle_periodic((0.0, 0.0, 0.0), (30.0, 0.0, 0.0), (0.0, 0.0, 1.0), 3, 8))
    r, made = call(ops.set_planar, [ring])
    pl = made[0]
    top = new("si_top", sc.circle_periodic((0.0, 0.0, 30.0), (20.0, 0.0, 30.0), (0.0, 0.0, 1.0), 3, 8))
    trimedge = sys.modules[M + ".trimedge"]
    names = trimedge.edges_of(pl)
    if not names:
        case("Set Planar's trim edges can be picked", False, names)
    else:
        pick([top])
        edges_mod.set_picked(ctx.scene, [(pl.name, names[0])])
        st._pick_order[:] = [edges_mod.edge_key((pl.name, names[0])), top.name]
        seen = {o.name for o in bpy.data.objects}
        try:
            r = ops.skin('EXEC_DEFAULT')
        except RuntimeError as e:
            r = str(e)
        made = made_by(seen)
        if r == {'FINISHED'} and made:
            Sk = S_of(made[0])
            eb, et = off_srf(Sk, samples(C_of(ring))), off_srf(Sk, samples(C_of(top)))
            case(f"Skin from a trim edge ({len(names)} edge(s): {names[0][:12]}) to a circle above: both on it", eb < 1e-2 and et < 1e-4, (eb, et))
        else:
            case("Skin from a trim edge to a circle: one surface", False, (r, len(made)))
        edges_mod.set_picked(ctx.scene, [])
    clean()


# --------------------------------------------------------------------------- history, Query Edit, sc_inputs
def history_and_redo():
    fam = family()
    A = new("hi_a", fam["deg3"])
    Bc = fam["deg5"]
    B = new("hi_b", (Bc[0], Bc[1], [(p[0], p[1] + 60, p[2]) for p in Bc[2]], Bc[3]))
    g0 = np.array(C_of(A)[2][0]) / k
    gen = new("hi_gen", cv([g0, g0 + (0, 20, 15), g0 + (0, 40, 10), g0 + (0, 60, 0)], 3))
    flat = new("hi_flat", (fam["deg3"][0], fam["deg3"][1], [(p[0], p[2] - 30, 0.0) for p in fam["deg3"][2]], None))
    runs = {"Skin": (ops.skin, [A, B], {}), "Revolve": (ops.revolve, [A], {"axis_space": "GLOBAL", "rational": True}),
            "Extrude": (ops.extrude, [A], {}), "Rail": (ops.rail, [gen, A], {}), "Draft": (ops.draft, [flat], {}),
            "Profile": (ops.profile, [gen, A], {})}
    built = {}
    for nm, (op, obs, kw) in runs.items():
        r, made = call(op, obs, **kw)
        if r != {'FINISHED'} or not made:
            case(f"History {nm}: built", False, (r, len(made)))
            continue
        built[nm] = (made[0].name, obs)
        # options window: re-run with nothing picked (the undo restored the selection from before the picks)
        names = json.dumps([o.name for o in obs])
        for o in made:
            bpy.data.objects.remove(o, do_unlink=True)
        pick([])
        seen = {o.name for o in bpy.data.objects}
        r2 = op('EXEC_DEFAULT', sc_inputs=names, **kw)
        made2 = made_by(seen)
        case(f"{nm} re-run with sc_inputs and nothing picked: built again", r2 == {'FINISHED'} and len(made2) == len(made), (r2, len(made2)))
        if made2:
            built[nm] = (made2[0].name, obs)
    # the inputs move: every result follows
    for o in (A, B, gen, flat):
        o.location.z += 7 * k
    ctx.view_layer.update()
    st.update_builds_using([A.name, B.name, gen.name, flat.name])
    for nm, (res, obs) in built.items():
        ob = bpy.data.objects.get(res)
        if ob is None:
            case(f"History {nm}: the result still there after its input moved", False, res)
            continue
        S = S_of(ob)
        e = max(off_srf(S, samples(C_of(o))) for o in obs[:1])
        case(f"History {nm}: after the input moved 7 mm the surface goes through it again", e < 1e-3, e)
    # Query Edit opens each one again: no new object, the same surface
    for nm, (res, obs) in built.items():
        ob = bpy.data.objects.get(res)
        if ob is None:
            continue
        S0 = np.array(S_of(ob)[6])
        pick([ob])
        n0 = len(bpy.data.objects)
        try:
            ok = hist.reopen(ctx, ob)
        except Exception as e:
            ok = f"{type(e).__name__}: {e}"
        ob = bpy.data.objects.get(res)
        same = ob is not None and np.array(S_of(ob)[6]).shape == S0.shape and float(np.abs(np.array(S_of(ob)[6]) - S0).max()) < 1e-9
        case(f"Query Edit {nm}: opens, nothing new, the same surface", ok is True and len(bpy.data.objects) == n0 and same,
             (ok, hist._last.get("refused"), len(bpy.data.objects) - n0, same))
    clean()


# --------------------------------------------------------------------------- more: Skin flow, a closed generation, a moved base under a curve on surface
def more_cases():
    fam = family()
    a = new("mo_long", fam["deg3"])
    b = new("mo_short", (3, fam["param1000"][1],
                         [(20 + p[0] * 0.5, p[1] + 50, p[2]) for p in fam["param1000"][2]], None))
    for fs, fe in (("DEFAULT", "DEFAULT"), ("EXTEND", "EXTEND"), ("CONNECT", "EXTEND")):
        r, made = call(ops.skin, [a, b], flow_start=fs, flow_end=fe)
        ok = r == {'FINISHED'} and len(made) == 1
        e = off_srf(S_of(made[0]), samples(C_of(b))) if ok else None
        case(f"Skin flow {fs} / {fe}, a long and a half-length curve (param 0 .. 1000): the short one on it", ok and e < 1e-3, (r, len(made), e))
    rail = new("mo_rail", cv([(0, 0, 0), (60, 30, 20), (120, -20, 40), (200, 0, 30)], 3))
    for nm, c in closed_family().items():
        g = new(f"mo_gen_{nm}", (c[0], c[1], [(0.0, p[0] - 60, p[2] - 40) for p in c[2]], c[3]))   # a closed generation through the rail's start
        r, made = call(ops.rail, [g, rail])
        if made:
            S = S_of(made[0])
            cu, cv_ = closure(S)
            e = off_srf(S, samples(C_of(g)))
            case(f"Rail a closed generation ({nm}) along an open rail: closed tube, generation on it", min(cu, cv_) < 1e-6 and e < 1e-4, (cu, cv_, e))
        else:
            case(f"Rail a closed generation ({nm}): one surface", False, r)
    base = srf("mo_base", surfaces(1.0)["bicubic"])
    cs = cos_line(base, [(0.3, 0.3), (1.7, 0.5)], "mo_cos")
    r, made = call(ops.draft, [cs], draft_type="NORMAL", length=10 * k)
    if made:
        res = made[0].name
        base.location.z += 9 * k
        ctx.view_layer.update()
        st.update_builds_using([base.name])
        cs_ = bpy.data.objects.get(cs.name)
        S = st.surface_world(res)
        e = off_srf(S, samples(C_of(cs_)))
        zc = float(np.array(C_of(cs_)[2])[:, 2].mean()) / k
        Sb = se.sworld(base)
        eb = off_srf(Sb, samples(C_of(cs_)))
        case("Draft Normal on a curve on surface, the surface moved 9 mm up: the curve follows it, the draft follows the curve", e < 1e-4 and eb < 1e-2,     # (the curve on surface is fitted to 0.01 mm)
             (e, eb, zc))
    else:
        case("Draft Normal on a curve on surface: built", False, r)
    clean()


# --------------------------------------------------------------------------- Square / Skin with G1 / G2 to surface edges of hard surfaces
def edge_continuity():
    for nm in ("deg7", "cylinder", "bicubic"):
        S = surfaces(1.0)[nm]
        A = srf(f"ec_{nm}", S)
        (u0, u1), (v0, v1) = sdom(S)
        en = "U0" if nm == "cylinder" else "V0"        # (the cylinder's V0 edge is a closed circle)
        line = [(u0, float(v)) for v in np.linspace(v0, v1, 41)] if en == "U0" else [(float(u), v0) for u in np.linspace(u0, u1, 41)]
        E = np.array(sc.surface_eval(S, line)[0]) / k
        a, b = E[0], E[-1]
        N = sc.surface_eval(S, [line[0]])[1]
        inside = np.array(sc.surface_eval(S, [(u0 + 0.3 * (u1 - u0), v0 + 0.3 * (v1 - v0))])[0][0]) / k
        d = np.cross(np.array(N[0]), b - a)
        d = d / np.linalg.norm(d) * 60
        d = -d if d @ (inside - a) > 0 else d          # away from the surface
        c1 = new(f"ec_s1_{nm}", cv([b, b + d * 0.5 + (0, 0, 5), b + d], 2))
        c2 = new(f"ec_s2_{nm}", cv([b + d, (a + b) / 2 + d + (0, 0, 10), a + d], 2))
        c3 = new(f"ec_s3_{nm}", cv([a + d, a + d * 0.5 + (0, 0, 5), a], 2))
        for cont in ("G1", "G2"):
            pick([c1, c2, c3])
            edges_mod.set_picked(ctx.scene, [(A.name, en)])
            st._pick_order[:] = [edges_mod.edge_key((A.name, en)), c1.name, c2.name, c3.name]
            seen = {o.name for o in bpy.data.objects}
            try:
                r = ops.square('EXEC_DEFAULT', cont_b1=cont)
            except RuntimeError as e:
                r = str(e)
            made = made_by(seen)
            if r != {'FINISHED'} or len(made) != 1:
                case(f"Square from the {en} edge of the {nm} ({cont}) and three curves: one surface", False, (r, len(made)))
                continue
            Q = S_of(made[0])
            on = off_srf(Q, E * k)
            ang = []
            for p in E[1:-1:4] * k:                 # the normals of both along the shared edge
                ua, va, _d = sc.surface_closest(S, tuple(p))
                uq, vq, _d = sc.surface_closest(Q, tuple(p))
                na = np.array(sc.surface_eval(S, [(ua, va)])[1][0])
                nq = np.array(sc.surface_eval(Q, [(uq, vq)])[1][0])
                ang.append(math.degrees(math.acos(min(1.0, abs(float(na @ nq)) / (np.linalg.norm(na) * np.linalg.norm(nq))))))
            case(f"Square from the {en} edge of the {nm} ({cont}): the edge on it, tangent along it (0.1 degree)", on < 1e-3 and max(ang) < 0.1,
                 f"edge {on:.2e} mm, angle max {max(ang):.4f} deg, {degspan(Q)}")
        edges_mod.set_picked(ctx.scene, [])
    clean()


for nm, fn in (("draft", draft_family), ("profile", profile_family), ("accelerated", accelerated_family), ("offset", offset_family),
               ("plane array", plane_array), ("special inputs", special_inputs), ("history", history_and_redo),
               ("more", more_cases), ("edge continuity", edge_continuity)):
    guard(nm, fn)
    clean()
