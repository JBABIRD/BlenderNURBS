# SPDX-License-Identifier: GPL-3.0-or-later
"""NURBS surfaces as one Catmull-Clark cage (plain numpy, no Blender; `dev/test_nurbssubd.py`), the way back of subdnurbs.py.

A uniform cubic B-spline surface is the limit surface of the cage of its CVs, so such surfaces (also of a lower degree, or with
knots that become even when some are inserted) are taken over exactly. The cage's rows are not the CVs of the clamped surface:
the row on the edge is the surface there less a sixth of its second derivative (`functionals`), the row outside belongs to the
cage too. A Catmull-Clark border has no curvature across it (its row outside is 2 a - b); where the surface has some, the row
outside is a ring of further faces round the cage, which the display leaves out (`ring`). Everything else is fitted: points of
the limit surface to their nearest points on the NURBS surfaces, with more and more rows until the tolerance is kept.

Surfaces that touch along (parts of) their edges share vertices there: `links` finds the shared stretches, `rows` the rows that
must run on from surface to surface, a joint with a sharp angle becomes a full crease. `convert(surfaces, ...)` does all of it.
"""
import math

import numpy as np

if __package__:
    from . import dense, subdnurbs as sn
else:                                                           # (the test without Blender)
    import dense
    import subdnurbs as sn

SAME = 1e-6                 # of the size: positions that count as the same (Blender keeps single precision)
SHARP = 1.0                 # degrees: a joint with a larger angle is a sharp edge
MOST = 1600                 # faces of a fitted cage at most
DENSE = 4000                # unknowns solved at once
EDGES = ("U0", "U1", "V0", "V1")
COUNTS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48)


class CannotConvert(ValueError):
    pass


# --------------------------------------------------------------------------- one NURBS surface
def basis(p, k, t, n, ders=2):
    """Basis functions and derivatives at the parameters t: [ders + 1, len(t), n]."""
    k, t = np.asarray(k, float), np.asarray(t, float)
    s = np.clip(np.searchsorted(k, t, side="right") - 1, p, n - 1)
    out = np.zeros((ders + 1, len(t), n))
    N, low = np.ones((len(t), 1)), []                           # (the d + 1 functions of degree d that are not 0 in the span)
    knots = []
    for d in range(1, p + 1):
        r = s[:, None] + np.arange(d)
        a, b = k[r + 1 - d], k[r + 1]
        knots.append(1.0 / (b - a))
        low.append(N)
        x = N * knots[-1]
        N = np.zeros((len(t), d + 1))
        N[:, :-1] = (b - t[:, None]) * x
        N[:, 1:] += (t[:, None] - a) * x
    row, col = np.arange(len(t))[:, None], s[:, None] + np.arange(-p, 1)
    out[0][row, col] = N
    for r in range(1, min(ders, p) + 1):
        N = low[p - r]
        for d in range(p - r + 1, p + 1):                       # up again, each time as a derivative
            x = d * N * knots[d - 1]
            N = np.zeros((len(t), d + 1))
            N[:, :-1] = -x
            N[:, 1:] += x
        out[r][row, col] = N
    return out


class Patch:
    """One NURBS surface: du, dv, ku, kv, X [nu, nv, 3], w [nu, nv] or None; `source`: its place in the list given to convert."""

    def __init__(self, du, dv, ku, kv, X, w=None, source=0):
        self.deg, self.k = (du, dv), (np.asarray(ku, float), np.asarray(kv, float))
        self.X, self.source = np.asarray(X, float), source
        self.w = None if w is None or np.ptp(w) <= 1e-12 * np.max(w) else np.asarray(w, float)
        self.n = self.X.shape[:2]
        self.lo = [self.k[d][self.deg[d]] for d in (0, 1)]
        self.hi = [self.k[d][self.n[d]] for d in (0, 1)]
        self.H = self.X if self.w is None else np.concatenate([self.X * self.w[..., None], self.w[..., None]], axis=2)

    def span(self, d, t):
        """The CVs along u (d 0) or v (1) that a point at t hangs on: [len(t), degree + 1]"""
        p, k, n = self.deg[d], self.k[d], self.n[d]
        return np.clip(np.searchsorted(k, t, side="right") - 1, p, n - 1)[:, None] + np.arange(-p, 1)

    def at(self, uv, ders=1):
        """Points and derivatives at (u, v) pairs: S, [Su, Sv], [Suu, Suv, Svv]"""
        uv = np.asarray(uv, float).reshape(-1, 2)
        out = []
        for part in range(0, len(uv), 4096):
            q = uv[part:part + 4096]
            A, B = basis(self.deg[0], self.k[0], q[:, 0], self.n[0], ders), basis(self.deg[1], self.k[1], q[:, 1], self.n[1], ders)
            row, i, j = np.arange(len(q))[:, None], self.span(0, q[:, 0]), self.span(1, q[:, 1])       # (the rest of a row of A or B is 0)
            H = self.H[i[:, :, None], j[:, None, :]]
            A, B = [a[row, i] for a in A], [b[row, j] for b in B]
            C = [sum(A[r][:, n, None, None] * H[:, n] for n in range(H.shape[1])) for r in range(ders + 1)]
            D = {(r, s): sum(C[r][:, n] * B[s][:, n, None] for n in range(H.shape[2])) for r in range(ders + 1) for s in range(ders + 1 - r)}
            if self.w is not None:
                w = {q: v[:, 3:] for q, v in D.items()}
                E = {(0, 0): D[0, 0][:, :3] / w[0, 0]}
                for a in ((1, 0), (0, 1)):
                    if ders:
                        E[a] = (D[a][:, :3] - w[a] * E[0, 0]) / w[0, 0]
                if ders > 1:
                    for a, x, y in (((2, 0), (1, 0), (1, 0)), ((1, 1), (1, 0), (0, 1)), ((0, 2), (0, 1), (0, 1))):
                        E[a] = (D[a][:, :3] - w[x] * E[y] - w[y] * E[x] - w[a] * E[0, 0]) / w[0, 0]
                D = E
            out.append([D[q] for q in ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2)) if q in D])
        return [np.concatenate(x) for x in zip(*out)]

    def edge(self, e, t):
        """(u, v) of an edge's points: t along it"""
        t = np.atleast_1d(np.asarray(t, float))
        side, d = EDGES.index(e) % 2, 0 if e[0] == "V" else 1
        out = np.empty((len(t), 2))
        out[:, d] = t
        out[:, 1 - d] = (self.lo, self.hi)[side][1 - d]
        return out


def split_sharp(P):
    """The surface cut at the knots where it may have a corner (as many equal knots as its degree)."""
    for d in (0, 1):
        k, p = P.k[d], P.deg[d]
        for x in np.unique(k[(k > P.lo[d]) & (k < P.hi[d])]):
            m = int((k == x).sum())
            if m < p:
                continue
            i = int(np.flatnonzero(k == x)[0])
            s = i + m - p - 1
            take = lambda A, a, b: None if A is None else A[a:b] if d == 0 else A[:, a:b]
            left = [np.concatenate([k[:i], [x] * (p + 1)]), np.concatenate([[x] * (p + 1), k[i + m:]])]
            out = []
            for q, (a, b) in zip(left, ((0, i), (s, P.n[d]))):
                ks = (q, P.k[1]) if d == 0 else (P.k[0], q)
                out += split_sharp(Patch(*P.deg, *ks, take(P.X, a, b), take(P.w, a, b), P.source))
            return out
    return [P]


def foot(P, uv, X, fixed=None, steps=6):
    """The nearest points of the surface to X, from (u, v) on: fixed [n, 2]: parameters that stay. Returns (u, v)."""
    uv = np.array(uv, float)
    lo, hi = np.array(P.lo), np.array(P.hi)
    free = np.ones(uv.shape, bool) if fixed is None else ~fixed
    for _ in range(steps):
        S, Su, Sv = P.at(uv)
        r = X - S
        a, b, c = (Su * Su).sum(1), (Su * Sv).sum(1), (Sv * Sv).sum(1)
        g, h = (Su * r).sum(1), (Sv * r).sum(1)
        on = free & ~((uv <= lo) & (np.stack([g, h], 1) < 0)) & ~((uv >= hi) & (np.stack([g, h], 1) > 0))     # (at a border: along it)
        a, g, c, h = np.where(on[:, 0], a, 1.0), np.where(on[:, 0], g, 0.0), np.where(on[:, 1], c, 1.0), np.where(on[:, 1], h, 0.0)
        b = np.where(on.all(axis=1), b, 0.0)
        det = a * c - b * b
        bad = det <= 1e-12 * a * c
        det = np.where(bad, 1.0, det)
        step = np.stack([(c * g - b * h) / det, (a * h - b * g) / det], axis=1)
        step[bad] = 0.0
        new = np.clip(uv + np.clip(step, -0.25 * (hi - lo), 0.25 * (hi - lo)), lo, hi)
        small = np.abs(new - uv).max() < 1e-12 * (hi - lo).max()
        uv = new
        if small:
            break
    return uv


def functionals(p, k, n, breaks):
    """Rows of the uniform cubic net over the breaks (len + 2 of them) from the surface's CVs in one direction; exact where the
    surface is such a spline: the row at a break is S - S'' / 6 there, the ones outside S -+ S' + S'' / 3 (parameter: 1 a span)."""
    h = np.diff(breaks)
    B = basis(p, k, breaks, n)
    g = np.empty(len(breaks))
    g[0], g[-1] = h[0], h[-1]
    g[1:-1] = (h[1:] + h[:-1]) / 2.0
    d1, d2 = B[1] * g[:, None], B[2] * (g ** 2)[:, None]
    mid = B[0] - d2 / 6.0
    return np.concatenate([[B[0][0] - d1[0] + d2[0] / 3.0], mid, [B[0][-1] + d1[-1] + d2[-1] / 3.0]])


def uniform_basis(n, t):
    """The n + 3 uniform cubic B-splines over n spans at t in 0 .. n."""
    s = np.clip(np.floor(t).astype(int), 0, n - 1)
    x = t - s
    N = np.zeros((len(t), n + 3))
    r = np.arange(len(t))
    for i, b in enumerate(((1 - x) ** 3, 3 * x ** 3 - 6 * x ** 2 + 4, -3 * x ** 3 + 3 * x ** 2 + 3 * x + 1, x ** 3)):
        N[r, s + i] = b / 6.0
    return N


def spans_exact(P, d, size, most=3):
    """The number of even spans that gives the surface exactly in direction d: its own where they are even, else the next that does;
    None without."""
    if P.w is not None:
        return None
    p, k, n = P.deg[d], P.k[d], P.n[d]
    X = np.moveaxis(P.X, d, 0).reshape(n, -1)
    own = len(np.unique(k[p:n + 1])) - 1
    for m in range(own, most * own + 1):
        t = np.linspace(0.0, 1.0, 8 * max(m, own) + 3)
        B = basis(p, k, P.lo[d] + (P.hi[d] - P.lo[d]) * t, n, 0)[0]
        R = functionals(p, k, n, np.linspace(P.lo[d], P.hi[d], m + 1))
        if np.abs((uniform_basis(m, m * t) @ R - B) @ X).max() <= SAME * size:
            return m
    return None


def spans_needed(P, d, tol):
    """How many even spans bring lines of the surface in direction d within tol of a uniform cubic, about."""
    t = np.linspace(0.0, 1.0, 161)
    lines = np.linspace(P.lo[1 - d], P.hi[1 - d], 5)
    uv = np.empty((5, len(t), 2))
    uv[..., d], uv[..., 1 - d] = P.lo[d] + (P.hi[d] - P.lo[d]) * t, lines[:, None]
    got = P.at(uv.reshape(-1, 2))
    C, T = got[0].reshape(5, -1, 3), got[1 + d].reshape(5, -1, 3)
    T = T / np.maximum(np.linalg.norm(T, axis=-1, keepdims=True), 1e-300)
    for n in COUNTS:
        N = uniform_basis(n, n * t)
        Q = np.linalg.lstsq(N, np.moveaxis(C, 0, 1).reshape(len(t), -1), rcond=None)[0]
        r = np.moveaxis((N @ Q).reshape(len(t), 5, 3), 1, 0) - C
        r = r - (r * T).sum(-1, keepdims=True) * T
        if np.linalg.norm(r, axis=-1).max() <= tol:
            return n
    return COUNTS[-1]


# --------------------------------------------------------------------------- which edges lie on each other
class _Edge:
    def __init__(self, i, P, e):
        self.i, self.P, self.e, self.d = i, P, e, 0 if e[0] == "V" else 1
        end = basis(P.deg[1 - self.d], P.k[1 - self.d], [(P.lo, P.hi)[int(e[1])][1 - self.d]], P.n[1 - self.d], 0)[0, 0]
        self.H = np.tensordot(end, P.H, (0, 1 - self.d))        # the edge's own CVs
        self.t = np.linspace(P.lo[self.d], P.hi[self.d], 16 * (len(np.unique(P.k[self.d])) - 1) + 1)
        self.pts = self.point(self.t)
        self.box = self.pts.min(axis=0), self.pts.max(axis=0)
        self.length = float(np.linalg.norm(np.diff(self.pts, axis=0), axis=1).sum())
        self.forward = 1 if e in ("V0", "U1") else -1           # round the surface against the clock

    def nearest(self, X):
        """(parameters on the edge, distances) of points"""
        X = np.atleast_2d(X)
        t = self.t[np.linalg.norm(X[:, None] - self.pts[None], axis=2).argmin(axis=1)]
        for _ in range(12):
            C, D = self.point(t, 1)
            new = np.clip(t + ((X - C) * D).sum(axis=1) / np.maximum((D * D).sum(axis=1), 1e-300), self.t[0], self.t[-1])
            small = np.abs(new - t).max() < 1e-13 * (self.t[-1] - self.t[0])
            t = new
            if small:
                break
        return t, np.linalg.norm(X - self.point(t), axis=1)

    def point(self, t, ders=0):
        B = basis(self.P.deg[self.d], self.P.k[self.d], np.atleast_1d(t), self.P.n[self.d], ders)
        C = B @ self.H
        if C.shape[2] == 4:
            w = C[0][:, 3:]
            p = C[0][:, :3] / w
            C = [p, (C[1][:, :3] - C[1][:, 3:] * p) / w] if ders else [p]
        return C if ders else C[0]

    def between(self, a, b):
        """The length from a to b, about."""
        q = self.point(np.linspace(a, b, 5))
        return float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum())


def _across(A, t):
    """The way over the surface from edge A's points t to the opposite edge: lengths."""
    P, d = A.P, 1 - A.d
    uv = np.empty((len(t), 17, 2))
    uv[..., A.d], uv[..., d] = np.asarray(t)[:, None], np.linspace(P.lo[d], P.hi[d], 17)
    return np.linalg.norm(np.diff(P.at(uv.reshape(-1, 2), 0)[0].reshape(len(t), 17, 3), axis=1), axis=2).sum(axis=1)


def _others(found):
    """Pairs (link, another link that covers most of its stretch on one of its edges)."""
    at = {}
    for y in found:
        for e in (y[0], y[3]):
            at.setdefault(id(e), []).append(y)
    for z in found:
        for e, a, b in (z[:3], z[3:6]):
            lo, hi = min(a, b), max(a, b)
            for y in at[id(e)]:
                for f, c, d in (y[:3], y[3:6]):
                    if y is not z and f is e and min(hi, max(c, d)) - max(lo, min(c, d)) > 0.5 * (hi - lo):
                        yield z, y


def _crowded(found):
    """Do more than two surfaces meet at an edge?"""
    return any(True for _ in _others(found))


def _nearer(found):
    """Without the links across a strip narrower than the gap: where an edge has a much nearer partner on the same stretch."""
    drop = {id(x) for x, y in _others(found) if y[6] < 0.25 * x[6]}
    return [x[:6] for x in found if id(x) not in drop]


def links(patches, gap, short):
    """The stretches where two edges lie within `gap` of each other: [(edge, a0, a1, edge, b0, b1)], a0 beside b0. The two long edges of
    a strip that is no wider than the gap are no joint: a closed surface is much longer across than its edges are apart."""
    E = [_Edge(i, P, e) for i, P in enumerate(patches) for e in EDGES]
    out = []
    for x, A in enumerate(E):
        for B in E[x + 1:]:
            if (A.box[0] > B.box[1] + gap).any() or (B.box[0] > A.box[1] + gap).any():
                continue
            cuts = [A.t[0], A.t[-1]]
            t, off = A.nearest(B.pts[[0, -1]])
            cuts += [v for v, o in zip(t, off) if o <= gap]
            cuts.sort()
            keep = [cuts[0]]
            for c in cuts[1:]:
                if A.between(keep[-1], c) > short:
                    keep.append(c)
                elif c == cuts[-1]:
                    keep[-1] = c if len(keep) > 1 else keep[-1]
            for a0, a1 in zip(keep, keep[1:]):
                inner = np.linspace(a0, a1, 9)
                t, off = B.nearest(A.point(inner))
                if off.max() > gap or abs(t[-1] - t[0]) < 1e-9 * (B.t[-1] - B.t[0]):
                    continue
                step = np.diff(t) * np.sign(t[-1] - t[0])       # (a fold: the edge comes back on itself)
                if (step <= 0).any() or B.between(t[0], t[-1]) < 0.5 * A.between(a0, a1):
                    continue
                if A.i == B.i and A.d == B.d and (off > 0.5 * _across(A, inner)).any():
                    continue
                ends = [B.t[0] if B.between(B.t[0], v) <= short else B.t[-1] if B.between(v, B.t[-1]) <= short else v for v in (t[0], t[-1])]
                if ends[0] != ends[1]:
                    out.append((A, a0, a1, B, ends[0], ends[1], float(off.max())))
    return _nearer(out)


def even(P, d, b, n):
    """Rows of a surface that is exact with n even spans, on an even grid again where a finer one takes them: (rows, changed)"""
    lo, h = P.lo[d], (P.hi[d] - P.lo[d]) / n
    x = (np.array(b) - lo) / h
    for m in (1, 2, 3, 4, 8):
        if np.abs(x * m - np.round(x * m)).max() < 1e-3 * m:
            y = np.round(x * m).astype(int)
            y = np.arange(n * m + 1) if m > 1 else y
            return [P.hi[d] if j == n * m else lo + j * h / m for j in y.tolist()], len(y) > len(b)
    return b, False


def rows(patches, found, short, exact):
    """The rows every surface must have: breaks[i][d], ends included, run on through all linked edges. exact: spans_exact of each."""
    breaks = [[[P.lo[d], P.hi[d]] for d in (0, 1)] for P in patches]

    def add(A, t):
        b = breaks[A.i][A.d]
        for x in b:
            if x == t or A.between(x, t) <= short:
                return False
        b.append(t)
        b.sort()
        return True
    changed, turns = True, 0
    for A, a0, a1, B, b0, b1 in found:
        for e, t in ((A, a0), (A, a1), (B, b0), (B, b1)):
            add(e, t)
    while changed:
        changed, turns = False, turns + 1
        for A, a0, a1, B, b0, b1 in found:
            for e, lo, hi, f in ((A, *sorted((a0, a1)), B), (B, *sorted((b0, b1)), A)):
                inner = [t for t in breaks[e.i][e.d] if lo < t < hi]
                if inner:
                    t, off = f.nearest(e.point(inner))
                    for v in t:
                        changed |= add(f, float(v))
        if not changed:                                         # finer rows beside coarse ones: an exact surface stays so with all finer
            for i, P in enumerate(patches):
                for d in (0, 1):
                    if exact[i][d] and len(breaks[i][d]) > 2:
                        breaks[i][d], more = even(P, d, breaks[i][d], exact[i][d])
                        changed |= more
        if turns > 60 or sum(len(b) for q in breaks for b in q) > 40 * len(patches) + 400:
            raise CannotConvert("the surfaces' edges do not meet corner to corner: the rows of the cage would never end")
    return breaks


# --------------------------------------------------------------------------- the cage
class Cage:
    """The faces over the surfaces' cells and their vertices. breaks: rows per surface and direction, counts: spans between them."""

    def __init__(self, patches, found, breaks, counts, smooth):
        self.patches = patches
        self.lines, self.first = [], []                         # all rows of each surface, number of its first vertex
        n = 0
        starts = []
        for i, P in enumerate(patches):
            q, s = [], []
            for d in (0, 1):
                b = breaks[i][d]
                q.append(np.concatenate([np.linspace(x, y, c + 1)[:-1] for x, y, c in zip(b, b[1:], counts[i][d])] + [[b[-1]]]))
                s.append(np.concatenate([[0], np.cumsum(counts[i][d])]))
            self.lines.append(q)
            starts.append(s)
            self.first.append(n)
            n += len(q[0]) * len(q[1])
        root = np.arange(n)

        def find(x):
            while root[x] != x:
                root[x] = root[root[x]]
                x = root[x]
            return x
        flips = {}                                              # {surface: [(other, True: turned round)]}
        joints = []
        for A, a0, a1, B, b0, b1 in found:
            ia = [self._row(A, starts, breaks, t) for t in (a0, a1)]
            ib = [self._row(B, starts, breaks, t) for t in (b0, b1)]
            sa, sb = 1 if ia[1] > ia[0] else -1, 1 if ib[1] > ib[0] else -1
            va = [self.vertex(A, x) for x in range(ia[0], ia[1] + sa, sa)]
            vb = [self.vertex(B, x) for x in range(ib[0], ib[1] + sb, sb)]
            if len(va) != len(vb) or len(va) < 2:
                raise CannotConvert("rows of neighbouring surfaces do not meet; try a smaller Short Edge Tolerance")
            for x, y in zip(va, vb):
                x, y = find(x), find(y)
                root[max(x, y)] = min(x, y)
            turned = A.forward * B.forward * sa * sb > 0
            flips.setdefault(A.i, []).append((B.i, turned))
            flips.setdefault(B.i, []).append((A.i, turned))
            joints.append((A, a0, a1, B, b0, b1, va))
        self.flip = np.zeros(len(patches), bool)
        self.part = -np.ones(len(patches), int)                 # which surfaces hang together
        for i in range(len(patches)):
            if self.part[i] >= 0:
                continue
            self.part[i], todo = i, [i]
            while todo:
                x = todo.pop()
                for y, t in flips.get(x, ()):
                    if self.part[y] < 0:
                        self.part[y], self.flip[y] = i, self.flip[x] ^ t
                        todo.append(y)
                    elif self.flip[y] != self.flip[x] ^ t:
                        raise CannotConvert("more than two surfaces meet at one edge" if _crowded(found) else
                                            "the surfaces have no two sides (a Moebius strip)")
        flat = np.array([find(x) for x in range(n)])
        names, self.ids = np.unique(flat, return_inverse=True)
        self.count = len(names)
        F, own, cell = [], [], []
        for i in range(len(patches)):
            a, b = len(self.lines[i][0]), len(self.lines[i][1])
            g = self.ids[self.first[i]:self.first[i] + a * b].reshape(a, b)
            q = np.stack([g[:-1, :-1], g[1:, :-1], g[1:, 1:], g[:-1, 1:]], axis=-1).reshape(-1, 4)
            F.append(q[:, [0, 3, 2, 1]] if self.flip[i] else q)
            own.append(np.full(len(q), i))
            cell.append(np.stack(np.meshgrid(np.arange(a - 1), np.arange(b - 1), indexing="ij"), axis=-1).reshape(-1, 2))
        self.F, self.own, self.cell = np.concatenate(F), np.concatenate(own), np.concatenate(cell)
        self.crease, self.soft = set(), {}
        for A, a0, a1, B, b0, b1, va in joints:
            sharp = not smooth or self._angle(A, a0, a1, B, b0, b1) > SHARP
            for e, f in ((A, B), (B, A)):
                if not sharp:
                    self.soft.setdefault((e.i, e.e), []).append(f.i)
            if sharp:
                v = self.ids[va]
                self.crease |= {(int(min(p, q)), int(max(p, q))) for p, q in zip(v, v[1:])}
        self.corner = self._corners()
        self.outer = 0                                          # how many of the last faces are the ring outside

    def _corners(self):
        """Vertices where a border or a crease turns a corner that Catmull-Clark would round (a border's corner in one face stays by
        itself, as with Blender's Keep Corners, and so do three creases)."""
        F, half, at = self.F.tolist(), {}, {}
        for f, q in enumerate(F):
            for j, (x, y) in enumerate(zip(q, q[1:] + q[:1])):
                half[x, y] = (f, j)
        for (x, y), (f, j) in half.items():
            if (y, x) not in half or ((min(x, y), max(x, y)) in self.crease and x < y):
                i, p, along, _out = self._local(f, j)
                d = 0 if along[0] else 1
                L = self.lines[i]
                uv = np.array([[L[0][q[0] - 1], L[1][q[1] - 1]] for q in (p, p + along)])
                D = self.patches[i].at(uv)[1 + d] * along[d]
                D /= np.maximum(np.linalg.norm(D, axis=1, keepdims=True), 1e-300)
                at.setdefault(x, []).append(D[0])
                at.setdefault(y, []).append(-D[1])
        faces_at = np.bincount(self.F.ravel(), minlength=self.count)
        return {v for v, D in at.items() if len(D) == 2 and faces_at[v] > 1 and D[0] @ D[1] > -math.cos(math.radians(5.0))}

    def _row(self, A, starts, breaks, t):
        b = np.array(breaks[A.i][A.d])
        return int(starts[A.i][A.d][np.abs(b - t).argmin()])

    def vertex(self, A, x):
        """The vertex (before joining) at row x along an edge"""
        a, b = len(self.lines[A.i][0]), len(self.lines[A.i][1])
        i, j = {"U0": (0, x), "U1": (a - 1, x), "V0": (x, 0), "V1": (x, b - 1)}[A.e]
        return self.first[A.i] + i * b + j

    def _angle(self, A, a0, a1, B, b0, b1):
        t = np.linspace(a0, a1, 9)
        X = A.point(t)
        n = []
        for e, s in ((A, t), (B, np.clip(B.nearest(X)[0], min(b0, b1), max(b0, b1)))):
            _S, Su, Sv = e.P.at(e.P.edge(e.e, s))
            q = np.cross(Su, Sv) * (-1.0 if self.flip[e.i] else 1.0)
            n.append(q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-300))
        return float(np.degrees(np.arccos(np.clip((n[0] * n[1]).sum(axis=1), -1.0, 1.0))).max())

    def problem(self):
        """Why these faces are no proper cage: '' / 'few' (two faces share more than an edge) / 'many' (three at an edge)."""
        F = self.F
        if any(len(set(f)) < 4 for f in F.tolist()):
            return "few"
        a, b = F.ravel(), np.roll(F, -1, axis=1).ravel()
        key, count = np.unique(np.minimum(a, b) * self.count + np.maximum(a, b), return_counts=True)
        pairs = {}
        at = {}
        for f, q in enumerate(F.tolist()):
            for x, y in zip(q, q[1:] + q[:1]):
                at.setdefault((min(x, y), max(x, y)), []).append(f)
        for fs in at.values():
            for x in range(len(fs)):
                for y in range(x + 1, len(fs)):
                    pairs[fs[x], fs[y]] = pairs.get((fs[x], fs[y]), 0) + 1
        if any(c > 1 for c in pairs.values()):
            return "few"
        if count.max() > 2:
            return "many"
        return ""

    def net(self, i):
        """The surface's own uniform cubic net: [rows + 2, rows + 2, 3], exact where it is such a spline."""
        P = self.patches[i]
        R = [functionals(P.deg[d], P.k[d], P.n[d], self.lines[i][d]) for d in (0, 1)]
        if P.w is None:
            return np.einsum("ai,bj,ijk->abk", R[0], R[1], P.X)
        uv = np.stack(np.meshgrid(*self.lines[i], indexing="ij"), axis=-1)
        S = P.at(uv.reshape(-1, 2), 0)[0].reshape(*uv.shape[:2], 3)
        S = np.concatenate([2 * S[:1] - S[1:2], S, 2 * S[-1:] - S[-2:-1]])
        return np.concatenate([2 * S[:, :1] - S[:, 1:2], S, 2 * S[:, -1:] - S[:, -2:-1]], axis=1)

    def start(self, exact, eps):
        """Vertices to begin with: the mean of the surfaces' own nets, of the exact ones (`exact`: which) where there are any.
        Keeps the nets for the ring, and in `sure` which vertices all exact surfaces there agree on (within eps)."""
        self.nets = [self.net(i) for i in range(len(self.patches))]
        V, n, far = np.zeros((2, self.count, 3)), np.zeros((2, self.count)), np.zeros(self.count)
        put = [(self.ids[self.first[i]:self.first[i] + (len(N) - 2) * (N.shape[1] - 2)], N[1:-1, 1:-1].reshape(-1, 3)) for i, N in enumerate(self.nets)]
        for i, (at, q) in enumerate(put):
            np.add.at(V[int(exact[i])], at, q)
            np.add.at(n[int(exact[i])], at, 1.0)
        V /= np.maximum(n, 1.0)[..., None]
        for i, (at, q) in enumerate(put):
            if exact[i]:
                np.maximum.at(far, at, np.linalg.norm(q - V[1][at], axis=1))
        self.V = np.where(n[1][:, None] > 0, V[1], V[0])
        self.sure = (n[1] > 0) & (far <= eps)
        return self.V

    # ------------------------------------------------------------------ the row outside the borders
    def ring(self, eps, tol):
        """A row of faces outside every border across which its surface is curved: eps: how far the edge may be off when all is
        exact (None: only curvature square to the surface counts, by tol)."""
        F = self.F.tolist()
        half = {}
        for f, q in enumerate(F):
            for j, (x, y) in enumerate(zip(q, q[1:] + q[:1])):
                half[x, y] = (f, j)
        border = {x: (y, *half[x, y]) for x, y in half if (y, x) not in half}
        if len(border) != sum((y, x) not in half for x, y in half):
            return                                              # (borders that touch in a point: fitted without)
        faces_at = np.bincount(self.F.ravel(), minlength=self.count)
        back = {y: x for x, (y, _f, _j) in border.items()}
        curved = {x: self._curved(f, j, eps, tol) for x, (y, f, j) in border.items()}
        chain, seen = {}, set()
        chains = []
        stop = lambda v: faces_at[v] != 2 or v in self.corner
        for s in [v for v in border if stop(v)] + list(border):      # from corner to corner, then the closed ones
            if s in seen:
                continue
            c, x = [], s
            while x not in seen:
                seen.add(x)
                c.append(x)
                x = border[x][0]
                if stop(x):
                    break
            on = any(curved[v] for v in c) and all(faces_at[v] <= 2 and v not in self.corner for v in [c[0], x])
            for v in c:
                chain[v] = len(chains)
            chains.append(on)
        new, quads, V = [], [], [self.V]
        count = self.count

        def vertex(p):
            nonlocal count
            V.append(np.asarray(p, float).reshape(1, 3))
            count += 1
            return count - 1
        a_out, b_out = {}, {}                                   # the vertex outside at the start / end of a border edge
        for x, (y, f, j) in border.items():
            if not chains[chain[x]]:
                continue
            p, q = self._outside(f, j)
            if faces_at[x] == 2 and back[x] in b_out:
                a_out[x] = b_out[back[x]]
            else:
                a_out[x] = vertex(p)
            if faces_at[y] == 2 and y in a_out:
                b_out[x] = a_out[y]
            else:
                b_out[x] = vertex(q)
            quads.append([y, x, a_out[x], b_out[x]])
            for v, o in ((x, a_out[x]), (y, b_out[x])):         # a sharp joint runs on through the ring
                if faces_at[v] == 2 and any(v in e for e in self.crease):
                    new.append((min(v, o), max(v, o)))
        for x, (y, f, j) in border.items():
            if faces_at[x] == 1 and x in a_out and back[x] in b_out:
                quads.append([x, b_out[back[x]], vertex(self._corner(f, j)), a_out[x]])
        if quads:
            self.V, self.count, self.outer = np.concatenate(V), count, len(quads)
            self.F = np.concatenate([self.F, np.array(quads)])
            self.crease |= set(new)

    def _local(self, f, j):
        """Vertex j of a face in its surface's net: (surface, row, column), and the steps along the edge j and out over it."""
        i = int(self.own[f])
        r, c = self.cell[f] + 1
        at = [(0, 0), (1, 0), (1, 1), (0, 1)]
        if self.flip[i]:
            at = [at[k] for k in (0, 3, 2, 1)]
        p, q, back = np.array(at[j]), np.array(at[(j + 1) % 4]), np.array(at[j - 1])
        return i, p + (r, c), q - p, p - back

    def _outside(self, f, j):
        i, p, along, out = self._local(f, j)
        N = self.nets[i]
        return N[tuple(p + out)], N[tuple(p + along + out)]

    def _corner(self, f, j):
        """The net's corner outside the vertex j (the ring on both sides of it)."""
        i, p, along, out = self._local(f, j)
        return self.nets[i][tuple(p - along + out)]

    def _curved(self, f, j, eps, tol):
        i, p, along, out = self._local(f, j)
        N, P = self.nets[i], self.patches[i]
        if eps is not None:
            return max(np.linalg.norm(N[tuple(q + out)] - 2.0 * N[tuple(q)] + N[tuple(q - out)]) for q in (p, p + along)) / 6.0 > eps
        d = 0 if out[0] else 1
        L = self.lines[i]
        uv = np.empty((3, 2))
        uv[:, 1 - d] = np.linspace(L[1 - d][p[1 - d] - 1], L[1 - d][(p + along)[1 - d] - 1], 3)
        uv[:, d] = L[d][p[d] - 1]
        h = abs(L[d][p[d] - 1] - L[d][(p - out)[d] - 1])
        got = P.at(uv, 2)
        n = np.cross(got[1], got[2])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
        return float(np.abs((got[3 if d == 0 else 5] * n).sum(axis=1)).max()) * h * h / 6.0 > 0.2 * tol

    # ------------------------------------------------------------------ the limit surface as weights of the vertices
    def mesh(self, V=None):
        c = sorted(self.crease)
        v = np.zeros(self.count)
        v[list(self.corner)] = sn.FULL
        return sn.Mesh(self.V if V is None else V, self.F, (c, [sn.FULL] * len(c)) if c else None, v)

    def real(self):
        return np.arange(len(self.F) - self.outer)

    def weights(self, levels=2):
        """(vertices near each face [faces, K] padded with -1, weights [faces, points, K]) of the limit points of the faces."""
        n = self.count
        at = [[] for _ in range(n)]
        for f, q in enumerate(self.F.tolist()):
            for v in q:
                at[v].append(f)
        near = [sorted({w for v in self.F[f] for g in at[v] for w in self.F[g].tolist()}) for f in self.real()]
        # vertices with one colour never lie near the same face: one run gives the weights of all of them
        beside = [set() for _ in range(n)]
        for q in near:
            for v in q:
                beside[v].update(q)
        colour = -np.ones(n, int)
        for v in range(n):
            taken = {int(colour[w]) for w in beside[v]}
            c = 0
            while c in taken:
                c += 1
            colour[v] = c
        K = max(len(q) for q in near)
        ids = -np.ones((len(near), K), int)
        for f, q in enumerate(near):
            ids[f, :len(q)] = q
        s = 2 ** levels + 1
        W = np.zeros((len(near), s * s, K))
        shade = np.where(ids >= 0, colour[ids], -1)
        m = self.mesh()
        with np.errstate(all="ignore"):
            for c in range(0, int(colour.max()) + 1, 3):
                m.V = (colour[:, None] == np.arange(c, c + 3)).astype(float)
                P = sn.samples(m, self.real(), levels)[0].reshape(len(near), s * s, 3)
                for k in range(3):
                    f, i = np.nonzero(shade == c + k)
                    W[f, :, i] = P[f, :, k]
        return ids, W

    def places(self, levels):
        """Where the limit points of the faces belong: ((u, v) [faces, s, s, 2], fixed [.., 2]: on an edge that ends the surface or
        a sharp joint, joint [.., 2]: on a smooth joint)."""
        s = 2 ** levels + 1
        t = np.linspace(0.0, 1.0, s)
        real = self.real()
        out, fixed, joint = np.empty((len(real), s, s, 2)), np.zeros((len(real), s, s, 2), bool), np.zeros((len(real), s, s, 2), bool)
        for f in real:
            i = int(self.own[f])
            q = []
            for d in (0, 1):
                L, c = self.lines[i][d], self.cell[f][d]
                q.append(L[c] + (L[c + 1] - L[c]) * t)
                for end, k, e in ((0, 0, "UV"[d] + "0"), (len(L) - 2, -1, "UV"[d] + "1")):
                    if c == end:
                        pick = (slice(None),) * d + (k,)
                        (joint if (i, e) in self.soft else fixed)[f][(*pick, ..., d)] = True
            out[f] = np.stack(np.meshgrid(q[0], q[1], indexing="ij"), axis=-1)
            if self.flip[i]:
                out[f], fixed[f], joint[f] = (np.swapaxes(x, 0, 1).copy() for x in (out[f], fixed[f], joint[f]))
        return out, fixed, joint


def deviation(cage, levels=3, odd=True):
    """The distance of the limit surface from the surfaces, at points between the ones the fit uses (odd): ([largest per
    surface], where the largest is)."""
    P, _N = sn.samples(cage.mesh(), cage.real(), levels)
    uv, fixed, joint = cage.places(levels)
    if odd:                                                     # (the fit's points are the even ones)
        o = np.arange(2 ** levels + 1)
        mask = (o[:, None] % 2 == 1) | (o[None] % 2 == 1)
        P, uv, fixed, joint = (x[:, mask] for x in (P, uv, fixed, joint))
    worst, where, far = np.zeros(len(cage.patches)), None, -1.0
    for i, S in enumerate(cage.patches):
        f = cage.own[cage.real()] == i
        X, q, fx, jt = P[f].reshape(-1, 3), uv[f].reshape(-1, 2), fixed[f].reshape(-1, 2), joint[f].reshape(-1, 2)
        q = foot(S, q, X, fx, 10)
        d = np.linalg.norm(S.at(q, 0)[0] - X, axis=1)
        # over a smooth joint the limit surface's rows may lie beside the edge: there the neighbour counts too
        lo, hi = np.array(S.lo), np.array(S.hi)
        sides = [(e, jj) for (j, e), jj in cage.soft.items() if j == i]
        for e, others in sides:
            c = "UV".index(e[0])
            near = (q[:, c] == (lo, hi)[int(e[1])][c]) & (d > 1e-9 * (np.ptp(S.X.reshape(-1, 3), axis=0).max() + 1e-300))
            for o in set(others):
                if near.any():
                    T = cage.patches[o]
                    g = [np.linspace(T.lo[a], T.hi[a], 4 * (len(np.unique(T.k[a])) - 1) + 5) for a in (0, 1)]
                    g = np.stack(np.meshgrid(*g, indexing="ij"), axis=-1).reshape(-1, 2)
                    G = T.at(g, 0)[0]
                    at = np.array([np.linalg.norm(G - x, axis=1).argmin() for x in X[near]])
                    r = foot(T, g[at], X[near], None, 10)
                    d[near] = np.minimum(d[near], np.linalg.norm(T.at(r, 0)[0] - X[near], axis=1))
        k = int(d.argmax())
        worst[i] = d[k]
        if d[k] > far:
            far, where = d[k], X[k]
    return worst, where


def fit(cage, turns=12, along=0.005, hold=None):
    """Moves the vertices (all but `hold`) so that the limit surface lies on the surfaces: distances square to them count, those along them
    (`along`) little, on borders and sharp joints only the ones along the edge."""
    ids, W = cage.weights()
    uv, fixed, _joint = cage.places(2)
    own, used = cage.own[cage.real()], np.arange(cage.count)
    if hold is not None:                                        # only the faces that move, and the vertices they hang on
        f = ((ids >= 0) & ~hold[ids]).any(axis=1)
        ids, W, uv, fixed, own = ids[f], W[f], uv[f], fixed[f], own[f]
        used = np.unique(ids[ids >= 0])
        ids = np.where(ids < 0, -1, np.searchsorted(used, ids))
        hold = hold[used]
    F, M, K = W.shape
    uv, fixed = uv.reshape(F, M, 2), fixed.reshape(F, M, 2)
    n, V = len(used), cage.V[used]
    ids0 = np.where(ids < 0, 0, ids)
    on = np.where(ids < 0, 0.0, 1.0)
    W = W * on[:, None]
    full = 3 * n <= DENSE or hold is not None                                        # (larger cages: the coordinates one by one, more turns)
    last = None
    for turn in range(turns if full else 2 * turns):
        L = np.einsum("fmk,fkc->fmc", W, V[ids0])
        Q, A = np.empty((F, M, 3)), np.empty((F, M, 3, 3))
        for i, S in enumerate(cage.patches):
            f = own == i
            if not f.any():
                continue
            fx = fixed[f].reshape(-1, 2)
            q = foot(S, uv[f].reshape(-1, 2), L[f].reshape(-1, 3), fx, 4)
            uv[f] = q.reshape(-1, M, 2)
            X, Su, Sv = S.at(q)
            Q[f] = X.reshape(-1, M, 3)
            nn = np.cross(Su, Sv)
            nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-300)
            w2 = along * along
            B = (1.0 - w2) * nn[:, :, None] * nn[:, None] + w2 * np.eye(3)
            for d, T in ((0, Sv), (1, Su)):
                e = fx[:, d]
                t = T[e] / np.maximum(np.linalg.norm(T[e], axis=1, keepdims=True), 1e-300)
                B[e] = np.eye(3) - (1.0 - w2) * t[:, :, None] * t[:, None]
            B[fx.all(axis=1)] = np.eye(3)
            A[f] = B.reshape(-1, M, 3, 3)
        off = np.einsum("fma,fmab,fmb->fm", Q - L, A, Q - L)
        worst = float(np.sqrt(off.max()))
        if last is not None and worst > 0.95 * last and turn > 3:
            break
        last = worst
        if full:
            H, g = np.zeros((3 * n, 3 * n)), np.zeros(3 * n)
            AR = np.einsum("fmab,fmb->fma", A, Q)
            rhs = np.einsum("fmk,fma->fka", W, AR)
            for a in range(3):
                np.add.at(g, 3 * ids0 + a, rhs[:, :, a])
                for b in range(3):
                    block = np.einsum("fmk,fm,fml->fkl", W, A[:, :, a, b], W, optimize=True)
                    np.add.at(H, (3 * ids0[:, :, None] + a, 3 * ids0[:, None, :] + b), block)
            keep = 1e-7 * H.trace() / (3 * n)
            H[np.arange(3 * n), np.arange(3 * n)] += keep
            g += keep * V.ravel()
            if hold is None:
                V = dense.solve(H, g).reshape(n, 3)
            else:
                fix = np.repeat(hold, 3)
                x = V.ravel()
                x[~fix] = dense.solve(H[np.ix_(~fix, ~fix)], g[~fix] - H[np.ix_(~fix, fix)] @ x[fix])
                V = x.reshape(n, 3)
        else:
            if turn == 0:
                H = np.zeros((n, n))
                np.add.at(H, (ids0[:, :, None], ids0[:, None, :]), np.einsum("fmk,fml->fkl", W, W))
                keep = 1e-7 * H.trace() / n
                H[np.arange(n), np.arange(n)] += keep
                H = np.linalg.inv(H)
            g = np.zeros((n, 3))
            np.add.at(g, ids0, np.einsum("fmk,fma->fka", W, Q))
            V = H @ (g + keep * V)
    cage.V[used] = V
    return cage


# --------------------------------------------------------------------------- all of it
def _classes(patches, found, breaks):
    """Which stretches between rows must have the same number of spans: {(surface, direction, stretch): name of its class}."""
    root = {(i, d, s): (i, d, s) for i in range(len(patches)) for d in (0, 1) for s in range(len(breaks[i][d]) - 1)}

    def find(x):
        while root[x] != x:
            x = root[x]
        return x
    for A, a0, a1, B, b0, b1 in found:
        r = []
        for e, t0, t1 in ((A, a0, a1), (B, b0, b1)):
            b = np.array(breaks[e.i][e.d])
            x, y = (int(np.abs(b - t).argmin()) for t in (t0, t1))
            r.append([(e.i, e.d, s) for s in (range(x, y) if y > x else range(x - 1, y - 1, -1))])
        if len(r[0]) != len(r[1]):
            raise CannotConvert("rows of neighbouring surfaces do not meet; try a smaller Short Edge Tolerance")
        for x, y in zip(*r):
            x, y = find(x), find(y)
            if x != y:
                root[max(x, y)] = min(x, y)
    return {x: find(x) for x in root}


def _share(patches, breaks, need, cls, exact):
    """Spans of every stretch: need[i][d] of a surface over its length, the same in every class; where exact surfaces ask for
    different numbers, their common multiple when it is small."""
    ask = {}
    for (i, d, s), c in cls.items():
        b, P = breaks[i][d], patches[i]
        x = need[i][d] * (b[s + 1] - b[s]) / (P.hi[d] - P.lo[d])
        whole = exact[i][d] is not None and need[i][d] % exact[i][d] == 0 and abs(x - round(x)) < 1e-4 and round(x) >= 1
        ask.setdefault(c, []).append((max(1, round(x) if whole else math.ceil(x - 1e-6)), whole))
    size = {}
    for c, v in ask.items():
        top = max(x for x, _w in v)
        for x, whole in v:
            if whole:
                m = math.lcm(top, x)
                top = m if m <= 3 * top else top
        size[c] = top
    return [[[size[cls[i, d, s]] for s in range(len(breaks[i][d]) - 1)] for d in (0, 1)] for i in range(len(patches))]


def _balance(found, breaks, need, exact):
    """Where an exact surface goes on in another with spans half (a third ..) as long, it gets as many more: only then the two are one
    spline. need: spans of every surface, changed in place."""
    for _ in range(12):
        changed = False
        for A, a0, a1, B, b0, b1 in found:
            size = []
            for e, t in ((A, 0.5 * (a0 + a1)), (B, 0.5 * (b0 + b1))):
                c = 1 - e.d
                if exact[e.i][c] is None:
                    break
                D = e.P.at(e.P.edge(e.e, t))[1 + c][0]
                size.append((np.linalg.norm(D) * (e.P.hi[c] - e.P.lo[c]) / max(need[e.i][c], len(breaks[e.i][c]) - 1), e, c))
            if len(size) < 2:
                continue
            size.sort(key=lambda q: -q[0])
            r = size[0][0] / max(size[1][0], 1e-300)
            if 1.9 < r < 8.2 and abs(r - round(r)) < 0.02 * r:
                _s, e, c = size[0]
                need[e.i][c] = round(r) * max(need[e.i][c], len(breaks[e.i][c]) - 1)
                changed = True
        if not changed:
            return


def _is_even(lines):
    return all(np.ptp(np.diff(q)) < 1e-6 * (q[-1] - q[0]) for q in lines)


def pole(P, size):
    """An edge without length, or ''."""
    for e in EDGES:
        t = np.linspace(P.lo[0 if e[0] == "V" else 1], P.hi[0 if e[0] == "V" else 1], 9)
        if np.ptp(P.at(P.edge(e, t), 0)[0], axis=0).max() <= 1e-5 * size:
            return e
    return ""


def convert(surfaces, tol=1e-5, spans=None, gap=1e-3, short=3e-4, smooth=True, border=True, turned=False, attempts=6, rows_before=None):
    """The cage of surfaces [(du, dv, ku, kv, X [nu, nv, 3], w or None)] that hang together. tol: largest distance wanted (more
    rows until it is kept), spans: (u, v) of every surface instead; gap: edges this near are joined; short: rows nearer than this
    along an edge are one; smooth: tangent joints stay smooth (off: every joint is a crease); border: a ring of faces outside the
    borders where the surface is curved; turned: the faces look the other way round.
    rows_before: the `rows` of an earlier result, tried first (history: the same faces while they are enough).
    Returns a dict: rows (spans asked of each part), V, F, creases [(a, b)], corners (sharp vertices), outer (how many of the last faces are the ring), deviation, where, exact, over (the
    tolerance is not kept), measured (a function: deviation, where of given points V), surface (of each face)."""
    whole = [Patch(*s[:5], s[5] if len(s) > 5 else None, i) for i, s in enumerate(surfaces)]
    every = np.concatenate([P.X.reshape(-1, 3) for P in whole])
    middle, size = every.mean(axis=0), float(np.linalg.norm(np.ptp(every, axis=0)))
    if not size > 0:
        raise CannotConvert("the surface has no size")
    patches = [q for P in whole for q in split_sharp(Patch(*P.deg, *P.k, P.X - middle, P.w, P.source))]
    for P in patches:
        if pole(P, size):
            raise CannotConvert(f"surface {P.source}: an edge without length (a pole): a cage has no even rows there")
    found = links(patches, gap, short)
    exact = [[spans_exact(P, d, size) for d in (0, 1)] for P in patches]
    breaks = rows(patches, found, short, exact)
    cls = _classes(patches, found, breaks)
    if spans is not None:
        tries = [[[int(spans[d]) for d in (0, 1)] for P in patches]]
    else:
        tries = [[[exact[i][d] or 1 for d in (0, 1)] for i in range(len(patches))],
                 [[exact[i][d] or spans_needed(P, d, 0.5 * tol) for d in (0, 1)] for i, P in enumerate(patches)]]
        _balance(found, breaks, tries[0], exact)
    if spans is None and rows_before and len(rows_before) == len(patches):
        tries.insert(0, [list(q) for q in rows_before])
    best, need, k, idle, seen = None, None, 0, 0, set()
    while k < (1 if spans is not None else attempts):
        if k < len(tries):
            need = tries[k]
        else:                                                   # more rows where the tolerance is not kept
            bad = [i for i in range(len(patches)) if best["each"][i] > tol]
            stiff = lambda i: all(x is not None for x in exact[i])
            need = [[math.ceil(1.4 * x) if i in bad and (exact[i][d] is None or stiff(i)) else x for d, x in enumerate(q)]
                    for i, q in enumerate(need)]
        k += 1
        counts = _share(patches, breaks, need, cls, exact)
        if str(counts) in seen:
            continue
        seen.add(str(counts))
        faces = sum(sum(c[0]) * sum(c[1]) for c in counts)
        if best is not None and faces > MOST:
            break
        cage, kind = None, "few"
        for _more in range(3):                                  # (a closed surface needs three spans round)
            cage = Cage(patches, found, breaks, counts, smooth)
            kind = cage.problem()
            if kind != "few":
                break
            counts = [[[c * (2 if _more else 3) if c == 1 or _more else 2 * c for c in q] for q in s] for s in counts]
        if kind == "many":
            raise CannotConvert("more than two surfaces meet at one edge")
        if kind:
            raise CannotConvert("the surfaces' edges fold onto themselves, or a surface is there twice")
        cage.start([all(x is not None for x in exact[i]) and _is_even(cage.lines[i]) for i in range(len(patches))], 10 * SAME * size)
        regular = all(x is not None for q in exact for x in q)
        got = None
        if regular:                                             # everything may be exact: no fit then
            V, F, count, crease = cage.V, cage.F, cage.count, set(cage.crease)
            if border:
                cage.ring(SAME * size, tol)
            each, where = deviation(cage)
            if each.max() <= 3.0 * SAME * size:
                got = (each, where, True)
            else:
                cage.V, cage.F, cage.count, cage.crease, cage.outer = V, F, count, crease, 0
        if got is None:
            if len(cage.F) > 6 * MOST:
                raise CannotConvert(f"the cage would have {len(cage.F)} faces: convert fewer surfaces at once")
            if border:
                cage.ring(None, tol)
            sure = np.zeros(cage.count, bool)
            sure[:len(cage.sure)] = cage.sure
            if sure.any() and 0 < 60 * (~sure).sum() <= 2 * DENSE:       # the exact surfaces' own vertices stay, when that is enough
                V = cage.V.copy()
                fit(cage, hold=sure)
                got = (*deviation(cage), False)
                if got[0].max() > tol:
                    got, cage.V = None, V
            if got is None:
                fit(cage)
                got = (*deviation(cage), False)
        each, where, is_exact = got
        r = {"cage": cage, "each": each, "deviation": float(each.max()), "where": where, "exact": is_exact, "need": need}
        idle += best is not None and k > len(tries) and r["deviation"] > 0.8 * best["deviation"]
        if best is None or r["deviation"] < 0.95 * best["deviation"]:
            best = r
        else:
            best["each"] = each                                 # (go on from the newer one's rows)
        if is_exact or r["deviation"] <= tol:
            best = r
            break
        if idle > 1:                                            # (gaps between the surfaces, a kink inside: more rows do not help)
            break
    cage = best["cage"]

    def measured(V):
        """(deviation, where) of the cage with its points at V (stored in single precision they are not quite where they were worked out)"""
        was, cage.V = cage.V, np.asarray(V, dtype=np.float64) - middle
        try:
            each, where = deviation(cage)
        finally:
            cage.V = was
        return float(each.max()), where + middle
    F = cage.F[:, ::-1] if turned != bool(cage.flip[0]) else cage.F
    return {"rows": [[int(x) for x in q] for q in best["need"]], "V": cage.V + middle, "F": F, "creases": sorted(cage.crease), "corners": sorted(cage.corner), "outer": cage.outer, "deviation": best["deviation"],
            "where": best["where"] + middle, "exact": best["exact"], "over": spans is None and not best["exact"] and best["deviation"] > tol,
            "measured": measured,
            "surface": np.array([patches[i].source for i in cage.own])}


def parts(surfaces, gap=1e-3, short=3e-4):
    """Which surfaces hang together by their edges: lists of numbers."""
    pieces = [q for i, s in enumerate(surfaces) for q in split_sharp(Patch(*s[:5], s[5] if len(s) > 5 else None, i))]
    root = list(range(len(surfaces)))

    def find(x):
        while root[x] != x:
            x = root[x]
        return x
    for A, _a, _b, B, _c, _d in links(pieces, gap, short):
        x, y = find(A.P.source), find(B.P.source)
        root[max(x, y)] = min(x, y)
    out = {}
    for i in range(len(surfaces)):
        out.setdefault(find(i), []).append(i)
    return list(out.values())
