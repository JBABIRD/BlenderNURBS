# SPDX-License-Identifier: GPL-3.0-or-later
"""Stitch And Seam (Alias Surfaces palette): seams, bulges, grooves and stitches along curves on surface.

Alias' tool clip: "Automates the creation of seams and stitching." The seam sections, the stitches and their
layout are Alias 2027.1's (alias_check/STITCH_SEAM_2027.md, read as CVs on flat plates with straight seams):

- a group `autostitch` with the seam surfaces (`seam` on the side n x t of the curve, `seam#2` on the other; Deck
  has one), one span along a straight seam, and one shell of stitches per side;
- French, Join and Baseball: a quintic from the strip's edge down to -Seam Depth at the seam, two knots inserted,
  the bulge added to three CVs; a groove cuts it into three pieces and pushes the middle of one down;
- Deck: one degree 7 curve that folds over the other side;
- a stitch is a thread of elliptic section (Stitch Diameter wide, flatter with the tautness) along a straight line
  whose ends turn down into the surface on a parabola;
- the surface under the strip is trimmed away (Trim Type Automatic).

On a curved surface French, Join and Baseball are built in the plane across the seam (curved_sections): the strip's
edges lie at the chord distance W from the seam line, the base leaves both along the surface and passes the seam
smoothly, the depth goes down the normal at the seam, the bulge up the normal at the strip's edge (Alias 2027.1, read
on curved surfaces). Deck's fold stands on the normal at the seam, its outer part leaves the strip's edge along the
surface with the surface's curvature (curved_deck).
"""

import hashlib
import json
import math
from contextlib import nullcontext
from functools import lru_cache

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from .nametable import object_named
from .trimregions import inside_loops
from .tuboffset import TRIM_TYPES, _continue, _extended, _knots, _sample_curve, fit_along

STITCH_KEY = "sc_stitch"          # on the group empty: the build spec (history)

SEAM_TYPES = [("FRENCH", "French", "Both sides roll into the seam, with grooves and top-stitching (Alias' default)"),
              ("DECK", "Deck", "Similar to a flat fell seam: one side rolls into the seam (Flip Seam Side: the other)"),
              ("JOIN", "Join", "Both sides roll into the seam, no top-stitching"),
              ("BASEBALL", "Baseball", "Both sides roll into the seam, stitches across it"),
              ("NONE", "None", "Stitches with no seam")]
FLOWS = [("DEFAULT", "Default", "The end edges stay perpendicular to the curve on surface"),
         ("EXTEND", "Extend", "The end edges are extended to the surface's edges (Alias' default)"),
         ("CONNECT", "Connect", "The end edges lie on the surface's edges"),
         ("EDGE_ALIGN", "Edge Align", "The end edges follow the surface's edges (as Connect)")]

# The thread's section (Alias' CVs): across / Stitch Diameter, height / thread height; degree 5, 3 spans, open below
THREAD_KV = [0.0] * 6 + [1 / 3, 2 / 3] + [1.0] * 6
THREAD = [(-.0436, 0.0), (-.2882, .02145), (-.6848, .3583), (-.5203, 1.2406), (.5203, 1.2406), (.6848, .3583),
          (.2882, .02145), (.0436, 0.0)]
SINK = 0.048                      # the thread's underside lies this x its height below the seam surface
SINK_BASEBALL = 0.23              # Baseball's lie deeper in the bulge
JITTER = 5.0                     # degrees either way at Stitch Jitter 1 (12 of Alias' angles, up to 4.3)
END_DEPTH = 0.55                  # its centre line ends this x its height below the seam surface
DECK_SHAPE = 1.1149               # Deck: the fold's growth per Seam Shape below 1
DECK_FLAT = 8 / 64.75             # Deck without a bulge: the fold's top x Seam Depth (the curve's middle at height 0)


# --------------------------------------------------------------------------- the seam's section

def _insert(C, kn, p, u, times=1):
    """Knot insertion (Boehm) for a curve in the (d, h) plane."""
    for _ in range(times):
        j = max(i for i in range(len(kn) - 1) if kn[i] <= u < kn[i + 1])
        Q = []
        for i in range(len(C) + 1):
            if i <= j - p:
                Q.append(C[i])
            elif i > j:
                Q.append(C[i - 1])
            else:
                a = (u - kn[i]) / (kn[i + p] - kn[i]) if kn[i + p] > kn[i] else 1.0
                Q.append((1 - a) * C[i - 1] + a * C[i])
        C, kn = np.array(Q), kn[:j + 1] + [u] + kn[j + 1:]
    return C, kn


@lru_cache(maxsize=256)
def _basis(kn, p, ts):
    from .curveedit import basis_matrix
    return basis_matrix(list(kn), p, np.array(ts))


def _eval(C, kn, p, ts):
    return np.tensordot(_basis(tuple(map(float, kn)), p, tuple(map(float, ts))), C, 1)


def _at_arc(C, kn, p, arcs):
    """Parameters where the arc length from the start reaches the given values (C: CVs x dimensions, or CVs x
    stations x dimensions: the stations' mean)."""
    t = np.linspace(0.0, 1.0, 4001)
    Q = _eval(C, kn, p, t).reshape(len(t), -1, C.shape[-1])
    L = np.concatenate([np.zeros((1, Q.shape[1])), np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=2), axis=0)])
    return [float(np.mean([np.interp(a, L[:, j], t) for j in range(Q.shape[1])])) for a in arcs]


def _bump(C, i0, kn, p, um, depth):
    """Alias' groove: the CVs i0, i0 + 1 moved down by depth along the section's normal at um."""
    e = 1e-5
    (ad, ah), (bd, bh) = _eval(C, kn, p, [um - e, um + e])
    n = np.array([-(bh - ah), bd - ad])
    n *= (1.0 if n[1] > 0 else -1.0) / np.linalg.norm(n)
    C = C.copy()
    C[i0:i0 + 2] -= depth * n
    return C


def section(side):
    """A seam side's section as Alias builds it: (degree, knots 0 .. 1, CVs (d, h), reference parameter). d is the
    distance from the seam line (negative: over the other side), h the height above the surface. French, Join and
    Baseball run from the strip's edge to the seam, Deck from the seam outwards (as Alias' V). The reference is the
    stitch line's parameter (the middle of the groove)."""
    D, B, W, O, G = side["depth"], side["bulge"], side["width"], side["offset"], side["groove_size"]
    s = min(max(side["shape"], 0.1), 1.0)
    if side["type"] == "DECK":
        from math import comb
        ts = np.linspace(0.0, 1.0, 2001)
        N = np.array([comb(7, i) * ts ** i * (1 - ts) ** (7 - i) for i in range(8)]).T
        low, high = N[:, 0] + N[:, 1], N[:, 2] + N[:, 3] + 0.25 * N[:, 4]
        if B > 0.0:                                  # the fold's top at Bulge Size
            lo, hi = 0.0, 8.0 * (B + D)
            for _ in range(60):
                m = 0.5 * (lo + hi)
                lo, hi = (lo, m) if float((m * high - D * low).max()) > B else (m, hi)
            T = 0.5 * (lo + hi)
        else:
            T = DECK_FLAT * D
        reach = max(D + B, 1e-6 * O)                 # the fold reaches Depth + Bulge past the seam (Seam Shape 1)
        flat = N[:, 4:] @ (np.array([5, 8, 11, 14]) / 14.0 * O)
        lo, hi = 0.0, 8.0 * reach + O
        for _ in range(60):
            m = 0.5 * (lo + hi)
            lo, hi = (lo, m) if float((m * (N[:, 1] + N[:, 2]) - flat).max()) > reach else (m, hi)
        w = 0.5 * (lo + hi) * (1.0 + DECK_SHAPE * (1.0 - s))
        C = np.array([[0, -D], [-w, -D], [-w, T], [0, T], [5 / 14 * O, T / 4], [8 / 14 * O, 0], [11 / 14 * O, 0],
                      [O, 0]], dtype=float)
        kn = [0.0] * 8 + [1.0] * 8
        Q = N @ C
        i0 = int(np.argmin(Q[:, 0]))                 # past the fold d grows
        half = 0.50179 * G                           # the groove about d = Offset - Groove Size
        ua, um, ub = (float(np.interp(x, Q[i0:, 0], ts[i0:])) for x in (O - G - half, O - G, O - G + half))
        if side["groove"] and G > 0.0:
            C, kn = _insert(C, kn, 7, ua, 7)
            C, kn = _insert(C, kn, 7, ub, 7)
            um = 0.5 * (ua + ub)
            C = _bump(C, 10, kn, 7, um, 0.25 * side["diameter"])
        return 7, kn, C, um
    e = 0.2 * W
    k = 0.942105 - 0.421053 * s                      # how far the handles reach towards the corner
    P, E, I = np.array([0.0, -D]), np.array([e, 0.0]), np.zeros(2)
    if side["type"] == "BASEBALL":                   # the corner softened: half way to the chord's foot
        I = np.array([e * D * D, -D * e * e]) / (2.0 * (e * e + D * D))
    C = np.array([[W, 0.0], [0.6 * W, 0.0], E, E + k * (I - E), P + k * (I - P), P])
    kn = [0.0] * 6 + [1.0] * 6
    cut = side["groove"] and G > 0.0
    if B > 0.0:
        for u in _at_arc(C, kn, 5, [f * W for f in ((0.5, 0.75) if cut else (0.333, 0.667))]):
            C, kn = _insert(C, kn, 5, u)
        C = C.copy()
        C[3:5, 1] += B
        z = C[5, 1] + 0.5 * B
        if I[0] > 0.0:                               # Baseball: not above the tangent at the seam
            z = min(z, C[5, 0] * (I[1] + D) / I[0] - D)
        C[5, 1] = max(z, C[5, 1])
    if cut:
        ua, ub = _at_arc(C, kn, 5, [0.5 * G, 1.5 * G])
        C, kn = _insert(C, kn, 5, ua, 5)
        C, kn = _insert(C, kn, 5, ub, 5)
        for f in (1 / 3, 2 / 3):
            C, kn = _insert(C, kn, 5, ua + f * (ub - ua))
        um = 0.5 * (ua + ub)
        C = _bump(C, 8, kn, 5, um, 0.125 * side["diameter"])
    else:
        um = _at_arc(C, kn, 5, [max(W - O, 0.0)])[0]
    return 5, kn, C, um


def curved_sections(sc, SX, fr, side, sigma, half_gap, up):
    """A French, Join or Baseball side's section at the stations fr on a curved surface, as Alias 2027.1 builds it in
    the plane across the seam: (knots, CVs x stations x 3 from the strip's edge to the seam, the stitch line's
    parameter). Flat surfaces give section(side). The base runs from the strip's edge (chord distance W from the seam
    line, with the surface's tangent and curvature there) to the corner both sides have in common, Seam Depth below it."""
    D, B, W, G = side["depth"], side["bulge"], side["width"], side["groove_size"]
    s = min(max(side["shape"], 0.1), 1.0)
    C, T, N = fr[1], fr[2], fr[4]
    if half_gap > 0.0:
        C, N = _feet(sc, SX, C + sigma * half_gap * fr[3], N)
        T = _unit(T - N * (T * N).sum(axis=1)[:, None])
    Sd = sigma * np.cross(N, T)                          # away from the seam
    b0, b1, Ne = {}, {}, {}
    for g in (1.0, -1.0):
        b0[g], Ne[g] = strip_edge(sc, SX, C, T, g * Sd, N, W)
    reach = 0.8 * W * W / np.linalg.norm(b0[1.0] - b0[-1.0], axis=1)[:, None]
    for g in b0:
        tq = _unit(np.cross(T, Ne[g]))
        tq *= np.where(((C - b0[g]) * tq).sum(axis=1) < 0.0, -1.0, 1.0)[:, None]
        b1[g] = b0[g] + reach * tq
    h, third = 0.02 * W, {}                              # the third CV: the surface's own curvature at the strip's edge
    for g in b0:
        bend = (strip_edge(sc, SX, C, T, g * Sd, N, W + h)[0] + strip_edge(sc, SX, C, T, g * Sd, N, W - h)[0] - 2.0 * b0[g]) / h ** 2
        third[g] = 2.0 * b1[g] - b0[g] + 1.25 * reach ** 2 * bend
    E = third[1.0]
    corner = 0.5 * (1.5 * (E + third[-1.0]) - 0.5 * (b1[1.0] + b1[-1.0]))
    n = up * N
    P = corner - D * n
    i0 = i1 = 0.0
    if side["type"] == "BASEBALL":                       # as in section()
        e = 0.2 * W
        i0, i1 = e * D * D / (2.0 * (e * e + D * D)), -D * e * e / (2.0 * (e * e + D * D))
    I = corner + i0 * Sd + i1 * n
    k = 0.942105 - 0.421053 * s
    Q = np.array([b0[1.0], b1[1.0], E, E + k * (I - E), P + k * (I - P), P])
    kn = [0.0] * 6 + [1.0] * 6
    cut = side["groove"] and G > 0.0
    if B > 0.0:
        nb = up * Ne[1.0]
        for u in _at_arc(Q, kn, 5, [f * W for f in ((0.5, 0.75) if cut else (0.333, 0.667))]):
            Q, kn = _insert(Q, kn, 5, u)
        Q = Q.copy()
        Q[3:5] += B * nb
        rise = np.full(len(C), 0.5 * B)
        if i0 > 0.0:                                     # Baseball: not above the tangent at the seam
            x, z = ((Q[5] - corner) * Sd).sum(axis=1), ((Q[5] - corner) * n).sum(axis=1)
            rise = np.clip(x * (i1 + D) / i0 - D - z, 0.0, rise)
        Q[5] += rise[:, None] * nb
    if not cut:
        return kn, Q, _at_arc(Q, kn, 5, [max(W - side["offset"], 0.0)])[0]
    ua, ub = _at_arc(Q, kn, 5, [0.5 * G, 1.5 * G])
    Q, kn = _insert(Q, kn, 5, ua, 5)
    Q, kn = _insert(Q, kn, 5, ub, 5)
    for f in (1 / 3, 2 / 3):
        Q, kn = _insert(Q, kn, 5, ua + f * (ub - ua))
    um = 0.5 * (ua + ub)
    m = section_normal(Q, kn, 5, um, T, n)
    Q = Q.copy()
    Q[8:10] -= 0.125 * side["diameter"] * m
    return kn, Q, um


def curved_deck(sc, SX, fr, side, sigma, up):
    """Deck's section at the stations fr on a curved surface (as curved_sections, from the seam outwards): the first
    four CVs stand on the normal at the seam, the last four follow the surface from the strip's edge at 1.5 x Seam
    Offset per V, position to third derivative; a quarter of the fold's height on the fifth."""
    O, G = side["offset"], side["groove_size"]
    C, T, N = fr[1], fr[2], fr[4]
    Sd, n = sigma * np.cross(N, T), up * N
    flat = section(dict(side, groove=False))[2]
    D, reach, top = side["depth"], -flat[1, 0], flat[2, 1]
    arc = [strip_edge(sc, SX, C, T, Sd, N, O * (1.0 - 0.1 * i))[0] for i in range(5)]
    d = np.linalg.norm(np.diff(arc, axis=0), axis=2).mean(axis=1)
    x = np.concatenate([[0.0], np.cumsum(d)]) / (1.5 * O)
    A = np.linalg.solve(np.vander(x, 5, increasing=True), np.array(arc).reshape(5, -1)).reshape(5, *C.shape)
    r = [A[0], A[0] + A[1] / 7.0]
    r.append(2 * r[1] - r[0] + A[2] / 21.0)
    r.append(3 * r[2] - 3 * r[1] + r[0] + A[3] / 35.0)
    Q = np.array([C - D * n, C - D * n - reach * Sd, C + top * n - reach * Sd, C + top * n,
                  r[3] + 0.25 * top * n, r[2], r[1], r[0]])
    kn = [0.0] * 8 + [1.0] * 8
    ts = np.linspace(0.0, 1.0, 2001)
    x = ((_eval(Q, kn, 7, ts) - C) * Sd).sum(axis=2).mean(axis=1)
    i0 = int(np.argmin(x))                           # past the fold it grows
    half = 0.50179 * G
    ua, um, ub = (float(np.interp(v, x[i0:], ts[i0:])) for v in (O - G - half, O - G, O - G + half))
    if side["groove"] and G > 0.0:
        Q, kn = _insert(Q, kn, 7, ua, 7)
        Q, kn = _insert(Q, kn, 7, ub, 7)
        um = 0.5 * (ua + ub)
        m = section_normal(Q, kn, 7, um, T, n)
        Q = Q.copy()
        Q[10:12] -= 0.25 * side["diameter"] * m
    return kn, Q, um


def section_normal(Q, kn, deg, um, T, n):
    """The normals of the sections Q (CVs x stations x 3) at um in the planes across T, on the side of n."""
    a, b = _eval(Q, kn, deg, [max(um - 1e-5, 0.0), min(um + 1e-5, 1.0)])
    m = _unit(np.cross(T, b - a))
    return m * np.where((m * n).sum(axis=1) < 0.0, -1.0, 1.0)[:, None]


def strip_edge(sc, SX, C, T, Sd, N, W):
    """The points of SX in the planes across T at the distance W (straight) from the points C, on the side Sd, and
    the surface's normals there."""
    Q = C + W * Sd
    for _ in range(12):
        P, Nq = _feet(sc, SX, Q, N)
        d = P - C
        err = C + W * _unit(d - T * (d * T).sum(axis=1)[:, None]) - P
        if float(np.abs(err).max()) < 1e-7 * W:
            break
        Q = Q + err
    return P, Nq


# --------------------------------------------------------------------------- the surfaces under the strip

def _domain(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def _closest_runs(sc, S, Qs):
    """The closest points on S for many sets of points, each set in order along a path: [(uv, points, normals)]."""
    if not Qs:
        return []
    counts = [len(Q) for Q in Qs]
    uv, P, N = (np.frombuffer(b, dtype=np.float64) for b in sc.surface_closest_runs(S, np.concatenate(Qs).tobytes(), counts))
    cut = np.cumsum(counts)[:-1]
    return list(zip(np.split(uv.reshape(-1, 2), cut), np.split(P.reshape(-1, 3), cut), np.split(N.reshape(-1, 3), cut)))


def _turned(N, N_ref):
    """The normals N as unit vectors on the side of N_ref."""
    N = N / np.linalg.norm(N, axis=1)[:, None]
    N[(N * N_ref).sum(axis=1) < 0.0] *= -1.0
    return N


class Skin:
    """What a strip lies on: [(surface, its trim loops (empty: untrimmed))], the seam's own surface first, then the
    neighbours of Alias' Add Primary. Past the edge of them all the nearest one goes on (extended by amount)."""

    def __init__(self, sc, parts, amount):
        self.sc = sc
        self.parts = [(S, [[tuple(map(float, p)) for p in lp] for lp in loops]) for S, loops in parts]
        self.ext = [_extended(sc, S, amount) for S, _loops in parts]

    def feet(self, Q, N_ref):
        """The closest points (and normals, on the side of N_ref) for many points."""
        return self.feet_many([Q], [N_ref])[0]

    def feet_many(self, Qs, N_refs):
        """feet for many sets of points at once, on all cores (the points of a set in order along a path): [(points, normals)]."""
        Qs = [np.asarray(Q, dtype=np.float64).reshape(-1, 3) for Q in Qs]
        if len(self.parts) == 1:
            out = [(P, N) for _uv, P, N in _closest_runs(self.sc, self.ext[0], Qs)]
        else:
            near = [_closest_runs(self.sc, S, Qs) for S, _loops in self.parts]
            out, past = [], [[] for _ in self.parts]
            for r, Q in enumerate(Qs):
                D = np.array([np.linalg.norm(Q - x[r][1], axis=1) for x in near])
                pick = np.argmin(D - 1e-9 * (1.0 + D.max()) * (np.arange(len(D)) == 0)[:, None], axis=0)
                P = np.array([near[i][r][1][j] for j, i in enumerate(pick)])
                N = np.array([near[i][r][2][j] for j, i in enumerate(pick)])
                out.append((P, N))
                for i, (S, _loops) in enumerate(self.parts):       # past the edge of them all: the nearest one extended
                    (u0, u1), (v0, v1) = _domain(S)
                    e = 1e-9
                    uv = near[i][r][0]
                    beyond = [j for j in np.nonzero(pick == i)[0]
                              if not (u0 + e * (u1 - u0) < uv[j][0] < u1 - e * (u1 - u0)
                                      and v0 + e * (v1 - v0) < uv[j][1] < v1 - e * (v1 - v0))]
                    if beyond:
                        past[i].append((r, beyond))
            for i, rows in enumerate(past):
                for (r, beyond), (_uv, P, N) in zip(rows, _closest_runs(self.sc, self.ext[i], [Qs[r][j] for r, j in rows])):
                    out[r][0][beyond], out[r][1][beyond] = P, N
        return [(P, _turned(N, N_ref)) for (P, N), N_ref in zip(out, N_refs)]

    def holds(self, p, e=1e-7):
        """Does p's closest point lie inside one of the surfaces (its trimmed part), not on the edge?"""
        for S, loops in self.parts:
            cu, cv, _d = self.sc.surface_closest(S, tuple(map(float, p)))
            (u0, u1), (v0, v1) = _domain(S)
            if (u0 + e * (u1 - u0) < cu < u1 - e * (u1 - u0) and v0 + e * (v1 - v0) < cv < v1 - e * (v1 - v0)
                    and (not loops or inside_loops((cu, cv), loops))):
                return True
        return False


def off_surface(sc, S, crv, tol):
    """Does the whole curve lie beside S (its closest points all on S's edge and away from it)?"""
    (u0, u1), (v0, v1) = _domain(S)
    for q in _sample_curve(sc, crv, 11)[0]:
        cu, cv, d = sc.surface_closest(S, tuple(map(float, q)))
        if d <= 10.0 * tol or (u0 < cu < u1 and v0 < cv < v1):
            return False
    return True


def uv_beyond(sc, S, pts):
    """Parameters of points on S; a point past S's edge gets parameters outside its domain (straight on along S's
    derivatives at the edge)."""
    (u0, u1), (v0, v1) = _domain(S)
    out = []
    for p in pts:
        cu, cv, d = sc.surface_closest(S, tuple(map(float, p)))
        if d > 0.0 and not (u0 < cu < u1 and v0 < cv < v1):
            D = sc.surface_derivs(S, cu, cv, 1)
            J = np.stack([D[1][0], D[0][1]], axis=1)
            a, b = np.linalg.lstsq(J, np.asarray(p, dtype=np.float64) - np.array(D[0][0]), rcond=None)[0]
            cu, cv = cu + float(a), cv + float(b)
        out.append((cu, cv))
    return out


def cut_band(ob, A, B):
    """Trim the band between the uv polylines A and B (the same stations, parameters outside the domain allowed) out
    of ob's regions. False when nothing of the surface lies under it or nothing would be left."""
    from . import rebuild_display
    from .importing import TRIM_KEY, invalidate_contacts
    from .surfedit import current_loops, domain, sworld
    from .trimregions import Regions
    dom = domain(sworld(ob))
    A, B = np.asarray(A, dtype=np.float64), np.asarray(B, dtype=np.float64)
    size = max(dom[0][1] - dom[0][0], dom[1][1] - dom[1][0])
    if max(np.abs(A[0] - A[-1]).max(), np.abs(B[0] - B[-1]).max()) < 1e-6 * size:      # a ring
        lines = [np.concatenate([X[:-1], X[:1]]) for X in (A, B)]
    else:
        lines = [np.concatenate([A, B[::-1], A[:1]])]
    R = Regions(current_loops(ob), lines, dom)
    quads = [(A[i], A[i + 1], B[i + 1], B[i]) for i in range(len(A) - 1)]

    def under(p):
        for q in quads:                                  # (a quad of a tight bend may cross itself: its two triangles)
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                s = [(b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) for a, b in zip(tri, tri[1:] + tri[:1])]
                if min(s) >= 0.0 or max(s) <= 0.0:
                    return True
        return False
    faces = R.faces()
    rest = [f for f in faces if not under(R.sample_uv(f))]
    if not rest or len(rest) == len(faces):
        return False
    ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in R.boundary(rest)]})
    rebuild_display(ob)
    invalidate_contacts()
    return True


# --------------------------------------------------------------------------- stations along the curve


def stations(sc, S, crv, flow0, flow1, rng=(0.0, 1.0), n=41, SX=None, pad=0.0, width=0.0, sides=(1.0, -1.0)):
    """Frames along a curve on S (as tuboffset.frames_on_surface), over the Modify Range part of the curve,
    continued at an end to S's edge for Flow Extend (when that end lies inside S), and pad further at such an end
    (the centres then lie on SX, S extended). Alias: a curve that ends inside S goes on straight to S's edge; width:
    Flow Extend goes on until the strip's corners, width off the curve on both sides (sides: 0 the curve itself),
    have left S too, Default draws
    the ends back until both corners lie in S: (arc lengths, centres, tangents, sides n x t, normals). At a side of S closed to a point (sc: a
    pointedge.Beside) S has no width and cannot be carried on: there the other flows begin where the strip's width is reached."""
    P, T, sl = _sample_curve(sc, crv)
    L = float(sl[-1])
    (u0, u1), (v0, v1) = _domain(S)
    tiny = 1e-7 * max(u1 - u0, v1 - v0)
    skin = SX if isinstance(SX, Skin) and (len(SX.parts) > 1 or SX.parts[0][1]) else None      # trimmed, or neighbours
    several = skin is not None and len(skin.parts) > 1
    Nn = []
    for q in P:
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, q)))
        Nn.append(sc.surface_eval(S, [(cu, cv)])[1][0])
    Nn = np.array(Nn)
    if several:                                          # the curve may run on over the neighbours
        Nn = skin.feet(P, Nn)[1]
        for i in range(1, len(Nn)):
            if float(Nn[i] @ Nn[i - 1]) < 0.0:
                Nn[i] = -Nn[i]

    ends_inside = []
    for q in (P[0], P[-1]):
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, q)))
        a, b = (cu - u0) / (u1 - u0), (cv - v0) / (v1 - v0)
        ends_inside.append(1e-3 < a < 1.0 - 1e-3 and 1e-3 < b < 1.0 - 1e-3)
        if skin and ends_inside[-1]:                     # at a trimmed edge: not inside
            end = len(ends_inside) - 1
            ends_inside[-1] = skin.holds(P[-end] + T[-end] * (2 * end - 1) * 2e-3 * L)

    def at(s):
        if 0.0 <= s <= L:
            return [np.array([np.interp(s, sl, A[:, k]) for k in range(3)]) for A in (P, T, Nn)]
        end = 0 if s < 0.0 else 1
        if ends_inside[end]:
            return [P[-end] + T[-end] * (s - end * L), T[-end], Nn[-end]]
        return [_continue(sl, A, s, end)[0] for A in (P, T, Nn)]

    def inside(s):
        if skin:
            return skin.holds(at(s)[0])
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, at(s)[0])))
        return u0 + tiny < cu < u1 - tiny and v0 + tiny < cv < v1 - tiny

    def frame(s):
        p, t, nn = at(float(s))
        q, nn = _foot(sc, S if SX is None or (0.0 <= s <= L and not several) else SX, p, nn)
        t = t - nn * float(t @ nn)
        t /= np.linalg.norm(t)
        return np.array(q), t, np.cross(nn, t), nn

    def corners(s):
        """How many of the strip's two corners at s lie inside S."""
        c, t, sd, nn = (x[None] for x in frame(s))
        n_in = 0
        for g in sides:
            p = strip_edge(sc, SX, c, t, g * sd, nn, width)[0][0] if g else c[0]
            e = 1e-6
            if skin:
                n_in += skin.holds(p, e)
                continue
            cu, cv, _d = sc.surface_closest(S, tuple(map(float, p)))
            n_in += u0 + e * (u1 - u0) < cu < u1 - e * (u1 - u0) and v0 + e * (v1 - v0) < cv < v1 - e * (v1 - v0)
        return n_in

    def corners_inside(s):
        return corners(s) > 0

    def drawn_back(s_end, sign):
        """How far inwards from s_end both corners lie in S (0 when nothing changes within half the curve)."""
        if corners(s_end + sign * 1e-4 * L) == 2:
            return 0.0
        step = L / 40.0
        for k in range(1, 21):
            if corners(s_end + sign * k * step) == 2:
                lo, hi = (k - 1) * step, k * step
                for _ in range(40):
                    mid = 0.5 * (lo + hi)
                    lo, hi = (lo, mid) if corners(s_end + sign * mid) == 2 else (mid, hi)
                return hi
        return 0.0

    def reach(s_end, sign, inside=inside):
        """How far the curve continues from s_end (sign -1: before the start) until it leaves S."""
        step = L / 40.0
        if not inside(s_end + sign * 1e-4 * L):
            return 0.0
        s, k = s_end, 0
        while inside(s + sign * step) and k < 200:
            s += sign * step
            k += 1
        lo, hi = s, s + sign * step
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if inside(mid) else (lo, mid)
        return abs(lo - s_end)

    def wide_from(s_end, sign):
        """How far inwards from s_end, a point of S, the strip has its width (0: the end does not lie in such a point, or nowhere on half the curve)."""
        if not getattr(sc, "in_point", lambda *_a: False)(S, P[0 if s_end == 0.0 else -1]):
            return 0.0

        def fits(s):
            c, t, sd, nn = (x[None] for x in frame(s))
            return all(abs(float((strip_edge(sc, SX, c, t, g * sd, nn, 1.25 * width)[0][0] - c[0]) @ t[0])) < 1e-5 * width for g in sides if g)
        lo, hi = 0.0, 0.0
        while not fits(s_end + sign * hi):
            lo, hi = hi, hi + L / 80.0
            if hi > 0.5 * L:
                return 0.0
        for _ in range(30 if hi else 0):
            mid = 0.5 * (lo + hi)
            lo, hi = (lo, mid) if fits(s_end + sign * mid) else (mid, hi)
        return hi

    a, b = sorted((min(max(rng[0], 0.0), 1.0) * L, min(max(rng[1], 0.0), 1.0) * L))
    if b - a <= 1e-9 * (1.0 + L):
        raise ValueError("the range along the curve is empty")
    ring = (np.linalg.norm(P[0] - P[-1]) < 1e-5 * L and float(T[0] @ T[-1]) > math.cos(math.radians(1.0))
            and b - a > (1.0 - 1e-9) * L)                # a closed curve: once round, no ends
    if ring:
        flow0 = flow1 = ""
    if not ring and a <= 0.0 and flow0 != "DEFAULT":
        e = reach(0.0, -1.0)
        if flow0 == "EXTEND" and width > 0.0 and SX is not None:
            e += reach(-e, -1.0, corners_inside)
        a -= e + pad
    if not ring and b >= L and flow1 != "DEFAULT":
        e = reach(L, 1.0)
        if flow1 == "EXTEND" and width > 0.0 and SX is not None:
            e += reach(L + e, 1.0, corners_inside)
        b += e + pad
    if width > 0.0 and SX is not None:
        if a <= 0.0 and flow0 == "DEFAULT":
            a += drawn_back(a, 1.0)
        if b >= L and flow1 == "DEFAULT":
            b -= drawn_back(b, -1.0)
        if a == 0.0 and flow0 and flow0 != "DEFAULT":
            a = wide_from(0.0, 1.0)
        if b == L and flow1 and flow1 != "DEFAULT":
            b -= wide_from(L, -1.0)
    ss = np.linspace(a, b, n)
    C, Tt, Sd, NN = [], [], [], []
    for s in ss:
        for lst, x in zip((C, Tt, Sd, NN), frame(ss[0] if ring and s == ss[-1] else s)):
            lst.append(x)
    return ss, np.array(C), np.array(Tt), np.array(Sd), np.array(NN)


def _inside_domain(S, uv):
    (u0, u1), (v0, v1) = _domain(S)
    e = 1e-9 * max(u1 - u0, v1 - v0)
    return u0 + e < uv[0] < u1 - e and v0 + e < uv[1] < v1 - e


def strip_line(sc, S, pts, loops=()):
    """The strip's edge (its points at the stations) as a uv polyline on S: the stations whose point lies in S (in its
    trimmed part: loops), with the crossing of S's edge (the clamped closest point; a trimmed edge: bisected) at both
    ends. (uv, points)"""
    held = (lambda uv: _inside_domain(S, uv) and inside_loops(uv, loops)) if loops else (lambda uv: _inside_domain(S, uv))
    rows = []
    for p in pts:
        uv = sc.surface_closest(S, tuple(map(float, p)))[:2]
        rows.append((uv, held(uv)))
    ins = [i for i, (_uv, f) in enumerate(rows) if f]
    if not ins:
        return [], []
    i0, i1 = max(ins[0] - 1, 0), min(ins[-1] + 1, len(rows) - 1)
    uv = [rows[i][0] for i in range(i0, i1 + 1)]
    if loops:
        for end, i, j in ((0, i0, ins[0]), (-1, i1, ins[-1])):
            a, b = np.array(rows[i][0]), np.array(rows[j][0])
            for _ in range(40 if i != j else 0):
                m = 0.5 * (a + b)
                a, b = (a, m) if held(tuple(m)) else (m, b)
            if i != j:
                uv[end] = (float(b[0]), float(b[1]))
    return uv, [tuple(p) for p in sc.surface_eval(S, uv)[0]]


def _frames_at(fr, s):
    """The frames at many arc lengths s: (centres, tangents, sides, normals)."""
    ss = fr[0]
    c, t, _sd, nn = (np.stack([np.interp(s, ss, A[:, k]) for k in range(3)], axis=1) for A in fr[1:])
    nn /= np.linalg.norm(nn, axis=1)[:, None]
    t = t - nn * (t * nn).sum(axis=1)[:, None]
    t /= np.linalg.norm(t, axis=1)[:, None]
    return c, t, np.cross(nn, t), nn


def _past(fr, s):
    """_frames_at, going on straight past the seam's ends."""
    on = np.minimum(np.maximum(s, fr[0][0]), fr[0][-1])
    c, t, sd, nn = _frames_at(fr, on)
    return c + (s - on)[:, None] * t, t, sd, nn


def _foot(sc, SX, q, n_ref):
    """The point of SX closest to q and SX's normal there, turned to the side of n_ref."""
    if isinstance(SX, Skin):
        P, N = SX.feet([q], np.array([n_ref]))
        return P[0], N[0]
    cu, cv, _d = sc.surface_closest(SX, tuple(map(float, q)))
    (p,), (nq,) = sc.surface_eval(SX, [(cu, cv)])
    nq = np.array(nq)
    if float(nq @ n_ref) < 0.0:
        nq = -nq
    return np.array(p), nq / np.linalg.norm(nq)


def _feet(sc, SX, Q, N_ref):
    """_foot for many points: (points, normals)."""
    return _feet_many(sc, SX, [Q], [N_ref])[0]


def _feet_many(sc, SX, Qs, N_refs):
    """_feet for many sets of points at once: [(points, normals)]."""
    if isinstance(SX, Skin):
        return SX.feet_many(Qs, N_refs)
    return [(P, _turned(N, N_ref)) for (_uv, P, N), N_ref in zip(_closest_runs(sc, SX, [np.asarray(Q, dtype=np.float64) for Q in Qs]), N_refs)]


def _together(sc, SX, steps, tick, batch=256):
    """What many generators return, each of which yields (points, normals) and is sent _feet's answer: `batch` of them taken side
    by side, their points measured in one call. tick(n): n more are done."""
    out = []
    for at in range(0, len(steps), batch):
        part = steps[at:at + batch]
        res, want = [None] * len(part), {}
        got = dict.fromkeys(range(len(part)))
        while got:
            for i, r in got.items():
                try:
                    want[i] = part[i].send(r)
                except StopIteration as e:
                    res[i] = e.value
            got = dict(zip(want, _feet_many(sc, SX, *zip(*want.values())))) if want else {}
            want = {}
        out += res
        tick(len(part))
    return out


def _unit(A):
    return A / np.linalg.norm(A, axis=-1)[..., None]


# --------------------------------------------------------------------------- seam surfaces

def meet_edges(sc, S, fr, ku, Q, ends, tol, across):
    """Flow Connect / Edge Align: the seam surface's ends (ends: start, end) moved onto S's edges: every CV row along
    the seam cut or continued where it leaves S. fit_along's result."""
    from .curveedit import basis_matrix
    (u0, u1), (v0, v1) = _domain(S if not isinstance(S, Skin) else S.parts[0][0])
    ss = np.linspace(0.0, 1.0, len(fr[0]))
    eu, ev = 1e-7 * (u1 - u0), 1e-7 * (v1 - v0)

    def inside(j, t):
        p = basis_matrix(list(ku), 5, np.array([t]))[0] @ Q[:, j]
        if isinstance(S, Skin):
            return S.holds(p)
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, p)))
        return u0 + eu < cu < u1 - eu and v0 + ev < cv < v1 - ev
    tracks = np.zeros((len(ss), Q.shape[1], 3))
    for j in range(Q.shape[1]):
        lim = [0.0, 1.0]
        for end in (0, 1):
            if not ends[end]:
                continue
            x = [abs(end - k / 40.0) for k in range(21)]
            k = next((k for k in range(21) if inside(j, x[k])), 0)
            if k:
                out, ins = x[k - 1], x[k]
                for _ in range(30):
                    mid = 0.5 * (out + ins)
                    out, ins = (out, mid) if inside(j, mid) else (mid, ins)
                lim[end] = ins
        tracks[:, j] = basis_matrix(list(ku), 5, lim[0] + (lim[1] - lim[0]) * ss) @ Q[:, j]
    return fit_along(fr, tracks, tol, across=across)


def seam_surface(sc, SX, fr, side, sigma, half_gap, up, tol, S=None, meet=(False, False)):
    """One seam side as a surface: U along the seam, V across as Alias (section). sigma +1: the side n x t; up -1:
    Flip Surface Side. meet: start / end on S's edges (Connect, Edge Align). (surface, spans along, deviation)"""
    if side["type"] == "DECK":
        deg, (kv, Q, um) = 7, curved_deck(sc, SX, fr, side, sigma, up)
    else:
        deg, (kv, Q, um) = 5, curved_sections(sc, SX, fr, side, sigma, half_gap, up)
    side["line"] = (fr[0], _eval(Q, kv, deg, [um])[0], section_normal(Q, kv, deg, um, fr[2], up * fr[4]))
    ku, Q, spans, dev = fit_along(fr, Q.transpose(1, 0, 2), tol, across=(deg, kv))
    if any(meet):
        ku, Q, spans, dev = meet_edges(sc, S, fr, ku, Q, meet, tol, (deg, kv))
    return _oriented(sc, deg, ku, kv, Q, um, fr, up), spans, dev


def _oriented(sc, deg, ku, kv, Q, um, fr, up):
    """The seam surface of the CVs Q (along x across x 3), its normals along the surface's (as the bulge)."""
    nu, nv = Q.shape[0], Q.shape[1]
    surf = (5, deg, list(ku), list(kv), nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)
    nrm = np.array(sc.surface_eval(surf, [(0.5, um)])[1][0])
    if float(nrm @ fr[4][len(fr[4]) // 2]) * up < 0.0:
        Q = Q[::-1]
        ku = [ku[0] + ku[-1] - x for x in reversed(ku)]
        surf = (5, deg, list(ku), list(kv), nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)
    return surf


# --------------------------------------------------------------------------- stitches

def stitch_positions(length, pitch):
    """Arc lengths of the stitch centres from the start: as many pitches as fit, centred (Alias)."""
    n = int(math.floor(length / pitch - 1e-6))           # a length of exactly n pitches holds n - 1 in Alias
    if n < 1:
        return []
    first = 0.5 * (length - (n - 1) * pitch)
    return [first + i * pitch for i in range(n)]


def baseball_positions(length, spacing, diameter, reach):
    """Arc lengths where Baseball's stitches leave the seam (Alias): Stitch Spacing apart, the last one left out
    when its end would pass the seam's end, centred."""
    sp = max(spacing, 0.05 * diameter)
    n = int(math.floor((length - diameter) / sp + 1e-9))
    first = 0.5 * (length - diameter - n * sp)
    if n > 1 and first + (n - 1) * sp + reach > length + 1e-9 * (1.0 + length):
        n -= 1
        first += 0.5 * sp
    return [first + i * sp for i in range(max(n, 0))]


def _flat_part(tau):
    """The straight part of a stitch's half length (Alias: 0.097 / 0.539 / 0.899 at Tautness 0 / 0.5 / 1)."""
    return 0.0966 + 0.9660 * tau - 0.1632 * tau * tau


def _piece(tracks, us, spans, t0=None, t1=None):
    """Degree 5 fit (uniform spans) of CV tracks (samples x CVs x 3) at parameters us: the ends exact, the second
    CV from an end on the direction t0 / t1 there. (inner knots, CVs)"""
    kv = _knots(5, spans)
    Bm = _basis(tuple(kv), 5, tuple(map(float, us)))
    n, m, K = Bm.shape[1], tracks.shape[1], len(us)
    X = np.zeros((n, m, 3))
    X[0], X[-1] = tracks[0], tracks[-1]
    rhs = tracks - Bm[:, 0][:, None, None] * X[0] - Bm[:, -1][:, None, None] * X[-1]
    held = [(i, end, td) for i, end, td in ((1, 0, t0), (n - 2, n - 1, t1)) if td is not None]
    for i, end, _td in held:
        rhs = rhs - Bm[:, i][:, None, None] * X[end]
    free = [i for i in range(1, n - 1) if i not in [h[0] for h in held]]
    A = np.zeros((3 * K, 3 * len(free) + len(held)))
    for q, i in enumerate(free):
        for c in range(3):
            A[c::3, 3 * q + c] = Bm[:, i]
    for q, (i, _end, td) in enumerate(held):
        A[:, 3 * len(free) + q] = np.outer(Bm[:, i], td).reshape(-1)
    sol = np.linalg.lstsq(A, rhs.transpose(0, 2, 1).reshape(3 * K, m), rcond=None)[0]
    for q, i in enumerate(free):
        X[i] = sol[3 * q:3 * q + 3].T
    for q, (i, end, td) in enumerate(held):
        X[i] = X[end] + sol[3 * len(free) + q][:, None] * td
    return kv[6:-6], X


def _thread(pieces, breaks):
    """The thread's surface from fitted pieces joined C0 in the knots (as Alias), U over breaks."""
    ku, rows = [breaks[0]] * 6, [pieces[0][1][0]]
    for (inner, X), a, b in zip(pieces, breaks[:-1], breaks[1:]):
        ku += [a + (b - a) * x for x in inner] + [b] * (5 if b != breaks[-1] else 6)
        rows += list(X[1:])
    Q = np.array(rows)
    return (5, 5, ku, list(THREAD_KV), Q.shape[0], Q.shape[1], [tuple(q) for q in Q.reshape(-1, 3).tolist()], None)


def _rings(centres, sides, normals, width, height):
    """The thread's section at every centre: stations x CVs x 3."""
    a, h = np.array(THREAD).T[:, None, :, None]
    return centres[:, None] + width * a * sides[:, None] + height * (h - 0.5) * normals[:, None]


def stitch_steps(frame, ref, spec, angle, K=15):
    """One stitch as Alias: frame = (seam point, tangent, side away from the seam, surface normal, offset of the
    seam's half gap), ref = the stitch line on the side's section (d, h, normal). It runs along the tangent turned
    by angle (radians) in the seam's plane there, its ends turn down on a parabola. Degree 5 x 5. (A generator for _together.)"""
    c, t, sd, nn, g2 = frame
    up, Dm, tau = spec["up"], spec["stitch_diameter"], spec["tautness"]
    d0, h0, n2 = ref
    H = Dm * (1.0 - 0.5 * tau)
    X = 0.5 * spec["stitch_length"] / max(math.cos(angle), 0.1)
    tr = math.cos(angle) * t - math.sin(angle) * np.cross(nn, t)
    along = float(tr @ sd)                               # distance from the seam gained per length
    slope = -n2[0] / n2[1]
    g = _flat_part(tau)

    us = np.linspace(0.0, 1.0, K)
    n = 1 if spec["quick_stitch"] else 3
    bend = X * (1.0 - (1.0 - g) * us * us)               # from the buried end (u 0) to where it runs straight (1)
    xs = np.concatenate([-bend, np.linspace(-g * X, g * X, K), bend[::-1]])
    P, Nq = yield c + (g2 + d0) * sd + xs[:, None] * tr, nn
    out = _unit(sd - Nq * (Nq @ sd)[:, None])
    N = n2[0] * out + n2[1] * up * Nq
    T = _unit(tr - N * (N @ tr)[:, None])
    S = np.cross(N, T)
    O = P + (up * (h0 + slope * xs * along))[:, None] * Nq
    rise = END_DEPTH + 0.5 - SINK
    z = H * (-END_DEPTH + rise * (2.0 * us - us * us))
    a, b = 2.0 * (1.0 - g) * us * X, 2.0 * H * rise * (1.0 - us)
    q = np.hypot(a, b)
    a, b = np.where(q > 0, a, 1.0) / np.where(q > 0, q, 1.0), b / np.where(q > 0, q, 1.0)
    flat = np.full(K, H * (0.5 - SINK))
    z = np.concatenate([z, flat, z[::-1]])[:, None]
    ct = np.concatenate([-b, 0 * us, b[::-1]])[:, None]
    cn = np.concatenate([a, 0 * us + 1.0, a[::-1]])[:, None]
    rings = _rings(O + z * N, S, ct * T + cn * N, Dm, H)
    left, mid, right = rings[:K], rings[K:2 * K], rings[2 * K:]
    left[-1], right[0] = mid[0], mid[-1]
    Ta, Tb = T[K], T[2 * K - 1]
    return _thread([_piece(left, us, n, t1=Ta), _piece(mid, us, 1, Ta, Tb), _piece(right, us, n, t0=Tb)],
                   [0.0, 0.46, 1.46, 1.92])


def baseball_steps(fr, s0, sigma, side, spec, theta, flip, K=31):
    """One of Baseball's stitches: from inside the seam up over the side's bulge, at the angle theta to the seam,
    Stitch Length long, its outer end turned down into the seam surface. Two pieces (as Alias). (A generator for _together.)"""
    up, Dm, tau, g2 = spec["up"], spec["stitch_diameter"], spec["tautness"], 0.5 * spec["seam_gap"]
    H, L = Dm * (1.0 - 0.5 * tau), spec["stitch_length"]
    run = -1.0 if flip else 1.0
    if side is None:
        raise ValueError("no seam side")
    if "path" not in side:
        deg, kn, CV, _um = side["section"]
        side["path"] = _eval(CV, kn, deg, np.linspace(1.0, 0.0, 1201))     # from the seam outwards
    Q = side["path"]
    tg = np.gradient(Q, axis=0)
    nm = np.stack([-tg[:, 1], tg[:, 0]], axis=1)
    nm /= np.linalg.norm(nm, axis=1)[:, None]            # up and towards the seam
    # Alias: straight at the angle to the seam's tangent where it starts, also beside a curved seam. The line's points as
    # (how far along the seam, distance from it): a table over the length
    c0, t0, sd0 = (x[0] for x in _frames_at(fr, np.array([fr[0][0] + s0]))[:3])
    xs = np.linspace(0.0, 1.5 * L, 61)
    line = c0 + xs[:, None] * (run * math.cos(theta) * t0 + sigma * math.sin(theta) * sd0)
    near = np.linspace(-2.0 * L, 2.0 * L, 161)
    cc, tt, dd = _past(fr, fr[0][0] + s0 + near)[:3]
    ahead = np.einsum("xnk,nk->xn", line[:, None] - cc[None], tt)         # > 0: the line's point is still ahead of the station
    along, gone = np.zeros(len(xs)), np.zeros(len(xs))
    j = 80
    for i in range(len(xs)):
        while j < 159 and ahead[i, j + 1] >= 0.0:
            j += 1
        while j > 0 and ahead[i, j] < 0.0:
            j -= 1
        a, b = ahead[i, j], ahead[i, j + 1]
        f = min(max(a / (a - b), 0.0), 1.0) if a != b else 0.0
        along[i] = near[j] + f * (near[j + 1] - near[j])
        gone[i] = sigma * float((line[i] - (1 - f) * cc[j] - f * cc[j + 1]) @ ((1 - f) * dd[j] + f * dd[j + 1]))
    top = int(np.argmax(gone))                           # (a seam bending back towards the line: up to there)
    along, gone, reached = along[:top + 1], np.maximum.accumulate(gone[:top + 1]), xs[:top + 1]
    end = float(np.interp(L, reached, gone))
    lift = H * (0.5 - SINK_BASEBALL)
    C2 = Q + lift * nm
    i1 = int(np.argmax(C2[:, 0] >= end)) if (C2[:, 0] >= end).any() else len(C2) - 1
    drop = 0.3 * (1.0 - _flat_part(tau)) * end           # Alias: 0.14 x the length at Tautness 0.5
    i0 = max(int(np.argmax(C2[:, 0] >= end - drop)), 2)

    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(C2[:i0 + 1], axis=0), axis=1))])
    body = [int(round(x)) for x in np.interp(np.linspace(0, sl[-1], K), sl, np.arange(i0 + 1))]
    us = np.linspace(0.0, 1.0, K)
    d = C2[i0, 0] + (end - C2[i0, 0]) * (1.0 - us[::-1] ** 2)         # the parabola down into the surface
    it = np.minimum(np.searchsorted(C2[i0:i1 + 1, 0], d) + i0, len(C2) - 1)
    z = H * (END_DEPTH + 0.5 - SINK_BASEBALL) * us ** 2
    # points and normals of the section's plane, carried along the seam with d
    dh, nd = np.concatenate([C2[body], np.stack([d, C2[it, 1] - z], axis=1)]), np.concatenate([nm[body], nm[it]])
    cc, _t, sd, nn = _past(fr, fr[0][0] + s0 + np.interp(dh[:, 0], gone, along))
    p, nq = yield cc + (sigma * (g2 + dh[:, 0]))[:, None] * sd, nn
    away = _unit(sigma * (sd - nq * (sd * nq).sum(axis=1)[:, None]))
    P, N = p + (up * dh[:, 1])[:, None] * nq, nd[:, :1] * away + (up * nd[:, 1:]) * nq

    def rings(P, N):
        T = _unit(np.gradient(P, axis=0, edge_order=2))
        N = _unit(N - T * (N * T).sum(axis=1)[:, None])
        return _rings(P, np.cross(N, T), N, Dm, H), T
    A, TA = rings(P[:K], N[:K])
    B, _TB = rings(P[K:], N[K:])
    B[0] = A[-1]
    n = 1 if spec["quick_stitch"] else 3
    return _thread([_piece(A, us, n, t1=TA[-1]), _piece(B, us, n, t0=TA[-1])], [0.0, 0.93, 1.07])


def visible_caps(sc, jobs, over=False, rays=96, tick=lambda n: None, batch=256):
    """Alias' Trim Stitches / Trim Seams, for many stitches [(T, seams, n_up)]: the part of the stitch T above its seam
    surface(s), seen along n_up (the seam side's normal). For each (loops in T's uv, {seam index: loop in that seam's uv, or
    None where the boundary leaves it}) or None when T lies wholly above or wholly below. The region is found from its middle
    along rays in T's (normalised) uv: the seam surfaces meet T where the height above them changes sign (T is open in v: the
    stitches are open below, as Alias'). over: only the part over the seam surfaces counts (a point whose ray misses them is
    outside; the boundary then also runs where T passes over a seam's edge). In the core, on all cores (stitch_caps.rs).
    tick(n): n more are done."""
    th = np.linspace(0.0, 2 * np.pi, rays, endpoint=False)
    D = list(zip(np.cos(th).tolist(), np.sin(th).tolist()))
    out = []
    for at in range(0, len(jobs), batch):
        surfs, rows = {}, []                             # (each seam surface handed over once)
        for T, seams, n_up in jobs[at:at + batch]:
            n_up = np.asarray(n_up, dtype=float)
            rows.append((T, [surfs.setdefault(id(Sm), (len(surfs), Sm))[0] for Sm in seams], (n_up / np.linalg.norm(n_up)).tolist()))
        for cap in sc.stitch_caps([Sm for _i, Sm in surfs.values()], rows, D, over):
            out.append(None if cap is None else ([cap[0]], dict(enumerate(cap[1]))))
        tick(len(rows))
    return out


# --------------------------------------------------------------------------- the whole build

def baseball_angle(spec):
    """Baseball's stitches to the seam: 30 to 90 degrees (Alias; smaller settings build 30)."""
    return math.radians(min(max(spec["stitch_angle"], 30.0), 90.0))


def side_specs(spec):
    """The two seam sides {+1: A, -1: B}: what their section needs, or None where the type builds no seam there."""
    st = spec["seam_type"]
    G = min(spec["groove_size"], 0.25 * spec["seam_offset"])          # Alias: a quarter of Seam Offset at most
    width = spec["seam_offset"]
    if st == "BASEBALL":
        width = 1.25 * (spec["stitch_length"] * math.sin(baseball_angle(spec)) + 0.5 * spec["stitch_diameter"])
    out = {}
    for sig, tag in ((1.0, "a"), (-1.0, "b")):
        if st == "NONE" or (st == "DECK" and (sig > 0) == bool(spec["flip_seam_side"])):
            out[sig] = None
            continue
        tag = "a" if st == "DECK" else tag               # Deck has one set of switches
        wide = width                                     # French: room for the groove, without it for the stitches
        if st == "FRENCH":
            wide += G if spec["groove_" + tag] else spec["stitch_diameter"] if spec["stitch_" + tag] else 0.0
        side = {"type": st, "depth": spec["seam_depth"], "shape": spec["seam_shape"], "width": wide,
                "offset": spec["seam_offset"], "groove_size": G, "diameter": spec["stitch_diameter"],
                "bulge": spec["bulge_size"] if spec["bulge_" + tag] else 0.0,
                "groove": st in ("FRENCH", "DECK") and bool(spec["groove_" + tag])}
        side["section"] = section(side)
        out[sig] = side
    return out


class _Progress:
    """Blender's progress cursor during a long build: the stitches' surfaces, their trims, their objects."""
    FROM = 500                    # stitches; fewer take a second or two

    def __init__(self):
        self.wm, self.done = None, 0

    def begin(self, stitches, times):
        if stitches >= self.FROM:
            self.wm = bpy.context.window_manager
            self.wm.progress_begin(0, times * stitches)

    def tick(self, n=1):
        self.done += n
        if self.wm is not None:
            self.wm.progress_update(self.done)

    def end(self):
        if self.wm is not None:
            self.wm.progress_end()
            self.wm = None


def compute(sc, crv, S, spec, loops=(), others=(), progress=None):
    """Everything Stitch And Seam builds for one curve on S (trimmed by loops; others: neighbouring surfaces and their
    loops, Alias' Add Primary): {"seams": [(sigma, surface)], "stitches": {sigma: [surfaces]}, "lines": {sigma:
    (uv, points)} (the strip's edges on S), "edges": {sigma: points} (the strip's edges, past the surfaces' ends),
    "notes": [...]}"""
    st, progress = spec["seam_type"], progress or _Progress()
    sides = side_specs(spec)
    W = max([s["width"] for s in sides.values() if s], default=spec["seam_offset"])
    g2 = 0.5 * spec["seam_gap"] if st != "DECK" else 0.0
    L0 = float(_sample_curve(sc, crv, 41)[2][-1])
    if off_surface(sc, S, crv, spec["tol"]):
        raise ValueError("the curve does not lie on the surface")
    SX = Skin(sc, [(S, loops), *others], 4.0 * (W + g2) + 0.2 * L0)
    rng = (spec["range_start"], spec["range_end"]) if spec["modify_range"] else (0.0, 1.0)
    corner_sides = (1.0, -1.0)
    if st == "DECK":                                     # the strip lies on one side only
        corner_sides = (0.0, next(sig for sig, side in sides.items() if side))
    from .pointedge import beside
    near = beside(sc, spec, crv)                         # (the normals along the curve, also where it runs into the surface's point)
    flows = (spec["flow_start"], spec["flow_end"])
    meet = [f not in ("DEFAULT", "EXTEND") for f in flows]
    fr = stations(near, S, crv, flows[0], flows[1], rng, SX=SX, width=W + g2,
                  sides=corner_sides)
    if any(meet):                                        # the seams run past S's edges first
        fr_seam = stations(near, S, crv, *("EXTEND" if m else f for f, m in zip(flows, meet)), rng, SX=SX,
                           width=W + g2, sides=corner_sides)
    else:
        fr_seam = fr
    ss = fr[0]
    length = float(ss[-1] - ss[0])
    fr_lines = stations(near, S, crv, spec["flow_start"], spec["flow_end"], rng, n=81, SX=SX, pad=2.0 * (W + g2))

    def edge_points(sig, off):
        if off <= 0.0:
            return fr_lines[1]
        c = _feet(sc, SX, fr_lines[1] + sig * g2 * fr_lines[3], fr_lines[4])[0] if g2 > 0.0 else fr_lines[1]
        return strip_edge(sc, SX, c, fr_lines[2], sig * fr_lines[3], fr_lines[4], off)[0]
    up = -1.0 if spec["flip_surface_side"] else 1.0
    tol = spec["tol"]
    out = {"seams": [], "stitches": {}, "lines": {}, "edges": {}, "notes": []}
    if spec.get("tip") and near.in_point(S, _sample_curve(sc, crv, 3)[0][0]) and rng[0] <= 0.0 and ss[0] > 1e-3 * W \
            or spec.get("tip") and near.in_point(S, _sample_curve(sc, crv, 3)[0][-1]) and rng[1] >= 1.0 and L0 - ss[-1] > 1e-3 * W:
        out["notes"].append("the strip ends where the surface has its width, short of the point the surface runs into")

    def add_line(sig, off):
        out["edges"][sig] = edge_points(sig, off)
        uv, pts = strip_line(sc, S, out["edges"][sig], loops)
        if len(uv) >= 2:
            out["lines"][sig] = (uv, pts)
    for sig, side in sides.items():
        if side is None:
            continue
        surf, _spans, dev = seam_surface(sc, SX, fr_seam, side, sig, g2, up, tol,
                                         SX if loops or others else S, meet)
        out["seams"].append((sig, surf))
        if dev > 10.0 * tol:
            out["notes"].append(f"seam {'A' if sig > 0 else 'B'}: deviation {dev:.3g}")
        add_line(sig, side["width"])
        if st == "DECK":                                 # Alias trims the strip of this side only, up to the seam
            add_line(-sig, 0.0)

    if st == "JOIN":
        return out
    Dm, Ls = spec["stitch_diameter"], spec["stitch_length"]
    sspec = {"up": up, "stitch_diameter": Dm, "stitch_length": Ls, "tautness": spec["tautness"],
             "quick_stitch": spec["quick_stitch"], "seam_gap": 2.0 * g2}
    if st == "DECK":
        rows = [sig for sig, side in sides.items() if side and spec["stitch_a"]]
    else:
        rows = [sig for sig, tag in ((1.0, "a"), (-1.0, "b")) if spec["stitch_" + tag]]
    if st == "BASEBALL":
        theta, flip = baseball_angle(spec), bool(spec.get("flip_stitch", False))
        centres = baseball_positions(length, spec["stitch_spacing"], Dm, Ls * math.cos(theta))
        if flip:
            centres = [length - x for x in centres]
    else:
        centres = []
    ups, jobs = {}, {}
    for sig in rows:
        side = sides.get(sig)
        if st != "BASEBALL":                             # Alias: spaced along each side's own stitch line
            if side:
                sl, Xl = side["line"][0], side["line"][1]
            else:
                sl, Xl = ss, strip_edge(sc, SX, fr[1], fr[2], sig * fr[3], fr[4], spec["seam_offset"])[0]
            arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Xl, axis=0), axis=1))])
            Tl = _unit(np.gradient(Xl, sl, axis=0, edge_order=2))
            a0, a1 = np.interp([ss[0], ss[-1]], sl, arc)
            centres = [float(np.interp(a0 + x, arc, sl)) - ss[0]
                       for x in stitch_positions(float(a1 - a0), Ls + spec["stitch_spacing"] + Dm)]
        jit = np.zeros(len(centres))
        if spec["add_jitter"] and spec["stitch_jitter"] <= 1.0:   # Alias: the first and the last one stay straight; its numbers
            jit[1:-1] = np.random.default_rng(1 if sig > 0 else 2).uniform(-JITTER, JITTER, max(len(centres) - 2, 0))   # are its own
        elif spec["add_jitter"]:                         # (histories before 0.431 hold degrees)
            jit = np.random.default_rng(1).uniform(-1.0, 1.0, len(centres))
        turns = [math.radians(spec["stitch_jitter"] * j) for j in jit]
        if st == "BASEBALL":
            if side is None:
                raise ValueError("no seam side")
            jobs[sig] = [baseball_steps(fr, s0, sig, side, sspec, min(theta + turn, 0.5 * math.pi), flip) for s0, turn in zip(centres, turns)]
            ups[sig] = [up * fr[4][len(fr[4]) // 2]] * len(centres)
            continue
        jobs[sig], ups[sig] = [], []
        at = ss[0] + np.array(centres)
        X, t, m = (np.stack([np.interp(at, sl, A[:, k]) for k in range(3)], axis=1) for A in (Xl, Tl, side["line"][2] if side else Tl))
        feet = _feet_many(sc, SX, list(X[:, None]), list(_frames_at(fr, at)[3][:, None])) if centres else []
        for x, t, m, (c, nn), turn in zip(X, t, m, feet, turns):
            c, nn = c[0], nn[0]
            t = _unit(t - nn * float(t @ nn))
            sd, ref = np.cross(nn, t), (0.0, 0.0, np.array([0.0, 1.0]))
            if side:                                     # the stitch line on the built sections: height and normal
                n2 = np.array([float(m @ sd) * sig, float(m @ nn) * up])
                ref = (0.0, float((x - c) @ nn) * up, n2 / np.linalg.norm(n2))
            angle = math.radians(spec["stitch_angle"]) + turn
            jobs[sig].append(stitch_steps((c, t, sig * sd, nn, 0.0), ref, sspec,
                                          -angle if st == "DECK" else angle))      # Alias: Deck's lean the other way
            ups[sig].append(up * np.asarray(nn, dtype=float))
    trim_st, trim_se = spec.get("trim_stitch", True), spec.get("trim_seam", False)
    progress.begin(sum(map(len, jobs.values())), 3 if trim_st or trim_se else 2)
    for sig in rows:
        out["stitches"][sig] = _together(sc, SX, jobs[sig], progress.tick)
    seam_of = dict(out["seams"])
    if trim_st or (trim_se and seam_of):        # Alias' Trim Stitches / Trim Seams
        out["stitch_trims"], out["seam_holes"] = {}, {g: [] for g in seam_of}
        skipped = 0
        for sig, lst in out["stitches"].items():
            under = seam_of.get(sig, S)                  # None: the picked surface itself
            trims = []
            seam_too = trim_se and sig in seam_of and st != "BASEBALL"
            caps = (visible_caps(sc, [(T, [under], n_up) for T, n_up in zip(lst, ups[sig])], tick=progress.tick) if trim_st or seam_too
                    else [None] * len(lst))
            for cap in caps:
                trims.append(cap[0] if cap and trim_st else None)   # loops
                if cap and trim_se and sig in seam_of and st != "BASEBALL":
                    if cap[1].get(0) is not None:
                        out["seam_holes"][sig].append(cap[1][0])
                    else:
                        skipped += 1
            out["stitch_trims"][sig] = trims
        if skipped:
            out["notes"].append(f"Trim Seams: {skipped} stitch(es) reach past the seam surface; not cut out")
        if trim_se and st == "BASEBALL" and seam_of:     # both sides' stitches cross the seam line: holes merged
            out["seam_trims"] = seam_cutouts(sc, seam_of, [(T, n) for sig in out["stitches"]
                                                           for T, n in zip(out["stitches"][sig], ups[sig])])
    return out


def _across_edge(q, reach, past):
    """A closed polygon q (n x 2, normalised uv) whose runs along the unit square's edge (within reach of it) are taken
    out across it by past: the run's ends on the edge, its points beyond (a hole there opens the outer loop)."""
    on = ((q < reach) | (q > 1.0 - reach)).any(axis=1)
    if not on.any() or on.all():
        return q
    clamp = np.where(q < reach, 0.0, np.where(q > 1.0 - reach, 1.0, q))
    out_ = np.where(q < reach, -past, np.where(q > 1.0 - reach, 1.0 + past, q))
    s0 = int(np.nonzero(~on)[0][0])
    idx = list(range(s0, len(q))) + list(range(s0))
    res, run = [], []
    for i in idx + [None]:
        if i is not None and on[i]:
            run.append(i)
            continue
        if len(run) == 1:
            res.append(out_[run[0]])
        elif run:
            res += [clamp[run[0]], *out_[run], clamp[run[-1]]]
        run = []
        if i is not None:
            res.append(q[i])
    return np.array(res)


def seam_cutouts(sc, seams, stitches, reach=1e-4, past=0.02):
    """Trim Seams where stitches of both sides pass through each seam (Baseball: they start together on the seam
    line). seams: {sigma: surface}, stitches: [(surface, n_up)]. Per seam the stitches' footprints (the part of a
    stitch over the seam and above it, its boundary found on the surfaces by visible_cap) are merged in the seam's uv
    (trimregions' planar arrangement): {sigma: trim loops (outer first, then holes)}, where a footprint reaches the
    seam's edge the outer loop gives way. Not compared with Alias (Alias' help: "Trim Seams: the reverse")."""
    from .trimregions import Regions, inside_poly
    out = {}
    for sig, Sm in seams.items():
        du, dv, ku, kv = Sm[0], Sm[1], Sm[2], Sm[3]
        o = np.array([ku[du], kv[dv]], dtype=float)
        w = np.array([ku[-du - 1] - ku[du], kv[-dv - 1] - kv[dv]], dtype=float)
        feet, rims = [], []                      # rims: each footprint's boundary on its stitch, and the direction
        for (T, n_up), cap in zip(stitches, visible_caps(sc, [(T, [Sm], n) for T, n in stitches], over=True)):
            if not cap:
                continue
            n = np.asarray(n_up, dtype=float)
            n = tuple(map(float, n / np.linalg.norm(n)))
            for lp in cap[0]:
                rims.append((sc.surface_eval(T, [tuple(x) for x in lp])[0], n))
        every = sc.surface_ray_each(Sm, [p for P, _n in rims for p in P], [n for P, n in rims for _p in P]) if rims else []
        at = 0
        for P, n in rims:                        # (all rays in one call: the same hits, on all cores)
            hits, at = every[at:at + len(P)], at + len(P)
            uv = np.array([x[:2] if x is not None else sc.surface_closest(Sm, p)[:2] for x, p in zip(hits, P)])
            q = _across_edge((uv - o) / w, reach, past)
            if len(q) >= 3 and (np.abs(q - 0.5) < 0.5).any():
                feet.append(np.vstack([q, q[:1]]) * w + o)
        if not feet:
            continue
        rect = [tuple(o), (o[0] + w[0], o[1]), tuple(o + w), (o[0], o[1] + w[1])]
        R = Regions([rect], [[tuple(map(float, p)) for p in F] for F in feet], ((o[0], o[0] + w[0]), (o[1], o[1] + w[1])))
        Fn = [R._n(F) for F in feet]
        box = np.array([np.concatenate([F.min(axis=0), F.max(axis=0)]) for F in Fn])
        keep = []
        for f in R.faces():
            x, y = R.sample[f]
            near = np.nonzero((box[:, 0] <= x) & (x <= box[:, 2]) & (box[:, 1] <= y) & (y <= box[:, 3]))[0]
            if not any(inside_poly((x, y), Fn[i]) for i in near):
                keep.append(f)
        out[sig] = {"loops": R.boundary(keep), "cut": len(feet)}
    return out


# --------------------------------------------------------------------------- Blender objects

def _base(name):
    return name.rpartition(".")[0] if name.rpartition(".")[2].isdigit() else name


PIECE_KEY = "sc_piece"           # on a seam or stitch: "seam#2/0", which one of the build it is (it may have another name)


def piece_of(ob, name=None):
    """(what a piece is: seam, stitch, seam#2, stitch#2; its place among those) - by its name in files from before the key."""
    role, _s, i = str(ob.get(PIECE_KEY, "")).rpartition("/")
    if role:
        return role, (0, int(i), "")
    name = name or ob.name
    return _base(name), (1, len(name), name)


def renamed(ob, old):
    """A piece without the key gets another name (`old`: the one before): it is still that piece."""
    g = ob.parent
    if g is None or STITCH_KEY not in g or PIECE_KEY in ob or ob.get("sc_display"):
        return
    rows = {}
    for o in g.children:
        if not o.get("sc_display") and "sc_surface" in o and PIECE_KEY not in o:
            role, at = piece_of(o, old if o == ob else None)
            rows.setdefault(role, []).append((at, o))
    for role, obs in rows.items():
        for i, (_at, o) in enumerate(sorted(obs, key=lambda q: q[0])):
            o[PIECE_KEY] = f"{role}/{i}"


def _outputs(group):
    """What a build made under its group, by the piece's name without its number: the surfaces and the shells'
    collections. A rebuild fills them again (Blender's undo history does not know objects that a rebuild after an undo
    makes or removes: the next undo would leave their collections with lost objects, a crash)."""
    from . import is_surface
    obs, colls = {}, {}
    for role, _i, o in sorted(((*piece_of(o), o) for o in group.children if is_surface(o)), key=lambda q: q[:2]):
        obs.setdefault(role, []).append(o)
    for name in json.loads(group[STITCH_KEY]).get("shells", []):
        c = bpy.data.collections.get(name)
        if c is not None:
            colls.setdefault(c.get(PIECE_KEY) or _base(name), []).append(c)
    return obs, colls


def _refill(ob, surf, colls, group):
    """A surface made by an earlier build with the surface `surf` (world space) instead (colls: to link it to)."""
    from . import controls_on, create_cage, emptied_mesh, set_controls, _no_display_ptr, _no_display_yet
    from .importing import TRIM_KEY
    from mathutils import Matrix
    shown = controls_on(ob)
    if TRIM_KEY in ob:
        del ob[TRIM_KEY]
    emptied_mesh(ob, ob.name)
    create_cage(ob.name, surf, colls, ob)
    _no_display_yet.pop((ob.name, ob.as_pointer()), None)          # (it has its display already)
    _no_display_ptr.pop(ob.as_pointer(), None)
    ob.matrix_parent_inverse = group.matrix_world.inverted()
    ob.matrix_basis = Matrix.Identity(4)
    if shown:
        set_controls(ob, True)
    return ob


def _remove_rest(reuse):
    """The pieces of the earlier build that this one had no use for (fewer stitches). The shells' collections stay, also
    when empty: their names."""
    obs, colls = reuse
    for o in [o for rest in obs.values() for o in rest]:
        _recount[0] = True
        for x in [*o.children, o]:
            me = x.data
            bpy.data.objects.remove(x)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    return [c.name for rest in colls.values() for c in rest]


# A rebuild has made or removed pieces (another number of stitches) since the file was loaded: the undo steps stored
# before it do not know them, but the collections that Blender takes over unchanged from now into such a step would still
# hold them (a crash at the next undo) or miss the removed ones. So the pieces leave their collections right before an
# undo or redo, and those that exist after it go back.
_recount = [False]
_parked = {}


def _pieces():
    return [x for g in bpy.data.objects if STITCH_KEY in g for x in g.children_recursive]


@bpy.app.handlers.persistent
def _before_undo(*_args):
    _parked.clear()
    if not _recount[0]:
        return
    vl = bpy.context.view_layer
    active = vl.objects.active
    for o in _pieces():
        if o.mode != 'OBJECT':
            continue
        seen = o.name in vl.objects
        _parked[o.session_uid] = ([c.session_uid for c in o.users_collection], seen and o.select_get(view_layer=vl),
                                  seen and o.hide_get(view_layer=vl), o == active)
    for o in [o for o in _pieces() if o.session_uid in _parked]:
        for c in list(o.users_collection):
            c.objects.unlink(o)


@bpy.app.handlers.persistent
def _back_after_undo(*_args):
    if not _recount[0]:
        return
    from . import remember_selection
    scene, vl = bpy.context.scene, bpy.context.view_layer
    by_uid = {c.session_uid: c for c in [*bpy.data.collections, *(sc_.collection for sc_ in bpy.data.scenes)]}
    back = []
    for g in [o for o in bpy.data.objects if STITCH_KEY in o]:
        for o in g.children_recursive:
            if o.users_collection:
                continue
            was = _parked.get(o.session_uid, ((), False, False, False))
            to = [by_uid[u] for u in was[0] if u in by_uid]
            if not to:                       # (a piece removed since that step)
                shell = bpy.data.collections.get(o.get("sc_shell") or (o.parent.get("sc_shell") if o.parent else None) or "")
                to = [shell] if shell is not None else list(g.users_collection) or [scene.collection]
            for c in to:
                c.objects.link(o)
            back.append((o, was))
    for o, was in back:
        if o.name in vl.objects:
            if was[1]:
                o.select_set(True, view_layer=vl)
            if was[2]:
                o.hide_set(True, view_layer=vl)
            if was[3]:
                vl.objects.active = o
    _parked.clear()
    if back:
        remember_selection(vl)


@bpy.app.handlers.persistent
def _new_file(*_args):
    _recount[0] = False
    _parked.clear()


def joined(sc, curves, tol):
    """Curves that meet end to end (in any order and direction) as one; the curve itself when there is one."""
    if len(curves) == 1:
        return curves[0]
    from .surfedit import cos_fit
    rest = [_sample_curve(sc, c, 401)[0] for c in curves]
    P = rest.pop(0)
    while rest:
        i, at_end, flip = min(((i, e, f) for i in range(len(rest)) for e in (True, False) for f in (False, True)),
                              key=lambda x: np.linalg.norm(P[-1 if x[1] else 0] - rest[x[0]][-1 if x[2] == x[1] else 0]))
        Q = rest.pop(i)
        Q = Q[::-1] if flip else Q                       # (flip: so that it runs the way P does)
        P = np.concatenate([P, Q[1:]]) if at_end else np.concatenate([Q[:-1], P])
    return cos_fit(P, tol)


def chains(context, curves):
    """The picked curves grouped: those that run on into each other (tangent) make one seam."""
    from .trimtool import chain_of
    rest, out = list(curves), []
    while rest:
        c = rest.pop(0)
        on = [x for x in chain_of(context, c) if x in rest]
        rest = [x for x in rest if x not in on]
        out.append([c] + on)
    return out


def _parts(so, others):
    """[(surface, trim loops or [])] of the seam's surface and the neighbours."""
    from .importing import TRIM_KEY
    from .surfedit import current_loops, sworld
    return [(sworld(o), current_loops(o) if TRIM_KEY in o else []) for o in [so, *others]]


def cut_under(so, others, spec, edges):
    """Trim Type Automatic: the strip between its two edges (points) trimmed out of every surface it lies on, what each
    had before kept in the spec. The names of the surfaces nothing was cut out of."""
    from . import sc
    from .importing import TRIM_KEY
    from .surfedit import sworld
    before = spec.setdefault("befores", {})
    spec["cuts"], missed = {}, []
    for o in [so, *others]:
        before.setdefault(o.name, json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None)
        S = sworld(o)
        A, B = (uv_beyond(sc, S, edges[g]) for g in (1.0, -1.0))
        if cut_band(o, A, B):
            spec["cuts"][o.name] = [A, B]
        else:
            missed.append(o.name)
    return missed


def restore_trims(spec):
    """The surfaces' trims from before this seam (history)."""
    from . import rebuild_display
    from .importing import TRIM_KEY
    old = spec["befores"] if "befores" in spec else {spec["surfaces"][0]: spec["before"]} if "before" in spec else {}
    for name, loops in old.items():
        o = object_named(name)
        if o is None:
            continue
        if loops:
            o[TRIM_KEY] = json.dumps({"loops": loops})
        elif TRIM_KEY in o:
            del o[TRIM_KEY]
        rebuild_display(o)
    return old


def realize(context, spec, crvs, so, group=None, others=(), reuse=None):
    """_realize with Blender's progress cursor while it takes long (thousands of stitches)."""
    progress = _Progress()
    try:
        return _realize(context, spec, crvs, so, group, others, reuse, progress)
    finally:
        progress.end()


def _realize(context, spec, crvs, so, group, others, reuse, progress):
    """Build the seam for one curve, or curves running on into each other, on surface so (others: neighbouring surfaces the strip may reach, Alias' Add
    Primary): the group with the seam surfaces and the stitch shells, the strip trimmed out of the surfaces (Automatic)
    or curves on surface at its edges. reuse: the pieces of the build before (_outputs), filled again as far as they
    go. (group, made objects, notes)"""
    from . import REPORT_KEY, create_cage, fresh_displays, handchange, rebuild_display, sc
    from .importing import GROUP_KEY, TRIM_KEY, _parent
    from .nametable import objects_by_name
    from .surftools import curve_world
    from .tuboffset import make_offset_cos, on_surface
    parts = _parts(so, others)
    S = parts[0][0]
    cw = joined(sc, [curve_world(o) for o in crvs], spec["tol"])
    if off_surface(sc, S, cw, spec["tol"]):
        raise ValueError("the curve does not lie on the surface")
    P = _sample_curve(sc, cw, 41)[0]
    if len(parts) < 2 or (np.abs(Skin(sc, parts, spec["seam_offset"]).feet(P, np.zeros_like(P))[0] - P).max()
                          > 10.0 * spec["tol"]):
        cw = on_surface(sc, cw, S, spec["tol"])
    res = compute(sc, cw, S, spec, parts[0][1], parts[1:], progress)
    colls = list(so.users_collection) or [context.scene.collection]
    if group is None:
        group = bpy.data.objects.new("autostitch", None)
        group.empty_display_size = 0.0
        group[GROUP_KEY] = True
        colls[0].objects.link(group)
    made, notes = [], list(res["notes"])

    old, old_colls = reuse or ({}, {})
    # (asked once: an object's users_collection looks through every collection's objects)
    linked = {o.as_pointer() for c in [*bpy.data.collections, *(x.collection for x in bpy.data.scenes)] for o in c.objects} if old else ()

    count = {}
    of = handchange.seam_spec(group, spec)

    def cage(name, surf, to):
        change = None
        if old.get(name):
            ob = old[name].pop(0)
            if name in ("seam", "seam#2"):       # (what was changed on a seam by hand stays)
                surf, change, kept = handchange.adapt(ob, surf, of)
                if kept:
                    ob[REPORT_KEY] = kept
                elif str(ob.get(REPORT_KEY, "")).startswith("hand changes"):
                    del ob[REPORT_KEY]
            _refill(ob, surf, [] if ob.as_pointer() in linked else to, group)
        else:
            _recount[0] = _recount[0] or reuse is not None
            ob = create_cage(name, surf, to)
        ob[PIECE_KEY] = f"{name}/{count.setdefault(name, 0)}"
        count[name] += 1
        if name in ("seam", "seam#2"):
            handchange.note(ob, of, change, np.eye(4))
        return ob

    def add(ob, loops=None, shown=None):
        rebuild_display(ob, loops, made=shown)
        fresh_displays.add(ob.name)
        if ob.parent != group:
            _parent(ob, group)
        made.append(ob)
        return ob
    names = {1.0: ("seam", "stitch"), -1.0: ("seam#2", "stitch#2")}
    if spec["seam_type"] == "DECK":                  # one side
        names[-1.0] = names[1.0]
    holes = res.get("seam_holes", {})
    for sig, surf in res["seams"]:
        ob = cage(names[sig][0], surf, colls)
        if res.get("seam_trims", {}).get(sig):   # Trim Seams, Baseball: the merged footprints of both sides
            ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp]
                                                 for lp in res["seam_trims"][sig]["loops"]]})
        elif holes.get(sig):                     # Trim Seams: the seam cut where the stitches pass through it
            from .surfedit import current_loops
            ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp]
                                                 for lp in current_loops(ob) + holes[sig]]})
        add(ob)
    shells = []
    for sig, surfs in res["stitches"].items():
        if not surfs:
            continue
        if old_colls.get(names[sig][1]):
            coll = old_colls[names[sig][1]].pop(0)
        else:
            coll = bpy.data.collections.new(names[sig][1])
            colls[0].children.link(coll)
        coll[PIECE_KEY] = names[sig][1]
        shells.append(coll.name)
        trims = res.get("stitch_trims", {}).get(sig) or [None] * len(surfs)
        # (every piece is there already: their displays from one table of names, not a search through all objects each)
        with objects_by_name() if len(old.get(names[sig][1], ())) >= len(surfs) else nullcontext():
            for surf, cap, shown in zip(surfs, trims, _displays(surfs, trims)):
                ob = cage(names[sig][1], surf, [coll])
                if cap:                          # Trim Stitches: only the part above the seam surface
                    ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in cap]})
                add(ob, cap, shown)["sc_shell"] = coll.name
                progress.tick()
    kept = _remove_rest(reuse) if reuse is not None else []
    # the surfaces under the strip
    if spec["seam_type"] != "NONE" and 1.0 in res["edges"] and -1.0 in res["edges"]:
        if spec["trim_type"] == "AUTOMATIC":
            missed = cut_under(so, others, spec, res["edges"])
            if missed:
                notes.append(f"{', '.join(missed)}: not trimmed (no part of it, or all of it, lies under the strip)")
        elif spec["trim_type"] == "COS" and not spec.get("cos_made"):
            for sig, tag in ((1.0, "A"), (-1.0, "B")):
                for o, (So, lps) in zip([so, *others], parts):
                    uv, pts = strip_line(sc, So, res["edges"][sig], lps)
                    if len(uv) >= 2:
                        made.append(make_offset_cos(context, f"{o.name} seam edge {tag}", sc, uv, pts, o))
            spec["cos_made"] = True
    spec["shells"] = shells + kept
    if "built" not in spec:                          # the order of the seams (several in one surface: _recut_later)
        spec["built"] = 1 + max([json.loads(o[STITCH_KEY]).get("built", 0) for o in bpy.data.objects
                                 if STITCH_KEY in o], default=0)
    group[STITCH_KEY] = json.dumps(spec)
    return group, made, notes


def _displays(surfs, trims):
    """The trimmed stitches' displays made ahead on all cores, a batch at a time (None: rebuild_display makes it)."""
    from .trimshow import BATCH, trimmed_mesh_many
    for at in range(0, len(surfs), BATCH):
        part = [(S, lps, 32) for S, lps in zip(surfs[at:at + BATCH], trims[at:at + BATCH])]
        made = iter(trimmed_mesh_many([f for f in part if f[1]]))
        for _S, lps, _n in part:
            yield next(made) if lps else None


def _recut_later(group, names):
    """The seams built after this one in the same surfaces: their cuts again, on the surfaces' new trims (the history
    of an earlier seam starts from the trims before it)."""
    from .importing import TRIM_KEY
    mine = json.loads(group[STITCH_KEY]).get("built", 0)
    later = []
    for g in [o for o in bpy.data.objects if STITCH_KEY in o and o != group]:
        spec = json.loads(g[STITCH_KEY])
        if spec.get("built", 0) > mine and set(names) & set(spec.get("cuts", {})):
            later.append((spec["built"], g, spec))
    for _n, g, spec in sorted(later, key=lambda x: x[0]):
        for name in names:
            o = object_named(name)
            if o is None or name not in spec["cuts"]:
                continue
            spec["befores"][name] = json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None
            cut_band(o, *spec["cuts"][name])
        g[STITCH_KEY] = json.dumps(spec)


MADE_KEY = "sc_stitch_made"      # on the group: what the seam was last built from (_made_from)


def _hash(x):
    return hashlib.blake2b(repr(x).encode(), digest_size=12).hexdigest()


def _made_from(spec):
    """What a seam is built from, as hashes: [the curves, the surfaces and the options, each surface's trims]; None when an input
    is missing."""
    from .importing import TRIM_KEY
    from .surfedit import sworld
    from .surftools import curve_world
    crvs, surfs = ([object_named(n) for n in spec[k]] for k in ("curves", "surfaces"))
    if None in crvs or None in surfs:
        return None
    options = sorted((k, v) for k, v in spec.items() if k not in (*_OF_A_BUILD, "curves", "surfaces"))
    try:
        shapes = [curve_world(o) for o in crvs] + [sworld(o) for o in surfs]
    except (ValueError, KeyError):                       # (no longer a curve or a surface: the build says so)
        return None
    return [_hash([shapes, options, spec.get("tol")]), [_hash(o.get(TRIM_KEY)) for o in surfs]]


def _note_made(group, was):
    """After a build of the group: what it was made from, so that a touch without a change (an undo; a curve and its surface
    moved together report one after the other) does not build it again. `was`: the surfaces' trims before {name: text}; other
    seams that knew a surface with those know it with the new ones."""
    from .importing import TRIM_KEY
    made = _made_from(json.loads(group[STITCH_KEY]))
    if made is None:
        group.pop(MADE_KEY, None)
        return
    group[MADE_KEY] = json.dumps(made)
    for g in [o for o in bpy.data.objects if MADE_KEY in o and STITCH_KEY in o and o != group]:
        now, names = json.loads(g[MADE_KEY]), json.loads(g[STITCH_KEY])["surfaces"]
        for i, n in enumerate(names):
            if n in was and i < len(now[1]) and now[1][i] == _hash(was[n]):
                now[1][i] = _hash(bpy.data.objects[n].get(TRIM_KEY))
        g[MADE_KEY] = json.dumps(now)


def _unchanged(g, spec):
    return MADE_KEY in g and json.loads(g[MADE_KEY]) == _made_from(spec)


_updating = set()


def _before_later(group, name):
    """The trims of a surface from before the first seam built in it after this one: (there is one, loops)."""
    mine = json.loads(group[STITCH_KEY]).get("built", 0)
    later = [s for s in (json.loads(g[STITCH_KEY]) for g in bpy.data.objects if STITCH_KEY in g and g != group)
             if s.get("built", 0) > mine and name in s.get("befores", {}) and name in s.get("cuts", {})]
    return (True, min(later, key=lambda s: s["built"])["befores"][name]) if later else (False, None)


def rebuild(g, spec):
    """The seam of the group `g` built again in the pieces there are, with the history `spec` (its own, or one with other options
    or inputs). An error's text (the seam then stays as it was, with its cuts), or None."""
    from .importing import TRIM_KEY
    from . import rebuild_display
    old = json.loads(g[STITCH_KEY])
    crvs = [object_named(n) for n in spec["curves"]]
    so, *others = (object_named(n) for n in spec["surfaces"])
    if None in crvs or so is None:
        return "an input is missing"
    others = [o for o in others if o is not None]
    under = [o for o in (object_named(n) for n in dict.fromkeys([*spec["surfaces"], *old["surfaces"]])) if o is not None]
    _updating.add(g.name)
    was = {o.name: o.get(TRIM_KEY) for o in under}
    try:
        touched = []
        if old.get("trim_type") == "AUTOMATIC":
            touched = list(restore_trims(old))
        if spec.get("trim_type") == "AUTOMATIC":
            for o in [so, *others]:                      # a surface it did not cut before: from before the later seams
                later, loops = _before_later(g, o.name) if o.name not in touched else (False, None)
                if later:
                    restore_trims({"befores": {o.name: loops}})
                    touched.append(o.name)
        realize(bpy.context, spec, crvs, so, g, others, _outputs(g))
        _recut_later(g, touched)
        _note_made(g, was)
        for n in touched:
            if n not in spec["surfaces"] or spec.get("trim_type") != "AUTOMATIC":
                rebuild_display(bpy.data.objects[n])
        from . import follow, names_in_use
        used = names_in_use()
        follow([], [o.name for o in g.children if o.name in used and "sc_surface" in o], used)      # (an offset of a seam ...)
    except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
        for o in under:
            if o.get(TRIM_KEY) != was[o.name]:
                if was[o.name] is None:
                    del o[TRIM_KEY]
                else:
                    o[TRIM_KEY] = was[o.name]
                rebuild_display(o)
        return str(e)
    finally:
        _updating.discard(g.name)
    return None


def update_history(name):
    """History: rebuild every Stitch And Seam whose curve or surface is `name` (called with the other history
    updates when an input changes)."""
    from .history import held
    for g in [o for o in bpy.data.objects if STITCH_KEY in o]:
        try:
            spec = json.loads(g[STITCH_KEY])
        except ValueError:
            continue
        if not spec.get("history") or g.name in _updating:
            continue
        if name not in spec["curves"] and name not in spec["surfaces"]:
            continue
        if held(g):                                     # (Suspend Selected)
            continue
        if _unchanged(g, spec):                         # (touched only, or back again after an error)
            g.pop("sc_report", None)
            continue
        if any(object_named(n) is None for n in [*spec["curves"], spec["surfaces"][0]]):
            continue
        error = rebuild(g, spec)
        if error:
            g["sc_report"] = f"History: {error}"
        else:
            g.pop("sc_report", None)


reopened = None         # Query Edit has opened the tool: {"groups", "first"}; it gives back "error" and the groups "done"
_OF_A_BUILD = ("built", "before", "befores", "cuts", "shells", "cos_made", "tol")


def _reopen(plan):
    """The seams there are built with the tool's plan [(history, curves)] (the first time only compared)."""
    groups = [bpy.data.objects[n] for n in reopened["groups"]]
    specs = {g.name: json.loads(g[STITCH_KEY]) for g in groups}
    left, pairs = list(plan), []
    for g in groups:
        sp = next((p for p in left if p["curves"] == specs[g.name]["curves"]), None) or (left[0] if left else None)
        if sp is None:
            reopened["error"] = f"{len(plan)} of {len(groups)} seams"
            return
        left.remove(sp)
        pairs.append((g, sp))
    if reopened["first"]:
        from .history import _same
        off = sorted({k for g, sp in pairs for k, v in specs[g.name].items() if k not in _OF_A_BUILD and not _same(v, sp.get(k))})
        reopened["error"] = f"differs in {', '.join(off)}" if off else ""
        return
    for g, sp in pairs:
        old = specs[g.name]
        for k in ("built", *(("befores",) if sp["trim_type"] == old["trim_type"] == "AUTOMATIC" else ()),
                  *(("cos_made",) if sp["trim_type"] == "COS" else ())):
            if k in old:
                sp[k] = old[k]
        if "befores" in sp:
            sp["befores"] = {n: v for n, v in old["befores"].items() if n in sp["surfaces"]}
        error = rebuild(g, sp)
        if error:
            reopened["error"] = error
            return
        reopened["done"].append(g.name)


def pick_pieces(context, groups):
    """The seams and stitches of these groups picked, as after the tool's first run."""
    from . import remember_selection
    for o in context.selected_objects:
        o.select_set(False)
    pieces = [o for g in groups for o in g.children if STITCH_KEY not in o and o.name in context.view_layer.objects]
    for o in pieces:
        o.select_set(True)
    if pieces:
        context.view_layer.objects.active = pieces[0]
    remember_selection(context.view_layer)


# --------------------------------------------------------------------------- operator

def _under(context, crv, surfs):
    """The picked surface a plain curve lies on (the one nearest to it), or None."""
    from . import sc
    from .surfedit import sworld
    from .surftools import curve_world
    if len(surfs) < 2:
        return surfs[0] if surfs else None
    Q = [tuple(map(float, q)) for q in _sample_curve(sc, curve_world(crv), 11)[0]]
    return min(surfs, key=lambda o: max(r[3] for r in sc.face_closest_many(sworld(o), [], Q)))


def _offset_changed(self, _context):
    """Alias keeps Groove Size at most a quarter of Seam Offset: the one typed last moves the other."""
    from .units import filling
    if filling():
        return
    if self.groove_size > 0.25 * self.seam_offset * (1 + 1e-6):
        self.groove_size = 0.25 * self.seam_offset


def _groove_changed(self, _context):
    from .units import filling
    if filling():
        return
    if self.groove_size > 0.25 * self.seam_offset * (1 + 1e-6):
        self.seam_offset = 4.0 * self.groove_size


class SURFCORE_OT_stitch_seam(bpy.types.Operator):
    """Stitch And Seam (Alias): seam surfaces rolling into a curve on surface, with bulges, grooves and rows of
    stitches; the surface under the seam is trimmed away"""
    bl_idname = "surfcore.stitch_seam"
    bl_label = "Stitch And Seam"
    bl_options = {'REGISTER', 'UNDO'}
    # Seam
    seam_type: EnumProperty(name="Seam Type", items=SEAM_TYPES, default="FRENCH")
    seam_offset: FloatProperty(name="Seam Offset", default=0.01, min=1e-6, unit='LENGTH', update=_offset_changed,
                               description="From the seam to the stitches (Alias: 10 mm; at least 4 x Groove Size)")
    seam_depth: FloatProperty(name="Seam Depth", default=0.001, min=0.0, unit='LENGTH',
                              description="From the curve on surface down to the seam (Alias: 1 mm)")
    seam_shape: FloatProperty(name="Seam Shape", default=1.0, min=0.0, max=1.0,
                              description="Smaller: a tighter seam; larger: a more open seam")
    seam_gap: FloatProperty(name="Seam Gap", default=0.0, min=0.0, unit='LENGTH',
                            description="The space between the two sides at the seam")
    flip_surface_side: BoolProperty(name="Flip Surface Side", default=False,
                                    description="The seam surfaces and stitches on the other side of the surface")
    flip_seam_side: BoolProperty(name="Flip Seam Side", default=False,
                                 description="Deck seam: the seam on the other side of the curve")
    # Flow Control
    flow_start: EnumProperty(name="Start", items=FLOWS, default="EXTEND")
    flow_end: EnumProperty(name="End", items=FLOWS, default="EXTEND")
    modify_range: BoolProperty(name="Modify Range", default=False, description="Build only a part of the curve")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    # Bulge
    bulge_a: BoolProperty(name="A", default=True, description="A bulge on side A (n x t of the curve)")
    bulge_b: BoolProperty(name="B", default=True, description="A bulge on side B")
    bulge_size: FloatProperty(name="Bulge Size", default=0.001, min=0.0, unit='LENGTH', description="Alias: 1 mm")
    # Groove
    groove_a: BoolProperty(name="A", default=True, description="A groove along the stitches on side A (French; Deck)")
    groove_b: BoolProperty(name="B", default=True, description="French seam: a groove along the stitches on side B")
    groove_size: FloatProperty(name="Groove Size", default=0.002, min=0.0, unit='LENGTH', update=_groove_changed,
                               description="Alias: 2 mm; at most a quarter of Seam Offset (a larger one raises it)")
    # Stitches
    stitch_a: BoolProperty(name="A", default=True, description="Stitches on side A")
    stitch_b: BoolProperty(name="B", default=True, description="Stitches on side B")
    stitch_diameter: FloatProperty(name="Stitch Diameter", default=0.001, min=1e-7, unit='LENGTH',
                                   description="Alias: 1 mm")
    stitch_length: FloatProperty(name="Stitch Length", default=0.01, min=1e-7, unit='LENGTH',
                                 description="Alias: 10 mm")
    stitch_spacing: FloatProperty(name="Stitch Spacing", default=0.001, min=0.0, unit='LENGTH',
                                  description="Alias: 1 mm. Between two stitches; Baseball: from one stitch to the "
                                              "next along the seam")
    stitch_angle: FloatProperty(name="Stitch Angle", default=0.0, min=-90.0, max=90.0,
                                description="Turns each stitch in the seam surface (degrees); Baseball: the stitches' "
                                            "angle to the seam, 30 to 90")
    tautness: FloatProperty(name="Stitch Tautness", default=0.5, min=0.0, max=1.0,
                            description="Higher: flatter, more elliptical stitches")
    flip_stitch: BoolProperty(name="Flip Stitch", default=False,
                              description="Baseball: the stitches slant the other way along the seam")
    quick_stitch: BoolProperty(name="Quick Stitch", default=True, description="Stitches with fewer spans")
    add_jitter: BoolProperty(name="Add Jitter", default=False, description="Vary the stitch angles a little")
    stitch_jitter: FloatProperty(name="Stitch Jitter", default=0.0, min=0.0, max=1.0, subtype='FACTOR',
                                 description="How much the stitch angles vary (1: up to 5 degrees to either side)")
    # Control options
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPES, default="AUTOMATIC")
    trim_stitch: BoolProperty(name="Trim Stitches", default=True,
                              description="The stitches trimmed where they meet the seam surfaces (only the part "
                                          "above shows; Alias' pref mo_auto_stitch_trim_stitch: on; off updates "
                                          "faster)")
    trim_seam: BoolProperty(name="Trim Seams", default=False,
                            description="The seam surfaces trimmed where the stitches pass through them (Alias' pref "
                                        "mo_auto_stitch_trim_seam: off)")
    auto_update: BoolProperty(name="Auto Update", default=False,
                              description="Changed options rebuild at once; off: only when Update is pressed (Alias' "
                                          "pref mo_auto_stitch_auto_update: off)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    history: BoolProperty(name="Create History", default=True)
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="A picked curve on surface brings the curves on surface joined to it "
                                           "tangent-continuously; one seam runs along them (Alias' pref "
                                           "mo_auto_stitch_pick_chain: off)")
    create_metadata: BoolProperty(name="Create Metadata", default=True,
                                  description="The seams and stitches keep the settings; picking one and starting "
                                              "Stitch And Seam again loads them (Alias' pref "
                                              "mo_auto_stitch_create_metadata: on)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        L = self.layout
        b = L.box()
        b.label(text="Seam")
        st = self.seam_type
        b.prop(self, "seam_type")                        # only the options the type has, as Alias' window
        if st != "BASEBALL":
            b.prop(self, "seam_offset")
        if st != "NONE":
            b.prop(self, "seam_depth")
            b.prop(self, "seam_shape")
        if st in ("FRENCH", "JOIN", "BASEBALL"):
            b.prop(self, "seam_gap")
        b.prop(self, "flip_surface_side")
        if st == "DECK":
            b.prop(self, "flip_seam_side")
        b = L.box()
        b.label(text="Flow Control")
        b.prop(self, "flow_start")
        b.prop(self, "flow_end")
        b.prop(self, "modify_range")
        if self.modify_range:
            b.prop(self, "range_start")
            b.prop(self, "range_end")

        def switches(box, text, key):
            r = box.row(align=True)
            if st == "DECK":                             # Deck has one side
                r.prop(self, key + "_a", text=text)
                return
            r.label(text=text + ":")
            r.prop(self, key + "_a", toggle=True)
            r.prop(self, key + "_b", toggle=True)
        if st != "NONE":
            b = L.box()
            b.label(text="Bulge")
            switches(b, "Create Bulge", "bulge")
            b.prop(self, "bulge_size")
        if st in ("FRENCH", "DECK"):
            b = L.box()
            b.label(text="Groove")
            switches(b, "Create Groove", "groove")
            b.prop(self, "groove_size")
        if st != "JOIN":
            b = L.box()
            b.label(text="Stitches")
            switches(b, "Create Stitch", "stitch")
            for p in ("stitch_diameter", "stitch_length", "stitch_spacing", "stitch_angle", "tautness"):
                b.prop(self, p)
            if st == "BASEBALL":
                b.prop(self, "flip_stitch")
            b.prop(self, "quick_stitch")
            b.prop(self, "add_jitter")
            if self.add_jitter:
                b.prop(self, "stitch_jitter")
        b = L.box()
        b.label(text="Trim")
        b.prop(self, "trim_stitch")
        b.prop(self, "trim_seam")
        b = L.box()
        b.label(text="Control options")
        b.prop(self, "trim_type")
        b.prop(self, "chain_select")
        b.prop(self, "history")
        b.prop(self, "create_metadata")
        r = b.row()
        r.prop(self, "auto_update")
        if not self.auto_update:
            r.prop(self, "update", toggle=True)

    def spec(self, context):
        sp = {k: getattr(self, k) for k in self.OPTIONS}
        sp["tip"] = True
        sp["tol"] = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
        return sp

    OPTIONS = ("seam_type", "seam_offset", "seam_depth", "seam_shape", "seam_gap", "flip_surface_side",
               "flip_seam_side", "flow_start", "flow_end", "modify_range", "range_start", "range_end", "bulge_a",
               "bulge_b", "bulge_size", "groove_a", "groove_b", "groove_size", "stitch_a", "stitch_b",
               "stitch_diameter", "stitch_length", "stitch_spacing", "stitch_angle", "tautness", "flip_stitch",
               "quick_stitch", "add_jitter", "stitch_jitter", "trim_type", "history", "trim_stitch", "trim_seam")

    def execute(self, context):
        if self.groove_size > 0.25 * self.seam_offset * (1 + 1e-6):      # a default beside a given Seam Offset
            self.groove_size = 0.25 * self.seam_offset
        now = {k: getattr(self, k) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: getattr(self, k) for k in self.OPTIONS})
        self.update = False
        if hold:
            self.report({'INFO'}, "Stitch And Seam: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import is_surface, remember_selection
        from .curves import is_sc_curve
        from .importing import TRIM_KEY
        from .surfedit import COS_KEY
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        crvs = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if not crvs:
            self.report({'INFO'}, "Stitch And Seam: pick the curve(s) on surface")
            return {'CANCELLED'}
        if self.chain_select:                   # Alias: the tangent-continuous curves on surface come too
            from .trimtool import chain_of
            out = []
            for o in crvs:
                for c in [o] + [c for c in chain_of(context, o) if COS_KEY in c]:
                    if c not in out:
                        out.append(c)
            crvs = out
        made, groups, notes, plan = [], [], [], []
        for chain in chains(context, crvs):
            names = " + ".join(c.name for c in chain)
            own = [object_named(json.loads(c[COS_KEY]).get("surface", "")) if COS_KEY in c else None for c in chain]
            so = next((o for o in own if o is not None), None) or _under(context, chain[0], surfs)
            if so is None:
                notes.append(f"{names}: not a curve on surface (pick its surface too)")
                continue
            others = []                                      # Alias' Add Primary, and the chain's other surfaces
            for o in own + surfs:
                if o is not None and o != so and o not in others:
                    others.append(o)
            spec = dict(self.spec(context), curves=[c.name for c in chain], surfaces=[so.name] + [o.name for o in others])
            if reopened is not None:
                plan.append(spec)
                continue
            was = {o.name: o.get(TRIM_KEY) for o in [so, *others]}
            try:
                g, obs, nt = realize(context, spec, chain, so, others=others)
                _note_made(g, was)
            except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Stitch And Seam: {names}: {e}")
                continue
            groups.append(g)
            made += obs
            notes += nt
        if reopened is not None and plan:
            _reopen(plan)
            return {'CANCELLED'} if reopened["error"] else {'FINISHED'}
        if not groups:
            if notes:
                self.report({'WARNING'}, "Stitch And Seam: " + "; ".join(notes))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            if o.name in context.view_layer.objects:
                o.select_set(True)
        if made:
            context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        n_seam = sum(1 for o in made if is_surface(o) and not o.get("sc_shell"))
        n_st = sum(1 for o in made if o.get("sc_shell"))
        n_sh = len({o.get("sc_shell") for o in made if o.get("sc_shell")})
        msg = f"Stitch And Seam: {n_seam} seam surface(s), {n_st} stitch(es) in {n_sh} shell(s)"
        self.report({'WARNING'} if notes else {'INFO'}, msg + ("; " + "; ".join(notes) if notes else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_stitch_seam,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))
    for hl, fn in _handlers():
        hl.append(fn)


def _handlers():
    H = bpy.app.handlers
    return [(H.undo_pre, _before_undo), (H.redo_pre, _before_undo), (H.undo_post, _back_after_undo),
            (H.redo_post, _back_after_undo), (H.load_post, _new_file)]


def unregister():
    for hl, fn in _handlers():
        if fn in hl:
            hl.remove(fn)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
