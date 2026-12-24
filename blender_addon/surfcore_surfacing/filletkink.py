# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Fillet over a sharp ridge inside one surface: the set fillet takes the surface as its smooth parts, so its surfaces end at
the ridge and meet there, as over two floors that meet in a crease. Plain geometry: Alias 2027.1
builds one surface over a ridge of up to 7 degrees and nothing over a steeper one (alias_check/FILLET_RIDGE_2027.md)."""
import numpy as np

SHARP = 1.0                     # degrees: a smaller kink is left to the fit (its report says when that leaves the tolerance)


def kinks(sc, S, limit=SHARP):
    """The parameters inside a surface where it has a ridge sharper than `limit` degrees: (those in U, those in V)."""
    out = []
    for d in (0, 1):
        p, k = S[d], np.asarray(S[2 + d], dtype=np.float64)
        lo, hi = k[p], k[-p - 1]
        o = S[3 - d]
        q = S[1 - d]
        across = o[q] + (o[-q - 1] - o[q]) * np.linspace(0.02, 0.98, 25)
        found = []
        for t in np.unique(k[p + 1:-p - 1]):
            if not lo < t < hi or np.count_nonzero(k == t) < p:
                continue
            e = 1e-7 * (hi - lo)
            N = [np.asarray(sc.surface_eval(S, [(x, float(w)) if d == 0 else (float(w), x) for w in across])[1]) for x in (float(t - e), float(t + e))]
            turn = np.degrees(np.arctan2(np.linalg.norm(np.cross(*N), axis=1), np.einsum("ij,ij->i", *N)))
            if np.isfinite(turn).any() and np.nanmax(turn) > limit:
                found.append(float(t))
        out.append(found)
    return tuple(out)


def _cut(S, d, ts):
    """S cut at the inner knots ts (of full multiplicity) in the direction d: the same parameters, the CVs as they are."""
    p, k, n = S[d], list(S[2 + d]), [S[4], S[5]]
    P = np.asarray(S[6], dtype=np.float64).reshape(*n, 3)
    W = None if S[7] is None else np.asarray(S[7], dtype=np.float64).reshape(n)
    out, first, start = [], 0, k[:p + 1]
    for t in [*ts, None]:
        j = k.index(t) if t is not None else n[d]
        knots = start + [x for x in k[first + p + 1:j]] + ([t] * (p + 1) if t is not None else k[n[d]:])
        at = np.arange(first, j)
        Q, V = np.take(P, at, axis=d), None if W is None else np.take(W, at, axis=d)
        ku, kv = (knots, list(S[3])) if d == 0 else (list(S[2]), knots)
        out.append((S[0], S[1], ku, kv, Q.shape[0], Q.shape[1], [tuple(map(float, x)) for x in Q.reshape(-1, 3)],
                    None if V is None else [float(x) for x in V.ravel()]))
        if t is not None:
            first, start = j + k.count(t) - 1 - p, [t] * (p + 1)
    return out


def _clip(loop, d, lo, hi):
    """A trim loop (uv) cut to lo .. hi in the direction d; [] when nothing of it is left."""
    for bound, sign in ((lo, 1.0), (hi, -1.0)):
        out = []
        for a, b in zip(loop, [*loop[1:], *loop[:1]]):
            x, y = sign * (a[d] - bound), sign * (b[d] - bound)
            if x >= 0:
                out.append(a)
            if x * y < 0:
                s = x / (x - y)
                q = [a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])]
                q[d] = bound
                out.append(tuple(q))
        loop = out
        if len(loop) < 3:
            return []
    span = np.ptp(np.asarray(loop, dtype=np.float64), axis=0)
    return loop if span.min() > 1e-9 else []


def parts(sc, S, loops):
    """The smooth parts of a surface with its trim loops: [(surface, loops)], itself alone when it has no ridge."""
    us, vs = kinks(sc, S)
    out = [(S, loops)]
    for d, ts in ((0, us), (1, vs)):
        if ts:
            out = [(T, [q for q in (_clip(lp, d, T[2 + d][0], T[2 + d][-1]) for lp in ls) if q] if ls else ls, bool(ls))
                   for s, ls in out for T in _cut(s, d, ts)]
            out = [(T, ls) for T, ls, trimmed in out if ls or not trimmed]      # (a part that is trimmed away)
    return out or [(S, loops)]


class Parts:
    """The inputs of a set fillet as their smooth parts, for the core; `back` puts its contact lines on the inputs again."""

    def __init__(self, sc, surfs, na, sides_a, sides_b, loops):
        self.own = ([], [])                                 # the input each part belongs to (its number in its set)
        self.surfs, self.sides, self.loops = ([], []), ([], []), ([], [])
        for i, (S, side, ls) in enumerate(zip(surfs, [*sides_a, *sides_b], loops)):
            b, k = (0, i) if i < na else (1, i - na)
            for T, tl in parts(sc, S, ls):
                self.own[b].append(k)
                self.surfs[b].append(T)
                self.sides[b].append(side)
                self.loops[b].append(tl)

    def back(self, res):
        return [(F, chain, [(on_a, self.own[0 if on_a else 1][i], uv) for on_a, i, uv in contacts]) for F, chain, contacts in res]


def over_ridge(sc, A, B, loops, radii):
    """Does a fillet between two surfaces run over a sharp ridge of one of them, also where that is trimmed away (the fillet runs on
    there)? A ball of one of the radii, on any side."""
    if not any(any(kinks(sc, S)) for S in (A, B)):
        return False
    for ls in ([[], []], loops) if any(loops) else (loops,):
        for fa, fb in ((1.0, 1.0), (-1.0, 1.0), (1.0, -1.0), (-1.0, -1.0)):
            p = Parts(sc, [A, B], 1, [fa], [fb], ls)
            for r in radii:
                try:
                    res = sc.surface_fillet_sets(*p.surfs, *p.sides, "G1_CIRCULAR", r, False, 0.5, 5, 0, 0, 24, 0.0, "MULTIPLE", *p.loops, None)
                except ValueError:
                    continue
                seen = {}
                for _F, chain, contacts in res:
                    for on_a, i, _uv in contacts:
                        seen.setdefault((chain, on_a), set()).add(i)
                if any(len(s) > 1 for s in seen.values()):
                    return True
    return False
