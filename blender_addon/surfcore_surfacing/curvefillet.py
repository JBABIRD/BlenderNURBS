# SPDX-License-Identifier: GPL-3.0-or-later
"""Curve Fillet as Alias 2027.1 (alias_check/CURVE_FILLET_2027.md): Surface Fillet's sections between two plane curves, drawn by the core between
the two curves' extrusions; sizes by Specify (Center Radius, Tangent Offset, Both) or Construction Type Chord. Used by histories with "rule": "ALIAS2027"."""
import numpy as np

SECTIONS = {"CHAMFER": "G0_CHAMFER", "CIRCULAR": "G1_CIRCULAR", "TANGENT": "G1_TANGENT", "G2": "G2_CURVATURE", "G3": "G3_CURVATURE", "ARC": "CURVATURE_ARC"}
DEGREES = {"CIRCULAR": (3, 4, 6), "TANGENT": (3, 4, 6), "G2": (6, 7)}        # (across sections of their own; 5 is the plain one, G3 stays 7, ARC 5)


def _wall(c, n, h):
    """The curve extruded by h to both sides along n (degree across 1)."""
    d, k, P = c[0], [float(x) for x in c[1]], [np.asarray(p, dtype=np.float64) for p in c[2]]
    pts = [tuple(map(float, p + s * h * n)) for p in P for s in (-1.0, 1.0)]
    w = None if c[3] is None else [x for x in c[3] for _ in range(2)]
    return (d, 1, k, [0.0, 0.0, 1.0, 1.0], len(P), 2, pts, w)


def _straight(c, u, n, h):
    """The extrusion of the curve at u with its curvature taken out and its change of curvature kept: what G3 Curvature takes of the side that is not
    matched (Alias)."""
    from . import sc
    d = [np.array(x) for x in sc.curve_eval(c, u, 3)]
    s = np.linalg.norm(d[1])
    t = d[1] / s
    m = np.cross(n, t)
    c3 = ((d[3] @ m) / 6.0 - (d[2] @ m) / (2.0 * s * s) * s * (d[2] @ t)) / s ** 3
    w = 0.25 * h                                # y = c3 x^3 for x in -w .. w
    x, y = (-w, -w / 3.0, w / 3.0, w), (-w ** 3, w ** 3, -w ** 3, w ** 3)
    return _wall((3, [0.0] * 4 + [1.0] * 4, [d[0] + t * p + m * (c3 * q) for p, q in zip(x, y)], None), n, h)


def _radii(c, sc, n=65):
    """Radius of curvature at the middle, and the smallest one."""
    out = []
    for t in [0.5] + list(np.linspace(0.0, 1.0, n)[1:-1]):
        d = [np.array(x) for x in sc.curve_eval(c, float(t), 2)]
        k = np.linalg.norm(np.cross(d[1], d[2])) / max(np.linalg.norm(d[1]) ** 3, 1e-300)
        out.append(1.0 / max(k, 1e-300))
    return out[0], min(out[1:])


def _smallest(c, sc):
    """The smallest radius of curvature (the best of the samples refined)."""
    def r(t):
        d = [np.array(x) for x in sc.curve_eval(c, float(t), 2)]
        return np.linalg.norm(d[1]) ** 3 / max(np.linalg.norm(np.cross(d[1], d[2])), 1e-300)
    ts = np.linspace(0.0, 1.0, 65)
    i = int(np.argmin([r(t) if 0.0 < t < 1.0 else np.inf for t in ts]))
    lo, hi = ts[max(i - 1, 0)], ts[min(i + 1, 64)]
    g = 0.5 * (5.0 ** 0.5 - 1.0)
    for _ in range(60):
        x, y = hi - g * (hi - lo), lo + g * (hi - lo)
        if r(x) < r(y):
            hi = y
        else:
            lo = x
    return r(0.5 * (lo + hi))


def _solve(f, x0, x1, tol=1e-12):
    """f(x) = 0 by secants, kept positive."""
    f0, f1 = f(x0), f(x1)
    for _ in range(60):
        if abs(f1) <= tol or f1 == f0:
            break
        x2 = x1 - f1 * (x1 - x0) / (f1 - f0)
        x2 = min(max(x2, 0.5 * x1), 2.0 * x1)
        x0, f0, x1, f1 = x1, f1, x2, f(x2)
    return x1


def fillet(a, b, o, nrm, near):
    """(the fillet, the contacts' parameters on a and b). o: the options, lengths in scene units; near: a point on each curve."""
    from . import sc
    n = np.asarray(nrm, dtype=np.float64)
    n = n / (np.linalg.norm(n) or 1.0)
    kind, chord = o["section"], o["construction"] == "CHORD"
    deg = int(o.get("degree") or 5)
    name = SECTIONS[kind]
    if kind == "G2" and o["curvature_side"] != "BOTH":
        name += "_" + o["curvature_side"]
    flat = {"SIDE1": "B", "SIDE2": "A"}.get(o["curvature_side"]) if kind == "G3" else None
    if kind == "ARC":
        name += f":{o['arc_range']:.7g}"
    elif chord and kind in ("CIRCULAR", "TANGENT"):
        name += "_ARC"
    elif deg in DEGREES.get(kind, ()):
        name += f":V{deg}"
    size = max(float(np.ptp(np.array(c[2], dtype=np.float64), axis=0).max()) for c in (a, b))
    walls = _wall(a, n, size), _wall(b, n, size)
    kept = {}

    def ball(r):
        """Contacts and the corner of the tangent lines there."""
        if r not in kept:
            _c, ua, ub = sc.curve_fillet(a, b, r, tuple(n), True, near)
            (pa, ta), (pb, tb) = ([np.array(x) for x in sc.curve_eval(c, u, 1)] for c, u in ((a, ua), (b, ub)))
            M = np.stack([ta, -tb], axis=1)
            if np.linalg.norm(np.cross(ta, tb)) < 1e-6 * np.linalg.norm(ta) * np.linalg.norm(tb):
                raise ValueError("the curves are parallel at the contacts")
            st = np.linalg.lstsq(M, pb - pa, rcond=None)[0]
            kept[r] = (pa, pb, 0.5 * (pa + ta * st[0] + pb + tb * st[1]), float(ua), float(ub))
        return kept[r]

    def section(r, form):
        pa, pb, k, ua, ub = ball(r)
        if kind == "CHAMFER":                   # a line of the degree asked for (Alias: 5)
            return (deg, [0.0] * (deg + 1) + [1.0] * (deg + 1), [tuple(map(float, pa + (pb - pa) * i / deg)) for i in range(deg + 1)], None)
        if kind == "CIRCULAR" and name == "G1_CIRCULAR":
            return sc.curve_fillet(a, b, r, tuple(n), True, near)[0]
        A = _straight(a, ua, n, size) if flat == "A" else walls[0]
        B = _straight(b, ub, n, size) if flat == "B" else walls[1]
        d, kn, P = sc.fillet_section_between(A, B, name, form, tuple(k), tuple(pa), tuple(pb), (0.5 if flat == "A" else ua, 0.5), (0.5 if flat == "B" else ub, 0.5))
        return (d, list(kn), [tuple(p) for p in P], None)

    form = float(o["form"])
    if chord:
        want = o["chord"]

        def miss(r):
            pa, pb, k, _ua, _ub = ball(r)
            got = 0.5 * (np.linalg.norm(pa - k) + np.linalg.norm(pb - k)) if o["specify"] == "TANGENT_OFFSET" else np.linalg.norm(pa - pb)
            return float(got) / want - 1.0
        r = _solve(miss, want, want / (1.0 + miss(want)))
    elif kind in ("CHAMFER", "CIRCULAR") or o["size"] == "OFFSET":
        r = o["offset"]
    elif o["size"] == "BOTH":                   # both lengths given: the Form Factor follows
        r, t = o["offset"], o["radius"]
        form = min(max(_solve(lambda f: _smallest(section(r, f), sc) / t - 1.0, 1.0, 0.8, 1e-10), 0.02), 20.0)
    else:                                       # Center Radius: one step to the ball, then the Form Factor (FILLET_2027.md)
        t = o["radius"]
        big = t / form
        r = big * t / _radii(section(big, form), sc)[0]
        form = _solve(lambda f: _smallest(section(r, f), sc) / t - 1.0, form, form * 1.01, 1e-10)
    out = section(r, form)
    return out, ball(r)[3], ball(r)[4]
