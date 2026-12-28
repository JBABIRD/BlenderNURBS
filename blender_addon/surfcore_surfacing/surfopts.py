# SPDX-License-Identifier: GPL-3.0-or-later
"""Options of the surface creation tools on their inputs: parts of curves, Rebuild, Skin's Flow Control and Explicit Control, Tangent Angle and
Rail's Sweep Mode View. From Autodesk's public help (Alias 2027 and before) in the plain geometric sense; not compared with Alias."""
import math

import numpy as np


def _domain(crv):
    return float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])


def _ends(sc, crv):
    return [np.array(sc.curve_eval(crv, t, 0)[0]) for t in _domain(crv)]


def curve_part(sc, crv, f0, f1):
    """The part of a curve between the fractions f0 and f1 of its parameter range (shape kept)."""
    if f1 - f0 < 1e-6:
        raise ValueError("the range is empty")
    if f1 < 1.0 - 1e-9:
        crv = sc.curve_split(crv, f1)[0]        # (the pieces are parameterized anew)
        f0 = f0 / f1
    if f0 > 1e-9:
        crv = sc.curve_split(crv, f0)[1]
    return crv


def surface_part(sc, S, edge, f0, f1):
    """The strip of S along its natural edge between the fractions f0 and f1 of that edge's parameter range."""
    d = "v" if edge[0] == "U" else "u"
    if f1 < 1.0 - 1e-9:
        S = sc.surface_split(S, d, f1)[0]
        f0 = f0 / f1
    if f0 > 1e-9:
        S = sc.surface_split(S, d, f0)[1]
    return S


def rebuilt(sc, crv, tol):
    """Rebuild of one input (Alias help: less data, better parameterization, no multi-knots, weights 1): Rebuild Curve's Del multi-knots, then
    Reduce spans with the position tolerance. Returns (curve, largest distance from the input)."""
    from .curveedit import delete_multi_knots, reduce_spans
    from .curves import polynomial
    new = reduce_spans(delete_multi_knots(polynomial(crv)), tol)
    a, b = _domain(crv)
    dev = 0.0
    for t in np.linspace(0.0, 1.0, 65):
        p = np.array(sc.curve_eval(crv, a + (b - a) * t, 0)[0])
        dev = max(dev, float(np.linalg.norm(np.array(sc.curve_closest(new, tuple(p))[1]) - p)))
    return new, dev


def rebuild_inputs(sc, curves, which, notes):
    """The inputs with their numbers in `which` rebuilt."""
    from .fflange import _tol
    from .units import mm_per_unit
    tol = _tol()
    out = list(curves)
    for k in which:
        if k < len(out):
            out[k], dev = rebuilt(sc, out[k], tol)
            if dev > tol:
                notes.append(f"input {k + 1} rebuilt, {dev * mm_per_unit():.3g} mm off")
    return out


# --------------------------------------------------------------------------- Skin

def skin_inputs(sc, items, curves):
    """Surface edges among Skin's inputs turned to run like their neighbour (picked curves keep their direction)."""
    from .curveedit import _reverse_curve
    out = list(curves)

    def against(a, b):
        (a0, a1), (b0, b1) = _ends(sc, a), _ends(sc, b)
        return np.linalg.norm(a0 - b0) + np.linalg.norm(a1 - b1) > np.linalg.norm(a0 - b1) + np.linalg.norm(a1 - b0)
    first = next((k for k, it in enumerate(items) if it[0] == "C"), 0)
    for k in list(range(first - 1, -1, -1)) + list(range(first + 1, len(out))):
        near = out[k + 1] if k < first else out[k - 1]
        if items[k][0] == "E" and against(near, out[k]):
            out[k] = _reverse_curve(out[k])
    return out


def _foot(sc, p, crv, at_end):
    """(fraction, interior?) of the point of crv nearest to p; interior: not at the end in question."""
    a, b = _domain(crv)
    u, q = sc.curve_closest(crv, tuple(map(float, p)))
    e = _ends(sc, crv)
    size = float(np.linalg.norm(e[1] - e[0])) or 1.0
    return (u - a) / (b - a), float(np.linalg.norm(np.array(q) - e[1 if at_end else 0])) > 1e-6 * size


def _cut(sc, crv, f, at_end):
    return curve_part(sc, crv, 0.0, f) if at_end else curve_part(sc, crv, f, 1.0)


def _extended(sc, crv, p, at_end):
    """crv carried on at one end (its polynomial) until p lies square to its new end."""
    from .curveedit import extend_curve
    e = _ends(sc, crv)[1 if at_end else 0]
    length = 1.5 * float(np.linalg.norm(np.asarray(p) - e))
    for _try in range(4):
        ext = extend_curve(crv, at_end, length)[0]
        f, inner = _foot(sc, p, ext, at_end)
        if inner:
            return _cut(sc, ext, f, at_end)
        length *= 2.0
    raise ValueError("Extend does not reach the other curve's end")


def flow_curves(sc, a, b, start, end):
    """Skin's Flow Control (Alias help): two boundary curves that run the same way. CONNECT: the end points are joined (Alias' default). DEFAULT: the
    surface ends at the closest point from one curve's end to the other curve, so the longer one is cut there. EXTEND: the shorter one is carried on
    until it is square to the other's end point."""
    for at_end, how in ((False, start), (True, end)):
        if how == "CONNECT":
            continue
        pa, pb = _ends(sc, a)[1 if at_end else 0], _ends(sc, b)[1 if at_end else 0]
        fb, on_b = _foot(sc, pa, b, at_end)
        fa, on_a = _foot(sc, pb, a, at_end)
        if on_a and on_b:                       # both feet inside (slanting curves): the smaller cut counts
            ca, cb = (1.0 - fa, 1.0 - fb) if at_end else (fa, fb)
            on_a, on_b = ca < cb, cb <= ca
        if on_b:                                # b is the longer one here
            if how == "DEFAULT":
                b = _cut(sc, b, fb, at_end)
            else:
                a = _extended(sc, a, pb, at_end)
        elif on_a:
            if how == "DEFAULT":
                a = _cut(sc, a, fa, at_end)
            else:
                b = _extended(sc, b, pa, at_end)
    return a, b


def explicit_breaks(breaks, spans):
    """Alias 2027.1's breaks for an explicit number of spans (Skin, alias_check/SKIN_2027.md): the curves' own united breaks;
    too many: the one with the shortest two spans beside it goes, again and again; too few: the longest span is halved."""
    b = [float(x) for x in breaks]
    while len(b) - 1 > spans:
        b.pop(min(range(1, len(b) - 1), key=lambda i: b[i + 1] - b[i - 1]))
    while len(b) - 1 < spans:
        i = max(range(len(b) - 1), key=lambda j: b[j + 1] - b[j])
        b.insert(i + 1, 0.5 * (b[i] + b[i + 1]))
    return b


def explicit_skin(sc, S, deg, spans=None, max_spans=None):
    """A ruled skin S (degree 1 across, V) with this degree and number of spans along the curves as Alias 2027.1: the points
    at the Greville parameters of the new knots are met exactly. max_spans: S' own spans, fewer when there are more (a lower degree
    than S': as many as the tolerance needs, by skin_build; Alias' breaks for that were not found)."""
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv, P, w = S
    br = sorted(set(float(x) for x in ku[du:len(ku) - du]))
    n = spans if spans is not None else min(len(br) - 1, max_spans)
    if spans is None and n == len(br) - 1 and deg >= du:       # Max U Spans: the curves exactly, their degree raised
        return S if deg == du else sc.surface_change_degree(S, "u", deg)[0]
    br = explicit_breaks(br, n)
    k = [br[0]] * (deg + 1) + br[1:-1] + [br[-1]] * (deg + 1)
    g = [min(max(sum(k[i + 1:i + deg + 1]) / deg, br[0]), br[-1]) for i in range(len(k) - deg - 1)]
    out = []
    for v in (kv[dv], kv[len(kv) - dv - 1]):
        pts = np.array(sc.surface_eval(S, [(u, float(v)) for u in g])[0], dtype=np.float64)
        out.append(np.linalg.solve(basis_matrix(k, deg, g), pts))
    Q = np.stack(out, axis=1)
    return (deg, 1, k, list(kv), len(g), 2, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)


def skin_build(sc, curves, spec):
    """Skin with edges, Flow Control, Modify Range, Explicit Control and Bezier surfaces. Returns (surface, note)."""
    from . import surftools as st
    from .fflange import _tol
    from .units import mm_per_unit
    notes = []
    if spec.get("range") and len(curves) == 2:
        curves = [curve_part(sc, c, *r) for c, r in zip(curves, spec["range"])]
    if spec.get("flow") and len(curves) == 2:
        curves = flow_curves(sc, curves[0], curves[1], *spec["flow"])
    S = skin_open(sc, curves, spec)
    ex, crown = spec.get("explicit"), spec.get("crown")
    ruled = S[1] == 1 and S[5] == 2
    if ex:
        full, tol = S, _tol()
        dv, sv = (1, 1) if ruled else (ex["deg_v"], ex["spans_v"])
        if ruled and spec.get("rule") == "ALIAS2027" and ("spans_u" in ex or ex["deg_u"] >= full[0]):
            S = explicit_skin(sc, full, ex["deg_u"], ex.get("spans_u"), ex.get("max_spans"))
            dev = st._deviation(sc, full, S, 41)
        else:
            for su in ([ex["spans_u"]] if "spans_u" in ex else range(1, ex["max_spans"] + 1)):
                S = sc.surface_rebuild(full, ex["deg_u"], dv, su, sv)
                dev = st._deviation(sc, full, S, 41)
                if dev <= tol:
                    break
        if dev > tol:
            notes.append(f"the curves are met within {dev * mm_per_unit():.3g} mm (Explicit Control)")
    if crown:
        S = st.crown_surface(S, crown, sc=sc, skin=True) if spec.get("rule") == "ALIAS2027" else st.crown_surface(S, crown)
    if ex and ruled:                            # across: exact, the ruling (or crown) at the degree and spans asked for
        if S[1] < ex["deg_v"]:
            S = sc.surface_change_degree(S, "v", ex["deg_v"])[0]
        a, b = float(S[3][0]), float(S[3][-1])
        for i in range(1, ex["spans_v"]):
            S = sc.surface_insert_knot(S, "v", a + (b - a) * i / ex["spans_v"])
    if "bezier" in spec:
        parts = sc.surface_to_bezier(S)
        if spec["bezier"] >= len(parts):
            raise ValueError(f"the skin has {len(parts)} Bezier surfaces now (this was number {spec['bezier'] + 1})")
        S = parts[spec["bezier"]]
    return S, "; ".join(notes)


# --------------------------------------------------------------------------- continuity Tangent Angle (Square, Rail Surface)

def _edge_frame(sc, S, se, M, fs):
    """At the fractions fs along S's edge se: S's derivative along the edge and into S, and the neighbour M's normal (turned so that it is the
    same side all along) and outward direction square to the edge."""
    u0, u1, v0, v1 = S[2][S[0]], S[2][-S[0] - 1], S[3][S[1]], S[3][-S[1] - 1]
    T, D, N, O = [], [], [], []
    for f in fs:
        u, v = {"U0": (u0, v0 + (v1 - v0) * f), "U1": (u1, v0 + (v1 - v0) * f),
                "V0": (u0 + (u1 - u0) * f, v0), "V1": (u0 + (u1 - u0) * f, v1)}[se]
        G = sc.surface_derivs(S, float(u), float(v), 1)
        p, su, sv = np.array(G[0][0]), np.array(G[1][0]), np.array(G[0][1])
        t, d = (sv, su) if se[0] == "U" else (su, sv)
        d = d if se[1] == "0" else -d
        a, b, _d = sc.surface_closest(M, tuple(map(float, p)))
        H = sc.surface_derivs(M, a, b, 1)
        n = np.cross(np.array(H[1][0]), np.array(H[0][1]))
        n /= np.linalg.norm(n) or 1.0
        if N and float(n @ N[-1]) < 0:
            n = -n
        t = t / (np.linalg.norm(t) or 1.0)
        o = np.cross(n, t)
        mid = np.array(sc.surface_eval(M, [(0.5 * (M[2][0] + M[2][-1]), 0.5 * (M[3][0] + M[3][-1]))])[0][0])
        if not O:
            o = -o if float(o @ (mid - p)) > 0 else o
        elif float(o @ O[-1]) < 0:
            o = -o
        T.append(t)
        D.append(d)
        N.append(n)
        O.append(o)
    return np.array(T), np.array(D), np.array(N), np.array(O)


def edge_angles(sc, S, se, M, fs):
    """Angle in degrees between S and the continued neighbour M at the fractions fs along S's edge (0: tangent)."""
    _T, D, N, O = _edge_frame(sc, S, se, M, fs)
    return np.degrees(np.arctan2(np.einsum("ij,ij->i", D, N), np.einsum("ij,ij->i", D, O)))


def angle_goal(sc, S, se, M):
    """The angles at the two ends of the edge, as the boundaries there leave it (Alias: the tool calculates them and blends between)."""
    a, b = edge_angles(sc, S, se, M, [0.0, 1.0])
    return float(a), float(a + (b - a + 180.0) % 360.0 - 180.0)


def tangent_angle(sc, S, se, M, goal, tol_deg=0.02):
    """S with its second CV row at edge se placed so that it leaves the neighbour M at the angle goal[0] .. goal[1] (linear along the edge). The end
    boundaries stay: the row's end CVs are where they were. Degree and knots along the edge are raised as far as that needs (at most 64 spans)."""
    from .curveedit import basis_matrix
    from .surftools import _transposed, snap_knots
    along = "v" if se[0] == "U" else "u"
    d = S[1] if along == "v" else S[0]
    if d < 3:
        S = snap_knots(sc.surface_change_degree(S, along, 3)[0])
        d = 3
    th = np.radians(np.asarray(goal, dtype=np.float64))
    while True:
        kn = [float(x) for x in (S[3] if along == "v" else S[2])]
        fs = np.linspace(0.0, 1.0, 12 * (len(set(kn)) - 1) + 1)
        T, D, N, O = _edge_frame(sc, S, se, M, fs)
        side = D - np.einsum("ij,ij->i", D, T)[:, None] * T
        lg, sl = np.linalg.norm(side, axis=1), np.einsum("ij,ij->i", D, T)
        mix = lambda q: q[0] + (q[-1] - q[0]) * fs              # noqa: E731
        ang = mix(th)
        R = mix(lg)[:, None] * (np.cos(ang)[:, None] * O + np.sin(ang)[:, None] * N) + mix(sl)[:, None] * T
        A = basis_matrix(kn, d, kn[0] + (kn[-1] - kn[0]) * fs)
        C = np.zeros((A.shape[1], 3))
        C[0], C[-1] = D[0], D[-1]
        C[1:-1] = np.linalg.lstsq(A[:, 1:-1], R - np.outer(A[:, 0], C[0]) - np.outer(A[:, -1], C[-1]), rcond=None)[0]
        bad = np.linalg.norm(A @ C - R, axis=1) / np.maximum(np.linalg.norm(R, axis=1), 1e-300) > math.radians(tol_deg)
        br = sorted(set(kn))
        if not bad.any() or len(br) > 64:
            break
        at = kn[0] + (kn[-1] - kn[0]) * fs
        for lo, hi in zip(br, br[1:]):
            if bad[(at >= lo) & (at <= hi)].any():
                S = sc.surface_insert_knot(S, along, 0.5 * (lo + hi))
    X = S if along == "v" else _transposed(S)                   # the edge is now U0 / U1 of X
    p, k = X[0], X[2]
    P = np.asarray(X[6], dtype=np.float64).reshape(X[4], X[5], 3).copy()
    if se[1] == "0":
        P[1] = P[0] + C * (k[p + 1] - k[1]) / p
    else:
        P[-2] = P[-1] + C * (k[-2] - k[-p - 2]) / p
    X = (*X[:6], [tuple(map(float, q)) for q in P.reshape(-1, 3)], None)
    return X if along == "v" else _transposed(X)


# --------------------------------------------------------------------------- Rail Surface: Sweep Mode View

def rail_view(sc, prof, rail, normal, end_scale=1.0, tp=None):
    """Sweep Mode View (Alias help: the generation curve turns only within one plane, so the angle seen in that view stays): about the plane's normal,
    by the angle the rail's tangent turns in the plane from the pivot (the rail point nearest the profile). As Natural, sections at the rail's
    Greville parameters are interpolated on the rail's knots. U the profile, V the rail."""
    from .curveedit import basis_matrix
    pd, pk, pp, pw = prof
    rd, rk, rp, rw = rail
    n = np.asarray(normal, dtype=np.float64)
    if np.linalg.norm(n) < 1e-12:
        raise ValueError("Sweep Mode View: the view plane's vector has no length")
    if rw is not None:
        raise ValueError("Sweep Mode View: a rational rail is not supported")
    n = n / np.linalg.norm(n)
    e1 = np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    t0, t1 = _domain(rail)
    g = np.array([sum(rk[j + 1:j + rd + 1]) / rd for j in range(len(rp))])

    def turn(ts):
        d = np.array([sc.curve_eval(rail, float(t), 1)[1] for t in ts])
        x, y = d @ e1, d @ e2
        if np.min(np.hypot(x, y)) < 1e-9 * np.max(np.linalg.norm(d, axis=1)):
            raise ValueError("Sweep Mode View: the rail runs square to the view plane")
        return np.unwrap(np.arctan2(y, x))
    C = np.asarray(pp, dtype=np.float64)
    if tp is None:
        tp, o = sc.curve_closest(rail, tuple(map(float, C[0])))
    else:                                       # the rail pivot (Sweep Pivot On / Off Curve)
        o = sc.curve_eval(rail, float(tp), 0)[0]
    fine = np.unique(np.concatenate([np.linspace(t0, t1, 400), g, [tp]]))
    phi = turn(fine)
    X = C - np.array(o)
    h = (X @ n)[:, None] * n
    f, w = X - h, np.cross(n, X)
    rows = []
    for t in g:
        a = float(np.interp(t, fine, phi) - np.interp(tp, fine, phi))
        s = 1.0 + (float(end_scale) - 1.0) * (t - t0) / (t1 - t0)
        rows.append(np.array(sc.curve_eval(rail, float(t), 0)[0]) + s * (h + f * math.cos(a) + w * math.sin(a)))
    Y = np.array(rows)
    Q = np.linalg.solve(basis_matrix(list(rk), rd, g), Y.reshape(len(g), -1)).reshape(Y.shape).transpose(1, 0, 2)
    W = None if pw is None else [float(x) for x in pw for _j in g]
    return (pd, rd, list(pk), list(rk), len(pp), len(rp), [tuple(map(float, q)) for q in Q.reshape(-1, 3)], W)


# --------------------------------------------------------------------------- Rail Surface: two generation curves on one rail

def compatible_pair(sc, a, b):
    """Two curves brought to one degree and one knot vector on 0..1 (degree raised, knots inserted: shapes kept)."""
    def unit(c):
        k = [float(x) for x in c[1]]
        return (c[0], [(x - k[0]) / (k[-1] - k[0]) for x in k], c[2], c[3])
    ua, ub = unit(a), unit(b)
    d = max(ua[0], ub[0])
    ua, ub = (unit(sc.curve_change_degree(c, d)[0]) if c[0] < d else c for c in (ua, ub))

    def missing(c, o):
        have, out = list(c[1][d + 1:-d - 1]), []
        for x in o[1][d + 1:-d - 1]:
            j = next((j for j, y in enumerate(have) if abs(x - y) < 1e-9), None)
            if j is None:
                out.append(x)
            else:
                del have[j]
        return out
    ma, mb = missing(ua, ub), missing(ub, ua)
    for t in ma:
        ua = unit(sc.curve_insert_knot(ua, t))
    for t in mb:
        ub = unit(sc.curve_insert_knot(ub, t))
    return ua, (ub[0], list(ua[1]), ub[2], ub[3])


def _homogeneous(S):
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    W = np.ones((nu, nv)) if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    return np.concatenate([P * W[..., None], W[..., None]], axis=2)


def _reverse_v(S):
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)[:, ::-1]
    W = None if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)[:, ::-1]
    kv = [float(x) for x in kv]
    return (du, dv, list(ku), [kv[0] + kv[-1] - x for x in reversed(kv)], nu, nv, [tuple(map(float, q)) for q in P.reshape(-1, 3)],
            None if W is None else [float(x) for x in W.reshape(-1)])


def gen_blend_weight(x, blend):
    """The second generation curve's share at the fraction x along the rail: x^g with 0.5^g = 1 - Gen. Blend Value (clamped to 0.02 .. 0.98,
    so 0 and 1 still blend), the rule of two rails (build.rs rail2_alias_opts)."""
    b = min(max(float(blend), 0.02), 0.98)
    return np.asarray(x, dtype=np.float64) ** (math.log(1.0 - b) / math.log(0.5))


def rail1_two_gens(sc, sweep, profiles, rail, blend=0.5):
    """Rail Surface with two generation curves on one rail (Alias help: "2 – Blend between a start and end generation curve along the rail
    curves", Gen. Blend Value the place of equal influence): each curve is swept along the whole rail with the chosen Sweep Mode, the first from
    the rail's start, the second backward from its end; the sections at the rail's Greville parameters are blended (the second's share as with
    two rails) and interpolated on the rail's knots, in homogeneous form so rational curves blend too. The result is each generation curve at its
    end of the rail. Not compared with Alias. U the generation curves, V the rail."""
    from .curveedit import _reverse_curve, basis_matrix
    a, b = compatible_pair(sc, profiles[0], profiles[1])
    S1 = sweep(a, rail)
    S2 = _reverse_v(sweep(b, _reverse_curve(rail)))
    same = (S1[0] == S2[0] and S1[1] == S2[1] and S1[4] == S2[4] and S1[5] == S2[5]
            and np.allclose(S1[2], S2[2], atol=1e-9) and np.allclose(S1[3], S2[3], atol=1e-9))
    if not same:
        raise ValueError("two generation curves on one rail: the two sweeps differ in structure")
    du, dv, ku, kv, nu, nv = S1[:6]
    kv = [float(x) for x in kv]
    t0, t1 = kv[dv], kv[-dv - 1]
    g = np.array([sum(kv[j + 1:j + dv + 1]) / dv for j in range(nv)])
    N = basis_matrix(kv, dv, g)
    H1, H2 = _homogeneous(S1), _homogeneous(S2)
    Q1, Q2 = np.einsum('jk,ikc->jic', N, H1), np.einsum('jk,ikc->jic', N, H2)
    s = gen_blend_weight((g - t0) / (t1 - t0), blend)[:, None, None]
    Q = (1.0 - s) * Q1 + s * Q2
    C = np.linalg.solve(N, Q.reshape(nv, -1)).reshape(nv, nu, 4).transpose(1, 0, 2)
    W = C[..., 3]
    P = C[..., :3] / W[..., None]
    rational = S1[7] is not None or S2[7] is not None
    return (du, dv, list(ku), kv, nu, nv, [tuple(map(float, q)) for q in P.reshape(-1, 3)],
            [float(x) for x in W.reshape(-1)] if rational else None)


# --------------------------------------------------------------------------- Rail Surface: Sweep Pivot and Fixed Curve (one rail)

def _moved(crv, d):
    return (crv[0], list(crv[1]), [tuple(map(float, np.asarray(q, dtype=np.float64) + d)) for q in crv[2]], crv[3])


def rail_pivots(sc, prof, rail, spec):
    """The two sweep pivots (Alias help, Sweep Pivot): Closest (default) the closest points of the two curves; On Curve the generation and
    rail pivots at fractions of their parameter ranges; Off Curve a point in space for the generation curve and a fraction of the rail.
    Returns (generation pivot point, rail pivot parameter)."""
    piv = spec.get("pivot") or {}
    a, b = _domain(rail)
    mode = piv.get("mode", "CLOSEST")
    if mode == "CLOSEST":
        e = _ends(sc, prof)
        G = min(e, key=lambda q: float(np.linalg.norm(np.array(sc.curve_closest(rail, tuple(map(float, q)))[1]) - q)))
        for _i in range(20):                    # the mutually closest points
            tr, R = sc.curve_closest(rail, tuple(map(float, G)))
            G2 = np.array(sc.curve_closest(prof, tuple(map(float, R)))[1])
            if float(np.linalg.norm(G2 - G)) < 1e-12:
                break
            G = G2
        return np.asarray(G, dtype=np.float64), float(tr)
    tr = a + (b - a) * float(piv.get("rail", 0.0))
    if mode == "OFF":
        return np.asarray(piv.get("space", (0.0, 0.0, 0.0)), dtype=np.float64), tr
    ga, gb = _domain(prof)
    return np.array(sc.curve_eval(prof, ga + (gb - ga) * float(piv.get("gen", 0.0)), 0)[0]), tr


def rail1_pivots(sc, sweep, prof, rail, spec):
    """One generation curve on one rail with Sweep Pivot and Fixed Curve (Alias help: the two pivots are made to coincide by moving the free
    curve: Fixed Curve Rail (default) moves the generation curve, Gen moves the rail; the surface has the generation curve's exact cross section
    at the rail pivot and is swept both ways from there). Natural: the rail's frame motion from its start to the pivot is taken from a sweep of
    three points and undone on the generation curve before the sweep; Parallel and View sweep from the pivot directly. Not compared with Alias."""
    G, tr = rail_pivots(sc, prof, rail, spec)
    R = np.array(sc.curve_eval(rail, tr, 0)[0], dtype=np.float64)
    if spec.get("fixed") == "GEN":
        rail = _moved(rail, G - R)
    else:
        prof = _moved(prof, R - G)
    mode = spec.get("sweep_mode", "NATURAL")
    es = spec.get("end_scale", 1.0)
    if mode == "PARALLEL" and rail[3] is None:
        from .surftools import rail_parallel
        return rail_parallel(sc, prof, rail, es, tp=tr)
    if mode == "VIEW":
        return rail_view(sc, prof, rail, spec["view_plane"], es, tp=tr)
    a, b = _domain(rail)
    if abs(tr - a) < 1e-12 * max(abs(b - a), 1.0):
        return sweep(prof, rail)
    r0 = _ends(sc, rail)[0]
    t = np.array(sc.curve_eval(rail, a, 1)[1], dtype=np.float64)
    t /= np.linalg.norm(t) or 1.0
    e1 = np.cross(t, [1.0, 0.0, 0.0] if abs(t[0]) < 0.9 else [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(t, e1)
    P = np.asarray(prof[2], dtype=np.float64)
    L = max(float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))), 1e-9)
    triad = (1, [0.0, 0.0, 0.5, 1.0, 1.0], [tuple(map(float, q)) for q in (r0, r0 + L * e1, r0 + L * e2)], None)
    ST = sc.surface_rail1(triad, rail, es)
    v = ST[3][ST[1]] + (ST[3][-ST[1] - 1] - ST[3][ST[1]]) * (tr - a) / (b - a)
    o, p1, p2 = (np.array(q, dtype=np.float64) for q in sc.surface_eval(ST, [(0.0, v), (0.5, v), (1.0, v)])[0])
    s = float(np.linalg.norm(p1 - o)) / L
    x = (p1 - o) / np.linalg.norm(p1 - o)
    y = p2 - o - x * float((p2 - o) @ x)
    y /= np.linalg.norm(y)
    Rm = np.column_stack([x, y, np.cross(x, y)]) @ np.column_stack([e1, e2, np.cross(e1, e2)]).T
    back = r0 + ((P - o) @ Rm) / s              # the motion start -> pivot undone: X = r0 + Rm^T (Y - o) / s
    return sweep((prof[0], list(prof[1]), [tuple(map(float, q)) for q in back], prof[3]), rail)


# --------------------------------------------------------------------------- Rail Surface: Rotate No Trim / Rotate & Trim (two rails)

def rail2_rotate(sc, prof, ra, rb, trim=False):
    """Transform Control Rotate No Trim / Rotate & Trim (Alias help, one generation curve on two rails: "kept rigid as it sweeps along Rail 1,
    while rotating to maintain contact with Rail 2"; "not scaled"; Rotate & Trim: "the same shape ... rebuilt to stay within the boundary of the
    second rail"). Each section: the generation curve carried rigidly in the frame along the chord between the rails (the rail-1 tangent as up,
    as Scale), turned about that up axis through rail 1 so that its last point at the chord's length from rail 1 lies on rail 2. Rotate & Trim
    keeps only the part up to that point (refitted on the generation curve's knots). Sections at rail 1's Greville parameters, interpolated on
    its knots (the rails must share degree and knots). Not compared with Alias. Returns (surface, note)."""
    from .curveedit import basis_matrix
    from .fflange import _tol
    from .units import mm_per_unit
    if ra[3] is not None or rb[3] is not None:
        raise ValueError("Rotate: rational rails are not supported")
    if trim and prof[3] is not None:
        raise ValueError("Rotate & Trim: a rational generation curve is not supported")
    p, kv = ra[0], [float(x) for x in ra[1]]
    n = len(ra[2])
    g = np.array([sum(kv[j + 1:j + p + 1]) / p for j in range(n)])

    def frame(u):
        pa, pb = (np.array(sc.curve_eval(c, float(u), 1), dtype=np.float64) for c in (ra, rb))
        ch = pb[0] - pa[0]
        L = float(np.linalg.norm(ch))
        e1 = ch / max(L, 1e-300)
        up = pa[1] - e1 * float(pa[1] @ e1)
        e3 = up / max(float(np.linalg.norm(up)), 1e-300)
        return pa[0], L, np.column_stack([e1, np.cross(e3, e1), e3])
    s0 = _ends(sc, prof)[0]
    u0 = float(sc.curve_closest(ra, tuple(map(float, s0)))[0])
    o0, _L0, F0 = frame(u0)
    loc = (np.asarray(prof[2], dtype=np.float64) - o0) @ F0          # CVs in the generation curve's own frame
    lcrv = (prof[0], list(prof[1]), [tuple(map(float, q)) for q in loc], prof[3])
    ga, gb = _domain(prof)
    ss = np.linspace(ga, gb, 801)
    Q = np.array([sc.curve_eval(lcrv, float(s), 0)[0] for s in ss])
    rho = np.hypot(Q[:, 0], Q[:, 1])

    def contact(L):
        """the last parameter where the curve is L from rail 1 (in the section plane)"""
        idx = np.nonzero((rho[:-1] - L) * (rho[1:] - L) <= 0.0)[0]
        if len(idx) == 0:
            raise ValueError(f"Rotate: the generation curve does not reach rail 2 ({L * mm_per_unit():.4g} mm apart, the curve "
                             f"reaches {rho.max() * mm_per_unit():.4g} mm)")
        i = idx[-1]
        lo, hi = ss[i], ss[i + 1]
        flo = rho[i] - L
        for _k in range(60):
            mid = 0.5 * (lo + hi)
            q = np.array(sc.curve_eval(lcrv, float(mid), 0)[0])
            fm = float(np.hypot(q[0], q[1])) - L
            if (fm <= 0.0) == (flo <= 0.0):
                lo, flo = mid, fm
            else:
                hi = mid
        s = 0.5 * (lo + hi)
        q = np.array(sc.curve_eval(lcrv, float(s), 0)[0])
        return s, math.atan2(q[1], q[0])
    nu = len(loc)
    tol = _tol()
    worst = 0.0
    if trim:                                    # the trimmed sections refitted on the curve's own knots, ends exact
        kp = [(float(x) - ga) / (gb - ga) for x in prof[1]]
        ts = np.linspace(0.0, 1.0, max(16 * nu, 65))
        A = basis_matrix(kp, prof[0], ts)
    rows = []
    for u in g:
        o, L, F = frame(u)
        s_end, phi = contact(L)
        c, sn = math.cos(-phi), math.sin(-phi)
        Rz = np.array([[c, -sn, 0.0], [sn, c, 0.0], [0.0, 0.0, 1.0]])
        if trim:
            Y = np.array([sc.curve_eval(lcrv, float(ga + t * (s_end - ga)), 0)[0] for t in ts])
            rhs = Y - np.outer(A[:, 0], Y[0]) - np.outer(A[:, -1], Y[-1])
            mid = np.linalg.lstsq(A[:, 1:-1], rhs, rcond=None)[0]
            Cl = np.vstack([Y[0], mid, Y[-1]])
            worst = max(worst, float(np.linalg.norm(A @ Cl - Y, axis=1).max()))
        else:
            Cl = loc
        rows.append(o + (Cl @ Rz.T) @ F.T)
    Y = np.array(rows)                          # stations x CVs x 3
    N = basis_matrix(kv, p, g)
    C = np.linalg.solve(N, Y.reshape(n, -1)).reshape(n, nu, 3).transpose(1, 0, 2)
    kp = [(float(x) - ga) / (gb - ga) for x in prof[1]]
    W = None if prof[3] is None else [float(w) for w in prof[3] for _j in range(n)]
    note = f"Rotate & Trim: sections refitted within {worst * mm_per_unit():.3g} mm" if trim and worst > tol else ""
    return (prof[0], p, kp, kv, nu, n, [tuple(map(float, q)) for q in C.reshape(-1, 3)], W), note


# --------------------------------------------------------------------------- Colinear off (Rail Surface, Square)

def _edge_grid(S, se):
    """S's CVs as (along the edge, rows away from the edge, 3) with the edge first; with the knots and degrees (along, across)."""
    du, dv, ku, kv, nu, nv, pts, _w = S
    G = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    if se == "U0":
        return G.transpose(1, 0, 2), (dv, list(kv)), (du, list(ku))
    if se == "U1":
        return G[::-1].transpose(1, 0, 2), (dv, list(kv)), (du, [ku[0] + ku[-1] - x for x in reversed(ku)])
    if se == "V0":
        return G.copy(), (du, list(ku)), (dv, list(kv))
    return G[:, ::-1].copy(), (du, list(ku)), (dv, [kv[0] + kv[-1] - x for x in reversed(kv)])


def _put_grid(S, se, G):
    if se == "U0":
        H = G.transpose(1, 0, 2)
    elif se == "U1":
        H = G.transpose(1, 0, 2)[::-1]
    elif se == "V0":
        H = G
    else:
        H = G[:, ::-1]
    return S[:6] + ([tuple(map(float, q)) for q in np.ascontiguousarray(H).reshape(-1, 3)], S[7])


def _skew_rows(sc, M, S, se, k):
    """One pass of skew_align on a surface whose edge row is on the neighbour: (surface, worst angle deg, worst relative curvature
    difference, along-edge parameter of the worst point)."""
    from .curveedit import basis_matrix
    G, (p, ka), (q, ks) = _edge_grid(S, se)
    na, nr = G.shape[0], G.shape[1]
    s0 = float(ks[q])
    unit = [(q, ks, [(1.0 if i == r else 0.0, 0.0, 0.0) for i in range(nr)], None) for r in range(k + 1)]
    b = [[float(sc.curve_eval(c, s0, k)[d][0]) for c in unit] for d in range(k + 1)]   # b[d][r]: d-th derivative of row r's basis at the edge
    a0, a1 = float(ka[p]), float(ka[-p - 1])
    ts = np.unique(np.concatenate([np.linspace(a0, a1, 16 * na + 1), [float(x) for x in ka[p:len(ka) - p]]]))
    A = basis_matrix(ka, p, ts)
    mk_ = []
    for x in A @ G[:, 0]:
        mu, mv, _d = sc.surface_closest(M, tuple(map(float, x)))
        D = sc.surface_derivs(M, mu, mv, 2)
        su, sv = np.array(D[1][0]), np.array(D[0][1])
        n = np.cross(su, sv)
        n /= np.linalg.norm(n) or 1.0
        mk_.append((n, su, sv, float(n @ np.array(D[2][0])), float(n @ np.array(D[1][1])), float(n @ np.array(D[0][2]))))
    nk = np.array([m[0] for m in mk_])

    def deriv(d):
        return A @ np.einsum('r,jrc->jc', np.array(b[d][:d + 1] + [0.0] * (k - d)), G[:, :k + 1])

    gre = np.array([sum(ka[j + 1:j + p + 1]) / p for j in range(na)]) if p > 0 else np.linspace(a0, a1, na)
    nj = []
    for x in basis_matrix(ka, p, gre) @ G[:, 0]:    # the neighbour's normal at each CV's place along the edge
        mu, mv, _d = sc.surface_closest(M, tuple(map(float, x)))
        D = sc.surface_derivs(M, mu, mv, 1)
        n = np.cross(np.array(D[1][0]), np.array(D[0][1]))
        nj.append(n / (np.linalg.norm(n) or 1.0))
    nj = np.array(nj)

    def solve(row, coef, rhs):                  # each CV of the row moved along the neighbour's normal (a 3D least-norm move drifts along it)
        d = np.linalg.lstsq(coef * A * (nk @ nj.T), rhs, rcond=None)[0]
        G[:, row] += d[:, None] * nj
    solve(1, b[1][1], -np.einsum('kc,kc->k', nk, deriv(1)))
    Ss = deriv(1)
    crel = np.zeros(len(ts))
    if k == 2:
        ii = []
        for (n, su, sv, l_, m_, n_), w in zip(mk_, Ss):
            xy = np.linalg.lstsq(np.column_stack([su, sv]), w, rcond=None)[0]
            ii.append(xy[0] ** 2 * l_ + 2 * xy[0] * xy[1] * m_ + xy[1] ** 2 * n_)
        ii = np.array(ii)
        solve(2, b[2][2], ii - np.einsum('kc,kc->k', nk, deriv(2)))
        got = np.einsum('kc,kc->k', nk, deriv(2))
        crel = np.abs(got - ii) / np.maximum(np.abs(ii), 1e-9 * np.einsum('kc,kc->k', Ss, Ss) / max(float(np.ptp(G[:, 0], axis=0).max()), 1e-300))
    ang = np.degrees(np.arcsin(np.clip(np.abs(np.einsum('kc,kc->k', nk, Ss)) / np.maximum(np.linalg.norm(Ss, axis=1), 1e-300), 0, 1)))
    bad = np.maximum(ang / 0.1, crel / 0.005)
    return _put_grid(S, se, G), float(ang.max()), float(crel.max()), float(ts[int(np.argmax(bad))])


def skew_align(sc, M, me, S, se, level, max_new=10, insert_mid=True):
    """Colinear off (Alias help, Rail / Square Colinear Options: on, the new surface's isoparms "line up with adjacent surfaces", like Align with
    Skews off; off leaves them free): the edge row is put on the neighbour's edge (the Align core's G0), then the next row is moved as little as
    possible (along the neighbour's normals) until the cross-boundary derivative lies in its tangent plane (G1), and for G2 the third row until the normal curvature
    in that direction equals the neighbour's (least squares at points along the edge). Where that is not met within 0.1 deg / 0.5 %, a knot goes
    into the middle of the worst span (Insert at Midpoint; off: at the worst point) and it is done again, up to Max. New Spans. The surface keeps
    its own direction across instead of the neighbour's isoparms. Not compared with Alias. Returns (surface, note)."""
    if S[7] is not None and any(abs(float(x) - 1.0) > 1e-12 for x in S[7]):
        return sc.align_surface(M, me, S, se, level, 1.0)[0], "Colinear off: a rational surface is aligned colinear"
    k = 2 if level == "G2" else 1
    d = "v" if se in ("U0", "U1") else "u"
    added = 0
    while True:
        S0 = sc.align_surface(M, me, S, se, "G0", 1.0)[0]
        S0 = S0[:7] + (None,)
        if (S0[4] if d == "v" else S0[5]) < k + 1 or (S0[4] if se[0] == "U" else S0[5]) < k + 1:
            return sc.align_surface(M, me, S, se, level, 1.0)[0], "Colinear off: too few rows, aligned colinear"
        R, ang, crel, tw = _skew_rows(sc, M, S0, se, k)
        if (ang <= 0.1 and crel <= 0.005) or added >= max_new:
            note = "" if ang <= 0.1 and crel <= 0.005 else \
                f"Colinear off: {level} not reached in {max_new} new spans ({ang:.3g} deg" + (f", curvature {crel * 100:.2g}%)" if k == 2 else ")")
            return R, note
        deg = S[1] if d == "v" else S[0]
        kn = [float(x) for x in (S[3] if d == "v" else S[2])]
        brk = sorted(set(kn[deg:len(kn) - deg]))
        j = min(max(i for i in range(len(brk) - 1) if brk[i] <= tw or i == 0), len(brk) - 2)
        t = 0.5 * (brk[j] + brk[j + 1])
        h = 0.05 * (brk[j + 1] - brk[j])
        if not insert_mid and brk[j] + h < tw < brk[j + 1] - h:
            t = tw
        S = sc.surface_insert_knot(S, d, t)
        added += 1


# --------------------------------------------------------------------------- Skin: Topology Closed as one surface

def _bspline_basis(knots, p, ts):
    """Cox-de Boor basis values (rows: ts, columns: the len(knots) - p - 1 functions), any knot vector; ts inside the domain."""
    kn = np.asarray(knots, dtype=np.float64)
    n = len(kn) - p - 1
    out = np.zeros((len(ts), n))
    for r, t in enumerate(ts):
        N = np.array([1.0 if (kn[i] <= t < kn[i + 1]) else 0.0 for i in range(len(kn) - 1)])
        if t >= kn[n]:                          # the domain's end
            N[:] = 0.0
            N[n - 1 if p == 0 else max(i for i in range(len(kn) - 1) if kn[i] < kn[i + 1] and kn[i] < t)] = 1.0
        for d in range(1, p + 1):
            M_ = np.zeros(len(kn) - 1 - d)
            for i in range(len(M_)):
                a = (t - kn[i]) / (kn[i + d] - kn[i]) * N[i] if kn[i + d] > kn[i] else 0.0
                b = (kn[i + d + 1] - t) / (kn[i + d + 1] - kn[i + 1]) * N[i + 1] if kn[i + d + 1] > kn[i + 1] else 0.0
                M_[i] = a + b
            N = M_
        out[r] = N[:n]
    return out


def skin_through(sc, curves):
    """One surface through three or more curves as Alias 2027.1 (alias_check/SKIN_2027.md): degree 2 across for three curves, else 3; it passes
    through every curve at the running sum of the smallest distances between the CV pairs of neighbours, with a knot at every curve but the first
    two and the last two. Curves that have a CV in common (to 0.0005 mm) would share a parameter: Alias builds nothing there, Surfcore takes
    the mean distances for all gaps then (its own; 0.001 mm apart Alias still takes the smallest distance, and so does this)."""
    from .units import mm_per_unit
    r = curves[0]
    for c in curves[1:]:
        r, _c = compatible_pair(sc, r, c)
    cs = [compatible_pair(sc, r, c)[1] for c in curves]
    n, nu = len(cs), len(cs[0][2])
    P = np.array([c[2] for c in cs], dtype=np.float64)
    W = np.array([[1.0] * nu if c[3] is None else c[3] for c in cs], dtype=np.float64)
    D = np.linalg.norm(np.diff(P, axis=0), axis=2)
    gaps, mean = D.min(axis=1), D.mean(axis=1)
    if mean.min() <= 0.0:
        raise ValueError("two neighbouring curves lie on each other")
    if gaps.min() * mm_per_unit() < 5e-4:
        gaps = mean
    t = np.concatenate([[0.0], np.cumsum(gaps)]) / gaps.sum()
    t[-1] = 1.0
    q = min(3, n - 1)
    kv = [0.0] * (q + 1) + [float(x) for x in t[2:n - 2]] + [1.0] * (q + 1)
    B = _bspline_basis(kv, q, np.minimum(t, 1.0 - 1e-15))
    B[-1] = [0.0] * (n - 1) + [1.0]
    H = np.linalg.solve(B, np.concatenate([P * W[..., None], W[..., None]], axis=2).reshape(n, -1)).reshape(n, nu, 4).transpose(1, 0, 2)
    if H[..., 3].min() <= 0.0:
        raise ValueError("the weights of the curves do not allow one surface through all of them")
    Q = H[..., :3] / H[..., 3:]
    return (cs[0][0], q, [float(x) for x in cs[0][1]], kv, nu, n, [tuple(map(float, x)) for x in Q.reshape(-1, 3)],
            [float(x) for x in H[..., 3].reshape(-1)] if any(c[3] is not None for c in cs) else None)


def skin_open(sc, curves, spec):
    """The skin from the first curve to the last (histories without "sections": Surfcore's own parameters)."""
    return skin_through(sc, curves) if spec.get("sections") and len(curves) > 2 else sc.surface_skin(list(curves))


def skin_closed(sc, curves):
    """Skin with Topology Closed as one surface (Alias help: "Connect the first curve to the last curve to create a closed (periodic)
    surface", more than two curves): the curves made compatible, each CV column interpolated by a periodic cubic through the curves in
    order and back to the first (sections at chord-length parameters, as the open skin; knots at the sections, so the cubic is C2 at every
    curve and at the seam), in homogeneous form; stored clamped over one period (the seam's CVs as Surfcore stores periodic surfaces).
    U along the curves, V around. Not compared with Alias. Returns (surface, note)."""
    if len(curves) < 3:
        raise ValueError("Skin Closed needs three or more curves")
    r = curves[0]
    for c in curves[1:]:
        r, _c = compatible_pair(sc, r, c)
    cs = [compatible_pair(sc, r, c)[1] for c in curves]
    ns, nu = len(cs), len(cs[0][2])
    H = np.array([[list(np.asarray(q, dtype=np.float64) * (1.0 if c[3] is None else float(c[3][i]))) + [1.0 if c[3] is None else float(c[3][i])]
                   for i, q in enumerate(c[2])] for c in cs])              # sections x CVs x 4
    P3 = H[..., :3] / H[..., 3:]
    gaps = [float(np.mean(np.linalg.norm(P3[(s + 1) % ns] - P3[s], axis=1))) for s in range(ns)]
    t = np.concatenate([[0.0], np.cumsum(gaps)])
    T = float(t[-1])
    if T <= 0.0:
        raise ValueError("Skin Closed: the curves lie on each other")
    t, T = t / T, 1.0
    q = 3
    # periodic cubic, knots at the sections: interpolation at them (a cyclic system)
    ext = [t[i % ns] + T * (i // ns) for i in range(-q, ns + q + 1)]
    Bp = _bspline_basis(ext, q, t[:ns])         # functions 0 .. ns + q - 1 (the last q wrap onto the first)
    A = Bp[:, :ns].copy()
    for j in range(q):
        A[:, j] += Bp[:, ns + j]
    C = np.linalg.solve(A, H.reshape(ns, -1))   # ns periodic control points (per column, homogeneous)
    Cw = np.vstack([C, C[:q]])
    # the same curve clamped over one period: knots t_0 .. t_ns with ends of multiplicity 4, exact from samples at its Greville points
    kc = [0.0] * (q + 1) + list(t[1:ns]) + [1.0] * (q + 1)
    nc = len(kc) - q - 1
    g = np.array([sum(kc[j + 1:j + q + 1]) / q for j in range(nc)])
    vals = _bspline_basis(ext, q, np.minimum(g, 1.0 - 1e-15)) @ Cw
    vals[-1] = vals[0]                          # the seam: the same section as the start
    Cc = np.linalg.solve(_bspline_basis(kc, q, g), vals).reshape(nc, nu, 4)
    W = Cc[..., 3]
    if np.any(W <= 0.0):
        raise ValueError("Skin Closed: the weights of the curves do not allow a closed skin")
    P = (Cc[..., :3] / W[..., None]).transpose(1, 0, 2)
    rational = any(c[3] is not None for c in cs)
    pd, pk = cs[0][0], [float(x) for x in cs[0][1]]
    return ((pd, q, pk, [float(x) for x in kc], nu, nc, [tuple(map(float, x)) for x in P.reshape(-1, 3)],
             [float(x) for x in W.T.reshape(-1)] if rational else None), "")


# --------------------------------------------------------------------------- Skin: Chain Select

def join_exact(sc, curves):
    """Curves that meet end to end joined into one, shapes kept exactly: the same degree (raised), each over a parameter range as long as its
    span count, joined with knots of full multiplicity (a C0 joint in the knots, the shape as it is), weights scaled to agree at the joints."""
    if len(curves) == 1:
        return curves[0]
    d = max(c[0] for c in curves)
    cs = [sc.curve_change_degree(c, d)[0] if c[0] < d else c for c in curves]
    knots, pts, ws = [], [], []
    rational = any(c[3] is not None for c in cs)
    off = 0.0
    for idx, c in enumerate(cs):
        k = [float(x) for x in c[1]]
        a, b = k[d], k[-d - 1]
        spans = max(1, len(set(k[d:len(k) - d])) - 1)
        kk = [off + (x - a) / (b - a) * spans for x in k]
        w = [1.0] * len(c[2]) if c[3] is None else [float(x) for x in c[3]]
        if idx == 0:
            knots += kk[:-1]
            pts += [tuple(map(float, p)) for p in c[2]]
            ws += w
        else:
            s = ws[-1] / w[0]                   # the same weight at the joint (homogeneous scaling keeps the shape)
            knots += kk[d + 1:-1]
            pts += [tuple(map(float, p)) for p in c[2][1:]]
            ws += [x * s for x in w[1:]]
        off += spans
    knots += [off]
    # interior joints: the last knot of a piece (d times from its end clamp) and the next piece's start (dropped above): multiplicity d
    return (d, knots, pts, ws if rational else None)


class _Run:
    """A run of curves joined tangentially, over 0 .. 1 with one speed on both sides of every joint (as Alias joins a chain)."""

    def __init__(self, sc, curves):
        self.sc, self.cs = sc, curves
        ends = [[np.array(sc.curve_eval(c, c[1][i], 1)[1]) * (c[1][-c[0] - 1] - c[1][c[0]]) for i in (c[0], -c[0] - 1)] for c in curves]
        w = [1.0]
        for a, b in zip(ends, ends[1:]):
            w.append(w[-1] * float(np.linalg.norm(b[0])) / max(float(np.linalg.norm(a[1])), 1e-300))
        self.breaks = np.concatenate([[0.0], np.cumsum(w)]) / sum(w)
        T, Q = [], []
        for i, c in enumerate(curves):
            f = np.linspace(0.0, 1.0, 513)
            T.append(self.breaks[i] + f * (self.breaks[i + 1] - self.breaks[i]))
            Q += [sc.curve_eval(c, float(c[1][c[0]] + x * (c[1][-c[0] - 1] - c[1][c[0]])), 0)[0] for x in f]
        self.ts, self.pts = np.concatenate(T), np.array(Q)
        ln = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(self.pts, axis=0), axis=1))])
        self.length_at = ln / ln[-1]

    def at(self, t):
        """(point, tangent) at t; the tangent is the same on both sides of a joint."""
        i = min(max(int(np.searchsorted(self.breaks, t, side="right")) - 1, 0), len(self.cs) - 1)
        c = self.cs[i]
        f = min(max((t - self.breaks[i]) / (self.breaks[i + 1] - self.breaks[i]), 0.0), 1.0)
        p, d = self.sc.curve_eval(c, float(c[1][c[0]] + f * (c[1][-c[0] - 1] - c[1][c[0]])), 1)[:2]
        return np.array(p), np.array(d) / max(float(np.linalg.norm(d)), 1e-300)

    def across(self, p, d):
        """Where the plane through p square to d meets the run (nearest to p), None: nowhere."""
        f = (self.pts - p) @ d
        best = None
        for j in np.nonzero(f[:-1] * f[1:] <= 0.0)[0]:
            a, b = float(self.ts[j]), float(self.ts[j + 1])
            if b - a < 1e-15:
                continue
            fa = float(f[j])
            for _ in range(60):
                m = 0.5 * (a + b)
                fm = float((self.at(m)[0] - p) @ d)
                if (fm < 0.0) == (fa < 0.0):
                    a = m
                else:
                    b = m
            t = 0.5 * (a + b)
            q = float(np.linalg.norm(self.at(t)[0] - p))
            if best is None or q < best[1]:
                best = (t, q)
        return best and best[0]

    def part(self, t0, t1):
        """The curve between two parameters of one piece."""
        from .curveedit import _norm_param
        i = min(max(int(np.searchsorted(self.breaks, 0.5 * (t0 + t1), side="right")) - 1, 0), len(self.cs) - 1)
        c = self.cs[i]
        lo, hi = float(c[1][c[0]]), float(c[1][-c[0] - 1])
        f0, f1 = ((t - self.breaks[i]) / (self.breaks[i + 1] - self.breaks[i]) for t in (t0, t1))
        if f1 < 1.0 - 1e-9:
            c = self.sc.curve_split(c, _norm_param(c, lo + f1 * (hi - lo)))[0]
        if f0 > 1e-9:
            a, b = float(c[1][c[0]]), float(c[1][-c[0] - 1])
            c = self.sc.curve_split(c, _norm_param(c, a + f0 / min(f1, 1.0) * (b - a)))[1]
        return c


SAME_PLACE = 0.01       # joints of the two chains this near to each other in the fraction of the length are one (Alias: under 0.003 yes, 0.019 no)


def skin_chain_parts(sc, first, second):
    """Skin with Chain Select as Alias 2027.1 (alias_check/SKIN_2027.md, "Chain Select"): the two chains cut where one of them has a joint,
    [(curve of the first, curve of the second)], a surface each. Opposite a joint: the other chain's joint at the same fraction of the length,
    else where the plane square to the chain at its joint meets it; one curve opposite a chain: the same parameter."""
    A = _Run(sc, first)
    P, Q = (np.array(sc.curve_eval(c, c[1][c[0]], 0)[0]) for c in (second[0], first[0]))
    R, S = (np.array(sc.curve_eval(c, c[1][-c[0] - 1], 0)[0]) for c in (second[-1], first[-1]))
    if np.linalg.norm(P - Q) + np.linalg.norm(R - S) > np.linalg.norm(P - S) + np.linalg.norm(R - Q):
        from .curveedit import _reverse_curve
        second = [_reverse_curve(c) for c in reversed(second)]
    B = _Run(sc, second)
    ja, jb = [float(t) for t in A.breaks[1:-1]], [float(t) for t in B.breaks[1:-1]]
    if not ja or not jb:
        pairs = [(t, t) for t in ja + jb]
    else:
        pairs = []
        for t in list(ja):
            s = min(jb, key=lambda x: abs(np.interp(x, B.ts, B.length_at) - np.interp(t, A.ts, A.length_at)), default=None)
            if s is not None and abs(np.interp(s, B.ts, B.length_at) - np.interp(t, A.ts, A.length_at)) < SAME_PLACE:
                pairs.append((t, s))
                ja.remove(t)
                jb.remove(s)
        pairs += [(t, B.across(*A.at(t))) for t in ja] + [(A.across(*B.at(s)), s) for s in jb]
    pairs = [(0.0, 0.0), *sorted((p for p in pairs if None not in p), key=sum), (1.0, 1.0)]
    if len(pairs) - 2 < len(ja) + len(jb) or any(b[0] - a[0] < 1e-6 or b[1] - a[1] < 1e-6 for a, b in zip(pairs, pairs[1:])):
        raise ValueError("the chains' joints do not lie opposite each other in one order")
    return [(A.part(a[0], b[0]), B.part(a[1], b[1])) for a, b in zip(pairs, pairs[1:])]


def skin_chains(sc, names, curves):
    """Chain Select (Alias help, Skin: "a set of tangent G1 continuous curves ... selected as one input"): for each picked curve the run of
    curves among `curves` (name -> world curve) that go on into it end to end and tangent (chainrun.link's tolerances: 1 deg), as
    [[name, reversed], ...] in order; picked curves of the same run give one input."""
    from .chainrun import link
    keys = list(curves)
    runs = link(sc, [curves[n] for n in keys])
    out, seen = [], set()
    for n in names:
        i = keys.index(n)
        run = next(r for r, _closed in runs if any(j == i for j, _r in r))
        key = tuple(sorted(j for j, _r in run))
        if key in seen:
            continue
        seen.add(key)
        out.append([[keys[j], bool(r)] for j, r in run])
    return out
