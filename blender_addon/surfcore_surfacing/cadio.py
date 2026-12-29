# SPDX-License-Identifier: GPL-3.0-or-later
"""CAD file exchange: colours, IGES export with structure, and objects of Surfcore Exchange (before v0.437.0: the Surfcore IGES add-on).

Colours (as the Surfcore IGES add-on): every IGES colour becomes a material, named by the file's
314 colour name, else the standard colour's name (Red, Blue ...), else "IGES r g b"; it goes on the
displayed surface. The cage remembers it (sc_color_material), so Zebra off brings it back.

File > Export > IGES (Surfcore): surfaces and curves of this add-on (trims included), objects of the
Surfcore IGES add-on, Blender's own NURBS / Poly / Bezier curves and NURBS surfaces. Structure, the
reverse of the import: each collection becomes an IGES level with its name (the scene collection
and Blender's default "Collection" are level 0; a layer keeps its level number), a parent empty a
402 group, the full object name a 406/15 name, the first material (else a non-white object colour)
a 314 colour with the material's name, a hidden object a blanked entity.

The Surfcore IGES add-on (import / export only) keeps its faces and curves as plain meshes with the
NURBS in sc_iges / sc_iges_curve. This add-on turns them into its own surfaces and curves as soon as
they appear (after an import with that add-on, or when a .blend file is opened), so they can be
picked and edited; name, layer, group, colour, material and visibility stay.
"""
import json
import re

import bpy
from bpy.app.handlers import persistent

from . import iges_write  # noqa: F401 - used by others
from .nametable import objects_by_name
from .stepfile import ExportSTEP
from .cadshare import (DEFAULT_COLLECTIONS, FILE_KEY, FOREIGN_CURVE, FOREIGN_CV, FOREIGN_SURF, FOREIGN_TRIM, LEVEL_KEY, ExportIGES,  # noqa: F401
                       _ensure_principled, _foreign_curve, _foreign_surface, _group_of, _level_of, _M, _native_curves, _native_surfaces,
                       _principled, _xform, collect_items, color_material, dense_loop, foreign_entries, groups_of, linear_to_srgb,
                       material_rgb, srgb_to_linear)

COLOR_MAT_KEY = "sc_color_material"     # on a surface cage: its colour material (display child)
PICTURED_KEY = "sc_pictured"            # on a display: a picture shows its mesh (symmdisp.py)
SURFCORE_MATERIALS = ("Surfcore Surface", "Surfcore Zebra", "Surfcore Isophotes", "Surfcore Iso Angle",
                      "Surfcore Light Tunnel", "Surfcore User Texture",
                      "Surfcore Curvature", "Surfcore Draft Angle", "Surfcore Orientation", "Surfcore Random Color",
                      "Surfcore Deviation", "Surfcore Contact")   # display and diagnostic-shade materials

# --------------------------------------------------------------------------- colours

def _displays(ob):
    from . import display_child               # not ob.children: it scans every object of the file
    d = display_child(ob)
    return [] if d is None else [d]


def apply_color(ob, rgb, name="", material=True, cache=None):
    """Colour an imported object: object colour (cage and display) and, for a surface, a material on
    the displayed surface (remembered on the cage for Zebra off)."""
    if rgb is None:
        return
    lin = tuple(srgb_to_linear(c) for c in rgb[:3])
    for o in [ob] + _displays(ob):
        o.color = (*lin, 1.0)
    if not material:
        return
    from . import display_child, is_surface
    if not is_surface(ob):
        return
    disp = display_child(ob)
    if disp is None or not len(disp.data.polygons):
        return
    mat = color_material(rgb, name, {} if cache is None else cache)
    set_display_material(ob, mat)


DIAG_SHADE_PROPS = ("surfcore_zebra", "surfcore_iso_eval", "surfcore_isoang_eval", "surfcore_tunnel",
                    "surfcore_usertex", "surfcore_orient", "surfcore_random_color", "surfcore_devmap",
                    "surfcore_draft_eval", "surfcore_contact")


def diagnostic_shade_on(scene):
    """A shade that replaces the displays' colour materials is on (Zebra, Isophotes ...)."""
    return any(getattr(scene, p, False) for p in DIAG_SHADE_PROPS)


def set_display_material(ob, mat):
    from . import display_child
    ob[COLOR_MAT_KEY] = mat.name
    disp = display_child(ob)
    if disp is None:
        return
    if diagnostic_shade_on(bpy.context.scene):  # Zebra / Isophotes on: it shows when they are switched off
        if len(disp.material_slots) and disp.material_slots[0].link == 'OBJECT' and len(disp.data.materials):
            disp.data.materials[0] = mat
        return
    show_material(disp, mat)


def _ours(m):
    """One of Surfcore's own materials (also under the name it got when it was appended from another file)?"""
    return re.sub(r"\.\d{3,}$", "", m.name) in SURFCORE_MATERIALS


def own_material(disp):
    """The material a display carries under a diagnostic shade, None for the plain surface material."""
    slots = disp.material_slots                 # (given or dropped in Blender while a shade is on: it took the shade's place on the object)
    if len(slots) and slots[0].link == 'OBJECT' and slots[0].material is not None and not _ours(slots[0].material):
        return slots[0].material
    m = disp.data.materials[0] if disp.type == 'MESH' and len(disp.data.materials) else None
    return m if m is not None and not _ours(m) else None


def show_material(disp, mat):
    """Draw a display with `mat`. A diagnostic shade is put on the object (its material slot linked to the object), the mesh keeps
    its own material: changing a mesh's materials walks every object of the file (2.6 ms at 60 000 objects, Blender 5.2: a
    shade took 83 s on 29 496 surfaces). The displays of pictures (symmdisp.py: a node group shows their mesh) carry the
    shade in the mesh."""
    if disp.library is not None or disp.data.library is not None:
        return                                  # (linked from another file: read only)
    mats, slots = disp.data.materials, disp.material_slots
    if len(slots) and slots[0].link == 'OBJECT' and slots[0].material is not None and not _ours(slots[0].material):
        mats[0] = slots[0].material             # the user's own on the object's slot: the shade takes that place
    own = mats[0] if len(mats) else None
    if own is not None and own != mat and mat.name in SURFCORE_MATERIALS[1:] and len(slots) and PICTURED_KEY not in disp:
        s = slots[0]
        if s.link != 'OBJECT' or s.material != mat:
            s.link = 'OBJECT'
            s.material = mat
        return
    if own is not None and mat.name in SURFCORE_MATERIALS[1:] and not _ours(own) and disp.parent is not None:
        if disp.parent.get(COLOR_MAT_KEY) != own.name:
            disp.parent[COLOR_MAT_KEY] = own.name                       # (the shade takes its place in the mesh: known by the surface only)
    for s in slots:
        if s.link == 'OBJECT':
            s.material = None
            s.link = 'DATA'
    if len(mats):
        if own != mat:
            mats[0] = mat
    else:
        mats.append(mat)


def shows(disp, *names):
    """Is the display drawn with one of the materials `names`?"""
    return any(s.material is not None and s.material.name in names for s in disp.material_slots)


def show_zebra(ob):
    """A display was made (again) while Zebra is on."""
    from . import display_child, surface_material
    disp = ob if ob.get("sc_display") else display_child(ob)
    if disp is not None and disp.type == 'MESH':
        show_material(disp, surface_material(True))


def display_material_for(disp, zebra):
    """The material a display child should show: Zebra, else its cage's colour material, else the
    plain Surfcore surface."""
    from . import surface_material
    if not zebra:                               # (its own first: the user may have given it another, or a new name, in Blender)
        m = own_material(disp)
        if m is not None:
            return m
    if not zebra and disp.parent is not None:
        m = bpy.data.materials.get(disp.parent.get(COLOR_MAT_KEY, ""))
        if m is not None:
            return m
    return surface_material(zebra)


def object_color(ob):
    """(rgb sRGB 0..1, name) for export, or None: the first own material (on the object or its
    displayed surface), else a non-white object colour. A surface's colour material (sc_color_material) comes
    first: while a diagnostic shade is on, the display carries the shade's material instead."""
    m = next((x for x in map(own_material, _displays(ob)) if x is not None), None) or bpy.data.materials.get(ob.get(COLOR_MAT_KEY, "") or "")
    if m is not None:
        return material_rgb(m), m.name
    for o in [ob] + _displays(ob):
        for slot in getattr(o, "material_slots", []):
            m = slot.material
            if m is not None and m.name not in SURFCORE_MATERIALS:
                return material_rgb(m), m.name
    col = tuple(ob.color)[:3]
    if any(abs(c - 1.0) > 1e-3 for c in col):
        return tuple(linear_to_srgb(c) for c in col), ""
    return None


# --------------------------------------------------------------------------- export: collecting

def _entries(ob):
    """What an object gives to an export (cadshare.collect_items)."""
    from . import is_surface, surface_tuple
    from . import curves as cm
    from .importing import TRIM_KEY
    if ob.get("sc_display") or ob.type == 'EMPTY' or ob.get("sc_symm_of"):
        return None                         # displayed surfaces, groups and symmetry pictures are not data
    if is_surface(ob):
        loops = json.loads(ob[TRIM_KEY])["loops"] if TRIM_KEY in ob else None
        return [("surface", surface_tuple(ob, world=True), loops)]
    if cm.is_sc_curve(ob):
        return [("curve", cm.curve_tuple(ob, world=True), None)] if len(cm.curve_def(ob).get("knots", [])) >= 2 else []
    return foreign_entries(ob)


def collect(objects, scene, structure=True):
    """(items for iges_write.write_iges(objects=...), skipped names, level names)."""
    return collect_items(objects, scene, structure, _entries, object_color, _collections_of(len(objects)))


def _collections_of(many):
    """A function giving an object's collections (not ob.users_collection: it copies every collection's objects)."""
    from . import collections_of
    if many < 100:
        return collections_of
    at = {}                                    # many objects: go through the collections once, not for every object
    for c in [*bpy.data.collections, *(s.collection for s in bpy.data.scenes)]:
        for o in c.objects:
            at.setdefault(o.as_pointer(), []).append(c)
    return lambda o: at.get(o.as_pointer(), [])


def _stored_entries(ob):
    """As _entries, a surface as it is stored on the object: ("stored", (its text, control points, trim text), None)."""
    from . import SURF_KEY, _mat, cage_array, is_surface
    from .importing import TRIM_KEY
    if ob.get("sc_display") or ob.get("sc_symm_of") or not is_surface(ob):
        return _entries(ob)
    m = _mat(ob)
    return [("stored", (ob[SURF_KEY], cage_array(ob) @ m[:3, :3].T + m[:3, 3], ob.get(TRIM_KEY)), None)]


class SURFCORE_OT_export_iges(ExportIGES, bpy.types.Operator):
    """Export IGES: NURBS surfaces (trimmed included) and curves, with layers, groups, names and colours"""
    bl_idname = "surfcore.export_iges"
    bl_label = "Export IGES"

    def _collect(self, objects, scene):
        return collect(objects, scene, self.structure)

    def execute(self, context):
        with objects_by_name(changes=True):     # each surface's display is looked up: one table, not a search each (3 s at 5000 surfaces)
            return super().execute(context)


class SURFCORE_OT_export_step(ExportSTEP, bpy.types.Operator):
    """Export STEP: NURBS surfaces (trimmed included), solids and curves, with groups in groups, layers, names and colours"""
    bl_idname = "surfcore.export_step"
    bl_label = "Export STEP"

    def _sources(self, objects, scene):
        return _stored_entries, object_color, _collections_of(len(objects))

    def execute(self, context):
        with objects_by_name(changes=True):
            return super().execute(context)


# --------------------------------------------------------------------------- objects of the Surfcore IGES add-on

def is_foreign(ob):
    return ob is not None and ob.type == 'MESH' and (FOREIGN_SURF in ob or FOREIGN_CURVE in ob) \
        and "sc_surface" not in ob and "sc_curve" not in ob


def adopt(context, ob):
    """Turn one object of the Surfcore IGES add-on into a Surfcore surface or curve (same name, layer,
    group, colour, material, visibility, pick state). Returns the new object."""
    from . import switches
    from . import create_cage, display_child, rebuild_display, to_local
    from . import curves as cm
    from .importing import TRIM_KEY, _parent
    name, colls, parent = ob.name, list(ob.users_collection), ob.parent
    try:
        hidden, picked = ob.hide_get(), ob.select_get()
    except RuntimeError:
        hidden = picked = False
    color = tuple(ob.color)
    mats = [s.material for s in ob.material_slots if s.material is not None and s.material.name not in SURFCORE_MATERIALS]
    surface = FOREIGN_SURF in ob
    opposite = bool(ob.get("sc_opposite"))
    geom = _foreign_surface(ob) if surface else _foreign_curve(ob)
    old_mesh = ob.data
    state = {k: ob[k] for k in (switches.CHILD, switches.OFF) if k in ob}       # (a version of a switch, or in one that is not shown)
    ob.name = name + " (IGES)"
    if surface:
        srf, loops = geom
        new = create_cage(name, srf, colls)
        if loops:
            new[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p[:2])) for p in lp] for lp in loops]})
        rebuild_display(new)
    else:
        deg, knots, pts, w = geom
        new = cm.new_curve_object(context, name, "IMPORT", pts[0])
        for c in list(new.users_collection):
            c.objects.unlink(new)
        for c in colls:
            c.objects.link(new)
        cm.write_curve(new, (deg, list(knots), to_local(new, pts), w), controls=False)
        cm.rebuild_display(new)
    bpy.data.objects.remove(ob)
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    new.name = name
    from . import fresh_displays
    fresh_displays.add(new.name)                # built just now: the next depsgraph update leaves it
    if parent is not None:
        _parent(new, parent)
    if switches.CHILD in state:
        new[switches.CHILD] = state[switches.CHILD]
    for o in [new] + _displays(new):
        o.color = color
        if switches.OFF in state:
            o[switches.OFF] = state[switches.OFF]
            o.hide_render = True
    if surface and mats:
        set_display_material(new, mats[0])
    if surface and opposite:
        from . import visual
        visual.set_opposite(new, True)
    if hidden:
        for o in [new] + _displays(new):
            try:
                o.hide_set(True)
            except RuntimeError:
                pass
    if picked:
        try:
            new.select_set(True)
            d = display_child(new) if surface else None
            if d is not None:
                d.select_set(True)
        except RuntimeError:
            pass
    return new


_pending = [False]
ADOPT_STEP = 0.5          # seconds of work per timer step; Blender redraws and takes input in between
_progress = {"done": 0, "total": 0}


def _status(win, text):
    try:
        with bpy.context.temp_override(window=win):
            bpy.context.workspace.status_text_set(text)
    except (RuntimeError, AttributeError, ReferenceError) as e:    # no workspace (e.g. background mode)
        print(f"Surfcore: status text: {e!r}")


def _mark_modified(win):
    """An undo step marks the file as modified, so Blender asks to save it: saved, the converted objects
    load at once next time (otherwise every opening converts them again)."""
    try:
        area = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None)
        kw = {"window": win} if area is None else {"window": win, "area": area}
        with bpy.context.temp_override(**kw):
            bpy.ops.ed.undo_push(message="Surfcore: IGES objects converted")
    except (RuntimeError, AttributeError, ReferenceError) as e:
        print(f"Surfcore: could not mark the file as modified: {e!r}")


def _adopt_all():
    """Timer: adopt the objects of the Surfcore IGES add-on in the file, about ADOPT_STEP seconds of work
    per step so that Blender stays usable while a large model is converted (progress in the status bar)."""
    ctx = bpy.context
    wm = ctx.window_manager
    win = wm.windows[0] if wm and wm.windows else None
    obs = [o for o in bpy.data.objects if is_foreign(o)]
    if not obs:
        _pending[0] = False
        _progress.update(done=0, total=0)
        return None
    if _progress["total"] == 0:
        _progress["total"] = len(obs)
    import time
    t0, batch = time.time(), []
    try:
        while len(batch) < len(obs) and time.time() - t0 < ADOPT_STEP:
            chunk = obs[len(batch):len(batch) + 10]
            if win is not None:
                with ctx.temp_override(window=win):
                    _adopt_list(bpy.context, chunk)
            else:
                _adopt_list(ctx, chunk)
            batch += chunk
    except Exception as e:              # never break Blender over this
        print("Surfcore: taking over IGES objects failed:", repr(e))
        _pending[0] = False
        _progress.update(done=0, total=0)
        return None
    _progress["done"] += len(batch)
    if len(obs) > len(batch):
        if win is not None:
            _status(win, f"Surfcore: converting IGES objects {_progress['done']} / {_progress['total']} ...")
        return 0.01
    total = _progress["total"]
    _pending[0] = False
    _progress.update(done=0, total=0)
    if win is not None:
        _status(win, None)
        _mark_modified(win)
    print(f"Surfcore: {total} objects of the Surfcore IGES add-on are now Surfcore surfaces / curves "
          "(save the file to keep them)")
    return None


def _adopt_list(context, obs):
    from . import remember_selection, sync_display_selection
    from . import importing
    was_active = context.view_layer.objects.active
    active_name = was_active.name if was_active is not None else None
    made = []
    for ob in obs:
        try:
            made.append(adopt(context, ob))
        except Exception as e:
            print(f"Surfcore: could not take over {ob.name!r}: {e!r}")
    if active_name and active_name in bpy.data.objects and active_name in context.view_layer.objects:
        context.view_layer.objects.active = bpy.data.objects[active_name]
    importing.invalidate_contacts()
    remember_selection(context.view_layer)
    sync_display_selection(context.view_layer)
    return made


def schedule_adopt():
    if not _pending[0]:
        _pending[0] = True
        bpy.app.timers.register(_adopt_all, first_interval=0.0)


@persistent
def _on_load(_dummy):
    # a conversion still running in the previous file ended with it (its timer is not persistent)
    _pending[0] = False
    _progress.update(done=0, total=0)
    if any(is_foreign(o) for o in bpy.data.objects):
        schedule_adopt()


def menu_export(self, context):
    self.layout.operator(SURFCORE_OT_export_iges.bl_idname, text="IGES (Surfcore, .igs/.iges)")
    self.layout.operator(SURFCORE_OT_export_step.bl_idname, text="STEP (Surfcore, .stp/.step)")


def register():
    bpy.utils.register_class(SURFCORE_OT_export_iges)
    bpy.utils.register_class(SURFCORE_OT_export_step)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    # objects already in the file (bpy.data is not readable while add-ons register): look a moment later
    bpy.app.timers.register(lambda: _on_load(None), first_interval=0.5)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    bpy.utils.unregister_class(SURFCORE_OT_export_step)
    bpy.utils.unregister_class(SURFCORE_OT_export_iges)
