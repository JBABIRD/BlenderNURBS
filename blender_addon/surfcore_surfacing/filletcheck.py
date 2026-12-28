# SPDX-License-Identifier: GPL-3.0-or-later
"""Does a fillet meet its surfaces? Its long edges measured against the inputs, and the joints between its own surfaces.

`measure` works on world surfaces (the tuples of surfedit.sworld) and knows no Blender objects. `check` takes the objects of a
fillet, writes the numbers on them (key `sc_fillet_check`) and returns the text of the warning, "" within the scene's tolerances;
`numbers` is how a script reads them. Surfcore's own check: Alias has its Continuity Locators for this."""
import json
import math
import time
import zlib

import bpy
import numpy as np

KEY = "sc_fillet_check"
MARGIN = 1.05               # a warning from this much over the tolerance on: the tools fit to the tolerance itself
SEAM = 2.0                  # where a fillet that runs round meets itself: its two ends are fitted by themselves, each within the tolerance
_KINDS = ("gap", "angle", "joint_gap", "joint_angle", "seam_gap", "seam_angle")
_EDGES = ("U0", "U1", "V0", "V1")


# ------------------------------------------------------------------------------------------------ measuring

class _Inputs:
    """The input surfaces: which of them lie nearest to a point, on or a little beyond their borders."""
    def __init__(self, sc, surfs, near, width, reach):
        self.sc, self.surfs, self.near, self.width, self.reach = sc, surfs, near, width, reach
        P = [np.asarray(s[6], dtype=np.float64) for s in surfs]
        self.lo, self.hi = np.array([p.min(axis=0) for p in P]), np.array([p.max(axis=0) for p in P])
        self.longer = {}
        self.ends_short = set()                                      # the inputs that cannot be carried on evenly (a side closed to a point)
        self.seen = set()                                            # the inputs a fillet's edge lies on
        self.lines = {}

    def _creases(self, i, S):
        """Input i's seam (where it closes on itself) and the knot lines it may have a crease on: [(0 for u / 1 for v, parameter)]."""
        if i not in self.lines:
            from .surfedit import closed_directions
            out = []
            for c, closed in enumerate(closed_directions(self.sc, S)):
                p, K = S[c], S[2 + c]
                lo, hi = K[p], K[-p - 1]
                out += [(c, k) for k in sorted(set(K)) if lo < k < hi and list(K).count(k) >= p] + [(c, k) for k in (lo, hi) if closed]
            self.lines[i] = out
        return self.lines[i]

    def beside(self, i, S, u, v):
        """The normals on both sides of the seam or crease of input i that (u, v) lies on (within `near`); [] elsewhere. There the
        nearest point may be the one across the line, with that side's normal."""
        out, foot = [], None
        for c, k in self._creases(i, S):
            lo, hi = S[2 + c][S[c]], S[2 + c][-S[c] - 1]
            w = (u, v)[c]
            if min(abs(w - k), hi - lo - abs(w - k) if k in (lo, hi) else math.inf) > 0.05 * (hi - lo):
                continue
            at = lambda x: (x, v) if c == 0 else (u, x)
            if foot is None:
                foot = np.asarray(self.sc.surface_eval(S, [(u, v)])[0][0])
            if np.linalg.norm(np.asarray(self.sc.surface_eval(S, [at(k)])[0][0]) - foot) > self.near:
                continue
            e = 1e-6 * (hi - lo)
            out += [np.asarray(n) for n in self.sc.surface_eval(S, [at(lo + e if k == hi else k + e), at(hi - e if k == lo else k - e)])[1]]
        return out

    def _extended(self, i, by):
        """Input i carried on beyond its open borders by at least `by`, as the fillet's core does: a fillet's end may lie there
        (Flow Control Extend)."""
        if i not in self.longer or self.longer[i][1] < by:
            from .surfedit import closed_directions
            S = self.surfs[i]
            closed = closed_directions(self.sc, S)
            for e in _EDGES:
                if not closed[e[0] == "V"]:
                    try:
                        size = max(self.width, 2.0 * by)
                        E = self.sc.surface_extend(S, e, size, True)
                        if E != self.sc.surface_extend(S, e, size):
                            self.ends_short.add(i)
                        S = E
                    except ValueError:
                        pass
            self.longer[i] = S, max(self.width, 2.0 * by)
        return self.longer[i][0]

    @staticmethod
    def _on_border(_d, S, u, v, _i=None):
        return u in (S[2][0], S[2][-1]) or v in (S[3][0], S[3][-1])

    def at(self, p, side):
        """[(gap, unit normal (0 past the border of one in `ends_short`), input, (its surface, u, v))] of the inputs in `side` as near to p as the nearest one (within `near`),
        nearest first. Several where they meet: which of them the closest point belongs to is chance there."""
        q = tuple(map(float, p))
        box = np.linalg.norm(np.maximum(0.0, np.maximum(self.lo[side] - p, p - self.hi[side])), axis=1)     # (a surface lies within its CVs)
        best, found = math.inf, []
        for k in np.argsort(box):
            if box[k] > best + self.near:
                break
            S = self.surfs[side[k]]
            u, v, d = self.sc.surface_closest(S, q)
            found.append((d, S, u, v, side[k]))
            best = min(best, d)
        if 0.1 * self.near < best < self.reach and self._on_border(*min(found, key=lambda f: f[0])):
            # beyond the inputs' ends (over the middle of one it is off that one, whatever another's extension does there)
            for k in np.flatnonzero(box < self.reach):
                S = self.surfs[side[k]]
                u, v, d = self.sc.surface_closest(S, q)
                if d < self.reach and self._on_border(d, S, u, v):
                    i = side[k]
                    E = self._extended(i, d)
                    u, v, d = self.sc.surface_closest(E, q)
                    if i in self.ends_short or d > self.near and self._on_border(d, E, u, v):
                        d, u = 0.0, None                             # (past a tip or the rim beside it: no surface there to compare with)
                    found.append((d, E, u, v, i))
                    best = min(best, d)
        found = sorted((f for f in found if f[0] <= best + self.near), key=lambda f: f[0])
        self.seen.update(f[4] for f in found)
        return [(d, np.zeros(3), i, (S, S[2][0], v)) if u is None else (d, np.asarray(self.sc.surface_eval(S, [(u, v)])[1][0]), i, (S, u, v)) for d, S, u, v, i in found]


def _angle(a, b):
    """Degrees between two unit normals whose sense does not matter; 0 where there is none (a point)."""
    if not (np.any(a) and np.any(b)):
        return 0.0
    return math.degrees(math.atan2(float(np.linalg.norm(np.cross(a, b))), abs(float(a @ b))))


def _domain(S):
    return S[2][S[0]], S[2][-S[0] - 1], S[3][S[1]], S[3][-S[1] - 1]


def _edge_uv(S, edge, t):
    """(u, v) at t (0 .. 1) on an edge."""
    u0, u1, v0, v1 = _domain(S)
    if edge[0] == "V":
        return float(u0 + (u1 - u0) * t), float(v0 if edge == "V0" else v1)
    return float(u0 if edge == "U0" else u1), float(v0 + (v1 - v0) * t)


def _row(S, edge):
    """The edge V0 / V1 of a surface as a curve."""
    at = slice(0 if edge == "V0" else S[5] - 1, None, S[5])
    return S[0], list(S[2]), [tuple(p) for p in S[6][at]], list(S[7][at]) if S[7] else S[7]


def _joints(ends):
    """The pairs of edges [(piece, edge, points, reach)] that belong together: each the other's nearest by its corners and middle,
    within the smaller reach."""
    n, d = len(ends), {}
    for a in range(n):
        for b in range(a + 1, n):
            P, Q = ends[a][2], ends[b][2]
            same = np.linalg.norm(P[0] - Q[0]) + np.linalg.norm(P[-1] - Q[-1])
            turned = np.linalg.norm(P[0] - Q[-1]) + np.linalg.norm(P[-1] - Q[0])
            d[a, b] = d[b, a] = min(same, turned) + np.linalg.norm(P[len(P) // 2] - Q[len(Q) // 2])
    out = []
    for a in range(n):
        near = [(d[a, b], b) for b in range(n) if (a, b) in d]
        if not near:
            continue
        g, b = min(near)
        size = min(ends[a][3], ends[b][3])
        if a < b and min((d[b, c], c) for c in range(n) if (b, c) in d)[1] == a and g < size:
            out.append((ends[a], ends[b]))
    return out


def measure(pieces, inputs, joints=True, sides=None, tangent=True, near=1e-5, limit=0.1, sc=None, part=None):
    """How far the fillet surfaces `pieces` (U along, V across) are from the surfaces `inputs` along both long edges, and from each
    other where they meet. World surfaces (surfedit.sworld), lengths in scene units, angles in degrees:
    {"gap", "gap_at", "gap_piece", "angle", "angle_at", "angle_piece"}, the same with "joint_" where two pieces meet (the piece is the
    pair (i, j) then) and with "seam_" where a piece that runs round meets itself; None where nothing was measured.
    sides: (indices of the inputs along V0, along V1), None for an edge that touches no input; without it every input for both.
    tangent False: position only (a chamfer promises no more). near, limit: the tolerances looked for (position, angle); they set
    where it is measured more closely, and how close to each other two inputs count as meeting.
    An edge is compared with the nearest input and the tangent plane there. Beyond the inputs' borders their natural extension counts
    (a fillet's end with Flow Control Extend).
    Where two inputs meet in a crease the fillet's surfaces may meet in one as well: only what is over it is "joint_angle".
    At a seam or crease of an input the fillet is compared just before and after it, each with the input's own side there.
    "touched": the inputs the edges lie on. "ends": the pieces' ends that meet no other piece, [(piece, "U0" / "U1")].
    part: a number for each piece; pieces of different parts meet in a wanted edge (Panel Gap, gapcrease.py): no angle there.
    The inputs' trims are not looked at."""
    if sc is None:
        from . import sc
    every = list(range(len(inputs)))
    sides = [every if s is None and sides is None else s for s in (sides or (None, None))]
    out = {}
    for k in _KINDS:
        out.update({k: 0.0, k + "_at": None, k + "_piece": None})
    out.update(touched=[], ends=[])

    def keep(what, value, p, who):
        if out[what + "_at"] is None or value > out[what]:
            out[what], out[what + "_at"], out[what + "_piece"] = float(value), tuple(map(float, p)), who
    if not pieces or not inputs:
        return out
    shape = []                                                       # of each piece: its edges' points, length and width
    for S in pieces:
        e = {x: np.asarray(sc.surface_eval(S, [_edge_uv(S, x, t) for t in np.linspace(0.0, 1.0, 9)])[0]) for x in _EDGES}
        along = {x: float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) for x, P in e.items()}
        shape.append((e, max(along["V0"], along["V1"]), max(along["U0"], along["U1"])))
    width = max(w for _e, _l, w in shape)
    from .pointedge import Beside, tips_of
    if any(tips_of(S) for S in inputs):                              # (in such a point the normal is that of the line the fillet's edge comes in by)
        sc = Beside(sc, *(_row(S, x) for S in pieces for x in ("V0", "V1")), near=max(near, 1e-3 * width))
    ins = _Inputs(sc, inputs, near, width, max(width, sum(ln for _e, ln, _w in shape)))       # (no end is longer than the fillet)
    inner = set()                                                    # long edges that lie on another piece's (Bezier surfaces across)
    if joints:
        ends = [(i, x, e[x], 0.5 * min(ln, w)) for i, (e, ln, w) in enumerate(shape) for x in ("U0", "U1")]
        pairs = _joints(ends)
        met = {(e[0], e[1]) for a, b in pairs if min(np.linalg.norm(a[2][0] - b[2][q]) + np.linalg.norm(a[2][-1] - b[2][-1 - q]) for q in (0, -1))
               < 0.1 * width for e in (a, b)}
        out["ends"] = [(i, x) for i, x, _P, _r in ends if (i, x) not in met]
        if len(pieces) > 1:
            lines = [(i, x, e[x], 0.02 * w) for i, (e, _l, w) in enumerate(shape) for x in ("V0", "V1")]
            longs = [p for p in _joints(lines) if p[0][0] != p[1][0]]
            inner = {(i, x) for p in longs for i, x, _P, _s in p}
            pairs += longs
        for a, b in pairs:
            _joint(sc, pieces, ins, sides, a, b, tangent and (part is None or part[a[0]] == part[b[0]]), lambda what, v, p, ij=(a[0], b[0]): keep(
                *(("seam_" + what, v, p, ij[0]) if ij[0] == ij[1] else ("joint_" + what, v, p, ij))))
    for i, S in enumerate(pieces):
        for x, side in zip(("V0", "V1"), sides):
            if not side or (i, x) in inner:
                continue
            _edge(sc, S, x, ins, side, tangent, near, limit, lambda what, v, p, i=i: keep(what, v, p, i), shape[i])
    out["touched"] = sorted(ins.seen)
    return out


def _edge(sc, S, x, ins, side, tangent, near, limit, keep, shape):
    """One long edge against its inputs: three points per span, and closer ones round the largest values."""
    e, length, width = shape
    u0, u1 = _domain(S)[:2]
    knots = [(k - u0) / (u1 - u0) for k in sorted(set(S[2])) if u0 <= k <= u1]
    knots = [knots[0]] + [b for a, b in zip(knots, knots[1:]) if b - a > 1e-9]
    n = max(3, math.ceil(9 / (len(knots) - 1)))
    ts = [a + (b - a) * k / n for a, b in zip(knots, knots[1:]) for k in range(n)] + [knots[-1]]
    other = "V1" if x == "V0" else "V0"
    got = {}

    def beside(t, by):
        """The angle just before and after the edge's place t (on a seam or crease of an input), the larger one."""
        out = []
        for w in (t - by, t + by):
            if 0.0 <= w <= 1.0:
                (p, _q), (n, _m) = sc.surface_eval(S, [_edge_uv(S, x, w), _edge_uv(S, other, w)])
                # (along the crease: either side's normal)
                out.append(min(_angle(np.asarray(n), m) for h in ins.at(np.asarray(p), side) for m in (ins.beside(h[2], *h[3]) or [h[1]])))
        return max(out)

    def look(new):
        P, N = sc.surface_eval(S, [_edge_uv(S, x, t) for t in new])
        Q = sc.surface_eval(S, [_edge_uv(S, other, t) for t in new])[0] if tangent else P
        for t, p, nr, q in zip(new, P, N, Q):
            p = np.asarray(p)
            hits = ins.at(p, side)
            flat = tangent and np.linalg.norm(p - np.asarray(q)) > 1e-3 * width          # (no section there: no tangent either)
            an = min(_angle(np.asarray(nr), h[1]) for h in hits) if flat else 0.0
            if an > 0.4 * limit and any(ins.beside(h[2], *h[3]) for h in hits):
                an = beside(t, min(0.01, 3.0 * max(near, hits[0][0]) / max(length, 1e-300)))
            got[t] = (hits[0][0], an, p)
    look(ts)
    for step in range(5):
        order, new = sorted(got), set()
        for k, tol in ((0, near), (1, limit)):
            vals = [got[t][k] for t in order]
            top = max(vals)
            if top < 0.4 * tol:
                continue
            for i in sorted(range(len(vals)), key=lambda i: -vals[i])[:1 if top < tol else 3]:
                new |= {0.5 * (order[i] + order[j]) for j in (i - 1, i + 1) if 0 <= j < len(order)}
        new -= set(got)
        if not new:
            break
        look(sorted(new))
    for g, a, p in got.values():
        keep("gap", g, p)
        if tangent:
            keep("angle", a, p)


def _joint(sc, pieces, ins, sides, a, b, tangent, keep):
    """Two edges that meet: the gap from one to the other surface, and the angle there beyond the crease of the inputs."""
    i, x, P, j, y = *a[:3], *b[:2]
    A, B = pieces[i], pieces[j]
    pts, nrm = sc.surface_eval(A, [_edge_uv(A, x, t) for t in np.linspace(0.0, 1.0, 9)])
    allowed = 0.0
    if tangent and x[0] == "U":
        for p, side in ((P[0], sides[0]), (P[-1], sides[1])):
            hits = ins.at(p, side) if side else []                    # (two inputs that meet at an angle, or a ridge inside one)
            N = [h[1] for h in hits] + [m for h in hits for m in ins.beside(h[2], *h[3]) or ()]
            allowed = max([allowed] + [_angle(m, n) for m in N for n in N])
            if any(np.dot(m, n) < 0 for h in hits for b in [ins.beside(h[2], *h[3]) or ()] for m in b for n in b):
                allowed = 90.0                                       # (a ridge that turns by more than a right angle)
    size = max(float(np.linalg.norm(np.ptp(P, axis=0))), 1e-300)
    other = np.asarray(sc.surface_eval(B, [_edge_uv(B, y, t) for t in np.linspace(0.0, 1.0, 9)])[0])
    turned = np.linalg.norm(P[0] - other[0]) + np.linalg.norm(P[-1] - other[-1]) > np.linalg.norm(P[0] - other[-1]) + np.linalg.norm(P[-1] - other[0])
    more = sc.surface_eval(B, [_edge_uv(B, y, t) for t in np.linspace(*((1.0, 0.0) if turned else (0.0, 1.0)), 9)])
    for k, (p, n) in enumerate(zip(pts, nrm)):
        g, m = float(np.linalg.norm(np.subtract(p, more[0][k]))), more[1][k]
        if g > 1e-6 * size:                                          # not the same pace along the edge: the nearest point
            u, v, g = sc.surface_closest(B, tuple(p))
            m = sc.surface_eval(B, [(u, v)])[1][0]
        an = max(0.0, _angle(np.asarray(n), np.asarray(m)) - allowed) if tangent and size > 1e-9 else 0.0
        keep("gap", g, p)
        if tangent:
            keep("angle", an, p)


def fold(S, sc=None):
    """A point where the surface S folds (its normal turns over from one place to the next, however close they are), or None."""
    if sc is None:
        from . import sc
    P = np.asarray(S[6], dtype=np.float64)
    if not np.isfinite(P).all():
        return [0.0, 0.0, 0.0]
    size = float(np.linalg.norm(np.ptp(P, axis=0)))

    def places(kn, d, least):
        ks = sorted({float(x) for x in kn[d:len(kn) - d]})
        n = max(4, math.ceil(least / max(len(ks) - 1, 1)))
        out = [a + (b - a) * i / n for a, b in zip(ks, ks[1:]) for i in range(n)] + [ks[-1]]
        e = 1e-4 * (ks[-1] - ks[0])                                  # (an edge may be a point: just beside it)
        return [out[0] + e] + out[1:-1] + [out[-1] - e]

    def look(us, vs):
        """The pairs of neighbours whose normals are more than a right angle apart."""
        p, n = (np.asarray(x, dtype=np.float64).reshape(len(us), len(vs), 3) for x in sc.surface_eval(S, [(u, v) for u in us for v in vs]))
        out = []
        for (i, j), axis in (((1, 0), 0), ((0, 1), 1)):
            a, b = n[:len(us) - i, :len(vs) - j], n[i:, j:]
            far = np.linalg.norm(p[i:, j:] - p[:len(us) - i, :len(vs) - j], axis=2) > 1e-9 * size
            for k, m in np.argwhere(((a * b).sum(axis=2) < 0.0) & far):
                out.append((axis, us[k], us[k + i], vs[m], vs[m + j], p[k, m]))
        return out
    for axis, u0, u1, v0, v1, _p in look(places(S[2], S[0], 24), places(S[3], S[1], 8))[:24]:
        for _finer in range(3):                                      # (a tight turn comes apart when looked at closely)
            found = [f for f in (look(np.linspace(u0, u1, 9), [v0]) if axis == 0 else look([u0], np.linspace(v0, v1, 9))) if f[0] == axis]
            if not found:
                break
            _a, u0, u1, v0, v1, q = found[0]
        else:
            return [float(x) for x in q]
    return None


def turns_back(S, sc=None):
    """Does the surface S fold, or run back over itself in a tight turn (a normal more than 120 degrees from the one in its middle)? For patches
    that fill a hole; a fillet may turn as far as that."""
    if sc is None:
        from . import sc
    if fold(S, sc):
        return True
    us, vs = (np.linspace(k[d], k[-d - 1], 61) for k, d in ((S[2], S[0]), (S[3], S[1])))
    us, vs = (np.clip(x, x[0] + 1e-3 * (x[-1] - x[0]), x[-1] - 1e-3 * (x[-1] - x[0])) for x in (us, vs))
    N = np.asarray(sc.surface_eval(S, [(float(u), float(v)) for u in us for v in vs])[1], dtype=np.float64)
    return bool((N @ N[len(N) // 2]).min() < -0.5)


# ------------------------------------------------------------------------------------------------ where it is not whole

def _outside(sc, S, loops, u, v, q):
    """How far the point q (at u, v on S) lies outside the trimmed region of S; 0 inside, and without trims."""
    from .importing import _inside
    if not loops or _inside((u, v), loops):
        return 0.0
    best = math.inf
    for lp in loops:
        P = np.asarray(sc.surface_eval(S, [tuple(map(float, x)) for x in lp])[0])
        A, B = P, np.roll(P, -1, axis=0)
        d = B - A
        t = np.clip(np.einsum("ij,ij->i", q - A, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-300), 0.0, 1.0)
        best = min(best, float(np.linalg.norm(A + d * t[:, None] - q, axis=1).min()))
    return best


class _Ball:
    """A ball rolling on two sets of surfaces, also a little beyond their borders (carried on there)."""
    def __init__(self, ins, sides, loops):
        self.ins, self.sides, self.loops, self.r = ins, sides, loops, 0.0

    def foot(self, c, side):
        """(input, contact, unit normal toward c, how far the contact lies outside the input)"""
        ins, sc, q = self.ins, self.ins.sc, tuple(map(float, c))
        i, (u, v, _d) = min(((i, sc.surface_closest(ins.surfs[i], q)) for i in side), key=lambda x: x[1][2])
        S, out = ins.surfs[i], 0.0
        if ins._on_border(0, S, u, v):
            E = ins._extended(i, 2.0 * self.r)
            u, v, _d = sc.surface_closest(E, q)
            p, n = (np.asarray(x[0]) for x in sc.surface_eval(E, [(u, v)]))
            a, b, out = sc.surface_closest(S, tuple(p))
            out = 0.0 if out < 1e-3 * ins.near else out
            out = max(out, _outside(sc, S, self.loops[i], a, b, p)) if out == 0.0 else out
        else:
            p, n = (np.asarray(x[0]) for x in sc.surface_eval(S, [(u, v)]))
            out = _outside(sc, S, self.loops[i], u, v, p)
        return i, p, n if (np.asarray(c) - p) @ n > 0 else -n, out

    def onto(self, q, d):
        """The ball touching both sets with its centre in the plane through q square to d: (centre, both feet), or None."""
        c = q
        for _ in range(12):
            feet = [self.foot(c, s) for s in self.sides]
            M = np.array([feet[0][2], feet[1][2], d])
            if abs(np.linalg.det(M)) < 1e-6:
                return None
            x = np.linalg.solve(M, [feet[0][2] @ feet[0][1] + self.r, feet[1][2] @ feet[1][1] + self.r, d @ q])
            step, c = float(np.linalg.norm(x - c)), x
            if step > self.r:
                return None
            if step < 1e-4 * self.r:
                return c, feet
        return None


def stops(pieces, inputs, sides, loops, ends, near, sc=None):
    """Where a fillet's surfaces stop although the ball could roll on to where they go on (or to their own other end), were the
    inputs a little longer: [(end, end reached, {input: (missing distance, contact)})]. `ends`: as `measure` gives them; loops: each
    input's trims. From every end the ball is rolled on over the inputs carried on; an ordinary end is one where it gets farther than
    its radius beyond one of them. The radius is that at the end; an end it changes toward is not found."""
    if sc is None:
        from . import sc
    out, starts = [], {}
    if not ends or not all(sides):
        return out
    lens = [float(np.linalg.norm(np.diff(np.asarray(sc.surface_eval(S, [_edge_uv(S, "V0", t) for t in np.linspace(0, 1, 9)])[0]), axis=0),
                                 axis=1).sum()) for S in pieces]
    ball = _Ball(_Inputs(sc, inputs, near, 0.0, math.inf), sides, loops)

    def centre(S, t):
        """The ball at t along: touching the first set where the fillet does."""
        (p, q), (n, m) = (np.asarray(x) for x in sc.surface_eval(S, [_edge_uv(S, e, t) for e in ("V0", "V1")]))
        n, m = n if (q - p) @ n > 0 else -n, m if (p - q) @ m > 0 else -m
        r = float(np.linalg.norm(q - p) / max(np.linalg.norm(n - m), 1e-9))
        for _ in range(20):                                          # (the contacts across may lie at another place along)
            k = ball.foot(p + r * n, sides[1])
            g = float((p + r * n - k[1]) @ k[2]) - r                 # its distance from the second set less the radius
            slope = float(n @ k[2]) - 1.0
            if abs(g) < 1e-6 * r or abs(slope) < 1e-6:
                break
            r = max(r - g / slope, 0.1 * r)
        return p + r * n, r
    for i, x in ends:
        S = pieces[i]
        w = float(np.linalg.norm(np.subtract(*sc.surface_eval(S, [_edge_uv(S, e, 0.5) for e in ("V0", "V1")])[0])))
        by = min(0.25, 0.5 * w / max(lens[i], 1e-300))
        t = (by, 1.5 * by) if x == "U0" else (1.0 - by, 1.0 - 1.5 * by)
        ball.r = w
        (c, r), c1 = centre(S, t[0]), centre(S, t[1])[0]
        n = float(np.linalg.norm(c - c1))
        if n > 0.0 and np.isfinite(c).all():
            starts[i, x] = c, (c - c1) / n, r
    edge = [np.asarray(sc.surface_eval(S, [_edge_uv(S, "V0", t) for t in np.linspace(0.0, 1.0, 201)])[0]) for S in pieces] if starts else []

    def covered(p):
        """Whether the contact p on the first set lies on a surface's edge already."""
        for P in edge:
            a, b = P[:-1], np.diff(P, axis=0)
            t = np.clip(np.einsum("ij,ij->i", p - a, b) / np.maximum(np.einsum("ij,ij->i", b, b), 1e-300), 0.0, 1.0)
            if np.linalg.norm(a + b * t[:, None] - p, axis=1).min() < 0.2 * r:
                return True
        return False
    done = set()
    for e, (c, d, r) in starts.items():
        if e in done:
            continue
        ball.r, missing, h = r, {}, 0.5 * r
        total, over = sum(lens), 0.0
        for _step in range(min(400, int(2.0 * total / h) + 4)):
            got = ball.onto(c + h * d, d)
            if got is None or not 0.2 * h < np.linalg.norm(got[0] - c) < 3.0 * h:
                break
            d, c = (got[0] - c) / np.linalg.norm(got[0] - c), got[0]
            for i, p, _n, by in got[1]:
                if by > missing.get(i, (near,))[0]:
                    missing[i] = by, p
            if any(m[0] > r for m in missing.values()):
                break
            # (the other end's ball is started a little inside its surface: met going into it)
            hit = next((f for f, (g, k, q) in starts.items() if f != e and np.linalg.norm(g - c) < h and d @ k < -0.5 and abs(q - r) < 0.05 * r), None)
            if hit:
                if missing or over <= 3.0 * r:                       # (else surfaces carried on over each other, nothing missing)
                    out.append((e, hit, missing))
                done |= {e, hit}
                break
            if over <= 3.0 * r:                                      # (the balls start less than half a width inside)
                over = over + h if covered(got[1][0][1]) else 0.0
    return out


def _whole(r, pieces, inputs, names, sides, loops, near):
    """Notes in the numbers `r` which picked surfaces a Surface Fillet leaves out ("untouched") and where it could go on ("open")."""
    from . import sc
    from .units import mm_per_unit
    mm = mm_per_unit()
    left = [i for i in range(len(inputs)) if i not in r["touched"]]
    if left:                                                         # looked at closely: a short contact between the measured places
        P = [tuple(p) for S in pieces for e in ("V0", "V1") for p in sc.surface_eval(S, [_edge_uv(S, e, t) for t in np.linspace(0.0, 1.0, 201)])[0]]
        left = [i for i in left if min(sc.surface_closest(inputs[i], p)[2] for p in P) > max(5.0 * near, 2.0 * r["gap"])]
    found = stops(pieces, inputs, sides, loops, r["ends"], near)
    most = {}
    for _a, _b, missing in found:
        for i, (by, p) in missing.items():
            if by > most.get(i, (0.0,))[0]:
                most[i] = by, p
    r["untouched"] = [names[i] for i in left]
    r["open"] = {"round": bool(found) and 2 * len(found) == len(r["ends"]), "places": len(found),
                 "short": [[names[i], by * mm, [float(x) for x in p]] for i, (by, p) in sorted(most.items(), key=lambda x: -x[1][0])]}


def missing_text(r):
    """What `_whole` found, in words; "" for a fillet with nothing missing."""
    if r is None:
        return ""
    o, left = r.get("open") or {}, list(r.get("untouched") or ())
    out = []
    if o.get("places"):
        short = ", ".join(f"{n} ends {by:.2g} mm before the ball's contact" for n, by, _p in o["short"])
        out.append(("the fillet does not go all the way round" if o["round"] else "the fillet is interrupted") + (f": {short}" if short else ""))
    if left:
        out.append(f"{', '.join(left)} {'is' if len(left) == 1 else 'are'} not touched by the fillet")
    return "; ".join(out)


# ------------------------------------------------------------------------------------------------ a fillet's objects

def position(scene):
    """The scene's position tolerance (scene units)."""
    return max(float(scene.surfcore_tol_position), 1e-12)


_TOOLS = ("FILLET", "FILLETSET", "SYMFILLET", "SYMFILLETLINE", "FILLETFLANGE", "BRIDGEFILLET", "PANELGAP", "TFLANGE")


def _family(ob, mine=()):
    """The fillet `ob` is a surface of: (its objects, the input objects' names, sides for `measure`, tangent), None for others.
    mine: names to take first (a fillet built twice, or duplicated: both have the same history)."""
    from .surftools import BUILD_KEY
    try:
        spec = json.loads(ob[BUILD_KEY]) if ob is not None and BUILD_KEY in ob else {}
    except ValueError:
        return None
    tool, names = spec.get("tool"), list(spec.get("surfaces", ()))
    obs, every = [ob], list(range(len(names)))
    if tool == "FILLET":
        sides = ([0], [1])
    elif tool == "FILLETSET":
        from .filletradius import set_pieces
        obs = _one_each(set_pieces(spec), ob, mine, "piece")
        names, na = list(spec["set_a"]) + list(spec["set_b"]), len(spec["set_a"])
        sides = (list(range(na)), list(range(na, len(names))))
    elif tool == "SYMFILLETLINE":
        na = spec.get("n_a", 1)
        sides = (every[:na], every[na:])
    elif tool == "BRIDGEFILLET":                                     # (from the first to the third surface, over the second)
        sides = ([0], [2])
    elif tool == "SYMFILLET" or (tool == "FILLETFLANGE" and spec.get("piece") == "fillet") or (tool == "PANELGAP" and spec.get("piece") is not None and spec["piece"] % 5 in (0, 2)) \
            or (tool == "TFLANGE" and spec.get("part") == "tube" and spec.get("rule") == "STATIONS"):
        sides = (every, None)
    else:
        return None
    if "run" in spec:                                                # a chain of curves (chainrun.py): its other surfaces
        own = ("k", "piece", "part", "retrim", "retrim_sides", "retrim_at", "cutter", "cos", "loops")
        base = {k: v for k, v in spec.items() if k not in own}
        obs = []
        cut = 5 if "borders" in spec else 0                          # (Panel Gap over several panels: a side's further pieces are numbered 5, 10 ... above its first)
        same = lambda sp, x: sp.get(x) == spec.get(x) or (x == "piece" and cut and sp.get(x) is not None and sp[x] % cut == spec[x] % cut)
        for o in bpy.data.objects:
            sp = json.loads(o[BUILD_KEY]) if BUILD_KEY in o and '"run"' in o[BUILD_KEY] else {}
            if all(same(sp, x) for x in ("piece", "part")) and {k: v for k, v in sp.items() if k not in own} == base:
                obs.append(o)
        obs = _one_each(obs, ob, mine, *(("k", "piece") if cut else ("k",)))
    return obs, names, sides, not str(spec.get("section", "")).startswith("G0_CHAMFER")


def _one_each(obs, ob, mine, *keys):
    """One object for each piece number (keys: what numbers them in the history), in order: `ob` itself, those named in `mine`, else the first."""
    from .surftools import BUILD_KEY
    found = {}
    for o in sorted(obs, key=lambda o: (o != ob, o.name not in mine)):
        sp = json.loads(o[BUILD_KEY])
        found.setdefault(tuple(sp.get(k) or 0 for k in keys), o)
    return [found[k] for k in sorted(found)]


def _state(surfs):
    return zlib.crc32(repr(surfs).encode())


def _measured(ob, mine=()):
    """The numbers of the fillet `ob` belongs to, measured (and written on its surfaces) when they are not of its shape now."""
    from .surftools import surface_world
    from .units import mm_per_unit
    fam = _family(ob, mine)
    if fam is None or any(n not in bpy.data.objects for n in fam[1]):
        for o in fam[0] if fam else [ob]:
            forget(o)
        return None
    obs, names, sides, tangent = fam
    pieces, inputs = [surface_world(o.name) for o in obs], [surface_world(n) for n in names]
    scene, mm = bpy.context.scene, mm_per_unit()
    tol = (position(scene), float(scene.surfcore_tol_angle))
    state = _state((pieces, inputs, tol, mm))
    if KEY in ob:
        old = json.loads(ob[KEY])
        if old.get("state") == state and old["pieces"] == [o.name for o in obs]:
            return old
    if sides[1] is None:                                             # one edge on the surface: the nearer one
        from . import sc
        def far(e):
            P = sc.surface_eval(pieces[0], [_edge_uv(pieces[0], e, t) for t in (0.25, 0.5, 0.75)])[0]
            return min(max(sc.surface_closest(S, tuple(p))[2] for p in P) for S in inputs)
        if far("V1") < far("V0"):
            sides = (None, sides[0])
    spec = json.loads(ob["sc_build"])
    part = spec["run"].get("part") if "run" in spec else None
    if part is not None:
        part = [part[json.loads(o["sc_build"]).get("k") or 0] for o in obs]
    r = measure(pieces, inputs, sides=sides, tangent=tangent, near=tol[0], limit=tol[1], part=part)
    if spec["tool"] in ("FILLET", "FILLETSET") and tuple(spec.get("flow") or (0, 0, 0, 0.0, 1.0))[3:5] == (0.0, 1.0):   # (not a part of it)
        from .surftools import input_loops
        try:
            _whole(r, pieces, inputs, names, sides, [input_loops(spec, i) or [] for i in range(len(names))], tol[0])
        except (ValueError, ZeroDivisionError, np.linalg.LinAlgError) as e:
            print(f"surfcore: the fillet {ob.name!r} could not be followed: {e!r}")
    for k in ("touched", "ends"):
        del r[k]
    for k in _KINDS:
        if k.endswith("gap"):
            r[k + "_mm"] = r[k] * mm
    folds = [(i, q) for i, q in ((i, fold(S)) for i, S in enumerate(pieces)) if q]
    r["fold"] = folds[0] if folds else None
    r["ok"] = not any(_over(r, k, tol[0], tol[1]) for k in _KINDS) and not folds
    r.update(pieces=[o.name for o in obs], tangent=tangent, tolerance=[tol[0] * mm, tol[1]], state=state)
    text = json.dumps(r)
    for o in obs:
        o[KEY] = text
    return json.loads(text)


def _over(r, kind, position, angle):
    return r[kind] > (SEAM if kind.startswith("seam") else 1.0) * MARGIN * (position if kind.endswith("gap") else angle)


def numbers(ob):
    """What a script reads: the numbers of the fillet the surface `ob` belongs to (all its surfaces hold the same), None for other
    objects. `measure`'s dictionary with "gap_mm", "joint_gap_mm", "seam_gap_mm", "pieces" (the names the piece numbers count), "tolerance"
    [mm, degrees], "fold" ([piece, point] where a surface folds, else None) and "ok"; Surface Fillet and Round: "untouched" (names of picked surfaces it does not touch) and "open" ({"round",
    "places", "short": [[name, mm, point]]}: where it stops although the ball could roll on were these surfaces that much longer).
    Measured again when the fillet, its inputs or the tolerances are others than then."""
    return _measured(ob)


def forget(ob):
    if KEY in ob:
        del ob[KEY]


def text_of(r):
    """The warning for the numbers `r`; "" when they are within tolerance."""
    if r is None or r["ok"]:
        return ""
    from .units import mm_per_unit
    mm, (tp, ta) = mm_per_unit(), r["tolerance"]
    many = len(r["pieces"]) > 1

    def where(k):
        who = r[k + "_piece"]
        who = " / ".join(r["pieces"][i] for i in who) if isinstance(who, list) else r["pieces"][who] if many else ""
        return "at (" + ", ".join(f"{c * mm:.4g}" for c in r[k + "_at"]) + ") mm" + (f" on {who}" if who else "")
    out, over = [], []
    if r.get("fold"):
        i, q = r["fold"]
        out.append("the surface folds at (" + ", ".join(f"{c * mm:.4g}" for c in q) + ") mm" + (f" on {r['pieces'][i]}" if many else ""))
    for pre, what in (("", "off its surfaces: "), ("joint_", "between its surfaces: "), ("seam_", "where its ends meet: ")):
        bad = []
        if _over(r, pre + "gap", tp / mm, ta):
            bad.append(f"gap {r[pre + 'gap'] * mm:.3g} mm {where(pre + 'gap')}")
        if _over(r, pre + "angle", tp / mm, ta):
            bad.append(f"tangent {r[pre + 'angle']:.3g}\u00b0 {where(pre + 'angle')}")
        if bad:
            over.append(what + ", ".join(bad))
    return "; ".join(out + ["; ".join(over) + f" (tolerance {tp:.3g} mm, {ta:.3g}\u00b0)"] * bool(over))


def check(obs):
    """Measure the fillets the objects `obs` are surfaces of, note the misses in their reports (`sc_report`), and return the
    warnings' text ("" when all are within tolerance and whole)."""
    from . import REPORT_KEY
    out, done, names = [], set(), {o.name for o in obs}
    for ob in obs:
        if ob.name in done:
            continue
        try:
            r = _measured(ob, names)
        except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
            print(f"surfcore: the fillet {ob.name!r} could not be measured: {e!r}")
            continue
        if r is None:
            continue
        done.update(r["pieces"])
        text, gone = text_of(r), missing_text(r)
        for n in r["pieces"]:
            o = bpy.data.objects[n]
            note = str(o.get(REPORT_KEY, "")).split(_MARK)[0].split(_GONE)[0].rstrip("; ")
            o[REPORT_KEY] = "; ".join(x for x in (note, _GONE + gone if gone else "", _MARK + text if text else "") if x)
        out += [x for x in (gone, text) if x]
    return "; ".join(out)


_MARK, _GONE = "Out of tolerance: ", "Not whole: "


def warn(op, obs, note=""):
    """The operator's WARNING report when the fillets `obs` it built miss, or are not whole (the last report is the one the status
    bar shows). note: what the tool itself has to say (the ball on another side than asked)."""
    text = "; ".join(x for x in (note, check([o for o in obs if o is not None])) if x)
    if text:
        op.report({'WARNING'}, f"{op.bl_label}: built, but {text}")


# ------------------------------------------------------------------------------------------------ history

_built = {}                 # fillets built again by history: name -> when last; not measured yet: _open
_open = set()
PAUSE = 0.4                 # built again sooner than this after the last time (a drag): measured once it rests


def rebuilt(ob, spec):
    """History has built the surface `ob` again (surftools.make_or_update): its numbers are old."""
    if spec.get("tool") in _TOOLS:
        forget(ob)
        _open.add(ob.name)


def settle():
    """At the end of a history run: the fillets built in it measured, those of a drag when it rests."""
    now, soon = time.monotonic(), []
    for n in list(_open):
        last, _built[n] = _built.get(n, 0.0), now
        if bpy.app.background or now - last > PAUSE:
            soon.append(n)
    _run(soon)
    if _open and not bpy.app.timers.is_registered(_rest):
        bpy.app.timers.register(_rest, first_interval=PAUSE)


def _run(names):
    obs = [bpy.data.objects.get(n) for n in names]
    _open.difference_update(names)
    check([o for o in obs if o is not None])


def stop():
    """The add-on goes: nothing is measured any more."""
    _open.clear()
    if bpy.app.timers.is_registered(_rest):
        bpy.app.timers.unregister(_rest)


def _rest():
    now = time.monotonic()
    _run([n for n in _open if now - _built.get(n, 0.0) >= PAUSE])
    return PAUSE if _open else None
