# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Alias puts the spans of an Automatic offset (Curve & COS Offset, Surface Offset): the rule found from its
recorded results (alias_check/OFFSET_2027.md, "Automatic: the span rule"). Plain numpy, no Blender data."""

import numpy as np

REFINE_STEP = 0.39      # Newton's first step to the peak, in sample steps: a longer one is not followed (fitted)
DAMPING = 0.05          # one damped (Levenberg-Marquardt) step is made instead: the matrix' diagonal times 1 + this
NEAR = 0.02             # a Greville point nearer to the peak than this share of its interval: the break goes to the peak
SMALL_MM = 0.01         # below this deviation (mm) the sample itself is taken
MIN_SPAN_MM = 0.1       # Alias' default Min. Spans Length
MAX_SPANS = 100


def sample_count(spans, degree=3):
    """Samples per span: 6 for up to 14 spans, 4 from 15 on (Alias 2027.1, degree 3); at least 2 x degree up to 14
    spans (degree 5: 10), from 15 on degree + 1 (not compared)."""
    return max(6, 2 * degree) if spans < 15 else max(4, degree + 1)


def end_weighted_fit(N, O):
    """Alias' least squares: all CVs solved with the two end samples weighted 10, then the first and last CV put on
    the end samples."""
    w = np.ones(len(O))
    w[0] = w[-1] = 10.0
    Q = np.linalg.lstsq(N * w[:, None], O * w[:, None], rcond=None)[0]
    Q[0], Q[-1] = O[0], O[-1]
    return Q


def greville_break(breaks, t, degree=3, near=True):
    """The new break that puts a Greville point (mean of `degree` consecutive knots, in the breaks' parameter) on t.
    It may lie in another span than t. When one is nearly there already, the break is t itself."""
    if degree < 2:
        return t
    k = np.array([breaks[0]] * (degree - 1) + list(breaks) + [breaks[-1]] * (degree - 1), dtype=np.float64)
    G = np.array([k[i:i + degree].mean() for i in range(len(k) - degree + 1)])
    i = min(max(int(np.searchsorted(G, t, side="right")) - 1, 0), len(G) - 2)
    s = degree * t - float(k[i + 1:i + degree].sum())
    lo, hi = float(k[i]), float(k[i + degree])
    if near and min(s - lo, hi - s) < NEAR * (hi - lo):
        return t
    return s


def keep_clear(breaks, s, gap, length=None, min_length=0.0):
    """s, moved to `gap` from the nearest break when it is closer (Alias' Min. Spans Length); None: no room.
    length(a, b): arc length, for a break closer than min_length along the curve."""
    near = min(breaks, key=lambda x: abs(x - s))
    if abs(s - near) >= gap and not (length is not None and length(near, s) < min_length):
        return s
    side = 1.0 if s >= near - 1e-12 * max(1.0, abs(near)) else -1.0
    for d in (side, -side):
        x = near + d * gap
        if breaks[0] < x < breaks[-1] and min(abs(x - y) for y in breaks) >= gap * (1.0 - 1e-6):
            return x
    return None


class Deviation:
    """How far a curve R(u) is from the offset by d of C(t). C(t), R(u): functions giving (point, 1st, 2nd
    derivative). target: the exact offset's own function (a curve leaving the offset plane); the distance is then
    measured to it instead of to the original."""

    def __init__(self, C, d, lo, hi, target=None):
        self.X = target or C
        self.d = 0.0 if target else abs(d)
        self.to_offset = target is not None
        self.lo, self.hi = lo, hi

    def foot(self, p, t):
        for _ in range(40):
            c, b, bb = self.X(t)
            r = c - p
            den = float(b @ b + r @ bb)
            if den == 0.0 or (self.to_offset and den < 0.0):
                den = float(b @ b) or 1.0
            q = min(max(t - float(r @ b) / den, self.lo), self.hi)
            if abs(q - t) < 1e-13 * (self.hi - self.lo):
                t = q
                break
            t = q
        return float(np.linalg.norm(self.X(t)[0] - p)) - self.d, t

    def newton(self, R, u, t):
        """One step (du, dt) to where the line between the two curves is square to both."""
        p, a, aa = R(u)
        c, b, bb = self.X(t)
        r = p - c
        J = np.array([[a @ a + r @ aa, -(a @ b)], [a @ b, r @ bb - b @ b]])
        try:
            return -np.linalg.solve(J, np.array([r @ a, r @ b]))
        except np.linalg.LinAlgError:
            return None

    def peak(self, R, u, t, ulo, uhi):
        """(deviation, t) at the local peak next to the sample (u, t); None when Newton leaves the curve."""
        for _ in range(40):
            q = self.newton(R, u, t)
            if q is None:
                return None
            u, t = u + float(q[0]), t + float(q[1])
            if not (ulo < u < uhi and self.lo < t < self.hi):
                return None
            if max(abs(float(q[0])), abs(float(q[1]))) < 1e-13 * (self.hi - self.lo):
                break
        return float(np.linalg.norm(R(u)[0] - self.X(t)[0])) - self.d, t

    def pushed(self, R, u, t, ulo, uhi):
        """(deviation, t) after one damped step uphill from the sample (the peak was too far to follow). It starts
        where the sample deviates more: the result's point with its foot on the exact offset, or the offset's point at
        the sample's own t with its foot on the result."""
        tk = t
        p, a, aa = R(u)
        e0, t0 = self.foot(p, tk)
        side = p - self.X(t0)[0]

        def offset(t):
            """The exact offset's point, the original's derivatives and the speed ratio offset / original."""
            c, b, bb = self.X(t)
            b2 = float(b @ b) or 1.0
            n = side - b * (float(side @ b) / b2)
            n = n / (float(np.linalg.norm(n)) or 1.0)
            return c + self.d * n, b, n, 1.0 - self.d * float(bb @ n) / b2, float(bb @ n)

        q = offset(tk)[0]
        v = u
        for _ in range(40):
            p1, a1, aa1 = R(v)
            r = p1 - q
            h = float(r @ a1) / (float(a1 @ a1 + r @ aa1) or 1.0)
            v = min(max(v - h, ulo), uhi)
            if abs(h) < 1e-14 * (uhi - ulo):
                break
        p1, a1, aa1 = R(v)
        if float(np.linalg.norm(p1 - q)) > abs(e0):
            u, t0, p, a, aa = v, tk, p1, a1, aa1
        q, b, n, f, bn = offset(t0)
        r = p - q
        b = b * f                                       # the exact offset's derivative; its second one along n: bn * f
        k = 1.0 + DAMPING
        H = np.array([[float(a @ a + r @ aa) * k, -float(a @ b)],
                      [-float(a @ b), float(b @ b - (r @ n) * bn * f) * k]])
        try:
            du = float(np.linalg.solve(H, np.array([r @ a, -(r @ b)]))[0])
        except np.linalg.LinAlgError:
            return e0, t0
        e1, t1 = self.foot(R(min(max(u + du, ulo), uhi))[0], t0)
        return e1, min(max(t0 + t1 - self.foot(p, t0)[1], self.lo), self.hi)


def next_break(breaks, ts, us, e, R, dev, tol, small, gap, length=None, min_length=0.0, degree=3):
    """(the largest deviation, the new break or None when within tol / no room) of a fit R sampled at the
    original's parameters ts = the result's us with the signed deviations e.
    gap(s): the smallest distance to another break there, in the original's parameter."""
    ag = np.abs(e)
    top = float(ag.max())
    ns = (len(ts) - 1) // (len(breaks) - 1)
    order = [int(np.flatnonzero(ag >= top * (1.0 - 1e-6))[-1])]      # equal ones (a symmetric curve): the last
    order += [int(k) for k in np.argsort(-ag) if int(k) != order[0] and ag[k] > tol]
    done = []
    for n, k in enumerate(order):
        if any(abs(k - x) < ns for x in done):
            continue
        done.append(k)
        u, t, M = float(us[k]), float(ts[k]), float(ag[k])
        far = False
        if not dev.to_offset:
            q = dev.newton(R, u, t)
            if q is None:
                far = True
            else:
                # the mean sample step of the span on that side
                j = (min(k, len(ts) - 2) if q[0] > 0 or k == 0 else k - 1) // ns * ns
                hu, ht = (us[j + ns] - us[j]) / ns, (ts[j + ns] - ts[j]) / ns
                far = max(abs(q[0]) / max(hu, 1e-300), abs(q[1]) / ht) > REFINE_STEP
        pk = None if far else dev.peak(R, u, t, float(us[0]), float(us[-1]))
        at = t
        if pk is not None:
            M, at = max(M, abs(pk[0])), pk[1]
        elif M > small and not dev.to_offset:
            e1, at = dev.pushed(R, u, t, float(us[0]), float(us[-1]))
            M = max(M, abs(e1))                         # the tolerance is compared there, not at the sample
        if n == 0:
            top = M
        if M <= tol:
            return top, None
        s = greville_break(breaks, at, degree, near=pk is not None or M > small)
        s = keep_clear(breaks, s, gap(s), length, min_length)
        if s is not None:
            return top, s
    return top, None
