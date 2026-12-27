# SPDX-License-Identifier: GPL-3.0-or-later
"""Picking on a mesh in the view: the region step of Mesh Subset and Surface From Mesh (Normal Angle, Curvature, Brush, Lasso,
Grow, Invert, Hide; also the region Mesh Smooth works on), the holes of Mesh Hole Fill and the borders of Mesh Stitch, as Alias 2027's help pages describe the tools. `pick_*`, `hole_at` and
`Region` need no window. A picked region is kept as the mesh's face selection (the one Edit Mode shows)."""
import base64
import json
import zlib

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import meshcore as mc
from .renames import here

MODES = [("ANGLE", "Normal Angle", "A click picks the connected triangles whose normals turn less than Max Angle from the "
                                   "clicked one's; right-click takes them out"),
         ("CURVATURE", "Curvature", "The mesh is green where its radius is at least the Minimum Radius Limit: a click picks the "
                                    "connected green triangles, a right-click takes them out (Surface From Mesh)"),
         ("BRUSH", "Brush", "Drag over the mesh: the visible triangles that lie whole within the Pick Radius, and the one under the "
                             "mouse; with the right button they go out"),
         ("LASSO", "Lasso", "Click the corners of an area, the first one again closes it; drag corners; then Select: the triangles that "
                             "lie whole in it")]
STEP = {"op": None, "handles": []}
CORNER = 10.0           # a click this near (pixels) takes a corner of the lasso (Surfcore's own value)


# ---------------------------------------------------------------------------------------- picking (no window needed)

def project(V, matrix, width, height):
    """World points in region pixels (n, 2); points behind the eye become NaN."""
    M = np.array(matrix)
    H = np.column_stack([V, np.ones(len(V))]) @ M.T
    w = np.where(H[:, 3] > 1e-9, H[:, 3], np.nan)
    return np.column_stack([(H[:, 0] / w * 0.5 + 0.5) * width, (H[:, 1] / w * 0.5 + 0.5) * height])


def uncovered(V, T, tree, which, eye, parallel=False):
    """Which of the triangles `which` (numbers) the viewer sees: nothing of the mesh lies before their middle. `tree`: (meshcore.Tree,
    the numbers of its triangles), `eye`: the viewer's place, or with `parallel` the direction to it. Surfcore's own test: Alias was
    only seen to leave out fully covered triangles, not how it tells partly covered ones."""
    rays, shown = tree[0].rays, tree[1]
    which = np.asarray(which, np.int64)
    if not len(which):
        return np.zeros(0, bool)
    reach = 2.0 * float(np.linalg.norm(np.ptp(V, axis=0)))
    M = V[T[which]].mean(axis=1)
    way = np.broadcast_to(np.asarray(eye, float), M.shape) if parallel else np.asarray(eye, float) - M
    far = np.maximum(np.linalg.norm(way, axis=1), 1e-300)
    way = way / far[:, None]
    far = np.full(len(M), reach) if parallel else np.minimum(far, reach)
    i, part = rays(M + far[:, None] * way, -far[:, None] * way, 1.001)
    return (np.where(i < 0, -1, shown[i]) == which) | (part >= 1.0 - 1e-5)


def _seen(P2, T, ok, seen):
    """The triangles of the mask `ok` that `seen(numbers)` finds; those seen edge-on are never among them."""
    k = np.flatnonzero(ok)
    if seen is not None and len(k):
        a, b, c = (P2[T[k, i]] for i in range(3))
        wide = np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]) > 1e-6
        k = k[wide]
        ok = np.zeros(len(T), bool)
        ok[k[seen(k)]] = True
    return ok


def pick_lasso(P2, T, corners, seen=None):
    """Alias' Lasso: the triangles with all three corners inside the polygon of region points; `seen` (Visible only): see `_seen`."""
    from .meshtools import _in_polygon
    c = np.asarray(corners, float)
    with np.errstate(invalid="ignore"):
        at = ((P2 >= c.min(axis=0)) & (P2 <= c.max(axis=0))).all(axis=1)
    k = np.flatnonzero(at)
    at[k] = _in_polygon(P2[k], c)
    return _seen(P2, T, at[T].all(axis=1), seen)


def pick_brush(P2, T, mouse, radius, seed=None, seen=None):
    """One dab of Alias' Brush: the triangles with all three corners within `radius` pixels of the mouse that the viewer sees, and
    always the one under the mouse (`seed`)."""
    with np.errstate(invalid="ignore"):
        at = np.linalg.norm(P2 - np.asarray(mouse, float), axis=1) <= radius
    ok = _seen(P2, T, at[T].all(axis=1), seen)
    if seed is not None:
        ok[seed] = True
    return ok


def _hanging(ok, pairs, seed):
    """The triangles of the mask `ok` connected to triangle `seed` through it."""
    both = ok[pairs[0]] & ok[pairs[1]]
    k = np.flatnonzero(ok)
    at = np.cumsum(ok) - 1
    lab = mc.joined(len(k), at[pairs[0][both]], at[pairs[1][both]])
    out = np.zeros(len(ok), bool)
    out[k[lab == lab[at[seed]]]] = True
    return out


def normal_region(T, N, seed, degrees, free=None):
    """Alias' Normal Angle (rule from three recordings, alias_check/MESH_TOOLS_2027.md): the triangles whose own normal is within the
    angle of the clicked triangle's, connected to it through shared vertices; then every triangle whose three corners all belong to
    those, whatever its normal. `free`: a mask of the triangles that count."""
    ok = N @ N[seed] >= np.cos(np.radians(degrees)) - 1e-12
    if free is not None:
        ok &= free
    ok[seed] = True
    k = np.flatnonzero(ok)
    nv = int(T.max()) + 1
    v = T[k]                                                     # join the vertices of every triangle that fits
    lab = mc.joined(nv, np.concatenate([v[:, 0], v[:, 0]]), np.concatenate([v[:, 1], v[:, 2]]))
    k = k[lab[v[:, 0]] == lab[T[seed, 0]]]
    at = np.zeros(nv, bool)
    at[T[k]] = True
    out = at[T].all(axis=1)
    return out if free is None else out & free


def least_radius(V, T, N=None):
    """The smallest radius of curvature at each triangle (inf where it is flat): the curvature tensor that best explains how
    the vertex normals turn along the triangle's three sides."""
    N = mc.normals(V, T) if N is None else N
    A, B, C = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    vn = np.zeros((len(V), 3))
    for a, b, c_, col in ((A, B, C, 0), (B, C, A, 1), (C, A, B, 2)):        # the normals weighted by the corner's angle
        u, w = b - a, c_ - a
        cosine = (u * w).sum(1) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(w, axis=1), 1e-300)
        np.add.at(vn, T[:, col], N * np.arccos(np.clip(cosine, -1.0, 1.0))[:, None])
    vn /= np.maximum(np.linalg.norm(vn, axis=1), 1e-300)[:, None]
    ex = B - A
    ex /= np.maximum(np.linalg.norm(ex, axis=1), 1e-300)[:, None]
    ey = np.cross(N, ex)
    M, r = np.zeros((len(T), 6, 3)), np.zeros((len(T), 6))
    for i, (p, q) in enumerate(((0, 1), (1, 2), (2, 0))):
        d, dn = V[T[:, q]] - V[T[:, p]], vn[T[:, q]] - vn[T[:, p]]
        x, y = (d * ex).sum(1), (d * ey).sum(1)
        M[:, 2 * i, 0], M[:, 2 * i, 1] = x, y
        M[:, 2 * i + 1, 1], M[:, 2 * i + 1, 2] = x, y
        r[:, 2 * i], r[:, 2 * i + 1] = (dn * ex).sum(1), (dn * ey).sum(1)
    Mt = M.transpose(0, 2, 1)
    H, g = Mt @ M, (Mt @ r[..., None])[..., 0]
    flat = np.abs(np.linalg.det(H)) < 1e-30 * np.maximum(np.trace(H, axis1=1, axis2=2), 1e-300) ** 3
    H[flat] = np.eye(3)
    e, f, g2 = np.linalg.solve(H, g[..., None])[..., 0].T
    mid, dev = (e + g2) / 2, np.hypot((e - g2) / 2, f)
    k = np.where(flat, 0.0, np.maximum(np.abs(mid + dev), np.abs(mid - dev)))
    with np.errstate(divide="ignore"):
        return np.where(k > 0.0, 1.0 / np.maximum(k, 1e-300), np.inf)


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
        self.hidden = np.zeros(len(self.T), bool)
        self._tree = self._radius = None

    def tree(self):
        """The triangles that are not hidden, in world space (for rays): (tree, their numbers)."""
        if self._tree is None:
            shown = np.flatnonzero(~self.hidden)
            self._tree = (mc.Tree(self.V, self.T[shown]), shown)
        return self._tree

    def hide(self):
        """Alias' Hide: the picked triangles out of sight and out of reach; they stay picked."""
        self.hidden |= self.mask
        self._tree = None

    def unhide(self):
        self.hidden[:] = False
        self._tree = None

    def wide(self, radius):
        """The triangles where the mesh bends with at least this radius."""
        if self._radius is None:
            self._radius = least_radius(self.V, self.T, self.N)
        return self._radius >= radius

    def curvature(self, seed, radius, add=True):
        """Alias' Curvature: the connected triangles that bend with at least this radius (none when the clicked one does not)."""
        ok = self.wide(radius) & ~self.hidden
        if ok[seed]:
            self.set(_hanging(ok, self.pairs, seed), add)

    def seed(self, polygon):
        return int(np.flatnonzero(self.F == polygon)[0])

    def set(self, tris, add=True):
        tris = tris & ~self.hidden
        self.mask = self.mask | tris if add else self.mask & ~tris

    def angle(self, seed, degrees, add=True):
        """Alias' Normal Angle."""
        self.set(normal_region(self.T, self.N, seed, degrees, ~self.hidden), add)

    def grow(self, everything=False):
        """Alias' Grow Once (every triangle at a corner of the picked ones) and Grow All (everything connected with them, over
        shared corners like Grow Once)."""
        self.mask = mc.grow(self.T, self.mask, everything)

    def invert(self):
        """Alias' Invert: all others of the whole mesh, seen or not."""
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


def point_at(lines, mouse, reach=15.0):
    """The point of the lines (region points, (n, 2) each) the mouse means: (line, segment, share of it), or None."""
    m, best = np.array(mouse, float), None
    for i, P in enumerate(lines):
        a, d = P[:-1], np.diff(P, axis=0)
        ok = np.isfinite(a).all(axis=1) & np.isfinite(d).all(axis=1)
        if not ok.any():
            continue
        L2 = np.where(ok, (d * d).sum(axis=1), 1.0)
        t = np.clip(np.where(ok, ((m - a) * d).sum(axis=1), 0.0) / np.maximum(L2, 1e-12), 0.0, 1.0)
        r = np.where(ok, np.linalg.norm(a + t[:, None] * d - m, axis=1), np.inf)
        j = int(r.argmin())
        if r[j] <= reach and (best is None or r[j] < best[0]):
            best = (float(r[j]), i, j, float(t[j]))
    return best[1:] if best else None


def stretch(P, a, b):
    """The part of the polyline P between two points (segment, share of it); of a closed one (its last point the first again) the
    shorter way."""
    def at(x):
        return P[x[0]] + x[1] * (P[x[0] + 1] - P[x[0]])

    def way(x, y):                                        # from x on to y
        n = len(P) - 1
        inner = range(x[0] + 1, y[0] + 1) if x <= y else [i % n for i in range(x[0] + 1, n + y[0] + 1)]
        Q = np.array([at(x), *(P[i] for i in inner), at(y)])
        d = np.linalg.norm(np.diff(Q, axis=0), axis=1)
        return Q[np.concatenate([[True], d > 1e-9 * max(float(d.sum()), 1e-300)])], float(d.sum())
    if np.linalg.norm(P[0] - P[-1]) > 1e-9 * np.ptp(P, axis=0).max():
        return way(a, b)[0] if a <= b else way(b, a)[0][::-1]
    (one, l1), (two, l2) = way(a, b), way(b, a)
    return one if l1 <= l2 else two[::-1]


def outline_at(outlines, mouse, reach=20.0):
    """The outline (region points) whose line runs nearest to the mouse, within reach; None: none does."""
    from .meshtools import _dist_to_polygon
    m, best = np.array([mouse], float), None
    for i, P in enumerate(outlines):
        if np.isfinite(P).all():
            d = float(_dist_to_polygon(m, P)[0])
            if d <= reach and (best is None or d < best[0]):
                best = (d, i)
    return best[1] if best else None


# ---------------------------------------------------------------------------------------- the step in the view

def start_in_view(op, **kw):
    """Start a step's operator in a 3D view of the main window, wherever the call comes from (the options window too). False:
    there is no view, or a step is running."""
    if bpy.app.background or STEP["op"] is not None:
        return False
    for win in sorted(bpy.context.window_manager.windows, key=lambda w: w.parent is not None):
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                region = next(r for r in area.regions if r.type == 'WINDOW')
                from .prompts import internal
                with bpy.context.temp_override(window=win, area=area, region=region), internal():
                    return op('INVOKE_DEFAULT', **kw) == {'RUNNING_MODAL'}
    return False


def _view(context):
    """The 3D view a step works in, and its window region."""
    area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else \
        next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None) if context.window else None
    return (area, next((r for r in area.regions if r.type == 'WINDOW'), None)) if area is not None else (None, None)


def _layout_buttons(context, region, area, names):
    """[(name, x, y, w, h)] along the bottom right of the view, in rows from the right."""
    s = context.preferences.system.ui_scale or 1.0      # 0 in a background Blender (no window)
    h, gap = int(24 * s), int(6 * s)
    from .prompts import sidebar_width
    right = region.width - int(12 * s) - sidebar_width(area, region)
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
        from .prompts import running
        running(self, self.end)                 # another tool chosen: the step ends
        _overlay(True)
        if ms:
            self.take(context, ob if ob in ms else ms[-1])
        self.prompt(context)
        context.window_manager.modal_handler_add(self)
        self.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def renamed(self, names):
        """Objects got other names {old: new} while the step runs (renames._in_session)."""
        self.mesh = names.get(self.mesh, self.mesh)
        if getattr(self, "seen", None) is not None:
            self.seen = (self.mesh, self.seen[1])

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
        from . import viewmath as view3d_utils
        rv = self.region.data
        o = view3d_utils.region_2d_to_origin_3d(self.region, rv, mouse)
        d = view3d_utils.region_2d_to_vector_3d(self.region, rv, mouse)
        obs = [bpy.data.objects.get(self.mesh)] if self.mesh and not anything else [
            x for x in context.visible_objects if x.type == 'MESH' and not x.get("sc_display") and "sc_surface" not in x
            and "sc_curve" not in x and len(x.data.polygons)]
        best = None
        r = getattr(self, "r", None)
        if r is not None and not anything and r.hidden.any():
            tree, shown = r.tree()
            (i,), (t,) = tree.rays([tuple(o)], [tuple(d)])
            return None if i < 0 else (obs[0], o + float(t) * d, int(r.F[shown[i]]))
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
            here(lambda: [self.mesh])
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
        pane = next((r for r in self.area.regions if r.type == 'WINDOW' and 0 <= event.mouse_x - r.x < r.width and 0 <= event.mouse_y - r.y < r.height), None)
        if pane is not None and pane != self.region and self.hold is None and not getattr(self, "lasso_points", None):
            self.region = pane                            # Four Panes: the one under the mouse (a drag and a lasso stay in theirs)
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


VEIL_KEY = "sc_stands_for"         # on the stand-in of a mesh with hidden triangles: the mesh


@bpy.app.handlers.persistent
def _on_loaded(*_args):
    """A file saved while a stand-in was shown: the mesh comes back in its place."""
    for tmp in [o for o in bpy.data.objects if o.name.startswith("_sc_shown") and VEIL_KEY in o and o.library is None]:
        ob = bpy.data.objects.get(tmp[VEIL_KEY])
        if ob is not None:
            for s in ob.users_scene:
                for vl in s.view_layers:
                    if vl.objects.get(ob.name) == ob:
                        ob.hide_set(False, view_layer=vl)
        me = tmp.data
        bpy.data.objects.remove(tmp)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)


class _RegionStep(_Step):
    """The part of a tool in which triangles are picked: modes, buttons, drawing. A tool gives TITLE, MODES, GO (its own buttons)
    and `go(context, name)`, called with the region ready."""
    TITLE, MODES, GO = "", ("ANGLE", "BRUSH", "LASSO"), ()
    NAMES = {"ANGLE": "Normal Angle", "CURVATURE": "Curvature", "BRUSH": "Brush", "LASSO": "Lasso"}
    VISIBLE = "surfcore_meshpick_visible"

    def mode(self, scene):
        m = scene.surfcore_meshpick_mode
        return m if m in self.MODES else "ANGLE"

    def picked(self, context):
        """After every pick (Surface From Mesh's Auto Update builds here)."""
        return {'RUNNING_MODAL'}

    def end(self, context):
        self.unveil(context)
        _Step.end(self, context)

    # hidden triangles: a copy without them stands in for the mesh while the step runs
    def veil(self, context):
        self.unveil(context)
        ob = bpy.data.objects[self.mesh]
        me = bpy.data.meshes.new("_sc_shown")
        shown = self.r.T[~self.r.hidden]
        mc.fill_mesh(me, self.r.V - self.r.V[0], shown, False)
        tmp = bpy.data.objects.new("_sc_shown", me)
        tmp.location = self.r.V[0]
        tmp.hide_select = True
        tmp[VEIL_KEY] = ob.name
        for col in ob.users_collection:
            col.objects.link(tmp)
        tmp.color = ob.color
        for m in ob.data.materials:
            me.materials.append(m)
        ob.hide_set(True)
        self.shown = tmp.name

    def unveil(self, context):
        tmp = bpy.data.objects.get(getattr(self, "shown", "") or "")
        self.shown = ""
        if tmp is None:
            return
        bpy.data.meshes.remove(tmp.data)
        ob = bpy.data.objects.get(self.mesh)
        if ob is not None:
            ob.hide_set(False)
            ob.select_set(True)
            context.view_layer.objects.active = ob

    def take(self, context, ob):
        self.mesh = ob.name
        self.r = Region(ob)
        self.lasso_points, self.batch, self.green, self.mouse = [], None, None, None
        self.closed, self.corner = False, 0
        if context.scene.surfcore_meshpick_mode not in self.MODES:       # (left from a tool with more modes)
            context.scene.surfcore_meshpick_mode = "ANGLE"

    def prompt(self, context):
        what = {"ANGLE": "click: connected triangles within Max Angle; right-click takes them out",
                "CURVATURE": "click a green area; right-click takes it out",
                "BRUSH": "drag over the mesh; with the right button triangles go out; [ ] change the Pick Radius",
                "LASSO": "click the corners of an area, the first one again closes it (then drag corners); Select (Enter) or Deselect"}[self.mode(context.scene)]
        context.workspace.status_text_set(f"{self.TITLE}: " + (f"{what}; then {' or '.join(self.GO)} (Esc ends)" if self.mesh else
                                                               "select a mesh"))

    def buttons(self):
        mode = self.mode(bpy.context.scene)
        names = [self.NAMES[m] for m in self.MODES] + (["Select", "Deselect"] if mode == "LASSO" else [])
        hidden = bool(self.mesh and self.r.hidden.any())
        return names + ["Grow Once", "Grow All", "Invert", "Clear", "Unhide" if hidden else "Hide", *self.GO], \
            {self.NAMES[mode], self.GO[-1 if len(self.GO) == 1 else -2]}

    def press(self, context, name):
        modes = {v: k for k, v in self.NAMES.items()}
        if name in modes:
            context.scene.surfcore_meshpick_mode = modes[name]
            self.lasso_points, self.closed = [], False
            self.prompt(context)
            return {'RUNNING_MODAL'}
        if not self.mesh:
            return {'RUNNING_MODAL'}
        self.batch = None
        if name in {"Select", "Deselect"}:
            return self.lasso(context, name == "Select")
        if name == "Hide":
            if self.r.mask.any() and not (self.r.hidden | self.r.mask).all():
                self.r.hide()
                self.veil(context)
        elif name == "Unhide":
            self.r.unhide()
            self.unveil(context)
        elif name in {"Grow Once", "Grow All"}:
            self.r.grow(name == "Grow All")
        elif name == "Invert":
            self.r.invert()
        elif name == "Clear":
            self.r.mask[:] = False
        else:
            return self.go(context, name)
        return {'RUNNING_MODAL'}

    def flat(self):
        """The vertices in region pixels, computed again when the view has moved."""
        rv = self.region.data
        key = tuple(x for row in rv.perspective_matrix for x in row) + (self.region.width, self.region.height)
        if getattr(self, "key", None) != (self.mesh, key):
            self.key = (self.mesh, key)
            self.P2 = project(self.r.V, rv.perspective_matrix, self.region.width, self.region.height)
        return self.P2

    def in_sight(self, which):
        """Which of these triangles the viewer sees in the step's view."""
        rv = self.region.data
        M = np.array(rv.view_matrix.inverted())
        return uncovered(self.r.V, self.r.T, self.r.tree(), which, *((M[:3, 3], False) if rv.is_perspective else (M[:3, 2], True)))

    def lasso(self, context, add=True):
        done = len(self.lasso_points) >= 3
        if done:
            seen = self.in_sight if getattr(context.scene, self.VISIBLE) else None
            self.r.set(pick_lasso(self.flat(), self.r.T, self.lasso_points, seen), add)
        self.lasso_points, self.closed = [], False
        self.batch = None
        return self.picked(context) if done else {'RUNNING_MODAL'}

    def brush(self, context, mouse, add):
        h = self.hit(context, mouse)
        self.r.set(pick_brush(self.flat(), self.r.T, mouse, context.scene.surfcore_meshpick_radius,
                              None if h is None else self.r.seed(h[2]), self.in_sight), add)
        self.batch = None

    def corner_at(self, mouse):
        """The lasso's corner under the mouse, or None."""
        d = [np.hypot(x - mouse[0], y - mouse[1]) for x, y in self.lasso_points]
        return int(np.argmin(d)) if d and min(d) <= CORNER else None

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
            return self.press(context, "Select" if self.lasso_points else self.GO[-1 if len(self.GO) == 1 else -2])
        if event.type in {'LEFT_BRACKET', 'RIGHT_BRACKET'} and press and self.mode(sc) == "BRUSH":
            sc.surfcore_meshpick_radius = max(1, round(sc.surfcore_meshpick_radius * (0.8 if event.type == 'LEFT_BRACKET' else 1.25)))
            return {'RUNNING_MODAL'}
        if event.type not in {'LEFTMOUSE', 'RIGHTMOUSE'}:
            return {'PASS_THROUGH'}
        if not press:
            return {'RUNNING_MODAL'}
        add = event.type == 'LEFTMOUSE'
        if self.mode(sc) == "LASSO":
            at = self.corner_at(mouse) if add else None
            if not add:
                self.lasso_points, self.closed = self.lasso_points[:-1], False
            elif self.closed:                             # the corners can be dragged
                if at is not None:
                    self.corner, self.hold = at, event.type
            elif at == 0 and len(self.lasso_points) >= 3:
                self.closed = True
            else:                                         # (set where the button is released)
                self.lasso_points.append(mouse)
                self.corner, self.hold = len(self.lasso_points) - 1, event.type
        elif self.mode(sc) == "BRUSH":
            self.hold = event.type
            self.brush(context, mouse, add)
        else:
            h = self.hit(context, mouse)
            if h is not None:
                if self.mode(sc) == "CURVATURE":
                    self.r.curvature(self.r.seed(h[2]), sc.surfcore_meshpick_min_radius, add)
                else:
                    self.r.angle(self.r.seed(h[2]), np.degrees(sc.surfcore_meshpick_angle), add)
                self.batch = None
                return self.picked(context)
        return {'RUNNING_MODAL'}

    def drag(self, context, event, mouse):
        self.mouse = mouse
        done = event.type == self.hold and event.value == 'RELEASE'
        if self.mode(context.scene) == "LASSO":
            if (done or event.type == 'MOUSEMOVE') and self.corner < len(self.lasso_points):
                self.lasso_points[self.corner] = mouse
            self.hold = None if done else self.hold
            return {'RUNNING_MODAL'}
        if done:
            self.hold = None
            return self.picked(context)
        if event.type == 'MOUSEMOVE':
            self.brush(context, mouse, self.hold == 'LEFTMOUSE')
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        if not self.mesh:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        r, sc = self.r, bpy.context.scene
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')

        def cover(which):
            lift = 1e-4 * float(np.ptp(r.V, axis=0).max())
            X = (r.V[r.T[which]] + lift * r.N[which][:, None]).reshape(-1, 3).astype(np.float32)
            return batch_for_shader(sh, 'TRIS', {"pos": X})
        show = []
        if self.mode(sc) == "CURVATURE":
            limit = sc.surfcore_meshpick_min_radius
            if self.green is None or self.green[0] != (limit, int(r.hidden.sum())):
                self.green = ((limit, int(r.hidden.sum())), cover(r.wide(limit) & ~r.hidden))
            show.append((self.green[1], (0.1, 0.8, 0.2, 0.35)))
        seen = r.mask & ~r.hidden
        if seen.any():
            if self.batch is None:
                self.batch = cover(seen)
            show.append((self.batch, (0.15, 0.4, 1.0, 0.55)))
        gpu.state.depth_test_set('LESS_EQUAL')
        gpu.state.blend_set('ALPHA')
        sh.bind()
        for b, colour in show:
            sh.uniform_float("color", colour)
            b.draw(sh)
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')

    def draw_2d(self, sh):
        from gpu_extras.batch import batch_for_shader
        if not self.mesh:
            return
        sc = bpy.context.scene
        if bpy.context.region != self.region:             # (another of the Four Panes)
            return
        line = None
        if self.mode(sc) == "BRUSH" and self.mouse is not None:
            r = sc.surfcore_meshpick_radius
            line = [(self.mouse[0] + r * np.cos(t), self.mouse[1] + r * np.sin(t)) for t in np.linspace(0.0, 2.0 * np.pi, 49)]
        elif self.lasso_points:
            line = list(self.lasso_points) + ([self.mouse] if self.mouse is not None and not self.closed else []) + [self.lasso_points[0]]
        if line and len(line) > 1:
            b = batch_for_shader(sh, 'LINE_STRIP', {"pos": line})
            sh.bind()
            sh.uniform_float("color", (0.15, 0.4, 1.0, 1.0))
            b.draw(sh)
            if self.lasso_points and self.mode(sc) == "LASSO":                    # the corners, to close it and to drag them
                box = [(x + a * 4, y + b_ * 4) for x, y in self.lasso_points
                       for a, b_ in ((-1, -1), (1, -1), (1, -1), (1, 1), (1, 1), (-1, 1), (-1, 1), (-1, -1))]
                batch_for_shader(sh, 'LINES', {"pos": box}).draw(sh)


class SURFCORE_OT_mesh_subset(_RegionStep, bpy.types.Operator):
    """Mesh Subset: pick triangles of a mesh (Normal Angle, Brush or Lasso), then make them a mesh of their own, `subset`, or
    delete them; in Edit Mode: the selected faces"""
    bl_idname = "surfcore.mesh_subset"
    bl_label = "Mesh Subset"
    bl_options = {'REGISTER', 'UNDO'}
    TITLE, GO = "Mesh Subset", ("Keep Region", "Subset", "Delete")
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

    def go(self, context, name):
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


class SurfaceStep(_RegionStep):
    """Surface From Mesh's picking (the tool itself is in meshfit.py): its options `area_mode`, `auto_update`, `target`, `region_data`;
    Build hands the picked triangles to the tool's execute."""
    TITLE, MODES, GO = "Surface From Mesh", ("ANGLE", "CURVATURE", "BRUSH", "LASSO"), ("Build",)
    VISIBLE = "surfcore_meshpick_visible_srf"
    SETS = ("area_mode", "target", "region_data")      # the tool's own options written here; no other name may be one of them

    def invoke(self, context, event):
        self.area_mode = self.area_mode               # set from here on: started by hand it picks first, as Alias
        if self.area_mode != "PICK" or self.region_data or context.mode != 'OBJECT':
            return self.execute(context)
        return self.begin(context)

    def whole_for_scripts(self):
        """First in execute: a script's call (EXEC) that does not name the area takes the whole mesh."""
        if not self.properties.is_property_set("area_mode"):
            self.area_mode = "WHOLE"

    def pick_first(self, context):
        """From execute (the options window's redo with Pick in the view chosen): start the picking. True when it runs."""
        if self.area_mode != "PICK" or self.region_data or context.mode != 'OBJECT':
            return False
        keep = {p.identifier: getattr(self, p.identifier) for p in self.bl_rna.properties
                if not (p.is_hidden or p.is_readonly or p.identifier == "rna_type") and p.type != 'POINTER'}
        return start_in_view(bpy.ops.surfcore.surface_from_mesh, **keep)

    def picked(self, context):
        return self.go(context, "Build") if self.auto_update and self.r.mask.any() else {'RUNNING_MODAL'}

    def go(self, context, name):
        faces = self.r.faces()
        if not faces.any():
            self.report({'INFO'}, "Surface From Mesh: pick triangles first")
            return {'RUNNING_MODAL'}
        self.end(context)
        self.target, self.region_data = self.mesh, pack(faces)
        return self.execute(context)

    def picked_area(self, context):
        """(mesh object, polygon numbers or None for the whole mesh) a run works on; None: not a picked region."""
        if self.area_mode != "PICK" or not self.region_data:
            return None
        ob = bpy.data.objects.get(self.target)
        if ob is None or ob.type != 'MESH':
            return None
        try:
            faces = unpack(self.region_data)
        except (ValueError, zlib.error):
            return None
        if len(faces) != len(ob.data.polygons):
            return None
        return ob, None if faces.all() else np.flatnonzero(faces).tolist()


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
        self.V, self.borders = V, [b for b in mh.borders(V, T, True) if not b.outer]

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
        rv = self.region.data
        k = hole_at([project(self.V[b.verts], rv.perspective_matrix, self.region.width, self.region.height)
                     for b in self.borders], mouse)
        if k is not None:
            self.fill(context, json.dumps([self.V[self.borders[k].verts[:2]].mean(axis=0).tolist()]))       # (a side: holes may share a corner)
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


class SURFCORE_OT_mesh_stitch_click(_Step, bpy.types.Operator):
    """Mesh Stitch, picking the borders: a click takes the nearest border that is not picked yet, a right-click puts it back;
    Stitch closes the gaps between the picked ones"""
    bl_idname = "surfcore.mesh_stitch_click"
    bl_label = "Mesh Stitch"
    bl_options = {'INTERNAL'}
    tolerance: FloatProperty(default=0.0005)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        return self.begin(context)

    def take(self, context, ob):
        from . import meshholes as mh
        self.mesh, self.on = ob.name, set()
        V, T, _F = mc.arrays(ob)
        self.V, self.borders = V, mh.borders(V, T)

    def prompt(self, context):
        context.workspace.status_text_set(
            f"Mesh Stitch: {len(self.borders)} boundaries, {len(self.on)} selected: click the two or more to stitch, right-click "
            "takes one out, then Stitch (Esc ends)" if self.mesh else "Mesh Stitch: select a mesh")

    def buttons(self):
        return ["All", "Clear", "Stitch"], {"Stitch"}

    def press(self, context, name):
        if not self.mesh:
            return {'RUNNING_MODAL'}
        if name in {"All", "Clear"}:
            self.on = set(range(len(self.borders))) if name == "All" else set()
            self.prompt(context)
            return {'RUNNING_MODAL'}
        if len(self.on) < 2:
            self.report({'INFO'}, "Mesh Stitch: select two or more boundaries")
            return {'RUNNING_MODAL'}
        ob = bpy.data.objects[self.mesh]
        self.end(context)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        bpy.ops.surfcore.mesh_stitch('EXEC_DEFAULT', tolerance=self.tolerance,
                                     borders=json.dumps([int(self.borders[i].verts[0]) for i in sorted(self.on)]))
        bpy.ops.ed.undo_push(message="Mesh Stitch")
        return {'FINISHED'}

    def drag(self, context, event, mouse):
        self.hold = None
        return {'RUNNING_MODAL'}

    def act(self, context, event, mouse):
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self.press(context, "Stitch")
        if event.type not in {'LEFTMOUSE', 'RIGHTMOUSE'}:
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if not self.mesh:
            h = self.hit(context, mouse, True)
            if h is not None:
                self.take(context, h[0])
                self.prompt(context)
            return {'RUNNING_MODAL'}
        add = event.type == 'LEFTMOUSE'
        rv = self.region.data
        free = [i for i in range(len(self.borders)) if (i in self.on) != add]
        k = outline_at([project(self.V[self.borders[i].verts], rv.perspective_matrix, self.region.width, self.region.height)
                        for i in free], mouse)
        if k is not None:
            self.on ^= {free[k]}
            self.prompt(context)
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        if not self.mesh or not self.borders:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.depth_test_set('NONE')
        sh.bind()
        for on, colour in ((False, (0.1, 0.9, 0.2, 1.0)), (True, (1.0, 0.9, 0.1, 1.0))):
            X = [np.stack([self.V[b.verts], self.V[np.roll(b.verts, -1)]], axis=1).reshape(-1, 3)
                 for i, b in enumerate(self.borders) if (i in self.on) == on]
            if X:
                sh.uniform_float("color", colour)
                batch_for_shader(sh, 'LINES', {"pos": np.concatenate(X).astype(np.float32)}).draw(sh)


class SURFCORE_OT_mesh_collar_click(_Step, bpy.types.Operator):
    """Mesh Collar, Alias' way: the picked mesh's borders and the curves on it light up; two clicks on one of them give the
    collar along the part between them"""
    bl_idname = "surfcore.mesh_collar_click"
    bl_label = "Mesh Collar"
    bl_options = {'INTERNAL'}
    options: StringProperty(default="{}")                 # the tool's options (JSON)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        return self.begin(context)

    def take(self, context, ob):
        from mathutils.bvhtree import BVHTree
        from . import meshholes as mh, sc
        from .curveedit import world
        from .curves import is_sc_curve
        self.mesh, self.first = ob.name, None
        V, T, _F = mc.arrays(ob)
        self.lines = [V[[*b.verts, b.verts[0]]] for b in mh.borders(V, T)]
        tree, near = None, 1e-3 * float(np.ptp(V, axis=0).max())
        for o in context.visible_objects:
            if is_sc_curve(o) and not o.get("sc_display"):
                P = np.array(sc.curve_polyline(world(o), 16), float)
                if (P.min(axis=0) < V.min(axis=0) - near).any() or (P.max(axis=0) > V.max(axis=0) + near).any():
                    continue
                tree = tree or BVHTree.FromPolygons(V.tolist(), T.tolist())
                if max(tree.find_nearest(p.tolist())[3] for p in P[::max(1, len(P) // 64)]) <= near:
                    self.lines.append(P)

    def prompt(self, context):
        if not self.mesh:
            say = "select a mesh"
        elif not self.lines:
            say = f"{self.mesh} has no border and no curve lies on it: project one onto it first (Esc ends)"
        else:
            say = "select two points on a boundary or curve" + (" (1 selected)" if self.first else "") + " (Esc ends)"
        context.workspace.status_text_set("Mesh Collar: " + say)

    def buttons(self):
        return ["Done"], set()

    def press(self, context, name):
        self.end(context)
        return {'FINISHED'}

    def drag(self, context, event, mouse):
        self.hold = None
        return {'RUNNING_MODAL'}

    def act(self, context, event, mouse):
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
        rv = self.region.data
        at = point_at([project(P, rv.perspective_matrix, self.region.width, self.region.height) for P in self.lines], mouse)
        if at is None or self.first and at == self.first:
            return {'RUNNING_MODAL'}
        if self.first is None or self.first[0] != at[0]:  # (on another line: that one starts anew)
            self.first = at
            self.prompt(context)
            return {'RUNNING_MODAL'}
        path = stretch(self.lines[at[0]], self.first[1:], at[1:])
        self.end(context)
        ob = bpy.data.objects[self.mesh]
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        # (True: an undo step of its own, and the last operation, so that its options window works)
        bpy.ops.surfcore.mesh_collar('EXEC_DEFAULT', True, points=json.dumps(path.tolist()), **json.loads(self.options))
        return {'FINISHED'}

    def draw_3d(self):
        if not self.mesh or not self.lines:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.depth_test_set('NONE')
        sh.bind()
        sh.uniform_float("color", (0.1, 0.9, 0.2, 1.0))
        X = np.concatenate([np.stack([P[:-1], P[1:]], axis=1).reshape(-1, 3) for P in self.lines])
        batch_for_shader(sh, 'LINES', {"pos": X.astype(np.float32)}).draw(sh)
        if self.first:
            i, j, t = self.first
            P = self.lines[i]
            gpu.state.point_size_set(9)
            sh.uniform_float("color", (1.0, 0.85, 0.1, 1.0))
            batch_for_shader(sh, 'POINTS', {"pos": [(P[j] + t * (P[j + 1] - P[j])).astype(np.float32).tolist()]}).draw(sh)


class SURFCORE_OT_mesh_bridge_click(_Step, bpy.types.Operator):
    """Mesh Bridge, Alias' way: the picked mesh's boundaries are green; a click on one sets the first endpoint, one on the opposite
    boundary the second; the locators slide along the boundaries; Go builds the bridge between the two edges shown"""
    bl_idname = "surfcore.mesh_bridge_click"
    bl_label = "Mesh Bridge"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        return self.begin(context)

    def take(self, context, ob):
        from . import meshholes as mh
        self.mesh, self.ends = ob.name, []                # ends: (boundary, edge, share of it) of either locator
        V, T, _F = mc.arrays(ob)
        self.lines = [V[[*b.verts, b.verts[0]]] for b in mh.borders(V, T)]

    def prompt(self, context):
        if not self.mesh:
            say = "select a mesh"
        elif not self.lines:
            say = f"{self.mesh} has no boundary"
        else:
            say = ("click on a boundary: the first endpoint of the bridge", "click on the opposite boundary: the second endpoint",
                   "move the locators along the boundaries, then Go (Enter)")[len(self.ends)]
        context.workspace.status_text_set("Mesh Bridge: " + say + " (Esc ends)")

    def buttons(self):
        return ["Done", "Go"], {"Go"} if self.mesh and len(self.ends) == 2 else set()

    def place(self, end):
        i, j, t = end
        P = self.lines[i]
        return P[j] + t * (P[j + 1] - P[j])

    def press(self, context, name):
        if name != "Go":
            self.end(context)
            return {'FINISHED'}
        if not self.mesh or len(self.ends) < 2:
            return {'RUNNING_MODAL'}
        if self.ends[0][:2] == self.ends[1][:2]:
            self.report({'INFO'}, "Mesh Bridge: the two endpoints lie on the same edge")
            return {'RUNNING_MODAL'}
        ob = bpy.data.objects[self.mesh]
        # (the middles of the edges: which edge is meant is certain there)
        mid = [x for i, j, _t in self.ends for x in self.place((i, j, 0.5)).tolist()]
        if bpy.ops.surfcore.mesh_bridge('EXEC_DEFAULT', mesh=ob.name, points=mid) == {'FINISHED'}:
            bpy.ops.ed.undo_push(message="Mesh Bridge")
            self.take(context, ob)                        # the next one
        self.prompt(context)
        return {'RUNNING_MODAL'}

    def on_screen(self, P):
        rv = self.region.data
        return project(np.asarray(P, float), rv.perspective_matrix, self.region.width, self.region.height)

    def drag(self, context, event, mouse):
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.hold = None
        elif event.type == 'MOUSEMOVE':
            at = point_at([self.on_screen(P) for P in self.lines], mouse, 60.0)
            if at is not None:
                self.ends[self.hold] = at
        return {'RUNNING_MODAL'}

    def act(self, context, event, mouse):
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self.press(context, "Go")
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
        if self.ends:
            d = np.linalg.norm(self.on_screen([self.place(e) for e in self.ends]) - np.array(mouse, float), axis=1)
            if np.nanmin(d) <= 12.0:
                self.hold = int(np.nanargmin(d))
                return {'RUNNING_MODAL'}
        at = point_at([self.on_screen(P) for P in self.lines], mouse)
        if at is not None and len(self.ends) < 2:
            self.ends.append(at)
            self.hold = len(self.ends) - 1                # held down it slides at once
            self.prompt(context)
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        if not self.mesh or not self.lines:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.depth_test_set('NONE')
        sh.bind()
        sh.uniform_float("color", (0.1, 0.9, 0.2, 1.0))
        X = np.concatenate([np.stack([P[:-1], P[1:]], axis=1).reshape(-1, 3) for P in self.lines])
        batch_for_shader(sh, 'LINES', {"pos": X.astype(np.float32)}).draw(sh)
        if self.ends:
            sh.uniform_float("color", (1.0, 0.85, 0.1, 1.0))
            gpu.state.line_width_set(3.0)
            E = np.concatenate([self.lines[i][j:j + 2] for i, j, _t in self.ends])
            batch_for_shader(sh, 'LINES', {"pos": E.astype(np.float32)}).draw(sh)
            gpu.state.line_width_set(1.0)
            gpu.state.point_size_set(9)
            batch_for_shader(sh, 'POINTS', {"pos": np.array([self.place(e) for e in self.ends], np.float32)}).draw(sh)


class SURFCORE_OT_mesh_feature_click(_Step, bpy.types.Operator):
    """Mesh Extract Theoretical Intersection, Alias' point method: points clicked along a rounded edge of the picked mesh, then
    Update; a click on a curve takes that as the guide"""
    bl_idname = "surfcore.mesh_feature_click"
    bl_label = "Mesh Extract Theoretical Intersection"
    bl_options = {'INTERNAL'}
    options: StringProperty(default="{}")                 # the tool's options (JSON)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        return self.begin(context)

    def take(self, context, ob):
        self.mesh, self.clicked = ob.name, []

    def prompt(self, context):
        if not self.mesh:
            say = "pick a mesh"
        else:
            say = "click on feature edge in mesh or pick a curve that approximates the feature curve"
            if self.clicked:
                say = f"{len(self.clicked)} point(s): click further along the edge, Backspace takes the last back" + (
                    ", Update (Enter) builds" if len(self.clicked) > 1 else "")
        context.workspace.status_text_set("Mesh Extract Theoretical Intersection: " + say + " (Esc ends)")

    def buttons(self):
        return ["Done", "Update"], {"Update"} if self.mesh and len(self.clicked) > 1 else set()

    def press(self, context, name):
        if name != "Update":
            self.end(context)
            return {'FINISHED'}
        if self.mesh and len(self.clicked) > 1:
            return self.build(context, None)
        return {'RUNNING_MODAL'}

    def build(self, context, curve):
        self.end(context)
        ob = bpy.data.objects[self.mesh]
        for o in context.selected_objects:
            o.select_set(False)
        for o in (ob, curve):
            if o is not None:
                o.select_set(True)
        context.view_layer.objects.active = ob
        more = {} if curve is not None else {"points": json.dumps(self.clicked)}
        # (True: an undo step of its own, and the last operation, so that its options window works)
        bpy.ops.surfcore.mesh_theoretical('EXEC_DEFAULT', True, **more, **json.loads(self.options))
        return {'FINISHED'}

    def drag(self, context, event, mouse):
        self.hold = None
        return {'RUNNING_MODAL'}

    def curve_at(self, context, mouse):
        from . import sc
        from .curveedit import world
        from .curves import is_sc_curve
        rv = self.region.data
        obs = [o for o in context.visible_objects if is_sc_curve(o) and not o.get("sc_display")]
        at = point_at([project(np.array(sc.curve_polyline(world(o), 16), float), rv.perspective_matrix, self.region.width, self.region.height)
                       for o in obs], mouse, 6.0)
        return None if at is None else obs[at[0]]

    def act(self, context, event, mouse):
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self.press(context, "Update")
        if event.type in {'BACK_SPACE', 'DEL'} and event.value == 'PRESS' and self.mesh and self.clicked:
            self.clicked.pop()
            self.prompt(context)
            return {'RUNNING_MODAL'}
        if event.type != 'LEFTMOUSE':
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if self.mesh and not self.clicked:
            curve = self.curve_at(context, mouse)
            if curve is not None:
                return self.build(context, curve)
        h = self.hit(context, mouse, not self.mesh)
        if h is not None:
            if not self.mesh:
                self.take(context, h[0])
            else:
                self.clicked.append([float(x) for x in h[1]])
            self.prompt(context)
        return {'RUNNING_MODAL'}

    def draw_3d(self):
        """The points, joined, each with the tube's circle facing the viewer (Alias' blue radius manipulators)."""
        if not self.mesh or not self.clicked:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.depth_test_set('NONE')
        sh.bind()
        P = np.array(self.clicked, np.float32)
        right, up = (np.array(v, float) for v in bpy.context.region_data.view_matrix.to_3x3()[:2])
        r, w = json.loads(self.options).get("radius", 0.0), np.linspace(0.0, 2.0 * np.pi, 49)
        ring = r * (np.cos(w)[:, None] * right + np.sin(w)[:, None] * up)
        sh.uniform_float("color", (0.25, 0.55, 1.0, 1.0))
        for p in P:
            batch_for_shader(sh, 'LINE_STRIP', {"pos": (p + ring).astype(np.float32)}).draw(sh)
        if len(P) > 1:
            batch_for_shader(sh, 'LINE_STRIP', {"pos": P}).draw(sh)
        gpu.state.point_size_set(8)
        sh.uniform_float("color", (1.0, 0.85, 0.1, 1.0))
        batch_for_shader(sh, 'POINTS', {"pos": P}).draw(sh)


def draw_control(layout, context):
    """The options of the running region step at the top of the sidebar (Alias' control window)."""
    op = STEP["op"]
    if hasattr(op, "draw_options"):
        op.draw_options(layout, context)
        return
    if not isinstance(op, _RegionStep):
        return
    s = context.scene
    box = layout.box()
    box.label(text=op.TITLE + " Control", icon='RESTRICT_SELECT_OFF')
    row = box.row(align=True)
    for m in op.MODES:                      # (the tool's own: a list would offer Surface From Mesh's Curvature everywhere)
        row.prop_enum(s, "surfcore_meshpick_mode", m)
    box.prop(s, {"ANGLE": "surfcore_meshpick_angle", "CURVATURE": "surfcore_meshpick_min_radius",
                 "BRUSH": "surfcore_meshpick_radius", "LASSO": op.VISIBLE}[op.mode(s)])


def _mode_changed(self, context):
    if isinstance(STEP["op"], _RegionStep):
        STEP["op"].prompt(context)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """Another file is loaded: the modal operators are gone, the next ones can start."""
    from .meshtools import CUTSTEP, _step_overlay
    STEP["op"] = CUTSTEP["op"] = None
    _overlay(False)
    _step_overlay(False)


CLASSES = (SURFCORE_OT_mesh_subset, SURFCORE_OT_mesh_hole_click, SURFCORE_OT_mesh_stitch_click, SURFCORE_OT_mesh_collar_click,
           SURFCORE_OT_mesh_feature_click, SURFCORE_OT_mesh_bridge_click)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.app.handlers.load_pre.append(_on_load)
    bpy.app.handlers.load_post.append(_on_loaded)
    S = bpy.types.Scene
    S.surfcore_meshpick_mode = EnumProperty(name="Selection Mode", items=MODES, default="ANGLE", update=_mode_changed)
    S.surfcore_meshpick_angle = FloatProperty(name="Max Angle to normal", default=float(np.radians(3.0)), min=0.0, max=float(np.pi),
                                              subtype='ANGLE', description="Alias: 3 degrees")
    from .units import real_length_property
    S.surfcore_meshpick_min_radius = real_length_property(
        "surfcore_meshpick_min_radius_m", 0.005, name="Minimum Radius Limit", min=0.0, precision=4,
        description="Curvature: triangles where the mesh bends with a smaller radius are left out (Alias: 5 mm)")
    S.surfcore_meshpick_visible_srf = BoolProperty(name="Select Visible Only", default=True,
                                                   description="Lasso: only the triangles that are not covered (Alias: on)")
    S.surfcore_meshpick_radius = IntProperty(name="Pick Radius", default=25, min=1, max=1000, subtype='PIXEL',
                                             description="Alias: 25 pixels")
    S.surfcore_meshpick_visible = BoolProperty(name="Visible only", default=True,
                                               description="Lasso: only the triangles that are not covered (Alias: on)")


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    if _on_loaded in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_loaded)
    STEP["op"] = None
    _overlay(False)
    for p in ("mode", "angle", "radius", "visible", "visible_srf", "min_radius"):
        if hasattr(bpy.types.Scene, "surfcore_meshpick_" + p):
            delattr(bpy.types.Scene, "surfcore_meshpick_" + p)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
