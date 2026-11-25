# SPDX-License-Identifier: GPL-3.0-or-later
"""Blend Curve Edit (Alias Blend Curve Toolbox > edit): change a live blend curve after it is made.

    click a blend curve       its two blend points get handles (the white one is active)
    drag a blend point        it slides along its curve; the blend follows
    Shift+drag a blend point  the shape at that end: up = fuller, down = flatter (tangent scale)
    0 / 1 / 2 / 3             continuity of the active blend point: G0 / G1 / G2 / G3
    Enter                     done

The blend keeps its links (history): moving the input curves still updates it.
"""
import json
import math

import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

EDIT_PROP = "surfcore_blend_edit"         # scene: the blend being edited
ACTIVE_PROP = "surfcore_blend_edit_end"   # scene: 0 = side a, 1 = side b
LEVELS = ("G0", "G1", "G2", "G3")


def _root():
    from . import BLEND_KEY, make_or_update_blend, sc
    return BLEND_KEY, make_or_update_blend, sc


def edited(context):
    BLEND_KEY, _m, _sc = _root()
    name = context.scene.get(EDIT_PROP, "")
    ob = bpy.data.objects.get(name) if name else None
    return ob if ob is not None and BLEND_KEY in ob and ob.name in context.scene.objects else None


def _link(ob):
    BLEND_KEY, _m, _sc = _root()
    return json.loads(ob[BLEND_KEY])


def _update(ob, link):
    BLEND_KEY, make_or_update_blend, _sc = _root()
    import sys
    mod = sys.modules[__package__]
    mod._busy = True                     # the depsgraph handler skips its own updates meanwhile
    try:
        make_or_update_blend(ob, link)
    finally:
        mod._busy = False


def blend_points(ob):
    """World points of the two blend points (side a, side b)."""
    from . import curve_end_tuple
    _B, _m, sc = _root()
    link = _link(ob)
    out = []
    for side in ("a", "b"):
        src = bpy.data.objects.get(link[side])
        end = link["end_" + side]
        t = curve_end_tuple(src, end)
        frac = link.get("p" + side)
        if frac is None:
            frac = 1.0 if end == "end" else 0.0
        k = t[1]
        lo, hi = float(k[t[0]]), float(k[len(k) - t[0] - 1])
        out.append(tuple(map(float, sc.curve_eval(t, lo + (hi - lo) * frac, 0)[0])))
    return out


def _side_curve(ob, side):
    from . import curve_end_tuple
    link = _link(ob)
    return curve_end_tuple(bpy.data.objects.get(link[side]), link["end_" + side])


def _frac_under_mouse(context, crv, mouse):
    """Normalized parameter (0..1) of the point of `crv` nearest to the mouse on screen."""
    _B, _m, sc = _root()
    region, rv3d = context.region, context.region_data
    pts = sc.curve_polyline(crv, 64)
    m = Vector(mouse)
    best, bd = None, None
    for i in range(len(pts) - 1):
        a = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(pts[i]))
        b = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(pts[i + 1]))
        if a is None or b is None:
            continue
        ab = b - a
        L2 = ab.length_squared
        f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - a).dot(ab) / L2))
        d = (a + ab * f - m).length
        if bd is None or d < bd:
            bd, best = d, Vector(pts[i]).lerp(Vector(pts[i + 1]), f)
    if best is None:
        return None
    u, _q = sc.curve_closest(crv, tuple(best))
    k = crv[1]
    lo, hi = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
    return (u - lo) / (hi - lo) if hi > lo else 0.0


def _blend_under_mouse(context, mouse):
    BLEND_KEY, _m, sc = _root()
    region, rv3d = context.region, context.region_data
    m = Vector(mouse)
    best, bd = None, 20.0 * context.preferences.system.ui_scale
    for ob in context.visible_objects:
        if BLEND_KEY not in ob or ob.type != 'CURVE':
            continue
        sp = ob.data.splines[0]
        M = ob.matrix_world
        pts = [M @ Vector(p.co[:3]) for p in sp.points]
        try:
            from . import CV_KEY
            flat = list(ob[CV_KEY])
            pts = [M @ Vector(flat[i:i + 3]) for i in range(0, len(flat), 3)]
            deg = sp.order_u - 1
            crv = (deg, [0.0] * (deg + 1) + [1.0] * (deg + 1), [tuple(p) for p in pts], None)
            poly = [Vector(p) for p in sc.curve_polyline(crv, 32)]
        except (KeyError, ValueError):
            poly = pts
        for a, b in zip(poly, poly[1:]):
            sa = view3d_utils.location_3d_to_region_2d(region, rv3d, a)
            sb = view3d_utils.location_3d_to_region_2d(region, rv3d, b)
            if sa is None or sb is None:
                continue
            ab = sb - sa
            L2 = ab.length_squared
            f = 0.0 if L2 == 0 else max(0.0, min(1.0, (m - sa).dot(ab) / L2))
            d = (sa + ab * f - m).length
            if d < bd:
                best, bd = ob, d
    return best


class SURFCORE_OT_blend_edit_click(bpy.types.Operator):
    """Blend Curve Edit: click a blend curve, drag its blend points (Shift: shape)"""
    bl_idname = "surfcore.blend_edit_click"
    bl_label = "Edit Blend Point"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        region, rv3d = context.region, context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        ob = edited(context)
        near = None
        if ob is not None:
            best = 20.0 * context.preferences.system.ui_scale
            for i, p in enumerate(blend_points(ob)):
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
                if s is not None and (s - mouse).length < best:
                    near, best = i, (s - mouse).length
        if near is None:
            hit = _blend_under_mouse(context, mouse)
            if hit is None:
                self.report({'INFO'}, "Blend Curve Edit: click a blend curve")
                return {'CANCELLED'}
            context.scene[EDIT_PROP] = hit.name
            context.scene[ACTIVE_PROP] = 1
            for o in context.selected_objects:
                o.select_set(False)
            hit.select_set(True)
            context.view_layer.objects.active = hit
            return {'FINISHED'}
        context.scene[ACTIVE_PROP] = near
        self.ob, self.side = ob, ("a", "b")[near]
        self.link0 = _link(ob)
        self.crv = _side_curve(ob, self.side)
        self.shape = bool(event.shift)
        self.y0 = event.mouse_region_y
        self.t0 = float(self.link0.get("t" + self.side, 1.0))
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _apply(self, context, event):
        link = dict(self.link0)
        if self.shape:
            link["t" + self.side] = max(0.05, min(20.0, self.t0 * math.exp((event.mouse_region_y - self.y0) / 150.0)))
        else:
            f = _frac_under_mouse(context, self.crv, (event.mouse_region_x, event.mouse_region_y))
            if f is None:
                return
            link["p" + self.side] = min(max(f, 0.0), 1.0)
        try:
            _update(self.ob, link)
        except ValueError as e:
            context.area.header_text_set(f"Blend Curve Edit: {e}")
            return
        val = (f"shape {link['t' + self.side]:.2f}" if self.shape else
               f"at {link['p' + self.side]:.3f} of {link[self.side]}")
        context.area.header_text_set(f"Blend Curve Edit: blend point {self.side.upper()} {val}   "
                                     "Esc / right button: cancel")

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            self._apply(context, event)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            _update(self.ob, self.link0)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


class SURFCORE_OT_blend_edit_key(bpy.types.Operator):
    """Blend Curve Edit keys: continuity of the active blend point, or done"""
    bl_idname = "surfcore.blend_edit_key"
    bl_label = "Blend Point Continuity"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[("G0", "G0", ""), ("G1", "G1", ""), ("G2", "G2", ""), ("G3", "G3", ""),
                                ("DONE", "Done", "")], default="DONE")

    def execute(self, context):
        if self.action == "DONE":
            context.scene[EDIT_PROP] = ""
            return {'FINISHED'}
        ob = edited(context)
        if ob is None:
            return {'CANCELLED'}
        side = ("a", "b")[int(context.scene.get(ACTIVE_PROP, 1))]
        link = _link(ob)
        old = link["l" + side]
        link["l" + side] = self.action
        try:
            _update(ob, link)
        except ValueError as e:
            link["l" + side] = old
            self.report({'WARNING'}, f"Blend Curve Edit: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Blend point {side.upper()}: {self.action}")
        return {'FINISHED'}


class SURFCORE_TL_blend_edit(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.blend_edit_tool"
    bl_label = "Blend Curve Edit"
    bl_description = ("Click a blend curve, then drag its blend points along the curves. Shift+drag: shape. "
                      "0-3: continuity G0-G3. Enter: done")
    bl_icon = "ops.curve.draw"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.blend_edit_click", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
         ("surfcore.blend_edit_click", {"type": 'LEFTMOUSE', "value": 'PRESS', "shift": True}, None),
         ("surfcore.blend_edit_key", {"type": 'RET', "value": 'PRESS'}, {"properties": [("action", 'DONE')]}),
         ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
         ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)]
        + [("surfcore.blend_edit_key", {"type": key, "value": 'PRESS'}, {"properties": [("action", lvl)]})
           for keys, lvl in ((("ZERO", "NUMPAD_0"), "G0"), (("ONE", "NUMPAD_1"), "G1"),
                             (("TWO", "NUMPAD_2"), "G2"), (("THREE", "NUMPAD_3"), "G3")) for key in keys])


def prompt(context):
    ob = edited(context)
    if ob is None:
        return "Blend Curve Edit: click a blend curve"
    link = _link(ob)
    act = ("a", "b")[int(context.scene.get(ACTIVE_PROP, 1))]
    return (f"Blend Curve Edit ({ob.name}): A {link['la']} on {link['a']}, B {link['lb']} on {link['b']}; "
            f"active {act.upper()}   drag a blend point   Shift+drag: shape   0-3: G0-G3   Enter: done")


def draw_points():
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if rv3d is None:
        return
    try:
        tool = ctx.workspace.tools.from_space_view3d_mode(ctx.mode or 'OBJECT', create=False)
        if tool is None or tool.idname != "surfcore.blend_edit_tool":
            return
        ob = edited(ctx)
        if ob is None:
            return
        pts = blend_points(ob)
        act = int(ctx.scene.get(ACTIVE_PROP, 1))
    except (ReferenceError, ValueError, KeyError, AttributeError, TypeError):
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(2.0)
    r = 7.0
    for i, p in enumerate(pts):
        s = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
        if s is None:
            continue
        ring = []
        for k in range(16):
            a0, a1 = 2 * math.pi * k / 16, 2 * math.pi * (k + 1) / 16
            ring += [(s.x + r * math.cos(a0), s.y + r * math.sin(a0)), (s.x + r * math.cos(a1), s.y + r * math.sin(a1))]
        shader.uniform_float("color", (1.0, 1.0, 1.0, 1.0) if i == act else (0.3, 0.9, 0.6, 1.0))
        batch_for_shader(shader, 'LINES', {"pos": ring}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


CLASSES = (SURFCORE_OT_blend_edit_click, SURFCORE_OT_blend_edit_key)
_handle = None


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_tool(SURFCORE_TL_blend_edit, after={"surfcore.cos_tool"}, separator=False, group=False)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_points, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_blend_edit)
    except (RuntimeError, ValueError):
        pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


# --------------------------------------------------------------------------- Freeform Curve Blend

FF_PROP = "surfcore_ffblend_first"       # scene: JSON of the first pick {"curve", "frac"}


def _pick_on_curve(context, mouse):
    """(curve object, normalized parameter 0..1 of its whole length) under the mouse, or None."""
    from .curves import pick_curve
    from .curveedit import world, _norm_param
    hit = pick_curve(context, context.region, context.region_data, mouse)
    if hit is None:
        return None
    ob, u, _p = hit
    return ob, _norm_param(world(ob), u)


def ffblend_link(a, fa, b, fb, la="G1", lb="G1"):
    """Blend link between points of two curves: each side leaves its curve in the direction that faces
    the other point (Alias: Curve Flow alignment, Flip to reverse)."""
    from .curveedit import world
    _B, _m, sc = _root()
    ca, cb = world(a), world(b)

    def at(c, f):
        k = c[1]
        lo, hi = float(k[c[0]]), float(k[len(k) - c[0] - 1])
        d = sc.curve_eval(c, lo + (hi - lo) * f, 1)
        return np.array(d[0]), np.array(d[1])

    pa, ta = at(ca, fa)
    pb, tb = at(cb, fb)
    end_a = "end" if np.dot(ta, pb - pa) >= 0 else "start"      # leave a forwards or backwards
    end_b = "start" if np.dot(tb, pb - pa) >= 0 else "end"      # arrive along b's direction or against it
    # the blend point is given as a fraction of the end segment (blend_input); one-segment curves: the same
    return {"a": a.name, "end_a": end_a, "b": b.name, "end_b": end_b, "la": la, "lb": lb, "ta": 1.0, "tb": 1.0,
            "pa": float(fa), "pb": float(fb)}


class SURFCORE_OT_ffblend_click(bpy.types.Operator):
    """Freeform Curve Blend: click a point on the first curve, then on the second; a G1 blend joins them"""
    bl_idname = "surfcore.ffblend_click"
    bl_label = "Freeform Curve Blend"
    bl_options = {'REGISTER', 'UNDO'}
    continuity_a: EnumProperty(name="Side 1 Continuity", items=[(l, l, "") for l in LEVELS], default="G1")
    continuity_b: EnumProperty(name="Side 2 Continuity", items=[(l, l, "") for l in LEVELS], default="G1")
    # the picks, kept so that the options window can re-run the tool
    a: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    b: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    fa: bpy.props.FloatProperty(options={'HIDDEN', 'SKIP_SAVE'})
    fb: bpy.props.FloatProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        hit = _pick_on_curve(context, (event.mouse_region_x, event.mouse_region_y))
        if hit is None:
            self.report({'INFO'}, "Freeform Curve Blend: click a point on a curve")
            return {'CANCELLED'}
        first = context.scene.get(FF_PROP, "")
        if not first:
            context.scene[FF_PROP] = json.dumps({"curve": hit[0].name, "frac": hit[1]})
            self.report({'INFO'}, f"Freeform Curve Blend: side 1 on {hit[0].name}; click the second curve")
            return {'FINISHED'}
        f = json.loads(first)
        context.scene[FF_PROP] = ""
        a = bpy.data.objects.get(f["curve"])
        if a is None or a == hit[0]:
            self.report({'WARNING'}, "Freeform Curve Blend: pick two different curves")
            return {'CANCELLED'}
        self.a, self.fa, self.b, self.fb = a.name, f["frac"], hit[0].name, hit[1]
        return self.execute(context)

    def execute(self, context):
        BLEND_KEY, make_or_update_blend, _sc = _root()
        context.scene[FF_PROP] = ""                 # a re-run from the options window restores the first pick
        a, b = bpy.data.objects.get(self.a), bpy.data.objects.get(self.b)
        if a is None or b is None:
            return {'CANCELLED'}
        link = ffblend_link(a, self.fa, b, self.fb, self.continuity_a, self.continuity_b)
        import sys
        mod = sys.modules[__package__]
        mod._busy = True
        try:
            bl = make_or_update_blend(None, link)
        except ValueError as e:
            self.report({'WARNING'}, f"Freeform Curve Blend: {e}")
            return {'CANCELLED'}
        finally:
            mod._busy = False
        for o in context.selected_objects:
            o.select_set(False)
        bl.select_set(True)
        context.view_layer.objects.active = bl
        self.report({'INFO'}, f"Freeform Curve Blend {a.name} -> {b.name}: {bl.get('sc_report', '')} "
                              "(Blend Curve Edit moves the blend points)")
        return {'FINISHED'}


class SURFCORE_TL_ffblend(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.ffblend_tool"
    bl_label = "Freeform Curve Blend"
    bl_description = "Click a point on one curve, then on another: a blend curve joins them (Alias: G1 Tangent)"
    bl_icon = "ops.curve.draw"
    bl_widget = None
    bl_keymap = (
        ("surfcore.ffblend_click", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None),
    )


def ff_prompt(context):
    first = context.scene.get(FF_PROP, "")
    if first:
        return f"Freeform Curve Blend: side 1 on {json.loads(first)['curve']}; click a point on the second curve"
    return "Freeform Curve Blend: click a point on the first curve"


_reg_ff = (SURFCORE_OT_ffblend_click,)
_orig_register, _orig_unregister = register, unregister


def register():
    _orig_register()
    for c in _reg_ff:
        bpy.utils.register_class(c)
    bpy.utils.register_tool(SURFCORE_TL_ffblend, after={"surfcore.blend_edit_tool"}, separator=False, group=False)


def unregister():
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_ffblend)
    except (RuntimeError, ValueError):
        pass
    for c in reversed(_reg_ff):
        bpy.utils.unregister_class(c)
    _orig_unregister()
