# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Checker on made-up parts with planted faults of known size (hits, misses, false alarms counted in all four phases), then speed:
python dev/run_checks.py --both --script dev/stress_surface_checker.py      SIZES=500,5000 (0: no speed), SHOW=1: every finding"""
import importlib
import json
import math
import os
import time

import bpy
import numpy as np

SC = importlib.import_module(M + ".surfacecheck")
R = importlib.import_module(M + ".surfacerules")
TRIM = importlib.import_module(M + ".importing").TRIM_KEY
ctx = bpy.context
wm = ctx.window_manager
k = 1.0 / importlib.import_module(M + ".units").mm_per_unit(ctx.scene)       # mm in scene units


BAD = []


def bern(c, x0, x1):
    """The polynomial sum c[i] x^i over x0..x1 as Bezier values (degree 5)."""
    P = np.polynomial.Polynomial(c)(np.polynomial.Polynomial([x0, x1 - x0])).coef
    q = np.zeros(6)
    q[:len(P)] = P[:6]
    return [sum(math.comb(i, j) / math.comb(5, j) * q[j] for j in range(i + 1)) for i in range(6)]


BASE = [0.0, 0.0, 1e-3, 5e-6]           # z over x (mm): curved, no line of it flat


def plus(power, c, at=100.0):
    q = np.polynomial.Polynomial(BASE) + np.polynomial.Polynomial([-at, 1.0]) ** power * c
    return list(q.coef)


def patch(name, x0, x1, y0, y1, off=(0, 0, 0), c=BASE, loops=None, order=None, my=0.0):
    """z = c(x) + my y^2 as one Bezier surface of degree 5 x 3, moved by `off` (mm)."""
    z = bern(c, x0, x1)
    zy = [my * v for v in (y0 * y0, y0 * y0 + 2 * y0 * (y1 - y0) / 3, y1 * y1 - 2 * y1 * (y1 - y0) / 3, y1 * y1)]
    P = np.array([[(x0 + (x1 - x0) * i / 5 + off[0], y0 + (y1 - y0) * j / 3 + off[1], z[i] + zy[j] + off[2]) for j in range(4)] for i in range(6)])
    if order == "flip":
        P = P[::-1]
    if order == "turn":                 # the same surface with u and v exchanged and v reversed
        return surf(name, np.transpose(P, (1, 0, 2))[:, ::-1], 3, 5, loops)
    return surf(name, P, 5, 3, loops)


def surf(name, P, du, dv, loops=None, ku=None, kv=None):
    nu, nv = P.shape[:2]
    ku = ku or [0.0] * (du + 1) + [1.0] * (du + 1)
    kv = kv or [0.0] * (dv + 1) + [1.0] * (dv + 1)
    o = root.create_cage(name, (du, dv, ku, kv, nu, nv, [tuple(float(c) * k for c in p) for p in P.reshape(-1, 3)], None), [ctx.scene.collection])
    if loops:
        o[TRIM] = json.dumps({"loops": loops})
    return o


def grid(tag, off, n=3, m=3, skip=(), **kw):
    return [patch(f"{tag}{i}{j}", 100.0 * i, 100.0 * (i + 1), 80.0 * j, 80.0 * (j + 1), off, my=4e-4, **kw) for i in range(n) for j in range(m) if (i, j) not in skip]


def circle(cx, cy, r, n, x0, x1, y0, y1, turn=1, start=0.0):
    a = [start + turn * 2 * math.pi * i / n for i in range(n)]
    return [[(cx + r * math.cos(t) - x0) / (x1 - x0), (cy + r * math.sin(t) - y0) / (y1 - y0)] for t in a]


BOX = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]


def clean_part(tag, off):
    """3 x 3 surfaces of one polynomial, one with a round hole filled by a surface of its own (trims stored with different points), two trimmed along a
    slanted line, a wall at 90 degrees along one side, a second skin 2 mm below (material thickness) with its strip between them."""
    grid(tag, off, skip={(1, 1), (0, 0)})
    patch(tag + "hole", 100, 200, 80, 160, off, my=4e-4, loops=[BOX, circle(150, 120, 25, 180, 100, 200, 80, 160, -1)])
    patch(tag + "disc", 115, 190, 85, 150, off, my=4e-4, loops=[circle(150, 120, 25, 233, 115, 190, 85, 150, 1, 0.3)])
    patch(tag + "cutA", 0, 100, 0, 80, off, my=4e-4, loops=[[[0, 0], [0.3, 0], [0.7, 1], [0, 1]]])
    patch(tag + "cutB", 0, 100, 0, 80, off, my=4e-4, loops=[[[0.3, 0], [1, 0], [1, 1], [0.7, 1]]])
    for i in range(3):
        z = bern(BASE, 100.0 * i, 100.0 * (i + 1))
        P = np.array([[(100.0 * i + 20.0 * a + off[0], off[1], z[a] + off[2] + h) for h in (0.0, -30.0)] for a in range(6)])
        surf(f"{tag}wall{i}", P[:, ::-1], 5, 1)


PLANTED = []            # (check, names, place or None, value or None, tolerance, phases where it counts, phases where it is only reported)
C, D, A, F = R.NAMES
X = [0.0]


def pair(tag, second, c=None, off=(0, 0, 0), first=None):
    X[0] += 1000.0
    o = (X[0], 2000.0, 0.0)
    a = patch(tag + "_a", 0, 100, 0, 80, o, **(first or {}))
    b = second((o[0] + off[0], o[1] + off[1], o[2] + off[2]))
    return a.name, b.name, np.array(o)


def plant(check, names, at, value, tol, on, info=()):
    PLANTED.append((check, set(names), None if at is None else np.asarray(at, dtype=float), value, tol, set(on), set(info)))


def faults_part():
    f = np.polynomial.Polynomial(BASE)
    s1, s2 = f.deriv()(100.0), f.deriv(2)(100.0)
    z = f(100.0)
    edge = lambda o: (o[0] + 100.0, None, o[2] + z)         # noqa: E731
    # joints
    a, b, o = pair("gap", lambda o: patch("gap_b", 100, 200, 0, 80, o), off=(0, 0, 0.03))
    plant("g0", (a, b), edge(o), 0.03, 0.001, (A, F))
    a, b, o = pair("gapx", lambda o: patch("gapx_b", 100, 200, 0, 80, o), off=(0.03, 0, 0.03 * s1))
    plant("g0", (a, b), edge(o), 0.03 * math.hypot(1, s1), 0.001, (A, F))
    c1 = math.tan(math.atan(s1) + math.radians(0.3)) - s1
    a, b, o = pair("kink", lambda o: patch("kink_b", 100, 200, 0, 80, o, c=plus(1, c1)))
    plant("g1", (a, b), edge(o), 0.3, 0.002, (D, A, F))
    c2 = 0.5 * s2 * (1.12 / 0.88 - 1.0)
    a, b, o = pair("curv", lambda o: patch("curv_b", 100, 200, 0, 80, o, c=plus(2, c2)))
    plant("g2", (a, b), edge(o), 12.0, 0.05, (A, F))
    # k' = (z''' (1 + z'^2) - 3 z' z''^2) / (1 + z'^2)^3
    w = 1.0 + s1 * s1
    flow = lambda t: (t * w - 3.0 * s1 * s2 * s2) / w ** 3  # noqa: E731
    c3 = 6e-6
    t0, t1, kk = flow(f.deriv(3)(100.0)), flow(f.deriv(3)(100.0) + 6 * c3), s2 / w ** 1.5
    a, b, o = pair("flow", lambda o: patch("flow_b", 100, 200, 0, 80, o, c=plus(3, c3)))
    plant("g3", (a, b), edge(o), 100.0 * abs(t0 - t1) / max(abs(t0) + abs(t1), 2 * kk * kk), 0.2, (F,), (A,))
    a, b, o = pair("sharp", lambda o: patch("sharp_b", 100, 200, 0, 80, o, c=plus(1, 0.2)))
    plant("design", (a, b), None, None, 0, (), (C, D, A, F))
    # small things
    X[0] += 1000.0
    o = (X[0], 2000.0, 0.0)
    e = 0.08 / math.sqrt(2.0)
    n = patch("mini", 0, 100, 0, 80, o, c=[0.0], loops=[[[0, 0], [1, 0], [1, 1 - e / 80], [1 - e / 100, 1], [0, 1]]]).name
    plant("edge", (n,), (o[0] + 100.0, o[1] + 80.0, 0.0), 0.08, 1e-4, (D, A, F))
    X[0] += 1000.0
    n = patch("sliver", 0, 0.08, 0, 80, (X[0], 2000.0, 0.0), c=[0.0]).name
    plant("sliver", (n,), None, 0.08, 1e-4, (D, A, F))
    X[0] += 1000.0
    n = patch("slivertrim", 0, 100, 0, 80, (X[0], 2000.0, 0.0), c=[0.0], loops=[[[0.1, 0.5], [0.9, 0.5], [0.9, 0.503], [0.1, 0.503]]]).name
    plant("sliver", (n,), None, 0.24, 1e-3, (F,))
    # two of them
    for tag, off, kind in (("copy", (0, 0, 0), None), ("copynear", (0, 0, 0.005), None), ("copyturned", (0, 0, 0), "turn")):
        a, b, o = pair(tag, lambda o: patch(tag + "_b", 0, 100, 0, 80, o, order=kind), off=off)
        plant("dup", (a, b), None, off[2] * 1.0, 1e-4, (C, D, A, F))
    a, b, o = pair("lying", lambda o: patch("lying_b", 30, 60, 20, 50, o))
    plant("dup", (a, b), None, 0.0, 1e-6, (C, D, A, F))
    pair("apart", lambda o: patch("apart_b", 0, 100, 0, 80, o), off=(0, 0, 0.1))        # 0.1 mm above: no copy
    # turned over
    X[0] += 1000.0
    grid("turn", (X[0], 2000.0, 0.0), skip={(1, 1)})
    n = patch("turn_over", 100, 200, 80, 160, (X[0], 2000.0, 0.0), my=4e-4, order="flip").name
    plant("flipped", (n,), None, None, 0, (D, A, F), (C,))
    X[0] += 1000.0
    xs = [0.0, 130.0, -30.0, 100.0]
    n = surf("folded", np.array([[(X[0] + x, 2000.0 + 27.0 * j, 5.0 * (i in (1, 2))) for j in range(4)] for i, x in enumerate(xs)]), 3, 3).name
    plant("fold", (n,), None, None, 0, (C, D, A, F))
    plant("net", (n,), None, None, 0, (D, A, F), (C,))
    X[0] += 1000.0
    xs = [0.0, 60.0, 50.0, 40.0, 100.0]
    n = surf("netonly", np.array([[(X[0] + x, 2000.0 + 27.0 * j, 0.0) for j in range(4)] for x in xs]), 4, 3).name
    plant("net", (n,), None, None, 0, (D, A, F), (C,))
    # layout, trims
    X[0] += 1000.0
    n = surf("wavy", np.array([[(X[0] + 20.0 * i, 2000.0 + 27.0 * j, (0, 6, -6, 6, -6, 6, 0)[i]) for j in range(4)] for i in range(7)]), 3, 3,
             ku=[0, 0, 0, 0, 0.25, 0.5, 0.75, 1, 1, 1, 1]).name
    plant("wavy", (n,), None, 4, 0, (D, A, F))
    X[0] += 1000.0
    n = surf("degree", np.array([[(X[0] + 20.0 * i, 2000.0 + 27.0 * j, 0.0) for j in range(4)] for i in range(10)]), 9, 3).name
    plant("degree", (n,), None, 9, 0, (A, F))
    X[0] += 1000.0
    n = surf("spans", np.array([[(X[0] + 20.0 * i, 2000.0 + 27.0 * j, 0.0) for j in range(4)] for i in range(13)]), 3, 3,
             ku=[0.0] * 3 + [i / 10 for i in range(11)] + [1.0] * 3).name
    plant("spans", (n,), None, 10, 0, (A, F))
    X[0] += 1000.0
    n = surf("knots", np.array([[(X[0] + 20.0 * i, 2000.0 + 27.0 * j, 0.1 * i * i) for j in range(4)] for i in range(6)]), 3, 3,
             ku=[0, 0, 0, 0, 0.5, 0.5, 1, 1, 1, 1]).name
    plant("knots", (n,), None, None, 0, (A, F), (D,))
    X[0] += 1000.0
    P = np.array([[(X[0] + 20.0 * i, 2000.0 + 27.0 * j, 0.0 if i < 4 else 20.0 * (i - 3) * math.tan(math.radians(1.0))) for j in range(4)] for i in range(7)])
    n = surf("inside", P, 3, 3, ku=[0, 0, 0, 0, 0.5, 0.5, 0.5, 1, 1, 1, 1]).name
    plant("g1", (n,), (X[0] + 60.0, None, 0.0), 1.0, 1e-3, (C, D, A, F))
    plant("knots", (n,), None, None, 0, (A, F), (D,))
    X[0] += 1000.0
    n = patch("cross", 0, 100, 0, 80, (X[0], 2000.0, 0.0), c=[0.0], loops=[[[0.1, 0.1], [0.9, 0.9], [0.9, 0.1], [0.1, 0.8]]]).name
    plant("trim", (n,), None, None, 0, (C, D, A, F))
    X[0] += 1000.0
    n = surf("pole", np.array([[(X[0] + 30.0 * i, 2000.0 + 27.0 * (j - 1.5) * i / 3, 0.0) for j in range(4)] for i in range(4)]), 3, 3).name
    plant("degen", (n,), (X[0], 2000.0, 0.0), None, 0, (F,), (D, A))


def tell(f):
    return f"{f['mode']:4} {R.TITLE[f['check']]:24} {f['text']:34} {R.shown(f['check'], f['limit']):10} {' / '.join(f['names'])}  {np.round(f['at'], 2)}"


def check_phases(label):
    hits = misses = false = 0
    for name in R.NAMES:
        SC.load_phase(wm, name)
        SC.judge(ctx)
        found, left = SC.STATE["findings"], []
        want = [(p, mode) for p in PLANTED for mode, where in (("ON", p[5]), ("INFO", p[6])) if name in where]
        for (check, names, at, value, tol, _on, _i), mode in want:
            got = [f for f in found if f["check"] == check and set(f["names"]) == names and f["mode"] == mode]
            good = len(got) == 1
            if good and value is not None:
                good = abs(got[0]["value"] - value) <= tol + 1e-12
            if good and at is not None:
                good = all(math.isnan(b) or abs(a - b) < 0.2 for a, b in zip(got[0]["at"], at))
            if good:
                hits += 1
                left.append(id(got[0]))
            else:
                misses += 1
                print("MISS", name, check, names, value, [(g["value"], g["at"]) for g in got])
        for f in found:
            if id(f) not in left:
                false += 1
                print("FALSE", name, tell(f))
        if os.environ.get("SHOW"):
            print(f"--- {name}: {R.verdict(found, name, len(SC.STATE['part'].names))}")
            for f in found:
                print("   ", tell(f))
    print(f"{label}: {hits} hits, {misses} misses, {false} false alarms")
    if misses or false:
        BAD.append(label)


def fresh():
    PLANTED.clear()
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    ctx.view_layer.update()


def hollow_skin(start, but=None):
    """These skins are hollow all over on the side their normals show (one bowl, open along its border):
    listed apart once as a Designed Hollow, over all their surfaces."""
    names = [o.name for o in bpy.data.objects if o.name.startswith(start) and "sc_surface" in o and not (but and o.name.startswith(but))]
    plant("recess", names, None, None, 0, (), R.NAMES)


SC.ready(wm)
fresh()
clean_part("clean", (0.0, 0.0, 0.0))
ctx.view_layer.update()
print(SC.run(ctx, "ALL", []))
for i in range(3):          # the walls meet the skin at 90 degrees: design edges, no faults
    plant("design", (f"cleanwall{i}", "cleancutA" if i == 0 else f"clean{i}0"), None, None, 0, (), R.NAMES)
plant("design", ("cleanwall0", "cleancutB"), None, None, 0, (), R.NAMES)
hollow_skin("clean", "cleanwall")
check_phases("clean part")
fresh()
faults_part()
for p in PLANTED:           # (None in a place: any)
    if p[2] is not None:
        p[2][np.isnan(p[2])] = np.nan
ctx.view_layer.update()
print(SC.run(ctx, "ALL", []))
hollow_skin("turn")
check_phases("planted faults")

for n in [int(x) for x in os.environ.get("SIZES", "500").split(",") if int(x)]:
    fresh()
    m = int(math.sqrt(n))
    t = time.perf_counter()
    for i in range(m):
        for j in range(n // m):
            patch(f"s{i}_{j}", 10.0 * i, 10.0 * (i + 1), 10.0 * j, 10.0 * (j + 1), c=[0, 0, 1e-4, 1e-8], my=1e-4)
    ctx.view_layer.update()
    made = time.perf_counter() - t
    say = SC.run(ctx, "ALL", [])
    print(f"{n} surfaces (made in {made:.1f} s): {say}, {SC.STATE['edges']} edges")
    t = time.perf_counter()
    SC.judge(ctx)
    print(f"   judged again in {time.perf_counter() - t:.2f} s")
SC.clear(ctx)
print("FAIL " + ", ".join(BAD) if BAD else "ok")
