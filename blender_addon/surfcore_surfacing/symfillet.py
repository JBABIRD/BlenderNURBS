# SPDX-License-Identifier: GPL-3.0-or-later
"""Symmetric Fillet as Alias 2027 builds it (Surfaces > Multi-Surface Fillet > Symmetric Fillet):
"a blend defined by one edge (tangent line) on a surface set. A tangent or curvature fillet surface is
built to match to a second surface set, and optionally the input surfaces are trimmed."

Here: the tangent line is a curve on the first surface (or one of its natural edges). At every station
of the line the fillet touches the first surface exactly there; the circle (ball) that is tangent to
the first surface at that point and to the second surface gives the contact on the second surface and
the corner of the two tangent lines, which lies at the same distance from both contacts (symmetric).
Section types (Alias' option defaults: G2 Curvature, Curvature Both sides, Form Factor 0.5, degree
5 x 5, trim automatic):
  G1 Circular  the arc of that circle
  G2 Curvature a degree 5 Bezier section, its second and third CVs on each tangent line (zero
               curvature at the ends: curvature continuous with flat surfaces; on curved surfaces only
               approximately); G3 Curvature degree 7, three CVs on each tangent line. The CV spacing
               is Alias' (section_cvs; compared CV by CV in Alias, alias_check/SYMMETRIC_FILLET_2027.md).
"""

import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty


def _closest(sc, S, p):
    u, v, d = sc.surface_closest(S, tuple(map(float, p)))
    q, n = sc.surface_eval(S, [(u, v)])
    return (u, v), np.array(q[0]), np.array(n[0]), d


def _ball(sc, B, pa, na, side, rmax):
    """Radius r and contact on B of the circle tangent to the first surface at pa (centre
    pa + side * r * na) and tangent to B. None when there is none within rmax."""
    def g(r):
        c = pa + side * r * na
        return _closest(sc, B, c)[3] - r
    lo, hi = 0.0, None
    r = rmax / 64.0
    while r <= rmax:
        if g(r) < 0.0:
            hi = r
            break
        lo, r = r, r * 2.0
    if hi is None:
        return None
    for _ in range(60):
        m = 0.5 * (lo + hi)
        if g(m) > 0.0:
            lo = m
        else:
            hi = m
    r = 0.5 * (lo + hi)
    c = pa + side * r * na
    uvb, pb, nb, _d = _closest(sc, B, c)
    return r, c, pb, uvb


def _bezier(P, t):
    from math import comb
    n = len(P) - 1
    return sum(comb(n, i) * t ** i * (1 - t) ** (n - i) * P[i] for i in range(n + 1))


def section_points(pa, pb, c, r, section, form, n=11):
    """Points of one fillet section from pa (first surface) to pb (second surface)."""
    ra, rb = (pa - c) / r, (pb - c) / r
    mid = ra + rb
    nm = np.linalg.norm(mid)
    if nm < 1e-12:
        raise ValueError("the surfaces are parallel here: no fillet")
    mid /= nm
    half = 0.5 * np.arccos(np.clip(ra @ rb, -1.0, 1.0))
    if section == "G1_CIRCULAR":
        # the arc, by angle
        axis = np.cross(ra, rb)
        axis /= np.linalg.norm(axis)
        ang = 2.0 * half
        return [c + r * (ra * np.cos(a) + np.cross(axis, ra) * np.sin(a)) for a in np.linspace(0.0, ang, n)]
    K = c + mid * (r / np.cos(half))           # the corner of the two tangent lines
    d = r * np.tan(half)                       # contact distance from the corner (equal on both sides)
    ea, eb = (K - pa) / d, (K - pb) / d        # unit, from the contacts toward the corner
    P = np.array(section_cvs(pa, pb, ea, eb, d, form, 3 if section == "G3_CURVATURE" else 2))
    return [_bezier(P, t) for t in np.linspace(0.0, 1.0, n)]


def section_cvs(pa, pb, ea, eb, d, form, m):
    """Alias' G2 / G3 section (read from its CVs, 2026-11-12): m CVs after each contact on its tangent
    line (m = 2 for degree 5, 3 for degree 7); the arms shrink linearly from the contact inward, from 1
    to form, the last one being the arm across the corner between the two innermost CVs:
    arm_i = a * (1 + (form - 1) * i / m), i = 0 .. m, and the legs fill the contact distance d."""
    fac = [1.0 + (form - 1.0) * i / m for i in range(m + 1)]
    g = float(np.linalg.norm(ea - eb))         # across arm = g * the innermost CV's distance to the corner
    a = 1.0 / (sum(fac[:m]) + fac[m] / g)
    xs = np.cumsum([f * a for f in fac[:m]])
    return [pa] + [pa + ea * (x * d) for x in xs] + [pb + eb * (x * d) for x in reversed(xs)] + [pb]


def symmetric_fillet_line(sc, A, uv_line, B, section="G2_CURVATURE", form=0.5, flip=False, stations=31):
    """The fillet along the tangent line uv_line on surface A, matching B. Returns (surface, contact uv
    polyline on B, uv polyline on A, (r min, r max))."""
    from .panelgap import _fit, _resample
    uvc, P = _resample(sc, A, uv_line, stations)
    N = np.array(sc.surface_eval(A, [tuple(map(float, p)) for p in uvc])[1])
    # Alias: the fillet lies on the side of A's normal (its blue arrow), Flip Fillet the other side;
    # seen 2026-11-12 with a floor whose normal points down: the fillet went below it, although the
    # wall's larger part was above
    side = -1.0 if flip else 1.0
    size = float(np.linalg.norm(np.array(B[6]).max(axis=0) - np.array(B[6]).min(axis=0))
                 + np.linalg.norm(np.array(A[6]).max(axis=0) - np.array(A[6]).min(axis=0)))
    rows, uvb, radii = [], [], []
    for p, n in zip(P, N):
        res = _ball(sc, B, p, n, side, size)
        if res is None:
            raise ValueError("no fillet from this line to the second surface (try Flip Fillet)")
        r, c, pb, ub = res
        rows.append(section_points(p, pb, c, r, section, form, 15 if section == "G3_CURVATURE" else 11))
        uvb.append(ub)
        radii.append(r)
    tol = 1e-3 * min(radii)
    F, _dev = _fit(sc, rows, tol, 7 if section == "G3_CURVATURE" else 5, 1)
    return F, uvb, [tuple(map(float, x)) for x in uvc], (min(radii), max(radii))


class SURFCORE_OT_symmetric_fillet_line(bpy.types.Operator):
    """Symmetric Fillet (Alias): a fillet that touches the first surface exactly along a tangent line (a curve on
    that surface) and matches a second surface, the contacts symmetric about the corner. Pick the curve on
    surface, then the second surface"""
    bl_idname = "surfcore.symmetric_fillet_line"
    bl_label = "Symmetric Fillet"
    bl_options = {'REGISTER', 'UNDO'}
    section: EnumProperty(name="Section Type", items=[
        ("G2_CURVATURE", "G2 Curvature", "Curvature continuous (Alias default)"),
        ("G3_CURVATURE", "G3 Curvature", "Curvature rate continuous too; degree 7 across"),
        ("G1_CIRCULAR", "G1 Circular", "Circular section, tangent to both")], default="G2_CURVATURE")
    form: FloatProperty(name="Form Factor", default=0.5, min=0.1, max=2.0,
                        description="Innermost arm of the section hull (across the corner) / outermost arm (Alias: 0.5)")
    flip: BoolProperty(name="Flip Fillet", default=False,
                       description="Build the fillet on the other side of the first surface (default: along its normal, as Alias)")
    trim: BoolProperty(name="Trim", default=True, description="Trim both surfaces at the contact lines (Alias: automatic)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .surfedit import COS_KEY, cos_uv, sworld, trim_with_uv
        context.view_layer.update()
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if len(curves) != 1:
            self.report({'INFO'}, "Symmetric Fillet: pick the tangent line (a curve on surface) and the second surface")
            return {'CANCELLED'}
        crv = curves[0]
        a_name = json.loads(crv[COS_KEY]).get("surface") if COS_KEY in crv else None
        A = bpy.data.objects.get(a_name) if a_name else None
        others = [o for o in surfs if o is not A]
        if A is None:
            if len(surfs) != 2:
                self.report({'INFO'}, "Symmetric Fillet: pick a curve on surface, or the curve and both surfaces")
                return {'CANCELLED'}
            A, others = surfs[0], surfs[1:]
        if len(others) != 1:
            self.report({'INFO'}, "Symmetric Fillet: pick the second surface")
            return {'CANCELLED'}
        Bo = others[0]
        SA, SB = sworld(A), sworld(Bo)
        uv = cos_uv(crv, A)
        try:
            F, uvb, uva, (r0, r1) = symmetric_fillet_line(sc, SA, uv, SB, self.section, self.form, self.flip)
        except (ValueError, ZeroDivisionError) as e:
            self.report({'WARNING'}, f"Symmetric Fillet: {e}")
            return {'CANCELLED'}
        from .surftools import BUILD_KEY
        ob = create_cage(f"symfillet {A.name}", F, list(A.users_collection))
        rebuild_display(ob)
        # history (Alias: Create History on): the fillet follows the line and the surfaces
        ob[BUILD_KEY] = json.dumps({"tool": "SYMFILLETLINE", "curves": [crv.name], "surfaces": [A.name, Bo.name],
                                    "section": self.section, "form": self.form, "flip": self.flip})
        if self.trim:
            from .surftools import record_retrim
            record_retrim(ob, [A, Bo])
            centre = np.array(sc.surface_eval(F, [(0.5 * (F[2][0] + F[2][-1]), 0.5 * (F[3][0] + F[3][-1]))])[0][0])
            for o, S_, line in ((A, SA, uva), (Bo, SB, uvb)):
                cu, cv, _d = sc.surface_closest(S_, tuple(centre))
                trim_with_uv(o, line, (cu, cv), keep_click=False)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        k = 1000.0 * context.scene.unit_settings.scale_length
        self.report({'INFO'}, f"Symmetric Fillet: radius {r0 * k:.4g} .. {r1 * k:.4g} mm")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_symmetric_fillet_line,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
