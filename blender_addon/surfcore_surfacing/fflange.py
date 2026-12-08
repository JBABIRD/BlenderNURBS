# SPDX-License-Identifier: GPL-3.0-or-later
"""Fillet Flange (Alias Surfaces palette > Rolled Edge), as Alias 2027.1 builds it (alias_check/FILLET_FLANGE_2027.md).

Pick a curve on a surface. A fillet leaves the surface tangentially, turns over the Sweep Angle and goes on as a
straight flange; the fillet and the flange are two surfaces (Alias: Fillet_srf degree 5 x 5, Flange_srf 5 x 1, U
along the curve), and the fillet's contact line is left on the surface as a curve on surface.

Each section lies in the plane across the curve. The profile starts at its contact on the surface, along the surface
toward the curve, and turns toward the surface normal (Wall Flip: against it); Fillet Flip puts it on the other side
of the curve (default: the side t x n, t the curve's direction, n the surface normal). Sections:
- G1 Circular (Radius): Alias' degree-5 arc, G2 with the circle at both ends, arms radius x angle / 5, its middle
  on the circle;
- G1 Tangent / G2 Curvature (Center radius, Form factor): Alias' sections in the frame of their two tangent lines
  (the same as Surface Fillet's), scaled so that the radius of curvature in the middle is the Center radius.
Shift Method places the profile: Off: where a 90-degree section would touch the wall (the plane through the curve
along the normal; G1 Circular: the ball touches it); Fillet Only: the fillet's end over the curve; Flange+Fillet
(Alias' default): the flange's end over the curve (both from Off, shifted by the flat profile's width).
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

TOOL = "FILLETFLANGE"


def _bezier(P, t, d=0):
    P = np.asarray(P, dtype=np.float64)
    n = len(P) - 1
    for _ in range(d):
        P = n * (P[1:] - P[:-1])
        n -= 1
    B = np.array([math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)])
    return B @ P


def arc5(c, tau, nu, r, theta):
    """Alias' degree-5 circular arc (Fillet Flange G1 Circular, exact to 1e-6 mm): from c along the unit tangent
    tau, turning toward the unit normal nu with radius r over theta; curvature 1/r at both ends, end arms
    r theta / 5, the tangential part of the second CVs set so that the middle point lies on the circle."""
    c, tau, nu = (np.asarray(x, dtype=np.float64) for x in (c, tau, nu))
    C = c + r * nu
    E = C + r * (math.sin(theta) * tau - math.cos(theta) * nu)
    t1 = math.cos(theta) * tau + math.sin(theta) * nu
    n1 = (C - E) / r
    a = r * theta / 5.0
    h = a * a / (0.8 * r)

    def mk(b):
        return np.array([c, c + a * tau, c + (a + b) * tau + h * nu, E - (a + b) * t1 + h * n1, E - a * t1, E])

    def g(b):
        return float(np.linalg.norm(_bezier(mk(b), 0.5) - C)) - r

    lo, hi = -a, 3.0 * a
    glo = g(lo)
    for _ in range(100):
        m = 0.5 * (lo + hi)
        gm = g(m)
        if (gm < 0) == (glo < 0):
            lo, glo = m, gm
        else:
            hi = m
    return mk(0.5 * (lo + hi))


def _mid_radius(shape, corner):
    e1, e2 = np.array([1.0, 0.0]), np.array([math.cos(corner), math.sin(corner)])
    P = np.array([x * e1 + y * e2 for x, y in shape])
    d1, d2 = _bezier(P, 0.5, 1), _bezier(P, 0.5, 2)
    return float(np.linalg.norm(d1) ** 3 / max(abs(d1[0] * d2[1] - d1[1] * d2[0]), 1e-300))


class Section:
    """The flat profile of one continuity: contact distance and CVs for a sweep angle."""

    def __init__(self, sc, kind, radius, center_radius, form):
        self.sc, self.kind, self.r, self.cr, self.form = sc, kind, radius, center_radius, form
        self._cache = {}

    def shape(self, theta):
        key = round(theta, 12)
        if key not in self._cache:
            corner = math.pi - theta
            sh = self.sc.fillet_section_shape(self.kind, self.form, corner)
            self._cache[key] = (sh, self.cr / _mid_radius(sh, corner))
        return self._cache[key]

    def distance(self, theta):
        """Contact distance from the corner of the two tangent lines."""
        if self.kind == "G1_CIRCULAR":
            return self.r * math.tan(0.5 * theta)
        return self.shape(theta)[1]

    def cvs(self, c, tau, nu, theta):
        if self.kind == "G1_CIRCULAR":
            return arc5(c, tau, nu, self.r, theta)
        sh, D = self.shape(theta)
        k = c + D * tau
        e2 = math.cos(theta) * tau + math.sin(theta) * nu
        return np.array([k + D * (-x * tau + y * e2) for x, y in sh])

    def width(self, theta):
        """Width of the flat fillet across the wall (contact to end)."""
        return self.distance(theta) * (1.0 + math.cos(theta))


def _basis(knots, deg, xs):
    """B-spline basis matrix (len(xs) x number of CVs) for a clamped knot vector."""
    kn = np.asarray(knots, dtype=np.float64)
    n = len(kn) - deg - 1
    out = np.zeros((len(xs), n))
    for r, x in enumerate(xs):
        x = min(max(float(x), kn[deg]), kn[n])
        if x >= kn[n]:
            out[r, n - 1] = 1.0
            continue
        N = np.array([1.0 if kn[i] <= x < kn[i + 1] else 0.0 for i in range(len(kn) - 1)])
        for p in range(1, deg + 1):
            M = np.zeros(len(kn) - p - 1)
            for i in range(len(M)):
                a = (x - kn[i]) / (kn[i + p] - kn[i]) * N[i] if kn[i + p] > kn[i] else 0.0
                b = (kn[i + p + 1] - x) / (kn[i + p + 1] - kn[i + 1]) * N[i + 1] if kn[i + p + 1] > kn[i + 1] else 0.0
                M[i] = a + b
            N = M
        out[r] = N[:n]
    return out


def _fit_tracks(params, tracks, spans, deg=5):
    """CV tracks (stations x K x 3) fitted along by degree `deg` with uniform spans, first and last rows exact:
    (knots, CV rows)."""
    knots = [0.0] * (deg + 1) + [i / spans for i in range(1, spans)] + [1.0] * (deg + 1)
    A = _basis(knots, deg, params)
    T = np.asarray(tracks, dtype=np.float64)
    N, K = T.shape[0], T.shape[1]
    flat = T.reshape(N, -1)
    first, last = flat[0], flat[-1]
    R = flat - np.outer(A[:, 0], first) - np.outer(A[:, -1], last)
    inner = np.linalg.lstsq(A[:, 1:-1], R, rcond=None)[0] if A.shape[1] > 2 else np.zeros((0, flat.shape[1]))
    C = np.vstack([first, inner, last]).reshape(-1, K, 3)
    return knots, C


def fillet_flange(sc, S, crv, opts, tol, stations=81):
    """Fillet Flange along the curve `crv` (CurveT, lying on surface S). opts: continuity (G1_CIRCULAR /
    G1_TANGENT / G2_CURVATURE), radius, center_radius, form, sweep (degrees), length, flange (bool), shift (OFF /
    FILLET / FLANGE_FILLET), fillet_flip, wall_flip. Returns {"fillet": SurfT, "flange": SurfT or None,
    "contact_uv": [...], "contact_pts": [...], "spans": n, "dev": d}."""
    kind = opts.get("continuity", "G1_CIRCULAR")
    sec = Section(sc, kind, opts.get("radius", 10.0), opts.get("center_radius", 5.0), opts.get("form", 0.5))
    theta = math.radians(opts.get("sweep", 90.0))
    L = opts.get("length", 10.0) if opts.get("flange", True) else 0.0
    side = -1.0 if opts.get("fillet_flip") else 1.0
    upsign = -1.0 if opts.get("wall_flip") else 1.0
    shift = opts.get("shift", "FLANGE_FILLET")
    tube = bool(opts.get("tube"))               # Tube Flange: the section starts on the curve, toward n x t
    d90 = sec.distance(0.5 * math.pi)
    delta = 0.0
    if shift == "FILLET":
        delta = sec.width(theta) - d90
    elif shift == "FLANGE_FILLET":
        delta = sec.width(theta) + L * math.cos(theta) - d90
    reach = 4.0 * (d90 + abs(delta) + L + sec.distance(theta))
    X = S                                       # contacts are solved on the surface extended past its edges
    for e in ("U0", "U1", "V0", "V1"):
        try:
            X = sc.surface_extend(X, e, reach)
        except ValueError:
            pass
    deg, kn = crv[0], crv[1]
    ta, tb = kn[deg], kn[-deg - 1]
    tp = np.linspace(ta, tb, 2001)               # arc length of the curve -> its parameter
    P = np.array([sc.curve_eval(crv, float(x), 0)[0] for x in tp])
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    Lc = float(sl[-1])
    if Lc <= 0.0:
        raise ValueError("the curve has no length")
    eps = 1e-9 * (1.0 + Lc + reach)

    def frame(s):
        d = sc.curve_eval(crv, float(np.interp(s, sl, tp)), 1)
        cu, cv, _d = sc.surface_closest(X, tuple(map(float, d[0])))
        p, n = (np.array(a[0]) for a in sc.surface_eval(X, [(cu, cv)]))
        t = np.array(d[1])
        t = t - n * float(t @ n)
        t /= np.linalg.norm(t)
        sd = np.cross(t, n) * side
        return p, t, n, sd / np.linalg.norm(sd)

    def contact(p, t, sd, sigma, guess=None):
        q = p + sigma * sd
        for _ in range(12):
            cu, cv, _d = sc.surface_closest(X, tuple(map(float, q)))
            c, nc = (np.array(a[0]) for a in sc.surface_eval(X, [(cu, cv)]))
            off = float((c - p) @ t)
            q = q - off * t
            if abs(off) < eps:
                break
        return c, nc

    def profile_at(p, t, n, sd, sigma, th):
        c, nc = contact(p, t, sd, sigma)
        up = n * upsign
        nu = nc if float(nc @ up) >= 0.0 else -nc
        tau = np.cross(nu, t)
        tau /= np.linalg.norm(tau)
        if float(tau @ sd) > 0.0:
            tau = -tau
        return c, tau, nu, sec.cvs(c, tau, nu, th)

    def touch(p, t, n, sd, sigma):
        """Signed gap between the 90-degree section and the wall (the plane through the curve across sd)."""
        c, tau, nu, cv = profile_at(p, t, n, sd, sigma, 0.5 * math.pi)
        if kind == "G1_CIRCULAR":
            return float((c + sec.r * nu - p) @ sd) - sec.r
        return min(float((_bezier(cv, x) - p) @ sd) for x in np.linspace(0.0, 1.0, 41))

    def station(s):
        p, t, n, sd = frame(s)
        if tube:
            up = n * upsign
            tau = -sd
            cv = sec.cvs(p, tau, up, theta)
            e = cv[-1]
            d2 = math.cos(theta) * tau + math.sin(theta) * up
            u0, v0, _dS = sc.surface_closest(S, tuple(map(float, p)))
            return cv, (e, e + d2 * L), (u0, v0), p, True
        s0, s1 = d90, d90 * 1.01 + eps
        f0, f1 = touch(p, t, n, sd, s0), touch(p, t, n, sd, s1)
        for _ in range(40):                    # secant: the section touching the wall
            if abs(f1 - f0) < 1e-300:
                break
            s0, s1, f0 = s1, s1 - f1 * (s1 - s0) / (f1 - f0), f1
            f1 = touch(p, t, n, sd, s1)
            if abs(f1) < eps:
                break
        c, tau, nu, cv = profile_at(p, t, n, sd, s1 + delta, theta)
        e = cv[-1]
        d2 = math.cos(theta) * tau + math.sin(theta) * nu
        u0, v0, dS = sc.surface_closest(S, tuple(map(float, c)))
        return cv, (e, e + d2 * L), (u0, v0), c, dS < 1e-6 * (1.0 + Lc)

    def crossing(s_in, s_out):
        for _ in range(40):
            m = 0.5 * (s_in + s_out)
            if station(m)[4]:
                s_in = m
            else:
                s_out = m
        return s_in

    probe = np.linspace(0.0, Lc, 41)
    flags = [station(float(s))[4] for s in probe]
    inside = [k for k, f in enumerate(flags) if f]
    if not inside:
        raise ValueError("the fillet's contact does not lie on the surface")
    k0, k1 = inside[0], inside[-1]
    sa = crossing(float(probe[k0]), float(probe[k0 - 1])) if k0 > 0 else 0.0
    sb = crossing(float(probe[k1]), float(probe[k1 + 1])) if k1 < len(probe) - 1 else Lc
    ss = np.linspace(sa, sb, stations)
    rows = [station(float(s)) for s in ss]
    params = (ss - sa) / max(sb - sa, 1e-300)
    fil = np.array([r[0] for r in rows])
    fl = np.array([r[1] for r in rows])
    xs = np.linspace(0.0, 1.0, 11)
    exact = np.array([[_bezier(cv, x) for x in xs] for cv in fil])
    best = None
    for spans in range(1, max(1, (stations - 6) // 3) + 1):
        knots, C = _fit_tracks(params, fil, spans)
        A = _basis(knots, 5, params)
        got = np.einsum('ij,jkl->ikl', A, C)
        pts = np.array([[_bezier(cv, x) for x in xs] for cv in got])
        dev = float(np.max(np.linalg.norm(pts - exact, axis=2)))
        if L > 0.0:
            _k, G = _fit_tracks(params, fl, spans)
            dev = max(dev, float(np.max(np.linalg.norm(np.einsum('ij,jkl->ikl', A, G) - fl, axis=2))))
        else:
            G = None
        best = (spans, knots, C, G, dev)
        if dev <= tol:
            break
    spans, knots, C, G, dev = best
    nu_ = spans + 5
    F = (5, 5, list(knots), [0.0] * 6 + [1.0] * 6, nu_, 6, [tuple(map(float, q)) for row in C for q in row], None)
    Fl = None if G is None else (5, 1, list(knots), [0.0, 0.0, 1.0, 1.0], nu_, 2,
                                 [tuple(map(float, q)) for row in G for q in row], None)
    return {"fillet": F, "flange": Fl, "contact_uv": [r[2] for r in rows], "contact_pts": [tuple(map(float, r[3]))
                                                                                         for r in rows],
            "spans": spans, "dev": dev}


def tube_flange(sc, S, crv, radius, sweep, length, flange, flip, side, tol):
    """Tube Flange as Alias 2027.1 (alias_check/TUBE_FLANGE_2027.md): at every station across the curve Alias'
    degree-5 arc of `radius` starts on the curve along n x t (`side` -1: t x n), turns toward the surface normal
    (`flip`: against it) over `sweep` degrees, then the flange runs straight for `length`. Returns the
    fillet_flange result (its "fillet" is the tube)."""
    return fillet_flange(sc, S, crv, {"continuity": "G1_CIRCULAR", "radius": radius, "sweep": sweep, "length": length,
                                      "flange": flange, "tube": True, "fillet_flip": side < 0, "wall_flip": flip}, tol)


def _tol():
    sc_ = bpy.context.scene
    return max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9) / sc_.unit_settings.scale_length


def opts_of(spec):
    return {k: spec[k] for k in ("continuity", "radius", "center_radius", "form", "sweep", "length", "flange", "shift",
                                 "fillet_flip", "wall_flip") if k in spec}


def compute_build(sc, curves, surfs, spec):
    """sc_build FILLETFLANGE: the fillet or the flange (spec "piece") from the curve and its surface."""
    r = fillet_flange(sc, surfs[0], curves[0], opts_of(spec), _tol())
    S = r[spec["piece"]]
    if S is None:
        raise ValueError("the flange is off")
    return S, ""


class SURFCORE_OT_fillet_flange(bpy.types.Operator):
    """Fillet Flange (Alias): a fillet leaving the surface at a curve on surface, turning over the sweep angle, then
    a straight flange; pick the curve(s) on surface"""
    bl_idname = "surfcore.fillet_flange"
    bl_label = "Fillet Flange"
    bl_options = {'REGISTER', 'UNDO'}
    shift: EnumProperty(name="Shift Method", items=[
        ("OFF", "Off", "The fillet where a 90-degree one would touch the wall along the normal through the curve"),
        ("FILLET", "Fillet Only", "The fillet's end over the curve"),
        ("FLANGE_FILLET", "Flange+Fillet", "The flange's end over the curve (as Alias)")], default="FLANGE_FILLET")
    wall_flip: BoolProperty(name="Wall Flip", default=False, description="The profile turns against the surface normal")
    continuity: EnumProperty(name="Continuity", items=[
        ("G1_CIRCULAR", "G1 Circular", "A circular arc of the radius (as Alias)"),
        ("G1_TANGENT", "G1 Tangent", "Alias' G1 Tangent section (Center radius, Form factor)"),
        ("G2_CURVATURE", "G2 Curvature", "Alias' G2 Curvature section (Center radius, Form factor)")],
        default="G1_CIRCULAR")
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH', description="Alias: 10 mm")
    center_radius: FloatProperty(name="Center radius", default=0.005, min=1e-6, unit='LENGTH',
                                 description="Radius of curvature in the middle of the section (Alias: 5 mm)")
    form: FloatProperty(name="Form factor", default=0.5, min=0.1, max=2.0)
    fillet_flip: BoolProperty(name="Fillet Flip", default=False, description="The other side of the curve")
    sweep: FloatProperty(name="Sweep Angle", default=90.0, min=1.0, max=179.0)
    flange: BoolProperty(name="Create Flange", default=True)
    length: FloatProperty(name="Length", default=0.01, min=0.0, unit='LENGTH', description="Alias: 10 mm")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        col.label(text="Wall")
        col.prop(self, "shift")
        col.prop(self, "wall_flip", text="Flip")
        col.label(text="Fillet")
        col.prop(self, "continuity")
        if self.continuity == "G1_CIRCULAR":
            col.prop(self, "radius")
        else:
            col.prop(self, "center_radius")
            col.prop(self, "form")
        col.prop(self, "fillet_flip", text="Flip")
        col.label(text="Flange")
        col.prop(self, "sweep")
        col.prop(self, "flange")
        if self.flange:
            col.prop(self, "length")

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .surfedit import COS_KEY, _make_cos, sworld
        from .surftools import BUILD_KEY, curve_world
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if not curves:
            self.report({'INFO'}, "Fillet Flange: pick a curve on a surface")
            return {'CANCELLED'}
        opts = {"continuity": self.continuity, "radius": self.radius, "center_radius": self.center_radius,
                "form": self.form, "sweep": self.sweep, "length": self.length, "flange": self.flange,
                "shift": self.shift, "fillet_flip": self.fillet_flip, "wall_flip": self.wall_flip}
        made, notes = [], []
        for crv in curves:
            so = None
            if COS_KEY in crv:
                so = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", ""))
            if so is None and surfs:
                so = surfs[0]
            if so is None:
                notes.append(f"{crv.name}: not a curve on surface (pick its surface too)")
                continue
            try:
                r = fillet_flange(sc, sworld(so), curve_world(crv), opts, _tol())
            except (ValueError, ZeroDivisionError, FloatingPointError) as e:
                notes.append(f"{crv.name}: {e}")
                continue
            for piece, name in (("fillet", "Fillet_srf"), ("flange", "Flange_srf")):
                if r[piece] is None:
                    continue
                ob = create_cage(name, r[piece], list(so.users_collection))
                rebuild_display(ob)
                ob[BUILD_KEY] = json.dumps({"tool": TOOL, "curves": [crv.name], "surfaces": [so.name], "piece": piece,
                                            **opts})
                made.append(ob)
            # as Alias: the fillet's contact line stays on the surface as a curve on surface
            made.append(_make_cos(context, f"{so.name} contact", r["contact_pts"], r["contact_uv"], so))
        if not made:
            self.report({'WARNING'}, "Fillet Flange: " + ("; ".join(notes) or "nothing built"))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Fillet Flange: {len(made)} object(s)" + (f" ({'; '.join(notes)})" if notes else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_fillet_flange,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
