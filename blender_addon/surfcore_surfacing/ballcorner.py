# SPDX-License-Identifier: GPL-3.0-or-later
"""Ball Corner as Alias 2027.1 builds it (Surfaces palette; alias_check/BALL_CORNER_2027.md).

Input: three transitional surfaces that meet in a corner (fillets: two of them run along the primary
surface, the third one between the two walls) and the primary (4th) surface. The result is ONE four-sided
surface, degree 5 x 5, tangent (G1) to the third fillet, the two fillets and the primary surface; the two
fillets and the primary are trimmed at its edges (Alias: Trim Primary on).

Edges (measured in Alias, tests: three 10 mm fillets in a 90-degree box corner; 10 / 15 / 10 mm):
- top: the third fillet's end edge (Alias rebuilds it as its degree-5 arc; Surfcore takes the edge itself).
  When the two other fillets' tops lie at different heights (different radii) the top edge is a curve on the
  third fillet from where its wall contact lines cross the two fillets' wall edges: unrolled on it a cubic
  with flat ends (arms fitted to Alias, within 0.06 mm); the third fillet is trimmed there too;
- the 4th edge (bottom) on the primary: from the point B1 on the first fillet's contact line to B2 on the
  second's, each at ratio x R from the corner of the two contact lines (Start / End Edge Ratio, 0.7, locked:
  the same); R = the top edge's chord / (2 sin(phi / 2)), phi the angle between the two contact lines in their corner,
  or 180 degrees less it where that is smaller (the radius in a 90 and a 105 degree corner, radius x 1.732 at 60 degrees,
  10.607 for 10 / 15 mm fillets, as Alias); tangent to the contact lines;
- the sides: curves on the two fillets from the top edge's ends (on the walls' contact lines) down to B1 /
  B2: Alias' side helper curves (Show Helper Curves) projected onto the fillets. A helper is a degree 5 curve in
  the plane of the top end, its foot on the primary and B, its CVs 0.32241 and 0.63147 of the way to the foot
  from both ends (the projection within 0.004 mm of Alias' sides on 10 mm fillets, v0.417.0).
The 4th edge's CVs are Alias' (fitted, within 0.05 mm on both cases). The surface: the Square
through the four edges, its inner CVs solved for G1 along all four sides at once (multiblend._solve),
spans added along the sides (V: 1 span across, as Alias) until the tangent angle is within 0.1 degree.
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

EDGES = ("U0", "U1", "V0", "V1")
OPPOSITE = {"U0": "U1", "U1": "U0", "V0": "V1", "V1": "V0"}
HELPER = (0.32241, 0.63147)         # helper curves (Alias, exact): CVs this far from each end toward the corner
PIVOT = (0.32241, 0.625753)         # the pivot helper curve on the primary
BOT_ARM, BOT_IN, BOT_OUT = 0.3259, 0.3491, 0.0363   # 4th edge CVs (Alias, in units of the setbacks)
BOT_60 = (0.2544, 0.4613, 0.0028)                   # the same in a 60 degree corner (mean of its two halves)
LEVEL = 0.5                         # degrees: wall edges further off the third fillet's end edge bend the top edge
TOP_A, TOP_B = 0.525, 0.40          # top curve on the third fillet (tops at different heights): unrolled cubic,
                                    # flat ends, arms / width; the longer at its lower parameter along the end edge
BALL_RULES = {"side": HELPER, "top": (TOP_A, TOP_B), "base": None}   # cornerblend.py has Corner Blend's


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
    """The edge of F that lies on P with F tangent to P there (a fillet's contact line), or None. A fillet that runs on
    past P (its end is the longer surface's, as with Alias' Flow Control Extend) counts with the part on P, at least
    half of the edge."""
    best = None
    for e in EDGES:
        ts = np.linspace(0.05, 0.95, 13)
        d = [_closest_dist(sc, P, p) for p in _pts(sc, F, [_edge_uv(F, e, t) for t in ts])]
        on = [i for i, x in enumerate(d) if x <= tol]
        if 2 * len(on) <= len(ts):
            continue
        uv = _edge_uv(F, e, ts[on[len(on) // 2]])
        u, v, _d = sc.surface_closest(P, tuple(map(float, _pts(sc, F, [uv])[0])))
        c = abs(float(np.dot(_nrm(sc, F, uv), _nrm(sc, P, (u, v)))))
        rank = (len(ts) - len(on), max(d[i] for i in on))
        if c > math.cos(math.radians(2.0)) and (best is None or rank < best[1]):
            best = (e, rank)
    return best[0] if best else None


def _closest_dist(sc, S, p):
    return sc.surface_closest(S, tuple(map(float, p)))[2]


def _interp(x, xp, fp):
    """np.interp for xp increasing or decreasing."""
    xp, fp = np.asarray(xp), np.asarray(fp)
    if xp[0] > xp[-1]:
        xp, fp = xp[::-1], fp[::-1]
    return float(np.interp(x, xp, fp))


def _edge_cross(sc, S1, e1, S2, e2):
    """Where edge e1 of S1 and edge e2 of S2 come closest: (point, distance)."""
    from .edges import edge_curve
    c1, c2 = edge_curve(S1, e1), edge_curve(S2, e2)
    u1, u2, d = sc.curve_curve_closest(c1, c2)
    p1, p2 = np.array(sc.curve_eval(c1, u1, 0)[0]), np.array(sc.curve_eval(c2, u2, 0)[0])
    return 0.5 * (p1 + p2), float(d)


def _top_ends(sc, F3, Fa, Fb, sa, sb, tol):
    """The third fillet's end edge in the corner and the top edge's ends A_a (on Fa) and A_b (on Fb):
    (e3, A_a, A_b, on_edge). With level tops these are the end edge's corners (on_edge); else where F3's
    contact lines on the walls (its long edges) cross the wall edges of Fa / Fb."""
    best = None
    for e in EDGES:
        a, b = _pts(sc, F3, [_edge_uv(F3, e, 0.0), _edge_uv(F3, e, 1.0)])
        for rev, (pa, pb) in ((False, (a, b)), (True, (b, a))):
            err = _closest_dist(sc, Fa, pa) + _closest_dist(sc, Fb, pb)
            if best is None or err < best[0]:
                best = (err, e, rev)
    err, e3, rev = best
    ta, tb = (1.0, 0.0) if rev else (0.0, 1.0)
    ends = _pts(sc, F3, [_edge_uv(F3, e3, ta), _edge_uv(F3, e3, tb)])
    if err <= 2 * tol:                          # on the fillets' wall edges, not the foot of an untrimmed third one
        from .edges import edge_curve
        off = [float(np.linalg.norm(np.array(sc.curve_closest(edge_curve(side.F, OPPOSITE[side.eP]),
                                                              tuple(map(float, p)))[1]) - p))
               for p, side in zip(ends, (sa, sb))]
        # Alias: the top follows the two fillets' wall edges at its ends; over a curved primary these are not level with the end edge
        end, t = edge_curve(F3, e3), []
        for s, p in ((sa, ends[0]), (sb, ends[1])):
            d = np.array(sc.curve_eval(end, sc.curve_closest(end, tuple(map(float, p)))[0], 1)[1], dtype=float)
            t.append(abs(float(d @ _run(sc, s.F, s.along_u, p))) / max(float(np.linalg.norm(d)), 1e-300))
        if max(off) <= 10 * tol and min(t) > math.cos(math.radians(LEVEL)):
            return e3, ends[0], ends[1], True
    # which long edge of F3 goes with which fillet, and which of its ends is the corner's: by the crossings
    # themselves (fillets built without trimming run on past each other, so their distance says nothing)
    best = None
    for longs, shorts in ((("V0", "V1"), ("U0", "U1")), (("U0", "U1"), ("V0", "V1"))):
        for la, lb in (longs, longs[::-1]):
            qa, da = _edge_cross(sc, F3, la, sa.F, OPPOSITE[sa.eP])
            qb, db = _edge_cross(sc, F3, lb, sb.F, OPPOSITE[sb.eP])
            if best is None or da + db < best[0]:
                best = (da + db, max(da, db), shorts, qa, qb)
    _sum, worst, shorts, qa, qb = best
    if worst > 10 * tol:
        raise ValueError("the three transitional surfaces do not meet in a corner (the third one must reach "
                         "the wall edges of the other two)")
    out = [qa, qb]
    mid = 0.5 * (qa + qb)
    e3 = min(shorts, key=lambda e: float(np.linalg.norm(_pts(sc, F3, [_edge_uv(F3, e, 0.5)])[0] - mid)))
    return e3, out[0], out[1], False


def _ref_length(sc, F3, A_a, A_b, K=None, lines=()):
    """Alias' reference length for the Edge Ratios: the top's chord / (2 sin(phi / 2)), phi the angle between the two
    contact lines (curves) at their corner K, at most 90 degrees (else 180 less it). Without K: between the third
    fillet's normals at the top's ends."""
    if K is not None:
        d = []
        for crv in lines:
            t = np.array(sc.curve_eval(crv, sc.curve_closest(crv, tuple(map(float, K)))[0], 1)[1], dtype=float)
            d.append(t / max(float(np.linalg.norm(t)), 1e-300))
        phi = math.acos(min(1.0, abs(float(d[0] @ d[1]))))
        if phi > 1e-3:
            return float(np.linalg.norm(A_a - A_b)) / (2.0 * math.sin(0.5 * phi))
    na = _nrm(sc, F3, sc.surface_closest(F3, tuple(map(float, A_a)))[:2])
    nb = _nrm(sc, F3, sc.surface_closest(F3, tuple(map(float, A_b)))[:2])
    phi = math.acos(max(-1.0, min(1.0, float(np.dot(na, nb)))))
    if phi < 1e-3:
        return None
    return float(np.linalg.norm(A_a - A_b)) / (2.0 * math.sin(0.5 * phi))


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
        self._cache = {}

    def _raw(self, a, c):
        return (a, c) if self.along_u else (c, a)

    def uv(self, a, c):
        """The parameters of the point at across parameter c in the section through the contact point at a (the
        plane square to the contact line there). For most fillets that is the isoparm; a fillet with a slanted
        end (one input runs on past the other's edge) spreads its stations along each edge separately, so its
        isoparms run askew (v0.213.0)."""
        if abs(c - self.cP) < 1e-12:
            return self._raw(a, c)
        return self._raw(self._sec(a, c), c)

    def _contact(self, a):
        """Contact point and unit tangent at a."""
        lo, hi = self.al
        h = 1e-6 * (hi - lo)
        a2 = a + h if a + h <= hi else a - h
        C, C2 = _pts(self.sc, self.F, [self._raw(a, self.cP), self._raw(a2, self.cP)])
        T = (C2 - C) / (a2 - a)
        n = float(np.linalg.norm(T)) or 1.0
        return C, T / n, n

    def _sec(self, a, c):
        key = (round(float(a), 13), round(float(c), 13))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        lo, hi = self.al
        h = 1e-6 * (hi - lo)
        C, T, _n = self._contact(a)
        t = float(a)
        for _ in range(30):
            t2 = t + h if t + h <= hi else t - h
            p, p2 = _pts(self.sc, self.F, [self._raw(t, c), self._raw(t2, c)])
            f = float((p - C) @ T)
            df = float((p2 - p) @ T) / (t2 - t)
            if abs(df) < 1e-15:
                break
            tn = min(max(t - f / df, lo), hi)
            done = abs(tn - t) < 1e-13 * (hi - lo)
            t = tn
            if done:
                break
        self._cache[key] = t
        return t

    def station(self, p):
        """The contact parameter whose section passes through the point p."""
        lo, hi = self.al
        a = self.ac(self.sc.surface_closest(self.F, tuple(map(float, p)))[:2])[0]
        for _ in range(30):
            C, T, speed = self._contact(a)
            an = min(max(a + float((np.asarray(p) - C) @ T) / speed, lo), hi)
            done = abs(an - a) < 1e-13 * (hi - lo)
            a = an
            if done:
                break
        return a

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


def _run(sc, F, along_u, p):
    """Unit direction in which the blend F runs (along its u or v) at its point nearest to p."""
    D = sc.surface_derivs(F, *sc.surface_closest(F, tuple(map(float, p)))[:2], 1)
    d = np.array(D[1][0] if along_u else D[0][1], dtype=np.float64)
    return d / (np.linalg.norm(d) or 1.0)


def _bezier(P, ts):
    n = len(P) - 1
    return sum(math.comb(n, i) * ((1 - ts) ** (n - i) * ts ** i)[:, None] * P[i] for i in range(n + 1))


def top_curve(sc, F3, e3, A_a, A_b, n=61, arms=(TOP_A, TOP_B), heads=None):
    """The top edge on the third fillet from A_a to A_b when they are not its end edge's corners: unrolled on F3
    (x along e3, across its section; y up from e3) a cubic with flat ends; heads: the directions it has at A_a and A_b
    instead (Corner Blend: the two blends' lines on the walls, which are not level on a curved base). (uv polyline,
    points, a uv in the piece between it and e3)."""
    s3 = _Side(sc, F3, e3)
    if _slanted(s3):
        return _top_slanted(sc, s3, A_a, A_b, n, arms, heads)
    ua = (s3.station(A_a), s3.ac(sc.surface_closest(F3, tuple(map(float, A_a)))[:2])[1])
    ub = (s3.station(A_b), s3.ac(sc.surface_closest(F3, tuple(map(float, A_b)))[:2])[1])
    sgn = 1.0 if ub[0] >= ua[0] else -1.0
    s_al, t_al = s3.along_table(ua[0], sgn)
    W = _interp(ub[0], t_al, s_al)
    s_ac, t_ac = s3.across_table(0.5 * (ua[0] + ub[0]))
    ya, yb = _interp(ua[1], t_ac, s_ac), _interp(ub[1], t_ac, s_ac)
    al, bl = arms if sgn > 0 else arms[::-1]
    slope = [0.0, 0.0]
    for m, (p, h) in enumerate(zip((A_a, A_b), heads or ())):
        D = sc.surface_derivs(F3, *sc.surface_closest(F3, tuple(map(float, p)))[:2], 1)
        x, y = (D[1][0], D[0][1]) if s3.along_u else (D[0][1], D[1][0])
        x, y = sgn * np.array(x), np.sign(s3.cW - s3.cP) * np.array(y)
        if min(np.linalg.norm(x), np.linalg.norm(y)) < 1e-9 * max(np.linalg.norm(x), np.linalg.norm(y), 1e-300):
            raise ValueError("the blend between the walls comes together in a point at the corner, there is no edge to start from")
        x, y = x / np.linalg.norm(x), y / np.linalg.norm(y)
        g = np.linalg.lstsq(np.stack([x, y], 1), np.asarray(h, dtype=np.float64), rcond=None)[0]
        slope[m] = float(np.clip(g[1] / g[0], -1.0, 1.0)) if abs(g[0]) > 1e-9 else 0.0
    Q = np.array([[0.0, ya], [al * W, ya + al * W * slope[0]], [W - bl * W, yb - bl * W * slope[1]], [W, yb]])
    xs = _bezier(Q, np.linspace(0.0, 1.0, n))
    uv = [s3.uv(float(np.interp(x, s_al, t_al)), float(np.interp(y, s_ac, t_ac))) for x, y in xs]
    pts = _pts(sc, F3, uv)
    # an end on e3 (the lower top at the end edge's corner) leaves the domain diagonally, out of the corner
    for i, (x, y) in ((0, xs[0]), (-1, xs[-1])):
        if y < 1e-6 * W:
            a, c = s3.ac(uv[i])
            da = 0.02 * (s3.al[1] - s3.al[0]) * (-sgn if i == 0 else sgn)
            dc = 0.02 * (s3.cP - s3.cW)
            o = s3.uv(a + da, c + dc)
            uv = [o] + uv if i == 0 else uv + [o]
    xm, ym = xs[len(xs) // 2]
    away = s3.uv(float(np.interp(xm, s_al, t_al)), float(np.interp(0.5 * ym, s_ac, t_ac)))
    return [tuple(map(float, q)) for q in uv], pts, tuple(map(float, away))


def _slanted(s3):
    """Whether the third fillet's end edge (s3: the _Side along it) runs askew to the fillet by more than a degree: Flow
    Control Edge Align, Connect Ends."""
    a = 0.5 * (s3.al[0] + s3.al[1])
    D = s3.sc.surface_derivs(s3.F, *map(float, s3._raw(a, s3.cP)), 1)
    x, y = np.array(D[1][0]), np.array(D[0][1])
    return abs(float(x @ y)) > math.sin(math.radians(1.0)) * float(np.linalg.norm(x) * np.linalg.norm(y))


def _top_slanted(sc, s3, A_a, A_b, n, arms, heads):
    """top_curve on a fillet with a slanted end: the same cubic, x along the fillet's section square to it through A_a, y the
    height above that section."""
    F3 = s3.F

    def frame(p):
        a, c = s3.ac(sc.surface_closest(F3, tuple(map(float, p)))[:2])
        D = sc.surface_derivs(F3, *map(float, s3._raw(a, c)), 1)
        x, y = (D[1][0], D[0][1]) if s3.along_u else (D[0][1], D[1][0])
        y = np.sign(s3.cW - s3.cP) * np.array(y)
        y = y / np.linalg.norm(y)
        x = np.array(x) - (np.array(x) @ y) * y
        return a, c, x / np.linalg.norm(x), y

    a0, c0, x0, T = frame(A_a)
    a1, c1, x1, y1 = frame(A_b)
    lo, hi = min(s3.cP, s3.cW), max(s3.cP, s3.cW)
    size = np.linalg.norm(A_b - A_a)

    def at(a, y, c):
        """The across parameter at the section parameter a and the height y, from c on."""
        for _ in range(40):
            h = 1e-6 * (hi - lo) * (1 if c < 0.5 * (lo + hi) else -1)
            p, q = _pts(sc, F3, [s3._raw(a, c), s3._raw(a, c + h)])
            f, df = float((p - A_a) @ T) - y, float((q - p) @ T) / h
            step = f / df if abs(df) > 1e-12 else 0.0
            c = min(max(c - step, lo), hi)
            if abs(f) < 1e-10 * size:
                break
        return c

    sgn = 1.0 if a1 >= a0 else -1.0
    t_al, cs = np.linspace(a0, a1, 400), [c0]
    for a in t_al[1:]:
        cs.append(at(a, 0.0, cs[-1]))
    sec = _pts(sc, F3, [s3._raw(a, c) for a, c in zip(t_al, cs)])
    s_al = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(sec, axis=0), axis=1))])
    W, yb = float(s_al[-1]), float((A_b - A_a) @ T)
    al, bl = arms if sgn > 0 else arms[::-1]
    slope = [0.0, 0.0]
    for m, (h, x, y) in enumerate(zip(heads or (), (x0, x1), (T, y1))):
        gx, gy = sgn * float(np.dot(h, x)), float(np.dot(h, y))
        slope[m] = float(np.clip(gy / gx, -1.0, 1.0)) if abs(gx) > 1e-9 else 0.0
    xs = _bezier(np.array([[0.0, 0.0], [al * W, al * W * slope[0]], [W - bl * W, yb - bl * W * slope[1]], [W, yb]]),
                 np.linspace(0.0, 1.0, n))
    ac = []
    for x, y in xs:
        a = float(np.interp(x, s_al, t_al))
        ac.append((a, at(a, float(y), ac[-1][1] if ac else c0)))
    uv = [s3._raw(a, c) for a, c in ac]
    pts = _pts(sc, F3, uv)
    for i, (a, c) in ((0, ac[0]), (-1, ac[-1])):             # an end on the end edge leaves diagonally (as top_curve)
        if abs(c - s3.cP) < 1e-6 * (hi - lo):
            da = 0.02 * (s3.al[1] - s3.al[0]) * (-sgn if i == 0 else sgn)
            o = s3._raw(a + da, c + 0.02 * (s3.cP - s3.cW))
            uv = [o] + uv if i == 0 else uv + [o]
    am, cm = ac[len(ac) // 2]
    return [tuple(map(float, q)) for q in uv], pts, tuple(map(float, s3._raw(am, 0.5 * (cm + s3.cP))))


def side_curve(sc, side, P, A, other_A, ratio, R=None, K=None, n=61, arms=HELPER, down=None):
    """The side edge on one fillet: (uv polyline on the fillet, 3D points, B, a uv in the piece cut away, contact
    tangent toward the corner, setback d from the station of A along the contact line, A's contact point, its foot).
    down: the direction from A to its foot on P (the third fillet's; without it the nearest point).
    arms: the helper curve's CVs, as fractions of the way to the foot (one: a cubic, two: degree 5). d = ratio x R
    from K (the corner of the contact lines; without K from A's station), R by default the fillet's radius."""
    aA = side.station(A)
    C = side.at(aA, side.cP)
    r = R or side.radius(aA)
    d = ratio * r
    # away from the corner: the direction along the fillet that leads away from the other top end
    eps = 1e-3 * (side.al[1] - side.al[0])
    sgn = 1.0
    if np.linalg.norm(side.at(min(aA + eps, side.al[1]), side.cP) - other_A) < np.linalg.norm(
            side.at(max(aA - eps, side.al[0]), side.cP) - other_A):
        sgn = -1.0
    s_al, t_al = side.along_table(aA, sgn)
    if K is not None:                              # measured from the corner of the contact lines
        aK = side.station(K)
        if (aK - aA) * sgn >= 0:
            sK = _interp(aK, t_al, s_al)
        else:
            s2, t2 = side.along_table(aA, -sgn)
            sK = -_interp(aK, t2, s2)
        d = d + sK
        if d <= 0:
            raise ValueError("the 4th edge would start above the top edge's station (Edge Ratio too small)")
    if s_al[-1] < d:
        raise ValueError("the fillet's contact line ends before the 4th edge's start (Edge Ratio too large)")
    aB = float(np.interp(d, s_al, t_al))
    B = side.at(aB, side.cP)
    uvf = sc.surface_closest(P, tuple(map(float, A)))[:2]
    foot = np.array(sc.surface_eval(P, [uvf])[0][0])
    if down is not None:
        from .cornerblend import _along
        hit = _along(sc, P, np.asarray(A, dtype=np.float64), down, uvf)[1]
        off = hit - A
        if np.linalg.norm(off - (off @ down) * down) < 1e-4 * np.linalg.norm(off):      # else P ends before it
            foot = hit
    H = np.array([A + f * (foot - A) for f in (0.0, *arms)] + [B + f * (foot - B) for f in (*arms[::-1], 0.0)])
    uv = [tuple(sc.surface_closest(side.F, tuple(map(float, p)))[:2]) for p in _bezier(H, np.linspace(0.0, 1.0, n))]
    uv[0], uv[-1] = side.uv(aA, side.cW), side.uv(aB, side.cP)
    cm = side.ac(uv[n // 2])[1]                    # inside the piece cut away: between the curve and the station (on a
    am = side.station(_pts(sc, side.F, [uv[n // 2]])[0])       # slanted fillet the parameters of the two edges differ)
    away = side.uv(0.5 * (am + aA), cm)
    pts = _pts(sc, side.F, uv)
    toward = side.at(aB - sgn * eps, side.cP) - B  # along the contact line toward the corner
    return uv, pts, B, away, toward / np.linalg.norm(toward), d, C, foot


def helper_curves(sc, top, Ba, ta, Bb, tb, sides):
    """Alias' Show Helper Curves: [(name, CurveT)]: the pivot curve on the primary, the middle curve (the top
    edge), and per side the curve whose projection is the side edge. sides: (A, foot, B) of both."""
    K = _meet(Ba, ta, Bb, tb)[2]
    kn = [0.0] * 6 + [1.0] * 6

    def five(a, c, b, arms):
        cv = [a + f * (c - a) for f in (0.0, *arms)] + [b + f * (c - b) for f in (*arms[::-1], 0.0)]
        return (5, list(kn), [tuple(map(float, p)) for p in cv], None)
    return ([("BallCornerPivotCurve", five(Ba, K, Bb, PIVOT)), ("BallCornerMiddleCurve", top)]
            + [(f"BallCornerSideHelper{i}", five(A, foot, B, HELPER)) for i, (A, foot, B) in enumerate(sides)])


def _meet(Ba, ta, Bb, tb, da=0.0, db=0.0):
    """Where the lines Ba + lam ta and Bb + mu tb come closest: (lam, mu, the point)."""
    M = np.array([[ta @ ta, -ta @ tb], [ta @ tb, -tb @ tb]])
    rhs = np.array([(Bb - Ba) @ ta, (Bb - Ba) @ tb])
    try:
        lam, mu = np.linalg.solve(M, rhs)
    except np.linalg.LinAlgError:
        lam, mu = da, db
    return lam, mu, 0.5 * (Ba + lam * ta + Bb + mu * tb)


def bottom_curve(sc, P, Ba, ta, da, Bb, tb, db, n=61, base=None, lay=True):
    """The 4th edge on the primary from Ba to Bb (degree 5, Alias' CVs; with base(lam, mu) a cubic with those
    arms, in units of the setbacks), projected onto P: (uv, points). lay off: the points stay off P."""
    lam, mu, K = _meet(Ba, ta, Bb, tb, da, db)      # the corner: where the two contact tangent lines meet
    # a corner below 90 degrees: the CVs measured at 60 degrees, evenly from one to the other between
    w = min(max((90.0 - math.degrees(math.acos(max(-1.0, min(1.0, float(ta @ tb)))))) / 30.0, 0.0), 1.0)
    arm, inn, off = ((1.0 - w) * np.array([BOT_ARM, BOT_IN, BOT_OUT]) + w * np.array(BOT_60)).tolist()
    cv = np.array([Ba, Ba + arm * lam * ta, K - inn * lam * ta - off * mu * tb,
                   K - off * lam * ta - inn * mu * tb, Bb + arm * mu * tb, Bb])
    if base:
        turn = math.acos(max(-1.0, min(1.0, -float(ta @ tb))))          # how far the 4th edge turns
        fa, fb = base(abs(float(lam)), abs(float(mu)), turn)
        cv = np.array([Ba, Ba + fa * lam * ta, Bb + fb * mu * tb, Bb])
    q = _bezier(cv, np.linspace(0.0, 1.0, n))
    uv = [sc.surface_closest(P, tuple(map(float, p)))[:2] for p in q]
    away = tuple(map(float, sc.surface_closest(P, tuple(map(float, 0.5 * (q[len(q) // 2] + K))))[:2]))
    return [tuple(map(float, x)) for x in uv], _pts(sc, P, uv) if lay else q, away


def _fit(sc, pts, tol, max_spans):
    """Degree-5 curve through the points (ends kept) with the fewest uniform spans within tol."""
    pts = [tuple(map(float, p)) for p in pts]
    for spans in range(1, max_spans + 1):
        c = sc.curve_fit(pts, 5, spans)
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(c, p)[1]) - p)) for p in pts)
        if dev <= tol:
            break
    return c, spans, dev


def _fit_tangent(pts, deg, spans, t0, t1, passes=40):
    """Curve of the given degree and uniform spans through the points, least squares, its ends and its end tangents'
    directions (t0 at the start, t1 at the end, both pointing into the curve) kept, as Alias' Explicit Control
    builds the edges: inner CVs and the two arms are free; the points' parameters follow the curve."""
    from .multiblend import basis
    Q = np.asarray(pts, dtype=np.float64)
    if not min(np.linalg.norm(t0), np.linalg.norm(t1), np.linalg.norm(np.ptp(Q, axis=0))) > 1e-12 * np.abs(Q).max():
        raise ValueError("a side of the corner has no length")
    t0, t1 = (np.asarray(t, dtype=np.float64) / np.linalg.norm(t) for t in (t0, t1))
    kn = [0.0] * (deg + 1) + [i / spans for i in range(1, spans)] + [1.0] * (deg + 1)
    n = deg + spans
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    us = s / s[-1]
    free = list(range(2, n - 2))
    cols = 2 + 3 * len(free)
    dense = np.linspace(0.0, 1.0, 801)
    Nd = np.array([basis(kn, deg, float(u)) for u in dense])
    for _pass in range(passes):
        N = np.array([basis(kn, deg, float(u)) for u in us])
        A, b = np.zeros((3 * len(Q), cols)), (Q - (N[:, 0] + N[:, 1])[:, None] * Q[0]
                                               - (N[:, n - 1] + N[:, n - 2])[:, None] * Q[-1]).reshape(-1)
        A[:, 0] = (N[:, 1][:, None] * t0).reshape(-1)
        A[:, 1] = (N[:, n - 2][:, None] * t1).reshape(-1)
        for m, i in enumerate(free):
            for c in range(3):
                A[c::3, 2 + 3 * m + c] = N[:, i]
        X = np.linalg.lstsq(A, b, rcond=None)[0]
        C = np.vstack([Q[0], Q[0] + X[0] * t0, X[2:].reshape(-1, 3), Q[-1] + X[1] * t1, Q[-1]])
        near = dense[np.argmin(np.linalg.norm(Q[:, None] - (Nd @ C)[None], axis=2), axis=1)]
        near[0], near[-1] = 0.0, 1.0
        if np.abs(near - us).max() < 1e-3 and _pass > 2:
            break
        us = near
    return (deg, kn, [tuple(map(float, p)) for p in C], None)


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


V_SPANS_G2 = 6                  # most spans across with Continuity Curvature


def ball_corner(sc, T, P, start_ratio=0.7, end_ratio=0.7, tol_deg=0.1, max_spans=10, continuity="TANGENT",
                tol_curv=0.05, explicit=None, rules=None, ref=None):
    """T: the three transitional surfaces (SurfT, pick order), P: the primary. Returns a dict: surface, the
    uv polylines of the cuts on the two fillets and the primary, which fillet is which, spans, angles.
    explicit: Alias' Explicit Control, (degree sides, degree pivot, spans sides, spans pivot): the surface is
    refitted to them (U = along the sides, from the top edge to the primary; V = about the pivot, from side to
    side) and solved for continuity without adding spans. rules: the edge curves' arms (BALL_RULES;
    cornerblend.py builds Corner Blend with its own). ref: the length the ratios are parts of (Corner Blend's own
    setbacks; by default Ball Corner's)."""
    rules = rules or BALL_RULES
    from .cornernet import across_blend, blend_net, on_surface
    from .multiblend import _solve, _solve_g2, side_curvatures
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
    sa, sb = _Side(sc, Fa, edges[ia]), _Side(sc, Fb, edges[ib])
    e3, A_a, A_b, on_edge = _top_ends(sc, F3, Fa, Fb, sa, sb, 1e-3 * size)
    from .edges import edge_curve
    K, kd = _edge_cross(sc, Fa, edges[ia], Fb, edges[ib])
    K = K if kd <= 1e-2 * size else None
    Lref = ref or _ref_length(sc, F3, A_a, A_b, K, [edge_curve(Fa, edges[ia]), edge_curve(Fb, edges[ib])])
    net = rules.get("net")                          # Corner Blend: {"u": U Blend, "v": V Blend, "align": ...}
    down = [_run(sc, F3, e3 in ("U0", "U1"), p) for p in (A_a, A_b)]        # the feet lie along the third fillet
    uva, pa, Ba, awa, ta, da, Ca, foota = side_curve(sc, sa, P, A_a, A_b, start_ratio, Lref, K, arms=rules["side"],
                                                     down=down[0])
    uvb, pb, Bb, awb, tb, db, Cb, footb = side_curve(sc, sb, P, A_b, A_a, end_ratio, Lref, K, arms=rules["side"],
                                                     down=down[1])
    lay = net is None or net["align"] or continuity == "CURVATURE"
    uvp, pp, awp = bottom_curve(sc, P, Ba, ta, da, Bb, tb, db, base=rules["base"], lay=lay)
    runs = [("U0", across_blend(sc, F3, e3 in ("U0", "U1"))), ("V0", across_blend(sc, Fa, sa.along_u)),
            ("V1", across_blend(sc, Fb, sb.along_u))]
    from .edges import edge_curve
    if on_edge:
        top, uvt, awt = edge_curve(F3, e3), None, None
        ptop = _pts(sc, F3, [_edge_uv(F3, e3, t) for t in np.linspace(0, 1, 9)])
    else:
        heads = [_run(sc, s.F, s.along_u, p) for s, p in ((sa, A_a), (sb, A_b))]
        uvt, ptop, awt = top_curve(sc, F3, e3, A_a, A_b, arms=rules["top"], heads=heads)
        top_spans = _fit(sc, ptop, tol, max_spans)[1]
    best = None
    span_range = range(explicit[2], explicit[2] + 1) if explicit else range(1, max_spans + 1)
    for spans in span_range:
        ca = sc.curve_fit([tuple(map(float, p)) for p in pa], 5, spans)
        cb = sc.curve_fit([tuple(map(float, p)) for p in pb], 5, spans)
        cp, _sp, _dev = _fit(sc, pp, tol, 4)
        # Explicit Control: the edges themselves in the degree and spans asked for
        exact = explicit and min(explicit[:2]) >= 3
        if exact:
            dg, pv, ns, np_ = (int(x) for x in explicit)
            ca = _fit_tangent(pa, dg, ns, 4 * pa[1] - 3 * pa[0] - pa[2], foota - Ba)
            cb = _fit_tangent(pb, dg, ns, 4 * pb[1] - 3 * pb[0] - pb[2], footb - Bb)
            cp = _fit_tangent(pp, pv, np_, ta, tb)
            pt = _pts(sc, F3, [_edge_uv(F3, e3, t) for t in np.linspace(0, 1, 61)]) if on_edge else np.asarray(ptop)
            top = _fit_tangent(pt, pv, np_, 4 * pt[1] - 3 * pt[0] - pt[2], 4 * pt[-2] - 3 * pt[-1] - pt[-3])
        if not on_edge and not exact:              # the top inside F3: its spans grow with the sides' (G1 to F3)
            top = sc.curve_fit([tuple(map(float, p)) for p in ptop], 5, max(top_spans, spans))
        Q, gap = sc.surface_square([top, cb, cp, ca], 3)
        for d in ("u", "v"):
            if (Q[0] if d == "u" else Q[1]) < 5 and not exact:
                Q, _dv = sc.surface_change_degree(Q, d, 5)
        # orientation as Alias: U0 the top edge, V0 the first fillet's side
        e = _edge_of(sc, Q, ptop)
        if e in ("V0", "V1"):
            Q = _transpose(Q)
            e = "U0" if e == "V0" else "U1"
        if e == "U1":
            Q = _reverse(Q, "u")
        if _edge_of(sc, Q, pa) != "V0":
            Q = _reverse(Q, "v")
        masters, sides = [F3, Fa, P, Fb], ["U0", "V0", "U1", "V1"]
        if explicit:                            # Alias' Explicit Control: the degrees and spans as set
            dg, pv, ns, np_ = (int(x) for x in explicit)
            if (Q[0], Q[1], Q[4], Q[5]) != (dg, pv, dg + ns, pv + np_):
                Q = sc.surface_rebuild(Q, dg, pv, ns, np_)
        elif continuity == "CURVATURE":          # room across for the top / bottom rows (G2): spans grow along
            nvs = min(V_SPANS_G2, max(2, 1 + spans // 2))
            for t in range(1, nvs):
                Q = sc.surface_insert_knot(Q, "v", Q[3][0] + (Q[3][-1] - Q[3][0]) * t / nvs)
        if net:
            R = blend_net(sc, Q, runs, net["u"], net["v"], on_surface(sc, P) if lay else None)
        else:
            R = _solve(sc, Q, [(m, None) for m in masters], sides)
        curv = 0.0
        if continuity == "CURVATURE":           # Alias' Continuity Curvature: the third rows solved for G2
            R = _solve_g2(sc, R, [(m, None) for m in masters], sides)
            curv = max(side_curvatures(sc, R, [(m, None) for m in masters], sides))
        worst, corner = _angles(sc, R, masters, sides)
        base_angle = None if lay else worst.pop(2)
        dev = max(max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(map(float, p)))[1]) - p)) for p in q)
                  for c, q in ((ca, pa), (cb, pb)))
        best = (R, spans, max(worst), corner, gap, dev, curv, base_angle)
        if max(worst) <= tol_deg and dev <= tol and curv <= tol_curv:
            break
    R, spans, worst, corner, gap, dev, curv, base_angle = best
    return {"surface": R, "spans": spans, "angle": worst, "explicit": explicit, "corner_angle": corner,
            "base_angle": base_angle, "gap": gap, "dev": dev, "curvature": curv if continuity == "CURVATURE" else None,
            "order": (ia, ib, i3),
            "cuts": (uva, uvb, _extend_out(sc, P, uvp, Ba, Bb, Ca, Cb, foota, footb, da, db), uvt),
            "helpers": helper_curves(sc, top, Ba, ta, Bb, tb, ((A_a, foota, Ba), (A_b, footb, Bb))),
            "setbacks": (da, db), "away": (awa, awb, awp, awt), "ref_length": Lref}


def _extend_out(sc, P, uvp, Ba, Bb, Ca, Cb, foota, footb, da, db):
    """The 4th edge's uv polyline with a short piece at each end leading out of the primary's kept region
    (toward the fillet), so that the cut crosses the contact-line trim instead of running along it."""
    out = []
    for B, C, foot, d in ((Ba, Ca, foota, da), (Bb, Cb, footb, db)):
        v = foot - C
        v = v / (np.linalg.norm(v) or 1.0)
        out.append(tuple(map(float, sc.surface_closest(P, tuple(map(float, B + 0.2 * d * v)))[:2])))
    return [out[0]] + list(uvp) + [out[1]]


def compute_build(sc, surfs, spec, extras=None):
    """History (surftools._compute, tool BALLCORNER): (surface, note, None, contacts). extras: a dict that gets the
    helper curves."""
    names = spec["surfaces"]
    res = ball_corner(sc, surfs[:3], surfs[3], spec.get("start_ratio", 0.7), spec.get("end_ratio", 0.7),
                      max_spans=spec.get("max_spans", 10), continuity=spec.get("continuity", "TANGENT"),
                      explicit=spec.get("explicit"))
    ia, ib, i3 = res["order"]
    uva, uvb, uvp, uvt = res["cuts"]
    awa, awb, awp, awt = res["away"]
    if extras is not None:
        extras["helpers"] = res["helpers"]
    contacts = None
    if spec.get("trim", True):
        contacts = {names[ia]: uva, names[ib]: uvb, names[3]: uvp,
                    "_away_uv": {names[ia]: awa, names[ib]: awb, names[3]: awp}}
        if uvt:                                    # the top runs inside the third fillet: trim it too
            contacts[names[i3]] = uvt
            contacts["_away_uv"][names[i3]] = awt
    return res["surface"], _note(res), None, contacts


def _note(res):
    ex = res.get("explicit")
    head = (f"Explicit Control: degree {ex[0]} x {ex[1]}, {ex[2]} x {ex[3]} spans, " if ex else
            f"{res['spans']} span(s) along the sides, ")
    return (head + f"tangent within {res['angle']:.3g} deg"
            + (f", curvature within {res['curvature'] * 100:.2g}%" if res.get("curvature") is not None else "")
            + (f" (corners {res['corner_angle']:.2g} deg)" if res["corner_angle"] > 0.5 else "")
            + (f", {res['base_angle']:.2g} deg to the base (Align Base Edge off)" if (res.get("base_angle") or 0) > 0.05 else ""))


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
                                           "times the fillets' radius from the corner of the contact lines "
                                           "(Alias: 0.7; with fillets of different radii Alias' reference length)")
    end_ratio: FloatProperty(name="End Edge Ratio", default=0.7, min=0.05, max=5.0,
                             description="The same on the second fillet")
    continuity: EnumProperty(name="Continuity", default="TANGENT", items=[
        ("TANGENT", "Tangent", "G1 to the three fillets and the primary (Alias' default)"),
        ("CURVATURE", "Curvature", "G2: also the curvature across each edge matches the surface it meets "
                                   "(away from the corners, where the edges' rows meet)")])
    max_spans: IntProperty(name="Max. New Spans", default=10, min=1, max=30,
                           description="Spans along the sides are added until the surface is tangent within 0.1 deg")
    trim: BoolProperty(name="Trim Primary", default=True,
                       description="Trim the primary and the two fillets at the new surface's edges (Alias: on)")
    trim_type: EnumProperty(name="Trim Type", default="AUTOMATIC", items=[
        ("AUTOMATIC", "Automatic", "The fillets and the primary are trimmed at the corner's edges (Alias' default)"),
        ("COS", "Curves on Surface", "Curves on surface where the corner's edges lie, nothing trimmed"),
        ("OFF", "Off", "The fillets and the primary stay as they are")],
        description="With Trim Primary: trim, or only mark the cut lines (Alias' pref mo_ballcorner_trim_type)")
    build_surface: BoolProperty(name="Build Surface", default=True,
                                description="Off: the surface is not kept, only the hole is cut (the primary and "
                                            "the fillets trimmed; Alias' Build Surface, default on)")
    explicit_control: BoolProperty(name="Explicit Control", default=False,
                                   description="Set the degree and spans of the surface (Alias option, default off; "
                                               "no spans are then added for continuity)")
    deg_sides: IntProperty(name="Sides Degree", default=3, min=1, max=9,
                           description="Degree along the sides, from the top edge to the primary (Alias: 3)")
    spans_sides: IntProperty(name="Sides Spans", default=1, min=1, max=30,
                             description="Spans along the sides (Alias: 1)")
    deg_pivot: IntProperty(name="Pivot Degree", default=3, min=1, max=9,
                           description="Degree from side to side (Alias: 3)")
    continuity_check: BoolProperty(name="Continuity Check", default=False,
                                   description="Continuity locators along the edges between the inputs and the corner "
                                               "surface (Alias' pref mo_ballcorner_continuity_check: off)")
    show_helpers: BoolProperty(name="Show Helper Curves", default=False,
                               description="The curves the corner is built from (Alias, off): the pivot curve on the "
                                           "primary, the middle curve at the top and the two side helpers, whose "
                                           "projections onto the fillets are the sides")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The corner follows its four surfaces (Alias: on)")
    auto_update: BoolProperty(name="Auto Update", default=True,
                              description="Changed options rebuild at once; off: only when Update is pressed (Alias' "
                                          "pref mo_ballcorner_auto_recalc: on)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    spans_pivot: IntProperty(name="Pivot Spans", default=1, min=1, max=30,
                             description="Spans from side to side (Alias: 1)")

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
        lay.prop(self, "continuity")
        if not self.explicit_control:
            lay.prop(self, "max_spans")
        lay.prop(self, "trim")
        if self.trim:
            lay.prop(self, "trim_type")
        lay.prop(self, "build_surface")
        lay.prop(self, "continuity_check")
        lay.prop(self, "show_helpers")
        lay.prop(self, "create_history")
        row = lay.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)
        lay.prop(self, "explicit_control")
        if self.explicit_control:
            for p in ("deg_sides", "spans_sides", "deg_pivot", "spans_pivot"):
                lay.prop(self, p)

    OPTIONS = ("lock", "start_ratio", "end_ratio", "continuity", "max_spans", "trim", "trim_type", "build_surface",
               "explicit_control", "deg_sides", "spans_sides", "deg_pivot", "spans_pivot", "continuity_check",
               "show_helpers", "create_history")

    def execute(self, context):
        now = {k: getattr(self, k) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: getattr(self, k) for k in self.OPTIONS})
        self.update = False
        if hold:
            self.report({'INFO'}, "Ball Corner: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import create_cage, rebuild_display, remember_selection, sc
        from .surftools import BUILD_KEY, _input_surfaces, record_retrim, retrim_inputs, surface_world
        context.view_layer.update()
        ss = _input_surfaces(context)
        if len(ss) != 4:
            self.report({'INFO'}, "Ball Corner: pick the three transitional surfaces (fillets), then "
                                "the primary surface")
            return {'CANCELLED'}
        end = self.start_ratio if self.lock else self.end_ratio
        spec = {"tool": "BALLCORNER", "curves": [], "surfaces": [o.name for o in ss], "start_ratio": self.start_ratio,
                "end_ratio": end, "max_spans": self.max_spans, "trim": self.trim and self.trim_type != "OFF"}
        cos = self.trim and self.trim_type == "COS"
        if self.continuity != "TANGENT":
            spec["continuity"] = self.continuity
        if self.explicit_control:
            spec["explicit"] = [self.deg_sides, self.deg_pivot, self.spans_sides, self.spans_pivot]
        try:
            extras = {}
            S, note, _loops, contacts = compute_build(sc, [surface_world(o.name) for o in ss], spec, extras)
        except (ValueError, ZeroDivisionError, RuntimeError) as e:
            self.report({'WARNING'}, f"Ball Corner: {e}")
            return {'CANCELLED'}
        ob = create_cage("ball_corner", S, list(ss[3].users_collection))
        cos_made = []
        if cos and contacts:                    # Trim Type Curves On Surface: the cut lines as curves, no trim
            from .surfedit import _make_cos
            for n, uv in contacts.items():
                if n.startswith("_") or len(uv) < 2:
                    continue
                so = bpy.data.objects[n]
                Sw = surface_world(n)
                uv = [tuple(map(float, q)) for q in uv]
                c = _make_cos(context, f"{ob.name}_{n}_cos", sc.surface_eval(Sw, uv)[0], uv, so)
                cos_made.append(c)
            contacts = None
            spec["trim"] = False                # history: the corner only (the curves stay as made)
        ob[BUILD_KEY] = json.dumps(spec)
        ob["sc_report"] = note
        rebuild_display(ob)
        if contacts:
            record_retrim(ob, [bpy.data.objects[n] for n in contacts if not n.startswith("_")])
            retrim_inputs(ob, json.loads(ob[BUILD_KEY])["retrim"], contacts)
        for o in context.selected_objects:
            o.select_set(False)
        if not self.build_surface:              # Alias: Build Surface off: only the hole (the trims stay, no history)
            for ch in list(ob.children):
                bpy.data.objects.remove(ch, do_unlink=True)
            bpy.data.objects.remove(ob, do_unlink=True)
            remember_selection(context.view_layer)
            self.report({'INFO'}, "Ball Corner: the hole is cut, no surface built (Build Surface off)")
            return {'FINISHED'}
        extra = []
        if not self.create_history:
            del ob[BUILD_KEY]
        if self.show_helpers:                   # Alias' Show Helper Curves: the curves the corner is built from
            from .curveedit import new_curve
            for name, crv in extras["helpers"]:
                c = new_curve(context, name, crv)
                c["sc_helper"] = ob.name
                extra.append(c)
        if self.continuity_check:               # Alias' Continuity Check: locators along the corner's edges
            from .diagnose import continuity_locator
            summary = continuity_locator(context, [ob] + list(ss), "G2" if self.continuity == "CURVATURE" else "G1",
                                         only=ob.name)
            if summary:
                note += f"; continuity: {summary}"
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Ball Corner: {note}" + (f"; {len(extra)} helper curves" if extra else "")
                    + (f"; {len(cos_made)} curves on surface (Trim Type Curves On Surface)" if cos_made else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_ball_corner,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
