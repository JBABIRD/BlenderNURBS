# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Offset (Alias' OffsetHistory): an offset copy of picked curves and surfaces that keeps the original's
degree and knots. Not the same tool as Curve & COS Offset and Surface Offset: other fits, other options.

The fits are Alias 2027.1's (alias_check/OFFSET_2027.md, "Object Edit > Offset"; its CVs to 1e-6 mm on curves and to its
single precision on surfaces):
  curve    the unit side directions at 7 equal steps per span, least squares on the original's knots with the span ends
           held exactly; every CV moves by distance x its fitted value. The result's knots run over the span count.
           Explicit Control off: while the fit is more than 0.1 mm off at a sample, the span with the worst one is split
           there.
  surface  the unit normals at degree + 1 equal steps per span in each direction, plain least squares in u and in v.
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from .curveedit import VIEW_PROP, _side, basis_matrix

CURVE_STEPS = 6                 # steps per span (Alias 2027.1: degree 2, 3 and 5)
SPLIT_MM = 0.1                  # Explicit Control off: spans are split above this (Alias' results: 0.09 .. 0.12)
MAX_SPANS = 200


def _sc():
    from . import sc
    return sc


def _clamped(deg, k):
    return len(set(k[:deg + 1])) == 1 and len(set(k[-deg - 1:])) == 1


def _steps(breaks, m):
    return np.unique(np.concatenate([np.linspace(a, b, m + 1) for a, b in zip(breaks, breaks[1:])]))


def _basis(k, deg, ts, w=None):
    B = basis_matrix(k, deg, ts)
    if w is not None:                                   # rational: the same weights on the offset
        B = B * np.asarray(w, dtype=np.float64)
        B = B / B.sum(axis=1)[:, None]
    return B


def _sides(crv, us, axis):
    """Unit offset directions at the parameters: to the right of the curve's direction, seen against `axis` (which
    points to the viewer)."""
    sc, out = _sc(), []
    v = np.asarray(axis, dtype=np.float64)
    for u in us:
        t = np.asarray(sc.curve_eval(crv, float(u), 1)[1], dtype=np.float64)
        s = -_side(v, t)
        if not np.linalg.norm(s) > 0.5:
            raise ValueError("the curve runs along the view direction")
        out.append(s)
    return np.array(out)


def has_corner(crv):
    """True when the curve turns by more than 0.1 degree at a span end."""
    deg, k = crv[0], [float(x) for x in crv[1]]
    sc = _sc()
    br = sorted(set(k[deg:len(k) - deg]))
    for a, b, c in zip(br, br[1:], br[2:]):
        e = 1e-7 * min(b - a, c - b)
        p, q = (np.asarray(sc.curve_eval(crv, u, 1)[1], dtype=np.float64) for u in (b - e, b + e))
        n = np.linalg.norm(p) * np.linalg.norm(q)
        if n > 0 and float(p @ q) / n < 1.0 - 1.5e-6:
            return True
    return False


def _fit_held(k, deg, us, Y, held, w=None):
    """Least squares through the samples (us, Y) on the knots k, the samples at the parameters `held` met exactly."""
    A, n = _basis(k, deg, us, w), len(k) - deg - 1
    i = [int(np.argmin(np.abs(us - h))) for h in held]
    C, m = A[i], len(i)
    M = np.block([[A.T @ A, C.T], [C, np.zeros((m, m))]])
    X = np.linalg.lstsq(M, np.vstack([A.T @ Y, Y[i]]), rcond=None)[0][:n]
    return X, np.linalg.norm(A @ X - Y, axis=1)


def offset_curve(crv, dist, axis, split_tol=None, max_factor=1.0):
    """(offset curve, deviation) of a clamped curve without corners. split_tol: spans are split until the fit is within
    it (None: the original's spans only); max_factor: with split_tol, at most this many times the original's spans."""
    deg, k, P, w = crv
    k = [float(x) for x in k]
    br = sorted(set(k[deg:len(k) - deg]))
    n0 = len(br) - 1
    us = _steps(br, CURVE_STEPS)
    X, r = _fit_held(k, deg, us, _sides(crv, us, axis), br, w)
    dev = float(r.max()) * abs(dist)
    if split_tol is not None and dev > split_tol and w is None:
        sc = _sc()
        most = min(MAX_SPANS, int(round(n0 * max_factor))) if max_factor is not None else MAX_SPANS
        cur, kn = np.asarray(P, dtype=np.float64) + dist * X, k
        while dev > split_tol and len(br) - 1 < most:
            t = float(us[int(np.argmax(r))])
            br = sorted(br + [t])
            kn = sorted(kn + [t])
            us = _steps(br, CURVE_STEPS)
            S = _sides(crv, us, axis)
            Y = np.array([sc.curve_eval(crv, float(u), 0)[0] for u in us], dtype=np.float64) + dist * S
            o = Y.mean(axis=0)                          # far from the origin: fitted round the curve's middle
            cur, r = _fit_held(kn, deg, us, Y - o, br)
            cur, dev = cur + o, float(r.max())
        k, Q = kn, cur
    else:
        Q = np.asarray(P, dtype=np.float64) + dist * X
    f = n0 / (br[-1] - br[0])                           # Alias: the range becomes the original's span count
    k = [(x - br[0]) * f for x in k]
    return (deg, k, [tuple(map(float, q)) for q in Q], None if w is None else [float(x) for x in w]), dev


def _normals(S, us, vs):
    sc = _sc()
    (u0, u1), (v0, v1) = (us[0], us[-1]), (vs[0], vs[-1])

    def at(u, v):
        D = sc.surface_derivs(S, float(u), float(v), 1)
        a, b = np.asarray(D[1][0], dtype=np.float64), np.asarray(D[0][1], dtype=np.float64)
        c = np.cross(a, b)
        n = float(np.linalg.norm(c))
        return c / n if n > 1e-9 * float(np.linalg.norm(a) * np.linalg.norm(b)) and n > 0 else None
    out = np.zeros((len(us), len(vs), 3))
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            c = at(u, v)
            if c is None:                               # an edge closed to a point: the normal just inside
                c = at(u + 1e-4 * (0.5 * (u0 + u1) - u), v + 1e-4 * (0.5 * (v0 + v1) - v))
            if c is None:
                raise ValueError("the surface has no normal at a sample point")
            out[i, j] = c
    return out


def offset_surface(S, dist):
    """(offset surface, deviation): the original's degrees, knots and weights."""
    du, dv, ku, kv, nu, nv, pts, w = S
    ku, kv = [float(x) for x in ku], [float(x) for x in kv]
    if not (_clamped(du, ku) and _clamped(dv, kv)):
        raise ValueError("a closed (periodic) surface: use Surface Offset")
    us = _steps(sorted(set(ku)), du + 1)
    vs = _steps(sorted(set(kv)), dv + 1)
    N = _normals(S, us, vs)
    if w is None or max(w) - min(w) <= 1e-12 * max(w):
        Lu, Lv = np.linalg.pinv(basis_matrix(ku, du, us)), np.linalg.pinv(basis_matrix(kv, dv, vs))
        X = np.einsum("iu,uvk,jv->ijk", Lu, N, Lv)
        F = np.einsum("ui,ijk,vj->uvk", basis_matrix(ku, du, us), X, basis_matrix(kv, dv, vs))
    else:
        W = np.asarray(w, dtype=np.float64).reshape(nu, nv)
        A = np.einsum("ui,vj,ij->uvij", basis_matrix(ku, du, us), basis_matrix(kv, dv, vs), W)
        A = A.reshape(len(us) * len(vs), nu * nv)
        A = A / A.sum(axis=1)[:, None]
        X = np.linalg.lstsq(A, N.reshape(-1, 3), rcond=None)[0]
        F = (A @ X).reshape(len(us), len(vs), 3)
        X = X.reshape(nu, nv, 3)
    Q = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3) + dist * X
    dev = abs(dist) * float(np.linalg.norm(F - N, axis=2).max())
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], w), dev


def curve_axis(crv, plane, view):
    """The direction the offset plane is square to, on the viewer's side: the view, or with Geometry average the normal
    of the curve's own plane (a straight curve: the view)."""
    v = np.asarray(view, dtype=np.float64)
    if plane == "AVERAGE" and len(crv[2]) >= 3:
        p = np.asarray(crv[2], dtype=np.float64)
        _u, s, vt = np.linalg.svd(p - p.mean(axis=0))
        if s[1] > 1e-9 * max(s[0], 1e-300):
            v = vt[2] if float(vt[2] @ v) >= 0.0 else -vt[2]
    return tuple(map(float, v))


def build_curve(crv, spec):
    """(offset curve, note) for a curve's history record."""
    if not _clamped(crv[0], list(crv[1])) or has_corner(crv):
        from .curveedit import offset_curve as tolerance_offset
        axis = tuple(-x for x in spec["axis"])          # the same side
        return tolerance_offset(crv, spec["distance"], axis, spec["split"])[0], "closed or with corners: as Curve & COS Offset"
    factor = spec.get("max_factor", 1.0) if spec.get("explicit", True) else None
    tol = None if factor is not None and factor <= 1.0 else spec["split"]
    return offset_curve(crv, spec["distance"], spec["axis"], tol, factor)[0], ""


def update_curve(ob, spec):
    """History: the offset made again from the original."""
    from .curveedit import replace_curve, world
    src = bpy.data.objects.get(spec["curves"][0])
    if src is None:
        raise ValueError("the original curve is missing")
    crv = world(src)
    if spec.get("plane") == "AVERAGE":
        spec = dict(spec, axis=curve_axis(crv, "AVERAGE", spec["axis"]))
    replace_curve(ob, build_curve(crv, spec)[0])


class SURFCORE_OT_object_offset(bpy.types.Operator):
    """Offset (Alias' Object Edit > Offset): an offset copy of the picked curves and surfaces with the original's degree
    and knots; trims and curves on surface are copied with it"""
    bl_idname = "surfcore.object_offset"
    bl_label = "Offset"
    bl_options = {'REGISTER', 'UNDO'}

    plane: EnumProperty(name="Curve Offset Plane", default="VIEW", items=[
        ("AVERAGE", "Geometry average", "Within the curve's own plane"),
        ("VIEW", "Active view", "Within the view plane (Alias default)")])
    distance: FloatProperty(name="Distance", default=0.001, unit='LENGTH', precision=4,
                            description="Alias default 1 mm; curves go to the right of their direction in the view, "
                                        "surfaces along their normal; negative: the other side")
    copy_cos: BoolProperty(name="Copy curves on surfaces", default=True,
                           description="The original's curves on surface are copied onto the offset (Alias default)")
    explicit: BoolProperty(name="Explicit Control", default=True,
                           description="The offset keeps the original's number of spans (Alias default); off: curves get "
                                       "more spans until they are within 0.1 mm")
    max_factor: FloatProperty(name="Max. Spans Factor", default=1.0, min=1.0, max=20.0,
                              description="Explicit Control: at most this many times the original's spans, added only "
                                          "where a curve is more than 0.1 mm off (1: none; not compared with Alias)")
    history: BoolProperty(name="Create History", default=True,
                          description="The offset follows when the original changes (Alias default)")
    sc_view: VIEW_PROP

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "plane")
        lay.prop(self, "distance")
        lay.prop(self, "copy_cos")
        lay.prop(self, "explicit")
        if self.explicit:
            lay.prop(self, "max_factor")
        lay.prop(self, "history")

    def execute(self, context):
        from .curveedit import _cos_surface, new_curve, picked_curves, view_axis, world
        from .surfedit import _select, copy_cos_to, picked_surfaces, surface_cos
        from .surftools import BUILD_KEY, make_or_update
        from .units import mm_per_unit
        cs = picked_curves(context)
        ss = picked_surfaces(context)
        if not cs and not ss:
            self.report({'INFO'}, "Offset: pick curves or surfaces")
            return {'CANCELLED'}
        split = SPLIT_MM / mm_per_unit(context.scene)
        view = view_axis(self, context)
        made, notes = [], []
        for o in cs:
            if _cos_surface(o) is not None:
                notes.append(f"{o.name}: a curve on surface, use Curve & COS Offset")
                continue
            crv = world(o)
            spec = {"tool": "OBJOFFSET_CURVE", "curves": [o.name], "surfaces": [], "distance": self.distance,
                    "plane": self.plane, "axis": list(curve_axis(crv, self.plane, view)), "split": split,
                    "explicit": self.explicit, "max_factor": self.max_factor}
            try:
                r, note = build_curve(crv, spec)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
                continue
            ob = new_curve(context, "offset", r, o)
            if self.history:
                ob[BUILD_KEY] = json.dumps(spec)
            if note:
                notes.append(f"{o.name}: {note}")
            made.append(ob)
        from .visual import opposite, set_opposite
        for o in ss:
            spec = {"tool": "OBJOFFSET", "curves": [], "surfaces": [o.name], "distance": self.distance}
            try:
                ob = make_or_update(None, spec, "offset", o.users_collection)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
                continue
            if not self.history:
                del ob[BUILD_KEY]
            set_opposite(ob, opposite(o))           # Alias: along the geometric normal, shown from the original's side
            made.append(ob)
            if self.copy_cos:
                for c in surface_cos(o):
                    copy_cos_to(context, c, ob)
        if made:
            _select(context, made)
        self.report({'INFO'}, f"Offset: {len(made)} object(s)" + ("; " + "; ".join(notes) if notes else ""))
        return {'FINISHED'} if made else {'CANCELLED'}


CLASSES = (SURFCORE_OT_object_offset,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
