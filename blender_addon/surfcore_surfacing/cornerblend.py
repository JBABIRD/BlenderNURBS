# SPDX-License-Identifier: GPL-3.0-or-later
"""Corner Blend as Alias 2027.1 builds it (Surfaces palette; alias_check/CORNER_BLEND_2027.md).

Input: three blend surfaces that run into each other in a corner (fillets, trimmed or not) and the base surface
two of them run along. The result is one four-sided surface, tangent (G1) or curvature continuous (G2) to all
four, with its 4th edge on the base; the blends are trimmed at its edges. It shares Ball Corner's construction
(ballcorner.ball_corner) with Corner Blend's own edge curves, all measured in Alias:

- the 4th edge starts 7/15 of the reference length (the third blend's radius when the tops are level) from the
  corner of the two contact lines; Alias shows that point as Side A / Side B Param;
- sides: a cubic in the plane of the top edge's end, its foot on the base and the point on the base, its CVs
  SIDE_HELPER of the way to the foot (a circle's 0.5523), projected onto the blend (four curves, within 0.0005 x the
  radius of Alias');
- top edge with the tops at different heights: unrolled cubic, flat ends, arms TOP_ARMS (within 0.02 mm);
- inner CVs (cornernet.blend_net): Alias' rule, exact, with U Blend, V Blend and Align Base Edge;
- on a curved base the sides' feet lie where the third blend's direction meets the base and the top edge starts along
  the blends' lines on the walls (0.05 mm); where the 4th edge starts is then 0.6 mm off on the part compared;
- 4th edge Freeform: cubic along the contact lines, arms setback / (1.017 + 0.684 x Form Factor) (four values);
  Fillet: an arc of the Base Radius at Form Factor 1, arms setback / (1.309 + 0.502 x Form Factor) (two values);
- Base Blend Control Shape (Alias 2027 help: the Freeform Curve Blend's parameters): the arms are Side A / B Shape
  times a circular arc's handle over the 4th edge's chord (blendedit.ffcurve_cvs). The same rule with the Form Factor
  gives 0.586 / 0.739 / 0.485 / 0.414 for the four measured arms 0.588 / 0.735 / 0.484 / 0.419, so corners that are not
  square take its dependence on the angle.

Four blend surfaces (compared in Alias 2027.1): four_blend.
"""

import json
import re

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

SIDE_HELPER = (4.0 / 3.0 * (2.0 ** 0.5 - 1.0),)
TOP_ARMS = (0.3657, 0.3657)
SETBACK = 7.0 / 15.0
U_BLEND, V_BLEND = 0.5, 0.7         # Alias' defaults
SKEW = 0.0785                       # arms with unequal setbacks: the shorter side's grows, the longer's shrinks


def base_arms(form_factor=1.0, fillet=False, shape=None):
    """The 4th edge's arms as fractions of the two setbacks a, b; th: the angle it turns through (a square corner:
    90 degrees). shape: Base Blend Control Shape, (Side A Shape, Side B Shape)."""
    k = 1.0 / (1.309 + 0.502 * form_factor) if fillet else 1.0 / (1.017 + 0.684 * form_factor)

    def rule(th):                               # Freeform Curve Blend with a Form Factor
        w = np.cos(0.5 * th) / max(form_factor, 1e-9)
        return 2 * w / (2 * w + 1)

    def arms(a, b, th=0.5 * np.pi):
        if shape is not None:
            chord = float(np.sqrt(max(a * a + b * b + 2 * a * b * np.cos(th), 1e-300)))
            h = chord / (3.0 * np.cos(0.25 * th) ** 2)
            return min(0.98, shape[0] * h / max(a, 1e-12)), min(0.98, shape[1] * h / max(b, 1e-12))
        r = (b / a) ** SKEW if a > 1e-12 and b > 1e-12 else 1.0
        f = k if fillet else k * rule(th) / rule(0.5 * np.pi)
        return min(0.98, f * r), min(0.98, f / r)
    return arms


def _rules(form_factor=1.0, fillet=False, shape=None, middle=1.0, net=None):
    """middle: Middle Edge Shape, on the arms of the edge across from the base (the top edge). net: U / V Blend and
    Align Base Edge (cornernet.blend_net)."""
    return {"side": SIDE_HELPER, "top": tuple(min(0.49, middle * a) for a in TOP_ARMS),
            "base": base_arms(form_factor, fillet, shape), "net": net}


def _contacts(sc, T, P):
    """The two blends along the base (pick order) as ballcorner._Side, and the corner K of their contact lines."""
    from .ballcorner import _Side, _edge_cross, _size, contact_edge
    size = max(_size(sc, S) for S in list(T) + [P])
    edges = [contact_edge(sc, F, P, 1e-3 * size) for F in T]
    touch = [k for k in range(3) if edges[k]]
    if len(touch) != 2:
        raise ValueError("two of the three blend surfaces must run along the base surface, tangent to it (the third "
                         "one between the walls)")
    ia, ib = touch
    K, kd = _edge_cross(sc, T[ia], edges[ia], T[ib], edges[ib])
    if kd > 1e-2 * size:
        raise ValueError("the two blends' lines on the base surface do not meet in a corner")
    return _Side(sc, T[ia], edges[ia]), _Side(sc, T[ib], edges[ib]), K


def _param_distance(side, K, t):
    """Distance along the contact line from the corner K to the fraction t of the line."""
    lo, hi = side.al
    a, aK = lo + (hi - lo) * t, side.station(K)
    s, ts = side.along_table(aK, 1.0 if a >= aK else -1.0)
    return float(np.interp(abs(a - aK), np.abs(ts - aK), s))


def _param_at(side, K, d):
    """The fraction of the contact line at the distance d from K, away from the corner (the longer side)."""
    lo, hi = side.al
    aK = side.station(K)
    sgn = 1.0 if hi - aK >= aK - lo else -1.0
    s, ts = side.along_table(aK, sgn)
    return (float(np.interp(d, s, ts)) - lo) / (hi - lo)


def corner_blend(sc, T, P, spec):
    """The result of ballcorner.ball_corner with Corner Blend's rules and the options in spec, plus the Side A / B
    Params used ("params")."""
    from .ballcorner import _ref_length, _size, _top_ends, ball_corner
    sa, sb, K = _contacts(sc, T, P)
    F3 = next(F for F in T if F is not sa.F and F is not sb.F)
    tol = 1e-3 * max(_size(sc, S) for S in list(T) + [P])
    _e, A_a, A_b, _on = _top_ends(sc, F3, sa.F, sb.F, sa, sb, tol)
    L = _ref_length(sc, F3, A_a, A_b) or sa.radius(sa.station(A_a))
    if not L > 1e-6 * tol:
        raise ValueError("the blends come together in a point at the corner, there is no edge between them to start from")
    fillet = spec.get("base_curve") == "FILLET"
    if fillet:                                              # an arc of the Base Radius tangent to both lines
        ta, tb = sa._contact(sa.station(K))[1], sb._contact(sb.station(K))[1]
        if ta @ (A_b - K) > 0:
            ta = -ta                                        # away from the corner along each line
        if tb @ (A_a - K) > 0:
            tb = -tb
        th = np.arccos(np.clip(ta @ tb, -1.0, 1.0))
        da = db = float(spec.get("base_radius", 0.0)) / np.tan(0.5 * th)
        if da <= 0:
            raise ValueError("Base Radius must be larger than 0")
    else:
        da = _param_distance(sa, K, spec["side_a"]) if spec.get("side_a") else SETBACK * L
        db = _param_distance(sb, K, spec["side_b"]) if spec.get("side_b") else SETBACK * L
    res = ball_corner(sc, T, P, da / L, db / L, ref=L, tol_deg=spec.get("tol_deg", 0.1), max_spans=spec.get("max_spans", 10),
                      continuity=spec.get("continuity", "TANGENT"), explicit=spec.get("explicit"),
                      rules=_rules(spec.get("form_factor", 1.0), fillet, None if fillet else spec.get("base_shape"),
                                   spec.get("middle_shape", 1.0),
                                   {"u": spec.get("u_blend", U_BLEND), "v": spec.get("v_blend", V_BLEND),
                                    # (history of corners built before these options: always on the base)
                                    "align": bool(spec.get("align_base", "u_blend" not in spec))}))
    res["params"] = (_param_at(sa, K, da), _param_at(sb, K, db))
    if spec.get("planarize"):
        from .ballcorner import _angles
        ia, ib, i3 = res["order"]
        res["surface"] = planarize_u_hull(res["surface"])
        angles, _corner = _angles(sc, res["surface"], [T[i3], T[ia], P, T[ib]], ["U0", "V0", "U1", "V1"])
        res["angle"] = max(angles)
    return res


def planarize_u_hull(S):
    """Alias' Planarize U Hull (alias_check/CORNER_BLEND_2027.md): every row of CVs from the top edge (U0) to the base
    is laid into the plane through its first two CVs and its last one. The CVs slide along the hull toward the nearer
    side's neighbouring row, from the sides inward, so the surface stays tangent at the sides."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.array(pts, dtype=np.float64).reshape(nu, nv, 3)
    half = nv // 2
    for j in list(range(1, half)) + list(range(nv - 2, half - 1, -1)):
        beside = j - 1 if j < half else j + 1
        a = P[0, j].copy()
        n = np.cross(P[1, j] - a, P[-1, j] - a)
        for i in range(2, nu - 1):
            d = P[i, j] - P[i, beside]
            den = float(d @ n)
            if abs(den) > 1e-9 * float(np.linalg.norm(d)) * float(np.linalg.norm(n)):
                P[i, j] = P[i, j] - d * (float((P[i, j] - a) @ n) / den)
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, p)) for p in P.reshape(-1, 3)], w)


# --------------------------------------------------------------------------- four blend surfaces

LONG = {"u": ("V0", "V1"), "v": ("U0", "U1")}           # the long edges of a blend running along u / v
FOUR_GAP = 1e-3                                         # how near (x size) neighbouring blends' edges must pass


def four_ring(sc, F):
    """How four intersecting blends go round: [(index, direction it runs along, long edge toward the blend before,
    long edge toward the next)] and the four corners (corner k between the k-th and the next), or None. Two
    neighbouring blends touch the same face, so there their long natural edges cross."""
    from itertools import permutations, product

    from .ballcorner import EDGES, _edge_cross, _size
    size = max(_size(sc, S) for S in F)
    X = {}
    for i in range(4):
        for j in range(i + 1, 4):
            for a in EDGES:
                for b in EDGES:
                    p, d = _edge_cross(sc, F[i], a, F[j], b)
                    X[i, a, j, b] = X[j, b, i, a] = (p, d)
    best = None
    for rest in permutations((1, 2, 3)):
        if rest[0] > rest[2]:                           # the other way round: the same ring
            continue
        ring = (0, *rest)
        for picks in product([(d, s) for d in "uv" for s in (0, 1)], repeat=4):
            edges = [(LONG[d][s], LONG[d][1 - s]) for d, s in picks]         # (toward the one before, toward the next)
            X4 = [X[ring[k], edges[k][1], ring[(k + 1) % 4], edges[(k + 1) % 4][0]] for k in range(4)]
            if max(x[1] for x in X4) > FOUR_GAP * size:
                continue
            P = [x[0] for x in X4]
            sides = [float(np.linalg.norm(P[k] - P[k - 1])) for k in range(4)]
            if min(sides) < 10 * FOUR_GAP * size:       # two corners in one: no four-sided opening
                continue
            if best is None or sum(sides) < best[0]:
                best = (sum(sides), [(ring[k], picks[k][0], *edges[k]) for k in range(4)], P)
    return None if best is None else best[1:]


def _edge_dir(sc, S, e, p):
    """Unit direction of S's natural edge e at its point nearest to p."""
    from .ballcorner import _edge_uv
    ts = np.linspace(0.0, 1.0, 101)
    for _r in range(4):
        P = np.array(sc.surface_eval(S, [_edge_uv(S, e, float(t)) for t in ts])[0], dtype=np.float64)
        j = int(np.argmin(np.linalg.norm(P - p, axis=1)))
        ts = np.linspace(ts[max(j - 1, 0)], ts[min(j + 1, len(ts) - 1)], 21)
    d = P[-1] - P[0]
    return d / (np.linalg.norm(d) or 1.0)


def _along(sc, S, p, d, uv, passes=20):
    """(uv, point) where the line through p in the direction d meets S, from the start uv (Newton)."""
    lo, hi = (S[2][S[0]], S[3][S[1]]), (S[2][-S[0] - 1], S[3][-S[1] - 1])
    u, v = uv
    size = float(np.linalg.norm(np.ptp(np.array(S[6], dtype=np.float64), axis=0))) or 1.0
    for _k in range(passes):
        D = sc.surface_derivs(S, float(u), float(v), 1)
        q = np.array(D[0][0], dtype=np.float64)
        J = np.stack([np.array(D[1][0]), np.array(D[0][1]), -d], axis=1)
        x = np.linalg.lstsq(J, p - q, rcond=None)[0]
        u, v = min(max(u + x[0], lo[0]), hi[0]), min(max(v + x[1], lo[1]), hi[1])
        if float(np.linalg.norm(J[:, :2] @ x[:2])) < 1e-9 * size:
            break
    return (float(u), float(v)), np.array(sc.surface_eval(S, [(float(u), float(v))])[0][0], dtype=np.float64)


def four_edge(sc, F, ea, a, b, ta, tb, up, far, shape=1.0, n=61):
    """The edge on the blend F from a (on its long edge ea) to b (on the other one), measured in Alias
    (alias_check/CORNER_BLEND_2027.md): a cubic in the plane square to up, heading along the neighbouring blends'
    edges (ta, tb: both pointing into the edge), both arms shape x chord / (3 cos^2(turn / 4)) as the Freeform Curve
    Blend's, projected onto F along up. far: a point on the side that is cut away. (uv polyline, points, a uv in the
    piece cut away)."""
    from .ballcorner import _Side, _bezier

    def flat(x):
        x = x - float(x @ up) * up
        return x / (np.linalg.norm(x) or 1.0)
    t0, t1 = flat(ta), flat(tb)
    c = b - a
    chord = float(np.linalg.norm(c - float(c @ up) * up))
    turn = float(np.arccos(np.clip(-t0 @ t1, -1.0, 1.0)))
    arm = max(shape, 0.0) * chord / (3.0 * np.cos(turn / 4.0) ** 2)
    uv, pts = [], []
    at = tuple(sc.surface_closest(F, tuple(map(float, a)))[:2])
    for q in _bezier(np.array([a, a + arm * t0, b + arm * t1, b]), np.linspace(0.0, 1.0, n)):
        at, p = _along(sc, F, q, up, at)
        uv.append(at)
        pts.append(p)
    s = _Side(sc, F, ea)
    mid = 0.5 * (a + b)
    am = s.station(pts[n // 2])
    end = max(s.al, key=lambda t: float((s.at(t, s.cP) - mid) @ (far - mid)))
    return uv, np.array(pts), tuple(map(float, s.uv(0.5 * (am + end), 0.5 * (s.cP + s.cW))))


def four_blend(sc, F, spec, ring=None):
    """One four-sided surface where four blends run into each other, tangent (G1) or curvature continuous (G2) to all
    four (Alias' Corner Blend with four surfaces). Its corners are where the natural long edges of neighbouring
    blends cross; its edges run on the blends between them and go on smoothly from the neighbours' long edges
    (four_edge), shaped by Edge Shape 1 .. 4 (the order of F). Returns surface, cuts [(index, uv, uv in the piece cut away)], spans, angle, curvature."""
    from .ballcorner import _angles, _edge_of, _fit, _fit_tangent, _reverse, _size, _transpose
    from .cornernet import across_blend, blend_net
    from .multiblend import _solve_g2, side_curvatures
    ring = ring or four_ring(sc, F)
    if ring is None:
        raise ValueError("the four blend surfaces do not run into each other around a four-sided opening (their "
                         "natural long edges must cross, each blend's with the next)")
    order, P = ring
    size = max(_size(sc, S) for S in F)
    tol = 1e-4 * size
    shapes = spec.get("edge_shapes") or [1.0] * 4
    centre = np.mean(P, axis=0)
    cuts, pts = [], []
    nrm = []                                            # the faces' normals at the corners, one way round
    for k, p in enumerate(P):
        u, v, _d = sc.surface_closest(F[order[k][0]], tuple(map(float, p)))
        m = np.array(sc.surface_eval(F[order[k][0]], [(u, v)])[1][0], dtype=np.float64)
        nrm.append(m if not nrm or float(m @ nrm[0]) >= 0 else -m)
    up = np.sum(nrm, axis=0)
    up /= np.linalg.norm(up) or 1.0

    def into(i, e, p, q):
        """The direction of blend i's long edge e at the corner p, into the opening's edge from p to q."""
        d = _edge_dir(sc, F[i], e, p)
        return d if float(d @ (q - p)) >= 0 else -d
    for k, (i, _d, ea, _eb) in enumerate(order):
        a, b = P[k - 1], P[k]                           # toward the blend before, toward the next
        far = 0.5 * (P[(k + 1) % 4] + P[(k + 2) % 4])   # the opposite side: the end there goes
        before, after = order[k - 1], order[(k + 1) % 4]
        ta, tb = into(before[0], before[3], a, b), into(after[0], after[2], b, a)
        uv, q, away = four_edge(sc, F[i], ea, a, b, ta, tb, up, far, float(shapes[i]))
        cuts.append((i, uv, away))
        pts.append(q)
    masters = [(F[i], None) for i, _uv, _a in cuts]
    explicit = spec.get("explicit")
    g2 = spec.get("continuity") == "CURVATURE"
    need = [_fit(sc, q, tol, spec.get("max_spans", 10))[1] for q in pts]
    best = None
    for spans in (range(1, 2) if explicit else range(1, spec.get("max_spans", 10) + 1)):
        cs = [_fit_tangent(q, 5, max(n, spans), 4 * q[1] - 3 * q[0] - q[2], 4 * q[-2] - 3 * q[-1] - q[-3])
              for q, n in zip(pts, need)]               # their end tangents kept: both blends' planes meet there
        Q, gap = sc.surface_square(cs, 3)
        for d in ("u", "v"):
            if (Q[0] if d == "u" else Q[1]) < 5:
                Q, _dv = sc.surface_change_degree(Q, d, 5)
        if _edge_of(sc, Q, pts[0]) in ("V0", "V1"):     # U0 on the first blend, V0 on the one before it
            Q = _transpose(Q)
        if _edge_of(sc, Q, pts[0]) == "U1":
            Q = _reverse(Q, "u")
        if _edge_of(sc, Q, pts[3]) != "V0":
            Q = _reverse(Q, "v")
        sides = ["U0", "V1", "U1", "V0"]
        if explicit:
            dg, pv, ns, np_ = (int(x) for x in explicit)
            if (Q[0], Q[1], Q[4], Q[5]) != (dg, pv, dg + ns, pv + np_):
                Q = sc.surface_rebuild(Q, dg, pv, ns, np_)
        S = blend_net(sc, Q, [(e, across_blend(sc, F[o[0]], o[1] == "u")) for e, o in zip(sides, order)],
                      spec.get("u_blend", U_BLEND), spec.get("v_blend", V_BLEND))
        curv = None
        if g2:
            S = _solve_g2(sc, S, masters, sides)
            curv = max(side_curvatures(sc, S, masters, sides))
        worst, _corner = _angles(sc, S, [m for m, _e in masters], sides)
        got = {"surface": S, "spans": spans, "angle": max(worst), "curvature": curv, "gap": gap}
        if best is None or got["angle"] < best["angle"] or (g2 and curv < best["curvature"]):
            best = got
        if max(worst) <= spec.get("tol_deg", 0.1) and (curv is None or curv <= 0.05):
            break
    best.update(cuts=cuts, centre=centre, corners=P)
    return best


def _four_build(sc, surfs, spec):
    """compute_build for four blend surfaces."""
    names = spec["surfaces"]
    res = four_blend(sc, surfs, spec)
    contacts = None
    if spec.get("blend_trim", True):
        contacts = {names[i]: uv for i, uv, _a in res["cuts"]}
        contacts["_away_uv"] = {names[i]: a for i, _uv, a in res["cuts"]}
    S = res["surface"]
    note = (f"four blends, degree {S[0]} x {S[1]}, {S[4] - S[0]} x {S[5] - S[1]} spans, tangent within "
            f"{res['angle']:.3f} degrees")
    if res["curvature"] is not None:
        note += f", curvature within {100 * res['curvature']:.1f} %"
    return S, note, None, contacts


def compute_build(sc, surfs, spec):
    """History (surftools._compute, tool CORNERBLEND): (surface, note, None, contacts)."""
    from .ballcorner import _note
    if spec.get("four"):
        return _four_build(sc, surfs, spec)
    names = spec["surfaces"]
    res = corner_blend(sc, surfs[:3], surfs[3], spec)
    ia, ib, i3 = res["order"]
    uva, uvb, uvp, uvt = res["cuts"]
    awa, awb, awp, awt = res["away"]
    contacts, away = {}, {}
    if spec.get("blend_trim", True):
        contacts.update({names[ia]: uva, names[ib]: uvb})
        away.update({names[ia]: awa, names[ib]: awb})
        if uvt:
            contacts[names[i3]], away[names[i3]] = uvt, awt
    if spec.get("base_trim", True):
        contacts[names[3]], away[names[3]] = uvp, awp
    if contacts:
        contacts["_away_uv"] = away
    note = (f"degree {res['surface'][0]} x {res['surface'][1]}, " + _note(res)
            + "; Side A {:.4f}, Side B {:.4f}".format(*res["params"]))
    return res["surface"], note, None, contacts or None


TRIM_TYPES = [("TRIM", "Trimmed Surface", "Trimmed at the blend's edges (Alias' default)"),
              ("COS", "Curves on Surface", "Curves on surface where the blend's edges lie, nothing trimmed"),
              ("OFF", "Off", "Left as it is")]
BLEND_TRIMS = TRIM_TYPES[:1] + [("CONVERT", "Trim Convert", "The blends become untrimmed, natural surfaces ending at the "
                                 "blend's edges (the trimmed ones are hidden; no history)")] + TRIM_TYPES[1:]


class SURFCORE_OT_corner_blend(bpy.types.Operator):
    """Corner Blend (Alias): one four-sided surface where three blend surfaces run into each other in a corner, its
    4th edge on the base surface, or where four blends run into each other, tangent or curvature continuous to all
    four; the blends are trimmed. Pick the three blend surfaces, then the base surface; or the four blends"""
    bl_idname = "surfcore.corner_blend"
    bl_label = "Corner Blend"
    bl_options = {'REGISTER', 'UNDO'}

    continuity: EnumProperty(name="Continuity Type", default="TANGENT", items=[
        ("TANGENT", "G1 Tangent", "Tangent to the three blends and the base surface (Alias' default)"),
        ("CURVATURE", "G2 Curvature", "Also the curvature across each edge matches the surface it meets")])
    tolerance: FloatProperty(name="Tangent Tolerance", default=0.1, min=0.01, max=5.0,
                             description="Spans are added until the surface is tangent within this many degrees (0.1 "
                                         "gives Alias' single span on three fillets of the same radius)")
    explicit_control: BoolProperty(name="Explicit Control", default=False,
                                   description="Set the degree and spans; no spans are then added for continuity "
                                               "(Alias: off)")
    u_degree: IntProperty(name="U Degree", default=5, min=3, max=9, description="Degree from side to side (Alias: 5)")
    v_degree: IntProperty(name="V Degree", default=5, min=3, max=9,
                          description="Degree from the top edge to the base (Alias: 5)")
    u_spans: IntProperty(name="U Spans", default=1, min=1, max=30, description="Spans from side to side (Alias: 1)")
    v_spans: IntProperty(name="V Spans", default=1, min=1, max=30,
                         description="Spans from the top edge to the base (Alias: 1)")
    base_curve: EnumProperty(name="Base Curve Type", default="FREEFORM", items=[
        ("FREEFORM", "Freeform", "The 4th edge runs between two points on the blends' lines on the base (Alias' "
                                 "default)"),
        ("FILLET", "Fillet", "The 4th edge is an arc of the Base Radius tangent to both lines")])
    base_radius: FloatProperty(name="Base Radius", default=0.01, min=0.0, unit='LENGTH', precision=4,
                               description="Radius of the 4th edge (Base Curve Type Fillet; Alias: 10 mm)")
    form_factor: FloatProperty(name="Form Factor", default=1.0, min=0.1, max=2.0,
                               description="How far the 4th edge reaches into the corner: smaller is sharper, larger "
                                           "flatter (Alias: 1)")
    base_control: EnumProperty(name="Base Blend Control", default="FORM_FACTOR", items=[
        ("FORM_FACTOR", "Form Factor", "The 4th edge's shape set by one value (Alias' default)"),
        ("SHAPE", "Shape", "The 4th edge's shape set at both ends: Side A and Side B Shape")],
        description="How the 4th edge is shaped (Base Curve Type Freeform), as the Freeform Curve Blend's Blend Control")
    lock_shape: BoolProperty(name="Lock Shape Controls", default=True,
                             description="Side A and Side B Shape stay equal (Alias: on)")
    shape_a: FloatProperty(name="Side A Shape", default=1.0, min=0.01, soft_max=3.0,
                           description="Larger: tighter into the corner; smaller: rounder (Alias: 1)")
    shape_b: FloatProperty(name="Side B Shape", default=1.0, min=0.01, soft_max=3.0,
                           description="The same at the other end (Lock Shape Controls off)")
    middle_shape: FloatProperty(name="Middle Edge Shape", default=1.0, min=0.01, max=1.3,
                                description="Shape of the edge across from the base, where the two blends end at "
                                            "different heights (with level blends it is the third blend's end edge and "
                                            "stays; Alias: 1)")
    u_blend: FloatProperty(name="U Blend", default=U_BLEND, min=0.0, max=1.0,
                           description="Where the surface's inside passes from one side's shape to the other's, from "
                                       "side to side (Alias: 0.5; below 0.17 and above 0.83 nothing more changes)")
    v_blend: FloatProperty(name="V Blend", default=V_BLEND, min=0.0, max=1.0,
                           description="The same from the top edge to the base (Alias: 0.7)")
    align_base: BoolProperty(name="Align Base Edge", default=False,
                             description="Lay the 4th edge onto the base surface and make the corner tangent to it. Off "
                                         "(Alias' default): the edge runs straight from line to line, which is the same "
                                         "on a flat base")
    planarize: BoolProperty(name="Planarize U Hull", default=False,
                            description="Lay each row of CVs from the top edge to the base into one plane (three blends; "
                                        "Alias: off)")
    edge_shapes: bpy.props.FloatVectorProperty(name="Edge Shape", size=4, default=(1.0, 1.0, 1.0, 1.0), min=0.01,
                                               max=2.0, description="Four blend surfaces: the shape of the edge on "
                                               "each of them, the newest blend first (Alias: 1)")
    four: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})      # the picks were four blends
    side_a: FloatProperty(name="Side A Param", default=0.0, min=0.0, max=1.0, precision=4,
                          description="Where the 4th edge starts along the first blend's line on the base (0 to 1 from "
                                      "its start; 0: Alias' own position, shown in the status line)")
    side_b: FloatProperty(name="Side B Param", default=0.0, min=0.0, max=1.0, precision=4,
                          description="The same on the second blend")
    base_trim: EnumProperty(name="Base Trim Type", default="TRIM", items=TRIM_TYPES,
                            description="What happens to the base surface. A base that still runs on under the blends "
                                        "gets the 4th edge as a curve on surface (as in Alias)")
    blend_trim: EnumProperty(name="Blend Trim Type", default="TRIM", items=BLEND_TRIMS,
                             description="What happens to the blend surfaces")
    continuity_check: BoolProperty(name="Continuity Check", default=False,
                                   description="Continuity locators along the edges (Alias: off)")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The corner follows its four surfaces (Alias: on)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "continuity")
        lay.prop(self, "explicit_control")
        if self.explicit_control:
            for p in ("u_degree", "v_degree", "u_spans", "v_spans"):
                lay.prop(self, p)
        else:
            lay.prop(self, "tolerance")
        if self.four:
            for i in range(4):
                lay.prop(self, "edge_shapes", index=i, text=f"Edge Shape {i + 1}")
        else:
            lay.prop(self, "base_curve")
            shape = self.base_curve == "FREEFORM" and self.base_control == "SHAPE"
            if self.base_curve == "FILLET":
                lay.prop(self, "base_radius")
            else:
                lay.prop(self, "base_control")
            if shape:
                lay.prop(self, "lock_shape")
                lay.prop(self, "shape_a", text="Shape" if self.lock_shape else "Side A Shape")
                if not self.lock_shape:
                    lay.prop(self, "shape_b")
            else:
                lay.prop(self, "form_factor")
            if self.base_curve == "FREEFORM":
                lay.prop(self, "side_a")
                lay.prop(self, "side_b")
            lay.prop(self, "middle_shape")
            lay.prop(self, "align_base")
            lay.prop(self, "planarize")
        lay.prop(self, "u_blend")
        lay.prop(self, "v_blend")
        for p in (() if self.four else ("base_trim",)) + ("blend_trim", "continuity_check", "create_history"):
            lay.prop(self, p)

    def execute(self, context):
        from . import create_cage, hide_object, rebuild_display, remember_selection, sc
        from .importing import _inside as inside
        from .surfedit import _make_cos, current_loops
        from .surftools import BUILD_KEY, _input_surfaces, record_retrim, retrim_inputs, surface_world
        context.view_layer.update()
        ss = _input_surfaces(context)
        if len(ss) != 4:
            self.report({'INFO'}, "Corner Blend: pick the three blend surfaces, then the base surface (or four blend "
                                  "surfaces)")
            return {'CANCELLED'}
        W = [surface_world(o.name) for o in ss]
        try:
            _contacts(sc, W[:3], W[3])
            self.four = False
        except ValueError as e:                         # the fourth is no base: four blends round an opening?
            if four_ring(sc, W) is None:
                self.report({'WARNING'}, f"Corner Blend: {e}; for four blend surfaces their natural long edges must "
                                         "cross, each blend's with the next")
                return {'CANCELLED'}
            self.four = True
            at = {o.name: n for n, o in enumerate(context.scene.collection.all_objects)}
            ss = sorted(ss, key=lambda o: -at.get(o.name, 0))       # as Alias: the newest blend first, not the picks
            W = [surface_world(o.name) for o in ss]
        spec = {"tool": "CORNERBLEND", "curves": [], "surfaces": [o.name for o in ss], "continuity": self.continuity,
                "tol_deg": self.tolerance, "form_factor": self.form_factor, "base_curve": self.base_curve,
                "base_trim": self.base_trim != "OFF", "blend_trim": self.blend_trim != "OFF"}
        if self.four:
            spec = {k_: spec[k_] for k_ in ("tool", "curves", "surfaces", "continuity", "tol_deg", "blend_trim")}
            spec.update(four=True, edge_shapes=[float(x) for x in self.edge_shapes])
        elif self.base_curve == "FILLET":
            spec["base_radius"] = self.base_radius
        else:
            spec.update(side_a=self.side_a, side_b=self.side_b)
            if self.base_control == "SHAPE":
                spec["base_shape"] = [self.shape_a, self.shape_a if self.lock_shape else self.shape_b]
        if not self.four and abs(self.middle_shape - 1.0) > 1e-9:
            spec["middle_shape"] = self.middle_shape
        if not self.four and self.planarize:
            spec["planarize"] = True
        spec.update(u_blend=self.u_blend, v_blend=self.v_blend)
        if not self.four and self.align_base:
            spec["align_base"] = True
        if self.explicit_control:
            spec["explicit"] = [self.v_degree, self.u_degree, self.v_spans, self.u_spans]
        try:
            S, note, _loops, contacts = compute_build(sc, W, spec)
        except (ValueError, ZeroDivisionError, RuntimeError) as e:
            self.report({'WARNING'}, f"Corner Blend: {e}")
            return {'CANCELLED'}
        ob = create_cage("cornerblend", S, list(ss[3].users_collection))
        contacts = contacts or {}
        away = contacts.pop("_away_uv", {})
        base = None if self.four else ss[3].name
        trims = {n: uv for n, uv in contacts.items()
                 if (self.base_trim if n == base else self.blend_trim) in ("TRIM", "CONVERT")}
        if base in trims:                               # the base runs on under the blends (they did not trim it):
            loops = current_loops(ss[3])                # the 4th edge closes no region; as Alias, a curve on surface
            if any(inside(tuple(contacts[base][e]), loops) for e in (0, -1)):
                del trims[base]
        cos = [n for n in contacts if n not in trims]
        spec["base_trim"], spec["blend_trim"] = base in trims, any(n != base for n in trims)
        ob[BUILD_KEY] = json.dumps(spec)
        ob["sc_report"] = note
        rebuild_display(ob)
        if trims:
            record_retrim(ob, [bpy.data.objects[n] for n in trims])
            retrim_inputs(ob, json.loads(ob[BUILD_KEY])["retrim"], {**trims, "_away_uv": away})
        for n in cos:
            uv = [tuple(map(float, q)) for q in contacts[n]]
            if n == base:
                uv = uv[1:-1]                               # without the trim's run-outs
            _make_cos(context, f"{ob.name}_{n}_cos", sc.surface_eval(surface_world(n), uv)[0], uv, bpy.data.objects[n])
        made = []
        if self.blend_trim == "CONVERT":                # the blends as untrimmed surfaces, the trimmed ones hidden
            from .surfedit import new_surface, trim_convert_surface
            for n in [n for n in trims if n != base]:
                blend = bpy.data.objects[n]
                loops = current_loops(blend)
                new = trim_convert_surface(surface_world(n), loops[0], tol=context.scene.surfcore_tol_position) \
                    if len(loops) == 1 else None
                if new is None:
                    self.report({'WARNING'}, f"Corner Blend: {n} is not four-sided after the trim; it stays trimmed")
                    continue
                made.append(new_surface(context, n + " converted", new[0], blend))
                hide_object(blend)
            note += f"; {len(made)} blend(s) converted"
        if not self.create_history or made:
            del ob[BUILD_KEY]
        if self.continuity_check:
            from .diagnose import continuity_locator
            summary = continuity_locator(context, [ob] + [o for o in ss if not o.hide_get()] + made, "G2" if self.continuity == "CURVATURE" else "G1",
                                         only=ob.name)
            if summary:
                note += f"; continuity: {summary}"
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        from .filletcheck import fold
        folds, off = fold(surface_world(ob.name)), re.search(r"tangent within ([0-9.e+-]+)", note)
        wrong = "the surface folds; " if folds else "not tangent to its inputs; " if off and float(off.group(1).rstrip(".")) > max(1.0, 10.0 * self.tolerance) \
            and " to the base" not in note else ""                  # (Align Base Edge off: meant to be, and said)
        self.report({'WARNING'} if wrong else {'INFO'}, f"Corner Blend: {wrong}{note}" + (f"; {len(cos)} curve(s) on surface" if cos else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_corner_blend,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
