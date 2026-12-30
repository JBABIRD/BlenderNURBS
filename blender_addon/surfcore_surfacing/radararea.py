# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper's Radar Area, the maths (numpy only, no Blender): where the skin at a car's corner is good for a radar behind it, and whether a sensor's cone
fits there. An engineering requirement, no law.

Millimetres in the car's frame as in carlines.py. The skin itself counts, not how it is turned in plan view:
- lean: how far the skin leans from the vertical, in the vertical plane that holds its own normal: asin(n . up) with the normal outwards; + = it faces up,
  - = down. This is the usual draft angle to the vertical. At least `lean` degrees, one way all over an area.
- radius: the smaller of the two principal radii of curvature, at least `radius`.
- no shut line, edge or border of a part inside. Surfaces that meet without a gap and tangent are one skin.

The sensor's face is turned 45 to 55 degrees outwards from the direction of travel (rear: from the car's rear); its beam goes the same way. This only says
where the cone goes through the skin, and as seen from where an area's size is measured.

`look` sees the skin from outside against the beam, on a raster: for every place (w sideways, + = outwards, h up) the outermost skin, its normal and curvature
from the surface itself."""
import math

import numpy as np

from .carlines import pausing

UP, DOWN, UPRIGHT, TIGHT, EDGE, NONE = range(6)     # what a place of the raster is: good (leaning up / down), too upright, radius too small, edge, no skin
JOINED, TANGENT = 0.3, 3.0                          # borders of two surfaces: closer than this (mm) and by less than this (degrees) they are one skin
LAYER = 6.0                                         # an edge lying this much behind the outermost skin is another layer


class Beam:
    """The sensor's axes at a corner. end +1 front, -1 rear; side +1 / -1 (y); angle: degrees outwards; tilt: degrees up."""

    def __init__(self, end, side, angle=50.0, tilt=0.0):
        self.end, self.side, self.angle, self.tilt = end, side, float(angle), float(tilt)
        a, t = math.radians(angle), math.radians(tilt)
        flat = np.array([-end * math.cos(a), side * math.sin(a), 0.0])
        self.w = np.array([end * math.sin(a), side * math.cos(a), 0.0])
        self.d = math.cos(t) * flat + np.array([0.0, 0.0, math.sin(t)])
        self.h = -math.sin(t) * flat + np.array([0.0, 0.0, math.cos(t)])
        self.flat = flat


# --------------------------------------------------------------------------- the skin of one corner

def curvature(p, uv):
    """The larger principal curvature (1 / mm, not signed) at places of a Part's surface: from the core where it is given, else from its frames."""
    f = getattr(p, "curvature", None)
    if f is not None:
        return np.abs(np.asarray(f(uv), float))
    b = p.box() if p.box is not None else (uv[:, 0].min(), uv[:, 0].max(), uv[:, 1].min(), uv[:, 1].max())
    hu, hv = 1e-4 * (b[1] - b[0]), 1e-4 * (b[3] - b[2])
    u0, u1 = np.clip(uv[:, 0] - hu, b[0], b[1]), np.clip(uv[:, 0] + hu, b[0], b[1])
    v0, v1 = np.clip(uv[:, 1] - hv, b[2], b[3]), np.clip(uv[:, 1] + hv, b[2], b[3])
    _P, U, V = p.frames(uv)
    A, B = p.frames(np.stack([u0, uv[:, 1]], 1)), p.frames(np.stack([u1, uv[:, 1]], 1))
    C, D = p.frames(np.stack([uv[:, 0], v0], 1)), p.frames(np.stack([uv[:, 0], v1], 1))
    Uu, Uv = (B[1] - A[1]) / (u1 - u0)[:, None], (D[1] - C[1]) / (v1 - v0)[:, None]
    Vv = (D[2] - C[2]) / (v1 - v0)[:, None]
    n = np.cross(U, V)
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    E, F, G = (U * U).sum(1), (U * V).sum(1), (V * V).sum(1)
    L, M, N = (Uu * n).sum(1), (Uv * n).sum(1), (Vv * n).sum(1)
    g = np.maximum(E * G - F * F, 1e-30)
    H, K = 0.5 * (E * N - 2.0 * F * M + G * L) / g, (L * N - M * M) / g
    return np.abs(H) + np.sqrt(np.maximum(H * H - K, 0.0))


def normals(p, uv):
    _P, U, V = p.frames(uv)
    n = np.cross(U, V)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]


class Corner:
    """The triangles of the skin at one corner of the car, and its edges."""

    def __init__(self, parts, end, side, low=200.0, high=1200.0, depth=1000.0, allowed=None, out=0.0):
        """low, high: above the ground; depth: how far behind the car's front (ahead of its rear); out: from the centre plane outwards; allowed(part): may a radar sit behind it?"""
        self.parts, self.end, self.side = parts, end, side
        self.low, self.high, self.depth, self.out = low, high, depth, out
        self.allowed = np.array([True if allowed is None else bool(allowed(p)) for p in parts] + [False])
        used = [p for p in parts if len(p.T)]
        x = min(p.lo[0] for p in used) if end > 0 else max(p.hi[0] for p in used)
        self.far = x
        lo = np.array([x if end > 0 else x - depth, out if side > 0 else -np.inf, low])
        hi = np.array([x + depth if end > 0 else x, np.inf if side > 0 else -out, high])
        X, T, of = [], [], []
        for i, p in enumerate(parts):
            if not len(p.T) or (p.hi < lo).any() or (p.lo > hi).any():
                continue
            a, b = p.boxes()
            k = np.flatnonzero((b >= lo).all(1) & (a <= hi).all(1))
            X.append(p.P[p.T[k]])
            T.append(p.T[k])
            of.append(np.full(len(k), i))
        self.X = np.concatenate(X) if X else np.zeros((0, 3, 3))
        self.T = np.concatenate(T) if X else np.zeros((0, 3), int)
        self.of = np.concatenate(of) if X else np.zeros(0, int)
        self.lo, self.hi = lo, hi
        self.edges = np.zeros((0, 3))

    @pausing
    def find_edges(self, step=2.0):
        """The borders that are no smooth joint with a neighbour, as points at most `step` apart."""
        P, Q, N, of = [], [], [], []
        for i in np.unique(self.of):
            p, T = self.parts[i], self.parts[i].T
            yield
            e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
            u, n = np.unique(e, axis=0, return_counts=True)
            u = u[n == 1]
            A, B = p.P[u[:, 0]], p.P[u[:, 1]]
            m = ((np.maximum(A, B) >= self.lo - 5.0) & (np.minimum(A, B) <= self.hi + 5.0)).all(1) & (np.linalg.norm(B - A, axis=1) > 1e-6)
            u, A, B = u[m], A[m], B[m]
            if not len(u):
                continue
            c = np.maximum(1, np.ceil(np.linalg.norm(B - A, axis=1) / step).astype(int))
            r = np.repeat(np.arange(len(u)), c)
            t = ((np.arange(len(r)) - np.repeat(np.cumsum(c) - c, c)) + 0.5) / c[r]
            P.append(A[r] + t[:, None] * (B - A)[r])
            Q.append(((B - A) / np.linalg.norm(B - A, axis=1)[:, None])[r])
            if p.frames is not None and p.uv is not None:
                N.append(normals(p, p.uv[u[r, 0]] + t[:, None] * (p.uv[u[r, 1]] - p.uv[u[r, 0]])))
            else:
                N.append(np.full((len(r), 3), np.nan))
            of.append(np.full(len(r), i))
        if not P:
            return self.edges
        P, Q, N, of = (np.concatenate(q) for q in (P, Q, N, of))
        joined = np.zeros(len(P), bool)
        cell = max(2.0 * step, 1.0)
        K = np.floor(P / cell).astype(np.int64)
        K -= K.min(0) - 1
        size = K.max(0) + 2
        code = lambda k: (k[:, 0] * size[1] + k[:, 1]) * size[2] + k[:, 2]
        c = code(K)
        o = np.argsort(c, kind='stable')
        s = c[o]
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                yield
                for d in (-1, 0, 1):
                    q = code(K + [a, b, d])
                    i0, i1 = np.searchsorted(s, q, 'left'), np.searchsorted(s, q, 'right')
                    n = i1 - i0
                    r = np.repeat(np.arange(len(P)), n)
                    j = o[np.arange(len(r)) - np.repeat(np.cumsum(n) - n, n) + i0[r]]
                    m = (of[r] != of[j]) & ~joined[r]
                    r, j = r[m], j[m]
                    D = P[j] - P[r]
                    along = (D * Q[r]).sum(1)
                    off = np.linalg.norm(D - along[:, None] * Q[r], axis=1)
                    with np.errstate(invalid='ignore'):
                        flat = np.abs((N[r] * N[j]).sum(1)) > math.cos(math.radians(TANGENT))
                    joined[r[(off < JOINED) & (np.abs(along) < 1.5 * step) & flat & self._same(of[r], of[j])]] = True
        self.edges = P[~joined]
        return self.edges

    def _same(self, i, j):
        """May two parts be one skin? Both allowed for a radar, and not named differently."""
        roles = np.array([p.role for p in self.parts], object)
        return self.allowed[i] & self.allowed[j] & (roles[i] == roles[j])


class Map:
    """The skin of a corner seen against a beam, on a raster of `pitch` mm: w, h (its lines), hit, P, N (outwards), lean (degrees), k (curvature), part, and
    edge (an edge goes through this place)."""


@pausing
def look(corner, beam, pitch=4.0, window=None):
    """The Map. window: (w0, w1, h0, h1) in mm, else all of the corner."""
    X = corner.X
    m = Map()
    m.beam, m.pitch, m.corner = beam, pitch, corner
    W, H, D = X @ beam.w, X @ beam.h, X @ beam.d
    if window is None:
        window = (W.min(), W.max(), H.min(), H.max()) if len(X) else (0.0, 0.0, 0.0, 0.0)
    i0, i1, j0, j1 = math.ceil(window[0] / pitch), math.floor(window[1] / pitch), math.ceil(window[2] / pitch), math.floor(window[3] / pitch)
    m.w, m.h = pitch * np.arange(i0, max(i0, i1) + 1), pitch * np.arange(j0, max(j0, j1) + 1)
    nw, nh = len(m.w), len(m.h)
    top, tri = np.full(nw * nh, -np.inf), np.full(nw * nh, -1)
    bary = np.zeros((nw * nh, 3))
    e = 1e-7
    a0, a1 = np.ceil(W.min(1) / pitch - e).astype(int) - i0, np.floor(W.max(1) / pitch + e).astype(int) - i0
    b0, b1 = np.ceil(H.min(1) / pitch - e).astype(int) - j0, np.floor(H.max(1) / pitch + e).astype(int) - j0
    a0, a1, b0, b1 = np.maximum(a0, 0), np.minimum(a1, nw - 1), np.maximum(b0, 0), np.minimum(b1, nh - 1)
    na, nb = np.maximum(a1 - a0 + 1, 0), np.maximum(b1 - b0 + 1, 0)
    n = na * nb
    rows = np.flatnonzero(n)
    ends = np.cumsum(n[rows])
    at = 0
    while at < len(rows):
        yield
        stop = max(at + 1, int(np.searchsorted(ends, (ends[at - 1] if at else 0) + 1000000, 'right')))
        r = rows[at:stop]
        at = stop
        c = n[r]
        q = np.repeat(np.arange(len(r)), c)
        s = np.arange(len(q)) - np.repeat(np.cumsum(c) - c, c)
        q = r[q]
        i, j = a0[q] + s // nb[q], b0[q] + s % nb[q]
        x, y = m.w[i], m.h[j]
        w, h = W[q], H[q]
        full = (w[:, 1] - w[:, 0]) * (h[:, 2] - h[:, 0]) - (h[:, 1] - h[:, 0]) * (w[:, 2] - w[:, 0])
        ok = np.abs(full) > 1e-9
        f = np.where(ok, full, 1.0)
        u = ((w[:, 1] - x) * (h[:, 2] - y) - (h[:, 1] - y) * (w[:, 2] - x)) / f
        v = ((w[:, 2] - x) * (h[:, 0] - y) - (h[:, 2] - y) * (w[:, 0] - x)) / f
        t = 1.0 - u - v
        ok &= (u >= -1e-6) & (v >= -1e-6) & (t >= -1e-6)
        q, i, j, u, v, t = q[ok], i[ok], j[ok], u[ok], v[ok], t[ok]
        d = u * D[q, 0] + v * D[q, 1] + t * D[q, 2]
        cell = i * nh + j
        o = np.lexsort((d, cell))
        last = o[np.append(cell[o][1:] != cell[o][:-1], True)] if len(o) else o
        last = last[d[last] > top[cell[last]]]
        top[cell[last]], tri[cell[last]] = d[last], q[last]
        bary[cell[last]] = np.stack([u[last], v[last], t[last]], 1)
    hit = tri >= 0
    P, N, k = np.full((nw * nh, 3), np.nan), np.full((nw * nh, 3), np.nan), np.full(nw * nh, np.nan)
    part = np.where(hit, corner.of[tri] if len(corner.of) else -1, -1)
    for n_ in np.unique(part[hit]):
        yield
        c = np.flatnonzero(part == n_)
        p, T = corner.parts[n_], corner.T[tri[c]]
        if p.frames is not None and p.uv is not None:
            for a in range(0, len(c), 40000):
                g = c[a:a + 40000]
                uv = (bary[g][:, :, None] * p.uv[T[a:a + 40000]]).sum(1)
                S, U, V = p.frames(uv)
                nn = np.cross(U, V)
                P[g], N[g], k[g] = S, nn / np.maximum(np.linalg.norm(nn, axis=1), 1e-30)[:, None], curvature(p, uv)
                yield
        else:
            Y = corner.X[tri[c]]
            nn = np.cross(Y[:, 1] - Y[:, 0], Y[:, 2] - Y[:, 0])
            P[c], N[c] = (bary[c][:, :, None] * Y).sum(1), nn / np.maximum(np.linalg.norm(nn, axis=1), 1e-30)[:, None]
    with np.errstate(invalid='ignore'):
        N = np.where((N @ beam.d < 0.0)[:, None], -N, N)
        m.lean = np.degrees(np.arcsin(np.clip(N[:, 2], -1.0, 1.0))).reshape(nw, nh)
    m.hit, m.P, m.N, m.k, m.part = hit.reshape(nw, nh), P.reshape(nw, nh, 3), N.reshape(nw, nh, 3), k.reshape(nw, nh), part.reshape(nw, nh)
    m.edge = np.zeros((nw, nh), bool)
    E = corner.edges
    if len(E):
        i, j = np.rint(E @ beam.w / pitch).astype(int) - i0, np.rint(E @ beam.h / pitch).astype(int) - j0
        ok = (i >= 0) & (i < nw) & (j >= 0) & (j < nh)
        i, j, d = i[ok], j[ok], (E @ beam.d)[ok]
        # (the outermost skin near it: an edge further behind it is another layer; on a steep skin more room)
        t = np.pad(top.reshape(nw, nh), 1, constant_values=-np.inf)
        near = np.min([np.where(np.isfinite(t[i + 1 + a, j + 1 + b]), t[i + 1 + a, j + 1 + b], np.inf) for a in (-1, 0, 1) for b in (-1, 0, 1)], axis=0)
        front = d > np.where(np.isfinite(near), near, -np.inf) - LAYER
        m.edge[i[front], j[front]] = True
    return m


def grade(m, lean=5.0, radius=250.0):
    """What every place is (nw, nh): UP, DOWN, UPRIGHT, TIGHT, EDGE, NONE."""
    ok = m.hit & m.corner.allowed[m.part]
    inside = np.zeros(m.hit.shape, bool)
    z = m.P[..., 2]
    with np.errstate(invalid='ignore'):
        depth = np.abs(m.P[..., 0] - m.corner.far)
        inside = (z >= m.corner.low) & (z <= m.corner.high) & (depth <= m.corner.depth) & (m.P[..., 1] * m.corner.side >= m.corner.out)
        out = np.where(m.lean >= lean - 1e-6, UP, np.where(m.lean <= -lean + 1e-6, DOWN, UPRIGHT))
        out = np.where(m.k * radius > 1.0 + 1e-6, TIGHT, out)
    out = np.where(m.edge, EDGE, out)
    return np.where(ok & inside, out, NONE)


# --------------------------------------------------------------------------- areas

def pieces(mask):
    """The connected pieces (side by side) of a raster: numbers from 1 on, 0 outside."""
    nw, nh = mask.shape
    out, up, before = np.zeros((nw, nh), int), [0], []

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for i in range(nw):
        c = np.flatnonzero(np.diff(np.concatenate([[False], mask[i], [False]]).astype(np.int8)))
        now = []
        for a, b in c.reshape(-1, 2).tolist():
            n = 0
            for x, y, k in before:
                if x < b and a < y:
                    k = root(k)
                    if not n:
                        n = k
                    elif n != k:
                        up[max(n, k)] = min(n, k)
                        n = min(n, k)
            if not n:
                n = len(up)
                up.append(n)
            now.append((a, b, n))
            out[i, a:b] = n
        before = now
    names = np.array([root(i) for i in range(len(up))])
    _u, number = np.unique(names[out], return_inverse=True)
    number = number.reshape(nw, nh)
    return number if (names[out] == 0).any() else number + 1


def largest(mask):
    """The largest rectangle of the raster inside: (i0, i1, j0, j1) with both ends in it, or None."""
    nw, nh = mask.shape
    run, best, at = np.zeros(nh + 1, int), 0, None
    for i in range(nw):
        run[:nh] = np.where(mask[i], run[:nh] + 1, 0)
        stack = []
        for j, h in enumerate(run.tolist()):
            start = j
            while stack and stack[-1][1] >= h:
                start, g = stack.pop()
                if g * (j - start) > best:
                    best, at = g * (j - start), (i - g + 1, i, start, j - 1)
            stack.append((start, h))
    return at


def square(mask):
    """How many places the largest square inside has along its side."""
    nw, nh = mask.shape
    s = np.zeros(nh + 1, int)
    best = 0
    for i in range(nw):
        new = np.zeros(nh + 1, int)
        for j in np.flatnonzero(mask[i]).tolist():
            new[j + 1] = 1 + min(s[j], s[j + 1], new[j])
        s = new
        best = max(best, int(s.max()))
    return best


@pausing
def areas(corner, angles, tilt=0.0, pitch=4.0, lean=5.0, radius=250.0, least=20.0):
    """All good areas of a corner, the largest first: [dict(map, mask, rect, width, height, square, low, high (above the ground), lean (the least), way (+1 up,
    -1 down), radius (the smallest), angle, centre, box)], and the Map of the middle angle. Each area as seen under the angle at which its rectangle is largest."""
    found, middle = [], None
    for a in angles:
        m = yield from look.steps(corner, Beam(corner.end, corner.side, a, tilt), pitch)
        g = grade(m, lean, radius)
        m.grade = g
        if middle is None or abs(a - np.mean(angles)) < abs(middle.beam.angle - np.mean(angles)):
            middle = m
        for way, code in ((1, UP), (-1, DOWN)):
            number = pieces(g == code)
            for n in range(1, number.max() + 1):
                mask = number == n
                if mask.sum() * pitch * pitch < least * least:
                    continue
                yield
                r = largest(mask)
                w, h = (r[1] - r[0]) * pitch, (r[3] - r[2]) * pitch
                if min(w, h) < least:
                    continue
                P = m.P[mask]
                found.append({"map": m, "mask": mask, "rect": r, "width": w, "height": h, "low": float(P[:, 2].min()), "high": float(P[:, 2].max()), "angle": a,
                              "lean": float(np.abs(m.lean[mask]).min()), "way": way, "radius": float(1.0 / max(np.nanmax(m.k[mask]), 1e-9)) if np.isfinite(m.k[mask]).any() else math.nan,
                              "centre": m.P[(r[0] + r[1]) // 2, (r[2] + r[3]) // 2], "cells": set(map(tuple, np.unique(np.floor(P / (6.0 * pitch)).astype(int), axis=0).tolist()))})
    # the same area under several angles: the one with the largest rectangle
    found.sort(key=lambda q: -q["width"] * q["height"])
    out = []
    for q in found:
        if any(p["way"] == q["way"] and p["angle"] != q["angle"] and len(p["cells"] & q["cells"]) > 0.3 * min(len(p["cells"]), len(q["cells"])) for p in out):
            continue
        q["square"] = max(0, square(q["mask"]) - 1) * pitch
        out.append(q)
    return out, middle


# --------------------------------------------------------------------------- a sensor's cone

class Cone:
    """The opening of a sensor: degrees outwards, inwards, up and down from its axis; the size of its face; gap: from the face's middle to the skin along the
    axis. It is a pyramid cut off at the face."""

    def __init__(self, out, into, up, down, width=0.0, height=0.0, gap=0.0):
        self.out, self.into, self.up, self.down, self.width, self.height, self.gap = (float(v) for v in (out, into, up, down, width, height, gap))

    def with_gap(self, gap):
        return Cone(self.out, self.into, self.up, self.down, self.width, self.height, gap)

    def limits(self, t):
        """(outwards, inwards, up, down) from the axis at the distance t ahead of the face."""
        f = lambda a: np.maximum(t, 0.0) * math.tan(math.radians(a))
        return 0.5 * self.width + f(self.out), 0.5 * self.width + f(self.into), 0.5 * self.height + f(self.up), 0.5 * self.height + f(self.down)


def footprint(m, cone, i, j):
    """The places of the Map the cone goes through when its axis goes through place (i, j): mask (nw, nh); is the whole opening over skin that is there?"""
    P = m.P[i, j]
    t = m.P @ m.beam.d - (P @ m.beam.d - cone.gap)
    o, n, u, d = cone.limits(np.where(np.isfinite(t), t, cone.gap))
    w, h = m.w[:, None] - m.w[i], m.h[None] - m.h[j]
    return (w <= o + 1e-6) & (w >= -n - 1e-6) & (h <= u + 1e-6) & (h >= -d - 1e-6)


def distances(bad, pitch):
    """How far every place is from the nearest bad one (mm); the raster's outside is bad."""
    B = np.pad(bad, 1, constant_values=True)
    f = np.where(B, 0.0, 1e12)
    for axis in (0, 1):
        f = np.moveaxis(f, axis, 0)
        n = len(f)
        k = np.arange(n)
        D = ((k[:, None] - k[None]) * pitch) ** 2
        f = np.stack([(D[i][:, None] + f).min(0) for i in range(n)])
        f = np.moveaxis(f, 0, axis)
    return np.sqrt(f)[1:-1, 1:-1]


def spares(m, foot, good):
    """The room on each side: (outwards, inwards, up, down) in mm: positive: this much more would be good on that side, negative: this much is missing there."""
    I, J = np.nonzero(foot)
    if not len(I):
        return 0.0, 0.0, 0.0, 0.0
    i0, i1, j0, j1 = I.min(), I.max(), J.min(), J.max()
    p, out = m.pitch, []
    bad = foot & ~good
    lack = np.zeros(4)
    if bad.any():
        a, b = np.nonzero(bad)
        D = np.stack([i1 - a, a - i0, j1 - b, b - j0])               # to the four sides
        side = np.argmin(D, axis=0)
        for s in range(4):
            k = side == s
            if k.any():
                lack[s] = (D[s][k].max() + 1) * p
    nw, nh = good.shape
    rows, cols = np.unique(I), np.unique(J)
    for s, (line, start, step, n) in enumerate(((cols, i1, 1, nw), (cols, i0, -1, nw), (rows, j1, 1, nh), (rows, j0, -1, nh))):
        if lack[s]:
            out.append(-lack[s])
            continue
        room = 0
        k = start + step
        while 0 <= k < n and (good[k, line] if s < 2 else good[line, k]).all():
            room, k = room + 1, k + step
        out.append(room * p)
    return tuple(float(v) for v in out)


@pausing
def fit(m, cone, codes=(UP, DOWN), within=None, every=2):
    """Where the cone fits on a Map: (score (nw, nh), way): score: the distance in mm of the cone's outline to the nearest bad place when all of it is good;
    negative: minus the share of bad places; nan: not looked at. within: mask of places for the axis."""
    nw, nh = m.hit.shape
    score, ways = np.full((nw, nh), np.nan), np.zeros((nw, nh), int)
    depth = np.where(m.hit, m.P @ m.beam.d, np.nan)
    for code, way in zip(codes, (1, -1)):
        good = m.grade == code
        start = good if within is None else good & within
        I, J = np.nonzero(start)
        k = (I % every == 0) & (J % every == 0)
        I, J = I[k], J[k]
        if not len(I):
            continue
        far = distances(~good, m.pitch)
        # the largest opening on this skin (the skin's depth can only differ by so much): the window looked at
        span = float(np.ptp(depth[good]))
        reach = [int(math.ceil(v / m.pitch)) + 1 for v in cone.limits(np.array(cone.gap + span))]
        reach = [min(r, n) for r, n in zip(reach, (nw, nw, nh, nh))]
        a, b = np.arange(-reach[1], reach[0] + 1), np.arange(-reach[3], reach[2] + 1)
        G = np.pad(good, ((reach[1], reach[0]), (reach[3], reach[2])), constant_values=False)
        F = np.pad(far, ((reach[1], reach[0]), (reach[3], reach[2])), constant_values=0.0)
        S = np.pad(depth, ((reach[1], reach[0]), (reach[3], reach[2])), mode='edge')
        size = max(1, 3000000 // (len(a) * len(b)))
        w, h = (a * m.pitch)[None, :, None], (b * m.pitch)[None, None]
        for c in range(0, len(I), size):
            yield
            i, j = I[c:c + size], J[c:c + size]
            x, y = (i[:, None] + a + reach[1])[:, :, None], (j[:, None] + b + reach[3])[:, None]
            t = S[x, y] - depth[i, j][:, None, None]
            t = np.where(np.isfinite(t), t, 0.0) + cone.gap         # (no skin there: as far away as in the middle)
            o, n, u, d = cone.limits(t)
            foot = (w <= o + 1e-6) & (w >= -n - 1e-6) & (h <= u + 1e-6) & (h >= -d - 1e-6)
            wrong = (foot & ~G[x, y]).sum((1, 2))
            room = np.where(foot, F[x, y], np.inf).min((1, 2))
            s = np.where(wrong > 0, -wrong / np.maximum(foot.sum((1, 2)), 1), room)
            better = ~(score[i, j] >= s)
            score[i[better], j[better]], ways[i[better], j[better]] = s[better], way
    return score, ways


@pausing
def deepest(m, cone, within=None, most=300.0, every=4):
    """The largest distance behind the skin at which the cone still fits somewhere (mm), or None: not even at 0."""
    def ok(gap):
        s, _w = yield from fit.steps(m, cone.with_gap(gap), within=within, every=every)
        return bool((s >= 0.0).any())
    if not (yield from ok(0.0)):
        return None
    lo, hi = 0.0, most
    if (yield from ok(hi)):
        return hi
    while hi - lo > 1.0:
        c = 0.5 * (lo + hi)
        lo, hi = (c, hi) if (yield from ok(c)) else (lo, c)
    return lo


def judge(m, cone, i, j, lean=5.0, radius=250.0):
    """The cone at one place: dict(foot, ok, spare, lean (least, with sign), lean_at, radius, radius_at, through (the skin turns through vertical in it), band
    (height of what is too upright), edges, angle (largest of the beam against the skin's normal, degrees), plan (skin against the sensor's face in plan view),
    beam_lean (the least lean in the vertical plane of the beam), nearest (skin to the face))."""
    foot = footprint(m, cone, i, j)
    seen = foot & m.hit & (m.grade != NONE)
    out = {"foot": foot, "at": m.P[i, j], "place": (i, j), "map": m, "cone": cone}
    L = np.where(seen, m.lean, np.nan)
    ups, downs = int((L > 0).sum()), int((L < 0).sum())
    code = UP if ups >= downs else DOWN
    good = m.grade == code
    out["ok"] = bool((good | ~foot).all())
    out["way"] = 1 if code == UP else -1
    out["middle"] = bool(good[i, j])
    out["spare"] = spares(m, foot, good)
    if not seen.any():
        out.update(lean=math.nan, radius=math.nan, through=False, band=0.0, edges=False, angle=math.nan, plan=math.nan, beam_lean=math.nan, nearest=math.nan, lean_at=None,
                   radius_at=None, holes=True)
        return out
    s = np.where(seen, np.abs(m.lean), np.inf)
    k = np.unravel_index(np.argmin(s), s.shape)
    out["lean"], out["lean_at"] = float(m.lean[k]), m.P[k]
    c = np.where(seen & np.isfinite(m.k), m.k, -1.0)
    k = np.unravel_index(np.argmax(c), c.shape)
    out["radius"], out["radius_at"] = (1.0 / max(float(c[k]), 1e-9), m.P[k]) if c[k] >= 0 else (math.nan, None)
    upright = seen & (np.abs(m.lean) < lean - 1e-6)
    out["through"] = bool(ups and downs)
    z = np.where(upright, m.P[..., 2], np.nan)
    rows = np.flatnonzero(upright.any(1))
    out["band"] = float(max((np.nanmax(z[r]) - np.nanmin(z[r]) + m.pitch for r in rows), default=0.0))
    out["edges"] = bool((foot & (m.grade == EDGE)).any())
    out["holes"] = bool((foot & (m.grade == NONE)).any())
    # the beam from the middle of the face
    S = m.P[i, j] - cone.gap * m.beam.d
    R = m.P[seen] - S
    far = np.linalg.norm(R, axis=1)
    N = m.N[seen]
    on = far > 1e-6
    ang = np.degrees(np.arccos(np.clip((R[on] * N[on]).sum(1) / far[on], -1.0, 1.0))) if on.any() else np.zeros(1)
    out["angle"] = float(ang.max())
    n = m.N[i, j]
    out["plan"] = float(math.degrees(math.acos(max(-1.0, min(1.0, n[:2] @ m.beam.flat[:2] / max(np.linalg.norm(n[:2]), 1e-9))))))
    b = np.degrees(np.arctan2(N[:, 2], N @ m.beam.flat))
    out["beam_lean"] = float(b[np.argmin(np.abs(b))])
    t = (m.P[..., :] - S) @ m.beam.d
    w, h = np.abs(m.w[:, None] - m.w[i]) <= 0.5 * cone.width + 1e-6, np.abs(m.h[None] - m.h[j]) <= 0.5 * cone.height + 1e-6
    face = w & h & m.hit
    out["nearest"] = float(t[face].min()) if face.any() else cone.gap
    return out


@pausing
def place(corner, cone, angles, tilt=0.0, pitch=2.0, lean=5.0, radius=250.0, area=None, at=None, deep=True):
    """The best place for a cone at a corner: dict(best (from `judge`), angle, deep) over the facing angles. area: one of `areas`: only there. at: (3,) a place of
    the user's own: judged there under each angle, and `free`: the nearest place where it fits, or None."""
    best, own, near = None, None, None
    for a in angles:
        beam = Beam(corner.end, corner.side, a, tilt)
        window = None
        if area is not None or at is not None:
            Q = area["map"].P[area["mask"]] if area is not None else np.asarray(at, float)[None]
            room = 60.0 if area is not None else 250.0
            r = max(cone.limits(np.array(cone.gap + 150.0)))
            w, h = Q @ beam.w, Q @ beam.h
            window = w.min() - room - r, w.max() + room + r, h.min() - room - r, h.max() + room + r
        rough = max(pitch, 4.0)
        m = yield from look.steps(corner, beam, rough, window)
        m.grade = grade(m, lean, radius)
        if not m.hit.any():
            continue
        within = None
        if area is not None:
            d = np.floor(np.nan_to_num(m.P) / (6.0 * area["map"].pitch)).astype(np.int64)
            size = 100000
            key = lambda c: (c[..., 0] * size + c[..., 1]) * size + c[..., 2]
            within = np.isin(key(d), np.array([(x * size + y) * size + z for x, y, z in area["cells"]], np.int64))
        s, _ways = yield from fit.steps(m, cone, within=within)
        if np.isfinite(s).any():
            k = np.unravel_index(np.nanargmax(s), s.shape)
            if best is None or s[k] > best[0]:
                best = float(s[k]), m, k, within, a
        if at is not None:
            d = np.linalg.norm(np.where(m.hit[..., None], m.P, np.inf) - at, axis=2)
            i, j = np.unravel_index(np.argmin(d), d.shape)
            q = judge(m, cone, i, j, lean, radius)
            v = min(q["spare"])
            if own is None or (q["ok"], v) > (own[0]["ok"], own[1]):
                own = q, v, a
            f = np.where(s >= 0.0, d, np.inf)
            k = np.unravel_index(np.argmin(f), f.shape)
            if np.isfinite(f[k]) and (near is None or f[k] < near[0]):
                near = float(f[k]), m.P[k], a
    out = {"best": None, "own": own[0] if own else None, "own_angle": own[2] if own else None, "free": near, "deep": None}
    if best is None:
        return out
    score, m, k, within, a = best
    # closer: a finer raster about the best place
    if pitch < m.pitch:
        P = m.P[k]
        r = max(cone.limits(np.array(cone.gap + 100.0))) + 40.0
        w, h = P @ m.beam.w, P @ m.beam.h
        f = yield from look.steps(corner, m.beam, pitch, (w - r, w + r, h - r, h + r))
        f.grade = grade(f, lean, radius)
        mid = np.abs(f.w[:, None] - w) + np.abs(f.h[None] - h) <= 3.0 * m.pitch
        s, _w = yield from fit.steps(f, cone, within=mid, every=1)
        if np.isfinite(s).any():
            q = np.unravel_index(np.nanargmax(s), s.shape)
            out["best"], out["score"] = judge(f, cone, *q, lean, radius), float(s[q])
            # (the room can go on beyond the finer raster)
            c = judge(m, cone, *k, lean, radius)["spare"]
            out["best"]["spare"] = tuple(max(x, y) if x >= 0.0 else x for x, y in zip(out["best"]["spare"], c))
    if out["best"] is None:
        out["best"], out["score"] = judge(m, cone, *k, lean, radius), score
    out["angle"] = a
    if deep:
        out["deep"] = yield from deepest.steps(m, cone, within)
    return out


# --------------------------------------------------------------------------- for the picture

def quads(m, mask):
    """The places of a mask as triangles on the skin (n, 3, 3)."""
    i, j = np.nonzero(mask[:-1, :-1] & m.hit[:-1, :-1] & m.hit[1:, :-1] & m.hit[1:, 1:] & m.hit[:-1, 1:])
    A, B, C, D = m.P[i, j], m.P[i + 1, j], m.P[i + 1, j + 1], m.P[i, j + 1]
    flat = np.ptp(np.stack([A, B, C, D]) @ m.beam.d, axis=0) < 12.0 * m.pitch       # (not across a step)
    return np.concatenate([np.stack([A, B, C], 1)[flat], np.stack([A, C, D], 1)[flat]])


def level(m, F, value, ok=None):
    """The line F = value of a raster of numbers on the skin, as polylines [(n, 3)]. ok: only between places of this mask."""
    ok = m.hit & np.isfinite(F) if ok is None else ok & m.hit & np.isfinite(F)
    nw, nh = F.shape
    cell = ok[:-1, :-1] & ok[1:, :-1] & ok[1:, 1:] & ok[:-1, 1:]
    f = np.where(ok, F - value, 0.0)
    f = np.where(f == 0.0, 1e-12, f)
    near = {}

    def point(a, b):
        """The crossing on the raster's edge from a to b (numbers)."""
        k = (a, b) if a < b else (b, a)
        return k
    s = f > 0
    I, J = np.nonzero(cell & ((s[:-1, :-1] != s[1:, :-1]) | (s[1:, :-1] != s[1:, 1:]) | (s[1:, 1:] != s[:-1, 1:])))
    for i, j in zip(I.tolist(), J.tolist()):
        c = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
        e = [point(c[q], c[(q + 1) % 4]) for q in range(4) if s[c[q]] != s[c[(q + 1) % 4]]]
        for q in range(0, len(e) - 1, 2):
            near.setdefault(e[q], []).append(e[q + 1])
            near.setdefault(e[q + 1], []).append(e[q])

    def at(k):
        a, b = k
        t = f[a] / (f[a] - f[b])
        return m.P[a] + t * (m.P[b] - m.P[a])
    out, done = [], set()
    for start in sorted(near, key=lambda k: len(near[k])):
        if start in done:
            continue
        line, k = [start], start
        done.add(start)
        while True:
            go = [q for q in near[k] if q not in done]
            if not go:
                break
            k = go[0]
            done.add(k)
            line.append(k)
        if len(line) > 1:
            if len(line) > 2 and line[0] in near[line[-1]]:
                line.append(line[0])
            out.append(np.array([at(k) for k in line]))
    return out


def outline(m, cone, i, j):
    """The cone's outline on the skin: polylines."""
    P = m.P[i, j]
    t = m.P @ m.beam.d - (P @ m.beam.d - cone.gap)
    o, n, u, d = cone.limits(np.where(np.isfinite(t), t, cone.gap))
    w, h = m.w[:, None] - m.w[i], m.h[None] - m.h[j]
    return level(m, np.minimum(np.minimum(o - w, w + n), np.minimum(u - h, h + d)), 0.0)
