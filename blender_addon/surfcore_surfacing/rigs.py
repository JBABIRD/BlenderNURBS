# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Twist Rig and Bend Rig, after Alias 2027 (their geometric core).

Alias' tool clips: Twist Rig "Twists a surface or collection of surfaces about a single axis curve"; Bend Rig "Bends
selected geometry to conform to a curve that you create; or a continuous sequence of curves"; the axis: "Choose the
X, Y, or Z axis through the middle of the bounding box of the input targets."

Alias' rigs are interactive (twist handles, a bend axis, Commit / Revert of duplicated targets). Here they are tools
with options in the options window, the axis X / Y / Z through the middle of the targets' bounding box; undo plays the
part of Revert. After a Twist Rig from the palette its handles stand in the view (twistman.py: drag, type or slide them,
Shift+click the axis to add one, Delete to remove one). Both move the CVs of the picked surfaces and curves (the shapes
follow as their CVs do, as in any CV deformation):

    Twist Rig   every CV turns about the axis by the angle of the twist handles there (twist_law)
    Bend Rig    the targets' axis is laid onto the picked bend curve (the last picked curve), as Alias 2027.1: a CV
                at length s from the targets' middle along the axis and offset (a, b) across it goes to the curve's
                point at length Slide + s * Scale (Fit Length: the axis' length spread over the whole curve instead) plus
                a along the binormal, b against the normal of the curve's rotation-minimising frame that starts as
                its Frenet frame (a straight start: the normal T x Z)
"""
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

from . import rigrecord

AXES = [("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")]


def _targets(obs):
    from . import is_surface
    from .curves import is_sc_curve
    return [o for o in obs if is_surface(o) or is_sc_curve(o)]


def _world_points(ob):
    from . import is_surface
    from .curves import curve_tuple
    from .surfedit import sworld
    if is_surface(ob):
        return np.array(sworld(ob)[6], dtype=float)
    return np.array(curve_tuple(ob, world=True)[2], dtype=float)


def _write(ob, P):
    from . import is_surface
    from .curves import curve_tuple
    from .curveedit import replace_curve
    from .surfedit import replace_surface, sworld
    pts = [tuple(map(float, p)) for p in P]
    if is_surface(ob):
        s = sworld(ob)
        replace_surface(ob, (*s[:6], pts, s[7]))
    else:
        c = curve_tuple(ob, world=True)
        replace_curve(ob, (c[0], c[1], pts, c[3]))


def bbox(obs):
    P = np.vstack([_world_points(o) for o in obs])
    return P.min(axis=0), P.max(axis=0)


TWIST_START, TWIST_END = 0.1, 0.9       # Alias 2027.1: the inner handles at 10 % / 90 % of the axis
FLAT_K, FREE_K = 20.0 / 3.0, 40.0 / 9.0  # second derivative at an extremum, in rises per squared length (twist_law)


def parse_handles(text):
    """The inner twist handles typed as 'position:angle' pairs (position 0 .. 1 along the axis, angle in degrees),
    separated by commas or spaces: a sorted list of (position, radians); '' gives None (Alias' two, at 10 % and 90 % with
    the angles of the ends), 'none' no inner handle. Raises ValueError on a malformed entry."""
    if not text.strip():
        return None
    if text.strip().lower() == "none":
        return []
    out = []
    for item in text.replace(";", ",").replace(" ", ",").split(","):
        item = item.strip()
        if not item:
            continue
        a, sep, b = item.partition(":")
        if not sep:
            raise ValueError(f"twist handle {item!r}: write position:angle (e.g. 0.5:90)")
        t, ang = float(a), float(b)
        if not 0.0 <= t <= 1.0:
            raise ValueError(f"twist handle {item!r}: the position lies in 0 .. 1")
        if not math.isfinite(ang):
            raise ValueError(f"twist handle {item!r}: the angle is not a finite number")
        out.append((t, math.radians(ang)))
    return sorted(out, key=lambda h: h[0])


def handles_text(inner):
    """The text parse_handles reads back."""
    if inner is None:
        return ""
    return ", ".join(f"{t:.10g}:{math.degrees(a):.10g}" for t, a in inner) or "none"


def all_handles(a0, a1, inner=None):
    """Every handle [(position, angle)]: the two ends and the inner ones (None: Alias' at 0.1 and 0.9)."""
    inner = [(TWIST_START, a0), (TWIST_END, a1)] if inner is None else inner
    return [(0.0, a0), *inner, (1.0, a1)]


def _second_rows(h, n):
    """Second derivatives at the middles of n equal parts of a segment of length h, per Hermite value
    (y, y', y'' at its start, the same at its end) of the quintic."""
    s = (np.arange(n) + 0.5) / n
    p0 = -60 * s + 180 * s ** 2 - 120 * s ** 3
    return np.stack([p0 / h ** 2, (-36 * s + 96 * s ** 2 - 60 * s ** 3) / h, 1 - 9 * s + 18 * s ** 2 - 10 * s ** 3,
                     -p0 / h ** 2, (-24 * s + 84 * s ** 2 - 60 * s ** 3) / h, 3 * s - 12 * s ** 2 + 10 * s ** 3], axis=1)


def _peak(still, rise, h, j, q):
    """The second derivative that segment q asks for at an extremum, in rises per squared length, by the handle j at its other end. An
    ordinary handle there counts by the secants: the steeper it goes on beyond it (b, here a), the less."""
    if still[j]:
        return FLAT_K
    if j in (0, len(still) - 1):
        return FREE_K
    p = j - 1 if q == j else j                                # the segment beyond j
    a, b = abs(rise[q]) / h[q], abs(rise[p]) / h[p]
    return FLAT_K - 8.0 / 3.0 * b / (a + b)


def twist_law(handles):
    """Alias 2027.1's angle between the twist handles (measured 2026-12-17, alias_check/TWIST_RIG_2027.md): a quintic per
    segment, slope and second derivative the same on either side of a handle. [(positions), (Hermite rows: angle, slope,
    second derivative)].

    - A handle beside one with the same angle is flat: slope and second derivative 0.
    - At an extremum the slope is 0 and the second derivative the smaller one its two segments ask for: 20/3 of the rise over
      the squared length towards a flat handle or another extremum, 40/9 towards a free end, between 20/3 and 4 towards an
      ordinary handle (_peak).
    - Everything else gives the least sum of squared second derivatives at the middles of n equal parts of every segment, not
      weighted by their lengths; n = 5 with two segments, 4 with more (measured with three to five).
    - Two handles only: a straight line."""
    H = sorted(((float(t), float(a)) for t, a in handles), key=lambda h: h[0])
    H = [h for i, h in enumerate(H) if i == len(H) - 1 or H[i + 1][0] - h[0] > 1e-9]       # on one place: the last counts
    n = len(H) - 1
    if n < 1:
        return np.array([0.0]), np.array([[H[0][1] if H else 0.0, 0.0, 0.0]])
    tol = 1e-6 * max(1.0, max(abs(a) for _t, a in H))         # (an option keeps single precision)
    flat = [any(0 <= j <= n and abs(H[j][1] - H[i][1]) <= tol for j in (i - 1, i + 1)) for i in range(n + 1)]
    x, y = np.array([h[0] for h in H]), np.array([h[1] for h in H])
    m = len(x)
    X = np.zeros(3 * m)
    X[::3] = y
    known = np.zeros(3 * m, bool)
    known[::3] = True
    rise, h = np.diff(y), np.diff(x)
    still = [flat[i] or 0 < i < m - 1 and rise[i - 1] * rise[i] < 0.0 for i in range(m)]
    for i in range(m):
        if flat[i]:
            known[3 * i + 1:3 * i + 3] = True
        elif 0 < i < m - 1 and rise[i - 1] * rise[i] < 0.0:
            known[3 * i + 1:3 * i + 3] = True
            ask = [_peak(still, rise, h, j, q) * abs(rise[q]) / h[q] ** 2 for j, q in ((i - 1, i - 1), (i + 1, i))]
            X[3 * i + 2] = -math.copysign(min(ask), rise[i - 1])
    if not known.all():
        parts = 5 if n < 3 else 4
        R = np.zeros((parts * (m - 1), 3 * m))
        for q in range(m - 1):
            R[parts * q:parts * (q + 1), 3 * q:3 * q + 6] = _second_rows(h[q], parts)
        X[~known] = np.linalg.lstsq(R[:, ~known], -R[:, known] @ X[known], rcond=None)[0]
    return x, X.reshape(m, 3)


def angle_profile(t, handles, law=None):
    """The twist angle at the positions t (0 .. 1 along the axis) for all the handles [(position, angle)] (twist_law)."""
    x, N = law or twist_law(handles)
    t = np.asarray(t, dtype=float)
    out = np.where(t <= x[0], N[0, 0], N[-1, 0])
    if len(x) > 1:
        q = np.clip(np.searchsorted(x, t, side="right") - 1, 0, len(x) - 2)
        h = np.diff(x)[q]
        s = np.clip((t - x[q]) / h, 0.0, 1.0)
        a, b = N[q], N[q + 1]
        s3, s4, s5 = s ** 3, s ** 4, s ** 5
        e = 10 * s3 - 15 * s4 + 6 * s5
        v = (a[..., 0] + (b[..., 0] - a[..., 0]) * e + a[..., 1] * h * (s - 6 * s3 + 8 * s4 - 3 * s5)
             + b[..., 1] * h * (-4 * s3 + 7 * s4 - 3 * s5) + a[..., 2] * h ** 2 * (s ** 2 - 3 * s3 + 3 * s4 - s5) / 2
             + b[..., 2] * h ** 2 * (s3 - 2 * s4 + s5) / 2)
        out = np.where((t >= x[0]) & (t <= x[-1]), v, out)
    return out if out.ndim else float(out)


def twist_points(P, axis, lo, hi, handles):
    """Points turned about the axis line (through the box middle) by the angles of all the twist handles along it."""
    k = "XYZ".index(axis)
    i, j = [(1, 2), (2, 0), (0, 1)][k]               # right-handed about the axis
    c = (lo + hi) / 2
    span = (hi[k] - lo[k]) or 1.0
    out = P.copy()
    a = angle_profile(np.clip((P[:, k] - lo[k]) / span, 0.0, 1.0), handles)
    ca, sa = np.cos(a), np.sin(a)
    di, dj = P[:, i] - c[i], P[:, j] - c[j]
    out[:, i] = c[i] + ca * di - sa * dj
    out[:, j] = c[j] + sa * di + ca * dj
    return out


def twist_about_curve(P, crv, handles, frames=None):
    """Points turned about the axis curve crv: each about the tangent at its closest curve point, by the angle of the twist
    handles at that point's share of the curve's length (Alias 2027.1 within 0.0023 mm)."""
    L, C, T = frames or _curve_frames(crv, 4000)
    law = twist_law(handles)
    P = np.asarray(P, dtype=float)
    seg = C[1:] - C[:-1]
    ln2 = (seg * seg).sum(1)
    ln2 = np.where(ln2 > 0, ln2, 1.0)
    along0 = (C[:-1] * seg).sum(1)
    out = np.empty_like(P)
    for m in range(0, len(P), 256):
        p = P[m:m + 256]
        f = np.clip((p @ seg.T - along0) / ln2, 0.0, 1.0)
        dist = sum((C[:-1, i] + seg[:, i] * f - p[:, i:i + 1]) ** 2 for i in range(3))
        q = dist.argmin(axis=1)
        f = f[np.arange(len(p)), q]
        foot = C[q] + seg[q] * f[:, None]
        t_ = T[q] + (T[q + 1] - T[q]) * f[:, None]
        t_ /= np.linalg.norm(t_, axis=1, keepdims=True)
        sv = L[q] + (L[q + 1] - L[q]) * f
        a = np.asarray(angle_profile(sv / L[-1] if L[-1] > 0 else 0.0 * sv, handles, law), dtype=float)[:, None]
        r = p - foot
        out[m:m + 256] = foot + r * np.cos(a) + np.cross(t_, r) * np.sin(a) + t_ * (t_ * r).sum(1, keepdims=True) * (1 - np.cos(a))
    return out


def _curve_frames(crv, n=400):
    """Arc-length table of a world curve: lengths, points, unit tangents (where the curve stands still, as with CVs on one place at an
    end: the next place's). ValueError for a curve of no length."""
    import sys
    sc = sys.modules[__package__].sc
    res = sc.curve_samples(crv, max(8, n // max(1, len(crv[1]) - 2 * crv[0] - 1)), 0.0, 1.0, False)
    us = [r[0] for r in res]
    P = np.array([r[1] for r in res], dtype=float)
    T = np.array([sc.curve_eval(crv, float(u), 1)[1] for u in us], dtype=float)
    L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    ln = np.linalg.norm(T, axis=1)
    ok = np.flatnonzero(ln > 1e-9 * ln.max())
    if not len(ok) or not L[-1] > 1e-12 * max(1e-12, float(np.abs(P).max())):
        raise ValueError("the curve has no length")
    if len(ok) < len(T):
        i = np.arange(len(T))
        after = np.minimum(np.searchsorted(ok, i), len(ok) - 1)
        T, ln = T[ok[after]], ln[ok[after]]
    T /= ln[:, None]
    return L, P, T


def _start_binormal(crv, t0):
    """The Frenet binormal at the curve's start (T x N); where the curve starts straight, T x (T x Z) (Alias 2027.1:
    a straight bend axis along X stands a strip in X-Y up with its +Y side at -Z); Y in place of Z for a vertical
    start."""
    import sys
    sc = sys.modules[__package__].sc
    k0, k1 = crv[1][crv[0]], crv[1][len(crv[1]) - crv[0] - 1]
    d = [np.array(v, dtype=float) for v in sc.curve_eval(crv, float(k0), 2)]
    size = float(np.ptp(np.array(crv[2], dtype=float), axis=0).max())
    for f in (1e-3, 1e-2, 0.1):                      # CVs on one place at the start: the curve just after it
        if np.linalg.norm(d[1]) * (k1 - k0) > 1e-9 * size:
            break
        d = [np.array(v, dtype=float) for v in sc.curve_eval(crv, float(k0 + f * (k1 - k0)), 2)]
    t = t0 / np.linalg.norm(t0)
    n = d[2] - (d[2] @ t) * t
    if np.linalg.norm(n) <= 1e-9 * max(1e-300, float(d[1] @ d[1])):
        up = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.999 else np.array([0.0, 1.0, 0.0])
        n = np.cross(t, up)
    n /= np.linalg.norm(n)
    return np.cross(t, n)


_frames = {}                                    # {bend curve: _bend_frames}: the same for every target and every part of its fit


def _bend_frames(crv):
    """Along the bend curve: lengths, points, tangents and the two directions across."""
    key = crv[0], tuple(crv[1]), tuple(map(tuple, crv[2])), None if crv[3] is None else tuple(crv[3])
    if key in _frames:
        return _frames[key]
    L, C, T = _curve_frames(crv, 4000)                # fine: the lengths along it within ~1e-4 mm
    # the frame at the start, as Alias 2027.1's Bend Rig: the first cross direction along the curve's Frenet binormal
    # there (a straight start: along T x (T x Z)), the second against its normal; then carried rotation-minimising
    N = [_start_binormal(crv, T[0])]
    for a, b in zip(T[:-1], T[1:]):                  # parallel transport (double reflection would do the same)
        N.append(_rotate_between(a, b, N[-1]))
    N = np.array(N)
    N -= (N * T).sum(axis=1, keepdims=True) * T
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    out = L, C, T, N, np.cross(T, N)
    for x in out:
        x.flags.writeable = False
    while len(_frames) > 3:
        _frames.pop(next(iter(_frames)))
    _frames[key] = out
    return out


def bend_points(P, axis, lo, hi, crv, fit_length=False, slide=0.0, rotate=0.0, scale=1.0, width=1.0):
    """Points of targets laid along `axis` bent onto the world curve `crv` (see the module docstring); `slide`: where
    the targets' middle goes along the curve (its length from the start; Fit Length off); before that they are
    stretched about their middle by scale along the axis, by width across it, and turned about it by rotate (radians)."""
    k = "XYZ".index(axis)
    i, j = [(1, 2), (2, 0), (0, 1)][k]
    c = (lo + hi) / 2
    if rotate or scale != 1.0 or width != 1.0:
        D, (cr, sr) = P - c, (math.cos(rotate), math.sin(rotate))
        Q = scale * D
        Q[:, i], Q[:, j] = width * (cr * D[:, i] - sr * D[:, j]), width * (sr * D[:, i] + cr * D[:, j])
        P, lo, hi = c + Q, c + scale * (lo - c), c + scale * (hi - c)
    L, C, T, N, B = _bend_frames(crv)
    length = (hi[k] - lo[k]) or 1.0
    if fit_length:
        s = (P[:, k] - lo[k]) * (L[-1] / length)
    else:
        s = float(slide) + (P[:, k] - c[k])
    out = np.empty_like(P)
    for m, (sv, p) in enumerate(zip(s, P)):
        q = int(np.clip(np.searchsorted(L, sv) - 1, 0, len(L) - 2))
        f = 0.0 if L[q + 1] == L[q] else (sv - L[q]) / (L[q + 1] - L[q])
        if sv > L[-1]:                               # beyond the curve's end: straight on along its end tangent
            base, t_, n_, b_ = C[-1] + T[-1] * (sv - L[-1]), T[-1], N[-1], B[-1]
        elif sv < 0:
            base, t_, n_, b_ = C[0] + T[0] * sv, T[0], N[0], B[0]
        else:
            base = C[q] + (C[q + 1] - C[q]) * f
            n_, b_ = N[q] + (N[q + 1] - N[q]) * f, B[q] + (B[q + 1] - B[q]) * f
        out[m] = base + n_ * (p[i] - c[i]) + b_ * (p[j] - c[j])
    return out


def bend_path(context, bend):
    """The bend curve with the curves joined end to end and tangent with it (Alias' sequence of bend curves), as one
    world curve running in the picked curve's direction; and how many curves it holds."""
    import sys
    from .curveedit import world
    from .curves import reverse_curve
    from .trimtool import chain_of
    sc = sys.modules[__package__].sc
    cur = world(bend)
    rest = [world(o) for o in chain_of(context, bend)]
    n = 1

    def ends(c):
        a, b = c[1][c[0]], c[1][-c[0] - 1]
        return np.array(sc.curve_eval(c, a, 0)[0]), np.array(sc.curve_eval(c, b, 0)[0])
    while rest:
        e0, e1 = ends(cur)
        size = float(np.linalg.norm(e1 - e0)) or 1.0
        for i, c in enumerate(rest):
            f0, f1 = ends(c)
            if min(np.linalg.norm(x - y) for x in (e0, e1) for y in (f0, f1)) <= 1e-4 * size:
                cur = sc.curve_join(cur, c)[0]
                rest.pop(i)
                n += 1
                break
        else:
            break
    if n > 1:                                   # keep the picked curve's direction
        b0, b1 = ends(world(bend))
        t0 = sc.curve_closest(cur, tuple(map(float, b0)))[0]
        t1 = sc.curve_closest(cur, tuple(map(float, b1)))[0]
        if t0 > t1:
            cur = reverse_curve(cur)
    return cur, n


def _rotate_between(a, b, v):
    """v turned by the rotation that takes the unit vector a to the unit vector b (about a x b)."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    ax = np.cross(a, b)
    s, cth = np.linalg.norm(ax), float(a @ b)
    if s < 1e-12:
        return v.copy() if cth > 0 else -v
    ax /= s
    ang = math.atan2(s, cth)
    return v * math.cos(ang) + np.cross(ax, v) * math.sin(ang) + ax * (ax @ v) * (1 - math.cos(ang))


def _chain_set(context, bend):
    from .trimtool import chain_of
    return set(chain_of(context, bend))


class _Rig:
    axis: EnumProperty(name="Axis", items=AXES, default="X",
                       description="Alias: the X, Y or Z axis through the middle of the targets' bounding box")
    min_degree_u: IntProperty(name="Minimum Degree U", default=3, min=1, max=9,
                              description="Alias' NURBS Control: targets of lower degree are raised to it (exact) and "
                                          "refitted through their moved points; all four minimums 1: only the CVs "
                                          "move (Alias' default is not known)")
    min_degree_v: IntProperty(name="Minimum Degree V", default=3, min=1, max=9)
    min_spans_u: IntProperty(name="Minimum Spans U", default=3, min=1, max=64,
                             description="Alias' NURBS Control: every span of the targets is split evenly into the "
                                         "fewest equal parts giving at least this many (Alias 2027.1's Twist Rig: 3)")
    min_spans_v: IntProperty(name="Minimum Spans V", default=3, min=1, max=64)
    sc_again: rigrecord.again_property()                # Query Edit: a target of the rig that is opened again

    def _again(self):
        """(targets, their (kind, tuple) before the rig, shared) when Query Edit opened it again, else None."""
        return rigrecord.load(self.sc_again) if self.sc_again else None

    def _fit(self):
        """(min degree, min spans), or None for the CVs-only mode (all four 1); spans 0: by the twist (twist_fit)."""
        md, ms = (self.min_degree_u, self.min_degree_v), (self.min_spans_u, self.min_spans_v)
        return None if md == (1, 1) and ms == (1, 1) else (md, ms)


def refined(bases, fit):
    """The targets' (kind, world tuple) raised and split to the minimums: the shapes stay."""
    import sys
    from .conformrig import refine_curve, refine_surface
    sc = sys.modules[__package__].sc
    return [(kind, refine_surface(sc, tuple(T), *fit) if kind == "S" else refine_curve(sc, tuple(T), fit[0][0], fit[1][0]))
            for kind, T in bases]


def bases_of(obs):
    from .latticerig import _tuple_of
    return [_tuple_of(o) for o in obs]


def twist_fit(fit, handles):
    """Minimum spans 0 (automatic): one per 30 degrees of twist, as Alias 2027.1 (2 spans at 45, 3 at 90, 4 at 120)."""
    if fit is None:
        return None
    a = [h[1] for h in handles]
    auto = max(1, math.ceil(math.degrees(max(a) - min(a)) / 30.0 - 1e-6))
    return fit[0], tuple(n or min(auto, 64) for n in fit[1])


def move_targets(obs, fn, fits=None):
    """Move the targets by the point map fn: their CVs (fits None), or refitted through moved points
    (fits: their refined (kind, tuple) from refined())."""
    if fits is None:
        for o in obs:
            _write(o, fn(_world_points(o)))
        return
    import sys
    from .conformrig import mapped_curve, mapped_surface
    from .latticerig import _write_tuple
    sc = sys.modules[__package__].sc
    for o, (kind, T) in zip(obs, fits):
        C = mapped_surface(sc, T, fn) if kind == "S" else mapped_curve(sc, T, fn)
        _write_tuple(o, kind, T, C)


def base_points(base):
    """The world CVs of a (kind, world tuple)."""
    kind, T = base
    return np.array(T[6] if kind == "S" else T[2], dtype=float)


def move_from(obs, fn, bases, fit):
    """The targets moved by the point map fn from their shapes `bases` before the rig; fit: the minimums, None: only the CVs move."""
    from .latticerig import _write_tuple
    if fit:
        return move_targets(obs, fn, refined(bases, fit))
    for o, (kind, T) in zip(obs, bases):
        _write_tuple(o, kind, T, fn(base_points((kind, T))))


def _as_curve(c):
    """A curve tuple from a rig's record."""
    return (c[0], list(c[1]), [tuple(p) for p in c[2]], c[3])


class SURFCORE_OT_twist_rig(_Rig, bpy.types.Operator):
    """Twist Rig (Alias: Object Edit): twist the picked surfaces and curves about an axis curve, or an axis through the
    middle of their bounding box, by the angles of twist handles along it"""
    bl_idname = "surfcore.twist_rig"
    bl_label = "Twist Rig"
    bl_options = {'REGISTER', 'UNDO'}
    min_spans_u: IntProperty(name="Minimum Spans U", default=0, min=0, max=64,
                             description="Alias' NURBS Control: every span of the targets is split evenly into the fewest "
                                         "equal parts giving at least this many; 0: one per 30 degrees of twist, as Alias")
    min_spans_v: IntProperty(name="Minimum Spans V", default=0, min=0, max=64)
    start_angle: FloatProperty(name="Start Angle", default=0.0, subtype='ANGLE', description="The handle at the axis' start")
    end_angle: FloatProperty(name="End Angle", default=math.radians(90.0), subtype='ANGLE',
                             description="The handle at the axis' end (Alias 2027.1: 90 deg)")
    axis_curve: BoolProperty(name="Axis Curve", default=False, options={'SKIP_SAVE'},
                             description="Alias' twist axis curve: twist about the curve picked last (each point "
                                         "about the tangent at its closest curve point, the angle along its length) "
                                         "instead of the X / Y / Z axis. On by itself when a curve was picked beside "
                                         "the geometry")
    handles: bpy.props.StringProperty(name="Twist Handles", default="",
                                      description="Alias' twist handles between the two ends: position:angle pairs (position "
                                                  "0 .. 1 along the axis, angle in degrees), e.g. '0.5:90' or '0.1:0, 0.5:90, "
                                                  "0.9:0'. Empty: Alias' two, at 0.1 and 0.9 with the angles of the ends; "
                                                  "none: the ends only, the angle grows evenly")

    def execute(self, context):
        try:
            again = self._again()
            inner = parse_handles(self.handles)
        except ValueError as e:
            self.report({'WARNING'}, f"Twist Rig: {e}")
            return {'CANCELLED'}
        if again:
            obs, bases, shared = again
            rigrecord.picks(obs)
            crv = None if shared["path"] is None else _as_curve(shared["path"])
            return self._twist(context, obs, bases, crv, *(np.array(v) for v in shared["box"]), inner, shared["about"])
        from .prompts import _picked_inputs
        obs = _targets(_picked_inputs(context))
        about = crv = None
        from .curves import is_sc_curve
        if not self.properties.is_property_set("axis_curve"):     # Alias asks for the geometry, then for the axis curve
            self.axis_curve = len(obs) > 1 and any(is_sc_curve(o) for o in obs)
        if self.axis_curve:
            from .curveedit import world
            curves = [o for o in obs if is_sc_curve(o)]
            if not curves or len(obs) < 2:
                self.report({'INFO'}, "Twist Rig: pick the surfaces and curves to twist, then the axis curve")
                return {'CANCELLED'}
            about = curves[-1]
            obs = [o for o in obs if o is not about]
            crv = world(about)
        if not obs:
            self.report({'INFO'}, "Twist Rig: pick the surfaces and curves to twist")
            return {'CANCELLED'}
        return self._twist(context, obs, bases_of(obs), crv, *bbox(obs), inner, about.name if about is not None else "")

    def _twist(self, context, obs, bases, crv, lo, hi, inner, about):
        hd = all_handles(self.start_angle, self.end_angle, inner)
        fit = twist_fit(self._fit(), hd)
        orig = [base_points(b) for b in bases]
        if crv is not None:
            try:
                frames = _curve_frames(crv, 4000)
            except ValueError as e:
                self.report({'WARNING'}, f"Twist Rig: {about}: {e}")
                return {'CANCELLED'}
            fn = lambda X: twist_about_curve(X, crv, hd, frames)
        else:
            fn = lambda X: twist_points(X, self.axis, lo, hi, hd)
        move_from(obs, fn, bases, fit)
        rigrecord.write(self, "surfcore.twist_rig", obs, bases, {"path": crv, "box": [lo.tolist(), hi.tolist()], "about": about})
        if self.options.is_invoke or self.options.is_repeat or self.sc_again:     # Alias: the twist handles in the view
            from . import twistman
            twistman.setup([o.name for o in obs], orig, self.axis, lo, hi, crv,
                           self.start_angle, self.end_angle, inner, bases=bases, fit=self._fit())
            twistman.start_later()
        self.report({'INFO'}, f"Twist Rig: {len(obs)} object(s) twisted about "
                              f"{about or self.axis}, handles "
                              + ", ".join(f"{p:g}: {math.degrees(a):g}" for p, a in hd) + " deg")
        return {'FINISHED'}


class SURFCORE_OT_bend_rig(_Rig, bpy.types.Operator):
    """Bend Rig (Alias: Object Edit): bend the picked surfaces and curves onto the bend curve (pick it last), their
    axis through the middle of their bounding box laid along it"""
    bl_idname = "surfcore.bend_rig"
    bl_label = "Bend Rig"
    bl_options = {'REGISTER', 'UNDO'}
    fit_length: BoolProperty(name="Fit Length", default=False,
                             description="Spread the targets' length over the whole bend curve (off, as Alias: "
                                         "lengths kept, the middle at Slide)")
    slide: FloatProperty(name="Slide", default=0.0, unit='LENGTH',
                         description="Alias' translation along the curve: the targets' middle this far along the bend "
                                     "curve from its start (Alias' default 0: half of them before the start, straight "
                                     "on along its tangent)")
    min_spans_u: IntProperty(name="Minimum Spans U", default=1, min=1, max=64,
                             description="Alias' NURBS Control: every span of the targets is split evenly into the "
                                         "fewest equal parts giving at least this many (Alias 2027.1's Bend Rig "
                                         "keeps a 2 x 1-span strip: 1)")
    min_spans_v: IntProperty(name="Minimum Spans V", default=1, min=1, max=64)
    rotate: FloatProperty(name="Rotate", default=0.0, subtype='ANGLE',
                          description="The targets turned about the bend curve (Alias' Rotate)")
    scale: FloatProperty(name="Scale Length", default=1.0, min=1e-3, soft_max=10.0,
                         description="Lengths along the curve from the targets' middle (Alias' Scale, L: what a typed value "
                                     "sets)")
    scale_width: FloatProperty(name="Scale Width", default=1.0, min=1e-3, soft_max=10.0,
                               description="Sizes across the curve (Alias' Scale, W: the right button)")
    sequence: BoolProperty(name="Bend Curve Sequence", default=False,
                           description="Alias' sequence of bend curves: the curves joined end to end and tangent "
                                       "with the bend curve continue it (one path)")

    def execute(self, context):
        try:
            again = self._again()
        except ValueError as e:
            self.report({'WARNING'}, f"Bend Rig: {e}")
            return {'CANCELLED'}
        if again:
            obs, bases, shared = again
            rigrecord.picks(obs)
            return self._bend(context, obs, bases, _as_curve(shared["path"]), *(np.array(v) for v in shared["box"]), shared["about"], 1)
        from .curves import is_sc_curve
        from .curveedit import world
        from .prompts import _picked_inputs
        picked = _targets(_picked_inputs(context))
        curves = [o for o in picked if is_sc_curve(o)]
        if not curves or len(picked) < 2:
            self.report({'INFO'}, "Bend Rig: pick the surfaces and curves to bend, then the bend curve")
            return {'CANCELLED'}
        bend = curves[-1]
        obs = [o for o in picked if o is not bend]
        crv, n_bend = bend_path(context, bend) if self.sequence else (world(bend), 1)
        obs = [o for o in obs if not (self.sequence and is_sc_curve(o) and o in _chain_set(context, bend))]
        if not obs:
            self.report({'INFO'}, "Bend Rig: pick the surfaces and curves to bend, then the bend curve")
            return {'CANCELLED'}
        # (the targets' box, not the picked bend sequence)
        return self._bend(context, obs, bases_of(obs), crv, *bbox(obs), bend.name, n_bend)

    def _bend(self, context, obs, bases, crv, lo, hi, about, n_bend):
        try:
            _curve_frames(crv, 8)
        except ValueError as e:
            self.report({'WARNING'}, f"Bend Rig: {about}: {e}")
            return {'CANCELLED'}
        fit, orig = self._fit(), [base_points(b) for b in bases]
        move_from(obs, lambda X: bend_points(X, self.axis, lo, hi, crv, self.fit_length, self.slide, self.rotate, self.scale, self.scale_width),
                  bases, fit)
        rigrecord.write(self, "surfcore.bend_rig", obs, bases, {"path": crv, "box": [lo.tolist(), hi.tolist()], "about": about})
        if self.options.is_invoke or self.options.is_repeat or self.sc_again:     # Alias: Translate / Rotate / Scale in the view
            from . import bendman
            bendman.setup([o.name for o in obs], bases, orig, fit, self.axis, lo, hi, crv, self.fit_length, self.slide, self.rotate,
                          self.scale, self.scale_width)
            bendman.start_later()
        self.report({'INFO'}, f"Bend Rig: {len(obs)} object(s) bent onto {about}"
                              + (f" and {n_bend - 1} curve(s) joined to it" if n_bend > 1 else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_twist_rig, SURFCORE_OT_bend_rig)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
