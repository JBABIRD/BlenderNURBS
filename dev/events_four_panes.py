# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools with handles, picks and buttons in the view, in a perspective view, in an orthographic view and in each of the Four Panes (Blender's
Quad View): every pane has its own view, so what is drawn under the mouse there must be what the mouse takes. Simulated input:

    python dev/run_checks.py --events dev/events_four_panes.py      (PANES_ONLY=draft,tube: these tools; SHOT=folder keeps pictures)"""
import importlib
import json
import math
import os

import bpy
import numpy as np

ONLY = [x for x in os.environ.get("PANES_ONLY", "").split(",") if x]
mod = lambda n: importlib.import_module(M + "." + n)
CUB = [0.0] * 4 + [1.0] * 4


class View:
    """One view: its window region, with Blender's own data for it."""

    def __init__(self, win, area, region, name):
        self.win, self.area, self.r, self.name = win, area, region, name

    @property
    def rv(self):
        return self.r.data

    def px(self, p):
        q = mod("viewmath").location_3d_to_region_2d(self.r, self.rv, tuple(map(float, p)))
        return np.array((q.x, q.y))

    def pixel(self, p):
        """mm on a sheet z = 0.3 x + 0.25 y (or any other one through p) that one pixel covers there at most: clicks are whole pixels."""
        p = np.asarray(p, float)
        J = np.array([self.px(p + (0.001, 0, 0.0003)) - self.px(p), self.px(p + (0, 0.001, 0.00025)) - self.px(p)])
        return 1.0 / max(np.linalg.svd(J)[1][-1], 1e-9)

    def send(self, kind, value, m, **kw):
        self.win.event_simulate(type=kind, value=value, x=self.r.x + int(round(m[0])), y=self.r.y + int(round(m[1])), **kw)

    def click(self, m, button='LEFTMOUSE', **kw):
        self.send('MOUSEMOVE', 'NOTHING', m, **kw)
        yield 0.06
        self.send(button, 'PRESS', m, **kw)
        yield 0.06
        self.send(button, 'RELEASE', m, **kw)
        yield 0.2

    def drag(self, a, b, button='LEFTMOUSE', **kw):
        a, b = np.asarray(a, float), np.asarray(b, float)
        self.send('MOUSEMOVE', 'NOTHING', a)
        yield 0.06
        self.send(button, 'PRESS', a, **kw)
        yield 0.06
        for f in (0.25, 0.5, 0.75, 1.0):
            self.send('MOUSEMOVE', 'NOTHING', a + f * (b - a), **kw)
            yield 0.06
        self.send(button, 'RELEASE', b, **kw)
        yield 0.25

    def key(self, kind, text=None, **kw):
        m = (self.r.width * 0.5, self.r.height * 0.9)
        self.send(kind, 'PRESS', m, **kw, **({"unicode": text} if text else {}))
        yield 0.05
        self.send(kind, 'RELEASE', m, **kw)
        yield 0.12


def cage(name, S):
    o = root.create_cage(name, S, [bpy.context.scene.collection])
    root.rebuild_display(o)
    return o


def plane(name, a, b, c, n=4):
    """A bicubic flat patch: corner a, the ends b (along u) and c (along v)."""
    a, b, c = (np.array(x, float) / 1000 for x in (a, b, c))
    return cage(name, (3, 3, CUB, CUB, 4, 4, [tuple(a + i / 3 * (b - a) + j / 3 * (c - a)) for i in range(4) for j in range(4)], None))


def line(name, a, b):
    a, b = np.array(a, float) / 1000, np.array(b, float) / 1000
    return mod("curveedit").new_curve(bpy.context, name, (3, CUB, [tuple(a + i / 3 * (b - a)) for i in range(4)], None))


def pick(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(o in obs)
    bpy.context.view_layer.objects.active = obs[-1] if obs else None
    root.remember_selection(bpy.context.view_layer)


def run(V, tool, *obs, wait=None, sidebar=False, **kw):
    """A tool started as from its palette entry on these picks."""
    yield 0.3
    pick(*obs)
    yield 0.15
    region = next(r for r in V.area.regions if r.type == 'UI') if sidebar else V.r
    with bpy.context.temp_override(window=V.win, area=V.area, region=region):
        bpy.ops.ed.undo_push(message="test")
        r = getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT', True, **kw)
    for _ in range(60):
        if wait is None or wait():
            break
        yield 0.05
    else:
        print("   the handles did not start:", tool, r, [o.name for o in bpy.context.selected_objects], [o.name for o in obs])
    yield 0.15


# every case: a generator (V) that ends with (good, what was measured)

def draft(V):
    dm = mod("draftman")
    c = line("edge", (0, 0, 0), (80, 30, 25))
    yield from run(V, "draft", c, wait=lambda: dm._state["running"], pull="Z", angle=0.0, length=0.02)
    B, _m, E = dm._parts(0)
    B, E = np.array(B), np.array(E)
    if np.linalg.norm(V.px(E) - V.px(B)) < 10:                      # (seen end-on in the top view: its base dot is slid instead)
        yield from V.click(V.px(dm.at(dm._state["rail"], 0.8, "p")), shift=True)
        P = dm._state["points"]
        return len(P) == 2 and abs(P[-1][0] - 0.8) < 0.02, P
    yield from V.drag(V.px(E), V.px(B + (E - B) * 1.5))
    P = dm._state["points"]
    return abs(P[0][2] - 0.03) < 0.0015, P


def tube(V):
    tm = mod("tubeman")
    S = plane("plate", (0, 0, 0), (100, 0, 30), (0, 80, 20))
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]
    c = mod("surfedit")._make_cos(bpy.context, "line", sc.surface_eval(root.surface_tuple(S, world=True), uv)[0], uv, S)
    yield from run(V, "tube", c, wait=lambda: tm._state["running"])
    rail = tm._state["rail"]
    yield from V.click(V.px(tm.at(rail, 0.75, "p")), shift=True)
    P = tm._state["points"]
    if len(P) != 2:
        return False, P
    yield from V.drag(V.px(tm.at(rail, P[1][0], "p")), V.px(tm.at(rail, 0.9, "p")))
    P = tm._state["points"]
    return any(abs(p[0] - 0.9) < 0.02 for p in P), P


def twist(V):
    tm = mod("twistman")
    S = plane("strip", (0, 0, 0), (100, 40, 30), (-10, 20, 10))
    ax = line("axis", (0, 0, 0), (100, 40, 30))
    yield from run(V, "twist_rig", S, ax, wait=lambda: tm._state["running"])
    n = len(tm._state["handles"])
    yield from V.click(V.px(tm.frame_at(0.35)[0]), shift=True)
    H = tm._state["handles"]
    if len(H) != n + 1:
        return False, H
    i = min(range(len(H)), key=lambda j: abs(H[j][0] - 0.35))
    yield from V.drag(V.px(tm.frame_at(H[i][0])[0]), V.px(tm.frame_at(0.6)[0]), 'MIDDLEMOUSE')
    H = tm._state["handles"]
    # (a ring near the axis is taken where the axis runs through it: its place follows)
    return min(abs(t - 0.35) for t, _a in H) < 0.03 or min(abs(t - 0.6) for t, _a in H) < 0.03, H


def bend(V):
    bm = mod("bendman")
    S = plane("strip", (0, 0, 0), (100, 0, 0), (0, 20, 0))
    ax = mod("curveedit").new_curve(bpy.context, "axis", sc.curve_from_cvs([(0, 0, 0), (0.04, 0.01, 0.01), (0.08, 0.03, 0.02), (0.1, 0.06, 0.04)], 3, "uniform"))
    yield from run(V, "bend_rig", S, ax, wait=lambda: bm._state["running"])
    d, per = bm.px_direction(V.r, V.rv)
    a = np.array((V.r.width * 0.2, V.r.height * 0.7))
    yield from V.drag(a, a + (60, 20))
    got, want = bm._state["values"]["slide"], (60 * d[0] + 20 * d[1]) / per
    _n, x, y, w, h = next(b for b in bm.buttons(V.r, V.rv) if b[0] == "ROTATE")
    yield from V.click((x + w / 2, y + h / 2))
    return abs(got - want) < 1e-5 and bm._state["mode"] == "ROTATE", (got, want, bm._state["mode"])


def conform(V):
    cm = mod("conformman")
    dest = cage("dome", (3, 3, CUB, CUB, 4, 4, [((40 * i) / 1000, (30 * j) / 1000, (10 * i + 8 * j + (12 if i in (1, 2) and j in (1, 2) else 0)) / 1000)
                                                for i in range(4) for j in range(4)], None))
    flat = plane("plate", (45, 35, 70), (65, 35, 70), (45, 55, 70))
    yield from run(V, "conform_rig", flat, dest, wait=lambda: cm._state["running"])
    if not cm._state["running"]:
        return False, "not running"
    T = root.surface_tuple(dest, world=True)
    u, v = cm._state["values"]["contact_u"], cm._state["values"]["contact_v"]
    at = lambda a, b: np.array(sc.surface_eval(T, [(a, b)])[0][0])
    to = (0.7, 0.65)
    yield from V.drag(V.px(at(u, v)), V.px(at(*to)))
    g = cm._state["values"]["contact_u"], cm._state["values"]["contact_v"]
    e = float(np.linalg.norm(V.px(at(*g)) - V.px(at(*to))))
    return e < 2.0 and cm._state["running"], (e, g)


def fillet(V):
    fr = mod("filletradius")
    floor, wall = plane("floor", (0, 0, 0), (0, 90, 20), (80, 0, 10)), plane("wall", (50, 0, 60), (50, 90, 80), (60, 0, -30))
    yield from run(V, "surface_fillet", floor, wall, wait=lambda: fr._state["running"], variable=True, radius=0.012, end_radius=0.02,
                   radius_points="0.5 15")
    if not fr._state["running"] or len(fr._state["points"]) != 3:
        return False, fr._state["points"]
    st = fr._state["stations"]
    _arc, c, a, b = fr.manipulator(st, *fr._state["points"][1])
    m = max((0.5 * (V.px(c) + V.px(a)), 0.5 * (V.px(c) + V.px(b))), key=lambda q: abs(fr.hit(V.r, V.rv, q) == ("P", 1)))
    if fr.hit(V.r, V.rv, m) != ("P", 1):
        return False, "its lines are covered"
    yield from V.drag(m, V.px(fr._at(st, 0.3, "guide")), 'MIDDLEMOUSE')
    P = fr._state["points"]
    return abs(P[1][0] - 0.3) < 0.02, P


def varoffset(V):
    vo = mod("varoffman")
    S = plane("sheet", (0, 0, 0), (80, 0, 30), (0, 70, 40))
    yield from run(V, "variable_offset", S, wait=lambda: vo._state["running"], d00=0.02, d10=0.02, d01=0.02, d11=0.02)
    a, b = vo._arrows()[2]
    yield from V.drag(V.px(b), V.px(a + 1.8 * (b - a)))
    c = vo._state["corners"]
    return abs(c[2] - 0.036) < 0.0012 and all(abs(x - 0.02) < 1e-9 for i, x in enumerate(c) if i != 2), c


def profile(V):
    pm = mod("profileman")
    p, r = line("prof", (0, 0, 0), (-12, 18, 14)), line("path", (0, 0, 0), (90, 40, 30))
    yield from run(V, "profile", p, r, wait=lambda: pm._state["running"])
    if not pm._state["running"]:
        return False, "not running"
    x = pm._state["rail"].line
    n = len(pm._state["manips"])
    yield from V.click(V.px(x[int(0.7 * (len(x) - 1))]))
    ms = pm._state["manips"]
    return len(ms) == n + 1 and any(abs(m[0] - 0.7) < 0.02 for m in ms), ms


def feature(V):
    fv = mod("featman")
    plane("ref", (0, 0, 0), (100, 0, 20), (0, 60, 20))
    cage("target", (3, 3, CUB, CUB, 4, 4, [((100 / 3 * i) / 1000, (120 + 20 * j) / 1000, (10 * j + (15 if i in (1, 2) else 0)) / 1000)
                                               for i in range(4) for j in range(4)], None))
    F = plane("feat", (30, 15, 30), (60, 15, 34), (30, 45, 40))
    yield from run(V, "feature_modifier", F, wait=lambda: fv._state["running"], feature=json.dumps([F.name]), source_reference="ref",
                   targets=json.dumps(["target"]), vector="MANIP")
    if not fv._state["running"]:
        return False, ("not running", [o.name for o in bpy.data.objects], fv._state)
    L = fv.layout(V.r, V.rv)
    # the axis with the longest picture, taken near its end
    i = max(range(3), key=lambda k: np.linalg.norm(V.px(L["axis"][k][1]) - V.px(L["axis"][k][0])))
    m = V.px(L["axis"][i][1])
    if fv.hit(V.r, V.rv, m) != ("AXIS", i):
        return False, "the axis is covered"
    yield from V.click(m)
    return fv._state["vector"] == "XYZ"[i], (fv._state["vector"], "XYZ"[i])


def objeditor(V):
    om, se = mod("objeditman"), mod("surfedit")
    kn = [0, 0, 0, 0, 1 / 3, 2 / 3, 1, 1, 1, 1]
    S = cage("oe", (3, 3, kn, kn, 6, 6, [(0.018 * i, 0.016 * j, 0.006 * i + 0.005 * j + 0.008 * math.sin(i + 0.7 * j)) for i in range(6) for j in range(6)], None))
    yield from run(V, "object_editor", S, wait=lambda: om._state["running"], point=1, u=0.4, v=0.4)
    at = lambda: np.array(sc.surface_eval(se.sworld(bpy.data.objects["oe"]), [(0.4, 0.4)])[0][0])
    a = V.px(at())
    way = np.array((24.0, 18.0))
    if V.rv.is_perspective:                          # (the left button: along X there)
        way = V.px(at() + (0.012, 0, 0)) - a
    yield from V.drag(a, a + way)
    b = V.px(at())
    return float(np.linalg.norm(b - a - way)) < 2.5, ((b - a).tolist(), way.tolist(), om._state["note"])


def softmod(V):
    sm = mod("softmod")
    kn = [0, 0, 0, 0, 1, 2, 3, 4, 4, 4, 4]
    S = cage("soft", (3, 3, kn, kn, 7, 7, [(0.014 * i, 0.012 * j, 0.004 * i + 0.006 * j) for i in range(7) for j in range(7)], None))
    yield from run(V, "soft_mod", S, wait=lambda: sm.ACTIVE["session"] is not None)
    s = sm.ACTIVE["session"]
    yield from V.click(np.array(s.pixels(V.r, V.rv)["soft"][31]))
    good, got = s.sets["a"] == {"soft": {31}}, dict(s.sets["a"])
    yield from V.key('ESC')
    return good, got


def combine(V):
    mm = mod("meshman")
    A, B = plane("a", (0, 0, 0), (40, 10, 8), (0, 60, 20)), plane("b", (40, 10, 8), (80, 20, 16), (40, 70, 28))
    yield from run(V, "combine_surfaces", A, B, wait=lambda: mm._state["running"], show_deviation=False)
    if not mm._state["running"]:
        return False, "not running"
    model, s = mm._state["model"], bpy.data.objects[mm._state["name"]]
    best = None
    for i, (a, b) in enumerate(model.handles(V.r, V.rv)["EXT"]):
        d = np.linalg.norm(V.px(b) - V.px(a))
        if best is None or d > best[0]:
            best = d, i
    i = best[1]
    c, out = model.edge_frame(i)
    tip = model.handles(V.r, V.rv)["EXT"][i][1]
    yield from V.drag(V.px(tip), V.px(tip + 0.010 * out))
    c2, _o = model.edge_frame(i)
    e = float(np.dot(np.array(c2) - c, out)) * 1000
    return abs(e - 10) < 0.3 + 1.1 * 10 / np.linalg.norm(V.px(tip + 0.010 * out) - V.px(tip)), (i, e, s.name)


def section(V):
    D = mod("dynsection")
    A, _B = plane("a", (0, 0, 0), (40, 0, 8), (0, 60, 20)), plane("b", (50, 0, 8), (90, 0, 16), (50, 60, 28))
    yield from run(V, "dynamic_section", A)
    ds = D.settings()
    yield from V.click(V.px((0.08, 0.05, (8 + 6 + 16.7) / 1000)))
    names = [o.name for o in D.surfaces(ds)]
    c = np.array((ds.tx, ds.ty, ds.tz))
    L = D.layout(ds, V.r, V.rv)
    free = lambda q: all(20 < x < n - 20 for x, n in zip(L[q], (V.r.width, V.r.height - 60)))       # (not beyond the pane)
    key = max((q for q in L if q[0] == "arrow" and free(q)), key=lambda q: np.linalg.norm(np.array(L[q]) - np.array(L[("center", None)])))
    m = np.array(L[key])
    yield from shot(V, "section")
    yield from V.drag(m, m + (m - np.array(L[("center", None)])) * 0.5)
    ds = D.settings()
    c2 = np.array((ds.tx, ds.ty, ds.tz))
    want, got = 0.5 * (m - np.array(L[("center", None)])), V.px(c2) - V.px(c)
    e = np.linalg.norm(got - want)
    if V.rv.is_perspective:                                              # (its drag is measured at the start: along the arrow it may lag)
        t = got @ want / (want @ want)
        e = np.linalg.norm(got - t * want) + (0 if 0.6 < t < 1.6 else 1000)
    yield from V.key('ESC')
    return names == ["a", "b"] and e < 2.0, (names, key, float(e))


def fourpoint(V):
    S = plane("base", (0, 0, 0), (90, 10, 30), (-10, 70, 20))
    P = np.array(root.surface_tuple(S, world=True)[6])[[0, 12, 15, 3]]
    root.set_controls(S, True)                                           # (Ctrl snaps to CVs that are shown)
    before = set(bpy.data.objects.keys())
    yield from run(V, "four_point_surface")
    for p in P:
        yield from V.click(V.px(p) + (2, 1), ctrl=True)
    new = [o for o in bpy.data.objects if o.name not in before and root.is_surface(o)]
    if len(new) != 1:
        yield from V.key('ESC')
        return False, len(new)
    Q = np.array(root.surface_tuple(new[0], world=True)[6])[[0, 12, 15, 3]]
    e = max(float(np.linalg.norm(Q - p, axis=1).min()) for p in P) * 1000
    return e < 1e-3, e


def sheetmesh(name, hole=(), f=lambda x, y: 0.3 * x + 0.25 * y):
    n, m = 12, 9
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x * 0.008, y * 0.008, f(x * 0.008, y * 0.008)) for y in range(m + 1) for x in range(n + 1)], [],
                   [(q, q + 1, q + n + 2, q + n + 1) for y in range(m) for x in range(n) for q in [y * (n + 1) + x] if (x, y) not in hole])
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.update()
    return o


def subset(V):
    ms = mod("meshselect")
    # two planes meeting at a ridge: Normal Angle takes one of them
    o = sheetmesh("roof", f=lambda x, y: 0.5 * min(x, 0.096 - x) + 0.3 * y)
    bpy.context.scene.surfcore_meshpick_mode = "ANGLE"
    yield from run(V, "mesh_subset", o, wait=lambda: ms.STEP["op"] is not None)
    op = ms.STEP["op"]
    if op is None:
        return False, "not running"
    yield from V.click(V.px((0.012, 0.028, 0.5 * 0.012 + 0.3 * 0.028)))
    x = op.r.V[op.r.T[op.r.mask]][:, :, 0]
    good, got = int(op.r.mask.sum()) == 108 and (x.max() < 0.0481 or x.min() > 0.0479), int(op.r.mask.sum())      # (from the side the other one is in front)
    # the lasso round the middle of the other plane, then its button
    bpy.context.scene.surfcore_meshpick_mode = "LASSO"
    op.r.mask[:] = False
    q = V.px((0.068, 0.036, 0.5 * 0.028 + 0.3 * 0.036))
    for d in ((-26, -26), (26, -26), (26, 26), (-26, 26)):
        yield from V.click(q + d)
    n, bx, by, w, h = next(b for b in ms._layout_buttons(bpy.context, V.r, V.area, op.buttons()[0]) if b[0] == "Select")
    yield from V.click((bx + w / 2, by + h / 2))
    C = op.r.V[op.r.T[op.r.mask]].mean(axis=1)
    e = max((float(np.linalg.norm(V.px(p) - q)) for p in C), default=1e9)
    if os.environ.get("SHOT"):
        yield from shot(V, "subset")
    yield from V.key('ESC')
    return good and 0 < len(C) and e < 60, (got, len(C), e)


def hole(V):
    ms = mod("meshselect")
    o = sheetmesh("holes", hole={(2, 2), (9, 6)})
    yield from run(V, "mesh_hole_fill", o, wait=lambda: ms.STEP["op"] is not None, which="CLICK")
    op = ms.STEP["op"]
    if op is None:
        return False, "not running"
    yield from V.click(V.px((0.076, 0.052, 0.3 * 0.076 + 0.25 * 0.052)))
    left = [op.V[b.verts].mean(axis=0) for b in op.borders]
    yield from V.key('ESC')
    return len(left) == 1 and abs(left[0][0] - 0.020) < 0.002, [x.tolist() for x in left]


def patch(V):
    ms = mod("meshselect")
    o = sheetmesh("patched", hole={(5, 4)})
    yield from run(V, "mesh_patch", o, wait=lambda: ms.STEP["op"] is not None)
    op = ms.STEP["op"]
    if op is None:
        return False, "not running"
    f = lambda x, y: (x, y, 0.3 * x + 0.25 * y)
    want = [f(0.02, 0.02), f(0.02, 0.06)]
    for p in want:
        yield from V.click(V.px(p))
    e = max((float(np.linalg.norm(np.array(a) - b)) for a, b in zip(op.ends, want)), default=1) * 1000
    n = len(op.ends)
    # the first one again, moved
    if n == 2:
        yield from V.drag(V.px(want[0]), V.px(f(0.03, 0.03)))
        e = max(e, float(np.linalg.norm(np.array(op.ends[0]) - f(0.03, 0.03))) * 1000)
    yield from V.key('ESC')
    return n == 2 and e < 0.3 + V.pixel(want[0]), (n, e, V.pixel(want[0]))


def position(V):
    ms = mod("meshselect")
    o, d = sheetmesh("scan"), plane("dest", (0, 110, 0), (90, 110, 20), (0, 170, 25))
    yield from run(V, "mesh_positioning", o, d, wait=lambda: ms.STEP["op"] is not None, method='POINTS')
    op = ms.STEP["op"]
    if op is None:
        return False, "not running"
    p, q = np.array((0.052, 0.036, 0.3 * 0.052 + 0.25 * 0.036)), np.array(sc.surface_eval(root.surface_tuple(d, world=True), [(0.4, 0.6)])[0][0])
    yield from V.click(V.px(p))
    op.press(bpy.context, "Points On Destination")
    yield from V.click(V.px(q))
    a, b = op.pts["mesh"], op.pts["dest"]
    yield from shot(V, "position")
    yield from V.key('ESC')
    return len(a) == len(b) == 1 and np.linalg.norm(a[0] - p) * 1000 < 0.3 + V.pixel(p) and np.linalg.norm(b[0] - q) * 1000 < 0.3 + V.pixel(q), \
        (a, b, p.tolist(), q.tolist(), V.pixel(p), V.pixel(q))


def cutparts(V):
    mt = mod("meshtools")
    o = sheetmesh("parts", hole={(6, y) for y in range(9)})
    with bpy.context.temp_override(window=V.win, area=V.area, region=V.r):
        bpy.ops.surfcore.mesh_cut_components('INVOKE_DEFAULT', mesh=o.name)
    yield 0.2
    op = mt.CUTSTEP["op"]
    if op is None:
        return False, "not running"
    p = np.array((0.076, 0.052, 0.3 * 0.076 + 0.25 * 0.052))
    yield from V.click(V.px(p))
    got = [list(x) for x in op.picks.values()]
    yield from V.key('ESC')
    return len(got) == 1 and np.linalg.norm(got[0] - p) * 1000 < 0.3 + V.pixel(p), (got, p.tolist(), V.pixel(p))


def trim(V):
    tt = mod("trimtool")
    S = plane("sheet", (0, 0, 0), (90, 10, 30), (-10, 70, 20))
    T = root.surface_tuple(S, world=True)
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]
    c = mod("surfedit")._make_cos(bpy.context, "cut", sc.surface_eval(T, uv)[0], uv, S)
    yield from run(V, "trim")
    op = tt.ACTIVE["op"]
    if op is None:
        return False, "not running"
    V.area.spaces.active.show_region_ui = False                          # (the tool opens it; it lies over the right-hand panes)
    yield 1.0
    at = lambda u, v: V.px(sc.surface_eval(T, [(u, v)])[0][0])
    yield from V.click(at(0.3, 0.35))
    s = op.session
    one = list(s.surfs)
    yield from V.click(at(0.2, 0.55))
    sel = [list(x[1]) for x in s.selectors]
    yield from shot(V, "trim")
    yield from V.key('ESC')
    return one == ["sheet"] and len(sel) == 1 and math.dist(sel[0], (0.2, 0.55)) < 0.03, (one, sel, c.name)


def rotscale(V):
    if V.rv.is_perspective:
        return True, "(Alias: only in an orthographic view)"
    S = plane("sheet", (10, 10, 5), (50, 14, 25), (6, 50, 20))
    P = np.array(root.surface_tuple(S, world=True)[6])
    root.set_controls(S, True)
    V.area.spaces.active.show_region_ui = True
    yield 0.3
    yield from run(V, "rotational_scale", S, sidebar=True)
    V.area.spaces.active.show_region_ui = False
    yield 0.3
    yield from V.click(V.px(P[0]) + (1, 1), ctrl=True)                   # the pivot, the second point: corners of it
    yield from V.click(V.px(P[12]) + (1, 1), ctrl=True)
    for k_, t in (('TWO', "2"), ('RET', None)):
        yield from V.key(k_, t)
    yield from V.key('RET')
    Q = np.array(root.surface_tuple(bpy.data.objects["sheet"], world=True)[6])
    n = np.array(V.rv.view_rotation.to_matrix().col[2])
    Q, P = Q - P[0], P - P[0]
    turn = lambda X: math.degrees(math.atan2(n @ np.cross(P[12], X[15]), P[12] @ X[15] - (P[12] @ n) * (X[15] @ n)))
    a, b = turn(P), turn(Q)
    # the far corner's angle to the second point, seen in the view: twice as much
    e = (b - 2 * a + 180) % 360 - 180
    return abs(e) < 0.01 and np.linalg.norm(Q[0]) < 1e-5, (a, b)


def edgedrag(V, tool):
    """The middle of an edge dragged 30 mm out: it lies under the mouse then, and the surface is 30 mm longer."""
    S = plane("sheet", (0, 0, 0), (60, 5, 20), (-8, 60, 25))
    P = np.array(root.surface_tuple(S, world=True)[6]).reshape(4, 4, 3)
    ways = [(0.5 * (P[3, 0] + P[3, 3]), P[3, 0] - P[0, 0]), (0.5 * (P[0, 3] + P[3, 3]), P[0, 3] - P[0, 0])]
    p, d = max(ways, key=lambda x: np.linalg.norm(V.px(x[0] + 0.03 * x[1] / np.linalg.norm(x[1])) - V.px(x[0])))
    e = 0 if p is ways[0][0] else 1
    q = p + 0.03 * d / np.linalg.norm(d)
    yield from run(V, tool)
    yield from V.drag(V.px(p), V.px(q))
    Q = np.array(root.surface_tuple(bpy.data.objects["sheet"], world=True)[6]).reshape(4, 4, 3)
    now = 0.5 * (Q[3, 0] + Q[3, 3]) if e == 0 else 0.5 * (Q[0, 3] + Q[3, 3])
    long = float(np.dot(now - p, d) / np.linalg.norm(d)) * 1000
    off = float(np.linalg.norm(V.px(now) - V.px(q)))
    # (a pixel is up to 1 mm here)
    return off < 1.5 and abs(long - 30) < 1.5, (long, off)


def gextrap(V):
    return (yield from edgedrag(V, "gextrap"))


def extendfree(V):
    return (yield from edgedrag(V, "extend_free"))


def fitcurve(V):
    mm = mod("meshman")
    ce = mod("curveedit")
    P = [(0.0, 0.0, 0.0), (0.02, 0.05, 0.01), (0.045, 0.02, 0.05), (0.065, 0.09, 0.03), (0.09, 0.07, 0.055)]
    c = ce.new_curve(bpy.context, "target", (3, [0.0] * 4 + [1.0] + [2.0] * 4, P, None))
    yield from run(V, "curve_fit", c, wait=lambda: mm._state["running"])
    if not mm._state["running"]:
        return False, "not running"
    w, fit = ce.world(c), mm._state["name"]
    at = lambda f: np.array(sc.curve_eval(w, 2.0 * f, 0)[0])
    tail, tip = mm._state["model"].arrows(V.r, V.rv)[1]
    yield from V.drag(V.px(0.5 * (tail + tip)), V.px(at(0.6)))
    r = json.loads(bpy.data.objects[fit]["sc_build"])["range"]
    e = np.linalg.norm(V.px(at(r[1])) - V.px(at(0.6)))
    end = np.linalg.norm(np.array(ce.world(bpy.data.objects[fit])[2][-1]) - at(r[1])) * 1000
    return r[0] == 0.0 and e < 1.5 and end < 1e-5, (r, float(e), float(end))


CASES = (fitcurve, draft, tube, twist, bend, conform, fillet, varoffset, profile, feature, objeditor, softmod, combine, section, fourpoint, subset, hole, patch,
         position, cutparts, trim, rotscale, gextrap, extendfree)


def shot(V, name):
    if os.environ.get("SHOT"):
        yield 0.3
        with bpy.context.temp_override(window=V.win, area=V.area, region=V.r):
            bpy.ops.screen.screenshot_area(filepath=os.path.join(os.environ["SHOT"], f"{name}_{V.name.replace(' ', '_')}.png"))
        yield 0.1


def clear():
    pr = mod("prompts")
    pr.new_tool(bpy.context)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bpy.data.orphans_purge(do_recursive=True)


def steps():
    from mathutils import Quaternion
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    area.spaces.active.show_region_ui = False
    area.spaces.active.show_region_toolbar = False
    panes = lambda: [r for r in area.regions if r.type == 'WINDOW']
    yield 0.5
    fails, seen = {}, 0

    def frame(rv, dist):
        rv.view_location, rv.view_distance = (0.045, 0.06, 0.02), dist

    def cases(V):
        nonlocal seen
        for case in CASES:
            if ONLY and case.__name__ not in ONLY:
                continue
            clear()
            area.spaces.active.show_region_ui = False
            yield 0.3
            try:
                good, got = yield from case(V)
            except Exception as e:                      # (one tool's failure says nothing about the next one)
                good, got = False, f"{type(e).__name__}: {e}"
            seen += 1
            if not good:
                fails.setdefault(V.name, []).append(case.__name__)
            print("ok  " if good else "FAIL", f"{V.name}: {case.__name__}", "" if good else got, flush=True)
            yield from V.key('ESC')
    rv = panes()[0].data
    rv.view_perspective, rv.view_rotation = 'PERSP', Quaternion((0.82, 0.42, 0.17, 0.34)).normalized()
    frame(rv, 0.4)
    yield 0.4
    yield from cases(View(win, area, panes()[0], "single perspective"))
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
    frame(rv, 0.4)
    yield 0.4
    yield from cases(View(win, area, panes()[0], "single top"))
    with bpy.context.temp_override(window=win, area=area, region=panes()[0]):
        bpy.ops.screen.region_quadview()
    yield 0.5
    for r in panes():
        if r.data == area.spaces.active.region_3d:                     # (the one that turns freely)
            r.data.view_perspective, r.data.view_rotation = 'PERSP', Quaternion((0.82, 0.42, 0.17, 0.34)).normalized()
        frame(r.data, 0.42)
    yield 0.4
    for r in panes():
        z = r.data.view_rotation.to_matrix().col[2]
        name = "perspective" if r.data.view_perspective == 'PERSP' else "XYZ"[max(range(3), key=lambda i: abs(z[i]))]
        yield from cases(View(win, area, r, "pane " + {"X": "side", "Y": "front", "Z": "top"}.get(name, name)))
    print(f"{seen - sum(map(len, fails.values()))} passed, {sum(map(len, fails.values()))} failed", fails)
