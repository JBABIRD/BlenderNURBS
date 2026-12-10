# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Edit > Set Geometric / Set Visual Surface Orientation, after Alias 2027.

Alias' tool clips: Orient Geometric Normals "Orients the geometric surface normal away or toward the camera.
Left-click the surface to orient the normal towards the camera. Middle-click the surface to orient it away from the
camera." Orient Visual Normals "Orients surfaces toward or away from the camera without affecting its U and V
directions."

Surfcore has no separate visual orientation (orientation.py): both tools turn the clicked surface round (Reverse
Orientation, U reversed, trims kept) when its normal at the clicked point faces the wrong way, and leave it as it is
otherwise. The tool stays on for more clicks until Esc, Enter or a right click.
"""
import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
import numpy as np
from bpy.props import EnumProperty
from bpy_extras import view3d_utils


def faces_camera(ob, point, view_dir):
    """Whether the surface's normal at the point closest to `point` faces against `view_dir` (toward the eye)."""
    import sys
    from .diagnose import face_of
    S, loops = face_of(ob)
    r = sys.modules[__package__].sc.face_closest_many(S, loops, [tuple(map(float, point))])[0]
    n = np.asarray(r[4], dtype=float)
    return float(n @ np.asarray(view_dir, dtype=float)) < 0.0


def orient_at(ob, point, view_dir, toward=True):
    """Turn the surface round if needed so its normal at `point` faces toward (or away from) the eye looking along
    `view_dir`. Returns True when it was turned."""
    from .surfedit import reverse_surface
    if faces_camera(ob, point, view_dir) == toward:
        return False
    reverse_surface(ob)
    return True


def _hit(context, mouse, view=None):
    from . import is_surface
    region, rv3d = view if view is not None else (context.region, context.region_data)
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    hit, loc, _n, _i, ob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), origin, direction)
    if not hit:
        return None
    ob = ob.original if hasattr(ob, "original") else ob
    owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
    return (owner, tuple(loc), tuple(direction)) if is_surface(owner) else None


class SURFCORE_OT_orient_normals(bpy.types.Operator):
    """Set Geometric / Visual Surface Orientation (Alias: Surface Edit): click a surface to turn its normal toward
    the camera, middle-click to turn it away; Esc, Enter or right click ends"""
    bl_idname = "surfcore.orient_normals"
    bl_label = "Set Surface Orientation"
    bl_options = {'REGISTER'}                  # one undo step per click (undo_push)
    kind: EnumProperty(name="Orientation", items=[("GEOMETRIC", "Geometric", "the surface's normal (U reversed)"),
                                                  ("VISUAL", "Visual", "as Geometric in Surfcore")],
                       default="GEOMETRIC")

    def _status(self, context, text=None):
        name = "Set Geometric Surface Orientation" if self.kind == "GEOMETRIC" else "Set Visual Surface Orientation"
        context.workspace.status_text_set(
            text or f"{name}: click a surface to orient its normal toward the camera, middle-click away from it "
                    "(Esc / Enter / right click: done)")

    def invoke(self, context, event):
        if not any(a.type == 'VIEW_3D' for a in context.window.screen.areas):
            self.report({'INFO'}, "Set Surface Orientation: needs a 3D view")
            return {'CANCELLED'}
        self.turned = 0
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER', 'RIGHTMOUSE'} and event.value == 'PRESS':
            context.workspace.status_text_set(None)
            self.report({'INFO'}, f"Set Surface Orientation: {self.turned} surface(s) turned round")
            return {'FINISHED'}
        if event.type in {'LEFTMOUSE', 'MIDDLEMOUSE'} and event.value == 'PRESS' and not (event.ctrl or event.alt):
            from .prompts import view_under_mouse
            vm = view_under_mouse(context, event)   # not context.region: from the palette that is the sidebar
            if vm is None:
                return {'PASS_THROUGH'}
            hit = _hit(context, vm[1], vm[0])
            if hit is None:
                return {'RUNNING_MODAL'}
            ob, p, d = hit
            toward = event.type == 'LEFTMOUSE'
            if orient_at(ob, p, d, toward):
                self.turned += 1
                bpy.ops.ed.undo_push(message="Set Surface Orientation")
            self._status(context, f"{ob.name}: normal {'toward' if toward else 'away from'} the camera"
                                  " (click more surfaces; Esc / Enter / right click: done)")
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def execute(self, context):                  # scripted call: nothing to click
        self.report({'INFO'}, "Set Surface Orientation: click surfaces in a 3D view")
        return {'CANCELLED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_orient_normals)


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_orient_normals)
