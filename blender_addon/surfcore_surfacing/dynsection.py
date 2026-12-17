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
The manipulator: the origin with the plane's x (red), y (green) and normal (blue) axes; drag the normal's tip (or the
origin) to move the plane along its normal.
Not built: Alias' rotation handles, Visual Clip inside this control (Surfcore's Visual Clip is its own tool), meshes.
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty
from . import viewmath as view3d_utils
from mathutils import Euler, Matrix, Vector

SECTION_COLOR = (0.95, 0.12, 0.12, 1.0)
CURVATURE_COLOR = (0.9, 0.25, 0.9, 1.0)
GEOM_TOL_MM = 1e-5                    # Alias' section curves meet the section within 1e-5 mm
COMB_MM2 = 100.0                      # comb length = curvature x Curvature Scale x 100 mm^2 (not compared with Alias)
STATE = {"op": None, "lines": None, "combs": None, "key": None, "version": 0, "handle": None, "fits": {}}


def _sc():
    import sys
    return sys.modules[__package__].sc


def settings(context=None):
    return (context or bpy.context).scene.surfcore_dynsec


def surfaces(ds):
    from . import is_surface
    try:
        names = json.loads(ds.surfaces or "[]")
    except ValueError:
        names = []
    return [o for o in (bpy.data.objects.get(n) for n in names) if o is not None and is_surface(o)]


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


def cv_centre(obs):
    from .surfedit import sworld
    P = np.vstack([np.array(sworld(o)[6], dtype=float) for o in obs])
    return 0.5 * (P.min(axis=0) + P.max(axis=0))


def _plane_surface(o, R, half):
    X, Y = R.col[0] * half, R.col[1] * half
    pts = [tuple(map(float, o + X * a + Y * b)) for a in (-1.0, 1.0) for b in (-1.0, 1.0)]
    return _sc().bezier_surface(2, 2, pts)


def sections(ds, obs=None):
    """[(surface name, plane index, world points)]: the section pieces inside the trims."""
    from .diagnose import face_of
    from .evaluate import clip_chain
    sc = _sc()
    out = []
    obs = surfaces(ds) if obs is None else obs
    for o in obs:
        S, loops = face_of(o)
        P = np.array(S[6], dtype=float)
        for k, (org, R) in enumerate(planes(ds)):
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
                        out.append((o.name, k, pts))
    return out


def _snap_end(S, o, n, p):
    """A section end near the surface's boundary moved exactly onto it: the root of the plane equation along that
    boundary edge (the marched end can lie off the edge by a few hundredths of a mm)."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    (u0, u1), (v0, v1) = (ku[du], ku[-du - 1]), (kv[dv], kv[-dv - 1])
    u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
    eu, ev = 1e-3 * (u1 - u0), 1e-3 * (v1 - v0)
    fixed = None
    for val, lo, hi, e, which in ((u, u0, u1, eu, "u"), (v, v0, v1, ev, "v")):
        if abs(val - lo) < e:
            fixed = (which, lo)
        elif abs(val - hi) < e:
            fixed = (which, hi)
        if fixed:
            break
    if fixed is None:
        return p

    def at(t):
        uv = (fixed[1], t) if fixed[0] == "u" else (t, fixed[1])
        q = np.array(sc.surface_eval(S, [uv])[0][0], dtype=float)
        return q, float((q - o) @ n)
    t = v if fixed[0] == "u" else u
    lo_t, hi_t = (v0, v1) if fixed[0] == "u" else (u0, u1)
    h = 1e-7 * (hi_t - lo_t)
    for _ in range(40):
        q, f = at(t)
        _q2, f2 = at(min(t + h, hi_t) if t + h <= hi_t else t - h)
        df = (f2 - f) / (h if t + h <= hi_t else -h)
        if abs(df) < 1e-300:
            break
        t2 = min(max(t - f / df, lo_t), hi_t)
        if abs(t2 - t) < 1e-15 * (hi_t - lo_t):
            t = t2
            break
        t = t2
    q, f = at(t)
    if abs(f) > 1e-6 * (1.0 + np.linalg.norm(q)) or np.linalg.norm(q - np.asarray(p)) > 1e-2 * (1.0 + np.linalg.norm(q)):
        return p                                    # no root on that edge near the end: keep the marched point
    return tuple(map(float, q))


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

    def piece(a, ta, b, tb, depth):
        L = float(np.linalg.norm(b - a))
        c1, c2 = a + ta * (L / 3.0), b - tb * (L / 3.0)
        mid = 0.125 * (a + 3 * c1 + 3 * c2 + b)
        if depth < 14 and L > 0:
            q, _uv = _onto_section(S, o, n, mid)
            if np.linalg.norm(q - mid) > tol:
                tq = _tangent(S, n, q, b - a)
                piece(a, ta, q, tq, depth + 1)
                piece(q, tq, b, tb, depth + 1)
                return
        pieces.append((a, c1, c2, b, L))

    for i in range(len(P) - 1):
        piece(P[i], T[i], P[i + 1], T[i + 1], 0)
    cvs = [pieces[0][0]]
    knots = [0.0] * 4
    s = 0.0
    for j, (_a, c1, c2, b, L) in enumerate(pieces):
        cvs += [c1, c2, b]
        s += max(L, 1e-12)
        knots += [s] * (4 if j == len(pieces) - 1 else 3)
    return (3, knots, [tuple(map(float, c)) for c in cvs], None)


def make_geom(context, ds):
    """Geom: the sections as curves in a new group xsec_group (Alias). Returns the curve objects."""
    from . import to_local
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
        S = faces.setdefault(name, face_of(bpy.data.objects[name]))[0]
        org, R = pl[k]
        try:
            crv = section_curve(S, np.array(org), np.array(R.col[2]), pts, tol)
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
    from .surfedit import sworld
    obs = surfaces(ds)
    size = 0.2
    if obs:
        P = np.vstack([np.array(sworld(o)[6], dtype=float) for o in obs])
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

def invalidate(names=None):
    """Sections measured again (a surface changed, or an option)."""
    STATE["key"] = None
    STATE["version"] += 1


def _redraw():
    try:
        for w in bpy.context.window_manager.windows:
            for a in w.screen.areas:
                if a.type in ('VIEW_3D', 'PROPERTIES', 'TEXT_EDITOR'):
                    a.tag_redraw()
    except (AttributeError, ReferenceError):
        pass


def _changed(self, context):
    invalidate()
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
    """Curvature combs on the sections: Curvature Samples quills per section, Curvature Scale x 100 mm^2 per 1/mm."""
    from .diagnose import face_of
    from .measure import curvature_at
    from .units import mm_per_unit
    mm = mm_per_unit(bpy.context.scene)
    unit = COMB_MM2 / (mm * mm)                       # scene units^2
    pl = planes(ds)
    out = []
    faces = {}
    for name, k, pts in secs:
        key = (name, k, len(pts), tuple(round(c, 9) for c in pts[0]), tuple(round(c, 9) for c in pts[-1]))
        crv = STATE["fits"].get(key)
        if crv is None:
            S = faces.setdefault(name, face_of(bpy.data.objects[name]))[0]
            org, R = pl[k]
            try:
                crv = section_curve(S, np.array(org), np.array(R.col[2]), pts, 1e-3 / mm)
            except (ValueError, RuntimeError):
                continue
            if len(STATE["fits"]) > 400:
                STATE["fits"].clear()
            STATE["fits"][key] = crv
        a, b = crv[1][0], crv[1][-1]
        tips = []
        for t in np.linspace(a, b, max(2, ds.curv_samples)):
            kk, p, c = curvature_at(crv, float(t))
            if c is None:
                tip = p
            else:
                d = p - c
                tip = p + d / np.linalg.norm(d) * kk * ds.curv_scale * unit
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
    if STATE["op"] is not None:                      # the manipulator while the tool runs
        o, R = frame(ds)
        s = _handle_size(ds)
        lines([tuple(o), tuple(o + R.col[0] * s)], (0.95, 0.15, 0.15, 1.0), 2.5)
        lines([tuple(o), tuple(o + R.col[1] * s)], (0.2, 0.85, 0.2, 1.0), 2.5)
        lines([tuple(o), tuple(o + R.col[2] * s)], (0.25, 0.45, 1.0, 1.0), 2.5)
        q = [o + (R.col[0] * a + R.col[1] * b) * (0.5 * s) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        lines([tuple(x) for i in range(4) for x in (q[i], q[(i + 1) % 4])], (1.0, 0.9, 0.2, 1.0), 1.5)
    gpu.state.blend_set('NONE')


def _handle_size(ds):
    from .surfedit import sworld
    obs = surfaces(ds)
    if not obs:
        return 0.05
    P = np.vstack([np.array(sworld(o)[6], dtype=float) for o in obs])
    return 0.2 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 0.05


# --------------------------------------------------------------------------- the tool

PROMPT = "Dynamic Section: use the manipulator (drag the blue normal) to move the sections, or click surfaces to " \
         "select / unselect them   Esc / Enter: done"


class SURFCORE_OT_dynamic_section(bpy.types.Operator):
    """Dynamic Section (Alias: Evaluate): live sections of the picked surfaces by a plane (or several, Step Size
    apart); click surfaces to add or remove them, drag the manipulator's normal; Geom makes curves"""
    bl_idname = "surfcore.dynamic_section"
    bl_label = "Dynamic Section"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        from .surfedit import picked_surfaces
        ds = settings(context)
        if STATE["op"] is not None:
            STATE["op"] = None                       # a second start replaces the first
        obs = picked_surfaces(context)
        set_surfaces(ds, obs)
        if obs and not ds.started:                   # Alias: the first start centres the plane on the picks
            c = cv_centre(obs)
            ds.tx, ds.ty, ds.tz = map(float, c)
            ds.started = True
        ds.rotate = (0.0, 0.0, 0.0)                  # Alias: Rotate back to 0 at every start
        ds.shown = True
        self.area = context.area
        self.drag = None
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

    def execute(self, context):                      # scripted: the sections of the picked surfaces, no modal
        from .surfedit import picked_surfaces
        ds = settings(context)
        obs = picked_surfaces(context)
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
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            return self._finish(context)
        hit = _viewport_at(context, event)
        if hit is None:
            return {'PASS_THROUGH'}                  # sidebar (the control), headers, other areas
        _win, area, region = hit
        rv3d = area.spaces.active.region_3d
        mouse = Vector((event.mouse_x - region.x, event.mouse_y - region.y))
        ds = settings(context)
        if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'LEFTMOUSE'} and self.drag is not None:
            o0, n, t0 = self.drag                    # the plane follows the mouse along its normal
            t = _along_normal_from(o0, n, region, rv3d, mouse)
            if t is not None:
                p = o0 + n * (t - t0)
                ds.tx, ds.ty, ds.tz = p.x, p.y, p.z
            if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                self.drag = None
            return {'RUNNING_MODAL'}
        if event.type == 'RIGHTMOUSE' and event.value == 'PRESS':
            return self._finish(context)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            if _near_handle(ds, region, rv3d, mouse):
                t = _along_normal(ds, region, rv3d, mouse)
                if t is not None:
                    o, R = frame(ds)
                    self.drag = (o.copy(), R.col[2].copy(), t)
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


def _near_handle(ds, region, rv3d, mouse, px=10.0):
    """The mouse is on the manipulator's normal (the blue line, its origin included)."""
    o, R = frame(ds)
    s = _handle_size(ds)
    a = view3d_utils.location_3d_to_region_2d(region, rv3d, o)
    b = view3d_utils.location_3d_to_region_2d(region, rv3d, o + R.col[2] * s)
    if a is None or b is None:
        return False
    ab = b - a
    L2 = ab.length_squared
    f = 0.0 if L2 == 0 else max(0.0, min(1.0, (mouse - a).dot(ab) / L2))
    return (a + ab * f - mouse).length < px


def _along_normal(ds, region, rv3d, mouse):
    """Parameter t of the point o + t n of the normal line nearest the mouse ray."""
    o, R = frame(ds)
    return _along_normal_from(o, R.col[2], region, rv3d, mouse)


def _along_normal_from(o, n, region, rv3d, mouse):
    ro = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    rd = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse).normalized()
    w = o - ro
    b = n.dot(rd)
    den = 1.0 - b * b
    if den < 1e-9:
        return None
    return float((b * w.dot(rd) - w.dot(n)) / den)


def _surface_under(context, region, rv3d, mouse):
    from . import is_surface
    from .borders import scene_ray_cast
    org = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, _loc, _n, _i, ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), org, d)
    if not hit or ob is None:
        return None
    owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
    return owner if is_surface(owner) else None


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
    L.label(text=f"{len(surfaces(ds))} surface(s); Esc / Enter: done")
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


def unregister():
    STATE["op"] = None
    if STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], 'WINDOW')
        STATE["handle"] = None
    if hasattr(bpy.types.Scene, "surfcore_dynsec"):
        del bpy.types.Scene.surfcore_dynsec
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
