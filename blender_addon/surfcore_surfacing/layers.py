# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' Layers menu (2027) on Blender's collections: a layer is a collection, a layer folder a collection holding
layers (marked sc_folder), the DefaultLayer the Scene Collection. The menu sits in the 3D View header ("Layers") and
in the Outliner's collection menu.

Commands (Alias' tool clips in quotes):
  Assign Objects: the picked objects onto the layer chosen.
  Pick Objects: "Picks all objects on the currently selected layer or layers".
  New Layer / New Folder ("Creates an empty layer folder") / New Layer from Selected Objects / New Folder from Selected
  Layers / Duplicate Layer(s) and Contents.
  Visibility Show / Hide.
  Symmetry (layersymm.py).
  State: Pickable ("normal"), Reference ("visible but not pickable ... snap to objects without picking them": the
  collection's Disable Selection, Blender snaps to it), Inactive ("templated": the objects are templated, as
  Surfcore's Template).
  Layer Colors: Random Layer / Folder Colors ("Randomly assigns colors to layers that do not already have color
  assigned": varied by the layer's name), Clear Layer / Folder Colors: Blender's collection colour tags.
  Merge Duplicate Layers ("Merges the contents of all duplicate layers into the original, then deletes the
  duplicate layers": Blender's "Name.001" copies), Delete Unused Layers and Folders, Delete (the objects go to the
  DefaultLayer), Delete Layer/Folder and content.
  Select: Layers by Picked Objects ("selects all layers which contain picked objects"), All Layers, Layer Range (the first
  and last layer typed with a hyphen, as L100-L129); Toggle Unused Layers in Layer Bar.
The selected layers: in the Outliner, its selected collections; elsewhere those selected in the Layer Bar panel or by Select
(SELECT_KEY; a click there also makes the layer the one new objects go to), else the layers of the picked objects, else the
active collection.
"""
import re
import zlib

import bpy
from bpy.props import EnumProperty, StringProperty

FOLDER_KEY = "sc_folder"
SELECT_KEY = "sc_layer_selected"
STATE_KEY = "sc_layer_state"
STATES = [("PICKABLE", "Pickable", "Alias: makes the selected layers normal (pickable)"),
          ("REFERENCE", "Reference", "Alias: visible but not pickable; snapping still finds the objects"),
          ("INACTIVE", "Inactive", "Alias: templated (inactive)")]
COLOR_TAGS = ["COLOR_0%d" % i for i in range(1, 9)]


def is_folder(c):
    return bool(c.get(FOLDER_KEY))


def all_layers(scene, folders=False):
    """Every collection under the scene (layers; folders too when asked), outermost first."""
    out = []

    def walk(c):
        for ch in c.children:
            if ch.name.startswith("Surfcore Symmetry"):
                continue
            if folders or not is_folder(ch):
                out.append(ch)
            walk(ch)
    walk(scene.collection)
    return out


def selected_layers(context):
    """The layers the commands work on (see the module's doc)."""
    ids = getattr(context, "selected_ids", None)
    if ids:
        cols = [i for i in ids if isinstance(i, bpy.types.Collection)]
        if cols:
            return cols
    cols = [c for c in all_layers(context.scene, folders=True) if c.get(SELECT_KEY)]
    if cols:
        return cols
    return picked_layers(context) or [context.view_layer.active_layer_collection.collection]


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
    """Alias' selected layers: `cols` (added to them with extend)."""
    for c in all_layers(scene, folders=True):
        if c in cols:
            c[SELECT_KEY] = True
        elif not extend and SELECT_KEY in c:
            del c[SELECT_KEY]


def layer_number(coll):
    """The layer's number (Alias' names L<n>), or None for other names: Blender's collections have no number."""
    m = re.fullmatch(r"[Ll](\d+)", coll.name)
    return int(m.group(1)) if m else None


def layer_range(scene, text):
    """The layers of Alias' Layer Range: the first and the last one with a hyphen between, "L100-L129" or "100-129". Names
    that are no numbers: the layers between these two in the list. ValueError: not understood."""
    layers = all_layers(scene)
    names = [c.name for c in layers]
    ends = re.fullmatch(r"\s*[Ll]?(\d+)\s*-\s*[Ll]?(\d+)\s*", text)
    if ends:
        a, b = sorted(int(x) for x in ends.groups())
        return [c for c in layers if layer_number(c) is not None and a <= layer_number(c) <= b]
    for i, ch in enumerate(text):                       # (a name can have hyphens of its own)
        a, b = text[:i].strip(), text[i + 1:].strip()
        if ch == "-" and a in names and b in names:
            i, j = sorted((names.index(a), names.index(b)))
            return layers[i:j + 1]
    raise ValueError("type the first and the last layer with a hyphen, as L1-L12")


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
    """Alias 2027.1's name for a new layer / folder: L<number> / F<number>, the layer number being the lowest free
    one (layers and folders share the numbers; the DefaultLayer is 0). Blender collections have no number: the lowest
    n >= 1 with neither L<n> nor F<n> in the file."""
    have = {c.name for c in bpy.data.collections}
    n = 1
    while f"L{n}" in have or f"F{n}" in have:
        n += 1
    return ("F" if folder else "L") + str(n)


def new_layer(scene, name="Layer", parent=None, folder=False):
    c = bpy.data.collections.new(name)
    if folder:
        c[FOLDER_KEY] = True
    (parent or scene.collection).children.link(c)
    return c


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


def duplicate_layer(scene, coll, parent=None):
    """A copy of the layer (or folder, with the layers in it) and its objects (surfaces with their displays, curves ...)."""
    new = bpy.data.collections.new(coll.name)
    for k in (FOLDER_KEY, STATE_KEY):
        if k in coll:
            new[k] = coll[k]
    new.hide_select = coll.hide_select              # (State Reference)
    (parent or _parent_of(scene, coll)).children.link(new)
    made = []
    for ch in list(coll.children):
        if ch != new:
            made += duplicate_layer(scene, ch, new)[1]
    for ob in list(coll.objects):
        if ob.get("sc_display") and ob.parent is not None and ob.parent.name in coll.objects:
            continue                                # copied with its owner
        cp = ob.copy()
        if ob.data is not None:
            cp.data = ob.data.copy()
        new.objects.link(cp)
        for ch in ob.children:
            if ch.get("sc_display"):
                d = ch.copy()
                if ch.data is not None:
                    d.data = ch.data.copy()
                d.parent = cp
                d.matrix_parent_inverse = ch.matrix_parent_inverse.copy()
                new.objects.link(d)
        made.append(cp)
    return new, made


def base_name(name):
    return re.sub(r"\.\d{3}$", "", name)


def merge_duplicates(scene, layers=None):
    """Merge every 'Name.001' layer into 'Name' and delete it (only those in `layers` when given). Returns the
    number merged."""
    by = {c.name: c for c in all_layers(scene)}
    n = 0
    for c in list(by.values()):
        if layers is not None and c not in layers:
            continue
        b = base_name(c.name)
        if b != c.name and b in by and not is_shell(c) and not is_shell(by[b]):
            orig = by[b]
            move_to_layer([o for o in c.objects if not (o.get("sc_display") and o.parent is not None)], orig)
            for o in list(c.objects):                   # (displays whose owner was elsewhere)
                if o.name not in orig.objects:
                    orig.objects.link(o)
                c.objects.unlink(o)
            for ch in list(c.children):
                c.children.unlink(ch)
                orig.children.link(ch)
            bpy.data.collections.remove(c)
            n += 1
    return n


def delete_unused(scene, layers=None):
    """Delete layers and folders with no objects (innermost first; only those in `layers` when given). Returns the
    number deleted."""
    names = None if layers is None else {c.name for c in layers}
    n = 0
    changed = True
    while changed:
        changed = False
        for c in reversed(all_layers(scene, folders=True)):
            if names is not None and c.name not in names:
                continue
            if not c.objects and not c.children:
                bpy.data.collections.remove(c)
                n += 1
                changed = True
                break
    return n


def delete_layer(scene, coll, contents=False):
    """Delete a layer: its objects to the DefaultLayer (Scene Collection), or with them (contents)."""
    from .layersymm import symmetry_off
    symmetry_off(coll)
    if contents:
        names = [o.name for o in coll.all_objects]
        for n in names:                             # (a display goes with its owner: removed already)
            ob = bpy.data.objects.get(n)
            if ob is not None:
                for o in _family(ob)[1:]:
                    bpy.data.objects.remove(o)
                bpy.data.objects.remove(ob)
        for ch in list(coll.children_recursive):
            bpy.data.collections.remove(ch)
    else:
        parent = scene.collection
        for ob in list(coll.objects):
            if len(ob.users_collection) == 1 and ob.name not in parent.objects:
                if on_inactive(coll) and not ob.get("sc_display"):
                    from .picking import set_template
                    set_template(ob, False)
                parent.objects.link(ob)
        for ch in list(coll.children):
            _parent_of(scene, coll).children.link(ch)
    bpy.data.collections.remove(coll)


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
    _items[:] = [("__DEFAULT__", "DefaultLayer", "The Scene Collection")]
    if context is not None:
        _items.extend((c.name, c.name, "") for c in all_layers(context.scene))
    return _items


def _outermost(cols):
    """Without the layers inside others of them."""
    inside = {x for c in cols for x in c.children_recursive}
    return [c for c in cols if c not in inside]


class SURFCORE_OT_layer_assign(bpy.types.Operator):
    """Assign Objects (Alias: Layers): the picked objects onto a layer"""
    bl_idname = "surfcore.layer_assign"
    bl_label = "Assign Objects"
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "layer"
    layer: EnumProperty(name="Layer", items=_layer_items)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Assign Objects: pick the objects first")
            return {'CANCELLED'}
        coll = context.scene.collection if self.layer == "__DEFAULT__" else bpy.data.collections.get(self.layer)
        if coll is None:
            return {'CANCELLED'}
        move_to_layer(obs, coll)
        self.report({'INFO'}, f"Assign Objects: {len(obs)} object(s) onto {coll.name}")
        return {'FINISHED'}


class SURFCORE_OT_layer_pick(bpy.types.Operator):
    """Pick Objects (Alias: Layers): "Picks all objects on the currently selected layer or layers\""""
    bl_idname = "surfcore.layer_pick"
    bl_label = "Pick Objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .picking import apply_pick, kind_of
        obs = []
        for c in selected_layers(context):
            if c.hide_select or layer_state(c) == "INACTIVE":
                continue
            obs += [o for o in c.all_objects if kind_of(o) is not None and o.visible_get()]
        apply_pick(context, obs, "REPLACE")
        self.report({'INFO'}, f"Pick Objects: {len(obs)} object(s)")
        return {'FINISHED'}


class SURFCORE_OT_layer_new(bpy.types.Operator):
    """New Layer / New Folder / New Layer from Selected Objects / New Folder from Selected Layers (Alias: Layers)"""
    bl_idname = "surfcore.layer_new"
    bl_label = "New Layer"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Kind", items=[("LAYER", "New Layer", ""), ("FOLDER", "New Folder", ""),
                                           ("FROM_OBJECTS", "New Layer from Selected Objects", ""),
                                           ("FROM_LAYERS", "New Folder from Selected Layers", "")])
    name: StringProperty(name="Name", default="")

    def execute(self, context):
        sc_ = context.scene
        if self.kind == "LAYER":
            c = new_layer(sc_, self.name or alias_layer_name())
        elif self.kind == "FOLDER":
            c = new_layer(sc_, self.name or alias_layer_name(True), folder=True)
        elif self.kind == "FROM_OBJECTS":
            obs = _picked(context)
            if not obs:
                self.report({'INFO'}, "New Layer from Selected Objects: pick the objects first")
                return {'CANCELLED'}
            c = new_layer(sc_, self.name or alias_layer_name())
            move_to_layer(obs, c)
        else:
            lays = [x for x in selected_layers(context) if x is not sc_.collection]
            if not lays:
                self.report({'INFO'}, "New Folder from Selected Layers: select layers first")
                return {'CANCELLED'}
            c = new_layer(sc_, self.name or alias_layer_name(True), folder=True)
            for x in lays:
                _parent_of(sc_, x).children.unlink(x)
                c.children.link(x)
        lc = _layer_collection(context.view_layer, c)
        if lc is not None and not is_folder(c):
            context.view_layer.active_layer_collection = lc
        self.report({'INFO'}, f"{c.name} made")
        return {'FINISHED'}


class SURFCORE_OT_layer_duplicate(bpy.types.Operator):
    """Duplicate Layer(s) and Contents (Alias: Layers)"""
    bl_idname = "surfcore.layer_duplicate"
    bl_label = "Duplicate Layer(s) and Contents"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        n = 0
        for c in _outermost([c for c in selected_layers(context) if c != context.scene.collection]):
            _new, made = duplicate_layer(context.scene, c)
            n += len(made)
        self.report({'INFO'}, f"Duplicate Layer(s) and Contents: {n} object(s)")
        return {'FINISHED'}


class SURFCORE_OT_layer_visibility(bpy.types.Operator):
    """Show / Hide (Alias: Layers > Visibility): the selected layers' objects"""
    bl_idname = "surfcore.layer_visibility"
    bl_label = "Layer Visibility"
    bl_options = {'REGISTER', 'UNDO'}
    show: bpy.props.BoolProperty(name="Show", default=True)

    def execute(self, context):
        for c in selected_layers(context):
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
        lays = [c for c in selected_layers(context) if c is not context.scene.collection]
        if not lays:
            self.report({'INFO'}, "Layer State: not for the DefaultLayer (the Scene Collection); select a layer")
            return {'CANCELLED'}
        for c in lays:
            set_state(context.scene, c, self.state)
        _remember(context)
        self.report({'INFO'}, f"{', '.join(c.name for c in lays)}: {self.state.title()}")
        return {'FINISHED'}


class SURFCORE_OT_layer_colors(bpy.types.Operator):
    """Layer Colors (Alias: Layers): Random Layer / Folder Colors (only those without a colour), Clear Layer / Folder
    Colors (Blender: the collections' colour tags)"""
    bl_idname = "surfcore.layer_colors"
    bl_label = "Layer Colors"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[("RANDOM", "Random Layer Colors", ""),
                                               ("RANDOM_FOLDERS", "Random Folder Colors", ""),
                                               ("CLEAR", "Clear Layer Colors", ""),
                                               ("CLEAR_FOLDERS", "Clear Folder Colors", "")])

    def execute(self, context):
        folders = self.action.endswith("FOLDERS")
        if self.action.startswith("RANDOM"):
            n = random_colors(context.scene, folders)
            self.report({'INFO'}, f"{n} {'folder' if folders else 'layer'}(s) coloured")
        else:
            clear_colors(context.scene, folders)
        return {'FINISHED'}


class SURFCORE_OT_layer_cleanup(bpy.types.Operator):
    """Merge Duplicate Layers / Delete Unused Layers and Folders / Delete / Delete Layer/Folder and content (Alias:
    Layers)"""
    bl_idname = "surfcore.layer_cleanup"
    bl_label = "Layer Delete"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[("MERGE", "Merge Duplicate Layers", ""),
                                               ("UNUSED", "Delete Unused Layers and Folders", ""),
                                               ("DELETE", "Delete", ""),
                                               ("CONTENTS", "Delete Layer/Folder and content", "")])

    def execute(self, context):
        sc_ = context.scene
        if self.action == "MERGE":
            self.report({'INFO'}, f"Merge Duplicate Layers: {merge_duplicates(sc_)} merged")
        elif self.action == "UNUSED":
            self.report({'INFO'}, f"Delete Unused Layers and Folders: {delete_unused(sc_)} deleted")
        else:
            lays = [c for c in selected_layers(context) if c is not sc_.collection]
            if not lays:
                self.report({'INFO'}, "Delete: select a layer (the DefaultLayer cannot be deleted)")
                return {'CANCELLED'}
            for c in _outermost(lays) if self.action == "CONTENTS" else lays:
                delete_layer(sc_, c, contents=self.action == "CONTENTS")
            self.report({'INFO'}, f"{len(lays)} layer(s) deleted")
        _remember(context)
        return {'FINISHED'}


def bar_layers(context):
    """The layers the Layer Bar shows: all, or (Toggle Unused Layers in Layer Bar) those with objects."""
    layers = all_layers(context.scene)
    if context.scene.surfcore_layerbar_hide_unused:
        layers = [c for c in layers if any(not o.get("sc_display") for o in c.objects)]
    return layers


class SURFCORE_OT_layer_select(bpy.types.Operator):
    """Select layers (Alias: Layers > Select): the menu's layer commands work on the selected layers. Layers by Picked
    Objects: all layers with picked objects; All Layers; Layer Range: the first and the last layer, as L100-L129. In the
    Layer Bar a click selects a layer and makes it the one for new objects, Shift or Ctrl adds"""
    bl_idname = "surfcore.layer_select"
    bl_label = "Select Layers"
    bl_options = {'REGISTER', 'UNDO'}
    what: EnumProperty(name="Select", items=[("PICKED", "Layers by Picked Objects", "All layers with picked objects"),
                                             ("ALL", "All Layers", "Every layer"),
                                             ("RANGE", "Layer Range", "From a first to a last layer"),
                                             ("ONE", "Layer", "One layer (the Layer Bar's click)")], default="ALL",
                       options={'SKIP_SAVE'})
    text: StringProperty(name="Layer Range", description="The first and the last layer with a hyphen, as L100-L129")
    layer: StringProperty(name="Layer", options={'HIDDEN', 'SKIP_SAVE'})
    extend: bpy.props.BoolProperty(name="Add", default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.what == "RANGE":
            return context.window_manager.invoke_props_dialog(self, title="Layer Range")
        self.extend = self.what == "ONE" and (event.shift or event.ctrl)
        return self.execute(context)

    def draw(self, context):
        if self.what == "RANGE":
            from .prompts import draw_typed
            draw_typed(self)

    def execute(self, context):
        sce = context.scene
        if self.what == "RANGE":
            try:
                cols = layer_range(sce, self.text)
            except ValueError as e:
                self.report({'WARNING'}, f"Layer Range: {e}")
                return {'CANCELLED'}
        elif self.what == "ONE":
            c = bpy.data.collections.get(self.layer)
            if c is None:
                return {'CANCELLED'}
            if self.extend and c.get(SELECT_KEY):
                del c[SELECT_KEY]
                return {'FINISHED'}
            cols = [c]
            lc = _layer_collection(context.view_layer, c)
            if lc is not None and not self.extend:
                context.view_layer.active_layer_collection = lc
        else:
            cols = all_layers(sce) if self.what == "ALL" else picked_layers(context)
            if not cols:
                self.report({'INFO'}, "Layers by Picked Objects: nothing is picked" if self.what == "PICKED" else "No layers")
                return {'CANCELLED'}
        select_layers(sce, cols, self.extend)
        if self.what != "ONE":
            self.report({'INFO'}, f"{len(cols)} layer{'s' if len(cols) != 1 else ''} selected")
        for area in context.screen.areas if context.screen else []:
            area.tag_redraw()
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
        layers = bar_layers(context)
        active = context.view_layer.active_layer_collection.collection
        for c in layers[:200]:
            lc = _layer_collection(context.view_layer, c)
            r = col.row(align=True)
            if lc is not None:
                r.prop(lc, "hide_viewport", text="", emboss=False)
            st = layer_state(c)
            op = r.operator("surfcore.layer_select", depress=bool(c.get(SELECT_KEY)),
                            text=c.name + ("" if st == "PICKABLE" else f"  ({st.title()})"),
                            icon='OUTLINER_COLLECTION' if c.color_tag == 'NONE' else 'COLLECTION_' + c.color_tag)
            op.what, op.layer = "ONE", c.name
            r.label(text="", icon='GREASEPENCIL' if c == active else 'BLANK1')      # the layer of new objects
        if not layers:
            col.label(text="No layers to show")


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
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_editor_menus.append(_header_menu)
    bpy.types.OUTLINER_MT_collection.append(_outliner_menu)


def unregister():
    bpy.types.OUTLINER_MT_collection.remove(_outliner_menu)
    bpy.types.VIEW3D_MT_editor_menus.remove(_header_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    for p_ in BAR_PROPS:
        if hasattr(bpy.types.Scene, p_):
            delattr(bpy.types.Scene, p_)
