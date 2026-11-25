# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Clay w/ AO (Alias 2027): the model in one clay colour with ambient occlusion, to judge form.

Alias' defaults (prefs mo_diagnosticshade_clay*): Color (126, 97, 75), Concentration 0.3, Contrast 1.0. Surfcore
shows it with Blender's Solid shading: one colour (the clay colour), studio light and cavity shading (world and
screen space) for the occlusion; Contrast sets the cavity's valley and ridge strength. The 3D views' own shading
settings are kept and put back when the shade is switched off. An approximation: not compared pixel by pixel.
"""
import json

import bpy

VIEW_KEY = "sc_clay_view"
ATTRS = ("type", "color_type", "single_color", "light", "show_cavity", "cavity_type", "cavity_valley_factor",
         "cavity_ridge_factor", "curvature_valley_factor", "curvature_ridge_factor")


def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _apply_views(scene):
    col = tuple(_srgb_to_linear(c) for c in scene.surfcore_clay_color)
    f = scene.surfcore_clay_contrast
    for _area, sp in _views():
        sh = sp.shading
        sh.type = 'SOLID'
        sh.color_type = 'SINGLE'
        sh.single_color = col
        sh.light = 'STUDIO'
        sh.show_cavity = True
        sh.cavity_type = 'BOTH'
        sh.cavity_valley_factor = sh.curvature_valley_factor = min(2.0, f)
        sh.cavity_ridge_factor = sh.curvature_ridge_factor = min(2.0, f * (1.0 - scene.surfcore_clay_concentration))


def on_toggle(self, context):
    scene = context.scene
    if scene.surfcore_clay:
        from . import shades_off
        shades_off(scene, "surfcore_clay")                # one diagnostic shade at a time, as Alias
        if VIEW_KEY not in scene:
            saved = {}
            for area, sp in _views():
                sh = sp.shading
                saved[str(area.as_pointer())] = {a: (list(getattr(sh, a)) if a == "single_color" else getattr(sh, a))
                                                 for a in ATTRS}
            scene[VIEW_KEY] = json.dumps(saved)
        _apply_views(scene)
        return
    try:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
    except ValueError:
        saved = {}
    for area, sp in _views():
        old = saved.get(str(area.as_pointer()))
        if not old:
            continue
        for a in ATTRS:
            try:
                setattr(sp.shading, a, old[a])
            except (TypeError, KeyError, AttributeError):
                pass
    if VIEW_KEY in scene:
        del scene[VIEW_KEY]


def on_settings(self, context):
    if getattr(context.scene, "surfcore_clay", False):
        _apply_views(context.scene)


PROPS = ("surfcore_clay", "surfcore_clay_color", "surfcore_clay_concentration", "surfcore_clay_contrast")


def register():
    S = bpy.types.Scene
    S.surfcore_clay = bpy.props.BoolProperty(
        name="Clay w/ AO", default=False, update=on_toggle,
        description="Diagnostic Shade > Clay w/ AO (Alias): the model in one clay colour with ambient occlusion "
                    "(Blender's Solid shading with cavity)")
    S.surfcore_clay_color = bpy.props.FloatVectorProperty(
        name="Color", subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, update=on_settings,
        default=(126 / 255, 97 / 255, 75 / 255), description="Clay colour (Alias default 126, 97, 75)")
    S.surfcore_clay_concentration = bpy.props.FloatProperty(
        name="Concentration", default=0.3, min=0.0, max=1.0, update=on_settings,
        description="Alias default 0.3 (here: less ridge highlighting as it grows)")
    S.surfcore_clay_contrast = bpy.props.FloatProperty(
        name="Contrast", default=1.0, min=0.0, max=2.0, update=on_settings,
        description="Strength of the occlusion (Alias default 1.0)")


def unregister():
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
