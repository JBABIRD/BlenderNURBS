# SPDX-License-Identifier: GPL-3.0-or-later
"""Shell topology for the IGES B-rep export (faces 510, loops 508, edges 504, vertices 502).

A shell is a set of faces (surfaces with trim loops in (u, v)). Every loop is sampled densely in 3D;
each piece of a loop is matched to the boundary of another face (or another part of the same face,
for the seam of a closed surface) that runs along it within the tolerance. The loop is cut where
its neighbour changes; the cut points are refined by bisection and merged across faces into
vertices. Matching pieces of two faces become one edge (one model-space curve) used by both
loops, in opposite directions when the faces are oriented alike. Pieces without a partner are free
edges (the shell is open); pieces that collapse to a point (a pole) are vertex uses.

Loops are oriented as IGES and STEP expect: the outer loop counter-clockwise in (u, v), holes
clockwise, so the face lies to the left of its boundary seen against the surface normal
(Su x Sv). Faces are then turned (shell orientation flag 0) so that neighbours agree, and for a
closed shell so that the normals point outwards.

Plain Python with numpy; surfaces are evaluated through a callback, so it runs without Blender.
"""
import math

import numpy as np


def _area(uv):
    a = np.asarray(uv, dtype=np.float64)
    x, y = a[:, 0], a[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _clean_loop(lp):
    out = []
    for p in lp:
        q = (float(p[0]), float(p[1]))
        if not out or abs(q[0] - out[-1][0]) > 1e-14 or abs(q[1] - out[-1][1]) > 1e-14:
            out.append(q)
    while len(out) > 1 and abs(out[0][0] - out[-1][0]) <= 1e-14 and abs(out[0][1] - out[-1][1]) <= 1e-14:
        out.pop()
    return out


def _seg_dist(p, a, b):
    """Distance from p to segment ab, and the segment's parameter of the closest point."""
    ab = b - a
    l2 = float(ab @ ab)
    t = 0.0 if l2 == 0.0 else min(1.0, max(0.0, float((p - a) @ ab) / l2))
    return float(np.linalg.norm(a + ab * t - p)), t


def _turns(a, b, c, eps):
    """A corner of more than 10 degrees at b."""
    d1, d2 = b - a, c - b
    n1, n2 = float(np.linalg.norm(d1)), float(np.linalg.norm(d2))
    return n1 > eps and n2 > eps and float(d1 @ d2) < math.cos(math.radians(10.0)) * n1 * n2


def _douglas_peucker(P, keep, eps):
    """Indices of P to keep (first, last and every index in keep always)."""
    n = len(P)
    if n <= 2:
        return list(range(n))
    out = {0, n - 1} | {i for i in keep if 0 <= i < n}
    stack = []
    ks = sorted(out)
    for a, b in zip(ks, ks[1:]):
        stack.append((a, b))
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        A, B = P[a], P[b]
        AB = B - A
        L = float(np.linalg.norm(AB))
        seg = P[a + 1:b]
        if L < 1e-300:
            d = np.linalg.norm(seg - A, axis=1)
        else:
            d = np.linalg.norm(np.cross(seg - A, AB / L), axis=1)
        k = int(np.argmax(d))
        if d[k] > eps:
            m = a + 1 + k
            out.add(m)
            stack += [(a, m), (m, b)]
    return sorted(out)


class _Loop:
    __slots__ = ("face", "index", "U", "P", "orig", "lab", "gap")

    def __init__(self, face, index, U, P, orig):
        self.face, self.index = face, index
        self.U, self.P, self.orig = U, P, orig
        self.lab = None
        self.gap = None

    @property
    def n(self):
        return len(self.U)


class _Grid:
    """Spatial hash of loop segments."""

    def __init__(self, cell):
        self.cell = cell
        self.cells = {}

    def _key(self, p):
        c = self.cell
        return (math.floor(p[0] / c), math.floor(p[1] / c), math.floor(p[2] / c))

    def add(self, item, a, b):
        ka, kb = self._key(a), self._key(b)
        for x in range(min(ka[0], kb[0]), max(ka[0], kb[0]) + 1):
            for y in range(min(ka[1], kb[1]), max(ka[1], kb[1]) + 1):
                for z in range(min(ka[2], kb[2]), max(ka[2], kb[2]) + 1):
                    self.cells.setdefault((x, y, z), []).append(item)

    def near(self, p, r):
        lo, hi = self._key(p - r), self._key(p + r)
        seen = set()
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                for z in range(lo[2], hi[2] + 1):
                    for it in self.cells.get((x, y, z), ()):
                        if it not in seen:
                            seen.add(it)
                            yield it


def build(face_loops, evaluate, tol, diag=None):
    """Topology of one shell.

    face_loops: per face a list of (u, v) loops, outer first (an empty list: the face is skipped).
    evaluate(face, uvs) -> (points (n, 3), normals (n, 3)) as arrays or lists.
    tol: largest gap between two faces' boundaries that still makes a shared edge.
    Returns {"vertices": [(x, y, z)], "edges": [(points (k, 3) list, v0, v1)],
             "faces": [{"flip": bool, "loops": [[use]]}] (None for skipped faces),
             "closed": bool, "free": number of free edges},
    use = {"vertex": bool, "index": edge or vertex number, "forward": bool, "uv": [(u, v)]}:
    "uv" runs along the edge's model curve (reversed against the loop when forward is False)."""
    ev = lambda f, uv: tuple(np.asarray(a, dtype=np.float64).reshape(-1, 3) for a in evaluate(f, uv))
    # ---- loops, oriented, and a first 3D sampling for the size
    raw = []
    for fi, loops in enumerate(face_loops):
        for li, lp in enumerate(loops or []):
            lp = _clean_loop(lp)
            if len(lp) < 3:
                continue
            ar = _area(lp)
            if (li == 0 and ar < 0) or (li > 0 and ar > 0):
                lp = lp[::-1]
            raw.append((fi, li, lp))
    if not raw:
        return {"vertices": [], "edges": [], "faces": [None] * len(face_loops), "closed": False, "free": 0}
    first = {}
    allp = []
    for fi, li, lp in raw:
        uv = np.asarray(lp, dtype=np.float64)
        mids = (uv + np.roll(uv, -1, axis=0)) / 2
        P = ev(fi, [tuple(q) for q in np.vstack([uv, mids])])[0]
        first[(fi, li)] = (uv, P[:len(uv)], P[len(uv):])
        allp.append(P)
    allp = np.vstack(allp)
    if diag is None:
        diag = float(np.linalg.norm(allp.max(axis=0) - allp.min(axis=0))) or 1.0
    h = max(diag / 800.0, tol * 0.5, 1e-12)
    eps0 = 1e-9 * diag
    # ---- dense sampling
    loops = []
    for fi, li, lp in raw:
        uv, P0, Pm = first[(fi, li)]
        m = len(uv)
        U, orig = [], []
        for k in range(m):
            a, b = uv[k], uv[(k + 1) % m]
            L = float(np.linalg.norm(Pm[k] - P0[k]) + np.linalg.norm(P0[(k + 1) % m] - Pm[k]))
            n = int(min(4000, max(1, math.ceil(L / h))))
            for j in range(n):
                U.append(a + (b - a) * (j / n))
                orig.append(j == 0)
        U = np.asarray(U)
        P = ev(fi, [tuple(q) for q in U])[0]
        loops.append(_Loop(fi, li, U, P, np.asarray(orig)))
    # ---- which boundary runs along each segment
    grid = _Grid(max(2 * h, 2 * tol))
    for gi, L in enumerate(loops):
        n = L.n
        for k in range(n):
            grid.add((gi, k), L.P[k], L.P[(k + 1) % n])

    def dist_to_loop(p, gj, r):
        best = math.inf
        for (g2, k2) in grid.near(p, r):
            if g2 != gj:
                continue
            L2 = loops[g2]
            d, _t = _seg_dist(p, L2.P[k2], L2.P[(k2 + 1) % L2.n])
            best = min(best, d)
        return best

    for gi, L in enumerate(loops):
        n = L.n
        lab, gap = [None] * n, [0.0] * n
        for k in range(n):
            a, b = L.P[k], L.P[(k + 1) % n]
            dv = b - a
            ln = float(np.linalg.norm(dv))
            if ln <= eps0:
                lab[k] = "D"                      # collapsed (pole)
                continue
            mid, dv = (a + b) / 2, dv / ln
            best, bd = None, tol
            for (g2, k2) in grid.near(mid, tol):
                L2 = loops[g2]
                if g2 == gi:
                    dk = abs(k2 - k)
                    if min(dk, n - dk) <= 3:
                        continue                  # itself, or its neighbours in the same loop
                a2, b2 = L2.P[k2], L2.P[(k2 + 1) % L2.n]
                d2 = b2 - a2
                l2 = float(np.linalg.norm(d2))
                if l2 <= eps0 or abs(float(dv @ d2)) / l2 < 0.8:
                    continue
                raw = float((mid - a2) @ d2) / (l2 * l2)
                if max(-raw, raw - 1.0) * l2 > 0.25 * ln:
                    continue                      # beyond its end: two boundaries meeting end to end on one
                                                  # line (adjacent surfaces' collinear edges) are not shared
                d, _t = _seg_dist(mid, a2, b2)
                if d <= bd:
                    best, bd = g2, d
            lab[k], gap[k] = best, (bd if best is not None else 0.0)
        # single stray segments take their neighbours' label
        if n >= 3:
            for k in range(n):
                p, q = lab[k - 1], lab[(k + 1) % n]
                if lab[k] != p and p == q:
                    lab[k] = p
        L.lab, L.gap = lab, gap

    # ---- cut points: where the neighbour changes, refined by bisection
    def run_gap(L, k0, step):
        """Largest gap of the run that ends (step -1) or starts (step +1) at segment k0."""
        n, lab0, g = L.n, L.lab[k0], 0.0
        k, cntk = k0, 0
        while cntk < n and L.lab[k % n] == lab0:
            g = max(g, L.gap[k % n])
            k += step
            cntk += 1
        return g

    # the loops' corners: a neighbour that ends beside a longer edge ends at one of its own
    corners = [[L.P[j] for j in range(L.n) if L.orig[j] and _turns(L.P[j - 1], L.P[j], L.P[(j + 1) % L.n], eps0)] for L in loops]
    inserts = {}                                    # loop -> [(segment, t, uv, P, A, B)]
    for gi, L in enumerate(loops):
        n = L.n
        cuts = [k for k in range(n) if L.lab[k - 1] != L.lab[k]]
        new_pts = inserts.setdefault(gi, [])
        for k in cuts:
            A, B = L.lab[k - 1], L.lab[k]
            # path P[k-1] -> P[k] -> P[k+1], s in [0, 2]
            ia, ib, ic = (k - 1) % n, k, (k + 1) % n

            def at(s):
                if s <= 1.0:
                    uv = L.U[ia] + (L.U[ib] - L.U[ia]) * s
                else:
                    uv = L.U[ib] + (L.U[ic] - L.U[ib]) * (s - 1.0)
                return uv
            if L.orig[ib] and _turns(L.P[ia], L.P[ib], L.P[ic], eps0):
                continue                            # a corner of the loop itself: the cut stays on it
            if gi in (A, B):
                continue                            # along its own loop (a seam): nothing to refine against
            # at the corner of the neighbour that ends here
            way, best = L.P[ic] - L.P[ia], None
            for t in (A, B):
                for c in corners[t] if isinstance(t, int) else ():
                    if (float((L.P[ia] - c) @ way) >= 0 or float((L.P[ic] - c) @ way) <= 0
                            or np.linalg.norm(c - L.P[ib]) > np.linalg.norm(way) + tol):
                        continue
                    lo, hi = 0.0, 2.0
                    for _ in range(50):
                        mid = (lo + hi) / 2
                        if float((ev(L.face, [tuple(at(mid))])[0][0] - c) @ way) < 0:
                            lo = mid
                        else:
                            hi = mid
                    s = (lo + hi) / 2
                    d = float(np.linalg.norm(ev(L.face, [tuple(at(s))])[0][0] - c))
                    if d <= tol and (best is None or d < best[0]):
                        best = (d, s)
            if best is not None:
                s = best[1]
                if abs(s - 1.0) >= 1e-9:
                    uv = at(s)
                    new_pts.append((ia if s < 1.0 else ib, s if s < 1.0 else s - 1.0, uv, ev(L.face, [tuple(uv)])[0][0], A, B))
                continue
            if isinstance(A, int):
                target, want_first = A, False
                thr = max(3.0 * run_gap(L, (k - 1) % n, -1), 1e-10 * diag)
            elif isinstance(B, int):
                target, want_first = B, True
                thr = max(3.0 * run_gap(L, k, 1), 1e-10 * diag)
            else:
                continue                            # free / pole: the cut stays at P[k]
            thr = min(thr, tol)

            def near(s):
                return dist_to_loop(ev(L.face, [tuple(at(s))])[0][0], target, tol) <= thr
            lo, hi = 0.0, 2.0
            if want_first:                          # first s near B: near(lo) False, near(hi) True
                if near(lo) or not near(hi):
                    continue
                for _ in range(40):
                    mid = (lo + hi) / 2
                    if near(mid):
                        hi = mid
                    else:
                        lo = mid
                s = hi
            else:                                   # last s near A: near(lo) True, near(hi) False
                if not near(lo) or near(hi):
                    continue
                for _ in range(40):
                    mid = (lo + hi) / 2
                    if near(mid):
                        lo = mid
                    else:
                        hi = mid
                s = lo
            if abs(s - 1.0) < 1e-9:
                continue
            uv = at(s)
            P = ev(L.face, [tuple(uv)])[0][0]
            seg = ia if s < 1.0 else ib
            new_pts.append((seg, s if s < 1.0 else s - 1.0, uv, P, A, B))
    # insert after all cuts are found (the grid holds the old segment numbers); from the end of each loop
    for gi, new_pts in inserts.items():
        if not new_pts:
            continue
        L = loops[gi]
        U, P, orig, lab, gap = list(L.U), list(L.P), list(L.orig), list(L.lab), list(L.gap)
        for seg, t, uv, Pn, A, B in sorted(new_pts, key=lambda x: (x[0], x[1]), reverse=True):
            # cut on segment seg: (start -> x) keeps A, (x -> end) is B
            j = seg + 1
            U.insert(j, uv)
            P.insert(j, Pn)
            orig.insert(j, True)
            lab.insert(j, B)
            lab[seg] = A
            gap.insert(j, gap[seg])
        L.U, L.P, L.orig = np.asarray(U), np.asarray(P), np.asarray(orig)
        L.lab, L.gap = lab, gap

    # ---- a neighbour whose run starts and ends at one corner (a band closed round its seam, against a ring whose seam is
    # elsewhere): cut there too
    split = [[False] * L.n for L in loops]
    more = []
    for g2, L in enumerate(loops):
        for k in range(L.n):
            if L.lab[k - 1] != L.lab[k] and _turns(L.P[k - 1], L.P[k], L.P[(k + 1) % L.n], eps0):
                more += [(g, L.P[k], g2) for g in (L.lab[k - 1], L.lab[k]) if isinstance(g, int) and g != g2]
    for g, c, g2 in more:
        L = loops[g]
        n = L.n
        if any((split[g][k] or L.lab[k - 1] != L.lab[k]) and np.linalg.norm(L.P[k] - c) <= tol for k in range(n)):
            continue
        near = [(_seg_dist(c, L.P[k], L.P[(k + 1) % n]), k) for k in range(n) if L.lab[k] == g2]
        if not near or min(near)[0][0] > tol:
            continue
        (_d, t), k = min(near)
        if t <= 1e-9 or t >= 1 - 1e-9:
            k = (k + (t > 0.5)) % n
            split[g][k] = True
            L.orig[k] = True
            continue
        q0, q1, way = L.U[k], L.U[(k + 1) % n], L.P[(k + 1) % n] - L.P[k]
        lo, hi = 0.0, 1.0
        for _ in range(50):
            mid = (lo + hi) / 2
            if float((ev(L.face, [tuple(q0 + (q1 - q0) * mid)])[0][0] - c) @ way) < 0:
                lo = mid
            else:
                hi = mid
        uv = q0 + (q1 - q0) * ((lo + hi) / 2)
        L.U, L.P = np.insert(L.U, k + 1, uv, axis=0), np.insert(L.P, k + 1, ev(L.face, [tuple(uv)])[0][0], axis=0)
        L.orig = np.insert(L.orig, k + 1, True)
        L.lab.insert(k + 1, L.lab[k])
        L.gap.insert(k + 1, L.gap[k])
        split[g].insert(k + 1, True)

    # ---- loops along one neighbour all the way round: start both at the same point
    for gi, L in enumerate(loops):
        if any(split[gi]) or len(set(map(str, L.lab))) != 1 or not isinstance(L.lab[0], int):
            continue
        gj = L.lab[0]
        L2 = loops[gj]
        if gj <= gi or any(split[gj]) or len(set(map(str, L2.lab))) != 1 or L2.lab[0] != gi:
            continue
        p0 = L.P[0]
        best = (math.inf, 0, 0.0)
        for k2 in range(L2.n):
            d, t = _seg_dist(p0, L2.P[k2], L2.P[(k2 + 1) % L2.n])
            if d < best[0]:
                best = (d, k2, t)
        _d, k2, t = best
        U2, P2, o2, l2, g2 = list(L2.U), list(L2.P), list(L2.orig), list(L2.lab), list(L2.gap)
        if 1e-9 < t < 1 - 1e-9:
            uv = L2.U[k2] + (L2.U[(k2 + 1) % L2.n] - L2.U[k2]) * t
            U2.insert(k2 + 1, uv)
            P2.insert(k2 + 1, ev(L2.face, [tuple(uv)])[0][0])
            o2.insert(k2 + 1, True)
            l2.insert(k2 + 1, l2[k2])
            g2.insert(k2 + 1, g2[k2])
            start = k2 + 1
        else:
            start = (k2 + (1 if t >= 0.5 else 0)) % len(U2)
            o2[start] = True
        rot = lambda a: a[start:] + a[:start]
        L2.U, L2.P, L2.orig = np.asarray(rot(U2)), np.asarray(rot(P2)), np.asarray(rot(o2))
        L2.lab, L2.gap = rot(l2), rot(g2)
        L.orig = np.asarray(L.orig).copy()
        L.orig[0] = True

    # ---- runs
    runs = []                                       # dicts
    for gi, L in enumerate(loops):
        n = L.n
        cuts = [k for k in range(n) if L.lab[k - 1] != L.lab[k] or split[gi][k]]
        if not cuts:
            spans = [(0, n)]                        # whole loop: P[0] .. P[0]
        else:
            spans = [(c, (cuts[(i + 1) % len(cuts)] - c) % n or n) for i, c in enumerate(cuts)]
        for start, count in spans:
            idx = [(start + j) % n for j in range(count + 1)]
            runs.append({"loop": gi, "idx": idx, "lab": L.lab[start], "P": L.P[idx], "U": L.U[idx],
                         "orig": L.orig[idx]})
    # ---- vertices: run ends merged within the tolerance
    vpos, vgrid = [], _Grid(max(tol, 1e-12) * 2)

    def vertex(p):
        for vi in vgrid.near(p, tol):
            if np.linalg.norm(vpos[vi][0] / vpos[vi][1] - p) <= tol:
                vpos[vi][0] += p
                vpos[vi][1] += 1
                return vi
        vpos.append([p.astype(np.float64).copy(), 1])
        vi = len(vpos) - 1
        vgrid.add(vi, p, p)
        return vi
    for r in runs:
        r["v0"] = vertex(r["P"][0])
        r["v1"] = vertex(r["P"][-1])
    V = [tuple(map(float, s / c)) for s, c in vpos]

    # ---- pair runs into shared edges
    def direction_at(r, frac):
        P = r["P"]
        k = min(len(P) - 2, max(0, int(frac * (len(P) - 1))))
        return P[k], P[k + 1] - P[k]

    by_loop = {}
    for ri, r in enumerate(runs):
        by_loop.setdefault(r["loop"], []).append(ri)
    partner, same = {}, {}
    for ri, r in enumerate(runs):
        if ri in partner or not isinstance(r["lab"], int):
            continue
        gj, gi = r["lab"], r["loop"]
        ends = sorted((r["v0"], r["v1"]))
        pm, dm = direction_at(r, 0.5)
        best = None
        for rj in by_loop.get(gj, ()):
            if rj == ri or rj in partner:
                continue
            q = runs[rj]
            if q["lab"] != gi or sorted((q["v0"], q["v1"])) != ends:
                continue
            P = q["P"]
            d = min(_seg_dist(pm, P[k], P[k + 1])[0] for k in range(len(P) - 1))
            if d <= 2 * tol + 2 * h and (best is None or d < best[0]):
                best = (d, rj)
        if best is None:
            continue
        rj = best[1]
        q = runs[rj]
        P = q["P"]
        k = min(range(len(P) - 1), key=lambda k: _seg_dist(pm, P[k], P[k + 1])[0])
        sd = float(dm @ (P[k + 1] - P[k])) > 0
        partner[ri], partner[rj] = rj, ri
        same[ri] = same[rj] = sd

    # ---- edges and uses
    eps = max(min(tol * 0.05, h * 0.05), 1e-9 * diag)
    edges, use_of = [], {}

    def uv_of(r):
        keep = [0, len(r["U"]) - 1] + [j for j in range(len(r["U"])) if r["orig"][j]]
        return [tuple(map(float, r["U"][j])) for j in sorted(set(keep))]

    def model_curve(r):
        P = np.array(r["P"], dtype=np.float64)
        P[0], P[-1] = V[r["v0"]], V[r["v1"]]
        keep = _douglas_peucker(P, [], eps)
        return [tuple(map(float, P[j])) for j in keep]

    free = 0
    for ri, r in enumerate(runs):
        if ri in use_of:
            continue
        if r["lab"] == "D":
            use_of[ri] = {"vertex": True, "index": r["v0"], "forward": True, "uv": uv_of(r)}
            continue
        e = len(edges)
        edges.append((model_curve(r), r["v0"], r["v1"]))
        use_of[ri] = {"vertex": False, "index": e, "forward": True, "uv": uv_of(r)}
        if ri in partner:
            rj = partner[ri]
            q = runs[rj]
            fwd = same[ri]
            uv = uv_of(q)
            use_of[rj] = {"vertex": False, "index": e, "forward": fwd, "uv": uv if fwd else uv[::-1]}
        else:
            free += 1
    # ---- faces
    faces = [None if not lps else {"flip": False, "loops": []} for lps in face_loops]
    for gi, L in enumerate(loops):
        uses = [use_of[ri] for ri in by_loop.get(gi, ())]
        faces[L.face]["loops"].append((L.index, uses))
    for f in faces:
        if f is not None:
            f["loops"] = [u for _i, u in sorted(f["loops"], key=lambda x: x[0])]
            if not f["loops"]:
                f["loops"] = []
    # ---- orientation: neighbours alike (a shared edge runs both ways), closed shells outwards
    nf = len(face_loops)
    adj = {}
    for ri, rj in partner.items():
        fa, fb = loops[runs[ri]["loop"]].face, loops[runs[rj]["loop"]].face
        if fa != fb:
            adj.setdefault(fa, []).append((fb, same[ri]))
    flip = [None] * nf
    for s0 in range(nf):
        if faces[s0] is None or flip[s0] is not None:
            continue
        flip[s0] = False
        comp, todo = [s0], [s0]
        while todo:
            f = todo.pop()
            for g, sd in adj.get(f, ()):
                if flip[g] is None:
                    flip[g] = flip[f] ^ sd
                    comp.append(g)
                    todo.append(g)
        if sum(flip[c] for c in comp) * 2 > len(comp):
            for c in comp:
                flip[c] = not flip[c]
    closed = len(edges) > 0 and all(ri in partner or r["lab"] == "D" for ri, r in enumerate(runs))
    if closed:
        votes = 0
        samples = []
        for fi, lps in enumerate(face_loops):
            if not lps:
                continue
            pts = _inside_samples([_clean_loop(lp) for lp in lps])
            if not pts:
                continue
            P, N = ev(fi, pts)
            s = -1.0 if flip[fi] else 1.0
            samples += [(P[k], N[k] * s) for k in range(len(P))]
        if samples:
            PP = np.array([p for p, _n in samples])
            NN = np.array([n for _p, n in samples])
            for d in np.eye(3).tolist() + (-np.eye(3)).tolist():
                d = np.asarray(d)
                k = int(np.argmax(PP @ d))
                votes += 1 if float(NN[k] @ d) >= 0 else -1
            if votes < 0:
                flip = [None if x is None else not x for x in flip]
    for fi, f in enumerate(faces):
        if f is not None:
            f["flip"] = bool(flip[fi])
    return {"vertices": V, "edges": edges, "faces": faces, "closed": closed, "free": free}


def native(shell_topology, geoms, face_loops, tol, tight=False):
    """build() by the core's shell_topology (sc.shell_topology; surfcore/src/shell_topology.rs: the same steps, on all cores),
    for surfaces instead of a callback. tight: sewn with 1/100, 1/10 or all of `tol`, the next one only when it leaves fewer
    edges open (a wide tolerance joins what is apart on small faces)."""
    v, e, f, closed, free = shell_topology([(g, [[(float(p[0]), float(p[1])) for p in lp] for lp in loops or ()])
                                            for g, loops in zip(geoms, face_loops)], tol, tight)
    return {"vertices": v, "edges": e, "closed": closed, "free": free,
            "faces": [None if x is None else {"flip": x[0], "loops": [[{"vertex": u[0], "index": u[1], "forward": u[2], "uv": u[3]}
                                                                       for u in lp] for lp in x[1]]} for x in f]}


def _inside(p, poly):
    x, y = p
    c = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _inside_samples(lps, n=9):
    """(u, v) points inside the outer loop and outside the holes, on a grid."""
    outer = lps[0]
    if len(outer) < 3:
        return []
    a = np.asarray(outer)
    (u0, v0), (u1, v1) = a.min(axis=0), a.max(axis=0)
    out = []
    for i in range(n):
        for j in range(n):
            p = (u0 + (u1 - u0) * (i + 0.5) / n, v0 + (v1 - v0) * (j + 0.5) / n)
            if _inside(p, outer) and not any(len(h) >= 3 and _inside(p, h) for h in lps[1:]):
                out.append(p)
    return out
