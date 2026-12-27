# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Conform Rig, after Alias (help 2013: Object Edit > Dynamic Shape Modeling > Conform Rig).

Alias' help: a "badging" tool, "a 3D texture mapping tool" mapping a flat feature "as if it was a thick stamp" onto a
destination surface. The targets are assumed to lie on the X-Y plane; the contact point is "the center of the bottom of
the targets" (the middle of their bounding box's base); the result keeps "the size and length of your targets, and also
the shape"; the parts beyond the destination's edges are extrapolated "tangentially with respect to the destination";
Conform Control's Parallel normals: 0.0 uses 100 % of the destination's local normal, 1.0 (the default) the normal at
the target's centre everywhere; translate (along the surface), rotate about the contact point, scale (about it),
elevate, Flip (the other side). Change Contact Point moves the contact point on the targets; rotate and scale use it. Scale:
left button in proportion, middle along the surface, right the thickness.

Here it is a tool with those as options (the contact place on the destination as Contact U / V, 0 .. 1 of its
domain), the CVs of the targets moved after they are raised to Minimum Degree and split to Minimum Spans (Alias'
NURBS Control; its defaults are not known, here 3 and 4), then refitted as Alias does (mapped_surface:
least squares through conformed points; curves: conform_curve; rational targets: their CVs conformed). The handles in the view:
conformman.py. Not built: Mesh Output, a curve or point as destination, live history. The mapping:

    the whole destination is flattened by a least-squares conformal map (free boundary) and scaled to keep its area; the
    targets' plane lies on that flat, their contact point on the destination's contact point, their X along the flat's
    long direction (towards the world's +X); every target point goes to the place of the surface under it there, then
    by its height along the (blended) normal; past the destination's edge it goes on in the tangent plane of the nearest
    place of the edge. On a developable surface this keeps lengths; on a doubly curved one the targets grow or shrink a
    little (a dome: larger at its middle), as in Alias 2027.1 (alias_check/CONFORM_RIG_2027.md: within 0.006 mm on
    symmetric destinations, up to some tenths of a mm on lopsided ones).
"""
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty, IntProperty

from . import rigrecord

CELLS = 48                    # the grid the destination is flattened on (Alias' results: 48 .. 100 alike)


def _domain(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def _eval(sc, S, u, v):
    P, N = sc.surface_eval(S, [(float(a), float(b)) for a, b in zip(u, v)])
    return np.array(P, dtype=float), np.array(N, dtype=float)


def _frame(sc, S, u, v, du_, dv_):
    """Points, unit normals and the partial derivatives (finite differences inside the domain) at (u, v)."""
    (u0, u1), (v0, v1) = du_, dv_
    hu, hv = (u1 - u0) * 1e-6, (v1 - v0) * 1e-6
    ua, ub = np.clip(u - hu, u0, u1), np.clip(u + hu, u0, u1)
    va, vb = np.clip(v - hv, v0, v1), np.clip(v + hv, v0, v1)
    m = len(u)
    P, N = _eval(sc, S, np.concatenate([u, ua, ub, u, u]), np.concatenate([v, v, v, va, vb]))
    Su = (P[2 * m:3 * m] - P[m:2 * m]) / (ub - ua)[:, None]
    Sv = (P[4 * m:5 * m] - P[3 * m:4 * m]) / (vb - va)[:, None]
    n = np.cross(Su, Sv)                        # exact for rational surfaces too
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 1e-300, n / np.where(ln > 0, ln, 1.0), N[:m] / np.linalg.norm(N[:m], axis=1, keepdims=True))
    return P[:m], n, Su, Sv


def _flatten(P):
    """The grid of points P (n + 1, m + 1, 3) flattened (n + 1, m + 1 complex): least-squares conformal map, free
    boundary, cells cut along (i, j) - (i + 1, j + 1), the corners (0, m) and (n, 0) pinned; scaled to the grid's area.
    A block-tridiagonal elimination, one row of the grid a block. With the triangles' corners (ti, tj)."""
    n, m = P.shape[0], P.shape[1]
    I, J = (a.ravel() for a in np.meshgrid(np.arange(n - 1), np.arange(m - 1), indexing="ij"))
    ti = np.vstack([np.c_[I, I + 1, I + 1], np.c_[I, I + 1, I]])
    tj = np.vstack([np.c_[J, J, J + 1], np.c_[J, J + 1, J + 1]])
    X = P[ti, tj]
    e1, e2 = X[:, 1] - X[:, 0], X[:, 2] - X[:, 0]
    L, A2 = np.linalg.norm(e1, axis=1), np.linalg.norm(np.cross(e1, e2), axis=1)
    ok = (A2 > 1e-12 * A2.max()) & (L > 0)                  # a pole's triangles without area are left out
    if not ok.any():
        raise ValueError("the destination has no area")
    a, b, e1, e2, L, A2 = ti[ok], tj[ok], e1[ok], e2[ok], L[ok], A2[ok]
    z = np.stack([0 * L + 0j, L + 0j, (e1 * e2).sum(1) / L + 1j * A2 / L], 1)
    W = np.stack([z[:, 2] - z[:, 1], z[:, 0] - z[:, 2], z[:, 1] - z[:, 0]], 1) / np.sqrt(A2)[:, None]
    D, E, R = np.zeros((n, m, m), complex), np.zeros((n - 1, m, m), complex), np.zeros((n, m), complex)
    for p in range(3):
        for q in range(3):
            w = W[:, p].conj() * W[:, q]
            s = a[:, p] == a[:, q]
            np.add.at(D, (a[s, p], b[s, p], b[s, q]), w[s])
            s = a[:, p] + 1 == a[:, q]
            np.add.at(E, (a[s, p], b[s, p], b[s, q]), w[s])
    used = np.zeros((n, m), dtype=bool)
    used[a, b] = True                                         # (a corner at a pole is in no triangle)
    ui, uj = np.nonzero(used)
    near = lambda i, j: [(int(ui[q]), int(uj[q])) for q in [np.argmin((ui - i) ** 2 + (uj - j) ** 2)]][0]
    lone = [(int(i), int(j)) for i, j in zip(*np.nonzero(~used))]
    for i, j in lone:
        D[i][j, j] = 1
    for (i, j), val in ((near(0, m - 1), 0.0), (near(n - 1, 0), 1.0)):      # the pins: their columns to the right side
        R[i] -= D[i][:, j] * val
        if i:
            R[i - 1] -= E[i - 1][:, j] * val
            E[i - 1][:, j] = 0
        if i < n - 1:
            R[i + 1] -= E[i][j].conj() * val
            E[i][j] = 0
        D[i][:, j] = 0
        D[i][j] = 0
        D[i][j, j] = 1
        R[i, j] = val
    G, y = [], []
    for i in range(n):
        if i:
            D[i] -= E[i - 1].conj().T @ G[-1]
            R[i] -= E[i - 1].conj().T @ y[-1]
        s = np.linalg.solve(D[i], np.c_[E[i], R[i]] if i < n - 1 else R[i][:, None])
        G.append(s[:, :-1])
        y.append(s[:, -1])
    for i in range(n - 2, -1, -1):
        y[i] = y[i] - G[i] @ y[i + 1]
    F = np.array(y)
    for i, j in lone:
        F[i, j] = F[near(i, j)]
    f = F[ti, tj]
    area = float(((f[:, 1] - f[:, 0]).conj() * (f[:, 2] - f[:, 0])).imag.sum())
    if not area > 0:
        raise ValueError("the destination cannot be flattened")
    return F * math.sqrt(A2.sum() / area), ti, tj


def _steps(knots, deg, cells):
    """Parameters of the grid lines: every span divided alike, at least cells cells (at most twice as many)."""
    k = np.asarray(knots, dtype=float)
    br = np.unique(k[deg:len(k) - deg])
    q = -(-cells // (len(br) - 1))
    if (len(br) - 1) * q > 2 * cells:
        return np.linspace(br[0], br[-1], 2 * cells + 1)
    return np.concatenate([a + (b - a) * np.arange(q) / q for a, b in zip(br[:-1], br[1:])] + [br[-1:]])


class Flat:
    """A destination surface flattened as a whole, as Alias' Conform Rig does it (module docstring)."""

    def __init__(self, sc, S, cells=CELLS):
        self.sc, self.S = sc, S
        self.dom = _domain(S)
        self.us, self.vs = _steps(S[2], S[0], cells), _steps(S[3], S[1], cells)
        U, V = np.meshgrid(self.us, self.vs, indexing="ij")
        P = np.array(sc.surface_eval(S, [(float(a), float(b)) for a, b in zip(U.ravel(), V.ravel())])[0], dtype=float)
        P = P.reshape(U.shape + (3,))
        F, ti, tj = _flatten(P)
        self.T = F[ti, tj]                                                     # the triangles in the flat
        self.UV = np.stack([self.us[ti], self.vs[tj]], 2)                      # in (u, v)
        self.P = P[ti, tj]                                                     # and on the surface
        # the targets' X: the flat's long direction (the principal axis of its boundary), towards the world's +X
        # (a flat running across it: its Y towards +X)
        e = np.concatenate([F[:, 0], F[-1, 1:], F[-2::-1, -1], F[0, -2:0:-1]])
        e = e - e.mean()
        q = (e * e).sum()
        c, d = len(self.us) // 2, len(self.vs) // 2
        j = np.array([F[c + 1, d] - F[c - 1, d], F[c, d + 1] - F[c, d - 1]])
        if abs(q) > 1e-6 * (np.abs(e) ** 2).sum():
            ax = np.exp(0.5j * np.angle(q))
            J = np.array([[j[0].real, j[1].real], [j[0].imag, j[1].imag]])
            K = np.linalg.solve(J, np.array([[ax.real, -ax.imag], [ax.imag, ax.real]]))
            X3 = K.T @ np.array([P[c + 1, d] - P[c - 1, d], P[c, d + 1] - P[c, d - 1]])
            X3 = X3 / np.linalg.norm(X3, axis=1, keepdims=True)
            side = X3[0] + 1e-3 * X3[1]
            for w in range(3):
                if abs(side[w]) > 1e-4:
                    ax = ax if side[w] > 0 else -ax
                    break
        else:                                                                  # no long direction: along U
            ax = j[0] / abs(j[0])
        self.axis = ax
        self.B = self._edges(F)

    def _edges(self, F):
        """The boundary's segments: flat ends, (u, v) ends and the outer triangle next to each."""
        n, m = len(self.us) - 1, len(self.vs) - 1
        nt = len(self.T) // 2
        i, j = np.arange(n), np.arange(m)
        u, v = self.us, self.vs
        o = lambda a, c: np.full(len(a), float(c))
        seg = [(F[:-1, 0], F[1:, 0], u[:-1], o(i, v[0]), u[1:], o(i, v[0]), i * m),
               (F[-1, :-1], F[-1, 1:], o(j, u[-1]), v[:-1], o(j, u[-1]), v[1:], (n - 1) * m + j),
               (F[:-1, -1], F[1:, -1], u[:-1], o(i, v[-1]), u[1:], o(i, v[-1]), nt + i * m + m - 1),
               (F[0, :-1], F[0, 1:], o(j, u[0]), v[:-1], o(j, u[0]), v[1:], nt + j)]
        return [np.concatenate([s[k] for s in seg]) for k in range(7)]

    def at(self, u, v):
        """The flat point of (u, v)."""
        i = min(max(int(np.searchsorted(self.us, u, side="right")) - 1, 0), len(self.us) - 2)
        j = min(max(int(np.searchsorted(self.vs, v, side="right")) - 1, 0), len(self.vs) - 2)
        m = len(self.vs) - 1
        s = (u - self.us[i]) / (self.us[i + 1] - self.us[i])
        t = (v - self.vs[j]) / (self.vs[j + 1] - self.vs[j])
        f = self.T[i * m + j + (0 if s >= t else len(self.T) // 2)]
        return f[0] + (s * (f[1] - f[0]) + t * (f[2] - f[1]) if s >= t else t * (f[2] - f[0]) + s * (f[1] - f[2]))

    def surface_points(self, w):
        """(u, v, point) of the flat points w on the surface; past the flat's edge from the nearest place of the edge on
        in the tangent plane there."""
        w = np.asarray(w, dtype=complex)
        k = np.zeros(len(w), dtype=int)
        out = np.zeros(len(w), dtype=bool)
        a, b, c = self.T[:, 0], self.T[:, 1], self.T[:, 2]
        (ax, ay), (bx, by), (cx, cy) = ((p.real.copy(), p.imag.copy()) for p in (a, b - a, c - a))
        d = bx * cy - by * cx
        d = np.where(np.abs(d) > 1e-300, d, 1e-300)
        bar = np.zeros((len(w), 3))
        step = max(1, 40_000 // len(a))                         # (points at a time: the numbers stay in the cache)
        for r in range(0, len(w), step):
            x, y = w.real[r:r + step, None] - ax, w.imag[r:r + step, None] - ay
            s, t = (x * cy - y * cx) / d, (bx * y - by * x) / d
            lo = np.minimum(np.minimum(s, t), 1 - s - t)
            q = np.argmax(lo, axis=1)
            g = np.arange(len(q))
            k[r:r + step] = q
            bar[r:r + step] = np.stack([1 - s[g, q] - t[g, q], s[g, q], t[g, q]], 1)
            out[r:r + step] = lo[g, q] < -1e-9
        uv = np.einsum("pk,pkc->pc", bar, self.UV[k])
        off, far = np.zeros((len(w), 2)), np.zeros(len(w))
        if out.any():
            p, q, ua, va, ub, vb, tri = self.B
            e = q - p
            back, square = e.conj(), np.maximum(np.abs(e) ** 2, 1e-300)
            for i in np.nonzero(out)[0]:
                f = np.clip(((w[i] - p) * back).real / square, 0.0, 1.0)
                r = int(np.argmin(np.abs(w[i] - p - f * e)))
                uv[i] = ua[r] + f[r] * (ub[r] - ua[r]), va[r] + f[r] * (vb[r] - va[r])
                h = w[i] - p[r] - f[r] * e[r]
                t, g, x = self.T[tri[r]], self.UV[tri[r]], self.P[tri[r]]
                M = np.array([[(t[1] - t[0]).real, (t[2] - t[0]).real], [(t[1] - t[0]).imag, (t[2] - t[0]).imag]])
                if abs(np.linalg.det(M)) > 1e-300:
                    l = np.linalg.solve(M, [h.real, h.imag])
                    off[i] = l[0] * (g[1] - g[0]) + l[1] * (g[2] - g[0])
                    far[i] = np.linalg.norm(l[0] * (x[1] - x[0]) + l[1] * (x[2] - x[0]))
        u, v = np.clip(uv[:, 0], *self.dom[0]), np.clip(uv[:, 1], *self.dom[1])
        P, _n, Su, Sv = _frame(self.sc, self.S, u, v, *self.dom)
        t = off[:, :1] * Su + off[:, 1:] * Sv                    # the direction; its length from the triangle's
        ln = np.linalg.norm(t, axis=1, keepdims=True)
        return u, v, P + np.where(ln > 0, t / np.where(ln > 0, ln, 1.0), 0.0) * far[:, None]


def conform_points(sc, S, X, base, contact_uv=(0.5, 0.5), rotate=0.0, scale=1.0, elevate=0.0, flip=False,
                   parallel=1.0, flat=None, thickness=1.0):
    """The world points X (targets on the X-Y plane, base = the contact point on it) conformed onto surface S (flat:
    its Flat, kept for several targets). scale along the surface and of the heights, these also by thickness."""
    X = np.asarray(X, dtype=float)
    flat = flat or Flat(sc, S)
    du_, dv_ = flat.dom
    uc = du_[0] + (du_[1] - du_[0]) * contact_uv[0]
    vc = dv_[0] + (dv_[1] - dv_[0]) * contact_uv[1]
    _P, nc, _a, _b = _frame(sc, S, np.array([uc]), np.array([vc]), du_, dv_)
    sgn = -1.0 if flip else 1.0
    nc = nc[0] * sgn
    w = ((X[:, 0] - base[0]) + 1j * (X[:, 1] - base[1])) * scale * np.exp(1j * rotate)
    if flip:
        w = w.conj()                                        # seen from the other side
    u, v, P = flat.surface_points(flat.at(uc, vc) + w * flat.axis)
    h = (X[:, 2] - base[2]) * scale * thickness + elevate
    nl = _frame(sc, S, u, v, du_, dv_)[1] * sgn
    n = (1.0 - parallel) * nl + parallel * nc
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return P + n * h[:, None]


def _spans(knots, deg):
    k = np.asarray(knots, dtype=float)
    inner = k[deg:len(k) - deg]
    return int((np.diff(inner) > 1e-12).sum())


def _widest_mid(knots, deg):
    k = np.asarray(knots, dtype=float)
    inner = k[deg:len(k) - deg]
    i = int(np.argmax(np.diff(inner)))
    return (inner[i] + inner[i + 1]) / 2, inner[0], inner[-1]


def basis_matrix(knots, deg, params):
    """B-spline basis values (len(params) x number of CVs), Cox-de Boor; the domain's end belongs to the last span."""
    k = np.asarray(knots, dtype=float)
    n = len(k) - deg - 1
    out = np.zeros((len(params), n))
    for r, t in enumerate(params):
        t = float(np.clip(t, k[deg], k[n]))
        i = int(np.searchsorted(k, t, side="right") - 1)
        i = min(max(i, deg), n - 1)
        N = np.zeros(deg + 1)
        N[0] = 1.0
        left, right = np.zeros(deg + 1), np.zeros(deg + 1)
        for j in range(1, deg + 1):
            left[j], right[j] = t - k[i + 1 - j], k[i + j] - t
            saved = 0.0
            for q in range(j):
                den = right[q + 1] + left[j - q]
                tmp = N[q] / den if den != 0 else 0.0
                N[q] = saved + right[q + 1] * tmp
                saved = left[j - q] * tmp
            N[j] = saved
        out[r, i - deg:i + 1] = N
    return out


def greville(knots, deg):
    k = np.asarray(knots, dtype=float)
    n = len(k) - deg - 1
    return np.array([k[i + 1:i + deg + 1].mean() for i in range(n)])


def _to_domain(knots, deg, a, b):
    """Knots mapped linearly so that their domain is a .. b again."""
    k = np.asarray(knots, dtype=float)
    k0, k1 = k[deg], k[len(k) - deg - 1]
    if abs(k1 - k0) < 1e-300 or (abs(k0 - a) < 1e-15 and abs(k1 - b) < 1e-15):
        return list(map(float, k))
    return list(map(float, a + (k - k0) * (b - a) / (k1 - k0)))


def refine_curve(sc, C, min_degree=1, min_spans=1):
    """The curve raised to min_degree (exact), every span split evenly until it has min_spans; its parameter range
    kept."""
    d0 = C[0]
    if _unclamped(C[1], d0):                     # periodic: kept as it is (its CVs are mapped)
        return C
    a, b = C[1][d0], C[1][len(C[1]) - d0 - 1]
    C = _refine_curve(sc, C, min_degree, min_spans)
    return (C[0], _to_domain(C[1], C[0], a, b), C[2], C[3])


def _even_splits(knots, deg, min_spans):
    """Where to insert knots (fractions of the domain) so that every span is divided into the same number of equal
    parts, the fewest giving at least min_spans spans (Alias 2027.1's Twist Rig: 2 spans -> 4 for 3, 1 -> 3)."""
    k = np.asarray(knots, dtype=float)
    a, b = k[deg], k[len(k) - deg - 1]
    br = sorted(set(float(x) for x in k[deg:len(k) - deg]))
    n = len(br) - 1
    if n < 1 or n >= min_spans or b - a <= 0:
        return []
    m = -(-int(min_spans) // n)
    out = []
    for x0, x1 in zip(br[:-1], br[1:]):
        out += [(x0 + (x1 - x0) * q / m - a) / (b - a) for q in range(1, m)]
    return out


def _refine_curve(sc, C, min_degree, min_spans):
    if C[0] < min_degree:
        C = sc.curve_change_degree(C, int(min_degree))[0]
    for f in _even_splits(C[1], C[0], min_spans):
        C = sc.curve_insert_knot(C, float(f))                       # it works on the [0, 1] domain
    return C


def refine_surface(sc, S, min_degree=(1, 1), min_spans=(1, 1)):
    """The surface raised to the minimum degrees (exact), every span split evenly to the minimum spans (as Alias'
    Twist Rig); its parameter ranges kept (trim loops and curves on it stay valid)."""
    if _unclamped(S[2], S[0]) or _unclamped(S[3], S[1]):     # periodic: kept as it is (its CVs are mapped)
        return S
    dom = [(S[2][S[0]], S[2][len(S[2]) - S[0] - 1]), (S[3][S[1]], S[3][len(S[3]) - S[1] - 1])]
    S = _refine_surface(sc, S, min_degree, min_spans)
    ku = _to_domain(S[2], S[0], *dom[0])
    kv = _to_domain(S[3], S[1], *dom[1])
    return (S[0], S[1], ku, kv, S[4], S[5], S[6], S[7])


def _refine_surface(sc, S, min_degree, min_spans):
    for d, q in (("u", 0), ("v", 1)):
        if S[q] < min_degree[q]:
            S = sc.surface_change_degree(S, d, int(min_degree[q]))[0]
        for f in _even_splits(S[2 + q], S[q], min_spans[q]):
            S = sc.surface_insert_knot(S, d, float(f))              # it works on the [0, 1] domain
    return S


def _rational(w):
    return w is not None and any(abs(x - 1.0) > 1e-12 for x in w)


def _unclamped(knots, deg):
    """A periodic (unclamped) knot vector: its Greville points leave the domain, so it cannot be refitted by
    interpolation; its CVs are mapped instead (the wrapped ones alike: it stays closed)."""
    k = np.asarray(knots, dtype=float)
    return bool(abs(k[0] - k[deg]) > 1e-12 or abs(k[-1] - k[-deg - 1]) > 1e-12)


def _samples(knots, deg, inside=False):
    """Parameters in equal steps of every span: along an edge degree + 1 of them (cubic: 4); inside the surface 2, with one or two
    spans the degree (cubic: 3)."""
    k = np.asarray(knots, dtype=float)
    n = len(k) - deg - 1
    br = np.unique(k[deg:n + 1])
    m = len(br) - 1
    q = max(4, deg + 1) if not inside else max(2, deg) if m <= 2 else max(2, -(-(n - 1) // m))
    return np.interp(np.arange(q * m + 1) / q, np.arange(m + 1), br)


def _fit_kept(B, Y):
    """Least squares B C = Y along the first axis; the ends, and corners inside (where one CV is the point), are kept."""
    C, free = np.zeros((B.shape[1],) + Y.shape[1:]), np.ones(B.shape[1], bool)
    for r in np.flatnonzero(B.max(axis=1) > 1.0 - 1e-9):
        i = int(B[r].argmax())
        C[i], free[i] = Y[r], False
    if free.any():
        R = Y - np.tensordot(B[:, ~free], C[~free], 1)
        C[free] = np.linalg.lstsq(B[:, free], R.reshape(len(R), -1), rcond=None)[0].reshape((-1,) + Y.shape[1:])
    return C


def mapped_curve(sc, C, fn):
    """New CVs of curve C after the point map fn: its points at the Greville parameters mapped and interpolated
    (rational curves: the CVs mapped)."""
    if _rational(C[3]) or _unclamped(C[1], C[0]):
        return fn(np.array(C[2], dtype=float))
    g = greville(C[1], C[0])
    X = np.array([sc.curve_eval(C, float(t), 0)[0] for t in g], dtype=float)
    return np.linalg.solve(basis_matrix(C[1], C[0], g), fn(X))


def mapped_surface(sc, T, fn):
    """New CVs of surface T after the point map fn, as Alias 2027.1's rigs refit (alias_check/TWIST_RIG_2027.md): least squares
    through mapped points, the four edges by themselves, the CVs inside from a coarser grid (rational surfaces: the CVs mapped)."""
    if _rational(T[7]) or _unclamped(T[2], T[0]) or _unclamped(T[3], T[1]):
        return fn(np.array(T[6], dtype=float))

    def fitted(u, v):
        X = np.array(sc.surface_eval(T, [(float(a), float(b)) for a in u for b in v])[0], dtype=float)
        C = _fit_kept(basis_matrix(T[2], T[0], u), fn(X).reshape(len(u), len(v), 3)) if len(u) > 2 else fn(X).reshape(2, -1, 3)
        return np.swapaxes(_fit_kept(basis_matrix(T[3], T[1], v), np.swapaxes(C, 0, 1)), 0, 1) if len(v) > 2 else C
    u, v = _samples(T[2], T[0]), _samples(T[3], T[1])
    C = fitted(_samples(T[2], T[0], True), _samples(T[3], T[1], True))
    C[:, [0, -1]] = fitted(u, v[[0, -1]])
    C[[0, -1]] = fitted(u[[0, -1]], v)
    return C.reshape(-1, 3)


def conform_curve(sc, S, C, base, contact_uv=(0.5, 0.5), rotate=0.0, scale=1.0, elevate=0.0, flip=False, parallel=1.0, flat=None,
                  thickness=1.0, on_surface=False):
    """New CVs of curve C conformed, as Alias 2027.1 (alias_check/CONFORM_RIG_2027.md, Curve targets): the ends stand exactly, the end
    tangents lie flat (pushed along the surface's normal there into the plane of the contact point), their lengths and the CVs between
    are the least squares fit to the conformed curve, which a curve of few CVs leaves by some mm. on_surface: points interpolated."""
    flat = flat or Flat(sc, S)

    def at(X, up=elevate, share=parallel, thick=thickness):
        return conform_points(sc, S, X, base, contact_uv, rotate, scale, up, flip, share, flat, thick)
    deg, n = C[0], len(C[2])
    if on_surface or n < 4 or deg < 2 or _rational(C[3]) or _unclamped(C[1], deg):
        return mapped_curve(sc, C, at)
    k = np.asarray(C[1], dtype=float)
    br = np.unique(k[deg:n + 1])
    u = np.interp(np.arange(8 * (len(br) - 1) + 1) / 8, np.arange(len(br)), br)
    near = 0.04 * (br[-1] - br[0])
    e = [br[0], br[0] + near, br[-1] - near, br[-1]]
    X = np.array([sc.curve_eval(C, float(t), 0)[0] for t in (*u, *e)], dtype=float)
    Y, X = at(X[:-4]), X[-4:]
    foot, high = at(X, 0.0, parallel, 0.0), at(X)
    size = float(np.linalg.norm(Y[-1] - Y[0])) or 1.0
    ways = []
    for i, (a, b) in enumerate(((0, 1), (2, 3))):
        q = X[[0, 3][i]][None]
        nl, nc = ((at(q, size, share, 0.0) - at(q, 0.0, share, 0.0))[0] / size for share in (0.0, 1.0))
        t = foot[b] - foot[a]
        t -= (t @ nl) * nl
        if abs(nl @ nc) < 1e-3:
            return mapped_curve(sc, C, at)
        d = t - (t @ nc) / (nl @ nc) * nl
        d *= np.linalg.norm(t - (t @ nc) * nc) / max(np.linalg.norm(d), 1e-300)
        d += (high[b] - foot[b]) - (high[a] - foot[a])                  # (a curve's own rise stays)
        ways.append(d / max(np.linalg.norm(d), 1e-300))
    B = basis_matrix(k, deg, u)
    R = Y - np.outer(B[:, 0] + B[:, 1], Y[0]) - np.outer(B[:, -1] + B[:, -2], Y[-1])
    m, free = len(u), n - 4
    A = np.zeros((3 * m, 2 + 3 * free))
    for j in range(3):
        rows = slice(j * m, (j + 1) * m)
        A[rows, 0], A[rows, 1] = B[:, 1] * ways[0][j], -B[:, -2] * ways[1][j]
        A[rows, 2 + j::3] = B[:, 2:-2]
    x = np.linalg.lstsq(A, R.T.ravel(), rcond=None)[0]
    if min(x[0], x[1]) <= 0.0:
        return mapped_curve(sc, C, at)
    return np.vstack([Y[0], Y[0] + x[0] * ways[0], x[2:].reshape(free, 3), Y[-1] - x[1] * ways[1], Y[-1]])


def conform_surface(sc, S, T, *args):
    return mapped_surface(sc, T, lambda X: conform_points(sc, S, X, *args))


VALUES = ("contact_u", "contact_v", "contact_point", "contact_turn", "rotate", "scale", "scale_surface", "scale_thickness", "elevate", "flip")


def turn_matrix(turn):
    """The reference plane's axes (columns) from its X Y Z angles."""
    from mathutils import Euler
    return np.array(Euler(tuple(turn), 'XYZ').to_matrix(), dtype=float)


def conformed(sc, S, kind, T, base, v, parallel, flat, on_surface):
    """The target's (tuple, new CVs) conformed onto S with the rig's values v (VALUES); base: the default contact point."""
    p = np.array(base, dtype=float) + np.array(v["contact_point"], dtype=float)
    i = 6 if kind == "S" else 2
    if any(v["contact_turn"]):                  # the turned reference plane: the target laid back onto X-Y about the contact point
        Q = p + (np.array(T[i], dtype=float) - p) @ turn_matrix(v["contact_turn"])
        T = (*T[:i], [tuple(map(float, q)) for q in Q], *T[i + 1:])
    args = (p, (v["contact_u"], v["contact_v"]), v["rotate"], v["scale"] * v["scale_surface"], v["elevate"], v["flip"], parallel, flat,
            v["scale_thickness"] / v["scale_surface"])
    return T, conform_surface(sc, S, T, *args) if kind == "S" else conform_curve(sc, S, T, *args, on_surface)


SEEN = 1.0 - 0.0190           # Alias' box round the targets misses the last 1.9 % of every curve (measured 0.0189 .. 0.0196)


def contact_base(sc, obs, seen=SEEN):
    """The default contact point on the targets: the middle of their box's bottom, the box as Alias 2027.1 has it."""
    from . import is_surface
    from .curveedit import world
    from .rigs import _world_points
    P = []
    for o in obs:
        if is_surface(o) or seen >= 1.0:
            P.append(_world_points(o))
            continue
        C = world(o)
        a, b = C[1][C[0]], C[1][-C[0] - 1]
        P.append(np.array([sc.curve_eval(C, float(a + (b - a) * t), 0)[0] for t in np.linspace(0.0, seen, 53)], dtype=float))
    P = np.vstack(P)
    lo, hi = P.min(axis=0), P.max(axis=0)
    return np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])


class SURFCORE_OT_conform_rig(bpy.types.Operator):
    """Conform Rig (Alias: Object Edit): lay the picked surfaces and curves (a flat feature on the X-Y plane) onto the
    destination surface picked last, like a thick stamp: sizes and shape kept along the surface, heights along its
    normals"""
    bl_idname = "surfcore.conform_rig"
    bl_label = "Conform Rig"
    bl_options = {'REGISTER', 'UNDO'}
    contact_u: FloatProperty(name="Contact U", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
                             description="Where on the destination the targets' contact point goes (U, 0 .. 1)")
    contact_v: FloatProperty(name="Contact V", default=0.5, min=0.0, max=1.0, subtype='FACTOR')
    contact_point: FloatVectorProperty(name="Contact Point", size=3, default=(0.0, 0.0, 0.0), subtype='XYZ', unit='LENGTH', options={'SKIP_SAVE'},
                                       description="Alias' Change Contact Point: the contact point on the targets, measured from "
                                                   "its default place, the middle of their box's bottom; Rotate and Scale turn about it")
    contact_turn: FloatVectorProperty(name="Reference Plane", size=3, default=(0.0, 0.0, 0.0), subtype='EULER', options={'SKIP_SAVE'},
                                      description="Alias' Change Contact Point: the plane the targets stand on, turned about the contact point "
                                                  "(0: parallel to the X-Y plane)")
    rotate: FloatProperty(name="Rotate", default=0.0, subtype='ANGLE',
                          description="Alias' rotate: about the contact point (0: the targets' X along the "
                                      "destination's long direction)")
    scale: FloatProperty(name="Scale", default=1.0, min=1e-6, soft_max=10.0,
                         description="Alias' scale: about the contact point (sizes along the surface and heights)")
    scale_surface: FloatProperty(name="Scale Along Surface", default=1.0, min=1e-6, soft_max=10.0, options={'SKIP_SAVE'},
                                 description="Alias' scale with the middle button: along the surface only")
    scale_thickness: FloatProperty(name="Scale Thickness", default=1.0, min=1e-6, soft_max=10.0, options={'SKIP_SAVE'},
                                   description="Alias' scale with the right button: the heights only")
    elevate: FloatProperty(name="Elevate", default=0.0, unit='LENGTH',
                           description="Alias' elevate: the targets lifted along the normal")
    flip: BoolProperty(name="Flip", default=False, description="Alias' Flip: the other side of the destination")
    min_degree_u: IntProperty(name="Minimum Degree U", default=3, min=1, max=9,
                              description="Alias' NURBS Control: targets of lower degree are raised to it (exact) so "
                                          "they can take the destination's shape (Alias' default is not known)")
    min_degree_v: IntProperty(name="Minimum Degree V", default=3, min=1, max=9)
    min_spans_u: IntProperty(name="Minimum Spans U", default=1, min=1, max=64,
                             description="Alias' NURBS Control: every span is split evenly into the fewest equal parts "
                                         "giving at least this many (Alias 2027.1 keeps a 1 x 1-span plate: 1)")
    min_spans_v: IntProperty(name="Minimum Spans V", default=1, min=1, max=64)
    parallel: FloatProperty(name="Parallel Normals", default=1.0, min=0.0, max=1.0,
                            description="Alias' Conform Control: 0 uses the destination's local normal for the "
                                        "heights, 1 (default) the normal at the contact point everywhere")
    curves_on_surface: BoolProperty(name="Curves On Surface", default=False,
                                    description="Curves go through conformed points, so they stay on the surface. Off: as Alias, with end "
                                                "tangents flat against the contact point's plane (curves of few CVs then leave the surface) and the "
                                                "default contact point some 1 % of a curve's length beside its middle")
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="The targets stay where they are, copies of them are conformed (as Alias, also after its Commit). "
                                             "Off: the targets themselves")
    sc_again: rigrecord.again_property()                # Query Edit: a target of the rig that is opened again

    def execute(self, context):
        import sys
        if self.sc_again:
            from .latticerig import _as_tuple
            try:
                obs, bases, shared = rigrecord.load(self.sc_again)
            except ValueError as e:
                self.report({'WARNING'}, f"Conform Rig: {e}")
                return {'CANCELLED'}
            rigrecord.picks(obs)
            return self._conform(context, obs, bases, _as_tuple("S", shared["path"]), np.array(shared["contact"]), shared["about"])
        from . import is_surface
        from .prompts import _picked_inputs
        from .rigs import _targets
        from .surfedit import sworld
        obs = _targets(_picked_inputs(context))
        if len(obs) < 2 or not is_surface(obs[-1]):
            self.report({'INFO'}, "Conform Rig: pick the surfaces and curves to conform, then the destination "
                                  "surface")
            return {'CANCELLED'}
        dest, obs = obs[-1], obs[:-1]
        S = sworld(dest)
        sc = sys.modules[__package__].sc
        from .rigs import bases_of
        base = contact_base(sc, obs, 1.0 if self.curves_on_surface else SEEN)
        return self._conform(context, obs, bases_of(obs), S, base, dest.name, dest)

    def _conform(self, context, obs, bases, S, base, about, dest=None):
        """dest: the destination at the first run (None: opened again, the targets are the copies already)."""
        import sys
        from .latticerig import _write_tuple
        from .rigs import refined
        sc = sys.modules[__package__].sc
        try:
            flat = Flat(sc, S)
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"Conform Rig: {about} cannot be flattened ({e})")
            return {'CANCELLED'}
        if dest is not None and self.keep_originals:
            from .arrays import duplicate
            from .surfedit import _alias_copy_name
            for o in obs:
                o.select_set(False)
            dest.select_set(False)
            copies = []
            for o in obs:
                name = _alias_copy_name(o.name)
                copies.append(duplicate(o))
                copies[-1].name = name
                copies[-1].select_set(True)
            obs = copies
            context.view_layer.objects.active = obs[-1]
            context.view_layer.update()
        v = {k: list(x) if hasattr(x, "__len__") else x for k, x in ((k, getattr(self, k)) for k in VALUES)}
        fits = refined(bases, ((self.min_degree_u, self.min_degree_v), (self.min_spans_u, self.min_spans_v)))
        for o, (kind, T) in zip(obs, fits):
            _write_tuple(o, kind, *conformed(sc, S, kind, T, base, v, self.parallel, flat, self.curves_on_surface))
        rigrecord.write(self, "surfcore.conform_rig", obs, bases, {"path": S, "contact": base.tolist(), "about": about})
        if self.options.is_invoke or self.options.is_repeat or self.sc_again:     # Alias: Translate / Rotate / Scale / Elevate / Flip in the view
            from . import conformman
            conformman.setup([o.name for o in obs], fits, S, flat, base, v, self.parallel, self.curves_on_surface)
            conformman.start_later()
        self.report({'INFO'}, f"Conform Rig: {len(obs)} object(s) conformed onto {about}")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_conform_rig,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
