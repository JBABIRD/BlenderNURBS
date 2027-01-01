# SPDX-License-Identifier: GPL-3.0-or-later
"""Fill Surface's maths (user request 2026-12-30, Surfcore's own): one surface through the border of a hole, the smoothest one that meets every
side with G0, G1 or G2 (variational surfaces: Welch and Witkin 1992, Moreton and Sequin 1992, written from the published idea). numpy only.

A border sample is a point P, the surroundings' unit normal N there and their second form W (3 x 3: the normal curvature along a unit tangent d is
d W d). Every sample gets a fixed place (u, v); then, for the surface S(u, v),
    G0: S = P    G1: Su N = 0, Sv N = 0    G2: Suu N = Su W Su, Suv N = Su W Sv, Svv N = Sv W Sv
The first two are linear in the CVs, G2 is taken linear about the last round's Su, Sv. Guides (curves inside) hold only along the surface's normal
at the place nearest to them, looked up again in each round. What is left free is settled by the least energy: the change of curvature (third
derivatives), or bending (second derivatives) as far as Tension asks for it.

The places: the border seen along its own middle normal (so a flat hole gives plain, evenly spread CVs), or, when it folds over itself seen like that,
a polygon with the sides' lengths and corners. Untrimmed: the four sides are the surface's own edges."""
from copy import copy
from math import comb

import numpy as np

if __package__:
    from .dense import gram                       # (Blender's numpy multiplies slowly)
else:
    def gram(A):
        return A.T @ A

LADDER = (1, 2, 3, 4, 6, 8, 11, 15, 20)            # spans tried, one after the other, when no single span will do
RUN_ON = 10.0                                     # sides that meet at less than this angle (degrees) run on into each other
FINE = 321                                        # points along a side for the trim; every fourth one is a condition
OPEN_END = 0.12                                    # a gap up to this share of all picked lengths is closed with a curve (a fillet's end), not a whole side
CORNER, SMALL = 0.08, 0.03                         # the share of a side near a corner where the surroundings disagree, the conditions' weight there
OUTSIDE = 0.03                                    # weight of the energy beyond the hole (it only keeps the CVs there calm)
PULL = 1e-3                                       # the energy's weight against the conditions at their tolerances
ROUNDS = 8
STILL = 1e-5                                      # the change of the shape (share of the size) at which the rounds end
ACROSS = 3.0                                      # weight of the true size across the border
UPRIGHT = 0.6                                    # where a side's normal leans further from the middle one (cosine), the layout is unrolled
STEEP = 0.2                                       # a border seen shorter than this share of its length is not laid out flat


class Border:
    """One side of the hole: n samples in order. P (n, 3); N (n, 3) and W (n, 3, 3) or None (a free curve); s: the natural parameter 0..1;
    In (n, 3): unit directions into the hole, tangent to the surroundings and square to the side (away from the surface there), or None;
    either: In may point the wrong way (settled by `facing`); fine: more points of the line, for the trim."""

    def __init__(self, P, N=None, W=None, s=None, level=2, In=None, either=False, fine=None):
        self.P = np.asarray(P, float)
        self.N = None if N is None else np.asarray(N, float)
        self.W = None if W is None else np.asarray(W, float)
        self.level = 0 if N is None else min(level, 1 if W is None else 2)
        self.In = None if In is None else np.asarray(In, float)
        self.either, self.fine = either, self.P if fine is None else np.asarray(fine, float)
        self.s = np.linspace(0.0, 1.0, len(self.P)) if s is None else np.asarray(s, float)

    def turned(self):
        return Border(self.P[::-1], None if self.N is None else self.N[::-1], None if self.W is None else self.W[::-1], 1.0 - self.s[::-1], self.level,
                      None if self.In is None else self.In[::-1], self.either, self.fine[::-1])

    def closed(self):
        return np.linalg.norm(self.P[0] - self.P[-1]) <= 1e-6 * max(length(self.P), 1e-300)


def length(P):
    return float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())


def second_form(Su, Sv, Suu, Suv, Svv):
    """(unit normal, W) of a surface from its derivatives; None where it has no normal."""
    n = np.cross(Su, Sv)
    size = np.linalg.norm(n)
    if size <= 1e-12 * max(np.linalg.norm(Su) * np.linalg.norm(Sv), 1e-300):
        return None
    n = n / size
    D = np.linalg.pinv(np.stack([Su, Sv], axis=1))                       # (tangent vector -> its du, dv)
    L = np.array([[Suu @ n, Suv @ n], [Suv @ n, Svv @ n]])
    return n, D.T @ L @ D


def facing(sides):
    """Sides whose inward direction may be the wrong one: it points to the middle of the whole border."""
    mid = np.mean([b.P.mean(0) for b in sides], axis=0)
    for b in sides:
        if b.either and b.In is not None and ((mid - b.P) * b.In).sum() < 0:
            b.In = -b.In


def loop_and_guides(sides, free):
    """(indices of the border's sides, indices of the guides). free: which ones may be guides (curves). A guide does not go on at both of its ends,
    or it is the third one at a corner."""
    use = list(range(len(sides)))
    shut = [i for i in use if sides[i].closed()]
    if shut and len(use) > len(shut) and all(free[i] for i in shut):        # (closed curves inside an open run of edges)
        use = [i for i in use if i not in shut]
    elif shut:                                                              # the longest closed one is the border
        big = max(shut, key=lambda i: (not free[i], length(sides[i].P)))
        return [big], [i for i in use if i != big]
    near = 0.05 * min(length(sides[i].P) for i in use)

    def meets(i, end, among):
        return sum(1 for j in among for q in (0, -1) if (j, q) != (i, end) and np.linalg.norm(sides[j].P[q] - sides[i].P[end]) <= near)
    while True:
        drop = [i for i in use if free[i] and min(meets(i, 0, use), meets(i, -1, use)) == 0]
        if not drop or len(drop) == len(use):
            break
        use = [i for i in use if i not in drop]
    while True:
        drop = [i for i in use if free[i] and min(meets(i, 0, use), meets(i, -1, use)) >= 2]
        if not drop:
            break
        use.remove(drop[-1])
    return use, [i for i in range(len(sides)) if i not in use]


def four(sides):
    """The four sides of a hole with four corners (sides that run on into each other count as one), or None."""
    sides = list(sides)
    while len(sides) > 4:
        ang = [corner(sides[i - 1], sides[i])[0] for i in range(len(sides))]
        i = int(np.argmin(ang))
        if ang[i] > RUN_ON:
            return None
        a, b = sides[i - 1], sides[i]
        la, lb = length(a.P), length(b.P)
        pick = [None if x is None or y is None else np.concatenate([x, y[1:]]) for x, y in ((a.N, b.N), (a.W, b.W), (a.In, b.In))]
        new = Border(np.concatenate([a.P, b.P[1:]]), pick[0], pick[1], np.concatenate([_run(a.P) * la, la + _run(b.P)[1:] * lb]) / (la + lb),
                     min(a.level, b.level), pick[2], False, np.concatenate([a.fine, b.fine[1:]]))
        sides = sides[:i - 1] + [new] + sides[i + 1:] if i else [new] + sides[1:-1]
    return sides if len(sides) == 4 and all(25.0 < corner(sides[i - 1], sides[i])[0] < 155.0 for i in range(4)) else None


def corner(a, b):
    """Where side b follows side a: (how far the line turns there (degrees), angle between the surroundings' normals, their curvatures' difference)."""
    d, e = a.P[-1] - a.P[-2], b.P[1] - b.P[0]
    turn = float(np.degrees(np.arccos(np.clip(d @ e / max(np.linalg.norm(d) * np.linalg.norm(e), 1e-300), -1.0, 1.0))))
    if a.N is None or b.N is None:
        return turn, 0.0, 0.0
    n, m = a.N[-1], b.N[0]
    ang = float(np.degrees(np.arcsin(np.clip(np.linalg.norm(np.cross(n, m)), 0.0, 1.0))))
    way = 1.0 if n @ m >= 0 else -1.0
    return turn, ang, 0.0 if a.W is None or b.W is None else float(np.linalg.norm(a.W[-1] - way * b.W[0], 2))


def in_order(sides):
    """The sides one after the other round the hole, turned where needed: ([(index, turned)], the largest gap at a corner)."""
    left, run = list(range(1, len(sides))), [(0, False)]
    end, gap = sides[0].P[-1], 0.0
    while left:
        d, i, back = min((float(np.linalg.norm(sides[i].P[-1 if back else 0] - end)), i, back) for i in left for back in (False, True))
        gap = max(gap, d)
        run.append((i, back))
        left.remove(i)
        end = sides[i].P[0 if back else -1]
    first = sides[0].P[0]
    return run, max(gap, float(np.linalg.norm(end - first)))


# ---------------------------------------------------------------- edges that run on past the hole
def _near_line(P, Q):
    """(distance of each point P from the polyline Q, where that is: the segment's number and the share of it)."""
    a, d = Q[:-1], np.diff(Q, axis=0)
    t = np.clip(((P[:, None] - a[None]) * d[None]).sum(-1) / np.maximum((d * d).sum(1), 1e-300), 0.0, 1.0)
    off = np.linalg.norm(a[None] + d[None] * t[..., None] - P[:, None], axis=2)
    i = off.argmin(1)
    k = np.arange(len(P))
    return off[k, i], i + t[k, i]


def _two_segments(a, b, c, d):
    """(distance, share of ab, share of cd) where two segments come nearest inside both, or None (an end is nearer)."""
    u, v, w = b - a, d - c, a - c
    A, B, C, D, E = u @ u, u @ v, v @ v, u @ w, v @ w
    det = A * C - B * B
    if det <= 1e-12 * A * C:
        return None
    s, t = (B * E - C * D) / det, (A * E - B * D) / det
    return (float(np.linalg.norm(w + u * s - v * t)), s, t) if 0.0 <= s <= 1.0 and 0.0 <= t <= 1.0 else None


def _meetings(P, Q, tol):
    """Where two lines meet within tol: [(place on P, place on Q)] (places as numbers of points, with shares), one per meeting; an end counts first."""
    d, at = _near_line(P, Q)
    e, back = _near_line(Q[[0, -1]], P)
    hits = [(float(d[i]), float(i), float(at[i]), True) for i in (0, len(P) - 1) if d[i] <= tol]
    hits += [(float(e[i]), float(back[i]), float(j), True) for i, j in ((0, 0), (1, len(Q) - 1)) if e[i] <= tol]
    step = np.linalg.norm(np.diff(P, axis=0), axis=1)
    wide = np.maximum(np.append(step, 0.0), np.insert(step, 0, 0.0)) + tol
    low = (d <= np.append(d[1:], np.inf)) & (d <= np.insert(d[:-1], 0, np.inf)) & (d <= wide)
    for i in np.nonzero(low)[0]:
        if d[i] <= tol:
            hits.append((float(d[i]), float(i), float(at[i]), False))
        j = int(min(at[i], len(Q) - 2))
        for a in (i - 1, i):
            for b in (j - 1, j, j + 1):
                if 0 <= a < len(P) - 1 and 0 <= b < len(Q) - 1:
                    x = _two_segments(P[a], P[a + 1], Q[b], Q[b + 1])
                    if x and x[0] <= tol:
                        hits.append((x[0], a + x[1], b + x[2], False))
    hits.sort(key=lambda h: (not h[3], h[0]))
    sp, sq = (np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(X, axis=0), axis=1))]) for X in (P, Q))
    out = []
    for _d, a, b, _end in hits:
        x, y = float(np.interp(a, np.arange(len(P)), sp)), float(np.interp(b, np.arange(len(Q)), sq))
        for x1, y1 in out:                                    # (the same meeting: as far as the two lines stay together)
            if max(abs(x - x1), abs(y - y1)) <= 4.0 * tol:
                break
            lo, hi = sorted((x, x1))
            inner = d[(sp >= lo) & (sp <= hi)]
            if abs(x - x1) < 0.5 * sp[-1] and len(inner) > 2 and inner.max() <= tol:
                break
        else:
            out.append((x, y))
    return out


def ring(lines, tol, bridges=0, into=None):
    """The hole's outline from edges that may run on past it: [(the line's index, where it is entered, where it is left)] one after the other (lengths
    along the line; on a closed line a way through its start ends beyond its length, or before 0), every line used once; the shortest way round. None:
    there is none. lines: [points]. bridges: so many gaps may be closed from the end of a line to the nearest place on the next one.
    into(i, place): the unit direction from line i into the hole, square to it, or None: a way that sets out over the surface beside another line is the
    last choice (two arcs of a circle, say)."""
    n = len(lines)
    total = [length(P) for P in lines]
    shut = [np.linalg.norm(P[0] - P[-1]) <= max(1e-6 * t, 1e-300) for P, t in zip(lines, total)]
    go = [[] for _ in range(n)]                               # from a line: (place, next line, place there, gap)
    for i in range(n):
        for j in range(i):
            for a, b in _meetings(lines[i], lines[j], tol):
                go[i].append((a, j, b, 0.0))
                go[j].append((b, i, a, 0.0))
    if bridges:
        run = [_run(P) * t for P, t in zip(lines, total)]
        for i in range(n):
            for j in range(n):
                if i == j or shut[i]:
                    continue
                d, at = _near_line(lines[i][[0, -1]], lines[j])
                for e in (0, 1):
                    if tol < d[e] <= OPEN_END * sum(total):
                        a, b = e * total[i], float(np.interp(at[e], np.arange(len(lines[j])), run[j]))
                        go[i].append((a, j, b, float(d[e])))
                        go[j].append((b, i, a, float(d[e])))
    least = [max(3.0 * tol, 1e-4 * t) for t in total]
    best, tried = [np.inf, None], [0]

    def pieces(i, a, b):
        if not shut[i]:
            return [(b, abs(b - a))] if abs(b - a) > least[i] else []
        d = (b - a) % total[i]
        if min(d, total[i] - d) <= least[i]:                  # (all round)
            return [(a + total[i], total[i])]
        return [(a + d, d), (a + d - total[i], total[i] - d)]

    over = 2.0 * sum(total)
    at_ = [_run(P) * t for P, t in zip(lines, total)]
    known = {}

    def side_of(i, x):
        if (i, x) not in known:
            known[i, x] = None if into is None else into(i, x)
        return known[i, x]

    def heading(i, x, sign):
        """The direction of line i at a place, the way its lengths rise (sign 1) or fall, over a short stretch."""
        h = sign * 0.01 * total[i]
        y = np.array([x, x + h])
        y = y % total[i] if shut[i] else np.clip(y, 0.0, total[i])
        p, q = (np.array([np.interp(v, at_[i], lines[i][:, k]) for k in range(3)]) for v in y)
        d = q - p
        return d / max(np.linalg.norm(d), 1e-300)

    def wrong(i, x, si, j, y, sj):
        """1 for each of two pieces (from their corner: line, place, direction) that sets out over the other one's surface."""
        out = 0
        for a, u, b, v, sb in ((i, x, j, y, sj), (j, y, i, x, si)):
            n = side_of(a, u)
            out += n is not None and float(n @ heading(b, v, sb)) < -0.3
        return out

    def walk(i, a, seen, way, cost, left, start):
        tried[0] += 1
        if tried[0] > 60000:
            return
        for b, j, c, gap in go[i]:
            if gap and not left:
                continue
            for end, size in pieces(i, a, b):
                now = cost + size + 4.0 * gap
                sign = 1.0 if end > a else -1.0
                if into is not None and way:
                    k, x, e = way[-1]
                    now += over * wrong(k, e, 1.0 if x > e else -1.0, i, a, sign)
                if into is not None and len(seen) == n and j == 0:
                    k, x, e = way[0]
                    now += over * wrong(i, end, -sign, k, x, 1.0 if e > x else -1.0)
                if now >= best[0]:
                    continue
                if len(seen) == n:
                    if j == 0 and abs(c - start) <= 1e-9 * total[0]:
                        best[:] = [now, way + [(i, a, end)]]
                elif j not in seen:
                    walk(j, c, seen | {j}, way + [(i, a, end)], now, left - bool(gap), start)
    if n > 1:
        for a in sorted({x[0] for x in go[0]}):
            walk(0, a, {0}, [], 0.0, bridges, a)
    return best[1]


def bridge(p, t, q, u, n=81):
    """A curve closing a gap in the outline, as a side met in position only: from p to q, along the surfaces that end there (t, u: into the hole)."""
    size = float(np.linalg.norm(q - p))
    a = np.zeros(3) if t is None else t * size
    b = np.zeros(3) if u is None else -u * size
    if t is None or u is None:
        a, b = (q - p if t is None else a), (q - p if u is None else b)
    x = np.linspace(0.0, 1.0, FINE)[:, None]
    P = (2 * x ** 3 - 3 * x ** 2 + 1) * p + (x ** 3 - 2 * x ** 2 + x) * a + (3 * x ** 2 - 2 * x ** 3) * q + (x ** 3 - x ** 2) * b
    return Border(P[np.linspace(0, FINE - 1, n).astype(int)], fine=P)


def give_way(sides, fixed=(), limit=15.0):
    """Sides to be met in position only: {index: degrees}. At a corner the surface holds both lines, so it is tangent to the surface beside a side only
    when the next side leaves within that one's tangent plane: by more than limit (degrees) out of it, the side gives way (a fillet's end on a face
    square to it, say). Where the two lines run on into each other and their surroundings still differ, the shorter one does."""
    out, n = {}, len(sides)
    for i in range(n if n > 1 else 0):
        a, b = sides[i - 1], sides[i]
        ends = ((i - 1) % n, a, -1, _way(b.P)), (i, b, 0, _way(b.P[::-1]) if n == 1 else _way(a.P[::-1]))
        found = False
        for k, x, e, t in ends:
            if x.level >= 1:
                ang = float(np.degrees(np.arcsin(min(1.0, abs(float(x.N[e] @ t))))))
                if ang > limit:
                    found = True
                    if k not in fixed:
                        out[k] = max(out.get(k, 0.0), ang)
        if not found and min(a.level, b.level) >= 1:
            ang = corner(a, b)[1]
            k = min((k for k in ((i - 1) % n, i) if k not in fixed), key=lambda k: length(sides[k].P), default=None)
            if ang > limit and k is not None and (i - 1) % n not in out and i not in out:
                out[k] = ang
    return out


def _way(P):
    """The direction (unit) in which a line sets out (its first steps, as a parabola)."""
    t = P[1] - P[0]
    if len(P) > 2:
        h, k = np.linalg.norm(t), np.linalg.norm(P[2] - P[1])
        if h > 0 and k > 0:
            t = t / h * (2 * h + k) / (h + k) - (P[2] - P[1]) / k * h / (h + k)
    return t / max(np.linalg.norm(t), 1e-300)


# ---------------------------------------------------------------- B-splines
def guide_ends(sides, guides, near=2e-3):
    """Where a guide ends on a side that is to be met with its tangent: [(the angle in degrees between the guide's direction there and the surface beside
    the side, the side's index)]. No surface can keep both when it is not small. near: on the side, as a share of the hole's size."""
    size = float(np.ptp(np.concatenate([b.P for b in sides]), axis=0).max())
    out = []
    for g in guides:
        g = np.asarray(g, float)
        if len(g) < 3:
            continue
        for x in (g, g[::-1]):
            far = [np.linalg.norm(b.P - x[0], axis=1) for b in sides]
            i = min(range(len(sides)), key=lambda j: (_off_line(sides[j].P, x[0]), j))
            T, b = -3.0 * x[0] + 4.0 * x[1] - x[2], sides[i]
            if b.level < 1 or b.N is None or _off_line(b.P, x[0]) > near * size or not np.linalg.norm(T) > 0:
                continue
            N = b.N[int(far[i].argmin())]
            out.append((float(np.degrees(np.arcsin(min(1.0, abs(T @ N) / np.linalg.norm(T) / np.linalg.norm(N))))), i))
    return out


def _off_line(P, x):
    """The distance of a point from a line through points."""
    a, d = P[:-1], np.diff(P, axis=0)
    t = np.clip(((x - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-300), 0.0, 1.0)
    return float(np.linalg.norm(a + d * t[:, None] - x, axis=1).min())


def knots(d, spans, where=None):
    """Clamped knots; where: (shares, places), both rising from 0 to 1: the spans end at equal shares instead of equal places."""
    x = np.linspace(0.0, 1.0, spans + 1)
    if where is not None and spans > 1:
        x = np.interp(x, *where)
        x[0], x[-1] = 0.0, 1.0
    return np.concatenate([[0.0] * d, x, [1.0] * d])


def bends(sides, uv, steps=128):
    """Where spans are needed: per direction None (evenly) or (shares, places) for `knots`, from how much the border and the surroundings' normals turn
    along u and along v: a long straight side with a tight bend at its end wants most of them in the bend."""
    out = []
    for axis in (0, 1):
        load = np.zeros(steps)
        for b, q in zip(sides, uv):
            d = np.diff(b.P, axis=0)
            d = d / np.maximum(np.linalg.norm(d, axis=1), 1e-300)[:, None]
            turn = np.zeros(len(b.P))
            turn[1:-1] = np.linalg.norm(np.diff(d, axis=0), axis=1)
            if b.N is not None and b.level:
                n = np.linalg.norm(np.diff(b.N, axis=0), axis=1)
                turn[1:-1] = np.maximum(turn[1:-1], 0.5 * (n[1:] + n[:-1]))
            go = np.abs(np.gradient(q, axis=0))
            turn *= go[:, axis] / np.maximum(go.sum(1), 1e-300)           # (a side across this direction says nothing about it)
            np.add.at(load, np.clip((q[:, axis] * steps).astype(int), 0, steps - 1), turn)
        total = load.sum()
        share = 0.75 * min(1.0, total / 1.5)
        load = np.convolve(np.pad(load, 2, mode="edge"), np.ones(5) / 5, "valid")
        load = (1.0 - share) / steps + share * load / max(load.sum(), 1e-300)
        at = np.concatenate([[0.0], np.cumsum(load)])
        at /= at[-1]
        x = np.linspace(0.0, 1.0, steps + 1)
        out.append((at, x) if np.abs(at - x).max() > 0.12 else None)
    return out


def basis(d, kn, t, der=0):
    """(len(t), CVs): the basis functions, or their der-th derivatives."""
    t = np.clip(np.asarray(t, float), 0.0, 1.0)
    n = len(kn) - d - 1
    at = np.clip(np.searchsorted(kn, t, "right") - 1, d, n - 1)
    B = np.zeros((len(t), len(kn) - 1))
    B[np.arange(len(t)), at] = 1.0
    for p in range(1, d + 1):
        m = len(kn) - 1 - p
        lo, hi = kn[p:p + m] - kn[:m], kn[p + 1:p + 1 + m] - kn[1:1 + m]
        il, ih = np.where(lo > 0, 1.0 / np.where(lo > 0, lo, 1.0), 0.0), np.where(hi > 0, 1.0 / np.where(hi > 0, hi, 1.0), 0.0)
        if p > d - der:                                   # the last `der` steps differentiate
            B = p * (B[:, :m] * il - B[:, 1:m + 1] * ih)
        else:
            B = (t[:, None] - kn[:m]) * il * B[:, :m] + (kn[p + 1:p + 1 + m] - t[:, None]) * ih * B[:, 1:m + 1]
    return B


class Sheet:
    """The surface's frame: degree, knots, and rows of its CVs for places and derivatives. box: (width, height) of the (u, v) square in units of
    the hole's half size, so that all derivatives are taken per true length."""

    def __init__(self, du, dv, su, sv, box, where=(None, None)):
        self.du, self.dv, self.ku, self.kv, self.box = du, dv, knots(du, su, where[0]), knots(dv, sv, where[1]), box
        self.nu, self.nv = du + su, dv + sv

    def rows(self, uv, i, j):
        A, B = basis(self.du, self.ku, uv[:, 0], i), basis(self.dv, self.kv, uv[:, 1], j)
        return (A[:, :, None] * B[:, None, :]).reshape(len(uv), self.nu * self.nv) / (self.box[0] ** i * self.box[1] ** j)

    def energy(self, inside, tension):
        """The energy's rows: [(rows (places, CVs), weights (places,), (i, j))] per derivative, and the places' (u, v)."""
        def places(d, kn):
            gp, gw = np.polynomial.legendre.leggauss(d if len(kn) == 2 * d + 2 else max(3, d - 1) if len(kn) < 2 * d + 8 else 3)
            c = np.unique(kn)
            h = np.diff(c)
            return (c[:-1, None] + 0.5 * h[:, None] * (gp + 1.0)).ravel(), (0.5 * h[:, None] * gw).ravel()
        (gu, wu), (gv, wv) = places(self.du, self.ku), places(self.dv, self.kv)
        U, V = np.meshgrid(gu, gv, indexing="ij")
        uv = np.stack([U.ravel(), V.ravel()], axis=1)
        w = np.outer(wu, wv).ravel() * self.box[0] * self.box[1]
        if inside is not None:
            w = w * np.where(inside(uv), 1.0, OUTSIDE)
        out = []
        for order, share in ((3, 1.0 - tension), (2, tension)):
            if share > 0.0:
                out += [(self.rows(uv, order - j, j), w * share * comb(order, j), (order - j, j)) for j in range(order + 1)]
        return out, uv


def aims(D):
    """The third derivatives {(i, j): (places, 3)} of a surface laid out in true size whose curvature does not change (Gauss and Weingarten): they
    lie in the surface, -II_ij W S_k. D: its first and second derivatives {(i, j): (places, 3)}."""
    a, b = D[1, 0], D[0, 1]
    n = np.cross(a, b)
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
    L, M, N = ((D[k] * n).sum(1)[:, None] for k in ((2, 0), (1, 1), (0, 2)))
    du, dv = -(L * a + M * b), -(M * a + N * b)                         # (the normal's derivatives)
    return {(3, 0): L * du, (2, 1): (2 * M * du + L * dv) / 3, (1, 2): (2 * M * dv + N * du) / 3, (0, 3): N * dv}


# ---------------------------------------------------------------- places of the border
def within(poly, q):
    """Which points q lie inside a closed polygon."""
    x, y = q[:, 0], q[:, 1]
    a, b = poly, np.roll(poly, -1, axis=0)
    out = np.zeros(len(q), bool)
    for (x0, y0), (x1, y1) in zip(a, b):
        if y0 != y1:
            out ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return out


def crosses(poly):
    """A closed polygon that meets itself."""
    a, b = poly, np.roll(poly, -1, axis=0)
    n = len(a)
    d = b - a

    def cr(p, q):
        return p[..., 0] * q[..., 1] - p[..., 1] * q[..., 0]
    r = a[None, :] - a[:, None]                                       # [i, j] = a_j - a_i
    den = cr(d[:, None], d[None, :])
    with np.errstate(divide="ignore", invalid="ignore"):
        t, s = cr(r, d[None, :]) / den, cr(r, d[:, None]) / den
    i, j = np.indices((n, n))
    far = (np.abs(i - j) > 1) & (np.abs(i - j) < n - 1)
    return bool((far & (np.abs(den) > 1e-300) & (t > 0) & (t < 1) & (s > 0) & (s < 1)).any())


def _box_turn(q):
    """The turn (radians) that gives a set of places the smallest upright box."""
    d = np.diff(np.vstack([q, q[:1]]), axis=0)
    size = np.hypot(d[:, 0], d[:, 1])
    ang = np.unique(np.round(np.arctan2(d[:, 1], d[:, 0])[size > 1e-9 * size.sum()] % (np.pi / 2), 4))
    best = (np.inf, 0.0)
    for a in ang:
        c, s = np.cos(a), np.sin(a)
        r = q @ np.array([[c, -s], [s, c]])
        area = float(np.prod(r.max(0) - r.min(0)))
        if area < best[0] * (1.0 - 1e-6):
            best = (area, a)
    return best[1]


def _polygon(sides):
    """Places on a polygon with the sides' lengths; its corners turn as the hole's do, all scaled to close."""
    L = np.array([length(b.P) for b in sides])
    if len(sides) < 3:
        s = np.concatenate([(sum(L[:i]) + _run(b.P) * L[i]) / L.sum() for i, b in enumerate(sides)])
        r = L.sum() / (2 * np.pi)
        return [r * np.stack([np.cos(2 * np.pi * x), np.sin(2 * np.pi * x)], axis=1) for x in np.split(s, np.cumsum([len(b.P) for b in sides])[:-1])]
    turn = []
    for i, b in enumerate(sides):
        c = sides[(i + 1) % len(sides)]
        a, d = b.P[-1] - b.P[-2], c.P[1] - c.P[0]
        turn.append(np.arccos(np.clip(a @ d / max(np.linalg.norm(a) * np.linalg.norm(d), 1e-300), -1.0, 1.0)))
    turn = np.array(turn)
    turn = np.maximum(turn, 0.15)
    turn *= 2 * np.pi / turn.sum()
    head = np.concatenate([[0.0], np.cumsum(turn)[:-1]])
    d = np.stack([np.cos(head), np.sin(head)], axis=1)
    lam = np.linalg.lstsq((d * np.sqrt(L)[:, None]).T, -(d * L[:, None]).sum(0), rcond=None)[0]        # lengths changed as little as closes it
    ln = np.maximum(L + lam * np.sqrt(L), 0.2 * L)
    at = np.vstack([[0.0, 0.0], np.cumsum(d * ln[:, None], axis=0)])
    at -= at[-1] * np.linspace(0.0, 1.0, len(at))[:, None]
    return [at[i] + (at[i + 1] - at[i]) * _run(b.P)[:, None] for i, b in enumerate(sides)]


def _pattern(sides):
    """The border laid flat like sheet metal: a plane line with the same lengths, the same bend within the surface (geodesic curvature) and the same
    corners. A hole in a developable surface closes by itself; what is missing elsewhere is spread evenly over the length. None without In."""
    if any(b.In is None or b.N is None for b in sides):
        return None
    turn, steps = [], []                                      # heading at each step, its length
    head, last = 0.0, None
    for b in sides:
        d = np.diff(b.P, axis=0)
        n = np.linalg.norm(d, axis=1)
        if n.min() <= 0:
            return None
        d = d / n[:, None]
        In = b.In[:-1] + b.In[1:]
        In = In - d * (In * d).sum(1)[:, None]
        In /= np.maximum(np.linalg.norm(In, axis=1), 1e-300)[:, None]
        t0 = np.vstack([d[:1], d])                            # (from one step to the next, in the plane tangent there)
        i0 = np.vstack([In[:1], In])
        if last is not None:
            t0[0], i0[0] = last
        for k in range(len(d)):
            up = np.cross(i0[k], t0[k])                       # (constant sign: the hole is on the left)
            c = d[k] - up * (up @ d[k])
            head += float(np.arctan2(c @ i0[k], c @ t0[k])) if len(turn) else 0.0
            turn.append(head)
        steps.append(n)
        last = d[-1], In[-1]
    b = sides[0]
    d = b.P[1] - b.P[0]
    end = head + float(np.arctan2(d @ last[1], d @ last[0]))
    n = np.concatenate(steps)
    s = np.cumsum(n) - 0.5 * n
    a = np.array(turn) + (2 * np.pi - end) * s / n.sum()
    at = np.vstack([[0.0, 0.0], np.cumsum(np.stack([np.cos(a), np.sin(a)], 1) * n[:, None], axis=0)])
    if np.linalg.norm(at[-1]) > 0.5 * n.sum():
        return None
    at -= at[-1] * (np.concatenate([[0.0], np.cumsum(n)]) / n.sum())[:, None]
    if crosses(at[:-1]):
        return None
    k = np.concatenate([[0], np.cumsum([len(x) for x in steps])])
    return [at[k[i]:k[i + 1] + 1] for i in range(len(sides))]


def _run(P):
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return s / max(s[-1], 1e-300)


class Layout:
    """Where the border lies in (u, v). uv: per side; box: true size of the unit square; loop: the closed outline; how: PLANE, POLYGON or EDGES."""

    def __init__(self, sides, untrimmed=False, turn=0.0, margin=0.02):
        P = np.concatenate([b.P for b in sides])
        self.centre = P.mean(0)
        area = 0.5 * np.cross(P - self.centre, np.roll(P, -1, axis=0) - self.centre).sum(0)
        size = np.linalg.norm(area)
        self.n = area / size if size > 0 else np.array([0.0, 0.0, 1.0])
        if untrimmed:
            self.how = "EDGES"
            a, b, c, d = sides
            e = [np.asarray(x.s) for x in sides]
            self.uv = [np.stack([e[0], 0 * e[0]], 1), np.stack([0 * e[1] + 1, e[1]], 1), np.stack([1 - e[2], 0 * e[2] + 1], 1),
                       np.stack([0 * e[3], 1 - e[3]], 1)]
            self.box = np.array([0.5 * (length(a.P) + length(c.P)), 0.5 * (length(b.P) + length(d.P))])
            self.loop, self.frame = None, None
            return
        x = np.eye(3)[np.argmin(np.abs(self.n))]
        x = x - self.n * (x @ self.n)
        x /= np.linalg.norm(x)
        self.frame = np.stack([x, np.cross(self.n, x)])
        q = [(b.P - self.centre) @ self.frame.T for b in sides]
        ring = np.concatenate([p[:-1] for p in q])
        true = sum(length(b.P) for b in sides)
        flat = all(np.linalg.norm(np.diff(p, axis=0), axis=1).min() > STEEP * np.linalg.norm(np.diff(b.P, axis=0), axis=1).min() for p, b in zip(q, sides))
        lean = min((float(np.abs(b.N @ self.n).min()) for b in sides if b.N is not None and b.level), default=1.0)
        sheet = _pattern(sides) if lean < UPRIGHT else None
        self.how = "PATTERN" if sheet else "PLANE" if flat and size > 1e-6 * true * true and not crosses(ring) else "POLYGON"
        if self.how in ("POLYGON", "PATTERN"):
            q = sheet or _polygon(sides)
            self.frame = None
            if crosses(np.concatenate([p[:-1] for p in q])):
                raise ValueError("the edges do not go round a hole that one surface can fill")
        self.turn, self.margin = turn, margin
        self._set(q)

    def _set(self, q, upright=True):
        """The unit square round the border's places q (per side, true lengths)."""
        ring = np.concatenate([p[:-1] for p in q])
        a, margin = _box_turn(ring) + self.turn if upright else 0.0, self.margin
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        q, ring = [p @ R for p in q], ring @ R
        lo, hi = ring.min(0), ring.max(0)
        m = margin * (hi - lo).max()
        self.lo, self.box, self.R = lo - m, hi - lo + 2 * m, R
        self.uv = [(p - self.lo) / self.box for p in q]
        self.loop = (ring - self.lo) / self.box

    def unrolled(self, sheet, X):
        """The border laid out again as the surface (sheet, CVs X) would lie when it is flattened with as little stretch as possible (Liu et al.
        2008, as rigid as possible, here with the surface's own basis functions). Returns the largest move (share of the size), or None."""
        g = (np.arange(36) + 0.5) / 36
        at = np.stack(np.meshgrid(g, g, indexing="ij"), -1).reshape(-1, 2)
        at = at[self.inside(at)]
        if len(at) < 40:
            return None
        R1, R2 = sheet.rows(at, 1, 0), sheet.rows(at, 0, 1)
        a, b = R1 @ X, R2 @ X
        G = np.stack([np.stack([(a * a).sum(1), (a * b).sum(1)], 1), np.stack([(a * b).sum(1), (b * b).sum(1)], 1)], 1)
        val, vec = np.linalg.eigh(G)
        J = np.einsum("kia,ka,kja->kij", vec, np.sqrt(np.maximum(val, 1e-12)), vec)        # (lengths and angles there as on the surface)
        A = R1.T @ R1 + R2.T @ R2
        A += np.eye(len(A)) * 1e-9 * np.trace(A) / len(A) + sheet.rows(at, 0, 0).sum(0)[:, None] * sheet.rows(at, 0, 0).sum(0)[None] * 1e-3 / len(at)
        Ai = np.linalg.pinv(A, rcond=1e-10)
        D = np.tile(np.eye(2), (len(at), 1, 1))
        size = float(self.box.max()) * 0.5
        for _ in range(40):
            u, _s, vt = np.linalg.svd(np.einsum("kij,kjl->kil", D, np.linalg.inv(J + 1e-9 * np.eye(2))))
            sign = np.sign(np.linalg.det(u @ vt))
            u[:, :, 1] *= sign[:, None]
            T = u @ vt @ J                                            # the wanted derivatives: the metric, turned
            c = Ai @ (R1.T @ T[:, :, 0] + R2.T @ T[:, :, 1])
            D1 = np.stack([R1 @ c, R2 @ c], axis=2)
            if np.abs(D1 - D).max() < 1e-7:
                break
            D = D1
        q = [p * self.box / size for p in self.uv]
        new = [sheet.rows(p, 0, 0) @ c for p in self.uv]
        if np.linalg.det(D).min() <= 0 or crosses(np.concatenate([p[:-1] for p in new])):
            return None
        shift = np.mean([p.mean(0) for p in new], axis=0) - np.mean([p.mean(0) for p in q], axis=0)
        moved = max(float(np.abs(b - shift - a).max()) for a, b in zip(q, new)) / 2.0
        self.frame, self.how = None, "UNROLLED"
        self._set([p * size for p in new], False)
        return moved

    def inward(self):
        """Unit directions into the hole at the border's places, in true lengths, per side."""
        q = [p * self.box for p in self.uv]
        ring = np.concatenate([p[:-1] for p in q])
        way = 1.0 if (ring[:, 0] * np.roll(ring[:, 1], -1) - ring[:, 1] * np.roll(ring[:, 0], -1)).sum() > 0 else -1.0
        out = []
        for p in q:
            d = np.gradient(p, axis=0)
            if np.linalg.norm(p[0] - p[-1]) < 1e-6 * self.box.max():
                d[0] = d[-1] = p[1] - p[-2]
            out.append(way * np.stack([-d[:, 1], d[:, 0]], axis=1) / np.maximum(np.linalg.norm(d, axis=1), 1e-300)[:, None])
        return out

    def inside(self, uv):
        return np.ones(len(uv), bool) if self.loop is None else within(self.loop, uv)

    def place(self, P):
        """(u, v) of points seen along the middle normal, or None (POLYGON, EDGES)."""
        return None if self.frame is None else ((P - self.centre) @ self.frame.T @ self.R - self.lo) / self.box


# ---------------------------------------------------------------- the solution
class Fill:
    def __init__(self, sides, guides=(), tol=(0.01, 0.1, 0.05), tension=0.0, untrimmed=False, turn=0.0, guide_tol=None, uneven=False):
        """tol: position (length), tangent (degrees), curvature (share of the border's largest)."""
        self.layout, self.uneven = Layout(sides, untrimmed, turn), uneven
        self.sides, self.tol, self.tension = sides, tol, min(max(tension, 0.0), 1.0)
        self._sized()
        self.P = np.concatenate([b.P for b in sides])
        self.level = np.concatenate([np.full(len(b.P), b.level) for b in sides])
        self.N = np.concatenate([np.zeros_like(b.P) if b.N is None else b.N for b in sides])
        self.W = np.concatenate([np.zeros((len(b.P), 3, 3)) if b.W is None else b.W for b in sides])
        # the normals of neighbouring sides may point apart: only their line counts, but the energy needs none of it
        self.bend = float(max(np.linalg.norm(self.W[self.level == 2], axis=(1, 2)).max(initial=0.0), 0.05 / self.half))
        # where the surroundings do not agree at a corner no surface can meet both: near it these conditions count little
        self.w1, self.w2, self.corner = np.ones(len(self.P)), np.ones(len(self.P)), 0.0
        k = np.concatenate([[0], np.cumsum([len(b.P) for b in sides])])
        for i, b in enumerate(sides if len(sides) > 1 else ()):
            a = sides[i - 1]
            _turn, ang, bent = corner(a, b)
            for j, x, way in ((i - 1, a, -1), (i, b, 1)):
                j %= len(sides)
                at = np.arange(k[j], k[j + 1])[_run(x.P) <= CORNER if way > 0 else _run(x.P) >= 1.0 - CORNER]
                if min(a.level, b.level) >= 1 and ang > 0.5 * tol[1]:
                    self.w1[at], self.w2[at] = SMALL, SMALL
                    self.corner = max(self.corner, ang)
                if min(a.level, b.level) >= 2 and bent > 0.5 * tol[2] * self.bend:
                    self.w2[at] = SMALL
        g = [np.asarray(x, float) for x in guides]
        self.G = np.concatenate(g) if g else np.zeros((0, 3))
        self.guide_tol = guide_tol or tol[0]
        self.X, self.sheet, self.first = None, None, (1.0, 1.0, 1.0)
        self.upright = self.layout.how == "PLANE" and np.abs(self.N[self.level > 0] @ self.layout.n).min(initial=1.0) >= UPRIGHT
        if not self.upright and self.layout.how != "EDGES":
            self._unroll()

    def _into(self, D):
        """Across the border the surface goes on into the hole at its true size (else it could shrink there to nothing and call any G2 met): the
        conditions' matrix and right side, only along that direction."""
        lay = self.layout
        if lay.loop is None or not (self.level > 0).any():
            return None
        q, B, has = np.concatenate(lay.inward()), np.zeros_like(self.P), self.level > 0
        if self.upright:                                      # (seen along the middle normal)
            nu = q @ lay.R.T @ lay.frame
            B[has] = nu[has] - lay.n * ((self.N[has] * nu[has]).sum(1) / (self.N[has] @ lay.n))[:, None]
        else:
            has &= np.concatenate([np.full(len(b.P), b.In is not None) for b in self.sides])
            if not has.any():
                return None
            B[has] = np.concatenate([np.zeros_like(b.P) if b.In is None else b.In for b in self.sides])[has]
        size = np.linalg.norm(B[has], axis=1)
        d = B[has] / size[:, None]
        R = q[has, :1] * D[1, 0][has] + q[has, 1:] * D[0, 1][has]
        A = (d[:, :, None] * R[:, None, :]).reshape(len(R), -1) * ACROSS
        return gram(A), A.T @ (size * ACROSS)

    def _unroll(self):
        for _ in range(8):
            self.solve(6, 6, 1, 1, rounds=4)
            moved = self.layout.unrolled(self.sheet, (self.X - self.layout.centre) / self.half)
            if moved is None:
                break
            self._sized()
            if moved < 3e-3:
                break
        self.layout._set([p * self.layout.box for p in self.layout.uv])
        self._sized()

    def _sized(self):
        self.half = 0.5 * float(self.layout.box.max())
        self.box = self.layout.box / self.half
        self.uv = np.concatenate(self.layout.uv)

    def solve(self, du, dv, su, sv, rounds=ROUNDS, warm=False):
        """The CVs (nu * nv, 3) for this degree and these spans. warm: begin with the shape solved last."""
        h, c = self.half, self.layout.centre
        sh = Sheet(du, dv, su, sv, self.box, bends(self.sides, self.layout.uv) if self.uneven and max(su, sv) > 1 else (None, None))
        n = sh.nu * sh.nv
        w0, w1, w2 = h / self.tol[0], 1.0 / np.radians(self.tol[1]), 1.0 / max(self.tol[2] * self.bend * h, 1e-9)
        w0, w1, w2 = w0 * self.first[0], w1 * self.first[1], w2 * self.first[2]
        m = len(self.uv)
        D = {k: sh.rows(self.uv, *k) for k in ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2))}
        P = (self.P - c) / h
        W = self.W * h
        a = 1.0 / m
        S0 = gram(D[0, 0]) * (w0 * w0 * a)
        one = np.nonzero(self.level >= 1)[0]
        two = np.nonzero(self.level >= 2)[0]
        parts, places = sh.energy(None if self.layout.loop is None else self.layout.inside, self.tension)
        look = None if self.upright else {k: sh.rows(places, *k) for k in ((1, 0), (0, 1), (2, 0), (1, 1), (0, 2))}
        pull = PULL * (1.0 if self.upright else 5.0)
        K = pull * gram(np.concatenate([R * np.sqrt(w)[:, None] for R, w, _k in parts]))
        base = np.zeros((3 * n, 3 * n))
        for q in range(3):
            base[q * n:(q + 1) * n, q * n:(q + 1) * n] = S0 + K
        rhs0 = np.concatenate([D[0, 0].T @ P[:, q] * (w0 * w0 * a) for q in range(3)])

        def rows(R, N):                                       # rows R (k, n) times the normal's components: (k, 3 n)
            return (N[:, :, None] * R[:, None, :]).reshape(len(R), 3 * n)
        if len(one):
            base += gram(np.concatenate([rows(D[k][one], self.N[one]) * (w1 * self.w1[one])[:, None] for k in ((1, 0), (0, 1))])) * a
        into = self._into(D)
        if into is not None:
            base += into[0] * a
            rhs0 += into[1] * a
        X = None
        # what the next round needs of the last shape: its derivatives at the border and at the energy's places
        slopes = curves = None
        if warm and self.X is not None:
            old, X0 = self.sheet, (self.X - c) / h
            slopes = [old.rows(self.uv[two], *k) @ X0 for k in ((1, 0), (0, 1))]
            curves = None if look is None else {k: old.rows(places, *k) @ X0 for k in look}
        G = (self.G - c) / h
        guv = self.layout.place(self.G) if len(G) else None
        gn = np.tile(self.layout.n, (len(G), 1)) if len(G) else None
        for r in range(rounds):
            M, b = base.copy(), rhs0.copy()
            if curves is not None:                            # strongly curved: what lies along the surface is no change of curvature
                F = aims(curves)
                b += pull * sum((R.T * w) @ F[k] for R, w, k in parts if k in F).T.ravel()
            if len(two) and slopes is not None:
                N2, W2 = self.N[two], W[two]
                Su, Sv = slopes
                stack = []
                WSu, WSv = np.einsum("kij,kj->ki", W2, Su), np.einsum("kij,kj->ki", W2, Sv)
                R10, R01 = D[1, 0][two], D[0, 1][two]
                for (k, A1, B1, A2, B2, t) in (((2, 0), R10, WSu, R10, WSu, Su), ((1, 1), R10, WSv, R01, WSu, Sv), ((0, 2), R01, WSv, R01, WSv, Sv)):
                    A = (rows(D[k][two], N2) - rows(A1, B1) - rows(A2, B2)) * (w2 * self.w2[two])[:, None]
                    y = -np.einsum("ki,ki->k", t, B1 if k != (1, 1) else WSu) * w2 * self.w2[two]
                    stack.append(A)
                    b += A.T @ y * a
                M += gram(np.concatenate(stack)) * a
            if len(G) and guv is not None:
                R = sh.rows(guv, 0, 0)
                A = rows(R, gn) * (h / self.guide_tol)
                M += A.T @ A / len(G)
                b += A.T @ (np.einsum("ki,ki->k", G, gn) * (h / self.guide_tol)) / len(G)
            M[np.diag_indices(3 * n)] += 1e-12 * np.trace(M) / (3 * n)
            new = np.linalg.solve(M, b).reshape(3, n).T
            if not np.abs(new).max() < 1e30:                  # (half the hole is 1; some come back from 1e4: only what would overflow)
                raise np.linalg.LinAlgError("gone astray")
            step = np.inf if X is None else float(np.abs(D[0, 0] @ (new - X)).max() + np.abs(D[1, 0] @ (new - X)).max())
            X = new
            slopes = [D[k][two] @ X for k in ((1, 0), (0, 1))]
            curves = None if look is None else {k: R @ X for k, R in look.items()}
            if len(G):
                guv, gn = self._nearest(sh, X, G, guv)
            if step < STILL:
                break
        self.X, self.sheet = X * h + c, sh
        return self.X

    def _nearest(self, sh, X, G, uv):
        """The surface's places nearest to the guides' points and its normals there."""
        if uv is None or not np.isfinite(uv).all():
            g = np.linspace(0.02, 0.98, 25)
            q = np.stack(np.meshgrid(g, g, indexing="ij"), -1).reshape(-1, 2)
            q = q[self.layout.inside(q)]
            S = sh.rows(q, 0, 0) @ X
            uv = q[np.argmin(((G[:, None] - S[None]) ** 2).sum(-1), axis=1)]
        uv = np.clip(uv, 0.0, 1.0)
        for _ in range(4):
            S, Su, Sv = (sh.rows(uv, *k) @ X for k in ((0, 0), (1, 0), (0, 1)))
            d = G - S
            a, b, c = (Su * Su).sum(1), (Su * Sv).sum(1), (Sv * Sv).sum(1)
            p, q = (d * Su).sum(1), (d * Sv).sum(1)
            det = np.maximum(a * c - b * b, 1e-12 * a * c + 1e-300)
            uv = np.clip(uv + np.stack([(c * p - b * q) / det / self.box[0], (a * q - b * p) / det / self.box[1]], 1), 0.0, 1.0)
        Su, Sv = (sh.rows(uv, *k) @ X for k in ((1, 0), (0, 1)))
        n = np.cross(Su, Sv)
        return uv, n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]

    def measure(self):
        """How well the border is met: "sides": [(G0 (length), G1 (degrees), G2 (share of the border's largest curvature))] (None: not known there),
        "G0", "G1", "G2": the worst where it is asked for (not beside a corner where the surroundings disagree), "guide" (length),
        "corner" (degrees between the surroundings at the worst corner)."""
        out, X, k = [], self.X, 0
        D = {q: self.sheet.rows(self.uv, *q) @ X for q in ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2))}
        for b in self.sides:
            at = np.arange(k, k + len(b.P))
            k += len(b.P)
            g0, g1, g2 = float(np.linalg.norm(D[0, 0][at] - b.P, axis=1).max()), None, None
            if b.N is not None:
                Su, Sv = D[1, 0][at], D[0, 1][at]
                n = np.cross(Su, Sv)
                n /= np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
                off = np.degrees(np.arcsin(np.clip(np.linalg.norm(np.cross(n, b.N), axis=1), 0.0, 1.0)))
                g1 = float(off[self.w1[at] == 1.0].max(initial=0.0))
                if b.W is not None:
                    t = np.cross(b.N, np.gradient(b.P, axis=0))                     # across the side
                    t /= np.maximum(np.linalg.norm(t, axis=1), 1e-300)[:, None]
                    n *= np.where((n * b.N).sum(1) < 0, -1.0, 1.0)[:, None]
                    e, f, g = (Su * Su).sum(1), (Su * Sv).sum(1), (Sv * Sv).sum(1)
                    p, q, det = (t * Su).sum(1), (t * Sv).sum(1), np.maximum(e * g - f * f, 1e-300)
                    x, y = (g * p - f * q) / det, (e * q - f * p) / det               # t = x Su + y Sv
                    l, m, r = ((D[z][at] * n).sum(1) for z in ((2, 0), (1, 1), (0, 2)))
                    bend = l * x * x + 2 * m * x * y + r * y * y
                    g2 = float(np.abs(bend - np.einsum("ki,kij,kj->k", t, b.W, t))[self.w2[at] == 1.0].max(initial=0.0)) / self.bend
            out.append((g0, g1, g2))
        r = {"sides": out, "G0": max(x[0] for x in out), "guide": 0.0, "corner": self.corner}
        r["G1"] = max((x[1] for x, b in zip(out, self.sides) if b.level >= 1), default=0.0)
        r["G2"] = max((x[2] for x, b in zip(out, self.sides) if b.level >= 2), default=0.0)
        if len(self.G):
            c, h = self.layout.centre, self.half
            q, n = self._nearest(self.sheet, (X - c) / h, (self.G - c) / h, None)
            r["guide"] = float(np.linalg.norm(self.sheet.rows(q, 0, 0) @ X - self.G, axis=1).max())
        return r

    def loop(self):
        """The border in (u, v) as the trim: [[u, v], ...] (its last point goes on to its first), through the sides' fine points; None: the surface's own edges."""
        if self.layout.loop is None:
            return None
        out = []
        for b, q in zip(self.sides, self.layout.uv):
            P = b.fine
            s, r = _run(b.P), _run(P)
            at = np.stack([np.interp(r, s, q[:, 0]), np.interp(r, s, q[:, 1])], 1)
            c, h = self.layout.centre, self.half
            uv, _n = self._nearest(self.sheet, (self.X - c) / h, (P - c) / h, at)
            out.append(uv)
        for i in range(len(out)):                             # one point per corner
            m = 0.5 * (out[i - 1][-1] + out[i][0])
            out[i - 1][-1] = out[i][0] = m
        ring = np.concatenate([x[:-1] for x in out])
        return [[float(a), float(b)] for a, b in ring]

    def flip(self):
        """The surface turned over (its u the other way round) when its normal is against most of the surroundings'."""
        Su, Sv = self.sheet.rows(self.uv, 1, 0) @ self.X, self.sheet.rows(self.uv, 0, 1) @ self.X
        if (np.cross(Su, Sv) * self.N).sum() >= 0:
            return False
        s, lay = self.sheet, self.layout
        self.X = self.X.reshape(s.nu, s.nv, 3)[::-1].reshape(-1, 3)
        s.ku = 1.0 - s.ku[::-1]
        turn = np.array([1.0, 0.0]), np.array([-1.0, 1.0])
        lay.uv = [turn[0] + turn[1] * q for q in lay.uv]
        lay.loop = None if lay.loop is None else turn[0] + turn[1] * lay.loop
        self.uv = np.concatenate(lay.uv)
        lay.frame = None
        return True

    def surface(self):
        """(du, dv, ku, kv, nu, nv, points, None)."""
        s = self.sheet
        return (s.du, s.dv, [float(x) for x in s.ku], [float(x) for x in s.kv], s.nu, s.nv, [tuple(map(float, p)) for p in self.X], None)

    def folds(self):
        """The share of the hole in which the surface turns back on itself."""
        g = np.linspace(0.01, 0.99, 33)
        q = np.stack(np.meshgrid(g, g, indexing="ij"), -1).reshape(-1, 2)
        q = q[self.layout.inside(q)]
        if not len(q):
            return 0.0
        n = np.cross(self.sheet.rows(q, 1, 0) @ self.X, self.sheet.rows(q, 0, 1) @ self.X)
        size = np.linalg.norm(n, axis=1)
        n /= np.maximum(size, 1e-300)[:, None]
        if self.upright:                                      # seen along the middle normal the hole does not fold
            return float((np.abs(n @ self.layout.n) < 0.02).mean() + min((n @ self.layout.n > 0).mean(), (n @ self.layout.n < 0).mean()))
        uv = np.round((q - 0.01) / (g[1] - g[0])).astype(int)
        at = {tuple(k): i for i, k in enumerate(uv)}
        bad = sum(1 for k, i in at.items() for d in ((1, 0), (0, 1)) if (j := at.get((k[0] + d[0], k[1] + d[1]))) is not None and n[i] @ n[j] < 0)
        return bad / len(q)


def misses(m, tol, guide_tol=None, upto=2):
    """How far a measured fill is from its tolerances (upto: 0 position, 1 also tangent, 2 also curvature): at most 1 when all are kept."""
    return max([m["G0"] / tol[0], m["G1"] / tol[1], m["G2"] / tol[2]][:upto + 1] + [m["guide"] / (guide_tol or tol[0])])


def tries(level, max_degree, max_spans, aspect):
    """(du, dv, su, sv) in the order they are tried: single spans of rising degree, then more spans of the least degree."""
    least = {0: 3, 1: 4, 2: 5}[level]
    top = max(max_degree, 3)
    least = min(least, top)
    out = [(d, d, 1, 1) for d in range(least, top + 1)]
    deg = min(max(least, 5 if level == 2 else 4 if level else 3), top)
    for s in LADDER[1:]:
        if s > max_spans:
            break
        a, b = max(1, round(s * min(1.0, aspect))), max(1, round(s * min(1.0, 1.0 / aspect)))
        if (deg, deg, a, b) not in out:
            out.append((deg, deg, a, b))
    return out


def fill(sides, guides=(), tol=(0.01, 0.1, 0.05), max_degree=7, max_spans=8, tension=0.0, untrimmed=False, turn=0.0, explicit=None, guide_tol=None, uneven=False):
    """(Fill solved, its measures): the fewest CVs that keep the tolerances, else the best that was tried. explicit: (du, dv, su, sv) as given."""
    F = Fill(sides, guides, tol, tension, untrimmed, turn, guide_tol, uneven)
    level = max(b.level for b in sides)
    best = None
    # What cannot be met gives way: the curvature first, then the tangent; the edges themselves are met as long as any shape can.
    for upto, F.first in ((2, (1.0, 1.0, 1.0)), (1, (10.0, 3.0, 0.1)), (0, (30.0, 1.0, 0.03)))[:level + 1]:
        done = []
        for t in [explicit] if explicit else tries(level, max_degree, max_spans, F.box[0] / F.box[1]):
            try:
                F.solve(*t, warm=F.layout.how != "UNROLLED")       # (a strongly curved one may have gone astray with few CVs)
            except np.linalg.LinAlgError:
                F.X = None                                            # (the next one starts anew)
                continue
            m = F.measure()
            m["degree"], m["spans"] = t[:2], t[2:]
            off = misses(m, tol, guide_tol, upto)
            if not np.isfinite(off) or m["G0"] > 2.0 * F.half:          # (gone astray)
                F.X = None
                continue
            done.append((off, F.X, F.sheet, m))
            if off <= 1.0:
                break
        if not done:
            continue
        few = next(x for x in done if x[0] <= max(1.0, 1.5 * min(y[0] for y in done)))        # (none keeps them: few CVs, nearly as good as the best)
        if best is None or misses(few[3], tol, guide_tol, upto) < 0.7 * misses(best[3], tol, guide_tol, upto):
            best = few
        F.X, F.sheet = best[1], best[2]
        if misses(best[3], tol, guide_tol, upto - 1 if upto else 0) <= 1.0:
            break
    if best is None:
        raise ValueError("no surface found for these edges")
    F.X, F.sheet = best[1], best[2]
    best[3]["kept"] = misses(best[3], tol, guide_tol) <= 1.0
    return F, best[3]


def fill_any(sides, guides=(), **how):
    """`fill`, and where no surface meets the sides as asked (the edges missed, folds, far from tangent): the same with G1 at most, then in position
    only. Its measures also hold "cap": the continuity it came down to, or None."""
    size = float(np.ptp(np.concatenate([b.P for b in sides]), axis=0).max())
    tol, best, error = how.get("tol", (0.01, 0.1, 0.05)), None, None
    top = max(b.level for b in sides)
    for cap in range(top, -1, -1):
        now = []
        for b in sides:
            b = copy(b)
            b.level = min(b.level, cap)
            now.append(b)
        try:
            F, m = fill(now, guides, **how)
        except (ValueError, np.linalg.LinAlgError) as e:
            error = error or e
            continue
        m["cap"] = cap if cap < top else None
        off = (m["G0"] > max(5.0 * tol[0], 0.002 * size)) + (m["G0"] > 0.02 * size) + 2 * (F.folds() > 0) + (m["G1"] > max(5.0, 10.0 * tol[1]))
        if best is None or off < best[0]:
            best = off, F, m
        if not off or how.get("explicit"):
            break
    if best is None:
        raise error or ValueError("no surface found for these edges")
    return best[1], best[2]


# ---------------------------------------------------------------- borders from surfaces and curves
def path_border(sc, S, uv, duv, into, level=2, n=0, s=None):
    """A line on a surface as a side: uv (m, 2) its places close together, duv (m, 2) its direction there; into: +1 when the hole lies to the left
    of it in (u, v), -1 to the right, 0: not known (`facing`). About n of the places become samples."""
    uv, duv = np.asarray(uv, float), np.asarray(duv, float)
    n = min(n or 81, len(uv))
    at = np.unique(np.round(np.linspace(0, len(uv) - 1, n)).astype(int))
    P, N, W, In, gone = [], [], [], [], []
    fine = np.array(sc.surface_eval(S, [(float(a), float(b)) for a, b in uv])[0], float).reshape(-1, 3)
    long = length(fine)
    for i in at:
        D = [[np.array(x, float) for x in row] for row in sc.surface_derivs(S, float(uv[i][0]), float(uv[i][1]), 2)]
        Su, Sv = D[1][0], D[0][1]
        P.append(D[0][0])
        f = second_form(Su, Sv, D[2][0], D[1][1], D[0][2])
        T = Su * duv[i][0] + Sv * duv[i][1]
        w = None if f is None else np.cross(f[0], T)          # to the left of the line
        if f is None or not np.linalg.norm(w) > 0 or not np.linalg.norm(f[1]) * long < 1e5:        # (a pole of the surface: as beside it)
            gone.append(len(N))
            f, w = (np.zeros(3), np.zeros((3, 3))), np.array([1.0, 0.0, 0.0])
        N.append(f[0]), W.append(f[1]), In.append(w / np.linalg.norm(w) * (into or 1.0))
    good = [i for i in range(len(P)) if i not in gone]
    if not good:
        raise ValueError("an edge's surface has no normal there")
    for i in gone:
        j = min(good, key=lambda q: abs(q - i))
        N[i], W[i], In[i] = N[j], W[j], In[j]
    P = np.array(P)
    return Border(P, N, W, _run(P) if s is None else np.asarray(s, float)[at], level, In, into == 0, fine)


def edge_border(sc, S, edge, level=2, n=0):
    """A surface's own edge ("U0", "U1", "V0", "V1") as a side: the hole lies beyond it."""
    (u0, u1), (v0, v1) = ((k[d], k[-d - 1]) for d, k in ((S[0], S[2]), (S[1], S[3])))
    t = np.linspace(0.0, 1.0, FINE)
    one = np.ones_like(t)
    if edge[0] == "U":
        uv, d = np.stack([one * (u0 if edge[1] == "0" else u1), v0 + (v1 - v0) * t], 1), (0.0, 1.0)
        into = 1.0 if edge[1] == "0" else -1.0                # (beyond U0 lies -u: the left of a line that runs up v)
    else:
        uv, d = np.stack([u0 + (u1 - u0) * t, one * (v0 if edge[1] == "0" else v1)], 1), (1.0, 0.0)
        into = -1.0 if edge[1] == "0" else 1.0
    return path_border(sc, S, uv, np.tile(d, (FINE, 1)), into, level, n, t)


def curve_border(sc, c, n=81):
    """A free curve as a side (position only) or a guide."""
    d, k = c[0], c[1]
    P = np.array([sc.curve_eval(c, float(t), 0)[0] for t in np.linspace(k[d], k[-d - 1], FINE)], float)
    at = np.linspace(0, FINE - 1, n).astype(int)
    return Border(P[at], fine=P)
