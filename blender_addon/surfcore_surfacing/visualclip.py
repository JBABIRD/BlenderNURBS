# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate > Visual Clip, after Alias 2027.

Alias' tool clip: "Lets you visually clip the wireframe and shaded model, leaving the sections visible." Its options
(Dynamic Section Control, alias_check/DIAGNOSTICS_2027.md; defaults from tool_option_defaults.json): Visual Clip off,
Flip off, Clip Offset off / 10 mm, Capping on; the section plane from Section Origin (Translate, Rotate).

Blender: every 3D view clips at a plane perpendicular to X, Y or Z through Position (RegionView3D clip planes, as
Alt+B's clipping region, in world space): the side beyond the plane (larger coordinate) is cut away, Flip keeps that
side instead. With Clip Offset on the cut lies Clip Offset further on, so a band behind the plane stays visible.
The sections of the visible surfaces at the cut are drawn on top (Capping; trims respected), so the cut outline stays
visible. Only the view changes, never the geometry.
"""
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

OUTSIDE = (0.0, 0.0, 0.0, 1.0)          # a plane every point is inside of (Blender keeps the side with a positive
                                        # plane value: a x + b y + c z + d > 0)
SECTION_COLOR = (1.0, 0.85, 0.1, 1.0)
_draw = {"handle": None, "lines": None, "key": None}


def clip_plane(axis, position, flip=False, offset=None):
    """(a, b, c, d) of the clip plane in world space: kept where a x + b y + c z + d > 0.
    position and offset in scene units; offset None: no clip offset."""
    k = "XYZ".index(axis)
    at = position + (offset or 0.0) * (-1.0 if flip else 1.0)
    n = [0.0, 0.0, 0.0]
    n[k] = 1.0 if flip else -1.0          # default: keep the side with the smaller coordinate
    return (n[0], n[1], n[2], -n[k] * at)


def ours(rv3d):
    return all(abs(a - b) < 1e-9 for a, b in zip(rv3d.clip_planes[1], OUTSIDE))


def keeps(plane, p):
    return plane[0] * p[0] + plane[1] * p[1] + plane[2] * p[2] + plane[3] > 0.0


def _plane_of_scene(scene):
    off = scene.surfcore_vclip_offset if scene.surfcore_vclip_use_offset else None
    return clip_plane(scene.surfcore_vclip_axis, scene.surfcore_vclip_position, scene.surfcore_vclip_flip, off)


def _views():
    wm = bpy.context.window_manager
    for w in wm.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                for sp in a.spaces:
                    if sp.type == 'VIEW_3D' and sp.region_3d is not None:
                        yield a, sp.region_3d


def apply(scene):
    """Put the clip planes into every 3D view (or take them away). Returns how many views."""
    n = 0
    on = bool(scene.surfcore_vclip)
    plane = _plane_of_scene(scene)
    for area, rv3d in _views():
        if on:
            rv3d.use_clip_planes = True
            rv3d.clip_planes = [plane] + [OUTSIDE] * 5
        elif rv3d.use_clip_planes and ours(rv3d):  # Alt+B clipping regions of the user stay
            rv3d.use_clip_planes = False
        area.tag_redraw()
        n += 1
    _draw["key"] = None                      # sections computed again
    return n


def section_lines(scene, plane=None, obs=None):
    """World polylines where the cut meets the visible surfaces (or `obs`), inside their trims."""
    from . import is_surface
    from .diagnose import face_of
    from .evaluate import _big_plane, clip_chain
    from .surfedit import sworld
    sc = sys_sc()
    axis = scene.surfcore_vclip_axis
    k = "XYZ".index(axis)
    plane = plane or _plane_of_scene(scene)
    at = -plane[3] / plane[k]
    out = []
    for o in (scene.objects if obs is None else obs):
        if not is_surface(o) or not o.visible_get():
            continue
        try:
            P = np.array(sworld(o)[6], dtype=float)
            lo, hi = P.min(axis=0), P.max(axis=0)
            if not lo[k] - 1e-9 <= at <= hi[k] + 1e-9:
                continue
            S, loops = face_of(o)
            for ch in sc.intersect_surfaces(S, _big_plane(k, at, lo, hi), 24):
                for pts in clip_chain(S, loops, ch):
                    if len(pts) >= 2:
                        out.append([tuple(map(float, p)) for p in pts])
        except (ValueError, RuntimeError, KeyError):
            continue
    return out


def sys_sc():
    import sys
    return sys.modules[__package__].sc


def _draw_sections():
    scene = bpy.context.scene
    if not getattr(scene, "surfcore_vclip", False) or not scene.surfcore_vclip_capping:
        return
    key = tuple(_plane_of_scene(scene))
    if _draw["lines"] is None or _draw["key"] != key:
        try:
            lines = section_lines(scene)
        except Exception as e:                       # never break drawing
            print(f"surfcore: visual clip sections: {e!r}")
            lines = []
        coords = []
        for pl in lines:
            for a, b in zip(pl[:-1], pl[1:]):
                coords += [a, b]
        _draw["lines"], _draw["key"] = coords, key
    if not _draw["lines"]:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINES', {"pos": _draw["lines"]})
    gpu.state.depth_test_set('NONE')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth", 2.5)
    shader.uniform_float("color", SECTION_COLOR)
    batch.draw(shader)


def invalidate(names=None):
    """Sections drawn again (a surface changed)."""
    _draw["key"] = None


def on_change(self, context):
    apply(context.scene)


class SURFCORE_OT_visual_clip(bpy.types.Operator):
    """Visual Clip (Alias: Evaluate): clip the wireframe and shaded model at a plane in every 3D view, leaving the
    sections visible; run again to turn it off"""
    bl_idname = "surfcore.visual_clip"
    bl_label = "Visual Clip"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[("TOGGLE", "Toggle", ""), ("ON", "On", ""), ("OFF", "Off", "")],
                         default="TOGGLE", options={'SKIP_SAVE'})

    def execute(self, context):
        scene = context.scene
        on = {"ON": True, "OFF": False}.get(self.action, not scene.surfcore_vclip)
        scene.surfcore_vclip = on                   # its update puts the planes into the views
        if on:
            from .units import mm_per_unit
            mm = mm_per_unit(scene)
            self.report({'INFO'}, f"Visual Clip on: cut at {scene.surfcore_vclip_axis} = "
                                  f"{scene.surfcore_vclip_position * mm:.4f} mm"
                                  + (", flipped" if scene.surfcore_vclip_flip else ""))
        else:
            self.report({'INFO'}, "Visual Clip off")
        return {'FINISHED'}


def draw_box(layout, context):
    sc_ = context.scene
    box = layout.box()
    col = box.column(align=True)
    col.prop(sc_, "surfcore_vclip", text="Visual Clip")
    sub = col.column(align=True)
    sub.active = sc_.surfcore_vclip
    sub.row(align=True).prop(sc_, "surfcore_vclip_axis", expand=True)
    sub.prop(sc_, "surfcore_vclip_position")
    sub.prop(sc_, "surfcore_vclip_flip")
    row = sub.row(align=True)
    row.prop(sc_, "surfcore_vclip_use_offset", text="Clip Offset")
    r2 = row.row(align=True)
    r2.active = sc_.surfcore_vclip_use_offset
    r2.prop(sc_, "surfcore_vclip_offset", text="")
    sub.prop(sc_, "surfcore_vclip_capping")


def register():
    from .units import real_length_property
    bpy.utils.register_class(SURFCORE_OT_visual_clip)
    S = bpy.types.Scene
    S.surfcore_vclip = BoolProperty(name="Visual Clip", default=False, update=on_change, options=set(),
                                    description="Alias: off. Clip the model at a plane in every 3D view")
    S.surfcore_vclip_axis = EnumProperty(name="Plane", items=[("X", "X", "a plane perpendicular to X"),
                                                              ("Y", "Y", "a plane perpendicular to Y"),
                                                              ("Z", "Z", "a plane perpendicular to Z")],
                                         default="X", update=on_change)
    S.surfcore_vclip_position = real_length_property("sc_vclip_position", 0.0, name="Position", update=on_change,
                                                     description="Alias' Section Origin: 0")
    S.surfcore_vclip_flip = BoolProperty(name="Flip", default=False, update=on_change,
                                         description="Alias: off. Keep the other side of the plane")
    S.surfcore_vclip_use_offset = BoolProperty(name="Use Clip Offset", default=False, update=on_change,
                                               description="Alias: off. Cut Clip Offset beyond the plane")
    S.surfcore_vclip_offset = real_length_property("sc_vclip_offset", 0.01, name="Clip Offset", update=on_change,
                                                   description="Alias: 10 mm")
    S.surfcore_vclip_capping = BoolProperty(name="Capping", default=True, update=on_change,
                                            description="Alias: on. Draw the sections at the cut")
    _draw["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw_sections, (), 'WINDOW', 'POST_VIEW')


def unregister():
    try:                                          # leave no view clipped
        for _a, rv3d in _views():
            if rv3d.use_clip_planes and ours(rv3d):
                rv3d.use_clip_planes = False
    except (AttributeError, ReferenceError):
        pass
    if _draw["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw["handle"], 'WINDOW')
        _draw["handle"] = None
    S = bpy.types.Scene
    for p in ("surfcore_vclip", "surfcore_vclip_axis", "surfcore_vclip_position", "surfcore_vclip_flip",
              "surfcore_vclip_use_offset", "surfcore_vclip_offset", "surfcore_vclip_capping"):
        if hasattr(S, p):
            delattr(S, p)
    bpy.utils.unregister_class(SURFCORE_OT_visual_clip)
