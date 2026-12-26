# SPDX-License-Identifier: GPL-3.0-or-later
"""GExtrap's maths (plain numpy and the core, no Blender): surfaces made longer or shorter across an edge, evenly or by an amount that
varies along the edge, over runs of connected edges.

Everything works on a surface turned so that the moved edge is u = 1 and v runs along the run (`Grid`, both parameters 0 .. 1). A step h(v)
moves the edge along each line v = const from u = 1 to u = 1 + h(v), on the natural continuation of the last span.

    one step for all v     exact: the core's Extend / split (`even`). Over a run the step of each surface follows from its neighbour, so that
                           both sides of a joint get the same length (`even_steps`).
    h(v)                   `uneven`: the original with u scaled by 1 + h(v), fitted in the surface's own degrees and spans. The far edge is
                           kept, the side edges are exact where the surface has one span across; inside, the distance to the original
                           surface (not to its parameter lines) is made smallest. `deviation` measures what is left."""
import numpy as np

GL_X, GL_W = np.polynomial.legendre.leggauss(12)
GL_X, GL_W = (GL_X + 1.0) / 2.0, GL_W / 2.0
LEAST = 0.005                    # of the length across the edge at least this much stays


def basis(k, p, t):
    """B-spline basis at t (rows) for the knots k, degree p; outside the domain the end spans' polynomials carried on."""
    k, t = np.asarray(k, dtype=np.float64), np.asarray(t, dtype=np.float64).ravel()
    n = len(k) - p - 1
    lo, hi = np.searchsorted(k, k[p], side='right') - 1, np.searchsorted(k, k[n], side='left') - 1
    s = np.clip(np.searchsorted(k, t, side='right') - 1, lo, hi)
    N = np.zeros((len(t), p + 1))
    N[:, 0] = 1.0
    for q in range(1, p + 1):
        kept = np.zeros(len(t))
        for r in range(q):
            right, left = k[s + r + 1] - t, t - k[s + 1 - q + r]
            x = N[:, r] / (right + left)
            N[:, r] = kept + right * x
            kept = left * x
        N[:, q] = kept
    out = np.zeros((len(t), n))
    out[np.arange(len(t))[:, None], s[:, None] - p + np.arange(p + 1)] = N
    return out


def slopes(k, p, t):
    """First derivatives of `basis`."""
    k = np.asarray(k, dtype=np.float64)
    n = len(k) - p - 1
    t = np.asarray(t, dtype=np.float64).ravel()
    if p == 0:
        return np.zeros((len(t), n))
    lower = basis(k[1:-1], p - 1, t)                    # (the same domain, one function less)
    a = k[p + 1:p + n] - k[1:n]
    a = np.where(a > 0, p / np.where(a > 0, a, 1.0), 0.0)
    out = np.zeros((len(t), n))
    out[:, 1:] += lower * a
    out[:, :-1] -= lower * a
    return out


class Grid:
    """A surface (or a curve: one column) with homogeneous control points H[i, j], u and v running 0 .. 1."""

    def __init__(self, du, dv, ku, kv, H):
        self.du, self.dv = du, dv
        self.ku, self.kv = (np.asarray(k, dtype=np.float64) for k in (ku, kv))
        self.H = np.asarray(H, dtype=np.float64)

    def at(self, u, v, d=False):
        """Points at pairs (u, v); with d also the derivatives along u and v."""
        u, v = np.broadcast_arrays(np.asarray(u, dtype=np.float64).ravel(), np.asarray(v, dtype=np.float64).ravel())
        Bu, Bv = basis(self.ku, self.du, u), basis(self.kv, self.dv, v)
        R = np.tensordot(Bv, self.H, axes=(1, 1))        # (points, nu, 4)
        A = np.einsum('ai,aic->ac', Bu, R)
        P = A[:, :3] / A[:, 3:]
        if not d:
            return P
        X = np.einsum('ai,aic->ac', slopes(self.ku, self.du, u), R)
        Y = np.einsum('ai,aic->ac', Bu, np.tensordot(slopes(self.kv, self.dv, v), self.H, axes=(1, 1)))
        return P, (X[:, :3] - P * X[:, 3:]) / A[:, 3:], (Y[:, :3] - P * Y[:, 3:]) / A[:, 3:]


def _clamped(k, p):
    k = np.asarray(k, dtype=np.float64)
    e = 1e-9 * max(k[-1] - k[0], 1e-300)
    return bool(np.all(np.abs(k[:p + 1] - k[0]) <= e) and np.all(np.abs(k[-p - 1:] - k[-1]) <= e))


def _unit_knots(k, p):
    k = np.asarray(k, dtype=np.float64)
    a, b = k[p], k[-p - 1]
    return (k - a) / (b - a)


def turned(S, edge, flip=False):
    """The surface tuple S with `edge` at u = 1 (flip: v the other way round)."""
    du, dv, ku, kv, nu, nv, pts, w = S
    H = np.ones((nu, nv, 4))
    H[..., 3] = 1.0 if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    H[..., :3] = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3) * H[..., 3:]
    ku, kv = _unit_knots(ku, du), _unit_knots(kv, dv)
    if edge[0] == "V":
        du, dv, ku, kv, H = dv, du, kv, ku, H.transpose(1, 0, 2)
    if edge[1] == "0":
        ku, H = 1.0 - ku[::-1], H[::-1]
    if flip:
        kv, H = 1.0 - kv[::-1], H[:, ::-1]
    return Grid(du, dv, ku, kv, H)


def turned_back(G, S, edge, flip=False, both=False):
    """The surface tuple of a Grid made from S by `turned`: S's parameter range along the edge, 0 .. 1 across it (as the core's Extend); both:
    S's range across it too."""
    du, dv, ku, kv, H = G.du, G.dv, G.ku, G.kv, G.H
    if flip:
        kv, H = 1.0 - kv[::-1], H[:, ::-1]
    if edge[1] == "0":
        ku, H = 1.0 - ku[::-1], H[::-1]
    along, p = (S[3], S[1]) if edge[0] == "U" else (S[2], S[0])
    kv = along[p] + kv * (along[-p - 1] - along[p])
    if both:
        k, p = (S[2], S[0]) if edge[0] == "U" else (S[3], S[1])
        ku = k[p] + ku * (k[-p - 1] - k[p])
    if edge[0] == "V":
        du, dv, ku, kv, H = dv, du, kv, ku, H.transpose(1, 0, 2)
    w = H[..., 3].ravel()
    P = (H[..., :3] / H[..., 3:]).reshape(-1, 3)
    return (du, dv, [float(x) for x in ku], [float(x) for x in kv], H.shape[0], H.shape[1], [tuple(map(float, q)) for q in P],
            None if S[7] is None else [float(x) for x in w])


def uv_turned(S, edge, flip=False):
    """(uv of S -> (u, v) of the Grid, and back), for arrays of pairs."""
    lo = np.array([S[2][S[0]], S[3][S[1]]], dtype=np.float64)
    size = np.array([S[2][-S[0] - 1], S[3][-S[1] - 1]], dtype=np.float64) - lo
    swap = edge[0] == "V"

    def there(q):
        q = (np.asarray(q, dtype=np.float64).reshape(-1, 2) - lo) / size
        q = q[:, ::-1].copy() if swap else q
        if edge[1] == "0":
            q[:, 0] = 1.0 - q[:, 0]
        if flip:
            q[:, 1] = 1.0 - q[:, 1]
        return q

    def back(q):
        q = np.array(q, dtype=np.float64).reshape(-1, 2)
        if edge[1] == "0":
            q[:, 0] = 1.0 - q[:, 0]
        if flip:
            q[:, 1] = 1.0 - q[:, 1]
        return (q[:, ::-1] if swap else q) * size + lo
    return there, back


def curve_grid(crv, at_end):
    """A curve tuple as a Grid of one column whose u = 1 is the end to move."""
    deg, k, pts, w = crv
    H = np.ones((len(pts), 1, 4))
    H[:, 0, 3] = 1.0 if w is None else w
    H[:, 0, :3] = np.asarray(pts, dtype=np.float64) * H[:, 0, 3:]
    k = _unit_knots(k, deg)
    if not at_end:
        k, H = 1.0 - k[::-1], H[::-1]
    return Grid(deg, 0, k, [0.0, 1.0], H)


# --------------------------------------------------------------------------- lengths across the edge

def _speed(G, u, v):
    return np.linalg.norm(G.at(u, v, True)[1], axis=1)


def _between(G, v, a, b, parts=4):
    """Length of the lines v (array) from u = a to b (arrays, a <= b), inside one span or past the edge."""
    x = ((np.arange(parts)[:, None] + GL_X) / parts).ravel()
    w = np.tile(GL_W, parts) / parts
    u = a[:, None] + (b - a)[:, None] * x
    return (_speed(G, u, np.repeat(v, len(x))).reshape(len(v), -1) * w).sum(axis=1) * (b - a)


def _table(G, v, cells=6):
    """u values and, for the lines v, the length from each to u = 1."""
    ks = np.unique(G.ku[(G.ku > -1e-12) & (G.ku < 1.0 + 1e-12)])
    us = np.unique(np.concatenate([np.linspace(a, b, cells + 1) for a, b in zip(ks[:-1], ks[1:]) if b - a > 1e-12]))
    L = np.stack([_between(G, v, np.full(len(v), a), np.full(len(v), b), 1) for a, b in zip(us[:-1], us[1:])], axis=1)
    return us, np.concatenate([np.cumsum(L[:, ::-1], axis=1)[:, ::-1], np.zeros((len(v), 1))], axis=1)


def across(G, v):
    """The whole length across the edge along the lines v."""
    v = np.atleast_1d(np.asarray(v, dtype=np.float64))
    return _table(G, v)[1][:, 0]


def grown(G, v, h):
    """The signed length each line v gains by the step h (scalar or array)."""
    v = np.atleast_1d(np.asarray(v, dtype=np.float64))
    h = np.broadcast_to(np.asarray(h, dtype=np.float64), v.shape)
    out = np.zeros(len(v))
    up = h > 0
    if up.any():
        out[up] = _between(G, v[up], np.ones(up.sum()), 1.0 + h[up], 8)
    down = h < 0
    if down.any():
        us, L = _table(G, v[down])
        u = np.maximum(1.0 + h[down], 0.0)
        i = np.clip(np.searchsorted(us, u, side='right') - 1, 0, len(us) - 2)
        out[down] = -(L[np.arange(len(u)), i + 1] + _between(G, v[down], u, us[i + 1], 1))
    return out


def step_for(G, v, d):
    """The step h by which each line v gains the signed length d (array)."""
    v = np.atleast_1d(np.asarray(v, dtype=np.float64))
    d = np.broadcast_to(np.asarray(d, dtype=np.float64), v.shape)
    h = np.zeros(len(v))
    up = d > 0
    if up.any():
        x = np.minimum(d[up] / np.maximum(_speed(G, 1.0, v[up]), 1e-300), 1e3)
        lo, hi = np.zeros(up.sum()), np.full(up.sum(), np.inf)
        for _ in range(80):                             # the length rises with the step: Newton, kept between the bounds
            r = _between(G, v[up], np.ones(len(x)), 1.0 + x, 8) - d[up]
            if np.all(np.abs(r) <= 1e-12 * d[up]):
                break
            lo, hi = np.where(r < 0, x, lo), np.where(r > 0, x, hi)
            y = x - r / np.maximum(_speed(G, 1.0 + x, v[up]), 1e-300)
            bad = ~((y > lo) & (y < hi))
            y = np.where(bad, np.where(np.isfinite(hi), (lo + hi) / 2.0, 2.0 * x), y)
            if np.all(np.abs(y - x) <= 1e-15 * (1.0 + x)):
                break
            x = y
        if not np.all(np.isfinite(x)) or x.max() > 1e3:
            raise ValueError("that is too far for this shape")
        h[up] = x
    down = d < 0
    if down.any():
        us, L = _table(G, v[down])
        want = -d[down]
        if np.any(want > (1.0 - LEAST) * L[:, 0]):
            raise ValueError("that would leave nothing")
        i = np.array([np.searchsorted(-row, -q, side='right') - 1 for row, q in zip(L, want)])
        i = np.clip(i, 0, len(us) - 2)
        a, b, rest = us[i].copy(), us[i + 1].copy(), want - L[np.arange(len(i)), i + 1]
        end = b.copy()
        x = b - (b - a) * rest / np.maximum(L[np.arange(len(i)), i] - L[np.arange(len(i)), i + 1], 1e-300)
        for _ in range(60):
            r = _between(G, v[down], x, end, 1) - rest
            if np.all(np.abs(r) <= 1e-13 * L[:, 0]):
                break
            a, b = np.where(r > 0, x, a), np.where(r < 0, x, b)
            y = x + r / np.maximum(_speed(G, x, v[down]), 1e-300)
            x = np.where((y >= a) & (y <= b), y, (a + b) / 2.0)
        h[down] = x - 1.0
    return h


def edge_length(G, v=None):
    """Length of the edge u = 1, or from its start up to each v."""
    ks = np.unique(np.clip(G.kv, 0.0, 1.0))
    vs = np.unique(np.concatenate([np.linspace(a, b, 7) for a, b in zip(ks[:-1], ks[1:])]))

    def piece(a, b):
        t = a[:, None] + (b - a)[:, None] * GL_X
        return (np.linalg.norm(G.at(1.0, t, True)[2], axis=1).reshape(len(a), -1) * GL_W).sum(axis=1) * (b - a)
    L = np.concatenate([[0.0], np.cumsum(piece(vs[:-1], vs[1:]))])
    if v is None:
        return float(L[-1])
    v = np.clip(np.atleast_1d(np.asarray(v, dtype=np.float64)), 0.0, 1.0)
    i = np.clip(np.searchsorted(vs, v, side='right') - 1, 0, len(vs) - 2)
    return L[i] + piece(vs[i], v)


# --------------------------------------------------------------------------- runs of connected edges

def _tips(Gs):
    """The ends of the edges u = 1 (Grids), (edge, end, 3), and the unit directions in which the surfaces go on there."""
    got = [G.at(1.0, [0.0, 1.0], True) for G in Gs]
    D = np.array([X for _P, X, _Y in got]).reshape(-1, 2, 3)
    return np.array([P for P, _X, _Y in got]).reshape(-1, 2, 3), D / np.maximum(np.linalg.norm(D, axis=2), 1e-300)[..., None]


def tips_near(Gs, names, least, most):
    """[(distance, i, end of i, j, end of j)], i < j: ends of the edges of different surfaces over `least` and up to `most` apart where both
    surfaces go on in the same direction (within 10 degrees)."""
    P, D = _tips(Gs)
    P, D, who, out = P.reshape(-1, 3), D.reshape(-1, 3), np.unique(np.asarray(names), return_inverse=True)[1].ravel(), []
    order = np.argsort(P[:, 0], kind='stable') if len(P) else np.zeros(0, dtype=int)
    x = P[order, 0]
    till = np.searchsorted(x, x + most, side='right')               # (only what is near along x is compared)
    for s, a in enumerate(order):
        c = order[s + 1:till[s]]
        c = c[np.abs(P[c, 1] - P[a, 1]) <= most]
        if len(c):
            d = np.linalg.norm(P[c] - P[a], axis=1)
            ok = (d > least) & (d <= most) & (who[c // 2] != who[a // 2]) & (D[c] @ D[a] > 0.985)
            for q, e in zip(c[ok], d[ok]):
                i, j = sorted((int(a), int(q)))
                out.append((float(e), i // 2, i % 2, j // 2, j % 2))
    return sorted(out)


def runs(Gs, names, tol):
    """The picked edges (Grids, not flipped) put together: [([(index, flip), ...], closed)]. Two edges meet where their ends lie within
    tol and both surfaces go on in the same direction there (a shared side edge)."""
    near = tips_near(Gs, names, -1.0, tol)
    link = {}
    for _d, i, a, j, b in near:
        if (i, a) not in link and (j, b) not in link:
            link[i, a], link[j, b] = (j, b), (i, a)
    out, used = [], set()
    for start in sorted(range(len(Gs)), key=lambda i: ((i, 0) in link) + ((i, 1) in link) == 2):   # (free ends first, then rings)
        if start in used:
            continue
        flip = (start, 0) in link and (start, 1) not in link
        run, i, closed = [], start, False
        while True:
            run.append((i, flip))
            used.add(i)
            nxt = link.get((i, 0 if flip else 1))
            if nxt is None:
                break
            if nxt[0] in used:
                closed = nxt[0] == start and len(run) > 1
                break
            i, flip = nxt[0], nxt[1] == 1
        out.append((run, closed))
    return out


def even_steps(Gs, d, closed=False):
    """One step for each surface of a run so that both sides of each joint gain the same length and the surfaces gain d in the middle, in the
    mean over the edge's length. None: a ring whose steps do not come round to the first again."""
    w = np.array([edge_length(G) for G in Gs])
    w = w / w.sum() if w.sum() > 0 else np.full(len(Gs), 1.0 / len(Gs))

    def steps(h):
        out = [h]
        for A, B in zip(Gs[:-1], Gs[1:]):
            out.append(float(step_for(B, 0.0, grown(A, 1.0, out[-1]))[0]))
        return out

    def got(h):
        hs = steps(h)
        return hs, float(sum(x * grown(G, 0.5, s)[0] for x, G, s in zip(w, Gs, hs))) - d
    h = float(step_for(Gs[0], 0.5, d)[0])
    if len(Gs) > 1:
        a, b = 0.0, None                                # (0 gives too little; b too much)
        hs = None
        for i in range(80):
            try:
                hs, r = got(h)
            except ValueError:
                hs, r = None, np.sign(d) * np.inf       # a surface has run out: too much
            if abs(r) <= 1e-12 * abs(d):
                break
            if (r < 0) == (d > 0):
                a, ra = h, r
            else:
                b, rb = h, r
            if b is None:
                h *= 1.5 if a == 0.0 or not np.isfinite(r) else min(max(d / (d + r), 1.0 + 1e-9), 4.0) * (1.0 + 1e-9)
            elif a == 0.0 or not np.isfinite(rb) or i % 4 == 3:
                h = (a + b) / 2.0
            else:
                h = a + (b - a) * ra / (ra - rb)
            if b is not None and abs(b - a) <= 1e-15 * abs(b):
                break
        if hs is None:
            raise ValueError("that would leave nothing")
    else:
        hs = [h]
    if closed and abs(float(step_for(Gs[0], 0.0, grown(Gs[-1], 1.0, hs[-1]))[0]) - hs[0]) > 1e-6 * abs(hs[0]):
        return None
    return hs


def law(Gs, d, first, last):
    """For each surface of a run the function v -> length gained there: d * first at the run's start, d * last at its end, straight in
    between over the length of the run's edge."""
    L = [edge_length(G) for G in Gs]
    at, total = np.concatenate([[0.0], np.cumsum(L)]), max(sum(L), 1e-300)

    def one(G, a):
        return lambda v: d * (first + (last - first) * (a + edge_length(G, v)) / total)
    return [one(G, a) for G, a in zip(Gs, at)]


# --------------------------------------------------------------------------- the new surfaces

def even(sc, S, edge, h):
    """Exact: the surface tuple carried on by the step h (as Alias' Extend), or cut."""
    if h == 0.0:
        return S
    if h > 0:
        G = turned(S, edge)
        speed = [max(float(_speed(Grid(G.du, 0, G.ku, [0.0, 1.0], G.H[:, j:j + 1]), 1.0, 0.0)[0]), 1e-300) for j in range(G.H.shape[1])]
        most = max(speed)
        ends = [x for x in (speed[0], speed[-1]) if x > 1e-9 * most] or [most]      # (a corner at a dome's tip: as the core)
        R = sc.surface_extend(S, edge, float(h) / float(np.mean([1.0 / x for x in ends])))
        if R[7] is not None and min(R[7]) <= 1e-3 * max(R[7]):
            raise ValueError("a rational surface cannot be carried on that far")
        return R
    a, b = sc.surface_split(S, edge[0], 1.0 + h if edge[1] == "1" else -h)
    return a if edge[1] == "1" else b


def nearest(G, X, u, v, rounds=12):
    """The points of G (carried on past its edges) nearest to X, from the starts u, v: (u, v, points, unit normals). Never further away than
    at the start: a step that leads away (many short spans, narrow bends) is taken back and tried shorter."""
    X, u, v = np.asarray(X, dtype=np.float64), np.array(u, dtype=np.float64), np.array(v, dtype=np.float64)
    P, a, b = G.at(u, v, True)
    r = X - P
    far, reach, on = (r * r).sum(axis=1), np.full(len(u), 0.2), np.arange(len(u))       # (on: the points still under way)
    noise = 1e-28 * max(float(np.abs(X).max(initial=0.0)), 1e-300) ** 2
    for _ in range(3 * rounds):
        c, d, q = a[on], b[on], r[on]
        E, F, H = (c * c).sum(axis=1), (c * d).sum(axis=1), (d * d).sum(axis=1)
        D = np.maximum(E * H - F * F, 1e-12 * np.maximum(E * H, 1e-300))
        ra, rb = (q * c).sum(axis=1), (q * d).sum(axis=1)
        x, y = (H * ra - F * rb) / D, (E * rb - F * ra) / D
        f = np.minimum(1.0, reach[on] / np.maximum(np.maximum(np.abs(x), np.abs(y)), 1e-300))
        x, y = x * f, y * f
        going = np.maximum(np.abs(x), np.abs(y)) >= 1e-13
        on, x, y = on[going], x[going], y[going]
        if not len(on):
            break
        Q, c, d = G.at(u[on] + x, v[on] + y, True)
        q = X[on] - Q
        now = (q * q).sum(axis=1)
        good = now <= far[on] + noise
        reach[on] = np.where(good, 0.2, np.maximum(np.abs(x), np.abs(y)) / 4.0)
        i = on[good]
        u[i], v[i], far[i] = u[i] + x[good], v[i] + y[good], now[good]
        P[i], a[i], b[i], r[i] = Q[good], c[good], d[good], q[good]
    n = np.cross(a, b)
    return u, v, P, n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]


def _stations(k, p, most=300):
    """Sample parameters: more than enough in each span, denser at its ends, 0 and 1 included."""
    ks = np.unique(np.clip(k, 0.0, 1.0))
    m = max(p + 2, min(2 * p + 2, most // max(len(ks) - 1, 1)))
    x = (1.0 - np.cos(np.pi * (np.arange(m) + 0.5) / m)) / 2.0
    return np.concatenate([[0.0]] + [a + (b - a) * x for a, b in zip(ks[:-1], ks[1:])] + [[1.0]])


def _raised(k, p, e):
    """Knots for the degree e higher with the same continuity."""
    ks, n = np.unique(k, return_counts=True)
    return np.repeat(ks, n + e), p + e


def _apart(ks, old):
    """Sorted knots; those closer together than 1e-4 as one (a knot that was there several times stays so)."""
    most = max(np.unique(np.round(old, 9), return_counts=True)[1])
    out = []
    for k in sorted(ks):
        near = [q for q in out if k - q < 1e-4]
        if len(near) < most:
            out.append(near[0] if near else k)
    return np.array(sorted(out))


def _line(B, Y, a, b):
    """Control points of a line of samples Y, its ends given."""
    q = np.zeros((B.shape[1], 4))
    q[0], q[-1] = a, b
    if len(q) > 2:
        q[1:-1] = np.linalg.lstsq(B[:, 1:-1], Y - np.outer(B[:, 0], a) - np.outer(B[:, -1], b), rcond=None)[0]
    return q


def uneven(G, step, common, refine=0, rounds=6):
    """The Grid with its edge moved by step(v) (a function), see the module's text. common: the mean step of the whole run, which places the
    knots: neighbours with the same side edge then get the same new side edge. refine: so many degrees more along the edge, and where there are
    several spans across it as many more knots for each one there: the side edges are exact then too."""
    du = G.du
    ku, last = G.ku.copy(), G.ku[-G.du - 2]
    if last > 0 and refine:                              # several spans across: each knot where it comes to lie on either side edge
        inner = [k / (1.0 + h) for k in ku[du + 1:-du - 1] for h in np.linspace(*step(np.array([0.0, 1.0])), refine + 1)]
        ku = np.concatenate([ku[:du + 1], _apart([k for k in inner if k < 1.0 - 1e-4], ku[du + 1:-du - 1]), ku[-du - 1:]])
    elif last > 0:
        f = 1.0 / (1.0 + common)
        ku[du + 1:-du - 1] *= f if f <= 1.0 or last * f < 0.9 else max(0.9 / last, 1.0)
    kv, dv = _raised(G.kv, G.dv, refine)
    s, v = _stations(ku, du), _stations(kv, dv)
    h = step(v)
    Bu, Bv = basis(ku, du, s), basis(kv, dv, v)
    U = np.outer(s, 1.0 + h)
    rows = np.tensordot(basis(G.kv, G.dv, v), G.H, axes=(1, 1))             # (v, nu, 4)
    T = np.stack([basis(G.ku, du, U[:, j]) @ rows[j] for j in range(len(v))], axis=1)
    if T[..., 3].min() <= 1e-3 * T[..., 3].max():
        raise ValueError("a rational surface cannot be carried on that far")
    nu, nv = len(ku) - du - 1, len(kv) - dv - 1
    X = np.zeros((nu, nv, 4))
    X[0] = np.linalg.lstsq(Bv, T[0], rcond=None)[0] if refine else G.H[0]
    X[:, 0], X[:, -1] = _line(Bu, T[:, 0], T[0, 0], T[-1, 0]), _line(Bu, T[:, -1], T[0, -1], T[-1, -1])
    X[-1] = _line(Bv, T[-1], T[-1, 0], T[-1, -1])
    if nu > 2 and nv > 2:
        R = T - np.einsum('ai,bj,ijc->abc', Bu[:, [0, -1]], Bv, X[[0, -1]], optimize=True)
        R -= np.einsum('ai,bj,ijc->abc', Bu[:, 1:-1], Bv[:, [0, -1]], X[1:-1][:, [0, -1]], optimize=True)
        X[1:-1, 1:-1] = np.einsum('ia,jb,abc->ijc', np.linalg.pinv(Bu[:, 1:-1]), np.linalg.pinv(Bv[:, 1:-1]), R, optimize=True)
    if X[..., 3].min() <= 0:
        raise ValueError("a rational surface cannot be carried on that far")
    if nv > 2 and rounds and (nu - 1) * (nv - 2) <= 150:
        _settle(G, X, Bu, Bv, U, v, T, rounds)
    return Grid(du, dv, ku, kv, X)


def _settle(G, X, Bu, Bv, U, v, T, rounds):
    """The free control points moved so that the distance to the surface G is smallest (squares of the distances along its normals), held a
    little to the samples T: sliding along the surface costs a hundredth. The old area counts more than the new one."""
    nu, nv = X.shape[:2]
    W = X[..., 3]
    M = np.einsum('ai,bj,ij->abij', Bu, Bv, W, optimize=True)
    M = (M / M.sum(axis=(2, 3), keepdims=True)).reshape(-1, nu * nv)
    free = np.zeros((nu, nv), dtype=bool)
    free[1:, 1:-1] = True
    f = free.ravel()
    P = (X[..., :3] / W[..., None]).reshape(-1, 3)
    goal = (T[..., :3] / T[..., 3:]).reshape(-1, 3)
    u, vs = U.ravel().copy(), np.tile(v, len(U))
    w = np.where(u > 1.0, 0.3, 1.0)
    hold = np.full(U.shape, 0.1)
    hold[-1] = 0.3                                       # the new edge: where it should run
    hold = hold.ravel()[:, None]
    A, fixed, m = M[:, f], M[:, ~f] @ P[~f], int(f.sum())
    held, rest = hold * A, hold * (goal - fixed)
    base, right = held.T @ held, held.T @ rest
    best, worst = None, np.inf
    for i in range(rounds + 1):
        Q = M @ P
        u, vs, F, n = nearest(G, Q, u, vs, 4)
        far = float((np.linalg.norm(Q - F, axis=1) * w).max())
        settled = far > 0.98 * worst                     # (nearly always after the second round)
        if far < worst:
            best, worst = P.copy(), far
        if settled or i == rounds:
            break
        J = np.concatenate([(w * n[:, c])[:, None] * A for c in range(3)], axis=1)
        N, r = J.T @ J, J.T @ (w * ((F - fixed) * n).sum(axis=1))
        for c in range(3):
            q = slice(c * m, (c + 1) * m)
            N[q, q] += base
            r[q] += right[:, c]
        try:
            P[f] = np.linalg.solve(N, r).reshape(3, m).T
        except np.linalg.LinAlgError:
            break
        if not np.all(np.isfinite(P)):
            break
    X[..., :3] = best.reshape(nu, nv, 3) * W[..., None]


# --------------------------------------------------------------------------- what is left, measured

def deviation(G, X, step):
    """Largest distance of the new surface X from the old one G: (inside the old area, in the new area from its natural continuation)."""
    s, v = (np.unique(np.concatenate([np.linspace(0.0, 1.0, 25), _stations(k, 3, 80)])) for k in (X.ku, X.kv))
    s, v = (q.ravel() for q in np.meshgrid(s, v, indexing='ij'))
    Q = X.at(s, v)
    u, _v, P, _n = nearest(G, Q, s * (1.0 + step(v)), v, 25)
    d = np.linalg.norm(Q - P, axis=1)
    old = u <= 1.0 + 1e-9
    return float(d[old].max(initial=0.0)), float(d[~old].max(initial=0.0))


def _foot(B, v, P, q=None, rounds=30):
    """Parameters of the points of B's line v (carried on past its ends) nearest to P."""
    if q is None:
        ks = np.unique(np.clip(B.ku, 0.0, 1.0))
        t = np.unique(np.concatenate([np.linspace(a, b, max(9, 257 // len(ks))) for a, b in zip(ks[:-1], ks[1:])]))
        q = t[np.argmin(((P[:, None] - B.at(t, v)[None]) ** 2).sum(axis=2), axis=1)]
    for _ in range(rounds):
        F, x, _y = B.at(q, v, True)
        s = ((P - F) * x).sum(axis=1) / np.maximum((x * x).sum(axis=1), 1e-300)
        q = q + np.clip(s, -0.1, 0.1)
        if np.abs(s).max() < 1e-13:
            break
    return q


def _normals(G, u, v):
    P, a, b = G.at(u, v, True)
    n = np.cross(a, b)
    return P, n, np.linalg.norm(n, axis=1)


def _one_way(A, va, B, vb, n):
    u = np.linspace(0.0, 1.0, n)
    P, n1, l1 = _normals(A, u, va)
    q = _foot(B, vb, P)
    over = (q >= -1e-6) & (q <= 1.0 + 1e-6)
    over[-1] = True                                      # the moved corner always counts, against the nearest point that is there
    F, n2, l2 = _normals(B, np.clip(q, 0.0, 1.0), vb)
    ok = over & (l1 > 1e-12 * l1.max()) & (l2 > 1e-12 * l2.max())
    s, c = np.linalg.norm(np.cross(n1, n2), axis=1), np.abs((n1 * n2).sum(axis=1))
    return float(np.linalg.norm(P - F, axis=1)[over].max()), float(np.degrees(np.arctan2(s, c))[ok].max(initial=0.0))


def joint(A, B, n=129):
    """How two neighbours meet along A's side v = 1 and B's side v = 0: (largest gap, largest angle between their normals in degrees), over
    the part that both have, measured from either side."""
    return tuple(max(x) for x in zip(_one_way(A, 1.0, B, 0.0, n), _one_way(B, 0.0, A, 1.0, n)))


def carried(G, X, step):
    """Old parameters -> the parameters of the same place on the new surface (arrays of pairs, both turned)."""
    def f(q):
        q = np.asarray(q, dtype=np.float64).reshape(-1, 2)
        if not len(q):
            return q
        v = np.clip(q[:, 1], 0.0, 1.0)
        s, t, _P, _n = nearest(X, G.at(q[:, 0], q[:, 1]), q[:, 0] / (1.0 + step(v)), q[:, 1], 25)
        s, t = np.where(np.abs(q[:, 0]) < 1e-12, 0.0, s), np.where(np.abs(q[:, 1]) < 1e-12, 0.0, np.where(np.abs(q[:, 1] - 1.0) < 1e-12, 1.0, t))
        return np.stack([s, t], axis=1)
    return f


# --------------------------------------------------------------------------- joints closed

MOST = 7                         # a surface that has to follow its neighbour's side edge is raised up to this degree, then it gets knots


def _again(H, k, p, k2, p2):
    """Control points (rows of H) of the same curves in a larger space: degree p2, knots k2."""
    t = _stations(k2, p2, 4000)
    return np.linalg.lstsq(basis(k2, p2, t), np.tensordot(basis(k, p, t), H, axes=(1, 0)).reshape(len(t), -1), rcond=None)[0].reshape(-1, *H.shape[1:])


def raised_u(G, more=0, knots=()):
    """The same surface with a degree more by `more` and further knots across the edge."""
    ku, du = _raised(G.ku, G.du, more)
    ku = np.sort(np.concatenate([ku, np.asarray(knots, dtype=np.float64)]))
    return Grid(du, G.dv, ku, G.kv, _again(G.H, G.ku, G.du, ku, du))


def raised_v(G, more):
    kv, dv = _raised(G.kv, G.dv, more)
    return Grid(G.du, dv, G.ku, kv, _again(G.H.transpose(1, 0, 2), G.kv, G.dv, kv, dv).transpose(1, 0, 2))


def _flipped(G):
    """v the other way round."""
    return Grid(G.du, G.dv, G.ku, 1.0 - G.kv[::-1], G.H[:, ::-1])


def _side(G, u):
    """The basis of the side line v = 1 with its weights: points = _side(G, u) @ control points."""
    w = basis(G.ku, G.du, u) * G.H[:, -1, 3]
    return w / w.sum(axis=1, keepdims=True)


def _ramp(G, near=False):
    """How much of the side's move each column gets: smoothly from none at the other side to all; the outer two columns at either side go
    together, so that the slopes across the sides stay. near: only in the last quarter (nothing but the side itself where the columns are
    wider than that)."""
    n = G.H.shape[1]
    if n < 4:
        return np.where(np.arange(n) == n - 1, 1.0, 0.0) if near else np.linspace(0.0, 1.0, n)
    g = np.array([G.kv[j + 1:j + G.dv + 1].mean() for j in range(n)])
    g[-1], a = g[-2], 0.75 if near else g[1]
    t = np.clip((g - a) / (g[-2] - a), 0.0, 1.0) if g[-2] > a else np.zeros(n)
    t[-1] = 1.0
    return t * t * (3.0 - 2.0 * t)


def _moved_side(G, D, stays):
    """G with the control points of its side v = 1 moved by D, spread into the surface; stays: the edge u = 0 keeps all but its
    corner there (with narrow columns: but its last quarter, else the surface would get a dent)."""
    c = _ramp(G)
    X = D[:, None] * c[None, :, None]
    if stays:
        X[0] = D[0] * _ramp(G, True)[:, None]
    H = G.H.copy()
    H[..., :3] += X * H[..., 3:]
    return Grid(G.du, G.dv, G.ku, G.kv, H)


def _pinned(B, Y, a, b, w=None):
    """Least squares for rows of control points moves with the first and the last given."""
    out = np.zeros((B.shape[1], 3))
    out[0], out[-1] = a, b
    if len(out) > 2:
        w = np.ones(len(B)) if w is None else w
        out[1:-1] = np.linalg.lstsq(B[:, 1:-1] * w[:, None], (Y - np.outer(B[:, 0], a) - np.outer(B[:, -1], b)) * w[:, None], rcond=None)[0]
    return out


def _onto(F, C, start, a, b, rounds=5):
    """Moves of the control points of F's side v = 1, ends given, that lay it on C's side v = 1 (from C's parameter `start` on), and the
    largest distance left with the place where it is."""
    s = _stations(F.ku, F.du, 160)
    B, P = _side(F, s), F.at(s, 1.0)
    q = _foot(C, 1.0, P)
    m = B.shape[1] - 2
    D = None
    for _ in range(rounds):
        T, x, _y = C.at(np.clip(q, start, 1.0), 1.0, True)
        if D is None:
            D = _pinned(B, T - P, a, b)
        elif m > 0:
            x = x / np.maximum(np.linalg.norm(x, axis=1), 1e-300)[:, None]
            M = np.eye(3)[None] - 0.97 * x[:, :, None] * x[:, None, :]            # (along the line it may slide)
            R = np.einsum('scd,sd->sc', M, T - P - np.outer(B[:, 0], a) - np.outer(B[:, -1], b))
            J = (M[:, :, None, :] * B[:, None, 1:-1, None]).reshape(3 * len(s), 3 * m)
            D[1:-1] = np.linalg.solve(J.T @ J, J.T @ R.ravel()).reshape(m, 3)
        q = _foot(C, 1.0, P + B @ D, q, 4)
    ks = np.unique(np.clip(F.ku, 0.0, 1.0))
    t = np.unique(np.concatenate([np.linspace(x, y, max(9, 161 // len(ks))) for x, y in zip(ks[:-1], ks[1:])]))
    X = F.at(t, 1.0) + _side(F, t) @ D
    far = np.linalg.norm(X - C.at(np.clip(_foot(C, 1.0, X), start, 1.0), 1.0), axis=1)
    return D, float(far.max()), float(t[np.argmax(far)])


def _follow(F, C, start, pins, tol, stays, most=60):
    """F with its side v = 1 on C's, in the fewest degrees and knots that do it: as it is, a higher degree, C's knots too, more knots.
    (F, distance left). most: control points across the edge it may have."""
    a, b = (q - p for p, q in zip(F.H[[0, -1], -1, :3] / F.H[[0, -1], -1, 3:], pins))
    best = None

    def tried(X):
        nonlocal best
        D, far, where = _onto(X, C, start, a, b)
        if best is None or far < 0.9 * best[1]:
            best = _moved_side(X, D, stays), far
        return far <= tol, where
    top, spans = max(MOST, F.du), len(np.unique(F.ku)) - 1
    for du in range(F.du, top + 1):
        if du > F.du and F.H.shape[0] + (du - F.du) * spans > most:
            break
        if tried(raised_u(F, du - F.du) if du > F.du else F)[0]:
            return best
    inner = C.ku[C.du + 1:-C.du - 1]
    inner = np.unique(inner[(inner > start) & (inner < 1.0)])
    if len(inner):
        k = np.clip(_foot(F, 1.0, C.at(inner, 1.0)), 0.0, 1.0)
        k = k[np.abs(k[:, None] - F.ku[None]).min(axis=1) > 1e-3]
    for du in range(F.du, top + 1) if len(inner) and len(k) else ():
        X = raised_u(F, du - F.du, k)
        if X.H.shape[0] > most:
            break
        if tried(X)[0]:
            return best
    X = raised_u(F, top - F.du)
    while X.H.shape[0] <= most:                                # a knot in the middle of the span where it is worst
        ok, where = tried(X)
        if ok:
            break
        ks = np.unique(X.ku)
        i = int(np.clip(np.searchsorted(ks, where, side='right') - 1, 0, len(ks) - 2))
        X = raised_u(X, 0, [(ks[i] + ks[i + 1]) / 2.0])
    return best


def _meet(A, B, pins, tol, stays, most):
    """A's side moved half way to B's, B's laid on that."""
    s = _stations(A.ku, A.du, 160)
    P = A.at(s, 1.0)
    D = (B.at(np.clip(_foot(B, 1.0, P), 0.0, 1.0), 1.0) - P) / 2.0
    a, b = (q - p for p, q in zip(A.H[[0, -1], -1, :3] / A.H[[0, -1], -1, 3:], pins))
    D += np.outer(1.0 - s, a - D[0]) + np.outer(s, b - D[-1])
    A = _moved_side(A, _pinned(_side(A, s), D, a, b), stays[0])
    return A, *_follow(B, A, 0.0, pins, tol, stays[1], most - A.H.shape[0])


def close(A, B, tol, start=None, pins=None, stays=(True, True)):
    """A's side v = 1 and B's side v = 1 (both turned so) laid on one line: (A, B, distance left). One of them moves half way as it is, the
    other one onto it with the degrees and knots that takes; of the two ways the lighter one. start: None, or the parameter on A where B's
    shorter side begins: then A stays. pins: where the corners go (at u = 0, at u = 1). stays: whose edge u = 0 is not to change."""
    if start is not None:
        end = A.H[-1, -1, :3] / A.H[-1, -1, 3]
        return A, *_follow(B, A, start, (A.at(start, 1.0)[0], end), tol, stays[1])
    before = A.H.shape[0] + B.H.shape[0]
    swap = (len(np.unique(B.ku)), B.du) < (len(np.unique(A.ku)), A.du)
    best = None
    for way in (swap, not swap):
        most = max(before, best[0][1] - 1 if best is not None and best[0][0] <= tol else before + 40)
        x = _meet(B, A, pins, tol, stays[::-1], most) if way else _meet(A, B, pins, tol, stays, most)
        x = (x[1], x[0], x[2]) if way else x
        cost = (max(x[2], tol), x[0].H.shape[0] + x[1].H.shape[0])
        if best is None or cost < best[0]:
            best = cost, x
        if cost == (tol, before):
            break
    return best[1]


def _turn_to(G, s, n, stays):
    """G with the control points next to the side v = 1 moved so that its surface there (at the parameters s) is square to n."""
    P, _x, y = G.at(s, 1.0, True)
    N = basis(G.ku, G.du, s)
    W = N @ G.H[:, -1, 3]
    B = N * G.H[:, -2, 3] / W[:, None]
    want = ((y * n).sum(axis=1) * (1.0 - G.kv[-G.dv - 2]) / G.dv)[:, None] * n
    E = np.zeros((G.H.shape[0], 3))
    first = 1 if stays else 0
    E[first:] = np.linalg.lstsq(B[:, first:], want, rcond=None)[0]
    H = G.H.copy()
    H[:, -2, :3] += E * H[:, -2, 3:]
    return Grid(G.du, G.dv, G.ku, G.kv, H)


def soften(A, B, bend, stays=(True, True), columns=(3, 3), rounds=3):
    """The angle between A and B along their common side v = 1 (both turned so) taken back to at most `bend` degrees where it is more, by half
    of it on either surface. columns: how many each needs along v, so that nothing changes at its other side."""
    A, B = (raised_v(G, c - G.H.shape[1]) if G.H.shape[1] < c else G for G, c in zip((A, B), columns))
    for _ in range(rounds):
        new = []
        for F, C, keep in ((A, B, stays[0]), (B, A, stays[1])):
            s = _stations(F.ku, F.du, 160)
            P, n, l = _normals(F, s, 1.0)
            _q, m, o = _normals(C, np.clip(_foot(C, 1.0, P), 0.0, 1.0), 1.0)
            n, m = n / np.maximum(l, 1e-300)[:, None], m / np.maximum(o, 1e-300)[:, None]
            m = np.where((n * m).sum(axis=1)[:, None] < 0, -m, m)
            now = np.degrees(np.arcsin(np.clip(np.linalg.norm(np.cross(n, m), axis=1), 0.0, 1.0)))
            f = np.clip(1.0 - bend / np.maximum(now, 1e-12), 0.0, 1.0)[:, None]
            n = n + f / 2.0 * (m - n)
            new.append(_turn_to(F, s, n / np.linalg.norm(n, axis=1)[:, None], keep))
        A, B = new
    return A, B


def corner(edge, flip, u, v):
    """Which corner of the surface (0 / 1 along its U, its V) lies at the turned corner (u, v)."""
    u, v = 1 - u if edge[1] == "0" else u, 1 - v if flip else v
    return (v, u) if edge[0] == "V" else (u, v)


def connect(shapes, joints, tol, widest, bends=None):
    """The side edges of neighbours laid on one line, their corners on one point. shapes: {name: surface tuple}; joints: [(name, edge, flip,
    other name, edge, flip, (is the opposite edge of the first to stay, of the second))], the first one's side v = 1 of its `turned`
    against the second one's v = 0; widest: gaps over this stay. Returns ({name: new tuple}, {number of a joint left open: its gap}, {number of
    a joint that closes only so far: what is left}). bends: the angles in degrees the joints had; one that has grown by over 0.05 is taken
    back to that."""
    left, new, short = {}, dict(shapes), {}

    def pair(j):
        a, ea, fa, b, eb, fb, _s = joints[j]
        return turned(new[a], ea, fa), turned(new[b], eb, not fb)            # (both with the joint at v = 1)
    found = {}
    for j, (a, ea, fa, b, eb, fb, _s) in enumerate(joints):
        A, B = pair(j)
        P, Q = A.at([0.0, 1.0], 1.0), B.at([0.0, 1.0], 1.0)
        L = float(np.linalg.norm(np.diff(A.at(np.linspace(0.0, 1.0, 33), 1.0), axis=0), axis=1).sum())
        gap = max(_one_way(A, 1.0, B, 1.0, 65)[0], _one_way(B, 1.0, A, 1.0, 65)[0])
        if gap > min(widest, 0.02 * L):
            left[j] = gap
            continue
        ends = float(np.linalg.norm(P[0] - Q[0]))
        start = None
        if ends > max(3.0 * gap, 2e-3 * L):              # one side is shorter: which one's far corner lies on the other's line?
            x, y = _foot(B, 1.0, P[:1])[0], _foot(A, 1.0, Q[:1])[0]
            start = (True, x) if x > y else (False, y)   # (is the first the shorter one, where it begins on the other)
        found[j] = start
    # one point for the corners that meet
    group = {}

    def root(c):
        while group.setdefault(c, c) != c:
            c = group[c]
        return c
    lead = set()
    for j, start in found.items():
        a, ea, fa, b, eb, fb, _s = joints[j]
        for u in (0, 1):
            x, y = (a, *corner(ea, fa, u, 1)), (b, *corner(eb, fb, u, 0))
            if start is None or u == 1:
                group[root(y)] = root(x)
            if start is not None and u == 1:
                lead.add(y if start[0] else x)
    where = {}
    for c in list(group):
        S = shapes[c[0]]
        p = np.array(S[6][(S[4] - 1) * c[1] * S[5] + (S[5] - 1) * c[2]], dtype=np.float64)
        where.setdefault(root(c), []).append((c in lead, p))
    where = {r: np.mean([p for x, p in ps if x or not any(q[0] for q in ps)], axis=0) for r, ps in where.items()}
    for j, start in sorted(found.items(), key=lambda x: x[1] is None):       # (where one stays first)
        a, ea, fa, b, eb, fb, stays = joints[j]
        A, B = pair(j)
        if start is None:
            pins = [where[root((a, *corner(ea, fa, u, 1)))] for u in (0, 1)]
            if np.abs(np.array(pins) - A.at([0.0, 1.0], 1.0)).max() < 1e-3 * tol and max(_one_way(A, 1.0, B, 1.0, 65)[0], _one_way(B, 1.0, A, 1.0, 65)[0]) < 1e-3 * tol:
                continue
            A, B, far = close(A, B, tol, None, pins, stays)
        elif start[0]:
            B, A, far = close(B, A, tol, start[1], None, stays[::-1])
        else:
            A, B, far = close(A, B, tol, start[1], None, stays)
        new[a], new[b] = turned_back(A, new[a], ea, fa, True), turned_back(B, new[b], eb, not fb, True)
        if far > 2.0 * tol:
            short[j] = far
    sides = [(n, *corner(e, f, 0.5, v)) for j in found for n, e, f, v in ((*joints[j][:3], 1), (*joints[j][3:6], 0))]
    for j in found if bends is not None else ():
        a, ea, fa, b, eb, fb, stays = joints[j]
        A, B = pair(j)
        was = max(_one_way(A, 1.0, B, 1.0, 65)[1], _one_way(B, 1.0, A, 1.0, 65)[1])
        if was <= bends[j] + 0.05 or was > 10.0:
            continue
        need = [4 if (n, *corner(e, f, 0.5, v)) in sides else 3 for n, e, f, v in ((a, ea, fa, 0), (b, eb, fb, 1))]
        A, B = soften(A, B, bends[j], stays, need)
        if max(_one_way(A, 1.0, B, 1.0, 65)[1], _one_way(B, 1.0, A, 1.0, 65)[1]) < 0.9 * was:
            new[a], new[b] = turned_back(A, new[a], ea, fa, True), turned_back(B, new[b], eb, not fb, True)
    return new, left, short
