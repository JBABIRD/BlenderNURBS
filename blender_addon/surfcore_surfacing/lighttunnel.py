# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Light Tunnel, after Alias 2027 (settings read in Alias: alias_check/MULTI_COLOR_2027.md).

Alias' tool clip: "Creates linear reflections on the model by surrounding it in a cylindrical tunnel of long lights."
The tunnel is a cylinder (Alias' preferences: radius 100, length 1000 in cm, Alias' internal unit: 1 m and 10 m,
fitted to Alias 2027.1's bands in alias_check/LIGHT_TUNNEL_2027.md; along world X at the origin; Center
Tunnel moves it to the picked objects' centre) lined with Number of Bands long lights running its length, evenly
spaced round it (light k centred at the angle 360 k / N from the top: +Z, or +X for a tunnel along Z), each Band Width
of the spacing wide with a soft edge Band Fringe of the spacing, in Band Color x Intensity. The eye ray reflected at a
surface point is followed to the tunnel's wall; where it lands decides the colour (black between the lights and
beyond the tunnel's ends).

Alias' own band layout on the surfaces was not measured (in Alias' default Visual State no bands reached the
surfaces): where the first light sits round the tunnel is Surfcore's choice.

Drawn per pixel by an emission material on the displayed surfaces in Material Preview (switched on while the shade
is on, with the Standard view transform; both are put back after), and the tunnel drawn as an outline.
"""
import json
import math

import bpy

from .units import scale

MAT_NAME = "Surfcore Light Tunnel"
VIEW_KEY = "sc_tunnel_view"
AXES = [("X", "X", "Along world X (Alias default)"), ("Y", "Y", "Along world Y"), ("Z", "Z", "Along world Z")]
AXIS_VEC = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def up_of(axis):
    """The direction round the tunnel where light 0 sits: +Z, or +X for a tunnel along Z."""
    import numpy as np
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    u = np.array((0.0, 0.0, 1.0)) if abs(a[2]) < 0.9 else np.array((1.0, 0.0, 0.0))
    u = u - (u @ a) * a
    return u / np.linalg.norm(u), np.cross(a, u / np.linalg.norm(u))


def tunnel_value(P, R, centre, axis, radius, length, bands, width, fringe=0.0, intensity=1.0):
    """The shade's brightness (0 .. intensity; x Band Color) at surface points P with reflected directions R ((n, 3)
    arrays, world)."""
    import numpy as np
    P = np.atleast_2d(np.asarray(P, dtype=np.float64))
    R = np.atleast_2d(np.asarray(R, dtype=np.float64))
    R = R / np.maximum(np.linalg.norm(R, axis=1), 1e-300)[:, None]
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    u0, w0 = up_of(a)
    p = P - np.asarray(centre, dtype=np.float64)
    pa, ra = p @ a, R @ a
    pp, rp = p - pa[:, None] * a, R - ra[:, None] * a
    A = (rp * rp).sum(axis=1)
    B = 2.0 * (pp * rp).sum(axis=1)
    C = (pp * pp).sum(axis=1) - radius * radius
    disc = B * B - 4.0 * A * C
    sq = np.sqrt(np.maximum(disc, 0.0))
    with np.errstate(divide='ignore', invalid='ignore'):
        t1 = np.where(A > 0, (-B - sq) / (2.0 * A), 0.0)
        t2 = np.where(A > 0, (-B + sq) / (2.0 * A), 0.0)
    t = np.where(t1 > 0, t1, t2)
    hit = (disc >= 0) & (t > 0) & (A > 0)
    x = pa + t * ra
    inside = np.abs(x) <= length / 2.0
    H = pp + t[:, None] * rp                            # the hit point, from the axis
    ang = np.arctan2(H @ w0, H @ u0)
    q = ang / (2.0 * np.pi) * bands
    f = np.abs(q - np.round(q))                         # from the nearest light's centre, in spacings
    half = width / 2.0
    if fringe > 0:
        v = np.clip(1.0 - (f - half) / fringe, 0.0, 1.0)
    else:
        v = (f <= half).astype(np.float64)
    return intensity * v * hit * inside


# --------------------------------------------------------------------------- the material

def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _math(nt, op, a=None, b=None, c=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = float(x)
        else:
            nt.links.new(x, n.inputs[i])
    return n.outputs[0]


def _vec(nt, op, a, b=None, s=None):
    n = nt.nodes.new("ShaderNodeVectorMath")
    n.operation = op
    for i, x in enumerate((a, b)):
        if x is None:
            continue
        if isinstance(x, tuple):
            n.inputs[i].default_value = x
        else:
            nt.links.new(x, n.inputs[i])
    if s is not None:
        if isinstance(s, (int, float)):
            n.inputs["Scale"].default_value = float(s)
        else:
            nt.links.new(s, n.inputs["Scale"])
    return n.outputs["Value"] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs["Vector"]


def settings(scene):
    """The tunnel in scene units: (centre, axis, radius, length, bands, width, fringe, intensity)."""
    return (tuple(scene.surfcore_tunnel_centre), AXIS_VEC[scene.surfcore_tunnel_axis], scene.surfcore_tunnel_radius,
            scene.surfcore_tunnel_length, scene.surfcore_tunnel_bands, scene.surfcore_tunnel_width,
            scene.surfcore_tunnel_fringe, scene.surfcore_tunnel_intensity)


def material(scene):
    """The Light Tunnel material, (re)built with the scene's settings (tunnel_value as shader nodes)."""
    centre, a, radius, length, bands, width, fringe, intensity = settings(scene)
    mat = bpy.data.materials.get(MAT_NAME) or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    R = _vec(nt, 'NORMALIZE', tc.outputs["Reflection"])
    p = _vec(nt, 'SUBTRACT', geo.outputs["Position"], tuple(map(float, centre)))
    pa = _vec(nt, 'DOT_PRODUCT', p, a)
    ra = _vec(nt, 'DOT_PRODUCT', R, a)
    pp = _vec(nt, 'SUBTRACT', p, _vec(nt, 'SCALE', a, s=pa))
    rp = _vec(nt, 'SUBTRACT', R, _vec(nt, 'SCALE', a, s=ra))
    A = _vec(nt, 'DOT_PRODUCT', rp, rp)
    B = _math(nt, 'MULTIPLY', _vec(nt, 'DOT_PRODUCT', pp, rp), 2.0)
    C = _math(nt, 'SUBTRACT', _vec(nt, 'DOT_PRODUCT', pp, pp), radius * radius)
    disc = _math(nt, 'SUBTRACT', _math(nt, 'MULTIPLY', B, B), _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', A, C), 4.0))
    sq = _math(nt, 'SQRT', _math(nt, 'MAXIMUM', disc, 0.0))
    twoA = _math(nt, 'MAXIMUM', _math(nt, 'MULTIPLY', A, 2.0), 1e-20)
    nB = _math(nt, 'MULTIPLY', B, -1.0)
    t1 = _math(nt, 'DIVIDE', _math(nt, 'SUBTRACT', nB, sq), twoA)
    t2 = _math(nt, 'DIVIDE', _math(nt, 'ADD', nB, sq), twoA)
    pos1 = _math(nt, 'GREATER_THAN', t1, 0.0)
    t = _math(nt, 'ADD', _math(nt, 'MULTIPLY', t1, pos1), _math(nt, 'MULTIPLY', t2, _math(nt, 'SUBTRACT', 1.0, pos1)))
    hit = _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', disc, -1e-30),
                                      _math(nt, 'GREATER_THAN', t, 0.0)), _math(nt, 'GREATER_THAN', A, 1e-20))
    x = _math(nt, 'MULTIPLY_ADD', t, ra, pa)
    inside = _math(nt, 'LESS_THAN', _math(nt, 'ABSOLUTE', x), length / 2.0 + 1e-12)
    H = _vec(nt, 'ADD', pp, _vec(nt, 'SCALE', rp, s=t))   # the hit point, from the axis
    u0, w0 = up_of(a)
    ang = _math(nt, 'ARCTAN2', _vec(nt, 'DOT_PRODUCT', H, tuple(map(float, w0))),
                _vec(nt, 'DOT_PRODUCT', H, tuple(map(float, u0))))
    q = _math(nt, 'MULTIPLY', ang, bands / (2.0 * math.pi))
    f = _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', q, _math(nt, 'ROUND', q)))
    half = width / 2.0
    if fringe > 0:
        v = _math(nt, 'SUBTRACT', 1.0, _math(nt, 'DIVIDE', _math(nt, 'SUBTRACT', f, half), fringe))
        v.node.use_clamp = True
    else:
        v = _math(nt, 'LESS_THAN', f, half + 1e-12)
    val = _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', v, hit), inside), intensity)
    rgb = nt.nodes.new("ShaderNodeVectorMath")         # Band Color (display sRGB) x the value, in linear light
    rgb.operation = 'SCALE'
    rgb.inputs[0].default_value = tuple(_srgb_to_linear(c) for c in scene.surfcore_tunnel_color)
    nt.links.new(val, rgb.inputs["Scale"])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(rgb.outputs["Vector"], em.inputs["Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    from .shadetransp import set_transparency
    set_transparency(mat, getattr(scene, "surfcore_tunnel_transp", 0.0))
    return mat


# --------------------------------------------------------------------------- applying it

def active(scene):
    return getattr(scene, "surfcore_tunnel", False)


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
    """After a display was rebuilt or made: give it the Light Tunnel material while the shade is on."""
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
    """Material Preview and the Standard view transform while the shade is on; the old settings after."""
    if on:
        saved = {"views": {}, "transform": scene.view_settings.view_transform, "look": scene.view_settings.look}
        for area, sp in _views():
            saved["views"][str(area.as_pointer())] = sp.shading.type
            if sp.shading.type in ('SOLID', 'WIREFRAME'):
                sp.shading.type = 'MATERIAL'
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
        try:
            scene.view_settings.view_transform = 'Standard'
            scene.view_settings.look = 'None'
        except TypeError:
            pass
        return
    try:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
    except ValueError:
        saved = {}
    for area, sp in _views():
        old = saved.get("views", {}).get(str(area.as_pointer()))
        if old is not None:
            try:
                sp.shading.type = old
            except TypeError:
                pass
    for key, attr in (("transform", "view_transform"), ("look", "look")):
        if key in saved:
            try:
                setattr(scene.view_settings, attr, saved[key])
            except TypeError:
                pass
    if VIEW_KEY in scene:
        del scene[VIEW_KEY]


def on_toggle(self, context):
    scene = context.scene
    if active(scene):
        from . import shades_off
        shades_off(scene, "surfcore_tunnel")              # one diagnostic shade at a time, as Alias
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)
    _redraw()


def on_settings(self, context):
    if active(context.scene):
        apply(context.scene)
    _redraw()


def _redraw():
    for area, _sp in _views():
        area.tag_redraw()


# --------------------------------------------------------------------------- the tunnel's outline

_handle = None


def _draw_outline():
    scene = bpy.context.scene
    if not active(scene):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Vector
    centre, a, radius, length, bands, _w, _f, _i = settings(scene)
    a = Vector(a)
    c = Vector(centre)
    u0, w0 = (Vector(tuple(map(float, v))) for v in up_of(tuple(a)))
    pts = []
    n = 48
    for end in (-1.0, 1.0):                             # the tunnel's two ends
        ring = [c + a * (end * length / 2) + radius * (math.cos(2 * math.pi * i / n) * u0
                                                       + math.sin(2 * math.pi * i / n) * w0) for i in range(n)]
        for i in range(n):
            pts += [ring[i], ring[(i + 1) % n]]
    for kk in range(bands):                             # the long lights
        th = 2 * math.pi * kk / bands
        d = radius * (math.cos(th) * u0 + math.sin(th) * w0)
        pts += [c - a * (length / 2) + d, c + a * (length / 2) + d]
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", 1.5)
    sh.uniform_float("color", (1.0, 0.95, 0.6, 0.8))
    gpu.state.blend_set('ALPHA')
    batch_for_shader(sh, 'LINES', {"pos": [tuple(p) for p in pts]}).draw(sh)
    gpu.state.blend_set('NONE')


class SURFCORE_OT_center_tunnel(bpy.types.Operator):
    """Center Tunnel (Alias): move the light tunnel's centre to the picked objects' centre"""
    bl_idname = "surfcore.center_tunnel"
    bl_label = "Center Tunnel"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from mathutils import Vector
        obs = [o for o in context.selected_objects if o.type in ('MESH', 'CURVE', 'SURFACE')]
        pts = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
        from . import display_child
        for o in obs:                                   # a surface's cage may be empty: use its display too
            d = display_child(o)
            if d is not None:
                pts += [d.matrix_world @ Vector(c) for c in d.bound_box]
        if not pts:
            self.report({'INFO'}, "Center Tunnel: pick the objects to centre the tunnel on")
            return {'CANCELLED'}
        lo = Vector([min(p[i] for p in pts) for i in range(3)])
        hi = Vector([max(p[i] for p in pts) for i in range(3)])
        context.scene.surfcore_tunnel_centre = (lo + hi) / 2
        return {'FINISHED'}


def _length_prop(key, default_m, **kw):
    """A real length (metres in `key`, shown in scene units) that rebuilds the material when set."""
    def get(self):
        return self.get(key, default_m) / scale(self)

    def set_(self, value):
        self[key] = value * scale(self)
        on_settings(None, bpy.context)
    return bpy.props.FloatProperty(get=get, set=set_, unit='LENGTH', **kw)


PROPS = ("surfcore_tunnel_transp", "surfcore_tunnel", "surfcore_tunnel_color", "surfcore_tunnel_axis", "surfcore_tunnel_centre", "surfcore_tunnel_radius",
         "surfcore_tunnel_length", "surfcore_tunnel_bands", "surfcore_tunnel_width", "surfcore_tunnel_fringe",
         "surfcore_tunnel_intensity")


def register():
    global _handle
    bpy.utils.register_class(SURFCORE_OT_center_tunnel)
    S = bpy.types.Scene
    S.surfcore_tunnel_transp = bpy.props.FloatProperty(name="Transparency", default=0.0, min=0.0, max=1.0, update=on_settings,
                                         description="Alias: 0")
    S.surfcore_tunnel = bpy.props.BoolProperty(
        name="Light Tunnel", default=False, update=on_toggle,
        description="Diagnostic Shade > Light Tunnel (Alias): linear reflections of a cylindrical tunnel of long lights")
    S.surfcore_tunnel_axis = bpy.props.EnumProperty(name="Axis", items=AXES, default="X", update=on_settings)
    S.surfcore_tunnel_centre = bpy.props.FloatVectorProperty(
        name="Centre", size=3, subtype='TRANSLATION', unit='LENGTH', default=(0.0, 0.0, 0.0), update=on_settings,
        description="The tunnel's centre (Alias: the origin; Center Tunnel moves it to the picked objects)")
    S.surfcore_tunnel_radius = _length_prop("sc_tunnel_radius", 1.0, name="Radius", min=1e-6,
                                            description="The tunnel's radius (Alias: 1000 mm)")
    S.surfcore_tunnel_length = _length_prop("sc_tunnel_length", 10.0, name="Length", min=1e-6,
                                            description="The tunnel's length (Alias: 10 m)")
    S.surfcore_tunnel_bands = bpy.props.IntProperty(name="Number of Bands", default=10, min=1, max=1000,
                                                    update=on_settings, description="Alias: 10")
    S.surfcore_tunnel_width = bpy.props.FloatProperty(
        name="Band Width", default=0.2, min=0.0, max=1.0, update=on_settings,
        description="Each light's width, a share of the spacing round the tunnel (Alias: 0.2)")
    S.surfcore_tunnel_fringe = bpy.props.FloatProperty(
        name="Band Fringe", default=0.0, min=0.0, max=1.0, update=on_settings,
        description="The soft edge of each band, a share of the spacing (Alias: 0)")
    S.surfcore_tunnel_intensity = bpy.props.FloatProperty(name="Intensity", default=1.0, min=0.0, max=10.0,
                                                          update=on_settings, description="Alias: 1")
    S.surfcore_tunnel_color = bpy.props.FloatVectorProperty(name="Band Color", subtype='COLOR', size=3, min=0.0,
                                                            max=1.0, default=(1.0, 1.0, 1.0), update=on_settings,
                                                            description="Alias: white")
    _handle = bpy.types.SpaceView3D.draw_handler_add(_draw_outline, (), 'WINDOW', 'POST_VIEW')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
    bpy.utils.unregister_class(SURFCORE_OT_center_tunnel)
