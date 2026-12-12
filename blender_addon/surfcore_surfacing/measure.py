# SPDX-License-Identifier: GPL-3.0-or-later
"""Locators and measurements (Alias Locators / Evaluate palettes).

Locators are empties with the key `sc_locator` (JSON: kind and points, world space). They are drawn
with their value (in mm when the scene is in metres, else in scene units) and stay until deleted.
As in Alias they belong to the geometry they were put on: each point keeps a reference ("refs": the curve
and its parameter, the surface and its (u, v), or the object and the point in its own coordinates) and is
measured again when that object moves or changes (update_locators, from the depsgraph handler).

    Distance        click two points (Alt grid, Ctrl point, Ctrl+Alt curve snap): distance and dx dy dz
    Angle           click three points, the corner second: the angle there
    Radius          click a curve: radius of curvature there, with the centre
    Closest Point   click a curve or surface, then a point: the closest point on it and the distance

    Min/Max Curvature   picked curves and surfaces: where the curvature is largest and smallest
    Mass Properties     picked curves (length), surfaces (area, trimmed) and closed shells (volume)
"""
import json
import math

import blf
import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
import gpu
import numpy as np
from bpy.props import EnumProperty
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

LOC_KEY = "sc_locator"
CURVE_POINT_KEY = "sc_curve_point"       # Alias' curve point: {"obj": curve, "u": parameter}, follows the curve
PENDING = "surfcore_locator_pending"     # scene: points clicked so far for the current locator
NEED = {"DISTANCE": 2, "ANGLE": 3, "RADIUS": 1, "CLOSEST": 2, "ANNOTATE": 1}
TITLE = {"DISTANCE": "Distance", "ANGLE": "Angle", "RADIUS": "Radius", "CLOSEST": "Closest Point",
         "ANNOTATE": "Annotate"}


def _sc():
    from . import sc
    return sc


def _fmt_len(scene, v):
    from .units import mm_per_unit
    return f"{v * mm_per_unit(scene):.4f} mm"


def _new_locator(context, kind, data, label):
    ob = bpy.data.objects.new(f"{TITLE[kind].lower().replace(' ', '_')}_locator", None)
    ob.empty_display_type = 'PLAIN_AXES'
    ob.empty_display_size = 1e-6
    ob.location = data["pts"][0]
    ob[LOC_KEY] = json.dumps({"kind": kind, **data, "label": label})
    context.collection.objects.link(ob)
    return ob


def make_distance(context, a, b):
    a, b = np.array(a, dtype=float), np.array(b, dtype=float)
    d = b - a
    lab = (f"{_fmt_len(context.scene, np.linalg.norm(d))}  (dx {_fmt_len(context.scene, d[0])}, "
           f"dy {_fmt_len(context.scene, d[1])}, dz {_fmt_len(context.scene, d[2])})")
    return _new_locator(context, "DISTANCE", {"pts": [list(a), list(b)]}, lab)


def make_angle(context, a, c, b):
    a, c, b = (np.array(p, dtype=float) for p in (a, c, b))
    u, v = a - c, b - c
    if np.linalg.norm(u) < 1e-15 or np.linalg.norm(v) < 1e-15:
        raise ValueError("the points coincide")
    ang = math.degrees(math.atan2(np.linalg.norm(np.cross(u, v)), float(np.dot(u, v))))
    return _new_locator(context, "ANGLE", {"pts": [list(c), list(a), list(b)]}, f"{ang:.4f} deg")


def curvature_at(crv, u):
    """(curvature, point, centre of curvature or None) of a curve at parameter u."""
    d = _sc().curve_eval(crv, float(u), 2)
    p, d1, d2 = (np.array(x, dtype=float) for x in d[:3])
    s = np.linalg.norm(d1)
    cr = np.cross(d1, d2)
    k = float(np.linalg.norm(cr) / s ** 3) if s > 0 else 0.0
    if k < 1e-12:
        return 0.0, p, None
    t = d1 / s
    n = np.cross(cr, d1)
    n /= np.linalg.norm(n)
    return k, p, p + n / k


_GL_X, _GL_W = np.polynomial.legendre.leggauss(16)


def arc_length(crv, t0=None, t1=None):
    """The curve's exact length (16-point Gauss-Legendre per span; Alias' Mass Properties / AlCurve.length agree to
    1e-5 mm, a sampled polyline came out 0.08 mm short on a 300 mm curve)."""
    sc = _sc()
    p, kn = crv[0], crv[1]
    a = kn[p] if t0 is None else t0
    b = kn[len(kn) - p - 1] if t1 is None else t1
    cuts = [a] + [x for x in sorted(set(kn)) if a < x < b] + [b]
    total = 0.0
    for lo, hi in zip(cuts[:-1], cuts[1:]):
        h = 0.5 * (hi - lo)
        for x, w in zip(_GL_X, _GL_W):
            d1 = sc.curve_eval(crv, float(lo + h * (x + 1.0)), 1)[1]
            total += w * h * math.sqrt(d1[0] ** 2 + d1[1] ** 2 + d1[2] ** 2)
    return total


def make_radius(context, crv, u, curve_name=None):
    k, p, c = curvature_at(crv, u)
    if curve_name:
        refs = [{"obj": curve_name, "u": float(u)}]
        if c is None:
            return _new_locator(context, "RADIUS", {"pts": [list(p)], "refs": refs}, "R = infinite (straight)")
        return _new_locator(context, "RADIUS", {"pts": [list(p), list(c)], "refs": refs + [None]},
                            f"R = {_fmt_len(context.scene, 1.0 / k)}")
    if c is None:
        return _new_locator(context, "RADIUS", {"pts": [list(p)]}, "R = infinite (straight)")
    return _new_locator(context, "RADIUS", {"pts": [list(p), list(c)]}, f"R = {_fmt_len(context.scene, 1.0 / k)}")


def make_closest(context, target, q):
    """Closest point on a curve or surface object to the point q."""
    from . import is_surface, surface_tuple
    from .curveedit import world
    sc = _sc()
    if is_surface(target):
        u, v, _d = sc.surface_closest(surface_tuple(target, world=True), tuple(q))
        p = sc.surface_eval(surface_tuple(target, world=True), [(u, v)])[0][0]
    else:
        _u, p = sc.curve_closest(world(target), tuple(q))
    p, q = np.array(p, dtype=float), np.array(q, dtype=float)
    return _new_locator(context, "CLOSEST", {"pts": [list(p), list(q)], "on": target.name},
                        f"{_fmt_len(context.scene, np.linalg.norm(q - p))} to {target.name}")


# --------------------------------------------------------------------------- belonging to the geometry

def _close(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return float(np.linalg.norm(a - b)) <= 1e-6 * max(1.0, float(np.linalg.norm(a)))


def point_ref(context, region, rv3d, mouse, p, what):
    """(reference, point) for a clicked locator point: on a curve its parameter, on a surface its (u, v)
    (a plain click on a surface lands on the surface, Alias' 'object / position'), a snapped point the object
    that has it, in that object's own coordinates; (None, p) for free points."""
    from . import is_surface, surface_tuple
    from .curves import pick_curve
    from .curveedit import world
    sc = _sc()
    if what == "grid":
        return None, p
    hit = pick_curve(context, region, rv3d, mouse) if what in ("curve", "point") else None
    if hit is not None:
        u, q = sc.curve_closest(world(hit[0]), tuple(p))
        if what == "curve" or _close(q, p):
            return {"obj": hit[0].name, "u": float(u)}, (tuple(q) if what == "curve" else p)
    sh = _surface_hit(context, mouse)
    if sh is not None:
        ob, loc = sh
        S = surface_tuple(ob, world=True)
        u, v, _d = sc.surface_closest(S, tuple(loc if what == "" else p))
        q = sc.surface_eval(S, [(u, v)])[0][0]
        if what == "" or _close(q, p):
            return {"obj": ob.name, "uv": [float(u), float(v)]}, (tuple(q) if what == "" else p)
    if what == "point":
        owner = hit[0] if hit is not None else (sh[0] if sh is not None else None)
        if owner is not None:
            local = owner.matrix_world.inverted() @ Vector(p)
            return {"obj": owner.name, "local": list(local)}, p
    return None, p


def ref_point(ref):
    """The world point of a reference now, or None when its object is gone."""
    from . import is_surface, surface_tuple
    from .curveedit import world
    ob = bpy.data.objects.get(ref.get("obj", ""))
    if ob is None:
        return None
    sc = _sc()
    try:
        if "u" in ref:
            return list(map(float, sc.curve_eval(world(ob), float(ref["u"]), 0)[0]))
        if "uv" in ref and is_surface(ob):
            return list(map(float, sc.surface_eval(surface_tuple(ob, world=True), [tuple(ref["uv"])])[0][0]))
        if "local" in ref:
            return list(ob.matrix_world @ Vector(ref["local"]))
    except (ValueError, KeyError, TypeError, RuntimeError):
        return None
    return None


def update_locators(context, names):
    """Measure again every locator that belongs to one of the objects `names` (moved or changed)."""
    from .curveedit import world
    names = set(names)
    for ob in context.scene.objects:
        if CURVE_POINT_KEY in ob:                 # a curve point (Curve Section > Insert Points) follows its curve
            try:
                r = json.loads(ob[CURVE_POINT_KEY])
            except ValueError:
                continue
            if r.get("obj") in names:
                p = ref_point(r)
                if p is not None and not _close(p, ob.location):
                    ob.location = p
            continue
        if LOC_KEY not in ob:
            continue
        try:
            d = json.loads(ob[LOC_KEY])
        except ValueError:
            continue
        live = d.get("live")
        if live and names & set(live.get("inputs", [])):     # a deviation locator (diagnose.py)
            from .diagnose import remeasure
            remeasure(context, ob)
            continue
        refs = d.get("refs") or []
        if not (any(r and r.get("obj") in names for r in refs) or d.get("on") in names):
            continue
        for i, r in enumerate(refs):
            if r and r.get("obj") in names and i < len(d["pts"]):
                p = ref_point(r)
                if p is not None:
                    d["pts"][i] = p
        if d["kind"] == "RADIUS" and refs and refs[0] and "u" in refs[0]:
            crv = bpy.data.objects.get(refs[0]["obj"])
            if crv is not None:
                k, p, c = curvature_at(world(crv), refs[0]["u"])
                d["pts"] = [list(p)] + ([list(c)] if c is not None else [])
                d["label"] = "R = infinite (straight)" if c is None else f"R = {_fmt_len(context.scene, 1.0 / k)}"
                d["refs"] = refs[:1] + ([None] if c is not None else [])
        else:
            d = relabel(context, d)
        ob[LOC_KEY] = json.dumps(d)
        ob.location = d["pts"][0]


# --------------------------------------------------------------------------- click tool

def _pending(context):
    try:
        return json.loads(context.scene.get(PENDING, "") or "{}")
    except ValueError:
        return {}


def _set_pending(context, d):
    context.scene[PENDING] = json.dumps(d) if d else ""


def _surface_hit(context, mouse):
    from . import is_surface
    region, rv3d = context.region, context.region_data
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, _n, _i, ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), origin, direction)
    if not hit:
        return None
    owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
    return (owner, tuple(loc)) if is_surface(owner) else None


class SURFCORE_OT_locator_click(bpy.types.Operator):
    """Locators: click the points of a distance, angle, radius or closest-point locator"""
    bl_idname = "surfcore.locator_click"
    bl_label = "Locator"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(items=[(k, TITLE[k], "") for k in NEED], default="DISTANCE")
    text: bpy.props.StringProperty(name="Note", default="", description="Annotate: the text of the note")
    point: bpy.props.FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):                    # Annotate: after the text was typed
        if self.kind != "ANNOTATE" or not self.text.strip():
            return {'CANCELLED'}
        _new_locator(context, "ANNOTATE", {"pts": [list(self.point)]}, self.text.strip())
        return {'FINISHED'}

    def draw(self, context):
        if self.kind == "ANNOTATE":
            self.layout.prop(self, "text")

    def invoke(self, context, event):
        from .curves import pick_curve, snap
        from .curveedit import world
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        region, rv3d = context.region, context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        pend = _pending(context)
        if pend.get("kind") != self.kind:
            pend = {"kind": self.kind, "pts": []}
        try:
            if self.kind == "ANNOTATE":
                p, _what = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                                spacing=context.scene.surfcore_curve.grid_spacing)
                self.point = p
                self.text = ""
                return context.window_manager.invoke_props_dialog(self, title="Annotate: the note")
            if self.kind == "RADIUS":
                hit = pick_curve(context, region, rv3d, mouse)
                if hit is None:
                    self.report({'INFO'}, "Radius: click on a curve")
                    return {'CANCELLED'}
                ob = make_radius(context, world(hit[0]), hit[1], hit[0].name)
                self.report({'INFO'}, f"Radius: {json.loads(ob[LOC_KEY])['label']}")
                _set_pending(context, None)
                return {'FINISHED'}
            if self.kind == "CLOSEST" and not pend["pts"]:
                hit = pick_curve(context, region, rv3d, mouse)
                target = hit[0].name if hit is not None else None
                if target is None:
                    sh = _surface_hit(context, mouse)
                    target = sh[0].name if sh else None
                if target is None:
                    self.report({'INFO'}, "Closest Point: click a curve or a surface first")
                    return {'CANCELLED'}
                _set_pending(context, {"kind": "CLOSEST", "pts": [], "on": target})
                self.report({'INFO'}, f"Closest Point: on {target}; click the point")
                return {'FINISHED'}
            p, what = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                           spacing=context.scene.surfcore_curve.grid_spacing)
            ref, p = point_ref(context, region, rv3d, mouse, p, what)
            pend["pts"].append(list(p))
            pend.setdefault("refs", []).append(ref)
            if len(pend["pts"]) < NEED[self.kind] - (1 if self.kind == "CLOSEST" else 0):
                _set_pending(context, pend)
                self.report({'INFO'}, f"{TITLE[self.kind]}: point {len(pend['pts'])}{' (' + what + ')' if what else ''}; "
                                      "click the next")
                return {'FINISHED'}
            _set_pending(context, None)
            refs = pend.get("refs") or [None] * len(pend["pts"])
            if self.kind == "DISTANCE":
                ob = make_distance(context, *pend["pts"])
                stored = refs
            elif self.kind == "ANGLE":
                ob = make_angle(context, *pend["pts"])
                stored = [refs[1], refs[0], refs[2]]          # the corner is stored first
            else:
                tgt = bpy.data.objects.get(pend.get("on", ""))
                if tgt is None:
                    return {'CANCELLED'}
                ob = make_closest(context, tgt, pend["pts"][0])
                stored = [None, refs[0]]                      # the closest point follows the target
            if any(stored):
                dd = json.loads(ob[LOC_KEY])
                dd["refs"] = stored
                ob[LOC_KEY] = json.dumps(dd)
        except ValueError as e:
            _set_pending(context, None)
            self.report({'WARNING'}, f"{TITLE[self.kind]}: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{TITLE[self.kind]}: {json.loads(ob[LOC_KEY])['label']}")
        return {'FINISHED'}


def _locator_tool(kind, idname, desc):
    km = tuple(("surfcore.locator_click", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, {"properties": [("kind", kind)]})
               for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})) + (
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None))
    return type("SURFCORE_TL_loc_" + kind.lower(), (bpy.types.WorkSpaceTool,), {
        "bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": idname, "bl_label": TITLE[kind],
        "bl_description": desc, "bl_icon": "ops.view3d.ruler", "bl_widget": None, "bl_keymap": km})


TOOLS = (
    _locator_tool("DISTANCE", "surfcore.loc_distance_tool", "Click two points: the distance (Ctrl: point snap, Ctrl+Alt: curve)"),
    _locator_tool("ANGLE", "surfcore.loc_angle_tool", "Click three points, the corner second: the angle"),
    _locator_tool("RADIUS", "surfcore.loc_radius_tool", "Click a curve: its radius of curvature there"),
    _locator_tool("CLOSEST", "surfcore.loc_closest_tool", "Click a curve or surface, then a point: the closest point"),
    _locator_tool("ANNOTATE", "surfcore.loc_annotate_tool", "Click a point and type a note: it stays there in the view"),
)
TOOL_KIND = {t.bl_idname: k for t, k in zip(TOOLS, ("DISTANCE", "ANGLE", "RADIUS", "CLOSEST", "ANNOTATE"))}


def prompt(context, idname):
    kind = TOOL_KIND.get(idname)
    if kind is None:
        return None
    pend = _pending(context)
    n = len(pend.get("pts", [])) if pend.get("kind") == kind else 0
    steps = {"DISTANCE": ["the first point", "the second point"], "ANGLE": ["the first point", "the corner", "the third point"],
             "RADIUS": ["a point on a curve"], "CLOSEST": ["a curve or surface", "the point"],
             "ANNOTATE": ["the point to note"]}[kind]
    if kind == "CLOSEST" and pend.get("kind") == "CLOSEST" and pend.get("on"):
        n = 1
    return f"{TITLE[kind]}: click {steps[min(n, len(steps) - 1)]}   Alt: grid  Ctrl: point  Ctrl+Alt: curve"


# --------------------------------------------------------------------------- evaluate

def _curve_samples(crv, per_span=64):
    from .curveedit import _domain
    a, b = _domain(crv)
    spans = max(len(set(crv[1])) - 1, 1)
    return np.linspace(a, b, per_span * spans + 1)


def curve_minmax(crv):
    vals = [(curvature_at(crv, u)[0], u) for u in _curve_samples(crv)]
    return max(vals), min(vals)


def surface_curvatures(S, n=41):
    """Principal curvatures on an n x n grid of S: list of (k1, k2, point), from finite differences."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    us = np.linspace(ku[du], ku[-du - 1], n)
    vs = np.linspace(kv[dv], kv[-dv - 1], n)
    hu, hv = (us[-1] - us[0]) * 1e-4, (vs[-1] - vs[0]) * 1e-4
    out = []
    for u in us:
        for v in vs:
            uu = min(max(u, us[0] + hu), us[-1] - hu)
            vv = min(max(v, vs[0] + hv), vs[-1] - hv)
            q = [(uu, vv), (uu + hu, vv), (uu - hu, vv), (uu, vv + hv), (uu, vv - hv),
                 (uu + hu, vv + hv), (uu - hu, vv - hv), (uu + hu, vv - hv), (uu - hu, vv + hv)]
            P = np.array(sc.surface_eval(S, q)[0])
            Su, Sv = (P[1] - P[2]) / (2 * hu), (P[3] - P[4]) / (2 * hv)
            Suu, Svv = (P[1] - 2 * P[0] + P[2]) / hu ** 2, (P[3] - 2 * P[0] + P[4]) / hv ** 2
            Suv = (P[5] - P[7] - P[8] + P[6]) / (4 * hu * hv)
            nrm = np.cross(Su, Sv)
            ln = np.linalg.norm(nrm)
            if ln < 1e-30:
                continue
            nrm /= ln
            E, F, G = Su @ Su, Su @ Sv, Sv @ Sv
            L, M_, N = Suu @ nrm, Suv @ nrm, Svv @ nrm
            den = E * G - F * F
            if den <= 0:
                continue
            K = (L * N - M_ * M_) / den
            H = (E * N - 2 * F * M_ + G * L) / (2 * den)
            disc = math.sqrt(max(H * H - K, 0.0))
            out.append((H + disc, H - disc, tuple(P[0])))
    return out


class SURFCORE_OT_minmax_curvature(bpy.types.Operator):
    """Min/Max Curvature: where the picked curves and surfaces bend most and least (locators there)"""
    bl_idname = "surfcore.minmax_curvature"
    bl_label = "Min/Max Curvature"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import is_surface, surface_tuple
        from .curves import is_sc_curve
        from .curveedit import world
        from .units import mm_per_unit
        mpu = mm_per_unit(context.scene)
        obs = [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]
        if not obs:
            self.report({'INFO'}, "Min/Max Curvature: pick curves or surfaces")
            return {'CANCELLED'}
        lines = []
        for o in obs:
            if is_sc_curve(o):
                crv = world(o)
                (kmax, umax), (kmin, umin) = curve_minmax(crv)
                for k, u, tag in ((kmax, umax, "max"), (kmin, umin, "min")):
                    _k, p, c = curvature_at(crv, u)
                    lab = f"{o.name} {tag}: " + (f"R = {1.0 / k * mpu:.4f} mm" if k > 1e-12 else "straight")
                    _new_locator(context, "RADIUS", {"pts": [list(p)] + ([list(c)] if c is not None else [])}, lab)
                    lines.append(lab)
            else:
                ks = surface_curvatures(surface_tuple(o, world=True))
                if not ks:
                    continue
                big = max(ks, key=lambda t: max(abs(t[0]), abs(t[1])))
                small = min(ks, key=lambda t: max(abs(t[0]), abs(t[1])))
                for t, tag in ((big, "max"), (small, "min")):
                    kk = max(abs(t[0]), abs(t[1]))
                    lab = f"{o.name} {tag}: " + (f"R = {1.0 / kk * mpu:.4f} mm" if kk > 1e-12 else "flat")
                    _new_locator(context, "RADIUS", {"pts": [list(t[2])]}, lab)
                    lines.append(lab)
        self.report({'INFO'}, "; ".join(lines))
        return {'FINISHED'}


def _mesh_area_volume(ob):
    """Area and signed volume (divergence theorem) of an object's evaluated mesh, world space."""
    me = ob.data
    M = np.array(ob.matrix_world)
    V = np.array([v.co[:] for v in me.vertices]) @ M[:3, :3].T + M[:3, 3]
    area, vol, cen = 0.0, 0.0, np.zeros(3)
    me.calc_loop_triangles()
    for t in me.loop_triangles:
        a, b, c = V[list(t.vertices)]
        cr = np.cross(b - a, c - a)
        ar = 0.5 * np.linalg.norm(cr)
        area += ar
        cen += ar * (a + b + c) / 3
        vol += np.dot(a, np.cross(b, c)) / 6.0
    return area, vol, (cen / area if area > 0 else cen)


class SURFCORE_OT_mass_properties(bpy.types.Operator):
    """Mass Properties: length of picked curves, area of picked surfaces (trimmed), volume when they close"""
    bl_idname = "surfcore.mass_properties"
    bl_label = "Mass Properties"
    bl_options = {'REGISTER'}

    def execute(self, context):
        from . import display_child, is_surface
        from .curves import is_sc_curve
        from .curveedit import world
        from .units import mm_per_unit
        mpu = mm_per_unit(context.scene)
        obs = [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]
        if not obs:
            self.report({'INFO'}, "Mass Properties: pick curves or surfaces")
            return {'CANCELLED'}
        lines, total_a, total_v = [], 0.0, 0.0
        for o in obs:
            if is_sc_curve(o):
                lines.append(f"{o.name}: length {arc_length(world(o)) * mpu:.4f} mm")
                continue
            d = display_child(o)
            if d is None:
                continue
            a, v, c = _mesh_area_volume(d)
            total_a += a
            total_v += v
            lines.append(f"{o.name}: area {a * mpu * mpu:.4f} mm^2, centroid "
                         f"({c[0] * mpu:.3f}, {c[1] * mpu:.3f}, {c[2] * mpu:.3f}) mm")
        if total_a:
            lines.append(f"total area {total_a * mpu * mpu:.4f} mm^2; enclosed volume (if the surfaces close) "
                         f"{abs(total_v) * mpu ** 3:.4f} mm^3")
        txt = bpy.data.texts.get("Surfcore Mass Properties") or bpy.data.texts.new("Surfcore Mass Properties")
        txt.clear()
        txt.write("\n".join(lines) + "\n")
        self.report({'INFO'}, "; ".join(lines[:3]) + (" ... (text 'Surfcore Mass Properties')" if len(lines) > 3 else ""))
        return {'FINISHED'}


def relabel(context, d):
    """The locator's value again after its points moved."""
    pts = [np.array(p, dtype=float) for p in d["pts"]]
    if d["kind"] == "DISTANCE":
        v = pts[1] - pts[0]
        d["label"] = (f"{_fmt_len(context.scene, np.linalg.norm(v))}  (dx {_fmt_len(context.scene, v[0])}, "
                      f"dy {_fmt_len(context.scene, v[1])}, dz {_fmt_len(context.scene, v[2])})")
    elif d["kind"] == "ANGLE":
        u, w = pts[1] - pts[0], pts[2] - pts[0]
        if np.linalg.norm(u) > 0 and np.linalg.norm(w) > 0:
            d["label"] = f"{math.degrees(math.atan2(np.linalg.norm(np.cross(u, w)), float(np.dot(u, w)))):.4f} deg"
    elif d["kind"] == "CLOSEST" and bpy.data.objects.get(d.get("on", "")) is not None:
        tgt = bpy.data.objects[d["on"]]
        from . import is_surface, surface_tuple
        from .curveedit import world
        sc = _sc()
        q = pts[1]
        if is_surface(tgt):
            S = surface_tuple(tgt, world=True)
            u, v, _dd = sc.surface_closest(S, tuple(q))
            p = np.array(sc.surface_eval(S, [(u, v)])[0][0])
        else:
            p = np.array(sc.curve_closest(world(tgt), tuple(q))[1])
        d["pts"][0] = list(p)
        d["label"] = f"{_fmt_len(context.scene, np.linalg.norm(q - p))} to {tgt.name}"
    return d


class SURFCORE_OT_locator_drag(bpy.types.Operator):
    """Move Locator: drag a point of a locator; its value is measured again"""
    bl_idname = "surfcore.locator_drag"
    bl_label = "Move Locator"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        from .curves import _snap_radius
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        best, bd = None, _snap_radius()
        for ob in context.visible_objects:
            if LOC_KEY not in ob:
                continue
            d = json.loads(ob[LOC_KEY])
            if d["kind"] in ("RADIUS", "DEVIATION", "CONTINUITY", "CURVATURE"):
                continue                                  # these belong to their geometry
            for i, p in enumerate(d["pts"]):
                if d["kind"] == "CLOSEST" and i == 0:
                    continue                              # the closest point follows the free point
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < bd:
                    best, bd = (ob, i), (s - mouse).length
        if best is None:
            self.report({'INFO'}, "Move Locator: drag a point of a distance, angle, closest-point or note locator")
            return {'CANCELLED'}
        self.ob, self.i = best
        self.d0 = json.loads(self.ob[LOC_KEY])
        self.p0 = Vector(self.d0["pts"][self.i])
        self.w0 = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from .curves import snap
        if event.type == 'MOUSEMOVE':
            region, rv3d = context.region, context.region_data
            mouse = (event.mouse_region_x, event.mouse_region_y)
            if event.ctrl or event.alt:
                p, _w = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                             spacing=context.scene.surfcore_curve.grid_spacing)
            else:
                w = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, self.p0)
                p = tuple(self.p0 + (w - self.w0))
            d = json.loads(json.dumps(self.d0))
            d["pts"][self.i] = [float(p[0]), float(p[1]), float(p[2])]
            if d.get("refs") and self.i < len(d["refs"]):
                d["refs"][self.i] = None                      # dragged off: a free point now
            d = relabel(context, d)
            self.ob[LOC_KEY] = json.dumps(d)
            self.ob.location = d["pts"][0]
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.ob[LOC_KEY] = json.dumps(self.d0)
            context.area.tag_redraw()
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_TL_move_locator(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.move_locator_tool"
    bl_label = "Move Locator"
    bl_description = "Drag a point of a locator; its value is measured again. Ctrl: point snap, Ctrl+Alt: curve snap"
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.locator_drag", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, None)
         for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
        + [("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
           ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)])


# --------------------------------------------------------------------------- drawing

_cache = {}


def _parsed(ob):
    """The locator's JSON, parsed once per change (diagnostic locators carry many points)."""
    raw = ob[LOC_KEY]
    hit = _cache.get(ob.name)
    if hit is not None and hit[0] == raw:
        return hit[1]
    d = json.loads(raw)
    if len(_cache) > 200:
        _cache.clear()
    _cache[ob.name] = (raw, d)
    return d


def _draw_diagnostic(region, rv3d, d, flat, labels):
    """Deviation / continuity locators: comb segments, min/max marks, coloured dots, labels."""
    to2d = view3d_utils.location_3d_to_region_2d
    pos, col = flat

    def seg(a, b, c):
        pa, pb = to2d(region, rv3d, Vector(a)), to2d(region, rv3d, Vector(b))
        if pa is not None and pb is not None:
            pos.extend((tuple(pa), tuple(pb)))
            col.extend((c, c))

    sc = tuple(d.get("seg_color", (0.35, 0.75, 1.0))) + (0.9,)
    for a, b in d.get("segs", ()):
        seg(a, b, sc)
    for c, segs in d.get("seg_sets", ()):                 # further segments in their own colour
        c4 = tuple(c) + (0.9,)
        for a, b in segs:
            seg(a, b, c4)
    mc = (1.0, 0.8, 0.3, 1.0)
    for a, b in d.get("marks", ()):
        seg(a, b, mc)
        p = to2d(region, rv3d, Vector(a))
        if p is not None:
            r = 4.0
            pos.extend(((p.x - r, p.y - r), (p.x + r, p.y + r), (p.x - r, p.y + r), (p.x + r, p.y - r)))
            col.extend((mc,) * 4)
    for p3, c in d.get("dots", ()):
        p = to2d(region, rv3d, Vector(p3))
        if p is None:
            continue
        r, c4 = 3.0, tuple(c) + (1.0,)
        pos.extend(((p.x - r, p.y - r), (p.x + r, p.y - r), (p.x + r, p.y - r), (p.x + r, p.y + r),
                    (p.x + r, p.y + r), (p.x - r, p.y + r), (p.x - r, p.y + r), (p.x - r, p.y - r)))
        col.extend((c4,) * 8)
    for p3, text in d.get("tags", ()):
        p = to2d(region, rv3d, Vector(p3))
        if p is not None:
            labels.append((p, text))


def draw_locators():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    lines, labels, flat = [], [], ([], [])
    try:
        for ob in ctx.visible_objects:
            if LOC_KEY not in ob:
                continue
            d = _parsed(ob)
            if d["kind"] in ("DEVIATION", "CONTINUITY", "CURVATURE"):
                _draw_diagnostic(region, rv3d, d, flat, labels)
                continue
            pts = [view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in d["pts"]]
            if any(p is None for p in pts):
                continue
            if d["kind"] in ("DISTANCE", "CLOSEST", "RADIUS") and len(pts) == 2:
                lines += [tuple(pts[0]), tuple(pts[1])]
            elif d["kind"] == "ANGLE":
                lines += [tuple(pts[0]), tuple(pts[1]), tuple(pts[0]), tuple(pts[2])]
            for p in pts[:1]:
                r = 4.0
                lines += [(p.x - r, p.y), (p.x + r, p.y), (p.x, p.y - r), (p.x, p.y + r)]
            anchor = pts[0] if len(pts) == 1 or d["kind"] == "ANGLE" else (pts[0] + pts[1]) * 0.5
            labels.append((anchor, d.get("label", "")))
    except (ReferenceError, ValueError, KeyError):
        return
    if flat[0]:
        shader = gpu.shader.from_builtin('FLAT_COLOR')
        gpu.state.blend_set('ALPHA')
        batch_for_shader(shader, 'LINES', {"pos": flat[0], "color": flat[1]}).draw(shader)
        gpu.state.blend_set('NONE')
    if lines:
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        shader.uniform_float("color", (1.0, 0.8, 0.3, 1.0))
        batch_for_shader(shader, 'LINES', {"pos": lines}).draw(shader)
        gpu.state.blend_set('NONE')
    font = 0
    blf.size(font, 13 * ctx.preferences.system.ui_scale)
    blf.color(font, 1.0, 0.9, 0.5, 1.0)
    for p, text in labels:
        blf.position(font, p.x + 8, p.y + 6, 0)
        blf.draw(font, text)



class SURFCORE_OT_delete_locators(bpy.types.Operator):
    """Delete Locators (Alias Delete menu): remove the locators (distance, angle, radius, closest point,
    annotation, min/max curvature ...) of the scene; as Alias, hidden ones and those on Reference layers stay"""
    bl_idname = "surfcore.delete_locators"
    bl_label = "Delete Locators"
    bl_options = {'REGISTER', 'UNDO'}

    # Alias' option box (Delete Locators Options; defaults from its prefs: mo_dellocators_*)
    active: bpy.props.BoolProperty(
        name="Delete Active Locators", default=False,
        description="Only the picked visible locators (the two Exclude options then do not apply, as in Alias)")
    no_invisible: bpy.props.BoolProperty(name="Exclude Invisible Locators", default=True,
                                         description="Hidden locators stay")
    no_reference: bpy.props.BoolProperty(name="Exclude Layer Reference States", default=True,
                                         description="Locators on layers set to Reference stay")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "active")
        sub = col.column()
        sub.enabled = not self.active                # greyed out in Alias while Delete Active Locators is on
        sub.prop(self, "no_invisible")
        sub.prop(self, "no_reference")

    def execute(self, context):
        from .picking import on_reference_layer
        vl = context.view_layer
        obs = [o for o in context.scene.objects if LOC_KEY in o]
        if self.active:
            # (Alias 2027.1: a picked hidden locator stays, unpicked)
            obs = [o for o in obs if o.select_get(view_layer=vl) and o.visible_get(view_layer=vl)]
        else:
            if self.no_invisible:
                obs = [o for o in obs if o.visible_get(view_layer=vl)]
            if self.no_reference:
                obs = [o for o in obs if not on_reference_layer(o)]
        for o in obs:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
        self.report({'INFO'}, f"Delete Locators: {len(obs)} removed")
        return {'FINISHED'}

CLASSES = (SURFCORE_OT_delete_locators, SURFCORE_OT_locator_click, SURFCORE_OT_locator_drag, SURFCORE_OT_minmax_curvature, SURFCORE_OT_mass_properties)
_handle = None


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    for t in TOOLS:
        bpy.utils.register_tool(t, separator=False, group=False)
    bpy.utils.register_tool(SURFCORE_TL_move_locator, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_locators, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    for t in (SURFCORE_TL_move_locator,) + tuple(reversed(TOOLS)):
        try:
            bpy.utils.unregister_tool(t)
        except (RuntimeError, ValueError):
            pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
