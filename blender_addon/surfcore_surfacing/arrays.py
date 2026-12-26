# SPDX-License-Identifier: GPL-3.0-or-later
"""Transform palette > Array, Path Array and Surface Array, after Alias 2027.

Alias' tool clips:
    Array          "Creates arrays of objects, either linearly or radially, from duplicates of an original object
                   (or set of objects). Options let you create various patterns."
    Path Array     "Duplicates one or more objects and places the copies at equal distances along one or more
                   curves, creating stitch patterns."
    Surface Array  "Duplicates one or more objects and places the copies in arrays on surfaces."
Option names, layout and defaults: Alias 2027.1's option boxes (alias_check/ARRAY_2027.md); the lengths in
tool_option_defaults.json are cm (Spacing 10.0 there = 100 mm). The results are not compared with Alias yet: what an
option does is read from its name (see the catalogue for the guesses).

The copies are real Surfcore objects: the cage and its display (and any other children) are copied, the copy keeps
the original's CVs, trims and colour and gets its place through its transform (its pivot moves with it). The
original stays where it is.

Picks (in pick order): Array takes every picked object. Path Array: the curves picked last are the paths, everything
picked before them is copied (when only curves are picked, the last one is the path). Surface Array likewise with
surfaces. The reference point of a set of objects is the pivot of the first picked one.

Placement:
    Array linear   Axis 1 x Axis 2 Number copies in the plane, Spacing apart, the original at the first corner
                   (5 x 5: 24 copies). As Alias 2027.1 (alias_check/ARRAY_2027.md): Scale runs linearly from 1 to
                   Scale over the Number (the two axes' factors multiply); Scale Position: each gap is Spacing x
                   the mean of its two copies' scales; Offset shears: Axis 1's moves row j of Axis 2 by j x Offset
                   along Axis 1 (Axis 2's likewise), with Stagger only the odd rows by Offset; Mirror: the same
                   copies on the negative side too (not reflected)
    Array radial   rings Radial Spacing apart about the plane normal, each with Angular Number copies Angle apart
                   (Fit to Circle: 360 / Number). Center Original: the original is the centre and the rings go round
                   it (5 rings incl. the centre x 5: 20 copies); off: the original is on the first ring, the centre
                   Radial Spacing (+ Offset) away along -Axis 1
    Path Array     copies along each curve, the reference pivot on the curve (as Alias 2027.1): Spacing steps that
                   arc length from Start, Number spreads them from Start to End (ends included); Start / End are
                   curve parameters; Scale runs linearly from 1 to Scale over the copies; Orientation Normal: X
                   along the tangent, Y against the up vector (the plane normal of a planar curve; on a non-planar
                   curve the binormal of its Frenet frame, signed to point up (+Z), as Alias 2027.1; where that is
                   undefined world Z made perpendicular, carried on the rotation-minimising frame; on a curve on
                   surface the surface normal), Z across; Tangent: turned with the tangent since the path's start; None: only moved;
                   Position in that frame; Rotation + k x Incremental Rotation in the copy's own axes;
                   Chain Select: the curves as one path
    Surface Array  a Primary row of Number copies from Start to End along one direction of the surface (V for
                   Direction U, else U) through the middle of the other, and from each of them Secondary rows of
                   Number Per Side copies going out along Direction (U, V, or Perpendicular to the primary row in
                   the surface) on the Positive / Negative / Both sides, reaching Positive / Negative End of the
                   way to the surface's edge (default 3 x (1 + 2 x 3) = 21 copies); world Z onto the normal;
                   Chain Select: a picked curve on surface with the curves on the same surface going on into it
                   tangentially is one primary row (not compared with Alias)

Create History: each copy keeps a link (sc_build tool "ARRAYCOPY") to its original, the reference object and the
paths / surfaces; when one of them changes the copy follows (new CVs from the original, new place from the array).
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty
from mathutils import Matrix

from .nametable import object_named

TOOL = "ARRAYCOPY"
# keys a copy must not keep: links to the original's own history, its curve-on-surface, blend, shell ...
STRIP = ("sc_build", "sc_tool", "sc_report", "sc_fillet_check", "sc_trim_history", "sc_trim_tool", "sc_trim_stages", "sc_trim_stage_cos", "sc_cos", "sc_cos_input",
         "sc_cos_used", "sc_blend", "sc_sblend", "sc_corner", "sc_align", "sc_mirror_of", "sc_symm_of", "sc_refs",
         "sc_handles", "sc_add", "sc_shell", "sc_history_pending", "sc_softmod", "sc_softmod_base", "sc_softmod_cv", "sc_rig", "sc_own_name",
         "sc_hand", "sc_hand_made", "sc_hand_last", "sc_hand_gen", "sc_hand_own", "sc_hand_pre", "sc_hand_out")
MAX_COPIES = 10000


# ---------------------------------------------------------------------------- small maths

def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-300 else v


def _T(p):
    M = np.eye(4)
    M[:3, 3] = p
    return M


def _R3(R):
    M = np.eye(4)
    M[:3, :3] = R
    return M


def _S(s):
    M = np.eye(4)
    M[0, 0] = M[1, 1] = M[2, 2] = s
    return M


def _axis_angle(axis, deg):
    a = _unit(axis)
    t = math.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * (K @ K)


def _euler(x, y, z):
    """Rotation offsets in degrees about the local X, then Y, then Z."""
    return _axis_angle((0, 0, 1), z) @ _axis_angle((0, 1, 0), y) @ _axis_angle((1, 0, 0), x)


def _z_to(n):
    """The smallest rotation taking world Z onto n."""
    n = _unit(n)
    z = np.array([0.0, 0.0, 1.0])
    c = float(z @ n)
    v = np.cross(z, n)
    s = float(np.linalg.norm(v))
    if s < 1e-12:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    return _axis_angle(v, math.degrees(math.atan2(s, c)))


def _frame(x, z):
    """Rotation whose columns are X (along x), Y = Z x X, Z (z made perpendicular to x)."""
    x = _unit(x)
    z = np.asarray(z, dtype=np.float64) - float(np.dot(z, x)) * x
    if np.linalg.norm(z) < 1e-12:
        for c in ((0, 0, 1.0), (0, 1.0, 0), (1.0, 0, 0)):
            z = np.array(c) - float(np.dot(c, x)) * x
            if np.linalg.norm(z) > 1e-6:
                break
    z = _unit(z)
    return np.column_stack([x, np.cross(z, x), z])


def _geo(n, f):
    """Sum of f^k for the steps from 0 to n (negative n: backwards): positions that scale with the copies."""
    if abs(f - 1.0) < 1e-12:
        return float(n)
    return (f ** n - 1.0) / (f - 1.0)


def stations(length, a, b, specify, number, spacing, fit, closed):
    """Distances along a length for the copies: the range a..b (fractions), by Number or Spacing; Range Fit spreads
    them over the whole range (first at its start, last at its end), else Number puts them in the middle of equal
    cells and Spacing steps from the start. A closed curve over its whole range gets no copy twice at the seam."""
    a, b = min(a, b), max(a, b)
    s0, span = a * length, (b - a) * length
    full = closed and span >= length * (1 - 1e-9)
    if span <= 1e-15:
        return [s0]
    if specify == "NUMBER":
        n = max(1, int(number))
        if fit:
            if n == 1:
                return [s0]
            step = span / n if full else span / (n - 1)
            return [s0 + k * step for k in range(n)]
        return [s0 + (k + 0.5) * span / n for k in range(n)]
    d = float(spacing)
    if d <= 1e-15:
        return [s0]
    if fit:
        n = max(1, int(np.floor(span / d * (1 + 1e-9))))   # Alias 2027.1: floor (Spacing 30 on 108.2 mm: 3 gaps)
        out = [s0 + k * span / n for k in range(n if full else n + 1)]
    else:
        out = []
        k = 0
        while k * d <= span * (1 + 1e-6) + 1e-12 and k < MAX_COPIES:      # float32 options: 1e-6
            out.append(s0 + k * d)
            k += 1
        if full and len(out) > 1 and abs(out[-1] - (s0 + length)) < 1e-6 * max(length, 1e-12):
            out.pop()
    return out[:MAX_COPIES]


# ---------------------------------------------------------------------------- Array (linear / radial)

PLANES = {"XY": ((1.0, 0, 0), (0, 1.0, 0)), "XZ": ((1.0, 0, 0), (0, 0, 1.0)), "YZ": ((0, 1.0, 0), (0, 0, 1.0))}


def array_placements(o, pivot):
    """[(key, 4x4)] for Array: the transforms taking the original to its copies (the original itself left out).
    `o`: the option dict, lengths in scene units, angles in degrees."""
    a1, a2 = (np.array(v) for v in PLANES[o["plane"]])
    nrm = np.cross(a1, a2)
    p0 = np.asarray(pivot, dtype=np.float64)

    def at(q, R, s):                      # the pivot to q, turned by R, scaled by s about the pivot
        return _T(q) @ _R3(R) @ _S(s) @ _T(-p0)
    out = []

    def lin(k, n, sc):                    # Alias: the scale runs linearly from 1 to Scale over the Number
        return 1.0 + (sc - 1.0) * k / (n - 1) if n > 1 else 1.0

    def alt(k, sc):                       # with the other direction's Stagger: 1 and Scale in turn
        return sc if k % 2 else 1.0

    def shear(k, off, stagger):           # Offset: k x Offset, with Stagger Offset on every other one
        return off * (k % 2 if stagger else k)

    def dist(k, spacing, scale_of):       # distance of step k; Scale Position: gaps x the mean scale beside them
        if not o["scale_position"]:
            return spacing * k
        return sum(spacing * 0.5 * (scale_of(m - 1) + scale_of(m)) for m in range(1, k + 1))
    if o["mode"] == "LINEAR":
        n1, n2 = max(1, o["number_1"]), max(1, o["number_2"])

        def sc1(a):
            return alt(a, o["scale_1"]) if o["stagger_2"] else lin(a, n1, o["scale_1"])

        def sc2(b):
            return alt(b, o["scale_2"]) if o["stagger_1"] else lin(b, n2, o["scale_2"])
        r1 = range(-(n1 - 1), n1) if o["mirror_1"] else range(n1)
        r2 = range(-(n2 - 1), n2) if o["mirror_2"] else range(n2)
        for j in r2:
            for i in r1:
                if i == 0 and j == 0:
                    continue
                a, b = abs(i), abs(j)
                x = (1 if i >= 0 else -1) * dist(a, o["spacing_1"], sc1) + shear(b, o["offset_1"], o["stagger_1"])
                y = (1 if j >= 0 else -1) * dist(b, o["spacing_2"], sc2) + shear(a, o["offset_2"], o["stagger_2"])
                out.append(((i, j), at(p0 + x * a1 + y * a2, np.eye(3), sc1(a) * sc2(b))))
        return out
    # radial (Alias 2027.1, alias_check/ARRAY_2027.md): ring m (1 .. ), copy k around it (0 .. ); Center Original:
    # the original is the centre; off: it is copy 0 of ring 1, the centre Radial Spacing along +Axis 1 from it
    nr, na = max(1, o["radial_number"]), max(1, o["angular_number"])
    centred = o["center_original"]
    rings = range(1, nr) if centred else range(1, nr + 1)
    C = p0 if centred else p0 + o["radial_spacing"] * a1
    base = 0.0 if centred else 180.0

    def rsc(j):
        return alt(j, o["radial_scale"]) if o["angular_stagger"] else lin(j, nr, o["radial_scale"])
    for m in rings:
        j = m if centred else m - 1            # steps from the original's ring
        rm = dist(j, o["radial_spacing"], rsc) + (0.0 if centred else o["radial_spacing"])
        n = na * m if o["grow_radially"] else na
        step = 360.0 / n if o["fit_to_circle"] else (o["angle"] / m if o["grow_radially"] else o["angle"])
        for k in range(n):
            if not centred and m == 1 and k == 0:
                continue                         # the original
            th = base + k * step + shear(j, o["angular_offset"], o["angular_stagger"])
            r = rm + shear(k, o["radial_offset"], o["radial_stagger"])
            R = _axis_angle(nrm, th)
            q = C + R @ (r * a1)
            s = rsc(j) * (alt(k, o["angular_scale"]) if o["radial_stagger"] else lin(k, n, o["angular_scale"]))
            out.append(((m, k), at(q, _axis_angle(nrm, th - base) if o["rotate_duplicates"] else np.eye(3), s)))
    return out


# ---------------------------------------------------------------------------- Path Array

def _sc():
    from . import sc
    return sc


class _CurveTable:
    """Arc length along a curve (Simpson on the speed, refined by Newton) and its rotation-minimising frame."""

    def __init__(self, crv, per_span=32):
        sc = _sc()
        self.crv = crv
        deg, knots = crv[0], crv[1]
        brk = sorted(set(float(x) for x in knots[deg:len(knots) - deg]))
        us = [brk[0]]
        for a, b in zip(brk[:-1], brk[1:]):
            us += list(np.linspace(a, b, per_span + 1)[1:])
        self.u = np.array(us)
        P, D = [], []
        for u in self.u:
            d = sc.curve_eval(crv, float(u), 1)
            P.append(d[0])
            D.append(d[1])
        self.P, self.D = np.array(P), np.array(D)
        speed = np.linalg.norm(self.D, axis=1)
        mids = 0.5 * (self.u[:-1] + self.u[1:])
        ms = np.array([np.linalg.norm(sc.curve_eval(crv, float(m), 1)[1]) for m in mids])
        h = np.diff(self.u)
        seg = h / 6.0 * (speed[:-1] + 4 * ms + speed[1:])
        self.s = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(self.s[-1])
        self.closed = float(np.linalg.norm(self.P[0] - self.P[-1])) <= 1e-9 * max(self.length, 1e-12)
        self.T = np.array([_unit(d) for d in self.D])

    def _speed(self, u):
        return float(np.linalg.norm(_sc().curve_eval(self.crv, float(u), 1)[1]))

    def param_at(self, s):
        s = min(max(s, 0.0), self.length)
        i = int(np.clip(np.searchsorted(self.s, s) - 1, 0, len(self.u) - 2))
        u0, u1, s0, s1 = self.u[i], self.u[i + 1], self.s[i], self.s[i + 1]
        u = u0 + (u1 - u0) * ((s - s0) / (s1 - s0) if s1 > s0 else 0.0)
        for _ in range(3):              # Newton on the length from the table point u0
            m = 0.5 * (u0 + u)
            L = (u - u0) / 6.0 * (self._speed(u0) + 4 * self._speed(m) + self._speed(u))
            f = s0 + L - s
            sp = self._speed(u)
            if sp < 1e-300 or abs(f) < 1e-13 * max(self.length, 1e-12):
                break
            u = min(max(u - f / sp, u0), u1)
        return float(u), i

    def length_at(self, u):
        """Arc length from the start to parameter u."""
        u = min(max(float(u), float(self.u[0])), float(self.u[-1]))
        i = int(np.clip(np.searchsorted(self.u, u) - 1, 0, len(self.u) - 2))
        u0 = float(self.u[i])
        m = 0.5 * (u0 + u)
        return float(self.s[i]) + (u - u0) / 6.0 * (self._speed(u0) + 4 * self._speed(m) + self._speed(u))

    def start_up(self):
        """Up vector at the start: the plane normal of a planar curve, else world Z (Y, X) made perpendicular."""
        t0 = self.T[0]
        Q = self.P - self.P.mean(axis=0)
        _u, sv, vt = np.linalg.svd(Q, full_matrices=True)
        if len(sv) >= 3 and sv[1] > 1e-9 * max(sv[0], 1e-300) and sv[2] <= 1e-7 * sv[0]:
            n = vt[2]
            for ax in (2, 1, 0):
                if abs(n[ax]) > 1e-9:
                    return n if n[ax] > 0 else -n
            return n
        for c in ((0, 0, 1.0), (0, 1.0, 0), (1.0, 0, 0)):
            c = np.array(c)
            if abs(float(c @ t0)) < 0.99:
                return _unit(c - float(c @ t0) * t0)
        return np.array([0.0, 0.0, 1.0])

    def frames(self, up0=None):
        """Rotation-minimising up vectors at the table points (double reflection, Wang et al. 2008), starting from
        up0 (made perpendicular) or start_up()."""
        u0 = self.start_up() if up0 is None else np.asarray(up0, dtype=np.float64)
        r = [_unit(u0 - float(u0 @ self.T[0]) * self.T[0])]
        for i in range(len(self.u) - 1):
            r.append(_reflect(self.P[i], self.T[i], r[-1], self.P[i + 1], self.T[i + 1]))
        self.R = np.array(r)

    def planar(self):
        """True for a planar (or straight) curve: its table points lie in a plane."""
        if not hasattr(self, "_planar"):
            sv = np.linalg.svd(self.P - self.P.mean(axis=0), compute_uv=False)
            self._planar = bool(len(sv) < 3 or sv[2] <= 1e-7 * max(float(sv[0]), 1e-300))
        return self._planar

    def frenet_up(self, s, fallback):
        """Alias 2027.1's up vector for Path Array Normal on a non-planar path (2026-12-13, a cubic path, 11 copies
        within 1e-5 mm / 1e-6): the binormal at arc length s, signed to point up (+Z), so the copies' Y (against it)
        points down and Z = X x Y is the principal normal or its opposite; the fallback where the curvature vanishes
        or the binormal is horizontal."""
        u, _i = self.param_at(s)
        d = _sc().curve_eval(self.crv, u, 2)
        d1, d2 = np.array(d[1], dtype=np.float64), np.array(d[2], dtype=np.float64)
        b = np.cross(d1, d2)
        nb = float(np.linalg.norm(b))
        if nb <= 1e-9 * float(np.linalg.norm(d1)) * max(float(np.linalg.norm(d2)), 1e-300) or abs(b[2]) <= 1e-9 * nb:
            return fallback
        return b / nb if b[2] > 0 else -b / nb

    def at(self, s):
        """(point, unit tangent, up) at arc length s."""
        u, i = self.param_at(s)
        d = _sc().curve_eval(self.crv, u, 1)
        p, t = np.array(d[0]), _unit(d[1])
        up = _reflect(self.P[i], self.T[i], self.R[i], p, t)
        return p, t, up


_RX_M90 = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])     # -90 deg about X


def _reflect(x0, t0, r0, x1, t1):
    v1 = x1 - x0
    c1 = float(v1 @ v1)
    if c1 < 1e-300:
        rl, tl = r0, t0
    else:
        rl = r0 - (2.0 / c1) * float(v1 @ r0) * v1
        tl = t0 - (2.0 / c1) * float(v1 @ t0) * v1
    v2 = t1 - tl
    c2 = float(v2 @ v2)
    r1 = rl if c2 < 1e-300 else rl - (2.0 / c2) * float(v2 @ rl) * v2
    r1 = r1 - float(r1 @ t1) * t1
    return _unit(r1)


def _path_curve(ob):
    from .surftools import curve_world
    return curve_world(ob)


def _reversed(crv):
    deg, knots, pts, w = crv
    a, b = knots[0], knots[-1]
    return (deg, [a + b - x for x in reversed(knots)], list(reversed(pts)), None if w is None else list(reversed(w)))


def _x_to(t):
    """The smallest rotation taking world X onto t."""
    t = _unit(t)
    x = np.array([1.0, 0.0, 0.0])
    c = float(x @ t)
    v = np.cross(x, t)
    s = float(np.linalg.norm(v))
    if s < 1e-12:
        return np.eye(3) if c > 0 else np.diag([-1.0, -1.0, 1.0])
    return _axis_angle(v, math.degrees(math.atan2(s, c)))


def _chain_order(obs):
    """Alias' Chain Select (2027.1, 2026-12-13: one picked curve of two joined tangent-continuous cubics gave one
    path over both): the picked curves and those joined to them end to end with the same tangent (trimtool.chain_of),
    in chain order from the end behind the first picked curve's start; picked curves not joined to that chain follow
    in pick order (as before)."""
    from .curveedit import world
    from .trimtool import chain_of
    if not obs:
        return obs
    pool = list(obs)
    for ob in obs:
        for o in chain_of(bpy.context, ob):
            if o not in pool:
                pool.append(o)
    ends = {}
    size = 1e-12
    for o in pool:
        P = np.array(world(o)[2], dtype=np.float64)
        ends[o.name] = (P[0], P[-1])
        size = max(size, float(np.linalg.norm(P[-1] - P[0])), float(np.ptp(P, axis=0).max()))
    tol = 1e-4 * size

    def walk(pt, used):
        out = []
        while True:
            nxt = None
            for o in pool:
                if o.name in used:
                    continue
                a, b = ends[o.name]
                if np.linalg.norm(a - pt) <= tol:
                    nxt, pt = o, b
                elif np.linalg.norm(b - pt) <= tol:
                    nxt, pt = o, a
                if nxt is not None:
                    break
            if nxt is None:
                return out
            used.add(nxt.name)
            out.append(nxt)
    first = obs[0]
    used = {first.name}
    back = walk(ends[first.name][0], used)
    fwd = walk(ends[first.name][1], used)
    order = back[::-1] + [first] + fwd
    return order + [o for o in obs if o not in order]


def _chains(o, path_names):
    """Lists of (curve object, table): one per curve, or one chain of all curves (Chain Select; each next curve
    turned to start where the previous ends, its frame going on from there)."""
    obs = []
    for name in path_names:
        ob = object_named(name)
        if ob is None:
            raise ValueError(f"path curve {name} is missing")
        obs.append(ob)
    if not o["chain_select"]:
        out = []
        for ob in obs:
            t = _CurveTable(_path_curve(ob))
            t.frames()
            out.append([(ob, t)])
        return out
    obs = _chain_order(obs)
    chain, last = [], None
    for i, ob in enumerate(obs):
        crv = _path_curve(ob)
        if last is None and len(obs) > 1:                 # the first curve runs toward the second
            P, Q = np.array(crv[2]), np.array(_path_curve(obs[1])[2])
            if min(np.linalg.norm(P[0] - Q[0]), np.linalg.norm(P[0] - Q[-1])) < \
                    min(np.linalg.norm(P[-1] - Q[0]), np.linalg.norm(P[-1] - Q[-1])):
                crv = _reversed(crv)
        if last is not None:
            P = np.array(crv[2])
            if np.linalg.norm(P[-1] - last.P[-1]) < np.linalg.norm(P[0] - last.P[-1]):
                crv = _reversed(crv)
        t = _CurveTable(crv)
        t.frames(None if last is None else last.R[-1])
        chain.append((ob, t))
        last = t
    return [chain]


def path_placements(o, pivot, path_names):
    """[(key, 4x4)] for Path Array: copies along every path curve (or along the chain of them)."""
    from .surftools import surface_world
    sc = _sc()
    p0 = np.asarray(pivot, dtype=np.float64)
    out = []
    for ci, chain in enumerate(_chains(o, path_names)):
        lengths = [t.length for _ob, t in chain]
        total = float(sum(lengths))
        closed = float(np.linalg.norm(chain[0][1].P[0] - chain[-1][1].P[-1])) <= 1e-9 * max(total, 1e-12)
        def s_at(f):                      # Alias: Start / End are curve parameters (0..1), not length fractions
            f = min(max(float(f), 0.0), 1.0) * len(chain)
            i = min(int(f), len(chain) - 1)
            tab = chain[i][1]
            return float(sum(lengths[:i])) + tab.length_at(tab.u[0] + (f - i) * (tab.u[-1] - tab.u[0]))
        fa, fb = (s_at(o["start"]) / total, s_at(o["end"]) / total) if total > 1e-15 else (0.0, 0.0)
        # Alias: Number spreads the copies from Start to End (both ends included)
        st = stations(total, fa, fb, o["specify"], o["number"], o["spacing"],
                      o["range_fit"] or o["specify"] == "NUMBER", closed)
        p_0, t_0, up_0 = chain[0][1].at(0.0)
        F_0 = _frame(t_0, up_0)
        surfs = {}
        for k, s in enumerate(st):
            i, s_i = 0, s
            while i < len(chain) - 1 and s_i > lengths[i]:
                s_i -= lengths[i]
                i += 1
            ob, tab = chain[i]
            p, t, up = tab.at(s_i)
            turn = _RX_M90
            if o["orientation"] == "NORMAL" and not ob.get("sc_cos") and not tab.planar():
                up = tab.frenet_up(s_i, up)
            if o["orientation"] == "NORMAL" and ob.get("sc_cos"):
                if ob.name not in surfs:
                    try:
                        surfs[ob.name] = surface_world(json.loads(ob["sc_cos"])["surface"])
                    except (ValueError, KeyError):
                        surfs[ob.name] = None
                if surfs[ob.name] is not None:
                    cu, cv, _d = sc.surface_closest(surfs[ob.name], tuple(p))
                    up = np.array(sc.surface_eval(surfs[ob.name], [(cu, cv)])[1][0])
                    turn = np.eye(3)                       # Alias: on a surface Z is its normal (2026-12-16)
            F = _frame(t, up)
            # Alias 2027.1 (alias_check/ARRAY_2027.md): Normal: X along the tangent, Y against the up vector (the
            # plane normal), Z across; Tangent: turned with the tangent since the path's start; None: not turned.
            # Position offsets in that frame, Rotation + k x Incremental Rotation in the copy's own axes.
            R = {"NONE": np.eye(3), "TANGENT": F @ F_0.T}.get(o["orientation"], F @ turn)
            off = R @ np.array([o["pos_x"], o["pos_y"], o["pos_z"]])
            Ro = _euler(o["rot_x"] + k * o["inc_x"], o["rot_y"] + k * o["inc_y"], o["rot_z"] + k * o["inc_z"])
            n_st = len(st)
            sc_k = 1.0 + (o["scale"] - 1.0) * k / (n_st - 1) if n_st > 1 else 1.0     # Alias: linear to Scale
            M = _T(p + off) @ _R3(R @ Ro) @ _S(sc_k) @ _T(-p0)
            out.append(((ci, k), M))
    return out


# ---------------------------------------------------------------------------- Surface Array

def _domain(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def _iso_table(S, along_u, fixed, n=400):
    """(parameters, arc lengths, closed) of the isoparm through `fixed` in the other direction."""
    sc = _sc()
    (u0, u1), (v0, v1) = _domain(S)
    ts = np.linspace(u0, u1, n + 1) if along_u else np.linspace(v0, v1, n + 1)
    uvs = [(float(t), fixed) if along_u else (fixed, float(t)) for t in ts]
    P = np.array(sc.surface_eval(S, uvs)[0])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    closed = float(np.linalg.norm(P[0] - P[-1])) <= 1e-9 * max(float(s[-1]), 1e-12)
    return ts, s, closed


def _inside(loops, u, v, eps=1e-9):
    """Even-odd test against the trim loops (uv); a point on a trim edge (within eps) counts as on the face."""
    ins = False
    for lp in loops:
        n = len(lp)
        for i in range(n):
            (x0, y0), (x1, y1) = lp[i][:2], lp[(i + 1) % n][:2]
            dx, dy = x1 - x0, y1 - y0
            dd = dx * dx + dy * dy
            t = min(max(((u - x0) * dx + (v - y0) * dy) / dd, 0.0), 1.0) if dd > 0 else 0.0
            if (u - x0 - t * dx) ** 2 + (v - y0 - t * dy) ** 2 <= eps * eps:
                return True
            if (y0 > v) != (y1 > v):
                x = x0 + (v - y0) * (x1 - x0) / (y1 - y0)
                if x > u:
                    ins = not ins
    return ins


def _local(S, sc, u, v, dom):
    """Point, unit normal, unit u and v tangents at (u, v) (tangents by a small step inside the domain)."""
    (u0, u1), (v0, v1) = dom
    hu, hv = 1e-6 * (u1 - u0), 1e-6 * (v1 - v0)
    du_ = hu if u + hu <= u1 else -hu
    dv_ = hv if v + hv <= v1 else -hv
    P, N = sc.surface_eval(S, [(u, v), (u + du_, v), (u, v + dv_)])
    p = np.array(P[0])
    tu = (np.array(P[1]) - p) * np.sign(du_)
    tv = (np.array(P[2]) - p) * np.sign(dv_)
    return p, _unit(N[0]), _unit(tu), _unit(tv), tu / abs(du_), tv / abs(dv_)


def _side_path(S, sc, dom, uv, mode, sign, t_primary, size):
    """The way out from uv to the surface's edge: (uv points, arc lengths). U / V: along the isoparm; PERPENDICULAR:
    marching on the surface at right angles to the primary row (in the tangent plane)."""
    (u0, u1), (v0, v1) = dom
    if mode in ("U", "V"):
        k = 0 if mode == "U" else 1
        lo, hi = (u0, u1) if k == 0 else (v0, v1)
        end = hi if sign > 0 else lo
        ts = np.linspace(uv[k], end, 201)
        uvs = np.array([(t, uv[1]) if k == 0 else (uv[0], t) for t in ts])
    else:
        h = size / 400.0
        p, n, _tu, _tv, Su, Sv = _local(S, sc, uv[0], uv[1], dom)
        d = _unit(np.cross(n, t_primary)) * sign
        pts = [np.array(uv, dtype=float)]
        for _ in range(4000):
            cur = pts[-1]
            p, n, _tu, _tv, Su, Sv = _local(S, sc, cur[0], cur[1], dom)
            d = _unit(d - float(d @ n) * n)
            J = np.column_stack([Su, Sv])
            x = np.linalg.lstsq(J, d * h, rcond=None)[0]
            nxt = cur + x
            f = 1.0                              # clip the last step at the edge
            for kk, (lo, hi) in enumerate(((u0, u1), (v0, v1))):
                if nxt[kk] > hi and x[kk] > 0:
                    f = min(f, (hi - cur[kk]) / x[kk])
                if nxt[kk] < lo and x[kk] < 0:
                    f = min(f, (lo - cur[kk]) / x[kk])
            pts.append(cur + f * x)
            if f < 1.0 or not np.any(x):
                break
        uvs = np.array(pts)
    P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uvs])[0])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return uvs, s


EDGES = {"U_START": (0, 0), "U_END": (0, 1), "V_START": (1, 0), "V_END": (1, 1)}   # (0: u fixed / 1: v fixed, end)


def _edge_iso(S, code, n=400):
    """(along_u, fixed parameter) of a surface edge."""
    (u0, u1), (v0, v1) = _domain(S)
    k, e = EDGES[code]
    return (True, (v0, v1)[e]) if k == 1 else (False, (u0, u1)[e])


ISOS = ("ISO_U", "ISO_V")
ROWS = tuple(EDGES) + ISOS


def _cos_of(ob):
    """(surface name, uv polyline) of a curve on surface (Surfcore curve with sc_cos), else None."""
    if ob is None:
        return None
    raw = ob.get("sc_cos")
    if not raw:
        return None
    try:
        d = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not d.get("surface") or object_named(d["surface"]) is None or len(d.get("uv") or []) < 2:
        return None
    return d["surface"], d["uv"]


def _line_tangents(q):
    """The directions at both ends of every segment of a polyline that stands for a smooth curve (second order, also at
    its ends); where it turns by more than 10 degrees the segments' own."""
    d = np.diff(q, axis=0)
    ln = np.maximum(np.linalg.norm(d, axis=1), 1e-300)
    d = d / ln[:, None]
    ta, tb = d.copy(), d.copy()
    if len(d) > 1:
        smooth = np.einsum("ij,ij->i", d[:-1], d[1:]) > math.cos(math.radians(10.0))
        mid = (d[:-1] * ln[1:, None] + d[1:] * ln[:-1, None]) / (ln[:-1] + ln[1:])[:, None]
        tb[:-1][smooth] = mid[smooth]
        ta[1:][smooth] = mid[smooth]
        if smooth[0]:
            ta[0] = 2 * d[0] - tb[0]
        if smooth[-1]:
            tb[-1] = 2 * d[-1] - ta[-1]
    return ta, tb


def primary_row(S, code, iso_value=0.5, cos_uv=None):
    """The primary row of Surface Array (Alias: a surface edge, an isoparm or a curve on surface):
    {"uv": (m, 2) points, "s": their arc lengths, "closed", "dir": "U" / "V" (the isoparm direction; None for a
    curve on surface), "inward": +1 / -1 into the surface from an edge (None inside it), "frac": Start / End -> arc
    length fraction (an isoparm's parameter fraction; a curve on surface's arc length fraction)}."""
    sc = _sc()
    (u0, u1), (v0, v1) = _domain(S)
    if code == "COS":
        uv = np.array(cos_uv, dtype=float)[:, :2]
        ta, tb = _line_tangents(uv)
        fr = np.linspace(0.0, 1.0, 9)[:-1, None]
        duv = np.vstack([a_ + (b_ - a_) * fr for a_, b_ in zip(ta, tb)] + [tb[-1:]])
        seg = [a_ + (b_ - a_) * fr for a_, b_ in zip(uv[:-1], uv[1:])]
        uv = np.vstack(seg + [uv[-1:]])
        P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0])
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        closed = float(np.linalg.norm(P[0] - P[-1])) <= 1e-9 * max(float(s[-1]), 1e-12)
        return {"uv": uv, "s": s, "closed": closed, "dir": None, "inward": None, "duv": duv,
                "frac": lambda f: min(max(float(f), 0.0), 1.0)}
    if code in ISOS:
        along_u = code == "ISO_V"                    # ISO_V: v fixed, running along U
        lo2, hi2 = (v0, v1) if along_u else (u0, u1)
        fixed = lo2 + min(max(float(iso_value), 0.0), 1.0) * (hi2 - lo2)
        inward = None
    else:
        along_u, fixed = _edge_iso(S, code)
        inward = 1 if EDGES[code][1] == 0 else -1    # from the start edge the way in is +parameter
    ts, s, closed = _iso_table(S, along_u, fixed)
    uv = np.array([(float(t), fixed) if along_u else (fixed, float(t)) for t in ts])
    lo, hi = (u0, u1) if along_u else (v0, v1)
    L = float(s[-1])

    def frac(f):                                     # an isoparm parameter fraction -> arc length fraction
        t = lo + min(max(float(f), 0.0), 1.0) * (hi - lo)
        return float(np.interp(t, ts, s)) / L if L > 1e-15 else 0.0
    return {"uv": uv, "s": s, "closed": closed, "dir": "U" if along_u else "V", "inward": inward, "frac": frac}


def _uv_line(S, sc, dom, uv, d):
    """A straight line in uv from uv along d to the domain's edge: (uv points, arc lengths)."""
    (u0, u1), (v0, v1) = dom
    tmax = math.inf
    for k, (lo, hi) in enumerate(((u0, u1), (v0, v1))):
        if d[k] > 1e-300:
            tmax = min(tmax, (hi - uv[k]) / d[k])
        elif d[k] < -1e-300:
            tmax = min(tmax, (lo - uv[k]) / d[k])
    tmax = 0.0 if not math.isfinite(tmax) else max(tmax, 0.0)
    uvs = np.array(uv, dtype=float)[None, :] + np.linspace(0.0, tmax, 201)[:, None] * np.asarray(d, dtype=float)
    P = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uvs])[0])
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return uvs, sl


def nearest_edge(S, w):
    """The surface edge nearest the world point w (Alias picks the surface curve under the cursor)."""
    sc = _sc()
    w = np.asarray(w, dtype=np.float64)
    best, code_best = None, "V_START"
    for code in EDGES:
        along_u, fixed = _edge_iso(S, code)
        ts, _s, _c = _iso_table(S, along_u, fixed, n=200)
        P = np.array(sc.surface_eval(S, [(float(t), fixed) if along_u else (fixed, float(t)) for t in ts])[0])
        a, b = P[:-1], P[1:]
        ab = b - a
        tt = np.clip(np.einsum("ij,ij->i", w - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300), 0, 1)
        d = float(np.min(np.linalg.norm(a + tt[:, None] * ab - w, axis=1)))
        if best is None or d < best:
            best, code_best = d, code
    return code_best


def cos_chain(context, ob):
    """Surface Array's Chain Select (not compared with Alias): the curve on surface ob with the visible curves on the same surface going
    on into it tangentially (trimtool.chain_of, 1 degree), in run order, as [[name, reversed], ...] (one member: ob alone)."""
    from .chainrun import link
    from .curveedit import world
    from .trimtool import chain_of
    cos = _cos_of(ob)
    if cos is None:
        return [[ob.name, False]]
    group = [ob] + [c for c in chain_of(context, ob) if (_cos_of(c) or (None,))[0] == cos[0]]
    members, _closed = link(_sc(), [world(c) for c in group])[0]          # (the first run holds ob)
    return [[group[i].name, bool(r)] for i, r in members]


def chain_uv(chain):
    """The uv polylines of a run of curves on surface [[name, reversed], ...] joined end to end (each turned where its ends say so),
    or None when a member is missing."""
    lines = []
    for n, _r in chain:
        c = _cos_of(object_named(n))
        if c is None:
            return None
        lines.append(np.array(c[1], dtype=float)[:, :2])
    if len(lines) > 1:                                # the first one runs toward the second
        a, b = lines[0], lines[1]
        if min(np.linalg.norm(a[0] - b[0]), np.linalg.norm(a[0] - b[-1])) < min(np.linalg.norm(a[-1] - b[0]), np.linalg.norm(a[-1] - b[-1])):
            lines[0] = a[::-1]
    out = lines[0]
    for q in lines[1:]:
        if np.linalg.norm(q[-1] - out[-1]) < np.linalg.norm(q[0] - out[-1]):
            q = q[::-1]
        out = np.vstack([out, q[1:]])
    return out.tolist()


def _lin(i, n, f):
    """Alias' scale along a row: 1 at the first copy, f at the last, linear in between."""
    return 1.0 + (f - 1.0) * i / (n - 1) if n > 1 else 1.0


def surface_placements(o, pivot, surface_names):
    """[(key, 4x4)] for Surface Array (as Alias 2027.1): the primary row along a surface edge (Start / End are edge
    parameters, Number from end to end at equal arc lengths), secondary rows out across the surface from each copy
    of it; Number Per Side counts the primary copy and spreads the rows to the edge (End), Spacing steps that far,
    Number + Spacing takes that many steps. Primary Offset pulls the secondary copies of copy i back toward the edge
    by i x Offset (Stagger: the odd copies by Offset), secondary Offset moves row k k x Offset on along the edge
    (Stagger: the even rows, the primary row too); clamped at the surface's edges. Scales run linearly to Scale,
    the two multiply."""
    from .importing import TRIM_KEY
    from .surftools import surface_world
    sc = _sc()
    p0 = np.asarray(pivot, dtype=np.float64)
    out = []
    for si, name in enumerate(surface_names):
        cos = _cos_of(object_named(name))
        if cos and (o.get("chains") or {}).get(name):     # Chain Select: the run of curves on surface as one row
            cos = (cos[0], chain_uv(o["chains"][name]) or cos[1])
        sname = cos[0] if cos else name
        S = surface_world(sname)
        ob = object_named(sname)
        loops = json.loads(ob[TRIM_KEY])["loops"] if TRIM_KEY in ob else None
        dom = _domain(S)
        (u0, u1), (v0, v1) = dom
        size = float(np.linalg.norm(np.ptp(np.array(S[6], dtype=float), axis=0))) or 1.0
        code = "COS" if cos else ((o.get("edges") or {}).get(name)
                                  or (o.get("edge") if o.get("edge") in ROWS else "V_START"))
        row = primary_row(S, code, o.get("iso_value", 0.5), cos[1] if cos else None)
        uvr, sl, closed, prim_dir, inward = row["uv"], row["s"], row["closed"], row["dir"], row["inward"]
        L = float(sl[-1])
        frac_s = row["frac"]
        st = stations(L, frac_s(o["start_1"]), frac_s(o["end_1"]), o["specify_1"], o["number_1"], o["spacing_1"],
                      o["specify_1"] == "NUMBER", closed)
        n1 = len(st)
        cross = None if prim_dir is None else ("V" if prim_dir == "U" else "U")
        dirn = o["direction"]
        if dirn == "PERPENDICULAR" and o.get("perp_space", "UV") == "UV":
            dirn = cross or "UVPERP"                       # an isoparm row: the other isoparm; a curve: in uv
        # (the way out, + toward the other parameter or left of a curve; the side the rotation counts; the End used).
        # Alias: Perpendicular's positive side is the right of the row's direction (U x V up), U / V's the parameter's
        flip = -1 if o["direction"] == "PERPENDICULAR" and prim_dir != "V" else 1
        if inward is not None and dirn != prim_dir:
            sides = ((inward, inward * flip, inward),)     # across an edge: only into the surface
        else:
            sides = [(lb * flip, lb, lb) for lb in {"POSITIVE": (1,), "NEGATIVE": (-1,), "BOTH": (1, -1)}[o["side"]]]

        def base(s):
            s = min(max(s, 0.0), L)
            if L <= 1e-15:
                return float(uvr[0, 0]), float(uvr[0, 1])
            return float(np.interp(s, sl, uvr[:, 0])), float(np.interp(s, sl, uvr[:, 1]))

        def row_tangent(s):
            """A curve on surface's unit 3D tangent at arc length s."""
            g, (uu, vv) = row_duv(s), base(s)
            _p, _n, _tu, _tv, Su, Sv = _local(S, sc, uu, vv, dom)
            return _unit(g[0] * Su + g[1] * Sv)

        def row_duv(s):
            """A curve on surface's direction in u and v at arc length s."""
            return np.array([np.interp(min(max(s, 0.0), L), sl, row["duv"][:, q]) for q in (0, 1)])

        def place(key, uv, i, k, scale, t_row=None, turn=1):
            uu, vv = min(max(uv[0], u0), u1), min(max(uv[1], v0), v1)
            if loops and not o["ignore_internal_trim"] and \
                    not _inside(loops, uu, vv, 1e-9 * max(u1 - u0, v1 - v0)):
                return
            p, n, tu, tv, _su, _sv = _local(S, sc, uu, vv, dom)
            if prim_dir is not None:
                t = tu if prim_dir == "U" else tv
            else:                                          # a curve on surface: its tangent, in the tangent plane
                t = _unit(t_row - float(t_row @ n) * n)
            R = {"NONE": np.eye(3), "TANGENT": _x_to(t)}.get(o["orientation"], None)
            if R is None:
                R = _frame(t, n)
            off = o["pos_u"] * tu + o["pos_v"] * tv + o["pos_n"] * n
            ex = [o["rot_" + a] + (i * o[f"inc_{a}_1"] if o["rotation_1"] else 0.0)
                  + (k * turn * o[f"inc_{a}_2"] if o["rotation_2"] else 0.0) for a in "xyz"]
            out.append((key, _T(p + off) @ _R3(R @ _euler(*ex)) @ _S(scale) @ _T(-p0)))

        paths = {}

        def path(s, sign):
            key = (round(s, 12), sign)
            if key not in paths:
                uvb = base(s)
                _p, n0, tu0, tv0, _a, _b = _local(S, sc, uvb[0], uvb[1], dom)
                t0 = (tu0 if prim_dir == "U" else tv0) if prim_dir is not None else row_tangent(s)
                sgn = sign
                if dirn == "PERPENDICULAR" and prim_dir is not None:   # 3D: positive toward + the other parameter
                    tc = tv0 if prim_dir == "U" else tu0
                    sgn = sign * (1 if float(np.cross(n0, t0) @ tc) >= 0 else -1)
                if dirn == "UVPERP":                       # at right angles to the curve in (normalised) uv
                    g = row_duv(s)
                    span = np.array([u1 - u0, v1 - v0])
                    gn = g / span
                    ln = float(np.linalg.norm(gn))
                    d = np.array([-gn[1], gn[0]]) / (ln or 1.0) * span * sign
                    paths[key] = _uv_line(S, sc, dom, uvb, d)
                else:
                    paths[key] = _side_path(S, sc, dom, uvb, dirn, sgn, t0, size)
            return paths[key]

        def shift_2(k):                                    # secondary Offset: along the edge
            if o["stagger_2"]:
                return o["offset_2"] if k % 2 == 0 else 0.0
            return k * o["offset_2"]

        def pull_1(i):                                     # primary Offset: back toward the edge
            if o["stagger_1"]:
                return o["offset_1"] if i % 2 else 0.0
            return i * o["offset_1"]

        for i, s in enumerate(st):
            sc1 = _lin(i, n1, o["scale_1"])
            s0 = min(max(s + shift_2(0), 0.0), L)
            t_i = row_tangent(s0) if prim_dir is None else None
            place((si, i, 0, 0), base(s0), i, 0, sc1, t_i)
            for sign, turn, end in sides:
                frac = o["positive_end"] if end > 0 else o["negative_end"]
                uvs, sp = path(s, sign)
                reach = float(sp[-1]) * frac
                if reach <= 1e-9 * size:
                    continue
                d, n2, spec = o["spacing_2"], max(1, o["number_2"]), o["specify_2"]
                if spec == "NUMBER":
                    ds = [k * reach / (n2 - 1) for k in range(1, n2)] if n2 > 1 else []
                elif spec == "NUMBER_SPACING":
                    ds = [k * d for k in range(1, n2 + 1) if d > 1e-15 and k * d <= reach * (1 + 1e-6)]
                elif d <= 1e-15:
                    ds = []
                elif o.get("range_fit_2"):
                    m = max(1, int(round(reach / d)))
                    ds = [k * reach / m for k in range(1, m + 1)]
                else:
                    ds = [k * d for k in range(1, MAX_COPIES) if k * d <= reach * (1 + 1e-6)]
                rows = len(ds) + 1
                for k, dist in enumerate(ds, 1):
                    uvs_k, sp_k = path(min(max(s + shift_2(k), 0.0), L), sign)
                    dk = min(max(dist - pull_1(i), 0.0), float(sp_k[-1]))
                    uv2 = (float(np.interp(dk, sp_k, uvs_k[:, 0])), float(np.interp(dk, sp_k, uvs_k[:, 1])))
                    place((si, i, sign, k), uv2, i, k, sc1 * _lin(k, rows, o["scale_2"]), t_i,
                          turn)
                    if len(out) > MAX_COPIES:
                        return out[:MAX_COPIES]
    return out[:MAX_COPIES]


# ---------------------------------------------------------------------------- copies

def _pivot(ob):
    return np.array(ob.matrix_world, dtype=np.float64)[:3, 3]


def _home_collections(ob):
    """Where a copy goes: the original's collections, but not a shell's own collection (a copy is not a member)."""
    shell = ob.get("sc_shell")
    out = []
    for c in ob.users_collection:
        if shell and c.name == shell:
            par = next((p for p in bpy.data.collections if c.name in p.children), None)
            c = par or bpy.context.scene.collection
        if c not in out:
            out.append(c)
    return out


def duplicate(ob):
    """A copy of the object and its children (the display mesh, group members ...), with their own data."""
    from . import fresh_displays

    def rec(o, parent_copy, colls):
        c = o.copy()
        if o.data is not None:
            c.data = o.data.copy()
        for k in STRIP:
            if k in c:
                del c[k]
        for coll in colls:
            coll.objects.link(c)
        if parent_copy is not None:
            c.parent = parent_copy
            c.matrix_parent_inverse = o.matrix_parent_inverse.copy()
        fresh_displays.add(c.name)
        for ch in o.children:          # the display goes where its owner goes; other children keep their homes
            rec(ch, c, colls if ch.get("sc_display") or not ch.users_collection else _home_collections(ch))
        return c
    return rec(ob, None, _home_collections(ob))


def _transform_input_points(cp, M):
    """A curve's points as entered (world space) move with the copy."""
    from .curves import INPUT_CV_KEY, INPUT_KEY
    for key in (INPUT_KEY, INPUT_CV_KEY):
        flat = list(cp.get(key, ()))
        if flat and len(flat) % 3 == 0:
            P = np.array(flat, dtype=np.float64).reshape(-1, 3)
            P = P @ M[:3, :3].T + M[:3, 3]
            cp[key] = [float(x) for x in P.ravel()]


def _is_geometry(ob):
    from . import is_surface
    from .curves import is_sc_curve
    return is_surface(ob) or is_sc_curve(ob)


def _placements(kind, o, ref, inputs):
    if kind == "ARRAY":
        return array_placements(o, _pivot(ref))
    if kind == "PATH":
        return path_placements(o, _pivot(ref), inputs)
    return surface_placements(o, _pivot(ref), inputs)


_cache = {}


def _stamp(names):
    out = []
    for n in names:
        ob = object_named(n)
        if ob is None:
            out.append(None)
            continue
        out.append((n, tuple(round(x, 12) for r in ob.matrix_world for x in r),
                    hash(tuple(ob.get("sc_cv", []))), ob.get("sc_surface", ob.get("sc_curve", "")),
                    ob.get("sc_trim", "")))
    return repr(out)


def _placements_cached(spec):
    names = [spec["ref"]] + spec.get("inputs", []) + [n for ch in (spec["opts"].get("chains") or {}).values() for n, _r in ch]
    key = spec.get("group", "")
    stamp = json.dumps(spec["opts"], sort_keys=True) + _stamp(names)
    hit = _cache.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    ref = object_named(spec["ref"])
    if ref is None:
        raise ValueError(f"the array's reference object {spec['ref']} is missing")
    res = {json.dumps(list(k)): M for k, M in _placements(spec["kind"], spec["opts"], ref, spec.get("inputs", []))}
    _cache[key] = (stamp, res)
    if len(_cache) > 64:
        _cache.pop(next(iter(_cache)))
    return res


def update_copy(cp, spec):
    """History: the copy takes its original's CVs (and trims) again and its place in the array."""
    from . import handchange, handmath
    from . import REPORT_KEY, is_surface, rebuild_display, surface_tuple
    from .curves import curve_tuple, is_sc_curve, rebuild_display as curve_display, write_curve
    from .degree_ui import write_surface
    from .importing import TRIM_KEY
    if cp.mode == 'EDIT':
        return
    src = object_named(spec["source"])
    if src is None:
        raise ValueError(f"the original {spec['source']} is missing")
    places = _placements_cached(spec)
    M = places.get(json.dumps(list(spec["key"])))
    if M is None:
        cp[REPORT_KEY] = "History: this copy is no longer part of the array"
        return
    want = M @ np.array(src.matrix_world, dtype=np.float64)
    change, kept, by_hand = None, "", is_surface(src) and is_surface(cp)
    if by_hand:
        S = surface_tuple(src)
        T = (*S[:6], handmath.put(want, S[6]).tolist(), S[7])
        T, change, kept = handchange.adapt(cp, T, spec)             # (what was changed on the copy by hand stays)
        if change is not None:
            if change["moved"] is not None:
                want = change["moved"] @ want
            S = (*T[:6], [tuple(p) for p in handmath.put(np.linalg.inv(want), T[6]).tolist()], T[7])
        same = S == surface_tuple(cp) and src.get(TRIM_KEY) == cp.get(TRIM_KEY)
    elif is_sc_curve(src) and is_sc_curve(cp):
        S = curve_tuple(src)
        same = S == curve_tuple(cp)
    else:
        same = True
    if not same and is_surface(src):
        write_surface(cp, S)
        if TRIM_KEY in src:
            cp[TRIM_KEY] = src[TRIM_KEY]
        elif TRIM_KEY in cp:
            del cp[TRIM_KEY]
        rebuild_display(cp)
    elif not same:
        write_curve(cp, S)
        curve_display(cp)
    size = max(1.0, np.abs(want).max())
    # (after an undo the world matrix can be another one than the object's own values give)
    if np.abs(np.array(cp.matrix_world, dtype=np.float64) - want).max() > 1e-12 * size \
            or cp.parent is None and np.abs(np.array(cp.matrix_basis, dtype=np.float64) - want).max() > 1e-5 * size:
        cp.matrix_world = Matrix(want.tolist())
    if by_hand:
        handchange.note(cp, spec, change)
    if REPORT_KEY in cp or kept:
        cp[REPORT_KEY] = kept


def _inputs(context):
    """The picked objects in pick order (a display maps to its owner); children of picked objects go with them."""
    from .prompts import _picked_inputs
    obs = [o for o in _picked_inputs(context) if not o.get("sc_display")]
    names = {o.name for o in obs}

    def under_picked(o):
        p = o.parent
        while p is not None:
            if p.name in names:
                return True
            p = p.parent
        return False
    return [o for o in obs if not under_picked(o)]


def _split(obs, want):
    """(objects to copy, targets): the trailing run of `want` objects (curves / surfaces) are the targets; when every
    pick is one, only the last one is."""
    n = 0
    for o in reversed(obs):
        if want(o):
            n += 1
        else:
            break
    if n == len(obs):
        n = 1
    return obs[:len(obs) - n], obs[len(obs) - n:]


def make_copies(context, op, kind, originals, inputs, opts, history):
    """Copy every original to every place; history links per copy. Returns the copies."""
    import uuid
    from .surftools import BUILD_KEY
    ref = originals[0]
    places = _placements(kind, opts, ref, [o.name for o in inputs])
    if len(places) * len(originals) > MAX_COPIES:
        raise ValueError(f"{len(places) * len(originals)} copies: more than {MAX_COPIES}")
    group = uuid.uuid4().hex[:12]
    made = []
    for src in originals:
        Mw = np.array(src.matrix_world, dtype=np.float64)
        for key, M in places:
            cp = duplicate(src)
            cp.matrix_world = Matrix((M @ Mw).tolist())
            _transform_input_points(cp, M)
            if history and _is_geometry(src):
                from . import is_surface
                names = list(dict.fromkeys([src.name, ref.name] + [o.name for o in inputs]
                                           + [c[0] for c in map(_cos_of, inputs) if c]
                                           + [n for ch in (opts.get("chains") or {}).values() for n, _r in ch]))
                cur = [n for n in names if not is_surface(bpy.data.objects[n])]
                srf = [n for n in names if is_surface(bpy.data.objects[n])]
                cp[BUILD_KEY] = json.dumps({"tool": TOOL, "kind": kind, "source": src.name, "ref": ref.name,
                                            "inputs": [o.name for o in inputs], "key": list(key), "group": group,
                                            "opts": opts, "curves": cur, "surfaces": srf})
            made.append(cp)
    return made


def _select(context, obs):
    from . import remember_selection, sync_display_selection
    for o in context.selected_objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    if obs:
        context.view_layer.objects.active = obs[-1]
    sync_display_selection(context.view_layer)
    remember_selection(context.view_layer)


def _opts(op, names):
    return {n: getattr(op, n) for n in names}


def _run(op, context, kind, originals, inputs, opts):
    context.view_layer.update()
    try:
        made = make_copies(context, op, kind, originals, inputs, opts, op.create_history)
    except ValueError as e:
        op.report({'WARNING'}, f"{op.bl_label}: {e}")
        return {'CANCELLED'}
    _select(context, made)
    op.report({'INFO'}, f"{op.bl_label}: {len(made)} cop{'y' if len(made) == 1 else 'ies'} of "
                        f"{len(originals)} object(s)" + (" (with history)" if op.create_history else ""))
    return {'FINISHED'} if made else {'CANCELLED'}


# ---------------------------------------------------------------------------- operators

def _section(lay, title, active=True):
    box = lay.box()
    box.active = active
    box.label(text=title)
    return box.column(align=True)


ARRAY_NAMES = ("plane", "mode", "number_1", "spacing_1", "offset_1", "scale_1", "stagger_1", "mirror_1", "number_2",
               "spacing_2", "offset_2", "scale_2", "stagger_2", "mirror_2", "radial_number", "radial_spacing",
               "radial_offset", "radial_scale", "radial_stagger", "angular_number", "angle", "angular_offset",
               "angular_scale", "angular_stagger", "fit_to_circle", "scale_position", "rotate_duplicates",
               "grow_radially", "center_original")


def _stagger_update(flag, off, keep, half_of):
    """Alias' option window: switching Stagger on keeps the plain Offset and sets Offset to half the Spacing (Angle);
    switching it off brings the plain Offset back (alias_check/ARRAY_2027.md). Blender sets an operator's options in
    their order of definition, so each Stagger is defined before its Offset: a scripted call that passes both gets
    its Offset."""
    def update(self, context):
        if getattr(self, flag):
            setattr(self, keep, getattr(self, off))
            setattr(self, off, 0.5 * getattr(self, half_of))
        else:
            setattr(self, off, getattr(self, keep))
    return update


class SURFCORE_OT_array_tool(bpy.types.Operator):
    """Array: copies of the picked objects in a linear grid or radially in rings (Alias' Array tool)"""
    bl_idname = "surfcore.array_tool"
    bl_label = "Array"
    bl_options = {'REGISTER', 'UNDO'}

    plane: EnumProperty(name="Plane", items=[("XY", "XY", ""), ("XZ", "XZ", ""), ("YZ", "YZ", "")], default="XY",
                        description="The plane of the array (Alias mo_arraytool_plane 0 = XY)")
    mode: EnumProperty(name="Mode", items=[("LINEAR", "Linear", "A grid of copies along Axis 1 and Axis 2"),
                                           ("RADIAL", "Radial", "Rings of copies about the plane's normal")],
                       default="LINEAR")
    # Linear: Axis 1 / Axis 2 (Alias dimx, spacingx, posoffx, scalex, staggerx, mirrorx and the y keys)
    number_1: IntProperty(name="Number", default=5, min=1, max=1000, description="Copies along Axis 1 (with the original)")
    spacing_1: FloatProperty(name="Spacing", default=0.1, unit='LENGTH', description="Distance between copies")
    stagger_1: BoolProperty(name="Stagger", default=False,
                            description="Offset moves every other row instead of shearing them",
                               update=_stagger_update("stagger_1", "offset_1", "offset_keep_1", "spacing_1"))
    offset_1: FloatProperty(name="Offset", default=0.0, unit='LENGTH',
                            description="Each row along Axis 2 shifted this much further along Axis 1 (with Stagger: "
                                        "every other row by this much)")
    scale_1: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                           description="The last copy along the axis is scaled by this, the others in between linearly")
    offset_keep_1: FloatProperty(default=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    mirror_1: BoolProperty(name="Mirror", default=False, description="The copies also on the negative side")
    number_2: IntProperty(name="Number", default=5, min=1, max=1000, description="Copies along Axis 2 (with the original)")
    spacing_2: FloatProperty(name="Spacing", default=0.1, unit='LENGTH', description="Distance between copies")
    stagger_2: BoolProperty(name="Stagger", default=False,
                            description="Offset moves every other column instead of shearing them",
                               update=_stagger_update("stagger_2", "offset_2", "offset_keep_2", "spacing_2"))
    offset_2: FloatProperty(name="Offset", default=0.0, unit='LENGTH',
                            description="Each column along Axis 1 shifted this much further along Axis 2 (with "
                                        "Stagger: every other column by this much)")
    scale_2: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                           description="The last copy along the axis is scaled by this, the others in between linearly")
    offset_keep_2: FloatProperty(default=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    mirror_2: BoolProperty(name="Mirror", default=False, description="The copies also on the negative side")
    # Radial: Radial (rings) and Angular (around)
    radial_number: IntProperty(name="Number", default=5, min=1, max=1000,
                               description="Rings (Center Original: the original counts as the first)")
    radial_spacing: FloatProperty(name="Spacing", default=0.1, unit='LENGTH', description="Distance between the rings")
    radial_stagger: BoolProperty(name="Stagger", default=False, description="Offset moves every other copy around instead of each further",
                                    update=_stagger_update("radial_stagger", "radial_offset", "radial_offset_keep", "radial_spacing"))
    radial_offset: FloatProperty(name="Offset", default=0.0, unit='LENGTH',
                                 description="Copy k around is k x Offset further out (with Stagger: every other copy)")
    radial_scale: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                                description="The outermost ring is scaled by this, the rings in between linearly")
    radial_offset_keep: FloatProperty(default=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    angular_number: IntProperty(name="Number", default=5, min=1, max=1000, description="Copies around each ring")
    angle: FloatProperty(name="Angle", default=72.0, min=-360.0, max=360.0, description="Degrees between the copies")
    angular_stagger: BoolProperty(name="Stagger", default=False,
                                  description="Offset turns every other ring instead of each further",
                                     update=_stagger_update("angular_stagger", "angular_offset", "angular_offset_keep", "angle"))
    angular_offset: FloatProperty(name="Offset", default=0.0, min=-360.0, max=360.0,
                                  description="Ring m is turned m x Offset degrees on (with Stagger: every other ring)")
    angular_scale: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                                 description="The last copy around is scaled by this, the ones in between linearly")
    angular_offset_keep: FloatProperty(default=0.0, options={'HIDDEN', 'SKIP_SAVE'})
    fit_to_circle: BoolProperty(name="Fit to Circle", default=False,
                                description="The copies spread evenly over 360 degrees")
    # Control Options
    scale_position: BoolProperty(name="Scale Position", default=False,
                                 description="Each gap is Spacing times the mean scale of the two copies beside it")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The copies follow when the original changes")
    rotate_duplicates: BoolProperty(name="Rotate Duplicates", default=False,
                                    description="Radial: the copies turn with their angle (off: they only move)")
    grow_radially: BoolProperty(name="Grow Radially", default=False,
                                description="Radial: ring m gets m times the copies, Angle / m apart")
    center_original: BoolProperty(name="Center Original", default=True,
                                  description="Radial: the original is the centre (off: it is on the first ring, "
                                              "the centre Radial Spacing along +Axis 1)")

    def draw(self, context):
        lay = self.layout
        lay.row().prop(self, "plane", expand=True)
        lay.row().prop(self, "mode", expand=True)
        if self.mode == "LINEAR":
            for ax in ("1", "2"):
                col = _section(lay, "Axis " + ax)
                for n in ("number_", "spacing_", "offset_", "scale_"):
                    col.prop(self, n + ax)
                row = col.row()
                row.prop(self, "stagger_" + ax)
                row.prop(self, "mirror_" + ax)
        else:
            col = _section(lay, "Radial")
            for n in ("number", "spacing", "offset", "scale", "stagger"):
                col.prop(self, "radial_" + n)
            col = _section(lay, "Angular")
            col.prop(self, "angular_number")
            r = col.row()
            r.active = not self.fit_to_circle
            r.prop(self, "angle")
            for n in ("offset", "scale", "stagger"):
                col.prop(self, "angular_" + n)
            col.prop(self, "fit_to_circle")
        col = _section(lay, "Control Options")
        col.prop(self, "scale_position")
        col.prop(self, "create_history")
        if self.mode == "RADIAL":
            col.prop(self, "rotate_duplicates")
            col.prop(self, "grow_radially")
            col.prop(self, "center_original")

    def execute(self, context):
        obs = _inputs(context)
        if not obs:
            self.report({'INFO'}, "Array: pick the objects to copy first")
            return {'CANCELLED'}
        return _run(self, context, "ARRAY", obs, [], _opts(self, ARRAY_NAMES))


SPECIFY = [("SPACING", "Spacing", "Copies a set distance apart"), ("NUMBER", "Number", "A set number of copies")]
ORIENT = [("NONE", "None", "The copies only move"),
          ("TANGENT", "Tangent", "The copies' X axis turned onto the tangent (smallest turn)"),
          ("NORMAL", "Normal", "The copies stand on the normal: X along the tangent, Z on the curve's normal "
                               "(rotation-minimising frame) or the surface normal")]
PATH_NAMES = ("specify", "number", "spacing", "start", "end", "scale", "pos_x", "pos_y", "pos_z", "rot_x", "rot_y",
              "rot_z", "inc_x", "inc_y", "inc_z", "orientation", "chain_select", "range_fit")


class SURFCORE_OT_path_array(bpy.types.Operator):
    """Path Array: copies of the picked objects at equal distances along curves, turned with the curve (stitch
    patterns). The curves picked last are the paths"""
    bl_idname = "surfcore.path_array"
    bl_label = "Path Array"
    bl_options = {'REGISTER', 'UNDO'}

    specify: EnumProperty(name="Specify", items=SPECIFY, default="SPACING")
    number: IntProperty(name="Number", default=10, min=1, max=MAX_COPIES, description="Copies per curve")
    spacing: FloatProperty(name="Spacing", default=0.1, min=0.0, unit='LENGTH', description="Arc length between copies")
    start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0,
                         description="Start of the range, as a fraction of the curve's length")
    end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0,
                       description="End of the range, as a fraction of the curve's length")
    scale: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                         description="Each copy along the curve is this much larger than the one before")
    pos_x: FloatProperty(name="X", default=0.0, unit='LENGTH', description="Position offset along the tangent")
    pos_y: FloatProperty(name="Y", default=0.0, unit='LENGTH', description="Position offset sideways")
    pos_z: FloatProperty(name="Z", default=0.0, unit='LENGTH', description="Position offset along the normal")
    rot_x: FloatProperty(name="X", default=0.0, description="Rotation offset about the copy's X (degrees)")
    rot_y: FloatProperty(name="Y", default=0.0, description="Rotation offset about the copy's Y (degrees)")
    rot_z: FloatProperty(name="Z", default=0.0, description="Rotation offset about the copy's Z (degrees)")
    inc_x: FloatProperty(name="X", default=0.0, description="Degrees added per copy about X")
    inc_y: FloatProperty(name="Y", default=0.0, description="Degrees added per copy about Y")
    inc_z: FloatProperty(name="Z", default=0.0, description="Degrees added per copy about Z")
    orientation: EnumProperty(name="Orientation", items=ORIENT, default="NORMAL")
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="The path curves (in pick order) as one chain: the copies run on across them")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The copies follow when the original or the curve changes")
    range_fit: BoolProperty(name="Range Fit", default=False,
                            description="The copies spread over the whole range, first at Start, last at End (Spacing "
                                        "is rounded to fit; Number off: copies in the middle of equal cells)")

    def draw(self, context):
        lay = self.layout
        lay.row().prop(self, "specify", expand=True)
        col = lay.column(align=True)
        col.prop(self, "spacing" if self.specify == "SPACING" else "number")
        col.prop(self, "start")
        col.prop(self, "end")
        col.prop(self, "scale")
        for title, pre in (("Position", "pos_"), ("Rotation", "rot_"), ("Incremental Rotation", "inc_")):
            lay.label(text=title)
            row = lay.row(align=True)
            for a in "xyz":
                row.prop(self, pre + a)
        col = _section(lay, "Control Options")
        col.prop(self, "orientation")
        for n in ("chain_select", "create_history", "range_fit"):
            col.prop(self, n)

    def execute(self, context):
        from .curves import is_sc_curve
        obs = _inputs(context)
        originals, paths = _split(obs, is_sc_curve)
        if not originals or not paths or not is_sc_curve(paths[-1]):
            self.report({'INFO'}, "Path Array: pick the objects to copy, then the path curve(s)")
            return {'CANCELLED'}
        return _run(self, context, "PATH", originals, paths, _opts(self, PATH_NAMES))


SURF_NAMES = ("pos_n", "pos_u", "pos_v", "rot_x", "rot_y", "rot_z", "specify_1", "number_1", "spacing_1", "start_1",
              "end_1", "scale_1", "offset_1", "stagger_1", "rotation_1", "inc_x_1", "inc_y_1", "inc_z_1", "direction",
              "perp_space", "side", "specify_2", "number_2", "spacing_2", "range_fit_2", "positive_end",
              "negative_end", "scale_2", "offset_2", "stagger_2", "rotation_2", "inc_x_2", "inc_y_2", "inc_z_2",
              "orientation", "ignore_internal_trim", "edge", "iso_value", "chain_select")
SPECIFY_N = [("NUMBER", "Number", "A set number of copies"), ("SPACING", "Spacing", "Copies a set distance apart")]
SPECIFY_2 = [("SPACING", "Spacing", "Rows a set distance apart, to the End"),
             ("NUMBER", "Number", "Rows from the primary row to the End, the primary row counted"),
             ("NUMBER_SPACING", "Number+Spacing", "That many rows beyond the primary row, Spacing apart (not past the "
                                                  "End)")]


def _direction_update(self, context):
    self.direction_set = True


def _side_update(self, context):
    self.side_set = True


def _offset_2_update(self, context):
    self.half_gap_2 = False


def _stagger_2_update(self, context):
    """Alias: switching the secondary Stagger on sets its Offset to half the primary row's gap (known only when the
    copies are placed: execute fills it in), off brings the plain Offset back."""
    if self.stagger_2:
        self.offset_keep_2 = self.offset_2
        self.offset_2 = 0.5 * self.spacing_1
        self.half_gap_2 = True
    else:
        self.offset_2 = self.offset_keep_2


class SURFCORE_OT_surface_array(bpy.types.Operator):
    """Surface Array: copies of the picked objects on surfaces, a primary row and secondary rows out from it, standing
    on the surface normal. The surfaces picked last are the targets"""
    bl_idname = "surfcore.surface_array"
    bl_label = "Surface Array"
    bl_options = {'REGISTER', 'UNDO'}

    pos_n: FloatProperty(name="N", default=0.0, unit='LENGTH', description="Position offset along the normal")
    pos_u: FloatProperty(name="U", default=0.0, unit='LENGTH', description="Position offset along U")
    pos_v: FloatProperty(name="V", default=0.0, unit='LENGTH', description="Position offset along V")
    rot_x: FloatProperty(name="X", default=0.0, description="Rotation offset about the copy's X (degrees)")
    rot_y: FloatProperty(name="Y", default=0.0, description="Rotation offset about the copy's Y (degrees)")
    rot_z: FloatProperty(name="Z", default=0.0, description="Rotation offset about the copy's Z (degrees)")
    # Primary (Alias specify_1, number_1, spacing_1, rngstart, rngend, scalefactor_1, incroffset_1, stagger_1,
    # enablerotation_1, x/y/zincrementalrotationaloffset_1)
    specify_1: EnumProperty(name="Specify", items=SPECIFY_N, default="NUMBER")
    number_1: IntProperty(name="Number", default=3, min=1, max=1000, description="Copies in the primary row")
    spacing_1: FloatProperty(name="Spacing", default=0.1, min=0.0, unit='LENGTH',
                             description="Distance between the copies of the primary row")
    start_1: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0,
                           description="Where the primary row starts, as a fraction of the surface's length")
    end_1: FloatProperty(name="End", default=1.0, min=0.0, max=1.0,
                         description="Where the primary row ends, as a fraction of the surface's length")
    scale_1: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                           description="The last copy of the primary row is scaled by this, the others in between "
                                       "linearly")
    stagger_1: BoolProperty(name="Stagger", default=False,
                            description="Offset pulls the secondary copies of every other primary copy back (Alias "
                                        "sets Offset to half the secondary Spacing)",
                            update=_stagger_update("stagger_1", "offset_1", "offset_keep_1", "spacing_2"))
    offset_1: FloatProperty(name="Offset", default=0.0, unit='LENGTH',
                            description="The secondary copies of primary copy i come i x Offset back toward the "
                                        "primary row (with Stagger: those of every other copy by Offset)")
    offset_keep_1: FloatProperty(default=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    rotation_1: BoolProperty(name="Rotation", default=False,
                             description="Each step along the primary row turns the copy by the incremental angles")
    inc_x_1: FloatProperty(name="X", default=0.0)
    inc_y_1: FloatProperty(name="Y", default=0.0)
    inc_z_1: FloatProperty(name="Z", default=0.0)
    # Secondary (Alias direction, uvdirection, specify_2, number_2, spacing_2, rngend_2, rngstart_2, scalefactor_2,
    # incroffset_2, stagger_2, enablerotation_2, *_2 incremental rotations)
    edge: EnumProperty(name="Edge", items=[("AUTO", "Picked", "The surface edge nearest where the surface was "
                                                              "picked (Alias picks the surface curve)"),
                                           ("U_START", "U Start", "The edge at the start of U (running along V)"),
                                           ("U_END", "U End", "The edge at the end of U (running along V)"),
                                           ("V_START", "V Start", "The edge at the start of V (running along U)"),
                                           ("V_END", "V End", "The edge at the end of V (running along U)"),
                                           ("ISO_U", "U Isoparm", "The isoparm at U = Isoparm (running along V)"),
                                           ("ISO_V", "V Isoparm", "The isoparm at V = Isoparm (running along U)")],
                       default="AUTO", description="The edge or isoparm the primary row runs along (a curve on "
                                                   "surface picked last instead of the surface is the row itself)")
    iso_value: FloatProperty(name="Isoparm", default=0.5, min=0.0, max=1.0,
                             description="Where the isoparm is, as a fraction of the surface's parameter range")
    direction: EnumProperty(name="Direction", items=[("U", "U", "Secondary rows along U"),
                                                     ("V", "V", "Secondary rows along V"),
                                                     ("PERPENDICULAR", "Perpendicular",
                                                      "Secondary rows at right angles to the primary row")],
                            default="U", update=_direction_update,
                            description="The way of the secondary rows (as Alias: set across the edge when the "
                                        "tool starts)")
    direction_set: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    perp_space: EnumProperty(name="Perpendicular", items=[("UV", "UV Space", "At right angles in the surface's "
                                                                             "parameters"),
                                                          ("3D", "3D Space", "At right angles in space, in the "
                                                                             "surface")], default="UV")
    side: EnumProperty(name="Side", items=[("POSITIVE", "Positive", ""), ("NEGATIVE", "Negative", ""),
                                           ("BOTH", "Both", "")], default="BOTH", update=_side_update,
                       description="Which side(s) get secondary rows (across an edge: only into the surface). U / V: "
                                   "toward the larger parameter is positive; Perpendicular: the right side of the "
                                   "curve")
    side_set: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    specify_2: EnumProperty(name="Specify", items=SPECIFY_2, default="NUMBER")
    number_2: IntProperty(name="Number Per Side", default=3, min=1, max=1000,
                          description="Number: rows with the primary row; Number+Spacing: rows beyond it")
    spacing_2: FloatProperty(name="Spacing", default=0.1, min=0.0, unit='LENGTH',
                             description="Distance between the rows")
    range_fit_2: BoolProperty(name="Range Fit", default=False,
                              description="Spacing: the rows spread evenly to the End, about Spacing apart")
    positive_end: FloatProperty(name="Positive End", default=1.0, min=0.0, max=1.0,
                                description="How far the rows reach on the positive side, as a fraction of the way "
                                            "to the surface's edge")
    negative_end: FloatProperty(name="Negative End", default=1.0, min=0.0, max=1.0,
                                description="How far the rows reach on the negative side, as a fraction of the way "
                                            "to the surface's edge")
    scale_2: FloatProperty(name="Scale", default=1.0, min=0.001, soft_max=10.0,
                           description="The last row is scaled by this, the rows in between linearly")
    stagger_2: BoolProperty(name="Stagger", default=False, update=_stagger_2_update,
                            description="Offset moves every other row (the primary row first) along the edge (Alias "
                                        "sets Offset to half the primary row's gap)")
    offset_2: FloatProperty(name="Offset", default=0.0, unit='LENGTH', update=_offset_2_update,
                            description="Row k moves k x Offset on along the edge (with Stagger: every other row by "
                                        "Offset)")
    offset_keep_2: FloatProperty(default=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    half_gap_2: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    rotation_2: BoolProperty(name="Rotation", default=False,
                             description="Each step out from the primary row turns the copy by the incremental angles")
    inc_x_2: FloatProperty(name="X", default=0.0)
    inc_y_2: FloatProperty(name="Y", default=0.0)
    inc_z_2: FloatProperty(name="Z", default=0.0)
    # Control Options
    orientation: EnumProperty(name="Orientation", items=ORIENT, default="NORMAL")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The copies follow when the original or the surface changes")
    ignore_internal_trim: BoolProperty(name="Ignore Internal Trim", default=False,
                                       description="Also place copies where the surface is trimmed away")
    # Alias' mo_surfacearr_chainselect (off)
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="Alias: off. A picked curve on surface brings the curves on the same surface going on "
                                           "into it tangentially: the primary row runs along all of them")

    def draw(self, context):
        lay = self.layout
        for title, keys in (("Position", ("pos_n", "pos_u", "pos_v")), ("Rotation", ("rot_x", "rot_y", "rot_z"))):
            lay.label(text=title)
            row = lay.row(align=True)
            for n in keys:
                row.prop(self, n)
        for sec, sfx in (("Primary", "1"), ("Secondary", "2")):
            col = _section(lay, sec)
            if sfx == "1":
                col.prop(self, "edge")
                if self.edge in ISOS:
                    col.prop(self, "iso_value")
            else:
                col.prop(self, "direction")
                if self.direction == "PERPENDICULAR":
                    col.prop(self, "perp_space")
                col.prop(self, "side")
            col.prop(self, "specify_" + sfx)
            spec = getattr(self, "specify_" + sfx)
            if spec in ("NUMBER", "NUMBER_SPACING"):
                col.prop(self, "number_" + sfx)
            if spec in ("SPACING", "NUMBER_SPACING"):
                col.prop(self, "spacing_" + sfx)
            if sfx == "1":
                col.prop(self, "start_1")
                col.prop(self, "end_1")
            else:
                col.prop(self, "positive_end")
                col.prop(self, "negative_end")
            col.prop(self, "scale_" + sfx)
            col.prop(self, "offset_" + sfx)
            row = col.row()
            row.prop(self, "stagger_" + sfx)
            row.prop(self, "rotation_" + sfx)
            if sfx == "2" and self.specify_2 == "SPACING":
                col.prop(self, "range_fit_2")
            if getattr(self, "rotation_" + sfx):
                row = col.row(align=True)
                for a in "xyz":
                    row.prop(self, f"inc_{a}_{sfx}")
        col = _section(lay, "Control Options")
        col.prop(self, "orientation")
        col.prop(self, "chain_select")
        col.prop(self, "create_history")
        col.prop(self, "ignore_internal_trim")

    def execute(self, context):
        from . import is_surface
        obs = _inputs(context)
        from .surftools import _pick_where, surface_world
        originals, targets = _split(obs, lambda o: is_surface(o) or _cos_of(o) is not None)
        if not originals or not targets or not (is_surface(targets[-1]) or _cos_of(targets[-1])):
            self.report({'INFO'}, "Surface Array: pick the objects to copy, then the surface(s) near the edge to "
                                  "follow (or a curve on surface)")
            return {'CANCELLED'}
        opts = _opts(self, SURF_NAMES)
        if self.chain_select:
            chains, seen = {}, set()
            for t in list(targets):
                if t.name in seen:                        # (a member of an earlier pick's run)
                    targets.remove(t)
                    continue
                if _cos_of(t):
                    ch = cos_chain(context, t)
                    seen.update(n for n, _r in ch)
                    if len(ch) > 1:
                        chains[t.name] = ch
            opts["chains"] = chains
        edges = {}
        for t in targets:
            if _cos_of(t):                                # a curve on surface: the row itself
                continue
            code = self.edge
            if code == "AUTO":
                w = _pick_where.get(t.name)
                code = nearest_edge(surface_world(t.name), w) if w is not None else "V_START"
            edges[t.name] = code
        opts["edges"] = edges
        first = edges.get(targets[0].name, "COS")
        if not self.direction_set:                        # Alias: Direction goes across the picked edge
            if first == "COS":                            # (Alias leaves it at U on a curve on surface)
                self.direction = "U"
            elif first in ISOS:
                self.direction = "U" if first == "ISO_U" else "V"
            else:
                self.direction = "V" if EDGES[first][0] == 1 else "U"
            opts["direction"] = self.direction
        if not self.side_set:                             # Alias: the inward side of a picked edge, else Both
            self.side = "BOTH" if first not in EDGES else "NEGATIVE" if EDGES[first][1] else "POSITIVE"
            opts["side"] = self.side
        if self.half_gap_2:                               # Alias: Stagger sets Offset to half the primary gap
            cos0 = _cos_of(targets[0])
            S = surface_world(cos0[0] if cos0 else targets[0].name)
            row = primary_row(S, first, self.iso_value, cos0[1] if cos0 else None)
            L = float(row["s"][-1])
            fa, fb = [row["frac"](f) for f in (self.start_1, self.end_1)]
            st = stations(L, fa, fb, self.specify_1, self.number_1, self.spacing_1, self.specify_1 == "NUMBER",
                          row["closed"])
            if len(st) > 1:
                self.offset_2 = 0.5 * (st[1] - st[0])
            self.half_gap_2 = False
            opts["offset_2"] = self.offset_2
        return _run(self, context, "SURFACE", originals, targets, opts)


CLASSES = (SURFCORE_OT_array_tool, SURFCORE_OT_path_array, SURFCORE_OT_surface_array)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
