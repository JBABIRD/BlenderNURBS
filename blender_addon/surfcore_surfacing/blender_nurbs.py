# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender's own curves and surfaces as plain NURBS (for IGES export). No bpy needed here.

Blender stores no knot vector for its legacy NURBS splines: it computes one from the order and
the Endpoint / Bezier / Cyclic flags. `blender_knots` follows Blender's rule (calcknots in
blenkernel/intern/curve.cc). Cyclic splines are unrolled. Every result is clamped exactly by
knot insertion (the shape does not change), because many IGES readers expect clamped
(open) knot vectors.
"""


def blender_knots(pnts, order, cyclic=False, bezier=False, endpoint=False):
    """Knot vector Blender uses for a legacy NURBS spline of `pnts` points."""
    repeat_inner = order - 1 if bezier else 1
    head = (order - (1 if cyclic else 0)) if endpoint else (min(2, repeat_inner) if bezier else 1)
    tail = 2 * order - 1 if cyclic else (order if endpoint else 0)
    count = pnts + order + (order - 1 if cyclic else 0)
    knots = [0.0] * count
    r, cur = head, 0.0
    offset = 1 if (endpoint and cyclic) else 0
    if offset:
        knots[0] = cur
        cur += 1.0
    for i in range(offset, count - tail):
        knots[i] = cur
        r -= 1
        if r == 0:
            cur += 1.0
            r = repeat_inner
    t0 = count - tail
    for i in range(tail):
        knots[t0 + i] = cur + (knots[i] - knots[0])
    return knots


def _mult(knots, u):
    return sum(1 for k in knots if abs(k - u) < 1e-12)


def _insert(knots, deg, hpts, u):
    """Insert the knot u once (Boehm). hpts: homogeneous points [(wx, wy, wz, w)]."""
    k = max(i for i in range(len(knots)) if knots[i] <= u + 1e-12)
    s = _mult(knots, u)
    new = []
    for i in range(len(hpts) + 1):
        if i <= k - deg:
            new.append(hpts[i])
        elif i <= k - s:
            a = (u - knots[i]) / (knots[i + deg] - knots[i])
            p, q = hpts[i - 1], hpts[i]
            new.append(tuple((1 - a) * p[c] + a * q[c] for c in range(4)))
        else:
            new.append(hpts[i - 1])
    return knots[:k + 1] + [u] + knots[k + 1:], new


def _clamp_h(knots, deg, hpts):
    """Clamp a homogeneous B-spline to its domain [knots[deg], knots[n]] without changing it."""
    knots = [float(k) for k in knots]
    n = len(hpts)
    a, b = knots[deg], knots[n]
    for u in (a, b):
        while _mult(knots, u) < deg:
            knots, hpts = _insert(knots, deg, hpts, u)
    last_a = max(i for i in range(len(knots)) if abs(knots[i] - a) < 1e-12)
    first_b = min(i for i in range(len(knots)) if abs(knots[i] - b) < 1e-12)
    start = last_a - deg                 # C(a) = P[last_a - deg] once a has multiplicity >= deg
    new_pts = hpts[start:first_b]        # C(b) = P[first_b - 1]
    new_knots = [a] * (deg + 1) + knots[last_a + 1:first_b] + [b] * (deg + 1)
    return new_knots, new_pts


def clamp_curve(crv):
    """(degree, knots, points, weights) -> the same curve with clamped knots."""
    deg, knots, pts, w = crv
    W = list(w) if w is not None else [1.0] * len(pts)
    h = [(p[0] * x, p[1] * x, p[2] * x, x) for p, x in zip(pts, W)]
    k2, h2 = _clamp_h(knots, deg, h)
    P = [(q[0] / q[3], q[1] / q[3], q[2] / q[3]) for q in h2]
    W2 = [q[3] for q in h2]
    rational = any(abs(x - W2[0]) > 1e-12 for x in W2) or abs(W2[0] - 1.0) > 1e-12
    return deg, k2, P, (W2 if rational else None)


def nurbs_curve(points4, order, cyclic=False, bezier=False, endpoint=False):
    """A Blender NURBS spline: points4 = [(x, y, z, w)] (Blender stores positions and weights)."""
    pts = [tuple(map(float, p[:3])) for p in points4]
    w = [float(p[3]) if len(p) > 3 else 1.0 for p in points4]
    order = max(2, min(order, len(pts)))
    knots = blender_knots(len(pts), order, cyclic, bezier, endpoint)
    if cyclic:                                  # unroll: the first order-1 points again at the end
        pts = pts + pts[:order - 1]
        w = w + w[:order - 1]
    rational = any(abs(x - 1.0) > 1e-12 for x in w)
    return clamp_curve((order - 1, knots, pts, w if rational else None))


def poly_curve(points, cyclic=False):
    pts = [tuple(map(float, p[:3])) for p in points]
    if cyclic:
        pts = pts + [pts[0]]
    n = len(pts)
    return 1, [0.0] + [float(k) for k in range(n)] + [float(n - 1)], pts, None


def bezier_curve(points, handles_left, handles_right, cyclic=False):
    """A Blender Bezier spline as one cubic B-spline (knots of multiplicity 3 at the joints)."""
    P = [tuple(map(float, p)) for p in points]
    L = [tuple(map(float, p)) for p in handles_left]
    R = [tuple(map(float, p)) for p in handles_right]
    segs = len(P) - 1 + (1 if cyclic else 0)
    cps = [P[0]]
    for s in range(segs):
        a, b = s, (s + 1) % len(P)
        cps += [R[a], L[b], P[b]]
    knots = [0.0] * 4 + [float(k) for k in range(1, segs) for _ in range(3)] + [float(segs)] * 4
    return 3, knots, cps, None


def nurbs_surface(points4_vu, nu, nv, order_u, order_v, flags_u=(False, False, False),
                  flags_v=(False, False, False)):
    """A Blender NURBS surface spline. points4_vu: Blender's order, u fastest:
    point (u=i, v=j) = points4_vu[j * nu + i]. flags = (cyclic, bezier, endpoint).
    Returns (du, dv, ku, kv, nu, nv, points, weights) with the u index outer."""
    grid = [[tuple(map(float, points4_vu[j * nu + i])) for j in range(nv)] for i in range(nu)]
    # rows along v for every u: clamp in v
    rows = [nurbs_curve(grid[i], order_v, *flags_v) for i in range(nu)]
    dv, kv = rows[0][0], rows[0][1]
    nv2 = len(rows[0][2])
    rows_h = []
    for crv in rows:
        w = crv[3] or [1.0] * len(crv[2])
        rows_h.append([(p[0], p[1], p[2], x) for p, x in zip(crv[2], w)])
    # columns along u for every new v index: clamp in u
    cols = [nurbs_curve([rows_h[i][j] for i in range(nu)], order_u, *flags_u) for j in range(nv2)]
    du, ku = cols[0][0], cols[0][1]
    nu2 = len(cols[0][2])
    pts, ws = [], []
    for i in range(nu2):
        for j in range(nv2):
            pts.append(cols[j][2][i])
            ws.append(cols[j][3][i] if cols[j][3] is not None else 1.0)
    rational = any(abs(x - 1.0) > 1e-12 for x in ws)
    return du, dv, ku, kv, nu2, nv2, pts, (ws if rational else None)
