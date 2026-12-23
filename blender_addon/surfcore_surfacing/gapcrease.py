# SPDX-License-Identifier: GPL-3.0-or-later
"""Panel Gap over a sharp edge between two surfaces (Surfcore's own, Alias has nothing of the kind). The picked curves meet on the edge;
seen along the pull vector (Gap measured along Pull vector) they are one smooth line.

The run is taken apart at the edge (parts_of): each part is built on its own surface, carried on past the edge, and both end in one
common section, the mitre: the side's own section (Section Type, radius) in the plane of the edge and the walls.

  K   its corner: on the edge, where the walls meet it
  c   its start: on the edge, the section's contact distance from K; its direction there runs along the edge, the only one tangent to both
      surfaces
  e   its end: the contact distance from K down the walls, and on both fillets' end lines (one line as seen along the pull vector): the
      gap keeps its width. Along the pull vector both end lines are brought to it
  r   its direction there and the flange's: the line in which the planes of the two walls meet, so both keep their draft

Away from the edge the sections go back to the part's own with the fifth power of the distance (w). Every CV changes in proportion to w, which
a patch of one span takes up as it is. Every section stays tangent to its surface (it starts on it, in its tangent plane) and to its wall. Lengths in scene units."""
import copy
import math

import numpy as np

from .chainrun import ANGLE, SurfaceSet

POWER = 5
SLIVER = 2e-3           # a stretch beyond a curve's end that is less than this part of the curve gets no patch of its own
STEEP = 2.5             # the edge may run this much (tangent of the angle) off square to the gap


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-300)


def corner_of(run, a, b):
    """(angle between the tangents, angle between the surfaces there, the point) where the run's member a goes on into b (degrees)."""
    sc, out = run.sc, []
    for m, s in ((a, a.b), (b, b.a)):
        x = m.len - (s - m.a) if m.rev else s - m.a
        d = sc.curve_eval(m.crv, float(np.interp(x, m.sl, m.tp)), 1)
        X = run.set.S[m.j]
        n = np.array(sc.surface_eval(X, [sc.surface_closest(X, tuple(d[0]))[:2]])[1][0]) * m.sign
        out.append((np.array(d[0]), _unit(np.array(d[1])) * (-1.0 if m.rev else 1.0), _unit(n)))
    deg = lambda u, v: math.degrees(math.atan2(float(np.linalg.norm(np.cross(u, v))), float(u @ v)))
    return deg(out[0][1], out[1][1]), deg(out[0][2], out[1][2]), 0.5 * (out[0][0] + out[1][0])


def parts_of(run):
    """The run taken apart at its sharp edges: ([Run], [(part, next part)]). Every part has its own surfaces only (`js`: which of the
    run's they are); a run without any: ([run], [])."""
    ms = list(run.members)
    n = len(ms)
    sharp = [i for i in range(n if run.closed else n - 1) if corner_of(run, ms[i], ms[(i + 1) % n])[0] > ANGLE]
    if not sharp:
        return [run], []
    if run.closed:                                              # start behind an edge
        k = (sharp[-1] + 1) % n
        ms = ms[k:] + ms[:k]
        sharp = sorted((i - k) % n for i in sharp)
    groups, a = [], 0
    for i in sharp:
        groups.append(ms[a:i + 1])
        a = i + 1
    if a < n:
        groups.append(ms[a:])
    own = {m.j for m in ms}
    others = [j for j in range(len(run.set.S)) if j not in own]
    parts = []
    for g in groups:
        p = copy.copy(run)
        p.js = list(dict.fromkeys([m.j for m in g] + others))
        p.set = SurfaceSet(run.sc, [run.set.S[j] for j in p.js], [run.set.loops[j] for j in p.js])
        p.set.sign = [run.set.sign[j] for j in p.js]
        p.members, s = [], 0.0
        for m in g:
            m = copy.copy(m)
            m.j, m.a, m.b = p.js.index(m.j), s, s + m.len
            s = m.b
            p.members.append(m)
        p.length, p.closed, p.here, p.only, p.before, p.after, p.joint, p.own = s, False, 0.0, None, None, None, {}, {}
        parts.append(p)
    joints = [(i, (i + 1) % len(parts)) for i in range(len(parts) if run.closed else len(parts) - 1)]
    for i, k in joints:
        parts[i].after, parts[k].before = parts[k], parts[i]
    return parts, joints


def _flat(v, d):
    return v - d * float(v @ d)


def _start(run, s):
    """(point, direction) of the run at its end s, on its own surface."""
    p, t = (np.array(q, dtype=np.float64) for q in run.at(s)[:2])
    q, n = run.foot(p, own=True)
    return q, _unit(t - n * float(t @ n))


def beyond(run, s, d):
    """The run's point and direction past an end at a sharp edge, as seen along d: those of the curve that goes on there, turned
    and moved the little that is needed for the two to run on into each other without a kink, at the same speed; else None."""
    nb, end, x = (run.before, 0.0, s) if s < 0.0 else (run.after, run.length, s - run.length)
    if nb is None:
        return None
    here = nb.length if s < 0.0 else 0.0
    key = ("goes on", s < 0.0, tuple(d))
    if key not in run.joint:
        p0, t0 = _start(run, end)
        p1, t1 = _start(nb, here)
        a, b = _flat(t0, d), _flat(t1, d)
        la, lb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
        if min(la, lb) < 1e-6:
            raise ValueError("the curve runs along the pull vector")
        run.joint[key] = p0, p1, la / lb, float(np.cross(b, a) @ d) / (la * lb), float(a @ b) / (la * lb)
    p0, p1, speed, sn, cs = run.joint[key]
    p, t = (np.array(q, dtype=np.float64) for q in nb.at(min(max(here + speed * x, 0.0), nb.length))[:2])
    turn = lambda v: d * float(v @ d) + cs * _flat(v, d) + sn * np.cross(d, v)
    p, t = p0 + turn(p - p1), _unit(turn(t))
    more = run.own.get(0 if s < 0.0 else 1)
    if more is not None:                                        # (sliver: with the run's own curvature)
        a = float(np.linalg.norm(_flat(t, d)))
        p, t = p + 0.5 * a * x * abs(x) * more, _unit(t + a * abs(x) * more)
    return p, t


def jump(run, end, d):
    """The run's curvature at an end (0 / 1) at a sharp edge less that of the curve that goes on, seen along d (a vector: the
    direction's change for each unit of length outward)."""
    s0, o = (0.0, 1.0) if end == 0 else (run.length, -1.0)
    nb = run.before if end == 0 else run.after
    h = 1e-3 * min(run.length, nb.length)

    def view(s):
        return _unit(_flat(_start(run, s)[1] if 0.0 <= s <= run.length else beyond(run, s, d)[1], d))
    a, b, c = view(s0 + o * h), view(s0), view(s0 - o * h)
    return ((b - a) - (c - b)) / h


def sliver(found):
    """After mitre() of both sides of a joint: where a side ends only just beyond the picked curve, the curve goes on there with its own
    curvature (off by less than half the jump times the stretch squared), so that no patch has to be that short. True: mitre again."""
    changed = False
    for h, end, past in (x for side in found for x in side):
        run = h.run
        if 0.0 < past < SLIVER * run.members[-1 if end else 0].len and end not in run.own:
            run.own[end] = jump(run, end, h.sty.pull)
            changed = True
    if changed:
        for h in {id(x[0]): x[0] for side in found for x in side}.values():
            for m in (h.memo, h.sty.memo, h.sty.slopes, h.sty.uv):
                m.clear()
    return changed


def drop(run, p, t, d):
    """(point, direction, normal) of p, t moved along d onto the run's own surface: seen along d they stay where they are."""
    h = 0.0
    for _ in range(40):
        q, n = run.foot(p + h * d, own=True)
        k = float(d @ n)
        if abs(k) < 0.02:
            raise ValueError("the panel runs along the pull vector")
        e = float((q - p - h * d) @ n) / k
        h += e
        if abs(e) < 1e-12 * run.length:
            break
    return p + h * d, _unit(t - d * (float(t @ n) / float(d @ n))), n


def _root(f, x, step, scale):
    """Where f is 0, by secants from x."""
    a, fa = x, f(x)
    b = x + step
    for _ in range(60):
        if abs(fa) < 1e-11 * scale:
            return a
        fb = f(b)
        if abs(fb) < 1e-11 * scale:
            return b
        if fb == fa:
            break
        a, fa, b = b, fb, b - fb * (b - a) / (fb - fa)
        if abs(b - x) > 40.0 * abs(step):
            break
        if abs(b - a) < 1e-13 * scale:
            return b
    raise ValueError("the edge between the surfaces runs along the gap")


class Half:
    """One side (+1 / -1) of a part with what its ends at sharp edges change: at(s) is the side's section there, as station(s)[side]."""

    def __init__(self, run, sty, station, side, geo):
        self.run, self.sty, self.station, self.side, self.geo = run, sty, station, side, geo
        self.ends, self.memo = {}, {}                           # end (0 / 1) -> what mitre() found

    def plain(self, s):
        """(contact, end, wall's unit normal, wall's direction) of the part's own section, with the end line's derivative."""
        g = self.station(s)[self.side][2]
        E = self.sty.slopes_at(s)[self.side]
        r = _unit(g.flange[1] - g.flange[0]) if g.flange is not None else _unit(g.cvs[5] - g.cvs[4])
        return g, E, r

    def wall(self, s, E, r):
        """(unit normal, the wall's own direction into the part) for the end line's direction E; r: the plain section's wall."""
        sty = self.sty
        if not sty.drafted(self.side):
            n = _unit(np.cross(E, r))
            return n, _unit(r - n * float(r @ n))
        o = sty.role[self.side]
        fr = sty.frame(sty.centre, s)
        v = sty.pulls.get(o.get("pull_vector", "Z"), sty.pulls["Z"])
        d = v if float(v @ (fr[2] * sty.down)) >= 0.0 else -v
        n = sty.wall_normal(self.side, fr[3], E, d, math.radians(o.get("parting_angle", 0.0)))
        return n, _unit(d - n * float(d @ n))

    def weight(self, end, s):
        """(w, its derivative) of an end's change at s."""
        m = self.ends[end]
        q = (s - m["from"]) / (m["at"] - m["from"])
        return (0.0, 0.0) if q <= 0.0 else (q ** POWER, POWER * q ** (POWER - 1) / (m["at"] - m["from"]))

    def at(self, s):
        one = [e for e in self.ends if self.weight(e, s)[0] > 1e-13]
        if not one:
            return self.station(s)[self.side]
        key = (self.run.member(min(max(s, 0.0), self.run.length)).idx, round(s / self.run.length, 14))
        if key not in self.memo:
            self.memo[key] = self.changed(s, one)
        return self.memo[key]

    def changed(self, s, ends):
        sty, side = self.sty, self.side
        g, E, r0 = self.plain(s)
        fr = sty.frame(sty.centre, s)
        x, slide, stretch = float((g.cvs[0] - fr[0]) @ fr[3]), 0.0, 1.0
        lift, dlift, turn, move = np.zeros(3), np.zeros(3), np.zeros(3), np.zeros((6, 3))
        for e in ends:
            m, (w, dw) = self.ends[e], self.weight(e, s)
            x += w * m["x"]
            slide += w * m["slide"]
            stretch += dw * m["slide"]
            lift, dlift = lift + w * m["lift"], dlift + dw * m["lift"]
            turn, move = turn + w * m["turn"], move + w * m["move"]
        q, n = sty.contact(fr, x, side)
        gone = sty.onto(side, q)
        end = g.cvs[5] + slide * E + lift
        N, r = self.wall(s, _unit(E * stretch + dlift), r0)
        r = r + turn
        r = _unit(r - N * float(r @ N))
        C = g.cvs + move                                        # (move: of 1 and 4, their distances from the ends)
        a, b = g.cvs[1] - g.cvs[0] + move[1], g.cvs[5] - g.cvs[4] + move[4]
        C[0], C[1], C[4], C[5] = q, q + a - n * float(a @ n), end - b + N * float(b @ N), end
        L = sty.lens[side]
        return (*gone, self.geo(C, (end, end + r * L) if L > 0.0 else None))

    def section(self, c, t, e, r):
        """The side's section from c along t to e along r: the shape of its Section Type on the corner of the two lines (their nearest
        points' middle), both ends exactly along them."""
        sec, L = self.sty.sec[self.side], self.sty.lens[self.side]
        th = math.acos(min(max(float(t @ r), -1.0), 1.0))
        if not 1e-3 < th < math.pi - 1e-3:
            raise ValueError("the flange cannot leave the panel at the edge between the surfaces")
        D = sec.distance(th)
        P = np.asarray(sec.cvs(np.zeros(3), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), th), dtype=np.float64)
        y = P[:, 1] / (D * math.sin(th))
        x = 1.0 + y * math.cos(th) - P[:, 0] / D
        co, v = float(t @ r), e - c
        a, b = (float(v @ t) - co * float(v @ r)) / (1.0 - co * co), (float(v @ r) - co * float(v @ t)) / (1.0 - co * co)
        if min(a, b) <= 0.05 * D:
            raise ValueError("the fillet is too small for the edge between the surfaces")
        K = 0.5 * (c + a * t + e - b * r)
        C = K - np.outer(x * a, t) + np.outer(y * b, r)
        C[0], C[1], C[4], C[5] = c, c + (1.0 - x[1]) * a * t, e - (1.0 - y[4]) * b * r, e
        return self.geo(C, (e, e + r * L) if L > 0.0 else None)


def mitre(A, B):
    """The common end of the part A (its end) and the part B (its start) on one side: fills A.ends[1] and B.ends[0].
    [(half, end, how far beyond the picked curve's end)] for sliver()."""
    side, sc = A.side, A.run.sc
    d, gap, size = A.sty.pull, A.sty.gap, A.run.length
    two = ((A, A.run.length, A.run.members[-1], 1.0), (B, 0.0, B.run.members[0], -1.0))
    along_gap = ValueError("the edge between the surfaces runs along the gap")

    def edge(q):
        """(point, direction) of the edge nearest q: where the two surfaces, carried on, cross."""
        k = None
        for _ in range(30):
            at = []
            for h, _s, m, _o in two:
                X = h.run.set.X[m.j]
                u, v, _d = sc.surface_closest(X, tuple(map(float, q)))
                p, n = sc.surface_eval(X, [(u, v)])
                at.append((np.array(p[0]), np.array(n[0]) * m.sign))
            (p1, n1), (p2, n2) = at
            k = _unit(np.cross(n1, n2))
            p = np.linalg.solve(np.array([n1, n2, k]), np.array([n1 @ p1, n2 @ p2, k @ q]))
            step, q = float(np.linalg.norm(p - q)), p
            if step < 1e-12 * size:
                break
        return q, k

    def ahead(h, s0, q):
        """The station of the part h that q lies in, as seen along the pull vector."""
        sty = h.sty

        def f(s):
            P, T, _N, _dv = sty.frame(sty.centre, s)
            return float((q - P) @ T)
        return _root(f, s0, 0.1 * gap, gap)
    P, T, _N, dv = A.sty.frame(A.sty.centre, A.run.length)
    q, k = edge(P)
    if float(k @ dv) * side > 0.0:                              # toward the gap
        k = -k
    if abs(float(k @ T)) > STEEP * abs(float(k @ dv)):
        raise along_gap
    toward = k
    sec = A.sty.sec[side]
    r = _unit(sum(h.plain(s0)[2] for h, s0, _m, _o in two))
    x = float((A.station(A.run.length)[side][2].cvs[5] - P) @ dv) / float(k @ dv)
    for _ in range(40):
        th = math.acos(min(max(float(k @ r), -1.0), 1.0))
        D = sec.distance(th)

        def off(x):
            """How far the end of the section with its corner at x along the edge is from the two end lines, across."""
            e = edge(q + x * toward)[0] + D * r
            out = 0.0
            for h, s0, _m, _o in two:
                s = ahead(h, s0, e)
                out += 0.5 * float((e - h.station(s)[side][2].cvs[5]) @ h.sty.frame(h.sty.centre, s)[3])
            return out
        x = _root(off, x, 0.1 * gap, gap)
        K = edge(q + x * toward)[0]
        c, k = edge(K - D * toward)
        k = k if float(k @ toward) > 0.0 else -k
        e = K + D * r
        N, R, F = [], [], []
        for h, s0, m, o in two:
            at = ahead(h, s0, c)
            fr = h.sty.frame(h.sty.centre, at)
            g, E, r0 = h.plain(at)
            f = {"at": at, "from": at - o * m.len, "x": float((c - g.cvs[0]) @ fr[3]), "slide": float((e - g.cvs[5]) @ fr[1]) / float(E @ fr[1])}
            f["lift"] = e - g.cvs[5] - f["slide"] * E
            dw = o * POWER / m.len
            n, own = h.wall(at, _unit(E * (1.0 + dw * f["slide"]) + dw * f["lift"]), r0)
            N.append(n)
            R.append(own)
            F.append((h, f, g, own, 1 if o > 0.0 else 0))
        new = _unit(R[0] + R[1])
        M = np.array(N)
        new = _unit(new - np.linalg.pinv(M, rcond=1e-3) @ (M @ new))        # (walls that are one plane: any direction in it)
        turned, r = float(np.linalg.norm(new - r)), new
        if turned < 1e-12:
            break
    one = A.section(c, k, e, r).cvs
    for h, f, g, own, end in F:
        f["turn"] = r - own
        f["move"] = one - g.cvs
        f["move"][1] = (one[1] - one[0]) - (g.cvs[1] - g.cvs[0])
        f["move"][4] = (one[5] - one[4]) - (g.cvs[5] - g.cvs[4])
        h.ends[end] = f
    return [(h, end, f["at"] - h.run.length if end else -f["at"]) for h, f, _g, _own, end in F]
