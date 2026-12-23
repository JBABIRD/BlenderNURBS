# SPDX-License-Identifier: GPL-3.0-or-later
"""Panel Gap's options for tooled parts. Surfcore's own, Alias has none of them; with all of them off panelgap.py builds as Alias.

Gap measured at    SMALLEST (Alias): the smallest clearance of the two sections. ENDS: between the ends of the fillets, where the flanges
                   start; with Gap Position Primary Side the primary's end lies on the curve.
Gap measured along SURFACE (Alias): the sections stand square to the curve and to the panel. PULL: width and middle are those seen along the
                   pull vector: every section stands in the plane of the pull vector and the normal of the curve as seen along it, so
                   that with ENDS the fillets end on true parallels of the curve, also round corners.
Draft from pull vector (Parting line flanges): the wall's surface normal keeps the Draft Angle to the pull vector everywhere. The wall
                   contains the fillet's end line E' and is tangent to the fillet there: its normal N has N . pull = sin(draft) and
                   N . E' = 0, and it runs in along its steepest line (a surface of constant slope).
Single Span        every piece is made of patches of one span each way: more patches instead of more spans (OneEach).

Style makes the sections (panel_gap's `both`), OneEach takes the place of chainrun.Piece. Lengths in scene units."""
import math

import numpy as np

from .chainrun import straight_on

LOW, TOP = 5, 7                 # the degrees of a patch along the curve
DRAFT_TOL = 0.02                # degrees: how far a patch's draft may be off
SHORT = 0.03                    # a stretch beyond the picked curve's end gets a patch of its own when it is more than this part of the length
MOST = 64                       # patches of one piece along one curve


def style_of(at="SMALLEST", along="SURFACE", draft=False, single_span=False, pull="Z"):
    """The options as the history keeps them; None when all are Alias'."""
    if at == "SMALLEST" and along == "SURFACE" and not draft and not single_span:
        return None
    return {"at": at, "along": along, "draft": bool(draft), "single": bool(single_span), "pull": pull}


def _unit(v):
    return v / max(math.sqrt(float(v @ v)), 1e-300)


def _cross(a, b):
    """The cross product of two vectors (np.cross takes 20 times as long for one)."""
    ax, ay, az = a.tolist()
    bx, by, bz = b.tolist()
    return np.array((ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx))


class Style:
    """The sections of both sides at a station, for a run of curves (chainrun.Run)."""

    def __init__(self, opts, run, role, sec, d90, lens, gap, center, p_side, down, pulls, geo, mm=1.0):
        self.o, self.run, self.role, self.sec, self.d90, self.lens = opts, run, role, sec, d90, lens
        self.gap, self.center, self.p_side, self.down, self.pulls, self.geo = gap, center, p_side, down, pulls, geo
        self.pull = pulls[opts["pull"]]
        self.along_pull = opts["along"] == "PULL"
        self.alone = self.along_pull or opts["at"] == "ENDS"        # each side finds its place by itself (no clearance between the two)
        self.mm = mm
        self.memo, self.last, self.uv, self.slopes = {}, {}, {}, {}

    # ---- a station

    def drafted(self, side):
        return self.o["draft"] and self.role[side].get("flange_type", "SWEEP") == "PARTING"

    def frame(self, centre, s):
        """(point, direction along, normal, direction across) of a station."""
        P, T, N = centre(s)
        if self.along_pull:
            T = T - self.pull * float(T @ self.pull)
            if np.linalg.norm(T) < 1e-3:
                raise ValueError("the curve runs along the pull vector")
            T = _unit(T)
            d = self.pull * (1.0 if float(_cross(N, T) @ _cross(self.pull, T)) >= 0.0 else -1.0)
            return P, T, N, _unit(_cross(d, T))
        return P, T, N, _unit(_cross(N, T))

    def pierce(self, side, q, d):
        """Where the line through q along d meets the one surface of the run, from where it did last: (point, normal), or None when
        that does not lead there (then it is looked for)."""
        st, sc = self.run.set, self.run.sc
        X = st.X[0]
        at = self.uv.get(side)
        if at is None:
            at = sc.surface_closest(X, tuple(map(float, q)))[:2]
        u, v = at
        self.uv.pop(side, None)
        (a0, a1), (b0, b1) = (X[2][X[0]], X[2][-X[0] - 1]), (X[3][X[1]], X[3][-X[1] - 1])
        for _ in range(12):
            D = sc.surface_derivs(X, float(u), float(v), 1)
            p, su, sv = (np.array(z, dtype=np.float64) for z in (D[0][0], D[1][0], D[0][1]))
            n = _cross(su, sv)
            r = q - p
            k = float(n @ d)
            if abs(k) < 0.02 * float(np.linalg.norm(n)) or k == 0.0:
                return None
            du, dv = float(_cross(r, sv) @ d) / k, float(_cross(su, r) @ d) / k
            if abs(du) > 0.2 * (a1 - a0) or abs(dv) > 0.2 * (b1 - b0):
                return None
            u, v = u + du, v + dv
            if not (a0 <= u <= a1 and b0 <= v <= b1):
                return None
            if abs(du) < 1e-12 * (a1 - a0) and abs(dv) < 1e-12 * (b1 - b0):
                self.uv[side] = (u, v)
                return p + su * du + sv * dv, _unit(n) * st.sign[0]
        return None

    def onto(self, side, q):
        """((u, v, surface), on the panel itself?) of a contact."""
        run, at = self.run, self.uv.get(side)
        if at is not None and run.set.inside(0, *at):           # (carried on past its edges the surface keeps its own (u, v))
            p = np.array(run.sc.surface_eval(run.set.S[0], [at])[0][0])
            if np.linalg.norm(p - q) < 1e-9 * run.length:
                return (*at, 0), True
        key, off = run.onto(q)
        return key, off < 1e-6 * run.length

    def contact(self, fr, x, side=0):
        """The panel's point and normal at the distance x across the curve."""
        P, _T, _N, dv = fr
        q = P + x * dv
        if not self.along_pull:
            for _ in range(6):
                p, n = self.run.foot(q)
                e = x - float((p - P) @ dv)
                if abs(e) < 1e-10 * (1e-9 + self.gap):
                    break
                q = q + e * dv
            return p, n
        if len(self.run.set.S) == 1:
            got = self.pierce(side, q, self.pull)
            if got is not None:
                return got
        d, h = self.pull, 0.0
        for _ in range(30):
            p, n = self.run.foot(q + h * d)
            k = float(d @ n)
            if abs(k) < 0.02:
                raise ValueError("the panel runs along the pull vector")
            e = float((p - q - h * d) @ n) / k
            h += e
            if abs(e) < 1e-11 * self.run.length:
                break
        return q + h * d, n

    def wall_normal(self, side, dv, E, d, phi):
        """The flange's unit normal, into the gap: phi to the plane square to d (the pull vector, into the part), square to the line E."""
        Eh = E - d * float(E @ d)
        L = float(np.linalg.norm(Eh))
        if L < 1e-300:
            raise ValueError("the curve runs along the pull vector")
        b = math.sin(phi) * float(E @ d) / L
        a2 = math.cos(phi) ** 2 - b * b
        if a2 <= 1e-6:
            raise ValueError("no wall with this Draft Angle: the curve climbs too steeply along the pull vector")
        t = Eh / L
        g = _cross(d, t)
        if float(g @ dv) * side > 0.0:
            g = -g
        return math.sqrt(a2) * g + b * t - math.sin(phi) * d

    def section(self, side, fr, q, nq, E):
        """The section that starts at the panel's point q (normal nq): panelgap._Geo."""
        P, T, N, dv = fr
        o = self.role[side]
        w = _cross(nq, T) if self.along_pull else dv - nq * float(dv @ nq)
        w = _unit(w)
        if float(w @ dv) * side > 0.0:
            w = -w                                                  # in the panel, toward the gap
        inward = N * self.down
        if self.along_pull or o.get("kind") == "G1_CIRCULAR" or self.drafted(side):
            ts = T if self.along_pull else _unit(_cross(nq, w))
            e2 = _unit(_cross(w, ts))
            if float(e2 @ inward) < 0.0:
                e2 = -e2
        else:
            ts, e2 = T, inward
        th, wall = math.radians(o.get("sweep", 90.0)), None
        if o.get("flange_type", "SWEEP") == "PARTING":
            v = self.pulls.get(o.get("pull_vector", "Z"), self.pulls["Z"])
            phi = math.radians(o.get("parting_angle", 0.0))
            if self.drafted(side):
                d = v if float(v @ inward) >= 0.0 else -v
                nrm = self.wall_normal(side, dv, T if E is None else E, d, phi)
                into = _unit(_cross(nrm, ts))
                if float(into @ d) < 0.0:
                    into = -into
                th = math.atan2(float(into @ e2), float(into @ w))
                wall = _unit(d - nrm * float(d @ nrm))
            else:
                d0 = v - ts * float(v @ ts)
                if np.linalg.norm(d0) > 1e-9:
                    if float(d0 @ e2) < 0.0:
                        d0 = -d0
                    th = math.atan2(float(d0 @ e2), float(d0 @ w)) - phi
            if not 1e-3 < th < math.pi - 1e-3:
                if wall is not None:
                    raise ValueError("the flange cannot leave the panel with this Draft Angle")
                th = min(max(th, 1e-3), math.pi - 1e-3)
        cvs = np.asarray(self.sec[side].cvs(q, w, e2, th), dtype=np.float64)
        Ls, fl = self.lens[side], None
        if Ls > 0.0:
            wall = math.cos(th) * w + math.sin(th) * e2 if wall is None else wall
            fl = (cvs[-1], cvs[-1] + _unit(wall) * Ls)
        return self.geo(cvs, fl)

    def place(self, side, fr, target, E, corner=False):
        """The side whose measured place across the curve is `target` (corner: the corner of its 90-degree section, Alias'
        primary): (contact, its uv, on the panel?, _Geo)."""
        P, _T, _N, dv = fr

        def measured(g, q):
            if corner:
                return float((q - P) @ dv) - side * self.d90[side]
            if self.o["at"] == "ENDS":
                return float((g.cvs[-1] - P) @ dv)
            X = np.vstack([g.A, g.B[-1:]])                          # the place nearest to the other side
            return side * float((side * ((X - P) @ dv)).min())
        x = target + side * self.d90[side] + self.last.get((side, corner), 0.0)
        x0 = e0 = None
        for _ in range(40):
            q, nq = self.contact(fr, x, side)
            g = self.section(side, fr, q, nq, E)
            e = measured(g, q) - target
            if abs(e) < 1e-9 * self.gap:
                break
            slope = 1.0 if x0 is None or x == x0 else (e - e0) / (x - x0)
            x0, e0 = x, e
            x -= e / (slope if 0.3 < slope < 3.0 else 1.0)
        self.last[side, corner] = x - target - side * self.d90[side]
        return (*self.onto(side, q), g)

    def both(self, centre, s, E):
        """Both sides at arc length s, each placed by itself."""
        fr, p = self.frame(centre, s), self.p_side
        ends = self.o["at"] == "ENDS"
        if self.center:
            at = {p: 0.5 * p * self.gap, -p: -0.5 * p * self.gap}
            return {k: self.place(k, fr, at[k], E.get(k)) for k in (p, -p)}
        one = self.place(p, fr, 0.0, E.get(p), corner=not ends)
        edge = 0.0
        if not ends:
            g = one[2]
            X = np.vstack([g.A, g.B[-1:]])
            edge = p * float((p * ((X - fr[0]) @ fr[3])).min())
        return {p: one, -p: self.place(-p, fr, edge - p * self.gap, E.get(-p))}

    def stations(self, raw):
        """raw(s, E) with the lines the fillets' ends run along (E) worked out: the function of a station."""
        run, L = self.run, self.run.length

        def flat(s):
            m = run.member(min(max(s, 0.0), L))
            key = (m.idx, round(s / L, 14))
            if key not in self.memo:
                self.memo[key] = raw(s, {})
            return self.memo[key]

        drafts = any(self.drafted(k) for k in (1.0, -1.0))

        def station(s):
            if not self.alone and not drafts:                       # Alias' sections
                return flat(s)
            m = run.member(min(max(s, 0.0), L))
            key = (m.idx, round(s / L, 14), "E")
            if key in self.memo:
                return self.memo[key]
            h = 1e-3 * m.len
            first, last = not run.closed and m is run.members[0], not run.closed and m is run.members[-1]
            got = {k: flat(x) for k, x in ((0, s), (1, s + h), (2, s + 2 * h), (-1, s - h), (-2, s - 2 * h))
                   if (first or x >= m.a - 1e-12 * L) and (last or x <= m.b + 1e-12 * L) and (k in (0, 1, -1) or s - h < m.a or s + h > m.b)}
            E, T = {}, self.frame(self.centre, s)[1]
            for side in (1.0, -1.0):
                e = {k: np.vstack([g[side][2].cvs[[0, -1]]] + ([g[side][2].flange[1][None]] if g[side][2].flange is not None else []))
                     for k, g in got.items()}
                if 1 in e and -1 in e:
                    D = (e[1] - e[-1]) / (2 * h)
                elif 1 in e:
                    D = (-3 * e[0] + 4 * e[1] - e[2]) / (2 * h)
                else:
                    D = (3 * e[0] - 4 * e[-1] + e[-2]) / (2 * h)
                if ((D @ T) < 0.02).any():
                    x, y, z = (float(c) * self.mm for c in self.frame(self.centre, s)[0])
                    raise ValueError(f"the curve turns too tightly for this gap and radius near ({x:.4g}, {y:.4g}, {z:.4g}) mm")
                E[side] = D[1]
            self.slopes[key] = E
            self.memo[key] = raw(s, E) if drafts else got[0]
            return self.memo[key]
        self.station = station
        return station

    def slopes_at(self, s):
        """The derivatives of the two fillets' end lines along the curve at a station."""
        self.station(s)
        L = self.run.length
        return self.slopes[self.run.member(min(max(s, 0.0), L)).idx, round(s / L, 14), "E"]


# --------------------------------------------------------------------------- patches of one span

def _bern(n, t):
    t = np.asarray(t, dtype=np.float64)
    return np.stack([math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)], axis=1)


def _angle(a, b):
    """Degrees between the rows of a and b."""
    c = np.linalg.norm(np.cross(a, b), axis=1)
    return np.degrees(np.arctan2(c, (a * b).sum(1)))


class OneEach:
    """The sections along one curve (row(q), q 0 .. 1) as patches of one span each: degree 5 (up to 7 where that saves a patch), exact and
    with the sections' own direction along where two patches meet, so that they are tangent there; divided until within the
    tolerances: at `breaks` first (where the picked curve ends and the gap runs on straight: the curvature jumps), else in the
    middle. As chainrun.Piece; `hard`: breaks at a sharp edge (gapcrease.py). `cuts`: where to divide (a history keeps the number of its patches)."""

    def __init__(self, member, row, length, slope, bands, tol, check=None, cuts=None, breaks=(), hard=()):
        self.member, self.row, self.length, self.bands, self.tol, self.check = member, row, length, bands, tol, check
        self.breaks = [q for q in breaks if SHORT < q < 1.0 - SHORT]
        self.breaks += [q for q in hard if 1e-6 < q < 1.0 - 1e-6]          # (however near the end)
        # where the picked curve ends just before the panel's edge: no patch for the sliver, the sections go on as they come
        self.tail = (max([q for q in breaks if 0.0 < q <= SHORT], default=0.0), min([q for q in breaks if 1.0 - SHORT <= q < 1.0], default=1.0))
        self.slope, self.memo = [None if s is None else s * length for s in slope], {}
        self.samples = [(list(cols), _bern(deg, np.linspace(0.0, 1.0, 9 if deg > 1 else 2))) for cols, deg, _k in bands]
        if cuts is not None:
            b = [0.0, *cuts, 1.0]
            got = [self.one(x, y) for x, y in zip(b, b[1:])]
        else:
            b, got, todo = [0.0], [], [(0.0, 1.0)]
            while todo:
                x, y = todo.pop(0)
                g = self.one(x, y)
                if g[1] > 1.0 and len(got) + len(todo) + 2 <= MOST:
                    m = next((q for q in self.breaks if x + 1e-9 < q < y - 1e-9), 0.5 * (x + y))
                    todo[:0] = [(x, m), (m, y)]
                    continue
                got.append(g)
                b.append(y)
        self.bounds, self.nets = b, [g[0] for g in got]
        self.bad, self.dev = max(g[1] for g in got), max(g[2] for g in got)

    def at(self, q):
        q = round(float(q), 13)
        a, b = self.tail
        if q not in self.memo and not a - 1e-12 <= q <= b + 1e-12:
            x, step = (a, max(a, 0.01)) if q < a else (b, -max(1.0 - b, 0.01))
            u = (q - x) / step                                      # the polynomial through five sections before the end
            self.memo[q] = sum(math.prod((u - m) / (j - m) for m in range(5) if m != j) * self.at(x + j * step) for j in range(5))
        if q not in self.memo:
            self.memo[q] = np.array(self.row(q), dtype=np.float64)
        return self.memo[q]

    def rate(self, q, h, back=False):
        """The rows' change along at q (h: the step). At a break the two sides differ: back, the one before it."""
        if any(abs(q - x) < 1e-9 for x in self.breaks):
            key = ("rates", round(q, 9))
            if key not in self.memo:
                h = 1e-3 * min(q, 1.0 - q)
                A = (3 * self.at(q) - 4 * self.at(q - h) + self.at(q - 2 * h)) / (2 * h)
                B = (-3 * self.at(q) + 4 * self.at(q + h) - self.at(q + 2 * h)) / (2 * h)
                self.memo[key] = straight_on(A, B, self.at(q), self.bands)
            return self.memo[key][0 if back else 1]
        if q <= 0.0 or q >= 1.0:
            e = self.slope[0 if q <= 0.0 else 1]
            if e is not None:
                return e
            k = h if q <= 0.0 else -h
            return (-3 * self.at(q) + 4 * self.at(q + k) - self.at(q + 2 * k)) / (2 * k)
        return (self.at(q + h) - self.at(q - h)) / (2 * h)

    def one(self, a, b):
        """(net, how far it is off as a part of what is allowed, largest distance) of the patch from a to b."""
        n = 25
        t = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, n))
        R = np.array([self.at(a + (b - a) * x) for x in t])
        h = 1e-3 * min(1.0, b - a)
        D0, D1 = self.rate(a, h) * (b - a), self.rate(b, h, True) * (b - a)
        best = None
        for deg in range(LOW, TOP + 1):
            B = _bern(deg, t)
            C = np.zeros((deg + 1, *R.shape[1:]))
            C[0], C[1], C[-2], C[-1] = R[0], R[0] + D0 / deg, R[-1] - D1 / deg, R[-1]
            rest = R - np.einsum("ij,jkl->ikl", B[:, [0, 1, -2, -1]], C[[0, 1, -2, -1]])
            C[2:-2] = np.linalg.lstsq(B[:, 2:-2], rest.reshape(n, -1), rcond=None)[0].reshape(deg - 3, *R.shape[1:])
            F = np.einsum("ij,jkl->ikl", B, C)
            far = max(float(np.linalg.norm(np.einsum("vj,ijk->ivk", N, (F - R)[:, cols]), axis=2).max()) for cols, N in self.samples)
            bad = far / self.tol
            if self.check is not None and bad <= 1.0:
                bad = max(bad, self.check(F, np.einsum("ij,jkl->ikl", _bern(deg - 1, t), deg * np.diff(C, axis=0))))
            if best is None or bad < best[1]:
                best = (C, bad, far)
            if bad <= 1.0:
                break
        return best

    def surfaces(self, cols, deg):
        """The patches across the columns: U along the curve, one span each way."""
        kv = lambda d: [0.0] * (d + 1) + [1.0] * (d + 1)
        out = []
        for C in self.nets:
            P = C[:, list(cols)]
            out.append((len(P) - 1, deg, kv(len(P) - 1), kv(deg), P.shape[0], P.shape[1], [tuple(map(float, q)) for q in P.reshape(-1, 3)], None))
        return out


def checker(style, side, run, member, ang):
    """The patches' angles as a part of what is allowed: fillet to panel, fillet to flange (ang, degrees) and the wall's draft."""
    d = None
    if style.drafted(side):
        o = style.role[side]
        d, phi = style.pulls[o.get("pull_vector", "Z")], abs(o.get("parting_angle", 0.0))

    def check(F, D):
        run.only = member
        N = np.array([run.foot(p)[1] for p in F[:, 0]])
        run.only = None
        a = _angle(np.cross(D[:, 0], F[:, 1] - F[:, 0]), N)
        bad = float(np.minimum(a, 180.0 - a).max()) / ang
        if F.shape[1] > 6:
            W = [np.cross(D[:, c], F[:, 6] - F[:, 5]) for c in (5, 6)]
            bad = max(bad, float(_angle(np.cross(D[:, 5], F[:, 5] - F[:, 4]), W[0]).max()) / ang)
            if d is not None:
                for w in W:
                    lean = np.degrees(np.arcsin(np.clip(np.abs(w @ d) / np.linalg.norm(w, axis=1), 0.0, 1.0)))
                    bad = max(bad, float(np.abs(lean - phi).max()) / DRAFT_TOL)
        return bad
    return check
