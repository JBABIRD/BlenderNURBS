# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface edges as picks (Alias: Round and Multi-Surface Draft pick edges, not objects).

An edge is (surface object name, "U0" | "U1" | "V0" | "V1"): one of the four natural edges of a
surface, or (surface object name, "T..."): an edge of its trims (trimedge.py). The picked edges of a scene
are kept in the scene property `surfcore_edges` (JSON) and drawn highlighted.
"""

import json

import bpy
import gpu
import numpy as np
from . import viewmath as view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

EDGES = ("U0", "U1", "V0", "V1")
SCENE_KEY = "surfcore_edges"
PICK_RADIUS_PX = 14.0
ROUND_TOL_M = 1e-5          # Alias Round topological distance 0.01 mm


def picked(scene):
    try:
        return [tuple(e) for e in json.loads(scene.get(SCENE_KEY, "[]"))]
    except ValueError:
        return []


def edge_key(e):
    """Key of a picked edge in the pick order (surftools._pick_order)."""
    return f"{e[0]}|{e[1]}"


def set_picked(scene, edges):
    old = set(picked(scene))
    new = [tuple(e) for e in edges if tuple(e) not in old]
    if new:
        try:
            from .surftools import note_keys
            note_keys([edge_key(e) for e in new])
        except ImportError:
            pass
    scene[SCENE_KEY] = json.dumps([list(e) for e in edges])
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _open_edge_curve(S, edge):
    """edge_curve where the knots across the edge are not clamped: the CV rows blended at the end of the domain."""
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv, pts, w = S
    u = edge[0] == "U"
    d, k = (du, ku) if u else (dv, kv)
    W = np.ones((nu, nv)) if w is None else np.array(w, dtype=np.float64).reshape(nu, nv)
    H = np.dstack([np.array(pts, dtype=np.float64).reshape(nu, nv, 3) * W[..., None], W])
    B = basis_matrix(k, d, [k[d] if edge[1] == "0" else k[-d - 1]])[0]
    C = np.tensordot(B, H if u else H.transpose(1, 0, 2), axes=1)
    return (dv if u else du, list(kv if u else ku), [tuple(map(float, q)) for q in C[:, :3] / C[:, 3:]],
            None if w is None else [float(x) for x in C[:, 3]])


def edge_curve(S, edge):
    """The exact boundary curve (CurveT) of a SurfT along one of its natural edges (trim edges: trimedge.curve)."""
    if edge not in EDGES:
        raise ValueError("this tool does not take trim edges")
    du, dv, ku, kv, nu, nv, pts, w = S
    d, k = (du, ku) if edge[0] == "U" else (dv, kv)
    if k[-d - 1] != k[-1] if edge[1] == "1" else k[0] != k[d]:
        return _open_edge_curve(S, edge)        # a closed (periodic) surface: its border CVs are not on the edge
    if edge in ("U0", "U1"):
        i = 0 if edge == "U0" else nu - 1
        idx = [i * nv + j for j in range(nv)]
        deg, knots = dv, kv
    else:
        j = 0 if edge == "V0" else nv - 1
        idx = [i * nv + j for i in range(nu)]
        deg, knots = du, ku
    return (deg, list(knots), [tuple(pts[k]) for k in idx], None if w is None else [w[k] for k in idx])


def edge_points(S, edge, n=33):
    from . import sc
    c = edge_curve(S, edge)
    a, b = c[1][c[0]], c[1][-c[0] - 1]
    return [np.array(sc.curve_eval(c, a + (b - a) * k / (n - 1), 0)[0]) for k in range(n)]


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared == 0 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (a + ab * t - p).length


def iso_lines(ob, S):
    """The drawn isoparms of a surface as picks: [(name, uv polyline)]. Those at the ends are its natural edges ("U0" ..); on a trimmed
    surface these are left out (Alias: "the edge of a trimmed surface is not a surface isoparm, it is a surface trim edge") and the others
    are what the trims leave of them, each part by itself."""
    from .isoparms import _clip, _steps, iso_values, precision_of, shown
    from .trimedge import loops_of
    loops, prec, out = loops_of(ob), precision_of(ob), []
    for c, const in enumerate("UV"):
        ends = [(S[2 + i][S[i]], S[2 + i][-S[i] - 1]) for i in (c, 1 - c)]
        along = _steps(S[3 - c], S[1 - c], 64 if loops else 16)
        for x, kind in iso_values(S[2 + c], S[c], prec, True):
            if kind == "edge" and loops or kind != "edge" and not shown(ob)[c]:
                continue
            line = [(x, t) if c == 0 else (t, x) for t in along]
            if kind == "edge":
                out.append((const + ("0" if x == ends[0][0] else "1"), line))
                continue
            at = (x - ends[0][0]) / (ends[0][1] - ends[0][0])
            for _k, part in _clip([(kind, line)], loops) if loops else [(kind, line)]:
                mid = 0.5 * (part[0][1 - c] + part[-1][1 - c])
                out.append((f"ISO {const} {at:.12g} {(mid - ends[1][0]) / (ends[1][1] - ends[1][0]):.4f}", part))
    return out


def edge_at(context, mouse, isoparms=False, edges=True, trims=False):
    """(surface name, edge) nearest to the mouse in screen space, or None. isoparms: the drawn isoparms too (or alone, without edges);
    trims: of the edges only those of trimmed surfaces."""
    from . import is_surface, sc, surface_tuple, trimedge
    region, rv3d = context.region, context.region_data
    if view3d_utils.stretched(region) is not None:
        from .nonprop import edge_under
        return edge_under(context, mouse, PICK_RADIUS_PX, trims) if edges else None
    m = Vector(mouse)
    best, best_d = None, PICK_RADIUS_PX
    for ob in context.visible_objects:
        if not is_surface(ob):
            continue
        S = surface_tuple(ob, world=True)
        lines = [(e, sc.surface_eval(S, [tuple(map(float, q)) for q in uv])[0]) for e, uv in iso_lines(ob, S)] if isoparms else []
        for e, line in lines:
            pts = [view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in line]
            for a, b in zip(pts, pts[1:]):
                d = best_d if a is None or b is None else _seg_dist(m, a, b)
                if d < best_d:
                    best, best_d = (ob.name, e), d
        if not edges or trims and "sc_trim" not in ob:
            continue
        cut = trimedge.stretches(ob, S)                 # a trimmed surface: what the trims leave of its edges, and theirs
        for e, line in ([(e, sc.surface_eval(S, trimedge.polyline(uv, 25))[0]) for e, uv in cut] if cut else
                        [(e, edge_points(S, e, 25)) for e in EDGES]):
            pts = [view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in line]
            for a, b in zip(pts, pts[1:]):
                if a is None or b is None:
                    continue
                d = _seg_dist(m, a, b)
                if d < best_d:
                    best, best_d = (ob.name, e), d
    return best


def _touches(line, box):
    """Whether a polyline in the view (points, None where one lies behind the viewer) runs into the box (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    for a, b in zip(line, line[1:]):
        if a is None or b is None:
            continue
        lo, hi = 0.0, 1.0
        for p, d, m, n in ((a[0], b[0] - a[0], x0, x1), (a[1], b[1] - a[1], y0, y1)):
            if abs(d) < 1e-9:
                if not m <= p <= n:
                    lo = 2.0
                continue
            s, t = sorted(((m - p) / d, (n - p) / d))
            lo, hi = max(lo, s), min(hi, t)
        if lo <= hi:
            return True
    return False


def edges_in_box(context, x0, y0, x1, y1):
    """[(surface name, edge)]: the edges of surfaces and of their trims that run into a box in the view, seen or not. As in Alias 2027.1 they
    need not lie inside it (alias_check/ANSWERS_2027-12-28.md)."""
    from . import is_surface, sc, surface_tuple, trimedge
    from .pointedge import tips_of
    region, rv3d = context.region, context.region_data
    box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    out = []
    for ob in context.visible_objects:
        if not is_surface(ob):
            continue
        S = surface_tuple(ob, world=True)
        cut, points = trimedge.stretches(ob, S), [e for e, _p in tips_of(S)]
        for e, line in ([(e, sc.surface_eval(S, trimedge.polyline(uv, 65))[0]) for e, uv in cut] if cut else [(e, edge_points(S, e, 65)) for e in EDGES]):
            if e not in points and _touches([view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in line], box):
                out.append((ob.name, e))
    return out


class SURFCORE_OT_edge_box(bpy.types.Operator):
    """A box drag that picks the surface edges and trim edges it touches"""
    bl_idname = "surfcore.edge_box"
    bl_label = "Pick Edges with a Box"
    bl_options = {'INTERNAL'}
    remove: bpy.props.BoolProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        self.region = context.region
        self.start = (event.mouse_prev_press_x - self.region.x, event.mouse_prev_press_y - self.region.y)
        self.now = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), 'WINDOW', 'POST_PIXEL')
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _draw(self):
        if bpy.context.region != self.region:
            return
        (x0, y0), (x1, y1) = self.start, self.now
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        shader.uniform_float("color", (1.0, 1.0, 1.0, 0.8))
        batch_for_shader(shader, 'LINE_LOOP', {"pos": [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]}).draw(shader)

    def modal(self, context, event):
        self.now = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        self.region.tag_redraw()
        done = event.type == 'LEFTMOUSE' and event.value == 'RELEASE'
        if not done and event.type not in {'ESC', 'RIGHTMOUSE'}:
            return {'RUNNING_MODAL'}
        self.cancel(context)
        if not done:
            return {'CANCELLED'}
        with context.temp_override(region=self.region):
            got = edges_in_box(bpy.context, *self.start, *self.now)
        cur = picked(context.scene)
        if self.remove:
            set_picked(context.scene, [e for e in cur if e not in got])
        else:
            from .surftools import NEW, _pick_order, note_keys
            now = _pick_order[_pick_order.index(NEW) + 1 if NEW in _pick_order else 0:]
            set_picked(context.scene, cur + [e for e in got if e not in cur])
            note_keys([edge_key(e) for e in got if e in cur and edge_key(e) not in now])     # (left from an earlier tool: picked again)
        return {'FINISHED'}

    def cancel(self, context):
        if self.handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
            self.handle = None


def note_place(context, e, mouse):
    """Remember where on the edge the click was (surftools._pick_where, key edge_key): Align's Attach Point."""
    if e is None:
        return
    from .surftools import _pick_where
    from .trimedge import points
    if view3d_utils.stretched(context.region) is not None:
        from .nonprop import place_on
        near = place_on(context, e[0], mouse, e[1])
        _pick_where.pop(edge_key(e), None)
        if near is not None:
            _pick_where[edge_key(e)] = near
        return
    P = points(e[0], e[1], 257)
    s = [view3d_utils.location_3d_to_region_2d(context.region, context.region_data, Vector(p)) for p in P]
    best, near, m = PICK_RADIUS_PX * 2.0, None, Vector(mouse)
    for i, (a, b) in enumerate(zip(s, s[1:])):
        if a is None or b is None:
            continue
        d = b - a
        f = min(max((m - a).dot(d) / d.length_squared, 0.0), 1.0) if d.length_squared > 0.0 else 0.0
        far = (a + d * f - m).length
        if far < best:
            best, near = far, [float(x + (y - x) * f) for x, y in zip(P[i], P[i + 1])]
    if near is None:
        _pick_where.pop(edge_key(e), None)
    else:
        _pick_where[edge_key(e)] = tuple(near)


def neighbour(context, name, edge, tol):
    """The other visible surface on which this edge lies (within tol), or None. Of several the one with a border there: a surface that
    only runs through the edge (a wall through the whole part) is taken when there is no other."""
    from . import is_surface, sc, surface_tuple, trimedge
    pts = trimedge.points(name, edge, 9)
    hits = []
    for ob in context.visible_objects:
        if ob.name == name or not is_surface(ob):
            continue
        T = surface_tuple(ob, world=True)
        if all(sc.surface_closest(T, tuple(p))[2] <= tol for p in pts):
            hits.append((ob, T))
    if len(hits) < 2:
        return hits[0][0].name if hits else None
    size = sum((Vector(b) - Vector(a)).length for a, b in zip(pts, pts[1:]))

    def off_border(ob, T):
        """How far the edge lies from the nearest single edge of the surface, in shares of its length (0: along it)."""
        cut = trimedge.stretches(ob, T)
        lines = [sc.surface_eval(T, trimedge.polyline(uv, 65))[0] for _e, uv in cut] if cut else [edge_points(T, e, 65) for e in EDGES]
        lines = [[Vector(q) for q in ln] for ln in lines]
        far = min(max(min(intersect_point_segment(Vector(p), a, b) for a, b in zip(ln, ln[1:])) for p in pts) for ln in lines)
        return 0.0 if far <= 0.02 * size else far
    return min(hits, key=lambda h: off_border(*h))[0].name


def intersect_point_segment(p, a, b):
    """The distance of the point p from the segment a b."""
    d = b - a
    f = min(max((p - a).dot(d) / d.length_squared, 0.0), 1.0) if d.length_squared > 0.0 else 0.0
    return (a + d * f - p).length


# --------------------------------------------------------------------------- overlay

_handle = None


def _draw():
    scene = bpy.context.scene
    edges = picked(scene)
    if not edges:
        return
    from . import trimedge
    coords = []
    for name, e in edges:
        ob = bpy.data.objects.get(name)
        if ob is None:
            continue
        try:
            pts = trimedge.points(name, e, 33)
        except (ValueError, IndexError):
            continue
        for a, b in zip(pts, pts[1:]):
            coords += [tuple(a), tuple(b)]
    if not coords:
        return
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINES', {"pos": coords})
    gpu.state.depth_test_set('NONE')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth", 4.0)
    shader.uniform_float("color", (1.0, 0.85, 0.1, 1.0))
    batch.draw(shader)


def register():
    global _handle
    bpy.utils.register_class(SURFCORE_OT_edge_box)
    _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    bpy.utils.unregister_class(SURFCORE_OT_edge_box)
