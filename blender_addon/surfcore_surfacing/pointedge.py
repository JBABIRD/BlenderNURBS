# SPDX-License-Identifier: GPL-3.0-or-later
"""Edges at a side of a surface that is closed to a point (a dome's tip): inputs of no length (that side itself, picked as an edge), told by the tools
that need a direction along them, and the surface's normal where an edge or a curve on the surface runs into the point."""
import numpy as np


def is_point(crv):
    """Whether a curve (deg, knots, points, weights) has no length."""
    from .trimedge import _tolerances
    P = np.array(crv[2], dtype=np.float64)
    return float(np.linalg.norm(np.ptp(P, axis=0))) <= 0.1 * _tolerances()[0]


def name_of(item):
    """An input ["C", curve] / ["E", surface, edge] in a message."""
    from .trimedge import label
    return item[1] if item[0] == "C" else f"the {label(item[2])} of {item[1]}"


def points_in(items):
    """Which of the inputs (["C", curve] / ["E", surface, edge]) have no length: their places in the list. An input that is no curve is left to its tool."""
    from .surftools import rail_input_curve
    out = []
    for i, it in enumerate(items):
        try:
            if is_point(rail_input_curve(it)):
                out.append(i)
        except (ValueError, KeyError, StopIteration):
            continue
    return out


def told(op, tool, items, why):
    """Report the inputs of no length among `items`; True when there is one (the tool then stops)."""
    bad = [name_of(items[i]) for i in points_in(items)]
    if bad:
        op.report({'WARNING'}, f"{tool}: {' and '.join(bad)} {'has' if len(bad) == 1 else 'have'} no length{why}")
    return bool(bad)


def tips_of(S):
    """The natural edges of the surface S that are one point: [(edge, the point)]."""
    P = np.array(S[6], dtype=np.float64).reshape(S[4], S[5], 3)
    near = 1e-7 * float(np.linalg.norm(np.ptp(P.reshape(-1, 3), axis=0)))
    rows = (("U0", P[0]), ("U1", P[-1]), ("V0", P[:, 0]), ("V1", P[:, -1]))
    return [(e, R[0]) for e, R in rows if float(np.linalg.norm(np.ptp(R, axis=0))) <= near]


def no_way_on(S, edge):
    """The words for a tool asked to carry S on past `edge` when that edge is one point (it would run through it and open on the other side turned over); None else."""
    return "comes together in a point there, there is no edge to extend" if edge in [e for e, _p in tips_of(S)] else None


def opened(S, R):
    """How far the sides of S that are one point are drawn apart in R, S after a tool that keeps its sides: [(edge, length)], those within the position
    tolerance left out."""
    from .trimedge import _tolerances
    P = np.array(R[6], dtype=np.float64).reshape(R[4], R[5], 3)
    rows = {"U0": P[0], "U1": P[-1], "V0": P[:, 0], "V1": P[:, -1]}
    out = [(e, float(np.linalg.norm(np.ptp(rows[e], axis=0)))) for e, _p in tips_of(S)]
    return [(e, d) for e, d in out if d > _tolerances()[0]]


class Beside:
    """The core `sc` for a tool that goes along `curves` on a surface: where one runs into a side of the surface closed to a point, every parameter along that side is the
    point, and only the one the curve comes in by has the normal the surface has beside it (a cone: another for each line). surface_closest gives that one there."""

    def __init__(self, sc, *curves, near=0.0):
        """near: how far from the point still counts as in it (0: none to speak of; for curves that are only fitted into it)."""
        self._sc, self._curves, self._known, self._near = sc, curves, {}, near

    def __getattr__(self, name):
        return getattr(self._sc, name)

    def _tips(self, S):
        if id(S) not in self._known:
            self._known[id(S)] = (S, tips_of(S))        # (S kept: its id stays its own)
        return self._known[id(S)][1]

    def _held(self, S, p):
        """The sides of S closed to a point that p lies in."""
        tips = self._tips(S)
        if not tips:
            return []
        reach = max(1e-6 * float(np.linalg.norm(np.ptp(np.array(S[6], dtype=np.float64), axis=0))), self._near)
        return [e for e, tip in tips if float(np.linalg.norm(np.asarray(p, dtype=np.float64) - tip)) <= reach]

    def has_point(self, S):
        """Whether one of S's sides is closed to a point."""
        return bool(self._tips(S))

    def in_point(self, S, p):
        """Whether p is a point one of S's sides is closed to."""
        return bool(self._held(S, p))

    def surface_closest(self, S, p):
        u, v, d = self._sc.surface_closest(S, p)
        for e in self._held(S, p):
            c = min(self._curves, key=lambda c: float(np.linalg.norm(np.array(self._sc.curve_closest(c, p)[1]) - p)))
            t, (a, b) = float(self._sc.curve_closest(c, p)[0]), (float(c[1][c[0]]), float(c[1][-c[0] - 1]))
            h = 1e-3 * (b - a) * (1.0 if t < 0.5 * (a + b) else -1.0)
            i = 1 if e[0] == "U" else 0
            x = [self._sc.surface_closest(S, tuple(self._sc.curve_eval(c, t + n * h, 0)[0]))[i] for n in (1.0, 2.0)]
            K = S[3] if i else S[2]
            q = min(max(2.0 * x[0] - x[1], K[S[i]]), K[-S[i] - 1])
            at = (S[2][S[0]] if e == "U0" else S[2][-S[0] - 1]) if i else (S[3][S[1]] if e == "V0" else S[3][-S[1] - 1])
            return (float(at), float(q), d) if i else (float(q), float(at), d)
        return u, v, d


def beside(sc, spec, *curves):
    """Beside for a history with the key "tip" (since 2026-12-27; without it any line's normal in the point, as before)."""
    return Beside(sc, *curves) if spec.get("tip") else sc
