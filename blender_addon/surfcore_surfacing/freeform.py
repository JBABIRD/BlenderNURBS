# SPDX-License-Identifier: GPL-3.0-or-later
"""Freeform Blend's further options: Flow Control Start / End, Modify Range, Form Factor, Explicit Control. The core's blend_surface (the rule measured
in Alias, alias_check/FREEFORM_BLEND_2027.md) builds the defaults; this one builds the rest from the public help's description, not compared with Alias.

Each section starts in a direction a Sn + b St of the surface (Sn across its edge, St along it) and follows the surface in it to the order asked for,
so G1 .. G3 hold whatever the direction is. a and b run linearly from one end of the blend to the other. Edge align: b = 0."""
from math import comb

import numpy as np

ORDER = {"G0": 0, "G1": 1, "G2": 2, "G3": 3}


class _Side:
    """One boundary: points and derivatives of the surface at t in 0 .. 1 along the used part of its edge."""

    def __init__(self, sc, M, edge, f0, f1, rev):
        self.sc, self.M, self.edge = sc, M, edge
        self.f0, self.f1 = (f1, f0) if rev else (f0, f1)
        self.k = [float(x) for x in (M[3] if edge[0] == "U" else M[2])]
        self.d = M[1] if edge[0] == "U" else M[0]

    def at(self, t, order):
        """X[i][j] = d^(i+j) / dt^i dn^j, n leaving the surface across the edge."""
        M, e = self.M, self.edge
        k0, k1 = self.k[self.d], self.k[-self.d - 1]
        s = k0 + (k1 - k0) * (self.f0 + (self.f1 - self.f0) * t)
        c = (k1 - k0) * (self.f1 - self.f0)
        o = M[2] if e[0] == "U" else M[3]
        n = float(o[0] if e[1] == "0" else o[-1])
        sg = -1.0 if e[1] == "0" else 1.0
        G = self.sc.surface_derivs(M, n, float(s), order) if e[0] == "U" else self.sc.surface_derivs(M, float(s), n, order)
        return [[np.array(G[j][i] if e[0] == "U" else G[i][j]) * c ** i * sg ** j for j in range(order + 1 - i)] for i in range(order + 1)]

    def breaks(self):
        k0, k1 = self.k[self.d], self.k[-self.d - 1]
        t = [((x - k0) / (k1 - k0) - self.f0) / (self.f1 - self.f0) for x in set(self.k)]
        return [x for x in t if 1e-9 < x < 1.0 - 1e-9]


def _direction(X, chord, how):
    """(a, b) with a Xn + b Xt of unit length: EDGE along the surface's own lines, DEFAULT square to the boundary, CONNECT toward the other
    boundary's end point (both in the tangent plane)."""
    xt, xn = X[1][0], X[0][1]
    if how == "EDGE":
        return 1.0 / np.linalg.norm(xn), 0.0
    d = xn - xt * float(xn @ xt) / float(xt @ xt)
    if how == "CONNECT":
        m = np.cross(xt, xn)
        m /= np.linalg.norm(m)
        c = chord - m * float(chord @ m)
        if float(c @ d) > 1e-6 * np.linalg.norm(d) * np.linalg.norm(chord):     # (else it would run back into the surface)
            d = c
    d = d / np.linalg.norm(d)
    b, a = np.linalg.lstsq(np.stack([xt, xn], axis=1), d, rcond=None)[0]
    return float(a), float(b)


def _rows(X, a, b, k, n):
    """The first k + 1 CVs of a section of degree n that follows the surface in the direction a Xn + b Xt."""
    d = [sum(comb(m, i) * b ** i * a ** (m - i) * X[i][m - i] for i in range(m + 1)) for m in range(k + 1)]
    Q = [d[0]]
    if k >= 1:
        Q.append(Q[0] + d[1] / n)
    if k >= 2:
        Q.append(2 * Q[1] - Q[0] + d[2] / (n * (n - 1)))
    if k >= 3:
        Q.append(3 * Q[2] - 3 * Q[1] + Q[0] + d[3] / (n * (n - 1) * (n - 2)))
    return Q


def _section(A, B, da, db, ka, kb, n):
    pa, pb = A[0][0], B[0][0]
    Q = [pa + (pb - pa) * j / n for j in range(n + 1)]
    for j, q in enumerate(_rows(A, *da, ka, n)):
        Q[j] = q
    for j, q in enumerate(_rows(B, *db, kb, n)):
        Q[n - j] = q
    return np.array(Q)


def arm_ratio(Q):
    """Form Factor of a section: its innermost over its outermost CV arm (mean of the two ends)."""
    arms = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    return float(arms[len(arms) // 2] / (0.5 * (arms[0] + arms[-1])))


def _form_scale(make, ff):
    """The scale of both tangents at which the section has the arm ratio ff (the first one from the short side); the nearest when none has."""
    xs = np.geomspace(0.05, 12.0, 160)
    r = np.array([arm_ratio(make(x)) for x in xs])
    hit = np.nonzero((r[:-1] - ff) * (r[1:] - ff) <= 0)[0]
    if not len(hit):
        return float(xs[int(np.argmin(np.abs(r - ff)))]), False
    lo, hi = xs[hit[0]], xs[hit[0] + 1]
    up = r[hit[0]] > ff
    for _i in range(60):
        mid = 0.5 * (lo + hi)
        if (arm_ratio(make(mid)) > ff) == up:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi), True


def freeform_blend(sc, MA, ea, MB, eb, link, tol):
    """The blend surface (V0 on MA, V1 on MB) for a Blend Surface history `link`. Returns (surface, used part of edge a, of edge b, notes)."""
    from .curveedit import basis_matrix
    from .edges import edge_curve
    from .surfopts import _ends, _foot, curve_part
    from .units import mm_per_unit
    ka, kb = ORDER[link["la"]], ORDER[link["lb"]]
    start, end = link.get("flow", ("EDGE", "EDGE"))
    notes = []
    ca, cb = edge_curve(MA, ea), edge_curve(MB, eb)
    (a0, a1), (b0, b1) = _ends(sc, ca), _ends(sc, cb)
    rev = np.linalg.norm(a0 - b0) + np.linalg.norm(a1 - b1) > np.linalg.norm(a0 - b1) + np.linalg.norm(a1 - b0)
    ra, rb = [list(r) for r in link.get("range", ((0.0, 1.0), (0.0, 1.0)))]
    if rev:                                     # fractions along the edge's own parameter; the blend runs like edge a
        rb = [1.0 - rb[1], 1.0 - rb[0]]
    pa, pb = curve_part(sc, ca, *ra), curve_part(sc, cb, *rb)
    qa, qb = _ends(sc, pa), _ends(sc, pb)
    for i, how in ((0, start), (1, end)):       # Default: the blend ends square to the boundaries, where the shorter one ends
        if how != "DEFAULT":
            continue
        j = 1 - i if rev else i                 # that end of edge b in its own parameter
        fb, on_b = _foot(sc, qa[i], pb, j == 1)
        fa, on_a = _foot(sc, qb[j], pa, i == 1)
        wa, wb = ra[1] - ra[0], rb[1] - rb[0]
        if on_a and on_b:
            cut_a, cut_b = (1.0 - fa if i else fa), (1.0 - fb if j else fb)
            on_a, on_b = cut_a < cut_b, cut_b <= cut_a
        if on_b:
            rb[j] = rb[0] + wb * fb
            pb = curve_part(sc, cb, *rb)
        elif on_a:
            ra[i] = ra[0] + wa * fa
            pa = curve_part(sc, ca, *ra)
        qa, qb = _ends(sc, pa), _ends(sc, pb)
    A, B = _Side(sc, MA, ea, *ra, False), _Side(sc, MB, eb, *rb, rev)
    n = max(ka + kb + 1, 3)
    order = max(ka, kb, 1)
    dirs = []
    for t, how in ((0.0, start), (1.0, end)):
        XA, XB = A.at(t, order), B.at(t, order)
        chord = XB[0][0] - XA[0][0]
        L = float(np.linalg.norm(chord))
        da = np.array(_direction(XA, chord, how)) * L
        db = np.array(_direction(XB, -chord, how)) * L
        if link.get("rule") == "ALIAS2027" and ka == kb == 1:       # (the handles of an arc: alias_check/FREEFORM_BLEND_2027.md)
            wa, wb = (x[0] * X[0][1] + x[1] * X[1][0] for x, X in ((da, XA), (db, XB)))
            if float(wa @ chord) > 0.0 > float(wb @ chord):
                turn = float(np.arccos(np.clip(-(wa @ wb) / (np.linalg.norm(wa) * np.linalg.norm(wb)), -1.0, 1.0)))
                da, db = da / np.cos(turn / 4.0) ** 2, db / np.cos(turn / 4.0) ** 2
        elif link.get("rule") in ("ALIAS2027B", "ALIAS2027C") and (ka or kb):
            from .blendrule import reach
            wa, wb = (x[0] * X[0][1] + x[1] * X[1][0] for x, X in ((da, XA), (db, XB)))
            la, lb = reach(wa / np.linalg.norm(wa), wb / np.linalg.norm(wb), chord, ka, kb)
            da, db = da * (3.0 * float(la) / L), db * (3.0 * float(lb) / L)
        if "form_factor" in link:
            s, hit = _form_scale(lambda x, XA=XA, XB=XB, da=da, db=db: _section(XA, XB, da * x, db * x, ka, kb, n), link["form_factor"])
            if not hit:
                notes.append(f"Form Factor {link['form_factor']:.3g} cannot be reached at the {'end' if t else 'start'}")
            da, db = da * s, db * s
        else:
            da, db = da * link.get("ta", 1.0), db * link.get("tb", 1.0)
        dirs.append((da, db))
    mix = lambda t, i: dirs[0][i] * (1.0 - t) + dirs[1][i] * t              # noqa: E731
    ex = link.get("explicit")
    deg = ex["deg_u"] if ex else min(max(A.d, B.d, 2) + max(ka, kb), 7)
    inner = [] if ex else sorted(set(round(x, 12) for x in A.breaks() + B.breaks()))
    spans = 1
    while True:
        if ex:
            inner = [i / spans for i in range(1, spans)]
        kn = [0.0] * (deg + 1) + inner + [1.0] * (deg + 1)
        ts = np.linspace(0.0, 1.0, max(4 * (len(kn) - deg - 1), 24) + 1)
        Y = np.array([_section(A.at(t, order), B.at(t, order), mix(t, 0), mix(t, 1), ka, kb, n) for t in ts])
        arm = float(np.min(np.linalg.norm(np.diff(Y, axis=1), axis=2)[:, [0, -1]]))
        goal = min(0.1 * tol, arm * 3e-4)       # 0.02 degrees in the tangent rows
        Z = Y.reshape(len(ts), -1)
        N = basis_matrix(kn, deg, ts)
        C = np.zeros((N.shape[1], Z.shape[1]))
        C[0], C[-1] = Z[0], Z[-1]
        if len(C) > 2:
            C[1:-1] = np.linalg.lstsq(N[:, 1:-1], Z - np.outer(N[:, 0], Z[0]) - np.outer(N[:, -1], Z[-1]), rcond=None)[0]
        err = np.linalg.norm((N @ C - Z).reshape(Y.shape), axis=2).max(axis=1)
        dev = float(err.max())
        if dev <= goal:
            break
        if ex:
            if spans >= ex["max_spans"]:
                break
            spans = spans + 1 if spans < 8 else min(ex["max_spans"], 2 * spans)
            continue
        br = [0.0] + inner + [1.0]
        if len(br) > 64:
            break
        inner = sorted(inner + [0.5 * (x + y) for x, y in zip(br, br[1:]) if np.any(err[(ts >= x) & (ts <= y)] > goal)])
    if dev > tol:
        notes.append(f"{len(inner) + 1} span(s): {dev * mm_per_unit():.3g} mm off")
    P = C.reshape(-1, n + 1, 3)
    S = (deg, n, kn, [0.0] * (n + 1) + [1.0] * (n + 1), len(P), n + 1, [tuple(map(float, q)) for q in P.reshape(-1, 3)], None)
    return S, ra, rb, notes


# --------------------------------------------------------------------------- Chain Select

def _inward(sc, S, e, c, p):
    """The direction into the surface S across its edge e, at the end of the edge curve c that lies at p."""
    a, b = c[1][c[0]], c[1][-c[0] - 1]
    t = a if np.linalg.norm(np.array(sc.curve_eval(c, float(a), 0)[0]) - p) <= np.linalg.norm(np.array(sc.curve_eval(c, float(b), 0)[0]) - p) else b
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    if e[0] == "U":
        G = sc.surface_derivs(S, float(ku[du] if e[1] == "0" else ku[-du - 1]), float(t), 1)
        d = np.array(G[1][0], dtype=np.float64)
    else:
        G = sc.surface_derivs(S, float(t), float(kv[dv] if e[1] == "0" else kv[-dv - 1]), 1)
        d = np.array(G[0][1], dtype=np.float64)
    return d if e[1] == "0" else -d


def edge_run(context, name, edge):
    """Chain Select (Alias' mo_freeform_blend_pick_chain): the natural edges of visible surfaces that go on from `name`'s `edge` end to
    end and tangent (chainrun's tolerances: 1 degree), in run order, the picked edge running its own way: ([(surface, edge, reversed)],
    closed). Only surfaces on the same side of the run count (not a blend or fillet leaving the next edge); trim edges are not followed."""
    from mathutils import Vector
    from . import display_child, is_surface, sc
    from .chainrun import _ends, link
    from .edges import EDGES, edge_curve
    from .surftools import surface_world
    S0 = surface_world(name)
    first = edge_curve(S0, edge)
    tol = 1e-4 * max(1e-6, float(np.ptp(np.array(first[2], dtype=np.float64), axis=0).max()))
    boxes = {}
    for o in context.view_layer.objects:
        if o.name != name and is_surface(o) and o.visible_get():
            d = display_child(o) or o
            B = np.array([d.matrix_world @ Vector(c) for c in d.bound_box], dtype=np.float64)
            boxes[o.name] = (B.min(axis=0), B.max(axis=0))
    pool, seen, todo = [(name, edge, first, S0)], {(name, edge)}, [0]
    while todo:
        _n0, e0, c0, T = pool[todo.pop()]
        for p, _d in _ends(sc, c0):
            into = None
            for n, (lo, hi) in boxes.items():
                if (p < lo - 10 * tol).any() or (p > hi + 10 * tol).any():
                    continue
                S = surface_world(n)
                for e in EDGES:
                    if (n, e) in seen:
                        continue
                    try:
                        c = edge_curve(S, e)
                    except ValueError:
                        continue
                    if not any(np.linalg.norm(q - p) <= tol for q, _e in _ends(sc, c)):
                        continue
                    into = _inward(sc, T, e0, c0, p) if into is None else into
                    if float(_inward(sc, S, e, c, p) @ into) <= 0.0:
                        continue                # (the other side of the run: a blend, fillet or flange on the next edge)
                    seen.add((n, e))
                    pool.append((n, e, c, S))
                    todo.append(len(pool) - 1)
    members, closed = next((r, cl) for r, cl in link(sc, [x[2] for x in pool]) if any(i == 0 for i, _r in r))
    return [(pool[i][0], pool[i][1], bool(r)) for i, r in members], closed


def paired_runs(context, a, ea, b, eb):
    """Chain Select: the two sides' runs of edges paired member by member in run order (side 2's run turned to run along side 1's):
    [((surface, edge), (surface, edge))], or a message why not (not as many edges on both sides). One blend per pair; not compared with
    Alias."""
    from . import sc
    from .edges import edge_curve
    from .surftools import surface_world
    ra, _ca = edge_run(context, a, ea)
    rb, _cb = edge_run(context, b, eb)
    if len(ra) != len(rb):
        return f"side 1 runs over {len(ra)} edge(s), side 2 over {len(rb)}: one blend per pair needs as many on both"

    def tip(member, last):
        n, e, r = member
        c = edge_curve(surface_world(n), e)
        t = c[1][-c[0] - 1] if last != r else c[1][c[0]]           # (the run's start / end on this member)
        return np.array(sc.curve_eval(c, float(t), 0)[0])

    def tips(run):
        return tip(run[0], False), tip(run[-1], True)
    (a0, a1), (b0, b1) = tips(ra), tips(rb)
    if np.linalg.norm(a0 - b0) + np.linalg.norm(a1 - b1) > np.linalg.norm(a0 - b1) + np.linalg.norm(a1 - b0):
        rb = rb[::-1]
    return [((x[0], x[1]), (y[0], y[1])) for x, y in zip(ra, rb)]
