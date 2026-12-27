# SPDX-License-Identifier: GPL-3.0-or-later
"""Rail Surface as Alias 2027.1 builds it (alias_check/RAIL_2027.md, recorded 2026-12-26; the recorded CVs are met within 1e-5 mm, with
two generation curves within 4e-4 mm).

Sections of the generation curve are put at `sites` along the rail and interpolated on the surface's knots along the rail:
- One rail: the frame is turned from each site to the next by the smallest rotation between the rail's tangents; Scale Xform and Rotate Xform
  grow evenly with the rail's parameter; Parallel does not turn at all.
- Two rails, Scale / Non-prop scale: each CV of the generation curve sits in a frame on the line between the rails whose up direction is mixed from
  the two rails' derivatives (their lengths count), at the CV's place along the curve (its Greville parameter, not its position).
- Two generation curves: both in those frames (one rail: swept from either end), the second's share after `share`.
- Rotate no-trim / Rotate & trim: the curve carried rigidly from site to site (`rotate_sections`).
Lengths are scene units. Used for histories with the key "rule": "ALIAS2027"; `build` returns None for what was not recorded (rational
rails, two rational generation curves, spans that cannot hold the inputs exactly) and the older construction is used."""

import numpy as np

RULE = "ALIAS2027"
BLEND_MIN, BLEND_MAX = 0.17, 0.83               # Gen. Blend Value beyond these changes nothing in Alias


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-300)


def _domain(c):
    return float(c[1][c[0]]), float(c[1][-c[0] - 1])


def unit_knots(c):
    a, b = _domain(c)
    return [min(max((float(x) - a) / (b - a), 0.0), 1.0) for x in c[1]]


def greville(k, p):
    return np.array([sum(k[i + 1:i + p + 1]) / p for i in range(len(k) - p - 1)])


def sites(k, p):
    """Where the sections are: the breaks and p - 1 more, at 1/p, 2/p .. of the first and of the last span (half of them each, the odd one in
    the first). With knots of higher multiplicity (not recorded) the Greville parameters."""
    br = sorted(set(round(float(x), 12) for x in k))
    if len(br) + p - 1 != len(k) - p - 1:
        return greville(k, p)
    if len(br) == 2:
        return np.arange(p + 1) / p
    first = p // 2
    last = p - 1 - first
    h0, h1 = (br[1] - br[0]) / p, (br[-1] - br[-2]) / p
    return np.array([br[0]] + [br[0] + h0 * i for i in range(1, first + 1)] + br[1:-1]
                    + [br[-1] - h1 * i for i in range(last, 0, -1)] + [br[-1]])


class _Curve:
    """a curve on 0 .. 1: points and derivatives by that parameter"""
    def __init__(self, sc, c):
        self.sc, self.c, (self.a, self.b) = sc, c, _domain(c)

    def __call__(self, t):
        return np.array(self.sc.curve_eval(self.c, self.a + (self.b - self.a) * float(t), 0)[0], dtype=np.float64)

    def d(self, t):
        return np.array(self.sc.curve_eval(self.c, self.a + (self.b - self.a) * float(t), 1)[1], dtype=np.float64) * (self.b - self.a)

    def closest(self, q):
        return (float(self.sc.curve_closest(self.c, tuple(map(float, q)))[0]) - self.a) / (self.b - self.a)

    def lengths(self, ts):
        """arc length from 0 to each parameter"""
        x, w = np.polynomial.legendre.leggauss(12)
        br = sorted(set(unit_knots(self.c)))
        out = []
        for t in ts:
            cuts = [x_ for x_ in br if x_ < t - 1e-12] + [t]
            s = 0.0
            for a, b in zip(cuts[:-1], cuts[1:]):
                for i in range(4):                  # quarters of a span: well below 1e-9 of the length
                    lo, h = a + (b - a) * i / 4, (b - a) / 4
                    s += h / 2 * sum(wi * float(np.linalg.norm(self.d(lo + h * (xi + 1) / 2))) for xi, wi in zip(x, w))
            out.append(s)
        return np.array(out)


def share(x, blend):
    """The second generation curve's share at the fraction x of rail 1's length between the two: a cubic from 0 to 1 with end slopes m and 1 / m,
    one half at x = Gen. Blend Value."""
    b = min(max(float(blend), BLEND_MIN), BLEND_MAX)
    # m b (1-b)^2 - b^2 (1-b) / m + b^2 (3 - 2b) = 1/2
    p, q, r = b * (1 - b) ** 2, b * b * (1 - b), b * b * (3 - 2 * b) - 0.5
    m = (-r + (r * r + 4 * p * q) ** 0.5) / (2 * p)
    x = np.clip(np.asarray(x, dtype=np.float64), 0.0, 1.0)
    return m * x * (1 - x) ** 2 - x * x * (1 - x) / m + x * x * (3 - 2 * x)


def smallest_turn(a, b):
    """the rotation by the smallest angle that takes direction a to b"""
    a, b = _unit(a), _unit(b)
    v, d = np.cross(a, b), float(a @ b)
    if d < -1.0 + 1e-12:                        # opposite: about any line square to a
        x = _unit(np.cross(a, [1.0, 0.0, 0.0] if abs(a[0]) < 0.9 else [0.0, 1.0, 0.0]))
        return 2.0 * np.outer(x, x) - np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1.0 + d)


def turn_about(axis, angle):
    x, y, z = _unit(axis)
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * K + (1.0 - np.cos(angle)) * K @ K


def one_rail_sections(P, rail, ts, end_scale, angle, parallel, start=0.0):
    """start: the rail's parameter the generation curve sits at (1: swept backward, `ts` run down)"""
    r0, R, out = rail(start), np.eye(3), []
    before = rail.d(start)
    for t in ts:
        if not parallel:
            T = rail.d(t)
            R = smallest_turn(before, T) @ R
            before = T
        M = turn_about(before, np.radians(angle) * t) @ R if abs(angle) > 1e-12 else R
        out.append(rail(t) + (P - r0) @ M.T * (1.0 + (end_scale - 1.0) * t))
    return np.array(out)


def one_rail_two(P, rail, ts, blend, parallel):
    """two generation curves on one rail: the first swept from the rail's start, the second backward from its end, mixed by `share`"""
    A = one_rail_sections(P[0], rail, ts, 1.0, 0.0, parallel)
    B = one_rail_sections(P[1], rail, ts[::-1], 1.0, 0.0, parallel, 1.0)[::-1]
    s = rail.lengths(ts)
    s = share(s / s[-1], blend)[:, None, None]
    return A * (1.0 - s) + B * s


def two_rail_sections(profs, ra, rb, ts, W, blend, nonprop):
    def frame(t, w):
        a = ra(t)
        ch = rb(t) - a
        L = max(float(np.linalg.norm(ch)), 1e-300)
        e1 = ch / L
        g = ra.d(t) * (1.0 - w) + rb.d(t) * w
        e3 = _unit(g - e1 * float(g @ e1))
        return a, L, np.array([e1, np.cross(e3, e1), e3])

    def size(L):
        return np.array([L, 1.0, 1.0]) if nonprop else np.array([L, L, L])
    local, at = [], []
    for P in profs:
        u0, u1 = ra.closest(P[0]), rb.closest(P[-1])
        u = u0 if np.linalg.norm(ra(u0) - P[0]) <= np.linalg.norm(rb(u1) - P[-1]) else u1
        at.append(u)
        rows = []
        for q, w in zip(P, W):
            o, L, F = frame(u, w)
            rows.append(F @ (q - o) / size(L))
        local.append(np.array(rows))
    if len(profs) == 2:
        s = ra.lengths(at + list(ts))
        if abs(s[1] - s[0]) < 1e-9 * max(s.max(), 1e-300):
            return None
        shares = share((s[2:] - s[0]) / (s[1] - s[0]), blend)     # (counted from the first picked curve, whichever comes first on the rail)
    out = []
    for i, t in enumerate(ts):
        X = local[0] if len(profs) == 1 else local[0] * (1.0 - shares[i]) + local[1] * shares[i]
        row = []
        for x, w in zip(X, W):
            o, L, F = frame(t, w)
            row.append(o + F.T @ (x * size(L)))
        out.append(row)
    return np.array(out)


def lagrange(xs, x):
    """each node's share at x"""
    return np.array([np.prod([(x - b) / (a - b) for j, b in enumerate(xs) if j != i]) for i, a in enumerate(xs)])


def build_many(sc, profiles, rails, nonprop=False, parallel=False, blend=0.5):
    """Three and more generation curves (Alias' 2+, alias_check/RAIL_2027.md "Three and more generation curves"): the surface from the first to the last
    of them along rail 1, a knot at every generation curve; between them each one's shape in the rails' frame, mixed by the polynomial through
    all of them over rail 1's length. One rail, rails of degree 1 or 2, and five or more curves (Alias' mix is not known there, this is the
    nearest): the two neighbours'.
    None: not to be built so."""
    from .curveedit import basis_matrix
    from .surfopts import compatible_pair, curve_part
    from .surftools import compatible_rails
    if any(c[3] is not None for c in list(profiles) + list(rails)):
        return None

    def basis(k, p, t):
        return np.asarray(basis_matrix(list(k), p, np.asarray(t, dtype=np.float64)), dtype=np.float64)
    full = [_Curve(sc, r) for r in rails]

    def ends(c):
        return [np.array(sc.curve_eval(c, x, 0)[0]) for x in _domain(c)]
    at = []
    for c in profiles:
        a, b = ends(c)
        if len(full) == 1:                      # the end that lies on the rail
            u, v = full[0].closest(a), full[0].closest(b)
            at.append((u if np.linalg.norm(full[0](u) - a) <= np.linalg.norm(full[0](v) - b) else v,))
        else:
            at.append((full[0].closest(a), full[1].closest(b)))
    order = sorted(range(len(profiles)), key=lambda i: at[i][0])
    at, profiles = [at[i] for i in order], [profiles[i] for i in order]
    if any(b[j] - a[j] < 1e-4 for a, b in zip(at, at[1:]) for j in range(len(full))):
        return None
    lo, hi = at[0], at[-1]
    rails = [curve_part(sc, r, a if a > 1e-9 else 0.0, b if b < 1.0 - 1e-9 else 1.0) for r, a, b in zip(rails, lo, hi)]
    at = [(p[0] - lo[0]) / (hi[0] - lo[0]) for p in at]
    rails = list(compatible_rails(sc, *rails)) if len(rails) == 2 else rails
    r = [_Curve(sc, c) for c in rails]
    for _again in range(2):                     # every curve on the knots of all
        for i in range(1, len(profiles)):
            profiles[0], profiles[i] = compatible_pair(sc, profiles[0], profiles[i])
    P = [np.array(c[2], dtype=np.float64) for c in profiles]
    if len({x.shape for x in P}) != 1:
        return None
    pd, pk, rd, rk = profiles[0][0], unit_knots(profiles[0]), rails[0][0], unit_knots(rails[0])
    at[0], at[-1] = 0.0, 1.0
    for i, u in enumerate(at):
        x = min(rk, key=lambda k: abs(k - u))
        if abs(x - u) < 1e-6:
            at[i] = x
        else:
            rk = sorted(rk + [u])
    ts, W = sites(rk, rd), greville(pk, pd)
    ln = r[0].lengths(at + list(ts))
    nodes, along = ln[:len(at)], ln[len(at):]
    scale = max(float(nodes[-1]), 1e-300)
    def shares(x, near):
        if not near:
            return lagrange(nodes / scale, x / scale)
        i = min(max(int(np.searchsorted(nodes, x, side="right")) - 1, 0), len(nodes) - 2)
        s = float(share((x - nodes[i]) / (nodes[i + 1] - nodes[i]), blend))
        return np.array([1.0 - s if j == i else s if j == i + 1 else 0.0 for j in range(len(nodes))])
    held = {j: i for i, u in enumerate(at) for j, t in enumerate(ts) if abs(t - u) < 1e-9}
    if len(r) == 1:
        moved = []                              # each curve carried along the rail both ways
        for Q, u in zip(P, at):
            row = [None] * len(ts)
            for js in ([j for j in range(len(ts)) if ts[j] >= u], [j for j in range(len(ts) - 1, -1, -1) if ts[j] < u]):
                if js:
                    for j, S in zip(js, one_rail_sections(Q, r[0], [ts[j] for j in js], 1.0, 0.0, parallel, u)):
                        row[j] = S
            moved.append(row)
        out = [sum(s * m[j] for s, m in zip(shares(along[j], True), moved)) for j in range(len(ts))]
    else:
        def size(L):
            return np.array([L, 1.0, 1.0]) if nonprop else np.array([L, L, L])

        def frame(t, w):
            a = r[0](t)
            ch = r[1](t) - a
            L = max(float(np.linalg.norm(ch)), 1e-300)
            e1 = ch / L
            g = r[0].d(t) * (1.0 - w) + r[1].d(t) * w
            e3 = _unit(g - e1 * float(g @ e1))
            return a, L, np.array([e1, np.cross(e3, e1), e3])
        local = []
        for Q, u in zip(P, at):
            rows = []
            for q, w in zip(Q, W):
                o, L, F = frame(u, w)
                rows.append(F @ (q - o) / size(L))
            local.append(np.array(rows))
        on = all(np.linalg.norm(full[1](full[1].closest(Q[-1])) - Q[-1]) < 1e-4 * scale for Q in P)
        out = []
        for j, t in enumerate(ts):
            X = sum(s * x for s, x in zip(shares(along[j], len(P) > 4 or rd < 3), local))
            row = []
            for x, w in zip(X, W):
                o, L, F = frame(t, w)
                row.append(o + F.T @ (x * size(L)))
            if on:
                row[-1] = r[1](t)
            out.append(np.array(row))
    for j, i in held.items():
        out[j] = P[i]
    n, m = len(ts), len(W)
    C = np.linalg.solve(basis(rk, rd, ts), np.array(out).reshape(n, -1)).reshape(n, m, 3).transpose(1, 0, 2)
    return (pd, rd, [float(x) for x in pk], [float(x) for x in rk], m, n, [tuple(map(float, q)) for q in C.reshape(-1, 3)], None)


def rotate_sections(gen, P, W, N, ra, rb, ts, trim):
    """The generation curve carried rigidly: at each step the turn of the frame (line between the rails, rail 1's tangent), then a turn about rail 1's
    tangent that brings the curve's point at rail 2's distance as near as it can to the direction of rail 2, then the smallest rotation onto it.
    With trim only the part up to rail 2, taken on the curve's own knots."""
    from .units import mm_per_unit
    u0 = ra.closest(P[0])
    o0 = ra(u0)
    ss = np.linspace(0.0, 1.0, 401)
    dist = np.array([float(np.linalg.norm(gen(s) - o0)) for s in ss])

    def contact(L):
        if abs(dist[-1] - L) < 1e-9 * max(L, 1e-300):
            return 1.0
        i = np.nonzero((dist[:-1] - L) * (dist[1:] - L) <= 0.0)[0]
        if len(i) == 0:
            raise ValueError(f"Rotate: the generation curve does not reach rail 2 ({L * mm_per_unit():.4g} mm apart, the curve "
                             f"reaches {dist.max() * mm_per_unit():.4g} mm)")
        lo, hi = float(ss[i[-1]]), float(ss[i[-1] + 1])
        up = dist[i[-1]] <= L
        for _k in range(60):
            mid = 0.5 * (lo + hi)
            if (float(np.linalg.norm(gen(mid) - o0)) <= L) == up:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def base(t):
        e1 = _unit(rb(t) - ra(t))
        T = ra.d(t)
        y = _unit(T - e1 * float(T @ e1))
        return np.array([e1, y, np.cross(e1, y)])

    def run(order):
        R, before, res = np.eye(3), base(u0), {}
        for i in order:
            t = float(ts[i])
            F, ch, T = base(t), rb(t) - ra(t), _unit(ra.d(t))
            s = contact(float(np.linalg.norm(ch)))
            v = gen(s) - o0
            R = F.T @ before @ R
            w = R @ v
            a, b = w - T * float(w @ T), ch - T * float(ch @ T)
            if np.linalg.norm(a) > 1e-9 * np.linalg.norm(w) and np.linalg.norm(b) > 1e-9 * np.linalg.norm(ch):
                R = turn_about(T, float(np.arctan2(np.cross(a, b) @ T, a @ b))) @ R
            R = smallest_turn(R @ v, ch) @ R
            before = F
            C = np.linalg.solve(N, np.array([gen(s * g) for g in W])) if trim and s < 1.0 else P
            res[i] = ra(t) + (C - o0) @ R.T
        return res
    n = len(ts)
    done = run([i for i in range(n) if ts[i] >= u0 - 1e-9])
    done.update(run([i for i in reversed(range(n)) if ts[i] < u0 - 1e-9]))
    return np.array([done[i] for i in range(n)])


def _held(c, basis, degree, spans):
    """The curve's points at the new knots' own Greville parameters interpolated there: (knots, CVs), or None if that is not the curve itself."""
    k = [0.0] * (degree + 1) + [i / spans for i in range(1, spans)] + [1.0] * (degree + 1)
    g = greville(k, degree)
    C = np.linalg.solve(basis(k, degree, g), np.array([c(t) for t in g]))
    ts = np.linspace(0.0, 1.0, 8 * len(g) + 1)
    X = np.array([c(t) for t in ts])
    off = float(np.abs(basis(k, degree, ts) @ C - X).max())
    return (k, C) if off < 1e-6 * max(float(np.linalg.norm(X.max(axis=0) - X.min(axis=0))), 1e-300) else None


def build(sc, profiles, rails, blend=0.5, transform="SCALE", end_scale=1.0, angle=0.0, parallel=False, explicit=None):
    """The rail surface (U the generation curve, V the rail) or None (see the module's text). The curves run as `surftools.orient_rails` leaves
    them, two rails share degree and knots (`compatible_rails`). explicit: (generation degree, rail degree, generation spans, rail spans)."""
    from .curveedit import basis_matrix
    if any(r[3] is not None for r in rails) or len(profiles) > 2:
        return None
    weights = profiles[0][3]
    if weights is not None and (len(profiles) == 2 or explicit or transform in ("ROTATE", "ROTATE_TRIM")):
        return None

    def basis(k, p, t):
        return np.asarray(basis_matrix(list(k), p, np.asarray(t, dtype=np.float64)), dtype=np.float64)
    if len(profiles) == 2:
        from .surfopts import compatible_pair
        profiles = list(compatible_pair(sc, profiles[0], profiles[1]))
        if any(c[3] is not None for c in profiles):
            return None
    r = [_Curve(sc, c) for c in rails]
    if len(r) == 2 and (rails[0][0] != rails[1][0] or len(rails[0][1]) != len(rails[1][1])
                        or not np.allclose(unit_knots(rails[0]), unit_knots(rails[1]), atol=1e-9)):
        return None
    pd, pk, rd, rk = profiles[0][0], unit_knots(profiles[0]), rails[0][0], unit_knots(rails[0])
    P = [np.array(c[2], dtype=np.float64) for c in profiles]
    if explicit:
        pd, rd = int(explicit[0]), int(explicit[1])
        held = [_held(_Curve(sc, c), basis, pd, int(explicit[2])) for c in profiles]
        along = [_held(c, basis, rd, int(explicit[3])) for c in r]
        if any(x is None for x in held + along):
            return None
        pk, P, rk = held[0][0], [x[1] for x in held], along[0][0]
    ts, W = sites(rk, rd), greville(pk, pd)
    if len(r) == 1 and len(P) == 2:
        S = one_rail_two(P, r[0], ts, blend, parallel)
    elif len(r) == 1:
        S = one_rail_sections(P[0], r[0], ts, end_scale, angle, parallel)
    elif transform in ("ROTATE", "ROTATE_TRIM") and len(P) == 1:
        S = rotate_sections(_Curve(sc, profiles[0]), P[0], W, basis(pk, pd, W), r[0], r[1], ts, transform == "ROTATE_TRIM")
    else:
        S = two_rail_sections(P, r[0], r[1], ts, W, blend, transform == "NONPROP")
    if S is None:
        return None
    n, m = len(ts), len(W)
    C = np.linalg.solve(basis(rk, rd, ts), S.reshape(n, -1)).reshape(n, m, 3).transpose(1, 0, 2)
    w = None if weights is None else [float(x) for x in weights for _j in range(n)]
    return (pd, rd, [float(x) for x in pk], [float(x) for x in rk], m, n, [tuple(map(float, q)) for q in C.reshape(-1, 3)], w)
