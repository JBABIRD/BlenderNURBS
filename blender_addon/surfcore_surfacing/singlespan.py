# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Fillet's Single Span: a fillet made of patches of one span each way. Surfcore's own, Alias has no such option.

Where one patch cannot follow the fillet within tolerance the edge gets more patches, not more spans. The core gives the fillet
as strips, one between each two joints of the input surfaces, each fitted closely to the exact sections (Surface Type "STRIPS").
Here they are read as one surface along the whole chain, S(s across, t along), and fitted again: Bezier across (the section's
own degree), a spline along with one span a patch that keeps three derivatives where patches meet (two below degree 6), so
neighbours are G2 to each other. First joints: where the input surfaces meet; then the patch that misses most is divided until
all are within tolerance or the most patches are reached. The result is measured on the input surfaces themselves.

Plain numpy and the core `sc`, no Blender. Core surfaces as the core gives a fillet: U across, V along."""
import json
from math import comb

import numpy as np

TOP_DEGREE = 7          # the highest degree of a patch
SAFE = 0.85             # the part of the tolerance the fit may use against the strips (the rest: the strips' own error)


# ---- splines

def basis(ts, knots, p):
    """Values and first derivatives at `ts` of all B-splines of degree p on `knots`: two arrays (points, splines)."""
    t, k = np.atleast_1d(np.asarray(ts, float)), np.asarray(knots, float)
    last = np.nonzero(np.diff(k) > 0)[0][-1]
    b = ((t[:, None] >= k[:-1]) & (t[:, None] < k[1:])).astype(float)
    b[t >= k[last + 1], last] = 1.0
    d = np.zeros_like(b)
    for q in range(1, p + 1):
        m = b.shape[1] - 1
        left, right = k[q:q + m] - k[:m], k[q + 1:q + 1 + m] - k[1:1 + m]
        il, ir = np.divide(1.0, left, out=np.zeros(m), where=left > 0), np.divide(1.0, right, out=np.zeros(m), where=right > 0)
        if q == p:
            d = q * (b[:, :m] * il - b[:, 1:m + 1] * ir)
        b = (t[:, None] - k[:m]) * il * b[:, :m] + (k[q + 1:q + 1 + m] - t[:, None]) * ir * b[:, 1:m + 1]
    return b, d


def bernstein(s, m):
    """Values and first derivatives of the Bernstein polynomials of degree m."""
    s = np.atleast_1d(np.asarray(s, float))
    f = lambda n: np.stack([comb(n, i) * s ** i * (1 - s) ** (n - i) for i in range(n + 1)], axis=1)
    low = np.pad(f(m - 1), ((0, 0), (1, 1)))
    return f(m), m * (low[:, :-1] - low[:, 1:])


def bezier_knots(p):
    return [0.0] * (p + 1) + [1.0] * (p + 1)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-300)


def _angle(a, b):
    """Degrees between unit vectors, also exact when small."""
    return np.degrees(2.0 * np.arcsin(np.clip(0.5 * np.linalg.norm(a - b, axis=-1), 0.0, 1.0)))


# ---- points in space (the two text options)

def points(text):
    """"x y z, x y z ..." or JSON [[x, y, z], ...], in scene units; a fourth number is a distance. [(point, distance or None)]"""
    text = (text or "").strip()
    if not text:
        return []
    try:
        rows = json.loads(text) if text.startswith("[") else [[float(x) for x in p.split()] for p in text.replace(";", ",").split(",") if p.strip()]
        rows = [rows] if rows and not isinstance(rows[0], (list, tuple)) else rows
        out = [([float(x) for x in r[:3]], float(r[3]) if len(r) > 3 else None) for r in rows]
    except (ValueError, TypeError, KeyError) as e:
        raise ValueError(f"points as 'x y z, x y z' please, not {text[:40]!r}") from e
    if any(len(p) != 3 for p, _d in out):
        raise ValueError("a point needs three coordinates: 'x y z, x y z'")
    return out


# ---- the fillet as one surface along the chain

class Chain:
    """The strips of one chain in their order. Column j of the arrays below lies at `t[j]`: 0 .. `length` along the middle of the
    fillet, the same place for all rows (`s`), smooth over the strips' joints."""

    def __init__(self, strips, m, near, per_strip=161):
        self.strips, self.m = strips, m
        self.s = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, 2 * m + 3))
        self.mid = len(self.s) // 2
        n = len(strips)
        self.rows, self.fine = [], np.linspace(0.0, 1.0, 401)
        for f in strips:
            if f[7]:
                raise ValueError("Single Span cannot fit a section with weights")
            net = np.asarray(f[6], float).reshape(f[4], f[5], 3)
            b, d = basis(self.s, f[2], f[0])
            self.rows.append((f, np.einsum("ij,jkd->ikd", b, net), np.einsum("ij,jkd->ikd", d, net)))
        # the length along the middle row up to every place of a strip
        self.speed, self.run = [], []
        for k in range(n):
            v = np.linalg.norm(self._at(k, self.mid, np.linspace(0.0, 1.0, 801))[1], axis=1)
            self.speed.append(v[::2])
            self.run.append(np.r_[0.0, np.cumsum((v[:-2:2] + 4 * v[1::2] + v[2::2]) / 6.0 / 400.0)])
        self.start = np.r_[0.0, np.cumsum([r[-1] for r in self.run])]
        self.length = float(self.start[-1])
        ends = [[self._ends(k, w) for w in (0.0, 1.0)] for k in range(n)]
        a, b = ends[-1][1], ends[0][0]
        self.ring = bool(np.linalg.norm(a[0] - b[0], axis=1).max() < near and _angle(a[1], b[1]).max() < 20.0)
        # where the strips meet: how far their directions along differ (degrees)
        self.bend = [float(_angle(ends[k - 1][1][1], ends[k][0][1]).max()) for k in range(0 if self.ring else 1, n)]
        if self.ring:
            self.bend = self.bend[1:] + self.bend[:1]            # (the last one: where the ring closes)
        # a strip with an oblique end runs at another pace in every row: the pace that goes on smoothly in the next strip
        self.pace = [np.ones(len(self.s)), np.ones(len(self.s))]
        if n > 1 and not self.ring:
            for e, (k, w, o, x) in enumerate(((0, 1, 1, 0), (n - 1, 0, n - 2, 1))):
                r, q = ends[k][w][2], ends[o][x][2]
                pace = (r / r[self.mid]) / (q / q[self.mid])
                if 1e-3 < np.abs(pace - 1.0).max() < 0.5:
                    self.pace[e] = pace
        self._lay(per_strip)

    def _at(self, k, i, w):
        """Row i of strip k at w (0 .. 1): point, d/dw, d/ds."""
        f, P, D = self.rows[k]
        b, d = basis(f[3][0] + (f[3][-1] - f[3][0]) * w, f[3], f[1])
        return b @ P[i], d @ P[i] * (f[3][-1] - f[3][0]), b @ D[i]

    def _ends(self, k, w):
        got = [self._at(k, i, np.array([w])) for i in range(len(self.s))]
        d = np.array([g[1][0] for g in got])
        return np.array([g[0][0] for g in got]), _unit(d), np.linalg.norm(d, axis=1)

    def _place(self, k, t):
        """Where strip k's middle row has run the length t (also a little beyond its ends)."""
        run, v = self.run[k], self.speed[k]
        w = np.interp(t, run, self.fine)
        for _ in range(4):
            j = np.minimum((np.clip(w, 0, 1) * 400).astype(int), 399)
            x = (np.clip(w, 0, 1) - self.fine[j]) * 400
            h = 1 / 400
            y = ((1 + 2 * x) * (1 - x) ** 2 * run[j] + x * (1 - x) ** 2 * h * v[j] + x * x * (3 - 2 * x) * run[j + 1] + x * x * (x - 1) * h * v[j + 1])
            sp = v[j] + (v[j + 1] - v[j]) * x
            y = y + (w - np.clip(w, 0, 1)) * sp
            w = w + (t - y) / np.maximum(sp, 1e-300)
        return w

    def _lay(self, per_strip):
        n, R, L = len(self.strips), len(self.s), self.length
        # the ends' lines: how far the row starts / ends beside the middle one
        off = np.zeros((2, R))
        for e, k in ((0, 0), (1, n - 1)):
            q = self.pace[e]
            if np.ptp(q) > 0:
                w = 1.0 - q if e == 0 else q
                v = self.speed[k]
                off[e] = self.run[k][0] + w * v[0] if e == 0 else (w - 1.0) * v[-1]
        self.off = off
        reach = [self.start[1] if n > 1 else L, self.run[-1][-1] if n > 1 else L]

        def ease(x, D):                                          # 1 at the end, 0 with three derivatives from D on
            return np.where(x < D, np.clip(1.0 - x / D, 0.0, 1.0) ** 4, 0.0)
        # (short end strips: spread over the whole chain)
        flat = [np.abs(off[e]).max() > 0.12 * reach[e] for e in (0, 1)]
        self.w, self.k_of, self.t = [], [], []
        cols, share = [], []
        for k in range(n):
            c = np.linspace(self.start[k], self.start[k + 1], max(per_strip, min(601, int(per_strip * n * self.run[k][-1] / L))))
            # closer together where the strip turns sharply (at most 2 degrees from one column to the next)
            w = np.clip(self._place(k, c - self.start[k]), 0.0, 1.0)
            turn = np.max([_angle(d[1:], d[:-1]) for d in (_unit(self._at(k, i, w)[1]) for i in (0, self.mid, R - 1))], axis=0)
            parts = np.clip(np.ceil(turn / 2.0), 1, 12).astype(int)
            step = (c[-1] - c[0]) / len(c) / parts
            c = np.concatenate([a + (b - a) * np.arange(q) / q for a, b, q in zip(c, c[1:], parts)] + [c[-1:]])
            share.append(np.r_[np.repeat(step, parts), step[-1]])
            cols.append(np.clip(c, 0.0, L))
            self.k_of += [k] * len(c)
        self.t, self.k_of = np.concatenate(cols), np.array(self.k_of)
        # the strips' share of the fit goes by length, not by the number of columns
        self.weight = np.sqrt(np.concatenate(share))
        N = len(self.t)
        self.X, self.Dt, self.Ds = (np.zeros((R, N, 3)) for _ in range(3))
        self.w = np.zeros((R, N))
        for i in range(R):
            ti = self.t.copy()
            for e, x in ((0, self.t), (1, L - self.t)):
                if off[e][i]:
                    ti += off[e][i] * ((1.0 - x / L) if flat[e] else ease(x, reach[e]))
            for k in range(n):
                at = self.k_of == k
                w = self._place(k, ti[at] - self.start[k])
                if k == 0 and self.pace[0][i] != 1.0:
                    w = 1.0 - (1.0 - w) / self.pace[0][i]
                if k == n - 1 and self.pace[1][i] != 1.0:
                    w = w / self.pace[1][i]
                w = np.clip(w, 0.0, 1.0)
                self.w[i, at] = w
                self.X[i, at], self.Dt[i, at], self.Ds[i, at] = self._at(k, i, w)
        self.width = float(np.median(np.linalg.norm(self.X[-1] - self.X[0], axis=1)))
        self.along = _unit(self.Dt)
        self.normal = {i: _unit(np.cross(self.Ds[i], self.Dt[i])) for i in (0, R - 1)}

    def nets(self):
        """The section's Bezier CVs at every column (columns, degree + 1, 3); both ends stay where they are."""
        B = bernstein(self.s, self.m)[0]
        X = self.X.transpose(1, 0, 2)
        Q = np.zeros((X.shape[0], self.m + 1, 3))
        Q[:, 0], Q[:, -1] = X[:, 0], X[:, -1]
        if self.m == 1:
            return Q
        rest = X - np.einsum("ij,njd->nid", B[:, [0, -1]], Q[:, [0, -1]])
        inner = B[:, 1:-1]
        if all(len(set(np.round(f[2], 9))) == 2 for f in self.strips) or self.m < 5:
            Q[:, 1:-1] = np.einsum("ij,njd->nid", np.linalg.pinv(inner), rest)
            return Q
        # a section of several spans: the CVs beside the ends on the section's own tangents (their lengths free)
        N, M = X.shape[0], self.m
        T = [_unit(self.Ds[0]), -_unit(self.Ds[-1])]
        R = len(self.s)
        A = np.zeros((N, 3 * R, 2 + 3 * (M - 3)))
        rest = X - (B[:, 0] + B[:, 1])[None, :, None] * Q[:, :1] - (B[:, -1] + B[:, -2])[None, :, None] * Q[:, -1:]
        for c in range(3):
            A[:, c * R:(c + 1) * R, 0] = B[:, 1] * T[0][:, c:c + 1]
            A[:, c * R:(c + 1) * R, 1] = B[:, -2] * T[1][:, c:c + 1]
            for q in range(M - 3):
                A[:, c * R:(c + 1) * R, 2 + 3 * q + c] = B[:, 2 + q]
        y = rest.transpose(0, 2, 1).reshape(N, -1)
        x = np.linalg.solve(np.einsum("nij,nik->njk", A, A), np.einsum("nij,ni->nj", A, y)[..., None])[..., 0]
        Q[:, 1], Q[:, -2] = Q[:, 0] + x[:, :1] * T[0], Q[:, -1] + x[:, 1:2] * T[1]
        Q[:, 2:-2] = x[:, 2:].reshape(N, M - 3, 3)
        return Q

    def one_span(self, Q):
        """How far the sections' CVs Q are off the strips; from then on the strips count as they are with Q."""
        B, D = bernstein(self.s, self.m)
        X = np.einsum("ij,njd->ind", B, Q)
        off = float(np.linalg.norm(X - self.X, axis=2).max())
        self.X, self.Ds = X, np.einsum("ij,njd->ind", D, Q)
        self.normal = {i: _unit(np.cross(self.Ds[i], self.Dt[i])) for i in self.normal}
        return off

    def off_by(self, nets, nets_t, at, tol, ang):
        """How far sections (their Bezier CVs `nets` and the change of these along) are off the strips at the columns `at`, 1 = the
        tolerance: across the fillet's direction everywhere, the tangent planes along both edges."""
        B, D = bernstein(self.s, self.m)
        off, along = np.einsum("ij,njd->ind", B, nets) - self.X[:, at], self.along[:, at]
        off = off - (off * along).sum(2, keepdims=True) * along
        bad = np.linalg.norm(off, axis=2).max(axis=0) / tol
        for i, normal in self.normal.items():
            n = _unit(np.cross(np.einsum("j,njd->nd", D[i], nets), np.einsum("j,njd->nd", B[i], nets_t)))
            bad = np.maximum(bad, _angle(n, normal[at]) / ang)
        return bad

    def alone(self, Q, a, e, p, tol, ang):
        """How far one polynomial of degree p is off the strips between the places a and e, by itself (1 = the tolerance)."""
        L = self.length
        t = (self.t - a) % L if self.ring else self.t - a
        at = np.nonzero((t >= 0.0) & (t <= (e - a) * (1 + 1e-12)))[0]
        if len(at) < p + 2:
            return 0.0
        B, D = bernstein(t[at] / (e - a), p)
        W = self.weight[at][:, None]
        C = np.linalg.lstsq(B * W, (Q[at] * W[..., None]).reshape(len(at), -1), rcond=None)[0]
        return float(self.off_by((B @ C).reshape(len(at), -1, 3), (D @ C).reshape(len(at), -1, 3), at, tol, ang).max())

    def nearest(self, p):
        """(place along, distance) of the point p."""
        d = np.linalg.norm(self.X - np.asarray(p, float), axis=2).min(axis=0)
        j = int(np.argmin(d))
        return float(self.t[j]), float(d[j])


class Fit:
    """A chain fitted with one span between each two of `joints` [(place, crease)]; an open chain's ends are not listed."""

    def __init__(self, chain, Q, joints, p):
        self.c, self.p, self.joints = chain, p, sorted(joints)
        L, smooth = chain.length, 3 if p >= 6 else 2
        mult = [p if crease else p - smooth for _t, crease in self.joints]
        at = [t for t, _c in self.joints]
        self.n = None
        if chain.ring:
            self.n = sum(mult)
            turns = (p + 1) // self.n + 2
            self.knots = np.concatenate([np.repeat(at, mult) + k * L for k in range(-turns, turns + 1)])
            self.bounds = [*at, at[0] + L]
        else:
            self.knots = np.concatenate([[0.0] * (p + 1), np.repeat(at, mult), [L] * (p + 1)])
            self.bounds = [0.0, *at, L]
        B, D = self.basis(chain.t)
        W = chain.weight[:, None]
        self.cvs = np.linalg.lstsq(B * W, (Q * W[..., None]).reshape(len(Q), -1), rcond=None)[0]
        C = self.cvs.reshape(-1, chain.m + 1, 3)
        self.C, self.nets, self.nets_t = C, np.einsum("ij,jkd->ikd", B, C), np.einsum("ij,jkd->ikd", D, C)

    def basis(self, t):
        t = np.asarray(t, float)
        if self.n is None:
            return basis(t, self.knots, self.p)
        L = self.c.length
        full, slope = basis((t - self.bounds[0]) % L + self.bounds[0], self.knots, self.p)
        out = [np.zeros((len(t), self.n)) for _ in range(2)]
        for i in range(full.shape[1]):
            out[0][:, i % self.n] += full[:, i]
            out[1][:, i % self.n] += slope[:, i]
        return out

    def miss(self, tol, ang):
        """How far every patch is off the strips, 1 = the tolerance."""
        bad = self.c.off_by(self.nets, self.nets_t, slice(None), tol, ang)
        return [float(bad[self.inside(k)].max(initial=0.0)) for k in range(len(self.bounds) - 1)]

    def inside(self, k):
        a, e = self.bounds[k], self.bounds[k + 1]
        t = self.c.t if self.n is None else (self.c.t - self.bounds[0]) % self.c.length + self.bounds[0]
        return (t >= a - 1e-12 * self.c.length) & (t <= e + 1e-12 * self.c.length)

    def edge(self, side, t):
        """Points and unit normals of the fit along its long edge `side` (0 / 1) at the places t."""
        B, D = self.basis(t)
        b, d = bernstein([float(side)], self.c.m)
        q, qt = np.einsum("ij,jkd->ikd", B, self.C), np.einsum("ij,jkd->ikd", D, self.C)
        return np.einsum("j,njd->nd", b[0], q), _unit(np.cross(np.einsum("j,njd->nd", d[0], q), np.einsum("j,njd->nd", b[0], qt)))

    def patches(self):
        """The patches as core surfaces (U across, V along), one span each way."""
        p, m = self.p, self.c.m
        x = 0.5 - 0.5 * np.cos((2 * np.arange(p + 1) + 1) * np.pi / (2 * p + 2))
        back = np.linalg.inv(bernstein(x, p)[0])
        nets = [np.einsum("ij,jkd->kid", back, np.einsum("ij,jkd->ikd", self.basis(a + (e - a) * x)[0], self.C))
                for a, e in zip(self.bounds, self.bounds[1:])]
        for k in range(len(nets) if self.n is not None else len(nets) - 1):      # one row of CVs where two patches meet
            q = nets[(k + 1) % len(nets)]
            nets[k][:, -1] = q[:, 0] = 0.5 * (nets[k][:, -1] + q[:, 0])
        return [(m, p, bezier_knots(m), bezier_knots(p), m + 1, p + 1, [tuple(map(float, x)) for x in net.reshape(-1, 3)], None) for net in nets]


# ---- the input surfaces

def on_surface(sc, S, pts, uv, steps=4):
    """The points of surface S nearest `pts`, looked for from `uv`: (uv, distances, unit normals), many at once."""
    lo, hi = np.array([S[2][S[0]], S[3][S[1]]]), np.array([S[2][-S[0] - 1], S[3][-S[1] - 1]])
    uv, h, n = np.clip(np.asarray(uv, float), lo, hi), 1e-5 * (hi - lo), len(pts)
    for _ in range(steps):
        a, b = np.clip(uv - h, lo, hi), np.clip(uv + h, lo, hi)
        q = np.concatenate([uv, np.c_[a[:, 0], uv[:, 1]], np.c_[b[:, 0], uv[:, 1]], np.c_[uv[:, 0], a[:, 1]], np.c_[uv[:, 0], b[:, 1]]])
        X = np.asarray(sc.surface_eval(S, [tuple(map(float, x)) for x in q])[0], float).reshape(5, n, 3)
        Su, Sv = (X[2] - X[1]) / (b - a)[:, :1], (X[4] - X[3]) / (b - a)[:, 1:]
        r = pts - X[0]
        E, F, G = (Su * Su).sum(1), (Su * Sv).sum(1), (Sv * Sv).sum(1)
        x, y = (r * Su).sum(1), (r * Sv).sum(1)
        det = np.maximum(E * G - F * F, 1e-300)
        uv = np.clip(uv + np.c_[(G * x - F * y) / det, (E * y - F * x) / det], lo, hi)
    P, N = sc.surface_eval(S, [tuple(map(float, x)) for x in uv])
    return uv, np.linalg.norm(np.asarray(P, float) - pts, axis=1), np.asarray(N, float)


def _contact_lines(sc, chain, strips, inputs):
    """The strips' contact lines on the inputs: [(side 0 / 1, input index in its set, places along the chain, uv)]."""
    out = []
    for k, (_f, _ci, contacts) in enumerate(strips):
        at = np.nonzero(chain.k_of == k)[0]
        for on_a, i, uv in contacts:
            side = 0 if on_a else 1
            uv = np.asarray([q[:2] for q in uv], float)
            pts = np.asarray(sc.surface_eval(inputs[side][i], [tuple(map(float, q)) for q in uv])[0], float)
            row = chain.X[0 if on_a else -1, at]
            a, d = row[:-1], np.diff(row, axis=0)
            f = np.clip(np.einsum("nmd,md->nm", pts[:, None] - a, d) / np.maximum((d * d).sum(1), 1e-300), 0.0, 1.0)
            gap = np.linalg.norm(pts[:, None] - a - f[..., None] * d, axis=2)
            # (a ring's first and last point lie at the same place: the one further along is the last)
            j = (gap + 1e-4 * chain.width * np.abs(np.linspace(0, 1, len(pts))[:, None] - np.linspace(0, 1, len(a)))).argmin(axis=1)
            f = f[np.arange(len(pts)), j]
            t = np.maximum.accumulate(chain.t[at][j] + f * (chain.t[at][j + 1] - chain.t[at][j]))
            out.append((side, i, t, uv))
    return out


def _measure(sc, fit, lines, inputs, tangent):
    """The patches against the input surfaces: for each (largest gap, largest angle in degrees, where each is). The angle only of
    sections that leave the inputs tangentially."""
    L = fit.c.length
    out = [[0.0, 0.0, None, None] for _ in fit.bounds[1:]]
    every = L / max(60, 24 * len(out))
    for side, i, t, uv in lines:
        if t[-1] - t[0] < 1e-9 * L:
            continue
        q = np.linspace(t[0], t[-1], max(5, int((t[-1] - t[0]) / every) + 2))
        P, N = fit.edge(side, q)
        go = np.r_[True, np.diff(t) > 0]
        _uv, gap, M = on_surface(sc, inputs[side][i], P, np.c_[np.interp(q, t[go], uv[go, 0]), np.interp(q, t[go], uv[go, 1])])
        ang = np.minimum(_angle(N, M), _angle(N, -M)) if tangent else np.zeros(len(q))
        at = q if fit.n is None else (q - fit.bounds[0]) % L + fit.bounds[0]
        k = np.clip(np.searchsorted(fit.bounds, at, side="right") - 1, 0, len(out) - 1)
        for x, g, a, p in zip(k, gap, ang, P):
            o = out[x]
            if g > o[0]:
                o[0], o[2] = float(g), p
            if a > o[1]:
                o[1], o[3] = float(a), p
    return out


def _contacts_of(sc, fit, lines, inputs):
    """The contact lines of every patch as the fillet's pieces hold them: per patch [(on set A, input, uv polyline)]."""
    L, out, ring = fit.c.length, [[] for _ in fit.bounds[1:]], fit.n is not None
    first = fit.bounds[0]
    ends = sorted({b % L for b in fit.bounds}) if ring else fit.bounds
    for side, i, t, uv in lines:
        go = np.r_[True, np.diff(t) > 0]
        t, uv = t[go], uv[go]
        if len(t) < 2:
            continue
        cuts = [b for b in ends if t[0] + 1e-7 * L < b < t[-1] - 1e-7 * L]
        jump = np.abs(np.diff(uv, axis=0)).max() > 0.5 * max(inputs[side][i][2][-1] - inputs[side][i][2][0], inputs[side][i][3][-1] - inputs[side][i][3][0])
        q = t if jump else np.unique(np.concatenate([t, cuts]))          # (a line over a closed surface's seam: its own points)
        w = np.c_[np.interp(q, t, uv[:, 0]), np.interp(q, t, uv[:, 1])]
        P = fit.edge(side, q)[0]
        new = on_surface(sc, inputs[side][i], P, w)[0]
        if not jump:
            w = np.where(np.abs(new - w).max(axis=1, keepdims=True) < 0.05 * np.abs(uv.max(axis=0) - uv.min(axis=0)).max(), new, w)
        for a, e in zip([t[0], *cuts], [*cuts, t[-1]]):
            m = 0.5 * (a + e)
            m = (m - first) % L + first if ring else m
            k = int(np.clip(np.searchsorted(fit.bounds, m, side="right") - 1, 0, len(out) - 1))
            inside = (q >= a - 1e-12 * L) & (q <= e + 1e-12 * L)
            if inside.sum() > 1:
                out[k].append((side == 0, i, [tuple(map(float, x)) for x in w[inside]], a))
    if ring and first > 1e-7 * L:
        # the last patch runs over the place where the strips begin: an input all round the ring goes on there; one that begins
        # there keeps its whole line in this patch, so that its pieces stay in order
        last = out[-1]
        head, tail = [c for c in last if c[3] < first - 1e-7 * L], [c for c in last if c[3] >= first - 1e-7 * L]
        for c in head:
            if not any(x[:2] == c[:2] for x in tail):
                for k in range(len(out) - 1):
                    head += [x for x in out[k] if x[:2] == c[:2]]
                    out[k] = [x for x in out[k] if x[:2] != c[:2]]
        out[-1] = tail + head
    return [[c[:3] for c in cs] for cs in out]


# ---- the tool

def _first_joints(chain, wanted, barred, near, crease):
    """Joints [(place, crease)] before any division: where the input surfaces meet, and the wanted points. Those closer than
    `near` to another one are left out (a bend first, then a wanted point), and those where none may be."""
    L = chain.length
    apart = (lambda a, b: min(abs(a - b) % L, L - abs(a - b) % L)) if chain.ring else (lambda a, b: abs(a - b))
    own = [(float(chain.start[k + 1]) % L if chain.ring else float(chain.start[k + 1]), b) for k, b in enumerate(chain.bend)]
    order = [(0, t, True) for t, b in own if b > crease] + [(1, t, False) for t in wanted] + [(2, t, False) for t, b in own if b <= crease]
    out = []
    for kind, t, bend in sorted(order, key=lambda x: x[0]):
        if not chain.ring and min(t, L - t) < (1e-6 * L if bend else near):
            continue
        if any(apart(t, x) < (1e-6 * L if bend else near) for x, _b in out) or kind == 2 and any(apart(t, z) < d for z, d in barred):
            continue
        out.append((t, bend))
    if chain.ring and not out:                                   # a ring needs a joint somewhere
        free = [t % L for t in [*(z + d for z, d in barred), *np.linspace(0.0, L, 65)[:-1]] if all(apart(t % L, z) >= d * (1 - 1e-9) for z, d in barred)]
        out = [(float(free[0]) if free else 0.0, False)]
    return out


def _free(chain, t, lo, hi, barred):
    """The place nearest t between lo and hi where a patch may end, or None."""
    L, ts = chain.length, np.linspace(lo, hi, 257)
    ts = np.r_[t, ts] if lo <= t <= hi else ts
    for z, d in barred:
        gap = np.abs(ts - z)
        ts = ts[(np.minimum(gap % L, L - gap % L) if chain.ring else gap) >= d * (1 - 1e-9)]
    return float(ts[np.argmin(np.abs(ts - t))]) if len(ts) else None


class Layout:
    """Where the patches end: fixed joints, and between each two of them a number of patches whose lengths are balanced so that
    each by itself follows the fillet equally well (`Chain.alone`)."""

    def __init__(self, chain, Q, joints, barred, shortest, alone):
        self.c, self.Q, self.barred, self.shortest, self.off = chain, Q, barred, shortest, {}
        self._alone = alone
        self.fix(joints)

    def fix(self, joints):
        self.joints = sorted(joints)
        at, L = [t for t, _b in self.joints], self.c.length
        ends = [*at, at[0] + L] if self.c.ring else [0.0, *at, L]
        self.parts = [[a, e] for a, e in zip(ends, ends[1:])]

    def alone(self, a, e):
        k = (round(a, 12), round(e, 12))
        if k not in self.off:
            self.off[k] = self._alone(a, e)
        return self.off[k]

    def worst(self, k):
        return max(self.alone(a, e) for a, e in zip(self.parts[k], self.parts[k][1:]))

    def split(self, k):
        """One patch more in part k: (its new places, False), or None when they do not fit. (places, True): a patch would end where
        none may, so one patch bridges that place; its ends are to stay."""
        a, e = self.parts[k][0], self.parts[k][-1]
        n = len(self.parts[k])
        h = np.full(n, (e - a) / n)
        if h[0] < self.shortest:
            return None
        for _ in range(8):
            at = np.r_[a, a + np.cumsum(h)]
            at[-1] = e
            off = np.maximum([self.alone(x, y) for x, y in zip(at, at[1:])], 1e-3)
            if off.max() < 1.3 * off.min():
                break
            h = h * np.clip((off.mean() / off) ** (1 / 8), 0.6, 1.6)
            h = np.maximum(h * (e - a) / h.sum(), self.shortest)
            h *= (e - a) / h.sum()
        at = np.r_[a, a + np.cumsum(h)]
        out = [a]
        for z, d in self.barred:                                 # a patch would end where none may: one patch bridges the place
            z = z + self.c.length if self.c.ring and z + d <= a else z
            if any(abs(x - z) < d * (1 - 1e-9) for x in at[1:-1]):
                ends = [x for x in (z - d, z + d) if x - a > self.shortest and e - x > self.shortest]
                if ends:
                    return [a, *ends, e], True
        for i in range(1, n):
            x = _free(self.c, float(at[i]), out[-1] + 0.99 * self.shortest, e - 0.99 * (n - i) * self.shortest, self.barred)
            if x is None:
                return None
            out.append(x)
        return [*out, e], False

    def places(self):
        """All joints [(place, crease)]."""
        L = self.c.length
        return [*self.joints, *((t % L if self.c.ring else t, False) for part in self.parts for t in part[1:-1])]


def fit_chain(sc, strips, inputs, opt, mm=1.0):
    """The patches for one chain of strips [(surface, chain, contacts)]: ([(surface, chain, contacts)], notes for each).
    inputs: (set A, set B); opt: {"tol": [position, angle], "degree", "most", "at": [[x, y, z]], "avoid": [[x, y, z, distance]],
    "tangent": the section leaves the inputs tangentially}; mm: mm per unit, for the notes."""
    tol, ang = opt["tol"]
    p, ci = min(max(int(opt.get("degree", TOP_DEGREE)), 3), TOP_DEGREE), strips[0][1]
    across = [f[0] for f, _c, _k in strips]
    m = max(across) if all(len(set(np.round(f[2], 9))) == 2 for f, _c, _k in strips) else TOP_DEGREE
    m = min(m, TOP_DEGREE)
    w = strips[0][0]
    P = np.asarray(w[6], float).reshape(w[4], w[5], 3)
    chain = Chain([s[0] for s in strips], m, 0.05 * float(np.linalg.norm(P[0, 0] - P[-1, 0])))
    width, L = chain.width, chain.length
    barred = [(chain.nearest(q[:3])[0], q[3] if len(q) > 3 and q[3] else width) for q in opt.get("avoid", ())]
    joints = _first_joints(chain, [chain.nearest(q[:3])[0] for q in opt.get("at", ())], barred, min(width, 0.05 * L), max(5.0 * ang, 0.5))
    lines, Q = _contact_lines(sc, chain, strips, inputs), chain.nets()
    section = chain.one_span(Q)                 # (how far one span across is off the section itself: more patches do not help there)
    share, shortest, stuck = SAFE, 0.25 * width, set()
    most = max(int(opt.get("most", 24)), len(joints) + (0 if chain.ring else 1))
    lay = Layout(chain, Q, joints, barred, shortest, lambda a, e: chain.alone(Q, a, e, max(p - 2, 2), SAFE * tol, SAFE * ang))
    best, vain = (np.inf, None), 0
    while True:
        fit = Fit(chain, Q, lay.places(), p)
        miss = fit.miss(share * tol, share * ang)
        # how much of the length misses, and by how much; more patches that bring nothing any more: the best so far is kept
        off = sum((e - a) * min(max(share * x - SAFE, 0.0), 5.0) for x, a, e in zip(miss, fit.bounds, fit.bounds[1:]))
        vain = 0 if off < 0.95 * best[0] else vain + 1
        if off < 0.95 * best[0]:
            best = off, fit
        got = None
        if max(miss) <= 1.0:
            got = _measure(sc, fit, lines, inputs, opt.get("tangent", True))
            if share < 0.4 or not any(g > tol or a > ang for g, a, _p, _q in got):
                break
            share *= 0.75                       # (the strips' own error comes on top)
            continue
        if len(miss) >= most or vain > 4 + len(lay.parts):
            break
        # divide where a patch by itself follows the fillet worst: a patch that misses may only be held by its neighbour
        new = None
        for k in sorted((k for k in range(len(lay.parts)) if k not in stuck), key=lay.worst, reverse=True):
            if lay.worst(k) < 0.1:
                break
            new = lay.split(k)
            if new is not None:
                new, stays = new
                if not stays:
                    lay.parts[k] = new
                else:
                    lay.fix([*lay.joints, *((t % L if chain.ring else t, False) for t in new[1:-1])])
                    stuck = set()
                break
            stuck.add(k)
        if new is None:                         # every patch would do by itself (or is as short as it may be): the one that misses
            ends = list(zip(fit.bounds, fit.bounds[1:]))         # most is halved, or its neighbour
            bad = [int(k) for k in np.argsort(miss)[::-1] if miss[k] > 1.0]
            near = [k + s for k in bad for s in (0, 1, -1) if 0 <= k + s < len(ends) or chain.ring]
            for k in dict.fromkeys(k % len(ends) for k in near):
                a, e = ends[k]
                t = _free(chain, 0.5 * (a + e), a + shortest, e - shortest, barred) if e - a >= 2 * shortest else None
                if t is not None:
                    new = [*lay.places(), (t % L if chain.ring else t, False)]
                    break
            if new is None:
                break
            lay.fix(new)
            stuck = set()
    if got is None:
        fit = best[1] or fit
        got = _measure(sc, fit, lines, inputs, opt.get("tangent", True))
    contacts = _contacts_of(sc, fit, lines, inputs)
    # against the inputs, and against the fillet's own sections (what the inputs cannot tell: between the edges, G0 sections)
    own = [x * share for x in fit.miss(tol * share, ang * share)]
    n, notes = len(got), []
    for k, (g, a, pg, pa) in enumerate(got):
        text = []
        if g > tol:
            text.append(f"gap {g * mm:.3g} mm at {_where(pg)}")
        if a > ang:
            text.append(f"tangent {a:.3g}° at {_where(pa)}")
        if not text and own[k] > 1.0:
            text.append(f"{own[k]:.2g} times the tolerance off the fillet's sections")
        notes.append(f"Single Span: patch {k + 1} of {n} out of tolerance: " + ", ".join(text) if text else "")
    if section > tol:
        notes[0] = "; ".join(x for x in (notes[0], f"Single Span: one span of degree {m} across is {section * mm:.2g} mm off the section") if x)
    sharp = [b for b in chain.bend if b > max(5.0 * ang, 0.5)]
    if sharp:
        notes[0] = "; ".join(x for x in (notes[0], f"Single Span: the inputs meet at an angle ({max(sharp):.2g}°): not smooth there") if x)
    return [(f, ci, c) for f, c in zip(fit.patches(), contacts)], notes, got


def refused(op):
    """Why Surface Fillet's options `op` do not go with Single Span ("": they do)."""
    if op.surface_type != "MULTIPLE":
        return "Single Span needs Surface Type Multiple surfaces"
    if op.crown_mode != "OFF" and op.construction == "RADIUS" and (op.variable_section if op.variable else op.section) == "G0_CHAMFER":
        return "Single Span is not built for crowns"
    if op.flow_interior in ("CONNECT", "EDGE_ALIGN"):
        return "Single Span makes its own joints square to the fillet: Flow Control Interior Auto, Default or Ignore Junctions please"
    if op.explicit_control and op.construction == "RADIUS" and not (3 <= op.u_degree <= TOP_DEGREE and op.v_degree <= TOP_DEGREE):
        return f"Single Span needs a U Degree of 3 to {TOP_DEGREE} and a V Degree of at most {TOP_DEGREE}"
    try:
        points(op.single_at), points(op.single_avoid)
    except ValueError as e:
        return f"Single Span: {e}"
    return ""


def options(op, scene):
    """What the fillet's history holds of Single Span (spec key "single"); the tolerances are those of the scene now."""
    explicit = op.explicit_control and op.construction == "RADIUS"
    return {"tol": [max(float(scene.surfcore_tol_position), 1e-12), max(float(scene.surfcore_tol_angle), 1e-3)],
            "degree": op.u_degree if explicit else TOP_DEGREE, "most": op.single_most,
            "at": [p for p, _d in points(op.single_at)], "avoid": [[*p, d or 0.0] for p, d in points(op.single_avoid)]}


def strips_spec(spec):
    """The history `spec` as the core is asked for the strips: closer to the sections than the patches have to be."""
    tol, ang = spec["single"]["tol"]
    r = min([x[1] for x in spec["radii"]] if spec.get("radii") else [spec["radius"]])
    return {**spec, "surface_type": "STRIPS", "degree_along": 5, "spans_along": 0, "max_spans": 160,
            "tol": 0.01 * min(tol, r * float(np.radians(ang)))}


def for_spec(sc, spec, surfs, res, mm=1.0):
    """The strips `res` of the set fillet `spec` as patches: (pieces, {piece: note}); note -1: all of them in a line."""
    na = len(spec["set_a"])
    return fit_sets(sc, res, (surfs[:na], surfs[na:]), {**spec["single"], "tangent": not spec["section"].startswith("G0")}, mm)


def _where(p):
    return "(" + ", ".join(f"{x:.4g}" for x in np.round(p, 6) + 0.0) + ")"


def fit_sets(sc, res, inputs, opt, mm=1.0):
    """A set fillet's strips (Surface Type "STRIPS") as single-span patches, chain by chain: (pieces, {piece: note})."""
    out, notes, chains, found = [], {}, {}, []
    for r in res:
        chains.setdefault(r[1], []).append(r)
    # every point belongs to the chain it lies nearest to
    near = {ci: np.concatenate([np.asarray(r[0][6], float) for r in rs]) for ci, rs in chains.items()}
    own = lambda q: min(near, key=lambda ci: float(np.linalg.norm(near[ci] - np.asarray(q[:3], float), axis=1).min()))
    for ci, rs in chains.items():
        mine = {k: [q for q in opt.get(k, ()) if own(q) == ci] for k in ("at", "avoid")}
        pieces, texts, got = fit_chain(sc, rs, inputs, {**opt, **mine}, mm)
        notes.update({len(out) + k: x for k, x in enumerate(texts) if x})
        out += pieces
        found += got
    text = f"Single Span: {len(out)} patch{'es' if len(out) > 1 else ''}, gap {max(g[0] for g in found) * mm:.2g} mm"
    text += f", tangent {max(g[1] for g in found):.2g}°" if opt.get("tangent", True) else ""
    bad = [x for x in notes.values() if "out of" in x]
    more = [x for x in notes.values() if "out of" not in x] + [x.split("; ", 1)[1] for x in bad if "; " in x]
    if bad:                                         # the worst place of each kind
        g, a = max(found, key=lambda x: x[0]), max(found, key=lambda x: x[1])
        text += f"; {len(bad)} out of tolerance, " + (", ".join(
            [f"the largest gap at {_where(g[2])}"] * (g[0] > opt["tol"][0]) + [f"the largest angle at {_where(a[3])}"] * (a[1] > opt["tol"][1]))
            or "between the edges")
    notes[-1] = "; ".join([text, *more])
    return out, notes
