# SPDX-License-Identifier: GPL-3.0-or-later
"""Hard test of the Surface Edit / Object Edit tools that dev/stress_edit_*.py leave out or try on easy parts only: Detach, Attach, Insert, Extend,
Close, Reverse Surface UV, Untrim, Trim Convert, Planarize Hull, Duplicate Mirror, Symmetric Modeling, Shell Stitch / Unstitch, Shell Subtract /
Intersect / Union and Trim Surface from a script, on surfaces of degree 5 and 7 with several spans, rational and closed ones, trimmed ones with
three loops, each at the origin, 5 m away, in a turned and scaled object, 0.1 and 20 times as large. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_edit_hard.py

Prints STRESS FAIL per fault and the counts (STRESS_ONLY=detach,shell,... runs some blocks) and removes what it made."""
import json
import math
import os
import sys
import time
import traceback

import bpy
import numpy as np
from mathutils import Matrix

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, pick, ctx = G["k"], G["pick"], bpy.context
se, me = sys.modules[M + ".surfedit"], sys.modules[M + ".measure"]
ops = bpy.ops.surfcore
OUT, WORST = [], {}
KEEP = {o.name for o in bpy.data.objects}
KEEP_C = {c.name for c in bpy.data.collections}


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def note(what, x):
    WORST[what] = max(WORST.get(what, 0.0), float(x))


def clean():
    for o in [o for o in bpy.data.objects if o.name not in KEEP]:
        bpy.data.objects.remove(o)
    for c in [c for c in bpy.data.collections if c.name not in KEEP_C]:
        bpy.data.collections.remove(c)


# ------------------------------------------------------------------------------------------------------------------ parts (mm)
def f5(u, v):
    return (120 * u + 6 * math.sin(3 * v), 90 * v + 4 * math.sin(4 * u), 18 * math.sin(2.6 * u) * math.cos(1.7 * v) + 5 * v * v)


def f7(u, v):
    return (150 * u, 70 * v + 8 * u * u, 25 * u * (1 - u) + 9 * math.sin(3 * v + u))


def barrel(turn, spans, dv=5, iv=(0.4,)):
    """A rational surface round z: exact quarter arcs of a radius that changes along z (degree 2 in u)."""
    a = turn / spans
    P, Wt, kn = [], [], [0.0] * 3
    for i in range(1, spans):
        kn += [i / spans] * 2
    kn += [1.0] * 3
    kv = [0.0] * (dv + 1) + list(iv) + [1.0] * (dv + 1)
    gv = [sum(kv[j + 1:j + dv + 1]) / dv for j in range(len(kv) - dv - 1)]
    for i in range(2 * spans + 1):
        w = math.cos(a / 2) if i % 2 else 1.0
        for z in gv:
            r = (40 + 9 * math.sin(3 * z)) / w
            P.append((r * math.cos(i * a / 2), r * math.sin(i * a / 2), 100 * z))
            Wt.append(w)
    return (2, dv, kn, kv, 2 * spans + 1, len(gv), P, Wt)


def loops3(S):
    """An outer loop inside the edges and two holes, one with corners (u, v fractions of the domain)."""
    (a, b), (c, d) = se.domain(S)
    n = 40

    def line(P):
        out = []
        for p, q in zip(P, P[1:] + P[:1]):
            out += [[p[0] + (q[0] - p[0]) * i / 12, p[1] + (q[1] - p[1]) * i / 12] for i in range(12)]
        return out
    L = [line([(0.04, 0.05), (0.95, 0.03), (0.97, 0.9), (0.6, 0.96), (0.05, 0.93)]),
         [[0.33 + 0.16 * math.cos(2 * math.pi * i / n), 0.52 - 0.2 * math.sin(2 * math.pi * i / n)] for i in range(n)],
         line([(0.62, 0.3), (0.64, 0.68), (0.85, 0.62), (0.83, 0.28)])]
    return [[[a + (b - a) * p, c + (d - c) * q] for p, q in lp] for lp in L]


SHAPES = {"degree 5": (lambda: G["_sw_plate"](f5, 5, 5, (0.3, 0.7), (0.5,)), False),
          "degree 7": (lambda: G["_sw_plate"](f7, 7, 5, (0.35, 0.35, 0.6), (0.25, 0.5, 0.8)), False),
          "rational": (lambda: barrel(1.5 * math.pi, 3), False),
          "closed": (lambda: barrel(2 * math.pi, 4), False),
          "degree 5 trimmed": (lambda: G["_sw_plate"](f5, 5, 5, (0.3, 0.7), (0.5,)), True),
          "rational trimmed": (lambda: barrel(1.5 * math.pi, 3), True)}
AWAY = Matrix.Translation((3000 * k, -4000 * k, 1200 * k))
TURN = Matrix.Translation((40 * k, 25 * k, -60 * k)) @ Matrix.Rotation(0.8, 4, (0.3, 1.0, 0.4)) @ Matrix.Diagonal((1.6, 1.6, 1.6, 1.0))
PLACES = {"origin": (None, 1.0), "5 m away": (AWAY, 1.0), "turned, scaled": (TURN, 1.0), "small": (None, 0.1), "large": (None, 20.0)}


def add(name, S, place="origin", loops=None):
    Mx, s = PLACES[place]
    S = (*S[:6], [tuple(float(c) * s * k for c in p) for p in S[6]], S[7])
    ob = root.create_cage("HARD_" + name, S, [ctx.collection])
    if loops:
        se.set_trim(ob, loops)
    root.rebuild_display(ob)
    if Mx is not None:
        ob.matrix_world = Mx
        ctx.view_layer.update()
    return ob, s


def each(shapes=SHAPES, places=PLACES):
    for sh in shapes:
        for pl in places:
            S = SHAPES[sh][0]()
            ob, s = add(sh, S, pl, loops3(S) if SHAPES[sh][1] else None)
            yield f"{sh}, {pl}", ob, s
            clean()


# ------------------------------------------------------------------------------------------------------------------ measures (mm)
W = se.sworld


def uvs(S, n=13, inset=0.0):
    (a, b), (c, d) = se.domain(S)
    t = np.linspace(inset, 1 - inset, n)
    return [(float(a + (b - a) * x), float(c + (d - c) * y)) for x in t for y in t]


def far(P, surfs):
    """The largest distance of points P from the nearest of the surfaces."""
    return max((min(sc.surface_closest(S, tuple(map(float, p)))[2] for S in surfs) for p in P), default=0.0) / k


def points(S, n=13):
    return np.array(sc.surface_eval(S, uvs(S, n))[0])


def loop_pts(o, S=None):
    """The 3D points of the trim loops, or of the four edges."""
    S = S or W(o)
    t = json.loads(o["sc_trim"])["loops"] if o.get("sc_trim") else None
    if t is None:
        (a, b), (c, d) = se.domain(S)
        q = np.linspace(0, 1, 25)
        t = [[(a + (b - a) * x, c) for x in q] + [(a + (b - a) * x, d) for x in q] + [(a, c + (d - c) * x) for x in q] + [(b, c + (d - c) * x) for x in q]]
    return [np.array(sc.surface_eval(S, [tuple(map(float, p[:2])) for p in lp])[0]) for lp in t]


def edge_lines(S, n=1500):
    """The four edges as one closed line round the surface."""
    (a, b), (c, d) = se.domain(S)
    q = np.linspace(0, 1, n)
    P = [(a + (b - a) * x, c) for x in q] + [(b, c + (d - c) * x) for x in q] + [(b - (b - a) * x, d) for x in q] + [(a, d - (d - c) * x) for x in q]
    return [np.array(sc.surface_eval(S, [(float(x), float(y)) for x, y in P])[0])]


def dense(o, n=24):
    """loop_pts with n points per uv segment: the lines to measure from."""
    S = W(o)
    if not o.get("sc_trim"):
        return edge_lines(S)
    out = []
    for lp in json.loads(o["sc_trim"])["loops"]:
        A = np.array([p[:2] for p in lp], dtype=float)
        B = np.roll(A, -1, axis=0)
        out.append(np.array(sc.surface_eval(S, [tuple(map(float, a + (b - a) * i / n)) for a, b in zip(A, B) for i in range(n)])[0]))
    return out


def to_lines(P, loops, closed=True):
    """The largest distance of points P from the polylines."""
    worst = 0.0
    seg = []
    for L in loops:
        B = np.roll(L, -1, axis=0) if closed else L[1:]
        seg.append((L if closed else L[:-1], B))
    A, B = np.vstack([a for a, _ in seg]), np.vstack([b for _, b in seg])
    D = B - A
    q = np.maximum((D * D).sum(1), 1e-300)
    for p in P:
        t = np.clip(((p - A) * D).sum(1) / q, 0, 1)
        worst = max(worst, float(np.linalg.norm(A + t[:, None] * D - p, axis=1).min()))
    return worst / k


def area(o):
    return me._mesh_area_volume(root.display_child(o))[0] / k ** 2


def volume(obs):
    """The volume the display meshes enclose (mm3), measured from their middle."""
    ctx.view_layer.update()
    T = []
    for o in obs:
        d = root.display_child(o)
        d.data.calc_loop_triangles()
        V = np.array([d.matrix_world @ v.co for v in d.data.vertices], dtype=float)
        T.append(V[np.array([t.vertices[:] for t in d.data.loop_triangles], dtype=int)])
    T = np.vstack(T)
    T = T - T.reshape(-1, 3).mean(0)
    return float(np.einsum("ij,ij->i", T[:, 0], np.cross(T[:, 1], T[:, 2])).sum()) / 6 / k ** 3


def turned(S, n=15):
    """The largest angle (degrees) between normals of neighbouring grid points: 90 and more = a fold."""
    N = np.array(sc.surface_eval(S, uvs(S, n))[1]).reshape(n, n, 3)
    c = min((N[1:] * N[:-1]).sum(2).min(), (N[:, 1:] * N[:, :-1]).sum(2).min())
    return math.degrees(math.acos(max(-1.0, min(1.0, float(c)))))


def new(old):
    return [o for o in bpy.data.objects if o.name not in old and "sc_surface" in o]


def run(op, obs, **kw):
    old = {o.name for o in bpy.data.objects}
    pick(obs)
    try:
        r = op('EXEC_DEFAULT', **kw)
    except RuntimeError as e:
        case(f"{op.idname_py()} {kw}", False, str(e)[-300:])
        r = {'CANCELLED'}
    ctx.view_layer.update()
    return r, new(old)


# ------------------------------------------------------------------------------------------------------------------ blocks
def b_detach():
    for name, ob, s in each():
        for d, at in (("U", 0.37), ("V", 0.5), ("U", 0.35), ("V", 0.013)):
            S = SHAPES[name.split(", ")[0]][0]()
            clean()
            ob, s = add("d", S, name.split(", ", 1)[1], loops3(S) if SHAPES[name.split(", ")[0]][1] else None)
            S0, a0, L0 = W(ob), area(ob), dense(ob)
            r, made = run(ops.surface_detach, [ob], direction=d, at=at)
            if r != {'FINISHED'}:
                case(f"detach {name} {d} {at}", False, r)
                continue
            parts = [ob] + made
            Ss = [W(o) for o in parts]
            e1 = max(far(points(x), [S0]) for x in Ss) / s
            e2 = far(points(S0, 11), Ss) / s if len(parts) == 2 else 0.0
            a1 = sum(area(o) for o in parts)
            # every loop point of a piece: on an old loop or on the cut
            i = 0 if d == "U" else 1
            dom = se.domain(S0)
            t = dom[i][0] + at * (dom[i][1] - dom[i][0])
            q = np.linspace(*dom[1 - i], 3000)
            cut = np.array(sc.surface_eval(S0, [(t, float(x)) if i == 0 else (float(x), t) for x in q])[0])
            e3 = max(min(to_lines([p], L0), to_lines([p], [cut], False)) for o in parts for L in loop_pts(o) for p in L[::3]) / s
            note("detach shape", max(e1, e2)), note("detach loops", e3), note("detach area %", 100 * abs(a1 / a0 - 1))
            case(f"detach {name} {d} {at}", max(e1, e2) < 1e-4 and e3 < 5e-3 and abs(a1 / a0 - 1) < 3e-3, f"shape {e1:.2g} {e2:.2g}, loops {e3:.2g}, area {a0:.5g} -> {a1:.5g}, pieces {len(parts)}")


def b_insert():
    for name, ob, s in each():
        S0, a0, L0 = W(ob), area(ob), dense(ob)
        for d, at in (("U", 0.37), ("V", 0.5), ("U", 0.35), ("V", 0.99)):
            run(ops.surface_insert, [ob], direction=d, at=at)
        S1 = W(ob)
        q = uvs(S0)
        e = np.abs(np.array(sc.surface_eval(S0, q)[0]) - np.array(sc.surface_eval(S1, q)[0])).max() / k / s
        e2 = to_lines(np.vstack(loop_pts(ob))[::3], L0) / s
        note("insert loops", e2), note("insert shape", e)
        case(f"insert {name}", e < 1e-4 and e2 < 1e-3 and S1[4] >= S0[4] and abs(area(ob) / a0 - 1) < 3e-3, f"{e:.2g} {e2:.2g} rows {S0[4], S0[5]} -> {S1[4], S1[5]}")


def b_extend():
    for name, ob, s in each([x for x in SHAPES if x != "closed"]):
        sh, pl = name.split(", ", 1)
        for typ in ("EXTRAPOLATE", "LINEAR", "ALONG"):
            for edge in ("U1", "V0"):
                clean()
                S = SHAPES[sh][0]()
                ob, s = add("e", S, pl, loops3(S) if SHAPES[sh][1] else None)
                S0, L0 = W(ob), dense(ob)
                r, made = run(ops.surface_extend, [ob], edge=edge, extend_type=typ, length=6 * s * k)
                S1 = W(ob)
                e = 0.0 if typ == "ALONG" else far(points(S0), [S1]) / s
                i = 0 if edge[0] == "U" else 1
                d0 = se.domain(S0)
                q = [(d0[0][1], x) if i == 0 else (x, d0[1][0]) for x in np.linspace(*d0[1 - i], 21)]
                P = np.array(sc.surface_eval(S0, [tuple(map(float, x)) for x in q])[0])
                d1 = se.domain(S1)
                q1 = [(d1[0][1], x) if i == 0 else (x, d1[1][0]) for x in np.linspace(*d1[1 - i], 201)]
                Q = np.array(sc.surface_eval(S1, [tuple(map(float, x)) for x in q1])[0])
                g = np.array([np.linalg.norm(Q - p, axis=1).min() for p in P]) / k / s
                trimmed = SHAPES[sh][1]
                e2 = to_lines(np.vstack(loop_pts(ob))[::5], L0) / s if trimmed else 0.0
                note(f"extend {typ} shape", e), note("extend loops", 0.0 if typ == "ALONG" else e2)
                case(f"extend {name} {typ} {edge}", r == {'FINISHED'} and e < 1e-4 and 2.0 < g.min() and g.max() < 13 and turned(S1) < 80 and (typ == "ALONG" or e2 < 5e-3),
                     f"old part {e:.2g}, length {g.min():.3g}..{g.max():.3g}, turn {turned(S1):.0f}, loops {e2:.2g}")


def b_attach():
    for name, ob, s in each(["degree 5", "degree 7", "rational"]):
        sh, pl = name.split(", ", 1)
        for d in ("U", "V"):
            for mode in ("CONNECT", "BLEND"):
                for swap in (False, True):
                    clean()
                    ob, s = add("a", SHAPES[sh][0](), pl)
                    S0 = W(ob)
                    _r, made = run(ops.surface_detach, [ob], direction=d, at=0.45)
                    if not made:
                        case(f"attach {name} {d} {mode}", False, "not detached")
                        continue
                    two = [made[0], ob] if swap else [ob, made[0]]
                    r, got = run(ops.surface_attach, two, mode=mode, insert_spans=mode == "BLEND", position=0.1)
                    if not got:
                        got = [o for o in bpy.data.objects if o.name.startswith("HARD_") and "sc_surface" in o]
                    if r != {'FINISHED'} or len(got) != 1:
                        case(f"attach {name} {d} {mode}", False, f"{r} {len(got)}")
                        continue
                    S1 = W(got[0])
                    e = max(far(points(S1), [S0]), far(points(S0), [S1])) / s
                    note(f"attach {mode}", e)
                    case(f"attach {name} {d} {mode} {'swapped' if swap else ''}", e < (1e-3 if mode == "CONNECT" else 0.6) and (mode == "CONNECT" or turned(S1) < 60), f"{e:.3g} from the surface before it was cut, turn {turned(S1):.0f}")     # (Connect: a span without length where they touch)


def b_close_reverse():
    for name, ob, s in each():
        S0, a0, L0 = W(ob), area(ob), dense(ob)
        r, _ = run(ops.reverse_surface_uv, [ob])
        S1 = W(ob)
        e = max(far(points(S1), [S0]), to_lines(np.vstack(loop_pts(ob))[::3], L0)) / s
        note("reverse uv", e)
        case(f"reverse uv {name}", r == {'FINISHED'} and e < 1e-3 and abs(area(ob) / a0 - 1) < 3e-3, f"{r} {e:.2g} area {a0:.5g} {area(ob):.5g}")
    for name, ob, s in each(["degree 5", "degree 7", "rational"]):
        for d in ("U", "V"):
            clean()
            ob, s = add("c", SHAPES[name.split(", ")[0]][0](), name.split(", ", 1)[1])
            r, _ = run(ops.surface_close, [ob], direction=d, preserve_shape=True)
            S1 = W(ob)
            (a, b), (c, e_) = se.domain(S1)
            x = np.linspace(0, 1, 9)
            A = [(a, float(c + (e_ - c) * t)) for t in x] if d == "U" else [(float(a + (b - a) * t), c) for t in x]
            B = [(b, q[1]) for q in A] if d == "U" else [(q[0], e_) for q in A]
            (p, n1), (q, n2) = sc.surface_eval(S1, A), sc.surface_eval(S1, B)
            gap = np.linalg.norm(np.array(p) - np.array(q), axis=1).max() / k / s
            if name.startswith("rational"):         # (refused with a message: not supported)
                case(f"close {name} {d}: not changed", (S1[4], S1[5]) == SHAPES["rational"][0]()[4:6], f"{r}")
                continue
            case(f"close {name} {d}", r == {'FINISHED'} and gap < 1e-4, f"{r} gap {gap:.2g} normals {math.degrees(math.acos(min(1, (np.array(n1) * np.array(n2)).sum(1).min()))):.3g}")


def b_planar():
    for name, ob, s in each([x for x in SHAPES if "trimmed" not in x]):
        for kind in ("ALL_U", "ALL_V", "U_AND_V"):
            for proj in ("ADAPTIVE", "CLOSEST"):
                clean()
                ob, s = add("p", SHAPES[name.split(", ")[0]][0](), name.split(", ", 1)[1])
                H0 = np.array(W(ob)[6]).reshape(W(ob)[4], W(ob)[5], 3)
                r, _ = run(ops.planarize_hull, [ob], kind=kind, plane="BEST", project=proj, include_edges=True, iterations=30)
                H = np.array(W(ob)[6]).reshape(H0.shape)

                def off(R):
                    return np.linalg.svd(R - R.mean(0))[1][-1] / k / s
                rows = ([H[i] for i in range(H.shape[0])] if kind == "ALL_U" else [H[:, j] for j in range(H.shape[1])])
                worst = max(off(R) for R in rows)
                moved = np.abs(H - H0).max() / k / s
                case(f"planarize {name} {kind} {proj}", r == {'FINISHED'} and worst < 1e-3 and moved < 40, f"rows off {worst:.2g}, moved {moved:.3g}")


def four_sided(S):
    """A trim loop of four curved sides with corners (u, v fractions of the domain)."""
    (a, b), (c, d) = se.domain(S)
    C = [(0.12, 0.1), (0.85, 0.17), (0.92, 0.83), (0.2, 0.9)]
    P = []
    for i in range(4):
        p, q = np.array(C[i]), np.array(C[(i + 1) % 4])
        n = np.array([q[1] - p[1], p[0] - q[0]])
        P += [p + (q - p) * t + n * 0.07 * math.sin(math.pi * t) * (-1) ** i for t in np.linspace(0, 1, 40, endpoint=False)]
    return [[[float(a + (b - a) * p[0]), float(c + (d - c) * p[1])] for p in P]]


def b_untrim_convert():
    for name, ob, s in each(["degree 5 trimmed", "rational trimmed"]):
        r, made = run(ops.trim_convert, [ob], keep=True)
        case(f"trim convert {name}, holes: refused, nothing changed", r == {'CANCELLED'} and not made and len(json.loads(ob["sc_trim"])["loops"]) == 3, f"{r} {len(made)}")
        clean()
        sh, pl = name.split(", ", 1)
        S = SHAPES[sh][0]()
        ob, s = add("tc", S, pl, four_sided(S))
        S0, L0 = W(ob), loop_pts(ob)
        r, made = run(ops.trim_convert, [ob], keep=True)
        case(f"trim convert {name}: made", r == {'FINISHED'} and made, f"{r} {len(made)}")
        if made:
            Ss = [W(o) for o in made]
            e = max(far(points(x), [S0]) for x in Ss) / s
            t = max(turned(x) for x in Ss)
            e2 = max(far(L[::4], Ss) for L in L0) / s
            # (rational: the fit has no weights, 0.48 mm over an arc of 200 degrees; the tool's message says 1.2 mm)
            note("trim convert", e), note("trim convert edges", e2)
            case(f"trim convert {name}", e < (0.05 if sh.startswith("degree") else 1.0) and t < 80, f"off {e:.3g}, edges {e2:.3g}, turn {t:.0f}, {len(made)} surfaces")
        r, _ = run(ops.untrim, [ob], stages="ALL")
        case(f"untrim {name}", r == {'FINISHED'} and not ob.get("sc_trim") and np.abs(points(W(ob)) - points(S0)).max() / k < 1e-6, r)


def b_mirror():
    for name, ob, s in each():
        for plane, i in (("XZ", 1), ("YZ", 0)):
            S0, a0, L0 = W(ob), area(ob), dense(ob)
            for rev in [x[0] for x in se.MIRROR_REVERSE]:
                r, made = run(ops.duplicate_mirror, [ob], plane=plane, reverse=rev)
                if len(made) != 1:
                    case(f"mirror {name} {plane} {rev}", False, (r, len(made)))
                    continue
                F = np.ones(3)
                F[i] = -1
                e = max(far(points(W(made[0])) * F, [S0]), to_lines(np.vstack(loop_pts(made[0]))[::3] * F, L0)) / s
                note("duplicate mirror", e)
                case(f"mirror {name} {plane} {rev}", e < 1e-3 and abs(area(made[0]) / a0 - 1) < 3e-3, f"{e:.2g}, area {a0:.5g} {area(made[0]):.5g}")


# shells
def box(name, a, b):
    P = np.array([(x, y, z) for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])], dtype=float)
    F = {"xm": (0, 1, 2, 3), "xp": (4, 6, 5, 7), "ym": (0, 4, 1, 5), "yp": (2, 3, 6, 7), "zm": (0, 2, 4, 6), "zp": (1, 5, 3, 7)}      # u x v points in
    return [(name + n, (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [tuple(P[ix[i]]) for i in (0, 2, 1, 3)], None)) for n, ix in F.items()]


def can(name, r, z0, z1, at=(0, 0), parts=1):
    """A closed cylinder: the wall (one closed rational surface or several arcs) and two round caps (trimmed planes)."""
    out = []
    for j in range(parts):
        a0, da, n = 2 * math.pi * j / parts, 2 * math.pi / parts, max(1, 4 // parts)
        kn = [0.0] * 3 + [x for i in range(1, n) for x in (i / n,) * 2] + [1.0] * 3
        P, w = [], []
        for i in range(2 * n + 1):
            c = math.cos(da / n / 2) if i % 2 else 1.0
            for z in (z0, z1):
                P.append((at[0] + r / c * math.cos(a0 + i * da / n / 2), at[1] + r / c * math.sin(a0 + i * da / n / 2), z))
                w.append(c)
        out.append((f"{name}w{j}", (2, 1, kn, [0, 0, 1, 1], 2 * n + 1, 2, P, w)))
    m = 1.2 * r
    for z, up in ((z0, False), (z1, True)):
        Q = [(at[0] + x, at[1] + y, z) for x in (-m, m) for y in (-m, m)]
        S = (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, Q if up else [Q[0], Q[2], Q[1], Q[3]], None)
        lp = [[0.5 + r / (2 * m) * math.cos(2 * math.pi * i / 180), 0.5 + r / (2 * m) * math.sin(2 * math.pi * i / 180)] for i in range(180)]
        out.append((f"{name}c{int(up)}", S, [lp]))
    return out


def shell(parts, place, inside_scale=1.0):
    obs = [add(p[0], p[1], place, p[2] if len(p) > 2 else None)[0] for p in parts]
    r, _ = run(ops.shell_stitch, obs, keep_originals=False, gap=0.05 * k * PLACES[place][1])
    return obs


def seg_area(r, d):
    """Area of the part of a circle of radius r beyond a line d from its centre."""
    return r * r * math.acos(d / r) - d * math.sqrt(r * r - d * d)


def lens(r, q, d):
    """The area common to two circles of radii r and q whose centres are d apart."""
    a, b = math.acos((d * d + r * r - q * q) / (2 * d * r)), math.acos((d * d + q * q - r * r) / (2 * d * q))
    return r * r * a + q * q * b - 0.5 * math.sqrt((-d + r + q) * (d + r - q) * (d - r + q) * (d + r + q))


def pin_in_ball(R, r):
    h = math.sqrt(R * R - r * r)
    return math.pi * r * r * 2 * h + 2 * math.pi * (R - h) ** 2 * (2 * R + h) / 3


def ball(name, r):
    """A closed rational ball with two poles and a seam."""
    c = math.sqrt(0.5)
    ring = [(1, 0, 1), (1, 1, c), (0, 1, 1), (-1, 1, c), (-1, 0, 1), (-1, -1, c), (0, -1, 1), (1, -1, c), (1, 0, 1)]
    arc = [(0, -1, 1), (1, -1, c), (1, 0, 1), (1, 1, c), (0, 1, 1)]
    P = [(r * x * a, r * y * a, r * z) for x, y, _w in ring for a, z, _v in arc]
    w = [p * q for _x, _y, p in ring for _a, _z, q in arc]
    return [(name + "0", (2, 2, [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1], [0, 0, 0, .5, .5, 1, 1, 1], 9, 5, P, w))]


def b_shell2():
    """A second operation on a result, and shells for which a message is due."""
    sb = sys.modules[M + ".shellbool"]

    def go(a, b, op):
        pick([a[0], b[0]])
        sys.modules[M + ".surftools"]._pick_order[:] = [a[0].name, b[0].name]
        r = ops.shell_boolean('EXEC_DEFAULT', op=op, keep_originals=False)
        return r, [o for o in ctx.selected_objects if "sc_surface" in o]
    pi = math.pi
    for place in PLACES:
        f = (PLACES[place][1] * (1.6 if place.startswith("turned") else 1.0)) ** 3
        clean()
        _r, one = go(shell(box("a", (-50, -40, -10), (50, 40, 10)), place), shell(can("b", 12, -25, 30, (10, 5)), place), "SUBTRACT")
        r, two = go(one, shell(box("c", (10, -60, -20), (80, 60, 20)), place), "SUBTRACT")       # across the hole
        want = 60 * 80 * 20 - pi * 144 * 10
        v = volume(two) / f
        case(f"shell: cut across a hole, {place}", r == {'FINISHED'} and abs(v / want - 1) < 5e-3 and sb.open_share(two)[0] < sb.OPEN, f"{v:.6g} want {want:.6g}, {len(two)} surfaces")
        r, three = go(two, shell(can("d", 6, -30, 30, (-20, -36)), place), "SUBTRACT")         # over the edge
        want -= lens2(6, 4) * 20
        v = volume(three) / f
        case(f"shell: a third one, {place}", r == {'FINISHED'} and abs(v / want - 1) < 5e-3 and sb.open_share(three)[0] < sb.OPEN, f"{v:.6g} want {want:.6g}, {len(three)} surfaces")
    cube, flush = box("a", (0, 0, 0), (40, 40, 40)), {     # faces of both in the same place: volumes of union, common part, difference
        "side by side": (box("b", (40, 0, 0), (80, 40, 40)), 128000, 0, 64000),
        "smaller beside": (box("b", (40, 10, 10), (80, 30, 30)), 80000, 0, 64000),
        "sunk, flush top": (box("b", (10, 10, 20), (30, 30, 40)), 64000, 8000, 56000),
        "flush top, over the side": (box("b", (20, 10, 20), (60, 30, 40)), 72000, 8000, 56000),
        "the same": (box("b", (0, 0, 0), (40, 40, 40)), 64000, 64000, 0),
        "pin as high as the box": (can("b", 8, 0, 40, (20, 20)), 64000, pi * 64 * 40, 64000 - pi * 64 * 40)}
    for name, (B, *wants) in flush.items():
        for op, want in zip(("UNION", "INTERSECT", "SUBTRACT"), wants):
            for place in ("origin", "5 m away"):
                clean()
                r, res = go(shell(cube, place), shell(B, place), op)
                if want == 0:
                    case(f"shell {op} {name}, {place}", r == {'CANCELLED'}, r)
                    continue
                off, v = sb.open_share(res)
                case(f"shell {op} {name}, {place}", r == {'FINISHED'} and abs(v / k ** 3 / want - 1) < 5e-3 and off < sb.OPEN, f"{v / k ** 3:.6g} want {want:.6g}, open {off:.2g}, {len(res)} surfaces")
    clean()
    inward = [(n, (*S[:6], [S[6][i] for i in (0, 2, 1, 3)], None)) for n, S in box("b", (20, 20, 20), (60, 60, 60))]
    b = shell(inward, "origin")
    case("shell with its normals inwards: seen", sb.open_share(b)[1] < 0.0 and sb.open_share(b)[0] < sb.OPEN, sb.open_share(b))


def lens2(r, d):
    """The part of a circle of radius r inside a line d from its centre."""
    return math.pi * r * r - seg_area(r, d)


def b_shell():
    sb = sys.modules[M + ".shellbool"]
    B = lambda n, a, b: box(n, a, b)
    pi = math.pi
    cases = {   # name: (first, second, volume of the first, of the second, common)
        "box, pin through": (B("a", (-50, -40, -10), (50, 40, 10)), can("b", 12, -25, 30, (10, 5)), 100 * 80 * 20, pi * 144 * 55, pi * 144 * 20),
        "box, pin of four arcs": (B("a", (-50, -40, -10), (50, 40, 10)), can("b", 12, -25, 30, (10, 5), 4), 100 * 80 * 20, pi * 144 * 55, pi * 144 * 20),
        "box, blind pin": (B("a", (-50, -40, -10), (50, 40, 10)), can("b", 12, 1, 30, (10, 5)), 100 * 80 * 20, pi * 144 * 29, pi * 144 * 9),
        "box, pin over the edge": (B("a", (-50, -40, -10), (50, 40, 10)), can("b", 12, -25, 30, (45, 5)), 100 * 80 * 20, pi * 144 * 55, (pi * 144 - seg_area(12, 5)) * 20),
        "can, box beside its axis": (can("a", 30, 0, 60), B("b", (18, -50, 20), (60, 50, 40)), pi * 900 * 60, 42 * 100 * 20, seg_area(30, 18) * 20),
        "box in box": (B("a", (-50, -40, -10), (50, 40, 10)), B("b", (-20, -20, -5), (20, 20, 5)), 160000, 16000, 16000),
        "can cut through its caps": (can("a", 30, 0, 60), B("b", (5, -50, -10), (60, 50, 70)), pi * 900 * 60, 55 * 100 * 80, seg_area(30, 5) * 60),
        "can over the end of a can": (can("a", 30, 0, 60), can("b", 20, 40, 90, (22, 0)), pi * 900 * 60, pi * 400 * 50, lens(30, 20, 22) * 20),
        "ball in a box's corner": (ball("a", 25), B("b", (0, 0, 0), (60, 70, 80)), 4 / 3 * pi * 25 ** 3, 60 * 70 * 80, pi * 25 ** 3 / 6),
        "ball, pin through the poles": (ball("a", 25), can("b", 7, -40, 40), 4 / 3 * pi * 25 ** 3, pi * 49 * 80, pin_in_ball(25, 7)),
        "box, corner": (B("a", (0, 0, 0), (40, 40, 40)), B("b", (25, 28, 30), (60, 70, 80)), 64000, 35 * 42 * 50, 15 * 12 * 10)}
    for name, (A, Bp, va, vb, common) in cases.items():
        for place in PLACES:
            s = PLACES[place][1]
            f = (s * (1.6 if place.startswith("turned") else 1.0)) ** 3
            for op, want in (("UNION", va + vb - common), ("INTERSECT", common), ("SUBTRACT", va - common)):
                clean()
                a, b = shell(A, place), shell(Bp, place)
                if op == "UNION" and place == "origin":
                    for ob, v in ((a, va), (b, vb)):
                        n = {o.get("sc_shell") for o in ob}
                        case(f"shell stitch {name}", len(n) == 1 and None not in n and abs(abs(volume(ob)) / f / v - 1) < 1e-2, f"{n} volume {volume(ob):.6g} want {v:.6g}")
                pick([a[0], b[0]])
                sys.modules[M + ".surftools"]._pick_order[:] = [a[0].name, b[0].name]
                try:
                    r = ops.shell_boolean('EXEC_DEFAULT', op=op, keep_originals=False)
                except RuntimeError as e:
                    r = str(e)[-200:]
                res = [o for o in ctx.selected_objects if "sc_surface" in o]
                v = volume(res) / f if res else 0.0
                note("shell open share", sb.open_share(res)[0] if res else 0.0)
                note("shell volume %", 100 * abs(abs(v) / want - 1) if want and res else 0)
                case(f"shell {op} {name}, {place}", r == {'FINISHED'} and abs(v / want - 1) < (1e-2 if "ball" in name else 5e-3) and sb.open_share(res)[0] < sb.OPEN,
                     f"{r} volume {v:.6g} want {want:.6g}, {len(res)} surfaces")     # (a ball's display mesh is 0.9 % smaller than the ball)
                if op == "SUBTRACT" and res and place in ("origin", "5 m away"):
                    sh = res[0]["sc_shell"]
                    r, _ = run(ops.shell_unstitch, [res[0]])
                    left = [o for o in bpy.data.objects if o.get("sc_shell") == sh]
                    case(f"shell unstitch {name}, {place}", r == {'FINISHED'} and not left, f"{r} {len(left)}")


def b_trim_script():
    for name, ob, s in each():
        sh, pl = name.split(", ", 1)
        for typ in ("KEEP", "DISCARD", "DIVIDE"):
            cu_ = 0.52 if SHAPES[sh][1] else 0.4                # (trimmed: over the edge of a hole)
            for cutter in ("tube", "sheet"):
                clean()
                ob, s = add("t", SHAPES[sh][0](), pl, loops3(SHAPES[sh][0]()) if SHAPES[sh][1] else None)
                S0, a0, edges = W(ob), area(ob), dense(ob)
                L = Matrix(ob.matrix_world)
                (a, b), (c, d) = se.domain(S0)
                mid = np.array(sc.surface_eval((*S0[:6], [tuple(np.array(L.inverted() @ __import__("mathutils").Vector(p)) / k / s) for p in S0[6]], S0[7]), [(a + cu_ * (b - a), c + 0.5 * (d - c))])[0][0])
                nrm = np.array(sc.surface_eval((*S0[:6], [tuple(np.array(L.inverted() @ __import__("mathutils").Vector(p)) / k / s) for p in S0[6]], S0[7]), [(a + cu_ * (b - a), c + 0.5 * (d - c))])[1][0])
                e1 = np.cross(nrm, (0.3, 0.2, 1.0) if abs(nrm[2]) < 0.8 else (1.0, 0.1, 0))
                e1 /= np.linalg.norm(e1)
                e2 = np.cross(nrm, e1)
                if cutter == "tube":
                    T = can("cut", 11, -14, 14)[0][1]
                    P = [tuple(mid + p[0] * e1 + p[1] * e2 + p[2] * nrm) for p in T[6]]
                else:
                    T = G["_sw_plate"](lambda u, v: (400 * u - 200, 8 * math.sin(5 * u), 30 * v - 15), 5, 1, (0.3, 0.5, 0.7))
                    P = [tuple(mid + p[0] * e1 + p[1] * e2 + p[2] * nrm) for p in T[6]]
                    if sh in ("rational", "rational trimmed", "closed"):        # across the whole surface: square to the axis
                        P = [(p[0] * 0.6, 60 * (p[2] / 15), 50 + p[1]) for p in T[6]]
                cu, _s = add("cutter", (*T[:6], P, T[7]), pl)
                at = np.array(L @ __import__("mathutils").Vector(mid * k * s)) if cutter == "tube" else np.array(sc.surface_eval(S0, [(a + 0.3 * (b - a), c + 0.08 * (d - c))])[0][0])
                old = {o.name for o in bpy.data.objects}
                try:
                    r = ops.trim('EXEC_DEFAULT', surfaces=ob.name, cutters=cu.name, point=tuple(at), trim_type=typ)
                except RuntimeError as e:
                    case(f"trim {name} {cutter} {typ}", False, str(e)[-200:])
                    continue
                ctx.view_layer.update()
                parts = [ob] + new(old)
                if r != {'FINISHED'}:
                    case(f"trim {name} {cutter} {typ}", False, r)
                    continue
                Sc = W(cu)
                
                off = max(min(far([p], [Sc]), to_lines([p], edges)) for o in parts for lp in loop_pts(o) for p in lp[::4]) / s
                a1 = sum(area(o) for o in parts)
                share = a1 / a0
                key = (sh, pl, cutter)
                AREA.setdefault(key, {})[typ] = share
                note("trim edge to the cutter", off)
                case(f"trim {name} {cutter} {typ}", off < 0.011 and (typ != "DIVIDE" or abs(share - 1) < 3e-3 and len(parts) >= 2), f"edge {off:.3g}, share {share:.4g}, {len(parts)} parts")
                if typ == "DISCARD" and "KEEP" in AREA[key]:
                    case(f"trim {name} {cutter}: kept + discarded", abs(AREA[key]["KEEP"] + share - 1) < 3e-3, AREA[key])


AREA = {}


def b_symmetric():
    sm = sys.modules[M + ".symmodel"]
    for name, ob, s in each(places=("origin", "5 m away", "turned, scaled")):
        r, made = run(ops.symmetric_modeling, [ob])
        ctx.view_layer.update()
        case(f"symmetric modeling {name}", r == {'FINISHED'}, f"{r} {len(made)}")


BLOCKS = {"detach": b_detach, "insert": b_insert, "extend": b_extend, "attach": b_attach, "close": b_close_reverse, "planar": b_planar, "convert": b_untrim_convert,
          "mirror": b_mirror, "shell": b_shell, "shell2": b_shell2, "trim": b_trim_script, "symmetric": b_symmetric}
only = [x for x in os.environ.get("STRESS_ONLY", "").split(",") if x]
for name, fn in BLOCKS.items():
    if only and name not in only:
        continue
    t0 = time.time()
    n0 = len(OUT)
    try:
        fn()
    except Exception:
        case(name + " (no exception)", False, traceback.format_exc(limit=6))
    clean()
    bad = sum(1 for o in OUT[n0:] if not o[1])
    print(f"BLOCK {name}: {len(OUT) - n0} cases, {bad} faults, {time.time() - t0:.0f} s", flush=True)
for n, ok, info in OUT:
    if not ok:
        print("STRESS FAIL", n, "|", info)
for w in sorted(WORST):
    print(f"WORST {w}: {WORST[w]:.3g}")
print(f"STRESS {sum(1 for o in OUT if o[1])} passed, {sum(1 for o in OUT if not o[1])} failed")
