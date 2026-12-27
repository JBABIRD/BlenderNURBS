# SPDX-License-Identifier: GPL-3.0-or-later
"""Square as Alias 2027.1 builds it (alias_check/SQUARE_2027.md): Boundary Blend, G1 boundaries with Blend Type Linear and Cubic, Influence, Max. New
Spans, Colinear. Used when the history holds "rule": "ALIAS2027"; older histories keep surftools.square_blend / square_continuity. numpy only besides the core.

Nets are arrays (nu, nv, 3) on knots over 0 .. 1; boundaries: "V0" (v = 0, along u), "U1", "V1", "U0"."""
import numpy as np

from .railrule import greville, share, sites

MAX_NEW = 10                    # Alias: Max. New Spans per boundary
TOL = 0.1                       # degrees: Alias' tangent tolerance
SAMPLES = 1001                  # where the angle along a boundary is looked at
FADE = 11                       # Linear: a boundary's change of tangent reaches at most that many CV rows inwards


def _basis(k, d, x):
    """B-spline basis values (rows: x) on the clamped knots k, for many x at once"""
    k, x = np.asarray(k, dtype=np.float64), np.asarray(x, dtype=np.float64)
    n = len(k) - d - 1
    s = np.clip(np.searchsorted(k, x, side="right") - 1, d, n - 1)
    N = np.zeros((len(x), d + 1))
    N[:, 0] = 1.0
    for q in range(1, d + 1):
        saved = np.zeros(len(x))
        for r in range(q):
            hi, lo = k[s + r + 1], k[s + 1 - q + r]
            t = N[:, r] / (hi - lo)
            N[:, r] = saved + (hi - x) * t
            saved = (x - lo) * t
        N[:, q] = saved
    out = np.zeros((len(x), n))
    out[np.arange(len(x))[:, None], s[:, None] - d + np.arange(d + 1)] = N
    return out


def _solve(A, X):
    return np.linalg.solve(A, X.reshape(len(X), -1)).reshape(X.shape)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-300)


def _dot(a, b):
    return np.sum(a * b, axis=-1)


def _flip(k):
    return 1.0 - np.asarray(k)[::-1]


class Net:
    """a surface over 0 .. 1 x 0 .. 1"""
    def __init__(self, P, ku, kv, du, dv):
        self.P, self.k, self.d = np.array(P, dtype=np.float64), [np.asarray(ku, float), np.asarray(kv, float)], (du, dv)

    @classmethod
    def of(cls, S):
        du, dv, ku, kv, nu, nv, sp, _w = S
        ku, kv = np.array(ku, dtype=np.float64), np.array(kv, dtype=np.float64)
        return cls(np.array(sp, dtype=np.float64).reshape(nu, nv, 3), (ku - ku[0]) / (ku[-1] - ku[0]), (kv - kv[0]) / (kv[-1] - kv[0]), du, dv)

    def surface(self, like):
        """back on the parameter range of the surface it was made from"""
        r = [[float(a[0] + (a[-1] - a[0]) * t) for t in k] for a, k in ((like[2], self.k[0]), (like[3], self.k[1]))]
        nu, nv = self.P.shape[:2]
        return (*self.d, *r, nu, nv, [tuple(map(float, p)) for p in self.P.reshape(-1, 3)], None)

    def copy(self):
        return Net(self.P, *self.k, *self.d)

    def insert(self, a, new):
        """knots `new` inserted along a (0: u, 1: v), the shape kept"""
        d, k0 = self.d[a], self.k[a]
        k1 = np.sort(np.r_[k0, new])
        g = greville(k1, d)
        P = self.P if a == 0 else self.P.transpose(1, 0, 2)
        X = _basis(k0, d, g) @ P.reshape(len(P), -1)
        Q = _solve(_basis(k1, d, g), X).reshape(len(g), P.shape[1], 3)
        self.P, self.k[a] = Q if a == 0 else Q.transpose(1, 0, 2), k1


def _along(e):
    return 0 if e[0] == "V" else 1


def _rows(P, e):
    """a view of the net with the CVs along the boundary e first, the rows going inwards second"""
    P = P if e[0] == "V" else P.transpose(1, 0, 2)
    return P if e[1] == "0" else P[:, ::-1]


def coons(S, first, blend_13=0.5, blend_24=0.5):
    """The Coons patch between the four boundary rows of S (degree 3 at least), its blending functions cubics through 1/2 at the Boundary Blend
    values. first: which boundary of S is Boundary 1 and Boundary 2 ("V0", "U1" ..)."""
    N = Net.of(S)
    f = {}
    for e, b in zip(first, (blend_13, blend_24)):
        f[1 - _along(e)] = b if e[1] == "0" else 1.0 - b
    gu, gv = greville(N.k[0], N.d[0]), greville(N.k[1], N.d[1])
    G, F = share(gu, f[0])[:, None, None], share(gv, f[1])[None, :, None]
    bu, bv = _basis(N.k[0], N.d[0], gu), _basis(N.k[1], N.d[1], gv)
    P = N.P
    c0, c1 = (bu @ P[:, 0])[:, None], (bu @ P[:, -1])[:, None]
    e0, e1 = (bv @ P[0])[None], (bv @ P[-1])[None]
    X = (1 - F) * c0 + F * c1 + (1 - G) * e0 + G * e1 - ((1 - G) * (1 - F) * P[0, 0] + G * (1 - F) * P[-1, 0] + (1 - G) * F * P[0, -1] + G * F * P[-1, -1])
    Q = _solve(bv, _solve(bu, X).transpose(1, 0, 2)).transpose(1, 0, 2)
    Q[:, 0], Q[:, -1], Q[0], Q[-1] = P[:, 0], P[:, -1], P[0], P[-1]
    return Net(Q, *N.k, *N.d).surface(S)


def explicit(S, first, deg_u, deg_v, spans_u, spans_v):
    """Explicit Control: the Coons patch S on evenly spaced knots, U along Boundary 1 (the edge `first` of S); None where these do not hold its
    boundaries (Alias refits those by a rule of its own, not known)"""
    N, along = Net.of(S), _along(first)
    dn = (deg_u, deg_v) if along == 0 else (deg_v, deg_u)
    sp = (spans_u, spans_v) if along == 0 else (spans_v, spans_u)
    kn = [np.r_[[0.0] * d, np.linspace(0.0, 1.0, n + 1), [1.0] * d] for d, n in zip(dn, sp)]
    P = N.P
    for a in (0, 1):
        g = greville(kn[a], dn[a])
        P = _solve(_basis(kn[a], dn[a], g), np.tensordot(_basis(N.k[a], N.d[a], g), P, 1)).transpose(1, 0, 2)
    M = Net(P, *kn, *dn)
    x = np.linspace(0.0, 1.0, 101)
    for e in ("U0", "U1", "V0", "V1"):
        a = _along(e)
        off = _basis(kn[a], dn[a], x) @ _rows(M.P, e)[:, 0] - _basis(N.k[a], N.d[a], x) @ _rows(N.P, e)[:, 0]
        if np.linalg.norm(off, axis=1).max() > 1e-7 * np.ptp(N.P.reshape(-1, 3), axis=0).max():
            return None
    return M.surface(S)


class Neighbour:
    """the surface a boundary is tangent to: its normals and cross directions at parameters of the boundary"""
    def __init__(self, sc, M, edge, curve):
        self.sc, self.M, self.edge, self.curve = sc, M, edge, curve     # curve: t (array) -> points of the boundary
        du, dv, ku, kv = M[:4]
        self.dom = (ku[du], ku[-du - 1], kv[dv], kv[-dv - 1])
        self.size = max(np.ptp(np.array(M[6], dtype=np.float64), axis=0).max(), 1e-300)
        ends = curve(np.array([0.0, 1.0]))
        p = np.array(sc.surface_eval(M, [self._uv(0.0), self._uv(1.0)])[0])
        self.back = np.linalg.norm(p[0] - ends[0]) + np.linalg.norm(p[1] - ends[1]) > np.linalg.norm(p[1] - ends[0]) + np.linalg.norm(p[0] - ends[1])

    def _uv(self, t):
        u0, u1, v0, v1 = self.dom
        if self.edge[0] == "V":
            return float(u0 + (u1 - u0) * t), float(v0 if self.edge == "V0" else v1)
        return float(u0 if self.edge == "U0" else u1), float(v0 + (v1 - v0) * t)

    def at(self, ts):
        """(normals, cross directions, not scaled) at the boundary's parameters ts: by the edge's own parameter where that is the same point (an edge
        taken as it is), else at the closest point"""
        pts = self.curve(ts)
        uvs = [self._uv(1.0 - t if self.back else t) for t in ts]
        P = np.array(self.sc.surface_eval(self.M, uvs)[0])
        far = np.linalg.norm(P - pts, axis=1) > 1e-7 * self.size
        for i in np.nonzero(far)[0]:
            uvs[i] = tuple(self.sc.surface_closest(self.M, tuple(map(float, pts[i])))[:2])
        n, y = [], []
        for u, v in uvs:
            D = self.sc.surface_derivs(self.M, float(u), float(v), 1)
            su, sv = np.array(D[1][0], dtype=np.float64), np.array(D[0][1], dtype=np.float64)
            n.append(np.cross(su, sv))
            y.append(sv if self.edge[0] == "V" else su)
        return _unit(np.array(n)), _unit(np.array(y))


class Tangent:
    """The net C (a Coons patch) made tangent to its neighbours. sides: {boundary: Neighbour}; influence: per direction, 0: between the boundaries
    U0 and U1, 1: between V0 and V1. held: boundaries at G0 Position; the others without a continuity (Free Boundary) move where a tangent
    boundary beside them needs it."""
    def __init__(self, C, sides, cubic=False, influence=(1.0, 1.0), colinear=(), max_new=MAX_NEW, at_middle=True, held=()):
        self.C, self.N, self.sides, self.held = C, C.copy(), sides, set(held)
        self.cubic, self.influence, self.colinear, self.max_new, self.at_middle = cubic, influence, set(colinear), max_new, at_middle
        x = np.linspace(0.0, 1.0, SAMPLES)
        self.x, self.goal, self.cache = x, {}, {}
        for e, nb in sides.items():
            a, row = _along(e), _rows(C.P, e)[:, 0]
            k, d = C.k[a], C.d[a]
            q = (d * np.diff(row, axis=0).T / (k[d + 1:-1] - k[1:-d - 1])).T
            self.goal[e] = nb.at(x)[0], _basis(k[1:-1], d - 1, x) @ q       # normals of the neighbour, the boundary's direction
        self.added = {e: 0 for e in sides}

    def _step(self, e):
        k, d = self.N.k[1 - _along(e)], self.N.d[1 - _along(e)]
        return (k[d + 1] - k[1]) / d if e[1] == "0" else (k[-2] - k[-d - 2]) / d

    def _cross(self, e, B):
        V = _rows(self.N.P, e)
        return B @ (V[:, 1] - V[:, 0]) / self._step(e)

    def _row(self, e):
        """the second CV row: the derivative across the boundary, at the sites, laid into the neighbour's tangent plane (Colinear: onto the neighbour's
        own direction there)"""
        a = _along(e)
        k, d = self.N.k[a], self.N.d[a]
        g = np.asarray(sites(k, d))
        key = e, tuple(np.round(g, 14))
        if key not in self.cache:
            self.cache[key] = self.sides[e].at(g)
        n, y = self.cache[key]
        B = _basis(k, d, g)
        T = self._cross(e, B)
        T = _dot(T, y)[:, None] * y if e in self.colinear else T - _dot(T, n)[:, None] * n
        return _rows(self.N.P, e)[:, 0] + _solve(B, T) * self._step(e)

    def angles(self, e):
        n, t = self.goal[e]
        a = _along(e)
        T = self._cross(e, _basis(self.N.k[a], self.N.d[a], self.x))
        return np.degrees(np.arcsin(np.clip(np.linalg.norm(np.cross(_unit(np.cross(t, T)), n), axis=1), 0.0, 1.0)))

    def free_ends(self):
        """Free Boundary: the second CV of a boundary beside a tangent one goes into its tangent plane. Returns whether one moved."""
        moved = False
        for e, r in [(e, self._row(e)) for e in self.sides]:
            V = _rows(self.N.P, e)
            for x, i in (("0", 0), ("1", -1)):
                b = ("U" if e[0] == "V" else "V") + x
                if b not in self.sides and b not in self.held and np.linalg.norm(V[i, 1] - r[i]) > 1e-9 * np.ptp(self.C.P.reshape(-1, 3), axis=0).max():
                    V[i, 1] = r[i]
                    moved = True
        return moved

    def _set(self):
        R = {e: self._row(e) for e in self.sides}
        P = self.N.P
        for e, r in R.items():
            _rows(P, e)[1:-1, 1] = r[1:-1]
        for u in (0, 1):                        # the CV two boundaries share
            for v in (0, 1):
                a, b = f"V{v}", f"U{u}"
                if a in R and b in R:
                    p, q = R[a][-2 if u else 1], R[b][-2 if v else 1]
                    ca, cb = a in self.colinear, b in self.colinear
                    P[-2 if u else 1, -2 if v else 1] = (p + q) / 2.0 if ca == cb else p if ca else q
        self._fill()

    def _fill(self):
        """the CVs inside the first ring: what the ring was moved by from the Coons patch, fading out"""
        P, C = self.N.P, self.C.P
        n, m = P.shape[:2]
        if n < 5 or m < 5:
            return
        inner = slice(2, n - 2), slice(2, m - 2)
        if not self.cubic:
            f = lambda c: np.clip(1.0 - (np.arange(c) - 1) / min(max(c - 3, 1), FADE), 0.0, 1.0) ** 3
            a, b = f(n)[:, None, None], f(m)[None, :, None]
            D = P - C
            E = a * D[1:2] + a[::-1] * D[n - 2:n - 1] + b * D[:, 1:2] + b[:, ::-1] * D[:, m - 2:m - 1]
            P[inner] = (C + E)[inner]
            return
        # Hermite lofts across u and across v, weighted by the Influence values; a boundary without a continuity counts as it is
        D, i = P - C, {"U": self.influence[0], "V": self.influence[1]}
        w = {e: i[e[0]] if e in self.sides else 1.0 for e in ("U0", "U1", "V0", "V1")}
        hu, hv = self._hermite(0), self._hermite(1)
        fu = {"U0": hu[:, 2] / hu[1, 2], "U1": hu[:, 3] / hu[-2, 3]}
        fv = {"V0": hv[:, 2] / hv[1, 2], "V1": hv[:, 3] / hv[-2, 3]}
        X = self._base(C, hu, hv, *(i[c] if c + "0" in self.sides or c + "1" in self.sides else 1.0 for c in "UV"))
        for e, f in fu.items():
            X = X + w[e] * f[:, None, None] * D[[1 if e == "U0" else n - 2]]
        for e, f in fv.items():
            X = X + w[e] * f[None, :, None] * D[:, [1 if e == "V0" else m - 2]]
        for eu, a in fu.items():
            for ev, b in fv.items():
                X = X - (w[eu] + w[ev] - 1.0) * (a[:, None] * b)[..., None] * D[1 if eu == "U0" else n - 2, 1 if ev == "V0" else m - 2]
        P[inner] = X[inner]

    def _hermite(self, a):
        """CVs (columns) of the four cubic Hermite functions along a: value at 0, at 1, slope at 0, at 1"""
        k, d = self.N.k[a], self.N.d[a]
        g = greville(k, d)
        return np.linalg.solve(_basis(k, d, g), np.stack([2 * g ** 3 - 3 * g * g + 1, 3 * g * g - 2 * g ** 3, g ** 3 - 2 * g * g + g, g ** 3 - g * g], axis=1))

    def _base(self, C, hu, hv, iu, iv):
        """the Coons patch as the sum of its Hermite lofts across u and across v less the bicubic patch they share, the lofts weighted"""
        if iu == 1.0 and iv == 1.0:
            return C.copy()

        def loft(X, h, a):
            k, d = self.N.k[a], self.N.d[a]
            d0, d1 = d * (X[1] - X[0]) / (k[d + 1] - k[1]), d * (X[-1] - X[-2]) / (k[-2] - k[-d - 2])
            return np.einsum("ia,ajc->ijc", h, np.stack([X[0], X[-1], d0, d1]))
        U = loft(C, hu, 0)
        V = loft(C.transpose(1, 0, 2), hv, 1).transpose(1, 0, 2)
        W = loft(V, hu, 0)
        return C + (iu - 1.0) * (U - W) + (iv - 1.0) * (V - W)

    def _new_knot(self, e, a, ang):
        d, k = self.N.d[a], self.N.k[a]
        br = np.unique(np.round(k[d:len(k) - d], 14))
        t = float(self.x[int(np.argmax(ang))])
        j = min(int(np.searchsorted(br, t, side="right")) - 1, len(br) - 2)
        lo, hi = br[j], br[j + 1]
        if not self.at_middle and lo + 0.05 * (hi - lo) < t < hi - 0.05 * (hi - lo):
            return t
        return (lo + hi) / 2.0

    def run(self):
        """{boundary: largest angle in degrees}; every boundary over the tolerance gets a knot in the middle of its worst span, and all is done again"""
        while True:
            self._set()
            left, new = {}, ([], [])
            for e in self.sides:
                ang = self.angles(e)
                left[e] = float(ang.max())
                if left[e] > TOL and self.added[e] < self.max_new:
                    a = _along(e)
                    self.added[e] += 1
                    t = self._new_knot(e, a, ang)
                    if not any(abs(t - x) < 1e-9 for x in new[a]):
                        new[a].append(t)
            if not new[0] and not new[1]:
                return left
            for a in (0, 1):
                if new[a]:
                    self.N.insert(a, new[a])
                    self.C.insert(a, new[a])


def covers(S, spec, want):
    """the cases compared with Alias: polynomial, degree 3 or more, only G1 Tangent boundaries"""
    return spec.get("rule") == "ALIAS2027" and S[0] >= 3 and S[1] >= 3 and (S[7] is None or all(abs(w - 1.0) < 1e-12 for w in S[7])) \
        and all(lv == "G1" for lv in want.values())


def boundary_curve(S, e):
    """t (0 .. 1) -> points on the boundary e of S"""
    N = Net.of(S)
    a = _along(e)
    row = np.array(_rows(N.P, e)[:, 0])
    return lambda t: _basis(N.k[a], N.d[a], np.asarray(t, dtype=np.float64)) @ row


def tangent(sc, S, first, masters, spec, colinear):
    """S (a Coons patch, or with Explicit Control its rebuilt form) tangent to the neighbours. first: Boundary 1 and 2 as edges of S; masters:
    {edge of S: (surface, its edge)}; colinear: edges of S. Returns (surface, {edge of S: largest angle, degrees})."""
    sides = {e: Neighbour(sc, M, me, boundary_curve(S, e)) for e, (M, me) in masters.items()}
    inf, held = [1.0, 1.0], []
    for e, keys in zip(first, (("cont_b1", "cont_b3"), ("cont_b2", "cont_b4"))):
        held += [b for b, key in zip((e, e[0] + "10"[int(e[1])]), keys) if spec.get(key) == "POSITION"]
    for e, key in zip(first, ("influence_13", "influence_24")):
        inf[1 - _along(e)] = spec.get(key, 1.0)
    more = spec.get("blend_type") == "CUBIC", inf, colinear, spec.get("max_new_spans", MAX_NEW), spec.get("insert_mid", True) is not False, held
    T = Tangent(Net.of(S), sides, *more)
    if T.free_ends():                           # the patch between the boundaries as they are now
        T = Tangent(Net.of(coons(T.N.surface(S), first, spec.get("blend_13", 0.5), spec.get("blend_24", 0.5))), sides, *more)
    left = T.run()
    return T.N.surface(S), left
