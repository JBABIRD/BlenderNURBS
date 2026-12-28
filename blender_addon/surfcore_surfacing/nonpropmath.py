# SPDX-License-Identifier: GPL-3.0-or-later
"""The maths of the non proportional view (nonprop.py): the map between space and a view with its own scale across and up, and exact lines
in it. numpy only, no Blender; everything in double precision, 32-bit numbers are only made of finished pixels.

Lines are kept as Bezier spans in space (`beziers`: exact, by the knots; `through`: a line on a surface, given by the core's points, to
1e-7 mm). For a view they are taken into pixels, what lies outside is cut away span by span, and the rest is divided so finely that the
chords stay within TOL pixels of the true line: not by looking at samples but by the bound chord error <= |second derivative| / 8 / n^2, with
the second derivative bounded by the CVs. So no facet of a chord can be taken for a wave of the curve."""
import math

import numpy as np

TOL = 0.1                       # pixels: the drawn chords stay this near the true line (asked for: a quarter)
MOST = 64                       # chords of one span at once; a span that needs more is halved first (its halves outside the view go)
EDGE = 8.0                      # pixels beyond the view's border up to which lines are drawn
FLAT = 0.5                      # pixels: a trim's stored points are marked when the chords between them would show by this much
FIT_DEG = 7
STRAIGHT = 1e-9                 # a span whose radius is so many times (1 / this) its size is a straight line (its curvature is number noise)
LONG = 4.0                      # a trim's piece so many times longer than the one beside it is a straight line
KINK = math.radians(0.1)


class Map:
    """A view stretched across (sx) and up (sy): sx, sy = length in space per pixel. centre: the point of space at the pixel `at`;
    axes: 3 x 3, the rows right, up and back (towards the viewer)."""

    def __init__(self, axes, centre, sx, sy, at):
        self.axes, self.centre = np.array(axes, dtype=np.float64), np.array(centre, dtype=np.float64)
        self.sx, self.sy, self.at = float(sx), float(sy), (float(at[0]), float(at[1]))

    def pixels(self, P):
        """The pixels (n, 2) of points in space (n, 3)."""
        Q = (np.asarray(P, dtype=np.float64).reshape(-1, 3) - self.centre) @ self.axes[:2].T
        return Q / (self.sx, self.sy) + self.at

    def depth(self, P):
        """How far points lie before the plane through the centre (towards the viewer)."""
        return (np.asarray(P, dtype=np.float64) - self.centre) @ self.axes[2]

    def place(self, px, depth=0.0):
        """The point in space under a pixel, `depth` before the plane through the centre."""
        x, y = (px[0] - self.at[0]) * self.sx, (px[1] - self.at[1]) * self.sy
        return self.centre + x * self.axes[0] + y * self.axes[1] + depth * self.axes[2]

    def to_rectangle(self, a, b, free, least):
        """The map in which the rectangle with the corners a, b (pixels here) fills `free` (x, y, w, h); no pixel smaller than `least`."""
        w, h = max(abs(b[0] - a[0]), 2.0), max(abs(b[1] - a[1]), 2.0)
        return Map(self.axes, self.place(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)), max(self.sx * w / free[2], least), max(self.sy * h / free[3], least),
                   (free[0] + free[2] / 2, free[1] + free[3] / 2))

    def moved(self, dx, dy):
        """The map after the picture was dragged by dx, dy pixels."""
        return Map(self.axes, self.place((self.at[0] - dx, self.at[1] - dy)), self.sx, self.sy, self.at)

    def zoomed(self, f, about=None, least=0.0):
        """The map with lengths f times as large on the screen in both directions; the pixel `about` stays."""
        f = min(f, self.sx / least, self.sy / least) if least > 0.0 else f
        about = self.at if about is None else about
        p = self.place(about)
        d = ((about[0] - self.at[0]) * self.sx / f, (about[1] - self.at[1]) * self.sy / f)
        return Map(self.axes, p - d[0] * self.axes[0] - d[1] * self.axes[1], self.sx / f, self.sy / f, self.at)

    def scaled(self, fx, fy, least=0.0):
        """The map with lengths fx times as large across and fy times up; the pixel `at` stays."""
        return Map(self.axes, self.centre, max(self.sx / fx, least), max(self.sy / fy, least), self.at)

    def ratio(self):
        """How many times larger lengths are shown up than across."""
        return self.sx / self.sy


def drag_factor(d, size):
    """What a mouse step of d pixels does to a scale in a window of that size (Alias 2027.1): there and back cancel exactly."""
    f = 1.0 + 2.0 * abs(d) / size
    return f if d >= 0 else 1.0 / f


def axes_of(q):
    """The rows right, up, back of a view rotation (quaternion w, x, y, z), square to each other in double precision."""
    w, x, y, z = np.array(q, dtype=np.float64) / np.linalg.norm(np.array(q, dtype=np.float64))
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],
                     [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
                     [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]])


# --------------------------------------------------------------------------- lines as Bezier spans

def beziers(curves):
    """{(degree, rational): (spans (n, degree + 1, 4) with the CVs as (x w, y w, z w, w), number of the curve of each span)} of curves
    (degree, knots, points, weights or None), by the blossom of each span: exact also for knots that are not clamped."""
    parts = {}
    for i, (d, kn, P, w) in enumerate(curves):
        d, U, P = int(d), np.asarray(kn, dtype=np.float64), np.asarray(P, dtype=np.float64).reshape(-1, 3)
        w = None if w is None else np.asarray(w, dtype=np.float64)
        H = np.c_[P, np.ones(len(P))] if w is None else np.c_[P * w[:, None], w]
        at = np.arange(d, len(P))
        at = at[U[at + 1] > U[at]]
        if not len(at):
            continue
        rational = w is not None and float(np.ptp(w)) > 1e-14 * float(np.abs(w).max())
        parts.setdefault((d, rational), []).append((H[at[:, None] + np.arange(-d, 1)], U[at[:, None] + np.arange(1 - d, d + 1)], np.full(len(at), i)))
    out = {}
    for (d, rational), L in parts.items():
        H, U, own = (np.concatenate([x[k] for x in L]) for k in range(3))
        a, b = U[:, d - 1], U[:, d]                             # the span is a .. b; U: the knots around it
        N = np.empty_like(H)
        for j in range(d + 1):
            Q = H.copy()
            for r in range(1, d + 1):
                u = b if r <= j else a                          # (the blossom does not mind the order)
                lo, hi = U[:, r - 1:d], U[:, d:2 * d - r + 1]    # the knots left of (r .. d) and right of them
                f = ((u[:, None] - lo) / (hi - lo))[..., None]
                Q[:, r:] = Q[:, r - 1:-1] * (1.0 - f) + Q[:, r:] * f
            N[:, j] = Q[:, d]
        if not rational:
            N[..., :3] /= N[..., 3:]
            N[..., 3] = 1.0
        out[(d, rational)] = (N, own)
    return out


def beziers_of(sets):
    """[beziers(curves) for curves in sets], worked out in one go; the same tables."""
    n = [len(c) for c in sets]
    first = np.cumsum([0] + n)
    out, seen = [{} for _ in sets], [[] for _ in sets]
    of = np.repeat(np.arange(len(sets)), n)
    for key, (N, own) in beziers([c for s in sets for c in s]).items():
        mine = of[own]                                      # (rising: `own` is)
        cut = np.nonzero(np.diff(mine))[0] + 1
        a = np.concatenate([[0], cut])
        for i, x, y in zip(mine[a].tolist(), a.tolist(), [*cut.tolist(), len(mine)]):
            seen[i].append((int(own[x]), key, N[x:y].copy(), own[x:y] - first[i]))
    for t, s in zip(out, seen):
        for _at, key, N, own in sorted(s, key=lambda x: x[0]):
            t[key] = N, own
    return out


def straight(A, B, own):
    """Straight pieces A[i] .. B[i] as spans of degree 1."""
    A, B = (np.asarray(x, dtype=np.float64).reshape(-1, 3) for x in (A, B))
    one = np.ones((len(A), 1))
    return {(1, False): (np.stack([np.c_[A, one], np.c_[B, one]], axis=1), np.asarray(own))}


def joined(packs):
    """Several of these tables in one; packs: [(table, what is added to its numbers)]."""
    parts = {}
    for t, off in packs:
        for k, (N, own) in t.items():
            parts.setdefault(k, []).append((N, own + off))
    return {k: (np.concatenate([x[0] for x in L]), np.concatenate([x[1] for x in L])) for k, L in parts.items()}


def _bernstein(d, t):
    t = np.asarray(t, dtype=np.float64)
    return np.stack([math.comb(d, i) * t ** i * (1.0 - t) ** (d - i) for i in range(d + 1)], axis=-1)


_NODES = (1.0 - np.cos(np.pi * np.arange(FIT_DEG + 1) / FIT_DEG)) / 2.0
_TO_BEZIER = np.linalg.inv(_bernstein(FIT_DEG, _NODES))
_BETWEEN = (_NODES[1:] + _NODES[:-1]) / 2.0
_CHECK = _bernstein(FIT_DEG, _BETWEEN) @ _TO_BEZIER


def through(evaluate, uv, tol, rounds=12, pieces=False):
    """The line on a surface along a smooth curve in (u, v): spans of degree 7 (n, 8, 4) within tol of it. uv(i, t): the (u, v) at the
    shares t of the piece i of the curve, `uv.pieces` of them; evaluate(uv (n, 2)): their points in space. tol: one, or one for each piece;
    pieces: also the number of each span's piece."""
    i, a, b = np.arange(uv.pieces), np.zeros(uv.pieces), np.ones(uv.pieces)
    tol = np.broadcast_to(tol, (uv.pieces,))
    done, key = [], []
    for n in range(rounds):
        T = np.concatenate([_NODES, _BETWEEN])
        t = a[:, None] + (b - a)[:, None] * T
        P = evaluate(uv(np.repeat(i, len(T)), t.ravel())).reshape(len(i), len(T), -1)
        X, Y = P[:, :FIT_DEG + 1], P[:, FIT_DEG + 1:]
        good = np.abs(_CHECK @ X - Y).max(axis=(1, 2)) <= tol[i]
        if n == rounds - 1:
            good[:] = True
        if good.any():
            C = _TO_BEZIER @ X[good]
            C[:, 0], C[:, -1] = X[good][:, 0], X[good][:, -1]
            done.append(np.concatenate([C, np.ones(C.shape[:2] + (1,))], axis=2))
            key.append(np.stack([i[good], a[good]], axis=1))
        bad = ~good
        if not bad.any():
            break
        m = (a[bad] + b[bad]) / 2
        i, a, b = np.tile(i[bad], 2), np.concatenate([a[bad], m]), np.concatenate([m, b[bad]])
    N, key = np.concatenate(done), np.concatenate(key)
    order = np.lexsort((key[:, 1], key[:, 0]))
    return (N[order], key[order, 0].astype(np.int64)) if pieces else N[order]


def bends(N, i, t):
    """(points, curvature vectors) of the spans N (n, degree + 1, 4) with the numbers i at the shares t. The curvature vector points to the
    centre of the circle that fits the curve there and is 1 / its radius long."""
    d, D = N.shape[1] - 1, []
    for r in range(3):
        if r > d:
            D.append(np.zeros((len(t), 4)))
            continue
        D.append(math.perm(d, r) * np.einsum("nj,njk->nk", _bernstein(d - r, t), (np.diff(N, n=r, axis=1) if r else N)[i]))
    H, H1, H2 = D
    w, w1, w2 = H[:, 3:], H1[:, 3:], H2[:, 3:]
    P = H[:, :3] / w
    P1 = (H1[:, :3] - w1 * P) / w
    P2 = (H2[:, :3] - 2.0 * w1 * P1 - w2 * P) / w
    s = np.einsum("nk,nk->n", P1, P1)[:, None]
    with np.errstate(divide='ignore', invalid='ignore'):
        K = (P2 - np.einsum("nk,nk->n", P2, P1)[:, None] / s * P1) / s
    return P, np.where(np.isfinite(K), K, 0.0)


class _Spans:
    def __init__(self, n):
        self.pieces = n

    def __call__(self, i, t):
        return np.c_[i, t]


class Comb:
    """A curvature comb that can be drawn with teeth f times as long. Everything of it is a place on the curve + f * a way from there:
    pieces: [(A, a, B, b, own)], straight lines from A + f a to B + f b (n, 3); spans: [(P, D, own)], Bezier spans (n, 8, 3)."""

    def __init__(self, pieces, spans=()):
        none = np.zeros((0, 3))
        self.pieces = [np.concatenate(x) for x in zip(*([(none, none, none, none, np.zeros(0, dtype=np.int64))] + list(pieces)))]
        self.spans = list(spans)

    def at(self, f):
        """Its lines with teeth f times as long, as a table."""
        A, a, B, b, own = self.pieces
        return joined([(straight(A + f * a, B + f * b, own), 0)] + [({(FIT_DEG, False): (np.concatenate([P + f * D, np.ones(P.shape[:2] + (1,))], axis=2), o)}, 0)
                                                                 for P, D, o in self.spans])

    def teeth(self):
        """(places on the curve, ways from there to the tips)."""
        A, a, B, b, _own = self.pieces
        return np.concatenate([A, B]), np.concatenate([a, b])


def tips_of(table, scale, tol):
    """(pieces, spans) of a Comb: the line through the tips of a curvature comb with teeth everywhere, with the numbers of the table: from
    each point of the curves scale * their curvature away to the outer side of the bend. The points within tol, the ways within a
    hundred-thousandth of the curve's longest tooth. Where the curvature jumps from a span to the next, a straight piece."""
    pieces, spans = [], []
    for (_d, _r), (N, own) in table.items():
        c = N[:, :1, :3] / N[:, :1, 3:]                         # (from a point of the span itself: curvature of numbers far from 0 is noisy)
        M, n = np.concatenate([N[..., :3] - c * N[..., 3:], N[..., 3:]], axis=2), len(N)
        size = np.linalg.norm(np.ptp(M[..., :3] / M[..., 3:], axis=1), axis=1)
        far = np.linalg.norm(bends(M, np.repeat(np.arange(n), len(_NODES)), np.tile(_NODES, n))[1], axis=1).reshape(n, -1).max(axis=1)
        far[far * size < STRAIGHT] = 0.0
        most = np.zeros(int(own.max()) + 1)
        np.maximum.at(most, own, far)
        k = np.where(far > 0.0, tol / (1e-5 * np.maximum(most[own], 1e-300)), 0.0)      # (so that one tolerance does for the points and the ways)

        def both(q, M=M, k=k):
            i = q[:, 0].astype(np.int64)
            P, K = bends(M, i, q[:, 1])
            return np.c_[P, -k[i][:, None] * K]
        T, i = through(both, _Spans(n), tol, rounds=7, pieces=True)
        P, D = T[..., :3] + c[i], T[..., 3:6] * np.where(k[i] > 0.0, scale / np.where(k[i] > 0.0, k[i], 1.0), 0.0)[:, None, None]
        spans.append((P, D, own[i]))
        jump = (own[i][1:] == own[i][:-1]) & (i[1:] == i[:-1] + 1) & (np.abs(D[:-1, -1] - D[1:, 0]).max(axis=1) > 1e-8 * abs(scale) * most[own[i]][1:])
        pieces.append((P[:-1, -1][jump], D[:-1, -1][jump], P[1:, 0][jump], D[1:, 0][jump], own[i][1:][jump]))
    return pieces, spans


def comb_tips(table, scale, tol):
    """The line through the tips of a comb of this scale, as a table."""
    return Comb(*tips_of(table, scale, tol)).at(1.0)


def step(x):
    """The number 1, 2 or 5 times a power of ten that is nearest to x (by ratio)."""
    p = 10.0 ** math.floor(math.log10(x))
    return min((f * p for f in (1.0, 2.0, 5.0, 10.0)), key=lambda v: abs(math.log(v / x)))


def inside(loops, uv):
    """Which of the points uv lie inside the trim loops (even-odd over all of them)."""
    loops = [np.asarray(lp, dtype=np.float64) for lp in loops if len(lp) > 2]
    A, B = np.concatenate(loops), np.concatenate([np.roll(lp, -1, axis=0) for lp in loops])
    x, y = np.asarray(uv, dtype=np.float64).T[:, :, None]
    with np.errstate(divide='ignore', invalid='ignore'):
        at = A[:, 0] + (y - A[:, 1]) * (B[:, 0] - A[:, 0]) / (B[:, 1] - A[:, 1])
    return ((((A[:, 1] > y) != (B[:, 1] > y)) & (x < at)).sum(axis=1) % 2).astype(bool)


def crossings(path, c, x):
    """(n, at): where a Path meets the lines on which its coordinate c[n] is x[n]: the other coordinate there."""
    c, x = np.asarray(c, dtype=np.int64), np.asarray(x, dtype=np.float64)
    f = path.A[:, c] - x
    i, n = np.nonzero((f[:-1] <= 0.0) != (f[1:] <= 0.0))
    if not len(i):
        return n, np.zeros(0)
    a, b, low, row = np.zeros(len(i)), np.ones(len(i)), f[i, n] <= 0.0, np.arange(len(i))
    for _ in range(36):
        m = (a + b) / 2
        left = (path(i, m)[row, c[n]] - x[n] <= 0.0) == low
        a, b = np.where(left, m, a), np.where(left, b, m)
    return n, path(i, (a + b) / 2)[row, 1 - c[n]]


class Path:
    """The smooth curve in (u, v) through the stored points of a trim edge: a cubic through each two neighbours, whose direction at a point
    is that of the curve of 4th degree through it and two points to either side (by the length in space). The points lie on the trim's
    true curve, the straight lines between them do not. Where pieces LONG times as long meet, the direction comes from the short ones, and
    a long piece that is as good as straight then (a line of the trim before an arc) is one; at a kink (`_kinks`) the curve has one.
    straight: all pieces are straight in (u, v)."""

    def __init__(self, uv, P, straight=False):
        A, P = np.asarray(uv, dtype=np.float64), np.asarray(P, dtype=np.float64)
        h = np.linalg.norm(np.diff(P, axis=0), axis=1)
        if len(h) > 2:                                          # a point close beside another one (at a knot, where two cuts met) says nothing of the direction
            tiny = np.nonzero(h < 0.1 * np.minimum(np.r_[np.inf, h[:-1]], np.r_[h[1:], np.inf]))[0]
            drop = np.where(tiny + 1 < len(A) - 1, tiny + 1, tiny)
            drop = drop[(drop > 0) & (drop < len(A) - 1)]
            A, P = np.delete(A, drop, axis=0), np.delete(P, drop, axis=0)
            h = np.linalg.norm(np.diff(P, axis=0), axis=1)
        keep = np.r_[True, h > 1e-9 * max(h.sum(), 1e-300)]
        A, P, h = A[keep], P[keep], h[keep[1:]]
        self.h, self.pieces, k = h, len(h), A.shape[1]
        self.A = A = np.c_[A, P]                                # (the places in space go along: how straight a piece is is measured there)
        d = np.diff(A, axis=0) / h[:, None]
        self.T0, self.T1 = d.copy(), d.copy()
        if not straight and len(h) > 1:
            self._directions(P, d)
        self.A, self.T0, self.T1 = A[:, :k], self.T0[:, :k], self.T1[:, :k]

    def _directions(self, P, d):
        A, h, n, k = self.A, self.h, len(self.h), self.A.shape[1] - P.shape[1]
        kink, turn = _kinks(P, h)
        uneven = np.r_[False, np.maximum(h[1:] / h[:-1], h[:-1] / h[1:]) > LONG, False]
        s = np.r_[0.0, np.cumsum(h)]
        if not uneven.any() and not kink.any() and n > 4 and \
                np.allclose(A[0, :k], A[-1, :k], rtol=0.0, atol=1e-12 * float(np.ptp(A[:, :k]))):
            T = _slopes(A, s, True)
            self.T0, self.T1 = T[:-1], T[1:]
            return
        cuts = [0, *np.nonzero((uneven | kink)[1:-1])[0] + 1, n]
        for a, b in zip(cuts, cuts[1:]):                        # the runs of points of like spacing
            if b - a > 1:
                T = _slopes(A[a:b + 1], s[a:b + 1], False)
                self.T0[a:b], self.T1[a:b] = T[:-1], T[1:]
        alone = {a for a, b in zip(cuts, cuts[1:]) if b - a == 1}
        for i in cuts[1:-1]:                                    # between them: the direction of the shorter side
            if kink[i]:
                continue
            if i - 1 in alone and i in alone:
                T = (d[i - 1] * h[i] + d[i] * h[i - 1]) / (h[i - 1] + h[i])
            else:
                T = self.T0[i] if i - 1 in alone or i not in alone and h[i] < h[i - 1] else self.T1[i - 1]
            self.T1[i - 1] = self.T0[i] = T
        for i in alone:
            free = [i == 0 or kink[i], i == n - 1 or kink[i + 1]]
            if free[0] != free[1]:                              # (one end is known: a parabola)
                (self.T0 if free[0] else self.T1)[i] = 2.0 * d[i] - (self.T1 if free[0] else self.T0)[i]
            beside = [(j, k) for j, k in ((i - 1, i - 1), (i + 1, i + 2)) if 0 <= j < n and h[i] > LONG * h[j]]
            if beside:
                way = d[i, k:]                                  # (across the piece; along it only the speed differs)
                bend = h[i] * max(np.linalg.norm(T[i, k:] - way * (T[i, k:] @ way) / max(way @ way, 1e-300)) for T in (self.T0, self.T1))
                if bend < 0.1 * max(h[j] * turn[k] for j, k in beside):
                    self.T0[i] = self.T1[i] = d[i]
                    if not free[0]:
                        self.T1[i - 1] = d[i]
                    if not free[1]:
                        self.T0[i + 1] = d[i]

    def __call__(self, i, t):
        t, h = t[:, None], self.h[i][:, None]
        t2, t3 = t * t, t * t * t
        return ((2 * t3 - 3 * t2 + 1) * self.A[i] + (3 * t2 - 2 * t3) * self.A[i + 1]
                + h * ((t3 - 2 * t2 + t) * self.T0[i] + (t3 - t2) * self.T1[i]))


def _kinks(P, h):
    """(the points where a trim has a kink, how far it turns at each point in radians): it turns there by more than KINK otherwise than
    beside it, and three times as much as the turning changes there anyway: joints of its edges that are not tangent (drawn as they are)."""
    d = np.diff(P, axis=0) / h[:, None]
    turn, mean = np.zeros((len(P), P.shape[1])), np.r_[h[0], (h[1:] + h[:-1]) / 2, h[-1]]
    turn[1:-1] = np.diff(d, axis=0)
    size = np.linalg.norm(turn, axis=1)
    c = turn / mean[:, None]
    c[0], c[-1] = c[1], c[-2]
    c = np.concatenate([c[:1], c[:1], c, c[-1:], c[-1:]])
    far = lambda a, b: np.linalg.norm(a - b, axis=1)            # noqa: E731
    odd = far(c[2:-2], (c[1:-3] + c[3:-1]) / 2)
    beside = np.max([far(c[:-4], c[1:-3]), far(c[1:-3], c[3:-1]), far(c[3:-1], c[4:])], axis=0)
    out = odd * mean > KINK + 3.0 * beside * mean
    out[0] = out[-1] = False
    return out, size


def _slopes(A, s, closed):
    """dA/ds at each point, by the polynomial through it and its two neighbours on either side (at the ends: through the nearest five)."""
    n, k = len(A), min(5, len(A))
    if closed:
        L = s[-1]
        X = np.concatenate([s[-3:-1] - L, s, s[1:3] + L])
        Y = np.concatenate([A[-3:-1], A, A[1:3]])
        at = np.arange(n) + 2
        first = at - 2
    else:
        X, Y, at = s, A, np.arange(n)
        first = np.clip(at - k // 2, 0, n - k)
    I = first[:, None] + np.arange(k)
    x = X[I] - X[at][:, None]
    size = np.abs(x).max(axis=1)
    x = x / size[:, None]                                       # the weights of the derivative at 0 of the polynomial through x
    V = x[:, None, :] ** np.arange(k)[None, :, None]
    r = np.zeros((n, k, 1))
    r[:, 1, 0] = 1.0
    w = np.linalg.solve(V, r)[..., 0]
    return np.einsum("nk,nkc->nc", w, Y[I]) / size[:, None]


# --------------------------------------------------------------------------- the lines in a view

def _in_view(m, N):
    """The spans' CVs in pixels from the map's middle, (x w, y w, w)."""
    Q = N[..., :3] - m.centre * N[..., 3:]
    return np.concatenate([Q @ m.axes[:2].T / (m.sx, m.sy), N[..., 3:]], axis=2)


def _chords(Q, rational, tol):
    """How many chords keep within tol of each span (n, degree + 1, 3)."""
    d = Q.shape[1] - 1
    if d == 1 and not rational:
        return np.ones(len(Q))
    D1 = np.diff(Q, axis=1)
    if not rational:
        return np.maximum(np.ceil(np.sqrt(d * (d - 1) * np.hypot(*np.moveaxis(np.diff(D1[..., :2], axis=1), 2, 0)).max(axis=1) / (8.0 * tol))), 1.0)
    # R = A / w, seen from the middle of its CVs: R' = (A' - w' R) / w, R'' = (A'' - 2 w' R' - w'' R) / w, each bounded by the CVs
    w = Q[..., 2]
    E = Q[..., :2] / w[..., None]
    mid = (E.min(axis=1) + E.max(axis=1)) / 2
    far = np.hypot(*np.moveaxis(E - mid[:, None], 2, 0)).max(axis=1)
    A = Q[..., :2] - mid[:, None] * w[..., None]
    size = lambda X: np.hypot(X[..., 0], X[..., 1]).max(axis=1)     # noqa: E731
    low, w1 = w.min(axis=1), d * np.abs(np.diff(w, axis=1)).max(axis=1)
    r1 = (d * size(np.diff(A, axis=1)) + w1 * far) / low
    a2 = d * (d - 1) * size(np.diff(A, 2, axis=1)) if d > 1 else 0.0
    w2 = d * (d - 1) * np.abs(np.diff(w, 2, axis=1)).max(axis=1) if d > 1 else 0.0
    return np.maximum(np.ceil(np.sqrt((a2 + 2.0 * w1 * r1 + w2 * far) / low / (8.0 * tol))), 1.0)


def _halves(Q):
    d = Q.shape[1] - 1
    L, R, q = np.empty_like(Q), np.empty_like(Q), Q
    L[:, 0], R[:, d] = Q[:, 0], Q[:, d]
    for r in range(1, d + 1):
        q = (q[:, 1:] + q[:, :-1]) / 2
        L[:, r], R[:, d - r] = q[:, 0], q[:, -1]
    return L, R


def lines_in_view(m, table, size, tol=TOL):
    """(A, B, own): the chords (n, 2) in pixels of a table of spans in the view m of size (w, h), each within tol of its line, cut off
    EDGE pixels outside the view; own: the numbers of their curves."""
    lo, hi = np.array([-EDGE, -EDGE]) - m.at, np.array(size, dtype=np.float64) + EDGE - m.at
    As, Bs, owns = [], [], []
    for (d, rational), (N, own) in table.items():
        Q = _in_view(m, N)
        for _ in range(64):
            E = Q[..., :2] / Q[..., 2:] if rational else Q[..., :2]
            ok = (E.min(axis=1) <= hi).all(axis=1) & (E.max(axis=1) >= lo).all(axis=1)
            Q, own = Q[ok], own[ok]
            if not len(Q):
                break
            n = _chords(Q, rational, tol)
            fine = n <= MOST
            for k in (1, 2, 4, 8, 16, 32, 64):
                now = fine & (n <= k) & (n > k // 2)
                if not now.any():
                    continue
                X = _bernstein(d, np.arange(k + 1) / k) @ Q[now]
                X = X[..., :2] / X[..., 2:] if rational else X[..., :2]
                As.append(X[:, :-1].reshape(-1, 2))
                Bs.append(X[:, 1:].reshape(-1, 2))
                owns.append(np.repeat(own[now], k))
            if fine.all():
                break
            Q, own = np.concatenate(_halves(Q[~fine])), np.tile(own[~fine], 2)
    if not As:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0, dtype=np.int64)
    A, B, own = np.concatenate(As), np.concatenate(Bs), np.concatenate(owns)
    A, B, ok = _cut(A, B, lo, hi)
    return A[ok] + m.at, B[ok] + m.at, own[ok]


def _cut(A, B, lo, hi):
    """The segments cut at the rectangle lo .. hi (a line of a million pixels has no place in 32-bit numbers)."""
    D = B - A
    with np.errstate(divide='ignore', invalid='ignore'):
        t0, t1 = (lo - A) / D, (hi - A) / D
    still = D == 0.0
    inside = (A >= lo) & (A <= hi)
    near = np.where(still, np.where(inside, -np.inf, np.inf), np.minimum(t0, t1)).max(axis=1)
    far = np.where(still, np.where(inside, np.inf, -np.inf), np.maximum(t0, t1)).min(axis=1)
    a, b = np.maximum(near, 0.0), np.minimum(far, 1.0)
    ok = a <= b
    a, b = np.where(ok, a, 0.0)[:, None], np.where(ok, b, 0.0)[:, None]
    return np.where(a > 0.0, A + D * a, A), np.where(b < 1.0, A + D * b, B), ok


def nearest_place(m, table, wanted, mouse, rounds=6):
    """(distance in pixels, number of the curve, point in space) of the place nearest the mouse in the view m on the curves `wanted`
    (numbers) of a table of spans; None without any. On the curves themselves, not on their chords."""
    best, mouse = None, np.asarray(mouse, dtype=np.float64) - m.at
    for (d, _rational), (N, own) in table.items():
        ok = np.isin(own, wanted)
        N, own = N[ok], own[ok]
        if not len(N):
            continue
        Q, t = _in_view(m, N), np.linspace(0.0, 1.0, 65)
        X = _bernstein(d, t) @ Q
        D = X[..., :2] / X[..., 2:] - mouse
        far = np.hypot(D[..., 0], D[..., 1])
        for i in np.argsort(far.min(axis=1), kind="stable")[:4]:     # the few spans that come nearest at the samples, looked at more closely
            at, h, f = t[int(far[i].argmin())], 1.0 / 64, float(far[i].min())
            for _ in range(rounds):
                s = np.clip(at + h * np.linspace(-1.0, 1.0, 65), 0.0, 1.0)
                x = _bernstein(d, s) @ Q[i]
                g = np.hypot(*(x[:, :2] / x[:, 2:] - mouse).T)
                at, f, h = s[int(g.argmin())], float(g.min()), h / 24.0
            if best is None or f < best[0] - 1e-9:
                p = (_bernstein(d, [at]) @ N[i])[0]
                best = f, int(own[i]), p[:3] / p[3]
    return best


def nearest(A, B, mouse):
    """The distances in pixels of the segments A .. B from the mouse, and where on them the nearest point is (0 to 1)."""
    D, m = B - A, np.asarray(mouse, dtype=np.float64)
    L = (D * D).sum(axis=1)
    t = np.clip(((m - A) * D).sum(axis=1) / np.where(L > 0.0, L, 1.0), 0.0, 1.0)
    return np.hypot(*(A + D * t[:, None] - m).T), t


# --------------------------------------------------------------------------- the label and the scale bars

def short(x):
    """A number with three figures: 40, 1.25, 0.05."""
    if x == 0.0:
        return "0"
    d = max(0, 2 - math.floor(math.log10(abs(x)) + 1e-9))
    t = f"{x:.{d}f}"
    return t.rstrip("0").rstrip(".") if "." in t else str(int(float(f"{x:.3g}")))


def ratio_text(r):
    """The scaling as "1 : 40" (horizontal : vertical); "40 : 1" when across is the larger one."""
    return f"1 : {short(r)}" if r >= 1.0 else f"{short(1.0 / r)} : 1"


def bar(per_pixel, most):
    """(length in mm, pixels) of a scale bar of 1, 2 or 5 times a power of ten that is at most `most` pixels long; per_pixel: mm."""
    x = most * per_pixel
    p = 10.0 ** math.floor(math.log10(x) + 1e-12)
    v = next(f * p for f in (5.0, 2.0, 1.0) if f * p <= x * (1 + 1e-12))
    return v, v / per_pixel
