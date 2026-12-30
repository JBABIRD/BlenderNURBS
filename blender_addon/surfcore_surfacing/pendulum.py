# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper's Pendulum Test, the maths (numpy only, no Blender): how far the impactor of UN Regulation No. 42 can go into a car before it touches a part.

Millimetres in the car's frame as in carlines.py: x to the rear, y to the side (0 = centre plane), z up from the ground. Geometry only, no crash simulation:
the impactor goes straight on along its swing direction (the pendulum's arc of 3.3 m and more rises by 1.5 mm over 100 mm), parts named bumper give way.

The impactor (UN R42, Annex 3, figure) is looked at as two convex bodies, the impact contour (CONTOUR) and the plate behind it (PLATE, its face is plane A).
`behind(t, z, body)` says how far a body's surface lies behind the foremost line (the reference line), t sideways from the impactor's middle, z from the
reference line. The foremost line then stands at s = g(p) = p . w + behind(p) along the swing direction w when the body touches the point p, and the travel to a
part is the smallest g on it less the smallest g on everything. g is convex on a flat triangle: `least` finds its smallest value there without sampling
(triangles that cannot reach it are left out by their boxes), then looks at the surfaces themselves."""
import math

import numpy as np

from .carlines import Part, pausing

CONTOUR, PLATE = 0, 1
FACES = "impact contour", "plate"
HEIGHT = 445.0                      # Annex 3, 2.3.6
US = 406.4, 508.0                   # 49 CFR 581.7: 16 to 20 inches
WIDTH, MIDDLE, ROUND = 610.0, 406.0, 102.0
HIGH, DEEP, LEAN, FLANK = 114.0, 76.0, 5.0, 15.0          # the contour: height, ahead of plane A, its faces off the vertical, the way back off the horizontal
NOSE, EDGE = 13.0, 3.0              # radii at the reference line and at the contour's edges
LOW, TALL, PLATE_ROUND = 305.0, 915.0, 25.0
FURTHEST = 400.0                    # a travel longer than this is not looked for
PIECE = 25.0                        # triangles are looked at in pieces of about this size
MARGIN = 2.0                        # places this close to the least on the triangles are looked at on the surfaces
_a, _b = math.radians(LEAN), math.radians(90.0 - FLANK)   # slopes of the two faces of the profile
_TOP = NOSE * (1.0 / math.cos(_a) - 1.0)                   # (the faces' own corner lies this far ahead of the rounded nose)
_EDGE_AT = 0.5 * HIGH * math.tan(_a) - _TOP                # the edge's corner: this far behind the nose
_m = EDGE * math.tan(0.5 * (_b - _a))                      # the round edge begins this far from the corner along both faces
_Z1, _Z2 = 0.5 * HIGH - _m * math.cos(_a), 0.5 * HIGH + _m * math.cos(_b)
_CZ, _CE = _Z1 - EDGE * math.sin(_a), _EDGE_AT - _m * math.sin(_a) + EDGE * math.cos(_a)          # the round edge's middle
Z_END = 0.5 * HIGH + (DEEP - _EDGE_AT) / math.tan(_b)      # where the contour meets plane A


def profile(z):
    """How far the contour's section lies behind the nose at the height z from the reference line (inf: above or below it)."""
    q = np.abs(z)
    with np.errstate(invalid='ignore'):
        nose = NOSE - np.sqrt(NOSE * NOSE - np.minimum(q, NOSE) ** 2)
        edge = _CE - np.sqrt(np.maximum(EDGE * EDGE - (q - _CZ) ** 2, 0.0))
    e = np.where(q < NOSE * math.sin(_a), nose, q * math.tan(_a) - _TOP)
    e = np.where(q > _Z1, edge, e)
    e = np.where(q > _Z2, _EDGE_AT + (q - 0.5 * HIGH) * math.tan(_b), e)
    return np.where(q > Z_END, np.inf, e)


def behind(t, z, body, ends=True):
    """How far the body's surface lies behind the foremost line at (t, z); inf: the body is not there. ends=False: an endless contour."""
    u = np.maximum(np.abs(t) - 0.5 * MIDDLE, 0.0) if ends else np.zeros(np.broadcast(t, z).shape)
    if body == CONTOUR:
        e = profile(z)
        r = ROUND - e
    else:
        e = np.where((z >= -LOW) & (z <= TALL - LOW), DEEP, np.inf)
        r = np.full(np.shape(e), PLATE_ROUND)
    with np.errstate(invalid='ignore'):
        q = r * r - u * u
        return np.where(np.isfinite(e) & (u <= r), e + r - np.sqrt(np.maximum(q, 0.0)), np.inf)


class Hit:
    """One impact: end +1 front, -1 rear; side 0 straight, +1 / -1 the corner on that side (y); angle of plane A to the centre plane (corner);
    at: sideways place of its middle (straight: y); height of the reference line."""

    def __init__(self, end=1, side=0, angle=60.0, at=0.0, height=HEIGHT):
        self.end, self.side, self.angle, self.at, self.height = end, side, angle if side else 90.0, at, height
        if side:
            a = math.radians(angle)
            self.w = np.array([end * math.sin(a), -side * math.cos(a), 0.0])
            self.q = np.array([end * math.cos(a), side * math.sin(a), 0.0])
        else:
            self.w, self.q = np.array([float(end), 0.0, 0.0]), np.array([0.0, 1.0, 0.0])

    def moved(self, **new):
        return Hit(**{**{k: getattr(self, k) for k in ("end", "side", "angle", "at", "height")}, **new})

    def value(self, P, body, ends=True):
        """g of points (..., 3): where the foremost line stands when the body touches them."""
        return P @ self.w + behind(P @ self.q - self.at, P[..., 2] - self.height, body, ends)

    def bound(self, X, body, ends=True):
        """A value that g does not fall below on triangles X (m, 3, 3)."""
        t, z = X @ self.q - self.at, X[:, :, 2] - self.height
        near = lambda v: np.where((v.min(1) <= 0.0) & (v.max(1) >= 0.0), 0.0, np.abs(v).min(1))
        s = (X @ self.w).min(1)
        if body == CONTOUR:
            return s + behind(near(t), near(z), CONTOUR, ends)
        # (the plate does not lie evenly about the reference line)
        a, b = z.min(1), z.max(1)
        return s + np.where((a > TALL - LOW) | (b < -LOW), np.inf, behind(near(t), np.zeros(len(a)), PLATE, ends))


# --------------------------------------------------------------------------- the smallest g

def _grid(n):
    return np.array([(i, j, n - i - j) for i in range(n + 1) for j in range(n + 1 - i)], float) / n


GRID = _grid(6)


def _split(X, size):
    """Triangles cut into ones with edges of about `size` or less: (triangles, the row each came from, their corners as weights of its corners)."""
    e = np.linalg.norm(X - np.roll(X, 1, axis=1), axis=2).max(1)
    n = np.clip(np.ceil(e / size).astype(int), 1, 64)
    out, of, W = [], [], []
    for k in np.unique(n):
        r = np.flatnonzero(n == k)
        w = np.array([(i, j, k - i - j) for i in range(k + 1) for j in range(k + 1 - i)], float) / k
        at = {(i, j): q for q, (i, j) in enumerate((i, j) for i in range(k + 1) for j in range(k + 1 - i))}
        t = [(at[i, j], at[i + 1, j], at[i, j + 1]) for i in range(k) for j in range(k - i)]
        t += [(at[i + 1, j], at[i + 1, j + 1], at[i, j + 1]) for i in range(k) for j in range(k - 1 - i)]
        P = np.einsum('qc,rcx->rqx', w, X[r])
        out.append(P[:, np.array(t)].reshape(-1, 3, 3))
        of.append(np.repeat(r, len(t)))
        W.append(np.tile(w[np.array(t)], (len(r), 1, 1)))
    return np.concatenate(out), np.concatenate(of), np.concatenate(W)


def _guide(hit, P, body, ends):
    """g, and outside the body a value that falls steeply towards it (convex, too): it leads the search on triangles that only just reach the body."""
    t, z = P @ hit.q - hit.at, P[..., 2] - hit.height
    lo, hi, r = (-Z_END, Z_END, ROUND) if body == CONTOUR else (-LOW, TALL - LOW, PLATE_ROUND)
    zi = np.clip(z, lo + 1e-9, hi - 1e-9)
    if body == CONTOUR:
        r = ROUND - profile(zi)
    half = 0.5 * MIDDLE + r - 1e-9
    ti = np.clip(t, -half, half) if ends else t
    return P @ hit.w + behind(ti, zi, body, ends) + 50.0 * (np.abs(z - zi) + (np.abs(t - ti) if ends else 0.0))


def _about(mid, size):
    """The corners of the smaller triangles about weights `mid`."""
    lo = np.clip(mid - 0.5 * size, 0.0, None)
    return lo[:, None] + np.eye(3)[None] * (1.0 - lo.sum(1))[:, None, None]


def on_triangles(hit, X, body, ends=True, turns=15, start=None, size=1.0, shrink=0.55):
    """The smallest g on each triangle X (m, 3, 3) and its place in weights: (g (m), weights (m, 3)). start: look about these weights first, `size` wide."""
    m = len(X)
    r = np.arange(m)
    C = np.tile(np.eye(3)[None], (m, 1, 1))                     # corners of the piece looked at, in weights
    mid, low = np.full((m, 3), 1.0 / 3.0), np.full(m, np.inf)
    best, at = np.full(m, np.inf), mid.copy()
    if start is not None:
        mid = start.copy()
        C = _about(mid, size)
    for _turn in range(turns):
        B = GRID @ C                                             # (m, points, 3)
        P = B @ X
        f = _guide(hit, P, body, ends)
        j = np.argmin(f, axis=1)
        k = f[r, j] < low
        low[k], mid[k] = f[r, j][k], B[r, j][k]
        g = hit.value(P, body, ends)
        j = np.argmin(g, axis=1)
        k = g[r, j] < best
        best[k], at[k] = g[r, j][k], B[r, j][k]
        # a smaller piece about the best place, kept in the triangle
        size *= shrink
        C = _about(mid, size)
    return best, at


WAYS = np.array([(r * math.cos(a), r * math.sin(a)) for r in (1.0, 0.45, 0.15) for a in np.linspace(0.0, 2.0 * math.pi, 16, endpoint=False)] + [(0.0, 0.0)])


def _on_surface(hit, p, uv, body, ends=True, reach=6.0):
    """From places (n, 2) on the part's surface down to the smallest g near them: (g, P)."""
    f = lambda X: hit.value(X, body, ends)
    X, U, V = p.frames(uv)
    uv, best, P = uv.copy(), f(X), X.copy()
    size, m = np.full(len(uv), reach), len(WAYS)
    for _turn in range(60):
        go = np.flatnonzero(size > 5e-4)
        if not len(go):
            break
        u, v = U[go], V[go]
        a = np.maximum(np.linalg.norm(u, axis=1), 1e-12)
        ex = u / a[:, None]
        b = (v * ex).sum(1)
        c = np.linalg.norm(v - b[:, None] * ex, axis=1)
        flat = c < 1e-9 * (a + np.abs(b))
        c = np.where(flat, 1.0, c)
        dv = WAYS[None, :, 1] / c[:, None]
        du = (WAYS[None, :, 0] - dv * b[:, None]) / a[:, None]
        w = (uv[go][:, None] + size[go][:, None, None] * np.stack([du, np.where(flat[:, None], 0.0, dv)], axis=2)).reshape(-1, 2)
        if p.box is not None:
            q = p.box()
            w = np.stack([np.clip(w[:, 0], q[0], q[1]), np.clip(w[:, 1], q[2], q[3])], axis=1)
        X, Us, Vs = p.frames(w)
        g = f(X)
        if p.inside is not None:
            g = np.where(p.inside(w), g, np.inf)
        g = g.reshape(-1, m)
        j = np.argmin(g, axis=1)
        k = np.arange(len(go)) * m + j
        top = g[np.arange(len(go)), j]
        better = top < best[go] - 1e-9
        i, k = go[better], k[better]
        uv[i], best[i], P[i], U[i], V[i] = w[k], top[better], X[k], Us[k], Vs[k]
        small = np.ones(len(go), bool)
        small[better] = j[better] >= 16                           # (the best at the rim of what was looked at: go on as far)
        size[go[small]] *= 0.45
    return best, P


class Found:
    """The smallest g on a group of parts: g (inf: not reached), P, part (number), body."""

    def __init__(self, g=np.inf, P=None, part=-1, body=CONTOUR):
        self.g, self.P, self.part, self.body = g, P, part, body


class Field:
    """The triangles of parts, ready to be looked at many times."""

    def __init__(self, parts, lo=None, hi=None):
        """lo, hi: only what comes into this box."""
        X, of, n = [], [], []
        for i, p in enumerate(parts):
            if not len(p.T):
                continue
            if lo is not None:
                if (p.hi < lo).any() or (p.lo > hi).any():
                    continue
                a, b = p.boxes()
                k = np.flatnonzero((b >= lo).all(1) & (a <= hi).all(1))
            else:
                k = np.arange(len(p.T))
            X.append(p.P[p.T[k]])
            of.append(np.full(len(k), i))
            n.append(k)
        self.parts = parts
        self.X = np.concatenate(X) if X else np.zeros((0, 3, 3))
        self.of = np.concatenate(of) if X else np.zeros(0, int)
        self.n = np.concatenate(n) if X else np.zeros(0, int)

    def rows(self, which):
        """The rows of the triangles of these parts."""
        m = np.zeros(len(self.parts), bool)
        m[list(which)] = True
        return np.flatnonzero(m[self.of])


@pausing
def least(field, rows, hit, ends=True, bodies=(CONTOUR, PLATE), limit=np.inf, exact=True):
    """The smallest g on the triangles `rows` of a Field, then on their surfaces: Found. Nothing at `limit` or beyond is looked for. exact=False: triangles only."""
    out = Found()
    if not len(rows):
        return out
    X = field.X[rows]
    got = []                                                      # (g, row, weights, body)
    best = limit
    for body in bodies:
        yield
        b = hit.bound(X, body, ends)
        o = np.flatnonzero(b < best + MARGIN)
        o = o[np.argsort(b[o], kind='stable')]
        at, chunk = 0, 256
        while at < len(o) and b[o[at]] < best + MARGIN:
            i = o[at:at + chunk]
            Y, of, W = _split(X[i], PIECE)                        # (large triangles in pieces: the search on them is sure)
            k = np.flatnonzero(hit.bound(Y, body, ends) < best + MARGIN)
            g, w = on_triangles(hit, Y[k], body, ends)
            i, w = i[of[k]], (w[:, None] @ W[k])[:, 0]
            if not len(g):
                at += chunk
                continue
            best = min(best, float(g.min()))
            k = g < best + MARGIN
            got.append((g[k], i[k], w[k], np.full(int(k.sum()), body)))
            at += chunk
            chunk = min(4096, 2 * chunk)
            yield
    if not got:
        return out
    g, i, w, body = (np.concatenate(q) for q in zip(*got))
    k = np.flatnonzero(g < best + (MARGIN if exact else 1e-9))
    if not len(k) or not np.isfinite(best):
        return out
    k = k[np.argsort(g[k], kind='stable')]
    P = (w[k][:, :, None] * X[i[k]]).sum(1)
    if not exact:
        return Found(float(g[k[0]]), P[0], int(field.of[rows[i[k[0]]]]), int(body[k[0]]))
    # one place in every 15 mm of each part and body
    cell = np.concatenate([np.floor(P / 15.0), field.of[rows[i[k]]][:, None], body[k][:, None]], axis=1)
    _u, first = np.unique(cell, axis=0, return_index=True)
    k = k[np.sort(first)[:40]]
    P = (w[k][:, :, None] * X[i[k]]).sum(1)
    of, bodies_k = field.of[rows[i[k]]], body[k]
    for n in np.unique(of):
        p = field.parts[n]
        for bo in np.unique(bodies_k[of == n]):
            yield
            r = np.flatnonzero((of == n) & (bodies_k == bo))
            if p.frames is not None and p.uv is not None:
                T = p.T[field.n[rows[i[k[r]]]]]
                uv = (w[k[r]][:, :, None] * p.uv[T]).sum(1)
                gs, Ps = _on_surface(hit, p, uv, int(bo), ends)
            else:
                gs, wt = on_triangles(hit, X[i[k[r]]], int(bo), ends, 80, w[k[r]], 0.1, 0.9)
                wt[g[k[r]] <= gs] = w[k[r]][g[k[r]] <= gs]
                gs, Ps = np.minimum(gs, g[k[r]]), (wt[:, :, None] * X[i[k[r]]]).sum(1)
            j = int(np.argmin(gs))
            if gs[j] < out.g:
                out = Found(float(gs[j]), Ps[j], int(n), int(bo))
    return out if out.g < limit else Found()


def turned(part, M):
    """A Part moved by a matrix (4 x 4): the car in another attitude."""
    R, t = M[:3, :3], M[:3, 3]

    def frames(uv):
        X, U, V = part.frames(uv)
        return X @ R.T + t, U @ R.T, V @ R.T
    p = Part(part.P @ R.T + t, part.T, part.uv, frames if part.frames is not None else None, part.inside, part.role, part.name, part.box)
    p.mark = part.mark + M.tobytes()
    return p


# --------------------------------------------------------------------------- the tests

OTHER = "OTHER"


def group(p):
    """The group a part is listed in: (role, side): lamps by side (-1 / 0 / +1), the others by role only."""
    role = p.role or OTHER
    if role in ("LAMP", "LENS"):
        c = 0.5 * (p.lo[1] + p.hi[1])
        return "LAMP", 0 if p.lo[1] < -1.0 and p.hi[1] > 1.0 and abs(c) < 0.25 * (p.hi[1] - p.lo[1]) else 1 if c > 0 else -1
    return role, 0


def field_of(parts, end, height=(HEIGHT, HEIGHT), more=FURTHEST):
    """The Field of what an impactor at this end can reach within `more` mm."""
    used = [p for p in parts if len(p.T)]
    if not used:
        return Field([])
    x = min(p.lo[0] for p in used) if end > 0 else max(p.hi[0] for p in used)
    # (an impactor at the corner goes in at 30 degrees and starts further back: the whole length of the overhang)
    far = more + 1400.0
    lo = np.array([x - 1.0 if end > 0 else x - far, -np.inf, height[0] - LOW - 1.0])
    hi = np.array([x + far if end > 0 else x + 1.0, np.inf, height[1] + TALL - LOW + 1.0])
    return Field(parts, lo, hi)


@pausing
def corner_place(field, hit, exact=True):
    """The impactor at a corner, its middle at the place where the contour touches first (Annex 3, 2.8.3 b): (Hit, Found)."""
    f = yield from least.steps(field, np.arange(len(field.X)), hit.moved(at=0.0), ends=False, bodies=(CONTOUR,), exact=exact)
    if f.P is None:
        return None, f
    return hit.moved(at=float(f.P @ hit.q)), f


@pausing
def car_corner(parts, end, side, angle=60.0):
    """3.1.5: where a vertical plane at 60 degrees to the centre plane touches the vehicle (at any height), or None."""
    w = Hit(end, side, angle).w
    best, at = np.inf, None
    for p in parts:
        if not len(p.T) or np.where(w > 0, p.lo, p.hi) @ w > best:
            continue
        yield
        s = p.P @ w
        i = int(np.argmin(s))
        q, X = s[i], p.P[i]
        if q < best + 1.0 and p.frames is not None and p.uv is not None:           # on the surface itself
            q, X = _plane_on(p, p.uv[i:i + 1], w)
        if q < best:
            best, at = q, X
    return at


class _Flat:
    """A flat plate without ends as a Hit (for the corner of 3.1.5)."""

    def __init__(self, w):
        self.w = w

    def value(self, P, _body, _ends=True):
        return P @ self.w


def _plane_on(p, uv, w):
    g, P = _on_surface(_Flat(w), p, uv, 0)
    return float(g[0]), P[0]


def limits(left, right):
    """How far the impactor's middle may stand to both sides in the straight test (Annex 3, 2.7.1): (lowest, highest) y; the corners' y."""
    return left + 0.5 * WIDTH, right - 0.5 * WIDTH


@pausing
def test(field, hit, named=True, more=FURTHEST, exact=True):
    """One impact with the impactor where it stands: dict(hit, first Found, rows [(travel, group, Found)] smallest first). named: the bumper is known; else only
    parts with a role are listed. Parts named BUMPER give way."""
    first = yield from least.steps(field, np.arange(len(field.X)), hit, exact=exact)
    out = {"hit": hit, "first": first, "rows": []}
    if first.P is None:
        return out
    by = {}
    for i in np.unique(field.of):
        by.setdefault(group(field.parts[i]), []).append(int(i))
    for g, which in by.items():
        if g[0] == "BUMPER" or (g[0] == OTHER and not named):
            continue
        f = yield from least.steps(field, field.rows(which), hit, limit=first.g + more, exact=exact)
        if f.P is not None:
            out["rows"].append((max(0.0, f.g - first.g), g, f))
    out["rows"].sort(key=lambda r: r[0])
    return out


@pausing
def worst(field, hit, lo, hi, heights=None, role="LAMP", step=20.0):
    """The sideways place (and, with heights = (lowest, highest), the height) of the straight impactor with the least travel to a lamp: (travel, Hit) or None."""
    rows = field.rows([i for i in range(len(field.parts)) if group(field.parts[i])[0] == role])
    if not len(rows) or hi < lo:
        return None
    everything = np.arange(len(field.X))
    seen = {}

    def travel(y, z):
        k = round(y, 3), round(z, 3)
        if k not in seen:
            h = hit.moved(at=y, height=z)
            f = yield from least.steps(field, everything, h, exact=False)
            if f.P is None:
                seen[k] = np.inf
            else:
                g = yield from least.steps(field, rows, h, limit=f.g + FURTHEST, exact=False)
                seen[k] = g.g - f.g
        return seen[k]
    Y = np.linspace(lo, hi, max(1, int(math.ceil((hi - lo) / step))) + 1)
    Z = [hit.height] if heights is None else np.linspace(*heights, 5).tolist()
    for z in Z:
        for y in Y:
            yield from travel(float(y), float(z))
    top = sorted(seen, key=seen.get)[:3]                            # closer about the best three
    if not np.isfinite(seen[top[0]]):
        return None
    dy0, dz0 = (Y[1] - Y[0] if len(Y) > 1 else 0.0), (Z[1] - Z[0] if len(Z) > 1 else 0.0)
    for at in top:
        dy, dz = dy0, dz0
        while max(dy, dz) > 0.5:
            dy, dz = 0.5 * dy, 0.5 * dz
            for a in (-1, 0, 1):
                for b in (-1, 0, 1) if dz else (0,):
                    y, z = min(max(at[0] + a * dy, lo), hi), at[1] + b * dz
                    if heights is not None:
                        z = min(max(z, heights[0]), heights[1])
                    if (yield from travel(y, z)) < seen[at] - 1e-6:
                        at = round(y, 3), round(z, 3)
    y, z = min(seen, key=seen.get)
    h = hit.moved(at=y, height=z)
    r = yield from test.steps(field, h)
    t = [q[0] for q in r["rows"] if q[1][0] == role]
    return (t[0], h) if t else None


# --------------------------------------------------------------------------- for the picture

def below(X, f):
    """The parts of triangles X (n, 3, 3) where f (n, 3), linear on them, is not above 0, as triangles."""
    out = [X[(f <= 0.0).all(1)]]
    n_in = (f <= 0.0).sum(1)
    for k in (1, 2):
        r = np.flatnonzero(n_in == k)
        if not len(r):
            continue
        a = np.argmax((f[r] <= 0.0) if k == 1 else (f[r] > 0.0), axis=1)          # the corner alone on its side
        q = np.arange(len(r))
        A, B, C = X[r][q, a], X[r][q, (a + 1) % 3], X[r][q, (a + 2) % 3]
        fa, fb, fc = f[r][q, a], f[r][q, (a + 1) % 3], f[r][q, (a + 2) % 3]
        with np.errstate(invalid='ignore', divide='ignore'):
            tb = np.where(np.isfinite(fa) & np.isfinite(fb), fa / (fa - fb), 0.5)[:, None]
            tc = np.where(np.isfinite(fa) & np.isfinite(fc), fa / (fa - fc), 0.5)[:, None]
        D, E = A + tb * (B - A), A + tc * (C - A)
        out += [np.stack([A, D, E], axis=1)] if k == 1 else [np.stack([D, B, C], axis=1), np.stack([D, C, E], axis=1)]
    return np.concatenate(out)


@pausing
def reached(field, hit, front, size=6.0):
    """What the impactor covers when its foremost line stands at `front` (in g): {is it bumper: triangles (n, 3, 3)}."""
    out = {True: [], False: []}
    soft = np.array([p.role == "BUMPER" for p in field.parts] + [False])
    for body in (CONTOUR, PLATE):
        r = np.flatnonzero(hit.bound(field.X, body) < front)
        for i in range(0, len(r), 2000):
            yield
            X, of, _w = _split(field.X[r[i:i + 2000]], size)
            f = hit.value(X, body) - front
            k = (f <= 0.0).any(1)
            s = soft[field.of[r[i:i + 2000]][of]]
            for b in (True, False):
                out[b].append(below(X[k & (s == b)], f[k & (s == b)]))
    return {b: np.concatenate(v) if v else np.zeros((0, 3, 3)) for b, v in out.items()}


def shape(hit, front, thick=60.0):
    """The impactor with its foremost line at `front`: (triangles (n, 3, 3), its edges [polylines]) in the car's frame."""
    def outline(r, back):
        """Half way round in the plan (t, behind), a round end of radius r about the ends' centres `mid` behind the front."""
        a = np.linspace(0.0, 0.5 * math.pi, 9)
        right = np.stack([0.5 * MIDDLE + r * np.sin(a), -r * np.cos(a)], axis=1)
        right = np.concatenate([right, [[0.5 * MIDDLE + r, back]]])
        return np.concatenate([right[::-1] * [-1.0, 1.0], right])

    def place(Q, mid, z):
        s = front - Q[:, 1] - mid
        return (Q[:, :1] + hit.at) * hit.q + s[:, None] * hit.w + np.array([0.0, 0.0, hit.height + z])
    tri, lines = [], []

    def skin(rings):
        for A, B in zip(rings[:-1], rings[1:]):
            n = len(A)
            i = np.arange(n - 1)
            tri.append(np.stack([A[i], A[i + 1], B[i + 1]], axis=1))
            tri.append(np.stack([A[i], B[i + 1], B[i]], axis=1))
    zs = np.array([-Z_END, -0.5 * HIGH, 0.0, 0.5 * HIGH, Z_END])
    drop = np.array([DEEP, _EDGE_AT, 0.0, _EDGE_AT, DEEP])
    rings = [place(outline(ROUND - e, DEEP + thick - ROUND), ROUND, z) for z, e in zip(zs, drop)]
    skin(rings)
    lines += rings
    lines += [np.array([q[k] for q in rings]) for k in (0, 1, -2, -1)]
    for a, b in ((-LOW, -Z_END), (Z_END, TALL - LOW)):
        R = [place(outline(PLATE_ROUND, thick - PLATE_ROUND), DEEP + PLATE_ROUND, z) for z in (a, b)]
        skin(R)
        lines += [R[0] if a < 0 else R[1]] + [np.array([q[k] for q in R]) for k in (0, 1, 9, 10, -2, -1)]
    return np.concatenate(tri), lines
