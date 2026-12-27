# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit Scan with several surfaces: neighbours fitted to a scan together, joined with G0, G1 or G2 (Surfcore's own; one surface: Alias' rule, meshfit.py).

All CVs are unknowns of one least-squares system: the distance to the scan along the surfaces' normals, the CV rows' evenness, the outline (edges
without a neighbour stay where they are along the surface). The joints are exact linear conditions on the CVs: along a common edge with the same
parameter, B' = -k A' and B'' = k k A'' (derivatives into each surface, k one number per joint) give G1 and G2. They are written down at as many places
as the splines along the edge have CVs, so they hold all along. Degrees and spans stay as they are.

`Net` finds the joints and solves; `Net.measure` says how the joints came out, measured on the surfaces themselves.
"""
import numpy as np

from . import dense

EDGES = ("U0", "U1", "V0", "V1")
ROUNDS = 24                                     # at most: the places on the surfaces are looked up again in each
SETTLE = 5                                      # from this round on every scan point stays with its surface
EVEN, FAIR = 10.0, 1.0                          # weights of the CV rows' second differences along and off the surface (as shares of the rows' distance), for Smoothing 1
SLIDE, OUTLINE, SEAM = 0.03, 0.03, 0.01         # weights along the surface: of the scan points (they only slow it down), the free edges, the joints
FLOOR = 1e-4                                    # (a net nearer to the scan than this share of its size is smoothed as if it were that far off)
OWN = 0.7                                       # a scan with more than this share of its points over one surface belongs to it
PAST = 0.25                                     # (points beside a surface by more than this share of its width are its neighbour's)
ROBUST = 4.0                                    # scan points farther off than this many times the middle one count less
STEP, TRIES, TRIAL = 0.8, 3, 3                  # the joints' k: changed by this factor, so many times through all joints, so many rounds for each trial
CALM = 0.2                                      # there the rows' evenness counts only so much
MOST_JOINTS, MOST_CVS = 12, 800                 # larger nets keep the k that comes from the surfaces' widths


class Refused(ValueError):
    """Why there is no fit (Fit Scan's message). place: a point for the {} in the text (scene units)."""
    def __init__(self, text, place=None):
        super().__init__(text)
        self.place = place


# --------------------------------------------------------------------------- splines in 0..1

def _unit(k, d):
    k = np.asarray(k, float)
    return (k - k[d]) / (k[-d - 1] - k[d])


def _basis(k, d, t):
    from .curveedit import basis_matrix
    return basis_matrix(list(k), d, np.clip(np.asarray(t, float), 0.0, 1.0))


def _ends(k, d):
    """The rows that give value, first and second derivative at t = 0 from the CVs (clamped knots); at t = 1 with inward derivatives."""
    def one(k):
        n, out = len(k) - d - 1, []
        M, q, kk = np.eye(n), d, np.asarray(k)
        for _ in range(3):
            out.append(M[0] if len(M) else np.zeros(n))
            if q == 0 or len(M) < 2:
                M = np.zeros((1, n))
                continue
            g = kk[q + 1:q + len(M)] - kk[1:len(M)]
            M = q * (M[1:] - M[:-1]) / np.where(g > 1e-14, g, np.inf)[:, None]
            kk, q = kk[1:-1], q - 1
        return np.array(out)
    return one(k), one(1.0 - np.asarray(k)[::-1])[:, ::-1]


def _sites(spaces):
    """Greville places of the splines that hold all of `spaces` [(knots, degree)]: a condition met there holds all along."""
    p = max(d for _k, d in spaces)
    br = {}
    for k, d in spaces:
        x, m = np.unique(np.round(k[d + 1:-d - 1], 9), return_counts=True)
        for a, b in zip(x, m):
            if 1e-9 < a < 1 - 1e-9:
                br[a] = max(br.get(a, 0), int(b) + p - d)
    K = np.array([0.0] * (p + 1) + [a for a in sorted(br) for _ in range(min(br[a], p))] + [1.0] * (p + 1))
    return np.array([K[i + 1:i + p + 1].mean() for i in range(len(K) - p - 1)]) if p else np.array([0.5])


# --------------------------------------------------------------------------- the net

class Net:
    def __init__(self, sc, surfs, fixed=(), join=2.0, continuity=2, names=None):
        """surfs: SurfT in world space; fixed: numbers of those that stay; join: how far apart common edges may lie now."""
        self.sc, self.cont, self.fixed, self.names = sc, continuity, set(fixed), names or [f"surface {i + 1}" for i in range(len(surfs))]
        self.S = [tuple(S) if i in self.fixed or S[7] is None else sc.surface_rebuild(S, S[0], S[1], self._spans(S[2], S[0]), self._spans(S[3], S[1])) for i, S in enumerate(surfs)]
        self.free = [i for i in range(len(self.S)) if i not in self.fixed]
        self.k = [(_unit(S[2], S[0]), _unit(S[3], S[1])) for S in self.S]
        self.off, z = {}, 0
        for i in self.free:
            self.off[i] = z
            z += self.S[i][4] * self.S[i][5]
        self.Z = z
        self.X = np.vstack([np.asarray(self.S[i][6], float) for i in self.free]) if self.free else np.zeros((0, 3))
        self.size = float(np.linalg.norm(np.ptp(np.vstack([np.asarray(S[6], float) for S in self.S]), axis=0)))
        self._find_joints(join)
        self._ratios()

    @staticmethod
    def _spans(k, d):
        return len(np.unique(np.round(k[d:-d], 12))) - 1

    # ----------------------------------------------------------------- evaluation
    def surf(self, i):
        if i in self.fixed:
            return self.S[i]
        S = self.S[i]
        return (*S[:6], [tuple(map(float, q)) for q in self.X[self.off[i]:self.off[i] + S[4] * S[5]]], None)

    def _uv(self, i, st):
        """Places in 0..1 as the surface's own parameters."""
        S = self.S[i]
        a, b, c, d = S[2][S[0]], S[2][-S[0] - 1], S[3][S[1]], S[3][-S[1] - 1]
        st = np.asarray(st, float)
        return [(float(a + (b - a) * s), float(c + (d - c) * t)) for s, t in st]

    @staticmethod
    def on_edge(e, t):
        t = np.asarray(t, float)
        f = np.full(len(t), float(e[1]))
        return np.c_[f, t] if e[0] == "U" else np.c_[t, f]

    def edge(self, i, e, t):
        return np.array(self.sc.surface_eval(self.surf(i), self._uv(i, self.on_edge(e, t)))[0])

    def width(self, i, e):
        """How far the surface reaches across from that edge."""
        t = np.linspace(0.05, 0.95, 9)
        P = np.array([self.edge_at(i, e, t, s) for s in np.linspace(0, 1, 9)])
        return float(np.median(np.linalg.norm(np.diff(P, axis=0), axis=2).sum(0)))

    def edge_at(self, i, e, t, s):
        """The line at the share s across, from the edge e."""
        f = np.full(len(t), s if e[1] == "0" else 1.0 - s)
        return np.array(self.sc.surface_eval(self.surf(i), self._uv(i, np.c_[f, t] if e[0] == "U" else np.c_[t, f]))[0])

    # ----------------------------------------------------------------- joints
    def _find_joints(self, join):
        """self.J: [(a, edge, b, edge, turned round)], each edge once; self.part: edges that lie on a part of a longer one."""
        t = np.linspace(0, 1, 33)
        E = {(i, e): self.edge(i, e, t) for i in range(len(self.S)) for e in EDGES}
        long = {q: float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) for q, P in E.items()}

        def off(P, Q):                          # the farthest place of P from the line Q
            a, d = Q[:-1], np.diff(Q, axis=0)
            w = P[:, None] - a
            s = np.clip((w * d).sum(2) / np.maximum((d * d).sum(1), 1e-300), 0, 1)
            return np.linalg.norm(w - s[..., None] * d, axis=2).min(1)
        found, self.part = [], []
        keys = [q for q in E if long[q] > 4.0 * join]
        for x, p in enumerate(keys):
            for q in keys[x + 1:]:
                if p[0] == q[0] and p[1][0] != q[1][0]:
                    continue
                P, Q = E[p], E[q]
                lo, hi = np.maximum(P.min(0), Q.min(0)), np.minimum(P.max(0), Q.max(0))
                if np.linalg.norm(np.maximum(lo - hi, 0)) > join:
                    continue
                same, back = (max(np.linalg.norm(P[0] - R[0]), np.linalg.norm(P[-1] - R[-1])) for R in (Q, Q[::-1]))
                if min(same, back) <= join:
                    far = max(off(P, Q).max(), off(Q, P).max())
                    if far <= join:
                        found.append((max(far, min(same, back)), *p, *q, back < same))
                elif p[0] != q[0] and min(off(P, Q).max(), off(Q, P).max()) <= join:
                    self.part.append((p, q) if long[p] < long[q] else (q, p))
        used, self.J = set(), []
        for _d, a, ea, b, eb, turn in sorted(found, key=lambda x: x[0]):
            if (a, ea) not in used and (b, eb) not in used:
                used |= {(a, ea), (b, eb)}
                self.J.append((a, ea, b, eb, turn))
        self.part = [(p, q) for p, q in self.part if p not in used and not (p[0] in self.fixed and q[0] in self.fixed)]
        self.joined = used

    def _ratios(self):
        """k of every joint, and the places where the joints cannot all be met. Where four surfaces meet in a point, opposite joints have the same k."""
        corner = lambda i, e, end: (i, (int(e[1]), end) if e[0] == "U" else (end, int(e[1])))
        up = {}

        def find(x):
            up.setdefault(x, x)
            while up[x] != x:
                x = up[x]
            return x
        for a, ea, b, eb, turn in self.J:
            for end in (0, 1):
                up[find(corner(a, ea, end))] = find(corner(b, eb, 1 - end if turn else end))
        at = {}                                 # corner of the net -> its joints
        for n, (a, ea, b, eb, turn) in enumerate(self.J):
            for end in (0, 1):
                at.setdefault(find(corner(a, ea, end)), []).append((n, corner(a, ea, end), corner(b, eb, 1 - end if turn else end)))
        link = {n: (n, 1) for n in range(len(self.J))}          # joint -> (its group's joint, the way round)

        def root(n):
            s = 1
            while link[n][0] != n:
                n, q = link[n]
                s *= q
            return n, s
        for js in at.values():
            here = {c for _n, x, y in js for c in (x, y)}
            if len(js) < len(here):             # not closed all round
                continue
            if self.cont and len(js) != 4 and any(c[0] not in self.fixed for c in here):
                i, (cu, cv) = js[0][1]
                p = self.sc.surface_eval(self.surf(i), self._uv(i, [(cu, cv)]))[0][0]
                raise Refused(f"{len(js)} surfaces meet at one point ({{:.4g}}, {{:.4g}}, {{:.4g}}) mm: only four can be joined G1 or G2 all round; G0 works", tuple(p))
            if len(js) != 4:
                continue
            ring, c = [], js[0][1]              # round the point: joint, the way it is passed, the next surface's corner
            left = list(js)
            while left:
                x = next((q for q in left if c in q[1:]), None)
                if x is None:
                    break
                left.remove(x)
                s = 1 if x[1] == c else -1
                c = x[2] if s == 1 else x[1]
                ring.append((x[0], s))
            if len(ring) == 4:
                for (n, s), (m, r) in ((ring[0], ring[2]), (ring[1], ring[3])):       # passed the other way on the far side
                    (gn, sn), (gm, sm) = root(n), root(m)
                    if gn != gm:
                        link[gn] = (gm, -s * r * sn * sm)
        groups, given = {}, {}
        for n, (a, ea, b, eb, _t) in enumerate(self.J):
            g, s = root(n)
            both = a in self.fixed and b in self.fixed
            v = s * float(np.log(self._speed(b, eb) / self._speed(a, ea)))
            (given if both else groups).setdefault(g, []).append(v)
        self.ratio, self.groups = [], {}        # groups: the joints whose k may change together [(joint, way round)]
        for n in range(len(self.J)):
            g, s = root(n)
            self.ratio.append(float(np.exp(s * np.median(given.get(g) or groups[g]))))
            if g not in given:
                self.groups.setdefault(g, []).append((n, s))

    def _speed(self, i, e):
        """The length of the derivative into the surface that an even net has there (a surface that stays: the one it has)."""
        if i not in self.fixed:
            return self.width(i, e)
        return float(np.median(np.linalg.norm(self._given(i, e, np.linspace(0.05, 0.95, 9))[1], axis=1)))

    def _given(self, i, e, t):
        """Place, first and second derivative into a surface along its edge (for t 0..1)."""
        S, out = self.surf(i), []
        a = 0 if e[0] == "U" else 1
        w = (S[2 + a][-S[a] - 1] - S[2 + a][S[a]]) * (1 if e[1] == "0" else -1)
        for u, v in self._uv(i, self.on_edge(e, t)):
            D = self.sc.surface_derivs(S, u, v, 2)
            out.append([D[0][0], np.array(D[1][0] if a == 0 else D[0][1]) * w, np.array(D[2][0] if a == 0 else D[0][2]) * w * w])
        return np.array(out, float).transpose(1, 0, 2)

    def _rows(self, i, e, t):
        """The same as rows over all unknowns: (3, places, Z)."""
        S, (ku, kv) = self.S[i], self.k[i]
        nu, nv = S[4], S[5]
        along, dl, cross, dc = (kv, S[1], ku, S[0]) if e[0] == "U" else (ku, S[0], kv, S[1])
        B, D = _basis(along, dl, t), _ends(cross, dc)[int(e[1])]
        R = np.zeros((3, len(t), self.Z))
        for q in range(3):
            M = np.einsum("a,tb->tab", D[q], B) if e[0] == "U" else np.einsum("ta,b->tab", B, D[q])
            R[q][:, self.off[i]:self.off[i] + nu * nv] = M.reshape(len(t), nu * nv)
        return R

    def _conditions(self, keep_edges, X):
        """Per order (position, tangent, curvature): (rows, right side)."""
        out = [([], []) for _ in range(3)]
        for (a, ea, b, eb, turn), k in zip(self.J, self.ratio):
            if a in self.fixed and b in self.fixed:
                continue
            spaces = []
            for i, e, tu in ((a, ea, False), (b, eb, turn)):
                x, d = (self.k[i][1], self.S[i][1]) if e[0] == "U" else (self.k[i][0], self.S[i][0])
                spaces.append((1.0 - x[::-1] if tu else x, d))
            t = _sites(spaces)
            for q, f in enumerate((1.0, -k, k * k)[:self.cont + 1]):
                R, h = np.zeros((len(t), self.Z)), np.zeros((len(t), 3))
                for i, e, s, g in ((a, ea, t, f), (b, eb, 1.0 - t if turn else t, -1.0)):
                    if i in self.fixed:
                        h -= g * self._given(i, e, s)[q]
                    else:
                        R += g * self._rows(i, e, s)[q]
                m = np.abs(R).max()
                if m == 0.0:                    # (no curvature in two surfaces of degree 1)
                    continue
                out[q][0].append(R / m)
                out[q][1].append(h / m)
        if keep_edges:
            for i in self.free:
                nu, nv = self.S[i][4:6]
                ix = np.arange(nu * nv).reshape(nu, nv) + self.off[i]
                hold = {int(c) for e, row in zip(EDGES, (ix[0], ix[-1], ix[:, 0], ix[:, -1])) if (i, e) not in self.joined for c in row}
                if hold:
                    hold = sorted(hold)
                    out[0][0].append(np.eye(self.Z)[hold])
                    out[0][1].append(X[hold])
        return [(np.vstack(R), np.vstack(h)) for R, h in out if R]

    @staticmethod
    def _solve_conditions(levels, X):
        """(x0, N): every x0 + N y meets the conditions; what cannot be met is met as nearly as can be, position before tangent before curvature."""
        x0, N = X.copy(), np.eye(len(X))
        for R, h in levels:
            A = R @ N
            u, s, vt = np.linalg.svd(A, full_matrices=True)
            r = int((s > 1e-9 * max(s.max(initial=0.0), 1e-300)).sum()) if len(s) and s.max() > 1e-12 else 0
            x0 = x0 + N @ (vt[:r].T @ ((u[:, :r].T @ (h - R @ x0)) / s[:r, None]))
            N = N @ vt[r:].T
        return x0, N

    # ----------------------------------------------------------------- the scan
    def _share(self, P, direction, proximity, whose=None):
        """For every free surface: (points that belong to it, their places 0..1)."""
        if whose is None and self.scan is not None and self.rms:        # a scan that lies mostly over one surface is that surface's own
            whose = self._own_scans(P, self.whose)
        near, uv = np.full(len(P), np.inf), np.zeros((len(P), 2))
        who = np.full(len(P), -1)
        for i in range(len(self.S)) if whose is None else self.free:
            S = self.surf(i)
            if whose is not None:               # (settled which point belongs to which surface: only its place is looked up)
                m = np.nonzero(whose == i)[0]
                c = np.full((len(P), 3), np.inf)
                c[m] = np.asarray(dense.closest(S, P[m]), float).reshape(-1, 3)
            else:
                c = np.asarray(dense.closest(S, P), float)
            lo, wide = np.array([S[2][S[0]], S[3][S[1]]]), np.array([S[2][-S[0] - 1] - S[2][S[0]], S[3][-S[1] - 1] - S[3][S[1]]])
            better = c[:, 2] < near
            near[better], uv[better], who[better] = c[better, 2], ((c[:, :2] - lo) / wide)[better], i
        out, self.whose = {}, np.full(len(P), -1) if whose is None else whose
        for i in self.free:
            on = who == i
            for e, a, v in (("U0", 0, 0.0), ("U1", 0, 1.0), ("V0", 1, 0.0), ("V1", 1, 1.0)):
                if (i, e) not in self.joined:   # beside the net: not over any of its surfaces
                    on &= np.abs(uv[:, a] - v) > 1e-6
            if proximity > 0.0:
                on &= near <= proximity
            if whose is None:
                self.whose[on] = i
            if direction is not None and on.any():                      # along the direction instead of the nearest place
                S = self.surf(i)
                hit = self.sc.surface_ray_many(S, [tuple(map(float, q)) for q in P[on]], tuple(map(float, direction)), self._uv(i, np.clip(uv[on], 0, 1)))
                ok = np.array([h is not None for h in hit])
                lo, wide = np.array([S[2][S[0]], S[3][S[1]]]), np.array([S[2][-S[0] - 1] - S[2][S[0]], S[3][-S[1] - 1] - S[3][S[1]]])
                on = np.nonzero(on)[0][ok]
                uv[on] = (np.array([h[:2] for h in hit if h is not None]).reshape(-1, 2) - lo) / wide
            out[i] = (P[on], np.clip(uv[on], 0.0, 1.0))
        return out

    def _own_scans(self, P, whose):
        out = whose.copy()
        for k in np.unique(self.scan):
            m = self.scan == k
            n = np.bincount(whose[m & (whose >= 0)], minlength=1)
            if n.sum() and n.max() > OWN * n.sum():
                out[m] = int(n.argmax())
        for i in self.free:                     # but not where it reaches past the surface's edge
            m = np.nonzero((out == i) & (whose != i))[0]
            if len(m):
                S = self.surf(i)
                c = np.asarray(dense.closest(S, P[m]), float).reshape(-1, 3)
                lo, wide = np.array([S[2][S[0]], S[3][S[1]]]), np.array([S[2][-S[0] - 1] - S[2][S[0]], S[3][-S[1] - 1] - S[3][S[1]]])
                st = np.clip((c[:, :2] - lo) / wide, 0.0, 1.0)
                Q, N = self._frame(i, st)
                w = P[m] - Q
                beside = np.linalg.norm(w - (w * N).sum(1)[:, None] * N, axis=1)
                edge = np.minimum(np.abs(st), np.abs(1.0 - st)).min(1) < 1e-6
                past = edge & (beside > PAST * min(self.width(i, "U0"), self.width(i, "V0")))
                out[m[past]] = whose[m[past]]
        return out

    def _frame(self, i, st):
        """(points, unit normals) at places 0..1."""
        P, N = self.sc.surface_eval(self.surf(i), self._uv(i, st))
        N = np.array(N, float)
        ln = np.linalg.norm(N, axis=1)
        good = ln > 1e-12
        N[~good] = N[good].mean(0) if good.any() else (0, 0, 1)
        return np.array(P, float), N / np.linalg.norm(N, axis=1)[:, None]

    def fit(self, P, smoother=1.0, keep_edges=False, direction=None, proximity=0.0, scan=None):
        """Solve. Returns {number of a free surface: (points used, rms, largest distance)}."""
        if not self.free:
            raise Refused("every surface stays as it is")
        P = np.asarray(P, float)
        self.smoother, self.direction, self.proximity, self.whose, self.level, self.rms, self.scan, self.miss = smoother, direction, proximity, None, {}, {}, scan, None
        self.start = {i: {e: self.edge(i, e, np.linspace(0, 1, 17)) for e in EDGES} for i in self.free}
        origin = self.X.copy()

        def held():
            levels = self._conditions(keep_edges, origin)
            x0, N = self._solve_conditions(levels, origin) if levels else (origin.copy(), np.eye(self.Z))
            if N.shape[1] == 0:
                raise Refused("the joints and the edges that stay leave nothing to move")
            return x0, N
        self.held, last = held(), None
        for turn in range(ROUNDS):
            moved, _cost = self._round(P, turn)
            if turn == SETTLE and self.cont and self.groups and len(self.J) <= MOST_JOINTS and self.Z <= MOST_CVS:
                self._tune(P, held)
                last = None
                continue
            if turn > SETTLE and (moved < 1e-6 * self.size or last is not None and moved > 0.9 * last and moved < 1e-5 * self.size):
                break
            last = moved
        self.rounds, self.moved = turn + 1, moved
        out, self.scan = {}, None               # (measured: every point to the surface it lies over)
        for i, (V, _st) in self._share(P, direction, proximity).items():
            d = np.asarray(dense.closest(self.surf(i), V), float)[:, 2] if len(V) else np.zeros(1)
            out[i] = (len(V), float(np.sqrt((d * d).mean())), float(d.max()))
        return out

    def _tune(self, P, held):
        """Other k of the joints, where all surfaces come nearer to the scan with them: how far a row reaches into its surface decides how much a
        narrow surface between two others has to give up."""
        whose = self.whose
        some = np.sort(np.concatenate([np.nonzero(whose == i)[0][::max(1, int((whose == i).sum()) // 500)] for i in self.free]))
        Q, self.whose = P[some], whose[some]

        def settled():                          # (a round's sum is the one before its step)
            return [self._round(Q, SETTLE + 1, True)[1] for _ in range(TRIAL + 1)][-1]
        best = settled()
        way = {g: 1 for g in self.groups}
        for _ in range(TRIES):
            better = False
            for g, joints in self.groups.items():
                for f in (STEP ** way[g], STEP ** -way[g]):
                    keep = self.X.copy(), list(self.ratio), self.held
                    for m, s in joints:
                        self.ratio[m] *= f ** s
                    self.held = held()
                    cost = settled()
                    if cost < 0.998 * best:
                        best, better = cost, True
                        way[g] = 1 if f < 1 else -1
                        break
                    self.X, self.ratio, self.held = keep
            if not better:
                break
        self.whose = whose

    def _round(self, P, turn, trial=False):
        """One least-squares step: (how far a CV moved, the sum of squares before it). trial: the surfaces' weights stay as they are."""
        parts, rms, owner = self._share(P, self.direction, self.proximity, self.whose if turn > SETTLE else None), {}, self.whose
        x0, N = self.held
        M, R, cost = np.zeros((3, 3, self.Z, self.Z)), np.zeros((3, self.Z)), 0.0

        def add(i, B, T, Nn, w_off, w_on):
            """w_off (n . (B x - T))^2 + w_on |the rest|^2"""
            s = slice(self.off[i], self.off[i] + B.shape[1])
            w_off, w_on = np.broadcast_to(w_off, len(B)), np.broadcast_to(w_on, len(B))
            for a in range(3):
                for b in range(a, 3):
                    w = (w_off - w_on) * Nn[:, a] * Nn[:, b] + (w_on if a == b else 0.0)
                    M[a, b, s, s] += dense.tdot(B, B * w[:, None])
                    R[a, s] += B.T @ (w * T[:, b])
                    if a != b:
                        R[b, s] += B.T @ (w * T[:, a])
            E = B @ self.X[s] - T
            off = (E * Nn).sum(1)
            return float((w_off * off * off).sum() + (w_on * ((E * E).sum(1) - off * off)).sum())
        seen = {}
        for i in self.free:
            V, st = parts[i]
            if len(V) < 6:
                raise Refused(f"too few scan points over {self.names[i]}")
            Q, nn = self._frame(i, st)
            h = np.abs(((V - Q) * nn).sum(1))
            H, _x, _y = np.histogram2d(st[:, 0], st[:, 1], bins=(12, 12), range=((0, 1), (0, 1)))      # dense places of the scan count no more than others
            w = 1.0 / H[tuple(np.minimum((st * 12).astype(int), 11).T)]
            if turn > 2:                        # single points far off
                w = w / np.sqrt(1.0 + (h / max(ROBUST * float(np.median(h)), 1e-9 * self.size)) ** 2)
            w /= w.sum()
            rms[i] = float(np.sqrt((w * h * h).sum()))
            seen[i] = Q, nn, w
        if not trial:                           # how far off the net is now sets the weight of everything else; it changes slowly, else the rounds swing
            now = max(float(np.mean([v * v for v in rms.values()])), (FLOOR * self.size) ** 2)
            self.miss = now if self.miss is None else float(np.sqrt(self.miss * now))
            if turn > 2:                        # a surface that is farther off than the others counts more
                for i in self.free:
                    self.level[i] = float(np.sqrt(self.level.get(i, 1.0) * max(rms[i], FLOOR * self.size) / max(float(np.mean(list(rms.values()))), FLOOR * self.size)))
        miss = self.miss
        for i in self.free:
            (V, st), (Q, nn, w), S, (ku, kv) = parts[i], seen[i], self.S[i], self.k[i]
            nu, nv = S[4], S[5]
            w = w * self.level.get(i, 1.0)
            cost += add(i, dense.tensor(_basis(ku, S[0], st[:, 0]), _basis(kv, S[1], st[:, 1])), V, nn, w, SLIDE * w)
            # evenness of the CV rows
            g = [np.array([k[j + 1:j + d + 1].mean() for j in range(m)]) for k, d, m in ((ku, S[0], nu), (kv, S[1], nv))]
            nc = self._frame(i, np.array([(a, b) for a in g[0] for b in g[1]]))[1].reshape(nu, nv, 3)
            ix = np.arange(nu * nv).reshape(nu, nv)
            rows, nr = [], []
            X = self.X[self.off[i]:self.off[i] + nu * nv]
            for I, C, G in ((ix, nc, g[0]), (ix.T, nc.transpose(1, 0, 2), g[1])):
                leg = max(float(np.linalg.norm(np.diff(X[I], axis=0), axis=2).mean()), 1e-9 * self.size)
                for j in range(1, len(I) - 1):
                    a, b = G[j] - G[j - 1], G[j + 1] - G[j]              # (uneven Greville places: legs in their shares)
                    for x in range(I.shape[1]):
                        r = np.zeros(nu * nv)
                        r[I[j - 1, x]], r[I[j, x]], r[I[j + 1, x]] = 2 * b / (a + b) / leg, -2.0 / leg, 2 * a / (a + b) / leg
                        rows.append(r)
                        nr.append(C[j, x])
            if rows:
                B = np.array(rows)
                cost += CALM * add(i, B, np.zeros((len(B), 3)), np.array(nr), self.smoother * miss * FAIR / len(B), self.smoother * miss * EVEN / len(B))
            t = np.linspace(0, 1, 17)
            for e in EDGES:
                st_ = self.on_edge(e, t)
                B = dense.tensor(_basis(ku, S[0], st_[:, 0]), _basis(kv, S[1], st_[:, 1]))
                cost += add(i, B, self.start[i][e], self._frame(i, st_)[1], 0.0, (SEAM if (i, e) in self.joined else OUTLINE) / len(t))
        for a, b in ((1, 0), (2, 0), (2, 1)):
            M[a, b] = M[b, a]
        new = self._least(M, R, x0, N)
        moved = float(np.linalg.norm(new - self.X, axis=1).max())
        self.X = new
        if trial:
            self.whose = owner
        else:
            self.rms = rms
        return moved, cost

    def _least(self, M, R, x0, N):
        """The CVs of the least-squares system under x0 + N y."""
        n = N.shape[1]
        A, r = np.zeros((3 * n, 3 * n)), np.zeros(3 * n)
        for a in range(3):
            r[a * n:(a + 1) * n] = N.T @ (R[a] - sum(M[a, b] @ x0[:, b] for b in range(3)))
            for b in range(a, 3):
                A[a * n:(a + 1) * n, b * n:(b + 1) * n] = N.T @ M[a, b] @ N
                A[b * n:(b + 1) * n, a * n:(a + 1) * n] = A[a * n:(a + 1) * n, b * n:(b + 1) * n].T
        A[np.diag_indices(3 * n)] += 1e-12 * np.trace(A) / (3 * n)
        return x0 + N @ np.linalg.solve(A, r).reshape(3, n).T

    # ----------------------------------------------------------------- how it came out
    def measure(self, n=33):
        """Per joint with a surface that moved: (a, edge, b, edge, step, angle in degrees, curvature difference: share of the larger one, at least
        of 1 / (10 x the net's size)), the largest along it."""
        out, t = [], np.linspace(0, 1, n)
        for a, ea, b, eb, turn in self.J:
            if a in self.fixed and b in self.fixed:
                continue
            A, B = self._across(a, ea, t), self._across(b, eb, 1.0 - t if turn else t)
            sg = np.sign((A[1] * B[1]).sum(1))
            step = float(np.linalg.norm(A[0] - B[0], axis=1).max())
            ang = float(np.degrees(np.arctan2(np.linalg.norm(np.cross(A[1], B[1]), axis=1), np.abs((A[1] * B[1]).sum(1)))).max())
            ka, kb = A[2], B[2] * sg
            cur = float((np.abs(ka - kb) / np.maximum(np.maximum(np.abs(ka), np.abs(kb)), 0.1 / self.size)).max())
            out.append((a, ea, b, eb, step, ang, cur))
        return out

    def _across(self, i, e, t):
        """(points, normals, normal curvature square to the edge) along an edge."""
        S, P, N, K = self.surf(i), [], [], []
        for u, v in self._uv(i, self.on_edge(e, t)):
            D = self.sc.surface_derivs(S, u, v, 2)
            du, dv = np.array(D[1][0]), np.array(D[0][1])
            c = np.cross(du, dv)
            ln = np.linalg.norm(c)
            if ln < 1e-14 * self.size ** 2:
                P.append(D[0][0]); N.append((0, 0, 0)); K.append(0.0)
                continue
            c /= ln
            w = np.cross(c, dv if e[0] == "U" else du)
            x, y = np.linalg.solve([[du @ du, du @ dv], [du @ dv, dv @ dv]], [w @ du, w @ dv])
            P.append(D[0][0]); N.append(c)
            K.append(float((np.array(D[2][0]) @ c * x * x + 2 * (np.array(D[1][1]) @ c) * x * y + np.array(D[0][2]) @ c * y * y) / (w @ w)))
        return np.array(P, float), np.array(N, float), np.array(K)
