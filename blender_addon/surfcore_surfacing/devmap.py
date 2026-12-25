# SPDX-License-Identifier: GPL-3.0-or-later
"""Deviation Map (Alias 2027 Evaluate > Deviation Map): the distance from a set of surfaces to a set of meshes
or surfaces, shown as a colour map on the first set (a diagnostic shade: it stays, follows the geometry, and goes
with Shading Off or another diagnostic shade).

Alias' workflow: pick the surfaces, Accept (Enter), pick the meshes or surfaces to measure to, Go (Enter).
Options as Alias 2027 (help page; prefs DeviationMap, lengths there in cm): Acceptable Distance 1 mm (green
within it), Ramp Distance 10 mm (the ramp's end; farther is a solid colour), Absolute Value Ramp off (signed:
the side of the reference's normal is positive), Use Bands off (blended colours). Colours measured in Alias
2027.1 (2026-12-13): green within the Acceptable Distance; beyond it yellow (255, 255, 0) to red on the positive
side, blue (0, 0, 255) to magenta on the negative side, linear up to the Ramp Distance and the end colour beyond;
Absolute Value Ramp: yellow to red for both sides; Use Bands: three bands per side (yellow / orange (255, 127, 0)
/ red, blue / violet (127, 0, 255) / magenta). Alias draws no legend; the sidebar box shows min and max.
Meshes can be the coloured set too (Alias' Mesh button). Mesh Smooth, Mesh Positioning and Mesh Collar show their result with
this map (`show`; their Show Deviation Map), with Alias' Auto Ramp: the ramp ends at the greatest deviation, and the
Acceptable Distance is a tenth of it where everything would be green.
"""
import json

import bpy
import numpy as np

from . import shadeviews
from bpy.props import BoolProperty, StringProperty

COLOR_ATTR = "sc_deviation"
MAT_NAME = "Surfcore Deviation"
VIEW_KEY = "sc_devmap_view"
BANDS = 3                                  # bands per side with Use Bands (Alias 2027: three)
# sRGB 0..255, measured in Alias 2027: green within the Acceptable Distance; beyond it a linear ramp from the
# first colour (just past Acceptable) to the second (at Ramp Distance and beyond)
GREEN = (0, 255, 0)
POS = [(255, 255, 0), (255, 0, 0)]         # the reference's normal side: yellow .. red
NEG = [(0, 0, 255), (255, 0, 255)]         # the other side: blue .. magenta
SLOTS_KEY = "sc_devmap_slots"              # a coloured mesh object's own material slots: JSON [[link, material], ...]
ACTIVE_KEY = "sc_devmap_active"            # and the name of the colour attribute that was its active one
BEFORE = "_sc_before"                      # mesh datablocks with a mesh as it was before a tool (reference "=name")
STATE = {"timer": False, "stats": None, "range": None, "sig": {}, "names": set(), "views": None}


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
    """Colours of signed distances d (scene units), as Alias 2027 draws them: green up to the Acceptable Distance;
    then t = (|d| - acceptable) / (ramp - acceptable) clipped to 0..1 on the ramp yellow -> red (positive: the
    reference's normal side) or blue -> magenta (negative); Absolute Value Ramp: the positive ramp for both; Use
    Bands: three solid bands per side (the ramp's colours at t = 0, 1/2, 1)."""
    d = np.asarray(d, dtype=float)
    a = np.abs(d)
    span = max(ramp - acceptable, 1e-30)
    t = np.clip((a - acceptable) / span, 0.0, 1.0)
    if bands:
        t = np.minimum(np.floor(t * BANDS), BANDS - 1) / (BANDS - 1)
    pos = _ramp(POS, t, linear)
    neg = pos if absolute else _ramp(NEG, t, linear)
    out = np.where((d < 0)[:, None], neg, pos)
    green = _lin(np.array([GREEN]))[0] if linear else np.array(GREEN, dtype=float) / 255.0
    return np.where((a <= acceptable)[:, None], green[None, :], out)


# --------------------------------------------------------------------------- settings and sets

def sets(scene):
    try:
        s = json.loads(scene.surfcore_devmap_sets or "{}")
    except ValueError:
        s = {}
    return s.get("colour", []), s.get("reference", [])


def set_sets(scene, colour, reference, region=False):
    """region: on meshes only the picked faces are measured, the rest stays grey."""
    scene.surfcore_devmap_sets = json.dumps({"colour": list(colour), "reference": list(reference),
                                             **({"region": True} if region else {})})


def _reference_data(names):
    """Per reference: ('S', (surface, loops)) or ('M', its triangles in world space: meshcore.Tree), and its box."""
    from . import is_surface
    from . import meshcore as mc
    from .diagnose import face_of
    out = []
    for n in names:
        if n[0] in "=<":                          # a mesh as it was, in world space
            me = bpy.data.meshes.get(n[1:])
            if me is not None and len(me.polygons):
                V = mc.positions(me)
                out.append(("M", mc.Tree(V, *mc.faces(me)), V.min(0), V.max(0)))
            continue
        ob = bpy.data.objects.get(n)
        if ob is None:
            continue
        if is_surface(ob):
            S, loops = face_of(ob)
            P = np.array(S[6], dtype=float)
            out.append(("S", (S, loops), P.min(0), P.max(0)))
        elif ob.type == 'MESH':
            with mc.shown(ob) as me:
                if not len(me.polygons):
                    continue
                V = mc.world(ob, mc.positions(me))
                T, F = mc.faces(me)
            if mc.mirrored(ob):                   # the side Blender shows outside is the positive one
                T = T[:, [0, 2, 1]]
            out.append(("M", mc.Tree(V, T, F), V.min(0), V.max(0)))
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
            Q, N, _i = data.nearest(P)
            dist = np.linalg.norm(P - Q, axis=1)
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


def plain_mesh(ob):
    """A mesh object that is not part of a surface or curve (nor a polyline of Surface Evaluate's Visual)."""
    return ob is not None and ob.type == 'MESH' and not ob.get("sc_display") and not any(k in ob for k in ("sc_surface", "sc_curve", "sc_visual"))


def _canvas(ob):
    """The mesh object that carries ob's colours: a surface's display, a mesh itself."""
    from . import SPARSE_KEY, display_child, rebuild_display
    if plain_mesh(ob):
        return ob
    disp = display_child(ob)
    if disp is not None and disp.type == 'MESH' and SPARSE_KEY in disp.data:
        rebuild_display(ob, full=True)              # a plane's display has no points inside: nothing to measure there
        disp = display_child(ob)
    return disp


def measures(ob):
    """Is the map on and `ob` one of the surfaces it colours?"""
    scene = bpy.context.scene
    return bool(getattr(scene, "surfcore_devmap", False)) and ob.name in sets(scene)[0]


def _range(scene, most):
    """(Acceptable Distance, Ramp Distance) in use; Auto Ramp: from the greatest deviation."""
    acc, ramp = scene.surfcore_devmap_acceptable, scene.surfcore_devmap_ramp
    if scene.surfcore_devmap_auto and most > 0.0:
        ramp = most
        acc = acc if most > acc else 0.1 * most
    return acc, ramp


def _own_slots(ob, mat):
    """Show a mesh with the map's material; its own materials stay in the mesh (the slots are linked to the object). Before the
    map's colours become the active ones."""
    if SLOTS_KEY not in ob:
        ob[SLOTS_KEY] = json.dumps([[s.link, s.material.name if s.material else None] for s in ob.material_slots])
        for i, s in enumerate(ob.material_slots):
            if s.link == 'OBJECT' and s.material is not None:
                ob[f"{SLOTS_KEY}_{i}"] = s.material      # (itself: nothing else may use it, and it can be renamed)
        c = ob.data.color_attributes.active_color
        if c is not None:
            ob[ACTIVE_KEY] = c.name
    if not len(ob.material_slots):                       # (also when they went since: a linked copy given back, the user)
        ob.data.materials.append(None)
    for s in ob.material_slots:
        if s.link != 'OBJECT' or s.material != mat:
            s.link = 'OBJECT'
            s.material = mat


def _give_back(ob):
    """A coloured mesh gets its own materials back and loses the colours."""
    was = json.loads(ob[SLOTS_KEY])
    for i, (link, name) in enumerate(was):
        own = ob.pop(f"{SLOTS_KEY}_{i}", None)
        if i < len(ob.material_slots):
            s = ob.material_slots[i]
            s.material = own or bpy.data.materials.get(name) if link == 'OBJECT' and name else None
            s.link = link
    for s in list(ob.material_slots)[len(was):]:         # (slots added since)
        s.material = None
        s.link = 'DATA'
    if not was and len(ob.data.materials) == 1 and ob.data.materials[0] is None:
        ob.data.materials.clear()                   # (pop() leaves the object an empty slot)
    del ob[SLOTS_KEY]
    c = ob.data.color_attributes.get(COLOR_ATTR)
    if c is not None:
        ob.data.color_attributes.remove(c)
    if ACTIVE_KEY in ob:
        c = ob.data.color_attributes.get(ob[ACTIVE_KEY])
        if c is not None:
            ob.data.color_attributes.active_color = c
        del ob[ACTIVE_KEY]


def colour_object(ob, scene, refs=None, d=None):
    """Colour the display of a surface, or a mesh, by its distance to the reference set (d: the distances, measured already).
    Returns the distances."""
    from .cadio import show_material
    disp = _canvas(ob)
    if disp is None or disp.type != 'MESH' or not len(disp.data.vertices):
        return None
    me = disp.data
    if d is None:
        d = distances(ob, scene, refs)
    if STATE["range"] is None or not scene.surfcore_devmap_auto:
        STATE["range"] = _range(scene, float(np.abs(d[np.isfinite(d)]).max(initial=0.0)))
    if me.is_editmode:                               # (its colours cannot be written now: it gets them when it leaves Edit Mode)
        STATE["sig"].pop(ob.name, None)
        return d
    acc, ramp = STATE["range"]
    rgb = np.array(colours(np.where(np.isfinite(d), d, ramp * 2), acc, ramp, scene.surfcore_devmap_absolute,
                           scene.surfcore_devmap_bands))
    rgb[np.isnan(d)] = 0.3                           # outside the region
    rgba = np.concatenate([rgb, np.ones((len(rgb), 1))], axis=1).astype(np.float32)
    c = me.color_attributes.get(COLOR_ATTR)
    if c is not None and (c.domain != 'POINT' or c.data_type != 'FLOAT_COLOR'):
        me.color_attributes.remove(c)
        c = None
    if c is None:
        c = me.color_attributes.new(COLOR_ATTR, 'FLOAT_COLOR', 'POINT')
    c.data.foreach_set("color", rgba.reshape(-1))
    mat = _material()
    if disp is ob:
        _own_slots(ob, mat)
    me.color_attributes.active_color = c
    if disp is ob:
        STATE["sig"][ob.name] = _signature(ob)
    else:
        show_material(disp, mat)
    me.update()
    return d


def _points(ob):
    """The vertices that get a colour, in world space."""
    disp = _canvas(ob)
    co = np.empty(3 * len(disp.data.vertices))
    disp.data.vertices.foreach_get("co", co)
    M = np.array(disp.matrix_world)
    return co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]


def distances(ob, scene, refs=None):
    """Signed distance of every coloured vertex to the reference set."""
    if refs is None:
        refs = _reference_data([n for n in sets(scene)[1] if n != ob.name])
    P = _points(ob)
    d = signed_distances(P, refs) if refs else np.full(len(P), np.inf)
    for n in sets(scene)[1]:
        me = bpy.data.meshes.get(n[1:]) if n[0] == "<" and plain_mesh(ob) else None
        if me is not None:
            d = _from_before(ob, P, me, d)
    if plain_mesh(ob) and json.loads(scene.surfcore_devmap_sets or "{}").get("region"):
        from .meshposition import region_verts
        out = np.full(len(P), np.nan)
        on = region_verts(ob.data)
        out[on] = d[on]
        d = out
    return d


def _from_before(ob, P, me, d):
    """Mesh Reduce: the vertices that stay lie on the mesh before, so the mesh before is measured to the one now: each of its
    vertices gives its deviation to the corners of the triangle nearest to it; the greatest one counts."""
    from . import meshcore as mc
    _V, T, _F = mc.arrays(ob)
    if not len(T):
        return d
    Q = mc.positions(me)
    at, N, i = mc.Tree(P, T).nearest(Q)
    off = at - Q                                             # from the mesh before to the one now
    size = np.linalg.norm(off, axis=1)
    order = np.argsort(size, kind="stable")                  # the greatest is written last
    v = np.where((off * N).sum(1) < 0.0, -size, size)
    out = np.where(np.isfinite(d), d, 0.0)
    far = np.zeros(len(P))
    far[T[i[order]].ravel()] = np.repeat(v[order], 3)
    return np.where(np.abs(far) > np.abs(out), far, out)


def _signature(ob):
    """Tells whether a mesh's points have changed (colouring it changes the mesh as well)."""
    return hash(_points(ob).astype(np.float32).tobytes())


def keep_before(V, T):
    """A mesh as it is now (world points, triangles) as a reference for the map; returns the reference's name."""
    from .meshcore import fill_mesh
    _drop_before()
    me = fill_mesh(bpy.data.meshes.new(BEFORE), V, T)
    me.use_fake_user = True                          # kept with the file while the map uses it
    return "=" + me.name


def _drop_before():
    """Remove the kept meshes that no scene's map refers to."""
    used = {n[1:] for sc in bpy.data.scenes for n in (sets(sc)[1] if getattr(sc, "surfcore_devmap", False) else ())}
    for me in [m for m in bpy.data.meshes if m.name.startswith(BEFORE) and m.name not in used]:
        bpy.data.meshes.remove(me)


def keep_all_before(parts, back=False):
    """keep_before for several meshes [(name, world points, triangles)] as one reference; back: see _from_before."""
    n = np.cumsum([0] + [len(p[1]) for p in parts])
    name = keep_before(np.concatenate([p[1] for p in parts]), np.concatenate([p[2] + k for p, k in zip(parts, n)]))
    return ["<" + name[1:] if back else name]


def _set_auto(scene, on):
    """Auto Ramp on / off without colouring again (the caller does that)."""
    STATE["wait"] = True
    try:
        scene.surfcore_devmap_auto = on
    finally:
        STATE["wait"] = False


def show(scene, colour, reference, region=False):
    """The map for a tool's result (Show Deviation Map): Auto Ramp, colour and reference as names, region as in set_sets."""
    set_sets(scene, colour, reference, region)
    _set_auto(scene, True)
    if scene.surfcore_devmap:
        apply(scene)
    else:
        scene.surfcore_devmap = True
    return STATE["stats"]


def apply(scene):
    """Colour every surface and mesh of the first set; the statistics (min / max / share within) for the legend."""
    from . import is_surface
    colour, reference = sets(scene)
    refs = _reference_data(reference)
    allv = []
    for ob in scene.objects:
        if SLOTS_KEY in ob and ob.name not in colour:
            _give_back(ob)                          # it was in the set before
    for n in colour:
        ob = bpy.data.objects.get(n)
        disp = _canvas(ob) if ob is not None and (is_surface(ob) or plain_mesh(ob)) else None
        if disp is None or disp.type != 'MESH' or not len(disp.data.vertices):
            continue
        allv.append((ob, distances(ob, scene, [r for r, nm in zip(refs, reference) if nm != n] if n in reference else refs)))
    v = np.concatenate([d[np.isfinite(d)] for _o, d in allv]) if allv else np.zeros(0)
    STATE["range"] = _range(scene, float(np.abs(v).max(initial=0.0)))
    for ob, d in allv:
        colour_object(ob, scene, d=d)
    if scene.surfcore_devmap_absolute:
        v = np.abs(v)
    STATE["stats"] = (float(v.min()), float(v.max()), float(np.mean(np.abs(v) <= STATE["range"][0])),
                      len(v)) if len(v) else None
    _tag_redraw()
    return STATE["stats"]


def remove(scene):
    from . import DISPLAY_KEY, cadio
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in scene.objects:
        if SLOTS_KEY in ob:
            _give_back(ob)
        if ob.get(DISPLAY_KEY) and ob.type == 'MESH':
            if cadio.shows(ob, MAT_NAME):
                cadio.show_material(ob, cadio.display_material_for(ob, zebra))
    _drop_before()
    STATE["stats"], STATE["sig"] = None, {}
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
    if not getattr(scene, "surfcore_devmap", False):
        return
    colour, reference = sets(scene)
    hit = set(names) & (set(colour) | set(reference))
    if hit:
        STATE["names"] |= hit
        if STATE["timer"]:
            return
        STATE["timer"] = True
        bpy.app.timers.register(_recolour, first_interval=0.15)


def _recolour():
    STATE["timer"] = False
    scene = bpy.context.scene
    names, STATE["names"] = STATE["names"], set()
    # a mesh coloured just now reports a change of its own: only when its points have moved
    names = [n for n in names if not plain_mesh(bpy.data.objects.get(n)) or
             STATE["sig"].get(n) != _signature(bpy.data.objects[n])]
    if names and getattr(scene, "surfcore_devmap", False):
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
            saved[shadeviews.key(area)] = (sh.color_type, sh.light)
            if sh.type == 'SOLID':
                sh.color_type = 'VERTEX'
                sh.light = 'FLAT'
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
            STATE["views"] = scene[VIEW_KEY]        # (an undo takes the scene's copy away)
    else:
        saved = json.loads(scene.get(VIEW_KEY) or STATE["views"] or "{}")
        STATE["views"] = None
        for sp, old in shadeviews.own(saved, _views(), shadeviews.flat_vertex):
            if old is not None:
                try:
                    sp.shading.color_type, sp.shading.light = old
                except TypeError:
                    pass
        if VIEW_KEY in scene:
            del scene[VIEW_KEY]


@bpy.app.handlers.persistent
def _on_undo(*_args):
    """An undo has taken the map away: the views get their own shading back."""
    scene = bpy.context.scene
    if STATE["views"] and not getattr(scene, "surfcore_devmap", False):
        _set_views(scene, False)


@bpy.app.handlers.persistent
def _on_load(*_args):
    STATE.update(stats=None, range=None, sig={}, names=set(), views=None, timer=False)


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
    if getattr(context.scene, "surfcore_devmap", False) and not STATE.get("wait"):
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
                                                 and (is_surface(bpy.data.objects[n]) or plain_mesh(bpy.data.objects[n]))))
        if not colour or not reference:        # scripted: the picked surfaces, the last picked object the reference
            picked = _picked_inputs(context)
            if not reference and len(picked) >= 2:
                reference = [picked[-1].name]
                picked = picked[:-1]
            if not colour:
                colour = [o.name for o in picked if (is_surface(o) or plain_mesh(o)) and o.name not in reference]
        if not colour or not reference:
            self.report({'INFO'}, "Deviation Map: pick the surfaces, Enter (Accept), then the meshes or surfaces "
                                  "to measure to, Enter (Go)")
            return {'CANCELLED'}
        self.colour_set, self.reference_set = json.dumps(colour), json.dumps(reference)
        _set_auto(scene, False)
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
                                  f"{STATE['range'][0] * mm:.4g} mm")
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
    col.prop(scene, "surfcore_devmap_auto")
    sub = col.column(align=True)
    sub.enabled = not scene.surfcore_devmap_auto
    sub.prop(scene, "surfcore_devmap_ramp")
    col.prop(scene, "surfcore_devmap_acceptable")
    box.prop(scene, "surfcore_devmap_absolute")
    box.prop(scene, "surfcore_devmap_bands")
    colour, reference = sets(scene)
    box.label(text=f"{len(colour)} surface(s) or mesh(es) to {len(reference)} reference(s)")
    st = STATE["stats"]
    if st is not None:
        from .units import mm_per_unit
        mm = mm_per_unit(scene)
        box.label(text=f"min {st[0] * mm:.4g} mm, max {st[1] * mm:.4g} mm")
        if scene.surfcore_devmap_auto and STATE["range"]:
            box.label(text=f"green to {STATE['range'][0] * mm:.4g} mm, ramp to {STATE['range'][1] * mm:.4g} mm")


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
    S.surfcore_devmap_auto = BoolProperty(
        name="Auto Ramp", default=False, update=on_settings,
        description="The ramp ends at the greatest deviation; where that is within the Acceptable Distance, green ends at a "
                    "tenth of it (Alias: on in the mesh tools)")
    S.surfcore_devmap_absolute = BoolProperty(name="Absolute Value Ramp", default=False, update=on_settings,
                                              description="Ignore the direction: show only the size of the deviation")
    S.surfcore_devmap_bands = BoolProperty(name="Use Bands", default=False, update=on_settings,
                                           description="Solid bands of colour instead of a blend")
    for hl in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        hl.append(_on_undo)
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    for hl in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if _on_undo in hl:
            hl.remove(_on_undo)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    for p in ("surfcore_devmap", "surfcore_devmap_sets", "surfcore_devmap_acceptable", "surfcore_devmap_ramp",
              "surfcore_devmap_absolute", "surfcore_devmap_bands", "surfcore_devmap_auto"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
    bpy.utils.unregister_class(SURFCORE_OT_deviation_map)
