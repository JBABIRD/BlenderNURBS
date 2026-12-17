# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Twist Rig and Bend Rig, after Alias 2027 (their geometric core).

Alias' tool clips: Twist Rig "Twists a surface or collection of surfaces about a single axis curve"; Bend Rig "Bends
selected geometry to conform to a curve that you create; or a continuous sequence of curves"; the axis: "Choose the
X, Y, or Z axis through the middle of the bounding box of the input targets."

Alias' rigs are interactive (twist handles, a bend axis, Commit / Revert of duplicated targets). Here they are tools
with options in the options window, the axis X / Y / Z through the middle of the targets' bounding box; undo plays the
part of Revert. After a Twist Rig from the palette its handles stand in the view (twistman.py: drag or type the angles,
Shift+click the axis to add one, Delete to remove one). Both move the CVs of the picked surfaces and curves (the shapes follow as their CVs do, as in any
CV deformation):

    Twist Rig   every CV turns about the axis by an angle going from Start Angle to End Angle along it
    Bend Rig    the targets' axis is laid onto the picked bend curve (the last picked curve), as Alias 2027.1: a CV
                at length s from the targets' middle along the axis and offset (a, b) across it goes to the curve's
                point at length Slide + s (Fit Length: the axis' length spread over the whole curve instead) plus
                a along the binormal, b against the normal of the curve's rotation-minimising frame that starts as
                its Frenet frame (a straight start: the normal T x Z)
"""
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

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


def parse_handles(text):
    """Twist handles typed as 'position:angle' pairs (position 0 .. 1 along the axis, angle in degrees), separated by
    commas or spaces: a sorted list of (position, radians). Raises ValueError on a malformed entry."""
    out = []
    for item in text.replace(";", ",").replace(" ", ",").split(","):
        item = item.strip()
        if not item:
            continue
        a, sep, b = item.partition(":")
        if not sep:
            raise ValueError(f"twist handle {item!r}: write position:angle (e.g. 0.5:90)")
        t = float(a)
        if not 0.0 <= t <= 1.0:
            raise ValueError(f"twist handle {item!r}: the position lies in 0 .. 1")
        out.append((t, math.radians(float(b))))
    return sorted(out)


TWIST_START, TWIST_END = 0.1, 0.9       # Alias 2027.1: the Start / End handles at 10 % / 90 % of the axis


def _smootherstep(f):
    f = np.clip(f, 0.0, 1.0)
    return f * f * f * (f * (6.0 * f - 15.0) + 10.0)


def angle_profile(t, a0, a1, handles=(), start=TWIST_START, end=TWIST_END):
    """The twist angle at the positions t (0 .. 1 along the axis), as Alias 2027.1's Twist Rig: Start's angle up to
    its handle (10 % of the axis), End's from its handle (90 %), between the handles (Start, the twist handles, End)
    eased by smootherstep (6f^5 - 15f^4 + 10f^3: no change of slope at a handle). Measured on a 10-span strip turned
    0 .. 90 deg: Alias' surface within 0.015 deg of this law."""
    xs = [start] + [h[0] for h in handles] + [end]
    ys = [a0] + [h[1] for h in handles] + [a1]
    t = np.asarray(t, dtype=float)
    out = np.full(t.shape, float(ys[0]))
    out = np.where(t >= xs[-1], float(ys[-1]), out)
    for k in range(len(xs) - 1):
        x0, x1 = xs[k], xs[k + 1]
        if x1 - x0 <= 1e-12:
            continue
        inside = (t >= x0) & (t < x1)
        out = np.where(inside, ys[k] + (ys[k + 1] - ys[k]) * _smootherstep((t - x0) / (x1 - x0)), out)
    return out if out.ndim else float(out)


def twist_points(P, axis, lo, hi, a0, a1, handles=()):
    """Points turned about the axis line (through the box middle) by a0 .. a1 (radians) along it (through the
    twist handles between)."""
    k = "XYZ".index(axis)
    i, j = [(1, 2), (2, 0), (0, 1)][k]               # right-handed about the axis
    c = (lo + hi) / 2
    span = (hi[k] - lo[k]) or 1.0
    out = P.copy()
    t = np.clip((P[:, k] - lo[k]) / span, 0.0, 1.0)
    a = angle_profile(t, a0, a1, handles)
    ca, sa = np.cos(a), np.sin(a)
    di, dj = P[:, i] - c[i], P[:, j] - c[j]
    out[:, i] = c[i] + ca * di - sa * dj
    out[:, j] = c[j] + sa * di + ca * dj
    return out


def twist_about_curve(P, crv, a0, a1, handles=()):
    """Points turned about the axis curve crv: each about the tangent at its closest curve point, by a0 .. a1
    (radians) along the curve's length."""
    L, C, T = _curve_frames(crv)
    out = np.empty_like(P)
    for m, p in enumerate(P):
        d = C[:-1] - p
        seg = C[1:] - C[:-1]
        ln2 = (seg * seg).sum(1)
        f = np.clip(-(d * seg).sum(1) / np.where(ln2 > 0, ln2, 1.0), 0.0, 1.0)
        foot = C[:-1] + seg * f[:, None]
        q = int(np.argmin(((foot - p) ** 2).sum(1)))
        t_ = T[q] + (T[q + 1] - T[q]) * f[q]
        t_ /= np.linalg.norm(t_)
        sv = L[q] + (L[q + 1] - L[q]) * f[q]
        a = float(angle_profile(sv / L[-1] if L[-1] > 0 else 0.0, a0, a1, handles))
        r = p - foot[q]
        out[m] = foot[q] + r * math.cos(a) + np.cross(t_, r) * math.sin(a) + t_ * (t_ @ r) * (1 - math.cos(a))
    return out


def _curve_frames(crv, n=400):
    """Arc-length table of a world curve: lengths, points, tangents, and a rotation-minimising normal / binormal."""
    import sys
    sc = sys.modules[__package__].sc
    res = sc.curve_samples(crv, max(8, n // max(1, len(crv[1]) - 2 * crv[0] - 1)), 0.0, 1.0, False)
    us = [r[0] for r in res]
    P = np.array([r[1] for r in res], dtype=float)
    T = np.array([sc.curve_eval(crv, float(u), 1)[1] for u in us], dtype=float)
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return L, P, T


def _start_binormal(crv, t0):
    """The Frenet binormal at the curve's start (T x N); where the curve starts straight, T x (T x Z) (Alias 2027.1:
    a straight bend axis along X stands a strip in X-Y up with its +Y side at -Z); Y in place of Z for a vertical
    start."""
    import sys
    sc = sys.modules[__package__].sc
    k0 = crv[1][crv[0]]
    d = [np.array(v, dtype=float) for v in sc.curve_eval(crv, float(k0), 2)]
    t = t0 / np.linalg.norm(t0)
    n = d[2] - (d[2] @ t) * t
    if np.linalg.norm(n) <= 1e-9 * max(1e-300, float(d[1] @ d[1])):
        up = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.999 else np.array([0.0, 1.0, 0.0])
        n = np.cross(t, up)
    n /= np.linalg.norm(n)
    return np.cross(t, n)


def bend_points(P, axis, lo, hi, crv, fit_length=False, slide=0.0, rotate=0.0, scale=1.0):
    """Points of targets laid along `axis` bent onto the world curve `crv` (see the module docstring); `slide`: where
    the targets' middle goes along the curve (its length from the start; Fit Length off); before that they are scaled
    about their middle and turned about the axis by rotate (radians)."""
    k = "XYZ".index(axis)
    i, j = [(1, 2), (2, 0), (0, 1)][k]
    c = (lo + hi) / 2
    if rotate or scale != 1.0:
        D, (cr, sr) = P - c, (math.cos(rotate), math.sin(rotate))
        Q = D.copy()
        Q[:, i], Q[:, j] = cr * D[:, i] - sr * D[:, j], sr * D[:, i] + cr * D[:, j]
        P, lo, hi = c + scale * Q, c + scale * (lo - c), c + scale * (hi - c)
    L, C, T = _curve_frames(crv, 4000)                # fine: the lengths along it within ~1e-4 mm
    # the frame at the start, as Alias 2027.1's Bend Rig: the first cross direction along the curve's Frenet binormal
    # there (a straight start: along T x (T x Z)), the second against its normal; then carried rotation-minimising
    N = [_start_binormal(crv, T[0])]
    for a, b in zip(T[:-1], T[1:]):                  # parallel transport (double reflection would do the same)
        N.append(_rotate_between(a, b, N[-1]))
    N = np.array(N)
    N -= (N * T).sum(axis=1, keepdims=True) * T
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    B = np.cross(T, N)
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

    def _fit(self):
        """(min degree, min spans), or None for the CVs-only mode (all four 1)."""
        md, ms = (self.min_degree_u, self.min_degree_v), (self.min_spans_u, self.min_spans_v)
        return None if md == (1, 1) and ms == (1, 1) else (md, ms)


def refined(obs, fit):
    """[(kind, world tuple)] of the targets raised and split to the minimums (written back: the shapes stay)."""
    import sys
    from .conformrig import refine_curve, refine_surface
    from .latticerig import _tuple_of, _write_tuple
    sc = sys.modules[__package__].sc
    out = []
    for o in obs:
        kind, T = _tuple_of(o)
        T = refine_surface(sc, tuple(T), *fit) if kind == "S" else refine_curve(sc, tuple(T), fit[0][0], fit[1][0])
        _write_tuple(o, kind, T)
        out.append((kind, T))
    return out


def move_targets(obs, fn, fits=None):
    """Move the targets by the point map fn: their CVs (fits None), or refitted through their moved Greville points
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


class SURFCORE_OT_twist_rig(_Rig, bpy.types.Operator):
    """Twist Rig (Alias: Object Edit): twist the picked surfaces and curves about an axis through the middle of their
    bounding box, from Start Angle to End Angle along it"""
    bl_idname = "surfcore.twist_rig"
    bl_label = "Twist Rig"
    bl_options = {'REGISTER', 'UNDO'}
    start_angle: FloatProperty(name="Start Angle", default=0.0, subtype='ANGLE')
    end_angle: FloatProperty(name="End Angle", default=math.radians(90.0), subtype='ANGLE',
                             description="The angle from the End handle (90 % along the axis) on (Alias 2027.1: "
                                         "90 deg)")
    axis_curve: BoolProperty(name="Axis Curve", default=False, options={'SKIP_SAVE'},
                             description="Alias' twist axis curve: twist about the curve picked last (each point "
                                         "about the tangent at its closest curve point, the angle along its length) "
                                         "instead of the X / Y / Z axis. On by itself when a curve was picked beside "
                                         "the geometry")
    handles: bpy.props.StringProperty(name="Twist Handles", default="",
                                      description="Alias' twist handles between start and end: position:angle pairs "
                                                  "(position 0 .. 1 along the axis, angle in degrees), e.g. "
                                                  "'0.5:90' or '0.3:20, 0.7:-20'; between them the angle eases in "
                                                  "and out")

    def execute(self, context):
        from .prompts import _picked_inputs
        obs = _targets(_picked_inputs(context))
        about = None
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
        try:
            hd = parse_handles(self.handles)
        except ValueError as e:
            self.report({'WARNING'}, f"Twist Rig: {e}")
            return {'CANCELLED'}
        lo, hi = bbox(obs)
        fit = self._fit()
        fits = refined(obs, fit) if fit else None
        orig = [_world_points(o) for o in obs]
        if about is not None:
            fn = lambda X: twist_about_curve(X, crv, self.start_angle, self.end_angle, hd)
        else:
            fn = lambda X: twist_points(X, self.axis, lo, hi, self.start_angle, self.end_angle, hd)
        move_targets(obs, fn, fits)
        if self.options.is_invoke or self.options.is_repeat:     # Alias: the twist handles in the view
            from . import twistman
            twistman.setup([o.name for o in obs], orig, self.axis, lo, hi, crv if about is not None else None,
                           self.start_angle, self.end_angle, hd, fits=fits)
            twistman.start_later()
        self.report({'INFO'}, f"Twist Rig: {len(obs)} object(s) twisted about "
                              f"{about.name if about is not None else self.axis}, "
                              f"{math.degrees(self.start_angle):g} .. {math.degrees(self.end_angle):g} deg")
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
                          description="The targets turned about their axis before they are bent (Alias' Rotate; which way "
                                      "it turns there was not compared)")
    scale: FloatProperty(name="Scale", default=1.0, min=1e-3, soft_max=10.0,
                         description="The targets scaled about their middle before they are bent (Alias' Scale, not "
                                     "compared)")
    sequence: BoolProperty(name="Bend Curve Sequence", default=False,
                           description="Alias' sequence of bend curves: the curves joined end to end and tangent "
                                       "with the bend curve continue it (one path)")

    def execute(self, context):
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
        lo, hi = bbox(obs)                        # the targets' box (not the picked bend sequence)
        fit = self._fit()
        move_targets(obs, lambda X: bend_points(X, self.axis, lo, hi, crv, self.fit_length, self.slide, self.rotate,
                                                 self.scale),
                     refined(obs, fit) if fit else None)
        self.report({'INFO'}, f"Bend Rig: {len(obs)} object(s) bent onto {bend.name}"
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
