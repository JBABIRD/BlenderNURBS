# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper's maths (numpy only, no Blender): where gauges touch a car front. The rules are those of UN Regulation No. 127, 04 series of
amendments, Supplement 2 (paragraph numbers below).

Everything here is in millimetres in the car's frame: x to the rear, z up from the ground reference plane, y to the side (0 = centre plane).
The skin is a list of `Part`s: triangles with the (u, v) of their points. A line is found in two steps: on the triangles, cut by many
planes (every place where the gauge could touch), then on the surfaces themselves (`refine`), so that the triangles' coarseness does not matter.

- `touch`: a straight edge moved square to itself against a section, the place where it touches. With `length` the edge is held with its
  middle at the contact, as the regulation's figure 9 draws it: half its length on both sides has to be clear of the skin.
- `tape`: a taut tape laid over a section from a point on: it bridges hollows (the upper hull of the section seen square to 45 degrees).
- `offset_line`: a line on the skin moved by a taut tape square to it."""
import functools
import hashlib
import math

import numpy as np

FINE = 4.0              # points on a section are at most this far apart
MARGIN = 3.0            # what lies this close to the first contact on the triangles is looked at on the surfaces (they lie off by less)
TOUCH = 0.01            # two places touch at the same time when the edge clears one of them by no more than this
JUMP = 60.0             # neighbouring points of a line further apart than this (and than three sections) are not joined
SMALL = 3e-4


def ended(g):
    """What a generator returns at its end."""
    while True:
        try:
            next(g)
        except StopIteration as e:
            return e.value


def pausing(steps):
    """For a generator function that yields now and then and ends with its result: called as usual it runs in one go, `.steps(...)` is the generator (so that
    Blender can go on in between)."""
    @functools.wraps(steps)
    def run(*args, **kw):
        return ended(steps(*args, **kw))
    run.steps = steps
    return run


class Part:
    """One surface or mesh: P (n, 3) points, T (m, 3) triangles, uv (n, 2) or None; frames(uv) -> (P, Pu, Pv) on the surface; inside(uv) ->
    which (u, v) lie on the trimmed surface; box() -> u0, u1, v0, v1. mark: what it was made from (bytes; b"": not known)."""

    def __init__(self, P, T, uv=None, frames=None, inside=None, role="", name="", box=None):
        self.P, self.T, self.uv, self.frames, self.inside, self.role, self.name = np.asarray(P, float), np.asarray(T, int), uv, frames, inside, role, name
        self.box, self.mark, self._boxes = box, b"", None
        self.lo, self.hi = (self.P.min(0), self.P.max(0)) if len(self.P) else (np.full(3, np.inf), np.full(3, -np.inf))


    def boxes(self):
        """The triangles' boxes (single precision, a little larger): (lowest (m, 3), highest (m, 3))."""
        if self._boxes is None:
            X = self.P[self.T]
            self._boxes = (X.min(1) - 0.01).astype(np.float32), (X.max(1) + 0.01).astype(np.float32)
        return self._boxes


# --------------------------------------------------------------------------- sections

class Segs:
    """Pieces of sections: k (plane number), part (number), A and B (n, 5: x y z u v)."""

    def __init__(self, k, part, A, B):
        self.k, self.part, self.A, self.B = k, part, A, B

    def take(self, m):
        return Segs(self.k[m], self.part[m], self.A[m], self.B[m])

    @staticmethod
    def join(some):
        some = [s for s in some if len(s.k)]
        if not some:
            return Segs(np.zeros(0, int), np.zeros(0, int), np.zeros((0, 5)), np.zeros((0, 5)))
        return Segs(*(np.concatenate([getattr(s, a) for s in some]) for a in ("k", "part", "A", "B")))


def corners(parts, numbers=None):
    """The triangles of the parts as (m, 3, 5) (x y z u v), and the part of each."""
    out, of = [], []
    for i, p in enumerate(parts):
        n = i if numbers is None else numbers[i]
        if len(p.T):
            Q = np.concatenate([p.P, p.uv if p.uv is not None else np.zeros((len(p.P), 2))], axis=1)
            out.append(Q[p.T])
            of.append(np.full(len(p.T), n))
    if not out:
        return np.zeros((0, 3, 5)), np.zeros(0, int)
    return np.concatenate(out), np.concatenate(of)


def _crossing(V, over):
    """The two places where the outlines of triangles V (n, 3, 5) cross a plane; over (n, 3): signed distances, one of three on another side."""
    up = over >= 0.0
    odd = np.where(up[:, 0] == up[:, 1], 2, np.where(up[:, 0] == up[:, 2], 1, 0))
    r = np.arange(len(V))
    i, j = (odd + 1) % 3, (odd + 2) % 3
    a, da = V[r, odd], over[r, odd]
    t1, t2 = da / (da - over[r, i]), da / (da - over[r, j])
    return a + t1[:, None] * (V[r, i] - a), a + t2[:, None] * (V[r, j] - a)


def cut(V, of, axis, planes):
    """Sections of triangles (corners) with the planes "coordinate `axis` = planes[k]" (ascending)."""
    x = V[:, :, axis]
    k0, k1 = np.searchsorted(planes, x.min(1), side='right'), np.searchsorted(planes, x.max(1), side='right')
    n = k1 - k0
    row = np.repeat(np.arange(len(V)), n)
    k = np.arange(len(row)) - np.repeat(np.cumsum(n) - n, n) + k0[row]
    A, B = _crossing(V[row], x[row] - planes[k][:, None])
    return Segs(k, of[row], A, B)


@pausing
def cut_across(V, of, at, normals, reach):
    """Sections with the planes through at[k] square to normals[k], only within `reach` of that point."""
    c = V[:, :, :3].mean(1)
    r = np.sqrt(((V[:, :, :3] - c[:, None]) ** 2).sum(2).max(1)) + reach
    out = []
    for k, (p, n) in enumerate(zip(at, normals)):
        yield
        i = np.flatnonzero(((c - p) ** 2).sum(1) < r * r)
        d = (V[i][:, :, :3] - p) @ n
        up = d >= 0.0
        m = (up.any(1)) & ~(up.all(1))
        i, d = i[m], d[m]
        if len(i):
            A, B = _crossing(V[i], d)
            out.append(Segs(np.full(len(i), k), of[i], A, B))
    return Segs.join(out)


def points(segs, zlim=None, fine=FINE):
    """(k, part, Q (n, 5)): the sections as points at most `fine` apart; zlim: only from z to z, with points at these heights."""
    k, part, A, B = segs.k, segs.part, segs.A, segs.B
    if zlim is not None:
        za, zb = A[:, 2], B[:, 2]
        d = np.where(np.abs(zb - za) > 1e-12, zb - za, 1e-12)
        t = np.sort(np.stack([(zlim[0] - za) / d, (zlim[1] - za) / d]), axis=0)
        flat = np.abs(zb - za) <= 1e-12
        t0, t1 = np.where(flat, 0.0, np.maximum(t[0], 0.0)), np.where(flat, 1.0, np.minimum(t[1], 1.0))
        ok = np.where(flat, (za >= zlim[0]) & (za <= zlim[1]), t0 <= t1)
        k, part, A, B, t0, t1 = k[ok], part[ok], A[ok], B[ok], t0[ok], t1[ok]
        A, B = A + t0[:, None] * (B - A), A + t1[:, None] * (B - A)
    n = np.maximum(1, np.ceil(np.linalg.norm((B - A)[:, :3], axis=1) / fine).astype(int)) + 1
    row = np.repeat(np.arange(len(k)), n)
    t = (np.arange(len(row)) - np.repeat(np.cumsum(n) - n, n)) / (n[row] - 1)
    return k[row], part[row], A[row] + t[:, None] * (B[row] - A[row])


# --------------------------------------------------------------------------- on the surfaces themselves

STEPS = np.array([-1.0, -0.6, -0.25, 0.0, 0.25, 0.6, 1.0])


def _into_plane(p, w, E, C, turns=2):
    """(u, v) moved so that the surface point lies in the plane E . x = C."""
    for _turn in range(turns):
        X, U, V = p.frames(w)
        a, b = (U * E).sum(1), (V * E).sum(1)
        g = a * a + b * b
        size = (U * U).sum(1) + (V * V).sum(1)
        w = w - np.where(g > 1e-8 * size, ((X * E).sum(1) - C) / np.maximum(g, 1e-300), 0.0)[:, None] * np.stack([a, b], axis=1)
    return w


@pausing
def refine(parts, part, Q, E, C, value, zlim=None, reach=6.0):
    """From places Q (n, 5) in the planes E[i] . p = C[i] along the section of their own surface to the largest value(rows, points): (P (n, 3), uv,
    value). Climbs in steps of `reach` while the best lies at the end of what was looked at, else looks closer. Only on the trimmed surface."""
    P, uv = Q[:, :3].copy(), Q[:, 3:].copy()
    best = value(np.arange(len(Q)), P)
    m = len(STEPS)
    for i in np.unique(part) if len(part) else ():
        p = parts[i]
        if p.frames is None or p.uv is None:
            continue
        rows = np.flatnonzero(part == i)
        X, Pu, Pv = p.frames(uv[rows])
        P[rows] = X
        best[rows] = value(rows, X)
        size = np.full(len(rows), reach)
        for _turn in range(26):
            yield
            go = np.flatnonzero(size > SMALL)
            if not len(go):
                break
            r = rows[go]
            a, b = (Pu[go] * E[r]).sum(1), (Pv[go] * E[r]).sum(1)
            way = np.stack([b, -a], axis=1)
            pace = np.linalg.norm(b[:, None] * Pu[go] - a[:, None] * Pv[go], axis=1)
            still = pace < 1e-9 * (1.0 + np.abs(a) + np.abs(b)) ** 2
            size[go[still]] = 0.0
            way /= np.where(still, 1.0, pace)[:, None]
            w = (uv[r][:, None] + (size[go][:, None] * STEPS)[:, :, None] * way[:, None]).reshape(-1, 2)
            rr = np.repeat(r, m)
            w = _into_plane(p, w, E[rr], C[rr])
            X, U, V = p.frames(w)
            f = value(rr, X)
            good = np.abs((X * E[rr]).sum(1) - C[rr]) < 0.01
            if p.inside is not None:
                good &= p.inside(w)
            if zlim is not None:
                good &= (X[:, 2] >= zlim[0]) & (X[:, 2] <= zlim[1])
            f = np.where(good, f, -np.inf).reshape(-1, m)
            j = np.argmax(f, axis=1)
            top = f[np.arange(len(go)), j]
            better = top > best[r]
            pick = np.arange(len(go)) * m + j
            q, t = go[better], pick[better]
            uv[rows[q]], P[rows[q]], best[rows[q]] = w[t], X[t], top[better]
            Pu[q], Pv[q] = U[t], V[t]
            end = better & ((j == 0) | (j == m - 1))
            size[go[~end]] *= 0.3
    return P, uv, best


# --------------------------------------------------------------------------- a straight edge against sections

def _tops(key, h):
    """The index of the largest h for each value of key."""
    o = np.lexsort((h, key))
    last = np.flatnonzero(np.append(key[o][1:] != key[o][:-1], True)) if len(o) else np.zeros(0, int)
    return o[last]


def _window_max(k, s, h, planes, half, width=5.0):
    """The largest h of the same section within `half` along s of each point (in steps of `width`)."""
    if not len(k):
        return h
    s0 = s.min()
    b = ((s - s0) / width).astype(int)
    n = b.max() + 1
    F = np.full(planes * n, -np.inf)
    t = _tops(k * n + b, h)
    F[(k * n + b)[t]] = h[t]
    F = F.reshape(planes, n)
    r = max(0, int(half // width) - 1)                             # (what lies at the very end is judged afterwards, exactly)
    G = np.pad(F, ((0, 0), (r, r)), constant_values=-np.inf)
    W = np.lib.stride_tricks.sliding_window_view(G, 2 * r + 1, axis=1).max(2)
    return W[k, b]


class Contact:
    """Of each section: found (bool), P (n, 3), h (how far out the edge stops), spread (how far apart along the edge places touch at the same time)."""

    def __init__(self, n):
        self.found, self.P, self.h, self.spread = np.zeros(n, bool), np.full((n, 3), np.nan), np.full(n, np.nan), np.zeros(n)
        self.part = np.full(n, -1)


@pausing
def touch(parts, segs, axis, planes, n, d, length=None, zlim=None, highest=1.0, side=0, prefer=None):
    """A straight edge along d (unit, in the planes) comes from the side n (unit) until it touches. length: the edge's, held with its middle at the
    contact; None: all of the section between the heights zlim. Several places at the same time: the highest (highest = -1: the lowest). side: +1 / -1: only that side of the centre plane.
    prefer: another direction than up that decides then."""
    n, d = np.asarray(n, float), np.asarray(d, float)
    out = Contact(len(planes))
    k, part, Q = points(segs, zlim)
    yield
    if side:
        m = side * Q[:, 1] >= 0.0
        k, part, Q = k[m], part[m], Q[m]
    if not len(k):
        return out
    h, s = Q[:, :3] @ n, Q[:, :3] @ d
    if length is None:
        top = np.full(len(planes), -np.inf)
        t = _tops(k, h)
        top[k[t]] = h[t]
        near = h >= top[k] - MARGIN
    else:
        near = h >= _window_max(k, s, h, len(planes), 0.5 * length) - MARGIN
    yield
    k, part, Q, h, s = k[near], part[near], Q[near], h[near], s[near]
    b = np.floor(s / 20.0).astype(np.int64)
    b -= b.min()
    t = _tops((k * (part.max() + 1) + part) * (b.max() + 1) + b, h)
    k, part, Q = k[t], part[t], Q[t]
    E = np.zeros((len(k), 3))
    E[:, axis] = 1.0
    want = np.array([0.0, 0.0, highest]) if prefer is None else np.asarray(prefer, float)
    look = n + 1e-6 * want                                                        # (a flat face lying on the edge: its upper end)
    P, _uv, _v = yield from refine.steps(parts, part, Q, E, planes[k], lambda _r, X: X @ look, zlim)
    h, s, z = P @ n, P @ d, P @ want
    o = np.argsort(k, kind='stable')
    k, part, P, h, s, z = k[o], part[o], P[o], h[o], s[o], z[o]
    for i, e in zip(*_runs(k)):
        H, S = h[i:e], s[i:e]
        if length is None:
            ok = H >= H.max() - TOUCH
        else:
            near = np.abs(S[:, None] - S[None]) <= 0.5 * length
            ok = H >= np.where(near, H[None], -np.inf).max(1) - TOUCH
        c = np.flatnonzero(ok)
        j = c[np.argmax(z[i:e][c])]
        with_it = c[np.abs(H[c] - H[j]) <= TOUCH]
        q = k[i]
        out.found[q], out.P[q], out.h[q], out.part[q] = True, P[i + j], H[j], part[i + j]
        out.spread[q] = np.ptp(S[with_it])
    return out


def goes_on(segs, count, P, side):
    """Of contacts P (count, 3; nan: none) of the side edge in sections across the car: does the skin go on from there towards the middle (somewhere within
    3 to 100 mm, falling by less than 45 degrees)? Where it does not, the edge only hangs on a free end: behind the wing, on its rear edge."""
    k, _part, Q = points(segs, fine=8.0)
    with np.errstate(invalid='ignore'):
        inward = side * (P[k, 1] - Q[:, 1])
        m = (inward > 3.0) & (inward < 100.0) & (np.abs(Q[:, 2] - P[k, 2]) < inward + 10.0)
    return np.bincount(k[m], minlength=count) > 0


def _runs(k):
    """(starts, ends) of the runs of equal values."""
    at = np.flatnonzero(np.append(True, k[1:] != k[:-1]))
    return at.tolist(), np.append(at[1:], len(k)).tolist()


def side_frame(angle, side):
    """(n, d) of the edge of 2.32 on one side (side = +1 / -1 in y), leaning inwards by `angle` degrees from the vertical."""
    a = math.radians(angle)
    return np.array([0.0, side * math.cos(a), math.sin(a)]), np.array([0.0, -side * math.sin(a), math.cos(a)])


def front_frame(angle):
    """(n, d) of an edge in a longitudinal plane leaning to the rear by `angle` degrees from the vertical (negative: to the front)."""
    a = math.radians(angle)
    return np.array([-math.cos(a), 0.0, math.sin(a)]), np.array([math.sin(a), 0.0, math.cos(a)])


# --------------------------------------------------------------------------- a taut tape over sections

GAP = 40.0              # an opening narrower than this is bridged: what is seen down in it is not the skin


def _envelope(s, h, width=FINE):
    """The points one sees from +h, one in each `width` of s, without what lies down in narrow gaps: their indices, by s."""
    b = np.floor((s - s.min()) / width).astype(int)
    t = _tops(b, h)
    n = b.max() + 1
    F = np.full(n, -np.inf)
    F[b[t]] = h[t]
    r = max(1, int(0.5 * GAP / width))
    view = np.lib.stride_tricks.sliding_window_view
    closed = view(view(np.pad(F, 2 * r, constant_values=-np.inf), 2 * r + 1).max(1), 2 * r + 1).min(1)
    return t[F[b[t]] >= closed[b[t]] - 5.0]


def _stops(s, h, s0, h0, lengths):
    """A tape from (s0, h0) over the points (s ascending) below which the body is: for each length (index before or -1, index after, the last place
    where the tape lies on: index or -1, what is left from there), or None when the points end before."""
    out, want = [], list(lengths)
    S, H, L, I = [s0], [h0], [0.0], [-1]
    before = -1
    for i, (x, y) in enumerate(zip(s.tolist(), h.tolist())):
        while len(S) > 1 and (S[-1] - S[-2]) * (y - H[-2]) >= (H[-1] - H[-2]) * (x - S[-2]):
            S.pop(), H.pop(), L.pop(), I.pop()
        far = L[-1] + math.hypot(x - S[-1], y - H[-1])
        while want and far >= want[0]:
            out.append((before, i, I[-1], want.pop(0) - L[-1]))
        if not want:
            break
        S.append(x), H.append(y), L.append(far), I.append(i)
        before = i
    return out + [None] * len(want)


class Ends(tuple):
    """(found, P) of a tape's ends in many sections, with air: which of them lie over an opening."""

    @staticmethod
    def of(found, P, air):
        e = Ends((found, P))
        e.air = air
        return e

    @staticmethod
    def join(some):
        return Ends.of(np.concatenate([e[0] for e in some]), np.concatenate([e[1] for e in some]), np.concatenate([e.air for e in some]))


def bridged(found, P, air, most=60.0):
    """Which places to keep: not those over an opening where the line can go straight from skin to skin (no further apart than `most`), nor at its ends."""
    keep, on = np.ones(len(found), bool), np.flatnonzero(found & ~air)
    if not len(on):
        return keep
    keep[:on[0]] = keep[on[-1] + 1:] = False
    for i, j in zip(on[:-1], on[1:]):
        if j > i + 1 and air[i + 1:j].any() and np.linalg.norm(P[j] - P[i]) <= most:
            keep[i + 1:j] = False
    return keep


WALL = 20.0             # neighbouring places seen on a section further apart than this: an opening or a wall between them


def _over_opening(P, s, a, b, t, rest):
    """Where a tape ends that is over an opening (skin missing, or a pit with walls on both sides) beyond the last place it lies on, t: on the straight line
    between the opening's two edges; None: there is skin. P (n, 3), s: the places seen, in their order; a, b: those before and after the end."""
    e = int(np.searchsorted(s, s[b] + 300.0))
    wall = np.linalg.norm(np.diff(P[t:max(e, b + 1)], axis=0), axis=1) > WALL
    if wall[a - t]:
        first, last = a, b
    else:
        w0, w1 = np.flatnonzero(wall[:a - t]), np.flatnonzero(wall[b - t:])
        if not len(w0) or not len(w1):
            return None
        first, last = t + int(w0[-1]), b + int(w1[0]) + 1
    way = P[last] - P[first]
    size = np.linalg.norm(way)
    return P[first] + way * min(1.0, max(0.0, rest - np.linalg.norm(P[first] - P[t])) / max(size, 1e-9))


@pausing
def tape(parts, segs, count, start, n, d, lengths, E, C, exact=True):
    """A taut tape in each of `count` sections from start[k] (3D; a row of nan: none) towards d[k], the skin below it as seen from n[k]: for each length
    (found (count,), P (count, 3)): where it ends, on the skin; over an opening on the tape. n, d, E: (count, 3); C: the planes' places (E . p = C)."""
    res = [Ends.of(np.zeros(count, bool), np.full((count, 3), np.nan), np.zeros(count, bool)) for _ in lengths]
    k, part, Q = points(segs)
    if not len(k):
        return res
    yield
    o = np.argsort(k, kind='stable')
    k, part, Q = k[o], part[o], Q[o]
    h, s = (Q[:, :3] * n[k]).sum(1), (Q[:, :3] * d[k]).sum(1)
    s0, h0 = (start * d).sum(1), (start * n).sum(1)
    keep, order = [], sorted(range(len(lengths)), key=lambda j: lengths[j])
    far = 1.02 * max(lengths) + 405.0
    for i, e in zip(*_runs(k)):
        q = k[i]
        if not np.isfinite(s0[q]):
            continue
        m = i + np.flatnonzero((s[i:e] > s0[q] + 1e-6) & (s[i:e] < s0[q] + far))
        if len(m):
            keep.append(m[_envelope(s[m], h[m])])
            yield
    if not keep:
        return res
    m = np.concatenate(keep)
    k, part, Q = k[m], part[m], Q[m].copy()
    if exact:
        for i in np.unique(part):
            if parts[i].frames is not None:
                yield
                r = np.flatnonzero(part == i)
                Q[r, 3:] = _into_plane(parts[i], Q[r, 3:], E[k[r]], C[k[r]], 1)
                X = parts[i].frames(Q[r, 3:])[0]
                near = np.linalg.norm(X - Q[r, :3], axis=1) < 5.0
                Q[r[near], :3] = X[near]
    h, s = (Q[:, :3] * n[k]).sum(1), (Q[:, :3] * d[k]).sum(1)
    jobs = []
    for i, e in zip(*_runs(k)):
        q = k[i]
        o = i + np.argsort(s[i:e], kind='stable')
        X, so = Q[o, :3], s[o]
        for j, got in zip(order, _stops(so, h[o], s0[q], h0[q], [lengths[j] for j in order])):
            if got is None:
                continue
            a, b, t, rest = got
            over = _over_opening(X, so, a, b, t, rest) if 0 <= t <= a else None
            if over is not None:
                res[j][0][q], res[j][1][q], res[j].air[q] = True, over, True
                continue
            T = start[q] if t < 0 else Q[o[t], :3]
            A = start[q] if a < 0 else Q[o[a], :3]
            B = Q[o[b], :3]
            la, lb = np.linalg.norm(A - T) - rest, np.linalg.norm(B - T) - rest
            P = A + (B - A) * np.clip(-la / (lb - la) if lb - la > 1e-12 else 1.0, 0.0, 1.0)
            jobs.append((j, q, P, T, rest, o[a] if a >= 0 else o[b], o[b], np.linalg.norm(B - A)))
    if not jobs:
        return res
    # on the surface itself: the place on the section whose distance from the last place the tape lies on is what is left
    J = [(w, g) for g in jobs for w in {g[5], g[6]}]
    idx = np.array([w for w, _g in J])
    T, rest, q = np.array([g[3] for _w, g in J]), np.array([g[4] for _w, g in J]), np.array([g[1] for _w, g in J])
    way = np.array([g[2] for _w, g in J]) - T                       # (not the place as far back on the tape)

    def left(r, X):
        e = X - T[r]
        return -np.abs(np.copysign(np.linalg.norm(e, axis=1), (e * way[r]).sum(1)) - rest[r])
    R, _uv, off = yield from refine.steps(parts, part[idx], Q[idx], E[q], C[q], left)
    best = {}
    for i, (_w, g) in enumerate(J):
        if -off[i] < 0.02 and parts[part[idx[i]]].frames is not None and np.linalg.norm(R[i] - g[2]) < 3.0 * FINE + g[7]:
            if id(g) not in best or off[i] > off[best[id(g)]]:
                best[id(g)] = i
    for g in jobs:
        found, P = res[g[0]]
        found[g[1]], P[g[1]] = True, R[best[id(g)]] if id(g) in best else g[2]
    return res


def foremost(segs, count, bumper=None, ground=0.0):
    """x of the foremost place above the ground in each longitudinal section (of the bumper's parts, or of the skin); nan: none."""
    A = np.concatenate([segs.A, segs.B])
    k, part = np.concatenate([segs.k, segs.k]), np.concatenate([segs.part, segs.part])
    m = np.isin(part, list(bumper)) if bumper else np.ones(len(k), bool)
    m &= A[:, 2] >= ground
    front = np.full(count, np.nan)
    if m.any():
        t = np.flatnonzero(m)[_tops(k[m], -A[m, 0])]
        front[k[t]] = A[t, 0]
    return front


@pausing
def wrap_around(parts, segs, planes, lengths, bumper=None, ground=0.0):
    """2.43: from the ground, vertically below the front face of the bumper (bumper: numbers of its parts; None: the foremost place of the skin), in the
    longitudinal planes y = planes[k]: for each length (found, P). ground: its height."""
    c = len(planes)
    front = foremost(segs, c, bumper, ground)
    start = np.stack([front, planes, np.full(c, ground)], axis=1)
    w = math.sqrt(0.5)
    one = np.ones((c, 1))
    E = one * [0.0, 1.0, 0.0]
    return (yield from tape.steps(parts, segs, c, start, one * [-w, 0.0, w], one * [w, 0.0, w], lengths, E, planes))


# --------------------------------------------------------------------------- a few sections at a time

BLOCK = 16              # sections worked out in one step in a large model (Skin.block: more in a small one)


class Skin:
    """The parts with their boxes: the triangles near a place, and what is known of sections that did not change. memo: the one of the last time."""

    def __init__(self, parts, end=math.inf, memo=None):
        self.parts, self.end, self.old, self.new = parts, end, memo or {}, {}
        self.lo, self.hi = np.array([p.lo for p in parts]).reshape(-1, 3), np.array([p.hi for p in parts]).reshape(-1, 3)
        self.block = BLOCK * (4 if len(parts) <= 80 else 2 if len(parts) <= 800 else 1)
        self.screens = np.array([p.role == "WINDSCREEN" for p in parts], bool)
        self.bumper = np.array([p.role == "BUMPER" for p in parts], bool)

    def near(self, lo, hi, use=None):
        """Numbers of the parts whose box meets the box lo .. hi (use: of these only, bools)."""
        m = ((self.lo <= hi) & (self.hi >= lo)).all(1) & (self.lo[:, 0] <= self.end)
        return np.flatnonzero(m if use is None else m & use)

    def pick(self, numbers, lo, hi):
        """A generator that ends with (triangles, part of each) of these parts, without those whose boxes lie clear of lo .. hi."""
        out, of, done = [np.zeros((0, 3, 5))], [np.zeros(0, int)], 0
        for i in numbers:
            p = self.parts[i]
            a, b = p.boxes()
            if (self.lo[i] < lo).any() or (self.hi[i] > hi).any():
                m = np.ones(len(a), bool)
                for x in range(3):
                    if self.lo[i, x] < lo[x]:
                        m &= b[:, x] >= lo[x]
                    if self.hi[i, x] > hi[x]:
                        m &= a[:, x] <= hi[x]
                T = p.T[m]
            else:
                T = p.T
            if len(T):
                V = np.zeros((len(T), 3, 5))
                V[:, :, :3] = p.P[T]
                if p.uv is not None:
                    V[:, :, 3:] = p.uv[T]
                out.append(V)
                of.append(np.full(len(T), i))
            done += len(a) + 200
            if done > 60000:
                done = 0
                yield
        return np.concatenate(out), np.concatenate(of)

    @pausing
    def box(self, lo, hi, use=None):
        """(triangles, part of each) near the box, of the parts that meet it."""
        return (yield from self.pick(self.near(lo, hi, use), lo, hi))

    def known(self, what, numbers, run):
        """A generator that ends with run(), or with what it gave the last time for the same `what` (text) and the same parts."""
        key = None
        if all(self.parts[i].mark for i in numbers):
            h = hashlib.blake2b(what.encode(), digest_size=16)
            for i in numbers:
                h.update(self.parts[i].mark)
            key = h.digest()
        got = self.new.get(key) or self.old.get(key) if key is not None else None
        if got is None:
            got = ((yield from going(run())),)
            yield
        if key is not None:
            self.new[key] = got
        return got[0]

    def sections(self, axis, planes, what, run, use=None, low=None, high=None):
        """A generator that ends with the list of run(sections, lo, hi) for a few planes after the other (their numbers from 0). low, high: only parts
        that reach into this box."""
        out = []
        for i in range(0, len(planes), self.block):
            q = planes[i:i + self.block]
            lo, hi = np.full(3, -np.inf) if low is None else np.array(low, float), np.full(3, np.inf) if high is None else np.array(high, float)
            lo[axis], hi[axis] = q[0], q[-1]
            n = self.near(lo, hi, use)

            def work(i=i, q=q, n=n, lo=lo, hi=hi):
                V = yield from self.pick(n, lo, hi)
                yield
                g = cut(*V, axis, q)
                yield
                return (yield from going(run(g, i, i + len(q))))
            out.append((yield from self.known(f"{what} {axis} {q.tobytes().hex()}", n, work)))
        return out


def going(got):
    """A generator that ends with `got`, or with what the generator `got` ends with."""
    return (yield from got) if hasattr(got, "send") else got


def _joined(rows):
    c = Contact(0)
    for a in ("found", "P", "h", "spread", "part"):
        setattr(c, a, np.concatenate([getattr(r, a) for r in rows]))
    return c


# --------------------------------------------------------------------------- the other lines of the regulation

@pausing
def leading_edge(parts, segs, planes, wad, angle=50.0, second=40.0, length=1000.0, height=600.0):
    """2.7: an edge leaning to the rear by `angle`, its lower end `height` above the ground. Where it lies on in several places (a bonnet as steep as the
    edge): the angle `second`. Its lower end touches first: that place; its upper end: the wrap around distance of 1000 mm (wad: (found, P)).
    Returns (found, P, notes: 0 as it is, 1 second angle, 2 lower end, 3 upper end)."""
    def run(a):
        n, d = front_frame(a)
        top = height + length * math.cos(math.radians(a))
        c = yield from touch.steps(parts, segs, 1, planes, n, d, zlim=(height, top))
        return c, top
    c, top = yield from run(angle)
    found, P, note = c.found.copy(), c.P.copy(), np.zeros(len(planes), int)
    top = np.full(len(planes), top)
    many = found & (c.spread > 50.0)
    if many.any():
        c2, t2 = yield from run(second)
        P[many], found[many], note[many], top[many] = c2.P[many], c2.found[many], 1, t2
    with np.errstate(invalid='ignore'):
        note[found & (P[:, 2] < height + 0.05)] = 2
        high = found & (P[:, 2] > top - 0.05)
    note[high] = 3
    P[high], found[high] = wad[1][high], wad[0][high]
    return found, P, note


@pausing
def bumper_line(parts, segs, planes, upper, angle, length=700.0, bumper=None):
    """2.38 (upper: an edge standing on the ground and leaning to the rear by `angle`, its uppermost contact), 2.26 (leaning to the front, lowermost).
    bumper: numbers of the bumper's parts (the edge is shortened to clear what is above it); None: the whole skin."""
    if bumper:
        segs = segs.take(np.isin(segs.part, list(bumper)))
    n, d = front_frame(angle if upper else -angle)
    return (yield from touch.steps(parts, segs, 1, planes, n, d, zlim=(0.0, length * math.cos(math.radians(angle))), highest=1.0 if upper else -1.0))


def bumper_corner(parts, tri, side, lower, upper, angle=60.0, size=236.0, low=75.0, high=1003.0, step=8.0):
    """corner_steps in one go."""
    return ended(corner_steps(parts, tri, side, lower, upper, angle, size, low, high, step))


def corner_steps(parts, tri, side, lower, upper, angle, size, low, high, step=8.0):
    """2.17: a flat square gauge standing upright at `angle` to the centre plane; the outermost place it touches with its vertical centre line, its centre
    between the bumper lines at that place (lower / upper: (y, z) arrays by y, None: unknown) and between low and high. Not with its upper or lower
    edge. A generator that ends with the point or None."""
    a, half = math.radians(angle), 0.5 * size
    n, d = np.array([-math.sin(a), side * math.cos(a), 0.0]), np.array([math.cos(a), side * math.sin(a), 0.0])
    top = min(high, upper[1].max()) if upper is not None else high
    bot = max(low, lower[1].min()) if lower is not None else low
    out = np.array([0.0, side, 0.0])

    def contacts(z):
        at = (low3 <= z[-1]) & (high3 >= z[0])
        return (yield from touch.steps(parts, cut(tri[0][at], tri[1][at], 2, z), 2, z, n, d, length=size, side=side, prefer=out))
    low3, high3 = tri[0][:, :, 2].min(1), tri[0][:, :, 2].max(1)
    zs = np.arange(max(bot - half, 1.0), top + half, step) + 1e-3
    if len(zs) < 2:
        return None
    rows, away = [], []
    for i in range(0, len(zs), BLOCK):
        z = zs[i:i + BLOCK]
        at = (low3 <= z[-1]) & (high3 >= z[0])
        own = cut(tri[0][at], tri[1][at], 2, z)
        yield
        rows.append((yield from touch.steps(parts, own, 2, z, n, d, length=size, side=side, prefer=out)))
        _k, _part, Q = points(own)
        Q = Q[side * Q[:, 1] >= 0.0]
        away.append((Q[:, :3] @ n, Q[:, :3] @ d, Q[:, 2]))
        yield
    c = _joined(rows)
    H, S, Z = (np.concatenate([q[i] for q in away]) for i in range(3))
    best = None
    for i in sorted(np.flatnonzero(c.found), key=lambda i: -side * c.P[i, 1]):
        yield
        p = c.P[i]
        lo = max(low, np.interp(p[1], *lower)) if lower is not None else low
        hi = min(high, np.interp(p[1], *upper)) if upper is not None else high
        lo, hi = max(lo, p[2] - half + 0.5), min(hi, p[2] + half - 0.5)
        if lo > hi:
            continue
        near = np.abs(S - p @ d) <= half
        bad = np.concatenate([Z[near & (H > c.h[i] + 0.3)], zs[c.found & (np.abs(c.P @ d - p @ d) <= half) & (c.h > c.h[i] + 0.02)]])
        zc = np.linspace(lo, hi, 60)
        if (np.abs(bad[None] - zc[:, None]) >= half).all(1).any():
            best = p, c.h[i], zs[i]
            break
    if best is None:
        return None
    p, h, z = best                                              # between the heights looked at: up to the outmost place
    w = step
    for _turn in range(7):
        yield
        t = z + w * np.array([-0.5, -0.25, 0.25, 0.5])
        g = yield from contacts(np.maximum(t, 0.5))
        ok = np.flatnonzero(g.found & (np.linalg.norm(g.P - p, axis=1) < 4.0 * step) & (g.h > h + 1e-7))
        if len(ok):
            j = ok[np.argmax(g.h[ok])]
            p, h, z = g.P[j], g.h[j], t[j]
        w *= 0.5
    return p


def _closest(parts, part, uv, C, P):
    """The nearest places to C[i] on the surfaces, from (u, v) on: (P, moved well); a place that runs off the trimmed surface stays at P."""
    out, good = P.copy(), np.zeros(len(P), bool)
    for i in np.unique(part):
        p = parts[i]
        if p.frames is None:
            continue
        r = np.flatnonzero(part == i)
        w = uv[r].copy()
        for _turn in range(8):
            X, U, V = p.frames(w)
            e = C[r] - X
            a, b, c = (U * U).sum(1), (U * V).sum(1), (V * V).sum(1)
            f, g = (e * U).sum(1), (e * V).sum(1)
            D = np.maximum(a * c - b * b, 1e-300)
            w = w + np.stack([(c * f - b * g) / D, (a * g - b * f) / D], axis=1)
            if p.box is not None:                               # (on an outer border: along it)
                u0, u1, v0, v1 = p.box()
                off = (w[:, 0] < u0) | (w[:, 0] > u1), (w[:, 1] < v0) | (w[:, 1] > v1)
                w = np.stack([np.clip(w[:, 0], u0, u1), np.clip(w[:, 1], v0, v1)], axis=1)
                X, U, V = p.frames(w)
                e = C[r] - X
                w[:, 1] += np.where(off[0] & ~off[1], (e * V).sum(1) / np.maximum((V * V).sum(1), 1e-300), 0.0)
                w[:, 0] += np.where(off[1] & ~off[0], (e * U).sum(1) / np.maximum((U * U).sum(1), 1e-300), 0.0)
                w = np.stack([np.clip(w[:, 0], u0, u1), np.clip(w[:, 1], v0, v1)], axis=1)
        X = p.frames(w)[0]
        ok = np.linalg.norm(X - P[r], axis=1) < 12.0
        if p.inside is not None:
            ok &= p.inside(w)
        out[r[ok]], good[r[ok]] = X[ok], True
    return out, good


@pausing
def rear_line(parts, tri, screens, ys, diameter=165.0):
    """2.8: a sphere on the front structure and against the windscreen (screens: numbers of its parts), its middle at each y: (found, P: where it touches the
    front structure)."""
    R = 0.5 * diameter
    found, out = np.zeros(len(ys), bool), np.full((len(ys), 3), np.nan)
    V, of = tri
    glass = np.isin(of, list(screens))
    if not glass.any() or glass.all():
        return found, out
    G = V[glass][:, :, :3].reshape(-1, 3)
    zcut = G[:, 2].min() + 3.0 * R
    lo, hi = np.array([G[:, 0].min() - 3.0 * R, -np.inf]), np.array([G[G[:, 2] <= zcut + 200.0, 0].max() + R, np.inf])
    m = (V[:, :, 1].min(1) <= ys.max() + R) & (V[:, :, 1].max(1) >= ys.min() - R)
    V, of = V[m], of[m]
    m = (V[:, :, 0].min(1) <= hi[0]) & (V[:, :, 0].max(1) >= lo[0]) & (V[:, :, 2].max(1) > G[:, 2].min() - 4.0 * R)
    fine = 3.0
    grid = np.arange(ys.min() - R, ys.max() + R, fine) + 1e-3
    segs = cut(V[m], of[m], 1, grid)
    yield
    k, part, Q = points(segs, fine=fine)
    yield
    m = (Q[:, 0] >= lo[0]) & (Q[:, 0] <= hi[0])
    part, Q = part[m], Q[m]
    o = np.argsort(Q[:, 1], kind='stable')
    part, Q = part[o], Q[o]
    isg = np.isin(part, list(screens))
    X = np.arange(lo[0], hi[0], 20.0)
    rows = []
    for j, y in enumerate(ys):
        yield
        a, b = np.searchsorted(Q[:, 1], [y - R, y + R])
        P, g, idx = Q[a:b, :3], isg[a:b], np.arange(a, b)
        if not g.any() or g.all():
            continue
        rr = R * R - (P[:, 1] - y) ** 2

        def rest(x, w):
            t = rr[w][None] - (x[:, None] - P[w, 0][None]) ** 2
            f = np.where(t > 0.0, P[w, 2][None] + np.sqrt(np.maximum(t, 0.0)), -np.inf)
            i = np.argmax(f, axis=1)
            return f[np.arange(len(x)), i], i
        fr, gl = np.flatnonzero(~g), np.flatnonzero(g)
        some = [w[::max(1, len(w) // 4000)] for w in (fr, gl)]         # (roughly where, then closer)
        at = X
        for _turn in range(2):
            zf, zg = rest(at, some[0])[0], rest(at, some[1])[0]
            over = np.flatnonzero((zg >= zf) & np.isfinite(zf) & np.isfinite(zg))
            if not len(over) or over[0] == 0:
                break
            x0, x1 = at[over[0] - 1], at[over[0]]
            some = [w[np.abs(P[w, 0] - x1) < R + 25.0] for w in (fr, gl)]
            at = np.arange(x0 - 5.0, x1 + 6.0, 5.0)
        if not len(over) or over[0] == 0:
            continue
        fr, gl = some
        for _turn in range(12):
            x = 0.5 * (x0 + x1)
            u, v = rest(np.array([x]), fr)[0][0], rest(np.array([x]), gl)[0][0]
            x0, x1 = (x0, x) if v >= u else (x, x1)
        x = np.array([x1])
        (z,), (i,) = rest(x, fr)
        _z, (h,) = rest(x, gl)
        rows.append((j, [x1, y, z], idx[fr[i]], idx[gl[h]]))
    if not rows:
        return found, out
    j = np.array([r[0] for r in rows])
    C, i, h = np.array([r[1] for r in rows], float), np.array([r[2] for r in rows]), np.array([r[3] for r in rows])
    A, B = Q[i, :3].copy(), Q[h, :3].copy()
    for _turn in range(8):                                      # on the surfaces themselves: both distances the radius
        A1, _g = _closest(parts, part[i], Q[i, 3:], C, A)
        yield
        B1, _g = _closest(parts, part[h], Q[h, 3:], C, B)
        yield
        n1, n2 = C - A1, C - B1
        l1, l2 = np.linalg.norm(n1, axis=1), np.linalg.norm(n2, axis=1)
        n1, n2 = n1 / l1[:, None], n2 / l2[:, None]
        det = n1[:, 0] * n2[:, 2] - n1[:, 2] * n2[:, 0]
        f1, f2 = R - l1, R - l2
        ok = np.abs(det) > 0.05
        det = np.where(ok, det, 1.0)
        C[:, 0] += np.where(ok, (f1 * n2[:, 2] - f2 * n1[:, 2]) / det, 0.0)
        C[:, 2] += np.where(ok, (f2 * n1[:, 0] - f1 * n2[:, 0]) / det, 0.0)
    A1, _g = _closest(parts, part[i], Q[i, 3:], C, A)
    found[j], out[j] = True, A1
    return found, out


# --------------------------------------------------------------------------- lines

def pieces(P, found, step, most=JUMP):
    """The found points of neighbouring sections as polylines, taken apart where they jump."""
    out, run = [], []
    most = max(most, 3.0 * step)
    for ok, p in zip(found, P):
        if ok and run and np.linalg.norm(p - run[-1]) <= most:
            run.append(p)
            continue
        if len(run) > 1:
            out.append(np.array(run))
        run = [p] if ok else []
    if len(run) > 1:
        out.append(np.array(run))
    return out


def _cross_xy(a, b, c, d):
    """Where the segments a-b and c-d cross seen from above: (t, u) or None."""
    r, q = b - a, d - c
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-12:
        return None
    w = c - a
    t, u = (w[0] * q[1] - w[1] * q[0]) / den, (w[0] * r[1] - w[1] * r[0]) / den
    return (t, u) if -1e-9 <= t <= 1.0 + 1e-9 and -1e-9 <= u <= 1.0 + 1e-9 else None


def meeting(side, front):
    """The first place, from the rear end of the side polylines on, where they cross the front polylines seen from above: ((piece, segment, t) on
    the side, (piece, segment, u) on the front, point), or None. side: pieces from the front to the rear."""
    for i in range(len(side) - 1, -1, -1):
        S = side[i]
        for j in range(len(S) - 2, -1, -1):
            a, b = S[j], S[j + 1]
            lo, hi = np.minimum(a, b)[:2] - 1e-6, np.maximum(a, b)[:2] + 1e-6
            best = None
            for m, F in enumerate(front):
                near = np.flatnonzero((np.minimum(F[:-1], F[1:])[:, :2] <= hi).all(1) & (np.maximum(F[:-1], F[1:])[:, :2] >= lo).all(1))
                for g in near:
                    x = _cross_xy(a, b, F[g], F[g + 1])
                    if x is not None and (best is None or x[0] > best[0][2]):
                        p = 0.5 * (a + x[0] * (b - a) + F[g] + x[1] * (F[g + 1] - F[g]))
                        best = ((i, j, x[0]), (m, int(g), x[1]), p)
            if best is not None and abs((a + best[0][2] * (b - a))[2] - (front[best[1][0]][best[1][1]])[2]) < 50.0:
                return best
    return None


@pausing
def exact_corners(parts, tri, jobs, length, wad, bumper=None, ground=0.0, turns=5):
    """The corners of borders found with `meeting`, worked out in sections through themselves: jobs [(point, angle, side), ...]. The side line's place in
    the section through it is the longitudinal plane for the tape, the tape's end the next section. Returns points (nan: none)."""
    P = np.array([j[0] for j in jobs], float).reshape(-1, 3)
    good = np.ones(len(jobs), bool)
    V, of = tri
    lo, hi = V[:, :, :3].min(1), V[:, :, :3].max(1)
    m = (lo[:, 0] <= P[:, 0].max() + 20.0) & (hi[:, 0] >= P[:, 0].min() - 20.0) if len(P) else np.zeros(len(V), bool)
    Vx, ofx = V[m], of[m]
    m = np.zeros(len(V), bool)
    for p in P:
        m |= (lo[:, 1] <= p[1] + 20.0) & (hi[:, 1] >= p[1] - 20.0)
    Vy, ofy = V[m], of[m]
    for _turn in range(turns):
        o = np.argsort(P[:, 0], kind='stable')
        segs = cut(Vx, ofx, 0, P[o, 0])
        S = np.full(P.shape, np.nan)
        for i, r in enumerate(o):
            if good[r]:
                n, d = side_frame(jobs[r][1], jobs[r][2])
                own = segs.take(segs.k == i)
                own.k = np.zeros_like(own.k)
                c = yield from touch.steps(parts, own, 0, P[r:r + 1, 0], n, d, length=length, side=jobs[r][2])
                S[r] = c.P[0]
        good &= np.isfinite(S[:, 0]) & (np.abs(S[:, 1] - P[:, 1]) < 20.0)
        if not good.any():
            break
        y = np.where(good, S[:, 1], P[:, 1])
        o = np.argsort(y, kind='stable')
        yield
        found, W = (yield from wrap_around.steps(parts, cut(Vy, ofy, 1, y[o]), y[o], [wad], bumper, ground))[0]
        new = np.full(P.shape, np.nan)
        new[o] = np.where(found[:, None], W, np.nan)
        good &= np.isfinite(new[:, 0]) & (np.abs(new[:, 0] - P[:, 0]) < 20.0)
        moved = np.linalg.norm(new - P, axis=1)[good]
        P = np.where(good[:, None], new, P)
        if not len(moved) or moved.max() < 1e-3:
            break
    return np.where(good[:, None], P, np.nan)


@pausing
def tape_corner(parts, tri, side, p, wad, bumper=None, ground=0.0):
    """Where a side polyline (pieces) crosses the wrap around distance `wad`, from the crossing p of the polylines on; p on the skin when the front there
    is another line."""
    V, of = tri
    m = (V[:, :, 1].min(1) <= p[1] + 5.0) & (V[:, :, 1].max(1) >= p[1] - 5.0)
    S = np.concatenate(side)
    S = S[np.argsort(S[:, 0], kind='stable')]
    q = p
    for _turn in range(5):
        y = np.array([np.interp(q[0], S[:, 0], S[:, 1])])
        yield
        found, P = (yield from wrap_around.steps(parts, cut(V[m], of[m], 1, y), y, [wad], bumper, ground))[0]
        if not found[0] or np.linalg.norm(P[0] - p) > 1.0:
            return nearest_on(parts, tri, p)
        q, last = P[0], q
        if np.linalg.norm(q - last) < 1e-4:
            break
    return q


def _clean(P):
    keep = np.append(True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 0.05)
    keep[-1] = True
    P = P[keep]
    return np.delete(P, -2, axis=0) if len(P) > 2 and np.linalg.norm(P[-1] - P[-2]) < 0.05 else P


def border(left, right, front, corner=None):
    """The connected border (left side, front, right side), cut where they meet. left / right: pieces from the front to the rear; front: pieces from the
    left (y < 0) to the right. corner(i, p): the exact corner (0 left, 1 right) near p. Returns {"left", "front", "right": pieces, "corners": [left, right] (None: they do
    not meet), "open": how far apart the nearest ends are where they do not meet}."""
    met = [meeting(s, front) if s and front else None for s in (left, right)]
    out = {"corners": [None, None], "open": [None, None]}
    for i, (s, m) in enumerate(((left, met[0]), (right, met[1]))):
        if m is None:
            out["left" if i == 0 else "right"] = s
            if s and front:
                E = np.array([q for F in front for q in (F[0], F[-1])])
                D = np.linalg.norm(E - s[0][0], axis=1)
                out["open"][i] = (s[0][0], E[np.argmin(D)], float(D.min()))
            continue
        (p, j, _t), _f, at = m
        at = corner(i, at) if corner is not None else at
        out["corners"][i] = at
        S = s[p][j + 1:]
        out["left" if i == 0 else "right"] = [_clean(np.vstack([at, S[S[:, 0] > at[0]]]))] + s[p + 1:]
    F = list(front)
    if met[1] is not None:
        _s, (m, g, _u), _p = met[1]
        c = out["corners"][1]
        G = F[m][:g + 1]
        F = F[:m] + [_clean(np.vstack([G[G[:, 1] < c[1]], c]))]
    if met[0] is not None:
        _s, (m, g, _u), _p = met[0]
        if met[1] is not None and m == met[1][1][0] and g >= met[1][1][1]:              # (a front of one segment)
            F = [np.array([out["corners"][0], out["corners"][1]])]
        else:
            c = out["corners"][0]
            G = F[m][g + 1:]
            F = [_clean(np.vstack([c, G[G[:, 1] > c[1]]]))] + F[m + 1:]
    out["front"] = F
    return out


def tangents(P):
    """Unit directions of a polyline at its points."""
    D = np.diff(P, axis=0)
    w = np.maximum(np.linalg.norm(D, axis=1), 1e-12)[:, None]
    D = D / w
    T = np.vstack([D[:1], (D[:-1] * w[1:] + D[1:] * w[:-1]) / (w[1:] + w[:-1]), D[-1:]])       # (the parabola through three points)
    return T / np.maximum(np.linalg.norm(T, axis=1), 1e-12)[:, None]


def offset_line(parts, tri, P, d, distance):
    """The polyline P on the skin moved by `distance`: offset_steps in one go."""
    return ended(offset_steps(Skin(parts), P, d, distance))


def offset_steps(skin, P, d, distance):
    """2.1 / 2.16: the polyline P on the skin moved by `distance` towards d (along the straight edge: the skin's tangent there), measured with a taut
    tape over the skin square to the line. A generator that ends with the pieces."""
    if len(P) < 2:
        return []
    if distance <= 0.0:
        return [P]
    T = tangents(P)
    D = d - (T @ d)[:, None] * T
    D /= np.linalg.norm(D, axis=1)[:, None]
    N = np.cross(T, D)
    N *= np.where(N[:, 2] < 0.0, -1.0, 1.0)[:, None]
    rows, reach = [], 1.1 * distance + 1.0
    for i in range(0, len(P), skin.block):                          # (stretch by stretch: only what is near it is asked)
        p, n, e, t = (a[i:i + skin.block] for a in (P, N, D, T))
        lo, hi = p.min(0) - reach, p.max(0) + reach

        def run():
            V = yield from skin.box.steps(skin, lo, hi)
            yield
            g = yield from cut_across.steps(*V, p, t, 1.1 * distance)
            yield
            return (yield from tape.steps(skin.parts, g, len(p), p, n, e, [distance], t, (p * t).sum(1)))[0]
        what = f"offset {distance} {hashlib.blake2b(np.stack([p, n, e, t]).tobytes()).hexdigest()}"
        rows.append((yield from skin.known(what, skin.near(lo, hi), run)))
    R = Ends.join(rows)
    found, R = R[0] & bridged(*R, R.air), R[1]
    # where the line bends inwards the tapes cross: what lies nearer to another place of the line goes
    A, B = P[:-1], P[1:]
    L = np.maximum(((B - A) ** 2).sum(1), 1e-300)
    yield
    for i in np.flatnonzero(found):
        t = np.clip(((R[i] - A) * (B - A)).sum(1) / L, 0.0, 1.0)
        near = np.sqrt((((A + t[:, None] * (B - A)) - R[i]) ** 2).sum(1).min())
        found[i] = near > np.linalg.norm(R[i] - P[i]) - 0.02 * distance
    P2 = R[found]
    if len(P2) < 2:
        return []
    return pieces(P2, np.ones(len(P2), bool), max(np.linalg.norm(np.diff(P, axis=0), axis=1).max(), 1.0))


def rearward(a, b):
    """Of two sets of polylines going across the car the more rearward one at each y (2.1 / 2.16 "whichever is most rearward"), as pieces from y < 0
    to y > 0; where only one is there: that one."""
    return _choose(a, b, 1.0)


def forward(a, b):
    return _choose(a, b, -1.0)


def _at(lines, y):
    """x of the polylines at y (nan: none)."""
    for F in lines:
        Y = F[:, 1]
        if Y[0] <= y <= Y[-1]:
            return float(np.interp(y, Y, F[:, 0]))
    return math.nan


def _choose(a, b, sign):
    a, b = ([F[np.append(True, np.diff(np.maximum.accumulate(F[:, 1])) > 0.0)] for F in lines] for lines in (a, b))         # (y ascending)
    if not a or not b:
        return a or b
    rows = []
    for i, (own, other) in enumerate(((a, b), (b, a))):
        for q, F in enumerate(own):
            for p in F:
                x = _at(other, p[1])
                if not math.isfinite(x) or sign * p[0] > sign * x or (sign * p[0] == sign * x and i == 0):
                    rows.append((p[1], i, q, p))
    for F in a:
        for G in b:
            for j in range(len(F) - 1):
                for g in np.flatnonzero((G[:-1, 1] <= F[j + 1, 1]) & (G[1:, 1] >= F[j, 1])):
                    x = _cross_xy(F[j], F[j + 1], G[g], G[g + 1])
                    if x is not None:
                        rows.append((F[j, 1] + x[0] * (F[j + 1, 1] - F[j, 1]), 2, 0, F[j] + x[0] * (F[j + 1] - F[j])))
    rows.sort(key=lambda r: r[0])
    P = np.array([r[3] for r in rows])
    step = max(np.median(np.abs(np.diff(P[:, 1]))) if len(P) > 1 else 1.0, 10.0)
    return [_clean(F) for F in pieces(P, np.ones(len(P), bool), step)]


def nearest_on(parts, tri, p, reach=30.0):
    """The nearest point of the skin to p (on the surface itself), p itself when nothing is within reach."""
    V, of = tri
    X = V[:, :, :3]
    m = np.flatnonzero(((X.min(1) <= p + reach) & (X.max(1) >= p - reach)).all(1))
    if not len(m):
        return p
    A, B, C = V[m, 0], V[m, 1], V[m, 2]
    best, at = np.inf, None
    # the nearest place on each triangle: by a grid of weights, closer and closer (a few triangles only)
    W = np.array([(i / 8, j / 8, 1 - (i + j) / 8) for i in range(9) for j in range(9 - i)])
    Q = np.einsum("wt,tnc->nwc", W, np.stack([A, B, C]))
    D = ((Q[:, :, :3] - p) ** 2).sum(2)
    for i in np.argsort(D.min(1))[:12]:
        q, prt = Q[i, np.argmin(D[i])], parts[of[m[i]]]
        if prt.frames is None:
            e = math.sqrt(D[i].min())
            if e < best:
                best, at = e, q[:3]
            continue
        uv = q[3:].copy()
        for _turn in range(12):
            x, u, v = (r[0] for r in prt.frames(uv[None]))
            M = np.array([[u @ u, u @ v], [u @ v, v @ v]])
            r = np.array([(p - x) @ u, (p - x) @ v])
            try:
                step = np.linalg.solve(M, r)
            except np.linalg.LinAlgError:
                break
            new = uv + step
            if prt.inside is not None and not prt.inside(new[None])[0]:
                break
            uv = new
            if np.linalg.norm(step[0] * u + step[1] * v) < 1e-7:
                break
        x = prt.frames(uv[None])[0][0]
        e = np.linalg.norm(x - p)
        if e < best:
            best, at = e, x
    return p if at is None else at


# --------------------------------------------------------------------------- everything asked for, in steps

LEGAL = dict(angle=45.0, edge=700.0, wad_front=1000.0, inside=82.5, ble_angle=50.0, ble_second=40.0, ble_edge=1000.0, ble_height=600.0, upper_angle=20.0,
             lower_angle=25.0, bumper_edge=700.0, corner_angle=60.0, gauge=236.0, corner_low=75.0, corner_high=1003.0, wads=(1000.0, 1700.0, 2100.0, 2500.0),
             sphere=165.0, child=(1000.0, 1700.0), adult=(1700.0, 2500.0))


def _bounds(parts, most):
    front = min((p.lo[0] for p in parts if len(p.T)), default=0.0)
    return front, front + most


def _clip_sides(lines, sides):
    """Pieces going across, only between the side lines (sides: (left, right) pieces from the front to the rear); behind them: within their last place."""
    if not all(sides):
        return lines
    ends = []
    for s, S in zip((-1, 1), sides):
        P = np.concatenate(S)
        P = P[np.argsort(P[:, 0], kind='stable')]
        ends.append((P[:, 0], P[:, 1] * s))
    out = []
    for F in lines:
        s = (F[:, 1] > 0).astype(int)
        most = np.where(s == 1, np.interp(F[:, 0], *ends[1]), np.interp(F[:, 0], *ends[0]))
        out += pieces(F, np.abs(F[:, 1]) <= most, 10.0)
    return out


def _skin_columns(segs):
    """For each plane y: (x, z) of the skin seen from above, by x."""
    k, _part, Q = points(segs, fine=8.0)
    b = np.floor(Q[:, 0] / 8.0).astype(np.int64)
    b -= b.min() if len(b) else 0
    t = _tops(k * ((b.max() if len(b) else 0) + 1) + b, Q[:, 2])
    k, Q = k[t], Q[t]
    out = {}
    if len(k):
        for i, e in zip(*_runs(k)):
            o = i + np.argsort(Q[i:e, 0], kind='stable')
            out[k[i]] = Q[o, 0], Q[o, 2]
    return out


def area(columns, planes, front, rear, sides, n=40):
    """Triangles (m, 3, 3) of the skin between two sets of lines across the car and the inner side lines."""
    left, right = (np.concatenate(S) if S else None for S in sides)
    last, tris = None, []
    for k, y in enumerate(planes):
        x0, x1 = _at(front, y), _at(rear, y)
        S = right if y >= 0 else left
        col = None
        if k in columns and S is not None and x0 < x1:
            x = np.linspace(x0, x1, 200)
            o = np.argsort(S[:, 0], kind='stable')
            ok = np.abs(y) <= np.interp(x, S[o, 0], np.abs(S[o, 1]))
            if ok.any():
                x = np.linspace(x[ok][0], x[ok][-1], n)
                X, Z = columns[k]
                col = np.stack([x, np.full(n, y), np.interp(x, X, Z)], axis=1)
        if last is not None and col is not None:
            a, b, c, d = last[:-1], last[1:], col[1:], col[:-1]
            tris.append(np.stack([a, b, c], axis=1))
            tris.append(np.stack([a, c, d], axis=1))
        last = col
    return np.concatenate(tris) if tris else np.zeros((0, 3, 3))


def denser(ys, ends, step, more):
    """A line found in the longitudinal sections ys (Ends) with further sections where it runs steeply to the rear or ends: a generator that ends with
    (found, P), openings bridged. more(planes): a generator that ends with the Ends there."""
    for _turn in range(7):
        (found, P), dy = ends, np.diff(ys)
        with np.errstate(invalid='ignore'):
            wide = np.linalg.norm(np.diff(P, axis=0), axis=1) > 2.0 * step
        m = ((found[1:] & found[:-1] & wide) | (found[1:] != found[:-1])) & (dy > 0.1)
        at = np.flatnonzero(m)
        if not len(at) or len(at) > 80:
            break
        new = ys[at] + 0.5 * dy[at]
        for part in (new[new < 0.0], new[new >= 0.0]):
            if len(part):
                ys, ends = np.append(ys, part), Ends.join([ends, (yield from more(part))])
        i = np.argsort(ys, kind='stable')
        ys, ends = ys[i], Ends.of(ends[0][i], ends[1][i], ends.air[i])
    keep = bridged(*ends, ends.air)
    return ends[0][keep], ends[1][keep]


def looked_at(o):
    """How far behind the car's front calculate(parts, o) looks."""
    far = [o["wad_front"]] + (list(o["wads"]) if "WAD" in o["want"] else []) + ([o["adult"][1]] if o["want"] & {"CHILD", "ADULT"} else [])
    return max([o["reach"]] + far) + 100.0


def calculate(parts, o):
    """A generator (it yields between its steps) that ends with everything asked for as a dictionary. o: LEGAL's values and
      kinds: [(key, degrees of the side edge from the vertical, how much higher the car stands in mm, name)], the first the regulation's own;
      side, border (bool): the side lines, joined with the wrap around distance; inner: the keys whose border inside is wanted; area_of: the key whose border
      inside bounds the areas; height: the ride height tolerance: the areas' rear ends for a car this much lower;
      want: a set of BLE UPPER LOWER CORNERS WAD REAR CHILD ADULT; step: from section to section; reach: how far behind the front the sides are looked at.
    Result: sides {key: (left pieces, right pieces)}, borders {key: border()}, inner {key: border()}, ble, ble_higher (where the tolerance moves it), ble_corners,
    upper, lower, corners [(side, point)], wads {length: pieces}, wads_moved {length: pieces} (with the tolerance), rear, areas {"CHILD" / "ADULT": triangles}, notes [text],
    memo: the next calculation's o["memo"], which then only works out what changed."""
    want, step, notes = o["want"], o["step"], []
    res = dict(sides={}, borders={}, inner={}, ble=[], ble_higher=[], ble_corners=[], upper=[], lower=[], corners=[], wads={}, wads_moved={}, rear=[], areas={}, notes=notes)
    parts = [p for p in parts if len(p.T)]
    if not parts:
        notes.append("nothing to measure: no visible surface")
        return res
    areas = want & {"CHILD", "ADULT"}
    front, end = _bounds(parts, looked_at(o))
    skin = Skin(parts, end, o.get("memo"))
    screens, bumper = np.flatnonzero(skin.screens).tolist(), np.flatnonzero(skin.bumper).tolist() or None
    body, own = ~skin.screens, bumper is not None
    yield
    most = min(1500.0, max(max(abs(p.lo[1]), abs(p.hi[1])) for p in parts))
    # (a hair beside round numbers: patch borders lie there)
    ys = step * np.arange(-math.ceil(most / step), math.ceil(most / step) + 1) + 1e-3
    borders, inner = o["side"] and o["border"], list(o["inner"]) if o["side"] else []
    bound, high = o["area_of"], o["height"]
    lengths = {o["wad_front"]} if borders or inner else set()
    lengths |= set(o["wads"]) if "WAD" in want else set()
    lengths |= {o["child"][0], o["child"][1], o["adult"][0], o["adult"][1]} if areas else set()
    ble = "BLE" in want or areas or inner
    lengths |= {1000.0} if ble else set()
    lengths = sorted(lengths)
    kinds = o["kinds"] if o["side"] else [q for q in o["kinds"] if q[0] in (o["kinds"][0][0], bound)]
    lift = {key: up for key, _a, up, _n in kinds}
    lifts = sorted({0.0, *lift.values()} | ({high, -high} if areas or want & {"WAD", "BLE"} else set()))         # (the car higher: the ground lower)
    raw, lines = {}, {}
    ahead_box = [front + 1.45 * max(lengths, default=0.0) + 600.0, np.inf, np.inf]              # (further back a tape sees nothing)
    for up in lifts if lengths else ():
        rows = yield from skin.sections(1, ys, f"tape {lengths} {up} {own}", lambda g, i, e, up=up: wrap_around.steps(parts, g, ys[i:e], lengths, bumper, -up), high=ahead_box)
        for j, w in enumerate(lengths):
            def more(planes, w=w, up=up):
                got = yield from skin.sections(1, planes, f"tape {w} {up} {own}", lambda g, i, e: wrap_around.steps(parts, g, planes[i:e], [w], bumper, -up), high=ahead_box)
                return Ends.join([q[0] for q in got])
            raw[w, up] = Ends.join([q[j] for q in rows])
            found, P = yield from denser(ys, raw[w, up], step, more)
            lines[w, up] = pieces(P, found, step)
    # the sides
    if o["side"] or areas or want:
        stop = [front + o["reach"]] * 2
        if screens:
            G = np.concatenate([parts[i].P for i in screens])
            G = G[G[:, 2] < G[:, 2].min() + 0.35 * np.ptp(G[:, 2])]
            for i, s in enumerate((-1, 1)):
                stop[i] = min(stop[i], G[np.argmax(s * G[:, 1]), 0])
        xs = step * np.arange(math.ceil(front / step), math.floor(max(stop) / step) + 1) + 1e-3
        for key, a, _up, _name in kinds:
            two = []
            for i, s in enumerate((-1, 1)):
                def one(g, q, e, a=a, s=s):
                    c = yield from touch.steps(parts, g, 0, xs[q:e], *side_frame(a, s), length=o["edge"], side=s)
                    c.found &= goes_on(g, e - q, c.P, s)
                    return c
                c = _joined((yield from skin.sections(0, xs, f"side {a} {s} {o['edge']}", one, body, [-np.inf, -110.0 if s > 0 else -np.inf, -np.inf],
                                                      [np.inf, np.inf if s > 0 else 110.0, np.inf])))
                two.append(pieces(c.P, c.found & (xs <= stop[i]), step))
                yield
            res["sides"][key] = tuple(two)
            if not all(two):
                notes.append(f"no side line at {a:g}\u00b0 found on the {'left' if not two[0] else 'right'} (y {'< 0' if not two[0] else '> 0'})")
    legal = res["sides"].get(kinds[0][0], ([], []))
    edges = {}
    # the front border of the regulation
    if ble:
        for up in sorted({0.0, *lift.values()} | ({high} if "BLE" in want else set()), key=abs, reverse=True):
            wad = raw[1000.0, up]
            how = o["ble_angle"], o["ble_second"], o["ble_edge"], o["ble_height"] - up
            rows = yield from skin.sections(1, ys, f"leading {how} {hashlib.blake2b(wad[1].tobytes()).hexdigest()}",
                                            lambda g, i, e, wad=wad, how=how: leading_edge.steps(parts, g, ys[i:e], (wad[0][i:e], wad[1][i:e]), *how), body)
            found, P, note = (np.concatenate([r[q] for r in rows]) for q in range(3))
            L = edges[up] = pieces(P, found, step)
            if up == high > 0.0:
                P1, f1 = P, found
            yield
        if high > 0.0 and "BLE" in want and edges.get(high):
            with np.errstate(invalid='ignore'):
                res["ble_higher"] = _clip_sides(pieces(P1, f1 & ~(np.linalg.norm(P1 - P, axis=1) < 0.05), step), legal)
        met = [meeting(s, L) if s and L else None for s in legal]
        res["ble_corners"] = [None if q is None else q[2] for q in met]
        if L:
            inside = _clip_sides(L, legal)
            ends = [q for q in res["ble_corners"] if q is not None]
            res["ble"] = [np.vstack([F] + [q[None] for q in ends if np.linalg.norm(F[-1] - q) < 2.0 * step and q[1] > 0]) for F in inside]
            res["ble"] = [np.vstack([q[None] for q in ends if np.linalg.norm(F[0] - q) < 2.0 * step and q[1] < 0] + [F]) for F in res["ble"]]
            mid = np.abs(ys) < 400.0
            for code, text in ((1, f"leading edge partly with the edge at {o['ble_second']:g}\u00b0 (the bonnet is as steep as the edge)"),
                               (2, "leading edge partly where the edge's lower end touches first"), (3, "leading edge partly = wrap around 1000 mm (the edge's upper end touches first)")):
                if (found & mid & (note == code)).any():
                    notes.append(text)
        else:
            notes.append("no bonnet leading edge found: the inner border starts at the wrap around distance")
        yield
    # the connected border
    w = o["wad_front"]
    if borders and lines[w, 0.0]:
        at = {}
        for up in sorted(set(lift.values())):
            jobs, names = [], []
            for key, a, up2, _n in kinds:
                for i, S in enumerate(res["sides"][key] if up2 == up else ()):
                    q = meeting(S, lines[w, up]) if S and lines[w, up] else None
                    if q is not None:
                        jobs.append((q[2], a, 2 * i - 1)), names.append((key, i))
            for q, job in zip(names, jobs):
                yield
                lo, hi = job[0] - 21.0, job[0] + 21.0
                slabs = [(np.array([lo[0], -np.inf, -np.inf]), np.array([hi[0], np.inf, np.inf]), body), (np.array([-np.inf, lo[1], -np.inf]), np.array([ahead_box[0], hi[1], np.inf]), None)]

                def run(job=job, up=up, slabs=slabs):
                    A = yield from skin.box.steps(skin, *slabs[0])
                    yield
                    B = yield from skin.box.steps(skin, *slabs[1])
                    yield
                    return (yield from exact_corners.steps(parts, tuple(np.concatenate(v) for v in zip(A, B)), [job], o["edge"], w, bumper, -up))
                n = np.union1d(*(skin.near(*v) for v in slabs))
                at[q] = (yield from skin.known(f"corner {job[0].tobytes().hex()} {job[1:]} {o['edge']} {w} {up} {own}", n, run))[0]
        for key, _a, up, name in kinds:
            B = border(*res["sides"][key], lines[w, up], lambda i, p, key=key: at[key, i] if np.isfinite(at[key, i][0]) else nearest_on(parts, skin.box(p - 30.0, p + 30.0), p))
            res["borders"][key] = B
            for i, c in enumerate(B["corners"]):
                if c is None:
                    gap = B["open"][i]
                    notes.append(f"{name}: side line and {w:g} mm line do not meet on the {'left' if i == 0 else 'right'}" + (
                        f", {gap[2]:.0f} mm apart: open" if gap is not None else ""))
    elif borders:
        notes.append(f"no wrap around distance of {w:g} mm found")
    # the border inside
    if inner or areas:
        n, d = front_frame(o["ble_angle"])
        behind = {}
        for up in {lift[q[0]] for q in kinds if q[0] in inner or (areas and q[0] == bound)}:
            behind[up] = []
            for F in _clip_sides(edges[up], legal):
                behind[up] += yield from offset_steps(skin, F, d, o["inside"])
            yield
        for key, a, up, name in [q for q in kinds if q[0] in inner or (areas and q[0] == bound)]:
            two = []
            for i, S in enumerate(res["sides"][key]):                 # (the whole side lines: inside, the front border can lie further ahead)
                d = side_frame(a, 2 * i - 1)[1]
                two.append([])
                for F in S:
                    two[-1] += yield from offset_steps(skin, F, d, o["inside"])
                yield
            ahead, near_to = rearward(lines[w, up], behind[up]), {}
            for i, S in enumerate(two):
                q = meeting(S, ahead) if S and ahead else None
                yield
                if q is not None:
                    p = q[2]
                    lo, hi = np.array([-np.inf, p[1] - 5.0, -np.inf]), np.array([ahead_box[0], p[1] + 5.0, np.inf])

                    def run(S=S, p=p, up=up, lo=lo, hi=hi):
                        V = yield from skin.box.steps(skin, lo, hi)
                        return (yield from tape_corner.steps(parts, V, S, p, w, bumper, -up))
                    near_to[i] = yield from skin.known(f"corner inside {w} {up} {own} {hashlib.blake2b(np.concatenate([p[None], *S]).tobytes()).hexdigest()}", skin.near(lo, hi), run)
            I = border(*two, ahead, lambda i, p, near_to=near_to: near_to[i])
            if any(c is None for c in I["corners"]):
                notes.append(f"{name}, inside: does not close on the {'left' if I['corners'][0] is None else 'right'}")
            if key in inner:
                res["inner"][key] = I
            if key == bound:
                res["child_border"] = I
            ahead = 0
            for F in behind[up]:
                for p in F[np.abs(F[:, 1]) < 500.0]:
                    ahead += 1 if _at(lines[w, up], p[1]) < p[0] else -1
            res["front_by"] = "the line behind the leading edge" if ahead > 0 else f"the wrap around distance {w:g}"
            yield
    # bumper
    low = up = None
    if want & {"LOWER", "UPPER", "CORNERS"}:
        rows = []
        for upper, angle in ((False, o["lower_angle"]), (True, o["upper_angle"])):
            c = yield from skin.sections(1, ys, f"bumper {upper} {angle} {o['bumper_edge']}", lambda g, i, e, upper=upper, angle=angle: bumper_line.steps(
                parts, g, ys[i:e], upper, angle, o["bumper_edge"], bumper), skin.bumper if own else body)
            rows.append(_joined(c))
            yield
        good = [c.found for c in rows]
        low, up = ((ys[c.found], c.P[c.found, 2]) if c.found.any() else None for c in rows)
        got = [None, None]
        if "CORNERS" in want:
            for i, s in enumerate((-1, 1)):
                # (a corner of the front: not looked for behind the front wheels)
                lo, hi = np.array([-np.inf, -o["gauge"] if s > 0 else -np.inf, 0.0]), np.array([front + 1000.0, np.inf if s > 0 else o["gauge"], o["corner_high"] + o["gauge"]])
                n = skin.near(lo, hi, skin.bumper if own else body)
                how = o["corner_angle"], o["gauge"], o["corner_low"], o["corner_high"]
                what = f"corner of bumper {s} {how} {[None if q is None else hashlib.blake2b(np.stack(q).tobytes()).hexdigest() for q in (low, up)]}"

                def run(s=s, lo=lo, hi=hi, how=how):
                    V = yield from skin.box.steps(skin, lo, hi, skin.bumper if own else body)
                    return (yield from corner_steps(parts, V, s, low, up, *how))
                got[i] = yield from skin.known(what, n, run)
                if got[i] is None:
                    notes.append(f"no corner of bumper found on the {'left' if s < 0 else 'right'}")
                else:
                    res["corners"].append((s, got[i]))
                yield
        for key, c, f in zip(("lower", "upper"), rows, good):
            if key.upper() in want:
                y0 = -np.inf if got[0] is None else got[0][1]
                y1 = np.inf if got[1] is None else got[1][1]
                res[key] = pieces(c.P, f & (ys >= y0) & (ys <= y1), step)
        if not bumper:
            notes.append("bumper not named: the bumper lines look at the whole skin up to the straight edge's height")
    if "WAD" in want:
        res["wads"] = {q: _clip_sides(lines[q, 0.0], legal) for q in o["wads"]}
        if high > 0.0:                                              # (the front one with the car higher, the rear ones with it lower: the area larger)
            res["wads_moved"] = {q: _clip_sides(lines[q, high if q <= w else -high], legal) for q in o["wads"]}
        short = [f"{q:g}" for q in o["wads"] if not res["wads"][q]]
        if short:
            notes.append("wrap around distance not reached on the skin: " + ", ".join(short))
    # windscreen
    rear = []
    if "REAR" in want or areas:
        if screens:
            G = np.concatenate([parts[i].P for i in screens])
            near = (ys > G[:, 1].min()) & (ys < G[:, 1].max())
            rows, yn = [], ys[near]
            for i in range(0, len(yn), BLOCK):
                q = yn[i:i + BLOCK]
                n = np.union1d(skin.near([-np.inf, q[0] - o["sphere"], -np.inf], [np.inf, q[-1] + o["sphere"], np.inf]), screens)

                def run(q=q, n=n):
                    V = yield from skin.pick(n, np.array([-np.inf] * 3), np.array([np.inf] * 3))
                    return (yield from rear_line.steps(parts, V, screens, q, o["sphere"]))
                rows.append((yield from skin.known(f"rear {o['sphere']} {q.tobytes().hex()}", n, run)))
            f, P = (np.concatenate([r[q] for r in rows]) if rows else np.zeros(0) for q in (0, 1))
            rear = pieces(P, f, step)
            if not rear:
                notes.append("no bonnet rear line: the sphere does not rest on bonnet and windscreen")
            elif "REAR" in want:
                res["rear"] = rear
        elif "REAR" in want:
            notes.append("bonnet rear line: name the windscreen first (Car Setup)")
        yield
    if areas and "child_border" in res:
        I = res["child_border"]
        ahead = []
        if rear:
            _n, d = front_frame(o["ble_angle"])
            for F in rear:
                ahead += yield from offset_steps(skin, F, np.array([-1.0, 0.0, 0.0]), o["inside"])
        # (one line for the areas: straight over the rear line's gaps, beside its ends no further to the rear than there)
        if ahead:
            A = np.concatenate(ahead)
            A = A[np.argsort(A[:, 1], kind='stable')]
            y = np.union1d(np.arange(-most, most + step, step), A[:, 1])
            ahead = [np.stack([np.interp(y, A[:, 1], A[:, 0]), y, np.interp(y, A[:, 1], A[:, 2])], axis=1)]
        col = {}
        for i, c in enumerate((yield from skin.sections(1, ys, "columns", lambda g, i, e: _skin_columns(g)))):
            col.update({k + i * skin.block: v for k, v in c.items()})
        two, up = (I["left"], I["right"]), lift[bound]
        if "CHILD" in areas:
            first = I["front"]
            res["areas"]["CHILD"] = area(col, ys, first, forward(lines[o["child"][1], -up], ahead), two)
        if "ADULT" in areas:
            if rear:
                res["areas"]["ADULT"] = area(col, ys, rearward(lines[o["adult"][0], up], behind[up]), forward(lines[o["adult"][1], -up], ahead), two)
            else:
                notes.append("adult area: name the windscreen first (Car Setup)")
    res["memo"] = skin.new
    return res


def run(parts, o):
    """calculate in one go."""
    return ended(calculate(parts, o))
