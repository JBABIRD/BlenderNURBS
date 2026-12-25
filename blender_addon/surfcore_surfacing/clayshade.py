# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Clay w/ AO (Alias 2027): the model in one clay colour with ambient occlusion, to judge form.

Alias' defaults (prefs mo_diagnosticshade_clay*): Color (126, 97, 75), Concentration 0.3, Contrast 1.0. Surfcore
shows it with Blender's Solid shading: one colour (the clay colour) lit by a headlight matcap. The 3D views' own shading
settings are kept and put back when the shade is switched off.

The occlusion is not found by the shade (Alias 2027.1, 2026-12-17, alias_check/CLAY_2027.md): Visualization > Ambient
Occlusion > Compute (occlusion.py) stores the open share a of every point, and the shade shows
    colour = clay x (1 - Contrast x (1 - a ^ p)),   p = 0.07 + 0.93 exp(-2.04 Concentration)
(p measured at 0 / 0.1 / 0.3 / 0.6 / 1: 1 / 0.829 / 0.576 / 0.346 / 0.191, the formula within 0.005; a higher Concentration
gives a weaker occlusion). Without Compute, Show Occlusion, Concentration and Contrast change nothing. The colours stand in a
colour attribute of every mesh while the shade is on (Blender shows meshes without one in grey).

Compared with Alias 2027.1 (2026-12-15, alias_check/CLAY_2027.md; a bumpy bicubic plate seen from the same oblique
camera): Alias' clay is never brighter than the clay colour (its brightest pixels (123, 95, 76) where the surface faces
the eye), no highlight, and it darkens toward grazing angles: the tones' 2 / 25 / 50 / 75 % points were R 36 / 69 / 95
/ 105. Blender's studio light gave 64 / 80 / 84 / 88 with a white highlight; a headlight matcap whose brightness is
cos(angle to the eye) ^ 1.5 gives 39 / 71 / 93 / 103 (cos ^ 1: 59 / 89 / 106 / 114, ^ 2: 25 / 59 / 84 / 97). The
matcap is written to the temp folder and loaded for the session (not into the user's studio lights).
"""
import json
import math
import os
import struct
import tempfile
import zlib

import bpy
import numpy as np

from . import occlusion, shadeviews

VIEW_KEY = "sc_clay_view"
COLOR_ATTR = "Surfcore Clay"        # a point's clay colour with its occlusion, while the shade is on
SHOWN_KEY = "sc_clay_shown"         # scene: the colour attributes are written (some mesh has occlusion)
ACTIVE_KEY = "sc_clay_active"       # the mesh's own active colour attribute, put back afterwards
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


def power(concentration):
    """The power of the open share that belongs to a Concentration (fitted to five Alias values)."""
    return 0.07 + 0.93 * math.exp(-2.04 * concentration)


def colours(a, colour, concentration, contrast):
    """Linear RGB of points whose open share is a (an array): Alias' rule, in the 8-bit values seen on the screen."""
    f = 1.0 - min(contrast, 1.0) * (1.0 - np.asarray(a, dtype=float) ** power(concentration))
    c = np.clip(f[:, None] * np.asarray(colour, dtype=float)[None, :], 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def occluded(scene):
    """Does the shade show occlusion: switched on, and computed for some mesh?"""
    return bool(scene.surfcore_clay_ao and occlusion.computed(scene))


def _paint(me, scene):
    """The clay colours of one mesh."""
    if not len(me.vertices) or me.library is not None:
        return
    a = occlusion.values(me)
    if scene.surfcore_clay_ao_only:
        g = np.ones(len(me.vertices)) if a is None else a
        rgb = colours(np.ones(len(g)), (1.0, 1.0, 1.0), 0.0, 0.0) * np.array([_srgb_to_linear(float(x)) for x in g])[:, None]
        if a is None:
            rgb[:] = (1.0, 0.0, 0.0)               # (Alias: "Red - Objects without Occlusion")
    else:
        rgb = colours(np.ones(len(me.vertices)) if a is None else a, scene.surfcore_clay_color,
                      scene.surfcore_clay_concentration, scene.surfcore_clay_contrast)
    c = me.color_attributes.get(COLOR_ATTR)
    if c is None:
        if ACTIVE_KEY not in me:
            me[ACTIVE_KEY] = me.color_attributes.active_color_name or ""
        c = me.color_attributes.new(COLOR_ATTR, 'FLOAT_COLOR', 'POINT')
    c.data.foreach_set("color", np.c_[rgb, np.ones(len(rgb))].astype(np.float32).reshape(-1))
    me.color_attributes.active_color = c
    me.update()


def _wipe(me):
    if me.library is not None:
        return
    c = me.color_attributes.get(COLOR_ATTR)
    if c is not None:
        me.color_attributes.remove(c)
    if ACTIVE_KEY in me:
        old = me.color_attributes.get(me[ACTIVE_KEY])
        if old is not None:
            me.color_attributes.active_color = old
        del me[ACTIVE_KEY]


def paint_all(scene):
    """Every mesh's clay colours written (while occlusion is shown) or taken away."""
    on = scene.surfcore_clay and occluded(scene)
    for me in {o.data for o in occlusion.canvases(scene)}:
        if on:
            _paint(me, scene)
        elif COLOR_ATTR in me.color_attributes or ACTIVE_KEY in me:
            _wipe(me)
    if on:
        scene[SHOWN_KEY] = True
    elif SHOWN_KEY in scene:
        del scene[SHOWN_KEY]
    return on


def refresh_object(ob):
    """A display was made again while the shade is on."""
    scene = bpy.context.scene
    if getattr(scene, "surfcore_clay", False) and scene.get(SHOWN_KEY):     # (asked for every display: no search here)
        from . import display_child
        disp = display_child(ob)
        if disp is not None and disp.type == 'MESH':
            _paint(disp.data, scene)


def _linear_to_srgb(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _apply_views(scene):
    col = tuple(_srgb_to_linear(c) for c in scene.surfcore_clay_color)
    shown = paint_all(scene)
    mc = headlight()
    for _area, sp in _views():
        sh = sp.shading
        sh.type = 'SOLID'
        sh.color_type = 'VERTEX' if shown else 'SINGLE'
        sh.single_color = col
        if shown and scene.surfcore_clay_ao_only:
            sh.light = 'FLAT'
        elif mc:
            sh.light = 'MATCAP'
            sh.studio_light = mc
        else:
            sh.light = 'STUDIO'
        sh.show_cavity = False                     # (Alias: no occlusion before it is computed)


def on_toggle(self, context):
    scene = context.scene
    if scene.surfcore_clay:
        from . import shades_off
        shades_off(scene, "surfcore_clay")                # one diagnostic shade at a time, as Alias
        if VIEW_KEY not in scene:
            saved = {}
            for area, sp in _views():
                sh = sp.shading
                saved[shadeviews.key(area)] = {a: (list(getattr(sh, a)) if a == "single_color" else getattr(sh, a))
                                                 for a in ATTRS}
            scene[VIEW_KEY] = json.dumps(saved)
        _apply_views(scene)
        return
    paint_all(scene)
    try:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
    except ValueError:
        saved = {}
    for sp, old in shadeviews.own(saved, _views(), lambda sh: sh.type == 'SOLID' and sh.color_type in ('SINGLE', 'VERTEX')):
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


def draw_settings(box, scene):
    """The shade's settings under its switch (palette)."""
    box.prop(scene, "surfcore_clay_color")
    box.prop(scene, "surfcore_clay_ao")
    col = box.column()
    col.enabled = scene.surfcore_clay_ao
    col.prop(scene, "surfcore_clay_concentration")
    col.prop(scene, "surfcore_clay_contrast")
    occlusion.draw(col, scene)


PROPS = ("surfcore_clay", "surfcore_clay_color", "surfcore_clay_concentration", "surfcore_clay_contrast", "surfcore_clay_ao",
         "surfcore_clay_ao_only")


def register():
    S = bpy.types.Scene
    S.surfcore_clay = bpy.props.BoolProperty(
        name="Clay w/ AO", default=False, update=on_toggle,
        description="Diagnostic Shade > Clay w/ AO (Alias): the model in one clay colour with ambient occlusion "
                    "(the occlusion after Ambient Occlusion > Compute, as Alias)")
    S.surfcore_clay_color = bpy.props.FloatVectorProperty(
        name="Color", subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, update=on_settings,
        default=(126 / 255, 97 / 255, 75 / 255), description="Clay colour (Alias default 126, 97, 75)")
    S.surfcore_clay_concentration = bpy.props.FloatProperty(
        name="Concentration", default=0.3, min=0.0, max=1.0, update=on_settings,
        description="How much the occlusion keeps to enclosed places: higher is weaker in open corners (Alias default 0.3)")
    S.surfcore_clay_contrast = bpy.props.FloatProperty(
        name="Contrast", default=1.0, min=0.0, max=1.0, update=on_settings,
        description="Strength of the occlusion (Alias default and maximum 1.0)")
    S.surfcore_clay_ao = bpy.props.BoolProperty(
        name="Show Occlusion", default=True, update=on_settings,
        description="Show the ambient occlusion where it was computed (Alias: on)")
    S.surfcore_clay_ao_only = bpy.props.BoolProperty(
        name="Show AO Only", default=False, update=on_settings,
        description="The occlusion as grey values, objects without occlusion red (Alias: in the Compute tool)")


def unregister():
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
