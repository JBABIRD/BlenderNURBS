# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Object Editor, after Alias 2027's help; the CV solve compared with Alias 2027.1 (alias_check/OBJECT_EDITOR_2027.md).

Alias' tool clip: "Allows you to reshape curves and surfaces by dragging handles attached to the object." The help page
names the options (Initial boundary constraints: Free / Position / Position and tangent; Create History), control points
added with Shift + middle button and removed with Shift + right button, edges clicked to cycle Free / Position / Tangent /
Curvature, a manipulator per control point (move it, slide it along its tangent, turn and scale the tangent, snap it to an
axis, type values) and the influence buttons (U+ / U- and V+ / V-, curves -Influence / +Influence): "at an edge or curve
end, a control point can affect at most 2 CVs in each direction. In the interior, the limit is the object's degree + 1".

It does not say how the CVs are solved for. The rule (minimum change, as Fowler and Bartels' direct manipulation of
B-splines; Alias' CVs follow it exactly): every control point asks for its place on the object and, unless Hold Tangent is
switched off (Surfcore's own), for its first derivatives there; these are linear in the CVs (rational objects: with their weights kept). The CVs a control point
may move are those whose basis function or its first derivative is not zero at the point (degree + 1 inside, 2 at an edge,
as the help's limits), cut to the influence count (the ones whose Greville abscissae lie nearest), less those an edge
constraint holds. Of all moves of these CVs that meet every request, the one with the smallest sum of squared CV moves is
taken (least squares when no move meets them all: the residual is reported, as the help's "impossible to reshape"). All
other CVs stay where they are, so the shape away from the control points does not change at all.

Edge constraints (surfaces: each edge; curves: each end) hold rows of CVs as they were before the edit: Position the edge
row, Tangent two rows, Curvature three. An edge that lay on another object's edge (curves: end) when its continuity was set
follows that neighbour instead, also after the neighbour moved (the help: "continuity requirements"; plain geometric
meaning, NOT compared with Alias): its rows are solved so that it lies on the neighbour's edge, its cross derivative in the
neighbour's tangent plane, its normal curvature across as the neighbour's, at the Greville abscissae along it. The help:
"The edge is drawn with a color indicating whether the requested continuity has been achieved": edge_report measures it
(Alias' position tolerance 0.01 mm, tangent 0.1 deg; curvature within 1 %, Surfcore's). Initial boundary constraints set
every edge at the start (Free; Position; Position and tangent = Tangent). A closed (periodic) direction has no edges and
stays closed: a CV it holds twice is one unknown.

A control point here: its place (u, v) on the object as 0 .. 1 of the parameter range, how far it was moved (Move, scene
units), its tangent slide (along the unit tangent; surfaces: along the u direction), its tangent (curves: the new direction
of the derivative; surfaces: the new normal of the tangent plane, both derivatives turned with it; zero: as it was), the
tangent scale and the influence counts (0: the most). Control points are kept in Control Points (JSON); the fields below it
change the one numbered Control Point (a number one higher than there are adds one).
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty

from . import rigrecord

ENDS = [("FREE", "Free", "Endpoints or edges can move"),
        ("POSITION", "Position", "Endpoints or edges stay in place"),
        ("TANGENT", "Position and tangent", "Endpoints or edges and the first row of CVs stay in place")]
EDGE_STATES = [("INITIAL", "Initial", "As Initial boundary constraints"), ("FREE", "Free", ""), ("POSITION", "Position", ""),
               ("TANGENT", "Tangent", ""), ("CURVATURE", "Curvature", "")]
LEVEL = {"FREE": 0, "POSITION": 1, "TANGENT": 2, "CURVATURE": 3}
EDGES = ("u0", "u1", "v0", "v1")                     # surfaces: the edges at u start / end, v start / end; curves: u0, u1


# --------------------------------------------------------------------------- the solve (plain numpy, no Blender)

def _basis(knots, deg, t, der):
    from .combinefit import basis
    return basis(knots, deg, [t], der)[0]


def _domain(knots, deg):
    return float(knots[deg]), float(knots[len(knots) - deg - 1])


def param(knots, deg, s):
    """The knot parameter at s (0 .. 1 of the range)."""
    a, b = _domain(knots, deg)
    return a + (b - a) * min(max(float(s), 0.0), 1.0)


def _greville(knots, deg, n):
    k = np.asarray(knots, dtype=float)
    return np.array([k[i + 1:i + deg + 1].mean() if deg else k[i] for i in range(n)])


def _rows_1d(knots, deg, n, t):
    """(N, N') of the n basis functions at t."""
    return _basis(knots, deg, t, 0)[:n], _basis(knots, deg, t, 1)[:n]


def curve_rows(T, s):
    """(R, R'): the rows that give the curve's point and first derivative at s from its CVs (weights kept)."""
    deg, knots, P, w = T
    n = len(P)
    N, D = _rows_1d(knots, deg, n, param(knots, deg, s))
    w = np.ones(n) if w is None else np.asarray(w, dtype=float)
    B, Bd = N * w, D * w
    W, Wd = B.sum(), Bd.sum()
    return B / W, (Bd * W - B * Wd) / (W * W)


def surface_rows(T, u, v):
    """(R, Ru, Rv): rows over the nu * nv CVs (u-major) that give the point and the two first derivatives at (u, v)."""
    du, dv, ku, kv, nu, nv, P, w = T
    Nu, Du = _rows_1d(ku, du, nu, param(ku, du, u))
    Nv, Dv = _rows_1d(kv, dv, nv, param(kv, dv, v))
    w = np.ones(nu * nv) if w is None else np.asarray(w, dtype=float)
    B, Bu, Bv = np.outer(Nu, Nv).ravel() * w, np.outer(Du, Nv).ravel() * w, np.outer(Nu, Dv).ravel() * w
    W, Wu, Wv = B.sum(), Bu.sum(), Bv.sum()
    return B / W, (Bu * W - B * Wu) / (W * W), (Bv * W - B * Wv) / (W * W)


def candidates(knots, deg, n, t, count=0):
    """The CVs (indices along one direction) a control point at t may move: basis or its derivative not zero there (degree
    + 1 inside, 2 at an end), the `count` nearest by Greville abscissa (0: all)."""
    N, D = _rows_1d(knots, deg, n, t)
    idx = [i for i in range(n) if abs(N[i]) > 1e-12 or abs(D[i]) > 1e-12]
    if count and count < len(idx):
        g = _greville(knots, deg, n)
        idx = sorted(sorted(idx, key=lambda i: (abs(g[i] - t), i))[:count])
    return idx


def most_influence(T, kind, s, direction=0):
    """How many CVs a control point at s can move in a direction (the help's limits: 2 at an edge, degree + 1 inside)."""
    if kind == "C":
        deg, knots, P, _w = T
        return len(candidates(knots, deg, len(P), param(knots, deg, s)))
    du, dv, ku, kv, nu, nv = T[:6]
    d, k, n = (du, ku, nu) if direction == 0 else (dv, kv, nv)
    return len(candidates(k, d, n, param(k, d, s)))


def closed(kind, T):
    """Which directions are closed (periodic: the first `degree` CVs again at the end, wrapcv.py): (u,) or (u, v)."""
    from .wrapcv import _wraps
    if kind == "C":
        return (_wraps(T[0], T[1], len(T[2])),)
    return _wraps(T[0], T[2], T[4]), _wraps(T[1], T[3], T[5])


def edge_names(kind, T):
    """The edges (curves: ends) an object has: a closed direction has none."""
    c = closed(kind, T)
    if kind == "C":
        return () if c[0] else EDGES[:2]
    return (() if c[0] else EDGES[:2]) + (() if c[1] else EDGES[2:])


def ties(kind, T):
    """For every CV the first one at its place (a closed direction holds its first `degree` CVs twice): both move alike."""
    c = closed(kind, T)
    if kind == "C":
        n, d = len(T[2]), T[0]
        return np.array([i - (n - d) if c[0] and i >= n - d else i for i in range(n)])
    du, dv, nu, nv = T[0], T[1], T[4], T[5]
    iu = [i - (nu - du) if c[0] and i >= nu - du else i for i in range(nu)]
    iv = [j - (nv - dv) if c[1] and j >= nv - dv else j for j in range(nv)]
    return np.array([iu[i] * nv + iv[j] for i in range(nu) for j in range(nv)])


def edge_rows(kind, T, e, L):
    """The CVs of the first L rows at edge e (curves: end)."""
    if kind == "C":
        n = len(T[2])
        return set(range(min(L, n))) if e == "u0" else set(range(max(n - L, 0), n))
    nu, nv = T[4], T[5]
    if e == "u0":
        return {i * nv + j for i in range(min(L, nu)) for j in range(nv)}
    if e == "u1":
        return {i * nv + j for i in range(max(nu - L, 0), nu) for j in range(nv)}
    if e == "v0":
        return {i * nv + j for i in range(nu) for j in range(min(L, nv))}
    return {i * nv + j for i in range(nu) for j in range(max(nv - L, 0), nv)}


def held(kind, T, edges, linked=()):
    """The CV indices the edge constraints hold. edges: {"u0": level, ...} (0 free .. 3 curvature); a closed direction has
    no edges; `linked` edges follow a neighbour (their rows are solved for, not held)."""
    out = set()
    names = set(edge_names(kind, T)) - set(linked)
    if kind == "C":
        n = len(T[2])
        for e, ends in (("u0", lambda L: range(min(L, n))), ("u1", lambda L: range(max(n - L, 0), n))):
            if e in names:
                out.update(ends(int(edges.get(e, 0))))
        return out
    nu, nv = T[4], T[5]
    for e, L in edges.items():
        L = int(L)
        if e not in names:
            continue
        if e == "u0":
            out.update(i * nv + j for i in range(min(L, nu)) for j in range(nv))
        elif e == "u1":
            out.update(i * nv + j for i in range(max(nu - L, 0), nu) for j in range(nv))
        elif e == "v0":
            out.update(i * nv + j for i in range(nu) for j in range(min(L, nv)))
        elif e == "v1":
            out.update(i * nv + j for i in range(nu) for j in range(max(nv - L, 0), nv))
    return out


def _unit(a):
    a = np.asarray(a, dtype=float)
    n = float(np.linalg.norm(a))
    return a / n if n > 1e-300 else a


def turn(v, a, b):
    """v turned by the rotation that takes the unit vector a to the unit vector b (about a x b)."""
    a, b = _unit(a), _unit(b)
    ax = np.cross(a, b)
    s, c = float(np.linalg.norm(ax)), float(a @ b)
    if s < 1e-12:
        return v.copy() if c > 0 else v - 2 * a * (a @ v)
    ax /= s
    ang = math.atan2(s, c)
    return v * math.cos(ang) + np.cross(ax, v) * math.sin(ang) + ax * (ax @ v) * (1 - math.cos(ang))


def requests(kind, T, point):
    """The rows and the wanted values of one control point: [(row, value (3,))]; and the CV indices it may move."""
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    move = np.asarray(point.get("move", (0, 0, 0)), dtype=float)
    tangent = point.get("tangent")
    tangent = None if tangent is None or float(np.linalg.norm(tangent)) < 1e-12 else np.asarray(tangent, dtype=float)
    scale = float(point.get("scale", 1.0))
    hold = bool(point.get("hold_tangent")) or tangent is not None or abs(scale - 1.0) > 1e-12
    infl = point.get("influence", (0, 0))
    if kind == "C":
        deg, knots = T[0], T[1]
        R, Rd = curve_rows(T, point["u"])
        d0 = Rd @ P
        tgt = R @ P + move + float(point.get("slide", 0.0)) * _unit(d0)
        out = [(R, tgt)]
        if hold:
            out.append((Rd, scale * float(np.linalg.norm(d0)) * (_unit(tangent) if tangent is not None else _unit(d0))))
        free = candidates(knots, deg, len(P), param(knots, deg, point["u"]), int(infl[0]))
        return out, free
    du, dv, ku, kv, nu, nv = T[:6]
    R, Ru, Rv = surface_rows(T, point["u"], point["v"])
    su, sv = Ru @ P, Rv @ P
    tgt = R @ P + move + float(point.get("slide", 0.0)) * _unit(su)
    out = [(R, tgt)]
    if hold:
        n0 = _unit(np.cross(su, sv))
        n1 = _unit(tangent) if tangent is not None else n0
        out += [(Ru, scale * turn(su, n0, n1)), (Rv, scale * turn(sv, n0, n1))]
    cu = candidates(ku, du, nu, param(ku, du, point["u"]), int(infl[0]))
    cv = candidates(kv, dv, nv, param(kv, dv, point["v"]), int(infl[1] if len(infl) > 1 else 0))
    return out, [i * nv + j for i in cu for j in cv]


def _ratio(A):
    """Rows of a point and its derivatives from the weighted basis rows A[(a, b)] (a, b: derivative orders; weights kept)."""
    W = {key: float(x.sum()) for key, x in A.items()}
    R = {(0, 0): A[0, 0] / W[0, 0]}
    for a, b in sorted(A, key=sum):
        if (a, b) == (0, 0):
            continue
        r = A[a, b].copy()                                     # Leibniz: A = R W, so R^(a,b) W = A^(a,b) - sum of the rest
        for i in range(a + 1):
            for j in range(b + 1):
                if (i, j) != (0, 0):
                    r -= math.comb(a, i) * math.comb(b, j) * R[a - i, b - j] * W[i, j]
        R[a, b] = r / W[0, 0]
    return R


def curve_rows2(T, s):
    """(R, R', R''): rows for the curve's point and first two derivatives at s (weights kept)."""
    deg, knots, P, w = T
    n = len(P)
    t = param(knots, deg, s)
    w = np.ones(n) if w is None else np.asarray(w, dtype=float)
    R = _ratio({(d, 0): _basis(knots, deg, t, d)[:n] * w for d in range(3)})
    return R[0, 0], R[1, 0], R[2, 0]


def surface_rows2(T, u, v):
    """{(a, b): row}: the surface's point and derivatives up to the second at (u, v) from its CVs (u-major, weights kept)."""
    du, dv, ku, kv, nu, nv, P, w = T
    tu, tv = param(ku, du, u), param(kv, dv, v)
    Nu = [_basis(ku, du, tu, d)[:nu] for d in range(3)]
    Nv = [_basis(kv, dv, tv, d)[:nv] for d in range(3)]
    w = np.ones(nu * nv) if w is None else np.asarray(w, dtype=float)
    return _ratio({(a, b): np.outer(Nu[a], Nv[b]).ravel() * w for a, b in ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2))})


def edge_samples(kind, T, e):
    """Where an edge is matched to its neighbour: the Greville abscissae along it (0 .. 1); curves: the end."""
    if kind == "C":
        return [0.0 if e == "u0" else 1.0]
    d, k, n = (T[1], T[3], T[5]) if e[0] == "u" else (T[0], T[2], T[4])
    a, b = _domain(k, d)
    return [min(max((g - a) / (b - a), 0.0), 1.0) for g in _greville(k, d, n)]


def edge_uv(e, s):
    return {"u0": (0.0, s), "u1": (1.0, s), "v0": (s, 0.0), "v1": (s, 1.0)}[e]


def _perp(t):
    """Two unit vectors square to the unit vector t and to each other."""
    a = np.eye(3)[int(np.argmin(np.abs(t)))]
    e1 = _unit(np.cross(t, a))
    return np.array([e1, np.cross(t, e1)])


def neighbour_frames(nb):
    """The neighbour's place at each matched parameter: surfaces (point, normal, Su, Sv, Suu, Suv, Svv); curves (point, C', C'')."""
    Tn = tuple(nb["T"])
    Pn = np.asarray(Tn[6] if nb["kind"] == "S" else Tn[2], dtype=float)
    out = []
    for t in nb["t"]:
        if nb["kind"] == "S":
            R = surface_rows2(Tn, t[0], t[1])
            su, sv = R[1, 0] @ Pn, R[0, 1] @ Pn
            out.append((R[0, 0] @ Pn, _unit(np.cross(su, sv)), su, sv, R[2, 0] @ Pn, R[1, 1] @ Pn, R[0, 2] @ Pn))
        else:
            out.append(tuple(r @ Pn for r in curve_rows2(Tn, t[0])))
    return out


def normal_curvature(f, d):
    """The neighbour surface's normal curvature in the direction d (frame f of neighbour_frames)."""
    _p, n, su, sv, suu, suv, svv = f
    dt = d - (d @ n) * n
    a, b = np.linalg.lstsq(np.column_stack([su, sv]), dt, rcond=None)[0]
    return float((a * a * (n @ suu) + 2 * a * b * (n @ suv) + b * b * (n @ svv)) / max(float(dt @ dt), 1e-300))


def edge_places(kind, T, e, nb):
    """What edge_requests looks at along an edge, the same in every round: [(the neighbour's frame, the rows there)]."""
    if kind == "C":
        rows = [curve_rows2(T, s) for s in edge_samples(kind, T, e)]
    else:
        rows = [surface_rows2(T, *edge_uv(e, s)) for s in edge_samples(kind, T, e)]
    return list(zip(neighbour_frames(nb), rows))


def edge_requests(kind, Pnow, e, L, places):
    """The requests of an edge that follows its neighbour (plain geometric meaning, NOT compared with Alias): Position: the
    edge on the neighbour's edge at the matched places; Tangent: the cross derivative in the neighbour's tangent plane (curves:
    along its end tangent); Curvature: besides, the normal curvature across the edge as the neighbour's in that direction
    (curves: the curvature vector). places: edge_places. [(row, directions (q, 3), values (q,))]: directions @ (row @ P) = values."""
    out, I3 = [], np.eye(3)
    for f, R in places:
        if kind == "C":
            R, R1, R2 = R
            p, c1, c2 = f
            t = _unit(c1)
            E = _perp(t)
            out.append((R, I3, p))
            if L >= 2:
                out.append((R1, E, np.zeros(2)))
            if L >= 3:
                kvec = (c2 - (c2 @ t) * t) / max(float(c1 @ c1), 1e-300)
                d = R1 @ Pnow
                out.append((R2, E, E @ kvec * float(d @ d)))
            continue
        c, cc = ((1, 0), (2, 0)) if e[0] == "u" else ((0, 1), (0, 2))
        p, n = f[0], f[1]
        out.append((R[0, 0], I3, p))
        if L >= 2:
            out.append((R[c], n[None], np.zeros(1)))
        if L >= 3:
            d = R[c] @ Pnow
            out.append((R[cc], n[None], np.array([normal_curvature(f, d) * float(d @ d)])))
    return out


def solve(kind, T, points, edges, nbdata=None):
    """The CVs after the control points: (P (n, 3), residual (largest miss of a request), CVs moved). Minimum change:
    among the moves of the free CVs that meet every request, the one with the smallest sum of squared moves. nbdata: {edge:
    {"kind", "T", "t"}} the neighbours edges follow (their matched parameters t, 0 .. 1). A closed direction stays closed."""
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    names = edge_names(kind, T)
    linked = {e: d for e, d in (nbdata or {}).items() if e in names and int(edges.get(e, 0)) > 0}
    if not points and not linked:
        return P.copy(), 0.0, 0
    I3 = np.eye(3)
    reqs, free = [], set()
    for pt in points:
        req, f = requests(kind, T, pt)
        reqs += [(r, I3, v) for r, v in req]
        free.update(f)
    for e in linked:
        free.update(edge_rows(kind, T, e, int(edges[e])))
    rep = ties(kind, T)
    stay = {int(rep[i]) for i in held(kind, T, edges, linked)}
    cols = sorted({int(rep[i]) for i in free} - stay)
    where = {c: j for j, c in enumerate(cols)}
    n = len(P)
    out = P.copy()
    rounds = 3 if any(int(edges[e]) >= 3 for e in linked) else 1     # curvature: |cross derivative| taken from the last round
    places = {e: edge_places(kind, T, e, d) for e, d in linked.items()}

    def all_requests(now):
        return reqs + [r for e in linked for r in edge_requests(kind, now, e, int(edges[e]), places[e])]
    for _ in range(rounds if cols else 0):
        A, b = [], []
        for row, D, val in all_requests(out):
            rc = np.zeros(n)
            np.add.at(rc, rep, row)                            # a CV held twice: one unknown
            A.append(np.kron(rc[cols][None, :], D))
            b.append(np.asarray(val, dtype=float) - D @ (row @ P))     # what each request still wants
        dP, *_ = np.linalg.lstsq(np.vstack(A), np.concatenate(b), rcond=None)   # min-norm (least squares if over-determined)
        dP = dP.reshape(-1, 3)
        out = P.copy()
        for i in range(n):
            j = where.get(int(rep[i]))
            if j is not None:
                out[i] += dP[j]
    miss = max((float(np.abs(D @ (row @ out) - val).max()) for row, D, val in all_requests(out)), default=0.0)
    return out, miss, len(cols)


POSITION_TOL_MM, TANGENT_TOL_DEG = 0.01, 0.1      # Alias' construction tolerances (as surftools); curvature: 1 % (Surfcore's)


def edge_report(kind, T, Tbase, edges, nbdata=None, per_mm=1.0):
    """{edge: (met, gap mm, angle deg, curvature difference relative)} of every edge with a continuity: against the neighbour
    it follows, else against the edge as it was. per_mm: scene units per mm."""
    nbdata = nbdata or {}
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    out = {}
    for e in edge_names(kind, T):
        L = int(edges.get(e, 0))
        if L <= 0:
            continue
        if e in nbdata:
            samples, frames = edge_samples(kind, T, e), neighbour_frames(nbdata[e])
        else:
            samples = edge_samples(kind, T, e) if kind == "C" else list(np.linspace(0, 1, 13))
            Tb = tuple(Tbase)
            Pb = np.asarray(Tb[6] if kind == "S" else Tb[2], dtype=float)
            frames = []
            for s in samples:
                if kind == "C":
                    frames.append(tuple(r @ Pb for r in curve_rows2(Tb, s)))
                else:
                    R = surface_rows2(Tb, *edge_uv(e, s))
                    su, sv = R[1, 0] @ Pb, R[0, 1] @ Pb
                    frames.append((R[0, 0] @ Pb, _unit(np.cross(su, sv)), su, sv, R[2, 0] @ Pb, R[1, 1] @ Pb, R[0, 2] @ Pb))
        gap = ang = dk = 0.0
        for s, f in zip(samples, frames):
            if kind == "C":
                p, c1, c2 = (r @ P for r in curve_rows2(T, s))
                q, d1, d2 = f
                ta, tb = _unit(c1), _unit(d1)
                a_ = math.degrees(math.acos(min(1.0, abs(float(ta @ tb)))))
                ka = (c2 - (c2 @ ta) * ta) / max(float(c1 @ c1), 1e-300)
                kb = (d2 - (d2 @ tb) * tb) / max(float(d1 @ d1), 1e-300)
                kk = float(np.linalg.norm(ka - kb)) / max(float(np.linalg.norm(kb)), float(np.linalg.norm(ka)), 1e-300)
                kk = 0.0 if max(float(np.linalg.norm(ka)), float(np.linalg.norm(kb))) * per_mm < 1e-9 else kk
            else:
                R = surface_rows2(T, *edge_uv(e, s))
                p = R[0, 0] @ P
                n = _unit(np.cross(R[1, 0] @ P, R[0, 1] @ P))
                c, cc = ((1, 0), (2, 0)) if e[0] == "u" else ((0, 1), (0, 2))
                d = R[c] @ P
                q, m = f[0], f[1]
                a_ = math.degrees(math.acos(min(1.0, abs(float(n @ m)))))
                ka = float(m @ (R[cc] @ P)) / max(float(d @ d), 1e-300)
                kb = normal_curvature(f, d)
                kk = abs(ka - kb) / max(abs(ka), abs(kb), 1e-300)
                kk = 0.0 if max(abs(ka), abs(kb)) * per_mm < 1e-9 else kk     # both flat (< 1e-9 / mm)
            gap, ang, dk = max(gap, float(np.linalg.norm(p - q)) / per_mm), max(ang, a_), max(dk, kk)
        met = gap <= POSITION_TOL_MM and (L < 2 or ang <= TANGENT_TOL_DEG) and (L < 3 or dk <= 0.01)
        out[e] = (met, gap, ang, dk)
    return out


# --------------------------------------------------------------------------- the operator

def parse_points(text):
    """The control points of the Control Points text (JSON list of dicts); ValueError."""
    if not text.strip():
        return []
    try:
        pts = json.loads(text)
    except ValueError:
        raise ValueError("Control Points is not a JSON list") from None
    if not isinstance(pts, list) or not all(isinstance(p, dict) and "u" in p for p in pts):
        raise ValueError("Control Points: a list of {\"u\": .., \"v\": .., \"move\": [x, y, z], ...}")
    for i, p in enumerate(pts, 1):
        for key, size in (("u", 0), ("v", 0), ("slide", 0), ("scale", 0), ("move", 3), ("tangent", 3), ("influence", 2)):
            v = p.get(key)
            if key not in p or v is None and key == "tangent":
                continue
            row = [v] if not size else v if isinstance(v, list) and len(v) == size else [None]
            if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in row):      # (JSON reads NaN and Infinity as numbers)
                raise ValueError(f"Control Points: {key} of point {i} is not " + (f"{size} finite numbers" if size else "a finite number"))
        p.setdefault("v", 0.5)
    return pts


def _kind(ob):
    from . import is_surface
    from .curves import is_sc_curve
    return "S" if is_surface(ob) else "C" if is_sc_curve(ob) else None


def edge_levels(op, kind, T=None):
    init = {"FREE": 0, "POSITION": 1, "TANGENT": 2}[op.endpoints]
    names = edge_names(kind, T) if T is not None else EDGES if kind == "S" else EDGES[:2]
    return {e: init if getattr(op, "edge_" + e) == "INITIAL" else LEVEL[getattr(op, "edge_" + e)] for e in names}


def _norm_param(knots, deg, t):
    a, b = _domain(knots, deg)
    return min(max((float(t) - a) / (b - a), 0.0), 1.0)


def find_neighbour(ob, kind, T, e, per_mm):
    """The object whose edge (curves: end) the edge e of T (the shape before the Object Editor) lies on, within Alias'
    position tolerance: {"name", "t": its matched parameters (0 .. 1)} or None. Surfaces: every matched place on the other
    surface's boundary; curves: an end of the other curve."""
    from . import sc
    from .latticerig import _tuple_of
    from .rigs import _world_points
    tol = POSITION_TOL_MM * per_mm
    P = np.asarray(T[6] if kind == "S" else T[2], dtype=float)
    if kind == "C":
        pts = [curve_rows(T, s)[0] @ P for s in edge_samples(kind, T, e)]
    else:
        pts = [surface_rows(T, *edge_uv(e, s))[0] @ P for s in edge_samples(kind, T, e)]
    pts = np.array(pts)
    lo, hi = pts.min(axis=0) - tol, pts.max(axis=0) + tol
    for o in bpy.context.scene.objects:
        if o == ob or _kind(o) != kind or not o.visible_get():
            continue
        W = _world_points(o)
        if not len(W) or (W.min(axis=0) > hi).any() or (W.max(axis=0) < lo).any():       # the CVs' box holds the object
            continue
        _k, Tn = _tuple_of(o)
        Tn = tuple(Tn)
        if kind == "C":
            Pn = np.asarray(Tn[2], dtype=float)
            for s in (0.0, 1.0):
                if float(np.linalg.norm(curve_rows(Tn, s)[0] @ Pn - pts[0])) <= tol:
                    return {"name": o.name, "t": [[s]]}
            continue
        ts = []
        for p in pts:
            u, v, d = sc.surface_closest(Tn, tuple(map(float, p)))
            u, v = _norm_param(Tn[2], Tn[0], u), _norm_param(Tn[3], Tn[1], v)
            if d > tol or min(u, 1 - u, v, 1 - v) > 1e-6:
                break
            ts.append([u, v])
        else:
            return {"name": o.name, "t": ts}
    return None


def neighbour_data(links):
    """{edge: {"kind", "T", "t"}}: the linked neighbours as they are now (a deleted one: left out)."""
    from .latticerig import _tuple_of
    out = {}
    for e, link in (links or {}).items():
        o = bpy.data.objects.get((link or {}).get("name") or "")
        if o is None or _kind(o) is None:
            continue
        k, Tn = _tuple_of(o)
        out[e] = {"kind": k, "T": tuple(Tn), "t": link["t"]}
    return out


def link_edges(ob, kind, T, edges, links, per_mm):
    """Edges with a continuity and no neighbour looked for yet: look (a found one is kept, also when it moves later; none
    found: {"name": ""})."""
    for e, L in edges.items():
        if int(L) > 0 and e not in links:
            links[e] = find_neighbour(ob, kind, T, e, per_mm) or {"name": "", "t": []}
    return links


class SURFCORE_OT_object_editor(bpy.types.Operator):
    """Object Editor (Alias: Object Edit): reshape curves and surfaces by dragging handles attached to the object"""
    bl_idname = "surfcore.object_editor"
    bl_label = "Object Editor"
    bl_options = {'REGISTER', 'UNDO'}

    endpoints: EnumProperty(name="Initial boundary constraints", items=ENDS, default="FREE",
                            description="Whether the ends or edges stay fixed when the tool starts (Alias' default: Free)")
    create_history: BoolProperty(name="Create History", default=False,
                                 description="Saves construction history for later editing (Query Edit opens the control points again)")
    control_points: StringProperty(name="Control Points", default="", options={'SKIP_SAVE'},
                                   description="The control points (JSON): u, v (0 .. 1 of the parameter range), move [x, y, z], "
                                               "slide, tangent [x, y, z] (curves: direction; surfaces: normal), scale, "
                                               "influence [U, V] (0: the most). Shift + middle button on the object adds one")
    point: IntProperty(name="Control Point", default=0, min=0, options={'SKIP_SAVE'},
                       description="The control point the values below change (1 = the first; one more than there are: a new one; 0: none)")
    u: FloatProperty(name="U", default=0.5, min=0.0, max=1.0, options={'SKIP_SAVE'},
                     description="Where the control point lies on the object (0 .. 1 of the parameter range): the parameter handle")
    v: FloatProperty(name="V", default=0.5, min=0.0, max=1.0, options={'SKIP_SAVE'})
    move: FloatVectorProperty(name="Move", default=(0.0, 0.0, 0.0), size=3, subtype='TRANSLATION', unit='LENGTH', options={'SKIP_SAVE'},
                              description="How far the control point is dragged in space")
    slide: FloatProperty(name="Tangent Slide", default=0.0, unit='LENGTH', options={'SKIP_SAVE'},
                         description="Moves the point along its tangent line (surfaces: along the U direction)")
    hold_tangent: BoolProperty(name="Hold Tangent", default=True, options={'SKIP_SAVE'},
                               description="The tangent at the control point stays as it is, in direction and length (surfaces: both directions); Alias: "
                                           "always. Off: only the place is asked for (on by itself when the tangent is turned or scaled)")
    tangent: FloatVectorProperty(name="Tangent", default=(0.0, 0.0, 0.0), size=3, options={'SKIP_SAVE'},
                                 description="The tangent's new direction (surfaces: the tangent plane's new normal); 0 0 0: as it was")
    tangent_scale: FloatProperty(name="Tangent Scale", default=1.0, min=1e-3, soft_max=10.0, options={'SKIP_SAVE'},
                                 description="Scales the tangent")
    influence_u: IntProperty(name="Influence U", default=0, min=0, max=10, options={'SKIP_SAVE'},
                             description="How many CVs the point controls in U (curves: -Influence / +Influence); 0: the most "
                                         "(2 at an edge, degree + 1 inside)")
    influence_v: IntProperty(name="Influence V", default=0, min=0, max=10, options={'SKIP_SAVE'})
    edge_u0: EnumProperty(name="Edge U Start", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'},
                          description="Clicking an edge cycles Free, Position, Tangent and Curvature (curves: the start)")
    edge_u1: EnumProperty(name="Edge U End", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'},
                          description="(curves: the end)")
    edge_v0: EnumProperty(name="Edge V Start", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'})
    edge_v1: EnumProperty(name="Edge V End", items=EDGE_STATES, default="INITIAL", options={'SKIP_SAVE'})
    simple_mode: BoolProperty(name="Simple Mode", default=False,
                              description="Only the control points are shown: no tangent, slide, parameter or rotation handles "
                                          "and no influence buttons (Alias' preference objecteditor.simple_mode; not compared with Alias)")
    neighbours: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})     # {edge: {"name", "t"}} the neighbours edges follow
    sc_again: rigrecord.again_property()                # Query Edit: the object opened again
    META_KEEP = ("control_points", "point", "u", "v", "move", "slide", "hold_tangent", "tangent", "tangent_scale",
                 "influence_u", "influence_v", "edge_u0", "edge_u1", "edge_v0", "edge_v1", "neighbours")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "endpoints")
        col.prop(self, "create_history")
        col.prop(self, "simple_mode")
        col.separator()
        col.prop(self, "control_points")
        col.prop(self, "point")
        sub = col.column()
        sub.enabled = self.point > 0
        for n in ("u", "v", "move", "slide", "hold_tangent", "tangent", "tangent_scale", "influence_u", "influence_v"):
            sub.prop(self, n)
        col.separator()
        for n in ("edge_u0", "edge_u1", "edge_v0", "edge_v1"):
            col.prop(self, n)

    def point_values(self, context):
        """The numbered control point as the fields give it (move and slide in scene units)."""
        return {"u": self.u, "v": self.v, "move": list(self.move), "slide": self.slide, "hold_tangent": self.hold_tangent,
                "tangent": list(self.tangent), "scale": self.tangent_scale, "influence": [self.influence_u, self.influence_v]}

    def execute(self, context):
        from .latticerig import _tuple_of, _write_tuple
        try:
            pts = parse_points(self.control_points)
            if self.sc_again:
                obs, bases, _shared = rigrecord.load(self.sc_again)
                rigrecord.picks(obs)
                ob, base = obs[0], bases[0]
            else:
                from .prompts import _picked_inputs
                obs = [o for o in _picked_inputs(context) if _kind(o)]
                if not obs:
                    self.report({'INFO'}, "Object Editor: click the curve or surface")
                    return {'CANCELLED'}
                ob = obs[-1]
                base = _tuple_of(ob)
        except ValueError as e:
            self.report({'WARNING'}, f"Object Editor: {e}")
            return {'CANCELLED'}
        kind = base[0]
        T = tuple(base[1])
        if 0 < self.point <= len(pts) + 1:
            vals = self.point_values(context)
            if self.point == len(pts) + 1:
                pts.append(vals)
            else:
                pts[self.point - 1].update(vals)
            self.control_points = json.dumps(pts)
        from .units import mm_per_unit
        per_mm = 1.0 / mm_per_unit(context.scene)
        edges = edge_levels(self, kind, T)
        try:
            links = json.loads(self.neighbours) if self.neighbours.strip() else {}
        except ValueError:
            links = {}
        links = link_edges(ob, kind, T, edges, links if isinstance(links, dict) else {}, per_mm)
        self.neighbours = json.dumps(links)
        nbdata = neighbour_data(links)
        P, miss, nfree = solve(kind, T, pts, edges, nbdata)
        _write_tuple(ob, kind, T, P)
        if self.create_history:
            rigrecord.write(self, "surfcore.object_editor", [ob], [base], {})
        else:
            rigrecord.drop(ob)
        if self.options.is_invoke or self.options.is_repeat or self.sc_again:     # Alias: the control points' handles in the view
            from . import objeditman
            objeditman.setup(ob.name, kind, base, pts, edges, self.point, links=links, simple=self.simple_mode)
            objeditman.start_later()
        T1 = list(T)
        T1[6 if kind == "S" else 2] = [tuple(map(float, p)) for p in P]
        unmet = [e for e, r in edge_report(kind, T1, T, edges, nbdata, per_mm).items() if not r[0]]
        far = miss / per_mm
        if far > 1e-6:
            self.report({'WARNING'}, f"Object Editor: {ob.name}: the control points miss by {far:.4g} mm: too many constraints; "
                                     "remove constraints or add spans or degree to free CVs")
        elif unmet:
            self.report({'WARNING'}, f"Object Editor: {ob.name}: the continuity of edge(s) {', '.join(unmet)} is not met")
        else:
            self.report({'INFO'}, f"Object Editor: {ob.name}, {len(pts)} control point(s), {nfree} CV(s) free")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_object_editor,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
