# SPDX-FileCopyrightText: 2026 Surfcore contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blend Curve Edit's magnitudes on any pair of constraints (Relaxed, degree 5), after Alias 2027.1
(alias_check/BLEND_CURVE_2027.md, "One row per CV"). Alias solves the blend in stages, one CV further from both ends each time:
- square f: CV 1 is f times its default distance from the end; the CVs after it are solved again with CV 1 of both ends held;
- circle c (G2 or more): CV 2 moves along the tangent until the second derivative there has gained (c - 1) |C'| (that is (c - 1)
  times a quarter of the first leg with one span, half of it with more); the CVs after it are solved again, 1 and 2 held;
- third handle t (G3 or more): the same with CV 3 and the third derivative (a third of the first leg with two spans,
  half of it with more).
Moving CV i leaves the distance of CV i + 1 from the tangent line as it is (so with c other than 1 the third derivative
no longer matches a curved input, as in Alias); CV 4 (G4) follows the fourth derivative after the circle.
"Solved" means: a CV that an end's continuity holds meets its row along that end's tangent and leaves the tangent line by
the input curve's derivatives; a CV that neither end holds meets its row in every coordinate. The rows depend on the number
of CVs only (a CV that only a G1 or G0 end is beside has its own, FREE)."""
import numpy as np

from .blendg4 import _side, _start_derivatives

# {number of CVs: rows of CV 2, 3, ..} up to the middle; the others are their mirror images
ROWS = {
    6: (
        (0.33173786, -1.02034066, 1.0, -0.19543952, -0.18644677, 0.07048909),
    ),
    7: (
        (1.19543155, -2.04014658, 1.0, 1.31e-06, -0.26657797, 0.20672447, -0.09543278),
        (-0.05154354, 0.25254046, -0.70099692, 1.0, -0.70099692, 0.25254046, -0.05154354),
    ),
    8: (
        (1.42289767, -2.35264572, 1.0, 0.0, 0.0, -0.27815597, 0.42803303, -0.22012896),
        (-0.74949668, 1.73943059, -1.66511374, 1.0, -0.24352816, -0.6496757, 1.28196756, -0.71358387),
    ),
    9: (
        (1.54856, -2.50815017, 1.0, 0.0, 0.0, 0.0, -0.30062894, 0.5855254, -0.32530627),
        (-1.54624078, 3.23877682, -2.55224208, 1.0, 0.0, -0.25268181, -0.13001806, 0.68230014, -0.43989424),
        (-1.75625686, 3.03188212, -1.26341888, -0.51220638, 1.0, -0.51220638, -1.26341888, 3.03188212, -1.75625686),
    ),
    10: (
        (1.63038236, -2.60432082, 1.0, 0.0, 0.0, 0.0, 0.0, -0.30706417, 0.66531461, -0.38431183),
        (-2.22907589, 4.45456773, -3.15738507, 1.0, 0.0, 0.0, -0.1454692, -0.24302728, 0.88162318, -0.56123337),
        (-2.21847746, 3.78212331, -1.486893, -0.70112202, 1.0, -0.41307504, -0.19037977, 0.29952642, 0.09839717,
         -0.1700996),
    ),
}
# {(level here, level at the other end G0 / G1): rows of the CVs that neither end holds}
FREE = {
    (1, 1): {
        2: (0.22370755, -0.71230347, 1.0, -0.96325665, 0.65719088, -0.20533831),
        3: (-0.20533831, 0.65719088, -0.96325665, 1.0, -0.71230347, 0.22370755),
    },
    (3, 1): {
        4: (-0.07885336, 0.15109056, -0.14230093, -0.13997031, 1.0, -1.87531727, 1.08535131),
    },
    (4, 1): {
        5: (-0.00685355, 0.00562426, 0.01318383, -0.04477309, -0.11475325, 1.0, -2.04265813, 1.19022992),
    },
    (1, 0): {
        2: (1.28578408, -2.74663032, 1.0, 0.61991871, 0.31774078, -0.47681325),
        3: (1.12663338, -2.19363573, 0.29780461, 1.0, 0.2479376, -0.47873987),
        4: (5.43864893, -11.03079354, 2.54932245, 4.14092661, 1.0, -2.09810445),
    },
    (2, 0): {
        3: (0.27027504, -0.02673459, -1.1811718, 1.0, 0.29906185, -0.36143049),
        4: (0.31427923, 0.07549334, -1.44035836, 0.72384203, 1.0, -0.67325623),
    },
    (3, 0): {
        4: (-0.54879415, 1.06731741, -0.46476427, -0.73065189, 1.0, -0.21134767, -0.11175943),
        5: (-0.14992675, 0.29288293, -0.08367283, -0.17954884, -0.21774778, 1.0, -0.66198674),
    },
    (4, 0): {
        5: (-0.07946137, 0.05771302, 0.18202046, -0.06089138, -0.70872822, 1.0, 0.0, -0.39065252),
        6: (-0.03554541, 0.02549988, 0.08265569, -0.00789092, -0.2907853, 0.0, 1.0, -0.77393393),
    },
}


# {(higher continuity, lower one, 2 for G0 and G1 too): spans}
SPANS = {(0, 2): 1, (1, 2): 1, (2, 2): 1, (3, 2): 2, (3, 3): 3, (4, 2): 3, (4, 3): 4, (4, 4): 5}


def _row(n, i):
    half = ROWS[n]
    return np.array(half[i - 2]) if i - 2 < len(half) else np.array(half[n - 3 - i])[::-1]


def rows_for(n, la, lb):
    """{i: row} of the CVs 2 .. of a blend with n CVs between continuities la and lb (the last one also when lb is G0)."""
    out = {i: _row(n, i) for i in range(2, n - 2)}
    out.update({i: np.array(r) for i, r in FREE.get((la, lb), {}).items()})
    if (lb, la) in FREE:
        out.update({n - 1 - i: np.array(r)[::-1] for i, r in FREE[lb, la].items()})
    return out


def edited(P, fa, fb, la, lb, ea, eb, rows=None, D=None):
    """The CVs of the default blend `P` (n x 3) with the edits ea / eb of its ends: {"f", "c", "t": magnitudes}. fa / fb: blendg4._side
    of the (turned) inputs. rows, D: another rule than the Uniform one (blendchord): {CV: row} for all inner CVs and the start
    derivatives of the basis seen from each end; the default is then solved first, from `P`."""
    P = np.asarray(P, dtype=np.float64)
    n = len(P)
    if la == lb == 0:
        return P
    own = rows is not None
    if not own:
        rows, D = rows_for(n, la, lb), [_start_derivatives(n - 5)] * 2
    ends = []
    for (p0, t, k, r3, r4), lev, e, at, D_ in ((fa, la, ea, lambda i: i, D[0]), (fb, lb, eb, lambda i: n - 1 - i, D[1])):
        x = np.array([float((P[at(i)] - p0) @ t) for i in range(1, lev + 1)])
        ends.append({"p": p0, "t": t, "k": k, "r3": r3, "r4": r4, "lev": lev, "x": x, "e": e, "at": at, "off": None, "keep": 0, "D": D_})
    L = float(np.linalg.norm(fb[0] - fa[0]))
    held_by = {E["at"](i) for E in ends for i in range(0, E["lev"] + 1)}
    free = [i for i in range(1, n - 1) if i not in held_by]
    held = sorted(held_by)
    F = np.array([rows[i] for i in free]) if free else None

    def build():
        Q = np.zeros((n, 3))
        for E in ends:
            t, k, r3, r4, D = E["t"], E["k"], E["r3"], E["r4"], E["D"]
            q = np.zeros((5, 3))
            for i in range(1, E["lev"] + 1):
                q[i] = E["x"][i - 1] * t
                if E["off"] is not None and i <= E["keep"]:
                    q[i] += E["off"][i]
                elif i >= 2:                      # off the tangent line by the input's derivatives
                    d = D[:, :5] @ q
                    v, v1 = float(d[1] @ t), float(d[2] @ t)
                    v2 = float(d[3] @ t) + v ** 3 * float(k @ k)
                    w = (v * v * k if i == 2 else v ** 3 * r3 + 3 * v * v1 * k if i == 3 else
                         v ** 4 * r4 + 6 * v * v * v1 * r3 + (4 * v * v2 + 3 * v1 * v1) * k)
                    off = (w - d[i]) / D[i, i]
                    q[i] += off - t * float(off @ t)
            E["now"] = [q[i] - t * float(q[i] @ t) for i in range(5)]
            for i in range(E["lev"] + 1):
                Q[E["at"](i)] = E["p"] + q[i]
        if free:
            Q[free] = -np.linalg.solve(F[:, free], F[:, held] @ Q[held])
        return Q

    def solve(first):
        """Newton on the distances of the CVs `first` .. of both ends."""
        un = [(E, i) for E in ends for i in range(first, E["lev"] + 1)]
        if not un:
            return
        eqs = [(rows[E["at"](i)], E["t"], E["p"]) for E, i in un]

        def res():
            Q = build()
            return np.array([r @ ((Q - p) @ t) for r, t, p in eqs])
        h = 1e-5 * L
        for _ in range(60):
            f, J = res(), np.zeros((len(un), len(un)))
            for j, (E, i) in enumerate(un):
                x0 = E["x"][i - 1]
                E["x"][i - 1] = x0 + h
                up = res()
                E["x"][i - 1] = x0 - h
                J[:, j] = (up - res()) / (2 * h)
                E["x"][i - 1] = x0
            step = np.linalg.solve(J, f)
            for (E, i), s in zip(un, step):
                E["x"][i - 1] -= s
            if np.abs(step).max() < 1e-11 * L:
                return
        raise ValueError("no blend found with these magnitudes")

    if own:
        solve(1)
    for E in ends:
        if E["lev"]:
            E["x"][0] *= E["e"]["f"]
    if any(E["lev"] and E["e"]["f"] != 1.0 for E in ends):
        solve(2)
    for i, name in ((2, "c"), (3, "t")):
        build()
        for E in ends:                            # Alias: the offsets of the CVs up to the next one stay as they are
            E["off"], E["keep"] = E["now"], i + 1
        moved = False
        for E in ends:
            if E["lev"] >= i and E["e"][name] != 1.0:
                E["x"][i - 1] += (E["e"][name] - 1.0) * abs(E["x"][0]) * E["D"][1, 1] / E["D"][i, i]
                moved = True
        if moved:
            solve(i + 1)
    Q = build()
    if not np.isfinite(Q).all():
        raise ValueError("no blend found with these magnitudes")
    return Q


def blend(sc, ta, end_a, tb, end_b, level_a, level_b, default, ea, eb):
    """`default` (degree 5, knots, CVs: Alias' blend between the curve tuples ta and tb) with the edits ea / eb, or None
    when it is not one of the measured forms."""
    la, lb = int(level_a[1]), int(level_b[1])
    d, k, P = default
    n = len(P)
    if d != 5 or n != 5 + SPANS[max(la, lb), max(2, min(la, lb))]:
        return None
    return d, k, edited(P, _side(sc, ta, end_a), _side(sc, tb, end_b), la, lb, ea, eb)
