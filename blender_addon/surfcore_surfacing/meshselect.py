# SPDX-License-Identifier: GPL-3.0-or-later
"""Picking on a mesh in the view: the region step of Mesh Subset (Normal Angle, Brush, Lasso, Grow, Invert; also the region
Mesh Smooth works on) and the holes of Mesh Hole Fill, as Alias 2027's help pages describe the tools. `pick_*`, `hole_at` and
`Region` need no window. A picked region is kept as the mesh's face selection (the one Edit Mode shows)."""
import base64
import json
import zlib

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import meshcore as mc

MODES = [("ANGLE", "Normal Angle", "A click picks the connected triangles whose normals turn less than Max Angle from the "
                                   "clicked one's; right-click takes them out"),
         ("BRUSH", "Brush", "Drag over the mesh: the triangles within the Pick Radius; with the right button they go out"),
         ("LASSO", "Lasso", "Click the corners of an area, then Select")]
STEP = {"op": None, "handles": []}


# ---------------------------------------------------------------------------------------- picking (no window needed)

def project(V, matrix, width, height):
    """World points in region pixels (n, 2); points behind the eye become NaN."""
    M = np.array(matrix)
    H = np.column_stack([V, np.ones(len(V))]) @ M.T
    w = np.where(H[:, 3] > 1e-9, H[:, 3], np.nan)
    return np.column_stack([(H[:, 0] / w * 0.5 + 0.5) * width, (H[:, 1] / w * 0.5 + 0.5) * height])


def facing(P2, T):
    """The triangles that turn their front to the viewer."""
    a, b, c = P2[T[:, 0]], P2[T[:, 1]], P2[T[:, 2]]
    with np.errstate(invalid="ignore"):
        return ((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]) > 0.0


def pick_lasso(P2, T, corners, visible=False):
    """The triangles whose middle lies inside the polygon of region points; visible: only those that face the viewer."""
    from .meshtools import _in_polygon
    Q = P2[T].mean(axis=1)
    c = np.asarray(corners, float)
    with np.errstate(invalid="ignore"):
        ok = ((Q >= c.min(axis=0)) & (Q <= c.max(axis=0))).all(axis=1)
    k = np.flatnonzero(ok)
    ok[k] = _in_polygon(Q[k], c)
    return ok & facing(P2, T) if visible else ok


def pick_brush(P2, T, pairs, mouse, radius, seed):
    """The triangles with a corner or their middle within `radius` pixels of the mouse that face the viewer as the one under
    it does (triangle `seed`) and hang together with it."""
    front = facing(P2, T)
    m = np.asarray(mouse, float)
    with np.errstate(invalid="ignore"):
        near = np.linalg.norm(P2 - m, axis=1) <= radius
        ok = near[T].any(axis=1) | (np.linalg.norm(P2[T].mean(axis=1) - m, axis=1) <= radius)
    ok &= front == front[seed]
    ok[seed] = True
    return _hanging(ok, pairs, seed)


def _hanging(ok, pairs, seed):
    """The triangles of the mask `ok` connected to triangle `seed` through it."""
    both = ok[pairs[0]] & ok[pairs[1]]
    k = np.flatnonzero(ok)
    at = np.cumsum(ok) - 1
    lab = mc.joined(len(k), at[pairs[0][both]], at[pairs[1][both]])
    out = np.zeros(len(ok), bool)
    out[k[lab == lab[at[seed]]]] = True
    return out


class Region:
    """A mesh object's triangles and the picked ones among them."""

    def __init__(self, ob):
        self.V, self.T, self.F = mc.arrays(ob)
        self.n = len(ob.data.polygons)
        self.N = mc.normals(self.V, self.T)
        self.pairs = mc.edge_pairs(self.T)[:2] if len(self.T) else (np.zeros(0, np.int64),) * 2
        sel = np.zeros(self.n, bool)
        if self.n:
            ob.data.polygons.foreach_get("select", sel)
        self.mask = sel[self.F] if sel.any() and not sel.all() else np.zeros(len(self.T), bool)

    def seed(self, polygon):
        return int(np.flatnonzero(self.F == polygon)[0])

    def set(self, tris, add=True):
        self.mask = self.mask | tris if add else self.mask & ~tris

    def angle(self, seed, degrees, add=True):
        """Alias' Normal Angle."""
        ok = self.N @ self.N[seed] >= np.cos(np.radians(degrees)) - 1e-12
        ok[seed] = True
        self.set(_hanging(ok, self.pairs, seed), add)

    def grow(self, everything=False):
        if everything and self.mask.any():
            lab = mc.joined(len(self.T), *self.pairs)
            self.mask = np.isin(lab, np.unique(lab[self.mask]))
        else:
            self.mask = mc.grow(self.T, self.mask)

    def invert(self):
        self.mask = ~self.mask

    def faces(self):
        """Mask of the polygons with a picked triangle."""
        out = np.zeros(self.n, bool)
        out[self.F[self.mask]] = True
        return out


def store(ob, faces):
    """Keep a region as the mesh's face selection."""
    me = ob.data
    me.vertices.foreach_set("select", np.zeros(len(me.vertices), bool))
    me.edges.foreach_set("select", np.zeros(len(me.edges), bool))
    me.polygons.foreach_set("select", faces)
    me.update()


def pack(faces):
    return f"{len(faces)}:" + base64.b64encode(zlib.compress(np.packbits(faces).tobytes())).decode()


def unpack(text):
    n, data = text.split(":", 1)
    return np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(data)), np.uint8), count=int(n)).astype(bool)


def part(me, faces):
    """Delete all polygons outside the mask from a mesh, with the edges and vertices only they used."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    gone = [bm.faces[i] for i in np.flatnonzero(~faces).tolist()]
    bmesh.ops.delete(bm, geom=gone, context='FACES')
    bm.to_mesh(me)
    bm.free()
    me.update()


def subset(ob, faces, delete=False, invisible=False):
    """Alias' Mesh Subset: the polygons of the mask become a mesh of their own, `subset`, or go; the picked mesh keeps the rest.
    Returns the new object or None."""
    new = None
    if not delete:
        me = ob.data.copy()
        me.name = "subset"
        part(me, faces)
        me.polygons.foreach_set("select", np.zeros(len(me.polygons), bool))
        new = bpy.data.objects.new("subset", me)
        new.matrix_world = ob.matrix_world.copy()
        for c in ob.users_collection:
            c.objects.link(new)
        new.hide_set(invisible)
    part(ob.data, ~faces)
    return new


def hole_at(outlines, mouse, reach=20.0):
    """Which of the outlines (region points) the mouse means: the smallest one round it, else the nearest within reach."""
    from .meshtools import _dist_to_polygon, _in_polygon
    m = np.array([mouse], float)
    best = None
    for i, P in enumerate(outlines):
        if not np.isfinite(P).all():
            continue
        if _in_polygon(m, P)[0]:
            key = (0, float(np.ptp(P, axis=0).max()))
        else:
            d = float(_dist_to_polygon(m, P)[0])
            if d > reach:
                continue
            key = (1, d)
        if best is None or key < best[0]:
            best = (key, i)
    return best[1] if best else None


# ---------------------------------------------------------------------------------------- the step in the view

def _view(context):
    """The 3D view a step works in, and its window region."""
    area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else \
        next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None) if context.window else None
    return (area, next((r for r in area.regions if r.type == 'WINDOW'), None)) if area is not None else (None, None)


def _layout_buttons(context, region, area, names):
    """[(name, x, y, w, h)] along the bottom right of the view, in rows from the right."""
    s = context.preferences.system.ui_scale
    h, gap = int(24 * s), int(6 * s)
    right = region.width - int(12 * s)
    for r in area.regions:
        if r.type == 'UI' and r.width > 1 and area.spaces.active.show_region_ui:
            right -= r.width
    out, x, y = [], right, int(14 * s)
    for n in reversed(names):
        w = int((14 + 7.2 * len(n)) * s)
        if x - w < 10 and x < right:
            x, y = right, y + h + gap
        out.append((n, x - w, y, w, h))
        x -= w + gap
    return out


def _draw_view():
    op = STEP["op"]
    if op is None:
        return
    try:
        op.draw_3d()
    except ReferenceError:
        STEP["op"] = None


def _draw_pixel():
    op, context = STEP["op"], bpy.context
    try:
        if op is None or context.area != op.area or context.region is None:
            return
        names, on = op.buttons()
    except ReferenceError:
        STEP["op"] = None
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    scale = context.preferences.system.ui_scale
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    op.draw_2d(sh)
    blf.size(0, 11 * scale)
    for label, x, y, w, h in _layout_buttons(context, context.region, op.area, names):
        hi = label in on
        b = batch_for_shader(sh, 'TRIS', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)]})
        sh.bind()
        sh.uniform_float("color", (0.26, 0.6, 0.86, 1.0) if hi else (0.88, 0.88, 0.88, 1.0))
        b.draw(sh)
        tw, th = blf.dimensions(0, label)
        blf.position(0, x + (w - tw) / 2, y + (h - th) / 2 + 1, 0)
        blf.color(0, *((1, 1, 1, 1) if hi else (0.1, 0.1, 0.1, 1)))
        blf.draw(0, label)
    gpu.state.blend_set('NONE')


def _overlay(on):
    if on and not STEP["handles"]:
        add = bpy.types.SpaceView3D.draw_handler_add
        STEP["handles"] = [add(_draw_view, (), 'WINDOW', 'POST_VIEW'), add(_draw_pixel, (), 'WINDOW', 'POST_PIXEL')]
    elif not on:
        for h in STEP["handles"]:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        STEP["handles"] = []


class _Step:
    """The modal part two tools share: start, end, the buttons, the mesh under the mouse. Navigation, Alt and the wheel go
    through to Blender."""

    def begin(self, context):
        self.area, self.region = _view(context)
        if self.region is None or STEP["op"] is not None:
            return {'CANCELLED'}
        self.mesh = ""
        self.hold = None
        ob = context.view_layer.objects.active
        from .meshtools import _meshes
        ms = [o for o in _meshes(context) if len(o.data.polygons)]
        STEP["op"] = self
        _overlay(True)
        if ms:
            self.take(context, ob if ob in ms else ms[-1])
        self.prompt(context)
        context.window_manager.modal_handler_add(self)
        self.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def end(self, context):
        STEP["op"] = None
        _overlay(False)
        context.workspace.status_text_set(None)
        try:
            self.area.tag_redraw()
        except ReferenceError:
            pass

    def hit(self, context, mouse, anything=False):
        """(object, world point, polygon) under the mouse, or None."""
        from bpy_extras import view3d_utils
        rv = self.area.spaces.active.region_3d
        o = view3d_utils.region_2d_to_origin_3d(self.region, rv, mouse)
        d = view3d_utils.region_2d_to_vector_3d(self.region, rv, mouse)
        obs = [bpy.data.objects.get(self.mesh)] if self.mesh and not anything else [
            x for x in context.visible_objects if x.type == 'MESH' and not x.get("sc_display") and "sc_surface" not in x
            and "sc_curve" not in x and len(x.data.polygons)]
        best = None
        for ob in obs:
            if ob is None or abs(ob.matrix_world.determinant()) < 1e-30:
                continue
            Mi = ob.matrix_world.inverted()
            a, b = Mi @ o, (Mi.to_3x3() @ d).normalized()
            if ob.modifiers:
                from mathutils.bvhtree import BVHTree
                me = ob.data
                p, _n, i, _s = BVHTree.FromPolygons([v.co[:] for v in me.vertices],
                                                    [list(f.vertices) for f in me.polygons]).ray_cast(a, b)
                ok = i is not None
            else:
                ok, p, _n, i = ob.ray_cast(a, b)
            if ok and i >= 0:
                w = ob.matrix_world @ p
                t = (w - o).dot(d)
                if best is None or t < best[0]:
                    best = (t, ob, w, i)
        return best[1:] if best else None

    def modal(self, context, event):
        if STEP["op"] is not self:
            return {'CANCELLED'}
        if self.mesh:
            ob = bpy.data.objects.get(self.mesh)
            if ob is None or ob.type != 'MESH':
                self.end(context)
                return {'CANCELLED'}
            now = (len(ob.data.vertices), len(ob.data.polygons), tuple(x for row in ob.matrix_world for x in row))
            if getattr(self, "seen", None) not in (None, (self.mesh, now)):      # undone or changed meanwhile: read it again
                self.take(context, ob)
                self.prompt(context)
            self.seen = (self.mesh, now)
        self.area.tag_redraw()
        if event.type == 'ESC' and event.value == 'PRESS':
            self.end(context)
            return {'CANCELLED'}
        mouse = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        inside = 0 <= mouse[0] < self.region.width and 0 <= mouse[1] < self.region.height
        for r in self.area.regions:                       # sidebar and toolbar lie over the view
            if r.type in {'UI', 'TOOLS', 'HEADER', 'TOOL_HEADER'} and r.width > 1 and r.height > 1 and \
                    0 <= event.mouse_x - r.x < r.width and 0 <= event.mouse_y - r.y < r.height:
                inside = False
        if self.hold is not None:
            return self.drag(context, event, mouse)
        if not inside or event.alt:
            return {'PASS_THROUGH'}
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            names, _on = self.buttons()
            for n, x, y, w, h in _layout_buttons(context, self.region, self.area, names):
                if x <= mouse[0] <= x + w and y <= mouse[1] <= y + h:
                    return self.press(context, n)
        return self.act(context, event, mouse)

    def draw_2d(self, sh):
        pass

    def draw_3d(self):
        pass


class SURFCORE_OT_mesh_subset(_Step, bpy.types.Operator):
    """Mesh Subset: pick triangles of a mesh (Normal Angle, Brush or Lasso), then make them a mesh of their own, `subset`, or
    delete them; in Edit Mode: the selected faces"""
    bl_idname = "surfcore.mesh_subset"
    bl_label = "Mesh Subset"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", default="SUBSET", options={'SKIP_SAVE'}, items=[
        ("SUBSET", "Subset", "The picked triangles become a new mesh, the old one keeps the rest"),
        ("DELETE", "Delete", "The picked triangles go")])
    invisible: BoolProperty(name="Make subsets invisible", default=False)
    target: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    region_data: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return context.mode == 'OBJECT' or ob is not None and ob.type == 'MESH' and ob.mode == 'EDIT'

    def draw(self, context):
        self.layout.prop(self, "action")
        if self.action == "SUBSET":
            self.layout.prop(self, "invisible")

    def invoke(self, context, event):
        if context.mode != 'OBJECT' or self.region_data:
            return self.execute(context)
        return self.begin(context)

    def execute(self, context):
        from .meshtools import _meshes
        if context.mode != 'OBJECT':
            ob = context.active_object
            bpy.ops.object.mode_set(mode='OBJECT')
        else:
            ob = bpy.data.objects.get(self.target) if self.target else next(iter(_meshes(context)), None)
        if ob is None or ob.type != 'MESH':
            self.report({'INFO'}, "Mesh Subset: pick a mesh")
            return {'CANCELLED'}
        n = len(ob.data.polygons)
        faces = np.zeros(n, bool)
        if self.region_data:
            try:
                got = unpack(self.region_data)
            except (ValueError, zlib.error):
                got = faces
            faces = got if len(got) == n else faces
        elif n:
            ob.data.polygons.foreach_get("select", faces)
        k = int(faces.sum())
        if not k or k == n:
            self.report({'INFO'}, "Mesh Subset: " + ("pick a part of the mesh's triangles first" if n else
                                                     f"{ob.name} has no faces"))
            return {'CANCELLED'}
        self.target, self.region_data = ob.name, pack(faces)
        new = subset(ob, faces, self.action == "DELETE", self.invisible)
        for o in context.selected_objects:
            o.select_set(False)
        show = ob if new is None else None if self.invisible else new
        if show is not None:
            show.select_set(True)
            context.view_layer.objects.active = show
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Mesh Subset: {k} of {n} faces " + (f"moved to {new.name}" if new else "deleted"))
        return {'FINISHED'}

    # ---- the step
    def take(self, context, ob):
        self.mesh = ob.name
        self.r = Region(ob)
        self.corners, self.batch, self.mouse = [], None, None

    def prompt(self, context):
        what = {"ANGLE": "click: connected triangles within Max Angle; right-click takes them out",
                "BRUSH": "drag over the mesh; with the right button triangles go out; [ ] change the Pick Radius",
                "LASSO": "click the corners of an area, then Select (Enter)"}[context.scene.surfcore_meshpick_mode]
        context.workspace.status_text_set("Mesh Subset: " + (f"{what}; then Subset or Delete (Esc ends)" if self.mesh else
                                                             "select a mesh"))

    def buttons(self):
        mode = bpy.context.scene.surfcore_meshpick_mode
        names = ["Normal Angle", "Brush", "Lasso"] + (["Select"] if mode == "LASSO" else [])
        return names + ["Grow Once", "Grow All", "Invert", "Clear", "Keep Region", "Subset", "Delete"], \
            {{"ANGLE": "Normal Angle", "BRUSH": "Brush", "LASSO": "Lasso"}[mode], "Subset"}

    def press(self, context, name):
        modes = {"Normal Angle": "ANGLE", "Brush": "BRUSH", "Lasso": "LASSO"}
        if name in modes:
            context.scene.surfcore_meshpick_mode = modes[name]
            self.corners = []
            self.prompt(context)
            return {'RUNNING_MODAL'}
        if not self.mesh:
            return {'RUNNING_MODAL'}
        if name == "Select":
            self.lasso(context)
        elif name in {"Grow Once", "Grow All"}:
            self.r.grow(name == "Grow All")
        elif name == "Invert":
            self.r.invert()
        elif name == "Clear":
            self.r.mask[:] = False
        else:
            faces = self.r.faces()
            if name != "Keep Region" and (not faces.any() or faces.all()):
                self.report({'INFO'}, "Mesh Subset: pick a part of the mesh's triangles first")
                return {'RUNNING_MODAL'}
            ob = bpy.data.objects[self.mesh]
            self.end(context)
            if name == "Keep Region":
                store(ob, faces)
                self.report({'INFO'}, f"{int(faces.sum())} faces of {ob.name} stay picked: Mesh Smooth works on them only")
                return {'FINISHED'}
            self.action = name.upper()
            self.target, self.region_data = ob.name, pack(faces)
            return self.execute(context)
        self.batch = None
        return {'RUNNING_MODAL'}

    def flat(self):
        """The vertices in region pixels, computed again when the view has moved."""
        rv = self.area.spaces.active.region_3d
        key = tuple(x for row in rv.perspective_matrix for x in row) + (self.region.width, self.region.height)
        if getattr(self, "key", None) != (self.mesh, key):
            self.key = (self.mesh, key)
            self.P2 = project(self.r.V, rv.perspective_matrix, self.region.width, self.region.height)
        return self.P2

    def lasso(self, context):
        if len(self.corners) >= 3:
            self.r.set(pick_lasso(self.flat(), self.r.T, self.corners, context.scene.surfcore_meshpick_visible))
        self.corners = []
        self.batch = None

    def brush(self, context, mouse, add):
        h = self.hit(context, mouse)
        if h is not None:
            self.r.set(pick_brush(self.flat(), self.r.T, self.r.pairs, mouse, context.scene.surfcore_meshpick_radius,
                                  self.r.seed(h[2])), add)
            self.batch = None

    def act(self, context, event, mouse):
        self.mouse = mouse
        sc = context.scene
        press = event.value == 'PRESS'
        if not self.mesh:
            if event.type == 'LEFTMOUSE' and press:
                h = self.hit(context, mouse, True)
                if h is not None:
                    self.take(context, h[0])
                    self.prompt(context)
                return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if event.type in {'RET', 'NUMPAD_ENTER'} and press:
            return self.press(context, "Select" if self.corners else "Subset")
        if event.type in {'LEFT_BRACKET', 'RIGHT_BRACKET'} and press and sc.surfcore_meshpick_mode == "BRUSH":
            sc.surfcore_meshpick_radius = max(1, round(sc.surfcore_meshpick_radius * (0.8 if event.type == 'LEFT_BRACKET' else 1.25)))
            return {'RUNNING_MODAL'}
        if event.type not in {'LEFTMOUSE', 'RIGHTMOUSE'}:
            return {'PASS_THROUGH'}
        if not press:
            return {'RUNNING_MODAL'}
        add = event.type == 'LEFTMOUSE'
        if sc.surfcore_meshpick_mode == "LASSO":
            if add:
                self.corners.append(mouse)
            elif self.corners:
                self.corners.pop()
        elif sc.surfcore_meshpick_mode == "BRUSH":
            self.hold = event.type
            self.brush(context, mouse, add)
        else:
            h = self.hit(context, mouse)
            if h is not None:
                self.r.angle(self.r.seed(h[2]), np.degrees(sc.surfcore_meshpick_angle), add)
                self.batch = None
        return {'RUNNING_MODAL'}

    def drag(self, context, event, mouse):
        self.mouse = mouse
        if event.type == self.hold and event.value == 'RELEASE':
            self.hold = None
        elif event.type == 'MOUSEMOVE':
            self.brush(context, mouse, self.hold == 'LEFTMOUSE')
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        if not self.mesh or not self.r.mask.any():
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        if self.batch is None:
            r = self.r
            lift = 1e-4 * float(np.ptp(r.V, axis=0).max())
            X = (r.V[r.T[r.mask]] + lift * r.N[r.mask][:, None]).reshape(-1, 3).astype(np.float32)
            self.batch = batch_for_shader(sh, 'TRIS', {"pos": X})
        gpu.state.depth_test_set('LESS_EQUAL')
        gpu.state.blend_set('ALPHA')
        sh.bind()
        sh.uniform_float("color", (0.15, 0.4, 1.0, 0.55))
        self.batch.draw(sh)
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')

    def draw_2d(self, sh):
        from gpu_extras.batch import batch_for_shader
        if not self.mesh:
            return
        sc = bpy.context.scene
        line = None
        if sc.surfcore_meshpick_mode == "BRUSH" and self.mouse is not None:
            r = sc.surfcore_meshpick_radius
            line = [(self.mouse[0] + r * np.cos(t), self.mouse[1] + r * np.sin(t)) for t in np.linspace(0.0, 2.0 * np.pi, 49)]
        elif self.corners:
            line = list(self.corners) + ([self.mouse] if self.mouse is not None else []) + [self.corners[0]]
        if line and len(line) > 1:
            b = batch_for_shader(sh, 'LINE_STRIP', {"pos": line})
            sh.bind()
            sh.uniform_float("color", (0.15, 0.4, 1.0, 1.0))
            b.draw(sh)


class SURFCORE_OT_mesh_hole_click(_Step, bpy.types.Operator):
    """Mesh Hole Fill, clicking the holes: every click closes the hole under the mouse; Fill All closes the rest"""
    bl_idname = "surfcore.mesh_hole_click"
    bl_label = "Mesh Hole Fill"
    bl_options = {'INTERNAL'}
    quality: StringProperty(default="FAIRED")
    max_sides: IntProperty(default=150)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        return self.begin(context)

    def take(self, context, ob):
        from . import meshholes as mh
        self.mesh = ob.name
        V, T, _F = mc.arrays(ob)
        self.V, self.borders = V, [b for b in mh.borders(V, T) if not b.outer]

    def prompt(self, context):
        context.workspace.status_text_set(
            f"Mesh Hole Fill: {len(self.borders)} hole(s): click the ones to fill, or Fill All (Enter or Esc ends)" if self.mesh else
            "Mesh Hole Fill: select a mesh")

    def buttons(self):
        return ["Fill All", "Done"], {"Fill All"}

    def fill(self, context, points):
        ob = bpy.data.objects[self.mesh]
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        bpy.ops.surfcore.mesh_hole_fill('EXEC_DEFAULT', quality=self.quality, max_sides=self.max_sides, points=points)
        bpy.ops.ed.undo_push(message="Mesh Hole Fill")
        self.take(context, ob)
        self.prompt(context)

    def press(self, context, name):
        if self.mesh and name == "Fill All" and self.borders:
            self.fill(context, "")
        self.end(context)
        return {'FINISHED'}

    def drag(self, context, event, mouse):
        self.hold = None
        return {'RUNNING_MODAL'}

    def act(self, context, event, mouse):
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self.press(context, "Done")
        if event.type != 'LEFTMOUSE':
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if not self.mesh:
            h = self.hit(context, mouse, True)
            if h is not None:
                self.take(context, h[0])
                self.prompt(context)
            return {'RUNNING_MODAL'}
        rv = self.area.spaces.active.region_3d
        k = hole_at([project(self.V[b.verts], rv.perspective_matrix, self.region.width, self.region.height)
                     for b in self.borders], mouse)
        if k is not None:
            self.fill(context, json.dumps([self.V[self.borders[k].verts[0]].tolist()]))
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        if not self.mesh or not self.borders:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        X = np.concatenate([np.stack([self.V[b.verts], self.V[np.roll(b.verts, -1)]], axis=1).reshape(-1, 3)
                            for b in self.borders])
        gpu.state.depth_test_set('NONE')
        sh.bind()
        sh.uniform_float("color", (0.1, 0.9, 0.2, 1.0))
        batch_for_shader(sh, 'LINES', {"pos": X.astype(np.float32)}).draw(sh)


def draw_control(layout, context):
    """The options of the running region step at the top of the sidebar (Alias' control window)."""
    if not isinstance(STEP["op"], SURFCORE_OT_mesh_subset):
        return
    s = context.scene
    box = layout.box()
    box.label(text="Mesh Subset Control", icon='RESTRICT_SELECT_OFF')
    box.prop(s, "surfcore_meshpick_mode", text="")
    box.prop(s, {"ANGLE": "surfcore_meshpick_angle", "BRUSH": "surfcore_meshpick_radius",
                 "LASSO": "surfcore_meshpick_visible"}[s.surfcore_meshpick_mode])


def _mode_changed(self, context):
    if isinstance(STEP["op"], SURFCORE_OT_mesh_subset):
        STEP["op"].prompt(context)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """Another file is loaded: the modal operators are gone, the next ones can start."""
    from .meshtools import CUTSTEP, _step_overlay
    STEP["op"] = CUTSTEP["op"] = None
    _overlay(False)
    _step_overlay(False)


CLASSES = (SURFCORE_OT_mesh_subset, SURFCORE_OT_mesh_hole_click)


def register():
    bpy.app.handlers.load_pre.append(_on_load)
    for c in CLASSES:
        bpy.utils.register_class(c)
    S = bpy.types.Scene
    S.surfcore_meshpick_mode = EnumProperty(name="Selection Mode", items=MODES, default="ANGLE", update=_mode_changed)
    S.surfcore_meshpick_angle = FloatProperty(name="Max Angle to normal", default=float(np.radians(3.0)), min=0.0, max=float(np.pi),
                                              subtype='ANGLE', description="Alias: 3 degrees")
    S.surfcore_meshpick_radius = IntProperty(name="Pick Radius", default=25, min=1, max=1000, subtype='PIXEL',
                                             description="Alias: 25 pixels")
    S.surfcore_meshpick_visible = BoolProperty(name="Select Visible Only", default=False,
                                               description="Only the triangles that face the viewer")


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    STEP["op"] = None
    _overlay(False)
    for p in ("mode", "angle", "radius", "visible"):
        if hasattr(bpy.types.Scene, "surfcore_meshpick_" + p):
            delattr(bpy.types.Scene, "surfcore_meshpick_" + p)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
