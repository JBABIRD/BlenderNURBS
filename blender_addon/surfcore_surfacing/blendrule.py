# SPDX-License-Identifier: GPL-3.0-or-later
"""Freeform Blend as Alias 2027.1 builds it, G0 to G3 on each side, with Shape, Form Factor and Explicit Control (alias_check/FREEFORM_BLEND_2027.md).

At each point of the edges the section starts as a cubic: its two inner CVs lie along the surfaces' tangents, as far out as an arc's handles are
(a conic's where they run to a common corner). It is raised to the degree that holds the continuity asked for, and the CVs that carry curvature are set from the
surface. Between the two ends of natural edges the numbers behind it (beta1, beta2) run linearly with the length along the edge's hull; beta1 is
multiplied CV by CV, which turns the tangents a little along the edge (tangents() in build). The sections are then fitted along the edges with
spans halved until position and tangent planes hold."""
from collections import Counter

import numpy as np

ORDER = {"G0": 0, "G1": 1, "G2": 2, "G3": 3}
MOST = 64                                       # spans along the blend without Explicit Control
SAMPLES = 8                                     # per span and degree
KEPT = 0.03                                     # degrees: a row of CVs this near to the tangent plane stays as it is (Alias: 0.029 kept, 0.035 not)


def _unit(X):
    return X / np.maximum(np.linalg.norm(X, axis=-1, keepdims=True), 1e-300)


def _basis(kn, deg, ts):
    """B-spline basis values on the clamped knots kn, all parameters at once."""
    kn, ts = np.asarray(kn, dtype=np.float64), np.asarray(ts, dtype=np.float64)
    i = np.clip(np.searchsorted(kn, ts, side="right") - 1, deg, len(kn) - deg - 2)
    N = np.zeros((len(ts), len(kn) - 1))
    N[np.arange(len(ts)), i] = 1.0
    for q in range(1, deg + 1):
        a, b = kn[q:-1] - kn[:-q - 1], kn[q + 1:] - kn[1:-q]
        x = np.where(a > 0, (ts[:, None] - kn[None, :-q - 1]) / np.where(a > 0, a, 1.0), 0.0)
        y = np.where(b > 0, (kn[None, q + 1:] - ts[:, None]) / np.where(b > 0, b, 1.0), 0.0)
        N = x * N[:, :-1] + y * N[:, 1:]
    return N


def _greville(kn, deg):
    return np.array([sum(kn[i + 1:i + deg + 1]) / deg for i in range(len(kn) - deg - 1)])


def _samples(kn, deg):
    br = sorted(set(kn))
    return np.unique(np.concatenate([np.linspace(x, y, SAMPLES * deg + 1) for x, y in zip(br, br[1:])]))


def _dot(X, Y):
    return np.einsum("...i,...i->...", X, Y)


class Edge:
    """One side: what its surface does at t in 0..1 along the edge. D[k] = d^k out of the surface across the edge, E = d along it."""

    def __init__(self, sc, M, edge, turned=False, part=(0.0, 1.0)):
        self.sc, self.M, self.e, self.turned = sc, M, edge, turned
        across_u = edge[0] == "U"
        self.deg, k = (M[1], M[3]) if across_u else (M[0], M[2])
        k0, k1 = float(k[self.deg]), float(k[-self.deg - 1])
        self.k0, self.k1 = k0 + (k1 - k0) * part[0], k0 + (k1 - k0) * part[1]           # (Flow Control Default: a part of the edge)
        o, d = (M[2], M[0]) if across_u else (M[3], M[1])
        self.at_, self.sign = (float(o[d]), -1.0) if edge[1] == "0" else (float(o[-d - 1]), 1.0)
        t = [(float(x) - self.k0) / (self.k1 - self.k0) for x in k]
        self.inner = [x for x in t if 1e-9 < x < 1.0 - 1e-9]
        if turned:
            self.inner = [1.0 - x for x in reversed(self.inner)]
        # the edge's ends that lie on a side of the surface closed to a point (a dome's tip), and what stands for the derivatives there
        P = np.array(M[6], dtype=np.float64).reshape(M[4], M[5], 3)
        P = P.transpose(1, 0, 2) if across_u else P             # (lines across the edge)
        near = 1e-9 * float(np.linalg.norm(np.ptp(P.reshape(-1, 3), axis=0)))
        tips = [float(np.linalg.norm(np.ptp(P[i], axis=0))) <= near and part[i] == -i for i in (0, -1)]
        self.tips = {float(t): None for t, x in zip((0, 1), tips[::-1] if turned else tips) if x}
        self.sharp = set()                      # tips where the curvature across the edge has no limit

    def _tip(self, t):
        """The derivatives across the edge in a tip: 0 but for rounding there, so the direction they have just beside it, with the curvature the
        surface has along it (as the core's Align)."""
        if self.tips[t] is None:
            (D, E), h = self._at([abs(t - 1e-3), abs(t - 1e-4), t], 2), np.array([1e-3, 1e-4])
            d = D[:2, 1] / h[:, None]
            d1 = d[1] + (d[1] - d[0]) / 9.0
            N = _unit(np.cross(E[:2], d))
            bend = _dot(D[:2, 2], N) / h ** 2 / _dot(d, d)      # normal curvature
            d1 = d1 - N[1] * (d1 @ N[1])
            size = float(np.linalg.norm(d1))
            if abs(bend[1]) > 3.0 * abs(bend[0]) and abs(bend[1]) * size > 1e-3:
                self.sharp.add(t)
                bend[1] = 0.0
            self.tips[t] = np.stack([d1, N[1] * bend[1] * size ** 2, np.zeros(3)])
        return self.tips[t]

    def at(self, ts, order=3):
        D, E = self._at(ts, order)
        for i, t in enumerate(ts):
            if float(t) in self.tips and order:
                D[i, 1:] = self._tip(float(t))[:order]
        return D, E

    def _at(self, ts, order=3):
        D, E = np.zeros((len(ts), order + 1, 3)), np.zeros((len(ts), 3))
        for i, t in enumerate(ts):
            s = self.k0 + (self.k1 - self.k0) * (1.0 - t if self.turned else t)
            G = self.sc.surface_derivs(self.M, self.at_, s, order) if self.e[0] == "U" else self.sc.surface_derivs(self.M, s, self.at_, order)
            for k in range(order + 1):
                D[i, k] = np.array(G[k][0] if self.e[0] == "U" else G[0][k]) * self.sign ** k
            E[i] = np.array(G[0][1] if self.e[0] == "U" else G[1][0]) * (-1.0 if self.turned else 1.0) * (self.k1 - self.k0)
        return D, E

    def mixed(self, ts):
        """The derivatives (1, 1), (0, 2), (2, 1), (1, 2), (0, 3) (across, along) at ts, turned and scaled as at() does."""
        X = np.zeros((len(ts), 5, 3))
        f = (-1.0 if self.turned else 1.0) * (self.k1 - self.k0)
        for i, t in enumerate(ts):
            s = self.k0 + (self.k1 - self.k0) * (1.0 - t if self.turned else t)
            G = self.sc.surface_derivs(self.M, self.at_, s, 3) if self.e[0] == "U" else self.sc.surface_derivs(self.M, s, self.at_, 3)
            for k, (p, q) in enumerate(((1, 1), (0, 2), (2, 1), (1, 2), (0, 3))):
                X[i, k] = np.array(G[p][q] if self.e[0] == "U" else G[q][p]) * self.sign ** p * f ** q
        return X


def _raised(C, n):
    """Bezier sections (m x 4 x 3) raised to degree n."""
    while C.shape[1] < n + 1:
        k = C.shape[1]
        w = np.arange(1, k)[None, :, None] / k
        C = np.concatenate([C[:, :1], w * C[:, :-1] + (1.0 - w) * C[:, 1:], C[:, -1:]], axis=1)
    return C


def reach(ta, tb, c, ga, gb, ff=None):
    """How far a cubic section's inner CVs lie from its ends along the unit tangents ta, tb (both towards the other side), c = the chord."""
    L, q = np.linalg.norm(c, axis=-1), _dot(ta, tb)
    x, y, det = _dot(c, ta), _dot(c, tb), np.maximum(1.0 - q * q, 1e-300)
    if not (ga and gb):                         # the other side holds its position only: a third of the chord, seen along the tangent
        return np.abs(x) / 3.0, np.abs(y) / 3.0
    a, b = (x - q * y) / det, (y - q * x) / det                 # from the ends to the corner of the two tangents
    corner = (det > 1e-9) & (a > 0.0) & (b > 0.0)
    if ff is not None:                          # the innermost arm of the section over its first one, on a corner with equal sides
        if not np.all(corner):
            raise ValueError("Form Factor: the surfaces' tangents do not run towards a common corner (use Shape)")
        w = np.sqrt(np.maximum(0.5 * (1.0 + q), 0.0))
        k = (ga + gb + 1) / 3.0 * 2.0 * w / (ff + 2.0 * ga * w)
        return k * a, k * b
    tiny = 1e-9 * max(float(np.max(L)), 1e-300)
    turn = np.arccos(np.clip(q, -1.0, 1.0))
    arc = L / 3.0 / np.cos(turn / 4.0) ** 2
    if np.all((L <= tiny) | (corner & (np.minimum(a, b) >= 0.9 * arc))):
        w = L / np.maximum(a + b, 1e-300)       # a conic towards the corner
        k = 2.0 * w / (2.0 * w + 1.0)
        return np.where(L <= tiny, 0.0, k * a), np.where(L <= tiny, 0.0, k * b)
    if np.all((L <= tiny) | ((x > 0.0) & (y > 0.0))):
        return arc, arc                         # the handles of an arc
    return L / 3.0, L / 3.0


def arms(A, B, ga, gb, sa, sb, ff=None):
    """beta1 on both sides at every point: the length of the section's first derivative over the surface's."""
    la, lb = reach(_unit(A[:, 1]), -_unit(B[:, 1]), B[:, 0] - A[:, 0], ga, gb, ff)
    if ff is None:
        la, lb = la * sa, lb * sb
    return 3.0 * la / np.linalg.norm(A[:, 1], axis=1), 3.0 * lb / np.linalg.norm(B[:, 1], axis=1)


def flow_angles(X, ends, ts):
    """Flow Control as Alias 2027.1 (alias_check/FREEFORM_BLEND_2027.md): how far (radians, about the surface's normal) the sections are turned from the
    surfaces' own lines across the two edges. X = (A, EA, B, EB) at ts (the first and last are the ends). Default: along the chord laid into the tangent
    plane; Connect Ends: both in the plane through the chord and the mean of the two normals; Edge Align: not turned. Default at both ends: every section by
    itself; else the angles run evenly from end to end."""
    A, EA, B, EB = X
    c = B[:, 0] - A[:, 0]
    N = [_unit(np.cross(EA, A[:, 1])), _unit(np.cross(EB, -B[:, 1]))]
    out = []
    for D, M, to in ((A, N[0], c), (B, N[1], -c)):
        own, x = [], _unit(D[:, 1])
        for how in ("DEFAULT", "CONNECT"):
            z = to - _dot(to, M)[:, None] * M
            if how == "CONNECT":
                w = np.cross(M, np.cross(c, N[0] + N[1]))
                w = w * np.where(_dot(w, to) < 0.0, -1.0, 1.0)[:, None]
                z = np.where((np.linalg.norm(w, axis=1) > 1e-6 * np.linalg.norm(c, axis=1))[:, None], w, z)
            own.append(np.arctan2(_dot(np.cross(x, z), M), _dot(x, z)))
        at = [0.0 if how == "EDGE" else own[how == "CONNECT"][i] for how, i in zip(ends, (0, -1))]
        out.append((M, own[0] if tuple(ends) == ("DEFAULT", "DEFAULT") else at[0] + (at[1] - at[0]) * ts))
    return out


def _hold(Q, D, E, g, b1, b2, lean=None, straight=False):
    """The CVs 2 and 3 of the sections Q set for G2 / G3 to the surface; b2 None: from the raised cubic (its part along the tangent stays).
    lean: (how far the section's first derivative leans along the edge, in E; the mixed derivatives; the lean of beta2, or None and the first derivative).
    straight: the edge runs into a surface's tip, the lines across it go round that in ever smaller circles: without their turn within the surface.
    Returns beta2."""
    n = Q.shape[1] - 1
    d1, d2, d3 = D[:, 1], D[:, 2], D[:, 3]
    m, t, e = np.linalg.norm(d1, axis=1), _unit(d1), _unit(E)
    N = _unit(np.cross(e, t))
    frame = np.stack([t, e, N], axis=2)

    def parts(X):
        return np.linalg.solve(frame, X[:, :, None])[:, :, 0]
    f = n * (n - 1)
    b, two = b1[:, None], b1[:, None] ** 2 * d2
    if lean is not None:
        s, X = lean[0][:, None], lean[1]
        two = two + 2.0 * b * s * X[:, 0] + s * s * X[:, 1]
        if lean[2] is None:                     # Flow Control: along the section as the raised cubic, nothing sideways within the tangent plane
            h = _unit(lean[3])
            Q[:, 2] = (_dot(two, N)[:, None] * N) / f + _dot(Q[:, 2] - 2.0 * Q[:, 1] + Q[:, 0], h)[:, None] * h + 2.0 * Q[:, 1] - Q[:, 0]
            return b2
        s2 = lean[2][:, None]
    if straight:
        two = _dot(two, N)[:, None] * N
    if b2 is None:
        b2 = (parts(f * (Q[:, 2] - 2.0 * Q[:, 1] + Q[:, 0]))[:, 0] - parts(two)[:, 0]) / m
    if lean is not None:
        two = two + s2 * E
    Q[:, 2] = (two + b2[:, None] * d1) / f + 2.0 * Q[:, 1] - Q[:, 0]
    if g >= 3:
        f *= n - 2
        three = b ** 3 * d3 + 3.0 * (b1 * b2)[:, None] * d2
        if lean is not None:
            three = three + 3.0 * b * b * s * X[:, 2] + 3.0 * b * s * s * X[:, 3] + s ** 3 * X[:, 4] \
                + 3.0 * (s * b2[:, None] + b * s2) * X[:, 0] + 3.0 * s * s2 * X[:, 1]
        w = parts(three)[:, 2]                  # (the part along the normal; Alias has none along the edge)
        x = _dot(f * (Q[:, 3] - 3.0 * Q[:, 2] + 3.0 * Q[:, 1] - Q[:, 0]), t)
        Q[:, 3] = (x[:, None] * t + w[:, None] * N) / f + 3.0 * Q[:, 2] - 3.0 * Q[:, 1] + Q[:, 0]
    return b2


def sections(A, EA, B, EB, ga, gb, beta, second=(None, None), even=False, free=None, tangent=None,
             straight=(False, False)):
    """The sections' CVs (m x n + 1 x 3) for beta1 and beta2 on both sides; returns also the beta2 used. even: the CVs that hold the continuity
    in even steps along the tangents (Form Factor), else as the raised cubic has them. free: beta1 for the inner CV beside an edge that holds its
    position only, and for the CV that carries G3 (Alias takes the arm of each point there, not the one that runs linearly).
    tangent: for each side the section's first derivative, its lean along the edge and the mixed derivatives (beta then holds its part
    along the surface's own)."""
    n = max(3, ga + gb + 1)
    p0, p3 = A[:, 0], B[:, 0]
    c = (p3 - p0) / 3.0
    q0, q3 = p0 + A[:, 1] * beta[0][:, None] / 3.0, p3 + B[:, 1] * beta[1][:, None] / 3.0
    if tangent is not None:
        q0, q3 = p0 + tangent[0][0] / 3.0, p3 + tangent[1][0] / 3.0
    own = beta if free is None else free
    if not ga:
        q0 = (p3 + B[:, 1] * own[1][:, None] / 3.0 if gb else p3) - c * (1.0 if gb else 2.0)
    if not gb:
        q3 = (p0 + A[:, 1] * own[0][:, None] / 3.0 if ga else p0) + c * (1.0 if ga else 2.0)
    if even:
        Q = np.stack([p0 + (q0 - p0) * (3.0 * j / n) for j in range(ga + 1)] + [p3 + (q3 - p3) * (3.0 * j / n) for j in range(gb, -1, -1)], axis=1)
    else:
        Q = _raised(np.stack([p0, q0, q3, p3], axis=1), n)
        if free is not None and ga and gb:      # G3: how far its last CV lies along the tangent comes from the arms of each point
            R = _raised(np.stack([p0, p0 + A[:, 1] * free[0][:, None] / 3.0, p3 + B[:, 1] * free[1][:, None] / 3.0, p3], axis=1), n)
            if ga >= 3:
                Q[:, 3] = R[:, 3]
            if gb >= 3:
                Q[:, -4] = R[:, -4]
    out = list(second)
    if ga >= 2:
        out[0] = _hold(Q, A, EA, ga, beta[0], second[0], tangent and tangent[0][1:], straight[0])
    if gb >= 2:
        Q = Q[:, ::-1].copy()
        out[1] = _hold(Q, B, EB, gb, beta[1], second[1], tangent and tangent[1][1:], straight[1])
        Q = Q[:, ::-1]
    return Q, out


def _hull(side, P, deg):
    """The share of the edge's hull length as a function on the edge's own basis (0 at its start, 1 at its end)."""
    kn = [0.0] * (deg + 1) + list(P) + [1.0] * (deg + 1)
    m = len(kn) - deg - 1
    g = np.array([sum(kn[i + 1:i + deg + 1]) / deg for i in range(m)])
    C = np.linalg.solve(_basis(kn, deg, g), side.at(g, 1)[0][:, 0])
    w = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))])
    if w[-1] <= 0.0:
        w = g
    w = w / w[-1]
    return lambda ts: _basis(kn, deg, ts) @ w


def build(sc, A, ea, B, eb, la, lb, ta=1.0, tb=1.0, trims=(False, False), tol=1e-5, angle=0.1, explicit=None, form_factor=None,
          old=False, flow=None, parts=((0.0, 1.0), (0.0, 1.0))):
    """The blend (V0 on A, V1 on B) and notes. A, B: non-rational surfaces, or the ribbon of a trim edge (trims). tol: scene units, angle: degrees.
    flow: Flow Control's (start, end), "EDGE", "DEFAULT" or "CONNECT" (G1 and G2, natural edges); parts: the part of each edge that is used.
    old: as v0.474.0 built it (rule "ALIAS2027B"): the tangents straight along the surfaces' own, the inner row beside a G0 edge off by up to 2 mm."""
    ga, gb = ORDER[la], ORDER[lb]
    a, b = Edge(sc, A, ea, part=parts[0]), Edge(sc, B, eb, part=parts[1])
    ends = np.array([0.0, 1.0])
    pa, pb = a.at(ends, 1)[0][:, 0], b.at(ends, 1)[0][:, 0]
    if np.linalg.norm(pa[0] - pb[0]) + np.linalg.norm(pa[1] - pb[1]) > np.linalg.norm(pa[0] - pb[1]) + np.linalg.norm(pa[1] - pb[0]):
        b = Edge(sc, B, eb, True, parts[1])
    natural = not any(trims)
    deg = 3 if not natural else max(a.deg, b.deg, 2)
    # (each side's knots, a double one twice; a ribbon's own knots mean nothing)
    own = [Counter() if t else Counter(round(x, 9) for x in s.inner) for s, t in zip((a, b), trims)]
    inner = sorted((own[0] | own[1]).elements())
    if explicit:
        deg = explicit["deg_u"]
    elif not natural:                           # (a natural edge of a higher degree with full knots beside a trim edge)
        inner = [x for x, m in sorted((own[0] | own[1]).items()) for _i in range(min(m, deg))]
    tips = tuple(bool(s.tips) for s in (a, b))
    apart = np.linalg.norm(pa - (pb[::-1] if b.turned else pb), axis=1)
    for s, g in ((a, ga), (b, gb)):
        for t in s.tips:
            s._tip(t)
            if apart[int(t)] > tol and (g >= 3 or g == 2 and t in s.sharp):
                raise ValueError("a side of the blend ends in a point of its surface, where " + ("the curvature has no limit: G1 at most" if t in s.sharp
                                                                                               else "its curvature is not the same all round: G2 at most"))
    if natural and form_factor is None and not any(tips) and not flow:
        ha, hb = (_hull(s, s.inner, s.deg) for s in (a, b))
        X0 = [s.at(ends) for s in (a, b)]
        b0 = arms(X0[0][0], X0[1][0], ga, gb, ta, tb)
        _q, c0 = sections(X0[0][0], X0[0][1], X0[1][0], X0[1][1], ga, gb, b0)
        # tangents that point away from the other edge: a third of the chord at every point
        ts = np.linspace(0.0, 1.0, 17)
        Da, Db = a.at(ts, 1)[0], b.at(ts, 1)[0]
        c = Db[:, 0] - Da[:, 0]
        linear = not (ga and gb) or bool(np.all((_dot(Da[:, 1], c) >= 0.0) & (_dot(Db[:, 1], c) <= 0.0)))
    else:
        linear = False

    def tangents(s, v, kn, second=False):
        """CVs on the knots kn of the sections' first derivative beside the edge s: those of the derivative across the edge times beta1 (v at the ends)
        along the edge's hull, each then moved along the surface's normal at its Greville point until the tangent plane holds. second: the same for beta2,
        not moved, and the knots."""
        base = first if deg == s.deg or explicit else kn        # (Alias multiplies before it adds spans, or after a raise from degree 1)
        g = _greville(base, deg)
        H, D = _basis(base, deg, g), s.at(g, 1)[0]
        P, T = np.linalg.solve(H, D[:, 0]), np.linalg.solve(H, D[:, 1])
        w = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        w = w / w[-1] if w[-1] > 0.0 else g
        V = T * (v[0] + (v[1] - v[0]) * w)[:, None]
        if second:
            return base, V
        g = _greville(kn, deg)
        V = np.linalg.solve(_basis(kn, deg, g), _basis(base, deg, g) @ V)
        ts = _samples(kn, deg)
        N, (D, E), (Dg, Eg) = _basis(kn, deg, ts), s.at(ts, 1), s.at(g, 1)
        up, to = _unit(np.cross(D[:, 1], E)), _unit(np.cross(Dg[:, 1], Eg))
        W = N @ V
        off = _dot(W, up)
        if np.degrees(np.max(np.abs(off) / np.maximum(np.linalg.norm(W, axis=1), 1e-300))) > KEPT:
            V[1:-1] -= to[1:-1] * np.linalg.lstsq(N[:, 1:-1] * (up @ to[1:-1].T), off, rcond=None)[0][:, None]
            split_first[0] |= base is not first
        return V

    def tangent(s, g, v, v2, kn, ts, D, E):
        """(beta1, beta2, (first derivative, its lean along the edge, mixed derivatives, beta2's lean)) at ts."""
        d1 = D[:, 1]
        aa, ab, bb = _dot(d1, d1), _dot(d1, E), _dot(E, E)
        det = np.maximum(aa * bb - ab * ab, 1e-300)

        def parts(W):
            x, y = _dot(W, d1), _dot(W, E)
            return (x * bb - y * ab) / det, (y * aa - x * ab) / det
        W = _basis(kn, deg, ts) @ tangents(s, v, kn)
        b, lean = parts(W)
        if g < 2:
            return b, None, (W, lean, None, None)
        base, V2 = tangents(s, v2, kn, True)
        b2, lean2 = parts(_basis(base, deg, ts) @ V2)
        return b, b2, (W, lean, s.mixed(ts), lean2)

    def rows(ts, kn):
        (DA, EA), (DB, EB) = a.at(ts), b.at(ts)
        if min(np.linalg.norm(DA[:, 1], axis=1).min(), np.linalg.norm(DB[:, 1], axis=1).min()) < 1e-300:
            raise ValueError("a side of the blend has no direction across its edge somewhere")
        if flow:
            lead = []
            for (M, x), D in zip(flow_angles((DA, EA, DB, EB), flow, ts), (DA, DB)):
                u = _unit(D[:, 1])
                lead.append(u * np.cos(x)[:, None] + np.cross(M, u) * np.sin(x)[:, None])
            la, lb = reach(lead[0], -lead[1], DB[:, 0] - DA[:, 0], ga, gb, form_factor)
            own, how = [], []
            for s, D, E, W in ((a, DA, EA, lead[0] * (3.0 * la * (ta if form_factor is None else 1.0))[:, None]),
                               (b, DB, EB, lead[1] * (3.0 * lb * (tb if form_factor is None else 1.0))[:, None])):
                aa, ab, bb, x, y = _dot(D[:, 1], D[:, 1]), _dot(D[:, 1], E), _dot(E, E), _dot(W, D[:, 1]), _dot(W, E)
                det = np.maximum(aa * bb - ab * ab, 1e-300)
                own.append((x * bb - y * ab) / det)
                how.append((W, (y * aa - x * ab) / det, s.mixed(ts), None, W))
            return sections(DA, EA, DB, EB, ga, gb, own, even=form_factor is not None, tangent=how)[0], (DA, EA), (DB, EB)
        if linear:
            mix = lambda v, h: None if v is None else v[0] + (v[1] - v[0]) * h(ts)          # noqa: E731
            if old:
                return sections(DA, EA, DB, EB, ga, gb, (mix(b0[0], ha), mix(b0[1], hb)), (mix(c0[0], ha), mix(c0[1], hb)))[0], (DA, EA), (DB, EB)
            split_first[0] = False
            (ba, sa, wa), (bb, sb, wb) = (tangent(s, g, b0[i], c0[i], kn, ts, D, E) for i, (s, g, D, E) in enumerate(((a, ga, DA, EA), (b, gb, DB, EB))))
            free = None if ga in (1, 2) and gb in (1, 2) else arms(DA, DB, ga, gb, ta, tb)
            return sections(DA, EA, DB, EB, ga, gb, (ba, bb), (sa, sb), free=free, tangent=(wa, wb))[0], (DA, EA), (DB, EB)
        return sections(DA, EA, DB, EB, ga, gb, arms(DA, DB, ga, gb, ta, tb, form_factor), even=form_factor is not None, straight=tips)[0], (DA, EA), (DB, EB)

    def net(kn):
        """G1 / G1 between natural edges: every CV beside an edge = the edge's CV + b / 3 of the CV of its derivative, b along the edge's hull."""
        g = _greville(kn, deg)
        H = _basis(kn, deg, g)
        out = []
        for s, v in ((a, b0[0]), (b, b0[1])):
            D = s.at(g, 1)[0]
            P, T = np.linalg.solve(H, D[:, 0]), np.linalg.solve(H, D[:, 1])
            w = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
            w = w / w[-1] if w[-1] > 0.0 else g
            out.append((P, P + T * ((v[0] + (v[1] - v[0]) * w) / 3.0)[:, None]))
        return np.stack([out[0][0], out[0][1], out[1][1], out[1][0]], axis=1).reshape(len(g), -1)
    n = max(3, ga + gb + 1)
    most = explicit["max_spans"] if explicit else MOST
    if explicit:
        inner = sorted(set(inner))
        if len(inner) + 1 > most:
            inner = [i / most for i in range(1, most)]
    first = [0.0] * (deg + 1) + inner + [1.0] * (deg + 1)
    split_first = [False]                       # (a degree raised from 1: Alias adds spans before it moves CVs)
    whole = (list(inner),) if old and linear and ga == gb == 1 and deg >= max(a.deg, b.deg) and not (explicit and len(own[0] | own[1]) + 1 > most) else None
    notes, best, last = [], None, False
    while True:
        kn = [0.0] * (deg + 1) + inner + [1.0] * (deg + 1)
        br = sorted({0.0, 1.0, *inner})
        ts = _samples(kn, deg)
        Y, SA, SB = rows(ts, kn)
        N = _basis(kn, deg, ts)
        Z = Y.reshape(len(ts), -1)
        C = np.zeros((N.shape[1], Z.shape[1]))
        C[0], C[-1] = Z[0], Z[-1]
        C[1:-1] = np.linalg.lstsq(N[:, 1:-1], Z - np.outer(N[:, 0], Z[0]) - np.outer(N[:, -1], Z[-1]), rcond=None)[0]
        if whole and inner == whole[0] and not last:        # (no spans of its own yet)
            C = net(kn)
        F = (N @ C).reshape(Y.shape)
        bad, worst = np.zeros(len(ts), dtype=bool), 0.0
        dk = np.array(kn)
        dC = (C[1:] - C[:-1]) * (deg / (dk[deg + 1:-1] - dk[1:-deg - 1]))[:, None]
        along = (_basis(kn[1:-1], deg - 1, ts) @ dC).reshape(len(ts), n + 1, 3)
        for (D, E), g, i, j in ((SA, ga, 0, 1), (SB, gb, -1, -2)):
            off = np.linalg.norm(F[:, i] - D[:, 0], axis=1) / tol
            if g:
                x, y = _unit(np.cross(E, D[:, 1])), _unit(np.cross(along[:, i], F[:, j] - F[:, i]))
                off = np.maximum(off, np.degrees(np.arctan2(np.linalg.norm(np.cross(x, y), axis=1), np.abs(_dot(x, y)))) / angle)
                if any(tips):                   # (both sides run into one point: no section there and nothing to measure)
                    off[np.linalg.norm(F[:, j] - F[:, i], axis=1) <= 0.01 * tol] = 0.0
            bad |= off > 1.0
            worst = max(worst, float(off.max()))
        if split_first[0] and kn == first and most > 1:
            bad[:] = True
        elif best is None or worst < best[0]:
            best = (worst, kn, C)
        if not bad.any():
            break
        split = [0.5 * (x + y) for x, y in zip(br, br[1:]) if np.any(bad[(ts >= x) & (ts <= y)])]
        if len(br) - 1 + len(split) > most and whole and not last and inner == whole[0]:
            last, best = True, None
            continue
        if len(br) - 1 + len(split) > most:
            notes.append(f"{len(br) - 1} span(s) do not hold the tolerances (Max. Spans)" if explicit else "the tolerances are not held along the blend")
            break
        inner = sorted(inner + split)
    _w, kn, C = best
    P = C.reshape(-1, 3)
    return (deg, n, kn, [0.0] * (n + 1) + [1.0] * (n + 1), len(C), n + 1, [tuple(map(float, q)) for q in P], None), notes
