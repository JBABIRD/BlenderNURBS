# SPDX-License-Identifier: GPL-3.0-or-later
"""Trim regions, as Alias' Trim Surface defines them (alias_check/TRIM_2027.md).

The regions of a surface are the areas of its (u, v) domain bounded by its current trim loops (or its
natural boundary) and by all trim curves together. A region selector (a point in uv) picks the region
it lies in; Keep keeps the picked regions, Discard the others, Divide makes each picked region its
own surface and leaves the rest on the original.

Method: the loops and the curves (uv polylines) are cut at every crossing into a planar graph; pieces
that end free (a curve that stops inside, the overshoot of a curve beyond an edge) are pruned; the
faces are traced (each half-edge's next one is the next clockwise edge at its end), and a graph piece
lying inside a face of another piece becomes a hole of that face. The boundary of a set of faces is
traced over the half-edges whose two sides are not both in the set.

Pure Python and numpy (no Blender), tested by dev/test_trimregions.py.
"""
import math

import numpy as np

EPS = 1e-10          # merging distance in the normalized (0..1) domain


# --------------------------------------------------------------------------- geometry helpers

def signed_area(P):
    P = np.asarray(P, dtype=np.float64)
    if len(P) < 3:
        return 0.0
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def inside_poly(pt, P):
    """Even-odd point in polygon (P: (n, 2))."""
    x, y = pt
    P = np.asarray(P, dtype=np.float64)
    xi, yi = P[:, 0], P[:, 1]
    xj, yj = np.roll(xi, 1), np.roll(yi, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        cross = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / (yj - yi) + xi)
    return bool(np.count_nonzero(cross) % 2)


def inside_loops(pt, loops):
    """Even-odd over all loops (a point in a hole is outside)."""
    return sum(inside_poly(pt, lp) for lp in loops if len(lp) >= 3) % 2 == 1


def _intersections(A, B):
    """Crossings of segment arrays A (n, 2, 2) and B (m, 2, 2): (i, j, t on A, s on B)."""
    out_i, out_j, out_t, out_s = [], [], [], []
    if not len(A) or not len(B):
        return out_i, out_j, out_t, out_s
    chunk = max(1, 2_000_000 // max(len(B), 1))
    q = B[:, 0][None, :, :]
    s_ = (B[:, 1] - B[:, 0])[None, :, :]
    for a0 in range(0, len(A), chunk):
        Ac = A[a0:a0 + chunk]
        p = Ac[:, 0][:, None, :]
        r = (Ac[:, 1] - Ac[:, 0])[:, None, :]
        rxs = r[..., 0] * s_[..., 1] - r[..., 1] * s_[..., 0]
        qp = q - p
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qp[..., 0] * s_[..., 1] - qp[..., 1] * s_[..., 0]) / rxs
            u = (qp[..., 0] * r[..., 1] - qp[..., 1] * r[..., 0]) / rxs
        m = (np.abs(rxs) > 1e-18) & (t >= -1e-12) & (t <= 1 + 1e-12) & (u >= -1e-12) & (u <= 1 + 1e-12)
        ii, jj = np.nonzero(m)
        out_i += list(ii + a0)
        out_j += list(jj)
        out_t += list(np.clip(t[ii, jj], 0.0, 1.0))
        out_s += list(np.clip(u[ii, jj], 0.0, 1.0))
    return out_i, out_j, out_t, out_s


def _near_curves(S, idx, cid):
    """Pairs (segment indices of one curve, of another or the same) whose boxes meet, the lower indices first; S:
    segments (n, 2, 2), idx: the curves' segment indices (each curve's run unbroken), cid: their curve per index."""
    runs = [idx[cid == c] for c in dict.fromkeys(cid.tolist())]
    runs.sort(key=lambda r: int(r[0]))
    lo = np.array([S[r].reshape(-1, 2).min(axis=0) for r in runs]) - 1e-9
    hi = np.array([S[r].reshape(-1, 2).max(axis=0) for r in runs]) + 1e-9
    meet = ((lo[:, None, :] <= hi[None, :, :]) & (lo[None, :, :] <= hi[:, None, :])).all(axis=2)
    return [(runs[p], runs[q]) for p, q in zip(*np.nonzero(np.triu(meet)))]


def extend_open(P, amount, ends=(True, True)):
    """An open polyline lengthened straight on at both ends (or those of `ends`) by `amount`."""
    P = np.asarray(P, dtype=np.float64)
    if len(P) < 2 or amount <= 0 or not any(ends):
        return P

    def direction(end, seq):
        for q in seq:
            d = end - q
            n = float(np.hypot(*d))
            if n > 1e-14:
                return d / n
        return None
    a = direction(P[0], P[1:]) if ends[0] else None
    b = direction(P[-1], P[-2::-1]) if ends[1] else None
    pre = [P[0] + a * amount] if a is not None else []
    post = [P[-1] + b * amount] if b is not None else []
    return np.array(pre + list(P) + post)


def off_border(P, loops, tol=1e-6):
    """The parts of the polyline P that do not run along the loops: a curve on an edge (the border, an earlier trim made
    with the same curve) bounds nothing new, and two lines on top of each other have no clean crossings. Returns P itself
    in a list when no step lies on a loop."""
    if len(P) < 2 or not loops:
        return [P]
    A = np.concatenate([np.asarray(lp) for lp in loops])
    D = np.concatenate([np.roll(np.asarray(lp), -1, axis=0) for lp in loops]) - A
    L2 = np.maximum((D * D).sum(1), 1e-300)

    def near(Q):
        out = np.zeros(len(Q), dtype=bool)
        for k in range(0, len(Q), 256):
            W = Q[k:k + 256, None, :] - A[None]
            t = np.clip((W * D).sum(2) / L2, 0.0, 1.0)
            out[k:k + 256] = (np.hypot(*np.moveaxis(W - t[..., None] * D, 2, 0)) <= tol).any(axis=1)
        return out
    on = near(P)
    both = on[:-1] & on[1:]
    if not both.any():
        return [P]
    k = np.nonzero(both)[0]
    step = np.hypot(*(P[k + 1] - P[k]).T) <= 2 * tol
    both[k] = step | (near(P[k] + 0.25 * (P[k + 1] - P[k])) & near(0.5 * (P[k] + P[k + 1])) & near(P[k] + 0.75 * (P[k + 1] - P[k])))
    if not both.any():
        return [P]
    parts, cur = [], [P[0]]
    for i in range(len(P) - 1):
        if both[i]:
            parts.append(cur)
            cur = [P[i + 1]]
        else:
            cur.append(P[i + 1])
    parts.append(cur)
    if len(parts) > 1 and float(np.hypot(*(P[0] - P[-1]))) < 1e-9:      # a closed curve: the last part runs on
        parts[0] = parts.pop()[:-1] + parts[0]
    return [np.array(q) for q in parts if len(q) >= 2]


def join_ends(polys, reach):
    """Open polylines meeting end to end (a chain of curves): ends closer than 1e-5 become one point; ends that face each
    other across a gap up to `reach` (the curves run on into each other, so that lengthening them never makes them cross)
    are joined straight. Returns (the polylines, per polyline whether its (start, end) is joined)."""
    polys = [np.array(P) for P in polys]
    joined = [[False, False] for _ in polys]
    ends = [(i, e) for i in range(len(polys)) for e in (0, 1)]

    def way(i, e):                              # the direction the curve leaves by at that end
        P = polys[i] if e else polys[i][::-1]
        for q in P[-2::-1]:
            d = P[-1] - q
            n = float(np.hypot(*d))
            if n > 1e-9:
                return d / n
        return np.zeros(2)
    pairs = []
    for a in range(len(ends)):
        for b in range(a + 1, len(ends)):
            (i, e), (j, f) = ends[a], ends[b]
            if i == j and len(polys[i]) < 4:
                continue
            g = polys[j][-f] - polys[i][-e]
            d = float(np.hypot(*g))
            if d <= 1e-5:
                pairs.append((d, i, e, j, f))
            elif d <= reach:
                w, x = way(i, e), way(j, f)
                if float(w @ x) < -0.996 and float(w @ g) > 0.996 * d:
                    pairs.append((d, i, e, j, f))
    for d, i, e, j, f in sorted(pairs):
        near = d <= 1e-5
        if not near and (joined[i][e] or joined[j][f]):
            continue
        p = polys[i][-e].copy()
        if near:
            polys[j][-f] = p
        else:
            polys[j] = np.concatenate([polys[j], [p]] if f else [[p], polys[j]])
        joined[i][e] = joined[j][f] = True
    return polys, joined


# --------------------------------------------------------------------------- the arrangement

def apart(lp, near=1e-9):
    """A loop (range 0..1) without points that lie on the one before; one on the border stays."""
    on = lambda p: min(abs(p[0]), abs(p[0] - 1.0), abs(p[1]), abs(p[1] - 1.0)) < 1e-15
    out = []
    for p in lp:
        if out and np.hypot(*(p - out[-1])) <= near:
            if on(p) and not on(out[-1]):
                out[-1] = p
            continue
        out.append(p)
    while len(out) > 3 and np.hypot(*(out[0] - out[-1])) <= near:
        if on(out[-1]) and not on(out[0]):
            out[0] = out[-1]
        out.pop()
    return np.array(out)


class Regions:
    """The regions of one surface. `loops`: its current trim loops in uv (outer first, then holes; any
    number of regions), `curves`: trim curves as uv polylines (closed when the ends meet), `domain`:
    ((u0, u1), (v0, v1)). `extend`: how far open curve ends are lengthened (fraction of the domain) to
    reach an edge or another curve; the overshoot is pruned again."""

    def __init__(self, loops, curves, domain, extend=0.01):
        (u0, u1), (v0, v1) = domain
        self.o = np.array([u0, v0], dtype=np.float64)
        self.k = np.array([max(u1 - u0, 1e-300), max(v1 - v0, 1e-300)], dtype=np.float64)
        self.region = [self._n(lp) for lp in loops if len(lp) >= 3]
        polys = [(lp, True, -1) for lp in self.region]
        self.curve_ends = []                    # per curve: its two end points (open) or None (closed)
        self.seams = []                         # where closed curves start (Alias: a green marker)
        free = []                               # the open ones (polyline, curve index)
        for ci, c in enumerate(curves):
            P = self._n(c)
            if len(P) < 2:
                self.curve_ends.append(None)
                continue
            closed = len(P) > 3 and float(np.hypot(*(P[0] - P[-1]))) < 1e-6
            parts = off_border(P, self.region)
            if closed:
                self.curve_ends.append(None)
                self.seams.append(P[0].copy())
                if len(parts) == 1 and parts[0] is P:
                    polys.append((P[:-1], True, ci))
                    continue
            else:
                self.curve_ends.append((P[0].copy(), P[-1].copy()))
            free += [(Q, ci) for Q in parts]
        lines, joined = join_ends([Q for Q, _ci in free], min(extend, 0.01))
        for Q, ends, (_P, ci) in zip(lines, joined, free):
            polys.append((extend_open(Q, extend, (not ends[0], not ends[1])), False, ci))
        self._build(polys)

    def _n(self, P):
        return (np.asarray(P, dtype=np.float64)[:, :2] - self.o) / self.k

    def _d(self, P):
        return [tuple(map(float, q)) for q in np.asarray(P) * self.k + self.o]

    # ----------------------------------------------------------------- graph
    def _build(self, polys):
        nodes = []
        segs = []                               # (start node, end node, curve index or -1)
        seg_xy = []
        for P, closed, ci in polys:
            base = len(nodes)
            nodes += [tuple(q) for q in P]
            n = len(P)
            last = n if closed else n - 1
            for k in range(last):
                a, b = base + k, base + (k + 1) % n
                segs.append((a, b, ci))
                seg_xy.append((P[k], P[(k + 1) % n]))
        S = np.array(seg_xy, dtype=np.float64).reshape(-1, 2, 2)
        cuts = [[] for _ in segs]               # (t, node) per segment
        is_curve = np.array([s[2] >= 0 for s in segs], dtype=bool)
        ci_idx = np.nonzero(is_curve)[0]
        lo_idx = np.nonzero(~is_curve)[0]
        # curves against loops, curves against curves (loops do not cross each other)
        pairs = []
        if len(ci_idx) and len(lo_idx):
            ii, jj, tt, ss = _intersections(S[ci_idx], S[lo_idx])
            pairs += [(ci_idx[i], lo_idx[j], t, s) for i, j, t, s in zip(ii, jj, tt, ss)]
        if len(ci_idx) > 1:
            found = []                          # only curves whose boxes meet (many curves: Stitch And Seam's holes)
            for ga, gb in _near_curves(S, ci_idx, np.array([segs[x][2] for x in ci_idx])):
                ii, jj, tt, ss = _intersections(S[ga], S[gb])
                found += [(ga[i], gb[j], t, s) for i, j, t, s in zip(ii, jj, tt, ss)]
            found.sort(key=lambda x: (x[0], x[1]))   # (the order of one test of all against all)
            for a, b, t, s in found:
                if a >= b:
                    continue
                sa, sb = segs[a], segs[b]
                if sa[0] in (sb[0], sb[1]) or sa[1] in (sb[0], sb[1]):
                    continue                    # neighbours along one polyline
                pairs.append((a, b, t, s))
        for a, b, t, s in pairs:
            p = S[a, 0] + (S[a, 1] - S[a, 0]) * t
            nid = len(nodes)
            nodes.append(tuple(p))
            cuts[a].append((t, nid))
            cuts[b].append((s, nid))
        # merge nodes closer than EPS
        N = np.array(nodes, dtype=np.float64)
        parent = list(range(len(N)))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        grid = {}
        for i, (x, y) in enumerate(N):
            key = (int(math.floor(x / EPS)), int(math.floor(y / EPS)))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in grid.get((key[0] + dx, key[1] + dy), ()):
                        if abs(N[j, 0] - x) <= EPS and abs(N[j, 1] - y) <= EPS:
                            ra, rb = find(i), find(j)
                            if ra != rb:
                                parent[ra] = rb
            grid.setdefault(key, []).append(i)
        edges = {}
        for k, (a, b, ci) in enumerate(segs):
            seq = [(0.0, a)] + sorted(cuts[k]) + [(1.0, b)]
            ids = [find(n) for _t, n in seq]
            for x, y in zip(ids, ids[1:]):
                if x != y:
                    key = (min(x, y), max(x, y))
                    edges.setdefault(key, ci)
        # prune free ends
        adj = {}
        for (a, b) in edges:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
        stack = [v for v, ns in adj.items() if len(ns) == 1]
        while stack:
            v = stack.pop()
            if v not in adj or len(adj[v]) != 1:
                continue
            (w,) = adj.pop(v)
            edges.pop((min(v, w), max(v, w)), None)
            adj[w].discard(v)
            if len(adj[w]) == 1:
                stack.append(w)
            elif not adj[w]:
                adj.pop(w)
        self.N = N
        self.edges = edges
        self.adj = adj
        self._faces()

    def _faces(self):
        N = self.N
        out = {}
        for v, ns in self.adj.items():
            ang = sorted(ns, key=lambda w: math.atan2(N[w, 1] - N[v, 1], N[w, 0] - N[v, 0]))
            out[v] = ang
        pos = {v: {w: i for i, w in enumerate(ws)} for v, ws in out.items()}

        def nxt(h):
            a, b = h
            L = out[b]
            return (b, L[(pos[b][a] - 1) % len(L)])
        self.nxt = nxt
        seen = set()
        cycles = []
        for v, ws in out.items():
            for w in ws:
                h = (v, w)
                if h in seen:
                    continue
                cyc = []
                while h not in seen:
                    seen.add(h)
                    cyc.append(h)
                    h = nxt(h)
                cycles.append(cyc)
        self.cycles = cycles
        area = [signed_area(N[[h[0] for h in c]]) for c in cycles]
        # connected components
        comp = {}
        cid = 0
        for v in self.adj:
            if v in comp:
                continue
            st = [v]
            comp[v] = cid
            while st:
                x = st.pop()
                for y in self.adj[x]:
                    if y not in comp:
                        comp[y] = cid
                        st.append(y)
            cid += 1
        faces = [i for i, a in enumerate(area) if a > 1e-16]
        negs = [i for i, a in enumerate(area) if a <= 1e-16]
        poly = {i: N[[h[0] for h in cycles[i]]] for i in range(len(cycles))}
        parent = {}
        for n in negs:
            p0 = poly[n][0]
            c0 = comp[cycles[n][0][0]]
            best = None
            for f in faces:
                if comp[cycles[f][0][0]] == c0:
                    continue
                if area[f] > (best[1] if best else math.inf):
                    continue
                if inside_poly(tuple(p0), poly[f]):
                    best = (f, area[f])
            parent[n] = best[0] if best else -1
        self.face_ids = faces
        self.holes = {f: [n for n in negs if parent[n] == f] for f in faces}
        self.face_of = {}
        for i, c in enumerate(cycles):
            f = i if i in self.holes else parent.get(i, -1)
            for h in c:
                self.face_of[h] = f
        self.poly = poly
        self.area = {f: area[f] - sum(-area[n] for n in self.holes[f]) for f in faces}
        self.sample = {f: self._sample(f) for f in faces}
        self.inside = {f: self.sample[f] is not None and inside_loops(self.sample[f], self.region)
                       for f in faces}

    def _in_face(self, pt, f):
        return inside_poly(pt, self.poly[f]) and not any(inside_poly(pt, self.poly[h]) for h in self.holes[f])

    def _sample(self, f):
        P = self.poly[f]
        n = len(P)
        order = sorted(range(n), key=lambda k: -float(np.hypot(*(P[(k + 1) % n] - P[k]))))
        for k in order[:12]:
            a, b = P[k], P[(k + 1) % n]
            d = b - a
            ln = float(np.hypot(*d))
            if ln < 1e-14:
                continue
            m = 0.5 * (a + b)
            nrm = np.array([-d[1], d[0]]) / ln
            for frac in (0.25, 0.05, 0.01, 0.001):
                q = m + nrm * ln * frac
                if self._in_face(tuple(q), f):
                    return tuple(q)
        return None

    # ----------------------------------------------------------------- queries
    def faces(self):
        """The regions inside the surface's trimmed area: face ids."""
        return [f for f in self.face_ids if self.inside[f]]

    def face_at(self, uv):
        """The region holding point uv (surface parameters), or None."""
        p = tuple(self._n([uv])[0])
        for f in self.faces():
            if self._in_face(p, f):
                return f
        return None

    def sample_uv(self, f):
        return self._d([self.sample[f]])[0]

    def middle_uv(self, f, n=16):
        """A point well inside region f (the grid point farthest from its boundary), for box-selected
        selectors."""
        P = self.poly[f]
        lo, hi = P.min(axis=0), P.max(axis=0)
        segs = [np.stack([Q, np.roll(Q, -1, axis=0)], axis=1) for Q in [P] + [self.poly[h] for h in self.holes[f]]]
        S = np.concatenate(segs)
        best, bd = self.sample[f], -1.0
        for x in np.linspace(lo[0], hi[0], n + 2)[1:-1]:
            for y in np.linspace(lo[1], hi[1], n + 2)[1:-1]:
                q = (float(x), float(y))
                if not self._in_face(q, f):
                    continue
                a, b = S[:, 0], S[:, 1]
                ab = b - a
                t = np.clip(((q - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-300), 0, 1)
                d = float(np.min(np.hypot(*(a + ab * t[:, None] - q).T)))
                d -= 1e-3 * float(np.hypot(x - 0.5 * (lo[0] + hi[0]), y - 0.5 * (lo[1] + hi[1])))   # ties: the middle
                if d > bd:
                    best, bd = q, d
        return self._d([best])[0]

    def boundary(self, keep):
        """Trim loops (uv, outer first then its holes, per region) of the union of the faces `keep`."""
        keep = set(keep)
        B = {h for h, f in self.face_of.items() if f in keep and self.face_of.get((h[1], h[0]), -1) not in keep}
        loops, seen = [], set()
        for h0 in B:
            if h0 in seen:
                continue
            cyc, h = [], h0
            for _ in range(len(B) + 5):
                seen.add(h)
                cyc.append(h[0])
                c = self.nxt(h)
                for _r in range(len(self.adj[c[0]]) + 1):
                    if c in B:
                        break
                    c = self.nxt((c[1], c[0]))
                h = c
                if h == h0:
                    break
            loops.append(self.N[cyc])
        outers = [lp for lp in loops if signed_area(lp) > 0]
        holes = [lp for lp in loops if signed_area(lp) <= 0]
        res = []
        for o in sorted(outers, key=lambda lp: -signed_area(lp)):
            res.append(o)
            for hl in holes:
                # the smallest outer loop holding the hole
                owner = min((x for x in outers if inside_poly(tuple(hl[0]), x)), key=signed_area, default=None)
                if owner is o:
                    res.append(hl)
        return [self._d(apart(lp)) for lp in res]

    def markers(self):
        """Display markers in uv: ('ok', p) where a curve meets an edge or another curve, ('open', p) at a
        curve end that does not reach anything (Alias: green / yellow)."""
        out = [("ok", self._d([p])[0]) for p in self.seams]
        on_curve = {}
        for (a, b), ci in self.edges.items():
            if ci >= 0:
                on_curve.setdefault(ci, set()).update((a, b))
        for ci, ends in enumerate(self.curve_ends):
            vs = on_curve.get(ci, set())
            if ends is None:
                continue
            for e in ends:
                ok = any(float(np.hypot(*(self.N[v] - e))) < 0.03 for v in vs) and any(
                    len(self.adj.get(v, ())) > 2 for v in vs if float(np.hypot(*(self.N[v] - e))) < 0.03)
                out.append(("ok" if ok else "open", self._d([e])[0]))
        return out


def trim_result(loops, curves, domain, selectors, mode, extend=0.01):
    """Keep / Discard / Divide (mode) the regions holding the selectors (uv points). Returns
    (loops for the surface, [loops for each new surface (Divide)], number of regions picked); the
    surface loops are None when nothing changes."""
    R = Regions(loops, curves, domain, extend)
    picked = []
    for s in selectors:
        f = R.face_at(s)
        if f is not None and f not in picked:
            picked.append(f)
    if not picked:
        return None, [], 0
    allf = R.faces()
    if mode == "KEEP":
        return R.boundary(picked), [], len(picked)
    rest = [f for f in allf if f not in picked]
    if mode == "DISCARD":
        return (R.boundary(rest) if rest else []), [], len(picked)
    # DIVIDE: each picked region its own surface, the rest stays
    return (R.boundary(rest) if rest else []), [R.boundary([f]) for f in picked], len(picked)
