# SPDX-License-Identifier: GPL-3.0-or-later
"""Panel Gap (Alias Surfaces palette): a gap along a curve on a surface, with a fillet and a flange on
each side (Alias: "uses the same techniques as the Fillet-Flange tool to create surfaces either side
of a specified gap").

Alias' option defaults (tool_option_defaults.json, cm): gap 0.5 (5 mm), section G1 Tangent with
center radius 0.5 (5 mm) and form factor 0.5, sweep 90 degrees, flange (extension) 1.0 (10 mm),
degree 5 x 5, both flanges, trim. Here the gap is the distance between the two flange walls; each
fillet turns 90 degrees from the surface into its wall, so the surface is cut at gap / 2 plus the
fillet's contact distance on each side of the curve.
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty


def g1_tangent_shape(form):
    """Alias' G1 Tangent section as six Bezier CVs in the frame of the two tangent lines (corner at
    0, contacts at (1, 0) and (0, 1)); the same table as the Rust core's g1_tangent_shape."""
    f = min(max(form, 0.05), 1.0)
    xs = (0.25, 0.5, 0.75)

    def lag(y):
        tot = 0.0
        for i in range(3):
            w = y[i]
            for j in range(3):
                if j != i:
                    w *= (f - xs[j]) / (xs[i] - xs[j])
            tot += w
        return tot
    p = lag((0.5089, 0.5821, 0.6357))
    q = lag((0.2143, 0.28125, 0.3304))
    r = lag((0.12483, 0.12593, 0.12866))
    return [(1.0, 0.0), (p, 0.0), (q, r), (r, q), (0.0, p), (0.0, 1.0)]


def _bezier(P, t, d=0):
    """Point (d=0) or derivative (d=1, 2) of a Bezier curve with CVs P (n x 3) at t."""
    P = np.asarray(P, dtype=np.float64)
    n = len(P) - 1
    for _ in range(d):
        P = n * (P[1:] - P[:-1])
        n -= 1
    B = np.array([math.comb(n, i) * t ** i * (1 - t) ** (n - i) for i in range(n + 1)])
    return B @ P


def contact_distance(center_radius, shape):
    """Distance of the contacts from the corner for a 90 degree turn so that the radius of
    curvature in the middle of the section is center_radius."""
    P = np.array([(x, y, 0.0) for x, y in shape])
    d1, d2 = _bezier(P, 0.5, 1), _bezier(P, 0.5, 2)
    rho = np.linalg.norm(d1) ** 3 / max(np.linalg.norm(np.cross(d1, d2)), 1e-300)
    return center_radius / rho


def _resample(sc, S, uv, n):
    """n points of the uv polyline, evenly spaced along its 3D length: (uv, points)."""
    uv = np.asarray(uv, dtype=np.float64)
    P = np.array(sc.surface_eval(S, [tuple(map(float, p)) for p in uv])[0])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.linspace(0.0, s[-1], n)
    uvn = np.column_stack([np.interp(t, s, uv[:, 0]), np.interp(t, s, uv[:, 1])])
    return uvn, np.array(sc.surface_eval(S, [tuple(map(float, p)) for p in uvn])[0])


def _fit(sc, rows, tol, dv, sv):
    """Surface through a grid of section points (rows: stations along, each a list of points across):
    degree 5 along with the fewest spans within tol."""
    N, M = len(rows), len(rows[0])
    pts = [tuple(map(float, p)) for row in rows for p in row]
    best = None
    for su in range(1, max(1, (N - 5) // 2) + 1):
        F = sc.surface_fit_grid(pts, N, M, min(5, N - 1), dv, su, sv)
        uv = [(i / (N - 1), j / (M - 1)) for i in range(N) for j in range(M)]
        q = np.array(sc.surface_eval(F, [(F[2][0] + (F[2][-1] - F[2][0]) * a, F[3][0] + (F[3][-1] - F[3][0]) * b)
                                          for a, b in uv])[0])
        dev = float(np.max(np.linalg.norm(q - np.array(pts), axis=1)))
        best = (F, dev)
        if dev <= tol:
            break
    return best


def panel_gap(sc, S, uv, gap, center_radius, form, length, down=1.0, stations=41, center=False, flip_gap=False,
              closeout=False):
    """The two fillet + flange pairs of a panel gap along the uv polyline `uv` on surface S.
    down = +1 (Alias): the flanges go along the surface normal, -1 against it. As Alias (Center Gap
    off), one wall lies on the curve and the other `gap` to the side of n x t (flip_gap: the other
    side); center=True puts the walls gap / 2 either side. As Alias, each side runs exactly to the
    panel's edges (the centre line is extended past its ends and each side cut where its contact
    leaves the panel). closeout (Alias' Closeout Flanges): a ruled surface joining the two flanges' far
    edges is added as the fifth piece. Returns ([(name, surface)], {side: uv polyline of the cut on S},
    largest fit deviation)."""
    shape = g1_tangent_shape(form)
    dd = contact_distance(center_radius, shape)
    tol = 1e-3 * center_radius
    # the sections are built on the surface extended past its edges, so that offset points near
    # the ends are not clamped to the edge (which kinks the fillet)
    X = S
    for e in ("U0", "U1", "V0", "V1"):
        try:
            X = sc.surface_extend(X, e, 3.0 * (gap + dd))
        except ValueError:
            pass
    # the centre line by arc length, extended straight past both ends and laid onto X
    uvc, P = _resample(sc, S, uv, 201)
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    L = float(sl[-1])
    ext = 2.0 * (gap + dd)
    t0 = (P[1] - P[0]) / np.linalg.norm(P[1] - P[0])
    t1 = (P[-1] - P[-2]) / np.linalg.norm(P[-1] - P[-2])
    scale = 1e-9 * (1.0 + L)

    def centre(s):
        """Point, unit tangent and unit normal of the (extended) centre line at arc length s."""
        if s < 0.0:
            p = P[0] + t0 * s
        elif s > L:
            p = P[-1] + t1 * (s - L)
        else:
            p = np.array([np.interp(s, sl, P[:, k]) for k in range(3)])
        cu, cv, _d = sc.surface_closest(X, tuple(map(float, p)))
        q, n = (np.array(a[0]) for a in sc.surface_eval(X, [(cu, cv)]))
        h = 1e-4 * max(L, 1e-12)
        a = np.array([np.interp(min(max(s - h, 0.0), L), sl, P[:, k]) for k in range(3)])
        b = np.array([np.interp(min(max(s + h, 0.0), L), sl, P[:, k]) for k in range(3)])
        t = b - a if np.linalg.norm(b - a) > 0 else (t0 if s < 0 else t1)
        t = t - n * float(t @ n)
        return q, t / np.linalg.norm(t), n

    # signed position of each side's wall (corner) across the curve, along n x t
    if center:
        wall = {1.0: 0.5 * gap, -1.0: -0.5 * gap}
    elif flip_gap:
        wall = {1.0: 0.0, -1.0: -gap}
    else:
        wall = {1.0: gap, -1.0: 0.0}

    def station(side, s):
        """Contact q on the panel, its uv on S, whether it lies on S, fillet CVs and flange points."""
        Pc, T, Nn = centre(s)
        dvec = np.cross(Nn, T)
        dvec /= np.linalg.norm(dvec)
        off = wall[side] + side * dd             # signed offset of the contact
        for _ in range(6):                      # the wall (corner) exactly at its place
            cu, cv, _d = sc.surface_closest(X, tuple(map(float, Pc + off * dvec)))
            q, nq = (np.array(a[0]) for a in sc.surface_eval(X, [(cu, cv)]))
            w = -side * dvec
            w = w - nq * float(w @ nq)
            w /= np.linalg.norm(w)              # in the surface, toward the gap
            K = q + w * dd                      # the corner of the two tangent lines
            err = wall[side] - float((K - Pc) @ dvec)
            off += err
            if abs(err) < 1e-9 * (1.0 + gap):
                break
        u0, v0, dS = sc.surface_closest(S, tuple(map(float, q)))
        e1, e2 = -w, Nn * down                  # back to the contact on S; down the wall (parallel walls)
        cvs = np.array([K + e1 * (x * dd) + e2 * (y * dd) for x, y in shape])
        a = K + e2 * dd
        return (u0, v0), dS < 1e-6 * (1.0 + L), cvs, (a, a + e2 * length)

    def crossing(side, s_in, s_out):
        for _ in range(40):
            m = 0.5 * (s_in + s_out)
            if station(side, m)[1]:
                s_in = m
            else:
                s_out = m
        return s_in

    out, cuts, worst = [], {}, 0.0
    for side in (1.0, -1.0):
        probe = np.linspace(-ext, L + ext, 81)
        flags = [station(side, float(s))[1] for s in probe]
        inside = [k for k, f in enumerate(flags) if f]
        if not inside:
            raise ValueError("the gap does not lie on the surface")
        k0, k1 = inside[0], inside[-1]
        sa = crossing(side, float(probe[k0]), float(probe[k0 - 1])) if k0 > 0 else float(probe[0])
        sb = crossing(side, float(probe[k1]), float(probe[k1 + 1])) if k1 < len(probe) - 1 else float(probe[-1])
        fil_rows, fl_rows, cut = [], [], []
        for s in np.linspace(sa, sb, stations):
            uvq, _ok, cvs, fl = station(side, float(s))
            cut.append(uvq)
            fil_rows.append([_bezier(cvs, t) for t in np.linspace(0.0, 1.0, 11)])
            fl_rows.append(list(fl))
        F, dev1 = _fit(sc, fil_rows, tol, 5, 1)
        G, dev2 = _fit(sc, fl_rows, tol, 1, 1)
        worst = max(worst, dev1, dev2)
        tag = "A" if side > 0 else "B"
        out += [(f"fillet {tag}", F), (f"flange {tag}", G)]
        cuts[side] = cut
    del scale
    if closeout and length > 0.0:               # Alias: the far edges of the two flanges joined by a ruled surface
        from .edges import edge_curve
        out.append(("closeout", sc.surface_skin([edge_curve(out[1][1], "V1"), edge_curve(out[3][1], "V1")])))
    return out, cuts, worst


class SURFCORE_OT_panel_gap(bpy.types.Operator):
    """Panel Gap (Alias): a gap along a curve on a surface: the surface is cut on both sides of the curve, and
    each side gets a fillet (Alias' G1 Tangent section) and a flange into the gap"""
    bl_idname = "surfcore.panel_gap"
    bl_label = "Panel Gap"
    bl_options = {'REGISTER', 'UNDO'}
    gap: FloatProperty(name="Gap", default=0.005, min=1e-6, unit='LENGTH',
                       description="Distance between the two flange walls (Alias: 5 mm)")
    center_radius: FloatProperty(name="Center Radius", default=0.005, min=1e-6, unit='LENGTH',
                                 description="Radius of curvature in the middle of each fillet (Alias: 5 mm)")
    form: FloatProperty(name="Form Factor", default=0.5, min=0.05, max=1.0)
    length: FloatProperty(name="Flange Length", default=0.01, min=0.0, unit='LENGTH',
                          description="Alias: extension distance 10 mm")
    center: BoolProperty(name="Center Gap", default=False,
                         description="Walls gap / 2 either side of the curve (Alias: off: one wall on the curve)")
    flip_gap: BoolProperty(name="Gap Flip", default=False, description="The gap on the other side of the curve")
    flip: BoolProperty(name="Flip", default=False, description="Flanges against the surface normal (Alias: along it)")
    trim: BoolProperty(name="Trim", default=True, description="Cut the surface at the fillets (Alias: on)")
    flange_a: BoolProperty(name="Create Flange A", default=True,
                           description="The flange on the first side (Alias: Create flange, on)")
    flange_b: BoolProperty(name="Create Flange B", default=True,
                           description="The flange on the second side (Alias: Create flange, on)")
    closeout: BoolProperty(name="Closeout Flanges", default=False,
                           description="A ruled surface joining the bottom edges of the two flanges (Alias option, "
                                       "off; needs both flanges)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import create_cage, is_surface, rebuild_display, sc
        from .curves import is_sc_curve
        from .surfedit import COS_KEY, cos_uv, sworld, trim_with_uv
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        curves = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if len(curves) != 1:
            self.report({'INFO'}, "Panel Gap: pick one curve on a surface (and the surface)")
            return {'CANCELLED'}
        crv = curves[0]
        if not surfs and COS_KEY in crv:
            s = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", ""))
            surfs = [s] if s is not None else []
        if not surfs:
            self.report({'INFO'}, "Panel Gap: pick the surface too")
            return {'CANCELLED'}
        so = surfs[0]
        S = sworld(so)
        uv = cos_uv(crv, so)
        try:
            closeout = self.closeout and self.flange_a and self.flange_b
            pieces, cuts, worst = panel_gap(sc, S, uv, self.gap, self.center_radius, self.form, self.length,
                                            -1.0 if self.flip else 1.0, center=self.center, flip_gap=self.flip_gap,
                                            closeout=closeout)
        except (ValueError, ZeroDivisionError, FloatingPointError) as e:
            self.report({'WARNING'}, f"Panel Gap: {e}")
            return {'CANCELLED'}
        made = []
        from .surftools import BUILD_KEY
        skip = {1} if not self.flange_a else set()
        if not self.flange_b:
            skip.add(3)
        for i, (name, F) in enumerate(pieces):
            if i in skip:
                continue
            ob = create_cage(f"{so.name} {name}", F, list(so.users_collection))
            rebuild_display(ob)
            # history (Alias: Create History on): each piece follows the curve and the panel
            ob[BUILD_KEY] = json.dumps({"tool": "PANELGAP", "curves": [crv.name], "surfaces": [so.name], "piece": i,
                                        "gap": self.gap, "center_radius": self.center_radius, "form": self.form,
                                        "length": self.length, "down": -1.0 if self.flip else 1.0,
                                        "center": self.center, "flip_gap": self.flip_gap, "closeout": closeout})
            made.append(ob)
        if self.trim:
            mid = tuple(map(float, uv[len(uv) // 2]))
            other = create_cage(f"{so.name} B", S, list(so.users_collection))
            rebuild_display(other)
            if so.get("sc_trim"):
                other["sc_trim"] = so["sc_trim"]
            # history: the second half follows the panel; the first fillet's update cuts both again
            other[BUILD_KEY] = json.dumps({"tool": "COPYSURF", "curves": [], "surfaces": [so.name]})
            before = json.loads(so["sc_trim"])["loops"] if so.get("sc_trim") else None
            first = made[0]
            spec0 = json.loads(first[BUILD_KEY])
            spec0["retrim"] = {so.name: before, other.name: before}
            spec0["retrim_sides"] = {so.name: 1.0, other.name: -1.0}
            first[BUILD_KEY] = json.dumps(spec0)
            ok1 = trim_with_uv(so, cuts[1.0], mid, keep_click=False)
            ok2 = trim_with_uv(other, cuts[-1.0], mid, keep_click=False)
            made.append(other)
            if not (ok1 and ok2):
                self.report({'WARNING'}, "Panel Gap: the cut lines do not cross the surface's edges; not trimmed")
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[0]
        from . import remember_selection
        remember_selection(context.view_layer)
        nfl = 2 - len(skip)
        self.report({'INFO'}, f"Panel Gap: 2 fillets, {nfl} flange(s)" + (", closeout" if closeout else "") + f" (fit within {worst * 1000 * context.scene.unit_settings.scale_length:.3g} mm)")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_panel_gap,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
