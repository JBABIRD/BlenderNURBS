# SPDX-License-Identifier: GPL-3.0-or-later
"""Deviation and continuity diagnostics (Alias Locators > Deviation, Evaluate > Continuity).

Option names and defaults as read in Alias 2027 (alias_check/DIAGNOSTICS_2027.md).

    Curve to Curve       pick the curve to measure from, then the curve to measure to: min / max /
                         mean deviation locators and a comb (Length True / Projected, Modify Range;
                         Chain Select: each side the run of tangent curves of the picked one, joined exactly)
    Curve to Surface     pick the curve, then the surface (the surface's trim is respected)
    Surface to Surface   pick the surface to measure from, then the reference surface
    Surface Continuity   pick surfaces: every edge that meets another picked surface is checked
                         for G0 / G1 / G2 (Find) against the scene's tolerances; coloured marks
                         along the edge (green: as found, yellow: one level less, orange: G0 only,
                         red: gap), optional labels and comb
    Curve Continuity     pick curves: every pair of ends that meet is checked the same way

The results are locators (key `sc_locator`, kinds DEVIATION / CONTINUITY): they stay until
deleted (Delete Locators); the deviation locators, Gap Check's and Surface Continuity's are measured again when an input changes (key "live", as Alias'
locators), except a continuity check with Locator Persistence off, which the
next check replaces. Values are drawn in mm.
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from .measure import LOC_KEY

GREEN, YELLOW, ORANGE, RED = (0.2, 0.9, 0.3), (1.0, 0.9, 0.2), (1.0, 0.55, 0.1), (1.0, 0.2, 0.2)
COMB = (0.35, 0.75, 1.0)
MARK = (1.0, 0.8, 0.3)
PER_SPAN = 20          # samples per span (Alias' default 'Number Per Span' of the edge diagnostics)
SURF_CHECKS = 6        # Surface Continuity: Alias 2027.1 checks 5 points inside each span plus its ends
                       # (Construction Options' check points, prefs mo_tol_checkpoints 5)


def _sc():
    from . import sc
    return sc


def _mm(scene):
    from .units import mm_per_unit
    return mm_per_unit(scene)


# --------------------------------------------------------------------------- inputs

def face_of(ob):
    """(world surface tuple, trim loops in uv; [] = untrimmed)."""
    from . import surface_tuple
    from .importing import TRIM_KEY
    loops = []
    if TRIM_KEY in ob:
        try:
            loops = [[(float(p[0]), float(p[1])) for p in lp] for lp in json.loads(ob[TRIM_KEY])["loops"]]
        except (ValueError, KeyError, TypeError):
            loops = []
    return surface_tuple(ob, world=True), loops


def inside(loops, uv):
    """Even-odd test over all loops (vectorised over uv: (n, 2))."""
    uv = np.asarray(uv, dtype=float)
    if not loops:
        return np.ones(len(uv), dtype=bool)
    res = np.zeros(len(uv), dtype=bool)
    x, y = uv[:, 0], uv[:, 1]
    for lp in loops:
        if len(lp) < 3:
            continue
        P = np.asarray(lp, dtype=float)
        Q = np.roll(P, 1, axis=0)
        for (xi, yi), (xj, yj) in zip(P, Q):
            if yi == yj:
                continue
            cross = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / (yj - yi) + xi)
            res ^= cross
    return res


def _spans(knots, deg):
    inner = knots[deg:len(knots) - deg]
    return max(len(set(round(k, 12) for k in inner)) - 1, 1)


def surface_samples(S, loops, per_span=10, cap=80):
    """Grid points of a face inside its trim: (uv array, point array)."""
    from .surfedit import domain
    (u0, u1), (v0, v1) = domain(S)
    nu = min(max(_spans(S[2], S[0]) * per_span, 10), cap) + 1
    nv = min(max(_spans(S[3], S[1]) * per_span, 10), cap) + 1
    uu, vv = np.meshgrid(np.linspace(u0, u1, nu), np.linspace(v0, v1, nv), indexing="ij")
    uv = np.stack([uu.ravel(), vv.ravel()], axis=1)
    uv = uv[inside(loops, uv)]
    if not len(uv):
        return uv, np.zeros((0, 3))
    pts = np.array(_sc().surface_eval(S, [tuple(map(float, q)) for q in uv])[0])
    return uv, pts


def _project(pts, view):
    """Points moved along the view direction into the plane through the origin."""
    v = np.asarray(view, dtype=float)
    v = v / (np.linalg.norm(v) or 1.0)
    P = np.asarray(pts, dtype=float)
    return P - np.outer(P @ v, v)


# --------------------------------------------------------------------------- locators

def new_locator(context, kind, name, data, transient=False):
    if transient:
        for o in [o for o in context.scene.objects if LOC_KEY in o]:
            try:
                d = json.loads(o[LOC_KEY])
            except ValueError:
                continue
            if d.get("kind") == kind and d.get("transient"):
                bpy.data.objects.remove(o)
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = 'PLAIN_AXES'
    ob.empty_display_size = 1e-6
    ob.location = data["pts"][0]
    ob[LOC_KEY] = json.dumps({"kind": kind, "transient": transient, **data})
    context.collection.objects.link(ob)
    return ob


def _r(p):
    return [round(float(x), 9) for x in p]


def _comb(P, Q, d, length):
    """Whiskers from P toward Q, scaled so the longest is a tenth of `length`."""
    dmax = float(np.max(d)) if len(d) else 0.0
    if dmax <= 0 or length <= 0:
        return []
    k = 0.1 * length / dmax
    segs, tips = [], []
    for p, q, dd in zip(P, Q, d):
        v = q - p
        n = np.linalg.norm(v)
        tip = p + (v / n * dd * k if n > 0 else 0.0)
        segs.append([_r(p), _r(tip)])
        tips.append(tip)
    segs += [[_r(a), _r(b)] for a, b in zip(tips[:-1], tips[1:])]
    return segs


def deviation_data(context, P, Q, d, opts, extent, mean=None, minpair=None):
    """The locator data of a deviation: min / max / mean marks (lines from the measured point to its closest point),
    the comb, the summary. `mean`: the tool's own mean (else the samples' mean); `minpair`: (point on the first
    input, point on the second, distance), a smaller minimum found from the second input (Alias' minimum is the same
    both ways)."""
    mm = _mm(context.scene)
    i_max, i_min = int(np.argmax(d)), int(np.argmin(d))
    mean = float(np.mean(d)) if mean is None else float(mean)
    if minpair is not None and minpair[2] < d[i_min]:
        P = np.vstack([np.asarray(P, dtype=float), np.asarray(minpair[0], dtype=float)[None]])
        Q = np.vstack([np.asarray(Q, dtype=float), np.asarray(minpair[1], dtype=float)[None]])
        i_min = len(d)
        d = np.append(np.asarray(d, dtype=float), float(minpair[2]))
    marks, tags, segs = [], [], []
    items = []
    if opts.get("max", True):
        items.append(("Max", i_max))
    if opts.get("min", True):
        items.append(("Min", i_min))
    for tag, i in items:
        marks.append([_r(P[i]), _r(Q[i])])
        tags.append([_r(P[i]), f"{tag} {d[i] * mm:.4f}"])
    if opts.get("mean", False):
        i_mean = int(np.argmin(np.abs(d - mean)))
        tags.append([_r(P[i_mean]), f"Mean {mean * mm:.4f}"])
    if opts.get("comb", True):
        n = len(d) - (1 if minpair is not None and i_min == len(d) - 1 else 0)
        segs = _comb(P[:n], Q[:n], d[:n], extent * float(opts.get("comb_scale", 1.0)))
    summary = f"max {d[i_max] * mm:.4f} mm, min {d[i_min] * mm:.4f} mm, mean {mean * mm:.4f} mm"
    data = {"pts": [_r(P[i_max])], "label": "", "summary": summary,
            "segs": segs, "seg_color": list(COMB), "marks": marks, "tags": tags,
            "value": {"max": float(d[i_max] * mm), "min": float(d[i_min] * mm), "mean": mean * mm}}
    return data, summary


def deviation_locator(context, name, P, Q, d, opts, extent, transient=False, live=None, mean=None):
    """Locator with min / max / mean marks; `live` (tool, inputs, options) lets it be measured again when an input
    changes (remeasure)."""
    data, summary = deviation_data(context, P, Q, d, opts, extent, mean)
    if live is not None:
        data["live"] = live
    return new_locator(context, "DEVIATION", name, data, transient), summary


_GOLD = (5 ** 0.5 - 1) / 2


def _golden(f, lo, hi, it=60):
    """Minimum of f on [lo, hi] (golden section)."""
    a, b = lo, hi
    c, e = b - _GOLD * (b - a), a + _GOLD * (b - a)
    fc, fe = f(c), f(e)
    for _ in range(it):
        if fc < fe:
            b, e, fe = e, c, fc
            c = b - _GOLD * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, e, fe
            e = a + _GOLD * (b - a)
            fe = f(e)
    return (c, fc) if fc < fe else (e, fe)


def _golden_many(f, lo, hi, it=36):
    """The places of the minima of f (array in, array out) on several intervals at once."""
    a, b = np.array(lo, dtype=float), np.array(hi, dtype=float)
    c, e = b - _GOLD * (b - a), a + _GOLD * (b - a)
    fc, fe = f(c), f(e)
    for _ in range(it):
        left = fc < fe
        a, b = np.where(left, a, c), np.where(left, e, b)
        x = np.where(left, b - _GOLD * (b - a), a + _GOLD * (b - a))
        fx = f(x)
        c, fc, e, fe = np.where(left, x, e), np.where(left, fx, fe), np.where(left, c, x), np.where(left, fc, fx)
    return np.where(fc < fe, c, e)


def _refine_extremes(d, P, Q, params, at, box, only_min=False):
    """Alias measures the exact min and max (its Min/Max locators); the samples only find where they are. Refines
    the smallest and the largest sampled distance by a local search in the first input's parameter(s) (params: (n,)
    for a curve, (n, 2) for a surface; at(param) -> (p, q, distance) or None outside the trim; box(i) -> the
    search interval(s) around sample i) and writes the result into d, P, Q."""
    # Several starts (2026-12-15, alias_check/LOCATORS_2027.md, trimmed reference): the best sample can lie near
    # another trim corner than the extreme (a plate over a bump trimmed to a quadrilateral: 47.38 found, 47.80 exact,
    # Alias 47.81); up to STARTS samples at least a search box apart are refined and the best result kept.
    pr = np.asarray(params, dtype=float)
    todo = [(j, 1.0) for j in _starts(d, pr, box, 1.0)]
    if not only_min:
        todo += [(j, -1.0) for j in _starts(d, pr, box, -1.0)]
    best = {}
    for i, sign in todo:
        def f(x):
            r = at(x)
            return np.inf if r is None else sign * r[2]
        lo, hi = box(i)
        if np.ndim(params) == 1:
            x, fx = _golden(f, lo, hi)
        else:
            x, fx = _pattern(f, pr[i], np.asarray(lo, dtype=float), np.asarray(hi, dtype=float))
        if np.isfinite(fx) and (sign not in best or fx < best[sign][0]):
            best[sign] = (fx, x)
    for sign, (fx, x) in best.items():
        i = int(np.argmin(d)) if sign > 0 else int(np.argmax(d))
        if fx < sign * d[i]:                        # f = sign * distance: smaller is better
            p, q, dd = at(x)
            P[i], Q[i], d[i] = p, q, dd


STARTS = 3
_DIRS = np.stack([np.cos(np.linspace(0, 2 * np.pi, 16, endpoint=False)),
                  np.sin(np.linspace(0, 2 * np.pi, 16, endpoint=False))], axis=1)


def _starts(d, params, box, sign):
    """Indices of up to STARTS best samples (smallest sign * d), each outside the search box of those before."""
    out = []
    for j in np.argsort(sign * np.asarray(d, dtype=float)):
        j = int(j)
        x = params[j]
        if any(np.all(np.asarray(box(k)[0]) <= x) and np.all(x <= np.asarray(box(k)[1])) for k in out):
            continue
        out.append(j)
        if len(out) == STARTS:
            break
    return out


def _pattern(f, x, lo, hi):
    """Minimum of f in the box [lo, hi] from x: a pattern search along the axes; if it met the edge of the region
    where f is finite (off the trim, no perpendicular foot), a second search in 16 directions whose steps past that
    edge are cut back to it (bisection), so it slides along a slanted edge, where the extremes of a trimmed face
    often lie."""
    x = np.array(x, dtype=float)
    fx = f(x)
    x, fx, hit = _search(f, x, fx, lo, hi, _AXES, 0.5 * (hi - lo), slide=False)
    if hit:                                     # it met an edge: slide along it in 16 directions
        x, fx, _hit = _search(f, x, fx, lo, hi, _DIRS, 0.25 * (hi - lo), slide=True)
    return x, fx


_AXES = np.array([(1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)])


def _search(f, x, fx, lo, hi, dirs, step, slide):
    hit, rounds = False, 0
    while step.max() > (1e-9 if slide else 1e-10) and rounds < 500:     # touching shapes: it would creep on for minutes
        rounds += 1
        moved = False
        for dv in dirs:
            y = np.minimum(np.maximum(x + step * dv, lo), hi)
            fy = f(y)
            if not np.isfinite(fy) and np.isfinite(fx):
                hit = True
            if slide and not np.isfinite(fy) and np.isfinite(fx):
                a, b, fa = x, y, fx
                for _ in range(10):
                    m = 0.5 * (a + b)
                    fm = f(m)
                    if np.isfinite(fm):
                        a, fa = m, fm
                    else:
                        b = m
                y, fy = a, fa
            if fy < fx:
                x, fx, moved = y, fy, True
        if not moved:
            step = step * 0.5
    return x, fx, hit


def _curve_box(u, lo, hi):
    return lambda i: (u[max(i - 1, 0)] if i > 0 else lo, u[min(i + 1, len(u) - 1)] if i < len(u) - 1 else hi)


def _surface_box(S, uv):
    from .surfedit import domain
    (u0, u1), (v0, v1) = domain(S)
    gu = np.unique(uv[:, 0])
    gv = np.unique(uv[:, 1])
    du = (gu[1] - gu[0]) if len(gu) > 1 else (u1 - u0)
    dv = (gv[1] - gv[0]) if len(gv) > 1 else (v1 - v0)

    def box(i):
        u, v = uv[i]
        return (max(u - du, u0), max(v - dv, v0)), (min(u + du, u1), min(v + dv, v1))
    return box


CC_MEAN_POINTS = 41     # Alias' Curve to Curve mean: 41 points evenly by arc length over the range (alias_check/
                        # DIAGNOSTICS_2027.md: 12.0752 mm on a 116 mm curve, 41 points 12.07519)


def _cc_range(sc, a, b, t0, t1):
    """Alias' Curve to Curve range (2027.1): Start / End (fractions of the measured curve's domain) moved in to where
    the closest point on the other curve leaves that curve's ends, so every measured point has a perpendicular foot
    (Alias set Start 0.0571 itself and kept it when 0 was typed; the foot leaves the end at 0.0566 there)."""
    lo, hi = float(a[1][a[0]]), float(a[1][-a[0] - 1])
    blo, bhi = float(b[1][b[0]]), float(b[1][-b[0] - 1])
    eps = 1e-7 * (bhi - blo)

    def inner(tn):
        p = sc.curve_eval(a, lo + (hi - lo) * float(tn), 0)[0]
        f = float(sc.curve_closest(b, tuple(map(float, p)))[0])
        return blo + eps < f < bhi - eps
    ts = np.linspace(t0, t1, 201)
    ok = [inner(t) for t in ts]
    if not any(ok) or all(ok):
        return t0, t1

    def edge(x_out, x_in):
        for _ in range(50):
            m = 0.5 * (x_out + x_in)
            if inner(m):
                x_in = m
            else:
                x_out = m
        return x_in
    i0 = ok.index(True)
    i1 = len(ok) - 1 - ok[::-1].index(True)
    s0 = float(ts[i0]) if i0 == 0 else edge(ts[i0 - 1], ts[i0])
    s1 = float(ts[i1]) if i1 == len(ts) - 1 else edge(ts[i1 + 1], ts[i1])
    return s0, s1


def _cc_mean(sc, a, b, t0, t1, n=CC_MEAN_POINTS):
    """Alias' Curve to Curve mean: the distances at n points evenly by arc length over [t0, t1] of curve a."""
    lo, hi = float(a[1][a[0]]), float(a[1][-a[0] - 1])
    us = np.linspace(lo + (hi - lo) * t0, lo + (hi - lo) * t1, 2001)
    pts = np.array([sc.curve_eval(a, float(u), 0)[0] for u in us])
    acc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    if acc[-1] <= 0.0:
        return None
    uq = np.interp(np.linspace(0.0, acc[-1], n), acc, us)
    Pq = [tuple(map(float, sc.curve_eval(a, float(u), 0)[0])) for u in uq]
    res = sc.curve_closest_many(b, Pq)
    return float(np.mean(np.linalg.norm(np.array([r[1] for r in res]) - np.array(Pq), axis=1)))


def _feet(P, res):
    """Which closest points are perpendicular feet (the distance along the face normal there): Alias 2027.1's Min/Max
    locators (Curve to Surface, Surface to Surface; 2026-12-13 over the MCP) measure only those. A point beyond the
    face's trim or natural edge, whose closest point lies on that edge off the normal, is left out (a plate 5 mm above
    a reference trimmed or cut to part of it gave 5 / 5 where the closest-point distance reaches 40.3 mm; a plate only
    over the trimmed-away part gave no result)."""
    if len(P) == 1:                             # the same for the searches' single points, 50 000 a time: numpy's calls took most of it
        (x, y, z), (a, b, c), (l, m, n), h = map(float, P[0]), map(float, res[0][2]), map(float, res[0][4]), float(res[0][3])
        w = math.sqrt(l * l + m * m + n * n) or 1.0
        l, m, n, x, y, z = l / w, m / w, n / w, x - a, y - b, z - c
        s = x * l + y * m + z * n
        x, y, z = x - l * s, y - m * s, z - n * s
        return np.array([math.sqrt(x * x + y * y + z * z) <= 1e-7 + 1e-5 * h])
    P = np.asarray(P, dtype=float)
    Q = np.array([r[2] for r in res], dtype=float)
    N = np.array([r[4] for r in res], dtype=float)
    d = np.array([r[3] for r in res], dtype=float)
    R = P - Q
    nn = np.linalg.norm(N, axis=1)
    nn[nn == 0.0] = 1.0
    N = N / nn[:, None]
    tang = np.linalg.norm(R - N * np.sum(R * N, axis=1)[:, None], axis=1)
    size = float(np.ptp(P, axis=0).max()) if len(P) > 1 else 1.0
    return tang <= 1e-7 * max(size, 1e-9) + 1e-5 * d


def _curve_feet(sc, a, P, res):
    """Which closest points on curve a are perpendicular feet (the line to the point is normal to the curve)."""
    ok = []
    for p, r in zip(P, res):
        der = sc.curve_eval(a, float(r[0]), 1)
        q, t = np.array(der[0]), np.array(der[1])
        v = np.asarray(p, dtype=float) - q
        nt, nv = float(np.linalg.norm(t)), float(np.linalg.norm(v))
        ok.append(nt == 0.0 or nv == 0.0 or abs(float(np.dot(v, t))) / nt <= 1e-5 * nv + 1e-9)
    return np.array(ok, dtype=bool)


def _reverse_min(sc, first, Sb, lb):
    """Alias' Min/Max minimum is the same both ways (alias_check/LOCATORS_2027.md: S1 -> S2 and S2 -> S1 both
    85.906418): the second face's points with a perpendicular foot on the first object count too. first = ("S", S,
    loops) or ("C", curve). Returns (point on the first, point on the face, distance) of the smallest, or None."""
    uv, P = surface_samples(Sb, lb)
    if not len(P):
        return None
    P = np.asarray(P, dtype=float)

    def closest(pts):
        pts = [tuple(map(float, q)) for q in pts]
        if first[0] == "S":
            res = sc.face_closest_many(first[1], first[2], pts)
            return res, _feet(pts, res), [r[2] for r in res], [r[3] for r in res]
        res = sc.curve_closest_many(first[1], pts)
        Q = [r[1] for r in res]
        return res, _curve_feet(sc, first[1], pts, res), Q, [float(np.linalg.norm(np.array(q) - np.array(x)))
                                                             for q, x in zip(Q, pts)]
    _res, ok, Q, d = closest(P)
    if not ok.any():
        return None
    P, uv = P[ok], np.asarray(uv)[ok]
    Q = np.array(Q, dtype=float)[ok]
    d = np.array(d, dtype=float)[ok]

    def at(x):
        if not inside(lb, [x])[0]:
            return None
        p = np.array(sc.surface_eval(Sb, [(float(x[0]), float(x[1]))])[0][0])
        _r, o, q, dd = closest([p])
        if not o[0]:
            return None
        return p, np.array(q[0]), float(dd[0])
    _refine_extremes(d, P, Q, uv, at, _surface_box(Sb, uv), only_min=True)
    i = int(np.argmin(d))
    return Q[i], P[i], float(d[i])


def _set_min(opts, d, mp):
    """Keep the reverse minimum (point on the first input, point on the second, distance) when it is smaller."""
    if mp is not None and mp[2] < float(np.min(d)) - 1e-12:
        opts["_min"] = [[float(x) for x in mp[0]], [float(x) for x in mp[1]], float(mp[2])]


def measure(context, live):
    """A deviation from its spec: (P, Q, d, opts, extent) or a reason (str). live = {"tool": "CC" / "CS" / "SS",
    "inputs": [names], "opts": {...}, and for CC "length", "t0", "t1", "view", "chains"}."""
    from .curveedit import world
    obs = [bpy.data.objects.get(n) for n in live["inputs"]]
    if any(o is None for o in obs):
        return "an input is missing"
    tool, opts = live["tool"], dict(live["opts"])
    sc = _sc()
    if tool == "CC":
        from .trimedge import curve
        a, b = curve(obs[0].name, live["edge"]) if live.get("edge") else world(obs[0]), world(obs[1])   # (Fit Curve on a surface edge)
        if live.get("chains"):                       # Chain Select: each side a run of tangent curves, joined exactly
            a, b = (_chain_curve(sc, ch) for ch in live["chains"])
            if a is None or b is None:
                return "a chain lost a curve or no longer runs on end to end"
        t0, t1 = live.get("t0", 0.0), live.get("t1", 1.0)
        if live.get("length") != "PROJECTED" and live.get("feet", False):
            t0, t1 = _cc_range(sc, a, b, t0, t1)  # Alias: only where the foot on the other curve is inside it
            opts["_range"] = [t0, t1]
        u, P = curve_samples(a, t0, t1)
        ext = _length(P)
        if live.get("length") == "PROJECTED":
            view = tuple(live["view"])
            bp = (b[0], b[1], [tuple(map(float, p)) for p in _project(b[2], view)], b[3])
            res = sc.curve_closest_many(bp, [tuple(map(float, p)) for p in _project(P, view)])
            Q = np.array([sc.curve_eval(b, float(r[0]), 0)[0] for r in res])
            d = np.linalg.norm(_project(Q, view) - _project(P, view), axis=1)

            def at(t):
                p = np.array(sc.curve_eval(a, float(t), 0)[0])
                tb = sc.curve_closest(bp, tuple(map(float, _project([p], view)[0])))[0]
                q = np.array(sc.curve_eval(b, float(tb), 0)[0])
                return p, q, float(np.linalg.norm(_project([q], view)[0] - _project([p], view)[0]))
        else:
            res = sc.curve_closest_many(b, [tuple(map(float, p)) for p in P])
            Q = np.array([r[1] for r in res])
            d = np.linalg.norm(Q - P, axis=1)

            def at(t):
                p = np.array(sc.curve_eval(a, float(t), 0)[0])
                q = np.array(sc.curve_closest(b, tuple(map(float, p)))[1])
                return p, q, float(np.linalg.norm(q - p))
            if live.get("feet", False):
                opts["_mean"] = _cc_mean(sc, a, b, t0, t1)
        u = np.asarray(u, dtype=float)
        _refine_extremes(d, P, Q, u, at, _curve_box(u, u[0], u[-1]))
        return P, Q, d, opts, ext
    if tool == "MS" and not live.get("verts") and len(obs[0].data.polygons):
        res = surface_to_mesh(*face_of(obs[1]), obs[0])
        if res is None:
            return f"{obs[0].name} does not lie over {obs[1].name}"
        P, Q = res
        return P, Q, np.linalg.norm(Q - P, axis=1), opts, float(np.linalg.norm(np.ptp(P, axis=0)))
    if tool == "MS":                                 # points without faces (or some of a mesh's): to the trimmed surface
        P, _kind = object_samples(obs[0])
        if live.get("verts"):                        # only these vertices ([first, count, ...])
            r = live["verts"]
            keep = np.concatenate([np.arange(a, a + n) for a, n in zip(r[::2], r[1::2])])
            P = P[keep[keep < len(P)]]
        if len(P) > live.get("most", 20000):         # thin a dense scan evenly
            P = P[np.linspace(0, len(P) - 1, live.get("most", 20000)).astype(int)]
        if not len(P):
            return f"{obs[0].name} has no vertices"
        S, loops = face_of(obs[1])
        res = sc.face_closest_many(S, loops, [tuple(map(float, p)) for p in P])
        Q = np.array([r[2] for r in res])
        d = np.array([r[3] for r in res])
        return P, Q, d, opts, float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    if tool == "SM":                                 # Mesh Collar's Show Surface Deviation: the surface to the mesh(es)
        from .devmap import _reference_data
        S = face_of(obs[0])[0]
        us, vs = (np.unique(np.concatenate([np.linspace(a, b, 13) for a, b in zip(K[p:-p - 1], K[p + 1:-p]) if b > a]))
                  for p, K in ((S[0], S[2]), (S[1], S[3])))
        P = np.array(sc.surface_eval(S, [(float(a), float(b)) for a in us for b in vs])[0], dtype=float)
        trees = [r[1] for r in _reference_data([o.name for o in obs[1:]])]
        if not trees:
            return "there is no mesh to measure to"
        hits = [min((t.find_nearest(p) for t in trees), key=lambda h: h[3]) for p in P]
        return P, np.array([tuple(h[0]) for h in hits]), np.array([h[3] for h in hits]), opts, float(np.linalg.norm(np.ptp(P, axis=0)))
    if tool == "QS":                                 # Surface From Mesh's Deviation Check: the surface's lines to the mesh
        from .meshfit import deviation_lines
        res = deviation_lines(obs[0], obs[1], live.get("faces"), int(opts.get("samples", 25)), bool(opts.get("swap")))
        if res is None:
            return f"{obs[1].name} does not lie over {obs[0].name}"
        P, Q, opts["_rows"] = res
        return P, Q, np.linalg.norm(Q - P, axis=1), opts, float(np.linalg.norm(np.ptp(P, axis=0)))
    if tool == "CS":
        a = world(obs[0])
        u, P = curve_samples(a)
        S, loops = face_of(obs[1])
        res = sc.face_closest_many(S, loops, [tuple(map(float, p)) for p in P])
        ext = _length(P)
        ok = _feet(P, res)                            # as Alias: only points with a perpendicular foot on the face
        if not ok.any():
            return f"no point of {obs[0].name} lies over {obs[1].name} (no perpendicular foot)"
        u_all, idx = np.asarray(u, dtype=float), np.nonzero(ok)[0]
        P, u = np.asarray(P, dtype=float)[ok], u_all[ok]
        res = [r for r, o in zip(res, ok) if o]
        Q, d = np.array([r[2] for r in res]), np.array([r[3] for r in res])

        def at(t):
            p = np.array(sc.curve_eval(a, float(t), 0)[0])
            r = sc.face_closest_many(S, loops, [tuple(map(float, p))])[0]
            if not _feet([p], [r])[0]:
                return None
            return p, np.array(r[2]), float(r[3])
        box_all = _curve_box(u_all, u_all[0], u_all[-1])   # the search may go past the last sample with a foot
        _refine_extremes(d, P, Q, u, at, lambda i: box_all(int(idx[i])))
        _set_min(opts, d, _reverse_min(sc, ("C", a), S, loops))
        return P, Q, d, opts, ext
    Sa, la = face_of(obs[0])
    uv, P = surface_samples(Sa, la)
    if not len(P):
        return f"no points inside the trim of {obs[0].name}"
    Sb, lb = face_of(obs[1])
    res = sc.face_closest_many(Sb, lb, [tuple(map(float, p)) for p in P])
    ext = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    ok = _feet(P, res)                                # as Alias: only points with a perpendicular foot on the face
    if not ok.any():
        return f"no point of {obs[0].name} lies over {obs[1].name} (no perpendicular foot)"
    P, uv = np.asarray(P, dtype=float)[ok], np.asarray(uv)[ok]
    res = [r for r, o in zip(res, ok) if o]
    Q = np.array([r[2] for r in res])
    d = np.array([r[3] for r in res])

    def at(x):
        if not inside(la, [x])[0]:
            return None
        p = np.array(sc.surface_eval(Sa, [(float(x[0]), float(x[1]))])[0][0])
        r = sc.face_closest_many(Sb, lb, [tuple(map(float, p))])[0]
        if not _feet([p], [r])[0]:
            return None
        return p, np.array(r[2]), float(r[3])
    _refine_extremes(d, P, Q, uv, at, _surface_box(Sa, uv))
    _set_min(opts, d, _reverse_min(sc, ("S", Sa, la), Sb, lb))
    return P, Q, d, opts, ext


def _surface_comb(data, P, Q, d, ext):
    """Surface to Surface: whiskers at the grid points, scaled to the part (a comb over a grid is not readable)."""
    dmax = float(d.max())
    if dmax > 0:
        k = 0.1 * ext / dmax
        data["segs"] = [[_r(p), _r(p + (q - p) / (np.linalg.norm(q - p) or 1.0) * dd * k)]
                        for p, q, dd in zip(P, Q, d)]


TOOTH = (0.25, 1.0, 0.55)          # Alias' comb teeth (green)
OUTLINE = (1.0, 0.0, 1.0)          # the comb outline, and teeth outside the radius limits (magenta)
LINE_SCALE_MM2 = 100.0             # Auto Scale of a straight curve (1 cm^2 in Alias' units)
RADIUS_CAP_MM = 1.0e4              # radius teeth of straight samples (Alias draws them to infinity)


def _domain(crv):
    p, kn = crv[0], crv[1]
    return float(kn[p]), float(kn[len(kn) - p - 1])


def _golden_max(f, a, b, it=40):
    """The argument of the maximum of f in [a, b] (golden section)."""
    g = 0.6180339887498949
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(c), f(d)
    for _ in range(it):
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    return 0.5 * (a + b)


def _kappa_extreme(crv, u0, u1, sign=1.0, per_span=32):
    """(parameter, curvature) of the largest (sign 1) or smallest (sign -1) curvature in [u0, u1]: dense samples,
    then a golden-section refinement around the best one (ends included)."""
    from .measure import curvature_at
    kn = crv[1]
    spans = 1 + sum(1 for x in sorted(set(float(v) for v in kn)) if u0 < x < u1)
    u = np.linspace(u0, u1, per_span * spans + 1)
    k = np.array([curvature_at(crv, x)[0] for x in u])
    i = int(np.argmax(sign * k))
    lo, hi = u[max(i - 1, 0)], u[min(i + 1, len(u) - 1)]
    t = _golden_max(lambda x: sign * curvature_at(crv, x)[0], lo, hi)
    kt = curvature_at(crv, t)[0]
    return (t, kt) if sign * kt >= sign * k[i] else (float(u[i]), float(k[i]))


def comb_auto_scale(crvs, mm):
    """Alias' Auto Scale of Curve Curvature (measured in Alias 2027.1, alias_check/CURVE_CURVATURE_2027.md): the
    curves picked together share one scale S (scene units^2): the smallest of 0.25 * the largest extent of a
    curve's CV box / its largest curvature; a straight curve counts as 100 mm^2. A curvature tooth is curvature * S."""
    best = None
    for crv in crvs:
        u0, u1 = _domain(crv)
        kmax = _kappa_extreme(crv, u0, u1)[1]
        if kmax < 1e-12:
            s = LINE_SCALE_MM2 / mm ** 2
        else:
            pts = np.asarray(crv[2], dtype=float)[:, :3]
            s = 0.25 * float(np.ptp(pts, axis=0).max()) / kmax
        best = s if best is None else min(best, s)
    return best


def _inflections(crv, u):
    """Parameters where the curve's bending turns over (the binormal d1 x d2 flips between samples), bisected."""
    sc = _sc()

    def bn(x):
        d = sc.curve_eval(crv, float(x), 2)
        return np.cross(np.array(d[1], dtype=float), np.array(d[2], dtype=float))

    out = []
    prev = bn(u[0])
    for a, b in zip(u[:-1], u[1:]):
        cur = bn(b)
        if np.linalg.norm(prev) > 1e-12 and np.linalg.norm(cur) > 1e-12 and np.dot(prev, cur) < 0:
            ref, lo, hi = prev, a, b
            for _ in range(50):
                m = 0.5 * (lo + hi)
                if np.dot(bn(m), ref) > 0:
                    lo = m
                else:
                    hi = m
            out.append(0.5 * (lo + hi))
        if np.linalg.norm(cur) > 1e-12:
            prev = cur
    return out


def _fmt_r(v):
    s = f"{v:.3f}".rstrip("0")
    return s + "0" if s.endswith(".") else s


def torsion_at(crv, u):
    """(torsion, point, unit binormal) of a world curve at parameter u; torsion 0 and binormal None where the curve
    is straight."""
    import sys
    sc = sys.modules[__package__].sc
    d = [np.array(x, dtype=float) for x in sc.curve_eval(crv, float(u), 3)]
    while len(d) < 4:
        d.append(np.zeros(3))
    c = np.cross(d[1], d[2])
    n2 = float(c @ c)
    if n2 < 1e-24 * max(float(d[1] @ d[1]), 1e-300) ** 3:
        return 0.0, d[0], None
    return float(c @ d[3]) / n2, d[0], c / np.sqrt(n2)


def _along_normals(ob, P, dirs):
    """Surface Relative: the normals of the curve on surface's surface at the points P, each on the side its tooth would lie on (dirs); a
    curve that bends only within the surface: the geometric normal."""
    sc, host = _sc(), bpy.data.objects.get(json.loads(ob["sc_cos"]).get("surface", ""))
    if host is None or "sc_surface" not in host:
        return dirs
    S = face_of(host)[0]
    uv = [sc.surface_closest(S, tuple(map(float, p)))[:2] for p in P]
    N = np.array(sc.surface_eval(S, uv)[1], dtype=float)
    side = np.array([0.0 if d is None else float(d @ n) for d, n in zip(dirs, N)])
    return [n if s > -1e-6 else -n for n, s in zip(N, side)]


def curvature_data(context, live):
    """Curve Curvature locator data, as Alias 2027.1 draws it: Samples intervals evenly in the curve's parameter
    (over the range when Modify Range is on), teeth on the convex side (Invert Comb: the other) as long as
    curvature * S (Radius: 100 mm^2 * radius / S; Unit Normal: S / 10 mm), S the Auto Scale shared by the curves
    picked together; green teeth and a magenta outline (Display), Start / End labels; teeth whose radius lies
    outside the limits magenta (Show Radius Limit); min R / max R labels and inflection points on request."""
    from .curveedit import world
    from .measure import curvature_at
    ob = bpy.data.objects.get(live["inputs"][0])
    if ob is None:
        return "the curve is missing"
    o = live["opts"]
    crv = world(ob)
    mm = _mm(context.scene)
    plot = o.get("plot") or (o.get("display") if o.get("display") in ("CURVATURE", "RADIUS") else "CURVATURE")
    show = o.get("show", "COMB_OUTLINE")
    a, b = _domain(crv)
    t0, t1 = (o.get("start", 0.0), o.get("end", 1.0)) if o.get("modify_range", True) else (0.0, 1.0)
    n = max(1, int(o.get("samples", 20)))
    u = a + (b - a) * np.linspace(t0, t1, n + 1)
    if o.get("auto", True):
        group = [bpy.data.objects.get(x) for x in o.get("group", [ob.name])]
        crvs = [world(g) for g in group if g is not None and g is not ob] + [crv]
        S = comb_auto_scale(crvs, mm)
    else:
        S = LINE_SCALE_MM2 / mm ** 2 * float(o.get("scale", 1.0))
    ks, P, dirs = [], [], []
    for ui in u:
        kk, p, c = curvature_at(crv, ui)
        ks.append(kk)
        P.append(p)
        dirs.append(None if c is None else (p - c) / np.linalg.norm(p - c))
    ks, P = np.array(ks), np.array(P)
    taus = None
    if plot == "TORSION":                 # teeth along the binormal, as long as the torsion (signed)
        tb = [torsion_at(crv, ui) for ui in u]
        taus = np.array([t[0] for t in tb])
        dirs = [t[2] for t in tb]
        if o.get("auto", True):
            ext = float(np.ptp(np.array(crv[2], dtype=float), axis=0).max())
            tm = float(np.abs(taus).max())
            S = 0.25 * ext / tm if tm > 1e-12 else 0.0
        ks = np.abs(taus)
    if o.get("surface_relative", False) and "sc_cos" in ob and plot != "TORSION":
        dirs = _along_normals(ob, P, dirs)
    valid = [i for i, d in enumerate(dirs) if d is not None]
    for i, d in enumerate(dirs):                          # straight samples take the nearest curved one's side
        if d is None:
            dirs[i] = dirs[min(valid, key=lambda j: abs(j - i))] if valid else np.zeros(3)
    sgn = -1.0 if o.get("invert", False) else 1.0
    if plot == "TORSION":
        L = taus * S                       # signed: negative torsion points the tooth the other way
    elif plot == "RADIUS":
        R = np.where(ks > 1e-12, 1.0 / np.maximum(ks, 1e-300), np.inf)
        L = LINE_SCALE_MM2 * np.minimum(R, RADIUS_CAP_MM / mm) / (S * mm ** 2)
    elif plot == "NORMAL":
        L = np.full(len(ks), S * mm / 10.0) if valid else np.zeros(len(ks))
    else:
        L = ks * S
    if o.get("cutoff_on", False):                          # Enable Comb Cutoff: no tooth longer than the Cutoff Value
        top = max(float(o.get("cutoff", 0.1)), 0.0) * 1000.0 / mm
        L = np.clip(L, -top, top)
    tips = [p + sgn * d * li for p, d, li in zip(P, dirs, L)]
    out = []
    if o.get("threshold", False):
        lo, hi = o.get("min_radius", 0.0003) * 1000.0, o.get("max_radius", 10.0) * 1000.0       # mm
        out = [i for i in range(len(P)) if not (lo <= (1.0 / ks[i] * mm if ks[i] > 1e-12 else np.inf) <= hi)]
    teeth_in, teeth_out, outline = [], [], []
    if show in ("COMB_OUTLINE", "COMB"):
        for i, (p, t) in enumerate(zip(P, tips)):
            (teeth_out if i in out else teeth_in).append([_r(p), _r(t)])
    if show in ("COMB_OUTLINE", "OUTLINE"):
        outline = [[_r(p), _r(q)] for p, q in zip(tips[:-1], tips[1:])]
    data = {"pts": [_r(P[0])], "label": "", "segs": teeth_in, "seg_color": list(TOOTH),
            "seg_sets": [[list(OUTLINE), outline + teeth_out]], "marks": [], "tags": [[_r(P[0]), "Start"],
                                                                                    [_r(P[-1]), "End"]]}
    u0, u1 = float(u[0]), float(u[-1])
    tk, kmax = _kappa_extreme(crv, min(u0, u1), max(u0, u1))
    infl = _inflections(crv, u)
    rmin = 1.0 / kmax * mm if kmax > 1e-12 else None
    if o.get("show_min_radius", False) and rmin is not None:
        p = curvature_at(crv, tk)[1]
        data["marks"].append([_r(p), _r(p)])
        data["tags"].append([_r(p), f"min R = {_fmt_r(rmin)}"])
    if o.get("show_max_radius", False):
        if infl or kmax <= 1e-12:
            tx, txt = (infl[0] if infl else u0), "max R = infinite"
        else:
            tx, kmin = _kappa_extreme(crv, min(u0, u1), max(u0, u1), sign=-1.0)
            txt = "max R = infinite" if kmin <= 1e-12 else f"max R = {_fmt_r(1.0 / kmin * mm)}"
        p = curvature_at(crv, tx)[1]
        data["marks"].append([_r(p), _r(p)])
        data["tags"].append([_r(p), txt])
    if o.get("inflection", False):
        data["dots"] = [[_r(curvature_at(crv, x)[1]), [1.0, 0.1, 0.1]] for x in infl]
    if rmin is not None:
        summary = f"min radius {rmin:.4f} mm, max curvature {kmax / mm:.6f} 1/mm"
    else:
        summary = "straight (curvature 0)"
    if taus is not None:
        summary += f", max torsion {float(np.abs(taus).max()) / mm:.6f} 1/mm"
    if infl:
        summary += f", {len(infl)} inflection point(s)"
    if o.get("threshold", False):
        summary += f", {len(out)} sample(s) outside {lo:g} .. {hi:g} mm"
    data["summary"] = summary
    data["value"] = {"min_radius": rmin, "samples": len(P), "outside": len(out), "scale_mm2": S * mm ** 2,
                     "inflections": len(infl), "teeth": [float(x) * mm for x in L],
                     **({"torsion": [float(x) / mm for x in taus]} if taus is not None else {})}
    data["live"] = live
    return data, summary


def plane_of(context, plane_name=None):
    """(origin, unit normal, label) of the plane Object to Plane measures to: the named construction plane object
    (its local Z), else the set construction plane, else the ground plane (world XY)."""
    from .evaluate import CPLANE_KEY
    ob = bpy.data.objects.get(plane_name) if plane_name else None
    if ob is not None:
        M = ob.matrix_world
        n = np.array(M.to_3x3() @ __import__("mathutils").Vector((0, 0, 1)), dtype=float)
        return np.array(M.translation, dtype=float), n / (np.linalg.norm(n) or 1.0), ob.name
    if CPLANE_KEY in context.scene:
        M = np.array(context.scene[CPLANE_KEY], dtype=float).reshape(4, 4)
        n = M[:3, 2]
        return M[:3, 3], n / (np.linalg.norm(n) or 1.0), "construction plane"
    return np.zeros(3), np.array([0.0, 0.0, 1.0]), "ground plane"


MESH_SURFACE_STEPS = 20


def mesh_surface_grid(S):
    """Alias' sample points of Mesh to Surface (alias_check/DIAGNOSTICS_2027.md): (us, vs), evenly spaced along the surface's
    middle lines; 20 steps along the shorter direction, int(20 short / long) along the longer one."""
    sc = _sc()
    dom = [(float(S[2][S[0]]), float(S[2][-S[0] - 1])), (float(S[3][S[1]]), float(S[3][-S[1] - 1]))]
    lines = []
    for k in (0, 1):
        t = np.unique(np.concatenate([np.linspace(a, b, 65) for a, b in zip(S[2 + k], S[2 + k][1:]) if b > a]))
        t = t[(t >= dom[k][0]) & (t <= dom[k][1])]
        mid = sum(dom[1 - k]) / 2
        P = np.array(sc.surface_eval(S, [(float(x), mid) if k == 0 else (mid, float(x)) for x in t])[0])
        lines.append((t, np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]))
    L = [s[-1] for _t, s in lines]
    n = [max(1, int(MESH_SURFACE_STEPS * min(L) / x + 1e-9)) if x > 0.0 else 1 for x in L]
    return [np.interp(np.linspace(0.0, s[-1], m + 1), s, t) for (t, s), m in zip(lines, n)]


def surface_to_mesh(S, loops, ob):
    """Alias' Mesh to Surface: (points on the surface, the mesh's closest points to them), or None. Samples whose closest point is
    on the mesh's border do not count; on a trimmed surface only those inside the trim (this not compared with Alias)."""
    from mathutils.bvhtree import BVHTree
    sc = _sc()
    us, vs = mesh_surface_grid(S)
    uv = np.array([(u, v) for u in us for v in vs])
    if loops:
        uv = uv[inside(loops, uv)]
    if not len(uv):
        return None
    P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0], dtype=float)
    me = ob.data
    M = np.array(ob.matrix_world)
    V = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    me.calc_loop_triangles()
    T = np.empty(3 * len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("vertices", T)
    T = T.reshape(-1, 3)
    o = P.mean(axis=0)                                # (the tree works in single precision)
    tree = BVHTree.FromPolygons((V - o).tolist(), T.tolist())
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1).astype(np.int64)
    key = E[:, 0] * len(V) + E[:, 1]
    _k, inv, count = np.unique(key, return_inverse=True, return_counts=True)
    rim = (count[inv.ravel()] == 1).reshape(3, -1).T           # per triangle: its edges 01, 12, 20 on the border
    on_rim = np.zeros(len(V), bool)
    on_rim[E[count[inv.ravel()] == 1]] = True
    keep, Q = [], []
    for i, p in enumerate(P):
        f = tree.find_nearest((p - o).tolist())[2]
        if f is None:
            continue
        tri = V[T[f]]
        q, w = _closest_in_triangle(p, tri)
        zero = w < 1e-9
        if zero.sum() >= 2:                            # at a corner
            border = on_rim[T[f][int(np.argmax(w))]]
        else:
            border = zero.any() and rim[f][(int(np.argmax(zero)) + 1) % 3]     # weight 0 of corner c: on the edge c+1, c+2
        if not border:
            keep.append(i)
            Q.append(q)
    return (P[keep], np.array(Q)) if keep else None


def _closest_in_triangle(p, tri):
    """(closest point to p in a triangle, its weights)."""
    a, b, c = tri
    G = np.array([b - a, c - a])
    N = G @ G.T
    best = None
    if np.linalg.det(N) > 0.0:
        s, t = np.linalg.solve(N, G @ (p - a))
        if s >= 0.0 and t >= 0.0 and s + t <= 1.0:
            return a + s * G[0] + t * G[1], np.array([1.0 - s - t, s, t])
    for i in range(3):
        j = (i + 1) % 3
        d = tri[j] - tri[i]
        f = min(1.0, max(0.0, float((p - tri[i]) @ d) / max(float(d @ d), 1e-300)))
        q = tri[i] + f * d
        r = float(np.linalg.norm(p - q))
        if best is None or r < best[0]:
            w = np.zeros(3)
            w[i], w[j] = 1.0 - f, f
            best = (r, q, w)
    return best[1], best[2]


def object_samples(ob):
    """World sample points of a curve, surface (inside its trim) or mesh; (points, comb kind 'CURVE' / 'GRID')."""
    from . import is_surface
    from .curveedit import world
    from .curves import is_sc_curve
    if is_sc_curve(ob):
        return curve_samples(world(ob))[1], "CURVE"
    if is_surface(ob):
        S, loops = face_of(ob)
        return surface_samples(S, loops)[1], "GRID"
    if ob.type == 'MESH':
        M = np.array(ob.matrix_world)
        V = np.array([v.co[:] for v in ob.data.vertices], dtype=float)
        return (V @ M[:3, :3].T + M[:3, 3]) if len(V) else V, "GRID"
    return np.zeros((0, 3)), "GRID"


PLANE_MEAN_POINTS = 11      # Alias' Object to Plane mean: 11 points evenly in each parameter (alias_check/
                            # OBJECT_TO_PLANE_2027.md: a line z -5 .. 15 gives 6.6364, not the length mean 6.25)


def _plane_mean(ob, o, n):
    """Alias' mean distance to the plane: curves at 11 parameters evenly over the curve, surfaces on the 11 x 11
    parameter grid inside the trim; meshes (not compared with Alias) over their vertices. None = the samples' mean."""
    from . import is_surface
    from .curveedit import world
    from .curves import is_sc_curve
    if is_sc_curve(ob):
        crv = world(ob)
        k = crv[1]
        t = np.linspace(k[crv[0]], k[len(k) - crv[0] - 1], PLANE_MEAN_POINTS)
        P = np.array([_sc().curve_eval(crv, float(x), 0)[0] for x in t])
    elif is_surface(ob):
        S, loops = face_of(ob)
        P = surface_samples(S, loops, per_span=PLANE_MEAN_POINTS - 1, cap=PLANE_MEAN_POINTS - 1)[1]
    else:
        return None
    return float(np.mean(np.abs((P - o) @ n))) if len(P) else None


def _plane_curve_extremes(ob, P, sd, o, n):
    """The exact min and max of a curve's distance to the plane (Alias: 0 where the curve crosses it), put in place
    of the nearest samples."""
    from .curveedit import world
    crv = world(ob)
    U = curve_samples(crv)[0]
    if len(U) != len(P) or len(P) < 2:
        return P, sd
    P, sd = P.copy(), sd.copy()
    f = lambda t: float((np.array(_sc().curve_eval(crv, float(t), 0)[0]) - o) @ n)
    cross = np.nonzero(sd[:-1] * sd[1:] <= 0.0)[0]
    if len(cross):                              # crosses the plane: bisect the first crossing to 0
        i = int(cross[0])
        a, b, fa = U[i], U[i + 1], sd[i]
        for _ in range(60):
            m = 0.5 * (a + b)
            fm = f(m)
            if (fm <= 0.0) == (fa <= 0.0):
                a, fa = m, fm
            else:
                b = m
        t = 0.5 * (a + b)
        j = i if abs(sd[i]) <= abs(sd[i + 1]) else i + 1
        P[j], sd[j] = np.array(_sc().curve_eval(crv, float(t), 0)[0]), f(t)
    idx =[(int(np.argmax(np.abs(sd))), -1.0)]
    if not len(cross):
        idx.append((int(np.argmin(np.abs(sd))), 1.0))
    for i, sign in idx:
        lo, hi = U[max(i - 1, 0)], U[min(i + 1, len(U) - 1)]
        t, _v = _golden(lambda x: sign * abs(f(x)), lo, hi)
        for cand in (lo, hi):                   # the ends of the range (a curve end is often the extreme)
            if sign * abs(f(cand)) < sign * abs(f(t)):
                t = cand
        if sign * abs(f(t)) < sign * abs(sd[i]):
            P[i], sd[i] = np.array(_sc().curve_eval(crv, float(t), 0)[0]), f(t)
    return P, sd


def to_plane_data(context, live):
    """Object to Plane: distances of the object's samples to the plane, min / max / mean, comb."""
    ob = bpy.data.objects.get(live["inputs"][0])
    if ob is None:
        return "the object is missing"
    P, comb_kind = object_samples(ob)
    if not len(P):
        return f"nothing to measure on {ob.name}"
    o, n, label = plane_of(context, live.get("plane"))
    sd = (P - o) @ n
    mean = _plane_mean(ob, o, n)
    if comb_kind == "CURVE":
        P, sd = _plane_curve_extremes(ob, P, sd, o, n)
    Q = P - np.outer(sd, n)
    d = np.abs(sd)
    opts = dict(live["opts"])
    ext = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    comb = opts.get("comb", True)
    if comb_kind == "GRID":
        opts["comb"] = False
    data, summary = deviation_data(context, P, Q, d, opts, _length(P) if comb_kind == "CURVE" else ext, mean=mean)
    if comb_kind == "GRID" and comb:
        _surface_comb(data, P, Q, d, ext)
    data["summary"] = summary = f"{summary} (to the {label})"
    data["live"] = live
    return data, summary


def to_plane_samples(context, live):
    """(points, their feet on the plane, distances) of an Object to Plane locator, or a reason (str)."""
    ob = bpy.data.objects.get(live["inputs"][0])
    if ob is None:
        return "the object is missing"
    P, kind = object_samples(ob)
    if not len(P):
        return f"nothing to measure on {ob.name}"
    o, n, _label = plane_of(context, live.get("plane"))
    sd = (P - o) @ n
    if kind == "CURVE":
        P, sd = _plane_curve_extremes(ob, P, sd, o, n)
    return P, P - np.outer(sd, n), np.abs(sd)


def measured(context, live):
    """(data, summary) of a deviation spec, or a reason (str)."""
    if live["tool"] == "CURV":
        return curvature_data(context, live)
    if live["tool"] == "PLANE":
        return to_plane_data(context, live)
    if live["tool"] == "ANG":
        from .angdev import angular_data
        return angular_data(context, live)
    if live["tool"] in ("CONT", "GAP"):
        obs = [bpy.data.objects.get(n) for n in live["inputs"]]
        if any(o is None for o in obs):
            return "an input is gone"
        data = gap_data(context, live) if live["tool"] == "GAP" else continuity_data(context, obs, **live["opts"]) or "the surfaces do not meet"
        if not isinstance(data, str):
            data["live"] = live
        return data if isinstance(data, str) else (data, data["summary"])
    res = measure(context, live)
    if isinstance(res, str):
        return res
    P, Q, d, opts, ext = res
    mean, rng, mp = opts.pop("_mean", None), opts.pop("_range", None), opts.pop("_min", None)
    rows = opts.pop("_rows", None)
    comb = opts.get("comb", True)
    if live["tool"] in ("SS", "MS", "QS", "SM"):
        opts["comb"] = False
    data, summary = deviation_data(context, P, Q, d, opts, ext, mean=mean, minpair=mp)
    if rng is not None:
        data["range"] = [round(float(x), 6) for x in rng]
    if live["tool"] in ("SS", "MS") and comb:
        _surface_comb(data, P, Q, d, ext * float(opts.get("comb_scale", 1.0)))
    elif rows is not None and comb:                  # a comb along each line, its tips joined
        _surface_comb(data, P, Q, d, ext * float(opts.get("comb_scale", 1.0)))
        tips = [s[1] for s in data["segs"]]
        data["segs"] += [[tips[i], tips[i + 1]] for i in range(len(tips) - 1) if rows[i + 1] == rows[i]]
    data["live"] = live
    return data, summary


_known = {}                                 # {locator: what it was measured from, its text}: see _stands


def _from(context, live):
    """What a deviation between two Surfcore objects is worked out from (None: other inputs, which are always measured again)."""
    from . import is_surface
    from .curveedit import world
    from .curves import is_sc_curve
    obs = [bpy.data.objects.get(n) for n in live.get("inputs", [])]
    if live["tool"] not in ("SS", "CS", "CC", "CONT", "GAP") or live.get("chains") or live.get("edge") or any(o is None or not (is_surface(o) or is_sc_curve(o)) for o in obs):
        return None
    return json.dumps(live), _mm(context.scene), [hash(repr(face_of(o) if is_surface(o) else world(o))) for o in obs]


def _stands(context, ob, live):
    """The locator holds what it was measured last and its inputs are the same: a tool that has just made both does not measure twice."""
    known = _known.get(ob.name)
    return known is not None and known[1] == ob[LOC_KEY] and known[0] == _from(context, live)


def _note(context, ob, live):
    known = _from(context, live)
    if known is None:
        _known.pop(ob.name, None)
    else:
        _known[ob.name] = known, ob[LOC_KEY]


def make_deviation(context, name, live, kind="DEVIATION"):
    """A live deviation (or curvature) locator. Returns (object, summary) or (None, reason)."""
    res = measured(context, live)
    if isinstance(res, str):
        return None, res
    data, summary = res
    ob = new_locator(context, kind, name, data)
    _note(context, ob, live)
    return ob, summary


def remeasure(context, ob):
    """Measure a live deviation locator again (an input moved or changed)."""
    try:
        old = json.loads(ob[LOC_KEY])
    except (ValueError, KeyError):
        return
    live = old.get("live")
    if not live or _stands(context, ob, live):
        return
    res = measured(context, live)
    if isinstance(res, str):
        old["summary"] = f"(not measured: {res})"
        if live["tool"] in ("CONT", "GAP"):              # (nothing left of the old place; they come back when the surfaces do)
            old.update({k: [] for k in ("dots", "tags", "segs", "marks") if k in old})
            old.pop("table", None)
        ob[LOC_KEY] = json.dumps(old)
        return
    data, _summary = res
    data = {"kind": old.get("kind", "DEVIATION"), "transient": old.get("transient", False), **data}
    ob[LOC_KEY] = json.dumps(data)
    ob.location = data["pts"][0]
    _note(context, ob, live)


# --------------------------------------------------------------------------- deviation tools

class _DeviationShow:
    show_min: BoolProperty(name="Show Min.", default=True)
    show_max: BoolProperty(name="Show Max.", default=True)
    show_mean: BoolProperty(name="Show Mean", default=False)
    show_comb: BoolProperty(name="Show Comb", default=True)

    def _opts(self):
        return {"min": self.show_min, "max": self.show_max, "mean": self.show_mean, "comb": self.show_comb}


def _inputs(context, want):
    """The picked inputs in pick order, checked against want ('C'/'S' per input)."""
    from . import is_surface
    from .curves import is_sc_curve
    from .prompts import _picked_inputs
    obs = [o for o in _picked_inputs(context) if is_surface(o) or is_sc_curve(o)]
    curves_ = [o for o in obs if is_sc_curve(o)]
    surfs = [o for o in obs if is_surface(o)]
    out = []
    for w in want:
        pool = curves_ if w == "C" else surfs
        if not pool:
            return None
        out.append(pool.pop(0))
    return out


def curve_samples(crv, t0=0.0, t1=1.0, per_span=50):
    res = _sc().curve_samples(crv, per_span, t0, t1, False)
    return np.array([r[0] for r in res]), np.array([r[1] for r in res])


def _length(P):
    return float(np.sum(np.linalg.norm(np.diff(P, axis=0), axis=1))) if len(P) > 1 else 0.0


def _chain_curve(sc, chain):
    """A run [[name, reversed], ...] of tangent curves as one curve (shapes kept exactly: surfopts.join_exact), or None."""
    from .curveedit import _reverse_curve, world
    from .surfopts import join_exact
    obs = [bpy.data.objects.get(n) for n, _r in chain]
    if any(o is None for o in obs):
        return None
    cs = [_reverse_curve(world(o)) if r else world(o) for o, (_n, r) in zip(obs, chain)]
    size = max(float(np.ptp(np.array(c[2], dtype=float), axis=0).max()) for c in cs) or 1.0
    if any(np.linalg.norm(np.array(a[2][-1], dtype=float) - np.array(b[2][0], dtype=float)) > 1e-4 * size for a, b in zip(cs, cs[1:])):
        return None                                  # (torn apart since)
    return join_exact(sc, cs)


def cc_chains(context, picked):
    """Curve to Curve's Chain Select (not compared with Alias): the first picked curve with every visible curve going on into it
    tangentially (curveedit.chain_runs, 1 degree) is the side measured from; the first later pick outside that run, with its run, the
    side measured to. Returns ([[name, reversed], ...], [...]) or None."""
    from .curveedit import chain_runs
    if not picked:
        return None
    run_a = chain_runs(context, [picked[0]])[0][0]
    names_a = {o.name for o, _r in run_a}
    rest = [o for o in picked[1:] if o.name not in names_a]
    if not rest:
        return None
    run_b = chain_runs(context, [rest[0]])[0][0]
    if names_a & {o.name for o, _r in run_b}:
        return None
    return [[o.name, bool(r)] for o, r in run_a], [[o.name, bool(r)] for o, r in run_b]


class SURFCORE_OT_dev_curve_curve(_DeviationShow, bpy.types.Operator):
    """Curve to Curve: deviation from the first picked curve to the second (min, max, mean, comb)"""
    bl_idname = "surfcore.dev_curve_curve"
    bl_label = "Curve to Curve"
    bl_options = {'REGISTER', 'UNDO'}
    length: EnumProperty(name="Length", items=[("TRUE", "True", "distance in space"),
                                              ("PROJECTED", "Projected", "distance seen along the view direction")],
                         default="TRUE")
    modify_range: BoolProperty(name="Modify Range", default=True)
    start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    # Alias' mo_deviation_crvcrv_chain_select (off)
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="Alias: off. A picked curve brings the curves going on into it tangentially: each side "
                                           "measured as one curve")

    def draw(self, context):
        L = self.layout
        L.prop(self, "length", expand=True)
        for p in ("show_min", "show_max", "show_mean", "show_comb", "chain_select", "modify_range"):
            L.prop(self, p)
        col = L.column()
        col.enabled = self.modify_range
        col.prop(self, "start")
        col.prop(self, "end")

    def execute(self, context):
        from .curveedit import view_axis
        from .curves import is_sc_curve
        from .prompts import _picked_inputs
        obs = _inputs(context, "CC")
        chains = None
        if self.chain_select:
            chains = cc_chains(context, [o for o in _picked_inputs(context) if is_sc_curve(o)])
            if chains is None:
                self.report({'INFO'}, "Curve to Curve: Chain Select needs a curve of each chain (the second not in the first one's chain)")
                return {'CANCELLED'}
            obs = [bpy.data.objects[chains[0][0][0]], bpy.data.objects[chains[1][0][0]]]
        if obs is None:
            self.report({'INFO'}, "Curve to Curve: pick the curve to measure from, then the other curve")
            return {'CANCELLED'}
        t0, t1 = (self.start, self.end) if self.modify_range else (0.0, 1.0)
        if abs(t1 - t0) < 1e-9:
            self.report({'INFO'}, "Curve to Curve: Start and End are the same")
            return {'CANCELLED'}
        live = {"tool": "CC", "inputs": [obs[0].name, obs[1].name], "opts": self._opts(), "length": self.length,
                "t0": t0, "t1": t1, "feet": bool(self.modify_range)}
        if chains is not None:
            live["chains"] = chains
            live["inputs"] += [n for ch in chains for n, _r in ch if n not in live["inputs"]]
        if self.length == "PROJECTED":
            live["view"] = [float(x) for x in view_axis(self, context)]
        _ob, summary = make_deviation(context, "curve_curve_deviation", live)
        if _ob is None:
            self.report({'WARNING'}, f"Curve to Curve: {summary}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Curve to Curve {obs[0].name} -> {obs[1].name}: {summary}")
        return {'FINISHED'}


class SURFCORE_OT_dev_curve_surface(_DeviationShow, bpy.types.Operator):
    """Curve to Surface: deviation from the picked curve to the picked surface (its trim respected)"""
    bl_idname = "surfcore.dev_curve_surface"
    bl_label = "Curve to Surface"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = _inputs(context, "CS")
        if obs is None:
            self.report({'INFO'}, "Curve to Surface: pick a curve and a surface")
            return {'CANCELLED'}
        live = {"tool": "CS", "inputs": [obs[0].name, obs[1].name], "opts": self._opts()}
        _ob, summary = make_deviation(context, "curve_surface_deviation", live)
        if _ob is None:
            self.report({'WARNING'}, f"Curve to Surface: {summary}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Curve to Surface {obs[0].name} -> {obs[1].name}: {summary}")
        return {'FINISHED'}


class SURFCORE_OT_dev_surface_surface(_DeviationShow, bpy.types.Operator):
    """Surface to Surface: deviation from the first picked surface to the second (both trims respected)"""
    bl_idname = "surfcore.dev_surface_surface"
    bl_label = "Surface to Surface"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = _inputs(context, "SS")
        if obs is None:
            self.report({'INFO'}, "Surface to Surface: pick the surface to measure from, then the reference")
            return {'CANCELLED'}
        live = {"tool": "SS", "inputs": [obs[0].name, obs[1].name], "opts": self._opts()}
        _ob, summary = make_deviation(context, "surface_surface_deviation", live)
        if _ob is None:
            self.report({'WARNING'}, f"Surface to Surface: {summary}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Surface to Surface {obs[0].name} -> {obs[1].name}: {summary}")
        return {'FINISHED'}


# --------------------------------------------------------------------------- continuity

LEVELS = ("G0", "G1", "G2")


def _level(gap, ang, d2, scene):
    """0: gap, 1: G0, 2: G1, 3: G2."""
    if gap > scene.surfcore_tol_position:
        return 0
    if ang > scene.surfcore_tol_angle:
        return 1
    if d2 > scene.surfcore_tol_curv / 100.0:
        return 2
    return 3


def _colour(level, want):
    """want: 1 = G0, 2 = G1, 3 = G2."""
    if level >= want:
        return GREEN
    if level == 0:
        return RED
    return YELLOW if level == want - 1 else ORANGE


def boundary_uv(S, loops, spacing, per_span=PER_SPAN):
    """Boundary polylines of a face in uv: the trim loops, or the four parameter edges."""
    from .surfedit import domain
    sc = _sc()
    out = []
    if loops:
        for lp in loops:
            L = np.asarray(lp + lp[:1], dtype=float)
            P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in L])[0])
            seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
            acc = np.concatenate([[0.0], np.cumsum(seg)])
            if acc[-1] <= 0:
                continue
            n = max(int(per_span * max(_spans(S[2], S[0]), _spans(S[3], S[1]))), 8) * 2
            s = np.linspace(0.0, acc[-1], n + 1)
            u = np.interp(s, acc, L[:, 0])
            v = np.interp(s, acc, L[:, 1])
            out.append(np.stack([u, v], axis=1))
        return out
    (u0, u1), (v0, v1) = domain(S)
    for fixed, val, lo, hi, k in (("v", v0, u0, u1, 2), ("u", u1, v0, v1, 3), ("v", v1, u0, u1, 2), ("u", u0, v0, v1, 3)):
        deg = S[0] if k == 2 else S[1]
        knots = sorted(set(round(x, 12) for x in S[k][deg:len(S[k]) - deg]))
        ts = np.concatenate([np.linspace(a, b, per_span + 1)[:-1] for a, b in zip(knots[:-1], knots[1:])] + [[knots[-1]]])
        if spacing == "LENGTH":
            uv = np.stack([ts, np.full_like(ts, val)] if fixed == "v" else [np.full_like(ts, val), ts], axis=1)
            P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0])
            acc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
            if acc[-1] > 0:
                ts = np.interp(np.linspace(0, acc[-1], len(ts)), acc, ts)
        uv = np.stack([ts, np.full_like(ts, val)] if fixed == "v" else [np.full_like(ts, val), ts], axis=1)
        out.append(uv)
    return out


FLAT = 1e-6         # Alias 2027.1 (alias_check/DIAGNOSTICS_2027.md): a curvature below 1e-6 per mm counts as 0, each side for itself


def curvature_ratio(ka, kb, mm):
    """Alias' curvature measure |ka - kb| / (|ka| + |kb|) of two curvatures (numbers or vectors, per scene unit)."""
    ka, kb = (np.zeros_like(k) if np.linalg.norm(k) < FLAT * mm else k for k in (np.atleast_1d(ka).astype(float), np.atleast_1d(kb).astype(float)))
    s = np.linalg.norm(ka) + np.linalg.norm(kb)
    return float(np.linalg.norm(ka - kb) / s) if s > 0.0 else 0.0


def match_runs(Sa, uvs, fb, near):
    """edge_match of a's boundary samples against face b, cut into runs of samples within `near`."""
    mm = _mm(bpy.context.scene)
    rows = [(*r[:6], curvature_ratio(r[4], r[5], mm), *r[7:]) for r in
            _sc().edge_match(Sa, [tuple(map(float, q)) for q in uvs], fb[0], fb[1])]
    runs, cur = [], []
    for r in rows:
        if r[2] <= near:
            cur.append(r)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def interior_runs(S, loops, spacing, near):
    """Check Interior (Alias: also along the multiple-knot isoparametric curves inside a surface): the surface split at every
    inner knot of multiplicity 2 or more and its two sides matched there, inside the trim. Not compared with Alias."""
    from .surfedit import domain
    sc = _sc()
    out = []
    for c, way in ((0, "U"), (1, "V")):
        deg, knots = S[c], [float(x) for x in S[2 + c]]
        a, b = domain(S)[c]
        eps = 1e-9 * (b - a)
        inner = [x for x in knots if a + eps < x < b - eps]
        for t in sorted({x for x in inner if sum(abs(y - x) <= eps for y in inner) >= min(2, deg)}):
            if any(t - eps <= x < t for x in inner):
                continue
            try:
                A, Z = sc.surface_split(S, way, (t - a) / (b - a))
            except ValueError:
                continue
            uvs = boundary_uv(A, [], spacing, SURF_CHECKS)[1 if c == 0 else 2]          # A's end in that direction
            (p0, p1), (q0, q1) = domain(A)[1 - c], domain(S)[1 - c]
            w = q0 + (uvs[:, 1 - c] - p0) / (p1 - p0) * (q1 - q0)
            on = inside(loops, np.stack([np.full_like(w, t), w] if c == 0 else [w, np.full_like(w, t)], axis=1))
            cuts = np.nonzero(np.diff(on.astype(int)))[0] + 1
            for part in np.split(np.arange(len(uvs)), cuts):
                if len(part) >= 2 and on[part[0]]:
                    out += match_runs(A, uvs[part], (Z, []), near)
    return out


class SURFCORE_OT_surface_continuity(bpy.types.Operator):
    """Surface Continuity: check G0 / G1 / G2 along every edge where the picked surfaces meet"""
    bl_idname = "surfcore.surface_continuity"
    bl_label = "Surface Continuity"
    bl_options = {'REGISTER', 'UNDO'}
    find: EnumProperty(name="Find", items=[("G0", "G0 Positional", ""), ("G1", "G1 Tangent", ""),
                                          ("G2", "G2 Curvature", "")], default="G2")
    spacing: EnumProperty(name="Check Spacing By", items=[("LENGTH", "Arc Length", ""), ("SPAN", "# Per Span", "")],
                          default="SPAN")
    interior: BoolProperty(name="Check Interior", default=False,
                           description="Alias: off. Also along the multiple-knot isoparametric curves inside each surface, not only its boundaries")
    persistence: BoolProperty(name="Locator Persistence", default=True)
    max_labels: BoolProperty(name="Show Max. Labels", default=False)
    edge_labels: BoolProperty(name="Show Edge Labels", default=False)
    comb: BoolProperty(name="Show Comb", default=False)

    def execute(self, context):
        from . import is_surface
        from .prompts import _picked_inputs
        obs = [o for o in _picked_inputs(context) if is_surface(o)]
        if len(obs) < (1 if self.interior else 2):
            self.report({'INFO'}, "Surface Continuity: pick the surfaces that meet (2 or more)")
            return {'CANCELLED'}
        live = {"tool": "CONT", "inputs": [o.name for o in obs], "opts": {"find": self.find, "spacing": self.spacing, "max_labels": self.max_labels, "edge_labels": self.edge_labels,
                                                                          "comb": self.comb, "interior": self.interior}} if self.persistence else None
        summary = continuity_locator(context, obs, self.find, self.spacing, self.persistence, self.max_labels,
                                     self.edge_labels, self.comb, interior=self.interior, live=live)
        if summary is None:
            self.report({'INFO'}, "Surface Continuity: the picked surfaces do not meet"
                        + (" and have no multiple knots inside" if self.interior else ""))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Surface Continuity: {summary}")
        return {'FINISHED'}


def continuity_locator(context, obs, find="G2", spacing="SPAN", persistence=True, max_labels=False,
                       edge_labels=False, comb=False, only=None, interior=False, live=None):
    """Surface Continuity's locator for the surfaces obs (only: just the pairs with this one, as a tool's
    Continuity Check); live: it is checked again when one of them changes (remeasure). Returns its summary, or None where no two meet."""
    data = continuity_data(context, obs, find, spacing, max_labels, edge_labels, comb, only, interior)
    if data is None:
        return None
    if live is not None:
        data["live"] = live
    new_locator(context, "CONTINUITY", "surface_continuity", data, transient=not persistence)
    return data["summary"]


def continuity_data(context, obs, find="G2", spacing="SPAN", max_labels=False, edge_labels=False, comb=False, only=None, interior=False):
    """What Surface Continuity's locator shows, or None where no two of the surfaces meet."""
    from .devtable import stored
    scene = context.scene
    faces = {o.name: face_of(o) for o in obs}
    near = max(50 * scene.surfcore_tol_position, 0.5 / _mm(scene))
    want = LEVELS.index(find) + 1
    mm = _mm(scene)
    dots, tags, segs, seg_cols, table = [], [], [], [], []
    edges, worst = 0, 3
    found = []                                          # (runs of samples, names)
    for i, a in enumerate(obs):
        for b in obs[i + 1:]:
            if only is not None and only not in (a.name, b.name):
                continue
            best = None
            order = ((a, b), (b, a)) if only is None else (((a, b),) if a.name == only else ((b, a),))
            for x, y in order:                  # a tool's check: along the new surface's own edges
                Sx, lx = faces[x.name]
                runs = []
                for uvs in boundary_uv(Sx, lx, spacing, SURF_CHECKS):
                    runs += match_runs(Sx, uvs, faces[y.name], near)
                if only is not None:            # the end of a neighbouring edge passing close by is no shared edge
                    runs = [r for r in runs if len(r) >= 3]
                n = sum(len(r) for r in runs)
                if runs and (best is None or n > best[0]):
                    best = (n, x, y, runs)
            if best is None:
                continue
            found.append((best[3], f"{best[1].name} / {best[2].name}"))
        if interior:
            found.append((interior_runs(*faces[a.name], spacing, near), f"{a.name} inside"))
    for runs, names in found:
        for run in runs:
            edges += 1
            lv = [_level(r[2], r[3], r[6], scene) for r in run]
            for r, l in zip(run, lv):
                dots.append([_r(r[0]), list(_colour(l, want))])
                table.append((r[0], r[2], r[3], r[6]))
            elev = min(lv)
            worst = min(worst, elev)
            P = np.array([r[0] for r in run])
            mid = run[len(run) // 2][0]
            if edge_labels:
                tags.append([_r(mid), ("gap" if elev == 0 else LEVELS[elev - 1]) + f"  {names}"])
            q = {"G0": 2, "G1": 3, "G2": 6}[find]
            vals = np.array([r[q] for r in run])
            k = int(np.argmax(vals))
            if max_labels:
                txt = {"G0": f"{vals[k] * mm:.4f} mm", "G1": f"{vals[k]:.4f} deg",
                       "G2": f"{vals[k] * 100:.3f} %"}[find]
                tags.append([_r(run[k][0]), f"max {txt}"])
            if comb and vals.max() > 0:
                sc_ = 0.1 * _length(P) / vals.max()
                tips = [np.array(r[0]) + np.array(r[7]) * v * sc_ for r, v in zip(run, vals)]
                segs += [[_r(r[0]), _r(t)] for r, t in zip(run, tips)]
                segs += [[_r(t0), _r(t1)] for t0, t1 in zip(tips[:-1], tips[1:])]
    if not edges:
        return None
    anchor = dots[0][0]
    res = "gap" if worst == 0 else LEVELS[worst - 1]
    summary = f"{edges} edge{'s' if edges != 1 else ''}, lowest {res} (asked {find})"
    return {"pts": [anchor], "label": "", "summary": summary, "dots": dots, "tags": tags,
            "segs": segs, "seg_color": list(COMB), "find": find, "lowest": res,
            "table": stored([t[0] for t in table], mm, g0=[t[1] for t in table], g1=[t[2] for t in table], g2=[t[3] for t in table])}


def _end_frame(crv, end):
    """(point, unit tangent pointing out of the curve, curvature vector) at an end."""
    from .curveedit import _domain
    a, b = _domain(crv)
    u = b if end else a
    p, d1, d2 = (np.array(x, dtype=float) for x in _sc().curve_eval(crv, float(u), 2)[:3])
    s = np.linalg.norm(d1)
    if s == 0:
        return p, np.zeros(3), np.zeros(3)
    t = d1 / s
    kv = (d2 - t * (d2 @ t)) / (s * s)
    return p, (t if end else -t), kv


class SURFCORE_OT_curve_continuity(bpy.types.Operator):
    """Curve Continuity: check G0 / G1 / G2 where the ends of the picked curves meet"""
    bl_idname = "surfcore.curve_continuity"
    bl_label = "Curve Continuity"
    bl_options = {'REGISTER', 'UNDO'}
    find: EnumProperty(name="Find", items=[("G0", "G0 Positional", ""), ("G1", "G1 Tangent", ""),
                                          ("G2", "G2 Curvature", "")], default="G2")
    persistence: BoolProperty(name="Locator Persistence", default=True)

    def execute(self, context):
        from .curves import is_sc_curve
        from .curveedit import world
        from .prompts import _picked_inputs
        scene = context.scene
        obs = [o for o in _picked_inputs(context) if is_sc_curve(o)]
        if len(obs) < 2:
            self.report({'INFO'}, "Curve Continuity: pick the curves that meet (2 or more)")
            return {'CANCELLED'}
        near = max(50 * scene.surfcore_tol_position, 0.5 / _mm(scene))
        want = LEVELS.index(self.find) + 1
        mm = _mm(scene)
        ends = [(o, e, *_end_frame(world(o), e)) for o in obs for e in (0, 1)]
        dots, tags, lines, worst, table = [], [], [], 3, []
        for i, (oa, ea, pa, ta, ka) in enumerate(ends):
            for ob_, eb, pb, tb, kb in ends[i + 1:]:
                if ob_ is oa:
                    continue
                gap = float(np.linalg.norm(pb - pa))
                if gap > near:
                    continue
                ang = math.degrees(math.acos(min(1.0, abs(float(-ta @ tb))))) if ta.any() and tb.any() else 0.0
                d2 = curvature_ratio(ka, kb, mm)
                lv = _level(gap, ang, d2, scene)
                worst = min(worst, lv)
                table.append((pa, pb, gap, ang, d2))
                dots.append([_r(pa), list(_colour(lv, want))])
                txt = "gap" if lv == 0 else LEVELS[lv - 1]
                tags.append([_r(pa), f"{txt}  gap {gap * mm:.4f} mm, {ang:.4f} deg, curvature {d2 * 100:.3f} %"])
                lines.append(f"{oa.name}/{ob_.name}: {txt}")
        if not dots:
            self.report({'INFO'}, "Curve Continuity: no ends of the picked curves meet")
            return {'CANCELLED'}
        res = "gap" if worst == 0 else LEVELS[worst - 1]
        from .devtable import stored
        A, B, g0, g1, g2 = zip(*table)
        new_locator(context, "CONTINUITY", "curve_continuity",
                    {"pts": [dots[0][0]], "label": "", "summary": "; ".join(lines), "dots": dots, "tags": tags,
                     "find": self.find, "lowest": res, "table": stored(A, mm, B, g0=g0, g1=g1, g2=g2)}, transient=not self.persistence)
        self.report({'INFO'}, f"Curve Continuity: {'; '.join(lines)}")
        return {'FINISHED'}


# --------------------------------------------------------------------------- gap check

def gap_data(context, live):
    """What Gap Check's locator shows for its spec (live), or a reason (str)."""
    from . import is_surface
    from .curveedit import world
    from .devtable import stored
    from .gapcheck import gap_sections
    obs = [bpy.data.objects[n] for n in live["inputs"]]
    guide, surfs, mm = [world(o) for o in obs[:len(live["guide"])]], obs[len(live["guide"]):], _mm(context.scene)
    if not all(is_surface(o) for o in surfs):
        return "an input is no surface any more"
    res = gap_sections(guide if len(guide) > 1 else guide[0], [face_of(o) for o in surfs], live["sections"], *live["part"], live["radius"], live["sides"], mm)
    if res is None:
        return f"square to the guide there are nowhere surfaces on both sides within the Check Radius ({live['radius'] * mm:.4g} mm)"
    P, Q, d, ang, sample = (res[q] for q in ("P", "Q", "d", "angle", "sample"))
    data, summary = deviation_data(context, P, Q, d, dict(live["opts"]), res["length"], float(np.mean(d[sample] if sample.any() else d)))
    data["table"] = stored(P, mm, Q, g0=d, g1=ang)
    if data["segs"]:                            # no comb line from one part of the guide to the next
        n = len(d)
        data["segs"] = data["segs"][:n] + [x for x, a, b in zip(data["segs"][n:], res["part"], res["part"][1:]) if a == b]
    data["value"].update({"angle_max": float(ang.max()), "angle_min": float(ang.min()), "over_g0": int((d[sample] > live["tol"][0]).sum()),
                          "over_g1": int((np.radians(ang[sample]) > live["tol"][1]).sum()), "sections": int(sample.sum())})
    if live["opts"]["max"]:
        i = int(np.argmax(ang))
        at, text = _r(0.5 * (P[i] + Q[i])), f"Max angle {ang[i]:.3f} deg"
        same = next((g for g in data["tags"] if np.linalg.norm(np.subtract(g[0], at)) < 0.02 * res["length"]), None)
        if same is not None:                    # at the smallest or largest gap: one label, not two on each other
            same[1] += ", " + text[0].lower() + text[1:]
        else:
            data["tags"].append([at, text])
    return data


class SURFCORE_OT_gap_check(bpy.types.Operator):
    """Gap Check: along a guide curve, the gap and the angle between the surfaces on either side, in sections
    square to the guide; the smallest and the largest gap on a comb locator (Alias' option defaults)"""
    bl_idname = "surfcore.gap_check"
    bl_label = "Gap Check"
    bl_options = {'REGISTER', 'UNDO'}
    num_sections: bpy.props.IntProperty(name="Number of Sections", default=10, min=10, max=1000,
                                        description="Evenly by length over the whole guide, at least 10; those where the surfaces are not "
                                                    "within the Check Radius are left out")
    check_radius: FloatProperty(name="Check Radius", default=0.01, min=0.0, unit='LENGTH', precision=3,
                                description="Alias: 10 mm. A section counts when its points on both sides lie within it of "
                                            "the guide (0: all count)")
    tol_g0: FloatProperty(name="G0 Tolerance", default=0.00001, min=0.0, unit='LENGTH', precision=4,
                          description="Gaps above it are reported (Alias default 0.01 mm)")
    tol_g1: FloatProperty(name="G1 Tolerance", default=0.001745, min=0.0, subtype='ANGLE', precision=2,
                          description="Angles between the normals above it are reported (Alias default 0.1 degrees)")
    show_min: BoolProperty(name="Show Min.", default=True)
    show_max: BoolProperty(name="Show Max.", default=True)
    show_comb: BoolProperty(name="Show Comb", default=True)
    clip: BoolProperty(name="Clip", default=False, description="Check only a part of the guide curve")
    clip_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    clip_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    chain_surfaces: BoolProperty(name="Surfaces", default=True,
                                 description="Chain Select (Alias: on): the surfaces joined to the picked ones "
                                             "(Pick Chain's tolerances) count too")
    chain_guide: BoolProperty(name="Guide Curve", default=False,
                              description="Chain Select (Alias: off): the curves joined end to end with the guide, "
                                          "tangent, are one guide")

    def draw(self, context):
        L = self.layout
        for p in ("num_sections", "check_radius", "tol_g0", "tol_g1", "show_min", "show_max", "show_comb", "clip"):
            L.prop(self, p)
        col = L.column()
        col.enabled = self.clip
        col.prop(self, "clip_start")
        col.prop(self, "clip_end")
        L.label(text="Chain Select")
        row = L.row(align=True)
        row.prop(self, "chain_surfaces", toggle=True)
        row.prop(self, "chain_guide", toggle=True)

    def execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .prompts import _picked_inputs
        obs = _picked_inputs(context)
        guides = [o for o in obs if is_sc_curve(o)]
        surfs = [o for o in obs if is_surface(o)]
        if not guides or len(surfs) < 2:
            self.report({'INFO'}, "Gap Check: pick the guide curve, then the surfaces on both sides of the gap")
            return {'CANCELLED'}
        t0, t1 = (self.clip_start, self.clip_end) if self.clip else (0.0, 1.0)
        if abs(t1 - t0) < 1e-9:
            self.report({'INFO'}, "Gap Check: Start and End are the same")
            return {'CANCELLED'}
        groups = []                             # the sides: the picked surfaces, with Surfaces on and what is joined to them
        for o in list(surfs):
            if any(o in g for g in groups):
                continue
            groups.append([o])
            if self.chain_surfaces:
                from .importing import chain_from
                groups[-1] += [m for m in chain_from(context, o)[0] if m is not o and m not in guides]
        surfs = list(dict.fromkeys(o for g in groups for o in g))
        sides = [[surfs.index(o) for o in g] for g in groups] if len(groups) == 2 and not set(groups[0]) & set(groups[1]) else None
        if self.chain_guide:
            from .arrays import _chain_order
            from .trimtool import chain_of
            members = set(chain_of(context, guides[0])) | {guides[0]}
            chain = [o for o in _chain_order([guides[0]]) if o in members]
        names = [o.name for o in (chain if self.chain_guide and len(chain) > 1 else guides[:1])]
        live = {"tool": "GAP", "inputs": names + [o.name for o in surfs], "guide": names, "sides": sides, "sections": self.num_sections, "part": [min(t0, t1), max(t0, t1)],
                "radius": self.check_radius, "tol": [self.tol_g0, self.tol_g1], "opts": {"min": self.show_min, "max": self.show_max, "mean": False, "comb": self.show_comb}}
        data = gap_data(context, live)
        if isinstance(data, str):
            self.report({'INFO'}, f"Gap Check: {data}")
            return {'CANCELLED'}
        data["live"] = live                     # (Alias' help: it "updates automatically if you later transform the surfaces")
        _note(context, new_locator(context, "DEVIATION", "gap_check", data), live)
        mm, v = _mm(context.scene), data["value"]
        over0, over1 = v["over_g0"], v["over_g1"]
        self.report({'WARNING' if over0 or over1 else 'INFO'},
                    f"Gap Check ({v['sections']} sections): gap {data['summary'].split(', mean')[0]}; angle max {v['angle_max']:.3f} deg; "
                    f"above tolerance: G0 {over0} (tol {self.tol_g0 * mm:.4g} mm), G1 {over1} "
                    f"(tol {np.degrees(self.tol_g1):.3g} deg)")
        return {'FINISHED'}


class SURFCORE_OT_curve_curvature(bpy.types.Operator):
    """Curve Curvature (Alias: Locators): adds a locator that shows the curvature or radius comb of a curve; it
    follows the curve when the curve changes"""
    bl_idname = "surfcore.curve_curvature"
    bl_label = "Curve Curvature"
    bl_options = {'REGISTER', 'UNDO'}
    plot: EnumProperty(name="Plot Value", items=[("CURVATURE", "Curvature", "teeth as long as the curvature"),
                                                 ("RADIUS", "Radius", "teeth as long as the radius"),
                                                 ("NORMAL", "Unit Normal", "teeth of one length along the normal"),
                                                 ("TORSION", "Torsion", "teeth along the binormal as long as the "
                                                                        "torsion (a planar curve has none)")],
                       default="CURVATURE")
    auto_scale: BoolProperty(name="Auto Scale", default=True,
                             description="Alias: on. The curves picked together share one scale: the longest tooth "
                                         "of the most curved one a quarter of its CV box")
    scale: FloatProperty(name="Comb Scale", default=1.0, min=0.001, soft_max=100.0,
                         description="Used when Auto Scale is off: a tooth is curvature * 100 mm^2 * Comb Scale")
    surface_relative: BoolProperty(name="Surface Relative", default=False,
                                   description="Alias: off. Curves on surface: the teeth point along the surface normals. No effect on free curves")
    invert: BoolProperty(name="Invert Comb", default=False, description="Teeth on the concave side")
    samples: bpy.props.IntProperty(name="Samples", default=20, min=1, max=1000,
                                   description="Alias: 20. Intervals over the curve (or the range), even in parameter")
    show: EnumProperty(name="Display", items=[("COMB_OUTLINE", "Comb+Outline", ""), ("OUTLINE", "Outline", ""),
                                              ("COMB", "Comb", "")], default="COMB_OUTLINE")
    inflection: BoolProperty(name="Inflection Points", default=False, description="Alias: off")
    threshold: BoolProperty(name="Show Radius Limit", default=False,
                            description="Alias: off. Teeth whose radius lies outside the limits are drawn magenta")
    min_radius: FloatProperty(name="Min. Radius Limit", default=0.0003, min=0.0, unit='LENGTH', precision=4,
                              description="Alias: 0.3 mm")
    max_radius: FloatProperty(name="Max. Radius Limit", default=10.0, min=0.0, unit='LENGTH', precision=4,
                              description="Alias: 10000 mm")
    show_min_radius: BoolProperty(name="Radius Min", default=False, description="Alias: off. Label the smallest radius")
    show_max_radius: BoolProperty(name="Max", default=False, description="Alias: off. Label the largest radius")
    enable_cutoff: BoolProperty(name="Enable Comb Cutoff", default=False,
                                description="Alias: off. Limits the teeth to the Cutoff Value (a radius may be infinite)")
    cutoff: FloatProperty(name="Cutoff Value", default=0.1, min=0.0, unit='LENGTH', precision=4, description="The longest tooth")
    modify_range: BoolProperty(name="Modify Range", default=True, description="Alias: on")
    start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')

    def draw(self, context):
        L = self.layout
        L.prop(self, "plot", expand=True)
        L.prop(self, "surface_relative")
        L.prop(self, "auto_scale")
        r = L.row()
        r.enabled = not self.auto_scale
        r.prop(self, "scale")
        L.prop(self, "invert", toggle=True)
        L.prop(self, "samples")
        L.prop(self, "show", expand=True)
        L.prop(self, "inflection")
        L.prop(self, "threshold")
        col = L.column()
        col.enabled = self.threshold
        col.prop(self, "min_radius")
        col.prop(self, "max_radius")
        r = L.row()
        r.prop(self, "show_min_radius")
        r.prop(self, "show_max_radius")
        L.prop(self, "enable_cutoff")
        r = L.row()
        r.enabled = self.enable_cutoff
        r.prop(self, "cutoff")
        L.prop(self, "modify_range")
        col = L.column()
        col.enabled = self.modify_range
        col.prop(self, "start")
        col.prop(self, "end")

    def execute(self, context):
        from .curves import is_sc_curve
        from .prompts import _picked_inputs
        from .units import mm_per_unit
        crvs = [o for o in _picked_inputs(context) if is_sc_curve(o)]
        if not crvs:
            self.report({'INFO'}, "Curve Curvature: pick curves")
            return {'CANCELLED'}
        if self.modify_range and abs(self.end - self.start) < 1e-9:
            self.report({'INFO'}, "Curve Curvature: Start and End are the same")
            return {'CANCELLED'}
        to_m = mm_per_unit(context.scene) / 1000.0           # scene units -> metres (stored in metres)
        opts = {"plot": self.plot, "auto": self.auto_scale, "scale": self.scale, "invert": self.invert,
                "samples": self.samples, "show": self.show, "inflection": self.inflection,
                "show_min_radius": self.show_min_radius, "show_max_radius": self.show_max_radius,
                "modify_range": self.modify_range, "start": self.start, "end": self.end,
                "threshold": self.threshold, "min_radius": self.min_radius * to_m,
                "max_radius": self.max_radius * to_m, "cutoff_on": self.enable_cutoff, "cutoff": self.cutoff * to_m,
                "surface_relative": self.surface_relative, "group": [c.name for c in crvs]}
        out = []
        for c in crvs:
            host = json.loads(c["sc_cos"]).get("surface") if self.surface_relative and "sc_cos" in c else None
            ob, summary = make_deviation(context, f"curve_curvature_{c.name}", {"tool": "CURV", "inputs": [c.name] + [host] * bool(host),
                                                                             "opts": opts}, kind="CURVATURE")
            if ob is not None:
                out.append(f"{c.name}: {summary}")
        self.report({'INFO'}, "Curve Curvature " + "; ".join(out))
        return {'FINISHED'}


class SURFCORE_OT_dev_mesh_surface(_DeviationShow, bpy.types.Operator):
    """Mesh to Surface (Alias: Locators > Deviation): deviation from the picked mesh (e.g. a scan) to the picked
    surface: from a grid of points on the surface to the mesh, as Alias (min, max, mean, comb); a mesh without faces:
    from its points to the surface"""
    bl_idname = "surfcore.dev_mesh_surface"
    bl_label = "Mesh to Surface"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .prompts import _picked_inputs
        picked = _picked_inputs(context)
        meshes = [o for o in picked if o.type == 'MESH' and not is_surface(o) and not is_sc_curve(o)
                  and not o.get("sc_display")]
        surfs = [o for o in picked if is_surface(o)]
        if not meshes or not surfs:
            self.report({'INFO'}, "Mesh to Surface: pick a mesh and a surface")
            return {'CANCELLED'}
        live = {"tool": "MS", "inputs": [meshes[0].name, surfs[0].name], "opts": self._opts()}
        _ob, summary = make_deviation(context, "mesh_surface_deviation", live)
        if _ob is None:
            self.report({'WARNING'}, f"Mesh to Surface: {summary}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Mesh to Surface {meshes[0].name} -> {surfs[0].name}: {summary}")
        return {'FINISHED'}


class SURFCORE_OT_object_to_plane(_DeviationShow, bpy.types.Operator):
    """Object to Plane (Alias: Locators > Deviation): the deviation between a construction plane and the picked
    curves, surfaces or meshes (min, max, mean, comb); pick a construction plane too, else the set construction plane
    (or the ground plane) is used"""
    bl_idname = "surfcore.object_to_plane"
    bl_label = "Object to Plane"
    bl_options = {'REGISTER', 'UNDO'}
    show_mean: BoolProperty(name="Show Mean", default=True, description="Alias: on")
    pick: bpy.props.EnumProperty(name="Pick", default="ALL", description="Which picked objects are measured (Alias)",
                                 items=[("ALL", "All", ""), ("CURVES", "Curves", ""), ("SURFACES", "Surfaces", ""),
                                        ("MESHES", "Meshes", "")])

    def execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .prompts import _picked_inputs
        picked = _picked_inputs(context)
        planes = [o for o in picked if o.get("sc_construction") == "PLANE"]
        kinds = {"CURVES": (True, False, False), "SURFACES": (False, True, False), "MESHES": (False, False, True)}
        want_c, want_s, want_m = kinds.get(self.pick, (True, True, True))
        obs = [o for o in picked if o.get("sc_construction") is None and not o.get("sc_display")
               and ((want_c and is_sc_curve(o)) or (want_s and is_surface(o))
                    or (want_m and o.type == 'MESH' and not is_sc_curve(o) and not is_surface(o)))]
        if not obs:
            self.report({'INFO'}, "Object to Plane: pick curves, surfaces or meshes (and a construction plane)")
            return {'CANCELLED'}
        out = []
        for o in obs:
            live = {"tool": "PLANE", "inputs": [o.name] + ([planes[0].name] if planes else []),
                    "plane": planes[0].name if planes else None, "opts": self._opts()}
            ob, summary = make_deviation(context, f"object_to_plane_{o.name}", live)
            if ob is not None:
                out.append(f"{o.name}: {summary}")
        self.report({'INFO'}, "Object to Plane " + "; ".join(out))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_dev_curve_curve, SURFCORE_OT_dev_curve_surface, SURFCORE_OT_dev_surface_surface,
           SURFCORE_OT_surface_continuity, SURFCORE_OT_curve_continuity, SURFCORE_OT_gap_check,
           SURFCORE_OT_curve_curvature, SURFCORE_OT_object_to_plane, SURFCORE_OT_dev_mesh_surface)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
