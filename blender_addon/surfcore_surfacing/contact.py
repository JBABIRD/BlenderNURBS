# SPDX-License-Identifier: GPL-3.0-or-later
"""Contact Analysis (Alias Evaluate > Contact Analysis): where a head (a sphere) can touch a collection of surfaces and
meshes, and whether it would touch something sharp there; shown as colours on them (a diagnostic shade: it stays, follows
the geometry, and goes with another diagnostic shade or the X of its box).

Autodesk's help (Alias 2010 / 2014 / 2015 reference, Evaluate > Contact Analysis): the sphere touches the surface at a
point without intersecting any other part of the surfaces: green where it fits, blue-gray where it cannot; only where it
fits are the surfaces examined for sharpness: red where the radius of curvature is equal to or smaller than Radius, and
at boundary vertices of two disjoint surfaces lying close to one another whose normals differ by more than the
Triangulation Angle Tolerance. The normals must be unified (the sphere lies on their side). Options and defaults from
Alias' prefs (mo_contact_*, lengths in cm) and its window: Sphere Radius 100 mm, Radius 1 mm, Triangulation Angle Tolerance 0.0035
(radians: 0.2 degrees; the box here takes degrees).

Compared with Alias 2027.1 (alias_check/CONTACT_ANALYSIS_2027.md): the same rules, but Alias looks only at the vertices of its display
triangulation (the four corners of a flat floor, no point inside a cylinder: it finds neither an obstacle over the middle of the one nor
the radius of the other) and blends the colours between them. Here every display point is measured: the sphere touches at each display point on the side of the
visual normal; it fits when no surface or mesh comes nearer to its centre than its radius (surfaces: the exact closest
point on the trimmed face; meshes: the nearest triangle); an overlap of up to 0.01 mm still counts as fitting. The radius of curvature is the smaller principal radius (surfaces only; meshes get
no curvature check). Boundary vertices count as close to another surface within 0.01 mm (Alias' construction position
tolerance); angles below 0.01 deg are taken as 0 (numerical noise at a tangent seam). The colours' exact shades are
not recorded (green, a blue-gray, red).
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, StringProperty

COLOR_ATTR = "sc_contact"
MAT_NAME = "Surfcore Contact"
VIEW_KEY = "sc_contact_view"
FIT = (0, 255, 0)                 # the sphere fits (green)
NO_FIT = (112, 128, 160)          # it cannot (blue-gray)
SHARP = (255, 0, 0)               # sharp where it fits (red)
CLOSE_MM = 0.01                   # boundary vertices this close to another surface are examined for a sharp edge (Alias: between 0.008 and 0.012)
OVERLAP_MM = 0.01                 # the sphere may go this deep into another part (a tangent joint bent inwards by up to 0.8 degrees)
ANGLE_DEG = 0.2005                # Alias' 0.0035 radians
NOISE_DEG = 0.01
STATE = {"timer": False, "names": set(), "stats": None, "views": None, "sig": {}}


def _sc():
    from . import sc
    return sc


def _lin(c):
    c = np.asarray(c, dtype=float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def names_of(scene):
    try:
        return list(json.loads(scene.surfcore_contact_set or "[]"))
    except ValueError:
        return []


def measures(ob):
    """Is the analysis on and `ob` one of its objects (its display then keeps its points along straight directions)?"""
    scene = bpy.context.scene
    return bool(getattr(scene, "surfcore_contact", False)) and ob.name in names_of(scene)


# --------------------------------------------------------------------------- sampling

def _boundary(me):
    """Which vertices lie on an edge with one face."""
    n = np.zeros(len(me.edges), dtype=np.int32)
    ei = np.empty(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("edge_index", ei)
    np.add.at(n, ei, 1)
    ev = np.empty(2 * len(me.edges), dtype=np.int64)
    me.edges.foreach_get("vertices", ev)
    out = np.zeros(len(me.vertices), dtype=bool)
    out[ev.reshape(-1, 2)[n == 1].ravel()] = True
    return out


def samples(ob):
    """(display or mesh, world points (n, 3), unit normals on the visual side (n, 3), surface (world, visual) or None,
    (u, v) (n, 2) or None, boundary mask (n,)); None when it has nothing to show."""
    from . import is_surface
    from .curveval import _samples
    from .devmap import _canvas, plain_mesh
    if ob is None or not (is_surface(ob) or plain_mesh(ob)):
        return None
    disp = _canvas(ob)
    if disp is None or disp.type != 'MESH' or not len(disp.data.vertices):
        return None
    me = disp.data
    M = np.array(disp.matrix_world)
    co = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", co)
    P = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    nr = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("normal", nr)
    N = nr.reshape(-1, 3) @ np.linalg.inv(M[:3, :3])        # (inverse transpose, as rows)
    S = uv = None
    if is_surface(ob):
        got = _samples(ob)
        if got is not None and len(got[2]) == len(P):
            _d, S, uv = got
            pts, nrm = _sc().surface_eval(S, list(map(tuple, uv.tolist())))
            P = np.array(pts, dtype=float)
            n2 = np.array(nrm, dtype=float)
            ok = np.linalg.norm(n2, axis=1) > 1e-12               # (a pole: the display's normal)
            N[ok] = n2[ok]
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
    return disp, P, N, S, uv, _boundary(me)


def _closest(ref, P):
    """Distances and unit normals (visual side) of the nearest points of one object to the points P."""
    from .diagnose import face_of
    from .visual import opposite
    kind, ob = ref
    if kind == "S":
        S, loops = face_of(ob)
        rows = _sc().face_closest_many(S, loops, [tuple(map(float, p)) for p in P])
        d = np.array([r[3] for r in rows], dtype=float)
        N = np.array([r[4] for r in rows], dtype=float).reshape(-1, 3)
        if opposite(ob):
            N = -N
        return d, N
    tree = ob
    d, N = np.full(len(P), np.inf), np.zeros((len(P), 3))
    for i, p in enumerate(P):
        loc, nrm, _idx, dd = tree.find_nearest(p)
        if loc is not None:
            d[i], N[i] = dd, tuple(nrm)
    return d, N


def _refs(names):
    """Per object (name, ("S", object) or ("M", BVH tree of its world triangles))."""
    from mathutils.bvhtree import BVHTree
    from . import is_surface
    from .devmap import plain_mesh
    out = []
    for n in names:
        ob = bpy.data.objects.get(n)
        if ob is None:
            continue
        if is_surface(ob):
            out.append((n, ("S", ob)))
        elif plain_mesh(ob):
            deps = bpy.context.evaluated_depsgraph_get()
            ev = ob.evaluated_get(deps)
            me = ev.to_mesh()
            try:
                M = ob.matrix_world
                verts = [M @ v.co for v in me.vertices]
                polys = [tuple(p.vertices) for p in me.polygons]
            finally:
                ev.to_mesh_clear()
            if polys:
                out.append((n, ("M", BVHTree.FromPolygons(verts, polys))))
    return out


def analyse(names, sphere, radius, angle, mm=1.0):
    """{name: (canvas, classes)}: per point 0 the sphere cannot fit, 1 it fits, 2 it fits and the place is sharp.
    sphere / radius in scene units, angle in degrees, mm: millimetres per scene unit."""
    refs = _refs(names)
    data = {n: samples(bpy.data.objects.get(n)) for n, _r in refs}
    out = {}
    close = CLOSE_MM / mm
    lim = max(float(angle), NOISE_DEG)
    for n, _r in refs:
        got = data.get(n)
        if got is None:
            continue
        disp, P, N, S, uv, edge = got
        C = P + sphere * N
        near = np.full(len(P), np.inf)
        for _m, r in refs:
            near = np.minimum(near, _closest(r, C)[0])
        fit = near >= sphere - max(min(OVERLAP_MM / mm, 1e-3 * sphere), 1e-6 * sphere) - 1e-12     # (it touches its own point at its radius)
        sharp = np.zeros(len(P), dtype=bool)
        if S is not None and radius > 0.0:
            k = np.frombuffer(_sc().surface_curvatures([(S, np.ascontiguousarray(uv, dtype=np.float64).tobytes())],
                                                       "PMAX")[0], dtype=np.float64)
            sharp |= np.abs(k) * radius >= 1.0 - 1e-9
        idx = np.nonzero(edge & fit)[0]
        if len(idx):
            for m, r in refs:
                if m == n:
                    continue
                d, Nb = _closest(r, P[idx])
                cos = np.clip(np.einsum("ij,ij->i", N[idx], Nb), -1.0, 1.0)
                hit = (d <= close) & (np.degrees(np.arccos(cos)) > lim)
                sharp[idx[hit]] = True
        out[n] = (disp, np.where(fit, np.where(sharp, 2, 1), 0).astype(np.int8))
    return out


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


def _paint(ob, disp, cls):
    from .cadio import show_material
    from .devmap import _own_slots
    me = disp.data
    rgb = _lin(np.array([NO_FIT, FIT, SHARP]))[cls]
    rgba = np.concatenate([rgb, np.ones((len(rgb), 1))], axis=1).astype(np.float32)
    c = me.color_attributes.get(COLOR_ATTR)
    if c is not None and (c.domain != 'POINT' or c.data_type != 'FLOAT_COLOR'):
        me.color_attributes.remove(c)
        c = None
    if c is None:
        c = me.color_attributes.new(COLOR_ATTR, 'FLOAT_COLOR', 'POINT')
    c.data.foreach_set("color", rgba.reshape(-1))
    me.color_attributes.active_color = c
    if disp is ob:
        _own_meshes.add(ob.name)
        _own_slots(ob, _material())
    else:
        show_material(disp, _material())
    me.update()


_own_meshes = set()


def apply(scene):
    """Analyse and colour the objects of the set; statistics (points: fit, sharp, total) for the box."""
    from .units import mm_per_unit
    names = names_of(scene)
    _give_back_meshes(scene, keep=set(names))
    res = analyse(names, scene.surfcore_contact_sphere, scene.surfcore_contact_radius, scene.surfcore_contact_angle,
                  mm_per_unit(scene))
    tot = fit = sharp = 0
    STATE["sig"] = {n: _signature(bpy.data.objects.get(n)) for n in names}
    for n, (disp, cls) in res.items():
        _paint(bpy.data.objects[n], disp, cls)
        tot += len(cls)
        fit += int(np.count_nonzero(cls))
        sharp += int(np.count_nonzero(cls == 2))
    STATE["stats"] = (fit, sharp, tot) if tot else None
    _tag_redraw()
    return res


def _give_back_meshes(scene, keep=()):
    from .devmap import SLOTS_KEY, _give_back
    for n in list(_own_meshes):
        ob = bpy.data.objects.get(n)
        if n in keep:
            continue
        _own_meshes.discard(n)
        if ob is not None and SLOTS_KEY in ob:
            c = ob.data.color_attributes.get(COLOR_ATTR)
            if c is not None:
                ob.data.color_attributes.remove(c)
            _give_back(ob)


def remove(scene):
    from . import DISPLAY_KEY, cadio
    _give_back_meshes(scene)
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in scene.objects:
        if ob.get(DISPLAY_KEY) and ob.type == 'MESH' and cadio.shows(ob, MAT_NAME):
            cadio.show_material(ob, cadio.display_material_for(ob, zebra))
    STATE["stats"] = None
    _tag_redraw()


def refresh_object(ob):
    """A display was rebuilt: analyse again (all of the set: the sphere meets the others too)."""
    if measures(ob):
        changed([ob.name])


def changed(names):
    """Objects changed (depsgraph): analyse again after a short pause when one of the set is among them."""
    scene = bpy.context.scene
    if not getattr(scene, "surfcore_contact", False):
        return
    hit = set(names) & set(names_of(scene))
    if hit and not STATE.get("busy"):
        STATE["names"] |= hit
        if not STATE["timer"]:
            STATE["timer"] = True
            bpy.app.timers.register(_again, first_interval=0.15)


def _signature(ob):
    """Tells whether an object of the set has moved or changed its shape (colouring it changes its mesh as well)."""
    from . import display_child
    from .devmap import plain_mesh
    if ob is None:
        return None
    m = ob if plain_mesh(ob) else display_child(ob)
    if m is None or m.type != 'MESH':
        return None
    co = np.empty(3 * len(m.data.vertices), dtype=np.float32)
    m.data.vertices.foreach_get("co", co)
    return hash(co.tobytes() + np.array(m.matrix_world, dtype=np.float32).tobytes())


def _again():
    STATE["timer"] = False
    names, STATE["names"] = STATE["names"], set()
    scene = bpy.context.scene
    if getattr(scene, "surfcore_contact", False) and any(
            STATE["sig"].get(n, 0) != _signature(bpy.data.objects.get(n)) for n in names):
        STATE["busy"] = True
        try:
            apply(scene)
        except Exception as e:
            print(f"surfcore: contact analysis: {e!r}")
        finally:
            STATE["busy"] = False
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
            STATE["views"] = scene[VIEW_KEY]
    else:
        saved = json.loads(scene.get(VIEW_KEY) or STATE["views"] or "{}")
        STATE["views"] = None
        for area, sp in _views():
            old = saved.get(str(area.as_pointer()))
            if old is not None:
                try:
                    sp.shading.color_type, sp.shading.light = old
                except TypeError:
                    pass
        if VIEW_KEY in scene:
            del scene[VIEW_KEY]


@bpy.app.handlers.persistent
def _on_undo(*_args):
    scene = bpy.context.scene
    if STATE["views"] and not getattr(scene, "surfcore_contact", False):
        _set_views(scene, False)


@bpy.app.handlers.persistent
def _on_load(*_args):
    STATE.update(timer=False, names=set(), stats=None, views=None, sig={})
    _own_meshes.clear()


def _tag_redraw():
    for area, _sp in _views():
        area.tag_redraw()


def on_toggle(self, context):
    scene = context.scene
    if scene.surfcore_contact:
        from . import shades_off
        shades_off(scene, "surfcore_contact")
        _set_views(scene, True)
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def on_settings(self, context):
    if getattr(context.scene, "surfcore_contact", False):
        apply(context.scene)


# --------------------------------------------------------------------------- the operator

class SURFCORE_OT_contact_analysis(bpy.types.Operator):
    """Contact Analysis: where a head (a sphere) can touch the surfaces (green) or cannot fit (blue-gray), and
    where it would touch a sharp place (red)"""
    bl_idname = "surfcore.contact_analysis"
    bl_label = "Contact Analysis"
    bl_options = {'REGISTER', 'UNDO'}
    sphere: FloatProperty(name="Sphere radius", default=0.1, min=0.0, unit='LENGTH', precision=3,
                          description="Size of the \"head\" used to check for sharp areas: green where a sphere of this "
                                      "radius can touch the surface without intersecting any other part (Alias default "
                                      "100 mm)")
    radius: FloatProperty(name="Radius", default=0.001, min=0.0, unit='LENGTH', precision=4,
                          description="Any part of a surface with radius of curvature equal to or smaller than this is "
                                      "highlighted in red (Alias default 1 mm)")
    angle: FloatProperty(name="Triangulation Angle Tolerance", default=ANGLE_DEG, min=0.0, max=180.0, precision=2,
                         description="Boundary vertices of two disjoint surfaces lying close to one another whose "
                                     "normals differ by more than this angle (degrees) are shaded red, a sharp edge "
                                     "(Alias default 0.0035 radians, 0.2 degrees)")

    def draw(self, context):
        L = self.layout
        L.prop(self, "sphere")
        L.prop(self, "radius")
        L.prop(self, "angle")

    def execute(self, context):
        from . import is_surface
        from .devmap import plain_mesh
        from .prompts import _picked_inputs
        from .units import mm_per_unit
        scene = context.scene
        names = sorted({o.name for o in _picked_inputs(context) if is_surface(o) or plain_mesh(o)})
        if not names:
            self.report({'INFO'}, "Contact Analysis: pick the surfaces or meshes to examine")
            return {'CANCELLED'}
        STATE["busy"] = True
        try:
            scene.surfcore_contact_set = json.dumps(names)
            scene.surfcore_contact_sphere = self.sphere
            scene.surfcore_contact_radius = self.radius
            scene.surfcore_contact_angle = self.angle
            if scene.surfcore_contact:
                apply(scene)
            else:
                scene.surfcore_contact = True
        finally:
            STATE["busy"] = False
        st = STATE["stats"]
        if st is None:
            self.report({'INFO'}, "Contact Analysis: nothing to examine")
            return {'FINISHED'}
        mm = mm_per_unit(scene)
        self.report({'INFO'}, f"Contact Analysis: {len(names)} object(s), sphere {self.sphere * mm:.4g} mm: "
                              f"fits at {100.0 * st[0] / st[2]:.1f} % of the points, sharp at {st[1]}")
        return {'FINISHED'}


def draw_control(layout, context):
    """The analysis' controls while it is shown (they change the result at once)."""
    scene = context.scene
    if not getattr(scene, "surfcore_contact", False):
        return
    box = layout.box()
    head = box.row()
    head.label(text="Contact Analysis", icon='SPHERE')
    head.prop(scene, "surfcore_contact", text="", icon='X', emboss=False, toggle=True)
    col = box.column(align=True)
    col.prop(scene, "surfcore_contact_sphere")
    col.prop(scene, "surfcore_contact_radius")
    col.prop(scene, "surfcore_contact_angle")
    st = STATE["stats"]
    box.label(text=f"{len(names_of(scene))} object(s)" + (f": fits at {100.0 * st[0] / st[2]:.1f} %, sharp at {st[1]} "
                                                           "point(s)" if st else ""))


def register():
    from .prompts import prepare
    from .units import real_length_property
    bpy.utils.register_class(prepare(SURFCORE_OT_contact_analysis))
    S = bpy.types.Scene
    S.surfcore_contact = BoolProperty(name="Contact Analysis", default=False, update=on_toggle,
                                      description="Show the contact analysis (a diagnostic shade)")
    S.surfcore_contact_set = StringProperty(default="[]")
    S.surfcore_contact_sphere = real_length_property(
        "surfcore_contact_sphere_m", 0.1, name="Sphere radius", min=0.0, precision=3, update=on_settings,
        description="Size of the \"head\": green where it can touch without intersecting any other part (Alias default 100 mm)")
    S.surfcore_contact_radius = real_length_property(
        "surfcore_contact_radius_m", 0.001, name="Radius", min=0.0, precision=4, update=on_settings,
        description="Radius of curvature at or below which a surface is red (Alias default 1 mm)")
    S.surfcore_contact_angle = FloatProperty(
        name="Triangulation Angle Tolerance", default=ANGLE_DEG, min=0.0, max=180.0, precision=2, update=on_settings,
        description="Boundary vertices of disjoint surfaces close to one another are red where their normals differ by "
                    "more than this (degrees; Alias default 0.0035 radians, 0.2 degrees)")
    for hl in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        hl.append(_on_undo)
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    for hl in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if _on_undo in hl:
            hl.remove(_on_undo)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    for p in ("surfcore_contact", "surfcore_contact_set", "surfcore_contact_sphere", "surfcore_contact_radius",
              "surfcore_contact_angle"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
    bpy.utils.unregister_class(SURFCORE_OT_contact_analysis)
