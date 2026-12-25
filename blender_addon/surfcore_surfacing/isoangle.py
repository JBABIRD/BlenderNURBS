# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Iso Angle, as in Alias 2027 (alias_check/ISO_ANGLE_2027.md).

Alias: "Displays highlights from a light source (single or multiple light beams), to see where the reflected
light does not move smoothly." Everything depends on x = n . v (n the surface normal, v the vector), mirrored
about x = 0; measured in Alias on cylinders seen from the top:

  Single    a white band on black where |x| <= Width / 180 (Width in the option window, default 4), with a
            tail outside it of 0.76 exp(-(|x| - Width / 180) / (0.7 Blur)) of the white (Blur default 0.01).
  Double    stripes black / white, Multiple black / white / red, Rainbow red, orange, yellow, green, blue,
            indigo, violet: k colours repeated Number of Bands (N, default 2) times over x = -1 .. 1, mirrored,
            each stripe 2 / (k N) wide, starting with the first colour at |x| = 1. Blur blends the stripe
            edges (about a Gaussian with sigma 0.137 Blur in x).

Drawn per pixel by an emission material on the displayed surfaces in Material Preview (switched on while the
shade is on, with the Standard view transform so the colours are Alias' colours; both are put back after).
"""
import json
import math

import bpy

from . import shadeviews

MAT_NAME = "Surfcore Iso Angle"
VIEW_KEY = "sc_isoang_view"
TYPES = [("SINGLE", "Single", "One highlight band where the surface is at 90 degrees to the vector"),
         ("DOUBLE", "Double", "Black and white stripes"),
         ("MULTIPLE", "Multiple", "Black, white and red stripes"),
         ("RAINBOW", "Rainbow", "Rainbow-coloured stripes")]
PALETTES = {"DOUBLE": [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0)],
            "MULTIPLE": [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (1.0, 0.0, 0.0)],
            "RAINBOW": [(1.0, 0.0, 0.0), (1.0, 127 / 255, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
                        (75 / 255, 0.0, 130 / 255), (142 / 255, 0.0, 1.0)]}
TAIL = 0.7          # Single: the tail's length, x Blur
TAIL_START = 0.76   # Single: the tail's value at the band edge
SIGMA = 0.137       # stripes: the edge blur, x Blur


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def colour(ndotv, kind="SINGLE", width=4.0, bands=2, blur=0.01):
    """Alias' colour (display sRGB, 0 .. 1) for a point with n . v = ndotv: an (n, 3) array (numpy-friendly)."""
    import numpy as np
    a = np.abs(np.atleast_1d(np.asarray(ndotv, dtype=np.float64)))
    if kind == "SINGLE":
        d = np.maximum(a - width / 180.0, 0.0)
        f = np.where(a <= width / 180.0, 1.0, TAIL_START * np.exp(-d / max(TAIL * blur, 1e-9)))
        return np.repeat(f[:, None], 3, axis=1)
    pal = np.array(PALETTES[kind])
    k = len(pal)
    scale = k * bands / 2.0
    s = (1.0 - a) * scale
    i = np.floor(s).astype(int)
    out = pal[i % k].copy()
    sig = SIGMA * blur * scale                          # in stripe units
    if sig > 1e-9:
        smax = scale
        from math import erf
        fr = s - i
        for j in range(len(s)):
            # the nearer real boundary (not the mirror line x = 0 nor the end |x| = 1)
            lo_ok, hi_ok = i[j] > 0, i[j] + 1 < smax - 1e-9
            if fr[j] < 0.5 and lo_ok:
                w = 0.5 * (1.0 + erf(fr[j] / (sig * math.sqrt(2.0))))
                out[j] = w * pal[i[j] % k] + (1.0 - w) * pal[(i[j] - 1) % k]
            elif fr[j] >= 0.5 and hi_ok:
                w = 0.5 * (1.0 + erf((1.0 - fr[j]) / (sig * math.sqrt(2.0))))
                out[j] = w * pal[i[j] % k] + (1.0 - w) * pal[(i[j] + 1) % k]
    return out


# --------------------------------------------------------------------------- the material

def _math(nt, op, a=None, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, x in enumerate((a, b)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = float(x)
        else:
            nt.links.new(x, n.inputs[i])
    return n.outputs[0]


def _ramp_stops(kind, blur, bands):
    """(position, rgb) stops of one colour cycle (positions 0 .. 1 over k stripes) with the edges blurred
    linearly over 2.5 sigma (the slope of the Gaussian edge at its middle)."""
    pal = PALETTES[kind]
    k = len(pal)
    hw = min(1.25 * SIGMA * blur * k * bands / 2.0, 0.49) / k        # half the blend width, in ramp units
    stops = []
    for i, c in enumerate(pal):
        prev = pal[(i - 1) % k]
        if hw > 1e-6:
            if i == 0:
                mid = tuple((p + q) / 2 for p, q in zip(prev, c))
                stops.append((0.0, mid))
            stops.append((i / k + hw, c))
            stops.append(((i + 1) / k - hw, c))
            if i == k - 1:
                stops.append((1.0, tuple((p + q) / 2 for p, q in zip(c, pal[0]))))
        else:
            stops.append((i / k, c))
    return stops


def material(scene):
    """The Iso Angle material, (re)built with the scene's settings."""
    mat = bpy.data.materials.get(MAT_NAME) or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    kind = scene.surfcore_isoang_type
    blur = scene.surfcore_isoang_blur
    bands = scene.surfcore_isoang_bands
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    v = nt.nodes.new("ShaderNodeCombineXYZ")
    x, y, z = scene.surfcore_isoang_vector
    n = (x * x + y * y + z * z) ** 0.5 or 1.0
    v.inputs[0].default_value, v.inputs[1].default_value, v.inputs[2].default_value = x / n, y / n, z / n
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = 'DOT_PRODUCT'
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(v.outputs[0], dot.inputs[1])
    a = _math(nt, 'ABSOLUTE', dot.outputs["Value"])
    em = nt.nodes.new("ShaderNodeEmission")
    if kind == "SINGLE":
        d = _math(nt, 'MAXIMUM', _math(nt, 'SUBTRACT', a, scene.surfcore_isoang_width / 180.0), 0.0)
        f = _math(nt, 'MULTIPLY', _math(nt, 'EXPONENT', _math(nt, 'DIVIDE', d, -max(TAIL * blur, 1e-9))), TAIL_START)
        f = _math(nt, 'MAXIMUM', f, _math(nt, 'LESS_THAN', a, scene.surfcore_isoang_width / 180.0 + 1e-9))
        lin = _math(nt, 'POWER', f, 2.2)                    # the display value f, in linear light
        rgb = nt.nodes.new("ShaderNodeCombineXYZ")
        for i in range(3):
            nt.links.new(lin, rgb.inputs[i])
        nt.links.new(rgb.outputs[0], em.inputs["Color"])
    else:
        k = len(PALETTES[kind])
        scale = k * bands / 2.0
        # s = (1 - |x|) * scale, kept off the two lines that are no stripe edges (|x| = 1 and the mirror x = 0)
        hw = min(1.25 * SIGMA * blur * scale, 0.49)
        s = _math(nt, 'MULTIPLY', _math(nt, 'SUBTRACT', 1.0, a), scale)
        s = _math(nt, 'MINIMUM', _math(nt, 'MAXIMUM', s, hw), scale - hw)
        t = _math(nt, 'DIVIDE', _math(nt, 'FLOORED_MODULO', s, float(k)), float(k))
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        cr = ramp.color_ramp
        cr.interpolation = 'LINEAR' if hw > 1e-6 else 'CONSTANT'
        cr.color_mode = 'RGB'
        stops = _ramp_stops(kind, blur, bands)

        def lin(c):
            return (*[_srgb_to_linear(ch) for ch in c], 1.0)
        els = cr.elements                       # a new ramp has two elements, at 0 and 1
        els[0].position = stops[0][0]
        els[0].color = lin(stops[0][1])
        if stops[-1][0] >= 1.0:
            els[1].color = lin(stops[-1][1])
            inner = stops[1:-1]
        else:
            els[1].color = lin(stops[-1][1])    # constant: the element at 1 only repeats the last colour
            inner = stops[1:]
        for pos, c in inner:                    # added in order: new() keeps the elements sorted
            els.new(pos).color = lin(c)
        nt.links.new(t, ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    from .shadetransp import set_transparency
    set_transparency(mat, getattr(scene, "surfcore_isoang_transp", 0.0))
    return mat


# --------------------------------------------------------------------------- applying it

def active(scene):
    return getattr(scene, "surfcore_isoang_eval", False)


def _displays(scene):
    from . import DISPLAY_KEY
    return [o for o in scene.objects if o.get(DISPLAY_KEY) and o.type == 'MESH']


def apply(scene):
    from .cadio import show_material
    mat = material(scene)
    for ob in _displays(scene):
        show_material(ob, mat)


def remove(scene):
    from . import cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in _displays(scene):
        if cadio.shows(ob, MAT_NAME):
            cadio.show_material(ob, cadio.display_material_for(ob, zebra))


def refresh_object(ob):
    """After a display was rebuilt or made: give it the Iso Angle material while the shade is on."""
    from . import display_child
    from .cadio import show_material
    scene = bpy.context.scene
    if not active(scene):
        return
    disp = display_child(ob) if not ob.get("sc_display") else ob
    if disp is None or disp.type != 'MESH':
        return
    mat = bpy.data.materials.get(MAT_NAME) or material(scene)
    show_material(disp, mat)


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
            saved["views"][shadeviews.key(area)] = sp.shading.type
            if sp.shading.type in ('SOLID', 'WIREFRAME'):
                sp.shading.type = 'MATERIAL'
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
        try:
            scene.view_settings.view_transform = 'Standard'
            scene.view_settings.look = 'None'
        except TypeError:
            pass
    else:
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


def on_toggle(self, context):
    scene = context.scene
    if active(scene):
        from . import shades_off
        shades_off(scene, "surfcore_isoang_eval")         # one diagnostic shade at a time, as Alias
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def on_settings(self, context):
    if active(context.scene):
        apply(context.scene)


class SURFCORE_OT_isoang_vector(bpy.types.Operator):
    """Set the vector of the Iso Angle shade (X / Y / Z or a picked construction vector or plane, as Alias' buttons)"""
    bl_idname = "surfcore.isoang_vector"
    bl_label = "Iso Angle Vector"
    bl_options = {'REGISTER', 'UNDO'}
    axis: bpy.props.EnumProperty(items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""),
                                        ("SELECTION", "Update From Selection", "From the picked construction vector or plane")], default="Z")

    def execute(self, context):
        from .curveval import NO_VECTOR, picked_direction
        v = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}.get(self.axis) or picked_direction(context)
        if v is None:
            self.report({'INFO'}, f"Iso Angle: {NO_VECTOR}")
            return {'CANCELLED'}
        context.scene.surfcore_isoang_vector = v
        return {'FINISHED'}


PROPS = ("surfcore_isoang_eval", "surfcore_isoang_type", "surfcore_isoang_width", "surfcore_isoang_bands",
         "surfcore_isoang_blur", "surfcore_isoang_vector", "surfcore_isoang_transp")


def register():
    bpy.utils.register_class(SURFCORE_OT_isoang_vector)
    S = bpy.types.Scene
    S.surfcore_isoang_eval = bpy.props.BoolProperty(
        name="Iso Angle", default=False, update=on_toggle,
        description="Diagnostic Shade > Iso Angle (Alias): highlights from a light beam (single, double, multiple "
                    "or rainbow bands of n . v) to see where reflected light does not move smoothly")
    S.surfcore_isoang_type = bpy.props.EnumProperty(name="Map Type", items=TYPES, default="SINGLE",
                                                    update=on_settings)
    S.surfcore_isoang_width = bpy.props.FloatProperty(
        name="Width", default=4.0, min=0.0, max=180.0, update=on_settings,
        description="Single: width of the highlight band (Alias default 4; the band is |n . v| <= Width / 180)")
    S.surfcore_isoang_bands = bpy.props.IntProperty(
        name="Number of Bands", default=2, min=1, max=100, update=on_settings,
        description="Double / Multiple / Rainbow: colour cycles over n . v = -1 .. 1 (Alias default 2)")
    S.surfcore_isoang_blur = bpy.props.FloatProperty(
        name="Blur", default=0.01, min=0.0, max=1.0, precision=3, step=0.1, update=on_settings,
        description="Softness of the band and stripe edges (Alias default 0.01)")
    S.surfcore_isoang_vector = bpy.props.FloatVectorProperty(name="Vector", size=3, default=(0.0, 0.0, 1.0),
                                                             update=on_settings)
    S.surfcore_isoang_transp = bpy.props.FloatProperty(name="Transparency", default=0.0, min=0.0, max=1.0,
                                                       update=on_settings, description="Alias: 0")


def unregister():
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
    bpy.utils.unregister_class(SURFCORE_OT_isoang_vector)
