# SPDX-License-Identifier: GPL-3.0-or-later
"""The tangent manipulator of Blend Curve Edit and its maths, after Alias 2027.1 (measured 2026-12-16,
alias_check/BLEND_CURVE_2027.md, "Blend Curve Edit").

The active end blend point shows, at fixed sizes on screen: an arrow along the blend's tangent with a square and a
circle on it, the axis lines of the curve it sits on (U along the curve, the normal across it) and a dotted arc.
- square: the tangent magnitude f (1 = Alias' default length), 1/1280 per pixel dragged right or up;
- circle (G2 or more): the curvature magnitude c (1 = default), 1/1280 per pixel;
- smaller circle behind it (G3, G4): the magnitude t of the curvature's change (1 = default), 1/1280 per pixel;
- arc: the tangent turns to the mouse's direction from the point;
- axis line: the tangent along that axis;
- the point itself: slides along its curve.
A handle is grabbed on its outline and stays active (white): a drag that starts anywhere else goes on with it, Tab types
its value (with the point itself active: its position 0 .. 1 along the curve).
Shift+click picks the other end blend point too (again: unpicks it): the manipulator stays on the first one and its
magnitudes change on both by the same ratio, as Alias. With the arc both tangents turn by the same angle, each from its own curve
(Alias' arc gives no consistent result with two points picked). Shift+click on an end blend point of another blend picks it
as well (MORE_PROP); it changes by the same rule.

The blend with these values: blendstage.py (Relaxed, degree 5, every pair of constraints). Here for Shape Type Tight:
the blend between two G2 ends with these values, exact on Alias' results (1e-5 mm): the second CV
from the end is f times its default distance away, the CV after it and its counterpart at the other end minimise the
Relaxed form again with the second CVs held (GIVEN_TANGENTS), then the CV after the second moves (c - 1) / 4 of the
tangent leg along the tangent. A turned tangent has the default length of its new direction and its third CV is free: no
curvature is held there. Tight with other constraints, other degrees and blends with inner points: f by the continuity rule,
the circle and the third handle are not there (not measured).
"""
import json
import math

import bpy
import gpu
import numpy as np
from bpy.props import StringProperty
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

HANDLE_PROP = "surfcore_blend_handle"        # scene: the active handle "square" / "circle" / "arc" / "point" or ""
BOTH_PROP = "surfcore_blend_edit_both"       # scene: both end blend points are picked (Shift+click)
MORE_PROP = "surfcore_blend_edit_more"       # scene: end blend points picked on other blends, JSON [[blend, "a" / "b"], ..]
PER_PX = 1.0 / 1280.0
SQUARE_PX, CIRCLE_PX, THIRD_PX, ARROW_PX = 149.0, 173.0, 212.0, (248.0, 287.0)      # along the tangent from the point
SQUARE_R, CIRCLE_R, THIRD_R, ARROW_R = 15.0, 12.0, 7.0, 13.0
RINGS = {"circle": (CIRCLE_PX, CIRCLE_R), "third": (THIRD_PX, THIRD_R)}
KEYS = {"square": "t", "circle": "c", "third": "j"}                # the link's keys (with "a" / "b")
U_PX, V_PX, ARC_PX = (25.0, 124.0), (17.0, 92.0), (93.0, 65.0)
HIT_PX = 7.0
NAMES = {"square": "tangent magnitude", "circle": "curvature magnitude", "third": "curvature change magnitude",
         "arc": "tangent angle", "point": "position on the curve"}

# The Relaxed G2 form's row for the third CV with the second one given (rows 1 and 2 of align.rs RELAXED_G2 combined:
# row 2 - 0.06099692 row 1, scaled to 1 for the third CV itself); the other end's row is its mirror image.
GIVEN_TANGENTS = (0.33173810, -1.02034105, 1.0, -0.19543948, -0.18644644, 0.07048888)
GIVEN_TIGHT = (0.28770569, -0.96947991, 1.0, -0.14624348, -0.26804181, 0.09605951)    # Shape Type Tight (-0.10619123 row 1)


# --------------------------------------------------------------------------- the maths (no Blender needed)

def edited_g2(P, a, b, tight=False):
    """The CVs of a G2 / G2 Relaxed (or Tight) blend (6 CVs `P`: the default one) with the edits of its ends. a / b: dicts with
    f (tangent magnitude), c (curvature magnitude), k (the input's curvature vector there), free (turned tangent)."""
    P = np.asarray(P, dtype=np.float64)
    g = np.array(GIVEN_TIGHT if tight else GIVEN_TANGENTS)
    g[0] -= g.sum()                                  # rows sum to zero: independent of the origin
    Q = P.copy()
    ends = []
    for side, p0, p1, i, row in ((a, 0, 1, 2, g), (b, 5, 4, 3, g[::-1])):
        leg = P[p1] - P[p0]
        L = float(np.linalg.norm(leg))
        if L < 1e-300:
            return P
        Q[p1] = P[p0] + leg * side["f"]
        off = np.zeros(3) if side["free"] else 1.25 * np.asarray(side["k"], dtype=np.float64) * (L * side["f"]) ** 2
        Q[i] = P[p0] + off
        ends.append((i, row, leg / L, side))
    # unknown: the third CV along the tangent line, or all of it when the tangent is turned
    cols = [(i, d) for i, _r, t, s in ends for d in (np.eye(3) if s["free"] else [t])]
    eqs = [(r, d) for _i, r, t, s in ends for d in (np.eye(3) if s["free"] else [t])]
    M = np.array([[r[i] * float(d @ e) for i, d in cols] for r, e in eqs])
    rhs = np.array([-float((r @ Q) @ e) for r, e in eqs])
    for (i, d), x in zip(cols, np.linalg.solve(M, rhs)):
        Q[i] += x * d
    for i, _r, t, s in ends:
        if not s["free"]:
            Q[i] += (s["c"] - 1.0) * s["f"] * float(np.linalg.norm(P[1] - P[0] if i == 2 else P[4] - P[5])) / 4.0 * t
    return Q


# A G2 / G2 degree 5 blend through n inner blend points (Alias 2027.1's Blend Curve Add Points, alias_check/BLEND_CURVE_2027.md):
# one curve with simple knots at 0, 1, .. n + 1, an inner point at each inner knot. Two conditions per end fix the rest:
# with x_i the distance of CV i from the end along its tangent, x_1 + sum(row 1 * x_3 ..) = 0, x_2 + sum(row 2 * x_3 ..) = 0.
INNER_ROWS = {
    1: ((-0.42502844, -0.25312478, 0.90865666, -0.52809094),
        (-0.99380754, -0.48518173, 1.695798, -0.98968915)),
    2: ((-0.40124695, 0.11987201, 0.28332453, -0.58239481, 0.33881572),
        (-0.95450682, 0.2349238, 0.56286104, -1.16788347, 0.68058063)),
    3: ((-0.35765011, 0.12329027, 0.01107911, -0.12878017, 0.26407353, -0.15351349),
        (-0.86843959, 0.24118376, 0.01859769, -0.25586198, 0.52857625, -0.30774529)),
    4: ((-0.3574929, 0.12047175, -0.00762404, -0.005261, 0.05872622, -0.1200162, 0.06971774),
        (-0.86802968, 0.23474256, -0.01741909, -0.00914745, 0.11649257, -0.23974206, 0.13947064)),
    5: ((-0.3574651, 0.12040418, -0.00640917, 0.00336143, 0.00251998, -0.02672321, 0.05444153, -0.03160421),
        (-0.86795826, 0.23456345, -0.01468989, 0.0075046, 0.0044374, -0.05292523, 0.10854873, -0.06310347)),
    6: ((-0.35746033, 0.12039217, -0.00638505, 0.00284083, -0.00144912, -0.00119669, 0.0121272, -0.02463583, 0.01429291),
        (-0.86794582, 0.23453192, -0.01462368, 0.00633631, -0.00322834, -0.00212585, 0.023983, -0.04903725, 0.02848876)),
}
INNER_TIGHT = {
    1: ((-0.24545819, -0.15545698, 0.36585776, -0.1977757),
        (-0.63811104, -0.35413814, 0.75118954, -0.40914274)),
    2: ((-0.23191453, 0.01001887, 0.10455949, -0.16250197, 0.08805373),
        (-0.61168639, -0.00195865, 0.23389201, -0.36058842, 0.19522257)),
    3: ((-0.22584537, 0.02660979, 0.01848193, -0.03821159, 0.05860101, -0.03171562),
        (-0.60518373, 0.04171303, 0.04494037, -0.08948268, 0.13492887, -0.07291594)),
    4: ((-0.22614118, 0.02941382, 0.00754799, -0.00724876, 0.01371331, -0.02049805, 0.01106875),
        (-0.60604058, 0.04888763, 0.0187969, -0.01865736, 0.03377268, -0.04981526, 0.02686765)),
    5: ((-0.22620609, 0.02953731, 0.006404, -0.00316288, 0.00286509, -0.00473212, 0.00679014, -0.00365299),
        (-0.60622248, 0.04923209, 0.015756, -0.0083744, 0.00761063, -0.01250273, 0.01790674, -0.00963185)),
    6: ((-0.22621956, 0.02956452, 0.00635482, -0.00267285, 0.00135893, -0.00112566, 0.0015325, -0.00204616, 0.00109314),
        (-0.60625878, 0.04930547, 0.01562335, -0.00706654, 0.00361925, -0.0030902, 0.00450555, -0.00618491, 0.00331334)),
}
INNER_DECAY = (-0.452, -0.32)                # Relaxed, Tight: the far end's part per further inner point (from 4, 5, 6)


def inner_rows(n, tight=False):
    """The two rows for n inner points (more than 6: the part near the end as with 6, the far end's fading), or None."""
    t = INNER_TIGHT if tight else INNER_ROWS
    if n in t:
        return np.array(t[n])
    if n < 1:
        return None
    r6 = np.array(t[6])
    out = np.zeros((2, n + 3))
    out[:, :5] = r6[:, :5]
    out[:, -4:] = r6[:, -4:] * INNER_DECAY[bool(tight)] ** (n - 6)
    return out


# Curve Knot Spacing Chord (Relaxed, degree 5, G2 / G2; alias_check/BLEND_CURVE_2027.md): the form depends on the parameter
# range L = sqrt(chord in cm). Fitted to 48 Alias 2027.1 blends (chords 25 mm to 2.4 m) and the Uniform form at L = 1, rows =
def _basis5(n, u):
    """The n + 6 degree 5 basis functions on knots 0 x6, 1, .. n, n + 1 x6 at an inner knot u."""
    U = [0.0] * 6 + [float(i) for i in range(1, n + 1)] + [n + 1.0] * 6
    N = [1.0 if U[i] <= u < U[i + 1] else 0.0 for i in range(len(U) - 1)]
    for q in range(1, 6):
        N = [((u - U[i]) / (U[i + q] - U[i]) * N[i] if U[i + q] > U[i] else 0.0)
             + ((U[i + q + 1] - u) / (U[i + q + 1] - U[i + 1]) * N[i + 1] if U[i + q + 1] > U[i + 1] else 0.0)
             for i in range(len(N) - 1)]
    return np.array(N)


def g2_through(pa, ta, ka, pb, tb, kb, inner, tight=False):
    """(knots, CVs) of the G2 / G2 degree 5 blend through the points `inner`, or None without a table. ta / tb: unit
    tangents at the ends, both into the blend; ka / kb the curvature vectors there."""
    n = len(inner)
    rows = inner_rows(n, tight)
    if rows is None:
        return None
    Z = np.hstack([np.eye(2), rows])
    pa, ta, ka, pb, tb, kb = (np.asarray(v, dtype=np.float64) for v in (pa, ta, ka, pb, tb, kb))
    Q = np.asarray(inner, dtype=np.float64).reshape(n, 3)
    m = n + 6
    N = np.array([_basis5(n, float(i)) for i in range(1, n + 1)]).reshape(n, m)
    free = list(range(3, n + 3))
    inv = np.linalg.inv(N[:, free])

    def fill(P, q):
        P[free] = inv @ (q - N[:, :3] @ P[:3] - N[:, m - 3:] @ P[m - 3:])
        return P

    def res(P):
        return np.r_[Z @ ((P[1:] - P[0]) @ ta), Z @ ((P[::-1][1:] - P[-1]) @ tb)]
    base = np.zeros((m, 3))
    base[:3], base[m - 3:] = pa, pb
    base = fill(base, Q)
    dirs = []                                    # x: CV 1 and 2 along ta, CV -2 and -3 along tb; then the curvature offsets
    for i, d in ((1, ta), (2, ta), (m - 2, tb), (m - 3, tb), (2, 2.5 * ka), (m - 3, 2.5 * kb)):
        D = np.zeros((m, 3))
        D[i] = d
        dirs.append(fill(D, np.zeros((n, 3))))
    r0 = res(base)
    J = np.array([res(D) for D in dirs]).T
    x = np.linalg.solve(J[:, :4], -r0)
    for _ in range(60):                          # Newton: the offsets go with the squares of the first legs
        f = r0 + J[:, :4] @ x + J[:, 4] * x[0] ** 2 + J[:, 5] * x[2] ** 2
        dJ = J[:, :4].copy()
        dJ[:, 0] += 2 * x[0] * J[:, 4]
        dJ[:, 2] += 2 * x[2] * J[:, 5]
        step = np.linalg.solve(dJ, f)
        x = x - step
        if np.abs(step).max() < 1e-13 * (np.abs(x).max() + 1e-300):
            break
    P = base + sum(c * D for c, D in zip((*x, x[0] ** 2, x[2] ** 2), dirs))
    if not np.isfinite(P).all():
        return None
    return [0.0] * 6 + [float(i) for i in range(1, n + 1)] + [n + 1.0] * 6, P


def through_inner(sc, ta, tb, link):
    """Alias' blend through its inner points for the cases measured (G2 / G2, degree 5, default magnitudes, Interp
    Location points): (degree, knots, CVs), or None: the older G1 pieces are used."""
    inner = link.get("inner") or []
    if not inner or link["la"] != "G2" or link["lb"] != "G2" or int(link.get("degree", 5)) != 5 or link.get("ra") \
            or link.get("rb") or any(abs(float(link.get(x, 1.0)) - 1.0) > 1e-9 for x in ("ta", "tb", "ca", "cb")) \
            or any(q.get("type", "LOCATION") != "LOCATION" for q in inner):
        return None
    ends = []
    for s, t in (("a", ta), ("b", tb)):
        end, k = link["end_" + s], t[1]
        u = float(k[len(k) - t[0] - 1]) if end == "end" else float(k[t[0]])
        r = sc.curve_eval(t, u, 1)
        d = np.asarray(r[1], dtype=np.float64)
        ends += [r[0], d / (np.linalg.norm(d) or 1.0) * (1.0 if end == "end" else -1.0), curvature(sc, t, end)]
    try:
        got = g2_through(*ends, [q["p"] for q in inner], link.get("shape") == "TIGHT")
    except np.linalg.LinAlgError:
        return None
    return None if got is None else (5, got[0], [tuple(map(float, p)) for p in got[1]])


def curvature(sc, crv, end):
    k = crv[1]
    u = float(k[len(k) - crv[0] - 1]) if end == "end" else float(k[crv[0]])
    d = [np.asarray(x, dtype=np.float64) for x in sc.curve_eval(crv, u, 2)]
    s2 = float(d[1] @ d[1])
    return np.zeros(3) if s2 < 1e-300 else (d[2] - d[1] * float(d[2] @ d[1]) / s2) / s2


def turned(crv, end, rot):
    """The input curve turned about its blend end by rot = [x, y, z, degrees] (None: as it is)."""
    if not rot:
        return crv
    o = np.asarray(crv[2][-1] if end == "end" else crv[2][0], dtype=np.float64)
    n = np.asarray(rot[:3], dtype=np.float64)
    n = n / np.linalg.norm(n)
    a = math.radians(rot[3])
    K = np.array([[0, -n[2], n[1]], [n[2], 0, -n[0]], [-n[1], n[0], 0]])
    R = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)
    return crv[0], crv[1], [tuple(map(float, o + R @ (np.asarray(p, dtype=np.float64) - o))) for p in crv[2]], crv[3]


def staged(link):
    """Whether Alias' rule for the magnitudes is known for the blend: Relaxed with any constraints, Tight up to G2 and G3 / G3
    (compared with Alias for G2 / G2 only)."""
    from . import blendchord
    return (link.get("kind") != "ffcurve" and not link.get("inner") and int(link.get("degree", 5)) == 5
            and (link.get("shape") != "TIGHT" or blendchord.steps(5, int(link["la"][1]), int(link["lb"][1]), "TIGHT", 1.0) is not None))


def changed(link, sides="ab"):
    """Whether an end of the blend has a magnitude other than 1 or a turned tangent."""
    return any(link.get("r" + s) or any(float(link.get(x + s, 1.0)) != 1.0 for x in "tcj") for s in sides)


def levels(link):
    """The continuities ("G0" ..) the blend is built with: a turned tangent counts as G1, as does a G0 end with a magnitude."""
    return ["G1" if link.get("r" + s) or link["l" + s] == "G0" and changed(link, s) else link["l" + s] for s in "ab"]


def edits(link, s):
    """The edits of end `s` as blendstage.edited takes them."""
    return {"f": float(link.get("t" + s, 1.0)), "c": float(link.get("c" + s, 1.0)), "t": float(link.get("j" + s, 1.0))}


def handles(link, side):
    """The magnitude handles of an end blend point (Alias: G2 square and circle, G3 and G4 a third one, else the square; a
    turned tangent holds no curvature, so only the square then)."""
    level = int(link["l" + side][1])
    if link.get("r" + side) or not staged(link) or level < 2:
        return ("square",)
    return ("square", "circle") if level == 2 else ("square", "circle", "third")


# --------------------------------------------------------------------------- the manipulator

def tangents(ob, side):
    """(point, the blend's unit tangent into the blend, the input curve's, the unit normal axis) at an end blend point,
    or None. The normal axis lies in the plane of the tangent and the other blend point; positive angles turn towards
    it, counter-clockwise seen from +Z (Alias 2027.1 in the Top view)."""
    from . import blend_end_tuple, blend_input, sc
    link = json.loads(ob["sc_blend"])
    if link.get("kind") == "ffcurve":
        return None
    crv, other = [blend_input(bpy.data.objects.get(link[s]), link["end_" + s], link.get("p" + s),
                              blend_end_tuple(link, s)) for s in ((side, "b") if side == "a" else (side, "a"))]
    end = link["end_" + side]

    def into(t):
        k = t[1]
        r = sc.curve_eval(t, float(k[len(k) - t[0] - 1]) if end == "end" else float(k[t[0]]), 1)
        d = np.asarray(r[1], dtype=np.float64)
        return np.asarray(r[0], dtype=np.float64), d / (np.linalg.norm(d) or 1.0) * (1.0 if end == "end" else -1.0)
    p, u = into(crv)
    t = into(turned(crv, end, link.get("r" + side)))[1]
    oe = link["end_b" if side == "a" else "end_a"]
    q = np.asarray(other[2][-1] if oe == "end" else other[2][0], dtype=np.float64) - p
    v = q - u * float(q @ u)
    if np.linalg.norm(v) < 1e-6 * (np.linalg.norm(q) or 1.0):      # the other point straight ahead: any normal
        v = np.cross(u, np.eye(3)[int(np.argmin(np.abs(u)))])
    v = v / np.linalg.norm(v)
    n = np.cross(u, v)
    big = int(np.argmax(np.abs(n) * (1.0, 1.001, 1.002)))         # seen from + of the axis nearest to the plane's normal
    return p, t, u, v if n[big] > 0 else -v


def layout(context, ob, side):
    """Screen positions: {"o": point, "t": unit direction of the arrow, "u", "v": the axes' unit directions}; a
    direction seen end-on is None."""
    got = tangents(ob, side)
    if got is None:
        return None
    region, rv3d = context.region, context.region_data
    p = Vector(got[0])
    o = view3d_utils.location_3d_to_region_2d(region, rv3d, p)
    if o is None:
        return None
    w = (view3d_utils.region_2d_to_location_3d(region, rv3d, (o.x + 1, o.y), p) -
         view3d_utils.region_2d_to_location_3d(region, rv3d, o, p)).length or 1e-6
    out = {"o": o, "p": got[0], "t3": got[1], "u3": got[2], "v3": got[3]}
    for name, d in zip("tuv", got[1:]):
        s = view3d_utils.location_3d_to_region_2d(region, rv3d, p + Vector(d) * (w * 10))
        e = None if s is None else (s - o) / 10
        out[name] = e.normalized() if e is not None and e.length > 0.05 else None
    out["handles"] = handles(json.loads(ob["sc_blend"]), side)
    out["side"] = -1.0 if value(json.loads(ob["sc_blend"]), side, "arc") < 0 else 1.0     # the arc is on the angle's side
    return out


def _arc(L):
    u, v = L["u"], L["v"]
    if u is None or v is None:
        return []
    v = v * L.get("side", 1.0)
    return [L["o"] + u * (ARC_PX[0] * math.cos(a)) + v * (ARC_PX[1] * math.sin(a))
            for a in (math.pi / 2 * i / 24 for i in range(25))]


def _seg_dist(m, a, b):
    ab = b - a
    f = 0.0 if ab.length_squared == 0 else max(0.0, min(1.0, (m - a).dot(ab) / ab.length_squared))
    return (a + ab * f - m).length


def _square(L):
    c, t = L["o"] + L["t"] * SQUARE_PX, L["t"]
    n = Vector((-t.y, t.x))
    return [c + t * (SQUARE_R * a) + n * (SQUARE_R * b) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def hit(L, mouse):
    """The handle under the mouse: "square", "circle", "third", "arc", "u", "v" or None."""
    m = Vector(mouse)
    if L is None or (m - L["o"]).length < 12.0:              # the point itself
        return None
    if L["t"] is not None:
        q = _square(L)
        d = {"square": min(_seg_dist(m, q[i], q[(i + 1) % 4]) for i in range(4))}
        d.update({h: abs((m - L["o"] - L["t"] * RINGS[h][0]).length - RINGS[h][1]) for h in L["handles"] if h in RINGS})
        k = min(d, key=d.get)
        if d[k] < HIT_PX:
            return k
    arc = _arc(L)
    if arc and min(_seg_dist(m, a, b) for a, b in zip(arc, arc[1:])) < HIT_PX:
        return "arc"
    for k, span in (("u", U_PX), ("v", V_PX)):
        if L[k] is not None and min(_seg_dist(m, L["o"] + L[k] * s * span[0], L["o"] + L[k] * s * span[1])
                                    for s in (1, -1)) < HIT_PX:
            return k
    return None


def inside(L, mouse):
    """The handle whose shape the mouse is in ("square", "circle", "third") or None. Alias grabs a handle on its outline (hit); while no
    handle is active the inside counts here too, where Alias does nothing."""
    if L is None or L["t"] is None:
        return None
    m, q = Vector(mouse), _square(L)
    mid = (q[0] + q[2]) / 2
    r = {h: ((m - L["o"] - L["t"] * RINGS[h][0]).length, RINGS[h][1]) for h in L["handles"] if h in RINGS}
    r["square"] = ((m - mid).length, (q[1] - q[0]).length / 2)
    r = {h: d for h, (d, size) in r.items() if d < size}
    return min(r, key=r.get) if r else None


def bend(got, ob, side):
    """1 or -1: whether the blend's other end point lies on the positive side of the tangents() `got` of end `side`."""
    from .blendedit import blend_points
    q = np.asarray(blend_points(ob)["ba".index(side)], dtype=np.float64) - got[0]
    return -1.0 if float(q @ got[3]) < 0 else 1.0


def value(link, side, kind):
    if kind == "point":
        p = link.get("p" + side)
        return (1.0 if link["end_" + side] == "end" else 0.0) if p is None else float(p)
    if kind == "arc":
        r = link.get("r" + side)
        return float(r[3]) if r else 0.0
    return float(link.get(KEYS[kind] + side, 1.0))


def set_value(link, side, kind, x, L):
    """Set a handle's value in the link: f, c, or the angle in degrees from the curve's tangent towards its normal."""
    if kind == "point":
        link["p" + side] = min(max(float(x), 0.0), 1.0)
    elif kind == "square":
        link["t" + side] = max(0.01, float(x))
    elif kind in RINGS:
        link[KEYS[kind] + side] = float(x)
    elif abs(x) < 1e-9:
        link.pop("r" + side, None)
    else:
        n = np.cross(L["u3"], L["v3"])
        link["r" + side] = [float(c) for c in n / np.linalg.norm(n)] + [float(x)]


def both(context, link):
    """Whether both end blend points are picked."""
    return bool(context.scene.get(BOTH_PROP)) and link.get("kind") != "ffcurve"


def set_picked(context, ob, link, side, kind, x, L, old):
    """set_value on the manipulator's point and, with both end points picked, on the other one: magnitudes by the same
    ratio (Alias 2027.1), the arc by the same angle. `old`: the link before the change."""
    set_value(link, side, kind, x, L)
    if kind == "point" or not both(context, link):
        return
    other = "b" if side == "a" else "a"
    v0, w0 = value(old, side, kind), value(old, other, kind)
    if kind == "arc":
        got = tangents(ob, other)
        if got is not None:
            set_value(link, other, kind, value(link, side, kind), {"u3": got[2], "v3": got[3]})
    elif kind in handles(link, other):
        v1 = value(link, side, kind)
        set_value(link, other, kind, w0 * v1 / v0 if abs(v0) > 1e-9 else v1, L)


def more(context):
    """The end blend points picked on other blends: [(blend object, "a" / "b"), ...]."""
    from .blendedit import edited
    try:
        raw = json.loads(context.scene.get(MORE_PROP) or "[]")
    except ValueError:
        return []
    own, out = edited(context), []
    for name, side in raw:
        ob = context.scene.objects.get(name)
        if ob is not None and ob is not own and "sc_blend" in ob and json.loads(ob["sc_blend"]).get("kind") != "ffcurve":
            out.append((ob, side))
    return out


def set_more(context, picks):
    context.scene[MORE_PROP] = json.dumps([[ob.name, side] for ob, side in picks])


def spread(context, side, kind, old, new, links):
    """The links of the other blends with picked end points after the active point of the edited blend went from link `old`
    to `new`: magnitudes by the same ratio, the arc by the same angle towards the blend's own other end point (Alias 2027.1: -30 and +30,
    -90 and +90 degrees on two blends that bend to opposite sides). `links`: their
    links before, {name: link}. Returns {name: link}."""
    out = {}
    if kind == "point":
        return out
    v0, v1 = value(old, side, kind), value(new, side, kind)
    if kind == "arc":
        from .blendedit import edited
        own = edited(context)
        got = None if own is None else tangents(own, side)
        v1 *= 1.0 if got is None else bend(got, own, side)
    for ob, s in more(context):
        link = out.get(ob.name) or dict(links[ob.name])
        if kind == "arc":
            got = tangents(ob, s)
            if got is not None:
                set_value(link, s, kind, v1 * bend(got, ob, s), {"u3": got[2], "v3": got[3]})
        elif kind in handles(link, s):
            w0 = value(links[ob.name], s, kind)
            set_value(link, s, kind, w0 * v1 / v0 if abs(v0) > 1e-9 else v1, None)
        out[ob.name] = link
    return out


def mouse_angle(context, L, mouse):
    """Angle (degrees, from the curve's tangent towards its normal axis) of the mouse seen from the point, in the plane
    of the two axes; None when that plane is seen edge-on."""
    region, rv3d = context.region, context.region_data
    n = Vector(np.cross(L["u3"], L["v3"]))
    o = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    if abs(d.normalized().dot(n)) < 0.02:
        return None
    q = np.array(o + d * ((Vector(L["p"]) - o).dot(n) / d.dot(n))) - L["p"]
    return math.degrees(math.atan2(float(q @ L["v3"]), float(q @ L["u3"])))


def dragged(context, ob, link0, side, kind, L, m0, m1):
    """The link after dragging handle `kind` from m0 to m1 (region pixels)."""
    link = dict(link0)
    if kind == "arc":
        a = mouse_angle(context, L, m1)
        if a is not None:
            set_picked(context, ob, link, side, kind, a, L, link0)
    else:
        set_picked(context, ob, link, side, kind, value(link0, side, kind) + ((m1[0] - m0[0]) + (m1[1] - m0[1])) * PER_PX, L, link0)
    return link


class SURFCORE_OT_blend_edit_type(bpy.types.Operator):
    """Type the value of the active handle (tangent, curvature or curvature change magnitude, tangent angle in degrees), the place of an
    inner or added blend point, or, while Blend Curve Add Points appends, the next point after the end (Alias: x y z)"""
    bl_idname = "surfcore.blend_edit_type"
    bl_label = "Blend Point Value"
    bl_options = {'REGISTER', 'UNDO'}

    text: StringProperty(name="Value", description="The value, or r and the change (1 = Alias' default magnitude); for a point "
                                                    "x y z, or r dx dy dz from the last one")

    def _target(self, context):
        """(blend, side or blend point index, handle / "append" / "place"), or None."""
        from .blendedit import APPEND_PROP, active_index, edited
        ob, kind = edited(context), context.scene.get(HANDLE_PROP) or ""
        i = active_index(context)
        if ob is not None and context.scene.get(APPEND_PROP) == ob.name:
            return ob, i, "append"
        if ob is not None and i > 1:
            return ob, i, "place"
        return (ob, ("a", "b")[i], kind) if ob is not None and i < 2 and kind in NAMES else None

    def invoke(self, context, event):
        got = self._target(context)
        if got is None:
            self.report({'WARNING'}, "Blend Curve Edit: click the square, a circle or the arc of a blend point first")
            return {'CANCELLED'}
        self.text = ""
        title = {"append": "Enter the next blend point: x y z, or r dx dy dz",
                 "place": "Enter the blend point's position: x y z, or r dx dy dz"}.get(got[2])
        return context.window_manager.invoke_props_dialog(self, title=title or f"Enter {NAMES[got[2]]}")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        from .blendedit import _link, _update
        got = self._target(context)
        if got is None:
            return {'CANCELLED'}
        ob, side, kind = got
        link = _link(ob)
        if kind in ("append", "place"):
            return self._point(context, ob, side, kind, link)
        t = self.text.strip().lower().replace(",", ".")
        try:
            x = float(t[1:]) + value(link, side, kind) if t.startswith("r") else float(t)
            p, t3, u3, v3 = tangents(ob, side)
            old = dict(link)
            set_picked(context, ob, link, side, kind, x, {"u3": u3, "v3": v3}, old)
            others = spread(context, side, kind, old, link, {o.name: _link(o) for o, _s in more(context)})
            _update(ob, link)
            for name, other in others.items():
                _update(bpy.data.objects[name], other)
        except (ValueError, TypeError) as e:
            self.report({'WARNING'}, f"Blend Curve Edit: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


    def _point(self, context, ob, i, kind, link):
        """A typed point: appended after the end (Alias' prompt "Add a new constraint using the mouse OR entering an xyz
        location."), or the new place of the active inner / added point."""
        from .blendedit import ACTIVE_PROP, _update, append_point, blend_points, point_list
        from .curves import _parse_point
        pts = blend_points(ob)
        try:
            if kind == "append":
                last = pts[-1] if link.get("after") else pts[1]
                context.scene[ACTIVE_PROP] = append_point(ob, _parse_point(self.text, last))
            else:
                lst, j = point_list(link, i)
                link[lst][j]["p"] = [float(x) for x in _parse_point(self.text, pts[i])]
                _update(ob, link)
        except (ValueError, TypeError, IndexError) as e:
            self.report({'WARNING'}, f"Blend Curve Edit: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


def _dashes(a, b, on, off):
    d, out = (b - a), []
    n = d.length
    if n < 1e-6:
        return out
    d, s = d / n, 0.0
    while s < n:
        out += [a + d * s, a + d * min(n, s + on)]
        s += on + off
    return out


def draw(context, ob, side, shader):
    """The manipulator of end blend point `side` (called from Blend Curve Edit's draw handler)."""
    L = layout(context, ob, side)
    if L is None:
        return
    link = json.loads(ob["sc_blend"])
    active = context.scene.get(HANDLE_PROP) or ""
    blue, white = (0.4, 0.85, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0)
    o = L["o"]
    jobs = []
    for k, span, col in (("u", U_PX, (0.1, 0.75, 0.1, 1.0)), ("v", V_PX, (0.55, 0.55, 0.95, 1.0))):
        if L[k] is not None:
            jobs.append(([q for s in (1, -1) for q in _dashes(o + L[k] * s * span[0], o + L[k] * s * span[1], 6, 3)], col))
    arc = _arc(L)
    if arc:
        jobs.append(([q for q in arc[:24]], white if active == "arc" else (0.55, 0.55, 0.95, 1.0)))
    if L["t"] is not None:
        t = L["t"]
        n = Vector((-t.y, t.x))
        rings = [h for h in L["handles"] if h in RINGS]
        far = sum(RINGS[rings[-1]]) if rings else SQUARE_PX + SQUARE_R
        jobs.append(([o + t * 16, o + t * (SQUARE_PX - SQUARE_R), o + t * far, o + t * ARROW_PX[0]], blue))
        b0, b1, tip = o + t * ARROW_PX[0] + n * ARROW_R, o + t * ARROW_PX[0] - n * ARROW_R, o + t * ARROW_PX[1]
        jobs.append(([b0, b1, b1, tip, tip, b0], blue))
        q = _square(L)
        jobs.append(([x for i in range(4) for x in (q[i], q[(i + 1) % 4])], white if active == "square" else blue))
        for h in rings:
            c = o + t * RINGS[h][0]
            ring = [c + Vector((math.cos(a), math.sin(a))) * RINGS[h][1] for a in (2 * math.pi * i / 24 for i in range(25))]
            jobs.append(([x for a, b in zip(ring, ring[1:]) for x in (a, b)], white if active == h else blue))
    for pts, col in jobs:
        if pts:
            shader.uniform_float("color", col)
            batch_for_shader(shader, 'LINES', {"pos": [(p.x, p.y) for p in pts]}).draw(shader)
