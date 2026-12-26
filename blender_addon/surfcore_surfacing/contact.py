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
the radius of the other) and blends the colours between them. Here every display point is measured: the sphere touches at each display
point on the side of the visual normal; it fits when no surface or mesh comes nearer to its centre than its radius (surfaces: the exact
closest point on the trimmed face; meshes: the nearest triangle, with their modifiers); an overlap of up to 0.01 mm still counts as fitting.
The radius of curvature is the smaller principal radius, on a mesh measured from its triangles as Alias does (meshcore.curvature). Boundary vertices count as close to
another surface within 0.01 mm (Alias' construction position tolerance); angles below 0.01 deg are taken as 0 (numerical noise at a tangent
seam). The colours' exact shades are not recorded (green, a blue-gray, red).

Every coloured mesh carries what its colours were made from (key "sc_contact": settings, shapes and places of the whole set) and its
own numbers: after an undo, a reload or a change they are compared, and the set is analysed again only when they differ.
"""
import hashlib
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, StringProperty

from . import shadeviews
from .nametable import object_named, objects_by_name

COLOR_ATTR = "sc_contact"
MADE_KEY = "sc_contact"           # on a coloured mesh: "<what the colours were made from> <fit> <sharp> <points>"
MAT_NAME = "Surfcore Contact"
VIEW_KEY = "sc_contact_view"
FIT = (0, 255, 0)                 # the sphere fits (green)
NO_FIT = (112, 128, 160)          # it cannot (blue-gray)
SHARP = (255, 0, 0)               # sharp where it fits (red)
CLOSE_MM = 0.01                   # boundary vertices this close to another surface are examined for a sharp edge (Alias: between 0.008 and 0.012)
OVERLAP_MM = 0.01                 # the sphere may go this deep into another part (a tangent joint bent inwards by up to 0.8 degrees)
ANGLE_DEG = 0.2005                # Alias' 0.0035 radians
NOISE_DEG = 0.01
STATE = {"timer": False, "stats": None, "views": None, "bare": {}}      # bare: objects of the set without anything to colour
# modifiers after which the first points are still the mesh's own ones, in their order
OWN_FIRST = {'SUBSURF', 'MULTIRES', 'ARMATURE', 'CAST', 'CURVE', 'DISPLACE', 'HOOK', 'LAPLACIANDEFORM', 'LATTICE', 'MESH_DEFORM', 'SHRINKWRAP',
             'SIMPLE_DEFORM', 'SMOOTH', 'CORRECTIVE_SMOOTH', 'LAPLACIANSMOOTH', 'SURFACE_DEFORM', 'WARP', 'WAVE', 'WEIGHTED_NORMAL'}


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
    ei = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("edge_index", ei)
    n = np.bincount(ei, minlength=len(me.edges))
    ev = np.empty(2 * len(me.edges), dtype=np.int32)
    me.edges.foreach_get("vertices", ev)
    out = np.zeros(len(me.vertices), dtype=bool)
    out[ev.reshape(-1, 2)[n == 1].ravel()] = True
    return out


def _turned(M, N):
    """Unit normals N of an object in world space (also of one that is mirrored or flat because of its scale)."""
    a, b, c = M[:3, 0], M[:3, 1], M[:3, 2]
    N = N @ np.array([np.cross(b, c), np.cross(c, a), np.cross(a, b)]) * (-1.0 if a @ np.cross(b, c) < 0.0 else 1.0)
    return N / np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]


def _normals(me):
    N = np.empty(3 * len(me.vertices), dtype=np.float32)
    me.vertices.foreach_get("normal", N)
    return N.reshape(-1, 3).astype(float)


def _shown_mesh(ob):
    """A mesh as it is shown, with its modifiers: (world points, unit normals, triangles wound to the side it shows)."""
    from . import meshcore as mc
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    try:
        P, N, T = mc.positions(me), _normals(me), mc.triangles(me)[0]
    finally:
        ev.to_mesh_clear()
    if mc.mirrored(ob):
        T = T[:, [0, 2, 1]]
    return mc.world(ob, P), _turned(np.array(ob.matrix_world), N), T


def _own_points(ob, P):
    """Which of the points P of a mesh as shown stand for the mesh's own points, which carry the colours (with modifiers that make other
    points the nearest ones); None when it shows none."""
    from mathutils.kdtree import KDTree
    from . import meshcore as mc
    n = len(ob.data.vertices)
    mods = {m.type for m in ob.modifiers if m.show_viewport}
    if len(P) == n or (len(P) > n and mods <= OWN_FIRST):
        return np.arange(n)
    if not len(P):
        return None
    own = mc.world(ob, mc.positions(ob.data))
    tree = KDTree(len(P))
    for i, p in enumerate(P.tolist()):
        tree.insert(p, i)
    tree.balance()
    return np.array([tree.find(p)[1] for p in own.tolist()], dtype=np.int64)


def samples(ob, made=None):
    """(display or mesh, world points (n, 3), unit normals on the visual side (n, 3), surface (world, visual) or None,
    (u, v) (n, 2) or None, boundary mask (n,)); None when it has nothing to show. made: a mesh's _shown_mesh."""
    from . import is_surface
    from .curveval import _samples
    from .devmap import _canvas, plain_mesh
    if ob is None or not (is_surface(ob) or plain_mesh(ob)):
        return None
    disp = _canvas(ob)
    if disp is None or disp.type != 'MESH' or not len(disp.data.vertices):
        return None
    me = disp.data
    if disp is ob:
        from . import meshcore as mc
        P, N = (made or _shown_mesh(ob))[:2]
        at = _own_points(ob, P)
        P, N = (P[at], N[at]) if at is not None else (mc.world(ob, mc.positions(me)), _turned(np.array(ob.matrix_world), _normals(me)))
        return disp, P, N, None, None, _boundary(me)
    M = np.array(disp.matrix_world)
    co = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", co)
    P = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    N = _turned(M, _normals(me))
    S = uv = None
    got = _samples(ob)
    if got is not None and len(got[2]) == len(P):
        _d, S, uv = got
        pts, nrm = _sc().surface_eval(S, list(map(tuple, uv.tolist())))
        P = np.array(pts, dtype=float)
        n2 = np.array(nrm, dtype=float)
        ok = np.linalg.norm(n2, axis=1) > 1e-12                   # (a pole: the display's normal)
        N[ok] = n2[ok]
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
    return disp, P, N, S, uv, _boundary(me)


def _triangle_distances(P, A, B, C):
    """Distance of each point P[i] to the triangle A[i], B[i], C[i]."""
    n = np.cross(B - A, C - A)
    nn = np.einsum("ij,ij->i", n, n)
    inside = nn > 0.0
    best = np.full(len(P), np.inf)
    for a, b in ((A, B), (B, C), (C, A)):
        e, r = b - a, P - a
        inside &= np.einsum("ij,ij->i", np.cross(n, e), r) >= 0.0
        t = np.clip(np.einsum("ij,ij->i", r, e) / np.maximum(np.einsum("ij,ij->i", e, e), 1e-300), 0.0, 1.0)
        best = np.minimum(best, np.linalg.norm(r - t[:, None] * e, axis=1))
    flat = np.abs(np.einsum("ij,ij->i", n, P - A)) / np.sqrt(np.maximum(nn, 1e-300))
    return np.where(inside, flat, best)


class _Part:
    """One object as an obstacle: its box, whether it comes nearer to points than a distance, its nearest points."""

    def _near(self, P, d):
        """Which points could have something of it within d (by its box)."""
        off = np.maximum(0.0, np.maximum(self.lo - P, P - self.hi))
        return np.einsum("ij,ij->i", off, off) <= (d * (1.0 + 1e-9)) ** 2 + 1e-300

    def blocks(self, C, lim):
        """Which of the points C have a point of it nearer than lim."""
        out = np.zeros(len(C), dtype=bool)
        i = np.flatnonzero(self._near(C, lim))
        if len(i):
            out[i] = self._nearer(C[i], lim)
        return out

    def closest(self, P, d):
        """(distance, unit normal on the visual side) of its nearest point to each of P; further away than d: inf."""
        far, N = np.full(len(P), np.inf), np.zeros((len(P), 3))
        i = np.flatnonzero(self._near(P, d))
        if len(i):
            far[i], N[i] = self._closest(P[i])
        return far, N


class _Face(_Part):
    """A surface with its trims (exact)."""

    def __init__(self, ob):
        from .diagnose import face_of
        from .visual import opposite
        self.S, self.loops = face_of(ob)
        self.turned = opposite(ob)
        cv = np.array(self.S[6], dtype=float)
        self.lo, self.hi = cv.min(axis=0), cv.max(axis=0)         # a surface lies within the box of its CVs
        if self.S[7] is not None and min(self.S[7]) <= 0.0:       # (not with such weights)
            self.lo, self.hi = self.lo - np.inf, self.hi + np.inf

    def _rows(self, P):
        return _sc().face_closest_many(self.S, self.loops, list(map(tuple, P.tolist())))

    def _nearer(self, C, lim):
        return np.array([r[3] for r in self._rows(C)], dtype=float) < lim

    def _closest(self, P):
        rows = self._rows(P)
        N = np.array([r[4] for r in rows], dtype=float).reshape(-1, 3)
        return np.array([r[3] for r in rows], dtype=float), -N if self.turned else N


class _Triangles(_Part):
    """A mesh: the tree (single precision) finds the triangle, the distance to it is worked out in double precision."""

    def __init__(self, P, T):
        from mathutils.bvhtree import BVHTree
        self.P, self.T = P, T
        used = P[np.unique(T)]
        self.lo, self.hi = used.min(axis=0), used.max(axis=0)
        self.noise = 1e-6 * float(max(np.abs(self.lo).max(), np.abs(self.hi).max()))
        self.tree = BVHTree.FromPolygons(P.tolist(), T.tolist(), all_triangles=True)

    def _nearer(self, C, lim):
        out = np.zeros(len(C), dtype=bool)
        find, d = self.tree.find_nearest, lim * (1.0 + 1e-5) + self.noise
        at = np.array([-1 if h is None else h for h in (find(p, d)[2] for p in C.tolist())], dtype=np.int64)
        i = np.flatnonzero(at >= 0)
        if len(i):
            out[i] = _triangle_distances(C[i], *(self.P[self.T[at[i], j]] for j in range(3))) < lim
        return out

    def _closest(self, P):
        d, N = np.full(len(P), np.inf), np.zeros((len(P), 3))
        for i, p in enumerate(P.tolist()):
            loc, nrm, _idx, dd = self.tree.find_nearest(p)
            if loc is not None:
                d[i], N[i] = dd, tuple(nrm)
        return d, N


def _parts(names):
    """{name: (its _Part, its _shown_mesh or None)} of the surfaces and meshes of the set."""
    from . import is_surface
    from .devmap import plain_mesh
    out = {}
    for n in names:
        ob = bpy.data.objects.get(n)
        if ob is None:
            continue
        if is_surface(ob):
            out[n] = (_Face(ob), None)
        elif plain_mesh(ob):
            made = _shown_mesh(ob)
            if len(made[2]):
                out[n] = (_Triangles(made[0], made[2]), made)
    return out


def analyse(names, sphere, radius, angle, mm=1.0):
    """{name: (canvas, classes)}: per point 0 the sphere cannot fit, 1 it fits, 2 it fits and the place is sharp.
    sphere / radius in scene units, angle in degrees, mm: millimetres per scene unit."""
    parts = _parts(names)
    out = {}
    close = CLOSE_MM / mm
    room = sphere - max(min(OVERLAP_MM / mm, 1e-3 * sphere), 1e-6 * sphere) - 1e-12     # (it touches its own point at its radius)
    lim = max(float(angle), NOISE_DEG)
    order = list(parts)
    lo, hi = (np.array([getattr(parts[n][0], a) for n in order]).reshape(-1, 3) for a in ("lo", "hi"))

    def within(Q, d):
        """The objects whose box comes within d of the box of the points Q."""
        d = d * (1.0 + 1e-9)
        return [order[i] for i in np.flatnonzero(np.all((lo <= Q.max(axis=0) + d) & (hi >= Q.min(axis=0) - d), axis=1))]
    for n, (own, made) in parts.items():
        got = samples(bpy.data.objects.get(n), made)
        if got is None:
            continue
        disp, P, N, S, uv, edge = got
        C = P + sphere * N
        fit = np.ones(len(P), dtype=bool)
        if room > 0.0:
            for part in [own] + [parts[m][0] for m in within(C, room) if m != n]:
                i = np.flatnonzero(fit)
                fit[i[part.blocks(C[i], room)]] = False
        sharp = np.zeros(len(P), dtype=bool)
        if S is not None and radius > 0.0:
            k = np.frombuffer(_sc().surface_curvatures([(S, np.ascontiguousarray(uv, dtype=np.float64).tobytes())],
                                                       "PMAX")[0], dtype=np.float64)
            sharp |= np.abs(k) * radius >= 1.0 - 1e-9
        elif made is not None and radius > 0.0:
            from . import meshcore as mc
            k = mc.curvature(made[0], made[2])[_own_points(bpy.data.objects[n], made[0])]
            sharp |= k * radius >= 1.0 - 1e-9
        idx = np.nonzero(edge & fit)[0]
        for m in within(P[idx], close) if len(idx) else ():
            if m == n:
                continue
            d, Nb = parts[m][0].closest(P[idx], close)
            cos = np.clip(np.einsum("ij,ij->i", N[idx], Nb), -1.0, 1.0)
            sharp[idx[(d <= close) & (np.degrees(np.arccos(cos)) > lim)]] = True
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


def _paint(ob, disp, cls, made):
    from .cadio import show_material
    from .devmap import _own_slots
    me = disp.data
    if disp is ob:
        _own_slots(ob, _material())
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
    if disp is not ob:
        show_material(disp, _material())
    me[MADE_KEY] = f"{made} {int(np.count_nonzero(cls))} {int(np.count_nonzero(cls == 2))} {len(cls)}"
    me.update()


def _shape(ob):
    """What of an object of the set the analysis depends on, as bytes (its place, its shape, the side that counts)."""
    from . import display_child
    from .devmap import plain_mesh
    from .visual import opposite
    h = hashlib.blake2b(np.array(ob.matrix_world, dtype=np.float32).tobytes(), digest_size=16)
    if plain_mesh(ob):
        ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())       # (colouring it changes the mesh as well)
        me = ev.to_mesh()
        try:
            co, lv = np.empty(3 * len(me.vertices), dtype=np.float32), np.empty(len(me.loops), dtype=np.int32)
            me.vertices.foreach_get("co", co)
            me.loops.foreach_get("vertex_index", lv)
        finally:
            ev.to_mesh_clear()
        h.update(lv)
    else:
        disp = display_child(ob)
        if disp is None or disp.type != 'MESH':
            return h.digest()
        co = np.empty(3 * len(disp.data.vertices), dtype=np.float32)
        disp.data.vertices.foreach_get("co", co)
        h.update(b"1" if opposite(ob) else b"0")
    h.update(co)
    return h.digest()


@objects_by_name(changes=True)
def _made_from(scene, names):
    """What the colours of the set are made from."""
    h = hashlib.blake2b(repr([getattr(scene, "surfcore_contact_" + p) for p in ("sphere", "radius", "angle")]
                             + [scene.unit_settings.scale_length]).encode(), digest_size=12)
    for n in sorted(names):
        ob = object_named(n)
        if ob is not None:
            h.update(_shape(ob))
    return h.hexdigest()


def _coloured(ob):
    """The mesh object that shows the colours of an object of the set, or None (nothing to colour, or in Edit Mode)."""
    from . import display_child, is_surface
    from .devmap import plain_mesh
    disp = ob if ob is None or plain_mesh(ob) else display_child(ob) if is_surface(ob) else None
    if disp is None or disp.type != 'MESH' or disp.data.is_editmode or not len(disp.data.vertices):
        return None
    return disp


@objects_by_name(changes=True)
def _up_to_date(scene, names):
    """Do all of the set show the colours that belong to how things are now?"""
    from .cadio import shows
    made = _made_from(scene, names)
    for n in names:
        disp = _coloured(object_named(n))
        if disp is None or STATE["bare"].get(n) == made:
            continue
        c = disp.data.color_attributes.get(COLOR_ATTR)
        if (c is None or len(c.data) != len(disp.data.vertices) or not shows(disp, MAT_NAME)
                or str(disp.data.get(MADE_KEY, "")).split(" ")[0] != made):
            return False
    return True


def _count(names):
    """The statistics for the box, from what the coloured meshes say."""
    got = []
    for n in names:
        disp = _coloured(bpy.data.objects.get(n))
        if disp is not None and MADE_KEY in disp.data:
            got.append([int(x) for x in str(disp.data[MADE_KEY]).split(" ")[1:]])
    STATE["stats"] = tuple(map(sum, zip(*got))) if got else None


def apply(scene):
    """Analyse and colour the objects of the set; statistics (points: fit, sharp, total) for the box."""
    from .units import mm_per_unit
    names = names_of(scene)
    res = analyse(names, scene.surfcore_contact_sphere, scene.surfcore_contact_radius, scene.surfcore_contact_angle,
                  mm_per_unit(scene))
    made = _made_from(scene, names)
    STATE["bare"] = {n: made for n in names if n not in res}
    for n, (disp, cls) in res.items():
        if not disp.data.is_editmode:                     # (a mesh in Edit Mode, also a linked copy's, gets its colours when it leaves it)
            _paint(bpy.data.objects[n], disp, cls, made)
    _count(names)
    _tag_redraw()
    return res


def _drop(scene, keep=()):
    """What shows the analysis without belonging to `keep` gets its own look back."""
    from . import DISPLAY_KEY, cadio
    from .devmap import SLOTS_KEY, _give_back
    zebra = getattr(scene, "surfcore_zebra", False)
    for ob in scene.objects:
        if ob.type != 'MESH':
            continue
        if ob.get(DISPLAY_KEY):
            if (ob.parent is None or ob.parent.name not in keep) and cadio.shows(ob, MAT_NAME):
                cadio.show_material(ob, cadio.display_material_for(ob, zebra))
        elif SLOTS_KEY in ob and ob.name not in keep:
            c = ob.data.color_attributes.get(COLOR_ATTR)
            if c is not None:
                ob.data.color_attributes.remove(c)
            if MADE_KEY in ob.data:
                del ob.data[MADE_KEY]
            _give_back(ob)


def remove(scene):
    _drop(scene)
    STATE["stats"] = None
    _tag_redraw()


def refresh_object(ob):
    """A display was rebuilt: analyse again (all of the set: the sphere meets the others too)."""
    if measures(ob):
        changed([ob.name])


def changed(names):
    """Objects changed (depsgraph): analyse again after a short pause when one of the set is among them or is gone."""
    scene = bpy.context.scene
    if not getattr(scene, "surfcore_contact", False) or STATE.get("busy"):
        return
    mine = names_of(scene)
    if not set(names).isdisjoint(mine) or any(n not in bpy.data.objects for n in mine):
        _look_again()


def _look_again():
    if not STATE["timer"]:
        STATE["timer"] = True
        bpy.app.timers.register(_again, first_interval=0.15)


def _again():
    STATE["timer"] = False
    scene = bpy.context.scene
    if getattr(scene, "surfcore_contact", False):
        STATE["busy"] = True
        try:
            names = [n for n in names_of(scene) if n in bpy.data.objects]
            if names != names_of(scene):                  # deleted ones leave the set
                scene.surfcore_contact_set = json.dumps(names)
            if _up_to_date(scene, names):
                _count(names)
                _tag_redraw()
            else:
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


SHADED = ('VERTEX', 'FLAT')


def _set_views(scene, on):
    others = [s for s in bpy.data.scenes if s != scene and getattr(s, "surfcore_contact", False)]
    if on:
        saved = {}
        for s in others:                                  # (views another scene's analysis has changed: as they were before)
            saved.update(json.loads(s.get(VIEW_KEY) or "{}"))
        for area, sp in _views():
            sh = sp.shading
            key = shadeviews.key(area)
            if key not in saved or (sh.color_type, sh.light) != SHADED:
                saved[key] = (sh.color_type, sh.light)
            if sh.type == 'SOLID':
                sh.color_type, sh.light = SHADED
        if VIEW_KEY not in scene:
            scene[VIEW_KEY] = json.dumps(saved)
        STATE["views"] = scene[VIEW_KEY]
    else:
        saved = json.loads(scene.get(VIEW_KEY) or STATE["views"] or "{}")
        STATE["views"] = None
        busy = {a.as_pointer() for w in bpy.context.window_manager.windows if w.scene in others for a in w.screen.areas}
        free = [(area, sp) for area, sp in _views() if area.as_pointer() not in busy]
        for sp, old in shadeviews.own(saved, free, shadeviews.flat_vertex):
            if old is not None:
                try:
                    sp.shading.color_type, sp.shading.light = old
                except TypeError:
                    pass
        if VIEW_KEY in scene:
            del scene[VIEW_KEY]


@bpy.app.handlers.persistent
def _on_undo(*_args):
    """An undo or redo takes the analysis away or brings it back, with colours from before a pause: the views, the colours."""
    scene = bpy.context.scene
    if getattr(scene, "surfcore_contact", False):
        if not STATE["views"]:
            _set_views(scene, True)
        _look_again()
    elif STATE["views"]:
        _set_views(scene, False)


@bpy.app.handlers.persistent
def _on_load(*_args):
    STATE.update(timer=False, stats=None, views=None, bare={})
    scene = bpy.context.scene
    if getattr(scene, "surfcore_contact", False):
        _set_views(scene, True)
        _count(names_of(scene))


def _tag_redraw():
    for area, _sp in _views():
        area.tag_redraw()


def on_toggle(self, context):
    scene = self                                          # (not always the one that is shown)
    if scene.surfcore_contact:
        from . import shades_off
        shades_off(scene, "surfcore_contact")
        _set_views(scene, True)
        _drop(scene, names_of(scene))
        apply(scene)
    else:
        remove(scene)
        _set_views(scene, False)


def on_settings(self, context):
    if getattr(self, "surfcore_contact", False) and not STATE.get("quiet"):
        apply(self)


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
        from .menutools import INSTANCE_KEY
        from .prompts import _picked_inputs
        from .units import mm_per_unit
        scene = context.scene
        obs = {o.name: o for o in _picked_inputs(context) if is_surface(o) or plain_mesh(o)}
        names = sorted(n for n, o in obs.items() if INSTANCE_KEY not in o)
        if not names:
            self.report({'INFO'}, "Contact Analysis: pick the surfaces or meshes to examine" + (" (instances: Expand Instances first)" if obs else ""))
            return {'CANCELLED'}
        notes = []
        if len(names) < len(obs):
            notes.append(f"{len(obs) - len(names)} instance(s) left out: Expand Instances first")
        data = [obs[n].data for n in names if plain_mesh(obs[n])]
        if len(set(data)) < len(data):
            notes.append("objects that share one mesh show the colours of one of them")
        STATE["busy"] = True
        try:
            was, STATE["quiet"] = scene.surfcore_contact, True         # (one analysis, not one per setting)
            scene.surfcore_contact_set = json.dumps(names)
            scene.surfcore_contact_sphere = self.sphere
            scene.surfcore_contact_radius = self.radius
            scene.surfcore_contact_angle = self.angle
            STATE["quiet"] = False
            if was:
                _drop(scene, names)
                apply(scene)
            else:
                scene.surfcore_contact = True
        finally:
            STATE["busy"] = STATE["quiet"] = False
        st = STATE["stats"]
        if st is None:
            self.report({'INFO'}, "Contact Analysis: nothing to examine")
            return {'FINISHED'}
        mm = mm_per_unit(scene)
        self.report({'WARNING' if notes else 'INFO'}, "; ".join(
            [f"Contact Analysis: {len(names)} object(s), sphere {self.sphere * mm:.4g} mm: "
             f"fits at {100.0 * st[0] / st[2]:.1f} % of the points, sharp at {st[1]}"] + notes))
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
