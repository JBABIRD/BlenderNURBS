# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Object Editor, after Alias 2027's help (NOT compared with Alias).

Alias' tool clip: "Allows you to reshape curves and surfaces by dragging handles attached to the object." The help page
names the options (Initial boundary constraints: Free / Position / Position and tangent; Create History), control points
added with Shift + middle button and removed with Shift + right button, edges clicked to cycle Free / Position / Tangent /
Curvature, a manipulator per control point (move it, slide it along its tangent, turn and scale the tangent, snap it to an
axis, type values) and the influence buttons (U+ / U- and V+ / V-, curves -Influence / +Influence): "at an edge or curve
end, a control point can affect at most 2 CVs in each direction. In the interior, the limit is the object's degree + 1".

It does not say how the CVs are solved for. Surfcore's own rule (minimum change, as Fowler and Bartels' direct
manipulation of B-splines): every control point asks for its place on the object (and, when its tangent is held, for its
first derivatives there); these are linear in the CVs (rational objects: with their weights kept). The CVs a control point
may move are those whose basis function or its first derivative is not zero at the point (degree + 1 inside, 2 at an edge,
as the help's limits), cut to the influence count (the ones whose Greville abscissae lie nearest), less those an edge
constraint holds. Of all moves of these CVs that meet every request, the one with the smallest sum of squared CV moves is
taken (least squares when no move meets them all: the residual is reported, as the help's "impossible to reshape"). All
other CVs stay where they are, so the shape away from the control points does not change at all.

Edge constraints (surfaces: each edge; curves: each end) hold rows of CVs as they were before the edit: Position the edge
row, Tangent two rows, Curvature three (a neighbour that met the edge with that continuity before still does; continuity
with a neighbour that moves is not built). Initial boundary constraints set every edge at the start (Free; Position;
Position and tangent = Tangent).

A control point here: its place (u, v) on the object as 0 .. 1 of the parameter range, how far it was moved (Move, scene
units), its tangent slide (along the unit tangent; surfaces: along the u direction), its tangent (curves: the new direction
of the derivative; surfaces: the new normal of the tangent plane, both derivatives turned with it; zero: as it was), the
tangent scale and the influence counts (0: the most). Control points are kept in Control Points (JSON); the fields below it
change the one numbered Control Point (a number one higher than there are adds one).
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty

from . import rigrecord

ENDS = [("FREE", "Free", "Endpoints or edges can move"),
        ("POSITION", "Position", "Endpoints or edges stay in place"),
        ("TANGENT", "Position and tangent", "Endpoints or edges and the first row of CVs stay in place")]
EDGE_STATES = [("INITIAL", "Initial", "As Initial boundary constraints"), ("FREE", "Free", ""), ("POSITION", "Position", ""),
               ("TANGENT", "Tangent", ""), ("CURVATURE", "Curvature", "")]
LEVEL = {"FREE": 0, "POSITION": 1, "TANGENT": 2, "CURVATURE": 3}
EDGES = ("u0", "u1", "v0", "v1")                     # surfaces: the edges at u start / end, v start / end; curves: u0, u1


# --------------------------------------------------------------------------- the solve (plain numpy, no Blender)

def _basis(knots, deg, t, der):
    from .combinefit import basis
    return basis(knots, deg, [t], der)[0]


def _domain(knots, deg):
    return float(knots[deg]), float(knots[len(knots) - deg - 1])


def param(knots, deg, s):
    """The knot parameter at s (0 .. 1 of the range)."""
    a, b = _domain(knots, deg)
    return a + (b - a) * min(max(float(s), 0.0), 1.0)


def _greville(knots, deg, n):
    k = np.asarray(knots, dtype=float)
    return np.array([k[i + 1:i + deg + 1].mean() if deg else k[i] for i in range(n)])


def _rows_1d(knots, deg, n, t):
    """(N, N') of the n basis functions at t."""
    return _basis(knots, deg, t, 0)[:n], _basis(knots, deg, t, 1)[:n]


def curve_rows(T, s):
    """(R, R'): the rows that give the curve's point and first derivative at s from its CVs (weights kept)."""
    deg, knots, P, w = T
    n = len(P)
    N, D = _rows_1d(knots, deg, n, param(knots, deg, s))
    w = np.ones(n) if w is None else np.asarray(w, dtype=float)
    B, Bd = N * w, D * w
    W, Wd = B.sum(), Bd.sum()
    return B / W, (Bd * W - B * Wd) / (W * W)


def surface_rows(T, u, v):
    """(R, Ru, Rv): rows over the nu * nv CVs (u-major) that give the point and the two first derivatives at (u, v)."""
    du, dv, ku, kv, nu, nv, P, w = T
    Nu, Du = _rows_1d(ku, du, nu, param(ku, du, u))
    Nv, Dv = _rows_1d(kv, dv, nv, param(kv, dv, v))
    w = np.ones(nu * nv) if w is None else np.asarray(w, dtype=float)
    B, Bu, Bv = np.outer(Nu, Nv).ravel() * w, np.outer(Du, Nv).ravel() * w, np.outer(Nu, Dv).ravel() * w
    W, Wu, Wv = B.sum(), Bu.sum(), Bv.sum()
    return B / W, (Bu * W - B * Wu) / (W * W), (Bv * W - B * Wv) / (W * W)


def candidates(knots, deg, n, t, count=0):
    """The CVs (indices along one direction) a control point at t may move: basis or its derivative not zero there (degree
    + 1 inside, 2 at an end), the `count` nearest by Greville abscissa (0: all)."""
    N, D = _rows_1d(knots, deg, n, t)
    idx = [i for i in range(n) if abs(N[i]) > 1e-12 or abs(D[i]) > 1e-12]
    if count and count < len(idx):
        g = _greville(knots, deg, n)
        idx = sorted(sorted(idx, key=lambda i: (abs(g[i] - t), i))[:count])
    return idx


def most_influence(T, kind, s, direction=0):
    """How many CVs a control point at s can move in a direction (the help's limits: 2 at an edge, degree + 1 inside)."""
    if kind == "C":
        deg, knots, P, _w = T
        return len(candidates(knots, deg, len(P), param(knots, deg, s)))
    du, dv, ku, kv, nu, nv = T[:6]
    d, k, n = (du, ku, nu) if direction == 0 else (dv, kv, nv)
    return len(candidates(k, d, n, param(k, d, s)))


def held(kind, T, edges):
    """The CV indices the edge constraints hold. edges: {"u0": level, ...} (0 free .. 3 curvature)."""
    out = set()
    if kind == "C":
        n = len(T[2])
        for e, ends in (("u0", lambda L: range(min(L, n))), ("u1", lambda L: range(max(n - L, 0), n))):
            out.update(ends(int(edges.get(e, 0))))
        return out
    nu, nv = T[4], T[5]
    for e, L in edges.items():
        L = int(L)
        if e == "u0":
            out.update(i * nv + j for i in range(min(L, nu)) for j in range(nv))
        elif e == "u1":
            out.update(i * nv + j for i in range(max(nu - L, 0), nu) for j in range(nv))
        elif e == "v0":
            out.update(i * nv + j for i in range(nu) for j in range(min(L, nv)))
        elif e == "v1":
            out.update(i * nv + j for i in range(nu) for j in range(max(nv - L, 0), nv))
    return out


def _unit(a):
    a = np.asarray(a, dtype=float)
    n = float(np.linalg.norm(a))
    return a / n if n > 1e-300 else a


def turn(v, a, b):
    """v turned by the rotation that takes the unit vector a to the unit vector b (about a x b)."""
    a, b = _unit(a), _unit(b)
    ax = np.cross(a, b)
    s, c = float(np.linalg.norm(ax)), float(a @ b)
    if s < 1e-12:
        return v.copy() if c > 0 else v - 2 * a * (a @ v)
    ax /= s
    ang = math.atan2(s, c)
    return v * math.cos(ang) + np.cross(ax, v) * math.sin(ang) + ax * (ax @ v) * (1 - math.cos(ang))


def requests(kind, T, point):
    """The rows and the wanted values of one control point: [(row, value (3,))]; and the CV indices it may move."""
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    move = np.asarray(point.get("move", (0, 0, 0)), dtype=float)
    tangent = point.get("tangent")
    tangent = None if tangent is None or float(np.linalg.norm(tangent)) < 1e-12 else np.asarray(tangent, dtype=float)
    scale = float(point.get("scale", 1.0))
    hold = bool(point.get("hold_tangent")) or tangent is not None or abs(scale - 1.0) > 1e-12
    infl = point.get("influence", (0, 0))
    if kind == "C":
        deg, knots = T[0], T[1]
        R, Rd = curve_rows(T, point["u"])
        d0 = Rd @ P
        tgt = R @ P + move + float(point.get("slide", 0.0)) * _unit(d0)
        out = [(R, tgt)]
        if hold:
            out.append((Rd, scale * float(np.linalg.norm(d0)) * (_unit(tangent) if tangent is not None else _unit(d0))))
        free = candidates(knots, deg, len(P), param(knots, deg, point["u"]), int(infl[0]))
        return out, free
    du, dv, ku, kv, nu, nv = T[:6]
    R, Ru, Rv = surface_rows(T, point["u"], point["v"])
    su, sv = Ru @ P, Rv @ P
    tgt = R @ P + move + float(point.get("slide", 0.0)) * _unit(su)
    out = [(R, tgt)]
    if hold:
        n0 = _unit(np.cross(su, sv))
        n1 = _unit(tangent) if tangent is not None else n0
        out += [(Ru, scale * turn(su, n0, n1)), (Rv, scale * turn(sv, n0, n1))]
    cu = candidates(ku, du, nu, param(ku, du, point["u"]), int(infl[0]))
    cv = candidates(kv, dv, nv, param(kv, dv, point["v"]), int(infl[1] if len(infl) > 1 else 0))
    return out, [i * nv + j for i in cu for j in cv]


def solve(kind, T, points, edges):
    """The CVs after the control points: (P (n, 3), residual (largest miss of a request), CVs moved). Minimum change:
    among the moves of the free CVs that meet every request, the one with the smallest sum of squared moves."""
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    if not points:
        return P.copy(), 0.0, 0
    rows, vals, free = [], [], set()
    for pt in points:
        req, f = requests(kind, T, pt)
        rows += [r for r, _v in req]
        vals += [v for _r, v in req]
        free.update(f)
    free = sorted(free - held(kind, T, edges))
    A = np.array(rows)
    b = np.array(vals) - A @ P                                  # what each request still wants
    out = P.copy()
    if free:
        dP, *_ = np.linalg.lstsq(A[:, free], b, rcond=None)      # min-norm solution (least squares if over-determined)
        out[free] += dP
    miss = float(np.abs(A @ out - np.array(vals)).max())
    return out, miss, len(free)


# --------------------------------------------------------------------------- the operator

def parse_points(text):
    """The control points of the Control Points text (JSON list of dicts); ValueError."""
    if not text.strip():
        return []
    try:
        pts = json.loads(text)
    except ValueError:
        raise ValueError("Control Points is not a JSON list") from None
    if not isinstance(pts, list) or not all(isinstance(p, dict) and "u" in p for p in pts):
        raise ValueError("Control Points: a list of {\"u\": .., \"v\": .., \"move\": [x, y, z], ...}")
    return pts


def _kind(ob):
    from . import is_surface
    from .curves import is_sc_curve
    return "S" if is_surface(ob) else "C" if is_sc_curve(ob) else None


def edge_levels(op, kind):
    init = {"FREE": 0, "POSITION": 1, "TANGENT": 2}[op.endpoints]
    names = EDGES if kind == "S" else EDGES[:2]
    return {e: init if getattr(op, "edge_" + e) == "INITIAL" else LEVEL[getattr(op, "edge_" + e)] for e in names}


class SURFCORE_OT_object_editor(bpy.types.Operator):
    """Object Editor (Alias: Object Edit): reshape curves and surfaces by dragging handles attached to the object"""
    bl_idname = "surfcore.object_editor"
    bl_label = "Object Editor"
    bl_options = {'REGISTER', 'UNDO'}

    endpoints: EnumProperty(name="Initial boundary constraints", items=ENDS, default="FREE",
                            description="Whether the ends or edges stay fixed when the tool starts (Alias' default: Free)")
    create_history: BoolProperty(name="Create History", default=False,
                                 description="Saves construction history for later editing (Query Edit opens the control points again)")
    control_points: StringProperty(name="Control Points", default="", options={'SKIP_SAVE'},
                                   description="The control points (JSON): u, v (0 .. 1 of the parameter range), move [x, y, z], "
                                               "slide, tangent [x, y, z] (curves: direction; surfaces: normal), scale, "
                                               "influence [U, V] (0: the most). Shift + middle button on the object adds one")
    point: IntProperty(name="Control Point", default=0, min=0, options={'SKIP_SAVE'},
                       description="The control point the values below change (1 = the first; one more than there are: a new one; 0: none)")
    u: FloatProperty(name="U", default=0.5, min=0.0, max=1.0, options={'SKIP_SAVE'},
                     description="Where the control point lies on the object (0 .. 1 of the parameter range): the parameter handle")
    v: FloatProperty(name="V", default=0.5, min=0.0, max=1.0, options={'SKIP_SAVE'})
    move: FloatVectorProperty(name="Move", default=(0.0, 0.0, 0.0), size=3, subtype='TRANSLATION', unit='LENGTH', options={'SKIP_SAVE'},
                              description="How far the control point is dragged in space")
    slide: FloatProperty(name="Tangent Slide", default=0.0, unit='LENGTH', options={'SKIP_SAVE'},
                         description="Moves the point along its tangent line (surfaces: along the U direction)")
    hold_tangent: BoolProperty(name="Hold Tangent", default=False, options={'SKIP_SAVE'},
                               description="The tangent at the control point stays as it is (on by itself when it is turned or scaled)")
    tangent: FloatVectorProperty(name="Tangent", default=(0.0, 0.0, 0.0), size=3, options={'SKIP_SAVE'},
                                 description="The tangent's new direction (surfaces: the tangent plane's new normal); 0 0 0: as it was")
    tangent_scale: FloatProperty(name="Tangent Scale", default=1.0, min=1e-3, soft_max=10.0, options={'SKIP_SAVE'},
                                 description="Scales the tangent")
    influence_u: IntProperty(name="Influence U", default=0, min=0, max=10, options={'SKIP_SAVE'},
                             description="How many CVs the point controls in U (curves: -Influence / +Influence); 0: the most "
                                         "(2 at an edge, degree + 1 inside)")
    influence_v: IntProperty(name="Influence V", default=0, min=0, max=10, options={'SKIP_SAVE'})
    edge_u0: EnumProperty(name="Edge U Start", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'},
                          description="Clicking an edge cycles Free, Position, Tangent and Curvature (curves: the start)")
    edge_u1: EnumProperty(name="Edge U End", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'},
                          description="(curves: the end)")
    edge_v0: EnumProperty(name="Edge V Start", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'})
    edge_v1: EnumProperty(name="Edge V End", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'})
    sc_again: rigrecord.again_property()                # Query Edit: the object opened again
    META_KEEP = ("control_points", "point", "u", "v", "move", "slide", "hold_tangent", "tangent", "tangent_scale",
                 "influence_u", "influence_v", "edge_u0", "edge_u1", "edge_v0", "edge_v1")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "endpoints")
        col.prop(self, "create_history")
        col.separator()
        col.prop(self, "control_points")
        col.prop(self, "point")
        sub = col.column()
        sub.enabled = self.point > 0
        for n in ("u", "v", "move", "slide", "hold_tangent", "tangent", "tangent_scale", "influence_u", "influence_v"):
            sub.prop(self, n)
        col.separator()
        for n in ("edge_u0", "edge_u1", "edge_v0", "edge_v1"):
            col.prop(self, n)

    def point_values(self, context):
        """The numbered control point as the fields give it (move and slide in scene units)."""
        return {"u": self.u, "v": self.v, "move": list(self.move), "slide": self.slide, "hold_tangent": self.hold_tangent,
                "tangent": list(self.tangent), "scale": self.tangent_scale, "influence": [self.influence_u, self.influence_v]}

    def execute(self, context):
        from .latticerig import _tuple_of, _write_tuple
        try:
            pts = parse_points(self.control_points)
            if self.sc_again:
                obs, bases, _shared = rigrecord.load(self.sc_again)
                rigrecord.picks(obs)
                ob, base = obs[0], bases[0]
            else:
                from .prompts import _picked_inputs
                obs = [o for o in _picked_inputs(context) if _kind(o)]
                if not obs:
                    self.report({'INFO'}, "Object Editor: click the curve or surface")
                    return {'CANCELLED'}
                ob = obs[-1]
                base = _tuple_of(ob)
        except ValueError as e:
            self.report({'WARNING'}, f"Object Editor: {e}")
            return {'CANCELLED'}
        kind = base[0]
        T = tuple(base[1])
        if 0 < self.point <= len(pts) + 1:
            vals = self.point_values(context)
            if self.point == len(pts) + 1:
                pts.append(vals)
            else:
                pts[self.point - 1].update(vals)
            self.control_points = json.dumps(pts)
        edges = edge_levels(self, kind)
        P, miss, nfree = solve(kind, T, pts, edges)
        _write_tuple(ob, kind, T, P)
        if self.create_history:
            rigrecord.write(self, "surfcore.object_editor", [ob], [base], {})
        else:
            rigrecord.drop(ob)
        if self.options.is_invoke or self.options.is_repeat or self.sc_again:     # Alias: the control points' handles in the view
            from . import objeditman
            objeditman.setup(ob.name, kind, base, pts, edges, self.point)
            objeditman.start_later()
        from .units import mm_per_unit
        far = miss * mm_per_unit(context.scene)
        if far > 1e-6:
            self.report({'WARNING'}, f"Object Editor: {ob.name}: the control points miss by {far:.4g} mm: too many constraints; "
                                     "remove constraints or add spans or degree to free CVs")
        else:
            self.report({'INFO'}, f"Object Editor: {ob.name}, {len(pts)} control point(s), {nfree} CV(s) free")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_object_editor,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
