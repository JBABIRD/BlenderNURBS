# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfaces > Fill Surface (user request 2026-12-30, Surfcore's own; Alias has Multi Blend and Square for holes): one surface through the edges round
a hole, each met with G0, G1 or G2, with as few CVs as keep the tolerances. Maths: fillmath.py. History "FILL": {"curves", "surfaces", "items" (as
Multi Blend's: ["E", surface, edge] or ["C", curve, surface or -1]), "levels" (per item), options}."""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import surftools

IDN = "surfcore.fill_surface"
SIDES = 8                                          # sides with a continuity of their own in the options
LEVELS = [("G0", "G0 Position", "Only the edge is met"), ("G1", "G1 Tangent", "Also tangent to the surface beside the edge"),
          ("G2", "G2 Curvature", "Also with the curvature of the surface beside the edge")]
_ready = []                                        # [the spec as text, its result] between the tool's solution and its object
_shown = {"name": None, "labels": [], "handler": None}


# ------------------------------------------------------------------------------------------------ the inputs
class Line:
    """One input before it is a side: its points P, and `side(level, a, b)`, the whole of it or the piece between two lengths along it."""

    def __init__(self, sc, item, curves, names):
        from . import trimedge
        from .fillmath import FINE
        kind, i, x = item
        self.sc, self.c, self.S, self.into, self.t, self.natural = sc, None, None, 0, None, None
        self.free = kind == "C"
        if kind == "C" and x < 0:
            self.c = curves[i]
        elif kind == "C":                                     # (a curve on surface: its object's name stands in the history's curves)
            self.S, self.loop = surftools.surface_world(names[x]), _cos_uv(curves[i])
        else:
            S, ob = surftools.surface_world(names[i]), bpy.data.objects[names[i]]
            self.S = S
            if trimedge.is_iso(x):
                from .xsections import isoparm_path
                c = isoparm_path(ob, x, S)
                const = x.split()[1]
                k, d = (S[2], S[0]) if const == "U" else (S[3], S[1])
                at = k[d] + float(x.split()[2]) * (k[-d - 1] - k[d])
                self._straight(const, at, c[1][c[0]], c[1][-c[0] - 1])
            else:
                if trimedge.is_trim(x):
                    x, self.loop = trimedge.find(ob, x, S)
                if trimedge.is_trim(x):
                    X, _D = trimedge._smooth(S, self.loop, 320)
                    self.into = -trimedge._kept_side(S, trimedge.loops_of(ob), X, len(X) // 2)
                else:
                    (u0, u1), (v0, v1) = ((k[d], k[-d - 1]) for d, k in ((S[0], S[2]), (S[1], S[3])))
                    self.natural = x
                    at = {"U0": u0, "U1": u1, "V0": v0, "V1": v1}[x]
                    self._straight(x[0], at, *((v0, v1) if x[0] == "U" else (u0, u1)))
                    self.into = 1.0 if x in ("U0", "V1") else -1.0
        self.uv, self.D, self.P = self._dense(FINE - 1)

    def _straight(self, const, at, a, b):
        self.t = (const, at, a, b)

    def _dense(self, n):
        """(places, directions, points) close together along it."""
        from . import trimedge
        if self.c is not None:
            d, k = self.c[0], self.c[1]
            t = np.linspace(k[d], k[-d - 1], n + 1)
            return t, None, np.array([self.sc.curve_eval(self.c, float(x), 0)[0] for x in t], float)
        if self.t:
            const, at, a, b = self.t
            t = np.linspace(a, b, n + 1)
            uv = np.stack([0 * t + at, t] if const == "U" else [t, 0 * t + at], 1)
            D = np.tile((0.0, 1.0) if const == "U" else (1.0, 0.0), (n + 1, 1))
        else:
            uv, D = trimedge._smooth(self.S, self.loop, n)
        return uv, D, np.array(self.sc.surface_eval(self.S, [(float(a), float(b)) for a, b in uv])[0], float).reshape(-1, 3)

    def inward(self, at):
        """The unit direction into the hole at a length along it, or None (not known)."""
        from .fillmath import _run, length
        if self.D is None or not self.into:
            return None
        whole = length(self.P)
        x = at % whole if at > whole or at < 0 else at
        s = _run(self.P) * whole
        u, v, du, dv = (float(np.interp(x, s, c)) for c in (self.uv[:, 0], self.uv[:, 1], self.D[:, 0], self.D[:, 1]))
        d = self.sc.surface_derivs(self.S, u, v, 1)
        su, sv = np.array(d[1][0]), np.array(d[0][1])
        w = np.cross(np.cross(su, sv), su * du + sv * dv) * self.into
        size = np.linalg.norm(w)
        return w / size if size > 0 else None

    def side(self, level, a=None, b=None):
        """The fillmath.Border, whole, or from length a to length b (b < a: the other way; on a closed line past its start), None: no length."""
        from .fillmath import _run, curve_border, edge_border, length, path_border
        whole = length(self.P)
        if not whole > 0:
            return None
        if a is None or (abs(b - a) >= whole * (1 - 1e-9) and min(a, b) <= 1e-9 * whole):
            if self.c is not None:
                out = curve_border(self.sc, self.c)
            elif self.natural:
                out = edge_border(self.sc, self.S, self.natural, level)
            else:
                out = path_border(self.sc, self.S, self.uv, self.D, self.into, level)
            return out if a is None or b > a else out.turned()
        lo, hi = sorted((a, b))
        n = int(min(6000, np.ceil(320 * max(1.0, whole / (hi - lo)))))
        uv, D, P = self._dense(n)
        s = _run(P)
        if lo < 0:
            lo, hi = lo + whole, hi + whole
        if hi > whole * (1 + 1e-12):                          # (through the start of a closed line)
            s, uv, P = np.concatenate([s, 1.0 + s[1:]]), np.concatenate([uv, uv[1:]]), np.concatenate([P, P[1:]])
            D = None if D is None else np.concatenate([D, D[1:]])
        lo, hi = lo / whole, hi / whole
        at = np.concatenate([[lo], s[(s > lo + 1e-3 * (hi - lo)) & (s < hi - 1e-3 * (hi - lo))], [hi]])
        if self.c is not None:
            from .fillmath import Border
            Q = np.array([self.sc.curve_eval(self.c, float(x), 0)[0] for x in np.interp(at, s, uv)], float)
            out = Border(Q[np.unique(np.linspace(0, len(Q) - 1, 81).round().astype(int))], fine=Q)
        else:
            uv, D = (np.stack([np.interp(at, s, x[:, 0]), np.interp(at, s, x[:, 1])], 1) for x in (uv, D))
            out = path_border(self.sc, self.S, uv, D, self.into, level)
        return out if b > a else out.turned()


def _cos_uv(name):
    ob = surftools.object_named(name)
    if ob is None:
        raise ValueError(f"input curve {name} is missing")
    return [tuple(q) for q in json.loads(ob["sc_cos"])["uv"]]


def sides_of(sc, spec):
    """(the border's sides in order, their item indices (None: a gap closed by a curve), the guides' points, the largest gap at a corner, notes)."""
    from .fillmath import bridge, facing, give_way, in_order, length, loop_and_guides, ring
    from .units import mm_per_unit
    items, names = spec["items"], spec.get("surfaces", [])
    given = [spec["curves"][i] if k == "C" and x >= 0 else None for k, i, x in items]
    curves = [surftools.curve_world(surftools.object_named(n)) if surftools.object_named(n) is not None else None for n in spec["curves"]]
    if any(c is None for c in curves):
        raise ValueError("an input curve is missing")
    lines = [Line(sc, it, {it[1]: on} if on else curves, names) for it, on in zip(items, given)]
    if any(not length(x.P) > 0 for x in lines):
        raise ValueError("an edge has no length")
    levels = [{"G0": 0, "G1": 1, "G2": 2}[x] for x in spec["levels"]]
    all_ = [x.side(v) for x, v in zip(lines, levels)]
    free = [x.free for x in lines]
    use, guides = loop_and_guides(all_, free)
    run, gap = in_order([all_[i] for i in use])
    notes, tol = [], float(spec["tol"])
    way = None
    if len(lines) > 1 and (gap > 2 * tol or any(not free[i] for i in guides)):        # edges that run on past the hole: only their pieces round it
        size = min(length(x.P) for x in lines)
        sets = [list(range(len(lines))), use, [i for i in range(len(lines)) if not free[i]]]
        sets = [x for k, x in enumerate(sets) if len(x) > 1 and x not in sets[:k] and all(i in x for i in range(len(lines)) if not free[i])]
        for bridges in (0, 1, 2):
            for wide in (2, 10, 40, 100) if not bridges else (10,):
                if wide * tol > 0.1 * size and wide > 2:
                    continue
                for some in sets:
                    found = ring([lines[i].P for i in some], wide * tol, bridges, lambda k, x, some=some: lines[some[k]].inward(x))
                    if found:
                        way = [(some[i], a, b) for i, a, b in found]
                        break
                if way:
                    break
            if way or gap <= 0.1 * size and all(free[i] for i in guides):
                break
    if way is None:
        if any(not free[i] for i in guides):
            raise ValueError("the edges do not go round one hole: is an edge missing?")
        if len(use) == 1 and not all_[use[0]].closed():
            raise ValueError("one open edge is no hole: pick the edges all round it")
        if gap > 0.1 * min(length(all_[i].P) for i in use):
            ends = [(all_[use[i]].P[[-1, 0]] if back else all_[use[i]].P[[0, -1]]) for i, back in run]
            k = max(range(len(run)), key=lambda q: np.linalg.norm(ends[q][1] - ends[(q + 1) % len(run)][0]))
            a, b = sorted((use[run[k][0]] + 1, use[run[(k + 1) % len(run)][0]] + 1))
            raise ValueError(f"the edges do not go round a hole (a gap of {gap * mm_per_unit():.4g} mm between edges {a} and {b} in the order picked): "
                             "is an edge missing?")
        sides = [all_[use[i]].turned() if back else all_[use[i]] for i, back in run]
        order = [use[i] for i, _b in run]
    else:
        sides, order = [lines[i].side(levels[i], a, b) for i, a, b in way], [i for i, _a, _b in way]
        guides = [i for i in range(len(lines)) if i not in order]
        facing(sides)
        k, gap, closed = 0, 0.0, 0
        while k < len(sides):
            a, b = sides[k], sides[(k + 1) % len(sides)]
            d = float(np.linalg.norm(b.P[0] - a.P[-1]))
            if d > 100 * tol:
                sides.insert(k + 1, bridge(a.P[-1], None if a.In is None else a.In[-1], b.P[0], None if b.In is None else b.In[0]))
                order.insert(k + 1, None)
                closed += 1
                k += 1
            else:
                gap = max(gap, d)
            k += 1
        if closed:
            notes.append(f"{closed} open end{'s' if closed > 1 else ''} closed with a curve: pick the edge there if there is one")
    facing(sides)
    if spec.get("ends") == "AUTO":
        set_ = [k for k, i in enumerate(order) if i is not None and i in spec.get("own", [])]
        gone = give_way(sides, set_)
        for k in gone:
            sides[k].level = 0
        if gone:
            who = sorted(order[k] + 1 for k in gone)
            notes.append(f"side{'s' if len(who) > 1 else ''} {', '.join(map(str, who))} in position only: the hole does not leave the surface there tangentially")
    return sides, order, [all_[i].fine[::4] for i in guides], gap, notes


def compute_build(sc, spec):
    """(surface, note, trim loops or UNTRIM) of the history."""
    now, _ready[:] = list(_ready), []
    if now and now[0] == json.dumps(spec):                    # (the tool has just solved it)
        return now[1]
    return solve(sc, spec)[:3]


def solve(sc, spec):
    from .fillmath import fill, fill_any, four
    from .units import mm_per_unit
    sides, order, guides, gap, told = sides_of(sc, spec)
    tol = (float(spec["tol"]), float(spec["tol_angle"]), float(spec["tol_curvature"]))
    how = dict(tol=tol, max_degree=spec["max_degree"], max_spans=spec["max_spans"], tension=spec.get("tension", 0.0),
               explicit=tuple(spec["explicit"]) if spec.get("explicit") else None, guide_tol=spec.get("guide_tol"))
    if spec.get("ends") == "AUTO":                            # (histories before it keep their shape)
        fill, how["uneven"] = fill_any, True
    F = m = None
    notes = list(told)
    S4 = four(sides) if spec.get("untrimmed") and len(sides) >= 4 else None
    if S4 is not None:
        F, m = fill(S4, guides, untrimmed=True, **how)
        if (not m["kept"] or F.folds() > 0) and not how["explicit"]:
            F2, m2 = fill(sides, guides, turn=np.radians(spec.get("turn", 0.0)), **how)
            if m2["kept"] and F2.folds() == 0:
                F, m = F2, m2
                notes.append("trimmed (its own edges do not reach the tolerances)")
    if F is None:
        F, m = fill(sides, guides, turn=np.radians(spec.get("turn", 0.0)), **how)
    size = float(np.ptp(np.concatenate([b.P for b in sides]), axis=0).max())
    if m["G0"] > (0.01 if F.folds() > 0 else 0.03) * size:        # (a strip winding round a tube, say)
        raise ValueError("no single surface can fill this: divide the hole with curves or surfaces first")
    F.flip()
    loop = F.loop()
    mm = mm_per_unit()
    a, b = m["degree"], m["spans"]
    text = f"degree {a[0]} x {a[1]}, {b[0]} x {b[1]} span{'s' if max(b) > 1 else ''}, {F.sheet.nu} x {F.sheet.nv} CVs; within {m['G0'] * mm:.2g} mm"
    top = max(x.level for x in F.sides)
    if m.get("cap") is not None:
        notes.append(f"met with {('G0', 'G1')[m['cap']]}: no surface without folds meets these edges with more")
    if top >= 1:
        text += f", {m['G1']:.2g} degrees"
    if top >= 2:
        text += f", {100 * m['G2']:.2g} % curvature"
    if guides:
        text += f", guides within {m['guide'] * mm:.2g} mm"
    if top >= 1 and m["G1"] > 2 * tol[1]:
        notes.append("not tangent everywhere: the surroundings do not allow it with this many CVs")
    elif top >= 2 and m["G2"] > 2 * tol[2]:
        notes.append("G1 only: the surroundings do not allow G2 with this many CVs")
    if guides and m["guide"] > (how["guide_tol"] or tol[0]):              # (the usual reason: say which curve end to change)
        from .fillmath import guide_ends
        ang, i = max(guide_ends(sides, guides), default=(0.0, 0))
        if ang > max(0.5, 2 * tol[1]):
            notes.append(f"a curve inside leaves side {(order[i] if order[i] is not None else -1) + 1} at {ang:.2g} degrees to the surface beside it: both cannot be kept there")
    if m["corner"] > 0:
        notes.append(f"the surroundings differ by {m['corner']:.2g} degrees at a corner")
    if gap > tol[0]:
        notes.append(f"the edges leave a gap of {gap * mm:.2g} mm at a corner")
    if F.folds() > 0:
        notes.append("the surface folds")
    if m.get("cap") is not None:
        for b in sides:
            b.level = min(b.level, m["cap"])
        m["kept"] = False
    m.update(order=order, sides_in=sides, tol=tol, bad=bool(F.folds() > 0) or gap > 10 * tol[0] or None in order, folds=F.folds() > 0)
    return F.surface(), "; ".join([text] + notes), [loop] if loop else surftools.UNTRIM, m


# ------------------------------------------------------------------------------------------------ the tool
def _side_props():
    out = {}
    for i in range(1, SIDES + 1):
        out[f"side_{i}"] = EnumProperty(name=f"Side {i}", items=[("ALL", "As Continuity", "What Continuity says")] + LEVELS, default="ALL",
                                        options={'SKIP_SAVE'}, description=f"How the surface meets edge {i} (the numbers stand at the edges in the view)")
    return out


class SURFCORE_OT_fill_surface(surftools._CurveTool, bpy.types.Operator):
    """Fill Surface (Surfcore's own): one smooth surface filling a hole with any number of sides, meeting every edge with G0, G1 or G2 and with as
    few CVs as keep the tolerances. Pick the edges round the hole (Pick > Edge), curves on surface or curves; curves inside the hole guide it"""
    bl_idname = IDN
    bl_label = "Fill Surface"
    __annotations__ = {
        "continuity": EnumProperty(name="Continuity", items=LEVELS, default="G2", description="How the surface meets the surfaces round the hole"),
        **_side_props(),
        "untrimmed": BoolProperty(name="Untrimmed With Four Sides", default=True,
                                  description="The surface's own four edges are the hole's edges (more than four that run on into each other count as one). "
                                              "Off, and with other numbers of sides: a larger surface trimmed along the edges"),
        "tol": FloatProperty(name="Position Tolerance", default=1e-5, min=1e-9, soft_max=1e-3, unit='LENGTH', precision=4,
                             description="How far the surface may lie off the edges (0.01 mm)"),
        "tol_angle": FloatProperty(name="Tangent Tolerance", default=0.1, min=0.001, max=10.0, description="Largest angle to the surfaces round the hole, degrees"),
        "tol_curvature": FloatProperty(name="Curvature Tolerance", default=5.0, min=0.1, max=100.0, subtype='PERCENTAGE',
                                       description="Largest difference of curvature across the edges, in percent of the largest curvature there"),
        "max_degree": IntProperty(name="Max Degree", default=7, min=3, max=9, description="Single spans are tried first, up to this degree"),
        "max_spans": IntProperty(name="Max Spans", default=8, min=1, max=20, description="When no single span keeps the tolerances: up to so many"),
        "explicit_control": BoolProperty(name="Explicit Control", default=False, description="Degree and spans as given, whatever the tolerances say"),
        "degree_u": IntProperty(name="U Degree", default=5, min=3, max=9),
        "degree_v": IntProperty(name="V Degree", default=5, min=3, max=9),
        "spans_u": IntProperty(name="U Spans", default=1, min=1, max=20),
        "spans_v": IntProperty(name="V Spans", default=1, min=1, max=20),
        "tension": FloatProperty(name="Tension", default=0.0, min=0.0, max=1.0,
                                 description="0: the change of curvature is kept low (full, even highlights); 1: the bending is (flatter in the middle)"),
        "turn": FloatProperty(name="Turn CVs", default=0.0, min=-90.0, max=90.0,
                              description="A trimmed surface: its rows of CVs turned by so many degrees in the hole"),
        "guide_tol": FloatProperty(name="Guide Tolerance", default=1e-4, min=1e-9, soft_max=1e-2, unit='LENGTH', precision=4,
                                   description="How far the surface may lie off the curves inside the hole (0.1 mm)"),
        "create_history": BoolProperty(name="Create History", default=True, description="The surface follows the edges and curves round the hole"),
        "sc_sides": IntProperty(default=0, options={'HIDDEN', 'SKIP_SAVE'}),
        "sc_trimmed": BoolProperty(default=True, options={'HIDDEN', 'SKIP_SAVE'}),
        "sc_guides": BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'}),
        "sc_note": StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'}),
    }
    META_KEEP = tuple(f"side_{i}" for i in range(1, SIDES + 1))

    def draw(self, context):
        col = self.layout.column()
        for line in self.sc_note.split("\n") if self.sc_note else ():
            col.label(text=line)
        col.prop(self, "continuity")
        for i in range(1, min(self.sc_sides, SIDES) + 1):
            col.prop(self, f"side_{i}")
        if self.sc_sides >= 4 or not self.sc_sides:
            col.prop(self, "untrimmed")
        col.prop(self, "explicit_control")
        if self.explicit_control:
            for p in ("degree_u", "degree_v", "spans_u", "spans_v"):
                col.prop(self, p)
        else:
            col.prop(self, "max_degree")
            col.prop(self, "max_spans")
        for p in ("tol", "tol_angle", "tol_curvature"):
            col.prop(self, p)
        if self.sc_guides:
            col.prop(self, "guide_tol")
        col.prop(self, "tension")
        if self.sc_trimmed:
            col.prop(self, "turn")
        col.prop(self, "create_history")

    def inputs(self, context):
        """(curves' and surfaces' objects, items) of what is picked, or None after a message."""
        from . import trimedge
        from .edges import picked
        from .surfedit import COS_KEY
        edges = [e for e in picked(context.scene) if e[0] in bpy.data.objects]
        crvs = surftools._input_curves(context)
        if not edges and not crvs:
            obs = surftools._input_surfaces(context)
            if len(obs) < 3:
                self.report({'WARNING'}, "Fill Surface: pick the edges round the hole (Pick > Edge), or three or more surfaces round it")
                return None
            edges = list(zip([o.name for o in obs], surftools._hole_edges(obs)))
        whole = [n for n in dict.fromkeys(n for n, _e in edges) if {e for m, e in edges if m == n} >= set(trimedge.NATURAL)]
        if len(whole) >= 3 and len(whole) == len({n for n, _e in edges}):      # (a box drag took all their edges: the ones at the hole)
            edges = list(zip(whole, surftools._hole_edges([bpy.data.objects[n] for n in whole])))
        if len(edges) == 1 and not crvs and trimedge.is_trim(edges[0][1]):
            edges = whole_loop(*edges[0])                     # one trim edge: all edges of that trim
        surfs, items = [], []
        for n, e in edges:
            o = bpy.data.objects[n]
            if o not in surfs:
                surfs.append(o)
            items.append(["E", surfs.index(o), e])
        for i, c in enumerate(crvs):
            on = surftools.object_named(json.loads(c[COS_KEY]).get("surface", "")) if COS_KEY in c else None
            if on is not None and on not in surfs:
                surfs.append(on)
            items.append(["C", i, surfs.index(on) if on is not None else -1])
        return crvs, surfs, items

    def execute(self, context):
        from . import sc
        given = self.inputs(context)
        if given is None:
            return {'CANCELLED'}
        crvs, surfs, items = given
        own = [getattr(self, f"side_{i + 1}") if i < SIDES else "ALL" for i in range(len(items))]
        spec = {"tool": "FILL", "curves": [o.name for o in crvs], "surfaces": [o.name for o in surfs], "items": items,
                "levels": [self.continuity if x == "ALL" else x for x in own], "tol": self.tol, "tol_angle": self.tol_angle,
                "tol_curvature": self.tol_curvature / 100.0, "max_degree": self.max_degree, "max_spans": self.max_spans, "untrimmed": self.untrimmed,
                "tension": self.tension, "turn": self.turn, "guide_tol": self.guide_tol, "ends": "AUTO", "own": [i for i, x in enumerate(own) if x != "ALL"],
                **({"explicit": [self.degree_u, self.degree_v, self.spans_u, self.spans_v]} if self.explicit_control else {})}
        try:
            surf, note, loops, m = solve(sc, spec)
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"Fill Surface: {e}")
            return {'CANCELLED'}
        _ready[:] = [json.dumps(spec), (surf, note, loops)]
        r = self.run(context, lambda g: spec, "fill", [surfs or crvs])
        if 'FINISHED' not in r:
            return r
        ob = context.view_layer.objects.active
        self.sc_sides, self.sc_trimmed, self.sc_guides = len(items), loops != surftools.UNTRIM, len([i for i in m["order"] if i is not None]) < len(items)
        self.sc_note = note.replace("; ", "\n")
        show(ob, m, spec)
        if not self.create_history:
            del ob[surftools.BUILD_KEY]
        if not m["kept"] and not self.explicit_control:
            self.report({'WARNING'}, f"Fill Surface: built, but outside the tolerances ({note})")
        elif m["bad"]:
            self.report({'WARNING'}, f"Fill Surface: built, but {note.split('; ', 1)[-1]}")
        return r


def whole_loop(name, edge):
    """All edges [(surface, edge)] of the trim that a trim edge belongs to, one after the other."""
    from . import trimedge
    ob = bpy.data.objects[name]
    edge, uv = trimedge.find(ob, edge)
    left, run = [(e, q) for e, q in trimedge.stretches(ob) if e != edge], [(name, edge)]
    start, end = np.array(uv[0]), np.array(uv[-1])
    while np.linalg.norm(end - start) > 1e-9:
        nxt = min(left, key=lambda x: min(np.linalg.norm(end - x[1][0]), np.linalg.norm(end - x[1][-1])), default=None)
        if nxt is None:
            break
        a, b = np.array(nxt[1][0]), np.array(nxt[1][-1])
        if min(np.linalg.norm(end - a), np.linalg.norm(end - b)) > 1e-6 * max(1.0, float(np.abs(end).max())):
            break
        end = b if np.linalg.norm(end - a) <= np.linalg.norm(end - b) else a
        left.remove(nxt)
        run.append((name, nxt[0]))
    return run


# ------------------------------------------------------------------------------------------------ the sides' numbers in the view
def show(ob, m, spec):
    """The sides' numbers and continuities at the edges, while the tool is the last step."""
    out = []
    for k, (b, i) in enumerate(zip(m["sides_in"], m["order"])):
        level = ("G0", "G1", "G2")[b.level]
        ok = True
        if len(m["sides"]) == len(m["order"]):
            g0, g1, g2 = m["sides"][k]
            ok = g0 <= m["tol"][0] and (b.level < 1 or g1 <= m["tol"][1]) and (b.level < 2 or g2 <= m["tol"][2])
        out.append((tuple(b.P[len(b.P) // 2]), f"{i + 1}  {level}" if i is not None else "closed  G0", ok))
    _shown.update(name=ob.name, labels=out)
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _draw():
    ops = bpy.context.window_manager.operators
    if not _shown["labels"] or not len(ops) or ops[-1].bl_idname != "SURFCORE_OT_fill_surface" or _shown["name"] not in bpy.context.view_layer.objects:
        return
    import blf
    from . import viewmath
    region, rv3d = bpy.context.region, bpy.context.region_data
    scale = bpy.context.preferences.system.ui_scale
    for p, text, ok in _shown["labels"]:
        q = viewmath.location_3d_to_region_2d(region, rv3d, p)
        if q is None:
            continue
        blf.size(0, 14 * scale)
        blf.enable(0, blf.SHADOW)
        blf.shadow(0, 3, 0.0, 0.0, 0.0, 1.0)
        blf.color(0, *((1.0, 1.0, 1.0, 1.0) if ok else (1.0, 0.45, 0.3, 1.0)))
        blf.position(0, q[0] - blf.dimensions(0, text)[0] / 2, q[1] + 6 * scale, 0)
        blf.draw(0, text)
        blf.disable(0, blf.SHADOW)


def register():
    from .prompts import prepare
    bpy.utils.register_class(prepare(SURFCORE_OT_fill_surface))
    _shown["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    if _shown["handler"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_shown["handler"], 'WINDOW')
        _shown["handler"] = None
    bpy.utils.unregister_class(SURFCORE_OT_fill_surface)
