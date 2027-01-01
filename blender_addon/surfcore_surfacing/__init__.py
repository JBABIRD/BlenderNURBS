# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore Surfacing: Class-A style NURBS surfacing for Blender.

Data model
----------
A surface is a *cage* object: a mesh whose vertices are the control points
(row-major, index i * count_v + j) and whose edges draw the control net.
The cage stores the rest of the NURBS definition in ``obj["sc_surface"]``.
A child mesh object (``obj["sc_display"]``) shows the evaluated surface and is
rebuilt from the cage whenever the cage changes, in Object or Edit Mode.

Align history
-------------
Align can stay *live*: the slave cage keeps ``obj["sc_align"]`` (master name,
edges, continuity). Whenever master or slave changes, the slave's joint rows
are solved again, so continuity holds while you keep modelling.

The exact maths runs in the Rust core (``surfcore_py``); this file is UI only.
"""

import contextlib
import hashlib
import json
import sys
import re

import bmesh
import bpy
import numpy as np
import gpu
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from . import corner
from . import curves, degree_ui, importing, mmenus, picking, surftools
from . import cadio
from . import curveval
from . import boxmode, clayshade, occlusion, floatopts, icons, isoangle, isophotes, layers, layersymm, lighttunnel, symmdisp
from . import isocurves, orientation, subdivpick, surfeval
from . import usertexture
from . import bside
from . import delpicked
from . import history
from . import arrays
from . import visualclip
from . import dynsection
from . import devtable, xsections
from . import shaderlib
from . import checkmodel
from . import surfacecheck
from . import devmap
from . import contact
from . import shadeviews
from . import borders
from . import isoparms
from . import groups
from . import switches, system, variants
from . import menutools
from . import orient, visual
from . import dynmeasure
from . import construct
from . import rigs
from . import mmalias
from . import mmedit
from . import extendfree
from . import navigate
from . import nonprop
from . import zebra as zebra_shade
from . import accelsurf, angdev, autoalign, ballcorner, bendman, blendedit, cornerblend, cos, curvealign, curveedit, diagnose, edges, editpoints, evaluate, fflange, fourpoint, handles, keypoints, measure, meshfit, meshtools, palette, panelgap, place, profileblend, prompts, refmove, repeattool, shellbool, sketch, srfsubdiv, stitchseam, subdalign, subdsettle, subdsurf, filletradius, profileman, varoffman, twistman, latticerig, transformerrig, rigmask, conformrig, surfedit, symfillet, transformcv, trimtool, tuboffset, units
from . import fdesign, featuremod, fillsurface, featman, gextrap, objoffset, trimedge, objeditor, objeditman
from . import unifyobject
from . import designhelper
from . import pendulumtool
from . import lamptool
from . import radartool
from . import editbuild, handchange, softmod, symmodel, wrapcv, conformman, rigrecord, tubeman, draftman
from . import planeman
from . import vecman
from . import keepsafe, renames
from . import selsync
from .coreload import load_native as _load_native
from .tips import tip
from .trimshow import _grid_mesh


sc = _load_native()
curves_mod = curves

SURF_KEY = "sc_surface"
CV_KEY = "sc_cv"          # control points as doubles (mesh vertices are only float32)
BLEND_KEY = "sc_blend"
BLEND_KNOTS_KEY = "sc_blend_knots"   # a blend's knots when not uniform 0 .. 1 (Curve Knot Spacing Chord)
BLEND_MADE_KEY = "sc_blend_made"     # what the blend was last built from (a hash): it is rebuilt when that changes, not after an undo
BLEND_DEG_KEY = "sc_blend_deg"   # a blend's degree when above Blender's NURBS limit (5): the spline is then a polyline
SBLEND_KEY = "sc_sblend"  # live Blend Surface link
CORNER_KEY = "sc_corner"  # live corner fill link
DISPLAY_KEY = "sc_display"
LINK_KEY = "sc_align"
REPORT_KEY = "sc_report"
CONTROLS_KEY = "sc_controls"  # Alias "Controls ON/OFF": are the CVs and hulls of this surface shown (and pickable)?
TESS_STEPS = 32

EDGES = [("AUTO", "Auto", "Use the closest pair of boundaries"),
         ("U0", "U0", "u = min"), ("U1", "U1", "u = max"),
         ("V0", "V0", "v = min"), ("V1", "V1", "v = max")]
LEVELS = [("G0", "G0 position", ""), ("G1", "G1 tangent", ""),
          ("G2", "G2 curvature", ""), ("G3", "G3 curvature rate", "")]


# --------------------------------------------------------------------------- data

def is_surface(ob):
    return ob is not None and ob.type == 'MESH' and SURF_KEY in ob


def surf_def(ob):
    return json.loads(ob[SURF_KEY])


def _mesh_points(ob):
    me = ob.data
    if ob.mode == 'EDIT':
        bm = bmesh.from_edit_mesh(me)
        bm.verts.ensure_lookup_table()
        return np.array([tuple(v.co) for v in bm.verts], dtype=np.float64)
    co = np.zeros(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3).astype(np.float64)


def hull_edges(nu, nv):
    return [(i * nv + j, i * nv + j + 1) for i in range(nu) for j in range(nv - 1)] + \
           [(i * nv + j, (i + 1) * nv + j) for i in range(nu - 1) for j in range(nv)]


def controls_on(ob):
    """Alias: surface CVs/hulls are hidden until Controls ON; curves show them."""
    if curves.is_sc_curve(ob):
        return bool(ob.get(CONTROLS_KEY, True))
    if not is_surface(ob):
        return ob is not None and ob.type == 'CURVE'
    if CONTROLS_KEY not in ob:                     # files from before Controls ON/OFF existed
        return len(ob.data.vertices) > 0
    return bool(ob[CONTROLS_KEY])


def set_controls(ob, show):
    """Show or hide the control points and hulls of a surface.

    Hidden controls are not drawn and cannot be picked: the cage mesh is emptied and the
    control points live only in obj["sc_cv"] (doubles). Showing them rebuilds the hull net.
    Must be called in object mode."""
    if curves.is_sc_curve(ob) and ob.mode != 'EDIT':
        was = controls_on(ob)
        curves.write_curve(ob, curves.curve_tuple(ob), controls=show)
        return was != bool(show)
    if not is_surface(ob) or ob.mode == 'EDIT':
        return False
    P = cage_array(ob)
    me = ob.data
    has = len(me.vertices) > 0
    ob[CV_KEY] = P.reshape(-1).tolist()
    ob[CONTROLS_KEY] = bool(show)
    if bool(show) == has:
        return False
    me.clear_geometry()
    if show:
        d = surf_def(ob)
        me.from_pydata(P.tolist(), hull_edges(d["nu"], d["nv"]), [])
    me.update()
    return True


def cage_array(ob):
    """Control points in the cage's local space, in double precision, as an array (n, 3).

    The doubles in obj["sc_cv"] are the truth. A vertex whose float32 mesh
    position no longer equals the rounded double was moved by the user, so
    the mesh value wins for that vertex only.
    """
    m = _mesh_points(ob)
    stored = ob.get(CV_KEY)
    if m.size == 0 and stored is not None:          # controls off: the doubles are all there is
        return np.array(stored, dtype=np.float64).reshape(-1, 3)
    if stored is not None and len(stored) != m.size and SURF_KEY in ob:
        d = surf_def(ob)                            # another object's mesh came into this one (Join, a linked copy's): not its CVs
        if len(stored) == 3 * d["nu"] * d["nv"] != m.size:
            return np.array(stored, dtype=np.float64).reshape(-1, 3)
    if stored is not None and len(stored) == m.size:
        s = np.array(stored, dtype=np.float64).reshape(-1, 3)
        same = np.all(s.astype(np.float32).astype(np.float64) == m, axis=1)
        m[same] = s[same]
    return m


def cage_points(ob):
    """The control points of `cage_array` as a list of tuples."""
    return [tuple(p) for p in cage_array(ob)]


def _mat(ob):
    return np.array(ob.matrix_world, dtype=np.float64)


def to_world(ob, pts):
    """Local -> world in double precision (mathutils works in float32)."""
    P = np.asarray(pts, dtype=np.float64)
    M = _mat(ob)
    return [tuple(r) for r in P @ M[:3, :3].T + M[:3, 3]]


def to_local(ob, pts):
    P = np.asarray(pts, dtype=np.float64)
    Mi = np.linalg.inv(_mat(ob))
    return [tuple(r) for r in P @ Mi[:3, :3].T + Mi[:3, 3]]


def surface_tuple(ob, world=False):
    d = surf_def(ob)
    pts = cage_points(ob)
    if world:
        pts = to_world(ob, pts)
    return (d["du"], d["dv"], d["ku"], d["kv"], d["nu"], d["nv"], pts, d.get("w"))


def set_cage_points(ob, pts_local):
    """Write control points (doubles + float32 mesh); returns True when anything moved."""
    old = cage_points(ob)
    if len(old) == len(pts_local) and all(
            abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2]) < 1e-14 for a, b in zip(old, pts_local)):
        return False
    flat = [c for p in pts_local for c in p]
    ob[CV_KEY] = flat
    if ob.mode == 'EDIT':
        d = surf_def(ob)
        editbuild.write(ob, [tuple(p) for p in pts_local], d["nu"], d["nv"])
    elif len(ob.data.vertices) == len(pts_local):
        ob.data.vertices.foreach_set("co", flat)
        ob.data.update()
    return True


# cages made by create_cage whose display is not built yet, with their collections ((name, pointer): never
# matches another file's object); every name lookup in bpy.data is a linear search
_no_display_yet = {}
_no_display_ptr = {}        # pointer -> the name its _no_display_yet entry is under (no scan of all entries)


from .nametable import child_with, known_child, object_named, objects_by_name, with_keys


_made_displays = None        # {cage pointer: display} inside displays_made_here(), else None
_display_templates = {}     # material names -> (template mesh, copies made of it), see new_display_mesh
_old_templates, _display_serial = [], [0]


@contextlib.contextmanager
def displays_made_here():
    """Inside (one operator's execute: no undo, no object removed in between) the displays that rebuild_display
    makes are remembered by their cage, so display_child finds them without a name search (bpy.data.objects.get
    is linear: an import of 2614 faces spent 3 s in it)."""
    global _made_displays
    outer = _made_displays
    if outer is None:
        _made_displays = {}
    try:
        yield
    finally:
        if outer is None:
            _made_displays = None
            try:
                bpy.data.batch_remove(_old_templates)       # (one by one each walks all objects: 4 s of a large import)
            except (ReferenceError, TypeError):
                for tpl in _old_templates:
                    try:
                        bpy.data.meshes.remove(tpl)
                    except ReferenceError:
                        pass
            for d in _prepared.values():             # of a surface whose display failed
                try:
                    me = d.data
                    bpy.data.objects.remove(d)
                    bpy.data.meshes.remove(me)
                except ReferenceError:
                    pass
            _display_templates.clear()
            _old_templates.clear()
            _prepared.clear()


_prepared = {}              # cage pointer -> its display object, made beforehand by prepare_objects (an import)


def prepare_objects(items):
    """The objects of many new surfaces (cage, display; not linked) for `items` = [(name, material)], in the order of the
    items. Blender keeps its data-blocks sorted by name and looks for a new one's place from the end: made one surface
    after the other ("face99", then "face100"), an import of 30 000 spent minutes there, so they are made in sorted order.
    Only inside displays_made_here()."""
    import heapq
    low = {i: n.lower() for i, (n, _m) in enumerate(items)}
    order = sorted(low, key=lambda i: (low[i], i))
    cages = {i: bpy.data.meshes.new(items[i][0]) for i in order}
    mats = {i: display_material_at_creation(m) for i, (_n, m) in enumerate(items)}
    shown = {}
    for i in sorted(mats, key=lambda i: (mats[i].name, i)):
        shown[i] = new_display_mesh("", [mats[i]])
    out, heap = [None] * len(items), []
    for i in order + [None]:
        while heap and (i is None or heap[0][0] <= low[i]):     # the displays' names lie between the cages'
            _key, j, name = heapq.heappop(heap)
            _prepared[out[j].as_pointer()] = bpy.data.objects.new(name, shown[j])
        if i is not None:
            ob = out[i] = bpy.data.objects.new(items[i][0], cages[i])
            heapq.heappush(heap, ((ob.name + " surface").lower(), i, ob.name + " surface"))
    return out


def new_display_mesh(name, mats):
    """A new display mesh with these materials. Inside displays_made_here() (an import) it is a copy of a
    template mesh that has them: adding a material to a mesh walks every object of the file, and so does a
    rename (Blender 5.2: 2.4 ms per call at 36 000 objects, an import of 18 000 surfaces spent minutes in it).
    The copy therefore keeps the template's name ("Surfcore display.001" ...); the surface's next rebuild names
    its display mesh after it again."""
    if _made_displays is None or not mats:
        me = bpy.data.meshes.new(name)
        for m in mats:
            me.materials.append(m)
        return me
    key = tuple(m.name for m in mats)
    tpl, copies = _display_templates.get(key, (None, 0))
    if tpl is None or copies >= 500:               # (few copies each: their names ".001" ... then come in sorted order)
        _display_serial[0] += 1
        tpl, copies = bpy.data.meshes.new(f"Surfcore display {_display_serial[0]:05d}"), 0
        _old_templates.append(tpl)
        for m in mats:
            tpl.materials.append(m)
    _display_templates[key] = (tpl, copies + 1)
    return tpl.copy()


def display_material_at_creation(material=None):
    """The material a new display gets: the colour material it will carry (`material`, an import's colour), else the plain
    surface material (a diagnostic shade goes over it, see cadio.show_material)."""
    return material if material is not None else surface_material(False)


def remember_display(ob, disp):
    if _made_displays is not None and disp is not None:
        _made_displays[ob.as_pointer()] = disp


def hide_object(ob, hide=True):
    """Hide or show a surface or curve: its CVs' object and what is drawn of it (hiding the first alone leaves the surface in the view)."""
    for o in (ob, display_child(ob)):
        if o is not None:
            switches.set_hidden(o, hide)


def display_child(ob):
    """The display mesh of a surface or curve. Found by its name ("<surface> surface", "<curve> curve"); Blender's
    ob.children scans every object of the file, which made imports and tools quadratic in the scene size."""
    if _made_displays is not None:
        c = _made_displays.get(ob.as_pointer())
        if c is not None:
            return c
    if (ob.name, ob.as_pointer()) in _no_display_yet or (SURF_KEY not in ob and "sc_curve" not in ob):
        return None                             # only surfaces and curves have one
    c = known_child(ob, DISPLAY_KEY)            # (a cage has one display)
    if c is not None:
        return c
    for suffix in (" surface", " curve") if SURF_KEY in ob else (" curve", " surface"):     # their display names
        c = object_named(ob.name + suffix)
        if c is not None and c.parent == ob and c.get(DISPLAY_KEY):
            return c
    return child_with(ob, DISPLAY_KEY)          # (a renamed cage keeps its display's old name)


def new_cage_collections(ob):
    """The collections create_cage linked a new cage to (once; None for other objects, if one is gone or if the
    cage has been moved since: the caller then asks collections_of)."""
    ptr0 = ob.as_pointer()
    entries = _no_display_yet.pop((ob.name, ptr0), None)
    old = _no_display_ptr.pop(ptr0, None)
    if old is not None and old != ob.name:      # an entry under an old name (renamed cage)
        _no_display_yet.pop((old, ptr0), None)
    if entries is None:
        return None
    out = []
    for name, ptr in entries:
        c = bpy.data.collections.get(name)
        if c is None or c.as_pointer() != ptr:
            c = next((sc.collection for sc in bpy.data.scenes if sc.collection.as_pointer() == ptr), None)
        if c is None:                           # gone
            return None
        # (not checked whether the cage still lies in it: c.objects.get is a search through the whole collection,
        # which made importing quadratic; the display is built right after the cage, in the same step)
        out.append(c)
    return out


@persistent
def _clear_display_cache(_dummy=None):
    """A loaded file can reuse names and addresses: forget the cages of the file before."""
    editbuild.forget()
    with objects_by_name(changes=True):
        _file_loaded()


def _file_loaded():
    switches.forget()
    _no_display_yet.clear()
    _no_display_ptr.clear()
    history.forget_changes()
    selsync.forget()
    borders.invalidate()
    borders.reset_warm()
    old = [ob for ob in bpy.data.objects if BLEND_KEY in ob and BLEND_MADE_KEY not in ob and ob.library is None]
    if old:                                     # blends of files saved before this key: up to date as they are
        bpy.context.view_layer.update()         # (the places of the objects are not known yet)
    for ob in old:
        made = _made_now(ob)
        if made is not None:
            ob[BLEND_MADE_KEY] = made
    used = names_in_use()
    if used:                                    # what is built in the file goes with its sources as they are
        bpy.context.view_layer.update()
        surftools.note_built(used & set(bpy.data.objects.keys()))
        surftools.first_marks(bpy.data.objects)


@persistent
def _after_undo(*_args):
    switches.forget()
    history.forget_changes()
    editbuild.undone()
    surftools.undone()
    selsync.forget()
    borders.invalidate()                    # undo and redo can put meshes back at the same addresses
    xsections.invalidate()
    designhelper.forget()
    try:
        if bpy.context.mode == 'OBJECT':
            selsync.displays_decide(bpy.context.view_layer, False, area=False)
    except (AttributeError, ReferenceError):
        pass


def with_display(ob):
    """[ob] and its display child, if it has one."""
    d = display_child(ob)
    return [ob] if d is None else [ob, d]


def collections_of(ob):
    """The collections ob is linked to, as ob.users_collection (which copies every collection's object list)."""
    n = ob.name
    return ([c for c in bpy.data.collections if c.objects.get(n) == ob] +
            [s.collection for s in bpy.data.scenes if s.collection.objects.get(n) == ob])


def surface_material(zebra):
    if zebra:                                   # Alias' Horizontal/Vertical (zebra.py)
        return zebra_shade.material(bpy.context.scene, rebuild=False)
    name = "Surfcore Surface"
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if zebra:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        mul = nt.nodes.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = 40.0
        sin = nt.nodes.new("ShaderNodeMath"); sin.operation = 'SINE'
        ramp = nt.nodes.new("ShaderNodeValToRGB"); ramp.color_ramp.interpolation = 'CONSTANT'
        ramp.color_ramp.elements[0].color = (0.02, 0.02, 0.02, 1)
        ramp.color_ramp.elements[1].position = 0.5
        ramp.color_ramp.elements[1].color = (0.95, 0.95, 0.95, 1)
        em = nt.nodes.new("ShaderNodeEmission")
        nt.links.new(tc.outputs["Reflection"], sep.inputs[0])
        nt.links.new(sep.outputs["Z"], mul.inputs[0])
        nt.links.new(mul.outputs[0], sin.inputs[0])
        nt.links.new(sin.outputs[0], ramp.inputs[0])
        nt.links.new(ramp.outputs[0], em.inputs[0])
        nt.links.new(em.outputs[0], out.inputs[0])
    else:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (0.55, 0.6, 0.66, 1)
        bsdf.inputs["Roughness"].default_value = 0.25
        nt.links.new(bsdf.outputs[0], out.inputs[0])
    return mat


SPARSE_KEY = "sc_straight"     # on a display mesh without points along the surface's straight directions


def display_scale(surf, full=False):
    """The display's scale in u and v (trimmed_mesh_arrays): less than 1 along a direction in which the surface is
    straight, with the same normal and curvature all along (a plane, a cylinder's rulings). Points there change nothing
    of the picture, but were half the memory of a machined part's displays. full: points everywhere (a shade that
    measures them)."""
    return (1.0, 1.0) if full or not hasattr(sc, "display_scale") else sc.display_scale(surf)


def emptied_mesh(ob, name):
    """The mesh of `ob` without its geometry, attributes and keys (materials stay), to be filled again; a new one with its
    materials when others use it too. Never give an object another mesh in an update (and remove the old one): what is
    made after an undo is not in Blender's undo history, the next undo keeps the object as it is and its mesh is gone
    then (a crash in DepsgraphNodeBuilder::build_materials; v0.430.0 and before)."""
    me = ob.data
    if me.users > 1 or me.library is not None:
        new = bpy.data.meshes.new(name)
        for m in me.materials:
            new.materials.append(m)
        ob.data = new
        return new
    me.clear_geometry()
    for key in list(me.keys()):
        del me[key]
    return me


SIG_KEY = "sc_made_from"       # on a display mesh: what it was made from (see display_signature)


def display_signature(ob, me):
    """A hash of everything the display mesh `me` of `ob` is made from (CVs, knots, weights, trim loops, orientation) and
    of the mesh's points as they are: kept on the mesh by each rebuild, so that an update that changed none of it (a
    moved object; an undo, which marks every object as changed) does not make the display again."""
    points = me.vertices
    co = np.empty(3 * len(points), np.float32)
    points.foreach_get("co", co)
    return hashlib.blake2b(b"".join((cage_array(ob).tobytes(), ob[SURF_KEY].encode(), str(ob.get(importing.TRIM_KEY, "")).encode(),
                                     b"%d %d %d" % (TESS_STEPS, visual.opposite(ob), len(me.polygons)), co.tobytes())),
                           digest_size=12).hexdigest()


def sign_display(ob, me):
    me[SIG_KEY] = display_signature(ob, me)


def refresh_display(ob, rebuild=True, shaded=True):
    """rebuild_display, unless the display is up to date (then only a diagnostic shade on it is coloured again: some
    depend on where the surface lies; `shaded`: False when the caller knows that none is on). Returns whether it was."""
    disp = display_child(ob)
    if disp is not None and disp.type == 'MESH' and disp.name == ob.name + " surface":
        sig = disp.data.get(SIG_KEY)
        if sig and sig == display_signature(ob, disp.data):
            _comb_cache.pop(ob.name, None)
            if shaded:
                curveval.refresh_object(ob)
            return True
    if rebuild:
        rebuild_display(ob)
    return False


def rebuild_display(ob, loops=None, material=None, full=None, made=None):
    """Re-tessellate the display child from the cage (`loops`: its trim loops when the caller has them;
    `material`: the colour material a new display is to carry, see display_material_at_creation; `full`: points along
    straight directions too, see display_scale; by default only for a surface the Deviation Map measures; `made`: the
    trimmed display made ahead with many others, see trimshow.trimmed_mesh_many)."""
    if full is None:
        full = devmap.measures(ob) or contact.measures(ob) or occlusion.KEY in ob
    if importing.TRIM_KEY in ob:
        importing.rebuild_trimmed_display(ob, loops, material, full, made)
        _comb_cache.pop(ob.name, None)
        return
    surf = surface_tuple(ob)
    nu, nv = (TESS_STEPS if c == 1.0 else 1 for c in display_scale(surf, full))
    verts, normals = sc.tessellate(surf, nu, nv)
    disp = display_child(ob)
    if (disp is None or len(disp.data.vertices) != len(verts) or len(disp.data.polygons) != nu * nv    # (a trimmed one)
            or (nu != nv and tuple(disp.data.get(SPARSE_KEY, ())) != (nu, nv))):
        pre = _prepared.pop(ob.as_pointer(), None) if disp is None else None
        me = (pre.data if pre is not None else
              new_display_mesh(ob.name + " surface", [display_material_at_creation(material)]) if disp is None
              else emptied_mesh(disp, ob.name + " surface"))
        _grid_mesh(me, verts, nu, nv)
        if nu * nv < TESS_STEPS ** 2:
            me[SPARSE_KEY] = (nu, nv)
        if disp is None:
            disp = pre or bpy.data.objects.new(ob.name + " surface", me)
            colls = new_cage_collections(ob)
            for coll in (colls if colls is not None else collections_of(ob)):
                coll.objects.link(disp)
            disp.parent = ob
            disp.matrix_parent_inverse = Matrix.Identity(4)
            disp[DISPLAY_KEY] = True
    else:
        disp.data.vertices.foreach_set("co", np.asarray(verts, dtype=np.float32).reshape(-1))
    if disp.name != ob.name + " surface":
        disp.name = ob.name + " surface"
    remember_display(ob, disp)
    visual.put_normals(ob, disp, normals)
    du_, dv_, ku_, kv_ = surf[0], surf[1], surf[2], surf[3]
    u0_, u1_, v0_, v1_ = ku_[du_], ku_[len(ku_) - du_ - 1], kv_[dv_], kv_[len(kv_) - dv_ - 1]
    gu, gv = np.meshgrid(np.linspace(u0_, u1_, nu + 1), np.linspace(v0_, v1_, nv + 1), indexing="ij")
    curveval.store_uv(disp.data, np.stack([gu.reshape(-1), gv.reshape(-1)], 1))
    disp.data.update()
    sign_display(ob, disp.data)
    _comb_cache.pop(ob.name, None)
    curveval.refresh_object(ob)


def edge_row(d, pts, edge):
    nu, nv = d["nu"], d["nv"]
    if edge == "U0":
        return [pts[j] for j in range(nv)]
    if edge == "U1":
        return [pts[(nu - 1) * nv + j] for j in range(nv)]
    if edge == "V0":
        return [pts[i * nv] for i in range(nu)]
    return [pts[i * nv + nv - 1] for i in range(nu)]


def auto_edges(master, slave):
    """Closest pair of boundaries, judged on the boundary control rows (world space)."""
    dm, ds = surf_def(master), surf_def(slave)
    pm, ps = surface_tuple(master, True)[6], surface_tuple(slave, True)[6]
    best = None
    for em in ("U0", "U1", "V0", "V1"):
        a = edge_row(dm, pm, em)
        for es in ("U0", "U1", "V0", "V1"):
            b = edge_row(ds, ps, es)
            ends = [(Vector(a[0]), Vector(a[-1]))]
            pairs = [(Vector(b[0]), Vector(b[-1])), (Vector(b[-1]), Vector(b[0]))]
            score = min((ends[0][0] - p[0]).length + (ends[0][1] - p[1]).length for p in pairs)
            mid_a = sum((Vector(p) for p in a), Vector()) / len(a)
            mid_b = sum((Vector(p) for p in b), Vector()) / len(b)
            score += (mid_a - mid_b).length
            if best is None or score < best[0]:
                best = (score, em, es)
    return best[1], best[2]


def do_align(slave, master, master_edge, slave_edge, level, tangent_scale):
    """Run Align in world space and write the slave cage. Returns (moved, betas, far)."""
    from .surfedit import polynomial_surface
    m = polynomial_surface(surface_tuple(master, world=True))
    s, was = surface_tuple(slave, world=True), surface_tuple(slave)
    new, betas, far = sc.align_surface(m, master_edge, s, slave_edge, level, tangent_scale)
    if tuple(new[:2]) != tuple(s[:2]) or new[4:6] != s[4:6] or list(new[2]) != list(s[2]) or list(new[3]) != list(s[3]):
        # Align made the boundary compatible (degree raised, knots inserted, as Alias): a new structure
        from .degree_ui import write_surface
        write_surface(slave, (*new[:6], to_local(slave, new[6]), new[7]))
        handchange.aligned(slave, was)
        return True, betas, far
    moved = set_cage_points(slave, to_local(slave, new[6]))
    handchange.aligned(slave, was)
    return moved, betas, far


def _write_aligned(slave, old, new):
    """Write an aligned surface (world) into the slave `old` was read from. True when something moved."""
    if tuple(new[:2]) != tuple(old[:2]) or new[4:6] != old[4:6] or list(new[2]) != list(old[2]) or list(new[3]) != list(old[3]):
        from .degree_ui import write_surface
        write_surface(slave, (*new[:6], to_local(slave, new[6]), new[7]))
        return True
    return set_cage_points(slave, to_local(slave, new[6]))


def align_start(slave, link):
    """The slave as it was before the alignment in `link` (world), if its CVs are still those the alignment made;
    else as it is now."""
    cur = surface_tuple(slave, False)
    b, made = link.get("before"), link.get("made")
    if b and made and len(made) == len(cur[6]):
        P = np.array(cur[6])
        if np.abs(P - np.array(made)).max() <= 1e-6 * max(1e-9, float(np.ptp(P, axis=0).max())):
            return (b[0], b[1], b[2], b[3], b[4], b[5], to_world(slave, [tuple(p) for p in b[6]]), b[7])
    link.pop("before", None)
    return surface_tuple(slave, True)


def do_align_alias(slave, master, link):
    """Align with Alias' rule and options (link["rule"] == "ALIAS"; opts "planes" since 2026-12-27: where the slave's edge goes on the master's, older
    links keep the fraction of arc length; "cubic": two curved edges as Alias, "steps": the same
    for slaves with more than four CVs along the edge; links without them keep their shape) and write the slave; `link` gets the slave's CVs
    from before and after, so that the next update starts from the same ones. Returns (betas, far, contact uv, gap)."""
    from .surfedit import polynomial_surface
    curve = link.get("mode") == "CURVE"
    M = polynomial_surface(autoalign.ribbon(master) if curve else surface_tuple(master, True))
    loops, data, edge = [], [], "V0" if curve else link["master_edge"]
    if link.get("mode") == "COS":
        c = object_named(link.get("cos", ""))
        if c is None or "sc_cos" not in c:
            raise ValueError("the curve on surface is gone")
        edge, data = "TRIM", [(float(q[0]), float(q[1])) for q in json.loads(c["sc_cos"])["uv"]]
    elif link.get("mode") == "TRIM":
        loops = master_trim_loops(master)
        if not loops:
            raise ValueError("the master is not trimmed")
        edge, data = "TRIM", loops[min(link.get("loop", 0), len(loops) - 1)]
        if link.get("stretch"):                  # one edge of the loop (Auto Detect, a click)
            from .trimedge import find, is_trim
            e, uv = find(master, link["stretch"])
            edge, data = ("TRIM", [tuple(q) for q in uv]) if is_trim(e) else (e, [])
    S = align_start(slave, link)
    o = dict(link.get("opts") or {})
    o["steps"] = 0.0065 / mm_per_unit(bpy.context.scene) if o.get("steps") else 0.0      # (Alias: a second round over 0.0065 mm)
    if link.get("vector"):                       # Vector: its direction now
        o["vector"] = tuple(link["dir"])
        if link["vector"] == "PICKED":
            from .curveedit import picked_vector_axis
            try:
                o["vector"] = tuple(picked_vector_axis(link.get("picked_vector")))
            except ValueError:
                pass
    new, betas, far, contact, gap = sc.align_alias(M, edge, S, link["slave_edge"], link["level"], link.get("tangent_scale", 1.0),
                                                   data=data, trims=loops, refine_tol=link.get("refine_tol", 0.0), **o)
    link["before"] = [S[0], S[1], list(S[2]), list(S[3]), S[4], S[5], [list(p) for p in to_local(slave, S[6])],
                      None if S[7] is None else list(S[7])]
    was = surface_tuple(slave)
    _write_aligned(slave, surface_tuple(slave, True), new)
    handchange.aligned(slave, was)
    link["made"] = [list(p) for p in surface_tuple(slave, False)[6]]
    return betas, far, contact, gap


def check_alias(slave, master, link, scene):
    """Continuity at the place the slave was aligned to (its edge row stays off it with Lock Position Row)."""
    if link.get("opts", {}).get("lock_position"):
        slave[REPORT_KEY] = text = "Lock Position Row: the edge row stays where it was"
        return "", text
    if link.get("mode") == "CURVE":
        lv, text = autoalign.check_curve(slave, master, link["slave_edge"], scene)
        slave[REPORT_KEY] = text
        return lv, text
    lv, text = check_face(slave, master, link["slave_edge"], scene)
    if lv == "G2" and link["level"] == "G3":      # (the third order is not measured here; it is built in)
        text = slave[REPORT_KEY] = text + "  (G3 not measured)"
    return lv, text


def check(slave, master, master_edge, slave_edge, scene):
    m = surface_tuple(master, world=True)
    s = surface_tuple(slave, world=True)
    lv, gap, ang, crel = sc.surface_continuity(
        m, master_edge, s, slave_edge, 40,
        scene.surfcore_tol_position, scene.surfcore_tol_angle, scene.surfcore_tol_curv / 100.0)
    text = f"{lv}  gap {gap:.1e}  angle {ang:.1e} deg  curvature diff {crel * 100:.3f}%"
    slave[REPORT_KEY] = text
    return lv, text


# ---- Align to a trimmed edge or projected onto a surface (Alias: Edge alignment to a trim edge, Project)

ALIGN_TYPES = [("EDGE", "Edge", "Align to the master's edge: a natural boundary or a trimmed edge (Alias default)"),
               ("PROJECT", "Project", "Project the slave's edge onto the master along the vector and align it "
                                      "there (the master stays untrimmed; a curve on surface marks the line)")]
ALIGN_VECTORS = [("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""),
                 ("VIEW", "View", "Along the view direction when the tool ran (Alias default)"),
                 ("NORMAL", "Normal", "Along the master's normals (the closest points)"),
                 ("PICKED", "Picked", "Along a construction vector (Picked Vector; Trim's Retain Vector or Curve "
                                      "Trim's Create Vector make one)")]
ALIGN_ENDS = [("AUTO", "Automatic", "Edge at a natural edge, Skew at a trimmed edge or a curve on surface (as Alias)"),
              ("EDGE", "Edge", "The slave's rows leave the edge in the master's direction across it"),
              ("SKEW", "Skew", "They keep the slave's own direction, laid into the master's tangent plane")]
MASTER_EDGES = EDGES + [("TRIM", "Trim edge", "The master's trimmed edge nearest the slave")]


def _edge_points(S, edge, n=9):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    u0, u1, v0, v1 = ku[du], ku[len(ku) - du - 1], kv[dv], kv[len(kv) - dv - 1]
    ts = [k / (n - 1) for k in range(n)]
    if edge in ("U0", "U1"):
        u = u0 if edge == "U0" else u1
        uv = [(u, v0 + (v1 - v0) * t) for t in ts]
    else:
        v = v0 if edge == "V0" else v1
        uv = [(u0 + (u1 - u0) * t, v) for t in ts]
    return np.array(sc.surface_eval(S, uv)[0])


def master_trim_loops(master):
    """The master's trim loops in (u, v), each closed (first point repeated)."""
    from .importing import TRIM_KEY
    if TRIM_KEY not in master:
        return []
    out = []
    for lp in json.loads(master[TRIM_KEY])["loops"]:
        lp = [(float(q[0]), float(q[1])) for q in lp]
        if len(lp) >= 3 and lp[0] != lp[-1]:
            lp.append(lp[0])
        if len(lp) >= 4:
            out.append(lp)
    return out


def _dense_loop(lp, most=400):
    """About `most` points evenly along a (u, v) polyline (a loop may be only its corners, or 60 000 points)."""
    L = np.asarray(lp, dtype=np.float64)
    seg = np.linalg.norm(np.diff(L, axis=0), axis=1)
    acc = np.concatenate([[0.0], np.cumsum(seg)])
    if acc[-1] <= 0:
        return [tuple(L[0])]
    t = np.linspace(0.0, acc[-1], most)
    return list(zip(np.interp(t, acc, L[:, 0]), np.interp(t, acc, L[:, 1])))


def _mean_dist(A, B):
    """Mean over A of the distance to the nearest point of B."""
    d = np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2)
    return float(d.min(axis=1).mean())


def nearest_trim(master, slave, slave_edge="AUTO"):
    """(distance, loop index, slave edge) of the master's trim loop nearest a slave edge."""
    M, S = surface_tuple(master, True), surface_tuple(slave, True)
    best = None
    for i, lp in enumerate(master_trim_loops(master)):
        P = np.array(sc.surface_eval(M, _dense_loop(lp))[0])
        for se in (("U0", "U1", "V0", "V1") if slave_edge == "AUTO" else (slave_edge,)):
            d = _mean_dist(_edge_points(S, se), P)
            if best is None or d < best[0]:
                best = (d, i, se)
    return best


def nearest_edge_to_surface(master, slave):
    """The slave edge nearest the master surface (for Project)."""
    M, S = surface_tuple(master, True), surface_tuple(slave, True)
    best = None
    for se in ("U0", "U1", "V0", "V1"):
        E = _edge_points(S, se)
        d = float(np.mean([sc.surface_closest(M, tuple(q))[2] for q in E]))
        if best is None or d < best[0]:
            best = (d, se)
    return best[1]


def align_vector(kind, view=(0.0, 0.0, -1.0)):
    return {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}.get(kind, tuple(view))


def do_align_face(slave, master, spec):
    """Align to a trim edge (spec mode TRIM) or projected (PROJECT) and write the slave. Returns
    (moved, betas, far, contact uv, gap)."""
    M, S = surface_tuple(master, True), surface_tuple(slave, True)
    loops = master_trim_loops(master)
    if spec["mode"] == "TRIM":
        if not loops:
            raise ValueError("the master is not trimmed")
        kind, data = "TRIM", loops[min(spec.get("loop", 0), len(loops) - 1)]
    elif spec["mode"] == "COS":
        c = object_named(spec.get("cos", ""))
        if c is None or "sc_cos" not in c:
            raise ValueError("the curve on surface is gone")
        kind, data = "TRIM", [(float(q[0]), float(q[1])) for q in json.loads(c["sc_cos"])["uv"]]
    else:
        kind, data = ("NORMAL" if spec.get("vector") == "NORMAL" else "PROJECT"), []
        if spec.get("vector") == "PICKED":      # history: the construction vector's present direction
            from .curveedit import picked_vector_axis
            try:
                spec = dict(spec, dir=list(picked_vector_axis(spec.get("picked_vector"))))
            except ValueError:
                pass
    from .surfedit import polynomial_surface
    new, betas, far, contact, gap = sc.align_surface_face(
        polynomial_surface(M), kind, S, spec["slave_edge"], spec["level"], spec.get("tangent_scale", 1.0), data,
        list(spec.get("dir", (0.0, 0.0, -1.0))), loops, spec.get("refine_tol", 0.0))
    was = surface_tuple(slave)
    if tuple(new[:2]) != tuple(S[:2]) or new[4:6] != S[4:6] or list(new[2]) != list(S[2]) or list(new[3]) != list(S[3]):
        from .degree_ui import write_surface
        write_surface(slave, (*new[:6], to_local(slave, new[6]), new[7]))
        handchange.aligned(slave, was)
        return True, betas, far, contact, gap
    moved = set_cage_points(slave, to_local(slave, new[6]))
    handchange.aligned(slave, was)
    return moved, betas, far, contact, gap


def check_face(slave, master, slave_edge, scene):
    gap, ang, crel = sc.face_edge_continuity(surface_tuple(slave, True), slave_edge, surface_tuple(master, True), 40)
    lv = "none"
    if gap <= scene.surfcore_tol_position:
        lv = "G0"
        if ang <= scene.surfcore_tol_angle:
            lv = "G1"
            if crel <= scene.surfcore_tol_curv / 100.0:
                lv = "G2"
    text = f"{lv}  gap {gap:.1e}  angle {ang:.1e} deg  curvature diff {crel * 100:.3f}%"
    slave[REPORT_KEY] = text
    return lv, text



# --------------------------------------------------------------------------- curves (Blend Curve)

def _clamped_knots(degree, n):
    spans = n - degree
    return [0.0] * (degree + 1) + [i / spans for i in range(1, spans)] + [1.0] * (degree + 1)


def curve_segments_world(ob):
    """All spans of the first spline of a curve object as curve tuples in world space."""
    if curves.is_sc_curve(ob):
        return [curves.curve_tuple(ob, world=True)]
    sp = ob.data.splines[0]
    W = lambda v: to_world(ob, [tuple(v[:3])])[0]
    if sp.type == 'BEZIER':
        bp = sp.bezier_points
        segs = []
        for k in range(len(bp) - 1):
            pts = [W(bp[k].co), W(bp[k].handle_right), W(bp[k + 1].handle_left), W(bp[k + 1].co)]
            segs.append((3, [0.0] * 4 + [1.0] * 4, pts, None))
        return segs
    if BLEND_KEY in ob and CV_KEY in ob:
        flat = list(ob[CV_KEY])
        pts = to_world(ob, [tuple(flat[k:k + 3]) for k in range(0, len(flat), 3)])
        if BLEND_KNOTS_KEY in ob:          # Curve Knot Spacing Chord: the blend's own parameterization
            kn = [float(x) for x in ob[BLEND_KNOTS_KEY]]
            deg = len(kn) - len(pts) - 1
            if deg >= 1:
                return [(deg, kn, pts, None)]
        if BLEND_DEG_KEY in ob:            # degree above Blender's limit: exact CVs, the spline only shows it
            deg = int(ob[BLEND_DEG_KEY])
            return [(deg, _clamped_knots(deg, len(pts)), pts, None)]
    else:
        pts = [W(tuple(p.co)) for p in sp.points]
    if sp.type == 'POLY':
        return [(1, _clamped_knots(1, len(pts)), pts, None)]
    if sp.use_cyclic_u or not sp.use_endpoint_u or sp.use_bezier_u:
        raise ValueError("only open NURBS splines with 'Endpoint' on are supported")
    deg = sp.order_u - 1
    w = [p.co[3] for p in sp.points]
    return [(deg, _clamped_knots(deg, len(pts)), pts, None if all(abs(x - 1) < 1e-12 for x in w) else w)]


def curve_end_tuple(ob, end):
    """Curve tuple of the span touching `end` ('start'/'end') of the object's first spline."""
    segs = curve_segments_world(ob)
    return segs[-1] if end == "end" else segs[0]


def curve_end_point(ob, end):
    t = curve_end_tuple(ob, end)
    return Vector(t[2][-1] if end == "end" else t[2][0])


def is_curve(ob):
    if curves.is_sc_curve(ob):
        return len(curves.curve_def(ob)["knots"]) >= 2
    return ob is not None and ob.type == 'CURVE' and len(ob.data.splines) > 0


def blend_end_tuple(link, side):
    """The end segment of a blend's input curve on `side` ("a" / "b"): the curve's own, or the frozen copy of a
    blend point freed by Blend Constraint Dissociate (it no longer follows the curve)."""
    fx = link.get("fixed_" + side)
    if fx:
        return (int(fx[0]), [float(x) for x in fx[1]], [tuple(map(float, p)) for p in fx[2]],
                None if fx[3] is None else [float(w) for w in fx[3]])
    return curve_end_tuple(object_named(link[side]), link["end_" + side])


def blend_input(ob, end, frac, t=None):
    """The curve piece a blend leaves from: the end segment, cut at `frac` (0..1 along it) when the blend
    point was moved along the curve (Blend Curve Edit); `end` says which side the blend leaves from."""
    if t is None:
        t = curve_end_tuple(ob, end)
    if frac is None or (frac > 1 - 1e-9 if end == "end" else frac < 1e-9):
        return t
    if (frac if end == "end" else 1 - frac) < 0.01 and len(t[1]) == 2 * (t[0] + 1):
        # at the segment's other end: the piece would be too short to measure its curvature on (or nothing): the span's own
        # polynomial from 5 % before the blend point on
        u, v = (frac - 0.05, frac) if end == "end" else (frac, frac + 0.05)
        w = t[3] or [1.0] * len(t[2])
        H = np.array([[*(c * x for c in p), x] for p, x in zip(t[2], w)], dtype=np.float64)
        Q = []
        for j in range(len(H)):                  # its CVs: the polar form at u (d - j times) and v (j times)
            B = H
            for x in [u] * (t[0] - j) + [v] * j:
                B = (1 - x) * B[:-1] + x * B[1:]
            Q.append(B[0])
        if all(q[3] > 0.0 for q in Q):
            return t[0], t[1], [tuple(float(c) for c in q[:3] / q[3]) for q in Q], None if t[3] is None else [float(q[3]) for q in Q]
    left, right = sc.curve_split(t, float(frac))
    return left if end == "end" else right


def _end_point(t, end):
    """The end point of a clamped curve tuple at `end` ("start" / "end")."""
    return np.array(t[2][-1] if end == "end" else t[2][0], dtype=np.float64)


def inner_tangents(P0, P1, inner):
    """Unit tangents at a blend's inner blend points (Alias' Blend Curve Add Points): Directed keeps its direction,
    Parallel its line (either way), Interp Location takes the direction from the
    neighbouring blend points (P0 / P1 are the end blend points)."""
    pts = [np.asarray(P0, dtype=np.float64)] + [np.asarray(q["p"], dtype=np.float64) for q in inner] + \
        [np.asarray(P1, dtype=np.float64)]
    out = []
    for i, q in enumerate(inner, start=1):
        c = pts[i + 1] - pts[i - 1]
        c = c / (np.linalg.norm(c) or 1.0)
        d = q.get("d")
        if q.get("type") in ("DIRECTED", "PARALLEL") and d and np.linalg.norm(d) > 1e-12:
            d = np.asarray(d, dtype=np.float64)
            out.append(d / np.linalg.norm(d))
        else:
            out.append(c)
    return pts, out


def _blend_solve(ta, tb, link):
    """The blend's (degree, knots, CVs) between its input pieces ta and tb: Alias' rule (blendform.py) with Blend Curve Edit's magnitudes
    and turned tangents, through the inner blend points (Blend Curve Add Points) and on through the points appended after its end."""
    from . import blendform, blendmanip as bm
    ta, tb = bm.turned(ta, link["end_a"], link.get("ra")), bm.turned(tb, link["end_b"], link.get("rb"))
    inner, after = link.get("inner") or [], link.get("after") or []
    T = inner_tangents(_end_point(ta, link["end_a"]), _end_point(tb, link["end_b"]), inner)[1]
    cm = mm_per_unit(bpy.context.scene) / 10.0 if link.get("knots") == "CHORD" else None
    d, k, p = blendform.blend(sc, ta, link["end_a"], tb, link["end_b"], [int(v[1]) for v in bm.levels(link)], int(link.get("degree", 5)),
                              "TIGHT" if link.get("shape") == "TIGHT" else "RELAXED", cm, (bm.edits(link, "a"), bm.edits(link, "b")),
                              [{"p": q["p"], "t": None if q.get("type", "LOCATION") == "LOCATION" else t, "ray": q.get("type") == "DIRECTED"}
                               for q, t in zip(inner, T)], [{"p": q["p"]} for q in after], 10.0 / mm_per_unit(bpy.context.scene))
    return d, k, [tuple(map(float, q)) for q in p]


def blend_world(link):
    """(the blend's curve tuple in world space, the start input, the end input) for a link."""
    a, b = object_named(link["a"]), object_named(link["b"])
    link = _planarized(link)
    if link.get("kind") == "ffcurve":               # Alias' Freeform Curve Blend (blendedit.ffcurve_cvs)
        from .blendedit import ffcurve_build
        deg, knots, pts, ta, tb = ffcurve_build(link)
    else:
        ta = blend_input(a, link["end_a"], link.get("pa"), blend_end_tuple(link, "a"))
        tb = blend_input(b, link["end_b"], link.get("pb"), blend_end_tuple(link, "b"))
        deg, knots, pts = _blend_solve(ta, tb, link)
    return (deg, knots, pts, None), ta, tb


def make_or_update_blend(blend, link):
    a = object_named(link["a"])
    (deg, knots, pts, _w), ta, tb = blend_world(link)
    if blend is None:
        cu = bpy.data.curves.new("Blend", 'CURVE')
        cu.dimensions = '3D'
        blend = bpy.data.objects.new("Blend", cu)
        for coll in a.users_collection:
            coll.objects.link(blend)
    # Blender's NURBS splines stop at order 6 and have uniform knots: show a polyline for higher degrees and for
    # blends with inner blend points (pieces joined at multiple knots) or spans of different lengths (Chord, G3 / G2)
    steps = np.diff(knots[deg:len(knots) - deg])
    high = deg > 5 or bool(link.get("inner")) or bool(link.get("after")) or bool(np.ptp(steps) > 1e-6 * max(steps))
    shown = [tuple(p) for p in sc.curve_polyline((deg, knots, pts, None), 64)] if high else pts
    sp = blend.data.splines[0] if len(blend.data.splines) else None
    want_type = 'POLY' if high else 'NURBS'
    fresh = sp is None or sp.type != want_type or len(sp.points) != len(shown) or (not high and sp.order_u != deg + 1)
    if fresh:
        blend.data.splines.clear()
        sp = blend.data.splines.new(want_type)
        sp.points.add(len(shown) - 1)
        if not high:
            sp.order_u = deg + 1
            sp.use_endpoint_u = True
            sp.resolution_u = 32
    if high:
        if blend.get(BLEND_DEG_KEY) != deg:
            blend[BLEND_DEG_KEY] = deg
    elif BLEND_DEG_KEY in blend:
        del blend[BLEND_DEG_KEY]
    if link.get("knots") == "CHORD" or link.get("inner") or link.get("after"):
        blend[BLEND_KNOTS_KEY] = [float(x) for x in knots]
    elif BLEND_KNOTS_KEY in blend:
        del blend[BLEND_KNOTS_KEY]
    local = to_local(blend, pts)
    old = blend.get(CV_KEY)
    flat = [c for p in local for c in p]
    if old is None or len(old) != len(flat) or any(abs(x - y) > 1e-14 for x, y in zip(old, flat)) or fresh:
        blend[CV_KEY] = flat
        for p, q in zip(sp.points, to_local(blend, shown) if high else local):
            p.co = (q[0], q[1], q[2], 1.0)
        blend.data.update_tag()
    if link.get("plane"):                       # (in the link: the blend stays on the plane when that is renamed or deleted)
        M = _blend_plane(link)
        link = dict(link, **({} if M is None else {"plane_at": [float(x) for r in M for x in r]}))
    blend[BLEND_KEY] = json.dumps(link)
    blend[BLEND_MADE_KEY] = blend_made_from(link)
    sc_ = bpy.context.scene
    tol = (sc_.surfcore_tol_position, sc_.surfcore_tol_angle, sc_.surfcore_tol_curv / 100.0)
    btuple = (deg, knots, pts, None)
    ra = sc.curve_continuity(ta, link["end_a"], btuple, "start", *tol)
    if link.get("after"):                       # on through appended points: measured where it passes the end blend point
        u = sc.curve_closest(btuple, tuple(_end_point(tb, link["end_b"])))[0]
        u = min(knots, key=lambda x: abs(x - u)) if min(abs(x - u) for x in knots) < 1e-7 * knots[-1] else u
        if 0.0 < u < knots[-1]:
            btuple = sc.curve_split(btuple, u / knots[-1])[0]       # (the split takes the share of the range)
    rb = sc.curve_continuity(btuple, "end", tb, link["end_b"], *tol)
    blend[REPORT_KEY] = f"start {ra[0]} (angle {ra[2]:.1e}, curv {ra[3] * 100:.3f}%)  end {rb[0]} (angle {rb[2]:.1e}, curv {rb[3] * 100:.3f}%)"
    _comb_cache.pop(blend.name, None)
    return blend


def _blends_using(name, blends):
    out = []
    for o in blends:
        link = json.loads(o[BLEND_KEY])
        if name in (link["a"], link["b"], link.get("plane")):    # plane: Blend Curve Planarize
            out.append(o)
    return out


def _blend_plane(link):
    """The matrix of a planarized blend's reference plane; of one renamed or deleted the last it was built with; None: no plane."""
    if not link.get("plane"):
        return None
    pl = object_named(link["plane"])
    if pl is not None:
        return pl.matrix_world
    return Matrix([link["plane_at"][i:i + 4] for i in range(0, 16, 4)]) if link.get("plane_at") else None


def blend_made_from(link):
    """A hash of all a blend's shape comes from (input pieces, reference plane, settings); "" when that is not known."""
    if link.get("kind") == "ffcurve":           # Freeform Curve Blend reads more than its two curves
        return ""
    a, b = object_named(link["a"]), object_named(link["b"])
    t = [blend_input(o, link["end_" + s], link.get("p" + s), blend_end_tuple(link, s)) for o, s in ((a, "a"), (b, "b"))]
    M = _blend_plane(link)
    own = {key: v for key, v in link.items() if key != "plane_at"}
    return hashlib.sha256(repr([t, None if M is None else [tuple(r) for r in M], json.dumps(own, sort_keys=True),
                                bpy.context.scene.unit_settings.scale_length]).encode()).hexdigest()


def _made_now(ob):
    """blend_made_from of the blend `ob` as things are; None when it cannot be made out (a lost input, a malformed link): such a
    blend is rebuilt, which gives its message."""
    try:
        return blend_made_from(json.loads(ob[BLEND_KEY]))
    except Exception:
        return None


def _planarized(link):
    """Blend Curve Planarize (Alias 2027.1): the link with its free blend points (inner, appended and dissociated ones) projected
    onto its reference plane (a construction plane object, its local Z the normal). With both ends on their curves these keep
    position, tangent and curvature even when they leave the plane; with one end free the other one slides along its curve to
    where that meets the plane."""
    M = _blend_plane(link)
    free = [s for s in "ab" if link.get("fixed_" + s)]
    if M is None or not (link.get("inner") or link.get("after") or free):
        return link
    o = np.array(M.translation, dtype=np.float64)
    R = np.array(M.to_3x3(), dtype=np.float64)
    n = np.cross(R[:, 0], R[:, 1])          # X x Y: the plane's Z axis is scaled thin, too inexact in float32
    n /= np.linalg.norm(n) or 1.0

    def flat(q):
        p = np.asarray(q["p"], dtype=np.float64)
        return dict(q, p=[float(c) for c in p - n * float((p - o) @ n)])
    new = {k: [flat(q) for q in link[k]] for k in ("inner", "after") if link.get(k)}
    for s in free:
        d, k, P, w = link["fixed_" + s]
        t = blend_input(None, link["end_" + s], link.get("p" + s), blend_end_tuple(link, s))
        P = np.asarray(P, dtype=np.float64)
        new["fixed_" + s] = [d, k, (P - n * float((_end_point(t, link["end_" + s]) - o) @ n)).tolist(), w]
    for s in "ab":
        if free and s not in free:
            f = _plane_crossing(blend_end_tuple(link, s), o, n, link.get("p" + s, 1.0 if link["end_" + s] == "end" else 0.0))
            if f is None:
                raise ValueError(f"the blend cannot be planarized: its {'start' if s == 'a' else 'end'} point's curve does not "
                                 "meet the plane")
            new["p" + s] = f
    return dict(link, **new)


def _plane_crossing(crv, o, n, near):
    """Where (0 .. 1) the curve tuple crosses the plane through o with the normal n, nearest to `near`; None: nowhere."""
    k = crv[1]
    lo, hi = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
    off = lambda f: float((np.asarray(sc.curve_eval(crv, lo + (hi - lo) * f, 0)[0], dtype=np.float64) - o) @ n)
    tol = 1e-9 * max(float(np.ptp(np.asarray(crv[2], dtype=np.float64), axis=0).max()), 1e-300)
    if abs(off(near)) <= tol:
        return near
    fs = np.linspace(0.0, 1.0, 65)
    h = [off(f) for f in fs]
    found = [float(f) for f, x in zip(fs, h) if abs(x) <= tol]
    for a, b, x, y in zip(fs, fs[1:], h, h[1:]):
        if x * y < 0.0:
            for _ in range(60):
                m = 0.5 * (a + b)
                a, b = (m, b) if off(m) * x > 0.0 else (a, m)
            found.append(float(0.5 * (a + b)))
    return min(found, key=lambda f: abs(f - near)) if found else None



# --------------------------------------------------------------------------- Blend Surface

def create_cage(name, surf_world, collections, ob=None):
    """New surface cage object (identity transform) from a world-space surface tuple (`ob`: made beforehand, see
    prepare_objects)."""
    du, dv, ku, kv, nu, nv, pts, weights = surf_world
    if ob is None:
        ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    for coll in collections:
        coll.objects.link(ob)
    sdef = {"du": du, "dv": dv, "ku": list(ku), "kv": list(kv), "nu": nu, "nv": nv}
    if weights is not None:
        sdef["w"] = list(weights)               # rational surface (exact fillets, cylinders ...)
    ob[SURF_KEY] = json.dumps(sdef)
    ob[CV_KEY] = [c for p in pts for c in p]
    ob[CONTROLS_KEY] = False         # Alias default: surface CVs and hulls are off (the cage mesh stays empty, see set_controls)
    ob.show_in_front = True
    if len(_no_display_yet) > 200000:           # cages never displayed (temporary ones): do not keep them forever
        _no_display_yet.clear()
        _no_display_ptr.clear()
    ptr = ob.as_pointer()
    old = _no_display_ptr.get(ptr)
    if old is not None:                         # an earlier object at the same address
        _no_display_yet.pop((old, ptr), None)
    _no_display_yet[(ob.name, ptr)] = [(c.name, c.as_pointer()) for c in collections]
    _no_display_ptr[ptr] = ob.name
    return ob


def _sblends_using(name):
    out = []
    for o in with_keys((SBLEND_KEY,)):
        l = json.loads(o[SBLEND_KEY])
        if name in (l["a"], l["b"]) or any(name in (j["link"]["a"], j["link"]["b"]) for j in l.get("joint") or ()):
            out.append(o)
    return out


def _crowned_g0_blend(A, ea, B, eb, crown):
    """Freeform Blend with G0 on both sides and a crown (Alias 2027 help, Surface Tool Common Parameters: Crown
    Options apply to Freeform Blend G0 on both sides): the ruled surface between the two edges (V0 on the first,
    V1 on the second) with Skin's crown."""
    import numpy as np
    from .curveedit import _reverse_curve
    from .edges import edge_curve
    from .surftools import crown_surface
    ca, cb = edge_curve(A, ea), edge_curve(B, eb)
    pa = [np.array(sc.curve_eval(ca, t, 0)[0]) for t in (ca[1][ca[0]], ca[1][-ca[0] - 1])]
    pb = [np.array(sc.curve_eval(cb, t, 0)[0]) for t in (cb[1][cb[0]], cb[1][-cb[0] - 1])]
    if np.linalg.norm(pa[0] - pb[0]) + np.linalg.norm(pa[1] - pb[1]) > \
            np.linalg.norm(pa[0] - pb[1]) + np.linalg.norm(pa[1] - pb[0]):
        cb = _reverse_curve(cb)
    return crown_surface(sc.surface_skin([ca, cb]), crown)


def _sblend_surface(link):
    """Blend Surface's surface (world) from its link alone: (surface, part of edge a, part of edge b, notes)."""
    a, b = object_named(link["a"]), object_named(link["b"])
    if not (is_surface(a) and is_surface(b)):
        raise ValueError("a source surface of this blend is missing")
    part_a = part_b = (0.0, 1.0)                # the parts of the two edges the blend uses
    notes = []
    if link.get("crown") and link["la"] == link["lb"] == "G0":
        (A, ea), (B, eb) = trimedge.sides(a.name, link["edge_a"], b.name, link["edge_b"])
        res = _crowned_g0_blend(A, ea, B, eb, link["crown"])
    elif any(x in link for x in ("flow", "range")) or (link.get("rule") not in ("ALIAS2027B", "ALIAS2027C") and any(x in link for x in ("form_factor", "explicit"))):
        from .freeform import freeform_blend
        from .fflange import _tol
        from .surfedit import polynomial_surface
        (A, ea), (B, eb) = trimedge.sides(a.name, link["edge_a"], b.name, link["edge_b"],
                                          flow="RUN" if link.get("run") else link.get("rule") in ("ALIAS2027B", "ALIAS2027C") or
                                          (link.get("rule") == "ALIAS2027" and link["la"] == link["lb"] == "G1"))
        res, part_a, part_b, notes = freeform_blend(sc, polynomial_surface(A), ea, polynomial_surface(B), eb, link, _tol())
    else:
        res = trimedge.blend_surface(a.name, link["edge_a"], b.name, link["edge_b"], link["la"], link["lb"], link.get("ta", 1.0),
                                     link.get("tb", 1.0), link.get("rule"), link.get("explicit"), link.get("form_factor"), notes, bool(link.get("run")))
    return res, part_a, part_b, notes


_ROWS = {"G0": 0, "G1": 1, "G2": 2, "G3": 3}


def _sblend_joined(S, link):
    """Freeform Blend's piece of a chain (Chain Select) with its joints made exact: at each joint (link "joint": [{"end": its end
    along U, "their": the neighbour's end, "link": the neighbour's link}]) the two pieces share the end section and are tangent
    (chainrun.meet_held: the edge rows stay, the rows that keep G1 / G2 / G3 to the surfaces move only in their tangent plane).
    Both pieces of a joint work it out alike (the one whose first surface and edge come first is A), so they agree when each is
    built again on its own."""
    from .chainrun import meet_held, ready
    S, me = ready(sc, S), (link["a"], link["edge_a"])
    near = bool(link.get("run")) or link.get("exact", False)        # (neither: histories up to v0.476.0, always the exact solution)
    for j in link["joint"]:
        other = j["link"]
        N = ready(sc, _sblend_surface(other)[0])
        held = tuple(max(_ROWS.get(x.get(k), 0) for x in (link, other)) for k in ("la", "lb"))
        if me < (other["a"], other["edge_a"]):
            S = meet_held(S, j["end"], N, j["their"], held, near)[0]
        else:
            S = meet_held(N, j["their"], S, j["end"], held, near)[1]
    return S


def sblend_joints(surfs, tol):
    """[(i, its end, k, its end)] of Freeform Blend's pieces `surfs` (world tuples, U along the chain) whose end columns along U
    meet within tol (each pair once)."""
    out = []
    cols = [(lambda P: (P[0], P[-1]))(np.array(S[6], dtype=np.float64).reshape(S[4], S[5], 3)) for S in surfs]
    for i in range(len(surfs)):
        for k in range(i + 1, len(surfs)):
            for e in (0, 1):
                for f in (0, 1):
                    x, y = cols[i][e], cols[k][f]
                    if x.shape == y.shape and min(np.abs(x - y).max(), np.abs(x - y[::-1]).max()) <= tol:
                        out.append((i, e, k, f))
    return out


def make_or_update_sblend(ob, link):
    a, b = object_named(link["a"]), object_named(link["b"])
    res, part_a, part_b, notes = _sblend_surface(link)
    if link.get("joint"):                       # Chain Select: the neighbouring pieces meet exactly
        res = _sblend_joined(res, link)
    if ob is None:
        ob = create_cage("Blend Surface", res, a.users_collection)
        handchange.note(ob, link)
    else:
        editbuild.remember(ob)
        res, change, kept = handchange.adapt(ob, res, link)
        if ob.mode == 'EDIT' and not editbuild.can_write(ob, len(res[6])):
            return ob                           # (built when Edit Mode is left)
        if kept:
            notes = [*notes, kept]
        d = surf_def(ob)
        same_knots = (len(d["ku"]), len(d["kv"])) == (len(res[2]), len(res[3])) and all(
            abs(x - y) <= 1e-12 for x, y in zip(list(d["ku"]) + list(d["kv"]), list(res[2]) + list(res[3])))
        if (d["du"], d["dv"], d["nu"], d["nv"]) != (res[0], res[1], res[4], res[5]) or not same_knots:
            # structure changed (other continuity, edges of another degree): rebuild the cage mesh
            nu, nv = res[4], res[5]
            edges = [(i * nv + j, i * nv + j + 1) for i in range(nu) for j in range(nv - 1)] + \
                    [(i * nv + j, (i + 1) * nv + j) for i in range(nu - 1) for j in range(nv)]
            local = to_local(ob, res[6])
            if ob.mode == 'EDIT':
                editbuild.write(ob, local, nu, nv)
            else:
                emptied_mesh(ob, ob.data.name).from_pydata(local, edges, [])
            ob[SURF_KEY] = json.dumps({"du": res[0], "dv": res[1], "ku": res[2], "kv": res[3], "nu": nu, "nv": nv})
            ob[CV_KEY] = [c for p in local for c in p]
            if not controls_on(ob) and ob.mode != 'EDIT':
                set_controls(ob, False)
        else:
            set_cage_points(ob, to_local(ob, res[6]))
        handchange.note(ob, link, change)
    ob[SBLEND_KEY] = json.dumps(link)
    sc_ = bpy.context.scene
    tol = (sc_.surfcore_tol_position, sc_.surfcore_tol_angle, sc_.surfcore_tol_curv / 100.0)
    bw = surface_tuple(ob, True)
    from .surfopts import surface_part
    ra, rb = (trimedge.level(o.name, e, bw, edge) if trimedge.is_trim(e) else
              sc.surface_continuity(surface_part(sc, surface_tuple(o, True), e, *part), e, bw, edge, 40, *tol)
              for o, e, edge, part in ((a, link["edge_a"], "V0", part_a), (b, link["edge_b"], "V1", part_b)))
    ob[REPORT_KEY] = f"{link['a']}: {ra[0]} (curv {ra[3] * 100:.3f}%)   {link['b']}: {rb[0]} (curv {rb[3] * 100:.3f}%)" \
        + "".join("; " + x for x in notes)
    rebuild_display(ob)
    editbuild.remember(ob)
    return ob



# --------------------------------------------------------------------------- Corner Fill

def _corner_groups_using(name):
    groups = {}
    for o in with_keys((CORNER_KEY,)):
        l = json.loads(o[CORNER_KEY])
        if name in l["blends"]:
            groups.setdefault(tuple(l["blends"]), []).append(o)
    return groups


def make_or_update_corner(blend_names, quads=None, collections=None):
    blends = [object_named(n) for n in blend_names]
    if not all(is_surface(b) for b in blends):
        raise ValueError("a blend of this corner is missing")
    tuples = [surface_tuple(b, True) for b in blends]
    loop = corner.build_loop(tuples)
    pts = corner.solve(loop)
    if quads is None:
        quads = []
        for k in range(3):
            quads.append(create_cage(f"Corner {k}", sc.bezier_surface(corner.CV, corner.CV, pts[k]), collections))
            handchange.note(quads[-1], {"blends": list(blend_names)})
    else:
        quads = sorted(quads, key=lambda o: json.loads(o[CORNER_KEY])["k"])
        for k, q in enumerate(quads):
            editbuild.remember(q)
            S, change, kept = handchange.adapt(q, sc.bezier_surface(corner.CV, corner.CV, pts[k]), {"blends": list(blend_names)})
            if q.mode == 'EDIT' and not editbuild.can_write(q, len(S[6])):
                continue
            if len(S[6]) == len(cage_points(q)):
                set_cage_points(q, to_local(q, S[6]))
            else:
                degree_ui.write_surface(q, (*S[:6], to_local(q, S[6]), S[7]))
            handchange.note(q, {"blends": list(blend_names)}, change)
    sc_ = bpy.context.scene
    tol = (sc_.surfcore_tol_position, sc_.surfcore_tol_angle, sc_.surfcore_tol_curv / 100.0)
    QT = [surface_tuple(q, True) for q in quads]
    for k, q in enumerate(quads):
        q[CORNER_KEY] = json.dumps({"blends": list(blend_names), "k": k})
        s_own, s_prev, kn = loop[k], loop[(k - 1) % 3], (k + 1) % 3
        o1 = sc.surface_continuity(QT[k], "V0", tuples[s_own["b"]], s_own["edge"], 40, *tol)
        o2 = sc.surface_continuity(QT[k], "U0", tuples[s_prev["b"]], s_prev["edge"], 40, *tol)
        inner = sc.surface_continuity(QT[k], "U1", QT[kn], "V1", 40, *tol)
        q[REPORT_KEY] = (f"blends {o1[0]}/{o2[0]} (curv {max(o1[3], o2[3]) * 100:.3f}%)  "
                         f"seam {inner[0]} (angle {inner[2]:.1e} deg)")
        rebuild_display(q)
        editbuild.remember(q)
    return quads


# --------------------------------------------------------------------------- live updates

_busy = False


def _slaves_of(name):
    return [o for o in with_keys((LINK_KEY,)) if is_surface(o)
            and json.loads(o[LINK_KEY]).get("master") == name]


_STRINGS = re.compile(r'"((?:[^"\\]|\\.)*)"')


class UsedNames(set):
    """names_in_use's names; `by`: {key: the names in the values of this key}."""
    by = {}


def _may_use(used, key, name):
    """Can an object with this key name `name`? (used: names_in_use's, None: not known. Asked before a walk through the whole file.)"""
    return not isinstance(used, UsedNames) or name in used.by[key]


def names_in_use():
    """Every name in the links and history specs of the file (one pass over the objects): a surface or curve whose name
    is not among them has nothing that follows it. Without it each changed object searched the whole file six times:
    an undo, which marks every object as changed, took 66 s with 3600 surfaces."""
    keys = (LINK_KEY, SBLEND_KEY, CORNER_KEY, BLEND_KEY, surftools.BUILD_KEY, "sc_trim_history", "sc_stitch", "sc_cos", planeman.ON_CURVE, subdalign.KEY)
    out = UsedNames()
    out.by = {key: set() for key in keys}
    for o in with_keys(keys):
        for key in keys:
            if key in o:
                v = o[key]
                if isinstance(v, str):
                    out.by[key].update(_STRINGS.findall(v))
                    if key == "sc_trim_history" and '"own": true' in v:      # its trim follows the surface itself (a script's trim)
                        out.by[key].add(o.name)
    for names in out.by.values():
        for n in [n for n in names if "\\" in n]:         # JSON writes other letters as \\uXXXX
            try:
                names.add(json.loads(f'"{n}"'))
            except ValueError:
                pass
        out |= names
    return out


@objects_by_name()
def refresh_quiet(obs, used):
    """The names of the surfaces among `obs` that need nothing: no link of their own, nothing that follows them, their
    display up to date. Read only, so that each display is found through one table (an undo marks every object)."""
    done, shaded = set(), curveval.shade_on(bpy.context.scene)
    for ob in obs:
        if ob.name not in used and LINK_KEY not in ob:
            try:
                if refresh_display(ob, rebuild=False, shaded=shaded):
                    done.add(ob.name)
            except Exception as e:
                print(f"surfcore: display of {ob.name!r}: {e!r}")
    return done


def refresh(ob, depth=0, used=None, touched=None):
    """Bring the display of `ob` up to date, re-apply its own Align link, then update its slaves (`used`: the names
    anything in the file depends on, see names_in_use; nothing to update when this one is not among them; `touched`: a list
    that gets the names of the slaves, blend surfaces and corner surfaces that changed with it)."""
    if touched is not None and depth:
        touched.append(ob.name)
    if depth > 16:
        return
    link = json.loads(ob[LINK_KEY]) if LINK_KEY in ob else None
    if link and ob.mode != 'EDIT' and not history.held(ob):        # (Suspend Selected: it keeps its shape)
        master = object_named(link["master"])
        if is_surface(master) or link.get("mode") == "CURVE" and curves.is_sc_curve(master):
            try:
                if link.get("rule") == "ALIAS":
                    do_align_alias(ob, master, link)
                    ob[LINK_KEY] = json.dumps(link)
                    check_alias(ob, master, link, bpy.context.scene)
                elif link.get("mode") in ("TRIM", "PROJECT", "COS"):
                    do_align_face(ob, master, link)
                    check_face(ob, master, link["slave_edge"], bpy.context.scene)
                else:
                    do_align(ob, master, link["master_edge"], link["slave_edge"], link["level"], link.get("tangent_scale", 1.0))
                    check(ob, master, link["master_edge"], link["slave_edge"], bpy.context.scene)
            except ValueError as e:
                ob[REPORT_KEY] = f"Align failed: {e}"
    refresh_display(ob)
    if used is not None and ob.name not in used:
        return
    for s in _slaves_of(ob.name) if _may_use(used, LINK_KEY, ob.name) else ():
        refresh(s, depth + 1, used, touched)
    fed = [ob.name]
    for bl in _sblends_using(ob.name) if _may_use(used, SBLEND_KEY, ob.name) else ():
        if history.held(bl):
            continue
        try:
            make_or_update_sblend(bl, json.loads(bl[SBLEND_KEY]))
        except ValueError as e:
            bl[REPORT_KEY] = f"Blend Surface failed: {e}"
        fed.append(bl.name)
        for s in _slaves_of(bl.name) if _may_use(used, LINK_KEY, bl.name) else ():
            refresh(s, depth + 1, used, touched)
    if touched is not None:
        touched.extend(fed[1:])
    done = set()
    for name in fed:
        for key, quads in _corner_groups_using(name).items() if _may_use(used, CORNER_KEY, name) else ():
            if key in done or any([history.held(q) for q in quads]):
                continue
            done.add(key)
            if touched is not None:
                touched.extend(q.name for q in quads)
            try:
                make_or_update_corner(list(key), quads)
            except ValueError as e:
                for q in quads:
                    q[REPORT_KEY] = f"Corner fill failed: {e}"


def sync_display_selection(view_layer):
    """A surface is picked through its cage; its displayed surface shows the highlight.
    Whichever of the two changed since the last look decides the state of both (selsync.py)."""
    if bpy.context.mode == 'OBJECT' and not renames._state_["undoing"]:      # (after an undo: _after_undo)
        selsync.sync(view_layer)


@objects_by_name()
def box_picked(view_layer, mode, how, old):
    """After a box pick (Blender's, its mode `how`; `old`: the session ids picked before): drop what pick mode `mode` does not pick, and
    take what belongs to the rest (whole groups with Pick Object, Pick Reference's levels). Returns the objects the box had added."""
    from .picking import children_table, group_members, is_reference, matches, object_group, owner, reference_set

    def objects():
        return [o for o in view_layer.objects.selected if o is not None]      # (None: just deleted, until Blender updates the list)
    sel = {o.session_uid for o in objects()}
    new = sel if how == "SET" else sel - old     # a Set box cleared the pick first: all of it is the box's
    if how not in {"SUB", "AND"}:   # Alias: a group is picked through its members (set again below)
        for ob in [o for o in objects() if o.get("sc_group") and (o.session_uid in new or not is_reference(o))]:           # (a reference picked before stays picked)
            ob.select_set(False, view_layer=view_layer)
    added = [o for o in objects() if o.session_uid in new and not o.get("sc_group")]
    new = {o.session_uid for o in added}
    for ob in added:
        o = owner(ob)
        if o is None or matches(o, mode):
            continue
        for x in with_display(o):
            if x.select_get(view_layer=view_layer):
                x.select_set(False, view_layer=view_layer)
        if view_layer.objects.active is o:
            view_layer.objects.active = None
    level = bpy.context.scene.surfcore_pick_opts.ref_level if mode == "REFERENCE" else "OBJECT"
    if mode == "OBJECT" or level != "OBJECT":
        if how in {"SUB", "AND"}:
            gone = old - {o.session_uid for o in objects()}
            obs = [o for o in view_layer.objects if o is not None and o.session_uid in gone and not o.get("sc_group")] if gone else []
            state = False
        else:
            obs = [o for o in objects() if (mode == "OBJECT" or o.session_uid in new) and not o.get("sc_group")]
            state = True
        if mode == "OBJECT":        # Pick Object takes whole groups
            gs = {object_group(owner(o)) for o in obs if not is_reference(o)} - {None}
            kids = children_table() if len(gs) > 1 else None
            more = {x for g in gs for x in group_members(g, kids)}
        else:
            more, done = set(), set()
            for o in {owner(o) for o in obs} - {None}:
                if is_reference(o) and o not in done:
                    got = reference_set(bpy.context, o, level)
                    done.update(got)
                    more.update(x for y in got for x in with_display(y))
        for x in more:
            x.select_set(state, view_layer=view_layer)
    return added


AREA_SELECT_OPS = {"VIEW3D_OT_select_box", "VIEW3D_OT_select_circle", "VIEW3D_OT_select_lasso"}
_area_pick = {"op": None, "sel": set()}


def filter_area_pick(scene, view_layer):
    """Alias: a box pick takes only what the pick mode allows (checked in Alias 2027: Pick Component
    with only Curves on, a box over a line lying on a surface picks the line only; with Pick Object
    the surface behind is picked too). Blender's box / circle / lasso select knows nothing of the pick
    mode, so right after one ran, drop what it added that the mode does not pick (single clicks are
    filtered by picking.pick_object_at already)."""
    def picked():                     # the picked objects only (a pass over every object cost 0.06 s at 10000)
        return {o.session_uid for o in view_layer.objects.selected if o is not None}
    sel = picked()
    try:
        ops = bpy.context.window_manager.operators
        last = ops[-1] if len(ops) else None
        if last is None or last.bl_idname not in AREA_SELECT_OPS:
            return
        try:
            props = repr(sorted(last.properties.items()))
        except (AttributeError, TypeError):
            props = ""
        key = (last.as_pointer(), last.bl_idname, len(ops), props)
        if key == _area_pick["op"]:
            return
        _area_pick["op"] = key
        # the box hits displayed surfaces and curves, not their cages: the display decides for both
        # (else a box that re-picks an already picked surface, Set mode, left it unpicked: the box
        # cleared the cage and the selection sync then sided with the cage)
        how = getattr(last.properties, "mode", "SET")
        selsync.displays_decide(view_layer, how in {"SUB", "AND"})
        sel = picked()
        mode = getattr(scene, "surfcore_pick_mode", "OBJECT")
        if mode not in {"OBJECT", "CURVES", "SURFACES", "TEMPLATE", "COS", "LOCATOR", "COMPONENT", "CLOUD", "SHADER",
                        "LAYER", "VISIBLE", "REFERENCE"}:
            return
        added = box_picked(view_layer, mode, how, _area_pick["sel"])
        if mode == "VISIBLE" and how not in {"SUB", "AND"}:
            p = last.properties
            box = tuple(getattr(p, n, 0) for n in ("xmin", "ymin", "xmax", "ymax"))
            if box != (0, 0, 0, 0):
                _visible_box[:] = [box, [o.name for o in added]]
                bpy.app.timers.register(_drop_hidden_from_box, first_interval=0.0)
        sel = picked()
    finally:
        _area_pick["sel"] = sel


_visible_box = []


def _drop_hidden_from_box():
    """Pick Visible (Alias: only what is seen when shaded): after a box pick, unpick the surfaces and
    meshes the box added that are hidden behind others in it. The box is in the region of a 3D view;
    with several views, the one whose visible set holds most of what the box added."""
    if not _visible_box:
        return None
    box, names = _visible_box
    _visible_box.clear()
    added = [object_named(n) for n in names]
    added = [o for o in added if o is not None]
    owners = {picking.owner(o) for o in added} - {None}
    if not owners:
        return None
    ctx = bpy.context
    best, best_n = None, -1
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for reg in area.regions:
                if reg.type != 'WINDOW' or box[2] > reg.width or box[3] > reg.height:
                    continue
                with ctx.temp_override(window=win, area=area, region=reg):
                    seen = set(picking.visible_in_box(bpy.context, *box))
                n = len(seen & owners)
                if n > best_n:
                    best, best_n = seen, n
    if best is None:
        return None
    vl = ctx.view_layer
    for o in owners - best:
        for x in with_display(o):
            x.select_set(False)
        if vl.objects.active is o:
            vl.objects.active = None
    remember_selection(vl)
    return None


_edit_box = {"op": None}
_cv_box = []


def _last_op_key():
    try:
        ops = bpy.context.window_manager.operators
        last = ops[-1] if len(ops) else None
        if last is None:
            return None, None
        try:
            props = repr(sorted(last.properties.items()))
        except (AttributeError, TypeError):
            props = ""
        return last, (last.as_pointer(), last.bl_idname, len(ops), props)
    except (AttributeError, ReferenceError):
        return None, None


def edit_area_pick():
    """Pick CV with a box (Edit Mode): right after Blender's box select ran, every CV inside the box
    is picked (or unpicked with Subtract), also those Blender's box left out because another CV lies on
    the same pixel (coincident CVs on the shared edge of two surfaces, CVs behind each other)."""
    last, key = _last_op_key()
    if last is None or key == _edit_box["op"]:
        return
    _edit_box["op"] = key
    if last.bl_idname != "VIEW3D_OT_select_box":
        return
    p = last.properties
    how = getattr(p, "mode", "SET")
    box = tuple(getattr(p, n, 0) for n in ("xmin", "ymin", "xmax", "ymax"))
    if how not in {"SET", "ADD", "SUB"} or box == (0, 0, 0, 0):
        return
    _cv_box[:] = [(box, how)]
    bpy.app.timers.register(_box_all_cvs, first_interval=0.0)


def _box_all_cvs():
    if not _cv_box:
        return None
    box, how = _cv_box[0]
    _cv_box.clear()
    ctx = bpy.context
    obs = [o for o in ctx.view_layer.objects if o.type == 'MESH' and o.mode == 'EDIT' and not o.get(DISPLAY_KEY)]
    if not obs:
        return None
    state = how != "SUB"
    # the box was drawn in one 3D view: the one where Blender's box result fits it best, else (Blender's
    # box picked nothing: every CV in it is hidden behind other surfaces) the one with most CVs in the box
    best, best_n = None, (0, 0)
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for reg in area.regions:
                if reg.type != 'WINDOW' or reg.data is None or max(box[0], box[2]) > reg.width \
                        or max(box[1], box[3]) > reg.height:
                    continue
                found = picking.cvs_in_box(reg, reg.data, obs, box)
                n_state = 0
                for ob, idx in found.items():
                    bm = bmesh.from_edit_mesh(ob.data)
                    bm.verts.ensure_lookup_table()
                    n_state += sum(1 for i in idx if bm.verts[i].select == state)
                n = (n_state, sum(len(idx) for idx in found.values()))
                if n[1] and n > best_n:
                    best, best_n = found, n
    if best:
        picking.select_cvs(best, state)
    return None


def remember_selection(view_layer):
    """Take the current selection as the reference, so the next sync changes nothing."""
    selsync.remember(view_layer)


_fix_pending = False


def _drop_displays_from_edit_mode():
    """Displayed surfaces and curves are drawing meshes, never control points: if one ended
    up in Edit Mode (for example with Tab), leave Edit Mode and come back with the cages only."""
    global _fix_pending, _busy
    _fix_pending = False
    ctx = bpy.context
    win = ctx.window_manager.windows[0] if ctx.window_manager.windows else None
    if win is None:
        return None
    with ctx.temp_override(window=win):
        if ctx.mode != 'EDIT_MESH':
            return None
        in_mode = list(ctx.objects_in_mode)
        if not any(o.get(DISPLAY_KEY) for o in in_mode):
            return None
        cages = [o for o in in_mode if not o.get(DISPLAY_KEY)]
        active = ctx.view_layer.objects.active
        _busy = True
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
            for o in ctx.view_layer.objects.selected[:]:
                o.select_set(False)
            for o in cages:
                o.select_set(True)
            if cages:
                ctx.view_layer.objects.active = active if active in cages else cages[0]
                remember_selection(ctx.view_layer)
                bpy.ops.object.mode_set(mode='EDIT')
            else:
                remember_selection(ctx.view_layer)
        finally:
            _busy = False
    return None


# Surfaces whose display was just built by code that runs outside a depsgraph update (the take-over of
# the IGES add-on's objects): the next update must not build it again.
fresh_displays = set()


def _alive(ob):
    try:
        return bool(ob.name)
    except ReferenceError:
        return False


@persistent
def before_depsgraph_update(scene, *_args):
    """A new pick: cage and display are made the same before Blender evaluates the scene. Done after it (on_depsgraph_update, which
    still sees to everything else) the change makes Blender evaluate a second time: 0.3 s at 60000 objects."""
    global _busy
    ctx = bpy.context
    if _busy or ctx.scene != scene or ctx.mode != 'OBJECT':
        return
    try:
        _busy = True
        vl = ctx.view_layer
        if selsync.only_picks_changed(vl):
            filter_area_pick(scene, vl)
            sync_display_selection(vl)
    except (AttributeError, ReferenceError):
        pass
    finally:
        _busy = False


@persistent
@objects_by_name(changes=True)
def on_depsgraph_update(scene, depsgraph):
    was, history.handling = history.handling, True
    try:
        _on_depsgraph_update(scene, depsgraph)
    finally:
        history.handling = was


def _on_depsgraph_update(scene, depsgraph):
    global _busy, _fix_pending
    moved, refill, uids = [], [], []         # their cached world borders (picking by the border) are out of date
    updated = []
    objects, colls, touched = renames.reported(depsgraph)
    try:                                      # a renamed object keeps its history
        renames.seen(objects, colls)
    except Exception as e:
        print(f"surfcore: links of renamed objects failed: {e!r}")
    if not renames._state_["undoing"]:
        try:                                  # what Blender's own commands did to surfaces and curves (Apply, Clear Parent ...)
            keepsafe.updated(touched)
        except Exception as e:
            print(f"surfcore: objects changed by Blender's commands: {e!r}")
    for ob, _geometry, _place in touched:
        updated.append(ob)
        moved.append(ob.as_pointer())
        uids.append(ob.session_uid)
        if SURF_KEY in ob:
            refill.append(ob.name)
        elif ob.parent is not None:          # a display changed: its surface's entry
            moved.append(ob.parent.as_pointer())
            selsync.changed(ob)
            if ob.get(DISPLAY_KEY) and SURF_KEY in ob.parent:
                refill.append(ob.parent.name)
    if moved:
        borders.invalidate(moved, uids)
        borders.schedule_warm(refill)
    if _busy:
        return
    try:
        _busy = True
        if bpy.context.mode == 'EDIT_MESH':
            if not _fix_pending and any(o.get(DISPLAY_KEY) for o in bpy.context.objects_in_mode):
                _fix_pending = True
                bpy.app.timers.register(_drop_displays_from_edit_mode, first_interval=0.0)
            edit_area_pick()
        else:
            _edit_box["op"] = _last_op_key()[1]      # a box from before Edit Mode is not a CV box
            if bpy.context.mode == 'OBJECT':
                filter_area_pick(scene, depsgraph.view_layer)
            sync_display_selection(depsgraph.view_layer)
        try:
            switches.updated(scene, depsgraph, objects, touched)        # what joined or left a switch, Show Hidden Objects
        except Exception as e:
            print(f"surfcore: switches: {e!r}")
        symmdisp.sync(scene, depsgraph.view_layer)          # pictures of hidden or deleted originals
    except (AttributeError, ReferenceError):
        pass
    finally:
        _busy = False
    ended = history.tool_ended()
    changed, curves, others, lattices, planes = [], [], [], [], []
    for idb in updated:
        if is_surface(idb):
            changed.append(idb)
        elif is_curve(idb):
            curves.append(idb)
        elif cadio.is_foreign(idb):          # made by the Surfcore IGES add-on: make it a Surfcore object
            cadio.schedule_adopt()
        elif idb.type in {'MESH', 'EMPTY'} and not idb.get(DISPLAY_KEY) and "sc_locator" not in idb \
                and "sc_symm_of" not in idb:
            others.append(idb.name)          # plain meshes, construction planes: inputs of live locators
            if "sc_lattice" in idb:          # (not looked up by name later: that is a search through all objects)
                lattices.append(idb.name)
            if idb.get("sc_construction") == "PLANE":
                planes.append(idb.name)
    for idb in surftools.after_undo(changed + curves):
        (changed if is_surface(idb) else curves).append(idb)
    if changed or curves:
        surftools.first_met(changed + curves)
    if fresh_displays:
        changed = [o for o in changed if o.name not in fresh_displays]
        curves = [o for o in curves if o.name not in fresh_displays]
        fresh_displays.clear()
    for o in changed + curves:                # Symmetric Modeling, Symmetry Plane Align: the partner CVs follow
        _busy = True
        try:
            wrapcv.enforce(o)                 # (and the second one of a closed curve's doubled CVs)
        except Exception as e:
            print(f"surfcore: closed CVs of {o.name!r} failed: {e!r}")
        finally:
            _busy = False
        if symmodel.KEY in o or symmodel.ALIGN_KEY in o:
            _busy = True
            try:
                symmodel.enforce(o)
            except Exception as e:
                print(f"surfcore: symmetry of {o.name!r} failed: {e!r}")
            finally:
                _busy = False
        if softmod.KEY in o:                  # CVs moved by something else after Soft Proportional Modification
            try:
                softmod.follow(o)
            except Exception as e:
                print(f"surfcore: soft modification history of {o.name!r} failed: {e!r}")
    used = names_in_use() if changed or curves else set()     # nothing follows an object not named in any of these
    for c in curves:
        try:  # one bad object (e.g. malformed sc_* data from a .blend) must not stop the others
            _comb_cache.pop(c.name, None)
            if globals()["curves_mod"].is_sc_curve(c):
                globals()["curves_mod"].refresh(c)
        except Exception as e:
            print(f"surfcore: update of curve {c.name!r} failed: {e!r}")
    built = []
    surftools.unused([o for o in changed + curves if o.name not in used and "sc_cos" not in o])
    lines = surftools.news([c.name for c in curves if c.name in used or "sc_cos" in c])     # (not those only reported: controls switched, put back at Esc)
    moved = lines + surftools.news([o.name for o in changed if o.name in used])
    if moved and not ended:
        history.changes(moved, changed + curves)      # (with Esc in the running tool it all goes back)
    if curves:
        names = [c.name for c in curves]
        try:
            built = surftools.update_builds_using([c.name for c in curves if c.name in lines and (c.name in used or "sc_cos" in c)])
        except Exception as e:
            print(f"surfcore: history of {names} failed: {e!r}")
        # (a rebuild can make its results anew, e.g. the pieces of a seam: those that changed as well are gone)
        changed, curves = [o for o in changed if _alive(o)], [c for c in curves if _alive(c)]
        try:                                  # construction planes whose centre lies on a curve go with it
            planeman.follow([c.name for c in curves if c.name in used])
        except Exception as e:
            print(f"surfcore: planes on curves failed: {e!r}")
    if changed:
        importing.invalidate_contacts()
        visualclip.invalidate()
        isoparms.invalidate([o.name for o in changed])
    if changed or others:
        dynsection.invalidate()               # (meshes are cut too)
    if changed or curves or others:
        xsections.invalidate([o.name for o in changed + curves] + others)
    try:                                      # Design Helper's lines follow the skin (worked out in a timer)
        designhelper.changed(scene, [o.name for o in changed] + others, depsgraph)
    except Exception as e:
        print(f"surfcore: design helper update failed: {e!r}")
    if changed:
        try:                                  # construction points on a surface go with it (Alias' SrfPoint)
            vecman.follow([o.name for o in changed])
        except Exception as e:
            print(f"surfcore: points on surfaces failed: {e!r}")
    if changed or curves or others:           # locators belong to their geometry (Alias)
        try:
            measure.update_locators(bpy.context, [o.name for o in changed + curves] + others)
        except Exception as e:
            print(f"surfcore: locator update failed: {e!r}")
        try:
            devmap.changed([o.name for o in changed] + others)       # the deviation map follows its sets
        except Exception as e:
            print(f"surfcore: deviation map update failed: {e!r}")
    try:                                      # so does Contact Analysis (a deleted object changes the picture too)
        contact.changed([o.name for o in changed] + others)
    except Exception as e:
        print(f"surfcore: contact analysis update failed: {e!r}")
    try:                                      # the Deviation Table shows the picked locator, measured again just now
        devtable.follow(bpy.context)
    except Exception as e:
        print(f"surfcore: deviation table update failed: {e!r}")
    if lattices and not history.suspended(scene):      # Lattice Rig (engaged): the targets follow the lattice
        _busy = True
        try:
            latticerig.on_lattice_changed(lattices)
        finally:
            _busy = False
    if (changed or curves or others) and not history.suspended(scene):     # Transformer Rig: the targets follow moved modifiers (points too)
        _busy = True
        try:
            transformerrig.on_changed([o.name for o in changed + curves] + others)
        except Exception as e:
            print(f"surfcore: transformer rig update failed: {e!r}")
        finally:
            _busy = False
    if planes and not history.suspended(scene):      # Blend Curve Planarize: the locked blends follow the plane
        _busy = True
        try:
            follow(update_blends_from(planes), [], names_in_use())
        except Exception as e:
            print(f"surfcore: blend plane update failed: {e!r}")
        finally:
            _busy = False
    cages = [o.name for o in updated if subdalign.KEY in o]
    if cages and bpy.context.mode != 'EDIT_MESH':        # Subdiv Align Curve / Surface: a changed cage keeps to its targets
        _busy = True
        try:
            follow_built(subdalign.lead([n for n in cages if not history.defer(n)]), names_in_use())
        except Exception as e:
            print(f"surfcore: border of {cages} failed: {e!r}")
        finally:
            _busy = False
    if others and bpy.context.mode != 'EDIT_MESH' and not history.suspended(scene):
        try:                                  # Mesh Collar / Fit Scan follow their meshes (history)
            meshes = surftools.mesh_inputs_used(others)      # (not `used`: the surfaces below need that one)
        except Exception as e:
            meshes = ()
            print(f"surfcore: mesh input lookup failed: {e!r}")
        if meshes:
            _busy = True
            try:
                follow_built(surftools.update_builds_using(sorted(meshes)), names_in_use())
            except Exception as e:
                print(f"surfcore: update of the builds using {sorted(meshes)} failed: {e!r}")
            finally:
                _busy = False
    if not changed and not curves:
        return
    _busy = True
    try:
        # the curves' builds were made above: what follows those, and the blends
        quiet = refresh_quiet(changed, used)
        follow([c.name for c in curves if c.name in lines], [ob.name for ob in changed if ob.name not in quiet], used, built)
        if moved:
            history.gone_back()
    finally:
        _busy = False


def follow(curves, surfaces, used, built=()):
    """Everything that depends on the changed curves and surfaces (names), in rounds, as one kind can lead to another: the
    surfaces' Align slaves, blend and corner surfaces, the curves' blends, then what was built from any of these (history);
    the next round starts from what was built. `used`: names_in_use; `built`: what was built from the curves already.
    (Things that depend on each other in a ring stop after three times.)"""
    surfaces, first, seen = list(dict.fromkeys(surfaces)), True, {}

    def again(n):
        seen[n] = seen.get(n, 0) + 1
        return seen[n] <= 3
    for _ in range(16):
        touched = []
        for n in surfaces:
            try:
                if first or n in used or LINK_KEY in object_named(n):
                    refresh(object_named(n), used=used, touched=touched)
            except Exception as e:
                print(f"surfcore: update of {n!r} failed: {e!r}")
        curves = [n for n in curves if n in used]
        if history.suspended():                # Suspend Rebuilds: the blends wait for Resume Rebuilds
            for n in curves:
                history.defer(n)
        else:
            for n in curves:
                for s in _slaves_of(n) if _may_use(used, LINK_KEY, n) else ():       # (surfaces aligned to a curve)
                    refresh(s, 1, used, touched)
            touched += update_blends_from(curves)
        names = surftools.news([n for n in dict.fromkeys((surfaces if first else []) + touched) if n in used])
        names = [n for n in names if again(n)]
        try:                                   # offsets, fillets, flanges ... follow
            built = list(built) + surftools.update_builds_using(names) if names else list(built)
        except Exception as e:
            print(f"surfcore: history of {names} failed: {e!r}")
        # (a built surface with a live Align is aligned again, also when nothing is built from it: it lost that until 2026-12-26)
        obs = [o for n in dict.fromkeys(built) if (o := object_named(n)) is not None and (n in used or LINK_KEY in o) and again("> " + n)]
        surfaces, curves = [o.name for o in obs if is_surface(o)], [o.name for o in obs if o is not None and is_curve(o)]
        first, built = False, ()
        if not surfaces and not curves:
            return


def follow_built(built, used):
    """What follows the objects `built` from history (names)."""
    follow([], [], used, built)


def update_blends_from(names):
    """Rebuild the blend surfaces using the curves `names` (and the blends using those, in turn); the names of the blends."""
    todo = list(names)
    done, blends = set(), with_keys((BLEND_KEY,)) if todo else ()
    while todo:
        name = todo.pop()
        try:
            users = _blends_using(name, blends)
        except Exception as e:
            print(f"surfcore: blend lookup for {name!r} failed: {e!r}")
            continue
        for bl in users:
            if bl.name in done or history.held(bl):
                continue
            made = bl.get(BLEND_MADE_KEY)
            if made and made == _made_now(bl):      # touched, not changed (an undo brought input and blend back)
                continue
            done.add(bl.name)
            try:
                make_or_update_blend(bl, json.loads(bl[BLEND_KEY]))
            except Exception as e:
                bl[REPORT_KEY] = f"Blend failed: {e}"
                if BLEND_MADE_KEY in bl:        # so that it is built again when the inputs come back
                    del bl[BLEND_MADE_KEY]
            todo.append(bl.name)
    return list(done)


# --------------------------------------------------------------------------- comb overlay

_comb_cache = {}
_draw_handle = None


def _comb_lines(ob, scene):
    key = ob.name
    if key in _comb_cache:
        return _comb_cache[key]
    surf = surface_tuple(ob, world=True)
    lines = []
    dirs = {"V": ["v"], "U": ["u"], "BOTH": ["u", "v"]}[scene.surfcore_comb_dir]
    for d in dirs:                                       # (Samples at its default: 48 on surfaces, as before there was Samples)
        for iso in sc.iso_combs(surf, d, scene.surfcore_comb_count,
                                scene.surfcore_comb_samples if scene.surfcore_comb_samples != 40 else 48, scene.surfcore_comb_scale):
            for k, (p, t) in enumerate(iso):
                lines += [p, t]
                if k:
                    lines += [iso[k - 1][1], t]
    _comb_cache[key] = lines
    return lines


def draw_combs():
    scene = bpy.context.scene
    if not getattr(scene, "surfcore_combs", False):
        return
    coords = []
    for ob in scene.objects:
        if is_surface(ob) and ob.visible_get():
            try:
                coords += _comb_lines(ob, scene)
            except ValueError:
                pass
    shown = set()
    for ob in scene.objects:
        if BLEND_KEY in ob and ob.visible_get():
            link = json.loads(ob[BLEND_KEY])
            shown.update([ob.name, link["a"], link["b"]])
    for name in shown:
        ob = scene.objects.get(name)
        if ob is None or not is_curve(ob):
            continue
        if name not in _comb_cache:
            lines = []
            try:
                for seg in curve_segments_world(ob):
                    teeth = sc.curvature_comb(seg, scene.surfcore_comb_samples, scene.surfcore_comb_scale)
                    for k, (p, t) in enumerate(teeth):
                        lines += [p, t]
                        if k:
                            lines += [teeth[k - 1][1], t]
            except ValueError:
                pass
            _comb_cache[name] = lines
        coords += _comb_cache[name]
    if not coords:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINES', {"pos": coords})
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.0)
    shader.uniform_float("color", (1.0, 0.45, 0.1, 0.9))
    batch.draw(shader)
    gpu.state.blend_set('NONE')


def _comb_scale_changed(self, context):
    xsections.global_combs(self, "curv_scale", self.surfcore_comb_scale)
    _invalidate_combs(self, context)


def _comb_samples_changed(self, context):
    xsections.global_combs(self, "curv_samples", self.surfcore_comb_samples)
    _invalidate_combs(self, context)


def _invalidate_combs(self, context):
    _comb_cache.clear()
    for area in context.screen.areas if context.screen else []:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# Alias' diagnostic shades: one at a time. A new shade adds its switch here and its material to
# cadio.SURFCORE_MATERIALS.
DIAG_SHADES = ("surfcore_zebra", "surfcore_curv_eval", "surfcore_draft_eval", "surfcore_iso_eval",
               "surfcore_isoang_eval", "surfcore_tunnel", "surfcore_usertex", "surfcore_boxmode",
               "surfcore_orient", "surfcore_random_color", "surfcore_clay", "surfcore_devmap",
               "surfcore_contact")


def shades_off(scene, keep):
    """Switch every diagnostic shade but `keep` off (each one puts its view settings back)."""
    for p in DIAG_SHADES:
        if p != keep and getattr(scene, p, False):
            setattr(scene, p, False)


def _set_zebra(self, context):
    zebra = context.scene.surfcore_zebra
    if zebra:
        shades_off(context.scene, "surfcore_zebra")
    if zebra:
        zebra_shade.material(context.scene)
    zebra_shade.set_views(context.scene, zebra)
    for ob in context.scene.objects:
        if ob.get(DISPLAY_KEY) and ob.type == 'MESH':
            cadio.show_material(ob, cadio.display_material_for(ob, zebra))    # colour material back when off


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_add_patch(bpy.types.Operator):
    """Add a single-span Bezier patch with an editable control-point cage"""
    bl_idname = "surfcore.add_patch"
    bl_label = "Bezier Patch"
    bl_options = {'REGISTER', 'UNDO'}

    degree_u: IntProperty(name="Degree U", default=3, min=1, max=9)
    degree_v: IntProperty(name="Degree V", default=3, min=1, max=9)
    size_u: FloatProperty(name="Size U", default=2.0, min=0.001, unit='LENGTH')
    size_v: FloatProperty(name="Size V", default=2.0, min=0.001, unit='LENGTH')
    crown: FloatProperty(name="Crown", default=0.2, unit='LENGTH', description="Height of a gentle dome")

    def execute(self, context):
        nu, nv = self.degree_u + 1, self.degree_v + 1
        pts = []
        for i in range(nu):
            for j in range(nv):
                x = (i / (nu - 1) - 0.5) * self.size_u
                y = (j / (nv - 1) - 0.5) * self.size_v
                z = self.crown * (1 - (2 * x / self.size_u) ** 2) * (1 - (2 * y / self.size_v) ** 2)
                pts.append((x, y, z))
        s = sc.bezier_surface(nu, nv, pts)
        me = bpy.data.meshes.new("Patch")
        edges = [(i * nv + j, i * nv + j + 1) for i in range(nu) for j in range(nv - 1)] + \
                [(i * nv + j, (i + 1) * nv + j) for i in range(nu - 1) for j in range(nv)]
        me.from_pydata(pts, edges, [])
        ob = bpy.data.objects.new("Patch", me)
        context.collection.objects.link(ob)
        ob.location = context.scene.cursor.location
        ob[SURF_KEY] = json.dumps({"du": s[0], "dv": s[1], "ku": s[2], "kv": s[3], "nu": s[4], "nv": s[5]})
        ob[CV_KEY] = [c for p in pts for c in p]
        ob.show_in_front = True
        set_controls(ob, False)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        rebuild_display(ob)
        return {'FINISHED'}



class SURFCORE_OT_blend_curve(bpy.types.Operator):
    """Blend curve between the two selected curves, with G0-G2 continuity at each end"""
    bl_idname = "surfcore.blend_curve"
    bl_label = "Blend Curve"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}

    continuity_a: EnumProperty(name="Start continuity", items=LEVELS[:3], default="G2")
    continuity_b: EnumProperty(name="End continuity", items=LEVELS[:3], default="G2")
    shape: EnumProperty(name="Shape Type", items=[("RELAXED", "Relaxed", "Alias' default blend shape"),
                                                  ("TIGHT", "Tight", "Shorter tangents, a tighter turn (G2 at both ends, tangent scales 1)")],
                        default="RELAXED", description="Alias' Shape Type (for G2 at both ends with tangent scales 1)")
    degree: EnumProperty(name="Curve Degree", items=[("1", "1", "Degree 1: the straight line between the blend points"),
                                                     ("2", "2", "Degree 2, 3 spans (Alias' blend at degree 2: tangent only, G1)"),
                                                     ("3", "3", "Degree 3, 3 spans (Alias' Relaxed G2 blend at degree 3; other settings: the blend of the degree the continuities need)"),
                                                     ("5", "5", "Alias' default: degree 5 with G2 at both ends (lower continuities keep their own degree)"),
                                                     ("7", "7", "Degree 7 (Alias' Relaxed G2 blend at degree 7; other settings: the lower-degree blend raised)")],
                         default="5", description="Alias' Curve Degree")
    tangent_a: FloatProperty(name="Start tangent scale", default=1.0, min=0.05, max=20.0)
    tangent_b: FloatProperty(name="End tangent scale", default=1.0, min=0.05, max=20.0)
    live: BoolProperty(name="Keep live (history)", default=True)

    @classmethod
    def poll(cls, context):
        return len([o for o in context.selected_objects if is_curve(o) and BLEND_KEY not in o]) >= 2 or \
            len([o for o in context.selected_objects if is_curve(o)]) == 2

    def execute(self, context):
        curves = [o for o in context.selected_objects if is_curve(o)]
        if len(curves) != 2:
            self.report({'WARNING'}, f"{self.bl_label}: pick exactly two curves")
            return {'CANCELLED'}
        a, b = curves
        if context.active_object in curves and context.active_object is a:
            a, b = b, a  # the active curve is where the blend ends
        try:
            best = min(((ea, eb) for ea in ("start", "end") for eb in ("start", "end")),
                       key=lambda e: (curve_end_point(a, e[0]) - curve_end_point(b, e[1])).length)
            link = {"a": a.name, "end_a": best[0], "b": b.name, "end_b": best[1],
                    "la": self.continuity_a, "lb": self.continuity_b, "ta": self.tangent_a, "tb": self.tangent_b,
                    "shape": self.shape, "degree": int(self.degree)}
            global _busy
            _busy = True
            try:
                bl = make_or_update_blend(None, link)
            finally:
                _busy = False
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}
        if not self.live:
            del bl[BLEND_KEY]
        self.report({'INFO'}, f"Blend {a.name} {best[0]} -> {b.name} {best[1]}: {bl[REPORT_KEY]}")
        return {'FINISHED'}



BLEND_FLOW = [("EDGE", "Edge Align", "In line with the surfaces' own edges (Alias' default)"),
              ("CONNECT", "Connect Ends", "From end point to end point, toward each other"),
              ("DEFAULT", "Default", "At a right angle to the boundaries, where the shorter one ends")]


class SURFCORE_OT_blend_surface(bpy.types.Operator):
    """Blend surface between the closest edges of the two selected surfaces"""
    bl_idname = "surfcore.blend_surface"
    bl_label = "Blend Surface"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}

    continuity_a: EnumProperty(name="Continuity to first", items=LEVELS, default="G1",
                               description="Side 1 Continuity (Alias' Freeform Blend default: G1 Tangent)")
    continuity_b: EnumProperty(name="Continuity to active", items=LEVELS, default="G1",
                               description="Side 2 Continuity (Alias' Freeform Blend default: G1 Tangent)")
    edge_a: EnumProperty(name="First edge", items=EDGES, default="AUTO")
    edge_b: EnumProperty(name="Active edge", items=EDGES, default="AUTO")
    blend_control: EnumProperty(name="Blend Control", default="SHAPE", items=[
        ("SHAPE", "Shape", "Side 1 and Side 2 Shape set how tightly the blend fits into the corner (Alias' default)"),
        ("FORM_FACTOR", "Form Factor", "One value for both sides; needs the same continuity, G1 to G3, on both")])
    form_factor: FloatProperty(name="Form Factor", default=1.0, min=0.1, max=2.0,
                               description="Length of the innermost over the outermost CV arm across the blend, at both its ends; "
                                           "lower bends more sharply (Alias: 1.0)")
    tangent_a: FloatProperty(name="Side 1 Shape", default=1.0, min=0.05, max=20.0,
                             description="Above 1 tighter into the corner, below 1 rounder toward the edge (Alias: 1.0)")
    tangent_b: FloatProperty(name="Side 2 Shape", default=1.0, min=0.05, max=20.0,
                             description="Above 1 tighter into the corner, below 1 rounder toward the edge (Alias: 1.0)")
    flow_start: EnumProperty(name="Start", items=BLEND_FLOW, default="EDGE", description="How the blend's start edge meets the boundaries")
    flow_end: EnumProperty(name="End", items=BLEND_FLOW, default="EDGE", description="How the blend's end edge meets the boundaries")
    flow_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})     # ("": blends of v0.484.0 and older)
    modify_range: BoolProperty(name="Modify Range", default=False,
                               description="Use only a part of the boundaries (not with Edge Align at Start or End)")
    primary_start: FloatProperty(name="Primary Start", default=0.0, min=0.0, max=1.0, description="Start on side 1 (Alias: 0)")
    primary_end: FloatProperty(name="Primary End", default=1.0, min=0.0, max=1.0, description="End on side 1 (Alias: 1)")
    secondary_start: FloatProperty(name="Secondary Start", default=0.0, min=0.0, max=1.0, description="Start on side 2 (Alias: 0)")
    secondary_end: FloatProperty(name="Secondary End", default=1.0, min=0.0, max=1.0, description="End on side 2 (Alias: 1)")
    explicit_control: BoolProperty(name="Explicit Control", default=False, description="Set the degree along the blend (Alias: off)")
    u_degree: IntProperty(name="U Degree", default=5, min=2, max=9, description="Degree along the blend (Alias: 5)")
    max_spans: IntProperty(name="Max. Spans", default=100, min=1, max=100,
                           description="Most spans along the blend; the fewest that follow the boundaries are taken (Alias: 100)")
    live: BoolProperty(name="Keep live (history)", default=True)
    crown_mode: EnumProperty(name="Crown Mode", default="OFF", items=[
        ("OFF", "Off", "No crown (Alias' default)"),
        ("PROPORTIONAL", "Proportional", "G0 on both sides: crown height as a fraction of the width"),
        ("ABSOLUTE", "Absolute", "G0 on both sides: crown height as a length")])
    crown_proportional: FloatProperty(name="Crown Height", default=0.0, min=-1.0, max=1.0, precision=3,
                                      description="Proportional: the crown height as a fraction of the width "
                                                  "(Alias' default 0)")
    crown_absolute: FloatProperty(name="Crown Height", default=0.0, unit='LENGTH',
                                  description="Absolute: the crown height (Alias' default 0)")
    crown_flip: BoolProperty(name="Crown Flip", default=False, description="The crown on the other side")
    crown_shape: FloatProperty(name="Crown Shape", default=1.0, min=0.05, max=20.0,
                               description="1: one centre CV row (degree 2, Alias' default); otherwise degree 3 with "
                                           "two centre rows at Shape / 3 of the width from each edge (both in the middle from 1.5; Alias)")
    crown_position: FloatProperty(name="Crown Position", default=0.0, min=-1.0, max=1.0,
                                  description="Moves the crown from the middle (0, Alias' default) toward either edge "
                                              "(-1 .. 1: the middle at (1 + Position) / 2 of the width; Alias)")
    chain_select: BoolProperty(name="Chain Select", default=False,      # (Alias' mo_freeform_blend_pick_chain: off)
                               description="A picked edge brings the edges of other surfaces that go on into it tangentially: "
                                           "one blend for each pair of edges along the two sides (Alias: off)")

    @classmethod
    def poll(cls, context):
        return SURFCORE_OT_align.poll(context)

    def draw(self, context):
        lay = self.layout
        for p in ("continuity_a", "continuity_b", "edge_a", "edge_b", "blend_control") \
                + (("form_factor",) if self.blend_control == "FORM_FACTOR" else ("tangent_a", "tangent_b")) + ("flow_start", "flow_end"):
            lay.prop(self, p)
        if "EDGE" not in (self.flow_start, self.flow_end):
            lay.prop(self, "modify_range")
            if self.modify_range:
                for p in ("primary_start", "primary_end", "secondary_start", "secondary_end"):
                    lay.prop(self, p)
        lay.prop(self, "explicit_control")
        if self.explicit_control:
            lay.prop(self, "u_degree")
            lay.prop(self, "max_spans")
        lay.prop(self, "chain_select")
        lay.prop(self, "live")
        if self.continuity_a == self.continuity_b == "G0":
            from .surftools import draw_crown
            draw_crown(self, lay)

    def execute(self, context):
        surfs = [o for o in context.selected_objects if is_surface(o)]
        ends = trimedge.last_two(context, surfs)
        ea, eb = self.edge_a, self.edge_b
        if any(e for _n, e in ends):            # picked edges (Pick > Edge), also trim edges
            if len(ends) < 2:
                self.report({'INFO'}, "Blend Surface: pick two surfaces or two edges")
                return {'CANCELLED'}
            (a, pa), (b, pb) = ((bpy.data.objects[n], e) for n, e in ends)
            ea, eb = pa or ea, pb or eb
            edges.set_picked(context.scene, [])
        else:
            if len(surfs) < 2:
                self.report({'INFO'}, "Blend Surface: pick two surfaces or two edges")
                return {'CANCELLED'}
            b = context.active_object if context.active_object in surfs else next(o for o in reversed(prompts._picked_inputs(context)) if o in surfs)
            a = next(o for o in surfs if o != b)                # (a box pick leaves no active object, or one that is not picked)
        if "AUTO" in (ea, eb):
            ea, eb = trimedge.facing(a, b, ea, eb)
        link = {"a": a.name, "edge_a": ea, "b": b.name, "edge_b": eb, "la": self.continuity_a,
                "lb": self.continuity_b, "ta": self.tangent_a, "tb": self.tangent_b, "rule": "ALIAS2027C"}
        if self.continuity_a == self.continuity_b == "G0":
            from .surftools import crown_spec
            cr = crown_spec(self)
            if cr:
                link["crown"] = cr
        if (self.flow_start, self.flow_end) != ("EDGE", "EDGE"):
            link["flow"] = [self.flow_start, self.flow_end]
            if self.flow_rule:
                link["flow_rule"] = "ALIAS2027"
            link["narrow"] = True               # (near a surface's point: directions of unit length, freeform._Side.narrows)
        rng = [[round(self.primary_start, 6), round(self.primary_end, 6)], [round(self.secondary_start, 6), round(self.secondary_end, 6)]]
        if self.modify_range and "EDGE" not in (self.flow_start, self.flow_end) and rng != [[0.0, 1.0], [0.0, 1.0]]:
            link["range"] = rng
        if self.blend_control == "FORM_FACTOR":
            if self.continuity_a == self.continuity_b != "G0":
                link["form_factor"] = round(self.form_factor, 6)
            else:
                self.report({'INFO'}, "Freeform Blend: Form Factor needs the same continuity, G1 to G3, on both sides")
        if self.explicit_control:
            link["explicit"] = {"deg_u": self.u_degree, "max_spans": self.max_spans}
        pairs = [((a.name, ea), (b.name, eb))]
        if self.chain_select:
            from .freeform import paired_runs   # each side the run of tangent edges through the picked one
            try:
                pairs = paired_runs(context, a.name, ea, b.name, eb)
            except ValueError as e:
                pairs = str(e)
            if isinstance(pairs, str):
                self.report({'WARNING'}, f"Freeform Blend Chain Select: {pairs}")
                return {'CANCELLED'}
        if len(pairs) > 1 and any(trimedge.is_trim(e) for p in pairs for _n, e in p):
            link["run"] = True                  # (a run with trim edges: its pieces turn alike at the joints, freeform.run_joints)
        elif len(pairs) > 1:
            link["exact"] = "SAFE"              # (exact joints where they do not throw CVs far away, chainrun.meet_held)
        global _busy
        _busy = True
        made, apart, turn = [], 0, 0.0
        try:
            for (na, xa), (nb, xb) in pairs:
                made.append(make_or_update_sblend(None, {**link, "a": na, "edge_a": xa, "b": nb, "edge_b": xb}))
            if len(made) > 1:                   # Chain Select: neighbouring pieces made to meet exactly (gap 0, tangent)
                links = [json.loads(bl[SBLEND_KEY]) for bl in made]
                W = [_sblend_surface(l)[0] for l in links]
                size = max(float(np.ptp(np.array(S[6], dtype=np.float64), axis=0).max()) for S in W)
                if link.get("run"):
                    from .freeform import run_joints
                    joints, apart = run_joints(links, W)
                else:
                    joints = sblend_joints(W, 1e-4 * size)
                for i, e, k, f in joints:
                    links[i].setdefault("joint", []).append({"end": e, "their": f, "link": {**links[k], "joint": []}})
                    links[k].setdefault("joint", []).append({"end": f, "their": e, "link": {**links[i], "joint": []}})
                for bl, l in zip(made, links):
                    if l.get("joint"):
                        for j in l["joint"]:
                            j["link"].pop("joint", None)
                        make_or_update_sblend(bl, l)
                if joints:
                    from .freeform import joint_angle
                    turn = joint_angle([surface_tuple(bl, True) for bl in made], joints)
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            for bl in made:                     # (all or nothing)
                d = display_child(bl)
                if d is not None:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(bl)
            return {'CANCELLED'}
        finally:
            _busy = False
        if not self.live:
            for bl in made:
                del bl[SBLEND_KEY]
        bl = made[-1]
        if len(made) > 1:
            self.report({'INFO'}, f"Blend Surface: {len(made)} blends along the chains; {bl[REPORT_KEY]}"
                        + (f"; {apart} joint(s) not closed: the blends do not end together there, or their surfaces are not tangent to each other" if apart else "")
                        + (f"; the joints are tangent within {turn:.2g} degrees only" if turn > context.scene.surfcore_tol_angle else ""))
            return {'FINISHED'}
        self.report({'INFO'}, f"Blend Surface {a.name} {trimedge.label(ea)} -> {b.name} {trimedge.label(eb)}: {bl[REPORT_KEY]}")
        return {'FINISHED'}



class SURFCORE_OT_corner_fill(bpy.types.Operator):
    """Fill the three-sided hole between three blend surfaces with three degree-7 patches (G2 to the blends)"""
    bl_idname = "surfcore.corner_fill"
    bl_label = "Corner Fill (3-sided)"
    bl_options = {'REGISTER', 'UNDO'}

    live: BoolProperty(name="Keep live (history)", default=True)

    @classmethod
    def poll(cls, context):
        return len([o for o in context.selected_objects if is_surface(o)]) == 3

    def execute(self, context):
        blends = [o for o in context.selected_objects if is_surface(o)]
        global _busy
        _busy = True
        try:
            quads = make_or_update_corner([b.name for b in blends], None, blends[0].users_collection)
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}
        finally:
            _busy = False
        if not self.live:
            for q in quads:
                del q[CORNER_KEY]
        self.report({'INFO'}, "Corner fill: " + quads[0][REPORT_KEY])
        return {'FINISHED'}


class SURFCORE_OT_align(bpy.types.Operator):
    """Align (Alias Object Edit): the first picked curve or surface is changed at its end or edge so it meets
    the second (the master) with G0 to G3 continuity"""
    bl_idname = "surfcore.align"
    bl_label = "Align"
    bl_options = {'REGISTER', 'UNDO'}

    continuity: EnumProperty(name="Continuity", items=LEVELS, default="G0")   # Alias 2027 Align default
    alignment_type: EnumProperty(name="Alignment Type", items=ALIGN_TYPES, default="EDGE")
    vector: EnumProperty(name="Vector", items=ALIGN_VECTORS, default="VIEW")
    picked_vector: bpy.props.StringProperty(name="Picked Vector",
                                  description="Vector Picked: the name of a construction vector")
    no_cos: BoolProperty(name="No COS", default=False,
                         description="Project without creating a curve on surface on the master (Alias: off)")
    explicit_control: BoolProperty(name="Explicit Control", default=True,
                                   description="Keep the slave's degree and spans along the edge (Alias: on); off adds "
                                               "spans until the edge follows the master's")
    lock_position: BoolProperty(name="Lock Position Row", default=False,
                                description="The edge row stays where it is; only the rows behind it are aligned, as if the master "
                                            "had been moved to it")
    vector_constraint: BoolProperty(name="Vector", default=False,
                                    description="The aligned rows move only along the vector below; the edge row goes onto the "
                                                "master's edge")
    tangent_balance: BoolProperty(name="Tangent Balance", default=False,
                                  description="The same tangent factor along the whole edge, the one at its start, instead of every "
                                              "place keeping its own tangent length")
    blending: BoolProperty(name="Blending", default=False, description="More CV rows behind the aligned ones move along, less and less")
    blend_rows: IntProperty(name="Extra CV Rows", default=0, min=0, max=20, description="How many rows more move along")
    blend_factor: FloatProperty(name="Blend factor", default=1.0, min=0.0, max=1.0,
                                description="1: the movement runs out evenly over the extra rows; less: they follow more")
    partial: BoolProperty(name="Partial", default=False,
                          description="Only to the part of the master's edge that lies beside the slave; off: the slave's edge runs "
                                      "over the whole edge")
    use_influence: BoolProperty(name="Position Influence", default=True, description="Use the value below")
    influence: FloatProperty(name="Position Influence", default=0.0, min=0.0, max=1.0,
                             description="0: the CVs along the edge keep the slave's own spacing; 1: the master's parameters")
    start_mode: EnumProperty(name="Start", items=ALIGN_ENDS, default="AUTO")
    end_mode: EnumProperty(name="End", items=ALIGN_ENDS, default="AUTO")
    master_edge: EnumProperty(name="Master edge", items=MASTER_EDGES, default="AUTO")
    slave_edge: EnumProperty(name="Slave edge", items=EDGES, default="AUTO")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    tangent_scale: FloatProperty(name="Tangent scale", default=1.0, min=0.05, max=20.0,
                                 description="1.0 keeps the slave's own tangent length")
    live: BoolProperty(name="Create History", default=True,
                       description="Re-apply Align whenever the master (or a surface slave) changes")
    curve_type: EnumProperty(name="Alignment Type", items=curvealign.TYPES, default="UV")
    attach: FloatProperty(name="Attach Point", default=1.0, min=0.0, max=1.0, precision=4, options={'SKIP_SAVE'},
                          description="Where the curve meets the master: 0 its start, 1 its end; at first its point nearest to "
                                      "the curve's end, as in Alias")
    sc_ends: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    sc_master: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})       # what a curve was aligned to
    auto_detect: BoolProperty(name="Auto Detect", default=True,
                              description="Surfcore's own, not in Alias: one click near an edge (or a curve's end) looks for the best master beside it and shows "
                                          "the result. Tab: the next master, a click: another one, Enter: accept. Off: pick both, as in Alias")
    sc_auto: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})         # the edges the clicks chose (autoalign.py)
    sc_stored: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})       # options this run needed otherwise than stored
    META_KEEP = ("attach",)

    def sc_begin(self, context):
        autoalign.begin(self, context)

    def sc_clicked(self, context, event):
        return autoalign.clicked(self, context, event)

    def sc_step(self, context, event):
        return autoalign.step(self, context, event)

    def sc_ready(self, context):
        autoalign.by_hand(self, context)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        if not self.sc_inputs or prompts.waiting["tool"] == "surfcore.align":      # (of no use on a result)
            lay.prop(self, "auto_detect")
        lay.prop(self, "continuity", expand=True)
        surfs, edge = not self.sc_ends, self.alignment_type == "EDGE"
        if surfs:
            if edge:
                lay.prop(self, "lock_position")
            lay.prop(self, "alignment_type")
            if edge:
                row = lay.row()
                row.prop(self, "vector_constraint")
                sub = row.row()
                sub.enabled = not self.vector_constraint
                sub.prop(self, "tangent_balance")
                row = lay.row()
                row.prop(self, "blending")
                sub = row.row()
                sub.enabled = not self.lock_position
                sub.prop(self, "partial")
                lay.prop(self, "use_influence")
                if self.use_influence:
                    lay.prop(self, "influence", slider=True)
                if self.blending:
                    lay.prop(self, "blend_rows")
                    sub = lay.row()
                    sub.enabled = self.blend_rows > 0
                    sub.prop(self, "blend_factor", slider=True)
                if not self.vector_constraint:
                    row = lay.row()
                    row.prop(self, "start_mode")
                    row.prop(self, "end_mode")
            if not edge or self.vector_constraint:
                lay.prop(self, "vector")
                if self.vector == "PICKED":
                    lay.prop_search(self, "picked_vector", context.scene, "objects")
            if not edge:
                lay.prop(self, "no_cos")
        vector = self.sc_master == "SURFACE" or self.sc_master == "EDGE" and self.curve_type == "VECTOR"
        if self.sc_master == "EDGE":
            lay.prop(self, "curve_type")
        if vector:
            lay.prop(self, "vector")
            if self.vector == "PICKED":
                lay.prop_search(self, "picked_vector", context.scene, "objects")
        elif not surfs:
            lay.prop(self, "attach", slider=True)
        if not vector:
            lay.prop(self, "tangent_scale")
        lay.prop(self, "live")
        if surfs:                                # the edges (curves pick their ends by the pick)
            lay.prop(self, "explicit_control")
            if edge:
                lay.prop(self, "master_edge")
            lay.prop(self, "slave_edge")

    def execute(self, context):
        from . import curvealign
        from .curveedit import picked_curves
        auto = json.loads(self.sc_auto) if self.sc_auto else {}
        if "kind" in auto:                                      # what Auto Detect found, or the edge that was clicked
            return autoalign.again(self, context, auto)
        cs = picked_curves(context)
        got = curvealign.masters(context, cs)
        if got is not None:
            self.sc_master = "CURVE" if got[1] is not None else "EDGE" if got[3] else "SURFACE"
            return curvealign.run(self, context, *got)
        self.sc_ends = self.sc_master = ""
        surfs = [o for o in context.selected_objects if is_surface(o)]
        coss = [c for c in cs if "sc_cos" in c]
        if len(surfs) == 1 and len(coss) == 1:
            # Alias: a curve on surface as the master - the slave's edge goes onto it, continuous with its surface
            host = object_named(json.loads(coss[0]["sc_cos"]).get("surface", ""))
            if not is_surface(host) or host == surfs[0]:
                self.report({'WARNING'}, "Align: the curve on surface must lie on another surface")
                return {'CANCELLED'}
            se = self.slave_edge if self.slave_edge != "AUTO" else auto.get("se") or self._nearest_cos_edge(surfs[0], host, coss[0])
            return self._run_face(context, host, surfs[0], ("COS", 0, se), cos=coss[0].name)
        sel = [o for o in context.selected_objects if is_surface(o)]
        if len(sel) != 2:
            self.report({'INFO'}, "Align: pick two curves, two surfaces, or a curve and a surface edge or surface (the one to change first, then the master)")
            return {'CANCELLED'}
        if context.active_object not in sel:                    # (a box pick leaves the active object as it was)
            context.view_layer.objects.active = next(o for o in reversed(prompts._picked_inputs(context)) if o in sel)
        master = context.active_object
        slave = next(o for o in context.selected_objects if is_surface(o) and o != master)
        rv3d = getattr(context, "region_data", None)
        if rv3d is not None and not any(self.sc_view):
            v = rv3d.view_rotation.to_matrix().col[2]
            self.sc_view = (-v[0], -v[1], -v[2])
        if auto:                                                # (the click on the slave says its edge)
            return autoalign.run(self, context, {"kind": "EDGE", **auto}, slave, master)
        face = self._face_mode(master, slave)
        if face is not None:
            return self._run_face(context, master, slave, face)
        me, se = self.master_edge, self.slave_edge
        if me == "TRIM":
            me = "AUTO"
        if "AUTO" in (me, se):
            ame, ase = auto_edges(master, slave)
            me = ame if me == "AUTO" else me
            se = ase if se == "AUTO" else se
        return self._run_alias(context, master, slave, {"mode": "EDGE", "master_edge": me, "slave_edge": se})

    def _run_alias(self, context, master, slave, where):
        """Align by Alias' rule with the options, to a natural edge, a trim edge or a curve on surface (`where`)."""
        ends = [self.start_mode, self.end_mode]
        skew = [m == "SKEW" or m == "AUTO" and where["mode"] != "EDGE" for m in ends]
        tol = float(getattr(context.scene, "surfcore_tol_position", 1e-5))
        link = {"rule": "ALIAS", "master": master.name, **where, "level": self.continuity, "tangent_scale": self.tangent_scale,
                "ends": ends, "refine_tol": 0.0 if self.explicit_control else tol,
                "opts": {"influence": self.influence if self.use_influence else 0.0, "planes": True, "cubic": True, "steps": True,
                         "tangent_balance": self.tangent_balance,
                         "partial": self.partial and not self.lock_position, "lock_position": self.lock_position,
                         "blend_rows": self.blend_rows if self.blending else 0, "blend_factor": self.blend_factor,
                         "skew_start": skew[0], "skew_end": skew[1]}}
        if self.vector_constraint:
            if self.vector == "NORMAL":
                self.report({'WARNING'}, "Align: Vector Normal belongs to Alignment Type Project")
                return {'CANCELLED'}
            try:
                link.update(vector=self.vector, dir=list(self._vector_dir()), picked_vector=self.picked_vector)
            except ValueError as e:
                self.report({'WARNING'}, f"Align: {e}")
                return {'CANCELLED'}
        try:                                      # run again on its own result: from the slave as it was before
            old = json.loads(slave.get(LINK_KEY, "{}"))
        except ValueError:
            old = {}
        if all(old.get(x) == link.get(x) for x in ("rule", "master", "slave_edge", "mode")):
            link.update({x: old[x] for x in ("before", "made") if x in old})
        from .pointedge import tips_of
        if self.continuity != "G0" and where["slave_edge"] in [e for e, _p in tips_of(align_start(slave, dict(link)))]:
            self.report({'WARNING'}, f"Align: {where['slave_edge']} of {slave.name} comes together in a point: no edge that could be made tangent (G0 opens it)")
            return {'CANCELLED'}
        global _busy
        _busy = True
        try:
            betas, far, contact, gap = do_align_alias(slave, master, link)
            lv, text = check_alias(slave, master, link, context.scene)
            if self.live:
                slave[LINK_KEY] = json.dumps(link)
            elif LINK_KEY in slave:
                del slave[LINK_KEY]
            rebuild_display(slave)
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}
        finally:
            _busy = False
        at = {"TRIM": "the trim edge", "COS": f"the curve on surface {where.get('cos')}", "CURVE": "the curve"}.get(where["mode"], where["master_edge"])
        msg = f"Align {self.continuity} ({at} of {master.name} -> {where['slave_edge']}): {text}"
        if self.explicit_control and lv == "none":
            msg += "  [the slave's spans do not follow the edge; Explicit Control off adds spans]"
        if far:
            msg += "  [slave has too few rows: its far edge moved too]"
        self.report({'INFO'}, msg)
        return {'FINISHED'}

    def _face_mode(self, master, slave):
        """("PROJECT", slave edge) / ("TRIM", loop, slave edge), or None for a natural edge. With Auto, a trimmed
        master is aligned to its trim edge when that is nearer the slave than its natural edges (the natural
        edge there is trimmed away)."""
        se = self.slave_edge
        if self.alignment_type == "PROJECT":
            return ("PROJECT", 0, nearest_edge_to_surface(master, slave) if se == "AUTO" else se)
        if self.master_edge not in ("AUTO", "TRIM") or not master_trim_loops(master):
            return None
        t = nearest_trim(master, slave, se)
        if t is None:
            return None
        if self.master_edge == "TRIM":
            return ("TRIM", t[1], t[2])
        me, nse = auto_edges(master, slave)
        M, S = surface_tuple(master, True), surface_tuple(slave, True)
        d_nat = _mean_dist(_edge_points(S, nse if se == "AUTO" else se), _edge_points(M, me, 33))
        return ("TRIM", t[1], t[2]) if t[0] < 0.9 * d_nat - 1e-9 else None

    def _nearest_cos_edge(self, slave, host, cos_ob):
        M, S = surface_tuple(host, True), surface_tuple(slave, True)
        uv = [(float(q[0]), float(q[1])) for q in json.loads(cos_ob["sc_cos"])["uv"]]
        P = np.array(sc.surface_eval(M, _dense_loop(uv, 200))[0])
        return min(("U0", "U1", "V0", "V1"), key=lambda e: _mean_dist(_edge_points(S, e), P))

    def _vector_dir(self):
        """The projection direction: X / Y / Z, the view's, or a picked construction vector's (ValueError if none)."""
        if self.vector == "PICKED":
            from .curveedit import picked_vector_axis
            return picked_vector_axis(self.picked_vector)
        return align_vector(self.vector, self.sc_view if any(self.sc_view) else (0.0, 0.0, -1.0))

    def _run_face(self, context, master, slave, face, cos=""):
        if face[0] == "PROJECT" and self.vector == "PICKED":
            from .curveedit import picked_vector_axis
            try:
                picked_vector_axis(self.picked_vector)
            except ValueError as e:
                self.report({'WARNING'}, f"Align: {e}")
                return {'CANCELLED'}
        if face[0] != "PROJECT":
            return self._run_alias(context, master, slave, {"mode": face[0], "loop": face[1], "master_edge": face[0], "slave_edge": face[2],
                                                            "cos": cos})
        mode, loop, se = face
        tol = float(getattr(context.scene, "surfcore_tol_position", 1e-5))
        spec = {"master": master.name, "mode": mode, "loop": loop, "slave_edge": se, "master_edge": mode, "cos": cos,
                "level": self.continuity, "tangent_scale": self.tangent_scale, "vector": self.vector,
                "dir": list(self._vector_dir() if mode == "PROJECT" or self.vector != "PICKED" else (0.0, 0.0, -1.0)),
                "picked_vector": self.picked_vector,
                "refine_tol": 0.0 if self.explicit_control else tol}
        global _busy
        _busy = True
        try:
            moved, betas, far, contact, gap = do_align_face(slave, master, spec)
            lv, text = check_face(slave, master, se, context.scene)
            if self.live:
                slave[LINK_KEY] = json.dumps(spec)
            elif LINK_KEY in slave:
                del slave[LINK_KEY]
            rebuild_display(slave)
            made = None
            if mode == "PROJECT" and not self.no_cos and len(contact) >= 2:
                from .surfedit import _make_cos
                pts = sc.surface_eval(surface_tuple(master, True), [tuple(q) for q in contact])[0]
                made = _make_cos(context, f"{master.name} align", pts, contact, master)
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}
        finally:
            _busy = False
        where = "trim edge" if mode == "TRIM" else f"projected ({self.vector})"
        msg = f"Align {self.continuity} to the {where} of {master.name} ({se}): {text}" if mode != "COS" else f"Align {self.continuity} to the curve on surface {cos} on {master.name} ({se}): {text}"
        if self.explicit_control and gap > tol:
            msg += f"  [the slave's spans follow the curve within {gap:.1e}; Explicit Control off adds spans]"
        if far:
            msg += "  [slave has too few rows: its far edge moved too]"
        if made is not None:
            msg += f"  curve on surface {made.name}"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class SURFCORE_OT_check(bpy.types.Operator):
    """Measure continuity between the selected surface and the active surface"""
    bl_idname = "surfcore.check"
    bl_label = "Continuity Check"

    @classmethod
    def poll(cls, context):
        return SURFCORE_OT_align.poll(context)

    def execute(self, context):
        master = context.active_object
        slave = next(o for o in context.selected_objects if is_surface(o) and o != master)
        me, se = auto_edges(master, slave)
        lv, text = check(slave, master, me, se, context.scene)
        self.report({'INFO'}, f"{master.name} {me} / {slave.name} {se}: {text}")
        return {'FINISHED'}


class SURFCORE_OT_unlink(bpy.types.Operator):
    """Stop re-applying Align, Symmetric Modeling, Symmetry Plane Align or Soft Proportional Modification on the active object (its shape stays)"""
    bl_idname = "surfcore.unlink"
    bl_label = "Freeze (remove history)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return (is_surface(ob) and (LINK_KEY in ob or SBLEND_KEY in ob or CORNER_KEY in ob)) or \
            (ob is not None and (symmodel.KEY in ob or symmodel.ALIGN_KEY in ob or softmod.KEY in ob or rigrecord.KEY in ob or subdalign.KEY in ob))

    def execute(self, context):
        for k in (LINK_KEY, SBLEND_KEY, CORNER_KEY):
            if k in context.active_object:
                del context.active_object[k]
        symmodel.remove(context.active_object)
        softmod.drop(context.active_object)
        rigrecord.drop(context.active_object)
        subdalign.drop(context.active_object)
        return {'FINISHED'}


def mm_per_unit(scene):
    """Millimetres per Blender unit: Blender's internal length is metres times the scene's Unit Scale
    (Scene Properties > Units), also when the display system is Imperial or None."""
    from .units import mm_per_unit as _mm
    return _mm(scene)


# --------------------------------------------------------------------------- UI

def windows_row(layout, context):
    """Always at the very top of the sidebar: the Shader Library and the Variants panel, opened and closed (user request 2026-12-31: closed, nobody found them)."""
    wm = context.window_manager
    row = layout.row(align=True)
    row.operator("surfcore.shader_library", text="Shaders", icon='MATERIAL', depress=wm.surfcore_shader_panel)
    row.operator("surfcore.variants", text="Variants", icon='RADIOBUT_ON', depress=wm.surfcore_variants_panel)


class SURFCORE_PT_panel(bpy.types.Panel):
    bl_label = "Surfacing"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Surfacing"

    def draw(self, context):
        lay = self.layout
        windows_row(lay, context)
        surfacecheck.draw_control(lay, context)          # (a result, no options: also beside the options window)
        if not floatopts.shown(context):
            trimtool.draw_control(lay, context)      # the running tool's option window first (Alias)
            softmod.draw_control(lay, context)
            dynsection.draw_control(lay, context)
            dynmeasure.draw_control(lay, context)
            checkmodel.draw_control(lay, context)
            devmap.draw_control(lay, context)
            contact.draw_control(lay, context)
            meshtools.meshselect.draw_control(lay, context)
            latticerig.draw_control(lay, context)
            transformerrig.draw_control(lay, context)
        xsections.draw_control(lay, context)         # (windows of their own in Alias: they stay beside a tool's options)
        devtable.draw_control(lay, context)
        shaderlib.draw_control(lay, context)
        variants.draw_control(lay, context)
        designhelper.draw_control(lay, context)
        lay.label(text="Alias palette (tabs below)")
        ob = context.active_object
        if ob is not None and BLEND_KEY in ob:
            box = lay.box()
            box.label(text=ob.name, icon='CURVE_NCURVE')
            link = json.loads(ob[BLEND_KEY])
            box.label(text=f"Live blend {link['a']} ({link['la']}) to {link['b']} ({link['lb']})", icon='LINKED')
            if REPORT_KEY in ob:
                box.label(text=ob[REPORT_KEY])
        if is_surface(ob):
            box = lay.box()
            box.label(text=ob.name, icon='SURFACE_DATA')
            d = surf_def(ob)
            box.label(text=f"Degree {d['du']} x {d['dv']}, {d['nu']} x {d['nv']} CVs")
            if CORNER_KEY in ob:
                box.label(text="Live corner fill: " + ", ".join(json.loads(ob[CORNER_KEY])["blends"]), icon='LINKED')
            if SBLEND_KEY in ob:
                l2 = json.loads(ob[SBLEND_KEY])
                box.label(text=f"Live blend {l2['a']} ({l2['la']}) to {l2['b']} ({l2['lb']})", icon='LINKED')
            if LINK_KEY in ob:
                link = json.loads(ob[LINK_KEY])
                box.label(text=f"Live Align {link['level']} to {link['master']}", icon='LINKED')
            if REPORT_KEY in ob:
                box.label(text=ob[REPORT_KEY])
            if handchange.kept(ob):
                box.operator("surfcore.remove_hand_changes", icon='LOOP_BACK')
        row = lay.row(align=True)
        row.operator("surfcore.import_iges", text="Import IGES / STEP", icon='IMPORT')
        row.operator("surfcore.export_iges", text="Export IGES", icon='EXPORT')
        row.operator("surfcore.export_step", text="Export STEP", icon='EXPORT')



class SURFCORE_AP_prefs(bpy.types.AddonPreferences):
    bl_idname = __name__

    alias_pref_file: bpy.props.StringProperty(
        name="Alias preference file", subtype='FILE_PATH', default="",
        description="Your Alias 'User Profile.json'; empty = find it automatically")
    mm_set: bpy.props.StringProperty(
        name="Marking menu set", default="",
        description="Name of the marking-menu set in that file (e.g. Default_MMenus, modeling_MMenus); empty = the set of "
                    "the workspace in use in Alias")
    float_options: bpy.props.BoolProperty(
        name="Floating Tool Options", default=sys.platform == "win32",      # (only there it can be placed and sized)
        description="Show the options of the last Surfcore tool in a window of its own that floats over "
                    "Blender (as Alias' option windows) instead of the Adjust Last Operation panel")
    navigate: bpy.props.EnumProperty(
        name="Navigate", default="AZIMUTH_TWIST",
        items=[("AZIMUTH_TWIST", "Azimuth/Twist", "Alias' Mouse Button Mapping Azimuth/Twist: Shift+Alt+left turns "
                "about the view's own up axis, Shift+Alt+right twists (horizontal) and dollies (vertical)"),
               ("TUMBLE_ZOOM", "Tumble/Zoom", "Alias' Mouse Button Mapping Tumble/Zoom: Shift+Alt+left turns about "
                "world Z (the up axis stays up), Shift+Alt+right dollies both ways")],
        description="Mouse Button Mapping (Alias' Preferences > Navigation): what Shift+Alt+left and +right do")
    constrain_tumble: bpy.props.BoolProperty(
        name="Allow Axis Constrained Tumble", default=True,
        description="A Shift+Alt+left drag that begins level or upright turns the view about that one axis until the mouse goes clearly aside (Alias' "
                    "Preferences > Navigation > Constrained Tumble)")
    tumble_sensitivity: bpy.props.IntProperty(
        name="Constraint Sensitivity", default=3, min=1, max=10,
        description="Larger: the tumble is constrained to an axis more easily, and leaves it less easily (Alias' default 3)")
    dolly: bpy.props.EnumProperty(
        name="Dolly and Track", default="ALIAS",
        items=[("ALIAS", "Alias", "As Alias: equal steps however near the model is, by the distance at the last Look At (dolly: 0.4 % of "
                "it for each pixel, the view can go through the model; track: 1.5 times it over the whole view)"),
               ("SLOWING", "Slower near the model", "Not as Alias: the nearer the point looked at, the smaller the steps; the dolly never "
                "gets past that point, the track keeps that point's depth under the cursor")],
        description="How Shift+Alt+right (dolly) and Shift+Alt+middle (track) move the view")
    poi_mode: bpy.props.EnumProperty(
        name="Point of Interest", default="PERSISTENT",
        items=[("NONE", "None", "No point of interest: the view turns about the scene's origin, dolly and zoom go to the mouse"),
               ("DYNAMIC", "Dynamic", "Set by a Shift+Alt+click on geometry, not shown"),
               ("PERSISTENT", "Persistent", "Set by a Shift+Alt+click on geometry, shown while Shift+Alt are held (Alias' default)")],
        description="The point the view turns about (Alias' Preferences > Navigation)")
    poi_jack: bpy.props.BoolProperty(name="Show Point of Interest Jack", default=True,
                                     description="Off: the point is shown only when it is placed, not while the view turns")
    dolly_to_point: bpy.props.BoolProperty(name="Dolly to Point", default=True, description="The dolly goes to the point of interest")
    dolly_to_mouse: bpy.props.BoolProperty(name="Dolly to Mouse", default=False, description="The dolly goes to where the mouse is, else to the "
                                           "middle of the view; Dolly to Point goes first when the point is there")
    nonp_scaling_box: bpy.props.BoolProperty(
        name="Non Proportional Scaling Box", default=True,
        description="Set Non Proportional View (Alias' Preferences > Miscellaneous; off there): draw a box that then fills the view, each side "
                    "by its own scale. Off: a drag changes the two scales (left button both, middle horizontal, right vertical)")
    sens_move: bpy.props.FloatProperty(
        name="Move Sensitivity", default=1.0, min=0.1, soft_max=100.0, max=10000.0, precision=1,
        description="Mouse Sensitivity of Move: 1 = what is moved keeps up with the mouse, 10 = a tenth of it (Alias' presets in Transform CV: 1, 5, 10, 50), below 1 = faster. "
                    "Shift held during the drag: ten times finer")
    sens_rotate: bpy.props.FloatProperty(
        name="Rotate Sensitivity", default=1.0, min=0.1, soft_max=100.0, max=10000.0, precision=1,
        description="Mouse Sensitivity of Rotate: 1 = 0.1 degree per pixel, 10 = a tenth of it (Alias' presets in Transform CV: 1, 5, 10, 50), below 1 = faster. "
                    "Shift held during the drag: ten times finer")
    sens_scale: bpy.props.FloatProperty(
        name="Scale Sensitivity", default=1.0, min=0.1, soft_max=100.0, max=10000.0, precision=1,
        description="Mouse Sensitivity of Scale and Non-p Scale: 1 = Alias' rate, 10 = a tenth of it (Alias' presets in Transform CV: 1, 5, 10, 50), below 1 = faster. "
                    "Shift held during the drag: ten times finer")
    palette_columns: bpy.props.IntProperty(
        name="Palette columns", default=2, min=1, max=4,
        description="Tool buttons per row in the Surfacing palette (1 shows the full names)")
    float_rect: bpy.props.IntVectorProperty(
        name="Tool Options window", size=4, default=(0, 0, 0, 0), options={'HIDDEN'},
        description="Where the floating Tool Options window was last (screen x, y, width, height)")

    surface_phases: bpy.props.StringProperty(default="", options={'HIDDEN'}, description="Surface Checker: the user's phases (JSON)")

    def draw(self, context):
        self.layout.prop(self, "alias_pref_file")
        self.layout.prop(self, "mm_set")
        self.layout.prop(self, "float_options")
        self.layout.prop(self, "palette_columns")
        self.layout.prop(self, "navigate")
        self.layout.prop(self, "constrain_tumble")
        if self.constrain_tumble:
            self.layout.prop(self, "tumble_sensitivity")
        self.layout.prop(self, "dolly")
        self.layout.prop(self, "poi_mode")
        self.layout.prop(self, "poi_jack")
        self.layout.prop(self, "dolly_to_point")
        self.layout.prop(self, "dolly_to_mouse")
        self.layout.prop(self, "nonp_scaling_box")
        for name in ("sens_move", "sens_rotate", "sens_scale"):
            self.layout.prop(self, name)
        self.layout.operator("surfcore.mm_reload")
        mmedit.draw_editor(self.layout, context)


def menu_add(self, context):
    self.layout.operator("surfcore.add_patch", icon='SURFACE_NSURFACE', text="Bezier Patch (Surfcore)")


CLASSES = (SURFCORE_OT_add_patch, SURFCORE_OT_blend_curve, SURFCORE_OT_blend_surface, SURFCORE_OT_corner_fill, SURFCORE_OT_align, SURFCORE_OT_check, SURFCORE_OT_unlink,
           SURFCORE_PT_panel)


def register():
    global _draw_handle
    system.exchange_steps_aside()
    S = bpy.types.Scene
    S.surfcore_zebra = BoolProperty(name="Zebra stripes", default=False, update=_set_zebra,
                                    description="Diagnostic Shade > Horizontal/Vertical (Alias): reflected stripes, to judge the flow of highlights across surfaces (shown in Material Preview)")
    S.surfcore_combs = BoolProperty(name="Curvature combs", default=False, update=_invalidate_combs)
    S.surfcore_comb_dir = EnumProperty(name="Comb direction", items=[("V", "Along V", ""), ("U", "Along U", ""), ("BOTH", "Both", "")],
                                       default="V", update=_invalidate_combs)
    S.surfcore_comb_count = IntProperty(name="Iso-curves", default=9, min=1, max=64, update=_invalidate_combs)
    S.surfcore_comb_scale = FloatProperty(name="Comb scale", default=1.0, min=0.0, soft_max=100.0, update=_comb_scale_changed,
                                          description="Scales the length of the curvature combs, also on cross sections (but Lock Curvature)")
    S.surfcore_comb_samples = IntProperty(name="Samples", default=40, min=2, soft_max=200, max=2000, update=_comb_samples_changed,
                                          description="The number of quills on a curvature comb, also on cross sections (but Lock Curvature)")
    from .units import real_length_property
    S.surfcore_tol_position = real_length_property("surfcore_tol_position_m", 1e-5, name="Position", min=0.0, precision=5,
                                                   description="Position tolerance (Alias default 0.01 mm)")
    S.surfcore_tol_angle = FloatProperty(name="Tangent (deg)", default=0.1, min=0.0, precision=4,
                                         description="Tangent tolerance: angle between the normals (Alias default 0.1 deg)")
    S.surfcore_tol_curv = FloatProperty(name="Curvature (%)", default=10.0, min=0.0, precision=3,
                                        description="Curvature tolerance: |k1 - k2| / (|k1| + |k2|) across an edge "
                                                    "(Alias default 0.1, here 10 %)")
    for c in CLASSES:
        bpy.utils.register_class(prompts.prepare(c))
    bpy.utils.register_class(SURFCORE_AP_prefs)
    icons.register()
    picking.register()
    edges.register()
    units.register()
    curves.register()
    sketch.register()
    cos.register()
    blendedit.register()
    keypoints.register()
    measure.register()
    diagnose.register()
    cadio.register()
    meshfit.register()
    subdsurf.register()
    subdsettle.register()
    srfsubdiv.register()
    subdalign.register()
    panelgap.register()
    fflange.register()
    accelsurf.register()
    tuboffset.register()
    tubeman.register()
    draftman.register()
    stitchseam.register()
    filletradius.register()
    profileman.register()
    varoffman.register()
    twistman.register()
    bendman.register()
    conformman.register()
    latticerig.register()
    transformerrig.register()
    rigmask.register()
    conformrig.register()
    profileblend.register()
    shellbool.register()
    symfillet.register()
    ballcorner.register()
    cornerblend.register()
    fourpoint.register()
    editpoints.register()
    transformcv.register()
    softmod.register()
    handchange.register()
    place.register()
    refmove.register()
    arrays.register()
    meshtools.register()
    degree_ui.register()
    importing.register()
    bside.register()
    delpicked.register()
    surftools.register()
    curveedit.register()
    handles.register()
    surfedit.register()
    objoffset.register()
    featuremod.register()
    fdesign.register()
    fillsurface.register()
    featman.register()
    objeditor.register()
    objeditman.register()
    symmodel.register()
    trimtool.register()
    curveval.register()
    isophotes.register()
    isoangle.register()
    lighttunnel.register()
    layersymm.register()
    symmdisp.register()
    history.register()
    visualclip.register()
    dynsection.register()
    xsections.register()
    devtable.register()
    checkmodel.register()
    surfacecheck.register()
    devmap.register()
    shadeviews.register()
    contact.register()
    shaderlib.register()
    borders.register()
    isoparms.register()
    groups.register()
    variants.register()
    menutools.register()
    orient.register()
    unifyobject.register()
    designhelper.register()
    pendulumtool.register()
    lamptool.register()
    radartool.register()
    dynmeasure.register()
    construct.register()
    rigs.register()
    mmedit.register()
    mmalias.register()
    extendfree.register()
    gextrap.register()
    layers.register()
    subdivpick.register()
    isocurves.register()
    angdev.register()
    surfeval.register()
    usertexture.register()
    boxmode.register()
    zebra_shade.register()
    orientation.register()
    clayshade.register()
    occlusion.register()
    evaluate.register()
    palette.register()
    floatopts.register()
    prompts.register()
    navigate.register()
    nonprop.register()
    mmenus.register()
    repeattool.register()
    prompts.hook_tools()                    # choosing a tool ends the running one (Alias); after all registrations
    bpy.types.VIEW3D_MT_surface_add.append(menu_add)
    if on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(on_depsgraph_update)
    if before_depsgraph_update not in bpy.app.handlers.depsgraph_update_pre:
        bpy.app.handlers.depsgraph_update_pre.append(before_depsgraph_update)
    if _clear_display_cache not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_clear_display_cache)
    for hl in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        for h in [h for h in hl if getattr(h, "__name__", "") == "_after_undo"]:
            hl.remove(h)
        hl.append(_after_undo)
    _draw_handle = bpy.types.SpaceView3D.draw_handler_add(draw_combs, (), 'WINDOW', 'POST_VIEW')
    renames.register()
    keepsafe.register()
    borders.reset_warm()                    # a timer: bpy.data cannot be read in register()


def unregister():
    keepsafe.unregister()
    renames.unregister()
    edges.unregister()
    units.unregister()
    global _draw_handle
    if _draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle, 'WINDOW')
        _draw_handle = None
    if on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(on_depsgraph_update)
    if before_depsgraph_update in bpy.app.handlers.depsgraph_update_pre:
        bpy.app.handlers.depsgraph_update_pre.remove(before_depsgraph_update)
    for h in [h for h in bpy.app.handlers.load_post if getattr(h, "__name__", "") == "_clear_display_cache"]:
        bpy.app.handlers.load_post.remove(h)
    for hl in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        for h in [h for h in hl if getattr(h, "__name__", "") == "_after_undo"]:
            hl.remove(h)
    bpy.types.VIEW3D_MT_surface_add.remove(menu_add)
    repeattool.unregister()
    mmenus.unregister()
    nonprop.unregister()
    navigate.unregister()
    prompts.unregister()
    floatopts.unregister()
    palette.unregister()
    evaluate.unregister()
    occlusion.unregister()
    clayshade.unregister()
    orientation.unregister()
    zebra_shade.unregister()
    surfeval.unregister()
    angdev.unregister()
    isocurves.unregister()
    subdivpick.unregister()
    layers.unregister()
    gextrap.unregister()
    extendfree.unregister()
    mmalias.unregister()
    mmedit.unregister()
    rigs.unregister()
    construct.unregister()
    dynmeasure.unregister()
    radartool.unregister()
    lamptool.unregister()
    pendulumtool.unregister()
    designhelper.unregister()
    unifyobject.unregister()
    orient.unregister()
    menutools.unregister()
    variants.unregister()
    groups.unregister()
    isoparms.unregister()
    borders.unregister()
    visualclip.unregister()
    shaderlib.unregister()
    contact.unregister()
    shadeviews.unregister()
    devmap.unregister()
    surfacecheck.unregister()
    checkmodel.unregister()
    devtable.unregister()
    xsections.unregister()
    dynsection.unregister()
    history.unregister()
    symmdisp.unregister()
    symmodel.unregister()
    layersymm.unregister()
    boxmode.unregister()
    usertexture.unregister()
    lighttunnel.unregister()
    isoangle.unregister()
    isophotes.unregister()
    curveval.unregister()
    trimtool.unregister()
    objeditman.unregister()
    objeditor.unregister()
    featman.unregister()
    fillsurface.unregister()
    fdesign.unregister()
    featuremod.unregister()
    objoffset.unregister()
    surfedit.unregister()
    handles.unregister()
    curveedit.unregister()
    surftools.unregister()
    delpicked.unregister()
    bside.unregister()
    importing.unregister()
    degree_ui.unregister()
    meshtools.unregister()
    arrays.unregister()
    refmove.unregister()
    place.unregister()
    handchange.unregister()
    softmod.unregister()
    transformcv.unregister()
    editpoints.unregister()
    fourpoint.unregister()
    cornerblend.unregister()
    ballcorner.unregister()
    symfillet.unregister()
    shellbool.unregister()
    profileblend.unregister()
    conformrig.unregister()
    rigmask.unregister()
    transformerrig.unregister()
    latticerig.unregister()
    twistman.unregister()
    bendman.unregister()
    conformman.unregister()
    varoffman.unregister()
    profileman.unregister()
    filletradius.unregister()
    stitchseam.unregister()
    draftman.unregister()
    tubeman.unregister()
    tuboffset.unregister()
    accelsurf.unregister()
    fflange.unregister()
    panelgap.unregister()
    subdalign.unregister()
    srfsubdiv.unregister()
    subdsettle.unregister()
    subdsurf.unregister()
    meshfit.unregister()
    cadio.unregister()
    diagnose.unregister()
    measure.unregister()
    keypoints.unregister()
    blendedit.unregister()
    cos.unregister()
    sketch.unregister()
    curves.unregister()
    picking.unregister()
    icons.unregister()
    bpy.utils.unregister_class(SURFCORE_AP_prefs)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    S = bpy.types.Scene
    for p in ("surfcore_zebra", "surfcore_combs", "surfcore_comb_dir", "surfcore_comb_count", "surfcore_comb_scale", "surfcore_comb_samples",
              "surfcore_tol_position", "surfcore_tol_angle", "surfcore_tol_curv"):
        if hasattr(S, p):
            delattr(S, p)
