# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Fill Surface (fillsurface.py): holes trimmed into a sheet, holes between surfaces, strongly curved ones, every continuity, guides,
curves on surface and free curves, history after an input changes, Query Edit, wrong picks. Not a smoke check (uses dev/stress_fillets.py's helpers):

    python dev/run_checks.py --both --script dev/stress_fill.py          STRESS_ONLY=name,... for some blocks"""
import json
import os
import time

import bpy
import numpy as np

_src = open(os.path.join(TREE, "dev", "stress_fillets.py"), encoding="utf-8").read()
exec(compile(_src.split("# --------------------------------------------------------------------------- angles")[0], "stress_fillets.py", "exec"))
ed = sys.modules[M + ".edges"]
hi = sys.modules[M + ".history"]
te = sys.modules[M + ".trimedge"]
root = sys.modules[M]
fill = ops.fill_surface


def sheet(name, f, a, b, n=25, deg=5, spans=4):
    """A surface through f(a, b) (mm) over two ranges."""
    A, B = np.linspace(*a, n), np.linspace(*b, n)
    S = sc.surface_fit_grid([tuple(float(x) * k for x in f(p, q)) for q in B for p in A], n, n, deg, deg, spans, spans)
    ob = root.create_cage("STRESS_f_" + name, S, [ctx.collection])
    root.rebuild_display(ob)
    MADE.append(ob.name)
    ctx.view_layer.update()
    return ob


def trimmed(ob, line, a, b):
    """A hole cut into a sheet: line = (a, b) places round it, straight between them or close together."""
    S = st.surface_world(ob.name)
    uv = [[(p - a[0]) / (a[1] - a[0]), (q - b[0]) / (b[1] - b[0])] for p, q in line]
    d = [(kn[dg], kn[-dg - 1]) for dg, kn in ((S[0], S[2]), (S[1], S[3]))]
    T = sc.surface_eval(S, [(0.0, 0.0)])[0][0]
    swap = np.linalg.norm(np.array(sc.surface_eval(S, [(d[0][1], d[1][0])])[0][0]) - np.array(T)) == 0
    lo = [[d[i][0] + x[i] * (d[i][1] - d[i][0]) for i in (0, 1)] for x in uv]
    ob["sc_trim"] = json.dumps({"loops": [[[d[0][0], d[1][0]], [d[0][1], d[1][0]], [d[0][1], d[1][1]], [d[0][0], d[1][1]]], lo]})
    root.rebuild_display(ob)
    ctx.view_layer.update()


def hill(x, y):
    return x, y, 30 - 0.0022 * (x * x + 1.6 * y * y) + 0.0009 * x * y + 4e-6 * x ** 3 - 7e-6 * x * y * y


def pipe(s, z, r=50.0):
    return r * np.cos(s / r), r * np.sin(s / r), z


def dense(corners, n=30):
    out = []
    for p, q in zip(corners, corners[1:] + corners[:1]):
        out += [(p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n) for i in range(n)]
    return out


def go(edges=(), obs=(), **kw):
    pick(list(obs))
    ed.set_picked(ctx.scene, list(edges))
    t = time.time()
    r, new = run_op(fill, **kw)
    return r, [bpy.data.objects[n] if isinstance(n, str) else n for n in new if "sc_surface" in (bpy.data.objects[n] if isinstance(n, str) else n)], time.time() - t


def told(new):
    if not new:
        return "nothing"
    o = new[0]
    d = json.loads(o["sc_surface"])
    return f"{d['du']}x{d['dv']} {d['nu']}x{d['nv']} CVs {'trimmed' if 'sc_trim' in o else 'untrimmed'}: {o.get('sc_report')}"


def met(new, around, near=None):
    """The worst (position mm, tangent deg, curvature share) of the new surface against its surroundings, measured apart from the tool: points of the
    new surface's own border against the nearest point of a neighbour; near (mm): only points that close count (the others lie at a free side), at
    least a third of all."""
    o = new[0]
    F = st.surface_world(o.name)
    if "sc_trim" in o:
        L = np.array(json.loads(o["sc_trim"])["loops"][0])
    else:
        (u0, u1), (v0, v1) = ((kn[d], kn[-d - 1]) for d, kn in ((F[0], F[2]), (F[1], F[3])))
        t = np.linspace(0.02, 0.98, 40)
        L = np.concatenate([np.stack([u0 + (u1 - u0) * t, 0 * t + v0], 1), np.stack([0 * t + u1, v0 + (v1 - v0) * t], 1),
                            np.stack([u0 + (u1 - u0) * t, 0 * t + v1], 1), np.stack([0 * t + u0, v0 + (v1 - v0) * t], 1)])
    fm = sys.modules[M + ".fillmath"]
    G = [st.surface_world(x.name) for x in around]
    pos = tan = cur = 0.0
    counted = asked = 0
    big = 1e-300
    for u, v in L[:: max(1, len(L) // 160)]:
        D = [[np.array(x) for x in row] for row in sc.surface_derivs(F, float(u), float(v), 2)]
        best = min(((sc.surface_closest(g, tuple(D[0][0])), g) for g in G), key=lambda x: x[0][2])
        asked += 1
        if near and best[0][2] > near * k:
            continue
        counted += 1
        (a, b), g = best[0][0] if isinstance(best[0][0], (tuple, list)) else best[0][:2], best[1]
        E = [[np.array(x) for x in row] for row in sc.surface_derivs(g, float(a), float(b), 2)]
        pos = max(pos, float(np.linalg.norm(E[0][0] - D[0][0])))
        x, y = fm.second_form(D[1][0], D[0][1], D[2][0], D[1][1], D[0][2]), fm.second_form(E[1][0], E[0][1], E[2][0], E[1][1], E[0][2])
        way = 1.0 if x[0] @ y[0] > 0 else -1.0
        tan = max(tan, float(np.degrees(np.arcsin(min(1.0, np.linalg.norm(np.cross(x[0], y[0])))))))
        cur, big = max(cur, float(np.linalg.norm(way * x[1] - y[1], 2))), max(big, float(np.linalg.norm(y[1], 2)))
    return (pos / k, tan, cur / big) if 3 * counted >= asked else (9.0, 90.0, 9.0)


def inside(new, f, n=13):
    """The largest distance (mm) of the filled hole from the shape f(points (n, 3) in mm) -> distances."""
    o = new[0]
    F = st.surface_world(o.name)
    (u0, u1), (v0, v1) = ((kn[d], kn[-d - 1]) for d, kn in ((F[0], F[2]), (F[1], F[3])))
    q = [(u0 + (u1 - u0) * i / (n + 1), v0 + (v1 - v0) * j / (n + 1)) for i in range(1, n + 1) for j in range(1, n + 1)]
    if "sc_trim" in o:
        lp = np.array(json.loads(o["sc_trim"])["loops"][0])
        q = [p for p, on in zip(q, sys.modules[M + ".fillmath"].within(lp, np.array(q))) if on]
    return float(np.abs(f(np.array(sc.surface_eval(F, q)[0]) / k)).max())


on_hill = lambda P: P[:, 2] - np.array([hill(x, y)[2] for x, y, _z in P])
on_pipe = lambda P: np.hypot(P[:, 0], P[:, 1]) - 50.0
FIVE = [(-60, -50), (50, -65), (85, 10), (20, 70), (-70, 40)]
FOUR = [(-60, -50), (70, -60), (75, 55), (-55, 60)]


def trims():
    """Holes cut into one sheet: one picked edge brings the rest."""
    r120 = (-150, 150)
    for name, f, a, b, line, shape, corners in (
            ("five corners", hill, r120, r120, dense(FIVE), on_hill, 5),
            ("round", hill, r120, r120, [(60 * np.cos(t), 45 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 120)[:-1]], on_hill, 1),
            ("a slot", hill, r120, r120, dense([(-90, -12), (90, -12), (90, 12), (-90, 12)]), on_hill, 4),
            ("on a pipe, 120 degrees wide", pipe, (-110, 110), (-80, 80), dense([(-52, -40), (52, -40), (52, 40), (-52, 40)]), on_pipe, 4)):
        for lv in ("G0", "G1", "G2") if name == "five corners" else ("G2",):
            T = sheet("trim", f, a, b)
            trimmed(T, line, a, b)
            holes = [e for e, uv in te.stretches(T) if te.is_trim(e)]
            r, new, t = go([(T.name, holes[0])], continuity=lv)
            info = {"r": r, "edges": len(holes), "t": round(t, 2), "is": told(new)}
            good_ = r == {'FINISHED'} and len(new) == 1
            if good_:
                g, d = met(new, [T]), inside(new, shape)
                info.update(met=[round(x, 5) for x in g], inside=round(d, 4), sides=len(json.loads(new[0]["sc_build"])["items"]))
                good_ = g[0] < 0.02 and (lv == "G0" or g[1] < 0.15) and (lv != "G2" or g[2] < 0.08 and d < 0.1) and info["sides"] == corners
            case(f"a hole trimmed into a sheet, {name}, {lv}: one picked edge brings the others, the sides are met", good_, info)
            clean([T] + new)


def around(corners, f=hill, w=60.0, tag="ring"):
    """One surface beyond each side of the hole."""
    out = []
    mid = np.mean(corners, axis=0)
    for i, (p, q) in enumerate(zip(corners, corners[1:] + corners[:1])):
        p, q = np.array(p, float), np.array(q, float)
        n = np.array([q[1] - p[1], p[0] - q[0]]) / np.linalg.norm(q - p)
        n = n if n @ (p - mid) > 0 else -n
        out.append(sheet(f"{tag}{i}", lambda s, t: f(*(p + (q - p) * s + n * t)), (0.0, 1.0), (0.0, w), n=17, spans=1))
    return out


def near_edge(ob, mid):
    """The natural edge of a surface nearest to a point (mm)."""
    S = st.surface_world(ob.name)
    from_ = np.array(mid) * k
    return min(te.NATURAL, key=lambda e: np.linalg.norm(np.mean(te.points(ob.name, e, 9), axis=0) - from_))


def rings():
    """Holes between surfaces: picked edges, picked surfaces, four sides untrimmed."""
    for name, f, cs, shape in (("5", hill, FIVE, on_hill), ("4", hill, FOUR, on_hill), ("3", hill, [(-60, -50), (70, -50), (0, 70)], on_hill),
                               ("6", hill, [(-60, -50), (20, -75), (80, -20), (70, 50), (-10, 75), (-75, 30)], on_hill),
                               ("4 on a pipe, 160 degrees", pipe, [(-70, -40), (70, -40), (70, 40), (-70, 40)], on_pipe)):
        obs = around(cs, f)
        mid = f(*np.mean(cs, axis=0))
        E = [(o.name, near_edge(o, mid)) for o in obs]
        for how in ("edges", "surfaces") if name != "4 on a pipe, 160 degrees" else ("edges",):
            r, new, t = go(E if how == "edges" else (), obs if how == "surfaces" else ())
            info = {"r": r, "t": round(t, 2), "is": told(new)}
            good_ = r == {'FINISHED'} and len(new) == 1
            if good_:
                g, d = met(new, obs), inside(new, shape)
                info.update(met=[round(x, 5) for x in g], inside=round(d, 4))
                good_ = g[0] < 0.02 and g[1] < 0.15 and g[2] < 0.08 and d < 0.1 and ("sc_trim" in new[0]) == (len(cs) != 4)
            case(f"a hole between {name} surfaces, {how} picked: G2, {'untrimmed' if len(cs) == 4 else 'trimmed'}", good_, info)
            clean(new)
        clean(obs)


def options():
    obs = around(FIVE)
    mid = hill(*np.mean(FIVE, axis=0))
    E = [(o.name, near_edge(o, mid)) for o in obs]
    r, new, _t = go(E, continuity="G1", side_2="G0", side_4="G2")
    lv = json.loads(new[0]["sc_build"])["levels"] if new else None
    case("each side with its own continuity", lv == ["G1", "G0", "G1", "G2", "G1"], told(new))
    clean(new)
    r, new, _t = go(E, explicit_control=True, degree_u=6, degree_v=5, spans_u=2, spans_v=3)
    d = json.loads(new[0]["sc_surface"])
    case("Explicit Control: degree 6 x 5, 2 x 3 spans", (d["du"], d["dv"], d["nu"], d["nv"]) == (6, 5, 8, 8), told(new))
    clean(new)
    r, new, _t = go(E, turn=30.0)
    case("Turn CVs: still met", new and met(new, obs)[1] < 0.15, told(new))
    clean(new)
    r, new, _t = go(E, create_history=False)
    case("Create History off: no history", new and "sc_build" not in new[0], told(new))
    clean(new)
    r, new, _t = go(E[:-1])
    case("an edge missing: nothing built", not new, (r, told(new)))
    clean(new)
    # a curve 6 mm above the surface as a guide, G1 all round
    s = np.linspace(-0.4, 0.4, 7)
    c = G["mk"]("STRESS_f_guide", [(70 * x, 40 * x, hill(70 * x, 40 * x)[2] + 6 * (1 - (x / 0.62) ** 2) ** 2) for x in s], 3)
    MADE.append(c.name)
    ctx.view_layer.update()
    r, new, _t = go(E, [c], continuity="G1")
    P = np.array(sc.curve_polyline(st.curve_world(c), 40))
    off = max(sc.surface_closest(st.surface_world(new[0].name), tuple(p))[2] for p in P) / k if new else None
    case("a curve inside as a guide: the surface runs through it (0.1 mm), the sides stay G1", new and off < 0.15 and met(new, obs)[1] < 0.15, (off, new and met(new, obs), told(new)))
    case("   nothing to say about its ends", new and "a curve inside leaves" not in told(new), told(new))
    clean(new + [c])
    # a curve that leaves the first side steeply: it cannot be met there, and the note names the side
    a, b = np.array(FIVE[0], float), np.array(FIVE[1], float)
    s0, mid_ = a + 0.5 * (b - a), np.mean(FIVE, axis=0)
    c = G["mk"]("STRESS_f_steep", [(*q, hill(*q)[2] + 14 * t) for t in np.linspace(0, 1, 7) for q in [tuple(s0 + (mid_ - s0) * t)]], 3)
    MADE.append(c.name)
    ctx.view_layer.update()
    r, new, _t = go(E, [c], continuity="G1")
    case("a curve that leaves a side steeply: the note names the side", new and "a curve inside leaves side 1 at" in told(new), told(new))
    clean(new + [c] + obs)


def overrun():
    """Edges that run on past the hole (user report 2027-01-01: fillets deleted on a wheel), faces square to its ends, an open end, arcs of a circle."""
    flat = lambda name, P: made_flat(name, [tuple(c * k for c in p) for p in P])

    def made_flat(name, P, loop=None):
        ob = root.create_cage("STRESS_f_" + name, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, P, None), [ctx.collection])
        if loop:
            ob["sc_trim"] = json.dumps({"loops": loop})
        root.rebuild_display(ob)
        MADE.append(ob.name)
        ctx.view_layer.update()
        return ob
    BOX = [[0, 0], [1, 0], [1, 1], [0, 1]]
    floor = flat("floor", [(x, y, 0) for x in (-60, -10) for y in (0, 100)])
    wall = flat("wall", [(0, y, z) for z in (10, 60) for y in (0, 100)])
    # two plates square to the fillet's ends, cut round along its arc (centre x -10, z 10)
    T = np.linspace(0, np.pi / 2, 60)
    arc = [[(-10 + 10 * np.sin(t) + 20) / 40, (10 - 10 * np.cos(t) + 20) / 40] for t in T]
    caps = [made_flat(f"cap{y}", [(x * k, y * k, z * k) for x in (-20, 20) for z in (-20, 20)], [arc + [[0.9, 0.75], [0.9, 0.1], [0.25, 0.1]]]) for y in (20, 80)]
    E = [(floor.name, "U1"), (wall.name, "U0")]
    for y, c in zip((20, 80), caps):
        E.append((c.name, min((e for e in te.edges_of(c)), key=lambda e: np.linalg.norm(np.array(te.middle_of(c, e) if hasattr(te, "middle_of") else te.points(c.name, e, 33)[16]) / k
                                                                                         - (-10 + 10 * np.sin(np.pi / 4), y, 10 - 10 * np.cos(np.pi / 4))))))
    met_g1 = lambda new: float(told(new).split(" mm, ")[1].split(" degrees")[0])
    # (G2 between flat sides is no circle: further from the round shape)
    round_ = lambda P: np.maximum(np.abs(np.hypot(P[:, 0] + 10, P[:, 2] - 10) - 10), np.maximum(0, np.abs(P[:, 1] - 50) - 30.01))
    for how, lim in (("G1", 0.25), ("G2", 1.5)):
        r, new, _t = go(E, continuity=how)
        case(f"a fillet's place between longer edges, {how}: only its 60 mm, the ends in position only", new and inside(new, round_) < lim and "sides 3, 4 in position only" in told(new)
             and met_g1(new) < 0.15, (new and inside(new, round_), told(new)))
        clean(new)
    r, new, _t = go(E, continuity="G1", side_3="G1")
    case("   a side set by hand keeps what it was set to", new and "side 4 in position only" in told(new), told(new))
    clean(new)
    r, new, _t = go(E[:3], continuity="G1")
    case("   one end edge not picked: closed with a curve, and told", new and "1 open end closed with a curve" in told(new), told(new))
    clean(new)
    r, new, _t = go(E, continuity="G1")
    was = np.array(st.surface_world(new[0].name)[6]) / k
    floor.location.y += 7 * k
    ctx.view_layer.update()
    now = np.array(st.surface_world(new[0].name)[6]) / k
    case("   history: a longer edge moved along itself, the filling stays", now.shape == was.shape and np.abs(now - was).max() < 0.01, (now.shape, told(new)))
    for o in (floor, wall, *caps):
        o.location.z += 3 * k
    ctx.view_layer.update()
    now = np.array(st.surface_world(new[0].name)[6]) / k
    case("   history: all of it 3 mm up, the filling too", now.shape == was.shape and np.abs(now - was - (0, 0, 3)).max() < 0.01, (now.shape, told(new)))
    clean(new + [floor, wall] + caps)
    # half a tube between two plates with round holes: of the two equal halves of each circle the one without a surface
    circle = [[0.5 + 0.25 * np.cos(t), 0.5 + 0.25 * np.sin(t)] for t in np.linspace(0, 2 * np.pi, 181)[:-1]]
    plates = [made_flat(f"plate{z}", [(x * k, y * k, z * k) for x in (-20, 20) for y in (-20, 20)], [BOX, circle]) for z in (0, 30)]
    for turn in (0.0, 180.0):
        half = sheet("half", lambda a, z: (10 * np.cos(np.radians(a + turn)), 10 * np.sin(np.radians(a + turn)), z), (90, 270), (0, 30), spans=6)
        E = [(p.name, next(e for e in te.edges_of(p) if np.ptp(np.array(te.points(p.name, e, 65)), axis=0).max() < 21 * k)) for p in plates]
        ends = [e for e in te.NATURAL if np.ptp(np.array(te.points(half.name, e, 9)), axis=0)[:2].max() < 1e-6]
        r, new, _t = go(E + [(half.name, e) for e in ends])
        side = 1.0 if turn == 0 else -1.0
        case(f"half a tube between full circles (turned {turn:.0f}): the open half", new and len(ends) == 2 and inside(new, lambda P: np.maximum(np.abs(np.hypot(P[:, 0], P[:, 1]) - 10),
             np.maximum(0, -side * P[:, 0]))) < 0.1, (ends, new and inside(new, lambda P: np.hypot(P[:, 0], P[:, 1]) - 10), told(new)))
        clean(new + [half])
    clean(plates)


def mixed():
    """Free curves as sides, curves on surface, sheets that do not agree at a corner."""
    ps = [(p[0], p[1], hill(*p)[2]) for p in FOUR]
    cs = []
    for i in range(4):
        a, b = np.array(FOUR[i]), np.array(FOUR[(i + 1) % 4])
        cs.append(G["mk"](f"STRESS_f_c{i}", [hill(*(a + (b - a) * t)) for t in np.linspace(0, 1, 6)], 5))
        MADE.append(cs[-1].name)
    ctx.view_layer.update()
    r, new, _t = go((), cs)
    case("four free curves: a surface through them (position only)", new and "outside" not in told(new), told(new))
    clean(new + cs)
    obs = around(FOUR)
    E = [(o.name, near_edge(o, hill(8, 1))) for o in obs]
    # one neighbour turned about its edge by 4 degrees: it meets the others at an angle at both corners
    P = np.array(te.points(*E[1], 2))
    ax = (P[-1] - P[0]) / np.linalg.norm(P[-1] - P[0])
    import mathutils
    R = mathutils.Matrix.Translation(P[0]) @ mathutils.Matrix.Rotation(np.radians(4.0), 4, mathutils.Vector(ax)) @ mathutils.Matrix.Translation(-P[0])
    obs[1].matrix_world = R @ obs[1].matrix_world
    ctx.view_layer.update()
    r, new, t = go(E, continuity="G1")
    case("a neighbour that meets the others at 4 degrees: built, the corner is named", new and "at a corner" in told(new), (round(t, 1), told(new)))
    clean(new + obs)


def hard():
    """As met in real parts: a surface between flat ones, wished G2 though only G1 can be had; a strip no surface can fill."""
    # a quarter tube of radius 30 between two flat sheets, open at both ends (free curves there)
    r0 = 30.0
    A = sheet("flat_a", lambda x, y: (x, y, 0.0), (-60, 0), (0, 80))
    B = sheet("flat_b", lambda x, y: (r0, y, -x), (r0, r0 + 60), (0, 80))
    h = 0.5523 * r0
    C = [G["mk"](f"STRESS_f_arc{i}", [(0, y, 0), (h, y, 0), (r0, y, h - r0), (r0, y, -r0)], 3) for i, y in enumerate((0, 80))]
    MADE.extend(c.name for c in C)
    ctx.view_layer.update()
    E = [(o.name, near_edge(o, (r0 / 2, 40, -r0 / 2))) for o in (A, B)]
    for lv in ("G1", "G2"):
        r, new, t = go(E, C, continuity=lv)
        d0, d1 = met(new, [A, B], 0.1)[:2] if new else (9, 9)
        case(f"a round between flat sheets, {lv}: its edges and tangents are kept", new and d1 < 0.12, (round(t, 1), d0, d1, told(new)))
        if lv == "G2":
            case("G2 wished where only G1 can be had: the note says so", new and ("G1 only" in told(new) or met(new, [A, B], 0.1)[2] < 0.1), told(new))
        clean(new)
    clean([A, B] + C)
    # half a tube winding along a path
    path = lambda s: np.array([s, 25 * np.sin(s / 14.0), 0.0])

    def half(s, a, r=9.0):
        d = path(s + 1e-3) - path(s - 1e-3)
        d /= np.linalg.norm(d)
        side = np.cross((0, 0, 1.0), d)
        return tuple(path(s) + r * (np.cos(a) * side + np.sin(a) * np.array((0, 0, 1.0))))
    X = sheet("winding", half, (0, 260), (-np.pi, 0), n=61, spans=30)
    ends = [G["mk"](f"STRESS_f_end{i}", [half(s, a) for a in np.linspace(0, np.pi, 9)], 5) for i, s in enumerate((0, 260))]
    MADE.extend(c.name for c in ends)
    ctx.view_layer.update()
    long_ = sorted(te.NATURAL, key=lambda e: -np.linalg.norm(np.diff(np.array(te.points(X.name, e, 60)), axis=0), axis=1).sum())[:2]
    r, new, t = go([(X.name, e) for e in long_], ends)
    case("a strip winding along a tube: refused or filled, never a wreck", not new or met(new, [X], 1.0)[1] < 5, (round(t, 1), r, told(new)))
    clean(new + ends + [X])


def history():
    obs = around(FIVE)
    mid = hill(*np.mean(FIVE, axis=0))
    E = [(o.name, near_edge(o, mid)) for o in obs]
    r, new, _t = go(E, side_3="G1")
    F = new[0]
    before = np.array(st.surface_world(F.name)[6])
    case("Query Edit opens the tool", hi.reopen(ctx, F), hi._last)
    for o in obs:
        o.location.z += 12 * k
    ctx.view_layer.update()
    st.update_builds_using({o.name for o in obs})
    after = np.array(st.surface_world(F.name)[6])
    case("history: the surfaces round the hole moved up 12 mm, the filling follows", abs((after - before)[:, 2] / k - 12).max() < 0.01, (abs((after - before)[:, 2] / k - 12).max(), told([F])))
    clean([o.name for o in list(ctx.view_layer.objects) if o.name.startswith("fill")] + [o.name for o in obs])


BLOCKS = {"trims": trims, "rings": rings, "options": options, "overrun": overrun, "mixed": mixed, "hard": hard, "history": history}
for name, b in BLOCKS.items():
    if not os.environ.get("STRESS_ONLY") or name in os.environ["STRESS_ONLY"].split(","):
        t0 = time.time()
        try:
            b()
        except Exception as e:                      # (the other blocks still run)
            import traceback
            case(f"block {name}", False, traceback.format_exc()[-900:])
        print(f"block {name}: {time.time() - t0:.1f} s")

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for o in [o for o in bpy.data.objects if o.name not in before]:
    try:
        bpy.data.objects.remove(o)
    except ReferenceError:
        pass
for c in [c for c in bpy.data.collections if c.name not in before_cols]:
    bpy.data.collections.remove(c)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + f"  [{str(i_)[:900]}]")
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
