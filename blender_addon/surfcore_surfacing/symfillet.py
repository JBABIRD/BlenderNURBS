# SPDX-License-Identifier: GPL-3.0-or-later
"""Symmetric Fillet as Alias 2027 builds it (Surfaces > Multi-Surface Fillet > Symmetric Fillet):
"a blend defined by one edge (tangent line) on a surface set. A tangent or curvature fillet surface is
built to match to a second surface set, and optionally the input surfaces are trimmed."

Here: the tangent line is a curve on the first surface (or one of its natural edges). At every station
of the line the fillet touches the first surface exactly there; the circle (ball) that is tangent to
the first surface at that point and to the second surface gives the contact on the second surface and
the corner of the two tangent lines, which lies at the same distance from both contacts (symmetric).
Section types (Alias' option defaults: G2 Curvature, Curvature Both sides, Form Factor 0.5, degree
5 x 5, trim automatic):
  G1 Circular  Alias' degree-5 circle (g1_circular_cvs; Form Factor shapes it too)
  G2 Curvature a degree 5 Bezier section, its second and third CVs on each tangent line (zero
               curvature at the ends: curvature continuous with flat surfaces; on curved surfaces only
               approximately); G3 Curvature degree 7, three CVs on each tangent line. The CV spacing
               is Alias' (section_cvs; compared CV by CV in Alias, alias_check/SYMMETRIC_FILLET_2027.md).
Curvature (Alias: Both sides / Side 1 / Side 2; measured in Alias 2026-12-05): on each matched side the G2
section takes the surface's normal curvature at the contact: its third CV leaves the tangent line by
h = 5/4 kappa a^2 (a = the first arm), the second arm keeping its length (it turns about the second CV),
and the arms are solved again so that the arm across the corner keeps its share. Side 1 = the first
surface (the one with the tangent line), Side 2 = the second. Flat surfaces give the same section with
every choice. G3 sections are left as they were (not compared).
"""

import json

import bpy
import math

import numpy as np
from bpy.props import IntProperty, BoolProperty, EnumProperty, FloatProperty

from . import filletcheck
from .surftools import TRIM_TYPE_ITEMS
from .chainrun import chain_props, draw_props


def _closest(sc, S, p):
    u, v, d = sc.surface_closest(S, tuple(map(float, p)))
    q, n = sc.surface_eval(S, [(u, v)])
    return (u, v), np.array(q[0]), np.array(n[0]), d


def _ball(sc, B, pa, na, side, rmax, near=None):
    """(near: the closest point on several surfaces instead of B, as _closest.) Radius r and contact on B of the circle tangent to the first surface at pa (centre
    pa + side * r * na) and tangent to B. None when there is none within rmax."""
    near = near or (lambda c: _closest(sc, B, c))

    def g(r):
        return near(pa + side * r * na)[3] - r
    lo, hi = 0.0, None
    r = rmax / 64.0
    while r <= rmax:
        if g(r) < 0.0:
            hi = r
            break
        lo, r = r, r * 2.0
    if hi is None:
        return None
    for _ in range(60):
        m = 0.5 * (lo + hi)
        if g(m) > 0.0:
            lo = m
        else:
            hi = m
    r = 0.5 * (lo + hi)
    c = pa + side * r * na
    uvb, pb, _nb, _d = near(c)
    return r, c, pb, uvb


def _bezier(P, t):
    from math import comb
    n = len(P) - 1
    return sum(comb(n, i) * t ** i * (1 - t) ** (n - i) * P[i] for i in range(n + 1))


def normal_curvature(sc, S, uv, e):
    """Curvature vector of surface S at uv along the unit tangent direction e (normal curvature times the
    unit normal), from finite differences in the surface parameters."""
    ku, kv = S[2], S[3]
    lo_u, hi_u, lo_v, hi_v = ku[0], ku[-1], kv[0], kv[-1]
    du, dv = 1e-3 * (hi_u - lo_u), 1e-3 * (hi_v - lo_v)
    u = min(max(uv[0], lo_u + 2 * du), hi_u - 2 * du)
    v = min(max(uv[1], lo_v + 2 * dv), hi_v - 2 * dv)
    pts = [(u, v), (u + du, v), (u - du, v), (u, v + dv), (u, v - dv),
           (u + du, v + dv), (u + du, v - dv), (u - du, v + dv), (u - du, v - dv)]
    P = np.array(sc.surface_eval(S, pts)[0])
    Su, Sv = (P[1] - P[2]) / (2 * du), (P[3] - P[4]) / (2 * dv)
    Suu, Svv = (P[1] - 2 * P[0] + P[2]) / du ** 2, (P[3] - 2 * P[0] + P[4]) / dv ** 2
    Suv = (P[5] - P[6] - P[7] + P[8]) / (4 * du * dv)
    N = np.cross(Su, Sv)
    nn = np.linalg.norm(N)
    if nn < 1e-15:
        return np.zeros(3)
    N /= nn
    J = np.stack([Su, Sv], axis=1)
    w = np.linalg.lstsq(J, np.asarray(e, float), rcond=None)[0]
    t = J @ w
    tt = float(t @ t)
    if tt < 1e-30:
        return np.zeros(3)
    second = w[0] * w[0] * Suu + 2 * w[0] * w[1] * Suv + w[1] * w[1] * Svv
    return N * float(N @ second) / tt


def curvature_change(sc, S, uv, e):
    """(curvature vector, its change along the section's length) of S at uv, cut by the plane through its normal and the unit tangent e."""
    D = sc.surface_derivs(S, float(uv[0]), float(uv[1]), 3)
    q = lambda i, j: np.array(D[i][j], dtype=np.float64)
    J = np.stack([q(1, 0), q(0, 1)], axis=1)
    N = np.cross(J[:, 0], J[:, 1])
    nn = float(np.linalg.norm(N))
    if nn < 1e-15:
        return np.zeros(3), np.zeros(3)
    N /= nn
    a, b = np.linalg.lstsq(J, np.asarray(e, float), rcond=None)[0]
    second = a * a * q(2, 0) + 2 * a * b * q(1, 1) + b * b * q(0, 2)
    c, d = -np.linalg.lstsq(J, second, rcond=None)[0]           # (the plane's curve in uv bends so that it stays in the plane)
    third = a ** 3 * q(3, 0) + 3 * a * a * b * q(2, 1) + 3 * a * b * b * q(1, 2) + b ** 3 * q(0, 3) \
        + 3 * (a * c * q(2, 0) + (a * d + b * c) * q(1, 1) + b * d * q(0, 2))
    return N * float(N @ second), N * float(N @ third)


def section_cvs_n(pa, pb, ea, eb, form, deg, on_line):
    """Alias' G2 / G3 section of any degree (Explicit Control, Alias 2027.1, 2026-12-14): deg arms; the first and
    last on_line - 1 arms on the tangent lines (G2: 2, G3: 3 CVs on each line, the contact included), the arms
    between them turning by equal angles (exact against Alias at degree 5 and 7; at degree 6 Alias' inner turn is
    30.36 degrees where this gives 30: CVs 0.0075 mm off); arm lengths a * (1 + (form - 1) * min(k, deg - 1 - k) /
    floor((deg - 1) / 2)) (exact at 5, 6, 7), a closing the polygon from pa to pb."""
    pa, pb = np.asarray(pa, dtype=np.float64), np.asarray(pb, dtype=np.float64)
    u0, u1 = np.asarray(ea, dtype=np.float64), -np.asarray(eb, dtype=np.float64)
    T = float(np.arccos(np.clip(u0 @ u1, -1.0, 1.0)))
    w = u1 - u0 * float(u1 @ u0)
    nw = float(np.linalg.norm(w))
    w = w / nw if nw > 1e-12 else np.zeros(len(pa))
    k_line = on_line - 1
    inner = deg - 2 * k_line                   # arms between the tangent lines
    half = (deg - 1) // 2
    dirs, fac = [], []
    for k in range(deg):
        if k < k_line:
            ang = 0.0
        elif k >= deg - k_line:
            ang = T
        else:
            ang = T * (k - k_line + 1) / (inner + 1)
        dirs.append(math.cos(ang) * u0 + math.sin(ang) * w)
        fac.append(1.0 + (form - 1.0) * min(k, deg - 1 - k) / half)
    dirs, fac = np.array(dirs), np.array(fac)
    chord = pb - pa
    a = float(chord @ chord) / float((dirs * fac[:, None]).sum(axis=0) @ chord)
    return [pa] + list(pa + np.cumsum(dirs * (fac * a)[:, None], axis=0))


def degree_section(section, deg):
    """The section with Explicit Control's V Degree in its name where Alias has one of its own for it (Alias 2027.1, 2026-12-26); histories
    made before have the plain name: G1 Circular raised from degree 5, G2 Curvature of degree 6 by `section_cvs_n`."""
    return f"{section}:V{deg}" if deg in {"G1_CIRCULAR": (3, 4, 6), "G2_CURVATURE": (6,)}.get(section, ()) else section


def _least(section):
    """The lowest degree across."""
    return int(section.split(":V")[1]) if ":V" in section else 7 if section == "G3_CURVATURE" else 5


def _elevate(P, to):
    P = np.asarray(P, dtype=np.float64)
    while len(P) - 1 < to:
        n = len(P) - 1
        P = np.vstack([P[0]] + [i / (n + 1) * P[i - 1] + (1 - i / (n + 1)) * P[i] for i in range(1, n + 1)] + [P[-1]])
    return P


def section_points(pa, pb, c, r, section, form, n=11, ka=None, kb=None, deg=None):
    """Points of one fillet section (section_poly)."""
    P = section_poly(pa, pb, c, r, section, form, ka, kb, deg)
    return [_bezier(P, t) for t in np.linspace(0.0, 1.0, n)]


def section_poly(pa, pb, c, r, section, form, ka=None, kb=None, deg=None):
    """The CVs of one fillet section from pa (first surface) to pb (second surface). ka / kb: curvature
    vectors of the surfaces at the contacts along the section (Curvature Side 1 / Side 2), or None."""
    ra, rb = (pa - c) / r, (pb - c) / r
    mid = ra + rb
    nm = np.linalg.norm(mid)
    if nm < 1e-12:
        raise ValueError("the surfaces are parallel here: no fillet")
    mid /= nm
    half = 0.5 * np.arccos(np.clip(ra @ rb, -1.0, 1.0))
    if ":V" in section:                         # Explicit Control's degree as Alias builds it (`degree_section`)
        from . import sc
        K = c + mid * (r / np.cos(half))
        kind = section.replace("G1_CIRCULAR", "G1_TANGENT")         # (Symmetric Fillet's G1 Circular takes the Form Factor)
        return np.array([K + x * (pa - K) + y * (pb - K) for x, y in sc.fillet_section_shape(kind, form, float(np.pi - 2.0 * half))])
    if section == "G1_CIRCULAR":
        P = np.array(g1_circular_cvs(pa, pb, c, r, form))
        if deg is not None and deg > 5:
            P = _elevate(P, deg)
        return P
    K = c + mid * (r / np.cos(half))           # the corner of the two tangent lines
    d = r * np.tan(half)                       # contact distance from the corner (equal on both sides)
    ea, eb = (K - pa) / d, (K - pb) / d        # unit, from the contacts toward the corner
    if section == "G3_CURVATURE" and deg is not None and deg != 7:
        P = np.array(section_cvs_n(pa, pb, ea, eb, form, max(deg, 7), 4))
    elif section == "G3_CURVATURE":
        P = np.array(section_cvs(pa, pb, ea, eb, d, form, 3, ka, kb))
    elif deg is not None and deg != 5:
        P = np.array(section_cvs_n(pa, pb, ea, eb, form, deg, 3))
    else:
        P = np.array(section_cvs(pa, pb, ea, eb, d, form, 2, ka, kb))
    return P


# Alias' G1 Circular end arm a = r T / 5 * (1 + C2 T^2 + C4 T^4 + C6 T^6) (T: the turn angle); fitted through
# Alias 2027.1's results at T = 60, 90 and 120 degrees (alias_check/SYMMETRIC_FILLET_2027.md); C2 is 1/96.
_G1C_ARM = (0.010416799225545942, 8.66325395953304e-05, 1.4741257885198114e-06)


def g1_circular_cvs(pa, pb, c, r, form):
    """Alias' Symmetric Fillet G1 Circular section (Alias 2027.1, 2026-12-14): six CVs from pa to pb on the circle
    of centre c, radius r. At Form Factor 1 a degree-5 circle: curvature 1/r at both ends, the middle point on the
    circle, end arm r T / 5 times a factor fitted through Alias' results (_G1C_ARM; within 1e-6 mm at the three
    measured turns). Another Form Factor f keeps that control polygon's directions and scales its arms by 1,
    (1 + f) / 2, f, (1 + f) / 2, 1 (the G2 section's factors), the whole polygon scaled to close from pa to pb
    (exact against Alias at f 0.25, 0.5, 1.5)."""
    pa, pb, c = (np.asarray(x, dtype=np.float64) for x in (pa, pb, c))
    ra, rb = (pa - c) / r, (pb - c) / r
    T = float(np.arccos(np.clip(ra @ rb, -1.0, 1.0)))
    ey = -ra                                   # toward the centre
    ex = (pb - pa) - ey * float((pb - pa) @ ey)
    ex /= np.linalg.norm(ex)                   # the start tangent, toward pb
    a = r * T / 5.0 * (1.0 + sum(k * T ** (2 * i + 2) for i, k in enumerate(_G1C_ARM)))
    C = np.array([0.0, r])
    E = C + r * np.array([math.sin(T), -math.cos(T)])
    t1 = np.array([math.cos(T), math.sin(T)])
    n1 = (C - E) / r
    h = 1.25 * a * a / r

    def poly(b):
        return np.array([[0.0, 0.0], [a, 0.0], [a + b, h], E - (a + b) * t1 + h * n1, E - a * t1, E])

    def g(b):
        return float(np.linalg.norm(_bezier(poly(b), 0.5) - C)) - r
    lo, hi = 0.05 * a, 4.0 * a
    glo = g(lo)
    for _ in range(100):
        m = 0.5 * (lo + hi)
        gm = g(m)
        if (gm < 0.0) == (glo < 0.0):
            lo, glo = m, gm
        else:
            hi = m
    P = poly(0.5 * (lo + hi))
    if abs(form - 1.0) > 1e-12:
        arms = np.diff(P, axis=0)
        L = np.linalg.norm(arms, axis=1)
        U = arms / L[:, None]
        s = L * np.array([1.0, 0.5 * (1.0 + form), form, 0.5 * (1.0 + form), 1.0])
        chord = P[-1] - P[0]
        scale = float(chord @ chord) / float((U * s[:, None]).sum(axis=0) @ chord)
        P = np.vstack([P[0], P[0] + np.cumsum(U * (s * scale)[:, None], axis=0)])
    return [pa + ex * x + ey * y for x, y in P]


def _matched_g3(pa, pb, ea, eb, d, form, ka, kb):
    """`section_cvs` for G3 with matched curvature: 8 CVs."""
    fac = [1.0 + (form - 1.0) * i / 3 for i in range(4)]

    def leg(p, e, k, arm):
        if k is None:
            return [p + e * (arm * sum(fac[:i])) for i in (1, 2, 3)]
        h2 = 7.0 / 6.0 * arm * arm * k[0]
        x2 = arm + math.sqrt(max((fac[1] * arm) ** 2 - float(h2 @ h2), 0.0))
        v = 7.0 * arm                           # (speed at the contact; dk/ds = third / v^3 - 3 * second * x2nd / v^4)
        third = v ** 3 * k[1] + 3.0 * 42.0 * h2 * (42.0 * (x2 - 2.0 * arm)) / v
        h3 = third / 210.0 + 3.0 * h2
        x3 = x2 + math.sqrt(max((fac[2] * arm) ** 2 - float((h3 - h2) @ (h3 - h2)), 0.0))
        return [p + e * arm, p + e * x2 + h2, p + e * x3 + h3]

    def gap(arm):
        return float(np.linalg.norm(leg(pa, ea, ka, arm)[2] - leg(pb, eb, kb, arm)[2])) - fac[3] * arm
    a = d / (sum(fac[:3]) + fac[3] / float(np.linalg.norm(ea - eb)))
    lo, hi = 0.25 * a, a
    while gap(hi) > 0.0 and hi < 4.0 * d:
        hi *= 1.25
    while gap(lo) < 0.0 and lo > 1e-6 * d:
        lo *= 0.5
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if gap(mid) > 0.0 else (lo, mid)
    arm = 0.5 * (lo + hi)
    return [pa, *leg(pa, ea, ka, arm), *leg(pb, eb, kb, arm)[::-1], pb]


def section_cvs(pa, pb, ea, eb, d, form, m, ka=None, kb=None):
    """Alias' G2 / G3 section (read from its CVs, 2026-11-12): m CVs after each contact on its tangent
    line (m = 2 for degree 5, 3 for degree 7); the arms shrink linearly from the contact inward, from 1
    to form, the last one being the arm across the corner between the two innermost CVs:
    arm_i = a * (1 + (form - 1) * i / m), i = 0 .. m, and the legs fill the contact distance d.
    ka / kb (G2 only, Alias' Curvature Side 1 / Side 2, measured 2026-12-05): the surface's curvature
    vector at that contact along the section; the third CV then leaves the tangent line by
    h = 5/4 |k| a^2 toward the curvature, the second arm keeping its length, and a is solved so that the
    arm across the corner stays form * a. G3 (2026-12-27): ka / kb = (curvature vector, its change along the section) of
    `curvature_change`: the third CV h = 7/6 k a^2, the fourth so that the curvature changes as the surface's; the arms keep their lengths."""
    if m == 3 and (ka is not None or kb is not None):
        return _matched_g3(pa, pb, ea, eb, d, form, ka, kb)
    fac = [1.0 + (form - 1.0) * i / m for i in range(m + 1)]
    g = float(np.linalg.norm(ea - eb))         # across arm = g * the innermost CV's distance to the corner
    a = 1.0 / (sum(fac[:m]) + fac[m] / g)
    ka = None if ka is None or float(np.linalg.norm(ka)) * d < 1e-12 else np.asarray(ka, float)
    kb = None if kb is None or float(np.linalg.norm(kb)) * d < 1e-12 else np.asarray(kb, float)
    if m != 2 or (ka is None and kb is None):
        xs = np.cumsum([f * a for f in fac[:m]])
        return [pa] + [pa + ea * (x * d) for x in xs] + [pb + eb * (x * d) for x in reversed(xs)] + [pb]

    def legs(arm):
        out = []
        for p, e, k in ((pa, ea, ka), (pb, eb, kb)):
            p1 = p + e * arm
            if k is None:
                out.append((p1, p1 + e * (fac[1] * arm)))
                continue
            hv = 1.25 * arm * arm * k
            h = float(np.linalg.norm(hv))
            along = np.sqrt(max((fac[1] * arm) ** 2 - h * h, 0.0))
            out.append((p1, p1 + e * along + hv))
        return out

    def gap(arm):
        (_a1, a2), (_b1, b2) = legs(arm)
        return float(np.linalg.norm(a2 - b2)) - fac[2] * arm
    lo, hi = 0.25 * a * d, a * d
    while gap(hi) > 0.0 and hi < 4.0 * d:
        hi *= 1.25
    while gap(lo) < 0.0 and lo > 1e-6 * d:
        lo *= 0.5
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if gap(mid) > 0.0:
            lo = mid
        else:
            hi = mid
    (a1, a2), (b1, b2) = legs(0.5 * (lo + hi))
    return [pa, a1, a2, b2, b1, pb]


def _off_end(sc, B, c, pb, uv, most=1e-3):
    """Is the contact only the nearest point of B's border, the ball not tangent there (the fillet runs past B)?"""
    n = np.array(sc.surface_eval(B, [uv])[1][0])
    e = (pb - c) / max(float(np.linalg.norm(pb - c)), 1e-300)
    return float(np.linalg.norm(np.cross(e, n))) > most


def _grown(sc, B, length):
    """B carried on past its four edges (None when it cannot be)."""
    try:
        for e in ("U0", "U1", "V0", "V1"):
            B = sc.surface_extend(B, e, length, True)
    except ValueError:
        return None
    return B


NO_BALL = "no fillet from this line to the second surface (try Flip Fillet)"
BESIDE = "the fillet would run beside the second surface, not touching it (try Flip Fillet)"


def touching_part(ok, n=31):
    """The longest stretch (a, b) of 0 .. 1 where `ok(s)` holds, from `n` places and its ends found between them; None: nowhere."""
    s, best = np.linspace(0.0, 1.0, n), None
    good = [bool(ok(float(x))) for x in s]
    i = 0
    while i < n:
        j = i
        while j < n and good[j]:
            j += 1
        if j - i > 1 and (best is None or j - i > best[1] - best[0]):
            best = i, j
        i = j + 1
    if best is None:
        return None

    def end(a, b):                              # (a holds, b does not)
        for _ in range(30):
            m = 0.5 * (a + b)
            a, b = (m, b) if ok(m) else (a, m)
        return a
    i, j = best
    return end(s[i], s[i - 1]) if i else 0.0, end(s[j - 1], s[j]) if j < n else 1.0


def _short_note(a, b, length):
    """What is said of a fillet that ends where the ball leaves the second surface; `length` in scene units."""
    from .units import mm_per_unit
    mm = mm_per_unit() * length
    ends = [f"{x * mm:.3g} mm {w}" for x, w in ((a, "after its start"), (1.0 - b, "before its end")) if x * mm > 1e-3]
    return "the ball leaves the second surface along the line: the fillet runs from " + " to ".join(ends) if len(ends) == 2 else \
        "the ball leaves the second surface along the line: the fillet " + (("begins " if a > 1.0 - b else "ends ") + ends[0]) if ends else ""


def symmetric_fillet_line(sc, A, uv_line, B, section="G2_CURVATURE", form=0.5, flip=False, stations=31,
                          curvature="BOTH", rng=None, explicit=None, touch=False, notes=None, on=None, g3=False):
    """The fillet along the tangent line uv_line on surface A, matching B. curvature: BOTH / SIDE1 / SIDE2
    (Alias' Curvature: which surfaces' curvature the G2 section takes). rng: (start, end) fractions of the
    line's length (Alias' Flow Control > Modify range). explicit: (length degree, section degree, max spans)
    (Alias' Explicit Control; the section degree at least 5, G3 7; Curvature matching only at degree 5).
    touch (since 2026-12-27; histories without it keep their shape): where the line runs on past B, the fillet is built only along the part
    from which the ball touches B (else it stuck to B's border and the fillet folded there); `notes` gets a line about it. "B" (later on that
    day, as Alias 2027.1): the contact must lie on B itself, the fillet ends where it reaches B's border. on: the surface
    the ball rolls on instead (B carried on). g3 (since 2026-12-27): G3 Curvature too takes the surfaces' curvature, and its change.
    Returns (surface, contact uv polyline on B, uv polyline on A, (r min, r max))."""
    from .panelgap import _fit, _resample
    if rng is not None and (rng[0] > 0.0 or rng[1] < 1.0):
        uvl = np.asarray(uv_line, dtype=np.float64)
        Pl = np.array(sc.surface_eval(A, [tuple(map(float, q)) for q in uvl])[0])
        sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Pl, axis=0), axis=1))])
        t0, t1 = float(rng[0]) * sl[-1], float(rng[1]) * sl[-1]
        if t1 - t0 <= 1e-9 * sl[-1]:
            raise ValueError("the range is empty")
        ts = np.concatenate([[t0], sl[(sl > t0) & (sl < t1)], [t1]])
        uv_line = np.column_stack([np.interp(ts, sl, uvl[:, 0]), np.interp(ts, sl, uvl[:, 1])])
    du, dv_sec, max_su = (5, None, None) if explicit is None else (int(explicit[0]), int(explicit[1]), int(explicit[2]))
    if dv_sec is not None:
        dv_sec = max(dv_sec, _least(section))
    uvc, P = _resample(sc, A, uv_line, stations)
    N = np.array(sc.surface_eval(A, [tuple(map(float, p)) for p in uvc])[1])
    # Alias: the fillet lies on the side of A's normal (its blue arrow), Flip Fillet the other side;
    # seen 2026-11-12 with a floor whose normal points down: the fillet went below it, although the
    # wall's larger part was above
    side = -1.0 if flip else 1.0
    size = float(np.linalg.norm(np.array(B[6]).max(axis=0) - np.array(B[6]).min(axis=0))
                 + np.linalg.norm(np.array(A[6]).max(axis=0) - np.array(A[6]).min(axis=0)))
    rows, uvb, radii = [], [], []
    plain = dv_sec is None or dv_sec == 5
    match_a = section == "G2_CURVATURE" and curvature in ("BOTH", "SIDE1") and plain
    match_b = section == "G2_CURVATURE" and curvature in ("BOTH", "SIDE2") and plain
    bend = normal_curvature
    if g3 and section == "G3_CURVATURE" and dv_sec in (None, 7):
        match_a, match_b, bend = curvature in ("BOTH", "SIDE1"), curvature in ("BOTH", "SIDE2"), curvature_change
    def onto_b(q):                              # (a ball of B carried on: its contact's place on B)
        return None if q is None else (*q[:3], tuple(sc.surface_closest(B, tuple(map(float, q[2])))[:2]))
    balls = [_ball(sc, on or B, p, n, side, size) for p, n in zip(P, N)]
    leaves = any(q is None or _off_end(sc, on or B, q[1], q[2], q[3], 1e-2) for q in balls)
    if on is not None:
        balls = [onto_b(q) for q in balls]
    elif any(q is not None and _off_end(sc, B, q[1], q[2], q[3]) for q in balls):
        # the line ends so near B's edge that the last contacts lie past it: the ball rolls on B carried on (on B
        # itself it stopped at the edge, not tangent, and the fillet folded at its end)
        big = _grown(sc, B, max(q[0] for q in balls if q is not None))
        if big is not None:
            on = big
            grown = [_ball(sc, big, p, n, side, size) for p, n in zip(P, N)]
            if not any(q is None or _off_end(sc, big, q[1], q[2], q[3]) for q in grown):
                balls, leaves = [onto_b(q) for q in grown], False
    if touch and leaves:
        length = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])

        def touches(s):
            uv = tuple(float(np.interp(s * length[-1], length, uvc[:, i])) for i in (0, 1))
            p, n = (np.array(x[0]) for x in sc.surface_eval(A, [uv]))
            q = _ball(sc, on or B, p, n, side, size)
            return q is not None and not _off_end(sc, on or B, q[1], q[2], q[3])
        part = touching_part(touches, stations)
        if part is None:
            raise ValueError(NO_BALL)
        if part[1] - part[0] < 1.0 - 1e-9:
            if notes is not None:
                notes.append(_short_note(*part, length[-1]))
            return symmetric_fillet_line(sc, A, uvc, B, section, form, flip, stations, curvature, part, explicit, on=on, g3=g3)
    beside_b = lambda q: q is None or sc.surface_closest(B, tuple(map(float, q[2])))[2] > 1e-7 * size
    if touch == "B" and any(beside_b(q) for q in balls) and not all(beside_b(q) for q in balls):
        length = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])

        def on_itself(s):
            uv = tuple(float(np.interp(s * length[-1], length, uvc[:, i])) for i in (0, 1))
            p, n = (np.array(x[0]) for x in sc.surface_eval(A, [uv]))
            return not beside_b(_ball(sc, on or B, p, n, side, size))
        part = touching_part(on_itself, stations)
        if part is not None and part[1] - part[0] < 1.0 - 1e-9:
            if notes is not None:
                notes.append(_short_note(*part, length[-1]))
            return symmetric_fillet_line(sc, A, uvc, B, section, form, flip, stations, curvature, part, explicit, on=on, g3=g3)
    if (touch or on is not None) and all(sc.surface_closest(B, tuple(map(float, q[2])))[2] > 1e-6 * size for q in balls if q is not None):
        raise ValueError(BESIDE)                # (all of it on B carried on)
    for p, n, uva, res in zip(P, N, uvc, balls):
        if res is None:
            raise ValueError(NO_BALL)
        r, c, pb, ub = res
        ka = kb = None
        if match_a or match_b:
            ra, rb = (p - c) / r, (pb - c) / r
            mid = ra + rb
            nm = float(np.linalg.norm(mid))
            if nm > 1e-12:
                K = c + mid / nm * (r / np.cos(0.5 * np.arccos(np.clip(ra @ rb, -1.0, 1.0))))
                if match_a:
                    ka = bend(sc, A, tuple(map(float, uva)), (K - p) / np.linalg.norm(K - p))
                if match_b:
                    kb = bend(sc, B, tuple(map(float, ub)), (K - pb) / np.linalg.norm(K - pb))
        deg_v = dv_sec if dv_sec is not None else (7 if section == "G3_CURVATURE" else 5)
        rows.append(section_points(p, pb, c, r, section, form, max(11, 2 * deg_v + 1), ka, kb, dv_sec))
        uvb.append(ub)
        radii.append(r)
    tol = 1e-3 * min(radii)
    F, _dev = _fit(sc, rows, tol, dv_sec if dv_sec is not None else (7 if section == "G3_CURVATURE" else 5), 1,
                   du=du, max_su=max_su)
    return F, uvb, [tuple(map(float, x)) for x in uvc], (min(radii), max(radii))


def run_build(sc, run, spec, more, loops):
    """The fillet along a chain of tangent lines `run` (also over several surfaces) against the set `more` of second
    surfaces (chainrun.result): the ball rolls on the surface whose (trimmed) region is nearest."""
    from .chainrun import SurfaceSet, bezier
    B = SurfaceSet(sc, more, loops if len(more) > 1 else None)
    section, form, curvature = spec["section"], spec["form"], spec["curvature"]
    side = -1.0 if spec["flip"] else 1.0
    size = run.set.size + B.size + run.length
    du, dv, max_su = spec.get("explicit") or (5, None, 100)
    if dv is not None:
        dv = max(int(dv), _least(section))
    match = [section == "G2_CURVATURE" and dv in (None, 5) and curvature in ("BOTH", x) for x in ("SIDE1", "SIDE2")]
    bend = normal_curvature
    if spec.get("g3") and section == "G3_CURVATURE" and dv in (None, 7):
        match, bend = [curvature in ("BOTH", x) for x in ("SIDE1", "SIDE2")], curvature_change
    size = min(size, 4.0 * (run.set.size + B.size))

    def near(c):
        j = B.which(c)
        uv, p, n, d = _closest(sc, B.S[j], c)
        if not B.inside(j, *uv) and B.X[j] is not B.S[j]:       # past B's edges: on B carried on
            uv, p, n, d = _closest(sc, B.X[j], c)
        return (uv, j), p, n, d
    memo = {}

    def ball(s):
        m = run.member(s)
        key = (m.idx, s)
        if key not in memo:
            run.here = s
            p, n = run.foot(run.at(s)[0], own=True)
            q = _ball(sc, None, p, n, side, size, near)
            if q is None:
                raise ValueError(NO_BALL)
            memo[key] = (p, *q)
        return memo[key]

    def touches(s):
        try:
            _p, _r, c, pb, _uv = ball(s)
        except ValueError:
            return False
        e = (pb - c) / max(float(np.linalg.norm(pb - c)), 1e-300)
        if spec["touch"] == "B" and B.onto(pb, j=_uv[1])[1] > 1e-7 * size:      # (past B's border: Alias' fillet ends there)
            return False
        return float(np.linalg.norm(np.cross(e, near(c)[2]))) <= 1e-3
    lo, hi, note = 0.0, run.length, ""
    if spec.get("touch"):
        probe = []
        for s in np.linspace(0.0, run.length, 4 * len(run.members) + 1):
            try:
                probe.append(ball(float(s))[1])
            except ValueError:
                pass
        if not probe:
            raise ValueError(NO_BALL)
    else:
        probe = [ball(float(s))[1] for s in np.linspace(0.0, run.length, 4 * len(run.members) + 1)]
    B.grow(2.0 * max(probe))
    memo.clear()
    if spec.get("touch"):
        part = touching_part(lambda s: touches(s * run.length), max(31, 8 * len(run.members) + 1))
        if part is None:
            raise ValueError(NO_BALL)
        lo, hi = part[0] * run.length, part[1] * run.length
        note = _short_note(*part, run.length)
        memo.clear()

    def row(s):
        p, rad, c, pb, (uvb, j) = ball(s)
        ka = kb = None
        if any(match):
            ra, rb = (p - c) / rad, (pb - c) / rad
            mid = ra + rb
            nm = float(np.linalg.norm(mid))
            if nm > 1e-12:
                K = c + mid / nm * (rad / np.cos(0.5 * np.arccos(np.clip(ra @ rb, -1.0, 1.0))))
                if match[0]:
                    (u, v, i), _d = run.onto(p, own=True)
                    ka = bend(sc, run.set.S[i], (u, v), (K - p) / np.linalg.norm(K - p))
                if match[1]:
                    kb = bend(sc, B.S[j], B.onto(pb, j=j)[0][:2], (K - pb) / np.linalg.norm(K - pb))
        return np.array(section_poly(p, pb, c, rad, section, form, ka, kb, dv))
    rng = spec.get("range") or (0.0, 1.0)
    sa, sb = (min(max(min(max(float(x), 0.0), 1.0) * run.length, lo), hi) for x in rng)
    if spec.get("touch") and sb - sa <= 1e-6 * run.length:
        raise ValueError(NO_BALL)
    eps = 1e-6 * (1.0 + run.length)

    def on_b(s):
        _p, _r, _c, pb, (_uv, j) = ball(s)
        key, d = B.onto(pb, j=j)
        return key, pb, d < eps
    if spec.get("touch") and not any(on_b(float(s))[2] for s in np.linspace(sa, sb, 31)):
        raise ValueError(BESIDE)
    n = len(row(0.5 * (sa + sb)))
    ps = run.build(row, sa, sb, [bezier(range(n))], 1e-3 * min(probe), int(du), int(max_su), spec.get("surface_type") == "SINGLE")
    la = run.lines(lambda s: (run.onto(ball(s)[0], own=True)[0], ball(s)[0], True), sa, sb)
    lb = run.lines(on_b, sa, sb)
    mids = []
    for m, a, b in run.parts(sa, sb):
        run.only = m
        mids += [_bezier(row(float(s)), 0.5) for s in np.linspace(a, b, 9)]
    run.only = None
    names, cuts = spec["surfaces"], {}
    for S, ls, at in ((run.set.S, () if "inputs" in spec else la, 0), (B.S, lb, spec["n_a"])):     # (at an edge nothing is left to cut)
        for j, uv, pts in ls:                                   # what lies on the fillet's side of the contact goes
            q = min(mids, key=lambda x: float(np.linalg.norm(x - pts[len(pts) // 2])))
            away = sc.surface_closest(S[j], tuple(map(float, q)))[:2]
            cuts.setdefault(names[at + j], []).append((uv, tuple(away)))
    return {"pieces": {(None if p.member is None else p.member.idx, 0): p.surface(range(n), n - 1) for p in ps}, "cuts": cuts, "note": note,
            "radii": (min(x[1] for x in memo.values()), max(x[1] for x in memo.values())), "dev": max(p.dev for p in ps)}


class SURFCORE_OT_symmetric_fillet_line(bpy.types.Operator):
    """Symmetric Fillet (Alias): a fillet that touches the first surface exactly along a tangent line (a curve on
    that surface) and matches a second surface, the contacts symmetric about the corner. Pick the curve on
    surface, then the second surface"""
    bl_idname = "surfcore.symmetric_fillet_line"
    bl_label = "Symmetric Fillet"
    bl_options = {'REGISTER', 'UNDO'}
    section: EnumProperty(name="Section Type", items=[
        ("G2_CURVATURE", "G2 Curvature", "Curvature continuous (Alias default)"),
        ("G3_CURVATURE", "G3 Curvature", "Curvature rate continuous too; degree 7 across"),
        ("G1_CIRCULAR", "G1 Circular", "Circular section, tangent to both")], default="G2_CURVATURE")
    form: FloatProperty(name="Form Factor", default=0.5, min=0.1, max=2.0,
                        description="Innermost arm of the section hull (across the corner) / outermost arm (Alias: 0.5)")
    curvature: EnumProperty(name="Curvature", items=[
        ("BOTH", "Both sides", "The G2 / G3 section takes the curvature of both surfaces (Alias default)"),
        ("SIDE1", "Side 1", "Only the first surface's curvature (the surface with the tangent line)"),
        ("SIDE2", "Side 2", "Only the second surface's curvature")], default="BOTH")
    flip: BoolProperty(name="Flip Fillet", default=False,
                       description="Build the fillet on the other side of the first surface (default: along its normal, as Alias)")
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPE_ITEMS, default="AUTOMATIC")       # Alias: automatic
    trim: BoolProperty(name="Trim", default=True, options={'HIDDEN', 'SKIP_SAVE'})              # (older scripts: trim_choice)
    explicit: BoolProperty(name="Explicit Control", default=False,
                           description="Set the fillet's degrees and the most spans along (Alias: off)")
    u_degree: IntProperty(name="(Length) U Degree", default=5, min=1, max=9)
    v_degree: IntProperty(name="(Section) V Degree", default=5, min=3, max=9,
                          description="Degree across (G1 at least 3, G2 at least 5, G3 at least 7, as Alias)")
    max_spans: IntProperty(name="Maximum Spans", default=100, min=1, max=100)
    modify_range: BoolProperty(name="Modify range", default=False,
                               description="Build the fillet over part of the tangent line only (Alias: off)")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, description="Fraction of the line's length")
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Fraction of the line's length")
    __annotations__.update(chain_props())       # Chain Select, Surface Type

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "section")
        if self.section == "G2_CURVATURE":
            col.prop(self, "curvature")
        col.prop(self, "form")
        col.prop(self, "flip")
        col.prop(self, "explicit")
        if self.explicit:
            box = col.box()
            box.label(text="Explicit Control Options")
            for k in ("u_degree", "v_degree", "max_spans"):
                box.prop(self, k)
        box = col.box()
        box.label(text="Flow Control")
        box.prop(self, "modify_range")
        if self.modify_range:
            box.prop(self, "range_start")
            box.prop(self, "range_end")
        col.prop(self, "trim_type")
        draw_props(col, self)

    def _chain(self, context, run, others):
        """The fillet along a run of tangent lines [(curve, surface)] (or edges, chainrun.edge_runs) against the surfaces `others`."""
        from . import REPORT_KEY, remember_selection
        from .chainrun import base_spec, make, members, record_cuts, result
        from .surftools import contact_curves, trim_choice
        from . import sc
        rng, ex = self._flow()
        n_a = len({s for _c, s in run})
        try:
            spec = base_spec("SYMFILLETLINE", run, others, n_a=n_a, section=self._section(), form=self.form, flip=self.flip,
                             curvature=self.curvature, range=list(rng) if rng else None, explicit=list(ex) if ex else None,
                             surface_type=self.surface_type, chain_select=self.chain_select, touch="B", g3=True)
            made, res = make(context, spec, [(k, "piece", 0, f"symfillet {run[0][1].name}") for k in members(spec, result(sc, spec))], self.bl_label)
        except (ValueError, ZeroDivisionError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"Symmetric Fillet: {e}")
            return {'CANCELLED'}
        trim, missed = trim_choice(self), []
        if trim == "COS":
            contact_curves(context, [made[0]])
        elif trim:
            missed = record_cuts(made[0], spec["surfaces"][n_a if "inputs" in spec else 0:])
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        k = 1000.0 * context.scene.unit_settings.scale_length
        msg = f"Symmetric Fillet: {len(made)} surface(s), radius {res['radii'][0] * k:.4g} .. {res['radii'][1] * k:.4g} mm"
        self.report({'WARNING'} if missed else {'INFO'}, msg + (f"; not trimmed: {', '.join(missed)}" if missed else ""))
        if res["note"]:
            made[0][REPORT_KEY] = res["note"]
        filletcheck.warn(self, made, res["note"])
        return {'FINISHED'}

    def _section(self):
        return degree_section(self.section, self.v_degree) if self.explicit else self.section

    def _flow(self):
        rng = (self.range_start, self.range_end) if self.modify_range else None
        ex = (self.u_degree, self.v_degree, self.max_spans) if self.explicit else None
        return rng, ex

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import REPORT_KEY, create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .surfedit import COS_KEY, cos_uv, sworld, trim_with_uv
        from .trimedge import picked_with
        context.view_layer.update()
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        edges = picked_with(context, curves)[0]
        if edges and curves:
            self.report({'INFO'}, "Symmetric Fillet: pick curves on surface or surface edges as the tangent line, not both")
            return {'CANCELLED'}
        if edges:                               # surface edges, also trim edges
            from .chainrun import edge_runs
            from .edges import set_picked
            try:
                runs = edge_runs(context, edges, self.chain_select)
            except ValueError as e:
                self.report({'WARNING'}, f"Symmetric Fillet: {e}")
                return {'CANCELLED'}
            second = [o for o in surfs if o not in {s for _e, s in runs[0]}]
            if len(runs) > 1 or not second:
                self.report({'INFO'}, "Symmetric Fillet: " + ("pick the second surface" if len(runs) == 1 else
                                                              "the picked edges must run on into each other tangentially"))
                return {'CANCELLED'}
            r = self._chain(context, runs[0], second)
            if r == {'FINISHED'}:
                set_picked(context.scene, [])
            return r
        if curves and (self.chain_select or len(curves) > 1):
            from .chainrun import picked_runs
            runs, rest = picked_runs(context, curves, surfs, self.chain_select)
            if len(runs) == 1 and not rest:
                first = {s for _c, s in runs[0]}
                second = [o for o in surfs if o not in first]
                if not second:
                    self.report({'INFO'}, "Symmetric Fillet: pick the second surface")
                    return {'CANCELLED'}
                return self._chain(context, runs[0], second)
            if len(curves) > 1:
                self.report({'INFO'}, "Symmetric Fillet: the tangent lines must run on into each other tangentially")
                return {'CANCELLED'}
        if len(curves) != 1:
            self.report({'INFO'}, "Symmetric Fillet: pick the tangent line (a curve on surface or a surface edge) and the second surface")
            return {'CANCELLED'}
        crv = curves[0]
        a_name = json.loads(crv[COS_KEY]).get("surface") if COS_KEY in crv else None
        A = bpy.data.objects.get(a_name) if a_name else None
        others = [o for o in surfs if o is not A]
        if A is None:
            if len(surfs) != 2:
                self.report({'INFO'}, "Symmetric Fillet: pick a curve on surface, or the curve and both surfaces")
                return {'CANCELLED'}
            A, others = surfs[0], surfs[1:]
        if len(others) > 1 and a_name:          # several second surfaces: a set, as Alias' second set
            return self._chain(context, [(crv, A)], others)
        if len(others) != 1:
            self.report({'INFO'}, "Symmetric Fillet: pick the second surface")
            return {'CANCELLED'}
        Bo = others[0]
        SA, SB = sworld(A), sworld(Bo)
        uv, notes = cos_uv(crv, A), []
        try:
            rng, ex = self._flow()
            F, uvb, uva, (r0, r1) = symmetric_fillet_line(sc, SA, uv, SB, self._section(), self.form, self.flip,
                                                          curvature=self.curvature, rng=rng, explicit=ex, touch="B", notes=notes, g3=True)
        except (ValueError, ZeroDivisionError) as e:
            self.report({'WARNING'}, f"Symmetric Fillet: {e}")
            return {'CANCELLED'}
        from .surftools import BUILD_KEY
        ob = create_cage(f"symfillet {A.name}", F, list(A.users_collection))
        rebuild_display(ob)
        # history (Alias: Create History on): the fillet follows the line and the surfaces
        ob[BUILD_KEY] = json.dumps({"tool": "SYMFILLETLINE", "curves": [crv.name], "surfaces": [A.name, Bo.name],
                                    "section": self._section(), "form": self.form, "flip": self.flip,
                                    "curvature": self.curvature, "range": list(rng) if rng else None,
                                    "explicit": list(ex) if ex else None, "own_uv": True, "touch": "B", "g3": True})
        if notes:
            ob[REPORT_KEY] = notes[0]
        from .surftools import contact_curves, record_retrim, trim_choice
        trim = trim_choice(self)
        if trim == "COS":
            contact_curves(context, [ob])
        elif trim:
            record_retrim(ob, [A, Bo])
            centre = np.array(sc.surface_eval(F, [(0.5 * (F[2][0] + F[2][-1]), 0.5 * (F[3][0] + F[3][-1]))])[0][0])
            for o, S_, line in ((A, SA, uva), (Bo, SB, uvb)):
                cu, cv, _d = sc.surface_closest(S_, tuple(centre))
                trim_with_uv(o, line, (cu, cv), keep_click=False)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        k = 1000.0 * context.scene.unit_settings.scale_length
        self.report({'INFO'}, f"Symmetric Fillet: radius {r0 * k:.4g} .. {r1 * k:.4g} mm")
        filletcheck.warn(self, [ob], "; ".join(notes))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_symmetric_fillet_line,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
