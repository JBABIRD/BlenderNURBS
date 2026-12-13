# SPDX-License-Identifier: GPL-3.0-or-later
"""Check Model (Alias 2027 Evaluate > Check Model): checks all, visible or picked objects for common problems
that could stop the data transfer, and lists them in a results table.

Options and defaults as Alias 2027 (help page and DefaultPrefs.json, ModelCheckCmd; the prefs store lengths in cm):
    Check            Surfaces / Curves / Both                 (Surfaces)
    Objects          All / Visible / Picked                   (Visible)
    Report           Errors / All                             (Errors)
    Check Model Parameters: Rationals, Periodics, Multiple Trim Regions (off), Multiple Knots,
                     Internal Tangent Discontinuity (on), Non-Planar Curves (off, curves only)
    Product Data Quality: Duplicate Geometry Off / Copies / Duplicates Within Tolerance (Copies; 0.1 mm),
                     Short Edges (on, 0.1 mm), Tiny Spans (0.05 mm), Indistinct Knots (1e-6),
                     Minimum Radius of Curvature (0.1 mm), Curve or Surf-Boundary Self-Intersect,
                     Trimmed-Surf Boundary Intersect (0.01 mm), Maximum Degree (7), Maximum Spans (200),
                     Surface or Planar Curve Waviness (3, Allowed Inflections Per Span 1), Degenerate Surfaces,
                     Visual / Geometric Normal Consistency (all off)
    Continuity       G0 / G1 / G2 (off; the construction tolerances unless Use Custom Tolerances: 0.01 mm,
                     0.1 deg, 0.1); G1 is tested only where G0 passes, G2 only where G1 passes
    Report Parameters: Topology Distance 0.2 mm, Tangent Angle Maximum 30 deg, Curvature Maximum 1

Results: a table (sidebar, top of the Surfacing panel) with one row per object that failed (Report All: every
object) and a column per check; sort by a column, pick the rows' objects (Pick Selected / Pick Copies /
Pick Tolerance Duplicates), Export Text ('|' between the columns). The continuity failures are drawn in the view as
thick yellow lines lettered P (positional), T (tangent), C (curvature); flipped normals as white arrows marked N.
"""
import json
import math

import bpy
import numpy as np
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       StringProperty)

STATE = {"lines": [], "labels": [], "arrows": [], "hl": [], "h_view": None, "h_pixel": None, "sub": {}}
TOPO = "_topo"                # row value key: the object's topology group (shown before its name, as Alias)

# (key, Alias' column title)
COLS = [("copies", "Copies"), ("embedded", "Embedded In"), ("toldup", "Tolerance Duplicates"),
        ("g0", "G0"), ("g1", "G1"), ("g2", "G2"), ("short", "Short Edges"), ("indistinct", "Indistinct Knots"),
        ("tiny", "Tiny Spans"), ("minr", "Min Radius of Curv"), ("wavy", "Waviness"), ("spans", "Spans"),
        ("degree", "Degree"), ("selfx", "Self-Intersecting"), ("trimx", "Trim Bndy Intersect"),
        ("nonplanar", "Non-Planar Curve"), ("flipped", "Flipped Normal"), ("rational", "Rational"),
        ("periodic", "Periodic"), ("multitrim", "Multiple Trim Regions"), ("multiknot", "Multiple Knots"),
        ("tandisc", "Int Tan Discont"), ("degenerate", "Degenerate")]
TITLE = dict(COLS)
MARK = "X"
YELLOW = (1.0, 0.9, 0.1, 1.0)
WHITE = (1.0, 1.0, 1.0, 1.0)
HIGHLIGHT = (0.3, 0.9, 1.0, 1.0)
CORNER_DEG = 30.0          # a trim loop turning more than this starts a new edge (short edges)


def _sc():
    from . import sc
    return sc


# --------------------------------------------------------------------------- geometry helpers

def _domain(knots, deg):
    return float(knots[deg]), float(knots[len(knots) - deg - 1])


def knot_groups(knots, deg, tol):
    """Interior knot values with their multiplicity (values closer than tol count as one)."""
    lo, hi = _domain(knots, deg)
    out = []
    for k in knots:
        k = float(k)
        if k <= lo + tol or k >= hi - tol:
            continue
        if out and abs(k - out[-1][0]) <= tol:
            out[-1][1] += 1
        else:
            out.append([k, 1])
    return out


def indistinct(knots, deg, multi_tol, tol):
    """Adjacent distinct knots (the domain's ends included) closer than tol in parameter."""
    lo, hi = _domain(knots, deg)
    vals = [lo] + [g[0] for g in knot_groups(knots, deg, multi_tol)] + [hi]
    d = np.diff(vals)
    return int(np.sum((d > multi_tol) & (d < tol)))


def _span_bounds(knots, deg):
    lo, hi = _domain(knots, deg)
    vals = sorted(set(float(k) for k in knots if lo <= k <= hi))
    return vals


def _clamped(deg, k):
    return len(k) >= 2 * (deg + 1) and len(set(k[:deg + 1])) == 1 and len(set(k[-deg - 1:])) == 1


def _rational(w):
    if w is None:
        return False
    w = np.asarray(w, dtype=float).ravel()
    return len(w) > 0 and float(w.max() - w.min()) > 1e-12 * max(1.0, float(np.abs(w).max()))


def _normal(S, u, v):
    d = _sc().surface_derivs(S, float(u), float(v), 1)
    n = np.cross(np.array(d[1][0], dtype=float), np.array(d[0][1], dtype=float))
    ln = np.linalg.norm(n)
    return n / ln if ln > 0 else n


def _angle(a, b):
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(a, b) / (na * nb))))))


def _seg_point_dist(P, A, B):
    """Distances of points P (n, d) to segments A-B (m, d): (n, m)."""
    AB = B - A
    L2 = np.einsum("ij,ij->i", AB, AB)
    L2[L2 == 0] = 1.0
    t = np.einsum("nmd,md->nm", P[:, None, :] - A[None], AB) / L2
    t = np.clip(t, 0.0, 1.0)
    Q = A[None] + t[..., None] * AB[None]
    return np.linalg.norm(P[:, None, :] - Q, axis=2)


def polyline_self_close(P, tol, closed, skip=2):
    """A polyline comes within tol of itself away from its neighbouring segments (3D or 2D)."""
    P = np.asarray(P, dtype=float)
    n = len(P)
    if n < 4:
        return False
    A, B = P[:-1], P[1:]
    m = len(A)
    idx = np.arange(m)
    for s in range(0, n, 256):
        Q = P[s:s + 256]
        D = _seg_point_dist(Q, A, B)
        qi = np.arange(s, s + len(Q))[:, None]
        near = np.abs(qi - idx[None]) <= skip
        near |= np.abs(qi - (idx[None] + 1)) <= skip
        if closed:
            near |= (qi + m - idx[None]) <= skip + 1
            near |= (idx[None] + 1 + m - qi) <= skip + 1
        D[near] = np.inf
        if np.any(D < tol):
            return True
    return False


def segments_cross_2d(P, closed=True):
    """A uv loop crosses itself (proper crossing of two non-neighbouring segments)."""
    P = np.asarray(P, dtype=float)
    if closed and np.linalg.norm(P[0] - P[-1]) > 0:
        P = np.vstack([P, P[:1]])
    A, B = P[:-1], P[1:]
    m = len(A)
    if m < 4:
        return False

    def orient(a, b, c):
        return (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])
    idx = np.arange(m)
    for s in range(0, m, 256):
        a, b = A[s:s + 256, None], B[s:s + 256, None]
        c, d = A[None], B[None]
        o1, o2 = orient(a, b, c), orient(a, b, d)
        o3, o4 = orient(c, d, a), orient(c, d, b)
        hit = (o1 * o2 < 0) & (o3 * o4 < 0)
        qi = np.arange(s, s + len(a))[:, None]
        sep = np.abs(qi - idx[None])
        hit &= (sep > 1) & (sep < m - 1)
        if hit.any():
            return True
    return False


def loops_depth(loops):
    """How many other loops contain each loop (its first point)."""
    from .diagnose import inside
    out = []
    for i, lp in enumerate(loops):
        d = 0
        for j, other in enumerate(loops):
            if i != j and len(other) >= 3 and inside([other], [lp[0]])[0]:
                d += 1
        out.append(d)
    return out


def loop_points(S, lp):
    L = np.asarray(lp, dtype=float)
    if np.linalg.norm(L[0] - L[-1]) > 0:
        L = np.vstack([L, L[:1]])
    return L, np.array(_sc().surface_eval(S, [tuple(map(float, q)) for q in L])[0], dtype=float)


def densify(lp, step):
    """A closed uv loop with no segment longer than step."""
    L = np.asarray(lp, dtype=float)
    if np.linalg.norm(L[0] - L[-1]) > 0:
        L = np.vstack([L, L[:1]])
    out = [L[0]]
    for a, b in zip(L[:-1], L[1:]):
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / step)))
        out += [a + (b - a) * (t / n) for t in range(1, n + 1)]
    return np.array(out)


def loops_touch(S, loops, tol):
    """Two trim loops of one face cross or come closer than tol (in space; each way, loops densified in uv)."""
    (u0, u1), (v0, v1) = _domain(S[2], S[0]), _domain(S[3], S[1])
    step = max(u1 - u0, v1 - v0) / 200.0
    sc = _sc()
    pts = []
    for lp in loops:
        L = densify(lp, step)
        pts.append(np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in L])[0], dtype=float))
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            A, B = pts[i], pts[j]
            for P, Q in ((A, B), (B, A)):
                for s in range(0, len(P), 512):
                    if float(_seg_point_dist(P[s:s + 512], Q[:-1], Q[1:]).min()) < tol:
                        return True
    return False


def edge_lengths(P, corner_deg=CORNER_DEG):
    """A closed 3D polyline cut at its corners: the edges' lengths."""
    P = np.asarray(P, dtype=float)
    seg = np.diff(P, axis=0)
    ln = np.linalg.norm(seg, axis=1)
    keep = ln > 1e-15
    seg, ln = seg[keep], ln[keep]
    if not len(seg):
        return [0.0]
    d = seg / ln[:, None]
    turn = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", d, np.roll(d, 1, axis=0)), -1, 1)))
    corners = np.nonzero(turn > corner_deg)[0]
    if not len(corners):
        return [float(ln.sum())]
    out = []
    for a, b in zip(corners, np.roll(corners, -1)):
        out.append(float(ln[a:b].sum() if b > a else ln[a:].sum() + ln[:b].sum()))
    return out


def natural_edges(S, per_span=8):
    """The four parameter edges of a surface as 3D polylines (v0, u1, v1, u0)."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    (u0, u1), (v0, v1) = _domain(ku, du), _domain(kv, dv)

    def ts(knots, deg):
        b = _span_bounds(knots, deg)
        return np.concatenate([np.linspace(a, c, per_span + 1)[:-1] for a, c in zip(b[:-1], b[1:])] + [[b[-1]]])
    tu, tv = ts(ku, du), ts(kv, dv)
    out = []
    for uv in (np.stack([tu, np.full_like(tu, v0)], 1), np.stack([np.full_like(tv, u1), tv], 1),
               np.stack([tu, np.full_like(tu, v1)], 1), np.stack([np.full_like(tv, u0), tv], 1)):
        out.append(np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0], dtype=float))
    return out


def iso_span_lengths(S, along, fixed, per_span=6):
    """Lengths of each span of the iso line at `fixed` running along u ('u') or v ('v')."""
    sc = _sc()
    knots, deg = (S[2], S[0]) if along == "u" else (S[3], S[1])
    b = _span_bounds(knots, deg)
    out = []
    for a, c in zip(b[:-1], b[1:]):
        t = np.linspace(a, c, per_span + 1)
        uv = np.stack([t, np.full_like(t, fixed)], 1) if along == "u" else np.stack([np.full_like(t, fixed), t], 1)
        P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0], dtype=float)
        out.append(float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()))
    return out


def curve_span_lengths(crv, per_span=8):
    sc = _sc()
    b = _span_bounds(crv[1], crv[0])
    out = []
    for a, c in zip(b[:-1], b[1:]):
        P = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in np.linspace(a, c, per_span + 1)], dtype=float)
        out.append(float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()))
    return out


def curve_points(crv, per_span=12, most=800):
    sc = _sc()
    b = _span_bounds(crv[1], crv[0])
    per = max(2, min(per_span, most // max(1, len(b) - 1)))
    t = np.concatenate([np.linspace(a, c, per + 1)[:-1] for a, c in zip(b[:-1], b[1:])] + [[b[-1]]])
    return t, np.array([sc.curve_eval(crv, float(x), 0)[0] for x in t], dtype=float)


def _curve_kappa(crv, t):
    sc = _sc()
    out = []
    for x in t:
        d = sc.curve_eval(crv, float(x), 2)
        d1, d2 = np.array(d[1], dtype=float), np.array(d[2], dtype=float)
        n1 = np.linalg.norm(d1)
        out.append(np.linalg.norm(np.cross(d1, d2)) / n1 ** 3 if n1 > 0 else 0.0)
    return np.array(out)


def count_sign_changes(k, eps):
    s = np.sign(np.where(np.abs(k) < eps, 0.0, k))
    s = s[s != 0]
    return int(np.sum(s[1:] != s[:-1])) if len(s) > 1 else 0


# --------------------------------------------------------------------------- the checks

def degenerate_of(S, tol):
    """The worst degeneracy of a surface's edges: Singular Edge > Null Span > Duplicate CVs > Bad Corner."""
    H = np.array(S[6], dtype=float).reshape(S[4], S[5], 3)
    worst = 0
    names = {4: "Singular Edge", 3: "Null Span", 2: "Duplicate CVs", 1: "Bad Corner"}
    for row, deg in ((H[:, 0], S[0]), (H[:, -1], S[0]), (H[0, :], S[1]), (H[-1, :], S[1])):
        gaps = np.linalg.norm(np.diff(row, axis=0), axis=1)
        if np.all(np.linalg.norm(row - row[0], axis=1) <= tol):
            worst = max(worst, 4)
            continue
        small = gaps <= tol
        run = best = 0
        for s in small:
            run = run + 1 if s else 0
            best = max(best, run)
        if best >= deg:                      # deg + 1 CVs of a span on one point
            worst = max(worst, 3)
        elif best:
            worst = max(worst, 2)
    for (i, j), (di, dj) in (((0, 0), (1, 1)), ((-1, 0), (-1, 1)), ((0, -1), (1, -1)), ((-1, -1), (-1, -1))):
        c = H[i, j]
        a = H[i + di if i == 0 else i - 1, j] - c
        b = H[i, j + dj if j == 0 else j - 1] - c
        if np.linalg.norm(a) <= tol or np.linalg.norm(b) <= tol:
            continue
        ang = _angle(a, b)
        if ang < 1e-3 or ang > 180 - 1e-3:
            worst = max(worst, 1)
    return names.get(worst)


def tangent_breaks_surface(S, multi_tol, ang_tol):
    """Knot lines of full multiplicity (C0) where the normal turns more than ang_tol."""
    n = 0
    for along, knots, deg, other_knots, other_deg in (("u", S[2], S[0], S[3], S[1]), ("v", S[3], S[1], S[2], S[0])):
        lo, hi = _domain(knots, deg)
        olo, ohi = _domain(other_knots, other_deg)
        for k, m in knot_groups(knots, deg, multi_tol):
            if m < deg:
                continue
            e = 1e-7 * (hi - lo)
            for t in np.linspace(olo, ohi, 7):
                a = (k - e, t) if along == "u" else (t, k - e)
                b = (k + e, t) if along == "u" else (t, k + e)
                if _angle(_normal(S, *a), _normal(S, *b)) > ang_tol:
                    n += 1
                    break
    return n


def tangent_breaks_curve(crv, multi_tol, ang_tol):
    sc = _sc()
    deg, knots = crv[0], crv[1]
    lo, hi = _domain(knots, deg)
    n = 0
    for k, m in knot_groups(knots, deg, multi_tol):
        if m < deg:
            continue
        e = 1e-7 * (hi - lo)
        a = np.array(sc.curve_eval(crv, k - e, 1)[1], dtype=float)
        b = np.array(sc.curve_eval(crv, k + e, 1)[1], dtype=float)
        if _angle(a, b) > ang_tol:
            n += 1
    return n


def surface_waviness(S, loops, size, per_span=10, rows=5):
    """(most inflections along one iso line, most within one span) over u and v iso lines."""
    sc = _sc()
    eps = 1e-3 / max(size, 1e-12)
    total = per = 0
    for along, knots, deg, oknots, odeg, kind in (("u", S[2], S[0], S[3], S[1], "U"), ("v", S[3], S[1], S[2], S[0], "V")):
        b = _span_bounds(knots, deg)
        olo, ohi = _domain(oknots, odeg)
        t = np.concatenate([np.linspace(a, c, per_span + 1)[:-1] for a, c in zip(b[:-1], b[1:])] + [[b[-1]]])
        span_of = np.minimum(np.searchsorted(b, t, side="right") - 1, len(b) - 2)
        for f in np.linspace(olo, ohi, rows):
            uv = np.stack([t, np.full_like(t, f)], 1) if along == "u" else np.stack([np.full_like(t, f), t], 1)
            k = np.array(sc.surface_curvature(S, [tuple(map(float, q)) for q in uv], kind), dtype=float)
            total = max(total, count_sign_changes(k, eps))
            for s in range(len(b) - 1):
                per = max(per, count_sign_changes(k[(span_of == s) | (np.roll(span_of, 1) == s)], eps))
    return total, per


def planar_curve_waviness(crv, size):
    """Inflections of a planar curve (None when the curve is not planar)."""
    from .diagnose import _inflections
    P = np.array(crv[2], dtype=float)
    o, n = _sc().best_plane([tuple(p) for p in P])
    if np.abs((P - np.array(o)) @ np.array(n)).max() > 1e-6 * max(size, 1e-12):
        return None
    b = _span_bounds(crv[1], crv[0])
    t = np.concatenate([np.linspace(a, c, 9)[:-1] for a, c in zip(b[:-1], b[1:])] + [[b[-1]]])
    inf = _inflections(crv, t)
    per = 0
    for a, c in zip(b[:-1], b[1:]):
        per = max(per, sum(1 for x in inf if a <= x < c))
    return len(inf), per


def min_radius_surface(S, loops):
    from .diagnose import surface_samples
    uv, _P = surface_samples(S, loops, per_span=4, cap=40)
    if not len(uv):
        return math.inf
    sc = _sc()
    q = [tuple(map(float, x)) for x in uv]
    k = np.maximum(np.abs(sc.surface_curvature(S, q, "PMAX")), np.abs(sc.surface_curvature(S, q, "PMIN")))
    km = float(np.max(k))
    return 1.0 / km if km > 0 else math.inf


def min_radius_curve(crv):
    t, _P = curve_points(crv, 10, 600)
    k = _curve_kappa(crv, t)
    km = float(np.max(k)) if len(k) else 0.0
    return 1.0 / km if km > 0 else math.inf


def is_original(v):
    """A Report All cell naming the kept original of copies / duplicates (not a problem)."""
    return v == "Original" or v.endswith(": original")


def flipped_surfaces(names, links):
    """The surfaces whose normal disagrees with their connected neighbours: each group of adjacent surfaces is
    oriented from its first surface (by name); the smaller side counts as flipped (a tie: the side differing
    from the first surface)."""
    side, flagged = {}, set()
    for start in names:
        if start in side or not links[start]:
            continue
        side[start] = 0
        group, todo = [start], [start]
        while todo:
            a = todo.pop()
            for b, same in links[a]:
                if b not in side:
                    side[b] = side[a] if same else 1 - side[a]
                    group.append(b)
                    todo.append(b)
        ones = [n for n in group if side[n] == 1]
        zeros = [n for n in group if side[n] == 0]
        flagged.update(zeros if len(zeros) < len(ones) else ones)
    return flagged


# --------------------------------------------------------------------------- the operator

class SURFCORE_OT_check_model(bpy.types.Operator):
    """Check Model: check all, visible or picked objects for common problems that could prevent data transfer"""
    bl_idname = "surfcore.check_model"
    bl_label = "Check Model"
    bl_options = {'REGISTER', 'UNDO'}

    check_type: EnumProperty(name="Check", items=[("SURFACES", "Surfaces", ""), ("CURVES", "Curves", ""),
                                             ("BOTH", "Both", "")], default="SURFACES")
    objects: EnumProperty(name="Objects", items=[("ALL", "All", ""), ("VISIBLE", "Visible", ""),
                                                 ("PICKED", "Picked", "")], default="VISIBLE")
    report_mode: EnumProperty(name="Report", items=[("ERRORS", "Errors", "Only the objects that failed a check"),
                                               ("ALL", "All", "Every object checked")], default="ERRORS")
    rationals: BoolProperty(name="Rationals", default=False)
    periodics: BoolProperty(name="Periodics", default=False)
    multi_trim: BoolProperty(name="Multiple Trim Regions", default=False)
    multi_knots: BoolProperty(name="Multiple Knots", default=True)
    tangent_discont: BoolProperty(name="Internal Tangent Discontinuity", default=True)
    non_planar: BoolProperty(name="Non-Planar Curves", default=False)
    duplicates: EnumProperty(name="Duplicate Geometry",
                             items=[("OFF", "Off", ""), ("COPIES", "Copies", "Exact copies: same degree, knots and CVs"),
                                    ("TOLERANCE", "Duplicates Within Tolerance",
                                     "Duplicates, or geometry lying on other geometry, within the Duplicate Tolerance")],
                             default="COPIES")
    dup_tol: FloatProperty(name="Duplicate Tolerance", default=1e-4, min=0.0, unit='LENGTH', precision=4)
    short_edges: BoolProperty(name="Short Edges", default=True)
    short_tol: FloatProperty(name="Short Edges Tolerance", default=1e-4, min=0.0, unit='LENGTH', precision=4)
    tiny_spans: BoolProperty(name="Tiny Spans", default=False)
    tiny_tol: FloatProperty(name="Tiny Spans Tolerance", default=5e-5, min=0.0, unit='LENGTH', precision=5)
    indistinct_knots: BoolProperty(name="Indistinct Knots", default=False)
    indistinct_tol: FloatProperty(name="Indistinct Knots Tolerance", default=1e-6, min=0.0, precision=7)
    min_radius: BoolProperty(name="Minimum Radius of Curvature", default=False)
    min_radius_tol: FloatProperty(name="Minimum Radius", default=1e-4, min=0.0, unit='LENGTH', precision=4)
    self_intersect: BoolProperty(name="Curve or Surf-Boundary Self-Intersect", default=False)
    trim_intersect: BoolProperty(name="Trimmed-Surf Boundary Intersect", default=False)
    trim_intersect_tol: FloatProperty(name="Boundary Intersect Tolerance", default=1e-5, min=0.0, unit='LENGTH',
                                      precision=5)
    max_degree_on: BoolProperty(name="Maximum Degree", default=False)
    max_degree: IntProperty(name="Degree", default=7, min=1, max=99)
    max_spans_on: BoolProperty(name="Maximum Spans", default=False)
    max_spans: IntProperty(name="Spans", default=200, min=1)
    waviness: BoolProperty(name="Surface or Planar Curve Waviness", default=False)
    wavy_total: IntProperty(name="Allowed Inflections", default=3, min=0)
    wavy_span: IntProperty(name="Allowed Inflections Per Span", default=1, min=0)
    degenerate: BoolProperty(name="Degenerate Surfaces", default=False)
    visual_normals: BoolProperty(name="Visual Normal Consistency", default=False)
    geometric_normals: BoolProperty(name="Geometric Normal Consistency", default=False)
    g0: BoolProperty(name="Max Gap Distance - G0", default=False)
    g1: BoolProperty(name="Tangent Angle - G1", default=False)
    g2: BoolProperty(name="Curvature - G2", default=False)
    custom_tol: BoolProperty(name="Use Custom Tolerances", default=False)
    tol_g0: FloatProperty(name="G0 Tolerance", default=1e-5, min=0.0, unit='LENGTH', precision=5)
    tol_g1: FloatProperty(name="G1 Tolerance (deg)", default=0.1, min=0.0, precision=3)
    tol_g2: FloatProperty(name="G2 Tolerance", default=0.1, min=0.0, precision=3,
                          description="|k1 - k2| / (|k1| + |k2|) across the edge")
    topology: FloatProperty(name="Topology Distance", default=2e-4, min=0.0, unit='LENGTH', precision=4,
                            description="Surfaces whose edges come this close are adjacent (larger than the G0 gap)")
    tan_max: FloatProperty(name="Tangent Angle Maximum", default=30.0, min=0.0, precision=1,
                           description="Edges meeting at a larger angle are not tested for G1")
    curv_max: FloatProperty(name="Curvature Maximum", default=1.0, min=0.0, precision=3,
                            description="Edges with a larger curvature difference are not tested for G2")

    def draw(self, context):
        L = self.layout
        L.use_property_split = True
        L.use_property_decorate = False
        L.prop(self, "check_type")
        L.prop(self, "objects")
        L.prop(self, "report_mode")
        L.label(text="Check Model Parameters")
        col = L.column(heading="")
        for p in ("rationals", "periodics", "multi_trim", "multi_knots", "tangent_discont"):
            col.prop(self, p)
        if self.check_type != "SURFACES":
            col.prop(self, "non_planar")
        L.label(text="Product Data Quality")
        col = L.column()
        col.prop(self, "duplicates")
        if self.duplicates == "TOLERANCE":
            col.prop(self, "dup_tol")
        for on, val in (("short_edges", "short_tol"), ("tiny_spans", "tiny_tol"), ("indistinct_knots", "indistinct_tol"),
                        ("min_radius", "min_radius_tol"), ("self_intersect", None),
                        ("trim_intersect", "trim_intersect_tol"), ("max_degree_on", "max_degree"),
                        ("max_spans_on", "max_spans"), ("waviness", "wavy_total")):
            col.prop(self, on)
            if val and getattr(self, on):
                col.prop(self, val)
        if self.waviness:
            col.prop(self, "wavy_span")
        for p in ("degenerate", "visual_normals", "geometric_normals"):
            col.prop(self, p)
        L.label(text="Continuity")
        col = L.column()
        for p in ("g0", "g1", "g2", "custom_tol"):
            col.prop(self, p)
        if self.custom_tol:
            for p in ("tol_g0", "tol_g1", "tol_g2"):
                col.prop(self, p)
        L.label(text="Report Parameters")
        col = L.column()
        for p in ("topology", "tan_max", "curv_max"):
            col.prop(self, p)

    # ---- inputs

    def _objects(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        if self.objects == "PICKED":
            from .prompts import _picked_inputs
            obs = _picked_inputs(context)
        elif self.objects == "VISIBLE":
            obs = [o for o in context.view_layer.objects if o.visible_get()]
        else:
            obs = list(context.scene.objects)
        surf = self.check_type in ("SURFACES", "BOTH")
        crv = self.check_type in ("CURVES", "BOTH")
        out = []
        for o in obs:
            if o.get("sc_display") and o.parent is not None:
                o = o.parent
            if o in out:
                continue
            if (surf and is_surface(o)) or (crv and is_sc_curve(o)):
                out.append(o)
        return out

    def execute(self, context):
        import time
        from . import is_surface
        from .curves import curve_tuple
        from .diagnose import face_of
        from .units import mm_per_unit
        t0 = time.perf_counter()
        scene = context.scene
        mm = mm_per_unit(scene)
        obs = self._objects(context)
        pos_tol = scene.surfcore_tol_position
        ang_tol = scene.surfcore_tol_angle
        multi_tol = 1e-6
        geo = {}
        for o in obs:
            try:
                if is_surface(o):
                    S, loops = face_of(o)
                    geo[o.name] = ("S", S, loops)
                else:
                    geo[o.name] = ("C", curve_tuple(o, world=True), None)
            except Exception as e:
                print(f"surfcore: check model: {o.name}: {e!r}")
        res = {n: {} for n in geo}
        lines, labels, arrows = [], [], []

        for name, (kind, G, loops) in geo.items():
            r = res[name]
            try:
                self._check_one(r, kind, G, loops, mm, pos_tol, ang_tol, multi_tol)
            except Exception as e:
                print(f"surfcore: check model: {name}: {e!r}")
        if self.duplicates == "COPIES":
            self._copies(geo, res)
        elif self.duplicates == "TOLERANCE":
            self._tolerance_duplicates(geo, res)
        g0 = self.g0 or self.g1 or self.g2
        contacts, topo = self._topology(scene, geo)
        if g0 or self.visual_normals or self.geometric_normals:
            self._contacts(scene, geo, res, g0, lines, labels, arrows, contacts)

        failed = {n for n, r in res.items() if any(not is_original(v) for v in r.values())}
        for n, k in topo.items():
            res[n][TOPO] = k
        rows = [(n, r) for n, r in res.items() if n in failed or self.report_mode == "ALL"]
        groups = len(set(topo.values()))
        STATE["sub"] = self._subtitles(scene)
        fill_results(context, rows, self._active_cols(), f"{len(geo)} objects checked, "
                     f"{len(failed)} with problems" + (f", {groups} topologies found" if topo else ""))
        STATE["lines"], STATE["labels"], STATE["arrows"], STATE["hl"] = lines, labels, arrows, []
        _redraw(context)
        bad = len(failed)
        self.report({'WARNING' if bad else 'INFO'},
                    f"Check Model: {bad} of {len(geo)} objects with problems ({time.perf_counter() - t0:.1f} s)"
                    if bad else f"Check Model: {len(geo)} objects, no problems found")
        return {'FINISHED'}

    def _active_cols(self):
        on = {"copies": self.duplicates == "COPIES",
              "embedded": self.duplicates == "TOLERANCE", "toldup": self.duplicates == "TOLERANCE",
              "g0": self.g0 or self.g1 or self.g2, "g1": self.g1, "g2": self.g2, "short": self.short_edges,
              "indistinct": self.indistinct_knots, "tiny": self.tiny_spans, "minr": self.min_radius,
              "wavy": self.waviness, "spans": self.max_spans_on, "degree": self.max_degree_on,
              "selfx": self.self_intersect, "trimx": self.trim_intersect,
              "nonplanar": self.non_planar and self.check_type != "SURFACES",
              "flipped": self.visual_normals or self.geometric_normals, "rational": self.rationals,
              "periodic": self.periodics, "multitrim": self.multi_trim, "multiknot": self.multi_knots,
              "tandisc": self.tangent_discont, "degenerate": self.degenerate}
        return [k for k, _t in COLS if on.get(k)]

    def _check_one(self, r, kind, G, loops, mm, pos_tol, ang_tol, multi_tol):
        if kind == "S":
            S = G
            dirs = ((S[2], S[0]), (S[3], S[1]))
            H = np.array(S[6], dtype=float)
            size = float(np.linalg.norm(np.ptp(H, axis=0)))
            if self.rationals and _rational(S[7]):
                r["rational"] = MARK
            if self.periodics and any(not _clamped(d, k) for k, d in dirs):
                r["periodic"] = MARK
            if self.multi_trim and loops and sum(1 for d in loops_depth(loops) if d % 2 == 0) > 1:
                r["multitrim"] = MARK
            if self.multi_knots:
                nu, nv = (sum(1 for _v, m in knot_groups(k, d, multi_tol) if m >= 2) for k, d in dirs)
                if nu or nv:
                    r["multiknot"] = f"u={nu}, v={nv}"
            if self.tangent_discont and tangent_breaks_surface(S, multi_tol, ang_tol):
                r["tandisc"] = MARK
            if self.max_degree_on and max(S[0], S[1]) > self.max_degree:
                r["degree"] = f"{S[0]} x {S[1]}"
            if self.max_spans_on:
                su, sv = len(_span_bounds(S[2], S[0])) - 1, len(_span_bounds(S[3], S[1])) - 1
                if max(su, sv) > self.max_spans:
                    r["spans"] = f"{su} x {sv}"
            if self.indistinct_knots:
                n = sum(indistinct(k, d, multi_tol, self.indistinct_tol) for k, d in dirs)
                if n:
                    r["indistinct"] = str(n)
            if self.degenerate:
                d = degenerate_of(S, pos_tol)
                if d:
                    r["degenerate"] = d
            loops3d = [loop_points(S, lp) for lp in loops] if (loops and self.short_edges) else []
            if self.short_edges:
                if loops:
                    lens = [x for _uv, P in loops3d for x in edge_lengths(P)]
                else:
                    lens = [float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) for P in natural_edges(S)]
                n = sum(1 for x in lens if x < self.short_tol)
                if n:
                    r["short"] = str(n)
            if self.tiny_spans:
                (u0, u1), (v0, v1) = _domain(S[2], S[0]), _domain(S[3], S[1])
                a, b = iso_span_lengths(S, "u", v0), iso_span_lengths(S, "u", v1)
                c, d = iso_span_lengths(S, "v", u0), iso_span_lengths(S, "v", u1)
                n = sum(1 for x, y in zip(a, b) if x < self.tiny_tol and y < self.tiny_tol)
                n += sum(1 for x, y in zip(c, d) if x < self.tiny_tol and y < self.tiny_tol)
                if n:
                    r["tiny"] = str(n)
            if self.min_radius:
                rad = min_radius_surface(S, loops)
                if rad < self.min_radius_tol:
                    r["minr"] = f"{rad * mm:.4g}"
            if self.waviness:
                tot, per = surface_waviness(S, loops, size)
                if tot > self.wavy_total or per > self.wavy_span:
                    r["wavy"] = MARK
            if self.self_intersect and loops:
                if any(segments_cross_2d(lp) for lp in loops):
                    r["selfx"] = MARK
            if self.trim_intersect and len(loops) > 1 and loops_touch(S, loops, self.trim_intersect_tol):
                r["trimx"] = MARK
        else:
            crv = G
            deg, knots = crv[0], crv[1]
            P = np.array(crv[2], dtype=float)
            size = float(np.linalg.norm(np.ptp(P, axis=0)))
            if self.rationals and len(crv) > 3 and _rational(crv[3]):
                r["rational"] = MARK
            if self.periodics and not _clamped(deg, knots):
                r["periodic"] = MARK
            if self.multi_knots:
                n = sum(1 for _v, m in knot_groups(knots, deg, multi_tol) if m >= 2)
                if n:
                    r["multiknot"] = str(n)
            if self.tangent_discont and tangent_breaks_curve(crv, multi_tol, ang_tol):
                r["tandisc"] = MARK
            if self.max_degree_on and deg > self.max_degree:
                r["degree"] = str(deg)
            if self.max_spans_on and len(_span_bounds(knots, deg)) - 1 > self.max_spans:
                r["spans"] = str(len(_span_bounds(knots, deg)) - 1)
            if self.indistinct_knots:
                n = indistinct(knots, deg, multi_tol, self.indistinct_tol)
                if n:
                    r["indistinct"] = str(n)
            if self.non_planar and self.check_type != "SURFACES" and len(P) > 3:
                o, nrm = _sc().best_plane([tuple(p) for p in P])
                if float(np.abs((P - np.array(o)) @ np.array(nrm)).max()) > pos_tol:
                    r["nonplanar"] = MARK
            t, Q = (None, None)
            if self.short_edges or self.self_intersect:
                t, Q = curve_points(crv)
            if self.short_edges:
                if float(np.linalg.norm(np.diff(Q, axis=0), axis=1).sum()) < self.short_tol:
                    r["short"] = "1"
            if self.tiny_spans:
                n = sum(1 for x in curve_span_lengths(crv) if x < self.tiny_tol)
                if n:
                    r["tiny"] = str(n)
            if self.min_radius:
                rad = min_radius_curve(crv)
                if rad < self.min_radius_tol:
                    r["minr"] = f"{rad * mm:.4g}"
            if self.waviness:
                w = planar_curve_waviness(crv, size)
                if w is not None and (w[0] > self.wavy_total or w[1] > self.wavy_span):
                    r["wavy"] = MARK
            if self.self_intersect:
                closed = float(np.linalg.norm(Q[0] - Q[-1])) <= pos_tol
                if polyline_self_close(Q, pos_tol, closed):
                    r["selfx"] = MARK

    # ---- duplicates

    @staticmethod
    def _key(kind, G, mm):
        def rnd(x, q):
            return tuple(np.round(np.asarray(x, dtype=float).ravel() / q).astype(np.int64).tolist())
        if kind == "S":
            S = G
            return ("S", S[0], S[1], S[4], S[5], rnd(S[2], 1e-9), rnd(S[3], 1e-9), rnd(np.array(S[6]) * mm, 1e-6),
                    None if S[7] is None or not _rational(S[7]) else rnd(S[7], 1e-9))
        w = G[3] if len(G) > 3 else None
        return ("C", G[0], rnd(G[1], 1e-9), rnd(np.array(G[2]) * mm, 1e-6),
                None if w is None or not _rational(w) else rnd(w, 1e-9))

    def _copies(self, geo, res):
        from .units import mm_per_unit
        mm = mm_per_unit(bpy.context.scene)
        groups = {}
        for name in sorted(geo):
            kind, G, _l = geo[name]
            groups.setdefault(self._key(kind, G, mm), []).append(name)
        for names in groups.values():
            if len(names) < 2:
                continue
            if self.report_mode == "ALL":
                res[names[0]]["copies"] = "Original"
            for n in names[1:]:
                res[n]["copies"] = MARK

    def _tolerance_duplicates(self, geo, res):
        from .diagnose import surface_samples
        sc = _sc()
        tol = self.dup_tol
        names = sorted(geo)
        samples, lo, hi, cvlo, cvhi = {}, [], [], [], []
        for n in names:
            kind, G, loops = geo[n]
            if kind == "S":
                _uv, P = surface_samples(G, loops, per_span=3, cap=12)
                C = np.array(G[6], dtype=float)
            else:
                _t, P = curve_points(G, 4, 200)
                C = np.array(G[2], dtype=float)
            if not len(P):
                P = C
            samples[n] = P
            lo.append(P.min(0))
            hi.append(P.max(0))
            cvlo.append(C.min(0) - tol)
            cvhi.append(C.max(0) + tol)
        lo, hi, cvlo, cvhi = map(np.array, (lo, hi, cvlo, cvhi))
        kinds = np.array([geo[n][0] for n in names])
        on = {}
        for i, a in enumerate(names):
            cand = np.nonzero(np.all(cvlo <= lo[i], axis=1) & np.all(cvhi >= hi[i], axis=1) & (kinds == kinds[i]))[0]
            for j in cand:
                if j == i:
                    continue
                b = names[j]
                kind, G, loops = geo[b]
                P = samples[a]
                if kind == "S":
                    d = np.array([x[3] for x in sc.face_closest_many(G, loops, [tuple(map(float, p)) for p in P])])
                else:
                    d = np.linalg.norm(P - np.array([x[1] for x in sc.curve_closest_many(G, [tuple(map(float, p))
                                                                                               for p in P])]), axis=1)
                if len(d) and float(d.max()) <= tol:
                    on.setdefault(a, set()).add(b)
        parent = {}

        def find(x):
            while parent.get(x, x) != x:
                x = parent[x]
            return x
        mutual = set()
        for a, bs in on.items():
            for b in bs:
                if a in on.get(b, ()):
                    parent[find(a)] = find(b)
                    mutual |= {a, b}
                else:
                    res[a]["embedded"] = b
        sets = {}
        for n in sorted(mutual):
            sets.setdefault(find(n), []).append(n)
        for k, grp in enumerate(sorted(sets.values()), start=1):
            for n in grp[1:]:
                res[n]["toldup"] = f"{k}: {grp[0]}"
            if self.report_mode == "ALL":
                res[grp[0]]["toldup"] = f"{k}: original"

    # ---- topology, continuity and normals between adjacent surfaces

    def _near(self, scene):
        """Edges closer than this are joined into one topology: the construction tolerance (Position), or the
        Topology Distance with Use Custom Tolerances (Alias 2027.1: 0.05 / 0.1 mm gaps stay apart with the 0.01 mm
        construction tolerance, and are joined and reported as G0 with custom tolerances and 0.2 mm)."""
        tol0 = self.tol_g0 if self.custom_tol else scene.surfcore_tol_position
        return max(self.topology, tol0) if self.custom_tol else tol0

    def _topology(self, scene, geo):
        """The surfaces' contacts (sc.face_contacts) and topology group numbers (connected surfaces; Alias shows
        them as 'N: name' and reports 'N topologies found')."""
        names = [n for n in sorted(geo) if geo[n][0] == "S"]
        if not names:
            return [], {}
        contacts = []
        if len(names) > 1:
            from .surfedit import natural_loop
            faces = [(geo[n][1], geo[n][2] or [natural_loop(geo[n][1])]) for n in names]   # untrimmed: natural loop
            contacts = [(names[a], names[b]) for a, b, *_r in _sc().face_contacts(faces, self._near(scene))]
        up = {n: n for n in names}

        def root(n):
            while up[n] != n:
                up[n] = up[up[n]]
                n = up[n]
            return n
        for x, y in contacts:
            rx, ry = root(x), root(y)
            if rx != ry:
                up[max(rx, ry)] = min(rx, ry)
        first = {}
        for n in names:
            first.setdefault(root(n), len(first))
        return contacts, {n: first[root(n)] for n in names}

    def _subtitles(self, scene):
        """Alias' column headers show the tolerance under the title."""
        from .units import mm_per_unit
        mm = mm_per_unit(scene)
        sub = {}
        if self.g0 or self.g1 or self.g2:
            sub["g0"] = f"{(self.tol_g0 if self.custom_tol else scene.surfcore_tol_position) * mm:.4f} mm"
            sub["g1"] = f"{self.tol_g1 if self.custom_tol else scene.surfcore_tol_angle:.4f} deg"
            sub["g2"] = f"{self.tol_g2 if self.custom_tol else scene.surfcore_tol_curv / 100.0:.4f}"
        for key, on, v in (("short", self.short_edges, self.short_tol), ("tiny", self.tiny_spans, self.tiny_tol),
                           ("minr", self.min_radius, self.min_radius_tol),
                           ("trimx", self.trim_intersect, self.trim_intersect_tol),
                           ("toldup", self.duplicates == "TOLERANCE", self.dup_tol)):
            if on:
                sub[key] = f"{v * mm:.4f} mm"
        return sub

    def _contacts(self, scene, geo, res, g0, lines, labels, arrows, contacts):
        from .diagnose import boundary_uv, match_runs, SURF_CHECKS
        sc = _sc()
        names = [n for n in sorted(geo) if geo[n][0] == "S"]
        if len(names) < 2:
            return
        tol0 = self.tol_g0 if self.custom_tol else scene.surfcore_tol_position
        tol1 = self.tol_g1 if self.custom_tol else scene.surfcore_tol_angle
        tol2 = self.tol_g2 if self.custom_tol else scene.surfcore_tol_curv / 100.0
        near = self._near(scene)
        links = {n: [] for n in names}            # neighbour, same orientation
        for x, y in contacts:
            best = None
            for p, q in ((x, y), (y, x)):
                Sp, lp = geo[p][1], geo[p][2]
                runs = []
                for uvs in boundary_uv(Sp, lp, "SPAN", SURF_CHECKS):
                    runs += match_runs(Sp, uvs, (geo[q][1], geo[q][2]), near)
                cnt = sum(len(r) for r in runs)
                if runs and (best is None or cnt > best[0]):
                    best = (cnt, p, q, runs)
            if best is None:
                continue
            _c, p, q, runs = best
            for run in runs:
                gap = max(r[2] for r in run)
                ang = max(r[3] for r in run)
                d2 = max(r[6] for r in run)
                letter = None
                if g0 and gap > tol0:
                    letter, col = "P", "g0"
                elif self.g1 and tol1 < ang <= self.tan_max:
                    letter, col = "T", "g1"
                elif self.g2 and ang <= tol1 and tol2 < d2 <= self.curv_max:
                    letter, col = "C", "g2"
                if letter:
                    for n in (p, q):
                        res[n][col] = MARK
                    P = [tuple(map(float, r[0])) for r in run]
                    for s, e in zip(P[:-1], P[1:]):
                        lines += [s, e]
                    labels.append((P[len(P) // 2], letter))
                if self.visual_normals or self.geometric_normals:
                    mid = run[len(run) // 2]
                    na = np.array(mid[7], dtype=float)
                    Sq = geo[q][1]
                    u, v, _d = sc.surface_closest(Sq, tuple(map(float, mid[1])))
                    same = float(np.dot(na, _normal(Sq, u, v))) >= 0
                    links[p].append((q, same))
                    links[q].append((p, same))
        if self.visual_normals or self.geometric_normals:
            flagged = flipped_surfaces(names, links)
            from .diagnose import surface_samples
            for n in sorted(flagged):
                res[n]["flipped"] = MARK
                S, loops = geo[n][1], geo[n][2]
                uv, P = surface_samples(S, loops, per_span=2, cap=8)
                if len(uv):
                    k = len(uv) // 2
                    nv = _normal(S, *uv[k])
                    size = float(np.linalg.norm(np.ptp(np.array(S[6], dtype=float), axis=0)))
                    arrows.append((tuple(map(float, P[k])), tuple(map(float, P[k] + nv * 0.15 * size))))


# --------------------------------------------------------------------------- results

class SurfcoreCheckRow(bpy.types.PropertyGroup):
    obj: StringProperty()
    vals: StringProperty()
    sel: BoolProperty(name="Selected", description="Selected row (Pick Selected picks the selected rows' objects)")


_SORT_ITEMS = []


def _sort_items(_self, context):
    _SORT_ITEMS.clear()
    _SORT_ITEMS.append(("NAME", "Object", ""))
    wm = context.window_manager if context else bpy.context.window_manager
    for k in json.loads(wm.surfcore_check_cols or "[]"):
        _SORT_ITEMS.append((k.upper(), TITLE[k], ""))
    return _SORT_ITEMS


def shown_name(name, vals):
    """The row's name as Alias shows it: 'topology group: name' for surfaces."""
    k = vals.get(TOPO)
    return name if k is None else f"{k}: {name}"


def _sort_key(col):
    def key(item):
        if col == "NAME":
            return (0, 0.0, shown_name(item[0], item[1]))
        v = item[1].get(col.lower(), "")
        if v == "":
            return (2, 0.0, item[0])
        try:
            return (0, float(v), item[0])
        except ValueError:
            return (1, 0.0, v + item[0])
    return key


def _resort(_self, context):
    wm = context.window_manager
    rows = [(r.obj, json.loads(r.vals or "{}"), r.sel) for r in wm.surfcore_check_rows]
    fill_rows(wm, rows)


def fill_rows(wm, rows):
    try:
        col = wm.surfcore_check_sort
    except (TypeError, ValueError):
        col = "NAME"
    rows = sorted(rows, key=lambda r: _sort_key(col)((r[0], r[1])))
    if wm.surfcore_check_reverse:
        rows = rows[::-1]
    coll = wm.surfcore_check_rows
    coll.clear()
    for name, vals, sel in rows:
        it = coll.add()
        it.obj, it.vals, it.sel = name, json.dumps(vals), sel


def fill_results(context, rows, cols, summary):
    wm = context.window_manager
    wm.surfcore_check_cols = json.dumps(cols)
    wm.surfcore_check_summary = summary
    wm.surfcore_check_shown = True
    fill_rows(wm, [(n, r, False) for n, r in rows])
    wm.surfcore_check_index = -1


def row_text(vals, cols):
    parts = []
    for k in cols:
        v = vals.get(k)
        if v is None:
            continue
        parts.append(TITLE[k] if v == MARK else f"{TITLE[k]} {v}")
    return ", ".join(parts) if parts else "ok"


def _highlight(_self, context):
    wm = context.window_manager
    i = wm.surfcore_check_index
    STATE["hl"] = []
    if 0 <= i < len(wm.surfcore_check_rows):
        ob = bpy.data.objects.get(wm.surfcore_check_rows[i].obj)
        if ob is not None:
            try:
                STATE["hl"] = _outline(ob)
            except Exception as e:
                print(f"surfcore: check model highlight: {e!r}")
    _redraw(context)


def _outline(ob):
    from . import is_surface
    from .diagnose import face_of
    coords = []
    if is_surface(ob):
        S, loops = face_of(ob)
        polys = [loop_points(S, lp)[1] for lp in loops] if loops else natural_edges(S)
    else:
        from .curves import curve_tuple
        polys = [curve_points(curve_tuple(ob, world=True))[1]]
    for P in polys:
        for a, b in zip(P[:-1], P[1:]):
            coords += [tuple(map(float, a)), tuple(map(float, b))]
    return coords


class SURFCORE_UL_check_rows(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index=0):
        cols = json.loads(context.window_manager.surfcore_check_cols or "[]")
        row = layout.row(align=True)
        row.prop(item, "sel", text="", emboss=False,
                 icon='CHECKBOX_HLT' if item.sel else 'CHECKBOX_DEHLT')
        vals = json.loads(item.vals or "{}")
        row.label(text=shown_name(item.obj, vals))
        row.label(text=row_text(vals, cols))


class SURFCORE_OT_check_model_pick(bpy.types.Operator):
    """Pick the objects of the selected rows (Pick Selected), the copies or the tolerance duplicates"""
    bl_idname = "surfcore.check_model_pick"
    bl_label = "Pick"
    bl_options = {'REGISTER', 'UNDO'}
    what: EnumProperty(items=[("SELECTED", "Pick Selected", ""), ("COPIES", "Pick Copies", ""),
                              ("TOLDUP", "Pick Tolerance Duplicates", "")])

    def execute(self, context):
        from . import remember_selection
        wm = context.window_manager
        rows = list(wm.surfcore_check_rows)
        if self.what == "SELECTED":
            names = [r.obj for r in rows if r.sel]
            if not names and 0 <= wm.surfcore_check_index < len(rows):
                names = [rows[wm.surfcore_check_index].obj]
        else:
            key = "copies" if self.what == "COPIES" else "toldup"
            names = []
            for r in rows:
                v = json.loads(r.vals or "{}").get(key, "")
                if v and not is_original(v):
                    names.append(r.obj)
        obs = [bpy.data.objects.get(n) for n in names]
        obs = [o for o in obs if o is not None and o.name in context.view_layer.objects]
        for o in context.selected_objects:
            o.select_set(False)
        for o in obs:
            o.select_set(True)
        if obs:
            context.view_layer.objects.active = obs[-1]
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Check Model: {len(obs)} object{'s' if len(obs) != 1 else ''} picked")
        return {'FINISHED'}


class SURFCORE_OT_check_model_export(bpy.types.Operator):
    """Export Text: write the results table to a text file ('|' between the columns)"""
    bl_idname = "surfcore.check_model_export"
    bl_label = "Export Text"
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.txt", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "check_model.txt"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        text = results_text(context.window_manager)
        path = bpy.path.abspath(self.filepath)
        if not path.lower().endswith(".txt"):
            path += ".txt"
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        self.report({'INFO'}, f"Check Model: results written to {path}")
        return {'FINISHED'}


def results_text(wm):
    cols = json.loads(wm.surfcore_check_cols or "[]")
    sub = STATE["sub"]
    out = ["|".join(["Name"] + [f"{TITLE[k]} {sub[k]}" if k in sub else TITLE[k] for k in cols])]
    for r in wm.surfcore_check_rows:
        v = json.loads(r.vals or "{}")
        out.append("|".join([shown_name(r.obj, v)] + [v.get(k, "") for k in cols]))
    return "\n".join(out) + "\n"


class SURFCORE_OT_check_model_close(bpy.types.Operator):
    """Close the Check Model results (the marks in the view go too)"""
    bl_idname = "surfcore.check_model_close"
    bl_label = "Close"

    def execute(self, context):
        clear(context)
        return {'FINISHED'}


def clear(context):
    wm = context.window_manager
    wm.surfcore_check_rows.clear()
    wm.surfcore_check_shown = False
    wm.surfcore_check_summary = ""
    STATE["lines"], STATE["labels"], STATE["arrows"], STATE["hl"] = [], [], [], []
    _redraw(context)


def draw_control(layout, context):
    """The Check Model Results window, at the top of the Surfacing sidebar while results are shown."""
    wm = context.window_manager
    if not getattr(wm, "surfcore_check_shown", False):
        return
    box = layout.box()
    head = box.row()
    head.label(text="Check Model Results", icon='VIEWZOOM')
    head.operator("surfcore.check_model_close", text="", icon='X', emboss=False)
    box.label(text=wm.surfcore_check_summary)
    sub = STATE["sub"]
    tols = [f"{TITLE[k]} {sub[k]}" for k in json.loads(wm.surfcore_check_cols or "[]") if k in sub]
    if tols:
        box.label(text=", ".join(tols))
    row = box.row(align=True)
    row.prop(wm, "surfcore_check_sort", text="Sort")
    row.prop(wm, "surfcore_check_reverse", text="", icon='SORT_DESC' if wm.surfcore_check_reverse else 'SORT_ASC')
    box.template_list("SURFCORE_UL_check_rows", "", wm, "surfcore_check_rows", wm, "surfcore_check_index", rows=6)
    cols = json.loads(wm.surfcore_check_cols or "[]")
    col = box.column(align=True)
    col.operator("surfcore.check_model_pick", text="Pick Selected").what = "SELECTED"
    if "copies" in cols:
        col.operator("surfcore.check_model_pick", text="Pick Copies").what = "COPIES"
    if "toldup" in cols:
        col.operator("surfcore.check_model_pick", text="Pick Tolerance Duplicates").what = "TOLDUP"
    col.operator("surfcore.check_model_export", text="Export Text")


# --------------------------------------------------------------------------- drawing

def _redraw(context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type in {'VIEW_3D', 'TEXT_EDITOR'}:
                a.tag_redraw()


def _draw_view():
    if not (STATE["lines"] or STATE["arrows"] or STATE["hl"]):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])

    def lines(coords, color, width):
        if coords:
            shader.uniform_float("lineWidth", width)
            shader.uniform_float("color", color)
            batch_for_shader(shader, 'LINES', {"pos": coords}).draw(shader)
    lines(STATE["hl"], HIGHLIGHT, 3.0)
    lines(STATE["lines"], YELLOW, 5.0)
    coords = []
    for a, b in STATE["arrows"]:
        a, b = np.array(a), np.array(b)
        d = b - a
        ln = np.linalg.norm(d)
        if ln == 0:
            continue
        side = np.cross(d, (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 * ln else (1.0, 0.0, 0.0))
        side = side / np.linalg.norm(side) * 0.12 * ln
        for p in (b - 0.25 * d + side, b - 0.25 * d - side):
            coords += [tuple(b), tuple(p)]
        coords += [tuple(a), tuple(b)]
    lines(coords, WHITE, 2.0)
    gpu.state.blend_set('NONE')


def _draw_pixel():
    if not (STATE["labels"] or STATE["arrows"]):
        return
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    font = 0
    blf.size(font, 16)
    for p, letter in STATE["labels"] + [(b, "N") for _a, b in STATE["arrows"]]:
        q = location_3d_to_region_2d(region, rv3d, p)
        if q is None:
            continue
        blf.color(font, *(YELLOW if letter != "N" else WHITE))
        blf.position(font, q.x + 6, q.y + 6, 0)
        blf.draw(font, letter)


CLASSES = (SurfcoreCheckRow, SURFCORE_UL_check_rows, SURFCORE_OT_check_model_pick, SURFCORE_OT_check_model_export,
           SURFCORE_OT_check_model_close)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_class(prepare(SURFCORE_OT_check_model))
    W = bpy.types.WindowManager
    W.surfcore_check_rows = CollectionProperty(type=SurfcoreCheckRow)
    W.surfcore_check_index = IntProperty(default=-1, update=_highlight)
    W.surfcore_check_cols = StringProperty(default="[]")
    W.surfcore_check_summary = StringProperty(default="")
    W.surfcore_check_shown = BoolProperty(default=False)
    W.surfcore_check_sort = EnumProperty(name="Sort", items=_sort_items, update=_resort)
    W.surfcore_check_reverse = BoolProperty(name="Reverse", default=False, update=_resort)
    STATE["h_view"] = bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')
    STATE["h_pixel"] = bpy.types.SpaceView3D.draw_handler_add(_draw_pixel, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    for k in ("h_view", "h_pixel"):
        if STATE[k] is not None:
            bpy.types.SpaceView3D.draw_handler_remove(STATE[k], 'WINDOW')
            STATE[k] = None
    W = bpy.types.WindowManager
    for p in ("surfcore_check_rows", "surfcore_check_index", "surfcore_check_cols", "surfcore_check_summary",
              "surfcore_check_shown", "surfcore_check_sort", "surfcore_check_reverse"):
        if hasattr(W, p):
            delattr(W, p)
    bpy.utils.unregister_class(SURFCORE_OT_check_model)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
