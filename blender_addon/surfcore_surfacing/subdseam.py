# SPDX-License-Identifier: GPL-3.0-or-later
"""The border of a subdivision surface laid along a curve or a surface's edge (plain numpy, no Blender; the tools: subdalign.py).

Along the border the limit surface is linear in the cage's vertices: `operators` gives the weights of its position and first and
second derivatives at samples along the border's edges (`subdnurbs.nets`; faces at star points are subdivided until their
part along the border is regular). `solve` moves the rows of vertices at the border so that these meet a target (`Edge`):
position (level 0), its tangent plane (1), its curvature across the border (2), all borders of a mesh together, by least
squares, with as little change of the cage as that takes.

An open border of a Catmull-Clark surface has no curvature square to it in the direction its faces run (the row beyond it mirrors
the first one: the second derivative across is 0). Level 2 therefore needs a row of faces beyond the border: subdalign.py
puts one there and keeps it out of the display.
"""
import numpy as np

from . import subdnurbs as sn

LEVELS = 5                  # star points: how often the faces at the border are subdivided for the samples


# --------------------------------------------------------------------------- the limit surface along the border
def _basis(u):
    """The uniform cubic B-spline's four functions at u in 0 .. 1, their first and second derivatives."""
    v = 1.0 - u
    return (np.array([v ** 3, 3 * u ** 3 - 6 * u ** 2 + 4, -3 * u ** 3 + 3 * u ** 2 + 3 * u + 1, u ** 3]) / 6.0,
            np.array([-v * v, 3 * u * u - 4 * u, -3 * u * u + 2 * u + 1, u * u]) / 2.0,
            np.array([v, 3 * u - 2, -3 * u + 1, u]))


def operators(polys, count, creases, corners, smooth, run, us=(0.0, 0.25, 0.5, 0.75, 1.0)):
    """The limit surface along edges of a cage, as weights over its vertices.
    polys, creases, corners, smooth: as subdnurbs.convert takes them (count: how many vertices there are);
    run: [(face, a, b)], the edge a -> b of the face (in the face's direction) each.
    Returns a dict: k (which edge), u (where on it), w (its share of an edge), W [6, samples, verts] (position, derivative along
    the edge, into the face, second ones: along, mixed, into the face; all per edge length 1), verts (the cage's vertices),
    lost: the share of the edges no sample stands for (right at star points)."""
    at = {v for f, _a, _b in run for v in polys[f]}
    near = [f for f, p in enumerate(polys) if any(v in at for v in p)]
    verts = sorted({v for f in near for v in polys[f]})
    new = {v: i for i, v in enumerate(verts)}
    F, place = [[new[v] for v in polys[f]] for f in near], {f: i for i, f in enumerate(near)}
    cr = None
    if creases is not None:
        on = [(new[int(a)], new[int(b)], s) for (a, b), s in zip(creases[0], creases[1]) if int(a) in new and int(b) in new]
        cr = (np.array([c[:2] for c in on], int).reshape(-1, 2), np.array([c[2] for c in on], float))
    co = None if corners is None else np.asarray(corners, float)[verts]
    I = np.eye(len(verts))
    todo = []                                                   # (half-edge, which edge, from, to)
    if all(len(p) == 4 for p in F):
        m = sn.Mesh(I, F, cr, co, smooth)
        for i, (f, a, _b) in enumerate(run):
            todo.append((4 * place[f] + polys[f].index(a), i, 0.0, 1.0))
    else:
        m = sn.quads(I, F, cr, co, smooth)
        first = np.concatenate([[0], np.cumsum([len(p) for p in F])])
        for i, (f, a, _b) in enumerate(run):
            j, n = polys[f].index(a), len(polys[f])
            c = int(first[place[f]])
            todo += [(4 * (c + j), i, 0.0, 0.5), (4 * (c + (j + 1) % n) + 3, i, 0.5, 1.0)]
    rows, ks, uu, ww, lost = [], [], [], [], 0.0
    for level in range(LEVELS + 1):
        good, end = sn.regular(m)
        ok = good.all(axis=1)
        now = [t for t in todo if ok[t[0] // 4]]
        todo = [t for t in todo if not ok[t[0] // 4]]
        if now:
            C = sn.nets(m, [t[0] // 4 for t in now], end)
            for (h, i, lo, hi), X in zip(now, C):
                X, z = sn.turned(X, h % 4), hi - lo
                b0, b1, b2 = _basis(0.0)
                for u in us if z == 1.0 else (0.0, 0.5, 1.0):
                    a0, a1, a2 = _basis(u)
                    rows.append([np.einsum("i,j,ijk->k", a, b, X) * f for a, b, f in (
                        (a0, b0, 1.0), (a1, b0, 1.0 / z), (a0, b1, 1.0 / z), (a2, b0, z ** -2), (a1, b1, z ** -2), (a0, b2, z ** -2))])
                    ks.append(i)
                    uu.append(lo + u * z)
                    ww.append(z * (0.5 if u in (0.0, 1.0) else 1.0) / (len(us) - 1 if z == 1.0 else 2))
        if not todo:
            break
        if level == LEVELS:
            lost = sum(hi - lo for _h, _i, lo, hi in todo) / len(run)
            break
        fs = np.unique([t[0] // 4 for t in todo])
        m, _w = sn.crop(m, fs)
        back = {int(f): int(i) for f, i in zip(fs, _w)}
        m = sn.step(m)
        kids = []
        for h, i, lo, hi in todo:
            f, j = back[h // 4], h % 4
            mid = 0.5 * (lo + hi)
            kids += [(4 * (4 * f + j), i, lo, mid), (4 * (4 * f + (j + 1) % 4) + 3, i, mid, hi)]
        todo = kids
    order = np.lexsort((uu, ks))
    W = np.array(rows).transpose(1, 0, 2)[:, order] if rows else np.zeros((6, 0, len(verts)))
    return {"k": np.array(ks, int)[order], "u": np.array(uu)[order], "w": np.array(ww)[order], "W": W, "verts": np.array(verts), "lost": lost}


# --------------------------------------------------------------------------- what the border is laid along
def limits(polys, V, creases, corners, smooth, verts):
    """The limit positions of these vertices as weights over all: (positions, matrix [len(verts), len(V)])."""
    from . import subdnurbs as sn
    at = {int(v): [] for v in verts}
    for f, p in enumerate(polys):
        for v in p:
            if v in at:
                at[v].append(f)
    sharp = {} if creases is None else {tuple(sorted(map(int, e))): float(s) for e, s in zip(np.asarray(creases[0]).reshape(-1, 2), creases[1])}
    W = np.zeros((len(verts), len(V)))
    for i, v in enumerate(map(int, verts)):
        near = [polys[f] for f in at[v]]
        if not near:
            W[i, v] = 1.0
            continue
        ids = sorted({w for p in near for w in p})
        no = {w: j for j, w in enumerate(ids)}
        cr = [(e, s) for e, s in ((tuple(sorted((v, w))), sharp.get(tuple(sorted((v, w))), 0.0)) for w in ids if w != v) if s > 0]
        m = sn.quads(np.eye(len(ids)), [[no[w] for w in p] for p in near], ([(no[a], no[b]) for (a, b), _s in cr], [s for _e, s in cr]) if cr else None,
                     None if corners is None else np.asarray(corners, float)[ids], smooth)
        for _ in range(12):                                     # (a crease that runs out: until it has)
            here = m.esharp[((m.ends == no[v]).any(axis=1)) & ~m.open]
            if not ((here > 0) & (here < sn.FULL)).any() and not 0 < m.vsharp[no[v]] < sn.FULL:
                break
            m = sn.step(m)
            F = m.F[(m.F == no[v]).any(axis=1)]                 # (only what is around the vertex goes on)
            keep = np.unique(F)
            new = np.full(len(m.V), -1)
            new[keep] = np.arange(len(keep))
            on = (new[m.ends] >= 0).all(axis=1) & (m.esharp > 0) & ~m.open
            m, no = sn.Mesh(m.V[keep], new[F], (new[m.ends[on]], m.esharp[on]), m.vsharp[keep], m.smooth_corners), {v: int(new[no[v]])}
        W[i, ids] = _limit_row(m, no[v])
    return W @ V, W


def _limit_row(m, v):
    from . import subdnurbs as sn
    if m.vsharp[v] > 0 or m.nsharp[v] > 2:
        return m.V[v]
    F = m.F.ravel()
    h = np.flatnonzero(F == v)
    nxt = lambda x: x + 1 if x % 4 < 3 else x - 3
    out, closed = max((m.sector(int(x)) for x in h), key=lambda r: len(r[0]))
    dart = not closed and m.nsharp[v] == 1
    edges = [F[nxt(x)] for x in out]
    if not closed and not dart:
        edges.append(F[out[-1] - 1 if out[-1] % 4 else out[-1] + 3])
    p, _a, _b = sn.stencils(len(out), closed or dart, (0,) if dart else (), not closed and not dart)
    return p @ m.V[[v] + edges + [F[nxt(nxt(x))] for x in out]]


def to_limits(polys, cage, Y, creases, corners, smooth, own, aim):
    """The own vertices `own` moved, the others not, until their limit positions are aim(the limit positions now)."""
    V = cage.points(Y)
    first = {}
    for w, i in enumerate(cage.source):                         # the vertex of the cage that is the mesh's own one
        i = int(i)
        d = float(np.linalg.norm(V[w] - Y[i]))
        if i not in first or d < first[i][0]:
            first[i] = (d, w)
    verts = [first[int(i)][1] for i in own]
    X, W = limits(polys, V, creases, corners, smooth, verts)
    R = aim(X) - X
    k = len(own)
    if np.allclose(cage.L, np.eye(3)):
        A = np.zeros((k, k))
        no = {int(i): j for j, i in enumerate(own)}
        for w, i in enumerate(cage.source):
            if int(i) in no:
                A[:, no[int(i)]] += W[:, w]
        D = np.linalg.lstsq(A, R, rcond=1e-9)[0]
    else:                                                       # (a Mirror: its images move along)
        A = np.zeros((3 * k, 3 * k))
        no = {int(i): j for j, i in enumerate(own)}
        for w, i in enumerate(cage.source):
            if int(i) in no and W[:, w].any():
                j = no[int(i)]
                A[:, 3 * j:3 * j + 3] += (W[:, w][:, None, None] * cage.L[w][None]).reshape(3 * k, 3)
        D = np.linalg.lstsq(A, R.ravel(), rcond=1e-9)[0].reshape(k, 3)
    Y = Y.copy()
    Y[own] += D
    return Y


class Edge:
    """A curve as dense points P, or a surface's edge: with the surface's normal N, the direction O in its tangent plane square
    to the edge and away from the surface, and its second fundamental form H (3 x 3: the normal curvature along a unit vector d
    is d H d). `exact(s)`: the exact points at places s (in table rows), t: the curve's own parameter of each row."""

    def __init__(self, P, t=None, N=None, O=None, H=None, exact=None):
        self.P = np.asarray(P, float)
        n = len(self.P)
        d = np.linalg.norm(np.diff(self.P, axis=0), axis=1)
        self.length = float(d.sum())
        if n < 3 or self.length <= 0.0:
            raise ValueError("the edge has no length")
        self.closed = bool(np.linalg.norm(self.P[0] - self.P[-1]) < 1e-6 * self.length)
        self.t = np.linspace(0.0, 1.0, n) if t is None else (np.asarray(t, float) - t[0]) / (t[-1] - t[0])
        self.arc = np.concatenate([[0.0], np.cumsum(d)]) / self.length
        T = np.gradient(self.P, self.arc, axis=0)
        T[0] = 2.0 * (self.P[1] - self.P[0]) / (self.arc[1] - self.arc[0]) - T[1]
        T[-1] = 2.0 * (self.P[-1] - self.P[-2]) / (self.arc[-1] - self.arc[-2]) - T[-2]
        self.T = T / np.linalg.norm(T, axis=1)[:, None]
        self.N, self.O, self.H, self._exact = N, O, H, exact

    def _mix(self, A, s):
        i = np.clip(np.floor(s).astype(int), 0, len(self.P) - 2)
        f = (s - i).reshape((-1,) + (1,) * (A.ndim - 1))
        return A[i] * (1.0 - f) + A[i + 1] * f

    def foot(self, X):
        """(the place of the nearest point, -1 / 1 where X lies beyond the start / the end, else 0, how far beyond)"""
        X, P = np.asarray(X, float), self.P
        a, ab = P[:-1], np.diff(P, axis=0)
        L = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300)
        s, out = np.zeros(len(X)), np.zeros(len(X))
        side = np.zeros(len(X), int)
        for lo in range(0, len(X), 256):                        # (in blocks: samples x table)
            Y = X[lo:lo + 256]
            r = np.einsum("nij,ij->ni", Y[:, None] - a[None], ab) / L
            f = np.clip(r, 0.0, 1.0)
            d = np.linalg.norm(a[None] + ab[None] * f[..., None] - Y[:, None], axis=2)
            j = d.argmin(axis=1)
            q = np.arange(len(Y))
            s[lo:lo + 256] = j + f[q, j]
            if not self.closed:
                b0 = np.einsum("ij,j->i", Y - P[0], self.T[0])
                b1 = np.einsum("ij,j->i", Y - P[-1], self.T[-1])
                before, after = (s[lo:lo + 256] <= 0.0) & (b0 < 0), (s[lo:lo + 256] >= len(P) - 1) & (b1 > 0)
                side[lo:lo + 256] = np.where(before, -1, np.where(after, 1, 0))
                out[lo:lo + 256] = np.where(before, -b0, np.where(after, b1, 0.0))
        return s, side, out

    def nearest(self, X):
        """foot's places, exact: on the curve itself, not on the table's chords."""
        s, h, top = self.foot(X)[0], 1.0, len(self.P) - 1.0
        if self._exact is None:
            return s
        X = np.asarray(X, float)
        for _ in range(7):
            G = np.clip(s[:, None] + np.linspace(-h, h, 9)[None], 0.0, top)
            d = np.linalg.norm(self._exact(G.ravel()).reshape(len(X), 9, 3) - X[:, None], axis=2)
            s, h = G[np.arange(len(X)), d.argmin(axis=1)], h / 3.0
        return s

    def at(self, s):
        """Q, T, N, O, H there (the last three None for a curve)."""
        Q = self._exact(s) if self._exact is not None else self._mix(self.P, s)
        T = self._mix(self.T, s)
        T /= np.linalg.norm(T, axis=1)[:, None]
        if self.N is None:
            return Q, T, None, None, None
        N = self._mix(self.N, s)
        N /= np.linalg.norm(N, axis=1)[:, None]
        O = np.cross(N, T)
        O *= np.sign(np.einsum("ij,ij->i", O, self._mix(self.O, s)))[:, None]
        return Q, T, N, O, self._mix(self.H, s)

    def spread(self, f, how):
        """The places at the shares f (0 .. 1) of the edge: by its parameter, or by its arc length (even steps, as Alias 2027.1)."""
        g = self.arc if how == "ARC" else self.t
        return np.interp(np.mod(f, 1.0) if self.closed else np.clip(f, 0.0, 1.0), g, np.arange(len(g)))


# --------------------------------------------------------------------------- the cage
WT, WP, REF = 0.05, 1.0, 0.004          # weights: the wanted place along the edge, end points, staying where the vertices are


def _square(T):
    """Two directions square to each T."""
    e = np.eye(3)[np.abs(T).argmin(axis=1)]
    A = np.cross(T, e)
    A /= np.linalg.norm(A, axis=1)[:, None]
    return A, np.cross(T, A)


class Cage:
    """Which own vertex each vertex of the cage is, and its place L y + t from it (modifiers before the subdivision: Mirror)."""

    def __init__(self, n, source=None, L=None, t=None):
        self.source = np.arange(n) if source is None else np.asarray(source, int)
        self.plain = L is None
        self.L = np.tile(np.eye(3), (len(self.source), 1, 1)) if L is None else L
        self.t = np.zeros((len(self.source), 3)) if t is None else t

    def points(self, Y):
        return Y[self.source] if self.plain else np.einsum("cij,cj->ci", self.L, Y[self.source]) + self.t


def _blocks(A, r):
    """A x = r for a symmetric positive A that ties each vertex (three rows) to a few others only: the vertices in layers of
    neighbours, each layer tied to the ones beside it, solved layer by layer (300 border edges: 0.02 s in place of 0.6 s)."""
    n = len(r) // 3
    on = np.abs(A).reshape(n, 3, n, 3).max(axis=(1, 3)) > 0.0
    left, layers = np.ones(n, bool), []
    while left.any():
        i = np.flatnonzero(left)
        now = i[[on[i].sum(axis=1).argmin()]]
        while len(now):
            layers.append((3 * now[:, None] + np.arange(3)).ravel())
            left[now] = False
            now = np.flatnonzero(on[now].any(axis=0) & left)
    D, b = [A[np.ix_(c, c)] for c in layers], [r[c] for c in layers]
    for j in range(1, len(layers)):
        U = A[np.ix_(layers[j - 1], layers[j])]
        X = np.linalg.solve(D[j - 1], np.column_stack([U, b[j - 1]]))
        D[j] = D[j] - U.T @ X[:, :-1]
        b[j] = b[j] - U.T @ X[:, -1]
    x = np.zeros(len(r))
    for j in range(len(layers) - 1, -1, -1):
        c = b[j]
        if j + 1 < len(layers):
            c = c - A[np.ix_(layers[j], layers[j + 1])] @ x[layers[j + 1]]
        x[layers[j]] = np.linalg.solve(D[j], c)
    return x


def solve(groups, cage, Y, free, turns=8):
    """The own vertices with the border on its targets. groups: dicts ops, edge (Edge), level, want (places the samples go to, or
    None: the nearest), pull [(sample, place)] (ends that go to a point), rows (`references`); free: the own vertices that move;
    Y: all of them, [n, 3]."""
    Y = np.array(Y, float)
    free = np.asarray(sorted(free), int)
    col = -np.ones(len(Y), int)
    col[free] = np.arange(len(free))
    ref, tie = references(groups, cage, Y, free)
    Y[free] = ref[free]
    n = len(free)
    for turn in range(turns):
        A, r = np.zeros((3 * n, 3 * n)), np.zeros(3 * n)
        V = cage.points(Y)

        def add(M, dirs, rhs, w):
            """rows: dirs . (M V) = rhs, weights w; M may be a list of (weights, directions)"""
            J = np.zeros((len(rhs), n, 3))
            res = np.array(rhs, float)
            for m_, d_ in (M if dirs is None else [(M, dirs)]):
                res -= np.einsum("ij,ij->i", d_, m_ @ V[vs])
                on = cs >= 0
                R = m_[:, on, None] * (d_[:, None, :] if cage.plain else np.einsum("cij,si->scj", cage.L[vs[on]], d_))
                if one:
                    J[:, cs[on]] += R
                else:
                    np.add.at(J.transpose(1, 0, 2), cs[on], R.transpose(1, 0, 2))
            rows.append((k, J * w[:, None, None], res * w))
        for g in groups:
            rows, k = [], g["ops"]["k"]
            o, W = g["ops"], g["ops"]["W"]
            vs = o["verts"]
            cs = col[cage.source[vs]]
            one = len(set(cs[cs >= 0].tolist())) == int((cs >= 0).sum())
            X = W[0] @ V[vs]
            s, _side, _out = g["edge"].foot(X)
            Q, T, N, O, H = g["edge"].at(s)
            w = np.sqrt(o["w"])
            a, b = (N, O) if N is not None else _square(T)
            add(W[0], a, np.einsum("ij,ij->i", a, Q), w)
            add(W[0], b, np.einsum("ij,ij->i", b, Q), w)
            if g.get("want") is not None:
                add(W[0], T, np.einsum("ij,ij->i", T, g["edge"].at(g["want"])[0]), WT * w)
            for i, place in g.get("pull", ()):
                q, t = g["edge"].at(np.array([place]))[:2]
                k = g["ops"]["k"][[i]]
                add(W[0][[i]], t, np.einsum("ij,ij->i", t, q), np.array([WP]))
                k = g["ops"]["k"]
            if g["level"] >= 1:
                add(W[2], N, np.zeros(len(s)), w)
            if g["level"] >= 2:
                D = W[2] @ V[vs]
                HD = np.einsum("sij,sj->si", H, D)
                add([(W[5], N), (W[2], -2.0 * HD)], None, -np.einsum("ij,ij->i", D, HD), 0.5 * w)
            k = np.concatenate([x[0] for x in rows])            # edge by edge: each hangs on a few vertices only
            J, res = np.concatenate([x[1] for x in rows]), np.concatenate([x[2] for x in rows])
            order = np.argsort(k, kind="stable")
            at = np.searchsorted(k[order], np.arange(k.max() + 2))
            for lo, hi in zip(at, at[1:]):
                Jk = J[order[lo:hi]]
                use = np.flatnonzero(Jk.any(axis=(0, 2)))
                Jk, c = Jk[:, use].reshape(hi - lo, -1), (3 * use[:, None] + np.arange(3)).ravel()
                A[np.ix_(c, c)] += Jk.T @ Jk
                r[c] += Jk.T @ res[order[lo:hi]]
        last = turn >= turns // 2                               # (first from the wanted places, then from where they are)
        for i in free:
            c = 3 * col[i]
            A[c:c + 3, c:c + 3] += REF ** 2 * np.eye(3)
            if not last:
                r[c:c + 3] += REF ** 2 * (ref[i] - Y[i])
        for i, p, q in tie:                                     # a row beyond the border: the mirrored first row, but for the curvature
            res = 2.0 * Y[p] - Y[q] - Y[i]
            for x, f in ((i, 1.0), (p, -2.0), (q, 1.0)):
                if col[x] >= 0:
                    r[3 * col[x]:3 * col[x] + 3] += REF ** 2 * f * res
                    for y, h in ((i, 1.0), (p, -2.0), (q, 1.0)):
                        if col[y] >= 0:
                            A[3 * col[x]:3 * col[x] + 3, 3 * col[y]:3 * col[y] + 3] += REF ** 2 * f * h * np.eye(3)
        step = _blocks(A, r).reshape(-1, 3)
        Y[free] += step
        Y[free] = _on_plane(cage, Y, free)
        if last and np.abs(step).max(initial=0.0) < 1e-9 * max(float(np.ptp(Y[free], axis=0).max()), 1e-300):
            break
    return Y


def _on_plane(cage, Y, free):
    """Vertices the Mirror keeps on its plane stay on it."""
    out = Y[free].copy()
    if not cage.plain:
        at = {int(v): i for i, v in enumerate(free)}
        for c, v in enumerate(cage.source):
            if int(v) in at and abs(np.trace(cage.L[c])) < 2.5 and np.allclose(cage.L[c] @ cage.L[c], cage.L[c], atol=1e-6):
                out[at[int(v)]] = cage.L[c] @ Y[v] + cage.t[c]
    return out


def references(groups, cage, Y, free):
    """Where the vertices should go before the fit: the border's own with the shortest way to the target, the first row with them and
    turned into the target's tangent plane, away from the surface, a row beyond the border opposite to it. Returns (places,
    ties [(vertex beyond, border vertex, first row vertex)] of rows made for the curvature)."""
    V = cage.points(Y)
    ref, tie = Y.copy(), []
    moved, count = np.zeros_like(Y), np.zeros(len(Y))
    frames = {}
    is_free = np.zeros(len(Y), bool)
    is_free[free] = True
    for g in groups:
        o = g["ops"]
        X = o["W"][0] @ V[o["verts"]]
        for k, (a, b) in enumerate(g["rows"]["edges"]):
            for v, u in ((a, 0.0), (b, 1.0)):
                i = np.flatnonzero((o["k"] == k) & (o["u"] == u))
                x = X[i[0]] if len(i) else V[v]                 # (right at a star point there is no sample)
                s = g["edge"].foot(x[None])[0]
                if g.get("want") is not None:
                    s = np.array([g["want_at"][k][0 if u == 0.0 else 1]])
                elif int(v) in g.get("place", ()):
                    s = np.array([g["place"][int(v)]])
                Q, T, N, O, _H = g["edge"].at(s)
                y = cage.source[v]
                moved[y] += Q[0] - x
                count[y] += 1
                frames.setdefault((id(g), int(v)), (T[0], None if O is None else O[0]))
    for g in groups:                                            # the vertex after a run's end: as the end
        for v, x in g["rows"]["ends"]:
            a, b = cage.source[v], cage.source[x]
            if not count[b]:
                moved[b], count[b] = moved[a] / count[a], 1
            frames.setdefault((id(g), int(x)), frames[(id(g), int(v))])
    on = count > 0
    moved[on] /= count[on][:, None]
    ref[on & is_free] += moved[on & is_free]
    acc, num = np.zeros_like(Y), np.zeros(len(Y))
    for g in groups:                                            # the first row and the row beyond
        for which, sign in (("first", 1.0), ("beyond", -1.0)):
            for v, q in g["rows"][which]:
                yv, yq = cage.source[v], cage.source[q]
                if on[yq] or not is_free[yq]:
                    continue
                d = V[q] - V[v]
                T, O = frames[(id(g), int(v))]
                if g["level"] >= 1 and O is not None:
                    along = (d @ T) * T
                    d = along + np.linalg.norm(d - along) * sign * O
                acc[yq] += ref[yv] + d
                num[yq] += 1
    ok = num > 0
    ref[ok] = acc[ok] / num[ok][:, None]
    for g in groups:
        for i, p, q in g["rows"].get("made", ()):
            i, p, q = (int(cage.source[x]) for x in (i, p, q))
            if is_free[i]:
                tie.append((i, p, q))
                ref[i] = 2.0 * ref[p] - ref[q]
    ref[free] = _on_plane(cage, ref, np.asarray(free, int))
    return ref, tie


# --------------------------------------------------------------------------- how well they meet
def measure(ops, V, edge):
    """Largest distance, angle (degrees) and difference of the normal curvature square to the edge along the border, and the
    surface's own largest one there: (gap, angle, curvature, reference); angle and curvature None along a curve."""
    X, Du, Dv, Duu, Duv, Dvv = (w @ V[ops["verts"]] for w in ops["W"])
    s, side, _out = edge.foot(X)
    Q, T, N, O, H = edge.at(s)
    d = X - Q
    beyond = side != 0                                          # (over the end: only the distance square to it counts)
    d[beyond] -= np.einsum("ij,ij->i", d[beyond], T[beyond])[:, None] * T[beyond]
    gap = float(np.linalg.norm(d, axis=1).max())
    if N is None:
        return gap, None, None, None
    n = np.cross(Du, Dv)
    size = np.linalg.norm(n, axis=1)
    fine = size > 1e-9 * np.maximum((Du ** 2).sum(axis=1), 1e-300)
    n = n[fine] / size[fine][:, None]
    N, O, H = N[fine], O[fine], H[fine]
    sign = np.sign(np.einsum("ij,ij->i", n, N))
    ang = float(np.degrees(np.arctan2(np.linalg.norm(np.cross(n, N), axis=1), np.abs(np.einsum("ij,ij->i", n, N)))).max())
    E = np.stack([Du[fine], Dv[fine]], axis=2)
    G = np.linalg.inv(np.einsum("sij,sik->sjk", E, E))
    c = np.einsum("sjk,sik,si->sj", G, E, O)                    # O in the subdivision surface's own directions
    II = [sign * np.einsum("ij,ij->i", n, D[fine]) for D in (Duu, Duv, Dvv)]
    own = c[:, 0] ** 2 * II[0] + 2.0 * c[:, 0] * c[:, 1] * II[1] + c[:, 1] ** 2 * II[2]
    want = np.einsum("si,sij,sj->s", O, H, O)
    return gap, ang, float(np.abs(own - want).max()), float(np.abs(want).max())
