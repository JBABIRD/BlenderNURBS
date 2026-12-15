# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Clay w/ AO (Alias 2027): the model in one clay colour with ambient occlusion, to judge form.

Alias' defaults (prefs mo_diagnosticshade_clay*): Color (126, 97, 75), Concentration 0.3, Contrast 1.0. Surfcore
shows it with Blender's Solid shading: one colour (the clay colour) lit by a headlight matcap and cavity shading
(world and screen space, valleys only) for the occlusion; Contrast sets the cavity's valley strength. The 3D views'
own shading settings are kept and put back when the shade is switched off.

Compared with Alias 2027.1 (2026-12-15, alias_check/CLAY_2027.md; a bumpy bicubic plate seen from the same oblique
camera): Alias' clay is never brighter than the clay colour (its brightest pixels (123, 95, 76) where the surface faces
the eye), no highlight, and it darkens toward grazing angles: the tones' 2 / 25 / 50 / 75 % points were R 36 / 69 / 95
/ 105. Blender's studio light gave 64 / 80 / 84 / 88 with a white highlight; a headlight matcap whose brightness is
cos(angle to the eye) ^ 1.5 gives 39 / 71 / 93 / 103 (cos ^ 1: 59 / 89 / 106 / 114, ^ 2: 25 / 59 / 84 / 97). The
matcap is written to the temp folder and loaded for the session (not into the user's studio lights).
"""
import json
import os
import struct
import tempfile
import zlib

import bpy

VIEW_KEY = "sc_clay_view"
HEADLIGHT = "surfcore_clay_headlight.png"
FALLOFF = 1.5                       # brightness cos(angle to the eye) ** FALLOFF, fitted to Alias 2027.1
ATTRS = ("type", "color_type", "single_color", "light", "studio_light", "show_cavity", "cavity_type", "cavity_valley_factor",
         "cavity_ridge_factor", "curvature_valley_factor", "curvature_ridge_factor")


def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def headlight_values(n=256):
    """Rows of 8-bit grey values of the headlight matcap: cos(angle to the eye) ** FALLOFF inside the unit disc,
    stored with gamma 2.2 as Blender reads matcap PNGs."""
    rows = []
    for j in range(n):
        y = (j + 0.5) / n * 2 - 1
        row = []
        for i in range(n):
            x = (i + 0.5) / n * 2 - 1
            r2 = x * x + y * y
            v = (1.0 - r2) ** (0.5 * FALLOFF) if r2 < 1.0 else 0.0
            row.append(int(v ** (1 / 2.2) * 255 + 0.5))
        rows.append(row)
    return rows


def _write_png(path, rows):
    """A grey 8-bit PNG (plain zlib, no image datablock)."""
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def headlight():
    """The name of the headlight matcap, written and loaded for this session when needed (None if it fails)."""
    sls = bpy.context.preferences.studio_lights
    for sl in sls:
        if sl.name == HEADLIGHT:
            return sl.name
    path = os.path.join(tempfile.gettempdir(), HEADLIGHT)
    try:
        _write_png(path, headlight_values())
        return sls.load(path, 'MATCAP').name
    except (OSError, RuntimeError, ValueError) as e:
        print(f"surfcore: clay headlight matcap: {e!r}")
        return None


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _apply_views(scene):
    col = tuple(_srgb_to_linear(c) for c in scene.surfcore_clay_color)
    f = scene.surfcore_clay_contrast
    mc = headlight()
    for _area, sp in _views():
        sh = sp.shading
        sh.type = 'SOLID'
        sh.color_type = 'SINGLE'
        sh.single_color = col
        if mc:
            sh.light = 'MATCAP'
            sh.studio_light = mc
        else:
            sh.light = 'STUDIO'
        sh.show_cavity = True
        sh.cavity_type = 'BOTH'
        sh.cavity_valley_factor = sh.curvature_valley_factor = min(2.0, f)
        sh.cavity_ridge_factor = sh.curvature_ridge_factor = 0.0          # Alias' clay is never brighter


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
                    "(Blender's Solid shading: a headlight matcap as Alias' clay, cavity for the occlusion)")
    S.surfcore_clay_color = bpy.props.FloatVectorProperty(
        name="Color", subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, update=on_settings,
        default=(126 / 255, 97 / 255, 75 / 255), description="Clay colour (Alias default 126, 97, 75)")
    S.surfcore_clay_concentration = bpy.props.FloatProperty(
        name="Concentration", default=0.3, min=0.0, max=1.0, update=on_settings,
        description="Alias default 0.3 (its effect on Alias' occlusion is not known; not used here)")
    S.surfcore_clay_contrast = bpy.props.FloatProperty(
        name="Contrast", default=1.0, min=0.0, max=2.0, update=on_settings,
        description="Strength of the occlusion (Alias default 1.0)")


def unregister():
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
