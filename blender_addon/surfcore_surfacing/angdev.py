# SPDX-License-Identifier: GPL-3.0-or-later
"""Angular Deviation (Alias: Locators > Deviation): the angle between two connected sets of edges, measured on their surfaces
across a gap as well ("checks G1 continuity between surfaces, even when they lack positional continuity").

Window, defaults and prompt: alias_check/DIAGNOSTICS_2027.md; the values were not compared with Alias. Built in the plain
geometric sense: at check points along the first set (the one picked first) the angle between its surface's tangent plane and
the one at the closest point of the second set's edges. The side of a surface does not count (as in Surface Continuity), points
beyond the ends of the other set are left out.

An edge is ["E", surface, "U0" .. "V1"] (a natural edge) or ["C", curve] (a curve on surface, e.g. along a trim).
The locator is live (diagnose.measured, tool "ANG").
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

YELLOW, GREEN, RED, BLUE = (1.0, 0.9, 0.2), (0.2, 0.9, 0.3), (1.0, 0.2, 0.2), (0.3, 0.5, 1.0)


def _sc():
    from . import sc
    return sc


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-300)


class Edge:
    """An edge with its surface in world space: points, normals and the closest point on it."""

    def __init__(self, item):
        from .curveedit import world
        from .diagnose import face_of
        from .edges import edge_curve
        from .surfedit import COS_KEY
        kind, name = item[0], item[1]
        ob = bpy.data.objects.get(name)
        self.item, self.surface = list(item), name if kind == "E" else None
        if ob is not None and kind == "C":
            self.surface = json.loads(ob[COS_KEY])["surface"] if COS_KEY in ob else None
        so = bpy.data.objects.get(self.surface or "")
        if ob is None or so is None:
            raise ValueError("an edge is missing")
        self.S, self.loops = face_of(so)
        if kind == "E":
            self.curve = edge_curve(self.S, item[2])
            self.uv = None
            c = self.curve
        else:
            self.curve = None
            self.uv = np.array(json.loads(ob[COS_KEY])["uv"], dtype=np.float64)
            self.P = np.array(_sc().surface_eval(self.S, [tuple(q) for q in self.uv])[0])
            c = world(ob)
        a, b = c[1][c[0]], c[1][-c[0] - 1]
        kn = [x for x in sorted(set(float(x) for x in c[1])) if a < x < b]
        self.knots = np.array([a, *kn, b], dtype=np.float64)
        if kind == "C":                                 # its parameter is the place in the (u, v) line; spans by the 3D curve
            s = self.lengths(self.P)
            P = [tuple(_sc().curve_eval(c, float(x), 0)[0]) for x in self.knots]
            self.knots = np.maximum.accumulate(np.array([0.0, *(self.closest([p])[0][0] for p in P[1:-1]), len(self.P) - 1.0]))
            self.length = float(s[-1])
        else:
            self.length = float(self.lengths(self.points(self.even(64)))[-1])

    @staticmethod
    def lengths(P):
        return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])

    def even(self, per_span):
        """Parameters, per_span steps in every span."""
        t = [np.linspace(a, b, per_span + 1)[:-1] for a, b in zip(self.knots, self.knots[1:]) if b > a]
        return np.concatenate([*t, self.knots[-1:]])

    def by_length(self, step):
        """Parameters at equal arc lengths, at most `step` apart."""
        t = self.even(64)
        s = self.lengths(self.points(t))
        # (the distance is a single precision option: 10 mm in metres is 0.0099999998, which must not make 100 mm 11 steps)
        n = min(max(1, math.ceil(s[-1] / max(step, 1e-300) - 1e-6)), 5000)
        return np.interp(np.linspace(0.0, s[-1], n + 1), s, t)

    def at(self, t):
        """(u, v) at the parameters t."""
        t = np.asarray(t, dtype=np.float64)
        if self.uv is not None:
            i = np.arange(len(self.uv))
            return np.stack([np.interp(t, i, self.uv[:, 0]), np.interp(t, i, self.uv[:, 1])], axis=1)
        du, dv, ku, kv = self.S[:4]
        e = self.item[2]
        k, d = (ku, du) if e[0] == "U" else (kv, dv)
        fixed = np.full(len(t), k[d] if e[1] == "0" else k[-d - 1])
        return np.stack([fixed, t] if e[0] == "U" else [t, fixed], axis=1)

    def eval(self, t):
        P, N = _sc().surface_eval(self.S, [tuple(map(float, q)) for q in self.at(t)])
        return np.array(P, dtype=np.float64), _unit(N)

    def points(self, t):
        return self.eval(t)[0]

    def closest(self, P):
        """(parameters, points) of the closest points on the edge."""
        if self.curve is not None:
            r = _sc().curve_closest_many(self.curve, [tuple(map(float, p)) for p in P])
            return np.array([x[0] for x in r]), np.array([x[1] for x in r])
        A, D = self.P[:-1], np.diff(self.P, axis=0)
        L = np.maximum((D * D).sum(1), 1e-300)
        ts, out = [], []
        for p in np.asarray(P, dtype=np.float64):
            f = np.clip(((p - A) * D).sum(1) / L, 0.0, 1.0)
            Q = A + f[:, None] * D
            i = int(np.argmin(((p - Q) ** 2).sum(1)))
            ts.append(i + f[i])
            out.append(Q[i])
        return np.array(ts), np.array(out)

    def end(self, k):
        """(point, unit direction out of the edge, direction into the surface or None) at the start (0) or the end (1)."""
        from .diagnose import inside
        t = float(self.knots[-1 if k else 0])
        h = 1e-4 * (self.knots[-1] - self.knots[0])
        p, q = self.points([t, t + (-h if k else h)])
        uv = self.at([t])[0]
        D = _sc().surface_derivs(self.S, float(uv[0]), float(uv[1]), 1)
        out = _unit(p - q)
        side = None
        if self.uv is None:
            e = self.item[2]
            side = np.array(D[1][0] if e[0] == "U" else D[0][1], dtype=np.float64) * (1.0 if e[1] == "0" else -1.0)
        elif self.loops:                                # a trimmed edge: the side that is left of the trim
            m = 0.5 * (self.knots[0] + self.knots[-1])
            a, b = self.at([m, m + h])
            w = np.array([-(b - a)[1], (b - a)[0]])
            w *= 1e-3 * min(np.ptp(self.S[2]), np.ptp(self.S[3])) / max(float(np.linalg.norm(w)), 1e-300)
            l, r = inside(self.loops, [a + w, a - w])
            if l != r:
                a, b = self.at([t, t + (-h if k else h)])
                w = (b - a) * (-1.0 if k else 1.0)
                w = np.array([-w[1], w[0]]) * (1.0 if l else -1.0)
                side = np.array(D[1][0]) * w[0] + np.array(D[0][1]) * w[1]
        if side is not None:
            side = _unit(side - out * float(side @ out))
        return p, out, side


def _joined(a, b, gap):
    """Whether two edges of one set follow each other: an end in common and their surfaces on the same side (the edges facing
    them across the joint have theirs on the other one)."""
    for i in (0, 1):
        for j in (0, 1):
            p, _o, s = a.end(i)
            q, _o2, t = b.end(j)
            if np.linalg.norm(p - q) <= gap and (a.surface == b.surface or s is None or t is None or float(s @ t) > 0.0):
                return True
    return False


def edge_sets(edges, gap):
    """The picked edges as connected sets, in pick order; two picks are always a set each."""
    if len(edges) <= 2:
        return [[e] for e in edges]
    sets = []
    for e in edges:
        hit = [s for s in sets if any(_joined(e, x, gap) for x in s)]
        new = [x for s in hit for x in s] + [e]
        at = min((sets.index(s) for s in hit), default=len(sets))
        sets = [s for s in sets if s not in hit]
        sets.insert(at, new)
    return sets


def chained(context, edges, gap, angle):
    """Chain Select: the edges and those that go on from them, tangent and on the same side, over the visible surfaces."""
    from . import is_surface
    from .edges import EDGES
    from .surfedit import COS_KEY
    have = {tuple(e.item) for e in edges}
    pool = []
    for o in context.visible_objects:
        items = [("E", o.name, e) for e in EDGES] if is_surface(o) else [("C", o.name)] if COS_KEY in o else []
        for it in items:
            if it not in have:
                try:
                    x = Edge(it)
                except ValueError:
                    continue
                if x.length > gap:
                    pool.append((x, x.end(0), x.end(1)))
    c = math.cos(math.radians(angle))
    out, todo = list(edges), list(edges)
    while todo:
        e = todo.pop()
        if e.length <= gap:
            continue
        for p, d, s in (e.end(0), e.end(1)):
            for row in list(pool):
                for q, f, t in row[1:]:
                    if np.linalg.norm(p - q) <= gap and float(d @ -f) >= c and s is not None and t is not None and float(s @ t) > 0.0:
                        pool.remove(row)
                        out.append(row[0])
                        todo.append(row[0])
                        break
    return out


def deviations(first, second, per_span=20, step=None):
    """Rows (point, normal, closest point on the second set, angle in degrees, edge number) along the first set."""
    rows = []
    for m, e in enumerate(first):
        t = e.by_length(step) if step else e.even(per_span)
        P, N = e.eval(t)
        best = None
        for f in second:
            tq, Q = f.closest(P)
            _q, M = f.eval(tq)
            d = np.linalg.norm(Q - P, axis=1)
            # beyond an end of this edge: its closest point is the end, and the way there runs along the edge
            lost = np.zeros(len(P), dtype=bool)
            for k in (0, 1):
                end, out, _s = f.end(k)
                lost |= (np.linalg.norm(Q - end, axis=1) <= 1e-9 * f.length) & ((P - end) @ out > 1e-3 * f.length)
            ang = np.degrees(np.arctan2(np.linalg.norm(np.cross(N, M), axis=1), np.abs((N * M).sum(1))))
            d = np.where(lost, np.inf, d)
            if best is None:
                best = [d, Q, ang]
            else:
                nearer = d < best[0]
                best = [np.where(nearer, d, best[0]), np.where(nearer[:, None], Q, best[1]), np.where(nearer, ang, best[2])]
        rows += [(P[i], N[i], best[1][i], float(best[2][i]), m) for i in range(len(P)) if np.isfinite(best[0][i])]
    return rows


def rows_of(context, live):
    """The rows of deviations() of a live locator, or why it could not be measured (str)."""
    from .diagnose import _mm
    o = live["opts"]
    try:
        first, second = ([Edge(e) for e in s] for s in live["sets"])
    except (ValueError, KeyError) as e:
        return str(e)
    return deviations(first, second, o.get("per_span", 20), o["step"] * 1000.0 / _mm(context.scene) if o.get("step") else None)


def angular_data(context, live):
    """The locator's data and its summary (diagnose.measured), or why it could not be measured."""
    from .diagnose import COMB, _mm, _r
    o = live["opts"]
    try:
        first, second = ([Edge(e) for e in s] for s in live["sets"])
    except (ValueError, KeyError) as e:
        return str(e)
    mm = _mm(context.scene)
    rows = deviations(first, second, o.get("per_span", 20), o["step"] * 1000.0 / mm if o.get("step") else None)
    if not rows:
        return "the two edge sets do not lie beside each other"
    P, N, Q = (np.array([r[i] for r in rows]) for i in range(3))
    ang, part = np.array([r[3] for r in rows]), [r[4] for r in rows]
    tol = float(context.scene.surfcore_tol_angle)
    hi, lo = int(np.argmax(ang)), int(np.argmin(ang))
    good = ang[hi] <= tol
    mid = len(rows) // 2
    data = {"pts": [_r(P[mid])], "label": "", "seg_color": list(COMB), "segs": [], "marks": [],
            "dots": [[_r(P[mid]), list(GREEN if good else YELLOW)]], "tags": [[_r(P[mid]), "T"]]}
    if o.get("comb", True):
        # Auto Scale: the longest tooth a tenth of the checked length (a set within the tolerance stays small)
        k = 0.1 * sum(e.length for e in first) / max(float(ang[hi]), tol, 1e-9) if o.get("auto", True) else o.get("scale", 1.0) / mm
        tips = P + N * (ang * k)[:, None]
        data["segs"] = [[_r(p), _r(t)] for p, t in zip(P, tips)]
        data["segs"] += [[_r(a), _r(b)] for a, b, i, j in zip(tips, tips[1:], part, part[1:]) if i == j]
    elif o.get("edge_labels", True):                    # (Alias hides them while the comb is shown)
        for i, c in ((lo, BLUE), (hi, RED)):
            data["dots"].append([_r(P[i]), list(c)])
            data["tags"].append([_r(P[i]), "T"])
    if o.get("max_labels", True) and not good:          # (Alias: only where the tolerance is exceeded)
        data["marks"].append([_r(P[hi]), _r(Q[hi])])
        data["tags"].append([_r(P[hi]), f"max {ang[hi]:.4f} deg"])
    data["value"] = {"max": float(ang[hi]), "min": float(ang[lo]), "mean": float(ang.mean()), "points": len(rows)}
    data["summary"] = f"max {ang[hi]:.4f} deg, min {ang[lo]:.4f} deg, {len(rows)} points, " + \
        (f"tangent within {tol:g} deg" if good else f"not tangent ({tol:g} deg)")
    data["live"] = live
    return data, data["summary"]


class SURFCORE_OT_angular_deviation(bpy.types.Operator):
    """Angular Deviation (Alias: Locators > Deviation): the angle between the surfaces along two connected edge sets, also
    where there is a gap between them"""
    bl_idname = "surfcore.angular_deviation"
    bl_label = "Angular Deviation"
    bl_options = {'REGISTER', 'UNDO'}
    spacing: EnumProperty(name="Check Spacing By", default="SPAN", items=[
        ("LENGTH", "Arc Length", "Points at equal distances along the edges"), ("SPAN", "# Per Span", "A number of points in every span")])
    distance: FloatProperty(name="Distance Between Checks", default=0.01, min=1e-7, unit='LENGTH', precision=3, description="Alias: 10 mm")
    per_span: IntProperty(name="Number Per Span", default=20, min=1, max=1000, description="Alias: 20")
    max_labels: BoolProperty(name="Show Max. Labels", default=True, description="The largest angle, where it exceeds the tolerance")
    edge_labels: BoolProperty(name="Show Edge Labels", default=True,
                              description="A red T at the largest and a blue T at the smallest angle (hidden while the comb is shown)")
    comb: BoolProperty(name="Show Comb", default=True)
    chain_select: BoolProperty(name="Chain Select", default=False, description="The edges that go on tangent from the picked ones count too")
    auto_scale: BoolProperty(name="Auto Scale", default=True, description="The comb in proportion to the edges' length")
    comb_scale: FloatProperty(name="Comb Scale", default=1.0, min=0.0001, soft_max=100.0, description="Auto Scale off: millimetres per degree")
    sc_sets: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # the picked edges, for the options window

    def draw(self, context):
        L = self.layout
        L.row().prop(self, "spacing", expand=True)
        L.prop(self, "distance" if self.spacing == "LENGTH" else "per_span")
        L.prop(self, "max_labels")
        r = L.row()
        r.enabled = not self.comb
        r.prop(self, "edge_labels")
        L.prop(self, "comb")
        L.prop(self, "chain_select")
        if self.comb:
            L.prop(self, "auto_scale")
            r = L.row()
            r.enabled = not self.auto_scale
            r.prop(self, "comb_scale")

    def execute(self, context):
        from .diagnose import make_deviation
        from .edges import edge_key, picked, set_picked
        from .importing import chain_tolerances
        from .prompts import _picked_inputs
        from .surfedit import COS_KEY
        from .surftools import _pick_order
        from .units import mm_per_unit
        if self.sc_sets:
            items = json.loads(self.sc_sets)
        else:
            items = [(o.name, ["C", o.name]) for o in _picked_inputs(context) if COS_KEY in o]
            items += [(edge_key(e), ["E", *e]) for e in picked(context.scene) if e[0] in bpy.data.objects]
            order = {n: i for i, n in enumerate(_pick_order)}
            items = [it for _k, it in sorted(items, key=lambda x: order.get(x[0], -1))]
            self.sc_sets = json.dumps(items)
        if len(items) < 2:
            self.report({'INFO'}, "Angular Deviation: pick two connected edge sets (Pick > Edge, or curves on surface)")
            return {'CANCELLED'}
        gap, angle = chain_tolerances(context.scene)
        try:
            edges = [Edge(e) for e in items]
            sets = edge_sets(edges, gap)
            if len(sets) == 2 and self.chain_select:
                sets = [chained(context, s, gap, angle or context.scene.surfcore_tol_angle) for s in sets]
        except ValueError as e:
            self.report({'WARNING'}, f"Angular Deviation: {e}")
            return {'CANCELLED'}
        if len(sets) != 2:
            self.report({'WARNING'}, f"Angular Deviation: the picked edges are {len(sets)} connected set(s), it takes two")
            return {'CANCELLED'}
        mm = mm_per_unit(context.scene)
        live = {"tool": "ANG", "inputs": sorted({n for s in sets for e in s for n in (e.item[1], e.surface)}),
                "sets": [[e.item for e in s] for s in sets],
                "opts": {"per_span": self.per_span, "step": self.distance * mm / 1000.0 if self.spacing == "LENGTH" else None,
                         "max_labels": self.max_labels, "edge_labels": self.edge_labels, "comb": self.comb, "auto": self.auto_scale,
                         "scale": self.comb_scale}}
        ob, summary = make_deviation(context, "angular_deviation", live)
        if ob is None:
            self.report({'WARNING'}, f"Angular Deviation: {summary}")
            return {'CANCELLED'}
        set_picked(context.scene, [])                   # ready for the next two sets (Alias: Next)
        self.report({'INFO'}, f"Angular Deviation: {summary}")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_angular_deviation,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
