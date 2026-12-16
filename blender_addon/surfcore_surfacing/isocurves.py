# SPDX-License-Identifier: GPL-3.0-or-later
"""Curves from the diagnostic shades, after Alias 2027: Surface Evaluation > Draft Angle's Create Curves (Zero Degree
on; Alias' prefs: Subdivision Depth 6, Tolerance 0.001 mm) and Iso Angle's Curve Control (iso-angle curves; Alias'
prefs: Angle 90, curves on surface).

A contour of a value over a surface: the value is sampled on a grid over (u, v) (8 points a span, at least 16 and
at most 256 a direction), each grid edge where it changes sign gives a point found exactly by bisection, the cells'
points are chained into lines (a saddle cell paired by its centre value), and between two points one more is put on
the contour (along the normal to the chord in (u, v)) wherever the chord is farther than Tolerance from it, up to
Subdivision Depth times. Each line becomes a curve on surface (its 3D curve fitted, its (u, v) points kept exact);
trimmed-away parts are left out, and so are lines of no length (along a degenerate edge such as a pole, where the
normal is not defined).

Draft Angle: the value asin(n . d) - angle (the shade's draft angle against the pull direction d), at 0 degrees
(Zero Degree) and at the Pos / Neg Draft Angles of the sides that are on. Iso Angle: n . v - cos(Angle) for the
shade's vector v (Angle 90: the silhouette n . v = 0) and, as the shade is mirrored about 0, n . v + cos(Angle).
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty


def _sc():
    from . import sc
    return sc


def _spans(knots, deg):
    inner = knots[deg:len(knots) - deg]
    return max(len(set(round(k, 12) for k in inner)) - 1, 1)


def contour_uv(S, field, tol, depth=6, per_span=8, most=256):
    """The lines where field(points, normals) = 0 on the world-space surface S, as (u, v) polylines."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    u0, u1, v0, v1 = ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]
    nu = int(min(most, max(16, per_span * _spans(ku, du))))
    nv = int(min(most, max(16, per_span * _spans(kv, dv))))
    us, vs = np.linspace(u0, u1, nu + 1), np.linspace(v0, v1, nv + 1)

    def f_at(uv):
        if not len(uv):
            return np.zeros(0)
        P, N = sc.surface_eval(S, [(float(a), float(b)) for a, b in uv])
        N = np.asarray(N, dtype=np.float64)
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
        return np.asarray(field(np.asarray(P, dtype=np.float64), N), dtype=np.float64)

    G = np.array([(a, b) for a in us for b in vs])
    F = f_at(G).reshape(nu + 1, nv + 1)
    F = np.where(F == 0.0, 1e-300, F)                   # a value exactly 0 counts as positive

    # the crossings on the grid edges: ("u", i, j) runs from (i, j) to (i + 1, j), ("v", i, j) to (i, j + 1)
    edges, A, B = [], [], []
    for i in range(nu + 1):
        for j in range(nv + 1):
            if i < nu and F[i, j] * F[i + 1, j] < 0:
                edges.append(("u", i, j))
                A.append((us[i], vs[j]))
                B.append((us[i + 1], vs[j]))
            if j < nv and F[i, j] * F[i, j + 1] < 0:
                edges.append(("v", i, j))
                A.append((us[i], vs[j]))
                B.append((us[i], vs[j + 1]))
    if not edges:
        return []
    A, B = np.array(A), np.array(B)
    fa = f_at(A)
    for _ in range(40):                                 # bisection on every crossing edge at once
        M = (A + B) / 2
        fm = f_at(M)
        same = np.sign(fm) == np.sign(fa)
        A = np.where(same[:, None], M, A)
        fa = np.where(same, fm, fa)
        B = np.where(same[:, None], B, M)
    point = {e: tuple((A[k] + B[k]) / 2) for k, e in enumerate(edges)}

    # segments per cell
    links = {}

    def link(a, b):
        links.setdefault(a, []).append(b)
        links.setdefault(b, []).append(a)
    for i in range(nu):
        for j in range(nv):
            sides = [e for e in (("u", i, j), ("v", i + 1, j), ("u", i, j + 1), ("v", i, j)) if e in point]
            if len(sides) == 2:
                link(*sides)
            elif len(sides) == 4:                       # saddle: pair by the centre's sign
                c = f_at([((us[i] + us[i + 1]) / 2, (vs[j] + vs[j + 1]) / 2)])[0]
                if (c > 0) == (F[i, j] > 0):
                    link(sides[0], sides[1])
                    link(sides[2], sides[3])
                else:
                    link(sides[0], sides[3])
                    link(sides[1], sides[2])
    # chain into lines (open ones from their ends first)
    seen, lines = set(), []
    starts = [e for e in links if len(links[e]) == 1] + list(links)
    for s in starts:
        if s in seen:
            continue
        line, cur, prev = [s], s, None
        seen.add(s)
        while True:
            nxt = [x for x in links[cur] if x != prev and x not in seen]
            if not nxt:
                if len(line) > 2 and line[0] in links[cur] and prev is not None:
                    line.append(line[0])                # closed
                break
            prev, cur = cur, nxt[0]
            seen.add(cur)
            line.append(cur)
        lines.append([point[e] for e in line])

    # refine between points: a point on the contour wherever the chord is farther than tol from it
    du_, dv_ = (u1 - u0) / nu, (v1 - v0) / nv

    def on_contour(a, b):
        m = (np.asarray(a) + np.asarray(b)) / 2
        t = np.asarray(b) - np.asarray(a)
        nrm = np.array((-t[1] / dv_, t[0] / du_))       # normal to the chord, in cell units
        nrm = nrm / (np.linalg.norm(nrm) or 1.0) * np.array((du_, dv_))
        lo, hi = m - nrm, m + nrm
        lo, hi = np.clip(lo, (u0, v0), (u1, v1)), np.clip(hi, (u0, v0), (u1, v1))
        fl, fh = f_at([lo, hi])
        if fl * fh > 0:
            return None
        for _ in range(40):
            mid = (lo + hi) / 2
            fm = f_at([mid])[0]
            if np.sign(fm) == np.sign(fl):
                lo, fl = mid, fm
            else:
                hi = mid
        return tuple((lo + hi) / 2)

    out = []
    for line in lines:
        pts = list(line)
        for _ in range(depth):
            P = np.asarray(sc.surface_eval(S, pts)[0])
            new, added = [pts[0]], False
            for k in range(len(pts) - 1):
                q = on_contour(pts[k], pts[k + 1])
                if q is not None:
                    Q = np.asarray(sc.surface_eval(S, [q])[0][0])
                    if np.linalg.norm(Q - (P[k] + P[k + 1]) / 2) > tol:
                        new.append(q)
                        added = True
                new.append(pts[k + 1])
            pts = new
            if not added:
                break
        out.append(pts)
    return out


def _inside_trim(ob, uv):
    """Which (u, v) points lie in the trimmed region (all when untrimmed)."""
    from . import master_trim_loops
    from .meshtools import _in_polygon
    loops = master_trim_loops(ob)
    P = np.asarray(uv, dtype=np.float64)
    if not loops:
        return np.ones(len(P), dtype=bool)
    k = np.zeros(len(P), dtype=int)
    for lp in loops:
        k += _in_polygon(P, np.asarray(lp[:-1], dtype=np.float64)).astype(int)
    return k % 2 == 1


def _split_trimmed(ob, line):
    ins = _inside_trim(ob, line)
    out, cur = [], []
    for p, ok in zip(line, ins):
        if ok:
            cur.append(p)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [c for c in out if len(c) >= 2]


def make_curves(context, ob, field, tol, depth, label):
    """Curves on the surface `ob` where field = 0. Returns the curve objects."""
    from .surfedit import _make_cos, sworld
    S = sworld(ob)
    size = float(np.ptp(np.asarray(S[6], dtype=np.float64), axis=0).max())
    made = []
    for line in contour_uv(S, field, tol, depth):
        for piece in _split_trimmed(ob, line):
            P = np.asarray(_sc().surface_eval(S, piece)[0], dtype=np.float64)
            if float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) < max(10 * tol, 1e-6 * size):
                continue                                # collapsed (a degenerate edge, e.g. a pole)
            pts = [tuple(p) for p in P]
            c = _make_cos(context, f"{ob.name} {label}", pts, piece, ob)
            c["sc_eval_curve"] = label
            made.append(c)
    return made


def draft_field(pull, angle_deg):
    d = np.asarray(pull, dtype=np.float64)
    d = d / (np.linalg.norm(d) or 1.0)
    s = math.sin(math.radians(angle_deg))
    return lambda P, N: N @ d - s


def iso_field(vec, sign_cos):
    v = np.asarray(vec, dtype=np.float64)
    v = v / (np.linalg.norm(v) or 1.0)
    return lambda P, N: N @ v - sign_cos


def _surfaces(context):
    from . import is_surface
    obs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
    return obs or [o for o in context.visible_objects if is_surface(o) and not o.get("sc_display")]


def _finish(context, made):
    from .surfedit import _select
    _select(context, made)


class SURFCORE_OT_draft_curves(bpy.types.Operator):
    """Create Curves (Alias: Surface Evaluation > Draft Angle): curves on the picked surfaces (all when none are
    picked) where the draft angle against the pull direction is 0 (Zero Degree) and the Pos / Neg Draft Angles"""
    bl_idname = "surfcore.draft_curves"
    bl_label = "Create Curves"
    bl_options = {'REGISTER', 'UNDO'}
    zero_line: BoolProperty(name="Zero Degree", default=True, description="The 0 degree line (Alias: on)")
    draft_lines: BoolProperty(name="Draft Angles", default=True,
                              description="The lines at the Pos / Neg Draft Angles (of the sides that are on)")
    tolerance: FloatProperty(name="Tolerance", default=0.000001, min=1e-9, unit='LENGTH', precision=6,
                             description="Largest distance of the chords from the line (Alias: 0.001 mm)")
    depth: IntProperty(name="Subdivision Depth", default=6, min=0, max=12, description="Alias: 6")

    def execute(self, context):
        sce = context.scene
        pull = tuple(sce.surfcore_draft_vector)
        angles = [(0.0, "draft 0")] if self.zero_line else []
        if self.draft_lines:
            if sce.surfcore_draft_pos_on:
                angles.append((sce.surfcore_draft_pos_angle, f"draft {sce.surfcore_draft_pos_angle:g}"))
            if sce.surfcore_draft_neg_on:
                angles.append((sce.surfcore_draft_neg_angle, f"draft {sce.surfcore_draft_neg_angle:g}"))
        surfs = _surfaces(context)
        if not surfs or not angles:
            self.report({'INFO'}, "Create Curves: no surfaces, or no line switched on")
            return {'CANCELLED'}
        from .visual import opposite
        made = []
        for ob in surfs:
            d = [-x for x in pull] if opposite(ob) else pull        # the shade's draft angle: the visual normal's
            for a, label in angles:
                made += make_curves(context, ob, draft_field(d, a), self.tolerance, self.depth, label)
        _finish(context, made)
        self.report({'INFO'}, f"Create Curves: {len(made)} curve(s) on {len(surfs)} surface(s)")
        return {'FINISHED'}


class SURFCORE_OT_isoangle_curves(bpy.types.Operator):
    """Iso Angle curves (Alias: Iso Angle > Curve Control): curves on the picked surfaces (all when none are picked)
    where the normal makes Angle with the Iso Angle vector (Angle 90: the silhouette)"""
    bl_idname = "surfcore.isoangle_curves"
    bl_label = "Iso Angle Curves"
    bl_options = {'REGISTER', 'UNDO'}
    angle: FloatProperty(name="Angle", default=90.0, min=0.0, max=180.0, description="Alias: 90")
    tolerance: FloatProperty(name="Tolerance", default=0.000001, min=1e-9, unit='LENGTH', precision=6,
                             description="Largest distance of the chords from the line")
    depth: IntProperty(name="Subdivision Depth", default=6, min=0, max=12)

    def execute(self, context):
        vec = tuple(context.scene.surfcore_isoang_vector)
        c = math.cos(math.radians(self.angle))
        levels = [c] if abs(c) < 1e-12 else [c, -c]   # the shade is mirrored about n . v = 0
        surfs = _surfaces(context)
        if not surfs:
            self.report({'INFO'}, "Iso Angle Curves: no surfaces")
            return {'CANCELLED'}
        made = []
        for ob in surfs:
            for lv in levels:
                made += make_curves(context, ob, iso_field(vec, lv), self.tolerance, self.depth,
                                    f"iso angle {self.angle:g}")
        _finish(context, made)
        self.report({'INFO'}, f"Iso Angle Curves: {len(made)} curve(s) on {len(surfs)} surface(s)")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_draft_curves, SURFCORE_OT_isoangle_curves)


def register():
    from .units import real_lengths
    for c in CLASSES:
        bpy.utils.register_class(real_lengths(c))       # length options in real units (metres declared)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
