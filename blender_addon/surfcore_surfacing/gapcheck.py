# SPDX-License-Identifier: GPL-3.0-or-later
"""Gap Check's measuring, by Alias 2027.1's rule (alias_check/GAP_CHECK_2027.md, "The rule"): a section is the plane through a point of the
guide, square to the guide there; on each side its point is the one nearest to the guide point in that plane. A section counts when both points
lie within Check Radius of the guide point. The sections stand evenly by length over the whole guide; the smallest and the largest gap are
searched for along the parts that count. The operator is in diagnose.py."""
import numpy as np

from .diagnose import _golden_many, _sc, _spans, curve_samples, inside

GRID = 400             # places along the guide where the parts that count and the extremes are looked for
MIN_SAMPLES = 10       # Alias 2027.1: fewer jump back to 10


class Guide:
    """One curve, or curves joined end to end (in chain order, each turned to follow on from the last), by length."""

    def __init__(self, curves, t0=0.0, t1=1.0):
        self.curves = list(curves) if isinstance(curves, list) else [curves]
        D, idx, par = [], [], []
        for i, c in enumerate(self.curves):
            one = len(self.curves) == 1
            t, X = curve_samples(c, t0 if one else 0.0, t1 if one else 1.0, per_span=200)
            if i == 0 and not one:
                _t, N = curve_samples(self.curves[1], 0.0, 1.0, per_span=2)
                turn = min(np.linalg.norm(N[[0, -1]] - X[0], axis=1)) < min(np.linalg.norm(N[[0, -1]] - X[-1], axis=1))
            else:
                turn = i > 0 and np.linalg.norm(X[-1] - D[-1][-1]) < np.linalg.norm(X[0] - D[-1][-1])
            if turn:
                t, X = t[::-1], X[::-1]
            D.append(X)
            idx.append(np.full(len(X), i))
            par.append(t)
        steps = [np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(X, axis=0), axis=1))]) for X in D]
        at = np.concatenate([[0.0], np.cumsum([s[-1] for s in steps])])
        self.at, self.s, self.t = at, [a + s for a, s in zip(at, steps)], par
        a, b = (t0, t1) if len(self.curves) > 1 else (0.0, 1.0)     # a chain's Start / End go by length
        self.lo, self.hi = float(a * at[-1]), float(b * at[-1])

    def frames(self, s):
        """Points and unit directions at the lengths s."""
        G, T = [], []
        for x in np.atleast_1d(s):
            i = min(max(int(np.searchsorted(self.at, x, side="right")) - 1, 0), len(self.curves) - 1)
            t = float(np.interp(x, self.s[i], self.t[i]))
            p, d = (np.array(q, float) for q in _sc().curve_eval(self.curves[i], t, 1)[:2])
            n = float(np.linalg.norm(d))
            if n < 1e-12:                       # two CVs on each other at the end: the direction right beside
                j = int(np.clip(np.searchsorted(self.s[i], x), 1, len(self.t[i]) - 1))
                d = np.subtract(*(np.array(_sc().curve_eval(self.curves[i], float(self.t[i][q]), 0)[0], float) for q in (j, j - 1)))
                n = float(np.linalg.norm(d)) or 1.0
            G.append(p)
            T.append(d / n)
        return np.array(G), np.array(T)


class Side:
    """A trimmed face and where planes meet it."""

    def __init__(self, S, loops, eps):
        from .surfedit import domain
        self.S, self.loops, self.eps = S, loops, eps
        (u0, u1), (v0, v1) = self.dom = domain(S)
        self.box = np.array([[u0, v0], [u1, v1]], float)
        size = self.box[1] - self.box[0]
        nu, nv = (min(max(8 * _spans(S[2 + i], S[i]), 12), 48) for i in (0, 1))
        uu, vv = np.meshgrid(np.linspace(u0, u1, nu + 1), np.linspace(v0, v1, nv + 1), indexing="ij")
        self.uv = np.stack([uu.ravel(), vv.ravel()], axis=1)
        self.X = self.eval(self.uv)[0]
        q = (np.arange(nu)[:, None] * (nv + 1) + np.arange(nv)[None]).ravel()
        tri = np.vstack([np.stack([q, q + nv + 1, q + nv + 2], 1), np.stack([q, q + nv + 2, q + 1], 1)])
        self.tri = tri[inside(loops, self.uv[tri].mean(axis=1))]
        runs = []                               # the border in short (u, v) steps
        for lp in loops or [[(u0, v0), (u1, v0), (u1, v1), (u0, v1)]]:
            P, ends = np.asarray(lp, float), []
            runs.append(ends)
            for a, b in zip(P, np.roll(P, -1, axis=0)):
                n = int(np.ceil(np.abs((b - a) / size).max() * 128))
                if n:
                    w = np.linspace(0.0, 1.0, n + 1)[:, None]
                    R = a + (b - a) * w
                    ends.append(np.stack([R[:-1], R[1:]], axis=1))
        self.edge = np.vstack([e for part in runs for e in part])       # (steps, 2 ends, uv)
        self.EX = self.eval(self.edge.reshape(-1, 2))[0].reshape(-1, 2, 3)
        D = self.EX[:, 1] - self.EX[:, 0]       # the ends of steps that are corners of the border (turned by more than 5 degrees)
        D = D / np.maximum(np.linalg.norm(D, axis=1), 1e-300)[:, None]
        at = np.cumsum([0] + [sum(len(e) for e in part) for part in runs])
        turn = np.zeros(len(D), bool)
        for a, b in zip(at, at[1:]):
            turn[a:b] = np.einsum("ij,ij->i", D[a:b], np.roll(D[a:b], 1, axis=0)) < np.cos(np.radians(5.0))
        self.corner = np.stack([turn, turn], axis=1)
        for a, b in zip(at, at[1:]):
            self.corner[a:b, 1] = np.roll(turn[a:b], -1)
        C = np.array(S[6], float)
        self.lo, self.hi = C.min(axis=0), C.max(axis=0)

    def eval(self, uv):
        p, n = _sc().surface_eval(self.S, [(float(a), float(b)) for a, b in uv])
        return np.array(p, float).reshape(-1, 3), np.array(n, float).reshape(-1, 3)

    def nearest(self, G, T, radius, limit=None):
        """Per guide point (only where a nearer one than limit can be) the distance (inf: none), the point and the normal of the face's nearest point in the plane."""
        m = len(G)
        out = np.full(m, np.inf), np.zeros((m, 3)), np.zeros((m, 3))
        reach = np.linalg.norm(np.maximum(np.maximum(self.lo - G, G - self.hi), 0.0), axis=1)
        use = np.ones(m, bool) if limit is None else reach < limit
        todo = np.flatnonzero(use & (reach <= radius) if radius > 0.0 else use)
        for part in np.array_split(todo, max(1, len(todo) // 128)):
            if len(part):
                edge, met = self._border(G[part], T[part])
                net, ok = self._seeds(G[part], T[part])
                for uv, ok, go in ((edge, met, False), (net, ok, True), (edge, met, True)):     # on the border, inside, inside from the border
                    if go:
                        uv, ok = self._inward(G[part], T[part], uv, ok)
                    at = part[ok]
                    if not len(at):
                        continue
                    X, N = self.eval(uv[ok])
                    d = np.linalg.norm(X - G[at], axis=1)
                    less = d < out[0][at]
                    for o, v in zip(out, (d, X, N)):
                        o[at[less]] = v[less]
        return out

    def _border(self, G, T):
        g = np.einsum("ij,ij->i", G, T)
        f = np.einsum("sek,mk->mse", self.EX, T) - g[:, None, None]
        near = np.abs(f) <= self.eps            # a corner, or a whole step, in the plane but for rounding is met
        f = np.where(near & (self.corner[None] | near.all(axis=2, keepdims=True)), 0.0, f)
        a, b = f[..., 0], f[..., 1]
        hit = a * b <= 0.0
        A, B = self.EX[None, :, 0], self.EX[None, :, 1]
        D = B - A
        flat = (a == 0.0) & (b == 0.0)          # the border runs in the plane: the step's point nearest to the guide
        w = np.where(flat, np.clip(np.einsum("msk,msk->ms", G[:, None] - A, np.broadcast_to(D, (len(G),) + D.shape[1:]))
                                   / np.maximum(np.einsum("msk,msk->ms", D, D), 1e-300), 0, 1), a / np.where(a == b, 1.0, a - b))
        d = np.where(hit, np.linalg.norm(A + D * w[..., None] - G[:, None], axis=2), np.inf)
        j = d.argmin(axis=1)
        i = np.arange(len(G))
        ok, w, flat = hit[i, j], w[i, j], flat[i, j]
        E = self.edge[j]
        lo, hi, fl, fh = np.zeros(len(G)), np.ones(len(G)), a[i, j].copy(), b[i, j].copy()
        run = ok & ~flat & (fl != 0.0) & (fh != 0.0)
        w = np.where(ok & ~flat & (fl == 0.0), 0.0, np.where(ok & ~flat & (fh == 0.0), 1.0, w))
        for _ in range(40):                     # on the surface: regula falsi (Illinois)
            if not run.any():
                break
            r = np.flatnonzero(run)
            x = (lo[r] * fh[r] - hi[r] * fl[r]) / (fh[r] - fl[r])
            X = self.eval(E[r, 0] + (E[r, 1] - E[r, 0]) * x[:, None])[0]
            y = np.einsum("ij,ij->i", X - G[r], T[r])
            w[r] = x
            same = y * fl[r] > 0.0
            lo[r], fl[r], fh[r] = np.where(same, x, lo[r]), np.where(same, y, 0.5 * fl[r]), np.where(same, 0.5 * fh[r], fh[r])
            hi[r], fh[r] = np.where(same, hi[r], x), np.where(same, fh[r], y)
            run[r] = (np.abs(y) > 1e-5 * self.eps) & (hi[r] - lo[r] > 1e-15)
        return E[:, 0] + (E[:, 1] - E[:, 0]) * w[:, None], ok

    def _seeds(self, G, T):
        """The nearest point of the section of a net of the face, as (u, v), and whether there is one."""
        if not len(self.tri):
            return np.zeros((len(G), 2)), np.zeros(len(G), bool)
        f = (T @ self.X.T - np.einsum("ij,ij->i", G, T)[:, None])[:, self.tri]      # stations x triangles x 3
        best, uv = np.full(len(G), np.inf), np.zeros((len(G), 2))
        ends = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            fa, fb = f[..., a], f[..., b]
            w = fa / np.where(fa == fb, 1.0, fa - fb)
            cut = (fa * fb <= 0.0) & (fa != fb)
            ia, ib = self.tri[:, a], self.tri[:, b]
            ends.append((cut, self.X[ia] + (self.X[ib] - self.X[ia]) * w[..., None], self.uv[ia] + (self.uv[ib] - self.uv[ia]) * w[..., None]))
        for p, q in ((0, 1), (1, 2), (2, 0)):
            both = ends[p][0] & ends[q][0]
            A, D = ends[p][1], ends[q][1] - ends[p][1]
            w = np.clip(np.einsum("msk,msk->ms", G[:, None] - A, D) / np.maximum(np.einsum("msk,msk->ms", D, D), 1e-300), 0, 1)
            d = np.where(both, np.linalg.norm(A + D * w[..., None] - G[:, None], axis=2), np.inf)
            j = d.argmin(axis=1)
            i = np.arange(len(G))
            less = d[i, j] < best
            best = np.where(less, d[i, j], best)
            uv = np.where(less[:, None], ends[p][2][i, j] + (ends[q][2][i, j] - ends[p][2][i, j]) * w[i, j][:, None], uv)
        return uv, np.isfinite(best)

    def _inward(self, G, T, uv, ok):
        """The section's point nearest to the guide point inside the face, from uv on in steps along the section."""
        uv, ok = uv.copy(), ok.copy()
        r = np.flatnonzero(ok)
        if not len(r):
            return uv, ok
        g, t, x = G[r], T[r], uv[r]
        size = self.box[1] - self.box[0]
        h = 1e-5 * size
        n = len(r)
        step, speed, best, part = np.zeros((n, 2)), np.zeros((n, 2)), np.full(n, np.inf), np.ones(n)
        done = np.zeros(n, bool)
        run = np.arange(n)                      # those still on the way
        for _ in range(40):
            y = np.clip(x[run] + part[run, None] * step[run], self.box[0], self.box[1])
            m = len(run)
            c = np.clip(y, self.box[0] + h, self.box[1] - h)      # the derivatives (central differences)
            Y = self.eval(np.vstack([y, c + [h[0], 0], c - [h[0], 0], c + [0, h[1]], c - [0, h[1]]]))[0].reshape(5, m, 3)
            R = Y[0] - g[run]
            off = np.einsum("nk,nk->n", R, t[run])
            far = np.linalg.norm(R, axis=1) + 10 * np.abs(off)
            up = far >= best[run]               # not nearer: half the step from the last place
            part[run] = np.where(up, 0.5 * part[run], 1.0)
            ok_ = ~up
            q = run[ok_]
            x[q], best[q] = y[ok_], far[ok_]
            J = np.stack([(Y[1] - Y[2]) / (2 * h[0]), (Y[3] - Y[4]) / (2 * h[1])], axis=1)[ok_]      # n x (u, v) x 3
            k = np.einsum("nak,nk->na", J, t[q])
            a = -off[ok_, None] * k / np.maximum((k * k).sum(axis=1), 1e-300)[:, None]      # into the plane
            along = np.stack([-k[:, 1], k[:, 0]], axis=1)                                  # and along the section to the foot
            W = np.einsum("na,nak->nk", along, J)
            b = -(np.einsum("nk,nk->n", R[ok_] + np.einsum("na,nak->nk", a, J), W) / np.maximum((W * W).sum(axis=1), 1e-300))[:, None] * along
            a, b = (v / np.maximum(np.abs(v / (0.1 * size)).max(axis=1), 1.0)[:, None] for v in (a, b))
            step[q] = a + b
            speed[q] = np.linalg.norm(J, axis=2)
            out = ((x[q] <= self.box[0]) & (b < 0)) | ((x[q] >= self.box[1]) & (b > 0))      # at the border and on its way out: the foot
            done[q] = out.any(axis=1) & (np.abs(off[ok_]) <= self.eps)                      # is not inside
            go = np.clip(x[run] + part[run, None] * step[run], self.box[0], self.box[1]) - x[run]
            run = run[~done[run] & ((np.abs(go) * speed[run]).max(axis=1) > 1e-3 * self.eps)]
            if not len(run):
                break
        off = np.abs(np.einsum("ij,ij->i", self.eval(x)[0] - g, t))
        uv[r] = x
        ok[r] = (off <= self.eps) & inside(self.loops, x)
        return uv, ok


def _pairs(near, G, sides):
    """Per guide point the two faces of its section and whether there are two. near: per face (distance, point, normal); sides: (faces of
    Side A, of Side B), or None: the nearest face and the nearest one across the guide."""
    d = np.array([n[0] for n in near])
    i = np.arange(d.shape[1])
    if sides is not None:
        a, b = (np.array(s)[d[s].argmin(axis=0)] for s in sides)
        return a, b, np.isfinite(d[a, i]) & np.isfinite(d[b, i])
    a = d.argmin(axis=0)
    V = np.array([n[1] for n in near]) - G[None]
    D = np.where(np.einsum("fmk,mk->fm", V, V[a, i]) <= 1e-9 * np.where(np.isfinite(d), d, 0.0) * d[a, i], d, np.inf)
    D[a, i] = np.inf
    b = D.argmin(axis=0)
    return a, b, np.isfinite(d[a, i]) & np.isfinite(D[b, i])


def gap_sections(guide, faces, n, t0=0.0, t1=1.0, radius=0.0, sides=None, mm=1.0):
    """Gap Check along the guide (a curve, or a list: Chain Select Guide Curve) between t0 and t1 (of its parameter range; of a chain's
    length) with n sections. faces: (surface, trim loops); sides: the indices of Side A's and Side B's faces; radius: Check Radius (0: none);
    mm: millimetres per unit. None when no section counts, else a dict of arrays, in order along the guide: s (length), G (guide point), P, Q
    (the points), d (gap), angle (between the normals, degrees), part (which part of the guide), sample (a section, else only an extreme),
    and "min", "max" (their rows), "length"."""
    gd = Guide(guide, t0, t1)
    eps = 1e-4 / mm                             # the rounding of an object's place
    F = [Side(S, loops, eps) for S, loops in faces]

    def at(s):
        G, T = gd.frames(s)
        if sides is None:
            near = [f.nearest(G, T, radius) for f in F]
        else:
            near = [None] * len(F)
            for side in sides:                  # the likely nearest first, the others only where they can be nearer
                best = np.full(len(G), np.inf)
                for j in sorted(side, key=lambda j: float(np.linalg.norm(np.maximum(np.maximum(F[j].lo - G, G - F[j].hi), 0.0), axis=1).min())):
                    near[j] = F[j].nearest(G, T, radius, best)
                    best = np.minimum(best, near[j][0])
        a, b, ok = _pairs(near, G, sides)
        i = np.arange(len(G))
        dist, X, N = (np.array([q[j] for q in near]) for j in range(3))
        da, db = dist[a, i], dist[b, i]
        if radius > 0.0:
            ok = ok & (da <= radius + 1e-3 * eps) & (db <= radius + 1e-3 * eps)
        P, Q = X[a, i], X[b, i]
        c = np.abs(np.einsum("ij,ij->i", N[a, i], N[b, i]))
        return {"G": G, "P": P, "Q": Q, "ok": ok, "d": np.where(ok, np.linalg.norm(Q - P, axis=1), np.nan),
                "angle": np.degrees(np.arccos(np.clip(c, 0.0, 1.0)))}

    lo, hi = gd.lo, gd.hi
    want = np.linspace(lo, hi, max(int(n), MIN_SAMPLES))
    s = np.unique(np.concatenate([np.linspace(lo, hi, GRID + 1), want]))
    row = at(s)
    ok = row["ok"]
    if not ok.any():
        return None
    # the borders of the parts that count, by bisection
    k = np.flatnonzero(ok[1:] != ok[:-1])
    more = np.zeros(0)
    if len(k):
        good, bad = np.where(ok[k], s[k], s[k + 1]), np.where(ok[k], s[k + 1], s[k])
        for _ in range(22):
            m = 0.5 * (good + bad)
            y = at(m)["ok"]
            good, bad = np.where(y, m, good), np.where(y, bad, m)
        more = good
    # the extremes inside: around the best places of the grid
    d = row["d"]
    for sign in (1.0, -1.0):
        e = np.where(ok, sign * d, np.inf)
        p = np.concatenate([[np.inf], e, [np.inf]])
        j = np.flatnonzero(ok & (e <= p[:-2]) & (e <= p[2:]))
        j = j[np.argsort(e[j], kind="stable")][:3]
        if len(j):
            def f(x):
                y = at(x)["d"]
                return np.where(np.isnan(y), np.inf, sign * y)
            more = np.concatenate([more, _golden_many(f, s[np.maximum(j - 1, 0)], s[np.minimum(j + 1, len(s) - 1)], 22)])
    s = np.unique(np.concatenate([s, more]))
    row = at(s)
    ok = row["ok"]
    part = np.cumsum(np.concatenate([[0], (~ok[:-1] & ok[1:]).astype(int)]))
    d = np.where(ok, row["d"], np.nan)
    best = [int(np.flatnonzero(np.where(ok, q * d, np.inf) <= np.nanmin(q * d) + 1e-2 * eps)[0]) for q in (1.0, -1.0)]      # equal ones: the first
    sample = ok & np.isin(s, want)
    keep = np.flatnonzero(sample | np.isin(np.arange(len(s)), best))
    out = {q: row[q][keep] for q in ("G", "P", "Q", "d", "angle")}
    out.update(s=s[keep], part=part[keep], sample=sample[keep], length=hi - lo, min=int(np.searchsorted(keep, best[0])),
               max=int(np.searchsorted(keep, best[1])))
    return out
