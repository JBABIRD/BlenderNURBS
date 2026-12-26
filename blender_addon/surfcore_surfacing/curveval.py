# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Curvature Evaluation and Surface Evaluation > Draft Angle as in Alias 2027
(alias_check/CURVATURE_EVAL_2027.md, alias_check/DRAFT_EVAL_2027.md).

Draft Angle: the draft angle a = asin(n . d) (n the surface normal du x dv, d the pull direction) colours
each point: blue a > Pos Draft Angle, cyan within Pos Tolerance below it, green a < Neg Draft Angle, yellow
within Neg Tolerance above it, red otherwise (out of draft); a switched-off side is red. The display's points keep their
angle (DRAFT_ATTR); a material of its own compares it with the limits at every pixel (Material Preview), so the borders
between the colours are sharp, as Alias', and another limit only changes the material.

Curvature Evaluation:

Every surface is coloured by its curvature with Alias' default radius ramp: 11 colours from magenta
(small positive radius) over blue and cyan to green ("flat") and over yellow and orange to red (small
negative radius). A curvature k (1/mm) sits on the ramp at s = sign(k) 0.5 exp(-R / R0) from "flat", R
the radius 1/|k| (Gaussian: 1/|K| in mm^2), R0 = 200 mm x Curvature Color Scale (Gaussian: R0^2); the ramp
labels are R = R0 ln(0.5 / s). Positive: the surface bends towards its normal (du x dv). The colours are
flat (unlit), as in Alias; the ramp is drawn at the left of the view."""

import math

import blf
import bpy
import gpu
import numpy as np

from . import shadeviews
from gpu_extras.batch import batch_for_shader

BATCH = 512                         # surfaces coloured at once
UV_ATTR = "sc_uv"
COLOR_ATTR = "sc_curvature"
MAT_NAME = "Surfcore Curvature"
DRAFT_ATTR = "sc_draft"             # a display point's draft angle in degrees
DRAFT_MAT = "Surfcore Draft Angle"
VIEW_KEY = "sc_curv_view"           # the Solid view settings before the evaluation (restored when it ends)

# Alias' default ramp, top (position 0) to bottom (1), sRGB 0..255, read in Alias 2027
RAMP = [(255, 0, 127), (193, 0, 255), (58, 0, 255), (0, 140, 255), (0, 255, 200), (0, 255, 100),
        (0, 255, 0), (150, 255, 0), (255, 200, 0), (255, 100, 0), (255, 0, 0)]
R0_MM = 200.0

TYPES = [("V", "Crv V", "Normal curvature along the surface's V direction"),
         ("U", "Crv U", "Normal curvature along the surface's U direction"),
         ("Z", "Crv Z", "Normal curvature along Z (projected onto the surface)"),
         ("Y", "Crv Y", "Normal curvature along Y (projected onto the surface)"),
         ("X", "Crv X", "Normal curvature along X (projected onto the surface)"),
         ("MEAN", "Mean", "The average of the two principal curvatures"),
         ("GAUSS", "Gaussian", "The product of the two principal curvatures"),
         ("PMIN", "Princ. Min", "The principal curvature of the flattest curves through each point"),
         ("PMAX", "Princ. Max", "The principal curvature of the steepest curves through each point (Alias default)")]
HEADERS = {"PMAX": "Max. Curvature", "PMIN": "Min. Curvature", "GAUSS": "Gaussian Curvature",
           "MEAN": "Mean Curvature", "U": "U Curvature", "V": "V Curvature", "X": "X Curvature",
           "Y": "Y Curvature", "Z": "Z Curvature"}


def _srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def ramp_position(k_mm, kind, scale=1.0):
    """Position 0 (top) .. 1 (bottom) on the ramp of curvature values k (1/mm; Gaussian 1/mm^2)."""
    k = np.asarray(k_mm, dtype=np.float64)
    r0 = R0_MM * scale
    if kind == "GAUSS":
        r0 = r0 * r0
    with np.errstate(divide='ignore', over='ignore'):
        val = np.where(np.abs(k) > 0, 1.0 / np.abs(k), np.inf)
        s = np.sign(k) * 0.5 * np.exp(-val / r0)
    return 0.5 - s


def ramp_colors(t, linear=True):
    """RGB (0..1) at ramp positions t, blended between the 11 colours in sRGB as Alias does (its shades
    fit sRGB blending exactly); `linear` converts the result for Blender's colour attributes."""
    t = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0) * (len(RAMP) - 1)
    i = np.minimum(t.astype(np.int64), len(RAMP) - 2)
    f = (t - i)[..., None]
    tab = np.array(RAMP, dtype=np.float64) / 255.0
    c = tab[i] * (1.0 - f) + tab[i + 1] * f
    return _srgb_to_linear(c) if linear else c


# Use Bands and the radius limits after Alias' help: "solid bands of color instead of slowly varying colors"; a radius below the Min.
# Radius Limit red, the rest "a different color". Not compared with Alias: the bands' borders (here half way between the ramp's
# colours), the other colour (here the ramp's flat green), and red for a radius above the Max. Radius Limit.
LIMIT_COLORS = ((255, 0, 0), (0, 255, 100))             # over the limit, within it


def band_colors(t, linear=True):
    """RGB (0..1) at ramp positions t with Use Bands: the nearest of the 11 colours."""
    i = np.floor(np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0) * (len(RAMP) - 1) + 0.5).astype(np.int64)
    c = np.array(RAMP, dtype=np.float64)[np.minimum(i, len(RAMP) - 1)] / 255.0
    return _srgb_to_linear(c) if linear else c


def radius_limit(scene):
    """("MIN" or "MAX", the limit in mm) when a radius limit is on (Min. for Princ. Max, Max. for Princ. Min), else None."""
    from . import mm_per_unit
    kind = scene.surfcore_curv_type
    if kind == "PMAX" and scene.surfcore_curv_min_on:
        return "MIN", scene.surfcore_curv_min_radius * mm_per_unit(scene)
    if kind == "PMIN" and scene.surfcore_curv_max_on:
        return "MAX", scene.surfcore_curv_max_radius * mm_per_unit(scene)
    return None


def value_colors(k_mm, kind, scene):
    """The colours (linear) of curvatures in 1/mm (Gaussian 1/mm^2) by the scene's settings."""
    return _colors(k_mm, kind, *_look(kind, scene))


def _look(kind, scene):
    """The scene's settings that colour curvatures of `kind`: (radius limit or None, colour scale, Use Bands)."""
    lim = radius_limit(scene) if kind == scene.surfcore_curv_type else None
    return lim, scene.surfcore_curv_scale, scene.surfcore_curv_bands


def _colors(k_mm, kind, lim, scale, bands):
    if lim is not None:
        k = np.abs(np.asarray(k_mm, dtype=np.float64))
        over = k * lim[1] > 1.0 if lim[0] == "MIN" else k * lim[1] < 1.0
        tab = _srgb_to_linear(np.array(LIMIT_COLORS, dtype=np.float64) / 255.0)
        return np.where(over[..., None], tab[0], tab[1])
    t = ramp_position(k_mm, kind, scale)
    return band_colors(t) if bands else ramp_colors(t)


def _rgba(k_mm, kind, scene, part=20000):
    """value_colors as Blender's colour attributes take them (float32, with alpha); many at once a part on each core (numpy lets
    other threads run while it calculates; Blender's data are read here, not in the threads)."""
    import os
    from concurrent.futures import ThreadPoolExecutor
    look = _look(kind, scene)
    out = np.ones((len(k_mm), 4), dtype=np.float32)

    def fill(a):
        out[a:a + part, :3] = _colors(k_mm[a:a + part], kind, *look)
    if len(k_mm) <= part:
        fill(0)
        return out
    with ThreadPoolExecutor(min(os.cpu_count() or 1, 8)) as pool:
        list(pool.map(fill, range(0, len(k_mm), part)))
    return out


def ramp_blocks(scene):
    """What the ramp shows in solid colours: ([(top, bottom, sRGB 0..1)], [(position, label)]), or None for the blended ramp."""
    lim = radius_limit(scene)
    if lim is not None:
        over, within = (tuple(x / 255.0 for x in c) for c in LIMIT_COLORS)
        first, second = (over, within) if lim[0] == "MIN" else (within, over)           # small radii at the top, as on the ramp
        return [(0.0, 0.5, first), (0.5, 1.0, second)], [(0.5, f"{lim[1]:.3f}")]
    if not scene.surfcore_curv_bands:
        return None
    n = len(RAMP) - 1
    edges = [0.0] + [(i + 0.5) / n for i in range(n)] + [1.0]
    return ([(a, b, tuple(x / 255.0 for x in c)) for a, b, c in zip(edges, edges[1:], RAMP)],
            [(i / n, t) for i, t in enumerate(ramp_labels(scene.surfcore_curv_type, scene.surfcore_curv_scale))])


def ramp_labels(kind, scale=1.0):
    """The ramp's labels at its 11 colours, as Alias shows them (radius values in mm, Gaussian mm^2)."""
    r0 = R0_MM * scale
    if kind == "GAUSS":
        r0 = r0 * r0
    out = []
    for k in range(len(RAMP)):
        s = 0.5 - k / (len(RAMP) - 1)
        if abs(s) < 1e-12:
            out.append("flat")
        elif abs(abs(s) - 0.5) < 1e-12:
            out.append("0.000" if s > 0 else "-0.000")
        else:
            out.append(f"{math.copysign(r0 * math.log(0.5 / abs(s)), s):.3f}")
    return out


# Alias 2027 Draft Angle colours (sRGB 0..255, read on its flat shading)
DRAFT_COLORS = {"in_pos": (0, 0, 250), "tol_pos": (32, 230, 230), "in_neg": (0, 250, 0),
                "tol_neg": (230, 230, 32), "out": (250, 0, 0)}


def draft_angles(normals, pull):
    """Draft angle in degrees of unit normals against the pull direction."""
    d = np.asarray(pull, dtype=np.float64)
    d = d / (np.linalg.norm(d) or 1.0)
    return np.degrees(np.arcsin(np.clip(np.asarray(normals, dtype=np.float64) @ d, -1.0, 1.0)))


def draft_classes(a, pos_on=True, pos_angle=1.0, pos_tol=0.0, neg_on=True, neg_angle=-1.0, neg_tol=0.0):
    """Alias' class names for draft angles `a` (degrees), see the module text."""
    # a face exactly at a limit is out of draft (Alias); rounding keeps that independent of float noise
    a = np.round(np.asarray(a, dtype=np.float64), 6)
    out = np.full(a.shape, "out", dtype=object)
    if pos_on:
        out[(a > pos_angle - pos_tol) & (a <= pos_angle) & (pos_tol > 0)] = "tol_pos"
        out[a > pos_angle] = "in_pos"
    if neg_on:
        out[(a < neg_angle + neg_tol) & (a >= neg_angle) & (neg_tol > 0)] = "tol_neg"
        out[a < neg_angle] = "in_neg"
    return out


def active(scene):
    """The diagnostic shade of this module that is on: "CURV", "DRAFT" or None."""
    if getattr(scene, "surfcore_curv_eval", False):
        return "CURV"
    if getattr(scene, "surfcore_draft_eval", False):
        return "DRAFT"
    return None


# --------------------------------------------------------------------------- per object

def store_uv(me, uvs):
    """Keep each display vertex's (u, v) on the mesh (the curvature is evaluated there)."""
    a = me.attributes.get(UV_ATTR)
    if a is not None and (a.domain != 'POINT' or a.data_type != 'FLOAT2'):
        me.attributes.remove(a)
        a = None
    if a is None:
        a = me.attributes.new(UV_ATTR, 'FLOAT2', 'POINT')
    flat = np.asarray(uvs, dtype=np.float32).reshape(-1)
    if len(flat) == 2 * len(me.vertices):
        a.data.foreach_set("vector", flat)


def _material():
    mat = bpy.data.materials.get(MAT_NAME)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = COLOR_ATTR
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(attr.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs[0])
    return mat


def _draft_material(scene):
    """The Draft Angle material, (re)built with the scene's limits: draft_classes at every pixel."""
    mat = bpy.data.materials.get(DRAFT_MAT) or bpy.data.materials.new(DRAFT_MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = DRAFT_ATTR

    def rgba(key):
        return (*_srgb_to_linear(np.array(DRAFT_COLORS[key], dtype=np.float64) / 255.0).tolist(), 1.0)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgba("out")
    last = None

    def where(op, limit, key):
        nonlocal last
        m = nt.nodes.new("ShaderNodeMath")
        m.operation = op
        nt.links.new(attr.outputs["Fac"], m.inputs[0])
        m.inputs[1].default_value = limit
        mix = nt.nodes.new("ShaderNodeMixRGB")
        mix.inputs["Color1"].default_value, mix.inputs["Color2"].default_value = rgba("out"), rgba(key)
        nt.links.new(m.outputs[0], mix.inputs["Fac"])
        if last is not None:
            nt.links.new(last, mix.inputs["Color1"])
        last = mix.outputs[0]
        nt.links.new(last, em.inputs["Color"])
    eps = 1e-4                                  # a face exactly at a limit is out of draft (Alias), whatever the rounding
    a, t = scene.surfcore_draft_pos_angle, scene.surfcore_draft_pos_tol
    if scene.surfcore_draft_pos_on:
        if t > 0:
            where('GREATER_THAN', a - t + eps, "tol_pos")
        where('GREATER_THAN', a + eps, "in_pos")
    a, t = scene.surfcore_draft_neg_angle, scene.surfcore_draft_neg_tol
    if scene.surfcore_draft_neg_on:
        if t > 0:
            where('LESS_THAN', a + t - eps, "tol_neg")
        where('LESS_THAN', a - eps, "in_neg")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    from .shadetransp import set_transparency
    set_transparency(mat, getattr(scene, "surfcore_eval_transp", 0.0))
    return mat


def _set_draft(disp, angles, mat):
    """The draft angles of a display's points, and the material that shows them."""
    from .cadio import show_material
    me = disp.data
    a = me.attributes.get(DRAFT_ATTR)
    if a is not None and (a.domain != 'POINT' or a.data_type != 'FLOAT'):
        me.attributes.remove(a)
        a = None
    if a is None:
        a = me.attributes.new(DRAFT_ATTR, 'FLOAT', 'POINT')
    a.data.foreach_set("value", np.asarray(angles, dtype=np.float32))
    show_material(disp, mat)
    me.update()


def colour_object(ob, scene):
    """Colour the display of surface `ob` by its curvature or draft angle."""
    colour_objects([ob], scene)


def colour_objects(obs, scene):
    """The same for many surfaces: the curvatures of BATCH at a time are computed together, on all cores."""
    kind = None if active(scene) == "DRAFT" else scene.surfcore_curv_type
    draft = None if kind else bpy.data.materials.get(DRAFT_MAT) or _draft_material(scene)
    for a in range(0, len(obs), BATCH):
        faces = [f for f in map(_samples, obs[a:a + BATCH]) if f is not None]
        if not faces:
            continue
        if kind is None:
            for disp, S, uv in faces:
                try:
                    _pts, nrm = sc_core().surface_eval(S, list(map(tuple, uv.tolist())))
                except ValueError:
                    continue
                _set_draft(disp, draft_angles(nrm, tuple(scene.surfcore_draft_vector)), draft)
            continue
        try:
            got = sc_core().surface_curvatures([(S, uv.tobytes()) for _d, S, uv in faces], kind)
        except ValueError:                      # one bad surface: each by itself, so that only that one is left out
            got = []
            for _d, S, uv in faces:
                try:
                    got += sc_core().surface_curvatures([(S, uv.tobytes())], kind)
                except ValueError:
                    got.append(None)
        faces, got = [f for f, b in zip(faces, got) if b is not None], [b for b in got if b is not None]
        from . import mm_per_unit
        mm = mm_per_unit(scene)                 # world units -> mm (curvature 1/length; Gaussian 1/length^2)
        k = np.frombuffer(b"".join(got), dtype=np.float64)
        rgba, mat, at = _rgba(k / (mm * mm) if kind == "GAUSS" else k / mm, kind, scene), _material(), 0
        for disp, _S, uv in faces:
            _paint(disp, rgba[at:at + len(uv)], mat)
            at += len(uv)


def sc_core():
    from . import sc
    return sc


def _samples(ob):
    """(display, surface by its visual normal, (u, v) of the display's points (n, 2)), or None without a display."""
    from . import _mat, cage_array, display_child, surf_def
    from .surfedit import domain, reverse_u
    from .visual import opposite
    disp = display_child(ob)
    if disp is None or disp.type != 'MESH':
        return None
    me = disp.data
    a = me.attributes.get(UV_ATTR)
    if a is None or len(me.vertices) == 0:
        return None
    uv = np.empty(2 * len(me.vertices), dtype=np.float32)
    a.data.foreach_get("vector", uv)
    uv = uv.reshape(-1, 2).astype(np.float64)
    d, m = surf_def(ob), _mat(ob)               # (surface_tuple(ob, True) without its lists: a third of the time)
    pts = (cage_array(ob) @ m[:3, :3].T + m[:3, 3]).tolist()
    S = (d["du"], d["dv"], d["ku"], d["kv"], d["nu"], d["nv"], list(map(tuple, pts)), d.get("w"))
    if opposite(ob):                            # by the visual normal, as Alias (U reversed: the parameters with it)
        (u0, u1), _v = domain(S)
        S = reverse_u(S)
        uv[:, 0] = u0 + u1 - uv[:, 0]
    return disp, S, uv


def _paint(disp, rgba, mat):
    """The colours (n, 4; float32) of a display's points, and the material that shows them."""
    from .cadio import show_material
    me = disp.data
    c = me.color_attributes.get(COLOR_ATTR)
    if c is not None and (c.domain != 'POINT' or c.data_type != 'FLOAT_COLOR'):
        me.color_attributes.remove(c)
        c = None
    if c is None:
        c = me.color_attributes.new(COLOR_ATTR, 'FLOAT_COLOR', 'POINT')
    c.data.foreach_set("color", rgba.reshape(-1))
    me.color_attributes.active_color = c
    show_material(disp, mat)
    me.update()


def shade_on(scene):
    from . import DIAG_SHADES
    return any(getattr(scene, p, False) for p in DIAG_SHADES)


def refresh_object(ob):
    """Called after a display was rebuilt: colour it again while the evaluation is on."""
    scene = bpy.context.scene
    if not shade_on(scene):
        return
    if active(scene):
        try:
            colour_object(ob, scene)
        except (ReferenceError, AttributeError):
            pass
    from . import cadio, clayshade, contact, devmap, isoangle, isophotes, lighttunnel, orientation, usertexture
    if getattr(scene, "surfcore_zebra", False):
        cadio.show_zebra(ob)
    for mod in (isophotes, isoangle, lighttunnel, usertexture, orientation, devmap, contact, clayshade):
        try:
            mod.refresh_object(ob)
        except (ReferenceError, AttributeError):
            pass


def _surfaces(scene):
    from . import is_surface
    return [o for o in scene.objects if is_surface(o)]


def apply(scene):
    from .nametable import objects_by_name
    from .shadetransp import set_transparency
    if active(scene) == "DRAFT":
        _draft_material(scene)
    else:
        set_transparency(_material(), getattr(scene, "surfcore_eval_transp", 0.0))
    with objects_by_name():                         # (each surface's display: one name table)
        colour_objects(_surfaces(scene), scene)
    _tag_redraw()


def remove(scene):
    from . import DISPLAY_KEY, cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in scene.objects:
        if ob.get(DISPLAY_KEY) and ob.type == 'MESH':
            a = ob.data.attributes.get(DRAFT_ATTR)
            if a is not None:
                ob.data.attributes.remove(a)
            if cadio.shows(ob, MAT_NAME) or cadio.shows(ob, DRAFT_MAT):
                cadio.show_material(ob, cadio.display_material_for(ob, zebra))
    _tag_redraw()


# --------------------------------------------------------------------------- Solid view: flat attribute colours

def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def _set_views(scene, on):
    import json
    if on:
        saved = {}
        for area, sp in _views():
            sh = sp.shading
            saved[shadeviews.key(area)] = (sh.color_type, sh.light)
            if sh.type == 'SOLID':
                sh.color_type = 'VERTEX'
                sh.light = 'FLAT'
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
    else:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
        for sp, old in shadeviews.own(saved, _views(), shadeviews.flat_vertex):
            if old is not None:
                try:
                    sp.shading.color_type, sp.shading.light = old
                except TypeError:
                    pass
        if VIEW_KEY in scene:
            del scene[VIEW_KEY]


def _tag_redraw():
    for area, _sp in _views():
        area.tag_redraw()


def on_toggle(self, context):
    scene = context.scene
    if scene.surfcore_curv_eval:
        from . import shades_off
        shades_off(scene, "surfcore_curv_eval")           # one diagnostic shade at a time, as Alias
        _set_views(scene, True)
        apply(scene)
    else:
        _set_views(scene, False)
        if not active(scene):
            remove(scene)


def on_draft_toggle(self, context):
    from . import isoangle, shades_off
    scene = context.scene
    if scene.surfcore_draft_eval:
        shades_off(scene, "surfcore_draft_eval")
        isoangle._set_views(scene, True)                  # drawn per pixel: Material Preview
        apply(scene)
    else:
        isoangle._set_views(scene, False)
        if not active(scene):
            remove(scene)


def on_settings(self, context):
    if active(context.scene):
        apply(context.scene)


def on_limits(self, context):
    """A limit of Draft Angle: the angles stay, only the material changes."""
    if active(context.scene) == "DRAFT":
        _draft_material(context.scene)
        _tag_redraw()


# --------------------------------------------------------------------------- the ramp in the view

def draw_ramp():
    ctx = bpy.context
    scene = ctx.scene
    if not getattr(scene, "surfcore_curv_eval", False) or not scene.surfcore_curv_ramp:
        return
    region = ctx.region
    ui = ctx.preferences.system.ui_scale
    # right of the toolbar (it overlaps the view), below the view's name text
    tools = next((r for r in ctx.area.regions if r.type == 'TOOLS'), None)
    left = (tools.width if tools is not None and tools.width > 1 else 0) + 10 * ui
    x0, w = left + 4 * ui, 22 * ui
    top, bottom = region.height - 130 * ui, 50 * ui
    if top - bottom < 120 * ui:
        return
    n = 64
    verts, cols, idx = [], [], []
    blocks = ramp_blocks(scene)
    for a, b, c in blocks[0] if blocks else ():
        i = len(verts)
        verts += [(x, top - (top - bottom) * t) for t in (a, b) for x in (x0, x0 + w)]
        cols += [(*c, 1.0)] * 4
        idx += [(i, i + 1, i + 3), (i, i + 3, i + 2)]
    for k in range(0 if blocks else n + 1):
        t = k / n
        y = top - (top - bottom) * t
        c = ramp_colors([t], linear=False)[0]
        verts += [(x0, y), (x0 + w, y)]
        cols += [(*c, 1.0), (*c, 1.0)]
        if k:
            a = 2 * (k - 1)
            idx += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
    sh = gpu.shader.from_builtin('SMOOTH_COLOR')
    batch = batch_for_shader(sh, 'TRIS', {"pos": verts, "color": cols}, indices=idx)
    gpu.state.blend_set('ALPHA')
    batch.draw(sh)
    line = gpu.shader.from_builtin('UNIFORM_COLOR')
    ym = (top + bottom) / 2
    lb = batch_for_shader(line, 'LINES', {"pos": [(x0, ym), (x0 + w, ym)]})
    line.uniform_float("color", (0.0, 0.0, 0.0, 1.0))
    lb.draw(line)
    gpu.state.blend_set('NONE')
    font = 0
    blf.size(font, 11 * ui)
    blf.color(font, 0.92, 0.92, 0.92, 1.0)
    kind = scene.surfcore_curv_type
    blf.position(font, left, top + 26 * ui, 0)
    blf.draw(font, HEADERS.get(kind, "Curvature"))
    blf.position(font, left, top + 12 * ui, 0)
    blf.draw(font, "Radius values [mm²]" if kind == "GAUSS" else "Radius values [mm]")
    labels = blocks[1] if blocks else [(i / (len(RAMP) - 1), t) for i, t in enumerate(ramp_labels(kind, scene.surfcore_curv_scale))]
    for at, text in labels:
        y = top - (top - bottom) * at
        blf.position(font, x0 + w + 6 * ui, y - 4 * ui, 0)
        blf.draw(font, text)


def picked_direction(context):
    """Update From Selection: the direction of the picked construction vector, or the normal of the picked construction plane (the
    active one first), or None."""
    obs = [o for o in context.selected_objects if o.get("sc_construction") in ("VECTOR", "PLANE")]
    if not obs:
        return None
    ob = context.view_layer.objects.active
    ob = ob if ob in obs else obs[-1]
    return tuple(ob.matrix_world.to_3x3().col[2].normalized())


NO_VECTOR = "pick a construction vector or plane first"


class SURFCORE_OT_draft_vector(bpy.types.Operator):
    """Set the pull direction of the Draft Angle evaluation (X / Y / Z, the view direction, or a picked construction vector or plane)"""
    bl_idname = "surfcore.draft_vector"
    bl_label = "Pull Direction"
    bl_options = {'REGISTER', 'UNDO'}
    axis: bpy.props.EnumProperty(items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""),
                                        ("VIEW", "View", "Towards the viewer of the 3D view"),
                                        ("SELECTION", "Update From Selection", "From the picked construction vector or plane")], default="Z")

    def execute(self, context):
        v = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}.get(self.axis)
        if self.axis == "SELECTION":
            v = picked_direction(context)
            if v is None:
                self.report({'INFO'}, f"Draft Angle: {NO_VECTOR}")
                return {'CANCELLED'}
        if v is None:
            rv3d = getattr(context, "region_data", None)
            if rv3d is None:
                for area, sp in _views():
                    rv3d = sp.region_3d
                    break
            if rv3d is None:
                return {'CANCELLED'}
            c = rv3d.view_rotation.to_matrix().col[2]
            v = (float(c[0]), float(c[1]), float(c[2]))
        context.scene.surfcore_draft_vector = v
        return {'FINISHED'}


_handle = None


def register():
    global _handle
    bpy.utils.register_class(SURFCORE_OT_draft_vector)
    S = bpy.types.Scene
    S.surfcore_curv_eval = bpy.props.BoolProperty(
        name="Curvature Evaluation", default=False, update=on_toggle,
        description="Diagnostic Shade > Curvature Evaluation (Alias): colour the surfaces by their curvature")
    S.surfcore_curv_type = bpy.props.EnumProperty(name="Type", items=TYPES, default="PMAX", update=on_settings)
    S.surfcore_curv_scale = bpy.props.FloatProperty(
        name="Curvature Color Scale", default=1.0, min=0.01, max=100.0, update=on_settings,
        description="Scales the radius ramp to show finer details of curvature variation (Alias default 1)")
    S.surfcore_curv_ramp = bpy.props.BoolProperty(name="Radius Ramp", default=True, update=lambda s, c: _tag_redraw(),
                                                  description="Show the colour ramp with its radius values")
    # Alias' defaults: dn_radius_threshold 0.5, dn_max_radius_threshold 1000 (mm), both off; mb_curva_ramp_use_bands 0
    from .units import real_length_property
    S.surfcore_curv_bands = bpy.props.BoolProperty(
        name="Use Bands", default=False, update=on_settings, description="Solid bands of colour instead of slowly varying colours (Alias: off)")
    S.surfcore_curv_min_on = bpy.props.BoolProperty(
        name="Min. Radius Limit", default=False, update=on_settings,
        description="Princ. Max: places with a radius below the limit in one colour, the rest in another (Alias: off)")
    S.surfcore_curv_min_radius = real_length_property("surfcore_curv_min_m", 0.0005, name="Min. Radius Limit", min=0.0, precision=4,
                                                      update=on_settings, description="Alias: 0.5 mm")
    S.surfcore_curv_max_on = bpy.props.BoolProperty(
        name="Max. Radius Limit", default=False, update=on_settings,
        description="Princ. Min: places with a radius above the limit in one colour, the rest in another (Alias: off)")
    S.surfcore_curv_max_radius = real_length_property("surfcore_curv_max_m", 1.0, name="Max. Radius Limit", min=0.0, precision=4,
                                                      update=on_settings, description="Alias: 1000 mm")
    # Surface Evaluation > Draft Angle (Alias 2027 defaults)
    S.surfcore_draft_eval = bpy.props.BoolProperty(
        name="Draft Angle", default=False, update=on_draft_toggle,
        description="Diagnostic Shade > Surface Evaluation > Draft Angle (Alias): colour the surfaces by their draft "
                    "against the pull direction (blue / green in draft, red out of draft)")
    S.surfcore_draft_pos_on = bpy.props.BoolProperty(name="Positive Draft", default=True, update=on_limits)
    S.surfcore_draft_pos_angle = bpy.props.FloatProperty(name="Pos Draft Angle", default=1.0, min=-90.0, max=90.0,
                                                         update=on_limits, description="Degrees")
    S.surfcore_draft_pos_tol = bpy.props.FloatProperty(name="Pos Tolerance", default=0.0, min=0.0, max=90.0,
                                                       update=on_limits,
                                                       description="Degrees below Pos Draft Angle shown cyan (0: none)")
    S.surfcore_draft_neg_on = bpy.props.BoolProperty(name="Negative Draft", default=True, update=on_limits)
    S.surfcore_draft_neg_angle = bpy.props.FloatProperty(name="Neg Draft Angle", default=-1.0, min=-90.0, max=90.0,
                                                         update=on_limits, description="Degrees")
    S.surfcore_draft_neg_tol = bpy.props.FloatProperty(name="Neg Tolerance", default=0.0, min=0.0, max=90.0,
                                                       update=on_limits,
                                                       description="Degrees above Neg Draft Angle shown yellow (0: none)")
    S.surfcore_draft_vector = bpy.props.FloatVectorProperty(name="Pull Direction", size=3, default=(0.0, 0.0, 1.0),
                                                            update=on_settings)
    S.surfcore_eval_transp = bpy.props.FloatProperty(
        name="Transparency", default=0.0, min=0.0, max=1.0, update=on_settings,
        description="Curvature Evaluation and Draft Angle (Alias' Surface Evaluation): 0")
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_ramp, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    bpy.utils.unregister_class(SURFCORE_OT_draft_vector)
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    for p in ("surfcore_curv_eval", "surfcore_curv_type", "surfcore_curv_scale", "surfcore_curv_ramp",
              "surfcore_curv_bands", "surfcore_curv_min_on", "surfcore_curv_min_radius", "surfcore_curv_max_on", "surfcore_curv_max_radius",
              "surfcore_draft_eval", "surfcore_draft_pos_on", "surfcore_draft_pos_angle", "surfcore_draft_pos_tol",
              "surfcore_draft_neg_on", "surfcore_draft_neg_angle", "surfcore_draft_neg_tol", "surfcore_draft_vector",
              "surfcore_eval_transp"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
