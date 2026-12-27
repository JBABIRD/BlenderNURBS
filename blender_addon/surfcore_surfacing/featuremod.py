# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Feature Modifier (Alias 2024 and later): deformed copies of source objects (curves and surfaces), placed
from a source reference surface onto target reference surfaces.

From Alias 2027's help page (Tool Palette Reference > Object Edit > Feature Modifier) and its pictures. Compared with
Alias 2027.1 on 24 recordings (alias_check/FEATURE_MODIFIER_2027.md; not matched: Keep Ratio). The meaning used here (older
histories, without the spec key "placing", have Mirror first and Flip Side only on the distance):
  * every point of the feature is written as (u, v) on the source reference, normalized to 0..1, plus its distance from it
    along the Vector Options direction (Normal: the surface normal; X / Y / Z: that axis); points beyond the reference's
    edge carry on along its tangents;
  * Rotation (quarter turns about the middle of the range), then the feature's box in (s, t) is scaled
    by Keep Ratio and Scale in U / V about its middle (at most the whole range; past an edge it slides back in, as the
    help's pictures show), then Slide in U / V moves it: -1 to the low edge, +1 to the high edge; Mirror (s -> 1 - s) last;
  * the point is put at (s, t) on the target with the same distance along the target's normal (Flip Side: the target's U turned round, so its normal too).
  * CV Mode moves the CVs themselves; otherwise the source is sampled, the samples placed and the original structure
    (its degree, knots and spans) fitted to them by least squares, the edges fitted first so that surfaces sharing an edge
    keep sharing it. Min. Degree raises lower degrees first (exact).
The trims of a source surface keep their (u, v).
Built later from the option names (k2, NOT compared with Alias either):
  * Keep Continuity (Alias pref mo_feature_modifier_keep_continuity, off) with its highest continuity G1 / G2
    (mo_feature_modifier_max_continuity 1, read as G1): an edge of a source surface that lies on the source reference
    keeps on the target the continuity it had with the source reference (G0 always; G1 when its tangent plane was the
    reference's within 0.1 deg; G2 when also the normal curvature across the edge was the reference's), up to the chosen one:
    the edge row is fitted onto the target and the next one / two CV rows moved along the target's normals;
  * Shrink to Trim (mo_feature_modifier_face_cropping, off, read as Shrink to Trim): trimmed source surfaces are cut down to
    their trim's (u, v) box first (Trim Convert's shrink), the trims carried along;
  * curve references (the help: Slide / Scale U with curves): a source reference curve and target curves; a point is read as
    the arc length fraction of its closest point on the reference curve plus its offset from it, and put at that fraction of
    the target curve with the offset turned as the tangent turns (the least turn);
  * Multiple Outputs off: the target references joined into one surface (they must share edges), one copy per source object;
  * Vector Options View (the view direction at the first run) and Picked (a construction vector).
Built later (o2, from Alias 2027's help page and the Surface Tool Common Parameters page, NOT compared with Alias):
  * Keep Continuity between the copies (curves end to end, surfaces edge to edge: where the sources meet G0 / G1 / G2
    and the copies do not, the CVs next to the joint are moved; G2 between surfaces is not built);
  * several tangent continuous source references (and target curves as one chain with Multiple Outputs off), joined;
  * Vector Options' Refresh Vector and Retain Vector; Control Options' Auto Update and Continuity Check.
Built later (g3, NOT compared with Alias): Keep Continuity G2 between patches and all joints of the copies solved together
(corners where several patches meet stay consistent; spec key "joints"); the Manip vector and Create Vector in the view
(featman.py).
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty

from . import dense
from .curveedit import basis_matrix

VECTORS = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
SAMPLES = 8                 # samples per span in the fit (CV Mode off)


def _sc():
    from . import sc
    return sc


class Ref:
    """A reference surface: its range, size along u and v and the steps between points and (u, v)."""

    def __init__(self, S):
        self.S = S
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        self.u0, self.u1 = float(ku[du]), float(ku[len(ku) - du - 1])
        self.v0, self.v1 = float(kv[dv]), float(kv[len(kv) - dv - 1])
        if self.u1 <= self.u0 or self.v1 <= self.v0:
            raise ValueError("a reference surface has no area")
        ts = np.linspace(0.0, 1.0, 33)
        mid = lambda a, b: a + 0.5 * (b - a)
        pu = np.array(_sc().surface_eval(S, [(self.u(t), mid(self.v0, self.v1)) for t in ts])[0])
        pv = np.array(_sc().surface_eval(S, [(mid(self.u0, self.u1), self.v(t)) for t in ts])[0])
        self.len_u = float(np.linalg.norm(np.diff(pu, axis=0), axis=1).sum())
        self.len_v = float(np.linalg.norm(np.diff(pv, axis=0), axis=1).sum())

    def u(self, s):
        return self.u0 + s * (self.u1 - self.u0)

    def v(self, t):
        return self.v0 + t * (self.v1 - self.v0)

    def frame(self, u, v):
        d = _sc().surface_derivs(self.S, float(u), float(v), 1)
        P, Su, Sv = (np.array(x, dtype=np.float64) for x in (d[0][0], d[1][0], d[0][1]))
        n = np.cross(Su, Sv)
        ln = np.linalg.norm(n)
        return P, Su, Sv, (n / ln if ln > 0 else n)

    def clamp(self, u, v):
        return min(max(u, self.u0), self.u1), min(max(v, self.v0), self.v1)

    def read(self, pts, vec):
        """Points -> (s, t, distance): (u, v) on the surface normalized to 0..1 and the distance along the normal (vec
        None) or along vec; beyond the edges (u, v) carries on along the tangents."""
        sc = _sc()
        out = []
        V = None if vec is None else np.asarray(vec, dtype=np.float64)
        near = sc.face_closest_many(self.S, [], [tuple(map(float, p)) for p in pts])
        try:
            return self._read_all(np.array(pts, dtype=np.float64).reshape(-1, 3), np.array([r[:2] for r in near], dtype=np.float64).reshape(-1, 2), V)
        except np.linalg.LinAlgError:           # (somewhere the vector lies in the surface: one after the other)
            pass
        for p, (u, v, *_r) in zip(pts, near):
            p = np.asarray(p, dtype=np.float64)
            if V is not None:                   # along the vector: S(u, v) + c V = p (Newton from the closest point)
                c = 0.0
                for _i in range(30):
                    P, Su, Sv, _n = self.frame(u, v)
                    F = P + c * V - p
                    try:
                        d = np.linalg.solve(np.column_stack([Su, Sv, V]), -F)
                    except np.linalg.LinAlgError:
                        break
                    u, v = self.clamp(u + d[0], v + d[1])
                    c += d[2]
                    if abs(d[0]) + abs(d[1]) < 1e-12 * (self.u1 - self.u0 + self.v1 - self.v0):
                        break
            P, Su, Sv, n = self.frame(u, v)
            D = n if V is None else V
            try:
                a, b, c = np.linalg.solve(np.column_stack([Su, Sv, D]), p - P)
            except np.linalg.LinAlgError:
                a, b, c = 0.0, 0.0, float(np.dot(p - P, D))
            out.append(((u + a - self.u0) / (self.u1 - self.u0), (v + b - self.v0) / (self.v1 - self.v0), float(c)))
        return out

    def _read_all(self, X, uv, V):
        """read's steps for all points X at once, from their closest points uv on."""
        lo, hi = np.array([self.u0, self.v0]), np.array([self.u1, self.v1])
        c = np.zeros(len(X))

        def solve(A, B, D, F):
            return np.linalg.solve(np.stack([A, B, np.broadcast_to(D, A.shape)], axis=2), F[:, :, None])[:, :, 0]
        on = np.arange(0 if V is None else len(X))
        for _i in range(30):
            if not len(on):
                break
            P, Su, Sv = np.moveaxis(dense.frames(self.S, uv[on]), 1, 0)
            d = solve(Su, Sv, V, -(P + c[on, None] * V - X[on]))
            uv[on] = np.minimum(np.maximum(uv[on] + d[:, :2], lo), hi)
            c[on] += d[:, 2]
            on = on[~(np.abs(d[:, 0]) + np.abs(d[:, 1]) < 1e-12 * (self.u1 - self.u0 + self.v1 - self.v0))]
        P, Su, Sv = np.moveaxis(dense.frames(self.S, uv), 1, 0)
        n = np.cross(Su, Sv)
        ln = np.sqrt((n * n).sum(axis=1))[:, None]
        abc = solve(Su, Sv, np.where(ln > 0, n / np.where(ln > 0, ln, 1.0), n) if V is None else V, X - P)
        st = (uv + abc[:, :2] - lo) / (hi - lo)
        return [(float(s), float(t), float(q)) for (s, t), q in zip(st, abc[:, 2])]

    def place(self, stc, vec, flip):
        """(s, t, distance) -> points on this surface (the inverse of read)."""
        sc = _sc()
        V = None if vec is None else np.asarray(vec, dtype=np.float64)
        sign = -1.0 if flip else 1.0
        uv = [(self.u(s), self.v(t)) for s, t, _c in stc]
        inside = [self.clamp(u, v) for u, v in uv]
        P, N = sc.surface_eval(self.S, inside)
        out = []
        for (u, v), (uc, vc), p, n, (_s, _t, c) in zip(uv, inside, P, N, stc):
            if (u, v) != (uc, vc):              # beyond the edge: along the tangents
                p, Su, Sv, n = self.frame(uc, vc)
                p = p + (u - uc) * Su + (v - vc) * Sv
            D = np.asarray(n, dtype=np.float64) if V is None else V
            out.append(np.asarray(p, dtype=np.float64) + sign * c * D)
        return out


def _least_turn(a, b):
    """The rotation that takes the unit vector a to b about a x b."""
    v, c = np.cross(a, b), float(np.dot(a, b))
    if c < -1.0 + 1e-12:                        # opposite: half a turn about any perpendicular axis
        x = np.cross(a, (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0))
        x /= np.linalg.norm(x)
        return 2.0 * np.outer(x, x) - np.eye(3)
    K = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + K + K @ K / (1.0 + c)


class CurveRef:
    """A reference curve: a point is (s, 0, offset) with s its closest point's arc length fraction (beyond the ends along
    the end tangents) and the offset from that point (with the curve's tangent there)."""
    is_curve = True

    def __init__(self, C):
        sc = _sc()
        self.C = C
        deg, k = C[0], C[1]
        self.t0, self.t1 = float(k[deg]), float(k[len(k) - deg - 1])
        br = np.unique(np.asarray(k[deg:len(k) - deg], dtype=np.float64))
        self.ts = np.unique(np.concatenate([np.linspace(a, b, 65) for a, b in zip(br, br[1:])]))
        P = np.array([sc.curve_eval(C, float(t), 0)[0] for t in self.ts])
        self.cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        self.L = float(self.cum[-1])
        if self.L <= 0:
            raise ValueError("a reference curve has no length")
        self.len_u = self.len_v = self.L

    def frame(self, t):
        P, D = (np.array(x, dtype=np.float64) for x in _sc().curve_eval(self.C, float(t), 1)[:2])
        return P, D / max(np.linalg.norm(D), 1e-300)

    def read(self, pts, vec):
        out = []
        span = self.t1 - self.t0
        for p, (t, _q) in zip(pts, _sc().curve_closest_many(self.C, [tuple(map(float, p)) for p in pts])):
            P, T = self.frame(t)
            d = np.asarray(p, dtype=np.float64) - P
            a = float(np.dot(d, T))
            s = float(np.interp(t, self.ts, self.cum)) / self.L
            if t <= self.t0 + 1e-9 * span or t >= self.t1 - 1e-9 * span:
                s += a / self.L                 # beyond an end: along its tangent
            out.append((s, 0.0, np.concatenate([d - a * T, T])))
        return out

    def place(self, stc, vec, flip):
        out = []
        for s, _t, x in stc:
            sc_ = min(max(s, 0.0), 1.0)
            P, T = self.frame(float(np.interp(sc_ * self.L, self.cum, self.ts)))
            if s != sc_:
                P = P + (s - sc_) * self.L * T
            out.append(P + _least_turn(x[3:], T) @ x[:3])
        return out


def reference(R):
    """A reference from a surface or a curve tuple."""
    return CurveRef(R) if len(R) == 4 else Ref(R)


def joined(Ss, tol):
    """Multiple Outputs off: the target surfaces joined into one (each joined to the growing one at a shared edge)."""
    sc = _sc()
    cur, rest = Ss[0], list(Ss[1:])
    while rest:
        best = None
        for i, S in enumerate(rest):
            try:
                J, gap = sc.surface_join(cur, S)
            except ValueError:
                continue
            if best is None or gap < best[1]:
                best = (i, gap, J)
        if best is None or best[1] > tol:
            raise ValueError("Multiple Outputs off: the target references do not share edges (they cannot be taken as "
                             "one surface)")
        cur = best[2]
        rest.pop(best[0])
    return _like(cur, Ss[0])


def joined_curves(Cs, tol):
    """A chain of reference curves (the help: "a group of tangent continuous curves") joined into one curve running as
    the first one (each joined to the growing one at a meeting end)."""
    sc = _sc()
    first = Cs[0]
    cur, rest = Cs[0], list(Cs[1:])
    while rest:
        best = None
        for i, C in enumerate(rest):
            try:
                J, gap = sc.curve_join(cur, C)
            except ValueError:
                continue
            if best is None or gap < best[1]:
                best = (i, gap, J)
        if best is None or best[1] > tol:
            raise ValueError("the reference curves do not meet end to end (they cannot be taken as one chain)")
        cur = best[2]
        rest.pop(best[0])
    a, b = _range(first[1], first[0])
    P0 = np.array(sc.curve_eval(first, a, 0)[0])
    P1 = np.array(sc.curve_eval(first, b, 0)[0])
    t, _q = sc.curve_closest(cur, tuple(P0))
    t1, _q = sc.curve_closest(cur, tuple(P1))
    if t1 < t:                                  # the join turned the first curve round: back to its direction
        deg, k, P, w = cur
        cur = (deg, [k[0] + k[-1] - x for x in reversed(k)], list(reversed(P)), None if w is None else list(reversed(w)))
    return cur


def group_world(names, kind_curve):
    """Several references taken as one: surfaces joined into one surface, curves into one chain."""
    Ws = [_world(n) for n in names]
    if len(Ws) == 1:
        return Ws[0]
    return joined_curves(Ws, _tol()) if kind_curve else joined(Ws, _tol())


def _flip(S, axis):
    """S with its u (axis 0) or v (axis 1) direction reversed."""
    du, dv, ku, kv, nu, nv, P, w = S
    C = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)[::-1] if axis == 0 else \
        np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)[:, ::-1]
    W = None if w is None else (np.asarray(w).reshape(nu, nv)[::-1] if axis == 0 else np.asarray(w).reshape(nu, nv)[:, ::-1])
    k = ku if axis == 0 else kv
    k = [k[0] + k[-1] - x for x in reversed(k)]
    ku, kv = (k, kv) if axis == 0 else (ku, k)
    return (du, dv, ku, kv, nu, nv, [tuple(x) for x in C.reshape(-1, 3)], None if W is None else W.ravel().tolist())


def _like(J, S):
    """The joined surface J turned so that its u, v run as those of S, the first target (the join may swap them)."""
    sc = _sc()
    a = Ref(S)
    P, Su, Sv, _n = a.frame(a.u(0.5), a.v(0.5))
    u, v, _d = sc.surface_closest(J, tuple(P))
    D = sc.surface_derivs(J, u, v, 1)
    Ju, Jv = np.array(D[1][0]), np.array(D[0][1])
    cos = lambda x, y: float(np.dot(x, y) / max(np.linalg.norm(x) * np.linalg.norm(y), 1e-300))
    if abs(cos(Ju, Su)) < abs(cos(Jv, Su)):     # u and v swapped
        du, dv, ku, kv, nu, nv, Q, w = J
        Q = np.asarray(Q, dtype=np.float64).reshape(nu, nv, 3).transpose(1, 0, 2)
        w = None if w is None else np.asarray(w).reshape(nu, nv).T.ravel().tolist()
        J = (dv, du, kv, ku, nv, nu, [tuple(x) for x in Q.reshape(-1, 3)], w)
        Ju, Jv = Jv, Ju
    if cos(Ju, Su) < 0:
        J = _flip(J, 0)
    if cos(Jv, Sv) < 0:
        J = _flip(J, 1)
    return J


def _tol():
    from .units import mm_per_unit
    return 0.01 / mm_per_unit()


# ---------------------------------------------------------------------------- Keep Continuity

EDGES = ("U0", "U1", "V0", "V1")


def _range(k, d):
    return float(k[d]), float(k[len(k) - d - 1])


def _edge_uv(g, e, n):
    (u0, u1), (v0, v1) = _range(g[2], g[0]), _range(g[3], g[1])
    xs = np.linspace(0.0, 1.0, n)
    if e[0] == "U":
        u = u0 if e == "U0" else u1
        return [(u, v0 + x * (v1 - v0)) for x in xs]
    v = v0 if e == "V0" else v1
    return [(u0 + x * (u1 - u0), v) for x in xs]


def _second_form(S, u, v, d):
    """The normal, and the second fundamental form of S at (u, v) taken on the vector d (lying in its tangent plane)."""
    D = _sc().surface_derivs(S, float(u), float(v), 2)
    Tu, Tv = np.array(D[1][0]), np.array(D[0][1])
    n = np.cross(Tu, Tv)
    n /= max(np.linalg.norm(n), 1e-300)
    if d is None:
        return n, 0.0
    a, b = np.linalg.lstsq(np.column_stack([Tu, Tv]), d, rcond=None)[0]
    return n, float(a * a * np.dot(D[2][0], n) + 2 * a * b * np.dot(D[1][1], n) + b * b * np.dot(D[0][2], n))


def _source_level(g, e, src, tol):
    """The continuity of source surface g with the source reference along edge e: -1 (not on it), 0, 1 or 2."""
    sc = _sc()
    uv = _edge_uv(g, e, 17)
    P = sc.surface_eval(g, uv)[0]
    stc = src.read(P, None)
    if max(abs(c) for _s, _t, c in stc) > tol:
        return -1
    level = 2
    for (u, v), (s, t, _c) in zip(uv, stc):
        D = sc.surface_derivs(g, float(u), float(v), 2)
        X, XX = (np.array(D[1][0]), np.array(D[2][0])) if e[0] == "U" else (np.array(D[0][1]), np.array(D[0][2]))
        ru, rv = src.clamp(src.u(s), src.v(t))
        n, _ = _second_form(src.S, ru, rv, None)
        lx = np.linalg.norm(X)
        if lx < 1e-300 or abs(np.dot(X, n)) / lx > np.sin(np.radians(0.1)):
            return 0
        X0 = X - np.dot(X, n) * n
        _n, ii = _second_form(src.S, ru, rv, X0)
        if abs(np.dot(XX, n) - ii) / lx ** 2 > 1e-6 / tol:     # 1e-4 / mm (a radius of 10 m)
            level = 1
    return level


def _edge_params(g, e):
    """The sample parameters along edge e of surface g (as _keep fits them)."""
    return _params(g[3], g[1], g[5]) if e[0] == "U" else _params(g[2], g[0], g[4])


def _keep(g, e, tgt, level, F):
    """Copy g with edge e on the target surface and G1 / G2 to it (level): the edge row fitted to F (the source edge's
    samples at _edge_params placed on the target), then the next rows moved along the target's normals by least squares
    over the samples. Returns (g, note)."""
    sc = _sc()
    du, dv, ku, kv, nu, nv, P, _w = g
    C = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    if e[0] == "V":
        C = C.transpose(1, 0, 2)
    p, kk, q, kq = (du, ku, dv, kv) if e[0] == "U" else (dv, kv, du, ku)
    if e[1] == "1":
        C = C[::-1]
        h1, h2 = kk[-1] - kk[-p - 2], kk[-1] - kk[-p - 3] if len(kk) > p + 3 else 0.0
    else:
        h1, h2 = kk[p + 1] - kk[0], kk[p + 2] - kk[0] if len(kk) > p + 3 else 0.0
    C = C.copy()
    note = ""
    if level >= 2 and (p < 2 or h2 <= 0):
        level, note = 1, "G2 needs degree 2 or more across the edge"
    if C.shape[0] < level + 2:
        level, note = max(0, C.shape[0] - 2), "too few CV rows across the edge"
    vs = _params(kq, q, C.shape[1])
    B = basis_matrix(kq, q, vs)

    def feet(X):
        r = [sc.surface_closest(tgt.S, tuple(map(float, x))) for x in X]
        return [(u, v) for u, v, _d in r]
    C[0] = _held(B, np.asarray(F, dtype=np.float64))         # G0: the edge row fitted onto the target
    E = B @ C[0]
    fk = feet(E)
    nk = np.array([_second_form(tgt.S, u, v, None)[0] for u, v in fk])
    m = np.array(sc.surface_eval(tgt.S, feet(C[0]))[1], dtype=np.float64)
    m /= np.maximum(np.linalg.norm(m, axis=1), 1e-300)[:, None]
    if level >= 1:                              # G1: the cross derivative in the target's tangent plane
        A = B * (m @ nk.T).T
        r = -np.einsum("kj,kj->k", B @ (C[1] - C[0]), nk)
        C[1] += np.linalg.lstsq(A, r, rcond=None)[0][:, None] * m
    if level >= 2:                              # G2: the normal curvature across the edge the target's
        X = p / h1 * (B @ (C[1] - C[0]))
        ii = np.array([_second_form(tgt.S, u, v, x - np.dot(x, n) * n)[1] for (u, v), x, n in zip(fk, X, nk)])
        f = p * (p - 1) / (h1 * h2)
        A = f * B * (m @ nk.T).T
        r = (ii - f * np.einsum("kj,kj->k", B @ (C[2] - C[1]), nk)
             + p * (p - 1) / h1 ** 2 * np.einsum("kj,kj->k", B @ (C[1] - C[0]), nk))
        C[2] += np.linalg.lstsq(A, r, rcond=None)[0][:, None] * m
    if e[1] == "1":
        C = C[::-1]
    if e[0] == "V":
        C = C.transpose(1, 0, 2)
    return (du, dv, ku, kv, nu, nv, [tuple(x) for x in C.reshape(-1, 3)], g[7]), note


# Keep Continuity between the copies (o2; Alias 2027's help: "The Feature Modifier evaluates the input source topology and
# determines the continuity at surface boundaries ... Selecting Keep Continuity On will evaluate the resulting surfaces, and
# if continuity fails, then further calculation will be attempted"; G1 "between patches"). How Alias calculates is not
# described: here, where two sources meet G0 / G1 / G2 (curves end to end, surfaces edge to edge) and their copies do not,
# the copies' CVs next to the joint are moved (the plain geometric meaning, NOT compared with Alias). Spec key "between".
TANGENT_DEG = 0.1                               # a joint counts as tangent within this (as _source_level)
CURVATURE_REL = 0.01


def _ends(C):
    return _range(C[1], C[0])


def _curve_level(a, ea, b, eb, tol):
    """The continuity where curve a (end ea "start" / "end") meets curve b: -1 (apart), 0, 1 or 2."""
    lv, _gap, _ang, _k = _sc().curve_continuity(a, ea, b, eb, tol, TANGENT_DEG, CURVATURE_REL)
    return {"G0": 0, "G1": 1, "G2": 2, "G3": 2}.get(lv, -1)


def curve_joints(curves, tol):
    """Where source curves meet end to end: [(i, end_i, j, end_j, level)]."""
    out = []
    for i in range(len(curves)):
        for j in range(i + 1, len(curves)):
            for ea in ("start", "end"):
                for eb in ("start", "end"):
                    lv = _curve_level(curves[i], ea, curves[j], eb, tol)
                    if lv >= 0:
                        out.append((i, ea, j, eb, lv))
    return out


def _end_rows(C, e):
    """The indices of the CVs at end e, then the next two inward."""
    n = len(C[2])
    return [0, 1, 2] if e == "start" else [n - 1, n - 2, n - 3]


def _end_state(C, e):
    """(point, unit tangent into the curve, curvature vector, |C'|, the weight of the third CV in C'') at end e."""
    sc = _sc()
    a, b = _ends(C)
    u = a if e == "start" else b
    p, d1, d2 = (np.array(x, dtype=np.float64) for x in sc.curve_eval(C, float(u), 2)[:3])
    s = max(np.linalg.norm(d1), 1e-300)
    t = d1 / s * (1.0 if e == "start" else -1.0)
    kv = (d2 - d1 / s * np.dot(d2, d1 / s)) / s ** 2
    i2 = _end_rows(C, e)[2]
    P = [tuple(x) for x in C[2]]
    P[i2] = tuple(np.add(P[i2], (1.0, 0.0, 0.0)))
    alpha = float(np.array(sc.curve_eval((C[0], C[1], P, C[3]), float(u), 2)[2])[0] - d2[0])
    return p, t, kv, s, alpha


def keep_curve_joints(placed, joints, top, tol):
    """Placed curves (a list, changed in place) made to meet again with the continuity their sources had (at most top)
    where they do not; returns notes."""
    notes = []
    for i, ea, j, eb, lv in joints:
        lv = min(lv, top)
        if _curve_level(placed[i], ea, placed[j], eb, tol) >= lv:
            continue
        if any(placed[x][3] is not None and np.ptp(np.asarray(placed[x][3], dtype=np.float64)) > 1e-12 for x in (i, j)):
            notes.append("Keep Continuity: rational curves are left as placed")
            continue
        A, B = [np.array(placed[i][2], dtype=np.float64), np.array(placed[j][2], dtype=np.float64)]
        ra, rb = _end_rows(placed[i], ea), _end_rows(placed[j], eb)
        if lv >= 1 and (len(A) < 2 or len(B) < 2):
            continue
        J = 0.5 * (A[ra[0]] + B[rb[0]])            # G0: the ends half way
        A[ra[0]] = B[rb[0]] = J
        if lv >= 1:                                 # G1: the second CVs on one line through the joint, lengths kept
            da, db = A[ra[1]] - J, B[rb[1]] - J
            la, lb = np.linalg.norm(da), np.linalg.norm(db)
            if la > 0 and lb > 0:
                t = da / la - db / lb
                t /= max(np.linalg.norm(t), 1e-300)
                A[ra[1]], B[rb[1]] = J + la * t, J - lb * t
        placed[i] = (placed[i][0], placed[i][1], [tuple(x) for x in A], placed[i][3])
        placed[j] = (placed[j][0], placed[j][1], [tuple(x) for x in B], placed[j][3])
        if lv >= 2:                                 # G2: the third CVs moved across so that both curvatures are the mean
            if min(placed[i][0], placed[j][0]) < 2 or len(A) < 3 or len(B) < 3:
                notes.append("Keep Continuity G2 needs degree 2 or more and 3 CVs: kept G1")
                continue
            sa, sb = _end_state(placed[i], ea), _end_state(placed[j], eb)
            km = 0.5 * (sa[2] + sb[2])
            for x, e, (p, t, kv, s, alpha), r in ((i, ea, sa, ra), (j, eb, sb, rb)):
                if abs(alpha) < 1e-300:
                    continue
                d = km - kv
                d = d - np.dot(d, t) * t
                P = np.array(placed[x][2], dtype=np.float64)
                P[r[2]] += d * s * s / alpha
                placed[x] = (placed[x][0], placed[x][1], [tuple(y) for y in P], placed[x][3])
    return notes


def _edge_rows(g, e):
    """The CV rows of surface g at edge e: the edge row, the next one inward (arrays (n, 3)), and the knots along it."""
    du, dv, ku, kv, nu, nv, P, _w = g
    C = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    if e[0] == "V":
        C = C.transpose(1, 0, 2)
    if e[1] == "1":
        C = C[::-1]
    return C, (kv, dv) if e[0] == "U" else (ku, du)


def _put_rows(g, e, C):
    if e[1] == "1":
        C = C[::-1]
    if e[0] == "V":
        C = C.transpose(1, 0, 2)
    return (*g[:6], [tuple(x) for x in C.reshape(-1, 3)], g[7])


def _norm_knots(k):
    k = np.asarray(k, dtype=np.float64)
    return (k - k[0]) / max(k[-1] - k[0], 1e-300)


def _edge_measure(a, ea, b, eb, flip, n=9):
    """Along the shared edge of surfaces a and b: the largest gap and angle between the normals (deg)."""
    sc = _sc()
    ua, ub = _edge_uv(a, ea, n), _edge_uv(b, eb, n)
    if flip:
        ub = ub[::-1]
    Pa, Na = (np.array(x) for x in sc.surface_eval(a, ua))
    Pb, Nb = (np.array(x) for x in sc.surface_eval(b, ub))
    gap = float(np.linalg.norm(Pa - Pb, axis=1).max())
    c = np.abs(np.einsum("ij,ij->i", Na, Nb)) / np.maximum(np.linalg.norm(Na, axis=1) * np.linalg.norm(Nb, axis=1), 1e-300)
    return gap, float(np.degrees(np.arccos(np.clip(c, 0.0, 1.0))).max())


def _across(g, e):
    """Across edge e of g (the parameter running inward): the degree and the first two knot steps from the edge
    (as _keep)."""
    p, kk = (g[0], g[2]) if e[0] == "U" else (g[1], g[3])
    if e[1] == "1":
        return p, kk[-1] - kk[-p - 2], kk[-1] - kk[-p - 3] if len(kk) > p + 3 else 0.0
    return p, kk[p + 1] - kk[0], kk[p + 2] - kk[0] if len(kk) > p + 3 else 0.0


def _cross_curvature(a, ea, b, eb, flip, n=9):
    """Along the shared edge of a and b: the largest difference of the normal curvatures across it (in the direction of
    a's cross derivative, measured on both sides with a's normal), and the largest of them."""
    sc = _sc()
    ua, ub = _edge_uv(a, ea, n), _edge_uv(b, eb, n)
    if flip:
        ub = ub[::-1]
    worst = top = 0.0
    for (u, v), (s, t) in zip(ua, ub):
        D = sc.surface_derivs(a, float(u), float(v), 1)
        X = np.array(D[1][0]) if ea[0] == "U" else np.array(D[0][1])
        na, ka = _second_form(a, u, v, X)
        nb, kb = _second_form(b, s, t, X)             # (X taken into b's tangent plane)
        x2 = max(float(np.dot(X, X)), 1e-300)
        ka, kb = ka / x2, kb / x2 * (1.0 if np.dot(na, nb) >= 0 else -1.0)
        worst, top = max(worst, abs(ka - kb)), max(top, abs(ka), abs(kb))
    return worst, top


def _g2_ok(dk, kmax, tol):
    return dk <= max(1e-6 / tol, CURVATURE_REL * kmax)      # 1e-4 / mm (as _source_level) or 1 %


def patch_joints(surfs, tol, g2=False):
    """Where source surfaces share an edge (end to end): [(i, edge_i, j, edge_j, reversed, level 0 / 1)]; g2 (g3): level
    2 where also the normal curvature across the edge is the same on both sides."""
    out = []
    box = [(np.min(g[6], axis=0) - tol, np.max(g[6], axis=0) + tol) for g in surfs]
    for i in range(len(surfs)):
        for j in range(i + 1, len(surfs)):
            if np.any(box[i][0] > box[j][1]) or np.any(box[j][0] > box[i][1]):
                continue
            for ea in EDGES:
                P = np.array(_sc().surface_eval(surfs[i], _edge_uv(surfs[i], ea, 5))[0])
                if np.linalg.norm(np.diff(P, axis=0), axis=1).sum() <= 10 * tol:
                    continue                    # a collapsed edge (a pole) shares nothing
                for eb in EDGES:
                    for flip in (False, True):
                        gap, ang = _edge_measure(surfs[i], ea, surfs[j], eb, flip)
                        if gap <= tol:
                            lv = 1 if ang <= TANGENT_DEG else 0
                            if g2 and lv and _g2_ok(*_cross_curvature(surfs[i], ea, surfs[j], eb, flip), tol):
                                lv = 2
                            out.append((i, ea, j, eb, flip, lv))
    return out


def patch_joint_ok(placed, joint, top, tol):
    """Whether the placed surfaces meet at this joint as their sources did (at most top)."""
    i, ea, j, eb, flip, lv = joint
    lv = min(lv, top)
    gap, ang = _edge_measure(placed[i], ea, placed[j], eb, flip)
    if gap > tol or lv >= 1 and ang > TANGENT_DEG:
        return False
    return lv < 2 or _g2_ok(*_cross_curvature(placed[i], ea, placed[j], eb, flip), tol)


def keep_patch_joints(placed, joints, top, tol):
    """Placed surfaces (a list, changed in place) made to share their edges again, and G1 where their sources were,
    when they do not: the edge rows put half way, the next rows across in one constant ratio along one line through
    each edge CV (exact G1 when both sides have the same knots along the edge). G2 between patches is not built."""
    notes = []
    for i, ea, j, eb, flip, lv in joints:
        if top >= 2 and lv >= 1:
            notes.append("Keep Continuity G2 between patches is not built: kept G1")
        gap, ang = _edge_measure(placed[i], ea, placed[j], eb, flip)
        if gap <= tol and (lv == 0 or ang <= TANGENT_DEG):
            continue
        a, b = placed[i], placed[j]
        if any(g[7] is not None and np.ptp(np.asarray(g[7], dtype=np.float64)) > 1e-12 for g in (a, b)):
            notes.append("Keep Continuity: rational surfaces are left as placed")
            continue
        A, (ka, pa) = _edge_rows(a, ea)
        B, (kb, pb) = _edge_rows(b, eb)
        if flip:
            B = B[:, ::-1]
            kb = [kb[0] + kb[-1] - x for x in reversed(kb)]
        if A.shape[1] != B.shape[1] or pa != pb or np.abs(_norm_knots(ka) - _norm_knots(kb)).max() > 1e-9:
            notes.append("Keep Continuity: patches with other CVs along their shared edge are left as placed")
            continue
        A, B = A.copy(), B.copy()
        E = 0.5 * (A[0] + B[0])
        A[0] = B[0] = E
        if lv >= 1 and A.shape[0] > 1 and B.shape[0] > 1:
            da, db = A[1] - E, B[1] - E
            r = float(np.linalg.norm(da, axis=1).mean() / max(np.linalg.norm(db, axis=1).mean(), 1e-300))
            m = 0.5 * (da - r * db)
            A[1], B[1] = E + m, E - m / r
        if flip:
            B = B[:, ::-1]
        placed[i], placed[j] = _put_rows(a, ea, A), _put_rows(b, eb, B)
    return notes


# g3: corners where several patches (or curve ends) meet, made consistent. All joints of the copies are solved together:
# per joint and per CV column across it, G0 (the edge CVs the same), G1 (A1 - A0 = -r (B1 - B0), one ratio r for the
# edge) and G2 (B'' = b1^2 A'' - b2 A' across, b1 and b2 one for the edge: exact G2) are linear in the CVs once r, b1, b2
# are taken from the copies; the smallest CV moves (least squares) meeting all of them at once are made, and r, b1, b2
# taken again, a few times. Joints whose edges run on through a corner (one seam line) share r, as they must. The plain
# geometric meaning, NOT compared with Alias. Spec key "joints": 2 (with "between"); older histories keep o2's one pass.
ROUNDS = 12


def _cv_index(kind, g, e, off):
    """The global CV indices at edge (surface) or end (curve) e, as _edge_rows lays them out: rows inward, columns along."""
    if kind == "C":
        I = off + np.arange(len(g[2]))[:, None]
        return I[::-1] if e == "end" else I
    I = off + np.arange(g[4] * g[5]).reshape(g[4], g[5])
    if e[0] == "V":
        I = I.T
    return I[::-1] if e[1] == "1" else I


def _across_any(kind, g, e):
    if kind == "C":
        p, kk = g[0], g[1]
        if e == "end":
            return p, kk[-1] - kk[-p - 2], kk[-1] - kk[-p - 3] if len(kk) > p + 3 else 0.0
        return p, kk[p + 1] - kk[0], kk[p + 2] - kk[0] if len(kk) > p + 3 else 0.0
    return _across(g, e)


def _cvs(kind, gs):
    return np.concatenate([np.asarray(g[2] if kind == "C" else g[6], dtype=np.float64).reshape(-1, 3) for g in gs])


def solve_joints(kind, placed, sources, joints, top, tol):
    """Placed curves ("C") or surfaces ("S") (a list, changed in place) made continuous at all their joints together where
    any of them fails (see above); returns notes."""
    notes = []
    if kind == "C":
        ok = lambda jt: _curve_level(placed[jt[0]], jt[1], placed[jt[2]], jt[3], tol) >= min(jt[-1], top)
        joints = [(i, ea, j, eb, False, lv) for i, ea, j, eb, lv in joints]
    else:
        ok = lambda jt: patch_joint_ok(placed, jt, top, tol)
    if all(ok(jt) for jt in joints):
        return notes
    w = (lambda g: g[3]) if kind == "C" else (lambda g: g[7])
    if any(w(g) is not None and np.ptp(np.asarray(w(g), dtype=np.float64)) > 1e-12 for g in placed):
        return ["Keep Continuity: rational " + ("curves" if kind == "C" else "surfaces") + " are left as placed"]
    offs = np.cumsum([0] + [len(g[2]) if kind == "C" else g[4] * g[5] for g in placed])
    use = []                                    # (A index rows, B index rows, level, (qa, a1, a2), (qb, b1, b2))
    for i, ea, j, eb, flip, lv in joints:
        a, b = placed[i], placed[j]
        IA, IB = _cv_index(kind, a, ea, offs[i]), _cv_index(kind, b, eb, offs[j])
        if flip:
            IB = IB[:, ::-1]
        if kind == "S":
            _A, (ka, pa) = _edge_rows(a, ea)
            _B, (kb, pb) = _edge_rows(b, eb)
            if flip:
                kb = [kb[0] + kb[-1] - x for x in reversed(kb)]
            if IA.shape[1] != IB.shape[1] or pa != pb or np.abs(_norm_knots(ka) - _norm_knots(kb)).max() > 1e-9:
                notes.append("Keep Continuity: patches with other CVs along their shared edge are left as placed")
                continue
        lv = min(lv, top)
        ca, cb = _across_any(kind, a, ea), _across_any(kind, b, eb)
        if lv >= 2 and (min(ca[0], cb[0]) < 2 or min(IA.shape[0], IB.shape[0]) < 3 or min(ca[2], cb[2]) <= 0):
            notes.append("Keep Continuity G2 needs degree 2 or more and 3 CVs across: kept G1")
            lv = 1
        if lv >= 1 and min(IA.shape[0], IB.shape[0]) < 2:
            lv = 0
        use.append((IA, IB, lv, ca, cb))
    # joints on one seam line (their end columns the same CVs in the sources, either way round) share the ratio r
    S0 = _cvs(kind, sources)
    key = lambda P: tuple(np.round(P / max(tol, 1e-300)).astype(np.int64).ravel())
    ends = {}
    group = list(range(len(use)))
    sign = [1.0] * len(use)

    def root(x):
        while group[x] != x:
            x = group[x]
        return x
    for n, (IA, IB, lv, _ca, _cb) in enumerate(use):
        if lv < 1:
            continue
        for c in (0, -1):
            fw, bw = key(S0[[IA[1, c], IA[0, c], IB[1, c]]]), key(S0[[IB[1, c], IB[0, c], IA[1, c]]])
            for m, s_ in ((ends.get(fw), 1.0), (ends.get(bw), -1.0)):
                if m is not None and root(m) != root(n):
                    if s_ * sign[m] != sign[n]:         # n's group turned round to match m's
                        rn = root(n)
                        for x in range(len(use)):
                            if root(x) == rn:
                                sign[x] = -sign[x]
                    group[root(n)] = root(m)
            ends.setdefault(fw, n)
    X = _cvs(kind, placed)
    for _round in range(ROUNDS):
        logs = {}
        for n, (IA, IB, lv, _ca, _cb) in enumerate(use):
            if lv >= 1:
                la, lb = (float(np.linalg.norm(X[I[1]] - X[I[0]], axis=1).sum()) for I in (IA, IB))
                logs.setdefault(root(n), []).append(sign[n] * np.log(max(la, 1e-300) / max(lb, 1e-300)))
        rows, beta, b2s = [], {}, {}
        d2 = lambda I, f, h1, h2: f * ((X[I[2]] - X[I[1]]) / h2 - (X[I[1]] - X[I[0]]) / h1)
        for n, (IA, IB, lv, (qa, a1, a2), (qb, b1, b2)) in enumerate(use):
            if lv >= 2:
                # X' = q / h1 (X1 - X0), X'' = q (q - 1) / h1 ((X2 - X1) / h2 - (X1 - X0) / h1) inward; G2: B'' - b1^2 A''
                # + b2 A' = 0; b2 shared along a seam line (seen the other way round: b1 -> 1 / b1, b2 -> b2 / b1^3)
                r = float(np.exp(sign[n] * np.mean(logs[root(n)])))
                fa, fb = qa * (qa - 1) / a1, qb * (qb - 1) / b1
                b1_ = (qb / b1) / (r * qa / a1)
                dA1 = qa / a1 * (X[IA[1]] - X[IA[0]])
                D = d2(IB, fb, b1, b2) - b1_ ** 2 * d2(IA, fa, a1, a2)
                b2_ = -float(np.einsum("ij,ij->", D, dA1) / max(np.einsum("ij,ij->", dA1, dA1), 1e-300))
                beta[n] = (r, fa, fb, b1_)
                b2s.setdefault(root(n), []).append(b2_ if sign[n] > 0 else b2_ / b1_ ** 3)
        for n, (IA, IB, lv, (qa, a1, a2), (qb, b1, b2)) in enumerate(use):
            for k in range(IA.shape[1]):
                rows.append({IA[0, k]: 1.0, IB[0, k]: -1.0})
            if lv < 1:
                continue
            r = float(np.exp(sign[n] * np.mean(logs[root(n)])))
            for k in range(IA.shape[1]):            # A1 - A0 + r (B1 - B0) = 0
                rows.append({IA[1, k]: 1.0, IA[0, k]: -1.0, IB[1, k]: r, IB[0, k]: -r})
            if lv < 2:
                continue
            r, fa, fb, b1_ = beta[n]
            b2_ = float(np.mean(b2s[root(n)]))
            b2_ = b2_ if sign[n] > 0 else b2_ * b1_ ** 3
            for k in range(IA.shape[1]):
                row = {}
                for I, f, h1, h2, s_ in ((IB, fb, b1, b2, 1.0), (IA, fa, a1, a2, -b1_ ** 2)):
                    for idx, c in ((I[2, k], f / h2), (I[1, k], -f / h2 - f / h1), (I[0, k], f / h1)):
                        row[idx] = row.get(idx, 0.0) + s_ * c
                for idx, c in ((IA[1, k], b2_ * qa / a1), (IA[0, k], -b2_ * qa / a1)):
                    row[idx] = row.get(idx, 0.0) + c
                rows.append(row)
        cols = sorted({x for r_ in rows for x in r_})
        at = {x: n for n, x in enumerate(cols)}
        C = np.zeros((len(rows), len(cols)))
        for m, r_ in enumerate(rows):
            for x, c in r_.items():
                C[m, at[x]] += c
        Z = np.linalg.lstsq(C, C @ X[cols], rcond=None)[0]     # the smallest moves that meet every condition
        X[cols] -= Z
        if np.abs(Z).max() <= 1e-6 * tol:
            break
    for n, g in enumerate(placed):
        P = [tuple(x) for x in X[offs[n]:offs[n + 1]]]
        placed[n] = (g[0], g[1], P, g[3]) if kind == "C" else (*g[:6], P, g[7])
    left = [jt for jt in joints if not ok(jt)]
    if left:
        notes.append(f"Keep Continuity: {len(left)} joint(s) where several copies meet could not all be made continuous")
    return notes


def _turn(s, t, quarter):
    for _i in range(quarter % 4):               # +90 degrees: counterclockwise in (s, t)
        s, t = 1.0 - t, s
    return s, t


def placement(boxes, src, tgt, opts):
    """The map (s, t) -> (s', t') of Mirror, Rotation, Keep Ratio, Scale and Slide; boxes: (s, t) of the whole feature
    after Mirror and Rotation."""
    q = int(opts.get("rotation", 0)) // 90
    st = np.asarray(boxes, dtype=np.float64)
    lo, hi = st.min(axis=0), st.max(axis=0)
    size = hi - lo
    ls = (src.len_v, src.len_u) if q % 2 else (src.len_u, src.len_v)     # the source's lengths along the turned s, t
    f = np.array([tgt.len_u / max(ls[0], 1e-300), tgt.len_v / max(ls[1], 1e-300)])
    k = np.ones(2)
    if opts.get("keep_ratio"):
        k = f.min() / f
    scale = np.array([opts.get("scale_u", 1.0), opts.get("scale_v", 1.0)]) * k
    new = np.minimum(size * scale, 1.0)         # at most the whole target
    mid = 0.5 * (lo + hi)
    nlo = np.clip(mid - 0.5 * new, 0.0, 1.0 - new)      # past an edge: slid back in
    nhi = nlo + new
    slide = np.array([opts.get("slide_u", 0.0), opts.get("slide_v", 0.0)])
    nlo = nlo + np.where(slide < 0, slide * nlo, slide * (1.0 - nhi))
    ratio = np.where(size > 1e-12, new / np.maximum(size, 1e-12), scale)

    last = opts.get("placing") == "ALIAS" and opts.get("mirror")    # Alias mirrors last: the turned, scaled, slid feature

    def go(s, t):
        p = (np.array([s, t]) - lo) * ratio + nlo
        return float(1.0 - p[0] if last else p[0]), float(p[1])
    return go


def _pre(s, t, opts):
    if opts.get("mirror") and opts.get("placing") != "ALIAS":
        s = 1.0 - s
    return _turn(s, t, int(opts.get("rotation", 0)) // 90)


# ---------------------------------------------------------------------------- the sources' structure and samples

def _raise(kind, g, min_degree):
    sc = _sc()
    if kind == "C":
        return sc.curve_change_degree(g, min_degree)[0] if g[0] < min_degree else g
    for d, i in (("u", 0), ("v", 1)):
        if g[i] < min_degree:
            g = sc.surface_change_degree(g, d, min_degree)[0]
    return g


def _params(k, deg, n):
    """Sample parameters: SAMPLES per span, at least the CV count."""
    br = np.unique(np.asarray(k[deg:len(k) - deg], dtype=np.float64))
    m = max(SAMPLES, -(-2 * n // max(len(br) - 1, 1)))
    return np.unique(np.concatenate([np.linspace(a, b, m + 1) for a, b in zip(br, br[1:])]))


def _clamped(deg, k):
    return len(set(k[:deg + 1])) == 1 and len(set(k[-deg - 1:])) == 1


def _fittable(kind, g):
    w = g[3] if kind == "C" else g[7]
    if w is not None and np.ptp(np.asarray(w, dtype=np.float64)) > 1e-12:
        return False
    return _clamped(g[0], g[1]) if kind == "C" else (_clamped(g[0], g[2]) and _clamped(g[1], g[3]))


def _held(B, X):
    """Least squares B C = X with the first and last C held at X's ends (B's first / last rows are those CVs)."""
    C = np.zeros((B.shape[1], X.shape[1]))
    C[0], C[-1] = X[0], X[-1]
    if B.shape[1] > 2:
        R = X - np.outer(B[:, 0], C[0]) - np.outer(B[:, -1], C[-1])
        C[1:-1] = np.linalg.lstsq(B[:, 1:-1], R, rcond=None)[0]
    return C


def _samples(kind, g):
    """(the sample points, how to fit placed points back into the structure)."""
    if kind == "C":
        deg, k, P, _w = g
        ts = _params(k, deg, len(P))
        B = basis_matrix(k, deg, ts)
        X = B @ np.asarray(P, dtype=np.float64)
        return X, lambda Y: (deg, list(k), [tuple(p) for p in _held(B, Y)], None)
    du, dv, ku, kv, nu, nv, P, _w = g
    us, vs = _params(ku, du, nu), _params(kv, dv, nv)
    Bu, Bv = basis_matrix(ku, du, us), basis_matrix(kv, dv, vs)
    C = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    X = dense.grid(Bu, Bv, C)

    def fit(Y):
        Y = Y.reshape(len(us), len(vs), 3)
        D = np.zeros((nu, nv, 3))
        D[0], D[-1] = _held(Bv, Y[0]), _held(Bv, Y[-1])            # the edges first (shared edges stay shared)
        D[:, 0], D[:, -1] = _held(Bu, Y[:, 0]), _held(Bu, Y[:, -1])
        if nu > 2 and nv > 2:
            R = Y - dense.grid(Bu, Bv, D)
            pu, pv = np.linalg.pinv(Bu[:, 1:-1]), np.linalg.pinv(Bv[:, 1:-1])
            D[1:-1, 1:-1] = dense.grid(pu, pv, R)
        return (du, dv, list(ku), list(kv), nu, nv, [tuple(p) for p in D.reshape(-1, 3)], None)
    return X.reshape(-1, 3), fit


def feature_modify(src_S, tgt_S, sources, opts):
    """The placed copies of sources [(kind "C" / "S", world tuple[, trim loops])] from the source reference onto the
    target (surfaces, or curves for curve references): a list of (kind, tuple, note, trim loops or None)."""
    side = bool(opts.get("flip_side", False))
    if side and opts.get("placing") == "ALIAS" and len(tgt_S) == 8:
        # Flip Side as Alias 2027.1 (alias_check/FEATURE_MODIFIER_2027.md): the target with its U reversed, so its normal too
        tgt_S = _flip(tgt_S, 0)
        side = opts.get("vector", "NORMAL") != "NORMAL"
    src, tgt = reference(src_S), reference(tgt_S)
    if getattr(src, "is_curve", False) != getattr(tgt, "is_curve", False):
        raise ValueError("the source reference and the targets must both be surfaces or both be curves")
    if getattr(src, "is_curve", False):         # along a curve: only U (the help: Slide / Scale U with curves)
        opts = dict(opts, rotation=0, keep_ratio=False, scale_v=1.0, slide_v=0.0, flip_side=False, keep_continuity=False)
    vec = VECTORS.get(opts.get("vector", "NORMAL"))
    if opts.get("vector") in ("VIEW", "PICKED", "MANIP"):
        vec = np.asarray(opts.get("dir") or (0.0, 0.0, -1.0), dtype=np.float64)
        vec = vec / max(np.linalg.norm(vec), 1e-300)
    md = int(opts.get("min_degree", 3))
    cv_mode = bool(opts.get("cv_mode", False))
    tol = opts.get("tol") or _tol()
    work = []
    for kind, g, *rest in sources:
        loops = rest[0] if rest else None
        if kind == "S" and loops and opts.get("shrink_to_trim"):
            from .surfedit import shrunk
            g, loops = shrunk(g, loops)
        else:
            loops = None
        g = _raise(kind, g, md)
        notes = ""
        fit = None
        if not cv_mode:
            if _fittable(kind, g):
                pts, fit = _samples(kind, g)
            else:
                notes = "rational or unclamped: CV Mode used"
        if fit is None:
            pts = np.asarray(g[2] if kind == "C" else g[6], dtype=np.float64)
        stc = [(*_pre(s, t, opts), c) for s, t, c in src.read(pts, vec)]
        keep = []
        if kind == "S" and opts.get("keep_continuity"):
            top = 2 if opts.get("continuity") == "G2" else 1
            if g[7] is not None and np.ptp(np.asarray(g[7], dtype=np.float64)) > 1e-12:
                notes = "Keep Continuity: rational surfaces are left as placed"
            else:
                keep = [(e, min(lv, top)) for e in EDGES for lv in [_source_level(g, e, src, tol)] if lv >= 0]
        work.append((kind, g, fit, stc, notes, loops, keep))
    go = placement([x[:2] for w in work for x in w[3]], src, tgt, opts)
    out = []
    for kind, g, fit, stc, notes, loops, keep in work:
        placed = np.array(tgt.place([(*go(s, t), c) for s, t, c in stc], vec, side and not getattr(tgt, "is_curve", False)))
        if fit is not None:
            r = fit(placed)
        elif kind == "C":
            r = (g[0], list(g[1]), [tuple(p) for p in placed], g[3])
        else:
            r = (*g[:6], [tuple(p) for p in placed], g[7])
        for e, lv in keep:
            ends = (g[2][g[0]], g[2][len(g[2]) - g[0] - 1]) if e[0] == "U" else (g[3][g[1]], g[3][len(g[3]) - g[1] - 1])
            x = float(ends[0] if e[1] == "0" else ends[1])
            uv = [(x, float(t)) if e[0] == "U" else (float(t), x) for t in _edge_params(g, e)]
            F = tgt.place([(*go(s, t), 0.0) for s, t, _c in
                           [(*_pre(s, t, opts), c) for s, t, c in src.read(_sc().surface_eval(g, uv)[0], vec)]], vec, False)
            r, n = _keep(r, e, tgt, lv, F)
            notes = "; ".join(x for x in (notes, f"Keep Continuity {e}: {n}" if n else "") if x)
        out.append((kind, r, notes, loops))
    if opts.get("keep_continuity") and opts.get("between"):    # between the copies (o2)
        top = 2 if opts.get("continuity") == "G2" else 1
        for kind, keep_fn, joints_fn in (("C", keep_curve_joints, curve_joints), ("S", keep_patch_joints, patch_joints)):
            idx = [i for i, w in enumerate(work) if w[0] == kind]
            if len(idx) < 2:
                continue
            v2 = int(opts.get("joints", 1)) >= 2         # g3: G2 between patches, corners made consistent
            joints = joints_fn([work[i][1] for i in idx], tol, g2=True) if v2 and kind == "S" else \
                joints_fn([work[i][1] for i in idx], tol)
            if not joints:
                continue
            placed = [out[i][1] for i in idx]
            extra = "; ".join(sorted(set(solve_joints(kind, placed, [work[i][1] for i in idx], joints, top, tol) if v2 else
                                         keep_fn(placed, joints, top, tol))))
            for i, g in zip(idx, placed):
                k_, _g, note, loops = out[i]
                out[i] = (k_, g, "; ".join(x for x in (note, extra) if x), loops)
    return out


# ---------------------------------------------------------------------------- history

OPT_KEYS = ("keep_ratio", "cv_mode", "min_degree", "scale_u", "scale_v", "slide_u", "slide_v", "mirror", "rotation",
            "flip_side", "vector")
NEW_DEFAULTS = {"keep_continuity": False, "continuity": "G1", "shrink_to_trim": False}    # stored only when set (k2)


def _world(name):
    """A reference's world tuple: a surface's, or a curve's (curve references)."""
    from .surftools import curve_world, surface_world
    o = bpy.data.objects.get(name)
    if o is None:
        raise ValueError(f"the reference {name} is missing")
    return curve_world(o) if "sc_curve" in o else surface_world(name)


def _names(ref):
    """The source reference's names: one name, or a JSON list (several tangent continuous references)."""
    if ref.startswith("["):
        try:
            return [str(n) for n in json.loads(ref)]
        except ValueError:
            pass
    return [ref] if ref else []


def target_world(target):
    """The target: one name, or a list of names joined into one (Multiple Outputs off: a surface quilt or a curve
    chain). The source reference likewise (several tangent continuous references)."""
    if isinstance(target, list):
        o = bpy.data.objects.get(target[0]) if target else None
        return group_world(target, o is not None and "sc_curve" in o)
    return _world(target)


def source_tuple(o, shrink):
    """A source object as (kind, world tuple[, trim loops when Shrink to Trim]) for feature_modify."""
    from .importing import TRIM_KEY
    from .surftools import curve_world, surface_world
    if "sc_curve" in o:
        return ("C", curve_world(o))
    if shrink and TRIM_KEY in o:
        return ("S", surface_world(o.name), json.loads(o[TRIM_KEY])["loops"])
    return ("S", surface_world(o.name))


def compute(spec, own):
    """The copy of spec["own"] (history): the whole feature placed again (its box depends on all of it); (kind, tuple,
    note, trim loops when Shrink to Trim cut the source, else None)."""
    ref, tgt = target_world(spec["reference"]), target_world(spec["target"])
    srcs = []
    for n in spec["feature"]:
        o = bpy.data.objects.get(n)
        if o is None:
            raise ValueError(f"the source object {n} is missing")
        srcs.append(source_tuple(o, spec.get("shrink_to_trim")))
    if spec.get("vector") == "PICKED":          # the construction vector's present direction while it exists
        from .curveedit import picked_vector_axis
        try:
            spec = dict(spec, dir=list(picked_vector_axis(spec.get("picked_vector"))))
        except ValueError:
            pass
    res = feature_modify(ref, tgt, srcs, spec)
    return res[spec["feature"].index(own)]


def update_curve(ob, spec):
    from .curveedit import replace_curve
    replace_curve(ob, compute(spec, spec["own"])[1])


# ---------------------------------------------------------------------------- the operator

def _plain(v):
    """An option's value for JSON (vectors as lists)."""
    return [float(x) for x in v] if hasattr(v, "__len__") and not isinstance(v, str) else v


class SURFCORE_OT_feature_modifier(bpy.types.Operator):
    """Feature Modifier: takes a source object, either curves or surfaces, and makes one or more deformed copies based on
    the difference in shape and CV distribution between a source surface and a target surface(s)"""
    bl_idname = "surfcore.feature_modifier"
    bl_label = "Feature Modifier"
    bl_options = {'REGISTER', 'UNDO'}

    feature: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    source_reference: StringProperty(name="Source Reference", default="", options={'HIDDEN', 'SKIP_SAVE'})
    targets: StringProperty(name="Target References", default="", options={'HIDDEN', 'SKIP_SAVE'})
    keep_ratio: BoolProperty(name="Keep Ratio", default=False,
                             description="Maintains the original proportions of the source geometry (off: the source "
                                         "objects are deformed to match the target)")
    multiple_outputs: BoolProperty(name="Multiple Outputs", default=True,
                                   description="The source object is applied to each separate surface selected for the "
                                               "Target Reference (off: the targets joined into one surface, one output)")
    keep_continuity: BoolProperty(name="Keep Continuity", default=False,
                                  description="An edge of a source surface lying on the source reference keeps its "
                                              "continuity with it on the target (up to the continuity below)")
    continuity: EnumProperty(name="Continuity", default="G1", items=[
        ("G1", "G1", "Position and tangent"), ("G2", "G2", "Position, tangent and curvature")])
    shrink_to_trim: BoolProperty(name="Shrink to Trim", default=False,
                                 description="Trimmed source surfaces are shrunk to their trim boundary first")
    cv_mode: BoolProperty(name="CV Mode", default=False,
                          description="The structure of the original surface is used as input; each CV is moved (off: "
                                      "the structure fitted to the placed geometry)")
    min_degree: IntProperty(name="Min. Degree", default=3, min=1, max=9,
                            description="Lower degrees are raised to it (adds CVs)")
    lock_scale: BoolProperty(name="Lock Scale Controls", default=False,
                             description="Scale in V keeps the value of Scale in U")
    scale_u: FloatProperty(name="Scale in U", default=1.0, min=0.001, soft_max=3.0, precision=4,
                           description="Scales the output geometry (1: unchanged); not larger than the target")
    scale_v: FloatProperty(name="Scale in V", default=1.0, min=0.001, soft_max=3.0, precision=4,
                           description="Scales the output geometry (1: unchanged); not larger than the target")
    lock_slide: BoolProperty(name="Lock Slide Controls", default=False,
                             description="Slide in V keeps the value of Slide in U")
    slide_u: FloatProperty(name="Slide in U", default=0.0, min=-1.0, max=1.0, precision=4,
                           description="Moves the output geometry on the target surface (-1 to +1, 0: unchanged)")
    slide_v: FloatProperty(name="Slide in V", default=0.0, min=-1.0, max=1.0, precision=4,
                           description="Moves the output geometry on the target surface (-1 to +1, 0: unchanged)")
    mirror: BoolProperty(name="Mirror", default=False,
                         description="Mirror the source reference geometry, which changes the direction of the "
                                     "geometry on the target")
    rotation: EnumProperty(name="Rotation", default="0", items=[
        ("0", "0", "Unturned"), ("90", "+90 deg", "Turned by +90 degrees"), ("180", "180 deg", "Turned by 180 degrees"),
        ("270", "-90 deg", "Turned by -90 degrees")])
    flip_side: BoolProperty(name="Flip Side", default=False,
                            description="Places the geometry on the opposite normal direction")
    vector: EnumProperty(name="Vector Options", default="NORMAL", items=[
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""), ("VIEW", "View", "The view direction"),
        ("PICKED", "Picked", "A construction vector"), ("NORMAL", "Normal", "The surfaces' normals (Alias default)"),
        ("MANIP", "Manip", "Selected automatically when you manually modify a manipulator in the view")])
    picked_vector: StringProperty(name="Picked Vector", default="",
                                  description="The construction vector (Construction > Vector) giving the direction")
    sc_view: FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    refresh_vector: BoolProperty(name="Refresh Vector", default=False, options={'SKIP_SAVE'},
                                 description="Update the vector if the view has been modified (View)")
    retain_vector: BoolProperty(name="Retain Vector", default=False, options={'SKIP_SAVE'},
                                description="Converts the selected X, Y, Z or View direction to an independent vector in "
                                            "the scene; the tool then uses it as Picked")
    sc_retained: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    sc_manip: FloatVectorProperty(size=3, default=(0.0, 0.0, 1.0), options={'HIDDEN', 'SKIP_SAVE'})
    create_vector: BoolProperty(name="Create Vector", default=False, options={'SKIP_SAVE'},
                                description="Create a vector by selecting two points, or select an existing vector, "
                                            "followed by Accept (Enter)")
    reset_all: BoolProperty(name="Reset All", default=False, options={'SKIP_SAVE'},
                            description="Sets every option back to its default")
    auto_update: BoolProperty(name="Auto Update", default=True,
                              description="Automatically updates the copies as you change settings; off: only when "
                                          "Update is pressed (Alias' pref mo_feature_modifier_auto_recalc: on)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    history: BoolProperty(name="Create History", default=True,
                          description="The copies follow when the sources or the references change (Alias default)")
    continuity_check: BoolProperty(name="Continuity Check", default=False,
                                   description="After building, continuity locators where the new surfaces meet each "
                                               "other and the targets (Alias' pref "
                                               "mo_feature_modifier_check_continuity: off)")

    def sc_then_pick(self, context):
        if self.source_reference and self.targets:
            return None
        return "pick the source reference (a surface or a curve, or several tangent continuous ones), then Space"

    def sc_second_take(self, context, obs):
        from . import is_surface
        from .curves import is_sc_curve
        from .prompts import set_status
        surfs = [o for o in obs if is_surface(o) or is_sc_curve(o)]
        if not self.source_reference:
            if not surfs or len({is_sc_curve(o) for o in surfs}) != 1:
                return False
            if not self.feature:
                self.feature = json.dumps(sorted(self._sc_first))
            # one reference by its name; several (tangent continuous, taken as one) as a JSON list
            self.source_reference = surfs[0].name if len(surfs) == 1 else json.dumps([o.name for o in surfs])
            self._sc_first = set(self._sc_first) | {o.name for o in surfs}
            self._sc_then = "pick the target references (surfaces, or curves for a curve reference), then Space"
            set_status(context, f"{self.bl_label}: {self._sc_then}.   Esc: cancel")
            return False
        if not surfs:
            return False
        self.targets = json.dumps([o.name for o in surfs])
        return True

    def draw(self, context):
        L = self.layout
        L.label(text="Options")
        L.prop(self, "keep_ratio")
        L.prop(self, "multiple_outputs")
        L.prop(self, "keep_continuity")
        row = L.row()
        row.enabled = self.keep_continuity
        row.prop(self, "continuity", expand=True)
        L.prop(self, "cv_mode")
        L.prop(self, "shrink_to_trim")
        L.prop(self, "min_degree")
        L.label(text="Transform Options")
        L.prop(self, "lock_scale")
        L.prop(self, "scale_u")
        row = L.row()
        row.enabled = not self.lock_scale
        row.prop(self, "scale_v")
        L.prop(self, "lock_slide")
        L.prop(self, "slide_u")
        row = L.row()
        row.enabled = not self.lock_slide
        row.prop(self, "slide_v")
        L.prop(self, "mirror")
        L.prop(self, "rotation")
        L.prop(self, "flip_side")
        L.prop(self, "reset_all", toggle=True)
        L.label(text="Vector Options")
        L.prop(self, "vector")
        if self.vector == "PICKED":
            L.prop_search(self, "picked_vector", context.scene, "objects")
        row = L.row()
        if self.vector == "VIEW":
            row.prop(self, "refresh_vector", toggle=True)
        if self.vector in ("X", "Y", "Z", "VIEW"):
            row.prop(self, "retain_vector", toggle=True)
        row.prop(self, "create_vector", toggle=True)
        L.label(text="Control Options")
        row = L.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)
        L.prop(self, "history")
        L.prop(self, "continuity_check")

    def opts(self):
        o = {k: getattr(self, k) for k in OPT_KEYS}
        o["placing"] = "ALIAS"                      # Mirror and Flip Side as Alias 2027.1; older histories keep their own
        o["rotation"] = int(self.rotation)
        if self.lock_scale:
            o["scale_v"] = self.scale_u
        if self.lock_slide:
            o["slide_v"] = self.slide_u
        for k in NEW_DEFAULTS:                      # only when set: older histories and their results stay as they were
            if getattr(self, k) != NEW_DEFAULTS[k]:
                o[k] = getattr(self, k)
        if self.keep_continuity:                    # also between the copies (o2): only new runs, older histories unchanged
            o["between"] = True
            o["joints"] = 2                         # g3: G2 between patches, corners consistent
        if self.vector == "VIEW":
            o["dir"] = list(self.sc_view) if any(self.sc_view) else [0.0, 0.0, -1.0]
        elif self.vector == "PICKED":
            from .curveedit import picked_vector_axis
            o["dir"], o["picked_vector"] = list(picked_vector_axis(self.picked_vector)), self.picked_vector
        elif self.vector == "MANIP":                # g3: set with the manipulator in the view
            o["dir"] = list(self.sc_manip) if any(self.sc_manip) else [0.0, 0.0, 1.0]
        return o

    def _reset(self):
        """Reset All: every option at its default."""
        keep = {"feature", "source_reference", "targets", "sc_view", "picked_vector", "sc_retained", "sc_applied", "sc_manip"}
        for name, d in SURFCORE_OT_feature_modifier.__annotations__.items():
            kw = getattr(d, "keywords", {})
            if name not in keep and "default" in kw:
                setattr(self, name, kw["default"])

    OPTIONS = ("keep_ratio", "multiple_outputs", "keep_continuity", "continuity", "shrink_to_trim", "cv_mode", "min_degree",
               "lock_scale", "scale_u", "scale_v", "lock_slide", "slide_u", "slide_v", "mirror", "rotation", "flip_side",
               "vector", "picked_vector", "sc_manip", "history", "continuity_check")

    def execute(self, context):
        """Auto Update off: changed options wait for Update (as Ball Corner)."""
        now = {k: _plain(getattr(self, k)) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied and not self.reset_all:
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
            self.sc_applied = json.dumps({k: _plain(getattr(self, k)) for k in self.OPTIONS})
        self.update = False
        if hold and now != hold:
            self.report({'INFO'}, "Feature Modifier: options changed; press Update to apply them (Auto Update off)")
        return res

    def _vector_setup(self, context):
        """Refresh Vector (View: the present view) and Retain Vector (the direction as a construction vector, then
        Picked; made again after the options window's undo)."""
        rv3d = getattr(context, "region_data", None)
        if self.vector == "VIEW" and rv3d is not None and (self.refresh_vector or not any(self.sc_view)):
            v = rv3d.view_rotation.to_matrix().col[2]
            self.sc_view = (-v[0], -v[1], -v[2])
        self.refresh_vector = False
        if self.retain_vector and self.vector in ("X", "Y", "Z", "VIEW"):
            d = VECTORS.get(self.vector) or (tuple(self.sc_view) if any(self.sc_view) else (0.0, 0.0, -1.0))
            refs = [bpy.data.objects.get(n) for n in _names(self.source_reference)]
            at = refs[0].matrix_world.translation if refs and refs[0] is not None else (0.0, 0.0, 0.0)
            self.sc_retained = json.dumps({"at": [float(x) for x in at], "dir": [float(x) for x in d]})
            self.vector = "PICKED"
        self.retain_vector = False
        if self.vector == "PICKED" and self.sc_retained:
            info = json.loads(self.sc_retained)
            ob = bpy.data.objects.get(info.get("name", ""))
            if ob is None or ob.get("sc_construction") != "VECTOR":
                from .construct import build
                from .units import mm_per_unit
                a = np.array(info["at"])
                d = np.array(info["dir"]) / max(np.linalg.norm(info["dir"]), 1e-300)
                ob = build(context, "VECTOR", [tuple(a), tuple(a + d * 100.0 / mm_per_unit())])
                info["name"] = ob.name
                self.sc_retained = json.dumps(info)
            self.picked_vector = ob.name

    def _execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .curveedit import new_curve
        from .importing import TRIM_KEY
        from .prompts import _picked_inputs
        from .surfedit import _select
        from .surftools import BUILD_KEY, make_or_update
        context.view_layer.update()
        if self.reset_all:
            self._reset()
        names = json.loads(self.feature or "[]") or [o.name for o in _picked_inputs(context)]
        self._vector_setup(context)                 # (Retain Vector changes the selection)
        rnames = _names(self.source_reference)
        rs = [bpy.data.objects.get(n) for n in rnames]
        ref = rs[0] if rs and all(o is not None for o in rs) else None
        curve_ref = ref is not None and is_sc_curve(ref)
        kind_ok = is_sc_curve if curve_ref else is_surface
        tgts = [bpy.data.objects.get(n) for n in json.loads(self.targets or "[]")]
        tgts = [o for o in tgts if o is not None and kind_ok(o)]
        if ref is None or not all(kind_ok(o) for o in rs) or not tgts:
            self.report({'INFO'}, "Feature Modifier: pick the source objects, Space, the source reference, Space, the "
                                  "target references, Space")
            return {'CANCELLED'}
        if any(TRIM_KEY in o for o in rs):
            self.report({'WARNING'}, "Feature Modifier: Trimmed surfaces cannot be used as a reference source.")
            return {'CANCELLED'}
        ref_spec = rnames[0] if len(rnames) == 1 else list(rnames)
        try:
            ref_world = target_world(ref_spec)
        except ValueError as e:
            self.report({'WARNING'}, f"Feature Modifier: source references: {e}")
            return {'CANCELLED'}
        try:
            opts = self.opts()
        except ValueError as e:
            self.report({'WARNING'}, f"Feature Modifier: {e}")
            return {'CANCELLED'}
        skip = set(rnames) | {o.name for o in tgts}
        feature = [bpy.data.objects[n] for n in names if n in bpy.data.objects and n not in skip]
        feature = [o for o in feature if is_surface(o) or is_sc_curve(o)]
        if not feature:
            self.report({'INFO'}, "Feature Modifier: pick the source objects (curves or surfaces) first")
            return {'CANCELLED'}
        self.feature = json.dumps([o.name for o in feature])
        srcs = [source_tuple(o, opts.get("shrink_to_trim")) for o in feature]
        made, notes = [], []
        groups = [[t] for t in tgts] if self.multiple_outputs or len(tgts) == 1 else [tgts]
        for grp in groups:                      # Multiple Outputs off: one output over all targets joined
            target = grp[0].name if len(grp) == 1 else [t.name for t in grp]
            refs = list(rnames) + [t.name for t in grp]
            base = {"reference": ref_spec, "target": target, "feature": [o.name for o in feature],
                    "surfaces": ([] if curve_ref else refs) + [o.name for o in feature if is_surface(o)],
                    "curves": (refs if curve_ref else []) + [o.name for o in feature if not is_surface(o)], **opts}
            try:
                res = feature_modify(ref_world, target_world(target), srcs, opts)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Feature Modifier: {', '.join(t.name for t in grp)}: {e}")
                continue
            for o, (kind, g, note, _loops) in zip(feature, res):
                if note:
                    notes.append(f"{o.name}: {note}")
                if kind == "C":
                    ob = new_curve(context, o.name + "_feature", g, o)
                    if self.history:
                        ob[BUILD_KEY] = json.dumps(dict(base, tool="FEATUREMOD_CURVE", own=o.name))
                else:
                    ob = make_or_update(None, dict(base, tool="FEATUREMOD", own=o.name), o.name + "_feature",
                                        o.users_collection)
                    if not self.history:
                        del ob[BUILD_KEY]
                made.append(ob)
        if made and self.continuity_check:      # Control Options > Continuity Check: between the copies and the targets
            from .diagnose import continuity_locator
            new_s = [o for o in made if "sc_surface" in o]
            summary = continuity_locator(context, new_s + [t for t in tgts if is_surface(t)],
                                         "G2" if self.keep_continuity and self.continuity == "G2" else "G1") \
                if new_s else None
            notes.append("Continuity Check: " + (summary or "the new surfaces meet nothing"))
        if made:
            _select(context, made)
        if made and self.history and (self.options.is_invoke or self.options.is_repeat) \
                and (self.create_vector or self.vector != "NORMAL"):
            from .featman import start_later            # the vector's manipulator (Manip) / Create Vector in the view
            start_later(made[0].name, self.create_vector)
        self.create_vector = False
        self.report({'INFO'}, f"Feature Modifier: {len(made)} object(s) on {len(tgts)} target(s)"
                    + ("; " + "; ".join(sorted(set(notes))) if notes else ""))
        return {'FINISHED'} if made else {'CANCELLED'}


CLASSES = (SURFCORE_OT_feature_modifier,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
