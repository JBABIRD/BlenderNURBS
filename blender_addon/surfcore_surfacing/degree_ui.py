# SPDX-License-Identifier: GPL-3.0-or-later
"""Change the degree with the number keys, under the mouse.

With the CVs of a curve or surface displayed (Controls ON), hold the mouse
over the curve (or its hull) and press 1 to 9: the curve gets that degree. Over
a hull line of a surface, the surface gets that degree in the direction the
hull runs. Raising the degree keeps the geometry exactly (the maths core proves
it by measuring the deviation); lowering it cannot always, so the largest
deviation is reported and Ctrl+Z brings the original back.

When the mouse is over nothing of that kind, the key does what Blender normally
does with it.
"""
import json

from .nametable import objects_by_name
import bpy
from bpy.props import IntProperty
from . import viewmath as view3d_utils
from mathutils import Vector

RADIUS_PX = 20.0
KEYS = ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE")
_keymaps = []


def _screen(region, rv3d, p):
    return view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))


def _seg_dist(m, a, b):
    ab = b - a
    L2 = ab.length_squared
    f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - a).dot(ab) / L2))
    return (a + ab * f - m).length


def _polyline_dist(m, pts):
    best = float("inf")
    for k in range(len(pts) - 1):
        if pts[k] is not None and pts[k + 1] is not None:
            best = min(best, _seg_dist(m, pts[k], pts[k + 1]))
    if len(pts) == 1 and pts[0] is not None:
        best = (pts[0] - m).length
    return best


@objects_by_name()
def thing_under_mouse(context, mouse):
    """("curve", ob, None) or ("surface", ob, "u"/"v") for the nearest curve or hull with
    displayed controls, within the radius; None otherwise."""
    from . import cage_points, controls_on, is_surface, surf_def, to_world
    from .curves import _display_child, is_sc_curve
    region, rv3d = context.region, context.region_data
    m = Vector(mouse)
    radius = RADIUS_PX * context.preferences.system.ui_scale
    best, best_d = None, radius
    for ob in context.visible_objects:
        if ob.get("sc_display"):
            continue
        if is_sc_curve(ob) and controls_on(ob):
            hull = [_screen(region, rv3d, p) for p in to_world(ob, cage_points(ob))]
            d = _polyline_dist(m, hull)
            disp = _display_child(ob)
            if disp is not None and len(disp.data.vertices) > 1:
                M = disp.matrix_world
                d = min(d, _polyline_dist(m, [_screen(region, rv3d, M @ v.co) for v in disp.data.vertices]))
            if d < best_d:
                best, best_d = ("curve", ob, None), d
        elif is_surface(ob) and controls_on(ob):
            dd = surf_def(ob)
            nu, nv = dd["nu"], dd["nv"]
            pts = [_screen(region, rv3d, p) for p in to_world(ob, cage_points(ob))]
            for i in range(nu):
                d = _polyline_dist(m, [pts[i * nv + j] for j in range(nv)])      # hull running in v
                if d < best_d:
                    best, best_d = ("surface", ob, "v"), d
            for j in range(nv):
                d = _polyline_dist(m, [pts[i * nv + j] for i in range(nu)])      # hull running in u
                if d < best_d:
                    best, best_d = ("surface", ob, "u"), d
    return best


def write_surface(ob, s):
    """Store a new surface (local space) in its cage: definition, doubles, hull mesh."""
    from . import CONTROLS_KEY, CV_KEY, SURF_KEY, controls_on, hull_edges
    du, dv, ku, kv, nu, nv, pts, w = s
    show = controls_on(ob)
    sdef = {"du": du, "dv": dv, "ku": list(ku), "kv": list(kv), "nu": nu, "nv": nv}
    if w is not None:
        sdef["w"] = list(w)
    ob[SURF_KEY] = json.dumps(sdef)
    ob[CV_KEY] = [c for p in pts for c in p]
    ob[CONTROLS_KEY] = show
    me = ob.data
    if ob.mode == 'EDIT':
        from . import editbuild
        editbuild.write(ob, [tuple(p) for p in pts], nu, nv)
        return
    me.clear_geometry()
    if show:
        me.from_pydata([tuple(p) for p in pts], hull_edges(nu, nv), [])
    me.update()


class SURFCORE_OT_degree_under_mouse(bpy.types.Operator):
    """Give the curve, or the surface in the direction of the hull, under the mouse this degree.
    Raising keeps the shape exactly; lowering reports its largest deviation"""
    bl_idname = "surfcore.degree_under_mouse"
    bl_label = "Degree (under the mouse)"
    bl_options = {'REGISTER', 'UNDO'}

    degree: IntProperty(name="Degree", min=1, max=9, default=3)

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D' or context.region_data is None:
            return {'PASS_THROUGH'}
        hit = thing_under_mouse(context, (event.mouse_region_x, event.mouse_region_y))
        if hit is None:
            return {'PASS_THROUGH'}                 # Blender's own meaning of the key
        return self.apply(context, hit)

    def apply(self, context, hit):
        from . import is_surface, refresh, sc, surface_tuple
        from .curves import BUILD_PROP, curve_def, curve_tuple, write_curve
        kind, ob, direction = hit
        mode = context.mode
        pick_mode = context.scene.surfcore_pick_mode
        if mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            if kind == "curve":
                old = curve_def(ob)["degree"]
                new, dev = sc.curve_change_degree(curve_tuple(ob), self.degree)
                write_curve(ob, new)
                if context.scene.get(BUILD_PROP) == ob.name:
                    context.scene[BUILD_PROP] = ""          # a finished curve now, not one being placed
                what = f"{ob.name}: degree {old} -> {self.degree}"
            else:
                s = surface_tuple(ob)
                old = s[0] if direction == "u" else s[1]
                new, dev = sc.surface_change_degree(s, direction, self.degree)
                write_surface(ob, new)
                refresh(ob)
                what = f"{ob.name}: degree {direction.upper()} {old} -> {self.degree}"
        except ValueError as e:
            self.report({'WARNING'}, f"Degree {self.degree}: {e}")
            if mode != 'OBJECT' and pick_mode in {"CV", "HULL"}:
                bpy.ops.surfcore.pick_mode(mode=pick_mode)
            return {'CANCELLED'}
        if mode != 'OBJECT' and pick_mode in {"CV", "HULL"}:
            bpy.ops.surfcore.pick_mode(mode=pick_mode)
        if dev <= 1e-9:
            self.report({'INFO'}, f"{what}, shape unchanged (deviation {dev:.1e})")
        else:
            self.report({'WARNING'}, f"{what}, largest deviation {dev:.6g} (Ctrl+Z to undo)")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_degree_under_mouse)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for km_name in ("Object Mode", "Mesh"):
            km = kc.keymaps.new(name=km_name, space_type='EMPTY')
            for n, key in enumerate(KEYS, start=1):
                kmi = km.keymap_items.new("surfcore.degree_under_mouse", key, 'PRESS')
                kmi.properties.degree = n
                _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()
    bpy.utils.unregister_class(SURFCORE_OT_degree_under_mouse)
