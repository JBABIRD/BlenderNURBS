# SPDX-License-Identifier: GPL-3.0-or-later
"""Chain Select of the Rolled Edge tools and Symmetric Fillet: a run of curves that go on into each other tangentially, also
over several surfaces, built through as one.

Run: the members in order, one arc length s along all of them. At a station the section is made as for one curve, on the
member's own surface; a contact that falls off it is taken on the neighbour it falls on (the nearest of the run's surfaces,
past the edges of all of them on that one carried on). Alias' options say Surface Type Multiple surfaces / Single surface:
one surface for each member, or one along the whole run.

Joints: both pieces get the same section there (the mean of the two sides, where the surfaces' curvature differs) and
directions along the run that lie in one plane with the section's tangent, so that they meet without a gap and tangent.

Which side: each curve alone says it by its own direction and its surface's normal (t x n). In a run the side and the
normal most of its length says count, so neither the order of the picks nor a curve that runs the other way matters
(not compared with Alias). The choice is kept in the history (spec "run"), so that it does not turn when a length changes.
"""
import json
import math

import bpy
import numpy as np

ANGLE = 1.0             # degrees: "tangent", as Trim's and Stitch And Seam's Chain Select (trimtool.chain_of)
TYPE_ITEMS = [("SINGLE", "Single surface", "One surface along the whole chain"),
              ("MULTIPLE", "Multiple surfaces", "A surface for each curve of the chain, tangent to each other (Alias' default)")]


def chain_props():
    """Chain Select and Surface Type (Alias' *_pick_chain: off, *_surface_type: Multiple surfaces)."""
    from bpy.props import BoolProperty, EnumProperty
    return {"chain_select": BoolProperty(name="Chain Select", default=False,
                                         description="The curves tangent-continuous with a picked one come too, also on neighbouring "
                                                     "surfaces, and are built through (Alias: off)"),
            "surface_type": EnumProperty(name="Surface Type", items=TYPE_ITEMS, default="MULTIPLE")}


def draw_props(layout, op):
    layout.prop(op, "chain_select")
    if op.chain_select:
        layout.prop(op, "surface_type")


def chain_on(op):
    """Chain Select of the tools where Alias has it on (Planar Surface, Profile): it counts in a run from the UI and its options
    window, and where the caller gives it (Query Edit, scripts); a scripted call that leaves it out builds as before, and so does a
    history written before the option was there. Where it does not count it is set off, so that the options record says what was built."""
    on = bool(op.chain_select) and (op.options.is_invoke or op.options.is_repeat or op.properties.is_property_set("chain_select"))
    if op.chain_select and not on:
        op.chain_select = False
    return on


# --------------------------------------------------------------------------- the curves of a run

def _ends(sc, c):
    """[(point, unit direction out of the curve)] at its start and end."""
    out = []
    for t, sgn in ((c[1][c[0]], -1.0), (c[1][-c[0] - 1], 1.0)):
        p, d = (np.array(x, dtype=np.float64) for x in sc.curve_eval(c, t, 1)[:2])
        out.append((p, sgn * d / (np.linalg.norm(d) or 1.0)))
    return out


def link(sc, curves, angle=ANGLE):
    """The curves as runs [([(index, reversed)], closed)]: joined end to end and tangent (chain_of's tolerances; angle: up to so many
    degrees apart). Where several go on, the first of them in the list."""
    E = [_ends(sc, c) for c in curves]
    size = max([1e-6] + [float(np.ptp(np.array(c[2], dtype=np.float64), axis=0).max()) for c in curves])
    cos = math.cos(math.radians(angle))

    def meets(a, b):
        return np.linalg.norm(a[0] - b[0]) <= 1e-4 * size and float(a[1] @ -b[1]) >= cos
    left, out = list(range(len(curves))), []
    while left:
        run = [(left.pop(0), False)]
        for back in (False, True):
            while True:
                i, r = run[0] if back else run[-1]
                tip = E[i][0 if r != back else 1]                # where the run ends on this side
                nxt = next(((j, e) for j in left for e in (0, 1) if meets(tip, E[j][e])), None)
                if nxt is None:
                    break
                left.remove(nxt[0])
                if back:
                    run.insert(0, (nxt[0], nxt[1] == 0))
                else:
                    run.append((nxt[0], nxt[1] == 1))
        (i0, r0), (i1, r1) = run[0], run[-1]
        out.append((run, len(run) > 1 and bool(meets(E[i1][0 if r1 else 1], E[i0][1 if r0 else 0]))))
    return out


def same_way(sc, curves, names):
    """+1 / -1 for every curve: whether it runs the way most of the length of its run does (alike: as the first by name)."""
    out = [1.0] * len(curves)
    for members, _closed in link(sc, curves):
        size = {i: sum(math.dist(a, b) for a, b in zip(P, P[1:])) for i, _r in members
                for c in [curves[i]] for P in [[sc.curve_eval(c, float(t), 0)[0] for t in np.linspace(c[1][c[0]], c[1][-c[0] - 1], 65)]]}
        way = {i: -1.0 if r else 1.0 for i, r in members}
        most = sum(size[i] * way[i] for i in way)
        if abs(most) <= 1e-6 * sum(size.values()):
            most = way[min(way, key=lambda i: names[i])]
        for i in way:
            out[i] = math.copysign(1.0, most) * way[i]
    return out


def _lies_on(sc, crv, so, tol):
    from .importing import TRIM_KEY
    from .surfedit import current_loops, sworld
    S = sworld(so)
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    Q = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in np.linspace(a, b, 11)])
    C = np.array(S[6])
    size = float(np.ptp(Q, axis=0).max())
    tol = max(10.0 * tol, 1e-5 * size)
    if (Q.min(0) < C.min(0) - tol).any() or (Q.max(0) > C.max(0) + tol).any():
        return False
    return max(r[3] for r in sc.face_closest_many(S, current_loops(so) if TRIM_KEY in so else [],
                                                  [tuple(map(float, q)) for q in Q])) <= tol


def surface_of(context, crv_ob, surfs, search=False):
    """The surface a picked curve belongs to: its own (curve on surface), the picked one it lies on, with `search` any
    visible one it lies on; else None."""
    from . import is_surface, sc
    from .fflange import _tol
    from .surfedit import COS_KEY
    from .surftools import curve_world
    if COS_KEY in crv_ob:
        so = bpy.data.objects.get(json.loads(crv_ob[COS_KEY]).get("surface", ""))
        if so is not None:
            return so
    w = curve_world(crv_ob)
    more = [o for o in context.view_layer.objects if is_surface(o) and o.visible_get() and o not in surfs] if search else []
    return next((o for o in [*surfs, *more] if _lies_on(sc, w, o, _tol())), None)


def picked_runs(context, curves, surfs, chain, angle=ANGLE):
    """The picked curves with what Chain Select adds, as runs of two or more: ([[(curve, its surface)]], the picked curves
    that are in none of them). angle: see link."""
    from . import sc
    from .surfedit import COS_KEY
    from .surftools import curve_world
    from .trimtool import chain_of
    of = {}
    for c in curves:
        of[c] = surface_of(context, c, surfs, chain) or (surfs[0] if len(surfs) == 1 else None)
    cand = [c for c in curves if of[c] is not None]
    if chain:
        more = {o for c in cand for o in chain_of(context, c) if o not in of}
        for c in sorted(more, key=lambda o: (COS_KEY not in o, o.name)):
            of[c] = surface_of(context, c, surfs, True)
            if of[c] is not None:
                cand.append(c)
    runs, used = [], set()
    for members, _closed in link(sc, [curve_world(c) for c in cand], angle):
        obs = [cand[i] for i, _r in members]
        if len(obs) > 1 and any(c in curves for c in obs):
            runs.append([(c, of[c]) for c in obs])
            used |= set(obs)
    return runs, [c for c in curves if c not in used]


SHARP = 60.0            # degrees: a run over sharp edges (Panel Gap, gapcrease.py) may turn so much at each


def edge_runs(context, edges, grow=True):
    """The runs of picked surface edges (trimedge.runs) as [((surface name, edge), surface)] for `base_spec`."""
    from .trimedge import runs
    return [[((n, e), bpy.data.objects[n]) for n, e in r] for r in runs(context, edges, grow)]


def _line(it):
    """The curve of a run's member in the history: ["C", curve name] or ["E", surface name, edge] (what is kept on its side t x n)."""
    if it[0] == "E":
        from .trimedge import rolled
        return rolled(it[1], it[2])[0]
    from .surftools import curve_world
    return curve_world(bpy.data.objects[it[1]])


def keeps_right(spec):
    """Of a run of surface edges: whether what is kept lies on its side t x n (as `rolled` turns a single edge)."""
    rev, turned = spec["run"]["flags"][0]
    return rev == turned


def gap_at_point(R, names, more=False):
    """The words for a run `R` that goes on through a point its surfaces come together in while nothing lies beside the line there (from one quarter of a dome to the opposite
    one, the two others missing): what is built beside the line has no surface to go on. None: every joint can be passed. more: the tool looks at further picked surfaces."""
    from .pointedge import tips_of
    sc, st = R.sc, R.set
    off = lambda q: min(sc.face_closest_many(S, st.loops[j], [tuple(map(float, q))])[0][3] for j, S in enumerate(st.S))
    joints = list(zip(R.members, R.members[1:])) + ([(R.members[-1], R.members[0])] if R.closed else [])
    for a, b in joints:
        if a.j == b.j:
            continue
        near = 1e-4 * min(a.len, b.len)
        if not any(float(np.linalg.norm(q - a.p1)) <= near for j in (a.j, b.j) for _e, q in tips_of(st.S[j])):
            continue
        e = 0.01 * min(a.len, b.len)

        def beside(m, back):
            """Whether surface lies on either side (+, -) of the line of member `m`, so far back from the joint."""
            x = m.len - back if m is a else back
            p, d = (np.array(q, dtype=np.float64) for q in sc.curve_eval(m.crv, float(np.interp(m.len - x if m.rev else x, m.sl, m.tp)), 1)[:2])
            u, v, _d = sc.surface_closest(st.S[m.j], tuple(map(float, p)))
            w = np.cross(sc.surface_eval(st.S[m.j], [(u, v)])[1][0], d)
            w *= m.sign * (-1.0 if m.rev else 1.0) / (np.linalg.norm(w) or 1.0)
            return [off(p + s * e * w) <= 0.2 * e for s in (1.0, -1.0)]
        here, there = beside(a, 0.02 * e), beside(b, 0.02 * e)
        if any(x and y and not (p or q) for x, y, p, q in zip(beside(a, 10.0 * e), beside(b, 10.0 * e), here, there)):
            return (f"no way on from {names[a.j]} to {names[b.j]}: they touch in one point only, there is no surface beside the line ("
                    + ("pick the surfaces between them too, or " if more else "") + "run it on each surface by itself, without Chain Select)")
    return None


def base_spec(tool, run, others=(), crease=False, **more):
    """The history of what is built from a run [(curve, surface)], or [((surface name, edge), surface)] of edges ("inputs"); `others`: further surfaces its contacts may lie on. Every piece adds
    its "k" (the member; None: one surface for all). crease: the run goes over sharp edges ("part": which stretch between them each
    curve belongs to)."""
    from . import sc
    from .importing import TRIM_KEY
    from .surfedit import sworld
    surfs = list(dict.fromkeys([s for _c, s in run] + list(others)))
    items = [["E", *c] if isinstance(c, tuple) else ["C", c.name] for c, _s in run]
    R = Run(sc, [_line(it) for it in items], [sworld(s) for s in surfs], [surfs.index(s) for _c, s in run],
            names=["|".join(it[1:]) for it in items], angle=SHARP if crease else ANGLE)
    if tool in ("PANELGAP", "FILLETFLANGE") and not crease:         # (the tubes and grooves follow the line itself)
        no_way = gap_at_point(R, [s.name for s in surfs], tool == "PANELGAP")
        if no_way:
            raise ValueError(no_way)
    order, more_run = [m.idx for m in R.members], {}
    if crease:
        from .gapcrease import parts_of
        part = {m.idx: i for i, p in enumerate(parts_of(R)[0]) for m in p.members}
        more_run = {"crease": True, "part": [part[i] for i in order]}
    if any(it[0] == "E" for it in items):
        more["inputs"] = [items[i] for i in order]
    return {"tool": tool, "curves": [items[i][1] for i in order if items[i][0] == "C"], "surfaces": [s.name for s in surfs],
            "run": {"of": [surfs.index(run[i][1]) for i in order], "flags": [[bool(m.rev), m.sign < 0] for m in R.members], **more_run},
            "loops": {s.name: json.loads(s[TRIM_KEY])["loops"] if TRIM_KEY in s and not any(s.name == it[1] for it in items if it[0] == "E")
                      else None for s in surfs}, "tip": True, **more}                  # (of edges: read when it is built, see `result`)


# --------------------------------------------------------------------------- the surfaces under a run

def _in_loops(uv, loops):
    """Inside the trimmed region(s): an odd number of loops round the point."""
    n = 0
    for lp in loops:
        P = np.asarray(lp, dtype=np.float64)[:, :2]
        Q = np.roll(P, -1, axis=0)
        up = (P[:, 1] > uv[1]) != (Q[:, 1] > uv[1])
        if up.any():
            P, Q = P[up], Q[up]
            n += int(np.count_nonzero(uv[0] < (Q[:, 0] - P[:, 0]) * (uv[1] - P[:, 1]) / (Q[:, 1] - P[:, 1]) + P[:, 0]))
    return n % 2 == 1


class SurfaceSet:
    """Surfaces that lie side by side, as one: the closest point on the one whose (trimmed) region is nearest."""

    def __init__(self, sc, surfs, loops=None):
        self.sc, self.S = sc, list(surfs)
        self.loops = [[[tuple(q[:2]) for q in lp] for lp in (x or [])] for x in (loops or [None] * len(surfs))]
        self.X, self.sign = list(surfs), [1.0] * len(surfs)
        self.dom = [((S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])) for S in self.S]
        self.size = max(float(np.ptp(np.array(S[6]), axis=0).max()) for S in self.S)

    def grow(self, length):
        for j, S in enumerate(self.S):
            for e in ("U0", "U1", "V0", "V1"):
                try:
                    S = self.sc.surface_extend(S, e, length, True)
                except ValueError:
                    pass
            self.X[j] = S

    def inside(self, j, u, v):
        """Is (u, v) within surface j's edges and trimmed region?"""
        (u0, u1), (v0, v1) = self.dom[j]
        eu, ev = 1e-9 * (u1 - u0), 1e-9 * (v1 - v0)
        return u0 + eu < u < u1 - eu and v0 + ev < v < v1 - ev and (not self.loops[j] or _in_loops((u, v), self.loops[j]))

    def which(self, q, first=None):
        """The surface a point belongs to: `first` when its foot is inside it, else the nearest region (`first` when alike)."""
        q = tuple(map(float, q))
        if len(self.S) == 1:
            return 0
        if first is not None and self.inside(first, *self.sc.surface_closest(self.S[first], q)[:2]):
            return first
        d = [self.sc.face_closest_many(S, self.loops[j], [q])[0][3] for j, S in enumerate(self.S)]
        j = int(np.argmin(d))
        return first if first is not None and d[first] <= d[j] + 1e-7 * self.size else j

    def foot(self, q, first=None, j=None):
        """(point, normal) closest to q on the surface it belongs to, that one carried on past its edges."""
        j = self.which(q, first) if j is None else j
        u, v, _d = self.sc.surface_closest(self.X[j], tuple(map(float, q)))
        p, n = (np.array(a[0]) for a in self.sc.surface_eval(self.X[j], [(u, v)]))
        return p, n * self.sign[j]

    def onto(self, q, first=None, j=None):
        """((u, v, surface), distance) of the closest point on the surface itself."""
        j = self.which(q, first) if j is None else j
        u, v, d = self.sc.surface_closest(self.S[j], tuple(map(float, q)))
        return (u, v, j), d


class _Member:
    pass


class Run:
    """The run of `curves` (CurveT in any order), curve i on surface of[i] of `surfs`. flags: [(reversed, normal turned)]
    per curve as the history keeps it; without it most of the length decides (names: which counts when alike)."""

    def __init__(self, sc, curves, surfs, of, loops=None, flags=None, names=None, angle=ANGLE):
        self.sc, self.set = sc, SurfaceSet(sc, surfs, loops)
        self.here, self.only, self.before, self.after = 0.0, None, None, None     # (before, after: see gapcrease.parts_of)
        runs = link(sc, curves, angle)
        if len(runs) != 1:
            raise ValueError("the curves do not run on into each other tangentially")
        order, self.closed = runs[0]
        ms = []
        for i, rev in order:
            m = _Member()
            m.idx, m.rev, m.j, m.crv = i, rev, of[i], curves[i]
            m.tp = np.linspace(m.crv[1][m.crv[0]], m.crv[1][-m.crv[0] - 1], 2001)
            P = np.array([sc.curve_eval(m.crv, float(x), 0)[0] for x in m.tp])
            m.sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
            m.len = float(m.sl[-1])
            if m.len <= 0.0:
                raise ValueError("a curve has no length")
            m.p0, m.p1 = (P[-1], P[0]) if rev else (P[0], P[-1])
            ms.append(m)
        normal = lambda m, p: np.array(sc.surface_eval(surfs[m.j], [sc.surface_closest(surfs[m.j], tuple(map(float, p)))[:2]])[1][0])
        ms[0].sign = 1.0
        for a, b in zip(ms, ms[1:]):                        # the normals carried along the run
            b.sign = a.sign * (1.0 if float(normal(a, a.p1) @ normal(b, b.p0)) >= 0.0 else -1.0)
        ref = min(ms, key=lambda m: names[m.idx] if names else m.idx)
        vote = lambda f: (lambda x: math.copysign(1.0, x) if abs(x) > 1e-6 * sum(m.len for m in ms) else f(ref))(
            sum(m.len * f(m) for m in ms))
        way = lambda m: -1.0 if m.rev else 1.0
        if flags is not None:                               # as it was built
            N = vote(lambda m: m.sign * (-1.0 if flags[m.idx][1] else 1.0))
            D = vote(lambda m: way(m) * (-1.0 if flags[m.idx][0] else 1.0))
        else:
            N = vote(lambda m: m.sign)
            D = vote(lambda m: way(m) * m.sign) * N
        for m in ms:
            m.sign *= N
        if D < 0.0:
            ms.reverse()
            for m in ms:
                m.rev = not m.rev
        if self.closed:
            k = ms.index(ref)
            ms = ms[k:] + ms[:k]
        s = 0.0
        for m in ms:
            m.a, m.b = s, s + m.len
            s = m.b
        self.members, self.length = ms, s
        self._signs(normal)

    def _signs(self, normal):
        """The side of every surface's normal, also of those no member lies on (as the nearest of the others)."""
        st, done = self.set, {}
        for m in self.members:
            done.setdefault(m.j, m.sign)
        for j in [j for j in range(len(st.S)) if j not in done]:
            (u0, u1), (v0, v1) = st.dom[j]
            T = np.linspace(0.0, 1.0, 17)
            uv = [(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b) for x in T for a, b in ((x, 0.0), (x, 1.0), (0.0, x), (1.0, x))]
            P, n = self.sc.surface_eval(st.S[j], uv)
            best = min(((self.sc.surface_closest(st.S[i], tuple(p)), i, q) for i in done for p, q in zip(P, n)), key=lambda x: x[0][2])
            o = np.array(self.sc.surface_eval(st.S[best[1]], [best[0][:2]])[1][0]) * done[best[1]]
            st.sign[j] = 1.0 if float(o @ np.array(best[2])) >= 0.0 else -1.0
        for j, s in done.items():
            st.sign[j] = s

    # ---- what a tool asks at a station

    def grow(self, length):
        self.set.grow(length)

    def member(self, s=None):
        s = self.here if s is None else s
        if self.only is not None:
            return self.only
        return next((m for m in self.members if s < m.b), self.members[-1])

    def at(self, s):
        """(point, derivative) at arc length s, along the run."""
        m = self.member(s)
        x = m.len - (s - m.a) if m.rev else s - m.a
        d = self.sc.curve_eval(m.crv, float(np.interp(x, m.sl, m.tp)), 1)
        return d[0], -np.array(d[1]) if m.rev else d[1]

    def foot(self, q, own=False):
        j = self.member().j
        return self.set.foot(q, j, j if own else None)

    def onto(self, q, own=False):
        j = self.member().j
        return self.set.onto(q, j, j if own else None)

    def parts(self, sa, sb):
        """[(member, from, to)] of the run between sa and sb (past its ends: the first and last member go on)."""
        out = []
        for i, m in enumerate(self.members):
            a = max(sa, m.a) if i or self.closed else sa
            b = min(sb, m.b) if i < len(self.members) - 1 or self.closed else sb
            if b - a > 1e-5 * self.length:
                out.append((m, a, b))
        return out

    # ---- lines on the surfaces

    def lines(self, point, sa, sb, n=81):
        """point(s) -> ((u, v, surface), point, on it?) followed along the run: [(surface, uv polyline, points)], cut where
        it goes from one surface to the next."""
        out = []

        def add(key, p, new):
            if new or not out or out[-1][0] != key[2]:
                out.append((key[2], [], []))
            uv, P = out[-1][1:]
            if not P or np.linalg.norm(P[-1] - p) > 1e-9 * self.length:
                uv.append((float(key[0]), float(key[1])))
                P.append(np.asarray(p, dtype=np.float64))
        new = True
        for m, a, b in self.parts(sa, sb):
            self.only = m
            last = None
            for s in np.linspace(a, b, n):
                r = point(float(s))
                state = (r[0][2], bool(r[2]))
                if last is not None and last[1] != state:       # the border between two surfaces: from both sides
                    lo, hi, rl, rh = last[0], float(s), last[2], r
                    for _ in range(48):
                        x = 0.5 * (lo + hi)
                        rx = point(x)
                        if (rx[0][2], bool(rx[2])) == last[1]:
                            lo, rl = x, rx
                        else:
                            hi, rh = x, rx
                    if rl[2]:
                        add(rl[0], rl[1], False)
                    new = True
                    if rh[2]:
                        add(rh[0], rh[1], True)
                        new = False
                if r[2]:
                    add(r[0], r[1], new)
                    new = False
                last = (float(s), state, r)
        self.only = None
        out = self._whole([x for x in out if len(x[2]) > 1])
        if self.closed and len(out) > 1 and out[0][0] == out[-1][0] and np.linalg.norm(out[0][2][0] - out[-1][2][-1]) < 1e-6 * self.length:
            j, uv, P = out.pop()
            out[0] = (j, uv + out[0][1][1:], P + out[0][2][1:])
        return [(j, uv, np.array(P)) for j, uv, P in out]

    def _whole(self, lines):
        """The lines without the slivers rounding leaves at a joint, where the line runs along the border for a moment."""
        eps = 1e-4 * self.length
        out = []
        for j, uv, P in lines:
            if sum(float(np.linalg.norm(b - a)) for a, b in zip(P, P[1:])) < eps:
                continue
            if out and out[-1][0] == j and np.linalg.norm(out[-1][2][-1] - P[0]) < eps:
                out[-1][1].extend(uv)
                out[-1][2].extend(P)
            else:
                out.append((j, list(uv), list(P)))
        return out

    def borders(self, point, sa, sb, near, n=81):
        """[s] where the line point(s) (as in lines) passes from one surface to the next, inside a member (not within `near` of its ends: there a joint does)."""
        out = []
        for m, a, b in self.parts(sa, sb):
            self.only = m
            last = None
            for s in np.linspace(a, b, n):
                key, _p, on = point(float(s))
                state = key[2] if on else None
                if None not in (last and last[1], state) and last[1] != state:
                    lo, hi, was = last[0], float(s), last[1]
                    for _ in range(48):
                        x = 0.5 * (lo + hi)
                        k = point(x)
                        lo, hi = (x, hi) if k[2] and k[0][2] == was else (lo, x)
                    if min(hi - a, b - hi) > near:
                        out.append(hi)
                last = (float(s), state) if state is not None else None
        self.only = None
        return out

    # ---- the surfaces

    def build(self, row, sa, sb, bands, tol, du=5, max_spans=100, single=False, tie=(), piece=None, cut=(), own=False):
        """row(s): the sections' CVs at s (K x 3), fitted along. bands: [(columns, degree, knots)] the surfaces across; tie:
        [(column, the same as column)]. Spans along are halved until the surfaces are within tol of the sections (Alias' rule
        in Fillet Flange). [Piece], one per member (single: one). piece: made in place of Piece, from (member, row(q), length,
        slopes at both ends, where on the run it starts). cut: members are divided there too, into pieces that meet as at the joints.
        own: the spans are those a piece needs with its own directions at the ends, not with those shared at a joint (Alias, alias_check/PANEL_GAP_2027.md: where the
        surfaces' curvature jumps the shared direction bends the pieces' ends, and no spans are added for that)."""
        parts = self.parts(sa, sb)
        for c in sorted(cut):
            parts = [x for m, a, b in parts for x in (((m, a, c), (m, c, b)) if a < c < b else ((m, a, b),))]
        if not parts:
            raise ValueError("the range is empty")
        memo = {}

        def at(i, s):
            key = (i, round(s / self.length, 13))
            if key not in memo:
                self.only = parts[i][0]
                memo[key] = np.array(row(float(s)), dtype=np.float64)
                self.only = None
            return memo[key]

        def rate(i, end):
            _m, a, b = parts[i]
            h = 1e-3 * (b - a)
            p, q = (b, -h) if end else (a, h)
            if own:                                             # (a few micrometres past a border the sections may still stand on the surface before it: from beyond them)
                z = math.copysign(min(2e-4 * self.set.size, 0.05 * (b - a)), q)
                return (-(2.0 * z + 3.0 * q) * at(i, p + z) + 4.0 * (z + q) * at(i, p + z + q) - (2.0 * z + q) * at(i, p + z + 2.0 * q)) / (2.0 * q * q)
            return (-3.0 * at(i, p) + 4.0 * at(i, p + q) - at(i, p + 2.0 * q)) / (2.0 * q)
        n = len(parts)
        whole = self.closed and sb - sa > (1.0 - 1e-9) * self.length
        shift = [[0.0, 0.0] for _ in parts]                     # what the ends are moved by to meet
        slope = [[None, None] for _ in parts]
        mine = [[None, None] for _ in parts]
        for i in range(n if whole else n - 1):
            k = (i + 1) % n
            L, R = at(i, parts[i][2]), at(k, parts[k][1])
            J = 0.5 * (L + R)
            shift[i][1], shift[k][0] = J - L, J - R
            A, B = mine[i][1], mine[k][0] = rate(i, 1), rate(k, 0)
            slope[i][1], slope[k][0] = coplanar(A, B, J, bands, tie) if piece is None else straight_on(A, B, J, bands)

        def moved(i, s):
            _m, a, b = parts[i]
            x = min(max((s - a) / (b - a), 0.0), 1.0)
            h = x * x * (3.0 - 2.0 * x)
            return at(i, s) + (1.0 - h) * shift[i][0] + h * shift[i][1]
        if piece is not None:
            return [piece(parts[i][0], lambda q, i=i, a=a, b=b: moved(i, a + q * (b - a)), b - a, slope[i], a) for i, (_m, a, b) in enumerate(parts)]
        if not single:
            out = []
            for i, (m, a, b) in enumerate(parts):
                r, inner, most = (lambda q, i=i, a=a, b=b: moved(i, a + q * (b - a))), [], max_spans
                if own:
                    inner = Piece(m, r, b - a, [], mine[i], bands, tol, du, max_spans).knots[du + 1:-du - 1]
                    most = len(inner) + 1
                out.append(Piece(m, r, b - a, inner, slope[i], bands, tol, du, most))
            return out
        a0, b0 = parts[0][1], parts[-1][2]
        inner = [(b - a0) / (b0 - a0) for _m, _a, b in parts[:-1]]

        def along(q):
            i = min(int(np.searchsorted(inner, q)), n - 1)
            return moved(i, a0 + q * (b0 - a0))
        return [Piece(None, along, b0 - a0, inner, [slope[0][0], slope[-1][1]], bands, tol, du, max(max_spans, n))]


def _across(deg, knots, v, d=0):
    """Rows of the basis across (d 1: of its derivative) at the parameters v."""
    from .fflange import _basis
    if not d:
        return _basis(knots, deg, v)
    B = _basis(knots[1:-1], deg - 1, v)                         # (one CV fewer)
    k = np.asarray(knots, dtype=np.float64)
    n = len(k) - deg - 1
    D = np.zeros((n - 1, n))
    for i in range(n - 1):
        w = k[i + deg + 1] - k[i + 1]
        if w > 0.0:
            D[i, i], D[i, i + 1] = -deg / w, deg / w
    return B @ D


def coplanar(A, B, J, bands, tie=()):
    """The CVs' rates along the run on the two sides of a joint (A, B: K x 3) changed as little as possible so that every point
    of the section J has its two directions along the run and the section's own in one plane (G1). Where the run keeps its
    twist they are so already; a jump in the surfaces' twist or curvature is spread over both."""
    A, B = np.array(A), np.array(B)
    free = [c for c in range(len(A)) if c not in dict(tie)]
    col = {c: free.index(dict(tie).get(c, c)) for c in range(len(A))}
    rows = []
    for cols, deg, knots in bands:
        v = np.linspace(knots[deg], knots[-deg - 1], 4 * len(cols))
        rows.append((list(cols), _across(deg, knots, v), _across(deg, knots, v, 1)))
    f = len(free)
    for _ in range(12):
        G, M = [], []
        for cols, N, D in rows:
            a, b, sv = N @ A[cols], N @ B[cols], D @ J[cols]
            sv = sv / np.maximum(np.linalg.norm(sv, axis=1), 1e-300)[:, None]
            G.append(np.einsum("ij,ij->i", sv, np.cross(a, b)))
            ga, gb = np.cross(b, sv), np.cross(sv, a)
            m = np.zeros((len(N), 6 * f))
            for x, c in enumerate(cols):
                m[:, 3 * col[c]:3 * col[c] + 3] += N[:, x, None] * ga
                m[:, 3 * (f + col[c]):3 * (f + col[c]) + 3] += N[:, x, None] * gb
            M.append(m)
        g = np.concatenate(G)
        if np.abs(g).max() < 1e-12:
            break
        step = np.linalg.lstsq(np.vstack(M), -g, rcond=1e-9)[0].reshape(2 * f, 3)
        for c in range(len(A)):
            A[c] += step[col[c]]
            B[c] += step[f + col[c]]
    return A, B


def straight_on(A, B, J, bands):
    """coplanar, and no line along the run has a kink at the joint: every CV gets one direction for both sides, each side its own
    speed (they differ where the curvature jumps, as from a line to an arc)."""
    a, b = (np.maximum(np.linalg.norm(x, axis=1), 1e-300)[:, None] for x in (A, B))
    d = A / a + B / b
    d /= np.maximum(np.linalg.norm(d, axis=1), 1e-300)[:, None]
    return coplanar(a * d, b * d, J, bands)


class Piece:
    """The sections along one member (row(q), q 0 .. 1) fitted: its knots along and CV rows (n x K x 3)."""

    def __init__(self, member, row, length, inner, slope, bands, tol, du, max_spans):
        from .fflange import _basis, halving_spans
        self.member, self.du = member, du
        slope = [None if s is None or du < 2 else (s * length).reshape(-1) for s in slope]
        fixed = 2 + sum(s is not None for s in slope)
        while len(inner) + 1 + du < fixed or (du == 2 and not inner):         # too few CVs for the ends
            b = [0.0, *inner, 1.0]
            inner = sorted(inner + [0.5 * (x + y) for x, y in zip(b, b[1:])])
        self.start = list(inner)
        table = {}
        samples = [(list(cols), _across(deg, knots, np.linspace(knots[deg], knots[-deg - 1], 11 if deg > 1 else 2)))
                   for cols, deg, knots in bands]

        def rows_at(qs):
            for q in qs:
                q = round(float(q), 12)
                if q not in table:
                    table[q] = row(q)
        rows_at(np.linspace(0.0, 1.0, 41))

        def fit(inn):
            bounds = [0.0, *inn, 1.0]
            for b0, b1 in zip(bounds, bounds[1:]):
                rows_at(np.linspace(b0, b1, du + 4))
            ps = np.array(sorted(table))
            T = np.array([table[q] for q in ps])
            flat = T.reshape(len(ps), -1)
            kn = [0.0] * (du + 1) + [float(x) for x in inn] + [1.0] * (du + 1)
            A = _basis(kn, du, ps)
            n = A.shape[1]
            C = np.zeros((n, flat.shape[1]))
            C[0], C[-1] = flat[0], flat[-1]
            known = [0, n - 1]
            if slope[0] is not None:
                C[1] = C[0] + slope[0] * (kn[du + 1] - kn[1]) / du
                known.append(1)
            if slope[1] is not None:
                C[-2] = C[-1] - slope[1] * (kn[-2] - kn[-du - 2]) / du
                known.append(n - 2)
            rest = [i for i in range(n) if i not in known]
            if rest:
                C[rest] = np.linalg.lstsq(A[:, rest], flat - A[:, known] @ C[known], rcond=None)[0]
            D = (A @ C - flat).reshape(T.shape)
            dev = np.max([np.linalg.norm(np.einsum("vj,ijk->ivk", N, D[:, cols]), axis=2).max(axis=1) for cols, N in samples], axis=0)
            idx = np.clip(np.searchsorted(bounds, ps, side="right") - 1, 0, len(bounds) - 2)
            return kn, C.reshape(n, -1, 3), [float(dev[idx == i].max()) for i in range(len(bounds) - 1)]

        def errors(inn):
            return fit(sorted([*self.start, *inn]))[2]
        if self.start:                                          # the joints' knots stay, the spans between them are halved
            while True:
                errs = errors([])
                b = [0.0, *self.start, 1.0]
                new = [0.5 * (x + y) for x, y, e in zip(b, b[1:], errs) if e > tol][:max(0, max_spans - len(errs))]
                if not new:
                    break
                self.start = sorted(self.start + new)
            inner = self.start
        else:
            inner = halving_spans(errors, tol, max_spans)[0]
        self.knots, self.C, errs = fit(inner)
        self.dev, self.spans = max(errs), len(inner) + 1

    def surface(self, cols, deg, knots=None):
        """The surface across the columns: U along the run."""
        P = self.C[:, list(cols)]
        kv = [0.0] * (deg + 1) + [1.0] * (deg + 1) if knots is None else list(knots)
        return (self.du, deg, list(self.knots), kv, P.shape[0], P.shape[1], [tuple(map(float, q)) for q in P.reshape(-1, 3)], None)


def bezier(cols):
    """A band of one Bezier span across."""
    cols = list(cols)
    d = len(cols) - 1
    return cols, d, [0.0] * (d + 1) + [1.0] * (d + 1)


# --------------------------------------------------------------------------- joints of pieces built one by one

def joint_ends(R):
    """[(member, its end, member, its end)] of the run R's joints (ends of the curves: 0 start, 1 end): the first member's
    forward end meets the next one's back end."""
    ms, out = R.members, []
    for i in range(len(ms) if R.closed else len(ms) - 1):
        a, b = ms[i], ms[(i + 1) % len(ms)]
        out.append((a, 0 if a.rev else 1, b, 1 if b.rev else 0))
    return out


def ready(sc, S):
    """S with at least 4 CVs along U (degree 2 or more), so that the joints at its two ends change other columns."""
    while S[0] >= 2 and S[4] < 4:
        ku = S[2]
        i = max(range(S[0], S[4]), key=lambda j: ku[j + 1] - ku[j])
        S = sc.surface_insert_knot(S, "u", 0.5 * (ku[i] + ku[i + 1]))
    return S


def meet(A, ea, B, eb):
    """Two surfaces along a run (U along) whose ends ea of A and eb of B (0: U0, 1: U1) meet, changed so that they share the
    section there and are tangent: the end columns become their mean, the next columns' directions along the run are made to
    lie in one plane with the section's (coplanar). Only those two columns of each change. (A, B); unchanged where their CVs
    across or their weights differ."""
    if A[1] != B[1] or A[5] != B[5] or not np.allclose(A[3], B[3], rtol=0.0, atol=1e-12) \
            or any(S[7] is not None and any(abs(w - 1.0) > 1e-12 for w in S[7]) for S in (A, B)):
        return A, B
    PA = np.array(A[6], dtype=np.float64).reshape(A[4], A[5], 3)
    PB = np.array(B[6], dtype=np.float64).reshape(B[4], B[5], 3)
    ia, ib = (-1, -2) if ea else (0, 1)
    ja, jb = (-1, -2) if eb else (0, 1)
    across = slice(None, None, -1) if np.linalg.norm(PA[ia][0] - PB[ja][0]) > np.linalg.norm(PA[ia][0] - PB[ja][-1]) else slice(None)
    J = 0.5 * (PA[ia] + PB[ja][across])
    if A[0] >= 2 and B[0] >= 2 and A[4] >= 4 and B[4] >= 4:
        a, b = coplanar(PA[ia] - PA[ib], PB[jb][across] - PB[ja][across], J, [(list(range(A[5])), A[1], list(A[3]))])
        PA[ib], PB[jb] = J - a, (J + b)[across]
    PA[ia], PB[ja] = J, J[across]
    put = lambda S, P: (*S[:6], [tuple(map(float, q)) for q in P.reshape(-1, 3)], S[7])
    return put(A, PA), put(B, PB)


FAR = 0.1                   # of the longest arm beside a joint: a CV moves no farther where the exact solution is out of reach,
SANE = 0.5                  # of that arm: natural edges take the exact solution while no CV moves farther
COST = 0.02                 # and such a move counts as so many radians between the two sides (it turns the blend off its surfaces)


def coplanar_held(A, B, J, band, QA, QB, near=False):
    """coplanar with each CV's change kept in its own directions: QA[c], QB[c] (3 x m arrays, m 0 .. 3) for the CVs across
    of the two sides; rows of residuals scaled by the lengths, so that units do not matter. near: where the CVs that stay do not allow
    it exactly the steps run away (CVs many times the arms off): then, of steps cut at several sizes, the nearest within FAR."""
    A, B = np.array(A), np.array(B)
    if not near:
        return _held_steps(A, B, J, band, QA, QB, 1e-12)[-1][:2]
    arm = max(float(np.linalg.norm(X[band[0]], axis=1).max()) for X in (A, B))
    far = lambda x: max(float(np.linalg.norm(x[0] - A, axis=1).max()), float(np.linalg.norm(x[1] - B, axis=1).max()))
    got = [x for r in (1e-12, 1e-5, 1e-4, 1e-3, 3e-3, 1e-2, 3e-2, 0.1, 0.3) for x in _held_steps(A, B, J, band, QA, QB, r, 12)]
    return min((x for x in got if far(x) <= FAR * arm), key=lambda x: x[2] + COST * far(x) / arm)[:2]            # (the first is where it starts)


def _held_steps(A, B, J, band, QA, QB, rcond, count=40):
    """coplanar_held's Newton steps, cut at rcond: [(A, B, the largest residual)]."""
    A, B = np.array(A), np.array(B)
    cols, deg, knots = band
    v = np.linspace(knots[deg], knots[-deg - 1], 4 * len(cols))
    N, D = _across(deg, knots, v), _across(deg, knots, v, 1)
    sv = D @ J[cols]
    sv = sv / np.maximum(np.linalg.norm(sv, axis=1), 1e-300)[:, None]
    at = np.cumsum([0] + [Q.shape[1] for Q in list(QA) + list(QB)])
    out = []
    for i in range(count + 1):
        a, b = N @ A[cols], N @ B[cols]
        s = np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-300)
        g = np.einsum("ij,ij->i", sv, np.cross(a, b)) / s
        out.append((A.copy(), B.copy(), float(np.abs(g).max())))
        if out[-1][2] < 1e-14 or i == count or not at[-1]:
            return out
        ga, gb = np.cross(b, sv) / s[:, None], np.cross(sv, a) / s[:, None]
        m = np.zeros((len(v), at[-1]))
        for x, c in enumerate(cols):
            m[:, at[c]:at[c + 1]] += N[:, x, None] * (ga @ QA[c])
            m[:, at[len(QA) + c]:at[len(QA) + c + 1]] += N[:, x, None] * (gb @ QB[c])
        step = np.linalg.lstsq(m, -g, rcond=rcond)[0]
        for c in range(len(QA)):
            A[c] += QA[c] @ step[at[c]:at[c + 1]]
            B[c] += QB[c] @ step[at[len(QA) + c]:at[len(QA) + c + 1]]


def _free(K, held, normal):
    """The directions (3 x m) in which each of the K CVs beside a joint may move (meet_held); normal(row, the row beside it)."""
    free = {c: np.eye(3) for c in range(K)}
    for row, step, n in ((0, 1, held[0]), (K - 1, -1, held[1])):
        free[row] = np.zeros((3, 0))                # the edge rows stay
        if n < 1 or K < 3:
            continue
        nrm = normal(row, row + step)
        if np.linalg.norm(nrm) < 1e-300:
            continue
        nrm = nrm / np.linalg.norm(nrm)
        plane = np.linalg.svd(np.eye(3) - np.outer(nrm, nrm))[0][:, :2]
        for x in range(1, n + 1):
            r = row + step * x
            if 0 < r < K - 1:
                Q = plane if x == n else np.zeros((3, 0))
                have = free[r]
                if have.shape[1] == 3:
                    free[r] = Q
                elif have.shape[1] and Q.shape[1]:          # (claimed by both sides: along both planes' line)
                    d = np.cross(np.cross(*have.T), np.cross(*Q.T))
                    free[r] = (d / np.linalg.norm(d))[:, None] if np.linalg.norm(d) > 1e-12 else np.zeros((3, 0))
                else:
                    free[r] = np.zeros((3, 0))
    return [free[c] for c in range(K)]


def meet_held(A, ea, B, eb, held, near=False):
    """meet for surfaces whose edges across (V0, V1) lie on other surfaces (Freeform Blend's pieces along a chain): the edge rows
    of the CVs beside the joint stay, held = (rows at V0, rows at V1) beyond the edge rows that keep the continuity: the first of
    them (G1) moves only in the tangent plane at the joint, further ones (G2, G3) the first stays and the last moves in that
    plane, so that position, tangent and curvature across are kept. near: as coplanar_held; "SAFE": only where the exact solution moves
    a CV farther than SANE. (A, B); unchanged where their CVs across or their weights
    differ."""
    if A[1] != B[1] or A[5] != B[5] or not np.allclose(A[3], B[3], rtol=0.0, atol=1e-12) \
            or any(S[7] is not None and any(abs(w - 1.0) > 1e-12 for w in S[7]) for S in (A, B)):
        return A, B
    PA = np.array(A[6], dtype=np.float64).reshape(A[4], A[5], 3)
    PB = np.array(B[6], dtype=np.float64).reshape(B[4], B[5], 3)
    ia, ib = (-1, -2) if ea else (0, 1)
    ja, jb = (-1, -2) if eb else (0, 1)
    across = slice(None, None, -1) if np.linalg.norm(PA[ia][0] - PB[ja][0]) > np.linalg.norm(PA[ia][0] - PB[ja][-1]) else slice(None)
    J = 0.5 * (PA[ia] + PB[ja][across])
    K = A[5]
    if A[0] >= 2 and B[0] >= 2 and A[4] >= 4 and B[4] >= 4 and K >= 2:
        a0, b0 = PA[ia] - PA[ib], PB[jb][across] - PB[ja][across]
        QA = QB = _free(K, held, lambda r, q: np.cross(J[q] - J[r], a0[r]) + np.cross(J[q] - J[r], b0[r]))
        band = (list(range(K)), A[1], list(A[3]))
        if near == "SAFE":
            a, b = coplanar_held(a0, b0, J, band, QA, QB)
            arm = max(float(np.linalg.norm(X, axis=1).max()) for X in (a0, b0))
            near = not max(float(np.linalg.norm(x - y, axis=1).max()) for x, y in ((a, a0), (b, b0))) <= SANE * arm       # (also not a number)
        if near:                                # each side's CVs in the tangent plane where they are, not in the one at the joint
            own = lambda P, i: lambda r, q: np.cross(P[i][q] - P[i][r], P[2 * i if i > 0 else i - 1][r] - P[i - 1 if i > 0 else -1][r])
            QA, QB = _free(K, held, own(PA, ib)), _free(K, held, own(PB[:, across], jb))
        a, b = coplanar_held(a0, b0, J, band, QA, QB, near)
        PA[ib], PB[jb] = J - a, (J + b)[across]
    PA[ia], PB[ja] = J, J[across]
    put = lambda S, P: (*S[:6], [tuple(map(float, q)) for q in P.reshape(-1, 3)], S[7])
    return put(A, PA), put(B, PB)


def joined(sc, S, name, joints, raw):
    """The piece S of the curve `name` with its joints made exact (Chain Select of pieces built one curve at a time: Draft Type
    Normal, Accelerated Surface). joints: the history's [{"end": its end, "their": the neighbour's end, "spec": the neighbour's
    history}], raw(spec): the neighbour's surface built alone. Both pieces of a joint work it out alike (the one whose curve
    name comes first is A), so that they agree when each is built again on its own."""
    S = ready(sc, S)
    for j in joints:
        N = ready(sc, raw(j["spec"]))
        other = called(j["spec"])
        S = meet(S, j["end"], N, j["their"])[0] if name < other else meet(N, j["their"], S, j["end"])[1]
    return S


def called(spec):
    """What tells the pieces of one run apart: the piece's curve, or its surface and edge."""
    return f"{spec['surfaces'][0]}|{spec['edge']}" if "edge" in spec else spec["curves"][0]


def add_joints(specs, pairs):
    """Write the joints into the histories `specs`: pairs [(i, end, k, end)] of their indices. The neighbours' inputs become
    inputs too (after the own ones), so that the piece follows them."""
    plain = [{k: v for k, v in sp.items() if k not in ("joint", "miter", "miter_mode", "miter_rule")} for sp in specs]
    for i, e, k, f in pairs:
        for x, ex, y, ey in ((i, e, k, f), (k, f, i, e)):
            specs[x].setdefault("joint", []).append({"end": ex, "their": ey, "spec": plain[y]})
            for key in ("curves", "surfaces"):
                specs[x][key] = list(dict.fromkeys([*specs[x].get(key, []), *plain[y].get(key, [])]))


# --------------------------------------------------------------------------- history

_cache = {}
_OWN = ("k", "piece", "part", "side", "seg", "retrim", "retrim_at", "retrim_sides", "cutter", "chain_select")     # (what differs from piece to piece)


def result(sc, spec, curves=None, surfs=None):
    """What the run of the history `spec` gives ({"pieces": {(member, piece): surface}, ...}, see _MAKERS), kept for the
    other pieces of the same run."""
    from .surftools import curve_world, surface_world
    if curves is None:
        for n in [*spec["curves"], *spec["surfaces"]]:
            if bpy.data.objects.get(n) is None:
                raise ValueError(f"input {n} is missing")
        curves = [curve_world(bpy.data.objects[n]) for n in spec["curves"]]
        surfs = [surface_world(n) for n in spec["surfaces"]]
    loops = {**spec["loops"], **{n: v for n, v in (spec.get("retrim") or {}).items() if n in spec["loops"]}}
    if "inputs" in spec:                                        # surface edges: with the trims they have now
        from .trimedge import loops_of
        curves = [_line(it) for it in spec["inputs"]]
        loops.update({it[1]: loops_of(bpy.data.objects[it[1]]) or None for it in spec["inputs"] if it[0] == "E"})
    key = json.dumps({k: v for k, v in spec.items() if k not in _OWN and k != "loops"}, sort_keys=True) + json.dumps(loops) \
        + repr((curves, surfs))
    if _cache.get("key") != key:
        from .pointedge import beside
        rn, sc = spec["run"], beside(sc, spec, *curves)
        na = spec.get("n_a", len(surfs))                        # (Symmetric Fillet: then the second set)
        R = Run(sc, curves, surfs[:na], rn["of"], [loops[n] for n in spec["surfaces"][:na]], rn["flags"], angle=SHARP if rn.get("crease") else ANGLE)
        _cache["res"] = _maker(spec["tool"])(sc, R, spec, surfs[na:], [loops[n] for n in spec["surfaces"][na:]])
        _cache["key"] = key
    return _cache["res"]


def _maker(tool):
    from importlib import import_module
    mod = {"PANELGAP": "panelgap", "SYMFILLETLINE": "symfillet", "TUBOFF": "tuboffset", "TUBOFFCOS": "tuboffset"}.get(tool, "fflange")
    return import_module("." + mod, __package__).run_build


def compute_build(sc, spec, curves, surfs):
    """sc_build of one piece of a run: (surface, note, None, cuts for the run's surfaces)."""
    res = result(sc, spec, curves, surfs)
    S = res["pieces"].get((spec["k"], spec.get("piece", spec.get("part", 0))))
    if S is None:
        raise ValueError("this part of the chain has no such surface now")
    return S, res.get("note", ""), None, {"_cuts": res["cuts"]} if spec.get("cutter") or spec.get("cos") else None


def cut(name, loops, cuts):
    """The surface given its trims `loops` again and cut: [(uv line, uv on the part that goes)] or [(uv line, uv line, uv
    between them)]. False when a line does not cross it."""
    from .importing import TRIM_KEY
    from .surfedit import trim_with_uv
    from .tuboffset import cut_strip
    o = bpy.data.objects.get(name)
    if o is None:
        return False
    if loops:
        o[TRIM_KEY] = json.dumps({"loops": loops})
    elif TRIM_KEY in o:
        del o[TRIM_KEY]
    ok = True
    for c in cuts:
        ok = bool(cut_strip(o, *c) if len(c) == 3 else trim_with_uv(o, c[0], c[1], keep_click=False)) and ok
    return ok


def cut_all(spec, retrim, cuts):
    """Cut the run's surfaces (spec "retrim_sides": which of the two cuts of a surface a copy of it takes). The names that were
    not cut."""
    sides, missed = spec.get("retrim_sides") or {}, []
    for name, loops in retrim.items():
        src, side = sides.get(name, [name, 0])
        mine = cuts.get(src, {}).get(side, []) if sides else cuts.get(src, [])
        if not cut(name, loops, mine) or not mine:
            missed.append(name)
    return missed


def make(context, spec, pieces, label):
    """The objects of a run's pieces [(k, key, value, name)] ("piece" or "part"), in the collections of the member's surface."""
    from . import create_cage, rebuild_display, sc
    from .surftools import BUILD_KEY
    res, made = result(sc, spec), []
    for k, key, value, name in pieces:
        S = res["pieces"].get((k, value))
        if S is None:
            continue
        so = bpy.data.objects[spec["surfaces"][spec["run"]["of"][k or 0]]]
        ob = create_cage(name, S, list(so.users_collection))
        rebuild_display(ob)
        ob[BUILD_KEY] = json.dumps({**spec, "k": k, key: value})
        made.append(ob)
    if not made:
        raise ValueError(f"{label}: nothing built")
    return made, res


def members(spec, res):
    """The members that have a piece, in order (Single surface: [None])."""
    ks = {k for k, _p in res["pieces"]}
    return [None] if ks == {None} else sorted(ks)


def record_cuts(ob, names, sides=None):
    """Write the cuts down on the piece that makes them again (history), and cut. The names that were not cut."""
    from . import sc
    from .importing import TRIM_KEY
    from .surftools import BUILD_KEY, retrim_stamp
    spec = json.loads(ob[BUILD_KEY])
    spec["retrim"] = {n: json.loads(bpy.data.objects[n][TRIM_KEY])["loops"] if TRIM_KEY in bpy.data.objects[n] else None for n in names}
    spec["retrim_at"], spec["cutter"] = retrim_stamp(), True
    if sides:
        spec["retrim_sides"] = sides
    ob[BUILD_KEY] = json.dumps(spec)
    return cut_all(spec, spec["retrim"], result(sc, spec)["cuts"])
