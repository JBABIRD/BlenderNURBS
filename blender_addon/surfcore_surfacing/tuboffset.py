# SPDX-License-Identifier: GPL-3.0-or-later
"""Tubular Offset (Alias Surfaces palette, Rolled Edge group).

Alias' tool clip: "Creates a tube surface along a surface curve(s) to create offset curves-on-surface for
trimming a gap ... The tube surface can be a full circular tube, a half-tube creating a groove, or not built
at all."  Observed in Alias 2027 (alias_check/TUBULAR_OFFSET_2027.md):

- Surface Tube (default): ONE surface, degree 5 along (1 span on a straight curve) x degree 7 around,
  1 span, closed, non-rational, running past both ends of the curve by 0.5 % of its length (1 mm on a 200 mm
  curve; Alias 2027.1). Its section CVs are scale-free; TUBE_CVS below are Alias' own CVs divided by the
  radius (in the frame side = n x t, normal n of the surface), the seam on the diagonal between the side and
  minus the normal, V running up the side first (the normals toward the axis, as Alias').
- Surface Groove: the half below the surface (against its normal), degree 5 x 5, 1 x 1 spans; its arc
  ends R / 60 above the surface on both sides (Alias' box: z up to 0.167 at radius 10, 0.334 at 20).
- Trim Type Curves On Surface (default): two curves on the surface where the tube meets it (at the radius
  from the curve); the surface is not trimmed. Automatic: the strip between them is trimmed out, the
  surface stays one surface with two regions. Off: neither.
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from .chainrun import chain_props, draw_props

# Alias' tube section (radius 1), seam first, in (side, normal); v7 = v0 closes it. Read in Alias 2027 on a
# radius 10 tube (v1..v3, the rest by its symmetry about the seam's diagonal). Radial error 2.7e-5 R.
# V runs up the side first, as Alias' (whose tube normals point toward the axis; until v0.282 reversed here).
_ALIAS_TUBE = ((0.70710678, -0.70710678), (1.41041, -0.00380), (1.21475, 1.43325), (-0.60276, 2.17532),
               (-2.17532, 0.60276), (-1.43325, -1.21475), (0.00380, -1.41041), (0.70710678, -0.70710678))
TUBE_CVS = _ALIAS_TUBE
EXT_FRACTION = 0.005        # Alias 2027.1: the tube / groove runs past both curve ends by 0.5 % of its length


def rail_ext(sc, crv):
    """Alias' end extension of the tube and the groove: 0.5 % of the curve's arc length (0.5 / 1 / 2 mm on
    100 / 200 / 400 mm lines, 2.2 mm on a 443.7 mm arc; alias_check/TUBULAR_OFFSET_2027.md)."""
    return EXT_FRACTION * float(_sample_curve(sc, crv)[2][-1])
# The groove (radius 1): a degree 5 Bezier half circle below the surface, the ends R / 60 above it,
# tangent to the circle there (radial error 2e-6 R); from the -side end to the +side end (normals toward
# the centre, i.e. out of the groove like the surface's).
GROOVE_CVS = ((-0.999861101465, 0.016666666667), (-1.011131045754, -0.659436067957),
              (-0.449923729179, -1.271946764795), (0.449923729179, -1.271946764795),
              (1.011131045754, -0.659436067957), (0.999861101465, 0.016666666667))

GROOVE_RANGE = (0.042347, 0.957653)       # Alias' V range of the groove without Normal Offset


def _bez5(P, t):
    from math import comb
    t = np.atleast_1d(np.asarray(t, dtype=np.float64))
    B = np.array([[comb(5, i) * x ** i * (1 - x) ** (5 - i) for i in range(6)] for x in t])
    return B @ P


_GROOVE_CACHE = {}


def groove_section(noff_r):
    """Alias' groove section (alias_check/TUBULAR_OFFSET_2027.md, Normal Offset -3 .. 5 on radius 10, 2026-12-11)
    for the Normal Offset `noff_r` (in radii): the degree-5 arc fitted (least squares, radially) to the circle from
    10 degrees above where it meets the surface on one side to 10 degrees above on the other, cut 0.0045 in its
    parameter before those intersections; Alias keeps that parameter range as the groove's V range. Returns (CVs in
    (side, normal) of radius 1 about the offset centre, (v0, v1)). Without offset: Alias' measured section. Within
    0.008 mm of Alias' at radius 10."""
    key = round(float(noff_r), 9)
    if abs(key) < 1e-9:
        return [tuple(q) for q in GROOVE_CVS], GROOVE_RANGE
    if key in _GROOVE_CACHE:
        return _GROOVE_CACHE[key]
    if abs(key) >= 0.95:            # the circle hardly meets the surface: the no-offset section, lifted
        return [tuple(q) for q in GROOVE_CVS], GROOVE_RANGE
    ia = -math.asin(key)                                    # where the circle meets the surface (x = -side, y = normal)
    a0, a1 = ia + math.radians(10.0), -math.pi - ia - math.radians(10.0)
    P0 = np.array([math.cos(a0), math.sin(a0)])
    P5 = np.array([math.cos(a1), math.sin(a1)])
    t0 = np.array([math.sin(a0), -math.cos(a0)])
    u = np.array([math.cos(0.5 * (a0 + a1)), math.sin(0.5 * (a0 + a1))])
    mir = lambda p: 2.0 * (p @ u) * u - p
    ts = np.linspace(0.0, 1.0, 401)

    def build(v):
        P1 = P0 + v[0] * t0
        P2 = np.array([v[1], v[2]])
        return np.array([P0, P1, P2, mir(P2), mir(P1), P5])

    def resid(v):
        q = _bez5(build(v), ts)
        return np.hypot(q[:, 0], q[:, 1]) - 1.0
    L = 4.0 / 3.0 * math.tan(abs(a1 - a0) / 4.0)            # start: the cubic circle raised to degree 5
    Q1, Q2 = P0 + L * t0, mir(P0 + L * t0)
    g = 0.1 * P0 + 0.6 * Q1 + 0.3 * Q2
    v = np.array([0.6 * L, g[0], g[1]])
    for _ in range(60):                                     # Gauss-Newton
        r = resid(v)
        J = np.column_stack([(resid(v + e) - r) / 1e-7 for e in np.eye(3) * 1e-7])
        step = np.linalg.lstsq(J, -r, rcond=None)[0]
        v = v + step
        if np.abs(step).max() < 1e-13:
            break
    P = build(v)
    lo, hi = 0.0, 0.5                                       # the parameter of the intersection
    for _ in range(80):
        m = 0.5 * (lo + hi)
        q = _bez5(P, m)[0]
        if math.atan2(q[1], q[0]) > ia:
            lo = m
        else:
            hi = m
    a = 0.5 * (lo + hi) - 0.0045
    T = np.linspace(0.0, 1.0, 6)
    pts = _bez5(P, a + (1.0 - 2.0 * a) * T)
    from math import comb
    Bm = np.array([[comb(5, i) * x ** i * (1 - x) ** (5 - i) for i in range(6)] for x in T])
    S = np.linalg.solve(Bm, pts)
    out = ([(-float(q[0]), float(q[1])) for q in S], (a, 1.0 - a))   # (side, normal) = (-x, y)
    _GROOVE_CACHE[key] = out
    return out


SURFACE_KINDS = [("NONE", "None", "No surface: only the offset curves on surface or the trimmed gap"),
                 ("GROOVE", "Groove", "A half tube below the surface"),
                 ("TUBE", "Tube", "A full circular tube (Alias' default)")]
TRIM_TYPES = [("OFF", "Off", "Neither curves on surface nor trimming"),
              ("COS", "Curves On Surface", "Curves on the surface where the tube meets it (Alias' default)"),
              ("AUTOMATIC", "Automatic", "Trim the gap out of the surface")]


# --------------------------------------------------------------------------- the variable radius

def radius_law(points):
    """Alias 2027.1's radius along the rail through the radius points [(position 0 .. 1, radius)] (alias_check/
    TUBULAR_OFFSET_2027.md): a function of the position (array). The law is Surface Fillet Variable's (filletradius.
    _law_coefficients, the copy of surfcore::build::RadiusLaw, notes/m3_variable_law.md; all eight recorded tube laws within
    0.0009 cm, the recording's noise, notes/o3_tube_law.md): one polynomial of degree 5 per stretch, slope and curvature
    continuous, slope 0 at a highest or lowest point, constant beyond the outer points, which it leaves flat; two points at
    the ends: linear; two points with an inner end: as more points (two inner points: the quintic step 10 t^3 - 15 t^4 + 6 t^5)."""
    from .filletradius import _law_coefficients
    pts = sorted((float(a), float(b)) for a, b in points)
    u, f = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    n = len(pts)
    if n == 1:
        return lambda x: np.full(np.shape(x), f[0])
    h, R = np.diff(u), np.diff(f)
    if h.min() < 1e-6:
        raise ValueError("two radius points at one position")
    y = np.array(_law_coefficients(pts, two_linear=False)[2])     # slopes, then curvatures at the points

    def at(x):
        x = np.asarray(x, dtype=np.float64)
        k = np.clip(np.searchsorted(u, x, side="right") - 1, 0, n - 2)
        hk, t = h[k], np.clip((x - u[k]) / h[k], 0.0, 1.0)
        r = (f[k] + R[k] * t ** 3 * (10 - 15 * t + 6 * t * t) + hk * y[k] * (t - 6 * t ** 3 + 8 * t ** 4 - 3 * t ** 5)
             + hk * y[k + 1] * (-4 * t ** 3 + 7 * t ** 4 - 3 * t ** 5)
             + 0.5 * hk ** 2 * y[n + k] * (t ** 2 - 3 * t ** 3 + 3 * t ** 4 - t ** 5)
             + 0.5 * hk ** 2 * y[n + k + 1] * (t ** 3 - 2 * t ** 4 + t ** 5))
        # past the rail's ends (the tube runs on there): on with the end's slope, levelling off (not read in Alias)
        for e, d in ((0, u[0] - x), (n - 1, x - u[-1])):
            m = float(y[e])
            if m != 0.0:
                top = min(0.02 * abs(m), 0.5 * f[e])
                r = r + np.where(d > 0.0, math.copysign(1.0, m if e else -m) * top * np.tanh(abs(m) * np.maximum(d, 0.0) / top), 0.0)
        return r
    if float(at(np.linspace(0.0, 1.0, 401)).min()) <= 0.0:
        raise ValueError("the variable radius falls to 0 between the radius points")
    return at


def radius_function(spec, length):
    """The radius at the arc length s along a rail of that length: a function (of an array) from the history's "radius" and
    "radii" (the radius points, position 0 .. 1 by arc length)."""
    if len(spec.get("radii") or ()) < 2:
        r = float(spec["radius"])
        return lambda s: np.full(np.shape(s), r)
    law = radius_law(spec["radii"])
    return lambda s: law(np.asarray(s, dtype=np.float64) / length)


# --------------------------------------------------------------------------- frames along the curve

def _sample_curve(sc, crv, m=601):
    """Points, unit tangents and arc lengths of a curve at m parameters."""
    k, p = crv[1], crv[0]
    ts = np.linspace(k[p], k[len(k) - p - 1], m)
    ev = [sc.curve_eval(crv, float(t), 1) for t in ts]
    P = np.array([e[0] for e in ev])
    T = np.array([e[1] for e in ev])
    T /= np.maximum(np.linalg.norm(T, axis=1)[:, None], 1e-300)
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    if sl[-1] <= 0.0:
        raise ValueError("the curve has no length")
    return P, T, sl


def frames_on_surface(sc, S, crv, ext, n=161, straight=False):
    """Stations along a curve lying on surface S (the curve on surface's 3D curve), its normals from S:
    (arc lengths from -ext0 to L + ext1, centres, tangents, sides n x t, normals). ext: one length or
    (before the start, after the end). straight: see `_stations`."""
    P, T, sl = _sample_curve(sc, crv)
    Nn = []
    for q in P:
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, q)))
        Nn.append(sc.surface_eval(S, [(cu, cv)])[1][0])
    return _stations(P, T, np.array(Nn), sl, ext, n, straight)


def frames_free(sc, crv, ext, n=161):
    """Stations along a plain curve (no surface): the 'normal' is the curve's plane normal (or world Z
    across the curve), carried along by a rotation-minimizing frame."""
    P, T, sl = _sample_curve(sc, crv)
    c = P - P.mean(axis=0)
    w, V = np.linalg.eigh(c.T @ c)
    planar = w[0] <= 1e-10 * max(w[-1], 1e-300) and w[1] > 1e-12 * max(w[-1], 1e-300)
    n0 = V[:, 0] if planar else np.array([0.0, 0.0, 1.0])
    if n0[2] < 0:
        n0 = -n0
    n0 = n0 - T[0] * float(n0 @ T[0])
    if np.linalg.norm(n0) < 1e-6:
        n0 = np.array([0.0, 1.0, 0.0]) - T[0] * T[0][1]
    N = [n0 / np.linalg.norm(n0)]
    for i in range(1, len(P)):              # double reflection (Wang et al.)
        v1 = P[i] - P[i - 1]
        c1 = float(v1 @ v1)
        if c1 < 1e-300:
            N.append(N[-1])
            continue
        rL = N[-1] - (2.0 / c1) * float(v1 @ N[-1]) * v1
        tL = T[i - 1] - (2.0 / c1) * float(v1 @ T[i - 1]) * v1
        v2 = T[i] - tL
        c2 = float(v2 @ v2)
        r = rL - (2.0 / c2) * float(v2 @ rL) * v2 if c2 > 1e-300 else rL
        r = r - T[i] * float(r @ T[i])
        N.append(r / np.linalg.norm(r))
    return _stations(P, T, np.array(N), sl, ext, n)


def _continue(sl, A, s, end, straight=False):
    """A (samples x 3) continued past an end of the curve by a quadratic through its last samples (the
    curvature carries on: a straight extension would leave a kink that degree 5 cannot follow). straight: by the line from
    the last sample with that quadratic's slope there."""
    idx = np.arange(8) if end == 0 else np.arange(len(sl) - 8, len(sl))
    x = sl[idx] - sl[idx[0] if end == 0 else idx[-1]]
    V = np.vander(x, 3)
    coef = np.linalg.lstsq(V, A[idx], rcond=None)[0]
    xs = s - (sl[0] if end == 0 else sl[-1])
    if straight:
        return A[0 if end == 0 else -1] + np.atleast_1d(xs)[:, None] * coef[1]
    return np.vander(np.atleast_1d(xs), 3) @ coef


def _stations(P, T, Nn, sl, ext, n, straight=False):
    """straight: past its ends the curve runs on along its tangent, while tangent and normal go on turning evenly (Alias 2027.1), and both
    stretches there have stations of their own."""
    e0, e1 = (ext, ext) if np.isscalar(ext) else ext
    L = float(sl[-1])
    ss = np.linspace(-e0, L + e1, n)
    if straight:
        ss = np.concatenate([np.linspace(-e0, 0.0, 17)[:-1] if e0 > 0.0 else [], np.linspace(0.0, L, n),
                             np.linspace(L, L + e1, 17)[1:] if e1 > 0.0 else []])
    C, Tt, Ss, NN = [], [], [], []
    for s in ss:
        if 0.0 <= s <= L:
            p = np.array([np.interp(s, sl, P[:, k]) for k in range(3)])
            t = np.array([np.interp(s, sl, T[:, k]) for k in range(3)])
            nn = np.array([np.interp(s, sl, Nn[:, k]) for k in range(3)])
        else:
            end = 0 if s < 0.0 else 1
            p, t, nn = (_continue(sl, A, s, end, straight)[0] for A in (P, T, Nn))
        nn = nn / np.linalg.norm(nn)
        t = t - nn * float(t @ nn)
        t /= np.linalg.norm(t)
        side = np.cross(nn, t)
        C.append(p), Tt.append(t), Ss.append(side), NN.append(nn)
    return ss, np.array(C), np.array(Tt), np.array(Ss), np.array(NN)


# --------------------------------------------------------------------------- the surfaces

def _knots(deg, spans):
    return [0.0] * (deg + 1) + [i / spans for i in range(1, spans)] + [1.0] * (deg + 1)


def periodic_section(sc, deg, spans, seam_deg):
    """Alias 2027's Surface Structure Periodic (Tube only; prefs mo_tubular_offset_periodic_vdegree 5,
    _vspans 8, _angle 0): the section as a smooth closed circle of the degree and spans (Alias' periodic circle,
    on the radius at its knots; Alias stores it periodic, Surfcore clamped), starting on minus the normal turned
    by the Seam Angle toward the normal and running toward +side (Alias 2027.1, alias_check/TUBULAR_OFFSET_2027.md).
    Returns (CVs in (side, normal) of radius 1, degree, knots)."""
    from .surftools import _unit_ring
    dv, kv, ring = _unit_ring(sc, deg, spans)
    a0 = math.radians(-90.0 + seam_deg)
    c0, s0 = math.cos(a0), math.sin(a0)
    cvs = [(c0 * c + s0 * q, s0 * c - c0 * q) for c, q in ring]   # from angle a0 toward +side (the ring runs clockwise)
    return cvs, dv, list(kv)


def offsets(spec, radius):
    """(Tangent Offset, Normal Offset) of a history as lengths, for one radius or an array of them. Since 2026-12-28 they are factors of the
    radius ("tfac", "nfac"), as in Alias 2027.1; with a variable radius of the radius at each place (six
    recordings). Older histories hold lengths ("toff", "noff"), the same all along."""
    if "tfac" in spec:
        return spec["tfac"] * radius, spec["nfac"] * radius
    return spec.get("toff", 0.0), spec.get("noff", 0.0)


def _column(x):
    """An offset, one or one per station, as a factor of the stations' vectors."""
    return np.reshape(x, (-1, 1))


def _section_tracks(fr, radius, kind, toff, noff, tmpl=None):
    """The section CVs at every station: array (stations, CVs across, 3). radius, toff, noff: one, or one per station; tmpl: one
    section of radius 1, or one per station."""
    _ss, C, _T, Sd, Nn = fr
    tmpl = np.array(tmpl if tmpl is not None else (TUBE_CVS if kind == "TUBE" else GROOVE_CVS))
    if tmpl.ndim == 2:
        tmpl = tmpl[None]
    O = C + _column(toff) * Sd + _column(noff) * Nn
    return O[:, None, :] + np.reshape(radius, (-1, 1, 1)) * (tmpl[:, :, 0, None] * Sd[:, None, :] + tmpl[:, :, 1, None] * Nn[:, None, :])


def groove_sections(noff, radii):
    """groove_section for a radius per station: (a section per station, V range). With a Normal Offset the section depends
    on offset / radius: solved for 17 ratios and interpolated; one V range for the surface, the middle radius' (a variable
    groove with an offset was not read in Alias). An offset per station is a factor of the radius: one section for all."""
    if np.ndim(noff):
        return groove_section(noff[0] / radii[0])
    lo, hi = float(np.min(radii)), float(np.max(radii))
    if abs(noff) < 1e-12 or hi - lo < 1e-9 * hi or abs(noff) >= 0.95 * lo:
        return groove_section(noff / (lo if abs(noff) >= 0.95 * lo else hi))
    q = noff / np.asarray(radii, dtype=np.float64)
    a, b = float(q.min()), float(q.max())
    x = np.cos(np.linspace(math.pi, 0.0, 17))
    S = np.array([groove_section(0.5 * (a + b) + 0.5 * (b - a) * t)[0] for t in x]).reshape(17, -1)
    co = np.polynomial.chebyshev.chebfit(x, S, 12)
    T = np.polynomial.chebyshev.chebval((2.0 * q - a - b) / (b - a), co).T
    return T.reshape(len(q), -1, 2), groove_section(float(noff / radii[len(radii) // 2]))[1]


def fit_along(fr, tracks, tol, deg=5, max_spans=64, across=None, joints=()):
    """Degree 5 along with the fewest uniform spans so that the surface is within tol of the exact sweep
    (the residuals of the section CV tracks, combined by the Bezier basis across). The end sections are
    exact. (knots, CVs, spans, dev). joints: arc lengths where a knot may lie (the curve's ends, the surface running past them): taken
    with the even spans between them when that needs fewer spans."""
    if joints:
        plain = fit_along(fr, tracks, tol, deg, max_spans, across)
        if plain[2] <= len(joints) + 1 and plain[3] <= tol:
            return plain
        t = [(s - fr[0][0]) / (fr[0][-1] - fr[0][0]) for s in joints]
        a, b = t[0] if joints[0] < 0.5 * fr[0][-1] else 0.0, t[-1] if joints[-1] > 0.5 * fr[0][-1] else 1.0
        own = [x for x in (a, b) if 0.0 < x < 1.0]
        split = _fit_along(fr, tracks, tol, deg, max_spans, across, lambda m: sorted({*own, *(a + (b - a) * i / m for i in range(1, m))}))
        return min((plain, split), key=lambda f: (f[3] > tol, f[2]))
    return _fit_along(fr, tracks, tol, deg, max_spans, across, lambda m: [i / m for i in range(1, m)])


def _fit_along(fr, tracks, tol, deg, max_spans, across, inner):
    """fit_along with the inner knots inner(number of even spans)."""
    from .curveedit import basis_matrix
    ss = fr[0]
    ts = (ss - ss[0]) / (ss[-1] - ss[0])
    N = len(ts)
    m, flat = tracks.shape[1], tracks.reshape(N, -1)
    vs = np.linspace(0.0, 1.0, 4 * m)
    if across is None:                  # one Bezier span across
        Bv = np.array([[math.comb(m - 1, j) * v ** j * (1 - v) ** (m - 1 - j) for j in range(m)] for v in vs])
    else:                               # (degree, knots) across, e.g. the periodic section
        Bv = basis_matrix(across[1], across[0], vs)
    top = max(1, min(max_spans, (N - 2 - deg) // 2))
    cache = {}

    def fit(spans):
        if spans not in cache:
            mid = inner(spans)
            k = [0.0] * (deg + 1) + mid + [1.0] * (deg + 1)
            B = basis_matrix(k, deg, ts)
            X = np.zeros((B.shape[1], flat.shape[1]))
            X[0], X[-1] = flat[0], flat[-1]
            rhs = flat - np.outer(B[:, 0], X[0]) - np.outer(B[:, -1], X[-1])
            X[1:-1] = np.linalg.lstsq(B[:, 1:-1], rhs, rcond=None)[0]
            res = (B @ X - flat).reshape(N, m, 3)
            dev = float(np.linalg.norm(np.einsum("vj,ijk->ivk", Bv, res), axis=2).max())
            cache[spans] = (k, X.reshape(-1, m, 3), len(mid) + 1, dev)
        return cache[spans]
    # the fewest spans within tol: doubling, then bisection (the deviation falls with the span count)
    lo, hi = 0, 1
    while fit(hi)[3] > tol and hi < top:
        lo, hi = hi, min(2 * hi, top)
    if fit(hi)[3] > tol:
        return fit(hi)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if fit(mid)[3] <= tol:
            hi = mid
        else:
            lo = mid
    return fit(hi)


def tube_surface(fr, radius, kind, toff, noff, tol, periodic=None, flip=False, joints=()):
    """The tube (kind TUBE) or groove (GROOVE) as a surface tuple: U along, V around. periodic = (V degree,
    V spans, seam angle) for Alias' Periodic surface structure (Tube only). flip: the section turned 180 degrees about
    the curve, so a groove lies above the surface, its offsets where they are (Alias 2027.1; on a tube Alias does nothing with it: the
    tool gives it for a groove only, tubes of older histories keep their turned seam). radius: one, or one per station (Variable Radius).
    (surface, spans, dev)"""
    if flip:
        ss, C, T, Sd, Nn = fr
        fr, toff, noff = (ss, C, T, -Sd, -Nn), -toff, -noff
    if periodic and kind == "TUBE":
        from . import sc
        cvs, dv, kv = periodic_section(sc, int(periodic[0]), int(periodic[1]), float(periodic[2]))
        tracks = _section_tracks(fr, radius, kind, toff, noff, cvs)
        ku, Q, spans, dev = fit_along(fr, tracks, tol, across=(dv, kv), joints=joints)
        surf = (5, dv, list(ku), kv, Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
                None)
        return surf, spans, dev
    tmpl, (v0, v1) = (None, (0.0, 1.0)) if kind == "TUBE" else \
        groove_section(noff / radius) if np.isscalar(radius) else groove_sections(noff, radius)
    tracks = _section_tracks(fr, radius, kind, toff, noff, tmpl)
    ku, Q, spans, dev = fit_along(fr, tracks, tol, joints=joints)
    dv = 7 if kind == "TUBE" else 5
    kv = [v0] * (dv + 1) + [v1] * (dv + 1)          # the groove keeps Alias' V range (a part of its arc)
    surf = (5, dv, list(ku), kv, Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)
    return surf, spans, dev


# --------------------------------------------------------------------------- the offset lines

def _extended(sc, S, amount):
    X = S
    for e in ("U0", "U1", "V0", "V1"):
        try:
            X = sc.surface_extend(X, e, amount, True)
        except ValueError:
            pass
    return X


def one_mm(spec):
    """What the tolerances below are measured against: 1 mm in scene units. Histories without the key "mm" (before 2026-12-27) have one scene unit there: in a metre scene
    the lines then end where they are within 0.001 mm of the surface, 0.01 to 0.03 mm beside its edge; in a millimetre scene both are the same."""
    from .units import mm_per_unit
    return 1.0 / mm_per_unit() if spec.get("mm") else 1.0


def offset_lines(sc, S, fr, radius, toff, noff, one=1.0, face=None, fine=None):
    """Where the tube meets the surface, on both sides: {+1 / -1: (uv polyline on S, points)}. Each line is
    the stretch of stations whose point lies on S, its ends refined to S's edges. radius: one, or a function of the arc
    length (Variable Radius); toff, noff: one, or one per station. one: see `one_mm`. face: the outline of the trimmed surface's part with the curve in (u, v); the lines end there.
    fine: how far the polyline may lie beside the line between its points (81 points without it)."""
    point = _line_point(sc, S, fr, radius, toff, noff, one, face, bool(fine))
    return _lines(point, fr[0], getattr(sc, "has_point", lambda _S: False)(S), fine)


def _line_point(sc, S, fr, radius, toff, noff, one, face=None, across=False):
    """For offset_lines: point(side, arc length) = ((u, v), point, does it lie on the surface). across: only in the plane across the curve
    there (else a point of the edge counts for the stations past it too)."""
    from .surfedit import _inside
    ss, C, T, Sd, Nn = fr
    L = float(ss[-1] - ss[0])
    radius_at = radius if callable(radius) else None
    largest = float(np.max(radius_at(ss))) if radius_at else radius
    X = _extended(sc, S, 2.0 * largest + 0.1 * L)
    O = C + _column(toff) * Sd + _column(noff) * Nn
    eps = 1e-6 * (one + L + largest)
    pointed = getattr(sc, "has_point", lambda _S: False)(S)         # (histories with the key "tip")

    def point(side, s):
        radius = float(radius_at(s)) if radius_at else largest
        o = np.array([np.interp(s, ss, O[:, k]) for k in range(3)])
        t = np.array([np.interp(s, ss, T[:, k]) for k in range(3)])
        d = np.array([np.interp(s, ss, Sd[:, k]) for k in range(3)])
        t /= np.linalg.norm(t)
        p0 = o + side * radius * d / np.linalg.norm(d)

        def solve(surf, p):
            q = p
            for _ in range(12):
                cu, cv, _d = sc.surface_closest(surf, tuple(map(float, p)))
                q = np.array(sc.surface_eval(surf, [(cu, cv)])[0][0])
                w = q - o
                w -= t * float(w @ t)
                nw = np.linalg.norm(w)
                if nw < 1e-300:
                    break
                pn = o + radius * w / nw
                if np.linalg.norm(pn - p) < 1e-9 * (one + radius):
                    p = pn
                    break
                p = pn
            return q, p

        q, p = solve(X, p0)
        u0, v0, dS = sc.surface_closest(S, tuple(map(float, q)))
        on = dS < eps
        if not on:                               # an extension of a curved (rational) surface is not exactly S:
            q2, _p = solve(S, p)                 # solve on S itself; on S when at the radius in the normal plane
            w = q2 - o
            ahead = float(w @ t)
            w -= t * ahead
            if (radius_at or across) and abs(ahead) > 1e-5 * (one + radius):        # a station past S's edge: another radius than at the edge
                return (u0, v0), q, False
            if abs(np.linalg.norm(w) - radius) < 1e-5 * (one + radius):
                u0, v0, _dS = sc.surface_closest(S, tuple(map(float, q2)))
                q, on = q2, True
        if on and pointed and side * float((q - o) @ d) <= 0.0:      # S narrows to a point: the other side's place
            on = False
        if on:                                   # exactly on S (the ends land on its edges)
            q = np.array(sc.surface_eval(S, [(u0, v0)])[0][0])
        return (u0, v0), q, on and (face is None or _inside((u0, v0), face))
    return point


def _lines(point, ss, pointed, fine):
    out = {}
    for side in (1.0, -1.0):
        flags = [point(side, float(s))[2] for s in ss]
        inside = [k for k, f in enumerate(flags) if f]
        if not inside:
            continue
        if pointed and inside[-1] - inside[0] >= len(inside):       # it leaves S before the point and comes back: the longest stretch
            cuts = [0, *(i + 1 for i, (a, b) in enumerate(zip(inside, inside[1:])) if b > a + 1), len(inside)]
            a, b = max(zip(cuts, cuts[1:]), key=lambda x: x[1] - x[0])
            inside = inside[a:b]
        k0, k1 = inside[0], inside[-1]

        def crossing(s_in, s_out):
            for _ in range(30):
                m = 0.5 * (s_in + s_out)
                if point(side, m)[2]:
                    s_in = m
                else:
                    s_out = m
            return s_in
        sa = crossing(float(ss[k0]), float(ss[k0 - 1])) if k0 > 0 else float(ss[0])
        sb = crossing(float(ss[k1]), float(ss[k1 + 1])) if k1 < len(ss) - 1 else float(ss[-1])
        res = [point(side, float(s)) for s in np.linspace(sa, sb, 81)]
        if fine:                                # (the chords' distance falls with the square of their number)
            P = np.array([r[1] for r in res])
            sag = float(np.linalg.norm(P[:-2] - 2.0 * P[1:-1] + P[2:], axis=1).max()) / 8.0
            if sag > fine:
                res = [point(side, float(s)) for s in np.linspace(sa, sb, 80 * min(math.ceil(math.sqrt(sag / fine)), 8) + 1)]
        out[side] = ([tuple(map(float, r[0])) for r in res], np.array([r[1] for r in res[::(len(res) - 1) // 80]]))     # (81 points for the curve in space)
    return out


def _walk_geodesic(sc, S, p, w, dist, dom, nstep=48):
    """((u, v), point) reached by walking `dist` along S from p (on S) in the tangent direction w, keeping straight
    on the surface (each step along the tangent, put back on S, the direction turned into the new tangent plane);
    None when the walk leaves S."""
    (u0, u1), (v0, v1) = dom
    eu, ev = 1e-9 * (u1 - u0), 1e-9 * (v1 - v0)
    p = np.asarray(p, dtype=np.float64)
    w = np.asarray(w, dtype=np.float64)
    w = w / np.linalg.norm(w)
    total, h = 0.0, dist / nstep
    uv = None
    for k in range(nstep + 2):
        step = h if k < nstep else dist - total     # the last steps make the length exact
        if k >= nstep and abs(step) < 1e-12 * (1.0 + dist):
            break
        q_try = p + step * w
        cu, cv, dd = sc.surface_closest(S, tuple(map(float, q_try)))
        if (cu <= u0 + eu or cu >= u1 - eu or cv <= v0 + ev or cv >= v1 - ev) and dd > 1e-3 * abs(step) + 1e-12:
            return None
        pts, nrm = sc.surface_eval(S, [(cu, cv)])
        q, n = np.array(pts[0]), np.array(nrm[0])
        d = q - p
        ln = float(np.linalg.norm(d))
        if ln < 1e-300:
            return None
        total += ln if step > 0 else -ln
        n = n / np.linalg.norm(n)
        wn = d / ln if step > 0 else -d / ln
        wn = wn - n * float(wn @ n)
        w = wn / np.linalg.norm(wn)
        p, uv = q, (float(cu), float(cv))
    return uv, p


def geodesic_offset_lines(sc, S, fr, dist):
    """Curve & COS Offset with Offset Measure Arc Length (Alias 2027.1's default): on both sides, the points
    `dist` away along the surface from each station, walking straight across the curve (side n x t);
    {+1 / -1: (uv polyline on S, points)}, the longest run of stations whose walk stays on S."""
    from .surfedit import domain
    ss, C, T, Sd, Nn = fr
    dom = domain(S)
    out = {}
    for side in (1.0, -1.0):
        res = []
        for k in range(len(ss)):
            r = _walk_geodesic(sc, S, C[k], side * Sd[k], dist, dom)
            res.append(r)
        best, cur = [], []
        for r in res + [None]:
            if r is None:
                if len(cur) > len(best):
                    best = cur
                cur = []
            else:
                cur.append(r)
        if len(best) >= 2:
            out[side] = ([r[0] for r in best], np.array([r[1] for r in best]))
    return out


def straight_or_fit(sc, pts, tol):
    """Alias makes a straight offset a degree 1, 1-span curve; otherwise the usual curve-on-surface fit."""
    P = np.asarray(pts)
    a, b = P[0], P[-1]
    d = b - a
    ln = np.linalg.norm(d)
    if ln > 0:
        off = np.linalg.norm(np.cross(P - a, d / ln), axis=1).max()
        if off <= tol:
            return sc.curve_from_cvs([tuple(map(float, a)), tuple(map(float, b))], 1, "uniform")
    return None


def make_offset_cos(context, name, sc, uv, pts, surf_ob):
    from .curveedit import new_curve
    from .surfedit import COS_KEY, _make_cos
    tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    line = straight_or_fit(sc, pts, tol)
    if line is None:
        return _make_cos(context, name, pts, uv, surf_ob)
    ob = new_curve(context, name, line, surf_ob)
    ob[COS_KEY] = json.dumps({"surface": surf_ob.name, "uv": [list(p) for p in uv]})
    return ob


# --------------------------------------------------------------------------- trimming the gap out

def cut_strip(ob, uv_a, uv_b, centre_uv):
    """Trim the strip between two uv lines (containing centre_uv) out of the surface's region holding it;
    the surface keeps both sides (one surface, two regions). False if a line does not cross the region."""
    from . import rebuild_display
    from .importing import TRIM_KEY, trim_regions
    from .surfedit import _extend_line, _inside, current_loops, domain, split_polygon, sworld
    loops = current_loops(ob)
    regions = trim_regions(loops)
    (u0, u1), (v0, v1) = domain(sworld(ob))
    size = max(u1 - u0, v1 - v0)
    hit = next((i for i, (outer, _h) in enumerate(regions) if _inside(centre_uv, outer)), None)
    if hit is None:
        return False
    outer, holes = regions[hit]
    pa = split_polygon(outer, _extend_line([tuple(p) for p in uv_a], 0.02 * size))
    if pa is None:
        return False
    side_a, rest = (pa[1], pa[0]) if _inside(centre_uv, pa[0]) else (pa[0], pa[1])
    pb = split_polygon(rest, _extend_line([tuple(p) for p in uv_b], 0.02 * size))
    if pb is None:
        return False
    side_b = pb[1] if _inside(centre_uv, pb[0]) else pb[0]
    new = []
    for i, (o, hs) in enumerate(regions):
        if i != hit:
            new += [o] + hs
    for part in (side_a, side_b):
        new += [part] + [h for h in holes if _inside(h[0], part)]
    ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in new]})
    rebuild_display(ob)
    try:
        from .importing import invalidate_contacts
        invalidate_contacts()
    except ImportError:
        pass
    return True


# --------------------------------------------------------------------------- Chain Select

def _run_frames(run):
    """frame(s) of a chain of curves (chainrun.Run): (centre, tangent, side n x t, normal), past its open ends carried on
    as _stations does."""
    L = run.length

    def exact(s):
        run.here = s
        p, t = (np.array(x, dtype=np.float64) for x in run.at(s))
        return p, t / np.linalg.norm(t), run.foot(p, own=True)[1]
    ends = {}
    memo = {}

    def frame(s):
        key = (run.member(min(max(s, 0.0), L)).idx, s)
        if key not in memo:
            if 0.0 <= s <= L:
                p, t, n = exact(s)
            else:
                end = 0 if s < 0.0 else 1
                if end not in ends:
                    sl = np.linspace(0.0, 7.0 / 600.0, 8) * L + (end and L * (1.0 - 7.0 / 600.0))
                    if end:
                        sl[-1] = L
                    ends[end] = sl, [np.array(a) for a in zip(*(exact(float(x)) for x in sl))]
                run.here = end * L
                p, t, n = (_continue(ends[end][0], A, s, end)[0] for A in ends[end][1])
            n = n / np.linalg.norm(n)
            t = t - n * float(t @ n)
            t /= np.linalg.norm(t)
            memo[key] = p, t, np.cross(n, t), n
        return memo[key]
    return frame


def run_build(sc, run, spec, _more, _loops):
    """Tubular Offset along a chain of curves (chainrun.result): {"pieces": {(member, 0): tube or groove}, "lines": {(side,
    surface, number): (uv polyline, points)}, "cuts": the gap on every surface}."""
    r, tol, kind, one = spec["radius"], spec["tol"], spec["kind"], one_mm(spec)
    toff, noff = offsets(spec, r)
    per, L = spec.get("periodic") if kind == "TUBE" else None, run.length
    frame = _run_frames(run)
    pieces, dev = {}, 0.0
    if kind != "NONE":
        tmpl, tie = TUBE_CVS, [(7, 0)]
        if per:
            tmpl, dv, kv = periodic_section(sc, int(per[0]), int(per[1]), float(per[2]))
            tie = [(len(tmpl) - 1, 0)]
        elif kind == "TUBE":
            dv, kv = 7, _knots(7, 1)
        else:
            tmpl, (v0, v1) = groove_section(noff / r)
            dv, kv, tie = 5, [v0] * 6 + [v1] * 6, ()
        T, cols = np.array(tmpl), range(len(tmpl))

        def row(s):
            c, _t, sd, n = frame(s)
            return c + toff * sd + noff * n + r * (T[:, :1] * sd + T[:, 1:] * n)
        ext = 0.0 if per or run.closed else EXT_FRACTION * L        # (as for one curve)
        for p in run.build(row, -ext, L + ext, [(list(cols), dv, kv)], tol, 5, 64, spec.get("surface_type") == "SINGLE", tie):
            pieces[None if p.member is None else p.member.idx, 0] = p.surface(cols, dv, kv)
            dev = max(dev, p.dev)
    run.grow(2.0 * r + abs(toff) + 0.1 * L)
    eps = 1e-6 * (one + L + r)

    def solve(q_of, o, t, p):
        """The point of the surface(s) at the radius from the axis in the plane across it."""
        for _ in range(40):
            q = q_of(p)
            w = q - o
            w -= t * float(w @ t)
            nw = float(np.linalg.norm(w))
            if nw < 1e-300:
                break
            pn = o + r * w / nw
            if np.linalg.norm(pn - p) < 1e-10 * (one + r):
                break
            p = pn
        return q, abs(nw - r) < 1e-5 * (one + r)

    pointed = any(getattr(sc, "has_point", lambda _S: False)(S) for S in run.set.S)

    def point(side):
        def at(s):
            c, t, sd, n = frame(s)
            o = c + toff * sd + noff * n
            q, _ok = solve(lambda x: run.foot(x)[0], o, t, o + side * r * sd)
            (u, v, j), d = run.onto(q)
            if d >= eps:                        # a curved surface carried on is not exactly itself (as offset_lines)
                own = lambda x: np.array(sc.surface_eval(run.set.S[j], [run.set.onto(x, j=j)[0][:2]])[0][0])
                q, ok = solve(own, o, t, q)
                (u, v, j), d = run.set.onto(q, j=j)
                if pointed and side * float((q - o) @ sd) <= 0.0:       # (as offset_lines: the other side's place)
                    ok = False
                return (u, v, j), q, ok and d < eps
            return (u, v, j), np.array(sc.surface_eval(run.set.S[j], [(u, v)])[0][0]), True
        return at
    sa, sb = 0.0, L
    if not run.closed:                          # past an end on the surface's edge far enough for the lines to reach it
        past = lambda s: run.onto(frame(s)[0])[1] > eps
        sa -= spec["ext"] + (3.0 * r + abs(toff) if past(-spec["ext"]) else 0.0)
        sb += spec["ext"] + (3.0 * r + abs(toff) if past(L + spec["ext"]) else 0.0)
    lines, names = {}, spec["surfaces"]
    for side in (1.0, -1.0):
        for j, uv, pts in run.lines(point(side), sa, sb):
            lines[side, j, sum(k[:2] == (side, j) for k in lines)] = uv, pts
    C = np.array([run.at(s)[0] for s in np.linspace(0.0, L, 40 * len(run.members) + 1)])
    cuts = {}
    for j, name in enumerate(names):
        mine = [(k, *lines[k]) for k in lines if k[1] == j]
        mid = []
        for _k, uv, pts in mine:                # in the gap: from the line a little toward the curve
            m = len(pts) // 2
            c = C[int(np.argmin(np.linalg.norm(C - pts[m], axis=1)))]
            f = run.set.onto(c, j=j)[0]
            mid.append(tuple(float(a + 0.25 * (b - a)) for a, b in zip(uv[m], f[:2])))
        if len(mine) == 2 and mine[0][0][0] != mine[1][0][0]:
            cuts[name] = [(mine[0][1], mine[1][1], mid[0])]
        elif mine:
            cuts[name] = [(uv, q) for (_k, uv, _p), q in zip(mine, mid)]
    return {"pieces": pieces, "lines": lines, "cuts": cuts, "dev": dev}


# --------------------------------------------------------------------------- history

def offset_frames(sc, S, crv, ext, radius, toff=0.0, one=1.0):
    """Stations for the offset lines: 1 mm past an end that lies inside the surface (as the tube); where the
    curve ends at (within 1 mm of) S's edge, far enough on for the lines to reach the edge, where they
    are cut."""
    fr0 = frames_on_surface(sc, S, crv, ext, n=3)
    eps = 1e-6 * (one + radius + float(fr0[0][-1]))
    du, dv, ku, kv = S[:4]
    (u0, u1), (v0, v1) = (ku[du], ku[-du - 1]), (kv[dv], kv[-dv - 1])

    def past(c):
        """Is the station beyond S's edge? (Off the surface alone is not enough: straight on from a curve's end leaves
        a curved surface too.)"""
        u, v, d = sc.surface_closest(S, tuple(map(float, c)))
        return d > eps and (min(u - u0, u1 - u) <= 1e-9 * (u1 - u0) or min(v - v0, v1 - v) <= 1e-9 * (v1 - v0))
    e = tuple(ext + 3.0 * radius + abs(toff) if past(c) else ext for c in (fr0[1][0], fr0[1][-1]))
    return frames_on_surface(sc, S, crv, e)


# How far a tube runs past the curve's ends as Alias 2027.1 (histories with "ends": "ALIAS2027"; older ones always 0.5 % of the length)

def picked_face(ob, sc, S, crv):
    """The outline (u, v) of the trimmed surface's part that holds the curve; None: not trimmed."""
    from .importing import TRIM_KEY, trim_regions
    from .surfedit import _inside, current_loops
    if TRIM_KEY not in ob:
        return None
    m = mid_uv(sc, S, crv)
    return next(([list(map(float, p)) for p in outer] for outer, _h in trim_regions(current_loops(ob)) if _inside(m, outer)), None)


def ends_on_edge(sc, S, crv, face, near):
    """For both ends of the curve: does it end on (within `near` of) an edge of the surface, or of its trimmed part `face`? A closed curve
    has no end, the seam of a closed surface is no edge."""
    k, p = crv[1], crv[0]
    E = [np.array(sc.curve_eval(crv, t, 0)[0]) for t in (k[p], k[len(k) - p - 1])]
    if np.linalg.norm(E[0] - E[1]) <= near:
        return False, False
    du, dv, ku, kv = S[:4]
    (u0, u1), (v0, v1) = (ku[du], ku[-du - 1]), (kv[dv], kv[-dv - 1])
    at = lambda *uv: np.array(sc.surface_eval(S, list(uv))[0])
    um, vm = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    A = at((u0, vm), (u1, vm), (um, v0), (um, v1))
    open_u, open_v = np.linalg.norm(A[0] - A[1]) > near, np.linalg.norm(A[2] - A[3]) > near
    out = []
    for e in E:
        u, v, _d = sc.surface_closest(S, tuple(map(float, e)))
        q = [*(((u0, v), (u1, v)) if open_u else ()), *(((u, v0), (u, v1)) if open_v else ())]
        if face is not None:                    # the nearest points of the outline, in (u, v)
            a = np.array(face)
            d = np.roll(a, -1, axis=0) - a
            t = np.clip(((np.array((u, v)) - a) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300), 0.0, 1.0)
            c = a + t[:, None] * d
            q += [tuple(map(float, c[i])) for i in np.argsort(np.linalg.norm(c - (u, v), axis=1))[:4]]
        out.append(bool(q) and float(np.linalg.norm(at(*q) - e, axis=1).min()) <= near)
    return tuple(out)


def alias_ends(sc, S, crv, spec):
    """(how far the tube runs past the curve's start and end, how far it does so for the lines): nothing at an end inside the surface; at an edge
    as far as both lines need to leave the surface, plus 0.5 % of the whole length."""
    one, r = one_mm(spec), max([spec["radius"], *(p[1] for p in spec.get("radii") or ())])
    face = spec.get("face")
    edge = ends_on_edge(sc, S, crv, face, 0.05 * one)
    if not any(edge):
        return (0.0, 0.0), (0.0, 0.0)
    reach = 3.0 * r + abs(offsets(spec, r)[0])
    fr = frames_on_surface(sc, S, crv, tuple(reach if e else 0.0 for e in edge), straight=True)
    L = float(_sample_curve(sc, crv)[2][-1])
    at = radius_function(spec, L) if len(spec.get("radii") or ()) >= 2 else spec["radius"]
    toff, noff = offsets(spec, at(fr[0]) if callable(at) else at)
    point = _line_point(sc, S, fr, at, toff, noff, one, face, True)
    past = []
    for end, e in enumerate(edge):
        x = 0.0
        for side in (1.0, -1.0) if e else ():
            on = lambda d: point(side, L + d if end else -d)[2]
            d = [q for q in np.linspace(0.0, reach, 25) if on(float(q))]
            if not d:
                continue
            a, b = float(d[-1]), float(min(d[-1] + reach / 24.0, reach))
            for _ in range(24):
                m = 0.5 * (a + b)
                a, b = (m, b) if on(m) else (a, m)
            x = max(x, a)
        past.append(x)
    add = EXT_FRACTION * (L + sum(past))
    return tuple(x + add if e else 0.0 for x, e in zip(past, edge)), tuple(reach if e else 0.0 for e in edge)


def tube_frames(sc, S, crv, spec, n=161):
    """(stations for the tube or groove, the joints of `fit_along`) of a history."""
    per = spec.get("periodic") and spec.get("kind") == "TUBE"
    if spec.get("ends") != "ALIAS2027":
        ext = 0.0 if per else rail_ext(sc, crv)
        return (frames_free(sc, crv, ext, n) if S is None else frames_on_surface(sc, S, crv, ext, n)), ()
    if S is None:
        return frames_free(sc, crv, 0.0, n), ()
    ext = (0.0, 0.0) if per else alias_ends(sc, S, crv, spec)[0]
    fr = frames_on_surface(sc, S, crv, ext, n, True)
    return fr, tuple(s for s, e in ((0.0, ext[0]), (float(fr[0][-1] - ext[1]), ext[1])) if e > 0.0)


def on_surface(sc, crv, S, tol):
    """The curve itself when it lies on S; else its projection onto S along the normal, fitted again (as
    Panel Gap's history: a curve on surface stays where it is in the surface when the surface moves)."""
    P, _T, _sl = _sample_curve(sc, crv, 41)
    if max(sc.surface_closest(S, tuple(map(float, q)))[2] for q in P) <= 10.0 * tol:
        return crv
    from .surfedit import cos_fit
    _uv, pts = sc.project_curve(crv, S, None, 200)
    return cos_fit(pts, tol)


def mid_uv(sc, S, crv):
    k, p = crv[1], crv[0]
    m = sc.curve_eval(crv, 0.5 * (k[p] + k[len(k) - p - 1]), 0)[0]
    cu, cv, _d = sc.surface_closest(S, tuple(map(float, m)))
    return (cu, cv)


def station_radii(sc, crv, spec, fr):
    """The history's radius, for a variable one an array with the radius at every station of `fr`."""
    if len(spec.get("radii") or ()) < 2:
        return spec["radius"]
    return radius_function(spec, float(_sample_curve(sc, crv)[2][-1]))(fr[0])


def spec_lines(sc, S, crv, spec):
    """offset_lines for a history."""
    r = at = spec["radius"]
    if len(spec.get("radii") or ()) >= 2:
        at = radius_function(spec, float(_sample_curve(sc, crv)[2][-1]))
        r = max(p[1] for p in spec["radii"])
    one = one_mm(spec)
    if spec.get("ends") == "ALIAS2027":
        fr, face, fine = frames_on_surface(sc, S, crv, alias_ends(sc, S, crv, spec)[1], straight=True), spec.get("face"), 0.2 * spec["tol"]
    else:
        fr, face, fine = offset_frames(sc, S, crv, spec["ext"], r, offsets(spec, r)[0], one), None, None
    return offset_lines(sc, S, fr, at, *offsets(spec, at(fr[0]) if callable(at) else at), one, face, fine)


def compute_build(sc, crv, S, spec):
    """sc_build 'TUBOFF' (the tube or groove): (surface, note, None, contacts for the gap's re-trim)."""
    from .pointedge import beside
    if S is not None:
        crv = on_surface(sc, crv, S, spec["tol"])
        sc = beside(sc, spec, crv)
    fr, joints = tube_frames(sc, S, crv, spec)
    radius = station_radii(sc, crv, spec, fr)
    surf, spans, dev = tube_surface(fr, radius, spec["kind"], *offsets(spec, radius), spec["tol"],
                                    spec.get("periodic"), spec.get("flip", False), joints)
    contacts = None
    if spec.get("retrim") and S is not None:
        lines = spec_lines(sc, S, crv, spec)
        if 1.0 in lines and -1.0 in lines:
            contacts = {name: None for name in spec["retrim"]}
            contacts["_strip"] = (lines[1.0][0], lines[-1.0][0], mid_uv(sc, S, crv))
    note = f"{spans} span(s) along, deviation {dev:.3g}" if dev > spec["tol"] else ""
    return surf, note, None, contacts


def update_offset_cos(ob, spec):
    """sc_build 'TUBOFFCOS' on an offset curve on surface: recompute its line."""
    from . import sc
    from .surftools import curve_world, surface_world
    if "run" in spec:                           # Chain Select
        from .chainrun import result
        hit = result(sc, spec)["lines"].get((spec["side"], *spec["seg"]))
        if hit is None:
            raise ValueError("the offset no longer lies on this surface")
        _set_offset_cos(ob, sc, spec, spec["surfaces"][spec["seg"][0]], *hit)
        return
    src = bpy.data.objects.get(spec["curves"][0])
    if src is None:
        raise ValueError("the input curve is missing")
    S = surface_world(spec["surfaces"][0])
    if spec.get("measure") == "ARC":            # Curve & COS Offset, Offset Measure Arc Length
        from .tuboffset import frames_on_surface
        lines = geodesic_offset_lines(sc, S, frames_on_surface(sc, S, curve_world(src), 0.0), spec["radius"])
    else:
        from .pointedge import beside
        crv = on_surface(sc, curve_world(src), S, spec["tol"])
        lines = spec_lines(beside(sc, spec, crv), S, crv, spec)
    if spec["side"] not in lines:
        raise ValueError("the offset no longer lies on the surface")
    _set_offset_cos(ob, sc, spec, spec["surfaces"][0], *lines[spec["side"]])


def _set_offset_cos(ob, sc, spec, surface, uv, pts):
    from .curveedit import replace_curve
    from .surfedit import COS_KEY
    line = straight_or_fit(sc, pts, spec["tol"])
    if line is None:
        from .surfedit import cos_fit
        line = cos_fit(pts, spec["tol"])
    replace_curve(ob, line)
    ob[COS_KEY] = json.dumps({"surface": surface, "uv": [list(p) for p in uv]})


def parse_points(text, scene):
    """The radius points of the option's text (positions, radii in mm) in scene units, sorted."""
    from .units import to_units
    out = []
    for part in text.replace(";", ",").split(","):
        nums = part.split()
        if not nums:
            continue
        try:
            s, r = (float(x) for x in nums)
        except ValueError:
            raise ValueError(f"Radius Points: '{part.strip()}' is not a position and a radius") from None
        if not (0.0 <= s <= 1.0 and r > 0.0 and math.isfinite(r)):
            raise ValueError(f"Radius Points: '{part.strip()}': the position is 0 .. 1, the radius above 0")
        out.append((s, to_units(0.001 * r, scene)))
    out.sort()
    if any(b[0] - a[0] < 1e-6 for a, b in zip(out, out[1:])):
        raise ValueError("Radius Points: two points at one position")
    return out


def points_text(points, scene):
    """The option's text for radius points in scene units ("": one radius)."""
    from .units import to_metres
    return ", ".join(f"{s:.9g} {1000.0 * to_metres(r, scene):.9g}" for s, r in points) if len(points) > 1 else ""


# --------------------------------------------------------------------------- operator

class SURFCORE_OT_tube(bpy.types.Operator):
    """Tubular Offset (Alias): a tube (or a groove) of a radius along a curve on a surface, with curves on the
    surface where it meets the tube, or the gap trimmed out (also around plain curves: the tube alone)"""
    bl_idname = "surfcore.tube"
    bl_label = "Tubular Offset"
    bl_options = {'REGISTER', 'UNDO'}
    META_KEEP = ("radius_points", "end_rule")   # (belongs to one tube: the next starts with one radius)
    ONLY_WITH = {"tangent_offset": "old_offsets", "normal_offset": "old_offsets"}
    old_offsets: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})      # the two offsets are lengths (tubes of v0.488.0 and older)
    end_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # (how far past the ends; "": v0.486.0 and older)
    surface: EnumProperty(name="Surface", items=SURFACE_KINDS, default="TUBE")
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH', description="Alias: 10 mm")
    radius_points: bpy.props.StringProperty(name="Radius Points", default="", options={'SKIP_SAVE'},
                                            description="A variable radius: position along the curve (0 .. 1) and radius in mm, the "
                                                        "points separated by commas, e.g. 0 10, 0.5 30, 1 10. In the view: the "
                                                        "radius manipulators (Shift+click on the curve adds one)")
    tangent_factor: FloatProperty(name="Tangent Offset", default=0.0, min=-1.0, max=1.0,
                                  description="Moves the tube across the curve, in the surface, by this part of the radius (Alias: -1 to 1)")
    normal_factor: FloatProperty(name="Normal Offset", default=0.0, min=-1.0, max=1.0,
                                 description="Moves the tube along the surface normal by this part of the radius (Alias: -1 to 1)")
    tangent_offset: FloatProperty(name="Tangent Offset", default=0.0, unit='LENGTH',
                                  description="Moves the tube across the curve, in the surface: a length, as in the version that made this tube")
    normal_offset: FloatProperty(name="Normal Offset", default=0.0, unit='LENGTH',
                                 description="Moves the tube along the surface normal: a length, as in the version that made this tube")
    flip: BoolProperty(name="Flip", default=False,
                       description="The groove above the surface: its section turned 180 degrees about the curve (Alias: off; a tube stays as it is)")
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPES, default="COS")
    history: BoolProperty(name="Create History", default=True)
    periodic: BoolProperty(name="Periodic", default=False,
                           description="Surface Structure (Tube): the section a smooth closed circle of the V degree "
                                       "and spans, no seam kink (Alias 2027 option, off)")
    seam_angle: FloatProperty(name="Seam Angle", default=0.0, min=-360.0, max=360.0,
                              description="Turns the seam of the periodic section (the shape stays; Alias: 0)")
    v_degree: bpy.props.IntProperty(name="V Degree", default=5, min=2, max=9,
                                    description="Degree around the periodic section (Alias: 5)")
    v_spans: bpy.props.IntProperty(name="V Spans", default=8, min=3, max=64,
                                   description="Spans around the periodic section (Alias: 8)")
    __annotations__.update(chain_props())       # Chain Select, Surface Type

    def draw(self, context):
        lay = self.layout
        two = ("tangent_offset", "normal_offset") if self.old_offsets else ("tangent_factor", "normal_factor")
        for p in ("surface", "radius", "radius_points", *two, "flip", "trim_type", "history"):
            if p != "flip" or self.surface == "GROOVE":
                row = lay.row()
                row.enabled = p != "radius" or self.radius_points.count(",") == 0        # (Alias greys it as well)
                row.prop(self, p)
        if self.surface == "TUBE":
            lay.prop(self, "periodic")
            if self.periodic:
                for p in ("seam_angle", "v_degree", "v_spans"):
                    lay.prop(self, p)
        draw_props(lay, self)

    def _chain(self, context, run, others, opts, made, notes):
        """The tube, its curves on surface or the gap along a run [(curve, surface)]. The number of curves on surface."""
        from . import sc
        from .chainrun import base_spec, cut_all, make, members, record_cuts, result
        spec = base_spec("TUBOFF", run, others, kind=self.surface, surface_type=self.surface_type, chain_select=True, **opts)
        res = result(sc, spec)
        tubes = []
        if self.surface != "NONE":
            tubes = make(context, spec, [(k, "piece", 0, "Tube_srf") for k in members(spec, res)], self.bl_label)[0]
            made += tubes
            if res["dev"] > opts["tol"]:
                notes.append(f"along the chain, deviation {res['dev']:.3g}")
        n = 0
        own = {s.name for _c, s in run}
        if self.trim_type == "COS":
            for (side, j, i), (uv, pts) in res["lines"].items():
                so = bpy.data.objects[spec["surfaces"][j]]
                c = make_offset_cos(context, f"{so.name} tubular offset {'A' if side > 0.0 else 'B'}", sc, uv, pts, so)
                c["sc_build"] = json.dumps({**spec, "tool": "TUBOFFCOS", "side": side, "seg": [j, i]})
                made.append(c)
                n += 1
        elif self.trim_type == "AUTOMATIC":
            names = [x for x in spec["surfaces"] if x in own or x in res["cuts"]]
            missed = record_cuts(tubes[0], names) if tubes and self.history else cut_all(spec, {x: spec["loops"][x] for x in names}, res["cuts"])
            notes += [f"{x}: the offset lines do not cross the surface's edges; not trimmed" for x in missed]
        if not self.history:
            for o in made[-n - len(tubes):] if n + len(tubes) else ():
                if "sc_build" in o:
                    del o["sc_build"]
        return n

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .importing import TRIM_KEY
        from .surfedit import COS_KEY, sworld
        from .surftools import BUILD_KEY, curve_world, retrim_stamp
        from .units import to_units
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        crvs = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if not crvs:
            self.report({'INFO'}, "Tubular Offset: pick a curve on a surface (or a curve)")
            return {'CANCELLED'}
        try:
            radii = parse_points(self.radius_points, context.scene)
        except ValueError as e:
            self.report({'WARNING'}, f"Tubular Offset: {e}")
            return {'CANCELLED'}
        radius = radii[0][1] if len(radii) == 1 else self.radius
        tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
        ext = to_units(0.001, context.scene)                 # the offset lines' frames past the ends
        from . import sc as core
        from .pointedge import beside
        made, n_cos, notes = [], 0, []
        off = {"toff": self.tangent_offset, "noff": self.normal_offset} if self.old_offsets else {"tfac": self.tangent_factor, "nfac": self.normal_factor}
        if self.chain_select:
            from .chainrun import picked_runs
            runs, crvs = picked_runs(context, crvs, surfs, True)
            opts = {"radius": self.radius, **off, "ext": ext, "tol": tol, "mm": True,
                    "periodic": [self.v_degree, self.v_spans, self.seam_angle] if self.periodic and self.surface == "TUBE" else None}
            for run in runs:
                try:
                    own = {s for _c, s in run}
                    n_cos += self._chain(context, run, [o for o in surfs if o not in own], opts, made, notes)
                except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                    self.report({'WARNING'}, f"Tubular Offset: {run[0][0].name} ...: {e}")
        for crv in crvs:
            sc = core
            so = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", "")) if COS_KEY in crv else None
            if surfs and so not in surfs:               # (several curves: each on its own one of the picked surfaces)
                so = surfs[0]
            try:
                cw = curve_world(crv)
                per = ([self.v_degree, self.v_spans, self.seam_angle]
                       if self.periodic and self.surface == "TUBE" else None)
                if so is not None:
                    S = sworld(so)
                    cw = on_surface(core, cw, S, tol)
                    sc = beside(core, {"tip": True}, cw)
                else:
                    S = None
                spec = {"curves": [crv.name], "surfaces": [so.name] if so else [], "radius": radius,
                        **off, "ext": ext, "tol": tol, "tip": True, "mm": True}
                if len(radii) > 1:
                    spec["radii"] = [list(p) for p in radii]
                if self.end_rule:
                    face = picked_face(so, core, S, cw) if so is not None else None
                    spec.update(ends="ALIAS2027", **({"face": face} if face else {}))
                tube_ob = None
                if self.surface != "NONE":
                    fr, joints = tube_frames(sc, S, cw, dict(spec, kind=self.surface, periodic=per))
                    at = station_radii(sc, cw, spec, fr)
                    surf, spans, dev = tube_surface(fr, at, self.surface, *offsets(spec, at),
                                                    tol, per, self.flip and self.surface == "GROOVE", joints)
                    colls = list(so.users_collection) if so else list(crv.users_collection)
                    tube_ob = create_cage("Tube_srf", surf, colls)
                    rebuild_display(tube_ob)
                    if self.history:
                        tube_ob[BUILD_KEY] = json.dumps(dict(spec, tool="TUBOFF", kind=self.surface, periodic=per, flip=self.flip and self.surface == "GROOVE"))
                    made.append(tube_ob)
                    if dev > tol:
                        notes.append(f"along {spans} spans, deviation {dev:.3g}")
                if so is None or self.trim_type == "OFF":
                    continue
                lines = spec_lines(sc, S, cw, spec)
                if 1.0 not in lines or -1.0 not in lines:
                    notes.append(f"{crv.name}: the tube does not meet the surface on both sides")
                    continue
                if self.trim_type == "COS":
                    for side, tag in ((1.0, "A"), (-1.0, "B")):
                        uv, pts = lines[side]
                        c = make_offset_cos(context, f"{so.name} tubular offset {tag}", sc, uv, pts, so)
                        if self.history:
                            c["sc_build"] = json.dumps(dict(spec, tool="TUBOFFCOS", side=side))
                        made.append(c)
                        n_cos += 1
                else:
                    before = json.loads(so[TRIM_KEY])["loops"] if TRIM_KEY in so else None
                    if not cut_strip(so, lines[1.0][0], lines[-1.0][0], mid_uv(sc, S, cw)):
                        notes.append(f"{so.name}: the offset lines do not cross the surface's edges; not trimmed")
                    elif tube_ob is not None and self.history:
                        sp = json.loads(tube_ob[BUILD_KEY])
                        sp["retrim"], sp["retrim_at"] = {so.name: before}, retrim_stamp()
                        tube_ob[BUILD_KEY] = json.dumps(sp)
            except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Tubular Offset: {crv.name}: {e}")
                continue
        if not made and self.trim_type != "AUTOMATIC":
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        if made:
            context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        n_srf = sum(1 for o in made if is_surface(o))
        msg = f"Tubular Offset: {n_srf} surface(s), {n_cos} curve(s) on surface"
        if self.trim_type == "AUTOMATIC":
            msg += ", gap trimmed"
        self.report({'WARNING'} if notes else {'INFO'}, msg + ("; " + "; ".join(notes) if notes else ""))
        if made and self.history and (self.options.is_invoke or self.options.is_repeat):
            from .tubeman import start_later                # Alias: the radius manipulators on the curve
            start_later(made[0].name)
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_tube,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
