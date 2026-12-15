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
domain), the CVs of the targets moved (Alias refits them with Minimum Degree / Spans: not built, neither are Mesh
Output, Change Contact Point's manipulator, a curve or point as destination, live history). The mapping:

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
from bpy.props import BoolProperty, FloatProperty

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
            ks.append(f(yy))
        yn = y + hh / 6 * (ks[0] + 2 * ks[1] + 2 * ks[2] + ks[3])
        return (yn if inside(yn) else None), k1

    left = length
    tiny = max(length, 1e-300) * 1e-9
    for _ in range(steps + 200):
        if left <= tiny:
            break
        hh = min(h, left)
        yn, k1 = rk4(y, hh)
        if yn is not None:
            y, left = yn, left - hh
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
    _a, _b, Su, Sv = _accel(sc, S, y[0], y[1], 0.0, 0.0)
    tv = Su * y[2] + Sv * y[3]
    tv = tv / np.linalg.norm(tv)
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
    parallel: FloatProperty(name="Parallel Normals", default=1.0, min=0.0, max=1.0,
                            description="Alias' Conform Control: 0 uses the destination's local normal for the "
                                        "heights, 1 (default) the normal at the contact point everywhere")

    def execute(self, context):
        import sys
        from . import is_surface
        from .prompts import _picked_inputs
        from .rigs import _targets, _world_points, _write, bbox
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
        for o in obs:
            _write(o, conform_points(sc, S, _world_points(o), base, (self.contact_u, self.contact_v), self.rotate,
                                     self.scale, self.elevate, self.flip, self.parallel))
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
