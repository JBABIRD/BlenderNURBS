# SPDX-License-Identifier: GPL-3.0-or-later
"""Panel Gap (Alias Surfaces palette): a gap along a curve on a surface, with a fillet and a flange on
each side (Alias: "uses the same techniques as the Fillet-Flange tool to create surfaces either side
of a specified gap").

Alias' option defaults (tool_option_defaults.json, cm): gap 0.5 (5 mm), section G1 Tangent with
center radius 0.5 (5 mm) and form factor 0.5, sweep 90 degrees, flange (extension) 1.0 (10 mm),
degree 5 x 5, both flanges, trim. Per side (Alias' Primary / Secondary Section Type and Flange): G1 Circular /
G1 Tangent / G2 Curvature sections (Fillet Flange's), Sweep angle or Parting line, Create flange, Length. The
placement and Alias' sampled clearance are described in panel_gap() (alias_check/PANEL_GAP_2027.md).
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from . import filletcheck
from .chainrun import chain_props, draw_props


def g1_tangent_shape(form):
    """Alias' G1 Tangent section as six Bezier CVs in the frame of the two tangent lines (corner at
    0, contacts at (1, 0) and (0, 1)); the same table as the Rust core's g1_tangent_shape."""
    f = min(max(form, 0.05), 1.0)
    xs = (0.25, 0.5, 0.75)

    def lag(y):
        tot = 0.0
        for i in range(3):
            w = y[i]
            for j in range(3):
                if j != i:
                    w *= (f - xs[j]) / (xs[i] - xs[j])
            tot += w
        return tot
    p = lag((0.5089, 0.5821, 0.6357))
    q = lag((0.2143, 0.28125, 0.3304))
    r = lag((0.12483, 0.12593, 0.12866))
    return [(1.0, 0.0), (p, 0.0), (q, r), (r, q), (0.0, p), (0.0, 1.0)]


def _bezier(P, t, d=0):
    """Point (d=0) or derivative (d=1, 2) of a Bezier curve with CVs P (n x 3) at t."""
    P = np.asarray(P, dtype=np.float64)
    n = len(P) - 1
    for _ in range(d):
        P = n * (P[1:] - P[:-1])
        n -= 1
    B = np.array([math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)])
    return B @ P


def contact_distance(center_radius, shape):
    """Distance of the contacts from the corner for a 90 degree turn so that the radius of
    curvature in the middle of the section is center_radius."""
    P = np.array([(x, y, 0.0) for x, y in shape])
    d1, d2 = _bezier(P, 0.5, 1), _bezier(P, 0.5, 2)
    rho = np.linalg.norm(d1) ** 3 / max(np.linalg.norm(np.cross(d1, d2)), 1e-300)
    return center_radius / rho


def _resample(sc, S, uv, n):
    """n points of the uv polyline, evenly spaced along its 3D length: (uv, points)."""
    uv = np.asarray(uv, dtype=np.float64)
    P = np.array(sc.surface_eval(S, [tuple(map(float, p)) for p in uv])[0])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.linspace(0.0, s[-1], n)
    uvn = np.column_stack([np.interp(t, s, uv[:, 0]), np.interp(t, s, uv[:, 1])])
    return uvn, np.array(sc.surface_eval(S, [tuple(map(float, p)) for p in uvn])[0])


def _fit(sc, rows, tol, dv, sv, du=5, max_su=None):
    """Surface through a grid of section points (rows: stations along, each a list of points across):
    degree du along (5) with the fewest spans within tol (at most max_su)."""
    N, M = len(rows), len(rows[0])
    pts = [tuple(map(float, p)) for row in rows for p in row]
    best = None
    du = min(du, N - 1)
    top = max(1, (N - du) // 2)
    if max_su is not None:
        top = max(1, min(top, int(max_su)))
    for su in range(1, top + 1):
        F = sc.surface_fit_grid(pts, N, M, du, dv, su, sv)
        uv = [(i / (N - 1), j / (M - 1)) for i in range(N) for j in range(M)]
        q = np.array(sc.surface_eval(F, [(F[2][0] + (F[2][-1] - F[2][0]) * a, F[3][0] + (F[3][-1] - F[3][0]) * b)
                                          for a, b in uv])[0])
        dev = float(np.max(np.linalg.norm(q - np.array(pts), axis=1)))
        best = (F, dev)
        if dev <= tol:
            break
    return best


SECTION_ITEMS = [("G1_CIRCULAR", "G1 Circular", "A circular arc of the Radius"),
                 ("G1_TANGENT", "G1 Tangent", "Alias' G1 Tangent section (Center radius, Form factor); Alias' default"),
                 ("G2_CURVATURE", "G2 Curvature", "Alias' G2 Curvature section (Center radius, Form factor)")]
FLANGE_ITEMS = [("SWEEP", "Sweep angle", "The section turns over the Sweep angle (Alias' default)"),
                ("PARTING", "Parting line", "The flange runs along the pull vector tilted by the Draft Angle")]
AXIS_ITEMS = [("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")]
SPECIFY_ITEMS = [("TANGENT_OFFSET", "Tangent offset", "The contact distance from the corner is given"),
                 ("CENTER_RADIUS", "Center radius", "The radius in the middle of the fillet is given (Alias default)"),
                 ("BOTH", "Both", "Both given; the form factor follows")]
SAMPLES = (0.0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0)     # Alias' clearance samples on each fillet (fitted, see below)


def legacy_sides(center_radius, form, length):
    """The per-side options of builds made before v0.333.0: both sides G1 Tangent, 90 degrees."""
    one = {"kind": "G1_TANGENT", "radius": center_radius, "center_radius": center_radius, "form": form,
           "sweep": 90.0, "length": length, "flange_type": "SWEEP", "parting_angle": 0.0, "pull_vector": "Z"}
    return {"primary": dict(one), "secondary": dict(one)}


def _seg_dist(Q, A, B):
    """Distances of the points Q (m x 3) to the segments A[i] B[i] (n x 3): (m x n)."""
    AB = B - A
    L2 = np.maximum(np.einsum("ij,ij->i", AB, AB), 1e-300)
    t = np.clip(np.einsum("mnk,nk->mn", Q[:, None, :] - A[None, :, :], AB) / L2[None, :], 0.0, 1.0)
    return np.linalg.norm(Q[:, None, :] - (A[None, :, :] + t[:, :, None] * AB[None, :, :]), axis=2)


def _seg_seg(a, b, c, d):
    """Closest distance of the segments ab and cd, and the two points."""
    best = None
    for p, s0, s1, first in ((a, c, d, True), (b, c, d, True), (c, a, b, False), (d, a, b, False)):
        ab = s1 - s0
        t = min(max(float((p - s0) @ ab) / max(float(ab @ ab), 1e-300), 0.0), 1.0)
        q = s0 + t * ab
        dd = float(np.linalg.norm(p - q))
        if best is None or dd < best[0]:
            best = (dd, p, q) if first else (dd, q, p)
    # crossing segments (interior to interior)
    u, v, w = b - a, d - c, a - c
    den = float((u @ u) * (v @ v) - (u @ v) ** 2)
    if den > 1e-300:
        s = (float(u @ v) * float(v @ w) - float(v @ v) * float(u @ w)) / den
        t = (float(u @ u) * float(v @ w) - float(u @ v) * float(u @ w)) / den
        if 0.0 < s < 1.0 and 0.0 < t < 1.0:
            p, q = a + s * u, c + t * v
            dd = float(np.linalg.norm(p - q))
            if dd < best[0]:
                best = (dd, p, q)
    return best


def _bernstein(ts, n=5):
    return np.array([[math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)] for t in ts])


_B_POLY = _bernstein(np.linspace(0.0, 1.0, 801))
_B_SAMPLES = _bernstein(SAMPLES)


class _Geo:
    """One side's section at a station: the fillet's six Bezier CVs and the flange (segment or None)."""

    def __init__(self, cvs, flange):
        self.cvs, self.flange = np.asarray(cvs, dtype=np.float64), flange
        poly = _B_POLY @ self.cvs
        if flange is not None:
            poly = np.vstack([poly, flange[1][None, :]])
        self.A, self.B = poly[:-1], poly[1:]
        self.samples = _B_SAMPLES @ self.cvs


def clearance(P, S):
    """Alias' gap between two sections (fitted to eleven Alias 2027.1 results, alias_check/PANEL_GAP_2027.md):
    each fillet is taken at the parameters 0, 0.1, 0.3, ..., 0.9, 1 only and measured to the other section
    (fillet and flange); the flanges are measured as segments. Returns (distance, point on P, point on S)."""
    best = None
    for X, Y, x_first in ((S, P, False), (P, S, True)):
        D = _seg_dist(X.samples, Y.A, Y.B)
        i, j = np.unravel_index(int(np.argmin(D)), D.shape)
        dd = float(D[i, j])
        if best is None or dd < best[0]:
            ab = Y.B[j] - Y.A[j]
            t = min(max(float((X.samples[i] - Y.A[j]) @ ab) / max(float(ab @ ab), 1e-300), 0.0), 1.0)
            q = Y.A[j] + t * ab
            best = (dd, q, X.samples[i]) if not x_first else (dd, X.samples[i], q)
    if P.flange is not None and S.flange is not None:
        r = _seg_seg(P.flange[0], P.flange[1], S.flange[0], S.flange[1])
        if r[0] < best[0]:
            best = r
    return best


def panel_gap(sc, S, uv, gap, center_radius, form, length, down=1.0, stations=41, center=False, flip_gap=False,
              closeout=False, sides=None, run=None, single=False):
    """The two fillet + flange pairs of a panel gap along the uv polyline `uv` on surface S, as Alias 2027.1
    (alias_check/PANEL_GAP_2027.md). sides: {"primary": ..., "secondary": ...}, each with kind (G1_CIRCULAR /
    G1_TANGENT / G2_CURVATURE, Fillet Flange's sections), radius, center_radius, form, sweep (degrees), length,
    flange_type (SWEEP / PARTING), parting_angle, pull_vector, specify (TANGENT_OFFSET: radius is the contact
    distance / CENTER_RADIUS / BOTH), range ([start, end] fractions of the curve's length, Alias' Modify range);
    None: both G1 Tangent, 90 degrees (old builds).
    down = +1 (Alias): the flanges go along the surface normal, -1 against it.
    Placement (Alias, Gap Position Primary Side): the primary lies on the side away from n x t (flip_gap: toward
    it) with its contact where a 90-degree section's corner would be on the curve, whatever its sweep; the
    secondary is moved across until Alias' clearance (clearance()) between the two sections is the gap.
    center=True (Gap Position Center Line): both are then moved together so that the closest pair's middle lies
    on the curve. Each side runs exactly to the panel's edges (the centre line is extended past its ends and each
    side cut where its contact leaves the panel). closeout (Alias' Closeout Flanges): a ruled surface joining the
    two flanges' far edges is added as the fifth piece. Returns ([(name, surface or None)], {side: uv polyline of
    the cut on S}, largest fit deviation); pieces fillet A, flange A (side +1, along n x t), fillet B, flange B.
    run: a chain of curves (chainrun.Run) in place of S and uv (single: one surface along all of it); returns
    ({(member, piece number): surface}, {side: [(surface, uv polyline, points)]}, largest fit deviation)."""
    from .fflange import Section
    if sides is None:
        sides = legacy_sides(center_radius, form, length)
    p_side = 1.0 if flip_gap else -1.0
    role = {p_side: sides["primary"], -p_side: sides["secondary"]}
    sec = {sd: Section(sc, o.get("kind", "G1_TANGENT"), o.get("radius", center_radius),
                       o.get("center_radius", center_radius), o.get("form", form),
                       o.get("specify", "CENTER_RADIUS")) for sd, o in role.items()}
    d90 = {sd: sec[sd].distance(0.5 * math.pi) for sd in role}
    lens = {sd: float(o.get("length", length)) for sd, o in role.items()}
    big = max(d90.values()) + max(lens.values())
    tol = 1e-3 * min(min(o.get("center_radius", center_radius), o.get("radius", center_radius)) for o in role.values())
    ext = 2.0 * (gap + big)
    if run is not None:
        run.grow(3.0 * (gap + big))
        L = run.length
    else:
        X = S
        for e in ("U0", "U1", "V0", "V1"):
            try:
                X = sc.surface_extend(X, e, 3.0 * (gap + big))
            except ValueError:
                pass
        uvc, P = _resample(sc, S, uv, 201)
        sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        L = float(sl[-1])
        t0 = (P[1] - P[0]) / np.linalg.norm(P[1] - P[0])
        t1 = (P[-1] - P[-2]) / np.linalg.norm(P[-1] - P[-2])
        # a closed curve (a circle on the panel) has no ends to run on past: both sides go once round it
        ring = bool(np.linalg.norm(P[-1] - P[0]) <= 1e-6 * L)
    pulls = {"X": np.array([1.0, 0.0, 0.0]), "Y": np.array([0.0, 1.0, 0.0]), "Z": np.array([0.0, 0.0, 1.0])}

    def centre(s):
        """Point, unit tangent and unit normal of the (extended) centre line at arc length s."""
        if run is not None:
            run.here = min(max(s, 0.0), L)
            p, t = (np.array(x, dtype=np.float64) for x in run.at(run.here)[:2])
            t /= np.linalg.norm(t)
            q, n = run.foot(p + t * (s - run.here), own=True)
            t = t - n * float(t @ n)
            return q, t / np.linalg.norm(t), n
        if s < 0.0:
            p = P[0] + t0 * s
        elif s > L:
            p = P[-1] + t1 * (s - L)
        else:
            p = np.array([np.interp(s, sl, P[:, k]) for k in range(3)])
        cu, cv, _d = sc.surface_closest(X, tuple(map(float, p)))
        q, n = (np.array(a[0]) for a in sc.surface_eval(X, [(cu, cv)]))
        h = 1e-4 * max(L, 1e-12)
        at = (lambda x: x % L) if ring else (lambda x: min(max(x, 0.0), L))      # (a ring: the same tangent at both ends)
        a = np.array([np.interp(at(s - h), sl, P[:, k]) for k in range(3)])
        b = np.array([np.interp(at(s + h), sl, P[:, k]) for k in range(3)])
        t = b - a if np.linalg.norm(b - a) > 0 else (t0 if s < 0 else t1)
        t = t - n * float(t @ n)
        return q, t / np.linalg.norm(t), n

    def build(side, fr, corner):
        """The side's section with the corner of its 90-degree section `corner` across the centre line:
        (contact, its uv on S, on S?, _Geo)."""
        Pc, T, Nn, dvec = fr
        o, D = role[side], d90[side]
        off = corner + side * D
        for _ in range(6):
            if run is not None:
                q, nq = run.foot(Pc + off * dvec)
            else:
                cu, cv, _d = sc.surface_closest(X, tuple(map(float, Pc + off * dvec)))
                q, nq = (np.array(a[0]) for a in sc.surface_eval(X, [(cu, cv)]))
            w = -side * dvec
            w = w - nq * float(w @ nq)
            w /= np.linalg.norm(w)              # in the surface, toward the gap
            err = corner - float((q + w * D - Pc) @ dvec)
            off += err
            if abs(err) < 1e-10 * (1.0 + gap + D):
                break
        e2 = Nn * down
        if o.get("kind") == "G1_CIRCULAR":
            e2 = e2 - w * float(e2 @ w)
            e2 /= np.linalg.norm(e2)
        th = math.radians(o.get("sweep", 90.0))
        if o.get("flange_type", "SWEEP") == "PARTING":
            v = pulls.get(o.get("pull_vector", "Z"), pulls["Z"])
            d0 = v - T * float(v @ T)
            if np.linalg.norm(d0) > 1e-9:
                if float(d0 @ e2) < 0.0:
                    d0 = -d0
                th = math.atan2(float(d0 @ e2), float(d0 @ w)) - math.radians(o.get("parting_angle", 0.0))
                th = min(max(th, 1e-3), math.pi - 1e-3)
        cvs = sec[side].cvs(q, w, e2, th)
        Ls = lens[side]
        fl = None
        if Ls > 0.0:
            e = np.asarray(cvs[-1], dtype=np.float64)
            fl = (e, e + (math.cos(th) * w + math.sin(th) * e2) * Ls)
        if run is not None:
            key, dS = run.onto(q)
            return key, dS < 1e-6 * L, _Geo(cvs, fl)
        u0, v0, dS = sc.surface_closest(S, tuple(map(float, q)))
        return (u0, v0), dS < 1e-7 * L, _Geo(cvs, fl)

    hint = [None]                               # the last station's secondary offset (warm start)

    def solve_secondary(fr, gp, a0, step):
        """The secondary's corner position at which the clearance to the primary gp is the gap."""
        s = -p_side
        f = lambda a: clearance(gp, build(s, fr, a)[2])[0] - gap
        lo, flo = a0, f(a0)
        if flo >= 0.0:                          # too far: move toward the primary until it is too close
            hi, fhi = lo, flo
            for _ in range(60):
                lo = hi - s * step
                flo = f(lo)
                if flo < 0.0:
                    break
                hi, fhi = lo, flo
                step *= 1.6
        else:
            for _ in range(60):
                hi = lo + s * step
                fhi = f(hi)
                if fhi >= 0.0:
                    break
                lo, flo = hi, fhi
                step *= 1.6
        for _ in range(80):                     # Illinois regula falsi
            m = hi - fhi * (hi - lo) / (fhi - flo) if fhi != flo else 0.5 * (lo + hi)
            fm = f(m)
            if abs(fm) < 1e-9 * gap or abs(hi - lo) < 1e-11 * (1.0 + big):
                return m
            if (fm < 0.0) == (flo < 0.0):
                lo, flo = m, fm
                fhi *= 0.5
            else:
                hi, fhi = m, fm
                flo *= 0.5
        return 0.5 * (lo + hi)

    memo = {}

    def station(s):
        """Both sides at arc length s: {side: (uv on S, on S?, _Geo)}."""
        if run is None:
            return both(s)
        key = (run.member(min(max(s, 0.0), L)).idx, s)
        if key not in memo:
            memo[key] = both(s)
        return memo[key]

    def both(s):
        Pc, T, Nn = centre(s)
        dvec = np.cross(Nn, T)
        dvec /= np.linalg.norm(dvec)
        fr = (Pc, T, Nn, dvec)
        shift = 0.0
        for _ in range(4 if center else 1):
            prim = build(p_side, fr, shift)
            if hint[0] is None:
                a_s = solve_secondary(fr, prim[2], shift - p_side * gap, max(gap, 1e-3 * (1.0 + big)))
            else:
                a_s = solve_secondary(fr, prim[2], shift + hint[0], 0.01 * gap)
            hint[0] = a_s - shift
            secd = build(-p_side, fr, a_s)
            if not center:
                break
            _d, x, y = clearance(prim[2], secd[2])
            m = float((0.5 * (x + y) - Pc) @ dvec)
            if abs(m) < 1e-10 * (1.0 + gap):
                break
            shift -= m
        return {p_side: prim, -p_side: secd}

    def crossing(side, s_in, s_out):
        for _ in range(32):
            m = 0.5 * (s_in + s_out)
            if station(m)[side][1]:
                s_in = m
            else:
                s_out = m
        return s_in

    out, cuts, worst, chain = [], {}, 0.0, {}
    probe = np.linspace(0.0, L, 81) if (run.closed if run is not None else ring) else np.linspace(-ext, L + ext, 81)
    probe_st = [station(float(s)) for s in probe]
    for side in (1.0, -1.0):
        flags = [st[side][1] for st in probe_st]
        inside = [k for k, f in enumerate(flags) if f]
        if not inside:
            raise ValueError("the gap does not lie on the surface")
        k0, k1 = inside[0], inside[-1]
        sa = crossing(side, float(probe[k0]), float(probe[k0 - 1])) if k0 > 0 else float(probe[0])
        sb = crossing(side, float(probe[k1]), float(probe[k1 + 1])) if k1 < len(probe) - 1 else float(probe[-1])
        rg = (sides["primary"] if side == p_side else sides["secondary"]).get("range")
        if rg is not None:                      # Modify range: fractions of the curve's length (Alias)
            if rg[0] > 0.0:
                sa = max(sa, float(rg[0]) * L)
            if rg[1] < 1.0:
                sb = min(sb, float(rg[1]) * L)
            if sb <= sa:
                raise ValueError("the range is empty")
        if run is not None:
            from .chainrun import bezier
            bands = [bezier(range(6))] + ([bezier([5, 6])] if lens[side] > 0.0 else [])

            def row(s):
                g = station(s)[side][2]
                return np.vstack([g.cvs, g.flange[1]]) if g.flange is not None else g.cvs

            def contact(s):
                key, on, g = station(s)[side]
                return key, g.cvs[0], on
            at = 0 if side > 0 else 2
            for p in run.build(row, sa, sb, bands, tol, single=single):
                k = None if p.member is None else p.member.idx
                chain[k, at] = p.surface(range(6), 5)
                if lens[side] > 0.0:
                    chain[k, at + 1] = p.surface([5, 6], 1)
                worst = max(worst, p.dev)
            cuts[side] = run.lines(contact, sa, sb)
            continue
        fil_rows, fl_rows, cut = [], [], []
        for s in np.linspace(sa, sb, stations):
            uvq, _ok, g = station(float(s))[side]
            cut.append(uvq)
            fil_rows.append([_bezier(g.cvs, t) for t in np.linspace(0.0, 1.0, 11)])
            if g.flange is not None:
                fl_rows.append(list(g.flange))
        F, dev1 = _fit(sc, fil_rows, tol, 5, 1)
        G, dev2 = _fit(sc, fl_rows, tol, 1, 1) if fl_rows else (None, 0.0)
        worst = max(worst, dev1, dev2)
        tag = "A" if side > 0 else "B"
        out += [(f"fillet {tag}", F), (f"flange {tag}", G)]
        cuts[side] = cut
    if run is not None:
        from .edges import edge_curve
        for k in {k for k, _i in chain} if closeout else ():
            if (k, 1) in chain and (k, 3) in chain:
                chain[k, 4] = sc.surface_skin([edge_curve(chain[k, 1], "V1"), edge_curve(chain[k, 3], "V1")])
        return chain, cuts, worst
    if closeout and out[1][1] is not None and out[3][1] is not None:
        from .edges import edge_curve
        out.append(("closeout", sc.surface_skin([edge_curve(out[1][1], "V1"), edge_curve(out[3][1], "V1")])))
    return out, cuts, worst


PIECES = ("fillet A", "flange A", "fillet B", "flange B", "closeout")


def run_build(sc, run, spec, _more, _loops):
    """Panel Gap along a chain of curves (chainrun.result). Cuts: per surface the line of side A and of side B."""
    pieces, lines, worst = panel_gap(sc, None, None, spec["gap"], spec["center_radius"], spec["form"], spec["length"], spec["down"],
                                     center=spec["center"], flip_gap=spec["flip_gap"], closeout=spec["closeout"],
                                     sides=spec["sides"], run=run, single=spec.get("surface_type") == "SINGLE")
    C = np.array([run.at(s)[0] for s in np.linspace(0.0, run.length, 40 * len(run.members) + 1)])
    cuts = {}
    for side, tag in ((1.0, "A"), (-1.0, "B")):
        for j, uv, pts in lines[side]:                          # the side holding the gap's curve goes
            c = C[int(np.argmin(np.linalg.norm(C - pts[len(pts) // 2], axis=1)))]
            away = sc.surface_closest(run.set.S[j], tuple(map(float, c)))[:2]
            cuts.setdefault(spec["surfaces"][j], {}).setdefault(tag, []).append((uv, tuple(away)))
    return {"pieces": pieces, "cuts": cuts, "dev": worst}


def _side_props(prefix, label):
    """The per-side options of Alias' Panel Gap Control (Primary / Secondary Section Type, Flange)."""
    return {
        f"{prefix}_type": EnumProperty(name=f"{label} Section Type", items=SECTION_ITEMS, default="G1_TANGENT"),
        f"{prefix}_radius": FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH',
                                          description="G1 Circular: the arc's radius; Specify Tangent offset / Both: "
                                                      "the contact distance from the corner (Alias: one field, "
                                                      "10 mm)"),
        f"{prefix}_specify": EnumProperty(name="Specify", items=SPECIFY_ITEMS, default="CENTER_RADIUS"),
        f"{prefix}_modify_range": BoolProperty(name=f"Modify {label.lower()} range", default=False,
                                               description="Build this side only over part of the curve"),
        f"{prefix}_range_start": FloatProperty(name=f"{label} start", default=0.0, min=0.0, max=1.0,
                                               description="Fraction of the curve's length"),
        f"{prefix}_range_end": FloatProperty(name=f"{label} end", default=1.0, min=0.0, max=1.0,
                                             description="Fraction of the curve's length"),
        f"{prefix}_flange_type": EnumProperty(name="Type", items=FLANGE_ITEMS, default="SWEEP"),
        f"{prefix}_sweep": FloatProperty(name="Sweep angle", default=90.0, min=1.0, max=179.0),
        f"{prefix}_parting_angle": FloatProperty(name="Draft Angle", default=0.0, min=-89.0, max=89.0,
                                                 description="Parting line: tilt of the flange from the pull "
                                                             "vector (degrees)"),
        f"{prefix}_pull_vector": EnumProperty(name="Pull vector", items=AXIS_ITEMS, default="Z",
                                              description="Parting line pull direction (Alias' default Z)"),
    }


class SURFCORE_OT_panel_gap(bpy.types.Operator):
    """Panel Gap (Alias): a gap along a curve on a surface: the surface is cut on both sides of the curve, and
    each side gets a fillet and a flange into the gap"""
    bl_idname = "surfcore.panel_gap"
    bl_label = "Panel Gap"
    bl_options = {'REGISTER', 'UNDO'}
    gap: FloatProperty(name="Gap distance", default=0.005, min=1e-6, unit='LENGTH',
                       description="The clearance between the two sections (Alias: 5 mm)")
    center_radius: FloatProperty(name="Center radius", default=0.005, min=1e-6, unit='LENGTH',
                                 description="Primary: radius of curvature in the middle of the fillet (Alias: 5 mm)")
    form: FloatProperty(name="Form factor", default=0.5, min=0.05, max=1.0)
    length: FloatProperty(name="Length", default=0.01, min=0.0, unit='LENGTH',
                          description="Primary flange length (Alias: 10 mm)")
    secondary_center_radius: FloatProperty(name="Center radius", default=0.005, min=1e-6, unit='LENGTH',
                                           description="Secondary: radius of curvature in the middle of the fillet "
                                                       "(Alias: 5 mm)")
    secondary_form: FloatProperty(name="Form factor", default=0.5, min=0.05, max=1.0)
    secondary_length: FloatProperty(name="Length", default=0.01, min=0.0, unit='LENGTH',
                                    description="Secondary flange length (Alias: 10 mm)")
    center: BoolProperty(name="Center Line", default=False,
                         description="Gap Position Center Line: the gap centred on the curve (Alias: Primary Side, "
                                     "the primary on the curve)")
    flip_gap: BoolProperty(name="Flip gap side", default=False, description="The gap on the other side of the curve")
    flip: BoolProperty(name="Flip surface side", default=False,
                       description="Flanges against the surface normal (Alias: along it)")
    trim: BoolProperty(name="Trim", default=True, description="Cut the surface at the fillets (Alias: on)")
    flange_a: BoolProperty(name="Create flange (secondary)", default=True,
                           description="The secondary side's flange (Alias: Create flange, on)")
    flange_b: BoolProperty(name="Create flange (primary)", default=True,
                           description="The primary side's flange (Alias: Create flange, on)")
    closeout: BoolProperty(name="Closeout Flanges", default=False,
                           description="A ruled surface joining the bottom edges of the two flanges (Alias option, "
                                       "off; needs both flanges)")
    __annotations__.update(chain_props())       # Chain Select, Surface Type

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        col = lay.column(align=True)
        for p in ("flip", "flip_gap", "center", "gap", "closeout", "trim"):
            col.prop(self, p)
        for prefix, cr, fm, ln, fl in (("primary", "center_radius", "form", "length", "flange_b"),
                                       ("secondary", "secondary_center_radius", "secondary_form", "secondary_length",
                                        "flange_a")):
            box = lay.box()
            box.prop(self, f"{prefix}_type")
            if getattr(self, f"{prefix}_type") == "G1_CIRCULAR":
                box.prop(self, f"{prefix}_radius")
            else:
                spec = getattr(self, f"{prefix}_specify")
                box.prop(self, f"{prefix}_specify")
                if spec != "CENTER_RADIUS":
                    box.prop(self, f"{prefix}_radius", text="Tangent offset")
                if spec != "TANGENT_OFFSET":
                    box.prop(self, cr)
                if spec != "BOTH":
                    box.prop(self, fm)
            box.label(text=f"{prefix.title()} Flange")
            box.prop(self, f"{prefix}_flange_type")
            if getattr(self, f"{prefix}_flange_type") == "PARTING":
                box.prop(self, f"{prefix}_parting_angle")
                box.row().prop(self, f"{prefix}_pull_vector", expand=True)
            else:
                box.prop(self, f"{prefix}_sweep")
            box.prop(self, fl)
            if getattr(self, fl):
                box.prop(self, ln)
        box = lay.box()
        box.label(text="Fillet-Flange Range")
        for prefix in ("primary", "secondary"):
            box.prop(self, f"{prefix}_modify_range")
            if getattr(self, f"{prefix}_modify_range"):
                box.prop(self, f"{prefix}_range_start")
                box.prop(self, f"{prefix}_range_end")
        draw_props(lay, self)

    def sides(self):
        out = {}
        for prefix, cr, fm, ln, fl in (("primary", "center_radius", "form", "length", "flange_b"),
                                       ("secondary", "secondary_center_radius", "secondary_form", "secondary_length",
                                        "flange_a")):
            out[prefix] = {"kind": getattr(self, f"{prefix}_type"), "radius": getattr(self, f"{prefix}_radius"),
                           "center_radius": getattr(self, cr), "form": getattr(self, fm),
                           "sweep": getattr(self, f"{prefix}_sweep"),
                           "length": getattr(self, ln) if getattr(self, fl) else 0.0,
                           "flange_type": getattr(self, f"{prefix}_flange_type"),
                           "parting_angle": getattr(self, f"{prefix}_parting_angle"),
                           "pull_vector": getattr(self, f"{prefix}_pull_vector"),
                           "specify": getattr(self, f"{prefix}_specify"),
                           "range": ([getattr(self, f"{prefix}_range_start"), getattr(self, f"{prefix}_range_end")]
                                     if getattr(self, f"{prefix}_modify_range") else None)}
        return out

    def _chain(self, context, run, others):
        """The gap along a run of curves [(curve, surface)]; `others`: surfaces beside them it may reach."""
        from . import create_cage, rebuild_display, remember_selection, sc
        from .chainrun import base_spec, make, members, record_cuts, result
        from .surfedit import sworld
        from .surftools import BUILD_KEY
        try:
            spec = base_spec("PANELGAP", run, others, gap=self.gap, center_radius=self.center_radius, form=self.form, length=self.length,
                             down=-1.0 if self.flip else 1.0, center=self.center, flip_gap=self.flip_gap,
                             closeout=self.closeout and self.flange_a and self.flange_b, sides=self.sides(),
                             surface_type=self.surface_type, chain_select=self.chain_select)
            made, res = make(context, spec, [(k, "piece", i, f"{run[0][1].name} {n}") for k in members(spec, result(sc, spec))
                                             for i, n in enumerate(PIECES)], self.bl_label)
        except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"Panel Gap: {e}")
            return {'CANCELLED'}
        n_srf, missed = len(made), []
        if self.trim:
            sides = {}
            for name in spec["surfaces"]:
                tags = sorted(res["cuts"].get(name, {}))
                if not tags:
                    if name in {s.name for _c, s in run}:
                        missed.append(name)
                    continue
                so = bpy.data.objects[name]
                sides[name] = [name, tags[0]]
                if len(tags) == 2:                              # the half on the other side: a surface of its own, with history
                    other = create_cage(f"{name} B", sworld(so), list(so.users_collection))
                    rebuild_display(other)
                    if so.get("sc_trim"):
                        other["sc_trim"] = so["sc_trim"]
                    other[BUILD_KEY] = json.dumps({"tool": "COPYSURF", "curves": [], "surfaces": [name]})
                    sides[other.name] = [name, tags[1]]
                    made.append(other)
            if sides:
                missed += record_cuts(made[0], list(sides), sides)
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        mm = 1000.0 * context.scene.unit_settings.scale_length
        self.report({'WARNING'} if missed else {'INFO'}, f"Panel Gap: {n_srf} surfaces along {len(run)} curves (fit within {res['dev'] * mm:.3g} mm)"
                    + (f"; not trimmed: {', '.join(missed)}" if missed else ""))
        filletcheck.warn(self, made)
        return {'FINISHED'}

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, sc
        from .curves import is_sc_curve
        from .surfedit import COS_KEY, cos_uv, sworld, trim_with_uv
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if curves and (self.chain_select or len(curves) > 1):
            from .chainrun import picked_runs
            runs, rest = picked_runs(context, curves, surfs, self.chain_select)
            if len(runs) == 1 and not rest:
                own = {s for _c, s in runs[0]}
                return self._chain(context, runs[0], [o for o in surfs if o not in own])
        if len(curves) != 1:
            self.report({'INFO'}, "Panel Gap: pick one curve on a surface (and the surface), or curves that run on into each other")
            return {'CANCELLED'}
        crv = curves[0]
        if not surfs and COS_KEY in crv:
            s = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", ""))
            surfs = [s] if s is not None else []
        if not surfs:
            self.report({'INFO'}, "Panel Gap: pick the surface too")
            return {'CANCELLED'}
        so = surfs[0]
        S = sworld(so)
        uv = cos_uv(crv, so)
        sides = self.sides()
        try:
            closeout = self.closeout and self.flange_a and self.flange_b
            pieces, cuts, worst = panel_gap(sc, S, uv, self.gap, self.center_radius, self.form, self.length,
                                            -1.0 if self.flip else 1.0, center=self.center, flip_gap=self.flip_gap,
                                            closeout=closeout, sides=sides)
        except (ValueError, ZeroDivisionError, FloatingPointError) as e:
            self.report({'WARNING'}, f"Panel Gap: {e}")
            return {'CANCELLED'}
        made = []
        from .surftools import BUILD_KEY, retrim_stamp
        for i, (name, F) in enumerate(pieces):
            if F is None:
                continue
            ob = create_cage(f"{so.name} {name}", F, list(so.users_collection))
            rebuild_display(ob)
            # history (Alias: Create History on): each piece follows the curve and the panel
            ob[BUILD_KEY] = json.dumps({"tool": "PANELGAP", "curves": [crv.name], "surfaces": [so.name], "piece": i,
                                        "gap": self.gap, "center_radius": self.center_radius, "form": self.form,
                                        "length": self.length, "down": -1.0 if self.flip else 1.0,
                                        "center": self.center, "flip_gap": self.flip_gap, "closeout": closeout,
                                        "sides": sides})
            made.append(ob)
        if self.trim:
            mid = tuple(map(float, uv[len(uv) // 2]))
            other = create_cage(f"{so.name} B", S, list(so.users_collection))
            rebuild_display(other)
            if so.get("sc_trim"):
                other["sc_trim"] = so["sc_trim"]
            # history: the second half follows the panel; the first fillet's update cuts both again
            other[BUILD_KEY] = json.dumps({"tool": "COPYSURF", "curves": [], "surfaces": [so.name]})
            before = json.loads(so["sc_trim"])["loops"] if so.get("sc_trim") else None
            first = made[0]
            spec0 = json.loads(first[BUILD_KEY])
            spec0["retrim"], spec0["retrim_at"] = {so.name: before, other.name: before}, retrim_stamp()
            spec0["retrim_sides"] = {so.name: 1.0, other.name: -1.0}
            first[BUILD_KEY] = json.dumps(spec0)
            ok1 = trim_with_uv(so, cuts[1.0], mid, keep_click=False)
            ok2 = trim_with_uv(other, cuts[-1.0], mid, keep_click=False)
            made.append(other)
            if not (ok1 and ok2):
                self.report({'WARNING'}, "Panel Gap: the cut lines do not cross the surface's edges; not trimmed")
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        from . import remember_selection
        remember_selection(context.view_layer)
        nfl = sum(1 for i in (1, 3) if pieces[i][1] is not None)
        self.report({'INFO'}, f"Panel Gap: 2 fillets, {nfl} flange(s)" + (", closeout" if closeout else "") + f" (fit within {worst * 1000 * context.scene.unit_settings.scale_length:.3g} mm)")
        filletcheck.warn(self, made)
        return {'FINISHED'}


SURFCORE_OT_panel_gap.__annotations__.update({**_side_props("primary", "Primary"),
                                              **_side_props("secondary", "Secondary")})


CLASSES = (SURFCORE_OT_panel_gap,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
