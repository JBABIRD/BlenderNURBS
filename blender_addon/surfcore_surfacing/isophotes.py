# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Isophotes, as in Alias 2027 (alias_check/ISOPHOTES_2027.md).

Thin lines of equal brightness for a light vector: with s = Count * (n . v + 1) / 2 (n the surface
normal, v the vector), a line runs where s is a half-integer, i.e. at n . v = -1 + (2k + 1) / Count
(Count 8: +-0.125, +-0.375, +-0.625, +-0.875). A line is Thickness wide in s (Thickness x the spacing of
the lines); Sharpness is the part of its half-width that fades out, as (1 - x)^2 (0: hard edges). Between
the lines the surface shows the Base Color, lit. All measured in Alias on cylinders and a sphere.

Drawn per pixel by a material on the displayed surfaces (shown in Material Preview, which is switched on
while the shade is on and switched back afterwards): that gives the band width and the soft edges. As
Alias draws a line at least one pixel wide even where it is thinner, the line centres are also traced on
the displayed triangles (where n . v crosses a line value; the exact surface normals are stored on the
display) and drawn as 1-pixel lines in the stripe colour.
"""
import json

import bpy

MAT_NAME = "Surfcore Isophotes"
VIEW_KEY = "sc_iso_view"


def line_darkness(ndotv, count=8, thickness=0.01, sharpness=0.5):
    """How much of the stripe colour a point with n . v = ndotv gets (0 .. 1), Alias' rule (numpy-friendly)."""
    import numpy as np
    s = count * (np.asarray(ndotv, dtype=np.float64) + 1.0) / 2.0
    d = np.abs(s - np.floor(s) - 0.5)
    h = thickness / 2.0
    core = h * (1.0 - sharpness)
    soft = np.clip(1.0 - (d - core) / max(h - core, 1e-9), 0.0, 1.0) ** 2
    return np.where(d <= core, 1.0, np.where(d >= h, 0.0, soft))


def line_values(count=8):
    """The n . v values of the lines."""
    return [-1.0 + (2 * k + 1) / count for k in range(count)]


# --------------------------------------------------------------------------- the material

def _node(nt, kind, **kw):
    n = nt.nodes.new(kind)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def _math(nt, op, a=None, b=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, x in enumerate((a, b)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = float(x)
        else:
            nt.links.new(x, n.inputs[i])
    return n.outputs[0]


def material(scene):
    """The Isophotes material, (re)built with the scene's settings."""
    mat = bpy.data.materials.get(MAT_NAME) or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    count = float(scene.surfcore_iso_count)
    h = scene.surfcore_iso_thickness / 2.0
    core = h * (1.0 - scene.surfcore_iso_sharpness)
    geo = _node(nt, "ShaderNodeNewGeometry")
    if scene.surfcore_iso_camera:
        vec = geo.outputs["Incoming"]                       # towards the viewer: lines move as the view turns
    else:
        v = _node(nt, "ShaderNodeCombineXYZ")
        x, y, z = scene.surfcore_iso_vector
        n = (x * x + y * y + z * z) ** 0.5 or 1.0
        v.inputs[0].default_value, v.inputs[1].default_value, v.inputs[2].default_value = x / n, y / n, z / n
        vec = v.outputs[0]
    dot = _node(nt, "ShaderNodeVectorMath", operation='DOT_PRODUCT')
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(vec, dot.inputs[1])
    s = _math(nt, 'MULTIPLY_ADD', dot.outputs["Value"], count / 2.0)       # count/2 * ndv + count/2
    s.node.inputs[2].default_value = count / 2.0
    f = _math(nt, 'FRACT', s)
    d = _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', f, 0.5))
    # x = clamp(1 - (d - core) / (h - core)); darkness = x^2 (d <= core gives x >= 1 -> 1)
    t = _math(nt, 'DIVIDE', _math(nt, 'SUBTRACT', d, core), max(h - core, 1e-9))
    x = _math(nt, 'SUBTRACT', 1.0, t)
    x.node.use_clamp = True
    dark = _math(nt, 'POWER', x, 2.0)
    mix = _node(nt, "ShaderNodeMix", data_type='RGBA')
    sock = {(x.name, x.type): x for x in mix.inputs if x.enabled}        # the colour sockets (several share names)
    sock[("A", 'RGBA')].default_value = (*scene.surfcore_iso_base, 1.0)
    sock[("B", 'RGBA')].default_value = (*scene.surfcore_iso_stripe, 1.0)
    nt.links.new(dark, sock[("Factor", 'VALUE')])
    res = next(x for x in mix.outputs if x.enabled and x.type == 'RGBA')
    bsdf = _node(nt, "ShaderNodeBsdfDiffuse")
    nt.links.new(res, bsdf.inputs["Color"])
    out = _node(nt, "ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    return mat


# --------------------------------------------------------------------------- applying it

def active(scene):
    return getattr(scene, "surfcore_iso_eval", False)


def _displays(scene):
    from . import DISPLAY_KEY
    return [o for o in scene.objects if o.get(DISPLAY_KEY) and o.type == 'MESH']


def apply(scene):
    mat = material(scene)
    for ob in _displays(scene):
        me = ob.data
        if len(me.materials) != 1 or me.materials[0] is not mat:
            me.materials.clear()
            me.materials.append(mat)


def remove(scene):
    from . import cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in _displays(scene):
        me = ob.data
        if any(m is not None and m.name == MAT_NAME for m in me.materials):
            me.materials.clear()
            me.materials.append(cadio.display_material_for(ob, zebra))


def refresh_object(ob):
    """After a display was rebuilt or made: give it the Isophotes material while the shade is on."""
    from . import display_child
    scene = bpy.context.scene
    if not active(scene):
        return
    disp = display_child(ob) if not ob.get("sc_display") else ob
    if disp is None or disp.type != 'MESH':
        return
    mat = bpy.data.materials.get(MAT_NAME) or material(scene)
    if len(disp.data.materials) != 1 or disp.data.materials[0] is not mat:
        disp.data.materials.clear()
        disp.data.materials.append(mat)


def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def _set_views(scene, on):
    """Material Preview while the shade is on (the lines are drawn by a material), the old shading after."""
    if on:
        saved = {}
        for area, sp in _views():
            saved[str(area.as_pointer())] = sp.shading.type
            if sp.shading.type in ('SOLID', 'WIREFRAME'):
                sp.shading.type = 'MATERIAL'
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
    else:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
        for area, sp in _views():
            old = saved.get(str(area.as_pointer()))
            if old is not None:
                try:
                    sp.shading.type = old
                except TypeError:
                    pass
        if VIEW_KEY in scene:
            del scene[VIEW_KEY]


def on_toggle(self, context):
    scene = context.scene
    if active(scene):
        from . import shades_off
        shades_off(scene, "surfcore_iso_eval")            # one diagnostic shade at a time, as Alias
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def on_settings(self, context):
    if active(context.scene):
        apply(context.scene)


class SURFCORE_OT_iso_vector(bpy.types.Operator):
    """Set the light vector of the Isophotes (X / Y / Z, as Alias' buttons)"""
    bl_idname = "surfcore.iso_vector"
    bl_label = "Isophote Vector"
    bl_options = {'REGISTER', 'UNDO'}
    axis: bpy.props.EnumProperty(items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")], default="Z")

    def execute(self, context):
        context.scene.surfcore_iso_vector = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[self.axis]
        return {'FINISHED'}


PROPS = ("surfcore_iso_eval", "surfcore_iso_base", "surfcore_iso_stripe", "surfcore_iso_count", "surfcore_iso_thickness",
         "surfcore_iso_sharpness", "surfcore_iso_camera", "surfcore_iso_vector")


def register():
    bpy.utils.register_class(SURFCORE_OT_iso_vector)
    S = bpy.types.Scene
    S.surfcore_iso_eval = bpy.props.BoolProperty(
        name="Isophotes", default=False, update=on_toggle,
        description="Diagnostic Shade > Isophotes (Alias): thin lines of equal brightness for a light vector, to find "
                    "discontinuities across surfaces (shown in Material Preview)")
    S.surfcore_iso_base = bpy.props.FloatVectorProperty(name="Base Color", subtype='COLOR', size=3, min=0.0, max=1.0,
                                                        default=(1.0, 1.0, 1.0), update=on_settings)
    S.surfcore_iso_stripe = bpy.props.FloatVectorProperty(name="Stripe Color", subtype='COLOR', size=3, min=0.0,
                                                          max=1.0, default=(0.0, 0.0, 0.0), update=on_settings)
    S.surfcore_iso_count = bpy.props.IntProperty(name="Count", default=8, min=1, max=200, update=on_settings,
                                                 description="Number of isophote lines (Alias default 8)")
    S.surfcore_iso_thickness = bpy.props.FloatProperty(
        name="Thickness", default=0.01, min=0.0, max=1.0, precision=4, step=0.1, update=on_settings,
        description="Width of the lines as a part of their spacing (Alias default 0.01)")
    S.surfcore_iso_sharpness = bpy.props.FloatProperty(
        name="Sharpness", default=0.5, min=0.0, max=1.0, update=on_settings,
        description="Part of the lines that fades out; increasing it blurs the line edges (Alias default 0.5)")
    S.surfcore_iso_camera = bpy.props.BoolProperty(
        name="Use Camera View Vector", default=False, update=on_settings,
        description="The view direction is the light vector, so the lines move over the model as the view turns")
    S.surfcore_iso_vector = bpy.props.FloatVectorProperty(name="Vector", size=3, default=(0.0, 0.0, 1.0),
                                                          update=on_settings)
    global _handle
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_lines, (), 'WINDOW', 'POST_VIEW')


# --------------------------------------------------------------------------- the line centres, 1 pixel wide

def contour_segments(co, nrm, tris, vec, values):
    """Segments (k, 2, 3) where n . vec crosses each value on the triangles; co, nrm (n, 3) world
    positions and unit normals, tris (m, 3) vertex indices."""
    import numpy as np
    f = nrm @ np.asarray(vec, dtype=np.float64)
    out = []
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    edges = ((a, b), (b, c), (c, a))
    for val in values:
        g = f - val
        pts, hit = [], []
        for i, j in edges:
            gi, gj = g[i], g[j]
            cross = (gi * gj) < 0.0
            t = np.where(cross, gi / np.where(cross, gi - gj, 1.0), 0.0)
            pts.append(co[i] + (co[j] - co[i]) * t[:, None])
            hit.append(cross)
        pts, hit = np.stack(pts, 1), np.stack(hit, 1)          # (m, 3 edges, 3), (m, 3)
        two = hit.sum(1) == 2
        if not two.any():
            continue
        p, h = pts[two], hit[two]
        first = np.argmax(h, 1)
        last = 2 - np.argmax(h[:, ::-1], 1)
        idx = np.arange(len(p))
        out.append(np.stack([p[idx, first], p[idx, last]], 1))
    return np.concatenate(out) if out else np.zeros((0, 2, 3))


_cache = {}


def _object_segments(ob, vec, values):
    import numpy as np
    me = ob.data
    mw = ob.matrix_world
    key = (ob.name, len(me.vertices), len(me.loop_triangles), tuple(round(x, 9) for x in vec), tuple(values),
           tuple(tuple(r) for r in mw), me.vertices[0].co.to_tuple(9) if len(me.vertices) else None, me.get("sc_opposite"),
           me.get("sc_made_from"))                         # (changes with every CV, see display_signature)
    hit = _cache.get(ob.name)
    if hit is not None and hit[0] == key:
        return hit[1]
    me.calc_loop_triangles()
    n = len(me.vertices)
    co = np.empty(3 * n)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    vn = np.zeros((n, 3))
    if len(me.loops):
        cn = np.empty(3 * len(me.loops))
        me.corner_normals.foreach_get("vector", cn)
        lv = np.empty(len(me.loops), dtype=np.int64)
        me.loops.foreach_get("vertex_index", lv)
        vn[lv] = cn.reshape(-1, 3)
    tris = np.empty(3 * len(me.loop_triangles), dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", tris)
    tris = tris.reshape(-1, 3)
    m = np.array(mw)
    cw = co @ m[:3, :3].T + m[:3, 3]
    nw = vn @ np.linalg.inv(m[:3, :3])                      # normals: inverse transpose
    nw /= np.maximum(np.linalg.norm(nw, axis=1), 1e-12)[:, None]
    seg = contour_segments(cw, nw, tris, vec, values)
    _cache[ob.name] = (key, seg)
    return seg


def draw_lines():
    import numpy as np
    ctx = bpy.context
    scene = ctx.scene
    if not active(scene) or ctx.region_data is None:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    rv3d = ctx.region_data
    vi = rv3d.view_matrix.inverted()
    view_dir = np.array(vi.col[2][:3])                          # towards the viewer
    if scene.surfcore_iso_camera:
        vec = tuple(view_dir)
    else:
        v = np.array(scene.surfcore_iso_vector, dtype=np.float64)
        vec = tuple(v / (np.linalg.norm(v) or 1.0))
    values = line_values(scene.surfcore_iso_count)
    segs = []
    for ob in _displays(scene):
        if not ob.visible_get() or not len(ob.data.vertices):
            continue
        seg = _object_segments(ob, vec, values)
        if len(seg):
            segs.append(seg.reshape(-1, 3))
    if not segs:
        return
    pts = np.concatenate(segs)
    # lift towards the viewer so the lines are not hidden in the surface they lie on
    eps = 0.0015 * rv3d.view_distance
    if rv3d.is_perspective:
        eye = np.array(vi.translation)
        d = eye - pts
        pts = pts + d / np.maximum(np.linalg.norm(d, axis=1), 1e-12)[:, None] * eps
    else:
        pts = pts + view_dir * eps
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = batch_for_shader(sh, 'LINES', {"pos": [tuple(p) for p in pts]})
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.blend_set('ALPHA')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", 1.0)
    from mathutils import Color                   # overlays are drawn in display values, the option is linear
    sh.uniform_float("color", (*Color(scene.surfcore_iso_stripe).from_scene_linear_to_srgb(), 1.0))
    batch.draw(sh)
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('NONE')


_handle = None


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    _cache.clear()
    bpy.utils.unregister_class(SURFCORE_OT_iso_vector)
    for p in PROPS:
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
