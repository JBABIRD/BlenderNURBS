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


def t_guide_ends():
    """A guide that leaves a side at an angle to the surface beside it is named with its side; one that leaves along it, ends inside the hole or ends on a
    G0 side is not."""
    R, h = 60.0, np.radians(8)

    def ball(a, b):
        return R * np.array([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)])

    def sides(level=1):
        return [border(ball, lambda t, i=i: ((i + t) * np.pi / 2, h), level=level) for i in range(4)]
    A = np.linspace(h, np.pi - h, 161)
    for tilt in (0.0, 3.0):
        # the arc over the top; tilted: it starts on the rim at y = 30 and leaves it at so many degrees to the ball
        on = ball(np.pi / 4, h)
        n, up = on / R, np.cross(np.cross(on / R, (0, 0, 1.0)), on / R)
        up /= np.linalg.norm(up)
        d = np.cos(np.radians(tilt)) * up + np.sin(np.radians(tilt)) * n
        g = np.stack([on + d * x for x in np.linspace(0.0, 40.0, 81)])                # (straight; its other end is free)
        e = fm.guide_ends(sides(), [g])
        ok(f"a guide leaves a side at {tilt:g} degrees: told with its side", len(e) == 1 and abs(e[0][0] - tilt) < 0.02 and e[0][1] == 0, e)
        ok("   not beside a G0 side", fm.guide_ends(sides(0), [g]) == [])
    arc = np.stack([R * np.cos(A), 0 * A, R * np.sin(A)], 1)
    e = fm.guide_ends(sides(), [arc])
    ok("both ends of an arc over the ball: along it", len(e) == 2 and max(x for x, _i in e) < 0.05, e)
    ok("a guide that ends inside the hole: nothing to tell", fm.guide_ends(sides(), [arc[20:-20]]) == [])


def t_ring():
    """Edges that run on past the hole: only their pieces round it."""
    line = lambda *p: np.concatenate([np.linspace(a, b, 60)[:-1] for a, b in zip(p, p[1:])] + [[p[-1]]]).astype(float)
    a, b = line((-20, 0, 0), (120, 0, 0)), line((110, 50, 0), (-5, 50, 0))
    c, d = line((100, 0, 0), (100, 50, 0)), line((0, 70, 0), (0, -30, 0))
    way = fm.ring([a, b, c, d], 0.02)
    size = {i: abs(y - x) for i, x, y in way or ()}
    ok("four edges, three of them too long: the 100 x 50 mm between them", way and all(abs(size[i] - v) < 0.05 for i, v in enumerate((100, 50, 50, 50)) if i in (2, 3))
       and abs(size[0] - 100) < 0.05 and abs(size[1] - 100) < 0.05, size)
    ok("   one of them missing: no way round", fm.ring([a, b, d], 0.02) is None)
    short = line((100, 0, 0), (100, 6, 0))
    strip = [line((-20, 0, 0), (100, 0, 0)), line((100, 6, 0), (-20, 6, 0)), line((0, 0, 0), (0, 6, 0))]
    ok("a narrow strip with an open end: closed there", fm.ring(strip, 0.02) is None and len(fm.ring(strip, 0.02, 1) or ()) == 3 and len(fm.ring(strip + [short], 0.02) or ()) == 4)
    T = np.linspace(0, 2 * np.pi, 361)
    disc = np.stack([10 * np.cos(T), 10 * np.sin(T), 0 * T], 1)
    chord = line((0, 10, 0), (0, -10, 0))
    for sign in (1.0, -1.0):
        way = fm.ring([disc, chord], 0.02, 0, lambda i, s: None if i == 0 else np.array([sign, 0.0, 0.0]))
        mid = None
        for i, x, y in way or ():
            if i == 0:
                mid = 10 * np.cos(0.5 * (x + y) / 10)
        ok(f"half a circle: the half away from the surface beside the chord ({sign:+.0f})", mid is not None and abs(mid - 10 * sign) < 0.1, mid)


def t_give_way():
    """A quarter tube: along its two straight sides tangent, its ends on faces square to it in position only."""
    R = 10.0
    tube = lambda s, y: np.array([R * np.sin(s / R), y, R - R * np.cos(s / R)])
    L = R * np.pi / 2
    sides = [border(tube, p) for p in (lambda t: (L * t, 0.0), lambda t: (L, 60.0 * t), lambda t: (L - L * t, 60.0), lambda t: (0.0, 60.0 - 60.0 * t))]
    ok("sides that fit together: none gives way", fm.give_way(sides) == {}, fm.give_way(sides))
    for i in (0, 2):
        sides[i].N = np.tile((0.0, 1.0, 0.0), (len(sides[i].P), 1))
    got = fm.give_way(sides)
    ok("its ends on faces square to it: those two, by 90 degrees", sorted(got) == [0, 2] and all(abs(x - 90) < 1 for x in got.values()), got)
    ok("   one of them set by hand: it stays", sorted(fm.give_way(sides, (0,))) == [2], fm.give_way(sides, (0,)))


def t_bends():
    """A strip, straight for 140 mm, then round a 5 mm bend: the spans go into the bend, and the edges are met better with as many CVs."""
    def strip(s, w):
        r = 5.0
        if s <= 140:
            return np.array([s, w, 0.0])
        a = (s - 140) / r
        return np.array([140 + r * np.sin(a), w, r - r * np.cos(a)])
    L = 140 + 5 * np.pi / 2
    sides = [border(strip, p, 81, 1) for p in (lambda t: (L * t, 0.0), lambda t: (L, 4.0 * t), lambda t: (L - L * t, 4.0), lambda t: (0.0, 4.0 - 4.0 * t))]
    got = {}
    for uneven in (False, True):
        F = fm.Fill(sides, tol=(0.01, 0.1, 0.05), untrimmed=True, uneven=uneven)
        F.solve(5, 5, 8, 1)
        got[uneven] = F.measure()["G0"]
    ok("spans in the bend: at least five times nearer to the edges", got[True] < 0.2 * got[False], got)
    even = [border(lambda a, b: np.array([a, b, 0.0]), p) for p in (lambda t: (50 * t, 0), lambda t: (50, 50 * t), lambda t: (50 - 50 * t, 50), lambda t: (0, 50 - 50 * t))]
    ok("   a hole without bends: even spans", fm.bends(even, fm.Layout(even, True).uv) == [None, None])


if __name__ == "__main__":
    for t in [v for k, v in list(globals().items()) if k.startswith("t_")]:
        if len(sys.argv) < 2 or sys.argv[1] in t.__name__:
            t()
    print(f"{good} passed, {bad} failed")
    sys.exit(bad > 0)
