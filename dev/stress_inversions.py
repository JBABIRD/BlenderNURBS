# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Checker's Inversions on made-up bonnets: a crowned skin with a hollow cross transition near its rear end and a hollow feature line lengthwise; where
they cross stands a lake. Its depth and size are worked out a second way here (heights on a fine grid, flooded, over all attitudes), and skins without a lake.
python dev/run_checks.py --both --script dev/stress_inversions.py      ONLY=name,... ; TIMES=0: without the speed at 5000 surfaces; SAVE=file.blend"""
import heapq
import importlib
import json
import os
import time

import bpy
import numpy as np

SC = importlib.import_module(M + ".surfacecheck")
R = importlib.import_module(M + ".surfacerules")
TRIM = importlib.import_module(M + ".importing").TRIM_KEY
ctx = bpy.context
wm = ctx.window_manager
k = 1.0 / importlib.import_module(M + ".units").mm_per_unit(ctx.scene)
ONLY = [n for n in os.environ.get("ONLY", "").split(",") if n]
D = 7
T = 0.5 - 0.5 * np.cos(np.pi * (np.arange(D + 1) + 0.5) / (D + 1))
BERN = np.array([[np.prod([(D - j) / (j + 1) for j in range(i)]) * t ** i * (1 - t) ** (D - i) for i in range(D + 1)] for t in T])
INV = np.linalg.inv(BERN)
BAD = []


def surf(name, f, x, y, at=(0, 0, 0), loops=None, turn=False, noise=0.0, rnd=None):
    """z = f(x, y) over a rectangle as a Bezier surface of degree 7 x 7 through 8 x 8 places."""
    X, Y = np.meshgrid(x[0] + (x[1] - x[0]) * T, y[0] + (y[1] - y[0]) * T, indexing="ij")
    P = np.einsum("ia,jb,abc->ijc", INV, INV, np.stack([X, Y, f(X, Y)], axis=-1))
    if noise:
        P[:, :, 2] += rnd.uniform(-noise, noise, P.shape[:2])
    P = (P + np.array(at)) * k
    P = P[::-1] if turn else P
    line = [0.0] * (D + 1) + [1.0] * (D + 1)
    o = root.create_cage(name, (D, D, line, line, D + 1, D + 1, [tuple(map(float, p)) for p in P.reshape(-1, 3)], None), [ctx.scene.collection])
    if loops:
        o[TRIM] = json.dumps({"loops": loops})
    root.rebuild_display(o)
    return o


def grid(name, f, xs, ys, at, skip=(), **kw):
    return [surf(f"{name}_{i}{j}", f, (xs[i], xs[i + 1]), (ys[j], ys[j + 1]), at, **kw) for i in range(len(xs) - 1) for j in range(len(ys) - 1) if (i, j) not in skip]


def step(t):
    """0 up to 0, 1 from 1 on, G3."""
    t = np.clip(t, 0.0, 1.0)
    return t ** 4 * (35 - 84 * t + 70 * t * t - 20 * t ** 3)


def soft(t, w):
    """0 for t far below 0, t far above, a hyperbola between."""
    return 0.5 * (t + np.sqrt(t * t + w * w)) - 0.5 * w


def bonnet(line=3.0, rise=0.05, fade=None, wide=55.0):
    """x: from the front to the windscreen (0 to 1000), y: across. line: depth of the feature line at y = 250, rise: slope the transition adds from x = 860 on."""
    def f(x, y):
        z = -(x - 400.0) ** 2 / 7000.0 - y * y / 5000.0 + rise * soft(x - 860.0, 60.0)
        g = -line * np.exp(-((y - 250.0) / wide) ** 2)
        return z + (g if fade is None else g * (1.0 - step((x - fade[0]) / (fade[1] - fade[0]))))
    return f


def truth(f, x, y, h):
    """(depth, length x width of the part hollow in every direction, its area) of the lake in the window, by a flood on a grid `h` apart over all attitudes."""
    X, Y = np.meshgrid(np.arange(x[0], x[1] + 0.5 * h, h), np.arange(y[0], y[1] + 0.5 * h, h), indexing="ij")
    Z = f(X, Y)
    n, m = Z.shape
    e = 0.5
    fxx, fyy = (f(X + e, Y) - 2 * Z + f(X - e, Y)) / e / e, (f(X, Y + e) - 2 * Z + f(X, Y - e)) / e / e
    fxy = (f(X + e, Y + e) - f(X + e, Y - e) - f(X - e, Y + e) + f(X - e, Y - e)) / (4 * e * e)
    bowl = (fxx * fyy - fxy ** 2 > 1e-12) & (fxx + fyy > 0)
    if not bowl.any():
        return None

    def flood(a, b):
        H = Z - a * X - b * Y
        H = H / np.sqrt(1 + a * a + b * b)
        i, j = np.unravel_index(np.where(bowl, H, np.inf).argmin(), H.shape)
        low = level = H[i, j]
        seen, todo = np.zeros(H.shape, bool), [(low, i, j)]
        seen[i, j] = True
        while todo:
            z, i, j = heapq.heappop(todo)
            if z < low - 1e-9:
                break
            level = max(level, z)
            if i in (0, n - 1) or j in (0, m - 1):
                break
            for p, q in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1), (i - 1, j - 1), (i + 1, j + 1), (i - 1, j + 1), (i + 1, j - 1)):
                if not seen[p, q]:
                    seen[p, q] = True
                    heapq.heappush(todo, (H[p, q], p, q))
        return level - low
    # start: the slope in the middle of the hollow area
    gx, gy = np.gradient(Z, h)
    a, b = gx[bowl].mean(), gy[bowl].mean()
    best, s = flood(a, b), 0.01
    while s > 1e-6:
        got = max(((flood(a + s * np.cos(w), b + s * np.sin(w)), a + s * np.cos(w), b + s * np.sin(w)) for w in np.arange(8) * np.pi / 4 + s * 1e4), key=lambda g: g[0])
        if got[0] > best * (1 + 1e-6):
            best, a, b = got
        else:
            s *= 0.5
    size = (float(np.ptp(X[bowl])), float(np.ptp(Y[bowl])))
    return best, max(size), min(size), float(bowl.sum() * h * h)


def check(name, obs, want, true=None, notes=0, other=False, pick=None, scope="PICKED"):
    """want: number of inversions in every phase; true: (depth, length, width, area) of the first."""
    wm.surfcore_surface_outside = "OTHER" if other else "NORMALS"
    ctx.view_layer.update()
    t = time.perf_counter()
    say = SC.run(ctx, scope, pick or obs)
    t = time.perf_counter() - t
    seen = []
    for phase in R.NAMES:
        SC.load_phase(wm, phase, keep=False)
        SC.judge(ctx)
        F = SC.STATE["findings"]
        inv, rec = [f for f in F if f["check"] == "inv"], [f for f in F if f["check"] == "recess"]
        seen.append((len(inv), len(rec)))
        if len(inv) != want or len(rec) != notes or any(f["mode"] != "INFO" for f in inv):
            BAD.append((name, phase, len(inv), len(rec)))
        v = R.verdict(F, phase, 1)
        if (want > 0) != ("recommendation" in v):
            BAD.append((name, phase, v))
    line = f"{name:22s} inversions {seen[2][0]} (want {want}), designed {seen[2][1]}, {t:.2f} s"
    if inv:
        f, h = inv[0], next(h for h in SC.STATE["part"].lakes if h["depth"] == inv[0]["value"])
        line += f" | {f['text']} | {len(f['names'])} surfaces, area {h['area']:.0f}"
        if true:
            got = (h["depth"], h["length"], h["width"], h["area"])
            err = [g / w - 1 for g, w in zip(got, true)]
            line += f" | flood {true[0]:.4f} mm, {true[1]:.0f} x {true[2]:.0f}, area {true[3]:.0f}: " + ", ".join(f"{100 * e:+.1f} %" for e in err)
            if abs(err[0]) > 0.03 or abs(err[3]) > 0.1:
                BAD.append((name, err))
    print(line, flush=True)
    return say


XS, YS = [0, 170, 340, 510, 640, 770, 900, 1000], [-700, -500, -300, -100, 60, 180, 320, 440, 700]
WIN = ((700, 1000), (60, 440))
row = [0.0]


def place():
    row[0] += 2000.0
    return (row[0], 0.0, 0.0)


def on(name):
    return not ONLY or name in ONLY


f = bonnet()
if on("lake"):
    true = truth(f, *WIN, 1.5)
    check("lake", grid("lake", f, XS, YS, place()), 1, true)
if on("shallow"):
    g = bonnet(line=1.2, rise=0.04)
    check("shallow", grid("shallow", g, XS, YS, place()), 1, truth(g, *WIN, 1.5))
if on("faded"):
    check("faded out before", grid("faded", bonnet(fade=(100, 750)), XS, YS, place()), 0)
if on("runout"):                                                # faded out too fast: the end of the line itself is a lake
    g = bonnet(fade=(400, 650), rise=0.0)
    check("line ending too fast", grid("runout", g, [0, 130, 260, 390, 470, 550, 640, 750, 870, 1000], YS, place()), 1, truth(g, (350, 800), (60, 440), 1.5))
if on("valley"):
    check("valley alone", grid("valley", bonnet(rise=0.0), XS, YS, place()), 0)
if on("transition"):
    check("transition alone", grid("transition", bonnet(line=0.0), XS, YS, place()), 0)
if on("four"):
    check("over four surfaces", grid("four", f, [500, 640, 740, 855, 940, 1000], [-60, 60, 150, 243, 340, 440, 560], place()), 1, truth(f, *WIN, 1.5))
if on("trim"):
    o = place()
    t = np.linspace(0, 1, 140)
    s = np.linspace(0, 1, 83)
    way = lambda t: 0.55 + 0.05 * np.sin(8 * t)                # noqa: E731
    x, y = (770, 900), (180, 320)
    a = surf("trim_a", f, x, y, o, [[[0, 1], [0, 0]] + [[float(way(v)), float(v)] for v in t]])
    b = surf("trim_b", f, x, y, o, [[[1, 0], [1, 1]] + [[float(way(v)), float(v)] for v in s[::-1]]])
    check("over a trimmed border", [a, b] + grid("trim", f, XS, YS, o, skip={(5, 5)}), 1, truth(f, *WIN, 1.5))
if on("none"):
    for n, g in (("bulged", lambda x, y: -x * x / 6000 - y * y / 4000), ("saddle", lambda x, y: x * x / 6000 - y * y / 4000), ("flat", lambda x, y: 0 * x)):
        check(n, grid(n, g, [0, 150, 300], [0, 150, 300], place()), 0)
if on("recess"):
    def deep(x, y):
        return -x * x / 6000 - y * y / 4000 - 20.0 * (step((x - 100) / 60) - step((x - 440) / 60)) * (step((y - 100) / 60) - step((y - 240) / 60))
    check("recess of 20 mm", grid("recess", deep, [0, 100, 160, 440, 500, 600], [0, 100, 160, 240, 300, 400], place()), 0, notes=1)
rnd = np.random.default_rng(5)
if on("noise"):
    for a in (0.0005, 0.001, 0.002):
        check(f"bulged, noise {a}", grid(f"noise{a}", lambda x, y: -x * x / 6000 - y * y / 4000, [0, 150, 300, 450], [0, 150, 300, 450], place(), noise=a, rnd=rnd), 0)
    check("lake, noise 0.001", grid("lakenoise", f, XS, YS, place(), noise=0.001, rnd=rnd), 1, truth(f, *WIN, 1.5))
if on("sheet"):
    # a skin 1 mm thick with its rim, a lake and a dome on the outside: on the B side the dome is a hollow, on neither anything else
    def both(x, y):
        return f(x, y) + 6.0 * np.exp(-((x - 350) / 70) ** 2 - ((y + 300) / 70) ** 2)
    o = place()
    top = grid("sheetA", both, XS, YS, o)
    low = grid("sheetB", lambda x, y: both(x, y) - 1.0, XS, YS, o, turn=True)
    rim = []
    for e, (A, B) in enumerate((((0, -700), (1000, -700)), ((1000, -700), (1000, 700)), ((1000, 700), (0, 700)), ((0, 700), (0, -700)))):
        cuts = XS if e % 2 == 0 else YS
        for i in range(len(cuts) - 1):
            q = [cuts[i] + (cuts[i + 1] - cuts[i]) * j / 12 for j in range(13)]
            P = [[(v if e % 2 == 0 else A[0], A[1] if e % 2 == 0 else v, float(both(np.float64(v if e % 2 == 0 else A[0]), np.float64(A[1] if e % 2 == 0 else v))) - d)
                  for d in (0.0, 1.0)] for v in q]
            nodes = np.array(P) + np.array(o)
            if e in (0, 1):
                nodes = nodes[:, ::-1]
            ku = [0.0, 0.0] + [j / 12 for j in range(1, 12)] + [1.0, 1.0]
            c = root.create_cage(f"rim{e}{i}", (1, 1, ku, [0.0, 0.0, 1.0, 1.0], 13, 2, [tuple(float(x) * k for x in p) for p in nodes.reshape(-1, 3)], None), [ctx.scene.collection])
            root.rebuild_display(c)
            rim.append(c)
    check("sheet, A side picked", top + low + rim, 1, pick=[top[0]], scope="OBJECT")
    print("   on the B side left out:", SC.STATE["part"].behind)
    check("sheet, nothing picked", top + low + rim, 1, scope="PICKED", pick=low + top + rim)
    print("   on the B side left out:", SC.STATE["part"].behind)
if on("normals"):
    o = place()
    some = [surf(f"mixed_{i}{j}", f, (XS[i], XS[i + 1]), (YS[j], YS[j + 1]), o, turn=(i * 7 + j) % 4 == 0) for i in range(7) for j in range(8)]
    check("every 4th turned over", some, 1, truth(f, *WIN, 1.5))
    print("   against the others:", len(SC.STATE["part"].shown))
    o = place()
    every = [surf(f"inside_{i}{j}", f, (XS[i], XS[i + 1]), (YS[j], YS[j + 1]), o, turn=True) for i in range(7) for j in range(8)]
    SC.run(ctx, "PICKED", every)
    print(f"all normals inside: hollow {100 * SC.STATE['part'].hollow:.0f} %, {R.counts(SC.STATE['findings'])}")
    check("... Outside: Other Side", every, 1, truth(f, *WIN, 1.5), other=True)
if on("modes"):
    obs = grid("modes", f, XS, YS, place())
    check("modes", obs, 1)
    r = wm.surfcore_surface_rules
    got = []
    for mode in ("ON", "OFF", "INFO"):
        r.inv_mode = mode
        F = SC.STATE["findings"]
        got.append((len(R.faults(F)), R.verdict(F, "x", 1).endswith(", 1 recommendation")))
    n = got[1][0]
    if got != [(n + 1, False), (n, False), (n, True)]:
        BAD.append(("modes", got))
if os.environ.get("TIMES", "1") != "0":
    n = 20
    big = [o for i in range(n) for o in grid(f"many{i}", f, np.linspace(0, 1000, 15), np.linspace(-700, 700, 19), place())]
    ck = SC._sc().SurfaceChecker
    spent = [0.0]

    class Timed:
        def __init__(self, *a):
            self._c = ck(*a)

        def __getattr__(self, name):
            return getattr(self._c, name)

        def hollows(self, *a):
            t = time.perf_counter()
            got = self._c.hollows(*a)
            spent[0] += time.perf_counter() - t
            return got
    keep, SC._sc = SC._sc, lambda: type("X", (), {"SurfaceChecker": Timed})
    t = time.perf_counter()
    SC.run(ctx, "PICKED", big)
    t = time.perf_counter() - t
    SC._sc = keep
    print(f"{len(big)} surfaces: {t:.1f} s, of it inversions {spent[0]:.2f} s, found {R.counts(SC.STATE['findings']).get('inv')}")
if os.environ.get("SAVE"):
    bpy.ops.wm.save_as_mainfile(filepath=os.environ["SAVE"])
print("INVERSIONS:", "all as expected" if not BAD else f"{len(BAD)} WRONG")
for b in BAD:
    print("  ", b)
