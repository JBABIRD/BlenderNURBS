# SPDX-License-Identifier: GPL-3.0-or-later
"""Ball Corner as Alias 2027.1 builds it (Surfaces palette; alias_check/BALL_CORNER_2027.md).

Input: three transitional surfaces that meet in a corner (fillets: two of them run along the primary
surface, the third one between the two walls) and the primary (4th) surface. The result is ONE four-sided
surface, degree 5 x 5, tangent (G1) to the third fillet, the two fillets and the primary surface; the two
fillets and the primary are trimmed at its edges (Alias: Trim Primary on).

Edges (measured in Alias, test: three 10 mm fillets in a 90-degree box corner):
- top: the third fillet's end edge (Alias rebuilds it as its degree-5 arc; Surfcore takes the edge itself);
- the 4th edge (bottom) on the primary: from the point B1 on the first fillet's contact line to B2 on the
  second's, each at ratio x r from the corner (Start / End Edge Ratio, 0.7, locked: the same), r the
  fillet's radius; tangent to the contact lines at both ends;
- the sides: curves on the two fillets from the top edge's ends (on the walls' contact lines) down to B1 /
  B2. At B they head toward the top end's foot on the primary, at the top they run straight across the
  fillet (along the section).
Alias' side curves lie on the fillet; unrolled on it (x along, s across) a cubic with these end tangents
matches them within 0.02 mm (Alias' exact rule not found: the tangent lengths below are fitted to two
cases). The 4th edge's CVs are Alias' (fitted, within 0.05 mm on both cases). The surface: the Square
through the four edges, its inner CVs solved for G1 along all four sides at once (multiblend._solve),
spans added along the sides (V: 1 span across, as Alias) until the tangent angle is within 0.1 degree.
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty

EDGES = ("U0", "U1", "V0", "V1")
OPPOSITE = {"U0": "U1", "U1": "U0", "V0": "V1", "V1": "V0"}
SIDE_A, SIDE_B = 0.78, 0.4          # unrolled side cubic: arm at B / hypot(d, h), arm at the top / section length
BOT_ARM, BOT_IN, BOT_OUT = 0.3259, 0.3491, 0.0363   # 4th edge CVs (Alias, in units of the setbacks)


def _dom(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def _edge_uv(S, e, t):
    """uv on edge e of S at the fraction t along it."""
    (u0, u1), (v0, v1) = _dom(S)
    if e in ("U0", "U1"):
        return (u0 if e == "U0" else u1, v0 + (v1 - v0) * t)
    return (u0 + (u1 - u0) * t, v0 if e == "V0" else v1)


def _pts(sc, S, uvs):
    return np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uvs])[0])


def _nrm(sc, S, uv):
    return np.array(sc.surface_eval(S, [tuple(map(float, uv))])[1][0])


def _size(sc, S):
    p = np.array(S[6])
    return float(np.linalg.norm(p.max(axis=0) - p.min(axis=0))) or 1.0


def contact_edge(sc, F, P, tol):
    """The edge of F that lies on P with F tangent to P there (a fillet's contact line), or None."""
    best = None
    for e in EDGES:
        q = _pts(sc, F, [_edge_uv(F, e, t) for t in np.linspace(0.05, 0.95, 7)])
        d = []
        for k, p in enumerate(q):
            u, v, dist = sc.surface_closest(P, tuple(map(float, p)))
            d.append(dist)
        if max(d) > tol:
            continue
        uv = _edge_uv(F, e, 0.5)
        u, v, _d = sc.surface_closest(P, tuple(map(float, _pts(sc, F, [uv])[0])))
        c = abs(float(np.dot(_nrm(sc, F, uv), _nrm(sc, P, (u, v)))))
        if c > math.cos(math.radians(2.0)) and (best is None or max(d) < best[1]):
            best = (e, max(d))
    return best[0] if best else None


def _closest_dist(sc, S, p):
    return sc.surface_closest(S, tuple(map(float, p)))[2]


def _top_edge(sc, F3, Fa, Fb, tol):
    """The edge of the third fillet whose ends lie on the two other fillets; (edge, reversed) so that the
    curve runs from Fa to Fb."""
    best = None
    for e in EDGES:
        a, b = _pts(sc, F3, [_edge_uv(F3, e, 0.0), _edge_uv(F3, e, 1.0)])
        for rev, (pa, pb) in ((False, (a, b)), (True, (b, a))):
            err = _closest_dist(sc, Fa, pa) + _closest_dist(sc, Fb, pb)
            if best is None or err < best[0]:
                best = (err, e, rev)
    if best[0] > 2 * tol:
        raise ValueError("the three transitional surfaces do not meet in a corner (the third one's end must lie "
                         "on the other two)")
    return best[1], best[2]


class _Side:
    """One of the two fillets along the primary: its contact edge, the along / across parameters."""

    def __init__(self, sc, F, eP):
        self.sc, self.F, self.eP = sc, F, eP
        (u0, u1), (v0, v1) = _dom(F)
        self.along_u = eP in ("V0", "V1")         # V0/V1 edges run along u
        if self.along_u:
            self.al = (u0, u1)
            self.cP = v0 if eP == "V0" else v1
            self.cW = v1 if eP == "V0" else v0
        else:
            self.al = (v0, v1)
            self.cP = u0 if eP == "U0" else u1
            self.cW = u1 if eP == "U0" else u0

    def uv(self, a, c):
        return (a, c) if self.along_u else (c, a)

    def ac(self, uv):
        return (uv[0], uv[1]) if self.along_u else (uv[1], uv[0])

    def at(self, a, c):
        return _pts(self.sc, self.F, [self.uv(a, c)])[0]

    def along_table(self, a0, sign, n=400):
        """(arc length, parameter) along the contact edge from a0 in direction sign."""
        end = self.al[1] if sign > 0 else self.al[0]
        ts = np.linspace(a0, end, n)
        p = _pts(self.sc, self.F, [self.uv(t, self.cP) for t in ts])
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        return s, ts

    def across_table(self, a, n=200):
        ts = np.linspace(self.cP, self.cW, n)
        p = _pts(self.sc, self.F, [self.uv(a, t) for t in ts])
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        return s, ts

    def radius(self, a):
        p0, p1, p2 = self.at(a, self.cP), self.at(a, 0.5 * (self.cP + self.cW)), self.at(a, self.cW)
        x, y, z = np.linalg.norm(p1 - p0), np.linalg.norm(p2 - p1), np.linalg.norm(p2 - p0)
        area = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0))
        return x * y * z / (4.0 * area) if area > 1e-12 else 0.5 * z


def _bezier(P, ts):
    n = len(P) - 1
    return sum(math.comb(n, i) * ((1 - ts) ** (n - i) * ts ** i)[:, None] * P[i] for i in range(n + 1))


def side_curve(sc, side, P, A, other_A, ratio, n=61):
    """The side edge on one fillet: (uv polyline on the fillet, 3D points, B, its uv, contact tangent toward
    the corner, setback d)."""
    uA = sc.surface_closest(side.F, tuple(map(float, A)))
    aA = side.ac((uA[0], uA[1]))[0]
    C = side.at(aA, side.cP)
    r = side.radius(aA)
    d = ratio * r
    # away from the corner: the direction along the fillet that leads away from the other top end
    eps = 1e-3 * (side.al[1] - side.al[0])
    sgn = 1.0
    if np.linalg.norm(side.at(min(aA + eps, side.al[1]), side.cP) - other_A) < np.linalg.norm(
            side.at(max(aA - eps, side.al[0]), side.cP) - other_A):
        sgn = -1.0
    s_al, t_al = side.along_table(aA, sgn)
    if s_al[-1] < d:
        raise ValueError("the fillet's contact line ends before the 4th edge's start (Edge Ratio too large)")
    aB = float(np.interp(d, s_al, t_al))
    B = side.at(aB, side.cP)
    s_ac, t_ac = side.across_table(aA)
    Ls = s_ac[-1]
    foot = np.array(sc.surface_eval(P, [sc.surface_closest(P, tuple(map(float, A)))[:2]])[0][0])
    h = float(np.linalg.norm(foot - C)) or r
    # the unrolled cubic: x along (0 at the top end's station, -d at B), s across (0 on the contact line)
    t0 = np.array([d, h]) / math.hypot(d, h)
    Q = np.array([[-d, 0.0], [-d, 0.0] + SIDE_A * math.hypot(d, h) * t0, [0.0, Ls - SIDE_B * Ls], [0.0, Ls]])
    xs = _bezier(Q, np.linspace(0.0, 1.0, n))
    uv = [side.uv(float(np.interp(-x, s_al, t_al)), float(np.interp(s, s_ac, t_ac))) for x, s in xs]
    xm, sm = xs[len(xs) // 2]                      # inside the piece cut away: between the curve and the station
    away = side.uv(float(np.interp(-0.5 * xm, s_al, t_al)), float(np.interp(sm, s_ac, t_ac)))
    uv = uv[::-1]                                  # from the top end down to B
    pts = _pts(sc, side.F, uv)
    toward = side.at(aB - sgn * eps, side.cP) - B  # along the contact line toward the corner
    return uv, pts, B, away, toward / np.linalg.norm(toward), d, C, foot


def bottom_curve(sc, P, Ba, ta, da, Bb, tb, db, n=61):
    """The 4th edge on the primary from Ba to Bb (degree 5, Alias' CVs), projected onto P: (uv, points)."""
    # corner K: where the two contact tangent lines come closest
    M = np.array([[ta @ ta, -ta @ tb], [ta @ tb, -tb @ tb]])
    rhs = np.array([(Bb - Ba) @ ta, (Bb - Ba) @ tb])
    try:
        lam, mu = np.linalg.solve(M, rhs)
    except np.linalg.LinAlgError:
        lam, mu = da, db
    K = 0.5 * (Ba + lam * ta + Bb + mu * tb)
    cv = np.array([Ba, Ba + BOT_ARM * lam * ta, K - BOT_IN * lam * ta - BOT_OUT * mu * tb,
                   K - BOT_OUT * lam * ta - BOT_IN * mu * tb, Bb + BOT_ARM * mu * tb, Bb])
    q = _bezier(cv, np.linspace(0.0, 1.0, n))
    uv = [sc.surface_closest(P, tuple(map(float, p)))[:2] for p in q]
    away = tuple(map(float, sc.surface_closest(P, tuple(map(float, 0.5 * (q[len(q) // 2] + K))))[:2]))
    return [tuple(map(float, x)) for x in uv], _pts(sc, P, uv), away


def _fit(sc, pts, tol, max_spans):
    """Degree-5 curve through the points (ends kept) with the fewest uniform spans within tol."""
    pts = [tuple(map(float, p)) for p in pts]
    for spans in range(1, max_spans + 1):
        c = sc.curve_fit(pts, 5, spans)
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(c, p)[1]) - p)) for p in pts)
        if dev <= tol:
            break
    return c, spans, dev


def _transpose(S):
    du, dv, ku, kv, nu, nv, pts, w = S
    idx = [i * nv + j for j in range(nv) for i in range(nu)]
    return (dv, du, list(kv), list(ku), nv, nu, [pts[k] for k in idx], None if w is None else [w[k] for k in idx])


def _reverse(S, d):
    du, dv, ku, kv, nu, nv, pts, w = S
    if d == "u":
        idx = [i * nv + j for i in reversed(range(nu)) for j in range(nv)]
        ku = [ku[0] + ku[-1] - k for k in reversed(ku)]
    else:
        idx = [i * nv + j for i in range(nu) for j in reversed(range(nv))]
        kv = [kv[0] + kv[-1] - k for k in reversed(kv)]
    return (du, dv, list(ku), list(kv), nu, nv, [pts[k] for k in idx], None if w is None else [w[k] for k in idx])


def _edge_of(sc, S, pts):
    """The natural edge of S closest to the points."""
    best = None
    for e in EDGES:
        q = _pts(sc, S, [_edge_uv(S, e, t) for t in np.linspace(0, 1, 9)])
        err = max(min(np.linalg.norm(q - p, axis=1)) for p in pts[::max(1, len(pts) // 9)])
        if best is None or err < best[0]:
            best = (err, e)
    return best[1]


def _angles(sc, S, masters, sides, n=41, skip=0.05):
    from .multiblend import side_angles
    return side_angles(sc, S, [(m, None) for m in masters], sides, n, skip)


def ball_corner(sc, T, P, start_ratio=0.7, end_ratio=0.7, tol_deg=0.1, max_spans=10):
    """T: the three transitional surfaces (SurfT, pick order), P: the primary. Returns a dict: surface, the
    uv polylines of the cuts on the two fillets and the primary, which fillet is which, spans, angles."""
    from .multiblend import _solve
    size = max(_size(sc, S) for S in list(T) + [P])
    tol = 1e-4 * size
    edges = [contact_edge(sc, F, P, 1e-3 * size) for F in T]
    touch = [k for k in range(3) if edges[k]]
    if len(touch) != 2:
        raise ValueError("the primary surface must have 2 of its boundaries overlapping the boundaries of 2 "
                         "different transitional surfaces (two fillets along it, one between the walls)")
    ia, ib = touch
    i3 = 3 - ia - ib
    Fa, Fb, F3 = T[ia], T[ib], T[i3]
    e3, rev = _top_edge(sc, F3, Fa, Fb, 1e-3 * size)
    A_a, A_b = _pts(sc, F3, [_edge_uv(F3, e3, 1.0 if rev else 0.0), _edge_uv(F3, e3, 0.0 if rev else 1.0)])
    sa, sb = _Side(sc, Fa, edges[ia]), _Side(sc, Fb, edges[ib])
    uva, pa, Ba, awa, ta, da, Ca, foota = side_curve(sc, sa, P, A_a, A_b, start_ratio)
    uvb, pb, Bb, awb, tb, db, Cb, footb = side_curve(sc, sb, P, A_b, A_a, end_ratio)
    uvp, pp, awp = bottom_curve(sc, P, Ba, ta, da, Bb, tb, db)
    from .edges import edge_curve
    top = edge_curve(F3, e3)
    best = None
    for spans in range(1, max_spans + 1):
        ca = sc.curve_fit([tuple(map(float, p)) for p in pa], 5, spans)
        cb = sc.curve_fit([tuple(map(float, p)) for p in pb], 5, spans)
        cp, _sp, _dev = _fit(sc, pp, tol, 4)
        Q, gap = sc.surface_square([top, cb, cp, ca], 3)
        for d in ("u", "v"):
            if (Q[0] if d == "u" else Q[1]) < 5:
                Q, _dv = sc.surface_change_degree(Q, d, 5)
        # orientation as Alias: U0 the top edge, V0 the first fillet's side
        e = _edge_of(sc, Q, _pts(sc, F3, [_edge_uv(F3, e3, t) for t in np.linspace(0, 1, 9)]))
        if e in ("V0", "V1"):
            Q = _transpose(Q)
            e = "U0" if e == "V0" else "U1"
        if e == "U1":
            Q = _reverse(Q, "u")
        if _edge_of(sc, Q, pa) != "V0":
            Q = _reverse(Q, "v")
        masters, sides = [F3, Fa, P, Fb], ["U0", "V0", "U1", "V1"]
        R = _solve(sc, Q, [(m, None) for m in masters], sides)
        worst, corner = _angles(sc, R, masters, sides)
        dev = max(max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(map(float, p)))[1]) - p)) for p in q)
                  for c, q in ((ca, pa), (cb, pb)))
        best = (R, spans, max(worst), corner, gap, dev)
        if max(worst) <= tol_deg and dev <= tol:
            break
    R, spans, worst, corner, gap, dev = best
    return {"surface": R, "spans": spans, "angle": worst, "corner_angle": corner, "gap": gap, "dev": dev,
            "order": (ia, ib, i3), "cuts": (uva, uvb, _extend_out(sc, P, uvp, Ba, Bb, Ca, Cb, foota, footb, da, db)),
            "setbacks": (da, db), "away": (awa, awb, awp)}


def _extend_out(sc, P, uvp, Ba, Bb, Ca, Cb, foota, footb, da, db):
    """The 4th edge's uv polyline with a short piece at each end leading out of the primary's kept region
    (toward the fillet), so that the cut crosses the contact-line trim instead of running along it."""
    out = []
    for B, C, foot, d in ((Ba, Ca, foota, da), (Bb, Cb, footb, db)):
        v = foot - C
        v = v / (np.linalg.norm(v) or 1.0)
        out.append(tuple(map(float, sc.surface_closest(P, tuple(map(float, B + 0.2 * d * v)))[:2])))
    return [out[0]] + list(uvp) + [out[1]]


def compute_build(sc, surfs, spec):
    """History (surftools._compute, tool BALLCORNER): (surface, note, None, contacts)."""
    names = spec["surfaces"]
    res = ball_corner(sc, surfs[:3], surfs[3], spec.get("start_ratio", 0.7), spec.get("end_ratio", 0.7),
                      max_spans=spec.get("max_spans", 10))
    ia, ib, _i3 = res["order"]
    uva, uvb, uvp = res["cuts"]
    awa, awb, awp = res["away"]
    contacts = None
    if spec.get("trim", True):
        contacts = {names[ia]: uva, names[ib]: uvb, names[3]: uvp,
                    "_away_uv": {names[ia]: awa, names[ib]: awb, names[3]: awp}}
    return res["surface"], _note(res), None, contacts


def _note(res):
    return (f"{res['spans']} span(s) along the sides, tangent within {res['angle']:.3g} deg"
            + (f" (corners {res['corner_angle']:.2g} deg)" if res["corner_angle"] > 0.5 else ""))


class SURFCORE_OT_ball_corner(bpy.types.Operator):
    """Ball Corner (Alias): one four-sided surface in the corner where three transitional surfaces (fillets)
    meet, its 4th edge on the primary surface, tangent to all four; the two fillets along the primary and the
    primary are trimmed. Pick the three fillets, then the primary surface"""
    bl_idname = "surfcore.ball_corner"
    bl_label = "Ball Corner"
    bl_options = {'REGISTER', 'UNDO'}

    lock: BoolProperty(name="Lock 4th Edge Ratios", default=True,
                       description="End Edge Ratio follows Start Edge Ratio (Alias default)")
    start_ratio: FloatProperty(name="Start Edge Ratio", default=0.7, min=0.05, max=5.0,
                               description="Where the 4th edge starts on the first fillet's contact line: this "
                                           "times the fillet's radius from the corner (Alias: 0.7)")
    end_ratio: FloatProperty(name="End Edge Ratio", default=0.7, min=0.05, max=5.0,
                             description="The same on the second fillet")
    max_spans: IntProperty(name="Max. New Spans", default=10, min=1, max=30,
                           description="Spans along the sides are added until the surface is tangent within 0.1 deg")
    trim: BoolProperty(name="Trim Primary", default=True,
                       description="Trim the primary and the two fillets at the new surface's edges (Alias: on)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "lock")
        lay.prop(self, "start_ratio")
        row = lay.row()
        row.enabled = not self.lock
        row.prop(self, "end_ratio")
        lay.prop(self, "max_spans")
        lay.prop(self, "trim")

    def execute(self, context):
        from . import create_cage, rebuild_display, remember_selection, sc
        from .surftools import BUILD_KEY, _input_surfaces, record_retrim, retrim_inputs, surface_world
        context.view_layer.update()
        ss = _input_surfaces(context)
        if len(ss) != 4:
            self.report({'INFO'}, "Ball Corner: pick the three transitional surfaces (fillets), then the primary surface")
            return {'CANCELLED'}
        end = self.start_ratio if self.lock else self.end_ratio
        spec = {"tool": "BALLCORNER", "curves": [], "surfaces": [o.name for o in ss], "start_ratio": self.start_ratio,
                "end_ratio": end, "max_spans": self.max_spans, "trim": self.trim}
        try:
            S, note, _loops, contacts = compute_build(sc, [surface_world(o.name) for o in ss], spec)
        except (ValueError, ZeroDivisionError, RuntimeError) as e:
            self.report({'WARNING'}, f"Ball Corner: {e}")
            return {'CANCELLED'}
        ob = create_cage("ball_corner", S, list(ss[3].users_collection))
        ob[BUILD_KEY] = json.dumps(spec)
        ob["sc_report"] = note
        rebuild_display(ob)
        if contacts:
            record_retrim(ob, [bpy.data.objects[n] for n in contacts if not n.startswith("_")])
            retrim_inputs(ob, json.loads(ob[BUILD_KEY])["retrim"], contacts)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Ball Corner: {note}")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_ball_corner,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
