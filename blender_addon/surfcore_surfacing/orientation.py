# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Multi Color > Show Orientation, as in Alias 2027 (alias_check/MULTI_COLOR_2027.md).

Alias shades every surface in its own colour and, with Show Orientation Geometric (or Visual), shows the side of a
surface that faces away from its normal in dark red: measured on Alias' grey surfaces, the back is the front's
shading times about (0.75, 0.27, 0.27). Surfcore has no separate visual orientation (Reverse Visual Surface
Orientation turns the surface itself round), so Visual and Geometric are the same here.

Drawn by one material on the displayed surfaces (Material Preview while on): the front is the surface's own colour
(its colour material, stored as the display's object colour), the back the same shading in Alias' red.
"""
import json

import bpy

MAT_NAME = "Surfcore Orientation"
VIEW_KEY = "sc_orient_view"
BACK = (0.523, 0.06, 0.06)          # Alias: x (0.75, 0.27, 0.27) in display values, here in linear light
MODES = [("GEOMETRIC", "Geometric", "The back of every surface (against its normals) in red"),
         ("VISUAL", "Visual", "As Geometric (Surfcore turns surfaces round instead of flagging them)")]


def material():
    mat = bpy.data.materials.get(MAT_NAME)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(MAT_NAME)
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
    sock[("B", 'RGBA')].default_value = (*BACK, 1.0)
    nt.links.new(geo.outputs["Backfacing"], sock[("Factor", 'VALUE')])
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.35
    nt.links.new(next(o for o in tint.outputs if o.enabled and o.type == 'RGBA'), bsdf.inputs["Base Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    return mat


def active(scene):
    return getattr(scene, "surfcore_orient", False)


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
    disp.color = _front_colour(disp)
    if len(disp.data.materials) != 1 or disp.data.materials[0] is not mat:
        disp.data.materials.clear()
        disp.data.materials.append(mat)


def apply(scene):
    mat = material()
    for ob in _displays(scene):
        _put(ob, mat)


def remove(scene):
    from . import cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in _displays(scene):
        me = ob.data
        if any(m is not None and m.name == MAT_NAME for m in me.materials):
            me.materials.clear()
            me.materials.append(cadio.display_material_for(ob, zebra))


def refresh_object(ob):
    """After a display was rebuilt or made: the orientation material while it is on."""
    from . import display_child
    if not active(bpy.context.scene):
        return
    disp = display_child(ob) if not ob.get("sc_display") else ob
    if disp is not None and disp.type == 'MESH':
        _put(disp, material())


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


OTHERS = ("surfcore_zebra", "surfcore_curv_eval", "surfcore_draft_eval", "surfcore_iso_eval", "surfcore_isoang_eval")


def on_toggle(self, context):
    scene = context.scene
    if active(scene):
        for p in OTHERS:                                   # one diagnostic shade at a time, as Alias
            if getattr(scene, p, False):
                setattr(scene, p, False)
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def register():
    S = bpy.types.Scene
    S.surfcore_orient = bpy.props.BoolProperty(
        name="Show Orientation", default=False, update=on_toggle,
        description="Diagnostic Shade > Multi Color > Show Orientation (Alias): every surface in its colour, the side "
                    "against its normals in red")
    S.surfcore_orient_mode = bpy.props.EnumProperty(name="Mode", items=MODES, default="GEOMETRIC")


def unregister():
    S = bpy.types.Scene
    for p in ("surfcore_orient", "surfcore_orient_mode"):
        if hasattr(S, p):
            delattr(S, p)
