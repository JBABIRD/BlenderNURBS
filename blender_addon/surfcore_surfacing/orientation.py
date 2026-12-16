# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Multi Color > Show Orientation and Random Color, as in Alias 2027
(alias_check/MULTI_COLOR_2027.md).

Random Color: every surface in a colour of its own, saturation 0.8 (Alias' Color Saturation default). As Alias 2027.1
(checked 2026-12-13): the colours stay while the shade is on (displays rebuilt keep theirs) and are new each time it
is switched on: the hue comes from the surface's name and a seed drawn at switch-on (Alias' own random sequence is
not reproduced).

Alias shades every surface in its own colour and, with Show Orientation Geometric, shows the side of a surface that
faces away from its geometric normal in dark red: measured on Alias' grey surfaces, the back is the front's shading
times about (0.75, 0.27, 0.27). Show Orientation Visual shows the side against the visual normal (visual.py) in yellow:
the front's shading times (1.25, 1.25, 0) (Alias 2027.1, 2026-12-16).

Drawn by one material on the displayed surfaces (Material Preview while on): the front is the surface's own colour
(its colour material, stored as the display's object colour), the back the same shading in Alias' red or yellow. The
display mesh faces as the visual normal, so Geometric turns the faces of surfaces shown from their back.
"""
import json

import bpy

MAT_NAME = "Surfcore Orientation"
VIEW_KEY = "sc_orient_view"
BACK = {"GEOMETRIC": (0.523, 0.06, 0.06),      # Alias: x (0.75, 0.27, 0.27) in display values, here in linear light
        "VISUAL": (1.634, 1.634, 0.0)}         # x (1.25, 1.25, 0)
MODES = [("GEOMETRIC", "Geometric", "The side against the geometric normal (U x V) in red"),
         ("VISUAL", "Visual", "The side against the visual normal (Set / Reverse Visual Surface Orientation) in yellow")]


RANDOM_MAT = "Surfcore Random Color"
SEED_KEY = "sc_random_seed"            # drawn each time Random Color is switched on (Alias: new colours)


def random_colour(name, saturation=0.8, seed=0):
    """A colour for a surface name: hue from a hash of the name and the seed, the given saturation (linear)."""
    import colorsys
    import zlib
    h = (zlib.crc32(name.encode("utf-8"), int(seed) & 0xFFFFFFFF) % 1000) / 1000.0
    r, g, b = colorsys.hsv_to_rgb(h, saturation, 0.9)
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return (*lin, 1.0)


def random_material():
    mat = bpy.data.materials.get(RANDOM_MAT)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(RANDOM_MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    info = nt.nodes.new("ShaderNodeObjectInfo")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.35
    nt.links.new(info.outputs["Color"], bsdf.inputs["Base Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    return mat


def material(mode="GEOMETRIC"):
    mat = bpy.data.materials.get(MAT_NAME)
    if mat is not None and mat.get("sc_mode") == mode:
        return mat
    if mat is None:
        mat = bpy.data.materials.new(MAT_NAME)
    mat["sc_mode"] = mode
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    info = nt.nodes.new("ShaderNodeObjectInfo")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    tint = nt.nodes.new("ShaderNodeMix")
    tint.data_type = 'RGBA'
    tint.blend_type = 'MULTIPLY'
    sock = {(i.name, i.type): i for i in tint.inputs if i.enabled}
    nt.links.new(info.outputs["Color"], sock[("A", 'RGBA')])
    tint.clamp_result = False
    sock[("B", 'RGBA')].default_value = (*BACK[mode], 1.0)
    back = geo.outputs["Backfacing"]
    if mode == "GEOMETRIC":                     # the mesh faces as the visual normal: turned back where they differ
        from .visual import OPPOSITE
        flag = nt.nodes.new("ShaderNodeAttribute")
        flag.attribute_type = 'OBJECT'
        flag.attribute_name = OPPOSITE
        sub, away = nt.nodes.new("ShaderNodeMath"), nt.nodes.new("ShaderNodeMath")
        sub.operation, away.operation = 'SUBTRACT', 'ABSOLUTE'
        nt.links.new(back, sub.inputs[0])
        nt.links.new(flag.outputs["Fac"], sub.inputs[1])
        nt.links.new(sub.outputs[0], away.inputs[0])
        back = away.outputs[0]
    nt.links.new(back, sock[("Factor", 'VALUE')])
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.35
    nt.links.new(next(o for o in tint.outputs if o.enabled and o.type == 'RGBA'), bsdf.inputs["Base Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    return mat


def active(scene):
    return getattr(scene, "surfcore_orient", False) or getattr(scene, "surfcore_random_color", False)


def _which(scene):
    return "RANDOM" if getattr(scene, "surfcore_random_color", False) else "ORIENT"


def _displays(scene):
    from . import DISPLAY_KEY
    return [o for o in scene.objects if o.get(DISPLAY_KEY) and o.type == 'MESH']


def _front_colour(disp):
    """The colour the surface shows normally: its colour material's base colour, else Surfcore's grey."""
    from .cadio import display_material_for
    m = display_material_for(disp, False)
    if m is not None and m.use_nodes:
        for n in m.node_tree.nodes:
            if n.bl_idname == "ShaderNodeBsdfPrincipled":
                return tuple(n.inputs["Base Color"].default_value)
    if m is not None:
        return tuple(m.diffuse_color)
    return (0.55, 0.6, 0.66, 1.0)


def _put(disp, mat):
    if mat.name == RANDOM_MAT:
        owner = disp.parent if disp.parent is not None else disp
        sce = bpy.context.scene
        disp.color = random_colour(owner.name, sce.surfcore_random_saturation, sce.get(SEED_KEY, 0))
    else:
        disp.color = _front_colour(disp)
    if len(disp.data.materials) != 1 or disp.data.materials[0] is not mat:
        disp.data.materials.clear()
        disp.data.materials.append(mat)


def _mat(scene):
    return random_material() if _which(scene) == "RANDOM" else material(scene.surfcore_orient_mode)


def apply(scene):
    mat = _mat(scene)
    for ob in _displays(scene):
        _put(ob, mat)


def remove(scene):
    from . import cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in _displays(scene):
        me = ob.data
        if any(m is not None and m.name in (MAT_NAME, RANDOM_MAT) for m in me.materials):
            me.materials.clear()
            me.materials.append(cadio.display_material_for(ob, zebra))


def refresh_object(ob):
    """After a display was rebuilt or made: the orientation material while it is on."""
    from . import display_child
    if not active(bpy.context.scene):
        return
    disp = display_child(ob) if not ob.get("sc_display") else ob
    if disp is not None and disp.type == 'MESH':
        _put(disp, _mat(bpy.context.scene))


def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def _set_views(scene, on):
    if on:
        if VIEW_KEY in scene:
            return
        saved = {}
        for area, sp in _views():
            saved[str(area.as_pointer())] = sp.shading.type
            if sp.shading.type in ('SOLID', 'WIREFRAME'):
                sp.shading.type = 'MATERIAL'
        scene[VIEW_KEY] = json.dumps(saved)
        return
    try:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
    except ValueError:
        saved = {}
    for area, sp in _views():
        old = saved.get(str(area.as_pointer()))
        if old is not None:
            try:
                sp.shading.type = old
            except TypeError:
                pass
    if VIEW_KEY in scene:
        del scene[VIEW_KEY]


def _toggle(scene, me):
    if getattr(scene, me, False):
        from . import shades_off
        shades_off(scene, me)                             # one diagnostic shade at a time, as Alias
        _set_views(scene, True)
        apply(scene)
    elif not active(scene):
        remove(scene)
        _set_views(scene, False)


def on_orient(self, context):
    _toggle(context.scene, "surfcore_orient")


def on_mode(self, context):
    if getattr(context.scene, "surfcore_orient", False):
        apply(context.scene)


def on_random(self, context):
    if getattr(context.scene, "surfcore_random_color", False):
        import random
        context.scene[SEED_KEY] = random.randrange(1, 2 ** 31)   # nosec B311: colours, not security
    _toggle(context.scene, "surfcore_random_color")


def on_settings(self, context):
    if getattr(context.scene, "surfcore_random_color", False):
        apply(context.scene)


def register():
    S = bpy.types.Scene
    S.surfcore_orient = bpy.props.BoolProperty(
        name="Show Orientation", default=False, update=on_orient,
        description="Diagnostic Shade > Multi Color > Show Orientation (Alias): every surface in its colour, the side "
                    "against its geometric normal in red, or against its visual normal in yellow")
    S.surfcore_orient_mode = bpy.props.EnumProperty(name="Mode", items=MODES, default="GEOMETRIC", update=on_mode)
    S.surfcore_random_color = bpy.props.BoolProperty(
        name="Random Color", default=False, update=on_random,
        description="Diagnostic Shade > Random Color (Alias): every surface in a colour of its own")
    S.surfcore_random_saturation = bpy.props.FloatProperty(
        name="Color Saturation", default=0.8, min=0.0, max=1.0, update=on_settings,
        description="Saturation of the random colours (Alias default 0.8)")


def unregister():
    S = bpy.types.Scene
    for p in ("surfcore_orient", "surfcore_orient_mode", "surfcore_random_color", "surfcore_random_saturation"):
        if hasattr(S, p):
            delattr(S, p)
