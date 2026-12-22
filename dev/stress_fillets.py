# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Surface Fillet (constant radius) on hard inputs: surfaces meeting at 5 .. 175 degrees, curved, doubly curved,
rational, degree 1 and 7 inputs, a closed cylinder on a plate, trimmed inputs, surfaces that do not meet or only touch, radii too
large for the parts, 0.1 mm and 10 m parts, nothing or the wrong kind picked, the options window's re-run (sc_inputs), history after
an input moves, Query Edit. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_fillets.py

Measures the result itself (contacts on the inputs, G1 at the contacts, the radius of the circular section) and prints
STRESS PASS / STRESS FAIL per case; removes what it made."""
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
st = sys.modules[M + ".surftools"]
hi = sys.modules[M + ".history"]
ops = bpy.ops.surfcore
OUT = []
before = {o.name for o in bpy.data.objects}
before_cols = {c.name for c in bpy.data.collections}
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_fillets.log")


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
MADE = []


def srf(name, S, loops=None):
    ob = root.create_cage("STRESS_f_" + name, S, [ctx.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    root.rebuild_display(ob)
    MADE.append(ob.name)
    return ob


def quad(name, pts, s=1.0, loops=None):
    """A bilinear patch through four corners (mm, times s): (u0 v0), (u0 v1), (u1 v0), (u1 v1)."""
    return srf(name, (1, 1, K1, K1, 2, 2, [tuple(c * s * k for c in p) for p in pts], None), loops)


def wall_at(name, a_deg, s=1.0, lo=-40.0, hi_=150.0, y=(0.0, 100.0)):
    """A plate through the line x = 0, z = 0 at a_deg to the floor's +x half; its normal into that wedge."""
    a = math.radians(a_deg)
    d = np.array([math.cos(a), 0.0, math.sin(a)])
    P = [tuple(t * d + np.array([0.0, yy, 0.0])) for yy in y for t in (lo, hi_)]
    return quad(name, P, s)


def floor(name, s=1.0, x=(-150.0, 150.0), y=(0.0, 100.0), z=0.0, loops=None):
    return quad(name, [(x[0], y[0], z), (x[0], y[1], z), (x[1], y[0], z), (x[1], y[1], z)], s, loops)


def cylinder(name, R=40.0, H=100.0, z0=-30.0):
    return srf(name, (2, 1, RING, K1, 9, 2, [(R * x * k, R * y * k, (z0 + z) * k) for x, y in ROUND for z in (0.0, H)],
                      [a for a in RW for _ in range(2)]))


def dome(name, deg=3, n=4, size=200.0, h=30.0, z0=0.0):
    K = [0.0] * (deg + 1) + [1.0] * (deg + 1) if n == deg + 1 else None
    pts = [(-size / 2 + size * i / (n - 1), -size / 2 + size * j / (n - 1),
            z0 + h * math.sin(math.pi * i / (n - 1)) * math.sin(math.pi * j / (n - 1))) for i in range(n) for j in range(n)]
    return srf(name, (deg, deg, K, K, n, n, [tuple(c * k for c in p) for p in pts], None))


def clean(obs):
    for o in obs:
        n = o if isinstance(o, str) else getattr(o, "name", None)
        ob = bpy.data.objects.get(n) if n else None
        if ob is None:
            continue
        for ch in list(ob.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(ob)


def run_op(op, **kw):
    seen = {o.name for o in bpy.data.objects}
    try:
        r = op('EXEC_DEFAULT', **kw)
    except Exception as e:                          # a Python error in the tool: RuntimeError from bpy.ops
        r = {"ERROR": f"{type(e).__name__}: {str(e).strip().splitlines()[-1] if str(e).strip() else ''}"}
    new = [o for o in bpy.data.objects if o.name not in seen and o.parent is None]
    MADE.extend(o.name for o in new)
    return r, new


def surfs(new):
    return [o for o in new if "sc_surface" in o]


def dist(S, p):
    return sc.surface_closest(S, tuple(float(c) for c in p))[2] / k


def dist_in(S, p):
    """The distance to S, None where the closest point is on S's natural edge (the fillet runs on beyond that input: Alias'
    fillets run as far as either input reaches, alias_check/BALL_CORNER_2027.md)."""
    u, v, d = sc.surface_closest(S, tuple(float(c) for c in p))
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    if min(abs(u - ku[du]), abs(u - ku[-du - 1]), abs(v - kv[dv]), abs(v - kv[-dv - 1])) < 1e-9 and d / k > 1e-3:
        return None
    return d / k


def boundary(F, n=9):
    du, dv, ku, kv = F[0], F[1], F[2], F[3]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    us, vs = np.linspace(u0, u1, n), np.linspace(v0, v1, n)
    return {"u0": [(u0, v) for v in vs], "u1": [(u1, v) for v in vs], "v0": [(u, v0) for u in us], "v1": [(u, v1) for u in us]}


def measure(Fo, A, B, r=None):
    """Contacts of fillet Fo on A and B (mm), the angle of the normals there (deg), the section's radius spread (circular)."""
    F = st.surface_world(Fo.name)
    SA, SB = st.surface_world(A.name), st.surface_world(B.name)
    E = boundary(F)
    pts = {e: np.array(sc.surface_eval(F, uv)[0]) for e, uv in E.items()}
    def worst(S, P):
        d = [x for x in (dist_in(S, p) for p in P) if x is not None]
        return max(d) if len(d) >= 3 else 9e9
    da = {e: worst(SA, P) for e, P in pts.items()}
    db = {e: worst(SB, P) for e, P in pts.items()}
    ea = min(da, key=da.get)
    eb = min((e for e in db if e != ea), key=db.get)
    out = {"onA": round(da[ea], 5), "onB": round(db[eb], 5), "deg": (F[0], F[1])}
    ang = 0.0
    for e, S in ((ea, SA), (eb, SB)):
        P, N = sc.surface_eval(F, E[e])
        for p, nf in zip(P, N):
            if dist_in(S, p) is None:
                continue
            u, v, _d = sc.surface_closest(S, tuple(p))
            ns = sc.surface_eval(S, [(u, v)])[1][0]
            ang = max(ang, math.degrees(math.acos(min(1.0, abs(float(np.dot(nf, ns)))))))
    out["g1"] = round(ang, 4)
    if r is not None:                               # circular section: every point r from the circle's centre
        across_v = ea[0] == "v"
        du, dv, ku, kv = F[0], F[1], F[2], F[3]
        spread = 0.0
        for t in (0.1, 0.5, 0.9):
            if across_v:
                u = ku[du] + t * (ku[-du - 1] - ku[du])
                uv = [(u, v) for v in np.linspace(kv[dv], kv[-dv - 1], 11)]
            else:
                v = kv[dv] + t * (kv[-dv - 1] - kv[dv])
                uv = [(u, v) for u in np.linspace(ku[du], ku[-du - 1], 11)]
            P = np.array(sc.surface_eval(F, uv)[0]) / k
            a, b, c = P[0], P[5], P[-1]
            ab, ac = b - a, c - a
            n = np.cross(ab, ac)
            if np.linalg.norm(n) < 1e-12:
                spread = 9e9
                continue
            ctr = a + (np.cross(n, ab) * ac.dot(ac) + np.cross(ac, n) * ab.dot(ab)) / (2 * n.dot(n))
            rr = np.linalg.norm(P - ctr, axis=1)
            spread = max(spread, float(np.abs(rr - r).max()))
        out["r_err"] = round(spread, 5)
    return out


def fillet(A, B, **kw):
    pick([A, B])
    kw.setdefault("section", "G1_CIRCULAR")
    return run_op(ops.surface_fillet, **kw)


def good(m, tol=0.01, g1=0.05):
    return m["onA"] < tol and m["onB"] < tol and m["g1"] < g1 and m.get("r_err", 0) < tol


# --------------------------------------------------------------------------- angles between plates
def angles():
    for a in (5, 15, 30, 60, 90, 120, 150, 170, 175):
        F, W = floor(f"ang_floor{a}"), wall_at(f"ang_wall{a}", a)
        ctx.view_layer.update()
        r, new = fillet(F, W, radius=5 * k)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            m = measure(S[0], F, W, 5.0)
            info.update(m)
            E = boundary(st.surface_world(S[0].name))
            P = np.array(sc.surface_eval(st.surface_world(S[0].name), E["u0"] + E["u1"] + E["v0"] + E["v1"])[0]) / k
            xs = P[np.abs(P[:, 2]) < 1e-3][:, 0]
            want = 5.0 / math.tan(math.radians(a) / 2)
            info["floor_contact_x"] = round(float(xs.mean()), 4) if len(xs) else None
            info["want_x"] = round(want, 4)
            info["trims"] = ["sc_trim" in F, "sc_trim" in W]
            ok = good(m) and len(xs) and abs(float(xs.mean()) - want) < 0.01
        case(f"Surface Fillet G1 Circular r 5 between plates at {a} deg: contacts, G1, radius, floor contact at 5/tan(a/2)", ok, info)
        clean([F, W] + new)


# --------------------------------------------------------------------------- the default section on curved / rational / degree 7
def curved():
    D = dome("dome3")
    W = wall_at("dome_wall", 80, lo=-60, hi_=80, y=(-120, 120))
    ctx.view_layer.update()
    r, new = fillet(D, W, radius=8 * k)
    S = surfs(new)
    ok = r == {'FINISHED'} and len(S) == 1
    info = {"r": r, "n": len(S)}
    if ok:
        info.update(measure(S[0], D, W, 8.0))
        ok = good(info)
    case("Surface Fillet G1 Circular r 8: doubly curved dome (degree 3) against a leaning wall", ok, info)
    clean([D, W] + new)
    # degree 7 dome, default section (G1 Tangent, Center Radius 5)
    D = dome("dome7", deg=7, n=8)
    W = wall_at("dome7_wall", 100, lo=-60, hi_=80, y=(-120, 120))
    ctx.view_layer.update()
    pick([D, W])
    r, new = run_op(ops.surface_fillet)
    S = surfs(new)
    ok = r == {'FINISHED'} and len(S) == 1
    info = {"r": r, "n": len(S)}
    if ok:
        info.update(measure(S[0], D, W))
        ok = good(info)
    case("Surface Fillet defaults (G1 Tangent): degree 7 dome against a wall", ok, info)
    clean([D, W] + new)
    # rational closed cylinder standing on a plate (and through it)
    for flip in (False, True):
        C = cylinder("cyl")
        P = floor("cyl_floor", x=(-100, 100), y=(-100, 100))
        ctx.view_layer.update()
        r, new = fillet(C, P, radius=6 * k, flip_a=flip)
        S = surfs(new)
        ok = r == {'FINISHED'} and len(S) >= 1
        info = {"r": r, "n": len(S), "flip": flip}
        if ok:
            ms = [measure(s, C, P, 6.0) for s in S]
            info["m"] = ms
            rs = []
            for s in S:
                Q = np.array(sc.surface_eval(st.surface_world(s.name), [(u, v) for u in np.linspace(0, 1, 9) for v in (0.0, 1.0)])[0]) / k
                rs += [round(float(np.hypot(*q[:2])), 3) for q in Q if abs(q[2]) < 1e-3]
            info["floor_r"] = (min(rs), max(rs)) if rs else None
            want = 46.0 if not flip else 34.0
            ok = all(good(m) for m in ms) and rs and abs(min(rs) - want) < 0.01 and abs(max(rs) - want) < 0.01
            # the fillet closes around the cylinder: its ends meet
            if ok and len(S) == 1:
                F = st.surface_world(S[0].name)
                E = boundary(F)
                gaps = []
                for a_, b_ in (("u0", "u1"), ("v0", "v1")):
                    pa = np.array(sc.surface_eval(F, E[a_])[0]) / k
                    pb = np.array(sc.surface_eval(F, E[b_])[0]) / k
                    gaps.append(round(float(np.linalg.norm(pa - pb, axis=1).max()), 5))
                info["end_gap"] = min(gaps)
                ok = min(gaps) < 1e-3
        case(f"Surface Fillet G1 Circular r 6: rational closed cylinder through a plate ({'inside' if flip else 'outside'}), "
             "contact circle R 46 / 34, closed", ok, info)
        clean([C, P] + new)


# --------------------------------------------------------------------------- inputs that do not meet, too large radii, sizes
def odd():
    # a wall lifted 20 mm above the floor: they do not meet
    F = floor("gap_floor")
    W = quad("gap_wall", [(0, 0, 20), (0, 100, 20), (0, 0, 120), (0, 100, 120)])
    ctx.view_layer.update()
    r, new = fillet(F, W, radius=5 * k)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    if S:
        info.update(measure(S[0], F, W, 5.0))
    case("Surface Fillet: wall 20 mm above the floor (r 5): no exception; a result touches both or nothing is built",
         "ERROR" not in r and (not S or good(info)), info)
    clean([F, W] + new)
    # wall standing on the floor's edge (only touching), fillet r 5 inside
    F = floor("touch_floor", x=(0, 150))
    W = quad("touch_wall", [(0, 0, 0), (0, 100, 0), (0, 0, 100), (0, 100, 100)])
    ctx.view_layer.update()
    r, new = fillet(F, W, radius=5 * k)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    if S:
        info.update(measure(S[0], F, W, 5.0))
    case("Surface Fillet: wall standing on the floor's edge (touching), r 5", r == {'FINISHED'} and len(S) == 1 and good(info), info)
    clean([F, W] + new)
    # parallel plates (never meet)
    F = floor("par_floor")
    W = floor("par_top", z=30)
    ctx.view_layer.update()
    r, new = fillet(F, W, radius=5 * k)
    case("Surface Fillet: parallel plates 30 mm apart, r 5: no exception, nothing built", "ERROR" not in r and not surfs(new),
         {"r": r, "n": len(surfs(new))})
    clean([F, W] + new)
    # the radius larger than the parts
    for rad in (60.0, 200.0):
        F = floor(f"big_floor{rad}", x=(-50, 50))
        W = wall_at(f"big_wall{rad}", 90, lo=-20, hi_=50)
        ctx.view_layer.update()
        r, new = fillet(F, W, radius=rad * k)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        if S:
            info.update(measure(S[0], F, W, rad))
        case(f"Surface Fillet r {rad} on 50 mm parts: no exception; a result lies on both and is circular", "ERROR" not in r
             and (not S or good(info, tol=0.05)), info)
        clean([F, W] + new)
    # tiny and huge parts (the same corner at 0.001 x and 100 x: 0.1 mm wide and 10 m)
    for s in (0.001, 100.0):
        F = floor(f"size_floor{s}", s=s)
        W = wall_at(f"size_wall{s}", 70, s=s)
        ctx.view_layer.update()
        r, new = fillet(F, W, radius=5 * s * k)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            m = measure(S[0], F, W, 5.0 * s)
            info.update(m)
            ok = m["onA"] < 0.01 * max(s, 0.001) + 1e-6 and m["onB"] < 0.01 * max(s, 0.001) + 1e-6 and m["g1"] < 0.05 \
                and m["r_err"] < 0.01 * max(s, 0.01)
        case(f"Surface Fillet r {5 * s} mm on a {300 * s} mm corner (70 deg): contacts, G1, radius", ok, info)
        clean([F, W] + new)


# --------------------------------------------------------------------------- trimmed inputs, degree 1 folded, sections
def trimmed():
    # floor with a slanted trim edge crossing the fillet's path; a round hole in the wall's way
    loop = [[0, 0], [1, 0], [1, 0.7], [0, 0.3]]
    F = floor("tr_floor", loops=[loop])
    W = wall_at("tr_wall", 90)
    ctx.view_layer.update()
    r, new = fillet(F, W, radius=5 * k)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    ok = r == {'FINISHED'} and len(S) == 1
    if ok:
        info.update(measure(S[0], F, W, 5.0))
        Q = np.array(sc.surface_eval(st.surface_world(S[0].name), [(u, v) for u in np.linspace(0, 1, 11) for v in (0.0, 0.5, 1.0)])[0]) / k
        info["y"] = (round(float(Q[:, 1].min()), 3), round(float(Q[:, 1].max()), 3))
        disp = [c for c in F.children if c.type == 'MESH']
        info["floor_faces"] = len(disp[0].data.polygons) if disp else None
        # the floor's trim at x 0..150: y 0 .. 30 + 40 x/300 ... the fillet at x 5 must end where the floor's trim does (y ~ 50.7)
        ok = good(info) and info["floor_faces"]
    case("Surface Fillet on a floor with a slanted trim edge (trimmed input): contacts, G1, radius", ok, info)
    clean([F, W] + new)
    # degree 1 folded floor (a kink across the fillet)
    Fo = srf("fold", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x * k, y * k, z * k) for x, z in ((-150, 0), (0, 0), (150, 30))
                                                                  for y in (0, 100)][::1], None))
    Fo2 = srf("fold_y", (1, 1, K1, [0.0, 0.0, 0.5, 1.0, 1.0], 2, 3, [(x * k, y * k, z * k) for x in (-150, 150)
                                                                     for y, z in ((0, 0), (50, 10), (100, 0))], None))
    W = wall_at("fold_wall", 90)
    ctx.view_layer.update()
    r, new = fillet(Fo2, W, radius=5 * k)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    if S:
        info["m"] = [measure(s, Fo2, W, 5.0) for s in S]
    case("Surface Fillet on a degree 1 floor with a ridge across the fillet: no exception, contacts and radius on every piece",
         r == {'FINISHED'} and S and all(good(m, tol=0.05) for m in info["m"]), info)
    clean([Fo, Fo2, W] + new)
    # every section on a 60 deg corner: contacts and G1 (G0 chamfer: contacts only)
    for sec in ("G0_CHAMFER", "G1_CIRCULAR", "G1_TANGENT", "G2_CURVATURE", "G3_CURVATURE", "LEAD", "BIAS", "CURVATURE_ARC"):
        F, W = floor("sec_floor"), wall_at("sec_wall", 60)
        ctx.view_layer.update()
        r, new = fillet(F, W, radius=5 * k, section=sec)
        S = surfs(new)
        info = {"r": r, "n": len(S)}
        ok = r == {'FINISHED'} and len(S) == 1
        if ok:
            m = measure(S[0], F, W)
            info.update(m)
            ok = m["onA"] < 0.01 and m["onB"] < 0.01 and (sec == "G0_CHAMFER" or m["g1"] < 0.05)
        case(f"Surface Fillet {sec} on a 60 deg corner: contacts (and G1)", ok, info)
        clean([F, W] + new)


# --------------------------------------------------------------------------- picks, re-run, history, Query Edit
def picks():
    F, W = floor("pk_floor"), wall_at("pk_wall", 90)
    crv = G["mk"]("STRESS_f_crv", [(0, 0, 50), (50, 0, 60), (100, 0, 50)], 2)
    MADE.append(crv.name)
    me = bpy.data.meshes.new("STRESS_f_mesh")
    mo = bpy.data.objects.new("STRESS_f_mesh", me)
    ctx.collection.objects.link(mo)
    MADE.append(mo.name)
    ctx.view_layer.update()
    rs = {}
    for key, obs in (("nothing", []), ("one", [F]), ("curve+surface", [crv, F]), ("mesh+surface", [mo, F]), ("curve+two", [crv, F, W])):
        pick(obs)
        r, new = run_op(ops.surface_fillet)
        rs[key] = (r, len(new))
        clean(new)
    r, new = run_op(ops.surface_fillet, set_a=json.dumps([F.name]), set_b=json.dumps([F.name]))
    rs["same in both sets"] = (r, len(new))
    r, new = run_op(ops.surface_fillet, set_a=json.dumps(["no such"]), set_b=json.dumps([W.name]))
    rs["missing name"] = (r, len(new))
    ok = all("ERROR" not in r and n == 0 for key, (r, n) in rs.items() if key != "curve+two") and rs["curve+two"][1] == 1
    case("Surface Fillet with nothing / one / a curve / a mesh / a missing name picked: cancelled, nothing made; a curve beside two surfaces is left out", ok, rs)
    clean([crv, mo])
    # the options window's re-run: the fillet undone by hand (result removed, trims cleared), nothing picked, sc_inputs and sets given
    ctx.view_layer.update()
    r, new = fillet(F, W, radius=5 * k)
    m0 = measure(surfs(new)[0], F, W, 5.0) if surfs(new) else None
    clean(new)
    for o in (F, W):
        if "sc_trim" in o:
            del o["sc_trim"]
        root.rebuild_display(o)
    pick([])
    r2, new2 = run_op(ops.surface_fillet, section="G1_CIRCULAR", radius=8 * k, set_a=json.dumps([F.name]), set_b=json.dumps([W.name]))
    S2 = surfs(new2)
    m2 = measure(S2[0], F, W, 8.0) if S2 else None
    case("Surface Fillet re-run (options window) with nothing picked and radius 8: built from the remembered sets",
         m0 and good(m0) and r2 == {'FINISHED'} and len(S2) == 1 and good(m2), (m0, r2, m2))
    if S2:
        fo = S2[0]
        # history: the wall moves 7 mm along +x and turns a little; the fillet follows
        W.location.x += 7 * k
        ctx.view_layer.update()
        st.update_builds_using([W.name])
        ctx.view_layer.update()
        m3 = measure(fo, F, W, 8.0) if fo.name in bpy.data.objects else None
        case("Surface Fillet history: the wall moved 7 mm, the fillet still lies on both with radius 8", m3 and good(m3), m3)
        # Query Edit reopens it without change and without new objects
        P0 = np.array(st.surface_world(fo.name)[6])
        n0 = len(bpy.data.objects)
        opened = hi.reopen(ctx, fo)
        P1 = np.array(st.surface_world(fo.name)[6]) if fo.name in bpy.data.objects else None
        case("Surface Fillet Query Edit: opens, result unchanged, no new objects",
             opened and P1 is not None and P1.shape == P0.shape and float(np.abs(P1 - P0).max()) / k < 1e-6
             and len(bpy.data.objects) == n0, (opened, hi._last, len(bpy.data.objects) - n0))
        # trim type COS and OFF
    clean([F, W] + new2)
    for tt in ("COS", "OFF"):
        F, W = floor("tt_floor"), wall_at("tt_wall", 90)
        ctx.view_layer.update()
        r, new = fillet(F, W, radius=5 * k, trim_type=tt)
        cos_ = [o for o in new if "sc_cos" in o]
        case(f"Surface Fillet Trim Type {tt}: inputs untrimmed, {'two curves on surface' if tt == 'COS' else 'no curves'}",
             r == {'FINISHED'} and "sc_trim" not in F and "sc_trim" not in W and len(cos_) == (2 if tt == "COS" else 0),
             (r, len(new), len(cos_), "sc_trim" in F, "sc_trim" in W))
        clean([F, W] + new)


# --------------------------------------------------------------------------- two closed pipes, sets of two, the four quadrants
def more():
    A = cylinder("tA", R=30, H=200, z0=-100)
    B = srf("tB", (2, 1, RING, K1, 9, 2, [(x * k, 20 * c * k, 20 * s_ * k) for c, s_ in ROUND for x in (0.0, 150.0)],
                   [q for q in RW for _ in range(2)]))
    ctx.view_layer.update()
    r, new = fillet(A, B, radius=5 * k)
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    ok = r == {'FINISHED'} and len(S) >= 1
    if ok:
        info["m"] = [measure(s, A, B, 5.0) for s in S]
        ok = all(good(m) for m in info["m"])
    case("Surface Fillet G1 Circular r 5 where a pipe R 20 leaves a pipe R 30 (both closed, rational): contacts, G1, radius", ok, info)
    clean([A, B] + new)
    # the floor in two pieces (set 1), a wall (set 2): two fillets that meet without a gap and tangent
    F1 = floor("set_f1", x=(-150, 150), y=(0, 50))
    F2 = floor("set_f2", x=(-150, 150), y=(50, 100))
    W = wall_at("set_wall", 75)
    ctx.view_layer.update()
    pick([])
    r, new = run_op(ops.surface_fillet, section="G1_CIRCULAR", radius=5 * k, set_a=json.dumps([F1.name, F2.name]),
                    set_b=json.dumps([W.name]))
    S = surfs(new)
    info = {"r": r, "n": len(S)}
    ok = r == {'FINISHED'} and len(S) == 2
    if ok:
        ms = [measure(s, F, W, 5.0) for s, F in zip(sorted(S, key=lambda o: float(np.mean(np.array(st.surface_world(o.name)[6])[:, 1]))),
                                                     (F1, F2))]
        info["m"] = ms
        # the joint at y 50: the ends of the two fillets
        ends = []
        for s in S:
            Fw = st.surface_world(s.name)
            for e, uv in boundary(Fw, 11).items():
                P = np.array(sc.surface_eval(Fw, uv)[0]) / k
                if np.abs(P[:, 1] - 50).max() < 0.01:
                    ends.append(P)
        info["ends"] = len(ends)
        gap = float(np.linalg.norm(ends[0] - ends[1], axis=1).max()) if len(ends) == 2 else None
        gap2 = float(np.linalg.norm(ends[0] - ends[1][::-1], axis=1).max()) if len(ends) == 2 else None
        info["gap"] = None if gap is None else round(min(gap, gap2), 6)
        ok = all(good(m) for m in ms) and info["gap"] is not None and info["gap"] < 1e-3
    case("Surface Fillet sets: floor in two pieces against a wall at 75 deg: two fillets, each on its piece, meeting without a gap", ok, info)
    clean([F1, F2, W] + new)
    # the four quadrants of two crossing plates (Flip side A / B)
    seen = []
    for fa in (False, True):
        for fb in (False, True):
            F, W = floor("q_floor"), quad("q_wall", [(0, 0, -150), (0, 0, 150), (0, 100, -150), (0, 100, 150)])
            ctx.view_layer.update()
            r, new = fillet(F, W, radius=5 * k, flip_a=fa, flip_b=fb)
            S = surfs(new)
            info = {"r": r, "n": len(S)}
            ok = r == {'FINISHED'} and len(S) == 1
            if ok:
                info.update(measure(S[0], F, W, 5.0))
                c = np.mean(np.array(st.surface_world(S[0].name)[6]), axis=0) / k
                q = (int(np.sign(round(c[0], 3))), int(np.sign(round(c[2], 3))))
                info["quadrant"] = q
                seen.append(q)
                ok = good(info)
            case(f"Surface Fillet across two crossing plates, Flip A {fa} / B {fb}: contacts, G1, radius", ok, info)
            clean([F, W] + new)
    case("Surface Fillet Flip A / B: the four combinations give the four quadrants", len(set(seen)) == 4, seen)


for nm, fn in (("angles", angles), ("curved", curved), ("odd", odd), ("trimmed", trimmed), ("picks", picks), ("more", more)):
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
