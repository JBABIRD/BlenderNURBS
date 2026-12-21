# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile Blend (Alias Surfaces palette): a blend surface between the facing edges of two surfaces
whose cross-section follows a profile curve (Alias: "works in the same way as Freeform Blend, but
with an added curve to define the profile shape").

The profile's CVs are expressed in the frame of the chord between the two edges at the profile's
position (scaled by the chord length) and carried along the edges; at every station the second CV
(and the second-to-last) is turned into the tangent plane of its surface, its distance to the edge
kept (as Alias: alias_check/PROFILE_BLEND_2027.md, identical to 0.0001 mm), which makes the blend
tangent (G1) to both surfaces. All sections share the profile's knots, so the blend is exact across
(the profile's degree) and fitted along (degree 5 as Alias' default, the fewest spans within the
tolerance).
"""

import numpy as np

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty


def _edge_dirs(sc, S, e, ts):
    """Points, edge tangents, surface normals and outward cross directions along edge e at
    normalized parameters ts."""
    from .edges import edge_curve
    c = edge_curve(S, e)
    d, k = c[0], c[1]
    a, b = k[d], k[-d - 1]
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    mid = np.array(sc.surface_eval(S, [(0.5 * (ku[du] + ku[-du - 1]), 0.5 * (kv[dv] + kv[-dv - 1]))])[0][0])
    P, T, N, O = [], [], [], []
    for t in ts:
        p, tg = (np.array(x) for x in sc.curve_eval(c, a + (b - a) * float(t), 1)[:2])
        u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
        n = np.array(sc.surface_eval(S, [(u, v)])[1][0])
        tg = tg / np.linalg.norm(tg)
        o = np.cross(tg, n)
        if float(np.dot(o, mid - p)) > 0:
            o = -o
        P.append(p)
        T.append(tg)
        N.append(n)
        O.append(o / np.linalg.norm(o))
    return np.array(P), np.array(T), np.array(N), np.array(O)


def _frame(pa, pb, ta, tb):
    c = pb - pa
    L = float(np.linalg.norm(c))
    e1 = c / L
    t = ta + tb
    e2 = t - e1 * float(t @ e1)
    e2 /= np.linalg.norm(e2)
    return L, e1, e2, np.cross(e1, e2)


def _into_plane(p0, p1, n):
    """p1 turned about p0 into the plane through p0 with normal n, its distance to p0 kept (Alias'
    Profile Blend keeps the profile's tangent length; a plain projection shortened it, 0.16 mm off)."""
    d = p1 - p0
    L = float(np.linalg.norm(d))
    d = d - n * float(d @ n)
    m = float(np.linalg.norm(d))
    return p0 + d * (L / m) if m > 1e-12 * max(L, 1e-300) else p1


def _g2_cv(sc, S, cv, knots, deg, n_s):
    """G2 on the start of a section (CVs cv, clamped knots): the third CV moved along the surface normal n_s so the
    section's normal curvature at the start is the surface's in the section's direction (`section_curvature`, the
    plane through the normal and the section's tangent); the first two CVs (position, G1) stay."""
    p0, p1 = cv[0], cv[1]
    t = p1 - p0
    if np.linalg.norm(t) < 1e-300:
        return cv
    u, v, _d = sc.surface_closest(S, tuple(map(float, p0)))
    kvec = np.array(sc.section_curvature(S, [(u, v)], tuple(map(float, np.cross(n_s, t))))[0][1])
    kn = float(kvec @ n_s)
    k = knots
    a1 = deg / (k[deg + 1] - k[1])
    bp = a1 * (p1 - p0)                         # B'(0)
    c2 = deg * (deg - 1) / (k[deg + 1] - k[2])
    # N.B''(0) = c2 * N.(P2 - P1) / (k[p+2] - k[2])  (P1 - P0 lies in the tangent plane)
    want = float(n_s @ p1) + kn * float(bp @ bp) * (k[deg + 2] - k[2]) / c2
    cv = cv.copy()
    cv[2] = cv[2] + n_s * (want - float(n_s @ cv[2]))
    return cv


def _g3_cv(sc, S, cv, knots, deg, n_s):
    """G3 on the start of a section that is G2 there (`_g2_cv`): the fourth CV moved along the surface normal n_s so the section stays on the
    surface to the third order. The surface curve with the section's own first two derivatives in the tangent plane is followed
    (parameter steps w1, w2); its third derivative's normal part is the section's."""
    P0 = tuple(map(float, cv[0]))
    u, v, _d = sc.surface_closest(S, P0)
    D = [[np.array(x) for x in row] for row in sc.surface_derivs(S, u, v, 3)]
    J = np.stack([D[1][0], D[0][1]], axis=1)
    k = list(knots)
    c1, c2, c3 = (np.array(x) for x in sc.curve_eval((deg, k, [tuple(map(float, q)) for q in cv], None), k[deg], 3)[1:4])
    two = lambda a, b: a[0] * b[0] * D[2][0] + (a[0] * b[1] + a[1] * b[0]) * D[1][1] + a[1] * b[1] * D[0][2]      # noqa: E731
    w1 = np.linalg.lstsq(J, c1, rcond=None)[0]
    w2 = np.linalg.lstsq(J, c2 - two(w1, w1), rcond=None)[0]
    three = w1[0] ** 3 * D[3][0] + 3 * w1[0] ** 2 * w1[1] * D[2][1] + 3 * w1[0] * w1[1] ** 2 * D[1][2] + w1[1] ** 3 * D[0][3]
    want = float(n_s @ (three + 3 * two(w1, w2)))
    unit = [(1.0 if j == 3 else 0.0, 0.0, 0.0) for j in range(len(cv))]
    per = float(sc.curve_eval((deg, k, unit, None), k[deg], 3)[3][0])       # c''' per unit of the fourth CV
    cv = cv.copy()
    cv[3] = cv[3] + n_s * ((want - float(n_s @ c3)) / per)
    return cv


def profile_blend(sc, SA, ea, SB, eb, prof, cont_a="G1", cont_b="G1", tol=1e-5, stations=31, explicit=None):
    """prof: one profile curve or a list of them (same degree and number of CVs; the shape is
    interpolated between them along the edges). Returns (surface, along spans, largest CV fit
    deviation)."""
    profs = prof if isinstance(prof, list) else [prof]
    # Alias 2027 help: the degree across is raised so the surface has enough CVs: G2 on one side 4, on both 5
    # (G3 on one side 6, on both 7)
    g2 = (cont_a in ("G2", "G3")) + (cont_b in ("G2", "G3"))
    g3 = (cont_a == "G3") + (cont_b == "G3")
    need = {1: 6, 2: 7}[g3] if g3 else {0: 1, 1: 4, 2: 5}[g2]
    profs = [sc.curve_change_degree(q, need)[0] if q[0] < need else q for q in profs]
    ts = np.linspace(0.0, 1.0, stations)
    PA, TA, NA, OA = _edge_dirs(sc, SA, ea, ts)
    PB, TB, NB, OB = _edge_dirs(sc, SB, eb, ts)
    if np.linalg.norm(PA[0] - PB[0]) + np.linalg.norm(PA[-1] - PB[-1]) >             np.linalg.norm(PA[0] - PB[-1]) + np.linalg.norm(PA[-1] - PB[0]):
        PB, TB, NB, OB = PB[::-1], -TB[::-1], NB[::-1], OB[::-1]
    shapes = []                                 # (station, CVs in the chord frame)
    deg = knots = None
    for p in profs:
        d, kn, Q, w = p
        if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
            raise ValueError("rational profile curves are not supported")
        Q = np.array(Q, dtype=np.float64)
        # the profile runs from edge A to edge B
        if min(np.linalg.norm(PA - Q[-1], axis=1)) < min(np.linalg.norm(PA - Q[0], axis=1)):
            Q = Q[::-1]
            kn = [kn[0] + kn[-1] - x for x in reversed(kn)]
        if deg is None:
            deg, knots = d, list(kn)
        elif d != deg or len(Q) != len(shapes[0][1]):
            raise ValueError("the profiles need the same degree and number of CVs")
        i0 = int(np.argmin(np.linalg.norm(PA - Q[0], axis=1)))
        L0, e1, e2, e3 = _frame(PA[i0], PB[i0], TA[i0], TB[i0])
        loc = np.array([[(q - PA[i0]) @ e / L0 for e in (e1, e2, e3)] for q in Q])
        loc[0] = (0.0, 0.0, 0.0)
        loc[-1] = (1.0, 0.0, 0.0)
        shapes.append((float(ts[i0]), loc))
    shapes.sort(key=lambda x: x[0])
    st = np.array([x[0] for x in shapes])
    LOC = np.array([x[1] for x in shapes])      # profiles x CVs x 3

    # tangents of the shape along the stations (Catmull-Rom; one-sided at the outer profiles)
    n = len(st)
    D = np.zeros_like(LOC)
    for k in range(n):
        a, b = max(k - 1, 0), min(k + 1, n - 1)
        if b > a:
            D[k] = (LOC[b] - LOC[a]) / (st[b] - st[a])

    def loc_at(t):
        """The chord-frame CVs at station t: through the profiles (cubic Hermite with Catmull-Rom
        tangents, i.e. linear for two profiles) and straight on beyond the outer ones."""
        if n == 1:
            return LOC[0]
        if t <= st[0]:
            return LOC[0] + D[0] * (t - st[0])
        if t >= st[-1]:
            return LOC[-1] + D[-1] * (t - st[-1])
        k = min(int(np.searchsorted(st, t)) - 1, n - 2)
        h = st[k + 1] - st[k]
        f = (t - st[k]) / h
        h00, h10, h01, h11 = 2 * f ** 3 - 3 * f ** 2 + 1, f ** 3 - 2 * f ** 2 + f, -2 * f ** 3 + 3 * f ** 2, f ** 3 - f ** 2
        return h00 * LOC[k] + h10 * h * D[k] + h01 * LOC[k + 1] + h11 * h * D[k + 1]

    grid = []
    for i in range(stations):
        L, f1, f2, f3 = _frame(PA[i], PB[i], TA[i], TB[i])
        cv = np.array([PA[i] + L * (x * f1 + y * f2 + z * f3) for x, y, z in loc_at(float(ts[i]))])
        if cont_a != "G0" and len(cv) > 2:      # second CV turned into A's tangent plane
            cv[1] = _into_plane(cv[0], cv[1], NA[i])
        if cont_b != "G0" and len(cv) > 2:
            cv[-2] = _into_plane(cv[-1], cv[-2], NB[i])
        if cont_a in ("G2", "G3") and len(cv) > 4:
            cv = _g2_cv(sc, SA, cv, knots, deg, NA[i])
            if cont_a == "G3":
                cv = _g3_cv(sc, SA, cv, knots, deg, NA[i])
        if cont_b in ("G2", "G3") and len(cv) > 4:
            rk = [knots[0] + knots[-1] - x for x in reversed(knots)]
            cv = _g2_cv(sc, SB, cv[::-1], rk, deg, NB[i])
            if cont_b == "G3":
                cv = _g3_cv(sc, SB, cv, rk, deg, NB[i])
            cv = cv[::-1]
        grid.append(cv)
    grid = np.array(grid)                       # stations x CVs
    ncv = grid.shape[1]
    pts = [tuple(map(float, p)) for row in grid for p in row]
    best = None
    du, most = (explicit["deg_u"], explicit["max_spans"]) if explicit else (5, 100)
    for su in range(1, min(most, max(1, (stations - 5) // 2)) + 1):
        F = sc.surface_fit_grid(pts, stations, ncv, du, 1, su, ncv - 1)
        C = np.array(F[6]).reshape(F[4], F[5], 3)
        # the fitted CV columns evaluated at the stations, against the exact section CVs
        cols = []
        for j in range(ncv):
            crv = (F[0], list(F[2]), [tuple(map(float, p)) for p in C[:, j]], None)
            k0, k1 = F[2][F[0]], F[2][-F[0] - 1]
            cols.append([sc.curve_eval(crv, k0 + (k1 - k0) * float(t), 0)[0] for t in ts])
        dev = float(np.max(np.linalg.norm(np.transpose(np.array(cols), (1, 0, 2)) - grid, axis=2)))
        S = (F[0], deg, list(F[2]), list(knots), F[4], ncv, [tuple(map(float, p)) for p in C.reshape(-1, 3)], None)
        best = (S, su, dev)
        if dev <= tol:
            break
    return best


LEVELS = [("G0", "G0", "Position only: the profile as it is"), ("G1", "G1", "Tangent (Alias default)"),
          ("G2", "G2", "Curvature: the degree across is raised to 4 (5 with G2 on both sides), the third CV takes "
                       "the surface's normal curvature (Alias 2027 help; not compared in Alias)"),
          ("G3", "G3", "Rate of change of curvature: the degree across is raised to 6 (7 with G3 on both sides)")]


class SURFCORE_OT_profile_blend(bpy.types.Operator):
    """Profile Blend (Alias): a blend surface between the facing edges of two surfaces, shaped by a profile curve
    that runs from one surface to the other; tangent (G1) to both"""
    bl_idname = "surfcore.profile_blend"
    bl_label = "Profile Blend"
    bl_options = {'REGISTER', 'UNDO'}
    continuity_a: EnumProperty(name="Continuity first", items=LEVELS, default="G1")
    continuity_b: EnumProperty(name="Continuity second", items=LEVELS, default="G1")
    explicit_control: BoolProperty(name="Explicit Control", default=False, description="Set the degree along the blend (Alias: off)")
    u_degree: IntProperty(name="U Degree", default=5, min=2, max=9, description="Degree along the blend (Alias: 5)")
    max_spans: IntProperty(name="Max. Spans", default=100, min=1, max=100, description="Most spans along the blend (Alias: 100)")
    tol: FloatProperty(name="Tolerance", default=1e-5, min=1e-9, unit='LENGTH',
                       description="Fit along the edges (Alias: 0.01 mm)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        for p in ("continuity_a", "continuity_b", "explicit_control") + (("u_degree", "max_spans") if self.explicit_control else ()) + ("tol",):
            self.layout.prop(self, p)

    def execute(self, context):
        from . import is_surface, remember_selection
        from .curves import is_sc_curve
        from .surftools import _pick_order, make_or_update
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        order = {n: i for i, n in enumerate(_pick_order)}
        surfs = sorted([o for o in sel if is_surface(o)], key=lambda o: order.get(o.name, -1))
        curves = [o for o in sel if is_sc_curve(o)]
        from . import edges, trimedge
        ends = trimedge.last_two(context, surfs)
        by_edge = any(e for _n, e in ends)      # picked edges (Pick > Edge), also trim edges
        if len(ends) != 2 or not by_edge and len(surfs) != 2 or not curves:
            self.report({'INFO'}, "Profile Blend: pick two surfaces (or two edges) and one or more profile curves")
            return {'CANCELLED'}
        (a, ea), (b, eb) = ((bpy.data.objects[n], e or "AUTO") for n, e in ends)
        if by_edge:
            edges.set_picked(context.scene, [])
        try:
            ea, eb = trimedge.facing(a, b, ea, eb)
        except ValueError as e:
            self.report({'WARNING'}, f"Profile Blend: {e}")
            return {'CANCELLED'}
        spec = {"tool": "PROFILEBLEND", "curves": [c.name for c in curves], "surfaces": [a.name, b.name],
                "edge_a": ea, "edge_b": eb, "ca": self.continuity_a, "cb": self.continuity_b, "tol": self.tol}
        if self.explicit_control:
            spec["explicit"] = {"deg_u": self.u_degree, "max_spans": self.max_spans}
        try:
            ob = make_or_update(None, spec, f"profileblend {a.name}-{b.name}", list(a.users_collection))
        except (ValueError, ZeroDivisionError) as e:
            self.report({'WARNING'}, f"Profile Blend: {e}")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Profile Blend {a.name} {trimedge.label(ea)} -> {b.name} {trimedge.label(eb)}: {ob.get('sc_report', '')}")
        return {'FINISHED'}


def continuity_note(sc, a, b, S):
    """'G1 (0 deg), G1 (0 deg)': the blend's continuity to both sides (surface name, edge)."""
    from .surftools import surface_world
    from .trimedge import is_trim, level
    out = []
    scn = bpy.context.scene                     # the scene's tolerances (the core's default gap is a number of units)
    tol = (scn.surfcore_tol_position, scn.surfcore_tol_angle, scn.surfcore_tol_curv / 100.0)
    for (name, e), side in ((a, "V0"), (b, "V1")):
        try:
            lv = level(name, e, S, side) if is_trim(e) else sc.surface_continuity(surface_world(name), e, S, side, 50, *tol)
            out.append(f"{lv[0]} ({lv[2]:.3g} deg)")
        except ValueError:
            pass
    return ", ".join(out)


CLASSES = (SURFCORE_OT_profile_blend,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
