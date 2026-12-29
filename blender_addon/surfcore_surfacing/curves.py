# SPDX-License-Identifier: GPL-3.0-or-later
"""Curves in the style of Alias: New CV Curve, New Edit Point Curve, snapping, typed points.

A Surfcore curve is a mesh object (the "cage") whose vertices are the control
points and whose edges are the hull, plus a child mesh that shows the curve
itself (key ``sc_display``). The exact control points are kept as doubles in
obj["sc_cv"]; degree and knots are in obj["sc_curve"]. The maths (Edit Point
interpolation, CV curves, evaluation) runs in the Rust core.

Creation tools (the same mouse rules as Alias):
    click             place the next point (keep the button down and drag to adjust it)
    Alt               snap to the grid
    Ctrl              snap to points (CVs, edit points, curve ends, pivots) that are displayed
    Ctrl+Alt          snap to curves and surface edges
    Tab               type the point: "x y z" (absolute) or "r dx dy dz" (relative to the last point)
    Backspace         remove the last point
    Enter             Next Curve: finish this curve, the next click starts a new one

Keypoint curves (Alias Keypoint Curve Toolbox; Alias defaults):
    Line              two points, degree 1
    Polyline          points until Enter, degree 1
    Arc (3 points)    start, a point on the arc, end; degree 6, one span (a fitted, non-rational arc)
    Rectangle         two opposite corners on the construction plane, degree 1, closed
    Circle (keypoint) centre and a point on the circle; degree 6, one span, open at that point
    Ellipse           centre and the end of the major axis; ratio 0.5, periodic, degree 3, 36 spans
    Arc (2 point)     start, end, then the centre (it slides on the perpendicular bisector)
    Arc tangent       click on a curve (the arc starts there, tangent to it), then the end point
    Line tangent      start point, then click the curve: the line ends where it touches the curve
    Line perpendicular start point, then click the curve: the line ends at the foot of the perpendicular
    Parallel line     click a curve (its direction there), then start and end of the line

Curves > Circle: centre and a point on the circle; periodic, degree 5, 12 spans (Alias' defaults;
the control points match Alias to the 4 decimals it shows).

CVs are drawn as in Alias: the first CV as a square, the second as a "U" (the curve's
direction), the others as crosses, with the hull between them.
"""
import json
import math

import bmesh
from .nametable import drawn_in_scene, object_named, objects_by_name
import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader
from bpy.props import EnumProperty, IntProperty, StringProperty
from . import viewmath as view3d_utils
from mathutils import Vector

from .units import real_length_property

CURVE_KEY = "sc_curve"
INPUT_KEY = "sc_input"        # the points as entered (CVs or edit points), world space doubles
INPUT_CV_KEY = "sc_input_cv"  # a keypoint curve's CVs (world) when it was built from them: where it was then
BUILD_PROP = "surfcore_building_curve"
SNAP_PX = 20.0      # snap radius in pixels at UI scale 1


def _snap_radius():
    try:
        return SNAP_PX * bpy.context.preferences.system.ui_scale
    except AttributeError:
        return SNAP_PX


def _f3(p):
    """Plain double-precision tuple (mathutils vectors are only single precision)."""
    return (float(p[0]), float(p[1]), float(p[2]))


def _core():
    from . import CV_KEY, CONTROLS_KEY, DISPLAY_KEY, REPORT_KEY, sc
    return sc, CV_KEY, CONTROLS_KEY, DISPLAY_KEY, REPORT_KEY


def is_sc_curve(ob):
    return ob is not None and ob.type == 'MESH' and CURVE_KEY in ob


def curve_def(ob):
    return json.loads(ob[CURVE_KEY])


def curve_tuple(ob, world=False):
    """(degree, knots, points, None) in local or world space, double precision."""
    from . import cage_points, to_world
    d = curve_def(ob)
    pts = cage_points(ob)
    if world:
        pts = to_world(ob, pts)
    return (d["degree"], list(d["knots"]), [tuple(p) for p in pts], None)


def chain_edges(n):
    return [(k, k + 1) for k in range(n - 1)]


# --------------------------------------------------------------------------- building geometry

def _display_child(ob):
    from . import display_child                 # not ob.children: it scans every object of the file
    return display_child(ob)


def rebuild_display(ob, new_in=None):
    """Polyline of the curve as a child mesh of the cage. new_in: the collection of a curve just made, which has no display yet (nothing is
    looked for then: three searches through the whole file for every curve of an import)."""
    sc, _, _, DISPLAY_KEY, REPORT_KEY = _core()
    d = curve_def(ob)
    disp = _display_child(ob) if new_in is None else None
    pts = []
    try:
        if len(d["knots"]) >= 2:
            pts = sc.curve_polyline(curve_tuple(ob), 24)
    except ValueError as e:
        ob[REPORT_KEY] = f"Curve failed: {e}"
    if disp is None:
        me = bpy.data.meshes.new(ob.name + " curve")
        disp = bpy.data.objects.new(ob.name + " curve", me)
        from . import collections_of, remember_display
        for coll in collections_of(ob) if new_in is None else [new_in]:
            coll.objects.link(disp)
        remember_display(ob, disp)
        disp.parent = ob
        from mathutils import Matrix
        disp.matrix_parent_inverse = Matrix.Identity(4)
        disp[DISPLAY_KEY] = True
        disp.hide_select = False
    me = disp.data
    if len(me.vertices) != len(pts):
        me.clear_geometry()
        me.from_pydata([tuple(p) for p in pts], chain_edges(len(pts)), [])
    else:
        me.vertices.foreach_set("co", [c for p in pts for c in p])
    me.update()
    if disp.name != ob.name + " curve":        # a renamed curve: keep the display findable by name (fast lookup)
        disp.name = ob.name + " curve"
    return disp


def polynomial(crv, rel_tol=1e-6):
    """A rational curve (weights not all 1) as a non-rational one, as Surfcore and Alias curves are: degree 3
    (or the curve's degree, if higher), the spans doubled until within rel_tol of the curve's size (at most
    256 spans). Non-rational curves come back unchanged (weights None)."""
    deg, knots, pts, w = crv
    if w is None or all(abs(float(x) - 1.0) < 1e-12 for x in w):
        return (deg, list(knots), [tuple(p) for p in pts], None)
    from . import sc
    P = np.asarray(pts, dtype=np.float64)
    tol = max(rel_tol * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))), 1e-12)
    a, b = knots[deg], knots[-deg - 1]
    T = np.linspace(a, b, 401)
    Q = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in T])
    spans = max(1, len(set(round(float(k), 12) for k in knots[deg:len(knots) - deg])) - 1)
    d = max(3, deg)
    best = None
    while True:
        c = sc.curve_rebuild(crv, d, spans)
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(q))[1]) - q)) for q in Q[::4])
        best = c
        if dev <= tol or spans >= 256:
            break
        spans *= 2
    return (best[0], list(best[1]), [tuple(p) for p in best[2]], None)


def write_curve(ob, crv_local, controls=None):
    """Store a curve tuple (local space) in the cage: doubles, knots, CV mesh. A rational curve (IGES/STEP
    arcs, exact circles) is stored as a non-rational curve within 1e-6 of its size (polynomial())."""
    _, CV_KEY, CONTROLS_KEY, _, _ = _core()
    if crv_local[3] is not None:
        crv_local = polynomial(crv_local)
    deg, knots, pts, _w = crv_local
    old = curve_def(ob) if CURVE_KEY in ob else {}
    ob[CURVE_KEY] = json.dumps({**old, "degree": deg, "knots": list(knots)})
    ob[CV_KEY] = [c for p in pts for c in p]
    if controls is not None:
        ob[CONTROLS_KEY] = bool(controls)
    show = bool(ob.get(CONTROLS_KEY, True))
    me = ob.data
    if ob.mode == 'EDIT':
        return
    want = len(pts) if show else 0
    if len(me.vertices) != want or len(me.edges):
        me.clear_geometry()
        if show:
            me.from_pydata([tuple(p) for p in pts], [], [])      # the hull is drawn by the CV overlay
    elif show:
        me.vertices.foreach_set("co", [c for p in pts for c in p])
    me.update()


def refresh(ob):
    """After the CVs changed (edit mode, transforms): new display."""
    if is_sc_curve(ob):
        rebuild_display(ob)


PIVOT_ITEMS = [("ORIGIN", "Origin", "The world origin"), ("CENTER", "Curve Center", "Half way along the curve's length"),
               ("FIRST", "First CV", "The first CV"), ("BBOX", "Bounding Box Center", "The middle of the CVs' bounding box"),
               ("LAST", "Last CV", "The last CV")]


def pivot_point(crv, where):
    """Where Alias' option Pivot Position puts a new curve's pivot (2027.1, alias_check/SKETCH_2027.md)."""
    sc = _core()[0]
    P = np.asarray(crv[2], dtype=np.float64)
    if where == "ORIGIN":
        return 0.0, 0.0, 0.0
    if where == "LAST":
        return tuple(map(float, P[-1]))
    if where == "BBOX":
        return tuple(map(float, (P.min(axis=0) + P.max(axis=0)) / 2))
    if where == "CENTER" and len(P) > 1:
        k = crv[1]
        u = np.linspace(float(k[crv[0]]), float(k[len(k) - crv[0] - 1]), 2001)
        Q = np.array([sc.curve_eval(crv, float(x), 0)[0] for x in u])
        s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
        return tuple(map(float, sc.curve_eval(crv, float(np.interp(s[-1] / 2, s, u)), 0)[0]))
    return tuple(map(float, P[0]))


def put_pivot(ob, where):
    """Move a new curve's pivot to Pivot Position; its CVs stay."""
    if where != "FIRST":
        from .surfedit import pivot_to
        pivot_to(ob, pivot_point(curve_tuple(ob, world=True), where))


def new_curve_object(context, name, kind, first_point, coll=None):
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    (coll or context.collection).objects.link(ob)
    from mathutils import Matrix
    ob.matrix_world = Matrix.Translation(first_point)   # pivot at the first CV, as Alias does by default
    ob[CURVE_KEY] = json.dumps({"degree": 1, "knots": [], "kind": kind})
    ob[INPUT_KEY] = []
    ob.show_in_front = True
    return ob


def rebuild_from_input(ob, settings):
    """Recompute the curve from the entered points (world space)."""
    sc, _, _, _, REPORT_KEY = _core()
    from . import to_local
    if ob.get(ADD_KEY):
        _rebuild_added(ob)
        return
    flat = list(ob[INPUT_KEY])
    pts = [tuple(flat[k:k + 3]) for k in range(0, len(flat), 3)]
    d = curve_def(ob)
    kind = d.get("kind", "CV")
    local = to_local(ob, pts) if pts else []
    if len(pts) < 2:
        write_curve(ob, (1, [], local, None))
        rebuild_display(ob)
        return
    deg = settings.degree
    try:
        if kind in ("LINE", "POLY"):
            crv = sc.curve_from_cvs(local, 1, "chord")
        elif kind == "ARC3":
            if len(local) == 2:
                crv = sc.curve_from_cvs(local, 1, "chord")          # preview until the third point
            else:
                crv = arc3(sc, local[0], local[1], local[2], settings.arc_degree, settings.arc_spans)
        elif kind == "ELLIPSE":
            crv = sc.ellipse_periodic(local[0], local[1], tuple(d.get("normal", [0.0, 0.0, 1.0])),
                                      settings.ellipse_ratio, 3, 36)
        elif kind in ("ARC2", "ARCTAN", "LTAN", "LPERP", "LPAR", "LANGLE", "LTAN2", "OFFPT", "LINEARC"):
            crv = _construct(ob, kind, local, d, settings, sc)
            if crv is None:
                write_curve(ob, (1, [], local, None))
                rebuild_display(ob)
                return
        elif kind in ("KCIRC", "CIRCLE"):
            nrm = d.get("normal", [0.0, 0.0, 1.0])
            if kind == "KCIRC":
                crv = sc.circle_open(local[0], local[1], tuple(nrm), settings.kcirc_degree, settings.kcirc_spans)
            else:
                crv = sc.circle_periodic(local[0], local[1], tuple(nrm), settings.circle_degree, settings.circle_spans)
        elif kind == "RECT":
            e1, e2 = d.get("plane", [[1, 0, 0], [0, 1, 0]])
            a, c = np.array(local[0]), np.array(local[1])
            dv = c - a
            u = np.array(e1) * dv.dot(e1)
            v = np.array(e2) * dv.dot(e2)
            corners = [a, a + u, a + u + v, a + v, a]
            crv = sc.curve_from_cvs([tuple(map(float, q)) for q in corners], 1, "chord")
        elif kind == "EP":
            from .editpoints import edit_point_curve
            apart = all(math.dist(p, q) > 0.0 for p, q in zip(local, local[1:]))
            if deg > 1 and apart:
                crv = edit_point_curve(local, deg, settings.knot_spacing)
            else:
                crv = sc.curve_interpolate(local, deg, settings.knot_spacing.lower())
        else:
            if not settings.progressive and len(pts) < deg + 1:
                write_curve(ob, (1, [], local, None))     # Alias shows nothing yet, only the CVs
                rebuild_display(ob)
                return
            crv = sc.curve_from_cvs(local, deg, settings.knot_spacing.lower())
        ob[REPORT_KEY] = ""
    except ValueError as e:
        ob[REPORT_KEY] = f"Curve: {e}"
        return
    write_curve(ob, crv)
    rebuild_display(ob)
    put_pivot(ob, getattr(settings, "pivot", "FIRST"))
    ob[INPUT_CV_KEY] = [c for p in curve_tuple(ob, world=True)[2] for c in p]


# --------------------------------------------------------------------------- constructions with reference curves

REF_KEY = "sc_refs"


def _refs(ob):
    return json.loads(ob[REF_KEY]) if REF_KEY in ob else {}


def set_ref(ob, index, owner_name, u):
    r = _refs(ob)
    r[str(index)] = [owner_name, float(u)]
    ob[REF_KEY] = json.dumps(r)


def _ref_curve(ob, index):
    r = _refs(ob).get(str(index))
    if not r:
        return None, None
    o = bpy.data.objects.get(r[0])
    return (curve_tuple(o, world=True), r[1]) if is_sc_curve(o) else (None, None)


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def _tangent_point(sc, crv, start, nrm, u_click):
    """Point where a line from `start` touches the curve (in the plane with normal nrm), nearest u_click."""
    knots = crv[1]
    a, b = knots[crv[0]], knots[len(knots) - crv[0] - 1]
    f = lambda u: float(np.dot(np.cross(np.array(sc.curve_eval(crv, u, 1)[0]) - start,
                                        np.array(sc.curve_eval(crv, u, 1)[1])), nrm))
    us = np.linspace(a, b, 401)
    vals = [f(u) for u in us]
    roots = []
    for k in range(400):
        if vals[k] == 0.0 or vals[k] * vals[k + 1] < 0:
            lo, hi, flo = us[k], us[k + 1], vals[k]
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fm = f(mid)
                if (fm < 0) == (flo < 0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            roots.append(0.5 * (lo + hi))
    if not roots:
        return None
    u = min(roots, key=lambda r: abs(r - u_click))
    return np.array(sc.curve_eval(crv, u, 0)[0])


def arc3(sc, a, b, c, degree, spans):
    """Keypoint arc from a through b to c. Alias 2027.1 (Drag Keypoints / Arc (three Point), 2026-12-14):
    the knots run over the sweep in radians, also with one span (the core gives the arc length there)."""
    deg, knots, pts, w = sc.arc_three_points(tuple(a), tuple(b), tuple(c), degree, spans)
    if spans == 1 and degree > 1 and knots and knots[-1] > 0.0:
        A, B, C = (np.asarray(v, float) for v in (a, b, c))
        ab, ac = B - A, C - A
        cr = np.cross(ab, ac)
        den = 2.0 * float(np.dot(cr, cr))
        if den > 1e-30:
            ctr = A + (np.cross(cr, ab) * float(np.dot(ac, ac)) + np.cross(ac, cr) * float(np.dot(ab, ab))) / den
            r = float(np.linalg.norm(A - ctr))
            if r > 0.0:
                knots = [k / r for k in knots]
    return deg, knots, pts, w


def _construct(ob, kind, local, d, settings, sc):
    """Keypoint constructions that need a third point or a reference curve. Local space."""
    from . import to_local, to_world
    nrm = np.array(d.get("normal", [0.0, 0.0, 1.0]), dtype=np.float64)
    P = [np.array(p, dtype=np.float64) for p in local]
    if kind == "ARC2":
        if len(P) < 3:
            return sc.curve_from_cvs([tuple(q) for q in P], 1, "chord")
        s_, e_, q = P
        m = 0.5 * (s_ + e_)
        w = _unit(np.cross(nrm, e_ - s_))
        c = m + w * np.dot(q - m, w)
        r = np.linalg.norm(s_ - c)
        v = m - c
        if np.linalg.norm(v) < 1e-12 * max(r, 1e-12):
            v = -w
        mid = c + _unit(v) * r
        return arc3(sc, s_, mid, e_, settings.arc_degree, settings.arc_spans)
    if kind == "ARCTAN":
        crv, u = _ref_curve(ob, 0)
        if crv is None or len(P) < 2:
            return None
        t = _unit(np.array(sc.curve_eval(crv, u, 1)[1]))
        s_, e_ = P
        dv = e_ - s_
        n = dv - t * np.dot(dv, t)
        if np.linalg.norm(n) < 1e-12 * max(np.linalg.norm(dv), 1e-12):
            return sc.curve_from_cvs([tuple(s_), tuple(e_)], 1, "chord")
        n = _unit(n)
        rho = np.dot(dv, dv) / (2.0 * np.dot(dv, n))
        c = s_ + n * rho
        u1 = (s_ - c) / abs(rho)
        t_dir = t if rho > 0 else t
        ang = math.atan2(np.dot(e_ - c, t_dir), np.dot(e_ - c, u1))
        if ang < 0:
            ang += 2 * math.pi
        mid = c + abs(rho) * (math.cos(ang / 2) * u1 + math.sin(ang / 2) * t_dir)
        return arc3(sc, s_, mid, e_, settings.arc_degree, settings.arc_spans)
    if kind in ("LTAN", "LPERP"):
        crv, u = _ref_curve(ob, 1)
        if crv is None or len(P) < 2:
            return None
        start_w = np.array(to_world(ob, [tuple(P[0])])[0])
        if kind == "LPERP":
            _u, foot = sc.curve_closest(crv, tuple(start_w))
            end_w = np.array(foot)
        else:
            end_w = _tangent_point(sc, crv, start_w, nrm, u)
            if end_w is None:
                ob["sc_report"] = "No tangent from that point to the curve"
                return None
        end_l = np.array(to_local(ob, [tuple(end_w)])[0])
        return sc.curve_from_cvs([tuple(P[0]), tuple(end_l)], 1, "chord")
    if kind == "LANGLE":
        # Alias: the line starts at the picked curve's point and runs at the angle to its tangent there
        # (counter-clockwise about the view / construction plane normal); the end click sets the length
        crv, u = _ref_curve(ob, 0)
        if crv is None or len(P) < 2:
            return None
        s_w, d1 = (np.array(v, dtype=np.float64) for v in sc.curve_eval(crv, u, 1)[:2])
        n = _unit(nrm)
        t = _unit(d1 - n * np.dot(d1, n))
        a = math.radians(settings.line_angle)
        dirv = math.cos(a) * t + math.sin(a) * np.cross(n, t)
        e_w = np.array(to_world(ob, [tuple(P[1])])[0])
        end_w = s_w + dirv * float(np.dot(e_w - s_w, dirv))
        ls, le = to_local(ob, [tuple(s_w), tuple(end_w)])
        return sc.curve_from_cvs([ls, le], 1, "chord")
    if kind == "LTAN2":
        c1, u1 = _ref_curve(ob, 0)
        c2, u2 = _ref_curve(ob, 1)
        if c1 is None or c2 is None or len(P) < 2:
            return None
        a = np.array(sc.curve_eval(c1, u1, 0)[0])
        b = np.array(sc.curve_eval(c2, u2, 0)[0])
        for _ in range(30):                 # alternate: tangent from a to curve 2, from b to curve 1
            nb = _tangent_point(sc, c2, a, nrm, sc.curve_closest(c2, tuple(b))[0])
            if nb is None:
                break
            na = _tangent_point(sc, c1, nb, nrm, sc.curve_closest(c1, tuple(a))[0])
            if na is None:
                break
            done = np.linalg.norm(na - a) + np.linalg.norm(nb - b) < 1e-12
            a, b = na, nb
            if done:
                break
        la, lb = to_local(ob, [tuple(a), tuple(b)])
        return sc.curve_from_cvs([la, lb], 1, "chord")
    if kind == "OFFPT":
        # Alias' Concentric arc: an arc, then the start point (radius and start), then the end point (end angle);
        # the new arc turns the same way as the picked one, degree 6, 1 span
        crv, u = _ref_curve(ob, 0)
        if crv is None or len(P) < 3:
            return None
        s_w, e_w = to_world(ob, [tuple(P[1]), tuple(P[2])])
        arc = _concentric_arc(sc, crv, np.array(s_w), np.array(e_w), getattr(settings, "concentric_degree", 6),
                              getattr(settings, "concentric_spans", 1))
        if arc is None:
            ob["sc_report"] = "Concentric Arc: pick an arc"
            return None
        return (arc[0], arc[1], to_local(ob, arc[2]), arc[3])
    if kind == "LINEARC":
        return _line_arc(P, nrm, sc)
    if kind == "LPAR":
        crv, u = _ref_curve(ob, 0)
        if crv is None or len(P) < 3:
            return None
        t = _unit(np.array(sc.curve_eval(crv, u, 1)[1]))
        s_, e_ = P[1], P[2]
        e2 = s_ + t * np.dot(e_ - s_, t)
        return sc.curve_from_cvs([tuple(s_), tuple(e2)], 1, "chord")
    return None


def _concentric_arc(sc, crv, start, end, degree=6, spans=1):
    """If crv is a circular arc: the arc with the same centre from `start` (its radius) to the direction of `end`,
    turning the same way as crv (Alias' Concentric arc; its options Degree 6, Spans 1)."""
    k = crv[1]
    a, b = k[crv[0]], k[len(k) - crv[0] - 1]
    pts = [np.array(sc.curve_eval(crv, a + (b - a) * t, 0)[0]) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
    p0, pm, p1 = pts[0], pts[2], pts[4]
    n = np.cross(pm - p0, p1 - p0)          # the arc turns counter-clockwise about n
    if np.linalg.norm(n) < 1e-12:
        return None
    n /= np.linalg.norm(n)
    A = np.array([pm - p0, p1 - p0, n])
    rhs = np.array([np.dot(pm - p0, pm + p0) / 2, np.dot(p1 - p0, p1 + p0) / 2, np.dot(n, p0)])
    try:
        c = np.linalg.solve(A, rhs)
    except np.linalg.LinAlgError:
        return None
    r0 = np.linalg.norm(p0 - c)
    if max(abs(np.linalg.norm(q - c) - r0) for q in pts) > 1e-4 * max(r0, 1e-12):
        return None                         # not an arc
    s_ = start - n * np.dot(start - c, n)
    e_ = end - n * np.dot(end - c, n)
    r = np.linalg.norm(s_ - c)
    if r < 1e-12 or np.linalg.norm(e_ - c) < 1e-12:
        return None
    x = (s_ - c) / r
    y = np.cross(n, x)
    phi = math.atan2(np.dot(e_ - c, y), np.dot(e_ - c, x))
    if phi <= 1e-9:
        phi += 2 * math.pi
    if phi > 2 * math.pi - 1e-9:
        return sc.circle_open(tuple(c), tuple(s_), tuple(n), degree, spans)
    mid = c + r * (math.cos(phi / 2) * x + math.sin(phi / 2) * y)
    q1 = c + r * (math.cos(phi) * x + math.sin(phi) * y)
    return arc3(sc, s_, mid, q1, degree, spans)


def _plane_axes(nrm):
    n = _unit(np.asarray(nrm, dtype=np.float64))
    a = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = _unit(a - n * np.dot(a, n))
    return e1, np.cross(n, e1)


def _line_arc(P, nrm, sc):
    """Alias' Line-arc (alias_check/KEYPOINT_LINES_2027.md): start, line end, arc end, line end, arc end ...; each
    arc is tangent to the segment before it, the lines run straight to their point. One curve of degree 5: a line
    takes parameter width 1 (CVs evenly spaced), an arc its angle in radians as 8 quintic pieces matching the
    circle's position, first and second derivatives (C2 joins, knot multiplicity 3); multiplicity 5 between
    segments."""
    from .curveedit import basis_matrix
    P = [np.asarray(q, dtype=np.float64) for q in P]
    if len(P) < 2:
        return None
    pieces = []                                   # (6 Bezier CVs, parameter width, multiplicity before it)
    tan = None
    for i in range(1, len(P)):
        a, b = P[i - 1], P[i]
        ch = b - a
        m = np.cross(tan, ch) if tan is not None else np.zeros(3)
        if i % 2 == 1 or tan is None or np.linalg.norm(m) < 1e-12 * max(np.dot(ch, ch), 1e-30):
            pieces.append(([a + ch * j / 5.0 for j in range(6)], 1.0, 5))
            if np.linalg.norm(ch) > 0:
                tan = _unit(ch)
            continue
        m = _unit(m)
        q = np.cross(m, tan)                      # towards the centre
        rho = float(np.dot(ch, ch) / (2.0 * np.dot(ch, q)))
        c = a + rho * q
        x, y = -q, tan
        phi = 2.0 * math.atan2(float(np.dot(ch, q)), float(np.dot(ch, tan)))
        if phi <= 0:
            phi += 2 * math.pi
        h = phi / 8.0

        def C(f, k):
            v = [math.cos(f) * x + math.sin(f) * y, -math.sin(f) * x + math.cos(f) * y]
            v += [-v[0], -v[1]]
            return (c if k == 0 else 0) + rho * v[k]
        for j in range(8):
            f0, f1 = j * h, (j + 1) * h
            Q0, Q5 = C(f0, 0), C(f1, 0)
            Q1, Q4 = Q0 + h / 5 * C(f0, 1), Q5 - h / 5 * C(f1, 1)
            Q2, Q3 = 2 * Q1 - Q0 + h * h / 20 * C(f0, 2), 2 * Q4 - Q5 + h * h / 20 * C(f1, 2)
            pieces.append(([Q0, Q1, Q2, Q3, Q4, Q5], h, 5 if j == 0 else 3))
        tan = _unit(C(phi, 1))
    knots, u = [0.0] * 6, 0.0
    for j, (_cv, w, mult) in enumerate(pieces):
        if j:
            knots += [u] * mult
        u += w
    knots += [u] * 6
    starts = np.cumsum([0.0] + [w for _cv, w, _m in pieces])
    ncv = len(knots) - 6
    gre = [sum(knots[i + 1:i + 6]) / 5.0 for i in range(ncv)]
    from math import comb

    def point(t):
        j = min(int(np.searchsorted(starts, t, side="right")) - 1, len(pieces) - 1)
        cv, w, _m = pieces[j]
        s_ = (t - starts[j]) / w
        return sum(comb(5, i) * s_ ** i * (1 - s_) ** (5 - i) * cv[i] for i in range(6))
    A = basis_matrix(knots, 5, gre)
    Q = np.linalg.solve(A, np.array([point(t) for t in gre]))
    Q[0], Q[-1] = P[0], pieces[-1][0][5]
    return (5, [float(v) for v in knots], [tuple(map(float, q)) for q in Q], None)


def pick_curve(context, region, rv3d, mouse, exclude=()):
    """(curve object, parameter, point) of the Surfcore curve under the mouse, or None."""
    m = Vector(mouse)
    best, bd = None, _snap_radius()
    for owner, poly, _name in _snap_curves(context, exclude, (region, rv3d, mouse, bd), surfaces=False):
        sp = [_region_point(region, rv3d, p) for p in poly]
        for k in range(len(poly) - 1):
            a, b = sp[k], sp[k + 1]
            if a is None or b is None:
                continue
            ab = b - a
            L2 = ab.length_squared
            f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - a).dot(ab) / L2))
            dd = (a + ab * f - m).length
            if dd < bd:
                best, bd = (owner, poly[k].lerp(poly[k + 1], f)), dd
    if best is None:
        return None
    owner, p = best
    u, q = _core()[0].curve_closest(curve_tuple(owner, world=True), tuple(p))
    return owner, u, _f3(q)


CURVE_STEPS = {"ARCTAN": {0}, "LTAN": {1}, "LPERP": {1}, "LPAR": {0}, "LANGLE": {0}, "LTAN2": {0, 1}, "OFFPT": {0}}
ORTHO_ONLY = {"OFFPT": "Concentric Arc"}     # tools Alias refuses in a perspective window


# --------------------------------------------------------------------------- snapping

def _region_point(region, rv3d, co):
    if view3d_utils.stretched(region) is not None:          # (there the last digits of the doubles are seen)
        return view3d_utils.location_3d_to_region_2d(region, rv3d, co)
    return view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(co))


def construction_point(region, rv3d, mouse):
    """Mouse ray onto the construction plane: the ground (XY) in perspective views,
    the plane through the origin facing the view in orthographic views."""
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    base = Vector((0, 0, 0))
    if rv3d.is_perspective:
        n = Vector((0, 0, 1))
        from .evaluate import cplane
        cp = cplane(bpy.context.scene)
        if cp is not None:              # Set Construction Plane
            base, n = Vector(tuple(cp[0])), Vector(tuple(cp[1]))
    else:
        n = rv3d.view_rotation @ Vector((0, 0, 1))
    denom = direction.dot(n)
    if abs(denom) < 1e-9:
        return view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, base)
    t = (base - origin).dot(n) / denom
    return origin + direction * t


def grid_snap(p, rv3d, spacing):
    """Round the in-plane coordinates to the grid (in double precision); the plane coordinate stays."""
    g = lambda x: round(x / spacing) * spacing
    if rv3d.is_perspective:
        return (g(p[0]), g(p[1]), float(p[2]))
    R = np.array(rv3d.view_rotation.to_matrix(), dtype=np.float64)
    R = np.round(R, 12)                      # axis views: exact 0 and 1
    local = R.T @ np.array(_f3(p))
    local[0], local[1] = g(local[0]), g(local[1])
    return _f3(R @ local)


def _snap_points(context, exclude):
    """Displayed points: CVs of objects whose controls are shown, curve ends and edit points, pivots."""
    from . import CONTROLS_KEY, SURF_KEY, cage_points, controls_on, is_surface, to_world
    out = []
    for ob in context.visible_objects:
        if "sc_display" in ob and ob["sc_display"] or exclude and ob.name in exclude:
            continue
        if CURVE_KEY not in ob and (SURF_KEY not in ob or CONTROLS_KEY in ob and not ob[CONTROLS_KEY]):       # (most of a large model)
            out.append(tuple(ob.matrix_world.translation))
            continue
        if (is_surface(ob) or is_sc_curve(ob)) and controls_on(ob):
            out += to_world(ob, cage_points(ob))
        if is_sc_curve(ob):
            try:
                sc = _core()[0]
                crv = curve_tuple(ob, world=True)
                if len(crv[1]) >= 2:
                    ks = sorted(set(crv[1]))
                    out += [tuple(sc.curve_eval(crv, u, 0)[0]) for u in ks]
            except ValueError:
                pass
        out.append(tuple(ob.matrix_world.translation))
    return out


def _likely_nearest(points, region, rv3d, mouse):
    """Those of the points among which the one nearest to the mouse on the screen is, in their order: all are projected at once, and only those
    within a pixel of the least distance are left to be looked at one by one."""
    if len(points) < 50:
        return points
    P = np.array(points, dtype=np.float64)
    q = P @ (M := view3d_utils.projection(region, rv3d))[:, :3].T + M[:, 3]
    w = np.where(q[:, 3] > 0.0, q[:, 3], np.nan)
    x, y = (q[:, 0] / w + 1.0) * region.width / 2.0, (q[:, 1] / w + 1.0) * region.height / 2.0
    d = np.hypot(x - mouse[0], y - mouse[1])
    seen = [(x >= e) & (x <= region.width - e) & (y >= e) & (y <= region.height - e) for e in (-1.0, 1.0)]       # perhaps, surely in the view
    least = d[seen[1]].min() if seen[1].any() else np.inf
    return [points[i] for i in np.flatnonzero(seen[0] & (d <= least + 1.0))]


@objects_by_name()
def _snap_curves(context, exclude, near=None, name=None, surfaces=True):
    """Polylines to snap onto, (curve object or None, points, object name): Surfcore curves and the boundaries of
    displayed surfaces (world space). near: (region, rv3d, mouse, pixels): only of objects whose box comes so near to the mouse;
    name: only of this object (asked at every mouse move, the boundaries of all took half a second at 2000 surfaces)."""
    from . import display_child, is_surface
    lines, obs = [], context.visible_objects
    if name is not None:
        obs = [ob for ob in [object_named(name)] if ob is not None and ob in obs]
    elif near is not None and bpy.context.mode == 'OBJECT':
        from .borders import _near_on_screen, places_of
        bpy.context.evaluated_depsgraph_get()              # (the boxes and places as they are now)
        region, rv3d, mouse, pixels = near
        close = {ob.parent for ob in _near_on_screen(bpy.context.view_layer.objects, region, rv3d, np.array(tuple(mouse), dtype=np.float64), pixels + 1.0)
                 if ob is not None and ob.parent is not None and ob.get("sc_display")}
        order = places_of(obs) if close else {}
        obs = sorted((ob for ob in close if ob in order), key=order.get)
    for ob in obs:
        if ob.name in exclude or ob.get("sc_display"):
            continue
        if is_sc_curve(ob):
            disp = _display_child(ob)
            if disp and len(disp.data.vertices) > 1:
                M = disp.matrix_world
                lines.append((ob, [M @ v.co for v in disp.data.vertices], ob.name))
        elif surfaces and is_surface(ob):
            disp = display_child(ob)
            if disp is None:
                continue
            me = disp.data
            M, co = disp.matrix_world, me.vertices
            lines += [(None, [M @ co[a].co, M @ co[b].co], ob.name) for a, b in _open_edges(me)]
    return lines


def _open_edges(me):
    """The vertex pairs (smaller, larger) of a mesh's edges with one polygon, in the order of the polygons."""
    n = len(me.loops)
    if not n:
        return []
    v, first, size = np.empty(n, np.int32), np.empty(len(me.polygons), np.int32), np.empty(len(me.polygons), np.int32)
    me.loops.foreach_get("vertex_index", v)
    me.polygons.foreach_get("loop_start", first)
    me.polygons.foreach_get("loop_total", size)
    on = np.arange(1, n + 1)
    on[first + size - 1] = first                           # (each polygon's last corner goes back to its first)
    a, b = np.minimum(v, v[on]).astype(np.int64), np.maximum(v, v[on])
    _pairs, at, count = np.unique(a * (len(me.vertices) + 1) + b, return_index=True, return_counts=True)
    at = np.sort(at[count == 1])
    return list(zip(a[at].tolist(), b[at].tolist()))


SNAP_MARK_SECONDS = 0.6
CURVE_PRESS_PX = 10.0                  # curve snap: how near the curve the press must be (Alias 2027.1: 8 px yes, 10.2 no)
_snap_mark = {"p": None, "what": "", "t": 0.0, "timer": False, "ends": ()}


def snap(context, region, rv3d, mouse, alt, ctrl, exclude=(), spacing=0.1, lock=None):
    """World point for a click, with Alias snapping (alias_check/SNAP_2027.md). Returns (point, what).
    Ctrl: the point nearest the mouse on screen, however far. Ctrl+Alt: the nearest place on the curve under the mouse;
    with `lock` (a dict the tool makes at each press and passes on while it drags; a click needs none) the curve is
    chosen at the press and then followed wherever the mouse goes, and a press beside every curve places the point freely. The snapped
    point is marked in the view (Surfcore's own markers: a green square on a point, a diamond on a curve, a plus on the
    grid) while snapping goes on; the curve followed has cyan cross ticks at its ends, as Alias."""
    lock = {} if lock is None else lock
    p, what = _snap(context, region, rv3d, mouse, alt, ctrl, exclude, spacing, lock)
    import time
    _snap_mark.update(p=tuple(p) if what else None, what=what, t=time.monotonic(),
                      ends=_curve_ends(lock.get("name")) if what == "curve" else ())
    if what and not _snap_mark["timer"]:
        _snap_mark["timer"] = True
        bpy.app.timers.register(_snap_mark_expire, first_interval=SNAP_MARK_SECONDS + 0.05)
    return p, what


def drag_point(context, region, rv3d, p0, start, mouse, alt, ctrl, lock, exclude=()):
    """(point, what) of the point p0 dragged from `start` to `mouse` (region px): in the view plane, or with Alias'
    snapping (snap: the curve under the press is followed, however far the mouse goes; beside every curve a free drag)."""
    if alt and ctrl and "name" not in lock:
        snap(context, region, rv3d, start, True, True, exclude=exclude, lock=lock)
    if alt or ctrl:
        p, what = snap(context, region, rv3d, mouse, alt, ctrl, exclude=exclude,
                       spacing=context.scene.surfcore_curve.grid_spacing, lock=lock)
        if what:
            return p, what
    at = view3d_utils.region_2d_to_location_3d
    p0 = Vector(p0)
    return _f3(p0 + at(region, rv3d, mouse, p0) - at(region, rv3d, start, p0)), ""


def _curve_ends(name):
    """[(end point, a point a little inside)] of the curve snapped to, for the cross ticks at its ends."""
    ob = bpy.data.objects.get(name or "")
    if ob is None or not is_sc_curve(ob):
        return ()
    try:
        crv = curve_tuple(ob, world=True)
        a, b = min(crv[1]), max(crv[1])
        ev = _core()[0].curve_eval
        return [(tuple(ev(crv, a, 0)[0]), tuple(ev(crv, a + (b - a) * 0.01, 0)[0])),
                (tuple(ev(crv, b, 0)[0]), tuple(ev(crv, b - (b - a) * 0.01, 0)[0]))]
    except ValueError:
        return ()


def end_tick(q0, q1, half=11.0):
    """The cross tick (two region points) at a curve's end q0, square to the direction to q1 (Alias: 22 px long)."""
    d = Vector(q1) - Vector(q0)
    if d.length < 1e-6:
        return None
    n = Vector((-d.y, d.x)).normalized() * half
    return Vector(q0) - n, Vector(q0) + n


def _snap_mark_expire():
    """Redraw once the marker has gone stale (no snap for SNAP_MARK_SECONDS), so it does not stay drawn."""
    import time
    left = _snap_mark["t"] + SNAP_MARK_SECONDS - time.monotonic()
    if _snap_mark["p"] is not None and left > 0:
        return left + 0.05
    _snap_mark.update(p=None, timer=False)
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    except (AttributeError, ReferenceError):
        pass
    return None


def snap_marker_shape(what, c, size=7.0):
    """Line pairs (region px) of the snap marker centred at c: square (point), diamond (curve), plus (grid)."""
    x, y = c
    s = size
    if what == "point":
        q = [(x - s, y - s), (x + s, y - s), (x + s, y + s), (x - s, y + s)]
    elif what == "curve":
        q = [(x, y - s * 1.3), (x + s * 1.3, y), (x, y + s * 1.3), (x - s * 1.3, y)]
    elif what == "grid":
        return [(x - s, y), (x + s, y), (x, y - s), (x, y + s)]
    else:
        return []
    out = []
    for i in range(4):
        out += [q[i], q[(i + 1) % 4]]
    return out


SNAP_POINT_COLOR = (67 / 255, 1.0, 163 / 255, 1.0)   # a filled green square, 7 x 7 px (the look of Alias' first CV)
END_TICK_COLOR = (100 / 255, 220 / 255, 1.0, 1.0)    # Alias 2027.1: the ticks at the ends of the curve snapped to
SNAP_POINT_HALF = 3.5


def snap_point_fill(c, half=SNAP_POINT_HALF):
    """Two triangles (region px) of the point-snap marker centred at c."""
    x, y = c
    a, b, d, e = (x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)
    return [a, b, d, a, d, e]


def _draw_snap_mark(region, rv3d):
    import time
    m = _snap_mark
    if m["p"] is None or time.monotonic() - m["t"] > SNAP_MARK_SECONDS:
        return
    ticks = []
    for p0, p1 in m["ends"]:
        q0, q1 = _region_point(region, rv3d, Vector(p0)), _region_point(region, rv3d, Vector(p1))
        t = end_tick(q0, q1) if q0 is not None and q1 is not None else None
        if t is not None:
            ticks += [(v.x, v.y, 0.0) for v in t]
    if ticks:
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        sh.uniform_float("color", END_TICK_COLOR)
        batch_for_shader(sh, 'LINES', {"pos": ticks}).draw(sh)
    c = _region_point(region, rv3d, Vector(m["p"]))
    if c is None:
        return
    if m["what"] == "point":
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        sh.uniform_float("color", SNAP_POINT_COLOR)
        batch_for_shader(sh, 'TRIS', {"pos": [(a, b, 0.0) for a, b in snap_point_fill((c.x, c.y))]}).draw(sh)
        return
    lines = snap_marker_shape(m["what"], (c.x, c.y))
    if not lines:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", (region.width, region.height))
    sh.uniform_float("lineWidth", 2.0)
    sh.uniform_float("color", (1.0, 0.9, 0.1, 1.0))
    gpu.state.blend_set('ALPHA')
    batch_for_shader(sh, 'LINES', {"pos": [(a, b, 0.0) for a, b in lines]}).draw(sh)
    gpu.state.blend_set('NONE')


def _nearest_seen(crv, p, n, region, rv3d, m):
    """The place on the curve nearest the mouse m on screen, from the place p found on its display of n points. (On the display alone
    it was several mm along the curve off, and jumped from point to point, with the mouse far from the curve.)"""
    sc = _core()[0]
    u = sc.curve_closest(crv, tuple(p))[0]
    a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])

    def far(t):
        s = _region_point(region, rv3d, sc.curve_eval(crv, t, 0)[0])
        return math.inf if s is None else (s - m).length

    def rising(t):
        """> 0: the distance grows with t there (sharp, where the distance itself hardly changes near its least value)."""
        c, v = (Vector(x) for x in sc.curve_eval(crv, t, 1)[:2])
        s = [_region_point(region, rv3d, x) for x in (c, c - v * (1e-3 * (b - a)), c + v * (1e-3 * (b - a)))]
        return None if None in s else (s[0] - m).dot(s[2] - s[1])
    h, best = 2.0 * (b - a) / max(n - 1, 1), float(u)
    d = far(best)
    while h > 1e-4 * (b - a):                          # steps to the better side, halved when neither is better
        t = min((max(a, best - h), min(b, best + h)), key=far)
        if far(t) < d:
            best, d = t, far(t)
        else:
            h /= 2.0
    lo, hi = max(a, best - 2.0 * h), min(b, best + 2.0 * h)
    if (rising(lo) or 0.0) < 0.0 < (rising(hi) or 0.0):
        for _ in range(30):
            best = (lo + hi) / 2.0
            lo, hi = (lo, best) if (rising(best) or 0.0) > 0.0 else (best, hi)
    return sc.curve_eval(crv, best, 0)[0]


def _snap(context, region, rv3d, mouse, alt, ctrl, exclude, spacing, lock):
    if view3d_utils.stretched(region) is not None:     # (Set Non Proportional View: by the exact lines it draws)
        from .nonprop import snap_to
        return snap_to(context, region, mouse, alt, ctrl, exclude, spacing, lock)
    m = Vector(mouse)
    if ctrl and not alt:
        best, bd = None, 1e30                          # Alias: the nearest point seen, at any distance
        for p in _likely_nearest(_snap_points(context, exclude), region, rv3d, mouse):
            s = _region_point(region, rv3d, p)
            if s is not None and (s - m).length < bd and 0 <= s.x <= region.width and 0 <= s.y <= region.height:
                best, bd = p, (s - m).length
        if best is not None:
            return _f3(best), "point"
    if ctrl and alt and lock.get("name", "") is not None:
        best, at = None, None
        lines = _snap_curves(context, exclude, (region, rv3d, mouse, CURVE_PRESS_PX), lock.get("name"))
        if lines:
            from .borders import segments_on_screen
            own = np.repeat(np.arange(len(lines)), [len(ln[1]) - 1 for ln in lines])
            a, b, along = segments_on_screen(region, rv3d, [tuple(p) for ln in lines for p in ln[1][:-1]],
                                             [tuple(p) for ln in lines for p in ln[1][1:]])
            ab, q = b - a, np.array(tuple(m), dtype=np.float64)
            L2 = (ab * ab).sum(1)
            f = np.clip(((q - a) * ab).sum(1) / np.where(L2 > 0.0, L2, 1.0), 0.0, 1.0)
            d = np.linalg.norm(a + ab * f[:, None] - q, axis=1)
            d = np.where(np.isfinite(d), d, np.inf)
            i = int(np.argmin(d))
            if d[i] < (1e30 if "name" in lock else CURVE_PRESS_PX):
                owner, poly, at = lines[own[i]]
                best = (owner, along(i, f[i]), len(poly))
        if "name" not in lock:
            lock["name"] = at                          # None: pressed beside every curve, no curve snap in this drag
        if best is not None:
            owner, p, n = best
            if owner is not None:                      # exact point on the curve, not on the polyline
                try:
                    p = _nearest_seen(curve_tuple(owner, world=True), p, n, region, rv3d, m)
                except ValueError:
                    pass
            return _f3(p), "curve"
    p = construction_point(region, rv3d, mouse)
    if alt and not ctrl:
        return grid_snap(p, rv3d, spacing), "grid"
    return _f3(p), ""


# --------------------------------------------------------------------------- tool settings and state

class SurfcoreCurveSettings(bpy.types.PropertyGroup):
    degree: EnumProperty(name="Curve Degree", items=[("1", "1", ""), ("2", "2", ""), ("3", "3", ""), ("5", "5", ""),
                                                     ("7", "7", "")], default="3")
    knot_spacing_cv: EnumProperty(name="Knot Spacing", items=[("UNIFORM", "Uniform", ""), ("CHORD", "Chord", "")],
                                  default="UNIFORM")
    knot_spacing_ep: EnumProperty(name="Knot Spacing", items=[("CHORD", "Chord", ""), ("UNIFORM", "Uniform", "")],
                                  default="CHORD")
    progressive: bpy.props.BoolProperty(name="Progressive Degree", default=True,
                                        description="Show the curve from two CVs on, raising the degree with each CV")
    grid_spacing: real_length_property("grid_spacing_m", 0.1, name="Grid", min=1e-6,
                                          description="Spacing for grid snapping (Alt)")
    pivot_cv: EnumProperty(name="Pivot Position", items=PIVOT_ITEMS, default="FIRST",
                           description="Where the new CV curve's pivot goes (Alias: First CV)")
    pivot_ep: EnumProperty(name="Pivot Position", items=PIVOT_ITEMS, default="FIRST",
                           description="Where the new edit point curve's pivot goes (Alias: First CV)")
    arc_degree: IntProperty(name="Degree", default=6, min=2, max=9, description="Degree of keypoint arcs (Alias: 6)")
    arc_spans: IntProperty(name="Spans", default=1, min=1, max=16, description="Spans of keypoint arcs (Alias: 1)")
    concentric_degree: IntProperty(name="Degree", default=6, min=2, max=9,
                                   description="Degree of concentric arcs (Alias' Concentric Arc Options: 6)")
    concentric_spans: IntProperty(name="Spans", default=1, min=1, max=16,
                                  description="Spans of concentric arcs (Alias' Concentric Arc Options: 1)")
    ellipse_ratio: bpy.props.FloatProperty(name="Axis length ratio", default=0.5, min=1e-3, max=1.0,
                                           description="Minor / major axis (Alias: 0.5)")
    kcirc_degree: IntProperty(name="Degree", default=6, min=2, max=9, description="Keypoint circle degree (Alias: 6)")
    kcirc_spans: IntProperty(name="Spans", default=1, min=1, max=16, description="Keypoint circle spans (Alias: 1)")
    circle_degree: IntProperty(name="Degree", default=5, min=1, max=9, description="Circle degree (Alias: 5)")
    circle_spans: IntProperty(name="Spans", default=12, min=3, max=64, description="Circle spans (Alias: 12)")
    line_angle: bpy.props.FloatProperty(name="Angle", default=0.0, min=-360.0, max=360.0,
                                        description="Angle of the line to the picked curve's tangent, counter-"
                                                    "clockwise in the view (degrees; Alias: typed, 0 by default)")
    linearc_radius: real_length_property("linearc_radius_m", 0.1, name="Radius", min=0.0,
                                            description="Radius of the arcs placed at the corners of a line-arc curve")


class _Opts:
    def __init__(self, s, kind):
        self.degree = int(s.degree)
        self.knot_spacing = s.knot_spacing_ep if kind == "EP" else s.knot_spacing_cv
        self.progressive = s.progressive
        self.pivot = {"CV": s.pivot_cv, "EP": s.pivot_ep}.get(kind, "FIRST")
        self.arc_degree = s.arc_degree
        self.arc_spans = s.arc_spans
        self.concentric_degree, self.concentric_spans = s.concentric_degree, s.concentric_spans
        self.kcirc_degree, self.kcirc_spans = s.kcirc_degree, s.kcirc_spans
        self.ellipse_ratio = s.ellipse_ratio
        self.circle_degree, self.circle_spans = s.circle_degree, s.circle_spans
        self.line_angle = s.line_angle
        self.linearc_radius = s.linearc_radius


def building(context):
    name = context.scene.get(BUILD_PROP, "")
    ob = bpy.data.objects.get(name) if name else None
    return ob if is_sc_curve(ob) and ob.name in context.scene.objects else None


POINTS_NEEDED = {"LINE": 2, "ARC3": 3, "RECT": 2, "KCIRC": 2, "CIRCLE": 2, "ELLIPSE": 2, "ARC2": 3, "ARCTAN": 2,
                 "LTAN": 2, "LPERP": 2, "LPAR": 3, "LANGLE": 2, "LTAN2": 2, "OFFPT": 3}
NAMES = {"CV": "curve", "EP": "curve", "LINE": "line", "POLY": "polyline", "ARC3": "arc", "RECT": "rectangle",
         "KCIRC": "circle", "CIRCLE": "circle", "ELLIPSE": "ellipse", "ARC2": "arc", "ARCTAN": "arc",
         "LTAN": "line", "LPERP": "line", "LPAR": "line", "LANGLE": "line", "LTAN2": "line",
         "OFFPT": "arc", "LINEARC": "linearc"}


# --------------------------------------------------------------------------- Add Points

ADD_KEY = "sc_add"      # Add Points in progress: {"base": world curve in drawing order, "n0": CVs, "at": end}


def build_kind(ob):
    """The kind of point placing going on for a curve being built ("ADD" while adding points)."""
    return "ADD" if ob.get(ADD_KEY) else curve_def(ob).get("kind")


def _clamped(deg, k):
    return len(k) >= 2 * (deg + 1) and len(set(k[:deg + 1])) == 1 and len(set(k[-deg - 1:])) == 1


def append_cvs(crv, pts):
    """CVs appended after the last CV, as if the curve were still being drawn (Alias Add Points).
    The knot spacing of the last span continues: a uniform curve stays uniform, which gives the
    same curve as New CV Curve with all the CVs (checked in Alias, alias_check/ADD_POINTS_2027.md)."""
    deg, k, P, w = crv
    m = len(pts)
    if not m:
        return crv
    k = list(k)
    b = k[-1]
    lower = [x for x in k if x < b]
    d = (b - lower[-1]) if lower else 1.0
    # the old end knot (multiplicity deg + 1) becomes a simple interior knot
    knots = k[:-deg - 1] + [b + i * d for i in range(m)] + [b + m * d] * (deg + 1)
    ww = None if w is None else list(w) + [1.0] * m
    return deg, knots, [tuple(q) for q in P] + [tuple(q) for q in pts], ww


def reverse_curve(crv):
    deg, k, P, w = crv
    top = k[-1] + k[0]
    return deg, [top - x for x in reversed(k)], list(reversed(P)), None if w is None else list(reversed(w))


def start_add(context, ob):
    """Add Points: the curve becomes the one being drawn; returns an error text or None."""
    crv = curve_tuple(ob, world=True)
    if not _clamped(crv[0], crv[1]):
        return f"Add Points: {ob.name} is periodic (closed); points can only be added to open curves"
    old = building(context)
    if old is not None and old != ob:
        finish(context)
    ob[ADD_KEY] = json.dumps({"base": [crv[0], list(crv[1]), [list(p) for p in crv[2]], None],
                              "n0": len(crv[2]), "at": ""})
    ob[INPUT_KEY] = [c for p in crv[2] for c in p]
    context.scene[BUILD_PROP] = ob.name
    write_curve(ob, curve_tuple(ob), controls=True)      # CVs shown while adding, as in Alias
    for o in context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob
    return None


def _add_choose_end(ob, p):
    """The first new CV decides the end: the one nearer to it. Adding at the start draws on the
    reversed curve (reversed back when it is written)."""
    st = json.loads(ob[ADD_KEY])
    if st["at"]:
        return
    deg, k, P, w = st["base"]
    q = np.array(p, dtype=float)
    if np.linalg.norm(q - np.array(P[0])) < np.linalg.norm(q - np.array(P[-1])):
        st["base"] = list(reverse_curve((deg, k, P, w)))
        st["at"] = "start"
        ob[INPUT_KEY] = [c for pt in st["base"][2] for c in pt]
    else:
        st["at"] = "end"
    ob[ADD_KEY] = json.dumps(st)


def _rebuild_added(ob):
    from . import to_local
    st = json.loads(ob[ADD_KEY])
    flat = list(ob[INPUT_KEY])
    pts = [tuple(flat[k:k + 3]) for k in range(0, len(flat), 3)]
    deg, k, P, w = st["base"]
    crv = append_cvs((deg, k, P, w), pts[st["n0"]:])
    if st["at"] == "start":
        crv = reverse_curve(crv)
    write_curve(ob, (crv[0], list(crv[1]), to_local(ob, crv[2]), None))
    rebuild_display(ob)
    try:
        from .surftools import update_builds_using
        update_builds_using(ob.name)
    except Exception as e:            # history must never break an edit
        print("Surfcore history:", e)


def add_point(context, kind, p, rv3d=None):
    """Append a point to the curve being built (a new curve if none, or if the last one is complete)."""
    ob = building(context)
    if ob is not None and build_kind(ob) != kind:
        ob = None
    if ob is not None and kind in POINTS_NEEDED and len(ob[INPUT_KEY]) // 3 >= POINTS_NEEDED[kind]:
        ob = None
    if kind == "ADD":
        if ob is None:
            return None                          # Add Points: a curve must be clicked first
        _add_choose_end(ob, p)
        ob[INPUT_KEY] = list(ob[INPUT_KEY]) + [p[0], p[1], p[2]]
        rebuild_from_input(ob, None)
        return ob
    if ob is None:
        ob = new_curve_object(context, NAMES.get(kind, "curve"), kind, p)
        context.scene[BUILD_PROP] = ob.name
        if kind == "RECT":
            if rv3d is not None and not rv3d.is_perspective:
                R = rv3d.view_rotation.to_matrix()
                plane = [list(map(float, R.col[0])), list(map(float, R.col[1]))]
            else:
                plane = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
            ob[CURVE_KEY] = json.dumps({**curve_def(ob), "plane": plane})
        if kind in ("KCIRC", "CIRCLE", "ELLIPSE", "ARC2", "ARCTAN", "LTAN", "LPERP", "LPAR", "LANGLE", "LTAN2",
                    "OFFPT", "LINEARC"):
            if rv3d is not None and not rv3d.is_perspective:
                nrm = list(map(float, rv3d.view_rotation.to_matrix().col[2]))
            else:
                nrm = [0.0, 0.0, 1.0]
            ob[CURVE_KEY] = json.dumps({**curve_def(ob), "normal": nrm})
        for o in context.selected_objects:
            o.select_set(False)
    ob[INPUT_KEY] = list(ob[INPUT_KEY]) + [p[0], p[1], p[2]]
    rebuild_from_input(ob, _Opts(context.scene.surfcore_curve, kind))
    return ob


def move_last_point(context, ob, kind, p):
    flat = list(ob[INPUT_KEY])
    flat[-3:] = [p[0], p[1], p[2]]
    ob[INPUT_KEY] = flat
    rebuild_from_input(ob, _Opts(context.scene.surfcore_curve, kind))


def last_point(context):
    ob = building(context)
    if ob is None or not len(ob[INPUT_KEY]):
        return None
    f = list(ob[INPUT_KEY])
    return _f3(f[-3:])


def finish(context):
    """Next Curve: the curve is done; drop it if it has fewer than two points."""
    ob = building(context)
    context.scene[BUILD_PROP] = ""
    if ob is not None and ob.get(ADD_KEY):
        del ob[ADD_KEY]                          # Add Points: the curve is done, keep it
        return
    if ob is not None and len(ob[INPUT_KEY]) < 6:
        disp = _display_child(ob)
        if disp:
            bpy.data.objects.remove(disp)
        bpy.data.objects.remove(ob)


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_place_point(bpy.types.Operator):
    """Place a point of the new curve (drag before releasing to adjust it)"""
    bl_idname = "surfcore.place_point"
    bl_label = "Place Curve Point"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    kind: EnumProperty(items=[("CV", "CV", ""), ("EP", "Edit Point", ""), ("LINE", "Line", ""), ("POLY", "Polyline", ""),
                              ("ARC3", "Arc (3 points)", ""), ("RECT", "Rectangle", ""),
                              ("KCIRC", "Circle (keypoint)", ""), ("CIRCLE", "Circle", ""),
                              ("ELLIPSE", "Ellipse", ""), ("ARC2", "Arc (2 point)", ""), ("ARCTAN", "Arc tangent", ""),
                              ("LTAN", "Line tangent", ""), ("LPERP", "Line perpendicular", ""), ("LPAR", "Parallel line", ""),
                              ("LANGLE", "Line at angle", ""), ("LTAN2", "Line tangent to two curves", ""),
                              ("OFFPT", "Concentric arc", ""), ("LINEARC", "Line-arc", ""),
                              ("ADD", "Add Points", "")], default="CV", options={'HIDDEN'})

    def _point(self, context, event, index):
        b = building(context)
        mouse = (event.mouse_region_x, event.mouse_region_y)
        exclude = {b.name} if b else set()
        if index in CURVE_STEPS.get(self.kind, ()):
            hit = pick_curve(context, context.region, context.region_data, mouse, exclude)
            if hit is None:
                return None, "no curve", None
            return hit[2], "on curve", hit
        p, what = snap(context, context.region, context.region_data, mouse, event.alt, event.ctrl, exclude=exclude,
                       spacing=context.scene.surfcore_curve.grid_spacing, lock=self._lock)
        return p, what, None

    def _next_index(self, context):
        b = building(context)
        if b is None or build_kind(b) != self.kind:
            return 0
        n = len(b[INPUT_KEY]) // 3
        need = POINTS_NEEDED.get(self.kind)
        return 0 if need and n >= need else n

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if self.kind == "ADD" and (building(context) is None or build_kind(building(context)) != "ADD"):
            hit = pick_curve(context, context.region, context.region_data,
                             (event.mouse_region_x, event.mouse_region_y))
            if hit is None:
                self.report({'WARNING'}, "Add Points: click the curve to add CVs to")
                return {'CANCELLED'}
            msg = start_add(context, hit[0])
            if msg:
                self.report({'WARNING'}, msg)
                return {'CANCELLED'}
            self.report({'INFO'}, f"Add Points: {hit[0].name}; click the new CVs (they continue the nearer end), "
                                  "Enter: done")
            return {'FINISHED'}
        if self.kind in ORTHO_ONLY and context.region_data is not None and context.region_data.is_perspective:
            # Alias 2027.1 (alias_check/KEYPOINT_LINES_2027.md): "You cannot use the PERSP window."
            self.report({'WARNING'}, f"{ORTHO_ONLY[self.kind]}: you cannot use the perspective window "
                                     "(use an orthographic view: Top, Front, Side)")
            return {'CANCELLED'}
        self.index = self._next_index(context)
        self._lock = {}                                 # curve snap: the curve under this press (Alias)
        p, what, ref = self._point(context, event, self.index)
        if p is None:
            self.report({'WARNING'}, "Click on a curve (a Surfcore curve) for this step")
            return {'CANCELLED'}
        if ref is not None and self.index > 0:
            set_ref(building(context), self.index, ref[0].name, ref[1])
        self.ob = add_point(context, self.kind, p, context.region_data)
        if ref is not None and self.index == 0:
            set_ref(self.ob, 0, ref[0].name, ref[1])
            rebuild_from_input(self.ob, _Opts(context.scene.surfcore_curve, self.kind))
        self._header(context, p, what)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _header(self, context, p, what):
        n = len(self.ob[INPUT_KEY]) // 3
        label = {"EP": "edit point", "CV": "CV", "ADD": "CV"}.get(self.kind, "point")
        title = {"EP": "New Edit Point Curve", "CV": "New CV Curve", "LINE": "Line", "POLY": "Polyline",
                 "ARC3": "Arc (start, point on arc, end)", "RECT": "Rectangle (two corners)",
                 "KCIRC": "Circle (centre, point on circle)", "CIRCLE": "Circle (centre, point on circle)",
                 "ELLIPSE": "Ellipse (centre, end of major axis)", "ARC2": "Arc (start, end, centre)",
                 "ARCTAN": "Arc tangent (point on a curve, end)", "LTAN": "Line tangent (start, then the curve)",
                 "LPERP": "Line perpendicular (start, then the curve)",
                 "LPAR": "Parallel line (curve, start, end)", "LANGLE": "Line at angle (curve, end)",
                 "LTAN2": "Line tangent to two curves (click both curves)",
                 "OFFPT": "Concentric arc (arc, start point, end point)",
                 "LINEARC": "Line-arc (start, line end, arc end, ... Enter to finish)", "ADD": "Add Points"}[self.kind]
        snap_txt = f"  [{what} snap]" if what else ""
        context.area.header_text_set(f"{title}: {label} {n} at "
                                     f"{p[0]:.4f} {p[1]:.4f} {p[2]:.4f}{snap_txt}   Tab: type   Backspace: remove last   "
                                     f"Enter: {'done' if self.kind == 'ADD' else 'next curve'}")

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            p, what, ref = self._point(context, event, self.index)
            if p is None:
                return {'RUNNING_MODAL'}
            if ref is not None:
                set_ref(self.ob, self.index, ref[0].name, ref[1])
            move_last_point(context, self.ob, self.kind, p)
            self._header(context, p, what)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            n = len(self.ob[INPUT_KEY]) // 3
            nxt = "done" if self.kind == "ADD" else "next curve"
            self.report({'INFO'}, f"{self.ob.name}: {n} points (Tab: type, Backspace: remove last, Enter: {nxt})")
            return {'FINISHED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_curve_key(bpy.types.Operator):
    """Keys of the curve tools: remove the last point, or start the next curve"""
    bl_idname = "surfcore.curve_key"
    bl_label = "Curve Tool Key"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(items=[("BACK", "Remove last point", ""), ("NEXT", "Next Curve", "")], default="NEXT", options={'HIDDEN'})

    def execute(self, context):
        ob = building(context)
        if self.action == "NEXT":
            if ob is None:
                finish(context)
                return {'CANCELLED', 'PASS_THROUGH'}         # (Enter: Repeat Last Tool)
            finish(context)
            self.report({'INFO'}, "Next curve")
            return {'FINISHED'}
        if ob is None:
            return {'CANCELLED'}
        if ob.get(ADD_KEY):
            n0 = json.loads(ob[ADD_KEY])["n0"]
            if len(ob[INPUT_KEY]) // 3 <= n0:
                return {'CANCELLED'}              # only added CVs can be removed
            ob[INPUT_KEY] = list(ob[INPUT_KEY])[:-3]
            rebuild_from_input(ob, None)
            return {'FINISHED'}
        flat = list(ob[INPUT_KEY])[:-3]
        ob[INPUT_KEY] = flat
        if not flat:
            finish(context)
            return {'FINISHED'}
        kind = curve_def(ob).get("kind", "CV")
        rebuild_from_input(ob, _Opts(context.scene.surfcore_curve, kind))
        return {'FINISHED'}


def _parse_point(text, last):
    """"x y z" absolute, "r dx dy dz" relative (commas allowed), as on Alias' prompt line."""
    t = text.strip().lower().replace(",", " ")
    rel = t.startswith("r")
    if rel or t.startswith("a"):
        t = t[1:]
    vals = [float(v) for v in t.split()]
    if len(vals) == 2:
        vals.append(0.0)
    if len(vals) != 3:
        raise ValueError("type three numbers: x y z (or r dx dy dz for relative)")
    if rel:
        if last is None:
            raise ValueError("relative input needs a previous point")
        return (last[0] + vals[0], last[1] + vals[1], last[2] + vals[2])
    return tuple(vals)


class SURFCORE_OT_type_point(bpy.types.Operator):
    """Type the next point: x y z (absolute) or r dx dy dz (relative to the last point).
    Values are in scene units (the add-on keeps Blender's units)"""
    bl_idname = "surfcore.type_point"
    bl_label = "Enter Point"
    bl_options = {'REGISTER', 'UNDO'}

    kind: EnumProperty(items=[("CV", "CV", ""), ("EP", "Edit Point", ""), ("LINE", "Line", ""), ("POLY", "Polyline", ""),
                              ("ARC3", "Arc (3 points)", ""), ("RECT", "Rectangle", ""),
                              ("KCIRC", "Circle (keypoint)", ""), ("CIRCLE", "Circle", ""),
                              ("ELLIPSE", "Ellipse", ""), ("ARC2", "Arc (2 point)", ""), ("ARCTAN", "Arc tangent", ""),
                              ("LTAN", "Line tangent", ""), ("LPERP", "Line perpendicular", ""), ("LPAR", "Parallel line", ""),
                              ("LANGLE", "Line at angle", ""), ("LTAN2", "Line tangent to two curves", ""),
                              ("OFFPT", "Concentric arc", ""), ("LINEARC", "Line-arc", ""),
                              ("ADD", "Add Points", "")], default="CV", options={'HIDDEN'})
    text: StringProperty(name="x y z", description="x y z, or r dx dy dz for relative input")

    def invoke(self, context, event):
        self.text = ""
        return context.window_manager.invoke_props_dialog(self, title="Enter point (x y z, or r dx dy dz)")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        try:
            p = _parse_point(self.text, last_point(context))
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        if add_point(context, self.kind, p, context.region_data) is None:
            self.report({'WARNING'}, "Add Points: click the curve to add CVs to first")
            return {'CANCELLED'}
        return {'FINISHED'}


# --------------------------------------------------------------------------- tools

def _curve_keymap(kind):
    return (
        ("surfcore.place_point", {"type": 'LEFTMOUSE', "value": 'PRESS'}, {"properties": [("kind", kind)]}),
        ("surfcore.place_point", {"type": 'LEFTMOUSE', "value": 'PRESS', "alt": True}, {"properties": [("kind", kind)]}),
        ("surfcore.place_point", {"type": 'LEFTMOUSE', "value": 'PRESS', "ctrl": True}, {"properties": [("kind", kind)]}),
        ("surfcore.place_point", {"type": 'LEFTMOUSE', "value": 'PRESS', "ctrl": True, "alt": True},
         {"properties": [("kind", kind)]}),
        ("surfcore.type_point", {"type": 'TAB', "value": 'PRESS'}, {"properties": [("kind", kind)]}),
        ("surfcore.curve_key", {"type": 'BACK_SPACE', "value": 'PRESS'}, {"properties": [("action", 'BACK')]}),
        ("surfcore.curve_key", {"type": 'RET', "value": 'PRESS'}, {"properties": [("action", 'NEXT')]}),
        ("surfcore.curve_key", {"type": 'NUMPAD_ENTER', "value": 'PRESS'}, {"properties": [("action", 'NEXT')]}),
        # middle and right button: nothing (keeps Blender from orbiting or opening menus)
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None),
    )


class SURFCORE_OT_noop(bpy.types.Operator):
    bl_idname = "surfcore.noop"
    bl_label = "Nothing"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        return {'FINISHED'}


class SURFCORE_TL_cv_curve(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.cv_curve_tool"
    bl_label = "New CV Curve"
    bl_description = ("Click to place control points. Alt: grid snap, Ctrl: point snap, Ctrl+Alt: curve snap. "
                      "Tab: type a point. Backspace: remove last. Enter: next curve")
    bl_icon = "ops.curve.draw"
    bl_widget = None
    bl_keymap = _curve_keymap("CV")

    def draw_settings(context, layout, tool):
        s = context.scene.surfcore_curve
        layout.prop(s, "knot_spacing_cv")
        layout.prop(s, "degree")
        layout.prop(s, "progressive")
        layout.prop(s, "pivot_cv")
        layout.prop(s, "grid_spacing")


class SURFCORE_TL_ep_curve(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.ep_curve_tool"
    bl_label = "New Edit Point Curve"
    bl_description = ("Click to place points the curve passes through. Alt: grid snap, Ctrl: point snap, "
                      "Ctrl+Alt: curve snap. Tab: type a point. Backspace: remove last. Enter: next curve")
    bl_icon = "ops.curve.pen"
    bl_widget = None
    bl_keymap = _curve_keymap("EP")

    def draw_settings(context, layout, tool):
        s = context.scene.surfcore_curve
        layout.prop(s, "knot_spacing_ep")
        layout.prop(s, "degree")
        layout.prop(s, "pivot_ep")
        layout.prop(s, "grid_spacing")


def _keypoint_tool(idname, label, kind, icon, desc, settings=()):
    def draw_settings(context, layout, tool):
        s = context.scene.surfcore_curve
        for prop in settings:
            layout.prop(s, prop)
        layout.prop(s, "grid_spacing")
    return type("SURFCORE_TL_" + kind.lower(), (bpy.types.WorkSpaceTool,), {
        "bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": idname, "bl_label": label,
        "bl_description": desc + ". Alt: grid snap, Ctrl: point snap, Ctrl+Alt: curve snap. Tab: type a point",
        "bl_icon": icon, "bl_widget": None, "bl_keymap": _curve_keymap(kind), "draw_settings": draw_settings})


SURFCORE_TL_line = _keypoint_tool("surfcore.line_tool", "Line", "LINE", "ops.gpencil.primitive_line",
                                  "Click start and end point (degree 1)")
SURFCORE_TL_polyline = _keypoint_tool("surfcore.polyline_tool", "Polyline", "POLY", "ops.gpencil.primitive_polyline",
                                      "Click the corners, Enter to finish (degree 1)")
SURFCORE_TL_arc3 = _keypoint_tool("surfcore.arc3_tool", "Arc (3 Point)", "ARC3", "ops.gpencil.primitive_arc",
                                  "Click start, a point on the arc, end (Alias: degree 6, 1 span)",
                                  ("arc_degree", "arc_spans"))
SURFCORE_TL_kcirc = _keypoint_tool("surfcore.kcircle_tool", "Circular Arc", "KCIRC", "ops.gpencil.primitive_circle",
                                   "Click the centre, then a point on the circle (Alias: degree 6, 1 span)",
                                   ("kcirc_degree", "kcirc_spans"))
SURFCORE_TL_circle = _keypoint_tool("surfcore.circle_tool", "Circle", "CIRCLE", "ops.gpencil.primitive_circle",
                                    "Click the centre, then a point on the circle (Alias: periodic, degree 5, 12 spans)",
                                    ("circle_degree", "circle_spans"))
SURFCORE_TL_ellipse = _keypoint_tool("surfcore.ellipse_tool", "Ellipse", "ELLIPSE", "ops.gpencil.primitive_circle",
                                     "Click the centre, then the end of the major axis (Alias: periodic, degree 3, 36 spans)",
                                     ("ellipse_ratio",))
SURFCORE_TL_arc2 = _keypoint_tool("surfcore.arc2_tool", "Arc (2 Point)", "ARC2", "ops.gpencil.primitive_arc",
                                  "Click start and end, then the centre (Alias: degree 6, 1 span)", ("arc_degree", "arc_spans"))
SURFCORE_TL_arctan = _keypoint_tool("surfcore.arctan_tool", "Arc Tangent to Curve", "ARCTAN", "ops.gpencil.primitive_arc",
                                    "Click on a curve where the arc starts tangent to it, then the end point",
                                    ("arc_degree", "arc_spans"))
SURFCORE_TL_ltan = _keypoint_tool("surfcore.ltan_tool", "Line Tangent to Curve", "LTAN", "ops.gpencil.primitive_line",
                                  "Click the start point, then the curve: the line ends where it touches the curve")
SURFCORE_TL_lperp = _keypoint_tool("surfcore.lperp_tool", "Line Perpendicular", "LPERP", "ops.gpencil.primitive_line",
                                   "Click the start point, then the curve: the line ends at the foot of the perpendicular")
SURFCORE_TL_lpar = _keypoint_tool("surfcore.lpar_tool", "Parallel Line", "LPAR", "ops.gpencil.primitive_line",
                                  "Click a curve (its direction there), then start and end of the parallel line")
SURFCORE_TL_langle = _keypoint_tool("surfcore.langle_tool", "Line at Angle", "LANGLE", "ops.gpencil.primitive_line",
                                    "Click a curve (the line starts there), then the end: the line runs at the set angle "
                                    "to the curve's tangent", ("line_angle",))
SURFCORE_TL_ltan2 = _keypoint_tool("surfcore.ltan2_tool", "Line Tangent From/to Curve", "LTAN2",
                                   "ops.gpencil.primitive_line", "Click the first curve, then the second curve")
SURFCORE_TL_offpt = _keypoint_tool("surfcore.offpt_tool", "Concentric Arc", "OFFPT", "ops.gpencil.primitive_arc",
                                   "Click an arc, then the start point (the radius), then the end point "
                                   "(an orthographic view, as Alias)", ("concentric_degree", "concentric_spans"))
SURFCORE_TL_linearc = _keypoint_tool("surfcore.linearc_tool", "Line-Arc", "LINEARC", "ops.gpencil.primitive_polyline",
                                     "Click the start, then the end of a line, the end of a tangent arc, the end of "
                                     "the next line ... (Enter to finish)")
SURFCORE_TL_add = _keypoint_tool("surfcore.add_points_tool", "Add Points", "ADD", "ops.curve.extrude_move",
                                 "Click a curve, then the new CVs: they continue the curve at the nearer end "
                                 "(Enter: done)")
SURFCORE_TL_rect = _keypoint_tool("surfcore.rect_tool", "Rectangle", "RECT", "ops.gpencil.primitive_box",
                                  "Click two opposite corners on the construction plane (degree 1)")


# --------------------------------------------------------------------------- CV overlay

HULL_COLOR = (0.93, 0.62, 0.30, 0.9)
_handle = None


def draw_cv_overlay():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        _draw_snap_mark(region, rv3d)
    except (ReferenceError, ValueError, TypeError):
        pass
    from . import cage_points, controls_on, to_world
    hull, marks = [], []
    for ob in drawn_in_scene(ctx.scene, CURVE_KEY):
        if not is_sc_curve(ob) or not controls_on(ob) or not ob.visible_get():
            continue
        try:
            pts = [_region_point(region, rv3d, p) for p in to_world(ob, cage_points(ob))]
        except (ReferenceError, ValueError):
            continue
        for a, b in zip(pts, pts[1:]):
            if a is not None and b is not None:
                hull += [a, b]
        for k, p in enumerate(pts):
            if p is None:
                continue
            x, y, r = p.x, p.y, 4.0
            if k == 0:          # first CV: square
                q = [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]
                marks += [q[0], q[1], q[1], q[2], q[2], q[3], q[3], q[0]]
            elif k == 1:        # second CV: "U" (shows the direction of the curve)
                marks += [(x - r, y + r), (x - r, y - r * 0.4), (x - r, y - r * 0.4), (x, y - r),
                          (x, y - r), (x + r, y - r * 0.4), (x + r, y - r * 0.4), (x + r, y + r)]
            else:               # other CVs: cross
                marks += [(x - r, y - r), (x + r, y + r), (x - r, y + r), (x + r, y - r)]
    if not hull and not marks:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.0)
    shader.uniform_float("color", HULL_COLOR)
    if hull:
        batch_for_shader(shader, 'LINES', {"pos": [(p.x, p.y) for p in hull]}).draw(shader)
    if marks:
        gpu.state.line_width_set(1.5)
        batch_for_shader(shader, 'LINES', {"pos": marks}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


CLASSES = (SurfcoreCurveSettings, SURFCORE_OT_place_point, SURFCORE_OT_curve_key, SURFCORE_OT_type_point,
           SURFCORE_OT_noop)
TOOLS = (SURFCORE_TL_cv_curve, SURFCORE_TL_ep_curve, SURFCORE_TL_circle, SURFCORE_TL_line, SURFCORE_TL_polyline,
         SURFCORE_TL_arc3, SURFCORE_TL_arc2, SURFCORE_TL_arctan, SURFCORE_TL_kcirc, SURFCORE_TL_ellipse, SURFCORE_TL_rect,
         SURFCORE_TL_ltan, SURFCORE_TL_lperp, SURFCORE_TL_lpar, SURFCORE_TL_langle, SURFCORE_TL_ltan2, SURFCORE_TL_offpt,
         SURFCORE_TL_linearc, SURFCORE_TL_add)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_curve = bpy.props.PointerProperty(type=SurfcoreCurveSettings)
    for i, t in enumerate(TOOLS):
        bpy.utils.register_tool(t, separator=(i in (0, 3)), group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_cv_overlay, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    for t in reversed(TOOLS):
        bpy.utils.unregister_tool(t)
    if hasattr(bpy.types.Scene, "surfcore_curve"):
        del bpy.types.Scene.surfcore_curve
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
