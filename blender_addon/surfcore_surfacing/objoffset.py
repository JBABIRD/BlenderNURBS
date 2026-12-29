# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Offset (Alias' OffsetHistory): an offset copy of picked curves and surfaces that keeps the original's
degree and knots. Not the same tool as Curve & COS Offset and Surface Offset: other fits, other options.

The fits are Alias 2027.1's (alias_check/OFFSET_2027.md, "Object Edit > Offset"; its CVs to 1e-6 mm on curves and to its
single precision on surfaces):
  curve    the unit side directions at 7 equal steps per span, least squares on the original's knots with the span ends
           held exactly; every CV moves by distance x its fitted value. The result's knots run over the span count.
           Explicit Control off: while the fit is more than 0.1 mm off at a sample, the span with the worst one is split
           there.
  corners  a curve is fitted piece by piece between its corners. Curve Break Connection Linear carries the offsets' ends on
           to a sharp corner, Circular puts an arc there, Off leaves separate curves; Curve Loop Cutting cuts the pieces
           where they cross (the inside of a corner) and cuts loops the offset makes where it is farther out than the
           curve's radius; a Curve Cutting Radius puts an arc where it cuts. The knots' range is the number of CVs minus
           the degree, 1 for each line added.
  surface  the unit normals at degree + 1 equal steps per span in each direction, plain least squares in u and in v;
           Normal Mode NUV moves every CV along the surface's normal at its own place instead (offset_surface_nuv).
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from . import dense
from .curveedit import VIEW_PROP, _side, basis_matrix

CURVE_STEPS = 6                 # steps per span (Alias 2027.1: degree 2, 3 and 5)
SPLIT_MM = 0.1                  # histories without the key "fit": spans are split above this (Alias on 2026-12-16)
MAX_SPANS = 200
SMALLEST = 1.001 / 128          # of the surface's range: spans this small are not halved any more (histories without the key "halve")
SMALLEST_NOW = 1.001 / 2048     # the same since (Alias' smallest in 20 results: 0.35 / 256, 0.5 / 512; no limit seen, this one is Surfcore's)


MOST_AHEAD = 3                  # a direction with more than this many times the other's spans is not halved (Alias: never seen in 30 results)


def fit_tolerance(scene):
    """How far off an offset with added spans may be: the scene's position tolerance (0.01 mm), as Alias, whose limit is no option of the
    tool: 0.1 mm on 2026-12-16, 0.01 mm on 2026-12-26 for the same curves (surfaces: 0.0084 kept, 0.0102 split)."""
    from .units import mm_per_unit
    return max(float(getattr(scene, "surfcore_tol_position", 0.0)), 0.001 / mm_per_unit(scene))


def _sc():
    from . import sc
    return sc


def _clamped(deg, k):
    return len(set(k[:deg + 1])) == 1 and len(set(k[-deg - 1:])) == 1


def _steps(breaks, m):
    return np.unique(np.concatenate([np.linspace(a, b, m + 1) for a, b in zip(breaks, breaks[1:])]))


def _basis(k, deg, ts, w=None):
    B = basis_matrix(k, deg, ts)
    if w is not None:                                   # rational: the same weights on the offset
        B = B * np.asarray(w, dtype=np.float64)
        B = B / B.sum(axis=1)[:, None]
    return B


def _sides(crv, us, axis):
    """Unit offset directions at the parameters: to the right of the curve's direction, seen against `axis` (which
    points to the viewer)."""
    sc, out = _sc(), []
    v = np.asarray(axis, dtype=np.float64)
    a, b = float(us[0]), float(us[-1])
    speed = float(np.linalg.norm(np.ptp(np.asarray(crv[2], dtype=np.float64), axis=0))) / (b - a)
    across = lambda t: float(np.linalg.norm(np.cross(v, t))) / max(speed, 1e-300)     # (rounding leaves about 1e-16 at a cusp)
    for u in us:
        t = np.asarray(sc.curve_eval(crv, float(u), 1)[1], dtype=np.float64)
        if not across(t) > 1e-9:                 # a cusp: the direction just before it (as Alias); CVs on top
            e = 1e-7 * (b - a)                          # of each other at the start: just after it
            t = np.asarray(sc.curve_eval(crv, float(u - e if u - e >= a else u + e), 1)[1], dtype=np.float64)
            if not across(t) > 1e-13:
                raise ValueError("the curve runs along the view direction")
        out.append(-_side(v, t))
    return np.array(out)


def corners(crv):
    """The parameters of the span ends where the curve turns by more than 0.1 degree."""
    deg, k = crv[0], [float(x) for x in crv[1]]
    sc = _sc()
    br, out = sorted(set(k[deg:len(k) - deg])), []
    for a, b, c in zip(br, br[1:], br[2:]):
        e = 1e-7 * min(b - a, c - b)
        p, q = (np.asarray(sc.curve_eval(crv, u, 1)[1], dtype=np.float64) for u in (b - e, b + e))
        n = np.linalg.norm(p) * np.linalg.norm(q)
        if n > 0 and float(p @ q) / n < 1.0 - 1.5e-6:
            out.append(b)
    return out


def _fit_held(k, deg, us, Y, held, w=None):
    """Least squares through the samples (us, Y) on the knots k, the samples at the parameters `held` met exactly."""
    A, n = _basis(k, deg, us, w), len(k) - deg - 1
    i = [int(np.argmin(np.abs(us - h))) for h in held]
    C, m = A[i], len(i)
    M = np.block([[A.T @ A, C.T], [C, np.zeros((m, m))]])
    X = np.linalg.lstsq(M, np.vstack([A.T @ Y, Y[i]]), rcond=None)[0][:n]
    return X, np.linalg.norm(A @ X - Y, axis=1)


def _offset_hull(crv, axis):
    """What every CV moves by at distance 1 when the hull is offset: to where its two offset legs meet."""
    P = np.asarray(crv[2], dtype=np.float64)
    v = np.asarray(axis, dtype=np.float64)
    legs = [-_side(v, b - a) for a, b in zip(P, P[1:])]
    if any(not np.linalg.norm(x) > 0.5 for x in legs):
        return None
    out = [legs[0]]
    for a, b in zip(legs, legs[1:]):
        c = 1.0 + float(a @ b)
        if c < 1e-3:                                    # a leg that turns back
            return None
        out.append((a + b) / c)
    return np.array(out + [legs[-1]])


def offset_curve(crv, dist, axis, split_tol=None, max_factor=1.0):
    """(offset curve, deviation) of a clamped curve without corners. split_tol: spans are split until the fit is within
    it (None: the original's spans only); max_factor: with split_tol, at most this many times the original's spans."""
    deg, k, P, w = crv
    k = [float(x) for x in k]
    br = sorted(set(k[deg:len(k) - deg]))
    n0 = len(br) - 1
    us = _steps(br, CURVE_STEPS)
    Y = _sides(crv, us, axis)
    X, r = _fit_held(k, deg, us, Y, br, w)
    if n0 < len(P) - deg:                               # knots of a higher multiplicity: the hull is offset (Alias)
        H = _offset_hull(crv, axis)
        if H is not None:
            X, r = H, np.linalg.norm(_basis(k, deg, us, w) @ H - Y, axis=1)
    dev = float(r.max()) * abs(dist)
    if split_tol is not None and dev > split_tol and w is None:
        sc = _sc()
        most = min(MAX_SPANS, int(round(n0 * max_factor))) if max_factor is not None else MAX_SPANS
        cur, kn = np.asarray(P, dtype=np.float64) + dist * X, k
        while dev > split_tol and len(br) - 1 < most:
            t = float(us[int(np.argmax(r))])
            br = sorted(br + [t])
            kn = sorted(kn + [t])
            us = _steps(br, CURVE_STEPS)
            S = _sides(crv, us, axis)
            Y = np.array([sc.curve_eval(crv, float(u), 0)[0] for u in us], dtype=np.float64) + dist * S
            o = Y.mean(axis=0)                          # far from the origin: fitted round the curve's middle
            cur, r = _fit_held(kn, deg, us, Y - o, br)
            cur, dev = cur + o, float(r.max())
        k, Q = kn, cur
    else:
        Q = np.asarray(P, dtype=np.float64) + dist * X
    f = (len(P) - deg) / (br[-1] - br[0])               # Alias: the range becomes the number of CVs minus the degree
    k = [(x - br[0]) * f for x in k]
    return (deg, k, [tuple(map(float, q)) for q in Q], None if w is None else [float(x) for x in w]), dev


def _normals_fast(S, us, vs):
    """_normals with the whole grid at once (the same up to rounding: older histories keep the other)."""
    from .convertfit import _slope, basis
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    P = P - P[0, 0]                                     # (20 m from the origin no digits are lost)
    W = np.ones((nu, nv, 1)) if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv, 1)
    H = np.concatenate([P * W, W], axis=2)
    if du < 1 or dv < 1:
        return _normals(S, us, vs)
    Bu, Bv = basis(du, ku, us), basis(dv, kv, vs)
    d, k, Q = _slope(du, ku, H)
    Hu = np.einsum("ujk,vj->uvk", np.tensordot(basis(d, k, us), Q, (1, 0)), Bv)
    d, k, Q = _slope(dv, kv, H.transpose(1, 0, 2))
    Hv = np.einsum("vik,ui->uvk", np.tensordot(basis(d, k, vs), Q, (1, 0)), Bu)
    H0 = np.einsum("ujk,vj->uvk", np.tensordot(Bu, H, (1, 0)), Bv)
    g = H0[..., 3:]
    X = H0[..., :3] / g
    a, b = (Hu[..., :3] - X * Hu[..., 3:]) / g, (Hv[..., :3] - X * Hv[..., 3:]) / g
    c = np.cross(a, b)
    n = np.linalg.norm(c, axis=2)
    good = n > 1e-9 * np.linalg.norm(a, axis=2) * np.linalg.norm(b, axis=2)
    out = c / np.where(good, n, 1.0)[..., None]
    mu, mv = 0.5 * (ku[0] + ku[-1]), 0.5 * (kv[0] + kv[-1])
    for i, j in np.argwhere(~good):                     # the normal just inside
        out[i, j] = _normals(S, [us[i] + 1e-4 * (mu - us[i])], [vs[j] + 1e-4 * (mv - vs[j])])[0, 0]
    return _at_poles(S, us, vs, out)


def _at_poles(S, us, vs, N):
    """The normals N on the grid with those of a side closed to a point put right: rounding leaves such a side a little long, so that the
    normal there came out as any direction (until 2026-12-26: offsets of domes were millimetres off). Taken just inside, and one for the whole
    side where they agree (the point stays one point; not at the tip of a cone)."""
    nu, nv = S[4], S[5]
    P = np.asarray(S[6], dtype=np.float64).reshape(nu, nv, 3)
    size = float(np.linalg.norm(np.ptp(P.reshape(-1, 3), axis=0)))
    for d, i in ((0, 0), (0, -1), (1, 0), (1, -1)):
        k, ts = S[2 + d], (us, vs)[d]
        if float(np.linalg.norm(np.ptp(np.take(P, i, axis=d), axis=0))) > 1e-9 * size or abs(ts[i] - k[i]) > 1e-12 * (k[-1] - k[0]):
            continue
        t = [k[i] + 1e-6 * (k[-1 if i == 0 else 0] - k[i])]
        row = _normals(S, t, vs)[0] if d == 0 else _normals(S, us, t)[:, 0]
        if float(np.ptp(row, axis=0).max()) <= 1e-4:
            m = row.mean(axis=0)
            row = np.repeat((m / np.linalg.norm(m))[None], len(row), axis=0)
        N[(i, slice(None)) if d == 0 else (slice(None), i)] = row
    return N


def _normals(S, us, vs):
    (u0, u1), (v0, v1) = (us[0], us[-1]), (vs[0], vs[-1])

    def at(D):
        _p, a, b = D
        c = np.cross(a, b)
        n = float(np.linalg.norm(c))
        return c / n if n > 1e-9 * float(np.linalg.norm(a) * np.linalg.norm(b)) and n > 0 else None
    out = np.zeros((len(us), len(vs), 3))
    D = dense.frames(S, [(u, v) for u in us for v in vs]).reshape(len(us), len(vs), 3, 3)
    a, b = D[:, :, 1], D[:, :, 2]
    c = np.cross(a, b)
    n, na, nb = (np.sqrt((x * x).sum(axis=2)) for x in (c, a, b))
    good = (n > 1e-9 * (na * nb)) & (n > 0)
    out[good] = c[good] / n[good][:, None]
    for i, j in np.argwhere(~good):                     # an edge closed to a point: the normal just inside
        u, v = us[i], vs[j]
        c = at(dense.frames(S, [(u + 1e-4 * (0.5 * (u0 + u1) - u), v + 1e-4 * (0.5 * (v0 + v1) - v))])[0])
        if c is None:
            raise ValueError("the surface has no normal at a sample point")
        out[i, j] = c
    return _at_poles(S, us, vs, out)


CREASE = 1.0 - 1e-6              # degrees: Alias 2027.1 cuts a surface at a crease of 1.0, not at 0.95


def crease_places(S):
    """[parameters in U, in V] where Alias cuts a surface before it offsets it."""
    from .filletkink import kinks
    return [list(t) for t in kinks(_sc(), S, CREASE)]


class TrimmedAway(ValueError):
    """Nothing of a side of a crease is left inside the trim."""


def crease_now(S, places, piece):
    """(places, piece) on the surface as it is now: its direction can have been reversed or U and V exchanged since they were stored, or
    its parameters are others. ValueError when it has other creases."""
    now = crease_places(S)
    n = [len(t) for t in places]
    ends = [(float(S[2 + d][0]), float(S[2 + d][-1])) for d in (0, 1)]
    for swap in (False, True):
        P, at, m = (places[::-1], piece[::-1], n[::-1]) if swap else (places, piece, n)
        if m != [len(t) for t in now]:
            continue
        for fu in (False, True):
            for fv in (False, True):
                was = [sorted(sum(e) - t for t in ts) if f else list(ts) for ts, e, f in zip(P, ends, (fu, fv))]
                if all(abs(a - b) <= 1e-6 * (e[1] - e[0]) for x, y, e in zip(was, now, ends) for a, b in zip(x, y)):
                    return now, [m[d] - at[d] if f else at[d] for d, f in enumerate((fu, fv))]
    if n == [len(t) for t in now]:
        return now, list(piece)
    raise ValueError("the surface has other creases now: run Offset again")


def crease_piece(S, places, piece, loops=None):
    """(the piece (i, j) of a surface cut at its creases, its trim loops); ValueError when the surface has no such cut any more,
    TrimmedAway when nothing of the piece is left inside the trim."""
    from .filletkink import _clip, _cut
    if any([float(x) for x in S[2 + d]].count(float(t)) < S[d] for d in (0, 1) for t in places[d]):
        places, piece = crease_now(S, places, piece)
    for d in (0, 1):
        ts = [float(t) for t in places[d]]
        k = [float(x) for x in S[2 + d]]
        if ts:
            S = _cut((*S[:2], *([k, S[3]] if d == 0 else [S[2], k]), *S[4:]), d, ts)[piece[d]]
            if loops:
                loops = [q for q in (_clip(lp, d, S[2 + d][0], S[2 + d][-1]) for lp in loops) if q]
                if not loops:
                    raise TrimmedAway("this side of the crease is trimmed away")
    return S, loops


HIDDEN = "sc_trimmed_away"       # on a side's offset that is hidden because its side is trimmed away


def show_side(ob, there):
    """History: the offset of a side that is trimmed away is hidden (its CVs and what is drawn of it), and shown again when the side is back."""
    from . import display_child
    from .switches import set_hidden
    both = [o for o in (ob, display_child(ob)) if o is not None]
    try:
        if not there and not ob.hide_get():
            for o in both:
                set_hidden(o, True)
            ob[HIDDEN] = True
        elif there and HIDDEN in ob:
            for o in both:
                set_hidden(o, False)
            del ob[HIDDEN]
    except RuntimeError:                                # not in this view layer
        pass


def offset_surface(S, dist, tol=None, factor=None, by_error=False):
    """(offset surface, deviation): the original's degrees, knots and weights. tol given (Max. Spans Factor above 1, Explicit Control off):
    while a sample is farther than tol off, the span it lies in is halved, one at a time, up to factor x the original's spans each way (None:
    no such limit); Alias 2027.1 fits the refined surface by the same rule (exact) and halves the same span; which of the two directions was found
    only in part (alias_check/OFFSET_2027.md). by_error: the one along whose line through the worst sample the errors are smaller (root mean
    square), but not one with more than MOST_AHEAD times the other's spans. Else (older histories): the one in which the piece is longer."""
    if tol is not None:
        from . import sc
        from .surfedit import surface_insert
        first = [len(set(k)) - 1 for k in S[2:4]]
        most = [MAX_SPANS if factor is None else max(int(round(n * factor)), 1) for n in first]
        seen = {}
        while True:
            out, dev, (u, v), means = _offset_fit(S, dist, seen, by_error)
            if dev <= tol:
                return out, dev
            cuts = []
            for x, k in ((u, S[2]), (v, S[3])):
                b = sorted(set(float(t) for t in k))
                j = min(max(int(np.searchsorted(b, x + 1e-9 * (b[-1] - b[0]))) - 1, 0), len(b) - 2)
                if by_error and j and abs(x - b[j]) <= 1e-9 * (b[-1] - b[0]) and float(np.float32(b[j])) < b[j]:
                    j -= 1                      # (Alias: a sample on a knot that single precision rounds down lies in the span before it)
                cuts.append((b[j], b[j + 1]))
            if by_error:
                n = [len(set(k)) - 1 for k in S[2:4]]
                way = 1 if n[0] > MOST_AHEAD * n[1] else 0 if n[1] > MOST_AHEAD * n[0] else int(means[1] <= means[0] * (1.0 + 1e-9))
            else:
                sides = [[(t, v) for t in np.linspace(*cuts[0], 9)], [(u, t) for t in np.linspace(*cuts[1], 9)]]
                size = [np.linalg.norm(np.diff(sc.surface_eval(S, [tuple(map(float, q)) for q in L])[0], axis=0), axis=1).sum() for L in sides]
                way = int(size[1] >= size[0])
            if len(set(S[2 + way])) - 1 >= most[way] or cuts[way][1] - cuts[way][0] < (SMALLEST_NOW if by_error else SMALLEST) * (S[2 + way][-1] - S[2 + way][0]):
                return out, dev
            S = surface_insert(S, "UV"[way], 0.5 * sum(cuts[way]))
    return _offset_fit(S, dist)[:2]


def _normals_again(S, us, vs, seen):
    """_normals on a grid that has the last one's lines and more: only the new lines are evaluated."""
    if not seen:
        N = _normals(S, us, vs)
    else:
        N = np.empty((len(us), len(vs), 3))
        ou, ov = (np.array([bool(np.min(np.abs(b - x)) < 1e-12 * (b[-1] - b[0])) for x in a]) for a, b in ((us, seen["us"]), (vs, seen["vs"])))
        if ou.sum() != len(seen["us"]) or ov.sum() != len(seen["vs"]):
            N = _normals(S, us, vs)
        else:
            N[np.ix_(ou, ov)] = seen["N"]
            if not ou.all():
                N[~ou] = _normals(S, us[~ou], vs)
            if not ov.all():
                N[np.ix_(ou, ~ov)] = _normals(S, us[ou], vs[~ov])
    seen.update(us=us, vs=vs, N=N)
    return N


def _offset_fit(S, dist, seen=None, first=False):
    """(offset surface on S's own degrees, knots and weights, deviation, (u, v) of the worst sample, the mean squares of the errors along u and
    along v through it). first: of equally bad samples the first one (else as rounding has it)."""
    du, dv, ku, kv, nu, nv, pts, w = S
    ku, kv = [float(x) for x in ku], [float(x) for x in kv]
    if not (_clamped(du, ku) and _clamped(dv, kv)):
        raise ValueError("a closed (periodic) surface: use Surface Offset")
    us = _steps(sorted(set(ku)), du + 1)
    vs = _steps(sorted(set(kv)), dv + 1)
    N = _normals_fast(S, us, vs) if first else _normals(S, us, vs) if seen is None else _normals_again(S, np.asarray(us), np.asarray(vs), seen)
    if w is None or max(w) - min(w) <= 1e-12 * max(w):
        if first:                                       # the same, quicker
            from .convertfit import basis
            Bu, Bv = basis(du, ku, us), basis(dv, kv, vs)
            X = np.tensordot(np.linalg.pinv(Bu), np.tensordot(np.linalg.pinv(Bv), N, (1, 1)), (1, 1))
            F = np.tensordot(Bu, np.tensordot(Bv, X, (1, 1)), (1, 1))
        else:
            Lu, Lv = np.linalg.pinv(basis_matrix(ku, du, us)), np.linalg.pinv(basis_matrix(kv, dv, vs))
            X = np.einsum("iu,uvk,jv->ijk", Lu, N, Lv)
            F = np.einsum("ui,ijk,vj->uvk", basis_matrix(ku, du, us), X, basis_matrix(kv, dv, vs))
    else:
        W = np.asarray(w, dtype=np.float64).reshape(nu, nv)
        A = np.einsum("ui,vj,ij->uvij", basis_matrix(ku, du, us), basis_matrix(kv, dv, vs), W)
        A = A.reshape(len(us) * len(vs), nu * nv)
        A = A / A.sum(axis=1)[:, None]
        X = np.linalg.lstsq(A, N.reshape(-1, 3), rcond=None)[0]
        F = (A @ X).reshape(len(us), len(vs), 3)
        X = X.reshape(nu, nv, 3)
    Q = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3) + dist * X
    E = np.linalg.norm(F - N, axis=2)
    i, j = np.argwhere(E >= E.max() * (1.0 - 1e-7) - 1e-12)[0] if first else np.unravel_index(E.argmax(), E.shape)
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], w), abs(dist) * float(E[i, j]), (us[i], vs[j]), \
        (float((E[:, j] ** 2).mean()), float((E[i] ** 2).mean()))


def _peaks(k, deg):
    """Where each CV's basis function is largest, as Alias 2027.1 takes it: at a hundredth of the function's own range."""
    k = np.asarray(k, dtype=np.float64)
    n = len(k) - deg - 1
    fine = np.unique(np.concatenate([np.linspace(a, b, 401) for a, b in zip(k, k[1:]) if b > a]))
    top = fine[np.argmax(basis_matrix(list(k), deg, fine), axis=0)]
    top[0], top[n - 1] = k[0], k[-1]
    for i in range(1, n - 1):
        ts = np.linspace(k[i], k[i + deg + 1], 101)
        top[i] = ts[np.argmin(np.round(np.abs(ts - top[i]) / (ts[-1] - ts[0]), 9))]
    return top


def _lengths(Bu, Bv, N, U, x, free):
    """Least squares (conjugate gradients) for the lengths x of the CV moves x_ij U_ij where `free`: the offset's part
    along the normals N at the samples is to be 1."""
    push = lambda y: np.einsum("uvk,uvk->uv", np.einsum("ui,ijk,vj->uvk", Bu, y[..., None] * U, Bv, optimize=True), N)
    pull = lambda r: np.einsum("ijk,ijk->ij", np.einsum("ui,uvk,vj->ijk", Bu, r[..., None] * N, Bv, optimize=True),
                               U) * free
    x = x.copy()
    r = pull(1.0 - push(x))
    p, rr = r.copy(), float((r * r).sum())
    first = rr
    for _ in range(4 * int(free.sum()) + 20):
        if rr <= 1e-26 * max(first, 1e-300) or rr < 1e-28:
            break
        q = push(p)
        a = rr / max(float((q * q).sum()), 1e-300)
        x += a * p
        r = pull(1.0 - push(x))
        new = float((r * r).sum())
        p, rr = r + (new / rr) * p, new
    return x


def offset_surface_nuv(S, dist):
    """(offset surface, deviation) with Normal Mode NUV: every CV moves along the surface's normal where its basis
    functions are largest. As Alias 2027.1: the directions, the corners (by the distance) and the CVs next to an end of
    an edge (so far that the offset keeps the end's tangent plane). The lengths farther in are least squares on the
    distance along the normals; Alias' rule for them is not known (up to 0.9 mm from its CVs at 10 mm)."""
    du, dv, ku, kv, nu, nv, pts, w = S
    ku, kv = [float(x) for x in ku], [float(x) for x in kv]
    if not (_clamped(du, ku) and _clamped(dv, kv)):
        raise ValueError("a closed (periodic) surface: use Surface Offset")
    U = _normals(S, _peaks(ku, du), _peaks(kv, dv))
    us, vs = _steps(sorted(set(ku)), du + 1), _steps(sorted(set(kv)), dv + 1)
    N = _normals(S, us, vs)
    Bu, Bv = basis_matrix(ku, du, us), basis_matrix(kv, dv, vs)
    if w is not None and max(w) - min(w) > 1e-12 * max(w):      # rational: the offset keeps the weights
        W = np.asarray(w, dtype=np.float64).reshape(nu, nv)
        den = np.einsum("ui,ij,vj->uv", Bu, W, Bv)
    else:
        W, den = np.ones((nu, nv)), np.ones((len(us), len(vs)))
    x, free = np.ones((nu, nv)), np.zeros((nu, nv), dtype=bool)
    tip = lambda a, b: 1.0 / max(float(a @ b), 0.1)
    for i in (0, nu - 1):
        for j, e in ((1, 0), (nv - 2, nv - 1)):
            if 0 < j < nv - 1:
                x[i, j] = tip(U[i, j], U[i, e])
        free[i, 2:nv - 2] = True
    for j in (0, nv - 1):
        for i, e in ((1, 0), (nu - 2, nu - 1)):
            if 0 < i < nu - 1:
                x[i, j] = tip(U[i, j], U[e, j])
        free[2:nu - 2, j] = True
    G = N / den[..., None]                                      # (the weights taken to the samples' side)
    WU = W[..., None] * U
    if free.any():                                              # the edges first, each by itself
        for i, row in ((0, 0), (nu - 1, len(us) - 1)):
            x[i:i + 1] = _lengths(np.full((1, 1), 1.0), Bv, G[row:row + 1], WU[i:i + 1], x[i:i + 1], free[i:i + 1])
        for j, col in ((0, 0), (nv - 1, len(vs) - 1)):
            x[:, j:j + 1] = _lengths(Bu, np.full((1, 1), 1.0), G[:, col:col + 1], WU[:, j:j + 1], x[:, j:j + 1],
                                     free[:, j:j + 1])
    free[:] = False
    free[1:nu - 1, 1:nv - 1] = True
    if free.any():
        x = _lengths(Bu, Bv, G, WU, x, free)
    X = x[..., None] * U
    F = np.einsum("ui,ijk,vj->uvk", Bu, W[..., None] * X, Bv) / den[..., None]
    Q = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3) + dist * X
    dev = abs(dist) * float(np.linalg.norm(F - N, axis=2).max())
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], w), dev


def curve_axis(crv, plane, view):
    """The direction the offset plane is square to, on the viewer's side: the view, or with Geometry average the normal
    of the curve's own plane (a straight curve: the view)."""
    v = np.asarray(view, dtype=np.float64)
    if plane == "AVERAGE" and len(crv[2]) >= 3:
        p = np.asarray(crv[2], dtype=np.float64)
        _u, s, vt = np.linalg.svd(p - p.mean(axis=0))
        if s[1] > 1e-9 * max(s[0], 1e-300):
            v = vt[2] if float(vt[2] @ v) >= 0.0 else -vt[2]
    return tuple(map(float, v))


# --------------------------------------------------------------------------- curves with corners, loops

def _plane_axes(axis):
    v = np.asarray(axis, dtype=np.float64)
    v = v / np.linalg.norm(v)
    a = np.eye(3)[int(np.argmin(np.abs(v)))]
    e1 = np.cross(v, a)
    e1 = e1 / np.linalg.norm(e1)
    return e1, np.cross(v, e1), v


def _dom(c):
    return float(c[1][c[0]]), float(c[1][len(c[1]) - c[0] - 1])


def _at(c, u, d=0):
    return np.asarray(_sc().curve_eval(c, float(u), d)[d], dtype=np.float64)


def _segments(crv, cuts):
    """The curve's pieces between its corners, with their own CVs and knots."""
    deg, k, P, w = crv
    k, out, lo = [float(x) for x in k], [], 0
    if any(k.count(u) < deg for u in cuts):             # a corner from CVs on top of each other: no full knot there
        from .curveedit import split_many
        return split_many(crv, cuts)
    for u in list(cuts) + [None]:
        hi = len(P) - 1 if u is None else k.index(u) - 1
        kn = k[lo:hi + deg + 2]
        kn[0], kn[-1] = kn[1], kn[-2]
        out.append((deg, kn, list(P[lo:hi + 1]), None if w is None else list(w[lo:hi + 1])))
        lo = hi
    return out


def _samples(c, per_span=48):
    deg, k = c[0], c[1]
    br = sorted(set(k[deg:len(k) - deg]))
    return _steps(br, 1 if deg == 1 else per_span)


def _crossing(A, B, axis, same=False):
    """(u on A, u on B) where the curves cross, seen along the axis: the crossing nearest A's end and B's start;
    same: where the curve A (= B) crosses itself, the outermost crossing. None without one. Where A's start meets B's
    end (the other corner of a closed curve with two parts) is no crossing."""
    e1, e2, _v = _plane_axes(axis)
    E = np.stack([e1, e2], axis=1)
    ta, tb = _samples(A), _samples(B)
    a = np.array([_at(A, u) for u in ta]) @ E
    b = np.array([_at(B, u) for u in tb]) @ E
    db, hits = np.diff(b, axis=0), []
    for i in (range(len(ta) - 1) if same else range(len(ta) - 2, -1, -1)):
        d = a[i + 1] - a[i]
        j0 = i + 2 if same else 0
        w, g = b[j0:-1] - a[i], db[j0:]
        with np.errstate(divide="ignore", invalid="ignore"):
            den = d[0] * g[:, 1] - d[1] * g[:, 0]
            s = (w[:, 0] * g[:, 1] - w[:, 1] * g[:, 0]) / den
            u = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
        ok = np.where((s >= 0) & (s <= 1) & (u >= 0) & (u <= 1))[0]
        hits += [[ta[i] + s[j] * (ta[i + 1] - ta[i]), tb[j + j0] + u[j] * (tb[j + j0 + 1] - tb[j + j0])]
                 for j in (ok[::-1] if same else ok)]
    (a0, a1), (b0, b1) = _dom(A), _dom(B)
    for hit in hits:
        hit = _crossing_refined(A, B, E, hit)
        if hit[0] > a0 + 1e-9 * (a1 - a0) and hit[1] < b1 - 1e-9 * (b1 - b0):
            return hit
    return None


def _crossing_refined(A, B, E, hit):
    """The crossing near the parameters hit to full precision (E: the plane's axes)."""
    (a0, a1), (b0, b1) = _dom(A), _dom(B)
    for _ in range(30):
        r = (_at(B, hit[1]) - _at(A, hit[0])) @ E
        J = np.stack([_at(A, hit[0], 1) @ E, -(_at(B, hit[1], 1) @ E)], axis=1)
        if abs(np.linalg.det(J)) < 1e-300:
            break
        st = np.linalg.solve(J, r)
        hit = [min(max(hit[0] + st[0], a0), a1), min(max(hit[1] + st[1], b0), b1)]
        if np.abs(st).max() < 1e-14 * max(a1 - a0, b1 - b0, 1e-300):
            break
    return tuple(map(float, hit))


def _cut(c, u, keep_start):
    """The curve up to (or from) the parameter u, its knots kept."""
    from .curveedit import _map_knots, _norm_param
    a, b = _dom(c)
    if keep_start and u >= b - 1e-12 * (b - a) or not keep_start and u <= a + 1e-12 * (b - a):
        return c
    part = _sc().curve_split(c, _norm_param(c, u))[0 if keep_start else 1]
    return _map_knots(part, *((a, u) if keep_start else (u, b)))


def _line(deg, p, q, w):
    return (deg, [0.0] * (deg + 1) + [1.0] * (deg + 1), [tuple(map(float, p + (q - p) * i / deg)) for i in range(deg + 1)],
            None if w is None else [1.0] * (deg + 1))


def _arc(deg, c, p, q, axis, w=None, pieces=None):
    """Pieces of the arc round c from p to q the short way, in degree `deg` (2 at least; w: weights of 1 if not None).
    Without weights, as curve objects hold none: cubic pieces of at most 45 degrees (4e-6 of the radius off the circle),
    quadratic ones of at most 15 (8e-5), or the number asked for."""
    v = np.asarray(axis, dtype=np.float64) / np.linalg.norm(axis)
    a, b = p - c, q - c
    ang = float(np.arctan2(np.cross(a, b) @ v, a @ b))
    n = pieces or max(int(np.ceil(abs(ang) / (np.pi / (4 if deg > 2 else 12)) - 1e-9)), 1)
    out, h = [], ang / n
    turn = lambda x, t: x * np.cos(t) + np.cross(v, x) * np.sin(t) + v * (x @ v) * (1 - np.cos(t))
    for i in range(n):
        r0, r1 = turn(a, i * h), turn(a, (i + 1) * h)
        t0, t1 = np.cross(v, r0), np.cross(v, r1)
        if deg == 2:
            H = [c + r0, c + r0 + np.tan(h / 2) * t0, c + r1]
        else:
            g = 4.0 / 3.0 * np.tan(h / 4)
            H = [c + r0, c + r0 + g * t0, c + r1 - g * t1, c + r1]
        while len(H) - 1 < deg:                         # degree raised
            m = len(H) - 1
            H = [H[0]] + [(j * H[j - 1] + (m + 1 - j) * H[j]) / (m + 1) for j in range(1, m + 1)] + [H[-1]]
        out.append((deg, [0.0] * (deg + 1) + [1.0] * (deg + 1), [tuple(map(float, x)) for x in H],
                    None if w is None else [1.0] * (deg + 1)))
    return out


SHORT_END = 0.15                # loops left in: the ends run on by this part of the distance before they are joined


def _meet_lines(p, t, q, s):
    """The point where the rays p + a t and q - b s meet (a, b >= 0), or None."""
    M = np.stack([t, s], axis=1)
    x, _r, rank, _sv = np.linalg.lstsq(M, q - p, rcond=1e-9)
    if rank < 2 or x[0] < 0.0 or x[1] < 0.0:
        return None
    return 0.5 * ((p + x[0] * t) + (q - x[1] * s))


def _end_dir(c, end):
    P = np.asarray(c[2], dtype=np.float64)
    if end:
        P = P[::-1]
    for x in P[1:]:
        d = (P[0] - x) if end else (x - P[0])
        n = np.linalg.norm(d)
        if n > 1e-12:
            return d / n
    raise ValueError("a piece of the offset has no length")


def _length(c):
    p = np.array([_at(c, u) for u in _samples(c)])
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


def _round(A, B, x, radius, axis, tol):
    """(A, arc pieces, B): the corner where A (at the parameter x[0]) goes over into B (at x[1]) rounded with an arc of
    the radius, tangent to both (Curve Cutting Radius); None if it does not fit between their ends. Alias 2027.1 takes
    the arc's ends a little beside the tangent circle's (its arcs have 0.89 to 1.26 x the radius asked for); here the
    radius and the tangents are exact. The arc's knots are its length over A's mean speed, as Alias."""
    v = np.asarray(axis, dtype=np.float64) / np.linalg.norm(axis)
    turn = float(np.cross(_at(A, x[0], 1), _at(B, x[1], 1)) @ v)
    if turn == 0.0:
        return None
    side = 1.0 if turn > 0 else -1.0                    # the centre lies on the side the corner turns to
    e1, e2, _v = _plane_axes(axis)
    E = np.stack([e1, e2], axis=1)

    def centre(c, u, r):
        """The centre seen from the curve at u, in the plane, and its derivative."""
        p, t, a = (_at(c, u, d) for d in (0, 1, 2)) if c[0] > 1 else (_at(c, u), _at(c, u, 1), np.zeros(3))
        n = np.cross(v, t)
        s = float(np.linalg.norm(n))
        if s < 1e-300:
            return None
        n, dn = n / s, np.cross(v, a)
        return (p + r * side * n) @ E, (t + r * side * (dn - n * (n @ dn)) / s) @ E, t @ E
    (a0, _a1), (_b0, b1) = _dom(A), _dom(B)
    u, steps = np.array(x, dtype=np.float64), 40
    for i in range(1, steps + 1):                       # the radius grown from 0, where the corner itself is the answer
        r, ok = radius * i / steps, False
        for _ in range(30):
            ca, cb = centre(A, u[0], r), centre(B, u[1], r)
            if ca is None or cb is None:
                return None
            J = np.stack([ca[1], -cb[1]], axis=1)
            if abs(np.linalg.det(J)) < 1e-300:
                return None
            st = np.linalg.solve(J, cb[0] - ca[0])
            u = u + st
            if not (a0 < u[0] <= x[0] + 1e-9 and x[1] - 1e-9 <= u[1] < b1):
                return None                             # past an end of the curves
            if np.abs(st).max() < 1e-13 * max(1.0, abs(u[0]), abs(u[1])):
                ok = True
                break
        if not ok or ca[1] @ ca[2] <= 0.0 or cb[1] @ cb[2] <= 0.0:      # (a bend tighter than the radius)
            return None
    n = np.cross(v, _at(A, u[0], 1))
    p, q = _at(A, u[0]), _at(B, u[1])
    c = p + radius * side * n / np.linalg.norm(n)
    q = q + v * float((c - q) @ v)
    a, b = p - c, q - c
    ang = float(np.arctan2(np.cross(a, b) @ v, a @ b))
    if ang * side <= 1e-9:
        return None
    off, power, at = (8e-5, 4, np.pi / 12) if A[0] == 2 else (2.73e-4, 6, np.pi / 2)    # (plain pieces off the circle)
    h = min(at * (tol / (off * radius)) ** (1.0 / power), np.pi / 2)
    L, R = _cut(A, u[0], True), _cut(B, u[1], False)
    arcs = _arc(A[0], c, p, q, axis, A[3], max(int(np.ceil(abs(ang) / h - 1e-9)), 1))
    speed = _length(L) / (_dom(L)[1] - _dom(L)[0])
    s = abs(ang) * radius / len(arcs) / max(speed, 1e-300)
    return L, [(g[0], [x * s for x in g[1]], g[2], g[3]) for g in arcs], R


def _joint(A, B, J, dist, axis, link, cut, fillet=None):
    """(A, pieces between, B) for the offsets A and B of the two sides of the corner J; fillet: see _rounded."""
    deg = A[0]
    pa, pb = np.asarray(A[2][-1], dtype=np.float64), np.asarray(B[2][0], dtype=np.float64)
    ta, tb = _end_dir(A, True), _end_dir(B, False)
    if deg == 1:                                        # polylines: always a sharp corner
        M = np.stack([ta, -tb], axis=1)
        x, _r, rank, _sv = np.linalg.lstsq(M, pb - pa, rcond=1e-9)
        if rank == 2:
            X = tuple(map(float, pa + x[0] * ta))
            return (*A[:2], [*A[2][:-1], X], A[3]), [], (*B[:2], [X, *B[2][1:]], B[3])
        return A, [_line(1, pa, pb, A[3])], B
    if link == "OFF":
        return A, None, B
    if cut:
        x = _crossing(A, B, axis)
        if x is not None:
            return _rounded(A, B, x, axis, fillet)
    if link == "CIRCULAR" and deg >= 2:
        return A, _arc(deg, J, pa, pb, axis, A[3]), B
    X = _meet_lines(pa, ta, pb, tb)
    if X is not None:
        return A, [_line(deg, pa, X, A[3]), _line(deg, X, pb, A[3])], B
    e = SHORT_END * abs(dist)
    p, q = pa + e * ta, pb - e * tb
    return A, [_line(deg, pa, p, A[3]), _line(deg, p, q, A[3]), _line(deg, q, pb, A[3])], B


def _rounded(A, B, x, axis, fillet):
    """A and B cut where they cross (x), with an arc there if fillet = [radius, tolerance, corners it does not fit in]."""
    if fillet and fillet[0] > 0.0 and A[0] > 1:
        r = _round(A, B, x, fillet[0], axis, fillet[1])
        if r is not None:
            return r
        fillet[2] += 1
    return _cut(A, x[0], True), [], _cut(B, x[1], False)


def _join(parts):
    """One curve of pieces that meet end to end (full knots at the joints)."""
    deg = parts[0][0]
    rational = any(c[3] is not None for c in parts)
    k, P, W = [], [], []
    for c in parts:
        a, b = _dom(c)
        o = (k[-1] if k else 0.0) - a
        kn = [float(x) + o for x in c[1]]
        w = list(c[3]) if c[3] is not None else [1.0] * len(c[2])
        if not k:
            k, P, W = kn, list(c[2]), w
        else:
            f = W[-1] / w[0]
            k, P, W = k[:-1] + kn[deg + 1:], P + list(c[2][1:]), W + [x * f for x in w[1:]]
    return (deg, k, P, W if rational else None)


def _cut_loops(c, src, dist, axis, fillet=None):
    """The offset c without the loops it makes where the distance is more than the curve's radius: there its points lie
    nearer to the original than the distance. A loop of the original itself stays."""
    sc = _sc()
    for _ in range(20):
        x = _crossing(c, c, axis, same=True)
        if x is None or x[1] - x[0] < 1e-9 * (_dom(c)[1] - _dom(c)[0]):
            return c
        near = min(float(np.linalg.norm(_at(c, u) - np.asarray(sc.curve_closest(src, tuple(_at(c, u)))[1])))
                   for u in np.linspace(x[0], x[1], 9)[1:-1])
        if near > 0.95 * abs(dist) or _crossing(src, src, axis, same=True) is not None:
            return c
        A, mid, B = _rounded(c, c, x, axis, fillet)
        c = _join([A, *mid, B])
    return c


def build_curves(crv, spec):
    """([offset curves], note): one curve, or with Curve Break Connection Off one for each piece between corners."""
    deg = crv[0]
    if not _clamped(deg, list(crv[1])):
        from .curveedit import offset_curve as tolerance_offset
        from .offsetrule import _OLD, RULE, old_rule
        axis = tuple(-x for x in spec["axis"])          # the same side
        with old_rule(spec.get("rule") != RULE if "tool" in spec else _OLD[0]):
            return [tolerance_offset(crv, spec["distance"], axis, spec["split"])[0]], "closed: as Curve & COS Offset"
    factor = spec.get("max_factor", 1.0) if spec.get("explicit", True) else None
    tol = None if factor is not None and factor <= 1.0 else spec.get("fit", spec["split"])
    dist, axis = spec["distance"], spec["axis"]
    link, cut = spec.get("link", "LINEAR"), spec.get("cut_loops", True)
    fillet = [spec.get("cut_radius", 0.0), 0.01 * spec["split"], 0]
    at = corners(crv)
    a, b = _dom(crv)
    f = (len(crv[2]) - deg) / (b - a)
    segs = _segments(crv, at) if at else [crv]
    fits = []
    for s in segs:
        o = offset_curve(s, dist, axis, tol, factor)[0]
        if at:                                          # the whole curve's knots, scaled as without corners
            from .curveedit import _map_knots
            o = _map_knots(o, 0.0, (_dom(s)[1] - _dom(s)[0]) * f)
        fits.append(o)
    runs = [[fits[0]]]
    joints = [np.asarray(s[2][-1], dtype=np.float64) for s in segs]
    for B, J in zip(fits[1:], joints):
        A, mid, B = _joint(runs[-1][-1], B, J, dist, axis, link, cut, fillet)
        runs[-1][-1] = A
        if mid is None:
            runs.append([B])
        else:
            runs[-1] += mid + [B]
    ends = np.asarray(crv[2][0], dtype=np.float64), np.asarray(crv[2][-1], dtype=np.float64)
    size = float(np.ptp(np.asarray(crv[2], dtype=np.float64), axis=0).max())
    if len(segs) > 1 and np.linalg.norm(ends[0] - ends[1]) < 1e-9 * max(size, 1e-300) \
            and float(_end_dir(segs[-1], True) @ _end_dir(segs[0], False)) < 1.0 - 1.5e-6:
        A, mid, B = _joint(runs[-1][-1], runs[0][0], ends[0], dist, axis, link, cut, fillet)      # a closed curve's own
        runs[-1][-1], runs[0][0] = A, B
        if mid:
            h = len(mid) // 2
            runs[-1] += mid[:h + len(mid) % 2]
            runs[0] = mid[h + len(mid) % 2:] + runs[0]
    out = [_join(r) for r in runs]
    if cut:
        out = [_cut_loops(c, crv, dist, axis, fillet) if deg > 1 else c for c in out]
    return out, f"the Curve Cutting Radius does not fit at {fillet[2]} corner(s), left sharp" if fillet[2] else ""


def build_curve(crv, spec):
    """(offset curve, note) for a curve's history record (its piece, with Curve Break Connection Off)."""
    r, note = build_curves(crv, spec)
    i = spec.get("piece", 0)
    if i >= len(r):
        raise ValueError(f"the offset has {len(r)} piece(s) now (this was number {i + 1})")
    return r[i], note


def update_curve(ob, spec):
    """History: the offset made again from the original."""
    from .curveedit import replace_curve, world
    src = bpy.data.objects.get(spec["curves"][0])
    if src is None:
        raise ValueError("the original curve is missing")
    crv = world(src)
    if spec.get("plane") == "AVERAGE":
        spec = dict(spec, axis=curve_axis(crv, "AVERAGE", spec["axis"]))
    replace_curve(ob, build_curve(crv, spec)[0])


class SURFCORE_OT_object_offset(bpy.types.Operator):
    """Offset (Alias' Object Edit > Offset): an offset copy of the picked curves and surfaces with the original's degree
    and knots; trims and curves on surface are copied with it"""
    bl_idname = "surfcore.object_offset"
    bl_label = "Offset"
    bl_options = {'REGISTER', 'UNDO'}

    plane: EnumProperty(name="Curve Offset Plane", default="VIEW", items=[
        ("AVERAGE", "Geometry average", "Within the curve's own plane"),
        ("VIEW", "Active view", "Within the view plane (Alias default)")])
    distance: FloatProperty(name="Distance", default=0.001, unit='LENGTH', precision=4,
                            description="Alias default 1 mm; curves go to the right of their direction in the view, "
                                        "surfaces along their normal; negative: the other side")
    link: EnumProperty(name="Curve Break Connection", default="LINEAR", items=[
        ("OFF", "Off", "At a corner the offset stays open: separate curves"),
        ("CIRCULAR", "Circular", "An arc round the corner"),
        ("LINEAR", "Linear", "Both sides carried on to a sharp corner (Alias default)")])
    cut_radius: FloatProperty(name="Curve Cutting Radius", default=0.0, min=0.0, unit='LENGTH', precision=4,
                              description="Above 0: an arc of this radius where Curve Loop Cutting cuts, instead of a "
                                          "corner (Alias default 0; not on curves of degree 1)")
    cut_loops: BoolProperty(name="Curve Loop Cutting", default=True,
                            description="Loops the offset makes at inner corners and tight bends are cut off (Alias "
                                        "default)")
    copy_cos: BoolProperty(name="Copy curves on surfaces", default=True,
                           description="The original's curves on surface are copied onto the offset (Alias default)")
    explicit: BoolProperty(name="Explicit Control", default=True,
                           description="The offset keeps the original's number of spans (Alias default); off: more spans "
                                       "until it is within the scene's position tolerance (0.01 mm)")
    max_factor: FloatProperty(name="Max. Spans Factor", default=1.0, min=1.0, max=20.0,
                              description="Explicit Control: at most this many times the original's spans, added only "
                                          "where it is farther off than the scene's position tolerance (1: none)")
    normal_mode: EnumProperty(name="Normal Mode", default="OFF", items=[
        ("OFF", "Off", "Surfaces: the normals fitted on the surface's own CVs (Alias default)"),
        ("NUV", "NUV", "Surfaces: every CV moves along the surface's normal at its own place; the edges' ends keep their "
                       "tangent planes")])
    history: BoolProperty(name="Create History", default=True,
                          description="The offset follows when the original changes (Alias default)")
    sc_view: VIEW_PROP

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "link")
        lay.prop(self, "plane")
        lay.prop(self, "distance")
        row = lay.row()
        row.enabled = self.cut_loops
        row.prop(self, "cut_radius")
        lay.prop(self, "cut_loops")
        lay.prop(self, "copy_cos")
        lay.prop(self, "explicit")
        if self.explicit:
            lay.prop(self, "max_factor")
        lay.prop(self, "normal_mode")
        lay.prop(self, "history")

    def execute(self, context):
        from .curveedit import _cos_surface, new_curve, picked_curves, view_axis, world
        from .surfedit import COS_KEY, _select, copy_cos_to, domain, picked_surfaces, surface_cos
        from .importing import TRIM_KEY
        from . import REPORT_KEY
        from .surftools import BUILD_KEY, make_or_update, surface_world
        from .units import mm_per_unit
        cs = picked_curves(context)
        ss = picked_surfaces(context)
        if not cs and not ss:
            self.report({'INFO'}, "Offset: pick curves or surfaces")
            return {'CANCELLED'}
        split = SPLIT_MM / mm_per_unit(context.scene)
        view = view_axis(self, context)
        made, notes = [], []
        for o in cs:
            if _cos_surface(o) is not None:
                notes.append(f"{o.name}: a curve on surface, use Curve & COS Offset")
                continue
            crv = world(o)
            spec = {"tool": "OBJOFFSET_CURVE", "rule": "ALIAS2027B", "curves": [o.name], "surfaces": [], "distance": self.distance,
                    "plane": self.plane, "axis": list(curve_axis(crv, self.plane, view)), "split": split,
                    "fit": fit_tolerance(context.scene),
                    "explicit": self.explicit, "max_factor": self.max_factor, "link": self.link,
                    "cut_loops": self.cut_loops}
            if self.cut_radius > 0.0:
                spec["cut_radius"] = self.cut_radius
            try:
                res, note = build_curves(crv, spec)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
                continue
            for i, r in enumerate(res):
                ob = new_curve(context, "offset", r, o)
                if self.history:
                    ob[BUILD_KEY] = json.dumps(dict(spec, piece=i) if i else spec)
                made.append(ob)
            if note:
                notes.append(f"{o.name}: {note}")
        from .visual import opposite, set_opposite
        for o in ss:
            spec = {"tool": "OBJOFFSET", "curves": [], "surfaces": [o.name], "distance": self.distance}
            if self.normal_mode != "OFF":
                spec["normal_mode"] = self.normal_mode
            elif not self.explicit or self.max_factor > 1.0:
                spec.update(fit=fit_tolerance(context.scene), max_factor=self.max_factor if self.explicit else None, halve="ERROR")
            S = surface_world(o.name)
            creases = crease_places(S)              # Alias: a surface for each side of a crease, each its exact offset
            pieces = [(i, j) for i in range(len(creases[0]) + 1) for j in range(len(creases[1]) + 1)]
            loops = json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None
            left = list(surface_cos(o)) if self.copy_cos else []
            away = 0
            for p in pieces:
                if len(pieces) > 1:
                    spec = dict(spec, creases=creases, piece=list(p))
                    if loops:
                        try:
                            crease_piece(S, creases, p, loops)
                        except TrimmedAway:
                            away += 1
                            continue
                try:
                    ob = make_or_update(None, spec, "offset", o.users_collection)
                except (ValueError, np.linalg.LinAlgError) as e:
                    self.report({'WARNING'}, f"{o.name}: {e}")
                    continue
                if not self.history:
                    del ob[BUILD_KEY]
                set_opposite(ob, opposite(o))       # Alias: along the geometric normal, shown from the original's side
                made.append(ob)
                if ob.get(REPORT_KEY):
                    notes.append(f"{ob.name}: {ob[REPORT_KEY]}")
                (u0, u1), (v0, v1) = domain(surface_world(ob.name))
                for c in list(left):
                    uv = np.asarray(json.loads(c[COS_KEY])["uv"], dtype=np.float64)
                    if len(pieces) == 1 or (uv.min(axis=0) >= (u0 - 1e-9, v0 - 1e-9)).all() and (uv.max(axis=0) <= (u1 + 1e-9, v1 + 1e-9)).all():
                        copy_cos_to(context, c, ob)
                        left.remove(c)
            if away:
                notes.append(f"{o.name}: {away} side(s) of a crease trimmed away, not offset")
            if left:
                notes.append(f"{o.name}: {len(left)} curve(s) on surface across a crease not copied")
        if made:
            _select(context, made)
        self.report({'INFO'}, f"Offset: {len(made)} object(s)" + ("; " + "; ".join(notes) if notes else ""))
        return {'FINISHED'} if made else {'CANCELLED'}


CLASSES = (SURFCORE_OT_object_offset,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
