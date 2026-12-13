# SPDX-License-Identifier: GPL-3.0-or-later
"""Deviation Map (Alias 2027 Evaluate > Deviation Map): the distance from a set of surfaces to a set of meshes
or surfaces, shown as a colour map on the first set (a diagnostic shade: it stays, follows the geometry, and goes
with Shading Off or another diagnostic shade).

Alias' workflow: pick the surfaces, Accept (Enter), pick the meshes or surfaces to measure to, Go (Enter).
Options as Alias 2027 (help page; prefs DeviationMap, lengths there in cm): Acceptable Distance 1 mm (green
within it), Ramp Distance 10 mm (the ramp's end; farther is a solid colour), Absolute Value Ramp off (signed:
the side of the reference's normal is positive), Use Bands off (blended colours). The ramp: green within the
Acceptable Distance, over yellow and orange to red on the positive side, over cyan and blue to purple on the
negative side; the legend is drawn at the left of the view.
Not built: meshes as the coloured set (Alias' Mesh button: mesh to mesh).
"""
import json
import math

import blf
import bpy
import gpu
import numpy as np
from bpy.props import BoolProperty, EnumProperty, StringProperty
from gpu_extras.batch import batch_for_shader

COLOR_ATTR = "sc_deviation"
MAT_NAME = "Surfcore Deviation"
VIEW_KEY = "sc_devmap_view"
BANDS = 5                                  # bands per side with Use Bands
# sRGB 0..255 from the centre (acceptable) outwards
POS = [(0, 255, 0), (255, 255, 0), (255, 128, 0), (255, 0, 0)]
NEG = [(0, 255, 0), (0, 255, 255), (0, 0, 255), (160, 0, 255)]
STATE = {"timer": False, "handle": None, "stats": None}


def _sc():
    from . import sc
    return sc


def _lin(c):
    c = np.asarray(c, dtype=float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _ramp(stops, t, linear=True):
    t = np.clip(np.asarray(t, dtype=float), 0.0, 1.0)
    x = np.linspace(0.0, 1.0, len(stops))
    S = np.asarray(stops, dtype=float)
    rgb = np.stack([np.interp(t, x, S[:, i]) for i in range(3)], axis=1)
    return _lin(rgb) if linear else rgb / 255.0


def colours(d, acceptable, ramp, absolute=False, bands=False, linear=True):
    """Colours of signed distances d (scene units)."""
    d = np.asarray(d, dtype=float)
    a = np.abs(d)
    span = max(ramp - acceptable, 1e-30)
    t = np.clip((a - acceptable) / span, 0.0, 1.0)
    if bands:
        t = np.where(a <= acceptable, 0.0, np.minimum(np.floor(t * BANDS) + 1, BANDS) / BANDS)
    t = np.where(a <= acceptable, 0.0, np.maximum(t, 1e-6))
    pos = _ramp(POS, t, linear)
    if absolute:
        return pos
    neg = _ramp(NEG, t, linear)
    return np.where((d < 0)[:, None], neg, pos)


# --------------------------------------------------------------------------- settings and sets

def sets(scene):
    try:
        s = json.loads(scene.surfcore_devmap_sets or "{}")
    except ValueError:
        s = {}
    return s.get("colour", []), s.get("reference", [])


def set_sets(scene, colour, reference):
    scene.surfcore_devmap_sets = json.dumps({"colour": list(colour), "reference": list(reference)})


def _reference_data(names):
    """Per reference: ('S', surface, loops) or ('M', BVH tree)."""
    from . import is_surface
    from .diagnose import face_of
    out = []
    for n in names:
        ob = bpy.data.objects.get(n)
        if ob is None:
            continue
        if is_surface(ob):
            S, loops = face_of(ob)
            P = np.array(S[6], dtype=float)
            out.append(("S", (S, loops), P.min(0), P.max(0)))
        elif ob.type == 'MESH':
            from mathutils.bvhtree import BVHTree
            deps = bpy.context.evaluated_depsgraph_get()
            ev = ob.evaluated_get(deps)
            me = ev.to_mesh()
            try:
                M = ob.matrix_world
                verts = [M @ v.co for v in me.vertices]
                polys = [tuple(p.vertices) for p in me.polygons]
            finally:
                ev.to_mesh_clear()
            if not polys:
                continue
            V = np.array([tuple(v) for v in verts])
            out.append(("M", BVHTree.FromPolygons(verts, polys), V.min(0), V.max(0)))
    return out


def signed_distances(points, refs):
    """Signed distance of each point to the nearest reference (positive on the side of its normal)."""
    P = np.asarray(points, dtype=float)
    best = np.full(len(P), np.inf)
    sign = np.ones(len(P))
    if not len(P):
        return best
    lo, hi = P.min(0), P.max(0)
    order = sorted(refs, key=lambda r: float(np.linalg.norm(np.maximum(0, np.maximum(r[2] - hi, lo - r[3])))))
    sc = _sc()
    for kind, data, rlo, rhi in order:
        gap = float(np.linalg.norm(np.maximum(0, np.maximum(rlo - hi, lo - rhi))))
        if gap > best.max():
            continue                         # no point can come closer to this one
        if kind == "S":
            S, loops = data
            rows = sc.face_closest_many(S, loops, [tuple(map(float, p)) for p in P])
            Q = np.array([r[2] for r in rows], dtype=float)
            N = np.array([r[4] for r in rows], dtype=float)
            dist = np.array([r[3] for r in rows], dtype=float)
        else:
            Q, N, dist = np.empty_like(P), np.empty_like(P), np.empty(len(P))
            for i, p in enumerate(P):
                loc, nrm, _idx, dd = data.find_nearest(p)
                if loc is None:
                    Q[i], N[i], dist[i] = p, (0, 0, 1), np.inf
                else:
                    Q[i], N[i], dist[i] = tuple(loc), tuple(nrm), dd
        closer = dist < best
        best = np.where(closer, dist, best)
        s = np.where(np.einsum("ij,ij->i", P - Q, N) < 0, -1.0, 1.0)
        sign = np.where(closer, s, sign)
    return best * sign


# --------------------------------------------------------------------------- colouring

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


def colour_object(ob, scene, refs=None):
    """Colour the display of surface ob by its distance to the reference set. Returns the distances."""
    from . import display_child
    disp = display_child(ob)
    if disp is None or disp.type != 'MESH' or not len(disp.data.vertices):
        return None
    if refs is None:
        refs = _reference_data([n for n in sets(scene)[1] if n != ob.name])
    me = disp.data
    co = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", co)
    M = np.array(disp.matrix_world)
    P = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    d = signed_distances(P, refs) if refs else np.full(len(P), np.inf)
    rgb = colours(np.where(np.isfinite(d), d, scene.surfcore_devmap_ramp * 2), scene.surfcore_devmap_acceptable,
                  scene.surfcore_devmap_ramp, scene.surfcore_devmap_absolute, scene.surfcore_devmap_bands)
    rgba = np.concatenate([rgb, np.ones((len(rgb), 1))], axis=1).astype(np.float32)
    c = me.color_attributes.get(COLOR_ATTR)
    if c is not None and (c.domain != 'POINT' or c.data_type != 'FLOAT_COLOR'):
        me.color_attributes.remove(c)
        c = None
    if c is None:
        c = me.color_attributes.new(COLOR_ATTR, 'FLOAT_COLOR', 'POINT')
    c.data.foreach_set("color", rgba.reshape(-1))
    me.color_attributes.active_color = c
    mat = _material()
    if not (len(me.materials) == 1 and me.materials[0] == mat):
        me.materials.clear()
        me.materials.append(mat)
    me.update()
    return d


def apply(scene):
    """Colour every surface of the first set; the statistics (min / max / share within) for the legend."""
    from . import is_surface
    colour, reference = sets(scene)
    refs = _reference_data(reference)
    allv = []
    for n in colour:
        ob = bpy.data.objects.get(n)
        if ob is None or not is_surface(ob):
            continue
        d = colour_object(ob, scene, [r for r, nm in zip(refs, reference) if nm != n] if n in reference else refs)
        if d is not None:
            allv.append(d[np.isfinite(d)])
    v = np.concatenate(allv) if allv else np.zeros(0)
    if scene.surfcore_devmap_absolute:
        v = np.abs(v)
    STATE["stats"] = (float(v.min()), float(v.max()), float(np.mean(np.abs(v) <= scene.surfcore_devmap_acceptable)),
                      len(v)) if len(v) else None
    _tag_redraw()
    return STATE["stats"]


def remove(scene):
    from . import DISPLAY_KEY, cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in scene.objects:
        if ob.get(DISPLAY_KEY) and ob.type == 'MESH':
            me = ob.data
            if any(m is not None and m.name == MAT_NAME for m in me.materials):
                me.materials.clear()
                me.materials.append(cadio.display_material_for(ob, zebra))
    STATE["stats"] = None
    _tag_redraw()


def refresh_object(ob):
    """A display was rebuilt: colour it again while the map is on and it belongs to the first set."""
    scene = bpy.context.scene
    if getattr(scene, "surfcore_devmap", False) and ob.name in sets(scene)[0]:
        try:
            colour_object(ob, scene)
        except (ReferenceError, AttributeError, ValueError):
            pass


def changed(names):
    """Objects changed (depsgraph): colour again after a short pause when one of the sets is among them."""
    scene = bpy.context.scene
    if not getattr(scene, "surfcore_devmap", False) or STATE["timer"]:
        return
    colour, reference = sets(scene)
    if set(names) & (set(colour) | set(reference)):
        STATE["timer"] = True
        bpy.app.timers.register(_recolour, first_interval=0.15)


def _recolour():
    STATE["timer"] = False
    scene = bpy.context.scene
    if getattr(scene, "surfcore_devmap", False):
        try:
            apply(scene)
        except Exception as e:
            print(f"surfcore: deviation map: {e!r}")
    return None


# --------------------------------------------------------------------------- views and switch

def _views():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                yield area, area.spaces.active


def _set_views(scene, on):
    if on:
        saved = {}
        for area, sp in _views():
            sh = sp.shading
            saved[str(area.as_pointer())] = (sh.color_type, sh.light)
            if sh.type == 'SOLID':
                sh.color_type = 'VERTEX'
                sh.light = 'FLAT'
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
    else:
        saved = json.loads(scene.get(VIEW_KEY, "{}"))
        for area, sp in _views():
            old = saved.get(str(area.as_pointer()))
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
    if scene.surfcore_devmap:
        from . import shades_off
        shades_off(scene, "surfcore_devmap")
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def on_settings(self, context):
    if getattr(context.scene, "surfcore_devmap", False):
        apply(context.scene)


# --------------------------------------------------------------------------- the operator

class SURFCORE_OT_deviation_map(bpy.types.Operator):
    """Deviation Map: show the distance between a set of surfaces and a set of meshes or surfaces as a colour map
    on the surfaces"""
    bl_idname = "surfcore.deviation_map"
    bl_label = "Deviation Map"
    bl_options = {'REGISTER', 'UNDO'}
    colour_set: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    reference_set: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    acceptable: bpy.props.FloatProperty(name="Acceptable Distance", default=0.001, min=0.0, unit='LENGTH',
                                        precision=4, description="Deviation below it is green (Alias default 1 mm)")
    ramp: bpy.props.FloatProperty(name="Ramp Distance", default=0.01, min=0.0, unit='LENGTH', precision=4,
                                  description="The ramp's end: larger deviation is shown in a solid colour "
                                              "(Alias default 10 mm)")
    absolute: BoolProperty(name="Absolute Value Ramp", default=False,
                           description="Ignore the direction: show only the size of the deviation")
    bands: BoolProperty(name="Use Bands", default=False, description="Solid bands of colour instead of a blend")

    def sc_then_pick(self, context):
        """Alias: after Accept the tool asks for the second set; Go (Enter) shows the map."""
        if self.reference_set:
            return None
        return "pick the meshes or surfaces to measure to, Enter: Go"

    def sc_second_take(self, context, obs):
        """Go: the objects picked after Accept are the set to measure to (meshes or surfaces)."""
        from . import is_surface
        names = [o.name for o in obs if is_surface(o) or (o.type == 'MESH' and not o.get("sc_display"))]
        self.reference_set = json.dumps(names)
        return bool(names)

    def draw(self, context):
        L = self.layout
        L.prop(self, "ramp")
        L.prop(self, "acceptable")
        L.prop(self, "absolute")
        L.prop(self, "bands")

    def execute(self, context):
        from . import is_surface
        from .prompts import _picked_inputs
        scene = context.scene
        colour = json.loads(self.colour_set or "[]")
        reference = json.loads(self.reference_set or "[]")
        first = getattr(self, "_sc_first", None)
        if not colour and first:
            colour = sorted(n for n in first if (bpy.data.objects.get(n) is not None
                                                 and is_surface(bpy.data.objects[n])))
        if not colour or not reference:        # scripted: the picked surfaces, the last picked object the reference
            picked = _picked_inputs(context)
            if not reference and len(picked) >= 2:
                reference = [picked[-1].name]
                picked = picked[:-1]
            if not colour:
                colour = [o.name for o in picked if is_surface(o) and o.name not in reference]
        if not colour or not reference:
            self.report({'INFO'}, "Deviation Map: pick the surfaces, Enter (Accept), then the meshes or surfaces "
                                  "to measure to, Enter (Go)")
            return {'CANCELLED'}
        self.colour_set, self.reference_set = json.dumps(colour), json.dumps(reference)
        scene.surfcore_devmap_acceptable = self.acceptable
        scene.surfcore_devmap_ramp = max(self.ramp, self.acceptable * 1.0001)
        scene.surfcore_devmap_absolute = self.absolute
        scene.surfcore_devmap_bands = self.bands
        set_sets(scene, colour, reference)
        if scene.surfcore_devmap:
            apply(scene)
        else:
            scene.surfcore_devmap = True
        st = STATE["stats"]
        if st is None:
            self.report({'INFO'}, "Deviation Map: nothing to measure")
        else:
            from .units import mm_per_unit
            mm = mm_per_unit(scene)
            self.report({'INFO'}, f"Deviation Map: {len(colour)} surface(s) to {len(reference)} reference(s): "
                                  f"min {st[0] * mm:.4g} mm, max {st[1] * mm:.4g} mm, {st[2] * 100:.1f} % within "
                                  f"{scene.surfcore_devmap_acceptable * mm:.4g} mm")
        return {'FINISHED'}


def draw_control(layout, context):
    """Deviation Map's controls while the map is shown (Alias' option box sliders: the map follows them)."""
    scene = context.scene
    if not getattr(scene, "surfcore_devmap", False):
        return
    box = layout.box()
    head = box.row()
    head.label(text="Deviation Map", icon='MOD_SMOOTH')
    head.prop(scene, "surfcore_devmap", text="", icon='X', emboss=False, toggle=True)
    col = box.column(align=True)
    col.prop(scene, "surfcore_devmap_ramp")
    col.prop(scene, "surfcore_devmap_acceptable")
    box.prop(scene, "surfcore_devmap_absolute")
    box.prop(scene, "surfcore_devmap_bands")
    colour, reference = sets(scene)
    box.label(text=f"{len(colour)} surface(s) to {len(reference)} reference(s)")


# --------------------------------------------------------------------------- the ramp in the view

def ramp_labels(scene):
    from .units import mm_per_unit
    mm = mm_per_unit(scene)
    r, a = scene.surfcore_devmap_ramp * mm, scene.surfcore_devmap_acceptable * mm
    if scene.surfcore_devmap_absolute:
        return [(0.0, f"{r:.4g}"), (1 - a / r if r else 1.0, f"{a:.4g}"), (1.0, "0")]
    return [(0.0, f"{r:.4g}"), (0.5 - 0.5 * a / r if r else 0.5, f"{a:.4g}"), (0.5, "0"),
            (0.5 + 0.5 * a / r if r else 0.5, f"-{a:.4g}"), (1.0, f"-{r:.4g}")]


def draw_ramp():
    ctx = bpy.context
    scene = ctx.scene
    if not getattr(scene, "surfcore_devmap", False):
        return
    region = ctx.region
    ui = ctx.preferences.system.ui_scale
    tools = next((r for r in ctx.area.regions if r.type == 'TOOLS'), None)
    left = (tools.width if tools is not None and tools.width > 1 else 0) + 10 * ui
    x0, w = left + 4 * ui, 22 * ui
    top, bottom = region.height - 130 * ui, 50 * ui
    if top - bottom < 120 * ui:
        return
    from .units import mm_per_unit
    mm = mm_per_unit(scene)
    r = scene.surfcore_devmap_ramp
    n = 96
    verts, cols, idx = [], [], []
    for k in range(n + 1):
        s = k / n                                            # 0 top .. 1 bottom
        d = r * (1 - s) if scene.surfcore_devmap_absolute else r * (1 - 2 * s)
        c = colours([d * 1.0000001 if abs(d) > 0 else 0.0], scene.surfcore_devmap_acceptable, r,
                    scene.surfcore_devmap_absolute, scene.surfcore_devmap_bands, linear=False)[0]
        y = top - (top - bottom) * s
        verts += [(x0, y), (x0 + w, y)]
        cols += [(*c, 1.0), (*c, 1.0)]
        if k:
            a = 2 * (k - 1)
            idx += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
    sh = gpu.shader.from_builtin('SMOOTH_COLOR')
    gpu.state.blend_set('ALPHA')
    batch_for_shader(sh, 'TRIS', {"pos": verts, "color": cols}, indices=idx).draw(sh)
    gpu.state.blend_set('NONE')
    font = 0
    blf.size(font, 11 * ui)
    blf.color(font, 0.92, 0.92, 0.92, 1.0)
    blf.position(font, left, top + 26 * ui, 0)
    blf.draw(font, "Deviation Map")
    blf.position(font, left, top + 12 * ui, 0)
    blf.draw(font, "Distance [mm]")
    for s, text in ramp_labels(scene):
        y = top - (top - bottom) * s
        blf.position(font, x0 + w + 6 * ui, y - 4 * ui, 0)
        blf.draw(font, text)
    st = STATE["stats"]
    if st is not None:
        blf.position(font, left, bottom - 16 * ui, 0)
        blf.draw(font, f"min {st[0] * mm:.4g}  max {st[1] * mm:.4g}")


def register():
    from .prompts import prepare
    from .units import real_length_property
    bpy.utils.register_class(prepare(SURFCORE_OT_deviation_map))
    S = bpy.types.Scene
    S.surfcore_devmap = BoolProperty(name="Deviation Map", default=False, update=on_toggle,
                                     description="Show the deviation map (a diagnostic shade)")
    S.surfcore_devmap_sets = StringProperty(default="{}")
    S.surfcore_devmap_acceptable = real_length_property(
        "surfcore_devmap_acceptable_m", 0.001, name="Acceptable Distance", min=0.0, precision=4, update=on_settings,
        description="Deviation below it is green (Alias default 1 mm)")
    S.surfcore_devmap_ramp = real_length_property(
        "surfcore_devmap_ramp_m", 0.01, name="Ramp Distance", min=0.0, precision=4, update=on_settings,
        description="The ramp's end: larger deviation is a solid colour (Alias default 10 mm)")
    S.surfcore_devmap_absolute = BoolProperty(name="Absolute Value Ramp", default=False, update=on_settings,
                                              description="Ignore the direction: show only the size of the deviation")
    S.surfcore_devmap_bands = BoolProperty(name="Use Bands", default=False, update=on_settings,
                                           description="Solid bands of colour instead of a blend")
    STATE["handle"] = bpy.types.SpaceView3D.draw_handler_add(draw_ramp, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    if STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], 'WINDOW')
        STATE["handle"] = None
    for p in ("surfcore_devmap", "surfcore_devmap_sets", "surfcore_devmap_acceptable", "surfcore_devmap_ramp",
              "surfcore_devmap_absolute", "surfcore_devmap_bands"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
    bpy.utils.unregister_class(SURFCORE_OT_deviation_map)
