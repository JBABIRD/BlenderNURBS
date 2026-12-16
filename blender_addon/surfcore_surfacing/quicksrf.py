# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface From Mesh's surfaces as Alias 2027.1 builds them (alias_check/SURFACE_FROM_MESH_2027.md): one patch of the
asked degrees, one span, untrimmed, over an area of a mesh.

- Simple surface: four corners on the area's border joined by straight edges (seen along the area's normal), the
  patch laid on the mesh (on a disc: the inscribed square).
- Match mesh boundaries: the same corners, the edges fitted to the area's border between them.
- Theoretical surface: over the area's bounding rectangle in the world plane nearest to it, 5 % larger on every side
  (parameters -0.05 .. 1.05, 0 .. 1 over the area).
- Smooth: the CVs traded against their second differences (Alias' Smooth Factor).

Corners: Surfcore takes the four sharpest corners of the border; Alias' lie on them or up to three vertices beside.
"""
import numpy as np

SMOOTH_WEIGHT = 5.36          # x Smooth Factor^2: the weight of the second differences (Alias, within 0.03 mm)
MARGIN = 0.05                 # Theoretical surface: how far it runs past the area, x its size
CORNER_DEG = 30.0             # a border turning less than this has no corner there


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-300)


def _basis(deg, ts, lo=0.0, hi=1.0):
    from .curveedit import basis_matrix
    return basis_matrix([lo] * (deg + 1) + [hi] * (deg + 1), deg, np.asarray(ts, dtype=float))


class Area:
    """A mesh area: V points, T triangles (indices into V), loops its border loops (indices, longest first)."""

    def __init__(self, V, T, loops):
        from mathutils.bvhtree import BVHTree
        self.V, self.T = np.asarray(V, dtype=float), np.asarray(T, dtype=int)
        n = np.cross(self.V[self.T[:, 1]] - self.V[self.T[:, 0]], self.V[self.T[:, 2]] - self.V[self.T[:, 0]]).sum(axis=0)
        if np.linalg.norm(n) < 1e-12 * max(float(np.ptp(self.V, axis=0).max()), 1e-300) ** 2:
            raise ValueError("the area has no clear side (a closed mesh?): select a part of it")
        self.loops = sorted((np.array(lp) for lp in loops), key=lambda lp: -self._length(lp))
        self.c = self.V.mean(axis=0)
        self.frame(_unit(n))
        self.bvh = BVHTree.FromPolygons([tuple(v - self.c) for v in self.V], [tuple(map(int, t)) for t in self.T])
        self.size = float(np.linalg.norm(np.ptp(self.V, axis=0)))

    def _length(self, lp):
        return float(np.linalg.norm(np.diff(self.V[np.r_[lp, lp[:1]]], axis=0), axis=1).sum())

    def frame(self, n):
        """Plan axes: a along world X (along world Y for an area facing X), b = n x a."""
        ref = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        self.n, self.a = n, _unit(ref - n * float(ref @ n))
        self.b = np.cross(n, self.a)

    def plan(self, P):
        d = np.asarray(P, dtype=float) - self.c
        return np.stack([d @ self.a, d @ self.b], axis=-1)

    def on(self, Q, strict=False):
        """The mesh points over plan points Q (the uppermost along the normal); beside the area its closest point,
        or NaN with strict."""
        from mathutils import Vector
        out, n = np.zeros((len(Q), 3)), Vector(self.n)
        for i, (x, y) in enumerate(Q):
            p = x * self.a + y * self.b
            h = self.bvh.ray_cast(Vector(p + 2.0 * self.size * self.n), -n)[0]
            if h is not None:                            # the hit's height only: the hit is single precision
                out[i] = p + float(np.asarray(h, dtype=float) @ self.n) * self.n
                continue
            if strict:
                out[i] = np.nan
                continue
            z = 0.0
            for _ in range(8):                           # the height of the closest point, the plan position kept
                q = self.bvh.find_nearest(Vector(p + z * self.n))[0]
                z1 = float(np.asarray(q, dtype=float) @ self.n)
                done, z = abs(z1 - z) < 1e-9 * self.size, z1
                if done:
                    break
            out[i] = p + z * self.n
        return out + self.c


def corners(area):
    """Four corners of the area's outer border (positions in loops[0], counterclockwise, from the lower left one):
    its sharpest convex corners; three: the middle of the longest side added; a smooth border: the points on the
    diagonals."""
    if not area.loops:
        raise ValueError("the area has no border")
    lp = area.loops[0]
    Q = area.plan(area.V[lp])
    if 0.5 * np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1]) < 0:
        lp = area.loops[0] = lp[::-1]
        Q = area.plan(area.V[lp])
    n = len(Q)
    if n < 4:
        raise ValueError("the area's border has less than four points")
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(np.r_[Q, Q[:1]], axis=0), axis=1))])
    L, w = s[-1], 0.04 * s[-1]

    def at(x):
        x = np.mod(x, L)
        return np.stack([np.interp(x, s, np.r_[Q[:, k], Q[0, k]]) for k in (0, 1)], axis=1)
    A, B = Q - at(s[:-1] - w), at(s[:-1] + w) - Q
    turn = np.degrees(np.arctan2(A[:, 0] * B[:, 1] - A[:, 1] * B[:, 0], (A * B).sum(axis=1)))
    found, left = [], turn.copy()
    while len(found) < 4:
        i = int(np.argmax(left))
        if left[i] < CORNER_DEG:
            break
        found.append(i)
        d = np.abs(s[:-1] - s[i])
        left[np.minimum(d, L - d) < 1.5 * w] = -1.0
    if len(found) == 3:
        f = sorted(found)
        gaps = [(s[f[(k + 1) % 3]] - s[f[k]]) % L for k in range(3)]
        k = int(np.argmax(gaps))
        d = np.abs(s[:-1] - (s[f[k]] + 0.5 * gaps[k]) % L)
        found.append(int(np.argmin(np.minimum(d, L - d))))
    elif len(found) < 3:
        m = 0.5 * (Q.min(axis=0) + Q.max(axis=0))
        half = np.maximum(0.5 * np.ptp(Q, axis=0), 1e-300)
        ang = np.arctan2((Q[:, 1] - m[1]) / half[1], (Q[:, 0] - m[0]) / half[0])
        found = [int(np.argmin(np.abs((ang - t + np.pi) % (2 * np.pi) - np.pi))) for t in np.radians([-135, -45, 45, 135])]
        if len(set(found)) < 4:
            raise ValueError("no four corners found on the area's border")
    f = sorted(found)
    k = int(np.argmin([Q[i].sum() for i in f]))
    return f[k:] + f[:k]


def _even(P, m):
    """m points evenly spaced along the polyline P."""
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.linspace(0.0, s[-1], m)
    return np.stack([np.interp(t, s, P[:, k]) for k in range(3)], axis=1)


def _fit_edge(P, deg):
    B = _basis(deg, np.linspace(0.0, 1.0, len(P)))
    X = np.zeros((deg + 1, 3))
    X[0], X[-1] = P[0], P[-1]
    if deg > 1:
        X[1:-1] = np.linalg.lstsq(B[:, 1:-1], P - np.outer(B[:, 0], P[0]) - np.outer(B[:, -1], P[-1]), rcond=None)[0]
    return X


def patch(area, du, dv, mode="SIMPLE", cs=None, m=33):
    """Simple surface / Match mesh boundaries: the CVs (du + 1, dv + 1, 3). cs: the corners (positions in
    loops[0])."""
    cs = cs or corners(area)
    lp = area.loops[0]
    edges = []
    for k in range(4):
        i, j = cs[k], cs[(k + 1) % 4]
        if mode == "MATCH":
            E = _even(area.V[np.r_[lp[i:], lp[:j + 1]] if j <= i else lp[i:j + 1]], m)
        else:
            A, B = area.V[lp[i]], area.V[lp[j]]
            q = np.linspace(area.plan(A), area.plan(B), 4 * m)
            E = area.on(q)
            E[0], E[-1] = A, B
            E = _even(E, m)
        edges.append(E)
    E = {"v0": edges[0], "u1": edges[1], "v1": edges[2][::-1], "u0": edges[3][::-1]}
    t = np.linspace(0.0, 1.0, m)
    U, W = t[:, None, None], t[None, :, None]
    G = ((1 - W) * E["v0"][:, None] + W * E["v1"][:, None] + (1 - U) * E["u0"][None] + U * E["u1"][None]
         - (1 - U) * (1 - W) * E["v0"][0] - U * (1 - W) * E["v0"][-1] - (1 - U) * W * E["v1"][0] - U * W * E["v1"][-1])
    G[1:-1, 1:-1] = area.on(area.plan(G[1:-1, 1:-1].reshape(-1, 3))).reshape(m - 2, m - 2, 3)
    X = np.zeros((du + 1, dv + 1, 3))
    X[:, 0], X[:, -1] = _fit_edge(E["v0"], du), _fit_edge(E["v1"], du)
    X[0], X[-1] = _fit_edge(E["u0"], dv), _fit_edge(E["u1"], dv)
    if du > 1 and dv > 1:                                # the inner CVs, the edges kept
        Bu, Bv = _basis(du, t), _basis(dv, t)
        R = (G - np.einsum("ai,ijk,bj->abk", Bu, X, Bv)).reshape(m * m, 3)
        A = np.einsum("ai,bj->abij", Bu[:, 1:-1], Bv[:, 1:-1]).reshape(m * m, -1)
        X[1:-1, 1:-1] = np.linalg.lstsq(A, R, rcond=None)[0].reshape(du - 1, dv - 1, 3)
    return X


def theoretical(area, du, dv):
    """Theoretical surface: CVs evenly spaced over the bounding rectangle in the world plane nearest to the area,
    MARGIN larger, their heights fitted to the area's points."""
    k = int(np.argmax(np.abs(area.n)))
    area.frame(np.eye(3)[k] * np.sign(area.n[k]))
    P = np.concatenate([area.V, area.V[area.T].mean(axis=1)])
    Q = area.plan(P)
    lo, hi = Q.min(axis=0), Q.max(axis=0)
    uv = (Q - lo) / np.maximum(hi - lo, 1e-300)
    a, b = -MARGIN, 1.0 + MARGIN
    z = (P - area.c) @ area.n
    A = np.einsum("ai,aj->aij", _basis(du, uv[:, 0], a, b), _basis(dv, uv[:, 1], a, b)).reshape(len(P), -1)
    D = _second_differences(du + 1, dv + 1)              # only where the area says nothing (an empty corner)
    lam = 1e-5 * np.trace(A.T @ A) / max(np.trace(D.T @ D), 1e-300)
    Z = np.linalg.solve(A.T @ A + lam * D.T @ D + 1e-13 * np.trace(A.T @ A) * np.eye(A.shape[1]), A.T @ z)
    x = lo[0] + (a + (b - a) * np.linspace(0, 1, du + 1)) * (hi[0] - lo[0])
    y = lo[1] + (a + (b - a) * np.linspace(0, 1, dv + 1)) * (hi[1] - lo[1])
    return (area.c + x[:, None, None] * area.a + y[None, :, None] * area.b
            + Z.reshape(du + 1, dv + 1)[:, :, None] * area.n)


def _second_differences(nu, nv):
    rows = [np.zeros(nu * nv)]
    for i in range(nu):
        for j in range(nv):
            for ok, st in ((0 < i < nu - 1, nv), (0 < j < nv - 1, 1)):
                if ok:
                    r = np.zeros(nu * nv)
                    r[i * nv + j - st], r[i * nv + j], r[i * nv + j + st] = 1.0, -2.0, 1.0
                    rows.append(r)
    return np.array(rows)


def smooth(X, factor):
    """Alias' Smooth: every row and every column of CVs smoothed by itself (its ends kept; the distance moved
    against the second differences, weight SMOOTH_WEIGHT x factor^2), both moves added."""
    w = SMOOTH_WEIGHT * factor * factor

    def line(P):                                         # along the first axis
        n = len(P)
        if n < 3 or w <= 0.0:
            return np.zeros_like(P)
        D = np.zeros((n - 2, n))
        for i in range(n - 2):
            D[i, i:i + 3] = 1.0, -2.0, 1.0
        M, F = np.eye(n) + w * D.T @ D, P.reshape(n, -1)
        Y = F.copy()
        Y[1:-1] = np.linalg.solve(M[1:-1, 1:-1], F[1:-1] - M[1:-1][:, [0, -1]] @ F[[0, -1]])
        return (Y - F).reshape(P.shape)
    return X + line(X) + np.swapaxes(line(np.swapaxes(X, 0, 1)), 0, 1)


def surface(X, mode):
    """The SurfT of a patch's CVs."""
    nu, nv = X.shape[:2]
    a, b = (-MARGIN, 1.0 + MARGIN) if mode == "THEORETICAL" else (0.0, 1.0)
    return (nu - 1, nv - 1, [a] * nu + [b] * nu, [a] * nv + [b] * nv, nu, nv, [tuple(map(float, p)) for p in X.reshape(-1, 3)],
            None)


def deviation(sc, area, S, n=25):
    """The largest distance between the surface (over the area) and the mesh."""
    from mathutils import Vector
    t = [(u, v) for u in np.linspace(0, 1, n) for v in np.linspace(0, 1, n)]
    P = np.array(sc.surface_eval(S, t)[0])
    on = ~np.isnan(area.on(area.plan(P), strict=True)[:, 0])
    return max([float(area.bvh.find_nearest(Vector(p - area.c))[3]) for p in P[on]], default=0.0)
