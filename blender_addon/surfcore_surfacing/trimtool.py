# SPDX-License-Identifier: GPL-3.0-or-later
"""Trim Surface the Alias way (alias_check/TRIM_2027.md).

Pick the surfaces (with 3D Trimming off only surfaces that have curves on surface), then the trim
geometry: with 3D Trimming, free curves are projected at once (Vector: X, Y, Z, View, Picked, Normal)
or, with Intersect, the intersection with other surfaces is taken. Clicks inside a picked surface put
region selectors (crosshairs); the regions are bounded by all trim curves together (trimregions.py).
The in-canvas buttons Keep / Discard / Divide (Enter: the highlighted one, the type used last) trim;
afterwards the tool stays, and Revert undoes the last trim with the picks and selectors restored.
Restart clears the picks. Options: the Trim Control panel in the sidebar while the tool runs.

The session logic is in TrimSession (scriptable, used by the smoke test); SURFCORE_OT_trim is the
modal tool around it, and its execute runs it from a script (trimscript.py).
"""
import json
import math

import blf
from .nametable import object_named, objects_by_name
import bpy
import gpu
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, IntProperty, PointerProperty
from . import viewmath as view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from . import trimregions as tr

USED_KEY = "sc_cos_used"          # a curve on surface that became a trim edge (Alias: no longer a free COS)
HISTORY_KEY = "sc_trim_history"      # Create History: what to project / intersect again when an input moves
STAGE_COS_KEY = "sc_trim_stage_cos"   # per trim stage: the curves on surface it used (Untrim Last frees them)
TOOL_KEY = "sc_trim_tool"             # Query Edit: what the last trim with history used (curves, selectors, options, pieces)
OPTIONS = ("three_d", "method", "create_history", "extend", "vector", "picked_vector", "limit_projection", "positive_distance",
           "negative_distance", "divide_history")
TYPES = ("KEEP", "DISCARD", "DIVIDE")
TYPE_COLOR = {"KEEP": (0.30, 0.85, 1.0, 1.0), "DISCARD": (0.62, 0.05, 0.20, 1.0), "DIVIDE": (0.25, 0.80, 0.35, 1.0)}
ACTIVE = {"op": None}

PROMPTS = {
    "none": "Select surfaces to trim.",
    "2d": "Shift select to add or remove surfaces or click or box select to select trim regions or ctrl select "
          "curves on surface to remove.",
    "project": "Shift select to add or remove surfaces or select trimming curves or click or box select to select "
               "trim regions or ctrl select curves on surface to remove.",
    "intersect": "Shift select to add or remove surfaces or select intersecting surfaces or click or box select to "
                 "select trim regions or ctrl select curves on surface to remove.",
    "done": "Select revert to undo the last trim operation, or select surfaces to continue trimming.",
}
CV_PROMPTS = {
    "none": "Select a surface to trim convert.",
    "2d": "Click to select trim region.",
    "project": "Select curves to project or click to select trim region.",
    "intersect": "Select surfaces to intersect or click to select trim region.",
    "done": "Revert to undo trim convert or select next surface.",
}
CV_COLOR = {"CONVERT": (1.0, 0.92, 0.15, 1.0), "DIVIDE": (0.25, 0.80, 0.35, 1.0)}
NOT_FOUR = "Trimmed region does not have 4 edges. Trim convert failed."


def _sc():
    from . import sc
    return sc


# --------------------------------------------------------------------------- settings (Trim Control)

def _cv_value(self, context):
    """Trim Convert Settings changed: with Auto Update, the last conversion follows at once."""
    op = ACTIVE["op"]
    if op is not None and self.cv_auto_update and op.session.mode == "CONVERT" and op.session.last_convert             and not _CV_FILLING["on"]:
        op.session.update_convert(context)
        _redraw(context)


_CV_FILLING = {"on": False}       # the window is being filled with the result's values (no Auto Update then)


def _changed(self, context):
    op = ACTIVE["op"]
    if op is not None:
        op.session.settings_changed(context)
        _redraw(context)


def _is_vector(self, ob):
    return ob.get("sc_construction") == "VECTOR"


VECTORS = [("X", "X", "Project along X"), ("Y", "Y", "Project along Y"), ("Z", "Z", "Project along Z"),
           ("VIEW", "View", "Along the view direction when the curve was picked (Alias default)"),
           ("PICKED", "Picked", "Along the Picked Vector"),
           ("NORMAL", "Normal", "Along the surface normal at each point")]


class SurfcoreTrimSettings(bpy.types.PropertyGroup):
    three_d: BoolProperty(name="3D Trimming", default=False, update=_changed,
                          description="Trim with free curves projected onto the surfaces, or with intersecting "
                                      "surfaces (Alias default off: only curves on surface)")
    method: EnumProperty(name="Method", items=[("PROJECT", "Project", "Project the picked curves"),
                                               ("INTERSECT", "Intersect", "Intersect with the picked surfaces")],
                         default="PROJECT", update=_changed)
    create_history: BoolProperty(name="Create History", default=False,
                                 description="The trim follows when a projected curve or an intersecting surface "
                                             "changes (3D Trimming; Keep and Discard)")
    extend: BoolProperty(name="Extend", default=False, update=_changed,
                         description="Lengthen curves that stop short of an edge or another curve until they reach it")
    vector: EnumProperty(name="Vector", items=VECTORS, default="VIEW", update=_changed)
    picked_vector: FloatVectorProperty(name="Picked Vector", size=3, default=(0.0, 0.0, 1.0), update=_changed)
    picked_vector_object: PointerProperty(name="Vector", type=bpy.types.Object, poll=_is_vector, update=_changed,
                                          description="A construction vector (its arrow); empty: the typed vector")
    limit_projection: BoolProperty(name="Limit Projection", default=False, update=_changed,
                                   description="Project only within the distances below along the vector (so a "
                                               "curve does not also land on the far side of a closed part)")
    positive_distance: bpy.props.FloatProperty(name="Positive Distance", default=0.0, min=0.0, unit='LENGTH',
                                               update=_changed)
    negative_distance: bpy.props.FloatProperty(name="Negative Distance", default=0.0, min=0.0, unit='LENGTH',
                                               update=_changed)
    show_intersections: BoolProperty(name="Show Intersections", default=True,
                                     description="Green markers where trim curves meet, yellow at free curve ends")
    show_preview: BoolProperty(name="Show Preview", default=False, update=_changed,
                               description="Highlight what the trim will leave in yellow")
    selector_length: IntProperty(name="Region Selector Length", default=25, min=4, max=200,
                                 description="Half length of the region selector crosshairs in pixels")
    divide_history: BoolProperty(name="Trim Divide History", default=True,
                                 description="Divided pieces follow the original surface when it changes (history)")
    show_last_selectors: BoolProperty(name="Show Last Selectors", default=False,
                                      description="Picking a surface again brings back its last selectors")
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="Picking a curve also picks the curves joined to it tangentially")
    mouse_defines_action: BoolProperty(name="Mouse Defines Action", default=False,
                                       description="Left click: Keep selector, middle: Discard, right: Divide; "
                                                   "Space trims")
    trim_type: EnumProperty(name="Default", items=[(t, t.title(), "") for t in TYPES], default="KEEP",
                            description="The highlighted button (the type used last); Enter does it")
    # Trim Convert Settings (Alias keeps them apart from Trim Surface's)
    cv_three_d: BoolProperty(name="3D Trimming", default=False, update=_changed,
                             description="Define the region with free curves (projected) or intersecting surfaces")
    cv_method: EnumProperty(name="Method", items=[("PROJECT", "Project", ""), ("INTERSECT", "Intersect", "")],
                            default="PROJECT", update=_changed)
    cv_extend: BoolProperty(name="Extend", default=False, update=_changed,
                            description="Lengthen curves that stop short of an edge or another curve")
    cv_vector: EnumProperty(name="Vector", items=VECTORS, default="VIEW", update=_changed)
    cv_picked_vector: FloatVectorProperty(name="Picked Vector", size=3, default=(0.0, 0.0, 1.0), update=_changed)
    cv_picked_vector_object: PointerProperty(name="Vector", type=bpy.types.Object, poll=_is_vector, update=_changed)
    cv_limit_projection: BoolProperty(name="Limit Projection", default=False, update=_changed)
    cv_positive_distance: bpy.props.FloatProperty(name="Positive Distance", default=0.0, min=0.0, unit='LENGTH',
                                                  update=_changed)
    cv_negative_distance: bpy.props.FloatProperty(name="Negative Distance", default=0.0, min=0.0, unit='LENGTH',
                                                  update=_changed)
    cv_udeg: IntProperty(name="U Degree", default=3, min=1, max=9, update=_cv_value,
                         description="Degree of the new surface (after a convert: the result's; Update refits)")
    cv_vdeg: IntProperty(name="V Degree", default=3, min=1, max=9, update=_cv_value)
    cv_uspans: IntProperty(name="U Spans", default=5, min=1, max=100, update=_cv_value)
    cv_vspans: IntProperty(name="V Spans", default=5, min=1, max=100, update=_cv_value)
    cv_auto_update: BoolProperty(name="Auto Update", default=False,
                                 description="Refit at once when a value changes (off: press Update)")
    cv_switch_uv: BoolProperty(name="Switch U/V", default=False, description="Swap U and V of the new surface")
    cv_show_surface_dev: BoolProperty(name="Show Surface Deviation", default=False,
                                      description="A locator at the largest distance from the trimmed region")
    cv_show_edge_dev: BoolProperty(name="Show Edge Deviations", default=False,
                                   description="The largest distance of each edge from the trim boundary")
    cv_keep_originals: BoolProperty(name="Keep Originals", default=True,
                                    description="Keep the trimmed surface (off: it is deleted when the tool ends)")
    cv_type: EnumProperty(name="Default", items=[("CONVERT", "Convert", ""), ("DIVIDE", "Divide", "")],
                          default="CONVERT")


def settings(context):
    return context.scene.surfcore_trim


# --------------------------------------------------------------------------- helpers

def _surface_objects(context):
    from . import is_surface
    return [o for o in context.view_layer.objects if o is not None and is_surface(o) and o.visible_get()]


def free_cos(ob):
    """Curves on surface of `ob` that are not trim edges yet."""
    from .surfedit import COS_KEY
    out = []
    for c in bpy.data.objects:
        if COS_KEY in c and not c.get(USED_KEY):
            try:
                if json.loads(c[COS_KEY]).get("surface") == ob.name:
                    out.append(c)
            except ValueError:
                continue
    return out


def project_pieces(crv, S, direction, samples=300, limit=None):
    """uv pieces of a curve projected onto S along `direction` (None: the normal), cut where the curve leaves the surface
    and at the seam of a pipe. `limit`: (positive, negative) distance along the direction (Alias' Limit Projection): hits
    farther are dropped."""
    from .surfedit import seam_pieces
    out = []
    for uv, pts in _sc().project_curve_pieces(crv, S, direction, samples):
        runs = [(uv, pts)]
        if limit is not None and direction is not None:
            d = np.asarray(direction, dtype=np.float64)
            d = d / (np.linalg.norm(d) or 1.0)
            C = np.array(_sc().curve_polyline(crv, 64))
            runs, on = [], False
            for u_, q in zip(uv, pts):
                w = C - np.asarray(q, dtype=np.float64)
                perp = w - np.outer(w @ d, d)
                p = C[int(np.argmin(np.einsum("ij,ij->i", perp, perp)))]
                t = float((np.asarray(q) - p) @ d)        # along the vector from the curve to the surface
                if not -limit[1] - 1e-12 <= t <= limit[0] + 1e-12:
                    on = False
                    continue
                if not on:
                    runs.append(([], []))
                    on = True
                runs[-1][0].append(u_)
                runs[-1][1].append(q)
        for u_, q in runs:
            if len(u_) < 2:
                continue
            size = 1 + float(np.abs(np.asarray(q)).max())
            if float(np.linalg.norm(np.subtract(q[0], q[-1]))) < 1e-9 * size:      # a closed curve projected whole
                if max(abs(u_[0][0] - u_[-1][0]), abs(u_[0][1] - u_[-1][1])) < 1e-6 * max(abs(x) for p in u_ for x in (*p, 1.0)):
                    u_ = list(u_[:-1]) + [u_[0]]
            out += [[tuple(map(float, x)) for x in p] for _q, p in seam_pieces(S, q, u_)]
    return out


def _view_dir(context, rv3d=None):
    rv3d = rv3d or getattr(context, "region_data", None)
    if rv3d is None:
        return (0.0, 0.0, -1.0)
    v = rv3d.view_rotation.to_matrix().col[2]
    return (-float(v[0]), -float(v[1]), -float(v[2]))        # from the viewer into the scene


def _redraw(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def chain_of(context, cob, angle=1.0):
    """Curves joined end to end with cob, tangent within `angle` degrees (Chain Select), in chain order. Two ends meet within
    1e-4 of the larger of the two curves (as chainrun.link: the CVs' extent; or the chord where that is longer), so the chain is
    the same whichever of its curves is picked."""
    from .curves import is_sc_curve
    from .curveedit import world
    sc = _sc()
    memo = {}

    def ends(o):
        """([(point, unit direction out of the curve)] at its start and end, its size)."""
        if o.name not in memo:
            c = world(o)
            a, b = c[1][c[0]], c[1][-c[0] - 1]
            out = []
            for t, sgn in ((a, -1.0), (b, 1.0)):
                r = sc.curve_eval(c, t, 1)
                d = np.array(r[1], dtype=np.float64)
                out.append((np.array(r[0], dtype=np.float64), sgn * d / (np.linalg.norm(d) or 1.0)))
            size = max(1e-6, float(np.ptp(np.array(c[2], dtype=np.float64), axis=0).max()), float(np.linalg.norm(out[0][0] - out[1][0])))
            memo[o.name] = (out, size)
        return memo[o.name]
    others = [o for o in context.view_layer.objects if o is not None and o is not cob and is_sc_curve(o)
              and o.visible_get()]
    found, todo = [cob], [cob]
    while todo:
        cur = todo.pop()
        ce_, size_a = ends(cur)
        for o in others:
            if o in found:
                continue
            eo, size_b = ends(o)
            tol = 1e-4 * max(size_a, size_b)
            for p, d in ce_:
                for q, e in eo:
                    if np.linalg.norm(p - q) <= tol and float(np.dot(d, -e)) >= math.cos(math.radians(angle)):
                        found.append(o)
                        todo.append(o)
                        break
                else:
                    continue
                break
    return found[1:]


def retain_vector(context, session, rv3d=None):
    """Retain Vector: a construction vector object (at the 3D cursor) along the current projection vector. As in Alias 2027.1 Trim Surface goes on with
    that direction, also when the view is turned; it is over with Refresh Vector, another vector option or the end of the tool."""
    if session.opt(context, "vector") == "NORMAL":
        return None
    d = session._direction(context, {"dir": session._view(context, rv3d)})
    if session.mode == "TRIM" and session.opt(context, "vector") == "VIEW":
        session.retained = tuple(map(float, d))
    return construction_vector(context, d)


def construction_vector(context, d):
    """A construction vector object (Alias' Retain / Create Vector) along d, at the 3D cursor."""
    from mathutils import Matrix
    z = Vector(d).normalized()
    x = Vector((1.0, 0.0, 0.0)) if abs(z.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    x = (x - z * x.dot(z)).normalized()
    y = z.cross(x)
    M = Matrix((x, y, z)).transposed().to_4x4()
    M.translation = context.scene.cursor.location
    ob = bpy.data.objects.new("construction vector", None)
    ob.empty_display_type = 'SINGLE_ARROW'
    ob.empty_display_size = 0.05
    ob.matrix_world = M
    ob["sc_construction"] = "VECTOR"
    context.collection.objects.link(ob)
    return ob


def record_of(ob):
    """(surface, record) of the Trim Surface with history that cut `ob`, or that divided `ob` off it, when it was not trimmed again
    since; else (None, None). The surface's own name is not in the record: it may be renamed."""
    from .surftools import BUILD_KEY
    if ob is None:
        return None, None
    of = ob
    if TOOL_KEY not in ob:
        try:
            spec = json.loads(ob.get(BUILD_KEY, "{}"))
        except (TypeError, ValueError):
            return None, None
        of = object_named(spec["surfaces"][0]) if spec.get("tool") == "COPYSURF" else None
        if of is None or TOOL_KEY not in of:
            return None, None
    rec = json.loads(of[TOOL_KEY])
    if _stamp(of) != rec["trim"] or (of != ob and ob.name not in rec["pieces"]) \
            or any(n in bpy.data.objects and _stamp(bpy.data.objects[n]) != v for n, v in rec["pieces"].items()):
        return None, None
    return of, rec


def _stamp(ob):
    """The trims of a surface in one number."""
    from zlib import crc32
    from .importing import TRIM_KEY
    return crc32(ob.get(TRIM_KEY, "").encode())


def update_trim_history(name):
    """Create History: surfaces trimmed with curve `name` (projected) or surface `name` (intersected) are
    trimmed again from their loops before that trim. "own" (a script's trim): also when the surface itself changed; one trimmed in
    the view takes its trim along then (in Alias not compared)."""
    from . import REPORT_KEY, rebuild_display
    from .curveedit import world
    from .importing import TRIM_KEY
    from .surfedit import cos_uv, domain, intersection_lines, natural_loop, sworld, trim_followers
    from .history import held
    from .trimorder import moved
    moved(name)
    for ob in [o for o in bpy.data.objects if HISTORY_KEY in o]:
        try:
            h = json.loads(ob[HISTORY_KEY])
        except ValueError:
            continue
        if "at" in h:                                   # (cut again in its place among the fillets: trimorder.py)
            continue
        if name not in [p[0] for p in h["proj"]] and name not in h["isect"] and name not in h["cos"] and not (h.get("own") and name == ob.name):
            continue
        if held(ob):                                    # (Suspend Selected)
            continue
        gone = [n for n in [p[0] for p in h["proj"]] + h["isect"] + h["cos"] if object_named(n) is None]
        if gone:                                        # a deleted curve: without it the trims it made would be lost
            ob[REPORT_KEY] = f"History: input {gone[0]} is missing"
            continue
        S = sworld(ob)
        curves = []
        for src, d in h["proj"]:
            o = object_named(src)
            if o is not None:
                curves += project_pieces(world(o), S, tuple(d) if d else None,
                                         limit=tuple(h["limit"]) if h.get("limit") else None)
        for src in h["isect"]:
            o = object_named(src)
            if o is not None:
                curves += intersection_lines(S, sworld(o))
        for src in h["cos"]:
            o = object_named(src)
            if o is not None:
                curves.append([tuple(p) for p in cos_uv(o, ob)])
        loops = h["before"] or [natural_loop(S)]
        R = tr.Regions(loops, curves, domain(S), h.get("extend", 0.01))
        by = {t: [] for t in TYPES}
        for uv, t in h["selectors"]:
            f = R.face_at(tuple(uv))
            if f is not None and all(f not in v for v in by.values()):
                by[t].append(f)
        rest = by["KEEP"] or [f for f in R.faces() if f not in by["DISCARD"]]
        if not any(by.values()) or not rest:
            continue
        mine = record_of(ob)[1]
        ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in R.boundary(rest)]})
        if mine:
            ob[TOOL_KEY] = json.dumps({**mine, "trim": _stamp(ob)})
        rebuild_display(ob)
        trim_followers(ob.name)


def _delete_surface(name):
    o = object_named(name)
    if o is None:
        return
    me = o.data
    for d in list(o.children):
        bpy.data.objects.remove(d)
    bpy.data.objects.remove(o)
    if me is not None and me.users == 0:
        bpy.data.meshes.remove(me)


def _show_cvs(names):
    """Alias shows the converted surface with its CVs (Controls ON)."""
    from . import set_controls
    for n in names:
        o = object_named(n)
        if o is not None:
            try:
                set_controls(o, True)
            except (RuntimeError, ValueError, KeyError):
                pass


def _select_only(context, obs):
    from . import remember_selection
    for o in context.selected_objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    if obs:
        context.view_layer.objects.active = obs[-1]
    remember_selection(context.view_layer)


def convert_locators(context, orig, loop, new_ob, surface=None, edge=None):
    """Show Surface Deviation / Show Edge Deviations (Trim Convert Settings, or the flags given): deviation
    locators. Returns their summaries."""
    st = settings(context)
    surface = st.cv_show_surface_dev if surface is None else surface
    edge = st.cv_show_edge_dev if edge is None else edge
    out = []
    if not (surface or edge):
        return out
    from . import surface_tuple
    from .diagnose import deviation_locator
    from .surfedit import sworld
    sc = _sc()
    S, N = sworld(orig), surface_tuple(new_ob, world=True)
    (u0, u1), (v0, v1) = (N[2][N[0]], N[2][-N[0] - 1]), (N[3][N[1]], N[3][-N[1] - 1])
    lp = [tuple(p[:2]) for p in loop]
    opts = {"max": True, "min": False, "mean": False, "comb": False}
    if surface:
        g = np.linspace(0.0, 1.0, 15)
        P = np.array(sc.surface_eval(N, [(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b) for a in g for b in g])[0])
        res = sc.face_closest_many(S, [lp], [tuple(map(float, q)) for q in P])
        Q, d = np.array([r[2] for r in res]), np.array([r[3] for r in res])
        deviation_locator(context, "trim_convert_surface_deviation", P, Q, d, opts,
                          float(np.linalg.norm(P.max(0) - P.min(0))))
        out.append(f"surface deviation {float(d.max()) * _mm_per(context):.4g} mm")
    if edge:
        worst = 0.0
        ring = np.array(lp + [lp[0]], dtype=np.float64)        # the boundary densified in uv, then on the surface
        uvd = np.concatenate([np.linspace(a, b, 64, endpoint=False) for a, b in zip(ring, ring[1:])] + [ring[-1:]])
        dense = np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in uvd])[0])
        A_, D_ = dense[:-1], np.diff(dense, axis=0)
        L2 = np.maximum((D_ * D_).sum(1), 1e-300)

        def foot(q):                                          # closest point on the boundary (on the surface)
            w = np.clip(((q - A_) * D_).sum(1) / L2, 0.0, 1.0)
            F = A_ + D_ * w[:, None]
            i = int(np.argmin(np.linalg.norm(F - q, axis=1)))
            lo, hi = max(i - 1, 0), min(i + 2, len(uvd) - 1)  # refined over the neighbouring uv segments
            a0, b0 = float(lo), float(hi)

            def at(x):
                j = min(int(x), len(uvd) - 2)
                f = x - j
                uv_ = uvd[j] * (1 - f) + uvd[j + 1] * f
                return np.array(sc.surface_eval(S, [tuple(map(float, uv_))])[0][0])
            for _ in range(40):
                m1, m2 = a0 + (b0 - a0) / 3, b0 - (b0 - a0) / 3
                if np.linalg.norm(at(m1) - q) <= np.linalg.norm(at(m2) - q):
                    b0 = m2
                else:
                    a0 = m1
            return at(0.5 * (a0 + b0))
        t = np.linspace(0.0, 1.0, 25)
        for name, uvs in (("U0", [(u0, v0 + (v1 - v0) * x) for x in t]), ("U1", [(u1, v0 + (v1 - v0) * x) for x in t]),
                          ("V0", [(u0 + (u1 - u0) * x, v0) for x in t]), ("V1", [(u0 + (u1 - u0) * x, v1) for x in t])):
            P = np.array(sc.surface_eval(N, uvs)[0])
            Q = np.array([foot(q) for q in P])
            d = np.linalg.norm(P - Q, axis=1)
            deviation_locator(context, f"trim_convert_edge_deviation_{name}", P, Q, d, opts,
                              float(np.linalg.norm(P.max(0) - P.min(0))) or 1.0)
            worst = max(worst, float(d.max()))
        out.append(f"edge deviation {worst * _mm_per(context):.4g} mm")
    return out


def _mm_per(context):
    from .units import mm_per_unit
    return mm_per_unit(context.scene)


# --------------------------------------------------------------------------- the session

class TrimSession:
    """State of one Trim Surface run: picked surfaces, trim curves, region selectors, last trim (Revert)."""

    def __init__(self, mode="TRIM"):
        self.mode = mode         # TRIM (Trim Surface) or CONVERT (Trim Convert)
        self.last_convert = None
        self.pending_delete = []
        self.surfs = []          # surface names
        self.curves = []         # {"label", "obj", "kind": COS/PROJ/ISECT, "src", "dir", "per": {surf: [uv pieces]}}
        self.selectors = []      # [surf, (u, v), type]
        self.undo = None
        self.done = 0
        self.last_selectors = {}
        self._regions = {}
        self._geo = {}           # cached 3D drawing data
        self._gaps = {}          # cached open places of the trimming curves
        self.message = ""
        self.opened = None       # Query Edit: {"ob", "pieces", "keys" as they were, "hidden"}
        self.retained = None     # Retain Vector pressed with View: the direction the tool goes on with (Alias), until another vector is chosen
        self.own = False         # Create History: trimmed again also when the surface itself changes (scripts)

    def open(self, context, ob):
        """Query Edit: the trim that cut `ob` (or divided it off) to be done again: the surface as before it, its curves and region
        selectors picked, its options set. The next Keep / Discard / Divide goes into the pieces there are. False: it cannot."""
        from . import hide_object, rebuild_display
        from .importing import TRIM_KEY
        from .surfedit import STAGES_KEY
        from .units import to_units
        of, rec = record_of(ob)
        if of is None:
            return False
        if any(c["kind"] != "COS" and c["src"] not in bpy.data.objects or c["kind"] == "COS" and c["obj"] not in bpy.data.objects
               for c in rec["curves"]):
            self.message = "a trimming curve or surface is missing"
            return False
        st = settings(context)
        for n, v in rec["options"].items():
            setattr(st, n, to_units(v, context.scene) if n.endswith("_distance") else v)
        st.picked_vector_object = object_named(rec.get("vector_object") or "")
        st.trim_type = rec["selectors"][-1][1]
        pieces = [o for o in (object_named(n) for n in rec["pieces"]) if o is not None]
        self.opened = {"ob": of.name, "pieces": [o.name for o in pieces], "hidden": {o.name: o.hide_get() for o in pieces},
                       "keys": {o.name: {k: o.get(k) for k in (TRIM_KEY, STAGES_KEY, STAGE_COS_KEY, HISTORY_KEY, TOOL_KEY)} for o in [of, *pieces]}}
        self.own = bool(json.loads(of.get(HISTORY_KEY, "{}")).get("own"))
        free = (json.loads(of.get(STAGE_COS_KEY, "[]")) or [[]])[-1]
        self.opened["used"] = [n for n in free if n in bpy.data.objects and bpy.data.objects[n].get(USED_KEY)]
        for n in self.opened["used"]:
            del bpy.data.objects[n][USED_KEY]
        for key in (STAGES_KEY, STAGE_COS_KEY):            # (the trim is taken back: its stage goes)
            of[key] = json.dumps(json.loads(of.get(key, "[]"))[:-1])
        if rec["before"]:
            of[TRIM_KEY] = json.dumps({"loops": rec["before"]})
        else:
            del of[TRIM_KEY]
        for key in (HISTORY_KEY, TOOL_KEY):
            if key in of:
                del of[key]
        rebuild_display(of)
        for o in pieces:
            hide_object(o)
        self.surfs = [of.name]
        for c in rec["curves"]:
            if c["kind"] == "COS":
                self._add_cos(bpy.data.objects[c["obj"]], of)
                continue
            c = {"label": c["src"], **c, "per": {}}
            (self._project_one(context, c, of) if c["kind"] == "PROJ" else self._intersect_one(c, of))
            self.curves.append(c)
        self.selectors = [[of.name, tuple(uv), t] for uv, t in rec["selectors"]]
        self.undo = None
        self._dirty()
        return True

    def close(self, context):
        """The opened trim not done again: everything as it was."""
        was, self.opened = self.opened, None
        if was is None:
            return
        from . import hide_object, rebuild_display
        for n in was["used"]:
            if n in bpy.data.objects:
                bpy.data.objects[n][USED_KEY] = True
        for name, keys in was["keys"].items():
            o = object_named(name)
            if o is None:
                continue
            for k, v in keys.items():
                if v is not None:
                    o[k] = v
                elif k in o:
                    del o[k]
            if name in was["hidden"]:
                hide_object(o, was["hidden"][name])
            rebuild_display(o)

    def opt(self, context, key):
        """An option of the running tool (Trim Convert has its own set, as in Alias)."""
        return getattr(settings(context), ("cv_" if self.mode == "CONVERT" else "") + key)

    # ----------------------------------------------------------------- picks
    def add_surface(self, context, ob):
        st = settings(context)
        if ob.name in self.surfs:
            return False
        cos = free_cos(ob)
        if self.mode == "CONVERT" and not self.opt(context, "three_d") and not cos:
            from .importing import TRIM_KEY
            if TRIM_KEY in ob:                   # Alias: a trimmed surface converts at once
                self.convert_whole(context, ob)
                return True
            self.message = f"{ob.name} is not trimmed and has no curves on surface"
            return False
        if not self.opt(context, "three_d") and not cos:
            self.message = f"{ob.name} has no curves on surface (turn on 3D Trimming to trim with free curves)"
            return False
        if self.undo is not None and self.done and not self.surfs:
            self.undo = None                     # a new trim starts: the last one can no longer be reverted
        self.surfs.append(ob.name)
        for c in cos:
            self._add_cos(c, ob)
        if self.opt(context, "three_d"):         # curves picked before: project them onto the new surface too
            for c in self.curves:
                if c["kind"] == "PROJ":
                    self._project_one(context, c, ob)
                elif c["kind"] == "ISECT":
                    self._intersect_one(c, ob)
        if st.show_last_selectors:
            for uv, t in self.last_selectors.get(ob.name, []):
                self.selectors.append([ob.name, uv, t])
        self._dirty()
        return True

    def remove_surface(self, name):
        if name in self.surfs:
            self.surfs.remove(name)
        self.selectors = [s for s in self.selectors if s[0] != name]
        for c in self.curves:
            c["per"].pop(name, None)
        self.curves = [c for c in self.curves if c["per"] or c["kind"] != "COS"]
        self._dirty()

    def _add_cos(self, c, ob):
        from .surfedit import cos_uv
        if any(x["obj"] == c.name and ob.name in x["per"] for x in self.curves):
            return
        uv = [tuple(p) for p in cos_uv(c, ob)]
        if len(uv) >= 2:
            self.curves.append({"label": c.name, "obj": c.name, "kind": "COS", "src": None, "dir": None,
                                "per": {ob.name: [uv]}})

    def has_curve(self, obj_name):
        return any(c["obj"] == obj_name for c in self.curves)

    def add_curve(self, context, cob, rv3d=None):
        """A free curve picked as trim geometry: projected onto every picked surface (3D Trimming)."""
        if self.has_curve(cob.name):
            return False
        c = {"label": cob.name, "obj": cob.name, "kind": "PROJ", "src": cob.name,
             "dir": self._view(context, rv3d) if self.opt(context, "vector") == "VIEW" else None, "per": {}}
        for name in self.surfs:
            ob = object_named(name)
            if ob is not None:
                self._project_one(context, c, ob)
        if not c["per"]:
            self.message = f"{cob.name} does not project onto the picked surfaces"
            return False
        self.curves.append(c)
        self._dirty()
        return True

    def _view(self, context, rv3d=None):
        """The direction of the option View: the view's, or the vector Retain Vector left (alias_check/trim_vectors_2027.json)."""
        return self.retained or _view_dir(context, rv3d)

    def _direction(self, context, c):
        vec = self.opt(context, "vector")
        if vec == "VIEW":
            return tuple(c["dir"]) if c.get("dir") else self._view(context)
        if vec == "NORMAL":
            return None
        if vec == "PICKED":
            vo = self.opt(context, "picked_vector_object")
            if vo is not None and vo.name in bpy.data.objects:
                v = np.array(vo.matrix_world.col[2][:3], dtype=np.float64)
            else:
                v = np.array(self.opt(context, "picked_vector"), dtype=np.float64)
            n = float(np.linalg.norm(v))
            return tuple(v / n) if n > 1e-12 else (0.0, 0.0, 1.0)
        return {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[vec]

    def _project_one(self, context, c, ob):
        from .curveedit import world
        from .surfedit import sworld
        src = object_named(c["src"])
        if src is None:
            return
        lim = None
        if self.opt(context, "limit_projection"):
            lim = (self.opt(context, "positive_distance"), self.opt(context, "negative_distance"))
        pieces = project_pieces(world(src), sworld(ob), self._direction(context, c), limit=lim)
        if pieces:
            c["per"][ob.name] = pieces
        else:
            c["per"].pop(ob.name, None)

    def add_intersect(self, context, other):
        """Intersect: the curves where `other` crosses the picked surfaces."""
        if other.name in self.surfs or any(c["src"] == other.name and c["kind"] == "ISECT" for c in self.curves):
            return False
        c = {"label": other.name, "obj": None, "kind": "ISECT", "src": other.name, "dir": None, "per": {}}
        for name in self.surfs:
            ob = object_named(name)
            if ob is not None:
                self._intersect_one(c, ob)
        if not c["per"]:
            self.message = f"{other.name} does not cross the picked surfaces"
            return False
        self.curves.append(c)
        self._dirty()
        return True

    def _intersect_one(self, c, ob):
        from .surfedit import intersection_lines, sworld
        other = object_named(c["src"])
        if other is None:
            return
        pieces = intersection_lines(sworld(ob), sworld(other))
        if pieces:
            c["per"][ob.name] = pieces
        else:
            c["per"].pop(ob.name, None)

    def remove_curve(self, index):
        if 0 <= index < len(self.curves):
            self.curves.pop(index)
            self._dirty()

    def settings_changed(self, context):
        """Vector or method changed: the projected curves follow (Alias: the curves on surface update)."""
        if self.opt(context, "vector") != "VIEW":
            self.retained = None
        for c in self.curves:
            if c["kind"] == "PROJ":
                if self.opt(context, "vector") == "VIEW" and not c.get("dir"):
                    c["dir"] = self._view(context)
                for name in self.surfs:
                    ob = object_named(name)
                    if ob is not None:
                        self._project_one(context, c, ob)
        self.curves = [c for c in self.curves if c["per"]]
        self._dirty()

    def refresh_view(self, context, rv3d=None):
        self.retained = None
        for c in self.curves:
            if c["kind"] == "PROJ":
                c["dir"] = _view_dir(context, rv3d)
        self.settings_changed(context)

    def add_selector(self, name, uv, kind):
        if name in self.surfs:
            self.selectors.append([name, (float(uv[0]), float(uv[1])), kind])
            self._geo.pop("sel", None)
            self._geo.pop("lines", None)

    def remove_selector(self, i):
        if 0 <= i < len(self.selectors):
            self.selectors.pop(i)
            self._geo.pop("sel", None)
            self._geo.pop("lines", None)

    def restart(self):
        self.close(bpy.context)
        self.surfs, self.curves, self.selectors = [], [], []
        self.undo = None
        self.last_convert = None
        self.message = ""
        self._dirty()

    def _dirty(self):
        self._regions = {}
        self._geo = {}
        self._gaps = {}

    # ----------------------------------------------------------------- regions
    def regions(self, context, name):
        from .surfedit import current_loops, domain, sworld
        if name not in self._regions:
            ob = object_named(name)
            curves = [p for c in self.curves for p in c["per"].get(name, [])]
            ext = 0.5 if self.opt(context, "extend") else 0.01
            self._regions[name] = tr.Regions(current_loops(ob), curves, domain(sworld(ob)), ext)
        return self._regions[name]

    def open_places(self, context, name):
        """Where the trimming curves leave gaps, so that they do not divide the surface (trimgaps.py): (places, the curves' names, words)."""
        from . import trimgaps
        from .surfedit import current_loops, domain, sworld
        if name in self._gaps:
            return self._gaps[name]
        ob, out = object_named(name), ([], [], "")
        pieces = [(c["obj"], p) for c in self.curves for p in c["per"].get(name, [])]
        if ob is not None and 0 < len(pieces) <= 60:                    # (more: hundreds of holes, nobody's outline)
            S, loops = sworld(ob), current_loops(ob)
            if len(self.regions(context, name).faces()) <= len(tr.Regions(loops, [], domain(S)).faces()):
                try:
                    found = trimgaps.open_places(loops, [p for _n, p in pieces], domain(S), lambda uv: _sc().surface_eval(S, [tuple(map(float, q)) for q in uv])[0],
                                                 0.5 if self.opt(context, "extend") else 0.01)
                except (ValueError, IndexError, KeyError):              # (a message more or less must not stop a trim)
                    found = []
                names = [n for n, _p in pieces]
                out = (found, names, trimgaps.words(found, names, name, _mm_per(context)))
        self._gaps[name] = out
        return out

    # ----------------------------------------------------------------- the trim
    def apply(self, context, mode=None):
        """Keep / Discard / Divide (mode None: each selector its own type, Mouse Defines Action).
        Returns (surfaces trimmed, new surfaces)."""
        from . import hide_object, rebuild_display
        from .importing import TRIM_KEY
        from .surfedit import STAGES_KEY, new_surface, push_stage, sworld, trim_followers
        from . import trimorder
        st = settings(context)
        if mode is not None:
            st.trim_type = mode
        snap = {"trims": {}, "new": [], "used": [],
                "state": (list(self.surfs), [dict(c, per=dict(c["per"])) for c in self.curves],
                          [list(s) for s in self.selectors])}
        trimmed, made = 0, []
        for name in self.surfs:
            ob = object_named(name)
            sels = [(s[1], mode or s[2]) for s in self.selectors if s[0] == name]
            if ob is None or not sels:
                continue
            R = self.regions(context, name)
            by = {t: [] for t in TYPES}
            taken = set()
            for uv, t in sels:
                f = R.face_at(uv)
                if f is not None and f not in taken:
                    by[t].append(f)
                    taken.add(f)
            if not taken:
                continue
            allf = R.faces()
            if by["KEEP"]:
                rest = by["KEEP"]
            else:
                rest = [f for f in allf if f not in by["DISCARD"] and f not in by["DIVIDE"]]
            keep = R.boundary(rest) if rest else []
            news = [R.boundary([f]) for f in by["DIVIDE"]]
            if not keep and news:
                keep = news.pop(0)
            if not keep:
                self.message = f"{name}: nothing would be left (not trimmed)"
                continue
            before = ob.get(TRIM_KEY)
            snap["trims"][name] = (before, ob.get(STAGES_KEY))
            ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in keep]})
            push_stage(ob, before or "")
            rebuild_display(ob)
            S = sworld(ob)
            again = self.opened if self.opened and self.opened["ob"] == name else None
            left = [n for n in again["pieces"] if n in bpy.data.objects] if again else []
            pieces = []
            for loops in news:
                if left and st.divide_history:   # opened by Query Edit: into the pieces there are
                    o = bpy.data.objects[left.pop(0)]
                    o[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in loops]})
                    hide_object(o, again["hidden"].get(o.name, False))
                    rebuild_display(o)
                    trim_followers(o.name)
                    pieces.append(o.name)
                    continue
                k = 1
                while object_named(f"{name}#{k}_trimdivide") is not None:
                    k += 1
                new = new_surface(context, f"{name}#{k}_trimdivide", S, like=ob,
                                  loops=[[list(map(float, p)) for p in lp] for lp in loops])
                if st.divide_history:            # Alias' Trim Divide History: the piece follows the original
                    from .surftools import BUILD_KEY
                    new[BUILD_KEY] = json.dumps({"tool": "COPYSURF", "curves": [], "surfaces": [name]})
                snap["new"].append(new.name)
                made.append(new.name)
                pieces.append(new.name)
            self.pending_delete += left          # fewer pieces now (hidden; they go when the tool ends, Revert brings them back)
            if again:
                snap["opened"], self.opened = again, None
            stage_cos = []
            for c in self.curves:
                if c["kind"] == "COS" and name in c["per"]:
                    cob = object_named(c["obj"])
                    if cob is not None and not cob.get(USED_KEY):
                        cob[USED_KEY] = True
                        snap["used"].append(cob.name)
                        stage_cos.append(cob.name)
            sc_list = json.loads(ob.get(STAGE_COS_KEY, "[]"))
            snap["trims"][name] = snap["trims"][name] + (ob.get(STAGE_COS_KEY),)
            ob[STAGE_COS_KEY] = json.dumps((sc_list + [stage_cos])[-32:])
            self.last_selectors[name] = [(s[1], s[2]) for s in self.selectors if s[0] == name]
            snap.setdefault("hist", {})[name] = ob.get(HISTORY_KEY)
            follows = self.mode == "TRIM" and st.three_d and st.create_history and not by["DIVIDE"]
            rec = {"proj": [[c["src"], self._direction(context, c)] for c in self.curves
                            if c["kind"] == "PROJ" and name in c["per"]],
                   "limit": ([st.positive_distance, st.negative_distance] if st.limit_projection else None),
                   "isect": [c["src"] for c in self.curves if c["kind"] == "ISECT" and name in c["per"]],
                   "cos": [c["obj"] for c in self.curves if c["kind"] == "COS" and name in c["per"]],
                   "selectors": [[list(uv), t] for uv, t in sels],
                   "extend": 0.5 if self.opt(context, "extend") else 0.01, **({"own": True} if self.own else {})}
            was = again["keys"][name].get(HISTORY_KEY) if again else ob.get(HISTORY_KEY)
            key = trimorder.recorded(ob, json.loads(before)["loops"] if before else None, trimorder.but_last(was) if again else was, rec, follows,
                                     [p for c in self.curves for p in c["per"].get(name, [])], pieces if st.divide_history else ())
            if key:
                ob[HISTORY_KEY] = key
            elif HISTORY_KEY in ob:
                del ob[HISTORY_KEY]
            snap.setdefault("tool", {})[name] = ob.get(TOOL_KEY)
            if self.mode == "TRIM" and (pieces and st.divide_history or follows):      # Query Edit opens it again
                self._write(context, ob, before, sels, pieces)
            elif TOOL_KEY in ob:
                del ob[TOOL_KEY]
            trim_followers(name)
            trimmed += 1
        if trimmed:
            self.undo = snap
            self.done += 1
            self.surfs, self.curves, self.selectors = [], [], []
            self._dirty()
            try:
                from .importing import invalidate_contacts
                invalidate_contacts()
            except ImportError:
                pass
        return trimmed, made

    def _write(self, context, ob, before, sels, pieces):
        """Write down on the surface what its trim used (record_of, open). Lengths in metres."""
        from .units import to_metres
        st = settings(context)
        opts = {n: list(getattr(st, n)) if n == "picked_vector" else getattr(st, n) for n in OPTIONS}
        for n in ("positive_distance", "negative_distance"):
            opts[n] = to_metres(opts[n], context.scene)
        ob[TOOL_KEY] = json.dumps({
            "before": json.loads(before)["loops"] if before else None, "trim": _stamp(ob),
            "pieces": {n: _stamp(bpy.data.objects[n]) for n in pieces}, "options": opts,
            "vector_object": st.picked_vector_object.name if st.picked_vector_object else "",
            "curves": [{q: c[q] for q in ("kind", "obj", "src", "dir")} for c in self.curves if ob.name in c["per"]],
            "selectors": [[list(uv), t] for uv, t in sels]})

    # ----------------------------------------------------------------- Trim Convert
    def _convert_values(self, context):
        st = settings(context)
        return st.cv_udeg, st.cv_vdeg, st.cv_uspans, st.cv_vspans

    def _convert_loops(self, context, ob, loops_list, values=None):
        """Convert each loop (an outer trim loop in uv) of surface ob: new surfaces, or a message.
        values None: the original's structure (Alias, on the pick); else (du, dv, su, sv)."""
        from . import surface_tuple
        from .surfedit import new_surface, sworld, trim_convert_surface
        from .surftools import _transposed
        st = settings(context)
        S = sworld(ob)
        made, devs = [], []
        for loop in loops_list:
            if values is None:
                r = trim_convert_surface(S, [tuple(p[:2]) for p in loop])
            else:
                r = trim_convert_surface(S, [tuple(p[:2]) for p in loop], *values, keep_structure=False)
            if r is None:
                for nm in made:
                    _delete_surface(nm)
                return [], NOT_FOUR
            new, dev = r
            if st.cv_switch_uv:
                new = _transposed(new)
            o = new_surface(context, ob.name + " converted", new, ob)
            made.append(o.name)
            devs.append(dev)
            convert_locators(context, ob, loop, o)
        if made:                                 # the window shows the result (Alias)
            R0 = surface_tuple(bpy.data.objects[made[0]], world=True)
            from .surfedit import _spans
            _CV_FILLING["on"] = True
            try:
                st.cv_udeg, st.cv_vdeg = R0[0], R0[1]
                st.cv_uspans, st.cv_vspans = _spans(R0[2], R0[0]), _spans(R0[3], R0[1])
            finally:
                _CV_FILLING["on"] = False
        return made, (f"largest deviation {max(devs):.3g}" if devs else "")

    def convert_whole(self, context, ob):
        """Trim Convert on a picked trimmed surface: each of its four-sided regions, at once."""
        from .importing import trim_regions
        from .surfedit import current_loops
        loops = current_loops(ob)
        regions = trim_regions(loops) if len(loops) > 1 else [(loops[0], [])]
        outers = [outer for outer, holes in regions if not holes]
        made, good, msgs = [], [], []
        for outer in outers:                     # each region on its own; the ones that are not four-sided are reported
            m, msg = self._convert_loops(context, ob, [outer])
            if m:
                made += m
                good.append(outer)
            msgs.append(msg)
        bad = len(regions) - len(good)
        msg = NOT_FOUR if not made else ", ".join(x for x in msgs if x and x != NOT_FOUR)
        if made and bad:
            msg += f"; {bad} region(s) without 4 edges not converted"
        self._after_convert(context, ob, good, made, msg)

    def apply_convert(self, context, mode):
        """Convert (the selected regions together) or Divide (each selected region on its own)."""
        st = settings(context)
        st.cv_type = mode
        done = False
        for name in list(self.surfs):
            ob = object_named(name)
            sels = [s[1] for s in self.selectors if s[0] == name]
            if ob is None or not sels:
                continue
            R = self.regions(context, name)
            faces = []
            for uv in sels:
                f = R.face_at(uv)
                if f is not None and f not in faces:
                    faces.append(f)
            if not faces:
                continue
            groups = [faces] if mode == "CONVERT" else [[f] for f in faces]
            outers = []
            for g in groups:
                lps = R.boundary(g)
                if len(lps) != 1:                # holes or separate pieces: not four-sided
                    outers = None
                    break
                outers.append(lps[0])
            if outers is None:
                made, msg = [], NOT_FOUR
            else:
                made, msg = self._convert_loops(context, ob, outers)
            self._after_convert(context, ob, outers or [], made, msg)
            done = done or bool(made)
        return done

    def _after_convert(self, context, ob, outers, made, msg):
        from . import hide_object
        st = settings(context)
        if not made:
            self.message = msg or "Trim failed."
            return
        snap = {"made": made, "hidden": [], "state": (list(self.surfs), [dict(c, per=dict(c["per"])) for c in self.curves],
                                                      [list(s) for s in self.selectors])}
        if not st.cv_keep_originals:             # deleted when the tool ends (Revert can still bring it back)
            hide_object(ob)
            snap["hidden"].append(ob.name)
            self.pending_delete.append(ob.name)
        self.undo = snap
        self.last_convert = {"orig": ob.name, "loops": [[list(map(float, p)) for p in lp] for lp in outers],
                             "made": list(made)}
        self.done += 1
        self.surfs, self.curves, self.selectors = [], [], []
        self.message = msg
        self._dirty()
        _select_only(context, [bpy.data.objects[n] for n in made])
        _show_cvs(made)

    def update_convert(self, context):
        """Update (Trim Convert Settings): the last conversion again with the window's values."""
        lc = self.last_convert
        if lc is None:
            return False
        ob = object_named(lc["orig"])
        if ob is None:
            return False
        for nm in lc["made"]:
            _delete_surface(nm)
        made, msg = self._convert_loops(context, ob, lc["loops"], self._convert_values(context))
        lc["made"] = list(made)
        if self.undo is not None:
            self.undo["made"] = list(made)
        self.message = msg
        _select_only(context, [bpy.data.objects[n] for n in made])
        _show_cvs(made)
        return bool(made)

    def revert(self, context):
        from . import display_child, hide_object, rebuild_display
        from .importing import TRIM_KEY
        from .surfedit import STAGES_KEY, trim_followers
        snap = self.undo
        if snap is None:
            return False
        if self.mode == "CONVERT":
            for nm in snap["made"]:
                _delete_surface(nm)
            for nm in snap["hidden"]:
                o = object_named(nm)
                if o is not None:
                    hide_object(o, False)
                if nm in self.pending_delete:
                    self.pending_delete.remove(nm)
            self.surfs, self.curves, self.selectors = snap["state"]
            self.undo = None
            self.last_convert = None
            self.done = max(0, self.done - 1)
            self._dirty()
            return True
        if snap.get("opened"):                   # a trim that Query Edit opened: the one there was, opened again
            for name in snap["new"]:
                _delete_surface(name)
            for name in snap["used"]:
                if name in bpy.data.objects and USED_KEY in bpy.data.objects[name]:
                    del bpy.data.objects[name][USED_KEY]
            self.opened = snap["opened"]
            self.pending_delete = [n for n in self.pending_delete if n not in self.opened["pieces"]]
            ob = bpy.data.objects[self.opened["ob"]]
            self.close(context)
            self.surfs, self.curves, self.selectors, self.undo = [], [], [], None
            self.done = max(0, self.done - 1)
            return self.open(context, ob)
        for name in snap["new"]:
            o = object_named(name)
            if o is not None:
                me = o.data
                for d in list(o.children):
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
                if me is not None and me.users == 0:
                    bpy.data.meshes.remove(me)
        for name, rec in snap["trims"].items():
            before, stages = rec[0], rec[1]
            ob = object_named(name)
            if ob is None:
                continue
            if len(rec) > 2:
                if rec[2] is None:
                    if STAGE_COS_KEY in ob:
                        del ob[STAGE_COS_KEY]
                else:
                    ob[STAGE_COS_KEY] = rec[2]
            if before is None:
                if TRIM_KEY in ob:
                    del ob[TRIM_KEY]
                d = display_child(ob)
                if d is not None:
                    bpy.data.objects.remove(d)
            else:
                ob[TRIM_KEY] = before
            if stages is None:
                if STAGES_KEY in ob:
                    del ob[STAGES_KEY]
            else:
                ob[STAGES_KEY] = stages
            rebuild_display(ob)
            trim_followers(name)
        for name in snap["used"]:
            o = object_named(name)
            if o is not None and USED_KEY in o:
                del o[USED_KEY]
        for name, hv in snap.get("hist", {}).items():
            o = object_named(name)
            if o is None:
                continue
            if hv is None:
                if HISTORY_KEY in o:
                    del o[HISTORY_KEY]
            else:
                o[HISTORY_KEY] = hv
            if snap["tool"].get(name) is not None:
                o[TOOL_KEY] = snap["tool"][name]
            elif TOOL_KEY in o:
                del o[TOOL_KEY]
        self.surfs, self.curves, self.selectors = snap["state"]
        self.undo = None
        self.done = max(0, self.done - 1)
        self._dirty()
        return True

    # ----------------------------------------------------------------- drawing data
    def geo(self, context):
        """3D drawing data: picked surfaces' boundaries, trim curves, markers (cached)."""
        from .surfedit import current_loops, sworld
        if "lines" in self._geo:
            return self._geo
        sc = _sc()
        bounds, curves, ok, bad = [], [], [], []
        st = settings(context)
        for name in self.surfs:
            ob = object_named(name)
            if ob is None:
                continue
            S = sworld(ob)
            for lp in current_loops(ob):
                P = sc.surface_eval(S, [tuple(p[:2]) for p in lp] + [tuple(lp[0][:2])])[0]
                bounds += [seg for a, b in zip(P, P[1:]) for seg in (a, b)]
            for c in self.curves:
                for piece in c["per"].get(name, []):
                    P = sc.surface_eval(S, [tuple(p) for p in piece])[0]
                    curves += [seg for a, b in zip(P, P[1:]) for seg in (a, b)]
            if st.show_intersections and any(name in c["per"] for c in self.curves):
                try:
                    R = self.regions(context, name)
                    for kind, uv in R.markers():
                        (ok if kind == "ok" else bad).append(tuple(sc.surface_eval(S, [uv])[0][0]))
                except (ValueError, KeyError, IndexError):
                    pass
        gaps = []                                # (once a region is picked: before that the outline is not complete)
        if self.mode == "TRIM":
            for name in dict.fromkeys(q[0] for q in self.selectors):
                gaps += [tuple(map(float, x[1])) for x in self.open_places(context, name)[0]]
        self._geo.update({"lines": bounds, "curves": curves, "ok": ok, "bad": bad, "gaps": gaps,
                          "preview": self._preview(context) if st.show_preview and self.mode == "TRIM" else []})
        return self._geo

    def _preview(self, context):
        """Triangles (3D) of what the trim with the current selectors leaves (Show Preview)."""
        from mathutils.geometry import tessellate_polygon
        from .surfedit import sworld
        st = settings(context)
        sc = _sc()
        tris = []
        for name in self.surfs:
            sels = [s for s in self.selectors if s[0] == name]
            ob = object_named(name)
            if ob is None or not sels:
                continue
            R = self.regions(context, name)
            mode = st.trim_type
            picked = []
            for _n, uv, t in sels:
                f = R.face_at(uv)
                if f is not None and f not in picked:
                    picked.append(f)
            if not picked:
                continue
            rest = picked if mode in ("KEEP", "DIVIDE") else [f for f in R.faces() if f not in picked]
            if not rest:
                continue
            groups = []                          # each region: its outer loop and its holes
            for lp in R.boundary(rest):
                if tr.signed_area(lp) > 0 or not groups:
                    groups.append([lp])
                else:
                    groups[-1].append(lp)
            S = sworld(ob)
            for loops in groups:
                flat = [p for lp in loops for p in lp]
                try:
                    idx = tessellate_polygon([[Vector((p[0], p[1], 0.0)) for p in lp] for lp in loops])
                except (ValueError, TypeError):
                    continue
                P = sc.surface_eval(S, [tuple(p) for p in flat])[0]
                for a, b, c in idx:
                    tris += [P[a], P[b], P[c]]
        return tris

    def selector_frames(self):
        """Per selector: (3D point, 3D point a little along u, along v), cached."""
        from .surfedit import sworld
        if "sel" in self._geo:
            return self._geo["sel"]
        sc = _sc()
        out = []
        for name, (u, v), t in self.selectors:
            ob = object_named(name)
            if ob is None:
                out.append(None)
                continue
            S = sworld(ob)
            (u0, u1), (v0, v1) = (S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])
            hu, hv = 1e-3 * (u1 - u0), 1e-3 * (v1 - v0)
            uu = u + hu if u + hu <= u1 else u - hu
            vv = v + hv if v + hv <= v1 else v - hv
            P = sc.surface_eval(S, [(u, v), (uu, v), (u, vv)])[0]
            out.append((Vector(P[0]), Vector(P[1]) if uu > u else 2 * Vector(P[0]) - Vector(P[1]),
                        Vector(P[2]) if vv > v else 2 * Vector(P[0]) - Vector(P[2])))
        self._geo["sel"] = out
        return out


# --------------------------------------------------------------------------- canvas buttons

def _ui_scale(context):
    return context.preferences.system.ui_scale or 1.0     # 0 in a background Blender (no window)


def button_rects(context, region, area, session):
    """[(label, action, x, y, w, h, enabled, highlighted)] at the bottom right of the view."""
    s = _ui_scale(context)
    w, h, gap = int(64 * s), int(24 * s), int(6 * s)
    from .prompts import sidebar_width
    right = region.width - int(12 * s) - sidebar_width(area, region)
    y = int(14 * s)
    st = settings(context)
    if not session.surfs and session.undo is not None:
        items = [("Revert", "REVERT", True, True)]
    elif session.mode == "CONVERT":
        has = bool(session.selectors)
        items = [("Restart", "RESTART", True, False)] + [
            (t.title(), t, has, st.cv_type == t) for t in ("CONVERT", "DIVIDE")]
    else:
        has = bool(session.selectors)
        items = [("Restart", "RESTART", True, False)] + [
            (t.title(), t, has, st.trim_type == t) for t in TYPES]
    out = []
    x = right - len(items) * (w + gap) + gap
    for label, act, en, hi in items:
        out.append((label, act, x, y, w, h, en, hi))
        x += w + gap
    return out


# --------------------------------------------------------------------------- drawing

def _draw_view():
    op = ACTIVE["op"]
    if op is None:
        return
    context = bpy.context
    try:
        g = op.session.geo(context)
    except ReferenceError:
        return
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    if g.get("preview"):
        us = gpu.shader.from_builtin('UNIFORM_COLOR')
        b = batch_for_shader(us, 'TRIS', {"pos": g["preview"]})
        us.uniform_float("color", (1.0, 0.9, 0.1, 0.35))
        b.draw(us)
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    vp = gpu.state.viewport_get()[2:]
    for coords, color, width in ((g["lines"], (0.95, 0.2, 0.9, 1.0), 2.0), (g["curves"], (1.0, 1.0, 1.0, 1.0), 3.0)):
        if coords:
            b = batch_for_shader(sh, 'LINES', {"pos": coords})
            sh.uniform_float("viewportSize", vp)
            sh.uniform_float("lineWidth", width)
            sh.uniform_float("color", color)
            b.draw(sh)
    ps = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.point_size_set(9.0)
    for pts, color in ((g["ok"], (0.2, 0.95, 0.2, 1.0)), (g["bad"], (1.0, 0.9, 0.1, 1.0))):
        if pts:
            b = batch_for_shader(ps, 'POINTS', {"pos": pts})
            ps.uniform_float("color", color)
            b.draw(ps)
    if g.get("gaps"):                            # where the trimming curves leave a gap
        gpu.state.point_size_set(15.0)
        b = batch_for_shader(ps, 'POINTS', {"pos": g["gaps"]})
        ps.uniform_float("color", (1.0, 0.15, 0.1, 1.0))
        b.draw(ps)
    gpu.state.point_size_set(1.0)
    gpu.state.blend_set('NONE')


def _draw_pixel():
    op = ACTIVE["op"]
    if op is None:
        return
    context = bpy.context
    region, rv3d = context.region, context.region_data
    if region is None or rv3d is None or context.area != op.area:
        return
    s = op.session
    st = settings(context)
    scale = _ui_scale(context)
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    L = st.selector_length * scale
    try:
        frames = s.selector_frames()
    except ReferenceError:
        return
    lines, dots = {}, []
    for sel, fr in zip(s.selectors, frames):
        if fr is None:
            continue
        p = view3d_utils.location_3d_to_region_2d(region, rv3d, fr[0])
        if p is None:
            continue
        if s.mode == "CONVERT":
            kind = "CV_" + st.cv_type
        else:
            kind = sel[2] if st.mouse_defines_action else st.trim_type
        for q3 in (fr[1], fr[2]):
            q = view3d_utils.location_3d_to_region_2d(region, rv3d, q3)
            if q is None:
                continue
            d = q - p
            if d.length < 1e-6:
                continue
            d = d.normalized() * L
            lines.setdefault(kind, []).extend([(p.x - d.x, p.y - d.y), (p.x + d.x, p.y + d.y)])
        dots.append((p.x, p.y))
    gpu.state.line_width_set(max(2.0, 3.0 * scale))
    for kind, coords in lines.items():
        b = batch_for_shader(sh, 'LINES', {"pos": coords})
        sh.uniform_float("color", CV_COLOR[kind[3:]] if kind.startswith("CV_") else TYPE_COLOR[kind])
        b.draw(sh)
    gpu.state.line_width_set(1.0)
    if dots:
        gpu.state.point_size_set(10.0 * scale)
        b = batch_for_shader(sh, 'POINTS', {"pos": dots})
        sh.uniform_float("color", (0.95, 0.05, 0.05, 1.0))
        b.draw(sh)
        gpu.state.point_size_set(1.0)
    if op.box is not None:
        (x0, y0), (x1, y1) = op.box
        b = batch_for_shader(sh, 'LINES', {"pos": [(x0, y0), (x1, y0), (x1, y0), (x1, y1), (x1, y1), (x0, y1),
                                                    (x0, y1), (x0, y0)]})
        sh.uniform_float("color", (1.0, 1.0, 1.0, 0.8))
        b.draw(sh)
    # in-canvas buttons
    font = 0
    blf.size(font, 11 * scale)
    for label, act, x, y, w, h, en, hi in button_rects(context, region, op.area, s):
        col = (0.26, 0.6, 0.86, 1.0) if hi and en else ((0.88, 0.88, 0.88, 1.0) if en else (0.62, 0.62, 0.62, 1.0))
        b = batch_for_shader(sh, 'TRIS', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)]})
        sh.uniform_float("color", col)
        b.draw(sh)
        tw, th = blf.dimensions(font, label)
        blf.position(font, x + (w - tw) / 2, y + (h - th) / 2 + 1, 0)
        blf.color(font, *((1, 1, 1, 1) if hi and en else ((0.1, 0.1, 0.1, 1) if en else (0.4, 0.4, 0.4, 1))))
        blf.draw(font, label)
    gpu.state.blend_set('NONE')


_handles = []


def _overlay(on):
    global _handles
    if on and not _handles:
        _handles = [bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW'),
                    bpy.types.SpaceView3D.draw_handler_add(_draw_pixel, (), 'WINDOW', 'POST_PIXEL')]
    elif not on and _handles:
        bpy.types.SpaceView3D.draw_handler_remove(_handles[0], 'WINDOW')
        bpy.types.SpaceView3D.draw_handler_remove(_handles[1], 'WINDOW')
        _handles = []


# --------------------------------------------------------------------------- the tool

NAV = {'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'WHEELINMOUSE', 'WHEELOUTMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM',
       'NUMPAD_0', 'NUMPAD_1', 'NUMPAD_2', 'NUMPAD_3', 'NUMPAD_4', 'NUMPAD_5', 'NUMPAD_6', 'NUMPAD_7',
       'NUMPAD_8', 'NUMPAD_9', 'NUMPAD_PERIOD', 'NUMPAD_PLUS', 'NUMPAD_MINUS', 'HOME', 'NDOF_MOTION'}


class SURFCORE_OT_trim(bpy.types.Operator):
    """Trim Surface (Alias): pick surfaces, trim curves (3D Trimming: free curves or intersecting surfaces),
    click the regions, then Keep / Discard / Divide (Enter: the highlighted one); Revert undoes"""
    bl_idname = "surfcore.trim"
    bl_label = "Trim Surface"
    bl_options = {'REGISTER', 'UNDO'}
    mode: EnumProperty(items=[("TRIM", "Trim Surface", ""), ("CONVERT", "Trim Convert", "")], default="TRIM",
                       options={'HIDDEN', 'SKIP_SAVE'})
    sc_reopen: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # Query Edit: the surface whose trim is opened
    # From a script (EXEC_DEFAULT, trimscript.py); the tool in the view has its options in Trim Control
    surfaces: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                                       description="Scripts: the surface to trim, or a JSON list of names; empty: the first picked surface, cut by the "
                                                   "other picks")
    cutters: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                                      description="Scripts: name or JSON list of names of what trims: surfaces (intersected), curves (projected), curves "
                                                  "on surface; empty: the surface's own curves on surface")
    trim_type: EnumProperty(items=[(t, t.title(), "") for t in TYPES], default="KEEP", options={'HIDDEN', 'SKIP_SAVE'},
                            description="Scripts: what happens to the regions at the points")
    point: FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'},
                               description="Scripts: a point in space (scene units); the region closest to it is selected")
    points: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                                     description="Scripts: several points as JSON, [[x, y, z], ...]; each selects a region of the surface closest to it")
    create_history: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'},
                                 description="Scripts: the trim follows when a cutter or the surface changes (Keep and Discard)")
    extend: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'}, description="Scripts: lengthen curves that stop short of an edge or another curve")
    vector: EnumProperty(items=VECTORS, default="VIEW", options={'HIDDEN', 'SKIP_SAVE'},
                         description="Scripts: the direction curves are projected along; View without a view: Z")
    picked_vector: FloatVectorProperty(size=3, default=(0.0, 0.0, 1.0), options={'HIDDEN', 'SKIP_SAVE'},
                                       description="Scripts: the direction for Picked (Picked is taken when only this is given)")
    picked_vector_object: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'}, description="Scripts: a construction vector for Picked")
    limit_projection: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'}, description="Scripts: project only within the distances below")
    positive_distance: bpy.props.FloatProperty(default=0.0, min=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    negative_distance: bpy.props.FloatProperty(default=0.0, min=0.0, unit='LENGTH', options={'HIDDEN', 'SKIP_SAVE'})
    chain_select: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'}, description="Scripts: also the curves joined tangentially to the cutters")
    divide_history: BoolProperty(default=True, options={'HIDDEN', 'SKIP_SAVE'}, description="Scripts: divided pieces follow the original surface")

    def execute(self, context):
        """From a script: names and points in place of the picks (trimscript.py)."""
        from .trimscript import Refused, run
        try:
            if self.mode != "TRIM" or self.sc_reopen:
                raise Refused("a script calls surfcore.trim_convert for Trim Convert" if self.mode != "TRIM" else "Query Edit opens it in the view")
            names, made, notes = run(context, self)
        except Refused as e:
            self.report({'WARNING'}, f"Trim Surface: nothing trimmed: {e}")
            return {'CANCELLED'}
        self.report({'WARNING'} if notes else {'INFO'}, f"Trim Surface: {self.trim_type.title()}: {', '.join(names)}"
                    + (f", new: {', '.join(made)}" if made else "") + (f" ({'; '.join(notes)})" if notes else ""))
        _redraw(context)
        return {'FINISHED'}

    def invoke(self, context, event):
        if ACTIVE["op"] is not None:
            return {'CANCELLED'}
        if context.area is None or context.area.type != 'VIEW_3D':
            area = next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None)
            if area is None:
                return {'CANCELLED'}
        else:
            area = context.area
        self.area, self.pane = area, None
        self.session = TrimSession(self.mode)
        self.box = None
        self.press = None
        self.drag = None
        # Alias: the tool starts with nothing picked
        from . import remember_selection
        for o in context.selected_objects:
            o.select_set(False)
        remember_selection(context.view_layer)
        if self.sc_reopen and not self.session.open(context, object_named(self.sc_reopen)):
            self.report({'WARNING'}, f"Trim Surface: {self.sc_reopen}: {self.session.message or 'it was trimmed again since'}")
            return {'CANCELLED'}
        try:
            area.spaces.active.show_region_ui = True         # the Trim Control panel
        except AttributeError:
            pass
        ACTIVE["op"] = self
        from .prompts import running
        running(self, self._finish)             # another tool chosen: Trim ends as with Esc
        _overlay(True)
        self._status(context)
        context.window_manager.modal_handler_add(self)
        _redraw(context)
        return {'RUNNING_MODAL'}

    # ----------------------------------------------------------------- helpers
    def _status(self, context):
        from .prompts import set_status
        s, st = self.session, settings(context)
        if not s.surfs:
            key = "done" if s.undo is not None else "none"
        elif not s.opt(context, "three_d"):
            key = "2d"
        else:
            key = "intersect" if s.opt(context, "method") == "INTERSECT" else "project"
        conv = s.mode == "CONVERT"
        txt = ("Trim Convert:   " + CV_PROMPTS[key]) if conv else ("Trim Surface:   " + PROMPTS[key])
        if s.surfs and s.selectors:
            txt += f"   Enter: {(st.cv_type if conv else st.trim_type).title()}"
        txt += "   Esc: done"
        gaps = "" if conv else "; ".join(filter(None, (s.open_places(context, n)[2] for n in dict.fromkeys(q[0] for q in s.selectors))))
        if s.message:
            txt += "   (" + s.message + ")"
        elif gaps:                                  # first: the end of the line is cut off in a narrow window
            txt = f"Trim Surface:   {gaps}   |   " + txt.partition(":   ")[2]
        set_status(context, txt)

    def _finish(self, context):
        from .prompts import set_status
        self.session.close(context)                 # a trim opened by Query Edit and not done again
        for nm in self.session.pending_delete:      # Keep Originals off
            _delete_surface(nm)
        self.session.pending_delete = []
        ACTIVE["op"] = None
        _overlay(False)
        set_status(context, None)
        _redraw(context)
        return {'FINISHED'} if self.session.done else {'CANCELLED'}

    def _region(self, context, event):
        from .prompts import _viewport_at
        hit = _viewport_at(context, event)
        if hit is None or hit[1] != self.area:
            return None
        if self.press is None:                      # (Four Panes: the one under the mouse has its own view; a box stays in its pane)
            self.pane = hit[2]
        return self.pane

    def _rv3d(self):
        pane = getattr(self, "pane", None)          # the view last clicked or moved in
        return self.area.spaces.active.region_3d if pane is None else pane.data

    def _ray(self, region, mouse):
        rv3d = self._rv3d()
        o = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
        d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
        return o, d

    @objects_by_name()
    def _hit_surface(self, context, region, mouse, only=None):
        from . import display_child
        o, d = self._ray(region, mouse)
        dg = context.evaluated_depsgraph_get()
        best = None
        obs = [object_named(n) for n in only] if only is not None else _surface_objects(context)
        from .borders import border_hits, choose_border, has_border_modifier, ray_cast_display
        for ob in obs:
            disp = display_child(ob) if ob is not None else None
            if disp is None:
                continue
            if has_border_modifier(disp):           # drawn as its border: the faces are in its mesh data
                h = ray_cast_display(disp, o, d)
                ok, w = h is not None, (h[0] if h is not None else None)
            else:
                ev = disp.evaluated_get(dg)
                Mi = ev.matrix_world.inverted()
                ok, loc, _n, _i = ev.ray_cast(Mi @ o, Mi.to_3x3() @ d)
                w = ev.matrix_world @ loc if ok else None
            if ok:
                dist = (w - o).length
                if best is None or dist < best[0]:
                    best = (dist, ob, w)
        if only is None:
            # picking a surface: by its border too, also behind another surface (Alias)
            from .picking import HIDDEN_PICK_RADIUS_PX, PICK_RADIUS_PX, see_through
            names = {x.name for x in obs if x is not None}
            scale = _ui_scale(context)
            with context.temp_override(area=self.area, region=region):
                see = see_through(bpy.context)
            hits = border_hits(context, mouse, lambda x: x.name in names, PICK_RADIUS_PX * scale, region, self._rv3d())
            e = choose_border(hits, best[1] if best else None, best[2] if best else None, o, d, see,
                              HIDDEN_PICK_RADIUS_PX * scale)
            if e is not None and (best is None or e[1] != best[1]):
                best = (0.0, e[1], e[2])
        if best is None:
            return None
        from .surfedit import sworld
        u, v, _dd = _sc().surface_closest(sworld(best[1]), tuple(best[2]))
        return best[1], (u, v)

    def _near_curve(self, context, region, mouse, tol):
        """The free curve (Surfcore curve object) drawn within tol pixels of the mouse, or None."""
        from .curves import is_sc_curve
        from .curveedit import world
        rv3d = self._rv3d()
        cache = getattr(self, "_curve_cache", None)
        if cache is None:
            cache = self._curve_cache = {}
        best = None
        m = Vector(mouse)
        for o in context.view_layer.objects:
            if o is None or not is_sc_curve(o) or not o.visible_get():
                continue
            if o.name not in cache:
                try:
                    cache[o.name] = [Vector(p) for p in _sc().curve_polyline(world(o), 24)]
                except (ValueError, KeyError):
                    cache[o.name] = []
            pts = [view3d_utils.location_3d_to_region_2d(region, rv3d, p) for p in cache[o.name]]
            for a, b in zip(pts, pts[1:]):
                if a is None or b is None:
                    continue
                ab = b - a
                t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (m - a).dot(ab) / ab.length_squared))
                dist = (a + ab * t - m).length
                if dist <= tol and (best is None or dist < best[0]):
                    best = (dist, o)
        return None if best is None else best[1]

    def _near_trim_curve(self, context, region, mouse, tol):
        """Index of the trim curve drawn within tol pixels, or None."""
        from .surfedit import sworld
        rv3d = self._rv3d()
        m = Vector(mouse)
        sc = _sc()
        best = None
        for i, c in enumerate(self.session.curves):
            for name, pieces in c["per"].items():
                ob = object_named(name)
                if ob is None:
                    continue
                S = sworld(ob)
                for piece in pieces:
                    P = sc.surface_eval(S, [tuple(p) for p in piece[::max(1, len(piece) // 60)]] + [tuple(piece[-1])])[0]
                    pts = [view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in P]
                    for a, b in zip(pts, pts[1:]):
                        if a is None or b is None:
                            continue
                        ab = b - a
                        t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (m - a).dot(ab) / ab.length_squared))
                        dist = (a + ab * t - m).length
                        if dist <= tol and (best is None or dist < best[0]):
                            best = (dist, i)
        return None if best is None else best[1]

    def _near_selector(self, region, mouse, tol):
        rv3d = self._rv3d()
        m = Vector(mouse)
        best = None
        for i, fr in enumerate(self.session.selector_frames()):
            if fr is None:
                continue
            p = view3d_utils.location_3d_to_region_2d(region, rv3d, fr[0])
            if p is not None and (p - m).length <= tol and (best is None or (p - m).length < best[0]):
                best = ((p - m).length, i)
        return None if best is None else best[1]

    def _button_at(self, context, region, mouse):
        for label, act, x, y, w, h, en, hi in button_rects(context, region, self.area, self.session):
            if x <= mouse[0] <= x + w and y <= mouse[1] <= y + h:
                return act if en else "DISABLED"
        return None

    def _do(self, context, act):
        s = self.session
        if act == "RESTART":
            s.restart()
        elif act == "REVERT":
            s.revert(context)
        elif act in ("CONVERT", "DIVIDE") and s.mode == "CONVERT":
            ok = s.apply_convert(context, act)
            self.report({'INFO'} if ok else {'WARNING'}, "Trim Convert: " + (s.message or ("done" if ok else "Trim failed.")))
        elif act in TYPES:
            n, made = s.apply(context, act)
            s.message = "" if n else (s.message or "the selectors are not in any region")
            self.report({'INFO'} if n else {'WARNING'},
                        f"Trim Surface: {act.title()}: {n} surface(s)" + (f", new: {', '.join(made)}" if made else "")
                        if n else f"Trim Surface: {s.message}")
        elif act == "TYPED":
            n, made = s.apply(context, None)
            s.message = "" if n else (s.message or "the selectors are not in any region")

    # ----------------------------------------------------------------- events
    def modal(self, context, event):
        s = self.session
        st = settings(context)
        if ACTIVE["op"] is not self:            # ended elsewhere (another tool chosen: its _finish has run)
            return {'FINISHED'} if self.session.done else {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            return self._finish(context)
        region = self._region(context, event)
        mouse = None if region is None else (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            if s.selectors:
                if s.mode == "CONVERT":
                    self._do(context, st.cv_type)
                else:
                    self._do(context, "TYPED" if st.mouse_defines_action and event.type == 'SPACE' else st.trim_type)
                self._after(context)
            return {'RUNNING_MODAL'}
        if region is None:
            return {'PASS_THROUGH'}                 # sidebar (Trim Control), headers, other areas
        if event.type in NAV:
            return {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            if self.drag is not None:
                hit = self._hit_surface(context, region, mouse, only=[s.selectors[self.drag][0]])
                if hit is not None:
                    s.selectors[self.drag][1] = hit[1]
                    s._geo.pop("sel", None)
                    _redraw(context)
            elif self.press is not None:
                if (Vector(mouse) - Vector(self.press[0])).length > 5:
                    self.box = (self.press[0], mouse)
                    _redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'MIDDLEMOUSE' and event.value == 'PRESS':
            if st.mouse_defines_action and s.surfs:
                hit = self._hit_surface(context, region, mouse, only=s.surfs)
                if hit is not None:
                    s.add_selector(hit[0].name, hit[1], "DISCARD")
                    self._after(context)
                    return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if event.type == 'RIGHTMOUSE' and event.value == 'PRESS':
            if st.mouse_defines_action and s.surfs:
                hit = self._hit_surface(context, region, mouse, only=s.surfs)
                if hit is not None:
                    s.add_selector(hit[0].name, hit[1], "DIVIDE")
                    self._after(context)
                return {'RUNNING_MODAL'}
            return self._finish(context)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            s.message = ""
            act = self._button_at(context, region, mouse)
            if act is not None:
                if act != "DISABLED":
                    self._do(context, act)
                self._after(context)
                return {'RUNNING_MODAL'}
            scale = _ui_scale(context)
            si = self._near_selector(region, mouse, 9 * scale)
            if si is not None:
                if event.shift:
                    s.remove_selector(si)
                else:
                    self.drag = si
                self._after(context)
                return {'RUNNING_MODAL'}
            if event.ctrl:
                ci = self._near_trim_curve(context, region, mouse, 7 * scale)
                if ci is not None:
                    s.remove_curve(ci)
                    self._after(context)
                    return {'RUNNING_MODAL'}
            if s.surfs and s.opt(context, "three_d") and s.opt(context, "method") == "PROJECT":
                cob = self._near_curve(context, region, mouse, 6 * scale)
                if cob is not None and not s.has_curve(cob.name):
                    for c in ([cob] + chain_of(context, cob) if st.chain_select and s.mode == "TRIM" else [cob]):
                        if not s.has_curve(c.name):
                            s.add_curve(context, c, self._rv3d())
                    self._after(context)
                    return {'RUNNING_MODAL'}
            hit = self._hit_surface(context, region, mouse)
            if hit is not None:
                ob, uv = hit
                if ob.name in s.surfs:
                    if event.shift:
                        s.remove_surface(ob.name)
                    else:
                        s.add_selector(ob.name, uv, "KEEP" if st.mouse_defines_action or s.mode == "CONVERT"
                                       else st.trim_type)
                elif not s.surfs or event.shift:
                    s.add_surface(context, ob)
                elif s.opt(context, "three_d") and s.opt(context, "method") == "INTERSECT":
                    s.add_intersect(context, ob)
                else:
                    s.message = "Shift+click adds a surface"
                self._after(context)
                return {'RUNNING_MODAL'}
            self.press = (mouse, event.shift)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            if self.drag is not None:
                self.drag = None
                s._dirty()
            elif self.box is not None:
                self._box_select(context, region)
            self.box = None
            self.press = None
            self._after(context)
            return {'RUNNING_MODAL'}
        return {'RUNNING_MODAL'}

    def _box_select(self, context, region):
        """Box: a selector in every region (of the picked surfaces) whose middle lies in the box."""
        s, st = self.session, settings(context)
        (x0, y0), (x1, y1) = self.box
        lo, hi = (min(x0, x1), min(y0, y1)), (max(x0, x1), max(y0, y1))
        rv3d = self._rv3d()
        from .surfedit import sworld
        for name in s.surfs:
            ob = object_named(name)
            if ob is None:
                continue
            S = sworld(ob)
            R = s.regions(context, name)
            for f in R.faces():
                uv = R.middle_uv(f)
                p = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(_sc().surface_eval(S, [uv])[0][0]))
                if p is not None and lo[0] <= p.x <= hi[0] and lo[1] <= p.y <= hi[1]:
                    s.add_selector(name, uv, "KEEP" if st.mouse_defines_action else st.trim_type)

    def _after(self, context):
        self._status(context)
        _redraw(context)


# --------------------------------------------------------------------------- Trim Control panel

class SURFCORE_OT_trim_control(bpy.types.Operator):
    """Trim Control buttons: Restart (clear the picks) or Refresh Vector (project again along the view)"""
    bl_idname = "surfcore.trim_control"
    bl_label = "Trim Control"
    bl_options = {'INTERNAL'}
    action: EnumProperty(items=[("RESTART", "Restart", ""), ("REFRESH", "Refresh Vector", ""),
                                ("UPDATE", "Update", ""), ("RETAIN", "Retain Vector", "")])

    def execute(self, context):
        op = ACTIVE["op"]
        if op is None:
            return {'CANCELLED'}
        if self.action == "RESTART":
            op.session.restart()
        elif self.action == "UPDATE":
            op.session.update_convert(context)
        elif self.action == "RETAIN":
            retain_vector(context, op.session, op._rv3d())
        else:
            op.session.refresh_view(context, op._rv3d())
        op._status(context)
        _redraw(context)
        return {'FINISHED'}


def draw_control(layout, context):
    """Trim Control (Alias' option window), drawn at the top of the Surfacing sidebar while the tool runs.
    True when drawn."""
    if ACTIVE["op"] is None:
        return False
    st = settings(context)
    if ACTIVE["op"].session.mode == "CONVERT":
        return draw_convert_control(layout, context)
    L = layout.box()
    L.label(text="Trim Control", icon='SETTINGS')
    L.prop(st, "three_d")
    if st.three_d:
        L.row().prop(st, "method", expand=True)
        L.prop(st, "create_history")
    L.prop(st, "extend")
    if st.three_d:
        box = L.box()
        box.label(text="Vector Options")
        box.row().prop(st, "vector", expand=True)
        if st.vector == "PICKED":
            box.prop(st, "picked_vector_object")
            if st.picked_vector_object is None:
                box.prop(st, "picked_vector")
        if st.vector == "VIEW":
            if ACTIVE["op"].session.retained:
                box.label(text="Along the retained vector")
            box.operator("surfcore.trim_control", text="Refresh Vector").action = "REFRESH"
        if st.vector != "NORMAL":
            box.operator("surfcore.trim_control", text="Retain Vector").action = "RETAIN"
        if st.vector != "NORMAL":
            box.prop(st, "limit_projection")
            if st.limit_projection:
                box.prop(st, "positive_distance")
                box.prop(st, "negative_distance")
    box = L.box()
    box.label(text="Display Options")
    row = box.row()
    row.prop(st, "show_intersections")
    row.prop(st, "show_preview")
    box.prop(st, "selector_length")
    box = L.box()
    box.label(text="Control Options")
    box.prop(st, "chain_select")
    box.prop(st, "divide_history")
    box.prop(st, "show_last_selectors")
    box.prop(st, "mouse_defines_action")
    L.operator("surfcore.trim_control", text="Restart", icon='LOOP_BACK').action = "RESTART"
    return True


def draw_convert_control(layout, context):
    st = settings(context)
    L = layout.box()
    L.label(text="Trim Convert Settings", icon='SETTINGS')
    L.prop(st, "cv_three_d")
    if st.cv_three_d:
        L.row().prop(st, "cv_method", expand=True)
    L.prop(st, "cv_extend")
    if st.cv_three_d:
        box = L.box()
        box.label(text="Vector Options")
        box.row().prop(st, "cv_vector", expand=True)
        if st.cv_vector == "PICKED":
            box.prop(st, "cv_picked_vector_object")
            if st.cv_picked_vector_object is None:
                box.prop(st, "cv_picked_vector")
        if st.cv_vector == "VIEW":
            box.operator("surfcore.trim_control", text="Refresh Vector").action = "REFRESH"
        if st.cv_vector != "NORMAL":
            box.operator("surfcore.trim_control", text="Retain Vector").action = "RETAIN"
    box = L.box()
    box.label(text="Control Options")
    for p in ("cv_udeg", "cv_vdeg", "cv_uspans", "cv_vspans", "cv_switch_uv", "cv_show_surface_dev",
              "cv_show_edge_dev", "cv_keep_originals", "cv_auto_update"):
        box.prop(st, p)
    row = L.row()
    row.operator("surfcore.trim_control", text="Restart", icon='LOOP_BACK').action = "RESTART"
    row.operator("surfcore.trim_control", text="Update", icon='FILE_REFRESH').action = "UPDATE"
    return True


CLASSES = (SurfcoreTrimSettings, SURFCORE_OT_trim, SURFCORE_OT_trim_control)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_trim = PointerProperty(type=SurfcoreTrimSettings)


def unregister():
    ACTIVE["op"] = None
    _overlay(False)
    del bpy.types.Scene.surfcore_trim
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
