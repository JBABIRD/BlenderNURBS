# SPDX-License-Identifier: GPL-3.0-or-later
"""A fillet built again where an earlier one was. Deleting a trimming fillet leaves its inputs trimmed on the old contact
lines; a new fillet of the same radius has its contact lines exactly on those trim edges (whether a point there counts as
on the surface or not then changes from station to station: the fillet came out as a piece of itself), one of a smaller
radius has them just beyond (refused: "the fillet lies outside the surfaces").

`reopen` moves the run of an input's trim edge that lies along the new contact line, within the fillet's width of it and
parallel to it, to just beyond that line; the fillet then lies on its surfaces and its trim cuts at the new contact line.
Trim edges across the fillet (where it ends) are not touched, nor are trim edges the contact line lies inside of by more
than MARGIN: existing results stay as they were. (Plain geometry; what Alias does with such inputs was not compared.)"""
import json

import numpy as np

PARALLEL = 0.94       # cos 20 degrees: a trim edge closer than this to the contact line's direction runs along it
MARGIN = 1e-3         # how far beyond the contact line the edge is put, as a part of the fillet's width


def reopen(sc, S, loops, uv, reach):
    """The loops of surface S with the run of the outer loop's edge that lies along the contact line `uv` (within `reach`,
    a length, and parallel to it) put just beyond that line; None when nothing has to move."""
    if not loops or len(loops[0]) < 3 or len(uv) < 2 or reach <= 0.0:
        return None
    L = np.asarray(uv, dtype=np.float64)[:, :2]
    L3 = np.asarray(sc.surface_eval(S, [tuple(map(float, p)) for p in L])[0])
    outer = np.asarray(loops[0], dtype=np.float64)[:, :2]
    if np.linalg.norm(outer[0] - outer[-1]) < 1e-12:       # a closing vertex repeated
        outer = outer[:-1]
    n = len(outer)
    P3 = np.asarray(sc.surface_eval(S, [tuple(map(float, p)) for p in outer])[0])
    A, D = L3[:-1], L3[1:] - L3[:-1]
    l2 = np.maximum((D * D).sum(1), 1e-300)
    feet, dist = [], np.empty(n)
    for i, p in enumerate(P3):
        t = ((p - A) * D).sum(1) / l2
        s = np.clip(t, 0.0, 1.0)
        dd = np.linalg.norm(A + D * s[:, None] - p, axis=1)
        j = int(dd.argmin())
        dist[i] = dd[j]
        # past an end of the line: the foot on its extension (all on the end point would run back over the next line's part)
        past = (j == 0 and t[j] < 0.0) or (j == len(l2) - 1 and t[j] > 1.0)
        feet.append((j, float(t[j] if past and l2[j] > 1e-12 * reach * reach else s[j])))
    along = np.zeros(n, dtype=bool)                          # edge i -> i + 1 runs along the contact line
    for i in range(n):
        i2 = (i + 1) % n
        if dist[i] > reach or dist[i2] > reach:
            continue
        e = P3[i2] - P3[i]
        le = float(np.linalg.norm(e))
        if le < 1e-12 * reach:
            continue
        t = D[feet[i][0]] / np.sqrt(l2[feet[i][0]])
        along[i] = abs(float(np.dot(e, t))) / le >= PARALLEL
    if not along.any():
        return None
    x, y = outer[:, 0], outer[:, 1]
    ccw = float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) > 0.0
    (u0, u1), (v0, v1) = (S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])
    h = 1e-6 * max(u1 - u0, v1 - v0)
    new, moved = outer.copy(), False
    for i in range(n):
        k = i if along[i] else (i - 1) % n if along[(i - 1) % n] else None
        if k is None:
            continue
        e = outer[(k + 1) % n] - outer[k]
        out = np.array([e[1], -e[0]]) if ccw else np.array([-e[1], e[0]])     # away from the trimmed region
        ln = float(np.linalg.norm(out))
        if ln < 1e-300:
            continue
        out /= ln
        j, s = feet[i]
        foot = L[j] + (L[j + 1] - L[j]) * s
        a, b = sc.surface_eval(S, [tuple(foot), tuple(foot + h * out)])[0]
        speed = float(np.linalg.norm(np.subtract(b, a))) / h
        if speed < 1e-300:
            continue
        gap = MARGIN * reach / speed
        if float(np.dot(outer[i] - foot, out)) >= gap:      # already beyond the contact line
            continue
        q = foot + gap * out
        new[i] = (min(max(q[0], u0), u1), min(max(q[1], v0), v1))
        moved = True
    if not moved:
        return None
    return [[list(map(float, p)) for p in new]] + [list(lp) for lp in loops[1:]]


def reopen_object(sc, ob, S, uv, reach):
    """`reopen` on the trim of object `ob` (S: its surface in world space), written back. True when it changed."""
    from . import rebuild_display
    from .importing import TRIM_KEY
    if TRIM_KEY not in ob:
        return False
    new = reopen(sc, S, json.loads(ob[TRIM_KEY])["loops"], uv, reach)
    if new is None:
        return False
    ob[TRIM_KEY] = json.dumps({"loops": new})
    rebuild_display(ob)
    return True


def width(sc, A, ua, B, ub):
    """The distance between the middles of two contact lines (a fillet's width there)."""
    pa = sc.surface_eval(A, [tuple(map(float, ua[len(ua) // 2][:2]))])[0][0]
    pb = sc.surface_eval(B, [tuple(map(float, ub[len(ub) // 2][:2]))])[0][0]
    return float(np.linalg.norm(np.subtract(pa, pb)))


def goes_at(sc, ob, S, uv, centre):
    """The uv point that picks the part of input `ob` (S: its surface in world space) its fillet cuts away along the contact
    line `uv`: the foot of the fillet's middle `centre`, as before; where that foot lies off the trimmed surface (e.g. beyond
    an old cut, which left the side to chance), a point just beyond the middle of the contact line on the side of the foot."""
    from .surfedit import _inside, current_loops
    cu, cv, _d = sc.surface_closest(S, tuple(map(float, centre)))
    loops = current_loops(ob)
    if len(uv) < 2 or (_inside((cu, cv), loops[0]) and not any(_inside((cu, cv), h) for h in loops[1:])):
        return cu, cv
    m = len(uv) // 2
    p = np.asarray(uv[m][:2], dtype=np.float64)
    t = np.asarray(uv[min(m + 1, len(uv) - 1)][:2], dtype=np.float64) - np.asarray(uv[max(m - 1, 0)][:2], dtype=np.float64)
    if float(np.linalg.norm(t)) < 1e-300:
        return cu, cv
    n = np.array([-t[1], t[0]]) / float(np.linalg.norm(t))
    if float(np.dot(np.array([cu, cv]) - p, n)) < 0.0:
        n = -n
    h = 1e-6
    a, b = sc.surface_eval(S, [tuple(p), tuple(p + h * n)])[0]
    speed = float(np.linalg.norm(np.subtract(b, a))) / h
    if speed < 1e-300:
        return cu, cv
    step = 0.25 * MARGIN * float(np.linalg.norm(np.subtract(a, centre))) / speed   # within the opened strip (MARGIN x width)
    return tuple(map(float, p + step * n))
