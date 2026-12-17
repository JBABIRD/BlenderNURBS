# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface From Mesh's surfaces as Alias 2027.1 builds them (alias_check/SURFACE_FROM_MESH_2027.md): one patch of the
asked degrees, one span, untrimmed, over an area of a mesh.

- Simple surface: four corners on the area's border joined by straight lines, each line laid onto the mesh along the
  mean of the mesh normals at its two ends, the patch laid on the mesh (on a disc: the inscribed square). Where there is
  no mesh (a hole, a missing part) nothing is fitted.
- Match mesh boundaries: the same corners, the edges fitted to the area's border between them.
- Theoretical surface: over the area's bounding rectangle in the world plane nearest to it, 5 % larger on every side
  (parameters -0.05 .. 1.05, 0 .. 1 over the area).
- Smooth: the CVs traded against their second differences (Alias' Smooth Factor).

Corners: Surfcore takes the four sharpest corners of the border; Alias' lie on them or up to four vertices beside. Of
more than four like corners (an L) those nearest to the corners of the border's box, as Alias.
The in-canvas manipulators (meshman.py) give other corners (place_corners) or turn the Theoretical plane (plane_frame).
"""
import numpy as np

SMOOTH_WEIGHT = 5.36          # x Smooth Factor^2: the weight of the second differences (Alias, within 0.03 mm)
MARGIN = 0.05                 # Theoretical surface: how far it runs past the area, x its size
BESIDE = 0.02                 # how far beside the area (x its size) a point still counts as on its border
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
        self.n0 = _unit(n)                               # the area's own side, whatever plane it is seen in
        self.frame(self.n0)
        self.bvh = BVHTree.FromPolygons([tuple(v - self.c) for v in self.V], [tuple(map(int, t)) for t in self.T])
        self.size = float(np.linalg.norm(np.ptp(self.V, axis=0)))

    def normal(self, p):
        """The mesh's normal at its point nearest p (between the vertices' normals; on the area's side)."""
        from mathutils import Vector
        if not hasattr(self, "vn"):
            A, B, C = (self.V[self.T[:, k]] for k in range(3))
            f, self.vn = np.cross(B - A, C - A), np.zeros_like(self.V)
            for k in range(3):
                np.add.at(self.vn, self.T[:, k], f)
            self.vn /= np.maximum(np.linalg.norm(self.vn, axis=1), 1e-300)[:, None]
        q, _n, i, _d = self.bvh.find_nearest(Vector(np.asarray(p, dtype=float) - self.c))
        A = self.V[self.T[i]] - self.c
        w = np.linalg.lstsq(np.stack([A[1] - A[0], A[2] - A[0]], axis=1), np.asarray(q, dtype=float) - A[0], rcond=None)[0]
        return _unit(np.array([1.0 - w.sum(), *w]) @ self.vn[self.T[i]])

    def along(self, P, d):
        """The mesh points met from the points P along the direction d (the uppermost); None where there is no mesh
        near (a point just beside the border: the border's)."""
        from mathutils import Vector
        out = []
        for p in np.asarray(P, dtype=float) - self.c:
            h = self.bvh.ray_cast(Vector(p + 2.0 * self.size * d), Vector(-d))[0]
            if h is not None:                            # only the hit's place along d: it is single precision
                out.append(p + float((np.asarray(h, dtype=float) - p) @ d) * d + self.c)
                continue
            for _ in range(20):
                q = np.asarray(self.bvh.find_nearest(Vector(p))[0], dtype=float)
                step = float((q - p) @ d)
                p = p + step * d
                if abs(step) < 1e-9 * self.size:
                    break
            out.append(q + self.c if np.linalg.norm(q - p) < BESIDE * self.size else None)
        return out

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


def _border(area):
    """The plan points of the area's outer border, which is turned counterclockwise."""
    if not area.loops:
        raise ValueError("the area has no border")
    Q = area.plan(area.V[area.loops[0]])
    if 0.5 * np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1]) < 0:
        area.loops[0] = area.loops[0][::-1]
        Q = Q[::-1]
    return Q


def border_at(area, p):
    """(place, point) of the outer border nearest the point p; place 2.5: half way from its vertex 2 to 3."""
    A = area.V[area.loops[0]]
    D = np.roll(A, -1, axis=0) - A
    t = np.clip(((p - A) * D).sum(axis=1) / np.maximum((D * D).sum(axis=1), 1e-300), 0.0, 1.0)
    t = np.where(t < 1e-9, 0.0, np.where(t > 1 - 1e-9, 1.0, t))
    X = A + t[:, None] * D
    i = int(np.argmin(((X - p) ** 2).sum(axis=1)))
    return float((i + t[i]) % len(A)), X[i]


def place_corners(area, P, mode):
    """Four given corners (points near the area, in the order of `corners`) put on the mesh: (points, places on the
    border: the nearest ones; None for Simple surface). As Alias no place is refused, also when the patch folds; in
    Match mesh boundaries the corners must only keep their order along the border (ValueError otherwise)."""
    from mathutils import Vector
    P = np.array(P, dtype=float).reshape(4, 3)
    _border(area)
    for k in range(4):
        x = np.asarray(area.bvh.find_nearest(Vector(P[k] - area.c))[0], dtype=float) + area.c
        if np.linalg.norm(x - P[k]) > 1e-6 * area.size:  # (single precision: a point on the mesh stays itself)
            P[k] = x
    if mode != "MATCH":
        return P, None
    at = [border_at(area, p) for p in P]
    n, q = len(area.loops[0]), [a[0] for a in at]
    steps = [(q[(k + 1) % 4] - q[k]) % n for k in range(4)]
    if min(steps) < 1e-9 or abs(sum(steps) - n) > 1e-6:
        raise ValueError("the corners must keep their order along the border")
    for k in range(4):                                   # (the border's own point, when it is that)
        if np.linalg.norm(at[k][1] - P[k]) < 1e-5 * area.size:
            P[k] = at[k][1]
    return P, q


def corners(area):
    """Four corners of the area's outer border (positions in loops[0], counterclockwise, from the lower left one):
    its sharpest convex corners; three: the middle of the longest side added; a smooth border: the points on the
    diagonals."""
    Q = _border(area)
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
    while len(found) < 8:
        i = int(np.argmax(left))
        if left[i] < CORNER_DEG:
            break
        found.append(i)
        d = np.abs(s[:-1] - s[i])
        left[np.minimum(d, L - d) < 1.5 * w] = -1.0
    if len(found) > 4:                                   # more than four like ones: the nearest to the box' corners
        like = [i for i in found if turn[i] > 0.8 * turn[found[3]]]
        lo, hi = Q.min(axis=0), Q.max(axis=0)
        near = [min(like, key=lambda i: float(np.linalg.norm(Q[i] - c)))
                for c in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
        found = near if len(like) > 4 and len(set(near)) == 4 else found[:4]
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


def _fit_edge(P, deg, t=None):
    """The edge's CVs through the points P (parameters t, or even ones), its ends kept."""
    t = np.linspace(0.0, 1.0, len(P)) if t is None else np.asarray(t, dtype=float)
    B = _basis(deg, t)
    X = np.zeros((deg + 1, 3))
    X[0], X[-1] = P[0], P[-1]
    if deg > 1:
        A, R = B[:, 1:-1], P - np.outer(B[:, 0], P[0]) - np.outer(B[:, -1], P[-1])
        if np.diff(t).max() > 0.1:                       # a part without mesh: the CVs there run on evenly
            D = 1e-2 * _second_differences(deg + 1, 1)
            A, R = np.concatenate([A, D[:, 1:-1]]), np.concatenate([R, -D[:, [0, -1]] @ X[[0, -1]]])
        X[1:-1] = np.linalg.lstsq(A, R, rcond=None)[0]
    return X


def line_on(area, A, B, m):
    """Simple surface's edge from A to B: (points, parameters): the straight line, evenly divided, laid onto the mesh
    along the mean of the mesh normals at A and B (Alias, within 0.1 mm); none where there is no mesh."""
    d = area.normal(A) + area.normal(B)
    d = _unit(d) if np.linalg.norm(d) > 1e-6 else area.n
    t = np.linspace(0.0, 1.0, m)
    E = area.along(A + (B - A) * t[:, None], d)
    E[0], E[-1] = A, B
    on = [i for i in range(m) if E[i] is not None]
    return np.array([E[i] for i in on]), t[on]


def edge_points(area, mode="SIMPLE", cs=None, pts=None, m=33):
    """The patch's four edges round the patch from corner to corner: (at most m points, their parameters) each. cs:
    the corners (positions in loops[0]); pts: given corner points instead (place_corners)."""
    if pts is None:
        cs = cs or corners(area)
        P = area.V[area.loops[0][cs]]
    else:
        P, cs = place_corners(area, pts, mode)
    lp = area.loops[0]
    edges = []
    for k in range(4):
        A, B = P[k], P[(k + 1) % 4]
        if mode == "MATCH":
            i, n = cs[k], len(lp)
            along = np.arange(int(np.floor(i)) + 1, int(np.ceil(i + (cs[(k + 1) % 4] - i) % n)))
            E = np.concatenate([A[None], area.V[lp[along % n]], B[None]])
            edges.append((_even(E, m), np.linspace(0.0, 1.0, m)))
        else:
            edges.append(line_on(area, A, B, m))
    return edges


def patch_edges(area, mode="SIMPLE", cs=None, pts=None, m=33):
    """The patch's four edges as point rows (edge_points)."""
    return [E for E, _t in edge_points(area, mode, cs, pts, m)]


def patch(area, du, dv, mode="SIMPLE", cs=None, m=33, pts=None):
    """Simple surface / Match mesh boundaries: the CVs (du + 1, dv + 1, 3). cs / pts: the corners (patch_edges)."""
    t = np.linspace(0.0, 1.0, m)
    fit, full = [], []
    for k, (E, te) in enumerate(edge_points(area, mode, cs, pts, m)):
        fit.append(_fit_edge(E, (du, dv)[k % 2], te))
        full.append(np.stack([np.interp(t, te, E[:, q]) for q in range(3)], axis=1))
    v0, u1, v1, u0 = full[0], full[1], full[2][::-1], full[3][::-1]
    U, W = t[:, None, None], t[None, :, None]
    G = ((1 - W) * v0[:, None] + W * v1[:, None] + (1 - U) * u0[None] + U * u1[None]
         - (1 - U) * (1 - W) * v0[0] - U * (1 - W) * v0[-1] - (1 - U) * W * v1[0] - U * W * v1[-1])
    G[1:-1, 1:-1] = area.on(area.plan(G[1:-1, 1:-1].reshape(-1, 3)), strict=True).reshape(m - 2, m - 2, 3)
    X = np.zeros((du + 1, dv + 1, 3))
    X[:, 0], X[:, -1], X[0], X[-1] = fit[0], fit[2][::-1], fit[3][::-1], fit[1]
    if du > 1 and dv > 1:                                # the inner CVs, the edges kept; only where there is mesh
        Bu, Bv = _basis(du, t), _basis(dv, t)
        on = ~np.isnan(G[:, :, 0])
        on[[0, -1]] = on[:, [0, -1]] = False
        R = (G - np.einsum("ai,ijk,bj->abk", Bu, X, Bv))[on]
        A = np.einsum("ai,bj->abij", Bu[:, 1:-1], Bv[:, 1:-1])[on].reshape(len(R), -1)
        if len(R) < (m - 2) ** 2:                        # the CVs over a missing part run on evenly
            D = _second_differences(du + 1, dv + 1)
            inner = np.zeros((du + 1, dv + 1), dtype=bool)
            inner[1:-1, 1:-1] = True
            w = 1e-3 * np.sqrt(max(len(R), 1))
            A, R = np.concatenate([A, w * D[:, inner.ravel()]]), np.concatenate([R, -w * D @ X.reshape(-1, 3)])
        X[1:-1, 1:-1] = np.linalg.lstsq(A, R, rcond=None)[0].reshape(du - 1, dv - 1, 3)
    return X


def turn_matrix(turn):
    """(Turn, Tilt U, Tilt V) in degrees -> the plane's axes U, V, normal (columns) in the unturned plane's axes: first
    turned about the normal, then U's arrow lifted by Tilt U, then V's by Tilt V."""
    (cz, cy, cx), (sz, sy, sx) = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    return (np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1.0]]) @ np.array([[cy, 0, -sy], [0, 1.0, 0], [sy, 0, cy]])
            @ np.array([[1.0, 0, 0], [0, cx, -sx], [0, sx, cx]]))


def turn_angles(R):
    """The inverse of turn_matrix."""
    return tuple(float(x) for x in np.degrees([np.arctan2(R[1, 0], R[0, 0]), np.arcsin(np.clip(R[2, 0], -1, 1)),
                                               np.arctan2(R[2, 1], R[2, 2])]))


def plane_frame(area, turn=None):
    """Give the area the Theoretical plane: the world plane nearest to it, turned by turn (turn_matrix). Returns the
    unturned axes (columns). ValueError when the area would stand on edge in it."""
    k = int(np.argmax(np.abs(area.n0)))
    area.frame(np.eye(3)[k] * np.sign(area.n0[k]))
    F = np.stack([area.a, area.b, area.n], axis=1)
    if turn is not None and any(turn):
        G = F @ turn_matrix(turn)
        if float(G[:, 2] @ area.n0) < 0.17:
            area.frame(area.n0)
            raise ValueError("the plane would stand on edge to the area")
        area.a, area.b, area.n = G[:, 0], G[:, 1], G[:, 2]
    return F


def theoretical(area, du, dv, turn=None):
    """Theoretical surface: CVs evenly spaced over the bounding rectangle in the world plane nearest to the area
    (turned by turn: plane_frame), MARGIN larger, their heights fitted to the area's points."""
    plane_frame(area, turn)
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
