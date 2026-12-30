# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper's Lamp Visibility, the maths (numpy only, no Blender): the angles of geometric visibility of UN Regulation No. 48 (07 series of amendments)
and of 49 CFR 571.108 (FMVSS 108, S6.4.3 (a)).

Millimetres in the car's frame as in carlines.py: x to the rear, y to the side (+ = right), z up from the ground. A direction is given as longitude (beta,
+ = outwards, away from the centre plane) and latitude (alpha, + = up) with the equator parallel to the ground (2.10.7), from the axis of reference: along the
car to the front or rear, for side markers square to it. The observer is at infinity (5.28.1): all rays of a direction are parallel, from every part of the lit
surface. What lies more than CLEAR mm ahead of the lit surface on such a ray hides it."""
import math

import numpy as np

from .carlines import pausing

CLEAR = 0.5
AREA = 1250.0                       # mm2: 12.5 cm2 (UN R48, 6.5.5.2, 6.9.5.2, 6.10.5.2); 1250 mm2 (FMVSS 108, S6.4.3 (a))
LOW = 750.0                         # UN R48, 5.8.1 and the paragraphs of the lamps
SAMPLES = 200
SMALL = 0.005                       # a part of the lit surface smaller than this counts as nothing
FREE, PARTLY, HIDDEN = 0, 1, 2


class Kind:
    """What a kind of lamp needs. end: F / R / S (side); height: lowest point, highest point, and the highest one where the body's shape forces it; edge: outer
    edge within 400 mm of the car's widest place; between: 600 mm between the inner edges; out, into, up, down: degrees; low: (down, inwards under the H plane)
    allowed below 750 mm; other: the alternative with side markers (45 outwards, 12.5 cm2); us: height of the centre by FMVSS 108, None: not in its table
    here; us_view: its 45 / 45 / 15 / 15 with 1250 mm2; pair: one on each side."""

    def __init__(self, name, para, end, height, edge, between, out, into, up, down, low=(None, None), other=False, us=None, us_view=False, pair=True):
        self.name, self.para, self.end, self.height, self.edge, self.between = name, para, end, height, edge, between
        self.out, self.into, self.up, self.down, self.low, self.other, self.us, self.us_view, self.pair = out, into, up, down, low, other, us, us_view, pair


KINDS = {
    "DIPPED": Kind("Dipped Beam", "6.2", "F", (500, 1200, 1200), True, False, 45, 10, 15, 10, us=(559, 1372)),
    "FRONT_INDICATOR": Kind("Front Indicator", "6.5", "F", (350, 1500, 2100), True, True, 80, 45, 15, 15, (5, 20), True, (381, 2108), True),
    "FRONT_POSITION": Kind("Front Position", "6.9", "F", (250, 1500, 2100), True, False, 80, 45, 15, 15, (5, 20), True, (381, 1829), True),
    "DRL": Kind("Daytime Running", "6.19", "F", (250, 1500, 1500), False, True, 20, 20, 10, 10, us=(0, 1067)),
    "FRONT_FOG": Kind("Front Fog", "6.3", "F", (250, 800, 800), True, False, 45, 10, 5, 5),
    "REAR_INDICATOR": Kind("Rear Indicator", "6.5", "R", (350, 1500, 2100), True, True, 80, 45, 15, 15, (5, 20), True, (381, 2108), True),
    "REAR_POSITION": Kind("Rear Position", "6.10", "R", (350, 1500, 2100), True, False, 80, 45, 15, 15, (5, 20), True, (381, 1829), True),
    "STOP": Kind("Stop", "6.7", "R", (350, 1500, 2100), True, False, 45, 45, 15, 15, (5, 20), False, (381, 1829), True),
    "THIRD_STOP": Kind("Third Stop", "6.7", "R", None, False, False, 10, 10, 10, 5, pair=False),
    "REAR_FOG": Kind("Rear Fog", "6.11", "R", (250, 1000, 1200), False, False, 25, 25, 5, 5, pair=False),
    "REVERSING": Kind("Reversing", "6.4", "R", (250, 1200, 1200), False, False, 45, 45, 15, 5, pair=False),
    "REFLECTOR": Kind("Rear Reflector", "6.14", "R", (250, 900, 1500), True, False, 30, 30, 10, 10, (5, None), us=(381, 1524)),
    "SIDE_MARKER": Kind("Side Marker", "6.18", "S", (250, 1500, 2100), False, False, 45, 30, 10, 10, (5, None), us=(381, 1e9)),
}


# --------------------------------------------------------------------------- directions

class Aim:
    """The directions of a lamp. end F / R / S, side -1 / +1 (y); for side markers `to`: which way the car's nearer end lies (-1 front, +1 rear), outwards is
    then towards that end."""

    def __init__(self, end, side, to=-1):
        if end == "S":
            self.axis, self.out = np.array([0.0, float(side), 0.0]), np.array([float(to), 0.0, 0.0])
        else:
            self.axis, self.out = np.array([-1.0 if end == "F" else 1.0, 0.0, 0.0]), np.array([0.0, float(side), 0.0])

    def way(self, b, a):
        """Unit vectors of longitudes b and latitudes a in degrees."""
        b, a = np.radians(np.asarray(b, float)), np.radians(np.asarray(a, float))
        return (np.cos(a) * np.cos(b))[..., None] * self.axis + (np.cos(a) * np.sin(b))[..., None] * self.out + np.sin(a)[..., None] * np.array([0.0, 0.0, 1.0])


class Angles:
    """The field a lamp has to be seen in, in degrees; into_low: inwards under the H plane."""

    def __init__(self, out, into, up, down, into_low=None):
        self.out, self.into, self.up, self.down, self.into_low = float(out), float(into), float(up), float(down), float(into if into_low is None else into_low)

    def more(self, d):
        return Angles(self.out + d, self.into + d, self.up + d, self.down + d, self.into_low + d)

    def holds(self, b, a):
        e = 1e-9
        into = np.where(np.asarray(a) < -e, self.into_low, self.into)
        return (b <= self.out + e) & (b >= -into - e) & (a <= self.up + e) & (a >= -self.down - e)

    def tuple(self):
        return self.out, self.into, self.up, self.down, self.into_low


def angles_of(kind, rule, centre_z, low=True, marker=False, pair=True):
    """The field for a kind of lamp: (Angles, visible area needed in mm2 or None: nothing may hide any part of it) or None (US: no angles here)."""
    k = KINDS[kind]
    if rule == "US":
        if not k.us_view:
            return None
        return Angles(45, 45, 15, 5 if low and centre_z < LOW else 15), AREA
    out, into = (45, k.into) if marker and k.other else (k.out, k.into)
    if kind == "REVERSING" and pair:
        into = 30
    down, under = k.down, into
    if low and centre_z < LOW:
        down = k.low[0] if k.low[0] is not None else down
        under = k.low[1] if k.low[1] is not None else into
    return Angles(out, into, k.up, down, under), AREA if marker and k.other else None


def _ticks(lo, hi, step, more=()):
    v = {round(float(x), 6) for x in (lo, hi, *more) if lo - 1e-9 <= x <= hi + 1e-9}
    v |= {round(float(x), 6) for x in np.arange(math.ceil(lo / step) * step, hi, step)}
    v = sorted(v)
    return np.array([x for i, x in enumerate(v) if i == 0 or x - v[i - 1] > 1e-6])


def grid(field, reserve, step):
    """(longitudes, latitudes) that hold the field's and the reserve's limits."""
    f = field.more(reserve)
    b = _ticks(-f.into, f.out, step, (-field.into, field.out, -field.into_low, -f.into_low, 0.0))
    a = _ticks(-f.down, f.up, step, (-field.down, field.up, 0.0))
    return b, a


# --------------------------------------------------------------------------- the lit surface

class Lit:
    """A lit surface as points: P (n, 3), N (unit, towards the light), W (mm2; 0: a corner, only looked at for being hidden)."""

    def __init__(self, X, axis, samples=SAMPLES):
        """X: triangles (m, 3, 3)."""
        from .pendulum import _split
        C = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])
        total = 0.5 * np.linalg.norm(C, axis=1).sum()
        if total > 0.0:
            X = _split(X, max(1.0, math.sqrt(3.0 * total / samples)))[0]
        C = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])
        A = 0.5 * np.linalg.norm(C, axis=1)
        X, C, A = X[A > 1e-9], C[A > 1e-9], A[A > 1e-9]
        N = C / np.maximum(2.0 * A, 1e-30)[:, None]
        N = np.where((N @ axis < 0.0)[:, None], -N, N)               # (the side the light goes to)
        mid = X.mean(1)
        self.X = X
        lo, hi = (X.min((0, 1)), X.max((0, 1))) if len(X) else (np.zeros(3), np.zeros(3))
        # corners (one in each small cell), a little inwards
        K = (X + 1e-3 * (mid[:, None] - X)).reshape(-1, 3)
        _u, i = np.unique(np.round(X.reshape(-1, 3) / max(1.0, 0.05 * float(np.linalg.norm(hi - lo)))), axis=0, return_index=True)
        self.P, self.N = np.concatenate([mid, K[i]]), np.concatenate([N, N[i // 3]])
        self.W = np.concatenate([A, np.zeros(len(i))])
        self.lo, self.hi, self.area = lo, hi, float(A.sum())

    def centre(self, axis):
        """The centre of reference, taken as the middle of the outline seen along the axis, at the outermost place there."""
        c = 0.5 * (self.lo + self.hi)
        c[int(np.argmax(np.abs(axis)))] = 0.0
        return c + axis * (self.P @ axis).max()


def view(lit, obstacles, d, cells=2.0e6):
    """The lamp from the direction d (unit, towards the observer): (area seen without the obstacles, area seen, is any part of it hidden, rows of the obstacles'
    triangles that hide it). obstacles: triangles (m, 3, 3)."""
    face = lit.N @ d
    on = face > 1e-4
    w = np.where(on, lit.W * face, 0.0)
    whole = float(w.sum())
    if not on.any() or whole <= 0.0:
        return 0.0, 0.0, False, np.zeros(0, int)
    e1 = np.cross(d, [0.0, 0.0, 1.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(e1, d)
    P = lit.P[on]
    p, h = np.stack([P @ e1, P @ e2], axis=1), P @ d
    T = np.stack([obstacles @ e1, obstacles @ e2], axis=2)          # (m, 3, 2)
    D = obstacles @ d
    lo, hi = T.min(1), T.max(1)
    r = np.flatnonzero((lo < p.max(0)).all(1) & (hi > p.min(0)).all(1) & (D.max(1) > h.min() + CLEAR))
    gone, by = np.zeros(len(p), bool), []
    n = max(1, int(cells / max(len(p), 1)))
    cross = lambda u, v: u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]
    for i in range(0, len(r), n):
        q = r[i:i + n]
        A, B, C = (T[q, j][:, None] for j in range(3))
        x = p[None]
        full = cross(B - A, C - A)[:, 0]
        ok = np.abs(full) > 1e-9
        f = np.where(ok, full, 1.0)[:, None]
        a, b = cross(B - x, C - x) / f, cross(C - x, A - x) / f
        c = 1.0 - a - b
        far = a * D[q, 0][:, None] + b * D[q, 1][:, None] + c * D[q, 2][:, None]
        hit = ok[:, None] & (a >= -1e-9) & (b >= -1e-9) & (c >= -1e-9) & (far > h[None] + CLEAR)
        gone |= hit.any(0)
        by.append(q[hit.any(1)])
    seen = float((w[on] * ~gone).sum())
    return whole, seen, bool(gone.any()), np.concatenate(by) if by else np.zeros(0, int)


def near(X, lit, aim, field):
    """The rows of the triangles X that can lie ahead of the lit surface in the directions of the field."""
    c = 0.5 * (lit.lo + lit.hi)
    size = 0.5 * float(np.linalg.norm(lit.hi - lit.lo))
    m = X.mean(1) - c
    r = np.linalg.norm(X.mean(1)[:, None] - X, axis=2).max(1) + size
    dist = np.linalg.norm(m, axis=1)
    u = m / np.maximum(dist, 1e-9)[:, None]
    room = np.where(dist > r, np.degrees(np.arcsin(np.minimum(r / np.maximum(dist, 1e-9), 1.0))), 180.0)
    a = np.degrees(np.arcsin(np.clip(u[:, 2], -1.0, 1.0)))
    b = np.degrees(np.arctan2(u @ aim.out, u @ aim.axis))
    into = max(field.into, field.into_low)
    off = np.maximum(np.maximum(b - field.out, -into - b), 0.0)
    ok = (a - field.up < room) & (-field.down - a < room)
    # (a circle `room` wide at the latitude a spans asin(sin room / cos a) in longitude, all of it when it holds the pole)
    s = np.sin(np.radians(np.minimum(room, 90.0))) / np.maximum(np.cos(np.radians(np.abs(a))), 1e-9)
    wide = np.where((np.abs(a) + room >= 90.0) | (s >= 1.0), 180.0, np.degrees(np.arcsin(np.minimum(s, 1.0))))
    return np.flatnonzero(ok & (off <= wide + 1e-6))


def state_of(whole, seen, touched, need=None):
    """FREE / PARTLY / HIDDEN of one direction. need: this area is enough (mm2)."""
    if need is not None:
        return FREE if seen >= need else HIDDEN if seen < SMALL * need else PARTLY
    if whole <= 0.0 or seen < SMALL * whole:
        return HIDDEN
    return PARTLY if touched else FREE


@pausing
def look(lit, X, aim, field, need=None, reserve=0.0, step=5.0):
    """The lamp in all directions of its field: dict(b, a (grid lines), states (len(b), len(a); -1: outside), legal (the same shape: in the field without the
    reserve), area, whole, by {row of X: how many directions it hides}, free (out, into, up, down): up to which angle nothing hides it, sideways at the
    lamp's height, up and down straight ahead)."""
    wide = field.more(max(reserve, 0.0) + 30.0)
    wide = Angles(min(wide.out, 120.0), min(wide.into, 120.0), min(wide.up, 89.0), min(wide.down, 89.0), min(wide.into_low, 120.0))
    rows = [np.zeros(0, int)]
    for i in range(0, len(X), 100000):
        rows.append(i + near(X[i:i + 100000], lit, aim, wide))
        yield
    rows = np.concatenate(rows)
    O = X[rows]
    yield
    b, a = grid(field, reserve, step)
    full = field.more(reserve)
    states, legal = np.full((len(b), len(a)), -1), np.zeros((len(b), len(a)), bool)
    area, whole = np.full(states.shape, np.nan), np.full(states.shape, np.nan)
    by = {}
    for i, bi in enumerate(b):
        for j, aj in enumerate(a):
            if not full.holds(bi, aj):
                continue
            t, s, touched, r = view(lit, O, aim.way(bi, aj))
            states[i, j], legal[i, j], area[i, j], whole[i, j] = state_of(t, s, touched, need), field.holds(bi, aj), s, t
            if states[i, j] != FREE and legal[i, j]:
                for q in np.unique(r):
                    by[int(rows[q])] = by.get(int(rows[q]), 0) + 1
            yield

    def edge(which, v):
        """Is the lamp free in the middle of the field's edge `which` when it is moved to v degrees?"""
        q = {"out": (v, 0.0), "into": (-v, 0.0), "up": (0.0, v), "down": (0.0, -v)}[which]
        t, s, touched, _r = view(lit, O, aim.way(*q))
        yield
        return state_of(t, s, touched, need) == FREE
    free = []
    for which, v, most in (("out", field.out, 120.0), ("into", field.into, 90.0), ("up", field.up, 80.0), ("down", field.down, 80.0)):
        lo, hi = (v, min(v + 30.0, most)) if (yield from edge(which, v)) else (0.0, v)
        if lo == v and (yield from edge(which, hi)):
            free.append(hi)
            continue
        while hi - lo > 0.25:
            m = 0.5 * (lo + hi)
            lo, hi = (m, hi) if (yield from edge(which, m)) else (lo, m)
        free.append(lo)
    return {"b": b, "a": a, "states": states, "legal": legal, "area": area, "whole": whole, "by": by, "free": tuple(free)}


# --------------------------------------------------------------------------- where the lamp stands

def place(kind, rule, lit, centre, widest, other=None, stop_top=None, half=None):
    """The checks of the lamp's place: [(text, value in mm, passed, what is asked for)]. widest: |y| of the car's extreme outer edge on that side; other: the
    lit surface of the same kind on the other side (None: taken as mirrored); stop_top: highest point of the stop lamps (third stop); half: half the car's
    width."""
    k, out = KINDS[kind], []
    lo, hi = float(lit.lo[2]), float(lit.hi[2])
    if rule == "US":
        if k.us is not None:
            a, b = k.us
            z = float(centre[2])
            want = f"{a:g} to {b:g}" if a > 0 and b < 1e8 else f"at least {a:g}" if a > 0 else f"at most {b:g}"
            out.append(("Height of the centre", z, a - 0.5 <= z <= b + 0.5, want))
        return out
    if kind == "THIRD_STOP":
        out.append(("Lowest point", lo, lo >= 850.0, "at least 850, or at most 150 below the rear window's lower edge"))
        y = abs(float(centre[1]))
        out.append(("Off the centre plane", y, y <= 1.0, "0; up to 150 only where moving panels force it"))
        if stop_top is not None:
            out.append(("Above the stop lamps", lo - stop_top, lo > stop_top, "above 0"))
        return out
    a, b, forced = k.height
    out.append(("Lowest point", lo, lo >= a, f"at least {a:g}"))
    more = "" if forced == b else f" ({forced:g} where grouped)" if kind == "REAR_FOG" else f" ({forced:g} where the body forces it)"
    out.append(("Highest point", hi, hi <= b, f"at most {b:g}{more}"))
    if k.end == "S":
        return out
    side = 1.0 if centre[1] >= 0 else -1.0
    y = sorted((side * float(lit.lo[1]), side * float(lit.hi[1])))
    if k.edge:
        out.append(("From the car's widest place", widest - y[1], widest - y[1] <= 400.0, "at most 400"))
    if k.between:
        inner = y[0] if other is None else min(-side * float(other.lo[1]), -side * float(other.hi[1]))
        need = 400.0 if half is not None and 2.0 * half < 1300.0 else 600.0
        out.append(("Between the two lamps", y[0] + inner, y[0] + inner >= need, f"at least {need:g}"))
    return out


def gap(a, b):
    """The least distance of two lit surfaces' outlines seen along the car, in mm (their points)."""
    P, Q = a.P[:, 1:], b.P[:, 1:]
    return float(np.sqrt(((P[:, None] - Q[None]) ** 2).sum(2).min()))


def category(distance):
    """UN R48, 6.5.3: the categories of front indicators allowed at this distance from the dipped beam or front fog lamp."""
    return "1, 1a or 1b" if distance >= 40.0 else "1a or 1b" if distance > 20.0 else "1b"
