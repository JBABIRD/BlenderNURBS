# SPDX-License-Identifier: GPL-3.0-or-later
"""Square as Alias 2027.1 builds it (alias_check/SQUARE_2027.md): Boundary Blend, G1 boundaries with Blend Type Linear and Cubic, Influence, Max. New
Spans, Colinear; G2 boundaries with Linear (class Curvature, key "rule_g2": "ALIAS2027B", before 2026-12-27 "ALIAS2027": other places where a span is added). Used when the history holds "rule": "ALIAS2027"; older histories keep surftools.square_blend / square_continuity. numpy only besides the core.

Nets are arrays (nu, nv, 3) on knots over 0 .. 1; boundaries: "V0" (v = 0, along u), "U1", "V1", "U0"."""
import numpy as np

from .railrule import greville, share, sites

MAX_NEW = 10                    # Alias: Max. New Spans per boundary
TOL = 0.1                       # degrees: Alias' tangent tolerance
SAMPLES = 1001                  # where the angle along a boundary is looked at
CTOL = 0.1                      # Alias: relative curvature difference
CPLACES = 20                    # G2, histories with "rule_g2": "ALIAS2027": places a span where the curvature is looked at (a stand-in, see `Curvature.worst`)
ELEVENTHS = np.arange(12) / 11.0    # G2 since 2026-12-27 ("ALIAS2027B"): where in every span Alias looks at the angle and the curvature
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


def raised(S, deg=5):
    """S with at least the degree `deg` both ways, its shape kept"""
    N = Net.of(S)
    for a in (0, 1):
        d = N.d[a]
        if d >= deg:
            continue
        k = N.k[a]
        x, m = np.unique(np.round(k, 12), return_counts=True)
        new = np.repeat(x, np.minimum(m, d + 1) + deg - d)
        g = greville(new, deg)
        P = _solve(_basis(new, deg, g), np.tensordot(_basis(k, d, g), N.P if a == 0 else N.P.transpose(1, 0, 2), 1))
        N.P, N.k[a] = P if a == 0 else P.transpose(1, 0, 2), new
        N.d = (deg, N.d[1]) if a == 0 else (N.d[0], deg)
    return N.surface(S)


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


    def jet(self, ts):
        """the derivatives of the neighbour at the boundary's parameters: along the edge, across it, second along, mixed, second across"""
        pts, out = self.curve(ts), []
        uvs = [self._uv(1.0 - t if self.back else t) for t in ts]
        P = np.array(self.sc.surface_eval(self.M, uvs)[0])
        for i in np.nonzero(np.linalg.norm(P - pts, axis=1) > 1e-7 * self.size)[0]:
            uvs[i] = tuple(self.sc.surface_closest(self.M, tuple(map(float, pts[i])))[:2])
        for u, v in uvs:
            D = self.sc.surface_derivs(self.M, float(u), float(v), 2)
            q = (D[1][0], D[0][1], D[2][0], D[1][1], D[0][2]) if self.edge[0] == "V" else (D[0][1], D[1][0], D[0][2], D[1][1], D[2][0])
            out.append(q)
        return list(np.array(out, dtype=np.float64).transpose(1, 0, 2))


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


def curvature_sites(k, p):
    """`sites` where a knot may be there several times (degree 5 with the inner knots of cubic edges: three times): the breaks, the parts 1/p, 2/p ..
    of the first and of the last span, and for every further time a knot is there one more beside it, right and left in turn"""
    x, m = np.unique(np.round(k, 12), return_counts=True)
    first = p // 2
    out = list(x)
    for j in range(len(x) - 1):
        h = (x[j + 1] - x[j]) / p
        low = first if j == 0 else m[j] // 2
        high = p - 1 - first if j == len(x) - 2 else (m[j + 1] - 1) // 2
        out += [x[j] + h * i for i in range(1, low + 1)] + [x[j + 1] - h * i for i in range(1, high + 1)]
    g = np.array(sorted(out))
    return g if len(g) == len(k) - p - 1 and np.diff(g).min() > 1e-9 else greville(k, p)


class Curvature(Tangent):
    """Square with G2 Curvature on some boundaries (levels: {boundary: "G1" or "G2"}), Blend Type Linear or Cubic (the same with G2): the second CV row as in Tangent, the third moved
    along the neighbour's normal until the second derivative across has the neighbour's curvature in that direction. C has degree 5 or more."""
    def __init__(self, C, sides, levels, max_new=MAX_NEW, at_middle=True, elevenths=True, held=()):
        super().__init__(C, sides, max_new=max_new, at_middle=at_middle, held=held)
        self.levels, self.jets, self.elevenths = levels, {}, elevenths

    def _steps(self, e):
        a = 1 - _along(e)
        k, d = self.N.k[a] if e[1] == "0" else _flip(self.N.k[a]), self.N.d[a]
        return (k[d + 1] - k[1]) / d, (k[d + 2] - k[2]) / d, (k[d + 1] - k[2]) / (d - 1)

    def _jet(self, e, g):
        key = e, np.asarray(g).tobytes()
        if key not in self.jets:
            self.jets[key] = self.sides[e].jet(g)
        return self.jets[key]

    @staticmethod
    def _goal(J, T):
        """the neighbour's normals and the second derivative along them of a curve on it that leaves with T"""
        X, Y, XX, XY, YY = J
        n = _unit(np.cross(X, Y))
        E, F, G, r, s = _dot(X, X), _dot(X, Y), _dot(Y, Y), _dot(T, X), _dot(T, Y)
        D = np.maximum(E * G - F * F, 1e-300)
        a, b = ((r * G - s * F) / D)[:, None], ((s * E - r * F) / D)[:, None]
        return n, _dot(n, a * a * XX + 2.0 * a * b * XY + b * b * YY)

    def _rows(self, e):
        """the second and for G2 the third CV row"""
        a = _along(e)
        k, d = self.N.k[a], self.N.d[a]
        g = curvature_sites(k, d)
        B, V, J = _basis(k, d, g), _rows(self.N.P, e), self._jet(e, g)
        h1, h2, h = self._steps(e)
        T = B @ (V[:, 1] - V[:, 0]) / h1
        n = _unit(np.cross(J[0], J[1]))
        T = T - _dot(T, n)[:, None] * n
        r1 = V[:, 0] + _solve(B, T) * h1
        if self.levels[e] != "G2":
            return [r1]
        n, q = self._goal(J, T)
        X = B @ V[:, 2]
        X = X + _dot(B @ r1 + (T + (q * h)[:, None] * n) * h2 - X, n)[:, None] * n
        return [r1, _solve(B, X)]

    def free_ends(self):
        """Free Boundary: the second CV, beside a G2 boundary also the third, of a boundary next to one with a continuity goes where that one needs it"""
        moved, size = False, np.ptp(self.C.P.reshape(-1, 3), axis=0).max()
        for e, rows in [(e, self._rows(e)) for e in self.sides]:
            V = _rows(self.N.P, e)
            for x, i in (("0", 0), ("1", -1)):
                if any(("U" if e[0] == "V" else "V") + x in b for b in (self.sides, self.held)):
                    continue
                for j, r in enumerate(rows):
                    if np.linalg.norm(V[i, j + 1] - r[i]) > 1e-9 * size:
                        V[i, j + 1] = r[i]
                        moved = True
        return moved

    def _set(self):
        P = self.N.P
        total, count = np.zeros_like(P), np.zeros_like(P)
        for e, rows in {e: self._rows(e) for e in self.sides}.items():
            for j, r in enumerate(rows):            # a CV two boundaries share: the mean
                _rows(total, e)[1:-1, j + 1] += r[1:-1]
                _rows(count, e)[1:-1, j + 1] += 1.0
        P[count > 0] = (total / np.maximum(count, 1.0))[count > 0]
        self._fill(count[..., 0] > 0)

    def _fill(self, ring):
        """the other CVs: the Coons patch and what the innermost row set along each boundary was moved by, fading out (beside a boundary without a
        continuity two CV rows stay as they are)"""
        P, C, X = self.N.P, self.C.P, self.C.P.copy()
        n, m = P.shape[:2]
        w = {e: (2 if self.levels.get(e, "G2") == "G2" else 1) for e in ("U0", "U1", "V0", "V1")}
        inner = np.zeros((n, m), dtype=bool)
        inner[w["U0"] + 1:n - 1 - w["U1"], w["V0"] + 1:m - 1 - w["V1"]] = True
        for e in self.sides:
            c, r = (m if e[0] == "V" else n), w[e]
            f = np.clip(1.0 - (np.arange(c) - r) / min(max(c - 1 - 2 * r, 1), FADE), 0.0, 1.0) ** 3
            Y = _rows(X, e)
            Y += f[None, :, None] * (_rows(P, e)[:, r] - _rows(C, e)[:, r])[:, None]
        inner &= ~ring
        P[inner] = X[inner]

    def curvature_off(self, e, x, floor=0.0):
        """relative difference of the curvatures across the boundary at x (floor: part of the largest curvature that counts at least)"""
        a = _along(e)
        B, V, J = _basis(self.N.k[a], self.N.d[a], x), _rows(self.N.P, e), self._jet(e, x)
        h1, h2, h = self._steps(e)
        T = B @ (V[:, 1] - V[:, 0]) / h1
        A = (B @ (V[:, 2] - V[:, 1]) / h2 - T) / h
        n, q = self._goal(J, T)
        t = _unit(J[0])
        s = np.maximum(_dot(T, T) - _dot(T, t) ** 2, 1e-300)
        A, q = _dot(A, n) / s, q / s
        return np.abs(A - q) / np.maximum(np.maximum(np.abs(A), np.abs(q)), max(floor * np.abs(q).max(), 1e-12 / self.sides[e].size))

    def beside(self, e, x):
        """at the parameters x of boundary e: the angle to the neighbour (degrees) and the difference of the normal curvatures square to the edge as part of
        their sum (sizes)"""
        a = _along(e)
        k, d = self.N.k[a], self.N.d[a]
        B, V, J = _basis(k, d, x), _rows(self.N.P, e), self._jet(e, x)
        h1, h2, h = self._steps(e)

        def along(row, p, q):                       # the derivative of a CV row: its degree and knots afterwards too
            return (p * np.diff(row, axis=0).T / (q[p + 1:-1] - q[1:-p - 1])).T, p - 1, q[1:-1]
        cross = (V[:, 1] - V[:, 0]) / h1
        one = along(V[:, 0], d, k)
        two = along(*one)
        mixed = along(cross, d, k)
        own = [_basis(one[2], one[1], x) @ one[0], B @ cross, _basis(two[2], two[1], x) @ two[0], _basis(mixed[2], mixed[1], x) @ mixed[0]]
        own.append((B @ (V[:, 2] - V[:, 1]) / h2 - own[1]) / h)
        n, t = _unit(np.cross(J[0], J[1])), _unit(own[0])
        w = np.cross(n, t)

        def bend(X, Y, XX, XY, YY):
            Xt, Xw, Yt, Yw = _dot(X, t), _dot(X, w), _dot(Y, t), _dot(Y, w)
            D = Xt * Yw - Xw * Yt
            r, s = -Yt / D, Xt / D
            return r * r * _dot(XX, n) + 2.0 * r * s * _dot(XY, n) + s * s * _dot(YY, n)
        A, G = bend(*own), bend(*J)
        turn = np.degrees(np.arcsin(np.clip(np.linalg.norm(np.cross(_unit(np.cross(t, own[1])), n), axis=1), 0.0, 1.0)))
        return turn, np.abs(A - G) / np.maximum(np.abs(A) + np.abs(G), 1e-12 / self.sides[e].size)

    def looked_at(self, e):
        """the places Alias looks at on boundary e, and `beside` there"""
        k, d = self.N.k[_along(e)], self.N.d[_along(e)]
        br = np.unique(np.round(k[d:len(k) - d], 12))
        x = np.unique((br[:-1, None] + np.diff(br)[:, None] * ELEVENTHS).ravel())
        return (x,) + self.beside(e, x)

    def worst(self, e, ang):
        """where boundary e needs a span: at the largest angle over the tolerance, else (G2) at the largest relative curvature difference. Alias looks at
        the ends and ten places between of every span, at the curvature square to the edge, and lets it differ by 10 % of both together
        (`elevenths`). Histories from before that was known: at 20 places a span, by 10 % of the larger one, the angle everywhere."""
        if self.elevenths:
            x, turn, off = self.looked_at(e)
            if turn.max() > TOL:
                return float(x[int(np.argmax(turn))])
            return float(x[int(np.argmax(off))]) if self.levels[e] == "G2" and off.max() > CTOL else None
        if ang.max() > TOL:
            return float(self.x[int(np.argmax(ang))])
        if self.levels[e] == "G2":
            k, d = self.N.k[_along(e)], self.N.d[_along(e)]
            br = np.unique(np.round(k[d:len(k) - d], 12))
            x = (br[:-1, None] + np.diff(br)[:, None] * (np.arange(CPLACES) + 0.5) / CPLACES).ravel()
            c = self.curvature_off(e, x)
            if c.max() > CTOL:
                return float(x[int(np.argmax(c))])
        return None

    def run(self):
        """{boundary: (largest angle in degrees, largest relative curvature difference or 0)}"""
        while True:
            self._set()
            left, new = {}, ([], [])
            for e in self.sides:
                ang = self.angles(e)
                t = self.worst(e, ang)
                if self.elevenths:
                    _x, turn, off = self.looked_at(e)
                    left[e] = float(turn.max()), float(off.max()) if self.levels[e] == "G2" else 0.0
                else:
                    left[e] = float(ang.max()), float(self.curvature_off(e, self.x[::5], 0.05).max()) if self.levels[e] == "G2" else 0.0
                if t is not None and self.added[e] < self.max_new:
                    a = _along(e)
                    self.added[e] += 1
                    k, d = self.N.k[a], self.N.d[a]
                    br = np.unique(np.round(k[d:len(k) - d], 14))
                    j = min(int(np.searchsorted(br, t, side="right")) - 1, len(br) - 2)
                    if self.at_middle or not br[j] + 0.05 * (br[j + 1] - br[j]) < t < br[j + 1] - 0.05 * (br[j + 1] - br[j]):
                        t = (br[j] + br[j + 1]) / 2.0
                    if not any(abs(t - x) < 1e-9 for x in new[a]):
                        new[a].append(t)
            if not new[0] and not new[1]:
                return left
            for a in (0, 1):
                if new[a]:
                    self.N.insert(a, new[a])
                    self.C.insert(a, new[a])


def covers(S, spec, want):
    """the cases compared with Alias: polynomial, degree 3 or more, only G1 Tangent boundaries; with "rule_g2" also G2 Curvature where no
    boundary is Colinear and Explicit Control, if on, has degree 5 or more ("ALIAS2027": only Blend Type Linear and no G0 Position)"""
    if spec.get("rule") != "ALIAS2027" or S[0] < 3 or S[1] < 3 or not (S[7] is None or all(abs(w - 1.0) < 1e-12 for w in S[7])):
        return False
    if all(lv == "G1" for lv in want.values()):
        return True
    ex = spec.get("explicit")
    plain = spec.get("blend_type") != "CUBIC" and not any(spec.get(f"cont_b{i}") == "POSITION" for i in range(1, 5))
    return (spec.get("rule_g2") == "ALIAS2027B" or spec.get("rule_g2") == "ALIAS2027" and plain) and all(lv in ("G1", "G2") for lv in want.values()) \
        and (min(ex["deg_u"], ex["deg_v"]) >= 5 if ex else all(f"cont_b{k + 1}" in (spec.get("colinear_off") or ()) for k in want))


def boundary_curve(S, e):
    """t (0 .. 1) -> points on the boundary e of S"""
    N = Net.of(S)
    a = _along(e)
    row = np.array(_rows(N.P, e)[:, 0])
    return lambda t: _basis(N.k[a], N.d[a], np.asarray(t, dtype=np.float64)) @ row


def _held(first, spec):
    """the boundaries at G0 Position: they keep their CVs"""
    return [b for e, keys in zip(first, (("cont_b1", "cont_b3"), ("cont_b2", "cont_b4"))) for b, key in zip((e, e[0] + "10"[int(e[1])]), keys)
            if spec.get(key) == "POSITION"]


def curvature(sc, S, first, masters, levels, spec):
    """S as in `tangent`, with G2 Curvature on the edges where `levels` says so. Returns (surface, {edge of S: (largest angle, degrees, largest relative
    curvature difference)})."""
    S = raised(S)
    blends = spec.get("blend_13", 0.5), spec.get("blend_24", 0.5)
    S = coons(S, first, *blends)
    sides = {e: Neighbour(sc, M, me, boundary_curve(S, e)) for e, (M, me) in masters.items()}
    more = levels, spec.get("max_new_spans", MAX_NEW), spec.get("insert_mid", True) is not False, spec.get("rule_g2") == "ALIAS2027B", _held(first, spec)
    T = Curvature(Net.of(S), sides, *more)
    if T.free_ends():                           # the patch between the boundaries as they are now
        T = Curvature(Net.of(coons(T.N.surface(S), first, *blends)), sides, *more)
    left = T.run()
    return T.N.surface(S), left


def tangent(sc, S, first, masters, spec, colinear):
    """S (a Coons patch, or with Explicit Control its rebuilt form) tangent to the neighbours. first: Boundary 1 and 2 as edges of S; masters:
    {edge of S: (surface, its edge)}; colinear: edges of S. Returns (surface, {edge of S: largest angle, degrees})."""
    sides = {e: Neighbour(sc, M, me, boundary_curve(S, e)) for e, (M, me) in masters.items()}
    inf, held = [1.0, 1.0], _held(first, spec)
    for e, key in zip(first, ("influence_13", "influence_24")):
        inf[1 - _along(e)] = spec.get(key, 1.0)
    more = spec.get("blend_type") == "CUBIC", inf, colinear, spec.get("max_new_spans", MAX_NEW), spec.get("insert_mid", True) is not False, held
    T = Tangent(Net.of(S), sides, *more)
    if T.free_ends():                           # the patch between the boundaries as they are now
        T = Tangent(Net.of(coons(T.N.surface(S), first, spec.get("blend_13", 0.5), spec.get("blend_24", 0.5))), sides, *more)
    left = T.run()
    return T.N.surface(S), left
