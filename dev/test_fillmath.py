# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of Fill Surface's maths (fillmath.py; no Blender needed): python dev/test_fillmath.py

Holes cut from surfaces with a known shape (lengths in mm): every side must be met, the inside must come out as the shape it was cut from."""
import importlib.util
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("fillmath", os.path.join(HERE, "..", "blender_addon", "surfcore_surfacing", "fillmath.py"))
fm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fm)
good, bad = 0, 0


def ok(what, cond, info=""):
    global good, bad
    good, bad = good + bool(cond), bad + (not cond)
    print(("ok    " if cond else "FAILED ") + what + (f"  ({info})" if info else ""), flush=True)


def border(f, path, n=41, level=2, e=1e-3):
    """A side: the line path(t) = (a, b) on the surface f(a, b), sampled with its normals and second forms (differences of f). The hole lies to the
    left of it in (a, b)."""
    P, N, W, In = [], [], [], []
    for t in np.linspace(0.0, 1.0, n):
        a, b = path(t)
        c = f(a, b)
        fa, fb = (f(a + e, b) - f(a - e, b)) / (2 * e), (f(a, b + e) - f(a, b - e)) / (2 * e)
        faa, fbb = (f(a + e, b) - 2 * c + f(a - e, b)) / e ** 2, (f(a, b + e) - 2 * c + f(a, b - e)) / e ** 2
        fab = (f(a + e, b + e) - f(a + e, b - e) - f(a - e, b + e) + f(a - e, b - e)) / (4 * e * e)
        m, w = fm.second_form(fa, fb, faa, fab, fbb)
        (a0, b0), (a1, b1) = path(t - 1e-4), path(t + 1e-4)
        T = fa * (a1 - a0) + fb * (b1 - b0)
        left = fa * (b0 - b1) + fb * (a1 - a0)
        left = left - T * (left @ T) / (T @ T)
        P.append(c), N.append(m), W.append(w), In.append(left / np.linalg.norm(left))
    return fm.Border(P, N, W, level=level, In=In)


def ring(f, corners, **kw):
    """Sides along straight lines in (a, b) between the corners."""
    k = [np.array(c, float) for c in corners]
    return [border(f, lambda t, p=p, q=q: p + (q - p) * t, **kw) for p, q in zip(k, k[1:] + k[:1])]


def inside(F, n=25):
    g = np.linspace(0.03, 0.97, n)
    q = np.stack(np.meshgrid(g, g, indexing="ij"), -1).reshape(-1, 2)
    q = q[F.layout.inside(q)]
    return F.sheet.rows(q, 0, 0) @ F.X


def told(m):
    return f"{m['degree']} {m['spans']} G0 {m['G0']:.2g} mm, G1 {m['G1']:.2g} deg, G2 {100 * m['G2']:.2g} %"


def hill(x, y):
    return np.array([x, y, 30 - 0.0022 * (x * x + 1.6 * y * y) + 0.0009 * x * y + 4e-6 * x ** 3 - 7e-6 * x * y * y])


def ball(a, b, r=60.0):
    return r * np.array([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)])


def pipe(a, z, r=50.0):
    return np.array([r * np.cos(a / r), r * np.sin(a / r), z])


def t_known():
    for name, corners in (("4 sides", [(-95, -70), (85, -90), (110, 60), (-70, 85)]), ("5 sides", [(-90, -75), (60, -95), (120, 10), (35, 100), (-100, 55)]),
                          ("6 sides", [(-60, -90), (55, -95), (125, -15), (80, 70), (-20, 105), (-115, 25)]), ("3 sides", [(-80, -60), (90, -50), (0, 90)]),
                          ("an L, 6 sides", [(-90, -90), (90, -90), (90, -10), (0, -10), (0, 90), (-90, 90)])):
        for level in (1, 2):
            t = time.time()
            F, m = fm.fill(ring(hill, corners, level=level))
            t = time.time() - t
            S = inside(F)
            d = np.abs([p[2] - hill(p[0], p[1])[2] for p in S]).max()
            ok(f"{name}, G{level}: met, and the inside as it was", m["kept"] and d < (0.01 if level == 2 else 0.6) and m["spans"] == (1, 1), f"{told(m)}, inside {d:.2g} mm, {t:.2f} s")


def t_turned():
    """The same hole anywhere and any way round, sides in any order, comes out the same."""
    B = ring(hill, [(-90, -75), (60, -95), (120, 10), (35, 100), (-100, 55)])
    F0, _m = fm.fill(B)
    a = 0.7
    R = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    mv = [fm.Border(b.P @ R.T + 5000, b.N @ R.T, R @ b.W @ R.T, In=b.In @ R.T) for b in B]
    mv = [mv[i] if i % 2 else mv[i].turned() for i in (2, 0, 4, 1, 3)]
    run, gap = fm.in_order(mv)
    mv = [mv[i].turned() if back else mv[i] for i, back in run]
    F1, m = fm.fill(mv)
    S = (inside(F1) - 5000) @ R
    d = np.abs([p[2] - hill(p[0], p[1])[2] for p in S]).max()
    ok("moved, turned, sides in any order and direction", gap < 1e-6 and m["kept"] and d < 0.01, f"{told(m)}, inside {d:.2g} mm")


def t_hard():
    """Strongly curved holes. (Half a ball from its rim alone comes out flatter than the ball: its rim is met, the rest is free.)"""
    tri = [border(ball, lambda t: (t * np.pi / 2, 0.0)), border(ball, lambda t: (np.pi / 2, t * 1.45)), border(ball, lambda t: (np.pi / 2 * (1 - t), 1.45)), border(ball, lambda t: (0.0, 1.45 * (1 - t)))]
    for name, sides, shape in (
            ("an eighth of a ball (cut at the pole)", tri, lambda S: np.abs(np.linalg.norm(S, axis=1) - 60)),
            ("a round hole in a ball, one closed edge", [border(ball, lambda t: (2 * np.pi * t, 0.6), n=121)], lambda S: np.abs(np.linalg.norm(S, axis=1) - 60)),
            ("half a ball, one closed edge", [border(ball, lambda t: (2 * np.pi * t, 0.0), n=121)], lambda S: np.abs(np.linalg.norm(S, axis=1) - 60)),
            ("a hole in a pipe, 120 degrees wide", ring(pipe, [(-52, -40), (52, -40), (52, 40), (-52, 40)]), lambda S: np.abs(np.hypot(S[:, 0], S[:, 1]) - 50)),
            ("a hole in a pipe, 160 degrees wide", ring(pipe, [(-70, -40), (70, -40), (70, 40), (-70, 40)]), lambda S: np.abs(np.hypot(S[:, 0], S[:, 1]) - 50)),
            ("a hole in a pipe, 270 degrees wide", ring(pipe, [(-118, -40), (118, -40), (118, 40), (-118, 40)]), lambda S: np.abs(np.hypot(S[:, 0], S[:, 1]) - 50))):
        t = time.time()
        F, m = fm.fill(sides, max_spans=11)
        t = time.time() - t
        d = shape(inside(F)).max()
        ok(name, m["kept"] and d < (20 if name.startswith("half") else 0.6) and F.folds() == 0, f"{F.layout.how}, {told(m)}, inside {d:.2g} mm, {t:.2f} s")


def t_untrimmed():
    for name, f, c in (("a hill", hill, [(-95, -70), (85, -90), (110, 60), (-70, 85)]), ("a pipe, 160 degrees", pipe, [(-70, -40), (70, -40), (70, 40), (-70, 40)]),
                       ("a pipe, 270 degrees", pipe, [(-118, -40), (118, -40), (118, 40), (-118, 40)])):
        t = time.time()
        F, m = fm.fill(ring(f, c), untrimmed=True)
        t = time.time() - t
        S = inside(F)
        d = np.abs([p[2] - f(p[0], p[1])[2] for p in S]).max() if f is hill else np.abs(np.hypot(S[:, 0], S[:, 1]) - 50).max()
        n = F.sheet.nu
        c0 = np.linalg.norm(F.X[0] - f(*c[0]))
        ok(f"untrimmed, {name}: the corners on the corners, the sides met", m["kept"] and d < 0.3 and c0 < 0.01, f"{told(m)}, inside {d:.2g} mm, corner {c0:.1g}, {n} CVs, {t:.2f} s")


def t_contradiction():
    """Four surfaces that bend away from a flat square: at the corners no surface can have both curvatures. Something near is built with few CVs."""
    f = [lambda u, v: np.array([100 * u, 60 * (v - 1), -10 * (1 - v) ** 2]), lambda u, v: np.array([100 + 60 * u, 100 * v, -10 * u * u]),
         lambda u, v: np.array([100 * u, 100 + 60 * v, -10 * v * v]), lambda u, v: np.array([60 * (u - 1), 100 * v, -10 * (1 - u) ** 2])]
    for level in (0, 1, 2):
        B = [border(f[0], lambda t: (t, 1.0), level=level), border(f[1], lambda t: (0.0, t), level=level), border(f[2], lambda t: (1 - t, 0.0), level=level),
             border(f[3], lambda t: (1.0, 1 - t), level=level)]
        for how in (True, False):
            t = time.time()
            F, m = fm.fill(B, untrimmed=how)
            ok(f"contradicting surroundings, G{level}, {'untrimmed' if how else 'trimmed'}", m["G0"] < 0.02 and m["G1"] < 0.3 and F.folds() == 0 and (m["kept"] or level),
               f"{told(m)}, kept {m['kept']}, {time.time() - t:.2f} s")


def t_flip():
    """The normal goes with the surroundings, the trim and the measures stay."""
    B = ring(hill, [(-90, -75), (60, -95), (120, 10), (35, 100), (-100, 55)])
    for way in (1.0, -1.0):
        F, m = fm.fill([fm.Border(b.P, way * b.N, way * b.W, level=2, In=b.In) for b in B])
        F.flip()
        L = np.array(F.loop())
        n = np.cross(F.sheet.rows(L, 1, 0) @ F.X, F.sheet.rows(L, 0, 1) @ F.X)
        S = F.sheet.rows(L, 0, 0) @ F.X
        d = max(np.abs(S - np.concatenate([b.P for b in B])[:, None]).sum(2).min(1).max(), 0)
        ok(f"normal {'with' if way > 0 else 'against'}: turned over where needed", all((n @ (way * B[0].N[0])) > 0) and d < 1e-3 and abs(F.measure()["G2"] - m["G2"]) < 1e-6, f"{d:.2g}")


if __name__ == "__main__":
    for t in [v for k, v in list(globals().items()) if k.startswith("t_")]:
        if len(sys.argv) < 2 or sys.argv[1] in t.__name__:
            t()
    print(f"{good} passed, {bad} failed")
    sys.exit(bad > 0)
