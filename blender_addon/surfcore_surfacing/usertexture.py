# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > User Defined Texture, after Alias 2027.

Alias' tool clip: "Displays a user-defined texture reflected on the selected surfaces. Use one of the default
textures or load one of your own in the Shader Settings." Surfcore reflects the texture as the Zebra shade does
(zebra.py: Alias' sphere map in eye space, s = r.x / m + 0.5, t = r.y / m + 0.5 of the reflected eye ray r), lit by
the light at the eye (Ambient + Diffuse max(0, n . l), Alias' diagnostic lighting 0.5 / 0.5). The texture: one of
Blender's generated grids (Color Grid, the default; UV Grid) or an image of the user's.

The shade goes on the picked surfaces when it is switched on (all surfaces when none are picked), as Alias' "the
selected surfaces". Drawn by an emission material in Material Preview with the Standard view transform while on
(put back after).
"""
import json

import bpy

MAT_NAME = "Surfcore User Texture"
VIEW_KEY = "sc_usertex_view"
ON_KEY = "sc_usertex_on"                 # scene: the names of the surfaces showing it
DEFAULT_IMAGES = {"COLOR_GRID": "Surfcore Color Grid", "UV_GRID": "Surfcore UV Grid"}
SOURCES = [("COLOR_GRID", "Color Grid", "A default texture: Blender's colour grid"),
           ("UV_GRID", "UV Grid", "A default texture: Blender's UV grid"),
           ("IMAGE", "Image", "An image of your own")]


def _image(scene):
    src = scene.surfcore_usertex_source
    if src == "IMAGE" and scene.surfcore_usertex_image is not None:
        return scene.surfcore_usertex_image
    if src == "IMAGE":
        src = "COLOR_GRID"
    name = DEFAULT_IMAGES[src]
    img = bpy.data.images.get(name)
    if img is None:
        img = bpy.data.images.new(name, 1024, 1024)
        img.generated_type = src
    return img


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
    """The User Defined Texture material, (re)built with the scene's settings."""
    mat = bpy.data.materials.get(MAT_NAME) or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vt = nt.nodes.new("ShaderNodeVectorTransform")       # the reflection in eye coordinates
    vt.vector_type = 'VECTOR'
    vt.convert_from = 'WORLD'
    # Lock Texture (Alias: off): the texture fixed on the part (object space) instead of reflected from the eye
    vt.convert_to = 'OBJECT' if getattr(scene, "surfcore_usertex_lock", False) else 'CAMERA'
    nt.links.new(tc.outputs["Reflection"], vt.inputs[0])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(vt.outputs[0], sep.inputs[0])
    rx, ry, rz = sep.outputs[0], sep.outputs[1], sep.outputs[2]
    zz = _math(nt, 'SUBTRACT', 1.0, rz)                 # Blender's camera z points into the view: eye z = -z
    m = _math(nt, 'MULTIPLY', _math(nt, 'SQRT', _math(nt, 'ADD', _math(nt, 'ADD', _math(nt, 'MULTIPLY', rx, rx),
                                                                    _math(nt, 'MULTIPLY', ry, ry)),
                                                     _math(nt, 'MULTIPLY', zz, zz))), 2.0)
    m = _math(nt, 'MAXIMUM', m, 1e-9)
    s = _math(nt, 'ADD', _math(nt, 'DIVIDE', rx, m), 0.5)
    t = _math(nt, 'ADD', _math(nt, 'DIVIDE', ry, m), 0.5)
    rep = float(getattr(scene, "surfcore_usertex_repeats", 1.0))   # Repeats (Alias: 1.0): the texture tiled
    if abs(rep - 1.0) > 1e-9:
        s = _math(nt, 'MULTIPLY', s, rep)
        t = _math(nt, 'MULTIPLY', t, rep)
    st = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(s, st.inputs[0])
    nt.links.new(t, st.inputs[1])
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = _image(scene)
    tex.extension = 'EXTEND' if abs(rep - 1.0) <= 1e-9 else 'REPEAT'
    nt.links.new(st.outputs[0], tex.inputs["Vector"])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = 'DOT_PRODUCT'
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    if getattr(scene, "surfcore_usertex_link_light", True):     # Link Light to Camera (Alias: on): light at the eye
        nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    else:                                                       # off: the light stays where it was (scene fixed)
        dot.inputs[1].default_value = tuple(getattr(scene, "surfcore_usertex_light_dir", (0.0, 0.0, 1.0)))
    light = _math(nt, 'MULTIPLY_ADD', _math(nt, 'MAXIMUM', dot.outputs["Value"], 0.0), scene.surfcore_usertex_diffuse)
    light.node.inputs[2].default_value = scene.surfcore_usertex_ambient
    lit = nt.nodes.new("ShaderNodeVectorMath")
    lit.operation = 'SCALE'
    nt.links.new(tex.outputs["Color"], lit.inputs[0])
    nt.links.new(light, lit.inputs["Scale"])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(lit.outputs[0], em.inputs["Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    from .shadetransp import set_transparency
    set_transparency(mat, getattr(scene, "surfcore_usertex_transp", 0.0))
    return mat


# --------------------------------------------------------------------------- applying it

def active(scene):
    return getattr(scene, "surfcore_usertex", False)


def _targets(scene):
    """The displays that show it: the surfaces' named when it was switched on."""
    from . import display_child
    try:
        names = json.loads(scene.get(ON_KEY, "[]"))
    except ValueError:
        names = []
    out = []
    for n in names:
        o = scene.objects.get(n)
        d = display_child(o) if o is not None else None
        if d is not None and d.type == 'MESH':
            out.append(d)
    return out


def apply(scene):
    mat = material(scene)
    for d in _targets(scene):
        if len(d.data.materials) != 1 or d.data.materials[0] is not mat:
            d.data.materials.clear()
            d.data.materials.append(mat)


def remove(scene):
    from . import DISPLAY_KEY, cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in scene.objects:
        if ob.get(DISPLAY_KEY) and ob.type == 'MESH' and any(m is not None and m.name == MAT_NAME
                                                              for m in ob.data.materials):
            ob.data.materials.clear()
            ob.data.materials.append(cadio.display_material_for(ob, zebra))
    if ON_KEY in scene:
        del scene[ON_KEY]


def refresh_object(ob):
    """After a display was rebuilt or made: the texture again while the shade is on for its surface."""
    from . import display_child
    scene = bpy.context.scene
    if not active(scene):
        return
    owner = ob.parent if ob.get("sc_display") and ob.parent is not None else ob
    try:
        names = json.loads(scene.get(ON_KEY, "[]"))
    except ValueError:
        return
    if owner.name not in names:
        return
    disp = display_child(owner)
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
    from . import is_surface
    scene = context.scene
    if active(scene):
        from . import shades_off
        shades_off(scene, "surfcore_usertex")             # one diagnostic shade at a time, as Alias
        picked = [o for o in context.selected_objects if is_surface(o)]
        if not picked:
            picked = [o for o in scene.objects if is_surface(o)]
        scene[ON_KEY] = json.dumps([o.name for o in picked])
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def on_settings(self, context):
    if active(context.scene):
        apply(context.scene)


def on_link_light(self, context):
    """Link Light to Camera off: the light keeps the direction it had (toward the eye of the 3D view)."""
    scene = context.scene
    if not scene.surfcore_usertex_link_light:
        rv3d = getattr(context, "region_data", None)
        if rv3d is None:
            for win in context.window_manager.windows:
                for area in win.screen.areas:
                    if area.type == 'VIEW_3D':
                        rv3d = area.spaces.active.region_3d
                        break
                if rv3d is not None:
                    break
        if rv3d is not None:
            from mathutils import Vector
            d = rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))        # from the surface toward the eye
            scene.surfcore_usertex_light_dir = tuple(d.normalized())
    on_settings(self, context)


PROPS = ("surfcore_usertex_transp", "surfcore_usertex", "surfcore_usertex_source", "surfcore_usertex_image", "surfcore_usertex_ambient",
         "surfcore_usertex_diffuse", "surfcore_usertex_repeats", "surfcore_usertex_lock", "surfcore_usertex_link_light",
         "surfcore_usertex_light_dir")


def register():
    S = bpy.types.Scene
    S.surfcore_usertex_transp = bpy.props.FloatProperty(name="Transparency", default=0.0, min=0.0, max=1.0, update=on_settings,
                                         description="Alias: 0")
    S.surfcore_usertex = bpy.props.BoolProperty(
        name="User Defined Texture", default=False, update=on_toggle,
        description="Diagnostic Shade > User Defined Texture (Alias): a texture reflected on the picked surfaces "
                    "(all when none are picked)")
    S.surfcore_usertex_source = bpy.props.EnumProperty(name="Texture", items=SOURCES, default="COLOR_GRID",
                                                       update=on_settings)
    S.surfcore_usertex_image = bpy.props.PointerProperty(name="Image", type=bpy.types.Image, update=on_settings)
    S.surfcore_usertex_ambient = bpy.props.FloatProperty(name="Ambient Light", default=0.5, min=0.0, max=1.0,
                                                         update=on_settings)
    S.surfcore_usertex_diffuse = bpy.props.FloatProperty(name="Diffuse Light", default=0.5, min=0.0, max=1.0,
                                                         update=on_settings)
    S.surfcore_usertex_repeats = bpy.props.FloatProperty(name="Repeats", default=1.0, min=0.01, soft_max=20.0,
                                                         update=on_settings,
                                                         description="How often the texture repeats (Alias: 1.0)")
    S.surfcore_usertex_lock = bpy.props.BoolProperty(name="Lock Texture", default=False, update=on_settings,
                                                     description="The texture stays fixed on the surfaces when the "
                                                                 "view turns, instead of a reflection (Alias: off)")
    S.surfcore_usertex_link_light = bpy.props.BoolProperty(
        name="Link Light to Camera", default=True, update=on_link_light,
        description="The diffuse light sits at the eye and moves with the view (Alias: on); off: it stays where it "
                    "was when unlinked")
    S.surfcore_usertex_light_dir = bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 1.0),
                                                                 options={'HIDDEN'})


def unregister():
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
