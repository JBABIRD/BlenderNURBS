# SPDX-License-Identifier: GPL-3.0-or-later
"""GExtrap (Object Edit palette, after Extend Free; Surfcore's own, there is no such tool in Alias): curves and surfaces made longer or
shorter at a clicked end or edge, several connected edges in one go, by a typed amount (mm), a percentage of themselves, or with the mouse.

Where the edge is clicked decides how: in its middle half evenly, in the quarter next to a free end unevenly, most at that end and nothing
(or Other End %) at the other. Connected edges count as one edge: only the two free ends of the run pull unevenly. A click at a free
corner takes both edges there.

Neighbours that only nearly matched may part when they are carried on. The step then asks in the view whether to connect them (`question`;
the options window: Connect Joints): their side edges are laid on one line, see `closed_joints`. Never without being asked.

`plan` works out the new shapes from the picks (no changes to the file), `write` puts them on the objects; the maths are in gextrapmath.py.
The step in the view shows the result at once; Done runs the operator's `execute`, which the options window runs again."""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import gextrapmath as gm
from .history import Built, keys_of, put_keys
from .meshselect import STEP, _layout_buttons, _overlay, _Step, _view
from .renames import _state_, here, stored

OPPOSITE = {"U0": "U1", "U1": "U0", "V0": "V1", "V1": "V0"}
END_ZONE = 0.25                  # of the edge's length: a click nearer than this to a free end pulls there
JOINT_M = 5e-4                   # edges meet within 0.5 mm
MISSED = 4.0                     # times that: said that they are not taken as connected
LINE_M, WIDEST_M = 5e-7, 5e-3    # connected: 0.0005 mm is what a side may be off the common line; gaps over 5 mm stay open
REACH, CORNER, DRAG = 16.0, 9.0, 4.0        # pixels: a click takes the edge, the corner; a press becomes a drag
PICKED, HOVER, OLD = (1.0, 0.8, 0.1, 1.0), (0.45, 0.85, 1.0, 1.0), (0.6, 0.6, 0.6, 0.8)


# --------------------------------------------------------------------------- the new shapes

def _sc():
    from . import sc
    return sc


def is_curve(pick):
    return pick["e"] in ("0", "1")


def geometry(ob):
    """The world tuple of a curve or surface."""
    from .curveedit import world
    from .surfedit import sworld
    from .curves import is_sc_curve
    return world(ob) if is_sc_curve(ob) else sworld(ob)


def _by_line(f):
    """f(v) worked out once for each different v."""
    def g(v):
        w, back = np.unique(np.asarray(v, dtype=np.float64), return_inverse=True)
        return f(w)[back.ravel()]
    return g


def runs_of(geo, picks, tol):
    """[(run, closed)] of the picked edges, run = [(pick, Grid)] in order, all Grids running the run's way."""
    raw = [gm.turned(geo[p["o"]], p["e"]) for p in picks]
    return [([(picks[i], gm.turned(geo[picks[i]["o"]], picks[i]["e"], True) if flip else raw[i], flip) for i, flip in run], closed)
            for run, closed in gm.runs(raw, [p["o"] for p in picks], tol)]


def place_on(run, k, t):
    """Where the point t (parameter of the k-th edge as the surface has it) lies along a run: 0 .. 1 of its length."""
    L = [gm.edge_length(G) for _p, G, _f in run]
    _p, G, flip = run[k]
    return (sum(L[:k]) + float(gm.edge_length(G, 1.0 - t if flip else t)[0])) / max(sum(L), 1e-300)


def _closed_edge(G):
    P = G.at(1.0, [0.0, 1.0])
    return not gm._clamped(G.kv, G.dv) or float(np.linalg.norm(P[0] - P[1])) <= 1e-6 * max(gm.edge_length(G), 1e-300)


def free_end(run, closed, k, t):
    """The free end of the run a click at t on its k-th edge pulls at: 0, 1, or None in the middle (even)."""
    _p, G, flip = run[k]
    if closed or _closed_edge(G):
        return None
    x = float(gm.edge_length(G, 1.0 - t if flip else t)[0]) / max(gm.edge_length(G), 1e-300)
    return 0 if k == 0 and x < END_ZONE else 1 if k == len(run) - 1 and x > 1.0 - END_ZONE else None


def whole_length(run):
    """What a percentage refers to: the length across the edge through the surface's middle (of a run: the mean along it)."""
    w = np.array([max(gm.edge_length(G), 1e-300) for _p, G, _f in run])
    return float((w * [gm.across(G, 0.5)[0] for _p, G, _f in run]).sum() / w.sum())


def _thin(run, steps, d):
    """Why the edges of a run cannot be moved unevenly by d, where a surface is (almost) without length across the edge at an end; or None."""
    from .units import mm_per_unit
    mm = mm_per_unit()
    for v, ((p, G, _f), step) in ((v, x) for x in zip(run, steps) for v in (0.0, 1.0)):
        try:
            step(np.array([v]))
        except ValueError:
            L = float(gm.across(G, v)[0])
            if L <= 0.01 * gm.across(G, 0.5)[0]:
                return f"{p['o']} comes together almost in a point at that end ({L * mm:.3g} mm across): only evenly (click the edge's middle)"
            if d < 0:
                return f"{p['o']} is only {L * mm:.4g} mm across at that end: {-d * mm:.4g} mm would leave nothing"
    return None


def curve_length(crv):
    return float(gm.across(gm.curve_grid(crv, True), 0.0)[0])


def near_misses(geo, picks, tol):
    """[(name, other name, distance)] of picked edges whose ends lie close together, but too far apart to be one run."""
    out = {}
    for d, i, _a, j, _b in gm.tips_near([gm.turned(geo[p["o"]], p["e"]) for p in picks], [p["o"] for p in picks], tol, MISSED * tol):
        out.setdefault((i, j), (picks[i]["o"], picks[j]["o"], d))
    return list(out.values())


def _past(moves, name, R, u, v):
    """Which parameters (0 .. 1) of the new surface R lie past an edge that was there before."""
    lo, hi = np.array([R[2][R[0]], R[3][R[1]]]), np.array([R[2][-R[0] - 1], R[3][-R[1] - 1]])
    q, past = lo + np.stack([u, v], axis=1) * (hi - lo), np.zeros(len(u), dtype=bool)
    for n, S, N, edge, flip, h, step, _G, _X in reversed(moves):
        if n == name:
            t = gm.uv_turned(N, edge, flip)[0](q)
            t[:, 0] *= 1.0 + (h if h is not None else step(np.clip(t[:, 1], 0.0, 1.0)))
            past |= t[:, 0] > 1.0 + 1e-9
            q = gm.uv_turned(S, edge, flip)[1](t)
    return past


def closed_joints(now, joints, moves, bends, line, widest):
    """The neighbours' side edges laid on one line: ({name: tuple}, what was done). The parameters stay, so trims and curves on surface need no
    change. "moved": how far the surfaces went from where they were (in the old area, past the old edge); "raised": {name: (before, after)}
    with (degree U, V, spans U, V); "left": [(name, name, gap)] too wide; "short": [(name, name, gap)] not closed down to `line`."""
    new, left, short = gm.connect(now, joints, line, widest, bends)
    old_, past_, raised = 0.0, 0.0, {}
    u, v = (q.ravel() for q in np.meshgrid(np.linspace(0.0, 1.0, 33), np.linspace(0.0, 1.0, 33), indexing='ij'))

    def built(S):
        return S[0], S[1], len(np.unique(S[2][S[0]:len(S[2]) - S[0]])) - 1, len(np.unique(S[3][S[1]:len(S[3]) - S[1]])) - 1
    for n, R in new.items():
        S = now[n]
        if R is S:
            continue
        if R[4:6] != S[4:6]:
            raised[n] = built(S), built(R)
        G, Q = gm.turned(S, "U1"), gm.turned(R, "U1").at(u, v)
        d = np.linalg.norm(gm.nearest(G, Q, u, v, 12)[2] - Q, axis=1)
        past = _past(moves, n, S, u, v)
        old_, past_ = max(old_, float(d[~past].max(initial=0.0))), max(past_, float(d[past].max(initial=0.0)))
    return new, {"moved": (old_, past_), "raised": raised, "left": [(joints[j][0], joints[j][3], x) for j, x in left.items()],
                 "short": [(joints[j][0], joints[j][3], x) for j, x in short.items()]}


def plan(geo, picks, amount, percent, spread="EVEN", other=0.0, both=False, equal=False, refine=0, tol=JOINT_M, full=True, connect=None):
    """geo: {name: world tuple}; picks: [{"o": name, "e": "U0" .. or "0" / "1", "t": where along the edge}], the last one of a run says which
    end is pulled. amount: signed length, or None for `percent`. Returns {"new": {name: tuple}, "moves": [(name, old tuple, new tuple,
    edge, flip, step or None, function or None, G, X)], "gain": (least, most), "off": (in the old area, beyond), "joints": [(gap, angle
    before, gap, angle after)], "notes": [..], "connected": None or `closed_joints`' report}. full: the deviations and joints measured.
    connect: None, or (accuracy, widest gap) to lay the neighbours' side edges on one line. ValueError when it cannot be done."""
    from .pointedge import no_way_on
    sc = _sc()
    now, moves, gain, off, joints, notes = dict(geo), [], [], [0.0, 0.0], {}, []

    def by(length):
        return amount if amount is not None else percent * 0.01 * length

    for name, e in dict.fromkeys((p["o"], x) for p in picks if is_curve(p) for x in ((p["e"], "10"[int(p["e"])]) if both else (p["e"],))):
        c = now[name]
        if not gm._clamped(c[1], c[0]):
            raise ValueError(f"{name} is closed and has no end (Detach opens it)")
        d = by(curve_length(geo[name]))
        G = gm.curve_grid(c, e == "1")
        h = float(gm.step_for(G, 0.0, d)[0])
        if d > 0:
            c = sc.curve_extend(c, e == "1", d)
        elif d < 0:
            parts = sc.curve_split(c, 1.0 + h if e == "1" else -h)
            c = parts[0] if e == "1" else parts[1]
        now[name] = c
        gain.append(d)

    edges, missed = [p for p in picks if not is_curve(p)], []
    sides = [edges]
    if both:
        there = {(p["o"], p["e"]) for p in edges}
        sides.append([{**p, "e": OPPOSITE[p["e"]]} for p in edges if (p["o"], OPPOSITE[p["e"]]) not in there])
    for side in sides:
        lengths = {(p["o"], p["e"]): run for run, _c in runs_of(geo, side, tol) for p, _G, _f in run}
        if (amount if amount is not None else percent) > 0:
            points = [p for p in side if no_way_on(geo[p["o"]], p["e"])]
            if points and side is edges:
                raise ValueError(f"{points[0]['o']} {no_way_on(geo[points[0]['o']], points[0]['e'])} (it can only be made shorter)")
            notes += [f"{p['o']} {no_way_on(geo[p['o']], p['e'])}: this side only" for p in points]
            side = [p for p in side if p not in points] if points else side
        if full and side is edges:
            missed = near_misses(geo, side, tol)
        todo, order, waiting = side, {(p["o"], p["e"]): i for i, p in enumerate(side)}, None
        while todo:                                      # one run after the other: two edges of one surface change each other
            if waiting is None:
                waiting = runs_of(now, todo, tol)
            run, closed = waiting.pop(0)
            names = {(p["o"], p["e"]) for p, _G, _f in run}
            last = side[max(order[n] for n in names)]
            todo = [p for p in todo if (p["o"], p["e"]) not in names]
            if {n for n, _e in names} & {p["o"] for p in todo}:
                waiting = None                           # (what is left has to be looked at again)
            Gs = [G for _p, G, _f in run]
            for (p, G, _f) in run:
                if not gm._clamped(G.ku, G.du):
                    raise ValueError(f"{p['o']} is closed across that edge (Detach opens it)")
            d = by(whole_length(lengths[last["o"], last["e"]]))
            ring = closed or len(run) == 1 and _closed_edge(Gs[0])
            open_knots = any(not gm._clamped(G.kv, G.dv) for G in Gs)
            even = spread == "EVEN" or ring
            if ring and spread != "EVEN":
                notes.append("a closed edge has no ends: evenly")
            hs = None
            if even and not (equal and not open_knots):
                hs = gm.even_steps(Gs, d, closed)
                if hs is None:
                    notes.append("the ring's surfaces run at different speeds: the same length everywhere instead")
            if hs is None and open_knots:
                raise ValueError("an edge without ends can only be moved evenly, by itself")
            if hs is not None:
                hs = [0.0 if abs(h) < 1e-15 else h for h in hs]
                new = []
                for (p, G, flip), h in zip(run, hs):
                    S = now[p["o"]]
                    R = gm.even(sc, S, p["e"], h)
                    new.append(gm.turned(R, p["e"], flip))
                    moves.append((p["o"], S, R, p["e"], flip, h, None, G, new[-1]))
                    now[p["o"]] = R
                    gain += gm.grown(G, [0.0, 0.5, 1.0], h).tolist()
            else:
                first = last_ = 1.0
                if not even:
                    k = next(i for i, (p, _G, _f) in enumerate(run) if p is last or (p["o"], p["e"]) == (last["o"], last["e"]))
                    at_end = place_on(run, k, last["t"]) > 0.5
                    if spread == "OTHER":
                        at_end = not at_end
                    first, last_ = (other * 0.01, 1.0) if at_end else (1.0, other * 0.01)
                    for f, (p, G, _f), v in ((first, run[0], 0.0), (last_, run[-1], 1.0)):
                        if f and gm.across(G, v)[0] <= 1e-9 * gm.across(G, 0.5)[0]:
                            raise ValueError(f"{p['o']} comes together in a point at that end: only evenly (click the edge's middle)")
                steps = [_by_line(lambda v, G=G, f=f: gm.step_for(G, v, f(v))) for G, f in zip(Gs, gm.law(Gs, d, first, last_))]
                try:
                    common = float(np.mean([s(np.linspace(0.0, 1.0, 9)).mean() for s in steps]))
                except ValueError as e:
                    raise ValueError(_thin(run, steps, d) or str(e)) from e
                new = []
                for (p, G, flip), step in zip(run, steps):
                    S = now[p["o"]]
                    X = gm.uneven(G, step, common, refine, 6 if full else int(G.H.shape[0] * G.H.shape[1] <= 64))    # (quick during a drag)
                    new.append(X)
                    R = gm.turned_back(X, S, p["e"], flip)
                    moves.append((p["o"], S, R, p["e"], flip, None, step, G, X))
                    now[p["o"]] = R
                    if full:
                        off = [max(a, b) for a, b in zip(off, gm.deviation(G, X, step))]
                gain += [d * first, d * last_]
            for i, j in list(zip(range(len(run) - 1), range(1, len(run)))) + ([(len(run) - 1, 0)] if closed else []):
                (p, _G, f), (q, _H, g) = run[i], run[j]
                a, b = (p["o"], *gm.corner(p["e"], f, 0.5, 1)), (q["o"], *gm.corner(q["e"], g, 0.5, 0))        # (which side of which surface)
                joints.setdefault(frozenset((a, b)), (p["o"], p["e"], f, q["o"], q["e"], g))
    moved, joints = {(m[0], m[3]) for m in moves}, list(joints.values())
    joints = [(*j, ((j[0], OPPOSITE[j[1]]) not in moved, (j[3], OPPOSITE[j[4]]) not in moved)) for j in joints]

    def meet(shapes, j):
        return gm.joint(gm.turned(shapes[j[0]], *j[1:3]), gm.turned(shapes[j[3]], *j[4:6]))
    done, before = None, [meet(geo, j) for j in joints] if full else []
    if connect is not None and joints:
        now, done = closed_joints(now, joints, moves, [b[1] for b in before] if full else None, *connect)
    return {"new": {n: s for n, s in now.items() if s is not geo[n]}, "moves": moves, "gain": (min(gain), max(gain)) if gain else (0.0, 0.0),
            "off": tuple(off), "joints": [b + meet(now, j) for b, j in zip(before, joints)], "notes": notes, "missed": missed,
            "connected": done}


# --------------------------------------------------------------------------- trims and curves on surface

def _cut(loops, step):
    """Trim loops (turned) cut along the new edge u = 1 + step(v) < 1; the part before it."""
    from .trimregions import Regions
    v = np.linspace(0.0, 1.0, 129)
    u = 1.0 + step(v)
    line = [(float(u[0]), -0.5), *zip(u.tolist(), v.tolist()), (float(u[-1]), 1.5)]
    R = Regions(loops, [line], ((0.0, 1.0), (0.0, 1.0)))
    at = [(f, R.sample_uv(f)) for f in R.faces()]
    keep = [f for f, q in at if q[0] < np.interp(q[1], v, u)]
    if not keep:
        raise ValueError("that would leave nothing of the trimmed surface")
    return [[tuple(p) for p in lp] for lp in R.boundary(keep)]


def _piece(a, b):
    """The uv line from a to b (without b) with points added when it is long: it does not stay straight. The borders do."""
    border = any(abs(a[i] - x) < 1e-9 and abs(b[i] - x) < 1e-9 for i, x in ((0, 0.0), (1, 0.0), (1, 1.0)))
    n = 1 if border else max(1, int(np.ceil(np.abs(b - a).max() * 32 - 1e-9)))
    return a + (b - a) * (np.arange(n) / n)[:, None]


def trims_after(ob, snap, S, R, edge, flip, step, G, X):
    """The trims and curves on surface (from `snap`, in S's parameters) for the unevenly moved edge: as surfedit.trims_after_edge_move, but
    the parameters of the new surface R are found by the nearest points."""
    from .importing import TRIM_KEY
    from .surfedit import COS_KEY, STAGES_KEY
    there, _b = gm.uv_turned(S, edge, flip)
    _t, back = gm.uv_turned(R, edge, flip)
    follow = gm.carried(G, X, step)
    longer = float(step(np.linspace(0.0, 1.0, 9)).sum()) > 0

    def conv(loops):
        out = []
        loops = [there(lp) for lp in loops]
        if not longer:
            loops = [np.array(lp) for lp in _cut([[tuple(p) for p in lp] for lp in loops], step)]
        for P in loops:
            edge_u = 1.0 if longer else 1.0 + step(np.clip(P[:, 1], 0.0, 1.0))
            on = np.abs(P[:, 0] - edge_u) <= 1e-7
            runs = on & (np.roll(on, 1) | np.roll(on, -1))
            Q = []
            if runs.any() and not runs.all():            # the boundary's stretch on the old edge lies on the new one
                i = int(np.argmin(runs))
                P, runs = np.roll(P, -i, axis=0), np.roll(runs, -i)
                k = 0
                while k < len(P):
                    j = k
                    while j < len(P) and runs[j] == runs[k]:
                        j += 1
                    if runs[k]:
                        moved = np.column_stack([np.full(j - k, 2.0), P[k:j, 1]])          # (2: on the new edge)
                        Q += [P[k:k + 1], moved, P[j - 1:j]] if longer else [moved]
                    else:
                        Q.append(P[k:j])
                    k = j
                P = np.concatenate(Q)
            elif runs.all():
                P = np.column_stack([np.full(len(P), 2.0), P[:, 1]])
            new = P[:, 0] == 2.0
            parts = [a[None] if na or nb else _piece(a, b) for a, b, na, nb in zip(P, np.roll(P, -1, axis=0), new, np.roll(new, -1))]
            D, flags = np.concatenate(parts), np.concatenate([np.full(len(q), na) for q, na in zip(parts, new)])
            F = np.empty_like(D)
            F[~flags] = np.clip(follow(D[~flags]), 0.0, 1.0)
            F[flags] = np.column_stack([np.ones(int(flags.sum())), D[flags, 1]])
            F = F[~(flags & np.roll(flags, 1) & np.roll(flags, -1))]             # (along the new edge its two ends do)
            F = F[np.abs(F - np.roll(F, 1, axis=0)).max(axis=1) >= 1e-9]
            if len(F) > 2:
                out.append([[float(x) for x in q] for q in back(F)])
        if not out:
            raise ValueError("that would leave nothing of the trimmed surface")
        return out

    def conv_json(s):
        return json.dumps({"loops": conv(json.loads(s)["loops"])}) if s else s
    if snap["trim"]:
        ob[TRIM_KEY] = conv_json(snap["trim"])
    if snap["stages"]:
        try:
            ob[STAGES_KEY] = json.dumps([conv_json(s) for s in json.loads(snap["stages"])])
        except ValueError:                               # an earlier stage the cut empties: Untrim Last cannot go there
            ob[STAGES_KEY] = "[]"
    for name, val in snap["cos"].items():                # (shorter: points past the cut stay off the surface)
        c = bpy.data.objects.get(name)
        if c is not None:
            d = json.loads(val)
            if d.get("uv"):
                d["uv"] = [[float(x) for x in q] for q in back(follow(there([q[:2] for q in d["uv"]])))]
            c[COS_KEY] = json.dumps(d)


def write(made):
    """The planned shapes on the objects, with their trims and curves on surface, and once what is built from them."""
    from . import rebuild_display, to_local
    from .curves import rebuild_display as show_curve, write_curve
    from .degree_ui import write_surface
    from .surfedit import trim_snapshot, trims_after_edge_move
    from .surftools import update_builds_using
    for name, S, R, edge, flip, h, step, G, X in made["moves"]:
        if h == 0.0:
            continue
        ob = bpy.data.objects[name]
        snap = trim_snapshot(ob)
        if not (snap["trim"] or snap["stages"] or snap["cos"]):
            continue
        if h is not None:
            trims_after_edge_move(ob, snap, S, R, edge, h > 0, True)
        else:
            trims_after(ob, snap, S, R, edge, flip, step, G, X)
    for name, new in made["new"].items():
        ob = bpy.data.objects[name]
        if len(new) == 4:
            write_curve(ob, (new[0], list(new[1]), to_local(ob, new[2]), new[3]))
            show_curve(ob)
        else:
            write_surface(ob, (*new[:6], to_local(ob, new[6]), new[7]))
            rebuild_display(ob)
    try:
        update_builds_using(list(made["new"]))
    except Exception as e:                               # history must never break an edit
        print("Surfcore history:", e)


class Kept:
    """The picked objects and the curves on them as they were, to put them back exactly, and what is built from them."""

    def __init__(self):
        self.was, self.geo, self.cos, self.built = {}, {}, {}, Built()
        self.undos = _state_["undos"]

    def renamed(self, names):
        """Objects got other names {old: new}: also in the histories kept here."""
        self.was, self.cos = ({names.get(n, n): stored(keys, names) for n, keys in d.items()} for d in (self.was, self.cos))
        self.geo = {names.get(n, n): g for n, g in self.geo.items()}
        self.built.renamed(names)

    def take(self, ob):
        if ob.name in self.was:
            return
        from .surfedit import trim_snapshot
        self.was[ob.name], self.geo[ob.name] = keys_of(ob), geometry(ob)
        for n in trim_snapshot(ob)["cos"]:
            c = bpy.data.objects[n]
            if n not in self.was:
                self.cos.setdefault(n, keys_of(c))
        self.built.take([ob.name])

    def back(self):
        from .surftools import update_builds_using
        done = []
        for name, keys in {**self.cos, **self.was}.items():
            ob = bpy.data.objects.get(name)
            if ob is not None and put_keys(ob, keys) and name in self.was:
                done.append(name)
        if done:
            try:
                update_builds_using(done)
            except Exception as e:
                print("Surfcore history:", e)
            self.built.back()                            # (with what was changed on it by hand)
        return done


# --------------------------------------------------------------------------- the tool

HIDDEN = {'HIDDEN', 'SKIP_SAVE'}
KEYS = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6", 'SEVEN': "7", 'EIGHT': "8", 'NINE': "9",
        'PERIOD': ".", 'MINUS': "-", 'COMMA': ".", 'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-", **{f"NUMPAD_{i}": str(i) for i in range(10)}}


def said_of(made, mm):
    """The result in words, lengths in mm."""
    a, b = (round(x * mm, 4) + 0.0 for x in made["gain"])
    out = [f"{b if abs(b) > abs(a) else a:+.4f} mm" if abs(a - b) < 5e-5 else f"{a:+.4f} .. {b:+.4f} mm along the edge"]
    if any(m[5] is None for m in made["moves"]):
        d = [x * mm for x in made["off"]]
        out.append(f"off the original surface by up to {d[0]:.4f} mm" + (f" ({d[1]:.4f} mm past the old edge)" if d[1] > max(d[0], 1e-4) else "")
                   if max(d) >= 1e-4 else "less than 0.0001 mm off the original surface")
    if made["joints"]:
        g0, a0, g1, a1 = (max(j[i] for j in made["joints"]) for i in range(4))
        out.append(f"{len(made['joints'])} joint(s): gap {g1 * mm:.4f} mm (was {g0 * mm:.4f}), {a1:.3f} degrees (was {a0:.3f})")
        bent = [(j[1], j[3]) for j in made["joints"] if j[3] > j[1] + 0.05]
        if bent and a1 <= a0 + 0.05:                     # (one that the largest angles do not show)
            out.append(f"at one joint {max(b for _a, b in bent):.3f} degrees (was {max(a for a, _b in bent):.3f})")
    c = made["connected"]
    if c is not None:
        if any(c["moved"]):
            out.append(f"connected: the surfaces moved by up to {c['moved'][0] * mm:.4f} mm" + (
                f" and {c['moved'][1] * mm:.4f} mm past the old edge" if c["moved"][1] else ""))
        for n, (x, y) in c["raised"].items():
            out.append(f"{n}: " + " and ".join(f"{w} {p[0]} x {p[1]} -> {q[0]} x {q[1]}" for w, p, q in (("degree", x[:2], y[:2]), ("spans", x[2:], y[2:]))
                                              if p != q))
        out += [f"{x} and {y} not connected: {d * mm:.2f} mm apart (too far or too much for the joint's length)" for x, y, d in c["left"]]
        out += [f"{x} and {y} connected only down to {d * mm:.4f} mm" for x, y, d in c["short"]]
    out += [f"{x} and {y} lie {d * mm:.2f} mm apart: taken as separate edges" for x, y, d in made["missed"]]
    return ", ".join(out + made["notes"])


def worse(made, mm):
    """Did a joint open or bend?"""
    return any(j[2] * mm > j[0] * mm + 1e-3 or j[3] > j[1] + 0.05 for j in made["joints"])


def grown_gap(made, mm):
    """(before, after) in mm: the widest gap among the joints that opened by the move, or None."""
    more = [(j[0] * mm, j[2] * mm) for j in made["joints"] if j[2] * mm > j[0] * mm + 1e-3]
    return (max(a for a, _b in more), max(b for _a, b in more)) if more else None


def grown_text(gap):
    return f"The gap at the joints grows from {gap[0]:.3f} to {gap[1]:.3f} mm"


class SURFCORE_OT_gextrap(_Step, bpy.types.Operator):
    """GExtrap: make curves and surfaces longer or shorter at a clicked end or edge. Press an edge and drag, or click edges (connected
    ones go as one) and type mm or a percentage. Clicked in the middle: evenly; near a free end: most at that end. Not an Alias tool"""
    bl_idname = "surfcore.gextrap"
    bl_label = "GExtrap"
    bl_options = {'REGISTER', 'UNDO'}

    measure: EnumProperty(name="Measure", default="LENGTH", items=[
        ("LENGTH", "Distance", "By a length, + longer, - shorter"),
        ("PERCENT", "Percentage", "By a percentage of the curve's or surface's own whole length")])
    amount: FloatProperty(name="Distance", default=0.0, unit='LENGTH', description="+ longer, - shorter. Evenly: measured through the surface's "
                          "middle; unevenly: at the pulled end")
    percent: FloatProperty(name="Percentage", default=0.0, min=-99.5, soft_max=100.0, max=1000.0, subtype='PERCENTAGE', options={'SKIP_SAVE'},
                           description="Of the whole length: a curve from end to end, a surface across the clicked edge from the opposite edge "
                                       "through its middle (connected surfaces: their mean). 10 on a 200 mm surface: 20 mm longer, -10: 20 mm shorter")
    spread: EnumProperty(name="Along the Edge", default="EVEN", options={'SKIP_SAVE'}, items=[
        ("EVEN", "Even", "The whole edge; the surface stays exactly on the original one"),
        ("UNEVEN", "More at the Clicked End", "Most at the end nearer to the click, straight down to Other End at the other"),
        ("OTHER", "More at the Other End", "The other way round")])
    other: FloatProperty(name="Other End", default=0.0, min=0.0, max=100.0, subtype='PERCENTAGE', options={'SKIP_SAVE'},
                         description="How much the other end gets, of the distance at the pulled end")
    equal: BoolProperty(name="Same Length Everywhere", default=False, description="Even: every point of the edge moves by the same length. "
                        "Off: the surface is carried on exactly, its lines get a little more or less than the distance")
    both: BoolProperty(name="Both Sides", default=False, description="The opposite edge, or the curve's other end, too: each by the whole amount")
    refine: IntProperty(name="Refine", default=0, min=0, max=3, description="Uneven: 0 keeps degrees and spans; more brings the surface closer to the "
                        "original one by so many degrees along the edge (and as many more knots at each one across it)")
    connect: BoolProperty(name="Connect Joints", default=False, options={'SKIP_SAVE'}, description="Neighbours that only nearly matched: lay "
                          "their side edges on one common line, old area and new, so that no gap is left. Both move as little as that takes; where "
                          "needed they get a higher degree or more spans across the edge")
    duplicate: BoolProperty(name="Duplicate", default=False, description="Work on copies; the objects stay as they are")
    picks: StringProperty(default="", description='[{"o": object, "e": "U0" .. "V1", or "0" / "1" for a curve\'s start / end, "t": 0 .. 1 where '
                          'along the edge it was clicked}, ...]', options=HIDDEN)
    said: StringProperty(default="", options=HIDDEN)
    grew: StringProperty(default="", options=HIDDEN)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        picks = json.loads(self.picks) if self.picks else []
        flat = any(not is_curve(p) for p in picks) or not picks
        col.prop(self, "measure")
        col.prop(self, "amount" if self.measure == "LENGTH" else "percent")
        if flat:
            col.prop(self, "spread")
            col.prop(self, "equal" if self.spread == "EVEN" else "other")
            if self.spread != "EVEN" or self.equal:
                col.prop(self, "refine")
        col.prop(self, "both")
        if self.connect or self.grew or "joint(s)" in self.said:
            if self.grew and not self.connect:
                row = col.row()
                row.alert = True
                row.label(text=self.grew, icon='ERROR')
            col.prop(self, "connect")
        col.prop(self, "duplicate")
        for line in self.said.split(", ") if self.said else ():
            col.label(text=line)

    def planned(self, context, geo, picks, full=True):
        from .units import to_units
        near = tuple(to_units(x, context.scene) for x in (LINE_M, WIDEST_M)) if self.connect and full else None       # (not during a drag)
        return plan(geo, picks, self.amount if self.measure == "LENGTH" else None, self.percent, self.spread, self.other, self.both, self.equal,
                    self.refine, to_units(JOINT_M, context.scene), full, near)

    def execute(self, context):
        from .units import mm_per_unit
        context.view_layer.update()                      # (stale after the options window's undo)
        self.said = self.grew = ""
        picks = [p for p in (json.loads(self.picks) if self.picks else []) if p["o"] in bpy.data.objects]
        if not picks:
            self.report({'INFO'}, "GExtrap: click edges of surfaces or ends of curves in a 3D view")
            return {'CANCELLED'}
        if not (self.amount if self.measure == "LENGTH" else self.percent):
            self.report({'INFO'}, "GExtrap: nothing to do, the amount is 0")
            return {'CANCELLED'}
        names = list(dict.fromkeys(p["o"] for p in picks))
        linked = [n for n in names if bpy.data.objects[n].library is not None]
        if linked and not self.duplicate:
            self.report({'WARNING'}, f"GExtrap: {linked[0]} belongs to a reference file and cannot be changed")
            return {'CANCELLED'}
        try:
            made = self.planned(context, {n: geometry(bpy.data.objects[n]) for n in names}, picks)
        except ValueError as e:
            self.report({'WARNING'}, f"GExtrap: {e}")
            return {'CANCELLED'}
        kept, copies = Kept(), {}
        if self.duplicate:
            from .arrays import duplicate
            copies = {n: duplicate(bpy.data.objects[n]) for n in names}
            made["new"] = {copies[n].name: s for n, s in made["new"].items()}
            made["moves"] = [(copies[m[0]].name, *m[1:]) for m in made["moves"]]
        else:
            for n in names:
                kept.take(bpy.data.objects[n])
        try:
            write(made)
        except ValueError as e:                          # (a trimmed surface of which nothing is left)
            kept.back()
            for o in [x for c in copies.values() for x in (*c.children_recursive, c)]:
                bpy.data.objects.remove(o)
            self.report({'WARNING'}, f"GExtrap: {e}")
            return {'CANCELLED'}
        if copies:
            from .surfedit import _select
            _select(context, list(copies.values()))
        mm = mm_per_unit(context.scene)
        self.said = said_of(made, mm)
        more = "; Refine brings it closer" if made["off"][0] * mm > 0.01 and self.refine < 3 else ""
        gap = grown_gap(made, mm)
        if gap is not None and not self.connect:
            self.grew = grown_text(gap)
            more += "; Connect Joints closes the gap"
        self.report({'WARNING'} if worse(made, mm) else {'INFO'}, f"GExtrap: {len(picks)} edge(s) or end(s){' of copies' if copies else ''}: {self.said}{more}")
        return {'FINISHED'}

    # ----------------------------------------------------------------------- the step in the view

    def invoke(self, context, event):
        from .units import filled
        if filled(self, "amount"):                       # (it belongs to one result)
            self.amount = 0.0
        self.area, self.region = _view(context)
        if bpy.app.background or self.region is None or STEP["op"] is not None:
            return self.execute(context)
        self.mesh, self.hold, self.typed, self.note, self.said, self.grew = "", None, "", "", "", ""
        self.asked, self.answered, self.pending, self.entry, self.lit = "", self.connect, "", None, None
        self.list, self.kept, self.made, self.good = [], Kept(), None, None
        self.over, self.edges, self.stale, self.chain, self.at = None, {}, False, False, None
        self.table = None
        self.first = {(o.parent or o).name if o.get("sc_display") else o.name for o in context.selected_objects}
        if self.amount and not self.properties.is_property_set("measure"):
            self.measure = "LENGTH"
        STEP["op"] = self
        from .prompts import running
        running(self, self.stop)
        _overlay(True)
        self.prompt(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def value(self):
        return self.amount if self.measure == "LENGTH" else self.percent

    def set_value(self, x):
        setattr(self, "amount" if self.measure == "LENGTH" else "percent", x)

    # what is under the mouse
    def outlines(self, context):
        """World polylines of what can be clicked: {name: [(edge, 33 points)]}, those of the last time where the object is the same. Not
        templates, references and what lies on a Reference layer: these cannot be picked."""
        from . import is_surface
        from .curves import is_sc_curve
        from .nametable import objects_by_name
        from .picking import matches
        t, new = np.linspace(0.0, 1.0, 33), {}
        one = np.ones(33)
        uv = {"U0": (0 * one, t), "U1": (one, t), "V0": (t, 0 * one), "V1": (t, one)}
        inner = {"U0": (0.1 * one, t), "U1": (0.9 * one, t), "V0": (t, 0.1 * one), "V1": (t, 0.9 * one)}
        where = [np.concatenate([q[e][i] for q in (uv, inner) for e in OPPOSITE]) for i in (0, 1)]
        with objects_by_name():
            obs = [(ob, is_surface(ob)) for ob in context.visible_objects if (is_surface(ob) or is_sc_curve(ob)) and matches(ob, "OBJECT")]
        for ob, srf in obs:
            key = (tuple(x for r in ob.matrix_world for x in r), ob.get("sc_surface") or ob.get("sc_curve"), hash(tuple(ob.get("sc_cv", ()))))
            old = self.edges.get(ob.name)
            if old is None or old[0] != key:
                try:
                    g = geometry(ob)
                    if srf:
                        P = gm.turned(g, "U1").at(*where).reshape(2, 4, 33, 3)
                        old = (key, [(e, P[0, i], P[1, i]) for i, e in enumerate(OPPOSITE)])
                    else:
                        P = gm.curve_grid(g, True).at(np.linspace(0.0, 1.0, 65), 0.0)
                        old = (key, [("0", P[:33], None), ("1", P[32:], None)] if gm._clamped(g[1], g[0]) else [])
                except (ValueError, KeyError, IndexError, ZeroDivisionError):
                    old = (key, [])
            new[ob.name] = old
        self.edges = new
        return new

    def flat(self, P):
        """Points on the screen (region pixels) and how far in front of the viewer; those behind it are not a number."""
        rv = self.region.data                            # (Four Panes: each has its own)
        M = np.array(rv.perspective_matrix, dtype=np.float64)
        q = np.asarray(P, dtype=np.float64) @ M[:, :3].T + M[:, 3]
        w = np.where(q[..., 3] > 1e-9, q[..., 3], np.nan)
        return np.stack([(q[..., 0] / w + 1.0) * self.region.width / 2.0, (q[..., 1] / w + 1.0) * self.region.height / 2.0], axis=-1), w

    def rows(self):
        """The edges of self.edges as one table: (their (name, edge), their points (n, 33, 3), the lines a little inside, the middles and half sizes of
        their boxes); made again when self.edges is another one."""
        if self.table is None or self.table[0] is not self.edges:
            rows, pts, ins = [], [], []
            for name, (_k, lines) in self.edges.items():
                for e, P, I in lines:
                    rows.append((name, e))
                    pts.append(P)
                    ins.append(P if I is None else I)
            pts = np.stack(pts) if pts else np.zeros((0, 33, 3))
            lo, hi = pts.min(axis=1), pts.max(axis=1)
            self.table = (self.edges, rows, pts, ins, (lo + hi) / 2.0, (hi - lo) / 2.0)
        return self.table[1:]

    def close(self, m, mid, half, radius):
        """Which of the boxes reach on the screen to within `radius` pixels of m (some too many, never one too few): only these edges are worth
        a look at each mouse move."""
        M = np.array(self.region.data.perspective_matrix, dtype=np.float64)
        ok = np.ones(len(mid), bool)
        for row, size, at in ((M[0], self.region.width, m[0]), (M[1], self.region.height, m[1])):
            for h in (row - (2.0 * (at - radius) / size - 1.0) * M[3], (2.0 * (at + radius) / size - 1.0) * M[3] - row):
                ok &= ~(mid @ h[:3] + half @ np.abs(h[:3]) + h[3] < 0.0)
        return np.flatnonzero(ok)

    def find(self, context, mouse, fresh=False):
        """What a click takes: a list of picks (two at a free corner), or []."""
        if fresh or not self.edges:
            self.outlines(context)
            self.stale = False
        scale = context.preferences.system.ui_scale or 1.0
        m = np.asarray(mouse, dtype=np.float64)
        every, all_pts, all_ins, mid, half = self.rows()
        some = self.close(m, mid, half, REACH * scale + 1.0) if every else ()
        if not len(some):
            return []
        rows, pts, ins = [every[j] for j in some], all_pts[some], [all_ins[j] for j in some]
        Q, _w = self.flat(pts)
        A, B = Q[:, :-1], Q[:, 1:]
        AB = B - A
        s = np.clip(((m - A) * AB).sum(axis=2) / np.maximum((AB * AB).sum(axis=2), 1e-12), 0.0, 1.0)
        N = A + AB * s[..., None]
        D = np.linalg.norm(N - m, axis=2)
        D = np.where(np.isfinite(D), D, np.inf)
        i = np.argmin(D, axis=1)
        r = np.arange(len(rows))
        d = D[r, i]
        near = np.flatnonzero(d <= REACH * scale)
        best = None
        for j in near:
            name, e = rows[j]
            t = (i[j] + s[j, i[j]]) / 32.0
            score = d[j] - (3.0 if name in self.first else 0.0)
            if e in "01":                                # a curve: at its end before an edge, along it after one
                end = Q[j, 0 if e == "0" else -1]
                score += -4.0 if np.linalg.norm(end - m) <= 10.0 * scale else 2.0
            else:                                        # two surfaces on one edge: the one on whose side the mouse is
                inner, _w = self.flat(ins[j][i[j]])
                if (inner - N[j, i[j]]) @ (m - N[j, i[j]]) > 0:
                    score -= 2.0
            if best is None or score < best[0]:
                best = (score, name, e, float(t), j)
        if best is None:
            return []
        _s, name, e, t, j = best
        if e in "01":
            return [{"o": name, "e": e, "t": 0.0}]
        reach = min(CORNER * scale, 0.05 * float(np.nansum(np.linalg.norm(AB[j], axis=1))))       # (a short edge keeps its end zones)
        for end in (0, -1):
            if np.linalg.norm(Q[j, end] - m) <= reach:
                P = pts[j][end]
                tol = self.tol(context)
                there = np.flatnonzero(np.linalg.norm(all_pts[:, [0, -1]] - P, axis=2).min(axis=1) <= tol)
                if not any(every[r_][0] != name and every[r_][1] not in ("0", "1") for r_ in there):
                    other = next((x for n, x in (every[r_] for r_ in there) if n == name and x != e and x[0] != e[0]), None)
                    if other is not None:
                        return [{"o": name, "e": e, "t": 0.5}, {"o": name, "e": other, "t": 0.5}]
        return [{"o": name, "e": e, "t": t}]

    def tol(self, context):
        from .units import to_units
        return to_units(JOINT_M, context.scene)

    def shape(self, name):
        return self.kept.geo[name] if name in self.kept.geo else geometry(bpy.data.objects[name])

    def with_chain(self, context, got):
        """The edges that carry a clicked edge on, one after the other (button Chain)."""
        if not self.chain or len(got) != 1 or is_curve(got[0]):
            return got
        tol, out, ends = self.tol(context), list(got), [got[0]]
        while ends:
            p = ends.pop()
            P = self.edges[p["o"]][1]
            mine = next(q for x, q, _i in P if x == p["e"])[[0, -1]]
            for n, (_k, lines) in self.edges.items():
                for e, q, _i in lines:
                    if e in "01" or n == p["o"] or any(o["o"] == n and o["e"] == e for o in out):
                        continue
                    if np.linalg.norm(q[[0, -1]][:, None] - mine[None], axis=2).min() > tol:
                        continue
                    more = {"o": n, "e": e, "t": 0.5}
                    run, _c = runs_of({x["o"]: self.shape(x["o"]) for x in (p, more)}, [p, more], tol)[0]
                    if len(run) == 2 and self.smooth_on(run):
                        out.append(more)
                        ends.append(more)
        return out[1:] + out[:1]                         # (the clicked one last: it says where)

    @staticmethod
    def smooth_on(run):
        """Do two edges go on in the same direction at their joint (within 30 degrees)?"""
        a, b = run[0][1].at(1.0, 1.0, True)[2][0], run[1][1].at(1.0, 0.0, True)[2][0]
        return float(a @ b) > 0.866 * float(np.linalg.norm(a) * np.linalg.norm(b))

    def zone(self, context, picks):
        """(EVEN / UNEVEN, the run, its closed flag, the last pick's number in it) for the last pick."""
        p = picks[-1]
        flat = [q for q in picks if not is_curve(q)]
        for run, closed in runs_of({q["o"]: self.shape(q["o"]) for q in flat}, flat, self.tol(context)):
            for k, (q, _G, _f) in enumerate(run):
                if q is p:
                    return ("EVEN" if free_end(run, closed, k, p["t"]) is None else "UNEVEN"), run, closed, k
        return "EVEN", None, False, 0

    def joined(self, got):
        """The picks with `got` among them, the clicked ones last."""
        new = {(p["o"], p["e"]) for p in got}
        return [p for p in self.list if (p["o"], p["e"]) not in new] + got

    # changes
    def show(self, context):
        """The objects as the picks and the amount give them. False: not possible, they stay as they were shown last."""
        self.note = self.asked = ""
        for p in self.list:
            self.kept.take(bpy.data.objects[p["o"]])
        self.stale = True
        want = (self.measure, self.amount, self.percent)
        if not self.list or not self.value():
            self.kept.back()
            self.made, self.good = None, want
            return True
        try:
            made = self.planned(context, {p["o"]: self.kept.geo[p["o"]] for p in self.list}, self.list, self.hold is None)
            self.kept.back()
            write(made)
        except ValueError as e:
            self.note = str(e)
            if self.good is not None:                    # the last amount that worked
                self.measure, self.amount, self.percent = self.good
                if self.good != want:
                    note = self.note
                    self.good = None
                    self.show(context)
                    self.note = note
                    return False
            self.set_value(0.0)
            self.kept.back()
            self.made = None
            return False
        self.made, self.good = made, want
        if self.hold is None and not self.answered:      # (an answer holds for the rest of this run of the tool)
            from .units import mm_per_unit
            gap = grown_gap(made, mm_per_unit(context.scene))
            self.asked = grown_text(gap) + ". Connect them?" if gap is not None else ""
        return True

    # the question
    def question(self, context, region):
        """The box in the upper middle of the view: ((x, y, w, h), [(button, x, y, w, h)])."""
        import blf
        s = context.preferences.system.ui_scale or 1.0
        blf.size(0, 13 * s)
        w = max(blf.dimensions(0, self.line())[0] + 32 * s, 330 * s)
        x, y, h = (region.width - w) / 2.0, max(region.height - 190 * s, 70 * s), 78 * s
        b = 140 * s
        return (x, y, w, h), [("Connect (C)", x + w / 2.0 - b - 6 * s, y + 10 * s, b, 26 * s), ("Leave (L)", x + w / 2.0 + 6 * s, y + 10 * s, b, 26 * s)]

    def line(self):
        return self.asked + (f"  ({self.pending} waits for this)" if self.pending else "")

    def answer(self, context, connect):
        """Connect or leave; what was waiting for it (Done, Next) goes on."""
        self.connect, self.answered, self.asked, self.typed, self.entry = connect, True, "", "", None
        self.show(context)
        todo, self.pending = self.pending, ""
        return self.press(context, todo) if todo and not self.note else None

    def renamed(self, names):
        """Picked objects got other names: the step goes on with them."""
        for p in {id(p): p for ps in (self.list, self.over or [], self.hold["got"] if self.hold else []) for p in ps}.values():
            p["o"] = names.get(p["o"], p["o"])
        self.kept.renamed(names)
        self.edges, self.first = {names.get(n, n): e for n, e in self.edges.items()}, {names.get(n, n) for n in self.first}

    def restore(self, context):
        self.kept.back()
        self.made = None

    def clear(self):
        self.list, self.kept, self.made, self.good, self.typed, self.hold = [], Kept(), None, None, "", None
        self.asked, self.pending, self.entry = "", "", None
        self.spread = "EVEN"

    def stop(self, context):
        """Another tool was chosen, or Esc: what is not kept yet goes back."""
        self.restore(context)
        self.end(context)

    def done(self, context):
        self.restore(context)
        self.end(context)
        self.picks = json.dumps(self.list)
        return self.execute(context)

    def keep(self, context):
        """Next: this one is done (an undo step of its own), the tool goes on."""
        if not self.list or not self.value():
            return False
        self.restore(context)
        self.picks = json.dumps(self.list)
        if self.execute(context) != {'FINISHED'}:
            self.show(context)
            return False
        bpy.ops.ed.undo_push(message="GExtrap")
        self.clear()
        self.amount = self.percent = 0.0
        self.edges = {}
        return True

    def modal(self, context, event):
        from .prompts import _viewport_at, stopped
        if stopped(self) or STEP["op"] is not self:
            return {'CANCELLED'}
        if not here(lambda: [p["o"] for p in self.list]):                   # deleted or undone meanwhile
            if self.kept.undos == _state_["undos"]:      # (after an undo the others are as they were by that)
                self.kept.back()
            self.clear()
            self.end(context)
            return {'CANCELLED'}
        press = event.value == 'PRESS'
        if self.hold is not None:
            return self.dragging(context, event)
        if event.type == 'ESC' and press:
            if self.typed or self.pending or self.entry is not None:
                if self.entry is not None:               # Other End as it was
                    self.other, self.entry = self.entry, None
                    self.show(context)
                self.typed = self.pending = self.note = ""
                self.prompt(context)
                return {'RUNNING_MODAL'}
            self.stop(context)
            return {'CANCELLED'}
        view = _viewport_at(context, event)
        if view is None or event.alt and event.shift or event.ctrl and event.shift:
            if self.over is not None:
                self.over = self.lit = None
                self.redraw()
            return {'PASS_THROUGH'}
        _win, area, region = view
        m = (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type == 'LEFTMOUSE':
            if press or event.value == 'DOUBLE_CLICK':
                n = self.under(context, area, region, m)
                if n is not None:
                    r = self.press(context, n) if n else None
                    if r is None:
                        self.prompt(context)
                        self.redraw()
                    return r or {'RUNNING_MODAL'}
                self.area, self.region = area, region
                self.pressed(context, event, m)
            return {'RUNNING_MODAL'}
        if event.type == 'MOUSEMOVE':
            on_button = self.under(context, area, region, m) is not None
            self.area, self.region = area, region
            self.hover(context, m, on_button)
            return {'PASS_THROUGH'}
        from .refmove import _mouse_tool
        if event.type == 'RIGHTMOUSE' or event.type == 'MIDDLEMOUSE' and _mouse_tool(context):
            return {'RUNNING_MODAL'}
        if not press:
            return {'PASS_THROUGH'}
        return self.key(context, event)

    def under(self, context, area, region, m):
        """The button at a place of the view, "" on the question's box, or None."""
        if area != self.area:
            return None
        rows = _layout_buttons(context, region, area, self.buttons()[0])
        if self.asked:
            box, two = self.question(context, region)
            rows = [*two, *rows, ("", *box)]
        return next((n for n, x, y, w, h in rows if x <= m[0] <= x + w and y <= m[1] <= y + h), None)

    def hover(self, context, m, on_button=False):
        got = [] if on_button else self.find(context, m, self.stale)
        if [(p["o"], p["e"], round(p["t"], 2)) for p in got] == [(p["o"], p["e"], round(p["t"], 2)) for p in self.over or []] and self.over is not None:
            return
        self.over = got
        self.lit = None if not got or is_curve(got[-1]) else self.zone(context, self.joined(got))[0]
        self.prompt(context)
        self.redraw()

    def pressed(self, context, event, m):
        self.note = self.typed = self.pending = ""
        self.entry = None
        got = self.find(context, m, True)
        if not got:
            self.note = "no edge or curve end there"
        elif event.shift:
            new = {(p["o"], p["e"]) for p in self.with_chain(context, got)}
            self.list = [p for p in self.list if (p["o"], p["e"]) not in new]
            self.show(context)
        else:
            self.hold = {"from": m, "got": self.with_chain(context, got), "drag": None}
        self.prompt(context)
        self.redraw()

    def take(self, context, picks):
        """These picks, spread as the last one was clicked."""
        self.list = picks
        self.spread = self.zone(context, picks)[0]

    def dragging(self, context, event):
        """From a press on an edge to the release: a click picks it, a drag moves it."""
        g = self.hold
        m = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.hold = None
            if g["drag"] is None:
                self.take(context, self.joined(g["got"]))
            self.show(context)                           # (measured in full now)
            self.over = self.lit = None
        elif event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.hold = None
            if g["drag"] is not None:
                self.measure, self.amount, self.percent = g["drag"]["was"]
                self.show(context)
        elif event.type == 'MOUSEMOVE':
            if g["drag"] is None:
                if np.hypot(m[0] - g["from"][0], m[1] - g["from"][1]) < DRAG * (context.preferences.system.ui_scale or 1.0):
                    return {'RUNNING_MODAL'}
                self.grab(context, g)
                if self.hold is None:
                    self.prompt(context)
                    self.redraw()
                    return {'RUNNING_MODAL'}
            d = g["drag"]
            if d is not None:
                self.pull(context, d, m, event.ctrl)
        self.at = m
        self.prompt(context)
        self.redraw()
        return {'RUNNING_MODAL'}

    def grab(self, context, g):
        """The press becomes a drag: the direction in which the grabbed place goes, and how much of the amount it gets."""
        picks = self.joined(g["got"])
        spread, run, _closed, k = self.zone(context, picks)
        new = {(p["o"], p["e"]) for p in picks} != {(p["o"], p["e"]) for p in self.list}
        if self.value() and (new or spread != self.spread or spread == "UNEVEN" and self.ends_differ(context, picks)):
            if self.asked:                               # (the question first)
                self.hold, self.pending = None, "Next"
                return
            hold, self.hold = self.hold, None            # another pull on what is shown: that one is kept, this one starts from it
            if self.keep(context):
                self.outlines(context)
                picks = g["got"] if new else picks
            self.hold = hold
        self.take(context, picks)
        spread, run, _closed, k = self.zone(context, picks)
        p, share = picks[-1], 1.0
        ob = bpy.data.objects[p["o"]]
        self.kept.take(ob)
        if is_curve(p):
            G = gm.curve_grid(self.kept.geo[p["o"]], p["e"] == "1")
            P, X, _y = G.at(1.0, 0.0, True)
            out, whole = X[0] / max(np.linalg.norm(X[0]), 1e-300), curve_length(self.kept.geo[p["o"]])
        else:
            out, whole = np.zeros(3), whole_length(run)
            for q in g["got"] if len(g["got"]) == 2 and g["got"][0]["o"] == g["got"][1]["o"] else [p]:       # a corner goes along both edges' ways
                G = gm.turned(self.kept.geo[q["o"]], q["e"])
                X = G.at(1.0, q["t"], True)[1][0]
                out += X / max(np.linalg.norm(X), 1e-300)
            P = gm.turned(self.kept.geo[p["o"]], p["e"]).at(1.0, p["t"])
            if spread == "UNEVEN":
                x = place_on(run, k, p["t"])
                x = x if x > 0.5 else 1.0 - x
                share = x + (1.0 - x) * self.other * 0.01
        was = (self.measure, self.amount, self.percent)
        g["drag"] = {"p": P[0], "out": out, "share": share, "whole": whole, "was": was, "press": g["from"],
                     "start": self.amount if self.measure == "LENGTH" else self.percent * 0.01 * whole}
        self.typed = ""

    def ends_differ(self, context, picks):
        """Is the clicked end another one than the one pulled so far?"""
        def end(ps):
            _s, run, _c, k = self.zone(context, ps)
            q = run[k]
            x = place_on(run, k, q[0]["t"])
            i = 0 if x < 0.5 else -1
            return run[i][0]["o"], run[i][0]["e"], run[i][2] != (i == 0)
        return end(picks) != end(self.list)

    def pull(self, context, d, m, whole):
        from .extendfree import drag_length
        from .units import mm_per_unit
        rv = self.region.data
        at = np.asarray(d["p"], float) + np.asarray(d["out"], float) * d["start"] * d["share"]          # (where the edge was at the press)
        x = d["start"] + drag_length(d["press"], m, at, d["out"], context, (self.region, rv)) / d["share"]
        if self.measure == "PERCENT":
            x = 100.0 * x / d["whole"]
            self.percent = round(x) if whole else x
        else:
            mm = mm_per_unit(context.scene)
            self.amount = round(x * mm) / mm if whole else x
        self.show(context)

    # keys, buttons, texts
    def key(self, context, event):
        back = event.type == 'BACK_SPACE' or event.type == 'Z' and (event.ctrl or event.oskey)
        char = event.unicode.replace(",", ".") if event.unicode and event.unicode in "0123456789.,-%" else KEYS.get(event.type)
        if event.type.startswith("NUMPAD") and not self.typed and not self.list and self.entry is None:
            char = None                                  # (the number pad turns the view until there is something to type for)
        if event.type in {'RET', 'NUMPAD_ENTER'}:
            if self.entry is not None:
                self.entry, self.typed = None, ""
            elif self.typed and not self.list:
                self.type_in(context)
                self.note = f"{self.words(context)}: now click the edges"
                self.typed = ""
            else:
                return self.press(context, "Done") or {'RUNNING_MODAL'}
        elif self.asked and event.type in {'C', 'L'} and not (event.ctrl or event.alt or event.shift or event.oskey):
            r = self.answer(context, event.type == 'C')
            if r is not None:
                return r
        elif char is not None and not event.ctrl and not event.oskey:
            self.typed, self.pending = self.typed + char, ""
            self.type_in(context)
        elif back and self.typed:
            self.typed = self.typed[:-1]
            self.type_in(context)
        elif back and self.entry is not None:
            self.other = 0.0
            self.show(context)
        elif back and self.value():
            self.set_value(0.0)
            self.show(context)
        elif back and self.list:
            self.list = self.list[:-1]
            self.show(context)
        elif back:
            return {'PASS_THROUGH'}                      # Ctrl+Z: Blender's undo, what Next kept
        elif len(event.type) == 1 and event.type not in "NTF" or event.type in {'DEL', 'TAB', 'SPACE'}:
            return {'RUNNING_MODAL'}                     # (Blender's own commands would change the objects under the step)
        else:
            return {'PASS_THROUGH'}
        self.prompt(context)
        self.redraw()
        return {'RUNNING_MODAL'}

    def type_in(self, context):
        """The typed number at once: mm, or with % a percentage; after the button Other End that end's share."""
        from .units import mm_per_unit
        try:
            x = float(self.typed.rstrip("%") or "0") if self.typed not in {"-", ".", "-.", "%"} else 0.0
        except ValueError:
            self.note = "not a number"
            return
        if not np.isfinite(x):
            return
        if self.entry is not None:
            self.other = min(max(x, 0.0), 100.0)
            if self.other and self.spread == "EVEN":
                self.spread = "UNEVEN"
            self.show(context)
            return
        self.measure = "PERCENT" if "%" in self.typed or self.measure == "PERCENT" else "LENGTH"
        self.set_value(x if self.measure == "PERCENT" else x / mm_per_unit(context.scene))
        self.show(context)

    def buttons(self):
        spread = self.lit or ("EVEN" if self.spread == "EVEN" else "UNEVEN")       # (over an edge: what a press there would do)
        names = [f"Other End {self.other:.4g} %", "Connect Joints", "Chain", "Even", "Uneven", "Same Length", "Refine", "Both", "Percent", "Duplicate",
                 "Next", "Done"]
        on = {n for n, v in ((names[0], self.entry is not None), ("Uneven", spread == "UNEVEN"), ("Even", spread == "EVEN"), ("Both", self.both),
                             ("Percent", self.measure == "PERCENT"), ("Duplicate", self.duplicate), ("Chain", self.chain), ("Same Length", self.equal),
                             ("Refine", self.refine > 0), ("Connect Joints", self.connect), ("Done", bool(self.list and self.value()))) if v}
        return names, on

    def press(self, context, name):
        if name.startswith(("Connect", "Leave")):        # the question's buttons, or the one below to change one's mind
            return self.answer(context, name[0] == "C" and not (name == "Connect Joints" and self.connect))
        self.note = self.typed = self.pending = ""
        if name.startswith("Other End"):
            self.entry = self.other if self.entry is None else None
            return None
        self.entry = None
        if name in {"Done", "Next"}:
            if not self.list or not self.value():
                self.note = "click an edge first" if not self.list else "drag the edge, or type mm or a percentage (5%)"
            elif self.asked:
                self.pending = name
            elif name == "Done":
                return self.done(context)
            else:
                self.keep(context)
            return None
        if name == "Even":
            self.spread = "EVEN"
        elif name == "Uneven":                           # again: the other end
            self.spread = "OTHER" if self.spread == "UNEVEN" else "UNEVEN"
        elif name == "Percent":
            self.to_measure("LENGTH" if self.measure == "PERCENT" else "PERCENT")
        elif name == "Refine":
            self.refine = (self.refine + 1) % 4
        else:
            key = {"Same Length": "equal"}.get(name, name.lower())
            setattr(self, key, not getattr(self, key))
            if key in {"chain", "duplicate"}:
                return None
        self.show(context)
        return None

    def to_measure(self, measure):
        """Distance and percentage of the last pick changed into each other."""
        whole = 0.0
        if self.list:
            p = self.list[-1]
            self.kept.take(bpy.data.objects[p["o"]])
            whole = curve_length(self.kept.geo[p["o"]]) if is_curve(p) else whole_length(self.zone(bpy.context, self.list)[1])
        if measure == "PERCENT":
            self.percent = 100.0 * self.amount / whole if whole else 0.0
        else:
            self.amount = 0.01 * self.percent * whole
        self.measure = measure

    def words(self, context):
        from .units import mm_per_unit
        return f"{self.percent:+.4g} %" if self.measure == "PERCENT" else f"{self.amount * mm_per_unit(context.scene):+.4f} mm"

    def prompt(self, context):
        from .units import mm_per_unit
        over = ""
        if self.over and self.hold is None:
            p = self.over[-1]
            if len(self.over) == 2:
                over = f"{p['o']}: corner, both edges evenly"
            elif is_curve(p):
                over = f"{p['o']}: curve {'end' if p['e'] == '1' else 'start'}"
            else:
                over = f"{p['o']}, edge {p['e']}: " + ("evenly (the middle)" if self.lit == "EVEN"
                                                       else "unevenly, most at this end")
        if self.asked and (self.pending or not self.typed):
            text = f"{self.line()}   C: connect, L: leave"
        elif self.entry is not None:
            text = f"Other End: {self.typed or format(self.other, '.4g')}_ % of the amount at the pulled end (0 .. 100)   Enter: set"
        elif self.typed:
            text = f"{self.typed}_ {'%' if self.measure == 'PERCENT' and '%' not in self.typed else '' if '%' in self.typed else 'mm'}   Enter: done"
        elif not self.list:
            text = "press an edge or a curve's end and drag, or click edges and type mm (20, -5) or a percentage (5%)"
            text = f"{self.words(context)}, click the edges" if self.value() else text
        elif not self.value():
            text = f"{len(self.list)} picked: drag one of them, or type mm or a percentage (5%)   click: more, Shift+click: un-pick"
        else:
            text = f"{self.words(context)}   drag, type, Enter: done   Next: keep and go on   Backspace: back to 0"
            if self.made is not None and self.hold is None:
                text = f"{self.words(context)} ({said_of(self.made, mm_per_unit(context.scene))})   Enter: done"
        context.workspace.status_text_set("GExtrap: " + "   ".join(x for x in (text, f"[{over}]" if over else "", f"({self.note})" if self.note else "", "Esc: cancel") if x))

    def redraw(self):
        from .poi import redraw
        redraw()

    # drawing
    def ticks(self, context, picks, spread, geo):
        """Lines along the edges, and outward from them as long as the place's share of the amount: ([edge points], [(from, direction)])."""
        edges, arrows = [], []
        flat = [p for p in picks if not is_curve(p)]
        for p in picks:
            if is_curve(p):
                P, X, _y = gm.curve_grid(geo(p["o"]), p["e"] == "1").at(1.0, 0.0, True)
                arrows.append((P[0], X[0] / max(np.linalg.norm(X[0]), 1e-300)))
        for run, closed in runs_of({p["o"]: geo(p["o"]) for p in flat}, flat, self.tol(context)) if flat else ():
            total = sum(gm.edge_length(G) for _p, G, _f in run)
            mine = {(p["o"], p["e"]) for p, _G, _f in run}
            last = [p for p in flat if (p["o"], p["e"]) in mine][-1]
            k = next(i for i, r in enumerate(run) if (r[0]["o"], r[0]["e"]) == (last["o"], last["e"]))
            at_end = place_on(run, k, last["t"]) > 0.5
            at_end = at_end != (spread == "OTHER")
            before = 0.0
            for _p, G, _f in run:
                v = np.linspace(0.0, 1.0, 33)
                edges.append(G.at(1.0, v))
                L, n = gm.edge_length(G), max(2, int(round(9 * gm.edge_length(G) / max(total, 1e-300))))
                t = np.linspace(0.0, 1.0, n)
                P, X, _y = G.at(1.0, t, True)
                x = (before + gm.edge_length(G, t)) / max(total, 1e-300)
                x = x if at_end else 1.0 - x
                share = np.ones(n) if spread == "EVEN" or closed else self.other * 0.01 + (1.0 - self.other * 0.01) * x
                arrows += list(zip(P, X / np.maximum(np.linalg.norm(X, axis=1), 1e-300)[:, None] * share[:, None]))
                before += L
        return edges, arrows

    def draw_3d(self):
        from .refmove import _Move
        context = bpy.context
        if context.region is None or context.region_data is None or any(p["o"] not in bpy.data.objects for p in [*self.list, *(self.over or [])]):
            return
        sets = []
        try:
            if self.list:
                if self.value():
                    sets.append((self.list, self.spread, self.kept.geo.get, OLD, False))
                sets.append((self.list, self.spread, lambda n: geometry(bpy.data.objects[n]), PICKED, not self.value()))
            if self.over and self.hold is None:
                got = self.over
                spread = self.zone(context, self.joined(got))[0]
                if spread == "EVEN" or len(self.joined(got)) == 1:
                    sets.append((got, spread, lambda n: geometry(bpy.data.objects[n]), HOVER, True))
                else:
                    sets.append((self.joined(got), spread, lambda n: geometry(bpy.data.objects[n]), HOVER, True))
            rv, W = context.region_data, context.region.width
            M, k = np.array(rv.perspective_matrix), 2.0 / (W * abs(rv.window_matrix[0][0]))
            scale = context.preferences.system.ui_scale or 1.0
            for picks, spread, geo, colour, arrows in sets:
                E, A = self.ticks(context, picks, spread, geo)
                pairs = [q for P in E for a, b in zip(P[:-1], P[1:]) for q in (a, b)]
                if arrows or any(is_curve(p) for p in picks):
                    pairs += [q for p, a in A for q in (p, p + a * 26.0 * scale * k * abs(M[3, :3] @ p + M[3, 3]))]
                _Move.lines(self, pairs, colour)
        except (ValueError, KeyError, IndexError, StopIteration):
            return

    def draw_2d(self, sh):
        if self.asked and bpy.context.region == self.region:
            self.draw_question(sh)
        if self.hold is None or self.hold["drag"] is None or self.at is None or bpy.context.region != self.region:
            return
        import blf
        scale = bpy.context.preferences.system.ui_scale
        blf.size(0, 14 * scale)
        blf.color(0, 1.0, 1.0, 1.0, 1.0)
        blf.position(0, self.at[0] + 18 * scale, self.at[1] + 14 * scale, 0)
        blf.draw(0, self.words(bpy.context) + ("" if self.spread == "EVEN" else " at the pulled end"))


    def draw_question(self, sh):
        import blf
        from gpu_extras.batch import batch_for_shader

        def box(x, y, w, h, colour):
            b = batch_for_shader(sh, 'TRIS', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)]})
            sh.bind()
            sh.uniform_float("color", colour)
            b.draw(sh)
        context = bpy.context
        s = context.preferences.system.ui_scale
        (x, y, w, h), two = self.question(context, context.region)
        edge = 2 * s
        box(x - edge, y - edge, w + 2 * edge, h + 2 * edge, (1.0, 0.55, 0.1, 1.0) if self.pending else (0.95, 0.75, 0.2, 1.0))
        box(x, y, w, h, (0.13, 0.13, 0.14, 0.97))
        blf.size(0, 13 * s)
        blf.color(0, 1.0, 1.0, 1.0, 1.0)
        blf.position(0, x + (w - blf.dimensions(0, self.line())[0]) / 2.0, y + h - 26 * s, 0)
        blf.draw(0, self.line())
        for name, a, b, c, d in two:
            box(a, b, c, d, (0.88, 0.88, 0.88, 1.0))
            tw, th = blf.dimensions(0, name)
            blf.color(0, 0.1, 0.1, 0.1, 1.0)
            blf.position(0, a + (c - tw) / 2.0, b + (d - th) / 2.0 + 1, 0)
            blf.draw(0, name)


def register():
    from .prompts import prepare
    bpy.utils.register_class(prepare(SURFCORE_OT_gextrap))


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_gextrap)
