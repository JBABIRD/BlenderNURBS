# SPDX-License-Identifier: GPL-3.0-or-later
"""Along a curve on a mesh: Mesh Extract Theoretical Intersection, Mesh Edge Reconstruct and Mesh Collar, after Alias 2027.1
(alias_check/MESH_TOOLS_2027.md, "Second part").

A rounded edge of a scan: a tube round the guide curve (its radius the "distance" in the windows) holds the rounding; in every
section across the guide a line is fitted to the mesh on either side just outside the tube, over Sampling factor x distance.
The two lines cross at the theoretical edge, the mesh's point nearest to it is on the feature curve, and where the tube meets
the mesh run the tangent lines. Mesh Edge Reconstruct spans a surface from the guide curve (as Alias; or from the theoretical
edge) to either tangent line and takes the mesh between them out."""
import copy
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import meshcore as mc


# ---------------------------------------------------------------------------------------- the mesh near a curve

def polyline(crv, n=32):
    from . import sc
    if crv[0] == 1:                                       # (through a border's hundreds of points: its CVs say it all)
        return np.asarray(crv[2], float)
    return np.asarray(sc.curve_polyline(crv, n), float)


def even(P, n):
    """(n points evenly spaced along a polyline, its length)."""
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.linspace(0.0, d[-1], n)
    return np.column_stack([np.interp(t, d, P[:, i]) for i in range(3)]), float(d[-1])


def tangents(P, closed):
    T = np.gradient(P, axis=0)
    if closed:
        T[0] = T[-1] = P[1] - P[-2]
    return T / np.maximum(np.linalg.norm(T, axis=1), 1e-300)[:, None]


def gather(meshes, P, reach):
    """The meshes' triangles within `reach` of the box round the points P, in world space, as one (V, T); coincident vertices
    are one."""
    lo, hi = P.min(axis=0) - reach, P.max(axis=0) + reach
    VV, TT, n = [], [], 0
    for m in meshes:
        V, T, _F = mc.arrays(m)
        if not len(T):
            continue
        q = V[T]
        T = T[(q.max(axis=1) >= lo).all(axis=1) & (q.min(axis=1) <= hi).all(axis=1)]
        if not len(T):
            continue
        used, t = np.unique(T, return_inverse=True)
        VV.append(V[used])
        TT.append(t.reshape(-1, 3) + n)
        n += len(used)
    if not VV:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    V, T = np.concatenate(VV), np.concatenate(TT)
    step = 1e-6 * max(float(np.max(hi - lo)), 1e-300)
    _, first, inv = np.unique(np.round((V - lo) / step).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    T = inv.reshape(-1)[T]
    T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])]
    return V[first], T


def nearest_triangles(V, T, points):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons(V.tolist(), T.tolist())
    return [tree.find_nearest(Vector(p))[2] for p in points]


def slice_lines(V, T, p, n, reach):
    """The mesh cut by the plane through p with normal n, within about `reach` of p: polylines (k, 3)."""
    D = (V - p) @ n
    D = np.where(D == 0.0, 1e-12 * reach, D)
    S = D[T] > 0.0
    k = S.sum(axis=1)
    cut = np.flatnonzero((k == 1) | (k == 2))
    if not len(cut):
        return []
    q = V[T[cut]] - p
    cut = cut[np.einsum("ijk,ijk->ij", q, q).min(axis=1) <= (reach + np.linalg.norm(q[:, 1] - q[:, 0], axis=1)
                                                            + np.linalg.norm(q[:, 2] - q[:, 0], axis=1)) ** 2]
    if not len(cut):
        return []
    t, s = T[cut], S[cut]
    odd = np.where((s.sum(axis=1) == 1)[:, None], s, ~s).argmax(axis=1)
    r = np.arange(len(cut))
    o = t[r, odd]
    keys, ends = [], {}
    for j in (1, 2):
        a = t[r, (odd + j) % 3]
        w = D[o] / (D[o] - D[a])
        X = V[o] + w[:, None] * (V[a] - V[o])
        ks = list(zip(np.minimum(o, a).tolist(), np.maximum(o, a).tolist()))
        ends.update(zip(ks, X))
        keys.append(ks)
    near = {}
    for a, b in zip(*keys):
        near.setdefault(a, []).append(b)
        near.setdefault(b, []).append(a)
    out, left = [], set(near)
    starts = [k for k in near if len(near[k]) == 1]
    for first in starts + list(near):
        if first not in left:
            continue
        line, at = [first], first
        left.discard(first)
        while True:
            nxt = next((x for x in near[at] if x in left), None)
            if nxt is None:
                break
            line.append(nxt)
            left.discard(nxt)
            at = nxt
        if len(line) > 2 and first in near[at]:
            line.append(first)
        out.append(np.array([ends[k] for k in line]))
    return out


# ---------------------------------------------------------------------------------------- sections of an edge

def _nearest_on(L, p):
    """(distance, segment, share of the segment, point) of a polyline's point nearest p."""
    a, d = L[:-1], np.diff(L, axis=0)
    t = np.clip(((p - a) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300), 0.0, 1.0)
    q = a + t[:, None] * d
    r = np.linalg.norm(q - p, axis=1)
    i = int(np.argmin(r))
    return float(r[i]), i, float(t[i]), q[i]


def _leaves(L, p, r):
    """Walking along the polyline from its start: (the points up to where it first leaves the ball of radius r round p, the
    crossing point last; the rest from there), or None when it stays inside."""
    d = np.linalg.norm(L - p, axis=1)
    far = np.flatnonzero(d > r)
    if not len(far) or far[0] == 0:
        return None
    i = int(far[0])
    a, e = L[i - 1] - p, L[i] - L[i - 1]
    A, B, C = e @ e, 2.0 * (a @ e), a @ a - r * r
    t = (-B + math.sqrt(max(B * B - 4.0 * A * C, 0.0))) / (2.0 * max(A, 1e-300))
    x = L[i - 1] + min(max(t, 0.0), 1.0) * e
    return np.vstack([L[:i], x]), np.vstack([x, L[i:]])


def _flank(L, p, r, width, samples):
    """One side of a section: (tangent point on the tube, unit direction away from the edge, the path to it), or None."""
    cut = _leaves(L, p, r)
    if cut is None:
        return None
    path, rest = cut
    end = _leaves(rest, p, r + width)
    zone = end[0] if end is not None else rest
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(zone, axis=0), axis=1))])
    if s[-1] < 0.3 * width:
        return None
    x = np.linspace(0.0, s[-1], max(3, samples))
    Q = np.column_stack([np.interp(x, s, zone[:, i]) for i in range(3)])
    c = Q.mean(axis=0)
    d = np.linalg.svd(Q - c)[2][0]
    d = d if d @ (Q[-1] - Q[0]) > 0 else -d
    return c + d * ((path[-1] - c) @ d), d, path


def _to_surfaces(c, d, surfaces, most):
    """Where the line from c against direction d meets one of the surfaces (S, loops), or the tangent plane at its border
    when it ends close by: the point, or None."""
    from . import sc
    best = None
    for S, loops in surfaces:
        s = 0.0
        for _ in range(30):
            row = sc.face_closest_many(S, loops, [tuple(map(float, c - s * d))])[0]
            q, n = np.array(row[2], float), np.array(row[4], float)
            fall = float(n @ d)
            if abs(fall) < 0.02:
                break
            new = float(n @ (c - q)) / fall
            if not -0.2 * most <= new <= most:
                break
            done, s = abs(new - s) <= 1e-9 * most, new
            if done:
                if np.linalg.norm(c - s * d - q) <= 0.02 * most and (best is None or s < best[0]):
                    best = (s, c - s * d)
                break
    return best[1] if best else None


class Station:
    """One section of an edge: theoretical point X, feature point F, per side the tangent point C, the direction D away from
    the edge and the path on the mesh to C (one side only beside a surface); the guide's point P there, its direction T, the
    length s along it, the tube's radius r."""
    __slots__ = ("X", "F", "C", "D", "path", "P", "T", "s", "r", "rim")


STEPS = 32                                                # Alias' sections along a guide: 32 equal steps


def halvings(line, tol):
    """1, 2, 4 .. equal steps of a polyline's length: the fewest whose chords stay within tol of it. Alias' Edge Reconstruct: 32 on
    60 and 75 degrees of a radius of 100 mm, 16 on 30 and 45, 1 on a straight guide: a tolerance between 0.0301 and 0.0535 mm."""
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    n = 1
    while n < 1024:
        P = even(line, n + 1)[0]
        q = np.minimum((d / max(d[-1], 1e-300) * n).astype(int), n - 1)
        e = P[q + 1] - P[q]
        f = np.clip(((line - P[q]) * e).sum(axis=1) / np.maximum((e * e).sum(axis=1), 1e-300), 0.0, 1.0)
        if float(np.linalg.norm(P[q] + f[:, None] * e - line, axis=1).max()) <= tol:
            break
        n *= 2
    return n


def to_border(V, T, line, reach):
    """Alias' Edge Reconstruct: a guide that ends less than `reach` (at the start, at the end) before the mesh's border runs on
    straight to it, and the last section lies along the border. (The polyline, [the section's normal there or None] at both ends)."""
    out, ends = line, [None, None]
    _e, inv, count, u = mc.half_edges(T)
    rim = u[count == 1]
    owner = np.zeros(len(u), int)
    owner[inv] = np.arange(len(inv)) % len(T)             # (the triangle a border edge belongs to)
    owner = owner[count == 1]
    if not len(rim) or np.linalg.norm(line[0] - line[-1]) < 1e-6 * np.linalg.norm(np.ptp(line, axis=0)):
        return out, ends
    A, D = V[rim[:, 0]], V[rim[:, 1]] - V[rim[:, 0]]
    L = np.maximum(np.linalg.norm(D, axis=1), 1e-300)
    D = D / L[:, None]
    for i, (p, q) in enumerate(((line[0], line[1]), (line[-1], line[-2]))):
        t = (p - q) / max(np.linalg.norm(p - q), 1e-300)
        b = D @ t
        w = p - A
        den = np.maximum(1.0 - b * b, 1e-9)
        x = np.clip(((w * D).sum(axis=1) - b * (w @ t)) / den, 0.0, L)     # on the border's edge, nearest to the ray
        Q = A + x[:, None] * D
        s = (Q - p) @ t
        off = np.linalg.norm(Q - p - s[:, None] * t, axis=1)
        ok = np.flatnonzero((np.abs(b) < 0.5) & (s > 0.01 * reach[i]) & (s < reach[i] * (1.0 - 1e-4)) & (off < 0.1 * reach[i]))
        if not len(ok):
            continue
        k = ok[s[ok].argmin()]
        v = V[T[owner[k]]]
        n = np.cross(D[k], np.cross(v[1] - v[0], v[2] - v[0]))      # the section: along the border, square to the mesh
        n /= max(np.linalg.norm(n), 1e-300) * (1.0 if n @ t > 0.0 else -1.0)
        e = p + (float((Q[k] - p) @ n) / float(t @ n) - 1e-3 * reach[i]) * t      # (a hair inside: the section still meets the mesh)
        out = np.vstack([e, out]) if i == 0 else np.vstack([out, e])
        ends[i] = -n if i == 0 else n
    return out, ends


def stations(V, T, guide, step, radius, factor, samples=20, surfaces=(), points=None, ends=(None, None)):
    """Sections across the guide (a polyline) every `step` (0: in 32 equal steps of its length), or at the given points of it.
    radius: a number, or (at the start, at the end); ends: the first / last section's normal when it is not the guide's direction.
    Returns a list with None where no edge was found."""
    lo, hi = (radius, radius) if np.isscalar(radius) else radius
    length = float(np.linalg.norm(np.diff(guide, axis=0), axis=1).sum())
    if length <= 0.0:
        raise ValueError("the guide curve has no length")
    n = int(min(2000, max(5, round(length / step) + 1))) if step > 0.0 else STEPS + 1
    P = even(guide, n)[0] if points is None else np.asarray(points, float)
    n = len(P)
    at = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    at *= length / max(at[-1], 1e-300)
    closed = np.linalg.norm(P[0] - P[-1]) < 1e-6 * length
    Tn = tangents(P, closed)
    for i in (0, -1):
        if ends[i] is not None:
            Tn[i] = ends[i]
    out, before = [], None
    for i, (p, t) in enumerate(zip(P, Tn)):
        r = lo + (hi - lo) * at[i] / length
        w = r * factor
        lines = slice_lines(V, T, p, t, r + w)
        ranked = sorted(((_nearest_on(L, p), k) for k, L in enumerate(lines) if len(L) > 1), key=lambda x: x[0][0])
        sides = []
        if ranked and ranked[0][0][0] < r:
            (_d, j, _s, q), k = ranked[0]
            L = lines[k]
            ring = np.linalg.norm(L[0] - L[-1]) < 1e-9 * r and len(L) > 3
            fwd = np.vstack([q, L[j + 1:], L[1:j + 1]]) if ring else np.vstack([q, L[j + 1:]])
            back = np.vstack([q, L[:j + 1][::-1], L[j + 1:-1][::-1]]) if ring else np.vstack([q, L[:j + 1][::-1]])
            for half in (fwd, back):
                f = _flank(half, p, r, w, samples)
                if f is not None:
                    sides.append(f)
            if len(sides) == 1:                           # two meshes whose borders only meet
                for (_d2, _j, _s2, _q2), k2 in ranked[1:]:
                    M = lines[k2]
                    e = [np.linalg.norm(M[0] - p), np.linalg.norm(M[-1] - p)]
                    if min(e) < r:
                        f = _flank(M if e[0] <= e[1] else M[::-1], p, r, w, samples)
                        if f is not None:
                            sides.append(f)
                            break
        x = _edge(p, r, sides, surfaces, lines)
        if x is not None and len(x.C) == 2 and before is not None and len(before.C) == 2:
            same = np.linalg.norm(x.C[0] - before.C[0]) + np.linalg.norm(x.C[1] - before.C[1])
            other = np.linalg.norm(x.C[0] - before.C[1]) + np.linalg.norm(x.C[1] - before.C[0])
            if other < same:
                x.C, x.D, x.path = x.C[::-1], x.D[::-1], x.path[::-1]
        if x is not None:
            x.P, x.T, x.s, x.r = p, t, float(at[i]), r
            x.rim = ends[0 if i == 0 else -1] is not None and i in (0, n - 1)      # (it lies along the mesh's border)
        before = x or before
        out.append(x)
    return out


def _edge(p, r, sides, surfaces, lines):
    if not sides:
        return None
    s = Station()
    if surfaces:
        hits = []
        for f in sides:
            q = _to_surfaces(f[0], f[1], surfaces, 3.0 * r)
            if q is not None:
                hits.append((float(np.linalg.norm(q - p)), q, f))
        if not hits:
            return None
        _d, s.X, f = min(hits, key=lambda h: h[0])
        s.F, s.C, s.D, s.path = s.X, [f[0]], [f[1]], [f[2]]
        return s
    if len(sides) < 2:
        return None
    (ca, da, pa), (cb, db, pb) = sides
    b = float(da @ db)
    if abs(b) > math.cos(math.radians(3.0)):              # in line: no edge here
        return None
    w = ca - cb
    den = 1.0 - b * b
    x = 0.5 * ((ca + (b * (db @ w) - da @ w) / den * da) + (cb + (db @ w - b * (da @ w)) / den * db))
    if np.linalg.norm(x - p) > 3.0 * r or (ca - x) @ da <= 0.0 or (cb - x) @ db <= 0.0:
        return None
    s.X, s.C, s.D, s.path = x, [ca, cb], [da, db], [pa, pb]
    s.F = min((_nearest_on(L, x) for L in (pa, pb) if len(L) > 1), key=lambda k: k[0])[3]
    return s


def fit_rows(rows, degree, spans, tol):
    """Curves through several rows of points with one parametrization (the first row's): (knots, degree, CVs per row, the
    largest distance from the points at their own parameters). spans 0: the fewest within tol."""
    from .curveedit import basis_matrix
    A = rows[0]
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=1))])
    t = d / max(d[-1], 1e-300)
    n = len(A)
    degree = min(degree, n - 1)
    best = None
    for su in range(1, max(1, min(64, n - degree)) + 1) if not spans else [max(1, min(spans, n - degree))]:
        k = [0.0] * (degree + 1) + [j / su for j in range(1, su)] + [1.0] * (degree + 1)
        N = np.asarray(basis_matrix(k, degree, t))
        out, worst = [], 0.0
        for R in rows:
            C = np.zeros((N.shape[1], 3))
            C[0], C[-1] = R[0], R[-1]
            if N.shape[1] > 2:
                C[1:-1] = np.linalg.lstsq(N[:, 1:-1], R - N[:, [0]] * R[0] - N[:, [-1]] * R[-1], rcond=None)[0]
            worst = max(worst, float(np.linalg.norm(N @ C - R, axis=1).max()))
            out.append(C)
        if best is None or worst < best[3]:
            best = (k, degree, out, worst)
        if worst <= tol:
            break
    return best


# Alias' blend with G2 at one end and G0 at the other, 6 CVs: how far each stands from the G2 end's tangent line, as a share of
# the G0 end's (blendstage.FREE[2, 0] with the first three on the line); along that line they are a fifth apart
BEND = np.array([0.0, 0.0, 0.0, 0.2043112, 0.5253672, 1.0])


def flank_rows(st, j):
    """The six CV rows of Mesh Edge Reconstruct's surface on side j, from the tangent line (tangent to the mesh there, G2) to
    the guide curve: [6] arrays of one point per station."""
    C, D, P = (np.array([v(x) for x in st]) for v in (lambda x: x.C[j], lambda x: x.D[j], lambda x: x.P))
    along = ((P - C) * D).sum(axis=1)[:, None] * D
    off = P - C - along
    return [C + i / 5.0 * along + BEND[i] * off for i in range(6)]


def through(rows):
    """Cubics through rows of points, knots 0, 1, 2 .., no curvature at the ends: (knots, 3, CVs per row, 0)."""
    from .curveedit import basis_matrix
    n = len(rows[0])
    k = [0.0] * 4 + [float(i) for i in range(1, n - 1)] + [float(n - 1)] * 4
    A = np.zeros((n + 2, n + 2))
    A[1:-1] = np.asarray(basis_matrix(k, 3, np.arange(n, dtype=float)))
    A[0, :3] = A[-1, :-4:-1] = (1.0, -1.5, 0.5)           # the second derivative, the first spans being one long
    out = np.linalg.solve(A, np.concatenate([np.zeros((1, 3 * len(rows))), np.hstack(rows), np.zeros((1, 3 * len(rows)))]))
    return k, 3, [out[:, 3 * i:3 * i + 3] for i in range(len(rows))], 0.0


def curve_of(P, degree=1, spans=0, tol=0.0):
    """(CurveT, its largest distance from the points): degree 1 through them all, or fitted."""
    if degree == 1:
        d = np.linalg.norm(np.diff(P, axis=0), axis=1)
        P = P[np.concatenate([[True], d > 1e-9 * max(float(d.sum()), 1e-300)])]
        n = len(P)
        return (1, [0.0] + [float(i) for i in range(n)] + [float(n - 1)], [tuple(map(float, p)) for p in P], None), 0.0
    k, deg, C, e = fit_rows([P], degree, spans, tol)
    return (deg, k, [tuple(map(float, p)) for p in C[0]], None), e


def _inputs(op, context, surfaces=False):
    """(guide curves, meshes, surfaces) among the picks; None and a message when something is missing."""
    from . import is_surface
    from .curves import is_sc_curve
    from .meshtools import _meshes
    sel = context.selected_objects
    curves = [o for o in sel if is_sc_curve(o)]
    ms = _meshes(context)
    if not curves or not ms:
        op.report({'INFO'}, f"{op.bl_label}: pick a curve along the rounded edge (a guide) and the mesh")
        return None
    if not any(len(m.data.polygons) for m in ms):
        op.report({'WARNING'}, f"{op.bl_label}: the picked mesh has no faces")
        return None
    return curves, ms, [o for o in sel if is_surface(o) and not o.get("sc_display")] if surfaces else []


def _find(op, g, ms, surfaces=(), by_parameter=False, line=None, least=1):
    """(The stations along guide object g, or along the polyline `line`, that show an edge, how many were looked at); ValueError
    when there are too few. Without a Section distance as Alias: by_parameter 32 equal steps of the curve's parameter, else as many of
    its length as the guide's bend asks for (halvings), `least` or more; there a guide ending near the mesh's border runs on to it
    (to_border; the steps stay as long as they were)."""
    from . import sc
    from .surftools import curve_world
    points, crv, ends = None, None, (None, None)
    if line is None:
        crv = curve_world(g)
        line = polyline(crv)
    if by_parameter and op.cross_curve_distance <= 0.0:
        a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
        points = [sc.curve_eval(crv, a + (b - a) * i / STEPS, 0)[0] for i in range(STEPS + 1)]
    r = (op.radius, op.end_radius if op.variable else op.radius)
    V, T = gather(ms, line, 1.5 * max(r) * (1.0 + op.sampling_factor) + max(r))
    if not len(T):
        raise ValueError("the guide curve is not near the mesh")
    if not by_parameter and crv is not None:
        from .units import mm_per_unit
        fine = polyline(crv, 256)
        n = max(least, halvings(fine, 0.04 / mm_per_unit(bpy.context.scene)))
        step = float(np.linalg.norm(np.diff(fine, axis=0), axis=1).sum()) / n
        line, ends = to_border(V, T, fine, r)
        if op.cross_curve_distance <= 0.0:
            longer = float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())
            points = even(line, max(n, round(longer / step)) + 1)[0]
    st = stations(V, T, line, op.cross_curve_distance, r, op.sampling_factor, op.samples, surfaces, points, ends)
    good = [x for x in st if x is not None]
    if len(good) < min(3, len(st)) or len(good) < 0.2 * len(st):
        raise ValueError(f"an edge was found in {len(good)} of {len(st)} sections: the guide curve must run along the rounded "
                         f"edge, and {op.DISTANCE} reach over the rounding to the flat mesh beyond it")
    return good, len(st)


def feature_guide(V, T, clicks, radius, factor, samples=20):
    """A guide from a few points clicked along a rounded edge, as a polyline: the points joined, pulled onto the mesh, then moved
    in every section onto the middle of the rounding (the mesh's point nearest to the theoretical edge) until it stays."""
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons(V.tolist(), T.tolist())
    P = even(np.asarray(clicks, float), STEPS + 1)[0]
    for _ in range(3):
        P = even(np.array([tree.find_nearest(p.tolist())[0] for p in P], float), STEPS + 1)[0]
    least = None
    for _ in range(12):
        st = stations(V, T, P, 0.0, radius, factor, samples, (), P)
        good = [i for i, x in enumerate(st) if x is not None]
        if len(good) < 3:
            raise ValueError("no rounded edge was found along the points: the distance must reach over the rounding to the flat mesh "
                             "beyond it")
        Q = np.column_stack([P[:, a] + np.interp(np.arange(len(P)), good, [st[i].F[a] - P[i, a] for i in good]) for a in range(3)])
        most = float(np.linalg.norm(Q - P, axis=1).max())
        if least is not None and most >= least:           # it no longer comes closer: the mesh's facets
            break
        P, least = even(Q, STEPS + 1)[0], most
        if most < 1e-5 * radius:
            break
    return P


def _draw_radius(op, lay):        # (a function: the options window draws with a stand-in for the operator)
    lay.prop(op, "radius")
    lay.prop(op, "variable")
    if op.variable:
        lay.prop(op, "end_radius")
    lay.prop(op, "sampling_factor")


class _EdgeTool:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'


class SURFCORE_OT_mesh_theoretical(_EdgeTool, bpy.types.Operator):
    """Mesh Extract Theoretical Intersection: the sharp edge a rounded edge of a mesh (a scan) stands for, from points clicked
    along it or a guide curve; with points also the feature curve (on the mesh, along the rounding)"""
    bl_idname = "surfcore.mesh_theoretical"
    bl_label = "Mesh Extract Theoretical Intersection"
    DISTANCE = "Tangent line distance"
    create_theoretical: BoolProperty(name="Theoretical Intersection Curve", default=True)
    create_feature: BoolProperty(name="Feature Curve Approximation", default=True,
                                 description="With points clicked along the edge: also the line on the mesh along the rounding, as "
                                             "a curve (with a guide curve Alias makes the theoretical one only)")
    create_tangent: BoolProperty(name="Tangent Lines", default=False,
                                 description="Also the two lines where the tube meets the mesh, as curves (Alias only draws them)")
    radius: FloatProperty(name="Tangent line distance", default=0.02, min=1e-7, unit='LENGTH', precision=4,
                          description="Radius of the tube round the guide curve; it must hold the whole rounding "
                                      "(Alias: 20 mm)")
    variable: BoolProperty(name="Variable", default=False, description="Another distance at the guide curve's end")
    end_radius: FloatProperty(name="Distance at the end", default=0.02, min=1e-7, unit='LENGTH', precision=4)
    sampling_factor: FloatProperty(name="Sampling factor over tangent line", default=0.1, min=0.001, max=100.0,
                                   description="Outside the tube the mesh counts up to this x the distance (Alias: 0.1)")
    samples: IntProperty(name="Samples", default=20, min=3, max=1000, options={'HIDDEN'})
    cross_curve_distance: FloatProperty(name="Section distance", default=0.0, min=0.0, unit='LENGTH', precision=4,
                                        description="A section, and a curve point, every this far along the guide; 0: at 32 "
                                                    "equal steps of its parameter, as Alias")
    rebuild: BoolProperty(name="Rebuild", default=False, description="Smooth curves instead of degree 1 (Alias: degree 1)")
    degree: IntProperty(name="Curve Degree", default=5, min=2, max=9, description="Alias: 5")
    spans: IntProperty(name="Spans", default=2, min=0, max=64, description="0: the fewest within 0.01 mm (Alias: 2)")
    points: StringProperty(options={'HIDDEN', 'SKIP_SAVE'}, description="World points (JSON) clicked along the rounded edge")

    def draw(self, context):
        lay = self.layout
        for p in ("create_theoretical", "create_feature", "create_tangent"):
            lay.prop(self, p)
        _draw_radius(self, lay)
        lay.prop(self, "cross_curve_distance")
        lay.prop(self, "rebuild")
        if self.rebuild:
            lay.prop(self, "degree")
            lay.prop(self, "spans")

    def execute(self, context):
        from .curveedit import new_curve
        from .meshtools import _select_made
        from .curves import is_sc_curve
        from .meshtools import _meshes
        from .units import mm_per_unit
        ms = [m for m in _meshes(context) if len(m.data.polygons)]
        curves = [o for o in context.selected_objects if is_sc_curve(o)]
        if ms and not curves and not self.points:         # Alias' way: points clicked along the edge, or a curve
            from . import meshselect
            o = {n: getattr(self, n) for n in ("create_theoretical", "create_feature", "create_tangent", "radius", "variable", "end_radius",
                                               "sampling_factor", "samples", "cross_curve_distance", "rebuild", "degree", "spans")}
            if meshselect.start_in_view(bpy.ops.surfcore.mesh_feature_click, options=json.dumps(o)):
                return {'FINISHED'}
        if self.points and ms:
            curves = [ms[0]]
        else:
            got = _inputs(self, context)
            if got is None:
                return {'CANCELLED'}
            curves, ms, _s = got
        k = mm_per_unit(context.scene)
        made, notes = [], []
        for g in curves:
            try:
                if self.points:
                    P, r = np.array(json.loads(self.points), float).reshape(-1, 3), max(self.radius, self.end_radius if self.variable else 0.0)
                    if len(P) < 2:
                        raise ValueError("two points at least along the edge")
                    V, T = gather(ms, P, 1.5 * r * (1.0 + self.sampling_factor) + 0.25 * float(np.linalg.norm(np.diff(P, axis=0), axis=1).max()))
                    if not len(T):
                        raise ValueError("the points are not near the mesh")
                    st, n = _find(self, g, ms, line=feature_guide(V, T, P, self.radius, self.sampling_factor, self.samples))
                else:
                    st, n = _find(self, g, ms, by_parameter=True)
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {g.name}: {e}")
                continue
            worst = 0.0
            for on, name, P in ((self.create_theoretical, " theoretical", [x.X for x in st]),
                                (self.create_feature and self.points, " feature", [x.F for x in st]),
                                (self.create_tangent, " tangent A", [x.C[0] for x in st]),
                                (self.create_tangent, " tangent B", [x.C[1] for x in st])):
                if on:
                    c, e = curve_of(np.array(P), self.degree if self.rebuild else 1, self.spans, 0.01 / k)
                    made.append(new_curve(context, g.name + name, c))
                    worst = max(worst, e)
            notes.append(f"{g.name}: {len(st)} of {n} sections" + (f", fit {worst * k:.4f} mm" if self.rebuild else ""))
        if not made:
            return {'CANCELLED'}
        _select_made(context, made)
        self.report({'INFO'}, "Theoretical Intersection: " + "; ".join(notes))
        return {'FINISHED'}


class SURFCORE_OT_mesh_edge_reconstruct(_EdgeTool, bpy.types.Operator):
    """Mesh Edge Reconstruct: rebuild a rounded edge of a mesh (a scan) as two surfaces that meet in the curve picked along it
    (Alias) or at the theoretical intersection, in place of the mesh there (pick a curve along the edge and the mesh; two meshes,
    or a mesh and surfaces, whose borders meet there)"""
    bl_idname = "surfcore.mesh_edge_reconstruct"
    bl_label = "Mesh Edge Reconstruct"
    DISTANCE = "Surface edge distance"
    radius: FloatProperty(name="Surface edge distance", default=0.01, min=1e-7, unit='LENGTH', precision=4,
                          description="Radius of the tube round the curve: the surfaces reach from the edge to it "
                                      "(Alias: 10 mm)")
    variable: BoolProperty(name="Variable", default=False, description="Another distance at the curve's end")
    end_radius: FloatProperty(name="Distance at the end", default=0.01, min=1e-7, unit='LENGTH', precision=4)
    sampling_factor: FloatProperty(name="Sampling factor", default=0.5, min=0.001, max=100.0,
                                   description="Outside the tube the mesh counts up to this x the distance (Alias: 0.5)")
    samples: IntProperty(name="Samples", default=20, min=3, max=1000, options={'HIDDEN'})
    meet: EnumProperty(name="Edge", default="GUIDE", items=[
        ("GUIDE", "Picked curve", "The surfaces meet in the picked curve and bend to the mesh's slope at their far edges (Alias)"),
        ("SHARP", "Theoretical Intersection", "The surfaces carry the mesh's slope on to the sharp edge; ruled across")])
    cross_curve_distance: FloatProperty(name="Section distance", default=0.0, min=0.0, unit='LENGTH', precision=4,
                                        description="Sections every this far along the curve; 0: 1, 2, 4, 8 .. equal steps "
                                                    "until they follow it, as Alias")
    rebuild: BoolProperty(name="Rebuild", default=False, description="Along the edge this degree and spans; off: degree 3 through "
                                                                    "every section (Alias)")
    degree: IntProperty(name="Curve Degree", default=5, min=1, max=9, description="Along the edge")
    spans: IntProperty(name="Spans", default=2, min=0, max=64, description="0: the fewest within 0.01 mm")
    remove_mesh: BoolProperty(name="Remove the mesh below", default=True,
                              description="Cut the mesh along the surfaces and take the part under them out (Alias does)")
    create_fillet: BoolProperty(name="Create Fillet", default=False, description="Round the sharp edge (Alias: off)")
    fillet_type: EnumProperty(name="Fillet Type", default="RADIUS", items=[
        ("RADIUS", "Constant Radius", "A circular fillet of one radius"),
        ("CHORDAL", "Chordal", "One distance between the fillet's two edges")])
    fillet_radius: FloatProperty(name="Fillet Radius", default=0.005, min=1e-7, unit='LENGTH', precision=4,
                                 description="Less than the Surface edge distance (Alias: 5 mm)")
    fillet_chord: FloatProperty(name="Fillet Chordal Distance", default=0.005, min=1e-7, unit='LENGTH', precision=4,
                                description="Alias: 5 mm")

    def draw(self, context):
        lay = self.layout
        _draw_radius(self, lay)
        lay.prop(self, "create_fillet")
        if self.create_fillet:
            lay.prop(self, "fillet_type")
            lay.prop(self, "fillet_radius" if self.fillet_type == "RADIUS" else "fillet_chord")
        lay.separator()
        lay.prop(self, "meet")
        lay.prop(self, "cross_curve_distance")
        lay.prop(self, "rebuild")
        if self.rebuild:
            lay.prop(self, "degree")
            lay.prop(self, "spans")
        lay.prop(self, "remove_mesh")

    def execute(self, context):
        from . import create_cage, rebuild_display, visual
        from .diagnose import face_of
        from .meshtools import _select_made
        from .surftools import curve_world
        from .units import mm_per_unit
        got = _inputs(self, context, True)
        if got is None:
            return {'CANCELLED'}
        curves, ms, sf = got
        k = mm_per_unit(context.scene)
        faces = [face_of(o) for o in sf]
        made, notes, warn = [], [], False
        for g in curves:
            try:
                st, n = _find(self, g, ms, faces)
                whole = st if len(st) > STEPS or not self.remove_mesh else _find(self, g, ms, faces, least=STEPS)[0]  # (for the cut)
                if self.rebuild and len(st) < self.degree + 2:
                    raise ValueError(f"only {len(st)} sections for degree {self.degree}: a shorter Section distance")
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {g.name}: {e}")
                continue
            sides = len(st[0].C)
            def along(rows):
                return fit_rows(rows, self.degree, self.spans, 0.01 / k) if self.rebuild else through(rows)
            new, worst = [], 0.0
            for j in range(sides):
                if sides == 2 and self.meet == "GUIDE":
                    kn, deg, C, e = along(flank_rows(st, j))
                    back = not self._faces_out(ms, st, C[-1], C[0], j)     # (u across from the mesh, v along, as Alias)
                    S = (5, deg, [0.0] * 6 + [1.0] * 6, kn, 6, len(C[0]), [tuple(map(float, q)) for row in C for q in row],
                         [1.0] * (6 * len(C[0])))
                else:
                    back = False
                    kn, deg, (A, B), e = along([np.array([x.X for x in st]), np.array([x.C[j] for x in st])])
                    if not self._faces_out(ms, st, A, B, j):
                        A, B = A[::-1], B[::-1]
                        kn = [kn[0] + kn[-1] - x for x in reversed(kn)]
                    S = (deg, 1, kn, [0.0, 0.0, 1.0, 1.0], len(A), 2,
                         [tuple(map(float, q)) for a, b in zip(A, B) for q in (a, b)], [1.0] * (2 * len(A)))
                worst = max(worst, e)
                ob = create_cage(f"{g.name} edge {'AB'[j]}" if sides == 2 else f"{g.name} edge", S, g.users_collection)
                if back:
                    visual.set_opposite(ob, True)        # (it is shown from the mesh's outer side)
                rebuild_display(ob)
                new.append(ob)
            note = f"{g.name}: {len(st)} of {n} sections" + (f", fit {worst * k:.4f} mm" if self.rebuild else "")
            if self.remove_mesh:
                ms, why = take_out(ms, whole, polyline(curve_world(g)))
                note += f", {why}" if why else ""
                warn |= bool(why)
            made += new
            if self.create_fillet:
                note += ", " + self._fillet(new + sf if sides == 1 else new, made)
            notes.append(note)
        if not made:
            return {'CANCELLED'}
        _select_made(context, made)
        self.report({'WARNING'} if warn else {'INFO'}, "Mesh Edge Reconstruct: " + "; ".join(notes))
        return {'FINISHED'}

    def _faces_out(self, ms, st, A, B, j):
        """Whether u x v (edge first, towards the mesh) points the way the mesh faces at the tangent line."""
        x = st[len(st) // 2]
        i = len(A) // 2
        along = A[min(i + 1, len(A) - 1)] - A[max(i - 1, 0)]
        V, T = gather(ms, np.array([x.C[j]]), float(np.linalg.norm(x.C[j] - x.X)))
        if not len(T):
            return True
        f = nearest_triangles(V, T, [x.C[j]])[0]
        return float(np.cross(along, B[i] - A[i]) @ mc.normals(V, T[[f]])[0]) >= 0.0

    def _fillet(self, surfs, made):
        import json
        r = {"radius": self.fillet_radius, "section": "G1_CIRCULAR"} if self.fillet_type == "RADIUS" else \
            {"construction": "ARC_CHORD", "chordal_type": "CHORD", "chord_distance": self.fillet_chord, "section": "G1_CIRCULAR"}
        before = set(bpy.data.objects)
        try:
            bpy.ops.surfcore.surface_fillet('EXEC_DEFAULT', set_a=json.dumps([surfs[0].name]),
                                            set_b=json.dumps([o.name for o in surfs[1:]]), **r)
        except RuntimeError as e:
            return "no fillet: " + str(e).strip().split("\n")[-1]
        got = [o for o in bpy.data.objects if o not in before and "sc_surface" in o]
        made += got
        return "filleted" if got else "no fillet: it does not fit on the surfaces"


def split_at(V, T, src, value, inside):
    """Split the triangles of the mask `inside` along value(points) = 0. Returns (V, T, the old triangle each came from, mask of
    the parts with a negative value); the other triangles get False."""
    v = np.full(len(V), 1.0)
    used = np.unique(T[inside])
    v[used] = value(V[used])
    size = float(np.abs(v[used]).max()) if len(used) else 1.0
    v[np.abs(v) < 1e-5 * size] = 0.0
    lo, hi = v[T].min(axis=1), v[T].max(axis=1)
    cut = np.flatnonzero(inside & (lo < 0.0) & (hi > 0.0))
    below = inside & (hi <= 0.0) & (lo < 0.0)
    if not len(cut):
        return V, T, src, below
    E = np.concatenate([T[cut][:, [0, 1]], T[cut][:, [1, 2]], T[cut][:, [2, 0]]])
    E = np.unique(np.sort(E[v[E[:, 0]] * v[E[:, 1]] < 0.0], axis=1), axis=0)
    A, B, fa, fb = V[E[:, 0]], V[E[:, 1]], v[E[:, 0]], v[E[:, 1]]
    a, b = np.zeros(len(E)), np.ones(len(E))
    for _ in range(40):                                  # halving and false position by turns
        t = a + (b - a) * np.clip(fa / np.where(fa == fb, 1.0, fa - fb), 0.02, 0.98) if _ % 2 else 0.5 * (a + b)
        f = value(A + t[:, None] * (B - A))
        left = f * fa > 0.0
        a, fa = np.where(left, t, a), np.where(left, f, fa)
        b, fb = np.where(left, b, t), np.where(left, fb, f)
        if (b - a).max() < 1e-9:
            break
    X = A + (0.5 * (a + b))[:, None] * (B - A)
    at = {(int(p), int(q)): len(V) + i for i, (p, q) in enumerate(E)}
    new, frm, neg = [], [], []
    for f in cut.tolist():
        ring = []
        for k in range(3):
            p, q = int(T[f, k]), int(T[f, (k + 1) % 3])
            ring.append((p, v[p]))
            c = at.get((min(p, q), max(p, q)))
            if c is not None:
                ring.append((c, 0.0))
        n = len(ring)
        z = [k for k in range(n) if ring[k][1] == 0.0]
        for a0, b0 in ((z[0], z[1]), (z[1], z[0] + n)):
            part = [ring[k % n] for k in range(a0, b0 + 1)]
            for k in range(1, len(part) - 1):
                new.append((part[0][0], part[k][0], part[k + 1][0]))
                frm.append(src[f])
                neg.append(any(x < 0.0 for _i, x in part))
    keep = np.ones(len(T), bool)
    keep[cut] = False
    return (np.concatenate([V, X]), np.concatenate([T[keep], np.array(new, np.int64)]), np.concatenate([src[keep], np.array(frm)]),
            np.concatenate([below[keep], np.array(neg, bool)]))


def take_out(ms, st, line):
    """Cut the mesh where the tube round the guide polyline leaves it, between the first and the last station, and delete the part
    inside; several meshes become one first (Alias). Returns (the meshes left, why nothing was removed or '')."""
    one = ms[0]
    VV, TT, FF, n = [], [], [], 0
    for m in ms:
        V, T, F = mc.arrays(m)
        VV.append(V)
        TT.append(T + n)
        FF.append(F if m is one else np.zeros(len(T), np.int64))
        n += len(V)
    V, T, F = np.concatenate(VV), np.concatenate(TT), np.concatenate(FF)
    a, b = copy.copy(st[0]), copy.copy(st[-1])
    if a.rim:                                             # the guide was run on to the border: cut to it, and a hair past it
        line, a.P = np.vstack([a.P, line]), a.P - 0.01 * a.r * a.T
    if b.rim:
        line, b.P = np.vstack([line, b.P]), b.P + 0.01 * b.r * b.T
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    inner = line[(s > a.s + 1e-9 * s[-1]) & (s < b.s - 1e-9 * s[-1])]
    G = np.vstack([a.P, inner, b.P])
    sg = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(G, axis=0), axis=1))])
    most = max(a.r, b.r)
    ring = np.linalg.norm(a.P - b.P) < 1e-6 * sg[-1]

    def foot(X):
        out, where = np.empty(len(X)), np.empty(len(X))
        D = np.diff(G, axis=0)
        L2 = np.maximum((D * D).sum(axis=1), 1e-300)
        for c in np.array_split(np.arange(len(X)), len(X) * len(D) // 4_000_000 + 1):
            w = np.clip(((X[c][:, None] - G[None, :-1]) * D[None]).sum(axis=2) / L2, 0.0, 1.0)
            d = np.linalg.norm(X[c][:, None] - G[None, :-1] - w[:, :, None] * D[None], axis=2)
            k = d.argmin(axis=1)
            r = np.arange(len(c))
            out[c], where[c] = d[r, k], sg[k] + w[r, k] * np.sqrt(L2[k])
        return out, where

    def tube(X):
        d, w = foot(X)
        return d - (a.r + (b.r - a.r) * w / max(sg[-1], 1e-300))

    def ends(X):
        _d, w = foot(X)
        return np.maximum(np.where(w < min(most, 0.5 * sg[-1]), (a.P - X) @ a.T, -most),
                          np.where(w > sg[-1] - min(most, 0.5 * sg[-1]), (X - b.P) @ b.T, -most))
    q = V[T]
    near = (q.max(axis=1) >= G.min(axis=0) - 1.01 * most).all(axis=1) & (q.min(axis=1) <= G.max(axis=0) + 1.01 * most).all(axis=1)
    if not near.any():
        return ms, "the mesh below stays (nothing of it in the tube)"
    V, T, F, inside = split_at(V, T, F, tube, near)
    if not ring:
        V, T, F, inside = split_at(V, T, F, ends, inside)
    if not inside.any():
        return ms, "the mesh below stays (nothing of it in the tube)"
    # only the parts the sections ran over: another wall may pass through the tube
    k = np.flatnonzero(inside)
    part = mc.components(T[k])
    hit = np.unique(part[nearest_triangles(V, T[k], [0.5 * (p[0] + p[1]) for x in st for p in x.path if len(p) > 1])])
    gone = np.zeros(len(T), bool)
    gone[k[np.isin(part, hit)]] = True
    if gone.all():
        return ms, "the mesh below stays (it lies in the tube as a whole)"
    used, t = np.unique(T[~gone], return_inverse=True)
    t = t.reshape(-1, 3)
    mc.replace_mesh(one, mc.to_local(one, V[used]), t[:, [0, 2, 1]] if mc.mirrored(one) else t, F[~gone])
    for m in ms[1:]:
        bpy.data.objects.remove(m)
    return [one], ""


# ---------------------------------------------------------------------------------------- Mesh Collar

def collar(crv, meshes, width, segments=0, per_segment=1, periodic=False, reverse=False, degree=(5, 3), tol=0.0):
    """Alias' Mesh Collar: a surface on the mesh along a border or a curve on it, `width` wide: degree 5 along, 3 across with
    one span. From a border it runs into the mesh, along another curve to the side on the curve's left (seen against the
    mesh's normals), with `reverse` to the other. segments 0: as few as keep the edge within tol of the curve, or as near as
    more of them would (a degree 1 curve over the mesh's edges has corners no surface follows). Returns
    (surface, (least, greatest distance from the mesh), 'border' or 'curve', segments)."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from . import sc
    from .curveedit import basis_matrix
    line = polyline(crv)
    V, T = gather(meshes, line, 3.0 * width)
    if not len(T):
        raise ValueError("the curve is not on the mesh" if any(len(m.data.polygons) for m in meshes) else
                         "the mesh has no faces")
    tree = BVHTree.FromPolygons(V.tolist(), T.tolist())
    n = 129
    P, length = even(line, n)
    if length <= 0.0:
        raise ValueError("the curve has no length")
    closed = np.linalg.norm(P[0] - P[-1]) < 1e-6 * length
    if closed and segments == 1:
        segments = 0                                      # (one span cannot go round)
    Tn = tangents(P, closed)
    X0, N0 = [], []
    for p in P:
        loc, nrm, _i, _d = tree.find_nearest(Vector(p))
        X0.append(loc)
        N0.append(nrm)
    X0, N0 = np.array(X0, float), np.array(N0, float)
    far = float(np.linalg.norm(X0 - P, axis=1).max())
    if far > 0.25 * width:
        raise ValueError(f"the curve is {far / width:.2g} x the Width off the mesh: project it onto the mesh first")
    # on a border?
    e, _i, count, u = mc.half_edges(T)
    rim = u[count == 1]
    share = 0.0
    if len(rim):
        A, D = V[rim[:, 0]], V[rim[:, 1]] - V[rim[:, 0]]
        L2 = np.maximum((D * D).sum(axis=1), 1e-300)
        hit = 0
        for p in X0:
            t = np.clip(((p - A) * D).sum(axis=1) / L2, 0.0, 1.0)
            hit += np.linalg.norm(A + t[:, None] * D - p, axis=1).min() <= 1e-3 * width + 1e-6 * length
        share = hit / len(X0)
    border = share > 0.5
    B0 = np.cross(N0, Tn)
    B0 /= np.maximum(np.linalg.norm(B0, axis=1), 1e-300)[:, None]
    sign = -1.0 if reverse else 1.0
    if border:                                            # into the mesh: where a step stays a step
        votes = sum(1 if np.linalg.norm(np.array(tree.find_nearest(Vector(x + 0.3 * width * b))[0]) - x) > 0.15 * width else -1
                    for x, b in zip(X0, B0))
        sign = 1.0 if votes >= 0 else -1.0
    m = 17                                                # points across
    G = np.zeros((n, m, 3))
    for i, (x, b, t) in enumerate(zip(X0, B0 * sign, Tn)):
        G[i, 0] = x
        for j in range(1, m):
            q, nr, _f, _d = tree.find_nearest(Vector(G[i, j - 1] + width / (m - 1) * b))
            G[i, j] = q
            c = np.cross(np.array(nr), t)
            c /= max(np.linalg.norm(c), 1e-300)
            b = c if c @ b >= 0 else -c
    if closed:
        G[-1] = G[0]
    # the surface's normal (u x v) along the mesh's: else run u the other way
    i, j = n // 2, m // 2
    if np.cross(G[i + 1, j] - G[i - 1, j], G[i, j + 1] - G[i, j - 1]) @ N0[i] < 0:
        G = G[::-1]
    pu, pv = degree
    vs = np.linspace(0.0, 1.0, m)
    kv = [0.0] * (pv + 1) + [1.0] * (pv + 1)
    Bv = np.asarray(basis_matrix(kv, pv, vs))
    us = np.linspace(0.0, 1.0, n)
    tried = []                                            # (error, result) for 1, 2, 3 .. segments
    for seg in [segments] if segments > 0 else range(1, 33):
        su = seg * per_segment
        if periodic and closed:
            su = max(su, pu + 1)
            ku = [float(x) for x in range(-pu, su + pu + 1)]
            N = np.asarray(basis_matrix(ku, pu, us[:-1] * su))
            F = N[:, :su].copy()
            F[:, :pu] += N[:, su:su + pu]                  # the wrapped CVs are the first ones again
            C = np.linalg.lstsq(F, G[:-1].reshape(n - 1, -1), rcond=None)[0]
            C = np.concatenate([C, C[:pu]])
        else:
            ku = [0.0] * (pu + 1) + [x / su for x in range(1, su)] + [1.0] * (pu + 1)
            N = np.asarray(basis_matrix(ku, pu, us))
            R = G.reshape(n, -1)
            C = np.zeros((N.shape[1], R.shape[1]))
            C[0], C[-1] = R[0], R[-1]
            C[1:-1] = np.linalg.lstsq(N[:, 1:-1], R - N[:, [0]] * R[0] - N[:, [-1]] * R[-1], rcond=None)[0]
        C = C.reshape(len(C), m, 3)
        # across: both edges kept, two inner rows fitted
        inner = np.linalg.lstsq(Bv[:, 1:-1], (C - Bv[None, :, :1] * C[:, :1] - Bv[None, :, -1:] * C[:, -1:]).transpose(1, 0, 2)
                                .reshape(m, -1), rcond=None)[0].reshape(pv - 1, len(C), 3).transpose(1, 0, 2)
        Q = np.concatenate([C[:, :1], inner, C[:, -1:]], axis=1)
        S = (pu, pv, ku, kv, len(Q), pv + 1, [tuple(map(float, q)) for row in Q for q in row], [1.0] * (len(Q) * (pv + 1)))
        lo, hi = ku[pu], ku[-pu - 1]
        uv = [(lo + (hi - lo) * a, b) for a in np.linspace(0, 1, 2 * n - 1) for b in np.linspace(0, 1, 5)]
        E = np.array(sc.surface_eval(S, uv)[0])
        d = np.array([tree.find_nearest(Vector(q))[3] for q in E])
        edge = float(max(_nearest_on(line, q)[0] for q in E[::5]))
        tried.append((max(edge, float(d.max())), (S, (float(d.min()), float(d.max())), "border" if border else "curve", seg)))
        if tried[-1][0] <= tol or su + pu + 1 >= n // 2 or len(tried) > 4 and tried[-1][0] > 0.8 * tried[-5][0]:
            break
    least = min(e for e, _r in tried)
    return next(r for e, r in tried if e <= max(tol, 1.25 * least))


def collar_spec_build(spec, curves, meshes):
    """The surface and note of a history spec (tool MESHCOLLAR with "rule": "ALIAS2027")."""
    from .units import mm_per_unit
    k = mm_per_unit(bpy.context.scene)
    if "path" in spec:                                    # between two points clicked on a border or a curve: in the mesh's own space
        crv = curve_of(mc.world(meshes[0], np.array(spec["path"], float)))[0]
    else:
        crv = curves[0]
    S, (lo, hi), kind, seg = collar(crv, meshes, spec["width"], spec.get("segments", 0), spec.get("spans", 1),
                                    spec.get("periodic", False), spec.get("reverse", False), tol=0.01 / k)
    return S, f"Mesh Collar ({kind}, {seg} segment(s)): {lo * k:.4f} to {hi * k:.4f} mm from the mesh"


class SURFCORE_OT_mesh_collar(bpy.types.Operator):
    """Mesh Collar: a NURBS collar fitted to the mesh along a border or a curve on the mesh (pick the mesh, then click two
    points on one of them; or pick whole curves and the mesh); it carries the mesh's tangent along the curve, to build further
    surfaces from"""
    bl_idname = "surfcore.mesh_collar"
    bl_label = "Mesh Collar"
    bl_options = {'REGISTER', 'UNDO'}
    META_KEEP = ("reverse",)
    width: FloatProperty(name="Width", default=0.025, min=1e-7, unit='LENGTH', precision=4,
                         description="The collar's width across the curve (Alias: 25 mm)")
    spans: IntProperty(name="Spans Per Segment", default=1, min=1, max=50, description="Spans along each segment (Alias: 1)")
    segments: IntProperty(name="Segments", default=1, min=0, max=100,
                          description="Parts of equal length along the curve (Alias: one between every two points clicked on "
                                      "it); 0, and 1 on a closed curve: as few as keep the collar within 0.01 mm of the mesh "
                                      "and the curve")
    periodic: BoolProperty(name="Periodic", default=False,
                           description="Alias' Periodic (off): a closed curve gives a periodic collar, smooth across "
                                       "its seam (off: open with the seam's edges meeting)")
    reverse: BoolProperty(name="Reverse", default=False, options={'SKIP_SAVE'},
                          description="Along a curve inside the mesh: the collar on its other side (along a border it can only "
                                      "go into the mesh)")
    create_history: BoolProperty(name="Create History", default=True)
    auto_update: BoolProperty(name="Auto Update", default=True,
                              description="Alias' Auto Update (on): with history the collar is fitted again when its "
                                          "mesh changes (moved, or edited: on leaving Edit Mode)")

    show_deviation: BoolProperty(name="Show Surface Deviation", default=False,
                                 description="Locators where the collar is nearest to and farthest from the mesh")
    show_map: BoolProperty(name="Show Deviation Map", default=False,
                           description="Colours: the collar's distance from the mesh (Deviation Map with "
                                       "Auto Ramp; its settings are at the top of the sidebar)")
    points: StringProperty(options={'HIDDEN', 'SKIP_SAVE'},
                           description="World points (JSON) along a border or a curve on the mesh: the collar runs along them")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .curves import is_sc_curve
        from .meshtools import _meshes, _select_made
        from .surftools import BUILD_KEY, make_or_update
        from . import REPORT_KEY
        curves = [o for o in context.selected_objects if is_sc_curve(o)]
        meshes = _meshes(context)
        if meshes and not curves and not self.points:     # Alias' way: two clicks on a border or a curve
            from . import meshselect
            o = {n: getattr(self, n) for n in ("width", "spans", "segments", "periodic", "reverse", "create_history", "auto_update",
                                               "show_deviation", "show_map")}
            if meshselect.start_in_view(bpy.ops.surfcore.mesh_collar_click, options=json.dumps(o)):
                return {'FINISHED'}
        if not meshes or not curves and not self.points:
            self.report({'INFO'}, "Mesh Collar: pick the mesh and click two points on its border or on a curve on it, or pick the "
                                  "curves on the mesh and the mesh")
            return {'CANCELLED'}
        made = []
        for c in [None] if self.points else curves:
            spec = {"tool": "MESHCOLLAR", "rule": "ALIAS2027", "curves": [c.name] if c else [], "surfaces": [],
                    **({} if c else {"path": mc.to_local(meshes[0], np.array(json.loads(self.points), float)).tolist()}),
                    "meshes": [m.name for m in meshes], "width": self.width, "spans": self.spans, "segments": self.segments,
                    **({"periodic": True} if self.periodic else {}), **({"reverse": True} if self.reverse else {}),
                    **({} if self.auto_update else {"auto_update": False})}
            try:
                at = c or meshes[0]
                ob = make_or_update(None, spec, at.name + " collar", at.users_collection)
            except ValueError as e:
                self.report({'WARNING'}, f"Mesh Collar: {at.name}: {e}")
                continue
            if not self.create_history:
                del ob[BUILD_KEY]
            made.append(ob)
        if not made:
            return {'CANCELLED'}
        if self.show_deviation:
            from .diagnose import make_deviation
            for o in made:
                make_deviation(context, f"{o.name}_deviation", {
                    "tool": "SM", "inputs": [o.name, *(m.name for m in meshes)],
                    "opts": {"min": True, "max": True, "mean": False, "comb": False}})
        if self.show_map:
            from . import devmap
            devmap.show(context.scene, [o.name for o in made], [m.name for m in meshes])
        _select_made(context, made)
        self.report({'INFO'}, "; ".join(str(o.get(REPORT_KEY, o.name)) for o in made))
        return {'FINISHED'}
