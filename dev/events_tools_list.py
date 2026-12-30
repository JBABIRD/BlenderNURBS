# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools of dev/events_tools.py: for each palette entry a small scene (mm), the clicks on its inputs, options that must change its result.

    tool    the palette's name (name: another one for the output, when a tool comes twice)          op / kind   the operator, or "CURVE" / "SURFACE" of
    make    builds the inputs                                                                                   an entry with two versions
    picks   the clicks in order: "name" or ("name", where: 0 to 1 along a curve, (u, v) on a surface), "name|U1" an edge; "ENTER"; "EDGE" / "OBJECT": the
            pick mode from there on                          mode   the pick mode before the tool is started
    enter   Enter after the last pick                        new    objects it makes (a number, or (at least,))
    change  options with a value that must change the result ("3 mm": a length)                     leave    options not tried
    move    the input that is moved (else the first)         wrong  lists of names picked for the step `wrong` ("Lump": a mesh is made)
    skip    steps left out                                   known  {check: why it is right}
    eats    the inputs may go                                handles  the tool leaves handles in the view: Esc before the next step
    set     {option: value} stored before it starts
    placed  options a click sets                             still   the inputs do not change        result  an input that is the result
"""
import math


def in_knots(S, u, v):
    ku, kv = S[2], S[3]
    return ku[0] + (ku[-1] - ku[0]) * float(u), kv[0] + (kv[-1] - kv[0]) * float(v)


def edge_points(sc, S, edge):
    """Points along an edge "U0", "U1", "V0", "V1" of the surface."""
    q = [i / 40 for i in range(41)]
    a = float(edge[1])
    return sc.surface_eval(S, [in_knots(S, a, t) if edge[0] == "U" else in_knots(S, t, a) for t in q])[0]


class Maker:
    """Builds inputs; all lengths in mm."""

    def __init__(self, bpy, root, sc, ce, se, k):
        self.bpy, self.root, self.sc, self.ce, self.se, self.k = bpy, root, sc, ce, se, k

    def srf(self, name, f, nu=4, nv=4, w=None):
        kn = lambda m: [0.0] * m + [1.0] * m        # noqa: E731
        P = [tuple(c * self.k for c in f(i / (nu - 1), j / (nv - 1))) for i in range(nu) for j in range(nv)]
        o = self.root.create_cage(name, (nu - 1, nv - 1, kn(nu), kn(nv), nu, nv, P, w), [self.bpy.context.scene.collection])
        self.root.rebuild_display(o)
        return o

    def crv(self, name, P, deg=3):
        o = self.ce.new_curve(self.bpy.context, name, self.sc.curve_from_cvs([tuple(c * self.k for c in p) for p in P], min(deg, len(P) - 1), "uniform"))
        o.name = name
        return o

    def cos(self, name, surface, uv):
        o = self.bpy.data.objects[surface]
        S = self.root.surface_tuple(o, world=True)
        q = [in_knots(S, *p) for p in uv]
        return self.se._make_cos(self.bpy.context, name, self.sc.surface_eval(S, q)[0], q, o)

    def mesh(self, name, V, F):
        me = self.bpy.data.meshes.new(name)
        me.from_pydata([tuple(c * self.k for c in p) for p in V], [], F)
        o = self.bpy.data.objects.new(name, me)
        self.bpy.context.scene.collection.objects.link(o)
        return o


def two_curves(s):
    s.crv("C1", [(0, 0, 0), (30, 0, 0), (60, 4, 0), (100, 0, 0)])
    s.crv("C2", [(140, 40, 0), (142, 70, 0), (138, 100, 5), (140, 140, 10)])


def corner_curves(s):
    s.crv("C1", [(0, 0, 0), (30, 0, 0), (60, 4, 0), (100, 0, 0)])
    s.crv("C2", [(100, 0, 0), (102, 30, 0), (98, 60, 0), (100, 100, 0)])


def three_sections(s):
    for i, h in enumerate((0, 12, 4)):
        s.crv(f"S{i + 1}", [(0, 60 * i, 0), (30, 60 * i + 3, h + 10), (70, 60 * i - 3, h + 15), (100, 60 * i, 5)])


def rail_set(s):
    s.crv("Gen", [(0, 0, 0), (0, 20, 25), (0, 45, 25), (0, 70, 0)])
    s.crv("R1", [(0, 0, 0), (40, -5, 0), (90, 5, 6), (140, 0, 0)])
    s.crv("R2", [(0, 70, 0), (40, 78, 0), (90, 66, 4), (140, 75, 0)])


def four_sides(s):
    s.crv("B1", [(0, 0, 0), (30, 0, 14), (70, 0, 14), (100, 0, 0)])
    s.crv("B2", [(100, 0, 0), (104, 30, 6), (104, 70, 6), (100, 100, 0)])
    s.crv("B3", [(100, 100, 0), (70, 100, 20), (30, 100, 20), (0, 100, 0)])
    s.crv("B4", [(0, 100, 0), (-4, 70, 8), (-4, 30, 8), (0, 0, 0)])


def one_curve(s):
    s.crv("C1", [(0, 0, 0), (30, 40, 5), (70, -30, 10), (110, 10, 0), (150, 30, 8)])


def one_surface(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 25 * math.sin(3 * v) * u + 10 * u * u))


def floor_wall(s):
    s.srf("Floor", lambda u, v: (100 * u, 100 * v, 6 * u * v))
    s.srf("Wall", lambda u, v: (60 + 4 * v, 100 * v, -30 + 80 * u))


def gap_pair(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 12 * u * u))
    s.srf("B", lambda u, v: (150 + 100 * u, 100 * v + 10 * u, 40 + 30 * u))


def near_pair(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 12 * u * u))
    s.srf("B", lambda u, v: (110 + 100 * u, 100 * v + 10 * u, 20 + 30 * u))


def near_curves(s):
    s.crv("C1", [(0, 0, 0), (30, 0, 0), (60, 4, 0), (100, 0, 0)])
    s.crv("C2", [(110, -30, 0), (112, 0, 0), (108, 30, 5), (110, 70, 10)])


def touching_pair(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 12 * u * u))
    s.srf("B", lambda u, v: (100 + 100 * u, 100 * v, 12 + 10 * u + 6 * u * v))


def cos_plate(s):
    s.srf("Plate", lambda u, v: (140 * u, 100 * v, 20 * u * (1 - u) + 8 * v))
    s.cos("Line", "Plate", [(0.5 + 0.08 * math.sin(3 * t / 40), t / 40) for t in range(41)])


def plan_elevation(s):
    s.crv("Plan", [(0, 0, 0), (40, 30, 0), (80, -20, 0), (120, 10, 0)])
    s.crv("Side", [(0, 0, 60), (40, 0, 85), (80, 0, 95), (120, 0, 70)])


def crossing(s):
    s.crv("C1", [(0, 0, 0), (30, 10, 0), (70, -10, 0), (110, 0, 0)])
    s.crv("Cut", [(55, -60, 0), (57, -20, 0), (53, 20, 0), (55, 60, 0)])


def curve_to_surface(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 12 * u * u))
    s.crv("C1", [(-80, 60, 50), (-60, 55, 40), (-30, 50, 20), (0, 50, 0)])


def nearly_closed(s):
    s.crv("C1", [(0, 0, 0), (80, -20, 0), (120, 60, 10), (60, 110, 0), (-20, 80, 0), (-10, 20, 0)])


def two_spans(s):
    kn = [0.0] * 4 + [0.5] + [1.0] * 4
    P = [(25.0 * i * s.k, 25.0 * j * s.k, (i * j % 3) * 5.0 * s.k) for i in range(5) for j in range(5)]
    s.root.rebuild_display(s.root.create_cage("A", (3, 3, kn, kn, 5, 5, P, None), [s.bpy.context.scene.collection]))


def half_pipe(s):
    s.srf("A", lambda u, v: (60 * math.cos(5.2 * u), 100 * v, 60 * math.sin(5.2 * u)), 7, 4)


def along(s):
    s.crv("C1", [(0, 0, 0), (30, 10, 0), (60, 10, 0), (90, 0, 0)])
    s.crv("Path", [(0, 0, 0), (0, 50, 10), (10, 100, 30), (20, 150, 30)])


def guide_pair(s):
    s.srf("A", lambda u, v: (90 * u, 100 * v, 12 * u * u))
    s.srf("B", lambda u, v: (100 + 90 * u, 100 * v, 12 + 10 * u))
    s.crv("Guide", [(95, 5, 13), (95, 35, 14), (95, 65, 14), (95, 95, 13)])


def symmetric_half(s):
    s.srf("A", lambda u, v: (100 * u, 4 + 80 * v, 30 * (1 - v * v) + 10 * u))


def symmetric_curve(s):
    s.crv("C1", [(0, 3, 20), (10, 30, 20), (20, 60, 10), (40, 90, 0)])


def tangent_and_wall(s):
    s.srf("Plate", lambda u, v: (140 * u, 100 * v, 5 * u * (1 - u)))
    s.srf("Wall", lambda u, v: (100 + 6 * u, 100 * v, 6 + 70 * u))
    s.cos("Line", "Plate", [(0.42, t / 40) for t in range(41)])


def bridge_three(s):
    s.srf("W1", lambda u, v: (6 * u, 100 * v, 80 * u))
    s.srf("Top", lambda u, v: (-20 + 100 * u, 100 * v, 70 + 2 * v))
    s.srf("W2", lambda u, v: (60 - 6 * u, 100 * v, 80 * u))


def profile_between(s):
    gap_pair(s)
    s.crv("P1", [(100, 40, 12), (120, 40, 26), (135, 43, 30), (150, 40, 40)])


def flat_ring(s):
    s.crv("Ring", [(0, 0, 0), (100, 0, 0), (100, 80, 0), (0, 80, 0), (0, 0, 0)], 1)


def box_corner(s):
    s.srf("A", lambda u, v: (80 * u, 80 * v, 0))
    s.srf("B", lambda u, v: (80 * u, 80, 80 * v))


def hole_four(s):
    s.srf("N1", lambda u, v: (100 * u, -60 + 60 * v, -10 * (1 - v) ** 2))
    s.srf("N2", lambda u, v: (100 + 60 * u, 100 * v, -10 * u * u))
    s.srf("N3", lambda u, v: (100 * u, 100 + 60 * v, -10 * v * v))
    s.srf("N4", lambda u, v: (-60 + 60 * u, 100 * v, -10 * (1 - u) ** 2))


def curve_over(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 20 * u * (1 - u)))
    s.crv("C1", [(20, 20, 60), (50, 30, 70), (60, 60, 70), (85, 80, 60)])


def two_across(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 10 * u))
    s.srf("B", lambda u, v: (50 + 5 * v, 100 * u, -40 + 80 * v))


def two_shells(s):
    for n, (x, z) in (("P", (0, 0)), ("Q", (40, 20))):
        s.srf(n, lambda u, v, x=x, z=z: (x + 100 * u, 100 * v, z + (30 * u if n == "P" else 30 - 40 * u)))


def two_real_shells(s):
    two_shells(s)
    s.srf("P2", lambda u, v: (100 + 30 * u, 100 * v, 30))
    s.srf("Q2", lambda u, v: (140 + 30 * u, 100 * v, 10))
    for pair in (("P", "P2"), ("Q", "Q2")):
        s.bpy.context.view_layer.update()           # (new objects are in the view layer only after it)
        for o in s.bpy.context.view_layer.objects:
            o.select_set(o.name in pair)
        s.root.remember_selection(s.bpy.context.view_layer)
        had = set(s.bpy.data.objects)
        s.bpy.ops.surfcore.shell_stitch('EXEC_DEFAULT')
        made = {n: o for o in set(s.bpy.data.objects) - had for n in pair if o.name.replace(".", "#").partition("#")[0] == n and not o.get("sc_display")}
        for n in pair:                              # (the shells are copies: they take the originals' names)
            for x in [*s.bpy.data.objects[n].children, s.bpy.data.objects[n]]:
                s.bpy.data.objects.remove(x)
        for n, o in made.items():
            o.name = n
        s.bpy.context.view_layer.update()


def patch_wavy(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 10 * math.sin(6 * u) * math.cos(4 * v)), 8, 8)


def twist_set(s):
    s.srf("A", lambda u, v: (150 * u, 30 * v, 0), 6, 4)
    s.crv("Axis", [(0, 15, 0), (50, 15, 0), (100, 15, 0), (150, 15, 0)])


def bend_set(s):
    s.srf("A", lambda u, v: (150 * u, 30 * v, 0), 6, 4)
    s.crv("Bend", [(0, 60, 0), (50, 60, 0), (100, 60, 40), (120, 60, 90)])


def conform_set(s):
    s.srf("Flat", lambda u, v: (60 * u, 40 * v, 0))
    s.srf("Dome", lambda u, v: (120 + 150 * u, 150 * v, 120 * u * (1 - u) + 60 * v * (1 - v)))


def small_curve_and_plate(s):
    """(Geometry Mapping's range begins as 0 .. 10 mm.)"""
    s.srf("A", lambda u, v: (90 * u, 100 + 60 * v, 20 * u * v))
    s.crv("C1", [(1, 2, 0), (3, 6, 0), (6, 7, 0), (8, 3, 0)])


def curve_and_plate(s):
    s.crv("C1", [(200, 0, 0), (210, 20, 0), (190, 40, 20), (200, 60, 30)])
    s.srf("A", lambda u, v: (150 * u, 100 * v, 30 * u * (1 - u)))


def cone_pair(s):
    s.crv("C1", [(0, 0, 0), (30, 0, 14), (70, 0, 14), (100, 0, 0)])
    s.crv("C2", [(0, 25, 0), (30, 25, 18), (70, 25, 10), (100, 25, 0)])


def three_plates(s):
    for i in range(3):
        s.srf(f"P{i + 1}", lambda u, v, i=i: (100 * i + 100 * u, 100 * v, 8 * math.sin(1.5 * (i + u))))


def mesh_surface(s):
    s.srf("A", lambda u, v: (100 * u, 100 * v, 12 * u * u))
    n = 12
    s.mesh("Scan", [(100 * i / n, 100 * j / n, 25 + 12 * (i / n) ** 2 + 3 * math.sin(j)) for i in range(n + 1) for j in range(n + 1)],
           [(i * (n + 1) + j, (i + 1) * (n + 1) + j, (i + 1) * (n + 1) + j + 1, i * (n + 1) + j + 1) for i in range(n) for j in range(n)])


C, S = "CURVE", "SURFACE"
NOHIST = ("query", "move")          # tools that change or make things without a history
CASES = [
    # ------------------------------------------------------------------ Curves, Curve Edit
    {"tool": "Curve Fillet", "make": corner_curves, "picks": [("C1", 0.6), ("C2", 0.4)], "change": [("radius", "9mm"), ("section", "CHAMFER")]},
    {"tool": "Curve & COS Offset", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("distance", "9mm"), ("flip", True)]},
    {"tool": "Blend Curve Create", "make": two_curves, "picks": [("C1", 0.9), ("C2", 0.1)], "new": (1,)},
    {"tool": "Duplicate Curve", "make": one_surface, "picks": ["A"], "enter": True, "placed": ("parameter",), "change": [("isoparm", "U"), ("interactive", True, 0), ("parameter", 0.3)], "free_again": True, "skip": NOHIST},
    {"tool": "Duplicate Curve", "name": "Duplicate Curve edge", "make": one_surface, "mode": "EDGE", "picks": ["A|U1"], "enter": True, "skip": ("query", "move", "box")},
    {"tool": "Combine Curves", "make": plan_elevation, "picks": ["Plan", "Side"]},
    {"tool": "Break Curve at Inflections", "make": one_curve, "picks": ["C1"], "enter": True, "new": (1,), "skip": NOHIST},
    {"tool": "Rebuild Curve", "make": one_curve, "picks": ["C1"], "enter": True, "new": (0,), "change": [("rebuild_type", "UNIFORM", 0), ("change_cvs", True, 0), ("spans", 5)], "skip": NOHIST},
    {"tool": "Project Tangent", "make": curve_to_surface, "picks": [("C1", 0.8), "A"], "new": 0, "change": [("scale", 1.6), ("control", "CURVATURE")], "move": "A", "result": ["C1"]},
    {"tool": "Curve Planarize", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("plane", "AXIS"), ("lock_ends", False)], "skip": NOHIST},
    {"tool": "Curve & COS Trim", "make": crossing, "picks": [("C1", 0.2), "Cut"], "ctrl": ("Cut",), "enter": True, "new": (0,), "change": [("segment", True)], "skip": NOHIST},
    {"tool": "Curve Section", "make": crossing, "picks": [("C1", 0.2), "Cut"], "enter": True, "new": 0, "change": [("mode", "SEGMENT")], "skip": NOHIST},
    {"tool": "Fit Curve", "make": one_curve, "picks": ["C1"], "new": 2, "change": [("spans", 3), ("degree", 5)]},
    {"tool": "Sort Sections", "make": crossing, "picks": ["C1", "Cut"], "enter": True, "new": 0, "skip": NOHIST},
    {"tool": "Reverse Curve", "make": one_curve, "picks": ["C1"], "enter": True, "new": 0, "skip": NOHIST},
    # ------------------------------------------------------------------ Object Edit
    {"tool": "Attach", "name": "Attach curves", "eats": True, "kind": C, "make": corner_curves, "picks": [("C1", 0.6), ("C2", 0.4)], "enter": True, "new": (0,),
     "change": [("mode", "CONNECT")], "skip": NOHIST},
    {"tool": "Attach", "name": "Attach surfaces", "eats": True, "kind": S, "make": touching_pair, "picks": ["A", "B"], "new": (0,), "change": [("mode", "CONNECT")], "skip": NOHIST},
    {"tool": "Detach", "name": "Detach curve", "kind": C, "make": one_curve, "picks": ["C1"], "enter": True, "new": (1,), "change": [("at", 0.3)], "skip": NOHIST},
    {"tool": "Detach", "name": "Detach surface", "kind": S, "make": one_surface, "picks": ["A"], "enter": True, "new": (1,), "change": [("at", 0.3), ("direction", "V")], "skip": NOHIST},
    {"tool": "Insert", "name": "Insert curve", "kind": C, "make": one_curve, "picks": ["C1"], "enter": True, "new": 0, "change": [("at", 0.3)], "skip": NOHIST},
    {"tool": "Insert", "name": "Insert surface", "kind": S, "make": one_surface, "picks": ["A"], "enter": True, "new": 0, "change": [("at", 0.3), ("direction", "V")], "skip": NOHIST},
    {"tool": "Extend", "name": "Extend curve", "kind": C, "make": one_curve, "picks": [("C1", 0.9)], "enter": True, "new": 0, "change": [("length", "35mm"), ("end", "START")], "skip": NOHIST},
    {"tool": "Extend", "name": "Extend surface", "kind": S, "make": one_surface, "picks": [("A", (0.9, 0.5))], "enter": True, "new": 0,
     "change": [("length", "35mm"), ("edge", "V0")], "skip": NOHIST},
    {"tool": "Symmetric Modeling", "make": symmetric_half, "picks": ["A"], "new": 0, "change": [("plane", "X")], "skip": NOHIST},
    {"tool": "Align", "name": "Align curves", "set": {"auto_detect": False}, "make": two_curves, "picks": [("C1", 0.9), ("C2", 0.1)], "new": 0, "change": [("continuity", "G2")], "move": "C2", "result": ["C1"]},
    {"tool": "Align", "name": "Align surfaces", "set": {"auto_detect": False}, "make": gap_pair, "picks": [("A", (0.9, 0.5)), ("B", (0.1, 0.5))], "new": 0, "change": [("continuity", "G1")], "move": "B", "result": ["A"]},
    {"tool": "Align", "name": "Align curve auto", "set": {"auto_detect": True}, "make": near_curves, "picks": [("C1", 0.9)], "enter": True, "new": 0,
     "change": [("continuity", "G2")], "move": "C2", "result": ["C1"], "skip": ("again", "box", "wrong", "go")},
    {"tool": "Align", "name": "Align surface auto", "set": {"auto_detect": True}, "make": near_pair, "picks": [("A", (0.9, 0.5))], "enter": True, "new": 0,
     "change": [("continuity", "G1")], "move": "B", "result": ["A"], "skip": ("again", "box", "wrong", "go")},
    {"tool": "Symmetry Plane Align", "make": symmetric_half, "picks": [("A", (0.5, 0.08))], "new": 0, "change": [("edge", "V1")], "skip": ("move",), "result": ["A"]},
    {"tool": "Offset", "make": one_surface, "picks": ["A"], "enter": True, "change": [("distance", "9mm")]},
    {"tool": "Offset", "name": "Offset curve", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("distance", "9mm")]},
    {"tool": "Close", "name": "Close curve", "kind": C, "make": nearly_closed, "picks": ["C1"], "enter": True, "new": 0, "change": [("preserve_shape", True)], "skip": NOHIST},
    {"tool": "Close", "name": "Close surface", "kind": S, "make": half_pipe, "picks": ["A"], "enter": True, "new": 0, "change": [("preserve_shape", True)], "skip": NOHIST},
    {"tool": "Smooth", "name": "Smooth curve", "kind": C, "make": one_curve, "picks": ["C1"], "enter": True, "new": 0, "change": [("factor", 0.5), ("iterations", 4)], "skip": NOHIST},
    {"tool": "Smooth", "name": "Smooth surface", "kind": S, "make": patch_wavy, "picks": ["A"], "enter": True, "new": 0, "change": [("factor", 0.5), ("iterations", 4)], "skip": NOHIST},
    {"tool": "Twist Rig", "handles": True, "make": twist_set, "picks": ["A", "Axis"], "enter": True, "new": 0, "change": [("end_angle", 0.7)], "skip": ("move",), "result": ["A"]},
    {"tool": "Bend Rig", "handles": True, "make": bend_set, "picks": ["A", "Bend"], "enter": True, "new": 0, "change": [("fit_length", True)], "skip": ("move",), "result": ["A"]},
    {"tool": "Conform Rig", "make": conform_set, "picks": ["Flat", "Dome"], "enter": True, "new": (0,), "change": [("elevate", "8mm")], "skip": ("move",)},
    {"tool": "Mirror Display", "make": symmetric_half, "picks": ["A"], "enter": True, "new": (0,), "change": [("plane", "X")], "skip": NOHIST, "wrong_makes": True},
    {"tool": "Wheel Instances", "make": symmetric_half, "picks": ["A"], "enter": True, "new": (0,), "change": [("number", 7)], "skip": NOHIST},
    {"tool": "Mirrored Copy", "make": symmetric_half, "picks": ["A"], "enter": True, "change": [("plane", "X")]},
    # ------------------------------------------------------------------ Surfaces
    {"tool": "Set Planar", "make": flat_ring, "picks": ["Ring"], "enter": True, "wrong": [["Lump"]]},
    {"tool": "Bevel", "make": flat_ring, "picks": ["Ring"], "enter": True, "new": (1,), "change": [("result_depth", "25mm")], "skip": NOHIST},
    {"tool": "Revolve", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("sweep", 2.0), ("axis", "Y")]},
    {"tool": "Skin", "make": three_sections, "picks": ["S1", "S2"], "goes_on": True, "change": [("explicit_control", True), ("deg_v", 2)]},
    {"tool": "Rail Surface", "make": rail_set, "picks": ["Gen", "R1", "R2"], "enter": True, "change": [("end_scale", 0.6)]},
    {"tool": "Rail Surface", "name": "Rail edges", "make": gap_pair, "mode": "EDGE", "picks": ["A|U1", "A|V0"], "enter": True, "skip": ("box",)},
    {"tool": "Extrude", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("direction", "Z")]},
    {"tool": "Extrude", "name": "Extrude path", "make": along, "picks": ["C1", "Path"], "enter": True, "new": (1,), "change": [("along", "PATH")], "free_query": True},
    {"tool": "Profile", "make": along, "picks": ["C1", "Path"], "enter": True, "change": [("frame_travel", "PARALLEL")]},
    {"tool": "Square", "make": four_sides, "picks": ["B1", "B2", "B3", "B4"], "bend": True, "change": [("explicit_control", True), ("spans_u", 3)]},
    {"tool": "Multi Blend", "make": hole_four, "picks": ["N1", "N2", "N3", "N4"], "enter": True, "new": (1,), "change": [("shape_factor", 1.6)]},
    {"tool": "Fill Surface", "op": "surfcore.fill_surface", "make": hole_four, "mode": "EDGE", "picks": ["N1|V1", "N2|U0", "N3|V0", "N4|U1"], "enter": True, "new": 1,
     "change": [("continuity", "G0"), ("explicit_control", True)]},
    {"tool": "Surface Fillet", "make": floor_wall, "picks": [("Floor", (0.25, 0.3)), "ENTER", ("Wall", (0.85, 0.3))], "enter": True, "change": [("center_radius", "8mm")], "skip": ("box",)},
    {"tool": "Symmetric Fillet", "make": tangent_and_wall, "move": "Wall", "picks": ["Line", "Wall"], "enter": True, "change": [("form", 0.8)]},
    {"tool": "Bridge Fillet", "make": bridge_three, "picks": [("W1", (0.4, 0.5)), "Top", ("W2", (0.4, 0.5))], "skip": ()},
    {"tool": "Freeform Blend", "make": gap_pair, "picks": [("A", (0.9, 0.5)), ("B", (0.1, 0.5))], "change": [("continuity_a", "G2"), ("tangent_b", 1.7)]},
    {"tool": "Freeform Blend", "name": "Freeform Blend edges", "make": gap_pair, "mode": "EDGE", "picks": ["A|U1", "B|U0"], "change": [("continuity_a", "G2")], "skip": ("box",)},
    {"tool": "Profile Blend", "make": profile_between, "picks": ["A", "B", "P1"], "enter": True, "change": [("continuity_a", "G0")]},
    {"tool": "Fillet Flange", "make": cos_plate, "picks": ["Line"], "enter": True, "new": (2,), "change": [("center_radius", "8mm"), ("length", "20mm")], "move": "Plate"},
    {"tool": "Tube Flange", "make": cos_plate, "picks": ["Line", "Plate"], "new": (2,), "change": [("radius", "6mm"), ("length", "20mm")], "move": "Plate"},
    {"tool": "Tubular Offset", "make": cos_plate, "picks": ["Line"], "enter": True, "new": (1,), "change": [("radius", "6mm"), ("surface", "GROOVE")], "move": "Plate"},
    {"tool": "Panel Gap", "make": cos_plate, "picks": ["Line"], "enter": True, "new": (2,), "change": [("gap", "8mm")], "move": "Plate"},
    {"tool": "Round", "make": box_corner, "picks": ["A|V1"], "enter": True, "new": (1,), "change": [("radius", "6mm")], "skip": ("box",), "toggles": True},
    {"tool": "Multi-Surface Draft", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("angle", 0.3), ("length", "25mm")],
     "leave": ("retain_vector",)},          # (a button: the tool goes on with the new vector, there is no way back to compare; smoke check "Draft picked vector")
    {"tool": "Multi-Surface Draft", "name": "Draft edge", "make": one_surface, "mode": "EDGE", "picks": ["A|U1"], "enter": True, "change": [("angle", 0.5)], "skip": ("box",), "leave": ("retain_vector",)},
    {"tool": "Combine Surfaces", "leave": ("auto_u", "auto_v"), "make": three_plates, "new": (4,), "eats": True, "picks": ["P1", "P2", "P3"], "enter": True, "change": [("u_spans", 5)]},
    {"tool": "Stitch And Seam", "make": cos_plate, "picks": ["Line"], "enter": True, "new": (3,), "leave": ("groove_size", "auto_update"), "change": [("auto_update", True, 0), ("seam_offset", "6mm")], "move": "Plate"},
    {"tool": "Surface Offset", "make": one_surface, "picks": ["A"], "enter": True, "change": [("distance", "9mm")]},
    {"tool": "Variable Surface Offset", "make": one_surface, "picks": ["A"], "enter": True, "new": (1,)},
    {"tool": "Accelerated Surface", "make": cos_plate, "picks": ["Line"], "enter": True, "change": [("form", 0.6)], "move": "Plate"},
    # ------------------------------------------------------------------ Surface Edit
    {"tool": "Project", "make": curve_over, "picks": ["C1", "A"], "enter": True, "new": (1,), "view": (0.97, 0.22, 0.03, 0.08), "change": [("direction", "NORMAL")]},
    {"tool": "Intersect", "make": two_across, "picks": [("A", (0.2, 0.3)), ("B", (0.3, 0.9))], "enter": True, "new": (1,), "change": [("on", "FIRST")], "free_query": True},
    {"tool": "Geometry Mapping", "make": small_curve_and_plate, "picks": ["A", "C1"], "enter": True, "new": (1,), "change": [("map_max_u", "15mm")]},
    {"tool": "Shell Stitch", "make": touching_pair, "picks": ["A", "B"], "enter": True, "new": (0,), "skip": NOHIST},
    {"tool": "Planarize Hull", "make": patch_wavy, "picks": ["A"], "enter": True, "new": (0,), "change": [("kind", "ALL_V")], "skip": NOHIST},
    {"tool": "Rebuild Surface", "make": patch_wavy, "picks": ["A"], "enter": True, "new": (0,), "change": [("rebuild_type", "UNIFORM", 0), ("change_cvs", True, 0), ("su", 5)], "skip": NOHIST},
    {"tool": "Unify Surface Orientation", "make": gap_pair, "picks": ["A", "B"], "enter": True, "new": 0, "skip": NOHIST, "still": True},
    {"tool": "Unify Object Normals", "make": gap_pair, "picks": ["A"], "new": 0, "skip": NOHIST, "still": True},
    {"tool": "Reverse Visual Surface Orientation", "make": one_surface, "picks": ["A"], "enter": True, "new": 0, "skip": NOHIST},
    {"tool": "Reverse Surface UV", "make": one_surface, "picks": ["A"], "enter": True, "new": 0, "change": [("mode", "SWAP_UV")], "skip": NOHIST},
    {"tool": "NURBS to Bezier", "eats": True, "make": two_spans, "picks": ["A"], "enter": True, "new": (1,), "skip": NOHIST},
    {"tool": "Shell Union", "make": two_real_shells, "picks": [("P", (0.1, 0.5)), ("Q", (0.9, 0.5))], "enter": True, "new": (0,), "skip": NOHIST},
    # ------------------------------------------------------------------ Locators, Evaluate
    {"tool": "Curve to Curve", "make": cone_pair, "picks": ["C1", "C2"], "change": [("show_mean", True)]},
    {"tool": "Surface to Surface", "make": floor_wall, "picks": [("Floor", (0.25, 0.3)), ("Wall", (0.85, 0.3))], "change": [("show_mean", True)]},
    {"tool": "Curve to Surface", "make": curve_over, "picks": ["C1", "A"], "change": [("show_mean", True)]},
    {"tool": "Mesh to Surface", "make": mesh_surface, "picks": ["Scan", ("A", (0.1, 0.02))], "enter": True, "change": [("show_mean", True)], "skip": ("esc", "run")},
    {"tool": "Object to Plane", "make": one_curve, "picks": ["C1"], "enter": True, "change": [("show_mean", False)], "wrong_makes": True},
    {"tool": "Angular Deviation", "make": gap_pair, "mode": "EDGE", "picks": ["A|U1", "B|U0"], "enter": True, "new": (1,), "change": [("per_span", 9)], "skip": ("box",)},
    {"tool": "Curve Curvature", "make": one_curve, "picks": ["C1"], "enter": True, "new": (0,), "change": [("samples", 33)]},
    {"tool": "Gap Check", "make": guide_pair, "picks": ["Guide", "A", "B"], "enter": True, "new": (1,), "change": [("num_sections", 17)], "skip": NOHIST},
    {"tool": "Surface Continuity", "make": touching_pair, "picks": ["A", "B"], "enter": True, "new": (0,), "change": [("find", "G0")], "still": True, "skip": NOHIST},
    {"tool": "Curve Continuity", "make": corner_curves, "picks": [("C1", 0.5), ("C2", 0.5)], "enter": True, "new": (0,), "still": True, "skip": NOHIST},
    {"tool": "Highlights", "free_query": True, "make": one_surface, "picks": ["A"], "enter": True, "new": (0,), "change": [("count", 3)], "leave": ("undo_all", "update"), "still": True},
    {"tool": "Curvature", "make": patch_wavy, "picks": ["A"], "enter": True, "new": (0,), "leave": ("undo_all", "update"), "still": True},
    {"tool": "Contour", "make": one_surface, "picks": ["A"], "enter": True, "new": (0,), "change": [("normal", (1.0, 0.0, 0.3))], "leave": ("undo_all", "update"), "still": True},
    {"tool": "Horizon", "make": patch_wavy, "picks": ["A"], "enter": True, "new": (0,), "leave": ("undo_all", "update"), "still": True},
    {"tool": "Mass Properties", "make": one_surface, "picks": ["A"], "enter": True, "new": (0,), "skip": NOHIST, "still": True},
    # ------------------------------------------------------------------ Transform
    {"tool": "Array", "make": one_surface, "picks": ["A"], "enter": True, "new": 24, "change": [("number_1", 3), ("spacing_1", "130mm")], "free_query": True},
    {"tool": "Path Array", "make": along, "picks": ["C1", "Path"], "enter": True, "new": (1,), "change": [("spacing", "30mm")], "free_query": True, "move": "Path"},
    {"tool": "Surface Array", "make": curve_and_plate, "picks": ["C1", "A"], "enter": True, "new": (1,), "change": [("number_1", 4)], "free_query": True, "move": "A"},
]
