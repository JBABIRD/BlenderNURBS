# SPDX-License-Identifier: GPL-3.0-or-later
"""Fillet Flange (Alias Surfaces palette > Rolled Edge), as Alias 2027.1 builds it (alias_check/FILLET_FLANGE_2027.md).

Pick a curve on a surface. A fillet leaves the surface tangentially, turns over the Sweep Angle and goes on as a
straight flange; the fillet and the flange are two surfaces (Alias: Fillet_srf degree 5 x 5, Flange_srf 5 x 1, U
along the curve), and the fillet's contact line is left on the surface as a curve on surface.

Explicit Control (Alias option): U degree along, V degree of the sections (3..6), Max Spans; spans along are halved
from one as Alias does (alias_check/FILLET_FLANGE_2027.md).

Each section lies in the plane across the curve. The profile starts at its contact on the surface, along the surface
toward the curve, and turns toward the surface normal (Wall Flip: against it); Fillet Flip puts it on the other side
of the curve (default: the side t x n, t the curve's direction, n the surface normal). Sections:
- G1 Circular (Radius): Alias' degree-5 arc, G2 with the circle at both ends, arms radius x angle / 5, its middle
  on the circle;
- G1 Tangent / G2 Curvature (Center radius, Form factor): Alias' sections in the frame of their two tangent lines
  (the same as Surface Fillet's), scaled so that the radius of curvature in the middle is the Center radius.
Shift Method places the profile: Off: where a 90-degree section would touch the wall (the plane through the curve
along the normal; G1 Circular: the ball touches it); Fillet Only: the fillet's end over the curve; Flange+Fillet
(Alias' default): the flange's end over the curve (both from Off, shifted by the flat profile's width).
Wall (Alias 2027.1, alias_check/FILLET_FLANGE_2027.md): Type Normal, the wall along the normal tilted by Angle away
from the fillet; Type Draft, the wall along the Draft Vector (X / Y / Z, either sense) tilted by Draft Angle. The
shift methods then put the 90-degree section touching that wall (Off), the fillet's end on it (Fillet Only) or the
flange's end on it (Flange+Fillet); a section that would cross the wall falls back to Off (as Alias: sweep 120, or a
tilted wall with sweep 90). The section's shape does not change with the wall.
Flange Type Parting line (Alias 2027.1): the flange runs along the pull vector (X / Y / Z; Alias with no vector
picked: Z) tilted by the Draft Angle toward the wall; the sweep at each station is the angle from the surface to it
(Tube Flange likewise: the angle from the tube's start direction). Modify range (Alias' Tube Flange Range): only the
part of the curve from Start to End (fractions of its length).
"""

import functools
import json
import math
import zlib

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

from . import filletcheck
from .chainrun import ANGLE, chain_props, draw_props

TOOL = "FILLETFLANGE"


def _bezier(P, t, d=0):
    P = np.asarray(P, dtype=np.float64)
    n = len(P) - 1
    for _ in range(d):
        P = n * (P[1:] - P[:-1])
        n -= 1
    B = np.array([math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)])
    return B @ P


@functools.lru_cache(maxsize=4096)
def _arc5_b(theta):
    """arc5's second arm's excess at radius 1 (it only depends on the angle)."""
    a = theta / 5.0
    h = a * a / 0.8
    x0, z0 = math.sin(theta), 1.0 - math.cos(theta)         # the arc's end, from its start (tau, nu)
    c, s = math.cos(theta), math.sin(theta)

    def g(b):
        x = 5.0 * a + 10.0 * (a + b) + 10.0 * (x0 - (a + b) * c - h * s) + 5.0 * (x0 - a * c) + x0
        z = 10.0 * h + 10.0 * (z0 - (a + b) * s + h * c) + 5.0 * (z0 - a * s) + z0
        return math.hypot(x / 32.0, z / 32.0 - 1.0) - 1.0

    lo, hi = -a, 3.0 * a
    glo = g(lo)
    for _ in range(100):
        m = 0.5 * (lo + hi)
        gm = g(m)
        if (gm < 0) == (glo < 0):
            lo, glo = m, gm
        else:
            hi = m
    return 0.5 * (lo + hi)


def arc5(c, tau, nu, r, theta):
    """Alias' degree-5 circular arc (Fillet Flange G1 Circular, exact to 1e-6 mm): from c along the unit tangent
    tau, turning toward the unit normal nu with radius r over theta; curvature 1/r at both ends, end arms
    r theta / 5, the tangential part of the second CVs set so that the middle point lies on the circle."""
    c, tau, nu = (np.asarray(x, dtype=np.float64) for x in (c, tau, nu))
    C = c + r * nu
    E = C + r * (math.sin(theta) * tau - math.cos(theta) * nu)
    t1 = math.cos(theta) * tau + math.sin(theta) * nu
    n1 = (C - E) / r
    a = r * theta / 5.0
    h = a * a / (0.8 * r)

    def mk(b):
        return np.array([c, c + a * tau, c + (a + b) * tau + h * nu, E - (a + b) * t1 + h * n1, E - a * t1, E])

    return mk(_arc5_b(float(theta)) * r)


def arc_n(c, tau, nu, r, theta, n):
    """A circular arc of degree n (3..6) as Alias' Fillet Flange Explicit Control builds its sections: 5: arc5;
    3: the cubic with arms 4/3 tan(theta/4) r (Alias exactly); 4, 6: curvature 1/r at both ends (6: arms
    r theta / 6 as Alias), symmetric, the free CVs by least squares of the radial error (Alias' degree-6 CVs differ
    by up to 0.003 mm, its curve and this one lie within 3e-6 mm of the circle)."""
    if n == 5:
        return arc5(c, tau, nu, r, theta)
    c, tau, nu = (np.asarray(x, dtype=np.float64) for x in (c, tau, nu))
    C = c + r * nu
    E = C + r * (math.sin(theta) * tau - math.cos(theta) * nu)
    t1 = math.cos(theta) * tau + math.sin(theta) * nu
    n1 = (C - E) / r
    if n == 3:
        k = 4.0 / 3.0 * math.tan(0.25 * theta) * r
        return np.array([c, c + k * tau, E - k * t1, E])
    m = (c - C) + (E - C)
    m /= np.linalg.norm(m)
    ch = math.cos(0.5 * theta)
    if n == 4:
        def mk(x):
            a = x[0]
            h = 4.0 * a * a / (3.0 * r)
            return np.array([c, c + a * tau, C + (r - h) / ch * m, E - a * t1, E])
        x = np.array([r * theta / 4.0])
    else:
        a = r * theta / 6.0
        h = 6.0 * a * a / (5.0 * r)

        def mk(x):
            return np.array([c, c + a * tau, c + x[0] * tau + h * nu, C + x[1] * m, E - x[0] * t1 + h * n1,
                             E - a * t1, E])
        P5 = arc5(c, tau, nu, r, theta)
        x = np.array([2.0 * a, float((0.5 * P5[2] + 0.5 * P5[3] - C) @ m)])
    ts = np.linspace(0.0, 1.0, 41)[1:-1]

    def res(x):
        P = mk(x)
        return np.array([np.linalg.norm(_bezier(P, t) - C) - r for t in ts])
    for _ in range(30):
        f = res(x)
        J = np.empty((len(ts), len(x)))
        for j in range(len(x)):
            dx = np.zeros_like(x)
            dx[j] = 1e-7 * r
            J[:, j] = (res(x + dx) - f) / dx[j]
        step = np.linalg.lstsq(J, -f, rcond=None)[0]
        x = x + step
        if float(np.abs(step).max()) < 1e-13 * r:
            break
    return mk(x)


def degree_change(P, n):
    """A Bezier of degree n near P (other degree): raised exactly; lowered by least squares at uniform
    parameters, the ends and end tangent directions kept."""
    P = np.asarray(P, dtype=np.float64)
    while len(P) - 1 < n:
        m = len(P)
        Q = np.empty((m + 1, P.shape[1]))
        Q[0], Q[m] = P[0], P[-1]
        for i in range(1, m):
            Q[i] = i / m * P[i - 1] + (1.0 - i / m) * P[i]
        P = Q
    if len(P) - 1 == n:
        return P
    if n <= 1:
        return np.array([P[0], P[-1]])
    if n == 2:                                  # the end tangents' meeting point (Alias' Profile V degree 2)
        d0, d1 = P[1] - P[0], P[-1] - P[-2]
        M = np.column_stack([d0, d1])           # P0 + s d0 = Pn - u d1
        st = np.linalg.lstsq(M, P[-1] - P[0], rcond=None)[0]
        if np.linalg.matrix_rank(M) < 2 or st[0] <= 0.0 or st[1] <= 0.0:
            return np.array([P[0], 0.5 * (P[0] + P[-1]), P[-1]])
        return np.array([P[0], 0.5 * (P[0] + st[0] * d0 + P[-1] - st[1] * d1), P[-1]])
    ts = np.linspace(0.0, 1.0, 4 * len(P) + 1)
    target = np.array([_bezier(P, t) for t in ts])
    d0 = P[1] - P[0]
    d1 = P[-1] - P[-2]
    d0 /= max(np.linalg.norm(d0), 1e-300)
    d1 /= max(np.linalg.norm(d1), 1e-300)
    B = np.array([[math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)] for t in ts])
    dim = P.shape[1]
    # unknowns: arm lengths l0, l1, then the inner CVs 2 .. n-2
    nin = n - 3
    A = np.zeros((len(ts) * dim, 2 + nin * dim))
    rhs = (target - np.outer(B[:, 0] + B[:, 1], P[0]) - np.outer(B[:, n] + B[:, n - 1], P[-1])).reshape(-1)
    for k in range(dim):
        A[k::dim, 0] = B[:, 1] * d0[k]
        A[k::dim, 1] = -B[:, n - 1] * d1[k]
        for i in range(nin):
            A[k::dim, 2 + i * dim + k] = B[:, 2 + i]
    x = np.linalg.lstsq(A, rhs, rcond=None)[0]
    Q = np.empty((n + 1, dim))
    Q[0], Q[n] = P[0], P[-1]
    Q[1] = P[0] + x[0] * d0
    Q[n - 1] = P[-1] - x[1] * d1
    for i in range(nin):
        Q[2 + i] = x[2 + i * dim: 2 + (i + 1) * dim]
    return Q


def _bez_max(cv, f, n=41):
    """Largest f(point) over a Bezier curve: sampled, then refined by golden section around the best sample."""
    ts = np.linspace(0.0, 1.0, n)
    vals = [f(_bezier(cv, x)) for x in ts]
    i = int(np.argmax(vals))
    a, b = ts[max(i - 1, 0)], ts[min(i + 1, n - 1)]
    g = 0.5 * (math.sqrt(5.0) - 1.0)
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(_bezier(cv, c)), f(_bezier(cv, d))
    for _ in range(60):
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(_bezier(cv, c))
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(_bezier(cv, d))
    return max(vals[i], fc, fd)


def _mid_radius(shape, corner):
    e1, e2 = np.array([1.0, 0.0]), np.array([math.cos(corner), math.sin(corner)])
    P = np.array([x * e1 + y * e2 for x, y in shape])
    d1, d2 = _bezier(P, 0.5, 1), _bezier(P, 0.5, 2)
    return float(np.linalg.norm(d1) ** 3 / max(abs(d1[0] * d2[1] - d1[1] * d2[0]), 1e-300))


_X = np.linspace(0.0, 1.0, 81)                  # a degree-5 Bezier's first and second derivative there, from the differences of its CVs
_D1 = np.array([[5.0 * math.comb(4, i) * x ** i * (1.0 - x) ** (4 - i) for i in range(5)] for x in _X])
_D2 = np.array([[20.0 * math.comb(3, i) * x ** i * (1.0 - x) ** (3 - i) for i in range(4)] for x in _X])


class Section:
    """The flat profile of one continuity: contact distance and CVs for a sweep angle."""

    def __init__(self, sc, kind, radius, center_radius, form, specify="CENTER_RADIUS"):
        self.sc, self.kind, self.r, self.cr, self.form = sc, kind, radius, center_radius, form
        self.specify = specify
        self._cache = {}

    def shape(self, theta):
        """(shape, contact distance). Specify (Alias' Panel Gap, 2026-12-14): CENTER_RADIUS: the form factor's
        shape scaled to the center radius; TANGENT_OFFSET: scaled to the contact distance r (the radius field
        holds the tangent offset, as in Alias); BOTH: contact distance r and the form factor solved so that the
        middle radius is the center radius (Alias then hides Form factor)."""
        key = round(theta, 12)
        if key not in self._cache:
            corner = math.pi - theta
            if self.specify == "BOTH":
                self._cache[key] = (self._form_for(corner), self.r)
            else:
                sh = self.sc.fillet_section_shape(self.kind, self.form, corner)
                D = self.r if self.specify == "TANGENT_OFFSET" else self.cr / _mid_radius(sh, corner)
                self._cache[key] = (sh, D)
        return self._cache[key]

    def _form_for(self, corner):
        """The shape whose middle radius is cr at contact distance r (Specify Both)."""
        want = self.cr / self.r
        g = lambda f: _mid_radius(self.sc.fillet_section_shape(self.kind, f, corner), corner) - want
        fs = [0.02 * 1.25 ** i for i in range(30)]
        vals = [g(f) for f in fs]
        for i in range(len(fs) - 1):
            if (vals[i] < 0.0) != (vals[i + 1] < 0.0):
                lo, hi, glo = fs[i], fs[i + 1], vals[i]
                for _ in range(80):
                    m = 0.5 * (lo + hi)
                    gm = g(m)
                    if (gm < 0.0) == (glo < 0.0):
                        lo, glo = m, gm
                    else:
                        hi = m
                return self.sc.fillet_section_shape(self.kind, 0.5 * (lo + hi), corner)
        raise ValueError("Specify Both: no form factor gives this center radius at this tangent offset")

    def distance(self, theta):
        """Contact distance from the corner of the two tangent lines."""
        if self.kind == "G1_CIRCULAR":
            return self.r * math.tan(0.5 * theta)
        return self.shape(theta)[1]

    def cvs(self, c, tau, nu, theta):
        if self.kind == "G1_CIRCULAR":
            return arc5(c, tau, nu, self.r, theta)
        sh, D = self.shape(theta)
        k = c + D * tau
        e2 = math.cos(theta) * tau + math.sin(theta) * nu
        return np.array([k + D * (-x * tau + y * e2) for x, y in sh])

    def curved(self, tau, nu, theta, k):
        """The G2 Curvature section starting with the curvature k of the surface (toward nu), as Surface Fillet's (build.rs,
        curvature_section_g2: the second arm keeps its length while its end leaves the tangent), as long as the flat one; the form factor
        such that its smallest radius of curvature is still the center radius (Alias 2027.1). CVs from the contact."""
        D = self.shape(theta)[1]
        cos, sin = math.cos(theta), math.sin(theta)
        ex, ey = D + D * cos, D * sin           # the end; in the plane of tau and nu

        def cvs(form):
            f = 0.5 * (1.0 + form)

            def inner(a):
                off = 1.25 * k * a * a
                on = math.sqrt(max((f * a) ** 2 - off * off, 0.0))
                b = (1.0 + f) * a
                return a + on, off, ex - b * cos, ey - b * sin

            def gap(a):
                px, py, qx, qy = inner(a)
                return math.hypot(px - qx, py - qy) - form * a
            lo = 0.5 * D / (1.0 + f + form)
            hi = 1.05 * lo
            glo, ghi = gap(lo), gap(hi)
            for _ in range(30):                 # secant: the gap closes evenly with the arms
                if abs(ghi - glo) < 1e-300 or abs(ghi) < 1e-13 * D:
                    break
                lo, hi, glo = hi, min(max(hi - ghi * (hi - lo) / (ghi - glo), 1e-3 * D), 2.0 * D), ghi
                ghi = gap(hi)
            lo = hi
            px, py, qx, qy = inner(lo)
            return np.array([(0.0, 0.0), (lo, 0.0), (px, py), (qx, qy), (ex - lo * cos, ey - lo * sin), (ex, ey)])

        def tight(form):
            """How much smaller than the center radius the smallest radius is (in curvature)."""
            P = cvs(form)
            d1, d2 = _D1 @ np.diff(P, axis=0), _D2 @ np.diff(P, 2, axis=0)
            q = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / (d1 ** 2).sum(axis=1) ** 1.5
            i = min(max(int(np.argmax(q)), 1), len(q) - 2)
            a, m, b = q[i - 1:i + 2]
            w = a - 2.0 * m + b
            return (m - (a - b) ** 2 / (8.0 * w) if w < 0.0 else m) * self.cr - 1.0
        f0, f1 = self.form, self.form * 1.02
        r0, r1 = tight(f0), tight(f1)
        for _ in range(20):
            if abs(r1 - r0) < 1e-300 or abs(r1) < 1e-10:
                break
            f0, f1, r0 = f1, min(max(f1 - r1 * (f1 - f0) / (r1 - r0), 0.02), 4.0), r1
            r1 = tight(f1)
        P = cvs(f1 if abs(r1) < 1e-6 else self.form)
        return P[:, :1] * tau + P[:, 1:] * nu

    def out(self, cv, c, tau, nu, theta, dv):
        """The section's CVs in the surface's V degree dv (Explicit Control; 5 = cv)."""
        if dv == 5:
            return cv
        if self.kind == "G1_CIRCULAR":
            return arc_n(c, tau, nu, self.r, theta, dv)
        return degree_change(cv, dv)

    def width(self, theta):
        """Width of the flat fillet across the wall (contact to end)."""
        return self.distance(theta) * (1.0 + math.cos(theta))


def _basis(knots, deg, xs):
    """B-spline basis matrix (len(xs) x number of CVs) for a clamped knot vector."""
    from .curveedit import basis_matrix
    kn = np.asarray(knots, dtype=np.float64)
    return basis_matrix(kn, deg, np.clip(np.asarray(xs, dtype=np.float64), kn[deg], kn[len(kn) - deg - 1]))


def _fit_tracks(params, tracks, inner, deg=5, closed=False):
    """CV tracks (stations x K x 3) fitted along by degree `deg` with the interior knots `inner` (in 0..1), first
    and last rows exact: (knots, CV rows). closed: the first and last row are the same, and so is the derivative there
    (two spans or more)."""
    knots = [0.0] * (deg + 1) + [float(x) for x in inner] + [1.0] * (deg + 1)
    A = _basis(knots, deg, params)
    T = np.asarray(tracks, dtype=np.float64)
    N, K = T.shape[0], T.shape[1]
    flat = T.reshape(N, -1)
    first, last = flat[0], flat[-1]
    R = flat - np.outer(A[:, 0], first) - np.outer(A[:, -1], last)
    if closed and inner and deg > 1 and A.shape[1] > 4:   # (P1 - P0) / h0 = (Pn - Pn-1) / h1: P1 follows Pn-1
        h = (knots[deg + 1] - knots[1]) / (knots[-2] - knots[-deg - 2])
        B = A[:, 2:-1].copy()
        B[:, -1] -= h * A[:, 1]
        P1 = first + h * last
        X = np.linalg.lstsq(B, R - np.outer(A[:, 1], P1), rcond=None)[0]
        return knots, np.vstack([first, P1 - h * X[-1], X, last]).reshape(-1, K, 3)
    inner_cv = np.linalg.lstsq(A[:, 1:-1], R, rcond=None)[0] if A.shape[1] > 2 else np.zeros((0, flat.shape[1]))
    C = np.vstack([first, inner_cv, last]).reshape(-1, K, 3)
    return knots, C


def halving_spans(fit_err, tol, max_spans):
    """Alias' span rule along Fillet Flange (alias_check/FILLET_FLANGE_2027.md, Explicit Control): start with one
    span; each round halves every span whose error exceeds tol, left to right, until Max Spans is reached.
    fit_err(inner) -> per-span errors. Returns the interior knots and the log of rounds."""
    inner, log = [], []
    while True:
        errs = fit_err(inner)
        log.append([round(float(e), 6) for e in errs])
        bounds = [0.0] + inner + [1.0]
        n = len(bounds) - 1
        new = list(inner)
        for i, e in enumerate(errs):
            if e > tol and n < max_spans:
                new.append(0.5 * (bounds[i] + bounds[i + 1]))
                n += 1
        if len(new) == len(inner):
            return inner, log
        inner = sorted(new)


def _opt_vector(opts, dir_key, axis_key):
    """A draft / pull vector of the options: an explicit direction (View or Picked, resolved by the operator), else
    the axis X / Y / Z (Z by default)."""
    d = opts.get(dir_key)
    if d is not None:
        v = np.asarray(d, dtype=np.float64)
        n = float(np.linalg.norm(v))
        if n > 1e-12:
            return v / n
    return np.array({"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0)}.get(opts.get(axis_key, "Z"), (0.0, 0.0, 1.0)))


VECTOR_ITEMS = [("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""),
                ("VIEW", "View", "The view direction when the tool ran (toward the eye)"),
                ("PICKED", "Picked", "A construction vector (its name in Picked Vector)")]


def resolve_vector(op, context, choice):
    """The direction of a View / Picked vector option (None for X / Y / Z). Raises ValueError for a missing vector."""
    if choice == "VIEW":
        from .curveedit import view_axis
        return [float(x) for x in view_axis(op, context)]
    if choice == "PICKED":
        vo = bpy.data.objects.get(op.picked_vector)
        if vo is None or vo.get("sc_construction") != "VECTOR":
            raise ValueError("Picked: type the name of a construction vector in Picked Vector")
        return [float(x) for x in vo.matrix_world.col[2][:3]]
    return None


class _OnSurface:
    """One curve on one surface, what fillet_flange asks of it (chainrun.Run: the same for a chain of curves)."""

    def __init__(self, sc, S, crv, loops=None, tol=0.0):
        self.sc, self.S, self.X, self.crv, self.here = sc, S, S, crv, 0.0
        self.loops, self.tol = loops, tol
        deg, kn = crv[0], crv[1]
        self.tp = np.linspace(kn[deg], kn[-deg - 1], 2001)      # arc length of the curve -> its parameter
        P = np.array([sc.curve_eval(crv, float(x), 0)[0] for x in self.tp])
        self.sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        self.length = float(self.sl[-1])

    def grow(self, length):
        for e in ("U0", "U1", "V0", "V1"):      # contacts are solved on the surface extended past its edges
            try:
                self.X = self.sc.surface_extend(self.X, e, length, True)
            except ValueError:
                pass

    def at(self, s):
        return self.sc.curve_eval(self.crv, float(np.interp(s, self.sl, self.tp)), 1)

    def foot(self, q, own=False):
        """(point, normal) closest to q on the extended surface."""
        cu, cv, _d = self.sc.surface_closest(self.X, tuple(map(float, q)))
        return tuple(np.array(a[0]) for a in self.sc.surface_eval(self.X, [(cu, cv)]))

    def point(self, uv):
        return self.sc.surface_eval(self.S, [tuple(uv)])[0][0]

    def onto(self, q, own=False):
        """(uv, distance) of the closest point on the surface itself."""
        u, v, d = self.sc.surface_closest(self.S, tuple(map(float, q)))
        if self.loops:                          # a trimmed surface: what is kept of it (its border is a polyline: tol)
            d = max(d, self.sc.face_closest_many(self.S, self.loops, [tuple(map(float, q))])[0][3] - self.tol)
        return (u, v), d


def fillet_flange(sc, S, crv, opts, tol, stations=81, run=None, loops=None, ends=None):
    """Fillet Flange along the curve `crv` (CurveT, lying on surface S). opts: continuity (G1_CIRCULAR /
    G1_TANGENT / G2_CURVATURE), radius, center_radius, form, sweep (degrees), length, flange (bool), shift (OFF /
    FILLET / FLANGE_FILLET), fillet_flip, wall_flip. Returns {"fillet": SurfT, "flange": SurfT or None,
    "contact_uv": [...], "contact_pts": [...], "spans": n, "dev": d}.
    run: a chain of curves (chainrun.Run) in place of S and crv; returns {"pieces": {(member, "fillet" / "flange"): SurfT},
    "lines": [(surface, uv, points)] the contact, "dev"}.
    loops: the surface's trims, when crv is an edge of what they leave: the contact must lie on that part ("gaps": it does not
    everywhere in between). opts "foot" (since 2026-12-27; without it as before): beside a side closed to a point, where the surface cannot be
    carried on, the fillet ends where the contact has reached the border. "ball" (since 2026-12-27; without it as before): the sections as Alias
    2027.1 on curved surfaces (rolled_section). ends: where it does along the curve (fractions of its length), when that is known."""
    kind = opts.get("continuity", "G1_CIRCULAR")
    sec = Section(sc, kind, opts.get("radius", 10.0), opts.get("center_radius", 5.0), opts.get("form", 0.5))
    theta = math.radians(opts.get("sweep", 90.0))
    L = opts.get("length", 10.0) if opts.get("flange", True) else 0.0
    side = -1.0 if opts.get("fillet_flip") else 1.0
    upsign = -1.0 if opts.get("wall_flip") else 1.0
    shift = opts.get("shift", "FLANGE_FILLET")
    wall_type = opts.get("wall_type", "NORMAL")
    wall_angle = math.radians(float(opts.get("draft_angle" if wall_type == "DRAFT" else "wall_angle", 0.0)))
    draft_vec = None
    if wall_type == "DRAFT":
        draft_vec = _opt_vector(opts, "draft_dir", "draft_vector")
    pull_vec = None                             # Flange Type Parting line: pull vector and draft angle
    if opts.get("flange_type", "SWEEP") == "PARTING":
        pull_vec = _opt_vector(opts, "pull_dir", "pull_vector")
    part_draft = math.radians(float(opts.get("parting_angle", 0.0)))
    tube = bool(opts.get("tube"))
    explicit = bool(opts.get("explicit"))       # Explicit Control: degrees along (U) and across (V), Max Spans
    du = int(opts.get("u_degree", 5)) if explicit else 5
    dv = int(opts.get("v_degree", 5)) if explicit else 5
    max_spans = int(opts.get("max_spans", 100)) if explicit else 100               # Tube Flange: the section starts on the curve, toward n x t
    d90 = sec.distance(0.5 * math.pi)

    def flat(th):
        """The flat section from its contact: points (across toward the wall, up) and its end."""
        cv = sec.cvs(np.zeros(3), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), th)
        P = np.array([(q[0], q[2]) for q in (_bezier(cv, x) for x in np.linspace(0.0, 1.0, 81))])
        return P, P[-1]

    CV90 = sec.cvs(np.zeros(3), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), 0.5 * math.pi)
    flats = {}

    def flat_th(th):
        key = round(th, 12)
        if key not in flats:
            P, E = flat(th)
            flats[key] = (P, E, E + L * np.array([math.cos(th), math.sin(th)]))
        return flats[key]

    def shift_delta(alpha, th):
        """The contact's shift from the Off position for a wall tilted by alpha away from the fillet (flat
        profile: a point (x, z) clears the wall when contact distance >= x - z tan(alpha))."""
        if shift == "OFF":
            return 0.0
        Pth, Eth, FEth = flat_th(th)
        ta = math.tan(alpha)
        clear = lambda P: float((P[:, 0] - P[:, 1] * ta).max())
        if kind == "G1_CIRCULAR":                # the ball touching the wall (as touch())
            off = sec.r * (1.0 - math.sin(alpha)) / math.cos(alpha)
        else:
            off = _bez_max(CV90, lambda q: float(q[0] - q[2] * ta))
        end = Eth if shift == "FILLET" else FEth
        target = float(end[0] - end[1] * ta)
        body = Pth if shift == "FILLET" else np.vstack([Pth, FEth[None]])
        if target < clear(body) - 1e-9 * (1.0 + abs(target)):
            return 0.0                          # the section would cross the wall: Off
        return target - off

    delta = shift_delta(wall_angle, theta)
    reach = 4.0 * (d90 + abs(delta) + L + sec.distance(theta))
    variable, has_flange = opts.get("variable"), L > 0.0
    v0 = {"RADIUS": opts.get("radius", 10.0), "LENGTH": L,
          "ANGLE": opts.get("sweep", 90.0) if pull_vec is None else opts.get("parting_angle", 0.0)}.get(variable)
    if variable:
        v1 = float(opts["end_value"])
        if variable == "RADIUS" and kind != "G1_CIRCULAR":
            raise ValueError("a variable radius is built for the G1 Circular section")
        if variable == "LENGTH":
            has_flange = max(v0, v1) > 0.0
            reach += 4.0 * v1
        elif variable == "RADIUS":
            reach *= max(1.0, v1 / v0)

    def vary(s):
        """Variable: the radius, flange angle or flange length at the station s, linear in the curve's length from the start of the
        range to its end (how Alias goes from one value to the next is not recorded)."""
        nonlocal sec, theta, L, part_draft, d90, CV90, delta
        f0, f1 = sorted(min(max(float(opts.get(key, d)), 0.0), 1.0) if opts.get("range") else d
                        for key, d in (("range_start", 0.0), ("range_end", 1.0)))
        x = v0 + (v1 - v0) * min(max((s / Lc - f0) / max(f1 - f0, 1e-12), 0.0), 1.0)
        if variable == "LENGTH":
            L = x
        elif variable == "RADIUS":
            sec = Section(sc, kind, x, opts.get("center_radius", 5.0), opts.get("form", 0.5))
            d90 = sec.distance(0.5 * math.pi)
            CV90 = sec.cvs(np.zeros(3), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), 0.5 * math.pi)
        elif pull_vec is None:
            theta = math.radians(min(max(x, 1.0), 180.0 if tube else 179.0))
        else:
            part_draft = math.radians(x)
        flats.clear()
        if not tube:
            delta = shift_delta(wall_angle, theta)
    if run is None:
        from .pointedge import beside
        sc = beside(sc, opts, crv)
    site = run or _OnSurface(sc, S, crv, loops, tol)
    site.grow(reach)
    Lc = site.length
    if Lc <= 0.0:
        raise ValueError("the curve has no length")
    eps = 1e-9 * (1.0 + Lc + reach)

    def frame(s):
        site.here = s
        d = site.at(s)
        p, n = site.foot(d[0], own=True)
        t = np.array(d[1])
        t = t - n * float(t @ n)
        t /= np.linalg.norm(t)
        sd = np.cross(t, n) * side
        return p, t, n, sd / np.linalg.norm(sd)

    real = True                                 # the last contact: a foot, not only the nearest place on a border that cannot be carried on

    def contact(p, t, sd, sigma, guess=None):
        q = p + sigma * sd
        for _ in range(12):
            c, nc = site.foot(q)
            off = float((c - p) @ t)
            q = q - off * t
            if abs(off) < eps:
                break
        nonlocal real
        real = float(np.linalg.norm(np.cross(q - c, nc))) <= 1e-3 * d90
        return c, nc

    def profile_at(p, t, n, sd, sigma, th):
        c, nc = contact(p, t, sd, sigma)
        up = n * upsign
        nu = nc if float(nc @ up) >= 0.0 else -nc
        tau = np.cross(nu, t)
        tau /= np.linalg.norm(tau)
        if float(tau @ sd) > 0.0:
            tau = -tau
        return c, tau, nu, sec.cvs(c, tau, nu, th)

    def touch(p, t, n, sd, sigma, m):
        """Signed gap between the 90-degree section and the wall (the plane through the curve with unit normal m,
        m = sd for an untilted wall)."""
        c, tau, nu, cv = profile_at(p, t, n, sd, sigma, 0.5 * math.pi)
        if kind == "G1_CIRCULAR":
            return float((c + sec.r * nu - p) @ m) - sec.r
        return -_bez_max(cv, lambda q: -float((q - p) @ m))

    def wall(t, n, sd):
        """The wall's tilt away from the fillet (radians) and its unit normal toward the fillet's side."""
        up = n * upsign
        alpha = wall_angle
        if draft_vec is not None:
            w0 = draft_vec - t * float(draft_vec @ t)
            if np.linalg.norm(w0) > 1e-9:
                w0 = w0 / np.linalg.norm(w0)
                if float(w0 @ up) < 0.0:
                    w0 = -w0
                alpha += math.atan2(-float(w0 @ sd), float(w0 @ up))
        return alpha, sd * math.cos(alpha) + up * math.sin(alpha)

    def sweep_at(t, n, sd):
        """The sweep at a station: Parting line, the angle from the section's start direction (-sd) to the pull
        vector tilted by the draft; else the Sweep Angle."""
        if pull_vec is None:
            return theta
        up = n * upsign
        d0 = pull_vec - t * float(pull_vec @ t)
        if np.linalg.norm(d0) <= 1e-9:
            return theta
        if float(d0 @ up) < 0.0:
            d0 = -d0
        return min(max(math.atan2(float(d0 @ up), -float(d0 @ sd)) - part_draft, 1e-3), math.pi - 1e-3)

    e0, e1 = site.at(0.0), site.at(Lc)          # a closed edge goes on round its seam
    round_ = float(np.linalg.norm(np.subtract(e0[0], e1[0]))) <= 1e-6 * Lc and float(
        np.linalg.norm(np.cross(e0[1], e1[1]))) <= 1e-3 * float(np.dot(e0[1], e1[1]))

    def generator(s):
        """The wall at the station s (also a little past the ends): a point of the curve, its tangent and the wall's line through it."""
        if round_:
            s = s % Lc
        x = min(max(s, 0.0), Lc)
        p, t, n, sd = frame(x)
        up = n * upsign
        a = wall_angle
        if draft_vec is None:
            g = up * math.cos(a) - sd * math.sin(a)
        else:
            g = draft_vec if float(draft_vec @ up) >= 0.0 else -draft_vec
            g = g / np.linalg.norm(g)
            if a:                               # turned about the curve, away from the fillet
                e = np.cross(t, g) if float(np.cross(t, g) @ sd) < 0.0 else -np.cross(t, g)
                g = g * math.cos(a) + e * math.sin(a) + t * float(t @ g) * (1.0 - math.cos(a))
        return p + (s - x) * t, t, g, sd

    def along(s, c):
        """The place on the curve whose foot c is (from s on)."""
        for _ in range(8):
            p, t, _g, _sd = generator(s)
            d = float((c - p) @ t)
            s += d
            if abs(d) < eps:
                break
        return s

    def section(c, tau, nu, th):
        """The section's CVs; Alias' G2 Curvature starts with the surface's curvature."""
        if kind != "G2_CURVATURE" or not opts.get("ball"):
            return sec.cvs(c, tau, nu, th)
        e, k = 0.02 * d90, 0.0
        for x in (-e, e):
            q = site.foot(c + x * tau)[0] - c
            k += float(q @ nu) / max(float(q @ tau) ** 2, 1e-300)
        return c + sec.curved(tau, nu, th, k)

    def tube_sweep(s, more):
        """Tube Flange, Parting line (Alias 2027.1): the sweep with which the flange's surface, which starts along the tube's end, has the Draft Angle to
        the pull vector. G1 Tangent and G2 Curvature take the sweep of a circular tube of the Center radius (G1 Tangent: not recorded).
        more: how often the tube's end line is improved."""
        p, t, n, sd = frame(s)
        th = sweep_at(t, n, sd)
        if not more:
            return th
        h = 2e-3 * Lc
        arc = sec if kind == "G1_CIRCULAR" else Section(sc, "G1_CIRCULAR", opts.get("center_radius", 5.0), 0.0, 0.5)
        ends = []
        for x in (max(s - h, 0.0), min(s + h, Lc)):
            q, _t, up, away = frame(x)
            ends.append(arc.cvs(q, -away, up * upsign, tube_sweep(x, more - 1))[-1])
        run_ = ends[1] - ends[0]
        z = pull_vec / np.linalg.norm(pull_vec)

        def tilt(a):
            m = np.cross(run_, math.sin(a) * upsign * n - math.cos(a) * sd)
            return math.asin(max(-1.0, min(1.0, float(m @ z) / max(float(np.linalg.norm(m)), 1e-300))))
        a0, a1 = th, th + 1e-3
        f0, f1 = tilt(a0), tilt(a1)
        want = part_draft if f1 < f0 else -part_draft
        for _ in range(20):
            if abs(f1 - f0) < 1e-300 or abs(f1 - want) < 1e-12:
                break
            a0, a1, f0 = a1, a1 - (f1 - want) * (a1 - a0) / (f1 - f0), f1
            f1 = tilt(a1)
        return a1 if abs(a1 - th) < 0.5 else th     # (else the pull runs along the curve)

    def rolled_section(s):
        """Alias 2027.1's station (alias_check/FILLET_FLANGE_2027.md): a ball between the surface and the wall, the wall being the
        surface of its lines through the curve; the section stands in the plane of the ball's two contacts, the ball as large as the section
        needs to touch the wall. Shift Method: the contact then moves in that plane along the surface until the end of the fillet or of the
        flange is over the curve, unless the section would cross the wall there. (contact, tau, nu, sweep, CVs); None: no such ball."""
        nonlocal real
        h_ = min(1e-3 * Lc, 0.05 * d90)
        (p, _t, g, sd), (p0, _t0, g0, _s0), (p1, _t1, g1, _s1) = (generator(x) for x in ((s, s - h_, s + h_) if round_ else (s, max(s - h_, 0.0), min(s + h_, Lc))))
        up = upsign * site.foot(p, own=True)[1]

        def secant(f, a0, a1, stop):
            r0, r1 = f(a0), f(a1)
            for _ in range(40):
                if abs(r1[0] - r0[0]) < 1e-300 or abs(r1[0]) < stop:
                    break
                a0, a1, r0 = a1, a1 - r1[0] * (a1 - a0) / (r1[0] - r0[0]), r1
                r1 = f(a1)
            return r1

        def side_of(nc):
            return nc if float(nc @ up) >= 0.0 else -nc

        def foot_of(q, nu, c):
            nonlocal real                       # (whether the contact is a foot)
            real = float(np.linalg.norm(np.cross(q - c, nu))) <= 1e-3 * d90

        def turned(nu, plane, m):
            tau = np.cross(nu, plane)
            tau = tau / np.linalg.norm(tau)
            return -tau if float(tau @ m) > 0.0 else tau

        def swept(tau, nu):
            if pull_vec is None:
                return theta
            x, y = float(pull_vec @ tau), float(pull_vec @ nu)
            if math.hypot(x, y) <= 1e-9:
                return theta
            return min(max(math.atan2(abs(y), x if y >= 0.0 else -x) - part_draft, 1e-3), math.pi - 1e-3)

        def ball(r):
            def f(h):
                m = np.cross(g, (p1 + h * g1) - (p0 + h * g0))
                m = m / np.linalg.norm(m)
                if float(m @ sd) < 0.0:
                    m = -m
                C = p + h * g + r * m
                c, nc = site.foot(C)
                nu = side_of(nc)
                return float((C - c) @ nu) - r, c, nu, m, C
            off, c, nu, m, C = secant(f, r, r * 1.01, eps)
            foot_of(C, nu, c)
            plane = np.cross(nu, m)
            plane = plane / np.linalg.norm(plane)
            return off, c, nu, m, C, plane, turned(nu, plane, m)

        def touching(r):
            off, c, nu, m, C, plane, tau = ball(r)
            low = -_bez_max(section(c, tau, nu, 0.5 * math.pi), lambda q: -float((q - C) @ m)) + r
            return low, off, c, nu, m, plane, tau
        if kind == "G1_CIRCULAR":
            off, c, nu, m, _C, plane, tau = ball(d90)
        else:
            low, off, c, nu, m, plane, tau = secant(touching, d90, d90 * 1.01, 1e-7 * d90)
            if abs(low) > 1e-3 * d90:
                return None
        if abs(off) > 1e-3 * d90:
            return None
        th = swept(tau, nu)
        if shift == "OFF":
            return c, tau, nu, th, section(c, tau, nu, th)
        c0, tau0, was = c, tau, real

        def moved(x):
            """The contact x nearer to the wall in the plane, and how far the end then is from the wall."""
            q = c0 + x * tau0
            for _ in range(20):
                c, nc = site.foot(q)
                a, b = float((c - c0) @ plane), float((c - c0) @ tau0) - x
                q = q - a * plane - b * tau0
                if abs(a) + abs(b) < eps:
                    break
            nu = side_of(nc)
            foot_of(q, nu, c)
            tau = turned(nu, plane, m)
            th = swept(tau, nu)
            cv = section(c, tau, nu, th)
            e = cv[-1]
            if shift != "FILLET":
                e = e + L * (math.cos(th) * tau + math.sin(th) * nu)
            p, _t, g, sd = generator(along(s, c))
            w = np.cross(np.cross(nu, tau), g)
            w = w / np.linalg.norm(w)
            w = w if float(w @ sd) > 0.0 else -w
            return float((e - p) @ w), c, tau, nu, th, cv, p, w
        far, c, tau, nu, th, cv, p, w = secant(moved, 0.0, 0.01 * d90, eps)
        if abs(far) > 1e-3 * d90:
            return None
        if -_bez_max(cv, lambda q: -float((q - p) @ w)) < -1e-4 * d90:      # it would cross the wall: Off
            real = was
            nu = side_of(site.foot(c0)[1])
            th = swept(tau0, nu)
            return c0, tau0, nu, th, section(c0, tau0, nu, th)
        return c, tau, nu, th, cv

    def station(s):
        if variable:
            vary(s)
        p, t, n, sd = frame(s)
        if tube:
            up = n * upsign
            tau = -sd
            th = tube_sweep(s, 2) if opts.get("ball") and pull_vec is not None else sweep_at(t, n, sd)
            cv = section(p, tau, up, th)
            e = cv[-1]
            d2 = math.cos(th) * tau + math.sin(th) * up
            uv0, _dS = site.onto(p, own=True)
            return sec.out(cv, p, tau, up, th, dv), (e, e + d2 * L), uv0, p, True
        r = rolled_section(s) if opts.get("ball") else None
        if r is not None:
            c, tau, nu, th, cv = r
            d2 = math.cos(th) * tau + math.sin(th) * nu
            uv0, dS = site.onto(c)
            return sec.out(cv, c, tau, nu, th, dv), (cv[-1], cv[-1] + d2 * L), uv0, c, dS < 1e-6 * (1.0 + Lc) and (real or not opts.get("foot"))
        alpha, m = wall(t, n, sd)
        th = sweep_at(t, n, sd)
        dl = delta if (draft_vec is None and th == theta) else shift_delta(alpha, th)
        s0, s1 = d90, d90 * 1.01 + eps
        f0, f1 = touch(p, t, n, sd, s0, m), touch(p, t, n, sd, s1, m)
        for _ in range(40):                    # secant: the section touching the wall
            if abs(f1 - f0) < 1e-300:
                break
            s0, s1, f0 = s1, s1 - f1 * (s1 - s0) / (f1 - f0), f1
            f1 = touch(p, t, n, sd, s1, m)
            if abs(f1) < eps:
                break
        c, tau, nu, cv = profile_at(p, t, n, sd, s1 + dl, th)
        e = cv[-1]
        d2 = math.cos(th) * tau + math.sin(th) * nu
        uv0, dS = site.onto(c)
        return sec.out(cv, c, tau, nu, th, dv), (e, e + d2 * L), uv0, c, dS < 1e-6 * (1.0 + Lc) and (real or not opts.get("foot"))

    def crossing(s_in, s_out):
        for _ in range(40):
            m = 0.5 * (s_in + s_out)
            if station(m)[4]:
                s_in = m
            else:
                s_out = m
        return s_in

    probe = np.linspace(0.0, Lc, 41)
    flags = [station(float(s))[4] if ends is None else True for s in probe]
    inside = [k for k, f in enumerate(flags) if f]
    if not inside:
        raise ValueError("the fillet's contact does not lie on the surface")
    k0, k1 = inside[0], inside[-1]
    sa = crossing(float(probe[k0]), float(probe[k0 - 1])) if k0 > 0 else 0.0
    sb = crossing(float(probe[k1]), float(probe[k1 + 1])) if k1 < len(probe) - 1 else Lc
    if ends is not None:
        sa, sb = ends[0] * Lc, ends[1] * Lc
    ends = [sa / Lc, sb / Lc]
    if opts.get("range"):                       # Modify range: Start .. End as fractions of the curve's length
        r0, r1 = sorted(min(max(float(opts.get(key, dflt)), 0.0), 1.0)
                        for key, dflt in (("range_start", 0.0), ("range_end", 1.0)))
        sa, sb = max(sa, r0 * Lc), min(sb, r1 * Lc)
        if sb - sa <= eps:
            raise ValueError("the range is empty")
    if run is not None:
        from .chainrun import bezier
        bands = [bezier(range(dv + 1))] + ([bezier([dv, dv + 1])] if L > 0.0 else [])

        def row(s):
            r = station(s)
            return np.vstack([r[0], r[1][1:]]) if L > 0.0 else r[0]
        ps = run.build(row, sa, sb, bands, 5.0 * tol, du, max_spans, opts.get("surface_type") == "SINGLE")
        out = {}
        for p in ps:
            k = None if p.member is None else p.member.idx
            out[k, "fillet"] = p.surface(range(dv + 1), dv)
            if L > 0.0:
                out[k, "flange"] = p.surface([dv, dv + 1], 1)
        return {"pieces": out, "lines": [] if tube else run.lines(lambda s: station(s)[2:], sa, sb, stations),
                "dev": max(p.dev for p in ps)}
    span = max(sb - sa, 1e-300)
    table = {}                                  # station parameter (0..1) -> row

    def rows_at(ps):
        for q in ps:
            q = round(float(q), 12)
            if q not in table:
                table[q] = station(sa + q * span)

    rows_at(np.linspace(0.0, 1.0, stations))
    xs = np.linspace(0.0, 1.0, 11)
    # a curve that runs back into its start without a corner (chainrun's angle): the surfaces do as well. A smaller kink of the
    # curve there turns its first and last section against each other: both are moved onto their middle, the others less and less
    d0, d1 = (site.at(s) for s in (0.0, Lc))
    turn = float(np.dot(d0[1], d1[1])) / max(float(np.linalg.norm(d0[1]) * np.linalg.norm(d1[1])), 1e-300)
    closed = (not variable and span >= Lc * (1.0 - 1e-9) and float(np.linalg.norm(np.subtract(d0[0], d1[0]))) <= 1e-6 * Lc
              and turn >= math.cos(math.radians(ANGLE)))
    move = None
    if closed:
        a, b = ([np.asarray(x, dtype=np.float64) for x in table[q][:2]] for q in (0.0, 1.0))
        move = [0.5 * (y - x) for x, y in zip(a, b)]

    def tracks():
        ps = sorted(table)
        rows = [table[q] for q in ps]
        out = [np.array([r[i] for r in rows], dtype=np.float64) for i in (0, 1)]
        if closed:
            x = np.array(ps)
            w = (1.0 - 2.0 * x * x * (3.0 - 2.0 * x))[:, None, None]             # 1 at the start, -1 at the end
            out = [T + w * m for T, m in zip(out, move)]
            for T in out:
                T[-1] = T[0]
        return np.array(ps), *out, rows

    def fit(inner):
        bounds = [0.0] + list(inner) + [1.0]
        for b0, b1 in zip(bounds[:-1], bounds[1:]):   # enough stations in every span
            rows_at(np.linspace(b0, b1, du + 4))
        params, fil, fl, _rows = tracks()
        knots, C = _fit_tracks(params, fil, inner, du, closed)
        A = _basis(knots, du, params)
        got = np.einsum('ij,jkl->ikl', A, C)
        exact = np.array([[_bezier(cv, x) for x in xs] for cv in fil])
        pts = np.array([[_bezier(cv, x) for x in xs] for cv in got])
        dev = np.max(np.linalg.norm(pts - exact, axis=2), axis=1)
        G = None
        if has_flange:
            _k, G = _fit_tracks(params, fl, inner, du, closed)
            dev = np.maximum(dev, np.max(np.linalg.norm(np.einsum('ij,jkl->ikl', A, G) - fl, axis=2), axis=1))
        idx = np.clip(np.searchsorted(bounds, params, side="right") - 1, 0, len(bounds) - 2)
        errs = [float(dev[idx == i].max()) if np.any(idx == i) else 0.0 for i in range(len(bounds) - 1)]
        return knots, C, G, errs

    # Alias' split tolerance is not known: 5 x the position tolerance reproduces its 2 spans (degree 5) and
    # 4 spans (degree 4) on alias_check's doubly curved test, not its 6 (degree 3), 1 (degree 6) or 12 (degree 2)
    inner, log = halving_spans(lambda inn: fit(inn)[3], 5.0 * tol, max_spans)
    knots, C, G, errs = fit(inner)
    rows = tracks()[3]
    spans = len(inner) + 1
    nu_ = spans + du
    F = (du, dv, list(knots), [0.0] * (dv + 1) + [1.0] * (dv + 1), nu_, dv + 1,
         [tuple(map(float, q)) for row in C for q in row], None)
    Fl = None if G is None else (du, 1, list(knots), [0.0, 0.0, 1.0, 1.0], nu_, 2,
                                 [tuple(map(float, q)) for row in G for q in row], None)
    line, pts = [r[2] for r in rows], [tuple(map(float, r[3])) for r in rows]
    if closed:                                  # (the contact line closes too)
        uv, _d = site.onto(0.5 * (np.asarray(pts[0]) + pts[-1]))
        if max(math.dist(uv, line[0]), math.dist(uv, line[-1])) <= max(math.dist(line[0], line[1]), math.dist(line[-1], line[-2])):
            line[0] = line[-1] = uv
            pts[0] = pts[-1] = tuple(map(float, site.point(uv)))
    return {"fillet": F, "flange": Fl, "contact_uv": line, "contact_pts": pts, "spans": spans,
            "dev": max(errs), "split_log": log, "gaps": len(inside) < k1 - k0 + 1, "ends": ends}


def tube_flange(sc, S, crv, radius, sweep, length, flange, flip, side, tol, explicit=None, extra=None):
    """Tube Flange as Alias 2027.1 (alias_check/TUBE_FLANGE_2027.md): at every station across the curve Alias'
    degree-5 arc of `radius` starts on the curve along n x t (`side` -1: t x n), turns toward the surface normal
    (`flip`: against it) over `sweep` degrees, then the flange runs straight for `length`. Returns the
    fillet_flange result (its "fillet" is the tube). explicit: Explicit Control as Fillet Flange's ({"explicit": True,
    "u_degree", "v_degree", "max_spans"}; Alias 2027.1 gives the same breaks and cubic section)."""
    return fillet_flange(sc, S, crv, {"continuity": "G1_CIRCULAR", "radius": radius, "sweep": sweep, "length": length,
                                      "flange": flange, "tube": True, "fillet_flip": side < 0, "wall_flip": flip,
                                      **(explicit or {}), **(extra or {})}, tol)


def _tol():
    sc_ = bpy.context.scene
    return max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9)


def opts_of(spec):
    return {k: spec[k] for k in ("continuity", "radius", "center_radius", "form", "sweep", "length", "flange", "shift",
                                 "fillet_flip", "wall_flip", "explicit", "u_degree", "v_degree", "max_spans",
                                 "wall_type", "wall_angle", "draft_angle", "draft_vector", "flange_type",
                                 "parting_angle", "pull_vector", "range", "range_start", "range_end",
                                 "draft_dir", "pull_dir", "variable", "end_value", "foot", "tip", "ball")
            if k in spec}


def run_build(sc, run, spec, _more, _loops):
    """A chain's Fillet Flange or Tube Flange (chainrun.result)."""
    if spec["tool"] == "TFLANGE":
        o = {"continuity": "G1_CIRCULAR", "radius": spec["radius"], "sweep": spec["sweep"], "length": spec["length"],
             "flange": spec["length"] > 0, "tube": True, "fillet_flip": spec["tube_side"] < 0, "wall_flip": spec.get("flip", False),
             **(spec.get("explicit") or {}), **{k: v for k, v in opts_of(spec).items()
                                                if k.startswith(("flange_type", "parting", "pull", "range", "continuity", "center_radius", "form", "ball"))}}
    else:
        o = opts_of(spec)
    r = fillet_flange(sc, None, None, {**o, "surface_type": spec.get("surface_type")}, _tol(), run=run)
    if spec["tool"] == "TFLANGE":
        r["pieces"] = {(k, "tube" if p == "fillet" else p): S for (k, p), S in r["pieces"].items()}
    return {**r, "cuts": {}}


def compute_build(sc, curves, surfs, spec):
    """sc_build FILLETFLANGE: the fillet or the flange (spec "piece") from the curve (or "edge") and its surface."""
    r = _on_edge(sc, spec, surfs[0]) if "edge" in spec else fillet_flange(sc, surfs[0], curves[0], opts_of(spec), _tol())
    S = r[spec["piece"]]
    if S is None:
        raise ValueError("the flange is off")
    if "edge" in spec:                          # (the contact line follows: surftools.contact_pieces)
        return S, OFF_PART if r["gaps"] else "", None, {spec["surfaces"][0]: r["contact_uv"]}
    return S, ""


OFF_PART = "part of the contact lies where the surface is trimmed away"


def _on_edge(sc, spec, S):
    """fillet_flange along the picked edge of the history `spec`; S: its surface. The edge itself is written down as well
    ("edge_line": its (u, v), where the contact lies on the surface): when the surface is trimmed along this fillet's own contact line,
    as one does after building it, the edge is gone, but the fillet stays where it was ("held": with these trims)."""
    from .trimedge import lies_along, rolled, rolled_again
    name, tol, line = spec["surfaces"][0], _tol(), spec.get("edge_line")
    ob = bpy.data.objects[name]
    now = zlib.crc32(str(ob.get("sc_trim", "")).encode())
    if line and "sc_trim" in ob:
        crv = rolled_again(name, line["uv"])
        P = [sc.curve_eval(crv, float(t), 0)[0] for t in np.linspace(crv[1][crv[0]], crv[1][-crv[0] - 1], 1001)]
        if line.get("held") == now or not lies_along(name, P, 5.0 * tol):
            r = fillet_flange(sc, S, crv, opts_of(spec), tol, ends=line["ends"])
            if line.get("held") == now or lies_along(name, r["contact_pts"], 5.0 * tol):
                spec["edge_line"] = {**line, "held": now}
                return r
    crv, loops, uv = rolled(name, spec["edge"])
    r = fillet_flange(sc, S, crv, opts_of(spec), tol, loops=loops)
    spec["edge_line"] = {"uv": [[round(float(x), 9) for x in q] for q in uv], "ends": r["ends"]}
    return r


VARIABLE_ITEMS = [("OFF", "Off", "The same section along the curve"),
                  ("RADIUS", "Radius", "From Radius at the curve's start to End Radius at its end (G1 Circular)"),
                  ("ANGLE", "Flange Angle", "From the flange's angle at the curve's start to End Angle at its end"),
                  ("LENGTH", "Flange Length", "From the flange length at the curve's start to End Length at its end")]


def variable_opts(op):
    """Tube Flange's and Fillet Flange's Variable (Alias' help: the Flange Length, the Flange Angle or the Radius, one of the three)
    for the history ({}: off)."""
    if op.variable == "OFF" or op.variable == "LENGTH" and not op.flange:
        return {}
    return {"variable": op.variable, "end_value": getattr(op, "end_" + op.variable.lower())}


class SURFCORE_OT_fillet_flange(bpy.types.Operator):
    """Fillet Flange (Alias): a fillet leaving the surface at a curve on surface, turning over the sweep angle, then
    a straight flange; pick the curve(s) on surface or surface edges (Pick > Edge)"""
    bl_idname = "surfcore.fillet_flange"
    bl_label = "Fillet Flange"
    bl_options = {'REGISTER', 'UNDO'}
    wall_type: EnumProperty(name="Type", items=[
        ("NORMAL", "Normal", "The wall runs along the surface normal through the curve, tilted by Angle"),
        ("DRAFT", "Draft", "The wall runs along the Draft Vector through the curve, tilted by Draft Angle")],
        default="NORMAL")
    wall_angle: FloatProperty(name="Angle", default=0.0, min=-89.0, max=89.0,
                              description="Tilt of the wall away from the fillet (degrees; Alias: 0)")
    draft_angle: FloatProperty(name="Draft Angle", default=0.0, min=-89.0, max=89.0,
                               description="Tilt of the wall from the draft vector, away from the fillet (degrees)")
    draft_vector: EnumProperty(name="Draft Vector", items=VECTOR_ITEMS, default="Z")
    picked_vector: bpy.props.StringProperty(name="Picked Vector",
                                            description="Draft / Pull Vector Picked: the name of a construction vector")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    wall_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # (the ball between surface and wall; "": before v0.485)
    META_KEEP = ("wall_rule",)
    shift: EnumProperty(name="Shift Method", items=[
        ("OFF", "Off", "The fillet where a 90-degree one would touch the wall along the normal through the curve"),
        ("FILLET", "Fillet Only", "The fillet's end over the curve"),
        ("FLANGE_FILLET", "Flange+Fillet", "The flange's end over the curve (as Alias)")], default="FLANGE_FILLET")
    wall_flip: BoolProperty(name="Wall Flip", default=False, description="The profile turns against the surface normal")
    continuity: EnumProperty(name="Continuity", items=[
        ("G1_CIRCULAR", "G1 Circular", "A circular arc of the radius (as Alias)"),
        ("G1_TANGENT", "G1 Tangent", "Alias' G1 Tangent section (Center radius, Form factor)"),
        ("G2_CURVATURE", "G2 Curvature", "Alias' G2 Curvature section (Center radius, Form factor)")],
        default="G1_CIRCULAR")
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH', description="Alias: 10 mm")
    center_radius: FloatProperty(name="Center radius", default=0.005, min=1e-6, unit='LENGTH',
                                 description="Radius of curvature in the middle of the section (Alias: 5 mm)")
    form: FloatProperty(name="Form factor", default=0.5, min=0.1, max=2.0)
    fillet_flip: BoolProperty(name="Fillet Flip", default=False, description="The other side of the curve")
    flange_type: EnumProperty(name="Type", items=[
        ("SWEEP", "Sweep angle", "The flange leaves the surface at the Sweep Angle"),
        ("PARTING", "Parting line", "The flange runs along the pull vector tilted by the Draft Angle")],
        default="SWEEP")
    parting_angle: FloatProperty(name="Draft Angle", default=0.0, min=-89.0, max=89.0,
                                 description="Parting line: tilt of the flange from the pull vector toward the wall "
                                             "(degrees)")
    pull_vector: EnumProperty(name="Pull Vector", items=VECTOR_ITEMS, default="Z",
                              description="Parting line pull direction (Alias without a picked vector: Z)")
    sweep: FloatProperty(name="Sweep Angle", default=90.0, min=1.0, max=179.0)
    flange: BoolProperty(name="Create Flange", default=True)
    length: FloatProperty(name="Length", default=0.01, min=0.0, unit='LENGTH', description="Alias: 10 mm")
    explicit: BoolProperty(name="Explicit Control", default=False,
                           description="Choose the degrees along and across and the most spans along (Alias option)")
    modify_range: BoolProperty(name="Modify range", default=False,
                               description="Build along only part of the curve (Alias' Range)")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, description="Fraction of the curve's length")
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Fraction of the curve's length")
    variable: EnumProperty(name="Variable", default="OFF", items=VARIABLE_ITEMS)
    end_radius: FloatProperty(name="End Radius", default=0.01, min=1e-6, unit='LENGTH', description="Variable: the radius at the curve's end")
    end_angle: FloatProperty(name="End Angle", default=90.0, min=-89.0, max=179.0,
                             description="Variable: the Sweep Angle (Parting line: the Draft Angle) at the curve's end")
    end_length: FloatProperty(name="End Length", default=0.01, min=0.0, unit='LENGTH', description="Variable: the flange length at the curve's end")
    u_degree: IntProperty(name="(Length) U Degree", default=5, min=1, max=9, description="Degree along the curve")
    v_degree: IntProperty(name="(Section) V Degree", default=5, min=3, max=6,
                          description="Degree of the sections (Alias: 3 to 6)")
    max_spans: IntProperty(name="Max. Spans", default=100, min=1, max=1000,
                           description="Most spans along: spans are halved until within tolerance or this many")
    __annotations__.update(chain_props())       # Chain Select, Surface Type

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        col.label(text="Wall")
        col.prop(self, "wall_type")
        if self.wall_type == "DRAFT":
            col.prop(self, "draft_angle")
            col.row().prop(self, "draft_vector", expand=True)
            if self.draft_vector == "PICKED":
                col.prop_search(self, "picked_vector", context.scene, "objects")
        else:
            col.prop(self, "wall_angle")
        col.prop(self, "shift")
        col.prop(self, "wall_flip", text="Flip")
        col.label(text="Fillet")
        col.prop(self, "continuity")
        if self.continuity == "G1_CIRCULAR":
            col.prop(self, "radius")
        else:
            col.prop(self, "center_radius")
            col.prop(self, "form")
        col.prop(self, "fillet_flip", text="Flip")
        col.label(text="Flange")
        col.prop(self, "flange_type")
        if self.flange_type == "PARTING":
            col.prop(self, "parting_angle")
            col.row().prop(self, "pull_vector", expand=True)
            if self.pull_vector == "PICKED":
                col.prop_search(self, "picked_vector", context.scene, "objects")
        else:
            col.prop(self, "sweep")
        col.prop(self, "flange")
        if self.flange:
            col.prop(self, "length")
        col.prop(self, "variable")
        if self.variable != "OFF":
            col.prop(self, "end_" + self.variable.lower())
        col.prop(self, "modify_range")
        if self.modify_range:
            col.prop(self, "range_start")
            col.prop(self, "range_end")
        col.prop(self, "explicit")
        if self.explicit:
            col.prop(self, "u_degree")
            col.prop(self, "v_degree")
            col.prop(self, "max_spans")
        draw_props(col, self)

    def _chain(self, context, run, opts):
        """The surfaces along a run of curves and the contact lines on its surfaces (the objects)."""
        from .chainrun import base_spec, keeps_right, make, members, result
        from . import sc
        from .surfedit import _make_cos
        spec = base_spec(TOOL, run, surface_type=self.surface_type, chain_select=True, **opts)
        if "inputs" in spec and not keeps_right(spec):          # (surface edges: into the surface, as one edge)
            spec["fillet_flip"] = not spec["fillet_flip"]
        ks = members(spec, result(sc, spec))
        made, res = make(context, spec, [(k, "piece", p, n) for k in ks for p, n in (("fillet", "Fillet_srf"), ("flange", "Flange_srf"))],
                         self.bl_label)
        for j, uv, pts in res["lines"]:
            so = bpy.data.objects[spec["surfaces"][j]]
            made.append(_make_cos(context, f"{so.name} contact", [tuple(map(float, p)) for p in pts], uv, so))
        return made

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .history import family
        from .surfedit import COS_KEY, _make_cos, seam_pieces, sworld
        from .surftools import BUILD_KEY, curve_world
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        from .trimedge import picked_with
        edges, _left = picked_with(context, curves)
        if not curves and not edges:
            self.report({'INFO'}, "Fillet Flange: pick a curve on a surface, or a surface edge (Pick > Edge)")
            return {'CANCELLED'}
        opts = {"continuity": self.continuity, "radius": self.radius, "center_radius": self.center_radius,
                "form": self.form, "sweep": self.sweep, "length": self.length, "flange": self.flange,
                "shift": self.shift, "fillet_flip": self.fillet_flip, "wall_flip": self.wall_flip,
                "wall_type": self.wall_type, "wall_angle": self.wall_angle, "draft_angle": self.draft_angle,
                "draft_vector": self.draft_vector, "flange_type": self.flange_type,
                "parting_angle": self.parting_angle, "pull_vector": self.pull_vector, "foot": True, "tip": True, **variable_opts(self)}
        if self.wall_rule:
            opts["ball"] = True
        try:
            for key, choice, used in (("draft_dir", self.draft_vector, self.wall_type == "DRAFT"),
                                      ("pull_dir", self.pull_vector, self.flange_type == "PARTING")):
                v = resolve_vector(self, context, choice) if used else None
                if v is not None:
                    opts[key] = v
        except ValueError as e:
            self.report({'WARNING'}, f"Fillet Flange: {e}")
            return {'CANCELLED'}
        if self.modify_range:
            opts.update(range=True, range_start=self.range_start, range_end=self.range_end)
        if self.explicit:
            opts.update(explicit=True, u_degree=self.u_degree, v_degree=self.v_degree, max_spans=self.max_spans)
        made, notes = [], []
        if self.chain_select:
            from .chainrun import edge_runs, picked_runs
            runs, curves = picked_runs(context, curves, surfs, True)
            more = [r for r in edge_runs(context, edges) if len(r) > 1]
            runs, edges = runs + more, [e for e in edges if not any(e == x for r in more for x, _s in r)]
            for run in runs:
                try:
                    made += self._chain(context, run, opts)
                except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                    notes.append(f"{run[0][1].name} ...: {e}")
        for crv in curves:
            so = None
            if COS_KEY in crv:
                so = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", ""))
            if so is None and surfs:
                so = surfs[0]
            if so is None:
                notes.append(f"{crv.name}: not a curve on surface (pick its surface too)")
                continue
            try:
                r = fillet_flange(sc, sworld(so), curve_world(crv), opts, _tol())
            except (ValueError, ZeroDivisionError, FloatingPointError) as e:
                notes.append(f"{crv.name}: {e}")
                continue
            for piece, name in (("fillet", "Fillet_srf"), ("flange", "Flange_srf")):
                if r[piece] is None:
                    continue
                ob = create_cage(name, r[piece], list(so.users_collection))
                rebuild_display(ob)
                ob[BUILD_KEY] = json.dumps({"tool": TOOL, "curves": [crv.name], "surfaces": [so.name], "piece": piece,
                                            **opts})
                made.append(ob)
            # as Alias: the fillet's contact line stays on the surface as a curve on surface
            made.append(_make_cos(context, f"{so.name} contact", r["contact_pts"], r["contact_uv"], so))
        for name, e in edges:                   # surface edges, also trim edges; here the contact line follows
            so = bpy.data.objects[name]
            spec = {"tool": TOOL, "curves": [], "surfaces": [name], "edge": e, **opts}
            if getattr(self, "sc_reopen", ""):  # Query Edit: the edge may be trimmed away along the fillet's contact line
                old = [json.loads(o[BUILD_KEY]) for o in family(bpy.data.objects[json.loads(self.sc_reopen)["ob"]]) if BUILD_KEY in o]
                spec.update({"edge_line": s["edge_line"] for s in old if "edge_line" in s and s["surfaces"] == [name] and s["edge"] == e})
            try:
                r = _on_edge(sc, spec, sworld(so))
            except (ValueError, ZeroDivisionError, FloatingPointError) as err:
                notes.append(f"{name}: {err}")
                continue
            first = len(made)
            for piece, label in (("fillet", "Fillet_srf"), ("flange", "Flange_srf")):
                if r[piece] is not None:
                    ob = create_cage(label, r[piece], list(so.users_collection))
                    rebuild_display(ob)
                    ob[BUILD_KEY] = json.dumps({**spec, "piece": piece})
                    made.append(ob)
            for i, (pts, uv) in enumerate(seam_pieces(sworld(so), r["contact_pts"], r["contact_uv"])):
                made.append(_make_cos(context, f"{name} contact", pts, uv, so))
                made[-1][BUILD_KEY] = json.dumps({"tool": "FILLETCOS", "curves": [], "surfaces": [made[first].name, name], "piece": name,
                                                  "part": i, "edge": e})
            if r["gaps"]:
                notes.append(OFF_PART)
        if not made:
            self.report({'WARNING'}, "Fillet Flange: " + ("; ".join(notes) or "nothing built"))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Fillet Flange: {len(made)} object(s)" + (f" ({'; '.join(notes)})" if notes else ""))
        filletcheck.warn(self, [o for o in made if is_surface(o)])
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_fillet_flange,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
