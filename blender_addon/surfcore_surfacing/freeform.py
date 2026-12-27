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
        self.unit, self.sharp, self._tips = False, False, {}

    def at(self, t, order):
        """X[i][j] = d^(i+j) / dt^i dn^j, n leaving the surface across the edge."""
        return self._square(float(t), order) if self.unit else self._at(t, order)

    def narrows(self, wide, turned):
        """Turn to the directions of unit length (_square) where the used part runs into a point of the surface (a dome's tip), or wide: near one, the
        lines across it less than 0.3 times as long there as elsewhere. turned: a flow other than Edge Align. Returns the ends (0.0, 1.0) that lie in such a point."""
        X = [self._at(t, 1) for t in np.linspace(0.0, 1.0, 25)]
        w = np.array([np.linalg.norm(x[0][1]) for x in X])
        if max(np.linalg.norm(x[1][0]) for x in X) <= 1e-9 * max(float(w.max()), 1e-300):
            if not turned:
                return []
            raise ValueError(f"the edge {self.edge} has no length (its side of the surface is one point): use Edge Align at Start and End")
        tips = [t for t, x in ((0.0, w[0]), (1.0, w[-1])) if x <= 1e-9 * w.max()]
        self.unit = bool(tips) or wide and float(w.min()) < 0.3 * float(w.max())
        if tips:
            self._tips = {t: self._limit(t) for t in tips}
        return tips

    def _bend(self, t):
        """At t: the unit direction across the edge, the normal, and how the surface bends (along its normal) across, across and along, along."""
        X = self._at(t, 2)
        w = float(np.linalg.norm(X[0][1]))
        e, xt = X[0][1] / w, X[1][0]
        m = np.cross(xt, e)
        m /= np.linalg.norm(m)
        return e, m, np.array([float(X[0][2] @ m) / w ** 2, float(X[1][1] @ m) / w, float(X[2][0] @ m)])

    def _limit(self, t):
        """_bend in a point of the surface, from just beside it."""
        (e0, _m, b0), (e1, m, b1) = (self._bend(abs(t - h)) for h in (1e-3, 1e-4))
        size = float(np.linalg.norm(self._at(t, 1)[1][0]))
        if abs(b1[0]) > 3.0 * abs(b0[0]) and abs(b1[0]) * size > 1e-3:      # (a cone: ever more, as blendrule.Edge)
            self.sharp = True
            b1 = np.array([0.0, 0.0, b1[2]])
        e = e1 + (e1 - e0) / 9.0
        e -= m * float(e @ m)
        return e / np.linalg.norm(e), m, b1

    def _square(self, t, order):
        """at() with n measured as a length, so that it does not vanish where the lines across the edge do: of the second derivatives only what bends the
        surface (their part along the normal), which is what G2 asks for."""
        X = self._at(t, order)
        near = next((q for q in self._tips if abs(t - q) < 1e-6), None)
        e, m, b = self._bend(t) if near is None else self._tips[near]
        X[0][1] = e
        if order >= 2:
            X[0][2], X[1][1], X[2][0] = (m * float(x) for x in b)
        if order >= 3:
            for i in range(4):
                X[i][3 - i] = np.zeros(3)
        return X

    def _at(self, t, order):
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
    if link.get("flow_rule") and 0 < min(ka, kb) and max(ka, kb) < 3 and (start, end) != ("EDGE", "EDGE"):      # as Alias 2027.1 (histories since 2026-12-27)
        from . import trimedge
        near = [_Side(sc, MA, ea, *ra, False), _Side(sc, MB, eb, *rb, rev)]
        for s in near:
            s.narrows(True, True)               # (an edge into a surface's point, or beside one, keeps the rule below; one of no length is refused)
        if not trimedge.is_trim(link["edge_a"]) and not trimedge.is_trim(link["edge_b"]) and not link.get("run") and not any(s.unit for s in near):
            from .blendrule import build
            from .fflange import _tol
            S, said = build(sc, MA, ea, MB, eb, link["la"], link["lb"], link.get("ta", 1.0), link.get("tb", 1.0), tol=_tol(), angle=trimedge._tolerances()[1],
                            explicit=link.get("explicit"), form_factor=link.get("form_factor"), flow=(start, end), parts=(ra, rb))
            return S, ra, rb, notes + said
    A, B = _Side(sc, MA, ea, *ra, False), _Side(sc, MB, eb, *rb, rev)
    n = max(ka + kb + 1, 3)
    order = max(ka, kb, 1)
    for side, g in ((A, ka), (B, kb)):
        if side.narrows(bool(link.get("narrow")) and g < 3, (start, end) != ("EDGE", "EDGE")) and (g >= 3 or g == 2 and side.sharp):
            raise ValueError("a side of the blend ends in a point of its surface, where "
                             + ("the curvature has no limit: G1 at most" if side.sharp else "G3 cannot be held: G2 at most"))
    dirs, meet = [], False
    for t, how in ((0.0, start), (1.0, end)):
        XA, XB = A.at(t, order), B.at(t, order)
        chord = XB[0][0] - XA[0][0]
        L = float(np.linalg.norm(chord))
        if L <= 1e-9 * max(np.linalg.norm(pt - q) for pt in qa for q in qb):        # (the two boundaries meet here: no section)
            dirs.append((np.zeros(2), np.zeros(2)))
            meet = True
            continue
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
        arms = np.linalg.norm(np.diff(Y, axis=1), axis=2)[:, [0, -1]]
        arm = float(np.min(arms[arms > 1e-3 * arms.max()] if meet else arms))
        goal = min(0.1 * tol, arm * 3e-4)       # 0.02 degrees in the tangent rows
        Z = Y.reshape(len(ts), -1)
        N = basis_matrix(kn, deg, ts)
        C = np.zeros((N.shape[1], Z.shape[1]))
        C[0], C[-1] = Z[0], Z[-1]
        if len(C) > 2:
            C[1:-1] = np.linalg.lstsq(N[:, 1:-1], Z - np.outer(N[:, 0], Z[0]) - np.outer(N[:, -1], Z[-1]), rcond=None)[0]
        err = np.linalg.norm((N @ C - Z).reshape(Y.shape), axis=2).max(axis=1)
        dev = float(err.max())
        if not np.isfinite(dev):
            raise ValueError("no surface found for these edges")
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
    from .chainrun import ANGLE, _ends, link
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
        for p, d in _ends(sc, c0):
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
                    # (only what goes on from here: by the side edges of an earlier blend its own edges came in, from the other side of the run)
                    if not any(np.linalg.norm(q - p) <= tol and float(d @ -f) >= np.cos(np.radians(ANGLE)) for q, f in _ends(sc, c)):
                        continue
                    into = _inward(sc, T, e0, c0, p) if into is None else into
                    if float(_inward(sc, S, e, c, p) @ into) <= 0.0:
                        continue                # (the other side of the run: a blend, fillet or flange on the next edge)
                    seen.add((n, e))
                    pool.append((n, e, c, S))
                    todo.append(len(pool) - 1)
    members, closed = next((r, cl) for r, cl in link(sc, [x[2] for x in pool]) if any(i == 0 for i, _r in r))
    return [(pool[i][0], pool[i][1], bool(r)) for i, r in members], closed


def _trimmed_run(context, name, edge):
    """The run through a picked edge that takes trim edges too (trimedge.curve_runs): ([(surface, edge, curve)], closed)."""
    import bpy
    from . import trimedge as te
    ob = bpy.data.objects[name]
    if te.is_trim(edge):
        edge = te.find(ob, edge)[0]             # (its name as the surface is trimmed now)
    elif edge not in te.edges_of(ob):           # a natural edge that is cut: what is left of it
        from .surftools import surface_world
        (u0, u1), (v0, v1) = te._domain(surface_world(name))
        at = (u0, u1)[int(edge[1])] if edge[0] == "U" else (v0, v1)[int(edge[1])]
        line = [(at, v0), (at, v1)] if edge[0] == "U" else [(u0, at), (u1, at)]
        edge = te.find(ob, "T" + ";".join(f"{x:.6f},{y:.6f}" for x, y in te._marks(surface_world(name), line)))[0]
    return next(r for r in te.curve_runs(context, [(name, edge)], True) if any(m[:2] == (name, edge) for m in r[0]))


def run_joints(links, surfs):
    """Where the pieces `surfs` (world tuples, U along the run, in run order) of a run with trim edges meet: ([(i, its end, k, its end)], how
    many joints are left open). A joint is made exact when the ends of the two pieces lie together and the surfaces on each side go on
    into each other there (tangent within chainrun's 1 degree); else both cannot be met and each piece keeps to its own surfaces."""
    from . import sc
    from .chainrun import ANGLE
    from .surftools import surface_world
    cols = [(P[0], P[-1]) for S in surfs for P in [np.array(S[6], dtype=np.float64).reshape(S[4], S[5], 3)]]
    n, out, left = len(surfs), [], 0
    off = lambda x, y: max(np.linalg.norm(x[0] - y[0]), np.linalg.norm(x[-1] - y[-1]))

    def normal(name, p):
        S = surface_world(name)
        return np.array(sc.surface_eval(S, [sc.surface_closest(S, tuple(map(float, p)))[:2]])[1][0])
    used = set()
    for i in range(n if n > 1 else 0):
        k = (i + 1) % n
        free = [(off(cols[i][e], cols[k][f]), e, f) for e in (0, 1) for f in (0, 1) if (i, e) not in used and (k, f) not in used]
        size = max(float(np.ptp(np.array(surfs[x][6], dtype=np.float64), axis=0).max()) for x in (i, k))
        d, e, f = min(free, default=(np.inf, 0, 0))
        if d > 2e-4 * size:
            left += i < n - 1                   # (the last to the first: an open run)
            continue
        used |= {(i, e), (k, f)}
        x, y = cols[i][e], cols[k][f]
        turn = [np.degrees(np.arcsin(min(1.0, float(np.linalg.norm(np.cross(normal(links[i][s], p), normal(links[k][s], q)))))))
                for s, g, p, q in (("a", "la", x[0], y[0]), ("b", "lb", x[-1], y[-1])) if links[i][g] != "G0"]
        if x.shape != y.shape or any(t > ANGLE for t in turn):
            left += 1
            continue
        out.append((i, e, k, f))
    return out, left


def joint_angle(surfs, joints):
    """The largest angle (degrees) between the pieces' tangent planes along their joints [(i, its end, k, its end)]."""
    from . import sc
    from .trimedge import _domain
    worst = 0.0
    for i, e, k, f in joints:
        n = []
        for S, end in ((surfs[i], e), (surfs[k], f)):
            u, v = _domain(S)
            n.append(np.array(sc.surface_eval(S, [(u[end], float(t)) for t in np.linspace(*v, 33)])[1]))
        worst = max(worst, *(float(x) for x in np.linalg.norm(np.cross(*n), axis=1)))
    return float(np.degrees(np.arcsin(min(1.0, worst))))


def _cut(run):
    """Whether a trim edge, or a natural edge that is not whole any more, is among the edges [(surface, edge, ...)]."""
    import bpy
    from .trimedge import edges_of, is_trim
    return any(is_trim(m[1]) or m[1] not in edges_of(bpy.data.objects[m[0]]) for m in run)


def _pair_trimmed(A, B):
    """paired_runs for runs with trim edges: of all ways to lay side 2's run beside side 1's (both directions, a closed one begun
    at any of its joints) the one whose joints and middles lie nearest."""
    from . import sc
    (ra, closed_a), (rb, closed_b) = A, B
    if len(ra) != len(rb):
        return _uneven(ra, rb)
    if {m[:2] for m in ra} & {m[:2] for m in rb}:
        return "the two picked edges are in the same run of tangent edges"
    if closed_a != closed_b:
        return f"the run of side {1 if closed_a else 2} is closed, the other is not"

    def places(run):
        return [[np.array(sc.curve_eval(c, float(c[1][c[0]] + (c[1][-c[0] - 1] - c[1][c[0]]) * f), 0)[0]) for f in (0.0, 0.5, 1.0)] for _n, _e, c in run]
    pa, pb, n = places(ra), places(rb), len(ra)
    best = None
    for back in (False, True):
        for first in range(n if closed_b else 1):
            order = [(first - i if back else first + i) % n for i in range(n)] if closed_b else (list(range(n))[::-1] if back else list(range(n)))
            d = sum(float(np.sum((p - q) ** 2)) for x, i in zip(pa, order) for p, q in zip(x, pb[i][::-1] if back else pb[i]))
            if best is None or d < best[0]:
                best = (d, order)
    return [(x[:2], rb[i][:2]) for x, i in zip(ra, best[1])]


def _uneven(ra, rb):
    return f"side 1 runs over {len(ra)} edge(s), side 2 over {len(rb)}: one blend per pair needs as many on both"


def paired_runs(context, a, ea, b, eb):
    """Chain Select: the two sides' runs of edges paired member by member in run order (side 2's run turned to run along side 1's):
    [((surface, edge), (surface, edge))], or a message why not (not as many edges on both sides). One blend per pair; not compared with
    Alias."""
    from . import is_surface, sc
    from .curveedit import _reverse_curve
    from .edges import edge_curve
    from .importing import TRIM_KEY
    from .surftools import surface_world
    from .trimedge import is_trim
    (ra, ca), (rb, cb) = ((None, False) if is_trim(e) else edge_run(context, n, e) for n, e in ((a, ea), (b, eb)))
    if any(TRIM_KEY in o and is_surface(o) and o.visible_get() for o in context.view_layer.objects):
        runs = [_trimmed_run(context, *x) for x in ((a, ea), (b, eb))]
        if any(r is None or _cut(r) for r in (ra, rb, *(r for r, _closed in runs))):
            return _pair_trimmed(*runs)
    if len(ra) != len(rb):
        return _uneven(ra, rb)
    if ca and cb and len(ra) > 1:               # (closed runs have no ends to go by)
        whole = [[(n, e, _reverse_curve(c) if r else c) for n, e, r in run for c in [edge_curve(surface_world(n), e)]] for run in (ra, rb)]
        return _pair_trimmed((whole[0], True), (whole[1], True))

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
