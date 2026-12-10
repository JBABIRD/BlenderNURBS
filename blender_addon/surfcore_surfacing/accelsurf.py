# SPDX-License-Identifier: GPL-3.0-or-later
"""Accelerated Surface (Alias Surfaces palette; built from the Alias 2027 help page, not compared in Alias):
a surface that leaves a surface along a line on it (a curve on surface, or a curve with its surface picked),
tangent (G1), curvature (G2) or G3 continuous with it, and runs out to a Length across the surface and a Normal
Distance above it.

Per station along the curve: p on the surface, n its normal, w the direction across (n x t, Flip: the other
way); O the point of the surface at the chordal distance Length from p in the plane across the curve, E = O +
Normal Distance x the normal at O. The section is a Bezier curve of degree continuity + 1: its first CVs follow
the surface's normal section through p along w (G1: P1 on the tangent plane; G2 / G3: the next ones on the
osculating parabola, so the curvature matches), spread over Form Factor x the distance to E; the last CV is E.
The sections are fitted along the curve (degree 5, spans halved until within 5 x the position tolerance, as
Fillet Flange). Alias' defaults from its prefs (mo_accelerated_surface_*): Length 5 mm (offset 0.5 cm), G2
(degree 3), Normal Distance 20 mm (shift 2.0 cm) and Form Factor 0.5 (reparam value) -- the meaning of the last
two pref names is a guess.
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

TOOL = "ACCEL"


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-300 else v


def accelerated_surface(sc, S, crv, opts, tol, stations=41):
    """(SurfT, contact (u, v) list, contact points) of the Accelerated Surface along `crv` on S."""
    from .fflange import _fit_tracks, _basis, halving_spans
    g = {"G1": 1, "G2": 2, "G3": 3}[opts.get("continuity", "G2")]
    m = g + 1
    L = float(opts.get("length", 5.0))
    h = float(opts.get("normal_distance", 20.0))
    ff = float(opts.get("form", 0.5))
    side = -1.0 if opts.get("flip") else 1.0
    if L < 0.0:
        side, L = -side, -L
    if L <= 0.0:
        raise ValueError("the Length must not be 0")
    X = S
    for e in ("U0", "U1", "V0", "V1"):          # the offset may run past the surface's edges
        try:
            X = sc.surface_extend(X, e, 4.0 * L)
        except ValueError:
            pass
    deg, kn = crv[0], crv[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])

    def on_surface(q):
        cu, cv, _d = sc.surface_closest(X, tuple(map(float, q)))
        p, n = (np.array(a[0], dtype=np.float64) for a in sc.surface_eval(X, [(cu, cv)]))
        return p, _unit(n)

    def station(x):
        d = sc.curve_eval(crv, ta + (tb - ta) * float(x), 1)
        p, n = on_surface(d[0])
        t = np.asarray(d[1], dtype=np.float64)
        t = _unit(t - n * float(t @ n))
        w = _unit(np.cross(n, t)) * side
        q = p + L * w                            # O: on the surface, L from p, in the plane across t
        for _ in range(30):
            o, _no = on_surface(q)
            r = o - p
            r = r - t * float(r @ t)
            if np.linalg.norm(r) < 1e-300:
                break
            q_new = p + _unit(r) * L
            if np.linalg.norm(q_new - q) < 1e-12 * (1.0 + L):
                q = q_new
                break
            q = q_new
        o, no = on_surface(q)
        if float(no @ n) < 0.0:
            no = -no
        E = o + h * no
        ww = E - p
        ww = _unit(ww - n * float(ww @ n))       # across the curve in the tangent plane, toward E
        D = float((E - p) @ ww)
        a = max(ff, 1e-3) * D / g if g else D / m
        # the surface's normal curvature along ww at p (from a nearby point on it)
        eps = 0.05 * max(D, 1e-9)
        q1, _n1 = on_surface(p + eps * ww)
        dq = q1 - p
        kap = 2.0 * float(dq @ n) / max(float(dq @ dq), 1e-300)
        P = [p + k * a * ww + (kap * m * a * a * k * (k - 1) / (2.0 * (m - 1)) if m > 1 else 0.0) * n
             for k in range(g + 1)]
        P.append(E)
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, p)))
        return np.array(P), (cu, cv), p, o

    table = {}

    def rows_at(ps):
        for q in ps:
            q = round(float(q), 12)
            if q not in table:
                table[q] = station(q)

    rows_at(np.linspace(0.0, 1.0, stations))
    explicit = opts.get("explicit")             # Alias' Explicit Control: (U degree, U spans) along the curve
    du = int(explicit[0]) if explicit else 5

    def fit(inner):
        bounds = [0.0] + list(inner) + [1.0]
        for b0, b1 in zip(bounds[:-1], bounds[1:]):
            rows_at(np.linspace(b0, b1, du + 4))
        ps = sorted(table)
        T = np.array([table[q][0] for q in ps])
        knots, C = _fit_tracks(np.array(ps), T, inner, du)
        A = _basis(knots, du, ps)
        dev = np.max(np.linalg.norm(np.einsum('ij,jkl->ikl', A, C) - T, axis=2), axis=1)
        idx = np.clip(np.searchsorted(bounds, ps, side="right") - 1, 0, len(bounds) - 2)
        errs = [float(dev[idx == i].max()) if np.any(idx == i) else 0.0 for i in range(len(bounds) - 1)]
        return knots, C, errs

    if explicit:                                # uniform spans as given, one fit
        inner = [i / int(explicit[1]) for i in range(1, int(explicit[1]))]
    else:
        inner, _log = halving_spans(lambda inn: fit(inn)[2], 5.0 * tol, 64)
    knots, C, _errs = fit(inner)
    nu = len(inner) + 1 + du
    F = (du, m, list(knots), [0.0] * (m + 1) + [1.0] * (m + 1), nu, m + 1,
         [tuple(map(float, q)) for row in C for q in row], None)
    ps = sorted(table)
    if opts.get("offset_points") is not None:   # the offset boundary on the surface (Length away)
        opts["offset_points"][:] = [tuple(map(float, table[q][3])) for q in ps]
    return F, [table[q][1] for q in ps], [tuple(map(float, table[q][2])) for q in ps]


def compute_build(sc, curves, surfs, spec):
    """sc_build ACCEL (history): the surface again from the curve and its surface (world tuples)."""
    from .fflange import _tol
    F, _uv, _p = accelerated_surface(sc, surfs[0], curves[0], spec, _tol())
    return F, ""


class SURFCORE_OT_accelerated_surface(bpy.types.Operator):
    """Accelerated Surface (Alias): a surface leaving the picked curve on surface tangent / curvature continuous with
    its surface, out to a Length across it and a Normal Distance above it"""
    bl_idname = "surfcore.accelerated_surface"
    bl_label = "Accelerated Surface"
    bl_options = {'REGISTER', 'UNDO'}

    length: FloatProperty(name="Length", default=0.005, unit='LENGTH',
                          description="Distance across the surface from the curve (Alias' pref: 5 mm; negative: the "
                                      "other side)")
    normal_distance: FloatProperty(name="Normal Distance", default=0.02, unit='LENGTH',
                                   description="Height above the surface along its normal at the far end (negative: "
                                               "below); default from Alias' pref 'shift' 2 cm, not verified")
    continuity: EnumProperty(name="Continuity", items=[("G1", "G1 Tangent", "Degree 2 across"),
                                                       ("G2", "G2 Curvature", "Degree 3 across (Alias' pref)"),
                                                       ("G3", "G3 Curvature", "Degree 4 across")], default="G2")
    form: FloatProperty(name="Form Factor", default=0.5, min=0.05, max=1.0,
                        description="How far the continuity CVs spread toward the far edge (small: the surface leaves "
                                    "the base steeply; default from Alias' pref, not verified)")
    flip: BoolProperty(name="Flip", default=False, description="The other side of the curve")
    offset_cos: BoolProperty(name="Offset Curve on Surface", default=False,
                             description="A curve on the surface at the offset boundary, Length from the curve (Alias "
                                         "help: optional, for continuity)")
    explicit: BoolProperty(name="Explicit Control", default=False,
                           description="U degree and spans along the curve as given (Alias' Explicit Control); off: "
                                       "degree 5, spans halved until within the tolerance")
    u_degree: IntProperty(name="U Degree", default=5, min=1, max=9)
    u_spans: IntProperty(name="U Spans", default=1, min=1, max=100)
    history: BoolProperty(name="Create History", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .fflange import _tol
        from .surfedit import COS_KEY, sworld
        from .surftools import BUILD_KEY, curve_world
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if not curves:
            self.report({'INFO'}, "Accelerated Surface: pick a curve on a surface (or a curve and its surface)")
            return {'CANCELLED'}
        opts = {"length": self.length, "normal_distance": self.normal_distance, "continuity": self.continuity,
                "form": self.form, "flip": self.flip}
        if self.explicit:
            opts["explicit"] = [self.u_degree, self.u_spans]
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
            offs = [] if self.offset_cos else None
            try:
                F, _uv, _p = accelerated_surface(sc, sworld(so), curve_world(crv), {**opts, "offset_points": offs},
                                                 _tol())
            except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                notes.append(f"{crv.name}: {e}")
                continue
            ob = create_cage("AcceleratedSurface", F, list(so.users_collection))
            rebuild_display(ob)
            if self.history:
                ob[BUILD_KEY] = json.dumps({"tool": TOOL, "curves": [crv.name], "surfaces": [so.name], **opts})
            made.append(ob)
            if offs:
                from .surfedit import _make_cos
                S = sworld(so)
                uvs = [sc.surface_closest(S, q)[:2] for q in offs]
                pts = sc.surface_eval(S, uvs)[0]
                inside = [k for k, (u, v) in enumerate(uvs) if S[2][S[0]] <= u <= S[2][-S[0] - 1]
                          and S[3][S[1]] <= v <= S[3][-S[1] - 1]]
                if len(inside) >= 4:
                    made.append(_make_cos(context, f"{so.name} accelerated offset", [pts[k] for k in inside],
                                          [uvs[k] for k in inside], so))
        if not made:
            self.report({'WARNING'}, "Accelerated Surface: " + ("; ".join(notes) or "nothing built"))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Accelerated Surface: {len(made)} surface(s)" + (f" ({'; '.join(notes)})" if notes else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_accelerated_surface,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
