# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Conform Rig, after Alias (help 2013: Object Edit > Dynamic Shape Modeling > Conform Rig).

Alias' help: a "badging" tool, "a 3D texture mapping tool" mapping a flat feature "as if it was a thick stamp" onto a
destination surface. The targets are assumed to lie on the X-Y plane; the contact point is "the center of the bottom of
the targets" (the middle of their bounding box's base); the result keeps "the size and length of your targets, and also
the shape"; the parts beyond the destination's edges are extrapolated "tangentially with respect to the destination";
Conform Control's Parallel normals: 0.0 uses 100 % of the destination's local normal, 1.0 (the default) the normal at
the target's centre everywhere; translate (along the surface), rotate about the contact point, scale (about it),
elevate, Flip (the other side).

Here it is a tool with those as options (the contact place on the destination as Contact U / V, 0 .. 1 of its
domain), the CVs of the targets moved after they are raised to Minimum Degree and split to Minimum Spans (Alias'
NURBS Control; its defaults are not known, here 3 and 4), then refitted as Alias does: the target's points at
the Greville parameters conformed and interpolated (rational targets: their CVs conformed). Not built: Mesh Output, Change Contact
Point's manipulator, a curve or point as destination, live history. The mapping:

    a target point at (x, y) from the contact point on the reference plane and at height z over it goes to the end of
    the geodesic leaving the destination's contact point in the direction of (x, y) (the destination's U direction is
    the targets' X) with the length |(x, y)| (geodesic polar coordinates: distances from the contact point and the
    angles there are kept), then z along the (blended) normal; a geodesic reaching the destination's edge goes on along
    its tangent there. The geodesics are integrated with RK4 on the geodesic equation (Christoffel symbols from the
    exact second derivatives, rational surfaces too): on a cylinder within 1e-5 mm of the unrolled plane.
"""
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty

STEPS = 32


def _domain(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def _eval(sc, S, u, v):
    P, N = sc.surface_eval(S, [(float(a), float(b)) for a, b in zip(u, v)])
    return np.array(P, dtype=float), np.array(N, dtype=float)


def _frame(sc, S, u, v, du_, dv_):
    """Points, unit normals and the partial derivatives (finite differences inside the domain) at (u, v)."""
    (u0, u1), (v0, v1) = du_, dv_
    hu, hv = (u1 - u0) * 1e-6, (v1 - v0) * 1e-6
    ua, ub = np.clip(u - hu, u0, u1), np.clip(u + hu, u0, u1)
    va, vb = np.clip(v - hv, v0, v1), np.clip(v + hv, v0, v1)
    m = len(u)
    P, N = _eval(sc, S, np.concatenate([u, ua, ub, u, u]), np.concatenate([v, v, v, va, vb]))
    Su = (P[2 * m:3 * m] - P[m:2 * m]) / (ub - ua)[:, None]
    Sv = (P[4 * m:5 * m] - P[3 * m:4 * m]) / (vb - va)[:, None]
    n = np.cross(Su, Sv)                        # exact for rational surfaces too
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 1e-300, n / np.where(ln > 0, ln, 1.0), N[:m] / np.linalg.norm(N[:m], axis=1, keepdims=True))
    return P[:m], n, Su, Sv


def _solve_uv(Su, Sv, d):
    """(du, dv) with Su du + Sv dv nearest d (least squares, per row)."""
    a11, a12, a22 = (Su * Su).sum(1), (Su * Sv).sum(1), (Sv * Sv).sum(1)
    b1, b2 = (Su * d).sum(1), (Sv * d).sum(1)
    det = a11 * a22 - a12 * a12
    det = np.where(np.abs(det) > 1e-300, det, 1e-300)
    return (a22 * b1 - a12 * b2) / det, (a11 * b2 - a12 * b1) / det


def _accel(sc, S, u, v, du, dv):
    """The geodesic equation's (u'', v'') at (u, v) moving with (u', v') (Christoffel symbols from the exact second
    derivatives), with Su, Sv."""
    d = sc.surface_derivs(S, float(u), float(v), 2)
    Su, Sv = np.array(d[1][0]), np.array(d[0][1])
    Suu, Suv, Svv = np.array(d[2][0]), np.array(d[1][1]), np.array(d[0][2])
    acc = Suu * du * du + 2 * Suv * du * dv + Svv * dv * dv
    E, F, G = Su @ Su, Su @ Sv, Sv @ Sv
    b1, b2 = acc @ Su, acc @ Sv
    det = E * G - F * F
    if not abs(det) > 1e-300:
        raise ValueError("degenerate surface point")
    return -(G * b1 - F * b2) / det, -(E * b2 - F * b1) / det, Su, Sv


def geodesic(sc, S, u, v, t, length, du_, dv_, steps=STEPS):
    """Walk the geodesic from (u, v) in the 3D tangent direction t for length (RK4 on the geodesic equation, arc
    length as parameter); at the domain's edge go on straight along the tangent. (u, v, point, tangent)."""
    _a, _b, Su, Sv = _accel(sc, S, u, v, 0.0, 0.0)
    dU, dV = _solve_uv(Su[None], Sv[None], np.asarray(t, dtype=float)[None])
    y = np.array([u, v, dU[0], dV[0]])
    h = length / steps if steps else 0.0

    def f(y):
        au, av, _su, _sv = _accel(sc, S, y[0], y[1], y[2], y[3])
        return np.array([y[2], y[3], au, av])

    inside = lambda y: du_[0] <= y[0] <= du_[1] and dv_[0] <= y[1] <= dv_[1]

    def rk4(y, hh):
        k1 = f(y)
        ks = [k1]
        for c in (0.5, 0.5, 1.0):
            yy = y + c * hh * ks[-1]
            if not inside(yy):
                return None, k1
            try:
                ks.append(f(yy))
            except ValueError:                   # a degenerate point (a pole): treated as an edge
                return None, k1
        yn = y + hh / 6 * (ks[0] + 2 * ks[1] + 2 * ks[2] + ks[3])
        return (yn if inside(yn) else None), k1

    left = length
    tiny = max(length, 1e-300) * 1e-9
    h0 = h
    for _ in range(4 * steps + 400):
        if left <= tiny:
            break
        hh = min(h, left)
        try:
            yn, k1 = rk4(y, hh)
        except ValueError:                       # degenerate where it stands: straight on from here
            break
        if yn is not None:
            y, left = yn, left - hh
            h = min(h * 2, h0)                   # back to the full step after one near an edge
            continue
        if hh > length * 1e-6:                   # the edge is near: smaller steps up to it
            h = hh / 2
            continue
        fr = 1.0                                 # at the edge: onto it, then straight on along the tangent
        for q, lo_, hi_ in ((0, *du_), (1, *dv_)):
            if k1[q] > 0:
                fr = min(fr, (hi_ - y[q]) / (k1[q] * hh))
            elif k1[q] < 0:
                fr = min(fr, (lo_ - y[q]) / (k1[q] * hh))
        fr = float(np.clip(fr, 0.0, 1.0))
        y = y + fr * hh * k1
        y[0], y[1] = np.clip(y[0], *du_), np.clip(y[1], *dv_)
        left -= fr * hh
        break
    P, _n = sc.surface_eval(S, [(float(y[0]), float(y[1]))])
    d = sc.surface_derivs(S, float(y[0]), float(y[1]), 1)
    tv = np.array(d[1][0]) * y[2] + np.array(d[0][1]) * y[3]
    ln = float(np.linalg.norm(tv))
    tv = tv / ln if ln > 1e-300 else np.asarray(t, dtype=float)
    return y[0], y[1], np.array(P[0]) + tv * max(left, 0.0), tv


def conform_points(sc, S, X, base, contact_uv=(0.5, 0.5), rotate=0.0, scale=1.0, elevate=0.0, flip=False,
                   parallel=1.0, steps=STEPS):
    """The world points X (targets on the X-Y plane, base = the contact point on it) conformed onto surface S."""
    X = np.asarray(X, dtype=float)
    du_, dv_ = _domain(S)
    uc = du_[0] + (du_[1] - du_[0]) * contact_uv[0]
    vc = dv_[0] + (dv_[1] - dv_[0]) * contact_uv[1]
    Pc, nc, Suc, _Svc = _frame(sc, S, np.array([uc]), np.array([vc]), du_, dv_)
    sgn = -1.0 if flip else 1.0
    nc = nc[0] * sgn
    e1 = Suc[0] - nc * (Suc[0] @ nc)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(nc, e1)
    ca, sa = math.cos(rotate), math.sin(rotate)
    dx, dy = (X[:, 0] - base[0]) * scale, (X[:, 1] - base[1]) * scale
    ax, ay = ca * dx - sa * dy, sa * dx + ca * dy
    h = (X[:, 2] - base[2]) * scale + elevate
    r = np.hypot(ax, ay)
    m = len(X)
    t = np.where(r[:, None] > 0, (ax[:, None] * e1 + ay[:, None] * e2) / np.where(r > 0, r, 1.0)[:, None], e1)
    u = np.full(m, uc)
    v = np.full(m, vc)
    P = np.empty((m, 3))
    for i in range(m):
        u[i], v[i], P[i], t[i] = geodesic(sc, S, uc, vc, t[i], r[i], du_, dv_, steps)
    _P, nl, _a, _b = _frame(sc, S, u, v, du_, dv_)
    nl = nl * sgn
    n = (1.0 - parallel) * nl + parallel * nc
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return P + n * h[:, None]


def _spans(knots, deg):
    k = np.asarray(knots, dtype=float)
    inner = k[deg:len(k) - deg]
    return int((np.diff(inner) > 1e-12).sum())


def _widest_mid(knots, deg):
    k = np.asarray(knots, dtype=float)
    inner = k[deg:len(k) - deg]
    i = int(np.argmax(np.diff(inner)))
    return (inner[i] + inner[i + 1]) / 2, inner[0], inner[-1]


def basis_matrix(knots, deg, params):
    """B-spline basis values (len(params) x number of CVs), Cox-de Boor; the domain's end belongs to the last span."""
    k = np.asarray(knots, dtype=float)
    n = len(k) - deg - 1
    out = np.zeros((len(params), n))
    for r, t in enumerate(params):
        t = float(np.clip(t, k[deg], k[n]))
        i = int(np.searchsorted(k, t, side="right") - 1)
        i = min(max(i, deg), n - 1)
        N = np.zeros(deg + 1)
        N[0] = 1.0
        left, right = np.zeros(deg + 1), np.zeros(deg + 1)
        for j in range(1, deg + 1):
            left[j], right[j] = t - k[i + 1 - j], k[i + j] - t
            saved = 0.0
            for q in range(j):
                den = right[q + 1] + left[j - q]
                tmp = N[q] / den if den != 0 else 0.0
                N[q] = saved + right[q + 1] * tmp
                saved = left[j - q] * tmp
            N[j] = saved
        out[r, i - deg:i + 1] = N
    return out


def greville(knots, deg):
    k = np.asarray(knots, dtype=float)
    n = len(k) - deg - 1
    return np.array([k[i + 1:i + deg + 1].mean() for i in range(n)])


def _to_domain(knots, deg, a, b):
    """Knots mapped linearly so that their domain is a .. b again."""
    k = np.asarray(knots, dtype=float)
    k0, k1 = k[deg], k[len(k) - deg - 1]
    if abs(k1 - k0) < 1e-300 or (abs(k0 - a) < 1e-15 and abs(k1 - b) < 1e-15):
        return list(map(float, k))
    return list(map(float, a + (k - k0) * (b - a) / (k1 - k0)))


def refine_curve(sc, C, min_degree=1, min_spans=1):
    """The curve raised to min_degree (exact), every span split evenly until it has min_spans; its parameter range
    kept."""
    d0 = C[0]
    if _unclamped(C[1], d0):                     # periodic: kept as it is (its CVs are mapped)
        return C
    a, b = C[1][d0], C[1][len(C[1]) - d0 - 1]
    C = _refine_curve(sc, C, min_degree, min_spans)
    return (C[0], _to_domain(C[1], C[0], a, b), C[2], C[3])


def _even_splits(knots, deg, min_spans):
    """Where to insert knots (fractions of the domain) so that every span is divided into the same number of equal
    parts, the fewest giving at least min_spans spans (Alias 2027.1's Twist Rig: 2 spans -> 4 for 3, 1 -> 3)."""
    k = np.asarray(knots, dtype=float)
    a, b = k[deg], k[len(k) - deg - 1]
    br = sorted(set(float(x) for x in k[deg:len(k) - deg]))
    n = len(br) - 1
    if n < 1 or n >= min_spans or b - a <= 0:
        return []
    m = -(-int(min_spans) // n)
    out = []
    for x0, x1 in zip(br[:-1], br[1:]):
        out += [(x0 + (x1 - x0) * q / m - a) / (b - a) for q in range(1, m)]
    return out


def _refine_curve(sc, C, min_degree, min_spans):
    if C[0] < min_degree:
        C = sc.curve_change_degree(C, int(min_degree))[0]
    for f in _even_splits(C[1], C[0], min_spans):
        C = sc.curve_insert_knot(C, float(f))                       # it works on the [0, 1] domain
    return C


def refine_surface(sc, S, min_degree=(1, 1), min_spans=(1, 1)):
    """The surface raised to the minimum degrees (exact), every span split evenly to the minimum spans (as Alias'
    Twist Rig); its parameter ranges kept (trim loops and curves on it stay valid)."""
    if _unclamped(S[2], S[0]) or _unclamped(S[3], S[1]):     # periodic: kept as it is (its CVs are mapped)
        return S
    dom = [(S[2][S[0]], S[2][len(S[2]) - S[0] - 1]), (S[3][S[1]], S[3][len(S[3]) - S[1] - 1])]
    S = _refine_surface(sc, S, min_degree, min_spans)
    ku = _to_domain(S[2], S[0], *dom[0])
    kv = _to_domain(S[3], S[1], *dom[1])
    return (S[0], S[1], ku, kv, S[4], S[5], S[6], S[7])


def _refine_surface(sc, S, min_degree, min_spans):
    for d, q in (("u", 0), ("v", 1)):
        if S[q] < min_degree[q]:
            S = sc.surface_change_degree(S, d, int(min_degree[q]))[0]
        for f in _even_splits(S[2 + q], S[q], min_spans[q]):
            S = sc.surface_insert_knot(S, d, float(f))              # it works on the [0, 1] domain
    return S


def _rational(w):
    return w is not None and any(abs(x - 1.0) > 1e-12 for x in w)


def _unclamped(knots, deg):
    """A periodic (unclamped) knot vector: its Greville points leave the domain, so it cannot be refitted by
    interpolation; its CVs are mapped instead (the wrapped ones alike: it stays closed)."""
    k = np.asarray(knots, dtype=float)
    return bool(abs(k[0] - k[deg]) > 1e-12 or abs(k[-1] - k[-deg - 1]) > 1e-12)


def mapped_curve(sc, C, fn):
    """New CVs of curve C after the point map fn: its points at the Greville parameters mapped and interpolated
    (rational curves: the CVs mapped)."""
    if _rational(C[3]) or _unclamped(C[1], C[0]):
        return fn(np.array(C[2], dtype=float))
    g = greville(C[1], C[0])
    X = np.array([sc.curve_eval(C, float(t), 0)[0] for t in g], dtype=float)
    return np.linalg.solve(basis_matrix(C[1], C[0], g), fn(X))


def mapped_surface(sc, T, fn):
    """New CVs of surface T after the point map fn: its points at the Greville grid mapped and interpolated (rational
    surfaces: the CVs mapped)."""
    if _rational(T[7]) or _unclamped(T[2], T[0]) or _unclamped(T[3], T[1]):
        return fn(np.array(T[6], dtype=float))
    gu, gv = greville(T[2], T[0]), greville(T[3], T[1])
    X = np.array(sc.surface_eval(T, [(float(a), float(b)) for a in gu for b in gv])[0], dtype=float)
    Y = fn(X).reshape(len(gu), len(gv), 3)
    Bu, Bv = basis_matrix(T[2], T[0], gu), basis_matrix(T[3], T[1], gv)
    C = np.linalg.solve(Bu, Y.reshape(len(gu), -1)).reshape(len(gu), len(gv), 3)
    C = np.einsum("ij,ajc->aic", np.linalg.inv(Bv), C)
    return C.reshape(-1, 3)


def conform_curve(sc, S, C, *args):
    return mapped_curve(sc, C, lambda X: conform_points(sc, S, X, *args))


def conform_surface(sc, S, T, *args):
    return mapped_surface(sc, T, lambda X: conform_points(sc, S, X, *args))


class SURFCORE_OT_conform_rig(bpy.types.Operator):
    """Conform Rig (Alias: Object Edit): lay the picked surfaces and curves (a flat feature on the X-Y plane) onto the
    destination surface picked last, like a thick stamp: sizes and shape kept along the surface, heights along its
    normals"""
    bl_idname = "surfcore.conform_rig"
    bl_label = "Conform Rig"
    bl_options = {'REGISTER', 'UNDO'}
    contact_u: FloatProperty(name="Contact U", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
                             description="Where on the destination the targets' contact point goes (U, 0 .. 1)")
    contact_v: FloatProperty(name="Contact V", default=0.5, min=0.0, max=1.0, subtype='FACTOR')
    rotate: FloatProperty(name="Rotate", default=0.0, subtype='ANGLE',
                          description="Alias' rotate: about the contact point (0: the targets' X along the "
                                      "destination's U)")
    scale: FloatProperty(name="Scale", default=1.0, min=1e-6, soft_max=10.0,
                         description="Alias' scale: about the contact point (sizes along the surface and heights)")
    elevate: FloatProperty(name="Elevate", default=0.0, unit='LENGTH',
                           description="Alias' elevate: the targets lifted along the normal")
    flip: BoolProperty(name="Flip", default=False, description="Alias' Flip: the other side of the destination")
    min_degree_u: IntProperty(name="Minimum Degree U", default=3, min=1, max=9,
                              description="Alias' NURBS Control: targets of lower degree are raised to it (exact) so "
                                          "they can take the destination's shape (Alias' default is not known)")
    min_degree_v: IntProperty(name="Minimum Degree V", default=3, min=1, max=9)
    min_spans_u: IntProperty(name="Minimum Spans U", default=1, min=1, max=64,
                             description="Alias' NURBS Control: every span is split evenly into the fewest equal parts "
                                         "giving at least this many (Alias 2027.1 keeps a 1 x 1-span plate: 1)")
    min_spans_v: IntProperty(name="Minimum Spans V", default=1, min=1, max=64)
    parallel: FloatProperty(name="Parallel Normals", default=1.0, min=0.0, max=1.0,
                            description="Alias' Conform Control: 0 uses the destination's local normal for the "
                                        "heights, 1 (default) the normal at the contact point everywhere")

    def execute(self, context):
        import sys
        from . import is_surface
        from .prompts import _picked_inputs
        from .rigs import _targets, bbox
        from .surfedit import sworld
        obs = _targets(_picked_inputs(context))
        if len(obs) < 2 or not is_surface(obs[-1]):
            self.report({'INFO'}, "Conform Rig: pick the surfaces and curves to conform, then the destination "
                                  "surface")
            return {'CANCELLED'}
        dest, obs = obs[-1], obs[:-1]
        S = sworld(dest)
        lo, hi = bbox(obs)
        base = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
        sc = sys.modules[__package__].sc
        from .curveedit import replace_curve, world
        from .surfedit import replace_surface
        for o in obs:
            args = (base, (self.contact_u, self.contact_v), self.rotate, self.scale, self.elevate, self.flip,
                    self.parallel)
            if is_surface(o):
                T = refine_surface(sc, sworld(o), (self.min_degree_u, self.min_degree_v),
                                   (self.min_spans_u, self.min_spans_v))
                P = conform_surface(sc, S, T, *args)
            else:
                T = refine_curve(sc, world(o), self.min_degree_u, self.min_spans_u)
                P = conform_curve(sc, S, T, *args)
            P = [tuple(map(float, p)) for p in P]
            if is_surface(o):
                replace_surface(o, (*T[:6], P, T[7]))
            else:
                replace_curve(o, (T[0], T[1], P, T[3]))
        self.report({'INFO'}, f"Conform Rig: {len(obs)} object(s) conformed onto {dest.name}")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_conform_rig,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
