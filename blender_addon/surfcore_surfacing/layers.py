# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' Layers menu (2027) on Blender's collections: a layer is a collection, a layer folder a collection holding
layers (marked sc_folder), the DefaultLayer the Scene Collection. The menu sits in the 3D View header ("Layers") and
in the Outliner's collection menu.

Commands (Alias' tool clips in quotes; what they do as recorded in Alias 2027.1, alias_check/LAYERS_2027.md):
  Assign Objects: the picked objects onto the current layer (the one new objects go to).
  Pick Objects: "Picks all objects on the currently selected layer or layers", added to what is picked; hidden layers give
  nothing. (Blender cannot pick objects of a Reference layer: they are counted in the message.)
  New Layer (becomes the current and the only picked one) / New Folder ("Creates an empty layer folder") / New Layer from
  Selected Objects / New Folder from Selected Layers: named L<n> / F<n> with the lowest free layer number (NUMBER_KEY; it
  stays when the layer is renamed), outside any folder.
  Duplicate Layer(s) and Contents: name#2 right after the original (Layer Bar; the Outliner has it at the end of the folder).
  Visibility Show / Hide.
  Symmetry (layersymm.py).
  State: Pickable ("normal"), Reference ("visible but not pickable ... snap to objects without picking them": the
  collection's Disable Selection, Blender snaps to it), Inactive ("templated": the objects are templated, as
  Surfcore's Template).
  Layer Colors: Random Layer / Folder Colors ("Randomly assigns colors to layers that do not already have color
  assigned": varied by the layer's name), Clear Layer / Folder Colors: Blender's collection colour tags; of the picked ones,
  with none picked of all. A folder's colour shows on the layers in it (Layer Bar).
  Merge Duplicate Layers ("Merges the contents of all duplicate layers into the original, then deletes the
  duplicate layers": name#2 and Blender's "Name.001"), Delete Unused Layers and Folders, Delete (the objects go to the
  DefaultLayer; a folder with its layers or only the folder), Delete Layer/Folder and content; each asks first.
  Select: Layers by Picked Objects ("selects all layers which contain picked objects"; the DefaultLayer always with them), All
  Layers, Layer Range (by name, number or range, by the layers' numbers); Toggle Unused Layers in Layer Bar.
The picked layers: in the Outliner, its selected collections; elsewhere those picked in the Layer Bar panel or by Select
(SELECT_KEY; a click there also makes the layer the current one). With none picked the commands do nothing, as in Alias.
"""
import json
import re
import zlib

import bpy
from bpy.props import EnumProperty, StringProperty

from .nametable import objects_by_name

FOLDER_KEY = "sc_folder"
SELECT_KEY = "sc_layer_selected"
NUMBER_KEY = "sc_layer_number"
AFTER_KEY = "sc_layer_after"       # a copy: the number of the layer it is listed after
DEFAULT = "__DEFAULT__"
NONE_PICKED = "pick a layer first (Layer Bar, Layers > Select, or the Outliner)"
STATE_KEY = "sc_layer_state"
STATES = [("PICKABLE", "Pickable", "Alias: makes the selected layers normal (pickable)"),
          ("REFERENCE", "Reference", "Alias: visible but not pickable; snapping still finds the objects"),
          ("INACTIVE", "Inactive", "Alias: templated (inactive)")]
COLOR_TAGS = ["COLOR_0%d" % i for i in range(1, 9)]


def is_folder(c):
    return bool(c.get(FOLDER_KEY))


def children_of(coll):
    """The layers and folders in `coll` in Alias' order: a copy right after its original."""
    kids = [c for c in coll.children if not c.name.startswith("Surfcore Symmetry")]
    if not any(AFTER_KEY in c for c in kids):
        return kids
    at = {layer_number(c): c for c in reversed(kids)}
    after = {}
    for c in kids:
        first = at.get(c[AFTER_KEY]) if AFTER_KEY in c else None
        if first is not None and first != c:
            after.setdefault(first.name, []).append(c)
    copies = {c.name for v in after.values() for c in v}
    out = []

    def put(c):
        out.append(c)
        for x in reversed(after.get(c.name, ())):
            put(x)
    for c in kids:
        if c.name not in copies:
            put(c)
    seen = {c.name for c in out}
    return out + [c for c in kids if c.name not in seen]


def all_layers(scene, folders=False):
    """Every collection under the scene (layers; folders too when asked), outermost first."""
    out = []

    def walk(c):
        for ch in children_of(c):
            if folders or not is_folder(ch):
                out.append(ch)
            walk(ch)
    walk(scene.collection)
    return out


def selected_layers(context):
    """The picked layers and folders (see the module's doc); the DefaultLayer is the Scene Collection."""
    ids = getattr(context, "selected_ids", None)
    if ids:
        cols = [i for i in ids if isinstance(i, bpy.types.Collection)]
        if cols:
            return cols
    sce = context.scene
    return [c for c in [sce.collection] + all_layers(sce, folders=True) if c.get(SELECT_KEY)]


def picked_layers(context):
    """The layers of the picked objects."""
    from .picking import layer_of
    cols = []
    for o in context.selected_objects:
        if o.get("sc_display") and o.parent is not None:
            o = o.parent
        c = layer_of(o)
        if c is not None and c not in cols:
            cols.append(c)
    return cols


def select_layers(scene, cols, extend=False):
    """Alias' picked layers: `cols` (added to them with extend)."""
    for c in [scene.collection] + all_layers(scene, folders=True):
        if c in cols:
            c[SELECT_KEY] = True
        elif not extend and SELECT_KEY in c:
            del c[SELECT_KEY]


def layer_number(coll):
    """The layer's number: the one it was given, else the one in its name (L<n>, F<n>; files of older versions), else None."""
    n = coll.get(NUMBER_KEY)
    if n is not None:
        return int(n)
    m = re.fullmatch(r"[LlFf](\d+)", coll.name)
    return int(m.group(1)) if m else None


def free_number():
    """The lowest layer number no layer or folder of the file has (the DefaultLayer is 0), L<n> and F<n> being free too."""
    used = {layer_number(c) for c in bpy.data.collections}
    n = 1
    while n in used or f"L{n}" in bpy.data.collections or f"F{n}" in bpy.data.collections:
        n += 1
    return n


def give_number(coll, n):
    """Number a new layer; a copy of an earlier layer that had this number is not listed after the new one."""
    for c in bpy.data.collections:
        if c.get(AFTER_KEY) == n:
            del c[AFTER_KEY]
    coll[NUMBER_KEY] = n


def number_layers(scene):
    """Give every layer and folder without a number the lowest free one (collections made by Blender, an import or an older
    version)."""
    used = {layer_number(c) for c in bpy.data.collections}
    n = 1
    for c in all_layers(scene, folders=True):
        if layer_number(c) is None:
            while n in used:
                n += 1
            c[NUMBER_KEY] = n
            used.add(n)


def layer_range(scene, text):
    """The layers and folders of Alias' Layer Range: a name, a number, or a range of them with a hyphen ("L100-L129", "2-4",
    "hood-L7"); a range goes by the layers' numbers. ValueError: not understood."""
    number_layers(scene)
    layers = all_layers(scene, folders=True)
    text = text.strip()

    def number(t):
        for c in layers:
            if c.name == t:
                return layer_number(c)
        m = re.fullmatch(r"[LlFf]?(\d+)", t)
        return int(m.group(1)) if m else None
    one = number(text)
    ends = (one, one) if one is not None else None
    for i, ch in enumerate(text):                       # (a name can have hyphens of its own)
        if ch == "-" and ends is None:
            a, b = number(text[:i].strip()), number(text[i + 1:].strip())
            if a is not None and b is not None:
                ends = sorted((a, b))
    if ends is None:
        raise ValueError("type a layer's name or number, or the first and the last one with a hyphen, as L1-L12")
    return [c for c in layers if ends[0] <= layer_number(c) <= ends[1]]


def _picked(context):
    out = []
    for o in context.selected_objects:
        if o.get("sc_display") and o.parent is not None:
            o = o.parent
        if o not in out:
            out.append(o)
    return out


def _parent_of(scene, coll):
    if coll.name in scene.collection.children:
        return scene.collection
    for c in bpy.data.collections:
        if coll.name in c.children:
            return c
    return scene.collection


def _family(ob):
    """An object and its display children (they share its layer)."""
    from . import with_display                 # not ob.children: it scans every object of the file
    return with_display(ob)


def on_inactive(coll):
    """Is the layer Inactive (templated), itself or through a folder around it?"""
    return any(c == coll or coll in c.children_recursive for c in bpy.data.collections if layer_state(c) == "INACTIVE")


def is_shell(coll):
    """A shell's collection (Shell Stitch, a file's B-rep): no layer; its faces name it."""
    return any(o.get("sc_shell") == coll.name for o in coll.objects)


def move_to_layer(obs, coll):
    from .picking import set_template
    now, was = on_inactive(coll), {}
    for ob in obs:
        for c in ob.users_collection:
            if c not in was:
                was[c] = on_inactive(c)
        if now or any(was[c] for c in ob.users_collection):      # the layer's state, not the object's own
            set_template(ob, now)
        for o in _family(ob):
            for c in list(o.users_collection):
                if c is not coll:
                    c.objects.unlink(o)
            if o.name not in coll.objects:
                coll.objects.link(o)


def _layer_collection(view_layer, coll):
    def find(lc):
        if lc.collection is coll:
            return lc
        for ch in lc.children:
            r = find(ch)
            if r is not None:
                return r
        return None
    return find(view_layer.layer_collection)


def alias_layer_name(folder=False):
    """Alias 2027.1's name for a new layer / folder: L<number> / F<number> with the lowest free layer number."""
    return ("F" if folder else "L") + str(free_number())


def new_layer(scene, name="Layer", parent=None, folder=False):
    n = free_number()                               # (before it is made: its name can be L<n> itself)
    c = bpy.data.collections.new(name)
    give_number(c, n)
    if folder:
        c[FOLDER_KEY] = True
    (parent or scene.collection).children.link(c)
    return c


_LC_FLAGS = ("exclude", "hide_viewport", "holdout", "indirect_only")


def move_collection(scene, coll, parent):
    """Put a layer or folder into `parent`; what is hidden in it stays hidden, the current layer stays the current one."""
    old = _parent_of(scene, coll)
    if old == parent:
        return
    keep = []

    def walk(vl, lc):
        keep.append((vl, lc.collection, [getattr(lc, k) for k in _LC_FLAGS]))
        for ch in lc.children:
            walk(vl, ch)
    active = [(vl, vl.active_layer_collection.collection) for vl in scene.view_layers]
    for vl in scene.view_layers:
        lc = _layer_collection(vl, coll)
        if lc is not None:
            walk(vl, lc)
    parent.children.link(coll)                          # first: an object in no collection loses its pick and hiding
    old.children.unlink(coll)
    for vl, c, flags in keep:
        lc = _layer_collection(vl, c)
        for k, v in zip(_LC_FLAGS, flags):
            if getattr(lc, k) != v:
                setattr(lc, k, v)
    for vl, c in active:
        if vl.active_layer_collection.collection != c:
            vl.active_layer_collection = _layer_collection(vl, c)


def set_state(scene, coll, state):
    from .picking import set_template
    coll[STATE_KEY] = state
    coll.hide_select = state == "REFERENCE"
    for ob in coll.all_objects:
        if ob.get("sc_display") or ob.get("sc_symm_of"):
            continue
        set_template(ob, state == "INACTIVE")
        if state != "PICKABLE":
            for o in _family(ob):
                o.select_set(False)


def layer_state(coll):
    return coll.get(STATE_KEY, "PICKABLE")


def copy_name(name):
    """Alias' name for a layer's copy: name#2, name#3 ... (the first free one)."""
    base, k = re.sub(r"#\d+$", "", name), 2
    while f"{base}#{k}" in bpy.data.collections:
        k += 1
    return f"{base}#{k}"


@objects_by_name(changes=True)
def duplicate_layer(scene, coll, parent=None):
    """A copy of the layer (or folder, with the layers in it) and its objects (surfaces with their displays, curves ...)."""
    from . import display_child
    from .surfedit import _alias_copy_name
    number = layer_number(coll)
    if number is None:
        number = coll[NUMBER_KEY] = free_number()
    new = bpy.data.collections.new(copy_name(coll.name))
    give_number(new, free_number())
    if parent is None:
        new[AFTER_KEY] = number
    for k in (FOLDER_KEY, STATE_KEY):
        if k in coll:
            new[k] = coll[k]
    new.color_tag = coll.color_tag
    new.hide_select = coll.hide_select              # (State Reference)
    (parent or _parent_of(scene, coll)).children.link(new)
    made = []
    for ch in children_of(coll):
        if ch != new:
            made += duplicate_layer(scene, ch, new)[1]
    inside = {o.as_pointer() for o in coll.objects}
    for ob in list(coll.objects):
        if ob.get("sc_display") and ob.parent is not None and ob.parent.as_pointer() in inside:
            continue                                # copied with its owner
        cp = ob.copy()
        cp.name = _alias_copy_name(ob.name)
        if ob.data is not None:
            cp.data = ob.data.copy()
        if cp.get("sc_shell") == coll.name:         # a shell's faces name their collection
            cp["sc_shell"] = new.name
        new.objects.link(cp)
        ch = display_child(ob)
        for ch in [ch] if ch is not None else [c for c in ob.children if c.get("sc_display")]:
            d = ch.copy()
            if ch.name.startswith(ob.name):         # (a display is found by its name)
                d.name = cp.name + ch.name[len(ob.name):]
            if ch.data is not None:
                d.data = ch.data.copy()
            d.parent = cp
            d.matrix_parent_inverse = ch.matrix_parent_inverse.copy()
            new.objects.link(d)
        made.append(cp)
    return new, made


def base_name(name):
    """The name without Alias' #2 and Blender's .001 endings."""
    return re.sub(r"(#\d+|\.\d{3})+$", "", name)


def merge_duplicates(scene, layers=None):
    """Merge every 'Name#2' and 'Name.001' layer into 'Name' and delete it, folders likewise, also across folders (only
    those in `layers` when given). Returns the number merged."""
    by = {c.name: c for c in all_layers(scene, folders=True)}
    only = None if layers is None else {c.name for c in layers}
    n = 0
    for name, c in list(by.items()):
        if only is not None and name not in only:
            continue
        orig = by.get(base_name(name))
        if orig is None or orig == c or is_folder(orig) != is_folder(c) or is_shell(c) or is_shell(orig) \
                or orig in c.children_recursive:
            continue
        move_to_layer([o for o in c.objects if not (o.get("sc_display") and o.parent is not None)], orig)
        for o in list(c.objects):                   # (displays whose owner was elsewhere)
            if o.name not in orig.objects:
                orig.objects.link(o)
            c.objects.unlink(o)
        for ch in list(c.children):
            move_collection(scene, ch, orig)
        del by[name]
        bpy.data.collections.remove(c)
        n += 1
    return n


def delete_unused(scene, layers=None):
    """Delete layers and folders with no objects (innermost first; only those in `layers` when given). Returns the
    number deleted."""
    names = None if layers is None else {c.name for c in layers}
    n = 0
    for c in reversed(all_layers(scene, folders=True)):     # (what is in a folder comes before it)
        if (names is None or c.name in names) and not c.objects and not c.children:
            bpy.data.collections.remove(c)
            n += 1
    return n


def delete_layer(scene, coll, contents=False, folders="ALL"):
    """Delete a layer: its objects to the DefaultLayer (Scene Collection), or with them (contents). A folder: with its
    layers, or only the folder (folders "ONLY": its layers move to where it was)."""
    from .layersymm import is_symmetric, symmetry_off
    from .picking import set_template
    all_of = contents or (is_folder(coll) and folders == "ALL")
    cols = [coll] + (list(coll.children_recursive) if all_of else [])
    for c in cols:
        if is_symmetric(c):
            symmetry_off(c)
    if contents:
        names = [o.name for o in coll.all_objects]
        for n in names:                             # (a display goes with its owner: removed already)
            ob = bpy.data.objects.get(n)
            if ob is not None:
                for o in _family(ob)[1:]:
                    bpy.data.objects.remove(o)
                bpy.data.objects.remove(ob)
    else:
        gone = {c.name for c in cols}
        kept = {o.as_pointer() for o in scene.collection.objects}
        kept |= {o.as_pointer() for c in bpy.data.collections if c.name not in gone for o in c.objects}
        for c in cols:
            inactive = on_inactive(c)
            for ob in list(c.objects):
                if ob.as_pointer() not in kept:
                    kept.add(ob.as_pointer())
                    if inactive and not ob.get("sc_display"):
                        set_template(ob, False)
                    scene.collection.objects.link(ob)
        if not all_of:
            for ch in list(coll.children):
                move_collection(scene, ch, _parent_of(scene, coll))
    for c in reversed(cols):
        bpy.data.collections.remove(c)


def random_colors(scene, folders=False, layers=None):
    """A colour tag for each layer (folder) without one, varied from layer to layer by its name (not random numbers:
    the same scene gives the same colours)."""
    n = 0
    for c in (layers if layers is not None else all_layers(scene, folders=True)):
        if is_folder(c) != folders or c.color_tag != 'NONE':
            continue
        c.color_tag = COLOR_TAGS[zlib.crc32(c.name.encode("utf-8")) % len(COLOR_TAGS)]
        n += 1
    return n


def clear_colors(scene, folders=False, layers=None):
    for c in (layers if layers is not None else all_layers(scene, folders=True)):
        if is_folder(c) == folders:
            c.color_tag = 'NONE'


# --------------------------------------------------------------------------- operators

def _remember(context):
    from . import remember_selection
    remember_selection(context.view_layer)


_items = []         # (Blender keeps no reference to the texts of a menu made by a function)


def _layer_items(self, context):
    _items[:] = [("__CURRENT__", "Current Layer", "The layer new objects go to"), (DEFAULT, "DefaultLayer", "The Scene Collection")]
    if context is not None:
        _items.extend((c.name, c.name, "") for c in all_layers(context.scene))
    return _items


def _outermost(cols):
    """Without the layers inside others of them."""
    inside = {x for c in cols for x in c.children_recursive}
    return [c for c in cols if c not in inside]


def _title(context, coll):
    return "DefaultLayer" if coll == context.scene.collection else coll.name


def _redraw(context):
    for area in context.screen.areas if context.screen else []:
        area.tag_redraw()


class SURFCORE_OT_layer_assign(bpy.types.Operator):
    """Assign Objects (Alias: Layers): the picked objects onto the current layer (the one new objects go to; a click in the
    Layer Bar makes a layer the current one)"""
    bl_idname = "surfcore.layer_assign"
    bl_label = "Assign Objects"
    bl_options = {'REGISTER', 'UNDO'}
    layer: EnumProperty(name="Layer", items=_layer_items, options={'SKIP_SAVE'})

    def execute(self, context):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Assign Objects: pick the objects first")
            return {'CANCELLED'}
        root = context.scene.collection
        if self.layer == "__CURRENT__":
            coll = context.view_layer.active_layer_collection.collection
        else:
            coll = root if self.layer == DEFAULT else bpy.data.collections.get(self.layer)
        if coll is None:
            return {'CANCELLED'}
        if is_folder(coll):
            self.report({'INFO'}, f"Assign Objects: {coll.name} is a folder; make a layer the current one (click it in the "
                                  "Layer Bar)")
            return {'CANCELLED'}
        move_to_layer(obs, coll)
        if coll != root and layer_state(coll) != "PICKABLE":
            for ob in obs:
                for o in _family(ob):
                    o.select_set(False)
            _remember(context)
        n = 0 if coll == root else layer_number(coll)
        self.report({'INFO'}, f'Objects assigned to "{_title(context, coll)}"' + ("" if n is None else f" number {n}"))
        return {'FINISHED'}


class SURFCORE_OT_layer_pick(bpy.types.Operator):
    """Pick Objects (Alias: Layers): "Picks all objects on the currently selected layer or layers", added to what is
    picked"""
    bl_idname = "surfcore.layer_pick"
    bl_label = "Pick Objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .picking import apply_pick, kind_of, on_reference_layer
        cols = selected_layers(context)
        if not cols:
            self.report({'INFO'}, "Pick Objects: " + NONE_PICKED)
            return {'CANCELLED'}
        obs, seen, hidden, reference = [], set(), False, 0
        for c in cols:
            root = c == context.scene.collection
            for o in c.objects if root else c.all_objects:
                if kind_of(o) is None or o.as_pointer() in seen:
                    continue
                seen.add(o.as_pointer())
                if on_reference_layer(o):
                    reference += 1
                elif o.visible_get():
                    obs.append(o)
                elif not o.hide_get() and not o.hide_viewport:
                    hidden = True                   # (by its layer)
        if obs:
            apply_pick(context, obs, "ADD")
        text = f"Pick Objects: {len(obs)} object(s)"
        if reference:
            text += f"; {reference} on Reference layers left (Blender cannot pick them)"
        if hidden:
            text += ". Objects on Invisible Layers were not picked"
        self.report({'WARNING' if hidden else 'INFO'}, text)
        return {'FINISHED'}


class SURFCORE_OT_layer_new(bpy.types.Operator):
    """New Layer / New Folder / New Layer from Selected Objects / New Folder from Selected Layers (Alias: Layers)"""
    bl_idname = "surfcore.layer_new"
    bl_label = "New Layer"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Kind", items=[("LAYER", "New Layer", ""), ("FOLDER", "New Folder", ""),
                                           ("FROM_OBJECTS", "New Layer from Selected Objects", ""),
                                           ("FROM_LAYERS", "New Folder from Selected Layers", "")])
    name: StringProperty(name="Name", default="", options={'SKIP_SAVE'})

    def execute(self, context):
        sc_ = context.scene
        folder = self.kind in ("FOLDER", "FROM_LAYERS")
        if self.kind == "FROM_OBJECTS":
            obs = _picked(context)
            if not obs:
                self.report({'INFO'}, "New Layer from Selected Objects: pick the objects first")
                return {'CANCELLED'}
        elif self.kind == "FROM_LAYERS":
            lays = _outermost([x for x in selected_layers(context) if x != sc_.collection])
            if not lays:
                self.report({'INFO'}, "New Folder from Selected Layers: " + NONE_PICKED)
                return {'CANCELLED'}
        c = new_layer(sc_, self.name or alias_layer_name(folder), folder=folder)
        if self.kind == "FROM_OBJECTS":
            move_to_layer(obs, c)
        elif self.kind == "FROM_LAYERS":
            for x in lays:
                move_collection(sc_, x, c)
        if not folder:                              # the current layer and the only picked one
            select_layers(sc_, [c])
            lc = _layer_collection(context.view_layer, c)
            if lc is not None:
                context.view_layer.active_layer_collection = lc
        _redraw(context)
        self.report({'INFO'}, f"{c.name} made")
        return {'FINISHED'}


class SURFCORE_OT_layer_duplicate(bpy.types.Operator):
    """Duplicate Layer(s) and Contents (Alias: Layers)"""
    bl_idname = "surfcore.layer_duplicate"
    bl_label = "Duplicate Layer(s) and Contents"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        cols = _outermost([c for c in selected_layers(context) if c != context.scene.collection])
        if not cols:
            self.report({'INFO'}, "Duplicate Layer(s) and Contents: " + NONE_PICKED)
            return {'CANCELLED'}
        n, both = 0, list(cols)
        for c in cols:
            new, made = duplicate_layer(context.scene, c)
            both.append(new)
            n += len(made)
        select_layers(context.scene, both)
        _redraw(context)
        self.report({'INFO'}, f"Duplicate Layer(s) and Contents: {n} object(s)")
        return {'FINISHED'}


class SURFCORE_OT_layer_visibility(bpy.types.Operator):
    """Show / Hide (Alias: Layers > Visibility): the selected layers' objects"""
    bl_idname = "surfcore.layer_visibility"
    bl_label = "Layer Visibility"
    bl_options = {'REGISTER', 'UNDO'}
    show: bpy.props.BoolProperty(name="Show", default=True)

    def execute(self, context):
        cols = [c for c in selected_layers(context) if c != context.scene.collection]
        if not cols:
            self.report({'INFO'}, "Layer Visibility: " + NONE_PICKED)
            return {'CANCELLED'}
        for c in cols:
            lc = _layer_collection(context.view_layer, c)
            if lc is not None and lc is not context.view_layer.layer_collection:
                lc.hide_viewport = not self.show
        return {'FINISHED'}


class SURFCORE_OT_layer_state(bpy.types.Operator):
    """State (Alias: Layers): Pickable (normal), Reference (visible, snapped to, not pickable), Inactive
    (templated)"""
    bl_idname = "surfcore.layer_state"
    bl_label = "Layer State"
    bl_options = {'REGISTER', 'UNDO'}
    state: EnumProperty(name="State", items=STATES, default="PICKABLE")

    def execute(self, context):
        lays = [c for c in selected_layers(context) if c != context.scene.collection]
        if not lays:
            self.report({'INFO'}, "Layer State: " + NONE_PICKED + "; the DefaultLayer has no state")
            return {'CANCELLED'}
        for c in lays:
            set_state(context.scene, c, self.state)
        _remember(context)
        self.report({'INFO'}, f"{', '.join(c.name for c in lays)}: {self.state.title()}")
        return {'FINISHED'}


class SURFCORE_OT_layer_colors(bpy.types.Operator):
    """Layer Colors (Alias: Layers): Random Layer / Folder Colors (only those without a colour), Clear Layer / Folder
    Colors, of the picked ones; with none picked of all (Blender: the collections' colour tags)"""
    bl_idname = "surfcore.layer_colors"
    bl_label = "Layer Colors"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[("RANDOM", "Random Layer Colors", ""),
                                               ("RANDOM_FOLDERS", "Random Folder Colors", ""),
                                               ("CLEAR", "Clear Layer Colors", ""),
                                               ("CLEAR_FOLDERS", "Clear Folder Colors", "")])

    def execute(self, context):
        folders = self.action.endswith("FOLDERS")
        cols = [c for c in selected_layers(context) if c != context.scene.collection and is_folder(c) == folders] or None
        if self.action.startswith("RANDOM"):
            n = random_colors(context.scene, folders, cols)
            self.report({'INFO'}, f"{n} {'folder' if folders else 'layer'}(s) coloured")
        else:
            clear_colors(context.scene, folders, cols)
        _redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_layer_cleanup(bpy.types.Operator):
    """Merge Duplicate Layers / Delete Unused Layers and Folders / Delete / Delete Layer/Folder and content (Alias:
    Layers); asks first"""
    bl_idname = "surfcore.layer_cleanup"
    bl_label = "Layer Delete"
    bl_options = {'REGISTER', 'UNDO'}
    ACTIONS = [("MERGE", "Merge Duplicate Layers", ""), ("UNUSED", "Delete Unused Layers and Folders", ""),
               ("DELETE", "Delete", ""), ("CONTENTS", "Delete Layer/Folder and content", "")]
    action: EnumProperty(name="Action", items=ACTIONS)
    folders: EnumProperty(name="Folders", items=[("ALL", "Folders and Layers", "The folder with its layers; the objects go to "
                                                                              "the DefaultLayer"),
                                                 ("ONLY", "Folders Only", "Only the folder; its layers stay")],
                          options={'SKIP_SAVE'})
    dont_ask: bpy.props.BoolProperty(name="Don't Ask Again", options={'SKIP_SAVE'},
                                     description="Delete layers without this question until Blender is closed")
    names: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})      # the layers asked about (JSON)

    def _layers(self, context):
        if self.names:
            return [c for c in map(bpy.data.collections.get, json.loads(self.names)) if c is not None]
        return [c for c in selected_layers(context) if c != context.scene.collection]

    def question(self, context):
        if self.action == "MERGE":
            return ["The duplicate named layers will be merged.", "For example, L10#2, L10#3, L10#4, will be merged to L10"]
        if self.action == "UNUSED":
            return ["Delete empty Layers and Folders?"]
        lays = self._layers(context)
        what = ", ".join(f'"{c.name}"' for c in lays[:6]) + (" ..." if len(lays) > 6 else "")
        if self.action == "CONTENTS":
            return ["Delete all folders, layers, and their contents?", what]
        if any(is_folder(c) for c in lays):
            return [f"Delete folder {what} and its layers, or only the folder?"]
        return [f"Delete layer {what} ?"]

    def invoke(self, context, event):
        if self.action in ("DELETE", "CONTENTS"):
            lays = self._layers(context)                        # (the Outliner's are not known in the dialog)
            self.names = json.dumps([c.name for c in lays]) if lays else ""
            quiet = self.action == "DELETE" and context.window_manager.surfcore_layer_delete_quiet
            if not lays or (quiet and not any(is_folder(c) for c in lays)):
                return self.execute(context)
        return context.window_manager.invoke_props_dialog(
            self, width=420, title={a: t for a, t, _d in self.ACTIONS}[self.action],
            confirm_text="Yes" if self.action == "UNUSED" else "OK")

    def draw(self, context):
        col = self.layout.column(align=True)
        for text in self.question(context):
            col.label(text=text)
        if self.action == "DELETE":
            if any(is_folder(c) for c in self._layers(context)):
                self.layout.row().prop(self, "folders", expand=True)
            else:
                self.layout.prop(self, "dont_ask")

    def execute(self, context):
        sc_ = context.scene
        if self.action == "MERGE":
            self.report({'INFO'}, f"Merge Duplicate Layers: {merge_duplicates(sc_)} merged")
        elif self.action == "UNUSED":
            self.report({'INFO'}, f"Delete Unused Layers and Folders: {delete_unused(sc_)} deleted")
        else:
            names = [c.name for c in self._layers(context)]
            if not names:
                self.report({'INFO'}, "Delete: " + NONE_PICKED + "; the DefaultLayer cannot be deleted")
                return {'CANCELLED'}
            if self.dont_ask:
                context.window_manager.surfcore_layer_delete_quiet = True
            for n in names:
                c = bpy.data.collections.get(n)         # (None: deleted with a folder around it)
                if c is not None:
                    delete_layer(sc_, c, contents=self.action == "CONTENTS", folders=self.folders)
            self.report({'INFO'}, f"{len(names)} layer(s) deleted")
        _remember(context)
        _redraw(context)
        return {'FINISHED'}


def bar_rows(context):
    """The Layer Bar's rows (layer or folder, depth, colour tag shown): all, or (Toggle Unused Layers in Layer Bar) those with
    objects. A folder's colour shows on the layers in it."""
    unused = context.scene.surfcore_layerbar_hide_unused

    def walk(c, depth, tag):
        rows = []
        for ch in children_of(c):
            own = ch.color_tag
            inner = walk(ch, depth + 1, own if is_folder(ch) and own != 'NONE' else tag)
            if inner or not unused or any(not o.get("sc_display") for o in ch.objects):
                rows.append((ch, depth, own if is_folder(ch) or tag == 'NONE' else tag))
                rows += inner
        return rows
    return walk(context.scene.collection, 0, 'NONE')


def bar_layers(context):
    return [c for c, _depth, _tag in bar_rows(context)]


class SURFCORE_OT_layer_select(bpy.types.Operator):
    """Pick layers (Alias: Layers > Select): the menu's layer commands work on the picked layers. Layers by Picked
    Objects: all layers with picked objects and the DefaultLayer; All Layers; Layer Range: by name, number or range
    (L100-L129). In the Layer Bar a click picks a layer and makes it the current one (for new objects), Shift or Ctrl adds"""
    bl_idname = "surfcore.layer_select"
    bl_label = "Select Layers"
    bl_options = {'REGISTER', 'UNDO'}
    what: EnumProperty(name="Select", items=[("PICKED", "Layers by Picked Objects", "All layers with picked objects"),
                                             ("ALL", "All Layers", "Every layer"),
                                             ("RANGE", "Layer Range", "From a first to a last layer"),
                                             ("ONE", "Layer", "One layer (the Layer Bar's click)")], default="ALL",
                       options={'SKIP_SAVE'})
    text: StringProperty(name="Layer Range", options={'SKIP_SAVE'},
                         description="A layer's name or number, or the first and the last one with a hyphen, as L100-L129 (a range "
                                     "goes by the layers' numbers)")
    layer: StringProperty(name="Layer", options={'HIDDEN', 'SKIP_SAVE'})
    extend: bpy.props.BoolProperty(name="Add", default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.what == "RANGE":
            return context.window_manager.invoke_props_dialog(self, title="Layer Range", width=420)
        self.extend = self.what == "ONE" and (event.shift or event.ctrl)
        return self.execute(context)

    def draw(self, context):
        if self.what == "RANGE":
            from .prompts import draw_typed
            self.layout.label(text="Select Layers by Name, Number or Range (eg. L123-L128):")
            draw_typed(self)

    def execute(self, context):
        sce = context.scene
        root = sce.collection
        if self.what == "RANGE":
            if not self.text.strip():
                return {'CANCELLED'}
            try:
                cols = layer_range(sce, self.text)
                if not cols:
                    raise ValueError(f"no layer {self.text}")
            except ValueError as e:
                self.report({'WARNING'}, f"Layer Range: {e}")
                return {'CANCELLED'}
        elif self.what == "ONE":
            c = root if self.layer == DEFAULT else bpy.data.collections.get(self.layer)
            if c is None:
                return {'CANCELLED'}
            if self.extend and c.get(SELECT_KEY):
                del c[SELECT_KEY]
                _redraw(context)
                return {'FINISHED'}
            cols = [c]
            lc = context.view_layer.layer_collection if c == root else _layer_collection(context.view_layer, c)
            if lc is not None and not lc.exclude and not self.extend and not is_folder(c):
                context.view_layer.active_layer_collection = lc
        else:                                       # Alias: the DefaultLayer always with them
            found = all_layers(sce, folders=True) if self.what == "ALL" else picked_layers(context)
            cols = [root] + [c for c in found if c != root]
        select_layers(sce, cols, self.extend)
        if self.what != "ONE":
            self.report({'INFO'}, f"{len(cols)} layer{'s' if len(cols) != 1 else ''} picked")
        _redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_layer_bar_view(bpy.types.Operator):
    """Toggle Unused Layers in Layer Bar (Alias: Layers): empty layers hidden or shown in the Layer Bar panel of the
    Surfacing sidebar"""
    bl_idname = "surfcore.layer_bar_view"
    bl_label = "Toggle Unused Layers in Layer Bar"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sce = context.scene
        sce.surfcore_layerbar_hide_unused = not sce.surfcore_layerbar_hide_unused
        self.report({'INFO'}, "Layer bar: unused layers " + ("hidden" if sce.surfcore_layerbar_hide_unused else "shown"))
        for area in context.screen.areas if context.screen else []:
            area.tag_redraw()
        return {'FINISHED'}


class SURFCORE_PT_layer_bar(bpy.types.Panel):
    """Alias' layer bar: the layers (as its view options pick them), their visibility and state"""
    bl_label = "Layer Bar"
    bl_idname = "SURFCORE_PT_layer_bar"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Surfacing"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 100

    def draw(self, context):
        lay = self.layout
        sce = context.scene
        row = lay.row(align=True)
        row.menu("SURFCORE_MT_layer_select", text="Select")
        row.prop(sce, "surfcore_layerbar_hide_unused", text="", icon='HIDE_ON' if sce.surfcore_layerbar_hide_unused
                 else 'HIDE_OFF')
        col = lay.column(align=True)
        active = context.view_layer.active_layer_collection.collection
        root = sce.collection
        for c, depth, tag in [(root, 0, 'NONE')] + bar_rows(context)[:200]:
            r = col.row(align=True)
            if depth:
                r.separator(factor=1.5 * depth)
            lc = None if c == root else _layer_collection(context.view_layer, c)
            if lc is not None:
                r.prop(lc, "hide_viewport", text="", emboss=False)
            else:
                r.label(text="", icon='BLANK1')
            st = "PICKABLE" if c == root else layer_state(c)
            op = r.operator("surfcore.layer_select", depress=bool(c.get(SELECT_KEY)),
                            text=_title(context, c) + ("" if st == "PICKABLE" else f"  ({st.title()})"),
                            icon='COLLECTION_' + tag if tag != 'NONE' else 'FILE_FOLDER' if is_folder(c) else 'OUTLINER_COLLECTION')
            op.what, op.layer = "ONE", DEFAULT if c == root else c.name
            r.label(text="", icon='GREASEPENCIL' if c == active else 'BLANK1')      # the current layer (of new objects)


class SURFCORE_MT_layer_select(bpy.types.Menu):
    """Alias' Layers > Select"""
    bl_label = "Select"
    bl_idname = "SURFCORE_MT_layer_select"

    def draw(self, context):
        self.layout.operator_context = 'INVOKE_DEFAULT'
        for what, text in (("PICKED", "Layers by Picked Objects"), ("ALL", "All Layers"), ("RANGE", "Layer Range")):
            self.layout.operator("surfcore.layer_select", text=text).what = what


class SURFCORE_MT_layers(bpy.types.Menu):
    """Alias' Layers menu"""
    bl_label = "Layers"
    bl_idname = "SURFCORE_MT_layers"

    def draw(self, context):
        lay = self.layout
        lay.operator("surfcore.layer_assign", text="Assign Objects")
        lay.operator("surfcore.layer_pick")
        lay.separator()
        for kind, text in (("LAYER", "New Layer"), ("FOLDER", "New Folder"),
                           ("FROM_OBJECTS", "New Layer from Selected Objects"),
                           ("FROM_LAYERS", "New Folder from Selected Layers")):
            lay.operator("surfcore.layer_new", text=text).kind = kind
        lay.operator("surfcore.layer_duplicate")
        lay.separator()
        lay.operator("surfcore.layer_visibility", text="Show").show = True
        lay.operator("surfcore.layer_visibility", text="Hide").show = False
        lay.menu("SURFCORE_MT_layer_symmetry", text="Symmetry")
        lay.prop(context.scene, "surfcore_symm_suspend")
        lay.operator_menu_enum("surfcore.layer_state", "state", text="State")
        lay.operator_menu_enum("surfcore.layer_colors", "action", text="Layer Colors")
        lay.menu("SURFCORE_MT_layer_select", text="Select")
        lay.operator("surfcore.layer_bar_view")
        lay.separator()
        for action, text in (("MERGE", "Merge Duplicate Layers"), ("UNUSED", "Delete Unused Layers and Folders"),
                             ("DELETE", "Delete"), ("CONTENTS", "Delete Layer/Folder and content")):
            lay.operator("surfcore.layer_cleanup", text=text).action = action


def _header_menu(self, context):
    if context.mode == 'OBJECT':
        self.layout.menu("SURFCORE_MT_layers")


def _outliner_menu(self, context):
    self.layout.separator()
    self.layout.menu("SURFCORE_MT_layers", text="Layers (Surfcore)")


CLASSES = (SURFCORE_OT_layer_assign, SURFCORE_OT_layer_pick, SURFCORE_OT_layer_new, SURFCORE_OT_layer_duplicate,
           SURFCORE_OT_layer_visibility, SURFCORE_OT_layer_state, SURFCORE_OT_layer_colors, SURFCORE_OT_layer_cleanup,
           SURFCORE_OT_layer_select, SURFCORE_OT_layer_bar_view, SURFCORE_PT_layer_bar, SURFCORE_MT_layer_select,
           SURFCORE_MT_layers)
BAR_PROPS = ("surfcore_layerbar_hide_unused",)


def register():
    S = bpy.types.Scene
    S.surfcore_layerbar_hide_unused = bpy.props.BoolProperty(
        name="Hide Unused Layers", default=False, description="Alias' Toggle Unused Layers in Layer Bar: empty layers "
                                                              "left out of the layer bar")
    bpy.types.WindowManager.surfcore_layer_delete_quiet = bpy.props.BoolProperty(
        name="Delete layers without asking", options={'SKIP_SAVE'},
        description="Don't Ask Again was ticked in the question of Layers > Delete")
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_editor_menus.append(_header_menu)
    bpy.types.OUTLINER_MT_collection.append(_outliner_menu)


def unregister():
    bpy.types.OUTLINER_MT_collection.remove(_outliner_menu)
    bpy.types.VIEW3D_MT_editor_menus.remove(_header_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    if hasattr(bpy.types.WindowManager, "surfcore_layer_delete_quiet"):
        del bpy.types.WindowManager.surfcore_layer_delete_quiet
    for p_ in BAR_PROPS:
        if hasattr(bpy.types.Scene, p_):
            delattr(bpy.types.Scene, p_)
