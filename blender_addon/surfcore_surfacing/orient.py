# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Edit > Set Geometric / Set Visual Surface Orientation, as Alias 2027.1 (alias_check/ORIENTATION_2027.md).

Alias' tool clips: Orient Geometric Normals "Orients the geometric surface normal away or toward the camera.
Left-click the surface to orient the normal towards the camera. Middle-click the surface to orient it away from the
camera." Orient Visual Normals "Orients surfaces toward or away from the camera without affecting its U and V
directions."

Geometric: when the clicked surface's geometric normal (du x dv) faces the wrong way at the clicked point, U and V are
exchanged (Alias swaps them; CV (0, 0) stays) and the surface is shown from its geometric side again; else nothing
changes, the visual flag included. Visual: only the flag (visual.py) changes; CVs, U and V stay.

While a tool runs every surface is shaded by the orientation it sets, as in Alias: blue toward the camera, the back in
red (geometric) or yellow (visual). The tool stays on for more clicks until Esc, Enter or a right click.
"""
import bpy
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
import numpy as np
from bpy.props import EnumProperty
from . import viewmath as view3d_utils
from .tips import tip

FRONT = (0.0, 0.59, 1.0)                                  # Alias' colours as factors of its grey shading
BACK = {"GEOMETRIC": (0.75, 0.27, 0.27), "VISUAL": (1.25, 1.25, 0.0)}


def faces_camera(ob, point, view_dir, kind="GEOMETRIC"):
    """Whether the surface's geometric (or visual) normal at the point closest to `point` faces against `view_dir`
    (toward the eye)."""
    import sys
    from .diagnose import face_of
    from .visual import opposite
    S, loops = face_of(ob)
    r = sys.modules[__package__].sc.face_closest_many(S, loops, [tuple(map(float, point))])[0]
    d = float(np.asarray(r[4], dtype=float) @ np.asarray(view_dir, dtype=float))
    return (d > 0.0) if kind == "VISUAL" and opposite(ob) else (d < 0.0)


def orient_at(ob, point, view_dir, toward=True, kind="GEOMETRIC"):
    """Orient the surface so that its normal (kind) at `point` faces toward (or away from) the eye looking along
    `view_dir`. Returns True when something changed."""
    if faces_camera(ob, point, view_dir, kind) == toward:
        return False
    if kind == "VISUAL":
        from .visual import opposite, set_opposite
        set_opposite(ob, not opposite(ob))
    else:
        from .surfedit import turn_geometry
        turn_geometry(ob, "SWAP_UV")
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


# --------------------------------------------------------------------------- the tools' shading

_shade = {"handle": None, "kind": "GEOMETRIC", "batches": {}, "shader": None}

_VERT = """
void main()
{
  vP = pos;
  vN = nrm;
  gl_Position = mvp * vec4(pos, 1.0);
  gl_Position.z -= 2e-4 * gl_Position.w;
}
"""
_FRAG = """
void main()
{
  vec3 toward = (eye.w > 0.5) ? normalize(eye.xyz - vP) : eye.xyz;
  float d = dot(normalize(vN), toward);
  float g = 0.25 + 0.3 * abs(d);
  vec3 c = min((d >= 0.0 ? front.rgb : back.rgb) * g, vec3(1.0));
  fragColor = vec4(pow(c, vec3(2.2)), 1.0);        // display values; the view is drawn in linear light
}
"""


def _shader():
    if _shade["shader"] is None:
        import gpu
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant('MAT4', "mvp")
        info.push_constant('VEC4', "eye")
        info.push_constant('VEC4', "front")
        info.push_constant('VEC4', "back")
        info.vertex_in(0, 'VEC3', "pos")
        info.vertex_in(1, 'VEC3', "nrm")
        out = gpu.types.GPUStageInterfaceInfo("surfcore_orient_iface")
        out.smooth('VEC3', "vP")
        out.smooth('VEC3', "vN")
        info.vertex_out(out)
        info.fragment_out(0, 'VEC4', "fragColor")
        info.vertex_source(_VERT)
        info.fragment_source(_FRAG)
        _shade["shader"] = gpu.shader.create_from_info(info)
    return _shade["shader"]


def shade_arrays(ob, kind):
    """(world points, normals of this orientation, triangles) of a surface's display mesh, or None."""
    from . import display_child
    from .visual import OPPOSITE
    disp = display_child(ob)
    if disp is None or disp.type != 'MESH' or not disp.visible_get() or not len(disp.data.polygons):
        return None
    me = disp.data
    n = len(me.vertices)
    a = me.attributes.get("custom_normal")
    if a is None or len(a.data) != n:
        return None
    P, N = np.empty(3 * n, np.float32), np.empty(3 * n, np.float32)
    me.vertices.foreach_get("co", P)
    a.data.foreach_get("vector", N)
    me.calc_loop_triangles()
    T = np.empty(3 * len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("vertices", T)
    M = np.array(disp.matrix_world, dtype=np.float64)
    P = P.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    N = N.reshape(-1, 3) @ np.linalg.inv(M[:3, :3])
    if np.linalg.det(M[:3, :3]) < 0.0:                    # a mirrored object: du x dv of the mirrored CVs
        N = -N
    if kind == "GEOMETRIC" and me.get(OPPOSITE):
        N = -N
    return P.astype(np.float32), N.astype(np.float32), T.reshape(-1, 3)


def _batch(ob):
    from gpu_extras.batch import batch_for_shader
    arr = shade_arrays(ob, _shade["kind"])
    if arr is None:
        _shade["batches"].pop(ob.name, None)
        return
    _shade["batches"][ob.name] = batch_for_shader(_shader(), 'TRIS', {"pos": arr[0], "nrm": arr[1]}, indices=arr[2])


def _draw_shade():
    import gpu
    rv3d = bpy.context.region_data
    if rv3d is None or not _shade["batches"]:
        return
    sh = _shader()
    inv = rv3d.view_matrix.inverted()
    eye = (*inv.translation, 1.0) if rv3d.is_perspective else (*inv.col[2][:3], 0.0)
    state = (gpu.state.depth_test_get(), gpu.state.depth_mask_get(), gpu.state.blend_get())
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.depth_mask_set(True)
    gpu.state.blend_set('NONE')
    try:
        sh.bind()
        sh.uniform_float("mvp", rv3d.perspective_matrix)
        sh.uniform_float("eye", eye)
        sh.uniform_float("front", (*FRONT, 1.0))
        sh.uniform_float("back", (*BACK[_shade["kind"]], 1.0))
        for b in _shade["batches"].values():
            b.draw(sh)
    finally:
        gpu.state.depth_test_set(state[0])
        gpu.state.depth_mask_set(state[1])
        gpu.state.blend_set(state[2])


def shade_on(context, kind):
    from . import is_surface
    shade_off()
    _shade["kind"] = kind
    for ob in context.visible_objects:
        if is_surface(ob) and not ob.get("sc_display"):
            _batch(ob)
    _shade["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw_shade, (), 'WINDOW', 'POST_VIEW')


def shade_objects(context, kind, obs):
    """The same shading on the surfaces `obs` only, drawn as one."""
    from gpu_extras.batch import batch_for_shader
    shade_off()
    _shade["kind"] = kind
    got, n, P, N, T = [a for a in (shade_arrays(o, kind) for o in obs) if a is not None], 0, [], [], []
    for p, nrm, t in got:
        P.append(p)
        N.append(nrm)
        T.append(t + n)
        n += len(p)
    if got:
        _shade["batches"]["*"] = batch_for_shader(_shader(), 'TRIS', {"pos": np.concatenate(P), "nrm": np.concatenate(N)}, indices=np.concatenate(T))
    _shade["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw_shade, (), 'WINDOW', 'POST_VIEW')


def shade_off():
    if _shade["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_shade["handle"], 'WINDOW')
        _shade["handle"] = None
    _shade["batches"].clear()


# --------------------------------------------------------------------------- the tool

class SURFCORE_OT_orient_normals(bpy.types.Operator):
    """Set Geometric / Visual Surface Orientation (Alias: Surface Edit): click a surface to turn its normal toward
    the camera, middle-click to turn it away; Esc, Enter or right click ends"""
    bl_idname = "surfcore.orient_normals"
    bl_label = "Set Surface Orientation"
    description = classmethod(tip)
    bl_options = {'REGISTER'}                  # one undo step per click (undo_push)
    kind: EnumProperty(name="Orientation", items=[
        ("GEOMETRIC", "Geometric", "The surface's own normal: U and V are exchanged to turn it"),
        ("VISUAL", "Visual", "The side that is shown: CVs, U and V stay")], default="GEOMETRIC")

    def _name(self):
        return "Set Geometric Surface Orientation" if self.kind == "GEOMETRIC" else "Set Visual Surface Orientation"

    def _status(self, context, text=None):
        back = "red" if self.kind == "GEOMETRIC" else "yellow"
        context.workspace.status_text_set(
            text or f"{self._name()}: click a surface to orient its normal toward the camera (blue), middle-click "
                    f"away from it ({back}) (Esc / Enter / right click: done)")

    def _end(self, context):
        from .prompts import _redraw_views
        shade_off()
        context.workspace.status_text_set(None)
        _redraw_views(context)

    def invoke(self, context, event):
        if not any(a.type == 'VIEW_3D' for a in context.window.screen.areas):
            self.report({'INFO'}, "Set Surface Orientation: needs a 3D view")
            return {'CANCELLED'}
        from .prompts import _redraw_views
        self.turned = 0
        self.stale = False
        shade_on(context, self.kind)
        _redraw_views(context)
        self._status(context)
        from .prompts import running
        running(self, self._end)                     # another tool chosen: ends as with Esc
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        self._end(context)

    def modal(self, context, event):
        from .prompts import _redraw_views, stopped, view_under_mouse
        if stopped(self):                            # another tool was chosen
            return {'FINISHED'} if self.turned else {'CANCELLED'}
        if self.stale and event.type == 'MOUSEMOVE':      # after a key that went to Blender (undo, hide ...)
            self.stale = False
            shade_on(context, self.kind)
            _redraw_views(context)
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._end(context)
            self.report({'INFO'}, f"{self._name()}: {self.turned} surface(s) turned round")
            return {'FINISHED'}
        if event.type in {'LEFTMOUSE', 'MIDDLEMOUSE'} and event.value == 'PRESS' and not (event.ctrl or event.alt):
            vm = view_under_mouse(context, event)   # not context.region: from the palette that is the sidebar
            if vm is None:
                return {'PASS_THROUGH'}
            hit = _hit(context, vm[1], vm[0])
            if hit is None:
                return {'RUNNING_MODAL'}
            ob, p, d = hit
            toward = event.type == 'LEFTMOUSE'
            if orient_at(ob, p, d, toward, self.kind):
                self.turned += 1
                _batch(ob)
                bpy.ops.ed.undo_push(message=self._name())
                _redraw_views(context)
            self._status(context, f"{ob.name}: normal {'toward' if toward else 'away from'} the camera"
                                  " (click more surfaces; Esc / Enter / right click: done)")
            return {'RUNNING_MODAL'}
        if event.type not in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'TIMER'} and event.value == 'RELEASE':
            self.stale = True
        return {'PASS_THROUGH'}

    def execute(self, context):                  # scripted call: nothing to click
        self.report({'INFO'}, "Set Surface Orientation: click surfaces in a 3D view")
        return {'CANCELLED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_orient_normals)


def unregister():
    shade_off()
    _shade["shader"] = None
    bpy.utils.unregister_class(SURFCORE_OT_orient_normals)
