# SPDX-License-Identifier: GPL-3.0-or-later
"""Edges of trimmed surfaces as inputs of the surface tools (Alias: a trim edge is picked like any other edge).

A trimmed surface's edges are the stretches of its trim loops between corners (curveedit.trim_edges: the rule Duplicate
Curve has). A natural edge that is left whole keeps its name ("U0" ...); every other stretch is named by where it lies,
"T" and five points of it in the surface's normalized (u, v): it is found again by position when the loops change, and a
surface that is moved or reshaped keeps it.

The tools take a side as (SurfT, natural edge). `master` gives a trim edge that form:
- a stretch along an isoparm (also the part that is left of a natural edge): the surface cut there, exact;
- any other: a ribbon along it, degree 3 across, whose rows are the surface's own derivatives into the part that is kept,
  up to the third, so it has the surface's tangent planes, curvature and its change along the edge (G3 contact). It is
  fitted along the edge, degree 5 (Alias' U Degree of Freeform Blend), with the fewest spans within the scene's
  construction tolerances.
"""

import json
import math

import bpy
import numpy as np

NATURAL = ("U0", "U1", "V0", "V1")
ON_LINE = 1e-7              # of the domain: a stretch this near one parameter value is an isoparm
LOST = 0.2                  # of the domain: a stored edge with no edge this near it is gone
CURV_MOST = 0.002           # ... of the curvature at most this, however wide the tolerance (Square tests its boundaries to 0.5 %)
ANGLE_SHARE = 0.25          # the ribbon's own errors take this part of the tangent and the curvature tolerance
MOST_SPANS = 128


def is_trim(edge):
    return edge[:1] == "T"


def is_iso(edge):
    """An isoparm picked like an edge ("ISO", the constant direction, its place, a place along it: xsections.isoparm_path)."""
    return edge[:4] == "ISO "


def label(edge):
    """The edge's name in messages."""
    if is_iso(edge):
        return "isoparm"
    return "trim edge" if is_trim(edge) else edge


def _domain(S):
    du, dv, ku, kv = S[:4]
    return (ku[du], ku[-du - 1]), (kv[dv], kv[-dv - 1])


# --------------------------------------------------------------------------- the loops' stretches

def _clean(sc, S, loop):
    """The loop open (its first point not repeated), without points on top of each other (a cut leaves such pairs, and their
    direction is noise: false corners). Of such a pair the domain's corner stays."""
    return _clean_at(sc, S, loop)[0]


def _clean_at(sc, S, loop):
    """(`_clean`'s loop, {a point of it: the (u, v) by which the loop comes in there, the one by which it goes on}): the points
    where the loop runs along a side of the surface that is closed to a point. That run has no length, but its two ends are
    different places in (u, v)."""
    uv = [(float(q[0]), float(q[1])) for q in loop]
    if len(uv) > 2 and np.allclose(uv[0], uv[-1]):
        uv = uv[:-1]
    if len(uv) < 2:
        return uv, {}
    P = np.array(sc.surface_eval(S, uv)[0])
    tol = 1e-6 * float(np.linalg.norm(np.ptp(P, axis=0)))
    keep, runs = [], []                         # the point that stays of each run of points on top of each other; the run's ends
    for i in range(len(uv)):
        if keep and np.linalg.norm(P[i] - P[keep[-1]]) <= tol:
            if _corner(S, uv[i]):
                keep[-1] = i
            runs[-1][1] = i
            continue
        keep.append(i)
        runs.append([i, i])
    if len(keep) > 2 and np.linalg.norm(P[keep[-1]] - P[keep[0]]) <= tol:
        i = 0 if _corner(S, uv[keep[-1]]) else -1
        run = [runs[-1][0], runs[0][1]]
        keep.pop(i)
        runs.pop(i)
        runs[-1 if i == 0 else 0] = run
    size = [b - a for a, b in _domain(S)]
    tips = {uv[i]: (uv[a], uv[b]) for i, (a, b) in zip(keep, runs)
            if max(abs(x - y) / w for x, y, w in zip(uv[a], uv[b], size)) > 1e-3}
    return [uv[i] for i in keep], tips


def _corner(S, q):
    """Whether q is a corner of the domain (two natural edges meet there, also where the surface is smooth round it)."""
    return all(min(abs(x - a), abs(x - b)) <= ON_LINE * (b - a) for x, (a, b) in zip(q, _domain(S)))


def _line_of(S, uv):
    """(0 / 1, value) when the stretch runs along u = value / v = value, else None."""
    A = np.asarray(uv, dtype=np.float64)
    for d, (a, b) in enumerate(_domain(S)):
        if np.ptp(A[:, d]) <= ON_LINE * (b - a):
            x = float(np.median(A[:, d]))
            return d, (a if abs(x - a) <= ON_LINE * (b - a) else b if abs(x - b) <= ON_LINE * (b - a) else x)
    return None


def _natural_of(S, uv):
    """"U0" ... when the stretch is a whole natural edge."""
    ln = _line_of(S, uv)
    if ln is None or ln[1] not in _domain(S)[ln[0]]:
        return None
    (a, b), o = _domain(S)[1 - ln[0]], [uv[0][1 - ln[0]], uv[-1][1 - ln[0]]]
    if min(o) - a > ON_LINE * (b - a) or b - max(o) > ON_LINE * (b - a):
        return None
    return "UV"[ln[0]] + ("0" if ln[1] == _domain(S)[ln[0]][0] else "1")


def _normalized(S, uv):
    (u0, u1), (v0, v1) = _domain(S)
    return (np.asarray(uv, dtype=np.float64) - (u0, v0)) / (u1 - u0, v1 - v0)


def _marks(S, uv, n=5):
    """n points evenly along the stretch in the normalized (u, v)."""
    A = _normalized(S, uv)
    acc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=1))])
    t = np.linspace(0.0, acc[-1], n)
    return np.stack([np.interp(t, acc, A[:, 0]), np.interp(t, acc, A[:, 1])], axis=1)


def name_of(S, uv):
    e = _natural_of(S, uv)
    return e or "T" + ";".join(f"{a:.6f},{b:.6f}" for a, b in _marks(S, uv))


def _stored_marks(edge):
    return np.array([[float(x) for x in p.split(",")] for p in edge[1:].split(";")])


def loops_of(ob):
    from .importing import TRIM_KEY
    if TRIM_KEY not in ob:
        return []
    try:
        return [[(float(q[0]), float(q[1])) for q in lp] for lp in json.loads(ob[TRIM_KEY])["loops"]]
    except (ValueError, KeyError):
        return []


_cache = {}                 # surface name: (what it was made from, its stretches [(edge name, uv polyline)], those that only
#                             histories before 2026-12-27 hold)


def stretches(ob, S=None):
    """The edges of a surface with its trims: [(edge name, uv polyline of the loop)]; () without trims."""
    from . import is_surface, surface_tuple
    from .importing import TRIM_KEY
    if not is_surface(ob) or TRIM_KEY not in ob:
        return []
    if S is None:
        S = surface_tuple(ob, world=True)
    key = (hash(ob[TRIM_KEY]), hash(tuple(map(tuple, S[6]))), hash(tuple(S[2])), hash(tuple(S[3])))
    if _cache.get(ob.name, (None,))[0] == key:
        return _cache[ob.name][1]
    out, old = split(S, loops_of(ob))
    if len(_cache) > 64:
        _cache.clear()
    _cache[ob.name] = (key, out, [q for q in old if q[0] not in [e for e, _uv in out]])
    return out


def split(S, loops):
    """(the loops cut at their corners: [(edge name, uv polyline)], the names from before for edges that end in a point)."""
    from . import sc
    from .curveedit import trim_edges
    out, old = [], []
    for lp in loops:
        uv, tips = _clean_at(sc, S, lp)
        if len(uv) < 3:
            continue
        segs = trim_edges(sc, S, uv, also=lambda q: _corner(S, q))
        if tips:                                # an edge ends in the point at its own (u, v) there, not at the other edge's
            old += [(name_of(S, seg), seg) for seg in segs]
            segs = [[tips.get(seg[0], (0, seg[0]))[1], *seg[1:-1], tips.get(seg[-1], (seg[-1],))[0]]
                    for seg in trim_edges(sc, S, uv, also=lambda q: q in tips or _corner(S, q))]
        out += segs
    P, at = np.array(sc.surface_eval(S, [q for seg in out for q in seg])[0]).reshape(-1, 3), np.cumsum([0] + [len(seg) for seg in out])
    return [(name_of(S, seg), seg) for seg, i, j in zip(out, at, at[1:]) if np.linalg.norm(np.diff(P[i:j], axis=0), axis=1).sum() > 0.0], old


def edges_of(ob, S=None):
    """The names of the edges that can be picked: the four natural ones, or what the trims leave."""
    from .importing import TRIM_KEY
    if TRIM_KEY not in ob:
        return list(NATURAL)
    return [e for e, _uv in stretches(ob, S)]


def _far(P, Q):
    """Mean distance of the points P from the polyline Q."""
    a, ab = Q[:-1], np.diff(Q, axis=0)
    L = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300)
    t = np.clip(np.einsum("nij,ij->ni", P[:, None] - a[None], ab) / L, 0.0, 1.0)
    return float(np.linalg.norm(a[None] + ab[None] * t[..., None] - P[:, None], axis=2).min(axis=1).mean())


def find(ob, edge, S=None):
    """The stored trim edge on the surface as it is trimmed now: (edge name, uv polyline running as the stored one), the
    nearest stretch by position; a stretch of a natural edge may be the whole edge again (untrimmed)."""
    from . import surface_tuple
    if S is None:
        S = surface_tuple(ob, world=True)
    M = _stored_marks(edge)
    cand = stretches(ob, S)
    if not cand:                                # untrimmed: the natural edges
        (u0, u1), (v0, v1) = _domain(S)
        cand = [("U0", [(u0, v0), (u0, v1)]), ("U1", [(u1, v0), (u1, v1)]), ("V0", [(u0, v0), (u1, v0)]),
                ("V1", [(u0, v1), (u1, v1)])]
    old = _cache[ob.name][2] if ob.name in _cache and cand is _cache[ob.name][1] else []
    best = None
    for e, uv in cand + old:
        Q = _marks(S, uv, 33)
        d = max(_far(M, _normalized(S, uv)), _far(Q[::8], M))
        if old and d <= LOST:                   # (the two differ in where they end in the point: an older history keeps its edge)
            d += LOST * min(1.0, *(max(np.linalg.norm(M[0] - a), np.linalg.norm(M[-1] - b)) for a, b in ((Q[0], Q[-1]), (Q[-1], Q[0]))))
        if best is None or d < best[0]:
            best = (d, e, uv, Q)
    if best[0] > LOST * (2.0 if old else 1.0):
        raise ValueError(f"the trim edge of {ob.name} is no longer there")
    _d, e, uv, Q = best
    if _closed(uv):                             # the same sense of turning
        turn = [float(np.sum(X[:-1, 0] * X[1:, 1] - X[1:, 0] * X[:-1, 1])) for X in (M, Q)]
        back = turn[0] * turn[1] < 0.0
    else:
        back = np.linalg.norm(Q[0] - M[0]) + np.linalg.norm(Q[-1] - M[-1]) > np.linalg.norm(Q[0] - M[-1]) + np.linalg.norm(Q[-1] - M[0])
    return e, list(uv)[::-1] if back else list(uv)


def _closed(uv):
    return len(uv) > 2 and np.allclose(uv[0], uv[-1])


# --------------------------------------------------------------------------- along a stretch

def _smooth(S, uv, n):
    """About n points along the stretch and their derivative in the running parameter: (uv, duv). Through the loop's points a
    smooth curve (the loops are polylines of the trim curves: their chords would show in the tangents); a segment much
    longer than its neighbours is a straight line of the trim and stays one."""
    from . import sc
    A = np.asarray(uv, dtype=np.float64)
    closed = _closed(uv)
    P = np.array(sc.surface_eval(S, [tuple(q) for q in A])[0])
    h = np.linalg.norm(np.diff(P, axis=0), axis=1)
    ok = np.concatenate([[True], h > 0.0])
    A, h = A[ok], h[h > 0.0]
    d = np.diff(A, axis=0) / h[:, None]         # per length in space
    m = len(h)
    T = np.zeros_like(A)
    for i in range(m + 1):
        a, b = i - 1, i
        if closed:
            a, b = (i - 1) % m, i % m
        if a < 0 or b >= m:
            continue
        if h[a] > 4.0 * h[b]:
            T[i] = d[a]
        elif h[b] > 4.0 * h[a]:
            T[i] = d[b]
        else:
            T[i] = (d[a] * h[b] + d[b] * h[a]) / (h[a] + h[b])
    if not closed:                              # the ends: the circle's (parabola's) tangent there
        T[0] = 2.0 * d[0] - T[1] if m > 1 and h[1] <= 4.0 * h[0] <= 16.0 * h[1] else d[0]
        T[-1] = 2.0 * d[-1] - T[-2] if m > 1 and h[-2] <= 4.0 * h[-1] <= 16.0 * h[-2] else d[-1]
    cuts = np.maximum(1, np.ceil(n * h / h.sum()).astype(int))
    X, D, s = [], [], []
    acc = np.concatenate([[0.0], np.cumsum(h)])
    for i in range(m):
        t = np.arange(cuts[i] + (i == m - 1)) / cuts[i]
        t2, t3 = t * t, t * t * t
        X.append(np.outer(2 * t3 - 3 * t2 + 1, A[i]) + np.outer(t3 - 2 * t2 + t, T[i] * h[i])
                 + np.outer(3 * t2 - 2 * t3, A[i + 1]) + np.outer(t3 - t2, T[i + 1] * h[i]))
        D.append((np.outer(6 * t2 - 6 * t, A[i]) + np.outer(3 * t2 - 4 * t + 1, T[i] * h[i])
                  + np.outer(6 * t - 6 * t2, A[i + 1]) + np.outer(3 * t2 - 2 * t, T[i + 1] * h[i])) / h[i])
        s.append(acc[i] + t * h[i])
    X = np.concatenate(X)
    (u0, u1), (v0, v1) = _domain(S)
    X = np.clip(X, (u0, v0), (u1, v1))
    return X, np.concatenate(D)


def _kept_side(S, loops, uv, at):
    """+1 when the part that is kept lies to the left of the stretch in (u, v), -1 to the right; at: the index of a point in
    the middle of it."""
    from .surfedit import _inside
    A = _normalized(S, uv)
    L = [_normalized(S, lp) for lp in loops]
    i = min(max(at, 1), len(A) - 2) if len(A) > 2 else 0
    d = A[min(i + 1, len(A) - 1)] - A[max(i - 1, 0)]
    p = A[i] if len(A) > 2 else 0.5 * (A[0] + A[1])
    nrm = np.array([-d[1], d[0]]) / max(float(np.linalg.norm(d)), 1e-300)
    for step in (1e-5, 1e-4, 1e-3, 1e-2):
        inside = [sum(_inside(tuple(p + sg * step * nrm), lp) for lp in L) % 2 == 1 for sg in (1.0, -1.0)]
        if inside[0] != inside[1]:
            return 1.0 if inside[0] else -1.0
    return 1.0


# --------------------------------------------------------------------------- the ribbon

def _along_fit(rows, s, deg, spans, closed):
    """The rows (k x n x 3, at the parameters s in 0..1) as splines of one degree and uniform spans, least squares, the ends
    kept; closed: the two ends meet with equal first (and second) derivatives. Returns (knots, CVs k x m x 3)."""
    kn = [0.0] * (deg + 1) + [i / spans for i in range(1, spans)] + [1.0] * (deg + 1)
    m = deg + spans
    B = _basis(np.array(kn), deg, s)
    C = [np.eye(m)[0], np.eye(m)[-1]]           # constraints: rows C X = R
    R = [rows[:, 0], rows[:, -1]]
    if closed and spans > 1:
        D1 = np.zeros(m)                        # C'(0) = C'(1) with uniform spans: P1 - P0 = Pm - Pm-1
        D1[[1, 0, -1, -2]] += (1.0, -1.0, -1.0, 1.0)
        C.append(D1)
        if deg > 2 and spans > 2:               # second derivatives: P2 - P1 runs over two spans, P1 - P0 over one
            D2 = np.zeros(m)
            D2[[0, 1, 2]] += (1.0, -1.5, 0.5)
            D2[[-1, -2, -3]] -= (1.0, -1.5, 0.5)
            C.append(D2)
        R += [np.zeros_like(rows[:, 0])] * (len(C) - 2)
    C = np.array(C)
    q = len(C)
    K = np.zeros((m + q, m + q))
    K[:m, :m] = B.T @ B
    K[:m, m:], K[m:, :m] = C.T, C
    rhs = np.concatenate([np.einsum("nm,knd->mkd", B, rows), np.array(R)], axis=0)
    X = np.linalg.lstsq(K, rhs.reshape(m + q, -1), rcond=None)[0][:m]
    return kn, X.reshape(m, len(rows), 3).transpose(1, 0, 2), B


def _basis(kn, deg, s):
    """curveedit.basis_matrix for all parameters at once (clamped knots, no repeated inner ones)."""
    last = len(kn) - deg - 2
    i = np.clip(np.searchsorted(kn, s, side="right") - 1, deg, last)
    N = np.zeros((len(s), len(kn) - 1))
    N[np.arange(len(s)), i] = 1.0
    for q in range(1, deg + 1):
        a, b = kn[q:-1] - kn[:-q - 1], kn[q + 1:] - kn[1:-q]
        left_ = np.where(a > 0, (s[:, None] - kn[None, :-q - 1]) / np.where(a > 0, a, 1.0), 0.0)
        right = np.where(b > 0, (kn[None, q + 1:] - s[:, None]) / np.where(b > 0, b, 1.0), 0.0)
        N = left_ * N[:, :-1] + right * N[:, 1:]
    return N


def _moved(rows, s, deg, spans, closed, steps=4, at=None):
    """_along_fit with the parameters moved to the fitted edge's closest points (the first row is the edge): fewer spans for
    the same distance. Returns (knots, CVs, the rows at the points, the edge's derivative there, the distances)."""
    for step in range(steps + 1):
        kn, X, B = _along_fit(rows, s, deg, spans, closed)
        k = np.array(kn)
        Q = np.einsum("nm,kmd->knd", B, X)
        dC = (X[0][1:] - X[0][:-1]) * (deg / (k[deg + 1:-1] - k[1:-deg - 1]))[:, None]
        D = _basis(k[1:-1], deg - 1, s) @ dC
        if at is not None:
            at[:] = [s]                         # (the parameters used)
        if step == steps:
            break
        t = s + np.einsum("ij,ij->i", rows[0] - Q[0], D) / np.maximum(np.einsum("ij,ij->i", D, D), 1e-300)
        t[0], t[-1] = 0.0, 1.0
        if np.diff(t).min() <= 0.0:
            break
        s = t
    return kn, X, Q, D, np.linalg.norm(Q[0] - rows[0], axis=1)


def _fewest(fit, least, cap):
    """fit(spans) -> (error as a part of what is allowed, ...) with the fewest spans whose error is at most 1: doubling, then
    halving; the closest when none is."""
    lo, m, best = least - 1, least, None
    while True:
        r = fit(min(m, cap))
        if best is None or r[0] < best[0] or r[0] <= 1.0:
            best, hi = r, min(m, cap)
        if r[0] <= 1.0 or m >= cap:
            break
        lo, m = m, 2 * m
    a = lo + 1
    while best[0] <= 1.0 and a < hi:
        mid = (a + hi) // 2
        r = fit(mid)
        if r[0] <= 1.0:
            best, hi = r, mid
        else:
            a = mid + 1
    return best


def _tolerances():
    sc_ = bpy.context.scene
    return (max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9), float(getattr(sc_, "surfcore_tol_angle", 0.1)),
            float(getattr(sc_, "surfcore_tol_curv", 0.5)) / 100.0)


def _in_points(S, X):
    """The ends of a stretch (points X in (u, v)) that lie in a side of S closed to a point: [(index, the next one's)]. Only where
    the surface has one normal in the point (a dome); a cone's tip has another one from each side."""
    from . import sc
    from .pointedge import tips_of
    out, dom = [], _domain(S)
    for e, _p in tips_of(S):
        d = "UV".index(e[0])
        (a, b), (c, f) = dom[d], dom[1 - d]
        x, w = (b, -1.0) if e[1] == "1" else (a, 1.0)
        line = [(x + w * 1e-4 * (b - a), c + (f - c) * t) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
        N = np.array([np.cross(D[1][0], D[0][1]) for D in (sc.surface_derivs(S, *(q if d == 0 else q[::-1]), 1) for q in line)])
        n = np.linalg.norm(N, axis=1)
        if not n.min() > 1e-9 * n.max():
            continue
        N /= n[:, None]
        if np.degrees(np.arccos(np.clip(N @ N.T, -1.0, 1.0))).max() <= 0.5:
            out += [(i, j) for i, j in ((0, 1), (len(X) - 1, len(X) - 2)) if abs(X[i][d] - x) <= ON_LINE * (b - a)]
    return out


def _rows(S, uv, loops, n=240, lean=None, turning=False):
    """What the surface does along the stretch: (parameters by length 0..1, points, unit normals, first three derivatives
    into the kept part (unit length steps), the edge's unit tangents, largest turning of the edge in the surface). lean: the
    rows' directions at the two ends (`leaning`), running from one to the other in between; None: square to the edge. turning: see `side`."""
    from . import sc
    X, D = _smooth(S, uv, n)
    side = _kept_side(S, loops, X, len(X) // 2)
    ends = [] if _closed(uv) else _in_points(S, X)
    tips = [sc.surface_eval(S, [tuple(map(float, X[i]))])[0][0] for i, _j in ends]
    for i, j in ends:                           # in the point itself nothing has a direction: just beside it on the edge
        X[i] = X[i] + 0.02 * (X[j] - X[i])
    der = np.array([[[d[i][j] if j < len(d[i]) else (0.0, 0.0, 0.0) for j in range(4)] for i in range(4)]
                    for d in (sc.surface_derivs(S, float(a), float(b), 3) for a, b in X)])
    P, Su, Sv = der[:, 0, 0], der[:, 1, 0], der[:, 0, 1]
    N = np.cross(Su, Sv)
    nn = np.linalg.norm(N, axis=1)
    if nn.min() <= 1e-12 * max(nn.max(), 1e-300):
        raise ValueError("the trim edge runs through a point where the surface has no normal")
    N /= nn[:, None]
    for (i, _j), p in zip(ends, tips):
        P[i] = p
    T = Su * D[:, :1] + Sv * D[:, 1:]
    T /= np.linalg.norm(T, axis=1)[:, None]
    In = side * np.cross(N, T)                  # square to the edge, into the kept part
    E, F, G = (np.einsum("ij,ij->i", a, b) for a, b in ((Su, Su), (Su, Sv), (Sv, Sv)))
    det = E * G - F * F

    def in_uv(X):
        """The tangent vectors X in (u, v)."""
        a, b = np.einsum("ij,ij->i", X, Su), np.einsum("ij,ij->i", X, Sv)
        return ((a * G - b * F) / det)[:, None], ((b * E - a * F) / det)[:, None]
    # along the curve of the surface that leaves the edge square to it and bends only along the normal: nothing of the surface's
    # parameters is left in the rows (they jump at the knots of an arc cylinder, where the surface itself is smooth)
    ds = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(ds)])
    D1, D2 = In, np.zeros_like(In)
    if lean is not None:
        D1, D2 = _leant(lean, P, N, In, T, s / s[-1]) if len(lean[0]) == 3 else \
            ((_turning_borders(lean, In, T, s / s[-1]) if turning else _along_borders(lean, N, In, s / s[-1])), D2)
    wu, wv = in_uv(D1)
    c2 = wu ** 2 * der[:, 2, 0] + 2 * wu * wv * der[:, 1, 1] + wv ** 2 * der[:, 0, 2]
    c3 = wu ** 3 * der[:, 3, 0] + 3 * wu ** 2 * wv * der[:, 2, 1] + 3 * wu * wv ** 2 * der[:, 1, 2] + wv ** 3 * der[:, 0, 3]
    xu, xv = in_uv(D2 - c2)                     # (the tangential part of the second derivative: D2)
    c3 = c3 + 3 * (wu * xu * der[:, 2, 0] + (wu * xv + wv * xu) * der[:, 1, 1] + wv * xv * der[:, 0, 2])
    c2, c3 = (N * np.einsum("ij,ij->i", c, N)[:, None] for c in (c2, c3))
    c2 = c2 + D2
    for i, _j in ends:                          # the third derivative has no limit in the point: let out towards it
        c3 = c3 * np.minimum(1.0, 10.0 * np.abs(s - s[i]) / s[-1])[:, None] ** 2
    turn = np.abs(np.einsum("ij,ij->i", np.diff(T, axis=0), 0.5 * (In[1:] + In[:-1]))) / np.maximum(ds, 1e-300)
    return s, P, N, D1, c2, c3, T, float(np.percentile(turn, 98)) if len(turn) else 0.0


def leaning(R, redge):
    """What `side` needs to give a trim edge rows that go on as the surface R (which starts on it with its natural edge redge)
    does at its two corners there: [(corner, first, second derivative across)]. A ribbon square to the edge would pull R's
    neighbouring edges off their boundaries when R is aligned to it."""
    from . import sc
    (u0, u1), (v0, v1) = _domain(R)
    out = []
    for f in (0, 1):
        uv = (u0 if redge[1] == "0" else u1, (v0, v1)[f]) if redge[0] == "U" else ((u0, u1)[f], v0 if redge[1] == "0" else v1)
        D = sc.surface_derivs(R, *map(float, uv), 2)
        sg, w = (1.0 if redge[1] == "0" else -1.0), (u1 - u0 if redge[0] == "U" else v1 - v0)
        d1, d2 = (D[1][0], D[2][0]) if redge[0] == "U" else (D[0][1], D[0][2])
        out.append([list(D[0][0]), [-sg * w * x for x in d1], [w * w * x for x in d2]])       # (the ribbon runs the other way)
    return out


def _leant(lean, P, N, In, T, s):
    """The rows' first derivative and the tangential part of the second along the edge: those of `lean` at the ends, in the
    frame across / along the edge even in between. An end whose direction hardly crosses the edge stays square to it."""
    ends = [np.array(x) for x in lean]
    if np.linalg.norm(ends[0][0] - P[0]) + np.linalg.norm(ends[1][0] - P[-1]) > np.linalg.norm(ends[0][0] - P[-1]) + np.linalg.norm(ends[1][0] - P[0]):
        ends = ends[::-1]
    comp = []
    for (_p, d1, d2), i in zip(ends, (0, -1)):
        a = [float(d1 @ In[i]), float(d1 @ T[i])]
        size = float(np.linalg.norm(d1))
        ok = a[0] > 0.2 * max(size, 1e-300)
        comp.append([*(a if ok else (size, 0.0)), *((float(d2 @ In[i]), float(d2 @ T[i])) if ok else (0.0, 0.0))])
    big = max(math.hypot(*c[:2]) for c in comp)
    if big <= 0.0:
        return In, np.zeros_like(In)
    c = [np.interp(s, (0.0, 1.0), (x / big ** (1 + (j > 1)), y / big ** (1 + (j > 1))))[:, None] for j, (x, y) in enumerate(zip(*comp))]
    return c[0] * In + c[1] * T, c[2] * In + c[3] * T


def borders(ob, S, uv):
    """[(corner, direction)] at the two ends of an open stretch: along the kept part's neighbouring edges, away from the corner
    (Alias' Freeform Blend, flow Edge Align, starts and ends along them); None when a neighbour is not found."""
    from . import sc
    (u0, u1), (v0, v1) = _domain(S)
    near = lambda a, b: abs(a[0] - b[0]) <= 1e-7 * (u1 - u0) and abs(a[1] - b[1]) <= 1e-7 * (v1 - v0)
    from .pointedge import tips_of
    tips = [p for _e, p in tips_of(S)]
    if tips:                                    # in a point two edges end at different places in (u, v)
        size = 1e-6 * float(np.linalg.norm(np.ptp(np.array(S[6], dtype=np.float64), axis=0)))
        at = lambda q: np.array(sc.surface_eval(S, [tuple(map(float, q))])[0][0])
        tip = lambda q: next((i for i, p in enumerate(tips) if np.linalg.norm(at(q) - p) <= size), None)
        uv_near = near
        near = lambda a, b: uv_near(a, b) or tip(a) is not None and tip(a) == tip(b)
    same = lambda q: (near(q[0], uv[0]) and near(q[-1], uv[-1])) or (near(q[0], uv[-1]) and near(q[-1], uv[0]))
    all_ = [q for _e, q in stretches(ob, S)]
    rest = [q for q in all_ if not (same(q) and _far(_normalized(S, q), _normalized(S, uv)) <= 1e-6)]
    out = []
    for p in (uv[0], uv[-1]):
        q = next((x for r in rest for x in (list(r), list(r)[::-1]) if near(x[0], p)), None)
        if q is None:
            return None
        X, D = _smooth(S, q, 64)
        d = sc.surface_derivs(S, float(X[0][0]), float(X[0][1]), 1)
        w = np.array(d[1][0]) * D[0][0] + np.array(d[0][1]) * D[0][1]
        if np.linalg.norm(w) <= 1e-300:
            return None
        out.append([list(d[0][0]), list(w / np.linalg.norm(w))])
    return out


def _along_borders(ends, N, In, s):
    """The rows' unit directions: those of `borders` at the ends, turning evenly from one to the other in the tangent planes. An end
    whose border hardly crosses the edge stays square to it."""
    d = [np.array(e[1]) if float(np.array(e[1]) @ In[i]) > 0.2 else In[i] for e, i in zip(ends, (0, -1))]
    D = d[0] * (1.0 - s[:, None]) + d[1] * s[:, None]
    D = D - N * np.einsum("ij,ij->i", D, N)[:, None]
    D = D / np.maximum(np.linalg.norm(D, axis=1), 1e-300)[:, None]
    D = D + In * np.maximum(0.2 - np.einsum("ij,ij->i", D, In), 0.0)[:, None]
    return D / np.linalg.norm(D, axis=1)[:, None]


def _turning_borders(ends, In, T, s):
    """_along_borders for one piece of a run (Chain Select): the angle between the rows and the square to the edge runs from one end to the
    other, level at both, so that the rows turn with the edge (also round a hole) and alike on both sides of a joint."""
    a = [math.atan2(float(d @ T[i]), float(d @ In[i])) if float(d @ In[i]) > 0.2 else 0.0 for d, i in ((np.array(e[1]), i) for e, i in zip(ends, (0, -1)))]
    at = (a[0] + (a[1] - a[0]) * s * s * (3.0 - 2.0 * s))[:, None]
    return np.cos(at) * In + np.sin(at) * T


def _forms(kn, X, s, deg, N):
    """The ribbon's second derivatives along N at its edge, at the parameters s: along-along, along-across, across-across."""
    k = np.array(kn)
    d1 = (X[:, 1:] - X[:, :-1]) * (deg / (k[deg + 1:-1] - k[1:-deg - 1]))[None, :, None]
    k1 = k[1:-1]
    d2 = (d1[0][1:] - d1[0][:-1]) * ((deg - 1) / (k1[deg:-1] - k1[1:-deg]))[:, None]
    B1, B2, B = _basis(k1, deg - 1, s), _basis(k1[1:-1], deg - 2, s), _basis(k, deg, s)
    dot = lambda M: np.einsum("ij,ij->i", M, N)
    return dot(B2 @ d2), dot(B1 @ (3.0 * (d1[1] - d1[0]))), dot(B @ (6.0 * (X[2] - 2.0 * X[1] + X[0])))


def _square_to(along, a, N, L, M, K):
    """The normal curvature square to the edge from the second derivatives of `_forms` (along: the edge's derivative, a: the rows')."""
    t = along / np.linalg.norm(along, axis=1)[:, None]
    n = np.cross(N, t)
    q = 1.0 / np.einsum("ij,ij->i", a, n)       # n = q a + p along
    p = -q * np.einsum("ij,ij->i", a, t) / np.linalg.norm(along, axis=1)
    return q * q * K + 2.0 * p * q * M + p * p * L


def ribbon(S, uv, loops, spans=1, deg=5, lean=None, turning=False):
    """The ribbon of a trim edge: (SurfT, spans); its edge "V0" is the trim edge, U along it, V into the kept part."""
    closed = _closed(uv)
    s, P, N, In, c2, c3, T, turn = _rows(S, uv, loops, lean=None if closed else lean, turning=turning)
    total = s[-1]
    wid = min(0.1 * total, 0.25 / turn if turn > 0 else total)       # narrow enough not to fold over itself
    s = s / total
    if closed:
        for X in (P, N, In, c2, c3, T):
            X[-1] = X[0]
    d1, d2, d3 = In * wid, c2 * wid ** 2, c3 * wid ** 3
    rows = np.array([P, P + d1 / 3.0, P + 2.0 * d1 / 3.0 + d2 / 6.0, P + d1 + d2 / 2.0 + d3 / 6.0])
    tol, ang, curv = _tolerances()
    want = np.einsum("ij,ij->i", c2, N) / np.einsum("ij,ij->i", In, In)     # normal curvature along the rows
    scale = max(float(np.abs(want).max()), 1e-3 / total)    # (of the largest along the edge: it may pass through 0)
    cap = min(MOST_SPANS, (len(s) - 1) // 3)
    square = None
    if lean is not None and not closed:
        c = _rows(S, uv, loops)[4]
        square = np.einsum("ij,ij->i", c, N)

    def fit(m):
        """(the largest part of a tolerance used up, spans, knots, CVs)"""
        at = []
        kn, X, Q, along, off = _moved(rows, s, deg, m, closed, at=at)
        a = 3.0 * (Q[1] - Q[0])
        nr = np.cross(along, a)
        nr /= np.linalg.norm(nr, axis=1)[:, None]
        turn_ = np.arctan2(np.linalg.norm(np.cross(nr, N), axis=1), np.abs(np.einsum("ij,ij->i", nr, N)))
        got = np.einsum("ij,ij->i", 6.0 * (Q[2] - 2.0 * Q[1] + Q[0]), N) / np.einsum("ij,ij->i", a, a)
        bad = float(np.abs(got - want).max()) / scale
        if square is not None:                  # leaning rows: the curvature square to the edge must be right too
            L, Mx, K = _forms(kn, X, at[0], deg, nr)
            bad = max(bad, float(np.abs(_square_to(along, a, nr, L, Mx, K) - square).max()) / max(float(np.abs(square).max()), 1e-3 / total))
        return (max(off.max() / tol, math.degrees(float(turn_.max())) / (ANGLE_SHARE * max(ang, 1e-4)),
                    bad / min(ANGLE_SHARE * max(curv, 1e-5), CURV_MOST)), m, kn, X)
    _e, m, kn, X = _fewest(fit, max(spans, 4 if closed else 1), cap)
    G = X.transpose(1, 0, 2)                    # along x across
    return (deg, 3, list(kn), [0.0] * 4 + [1.0] * 4, G.shape[0], 4, [tuple(map(float, q)) for q in G.reshape(-1, 3)], None), m


def _cut_there(S, uv, loops):
    """A stretch along an isoparm: the surface cut to the stretch's length and to the kept side: (SurfT, natural edge)."""
    from . import sc
    from .surfedit import clamped_surface
    d, x = _line_of(S, uv)
    side = _kept_side(S, loops, uv, len(uv) // 2) * (1.0 if uv[-1][1 - d] >= uv[0][1 - d] else -1.0)
    up = side < 0.0 if d == 0 else side > 0.0   # the kept part at larger values of the constant parameter
    S = clamped_surface(S)

    def cut(S, d, lo, hi):
        """S between lo and hi (the parameter values stay) in direction d."""
        for at, part in ((lo, 1), (hi, 0)):
            a, b = _domain(S)[d]
            if a + ON_LINE * (b - a) < at < b - ON_LINE * (b - a):
                S = sc.surface_split(S, "uv"[d], (at - a) / (b - a))[part]
                k0, k1 = _domain(S)[d]
                n0, n1 = (at, b) if part == 1 else (a, at)
                kn = [n0 + (t - k0) * (n1 - n0) / (k1 - k0) for t in S[2 + d]]
                S = tuple(kn if i == 2 + d else q for i, q in enumerate(S))
        return S
    o = sorted((uv[0][1 - d], uv[-1][1 - d]))
    S = cut(S, 1 - d, *o)
    a, b = _domain(S)[d]
    S = cut(S, d, *((x, b) if up else (a, x)))
    return S, "UV"[d] + ("0" if up else "1")


def _with_spans(S, e, spans):
    """S with at least so many spans along its edge e (knots inserted: the same surface)."""
    from . import sc
    d = 1 if e[0] == "U" else 0
    a, b = _domain(S)[d]
    have = np.array(sorted(set(S[2 + d])))
    if len(have) - 1 < spans:
        for t in a + (b - a) * np.arange(1, spans) / spans:
            if np.abs(have - t).min() > 1e-6 * (b - a):
                S = sc.surface_insert_knot(S, "uv"[d], float(t))
    return S, e


def _paired(a, b):
    """Two `leaning`s, the ends of the second in the order of the first's."""
    far = lambda x, y: np.linalg.norm(np.array(x[0]) - y[0])
    return a, b if far(a[0], b[0]) + far(a[1], b[1]) <= far(a[0], b[1]) + far(a[1], b[0]) else b[::-1]


def _angle(a, b):
    """Degrees between two lines (whichever way they run)."""
    a, b = np.array(a), np.array(b)
    return math.degrees(math.atan2(float(np.linalg.norm(np.cross(a, b))), abs(float(a @ b))))


_made = {}                  # masters of the last rebuilds: key: (SurfT, edge, spans)


RING = 32                   # points of a closed edge compared with another one's


def _ring(c):
    """Points evenly along a closed curve (CurveT), without the last one: what a closed edge is turned like."""
    return np.array([_at(c, f) for f in np.arange(RING) / RING])


def _turned(uv, S, like):
    """A closed stretch begun and turned so that its points lie as near as they can to those of another closed edge (`_ring`),
    taken all round: no twist between the two, whichever of them was picked first."""
    from . import sc
    P = np.array(sc.surface_eval(S, [tuple(q) for q in uv])[0])
    acc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    m, n = 8 * len(like), len(uv) - 1
    Q = np.stack([np.interp(np.arange(m) / m * acc[-1], acc, P[:, j]) for j in range(3)], axis=1)
    step = np.arange(len(like)) * 8
    best = min((float(((Q[(a + d * step) % m] - like) ** 2).sum()), a, d) for d in (1, -1) for a in range(m))
    i = int(np.argmin(np.abs(acc[:-1] - best[1] / m * acc[-1])))
    uv = uv[i:n] + uv[:i] + [uv[i]]
    return uv if best[2] == 1 else uv[::-1]


def side(name, edge, like=None, spans=1, lean=None, flow=False):
    """(SurfT in world space, natural edge) of a picked edge, for the tools that join a surface to it. like: the `_ring` of
    the other side's closed edge: a closed edge starts and turns like it. lean: `leaning` of the surface that will be aligned to it.
    flow: the rows of a trim edge run along the neighbouring edges at its ends (`borders`); "RUN": a piece of a run (`_turning_borders`)."""
    from .surftools import surface_world
    S = surface_world(name)
    if not is_trim(edge):
        return S, edge
    ob = bpy.data.objects[name]
    edge, uv = find(ob, edge, S)
    if not is_trim(edge):
        return S, edge
    loops = loops_of(ob)
    if _line_of(S, uv) is not None:
        M, e = _cut_there(S, uv, loops)
        if lean is None or all(_angle(a[1], b[1]) < 1.0 for a, b in zip(*_paired(lean, leaning(M, e)))):
            return _with_spans(M, e, spans)
    if _closed(uv) and like is not None:
        uv = _turned(uv, S, like)
    if flow and lean is None and not _closed(uv):
        lean = borders(ob, S, uv)
    key = (name, json.dumps(uv), hash(json.dumps([list(map(list, S[6])), S[2], S[3]])), hash(json.dumps(loops)), _tolerances(), spans, json.dumps(lean), flow == "RUN")
    if key not in _made:
        if len(_made) > 32:
            _made.clear()
        _made[key] = ribbon(S, uv, loops, spans, lean=lean, turning=flow == "RUN")
    return _made[key][0], "V0"


def _start(M, e, f=0.0):
    """The point at the fraction f of a side's edge."""
    from .edges import edge_curve
    return _at(edge_curve(M, e), f)


def sides(a, ea, b, eb, least=1, flow=False):
    """The two sides of a blend: ((SurfT, edge), (SurfT, edge)). Two closed edges start at the same place and turn the same
    way; two ribbons get the same spans (else the blend has the knots of both). least: at least so many spans along a trim
    edge. flow: as `side`."""
    from .edges import edge_curve
    A, B = side(a, ea, spans=least, flow=flow), side(b, eb, spans=least, flow=flow)
    if not is_trim(ea) and not is_trim(eb):
        return A, B
    ends = [np.linalg.norm(_start(*X) - _start(*X, 1.0)) <= 1e-9 * (1.0 + np.abs(_start(*X)).max()) for X in (A, B)]
    la = lb = None
    if all(ends):
        if is_trim(eb):
            lb = _ring(edge_curve(*A))
            B = side(b, eb, lb, least, flow=flow)
        else:
            la = _ring(edge_curve(*B))
            A = side(a, ea, la, least, flow=flow)
    n = [len(set(X[0][2])) - 1 if is_trim(e) and X[1] == "V0" and X[0][7] is None else 0 for X, e in ((A, ea), (B, eb))]
    if n[0] and n[1] and n[0] != n[1]:
        m = max(n)
        A, B = side(a, ea, la, m, flow=flow), side(b, eb, lb, m, flow=flow)
    return A, B


def _both_ends(M, e):
    """M with the two ends of its closed edge e on exactly the same place, or None when the edge is open."""
    nu, nv, P = M[4], M[5], [tuple(p) for p in M[6]]
    ends = [(j, (nu - 1) * nv + j) for j in range(nv)] if e[0] == "V" else [(i * nv, i * nv + nv - 1) for i in range(nu)]
    size = max(np.ptp(np.array(P), axis=0).max(), 1e-300)
    if np.linalg.norm(np.array(_start(M, e)) - _start(M, e, 1.0)) > 1e-6 * size:
        return None
    for a, b in ends:
        if np.linalg.norm(np.array(P[a]) - P[b]) <= 1e-6 * size:
            P[b] = P[a]
    return (*M[:6], P, M[7])


def _back(M, e):
    """M running the other way along its edge e."""
    d, nu, nv = 1 if e[0] == "U" else 0, M[4], M[5]
    k = list(M[2 + d])
    kn = [k[0] + k[-1] - x for x in reversed(k)]
    at = [(nu - 1 - i) * nv + j if d == 0 else i * nv + nv - 1 - j for i in range(nu) for j in range(nv)]
    return (M[0], M[1], kn if d == 0 else M[2], kn if d else M[3], nu, nv, [M[6][q] for q in at], None if M[7] is None else [M[7][q] for q in at])


def _straight_over(sc, A, xa, B, xb, *how):
    """The core's blend. It finds out which end of B belongs to which end of A by their distances, which says nothing between two
    closed edges (both ends are one point: rounding decided, half of the blends came out twisted): there the two directions
    are compared at a quarter of the edges."""
    a, b = _both_ends(A, xa), _both_ends(B, xb)
    if a is None or b is None:
        return sc.blend_surface(A, xa, B, xb, *how)
    R = sc.blend_surface(a, xa, b, xb, *how)
    q = [np.array(_start(R, e, f)) for e, f in (("V0", 0.25), ("V1", 0.25), ("V1", 0.75))]
    if np.linalg.norm(q[0] - q[2]) < np.linalg.norm(q[0] - q[1]):
        R = sc.blend_surface(a, xa, _back(b, xb), xb, *how)
    return R


REFINE = (1, 4, 8, 16, 32, 64)


def blend_surface(a, ea, b, eb, la, lb, ta, tb, rule=None, explicit=None, form_factor=None, notes=None, run=False):
    """Freeform Blend between two picked edges. Its tangent lengths follow the chord per control point along the edge (Alias'
    rule), which is only tangent with control points enough: with a trim edge spans are added along it until the asked
    tangent is within the scene's tolerance at the trim edges. Natural edges keep their spans, as Alias. rule "ALIAS2027": the
    tangents of a G1 / G1 blend as Alias 2027.1 (alias_check/FREEFORM_BLEND_2027.md); "ALIAS2027C": every continuity as there, with
    Explicit Control and Form Factor (blendrule.py); "ALIAS2027B": the same as v0.474.0 had it; None: older histories. run: a piece of a
    run with trim edges (Chain Select)."""
    from . import sc
    from .surfedit import polynomial_surface
    if rule in ("ALIAS2027B", "ALIAS2027C"):
        from . import blendrule
        (A, xa), (B, xb) = sides(a, ea, b, eb, flow="RUN" if run else True)
        A, B = polynomial_surface(A), polynomial_surface(B)
        if _both_ends(A, xa) is None or _both_ends(B, xb) is None:              # (two closed edges: by the core, below)
            tol = _tolerances()
            R, said = blendrule.build(sc, A, xa, B, xb, la, lb, ta, tb, (is_trim(ea) and xa == "V0", is_trim(eb) and xb == "V0"), tol[0], tol[1],
                                      explicit, form_factor, old=rule == "ALIAS2027B")
            if notes is not None:
                notes.extend(said)
            return R
        rule = "ALIAS2027"
    trims = [(n, e, s) for n, e, s, lv in ((a, ea, "V0", la), (b, eb, "V1", lb)) if is_trim(e) and lv != "G0"]
    trimmed = is_trim(ea) or is_trim(eb)
    new = rule == "ALIAS2027" and la == lb == "G1"
    how = (la, lb, ta, tb, ("ALIAS_ALONG" if trimmed else "ALIAS") if new else "CHORD")
    best = None
    for least in REFINE if trims else (1,):
        (A, xa), (B, xb) = sides(a, ea, b, eb, least, flow=new)
        if trimmed:
            R = _straight_over(sc, polynomial_surface(A), xa, polynomial_surface(B), xb, *how)
        else:
            R = sc.blend_surface(polynomial_surface(A), xa, polynomial_surface(B), xb, *how)
        worst = max((joint(n, e, R, s, 40)[1] for n, e, s in trims), default=0.0)
        if best is None or worst < 0.5 * best[0]:
            best = (worst, R)
        if worst <= 0.5 * _tolerances()[1]:
            break
    return best[1]


# --------------------------------------------------------------------------- what the tools ask

def curve(name, edge, like=None):
    """The boundary curve of a picked edge (CurveT, world): exact along natural edges and isoparms, else degree 3 (as
    Duplicate Curve makes of a trim edge) with the fewest spans within the position tolerance. like: as `side`."""
    return outline(name, edge, _tolerances()[0], like, False)[0]


def outline(name, edge, tol, like=None, alias=True):
    """(the curve, the points it was fitted to or None when it is exact). alias: Duplicate Curve's own fit (slow)."""
    from .edges import edge_curve
    from .surftools import surface_world
    S = surface_world(name)
    if is_iso(edge):
        from .xsections import isoparm_path
        return isoparm_path(bpy.data.objects[name], edge), None
    if not is_trim(edge):
        return edge_curve(S, edge), None
    ob = bpy.data.objects[name]
    edge, uv = find(ob, edge, S)
    if not is_trim(edge):
        return edge_curve(S, edge), None
    return _along(S, uv, loops_of(ob), tol, like, alias)


def _along(S, uv, loops, tol, like=None, alias=False):
    """`outline` of a stretch given by its (u, v)."""
    from .curveedit import fit_fewest_spans
    from .edges import edge_curve
    if _line_of(S, uv) is not None:
        M, e = _cut_there(S, uv, loops)
        c = edge_curve(M, e)
        ends = np.array(_space(S, [uv[0], uv[-1]]))
        if np.linalg.norm(np.array(c[2][0]) - ends[0]) > np.linalg.norm(np.array(c[2][0]) - ends[1]):
            from .curveedit import _reverse_curve
            c = _reverse_curve(c)
        return c, None
    if _closed(uv) and like is not None:
        uv = _turned(uv, S, like)
    P = _space(S, _smooth(S, uv, 240)[0])
    if alias:
        return fit_fewest_spans(P, tol)[0], P
    Q, closed = np.array(P), _closed(uv)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])

    def fit(m):
        kn, X, _Q, _D, off = _moved(Q[None], s / s[-1], 3, m, closed)
        return off.max() / tol, kn, X[0]
    _e, kn, X = _fewest(fit, 4 if closed else 1, min(MOST_SPANS, (len(s) - 1) // 3))
    return (3, kn, [tuple(map(float, q)) for q in X], None), P


def rolled(name, edge):
    """Fillet Flange's and Tube Flange's input: (the edge as a curve, the surface's trims, the edge's normalized (u, v)). It runs so
    that what is kept of the surface lies on its side t x n (t its direction, n the surface's normal), where Fillet Flange puts its
    fillet; Tube Flange goes to the other side, outward (Alias, alias_check/TUBE_FLANGE_2027.md). A natural edge trimmed since is
    what is left of it."""
    from .curveedit import _reverse_curve
    from .surftools import surface_world
    S, ob = surface_world(name), bpy.data.objects[name]
    (u0, u1), (v0, v1) = _domain(S)
    line = {"U0": [(u0, v0), (u0, v1)], "U1": [(u1, v0), (u1, v1)], "V0": [(u0, v0), (u1, v0)], "V1": [(u0, v1), (u1, v1)]}
    loops = loops_of(ob)
    if not is_trim(edge) and loops and edge not in edges_of(ob, S):
        edge = "T" + ";".join(f"{a:.6f},{b:.6f}" for a, b in _marks(S, line[edge]))
    crv = curve(name, edge)
    e, uv = find(ob, edge, S) if is_trim(edge) else (edge, None)
    if not is_trim(e):
        uv = line[e]                            # (edge_curve runs along the growing parameter)
    if np.linalg.norm(np.ptp(np.array(crv[2]), axis=0)) <= _tolerances()[0]:
        raise ValueError(f"the {label(edge)} of {name} has no length")
    if _kept_side(S, loops or [[(u0, v0), (u1, v0), (u1, v1), (u0, v1)]], uv, len(uv) // 2) > 0.0:
        crv, uv = _reverse_curve(crv), list(uv)[::-1]
    return crv, loops, _normalized(S, uv)


def rolled_again(name, line):
    """`rolled`'s curve of an edge that is trimmed away now, from its normalized (u, v)."""
    from .curveedit import _reverse_curve
    from .edges import edge_curve
    from .surftools import surface_world
    S = surface_world(name)
    (u0, u1), (v0, v1) = _domain(S)
    uv = [(float(q[0]), float(q[1])) for q in np.asarray(line) * (u1 - u0, v1 - v0) + (u0, v0)]
    e = _natural_of(S, uv)
    if e:
        c = edge_curve(S, e)
        return c if uv[-1][e[0] == "U"] > uv[0][e[0] == "U"] else _reverse_curve(c)
    return _along(S, uv, [], _tolerances()[0])[0]


def lies_along(name, P, tol):
    """Whether one of the surface's edges and the polyline P run along each other: the shorter on the other from end to end."""
    from .surftools import surface_world
    S, P = surface_world(name), np.asarray(P, dtype=np.float64)
    on = lambda A, B: all(_far(A[i:i + 1], B) <= tol for i in (len(A) // 2, *range(len(A))))       # (most fail in the middle)
    lines = [np.array(_space(S, _smooth(S, uv, 480)[0])) for _e, uv in stretches(bpy.data.objects[name], S)]
    return any(on(Q, P) or on(P, Q) for Q in lines)


def picked_with(context, curves):
    """(the picked edges, how many were left out). Edges and curves count in either order (as in Alias), but not edges from before a
    click that replaced the picks, or from an earlier tool, when curves were picked since."""
    from .edges import edge_key, picked
    from .surftools import NEW, _pick_order
    order = {k: i for i, k in enumerate(_pick_order)}
    edges = [e for e in picked(context.scene) if e[0] in bpy.data.objects]
    anew = order.get(NEW, -1)
    if not any(order.get(c.name, -1) > anew for c in curves):
        return edges, 0
    out = [e for e in edges if order.get(edge_key(e), -1) >= anew]
    return out, len(edges) - len(out)


def runs(context, edges, grow):
    """The picked edges as runs [[(surface, edge)]]: those that go on into each other, tangent and with their surfaces on the same
    side (chainrun.link's tolerances). grow (Chain Select): with every edge of a visible surface that goes on from them. The members
    are taken as `rolled` gives them."""
    return [[m[:2] for m in run] for run, _closed in curve_runs(context, edges, grow)]


def curve_runs(context, edges, grow):
    """`runs` with the curves: [([(surface, edge, its curve running along the run)], closed)]."""
    from .curveedit import _reverse_curve
    from . import DISPLAY_KEY, borders, is_surface, sc
    from .chainrun import ANGLE, _ends, link
    from .surftools import surface_world

    def look(n, e):
        """(surface, edge, curve, its ends [(point, direction out, direction into the surface)], size)."""
        c, S, tips = rolled(n, e)[0], surface_world(n), []
        for (p, d), way in zip(_ends(sc, c), (-1.0, 1.0)):
            m = sc.surface_eval(S, [sc.surface_closest(S, tuple(map(float, p)))[:2]])[1][0]
            tips.append((p, d, np.cross(way * d, m)))
        return n, e, c, tips, max(1e-6, float(np.ptp(np.array(c[2], dtype=np.float64), axis=0).max()))

    def go_on(a, b):
        return any(np.linalg.norm(p - q) <= 1e-4 * max(a[4], b[4]) and float(d @ -f) >= math.cos(math.radians(ANGLE)) and float(s @ t) > 0.0
                   for p, d, s in a[3] for q, f, t in b[3])
    pool = [look(n, e) for n, e in dict.fromkeys(edges)]
    if grow:
        objects = context.view_layer.objects
        C = borders._corners(objects)
        lo, hi = C.min(axis=1), C.max(axis=1)
        pad = 0.01 * np.linalg.norm(hi - lo, axis=1)[:, None]            # (the display is a little off the surface)
        seen, known, todo = {x[:2] for x in pool}, {}, list(pool)
        while todo:
            a = todo.pop()
            for p, _d, _s in a[3]:
                for i in np.nonzero(((p >= lo - pad - 1e-4 * a[4]) & (p <= hi + pad + 1e-4 * a[4])).all(axis=1))[0]:
                    o = objects[int(i)]
                    if o is None or DISPLAY_KEY not in o or not is_surface(o.parent) or not o.parent.visible_get():
                        continue
                    n = o.parent.name
                    if n not in known:
                        known[n] = []
                        for e in edges_of(o.parent):
                            try:
                                known[n].append(look(n, e))
                            except ValueError:                           # (an edge without length)
                                continue
                    for b in known[n]:
                        if b[:2] not in seen and go_on(a, b):
                            seen.add(b[:2])
                            pool.append(b)
                            todo.append(b)
    left, out = list(range(len(pool))), []
    while left:                                 # (link looks at positions and tangents only: keep the two sides of a line apart)
        group, todo = [left[0]], [left.pop(0)]
        while todo:
            a = pool[todo.pop()]
            for j in [j for j in left if go_on(a, pool[j])]:
                left.remove(j)
                group.append(j)
                todo.append(j)
        for members, closed in link(sc, [pool[j][2] for j in group]):
            out.append(([(*pool[group[i]][:2], _reverse_curve(pool[group[i]][2]) if r else pool[group[i]][2]) for i, r in members], closed))
    return out


def in_line(inputs):
    """The curves of Skin's inputs (["C", curve name] / ["E", surface name, edge]): each edge turned to run as the input before
    it, and a closed one begun where that begins (the direction of an edge is not the user's choice; curves stay as they are)."""
    from .curveedit import _reverse_curve
    from .surftools import rail_input_curve
    out = []
    for it in inputs:
        c = rail_input_curve(it)
        if it[0] == "E" and out:
            p0, p1 = _at(out[-1], 0.0), _at(out[-1], 1.0)
            a, b = _at(c, 0.0), _at(c, 1.0)
            if np.linalg.norm(a - b) <= 1e-9 * (1.0 + np.abs(a).max()) and is_trim(it[2]):
                c = curve(it[1], it[2], _ring(out[-1]) if np.linalg.norm(p0 - p1) <= 1e-9 * (1.0 + np.abs(a).max()) else None)
            elif np.linalg.norm(a - p0) + np.linalg.norm(b - p1) > np.linalg.norm(a - p1) + np.linalg.norm(b - p0):
                c = _reverse_curve(c)
        out.append(c)
    return out


def with_ribbons(items, curves, names):
    """Multi Blend's inputs (multiblend_n.sides_of: items, curves, surfaces) with a side's own surface for every trim edge."""
    from .surftools import surface_world
    surfs, out = [surface_world(n) for n in names], []
    for kind, i, x in items:
        if kind == "E" and is_trim(x):
            S, x = side(names[i], x)
            surfs.append(S)
            i = len(surfs) - 1
        out.append([kind, i, x])
    return out, curves, surfs


def _at(c, f):
    """The point at the fraction f of a curve's range."""
    from . import sc
    a, b = c[1][c[0]], c[1][-c[0] - 1]
    return np.array(sc.curve_eval(c, a + (b - a) * f, 0)[0])


def _space(S, uv):
    from . import sc
    return sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0]


def points(name, edge, n=33):
    """Points along a picked edge, on the surface (for drawing and picking)."""
    from .edges import edge_points
    from .surftools import surface_world
    S = surface_world(name)
    if is_iso(edge):
        from . import sc
        from .xsections import isoparm_path
        c = isoparm_path(bpy.data.objects[name], edge)
        a, b = c[1][c[0]], c[1][-c[0] - 1]
        return [np.array(sc.curve_eval(c, float(t), 0)[0]) for t in np.linspace(a, b, n)]
    if is_trim(edge):
        edge, uv = find(bpy.data.objects[name], edge, S)
        if is_trim(edge):
            return [np.array(p) for p in _space(S, polyline(uv, n))]
    return edge_points(S, edge, n)


def polyline(uv, n):
    """The loop's own points, with more between them where they are far apart."""
    from .curveedit import densify_uv
    return densify_uv(uv, n)


def inward(name, edge):
    """(point, unit tangent, unit direction into the surface square to the edge) in the middle of a picked edge."""
    from . import sc
    from .edges import edge_curve
    M, e = side(name, edge)
    c = edge_curve(M, e)
    p, tg = (np.array(v) for v in sc.curve_eval(c, 0.5 * (c[1][c[0]] + c[1][-c[0] - 1]), 1)[:2])
    (u0, u1), (v0, v1) = _domain(M)
    uv = {"U0": (u0, 0.5 * (v0 + v1)), "U1": (u1, 0.5 * (v0 + v1)), "V0": (0.5 * (u0 + u1), v0), "V1": (0.5 * (u0 + u1), v1)}[e]
    D = sc.surface_derivs(M, *uv, 1)
    w = np.array(D[1][0] if e[0] == "U" else D[0][1]) * (1.0 if e[1] == "0" else -1.0)
    tg = tg / np.linalg.norm(tg)
    w = w - tg * float(w @ tg)
    return p, tg, w / np.linalg.norm(w)


def middle(name, edge):
    """(unit tangent, unit direction into the kept part square to it) in the middle of a trim edge, from the surface alone."""
    from . import sc
    from .surftools import surface_world
    ob, S = bpy.data.objects[name], surface_world(name)
    _e, uv = find(ob, edge, S)
    X, D = _smooth(S, uv, 64)
    i = len(X) // 2
    d = sc.surface_derivs(S, float(X[i][0]), float(X[i][1]), 1)
    su, sv = np.array(d[1][0]), np.array(d[0][1])
    tg = su * D[i][0] + sv * D[i][1]
    w = _kept_side(S, loops_of(ob), X, i) * np.cross(np.cross(su, sv), tg)
    return tg / np.linalg.norm(tg), w / np.linalg.norm(w)


def _normal_curvature(D, t):
    """(unit normal, curvature of the normal section along t) from a surface's derivatives up to the second."""
    su, sv = np.array(D[1][0]), np.array(D[0][1])
    nr = np.cross(su, sv)
    nr /= np.linalg.norm(nr)
    g = np.array([[su @ su, su @ sv], [su @ sv, sv @ sv]])
    x, y = np.linalg.solve(g, (su @ t, sv @ t))
    q = np.array(D[2][0]) * x * x + 2.0 * np.array(D[1][1]) * x * y + np.array(D[0][2]) * y * y
    tt = su * x + sv * y
    return nr, float(q @ nr) / max(float(tt @ tt), 1e-300)


def _curvatures(S, R, redge, n):
    """The normal curvatures square to R's natural edge, of R and of S there: two arrays."""
    from . import sc
    from .pointedge import Beside
    (u0, u1), (v0, v1) = _domain(R)
    out, core = [], Beside(sc)
    for f in np.linspace(0.0, 1.0, n):
        uv = {"U": (u0 if redge[1] == "0" else u1, v0 + (v1 - v0) * f), "V": (u0 + (u1 - u0) * f, v0 if redge[1] == "0" else v1)}[redge[0]]
        D = sc.surface_derivs(R, *map(float, uv), 2)
        nr = np.cross(D[1][0], D[0][1])
        t = np.cross(nr, D[0][1] if redge[0] == "U" else D[1][0])
        if np.linalg.norm(t) < 1e-300 or core.in_point(S, D[0][0]):        # (no curvature in a point S is closed to)
            continue
        t /= np.linalg.norm(t)
        a, b, _d = sc.surface_closest(S, tuple(D[0][0]))
        try:
            (n1, k1), (n2, k2) = _normal_curvature(D, t), _normal_curvature(sc.surface_derivs(S, a, b, 2), t)
        except np.linalg.LinAlgError:
            continue
        out.append((k1, k2 if n1 @ n2 >= 0 else -k2))
    return np.array(out).reshape(-1, 2).T


def _angle_beside(S, R, redge, n):
    """The largest angle (degrees) between R along its natural edge and S, without the stations in a point S is closed to: its normal
    there is that of any direction. None when the edge meets no such point."""
    from . import sc
    from .edges import edge_points
    from .pointedge import Beside
    core = Beside(sc)
    P = edge_points(R, redge, n)
    held = [core.in_point(S, p) for p in P]
    if not any(held):
        return None
    (u0, u1), (v0, v1) = _domain(R)
    worst = 0.0
    for f, p, out in zip(np.linspace(0.0, 1.0, n), P, held):
        if out:
            continue
        uv = {"U": (u0 if redge[1] == "0" else u1, v0 + (v1 - v0) * f), "V": (u0 + (u1 - u0) * f, v0 if redge[1] == "0" else v1)}[redge[0]]
        a, b, _d = sc.surface_closest(S, tuple(map(float, p)))
        (r1, r2), (s1, s2) = ((np.array(D[1][0]), np.array(D[0][1])) for D in (sc.surface_derivs(R, *map(float, uv), 1), sc.surface_derivs(S, a, b, 1)))
        nr, ns = np.cross(r1, r2), np.cross(s1, s2)
        if min(np.linalg.norm(nr), np.linalg.norm(ns)) > 0.0:
            worst = max(worst, _angle(nr, ns))
    return worst


def joint(name, edge, R, redge, n=60):
    """How the surface R meets a picked edge with its natural edge: (largest distance of R's edge to the trim edge and to the
    surface, largest angle between the normals in degrees, largest curvature difference square to the edge as a part of the
    largest curvature along it), measured on the surface itself, not on the ribbon."""
    from . import sc
    from .curveedit import _polyline_distance
    from .edges import edge_points
    from .surftools import surface_world
    S = surface_world(name)
    gap, ang, _rel = sc.face_edge_continuity(R, redge, S, n)
    there = _angle_beside(S, R, redge, n + 1)
    ang = ang if there is None else there
    k1, k2 = _curvatures(S, R, redge, n)
    size = float(np.linalg.norm(np.ptp(np.array(edge_points(R, redge, 17)), axis=0)))
    crel = float(np.abs(k1 - k2).max()) / max(float(np.abs(k2).max()), float(np.abs(k1).max()), 1e-3 / size) if len(k1) else 0.0
    if is_trim(edge):
        e, uv = find(bpy.data.objects[name], edge, S)
        if is_trim(e):
            P = np.array(_space(S, _smooth(S, uv, 600)[0]))
            gap = max(gap, max(_polyline_distance(p, P) for p in edge_points(R, redge, n)))
    return gap, ang, crel


def level(name, edge, R, redge):
    """joint as the report of surface_continuity: (level, gap, angle, curvature difference) within the scene's tolerances."""
    tol, ang, curv = _tolerances()
    g, a, c = joint(name, edge, R, redge)
    lv = "none" if g > tol else "G0" if a > ang else "G1" if c > curv else "G2"
    return lv, g, a, c


def last_two(context, objects):
    """The two sides of a blend from what was picked last: [(surface name, edge or None)], picked edges and picked surfaces in
    pick order (edges left over from an earlier tool do not count when two surfaces were picked after them)."""
    from .edges import edge_key, picked
    from .surftools import _pick_order
    order = {k: i for i, k in enumerate(_pick_order)}
    items = [(order.get(o.name, -1), o.name, None) for o in objects]
    items += [(order.get(edge_key(e), -1), e[0], e[1]) for e in picked(context.scene) if e[0] in bpy.data.objects]
    items.sort(key=lambda it: it[0])
    return [(n, e) for _i, n, e in items[-2:]]


def left(ob, edge):
    """Whether anything of a natural edge is left on a trimmed surface."""
    from .surftools import surface_world
    S = surface_world(ob.name)
    for e, uv in stretches(ob, S):
        ln = _line_of(S, uv)
        if e == edge or ln is not None and "UV"[ln[0]] == edge[0] and ln[1] == _domain(S)[ln[0]][int(edge[1])]:
            return True
    return not loops_of(ob)


def facing(a, b, ea="AUTO", eb="AUTO"):
    """The two edges of the surfaces a and b that face each other ("AUTO" ones are looked for): natural edges, but where the
    trims left nothing of one the trim edge that runs nearest to the other side."""
    from . import auto_edges
    from .surftools import surface_world
    if a == b:
        raise ValueError("pick two edges of the surface")
    autos = [ea == "AUTO", eb == "AUTO"]
    if any(autos):
        xb, xa = auto_edges(b, a)               # (master edge, slave edge)
        ea, eb = xa if autos[0] else ea, xb if autos[1] else eb
    gone = [auto and not left(o, e) for auto, o, e in zip(autos, (a, b), (ea, eb))]
    fixed = [not auto and is_trim(e) for auto, e in zip(autos, (ea, eb))]

    def middle(o):
        S = surface_world(o.name)
        (u0, u1), (v0, v1) = _domain(S)
        return _space(S, [(0.5 * (u0 + u1), 0.5 * (v0 + v1))])
    if gone[0] or autos[0] and fixed[1]:
        ea = _towards(a, points(b.name, eb) if not gone[1] else middle(b))
    if gone[1] or autos[1] and fixed[0]:
        eb = _towards(b, points(a.name, ea))
    return ea, eb


def _towards(ob, P):
    """The edge of ob nearest to the points P (the largest distance of an edge's points to them)."""
    P = np.asarray(P, dtype=np.float64)
    return min(edges_of(ob), key=lambda e: float(np.max(np.min(np.linalg.norm(
        np.array(points(ob.name, e, 17))[:, None] - P[None], axis=2), axis=1))))


# --------------------------------------------------------------------------- history

ROLLED = ("FILLETFLANGE", "TFLANGE", "ACCEL")           # (their natural edges follow the trims too)


def on_trims_of(spec):
    """The surfaces whose trim edges a history (sc_build, or a Freeform Blend's link) uses."""
    srf = spec.get("surfaces") or []
    out = [it[1] for it in spec.get("inputs") or [] if not isinstance(it, str) and it[0] == "E" and is_trim(it[2])]       # (Array's are plain names)
    out += [srf[it[1]] for it in spec.get("items") or [] if it[0] == "E" and is_trim(it[2])]
    out += [n for j in spec.get("joint") or [] for x in ("spec", "link") if x in j for n in on_trims_of(j[x])]      # (Chain Select's neighbours)
    if isinstance(spec.get("edge"), str) and srf and (is_trim(spec["edge"]) or spec.get("tool") in ROLLED):
        out.append(srf[0])
    for x, i in (("a", 0), ("b", -1)):
        e = spec.get("edge_" + x)
        if isinstance(e, str) and is_trim(e):
            out.append(srf[i] if srf else spec[x])
    return set(out)


def follow_trims(names, blends_only=False):
    """The trims of the surfaces `names` changed: what was built on their trim edges is built again, and what follows that."""
    from . import REPORT_KEY, SBLEND_KEY, make_or_update_sblend
    from .surftools import BUILD_KEY, update_builds_using
    if blends_only:                             # (after a history run: the surfaces that its fillets have cut)
        from .surfedit import take_trims
        for n in names:
            take_trims(n)
    names, builds, blends = set(names), [], []
    for o in bpy.data.objects:
        for key, out in ((SBLEND_KEY, blends), (BUILD_KEY, builds)):
            if key in o and ('"T' in o[key] or '"edge": "' in o[key]):
                try:
                    if on_trims_of(json.loads(o[key])) & names:
                        out.append(o)
                except (ValueError, AttributeError, KeyError, IndexError):
                    continue
    for o in blends:
        try:
            make_or_update_sblend(o, json.loads(o[SBLEND_KEY]))
        except ValueError as e:
            o[REPORT_KEY] = f"Blend Surface failed: {e}"
    if blends or builds and not blends_only:
        update_builds_using([o.name for o in blends], build=[] if blends_only else [o.name for o in builds])
