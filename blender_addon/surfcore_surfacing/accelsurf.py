# SPDX-License-Identifier: GPL-3.0-or-later
"""Accelerated Surface (Alias Surfaces palette): a surface that leaves a surface tangent (G1), curvature (G2) or
G3 continuous at a Length across a curve on it, and ends above the curve at a Normal Distance (compared in Alias
2027.1, alias_check/ACCELERATED_2027.md).

Per station along the curve: p on the curve, n the surface normal there, w the direction across (n x t, Flip: the
other way; on a surface edge the side into the surface); O the point of the surface at the chordal distance Length
from p in the plane across the curve, t0 the surface's tangent at O toward p, D = (p - O) . t0. The section is a
Bezier curve of degree continuity + 1 (g + 1): CVs 0..g at O + X_k t0 with gaps in the ratio f^(-1/g) (f = Form
Factor), X_g = D, the continuity CVs lifted off the tangent line to follow the surface's curvature at O; the last
CV is p + Normal Distance x n. Along the curve the surface keeps the curve's degree and knots (Alias: degree 3,
1 span from a 1-span edge). Alias' defaults (prefs mo_accelerated_surface_*): Length 20 mm (shift 2.0 cm), Normal
Distance 5 mm (offset 0.5 cm), G2, Form Factor 5 (shape 5.0). The CVs on the tangent line stop short of the
curve where the last leg, up to p + h n, would be shorter than the ratio asks for (`reach`).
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


def section_spacing(g, f):
    """Alias' CV places along the tangent at O, as fractions of D (0 at O, 1 at the curve): gaps in the ratio
    f^(-1/g) (f = Form Factor; 1: even; then times `reach`). Recorded on a flat plate: G2 f 5 -> 0.690983 (1 - 1/(1+sqrt 5)), G3 f 2 ->
    0.412599, 0.740079, G1 -> 1."""
    f = max(float(f), 1e-6)
    if g <= 1:
        return [0.0, 1.0]
    r = f ** (-1.0 / g)
    if abs(r - 1.0) < 1e-12:
        return [k / g for k in range(g + 1)]
    return [(1.0 - r ** k) / (1.0 - r ** g) for k in range(g + 1)]


def reach(g, f, D, h):
    """How far toward the curve CV g comes, as a fraction of D (Alias 2027.1): the last leg, from CV g to the end at height h over the curve, is at
    least f^(-1/g) times the gap before it: 1 when it is with CV g on the curve, else as far as makes it equal."""
    if D <= 0.0:
        return 1.0
    fr = section_spacing(g, f)
    gap = max(float(f), 1e-6) ** (-1.0 / g) * (fr[g] - fr[g - 1]) * D
    if gap <= abs(h):
        return 1.0
    a, c = D * D - gap * gap, D * D + h * h     # a s^2 - 2 D^2 s + c = 0: the root in 0 .. 1
    return c / (D * D + np.sqrt(max(D ** 4 - a * c, 0.0)))


def accelerated_surface(sc, S, crv, opts, tol, stations=41):
    """(SurfT, contact (u, v) list, contact points O) of the Accelerated Surface along `crv` on S."""
    from .fflange import _fit_tracks
    from .pointedge import beside
    sc = beside(sc, opts, crv)
    g = {"G1": 1, "G2": 2, "G3": 3}[opts.get("continuity", "G2")]
    m = g + 1
    L = float(opts.get("length", 20.0))
    h = float(opts.get("normal_distance", 5.0))
    form = float(opts.get("form", 5.0))
    fr = section_spacing(g, form)
    short = opts.get("rule") == "ALIAS2027B"     # (histories made before 2026-12-26 always reach the curve)
    side = -1.0 if opts.get("flip") else 1.0
    if L < 0.0:
        side, L = -side, -L
    if L <= 0.0:
        raise ValueError("the Length must not be 0")
    X = S
    for e in ("U0", "U1", "V0", "V1"):          # the offset may run past the surface's edges
        try:
            X = sc.surface_extend(X, e, 4.0 * L, True)
        except ValueError:
            pass
    deg, kn = crv[0], crv[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    (u0, u1), (v0, v1) = (S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])
    loops = opts.get("loops")                   # a picked edge (trimedge.rolled): None, or its surface's trims ([]: none)
    if loops is not None:
        side = -side                            # (what is kept of the surface lies on t x n)

    def on_surface(q):
        cu, cv, _d = sc.surface_closest(X, tuple(map(float, q)))
        p, n = (np.array(a[0], dtype=np.float64) for a in sc.surface_eval(X, [(cu, cv)]))
        return p, _unit(n)

    def offset_point(p, t, w):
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
        return on_surface(q)

    def frame(x):
        d = sc.curve_eval(crv, ta + (tb - ta) * float(x), 1)
        p, n = on_surface(d[0])
        t = np.asarray(d[1], dtype=np.float64)
        t = _unit(t - n * float(t @ n))
        return np.asarray(d[0], dtype=np.float64), p, n, t

    # on a surface edge Alias runs into the surface: take the side whose O lies on S
    _c, p_m, n_m, t_m = frame(0.5)
    w_m = _unit(np.cross(n_m, t_m))
    span = max(u1 - u0, v1 - v0, 1e-12)

    def inside(o):
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, o)))
        e = 1e-6 * span
        return u0 + e < cu < u1 - e and v0 + e < cv < v1 - e and _d < 1e-6 * (1.0 + L)
    if loops is None and not inside(offset_point(p_m, t_m, w_m)[0]) and inside(offset_point(p_m, t_m, -w_m)[0]):
        side = -side

    def off_surface(x):                         # how far O lies off S (past its edge) at curve fraction x
        _c, p, n, t = frame(x)
        o, _no = offset_point(p, t, _unit(np.cross(n, t)) * side)
        if loops:
            return sc.face_closest_many(S, loops, [tuple(map(float, o))])[0][3]
        return sc.surface_closest(S, tuple(map(float, o)))[2]

    # Alias starts and ends the surface where the offset line meets the surface's edge
    lim = 1e-7 * (1.0 + L)
    xa, xb = 0.0, 1.0
    for end in (0, 1):
        x0 = float(end)
        if (opts.get("joints") or (False, False))[end]:
            continue                             # a joint of a chain: the neighbour goes on from the curve's end
        if off_surface(x0) <= lim:
            continue
        x1 = 0.5 * (x0 + 0.5)
        if off_surface(x1) > lim:
            continue                             # far off: keep the curve's end
        for _ in range(48):
            xm = 0.5 * (x0 + x1)
            if off_surface(xm) > lim:
                x0 = xm
            else:
                x1 = xm
        if end == 0:
            xa = x1
        else:
            xb = x1

    def station(s):
        _c, p, n, t = frame(xa + (xb - xa) * s)
        w = _unit(np.cross(n, t)) * side
        o, no = offset_point(p, t, w)
        if float(no @ n) < 0.0:
            no = -no
        t0 = p - o
        t0 = _unit(t0 - no * float(t0 @ no))     # the surface's tangent at O toward the curve
        D = float((p - o) @ t0)
        Xk = [D * a * (reach(g, form, D, h) if short else 1.0) for a in fr]
        # the surface's normal curvature along t0 at O (from a nearby point on it)
        eps = 0.05 * max(D, 1e-9)
        q1, _n1 = on_surface(o + eps * t0)
        dq = q1 - o
        kap = 2.0 * float(dq @ no) / max(float(dq @ dq), 1e-300)
        dk = [0.0] * (g + 1)
        if g >= 2:                               # Bezier curvature at O = kap: d2 = kap m X1^2 / (m - 1)
            dk[2] = kap * m * Xk[1] ** 2 / (m - 1)
        if g >= 3:                               # y = kap/2 x^2 to third order along the Bezier's x(t)
            dk[3] = 3.0 * dk[2] + 3.0 * kap * m * Xk[1] * (Xk[2] - 2.0 * Xk[1]) / (m - 2)
        P = [o + Xk[k] * t0 + dk[k] * no for k in range(g + 1)]
        P.append(p + h * n)
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, o)))
        return np.array(P), (cu, cv), o

    table = {}

    def rows_at(ps):
        for q in ps:
            q = round(float(q), 12)
            if q not in table:
                table[q] = station(q)

    rows_at(np.linspace(0.0, 1.0, stations))
    explicit = opts.get("explicit")             # Alias' Explicit Control: (U degree, U spans) along the curve
    if explicit:                                # uniform spans as given
        du = int(explicit[0])
        inner = [i / int(explicit[1]) for i in range(1, int(explicit[1]))]
    else:                                       # the curve's own degree and knots
        du = int(deg)
        inner = [(float(x) - ta) / (tb - ta) for x in kn[deg + 1:len(kn) - deg - 1]]
    bounds = sorted(set([0.0] + list(inner) + [1.0]))
    for b0, b1 in zip(bounds[:-1], bounds[1:]):
        rows_at(np.linspace(b0, b1, du + 4))
    ps = sorted(table)
    knots, C = _fit_tracks(np.array(ps), np.array([table[q][0] for q in ps]), inner, du)
    nu = len(inner) + 1 + du
    F = (du, m, list(knots), [0.0] * (m + 1) + [1.0] * (m + 1), nu, m + 1,
         [tuple(map(float, q)) for row in C for q in row], None)
    if opts.get("offset_points") is not None:   # the offset boundary on the surface (Length away)
        opts["offset_points"][:] = [tuple(map(float, table[q][2])) for q in ps]
    return F, [table[q][1] for q in ps], [tuple(map(float, table[q][2])) for q in ps]


def on_edge(sc, spec, S):
    """accelerated_surface along the picked edge of the history `spec` on S, and a note when the surface is trimmed away where it leaves."""
    from .fflange import OFF_PART, _tol
    from .trimedge import rolled
    crv, loops, _uv = rolled(spec["surfaces"][0], spec["edge"])
    if crv[3] is not None and not spec.get("explicit"):      # an arc's own degree 2 and knots without its weights: 1.5 mm off at R 40 (2026-12-26)
        from .curves import polynomial
        crv = polynomial(crv, 3e-5)              # (as Rail and Multi-Surface Draft take an edge)
    F, uv, P = accelerated_surface(sc, S, crv, {**spec, "loops": loops}, _tol())
    off = bool(loops) and max(r[3] for r in sc.face_closest_many(S, loops, P)) > 10.0 * _tol()
    return F, uv, P, OFF_PART if off else ""


def compute_build(sc, curves, surfs, spec):
    """sc_build ACCEL (history): the surface again from the curve (or "edge") and its surface (world tuples)."""
    from .fflange import _tol
    if "edge" in spec:
        r = on_edge(sc, spec, surfs[0])
        return r[0], r[3]
    F, _uv, _p = accelerated_surface(sc, surfs[0], curves[0], spec, _tol())
    return F, ""


def chain_members(context, curves, surfs, opts, edges=()):
    """Chain Select: {curve: (its surface, its options)} of every run of tangent curves through the picked ones (chainrun.py), and
    {(surface name, edge): ...} of the runs of the picked `edges`; these go into their surfaces by themselves.
    Each member is built as one curve; where it runs against the run or its surface's normal is turned, Flip and the Normal
    Distance's sign are turned for it, so that all surfaces leave on the run's side and end above it (the side and the normal
    most of the run's length says: chainrun.Run). Neighbours on tangent surfaces then share the section at the joint. Not
    compared with Alias. Also the joints [(curve, its end, curve, its end)], where the pieces are made to meet exactly
    (chainrun.joined)."""
    from . import sc
    from .chainrun import Run, joint_ends, picked_runs
    from .surfedit import sworld
    from .surftools import curve_world
    from .chainrun import _line, edge_runs
    out, meets = {}, []
    for run in picked_runs(context, curves, surfs, True)[0] + edge_runs(context, edges):
        on = list(dict.fromkeys(s for _c, s in run))
        R = Run(sc, [_line(["E", *c]) if isinstance(c, tuple) else curve_world(c) for c, _s in run], [sworld(s) for s in on],
                [on.index(s) for _c, s in run], names=["|".join(c) if isinstance(c, tuple) else c.name for c, _s in run])
        last = len(R.members) - 1
        for i, m in enumerate(R.members):
            c, so = run[m.idx]
            turn = not isinstance(c, tuple) and (-1.0 if m.rev else 1.0) * m.sign < 0.0
            joints = [i > 0 or R.closed, i < last or R.closed]     # (where the run goes on: no end slid to the surface's edge)
            out[c] = (so, {**opts, "flip": bool(opts.get("flip")) != turn, "normal_distance": opts["normal_distance"] * m.sign,
                           "joints": joints[::-1] if m.rev else joints})
        meets += [(run[a.idx][0], ea, run[b.idx][0], eb) for a, ea, b, eb in joint_ends(R)]
    return out, meets


class SURFCORE_OT_accelerated_surface(bpy.types.Operator):
    """Accelerated Surface (Alias): a surface leaving the surface of the picked curve or edge tangent / curvature continuous a
    Length across from it and ending a Normal Distance above it"""
    bl_idname = "surfcore.accelerated_surface"
    bl_label = "Accelerated Surface"
    bl_options = {'REGISTER', 'UNDO'}

    length: FloatProperty(name="Length", default=0.02, unit='LENGTH',
                          description="Distance across the surface from the curve to where the surface leaves it "
                                      "(Alias: 20 mm; negative: the other side)")
    normal_distance: FloatProperty(name="Normal Distance", default=0.005, unit='LENGTH',
                                   description="Height of the surface's end above the curve, along the surface "
                                               "normal (Alias: 5 mm; negative: below)")
    continuity: EnumProperty(name="Continuity", items=[("G1", "G1 Tangent", "Degree 2 across"),
                                                       ("G2", "G2 Curvature", "Degree 3 across (Alias' pref)"),
                                                       ("G3", "G3 Curvature", "Degree 4 across")], default="G2")
    form: FloatProperty(name="Form Factor", default=5.0, min=0.1, soft_max=10.0,
                        description="Spacing of the CVs from where the surface leaves toward the curve: the gaps "
                                    "shrink by Form Factor^(-1/g) (1: even; Alias: 5)")
    flip: BoolProperty(name="Flip", default=False, description="The other side of the curve")
    offset_cos: BoolProperty(name="Offset Curve on Surface", default=False,
                             description="A curve on the surface at the offset boundary, Length from the curve (Alias "
                                         "help: optional, for continuity)")
    explicit: BoolProperty(name="Explicit Control", default=False,
                           description="U degree and spans along the curve as given (Alias' Explicit Control); off: "
                                       "the curve's degree and knots (as Alias)")
    u_degree: IntProperty(name="U Degree", default=5, min=1, max=9)
    u_spans: IntProperty(name="U Spans", default=1, min=1, max=100)
    history: BoolProperty(name="Create History", default=True)
    chain_select: BoolProperty(name="Chain Select", default=False,          # (Alias' mo_accelerated_surface_chain_selection: off)
                               description="The curves tangent-continuous with a picked one come too, also on neighbouring "
                                           "surfaces: a surface along each, all to one side (Alias: off)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, remember_selection, sc
        from .curves import is_sc_curve
        from .edges import set_picked
        from .fflange import _tol
        from .surfedit import COS_KEY, sworld
        from .surftools import BUILD_KEY, curve_world
        from .trimedge import picked_with
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        edges = picked_with(context, curves)[0]
        if not curves and not edges:
            self.report({'INFO'}, "Accelerated Surface: pick a curve on a surface (or a curve and its surface), or a surface edge (Pick > Edge)")
            return {'CANCELLED'}
        opts = {"length": self.length, "normal_distance": self.normal_distance, "continuity": self.continuity,
                "form": self.form, "flip": self.flip, "rule": "ALIAS2027B", "tip": True}
        if self.explicit:
            opts["explicit"] = [self.u_degree, self.u_spans]
        made, notes = [], []
        own, meets = {}, []                     # Chain Select: a run's members, each on its surface, to the run's side
        if self.chain_select:
            own, meets = chain_members(context, curves, surfs, opts, edges)
            curves += [c for c in own if not isinstance(c, tuple) and c not in curves]
            edges += [e for e in own if isinstance(e, tuple) and e not in edges]
        built = []                              # (curve, surface, history, surface built, offset points)
        for crv in curves:
            so, opts_c = own.get(crv, (None, opts))
            if so is None and COS_KEY in crv:
                so = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", ""))
            if so is None and surfs:
                so = surfs[0]
            if so is None:
                notes.append(f"{crv.name}: not a curve on surface (pick its surface too)")
                continue
            offs = [] if self.offset_cos else None
            try:
                F, _uv, _p = accelerated_surface(sc, sworld(so), curve_world(crv), {**opts_c, "offset_points": offs},
                                                 _tol())
            except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                notes.append(f"{crv.name}: {e}")
                continue
            built.append((crv, so, {"tool": TOOL, "curves": [crv.name], "surfaces": [so.name], **opts_c}, F, offs))
        for n, e in edges:                      # surface edges, also trim edges
            so = bpy.data.objects[n]
            spec = {"tool": TOOL, "curves": [], "surfaces": [n], "edge": e, **own.get((n, e), (so, opts))[1]}
            try:
                F, _uv, offs, note = on_edge(sc, spec, sworld(so))
            except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as err:
                notes.append(f"{n}: {err}")
                continue
            notes += [f"{n}: {note}"] if note else []
            built.append(((n, e), so, spec, F, offs if self.offset_cos else None))
        at = {b[0]: i for i, b in enumerate(built)}
        pairs = [(at[a], ea, at[b], eb) for a, ea, b, eb in meets if a in at and b in at]
        if pairs:                               # the neighbours meet exactly, as their histories build them again
            from .chainrun import add_joints, called, joined
            specs = [b[2] for b in built]
            add_joints(specs, pairs)
            raw = {called(b[2]): b[3] for b in built}
            built = [(c, so, sp, joined(sc, F, called(sp), sp["joint"], lambda p: raw[called(p)]) if "joint" in sp else F, offs)
                     for (c, so, _s, F, offs), sp in zip(built, specs)]
        for crv, so, spec, F, offs in built:
            ob = create_cage("AcceleratedSurface", F, list(so.users_collection))
            rebuild_display(ob)
            if self.history:
                ob[BUILD_KEY] = json.dumps(spec)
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
        if edges:
            set_picked(context.scene, [])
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
