# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate > Dynamic Section, as Alias 2027.1 (compared 2026-12-13, alias_check/DYNAMIC_SECTION_2027.md).

Alias' tool clip: "View a cross section of surfaces or meshes by dragging a plane through the model ... a series of
parallel planes with a distance between them specified by Step Size."

As in Alias:
- The tool starts with the picked surfaces; a click on a surface adds it or takes it out again (prompt: "Use manipulator
  to define sections or use mouse to select/unselect surfaces ..."). The sections are drawn red, live.
- The Dynamic Section Control (top of the Surfacing sidebar): Number of Planes 1, Step Size 10 mm, Curvature Scale 1,
  Curvature Samples 50, Persistent Sections off, Picked Plane (a construction plane gives the section plane); Section
  Origin Translate (mm) and Rotate (deg); the buttons Curvature On / Off, Geom, Create Planes, Rotation Reset.
- First start: Translate = the centre of the picked surfaces' CV bounding box; later starts keep the last Translate,
  Rotate starts at 0 (Alias).
- Rotate (0, 0, 0) is a horizontal plane (normal +Z); the rotation turns X first, then Y, then Z (Euler 'XYZ'). Plane k
  (0 .. n-1) lies at Translate + k Step along the normal (one side only).
- Geom: a group xsec_group (#2 ...) at the top with one curve per section piece, xsec (#2 ...): degree 3, cubic pieces
  (interior knots of multiplicity 3, tangent continuous), on the section within 1e-5 mm (Alias' curves: 1e-5 mm).
- Leaving the tool (Esc, Enter, right click) removes the sections unless Persistent Sections is on.
- The manipulator (Alias' help): drag an arrow to move the plane along it, a ball to turn the plane about its axis; a click on a small
  square puts the plane across that axis; the centre moves freely, or turns freely after a click on a ball (a click on an arrow: moves
  again). With Clip Offset the second plane has an arrow of its own. A number typed after a click or a drag is the amount from where
  the handle was (mm or degrees). Its looks, sizes and 0.25 degree per pixel are those of the construction plane's (planeman.py,
  compared in Alias); Dynamic Section's own drags were not compared.
- Meshes are cut too: polylines through the cut edges; Geom gives curves of degree 1 for them, the combs leave them out.
"""
import json
import math
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty
from . import planeman
from . import viewmath as view3d_utils
from mathutils import Euler, Matrix, Vector

SECTION_COLOR = (0.95, 0.12, 0.12, 1.0)
CURVATURE_COLOR = (0.9, 0.25, 0.9, 1.0)
GEOM_TOL_MM = 1e-5                    # Alias' section curves meet the section within 1e-5 mm
COMB_MM2 = 100.0                      # comb length = curvature x Curvature Scale x 100 mm^2 (not compared with Alias)
STATE = {"op": None, "lines": None, "combs": None, "key": None, "version": 0, "handle": None, "handle_px": None, "fits": {}}


def _sc():
    import sys
    return sys.modules[__package__].sc


def settings(context=None):
    return (context or bpy.context).scene.surfcore_dynsec


def can_cut(ob):
    """A surface, or a mesh with faces that is not a part of Surfcore's own objects."""
    from . import is_surface
    from .devmap import plain_mesh
    return ob is not None and (is_surface(ob) or plain_mesh(ob) and len(ob.data.polygons) > 0)


def picked(context):
    """The picked surfaces and meshes, in the order of the picks."""
    from .surftools import _pick_order
    order = {n: i for i, n in enumerate(_pick_order)}
    return sorted((o for o in context.selected_objects if can_cut(o)), key=lambda o: order.get(o.name, -1))


def surfaces(ds):
    try:
        names = json.loads(ds.surfaces or "[]")
    except ValueError:
        names = []
    return [o for o in (bpy.data.objects.get(n) for n in names) if can_cut(o)]


def set_surfaces(ds, obs):
    ds.surfaces = json.dumps([o.name for o in obs])


def frame(ds):
    """(origin, rotation matrix): the plane's normal is the matrix's third column."""
    o = Vector((ds.tx, ds.ty, ds.tz))
    R = Euler(tuple(ds.rotate), 'XYZ').to_matrix()
    return o, R


def planes(ds):
    o, R = frame(ds)
    n = R.col[2]
    return [(o + n * (ds.step * k), R) for k in range(max(1, ds.number))]


def hull_points(ob):
    """The CVs of a surface, the vertices of a mesh, in the world."""
    from . import is_surface
    if is_surface(ob):
        from .surfedit import sworld
        return np.array(sworld(ob)[6], dtype=float)
    from . import meshcore as mc
    return np.asarray(mc.world(ob, mc.positions(ob.data)), dtype=float)


def cv_centre(obs):
    P = np.vstack([hull_points(o) for o in obs])
    return 0.5 * (P.min(axis=0) + P.max(axis=0))


def _plane_surface(o, R, half):
    X, Y = R.col[0] * half, R.col[1] * half
    pts = [tuple(map(float, o + X * a + Y * b)) for a in (-1.0, 1.0) for b in (-1.0, 1.0)]
    return _sc().bezier_surface(2, 2, pts)


def mesh_section(V, T, o, n):
    """The polylines (closed ones end where they start) along which the plane (o, n) cuts the triangles T of the points V."""
    d = (np.asarray(V, dtype=float) - o) @ n
    up = d >= 0.0                                        # (a vertex on the plane counts as above it)
    T = np.asarray(T)
    T = T[up[T].any(axis=1) & ~up[T].all(axis=1)]
    if not len(T):
        return []
    E = np.sort(np.stack([T, np.roll(T, -1, axis=1)], axis=2), axis=2)           # triangles x 3 edges x 2
    cut = up[E[:, :, 0]] != up[E[:, :, 1]]                # two edges of every triangle
    uniq, ids = np.unique(E[cut], axis=0, return_inverse=True)
    a, b = uniq[:, 0], uniq[:, 1]
    t = (d[a] / (d[a] - d[b]))[:, None]
    P = V[a] + t * (V[b] - V[a])
    links = [[] for _ in range(len(uniq))]
    for i, j in ids.reshape(-1, 2).tolist():
        links[i].append(j)
        links[j].append(i)
    out, seen = [], set()
    for s in sorted(range(len(links)), key=lambda i: len(links[i]) == 2):          # ends (and forks) first, then the closed ones
        for first in links[s]:
            if (s, first) in seen:
                continue
            line, i, j = [s], s, first
            while True:
                seen.update({(i, j), (j, i)})
                line.append(j)
                on = [q for q in links[j] if (j, q) not in seen] if len(links[j]) == 2 else []
                if not on:
                    break
                i, j = j, on[0]
            pts = P[line]
            keep = np.concatenate([[True], np.linalg.norm(np.diff(pts, axis=0), axis=1) > 0.0])
            if keep.sum() >= 2:
                out.append([tuple(map(float, p)) for p in pts[keep]])
    return out


def cut(ob, planes_):
    """[(plane index, world points)]: where the planes (origin, rotation) cut a surface (inside its trim) or a mesh."""
    from . import is_surface
    out = []
    if not is_surface(ob):
        from . import meshcore as mc
        V, T, _F = mc.arrays(ob)
        V = np.asarray(V, dtype=float)
        for k, (org, R) in enumerate(planes_):
            out += [(k, pts) for pts in mesh_section(V, T, np.array(org), np.array(R.col[2]))]
        return out
    from .diagnose import face_of
    from .evaluate import clip_chain
    sc = _sc()
    S, loops = face_of(ob)
    P = np.array(S[6], dtype=float)
    for k, (org, R) in enumerate(planes_):
        n = np.array(R.col[2])
        d = (P - np.array(org)) @ n
        if d.min() > 1e-12 or d.max() < -1e-12:      # the CV hull is on one side: no section
            continue
        half = 1.2 * float(np.max(np.linalg.norm(P - np.array(org), axis=1))) + 1e-9
        for ch in sc.intersect_surfaces(S, _plane_surface(org, R, half), 32):
            for pts in clip_chain(S, loops, ch):
                if len(pts) >= 2:
                    pts = [tuple(map(float, p)) for p in pts]
                    if np.linalg.norm(np.subtract(pts[0], pts[-1])) > 1e-9 * (1.0 + np.linalg.norm(pts[0])):
                        pts[0] = _snap_end(S, np.array(org), n, pts[0])     # open: ends exactly on the edge
                        pts[-1] = _snap_end(S, np.array(org), n, pts[-1])
                    out.append((k, pts))
    return out


def sections(ds, obs=None):
    """[(object name, plane index, world points)]: the section pieces inside the trims."""
    pl = planes(ds)
    return [(o.name, k, pts) for o in (surfaces(ds) if obs is None else obs) for k, pts in cut(o, pl)]


def _snap_end(S, o, n, p):
    """A section end near the surface's boundary moved exactly onto it: the root of the plane equation along that
    boundary edge (the marched end can lie off the edge by a few hundredths of a mm). Next to a corner both edges are
    tried and the nearest root counts (until 2026-12-27 the first edge: a section across the corner lost its length, its ends up to
    0.5 mm off, in metre scenes, where the limit was 10 mm)."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    (u0, u1), (v0, v1) = (ku[du], ku[-du - 1]), (kv[dv], kv[-dv - 1])
    u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
    p = np.asarray(p, dtype=float)
    size = float(np.linalg.norm(np.ptp(np.asarray(S[6], dtype=float), axis=0))) or 1.0
    best = None
    for val, lo, hi, along, t, (lo_t, hi_t) in ((u, u0, u1, False, v, (v0, v1)), (v, v0, v1, True, u, (u0, u1))):
        edge = lo if abs(val - lo) < 1e-3 * (hi - lo) else hi if abs(val - hi) < 1e-3 * (hi - lo) else None
        if edge is None:
            continue

        def at(t):
            q = np.array(sc.surface_eval(S, [(t, edge) if along else (edge, t)])[0][0], dtype=float)
            return q, float((q - o) @ n)
        h = 1e-7 * (hi_t - lo_t)
        for _ in range(40):
            f = at(t)[1]
            step = h if t + h <= hi_t else -h
            df = (at(t + step)[1] - f) / step
            if abs(df) < 1e-300:
                break
            t2 = min(max(t - f / df, lo_t), hi_t)
            if abs(t2 - t) < 1e-15 * (hi_t - lo_t):
                t = t2
                break
            t = t2
        q, f = at(t)
        d = float(np.linalg.norm(q - p))
        if abs(f) <= 1e-7 * size and d <= 1e-2 * size and (best is None or d < best[0]):
            best = (d, q)
    # no root on an edge near the end: the marched point stays
    return tuple(map(float, p if best is None else best[1]))


# --------------------------------------------------------------------------- section curves (Geom)

def _onto_section(S, o, n, q, iters=40):
    """The point of the surface's section by the plane (o, n) nearest q (alternating projections)."""
    sc = _sc()
    q = np.asarray(q, dtype=float)
    p = q
    for _ in range(iters):
        u, v, _d = sc.surface_closest(S, tuple(map(float, q)))
        p = np.array(sc.surface_eval(S, [(u, v)])[0][0], dtype=float)
        dq = float((p - o) @ n)
        q2 = p - dq * n
        if np.linalg.norm(q2 - q) < 1e-13 * (1.0 + np.linalg.norm(q)):
            q = q2
            break
        q = q2
    return q, (u, v)


def _tangent(S, n, p, hint):
    sc = _sc()
    u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
    nrm = np.array(sc.surface_eval(S, [(u, v)])[1][0], dtype=float)
    t = np.cross(nrm, n)
    L = np.linalg.norm(t)
    if L < 1e-12:
        t = np.asarray(hint, dtype=float)
        L = np.linalg.norm(t)
    t = t / max(L, 1e-300)
    return t if t @ hint >= 0 else -t


SPLITS = 60                             # section_curve: splits between two section points at most


def section_curve(S, o, n, pts, tol):
    """A degree-3 curve through the section points `pts` (exact, in order): cubic pieces with the section's tangents
    (tangent continuous, knots of multiplicity 3 at the chord lengths), split until each piece's middle lies within
    tol of the section. Returns the curve tuple (3, knots, cvs, None)."""
    o, n = np.asarray(o, dtype=float), np.asarray(n, dtype=float)
    P = [np.asarray(p, dtype=float) for p in pts]
    keep = [P[0]]                                    # drop repeated points
    for p in P[1:]:
        if np.linalg.norm(p - keep[-1]) > 1e-9 * (1.0 + np.linalg.norm(p)):
            keep.append(p)
    P = keep
    if len(P) < 2:
        raise ValueError("section piece too short")
    closed = len(P) > 2 and np.linalg.norm(P[0] - P[-1]) < 1e-7 * (1.0 + np.linalg.norm(P[0]))
    if closed:
        P[-1] = P[0]
    hints = [P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)] for i in range(len(P))]
    if closed:
        hints[0] = hints[-1] = P[1] - P[-2]
    T = [_tangent(S, n, p, h) for p, h in zip(P, hints)]
    if closed:
        T[-1] = T[0]
    pieces = []                                       # (p0, c1, c2, p1, chord)
    # splits of one step between section points at most: where the plane meets a saddle (the section crosses itself, its
    # tangent there is no direction) the middles jump between the branches and every half was split again (Blender hung)
    budget = [0]

    def piece(a, ta, b, tb, depth):
        L = float(np.linalg.norm(b - a))
        c1, c2 = a + ta * (L / 3.0), b - tb * (L / 3.0)
        mid = 0.125 * (a + 3 * c1 + 3 * c2 + b)
        if depth < 14 and L > 0 and budget[0] < SPLITS:
            budget[0] += 1
            q, _uv = _onto_section(S, o, n, mid)
            if np.linalg.norm(q - mid) > tol:
                tq = _tangent(S, n, q, b - a)
                piece(a, ta, q, tq, depth + 1)
                piece(q, tq, b, tb, depth + 1)
                return
        pieces.append((a, c1, c2, b, L))

    for i in range(len(P) - 1):
        budget[0] = 0
        piece(P[i], T[i], P[i + 1], T[i + 1], 0)
    cvs = [pieces[0][0]]
    knots = [0.0] * 4
    s = 0.0
    for j, (_a, c1, c2, b, L) in enumerate(pieces):
        cvs += [c1, c2, b]
        s += max(L, 1e-12)
        knots += [s] * (4 if j == len(pieces) - 1 else 3)
    return (3, knots, [tuple(map(float, c)) for c in cvs], None)


def polyline_curve(pts):
    """A curve of degree 1 through the points, its parameter the length along them."""
    P = np.asarray(pts, dtype=float)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return (1, [0.0, *map(float, s), float(s[-1])], [tuple(map(float, p)) for p in P], None)


def make_geom(context, ds):
    """Geom: the sections as curves in a new group xsec_group (Alias). Returns the curve objects."""
    from . import is_surface, to_local
    from .curves import new_curve_object, rebuild_display, write_curve
    from .diagnose import face_of
    from .groups import alias_name
    from .importing import _parent, new_group
    from .units import mm_per_unit
    tol = GEOM_TOL_MM / mm_per_unit(context.scene)
    secs = sections(ds)
    if not secs:
        return []
    g = new_group(context, alias_name("xsec_group"))
    made = []
    pl = planes(ds)
    faces = {}
    for name, k, pts in secs:
        org, R = pl[k]
        try:
            if is_surface(bpy.data.objects[name]):
                if name not in faces:
                    faces[name] = face_of(bpy.data.objects[name])
                crv = section_curve(faces[name][0], np.array(org), np.array(R.col[2]), pts, tol)
            else:
                crv = polyline_curve(pts)
        except (ValueError, RuntimeError):
            continue
        ob = new_curve_object(context, alias_name("xsec"), "CV", crv[2][0])
        write_curve(ob, (crv[0], crv[1], to_local(ob, crv[2]), None), controls=False)
        rebuild_display(ob)
        _parent(ob, g)
        made.append(ob)
    if not made:
        bpy.data.objects.remove(g)
    return made


def make_planes(context, ds):
    """Create Planes: a construction plane at every section plane."""
    from .groups import alias_name
    obs = surfaces(ds)
    size = 0.2
    if obs:
        P = np.vstack([hull_points(o) for o in obs])
        size = 0.5 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or size
    made = []
    for org, R in planes(ds):
        ob = bpy.data.objects.new(alias_name("xsec_plane"), None)
        ob.empty_display_type = 'CUBE'
        ob.empty_display_size = size
        M = R.to_4x4()
        M.translation = org
        ob.matrix_world = M
        ob.scale = (1.0, 1.0, 0.001)
        ob["sc_construction"] = "PLANE"
        context.collection.objects.link(ob)
        made.append(ob)
    return made


# --------------------------------------------------------------------------- display

def invalidate(geometry=True):
    """Sections measured again (an object changed, or, geometry False, an option)."""
    STATE["key"] = None
    STATE["version"] += 1
    if geometry:
        STATE["fits"].clear()


def _redraw():
    try:
        for w in bpy.context.window_manager.windows:
            for a in w.screen.areas:
                if a.type in ('VIEW_3D', 'PROPERTIES', 'TEXT_EDITOR'):
                    a.tag_redraw()
    except (AttributeError, ReferenceError):
        pass


def _changed(self, context):
    invalidate(False)
    _clip(context)
    _redraw()


def _clip(context=None):
    """The Visual Clip group: the views follow the section plane (visualclip.apply)."""
    try:
        from . import visualclip
        scene = (context or bpy.context).scene
        if scene.surfcore_dynsec.vclip or any(rv.use_clip_planes and visualclip.ours(rv)
                                              for _a, rv in visualclip._views()):
            visualclip.apply(scene)
    except (AttributeError, ReferenceError) as e:
        print(f"surfcore: dynamic section visual clip: {e!r}")


def _comb_lines(ds, secs):
    return comb_lines(secs, planes(ds), ds.curv_samples, ds.curv_scale)


def _apart(pts, least):
    """The points without those nearer than `least` to the one before (a plane along an edge gives points 1e-6 mm apart, whose directions
    are noise: the comb had quills of kilometres there). The ends stay."""
    P = [np.asarray(p, dtype=float) for p in pts]
    keep = [P[0]]
    for p in P[1:-1]:
        if np.linalg.norm(p - keep[-1]) > least:
            keep.append(p)
    if len(keep) > 1 and np.linalg.norm(P[-1] - keep[-1]) <= least:
        keep.pop()
    return [*keep, P[-1]]


def comb_lines(secs, pl, samples, scale):
    """Curvature combs on the sections: Curvature Samples quills per section, Curvature Scale x 100 mm^2 per 1/mm (pl: the planes)."""
    from . import is_surface
    from .diagnose import face_of
    from .measure import curvature_at
    from .units import mm_per_unit
    mm = mm_per_unit(bpy.context.scene)
    unit = COMB_MM2 / (mm * mm)                       # scene units^2
    out = []
    faces = {}
    for name, k, pts in secs:
        if not is_surface(bpy.data.objects.get(name)):   # (a mesh's section has corners, no curvature)
            continue
        key = (name, k, len(pts), tuple(round(float(c), 9) for c in (*pl[k][0], *pl[k][1].col[2])), tuple(round(c, 9) for c in pts[0]), tuple(round(c, 9) for c in pts[-1]))
        crv = STATE["fits"].get(key)
        if crv is None:
            if name not in faces:
                faces[name] = face_of(bpy.data.objects[name])
            S = faces[name][0]
            org, R = pl[k]
            try:
                crv = section_curve(S, np.array(org), np.array(R.col[2]), _apart(pts, 1e-3 / mm), 1e-3 / mm)
            except (ValueError, RuntimeError):
                continue
            if len(STATE["fits"]) > 400:
                STATE["fits"].clear()
            STATE["fits"][key] = crv
        a, b = crv[1][0], crv[1][-1]
        tips = []
        for t in np.linspace(a, b, max(2, samples)):
            kk, p, c = curvature_at(crv, float(t))
            if c is None:
                tip = p
            else:
                d = p - c
                tip = p + d / np.linalg.norm(d) * kk * scale * unit
            out += [tuple(p), tuple(tip)]
            tips.append(tuple(tip))
        for t0, t1 in zip(tips[:-1], tips[1:]):
            out += [t0, t1]
    return out


def _draw():
    scene = bpy.context.scene
    ds = getattr(scene, "surfcore_dynsec", None)
    if ds is None or not ds.shown:
        return
    key = (STATE["version"], ds.surfaces, ds.number, round(ds.step, 12), ds.tx, ds.ty, ds.tz, tuple(ds.rotate),
           ds.curvature, ds.curv_samples, ds.curv_scale)
    if STATE["lines"] is None or STATE["key"] != key:
        try:
            secs = sections(ds)
        except Exception as e:                        # never break drawing
            print(f"surfcore: dynamic section: {e!r}")
            secs = []
        coords = []
        for _n, _k, pts in secs:
            for a, b in zip(pts[:-1], pts[1:]):
                coords += [a, b]
        STATE["lines"] = coords
        try:
            STATE["combs"] = _comb_lines(ds, secs) if ds.curvature else []
        except Exception as e:
            print(f"surfcore: dynamic section combs: {e!r}")
            STATE["combs"] = []
        STATE["key"] = key
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])

    def lines(coords, color, width):
        if coords:
            shader.uniform_float("lineWidth", width)
            shader.uniform_float("color", color)
            batch_for_shader(shader, 'LINES', {"pos": coords}).draw(shader)
    lines(STATE["lines"], CURVATURE_COLOR if ds.curvature else SECTION_COLOR, 2.0)
    lines(STATE["combs"], CURVATURE_COLOR, 1.0)
    if STATE["op"] is not None:                      # the section plane while the tool runs
        o, R = frame(ds)
        s = _plane_size(ds)
        for at in (o, offset_origin(ds)):
            if at is not None:
                q = [at + (R.col[0] * a + R.col[1] * b) * (0.5 * s) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                lines([tuple(x) for i in range(4) for x in (q[i], q[(i + 1) % 4])], (1.0, 0.9, 0.2, 1.0), 1.5)
    gpu.state.blend_set('NONE')


def _plane_size(ds):
    obs = surfaces(ds)
    if not obs:
        return 0.05
    P = np.vstack([hull_points(o) for o in obs])
    return 0.2 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 0.05


# --------------------------------------------------------------------------- the manipulator

REACH = {"center": 8.0, "circle": 12.0, "arrow": 15.0, "icon": 10.0, "offset": 12.0}      # pixels, as planeman.hit
CLICK_PX = 3.0                                       # a press that moves less is a click


def _plane(ds):
    """What the construction plane's manipulator asks of a plane."""
    o, R = frame(ds)
    return SimpleNamespace(matrix_world=Matrix.LocRotScale(o, R, None))


def offset_origin(ds):
    """Where the second clipping plane lies (Clip Offset), or None."""
    if not (ds.vclip and ds.vclip_use_offset):
        return None
    o, R = frame(ds)
    return o + R.col[2] * (-ds.vclip_offset if ds.vclip_flip else ds.vclip_offset)


def layout(ds, region, rv3d):
    """{(kind, axis): place in the region}: the centre, per axis an arrow (move) and a ball (turn), on X and Y a small square (the plane
    across that axis), the second clipping plane's arrow. Empty behind the view."""
    L = planeman.layout(_plane(ds), region, rv3d)
    if L is None:
        return {}
    L = {k: p for k, p in L.items() if k[0] != "square"}
    at = offset_origin(ds)
    q = view3d_utils.location_3d_to_region_2d(region, rv3d, at) if at is not None else None
    if q is not None and ("arrow", 2) in L:
        L[("offset", 2)] = q
    return L


def hit(ds, region, rv3d, mouse):
    """The handle (kind, axis) under the mouse, or None."""
    m = Vector(mouse)
    near = [((p - m).length / REACH[key[0]], key[0] == "center", key) for key, p in layout(ds, region, rv3d).items()]
    near = [x for x in near if x[0] <= 1.0]
    return min(near, key=lambda x: x[:2])[2] if near else None


def place(ds, o, R):
    """The section plane at o with the rotation R (the Euler angles nearest the ones it has)."""
    ds.tx, ds.ty, ds.tz = o
    ds.rotate = R.to_euler('XYZ', Euler(tuple(ds.rotate), 'XYZ'))


def state_of(ds):
    """What a drag changes: (origin, rotation, Clip Offset)."""
    return (*frame(ds), ds.vclip_offset)


def put_back(ds, start):
    place(ds, *start[:2])
    ds.vclip_offset = start[2]


def drag(ds, key, start, region, rv3d, m0, m1, turn=False, to=None):
    """The plane after the handle `key` went from m0 to m1 (region pixels); start: state_of before the drag; turn: the centre turns the
    plane instead of moving it; to: the point the centre goes to (a snap)."""
    o, R, off = start
    kind, i = key
    if kind == "offset":
        n = R.col[2] * (-1.0 if ds.vclip_flip else 1.0)
        ds.vclip_offset = max(0.0, off + planeman.axis_drag(region, rv3d, m0, m1, o + n * off, n))
    elif kind == "center" and turn:                   # as a ball under the mouse: about the view's own axes
        V = rv3d.view_matrix.to_3x3().normalized()
        a = math.radians(planeman.DEG_PER_PX)
        place(ds, o, Matrix.Rotation(a * (m1[0] - m0[0]), 3, V.row[1]) @ Matrix.Rotation(-a * (m1[1] - m0[1]), 3, V.row[0]) @ R)
    elif kind == "center":
        at = view3d_utils.region_2d_to_location_3d
        place(ds, to if to is not None else o + at(region, rv3d, m1, o) - at(region, rv3d, m0, o), R)
    else:
        M = planeman.dragged(Matrix.LocRotScale(o, R, None), 1.0, key, region, rv3d, m0, m1)
        place(ds, M.translation, M.to_3x3())


def click(ds, key):
    """A click on a handle: a square puts the plane across its axis."""
    if key[0] == "icon":
        o, R = frame(ds)
        place(ds, o, planeman.make_normal(Matrix.LocRotScale(o, R, None), key[1]).to_3x3())


def typed(ds, key, start, value):
    """The handle `key` moved by `value` (mm, degrees) from `start`."""
    from .units import mm_per_unit
    o, R, off = start
    d = value / mm_per_unit(bpy.context.scene)
    if key[0] == "arrow":
        place(ds, o + R.col[key[1]] * d, R)
    elif key[0] == "circle":
        place(ds, o, Matrix.Rotation(math.radians(value), 3, R.col[key[1]]) @ R)
    elif key[0] == "offset":
        ds.vclip_offset = max(0.0, off + d)


def _draw_px():
    """The manipulator, at one size on the screen."""
    op, ctx = STATE["op"], bpy.context
    region, rv3d = ctx.region, ctx.region_data
    ds = getattr(ctx.scene, "surfcore_dynsec", None)
    if op is None or ds is None or region is None or rv3d is None:
        return
    L = layout(ds, region, rv3d)
    if not L:
        return
    import blf
    sel, turn = getattr(op, "sel", None), getattr(op, "turn", False)
    planeman.draw_handles(_plane(ds), L, region, rv3d, sel, "Free rotate" if turn else "Free move")
    if sel is not None and op.typed:
        q = L.get(sel, L[("center", None)])
        blf.size(0, 13)
        blf.color(0, 1.0, 1.0, 1.0, 1.0)
        blf.position(0, q.x + 14, q.y - 18, 0)
        blf.draw(0, f"{op.typed} {'deg' if sel[0] == 'circle' else 'mm'}")


# --------------------------------------------------------------------------- the tool

PROMPT = "Dynamic Section: use the manipulator to define sections (arrows move, balls turn, squares: across that axis; then type an " \
         "amount), or click surfaces / meshes to select or unselect them   Esc / Enter: done"


class SURFCORE_OT_dynamic_section(bpy.types.Operator):
    """Dynamic Section (Alias: Evaluate): live sections of the picked surfaces and meshes by a plane (or several, Step Size
    apart); click objects to add or remove them, drag the manipulator's handles; Geom makes curves"""
    bl_idname = "surfcore.dynamic_section"
    bl_label = "Dynamic Section"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        ds = settings(context)
        if STATE["op"] is not None:
            STATE["op"] = None                       # a second start replaces the first
        obs = picked(context)
        set_surfaces(ds, obs)
        if obs and not ds.started:                   # Alias: the first start centres the plane on the picks
            c = cv_centre(obs)
            ds.tx, ds.ty, ds.tz = map(float, c)
            ds.started = True
        ds.rotate = (0.0, 0.0, 0.0)                  # Alias: Rotate back to 0 at every start
        ds.shown = True
        self.area = context.area
        self.reset()
        STATE["op"] = self
        from .prompts import running
        running(self, self._finish)              # another tool chosen: the sections end as with Esc
        invalidate()
        _clip(context)
        context.window_manager.modal_handler_add(self)
        if context.workspace is not None:
            context.workspace.status_text_set(PROMPT)
        _redraw()
        return {'RUNNING_MODAL'}

    def reset(self):
        self.drag = None                             # {"key", "from": state_of, "mouse", "moved", "lock"}
        self.sel, self.base, self.typed = None, None, ""        # the handle last used, the plane before that, the amount typed
        self.turn = False                            # the centre turns the plane (a ball was clicked last)

    def execute(self, context):                      # scripted: the sections of the picked surfaces, no modal
        ds = settings(context)
        obs = picked(context)
        set_surfaces(ds, obs)
        if obs and not ds.started:
            ds.tx, ds.ty, ds.tz = map(float, cv_centre(obs))
            ds.started = True
        ds.shown = True
        invalidate()
        return {'FINISHED'}

    def _finish(self, context):
        ds = settings(context)
        if STATE["op"] is self:
            STATE["op"] = None
            if not ds.persistent:
                ds.shown = False
            _clip(context)                           # the clip goes with the tool unless Persistent Visual Clip
        if context.workspace is not None:
            context.workspace.status_text_set(None)
        _redraw()
        return {'FINISHED'}

    def modal(self, context, event):
        from .prompts import _viewport_at
        if STATE["op"] is not self:              # replaced, or another tool chosen (its _finish has run)
            return {'CANCELLED'}
        vp = _viewport_at(context, event)
        ds = settings(context)
        if self.drag is not None:                    # (a drag goes on in the view it began in)
            region, rv3d = self.drag["view"]
            return self.step(context, ds, region, rv3d, (event.mouse_x - region.x, event.mouse_y - region.y), event.type, event.value,
                             alt=event.alt, ctrl=event.ctrl) or {'RUNNING_MODAL'}
        if vp is not None and self.key_in(ds, event.type, event.value, event.unicode):
            _redraw()
            return {'RUNNING_MODAL'}
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self._finish(context)
        if vp is None:
            return {'PASS_THROUGH'}                  # sidebar (the control), headers, other areas
        _win, area, region = vp
        rv3d = region.data
        mouse = Vector((event.mouse_x - region.x, event.mouse_y - region.y))
        if event.type == 'RIGHTMOUSE' and event.value == 'PRESS':
            return self._finish(context)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            if self.step(context, ds, region, rv3d, mouse, 'LEFTMOUSE', 'PRESS'):
                return {'RUNNING_MODAL'}
            ob = _surface_under(context, region, rv3d, mouse)
            if ob is not None:
                obs = surfaces(ds)
                if ob in obs:
                    obs.remove(ob)
                else:
                    obs.append(ob)
                    if not ds.started:
                        ds.tx, ds.ty, ds.tz = map(float, cv_centre(obs))
                        ds.started = True
                set_surfaces(ds, obs)
                invalidate()
                _redraw()
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def step(self, context, ds, region, rv3d, mouse, kind, value, alt=False, ctrl=False):
        """One mouse event at `mouse` (region pixels) for the manipulator (needs no window); None: not its business."""
        g = self.drag
        if g is None:
            key = hit(ds, region, rv3d, mouse) if kind == 'LEFTMOUSE' and value == 'PRESS' else None
            if key is None:
                return None
            self.drag = {"key": key, "from": state_of(ds), "mouse": tuple(mouse), "moved": False, "lock": {}, "view": (region, rv3d)}
            return {'RUNNING_MODAL'}
        if kind in {'ESC', 'RIGHTMOUSE'} and value == 'PRESS':
            put_back(ds, g["from"])
            self.drag = None
        elif kind in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'} or kind == 'LEFTMOUSE' and value == 'RELEASE':
            g["moved"] |= (Vector(mouse) - Vector(g["mouse"])).length >= CLICK_PX
            if g["moved"] and g["key"][0] != "icon":
                to = None
                if g["key"][0] == "center" and not self.turn and (alt or ctrl):       # Alt / Ctrl: the grid, points, curves
                    from .curves import drag_point
                    to = Vector(drag_point(context, region, rv3d, g["from"][0], g["mouse"], tuple(mouse), alt, ctrl, g["lock"])[0])
                drag(ds, g["key"], g["from"], region, rv3d, g["mouse"], tuple(mouse), self.turn, to)
            if kind == 'LEFTMOUSE':
                if not g["moved"]:
                    click(ds, g["key"])
                    if g["key"][0] in ("arrow", "circle"):       # Alias: then the centre moves / turns freely
                        self.turn = g["key"][0] == "circle"
                self.sel, self.base, self.typed = (g["key"], g["from"], "") if g["key"][0] in ("arrow", "circle", "offset") else (None, None, "")
                self.drag = None
        _redraw()
        return {'RUNNING_MODAL'}

    def key_in(self, ds, kind, value, char):
        """A key for the amount of the handle last used; False: not its business."""
        if self.sel is None or value != 'PRESS':
            return False
        if char and char in "0123456789.-" or kind == 'BACK_SPACE' and self.typed:
            self.typed = self.typed[:-1] if kind == 'BACK_SPACE' else self.typed + char
            try:
                x = float(self.typed or 0.0)
            except ValueError:                       # "-", "." or not a number yet
                return True
            typed(ds, self.sel, self.base, x)
            return True
        if self.typed and kind in {'RET', 'NUMPAD_ENTER', 'ESC'}:
            if kind == 'ESC':
                put_back(ds, self.base)
            self.sel, self.base, self.typed = None, None, ""
            return True
        return False


def _surface_under(context, region, rv3d, mouse):
    from .borders import scene_ray_cast
    org = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, _loc, _n, _i, ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), org, d)
    if not hit or ob is None:
        return None
    owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
    return owner if can_cut(owner) else None


class SURFCORE_OT_dynamic_section_action(bpy.types.Operator):
    """Dynamic Section Control buttons (Alias): Curvature On / Off, Geom, Create Planes, Rotation Reset, Clear"""
    bl_idname = "surfcore.dynamic_section_action"
    bl_label = "Dynamic Section"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[("CURVATURE", "Curvature", ""), ("GEOM", "Geom", ""), ("PLANES", "Create Planes", ""),
                                ("RESET", "Rotation Reset", ""), ("CLEAR", "Clear", "")], options={'SKIP_SAVE'})

    def execute(self, context):
        ds = settings(context)
        if self.action == "CURVATURE":
            ds.curvature = not ds.curvature
        elif self.action == "RESET":
            ds.rotate = (0.0, 0.0, 0.0)
        elif self.action == "CLEAR":
            ds.shown = STATE["op"] is not None
            invalidate()
        elif self.action == "GEOM":
            made = make_geom(context, ds)
            self.report({'INFO'}, f"Dynamic Section: {len(made)} section curve(s) in "
                                  f"{made[0].parent.name if made else 'no group'}")
        elif self.action == "PLANES":
            made = make_planes(context, ds)
            self.report({'INFO'}, f"Dynamic Section: {len(made)} construction plane(s)")
        _redraw()
        return {'FINISHED'}


def _plane_items(self, context):
    items = [("NONE", "None", "No construction plane")]
    for o in context.scene.objects if context is not None else ():
        if o.get("sc_construction") == "PLANE":
            items.append((o.name, o.name, "Put the section plane on this construction plane"))
    return items


def _picked_plane(self, context):
    ob = bpy.data.objects.get(self.picked_plane) if self.picked_plane != "NONE" else None
    if ob is not None:
        M = ob.matrix_world.normalized()
        self.tx, self.ty, self.tz = M.translation
        self.rotate = M.to_euler('XYZ')
    _changed(self, context)


def draw_control(layout, context):
    """The Dynamic Section Control (Alias' control window), at the top of the Surfacing sidebar while the tool runs or
    persistent sections are shown. True when drawn."""
    ds = getattr(context.scene, "surfcore_dynsec", None)
    clip_left = ds is not None and ds.vclip and ds.vclip_persistent
    if ds is None or not (STATE["op"] is not None or ds.shown or clip_left):
        return False
    L = layout.box()
    L.label(text="Dynamic Section Control", icon='SETTINGS')
    if STATE["op"] is None:
        if ds.shown:
            L.label(text="Persistent sections shown")
            L.operator("surfcore.dynamic_section_action", text="Clear").action = "CLEAR"
        if clip_left:
            L.prop(ds, "vclip", text="Persistent Visual Clip (uncheck: off)")
        return True
    col = L.column(align=True)
    col.label(text="Sections")
    col.prop(ds, "number")
    col.prop(ds, "step")
    col.prop(ds, "curv_scale")
    col.prop(ds, "curv_samples")
    col.prop(ds, "persistent")
    col.prop(ds, "picked_plane")
    col = L.column(align=True)                     # Alias' Visual Clip group
    col.label(text="Visual Clip")
    col.prop(ds, "vclip")
    sub = col.column(align=True)
    sub.active = ds.vclip
    sub.prop(ds, "vclip_flip")
    sub.prop(ds, "vclip_use_offset")
    r = sub.row(align=True)
    r.active = ds.vclip and ds.vclip_use_offset
    r.prop(ds, "vclip_offset")
    sub.prop(ds, "vclip_persistent")
    col = L.column(align=True)                     # one value per row, as Alias' control window
    col.label(text="Section Origin")
    col.prop(ds, "tx", text="Translate X")
    col.prop(ds, "ty", text="Y")
    col.prop(ds, "tz", text="Z")
    col = L.column(align=True)
    for i, a in enumerate("XYZ"):
        col.prop(ds, "rotate", index=i, text=f"Rotate {a}" if i == 0 else a)
    col = L.column(align=True)
    col.operator("surfcore.dynamic_section_action", text="Curvature Off" if ds.curvature else "Curvature On"
                 ).action = "CURVATURE"
    col.operator("surfcore.dynamic_section_action", text="Geom").action = "GEOM"
    col.operator("surfcore.dynamic_section_action", text="Create Planes").action = "PLANES"
    col.operator("surfcore.dynamic_section_action", text="Rotation Reset").action = "RESET"
    L.label(text=f"{len(surfaces(ds))} surface(s) / mesh(es); Esc / Enter: done")
    return True


class SurfcoreDynSection(bpy.types.PropertyGroup):
    from .units import real_length_property as _rl
    surfaces: StringProperty(default="[]", options={'HIDDEN'})
    number: IntProperty(name="Number of Planes", default=1, min=1, soft_max=50, max=500, update=_changed,
                        description="Alias: 1. Sections at Translate and then every Step Size along the normal")
    step: _rl("sc_dsec_step", 0.01, name="Step Size", min=1e-9, update=_changed,
              description="Alias: 10 mm. Distance between the section planes")
    curv_scale: FloatProperty(name="Curvature Scale", default=1.0, min=0.0, soft_max=100.0, update=_changed,
                              description="Alias: 1. Length of the curvature combs")
    curv_samples: IntProperty(name="Curvature Samples", default=50, min=2, max=2000, update=_changed,
                              description="Alias: 50. Quills per section")
    persistent: BoolProperty(name="Persistent Sections", default=False,
                             description="Alias: off. The sections stay after the tool ends")
    picked_plane: EnumProperty(name="Picked Plane", items=_plane_items, update=_picked_plane,
                               description="A construction plane as the section plane")
    tx: _rl("sc_dsec_tx", 0.0, name="Translate X", update=_changed)
    ty: _rl("sc_dsec_ty", 0.0, name="Translate Y", update=_changed)
    tz: _rl("sc_dsec_tz", 0.0, name="Translate Z", update=_changed)
    rotate: FloatVectorProperty(name="Rotate", size=3, subtype='EULER', unit='ROTATION', update=_changed,
                                description="Alias: 0 0 0 (a horizontal plane); X first, then Y, then Z")
    curvature: BoolProperty(name="Curvature", default=False, update=_changed)
    vclip: BoolProperty(name="Visual Clip", default=False, update=_changed,
                        description="Alias: off. Clip the views at the section plane: the side the normal points to "
                                    "stays")
    vclip_flip: BoolProperty(name="Flip", default=False, update=_changed,
                             description="Alias: off. Keep the other side of the plane")
    vclip_use_offset: BoolProperty(name="Clip Offset", default=False, update=_changed,
                                   description="Alias: off. Show only a slab Clip Offset thick")
    vclip_offset: _rl("sc_dsec_vclip_offset", 0.1, name="Clip Offset", min=0.0, update=_changed,
                      description="Alias: 100 mm. The slab's thickness")
    vclip_persistent: BoolProperty(name="Persistent Visual Clip", default=False, update=_changed,
                                   description="Alias: off. The clip stays after the tool ends")
    started: BoolProperty(default=False, options={'HIDDEN'})
    shown: BoolProperty(default=False, options={'HIDDEN'}, update=_changed)
    del _rl


CLASSES = (SurfcoreDynSection, SURFCORE_OT_dynamic_section, SURFCORE_OT_dynamic_section_action)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_dynsec = bpy.props.PointerProperty(type=SurfcoreDynSection)
    STATE["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')
    STATE["handle_px"] = bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    STATE["op"] = None
    for h in ("handle", "handle_px"):
        if STATE[h] is not None:
            bpy.types.SpaceView3D.draw_handler_remove(STATE[h], 'WINDOW')
            STATE[h] = None
    if hasattr(bpy.types.Scene, "surfcore_dynsec"):
        del bpy.types.Scene.surfcore_dynsec
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
