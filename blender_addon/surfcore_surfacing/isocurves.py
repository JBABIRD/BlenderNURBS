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
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty, IntProperty


def _sc():
    from . import sc
    return sc


def _spans(knots, deg):
    inner = knots[deg:len(knots) - deg]
    return max(len(set(round(k, 12) for k in inner)) - 1, 1)


def contour_uv(S, field, tol, depth=6, per_span=8, most=256, value=None, snap=0.0):
    """The lines where field(points, normals) = 0 on the world-space surface S, as (u, v) polylines. `value`: a function of
    the (u, v) points (an array) instead of the field; it may jump (a curvature over a knot), a jump over 0 is no line.
    `snap`: values up to it count as 0 (noise on a part of the surface where the value is 0)."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    u0, u1, v0, v1 = ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]
    nu = int(min(most, max(16, per_span * _spans(ku, du))))
    nv = int(min(most, max(16, per_span * _spans(kv, dv))))
    us, vs = np.linspace(u0, u1, nu + 1), np.linspace(v0, v1, nv + 1)

    def f_at(uv):
        if not len(uv):
            return np.zeros(0)
        if value is not None:
            f = np.nan_to_num(np.asarray(value(np.asarray(uv, dtype=np.float64)), dtype=np.float64))
            return np.where(np.abs(f) <= snap, 0.0, f)
        P, N = sc.surface_eval(S, [(float(a), float(b)) for a, b in uv])
        N = np.asarray(N, dtype=np.float64)
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
        f = np.asarray(field(np.asarray(P, dtype=np.float64), N), dtype=np.float64)
        return np.where(np.abs(f) <= snap, 0.0, f) if snap else f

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
    f0 = np.abs(fa - f_at(B))
    for _ in range(40):                                 # bisection on every crossing edge at once
        M = (A + B) / 2
        fm = f_at(M)
        same = np.sign(fm) == np.sign(fa)
        A = np.where(same[:, None], M, A)
        fa = np.where(same, fm, fa)
        B = np.where(same[:, None], B, M)
    good = np.ones(len(edges), dtype=bool)
    if value is not None:                               # across a jump the two sides stay apart
        good = np.abs(fa - f_at(B)) <= np.maximum(1e-3 * f0, 2.0 * snap)
    point = {e: tuple((A[k] + B[k]) / 2) for k, e in enumerate(edges) if good[k]}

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

    def on_contour(A, B):
        """The places on the contour beside the middles of the chords A -> B (nan: none there), all at once: the nearest
        ones, looked for up to a cell away (farther off, at a tight bend, lies another part of the line)."""
        m, t = (A + B) / 2, B - A
        nrm = np.stack([-t[:, 1] / dv_, t[:, 0] / du_], axis=1)     # normal to the chord, in cell units
        ln = np.linalg.norm(nrm, axis=1)
        nrm = nrm / np.where(ln > 0, ln, 1.0)[:, None] * np.array((du_, dv_))
        lo, hi, fl, fh = m.copy(), m.copy(), np.ones(len(m)), np.ones(len(m))
        todo = np.arange(len(m))
        for x in (0.125, 0.25, 0.5, 1.0, None):
            w = (np.minimum(x * ln[todo], 1.0) if x else np.ones(len(todo)))[:, None] * nrm[todo]
            lo[todo], hi[todo] = np.clip(m[todo] - w, (u0, v0), (u1, v1)), np.clip(m[todo] + w, (u0, v0), (u1, v1))
            fl[todo], fh[todo] = f_at(lo[todo]), f_at(hi[todo])
            todo = todo[fl[todo] * fh[todo] > 0]
            if not len(todo):
                break
        ok, f0 = fl * fh <= 0, np.abs(fl - fh)
        for _ in range(40):
            mid = (lo + hi) / 2
            fm = f_at(mid)
            same = np.sign(fm) == np.sign(fl)
            lo, hi = np.where(same[:, None], mid, lo), np.where(same[:, None], hi, mid)
            fl = np.where(same, fm, fl)
        if value is not None:
            ok &= np.abs(fl - f_at(hi)) <= np.maximum(1e-3 * f0, 2.0 * snap)
        return np.where(ok[:, None], (lo + hi) / 2, np.nan)

    out = []
    for line in lines:
        pts = np.asarray(line, dtype=np.float64)
        for _ in range(depth if len(line) > 1 else 0):
            P = np.asarray(sc.surface_eval(S, [tuple(p) for p in pts.tolist()])[0])
            q = on_contour(pts[:-1], pts[1:])
            ok = np.isfinite(q[:, 0])
            if ok.any():
                Q = np.asarray(sc.surface_eval(S, [tuple(p) for p in q[ok].tolist()])[0])
                ok[ok] = np.linalg.norm(Q - ((P[:-1] + P[1:]) / 2)[ok], axis=1) > tol
            if not ok.any():
                break
            at = np.nonzero(ok)[0] + 1
            pts = np.insert(pts, at, q[ok], axis=0)
        out.append([tuple(p) for p in pts.tolist()])
    return out


def _inside_trim(ob, uv, loops=None):
    """Which (u, v) points lie in the trimmed region (all when untrimmed); loops: these trims instead of the surface's own."""
    from . import master_trim_loops
    from .meshtools import _in_polygon
    loops = master_trim_loops(ob) if loops is None else loops
    P = np.asarray(uv, dtype=np.float64)
    if not loops:
        return np.ones(len(P), dtype=bool)
    k = np.zeros(len(P), dtype=int)
    for lp in loops:
        k += _in_polygon(P, np.asarray(lp[:-1], dtype=np.float64)).astype(int)
    return k % 2 == 1


def _split_trimmed(ob, line, loops=None):
    ins = _inside_trim(ob, line, loops)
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


def curve_pieces(ob, S, field, tol, depth, loops=None):
    """The lines on the surface `ob` (world tuple S) where field = 0, inside its trims (or `loops`): [("COS", points, uv)]."""
    size = float(np.ptp(np.asarray(S[6], dtype=np.float64), axis=0).max())
    out = []
    for line in contour_uv(S, field, tol, depth):
        for piece in _split_trimmed(ob, line, loops):
            P = np.asarray(_sc().surface_eval(S, piece)[0], dtype=np.float64)
            if float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) < max(10 * tol, 1e-6 * size):
                continue                                # collapsed (a degenerate edge, e.g. a pole)
            out.append(("COS", [tuple(p) for p in P], piece))
    return out


def make_curves(context, ob, field, tol, depth, label):
    """Curves on the surface `ob` where field = 0. Returns the curve objects."""
    from .surfedit import _make_cos, sworld
    made = []
    for _kind, pts, piece in curve_pieces(ob, sworld(ob), field, tol, depth):
        c = _make_cos(context, f"{ob.name} {label}", pts, piece, ob)
        c["sc_eval_curve"] = label
        made.append(c)
    return made


def isoangle_pieces(ob, S, spec):
    """Iso Angle's history (curvehist.py, "ISOANGLE"): the pieces of one level on the surface `ob` now, inside the trims it
    had when they were made."""
    from .units import to_units
    tol = to_units(spec["tolerance"], bpy.context.scene)
    return curve_pieces(ob, S, iso_field(spec["vector"], spec["level"]), tol, spec["depth"], spec.get("loops") or [])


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
    history: BoolProperty(name="Create History", default=True,
                          description="The curves follow when the surface changes (Alias: on, mo_isoangle_history)")
    sc_vector: FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'},
                                   description="The Iso Angle vector the curves were made with (0: the shade's vector now)")

    def execute(self, context):
        from . import master_trim_loops
        from .curvehist import write_spec
        from .units import to_metres
        if not any(self.sc_vector):                     # (Query Edit and the options window keep the vector of the run)
            self.sc_vector = tuple(context.scene.surfcore_isoang_vector)
        vec = tuple(self.sc_vector)
        c = math.cos(math.radians(self.angle))
        levels = [c] if abs(c) < 1e-12 else [c, -c]   # the shade is mirrored about n . v = 0
        surfs = _surfaces(context)
        if not surfs:
            self.report({'INFO'}, "Iso Angle Curves: no surfaces")
            return {'CANCELLED'}
        made = []
        for ob in surfs:
            for li, lv in enumerate(levels):
                got = make_curves(context, ob, iso_field(vec, lv), self.tolerance, self.depth, f"iso angle {self.angle:g}")
                if self.history and got:                # one run per surface and level: its pieces follow the surface
                    write_spec(got, {"tool": "ISOANGLE", "curves": [], "surfaces": [ob.name], "part": [ob.name, li],
                                     "vector": [float(x) for x in vec], "level": float(lv), "angle": float(self.angle),
                                     "tolerance": to_metres(self.tolerance, context.scene), "depth": int(self.depth),
                                     "loops": master_trim_loops(ob) or None})
                made += got
        _finish(context, made)
        self.report({'INFO'}, f"Iso Angle Curves: {len(made)} curve(s) on {len(surfs)} surface(s)")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_draft_curves, SURFCORE_OT_isoangle_curves)


def register():
    from .prompts import prepare
    from .units import real_lengths
    bpy.utils.register_class(real_lengths(SURFCORE_OT_draft_curves))   # length options in real units (metres declared)
    bpy.utils.register_class(prepare(SURFCORE_OT_isoangle_curves))      # (prepare: real lengths too)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
