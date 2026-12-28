# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface From Mesh (Alias Surfaces palette): fit a NURBS surface to an area of a mesh.

Pick a mesh (Object Mode: all of it) or select faces of it in Edit Mode, then run the tool. Alias' creation modes
(Simple surface, Match mesh boundaries, Theoretical surface; alias_check/SURFACE_FROM_MESH_2027.md) are in
quicksrf.py: one untrimmed patch, 3 x 3 by default, with history. Trimmed Fit is Surfcore's own: parameterized by
the best-fit plane, with as few uniform spans as keep the deviation within the tolerance, trimmed to the border.
The area should not fold over when seen along its normal.
"""
import json

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty

from . import dense, fitnettool
from .fitnettool import JOINTS
from .meshselect import SurfaceStep


def _basis(k, p, ts):
    from .curveedit import basis_matrix
    return basis_matrix(k, p, ts)


def _knots(deg, spans):
    return [0.0] * (deg + 1) + [i / spans for i in range(1, spans)] + [1.0] * (deg + 1)


def region_points(ob, context, only=None):
    """(points, border loops) in world space: the selected faces in Edit Mode, else the polygons `only` or the whole mesh."""
    M = ob.matrix_world
    if ob.mode == 'EDIT':
        bm = bmesh.from_edit_mesh(ob.data)
        faces = [f for f in bm.faces if f.select]
        if not faces:
            verts = [v for v in bm.verts if v.select]
            pts = [tuple(M @ v.co) for v in verts]
            return pts, []
    else:
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        faces = list(bm.faces)
        faces = faces if only is None else [faces[i] for i in only]
    fset = set(faces)
    verts = dict.fromkeys(v for f in faces for v in f.verts)       # in the mesh's order: the same result every time
    pts = [tuple(M @ v.co) for v in verts]           # vertices only: face centres lie inside a curved mesh
    border = [e for f in faces for e in f.edges if sum(1 for lf in e.link_faces if lf in fset) == 1]
    loops = []
    left = dict.fromkeys(border)
    while left:
        e = left.popitem()[0]
        loop = [e.verts[0], e.verts[1]]
        grew = True
        while grew:
            grew = False
            for e2 in list(left):
                a, b = e2.verts
                if a == loop[-1]:
                    loop.append(b)
                elif b == loop[-1]:
                    loop.append(a)
                else:
                    continue
                del left[e2]
                grew = True
                break
        if len(loop) > 3 and loop[0] == loop[-1]:
            loops.append([tuple(M @ v.co) for v in loop[:-1]])
    if ob.mode != 'EDIT':
        bm.free()
    return pts, loops


def plane_frame(P):
    c = P.mean(axis=0)
    _u, s, vt = np.linalg.svd(P - c, full_matrices=False)
    return c, vt[0], vt[1], vt[2]


def fit_patch(P, uv, deg, su, sv, smooth, corners=None):
    """Least-squares tensor B-spline through points P at parameters uv (both in [0,1]), with a small
    second-difference penalty. `deg`: one degree or (u degree, v degree). `smooth`: the penalty's weight, or
    (u weight, v weight) for the second differences along U and along V (Combine Surfaces' U / V Smooth).
    Returns the control net (nu, nv, 3)."""
    du, dv = deg if isinstance(deg, (tuple, list)) else (deg, deg)
    ku, kv = _knots(du, su), _knots(dv, sv)
    Bu, Bv = _basis(ku, du, uv[:, 0]), _basis(kv, dv, uv[:, 1])
    nu, nv = Bu.shape[1], Bv.shape[1]
    AtA, AtP = dense.tensor_normal(Bu, Bv, P)
    D = []
    for i in range(nu):
        for j in range(nv):
            if 0 < i < nu - 1:
                r = np.zeros(nu * nv)
                r[(i - 1) * nv + j], r[i * nv + j], r[(i + 1) * nv + j] = 1, -2, 1
                D.append(r)
            if 0 < j < nv - 1:
                r = np.zeros(nu * nv)
                r[i * nv + j - 1], r[i * nv + j], r[i * nv + j + 1] = 1, -2, 1
                D.append(r)
    R = np.array(D) if D else np.zeros((1, nu * nv))
    wu, wv = smooth if isinstance(smooth, (tuple, list)) else (smooth, smooth)
    RtR = dense.gram(R)
    if wu == wv:
        lam = wu * np.trace(AtA) / max(np.trace(RtR), 1e-300)
        RR = lam * RtR
    else:                                   # rows along U (i) and along V (j) weighted apart
        isu = np.array([bool(np.flatnonzero(r).size) and (np.flatnonzero(r)[-1] - np.flatnonzero(r)[0]) == 2 * nv
                        for r in R]) if D else np.zeros(1, dtype=bool)
        Ru, Rv = R[isu], R[~isu]
        base = np.trace(AtA) / max(np.trace(RtR), 1e-300)
        RR = wu * base * dense.gram(Ru) + wv * base * dense.gram(Rv)
    M = AtA + RR + 1e-12 * np.eye(nu * nv)
    if corners is None:
        Q = dense.solve(M, AtP)
    else:                                   # the four corner CVs fixed (corners: (00, 0n, n0, nn) points)
        fix = [0, nv - 1, (nu - 1) * nv, nu * nv - 1]
        free = [i for i in range(nu * nv) if i not in fix]
        Q = np.zeros((nu * nv, 3))
        Q[fix] = np.asarray(corners, dtype=np.float64)
        rhs = AtP - M[:, fix] @ Q[fix]
        Q[free] = dense.solve(M[np.ix_(free, free)], rhs[free])
    dev = float(np.linalg.norm(dense.tensor_at(Bu, Bv, Q) - P, axis=1).max())
    return Q.reshape(nu, nv, 3), ku, kv, dev


def _area(ob, faces=None):
    """The quicksrf.Area of a mesh object in world space: the given faces, None: all of it."""
    from . import quicksrf
    me = ob.data
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    T, F = np.empty(nt * 3, dtype=np.int32), np.empty(nt, dtype=np.int32)
    me.loop_triangles.foreach_get("vertices", T)
    me.loop_triangles.foreach_get("polygon_index", F)
    T = T.reshape(-1, 3)
    if faces is not None:
        T = T[np.isin(F, np.asarray(list(faces), dtype=np.int32))]
    if not len(T):
        raise ValueError("no faces in the area")
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    M = np.array(ob.matrix_world)
    V = V.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    used, T = np.unique(T, return_inverse=True)
    T = T.reshape(-1, 3)
    if np.linalg.det(M[:3, :3]) < 0:
        T = T[:, ::-1]
    return quicksrf.Area(V[used], T, _border_loops(T))


def _border_loops(T):
    """The border loops (vertex indices, in the triangles' direction) of triangles T."""
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    n = int(E.max()) + 1
    code, back = E[:, 0].astype(np.int64) * n + E[:, 1], E[:, 1].astype(np.int64) * n + E[:, 0]
    nxt = {}
    for a, b in E[~np.isin(code, back)]:
        nxt.setdefault(int(a), []).append(int(b))
    loops = []
    while nxt:
        a = next(iter(nxt))
        lp = [a]
        while lp[-1] in nxt:
            ends = nxt[lp[-1]]
            b = ends.pop()
            if not ends:
                del nxt[lp[-1]]
            if b == a:
                break
            lp.append(b)
        if len(lp) > 2:
            loops.append(lp)
    return loops


def _runs(ids):
    """Sorted indices as [first, count, ...] (the area's faces kept with the history)."""
    ids = np.unique(np.asarray(ids, dtype=int))
    if not len(ids):
        return []
    cut = np.flatnonzero(np.diff(ids) != 1) + 1
    return [int(x) for run in np.split(ids, cut) for x in (run[0], len(run))]


def srfmesh_area(spec):
    """(the mesh object, its quicksrf.Area) of a Surface From Mesh history spec."""
    ob = bpy.data.objects.get(spec["meshes"][0])
    if ob is None:
        raise ValueError("Surface From Mesh: the mesh is missing")
    runs = spec.get("faces")
    faces = None if runs is None else np.concatenate([np.arange(a, a + n) for a, n in zip(runs[::2], runs[1::2])])
    return ob, _area(ob, faces)


def deviation_lines(mesh, surf, runs=None, samples=25, swap=False):
    """Surface From Mesh's Deviation Check as Alias 2027.1: points of the surface on lines along U (swap: along V) and
    the mesh points nearest them: (P, Q, the line of each point), None when none lies over the mesh. samples: along the
    surface's longer side, the shorter one in proportion; its own edges and places without mesh are left out."""
    from mathutils import Vector
    from .surftools import surface_world
    area = srfmesh_area({"meshes": [mesh.name], "faces": runs})[1]
    S, sc = surface_world(surf.name), _sc()
    (a, b), (c, d) = ((k[p], k[-p - 1]) for p, k in ((S[0], S[2]), (S[1], S[3])))
    at = lambda uv: np.array(sc.surface_eval(S, [(float(u), float(v)) for u, v in uv])[0], dtype=float)
    size = [float(np.linalg.norm(np.diff(at(uv), axis=0), axis=1).sum()) for uv in
            ([(a + (b - a) * t, 0.5 * (c + d)) for t in np.linspace(0, 1, 33)],
             [(0.5 * (a + b), c + (d - c) * t) for t in np.linspace(0, 1, 33)])]
    nu, nv = (max(3, int(np.ceil(samples * x / max(size) - 1e-6))) for x in size)
    us, vs = a + (b - a) * np.linspace(0, 1, nu)[1:-1], c + (d - c) * np.linspace(0, 1, nv)[1:-1]
    uv = [(u, v, i) for i, u in enumerate(us) for v in vs] if swap else [(u, v, i) for i, v in enumerate(vs) for u in us]
    P = at([x[:2] for x in uv])
    on = ~np.isnan(area.on(area.plan(P), strict=True)[:, 0])
    if not on.any():
        return None
    P = P[on]
    Q = np.array([area.bvh.find_nearest(Vector(p - area.c))[0] for p in P], dtype=float) + area.c
    return P, Q, [x[2] for x, o in zip(uv, on) if o]


def srfmesh_corners(spec, ob):
    """The corners dragged in the view (kept in the mesh's own coordinates, so they follow it), or None."""
    if not spec.get("corners"):
        return None
    M = np.array(ob.matrix_world)
    return np.array(spec["corners"], dtype=float) @ M[:3, :3].T + M[:3, 3]


def srfmesh_build(spec, _surfs=None):
    """Surface From Mesh (Alias' creation modes, quicksrf.py): (surface, note); also its history's rebuild."""
    from . import quicksrf
    ob, area = srfmesh_area(spec)
    (du, dv), mode = spec["degrees"], spec["mode"]
    if mode == "THEORETICAL":
        X = quicksrf.theoretical(area, du, dv, spec.get("turn"))
    else:
        X = quicksrf.patch(area, du, dv, mode, pts=srfmesh_corners(spec, ob))
    if spec.get("smooth"):
        X = quicksrf.smooth(X, spec["smooth"])
    S = quicksrf.surface(X, mode)
    from .units import mm_per_unit
    dev = quicksrf.deviation(_sc(), area, S) * mm_per_unit(bpy.context.scene)
    return S, f"Surface From Mesh: degree {du} x {dv}, 1 x 1 span, largest distance from the mesh {dev:.4f} mm"


class SURFCORE_OT_surface_from_mesh(SurfaceStep, bpy.types.Operator):
    """Surface From Mesh: a surface over the picked mesh, over triangles picked in the view (Area: Pick in the view) or over the
    faces selected in Edit Mode"""
    bl_idname = "surfcore.surface_from_mesh"
    bl_label = "Surface From Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    creation_mode: EnumProperty(name="Creation Mode", default="SIMPLE", items=[
        ("SIMPLE", "Simple surface", "Four corners on the area's border joined by straight edges, laid on the mesh "
                                     "(Alias' default)"),
        ("MATCH", "Match mesh boundaries", "The edges follow the area's border between the four corners"),
        ("THEORETICAL", "Theoretical surface", "Over the area's bounding rectangle, 5 % larger on every side"),
        ("TRIMMED", "Trimmed Fit (Surfcore)", "As many spans as the tolerance needs, trimmed to the area's border "
                                              "(not in Alias)")])
    u_degree: IntProperty(name="U Degree", default=3, min=1, max=9, description="Alias' default 3")
    v_degree: IntProperty(name="V Degree", default=3, min=1, max=9, description="Alias' default 3")
    smooth: BoolProperty(name="Smooth", default=False, description="Calms the CVs; the corners stay (Alias: off)")
    smooth_factor: FloatProperty(name="Smooth Factor", default=0.2, min=0.0, max=1.0, description="Alias' default 0.2")
    deviation_check: BoolProperty(name="Deviation Check", default=False,
                                  description="Combs between the surface and the mesh, the largest and the smallest "
                                              "distance (Alias: off)")
    deviation_scale: FloatProperty(name="Deviation Scale", default=1.0, min=0.0, max=100.0,
                                   description="The scale of the combs (Alias: 1)")
    deviation_samples: IntProperty(name="Deviation Samples", default=25, min=3, max=200,
                                   description="Samples along the surface's longer side, the other one in proportion "
                                               "(Alias: 25)")
    invert_uv: BoolProperty(name="Invert U/V", default=False, description="The combs along V (Alias: off, along U)")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The surface is built again when the mesh changes (Alias: on)")
    area_mode: EnumProperty(name="Area", default="PICK", options={'SKIP_SAVE'}, items=[
        ("PICK", "Pick in the view", "Triangles picked in the view by Normal Angle, Curvature, Brush or Lasso, then Build (Alias)"),
        ("WHOLE", "Whole mesh", "The picked mesh, or the faces selected in Edit Mode")])
    auto_update: BoolProperty(name="Auto Update", default=False,
                              description="Pick in the view: the surface is built at the first pick (Alias: off)")
    target: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    region_data: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})    # the picked triangles (meshselect.py)
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=1e-9, unit='LENGTH', precision=5,
                             description="Trimmed Fit: largest distance of the mesh points from the surface (0.1 mm)")
    max_spans: IntProperty(name="Maximum Spans", default=16, min=1, max=64)
    smoothing: FloatProperty(name="Smoothing", default=1e-4, min=0.0, max=1.0, precision=5,
                             description="Trimmed Fit: keeps the surface calm where there are no points")
    trim: BoolProperty(name="Trim to the border", default=True)
    META_KEEP = ("turn", "tilt_u", "tilt_v")
    turn: FloatProperty(name="Turn", default=0.0, min=-180.0, max=180.0, options={'SKIP_SAVE'},
                        description="Theoretical surface: the plane turned about its normal (degrees; the handles in the "
                                    "view)")
    tilt_u: FloatProperty(name="Tilt U", default=0.0, min=-89.0, max=89.0, options={'SKIP_SAVE'},
                          description="Theoretical surface: the plane's U side lifted (degrees; Surfcore's own)")
    tilt_v: FloatProperty(name="Tilt V", default=0.0, min=-180.0, max=180.0, options={'SKIP_SAVE'},
                          description="Theoretical surface: the plane's V side lifted (degrees; Surfcore's own)")
    corners: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # dragged in the view (meshman.py)

    @classmethod
    def poll(cls, context):
        ops = context.window_manager.operators       # the options window's redo asks while its surface is active
        return cls._mesh(context.active_object) or (len(ops) > 0 and ops[-1].bl_idname == "SURFCORE_OT_surface_from_mesh") \
            or context.mode == 'OBJECT'             # (the mesh can be picked in the tool)

    @staticmethod
    def _mesh(ob):
        return ob is not None and ob.type == 'MESH' and not ob.get("sc_display") and "sc_surface" not in ob \
            and "sc_curve" not in ob

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "area_mode")
        if self.area_mode == "PICK":
            lay.prop(self, "auto_update")
        lay.prop(self, "creation_mode")
        lay.prop(self, "u_degree")
        lay.prop(self, "v_degree")
        if self.creation_mode == "TRIMMED":
            for p in ("tolerance", "max_spans", "smoothing", "trim"):
                lay.prop(self, p)
            return
        if self.creation_mode == "THEORETICAL":
            for p in ("turn", "tilt_u", "tilt_v"):
                lay.prop(self, p)
        lay.prop(self, "smooth")
        row = lay.row()
        row.enabled = self.smooth
        row.prop(self, "smooth_factor")
        lay.prop(self, "deviation_check")
        if self.deviation_check:
            for p in ("deviation_scale", "deviation_samples", "invert_uv"):
                lay.prop(self, p)
        lay.prop(self, "create_history")

    def execute(self, context):
        self.whole_for_scripts()
        if self.pick_first(context):
            return {'FINISHED'}
        area = self.picked_area(context)
        if area is not None:
            context.view_layer.objects.active = area[0]
        if not self._mesh(context.active_object):
            self.report({'WARNING'}, "Surface From Mesh: pick a mesh first")
            return {'CANCELLED'}
        if self.creation_mode == "TRIMMED":
            return self._trimmed(context, area[1] if area is not None else None)
        from .surftools import BUILD_KEY, make_or_update
        ob = context.active_object
        faces = area[1] if area is not None else None
        if ob.mode == 'EDIT':
            bm = bmesh.from_edit_mesh(ob.data)
            faces = [f.index for f in bm.faces if f.select]
            if not faces:
                self.report({'WARNING'}, "Surface From Mesh: select the faces of the area")
                return {'CANCELLED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        spec = {"tool": "SRFMESH", "curves": [], "surfaces": [], "meshes": [ob.name],
                "faces": None if faces is None else _runs(faces), "mode": self.creation_mode,
                "degrees": [self.u_degree, self.v_degree], "smooth": self.smooth_factor if self.smooth else 0.0}
        if self.creation_mode == "THEORETICAL":
            if self.turn or self.tilt_u or self.tilt_v:
                spec["turn"] = [self.turn, self.tilt_u, self.tilt_v]
        elif self.corners:
            spec["corners"] = json.loads(self.corners)
        try:
            try:
                surf = make_or_update(None, spec, "srf_from_mesh", list(ob.users_collection))
            except ValueError:
                if "corners" not in spec:
                    raise
                del spec["corners"]                      # they do not fit the mode chosen now: the tool's own ones
                self.corners = ""
                surf = make_or_update(None, spec, "srf_from_mesh", list(ob.users_collection))
        except ValueError as e:
            self.report({'WARNING'}, f"Surface From Mesh: {str(e).removeprefix('Surface From Mesh: ')}")
            return {'CANCELLED'}
        from . import REPORT_KEY
        note = surf[REPORT_KEY]
        if not self.create_history:
            del surf[BUILD_KEY]
        self._pick(context, surf)
        if self.deviation_check:
            from .diagnose import make_deviation
            live = {"tool": "QS", "inputs": [ob.name, surf.name], "faces": spec["faces"],
                    "opts": {"min": True, "max": True, "mean": False, "comb": True, "samples": self.deviation_samples,
                             "swap": self.invert_uv, "comb_scale": self.deviation_scale}}
            make_deviation(context, f"{surf.name}_deviation", live)
            self._pick(context, surf)
        from . import meshman                    # Alias: the corners / the plane's arrows and arc
        meshman.made(self, surf)
        self.report({'INFO'}, note)
        return {'FINISHED'}

    def _pick(self, context, surf):
        from . import remember_selection
        for o in context.selected_objects:
            o.select_set(False)
        surf.select_set(True)
        context.view_layer.objects.active = surf
        remember_selection(context.view_layer)

    def _trimmed(self, context, only=None):
        """Surfcore's own fit (before v0.417.0 the whole tool): more spans until the tolerance holds, trimmed."""
        from . import create_cage, rebuild_display
        from .importing import TRIM_KEY
        ob, deg = context.active_object, (self.u_degree, self.v_degree)
        pts, loops = region_points(ob, context, only)
        if len(pts) < 16:
            self.report({'WARNING'}, "Surface From Mesh: too few points (select more faces)")
            return {'CANCELLED'}
        P = np.array(pts, dtype=np.float64)
        c, e1, e2, n = plane_frame(P)
        xy = np.stack([(P - c) @ e1, (P - c) @ e2], axis=1)
        lo, hi = xy.min(axis=0), xy.max(axis=0)
        span = np.maximum(hi - lo, 1e-12)
        uv = (xy - lo) / span
        aspect = span[0] / span[1]
        su = sv = 1
        if aspect > 1:
            su = max(1, int(round(aspect)))
        else:
            sv = max(1, int(round(1 / aspect)))
        # no more spans than the points can carry: about 3 points per span in each direction
        cap = max(1, min(self.max_spans, int(np.sqrt(len(P)) / 3)))
        while True:
            Q, ku, kv, dev = fit_patch(P, uv, deg, min(su, cap), min(sv, cap), self.smoothing)
            if dev <= self.tolerance or (su >= cap and sv >= cap):
                break
            su, sv = min(su * 2, cap), min(sv * 2, cap)
        nu, nv = Q.shape[0], Q.shape[1]
        S = (deg[0], deg[1], ku, kv, nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        surf = create_cage(ob.name + " surface", S, list(ob.users_collection))
        if self.trim and loops:
            tl = []
            for lp in loops:
                L = np.array(lp)
                q = np.stack([((L - c) @ e1 - lo[0]) / span[0], ((L - c) @ e2 - lo[1]) / span[1]], axis=1)
                tl.append([list(map(float, x)) for x in np.clip(q, 0.0, 1.0)])
            area = lambda l: abs(sum(l[k][0] * l[k - 1][1] - l[k - 1][0] * l[k][1] for k in range(len(l)))) / 2
            tl.sort(key=area, reverse=True)
            surf[TRIM_KEY] = json.dumps({"loops": tl})
        rebuild_display(surf)
        self._pick(context, surf)
        from .units import mm_per_unit
        self.report({'WARNING'} if dev > self.tolerance else {'INFO'},
                    f"Surface From Mesh: degree {deg[0]} x {deg[1]}, {nu - deg[0]} x {nv - deg[1]} spans, "
                    f"deviation {dev * mm_per_unit(context.scene):.4f} mm from {len(pts)} points"
                    + (", trimmed" if self.trim and loops else ""))
        return {'FINISHED'}


def register():
    from . import history, metadata
    from .prompts import _options_box
    from .units import real_lengths                  # length options in real units (metres declared)
    bpy.utils.register_class(_options_box(real_lengths(history.wrap(metadata.wrap(SURFCORE_OT_surface_from_mesh)))))   # Create Metadata
    from . import meshman
    meshman.register()


def unregister():
    from . import meshman
    meshman.unregister()
    bpy.utils.unregister_class(SURFCORE_OT_surface_from_mesh)


# --------------------------------------------------------------------------- Combine Surfaces

def _sc():
    from . import sc
    return sc


def _ends(c):
    sc = _sc()
    d, k = c[0], c[1]
    return (np.array(sc.curve_eval(c, float(k[d]), 0)[0]),
            np.array(sc.curve_eval(c, float(k[len(k) - d - 1]), 0)[0]))


def _mid(c):
    sc = _sc()
    d, k = c[0], c[1]
    return np.array(sc.curve_eval(c, 0.5 * (float(k[d]) + float(k[len(k) - d - 1])), 0)[0])


def _tangent(c, at_end):
    sc = _sc()
    d, k = c[0], c[1]
    u = float(k[len(k) - d - 1]) if at_end else float(k[d])
    t = np.array(sc.curve_eval(c, u, 1)[1])
    return t / (np.linalg.norm(t) or 1.0)


def outer_sides(surfs, tol, corner_deg=25.0):
    """The four sides (curves) of the outer border of surfaces that meet edge to edge."""
    from .edges import EDGES, edge_curve
    edges = []
    for S in surfs:
        for e in EDGES:
            c = edge_curve(S, e)
            a, b = _ends(c)
            if np.linalg.norm(b - a) > tol:          # skip collapsed edges
                edges.append(c)
    border = []
    for i, c in enumerate(edges):
        a, b = _ends(c)
        m = _mid(c)
        shared = False
        for j, d in enumerate(edges):
            if i == j:
                continue
            a2, b2 = _ends(d)
            same_ends = ((np.linalg.norm(a - a2) < tol and np.linalg.norm(b - b2) < tol)
                         or (np.linalg.norm(a - b2) < tol and np.linalg.norm(b - a2) < tol))
            if same_ends and np.linalg.norm(m - _mid(d)) < tol:
                shared = True
                break
        if not shared:
            border.append(c)
    return _four_sides(border, tol, corner_deg)


def _four_sides(border, tol, corner_deg=25.0):
    """The border's edges put one behind the other, as four sides."""
    from .curves import reverse_curve
    if not border:
        raise ValueError("the surfaces have no outer border (closed?)")
    chain = [border.pop(0)]
    while border:
        end = _ends(chain[-1])[1]
        for i, c in enumerate(border):
            a, b = _ends(c)
            if np.linalg.norm(a - end) < tol:
                chain.append(border.pop(i))
                break
            if np.linalg.norm(b - end) < tol:
                chain.append(reverse_curve(border.pop(i)))
                break
        else:
            raise ValueError("the outer border is not one closed loop (do the surfaces meet edge to edge?)")
    if np.linalg.norm(_ends(chain[-1])[1] - _ends(chain[0])[0]) > tol:
        raise ValueError("the outer border does not close")
    n = len(chain)
    turn = [float(np.degrees(np.arccos(np.clip(np.dot(_tangent(chain[i - 1], True), _tangent(chain[i], False)), -1, 1))))
            for i in range(n)]
    idx = [i for i in range(n) if turn[i] > corner_deg]
    if len(idx) != 4:
        raise ValueError(f"the outer border has {len(idx)} corners; Combine Surfaces needs exactly four sides")
    sc = _sc()
    sides = []
    for s in range(4):
        i0, i1 = idx[s], idx[(s + 1) % 4]
        parts = [chain[(i0 + t) % n] for t in range((i1 - i0) % n)]
        crv = parts[0]
        for p in parts[1:]:
            crv, _g = sc.curve_join(crv, p)
        sides.append(crv)
    return sides


# the eight symmetries of the unit square: (s, t) -> (x, y)
_SYMS = [lambda s, t: (s, t), lambda s, t: (1 - s, t), lambda s, t: (s, 1 - t), lambda s, t: (1 - s, 1 - t),
         lambda s, t: (t, s), lambda s, t: (1 - t, s), lambda s, t: (t, 1 - s), lambda s, t: (1 - t, 1 - s)]


def _corners3d(S):
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    P = sc.surface_eval(S, [(u0, v0), (u1, v0), (u0, v1), (u1, v1)])[0]
    return {(0, 0): np.array(P[0]), (1, 0): np.array(P[1]), (0, 1): np.array(P[2]), (1, 1): np.array(P[3])}


def grid_layout(surfs, tol):
    """Cells and orientations of surfaces that meet edge to edge in a rectangular grid, or None.
    Returns [(col, row, sym)] per surface and the grid size (ncols, nrows)."""
    C = [_corners3d(S) for S in surfs]
    n = len(surfs)
    place = {0: (0, 0, 0)}
    todo = [0]
    while todo:
        i = todo.pop()
        ci, ri, si = place[i]
        # global integer corner coordinates of piece i
        gi = {}
        for st_, p in C[i].items():
            x, y = _SYMS[si](*st_)
            gi[(ci + x, ri + y)] = p
        for j in range(n):
            if j in place:
                continue
            for sj in range(8):
                for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    cj, rj = ci + dc, ri + dr
                    shared = 0
                    ok = True
                    for st_, p in C[j].items():
                        x, y = _SYMS[sj](*st_)
                        g = (cj + x, rj + y)
                        if g in gi:
                            if np.linalg.norm(gi[g] - p) < tol:
                                shared += 1
                            else:
                                ok = False
                    if ok and shared == 2:
                        place[j] = (cj, rj, sj)
                        todo.append(j)
                        break
                if j in place:
                    break
    if len(place) != n:
        return None
    cs = [place[i][0] for i in range(n)]
    rs = [place[i][1] for i in range(n)]
    c0, r0 = min(cs), min(rs)
    ncols, nrows = max(cs) - c0 + 1, max(rs) - r0 + 1
    cells = {(place[i][0] - c0, place[i][1] - r0) for i in range(n)}
    if len(cells) != n or ncols * nrows != n:
        return None                                  # not a full rectangle of cells
    return [(place[i][0] - c0, place[i][1] - r0, place[i][2]) for i in range(n)], (ncols, nrows)


def _grid_params(surfs, layout, size, per_span):
    """Sample points of every surface with their global (u, v) from the grid layout (chord-length cell sizes)."""
    sc = _sc()
    ncols, nrows = size
    widths = np.zeros(ncols)
    heights = np.zeros(nrows)
    cw = np.zeros(ncols)
    ch = np.zeros(nrows)
    for S, (c, r, sym) in zip(surfs, layout):
        K = _corners3d(S)
        g = {}
        for st_, p in K.items():
            g[_SYMS[sym](*st_)] = p
        widths[c] += 0.5 * (np.linalg.norm(g[(1, 0)] - g[(0, 0)]) + np.linalg.norm(g[(1, 1)] - g[(0, 1)]))
        heights[r] += 0.5 * (np.linalg.norm(g[(0, 1)] - g[(0, 0)]) + np.linalg.norm(g[(1, 1)] - g[(1, 0)]))
        cw[c] += 1
        ch[r] += 1
    widths, heights = widths / np.maximum(cw, 1), heights / np.maximum(ch, 1)
    X = np.concatenate([[0.0], np.cumsum(widths)]) / widths.sum()
    Y = np.concatenate([[0.0], np.cumsum(heights)]) / heights.sum()
    P, UV = [], []
    for S, (c, r, sym) in zip(surfs, layout):
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
        m = max(len(set(ku)) - 1, len(set(kv)) - 1, 1) * per_span + 1
        ss, ts = np.linspace(0, 1, m), np.linspace(0, 1, m)
        pts = sc.surface_eval(S, [(u0 + s * (u1 - u0), v0 + t * (v1 - v0)) for s in ss for t in ts])[0]
        k = 0
        for s in ss:
            for t in ts:
                x, y = _SYMS[sym](s, t)
                UV.append((X[c] + x * (X[c + 1] - X[c]), Y[r] + y * (Y[r + 1] - Y[r])))
                P.append(pts[k])
                k += 1
    return np.array(P, dtype=np.float64), np.array(UV, dtype=np.float64)


def guide_params(sc, S, uv, edge):
    """Alias' CV Guide Edge: the fit parameters across the guide edge's direction remapped so that on the guide edge
    they follow its arc length (the CV columns then spread as along that edge: straighter hulls). edge: "V0" (Edge 1),
    "U1" (Edge 2), "V1" (Edge 3), "U0" (Edge 4)."""
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    along_u = edge in ("V0", "V1")              # Edges 1 and 3 run along u, 2 and 4 along v
    a, b = (ku[du], ku[-du - 1]) if along_u else (kv[dv], kv[-dv - 1])
    fixed = (kv[dv] if edge == "V0" else kv[-dv - 1]) if along_u else (ku[du] if edge == "U0" else ku[-du - 1])
    ts = np.linspace(a, b, 801)
    P = np.array(sc.surface_eval(S, [(t, fixed) if along_u else (fixed, t) for t in ts])[0])
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    if sl[-1] <= 1e-300:
        return uv
    f = sl / sl[-1]
    out = np.array(uv, dtype=np.float64).copy()
    k = 0 if along_u else 1
    out[:, k] = np.interp(a + (b - a) * out[:, k], ts, f)
    return out


def combine_surfaces(surfs, tol, deg=3, max_spans=24, per_span=12, smoothing=1e-6, explicit=None, gap=None,
                     guide=None, hold=False):
    """One surface for several surfaces with a four-sided outer border. Returns (SurfT, (su, sv), deviation).
    explicit = (u degree, v degree, u spans, v spans): Alias' Explicit Control (one fit with these); None: degree
    `deg`, the fewest spans within `tol`. guide: Alias' CV Guide Edge ("V0" / "U1" / "V1" / "U0", None: none)."""
    S, spans, dev = _combine_fit(surfs, tol, deg, max_spans, per_span, smoothing, explicit, gap, hold)
    if guide is None:
        return S, spans, dev
    if "P" not in _combine_last:
        raise ValueError("CV Guide Edge needs surfaces that meet corner to corner, and Keep Outer Edges off: set it to None")
    P, uv, corners = _combine_last["P"], _combine_last["uv"], _combine_last["corners"]
    dd = (S[0], S[1])
    uv2 = guide_params(_sc(), S, uv, guide)
    Q, ku, kv, dev = fit_patch(P, uv2, dd, spans[0], spans[1], smoothing, corners)
    return (dd[0], dd[1], ku, kv, Q.shape[0], Q.shape[1], [tuple(map(float, x)) for x in Q.reshape(-1, 3)], None), \
        spans, dev


_combine_last = {}


def _combine_fit(surfs, tol, deg=3, max_spans=24, per_span=12, smoothing=1e-6, explicit=None, gap=None, hold=False):
    sc = _sc()
    if explicit is not None:
        deg = (int(explicit[0]), int(explicit[1]))
        max_spans = max(int(explicit[2]), int(explicit[3]))
    dd = deg if isinstance(deg, tuple) else (deg, deg)

    def done(su, sv, at_cap):
        return explicit is not None or at_cap         # explicit: one fit
    gap = max(tol * 10, 1e-6) if gap is None else max(float(gap), 1e-9)   # Alias' Maximum Gap G0
    lay = None if hold else grid_layout(surfs, gap)
    if lay is not None:                       # pieces in a grid: their own parameters, mapped into their cells
        layout, (ncols, nrows) = lay
        P, uv = _grid_params(surfs, layout, (ncols, nrows), per_span)
        q = max(tol, 1e-12)
        _u, keep = np.unique(np.round(P / q) * q, axis=0, return_index=True)
        P, uv = P[keep], uv[keep]
        cap = max(1, min(max_spans, int(np.sqrt(len(P)) / 3)))
        su, sv = (int(explicit[2]), int(explicit[3])) if explicit is not None else (1, 1)
        corners = None
        if explicit is not None:                     # Alias keeps the outer corners exactly
            corners = [P[int(np.argmin(np.linalg.norm(uv - np.array(c), axis=1)))]
                       for c in ((0, 0), (0, 1), (1, 0), (1, 1))]
        while True:
            Q, ku, kv, dev = fit_patch(P, uv, dd, su, sv, smoothing, corners)
            S = (dd[0], dd[1], ku, kv, Q.shape[0], Q.shape[1], [tuple(map(float, x)) for x in Q.reshape(-1, 3)], None)
            if dev <= tol or done(su, sv, su >= cap and sv >= cap):
                _combine_last.pop("rim", None)
                _combine_last.update(P=P, uv=uv, corners=corners)
                return S, (su, sv), dev
            su, sv = min(su * 2, cap), min(sv * 2, cap)
    try:
        sides, run = outer_sides(surfs, gap), hold
    except ValueError:                          # a long edge beside several short ones (surfaces of a converted cage)
        from .combinerun import border
        sides, run = _four_sides(border(surfs, gap), gap), True
    if run:
        from .combinerun import combine_run
        S, spans, dev, rim = combine_run(surfs, sides, tol, dd, None if explicit is None else (int(explicit[2]), int(explicit[3])),
                                         smoothing if isinstance(smoothing, tuple) else (smoothing, smoothing), max_spans)
        _combine_last.clear()
        _combine_last["rim"] = rim
        return S, spans, dev
    base, _gap = sc.surface_square(sides, 3)
    bdu, bdv, bku, bkv = base[0], base[1], base[2], base[3]
    bu0, bu1, bv0, bv1 = bku[bdu], bku[-bdu - 1], bkv[bdv], bkv[-bdv - 1]
    pts = []
    for S in surfs:
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        nu_ = max(len(set(ku)) - 1, 1) * per_span + 1
        nv_ = max(len(set(kv)) - 1, 1) * per_span + 1
        uv = [(u, v) for u in np.linspace(ku[du], ku[-du - 1], nu_) for v in np.linspace(kv[dv], kv[-dv - 1], nv_)]
        pts += [tuple(p) for p in sc.surface_eval(S, uv)[0]]
    P = np.array(pts, dtype=np.float64)
    q = max(tol, 1e-12)
    P = np.unique(np.round(P / q) * q, axis=0)            # points on shared edges once
    params = dense.closest(base, P)[:, :2]
    uv = np.stack([(params[:, 0] - bu0) / (bu1 - bu0), (params[:, 1] - bv0) / (bv1 - bv0)], axis=1)
    su = max(1, max(len(set(sides[0][1])), len(set(sides[2][1]))) - 1)
    sv = max(1, max(len(set(sides[1][1])), len(set(sides[3][1]))) - 1)
    cap = max(1, min(max_spans, int(np.sqrt(len(P)) / 3)))
    su, sv = min(su, cap), min(sv, cap)
    if explicit is not None:
        su, sv = int(explicit[2]), int(explicit[3])
    while True:
        Q, ku, kv, dev = fit_patch(P, uv, dd, su, sv, smoothing)
        S = (dd[0], dd[1], ku, kv, Q.shape[0], Q.shape[1], [tuple(map(float, x)) for x in Q.reshape(-1, 3)], None)
        params = dense.closest(S, P)[:, :2]     # parameter correction
        uv = np.clip(params, 0.0, 1.0)
        Q, ku, kv, dev = fit_patch(P, uv, dd, su, sv, smoothing)
        S = (dd[0], dd[1], ku, kv, Q.shape[0], Q.shape[1], [tuple(map(float, x)) for x in Q.reshape(-1, 3)], None)
        if dev <= tol or done(su, sv, su >= cap and sv >= cap):
            _combine_last.pop("rim", None)
            _combine_last.update(P=P, uv=uv, corners=None)
            return S, (su, sv), dev
        su, sv = min(su * 2, cap), min(sv * 2, cap)


def smooth_weight(x):
    """Combine Surfaces' U / V Smooth (0 most accurate .. 1 smoothest) as the fit's fairness weight: 1e-6 (the plain
    fit's) at 0, rising tenfold per sixth up to 1 at 1 (Surfcore's scale; Alias' is not documented)."""
    return 1e-6 * 10.0 ** (6.0 * float(x))


COMBINE_RULE = "ALIAS2027"      # in the options kept by the history: Alias' fit, Extend as parts of the range
COMBINE_EDGES = (("V0", "ext_1"), ("U1", "ext_2"), ("V1", "ext_3"), ("U0", "ext_4"))   # Alias' Edge 1 .. 4


def extend_edge(sc, S, edge, d):
    """Alias' Extend on one edge: d > 0 continues the surface past the edge by d; d < 0 cuts it back by |d|,
    measured along the middle isoparm across that edge."""
    if abs(d) < 1e-15:
        return S
    if d > 0.0:
        return sc.surface_extend(S, edge, d)
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    across_u = edge in ("U0", "U1")
    a, b = (ku[du], ku[-du - 1]) if across_u else (kv[dv], kv[-dv - 1])
    m = 0.5 * ((kv[dv] + kv[-dv - 1]) if across_u else (ku[du] + ku[-du - 1]))
    ts = np.linspace(a, b, 401)
    P = np.array(sc.surface_eval(S, [(t, m) if across_u else (m, t) for t in ts])[0])
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    L = float(sl[-1])
    if -d >= L:
        raise ValueError("an extension cuts the whole surface away")
    at = -d if edge in ("U0", "V0") else L + d
    t = (float(np.interp(at, sl, ts)) - a) / (b - a)     # surface_split takes the normalized parameter
    lo, hi = sc.surface_split(S, "U" if across_u else "V", t)
    return hi if edge in ("U0", "V0") else lo


class SURFCORE_OT_combine_surfaces(bpy.types.Operator):
    """Combine Surfaces (Alias): one surface for several surfaces that meet edge to edge and whose outer border
    has exactly four sides (for example the faces of a subdivision cage)"""
    bl_idname = "surfcore.combine_surfaces"
    bl_label = "Combine Surfaces"
    bl_options = {'REGISTER', 'UNDO'}
    spans_mode: EnumProperty(name="Spans", default="EXPLICIT", items=[
        ("EXPLICIT", "Explicit Control", "The degrees and spans below (Alias' Explicit Control Options)"),
        ("TOLERANCE", "Within tolerance", "Degree below, the fewest spans within the Tolerance (Surfcore)")])
    u_degree: IntProperty(name="U Degree", default=3, min=2, max=9)
    v_degree: IntProperty(name="V Degree", default=3, min=2, max=9)
    u_spans: IntProperty(name="U Spans", default=3, min=1, max=100)
    v_spans: IntProperty(name="V Spans", default=3, min=1, max=100)
    degree: IntProperty(name="Degree", default=3, min=2, max=7)
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=1e-9, unit='LENGTH', precision=5,
                             description="Largest distance from the input surfaces (0.1 mm)")
    keep_originals: BoolProperty(name="Keep Originals", default=True)
    META_KEEP = ("ext_1", "ext_2", "ext_3", "ext_4")     # 0 at every start, kept in the metadata
    ext_1: FloatProperty(name="Extend U Edge 1", default=0.0, min=-0.25, max=3.0, options={'SKIP_SAVE'},
                         description="Edge 1 (v = 0): positive outward, negative inward, as a part of the surface's "
                                     "parameter range (0.1 = a tenth); -0.25 .. 3 as Alias")
    ext_3: FloatProperty(name="Edge 3", default=0.0, min=-0.25, max=3.0, options={'SKIP_SAVE'},
                         description="Edge 3 (v = 1)")
    lock_u: BoolProperty(name="Lock U", default=False, description="Edge 3 extended by Edge 1's value")
    ext_2: FloatProperty(name="Extend V Edge 2", default=0.0, min=-0.25, max=3.0, options={'SKIP_SAVE'},
                         description="Edge 2 (u = 1): positive outward, negative inward, as a part of the surface's "
                                     "parameter range (0.1 = a tenth); -0.25 .. 3 as Alias")
    ext_4: FloatProperty(name="Edge 4", default=0.0, min=-0.25, max=3.0, options={'SKIP_SAVE'},
                         description="Edge 4 (u = 0)")
    lock_v: BoolProperty(name="Lock V", default=False, description="Edge 4 extended by Edge 2's value")
    u_smooth: FloatProperty(name="U Smooth", default=0.0, min=0.0, max=1.0,
                            description="0 most accurate .. 1 smoothest (Alias' default 0); ignored with Auto Smooth U")
    v_smooth: FloatProperty(name="V Smooth", default=0.0, min=0.0, max=1.0,
                            description="0 most accurate .. 1 smoothest (Alias' default 0); ignored with Auto Smooth V")
    auto_u: BoolProperty(name="Auto Smooth U", default=False,
                         description="The smoothest U Smooth within Max Smoothing Deviation (Alias option)")
    auto_v: BoolProperty(name="Auto Smooth V", default=False,
                         description="The smoothest V Smooth within Max Smoothing Deviation (Alias option)")
    use_construction: BoolProperty(name="Use Construction Options", default=True,
                                   description="Edges join within ten times the Tolerance; off: within Maximum Gap "
                                               "G0 (Alias option)")
    max_gap: FloatProperty(name="Maximum Gap G0", default=0.0001, min=1e-9, unit='LENGTH', precision=5,
                           description="The largest gap between input edges that still join (Surfcore's default "
                                       "0.1 mm; Alias does not state its default). Raise it when surfaces do not "
                                       "combine")
    whole_area: BoolProperty(name="Whole Area", default=False,
                             description="Surfaces of a converted cage: every surface of the picked ones' area counts (all that one "
                                         "Surface From Subdiv or Settle Area made), not only the picked ones")
    hold_edges: BoolProperty(name="Keep Outer Edges", default=False,
                             description="The four sides are fitted first and the surface keeps the originals' tangent planes along them, "
                                         "so that it still meets its neighbours (always so when a long edge lies beside several short ones)")
    guide_edge: EnumProperty(name="CV Guide Edge", default="NONE", items=[
        ("V0", "Edge 1", "The opposite edge's CVs are placed like those of Edge 1 (v = 0)"),
        ("U1", "Edge 2", "The opposite edge's CVs are placed like those of Edge 2 (u = 1)"),
        ("V1", "Edge 3", "The opposite edge's CVs are placed like those of Edge 3 (v = 1)"),
        ("U0", "Edge 4", "The opposite edge's CVs are placed like those of Edge 4 (u = 0)"),
        ("NONE", "None", "The tool chooses the CV layout (Alias: None)")])
    show_deviation: BoolProperty(name="Show Deviation", default=True,
                                 description="A locator at the largest deviation of each original from the result, "
                                             "with its value (Alias' pref mo_combine_surfaces_show_deviation: on)")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="With Keep Originals: the result is made again when an original changes "
                                             "(Alias' pref mo_combine_surfaces_create_history: on)")
    auto_update: BoolProperty(name="Auto Update", default=True,
                              description="Changed options rebuild at once; off: only when Update is pressed (Alias' "
                                          "pref mo_combine_surfaces_auto_update: on)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    flip_normal: BoolProperty(name="Flip Normal", default=False,
                              description="Alias: a click on the result's normal arrow turns it round (U reversed; "
                                          "the Extend / CV Guide edges stay the ones labelled)")
    max_smooth_dev: FloatProperty(name="Max Smoothing Deviation", default=0.001, min=1e-9, unit='LENGTH',
                                  precision=5, description="Auto Smooth: the deviation allowed (Alias' default 1 mm). "
                                                           "With both on, V is smoothed first")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "spans_mode")
        if self.spans_mode == "EXPLICIT":
            for p in ("u_degree", "v_degree", "u_spans", "v_spans"):
                lay.prop(self, p)
        else:
            lay.prop(self, "degree")
            lay.prop(self, "tolerance")
        lay.prop(self, "whole_area")
        lay.prop(self, "hold_edges")
        lay.prop(self, "guide_edge")
        lay.prop(self, "flip_normal")
        lay.prop(self, "keep_originals")
        if self.keep_originals:
            lay.prop(self, "create_history")
        lay.prop(self, "show_deviation")
        row = lay.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)
        lay.prop(self, "use_construction")
        if not self.use_construction:
            lay.prop(self, "max_gap")
        col = lay.column(align=True)
        for a_, sm in (("auto_u", "u_smooth"), ("auto_v", "v_smooth")):
            row = col.row(align=True)
            row.prop(self, sm)
            row.prop(self, a_, text="Auto")
        if self.auto_u or self.auto_v:
            col.prop(self, "max_smooth_dev")
        col = lay.column(align=True)
        col.prop(self, "ext_1")
        if not self.lock_u:
            col.prop(self, "ext_3")
        col.prop(self, "lock_u")
        col = lay.column(align=True)
        col.prop(self, "ext_2")
        if not self.lock_v:
            col.prop(self, "ext_4")
        col.prop(self, "lock_v")

    OPTIONS = ("spans_mode", "u_degree", "v_degree", "u_spans", "v_spans", "degree", "tolerance", "keep_originals",
               "ext_1", "ext_2", "ext_3", "ext_4", "lock_u", "lock_v", "u_smooth", "v_smooth", "auto_u", "auto_v",
               "use_construction", "max_gap", "max_smooth_dev", "guide_edge", "show_deviation", "create_history",
               "flip_normal", "whole_area", "hold_edges")

    def execute(self, context):
        now = {k: getattr(self, k) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    if k not in ("u_smooth", "v_smooth") or not (now.get("auto_u") or now.get("auto_v")):
                        setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: getattr(self, k) for k in self.OPTIONS})
        self.update = False
        if hold:
            self.report({'INFO'}, "Combine Surfaces: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import create_cage, is_surface, rebuild_display, surface_tuple
        obs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        if len(obs) < 2:
            self.report({'INFO'}, "Combine Surfaces: pick two or more surfaces that meet edge to edge")
            return {'CANCELLED'}
        from .subdsurf import area_of, converted
        area = area_of(obs)
        if self.whole_area:
            obs += area
        opts = {"rule": COMBINE_RULE, **{k: getattr(self, k) for k in self.OPTIONS}}
        if converted(obs):
            opts["cage"] = True                 # (combine_compute: star points inside)
        try:
            S, (su, sv), dev, found = combine_compute([surface_tuple(o, world=True) for o in obs], opts)
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"Combine Surfaces: {e}" + (f"; {len(area)} more surface(s) belong to the picked ones' area: Whole Area "
                                                                 "takes them too" if area and not self.whole_area else ""))
            return {'CANCELLED'}
        for k, v in found.items():              # Alias copies the found Auto Smooth value into the slider
            setattr(self, k, v)
        ob = create_cage("combined", S, list(obs[0].users_collection))
        rebuild_display(ob)
        _labels["ob"] = ob.name                   # Alias: the edge labels and the normal arrow while the options live
        if self.keep_originals and self.create_history:
            from .surftools import BUILD_KEY
            ob[BUILD_KEY] = json.dumps({"tool": "COMBINE", "curves": [], "surfaces": [o.name for o in obs],
                                        "opts": {**opts, **{k: getattr(self, k) for k in self.OPTIONS}}})
        if not self.keep_originals:
            for o in obs:
                for ch in list(o.children):
                    bpy.data.objects.remove(ch)
                bpy.data.objects.remove(o)
        elif self.show_deviation:               # Alias: arrows at the largest deviations, with the value
            from .diagnose import make_deviation
            for o in obs:
                make_deviation(context, f"{ob.name}_deviation",
                               {"tool": "SS", "inputs": [o.name, ob.name],
                                "opts": {"min": False, "max": True, "mean": False, "comb": False}})
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        from . import meshman                    # Alias: the extend and degree manipulators, the normal arrow
        meshman.made(self, ob)
        from .units import mm_per_unit
        self.report({'WARNING'} if dev > self.tolerance and self.spans_mode != "EXPLICIT" else {'INFO'},
                    f"Combine Surfaces: degree {S[0]} x {S[1]}, {su} x {sv} spans, deviation "
                    f"{dev * mm_per_unit(context.scene):.4f} mm" + rim_note(mm_per_unit(context.scene)))
        return {'FINISHED'}


def rim_note(mm):
    """Behind the deviation, for pieces that do not meet corner to corner: how the outer edges lie to the neighbours'."""
    rim = _combine_last.get("rim")
    return f"; outer edges {rim[0] * mm:.4f} mm and {rim[1]:.2f} degrees off the pieces'" if rim else ""


def combine_compute(inputs, o):
    """Combine Surfaces from its options (dict of the operator's): (surface, (su, sv), deviation, the Auto Smooth
    values found)."""
    ex = ((o["u_degree"], o["v_degree"], o["u_spans"], o["v_spans"]) if o["spans_mode"] == "EXPLICIT" else None)
    sm = (smooth_weight(o["u_smooth"]), smooth_weight(o["v_smooth"]))
    gap = None if o["use_construction"] else o["max_gap"]
    guide = None if o.get("guide_edge", "NONE") == "NONE" else o["guide_edge"]
    found = {}
    tol = max(o["tolerance"] * 10, 1e-6) if gap is None else max(float(gap), 1e-9)
    new = o.get("rule") == COMBINE_RULE         # histories from before v0.421.0 keep their fit and Extend lengths
    _combine_last.pop("rim", None)
    hold = bool(o.get("hold_edges"))
    if o.get("cage") and guide is None and not hold:    # pieces of a cage in no grid: star points inside, for which only this fit is made
        hold = grid_layout(inputs, tol) is None
    lay = grid_layout(inputs, tol) if ex is not None and new and not hold else None
    if lay is not None:                         # Alias' own fit (pieces in a grid, Explicit Control)
        from .combinefit import combine
        auto = (bool(o["auto_u"]), bool(o["auto_v"]))
        S, dev, s = combine(inputs, lay[0], lay[1], ex[:2], ex[2:], guide, (o["u_smooth"], o["v_smooth"]), auto,
                            o["max_smooth_dev"])
        su, sv = ex[2:]
        found = {k: round(x, 4) for k, x, a in zip(("u_smooth", "v_smooth"), s, auto) if a}
    else:
        S, (su, sv), dev = combine_surfaces(inputs, o["tolerance"], o["degree"], explicit=ex, smoothing=sm, gap=gap,
                                            guide=guide, hold=hold)
    if lay is None and (o["auto_u"] or o["auto_v"]):      # the smoothest value within the deviation
        ex2 = (S[0], S[1], su, sv)
        lo, hi, best = 0.0, 1.0, None
        for _ in range(14):
            x = 0.5 * (lo + hi)
            w = (smooth_weight(x) if o["auto_u"] else sm[0], smooth_weight(x) if o["auto_v"] else sm[1])
            R = combine_surfaces(inputs, o["tolerance"], explicit=ex2, smoothing=w, gap=gap, guide=guide, hold=hold)
            if R[2] <= o["max_smooth_dev"]:
                lo, best = x, (R, x)
            else:
                hi = x
        if best is not None:
            (S, (su, sv), dev), x = best
            if o["auto_u"]:
                found["u_smooth"] = round(x, 4)
            if o["auto_v"]:
                found["v_smooth"] = round(x, 4)
    amount = {"ext_1": o["ext_1"], "ext_2": o["ext_2"], "ext_3": o["ext_1"] if o["lock_u"] else o["ext_3"],
              "ext_4": o["ext_2"] if o["lock_v"] else o["ext_4"]}
    if any(amount.values()) and not new:
        for edge, key in COMBINE_EDGES:
            S = extend_edge(_sc(), S, edge, amount[key])
    elif any(amount.values()):
        from .combinefit import extend_ends
        S = extend_ends(S, **{edge.lower(): amount[key] for edge, key in COMBINE_EDGES})
    if o.get("flip_normal"):                    # Alias' normal arrow: the result turned round
        from .surfedit import reverse_u
        S = reverse_u(S)
    return S, (su, sv), dev, found


def combine_build(spec, surfs):
    """Combine Surfaces' history: the result made again from its originals with the stored options."""
    if len(surfs) < 2:
        raise ValueError("Combine Surfaces: an original is missing")
    S, (su, sv), dev, _found = combine_compute(surfs, spec["opts"])
    return S, f"Combine Surfaces: degree {S[0]} x {S[1]}, {su} x {sv} spans, deviation {dev:.6g}"


# --------------------------------------------------------------------------- Fit Scan

def _params_along(sc, S, P, direction):
    """(u, v, distance) of the points P projected onto S along `direction` (None: the closest points, Alias'
    Surface Normal); rows of NaN where the line misses the surface."""
    cl = dense.closest(S, P)
    if direction is None:
        return cl
    hits = sc.surface_ray_many(S, [tuple(map(float, p)) for p in P], tuple(map(float, direction)),
                               [(float(c[0]), float(c[1])) for c in cl])
    return np.array([h if h is not None else (np.nan, np.nan, np.nan) for h in hits], dtype=np.float64)


def fit_surface_to_points(S, P, smoothing=1e-4, iterations=2, keep_edges=False, direction=None):
    """S refitted to the points P (same degrees and knots): parameters from the closest points on S (or the points
    projected along `direction`, Alias' Projection Direction), least squares with a small fairness term; returns
    (SurfT, largest distance of the points, measured the same way)."""
    from .curveedit import basis_matrix
    sc = _sc()
    du, dv, ku, kv, nu, nv, pts, w = S
    Q0 = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    cur = S
    P = np.asarray(P, dtype=np.float64)
    for _ in range(iterations):
        prm = _params_along(sc, cur, P, direction)
        ok = ~np.isnan(prm[:, 0])
        if ok.sum() < nu * nv:
            break
        P, uv = P[ok], prm[ok, :2]
        Bu, Bv = basis_matrix(ku, du, uv[:, 0]), basis_matrix(kv, dv, uv[:, 1])
        AtA, AtP = dense.tensor_normal(Bu, Bv, P)
        D = []
        for i in range(nu):
            for j in range(nv):
                if 0 < i < nu - 1:
                    r = np.zeros(nu * nv); r[(i - 1) * nv + j], r[i * nv + j], r[(i + 1) * nv + j] = 1, -2, 1; D.append(r)
                if 0 < j < nv - 1:
                    r = np.zeros(nu * nv); r[i * nv + j - 1], r[i * nv + j], r[i * nv + j + 1] = 1, -2, 1; D.append(r)
        R = np.array(D) if D else np.zeros((1, nu * nv))
        RtR = dense.gram(R)
        lam = smoothing * np.trace(AtA) / max(np.trace(RtR), 1e-300)
        # the fairness term pulls toward the current shape's second differences, not toward flatness
        x0 = np.asarray(cur[6], dtype=np.float64)
        rhs = AtP + lam * (R.T @ (R @ x0))
        M = AtA + lam * RtR + 1e-12 * np.eye(nu * nv)
        if keep_edges:
            fixed = np.zeros((nu, nv), bool)
            fixed[0, :] = fixed[-1, :] = fixed[:, 0] = fixed[:, -1] = True
            fi = fixed.ravel()
            X = x0.copy()
            free = ~fi
            X[free] = dense.solve(M[np.ix_(free, free)], rhs[free] - M[np.ix_(free, fi)] @ x0[fi])
        else:
            X = dense.solve(M, rhs)
        cur = (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in X], None)
    prm = _params_along(sc, cur, P, direction)
    dev = np.nanmax(prm[:, 2]) if (~np.isnan(prm[:, 2])).any() else 0.0
    return cur, float(dev)


# Alias 2027.1's fit (alias_check/FIT_SCAN_2027.md): weights of the CVs' second and third differences, divided by the
# number of CVs; surface samples per span and degree
FITSCAN_WEIGHTS, FITSCAN_SAMPLES = (0.0005, 1.0 / 6.0, 0.05), 4      # first, second and third differences (Alias)


def cv_net_fairness(nu, nv, weights):
    """The matrix of the squared first, second and third differences (x weights) of the CVs along the rows, the columns
    and one diagonal direction of the net, (i, j) to (i + 1, j + 1), as Alias' Fit Scan."""
    M = np.zeros((nu * nv, nu * nv))
    lines = [[(i, j) for i in range(nu)] for j in range(nv)] + [[(i, j) for j in range(nv)] for i in range(nu)]
    lines += [[(i, i - s) for i in range(nu) if 0 <= i - s < nv] for s in range(1 - nv, nu)]
    for ln in lines:
        ix = [a * nv + b for a, b in ln]
        for order, w in enumerate(weights, 1):
            if len(ix) > order:
                d = np.diff(np.eye(len(ix)), order, axis=0)
                M[np.ix_(ix, ix)] += w * (d.T @ d)
    return M


def scan_mesh_data(meshes):
    """(vertices, vertex triples, BVH tree) of the scan meshes in world space; None for scans without faces."""
    bvh = scan_bvh(meshes)
    if bvh is None:
        return None
    V, F = [], []
    for m in meshes:
        if not m.data.polygons:
            continue
        n = len(m.data.vertices)
        co = np.empty(3 * n, np.float32)
        m.data.vertices.foreach_get("co", co)
        Mw = np.array(m.matrix_world)
        tr = np.empty(3 * len(m.data.loop_triangles), np.int32)
        m.data.loop_triangles.foreach_get("vertices", tr)
        F.append(tr.reshape(-1, 3).astype(np.int64) + sum(len(v) for v in V))
        V.append(co.reshape(-1, 3).astype(np.float64) @ Mw[:3, :3].T + Mw[:3, 3])
    return np.vstack(V), np.vstack(F), bvh


def _scan_targets(P, N, scan, proximity):
    """For the surface samples P with their directions N: (rows used, target points). A sample counts where its line
    meets the scan; its target is the height of the scan vertex closest to the line, as Alias (not only the corners of
    the triangle it meets: on a slanting line a vertex of a neighbour can be closer)."""
    V, F, bvh = scan
    rows, T = [], []
    from mathutils import Vector
    from mathutils.kdtree import KDTree
    tree = KDTree(len(V))
    for i, v in enumerate(V.tolist()):
        tree.insert(v, i)
    tree.balance()
    mid, size = P.mean(0), float(np.linalg.norm(P.max(0) - P.min(0)))
    for k in range(len(P)):
        d, best = Vector(N[k]), None
        for o in (P[k], P[k] + 1e-5 * (mid - P[k]), P[k] + 1e-4 * (mid - P[k])):      # (a sample on the border)
            for sg in (1.0, -1.0):
                h = bvh.ray_cast(Vector(o) - d * (sg * 1e-7 * size), d * sg)
                if h[0] is not None and (best is None or h[3] < best[3]):
                    best = h
            if best is not None:
                break
        if best is None:
            continue
        tri = V[F[best[2]]]
        reach = 1.0001 * float(np.linalg.norm(tri - np.roll(tri, 1, axis=0), axis=1).max())
        near = [i for _c, i, _d in tree.find_range(best[0], reach)]       # (its corners and the vertices around)
        D = (V[near] if near else tri) - P[k]
        h = D @ N[k]
        rows.append(k)
        T.append(float(h[((D * D).sum(1) - h * h).argmin()]))
    rows, T = np.array(rows, dtype=int), np.array(T)
    if proximity > 0.0 and len(rows):
        near = np.abs(T) <= proximity
        rows, T = rows[near], T[near]
    return rows, (P[rows] + T[:, None] * N[rows] if len(rows) else np.zeros((0, 3)))


def fit_scan_alias(sc, S, scan, direction=None, proximity=0.0, smoother=1.0, keep_edges=False, structure=None):
    """Alias 2027.1's Fit Scan: S (its degrees and numbers of spans, or structure = (degree u, v, spans u, v); uniform
    knots) sampled at 4 x degree places per span of the new surface and its borders; every sample moved along the
    surface's normal (or `direction`) to the scan; the CVs by least squares with Alias' small weights on their
    differences (x smoother). Returns (SurfT, samples used)."""
    from .curveedit import basis_matrix

    def spans(k, d):
        br = np.unique(np.round(np.asarray(k[d:-d], dtype=np.float64), 12))
        g = np.diff(br)
        return len(g), bool(g.max() - g.min() < 1e-9 * (br[-1] - br[0])) and len(k) == 2 * (d + 1) + len(g) - 1
    (su, eu), (sv, ev) = spans(S[2], S[0]), spans(S[3], S[1])
    want = tuple(structure) if structure else (S[0], S[1], su, sv)
    F = S if eu and ev and S[7] is None and want == (S[0], S[1], su, sv) else sc.surface_rebuild(S, *want)
    du, dv, ku, kv, nu, nv = F[:6]

    def places(k, d):
        br = np.unique(np.asarray(k[d:-d], dtype=np.float64))
        c = FITSCAN_SAMPLES * d
        return np.r_[br[0], np.concatenate([a + (b - a) * (np.arange(c) + 0.5) / c for a, b in zip(br, br[1:])]), br[-1]]

    def on_original(t, k, d, k0, d0):       # the same place of S itself: Alias samples the picked surface, not the rebuilt one
        return k0[d0] + (t - k[d]) / (k[-d - 1] - k[d]) * (k0[-d0 - 1] - k0[d0])
    us, vs = places(ku, du), places(kv, dv)
    pts, nrm = sc.surface_eval(S, [(float(u), float(v)) for u in on_original(us, ku, du, S[2], S[0])
                                   for v in on_original(vs, kv, dv, S[3], S[1])])
    P = np.asarray(pts, dtype=np.float64)
    if direction is None:
        N = np.asarray(nrm, dtype=np.float64)
        ln = np.linalg.norm(N, axis=1)
        if ln.min() < 1e-12:                    # a pole: its neighbours' mean
            N[ln < 1e-12] = N[ln >= 1e-12].mean(0)
        N = N / np.linalg.norm(N, axis=1)[:, None]
    else:
        d = np.asarray(direction, dtype=np.float64)
        N = np.tile(d / np.linalg.norm(d), (len(P), 1))
    rows, T = _scan_targets(P, N, scan, proximity)
    if len(rows) < max(6, (du + 1) * (dv + 1) // 2):
        raise ValueError("too few scan points over the surface")
    Bu, Bv = basis_matrix(ku, du, us), basis_matrix(kv, dv, vs)
    AtA, rhs = dense.tensor_normal(Bu[rows // len(vs)], Bv[rows % len(vs)], T)
    M = AtA + smoother / (nu * nv) * cv_net_fairness(nu, nv, FITSCAN_WEIGHTS)
    if keep_edges:
        x0 = np.asarray(F[6], dtype=np.float64)
        fix = np.ones((nu, nv), bool)
        fix[1:-1, 1:-1] = False
        fi = fix.ravel()
        X = x0.copy()
        if (~fi).any():
            X[~fi] = dense.solve(M[np.ix_(~fi, ~fi)], rhs[~fi] - M[np.ix_(~fi, fi)] @ x0[fi])
    else:
        X = np.linalg.lstsq(M, rhs, rcond=1e-13)[0]
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in X], None), len(rows)


def fitscan_compute(sc, S, meshes, o):
    """Fit Scan with the options o (the history's keys): (SurfT, samples or scan points used, largest distance of the scan's points
    over the fit)."""
    d = tuple(o["direction"]) if o.get("direction") else None
    scan = scan_mesh_data(meshes)
    if scan is None:                            # a point cloud (not compared with Alias): its points to the surface
        if o.get("structure"):
            S = sc.surface_rebuild(S, *o["structure"])
        P = _points_over(sc, S, _scan_points(meshes, o.get("max_points", 4000)), o.get("proximity", 0.0), d)
        if len(P) < S[4] * S[5]:
            raise ValueError("too few scan points over the surface")
        F, dev = fit_surface_to_points(S, P, 1e-4 * o.get("smoother", 1.0), 2, o.get("keep_edges", False), d)
        return F, len(P), dev
    F, used = fit_scan_alias(sc, S, scan, d, o.get("proximity", 0.0), o.get("smoother", 1.0), o.get("keep_edges", False),
                             o.get("structure"))
    P = _points_over(sc, F, _scan_points(meshes, o.get("max_points", 4000)), o.get("proximity", 0.0), d)
    dev = 0.0
    if len(P):
        prm = _params_along(sc, F, P, d)[:, 2]
        dev = float(np.nanmax(prm)) if (~np.isnan(prm)).any() else 0.0
    return F, used, dev


def fitscan_build(spec, surfs):
    """Fit Scan's history (Create Metadata): the fit made again from the original surface and the scan meshes."""
    sc = _sc()
    meshes = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    if not surfs or not meshes or any(m is None for m in meshes):
        raise ValueError("Fit Scan: an input is missing")
    if spec.get("rule") == "NET":
        return fitnettool.build(spec, surfs)
    S = surfs[0]
    if not spec.get("match", True) and not spec.get("structure"):
        S = sc.surface_rebuild(S, *spec["degrees"], *spec["spans"])
    if spec.get("rule") == "ALIAS2027":         # (fits made before v0.420.0 keep their older rule)
        try:
            F, used, dev = fitscan_compute(sc, S, meshes, spec)
        except ValueError as e:
            raise ValueError(f"Fit Scan: {e}")
        return F, f"Fit Scan: {used} points, largest distance {dev:.6g}"
    d = tuple(spec["direction"]) if spec.get("direction") else None
    P = _points_over(sc, S, _scan_points(meshes, spec.get("max_points", 4000)), spec.get("proximity", 0.0), d)
    if len(P) < S[4] * S[5]:
        raise ValueError("Fit Scan: too few scan points over the surface")
    F, dev = fit_surface_to_points(S, P, spec.get("smoothing", 1e-4), 2, spec.get("keep_edges", False), d)
    return F, f"Fit Scan: {len(P)} points, largest distance {dev:.6g}"


def _scan_points(meshes, max_points):
    P = []
    for m in meshes:
        Mw = np.array(m.matrix_world)
        V = np.array([v.co[:] for v in m.data.vertices])
        P.append(V @ Mw[:3, :3].T + Mw[:3, 3])
    P = np.vstack(P)
    if len(P) > max_points:
        P = P[np.linspace(0, len(P) - 1, max_points).astype(int)]
    return P


def _points_over(sc, S, P, proximity=0.0, direction=None):
    """The scan points that lie over the surface (not past its edges; along `direction` if given) and, with a
    proximity limit, within it."""
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    cl = _params_along(sc, S, P, direction)
    if direction is not None:
        hit = ~np.isnan(cl[:, 0])
        P, cl = P[hit], cl[hit]
    eps = 1e-6
    keep = ((cl[:, 0] > ku[du] + eps) & (cl[:, 0] < ku[-du - 1] - eps)
            & (cl[:, 1] > kv[dv] + eps) & (cl[:, 1] < kv[-dv - 1] - eps))
    if proximity > 0.0:
        keep &= cl[:, 2] <= proximity
    return P[keep]


def _scan_inputs(context):
    from . import is_surface
    surfs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
    meshes = [o for o in context.selected_objects if o.type == 'MESH' and not o.get("sc_display")
              and "sc_surface" not in o and "sc_curve" not in o]
    return surfs, meshes


def corner_surface(sc, corners, du, dv, su, sv):
    """Fit Scan's start surface from four corners (any pick order: sorted around their centre in their plane): the
    bilinear patch through them, rebuilt to degrees du x dv and su x sv spans."""
    P = np.array(corners, dtype=np.float64)
    c = P.mean(0)
    _u, _s, vt = np.linalg.svd(P - c)
    e1, e2 = vt[0], vt[1]
    ang = np.arctan2((P - c) @ e2, (P - c) @ e1)
    a, b, cc, d = P[np.argsort(ang)]
    if np.linalg.norm(np.cross(b - a, d - a)) < 1e-12:
        raise ValueError("the four corners lie on a line")
    S0 = (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
          [tuple(map(float, q)) for q in (a, d, b, cc)], None)
    return sc.surface_rebuild(S0, du, dv, su, sv)


def _store_fit(context, ob, F, keep_originals, suffix):
    """The fitted surface: a new surface next to the original (Keep Originals), else the original changed."""
    from . import create_cage, rebuild_display
    from .surfedit import replace_surface
    if not keep_originals:
        replace_surface(ob, F)
        return ob
    new = create_cage(ob.name + suffix, F, list(ob.users_collection))
    rebuild_display(new)
    return new


class SURFCORE_OT_fit_scan(bpy.types.Operator):
    """Fit Scan (Alias Surface Edit): fit the picked surface to the picked scan mesh (or point cloud mesh): the
    surface keeps its degrees and spans (Match Surface), its samples move along its normals to the scan, its CVs
    follow by least squares. Several surfaces are fitted together and joined along their common edges"""
    bl_idname = "surfcore.fit_scan"
    bl_label = "Fit Scan"
    bl_options = {'REGISTER', 'UNDO'}
    proximity: FloatProperty(name="Proximity limit", default=0.0, min=0.0, unit='LENGTH',
                             description="Scan points farther than this from the surface are ignored (0: all, Alias' "
                                         "default)")
    match_surface: BoolProperty(name="Match Surface", default=True,
                                description="Keep the surface's degrees, spans and knots (Alias' default); off: the "
                                            "degrees and spans below")
    u_degree: IntProperty(name="U Degree", default=5, min=1, max=9, description="Alias' default 5")
    v_degree: IntProperty(name="V Degree", default=5, min=1, max=9, description="Alias' default 5")
    u_spans: IntProperty(name="U Spans", default=1, min=1, max=64, description="Alias' default 1")
    v_spans: IntProperty(name="V Spans", default=1, min=1, max=64, description="Alias' default 1")
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="The fit is a new surface, the original stays (Alias' default)")
    smoother: FloatProperty(name="Smoothing", default=1.0, min=0.0, max=1e6, soft_max=1000.0,
                            description="Factor on Alias' small smoothing of the CVs (1: as Alias; more for a noisy "
                                        "scan; Surfcore's option)")
    keep_edges: BoolProperty(name="Keep Edges", default=False, description="The edge CVs stay (for neighbours)")
    max_points: IntProperty(name="Points used (at most)", default=4000, min=100, max=100000,
                            description="Of a point cloud; also for the largest distance reported")
    projection: EnumProperty(name="Projection Direction", default="NORMAL", items=[
        ("X", "X Axis", "Scan points fitted along the world X axis"),
        ("Y", "Y Axis", "Scan points fitted along the world Y axis"),
        ("Z", "Z Axis", "Scan points fitted along the world Z axis"),
        ("WINDOW", "Window Normal", "Along the view direction of an orthographic view; in a perspective view along "
                                    "the Z axis, as Alias; without a view: Surface Normal"),
        ("NORMAL", "Surface Normal", "Scan points fitted along the surface normal (their closest points; Alias' "
                                     "default: pref mo_fit_scan_direction 4, the fifth item of its list)")])
    deviation_check: BoolProperty(name="Deviation Check", default=False,
                                  description="A locator at the largest distance between the scan and the fitted "
                                              "surface (Alias' pref mo_fit_scan_deviations: off)")
    create_metadata: BoolProperty(name="Create Metadata", default=True,
                                  description="The fit keeps the settings (picking it and starting Fit Scan again "
                                              "loads them) and, with Keep Originals, is made again when the original "
                                              "surface changes (Alias' pref mo_fit_scan_create_metadata: on)")
    show_original: BoolProperty(name="Show Original", default=True,
                                description="The original surface stays visible next to the fit (with Keep "
                                            "Originals); off: it is hidden")
    auto_update: BoolProperty(name="Auto Update", default=False,
                              description="Changed options refit at once; off: only when Update is pressed (Alias' "
                                          "pref mo_fit_scan_auto_recalc: off)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    # several surfaces (Surfcore's own, fitnettool.py)
    continuity: EnumProperty(name="Joints", items=JOINTS, default="CURVATURE", description="Several surfaces: how neighbours meet along their common edges (Surfcore's option)")
    joint_distance: FloatProperty(name="Joint distance", default=0.002, min=0.0, unit='LENGTH',
                                  description="Several surfaces: edges that lie no farther apart than this are common edges (Surfcore's option)")
    stay: bpy.props.BoolVectorProperty(name="Stay", size=32, options={'SKIP_SAVE'}, description="This surface stays as it is; its neighbours are joined to it")
    fixed: StringProperty(name="Fixed", options={'HIDDEN', 'SKIP_SAVE'}, description="For scripts: names of the surfaces that stay as they are (one name or a JSON list)")
    net_names: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    sc_view: FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})

    META_KEEP = ("stay", "fixed")
    OPTIONS = ("continuity", "joint_distance", "stay", "fixed", "proximity", "match_surface", "u_degree", "v_degree", "u_spans", "v_spans", "keep_originals",
               "smoother", "keep_edges", "max_points", "projection", "deviation_check", "show_original",
               "create_metadata")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "projection")
        lay.prop(self, "proximity")
        lay.prop(self, "match_surface")
        if not self.match_surface:
            for p in ("u_degree", "v_degree", "u_spans", "v_spans"):
                lay.prop(self, p)
        for p in ("keep_originals", "create_metadata", "show_original", "smoother", "keep_edges", "max_points",
                  "deviation_check"):
            lay.prop(self, p)
        fitnettool.draw(self, lay)
        row = lay.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)

    def _direction(self, context):
        """The projection direction (None: the surface's normals); Window Normal: the view direction at the first run, in a
        perspective view the Z axis (Alias 2027.1 gives exactly Z Axis' result there)."""
        if self.projection in ("X", "Y", "Z"):
            return {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[self.projection]
        if self.projection == "WINDOW":
            rv3d = getattr(context, "region_data", None)
            if rv3d is not None and getattr(rv3d, "view_rotation", None) is not None and not any(self.sc_view):
                from mathutils import Vector
                self.sc_view = ((0.0, 0.0, -1.0) if getattr(rv3d, "is_perspective", False)
                                else tuple(rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))))
            if any(self.sc_view):
                return tuple(self.sc_view)
        return None

    def execute(self, context):
        now = {k: tuple(v) if k == "stay" else v for k in self.OPTIONS for v in [getattr(self, k)]}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: (list(v) if not isinstance(v, (int, float, str, bool)) else v)
                                          for k, v in ((k, getattr(self, k)) for k in self.OPTIONS)})
        self.update = False
        if hold:
            self.report({'INFO'}, "Fit Scan: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import remember_selection, surface_tuple
        surfs, meshes = _scan_inputs(context)
        corners = [o for o in context.selected_objects if o.get("sc_construction") == "POINT"]
        sc = _sc()
        from_corners = not surfs and meshes and len(corners) == 4
        if from_corners:                        # Alias' Build: the surface from four corners on the scan
            try:
                C = corner_surface(sc, [tuple(o.matrix_world.translation) for o in corners],
                                   self.u_degree, self.v_degree, self.u_spans, self.v_spans)
            except ValueError as e:
                self.report({'WARNING'}, f"Fit Scan: {e}")
                return {'CANCELLED'}
            from . import create_cage, rebuild_display
            surfs = [create_cage("fit_scan", C, list(meshes[0].users_collection))]
            rebuild_display(surfs[0])
        if len(surfs) > 1 and meshes:
            return fitnettool.run(self, context, surfs, meshes)
        if len(surfs) != 1 or not meshes:
            self.report({'INFO'}, "Fit Scan: pick one or more surfaces and the scan mesh (or four construction points on the "
                                  "scan, its corners, and the mesh)")
            return {'CANCELLED'}
        S = surface_tuple(surfs[0], world=True)
        explicit = not self.match_surface and not from_corners
        d = self._direction(context)
        opts = {"rule": "ALIAS2027", "direction": list(d) if d is not None else None, "proximity": self.proximity,
                "smoother": self.smoother, "keep_edges": self.keep_edges, "max_points": self.max_points,
                "structure": [self.u_degree, self.v_degree, self.u_spans, self.v_spans] if explicit else None}
        try:
            F, used, dev = fitscan_compute(sc, S, meshes, opts)
        except ValueError as e:
            self.report({'WARNING'}, f"Fit Scan: {e}")
            return {'CANCELLED'}
        ob = _store_fit(context, surfs[0], F, self.keep_originals and not from_corners, "_fit")
        if ob is not surfs[0] and self.create_metadata:
            from .surftools import BUILD_KEY
            ob[BUILD_KEY] = json.dumps({
                "tool": "FITSCAN", "curves": [], "surfaces": [surfs[0].name], "meshes": [m.name for m in meshes],
                "match": self.match_surface, "degrees": [self.u_degree, self.v_degree],
                "spans": [self.u_spans, self.v_spans], **opts})
        if ob is not surfs[0] and not self.show_original:
            for o in [surfs[0]] + list(surfs[0].children):
                o.hide_set(True)
        if self.deviation_check:
            from .diagnose import make_deviation
            for m in meshes:
                make_deviation(context, f"{ob.name}_deviation",
                               {"tool": "MS", "inputs": [m.name, ob.name],
                                "opts": {"min": False, "max": True, "mean": False, "comb": False}})
        if ob is not surfs[0]:
            for o in context.selected_objects:
                o.select_set(False)
            ob.select_set(True)
            context.view_layer.objects.active = ob
            remember_selection(context.view_layer)
        from .units import mm_per_unit
        self.report({'INFO'}, f"Fit Scan: {used} points, largest distance {dev * mm_per_unit(context.scene):.4f} mm")
        return {'FINISHED'}


REFIT_DIRS = {"Z": (0.0, 0.0, 1.0), "Y": (0.0, 1.0, 0.0), "X": (1.0, 0.0, 0.0)}


REFIT_SAMPLES = 16      # surface samples per span and direction (Alias' rule, compared 2026-12-15)
# Smooth Factor -> fairness weight, fitted to Alias 2027.1's refits with Smooth on (alias_check/REFIT_SURFACES_2027.md:
# a flat plate refit along Z under a cosine bump; its inner CVs 8.670 / 6.525 / 1.782 / 0.262 mm at 0.1 / 0.2 / 0.5 / 1)
REFIT_SMOOTH = ((0.1, 0.433271), (0.2, 1.87095), (0.5, 17.3347), (1.0, 140.654))


def refit_fairness(factor):
    """Surfcore's fairness weight (refit_to_mesh's second-difference term) for Alias' Smooth Factor: the measured
    points interpolated in log-log, below 0.1 along the first segment's slope."""
    if factor <= 0.0:
        return 0.0
    xs = np.log([q[0] for q in REFIT_SMOOTH])
    ys = np.log([q[1] for q in REFIT_SMOOTH])
    lf = np.log(min(factor, 1.0))
    if lf < xs[0]:
        return float(np.exp(ys[0] + (ys[1] - ys[0]) / (xs[1] - xs[0]) * (lf - xs[0])))
    return float(np.exp(np.interp(lf, xs, ys)))


def scan_bvh(meshes):
    """A BVH tree of the scan meshes' triangles in world space, or None when they have no faces (point scans)."""
    from mathutils.bvhtree import BVHTree
    V, F = [], []
    for m in meshes:
        if not m.data.polygons:
            continue
        Mw = m.matrix_world
        off = len(V)
        V += [tuple(Mw @ v.co) for v in m.data.vertices]
        m.data.calc_loop_triangles()
        F += [tuple(off + i for i in t.vertices) for t in m.data.loop_triangles]
    return BVHTree.FromPolygons(V, F) if F else None


def refit_to_mesh(sc, S, bvh, fair, direction):
    """Refit Surfaces as Alias 2027.1 does it (alias_check/REFIT_SURFACES_2027.md): the surface sampled on a grid
    (REFIT_SAMPLES per span), each sample paired with its closest point on the mesh triangles (or the mesh hit along
    the Refit Direction axis, either way), the boundary CVs kept and the other CVs solved once by least squares
    (with the Smooth fairness term). The new SurfT, or None when too few samples meet the mesh."""
    from mathutils import Vector
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv, pts, w = S

    def samples(k, deg):
        br = sorted(set(k[deg:len(k) - deg]))
        out = []
        for a, b in zip(br[:-1], br[1:]):
            out += list(np.linspace(a, b, REFIT_SAMPLES + 1)[:-1])
        return np.array(out + [br[-1]])
    us, vs = samples(ku, du), samples(kv, dv)
    uv = np.array([(u, v) for u in us for v in vs])
    X = np.asarray(sc.surface_eval(S, [tuple(q) for q in uv])[0], dtype=np.float64)
    Q = np.full_like(X, np.nan)
    for n, p in enumerate(X):
        p = Vector(p)
        if direction is None:
            co = bvh.find_nearest(p)[0]
        else:
            d = Vector(direction)
            hits = [h for h in (bvh.ray_cast(p, d), bvh.ray_cast(p, -d)) if h[0] is not None]
            co = min(hits, key=lambda h: h[3])[0] if hits else None
            if co is not None:          # the sample moved along the axis only (the BVH's hit is single precision)
                dn = np.asarray(d, dtype=np.float64) / (np.linalg.norm(np.asarray(d, dtype=np.float64)) or 1.0)
                Q[n] = X[n] + float(np.dot(np.asarray(co[:], dtype=np.float64) - X[n], dn)) * dn
                continue
        if co is not None:
            Q[n] = co[:]
    ok = ~np.isnan(Q[:, 0])
    fixed = np.zeros((nu, nv), bool)
    fixed[0, :] = fixed[-1, :] = fixed[:, 0] = fixed[:, -1] = True
    fi = fixed.ravel()
    free = ~fi
    if ok.sum() < max(free.sum(), 1):
        return None
    uv, Q = uv[ok], Q[ok]
    Bu, Bv = basis_matrix(ku, du, uv[:, 0]), basis_matrix(kv, dv, uv[:, 1])
    x0 = np.asarray(pts, dtype=np.float64)
    AtA, AtQ = dense.tensor_normal(Bu, Bv, Q)
    D = []
    for i in range(nu):
        for j in range(nv):
            if 0 < i < nu - 1:
                r = np.zeros(nu * nv); r[(i - 1) * nv + j], r[i * nv + j], r[(i + 1) * nv + j] = 1, -2, 1; D.append(r)
            if 0 < j < nv - 1:
                r = np.zeros(nu * nv); r[i * nv + j - 1], r[i * nv + j], r[i * nv + j + 1] = 1, -2, 1; D.append(r)
    R = np.array(D) if D else np.zeros((1, nu * nv))
    RtR = dense.gram(R)
    lam = fair * np.trace(AtA) / max(np.trace(RtR), 1e-300)
    M = AtA + lam * RtR + 1e-12 * np.eye(nu * nv)
    rhs = AtQ + lam * (R.T @ (R @ x0))
    Xs = x0.copy()
    if free.any():
        Xs[free] = dense.solve(M[np.ix_(free, free)], rhs[free] - M[np.ix_(free, fi)] @ x0[fi])
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Xs], None)


def refit_one(sc, S, Pall, min_degree, fair, direction, bvh=None, smooth=None):
    """Refit Surfaces for one surface (world SurfT): its degrees raised to min_degree, its CVs fitted to the scan
    (a mesh with faces: Alias' rule, refit_to_mesh; points only: least squares to the points over it, along
    direction, None: closest points; fair: that fit's fairness). smooth: Alias' Smooth Factor for the mesh rule (None:
    Smooth off). (fit, largest distance of the scan points over it) or None (too few)."""
    for d, idx in (("u", 0), ("v", 1)):
        if S[idx] < min_degree:
            S = sc.surface_change_degree(S, d, min_degree)[0]
    if bvh is not None:
        F = refit_to_mesh(sc, S, bvh, refit_fairness(smooth) if smooth else 1e-6, direction)
        if F is None:
            return None
        P = _points_over(sc, F, Pall, 0.0, direction)
        prm = _params_along(sc, F, P, direction) if len(P) else np.zeros((0, 3))
        ok = ~np.isnan(prm[:, 2]) if len(prm) else np.zeros(0, bool)
        return F, float(prm[ok, 2].max()) if ok.any() else 0.0
    P = _points_over(sc, S, Pall, 0.0, direction)
    if len(P) < S[4] * S[5]:
        return None
    return fit_surface_to_points(S, P, fair, 2, False, direction)


def refit_build(spec, surfs):
    """Refit Surfaces' history (Keep Originals on): the refit made again from the original and the scan meshes."""
    meshes = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    if not surfs or not meshes or any(m is None for m in meshes):
        raise ValueError("Refit Surfaces: an input is missing")
    sc = _sc()
    d = REFIT_DIRS.get(spec.get("direction", "NORMAL"))
    r = refit_one(sc, surfs[0], _scan_points(meshes, spec.get("max_points", 4000)), spec.get("min_degree", 1),
                  spec.get("fair", 1e-6), d, scan_bvh(meshes), spec.get("smooth"))
    if r is None:
        raise ValueError("Refit Surfaces: too few scan points over the surface")
    return r[0], f"Refit Surfaces: largest distance {r[1]:.6g}"


class SURFCORE_OT_refit_surfaces(bpy.types.Operator):
    """Refit Surfaces (Alias Surface Edit): the picked surfaces refitted to the picked scan mesh, keeping their
    degrees (raised to Minimum Degree), spans and parameterisation"""
    bl_idname = "surfcore.refit_surfaces"
    bl_label = "Refit Surfaces"
    bl_options = {'REGISTER', 'UNDO'}
    min_degree: IntProperty(name="Minimum Degree", default=1, min=1, max=9,
                            description="A lower degree is raised to this first (exactly; Alias' default 1)")
    smooth: BoolProperty(name="Smooth", default=False, description="Smooth the result with the Smooth Factor")
    smooth_factor: FloatProperty(name="Smooth Factor", default=0.2, min=0.0, max=1.0,
                                 description="Alias' default 0.2; smaller moves the CVs less (Surfcore: fairness "
                                             "weight factor x 0.01)")
    keep_originals: BoolProperty(name="Keep Originals", default=False, description="Alias' default off")
    max_points: IntProperty(name="Points used (at most)", default=4000, min=100, max=100000)
    direction: EnumProperty(name="Refit Direction", default="NORMAL", items=[
        ("Z", "Z Axis", "The scan points projected onto the surface along Z"),
        ("Y", "Y Axis", "Along Y"),
        ("X", "X Axis", "Along X"),
        ("NORMAL", "Surface Normal", "Along the surface's normal: its closest points (Alias' help: works in most "
                                     "cases)")],
        description="The projection direction for the refit (Alias 2027 help; the axes may not work where they run "
                    "nearly along the surface)")
    deviation_check: BoolProperty(name="Deviation Check", default=False,
                                  description="A locator with the largest deviation between each refit surface and "
                                              "the mesh, with its comb")
    deviation_scale: FloatProperty(name="Deviation Scale", default=1.0, min=0.0, max=100.0,
                                   description="The scale of the deviation comb (Alias' pref "
                                               "mo_refitsrfs_deviationscale 1)")
    history: BoolProperty(name="Create History", default=True,
                          description="With Keep Originals: the refit follows the original surface (Alias' pref "
                                      "mo_refitsrfs_history: on)")
    auto_update: BoolProperty(name="Auto Update", default=False,
                              description="Changed options rebuild at once; off: only when Update is pressed (Alias' "
                                          "pref mo_refitsrfs_autoupdate: off)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    OPTIONS = ("min_degree", "smooth", "smooth_factor", "keep_originals", "max_points", "direction",
               "deviation_check", "deviation_scale", "history")

    def draw(self, context):
        lay = self.layout
        for p in ("direction", "min_degree", "smooth"):
            lay.prop(self, p)
        if self.smooth:
            lay.prop(self, "smooth_factor")
        lay.prop(self, "deviation_check")
        if self.deviation_check:
            lay.prop(self, "deviation_scale")
        lay.prop(self, "keep_originals")
        if self.keep_originals:
            lay.prop(self, "history")
        lay.prop(self, "max_points")
        row = lay.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)

    def execute(self, context):
        now = {k: getattr(self, k) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: getattr(self, k) for k in self.OPTIONS})
        self.update = False
        if hold:
            self.report({'INFO'}, "Refit Surfaces: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import remember_selection, surface_tuple
        surfs, meshes = _scan_inputs(context)
        if not surfs or not meshes:
            self.report({'INFO'}, "Refit Surfaces: pick the surfaces and the scan mesh")
            return {'CANCELLED'}
        sc = _sc()
        Pall = _scan_points(meshes, self.max_points)
        fair = self.smooth_factor * 1e-2 if self.smooth else 1e-6
        dvec = REFIT_DIRS.get(self.direction)
        bvh = scan_bvh(meshes)
        out, notes, worst = [], [], 0.0
        for so in surfs:
            r = refit_one(sc, surface_tuple(so, world=True), Pall, self.min_degree, fair, dvec, bvh,
                          self.smooth_factor if self.smooth else None)
            if r is None:
                notes.append(f"{so.name}: too few scan points over it")
                continue
            F, dev = r
            worst = max(worst, dev)
            ob = _store_fit(context, so, F, self.keep_originals, "_refit")
            if ob is not so and self.history:
                from .surftools import BUILD_KEY
                ob[BUILD_KEY] = json.dumps({"tool": "REFIT", "curves": [], "surfaces": [so.name],
                                            "meshes": [m.name for m in meshes], "direction": self.direction,
                                            "min_degree": self.min_degree, "fair": fair,
                                            "smooth": self.smooth_factor if self.smooth else None,
                                            "max_points": self.max_points})
            if self.deviation_check:
                from .diagnose import make_deviation
                for m in meshes:
                    make_deviation(context, f"{ob.name}_deviation",
                                   {"tool": "MS", "inputs": [m.name, ob.name],
                                    "opts": {"min": False, "max": True, "mean": False, "comb": True,
                                             "comb_scale": self.deviation_scale}})
            out.append(ob)
        if not out:
            self.report({'WARNING'}, "Refit Surfaces: " + "; ".join(notes))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in out:
            o.select_set(True)
        context.view_layer.objects.active = out[0]
        remember_selection(context.view_layer)
        from .units import mm_per_unit
        self.report({'INFO'}, f"Refit Surfaces: {len(out)} surface(s), largest distance "
                              f"{worst * mm_per_unit(context.scene):.4f} mm" + (f" ({'; '.join(notes)})" if notes else ""))
        return {'FINISHED'}


_orig_reg, _orig_unreg = register, unregister


# --------------------------------------------------------------------------- Combine Surfaces' edge labels

_labels = {"ob": None, "handler": None}


def edge_labels(S, flipped=False):
    """[(text, point)] for Alias' Edge 1 .. 4 (COMBINE_EDGES) at the edges' middles a little outside, and the normal
    arrow (centre, centre + normal x size). flipped (Flip Normal: U reversed after the options were applied): the
    labels stay with the edges the options name (Edge 2 and Edge 4 on the swapped U edges)."""
    from .extendfree import edge_points
    names = {e: f"Edge {i + 1}" for i, (e, _x) in enumerate(COMBINE_EDGES)}
    if flipped:
        names["U0"], names["U1"] = names["U1"], names["U0"]
    mids = {e: edge_points(S, e, 8)[4] for e in names}
    c = np.mean(list(mids.values()), axis=0)
    size = max(float(np.linalg.norm(mids["U0"] - mids["U1"])), float(np.linalg.norm(mids["V0"] - mids["V1"])))
    out = [(names[e], m + (m - c) * 0.12) for e, m in mids.items()]
    (u0, u1), (v0, v1) = (S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])
    P, N = _sc().surface_eval(S, [((u0 + u1) / 2, (v0 + v1) / 2)])
    p, n = np.array(P[0]), np.array(N[0])
    n = n / (np.linalg.norm(n) or 1.0)
    return out, (p, p + n * size * 0.15)


def _labels_live(context):
    ops = context.window_manager.operators
    if not _labels["ob"] or not ops or ops[-1].bl_idname != "SURFCORE_OT_combine_surfaces":
        return None
    ob = bpy.data.objects.get(_labels["ob"])    # (a search through the whole file: only when it is needed; this is asked at every redraw)
    if ob is None:
        return None
    act = context.view_layer.objects.active
    if act is not ob and not (act is not None and act.parent is ob):
        return None
    return ob


def _draw_labels():
    import blf
    import gpu
    from .viewmath import location_3d_to_region_2d
    from gpu_extras.batch import batch_for_shader
    from mathutils import Vector
    ctx = bpy.context
    try:
        ob = _labels_live(ctx)
    except (AttributeError, ReferenceError):
        return
    if ob is None or ctx.region is None or ctx.region_data is None:
        return
    from . import meshman, surface_tuple
    if meshman.shown(ob.name):                   # the manipulators draw them
        return
    try:
        flipped = bool(getattr(ctx.window_manager.operators[-1].properties, "flip_normal", False))
        labels, (a, b) = edge_labels(surface_tuple(ob, world=True), flipped)
    except (ValueError, RuntimeError, KeyError, IndexError):
        return
    region, rv3d = ctx.region, ctx.region_data
    blf.size(0, 14)
    blf.color(0, 1.0, 0.85, 0.2, 1.0)
    for text, p in labels:
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
        if q is not None:
            w, _h = blf.dimensions(0, text)
            blf.position(0, q.x - w / 2, q.y - 6, 0)
            blf.draw(0, text)
    qa = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, a))))
    qb = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, b))))
    if qa is None or qb is None:
        return
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    sh.uniform_float("color", (0.3, 0.6, 1.0, 1.0))
    d = np.array((qb.x - qa.x, qb.y - qa.y))
    ln = float(np.linalg.norm(d))
    if ln > 1e-6:
        d /= ln
        s = np.array((-d[1], d[0]))
        tip = np.array((qb.x, qb.y))
        w2 = 1.5
        quad = [tuple(np.array((qa.x, qa.y)) + s * w2), tuple(np.array((qa.x, qa.y)) - s * w2),
                tuple(tip - d * 10 - s * w2), tuple(tip - d * 10 + s * w2)]
        batch_for_shader(sh, 'TRIS', {"pos": [quad[0], quad[1], quad[2], quad[0], quad[2], quad[3]]}).draw(sh)
        tri = [tuple(tip), tuple(tip - d * 12 + s * 6), tuple(tip - d * 12 - s * 6)]
        batch_for_shader(sh, 'TRIS', {"pos": tri}).draw(sh)
    gpu.state.blend_set('NONE')


def register():
    _orig_reg()
    if _labels["handler"] is None:
        _labels["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_labels, (), 'WINDOW', 'POST_PIXEL')
    from .prompts import prepare
    for c in (SURFCORE_OT_combine_surfaces, SURFCORE_OT_fit_scan, SURFCORE_OT_refit_surfaces):     # wait for their picks
        bpy.utils.register_class(prepare(c))


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_refit_surfaces)
    if _labels.get("handler") is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_labels["handler"], 'WINDOW')
        except ValueError:
            pass
        _labels["handler"] = None
    bpy.utils.unregister_class(SURFCORE_OT_fit_scan)
    bpy.utils.unregister_class(SURFCORE_OT_combine_surfaces)
    _orig_unreg()
