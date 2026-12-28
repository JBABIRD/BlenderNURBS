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
    Diameter        click a circle or arc: its diameter (twice the radius of curvature there), across the circle
    Arc Length      click a curve: the parameter there and the length of the curve up to that point
    Closest Point   click a point (snapping as Distance), then a curve, surface or mesh: the closest point on it
                    and the distance (as Alias; Length True, or Projected: in orthographic views the distance to
                    the object's projection in the view plane)
    Deviation       click the first curve at a point, then the second curve: the distance from that point to the
                    closest point on the second (Alias' deviation locator); Move Locator slides it along the first

    Min/Max Curvature   picked curves and surfaces: where the curvature is largest and smallest
    Mass Properties     picked curves (length), surfaces (area, trimmed) and closed shells (volume)
"""
import json
import math

import blf
import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
from .nametable import drawn_in_scene
import gpu
import numpy as np
from bpy.props import EnumProperty
from . import viewmath as view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

LOC_KEY = "sc_locator"
CURVE_POINT_KEY = "sc_curve_point"       # Alias' curve point: {"obj": curve, "u": parameter}, follows the curve
PENDING = "surfcore_locator_pending"     # scene: points clicked so far for the current locator
NEED = {"DISTANCE": 2, "ANGLE": 3, "RADIUS": 1, "CLOSEST": 2, "ANNOTATE": 2, "DEVPT": 2, "DIAMETER": 1, "ARCLEN": 1}
ON_CURVE = ("RADIUS", "DIAMETER", "ARCLEN")      # one click on a curve; they follow it
TITLE = {"DISTANCE": "Distance", "ANGLE": "Angle", "RADIUS": "Radius", "DIAMETER": "Diameter", "ARCLEN": "Arc Length",
         "CLOSEST": "Closest Point",
         "ANNOTATE": "Annotate", "DEVPT": "Deviation"}


def _sc():
    from . import sc
    return sc


def _fmt_len(scene, v):
    from .units import mm_per_unit
    return f"{v * mm_per_unit(scene):.4f} mm"


def alias_num(v):
    """A locator value as Alias 2027.1 writes it: 4 decimals, trailing zeros dropped but one decimal kept
    ("128.0625", "100.0", "D20.0", "D12.2468")."""
    s = f"{v:.4f}".rstrip("0")
    return s + "0" if s.endswith(".") else s


def _mm(scene, v):
    from .units import mm_per_unit
    return alias_num(v * mm_per_unit(scene))


def closest_label(scene, dist, projected=False):
    """Alias' Closest Point label: T (True length) or P (Projected) and the distance in mm
    (Alias 2027.1: "T52.1345", "P36.0555")."""
    return f"{'P' if projected else 'T'}{_mm(scene, dist)}"


def distance_label(scene, v):
    """Alias' distance locator shows the length only, in mm ("128.0625", "100.0")."""
    return _mm(scene, float(np.linalg.norm(v)))


def angle_label(u, v):
    """Alias' angle locator: the angle in degrees, no unit ("38.5007")."""
    return alias_num(math.degrees(math.atan2(np.linalg.norm(np.cross(u, v)), float(np.dot(u, v)))))


def _new_locator(context, kind, data, label):
    ob = bpy.data.objects.new(f"{TITLE[kind].lower().replace(' ', '_')}_locator", None)
    ob.empty_display_type = 'PLAIN_AXES'
    ob.empty_display_size = 1e-6
    ob.location = data["pts"][0]
    ob[LOC_KEY] = json.dumps({"kind": kind, **data, "label": label})
    context.collection.objects.link(ob)
    return ob


# Alias 2027.1 (alias_check/LOCATORS_2027.md): a distance locator's dimension line lies beside its points, an
# "offset factor" away (AlDistanceLocator.offset(), default 30); Move Locator changes the factor, the points stay.
# Measured in the Top view: factor 5 / 30 / 60 drew the line 0.61 / 3.56 / 7.03 mm from a 60 mm locator's points
# (3.99 mm for factor 30 on a 30 mm one): about 0.1176 mm per unit.
DIM_DEFAULT = 30.0
DIM_MM_PER_FACTOR = 0.1176


def dimension_offset(scene, factor):
    """The distance (scene units) of a distance locator's dimension line from its points."""
    from .units import mm_per_unit
    return float(factor) * DIM_MM_PER_FACTOR / mm_per_unit(scene)


def offset_factor(scene, length):
    """The offset factor that puts the dimension line `length` (scene units) from the points."""
    from .units import mm_per_unit
    return float(length) * mm_per_unit(scene) / DIM_MM_PER_FACTOR


def make_distance(context, a, b):
    a, b = np.array(a, dtype=float), np.array(b, dtype=float)
    return _new_locator(context, "DISTANCE", {"pts": [list(a), list(b)], "offset": DIM_DEFAULT},
                        distance_label(context.scene, b - a))


def _world_per_pixel(region, rv3d, p):
    s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
    if s is None:
        return None
    w = view3d_utils.region_2d_to_location_3d(region, rv3d, s + Vector((1.0, 0.0)), Vector(p))
    return (w - Vector(p)).length or None


def dimension_px(region, rv3d, d, scene):
    """Screen geometry of a distance locator: (a, b, a', b', t, n, world per pixel); a', b' are the ends of the
    dimension line, n the screen direction it is offset to (right of a -> b, as Alias' line below a left-to-right
    locator in the Top view). None when the points are not on screen."""
    pa, pb = (view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in d["pts"][:2])
    if pa is None or pb is None or (pb - pa).length < 1.0:
        return None
    mid = (Vector(d["pts"][0]) + Vector(d["pts"][1])) * 0.5
    px = _world_per_pixel(region, rv3d, mid)
    if px is None:
        return None
    t = (pb - pa).normalized()
    n = Vector((t.y, -t.x))
    off = dimension_offset(scene, d.get("offset", 0.0)) / px
    return pa, pb, pa + n * off, pb + n * off, t, n, px


def _seg_dist(p, a, b):
    ab = b - a
    s = max(0.0, min(1.0, (p - a).dot(ab) / (ab.dot(ab) or 1.0)))
    return (p - (a + ab * s)).length


def make_angle(context, a, c, b):
    a, c, b = (np.array(p, dtype=float) for p in (a, c, b))
    u, v = a - c, b - c
    if np.linalg.norm(u) < 1e-15 or np.linalg.norm(v) < 1e-15:
        raise ValueError("the points coincide")
    return _new_locator(context, "ANGLE", {"pts": [list(c), list(a), list(b)]}, angle_label(u, v))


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


def on_curve_data(scene, kind, crv, u):
    """Points and label of a Radius, Diameter or Arc Length locator at parameter u of the (world) curve crv, as
    Alias 2027.1 labels them: "r269.1512" (radius), "D12.2468" (diameter, drawn across the circle), Arc Length the
    parameter and the length from the curve's start (Alias' Arc Length window: Parameter 0.5075, Arc Length 78.2607)."""
    if kind == "ARCLEN":
        p = np.array(_sc().curve_eval(crv, float(u), 0)[0], dtype=float)
        return [list(p)], f"Parameter {alias_num(float(u))}  Arc Length {_mm(scene, arc_length(crv, None, float(u)))}"
    k, p, c = curvature_at(crv, u)
    if c is None:
        return [list(p)], ("r" if kind == "RADIUS" else "D") + " infinite (straight)"
    if kind == "DIAMETER":
        return [list(p), list(2.0 * c - p)], f"D{_mm(scene, 2.0 / k)}"
    return [list(p), list(c)], f"r{_mm(scene, 1.0 / k)}"


def make_on_curve(context, kind, crv, u, curve_name=None):
    pts, label = on_curve_data(context.scene, kind, crv, u)
    data = {"pts": pts}
    if curve_name:
        data["refs"] = [{"obj": curve_name, "u": float(u)}] + [None] * (len(pts) - 1)
    return _new_locator(context, kind, data, label)


def make_annotation(context, point, note_at, text):
    """Alias' annotation: a leader from the point to the note's position, the text at its end."""
    return _new_locator(context, "ANNOTATE", {"pts": [list(point), list(note_at)]}, text)


def make_radius(context, crv, u, curve_name=None):
    return make_on_curve(context, "RADIUS", crv, u, curve_name)


def make_diameter(context, crv, u, curve_name=None):
    return make_on_curve(context, "DIAMETER", crv, u, curve_name)


def make_arclen(context, crv, u, curve_name=None):
    return make_on_curve(context, "ARCLEN", crv, u, curve_name)


def iso_curve(name, iso):
    """The world isoparm [const, value] of the surface `name` as a CurveT."""
    from .curveedit import isoparm_curve
    from .surftools import surface_world
    return isoparm_curve(surface_world(name), iso[0], float(iso[1]))


def param_at_length(crv, length):
    """The parameter where the arc length from the curve's start is `length` (clamped to the curve)."""
    p, kn = crv[0], crv[1]
    a, b = float(kn[p]), float(kn[len(kn) - p - 1])
    total = arc_length(crv)
    if length <= 0.0:
        return a
    if length >= total:
        return b
    lo, hi = a, b
    for _ in range(60):                             # bisection: the length grows with the parameter
        mid = 0.5 * (lo + hi)
        if arc_length(crv, a, mid) < length:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


class SURFCORE_OT_locator_arclen_set(bpy.types.Operator):
    """Arc Length at a typed value (Alias' Arc Length window: Parameter / Arc Length typed): a picked Arc Length
    locator moves there; a picked curve gets a new Arc Length locator there"""
    bl_idname = "surfcore.locator_arclen_set"
    bl_label = "Arc Length at Value"
    bl_options = {'REGISTER', 'UNDO'}
    by: EnumProperty(name="By", items=[("PARAMETER", "Parameter", "The curve parameter"),
                                       ("LENGTH", "Arc Length", "The length from the curve's start")],
                     default="PARAMETER")
    parameter: bpy.props.FloatProperty(name="Parameter", default=0.0, precision=4)
    length: bpy.props.FloatProperty(name="Arc Length", default=0.0, min=0.0, unit='LENGTH', precision=4)
    iso: EnumProperty(name="Isoparm", items=[("U", "U", "A picked surface: the isoparm at constant u (running in v)"),
                                             ("V", "V", "A picked surface: the isoparm at constant v (running in u)")],
                      default="U")
    iso_at: bpy.props.FloatProperty(name="At", default=0.5, min=0.0, max=1.0, precision=4, subtype='FACTOR',
                                    description="A picked surface: where the isoparm lies, as a fraction of the "
                                                "surface's parameter range")

    def execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .curveedit import world
        jobs = []
        for o in context.selected_objects:
            if o.get("sc_display") and o.parent is not None:
                o = o.parent
            d = json.loads(o[LOC_KEY]) if LOC_KEY in o else None
            if d and d.get("kind") == "ARCLEN" and d.get("refs") and d["refs"][0]:
                c = bpy.data.objects.get(d["refs"][0].get("obj", ""))
                if c is not None:
                    jobs.append((o, c, d))
            elif is_sc_curve(o) or is_surface(o):
                if not any(j[1] is o for j in jobs):
                    jobs.append((None, o, None))
        if not jobs:
            self.report({'INFO'}, "Arc Length: pick an Arc Length locator, a curve or a surface")
            return {'CANCELLED'}
        made = []
        for loc, c, d in jobs:
            iso = None
            if is_surface(c):                  # an isoparm of the surface (Alias' Arc Length on isoparms)
                if d is not None and d["refs"][0].get("iso"):
                    iso = d["refs"][0]["iso"]
                else:
                    from .surftools import surface_world
                    S = surface_world(c.name)
                    ks, dg = (S[2], S[0]) if self.iso == "U" else (S[3], S[1])
                    lo, hi = float(ks[dg]), float(ks[len(ks) - dg - 1])
                    iso = [self.iso, lo + (hi - lo) * self.iso_at]
                crv = iso_curve(c.name, iso)
            else:
                crv = world(c)
            p_, kn = crv[0], crv[1]
            a, b = float(kn[p_]), float(kn[len(kn) - p_ - 1])
            u = (min(max(self.parameter, a), b) if self.by == "PARAMETER" else param_at_length(crv, self.length))
            if loc is None:
                made.append(make_arclen(context, crv, u, c.name))
                if iso is not None:
                    dd = json.loads(made[-1][LOC_KEY])
                    dd["refs"][0]["iso"] = iso
                    made[-1][LOC_KEY] = json.dumps(dd)
            else:
                d["refs"][0]["u"] = float(u)
                d["pts"], d["label"] = on_curve_data(context.scene, "ARCLEN", crv, u)
                d["refs"] = d["refs"][:1] + [None] * (len(d["pts"]) - 1)
                loc[LOC_KEY] = json.dumps(d)
                loc.location = d["pts"][0]
                made.append(loc)
        self.report({'INFO'}, "; ".join(json.loads(o[LOC_KEY])["label"] for o in made))
        return {'FINISHED'}


def _flatten(P, view):
    """Points moved along the unit vector view into the plane through the origin normal to it."""
    P = np.asarray(P, dtype=float).reshape(-1, 3)
    v = np.asarray(view, dtype=float)
    return P - np.outer(P @ v, v)


def measurable(ob):
    """The object a Closest Point locator can measure to (a curve, a surface or a plain mesh), or None."""
    from . import is_surface
    from .curves import is_sc_curve
    if ob is None:
        return None
    if ob.get("sc_display") and ob.parent is not None:
        ob = ob.parent
    if is_sc_curve(ob) or is_surface(ob):
        return ob
    if ob.type == 'MESH' and LOC_KEY not in ob and len(ob.data.polygons):
        return ob
    return None


def closest_on(target, q, view=None):
    """(point on target, distance) closest to q on a curve, a surface (inside its trim) or a mesh. With view
    (a unit direction, Alias' Projected length in an orthographic window) the closest point of the object's
    projection along view: the distance is measured in the view plane, the point is the one on the object."""
    from mathutils.bvhtree import BVHTree
    from mathutils.geometry import barycentric_transform
    from . import is_surface
    from .curves import is_sc_curve
    from .curveedit import world
    from .diagnose import face_of
    sc = _sc()
    q = np.asarray(q, dtype=float)

    def flat(P):
        return np.asarray(P, dtype=float).reshape(-1, 3) if view is None else _flatten(P, view)

    def tup(P):
        return [tuple(map(float, p)) for p in flat(P)]

    qf = tup([q])[0]
    if is_sc_curve(target):
        c = world(target)
        u, _p = sc.curve_closest(c if view is None else (c[0], c[1], tup(c[2]), c[3]), qf)
        p = np.array(sc.curve_eval(c, float(u), 0)[0], dtype=float)
    elif is_surface(target):
        S, loops = face_of(target)
        Sf = S if view is None else tuple(S[:6]) + (tup(S[6]), S[7])
        r = sc.face_closest_many(Sf, loops, [qf])[0]
        p = np.array(sc.surface_eval(S, [(r[0], r[1])])[0][0], dtype=float)
    elif target.type == 'MESH':
        me = target.data
        me.calc_loop_triangles()
        mw = target.matrix_world
        V = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=float)
        tris = [tuple(t.vertices) for t in me.loop_triangles]
        if not tris:
            raise ValueError(f"{target.name} has no faces")
        Vf = flat(V)
        hit = BVHTree.FromPolygons([Vector(v) for v in Vf], tris).find_nearest(Vector(qf))
        if hit[0] is None:
            raise ValueError(f"no closest point on {target.name}")
        a, b, c3 = tris[hit[2]]
        p = np.array(barycentric_transform(hit[0], Vector(Vf[a]), Vector(Vf[b]), Vector(Vf[c3]),
                                           Vector(V[a]), Vector(V[b]), Vector(V[c3])), dtype=float)
    else:
        raise ValueError(f"{target.name} is not a curve, surface or mesh")
    return p, float(np.linalg.norm(flat([p])[0] - flat([q])[0]))


def make_closest(context, target, q, length="TRUE"):
    """Closest Point locator: from the point q to the closest point on a curve, surface or mesh object."""
    p, dist = closest_on(target, q)
    return _new_locator(context, "CLOSEST", {"pts": [list(p), [float(x) for x in q]], "on": target.name,
                                             "length": length},
                        closest_label(context.scene, dist))


def deviation_at(base, u, target):
    """(point on base at u, closest point on target, distance): Alias' deviation locator."""
    from .curveedit import world
    sc = _sc()
    p = np.array(sc.curve_eval(world(base), float(u), 0)[0], dtype=float)
    _t, q = sc.curve_closest(world(target), tuple(map(float, p)))
    q = np.array(q, dtype=float)
    return p, q, float(np.linalg.norm(q - p))


def make_devpt(context, base, u, target):
    """Deviation locator from the first curve at parameter u to the closest point on the second curve."""
    p, q, dist = deviation_at(base, u, target)
    return _new_locator(context, "DEVPT", {"pts": [list(p), list(q)], "on": target.name,
                                           "refs": [{"obj": base.name, "u": float(u)}, None]},
                        f"Deviation {_fmt_len(context.scene, dist)}")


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
        if "u" in ref and ref.get("iso"):          # an Arc Length locator on a surface isoparm
            return list(map(float, sc.curve_eval(iso_curve(ob.name, ref["iso"]), float(ref["u"]), 0)[0]))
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
    for ob in [o for o in context.scene.objects.values() if LOC_KEY in o or CURVE_POINT_KEY in o]:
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
        if d["kind"] in ON_CURVE and refs and refs[0] and "u" in refs[0]:
            crv = bpy.data.objects.get(refs[0]["obj"])
            if crv is not None:
                cw = iso_curve(crv.name, refs[0]["iso"]) if refs[0].get("iso") else world(crv)
                d["pts"], d["label"] = on_curve_data(context.scene, d["kind"], cw, refs[0]["u"])
                d["refs"] = refs[:1] + [None] * (len(d["pts"]) - 1)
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


def _mesh_hit(context, mouse):
    """The plain mesh under the mouse (not a Surfcore surface or curve), or None."""
    from . import is_surface
    from .curves import is_sc_curve
    region, rv3d = context.region, context.region_data
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    from .borders import ray_cast
    hit, _loc, _n, _i, ob, _m = ray_cast(context.scene, context.evaluated_depsgraph_get(), origin, direction)
    if not hit or ob is None:
        return None
    owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
    if is_surface(owner) or is_sc_curve(owner):
        return None
    return measurable(owner)


class SURFCORE_OT_locator_click(bpy.types.Operator):
    """Locators: click the points of a distance, angle, radius or closest-point locator"""
    bl_idname = "surfcore.locator_click"
    bl_label = "Locator"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(items=[(k, TITLE[k], "") for k in NEED], default="DISTANCE")
    text: bpy.props.StringProperty(name="Note", default="", description="Annotate: the text of the note")
    point: bpy.props.FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    note_at: bpy.props.FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):                    # Annotate: after the text was typed
        if self.kind != "ANNOTATE" or not self.text.strip():
            return {'CANCELLED'}
        make_annotation(context, self.point, self.note_at, self.text.strip())
        return {'FINISHED'}

    def draw(self, context):
        if self.kind == "ANNOTATE":
            from .prompts import draw_typed
            draw_typed(self)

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
            if self.kind == "ANNOTATE":                      # Alias: the point, the note's position, the text
                p, _what = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                                spacing=context.scene.surfcore_curve.grid_spacing)
                if not pend["pts"]:
                    _set_pending(context, {"kind": "ANNOTATE", "pts": [list(p)]})
                    self.report({'INFO'}, "Annotate: click the position of the note")
                    return {'FINISHED'}
                _set_pending(context, None)
                self.point = pend["pts"][0]
                self.note_at = p
                self.text = ""
                return context.window_manager.invoke_props_dialog(self, title="Annotate: the note")
            if self.kind in ON_CURVE:
                hit = pick_curve(context, region, rv3d, mouse)
                if hit is None:
                    self.report({'INFO'}, f"{TITLE[self.kind]}: click on a curve")
                    return {'CANCELLED'}
                ob = make_on_curve(context, self.kind, world(hit[0]), hit[1], hit[0].name)
                self.report({'INFO'}, f"{TITLE[self.kind]}: {json.loads(ob[LOC_KEY])['label']}")
                _set_pending(context, None)
                return {'FINISHED'}
            if self.kind == "DEVPT":
                hit = pick_curve(context, region, rv3d, mouse,
                                 exclude=() if not pend.get("base") else (pend["base"],))
                if hit is None:
                    self.report({'INFO'}, "Deviation: click on a curve")
                    return {'CANCELLED'}
                if not pend.get("base"):
                    _set_pending(context, {"kind": "DEVPT", "pts": [list(hit[2])], "base": hit[0].name,
                                           "u": float(hit[1])})
                    self.report({'INFO'}, f"Deviation: from {hit[0].name}; click the second curve")
                    return {'FINISHED'}
                base = bpy.data.objects.get(pend["base"])
                _set_pending(context, None)
                if base is None or hit[0] == base:
                    return {'CANCELLED'}
                ob = make_devpt(context, base, pend["u"], hit[0])
                self.report({'INFO'}, f"Deviation {base.name} -> {hit[0].name}: {json.loads(ob[LOC_KEY])['label']}")
                return {'FINISHED'}
            if self.kind == "CLOSEST" and pend["pts"]:         # the point is there: now the object
                hit = pick_curve(context, region, rv3d, mouse)
                target = hit[0] if hit is not None else None
                if target is None:
                    sh = _surface_hit(context, mouse)
                    target = sh[0] if sh else None
                if target is None:
                    target = _mesh_hit(context, mouse)
                if target is None:
                    self.report({'INFO'}, "Closest Point: click a curve, surface or mesh")
                    return {'FINISHED'}
                _set_pending(context, None)
                ob = make_closest(context, target, pend["pts"][0], context.scene.surfcore_closest_length)
                ref = (pend.get("refs") or [None])[0]
                if ref:                                       # the reference point stays on its object
                    dd = json.loads(ob[LOC_KEY])
                    dd["refs"] = [None, ref]
                    ob[LOC_KEY] = json.dumps(dd)
                self.report({'INFO'}, f"Closest Point: {json.loads(ob[LOC_KEY])['label']}")
                return {'FINISHED'}
            p, what = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                           spacing=context.scene.surfcore_curve.grid_spacing)
            ref, p = point_ref(context, region, rv3d, mouse, p, what)
            pend["pts"].append(list(p))
            pend.setdefault("refs", []).append(ref)
            if len(pend["pts"]) < NEED[self.kind] - (1 if self.kind == "CLOSEST" else 0) or self.kind == "CLOSEST":
                _set_pending(context, pend)
                nxt = "click the curve, surface or mesh" if self.kind == "CLOSEST" else "click the next"
                self.report({'INFO'}, f"{TITLE[self.kind]}: point {len(pend['pts'])}{' (' + what + ')' if what else ''}; "
                                      f"{nxt}")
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
                return {'CANCELLED'}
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
    attrs = {"bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": idname, "bl_label": TITLE[kind],
             "bl_description": desc, "bl_icon": "ops.view3d.ruler", "bl_widget": None, "bl_keymap": km}
    if kind == "CLOSEST":
        attrs["draw_settings"] = staticmethod(
            lambda context, layout, tool: layout.prop(context.scene, "surfcore_closest_length", expand=True))
    elif kind == "ARCLEN":
        attrs["draw_settings"] = staticmethod(
            lambda context, layout, tool: layout.operator("surfcore.locator_arclen_set", text="Type Parameter / Length"))
    return type("SURFCORE_TL_loc_" + kind.lower(), (bpy.types.WorkSpaceTool,), attrs)


TOOLS = (
    _locator_tool("DISTANCE", "surfcore.loc_distance_tool", "Click two points: the distance (Ctrl: point snap, Ctrl+Alt: curve)"),
    _locator_tool("ANGLE", "surfcore.loc_angle_tool", "Click three points, the corner second: the angle"),
    _locator_tool("RADIUS", "surfcore.loc_radius_tool", "Click a curve: its radius of curvature there"),
    _locator_tool("DIAMETER", "surfcore.loc_diameter_tool", "Click a circle or arc: its diameter"),
    _locator_tool("ARCLEN", "surfcore.loc_arclen_tool",
                  "Click a curve: the parameter there and the arc length from the curve's start"),
    _locator_tool("CLOSEST", "surfcore.loc_closest_tool",
                  "Click a point, then a curve, surface or mesh: the closest point on it and the distance"),
    _locator_tool("ANNOTATE", "surfcore.loc_annotate_tool",
                  "Click a point, then the position of the note, and type the note: a leader to the text"),
    _locator_tool("DEVPT", "surfcore.loc_deviation_tool",
                  "Click the first curve at a point, then the second curve: the distance to its closest point"),
)
TOOL_KIND = {t.bl_idname: k for t, k in zip(TOOLS, ("DISTANCE", "ANGLE", "RADIUS", "DIAMETER", "ARCLEN", "CLOSEST",
                                                     "ANNOTATE", "DEVPT"))}


def prompt(context, idname):
    kind = TOOL_KIND.get(idname)
    if kind is None:
        return None
    pend = _pending(context)
    n = len(pend.get("pts", [])) if pend.get("kind") == kind else 0
    steps = {"DISTANCE": ["the first point", "the second point"], "ANGLE": ["the first point", "the corner", "the third point"],
             "RADIUS": ["a point on a curve"], "DIAMETER": ["a circle or arc"],
             "ARCLEN": ["a curve at the point to measure to"], "CLOSEST": ["the point to measure from", "a curve, surface or mesh"],
             "ANNOTATE": ["the point to note", "the position of the note"],
             "DEVPT": ["the first curve at the point to measure from", "the second curve"]}[kind]
    if kind == "DEVPT":
        n = 1 if pend.get("kind") == "DEVPT" and pend.get("base") else 0
        return f"Deviation: click {steps[n]}"
    if kind == "CLOSEST" and n == 1:
        return f"Closest Point: click {steps[1]} (Length: {_length_name(context)})"
    if kind in ON_CURVE:
        return f"{TITLE[kind]}: click {steps[0]}"
    return f"{TITLE[kind]}: click {steps[min(n, len(steps) - 1)]}   Alt: grid  Ctrl: point  Ctrl+Alt: curve"


def _length_name(context):
    return "Projected" if getattr(context.scene, "surfcore_closest_length", "TRUE") == "PROJECTED" else "True"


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


MINMAX_KINDS = (("MEAN", "Mean", "Mean curvature (k1 + k2) / 2"),
                ("GAUSSIAN", "Gaussian", "Gaussian curvature k1 k2"),
                ("PRINC_MIN", "Princ. Min", "The principal curvature of the smaller size"),
                ("PRINC_MAX", "Princ. Max", "The principal curvature of the larger size"))
MINMAX_TAG = "sc_minmax"


def _curvatures(Su, Sv, Suu, Suv, Svv):
    """Mean, Gaussian, principal min and principal max curvature (arrays) as Alias' Min/Max Curvature: signs
    from the normal S_u x S_v (a dome bulging along it is negative), Principal Min / Max the principal
    curvatures of the smaller / larger size (Alias 2027.1: a saddle with +0.002 and -0.01 has Min 0.002,
    Max -0.01)."""
    n = np.cross(Su, Sv)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    n = n / np.where(ln > 1e-300, ln, 1.0)
    E, F, G = (Su * Su).sum(-1), (Su * Sv).sum(-1), (Sv * Sv).sum(-1)
    L, M_, N = (Suu * n).sum(-1), (Suv * n).sum(-1), (Svv * n).sum(-1)
    den = E * G - F * F
    # a pole (a sphere's, a revolved surface's on its axis): S_u x S_v vanishes against the derivatives' size, and the curvatures from
    # its round-off came out as 1e13 .. 1e30 (Gaussian on a sphere R 50: -2.7e30 instead of 1/2500); such points are left out
    ok = (den > 0) & (ln[..., 0] > 1e-8 * (E + G)) & (ln[..., 0] > 1e-300)
    den = np.where(ok, den, 1.0)
    K = (L * N - M_ * M_) / den
    H = (E * N - 2 * F * M_ + G * L) / (2 * den)
    disc = np.sqrt(np.maximum(H * H - K, 0.0))
    k1, k2 = H + disc, H - disc
    small = np.abs(k1) < np.abs(k2)
    # equal sizes (a saddle's umbilic-like point, e.g. a Bezier dome's corner): Alias 2027.1 gave Principal Min
    # the sign of the normal curvature along S_u + S_v (seen at two corners of opposite twist)
    tie = np.abs(np.abs(k1) - np.abs(k2)) <= 1e-9 * np.maximum(np.abs(k1), np.abs(k2))
    kd = (L + 2 * M_ + N) / np.where(np.abs(E + 2 * F + G) > 1e-300, E + 2 * F + G, 1.0)
    small = np.where(tie, kd >= 0, small)
    return ok, np.stack([H, K, np.where(small, k1, k2), np.where(small, k2, k1)], -1)


def _exact_curvatures_many(S, uv):
    """Curvatures and points at many (u, v) from the surface's own derivatives."""
    sc = _sc()
    D = np.asarray([sc.surface_derivs(S, float(u), float(v), 2) for u, v in np.asarray(uv, float).tolist()],
                   dtype=object)
    g = lambda i, j: np.array([d[i][j] for d in D], float).reshape(-1, 3)
    return _curvatures(g(1, 0), g(0, 1), g(2, 0), g(1, 1), g(0, 2)), g(0, 0)


def exact_curvatures(S, u, v):
    """(mean, gaussian, principal min, principal max), point at (u, v) from the surface's own derivatives."""
    d = _sc().surface_derivs(S, float(u), float(v), 2)
    a = lambda i, j: np.asarray(d[i][j], float)
    ok, c = _curvatures(a(1, 0), a(0, 1), a(2, 0), a(1, 1), a(0, 2))
    return (tuple(float(x) for x in c) if ok else None), tuple(float(x) for x in d[0][0])


class _Grid:
    """A surface's domain, trim test and curvature sampler (min/max search)."""

    def __init__(self, S, loops, per_span=12):
        self.S = S
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        self.u0, self.u1, self.v0, self.v1 = ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]

        def axis(deg, kn):
            br = sorted(set(kn[deg:len(kn) - deg]))
            return np.unique(np.concatenate([np.linspace(a, b, per_span + 1)
                                             for a, b in zip(br[:-1], br[1:]) if b > a]))
        us, vs = axis(du, ku), axis(dv, kv)
        self.step = np.array([np.diff(us).min() if len(us) > 1 else 0.0, np.diff(vs).min() if len(vs) > 1 else 0.0])
        U, V = np.meshgrid(us, vs, indexing="ij")
        self.uv = np.stack([U.ravel(), V.ravel()], 1)
        self.inside = None
        if loops:
            from .importing import _inside_many
            self.inside = lambda q: _inside_many(q, loops)
            self.uv = self.uv[self.inside(self.uv)]

    def values(self, uv):
        """(ok, curvatures) at the (u, v)."""
        (ok, C), _P = _exact_curvatures_many(self.S, uv)
        return ok, C

    def refine(self, kind, sgn, start, val, rounds=24):
        """Shrinking pattern search from start for the least sgn * curvature[kind]."""
        best, step = np.array(start, float), self.step.copy()
        moves = np.array([(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b], float)
        for _ in range(rounds):
            cand = best + moves * step
            cand[:, 0] = np.clip(cand[:, 0], self.u0, self.u1)
            cand[:, 1] = np.clip(cand[:, 1], self.v0, self.v1)
            if self.inside is not None:
                cand = cand[self.inside(cand)]
            if len(cand):
                ok, C = self.values(cand)
                f = np.where(ok, sgn * C[:, kind], np.inf)
                j = int(np.argmin(f))
                if f[j] < val - 1e-12 * (abs(val) + 1e-300):
                    best, val = cand[j].copy(), f[j]
                    continue
            step = step / 2
        return best


def minmax_table(items, kind, keep=3):
    """Alias' Min/Max Curvature over surfaces [(name, world surface tuple, trim loops or None)] for one kind
    (index 0..3: mean, gaussian, principal min, principal max): {"min": (name, u, v, curvatures, point), "max":
    ...} with curvatures (mean, gaussian, principal min, principal max) in 1 / scene units (gaussian 1 / units^2).
    Every surface is sampled on a grid (12 steps per span); the best few samples are refined and evaluated
    from the surface's own derivatives."""
    grids, cands = [], {1.0: [], -1.0: []}
    for name, S, loops in items:
        g = _Grid(S, loops)
        if not len(g.uv):
            continue
        ok, C = g.values(g.uv)
        if not ok.any():
            continue
        gi = len(grids)
        grids.append((name, g))
        for sgn in (1.0, -1.0):
            f = np.where(ok, sgn * C[:, kind], np.inf)
            for j in np.argsort(f)[:keep]:
                if np.isfinite(f[j]):
                    cands[sgn].append((float(f[j]), gi, g.uv[j].copy()))
    best = {}
    for tag, sgn in (("min", 1.0), ("max", -1.0)):
        best[tag] = None
        for val, gi, uv in sorted(cands[sgn], key=lambda t: t[0])[:keep]:
            name, g = grids[gi]
            u, v = g.refine(kind, sgn, uv, val)
            c, p = exact_curvatures(g.S, u, v)
            if c is None:
                continue
            if best[tag] is None or sgn * c[kind] < sgn * best[tag][3][kind]:
                best[tag] = (name, float(u), float(v), c, p)
    return best


def _fmt_k(k_mm):
    """A curvature and its radius as Alias' table (6 decimals; radius 'infinity' at 0)."""
    r = "infinity" if abs(k_mm) < 1e-15 else f"{1.0 / k_mm:.6f}"
    return f"{k_mm:.6f}", r


class SURFCORE_OT_minmax_curvature(bpy.types.Operator):
    """Min/Max Curvature (Alias: Evaluate): where the surfaces' mean, Gaussian or principal curvature is least
    and greatest, MIN / MAX locators there and the table in the text 'Surfcore Min/Max Curvature'; picked
    curves: their largest and smallest radius"""
    bl_idname = "surfcore.minmax_curvature"
    bl_label = "Min/Max Curvature"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(
        name="Mode", default="ALL",
        items=(("ACTIVE", "Active", "The picked surfaces"),
               ("ALL", "All", "Every visible surface (Alias' default)")))
    kind: bpy.props.EnumProperty(name="Curvature", default="MEAN", items=[(k, l, d) for k, l, d in MINMAX_KINDS],
                                 description="The curvature searched (Alias: the window's tabs)")

    def draw(self, context):
        col = self.layout.column()
        col.row().prop(self, "mode", expand=True)
        col.row().prop(self, "kind", expand=True)

    def execute(self, context):
        from . import is_surface, surface_tuple
        from .curves import is_sc_curve
        from .curveedit import world
        from .importing import TRIM_KEY
        from .units import mm_per_unit
        mpu = mm_per_unit(context.scene)
        picked = [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]
        if self.mode == 'ALL':
            surfs = [o for o in context.view_layer.objects
                     if is_surface(o) and not o.get("sc_display") and o.visible_get()]
        else:
            surfs = [o for o in picked if is_surface(o)]
        curves = [o for o in picked if is_sc_curve(o)]
        if not surfs and not curves:
            self.report({'INFO'}, "Min/Max Curvature: no surfaces" + (" picked" if self.mode == 'ACTIVE' else ""))
            return {'CANCELLED'}
        for o in [o for o in context.scene.objects if o.get(MINMAX_TAG)]:      # Alias keeps one MIN / MAX pair
            bpy.data.objects.remove(o)
        lines = []
        for o in curves:
            crv = world(o)
            (kmax, umax), (kmin, umin) = curve_minmax(crv)
            for k, u, tag in ((kmax, umax, "max"), (kmin, umin, "min")):
                _k, p, c = curvature_at(crv, u)
                lab = f"{o.name} {tag}: " + (f"R = {1.0 / k * mpu:.4f} mm" if k > 1e-12 else "straight")
                loc = _new_locator(context, "RADIUS", {"pts": [list(p)] + ([list(c)] if c is not None else [])}, lab)
                loc[MINMAX_TAG] = True
                lines.append(lab)
        if surfs:
            items = []
            for o in surfs:
                loops = None
                if o.get(TRIM_KEY):
                    try:
                        loops = json.loads(o[TRIM_KEY]).get("loops") or None
                    except ValueError:
                        loops = None
                items.append((o.name, surface_tuple(o, world=True), loops))
            ki = [k for k, _l, _d in MINMAX_KINDS].index(self.kind)
            best = minmax_table(items, ki)
            per_mm = (1.0 / mpu, 1.0 / mpu ** 2, 1.0 / mpu, 1.0 / mpu)
            label = dict((k, l) for k, l, _d in MINMAX_KINDS)[self.kind]
            rows = [f"Min/Max Curvature ({label}, {'All' if self.mode == 'ALL' else 'Active'})", ""]
            for tag, title in (("min", "Minimum Curvature"), ("max", "Maximum Curvature")):
                b = best.get(tag)
                if b is None:
                    continue
                name, u, v, c, p = b
                rows += [title, f"  {name}   U {u:.6f}   V {v:.6f}", "                 Curvature        Radius"]
                for (_k, nm, _d), val, f in zip(MINMAX_KINDS, c, per_mm):
                    nm = {"Princ. Min": "Principal Min", "Princ. Max": "Principal Max"}.get(nm, nm)
                    kv, rv = _fmt_k(val * f)
                    rows.append(f"  {nm:<14} {kv:>14}   {rv:>16}")
                rows.append("")
                loc = _new_locator(context, "RADIUS", {"pts": [list(p)]}, tag.upper())
                loc[MINMAX_TAG] = True
                kv, _rv = _fmt_k(c[ki] * per_mm[ki])
                lines.append(f"{tag.upper()} {label} {kv} on {name} ({u:.6f}, {v:.6f})")
            txt = bpy.data.texts.get("Surfcore Min/Max Curvature") or bpy.data.texts.new("Surfcore Min/Max Curvature")
            txt.clear()
            txt.write("\n".join(rows) + "\n")
        self.report({'INFO'}, "; ".join(lines) if lines else "Min/Max Curvature: nothing found")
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


# Dunavant's 7-point rule on a triangle (exact to degree 5): barycentric points and weights (summing to 1)
_TRI7_A, _TRI7_B, _TRI7_C, _TRI7_D = 0.059715871789770, 0.470142064105115, 0.797426985353087, 0.101286507323456
_TRI7_P = np.array([(1 / 3, 1 / 3, 1 / 3), (_TRI7_A, _TRI7_B, _TRI7_B), (_TRI7_B, _TRI7_A, _TRI7_B),
                    (_TRI7_B, _TRI7_B, _TRI7_A), (_TRI7_C, _TRI7_D, _TRI7_D), (_TRI7_D, _TRI7_C, _TRI7_D),
                    (_TRI7_D, _TRI7_D, _TRI7_C)])
_TRI7_W = np.array([0.225] + [0.132394152788506] * 3 + [0.125939180544827] * 3)


def _quadrature(S, loops, gauss=8, steps=64):
    """(uv points, weights) over a surface's domain: Gauss-Legendre per span, or over its trim loops the 7-point
    rule on the triangles of its trimmed tessellation (in uv)."""
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    if loops:
        from .importing import trimmed_mesh
        _p, _n, tris, uvs = trimmed_mesh(S, loops, steps)
        UV, T = np.asarray(uvs, float), np.asarray(tris, int).reshape(-1, 3)
        A, B, C = UV[T[:, 0]], UV[T[:, 1]], UV[T[:, 2]]
        jac = 0.5 * np.abs((B - A)[:, 0] * (C - A)[:, 1] - (B - A)[:, 1] * (C - A)[:, 0])
        pts = (_TRI7_P[:, 0, None, None] * A[None] + _TRI7_P[:, 1, None, None] * B[None]
               + _TRI7_P[:, 2, None, None] * C[None])
        return pts.reshape(-1, 2), (_TRI7_W[:, None] * jac[None, :]).reshape(-1)
    g, gw = np.polynomial.legendre.leggauss(gauss)

    def axis(deg, kn):
        br = sorted(set(kn[deg:len(kn) - deg]))
        p = np.concatenate([(a + b) / 2 + (b - a) / 2 * g for a, b in zip(br[:-1], br[1:]) if b > a])
        w = np.concatenate([(b - a) / 2 * gw for a, b in zip(br[:-1], br[1:]) if b > a])
        return p, w
    pu, wu = axis(du, ku)
    pv, wv = axis(dv, kv)
    U, V = np.meshgrid(pu, pv, indexing="ij")
    return np.stack([U.ravel(), V.ravel()], 1), np.outer(wu, wv).ravel()


def surface_moments(S, loops, c):
    """Integrals over a world-space surface (its trim loops, if any) about the point c: area, int (S-c).N,
    int (S-c)((S-c).N) and int S dA (N = S_u x S_v, so dA = |N| du dv)."""
    sc = _sc()
    uv, w = _quadrature(S, loops)
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    hu = 1e-6 * ((ku[len(ku) - du - 1] - ku[du]) or 1.0)
    hv = 1e-6 * ((kv[len(kv) - dv - 1] - kv[dv]) or 1.0)
    n = len(uv)
    q = np.concatenate([uv, uv + (hu, 0), uv - (hu, 0), uv + (0, hv), uv - (0, hv)])
    P = np.asarray(sc.surface_eval(S, [tuple(x) for x in q.tolist()])[0], float)
    X, Su, Sv = P[:n], (P[n:2 * n] - P[2 * n:3 * n]) / (2 * hu), (P[3 * n:4 * n] - P[4 * n:]) / (2 * hv)
    N = np.cross(Su, Sv)
    dA = np.linalg.norm(N, axis=1)
    Q = X - np.asarray(c, float)
    QN = (Q * N).sum(1)
    return float(w @ dA), float(w @ QN), (w * QN) @ Q, (w * dA) @ X


def mass_properties(obs):
    """Mass Properties of surfaces as Alias 2027.1 (alias_check/MASS_PROPERTIES_2027.md): the area (trimmed), the
    volume (1/3) int (S - c).N dA and the centroid c + int (S - c)((S - c).N) dA / (4 V): the cones from c, the
    centre of the picked surfaces' CV bounding box, to the surfaces (for a closed shell its volume and centroid,
    wherever c is). World space, scene units. A flat set (no volume) gives the area centroid."""
    from . import surface_tuple
    from .importing import TRIM_KEY
    items = []
    for o in obs:
        S = surface_tuple(o, world=True)
        loops = None
        if o.get(TRIM_KEY):
            try:
                loops = json.loads(o[TRIM_KEY]).get("loops") or None
            except ValueError:
                loops = None
        items.append((o.name, S, loops))
    cv = np.concatenate([np.asarray(S[6], float).reshape(-1, 3) for _n, S, _l in items])
    c = (cv.min(0) + cv.max(0)) / 2
    area, vol3, mom, first, per = 0.0, 0.0, np.zeros(3), np.zeros(3), []
    for name, S, loops in items:
        a, v3, m, f1 = surface_moments(S, loops, c)
        area += a
        vol3 += v3
        mom += m
        first += f1
        per.append((name, a))
    vol = vol3 / 3.0
    size = float(np.linalg.norm(cv.max(0) - cv.min(0))) or 1.0
    if abs(vol) > 1e-9 * max(area, 1e-300) * size:
        cen = c + mom / (4.0 * vol)
    else:
        cen = first / area if area > 0 else c
    return {"area": area, "volume": vol, "centroid": tuple(float(x) for x in cen), "surfaces": per,
            "origin": tuple(float(x) for x in c)}


class SURFCORE_OT_mass_properties(bpy.types.Operator):
    """Mass Properties (Alias: Evaluate): length of picked curves; area (trimmed), volume and centroid of the
    picked surfaces as Alias (a closed shell: its volume and centroid)"""
    bl_idname = "surfcore.mass_properties"
    bl_label = "Mass Properties"
    bl_options = {'REGISTER'}

    def execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .curveedit import world
        from .units import mm_per_unit
        mpu = mm_per_unit(context.scene)
        obs = [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]
        if not obs:
            self.report({'INFO'}, "Mass Properties: pick curves or surfaces")
            return {'CANCELLED'}
        lines = []
        for o in obs:
            if is_sc_curve(o):
                lines.append(f"{o.name}: length {arc_length(world(o)) * mpu:.4f} mm")
        surfs = [o for o in obs if is_surface(o)]
        if surfs:
            r = mass_properties(surfs)
            for name, a in r["surfaces"]:
                lines.append(f"{name}: area {a * mpu * mpu:.4f} mm^2")
            c = r["centroid"]
            lines.append(f"Area {r['area'] * mpu * mpu:.4f} mm^2; Volume {r['volume'] * mpu ** 3:.4f} mm^3; "
                         f"Centroid ({c[0] * mpu:.4f}, {c[1] * mpu:.4f}, {c[2] * mpu:.4f}) mm")
        txt = bpy.data.texts.get("Surfcore Mass Properties") or bpy.data.texts.new("Surfcore Mass Properties")
        txt.clear()
        txt.write("\n".join(lines) + "\n")
        head = [ln for ln in lines if ln.startswith("Area ")] + [ln for ln in lines if not ln.startswith("Area ")]
        self.report({'INFO'}, "; ".join(head[:3]) + (" ... (text 'Surfcore Mass Properties')" if len(head) > 3 else ""))
        return {'FINISHED'}


def relabel(context, d):
    """The locator's value again after its points moved."""
    pts = [np.array(p, dtype=float) for p in d["pts"]]
    if d["kind"] == "DISTANCE":
        d["label"] = distance_label(context.scene, pts[1] - pts[0])
    elif d["kind"] == "ANGLE":
        u, w = pts[1] - pts[0], pts[2] - pts[0]
        if np.linalg.norm(u) > 0 and np.linalg.norm(w) > 0:
            d["label"] = angle_label(u, w)
    elif d["kind"] == "CLOSEST" and bpy.data.objects.get(d.get("on", "")) is not None:
        tgt = bpy.data.objects[d["on"]]
        try:
            p, dist = closest_on(tgt, pts[1])
        except (ValueError, RuntimeError):
            return d
        d["pts"][0] = list(p)
        d["label"] = closest_label(context.scene, dist)
    elif d["kind"] == "DEVPT" and bpy.data.objects.get(d.get("on", "")) is not None:
        ref = (d.get("refs") or [None])[0]
        base = bpy.data.objects.get(ref["obj"]) if ref else None
        if base is None:
            return d
        try:
            p, q, dist = deviation_at(base, ref["u"], bpy.data.objects[d["on"]])
        except (ValueError, RuntimeError):
            return d
        d["pts"] = [list(p), list(q)]
        d["label"] = f"Deviation {_fmt_len(context.scene, dist)}"
    return d


def _curve_param_under(context, crv, mouse):
    """Parameter of the point of curve crv nearest to the mouse on the screen, or None."""
    from .curveedit import world
    region, rv3d = context.region, context.region_data
    c = world(crv)
    sc = _sc()
    res = sc.curve_samples(c, 64, 0.0, 1.0, False)
    m = Vector(mouse)
    best, bd = None, None
    prev = None
    for u, p, _t in res:
        s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
        if s is None:
            prev = None
            continue
        if prev is not None:
            (u0, s0), ab = prev, s - prev[1]
            L2 = ab.length_squared
            f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - s0).dot(ab) / L2))
            dd = (s0 + ab * f - m).length
            if bd is None or dd < bd:
                best, bd = u0 + (u - u0) * f, dd
        prev = (u, s)
    return None if best is None else float(best)


class SURFCORE_OT_locator_drag(bpy.types.Operator):
    """Move Locator: drag a point of a locator, its value is measured again; a distance locator's dimension line
    moves beside its points (Alias' offset factor), the points stay"""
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
            if d["kind"] in ON_CURVE + ("DEVIATION", "CONTINUITY", "CURVATURE"):
                continue                                  # these belong to their geometry
            if d["kind"] == "DISTANCE" and len(d["pts"]) == 2:
                # Alias: Move Locator places the dimension line (its offset factor); the measured points stay
                dim = dimension_px(region, rv3d, d, context.scene)
                if dim is not None:
                    pa, pb, qa, qb = dim[:4]
                    dd = min(_seg_dist(mouse, qa, qb), _seg_dist(mouse, pa, pb))
                    if dd < bd:
                        best, bd = (ob, "OFFSET"), dd
                continue
            for i, p in enumerate(d["pts"]):
                if (d["kind"] in ("CLOSEST", "ANNOTATE") and i == 0 and len(d["pts"]) > 1) or (d["kind"] == "DEVPT" and i == 1):
                    continue                              # the closest point follows the measured point
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < bd:
                    best, bd = (ob, i), (s - mouse).length
        if best is None:
            self.report({'INFO'}, "Move Locator: drag a point of a distance, angle, closest-point, deviation "
                                  "or note locator")
            return {'CANCELLED'}
        self.ob, self.i = best
        self.d0 = json.loads(self.ob[LOC_KEY])
        if self.i == "OFFSET":
            self.dim = dimension_px(region, rv3d, self.d0, context.scene)
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        self.p0 = Vector(self.d0["pts"][self.i])
        self.m0, self.lock = tuple(mouse), {}
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from .curves import drag_point
        if event.type == 'MOUSEMOVE':
            region, rv3d = context.region, context.region_data
            mouse = (event.mouse_region_x, event.mouse_region_y)
            if self.i == "OFFSET":
                pa, pb, _qa, _qb, _t, n, px = self.dim
                off = (Vector(mouse) - (pa + pb) * 0.5).dot(n) * px
                d = json.loads(json.dumps(self.d0))
                d["offset"] = round(offset_factor(context.scene, off), 4)
                self.ob[LOC_KEY] = json.dumps(d)
                context.area.header_text_set(f"Move Locator: offset factor {d['offset']:.4f}")
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}
            p, _what = drag_point(context, region, rv3d, self.p0, self.m0, mouse, event.alt, event.ctrl, self.lock,
                                  exclude={self.ob.name})          # (its own old place is no point to snap to)
            d = json.loads(json.dumps(self.d0))
            if d["kind"] == "DEVPT":                          # Alias: the arrowhead slides along the first curve
                ref = (d.get("refs") or [None])[0]
                base = bpy.data.objects.get(ref["obj"]) if ref else None
                if base is None:
                    return {'RUNNING_MODAL'}
                u = _curve_param_under(context, base, mouse)
                if u is None:
                    return {'RUNNING_MODAL'}
                ref["u"] = u
            else:
                d["pts"][self.i] = [float(p[0]), float(p[1]), float(p[2])]
                if d.get("refs") and self.i < len(d["refs"]):
                    d["refs"][self.i] = None                  # dragged off: a free point now
            d = relabel(context, d)
            self.ob[LOC_KEY] = json.dumps(d)
            self.ob.location = d["pts"][0]
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.ob[LOC_KEY] = json.dumps(self.d0)
            if self.i != "OFFSET":
                self.ob.location = self.d0["pts"][0]
            context.area.header_text_set(None)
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


_proj_cache = {}


def _projected(ob, d, rv3d, scene):
    """A Projected Closest Point locator as an orthographic view shows it (Alias: the distance to the closest
    point on the planar version of the object): (data with that point, label); measured once per view."""
    v = tuple(round(float(x), 6) for x in rv3d.view_rotation.to_matrix().col[2])
    key = (ob.name, ob[LOC_KEY], v)
    hit = _proj_cache.get(key)
    if hit is None:
        tgt = bpy.data.objects.get(d.get("on", ""))
        if tgt is None:
            return d, d.get("label", "")
        try:
            p, dist = closest_on(tgt, d["pts"][1], view=np.array(v) / max(np.linalg.norm(v), 1e-12))
        except (ValueError, RuntimeError):
            return d, d.get("label", "")
        if len(_proj_cache) > 200:
            _proj_cache.clear()
        hit = _proj_cache[key] = ({**d, "pts": [list(p), d["pts"][1]]},
                                  closest_label(scene, dist, projected=True))
    return hit


def draw_locators():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    lines, labels, flat = [], [], ([], [])
    from .curveman import redrawn
    try:
        for ob in drawn_in_scene(ctx.scene, LOC_KEY):
            if not ob.visible_get():
                continue
            d = _parsed(ob)
            if d["kind"] in ("DEVIATION", "CONTINUITY", "CURVATURE"):
                if d["kind"] == "DEVIATION" and redrawn(d):
                    continue                    # (Fit Curve's end is being dragged)
                _draw_diagnostic(region, rv3d, d, flat, labels)
                continue
            label = d.get("label", "")
            if d["kind"] == "CLOSEST" and d.get("length") == "PROJECTED" and not rv3d.is_perspective:
                d, label = _projected(ob, d, rv3d, ctx.scene)
            pts = [view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p)) for p in d["pts"]]
            if any(p is None for p in pts):
                continue
            dim = (dimension_px(region, rv3d, d, ctx.scene) if d["kind"] == "DISTANCE" and len(pts) == 2
                   and d.get("offset") else None)
            if dim is not None:                           # Alias: the dimension line beside the points
                pa, pb, qa, qb, t, n, _px = dim
                s = 1.0 if (qa - pa).dot(n) >= 0 else -1.0
                lines += [tuple(pa), tuple(qa + n * s * 4), tuple(pb), tuple(qb + n * s * 4), tuple(qa), tuple(qb)]
                for q, u in ((qa, t), (qb, -t)):          # arrowheads pointing out to the witness lines
                    lines += [tuple(q), tuple(q + u * 8 + n * 3), tuple(q), tuple(q + u * 8 - n * 3)]
                pts = [qa, qb] + pts[2:]
            elif d["kind"] in ("DISTANCE", "CLOSEST", "RADIUS", "DIAMETER", "DEVPT", "ANNOTATE") and len(pts) == 2:
                lines += [tuple(pts[0]), tuple(pts[1])]
            elif d["kind"] == "ANGLE":
                lines += [tuple(pts[0]), tuple(pts[1]), tuple(pts[0]), tuple(pts[2])]
            for p in (dim[:2] if dim is not None else pts[:1]):
                r = 4.0
                lines += [(p.x - r, p.y), (p.x + r, p.y), (p.x, p.y - r), (p.x, p.y + r)]
            anchor = (pts[0] if len(pts) == 1 or d["kind"] == "ANGLE" else pts[1] if d["kind"] == "ANNOTATE"
                      else (pts[0] + pts[1]) * 0.5)
            labels.append((anchor, label))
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

CLASSES = (SURFCORE_OT_delete_locators, SURFCORE_OT_locator_click, SURFCORE_OT_locator_drag, SURFCORE_OT_minmax_curvature,
           SURFCORE_OT_mass_properties, SURFCORE_OT_locator_arclen_set)
_handle = None


def register():
    bpy.types.Scene.surfcore_closest_length = EnumProperty(
        name="Length", default="TRUE",
        items=[("TRUE", "True", "Closest Point shows the true distance in every view"),
               ("PROJECTED", "Projected", "True in perspective views; in an orthographic view the distance to the "
                                          "closest point of the object's projection in the view plane")],
        description="Closest Point: Alias' Length option")
    from .prompts import PICKS, prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c.bl_idname in PICKS else c)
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
    if hasattr(bpy.types.Scene, "surfcore_closest_length"):
        del bpy.types.Scene.surfcore_closest_length
