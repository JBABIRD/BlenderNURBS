# SPDX-License-Identifier: GPL-3.0-or-later
"""Catmull-Clark subdivision surfaces as NURBS (plain numpy, no Blender; `dev/test_subdnurbs.py`).

Where every vertex of a quad has four edges, the limit surface is a uniform bicubic B-spline with the cage's vertices as its
CVs: such faces are gathered into rectangles, one exact degree 3 x 3 surface each. A border or a full crease ends a surface
there (a phantom row outside it, as OpenSubdiv does). The other faces (star points, partial creases, round corners) are
fitted: one degree 7 x 7 patch per quad, all patches that touch solved together; towards an exact neighbour position, first
and second derivative are taken over, so G2 holds there. Where that is not good enough, these faces are subdivided once more.

`convert(V, F, ...)` does all of it. Creases are sharpnesses as OpenSubdiv's (Blender: 10 x crease^2, 10 = full).
"""
import math

import numpy as np

FULL = 10.0                 # a sharpness from here on is a full crease
DEG = 7                     # degree of the fitted patches (6: star points with 6 edges three times further off)


# --------------------------------------------------------------------------- the mesh
class Mesh:
    """Quads with half-edges: 4 f + j runs from F[f, j] to F[f, j + 1]. twin: the half-edge beside it (-1: border),
    sharp: its sharpness (a border: FULL), corner: sharpness of the vertices, `smooth_corners`: Boundary Smooth All."""

    def __init__(self, V, F, creases=None, corners=None, smooth_corners=False, origin=None):
        self.V, self.F = np.asarray(V, float), np.asarray(F, int).reshape(-1, 4)
        self.smooth_corners = smooth_corners
        self.origin = np.arange(len(self.F)) if origin is None else np.asarray(origin, int)
        n = len(self.V)
        a, b = self.F.ravel(), np.roll(self.F, -1, axis=1).ravel()
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        keys, self.edge, count = np.unique(lo * n + hi, return_inverse=True, return_counts=True)
        self.edge = self.edge.ravel()
        self.ends = np.stack([keys // n, keys % n], axis=1)
        self.twin = -np.ones(len(a), int)
        order = np.argsort(self.edge, kind="stable")
        first = np.concatenate([[0], np.cumsum(count)[:-1]])
        two = np.flatnonzero(count == 2)
        h, k = order[first[two]], order[first[two] + 1]
        fine = a[h] == b[k]                                     # (the same direction: normals turned, treated as a border)
        self.twin[h[fine]], self.twin[k[fine]] = k[fine], h[fine]
        self.esharp = np.zeros(len(keys))
        if creases is not None and len(creases[0]):
            e, s = np.asarray(creases[0], int).reshape(-1, 2), np.asarray(creases[1], float)
            key = np.minimum(e[:, 0], e[:, 1]) * n + np.maximum(e[:, 0], e[:, 1])
            at = np.clip(np.searchsorted(keys, key), 0, len(keys) - 1)
            on = keys[at] == key
            self.esharp[at[on]] = s[on]
        self.open = np.ones(len(keys), bool)
        self.open[self.edge[self.twin >= 0]] = False
        self.esharp[self.open] = FULL
        self.esharp = np.minimum(self.esharp, FULL)
        self.vsharp = np.zeros(n) if corners is None else np.minimum(np.asarray(corners, float), FULL)
        self.faces_at = np.bincount(a, minlength=n)
        if not smooth_corners:
            at_open = np.zeros(n, bool)
            at_open[self.ends[self.open].ravel()] = True
            self.vsharp = np.where(at_open & (self.faces_at == 1), FULL, self.vsharp)
        self.nsharp = np.bincount(self.ends[self.esharp > 0].ravel(), minlength=n)
        self.full = np.bincount(self.ends[self.esharp >= FULL].ravel(), minlength=n)

    def sector(self, h):
        """The faces round the start of half-edge h between two full creases: (outgoing half-edges in order, closed)."""
        prev = lambda x: x - 1 if x % 4 else x + 3
        nxt = lambda x: x + 1 if x % 4 < 3 else x - 3
        cut = lambda x: self.twin[x] < 0 or self.esharp[self.edge[x]] >= FULL
        out, x = [h], h
        while not cut(prev(x)):                                 # against the clock: over the edge that comes in
            x = int(self.twin[prev(x)])
            if x == h:
                return out, True
            out.append(x)
        x = h
        while not cut(x):
            x = nxt(int(self.twin[x]))
            out.insert(0, x)
        return out, False


def step(m):
    """One Catmull-Clark step (creases as OpenSubdiv's uniform rule): the mesh with 4 faces for each face f, 4 f + j at its
    vertex j, that vertex first, then the point of the edge j -> j + 1, the face's point, the point of the edge before."""
    V, F, n, ne = m.V, m.F, len(m.V), len(m.ends)
    fp = V[F].mean(axis=1)
    k3 = V.shape[1]                                         # (3; more: weights in place of points, subdseam.py)
    side = np.zeros((ne, k3))
    np.add.at(side, m.edge, np.repeat(fp, 4, axis=0))
    mid = V[m.ends].mean(axis=1)
    smooth = np.where(m.open[:, None], mid, (V[m.ends].sum(axis=1) + side) / 4.0)
    w = np.clip(m.esharp, 0.0, 1.0)[:, None]
    ep = smooth * (1.0 - w) + mid * w
    child = np.where(m.esharp >= FULL, FULL, np.maximum(m.esharp - 1.0, 0.0))
    vchild = np.where(m.vsharp >= FULL, FULL, np.maximum(m.vsharp - 1.0, 0.0))
    # the vertices: smooth, crease or corner rule, blended while the sharpness runs out
    val = np.bincount(m.ends.ravel(), minlength=n).astype(float)
    esum, fsum, csum = np.zeros((n, k3)), np.zeros((n, k3)), np.zeros((n, k3))
    np.add.at(esum, m.ends[:, 0], V[m.ends[:, 1]])
    np.add.at(esum, m.ends[:, 1], V[m.ends[:, 0]])
    np.add.at(fsum, F.ravel(), np.repeat(fp, 4, axis=0))
    k = np.maximum(val, 1.0)[:, None]
    nf = np.maximum(m.faces_at, 1)[:, None]
    psmooth = (fsum / nf + esum / k + (k - 2.0) * V) / k

    def rule(es, vs):
        c = np.bincount(m.ends[es > 0].ravel(), minlength=n)
        return np.where((vs > 0) | (c > 2), 2, np.where(c == 2, 1, 0))

    def place(r, es):
        csum[:] = 0.0
        on = es > 0
        np.add.at(csum, m.ends[on, 0], V[m.ends[on, 1]])
        np.add.at(csum, m.ends[on, 1], V[m.ends[on, 0]])
        return np.where((r == 2)[:, None], V, np.where((r == 1)[:, None], 0.75 * V + csum / 8.0, psmooth))
    r0, r1 = rule(m.esharp, m.vsharp), rule(child, vchild)
    vp = place(r0, m.esharp)
    if (r0 != r1).any():
        run = (m.esharp > 0) & (child <= 0)                     # sharpnesses that end in this step
        tot, cnt = np.zeros(n), np.zeros(n)
        for c in (0, 1):
            np.add.at(tot, m.ends[run, c], m.esharp[run])
            np.add.at(cnt, m.ends[run, c], 1.0)
        vr = (m.vsharp > 0) & (vchild <= 0)
        tot, cnt = tot + np.where(vr, m.vsharp, 0.0), cnt + vr
        w = np.clip(np.where(cnt > 0, tot / np.maximum(cnt, 1.0), 1.0), 0.0, 1.0)[:, None]
        vp = np.where((r0 != r1)[:, None], w * vp + (1.0 - w) * place(r1, child), vp)
    e = m.edge.reshape(-1, 4) + n
    c = np.arange(len(F)) + n + ne
    G = np.stack([np.stack([F[:, j], e[:, j], c, e[:, j - 1]], axis=1) for j in range(4)], axis=1).reshape(-1, 4)
    on = np.flatnonzero(child > 0)
    pairs = np.concatenate([np.stack([m.ends[on, i], on + n], axis=1) for i in (0, 1)])
    return Mesh(np.concatenate([vp, ep, fp]), G, (pairs, np.tile(child[on], 2)),
                np.concatenate([vchild, np.zeros(ne + len(F))]), m.smooth_corners, np.repeat(m.origin, 4))


def quads(V, polys, creases=None, corners=None, smooth_corners=False):
    """A cage with any faces after one Catmull-Clark step; origin: the cage's face of each quad."""
    V = np.asarray(V, float)
    n, ids = len(V), {}
    fp = np.array([V[list(p)].mean(axis=0) for p in polys])
    sh = {}
    if creases is not None:
        for (a, b), s in zip(np.asarray(creases[0], int).reshape(-1, 2), creases[1]):
            sh[(min(a, b), max(a, b))] = min(float(s), FULL)
    at, faces = {}, [[] for _ in range(n)]
    for f, p in enumerate(polys):
        for j, a in enumerate(p):
            b = p[(j + 1) % len(p)]
            at.setdefault((min(a, b), max(a, b)), []).append((f, a < b))
            faces[a].append(f)
    vsh = np.zeros(n) if corners is None else np.minimum(np.asarray(corners, float), FULL)
    vsh = vsh.copy()
    ring, EP, pairs, vals = [[] for _ in range(n)], [], [], []
    down = lambda s: FULL if s >= FULL else max(s - 1.0, 0.0)
    es = {}
    for e, fs in at.items():
        opened = len(fs) != 2 or fs[0][1] == fs[1][1]
        s = FULL if opened else sh.get(e, 0.0)
        es[e] = (s, opened)
        ids[e] = n + len(EP)
        mid = (V[e[0]] + V[e[1]]) / 2.0
        w = min(s, 1.0)
        EP.append(mid if opened else w * mid + (1.0 - w) * (V[e[0]] + V[e[1]] + fp[fs[0][0]] + fp[fs[1][0]]) / 4.0)
        ring[e[0]].append((e[1], s))
        ring[e[1]].append((e[0], s))
        if down(s) > 0:
            pairs += [(e[0], ids[e]), (e[1], ids[e])]
            vals += [down(s)] * 2
    if not smooth_corners:
        for e, (s, opened) in es.items():
            if opened:
                for v in e:
                    if len(faces[v]) == 1:
                        vsh[v] = FULL
    VP = V.copy()

    def place(v, r, ss):
        if r == 2:
            return V[v]
        if r == 1:
            return 0.75 * V[v] + sum(V[w] for w, s in ss if s > 0) / 8.0
        k = len(ss)
        return (fp[faces[v]].mean(axis=0) + np.mean([V[w] for w, _s in ss], axis=0) + (k - 2.0) * V[v]) / k
    rule = lambda ss, vs: 2 if vs > 0 or sum(s > 0 for _w, s in ss) > 2 else 1 if sum(s > 0 for _w, s in ss) == 2 else 0
    for v in range(n):
        if not faces[v]:
            continue
        ss, vs = ring[v], vsh[v]
        cs, vc = [(w, down(s)) for w, s in ss], down(vs)
        a, b = rule(ss, vs), rule(cs, vc)
        VP[v] = place(v, a, ss)
        if a != b:
            run = [s for (_w, s), (_x, c) in zip(ss, cs) if s > 0 >= c] + ([vs] if vs > 0 >= vc else [])
            w = min(1.0, sum(run) / len(run)) if run else 1.0
            VP[v] = w * VP[v] + (1.0 - w) * place(v, b, cs)
    G, org = [], []
    c0 = n + len(EP)
    for f, p in enumerate(polys):
        e = [ids[(min(a, b), max(a, b))] for a, b in zip(p, list(p[1:]) + [p[0]])]
        for j, a in enumerate(p):
            G.append([a, e[j], c0 + f, e[j - 1]])
            org.append(f)
    vc = np.concatenate([[down(s) for s in vsh], np.zeros(len(EP) + len(polys))])
    return Mesh(np.concatenate([VP, np.array(EP), fp]), G, (np.array(pairs, int).reshape(-1, 2), vals), vc, smooth_corners, org)


# --------------------------------------------------------------------------- the exact part
def regular(m):
    """Which face corners have a regular vertex [faces, 4] (a face with four of them is one bicubic polynomial), and for each
    half-edge whether the surface ends there."""
    end = (m.twin < 0) | (m.esharp[m.edge] >= FULL)
    h = np.arange(4 * len(m.F))
    prev = np.where(h % 4, h - 1, h + 3)
    nxt = np.where(h % 4 < 3, h + 1, h - 3)
    v = m.F.ravel()
    semi = np.zeros(len(m.V), bool)
    semi[m.ends[(m.esharp > 0) & (m.esharp < FULL)].ravel()] = True
    semi |= (m.vsharp > 0) & (m.vsharp < FULL)
    # one turn round each corner, over the edge that comes in
    left = lambda x, ok: np.where(ok & ~end[prev[x]], m.twin[prev[x]], -1)
    right = lambda x, ok: np.where(ok & ~end[x], nxt[m.twin[x]], -1)
    a, b = left(h, True), right(h, True)
    a2 = left(np.maximum(a, 0), a >= 0)
    closed4 = (a >= 0) & (b >= 0) & (a2 >= 0)
    a3 = left(np.maximum(a2, 0), a2 >= 0)
    a4 = left(np.maximum(a3, 0), a3 >= 0)
    inner = closed4 & (m.faces_at[v] == 4) & (a3 == b) & (a4 == h) & (m.nsharp[v] == 0) & (m.vsharp[v] == 0)
    crease = (m.nsharp[v] == 2) & (m.vsharp[v] == 0)
    b2 = right(np.maximum(b, 0), b >= 0)
    two = crease & (((a >= 0) & (b < 0) & (a2 < 0)) | ((b >= 0) & (a < 0) & (b2 < 0)))
    pinned = (m.vsharp[v] >= FULL) | (m.nsharp[v] > 2)
    one = pinned & (a < 0) & (b < 0)
    good = (inner | two | one) & ~semi[v]
    return good.reshape(-1, 4), end


def nets(m, faces, end):
    """The 4 x 4 CVs of regular faces: [i, j] with i along the edge 0 -> 1 and j along 0 -> 3."""
    nxt = lambda x: np.where(x % 4 < 3, x + 1, x - 3)
    prev = lambda x: np.where(x % 4, x - 1, x + 3)
    faces = np.asarray(faces, int)
    n, v = len(faces), m.F.ravel()
    C = np.full((n, 4, 4, m.V.shape[1]), np.nan)
    inner = [(1, 1), (2, 1), (2, 2), (1, 2)]
    step2 = [(1, 0), (0, 1), (-1, 0), (0, -1)]
    for (i, j), k in zip(inner, range(4)):
        C[:, i, j] = m.V[m.F[faces, k]]
    sides = np.stack([end[4 * faces + k] for k in range(4)], axis=1)
    for k in range(4):                                          # across each edge, then the vertex over the corner
        h = 4 * faces + k
        on = ~sides[:, k]
        t = m.twin[h[on]]
        (i, j), (di, dj) = inner[k], step2[k]
        oi, oj = dj, -di                                        # outwards: right of the edge's direction
        C[on, i + oi, j + oj] = m.V[v[nxt(nxt(t))]]
        C[on, i + di + oi, j + dj + oj] = m.V[v[prev(t)]]
        x = nxt(t)                                              # from the edge's start outwards
        both = np.zeros(n, bool)
        both[on] = ~end[x]
        both &= ~sides[:, k - 1]
        y = m.twin[nxt(m.twin[h[both]])]
        C[both, i + oi - di, j + oj - dj] = m.V[v[prev(y)]]
    # phantom rows where the surface ends
    for k, (row, a, b) in enumerate([((slice(None), slice(None), 0), 1, 2), ((slice(None), 3), 2, 1),
                                     ((slice(None), slice(None), 3), 2, 1), ((slice(None), 0), 1, 2)]):
        on = sides[:, k]
        X = C[:, :, a] if k % 2 == 0 else C[:, a]
        Y = C[:, :, b] if k % 2 == 0 else C[:, b]
        new = 2.0 * X - Y
        old = C[row]
        C[row] = np.where((on[:, None, None]) & np.isnan(old), new, old)
    for k in range(4):                                          # corners whose row was still missing when its side was done
        on = sides[:, k]
        X = C[:, :, 1 if k == 0 else 2] if k % 2 == 0 else C[:, 2 if k == 1 else 1]
        Y = C[:, :, 2 if k == 0 else 1] if k % 2 == 0 else C[:, 1 if k == 1 else 2]
        row = [(slice(None), slice(None), 0), (slice(None), 3), (slice(None), slice(None), 3), (slice(None), 0)][k]
        old = C[row]
        C[row] = np.where((on[:, None, None]) & np.isnan(old), 2.0 * X - Y, old)
    return C


def rectangles(m, ok, end, tries=400):
    """Rectangles of the faces `ok`, large ones first: grids of (face, turn), the turn: which of the face's edges runs along
    the grid's first direction."""
    left = ok.copy()
    twin = m.twin

    def grow(seed):
        G = [[(seed, 0)]]
        used = {seed}

        def over(cell, side):
            """the cell beyond a side (0: j - 1, 1: i + 1, 2: j + 1, 3: i - 1)"""
            f, t = cell
            h = 4 * f + (t + side) % 4
            if end[h]:
                return None
            g, e = divmod(int(twin[h]), 4)
            return (g, (e - (side + 2)) % 4) if left[g] and g not in used else None

        def line(cells, side, along):
            new = [over(c, side) for c in cells]
            if any(c is None for c in new) or len({c[0] for c in new}) < len(new):
                return None
            for p, q in zip(new, new[1:]):                      # they hang together
                h = 4 * p[0] + (p[1] + along) % 4
                if end[h] or int(twin[h]) // 4 != q[0]:
                    return None
            return new
        alive = [True] * 4
        while any(alive):
            for side in sorted(range(4), key=lambda s: -(len(G) if s % 2 == 0 else len(G[0]))):    # the longer sides first
                if not alive[side]:
                    continue
                cells = ([r[0] for r in G] if side == 0 else G[-1] if side == 1 else [r[-1] for r in G] if side == 2 else G[0])
                new = line(cells, side, 1 if side % 2 == 0 else 2)
                if new is None:
                    alive[side] = False
                    continue
                used.update(c[0] for c in new)
                if side == 0:
                    G = [[c] + r for c, r in zip(new, G)]
                elif side == 2:
                    G = [r + [c] for c, r in zip(new, G)]
                elif side == 1:
                    G = G + [new]
                else:
                    G = [new] + G
                break
        return G
    out = []
    while left.any():                                           # (the best of up to `tries` starts)
        free = np.flatnonzero(left)
        seeds = free if len(free) <= tries else free[np.linspace(0, len(free) - 1, tries).astype(int)]
        best, seen = None, set()
        for s in seeds:
            if int(s) in seen:
                continue
            G = grow(int(s))
            seen.update(c[0] for r in G for c in r)
            size = (len(G) * len(G[0]), min(len(G), len(G[0])))
            if best is None or size > best[0]:
                best = (size, G)
        out.append(best[1])
        left[[c[0] for r in best[1] for c in r]] = False
    return out


def turned(C, t):
    """A net seen from the face's edge t: [i, j] with i along that edge."""
    for _ in range(t % 4):
        C = np.swapaxes(C, 0, 1)[:, ::-1]
    return C


def clamp_matrix(spans):
    """From the uniform cubic CVs (spans + 3) to those of the clamped knot vector over the same spans."""
    k = [0.0] * 4 + [float(i) for i in range(1, spans)] + [float(spans)] * 4
    T = np.zeros((spans + 3, spans + 3))
    for r in range(spans + 3):
        args = k[r + 1:r + 4]
        s = min(max(int(math.floor(args[0])), 0), spans - 1)    # a span the CV reaches
        d = list(np.eye(4))                                     # de Boor, each level with its own knot
        for lv, x in enumerate(args, 1):
            for i in range(3, lv - 1, -1):
                w = (x - (s + i - 3)) / (4.0 - lv)
                d[i] = (1.0 - w) * d[i - 1] + w * d[i]
        T[r, s:s + 4] = d[3]
    return T, k


def grid_surface(m, G, C, where):
    """The exact B-spline of a rectangle: (CVs [nu, nv, 3], knots u, knots v)."""
    a, b = len(G), len(G[0])
    P = np.zeros((a + 3, b + 3, 3))
    for i, r in enumerate(G):
        for j, (f, t) in enumerate(r):
            P[i:i + 4, j:j + 4] = turned(C[where[f]], t)
    (Tu, ku), (Tv, kv) = clamp_matrix(a), clamp_matrix(b)
    return np.einsum("ia,jb,abk->ijk", Tu, Tv, P), ku, kv


def thin(P, k, deg=3, tol=1e-7):
    """Knots of the first direction that are not needed taken out (the surface moves less than tol): (CVs, knots)."""
    P, k = np.asarray(P, float), list(k)
    r = deg + 1
    while r < len(k) - deg - 1:
        u, n = k[r], len(P)
        # with one knot fewer: the CVs i <= r - deg - 1 stay, those from r on move down by one; between them solved from both ends
        lo, hi = r - deg, r - 1
        Q = P.copy()
        left, right = [P[lo - 1]], [P[hi + 1]]
        i, j = lo, hi
        while j - i > 0:
            ai = (u - k[i]) / (k[i + deg + 1] - k[i])
            aj = (u - k[j]) / (k[j + deg + 1] - k[j])
            left.append((P[i] - (1 - ai) * left[-1]) / ai)
            right.append((P[j] - aj * right[-1]) / (1 - aj))
            i, j = i + 1, j - 1
        if i == j:
            ai = (u - k[i]) / (k[i + deg + 1] - k[i])
            off = np.abs(P[i] - (ai * right[-1] + (1 - ai) * left[-1])).max()
            new = left[1:] + right[1:][::-1]
        else:
            off = np.abs(left[-1] - right[-1]).max()
            new = left[1:] + right[1:-1][::-1]
        if off <= tol:
            P = np.concatenate([Q[:lo], np.array(new).reshape((-1,) + P.shape[1:]), Q[hi + 1:]])
            del k[r]
            if len(P) != n - 1:
                raise ValueError("a knot could not be taken out")
        else:
            r += 1
    return P, k


# --------------------------------------------------------------------------- the faces beside star points
def crop(m, faces):
    """(the part of the mesh with these faces and all that touch them, where the faces are in it)"""
    near = np.zeros(len(m.V), bool)
    near[m.F[faces].ravel()] = True
    keep = np.flatnonzero(near[m.F].any(axis=1))
    used = np.unique(m.F[keep])
    new = -np.ones(len(m.V), int)
    new[used] = np.arange(len(used))
    on = np.flatnonzero((m.esharp > 0) & (new[m.ends] >= 0).all(axis=1))
    out = Mesh(m.V[used], new[m.F[keep]], (new[m.ends[on]], m.esharp[on]), m.vsharp[used], True, m.origin[keep])
    out.smooth_corners = m.smooth_corners
    return out, np.searchsorted(keep, faces)


def _ring_matrix(faces, closed, sharp, crease):
    """One subdivision of a vertex (0), its edges' ends (1 ..) and the faces' far corners, as a matrix."""
    ne = faces if closed else faces + 1
    n = 1 + ne + faces
    M, I = np.zeros((n, n)), np.eye(n)
    e, f = (lambda i: 1 + i % ne), (lambda i: 1 + ne + i % faces)
    fp = [(I[0] + I[e(i)] + I[e(i + 1)] + I[f(i)]) / 4.0 for i in range(faces)]
    for i in range(faces):
        M[f(i)] = fp[i]
    for i in range(ne):
        if i in sharp or (not closed and i in (0, faces)):
            M[e(i)] = (I[0] + I[e(i)]) / 2.0
        else:
            M[e(i)] = (I[0] + I[e(i)] + fp[i - 1] + fp[i % faces]) / 4.0
    if crease:
        M[0] = 0.75 * I[0] + (I[e(0)] + I[e(faces)]) / 8.0
    else:
        M[0] = (sum(fp) / faces + sum(I[e(i)] for i in range(ne)) / ne + (ne - 2.0) * I[0]) / ne
    return M


_STENCILS = {}


def stencils(faces, closed, sharp=(), crease=False):
    """Weights of the limit position and of two tangents at a vertex, over (vertex, edges' ends, far corners)."""
    key = (faces, closed, sharp, crease)
    if key not in _STENCILS:
        w, L = np.linalg.eig(_ring_matrix(*key).T)
        order = np.argsort(-w.real)
        L = L[:, order].real
        p = L[:, 0] / L[:, 0].sum()
        t = [L[:, i] - L[:, i].sum() * p for i in (1, 2)]       # (they sum to 0 but for rounding)
        _STENCILS[key] = p, t[0] / np.abs(t[0]).sum(), t[1] / np.abs(t[1]).sum()
    return _STENCILS[key]


def limit_at(m, h):
    """Limit position and normal (None: no tangent plane) at the start of half-edge h, seen from its face."""
    v = int(m.F.ravel()[h])
    nxt = lambda x: x + 1 if x % 4 < 3 else x - 3
    at = lambda x: m.F.ravel()[x]
    end = lambda x: at(nxt(x))
    if m.vsharp[v] > 0 or m.nsharp[v] > 2:
        return m.V[v].copy(), None
    out, closed = m.sector(h)
    dart = not closed and m.nsharp[v] == 1
    edges = [end(x) for x in out]
    if not closed and not dart:
        edges.append(at(out[-1] - 1 if out[-1] % 4 else out[-1] + 3))
    X = m.V[[v] + edges + [end(nxt(x)) for x in out]]
    p, a, b = stencils(len(out), closed or dart, (0,) if dart else (), not closed and not dart)
    n = np.cross(a @ X, b @ X)
    size = np.linalg.norm(n)
    if size < 1e-12 * max(np.ptp(X, axis=0).max(), 1e-300) ** 2:
        return p @ X, None
    E = X[1:1 + len(edges)] - X[0]
    turn = sum(np.cross(E[i], E[(i + 1) % len(E)]) for i in range(len(out)))      # the faces turn against the clock
    return p @ X, n / size * (1.0 if n @ turn >= 0 else -1.0)


def samples(m, faces, levels=3):
    """Limit points and normals of faces on a (2^levels + 1)^2 grid, [i, j] with i along the edge 0 -> 1: exact values
    (nan where there is no tangent plane, or where a partial crease is still there)."""
    n = len(faces)
    A, T = np.asarray(faces, int).reshape(n, 1, 1), np.zeros((n, 1, 1), int)
    m, at = crop(m, A.ravel())
    A = at.reshape(A.shape)
    for _ in range(levels):
        m = step(m)
        s = A.shape[1]
        B, U = np.zeros((n, 2 * s, 2 * s), int), np.zeros((n, 2 * s, 2 * s), int)
        for k, (i, j) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
            c = (T + k) % 4
            B[:, i::2, j::2], U[:, i::2, j::2] = 4 * A + c, (T - c) % 4
        m, at = crop(m, B.ravel())
        A, T = at.reshape(B.shape), U
    s = A.shape[1]
    good, end = regular(m)
    ok = good.all(axis=1)
    C = nets(m, A.ravel(), end)
    t = T.ravel()
    for k in (1, 2, 3):
        C[t == k] = _turn_all(C[t == k], k)
    C = C.reshape(n, s, s, 4, 4, 3)
    fine = ok[A]
    P, N = np.full((n, s + 1, s + 1, 3), np.nan), np.full((n, s + 1, s + 1, 3), np.nan)
    b, d = np.array([1.0, 4.0, 1.0]) / 6.0, np.array([-0.5, 0.0, 0.5])
    for i in (0, 1):
        for j in (0, 1):
            X = C[:, :, :, i:i + 3, j:j + 3]
            p = np.einsum("a,b,nstabk->nstk", b, b, X)
            q = np.cross(np.einsum("a,b,nstabk->nstk", d, b, X), np.einsum("a,b,nstabk->nstk", b, d, X))
            L = np.linalg.norm(q, axis=-1, keepdims=True)
            q = np.where(L > 0, q / np.maximum(L, 1e-300), np.nan)
            at = (slice(None), slice(i, i + s), slice(j, j + s))
            P[at] = np.where(fine[..., None], p, P[at])
            N[at] = np.where(fine[..., None], q, N[at])
    for x in np.argwhere(np.isnan(P[..., 0])):                  # the star points themselves
        q, i, j = (int(c) for c in x)
        a, c = min(i, s - 1), min(j, s - 1)
        k = {(0, 0): 0, (1, 0): 1, (1, 1): 2, (0, 1): 3}[(i - a, j - c)]
        h = 4 * int(A[q, a, c]) + (int(T[q, a, c]) + k) % 4
        p, nn = limit_at(m, h)
        P[q, i, j] = p
        if nn is not None:
            N[q, i, j] = nn
    return P, N


def _turn_all(C, t):
    for _ in range(t):
        C = np.swapaxes(C, 1, 2)[:, :, ::-1]
    return C


def bernstein(p, t):
    t = np.asarray(t, float)
    return np.stack([math.comb(p, i) * t ** i * (1.0 - t) ** (p - i) for i in range(p + 1)], axis=-1)


def dbernstein(p, t):
    B = bernstein(p - 1, t)
    D = np.zeros(B.shape[:-1] + (p + 1,))
    D[..., 1:] += p * B
    D[..., :-1] -= p * B
    return D


def _elevate(p, q):
    """Bezier CVs of degree p as degree q."""
    M = np.eye(p + 1)
    for d in range(p, q):
        E = np.zeros((d + 2, d + 1))
        for i in range(d + 2):
            if i:
                E[i, i - 1] = i / (d + 1.0)
            if i <= d:
                E[i, i] = 1.0 - i / (d + 1.0)
        M = E @ M
    return M


# uniform cubic B-spline segment -> Bezier of degree DEG
_SEGMENT = _elevate(3, DEG) @ (np.array([[1, 4, 1, 0], [0, 4, 2, 0], [0, 2, 4, 0], [0, 1, 4, 1]]) / 6.0)
_SIDES = [((slice(None), 0), (slice(None), 1), (slice(None), 2)), ((3,), (2,), (1,)),
          ((slice(None), 3), (slice(None), 2), (slice(None), 1)), ((0,), (1,), (2,))]


def _rows(net, side):
    """The three rows of CVs (degree DEG) along a side, exact where both its ends are regular; along i or j as the net."""
    out, on, inn = (net[s] for s in _SIDES[side])
    p, d1, d2 = (out + 4.0 * on + inn) / 6.0, (inn - out) / 2.0, out - 2.0 * on + inn
    c0, e1, e2 = _SEGMENT @ p, _SEGMENT @ d1, _SEGMENT @ d2
    c1 = c0 + e1 / DEG
    return c0, c1, 2.0 * c1 - c0 + e2 / (DEG * (DEG - 1.0))


def _border_row(m, h):
    """The cubic of a border or full crease along half-edge h as degree DEG, None where it is not one."""
    a, b = int(m.F.ravel()[h]), int(m.F.ravel()[h + 1 if h % 4 < 3 else h - 3])
    pts = []
    for v, w in ((a, b), (b, a)):
        if 0 < m.vsharp[v] < FULL or m.nsharp[v] != m.full[v]:
            return None
        if m.vsharp[v] >= FULL or m.nsharp[v] > 2:
            pts.append(2.0 * m.V[v] - m.V[w])
        elif m.nsharp[v] == 2:
            e = np.flatnonzero((m.ends == v).any(axis=1) & (m.esharp >= FULL))
            other = [int(x) for x in m.ends[e].ravel() if x not in (v, w)]
            if len(other) != 1:
                return None
            pts.append(m.V[other[0]])
        else:
            return None                                         # a crease that runs out
    return _SEGMENT @ np.array([pts[0], m.V[a], m.V[b], pts[1]])


def groups(m, faces, good, end):
    """The faces beside star points that hang together: sides (and creases that run out) with no exact rows join them."""
    at = {int(f): i for i, f in enumerate(faces)}
    root = list(range(len(faces)))

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x
    for f, i in at.items():
        for k in range(4):
            h = 4 * f + k
            if m.twin[h] < 0:
                continue
            if _border_row(m, h) is None if end[h] else not (good[f, k] and good[f, (k + 1) % 4]):
                g = at.get(int(m.twin[h]) // 4)
                if g is not None:
                    root[find(i)] = find(g)
    out = {}
    for i in range(len(faces)):
        out.setdefault(find(i), []).append(int(faces[i]))
    return list(out.values())


def _two_edges(m, faces):
    """How many inner points of these faces have only two edges."""
    v = np.unique(m.F[faces])
    ends = np.zeros(len(m.V), bool)
    ends[m.ends[m.open].ravel()] = True
    return int(((m.faces_at[v] == 2) & ~ends[v]).sum())


WN, WT = 3.0, 0.02                  # weights: tangent planes at the seams, position along the surface


def fit(m, faces, good, end, P, N, net):
    """The patches of one group, fitted together: (CVs [n, DEG + 1, DEG + 1, 3], largest distance square to the surface,
    largest angle between neighbours or to the subdivision surface's tangent plane there, degrees)."""
    p, n = DEG, len(faces)
    s = P.shape[1]
    t = np.linspace(0.0, 1.0, s)
    B, D = bernstein(p, t), dbernstein(p, t)
    at = {f: i for i, f in enumerate(faces)}
    line = [lambda a, r: (a, r), lambda a, r: (p - r, a), lambda a, r: (a, p - r), lambda a, r: (r, a)]   # a: along i or j
    ids = np.arange(n * (p + 1) ** 2).reshape(n, p + 1, p + 1)
    root = np.arange(ids.size)

    def find(x):
        while root[x] != x:
            x = root[x]
        return x
    seams = []
    for i, f in enumerate(faces):
        for k in range(4):
            tw = int(m.twin[4 * f + k])
            if tw < 0 or tw // 4 not in at:
                continue
            j, e = at[tw // 4], tw % 4
            back = (k in (0, 1)) == (e in (0, 1))               # both run the same way round: opposite along the edge
            for a in range(p + 1):
                x, y = find(ids[i][line[k](a, 0)]), find(ids[j][line[e](p - a if back else a, 0)])
                root[max(x, y)] = min(x, y)
            if not end[4 * f + k] and (i, k) < (j, e):
                seams.append((i, k, j, e, back))
    flat = np.array([find(x) for x in range(ids.size)])
    names, ids = np.unique(flat, return_inverse=True)
    ids = ids.reshape(n, p + 1, p + 1)
    fixed, count = np.zeros((len(names), 3)), np.zeros(len(names))
    rank = np.zeros(len(names), int)
    for i, f in enumerate(faces):
        for k in range(4):
            h = 4 * f + k
            if good[f, k] and good[f, (k + 1) % 4]:
                rows, r0 = _rows(net[i], k), 2
            elif end[h]:
                row = _border_row(m, h)
                if row is None:
                    continue
                rows, r0 = [row if k in (0, 1) else row[::-1]], 1
            else:
                continue
            for r, row in enumerate(rows):
                for a in range(p + 1):
                    q = ids[i][line[k](a, r)]
                    if r0 > rank[q]:
                        fixed[q], count[q], rank[q] = 0.0, 0.0, r0
                    if r0 == rank[q]:
                        fixed[q] += row[a]
                        count[q] += 1.0
    known = count > 0
    X = np.zeros((len(names), 3))
    X[known] = fixed[known] / count[known][:, None]
    if not known.all():                                         # normal equations, patch by patch
        q = (p + 1) ** 2
        W = np.einsum("ai,bj->abij", B, B).reshape(s * s, q)
        has = ~np.isnan(N[..., 0])
        nz = np.nan_to_num(N)
        wt = np.where(has, WT, 1.0)
        rim = [(slice(None), 0), (-1,), (slice(None), -1), (0,)]
        for i, f in enumerate(faces):
            for k in range(4):
                if end[4 * f + k]:
                    wt[i][rim[k]] = 1.0
        # sum over the samples of W W^T (n n^T + wt^2 I)
        K = (nz[..., :, None] * nz[..., None, :] + (wt ** 2)[..., None, None] * np.eye(3)).reshape(n, s * s, 3, 3)
        A = np.zeros((n, 3, q, 3, q))
        for k in range(3):
            for j in range(k, 3):
                A[:, k, :, j] = W.T @ (K[:, :, k, j, None] * W)
                A[:, j, :, k] = A[:, k, :, j]
        r = np.swapaxes(W.T @ (K @ P.reshape(n, s * s, 3, 1))[..., 0], 1, 2)
        ea, eb = D[0], D[-1]
        cross = [np.einsum("ai,j->aij", B, ea), np.einsum("i,aj->aij", eb, B), np.einsum("ai,j->aij", B, eb),
                 np.einsum("i,aj->aij", ea, B)]
        for i, k, j, e, _back in seams:
            for x, side in ((i, k), (j, e)):
                J = (nz[x][rim[side]][:, :, None] * (WN * cross[side].reshape(s, 1, q))).reshape(s, 3 * q)
                A[x] += (J.T @ J).reshape(3, q, 3, q)
        A, r = A.reshape(n, 3 * q, 3 * q), r.reshape(n, 3 * q)
        A[:, np.arange(3 * q), np.arange(3 * q)] += 1e-10
        # CVs that one patch has for itself are taken out first; what is left are the seams
        uses = np.bincount(ids.ravel(), minlength=len(names))
        shared = np.flatnonzero(~known & (uses > 1))
        col = -np.ones(len(names), int)
        col[shared] = np.arange(len(shared))
        ns = len(shared)
        H, g, back = np.zeros((3 * ns, 3 * ns)), np.zeros(3 * ns), []
        for i in range(n):
            d = ids[i].ravel()
            fix, own = known[d], ~known[d] & (uses[d] == 1)
            f3, o3, s3 = np.tile(fix, 3), np.tile(own, 3), np.tile(~fix & ~own, 3)
            v = r[i] - A[i][:, f3] @ X[d[fix]].T.ravel()
            c = (col[d[~fix & ~own]] + np.arange(3)[:, None] * ns).ravel()
            As, Ao = A[i][np.ix_(s3, s3)], A[i][np.ix_(o3, s3)]
            Y = np.linalg.solve(A[i][np.ix_(o3, o3)], np.column_stack([Ao, v[o3]]))
            H[np.ix_(c, c)] += As - Ao.T @ Y[:, :-1]
            g[c] += v[s3] - Ao.T @ Y[:, -1]
            back.append((d[own], c, Y))
        x = np.linalg.solve(H, g) if ns else g
        X[shared] = x.reshape(3, ns).T
        for d, c, Y in back:
            X[d] = (Y[:, -1] - Y[:, :-1] @ x[c]).reshape(3, -1).T
    C = X[ids]
    S = np.einsum("ai,bj,nijk->nabk", B, B, C)
    gap = float(np.nanmax(np.abs(((S - P) * np.nan_to_num(N)).sum(axis=-1)))) if n else 0.0
    u = np.linspace(0.0, 1.0, 33)
    Bu, Du = bernstein(p, u), dbernstein(p, u)
    e0, e1 = Bu[:1], Bu[-1:]
    d0, d1 = Du[:1], Du[-1:]

    def normals(i, side):
        a, b, da, db = [(Bu, e0, Du, d0), (e1, Bu, d1, Du), (Bu, e1, Du, d1), (e0, Bu, d0, Du)][side]
        q = np.cross(np.einsum("ai,bj,ijk->abk", da, b, C[i]), np.einsum("ai,bj,ijk->abk", a, db, C[i])).reshape(-1, 3)
        L = np.linalg.norm(q, axis=1, keepdims=True)
        return np.where(L > 1e-3 * L.max(), q / np.maximum(L, 1e-300), 0.0)      # (none in a corner of 180 degrees)
    angle = 0.0
    for i, k, j, e, back in seams:
        a, b = normals(i, k), normals(j, e)
        x = np.linalg.norm(np.cross(a, b[::-1] if back else b), axis=1)
        angle = max(angle, float(np.degrees(np.arcsin(np.clip(x, 0.0, 1.0))).max()))
    return C, gap, angle


# --------------------------------------------------------------------------- all of it
def convert(V, polys, creases=None, corners=None, smooth_corners=False, picked=None, tol=1e-5, angle=0.1, levels=3, most=48,
            again=None, each=False):
    """The limit surface of a cage as NURBS. creases: (pairs of vertices, sharpnesses), corners: sharpness of the vertices,
    picked: the faces wanted (all; patches at a star point are solved with all its faces, so areas converted one by one meet), tol: distance allowed for the fitted patches, angle: degrees at their seams, levels: how
    often the faces beside star points may be subdivided. Returns a dict: surfaces: [(du, dv, ku, kv, CVs [nu, nv, 3])],
    kind: "exact" / "fit" of each, faces: the cage's faces of each, gap, angle: the largest left (over: how many groups are
    over a limit), flat: points with two edges only (the patches are flat angles there, no tangent plane of their own),
    each: one surface per face, as Alias (else the largest rectangles of faces); again: per level the faces that were subdivided again; given back as `again`, the same cage in another shape gets the same
    surfaces."""
    polys = [list(p) for p in polys]
    if creases is not None:
        s = np.asarray(creases[1], float)
        creases = (creases[0], np.where(s > 5.0, FULL, s))       # (5 steps: a radius of 1/32 of a face)
    want = np.ones(len(polys), bool)
    if picked is not None:
        want[:] = False
        want[np.asarray(picked, int)] = True
    if all(len(p) == 4 for p in polys):
        m, coarse = Mesh(V, polys, creases, corners, smooth_corners), False
    else:
        m, coarse = quads(V, polys, creases, corners, smooth_corners), True
    out = {"surfaces": [], "kind": [], "faces": [], "gap": 0.0, "angle": 0.0, "over": 0, "flat": 0, "again": []}
    emit = want[m.origin]                                       # the faces to hand out, among those looked at
    zone = np.ones(len(m.F), bool)
    depth = 0
    while True:
        good, end = regular(m)
        ok = good.all(axis=1)
        exact = np.flatnonzero(ok & emit)
        if len(exact):
            C = nets(m, exact, end)
            where = -np.ones(len(m.F), int)
            where[exact] = np.arange(len(exact))
            if not each:
                grids = rectangles(m, ok & emit, end)
            elif not depth:
                grids = [[[(int(f), 0)]] for f in exact]
            else:                                               # (parts of a face at a star point: gathered inside that face)
                grids = [G for o in np.unique(m.origin[exact]) for G in rectangles(m, ok & emit & (m.origin == o), end)]
            for G in grids:
                X, ku, kv = grid_surface(m, G, C, where)
                if coarse or depth:
                    X, ku = thin(X, ku)
                    Y, kv = thin(np.swapaxes(X, 0, 1), kv)
                    X = np.swapaxes(Y, 0, 1)
                out["surfaces"].append((3, 3, ku, kv, X))
                out["kind"].append("exact")
                out["faces"].append(sorted({int(m.origin[c[0]]) for r in G for c in r}))
        rest = np.flatnonzero(zone & ~ok) if (emit & ~ok).any() else ()
        repeat, told = [], None if again is None else set(again[depth]) if depth < len(again) else set()
        if len(rest):
            semi = np.zeros(len(m.V), bool)
            semi[m.ends[(m.esharp > 0) & (m.esharp < FULL)].ravel()] = True
            semi |= (m.vsharp > 0) & (m.vsharp < FULL)
            todo = []
            for g in groups(m, rest, good, end):
                if not emit[g].any():
                    continue
                more = semi[m.F[g]].any() or (g[0] in told if told is not None else len(g) > most and depth < levels)
                (repeat if more else todo).append(g)
            if todo:
                P, N = samples(m, np.concatenate(todo))
                net = nets(m, np.concatenate(todo), end)
                i = 0
                for g in todo:
                    C, gap, ang = fit(m, g, good, end, P[i:i + len(g)], N[i:i + len(g)], net[i:i + len(g)])
                    i += len(g)
                    flat = _two_edges(m, g)
                    if told is None and (gap > tol or (ang > angle and not flat)) and depth < levels:
                        repeat.append(g)
                        continue
                    if flat:
                        out["flat"] += flat
                        ang = 0.0
                    out["over"] += gap > tol or ang > angle
                    out["gap"], out["angle"] = max(out["gap"], gap), max(out["angle"], ang)
                    for f, c in zip(g, C):
                        if not emit[f]:
                            continue
                        k = [0.0] * (DEG + 1) + [1.0] * (DEG + 1)
                        out["surfaces"].append((DEG, DEG, k, list(k), c))
                        out["kind"].append("fit")
                        out["faces"].append([int(m.origin[f])])
        if not repeat:
            return out
        faces = np.array(sorted(f for g in repeat for f in g))
        out["again"].append(faces.tolist())
        out_of = emit[faces]
        m, at = crop(m, faces)
        m = step(m)
        zone, emit = np.zeros(len(m.F), bool), np.zeros(len(m.F), bool)
        zone[(4 * at[:, None] + np.arange(4)).ravel()] = True
        emit[(4 * at[out_of, None] + np.arange(4)).ravel()] = True
        depth += 1
