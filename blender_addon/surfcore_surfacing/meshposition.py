# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh Positioning: a scanned mesh moved onto destination meshes or surfaces (Alias 2027's help page: Transform Mode,
Translate Direction, Rotational Axis, pivot constraints, Feature Points, deviation statistics). `position_mesh` and
`fit_points` need no window; the points are clicked in the view in the step `SURFCORE_OT_mesh_position_points`."""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, BoolVectorProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from .meshselect import _RegionStep, _Step, start_in_view, store


def region_verts(me):
    """Vertex indices of the faces selected in the mesh (Edit Mode, or Mesh Subset's Keep Region), or all of them."""
    n = len(me.polygons)
    sel = np.zeros(n, bool)
    if n:
        me.polygons.foreach_get("select", sel)
    if not sel.any() or sel.all():
        return np.arange(len(me.vertices))
    start, total = np.zeros(n, np.int64), np.zeros(n, np.int64)
    me.polygons.foreach_get("loop_start", start)
    me.polygons.foreach_get("loop_total", total)
    vi = np.zeros(len(me.loops), np.int64)
    me.loops.foreach_get("vertex_index", vi)
    used = np.zeros(len(me.vertices), bool)
    used[vi[np.repeat(sel, total)]] = True            # (polygons lie one after the other in the loops)
    return np.flatnonzero(used)


def target_tree(obs):
    """BVH tree (world space) of the destinations: each mesh's selected faces (all when none), a surface's display."""
    from mathutils.bvhtree import BVHTree
    from . import display_child, is_surface
    V, F = [], []
    for ob in obs:
        src = display_child(ob) if is_surface(ob) else ob
        if src is None or src.type != 'MESH':
            raise ValueError(f"{ob.name} is not a mesh or a surface")
        me = src.data
        if not len(me.polygons):
            raise ValueError(f"{ob.name} has no faces")
        sel = [p for p in me.polygons if p.select]
        polys = sel if sel and len(sel) < len(me.polygons) and src is ob else me.polygons
        n, M = len(V), src.matrix_world
        V += [M @ v.co for v in me.vertices]
        F += [tuple(n + i for i in p.vertices) for p in polys]
    return BVHTree.FromPolygons(V, F)


def _axes(free):
    return np.eye(3)[:, [i for i, f in enumerate(free) if f]]


def _deviations(P, tree):
    """Closest point, normal there and distance for every point; found mask."""
    from mathutils import Vector
    Q, N, ok = np.zeros_like(P), np.zeros_like(P), np.ones(len(P), bool)
    for i, p in enumerate(P):
        loc, nrm, _f, _d = tree.find_nearest(Vector(p))
        if loc is None:
            ok[i] = False
        else:
            Q[i], N[i] = loc, nrm
    return Q, N, np.linalg.norm(P - Q, axis=1), ok


FAR = 3.0               # Closest points: pairs farther apart than this many median distances do not count. Fitted to Alias 2027.1's second and
#                         third Go on one scan; a second scan with 24 % of its points lifted ruled out 2.4 x the mean (0.15 mm off at the
#                         first Go, so not Alias' exact rule), alias_check/MESH_TOOLS_2027.md


def position_mesh(src, tree, iterations=5, cull_dist=2.0, cull_angle=30.0, translate=(True, True, True),
                  rotate=(True, True, True), pivot=None, samples_pct=None, acceptable=0.0, closest=False):
    """The rigid move (a world matrix) that brings mesh object `src` (its selected faces' vertices, or all) onto the tree,
    point-to-plane ICP: each iteration pairs the samples with their closest destination points, drops pairs further than
    cull_dist x the mean distance and pairs whose normals differ by more than cull_angle (0 turns a cull off), and solves the
    small move; locked axes stay. `pivot`: None, one world point (the rotation's centre) or two (its axis), then nothing is
    translated. `samples_pct`: percent of the vertices (None: up to 3000 of them). It ends early when the mean distance is
    below `acceptable` (with `closest` the mean of the pairs that count). `closest`: Alias 2027.1's way
    (alias_check/MESH_TOOLS_2027.md): the move that brings the points nearest to their closest points, at least one step, without the
    pairs farther apart than FAR x the median distance. Returns (matrix, (mean distance before, mean, standard deviation, maximum
    after), pairs used)."""
    from mathutils import Matrix, Vector
    me = src.data
    idx = region_verts(me)
    if not len(me.polygons):
        raise ValueError(f"{src.name} has no faces")
    n = min(len(idx), 3000 if samples_pct is None else max(12, int(math.ceil(samples_pct / 100.0 * len(idx)))))
    if n < len(idx):
        idx = np.random.default_rng(1).choice(idx, n, replace=False)
    co = np.zeros(3 * len(me.vertices))
    me.vertices.foreach_get("co", co)
    M = np.array(src.matrix_world)
    P0 = co.reshape(-1, 3)[idx] @ M[:3, :3].T + M[:3, 3]
    if len(me.polygons):
        me.vertices.foreach_get("normal", co)
    N0 = co.reshape(-1, 3)[idx] @ np.linalg.pinv(M[:3, :3])
    N0 /= np.maximum(np.linalg.norm(N0, axis=1), 1e-300)[:, None]
    turn, move = _axes(rotate), _axes(translate)
    c = P0.mean(axis=0)
    if pivot is not None and len(pivot):
        c, move = np.array(pivot[0], float), np.zeros((3, 0))
        if len(pivot) > 1:
            a = np.array(pivot[1], float) - c
            if np.linalg.norm(a) > 0.0:
                turn = (a / np.linalg.norm(a))[:, None]
    total = np.eye(4)
    cos_cut = math.cos(math.radians(cull_angle)) if cull_angle > 0 else -2.0
    k = turn.shape[1]
    before, used = None, 0
    for it in range(max(1, iterations) + 1):
        P, N = P0 @ total[:3, :3].T + total[:3, 3], N0 @ total[:3, :3].T
        Q, NQ, d, ok = _deviations(P, tree)
        if not ok.any():
            raise ValueError("the destination has no faces")
        mean = float(d[ok].mean())
        before = mean if before is None else before
        keep = ok.copy()
        if closest:                 # (unless nearly all that is left lies on it already: a box slid along its faces)
            near = ok & (d <= FAR * float(np.median(d[ok])))
            if d[near].mean() > 0.01 * mean:
                keep = near
        # Alias goes one step also where the pairs left out keep the mean of all above the Acceptable Distance
        enough = float(d[keep].mean()) <= acceptable and it > 0 if closest else mean <= acceptable
        if it == max(1, iterations) or enough or k + move.shape[1] == 0:
            break                                       # the last pass only measures
        if cull_dist > 0 and mean > 0:
            keep &= d <= cull_dist * mean
        if cull_angle > 0:
            keep &= np.abs((N * NQ).sum(axis=1)) >= cos_cut
        used = int(keep.sum())
        if used < 6:
            break
        at = c if pivot is not None and len(pivot) else total[:3, :3] @ c + total[:3, 3]
        p, q, nq = P[keep], Q[keep], NQ[keep]
        if closest and k == move.shape[1] == 3:              # (free: the exact turn)
            a, b = p.mean(axis=0), q.mean(axis=0)
            U, _s, Vt = np.linalg.svd((p - a).T @ (q - b))
            step = np.eye(4)
            step[:3, :3] = Vt.T @ np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0]) @ U.T
            step[:3, 3] = b - step[:3, :3] @ a
            total = step @ total
            continue
        if closest:
            nq = np.repeat(np.eye(3), len(p), axis=0)
            p, q = np.tile(p, (3, 1)), np.tile(q, (3, 1))
        A = np.hstack([np.cross(p - at, nq) @ turn, nq @ move])
        x = np.linalg.lstsq(A, ((q - p) * nq).sum(axis=1), rcond=None)[0]
        w, t = turn @ x[:k], move @ x[k:]
        ang = float(np.linalg.norm(w))
        R = np.array(Matrix.Rotation(ang, 3, Vector(w / ang))) if ang > 1e-15 else np.eye(3)
        step = np.eye(4)
        step[:3, :3], step[:3, 3] = R, at + t - R @ at
        total = step @ total
    return Matrix(total.tolist()), (before, mean, float(d[ok].std()), float(d[ok].max())), used


def fit_points(A, B):
    """Feature Points: the rigid move (4 x 4) that brings points A onto B in the least-squares sense, point N on point N; with
    one pair a shift only, with two or with points in a line the smallest turn that fits."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    n = min(len(A), len(B))
    if not n:
        raise ValueError("click points on the mesh and on the destination")
    A, B = A[:n], B[:n]
    a, b = A.mean(axis=0), B.mean(axis=0)
    H = (A - a).T @ (B - b)
    U, s, Vt = np.linalg.svd(H)
    R = np.eye(3)
    if s[0] > 1e-300 and s[1] > 1e-9 * s[0]:
        R = Vt.T @ np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
    elif s[0] > 1e-300:                                # all in a line: the shortest turn of one line onto the other
        u, v = U[:, 0], Vt[0]
        w, cosine = np.cross(u, v), float(u @ v)
        K = np.array([[0.0, -w[2], w[1]], [w[2], 0.0, -w[0]], [-w[1], w[0], 0.0]])
        if cosine > -1.0 + 1e-12:
            R = np.eye(3) + K + K @ K / (1.0 + cosine)
        else:
            e = np.linalg.svd(u[None])[2][1]
            R = 2.0 * np.outer(e, e) - np.eye(3)
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, b - R @ a
    return M


def picked_scan(context):
    """(scan, destinations): the first picked mesh, then every other picked mesh and surface."""
    from . import is_surface
    from .meshtools import _meshes
    from .surftools import _pick_order
    order = {n: i for i, n in enumerate(_pick_order)}
    act = context.view_layer.objects.active
    obs = _meshes(context) + [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
    obs.sort(key=lambda o: (o == act, order.get(o.name, -1)))
    scan = next((o for o in obs if o.type == 'MESH' and not is_surface(o)), None)
    return scan, [o for o in obs if o is not scan]


class SURFCORE_OT_mesh_positioning(bpy.types.Operator):
    """Mesh Positioning: move a scanned mesh onto destination meshes or surfaces where they match: pick the scan, then the
    destinations. Faces selected on a mesh (Edit Mode, or Mesh Subset > Keep Region) limit the matching regions"""
    bl_idname = "surfcore.mesh_positioning"
    bl_label = "Mesh Positioning"
    bl_options = {'REGISTER', 'UNDO'}
    method: EnumProperty(name="Position by", default="MATCH", items=[
        ("MATCH", "Match", "The whole scan or its selected regions, to the closest places of the destination"),
        ("REGION", "Match Region", "Pick the regions of the scan that match, in the view (Lasso, Brush, Normal Angle); then Go"),
        ("POINTS", "Points", "Click matching points (Feature Points) or a pivot in the view")])
    transform_mode: EnumProperty(name="Transform Mode", default="BOTH", items=[
        ("BOTH", "Translate and Rotate", ""), ("TRANSLATE", "Translate Only", ""), ("ROTATE", "Rotate Only", "")])
    translate: BoolVectorProperty(name="Translate Direction", size=3, default=(True, True, True), subtype='XYZ')
    rotation_axis: EnumProperty(name="Rotational Axis", default="FREE", items=[
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""), ("FREE", "Free", "Round all three axes")])
    fit: EnumProperty(name="Fit", default="CLOSEST", items=[
        ("CLOSEST", "Closest points", "Alias: steps onto the closest places until the average deviation is below the Acceptable Distance; "
                                      "run it again to go on"),
        ("PLANE", "Tangent planes", "Goes all the way in a few iterations, also along the surface, and can leave places that do not "
                                    "match out (Cull)")])
    iterations: IntProperty(name="Iterations", default=5, min=1, max=200, description="Alias: 5")
    acceptable: FloatProperty(name="Acceptable Distance", default=0.001, min=0.0, unit='LENGTH', precision=4,
                              description="Closest points: ends after the first step that brings the average deviation below it "
                                          "(Alias: 1 mm); smaller goes on")
    sampling: EnumProperty(name="Sample density", default="AUTO", items=[
        ("AUTO", "Automatic", "Up to 3000 vertices"), ("PERCENT", "By percentage", "")])
    sampling_percent: FloatProperty(name="Percentage of vertices", default=1.0, min=0.01, max=100.0, subtype='PERCENTAGE',
                                    description="Share of the region's vertices used (Alias: 1)")
    cull_by_distance: BoolProperty(name="Cull by Mean Distance", default=True)
    cull_distance_factor: FloatProperty(name="Mean Distance Factor", default=2.0, min=1.0, max=100.0,
                                        description="Pairs further apart than this times the mean are left out (Alias: 2)")
    cull_by_angle: BoolProperty(name="Cull by Normal Angle", default=True)
    cull_angle: FloatProperty(name="Normal Angle", default=30.0, min=0.1, max=180.0,
                              description="Pairs whose normals differ by more are left out (Alias: 30 degrees)")
    show_map: BoolProperty(name="Show Deviation Map", default=False,
                           description="Colours: the scan's distance from the destinations (Deviation Map with "
                                       "Auto Ramp; its settings are at the top of the sidebar)")
    map_region: BoolProperty(name="Calculate map over selected region", default=False,
                             description="Only the scan's selected regions are measured and coloured, the rest is grey")
    points: StringProperty(options={'HIDDEN', 'SKIP_SAVE'},
                           description="JSON: {mesh, dest: matching world points} or {pivot: one or two world points}")
    region_done: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})        # Match Region: the faces are picked

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "method")
        col.prop(self, "transform_mode")
        if self.transform_mode != "ROTATE":
            col.row().prop(self, "translate", toggle=True)
        if self.transform_mode != "TRANSLATE":
            col.prop(self, "rotation_axis")
        col.prop(self, "fit")
        col.prop(self, "iterations")
        if self.fit == "CLOSEST":
            col.prop(self, "acceptable")
        col.prop(self, "sampling")
        if self.sampling == "PERCENT":
            col.prop(self, "sampling_percent")
        for a, b in (("cull_by_distance", "cull_distance_factor"), ("cull_by_angle", "cull_angle")) if self.fit == "PLANE" else ():
            row = col.row()
            row.prop(self, a)
            sub = row.row()
            sub.enabled = getattr(self, a)
            sub.prop(self, b, text="")
        col.prop(self, "show_map")
        if self.show_map:
            col.prop(self, "map_region")

    def execute(self, context):
        from mathutils import Matrix
        from .meshtools import _mm
        src, dests = picked_scan(context)
        if src is None or not dests:
            self.report({'INFO'}, "Mesh Positioning: pick the scanned mesh, then the destination meshes or surfaces")
            return {'CANCELLED'}
        pts = json.loads(self.points) if self.points else {}
        if self.method == "POINTS" and not pts and start_in_view(
                bpy.ops.surfcore.mesh_position_points, scan=src.name, dests=json.dumps([o.name for o in dests])):
            return {'FINISHED'}
        if self.method == "REGION" and not pts and not self.region_done and start_in_view(
                bpy.ops.surfcore.mesh_position_region, scan=src.name, dests=json.dumps([o.name for o in dests])):
            return {'FINISHED'}
        pivot = pts.get("pivot") or None
        mode = "ROTATE" if pivot else self.transform_mode             # Alias sets Rotate Only with a pivot
        turn = mode != "TRANSLATE"
        near = self.fit == "CLOSEST"
        k = _mm(context, 1.0)
        old = src.matrix_world.copy()
        try:
            tree = target_tree(dests)
            move = Matrix.Identity(4)
            if pts.get("mesh") or pts.get("dest"):
                move = Matrix(fit_points(pts.get("mesh", []), pts.get("dest", [])).tolist())
            src.matrix_world = move @ old
            M, (a, mean, dev, top), used = position_mesh(
                src, tree, 1 if pts.get("mesh") else self.iterations,
                self.cull_distance_factor if self.cull_by_distance and not near else 0.0,
                self.cull_angle if self.cull_by_angle and not near else 0.0,
                tuple(self.translate) if mode != "ROTATE" and not pts.get("mesh") else (False,) * 3,
                tuple(self.rotation_axis in {"FREE", x} and turn and not pts.get("mesh") for x in "XYZ"), pivot,
                self.sampling_percent if self.sampling == "PERCENT" else None, self.acceptable if near else 0.0, near)
        except ValueError as e:
            src.matrix_world = old                        # (the points had moved it already)
            self.report({'WARNING'}, f"Mesh Positioning: {e}")
            return {'CANCELLED'}
        src.matrix_world = M @ src.matrix_world
        context.view_layer.update()
        if self.show_map:
            from . import devmap
            devmap.show(context.scene, [src.name], [o.name for o in dests], self.map_region)
        far = mean > 1.5 * a and not pts.get("mesh")
        self.report({'WARNING' if far else 'INFO'}, f"Mesh Positioning: {src.name}: " + (
            "no match found from here, set it roughly first (Position by: Points). " if far else "") + f"Deviation Average {a * k:.4f} -> {mean * k:.4f} mm, Standard "
                              f"Deviation {dev * k:.4f}, Maximum {top * k:.4f}" +
                              (f" ({min(len(pts['mesh']), len(pts.get('dest', [])))} point pairs)" if pts.get("mesh") else
                               f" ({used} pairs)"))
        return {'FINISHED'}


class SURFCORE_OT_mesh_position_points(_Step, bpy.types.Operator):
    """Mesh Positioning, the points: click matching points on the scan and on the destination, or a pivot, then Go"""
    bl_idname = "surfcore.mesh_position_points"
    bl_label = "Mesh Positioning"
    bl_options = {'INTERNAL'}
    scan: StringProperty()
    dests: StringProperty()

    def invoke(self, context, event):
        self.stage, self.pts = "mesh", {"mesh": [], "dest": [], "pivot": []}
        return self.begin(context)

    def take(self, context, ob):
        self.mesh = self.scan

    def prompt(self, context):
        context.workspace.status_text_set("Mesh Positioning: " + {
            "mesh": "click points on the scan, in order; then Points On Destination",
            "dest": "click the matching points on the destination, in the same order; then Go",
            "pivot": "click one point on the scan (the pivot) or two (the axis); then Go"}[self.stage] + " (Esc ends)")

    def buttons(self):
        return ["Points On Mesh", "Points On Destination", "Add Pivot Constraints", "Clear Input", "Go", "Done"], \
            {{"mesh": "Points On Mesh", "dest": "Points On Destination", "pivot": "Add Pivot Constraints"}[self.stage], "Go"}

    def press(self, context, name):
        stages = {"Points On Mesh": "mesh", "Points On Destination": "dest", "Add Pivot Constraints": "pivot"}
        if name in stages:
            self.stage = stages[name]
            self.pts = {k: v for k, v in self.pts.items()}
            if self.stage == "pivot":
                self.pts["mesh"], self.pts["dest"] = [], []
            else:
                self.pts["pivot"] = []
        elif name == "Clear Input":
            self.pts = {"mesh": [], "dest": [], "pivot": []}
        elif name == "Go":
            self.go(context)
        else:
            self.end(context)
            return {'FINISHED'}
        self.prompt(context)
        return {'RUNNING_MODAL'}

    def go(self, context):
        src = bpy.data.objects.get(self.scan)
        obs = [bpy.data.objects.get(n) for n in json.loads(self.dests)]
        obs = [o for o in obs if o is not None]
        if src is None or not obs or not (self.pts["pivot"] or self.pts["mesh"] and self.pts["dest"]):
            self.report({'INFO'}, "Mesh Positioning: click points on both, or a pivot, first")
            return
        from .prompts import _repick
        _repick(context, [src] + obs)
        before = src.matrix_world.copy()
        bpy.ops.surfcore.mesh_positioning('EXEC_DEFAULT', points=json.dumps({k: v for k, v in self.pts.items() if v}))
        bpy.ops.ed.undo_push(message="Mesh Positioning")
        move = src.matrix_world @ before.inverted()             # the points on the scan go along
        from mathutils import Vector
        self.pts["mesh"] = [list(move @ Vector(p)) for p in self.pts["mesh"]]

    def drag(self, context, event, mouse):
        self.hold = None
        return {'RUNNING_MODAL'}

    def act(self, context, event, mouse):
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self.press(context, "Go")
        if event.type != 'LEFTMOUSE':
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        p = self.point(context, mouse)
        if p is not None:
            self.pts[self.stage] = (self.pts[self.stage] + [p])[-2 if self.stage == "pivot" else 0:]
        return {'RUNNING_MODAL'}

    def point(self, context, mouse):
        """World point on the scan or on a destination under the mouse."""
        if self.stage != "dest":
            h = self.hit(context, mouse)
            return None if h is None else list(h[1])
        from . import viewmath as view3d_utils
        rv = self.area.spaces.active.region_3d
        tree = target_tree([o for o in (bpy.data.objects.get(n) for n in json.loads(self.dests)) if o is not None])
        loc = tree.ray_cast(view3d_utils.region_2d_to_origin_3d(self.region, rv, mouse),
                            view3d_utils.region_2d_to_vector_3d(self.region, rv, mouse))[0]
        return None if loc is None else list(loc)

    def draw_2d(self, sh):
        import blf
        from . import viewmath as view3d_utils
        from gpu_extras.batch import batch_for_shader
        scale = bpy.context.preferences.system.ui_scale
        rv = self.area.spaces.active.region_3d
        for key, colour in (("mesh", (1.0, 1.0, 1.0, 1.0)), ("dest", (0.8, 0.4, 1.0, 1.0)), ("pivot", (1.0, 0.8, 0.1, 1.0))):
            for i, p in enumerate(self.pts[key]):
                q = view3d_utils.location_3d_to_region_2d(self.region, rv, p)
                if q is None:
                    continue
                r = 4 * scale
                b = batch_for_shader(sh, 'TRI_FAN', {"pos": [(q[0] - r, q[1] - r), (q[0] + r, q[1] - r), (q[0] + r, q[1] + r),
                                                             (q[0] - r, q[1] + r)]})
                sh.bind()
                sh.uniform_float("color", colour)
                b.draw(sh)
                blf.size(0, 12 * scale)
                blf.position(0, q[0] + 7 * scale, q[1] + 4 * scale, 0)
                blf.color(0, *colour)
                blf.draw(0, str(i + 1))


class SURFCORE_OT_mesh_position_region(_RegionStep, bpy.types.Operator):
    """Mesh Positioning, Match Region: pick the regions of the scan that have a counterpart on the destinations, then Go"""
    bl_idname = "surfcore.mesh_position_region"
    bl_label = "Mesh Positioning"
    bl_options = {'INTERNAL'}
    TITLE, GO, MODES = "Mesh Positioning", ("Go",), ("LASSO", "BRUSH", "ANGLE")
    scan: StringProperty()
    dests: StringProperty()

    def invoke(self, context, event):
        return self.begin(context)

    def take(self, context, ob):
        _RegionStep.take(self, context, bpy.data.objects[self.scan])

    def go(self, context, name):
        src = bpy.data.objects[self.mesh]
        faces = self.r.faces()
        obs = [o for o in (bpy.data.objects.get(n) for n in json.loads(self.dests)) if o is not None]
        self.end(context)
        store(src, faces if faces.any() else np.ones(len(faces), bool))        # nothing picked: the whole mesh, as Alias
        from .prompts import _repick
        _repick(context, [src] + obs)
        bpy.ops.surfcore.mesh_positioning('EXEC_DEFAULT', method='REGION', region_done=True)
        bpy.ops.ed.undo_push(message="Mesh Positioning")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mesh_positioning, SURFCORE_OT_mesh_position_points, SURFCORE_OT_mesh_position_region)
