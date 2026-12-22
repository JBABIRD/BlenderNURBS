# SPDX-License-Identifier: GPL-3.0-or-later
"""The weights of Soft Proportional Modification (softmod.py): plain numpy, no Blender.

A hull is a `Net`: the neighbours of every CV along U and V. Alias' help says what the three Proportionality Methods do, not
the formulas. Since the stages carry "rule": RULE in their options, the formulas are the ones recorded in Alias 2027.1 on a flat
9 x 9 plate (alias_check/soft_mod_2027.json, dev/soft_weights_check.py); a stage without that key (histories of older versions)
keeps the older, Surfcore's own formulas (marked "older" below), so that it is rebuilt as it was.

    Distance   the way along the hull from the nearest active CV, over active and passive CVs only
    Volume     the straight distance in world space from the nearest active CV, also one of another object
    Diffusion  Jacobi steps: every passive CV becomes the mean of its hull neighbours (along U and V, the ones that exist), the active
               CVs at 1, the CVs that take no part at 0; the passive CVs start at 0.5 and the steps stop after Max Iterations or
               when no CV changes by more than DIFFUSION_STOP. Edge Weighted: the nearer neighbour counts more (1 / length; on Alias'
               even plate this gave the same as off, so the weighting itself is not compared). Older: start 0, run until settled.

Both falloff types work on x, 0 at the active CVs and 1 at the farthest passive one (Diffusion: 1 - the mean above):

    Exponential  (1 - x) ^ Exponent                 (0: no falloff)
    SmoothStep   1 up to Start, 0 from End on, 1 - (6 t^5 - 15 t^4 + 10 t^3) between them (older: 1 - (3 t^2 - 2 t^3))

Minimum Weight m lifts the weights to m .. 1. Auto Minimum Weight (Distance, Volume): the falloff comes to 0 at the farther of the
farthest passive CV and the CVs that take no part but lie one hull leg from one that does. Distance: the distance of the CV taking
part plus that leg (even where the CV beyond is nearer the other way round: Alias' hook, active [0][6], passive [1][6] .. [0][8],
gives 1 - s / 7 although [0][7] next to the corner lies one leg from the active CV); Volume: the straight distance of the CV beyond
from the nearest active CV. With all other CVs passive the farthest one gets 0 (Alias: 1 - s / 8 on the plate); a 5 x 5 passive
block gives 1 - s / 5 by Distance and 1 - r / sqrt(13) legs by Volume, sqrt(13) being the CV that takes no part next to the block's
corner. (Whether Alias counts only the legs from the farthest passive CVs is not known: on the recorded plates it is the same.) Older: 0 one hull leg (Volume: the step to the nearest CV taking part) behind the farthest
passive CV, the law measured for Alias' Proportional Mod (TRANSFORM_2027.md)."""
import heapq

import numpy as np

WAYS = ((0, -1), (0, 1), (1, -1), (1, 1))           # (0 along U / 1 along V, before / after)
RULE = "ALIAS2027"                                  # a stage's options with "rule": RULE are computed by Alias 2027.1's formulas
DIFFUSION_START, DIFFUSION_STOP = 0.5, 2e-4         # (Alias' 5 x 5 block: 27 steps of Max Iterations 300, the 27th changed 1.93e-4)


class Net:
    """The hull of nu x nv CVs (a curve: n x 1). closed = (d, e): the last d rows along U, the last e CVs along V are the first ones
    again (periodic): `same` names the CV each of them stands for, and the neighbours go round."""

    def __init__(self, nu, nv, closed=(0, 0)):
        self.shape, self.n, self.closed = (nu, nv), nu * nv, tuple(closed)
        mu, mv = nu - closed[0], nv - closed[1]
        I, J = np.meshgrid(np.arange(nu), np.arange(nv), indexing="ij")
        a, b = (I % mu).ravel(), (J % mv).ravel()
        self.same = a * nv + b
        self.next = np.full((self.n, 4), -1, dtype=int)
        for w, (axis, sign) in enumerate(WAYS):
            i, j = a + (sign if axis == 0 else 0), b + (sign if axis == 1 else 0)
            if closed[0]:
                i = i % mu
            if closed[1]:
                j = j % mv
            ok = (i >= 0) & (i < mu) & (j >= 0) & (j < mv)
            self.next[ok, w] = (i * nv + j)[ok]

    def first(self, idx):
        """The CVs of idx, each named once."""
        return sorted({int(self.same[i]) for i in idx})

    def edges(self):
        """The hull's legs as pairs of CVs, every one once."""
        nu, nv = self.shape
        G = np.arange(self.n).reshape(nu, nv)
        mu, mv = nu - self.closed[0], nv - self.closed[1]
        along_u = np.stack([G[:-1, :mv].ravel(), G[1:, :mv].ravel()], axis=1)[:(nu - 1 if not self.closed[0] else mu) * mv]
        H = G[:mu, :mv + 1] if self.closed[1] else G[:mu]
        along_v = np.stack([H[:, :-1].ravel(), H[:, 1:].ravel()], axis=1)
        return np.vstack([along_u, along_v])

    def legs(self, P):
        """Lengths of the four hull legs of every CV (nan: none)."""
        L = np.linalg.norm(P[self.next] - P[:, None], axis=2)
        L[self.next < 0] = np.nan
        return L

    def directions(self, P, way):
        """Unit directions of the leg `way` at every CV; at the hull's end the other leg goes on straight; 0: no leg there."""
        out = np.zeros_like(P)
        size = float(np.ptp(P, axis=0).max()) or 1.0
        for w, s in ((way ^ 1, -1.0), (way, 1.0)):
            ok = self.next[:, w] >= 0
            D = s * (P[self.next[ok, w]] - P[ok])
            L = np.linalg.norm(D, axis=1)
            good = L > 1e-12 * size
            out[np.flatnonzero(ok)[good]] = D[good] / L[good][:, None]
        return out


def path_distances(net, P, active, passive):
    """(distance along the hull from the nearest active CV over active and passive CVs, the last leg of that way) for every CV;
    inf: not reached."""
    d, leg = np.full(net.n, np.inf), np.zeros(net.n)
    part = np.zeros(net.n, dtype=bool)
    active = net.first(active)
    part[active] = True
    part[net.first(passive)] = True
    L, size = net.legs(P), float(np.ptp(P, axis=0).max()) or 1.0
    heap = [(0.0, i) for i in active]
    d[active] = 0.0
    while heap:
        x, i = heapq.heappop(heap)
        if x > d[i]:
            continue
        for w in range(4):
            j = net.next[i, w]
            if j >= 0 and part[j] and x + L[i, w] < d[j]:
                d[j] = x + L[i, w]
                leg[j] = L[i, w] if L[i, w] > 1e-12 * size else leg[i]       # (CVs in one place: the leg before)
                heapq.heappush(heap, (d[j], int(j)))
    return d, leg


def diffuse(net, P, active, passive, iterations, edge_weighted):
    """The relaxed values: active 1, CVs that take no part 0, each passive one the mean of its hull neighbours."""
    h = np.zeros(net.n)
    h[net.first(active)] = 1.0
    idx = np.array(sorted(set(net.first(passive)) - set(net.first(active))), dtype=int)
    if not len(idx):
        return h
    nb = net.next[idx]
    W = (nb >= 0).astype(float)
    if edge_weighted:
        L = net.legs(P)[idx]
        W[nb >= 0] = 1.0 / np.maximum(L[nb >= 0], 1e-9 * (float(np.ptp(P, axis=0).max()) or 1.0))
    total = W.sum(axis=1)
    W, idx, nb = W[total > 0] / total[total > 0][:, None], idx[total > 0], nb[total > 0]
    for _ in range(max(1, int(iterations))):
        new = (W * h[nb]).sum(axis=1)                # (h[-1] of a missing neighbour has the weight 0)
        step = float(np.abs(new - h[idx]).max(initial=0.0))
        h[idx] = new
        if step < 1e-13:
            break
    return h


def diffuse_alias(parts, iterations, edge_weighted):
    """Alias' Diffusion for all parts [(net, world CVs, active, passive)] at once: Jacobi steps from 0.5, active 1, CVs that take no part
    0, until Max Iterations or no CV changes by more than DIFFUSION_STOP. Passive CVs not reached over the hull from an active CV stay 0."""
    hs, runs = [], []
    for net, P, active, passive in parts:
        h = np.zeros(net.n)
        h[net.first(active)] = 1.0
        d, _leg = path_distances(net, P, active, passive)
        idx = np.array([i for i in sorted(set(net.first(passive)) - set(net.first(active))) if np.isfinite(d[i])], dtype=int)
        hs.append(h)
        if not len(idx):
            continue
        nb = net.next[idx]
        W = (nb >= 0).astype(float)
        if edge_weighted:
            L = net.legs(P)[idx]
            W[nb >= 0] = 1.0 / np.maximum(L[nb >= 0], 1e-9 * (float(np.ptp(P, axis=0).max()) or 1.0))
        total = W.sum(axis=1)
        W, idx, nb = W[total > 0] / total[total > 0][:, None], idx[total > 0], nb[total > 0]
        h[idx] = DIFFUSION_START
        runs.append((h, idx, nb, W))
    for _ in range(max(1, int(iterations))):
        new = [(W * h[nb]).sum(axis=1) for h, idx, nb, W in runs]      # (h[-1] of a missing neighbour has the weight 0)
        step = max((float(np.abs(v - h[idx]).max(initial=0.0)) for v, (h, idx, _nb, _W) in zip(new, runs)), default=0.0)
        for v, (h, idx, _nb, _W) in zip(new, runs):
            h[idx] = v
        if step < DIFFUSION_STOP:
            break
    return hs


def smoothstep(x, start, end, quintic=False):
    t = np.clip((np.asarray(x, dtype=float) - start) / max(end - start, 1e-9), 0.0, 1.0)
    return t * t * t * (t * (6.0 * t - 15.0) + 10.0) if quintic else t * t * (3.0 - 2.0 * t)


def falloff(x, kind, exponent=1.0, start=0.1, end=0.9, minimum=0.0, quintic=False):
    """The weight at x (0 at the active CVs, 1 at the farthest passive one), lifted to minimum .. 1. quintic: Alias' SmoothStep."""
    x = np.clip(np.asarray(x, dtype=float), 0.0, 1.0)
    f = 1.0 - smoothstep(x, start, end, quintic) if kind == "SMOOTHSTEP" else (1.0 - x) ** max(exponent, 0.0)
    return minimum + (1.0 - minimum) * f


def beyond(net, part, d, L=None):
    """The CVs that take no part one hull leg from a CV that does (part: mask; d: their distances, inf: not reached) and, with the
    legs L, the ways over those legs (the distance of the CV taking part plus the leg; not the shortest way to the CV beyond, which
    may be shorter round the other side: Alias' hook): (CVs, ways), one way for each such leg."""
    i = np.flatnonzero(part & np.isfinite(d))
    j = net.next[i]
    ok = (j >= 0) & ~part[np.maximum(j, 0)]
    if L is None:
        return np.unique(j[ok]), None
    return j[ok], (d[i][:, None] + L[i])[ok]


def weights(parts, o):
    """The weights of all CVs. parts: [(net, world CVs, active CVs, passive CVs)]; o: the options (a dict with falloff_type, exponent,
    start, end, method, auto_minimum, minimum_weight, max_iterations, edge_weighted and, for Alias 2027.1's formulas, "rule": RULE).
    A list of arrays; 0: stays where it is."""
    alias = o.get("rule") == RULE
    nets = [p[0] for p in parts]
    act = [n.first(a) for n, _P, a, _p in parts]
    pas = [sorted(set(n.first(p)) - set(a)) for (n, _P, _a, p), a in zip(parts, act)]
    out = [np.zeros(n.n) for n in nets]
    kind, e, smooth = o["falloff_type"], o["exponent"], (o["start"], o["end"])
    if o["method"] == "DIFFUSION":
        if alias:
            h = diffuse_alias([(n, P, a, p) for (n, P, _a, _p), a, p in zip(parts, act, pas)], o["max_iterations"], o["edge_weighted"])
        else:
            h = [diffuse(n, P, a, p, o["max_iterations"], o["edge_weighted"]) for (n, P, _a, _p), a, p in zip(parts, act, pas)]
        near = [1.0 - v[p] for v, p in zip(h, pas)]
        take = [v[p] > 0.0 for v, p in zip(h, pas)]
        lows = [v[p][t] for v, p, t in zip(h, pas, take) if t.any()]
        low = float(min((v.min() for v in lows), default=1.0))
        raw = [1.0 - x for x in near]
    else:
        if o["method"] == "VOLUME":
            A = np.vstack([P[a] for (_n, P, _a, _p), a in zip(parts, act)])
            dist = [nearest(P[p], A) for (_n, P, _a, _p), p in zip(parts, pas)]
        else:
            ways = [path_distances(n, P, a, p) for (n, P, _a, _p), a, p in zip(parts, act, pas)]
            dist = [d[p] for (d, _leg), p in zip(ways, pas)]
        take = [np.isfinite(d) for d in dist]
        far = max((float(d[t].max()) for d, t in zip(dist, take) if t.any()), default=0.0)
        if alias:
            full = far
            for q, (n, P, a, p) in enumerate(zip(nets, (x[1] for x in parts), act, pas)):
                part = np.zeros(n.n, dtype=bool)
                part[a], part[p] = True, True
                if o["method"] == "VOLUME":
                    d = np.full(n.n, np.inf)
                    d[a], d[p] = 0.0, dist[q]
                    cvs, _ = beyond(n, part, d)
                    reach = nearest(P[cvs], A)
                else:
                    cvs, reach = beyond(n, part, ways[q][0], n.legs(P))
                full = max(full, float(np.max(reach, initial=0.0)))
            full = full or 1.0
        else:
            leg = 0.0
            for q, (d, t, p) in enumerate(zip(dist, take, pas)):
                if t.any() and float(d[t].max()) == far:
                    if o["method"] == "VOLUME":
                        ends = parts[q][1][p][d == far]
                        L = last_steps(ends, np.vstack([P[a + b] for (_n, P, _a, _p), a, b in zip(parts, act, pas)]))
                    else:
                        L = ways[q][1][p][d == far]
                    leg = max(leg, float(L.max()))
            full = (far + leg) or 1.0
        near = [np.where(t, d, 0.0) / (far or 1.0) for d, t in zip(dist, take)]
        raw = [1.0 - np.where(t, d, 0.0) / full for d, t in zip(dist, take)]
        low = 1.0 - far / full
    for w, a, p, x, r, t in zip(out, act, pas, near, raw, take):
        if o["auto_minimum"]:
            v = falloff(1.0 - r, kind, e) if kind != "SMOOTHSTEP" else falloff(x, kind, e, *smooth, low, alias)
        else:
            v = falloff(x, kind, e, *smooth, o["minimum_weight"], alias)
        w[p] = np.where(t, v, 0.0)
        w[a] = 1.0
    return [w[n.same] for n, w in zip(nets, out)]


def nearest(P, A):
    """Distance of each point of P to the nearest one of A."""
    if not len(A):
        return np.full(len(P), np.inf)
    out = np.empty(len(P))
    for i in range(0, len(P), 512):                  # (in pieces: the table of all pairs may be large)
        out[i:i + 512] = np.sqrt(((P[i:i + 512, None] - A[None]) ** 2).sum(axis=2)).min(axis=1)
    return out


def last_steps(ends, Q):
    """For the farthest CVs the distance to the nearest other CV that takes part: one step of the region."""
    D = np.linalg.norm(ends[:, None] - Q[None], axis=2)
    D[D <= 1e-9 * (float(np.ptp(Q, axis=0).max()) or 1.0)] = np.inf
    m = D.min(axis=1)
    return np.where(np.isfinite(m), m, 0.0)
