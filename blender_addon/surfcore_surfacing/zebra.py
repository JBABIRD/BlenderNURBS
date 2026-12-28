# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Horizontal/Vertical (zebra), as in Alias 2027 (alias_check/ZEBRA_2027.md).

Alias maps a striped picture onto the surfaces as a sphere map in eye space (OpenGL's GL_SPHERE_MAP): with r the
reflection of the eye ray in eye coordinates (x right, y up, z towards the viewer) and
m = 2 sqrt(r.x^2 + r.y^2 + (r.z + 1)^2), the picture is looked up at s = r.x / m + 0.5, t = r.y / m + 0.5.

  BW Horz   Color 1 where frac(16 Repeats t + 0.25) < Thickness / 2, else Color 2 (Repeats 1, Thickness 1:
            16 black and 16 white stripes over t = 0 .. 1, black centred on t = k / 16)
  BW Vert   the same in s
  RB Horz   red, orange, yellow, green, blue, indigo, violet in bands of 1 / (7 Repeats) in t
  RB Vert   the same in s

The light sits at the eye ("Link Light to Camera"): colour x (Ambient + Diffuse max(0, n . l)), defaults 0.5 / 0.5.
Measured in Alias' Top view on a sphere and cylinders; there Alias' eye is a point of its own camera far above the
world origin, so in orthographic views Alias' stripes differ from Surfcore's (Blender's orthographic eye rays are
parallel); in perspective views both use the camera.

Drawn by an emission material in Material Preview with the Standard view transform while on (put back after).
"""
import json

import bpy

from . import shadeviews

MAT_NAME = "Surfcore Zebra"
VIEW_KEY = "sc_zebra_view"
TYPES = [("BW_HORZ", "BW Horz", "Black and white stripes, horizontal (Alias default)"),
         ("BW_VERT", "BW Vert", "Black and white stripes, vertical"),
         ("RB_HORZ", "RB Horz", "Rainbow bands, horizontal"),
         ("RB_VERT", "RB Vert", "Rainbow bands, vertical")]
RAINBOW = [(1.0, 0.0, 0.0), (1.0, 127 / 255, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
           (75 / 255, 0.0, 130 / 255), (142 / 255, 0.0, 1.0)]


def sphere_map(r):
    """(s, t) of eye-space reflection vectors r ((n, 3) array), OpenGL's sphere map."""
    import numpy as np
    r = np.atleast_2d(np.asarray(r, dtype=np.float64))
    m = 2.0 * np.sqrt(r[:, 0] ** 2 + r[:, 1] ** 2 + (r[:, 2] + 1.0) ** 2)
    m = np.maximum(m, 1e-12)
    return r[:, 0] / m + 0.5, r[:, 1] / m + 0.5


def colour(s, t, kind="BW_HORZ", thickness=1.0, repeats=1.0, c1=(0.0, 0.0, 0.0), c2=(1.0, 1.0, 1.0)):
    """Alias' colour (display 0 .. 1, before the light) at sphere-map coordinates s, t: (n, 3) array."""
    import numpy as np
    x = np.asarray(t if kind.endswith("HORZ") else s, dtype=np.float64)
    if kind.startswith("BW"):
        f = np.mod(16.0 * repeats * x + 0.25, 1.0)
        first = f < thickness / 2.0
        return np.where(first[:, None], np.array(c1)[None, :], np.array(c2)[None, :])
    i = np.floor(7.0 * repeats * x).astype(int) % 7
    return np.array(RAINBOW)[i]


# --------------------------------------------------------------------------- the material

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


def material(scene=None, rebuild=True):
    """The zebra material with the scene's settings (rebuilt in place, so displays keep it)."""
    scene = scene or bpy.context.scene
    mat = bpy.data.materials.get(MAT_NAME)
    if mat is not None and not rebuild:
        return mat
    mat = mat or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    kind = getattr(scene, "surfcore_zebra_type", "BW_HORZ")
    rep = getattr(scene, "surfcore_zebra_repeats", 1.0)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    locked = getattr(scene, "surfcore_zebra_lock", False)
    if locked:                         # Lock Texture: the eye frame kept from when it was locked (stripes fixed)
        V = list(getattr(scene, "surfcore_zebra_view", (1, 0, 0, 0, 1, 0, 0, 0, 1)))
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        for i in range(3):
            d = nt.nodes.new("ShaderNodeVectorMath")
            d.operation = 'DOT_PRODUCT'
            nt.links.new(tc.outputs["Reflection"], d.inputs[0])
            d.inputs[1].default_value = tuple(V[3 * i:3 * i + 3])
            nt.links.new(d.outputs["Value"], comb.inputs[i])
        nt.links.new(comb.outputs[0], sep.inputs[0])
    else:
        vt = nt.nodes.new("ShaderNodeVectorTransform")   # the reflection in eye coordinates (Blender 5.3: another input stands first)
        vt.vector_type = 'VECTOR'
        vt.convert_from = 'WORLD'
        vt.convert_to = 'CAMERA'
        nt.links.new(tc.outputs["Reflection"], vt.inputs["Vector"])
        nt.links.new(vt.outputs[0], sep.inputs[0])
    rx, ry, rz = sep.outputs[0], sep.outputs[1], sep.outputs[2]
    zz = _math(nt, 'SUBTRACT', 1.0, rz)                 # Blender's camera z points into the view: eye z = -z
    m = _math(nt, 'MULTIPLY', _math(nt, 'SQRT', _math(nt, 'ADD', _math(nt, 'ADD', _math(nt, 'MULTIPLY', rx, rx),
                                                                    _math(nt, 'MULTIPLY', ry, ry)),
                                                     _math(nt, 'MULTIPLY', zz, zz))), 2.0)
    m = _math(nt, 'MAXIMUM', m, 1e-9)
    comp = ry if kind.endswith("HORZ") else rx
    x = _math(nt, 'ADD', _math(nt, 'DIVIDE', comp, m), 0.5)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    sock = {(i.name, i.type): i for i in mix.inputs if i.enabled}
    if kind.startswith("BW"):
        mad = _math(nt, 'MULTIPLY_ADD', x, 16.0 * rep)
        mad.node.inputs[2].default_value = 0.25
        f = _math(nt, 'FRACT', mad)
        first = _math(nt, 'LESS_THAN', f, scene.surfcore_zebra_thickness / 2.0)
        sock[("A", 'RGBA')].default_value = (*scene.surfcore_zebra_color2, 1.0)
        sock[("B", 'RGBA')].default_value = (*scene.surfcore_zebra_color1, 1.0)
        nt.links.new(first, sock[("Factor", 'VALUE')])
        col = next(o for o in mix.outputs if o.enabled and o.type == 'RGBA')
    else:
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        cr = ramp.color_ramp
        cr.interpolation = 'CONSTANT'
        els = cr.elements
        els[0].position = 0.0
        els[0].color = (*RAINBOW[0], 1.0)
        els[1].color = (*RAINBOW[-1], 1.0)
        for i in range(1, 7):
            els.new(i / 7.0).color = (*RAINBOW[i], 1.0)
        nt.links.new(_math(nt, 'FRACT', _math(nt, 'MULTIPLY', x, rep)), ramp.inputs["Fac"])
        col = ramp.outputs["Color"]
        nt.nodes.remove(mix)
    # the light at the eye: Ambient + Diffuse max(0, n . l), on the display value, then to linear light
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = 'DOT_PRODUCT'
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    if getattr(scene, "surfcore_zebra_link_light", True):       # Link Light to Camera (Alias: on)
        nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    else:                                                       # off: the light keeps its direction
        V = list(getattr(scene, "surfcore_zebra_view", (1, 0, 0, 0, 1, 0, 0, 0, 1)))
        dot.inputs[1].default_value = tuple(V[6:9])
    light = _math(nt, 'MULTIPLY_ADD', _math(nt, 'MAXIMUM', dot.outputs["Value"], 0.0),
                  scene.surfcore_zebra_diffuse)
    light.node.inputs[2].default_value = scene.surfcore_zebra_ambient    # (light is the MULTIPLY_ADD's output)
    lit = nt.nodes.new("ShaderNodeVectorMath")
    lit.operation = 'SCALE'
    nt.links.new(col, lit.inputs[0])
    nt.links.new(light, lit.inputs["Scale"])
    gam = nt.nodes.new("ShaderNodeGamma")
    nt.links.new(lit.outputs[0], gam.inputs["Color"])
    gam.inputs["Gamma"].default_value = 2.2
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(gam.outputs[0], em.inputs["Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    from .shadetransp import set_transparency
    set_transparency(mat, getattr(scene, "surfcore_zebra_transp", 0.0))
    return mat


# --------------------------------------------------------------------------- the views

def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def set_views(scene, on):
    """Material Preview and the Standard view transform while the zebra is on; the old settings after."""
    if on:
        if VIEW_KEY in scene:
            return
        saved = {"views": {}, "transform": scene.view_settings.view_transform, "look": scene.view_settings.look}
        for area, sp in _views():
            saved["views"][shadeviews.key(area)] = sp.shading.type
            if sp.shading.type in ('SOLID', 'WIREFRAME'):
                sp.shading.type = 'MATERIAL'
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
    for sp, old in shadeviews.own(saved.get("views", {}), _views(), shadeviews.material):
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


def on_settings(self, context):
    if getattr(context.scene, "surfcore_zebra", False):
        material(context.scene)


def view_frame(context):
    """The 3D view's eye frame in world coordinates (its x, y and z axes; z toward the eye), or None."""
    rv3d = getattr(context, "region_data", None)
    if rv3d is None:
        for win in context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    rv3d = area.spaces.active.region_3d
                    break
            if rv3d is not None:
                break
    if rv3d is None:
        return None
    m = rv3d.view_rotation.to_matrix()
    return [float(m.col[i][j]) for i in range(3) for j in range(3)]


def on_lock(self, context):
    """Lock Texture on / Link Light to Camera off: the eye frame of the view at that moment is kept."""
    sce = context.scene
    if sce.surfcore_zebra_lock or not sce.surfcore_zebra_link_light:
        f = view_frame(context)
        if f is not None:
            sce.surfcore_zebra_view = f
    on_settings(self, context)


PROPS = ("surfcore_zebra_type", "surfcore_zebra_color1", "surfcore_zebra_color2", "surfcore_zebra_thickness",
         "surfcore_zebra_repeats", "surfcore_zebra_ambient", "surfcore_zebra_diffuse", "surfcore_zebra_transp",
         "surfcore_zebra_lock", "surfcore_zebra_link_light", "surfcore_zebra_view")


def register():
    S = bpy.types.Scene
    S.surfcore_zebra_type = bpy.props.EnumProperty(name="Map Type", items=TYPES, default="BW_HORZ", update=on_settings)
    S.surfcore_zebra_color1 = bpy.props.FloatVectorProperty(name="Color", subtype='COLOR', size=3, min=0.0, max=1.0,
                                                            default=(0.0, 0.0, 0.0), update=on_settings)
    S.surfcore_zebra_color2 = bpy.props.FloatVectorProperty(name="Color", subtype='COLOR', size=3, min=0.0, max=1.0,
                                                            default=(1.0, 1.0, 1.0), update=on_settings)
    S.surfcore_zebra_thickness = bpy.props.FloatProperty(
        name="Thickness", default=1.0, min=0.0, max=2.0, update=on_settings,
        description="Width of the first colour's stripes; 1 gives equal stripes (Alias default 1)")
    S.surfcore_zebra_repeats = bpy.props.FloatProperty(
        name="Repeats", default=1.0, min=0.01, max=100.0, update=on_settings,
        description="How often the stripes repeat (Alias default 1: 16 stripe pairs)")
    S.surfcore_zebra_ambient = bpy.props.FloatProperty(name="Ambient Light", default=0.5, min=0.0, max=1.0,
                                                       update=on_settings)
    S.surfcore_zebra_diffuse = bpy.props.FloatProperty(name="Diffuse Light", default=0.5, min=0.0, max=1.0,
                                                       update=on_settings)
    S.surfcore_zebra_transp = bpy.props.FloatProperty(name="Transparency", default=0.0, min=0.0, max=1.0,
                                                      update=on_settings, description="Alias: 0")
    S.surfcore_zebra_lock = bpy.props.BoolProperty(
        name="Lock Texture", default=False, update=on_lock,
        description="Alias' Lock Texture: the stripes stay fixed on the parts as the view turns (the eye frame of the "
                    "view when it was switched on)")
    S.surfcore_zebra_link_light = bpy.props.BoolProperty(
        name="Link Light to Camera", default=True, update=on_lock,
        description="Alias' Link Light to Camera (on): the light sits at the eye; off: it keeps its direction")
    S.surfcore_zebra_view = bpy.props.FloatVectorProperty(size=9, default=(1, 0, 0, 0, 1, 0, 0, 0, 1),
                                                          options={'HIDDEN'})


def unregister():
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
