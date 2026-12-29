# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick tools and display commands in the style of a Class-A surfacing workflow.

Pick tool mouse convention (while the "Pick" tool is active):
    click            pick only this (everything else is deselected)
    Ctrl + click     add to the selection
    click on empty   deselect everything
    drag / Ctrl+drag the same with a box
    middle click     add          right click   remove
What gets picked depends on the pick mode (scene.surfcore_pick_mode):
    OBJECT, CURVES, SURFACES, TEMPLATE  -> whole objects (object mode)
    CV                                  -> control points (edit mode)
    HULL                                -> whole rows/columns of control points (edit mode)
Shaded surfaces are picked by clicking anywhere on them (the click is mapped
from the displayed surface to its control-point cage).
"""
import json

import bmesh
import numpy as np
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, StringProperty
from . import viewmath as view3d_utils
from mathutils import Matrix, Vector

from .nametable import block_memo, objects_by_name
from .tips import tip

PICK_MODES = [
    ("OBJECT", "Object", "Pick whole objects of any type"),
    ("CURVES", "Curves", "Pick curve objects only"),
    ("SURFACES", "Surfaces", "Pick surfaces only"),
    ("TEMPLATE", "Template", "Pick templated (reference) objects only"),
    ("REFERENCE", "Pick Reference", "Pick objects of reference files only (Blender: objects linked from other "
                                    ".blend files, read only)"),
    ("CV", "CV", "Pick control points"),
    ("HULL", "Hull", "Pick whole hull lines (rows or columns of control points)"),
    ("CHAIN", "Chain", "Pick Chain: a surface and every surface reached over edges within the G0/G1 tolerances"),
    ("EDGE", "Edge", "Pick surface edges and trim edges (for the tools that take edges); picked edges are drawn yellow"),
    ("COS", "Curve on Surface", "Pick curves on surface only"),
    ("LOCATOR", "Locator", "Pick locators (distance, angle, radius ...) only"),
    ("COMPONENT", "Component", "Pick Component: the types set in its option box (Curves, Surfaces, Shells ...), "
                               "single objects inside groups"),
    ("FACE", "Face", "Pick the four corner CVs of a hull face (Controls ON)"),
    ("FACE_LOOP", "Face Loop", "Pick the CVs along a loop of hull faces: click a hull edge, the two CV rows at its "
                               "ends are picked across the whole surface (Controls ON)"),
    ("CLOUD", "Cloud", "Pick point clouds (a click on one of its points picks the whole cloud)"),
    ("SUBDIV", "Subdiv", "Pick subdivision objects only (meshes with a Subdivision Surface modifier)"),
    ("SHADER", "Pick by Shader", "A click on a surface picks every surface with the same shader (material)"),
    ("LAYER", "Pick by Layer", "A click on an object picks every object on the same layer (collection)"),
    ("VISIBLE", "Pick Visible", "Pick the surfaces and meshes that are seen: a box picks only what is not hidden "
                                "behind other surfaces"),
]
SURFACE_TYPES = [("MULTI", "Multi Span", "Only surfaces with more than one span"),
                 ("SINGLE", "Single Span", "Only surfaces of one span in both directions"),
                 ("TRIMMED", "Trimmed", "Only trimmed surfaces"),
                 ("ALL", "All", "Surfaces of every kind")]
COMPONENT_TYPES = (("curves", "Curves"), ("construction", "Construction Objects"), ("shells", "Shells"),
                   ("surfaces", "Surfaces"), ("meshes", "Meshes"), ("lights", "Lights"), ("sections", "Sections"),
                   ("others", "Others"))
KIND_OPTION = {"CURVE": "curves", "CONSTRUCTION": "construction", "SHELL": "shells", "SURFACE": "surfaces",
               "MESH": "meshes", "LIGHT": "lights", "SECTION": "sections", "LOCATOR": "others", "OTHER": "others"}
LOCATOR_GROUP = {"DISTANCE": "measurement", "ANGLE": "measurement", "RADIUS": "measurement",
                 "CLOSEST": "measurement", "DEVIATION": "deviation", "DEVPT": "deviation"}       # the rest: Others
TEMPLATE_KEY = "sc_template"
PICK_RADIUS_PX = 12.0
HIDDEN_PICK_RADIUS_PX = 6.0      # a surface border behind the surface under the cursor (no X-ray)


def see_through(context):
    """The 3D view shows what lies behind surfaces (X-ray, or wireframe shading with its X-ray)."""
    sh = getattr(getattr(context, "space_data", None), "shading", None)
    if sh is None:
        return False
    return bool(sh.show_xray_wireframe if sh.type == 'WIREFRAME' else sh.show_xray)


_api_cache = []


def _api():
    """The package's helpers (imported late: the package imports this module); made once (called per object)."""
    if _api_cache:
        return _api_cache[0]
    from . import (CV_KEY, DISPLAY_KEY, SURF_KEY, cage_points, controls_on, is_surface, set_cage_points,
                   set_controls, surf_def)
    _api_cache.append(dict(CV_KEY=CV_KEY, DISPLAY_KEY=DISPLAY_KEY, SURF_KEY=SURF_KEY, cage_points=cage_points,
                controls_on=controls_on, is_surface=is_surface, set_cage_points=set_cage_points,
                set_controls=set_controls, surf_def=surf_def))
    return _api_cache[0]


def owner(ob):
    """The pickable object for `ob` (a displayed surface maps to its cage)."""
    if ob is not None and ob.get("sc_display") and ob.parent is not None:
        return ob.parent
    return ob


def top_group(ob):
    """The outermost Alias group (an imported file or IGES group: an empty with sc_group) holding `ob`."""
    g, p = None, ob.parent if ob is not None else None
    while p is not None:
        if p.get("sc_group"):
            g = p
        p = p.parent
    return g


FILE_KEY = "sc_iges_file"           # (cadshare.FILE_KEY: the node of an imported file)
SWITCH_KEY = "surfcore_switch"      # (switches.KEY)
WHOLE_FILE = False                  # the default of Pick Object's option Whole File
WHOLE_FILE_TIP = ("A click on a surface of an imported file picks the whole file (as Alias, where the file is the outermost group); "
                  "off: the group the surface sits in, or the surface alone")


def object_group(ob, whole_file=None):
    """The group Pick Object takes with `ob`: inside an imported file the group the object sits in (Surfcore's own; Alias takes the whole file, its
    outermost group: alias_check/PICK_OBJECT_LEVELS_2027.md, option Whole File), elsewhere the outermost one. None: the object is in no group, it is
    picked alone. whole_file None: as the option is set."""
    if whole_file is None:
        whole_file = bool(getattr(getattr(bpy.context.scene, "surfcore_pick_opts", None), "whole_file", WHOLE_FILE))
    if whole_file:
        return top_group(ob)
    out, p = [], ob.parent if ob is not None else None
    while p is not None:
        if p.get(FILE_KEY):
            return out[0] if out else None
        if SWITCH_KEY in p:                     # (a switch's versions are objects of their own: moving one leaves the hidden ones where they are)
            break
        if p.get("sc_group"):
            out.append(p)
        p = p.parent
    return out[-1] if out else None


def children_table():
    """{object: its children}, made once for many questions (Blender's own `children` looks through the whole file every time)."""
    kids = {}
    for o in bpy.data.objects.values():
        if o.parent is not None:
            kids.setdefault(o.parent, []).append(o)
    return kids


def _below(g, kids):
    todo, out = list(kids.get(g, ())), []
    while todo:
        o = todo.pop()
        out.append(o)
        todo.extend(kids.get(o, ()))
    return out


def picked_units(obs):
    """The objects `obs` as units, in order: the outermost group whose pickable members are all picked stands for them (an imported file's node too,
    when everything in it is picked), else each object for itself."""
    kids, full, out = children_table(), {}, {}

    def whole(g):
        if g not in full:
            geo = [m for m in _below(g, kids) if not m.get("sc_display") and not m.get("sc_group") and m.visible_get()]
            full[g] = bool(geo) and all(m.select_get() for m in geo)
        return full[g]
    for o in obs:
        o = owner(o)
        best, p = o, o if o.get("sc_group") else o.parent
        while p is not None and not (SWITCH_KEY in p and not p.select_get()):       # (a switch counts only when it is picked itself)
            if p.get("sc_group") and whole(p):
                best = p
            p = p.parent
        out[best] = True
    return list(out)


def group_members(g, kids=None):
    """A group and everything in it that can be picked (display children follow their owners; kids: `children_table`, for many groups). With Pick Object's
    Filter Unpickable Layers (Alias: Filter Enabled) the members on Reference and Inactive layers stay out (hidden
    ones always: Blender cannot pick them)."""
    filt = bool(getattr(getattr(bpy.context.scene, "surfcore_pick_opts", None), "filter_unpickable", False))
    out = []
    for c in g.children_recursive if kids is None else _below(g, kids):
        if c.get("sc_display") or not c.visible_get():
            continue
        if filt and (on_reference_layer(c) or _on_inactive_layer(c)):
            continue
        out.append(c)
    return out + [g]


def _on_inactive_layer(ob):
    """On a layer set to Inactive (Alias' Inactive layer state)."""
    try:
        from .layers import layer_state
    except ImportError:
        return False
    return any(layer_state(c) == "INACTIVE" for c in ob.users_collection)


def reference_library(ob):
    """The reference file (Blender library) an object comes from: linked itself, or an empty instancing a linked
    collection (File > Link's Instance Collections); None for a local object."""
    if ob.library is not None:
        return ob.library
    ic = ob.instance_collection if ob.instance_type == 'COLLECTION' else None
    return ic.library if ic is not None else None


def is_reference(ob):
    """An object of a reference file (Alias' Reference Manager): in Blender, one linked from another .blend file."""
    return reference_library(ob) is not None


REFERENCE_TYPES = {"CURVE": "ref_curves", "SURFACE": "ref_surfaces", "SHELL": "ref_shells", "MESH": "ref_meshes"}
# Alias 2027.1's Pick Reference Options, Pick Level (2026-12-14): Alternative, File, Layer, Object, Component (default
# Component). The ids are Surfcore's earlier ones (scenes keep their value): OBJECT = Alias' Component (the clicked
# object), GROUP = Alias' Object (the top-level group). Blender has no reference alternatives: Alternative picks the
# objects of every reference file.
REFERENCE_LEVELS = [("ALTERNATIVE", "Alternative", "Every object of every reference file (Blender has no reference "
                     "alternatives: all linked files count as one)"),
                    ("FILE", "File", "Every object of the clicked object's reference file"),
                    ("LAYER", "Layer", "Every object of the reference on the clicked object's layer (collection)"),
                    ("GROUP", "Object", "The clicked object's top-level group with everything in it (Alias' object)"),
                    ("OBJECT", "Component", "The clicked object (Alias' default)")]


def instance_parts(e):
    """What an empty instancing a linked collection shows: [(object, its world matrix there)]."""
    coll = e.instance_collection
    M = e.matrix_world @ Matrix.Translation(-Vector(coll.instance_offset))
    return [(o, M @ o.matrix_world) for o in coll.all_objects]


def _linked_instances(context, mode):
    """The visible empties instancing a linked collection (File > Link's Instance Collections, Blender's default) that `mode` picks."""
    return [e for e in context.visible_objects if e.type == 'EMPTY' and e.instance_type == 'COLLECTION' and is_reference(e)
            and matches(e, mode)]


def reference_allowed(ob, scene):
    """Pick Reference's option box: which types of the references it picks (the rest always). As Alias 2027.1 only at the level Component
    (the types are grey at the other levels)."""
    if scene.surfcore_pick_opts.ref_level != "OBJECT":
        return True
    key = REFERENCE_TYPES.get(kind_of(ob) or "")
    return key is None or bool(getattr(scene.surfcore_pick_opts, key))


def reference_set(context, ob, level):
    """Pick Reference's Level: what a click on the reference object `ob` picks (as recorded, alias_check/PICK_REFERENCE_2027.md): Component it
    alone, Object its whole group, Layer its layer's objects in its file only, File that file, Alternative all references."""
    if level == "OBJECT":
        return [ob]
    if level == "GROUP":
        g = top_group(ob)
        if g is None or not is_reference(g):            # (a local group references were put in is not theirs)
            return [ob]
        return [c for c in g.children_recursive if not c.get("sc_display") and c.visible_get()] + [g]
    lib = reference_library(ob)
    obs = [o for o in context.visible_objects if kind_of(o) is not None
           and ((reference_library(o) is not None) if level == "ALTERNATIVE" else reference_library(o) == lib)]
    if level == "LAYER":
        lay = layer_of(ob)
        obs = [o for o in obs if layer_of(o) == lay]
    return obs or [ob]


def set_template(ob, on):
    """Template an object (wireframe, picked by Pick Template only) or make it normal again."""
    from .borders import sync
    ob[TEMPLATE_KEY] = bool(on)
    for o in _with_display([ob]):
        o.display_type = 'WIRE' if on else ('WIRE' if o is ob and o.type == 'MESH' and "sc_surface" in o
                                            else 'TEXTURED')
        if o.get("sc_display") and o.type == 'MESH':
            sync(o)                         # a templated surface is drawn by its border (Alias)


def on_reference_layer(ob):
    """On a layer set to Reference (Alias: visible, snapped to, not pickable): a collection that cannot be picked,
    itself or through a parent collection (a Reference layer folder). Inside an objects_by_name block (a click asks
    for every visible object; ob.users_collection scans all collections of the file, 0.35 ms each at 10000 objects)
    the objects on such layers are gathered once."""
    memo = block_memo()
    if memo is not None:
        blocked = memo.get("unpickable")
        if blocked is None:
            blocked = memo["unpickable"] = frozenset(
                o.as_pointer() for c in unselectable_collections() for o in c.all_objects)
        return ob.as_pointer() in blocked
    if not any(c.hide_select for c in bpy.data.collections) and not any(s.collection.hide_select for s in bpy.data.scenes):
        return False                            # (asked first: a box over 5000 surfaces spent 5 s in users_collection)
    cols = ob.users_collection
    if any(c.hide_select for c in cols):
        return True
    blocked = unselectable_collections()
    return any(c in blocked for c in cols)


def is_templated(ob):
    return bool(ob.get(TEMPLATE_KEY))


out_of_reach = set()        # session ids of objects that a click goes past (Change Inputs: the object that is built)


def rig_mask_allows(ob):
    from .rigmask import allows
    return allows(ob)


def matches(ob, mode):
    api = _api()
    if out_of_reach and ob.session_uid in out_of_reach:
        return False
    if ob.get(api["DISPLAY_KEY"]) or ob.get("sc_symm_of") or on_reference_layer(ob):
        return False
    if not rig_mask_allows(ob):                  # Transformer Rig's Show Pick Mask, while one of its tools waits
        return False
    if mode == "REFERENCE":
        return is_reference(ob) and reference_allowed(ob, bpy.context.scene)
    if is_reference(ob):                         # as Alias: reference objects only with Pick Reference
        return False
    if mode == "TEMPLATE":
        return is_templated(ob)
    if is_templated(ob):
        return False
    if mode == "CURVES":
        from .curves import is_sc_curve
        return ob.type == 'CURVE' or is_sc_curve(ob)
    if mode == "SURFACES":
        return api["is_surface"](ob)
    if mode == "COS":
        from .curves import is_sc_curve
        if not (is_sc_curve(ob) and "sc_cos" in ob):
            return False
        o = bpy.context.scene.surfcore_pick_opts         # Alias' Pick Curve on Surface options
        return o.cos_visual if ob.get("sc_visual") else o.cos_geometry
    if mode == "LOCATOR":
        return "sc_locator" in ob and locator_allowed(ob, bpy.context.scene)
    if mode == "COMPONENT":
        return component_allowed(ob, bpy.context.scene)
    if mode == "CLOUD":
        return is_cloud(ob)
    if mode == "SUBDIV":
        from .subdivpick import is_subdiv
        return is_subdiv(ob)
    if mode in ("SHADER", "VISIBLE"):
        return kind_of(ob) in ("SURFACE", "SHELL", "MESH")
    return ob.type in {'MESH', 'CURVE', 'SURFACE', 'EMPTY', 'LIGHT', 'CAMERA', 'POINTCLOUD'}


def is_cloud(ob):
    """A point cloud: Blender's point cloud object, or a mesh of points only (scan data)."""
    if ob.type == 'POINTCLOUD':
        return True
    if ob.type != 'MESH' or ob.get("sc_display") or ob.get("sc_construction") or "sc_locator" in ob:
        return False
    from .curves import is_sc_curve
    if _api()["is_surface"](ob) or is_sc_curve(ob):
        return False
    me = ob.data
    return len(me.vertices) > 0 and not me.edges and not me.polygons


def kind_of(ob):
    """Alias' object type for Pick Component: CURVE, SURFACE, SHELL, MESH, CONSTRUCTION, LIGHT, SECTION
    (point clouds, Alias' scan data), LOCATOR or OTHER; None for what is never picked itself (displays, groups)."""
    api = _api()
    if ob.get(api["DISPLAY_KEY"]) or ob.get("sc_group") or ob.get("sc_symm_of"):
        return None              # (sc_symm_of: a layer's symmetrical half, layersymm.py)
    if "sc_locator" in ob:
        return "LOCATOR"
    if ob.get("sc_construction"):
        return "CONSTRUCTION"
    if api["is_surface"](ob):
        return "SHELL" if ob.get("sc_shell") else "SURFACE"
    from .curves import is_sc_curve
    if ob.type == 'CURVE' or is_sc_curve(ob):
        return "CURVE"
    if ob.type == 'SURFACE':
        return "SURFACE"
    if ob.type == 'LIGHT':
        return "LIGHT"
    if is_cloud(ob):
        return "SECTION"
    if ob.type == 'MESH' and "sc_visual" not in ob:        # (Surface Evaluate's Visual: display only)
        return "MESH"
    return "OTHER"


def _spans(knots, deg):
    inner = knots[deg:len(knots) - deg]
    return max(len(set(round(k, 12) for k in inner)) - 1, 1)


def surface_type_ok(ob, surface_type):
    """Alias' Surface Types: Multi Span (more than one span in either direction), Single Span, Trimmed, All."""
    if surface_type == "ALL":
        return True
    api = _api()
    if not api["is_surface"](ob):
        return False                            # Blender's own NURBS surfaces: only with All
    if surface_type == "TRIMMED":
        return "sc_trim" in ob
    try:
        d = api["surf_def"](ob)
        single = _spans(d["ku"], d["du"]) == 1 and _spans(d["kv"], d["dv"]) == 1
    except (KeyError, ValueError, TypeError):
        return False
    return single if surface_type == "SINGLE" else not single


def component_allowed(ob, scene):
    k = kind_of(ob)
    if k is None:
        return False
    o = scene.surfcore_pick_opts
    if not getattr(o, KIND_OPTION[k]):
        return False
    if k in ("SURFACE", "SHELL"):
        return surface_type_ok(ob, o.surface_type)
    return True


def locator_allowed(ob, scene):
    try:
        kind = json.loads(ob["sc_locator"]).get("kind", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        kind = ""
    o = scene.surfcore_pick_opts
    return bool(getattr(o, LOCATOR_GROUP.get(kind, "loc_others")))


def _screen(region, rv3d, co):
    return view3d_utils.location_3d_to_region_2d(region, rv3d, co)


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared == 0 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (a + ab * t - p).length


def construction_lines(ob):
    """The world segments a construction object is drawn with: a point its cross, a vector its arrow (origin to end), a
    plane its square."""
    M, s = ob.matrix_world, ob.empty_display_size
    kind = ob.get("sc_construction")
    if kind == "VECTOR":
        from .vecman import ends
        return [ends(ob)]
    if kind == "PLANE":
        c = [M @ Vector((x * s / 2, y * s / 2, 0.0)) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        return [(c[i - 1], c[i]) for i in range(4)]
    return [(M @ Vector(a), M @ Vector(b)) for a, b in (((-s, 0, 0), (s, 0, 0)), ((0, -s, 0), (0, s, 0)), ((0, 0, -s), (0, 0, s)))]


@objects_by_name()
def pick_object_at(context, mouse, mode):
    """Closest pickable object under the mouse, or None."""
    region, rv3d = context.region, context.region_data
    if view3d_utils.stretched(region) is not None:      # (Set Non Proportional View: what it draws under the mouse)
        from .nonprop import object_under
        return object_under(context, mouse, mode, PICK_RADIUS_PX)
    depsgraph = context.evaluated_depsgraph_get()
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    best, best_d, best_at = None, PICK_RADIUS_PX, None
    # 1. shaded geometry under the cursor (surfaces through their display mesh)
    from .borders import ray_cast                       # goes through the symmetry pictures
    hit, loc, _n, _i, hob, _m = ray_cast(context.scene, depsgraph, origin, direction)
    shaded = None
    if hit:
        o = owner(hob.original if hasattr(hob, "original") else hob)
        if o is not None and matches(o, mode) and o.visible_get():
            shaded = o
        if o is not None and mode == "REFERENCE" and o.library is not None:        # shown by an instance: its empty is the object
            src = hob.original if hasattr(hob, "original") else hob
            size = 1e-5 * max(1.0, max(map(abs, _m.translation)))
            same = lambda M: max(abs(a - b) for r, s in zip(M, _m) for a, b in zip(r, s)) < size
            if shaded is None or not same(src.matrix_world):
                shaded = next((e for e in _linked_instances(context, mode) for x, M in instance_parts(e) if x == src and same(M)), shaded)
    if mode == "VISIBLE":
        return shaded                       # Pick Visible: only what is seen in front
    # 2. wires and curves: nearest edge in screen space (as Alias, a curve near the cursor wins over the
    #    surface under it, e.g. a curve on that surface, unless the curve lies behind the surface)
    mpos = Vector(mouse)
    from .borders import _near_on_screen, places_of
    from .curves import is_sc_curve
    visible, close, order = context.visible_objects, None, None
    some = visible
    if bpy.context.mode == 'OBJECT':        # only the objects whose box reaches to the mouse (all of them: 0.15 s at 60 000)
        close = _near_on_screen(context.view_layer.objects, region, rv3d, np.array(mouse, dtype=np.float64), PICK_RADIUS_PX + 1.0)
        order = places_of(visible)
        some = sorted((ob for ob in close if ob in order), key=order.get)
    for ob in some:
        if ob.type == 'POINTCLOUD':
            if matches(ob, mode):
                for p in _cloud_points(ob):
                    s = _screen(region, rv3d, p)
                    if s is not None and (s - mpos).length < best_d:
                        best, best_d = ob, (s - mpos).length
            continue
        if ob.type not in {'MESH', 'CURVE'}:
            continue
        if ob.type == 'MESH':
            me = ob.data
            if not me.vertices and not ob.modifiers:
                continue                    # a surface's cage while its CVs are hidden
            if me.polygons and (shaded is not None or ob.get("sc_display")):
                continue                    # displayed surfaces were ray cast above
        target = owner(ob)
        if ob is not target:
            if not is_sc_curve(target):     # a displayed curve counts as its curve object
                continue
        elif is_sc_curve(ob):
            continue                        # pick a curve by the curve, not by its hull
        if shaded is not None and not (is_sc_curve(target) or ob.type == 'CURVE'):
            continue                        # over a surface only curves can win: no mesh conversions
        if not matches(target, mode):
            continue
        ev = ob.evaluated_get(depsgraph)
        try:
            me = ev.to_mesh()
        except RuntimeError:
            continue
        try:
            mw = ob.matrix_world
            pts = [_screen(region, rv3d, mw @ v.co) for v in me.vertices]
            for e in me.edges:
                a, b = pts[e.vertices[0]], pts[e.vertices[1]]
                if a is None or b is None:
                    continue
                d = _seg_dist(mpos, a, b)
                if d < best_d:
                    near = e.vertices[0] if (a - mpos).length <= (b - mpos).length else e.vertices[1]
                    best, best_d, best_at = target, d, mw @ me.vertices[near].co
            if not me.edges:
                for i, p in enumerate(pts):
                    if p is not None and (p - mpos).length < best_d:
                        best, best_d, best_at = target, (p - mpos).length, mw @ me.vertices[i].co
        finally:
            ev.to_mesh_clear()
    # 2a. construction points, vectors and planes by their drawn lines (empties: no mesh, a box of one point; as curves, they win
    #     over the surface under them, e.g. a point on a surface)
    for ob in visible:
        if ob.type != 'EMPTY' or not ob.get("sc_construction") or not matches(ob, mode):
            continue
        for a, b in construction_lines(ob):
            sa, sb = _screen(region, rv3d, a), _screen(region, rv3d, b)
            if sa is None or sb is None:
                continue
            d = _seg_dist(mpos, sa, sb)
            if d < best_d:
                best, best_d, best_at = ob, d, a if (sa - mpos).length <= (sb - mpos).length else b
    for e in _linked_instances(context, mode) if mode == "REFERENCE" else ():       # (an instance's curves: no faces to hit)
        for x, M in instance_parts(e):
            if x.type == 'MESH' and x.data.polygons or x.type not in {'MESH', 'CURVE'}:
                continue
            me = x.data if x.type == 'MESH' else x.to_mesh()
            pts = [_screen(region, rv3d, M @ v.co) for v in me.vertices]
            for a, b in (d.vertices for d in me.edges):
                if pts[a] is not None and pts[b] is not None and _seg_dist(mpos, pts[a], pts[b]) < best_d:
                    best, best_d, best_at = e, _seg_dist(mpos, pts[a], pts[b]), M @ me.vertices[a].co
            if x.type == 'CURVE':
                x.to_mesh_clear()
    # 2b. surface borders: as Alias, a surface is picked by its drawn border, also behind another surface or when
    #     drawn as wireframe; a border hidden behind the surface under the cursor needs a closer click unless the
    #     view is see-through (X-ray)
    from .borders import border_hits, choose_border
    edge = choose_border(border_hits(context, mouse, lambda o: matches(o, mode), PICK_RADIUS_PX, near=close, order=order),
                         shaded, loc if shaded is not None else None, origin, direction, see_through(context),
                         HIDDEN_PICK_RADIUS_PX)
    if edge is not None and (best is None or edge[0] < best_d):
        return edge[1]
    if shaded is not None:
        if best is not None and best_at is not None:
            depth, wall = (best_at - origin).dot(direction), (loc - origin).dot(direction)
            if depth <= wall + 0.02 * abs(wall):
                return best
        return shaded
    # 3. locators: their points on screen
    if mode in ("OBJECT", "LOCATOR", "COMPONENT"):
        import json as _json
        for ob in visible:
            if "sc_locator" not in ob or not matches(ob, mode):
                continue
            try:
                pts = _json.loads(ob["sc_locator"])["pts"]
            except (ValueError, KeyError):
                continue
            for p in pts:
                s = _screen(region, rv3d, Vector(p))
                if s is not None and (s - mpos).length < best_d:
                    best, best_d = ob, (s - mpos).length
    return best


def _cloud_points(ob, cap=5000):
    """World positions of a point cloud's points (at most `cap`, evenly taken)."""
    att = ob.data.attributes.get("position")
    if att is None or not len(att.data):
        return []
    co = np.zeros(len(att.data) * 3, dtype=np.float32)
    att.data.foreach_get("vector", co)
    co = co.reshape(-1, 3)[::max(1, len(att.data) // cap)]
    mw = ob.matrix_world
    return [mw @ Vector(p) for p in co]


def apply_pick(context, obs, how):
    from . import sync_display_selection
    from .nametable import objects_by_name
    with objects_by_name():                     # one name table for all the display lookups (large models)
        _apply_pick(context, obs, how)
    if how != "REMOVE":
        from .surftools import note_new, note_picked
        if how == "REPLACE":
            note_new()
        note_picked(obs)
    sync_display_selection(context.view_layer)


def _displays_follow(obs):
    """A picked (unpicked) object's displayed surface is picked (unpicked) with it: otherwise the selection sync
    takes a display left as it was for the user's latest pick and undoes the owner's."""
    from . import display_child                 # not ob.children: it scans every object of the file
    for ob in obs:
        st = ob.select_get()
        c = display_child(ob)
        if c is not None and c.select_get() != st:
            c.select_set(st)


def _apply_pick(context, obs, how):
    if how == "REPLACE":
        keep = set(obs)
        from . import display_child
        keep |= {d for d in map(display_child, obs) if d is not None}
        for o in context.selected_objects:
            if o not in keep:
                o.select_set(False)
        for ob in obs:
            ob.select_set(True)
        _displays_follow(obs)
        if obs:
            context.view_layer.objects.active = obs[-1]
        return
    for ob in obs:
        if how == "REMOVE":
            ob.select_set(False)
        elif how == "ADD":
            ob.select_set(True)
        else:
            ob.select_set(not ob.select_get())
    _displays_follow(obs)
    on = [o for o in obs if o.select_get()]
    if on:
        context.view_layer.objects.active = on[-1]


def hull_line_at(context, mouse, loop=False):
    """(object, list of vertex indices) of the hull line nearest the mouse, in edit mode.

    loop: Pick Face Loop (Alias 2027, checked on a sphere 2026-12-08): the hull edge nearest the mouse picks the
    loop of hull faces running across it, i.e. the CVs of the two rows at the edge's ends over the whole surface
    (an edge along v between rows j and j + 1: every CV of those two rows; along u: of those two columns)."""
    api = _api()
    region, rv3d = context.region, context.region_data
    mpos = Vector(mouse)
    best, best_d = None, PICK_RADIUS_PX
    for ob in context.objects_in_mode:
        if not api["is_surface"](ob):
            continue
        d = api["surf_def"](ob)
        nu, nv = d["nu"], d["nv"]
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        if len(bm.verts) != nu * nv:        # CVs added or deleted in Edit Mode: no hull grid to pick
            continue
        mw = ob.matrix_world
        pts = [_screen(region, rv3d, mw @ v.co) for v in bm.verts]
        for i in range(nu):
            for j in range(nv):
                a = pts[i * nv + j]
                if a is None:
                    continue
                if j + 1 < nv and pts[i * nv + j + 1] is not None:      # segment along v -> row i
                    dd = _seg_dist(mpos, a, pts[i * nv + j + 1])
                    if dd < best_d:
                        idx = ([k * nv + jj for k in range(nu) for jj in (j, j + 1)] if loop
                               else [i * nv + k for k in range(nv)])
                        best, best_d = (ob, idx), dd
                if i + 1 < nu and pts[(i + 1) * nv + j] is not None:    # segment along u -> column j
                    dd = _seg_dist(mpos, a, pts[(i + 1) * nv + j])
                    if dd < best_d:
                        idx = ([ii * nv + k for ii in (i, i + 1) for k in range(nv)] if loop
                               else [k * nv + j for k in range(nu)])
                        best, best_d = (ob, idx), dd
    return best


def _inside(p, poly):
    """Point in polygon (screen), by the crossing rule."""
    x, y = p
    n, ins = len(poly), False
    for k in range(n):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            ins = not ins
    return ins


def hull_face_at(context, mouse):
    """(object, the four corner vertex indices) of the hull face under the mouse, in edit mode; the
    face nearest the viewer when several are under it."""
    api = _api()
    region, rv3d = context.region, context.region_data
    eye = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    best, best_d = None, None
    for ob in context.objects_in_mode:
        if not api["is_surface"](ob):
            continue
        d = api["surf_def"](ob)
        nu, nv = d["nu"], d["nv"]
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        if len(bm.verts) != nu * nv:
            continue
        mw = ob.matrix_world
        world = [mw @ v.co for v in bm.verts]
        pts = [_screen(region, rv3d, w) for w in world]
        for i in range(nu - 1):
            for j in range(nv - 1):
                idx = [i * nv + j, (i + 1) * nv + j, (i + 1) * nv + j + 1, i * nv + j + 1]
                q = [pts[k] for k in idx]
                if any(p is None for p in q) or not _inside(mouse, [(p.x, p.y) for p in q]):
                    continue
                dist = (sum((world[k] for k in idx), Vector()) / 4.0 - eye).length
                if best_d is None or dist < best_d:
                    best, best_d = (ob, idx), dist
    return best


def shader_of(ob):
    """The shader (material) a surface or mesh is drawn with: a surface's colour material, else the
    plain surface material (Alias' default shader); a mesh's first material."""
    from . import display_child
    from .cadio import display_material_for
    if _api()["is_surface"](ob):
        disp = display_child(ob)
        if disp is not None:
            m = display_material_for(disp, False)
            return m.name if m is not None else ""
        from . import surface_material
        return ob.get("sc_color_material", "") or surface_material(False).name
    m = ob.active_material
    return m.name if m is not None else ""


def layer_of(ob):
    """An object's Alias layer: the layer collection it is in (imported IGES levels), else its first
    collection (Alias' DefaultLayer)."""
    from .importing import LAYER_KEY
    cols = list(ob.users_collection)
    for c in cols:
        if c.get(LAYER_KEY):
            return c
    return cols[0] if cols else None


def to_transform(context):
    """The picked objects Move, Rotate and Scale change: not the members of a picked group (they go with it), not references (Alias 2027.1:
    Move does nothing to them, without a message)."""
    obs = [o for o in context.selected_objects if o.type in {'MESH', 'CURVE', 'EMPTY', 'SURFACE'} and not o.get("sc_display")
           and not is_reference(o)]
    sel = set(obs)
    return [o for o in obs if not any(p in sel for p in _ancestors(o))]


def same_set(context, ob, mode):
    """Pick by Shader / Pick by Layer: everything that shares the shader or the layer of `ob`."""
    obs = [o for o in context.visible_objects if not is_templated(o) and kind_of(o) is not None and not is_reference(o)]
    if mode == "SHADER":
        want = shader_of(ob)
        return [o for o in obs if kind_of(o) in ("SURFACE", "SHELL", "MESH") and shader_of(o) == want]
    lay = layer_of(ob)
    return [o for o in obs if layer_of(o) == lay]


def cvs_in_box(region, rv3d, objects, box):
    """Control points inside a screen box, seen or not (Alias picks every CV in the box; Blender's box
    select in Edit Mode keeps one of the CVs that fall on the same pixel, e.g. the shared edge of two
    surfaces or CVs one behind the other in an orthographic view). Returns {object: indices}."""
    x0, y0, x1, y1 = box
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    M = view3d_utils.projection(region, rv3d)
    out = {}
    for ob in objects:
        bm = bmesh.from_edit_mesh(ob.data)
        if not len(bm.verts):
            continue
        co = np.array([v.co for v in bm.verts], dtype=np.float64).reshape(-1, 3)
        mw = np.array(ob.matrix_world, dtype=np.float64)
        W = co @ mw[:3, :3].T + mw[:3, 3]
        H = np.c_[W, np.ones(len(W))] @ M.T
        w = H[:, 3]
        front = w > 1e-12
        ws = np.where(front, w, 1.0)
        x = (H[:, 0] / ws + 1.0) * region.width / 2.0
        y = (H[:, 1] / ws + 1.0) * region.height / 2.0
        hidden = np.array([v.hide for v in bm.verts])
        inside = front & ~hidden & (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
        idx = np.nonzero(inside)[0]
        if len(idx):
            out[ob] = [int(i) for i in idx]
    return out


def select_cvs(objects_idx, state):
    """Pick (state True) or unpick the given control points; returns how many changed."""
    n = 0
    for ob, idx in objects_idx.items():
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        changed = False
        for i in idx:
            v = bm.verts[i]
            if v.select != state:
                v.select_set(state)
                n += 1
                changed = True
        if changed:
            bm.select_flush_mode()
            bmesh.update_edit_mesh(ob.data, loop_triangles=False, destructive=False)
    return n


def _first_met(context, x0, y0, nx, ny, step):
    """The objects that the rays through the pixels (x0 + i step, y0 + j step) meet first, through the core (a depth buffer
    of those pixels); None when only Blender's own ray cast knows what the view shows."""
    from . import sc
    from .borders import _to_screen, solid_objects
    if not hasattr(sc, "visible_meshes"):
        return None
    solid = solid_objects()
    if solid is None:
        return None
    obs, boxes = solid
    if any(m.type == 'NODES' and not m.name.startswith("Surfcore") for o in obs for m in o.modifiers):
        return None                                     # (geometry nodes may make instances)
    if not obs:
        return []
    region, rv3d = context.region, context.region_data
    xy = _to_screen(region, rv3d, Matrix.Identity(4), boxes.reshape(-1, 3)).reshape(len(obs), 8, 2)
    behind = np.isnan(xy).any(axis=(1, 2))              # a box partly behind the viewer may reach anywhere
    xy = np.where(np.isnan(xy), 0.0, xy)
    near = behind | ((xy.min(axis=1) <= (x0 + nx * step, y0 + ny * step)).all(1) & (xy.max(axis=1) >= (x0, y0)).all(1))
    dg = context.evaluated_depsgraph_get()
    found, meshes = [], []
    for i in np.nonzero(near)[0]:
        me = obs[i].evaluated_get(dg).data
        if not len(me.polygons):                        # drawn as its border: no faces
            continue
        co = np.empty(3 * len(me.vertices), np.float32)
        me.vertices.foreach_get("co", co)
        me.calc_loop_triangles()
        tri = np.empty(3 * len(me.loop_triangles), np.int32)
        me.loop_triangles.foreach_get("vertices", tri)
        m = np.array(rv3d.perspective_matrix, dtype=np.float64) @ np.array(obs[i].matrix_world, dtype=np.float64)
        found.append(obs[i])
        meshes.append((co.tobytes(), tri.tobytes(), m.ravel().tolist()))
    return [found[k] for k in sc.visible_meshes(meshes, (x0, y0, step, nx, ny, region.width, region.height))]


def visible_in_box(context, x0, y0, x1, y1, mode="VISIBLE", step=None):
    """Surfaces and meshes seen (not hidden behind others) in a screen box: rays through a grid of
    pixels; the first surface or mesh each ray meets counts."""
    from .borders import ray_caster
    region, rv3d = context.region, context.region_data
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    if step is None:                    # about 10 000 rays at most, never coarser than 12 px
        step = max(2.0, min(12.0, ((x1 - x0 + 1) * (y1 - y0 + 1) / 10000.0) ** 0.5))
    found = {}
    met = _first_met(context, x0, y0, int((x1 - x0) / step + 1e-9) + 1, int((y1 - y0) / step + 1e-9) + 1, step)
    if met is not None:
        for hob in met:
            o = owner(hob)
            if o is not None and o.name not in found and matches(o, mode):
                found[o.name] = o
        return list(found.values())
    cast = ray_caster(context.scene, context.evaluated_depsgraph_get())
    y = y0
    while y <= y1:
        x = x0
        while x <= x1:
            org = view3d_utils.region_2d_to_origin_3d(region, rv3d, (x, y))
            vec = view3d_utils.region_2d_to_vector_3d(region, rv3d, (x, y))
            hit, _l, _n, _i, hob, _m = cast(org, vec)
            if hit:
                o = owner(hob.original if hasattr(hob, "original") else hob)
                if o is not None and o.name not in found and matches(o, mode):
                    found[o.name] = o
            x += step
        y += step
    return list(found.values())


# --------------------------------------------------------------------------- pick operators

class SURFCORE_OT_pick_click(bpy.types.Operator):
    """Pick under the mouse: toggle, add or remove, according to the current pick mode"""
    bl_idname = "surfcore.pick_click"
    bl_label = "Pick"
    bl_options = {'REGISTER', 'UNDO'}

    how: EnumProperty(items=[("REPLACE", "Replace", "Pick only this"), ("TOGGLE", "Toggle", ""), ("ADD", "Add", ""),
                             ("REMOVE", "Remove", "")], default="REPLACE")

    def invoke(self, context, event):
        mode = context.scene.surfcore_pick_mode
        mouse = (event.mouse_region_x, event.mouse_region_y)
        if mode == "CV":
            if context.mode != 'EDIT_MESH' and context.mode != 'EDIT_CURVE':
                self.report({'INFO'}, NO_CONTROLS)
                return {'CANCELLED'}
            if view3d_utils.stretched(context.region) is not None:
                from .nonprop import pick_cv
                return pick_cv(context, mouse, self.how)
            kw = {"REPLACE": dict(deselect_all=True), "TOGGLE": dict(toggle=True), "ADD": dict(extend=True),
                  "REMOVE": dict(deselect=True)}[self.how]
            return bpy.ops.view3d.select('INVOKE_DEFAULT', location=mouse, **kw)
        if mode in ("HULL", "FACE", "FACE_LOOP"):
            if context.mode != 'EDIT_MESH':
                return {'CANCELLED'}
            found = (hull_face_at(context, mouse) if mode == "FACE"
                     else hull_line_at(context, mouse, loop=mode == "FACE_LOOP"))
            if self.how == "REPLACE":
                for o in context.objects_in_mode:
                    obm = bmesh.from_edit_mesh(o.data)
                    for v in obm.verts:
                        v.select_set(False)
                    obm.select_flush_mode()
                    bmesh.update_edit_mesh(o.data, loop_triangles=False, destructive=False)
            if not found:
                return {'FINISHED'} if self.how == "REPLACE" else {'CANCELLED'}
            ob, idx = found
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            if self.how == "TOGGLE":
                state = not all(bm.verts[k].select for k in idx)
            else:
                state = self.how in ("ADD", "REPLACE")
            for k in idx:
                bm.verts[k].select_set(state)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(ob.data, loop_triangles=False, destructive=False)
            return {'FINISHED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if mode == "EDGE":
            from .edges import edge_at, edge_key, note_place, picked, set_picked
            from .surftools import note_keys
            e = edge_at(context, mouse)
            note_place(context, e, mouse)
            cur = picked(context.scene)
            if self.how == "REPLACE":
                cur = [e] if e else []
            elif e is None:
                return {'CANCELLED'}
            elif self.how == "ADD":
                cur = cur if e in cur else cur + [e]
            elif self.how == "REMOVE":
                cur = [x for x in cur if x != e]
            else:
                cur = [x for x in cur if x != e] if e in cur else cur + [e]
            set_picked(context.scene, cur)
            if e in cur:                                # (picked again: from now on)
                note_keys([edge_key(e)])
            return {'FINISHED'}
        if mode == "CHAIN":
            from .importing import chain_from
            ob = pick_object_at(context, mouse, "SURFACES")
            if ob is None:
                if self.how == "REPLACE":
                    for o in context.selected_objects:
                        o.select_set(False)
                    from . import sync_display_selection
                    sync_display_selection(context.view_layer)
                    return {'FINISHED'}
                return {'CANCELLED'}
            obs, stops = chain_from(context, ob)
            apply_pick(context, obs, self.how)
            self.report({'INFO'}, f"Pick Chain: {len(obs)} surfaces from {ob.name}"
                                  f" (stopped at {stops} edges outside the tolerances)")
            return {'FINISHED'}
        ob = pick_object_at(context, mouse, "OBJECT" if mode == "LAYER" else mode)
        if ob is None:
            if self.how == "REPLACE":
                for o in context.selected_objects:
                    o.select_set(False)
                from . import sync_display_selection
                sync_display_selection(context.view_layer)
                return {'FINISHED'}
            return {'CANCELLED'}
        if mode in ("SHADER", "LAYER"):     # Alias: the click picks or unpicks the whole set
            obs = same_set(context, ob, mode)
            how = self.how
            if how == "TOGGLE":
                how = "REMOVE" if ob.select_get() else "ADD"
            apply_pick(context, obs, how)
            what = f"shader {shader_of(ob)}" if mode == "SHADER" else f"layer {getattr(layer_of(ob), 'name', '?')}"
            self.report({'INFO'}, f"{len(obs)} object(s) with the {what}")
            return {'FINISHED'}
        if mode == "REFERENCE" and context.scene.surfcore_pick_opts.ref_level != "OBJECT":
            obs = reference_set(context, ob, context.scene.surfcore_pick_opts.ref_level)
            how = self.how
            if how == "TOGGLE":
                how = "REMOVE" if ob.select_get() else "ADD"
            apply_pick(context, obs, how)
            self.report({'INFO'}, f"Pick Reference: {len(obs)} object(s)")
            return {'FINISHED'}
        g = object_group(ob) if mode == "OBJECT" else None
        if g is not None:               # Pick Object picks what is grouped together
            how = self.how
            if how == "TOGGLE":
                how = "REMOVE" if g.select_get() else "ADD"
            apply_pick(context, group_members(g), how)
            return {'FINISHED'}
        from .surftools import note_pick_point
        note_pick_point(context, ob, mouse)     # (before the pick: its ray would make Blender evaluate the whole scene once more, 0.2 s at 20 000)
        apply_pick(context, [ob], self.how)
        return {'FINISHED'}


SELSET_KEY = "sc_selection_sets"          # scene: {name: [object names]}
SELSET_EXCL = "sc_selection_sets_exclusive"     # scene: [names of the Exclusive sets]


def _sets(scene):
    import json as _json
    try:
        return _json.loads(scene.get(SELSET_KEY, "") or "{}")
    except ValueError:
        return {}


def _exclusive(scene):
    import json as _json
    try:
        return set(_json.loads(scene.get(SELSET_EXCL, "") or "[]"))
    except ValueError:
        return set()


def _store_sets(scene, sets, excl):
    import json as _json
    scene[SELSET_KEY] = _json.dumps(sets)
    scene[SELSET_EXCL] = _json.dumps(sorted(n for n in excl if n in sets))


def _set_items(self, context):
    names = sorted(_sets(context.scene)) if context else []
    return [(n, n, "") for n in names] or [("", "(none saved)", "")]


def next_set_name(sets):
    """Alias' name for a new set: "set", then "set#2", "set#3" ... (2027.1)."""
    if "set" not in sets:
        return "set"
    i = 2
    while f"set#{i}" in sets:
        i += 1
    return f"set#{i}"


def create_selection_set(scene, names, exclusive=False):
    """Edit > Create Selection Set (Alias 2027.1, 2026-12-13): a new set named set, set#2 ... from the picked objects;
    Members Multiple (default): objects may be in other sets too; Exclusive: an object already in another set is not
    added ("Some item(s) were not added as they are exclusive to another set"), and no object of an Exclusive set is
    added to a later set. Alias makes the set even when nothing is added. Returns (set name, members, left out)."""
    sets, excl = _sets(scene), _exclusive(scene)
    name = next_set_name(sets)
    taken_any = {n for v in sets.values() for n in v}
    taken_excl = {n for k in excl if k in sets for n in sets[k]}
    keep = [n for n in names if n not in (taken_any if exclusive else taken_excl)]
    sets[name] = keep
    if exclusive:
        excl.add(name)
    _store_sets(scene, sets, excl)
    return name, keep, len(names) - len(keep)


class SURFCORE_OT_create_selection_set(bpy.types.Operator):
    """Create Selection Set (Alias: Edit): a set from the picked objects, named set, set#2 ...; Pick > Selection Set
    picks it again by name"""
    bl_idname = "surfcore.create_selection_set"
    bl_label = "Create Selection Set"
    bl_options = {'REGISTER', 'UNDO'}
    members: EnumProperty(name="Members", items=[("EXCLUSIVE", "Exclusive", "An object can be in this set only"),
                                                  ("MULTIPLE", "Multiple", "Objects can be in several sets")],
                          default="MULTIPLE")

    def execute(self, context):
        names = [o.name for o in context.selected_objects if not o.get("sc_display")]
        if not names:
            self.report({'WARNING'}, "Pick list is empty. Please make a selection.")
            return {'CANCELLED'}
        name, keep, left = create_selection_set(context.scene, names, self.members == "EXCLUSIVE")
        note = "; some item(s) were not added as they are exclusive to another set" if left else ""
        self.report({'INFO'}, f"Selection Set '{name}': {len(keep)} object(s){note}")
        return {'FINISHED'}


class SURFCORE_OT_selection_set(bpy.types.Operator):
    """Pick > Selection Set (Alias: "Use mouse or enter name of Selection Set to pick / unpick: [Left Toggle]
    [Middle Add] [Right Unpick]"): a named set's objects are toggled (Alias 2027.1: typing the name picked the set,
    typing it again unpicked it), added or unpicked; Create Selection Set (Edit) makes the sets"""
    bl_idname = "surfcore.selection_set"
    bl_label = "Selection Set"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[("TOGGLE", "Toggle", "Pick the set's objects, or unpick them (left)"),
                                               ("ADD", "Add", "Add the set's objects to the pick (middle)"),
                                               ("UNPICK", "Unpick", "Unpick the set's objects (right)"),
                                               ("SAVE", "Create from the pick", "Create Selection Set"),
                                               ("DELETE", "Delete the set", "")], default="TOGGLE")
    name: bpy.props.StringProperty(name="Name", default="", description="The set's name, as typed on Alias' prompt line")
    saved: EnumProperty(name="Saved set", items=_set_items)

    def invoke(self, context, event):
        self.name = ""
        sets = _sets(context.scene)
        if not sets:
            self.action = "SAVE"
        elif self.action == "SAVE":
            self.action = "TOGGLE"
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "action")
        if self.action != "SAVE":
            lay.prop(self, "saved")

    def execute(self, context):
        sets = _sets(context.scene)
        if self.action == "SAVE":
            names = [o.name for o in context.selected_objects if not o.get("sc_display")]
            if not names:
                self.report({'WARNING'}, "Pick list is empty. Please make a selection.")
                return {'CANCELLED'}
            name, keep, left = create_selection_set(context.scene, names)
            self.report({'INFO'}, f"Selection Set '{name}': {len(keep)} object(s)")
            return {'FINISHED'}
        key = self.name if self.name in sets else self.saved
        if key not in sets:
            self.report({'INFO'}, "Selection Set: no such set")
            return {'CANCELLED'}
        if self.action == "DELETE":
            del sets[key]
            _store_sets(context.scene, sets, _exclusive(context.scene))
            return {'FINISHED'}
        obs = [bpy.data.objects[n] for n in sets[key] if n in bpy.data.objects]
        if self.action == "TOGGLE":                  # the set as one item: picked when any member is not
            how = "REMOVE" if obs and all(o.select_get() for o in obs) else "ADD"
        else:
            how = "ADD" if self.action == "ADD" else "REMOVE"
        apply_pick(context, obs, how)
        self.report({'INFO'}, f"Selection Set '{key}': {len(obs)} object(s) {'unpicked' if how == 'REMOVE' else 'picked'}")
        return {'FINISHED'}


class SURFCORE_OT_pick_visible(bpy.types.Operator):
    """Pick Visible: pick every visible object of the current pick mode (curves, surfaces, locators ...)"""
    bl_idname = "surfcore.pick_visible"
    bl_label = "Pick Visible"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        mode = context.scene.surfcore_pick_mode
        if mode in ("CV", "HULL", "EDGE", "CHAIN"):
            mode = "OBJECT"
        obs = [o for o in context.visible_objects if matches(o, mode) and o.type != 'LIGHT' and o.type != 'CAMERA']
        apply_pick(context, obs, "REPLACE")
        self.report({'INFO'}, f"Pick Visible: {len(obs)} object(s)")
        return {'FINISHED'}


class SURFCORE_OT_pick_nothing(bpy.types.Operator):
    """Pick nothing: clear the selection and return to object picking"""
    bl_idname = "surfcore.pick_nothing"
    bl_label = "Pick Nothing"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for ob in context.selected_objects:
            ob.select_set(False)
        context.view_layer.objects.active = None
        context.scene.surfcore_pick_mode = "OBJECT"
        return {'FINISHED'}


class SURFCORE_OT_pick_mode(bpy.types.Operator):
    """Switch the pick mode and make the Pick tool active"""
    bl_idname = "surfcore.pick_mode"
    bl_label = "Pick Mode"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(items=PICK_MODES, default="OBJECT")

    def execute(self, context):
        api = _api()
        context.scene.surfcore_pick_mode = self.mode
        if self.mode in {"CV", "HULL", "FACE", "FACE_LOOP"}:
            # As in Alias: only objects whose controls are displayed offer CVs and hulls to pick.
            if context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            from .curves import is_sc_curve
            surfs = [o for o in context.visible_objects
                     if (api["is_surface"](o) or (is_sc_curve(o) and self.mode == "CV"))
                     and api["controls_on"](o) and not is_templated(o)]
            curves = [o for o in context.selected_objects if o.type == 'CURVE' and self.mode == "CV"]
            meshes = surfs or curves
            for o in context.view_layer.objects:      # displayed surfaces too: only cages enter edit mode
                if o.select_get():
                    o.select_set(False)
            for o in meshes:
                o.select_set(True)
            from . import remember_selection
            remember_selection(context.view_layer)     # cages only: their displays stay out of Edit Mode
            if not meshes:
                self.report({'INFO'}, NO_CONTROLS)
            if meshes:
                context.view_layer.objects.active = meshes[0]
                import sys
                pkg = sys.modules[__package__]
                pkg._busy = True        # no selection sync now: it would select the displays into Edit Mode too
                try:
                    bpy.ops.object.mode_set(mode='EDIT')
                finally:
                    pkg._busy = False
                if meshes[0].type == 'MESH':
                    bpy.ops.mesh.select_mode(type='VERT')
                    bpy.ops.mesh.select_all(action='DESELECT')
        elif context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            bpy.ops.wm.tool_set_by_id(name="surfcore.pick_tool")
        except (RuntimeError, TypeError):
            pass
        return {'FINISHED'}


def _set_all(self, value):
    for name, _label in COMPONENT_TYPES:
        setattr(self, name, value)


def _all_on(self, context):
    if self.all_on:
        _set_all(self, True)
        self.all_on = False


def _all_off(self, context):
    if self.all_off:
        _set_all(self, False)
        self.all_off = False


def _bool(label, desc):
    return BoolProperty(name=label, default=True, description=desc)


class SurfcorePickOptions(bpy.types.PropertyGroup):
    """The scene's Pick Component and Pick Locator options (Alias: their option boxes)."""
    curves: _bool("Curves", "Curves (also curves on surface)")
    construction: _bool("Construction Objects", "Construction points, vectors and planes")
    shells: _bool("Shells", "Surfaces of a shell")
    surfaces: _bool("Surfaces", "Surfaces (of the Surface Types)")
    meshes: _bool("Meshes", "Meshes")
    lights: _bool("Lights", "Lights")
    sections: _bool("Sections", "Sections (Surfcore: point clouds, Alias' scan data)")
    others: _bool("Others", "Everything else: cameras, empties, locators")
    surface_type: EnumProperty(name="Surface Types", items=SURFACE_TYPES, default="ALL")
    measurement: _bool("Measurement", "Distance, angle, radius and closest-point locators")
    deviation: _bool("Deviation", "Deviation locators (Curve to Curve ..., Gap Check)")
    loc_others: _bool("Others", "The other locators (annotations, continuity)")
    ref_curves: _bool("Curves", "Curves of reference files")
    ref_surfaces: _bool("Surfaces", "Surfaces of reference files")
    ref_shells: _bool("Shells", "Shells of reference files")
    ref_meshes: _bool("Meshes", "Meshes of reference files")
    ref_level: EnumProperty(name="Level", items=REFERENCE_LEVELS, default="OBJECT")
    filter_unpickable: BoolProperty(name="Filter Unpickable Layers", default=False,
                                    description="Picking a group leaves out its members on Reference and Inactive "
                                                "layers (Alias: Filter Enabled; pref mo_pick_layered_object 0: off)")
    whole_file: BoolProperty(name="Whole File, as Alias", default=WHOLE_FILE, description=WHOLE_FILE_TIP)
    cos_visual: _bool("Visual", "Visual curves on surface (display-only results; Surfcore makes none of these yet)")
    cos_geometry: _bool("Geometry", "Geometry curves on surface (real curves on surface)")


class _OptionsOp:
    """Shared by Pick Component and Pick Locator: the options are the operator's (option box, last used)
    and are copied to the scene, where the pick reads them."""
    NAMES = ()
    MODE = "OBJECT"

    def invoke(self, context, event):
        o = context.scene.surfcore_pick_opts
        for n in self.NAMES:                    # unless set by the option box: the scene's values
            if not self.properties.is_property_set(n):
                setattr(self, n, getattr(o, n))
        return self.execute(context)

    def execute(self, context):
        o = context.scene.surfcore_pick_opts
        for n in self.NAMES:
            setattr(o, n, getattr(self, n))
        bpy.ops.surfcore.pick_mode(mode=self.MODE)
        return {'FINISHED'}


class SURFCORE_OT_pick_component(_OptionsOp, bpy.types.Operator):
    """Pick Component: pick single objects (also inside groups) of the types set in the option box"""
    bl_idname = "surfcore.pick_component"
    bl_label = "Pick Component"
    bl_options = {'REGISTER', 'UNDO'}
    MODE = "COMPONENT"
    NAMES = tuple(n for n, _l in COMPONENT_TYPES) + ("surface_type",)

    all_on: BoolProperty(name="All On", default=False, update=_all_on, options={'SKIP_SAVE'})
    all_off: BoolProperty(name="All Off", default=False, update=_all_off, options={'SKIP_SAVE'})
    curves: _bool("Curves", "Curves (also curves on surface)")
    construction: _bool("Construction Objects", "Construction points, vectors and planes")
    shells: _bool("Shells", "Surfaces of a shell")
    surfaces: _bool("Surfaces", "Surfaces (of the Surface Types)")
    surface_type: EnumProperty(name="Surface Types", items=SURFACE_TYPES, default="ALL")
    meshes: _bool("Meshes", "Meshes")
    lights: _bool("Lights", "Lights")
    sections: _bool("Sections", "Sections (Surfcore: point clouds, Alias' scan data)")
    others: _bool("Others", "Everything else: cameras, empties, locators")

    def draw(self, context):
        lay = self.layout
        col = lay.column(align=True)
        col.prop(self, "all_on", toggle=True)
        col.prop(self, "all_off", toggle=True)
        g = lay.grid_flow(columns=2, even_columns=True, row_major=True)      # Alias' rows
        for n in ("curves", "construction", "shells", "surfaces"):
            g.prop(self, n)
        lay.label(text="Surface Types")
        lay.prop(self, "surface_type", expand=True)
        g = lay.grid_flow(columns=2, even_columns=True, row_major=True)
        for n in ("meshes", "lights", "sections", "others"):
            g.prop(self, n)


class SURFCORE_OT_pick_locator(_OptionsOp, bpy.types.Operator):
    """Pick Locator: pick locators of the kinds set in the option box"""
    bl_idname = "surfcore.pick_locator"
    bl_label = "Pick Locator"
    bl_options = {'REGISTER', 'UNDO'}
    MODE = "LOCATOR"
    NAMES = ("measurement", "deviation", "loc_others")

    measurement: _bool("Measurement", "Distance, angle, radius and closest-point locators")
    deviation: _bool("Deviation", "Deviation locators (Curve to Curve ..., Gap Check)")
    loc_others: _bool("Others", "The other locators (annotations, continuity)")


class SURFCORE_OT_pick_object(_OptionsOp, bpy.types.Operator):
    """Pick Object: pick objects (a click on a member of a group picks the whole group; Whole File: also an imported file)"""
    bl_idname = "surfcore.pick_object"
    bl_label = "Pick Object"
    bl_options = {'REGISTER', 'UNDO'}
    MODE = "OBJECT"
    NAMES = ("filter_unpickable", "whole_file")

    filter_unpickable: BoolProperty(name="Filter Unpickable Layers", default=False,
                                    description="Picking a group leaves out its members on Reference and Inactive "
                                                "layers (Alias: Filter Enabled; default Filter Off)")
    whole_file: BoolProperty(name="Whole File, as Alias", default=WHOLE_FILE, description=WHOLE_FILE_TIP)


class SURFCORE_OT_pick_cos(_OptionsOp, bpy.types.Operator):
    """Pick Curve on Surface: pick curves on surface of the kinds set in the option box"""
    bl_idname = "surfcore.pick_cos"
    bl_label = "Pick Curve on Surface"
    bl_options = {'REGISTER', 'UNDO'}
    MODE = "COS"
    NAMES = ("cos_visual", "cos_geometry")

    cos_visual: _bool("Visual", "Visual curves on surface (display-only results, Alias pref mo_pick_cos_visual 1)")
    cos_geometry: _bool("Geometry", "Geometry curves on surface (Alias pref mo_pick_cos_geometry 1)")


class SURFCORE_OT_pick_reference(_OptionsOp, bpy.types.Operator):
    """Pick Reference: pick the objects of reference files (in Blender: linked from other .blend files) of the
    level and types set in the option box; no other pick tool picks them, and Move, Rotate and Scale leave them where they are"""
    bl_idname = "surfcore.pick_reference"
    bl_label = "Pick Reference"
    bl_options = {'REGISTER', 'UNDO'}
    MODE = "REFERENCE"
    NAMES = ("ref_curves", "ref_surfaces", "ref_shells", "ref_meshes", "ref_level")

    ref_curves: _bool("Curves", "Curves of reference files")
    ref_surfaces: _bool("Surfaces", "Surfaces of reference files")
    ref_shells: _bool("Shells", "Shells of reference files")
    ref_meshes: _bool("Meshes", "Meshes of reference files")
    ref_level: EnumProperty(name="Level", items=REFERENCE_LEVELS, default="OBJECT")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "ref_level")
        g = lay.grid_flow(columns=2, even_columns=True, row_major=True)
        g.enabled = self.ref_level == "OBJECT"          # (Alias: grey unless the level is Component)
        for n in ("ref_curves", "ref_surfaces", "ref_shells", "ref_meshes"):
            g.prop(self, n)


class SURFCORE_OT_pick_all(bpy.types.Operator):
    """All Objects/Lights: pick every object of the scene (geometry, groups' members, lights ...)"""
    bl_idname = "surfcore.pick_all"
    bl_label = "All Objects/Lights"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        obs = [o for o in context.visible_objects if kind_of(o) is not None and not is_templated(o) and not is_reference(o)]
        apply_pick(context, obs, "ADD")
        self.report({'INFO'}, f"All Objects/Lights: {len(obs)} object(s) picked")
        return {'FINISHED'}


# --------------------------------------------------------------------------- display commands

NO_CONTROLS = ("No CVs are displayed. Pick the surface, then Controls ON "
               "(Alt+Shift+C, or the Display marking menu), then pick CVs or hulls")


def _with_display(obs):
    from . import with_display
    return [x for o in obs for x in with_display(o)]


class SURFCORE_OT_toggle_template(bpy.types.Operator):
    """Toggle template: templated objects are shown as wireframe and are not picked by normal picks"""
    bl_idname = "surfcore.toggle_template"
    bl_label = "Toggle Template"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = list(context.selected_objects)
        for ob in obs:
            set_template(ob, not is_templated(ob))
            ob.select_set(False)
        return {'FINISHED'}


class SURFCORE_OT_toggle_shade(bpy.types.Operator):
    """Hardware Shade (Alias): toggle shaded display of the selected surfaces (or of all surfaces when nothing is
    selected); unshaded, a surface is drawn by its border (natural edges or trim boundary) only"""
    bl_idname = "surfcore.toggle_shade"
    bl_label = "Toggle Shade"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        api = _api()
        obs = [o for o in context.selected_objects if api["is_surface"](o)] or \
              [o for o in context.visible_objects if api["is_surface"](o)]
        from . import display_child
        disp = [d for d in map(display_child, obs) if d is not None]
        shade = any(d.display_type == 'WIRE' for d in disp)
        from .borders import set_wire
        for d in disp:
            set_wire(d, not shade)
        return {'FINISHED'}


class SURFCORE_OT_controls(bpy.types.Operator):
    """Controls ON/OFF: show or hide the CVs and hulls of the picked curves and surfaces (or of all).
    Only objects whose controls are shown offer CVs and hulls to Pick CV / Pick Hull"""
    bl_idname = "surfcore.controls"
    bl_label = "Controls"
    bl_options = {'REGISTER', 'UNDO'}

    show: BoolProperty(name="Show", default=True)
    scope: EnumProperty(name="Scope", items=[("ACTIVE", "Active", "The picked objects"), ("ALL", "All", "Every curve and surface")],
                        default="ACTIVE")

    def execute(self, context):
        from .curves import is_sc_curve
        api = _api()
        pick_mode = context.scene.surfcore_pick_mode
        has_controls = lambda o: api["is_surface"](o) or is_sc_curve(o)      # surfaces and curves
        if self.scope == "ALL":
            obs = [o for o in context.scene.objects if has_controls(o)]
        else:
            obs = list(context.objects_in_mode) if context.mode == 'EDIT_MESH' else list(context.selected_objects)
            obs = [owner(o) for o in obs]
            obs = [o for o in dict.fromkeys(obs) if has_controls(o)]
            if not obs:
                self.report({'INFO'}, "Pick the curves or surfaces first")
                return {'CANCELLED'}
        was_edit = context.mode != 'OBJECT'
        if was_edit:
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in obs:
            api["set_controls"](o, self.show)
        if pick_mode in {"CV", "HULL", "FACE", "FACE_LOOP"}:
            bpy.ops.surfcore.pick_mode(mode=pick_mode)       # re-enter with the new set of shown controls
        return {'FINISHED'}


CONTROL_KEYS = (  # Alias default shortcuts
    ("C", True, True, "ACTIVE"),    # Alt+Shift+C  active (picked) controls on
    ("O", False, True, "ACTIVE"),   # Alt+Shift+O  active controls off
    ("C", True, False, "ALL"),      # Alt+C        all controls on
    ("O", False, False, "ALL"),     # Alt+O        all controls off
)
_keymaps = []


MANY_HIDDEN = 100           # from so many objects on they are hidden or shown in one go


def hide_many(context, want, known=False):
    """Hide or show objects: [(object, hidden)]. Object.hide_set goes through the whole view layer each time (0.7 ms at 20000 objects: Hide
    Unselected took 13 s there), so many are done in one step by Blender's own Hide and Show Hidden Objects; what is left one by one.
    known: they are all in the other state now."""
    layer = context.view_layer
    want = [(x, new) for x, new in want if known or x.hide_get(view_layer=layer) != new]
    many = {new: sum(n == new for _x, n in want) >= MANY_HIDDEN for new in (True, False)}
    area = next(((w, a) for w in context.window_manager.windows for a in w.screen.areas
                 if a.type == 'VIEW_3D' and w.view_layer == layer and a.spaces.active.local_view is None), None)
    if any(many.values()) and area is not None and context.mode == 'OBJECT':
        picked, active = [o for o in layer.objects.selected if o is not None], layer.objects.active
        with context.temp_override(window=area[0], area=area[1], region=next(r for r in area[1].regions if r.type == 'WINDOW')):
            hide = {x for x, new in want if new}
            if many[False]:                     # all are shown, those that stay hidden are hidden again
                shown = {x for x, new in want if not new}
                hide |= {o for o in layer.objects if o is not None and o not in shown and o.hide_get(view_layer=layer)}
                bpy.ops.object.hide_view_clear(select=False)
            if len(hide) >= MANY_HIDDEN:
                for o in layer.objects.selected[:]:
                    o.select_set(False, view_layer=layer)
                for o in hide:
                    o.select_set(True, view_layer=layer)
                if layer.objects.selected:
                    bpy.ops.object.hide_view_set(unselected=False)
            for o in hide:                      # (one that cannot be picked: a template)
                if not o.hide_get(view_layer=layer):
                    o.hide_set(True, view_layer=layer)
            for o in picked:
                if o not in hide:
                    o.select_set(True, view_layer=layer)
            layer.objects.active = active
        want = [(x, new) for x, new in want if not many[False] and not new or x not in hide and new]        # (the others were seen to)
    for x, new in want:
        if x.hide_get(view_layer=layer) != new:
            x.hide_set(new, view_layer=layer)


class SURFCORE_OT_visibility(bpy.types.Operator):
    """Hide picked, hide unpicked, show all, or swap visible and hidden (surfaces keep their display)"""
    bl_idname = "surfcore.visibility"
    bl_label = "Visibility"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(items=[("HIDE", "Invisible", ""), ("HIDE_UNSELECTED", "Hide Unselected", ""),
                                ("SHOW_ALL", "Visible", ""), ("SWAP", "Toggle Visibility", "")], default="HIDE")

    def execute(self, context):
        from .switches import OFF
        api = _api()
        layer = context.view_layer
        roots = [o for o in context.scene.objects if not o.get(api["DISPLAY_KEY"])]
        sel = set(o.name for o in context.selected_objects)
        want = []
        with objects_by_name():                         # (each one's display: one name table)
            for o in roots:
                if OFF in o:                            # (a switch shows and hides it)
                    continue
                hidden = o.hide_get(view_layer=layer)
                if self.action == "HIDE":
                    new = True if o.name in sel else hidden
                elif self.action == "HIDE_UNSELECTED":
                    new = hidden or o.name not in sel
                elif self.action == "SHOW_ALL":
                    new = False
                else:
                    new = not hidden
                want += [(x, new) for x in _with_display([o])]
        hide_many(context, want)
        return {'FINISHED'}


class SURFCORE_OT_center_pivot(bpy.types.Operator):
    """Center Pivot (Alias): both pivots of the picked objects go to the average of their CVs; the
    geometry stays where it is (alias_check/TRANSFORM_2027.md)"""
    bl_idname = "surfcore.center_pivot"
    bl_label = "Center Pivot"
    bl_options = {'REGISTER', 'UNDO'}

    method: EnumProperty(name="Method", items=[
        ("CV_CENTROID", "CV Centroid", "The average of the CVs"),
        ("CV_BOX", "CV Bounding Box", "The centre of the CVs' bounding box"),
        ("GEOMETRY_BOX", "Geometry Bounding Box", "The centre of the curve's or surface's bounding box")],
        default="CV_CENTROID")

    def _centre(self, ob):
        from . import display_child, to_world, cage_points
        from .surfedit import cv_centre
        if self.method == "CV_CENTROID":
            return cv_centre(ob)
        if self.method == "CV_BOX":
            P = np.array(to_world(ob, cage_points(ob)), dtype=np.float64)
        else:
            d = display_child(ob)
            if d is None or not len(d.data.vertices):
                return cv_centre(ob)
            co = np.empty(len(d.data.vertices) * 3)
            d.data.vertices.foreach_get("co", co)
            M = _np(d.matrix_world)
            P = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
        return tuple((P.min(axis=0) + P.max(axis=0)) / 2)

    def execute(self, context):
        from mathutils import Matrix
        from .curves import is_sc_curve
        from .surfedit import pivot_to
        api = _api()
        for ob in list(context.selected_objects):
            if ob.get("sc_display"):
                continue
            if api["is_surface"](ob) or is_sc_curve(ob):
                pivot_to(ob, self._centre(ob))
            elif ob.type == 'MESH' and len(ob.data.vertices):
                # other meshes: the average of their vertices, the mesh kept in place
                M = _np(ob.matrix_world)
                co = np.empty(len(ob.data.vertices) * 3)
                ob.data.vertices.foreach_get("co", co)
                c = co.reshape(-1, 3).mean(axis=0)
                ob.data.transform(Matrix.Translation(Vector(-c)))
                ob.data.update()
                ob.matrix_world.translation = Vector(M[:3, :3] @ c + M[:3, 3])
        return {'FINISHED'}


class SURFCORE_OT_query_edit(bpy.types.Operator):
    """Query Edit (Alias): an object with construction history opens the tool it was built with (its options in the
    options window, its manipulators) and is rebuilt when they change; Change Inputs picks other inputs for it; other
    surfaces show their degree, spans and control points (edit one picked control point exactly)"""
    bl_idname = "surfcore.query_edit"
    bl_label = "Query Edit"
    bl_options = {'REGISTER', 'UNDO'}

    position: FloatVectorProperty(name="Position", size=3, precision=6, subtype='XYZ')

    def _target(self, context):
        api = _api()
        ob = context.active_object
        if not api["is_surface"](ob):
            return None, None
        idx = None
        if ob.mode == 'EDIT':
            bm = bmesh.from_edit_mesh(ob.data)
            sel = [v.index for v in bm.verts if v.select]
            idx = sel[0] if len(sel) == 1 else None
        return ob, idx

    def invoke(self, context, event):
        if context.mode == 'OBJECT' and not context.selected_objects:       # Alias asks for the object first
            from . import prompts
            prompts._session["id"] += 1
            self._sc_sid = prompts._session["id"]
            prompts.waiting["tool"] = self.bl_idname
            prompts.set_status(context, "Query Edit: click an object to edit its construction history (without history: its degree and "
                                        "control points).   Esc: cancel")
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        return self._start(context)

    def modal(self, context, event):
        from . import prompts
        if self._sc_sid != prompts._session["id"]:      # another tool was started
            return {'CANCELLED'}
        esc = event.type == 'ESC' and event.value == 'PRESS'
        if not esc and not (prompts.ctrl_click_adds(context, event) and context.selected_objects):
            return {'PASS_THROUGH'}
        prompts.waiting["tool"] = None
        prompts.set_status(context, None)
        prompts._redraw_views(context)
        return {'CANCELLED'} if esc else self._start(context)

    def _start(self, context):
        from .history import has_tool
        act = context.active_object
        if act is not None and act.mode == 'OBJECT' and has_tool(act):
            # Alias: a left click on an object with history edits its construction history
            return bpy.ops.surfcore.history_edit('INVOKE_DEFAULT', target=act.name)
        ob, idx = self._target(context)
        if ob is None:
            self.report({'WARNING'}, "Pick a surface (or one of its control points) first")
            return {'CANCELLED'}
        if idx is not None:
            self.position = _api()["cage_points"](ob)[idx]
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        api = _api()
        ob, idx = self._target(context)
        d = api["surf_def"](ob)
        col = self.layout.column()
        col.label(text=f"{ob.name}: degree {d['du']} x {d['dv']}, control points {d['nu']} x {d['nv']}")
        spans_u = len(set(d['ku'])) - 1
        spans_v = len(set(d['kv'])) - 1
        col.label(text=f"spans {spans_u} x {spans_v}, rational: no")
        if idx is not None:
            col.label(text=f"control point {idx // d['nv']}, {idx % d['nv']} (local, double precision)")
            col.prop(self, "position", text="")
        else:
            col.label(text="Pick exactly one control point to edit its position")
        from .metadata import info_lines
        for line in info_lines(ob):         # Alias' Information window, Metadata tab
            col.label(text=line)

    def execute(self, context):
        api = _api()
        ob, idx = self._target(context)
        if ob is None or idx is None:
            return {'FINISHED'}
        bpy.ops.object.mode_set(mode='OBJECT')
        pts = api["cage_points"](ob)
        pts[idx] = tuple(self.position)
        api["set_cage_points"](ob, pts)
        bpy.ops.object.mode_set(mode='EDIT')
        return {'FINISHED'}


class SURFCORE_OT_move_pivot(bpy.types.Operator):
    """Set Pivot: toggle moving the pivot only; Move (drag, or Tab and a typed point) then takes the pivot of
    the picked objects, the geometry stays where it is"""
    bl_idname = "surfcore.move_pivot"
    bl_label = "Set Pivot"

    def execute(self, context):
        ts = context.scene.tool_settings
        ts.use_transform_data_origin = not ts.use_transform_data_origin
        if ts.use_transform_data_origin:
            try:
                bpy.ops.wm.tool_set_by_id(name="surfcore.move_tool")
            except (RuntimeError, TypeError):
                pass
        self.report({'INFO'}, "Set Pivot: " + ("on (Move takes the pivot; Tab types its position)"
                                               if ts.use_transform_data_origin else "off"))
        return {'FINISHED'}


def objects_named(context, text):
    """The objects a name typed on Alias' prompt line names: each word an object name, * and ? as wildcards; display
    children and hidden objects are left out. Objects of Reference layers are included here (Alias 2027.1 picks them
    by name, alias_check/PICK_2027.md), but Blender cannot select them: Pick by Name reports them."""
    import fnmatch
    words = text.replace(",", " ").split()
    out = []
    for o in context.view_layer.objects:
        if o.get("sc_display") or not o.visible_get():
            continue
        if any(fnmatch.fnmatchcase(o.name, w) for w in words):
            out.append(o)
    return out


class SURFCORE_OT_pick_by_name(bpy.types.Operator):
    """Pick by name, as on Alias' prompt line ("Use mouse or enter name of item to pick"): each named object is
    toggled, as a left click in Pick Object (Alias 2027.1, 2026-12-13: a typed name adds an unpicked object and unpicks
    a picked one, a wildcard toggles each match); * and ? are wildcards, several names separated by spaces"""
    bl_idname = "surfcore.pick_by_name"
    bl_label = "Enter Name to Pick"
    bl_options = {'REGISTER', 'UNDO'}

    text: StringProperty(name="Name", description="Object names; * and ? as wildcards")

    def invoke(self, context, event):
        self.text = ""
        return context.window_manager.invoke_props_dialog(self, title="Enter name of item to pick")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        named = objects_named(context, self.text)
        blocked = unselectable_collections()
        obs = [o for o in named if not _unselectable(o, blocked)]
        ref = len(named) - len(obs)
        note = f"; {ref} on a Reference (unselectable) layer not picked (Alias would)" if ref else ""
        if not obs:
            self.report({'INFO'}, f"No pickable object named {self.text!r}{note}")
            return {'CANCELLED'}
        apply_pick(context, obs, "TOGGLE")
        from . import remember_selection
        remember_selection(context.view_layer)
        on = sum(1 for o in obs if o.select_get())
        self.report({'INFO'}, f"By name: {on} picked, {len(obs) - on} unpicked{note}")
        return {'FINISHED'}


def _unselectable(o, blocked=None):
    """True if Blender will not select the object: its own Disable Selection or that of a collection holding it,
    directly or through a parent collection (a Reference layer folder)."""
    if o.hide_select:
        return True
    if blocked is None:
        blocked = unselectable_collections()
    from . import collections_of
    return any(c in blocked for c in collections_of(o))


def unselectable_collections():
    """Every collection whose objects Blender will not select: those with Disable Selection and all inside them."""
    out = set()
    for c in bpy.data.collections:
        if c.hide_select and c not in out:
            out.add(c)
            out.update(c.children_recursive)
    return out


# --------------------------------------------------------------------------- the Pick tool

class SURFCORE_TL_pick(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.pick_tool"
    bl_label = "Pick (click = only this, Ctrl+click = add)"
    bl_description = "Click picks only this item; Ctrl+click adds; middle click adds, right click removes; drag for a box (Ctrl or middle drag adds)"
    bl_icon = "ops.generic.select"
    bl_widget = None
    bl_keymap = (
        ("surfcore.pick_click", {"type": 'LEFTMOUSE', "value": 'CLICK'}, {"properties": [("how", 'REPLACE')]}),
        ("surfcore.pick_click", {"type": 'LEFTMOUSE', "value": 'CLICK', "ctrl": True}, {"properties": [("how", 'ADD')]}),
        ("view3d.select_box", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG'}, {"properties": [("mode", 'SET')]}),
        ("view3d.select_box", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG', "ctrl": True}, {"properties": [("mode", 'ADD')]}),
        ("surfcore.mouse", {"type": 'MIDDLEMOUSE', "value": 'PRESS'},
         {"properties": [("kind", 'PICK'), ("button", 'MIDDLEMOUSE'), ("how", 'ADD')]}),
        ("surfcore.mouse", {"type": 'RIGHTMOUSE', "value": 'PRESS'},
         {"properties": [("kind", 'PICK'), ("button", 'RIGHTMOUSE'), ("how", 'REMOVE')]}),
        ("surfcore.pick_by_name", {"type": 'TAB', "value": 'PRESS'}, None),
    )

    def draw_settings(context, layout, tool):
        layout.prop(context.scene, "surfcore_pick_mode", text="Pick")
        if context.scene.surfcore_pick_mode == "CHAIN":
            s = context.scene.surfcore_chain
            layout.prop(s, "tangent")
            layout.prop(s, "use_construction")
            if not s.use_construction:
                layout.prop(s, "gap")
                layout.prop(s, "angle")


class SURFCORE_TL_pick_edit(SURFCORE_TL_pick):
    bl_context_mode = 'EDIT_MESH'
    # Alias' CV / hull prompts take no names ("Use mouse to pick / unpick"); Tab keeps Blender's meaning here
    bl_keymap = tuple(k for k in SURFCORE_TL_pick.bl_keymap if k[0] != "surfcore.pick_by_name")



# --------------------------------------------------------------------------- Move / Rotate / Scale tools
# Blender's own keymaps react to the *press* of the middle button (orbit the view) and the right
# button (context menu) before a tool ever sees a drag. So every Surfcore tool binds the press of
# all three buttons to one modal operator, SURFCORE_OT_mouse, which owns the whole gesture:
#   released without moving  -> pick (click = only this, Ctrl+click = add, middle = add, right = remove)
#   dragged                  -> the tool's transform, done by Surfcore itself (no Blender transform modal)
# Directions, exactly as in Alias:
#   Move, Non-proportional Scale   perspective view: left = X, middle = Y, right = Z (world)
#                                  orthographic view: left = free in the view plane,
#                                  middle = horizontal, right = vertical
#   Rotate                         left = X, middle = Y, right = Z in every view, 0.1 degree per pixel
#   Scale                          left = uniform; orthographic view: middle = horizontal, right = vertical
#                                  (as Non-p Scale; Alias 2027.1, 2026-12-14); perspective view: uniform
# Camera stays on Shift+Alt + left/middle/right (set up in mmenus.py).

BUTTONS = ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')
BUTTON_AXIS = {'LEFTMOUSE': 0, 'MIDDLEMOUSE': 1, 'RIGHTMOUSE': 2}
CLICK_HOW = {'LEFTMOUSE': 'REPLACE', 'MIDDLEMOUSE': 'ADD', 'RIGHTMOUSE': 'REMOVE'}


def _mouse_keymap(kind):
    items = []
    for btn in BUTTONS:
        items.append(("surfcore.mouse", {"type": btn, "value": 'PRESS'},
                      {"properties": [("kind", kind), ("button", btn), ("how", CLICK_HOW[btn])]}))
    items.append(("surfcore.mouse", {"type": 'LEFTMOUSE', "value": 'PRESS', "ctrl": True},
                  {"properties": [("kind", kind), ("button", 'LEFTMOUSE'), ("how", 'ADD')]}))
    if kind == "MOVE":                    # the snap keys held before the press (Alt grid, Ctrl point, Ctrl+Alt curve)
        for btn in BUTTONS:
            for m in ({"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True}):
                if btn != 'LEFTMOUSE' or "alt" in m:
                    items.append(("surfcore.mouse", {"type": btn, "value": 'PRESS', **m},
                                  {"properties": [("kind", kind), ("button", btn), ("how", CLICK_HOW[btn])]}))
    items.append(("surfcore.type_transform", {"type": 'TAB', "value": 'PRESS'}, {"properties": [("kind", kind)]}))
    return tuple(items)


TYPED_PROMPT = {"MOVE": "Enter MOVE amounts (x, y, z)", "ROTATE": "Enter ROTATION amounts (x, y, z)",
                "SCALE": "Enter SCALE", "SCALE_NP": "Enter SCALES (x, y, z)"}


def parse_typed(kind, text):
    """Alias' prompt line for Move / Rotate / Scale / Non-p Scale: "x y z" absolute, "r x y z" relative
    (Alias' Abs / Rel switch). Scale takes one number. Returns (relative, (x, y, z))."""
    t = text.strip().lower().replace(",", " ")
    rel = t.startswith("r")
    if rel or t.startswith("a"):
        t = t[1:]
    vals = [float(v) for v in t.split()]
    if kind == "SCALE":
        if len(vals) != 1:
            raise ValueError("type one scale factor (r f for relative)")
        vals = vals * 3
    elif len(vals) == 2:
        vals.append(0.0 if kind in ("MOVE", "ROTATE") else 1.0)
    if len(vals) != 3:
        raise ValueError("type three numbers: x y z (r x y z for relative)")
    if not np.isfinite(vals).all():                 # (float() takes "nan" and "inf": they would wreck the object)
        raise ValueError("type numbers, not nan or inf")
    if kind in ("SCALE", "SCALE_NP") and any(abs(v) < 1e-12 for v in vals):
        raise ValueError("a scale of 0 is not allowed")
    return rel, tuple(vals)


def typed_matrix(kind, M, rel, vals):
    """The new world matrix of an object (pivot = origin) for a typed Move / Rotate / Scale, as Alias
    (alias_check/TRANSFORM_2027.md): Move ABS puts the pivot at the point, REL adds the vector; Rotate ABS sets
    the angles (XYZ order, about the pivot), REL adds them; Scale / Non-p Scale ABS set the scale (in the
    object's own axes), REL multiply it."""
    from mathutils import Euler, Matrix, Vector
    loc, rot, sca = M.decompose()
    if kind == "MOVE":
        loc = loc + Vector(vals) if rel else Vector(vals)
    elif kind == "ROTATE":
        e = rot.to_euler('XYZ')
        if rel:
            e = Euler((e.x + np.radians(vals[0]), e.y + np.radians(vals[1]), e.z + np.radians(vals[2])), 'XYZ')
        else:
            e = Euler(tuple(np.radians(vals)), 'XYZ')
        rot = e.to_quaternion()
    else:
        sca = Vector((sca.x * vals[0], sca.y * vals[1], sca.z * vals[2])) if rel else Vector(vals)
    return Matrix.LocRotScale(loc, rot, sca)


class SURFCORE_OT_type_transform(bpy.types.Operator):
    """Type the amounts, as on Alias' prompt line: x y z (absolute: Move puts the pivot there, Rotate and
    Scale set the angles / scale) or r x y z (relative: added, scales multiplied). Lengths in scene units"""
    bl_idname = "surfcore.type_transform"
    bl_label = "Enter Amounts"
    bl_options = {'REGISTER', 'UNDO'}

    kind: EnumProperty(items=[("MOVE", "Move", ""), ("ROTATE", "Rotate", ""), ("SCALE", "Scale", ""),
                              ("SCALE_NP", "Non-p Scale", "")], default="MOVE")
    text: StringProperty(name="Amounts", description="x y z (absolute) or r x y z (relative); Scale: one number")

    def invoke(self, context, event):
        self.text = ""
        return context.window_manager.invoke_props_dialog(self, title=TYPED_PROMPT[self.kind] + " (r = relative)")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        try:
            rel, vals = parse_typed(self.kind, self.text)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        if context.mode == 'EDIT_MESH':
            return self._cvs(context, rel, vals)
        obs = to_transform(context)
        if not obs:
            if not context.selected_objects:
                self.report({'INFO'}, "Nothing picked")
            return {'CANCELLED'}
        pivot_only = self.kind == "MOVE" and context.scene.tool_settings.use_transform_data_origin
        for o in obs:
            M = typed_matrix(self.kind, o.matrix_world.copy(), rel, vals)
            if pivot_only and _is_sc(o):
                from .surfedit import pivot_to
                pivot_to(o, tuple(M.translation))       # Set Pivot on: the pivot goes there, the CVs stay
            else:
                o.matrix_world = M
        return {'FINISHED'}

    def _cvs(self, context, rel, vals):
        """Picked CVs: Move ABS puts their centre at the point, REL moves them; Rotate / Scale turn or scale
        them about their object's pivot, as the drags (angles / factors as typed)."""
        from mathutils import Euler
        sets = []
        for ob in context.objects_in_mode:
            bm = bmesh.from_edit_mesh(ob.data)
            vs = [v for v in bm.verts if v.select]
            if vs:
                M = _np(ob.matrix_world)
                w = np.array([tuple(v.co) for v in vs], dtype=np.float64) @ M[:3, :3].T + M[:3, 3]
                sets.append((ob, bm, vs, w, M))
        if not sets:
            self.report({'INFO'}, "Nothing picked")
            return {'CANCELLED'}
        c = np.vstack([s[3] for s in sets]).mean(axis=0)
        v = np.array(vals, dtype=np.float64)
        for ob, bm, vs, w, M in sets:
            o = M[:3, 3]
            if self.kind == "MOVE":
                w2 = w + (v if rel else v - c)
            elif self.kind == "ROTATE":
                R = np.array(Euler(tuple(np.radians(vals)), 'XYZ').to_matrix(), dtype=np.float64)
                w2 = (w - o) @ R.T + o
            else:
                w2 = (w - o) * v + o
            Mi = np.linalg.inv(M)
            for vert, p in zip(vs, w2 @ Mi[:3, :3].T + Mi[:3, 3]):
                vert.co = p
            bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)
        return {'FINISHED'}


def _np(v):
    return np.array(v, dtype=np.float64)


def _is_sc(o):
    """A Surfcore curve or surface (its pivot can move without the CVs)."""
    from .curves import is_sc_curve
    return bool(_api()["is_surface"](o) or is_sc_curve(o))


def _ancestors(o):
    """The object's parents up to the top (Blender has children_recursive but no parent_recursive)."""
    out = []
    p = o.parent
    while p is not None:
        out.append(p)
        p = p.parent
    return out


def snapped_move(t, ortho, button, view_x, view_y):
    """Move onto a snapped point, t away (Alias 2027.1, alias_check/SNAP_2027.md): in orthographic views the middle
    button takes only its horizontal part and the right one only its vertical part; in perspective every button all."""
    if ortho and button == 'MIDDLEMOUSE':
        return (t @ view_x) * view_x
    if ortho and button == 'RIGHTMOUSE':
        return (t @ view_y) * view_y
    return t


# Alias 2027.1 (alias_check/SCALE_RATE_2027.md): new scale = present scale + rate x drag / size, the drag as a length at the
# pivot, the size the diagonal of the object's box without its scale; where the press is plays no part. The rates of one
# Alias window (they may go with its size in pixels); perspective: one drag, seen from above.
# Picked CVs: every mouse step multiplies the scale by 1 + rate x step / size, the size that of all the object's CVs as they are
# at that moment (for a whole object, whose size grows with the scale, that is the sum above).
SCALE_RATE = {"ORTHO": 1.5588, "PERSP": 1.9291}


def box_diagonal(ob):
    """The diagonal of the box of an object (a surface or curve: of what is displayed; a group: of everything in it) in its
    own axes, without its transform; 0: nothing to measure."""
    from . import display_child, is_surface
    from .curves import is_sc_curve
    if is_surface(ob) or is_sc_curve(ob):
        parts = [display_child(ob)]
    else:
        parts = [o for o in (ob, *ob.children_recursive) if not (is_surface(o) or is_sc_curve(o))]
    if abs(ob.matrix_world.determinant()) < 1e-300:
        return 0.0
    Mi = ob.matrix_world.inverted()
    P = [Mi @ o.matrix_world @ Vector(c) for o in parts if o is not None and o.type in {'MESH', 'CURVE', 'SURFACE', 'FONT'}
         and (o.type != 'MESH' or len(o.data.vertices)) for c in o.bound_box]
    return float(np.linalg.norm(np.ptp(np.array(P), axis=0))) if P else 0.0


def scale_added(px, pix, size, ortho):
    """What a drag of px pixels adds to a scale (pix: world length per pixel at the pivot, size: see SCALE_RATE)."""
    return px * pix * SCALE_RATE["ORTHO" if ortho else "PERSP"] / size if size > 1e-9 * pix else px * 0.005


class StepScale:
    """The scale of picked CVs, mouse step by mouse step (Alias, see SCALE_RATE): the factors right / up so far."""

    def __init__(self):
        self.last, self.f = np.zeros(2), np.ones(2)

    def to(self, d, pix, size, ortho, uniform):
        """The factors after the mouse has come to d (pixels from the press); size: the CVs' box as they are now."""
        s, self.last = np.asarray(d, dtype=np.float64) - self.last, np.array(d, dtype=np.float64)
        for i, v in enumerate((drag_way(s),) * 2 if uniform else s):
            self.f[i] *= min(10.0, max(0.1, 1.0 + scale_added(v, pix, size, ortho)))       # (one jump of the mouse stays in bounds)
        return max(1e-6, float(self.f[0])), max(1e-6, float(self.f[1]))


def cvs_diagonal(bm, M):
    """The diagonal of the box of all CVs of a cage in Edit Mode, in its own axes, as a world length (M: its world matrix)."""
    P = np.array([v.co[:] for v in bm.verts], dtype=np.float64).reshape(-1, 3)
    return float(np.linalg.norm(np.ptp(P, axis=0))) * float(np.median(np.linalg.norm(np.asarray(M)[:3, :3], axis=0))) if len(P) else 0.0


def drag_way(d):
    """Scale's uniform drag: the larger of the two ways, with its sign (right, up: larger)."""
    return float(d[0] if abs(d[0]) >= abs(d[1]) else d[1])


SENSITIVITY = {"MOVE": "sens_move", "ROTATE": "sens_rotate", "SCALE": "sens_scale", "SCALE_NP": "sens_scale"}      # the add-on's preferences
FINE = 10.0                                # Shift held during a drag: this much finer


def sensitivity(kind):
    """Mouse Sensitivity of Move, Rotate or Scale (user request 2026-12-28; counted as Alias' in Transform CV): n = 1 / n of the mouse's way."""
    try:
        n = getattr(bpy.context.preferences.addons[__package__].preferences, SENSITIVITY[kind])
    except (KeyError, AttributeError):
        return 1.0
    return max(float(n), 0.01)


def held_point(eye, ray, centre):
    """Where a Move drag in a perspective view holds the object (Alias 2027.1, alias_check/MOVE_PERSPECTIVE_2027.md): the ray of the press meets the
    level plane through the middle of the picked CVs' box; not in front of the viewer: the plane x = middle, then y = middle. None: nowhere."""
    far = 1e4 * max(float(np.linalg.norm(centre - eye)), 1e-9)          # (level with the horizon: no place)
    for k in (2, 0, 1):
        if abs(ray[k]) > 1e-12:
            s = (centre[k] - eye[k]) / ray[k]
            if 0.0 < s < far:
                return eye + s * ray
    return None


def along_axis(eye, ray, at, k):
    """Where the line through `at` along the axis k comes nearest to a ray from the eye, measured from `at`; None when the ray runs along the line
    (within half a degree) or the place is behind the viewer."""
    w, b = at - eye, float(ray[k])
    f = 1.0 - b * b
    if f < 7.6e-5:
        return None
    t = (b * float(w @ ray) - float(w[k])) / f
    return t if float(w @ ray) + t * b > 0.0 else None


def picked_middle(targets):
    """The middle of the box of all CVs of the objects of a drag (what is inside a group, the corners of other objects)."""
    from . import cage_array, display_child, is_surface
    from .curves import is_sc_curve
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    many = len(targets) > 300                           # (a large pick: the boxes Blender has are near enough)
    for ob, _M in targets:
        for o in (ob, *(ob.children_recursive if ob.type == 'EMPTY' else ())):
            ours = is_surface(o) or is_sc_curve(o)
            if not ours and (o.get("sc_display") or o.type not in {'MESH', 'CURVE', 'SURFACE', 'FONT'}):
                continue
            M = _np(o.matrix_world)
            if ours and not many:
                P = cage_array(o)
            else:
                P = np.array([tuple(c) for c in ((display_child(o) if ours else o) or o).bound_box])
            if len(P):
                P = P @ M[:3, :3].T + M[:3, 3]
                lo, hi = np.minimum(lo, P.min(axis=0)), np.maximum(hi, P.max(axis=0))
    return 0.5 * (lo + hi) if np.isfinite(lo).all() else np.mean([_np(o.matrix_world.translation) for o, _M in targets], axis=0)


class DragWay:
    """The way of a drag that counts (pixels): each mouse step divided by the sensitivity at that moment, so that pressing or letting go of
    Shift during the drag changes the rate from there on and nothing jumps."""

    def __init__(self, start):
        self.last, self.d = np.array(start, dtype=np.float64), np.zeros(2)

    def to(self, pos, n):
        pos = np.array(pos, dtype=np.float64)
        self.d += (pos - self.last) / n
        self.last = pos
        return self.d.copy()


def draw_sensitivity(context, layout, tool, kind="MOVE"):
    p = context.preferences.addons[__package__].preferences
    layout.prop(p, SENSITIVITY[kind])


class SURFCORE_OT_mouse(bpy.types.Operator):
    """Click to pick, drag to transform (the button chooses the direction)"""
    bl_idname = "surfcore.mouse"
    bl_label = "Surfcore Mouse"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    kind: EnumProperty(items=[("PICK", "Pick", ""), ("MOVE", "Move", ""), ("ROTATE", "Rotate", ""),
                              ("SCALE_NP", "Non-proportional Scale", ""), ("SCALE", "Scale", "")], default="MOVE")
    button: EnumProperty(items=[(b, b, "") for b in BUTTONS], default='LEFTMOUSE')
    how: EnumProperty(items=[("REPLACE", "Replace", ""), ("TOGGLE", "Toggle", ""), ("ADD", "Add", ""),
                             ("REMOVE", "Remove", "")], default="REPLACE")

    # ---------------------------------------------------------------- gesture
    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D' or context.region_data is None:
            return {'PASS_THROUGH'}
        self.start = (event.mouse_region_x, event.mouse_region_y)
        self.dragging = False
        self.targets = None
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            pos = (event.mouse_region_x, event.mouse_region_y)
            self.mods = (event.alt, event.ctrl)
            if self.dragging:
                self.rate = sensitivity(self.kind) * (FINE if event.shift else 1.0)
            else:
                thr = context.preferences.inputs.drag_threshold_mouse
                if abs(pos[0] - self.start[0]) + abs(pos[1] - self.start[1]) < thr:
                    return {'RUNNING_MODAL'}
                self.dragging = True
                if self.kind == "PICK":
                    if self.button == 'MIDDLEMOUSE':
                        # middle drag in the Pick tool: box that adds (Blender's box gesture ends on middle release)
                        bpy.ops.view3d.select_box('INVOKE_DEFAULT', mode='ADD', wait_for_input=False)
                        return {'FINISHED'}
                    self.dragging = False      # right button: no box, the release still removes
                    return {'RUNNING_MODAL'}
                if not self._begin(context):
                    return {'CANCELLED'}
                self.way, self.rate = DragWay(self.start), sensitivity(self.kind) * (FINE if event.shift else 1.0)
            self._apply(context, pos)
            return {'RUNNING_MODAL'}
        if event.type == self.button and event.value == 'RELEASE':
            if not self.dragging:
                bpy.ops.surfcore.pick_click('INVOKE_DEFAULT', how=self.how)
                return {'FINISHED'}
            self._end(context)
            return {'FINISHED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            if self.dragging:
                self._restore()
                self._end(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    # ---------------------------------------------------------------- transform
    def _begin(self, context):
        rv3d = context.region_data
        self.view_x, self.view_y, self.ortho = view3d_utils.plane_of(context.region, rv3d)
        self.map = view3d_utils.stretched(context.region)       # (a non proportional view: a length per pixel across and another one up)
        self.exact = None
        if context.mode == 'EDIT_MESH':
            self.edit = True
            self.targets = []
            pm = context.scene.get("sc_prop_mod")
            pm = json.loads(pm) if pm else None
            centres = []
            for ob in context.objects_in_mode:
                bm = bmesh.from_edit_mesh(ob.data)
                vs = [v for v in bm.verts if v.select]
                if not vs:
                    continue
                M = _np(ob.matrix_world)
                wts = np.ones(len(vs))
                if pm and pm.get("use") and len(vs) == 1:
                    # Alias' Proportional Mod: the primary CV's neighbours follow with their weights
                    from .surfedit import prop_mod_targets
                    bm.verts.ensure_lookup_table()
                    tw = prop_mod_targets(ob, vs[0].index, pm)
                    centres.append(_np(vs[0].co) @ M[:3, :3].T + M[:3, 3])
                    vs = [bm.verts[i] for i in tw]
                    wts = np.array(list(tw.values()))
                loc = np.array([tuple(v.co) for v in vs], dtype=np.float64)
                world = loc @ M[:3, :3].T + M[:3, 3]
                self.targets.append((ob, bm, vs, world, M, wts))
            if not self.targets:
                self.report({'INFO'}, "Nothing picked")
                return False
            if self.map is not None and self.kind == "MOVE":
                from .nonprop import Exact
                self.exact = Exact([(t[0], t[1], t[2]) for t in self.targets])
                self.targets = [(*t[:3], self.exact.world(i), *t[4:]) for i, t in enumerate(self.targets)]
            if centres and len(centres) == len(self.targets):
                allp = np.vstack(centres)
            else:
                allp = np.vstack([t[3] for t in self.targets])
            self.pivot = allp.mean(axis=0)
            self.middle = 0.5 * (allp.min(axis=0) + allp.max(axis=0))
        else:
            self.edit = False
            obs = to_transform(context)
            if not obs:
                if not context.selected_objects:
                    self.report({'INFO'}, "Nothing picked")
                return False
            self.targets = [(o, o.matrix_world.copy()) for o in obs]
            self.pivot = np.mean([_np(o.matrix_world.translation) for o in obs], axis=0)
            self.pivot_only = self.kind == "MOVE" and context.scene.tool_settings.use_transform_data_origin
            if self.kind in ("SCALE_NP", "SCALE") and self.ortho:
                # Alias keeps a non-proportional scale in each object's own axes: the view's horizontal and
                # vertical directions scale the local axes closest to them
                self.np_axes = []
                for o, M0 in self.targets:
                    R = _np(M0.to_3x3().normalized())
                    self.np_axes.append((int(np.argmax(np.abs(self.view_x @ R))),
                                         int(np.argmax(np.abs(self.view_y @ R)))))
        self.region, self.rv3d, self.held = context.region, rv3d, None
        if not self.edit:
            self.middle = picked_middle(self.targets) if not self.ortho else self.pivot
        at = self.pivot
        if not self.ortho and view3d_utils.location_3d_to_region_2d(self.region, rv3d, Vector(at)) is None:
            at = self.middle                            # (an imported part's origin may lie behind the viewer)
        self.pix = self._world_per_pixel(at)
        self.pixs = (self.pix, self.pix) if self.map is None else (self.map.sx, self.map.sy)
        if self.kind in ("SCALE", "SCALE_NP"):
            size = lambda o: box_diagonal(o) * float(np.median(np.abs(_np(o.matrix_world.to_scale()))))
            if self.edit:
                self.grown = StepScale()
            else:
                # the object's own scale: the drag adds to it; several objects: one amount, by the largest
                self.own = [np.where(s > 1e-12, s, 1.0) for s in (np.abs(_np(o.matrix_basis.to_scale())) for o, _M in self.targets)]
                self.size = max(size(o) / float(np.median(s)) for (o, _M), s in zip(self.targets, self.own))
        return True

    def _world_per_pixel(self, p):
        a = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, (0, 0), Vector(p))
        b = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, (1, 0), Vector(p))
        return (b - a).length or 1e-3

    def _ray(self, pos):
        return _np(view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, pos))

    def _drag_along(self, k, d):
        """World distance along the axis k that follows the mouse drag d (pixels) in a perspective view, as Alias."""
        if getattr(self, "held", None) is None:
            eye = _np(view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, self.start))
            ray = self._ray(self.start)
            at = held_point(eye, ray, self.middle)
            if at is None:
                at = eye + ray * (abs(float((self.middle - eye) @ ray)) or 1.0)
            self.held, self.way_there = (eye, at, along_axis(eye, ray, at, k)), 0.0
        eye, at, t0 = self.held
        if t0 is None:                                  # the axis points at the viewer: vertical mouse motion
            return d[1] * self._world_per_pixel(at)
        t = along_axis(eye, self._ray((self.start[0] + d[0], self.start[1] + d[1])), at, k)
        if t is not None:                               # (past the axis' vanishing point: it stays where it was)
            self.way_there = t - t0
        return self.way_there

    def _apply(self, context, pos):
        way, rate = getattr(self, "way", None), getattr(self, "rate", 1.0)
        flat, exact = getattr(self, "map", None), getattr(self, "exact", None)          # (a non proportional view)
        wide, high = getattr(self, "pixs", None) or (getattr(self, "pix", 0.0),) * 2
        d = way.to(pos, rate) if way is not None else np.array([pos[0] - self.start[0], pos[1] - self.start[1]], dtype=np.float64)
        k = BUTTON_AXIS[self.button]
        A = np.eye(4)
        p = self.pivot
        info = ""
        if self.kind == "MOVE":
            if self.ortho:
                if self.button == 'LEFTMOUSE':
                    t = d[0] * wide * self.view_x + d[1] * high * self.view_y
                elif self.button == 'MIDDLEMOUSE':
                    t = d[0] * wide * self.view_x
                else:
                    t = d[1] * high * self.view_y
            else:
                t = self._drag_along(k, d) * np.eye(3)[k]
            alt, ctrl = getattr(self, "mods", (False, False))
            if alt or ctrl:         # Alias snapping while moving: Alt grid, Ctrl point, Ctrl+Alt curve
                from .curves import snap
                names = {o.name for o in context.selected_objects}
                if not hasattr(self, "_lock"):         # curve snap: the curve under the press (Alias)
                    self._lock = {}
                    if alt and ctrl:
                        snap(context, self.region, self.rv3d, self.start, alt, ctrl, exclude=names, lock=self._lock)
                q, what = snap(context, self.region, self.rv3d, pos, alt, ctrl, exclude=names,
                               spacing=context.scene.surfcore_curve.grid_spacing, lock=self._lock)
                if what or (alt and ctrl):             # pressed beside every curve: the pivot goes to the mouse
                    t = np.array(q, dtype=np.float64) - p
                    if flat is not None and what not in ("point", "curve"):         # (the grid and the mouse have no depth)
                        t = t @ self.view_x * self.view_x + t @ self.view_y * self.view_y
                    t = snapped_move(t, self.ortho, self.button, self.view_x, self.view_y)
                    info = f"[{what} snap] " if what else ""
            A[:3, 3] = t
            if flat is None:
                info += "Move  dx %.4f  dy %.4f  dz %.4f" % tuple(t)
            else:                                      # (moves of thousandths of a millimetre)
                from .units import mm_per_unit
                info += "Move  dx %.5f  dy %.5f  dz %.5f mm" % tuple(t * mm_per_unit(context.scene))
        elif self.kind == "ROTATE":
            ang = np.radians(d[0] * 0.1)          # Alias 2027.1: 0.1 degree per pixel (100 px = 10 degrees)
            c, s_ = np.cos(ang), np.sin(ang)
            i, j = [(1, 2), (2, 0), (0, 1)][k]
            R = np.eye(3)
            R[i, i], R[i, j], R[j, i], R[j, j] = c, -s_, s_, c
            A[:3, :3] = R
            A[:3, 3] = p - R @ p
            info = "Rotate %s  %.3f deg" % ("XYZ"[k], np.degrees(ang))
        else:
            uniform = self.kind == "SCALE" and (not self.ortho or self.button == 'LEFTMOUSE')
            if self.edit:                          # picked CVs: step by step, by the size of all CVs as they are now
                at = self.grown.to(d, self.pix, max(cvs_diagonal(t[1], t[4]) for t in self.targets), self.ortho, uniform)
                f = lambda v, i=0: at[i]
            else:
                f = lambda v, i=0: max(1e-6, 1.0 + scale_added(v, self.pix, self.size, self.ortho))
            if uniform:
                self.np_f = (f(drag_way(d)),) * 2
                S = np.eye(3) * self.np_f[0]
            elif self.ortho:
                hx = np.outer(self.view_x, self.view_x)
                hy = np.outer(self.view_y, self.view_y)
                fx = f(d[0]) if self.button in ('LEFTMOUSE', 'MIDDLEMOUSE') else 1.0
                fy = f(d[1], 1) if self.button in ('LEFTMOUSE', 'RIGHTMOUSE') else 1.0
                S = np.eye(3) + (fx - 1.0) * hx + (fy - 1.0) * hy
                self.np_f = (fx, fy)
            else:
                S = np.eye(3)
                S[k, k] = f(d[0])
                self.np_f = (S[k, k], 1.0)
            A[:3, :3] = S
            A[:3, 3] = p - S @ p
            info = "Scale  %.4f %.4f %.4f" % tuple(np.diag(S))
        self._set(A)
        if exact is not None:
            info += exact.note()
        context.area.header_text_set(info + ("   sensitivity 1 / %g" % rate if abs(rate - 1.0) > 1e-9 else ""))

    def _set(self, A):
        from mathutils import Matrix
        if self.edit:
            if getattr(self, "exact", None) is not None:
                self.exact.move(A[:3, 3], [t[5] for t in self.targets])
                return
            for ob, bm, vs, world, M, wts in self.targets:
                t = A[:3, 3]
                if self.kind in ("ROTATE", "SCALE", "SCALE_NP") and (wts == 1.0).all():
                    # about the object's pivot (Alias 2027.1, alias_check/TRANSFORM_2027.md), not the CVs' middle
                    t = M[:3, 3] - A[:3, :3] @ M[:3, 3]
                w = world + (world @ A[:3, :3].T + t - world) * wts[:, None]
                Mi = np.linalg.inv(M)
                loc = w @ Mi[:3, :3].T + Mi[:3, 3]
                for v, c in zip(vs, loc):
                    v.co = c
                bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)
        else:
            for i, (ob, M0) in enumerate(self.targets):
                if self.kind in ("SCALE", "SCALE_NP"):
                    # added to the scale there is, not multiplied with it
                    grow = lambda a, own: max(1e-6, 1.0 + (a - 1.0) / float(own))
                if self.kind == "SCALE_NP" or (self.kind == "SCALE" and self.ortho and self.button != 'LEFTMOUSE'):
                    # Alias (alias_check/TRANSFORM_2027.md): the scale is kept in the object's own axes,
                    # about its pivot (the origin): the button / view direction picks the local axis
                    s = np.ones(3)
                    if self.ortho:
                        ax, ay = self.np_axes[i]
                        if self.button in ('LEFTMOUSE', 'MIDDLEMOUSE'):
                            s[ax] = grow(self.np_f[0], self.own[i][ax])
                        if self.button in ('LEFTMOUSE', 'RIGHTMOUSE'):
                            s[ay] *= grow(self.np_f[1], self.own[i][ay])
                    else:
                        j = BUTTON_AXIS[self.button]
                        s[j] = grow(self.np_f[0], self.own[i][j])
                    ob.matrix_world = M0 @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))
                elif self.kind == "SCALE":                  # (an object with different scales keeps their proportions)
                    s = grow(self.np_f[0], np.median(self.own[i]))
                    ob.matrix_world = M0 @ Matrix.Diagonal((s, s, s, 1.0))
                elif self.kind == "ROTATE":
                    # each object about its own pivot (Alias: two picked objects turn about their own pivots)
                    o = _np(M0.translation)
                    B = A.copy()
                    B[:3, 3] = o - A[:3, :3] @ o
                    ob.matrix_world = Matrix(B.tolist()) @ M0
                elif getattr(self, "pivot_only", False) and _is_sc(ob):
                    # Set Pivot is on: the move takes the pivot only, the CVs stay (Alias' Set Pivot)
                    from .surfedit import pivot_to
                    pivot_to(ob, tuple(A[:3, :3] @ _np(M0.translation) + A[:3, 3]))
                else:
                    ob.matrix_world = Matrix(A.tolist()) @ M0

    def _restore(self):
        self.np_f = (1.0, 1.0)
        self._set(np.eye(4))

    def _end(self, context):
        if getattr(self, "exact", None) is not None:
            self.exact.done()
        context.area.header_text_set(None)


class SURFCORE_TL_move(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.move_tool"
    bl_label = "Move (left X, middle Y, right Z)"
    bl_description = ("Perspective: drag left = X, middle = Y, right = Z. Orthographic: left = free in the view plane, "
                      "middle = horizontal, right = vertical. Click picks (Ctrl+click adds)")
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = _mouse_keymap("MOVE")

    def draw_settings(context, layout, tool):
        draw_sensitivity(context, layout, tool, "MOVE")


class SURFCORE_TL_move_edit(SURFCORE_TL_move):
    bl_context_mode = 'EDIT_MESH'


class SURFCORE_TL_rotate(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.rotate_tool"
    bl_label = "Rotate (left X, middle Y, right Z)"
    bl_description = "Drag with the left button to rotate about X, middle about Y, right about Z"
    bl_icon = "ops.transform.rotate"
    bl_widget = None
    bl_keymap = _mouse_keymap("ROTATE")

    def draw_settings(context, layout, tool):
        draw_sensitivity(context, layout, tool, "ROTATE")


class SURFCORE_TL_rotate_edit(SURFCORE_TL_rotate):
    bl_context_mode = 'EDIT_MESH'


class SURFCORE_TL_scale_np(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.scale_np_tool"
    bl_label = "Non-proportional Scale (left X, middle Y, right Z)"
    bl_description = ("Perspective: drag left = X, middle = Y, right = Z. Orthographic: left = free in the view plane, "
                      "middle = horizontal, right = vertical. Click picks (Ctrl+click adds)")
    bl_icon = "ops.transform.resize"
    bl_widget = None
    bl_keymap = _mouse_keymap("SCALE_NP")

    def draw_settings(context, layout, tool):
        draw_sensitivity(context, layout, tool, "SCALE_NP")


class SURFCORE_TL_scale_np_edit(SURFCORE_TL_scale_np):
    bl_context_mode = 'EDIT_MESH'


class SURFCORE_TL_scale(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.scale_tool"
    bl_label = "Scale (left uniform; ortho: middle horizontal, right vertical)"
    bl_description = "Drag to scale: left = uniform; in an orthographic view middle = horizontal, right = vertical (Alias)"
    bl_icon = "ops.transform.resize"
    bl_widget = None
    bl_keymap = _mouse_keymap("SCALE")

    def draw_settings(context, layout, tool):
        draw_sensitivity(context, layout, tool, "SCALE")


class SURFCORE_TL_scale_edit(SURFCORE_TL_scale):
    bl_context_mode = 'EDIT_MESH'


AXIS_TOOLS = (SURFCORE_TL_move, SURFCORE_TL_move_edit, SURFCORE_TL_rotate, SURFCORE_TL_rotate_edit,
              SURFCORE_TL_scale_np, SURFCORE_TL_scale_np_edit, SURFCORE_TL_scale, SURFCORE_TL_scale_edit)


class SURFCORE_OT_use_tool(bpy.types.Operator):
    """Make one of the Surfcore tools active"""
    bl_idname = "surfcore.use_tool"
    bl_label = "Use Tool"
    description = classmethod(tip)

    tool: bpy.props.StringProperty(default="surfcore.move_tool")

    def execute(self, context):
        from .curves import finish
        finish(context)                       # choosing a tool again starts a new curve, as in Alias
        try:
            bpy.ops.wm.tool_set_by_id(name=self.tool)
        except (RuntimeError, TypeError) as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


CLASSES = (SurfcorePickOptions, SURFCORE_OT_pick_component, SURFCORE_OT_pick_locator, SURFCORE_OT_pick_reference,
           SURFCORE_OT_pick_object, SURFCORE_OT_pick_cos,
           SURFCORE_OT_pick_all,
           SURFCORE_OT_mouse, SURFCORE_OT_use_tool, SURFCORE_OT_pick_click, SURFCORE_OT_pick_visible, SURFCORE_OT_selection_set, SURFCORE_OT_create_selection_set, SURFCORE_OT_pick_nothing, SURFCORE_OT_pick_by_name, SURFCORE_OT_pick_mode, SURFCORE_OT_toggle_template,
           SURFCORE_OT_toggle_shade, SURFCORE_OT_controls, SURFCORE_OT_visibility, SURFCORE_OT_center_pivot,
           SURFCORE_OT_query_edit, SURFCORE_OT_move_pivot, SURFCORE_OT_type_transform)


def register():
    bpy.types.Scene.surfcore_pick_mode = EnumProperty(name="Pick mode", items=PICK_MODES, default="OBJECT")
    from .prompts import _options_box
    for c in CLASSES:
        if c in (SURFCORE_OT_pick_component, SURFCORE_OT_pick_locator, SURFCORE_OT_pick_reference,
                 SURFCORE_OT_pick_object, SURFCORE_OT_pick_cos):
            _options_box(c)                     # the palette circle opens their options (Alias' option box)
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_pick_opts = bpy.props.PointerProperty(type=SurfcorePickOptions)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for km_name in ("Object Mode", "Mesh", "Curve"):
            km = kc.keymaps.new(name=km_name, space_type='EMPTY')
            for key, show, shift, scope in CONTROL_KEYS:
                kmi = km.keymap_items.new("surfcore.controls", key, 'PRESS', alt=True, shift=shift)
                kmi.properties.show = show
                kmi.properties.scope = scope
                _keymaps.append((km, kmi))
    bpy.utils.register_tool(SURFCORE_TL_pick, separator=True, group=False)
    bpy.utils.register_tool(SURFCORE_TL_pick_edit, separator=True, group=False)
    for t in AXIS_TOOLS:
        bpy.utils.register_tool(t, separator=False, group=False)


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()
    for t in reversed(AXIS_TOOLS):
        bpy.utils.unregister_tool(t)
    bpy.utils.unregister_tool(SURFCORE_TL_pick_edit)
    bpy.utils.unregister_tool(SURFCORE_TL_pick)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    if hasattr(bpy.types.Scene, "surfcore_pick_mode"):
        del bpy.types.Scene.surfcore_pick_mode
    if hasattr(bpy.types.Scene, "surfcore_pick_opts"):
        del bpy.types.Scene.surfcore_pick_opts
