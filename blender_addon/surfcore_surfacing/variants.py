# SPDX-License-Identifier: GPL-3.0-or-later
"""The Variants panel: the switches of the scene with their states, and Variant Sets (the switches themselves:
switches.py). User request 2026-12-29.

    states      of a switch: one for each child, and !All, !None, !Next, !Next(Loop), !Previous, !Previous(Loop); the enabled one stands out, one is
                the default; a hotkey for each
    sets        Variant Sets in groups (one level): a set holds a state of each switch in it (a child or one of the
                global ones) and materials; New Set, New Group, Select (play), Select Defaults, Duplicate, Rename, Delete, a hotkey
    clicks      a click shows a state or plays a set; New Set takes the present state of every switch; New Version; no views,
                transformations or animations in a set

The states' hotkeys are in the switch's record, the sets in the scene (scene.surfcore_variants): both go with the file. `sync_keys` puts the open file's keys
into the 3D view's keymap (Object Mode)."""
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from . import switches as sw_
from . import system
from .switches import ALL, CHILD, GLOBAL, NONE

UNGROUPED = ""
MODIFIERS = {'LEFT_CTRL', 'RIGHT_CTRL', 'LEFT_SHIFT', 'RIGHT_SHIFT', 'LEFT_ALT', 'RIGHT_ALT', 'OSKEY', 'HYPER'}
NO_KEYS = {'NONE', 'LEFTMOUSE', 'RIGHTMOUSE', 'MIDDLEMOUSE', 'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'WHEELINMOUSE',
           'WHEELOUTMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'MOUSEROTATE', 'WINDOW_DEACTIVATE', 'TEXTINPUT', 'RET', 'NUMPAD_ENTER', 'SPACE'}
KEYMAPS = ("Object Mode", "3D View", "3D View Generic", "Object Non-modal", "Screen", "Screen Editing", "Window", "Frames")     # what gets a key in the 3D view
_keys = {"on": [], "items": []}         # the keys in the keymap, its items
_folded = set()                         # ids of the switches, names of the groups, drawn closed (this session)


# --------------------------------------------------------------------------- hotkeys

def key_text(event):
    """An event as it is stored: "Ctrl+Shift+Alt+F5"."""
    return "+".join([n for n, on in (("Ctrl", event.ctrl), ("Shift", event.shift), ("Alt", event.alt)) if on] + [event.type])


def key_parts(key):
    *mods, kind = key.split("+")
    return {"type": kind, "ctrl": "Ctrl" in mods, "shift": "Shift" in mods, "alt": "Alt" in mods}


def key_label(key):
    """How a stored key is shown: Ctrl+1."""
    if not key:
        return ""
    *mods, kind = key.split("+")
    try:
        name = bpy.types.Event.bl_rna.properties["type"].enum_items[kind].name
    except KeyError:
        name = kind
    return "+".join([*mods, name])


def used_by(context, key):
    """The commands of Surfcore and Blender that have this key in the 3D view in Object Mode: [name]."""
    p, out = key_parts(key), {}
    kc = context.window_manager.keyconfigs.user
    if kc is None:
        return []
    for km in kc.keymaps:
        if km.name not in KEYMAPS and not km.name.startswith("3D View Tool"):
            continue
        for kmi in km.keymap_items:
            if not kmi.active or kmi.idname == "surfcore.variant_key" or kmi.type != p["type"] or kmi.value == 'RELEASE':
                continue
            if kmi.any or all(getattr(kmi, m) in (1, True) if p[m] else getattr(kmi, m) in (0, False, -1) for m in ("ctrl", "shift", "alt")):
                if not getattr(kmi, "oskey", 0) or kmi.any:
                    out[kmi.name or kmi.idname] = True
    return list(out)


def hotkeys(scene):
    """{key: [("STATE", switch, state) or ("SET", index)]} of the scene."""
    out = {}
    for s in sw_.switches(scene):
        for state, key in sw_.record(s)["keys"].items():
            out.setdefault(key, []).append(("STATE", s, state))
    for i, vs in enumerate(scene.surfcore_variants.sets):
        if vs.key:
            out.setdefault(vs.key, []).append(("SET", i))
    return out


def _shown_as(scene, use):
    return f"set {scene.surfcore_variants.sets[use[1]].name}" if use[0] == "SET" else f"{use[1].name}: {state_name(use[1], use[2])}"


def sync_keys():
    """The keymap has the keys of the open file and no others (a timer after a file was opened, an undo, a change)."""
    ctx = bpy.context
    scene = ctx.scene or (bpy.data.scenes[0] if len(bpy.data.scenes) else None)
    want = sorted(hotkeys(scene)) if scene is not None and hasattr(scene, "surfcore_variants") else []
    if want == _keys["on"]:
        return None
    _drop_keys()
    kc = ctx.window_manager.keyconfigs.addon
    if kc and want:
        km = kc.keymaps.new(name="Object Mode", space_type='EMPTY')
        for key in want:
            p = key_parts(key)
            try:
                kmi = km.keymap_items.new("surfcore.variant_key", p.pop("type"), 'PRESS', head=True, **p)
            except (TypeError, ValueError):                 # (a key this Blender does not have)
                continue
            _keys["items"].append((km, kmi))
    _keys["on"] = want
    return None


def _drop_keys():
    for km, kmi in _keys["items"]:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keys["items"], _keys["on"] = [], []


def keys_later(*_args):
    if not bpy.app.timers.is_registered(sync_keys):
        bpy.app.timers.register(sync_keys, first_interval=0.0)


# --------------------------------------------------------------------------- states and sets

def child_table(scene):
    """{switch: its children} from the kept list of what has a state (asked at every redraw)."""
    from .nametable import drawn_in_scene
    out = {}
    for o in drawn_in_scene(scene, CHILD):
        if o.parent is not None:
            out.setdefault(o.parent, []).append(o)
    return out


def state_name(sw, state, kids=None):
    if state in GLOBAL:
        return state
    c = next((o for o in (sw.children if kids is None else kids.get(sw, ())) if o.get(CHILD) == state), None)
    return c.name if c is not None else ""


def by_id(scene):
    return {sw_.record(s)["id"]: s for s in sw_.switches(scene)}


def take_states(vs, scene):
    """The set takes the present state of every switch."""
    vs.states.clear()
    for s in sw_.switches(scene):
        d = sw_.record(s)
        e = vs.states.add()
        e.switch, e.state, e.label = d["id"], d["show"] or NONE, s.name


def is_playing(vs, records):
    """Do the switches show what the set says (a set with a step, !Next, never)? records: {id: record}."""
    return bool(len(vs.states)) and all(e.switch in records and (records[e.switch]["show"] or NONE) == e.state for e in vs.states)


def play(context, vs):
    """Play a set. Returns the names of what it could not do (a switch or a state that is gone)."""
    from . import shaderlib
    scene = context.scene
    at, pairs, gone = by_id(scene), [], []
    for e in vs.states:
        s = at.get(e.switch)
        if s is None:
            gone.append(e.label or "a switch")
        elif sw_.stepped(sw_.record(s), e.state) is None:
            gone.append(f"a state of {s.name}")
        else:
            pairs.append((s, e.state))
    sw_.choose(context, pairs)
    give = {}
    for m in vs.materials:
        o = bpy.data.objects.get(m.name)
        if o is None or not shaderlib.takes(o):
            gone.append(m.name)
        elif shaderlib.shader_on(o) != m.material:
            give.setdefault(m.material, []).append(o)
    for mat, obs in give.items():
        shaderlib.assign(obs, mat) if mat is not None else shaderlib.to_default(obs)
    return gone


def take_materials(vs, obs):
    """The set holds the materials of these objects as they are now."""
    from . import shaderlib
    at = {m.name: m for m in vs.materials}
    for o in obs:
        m = at.get(o.name)
        if m is None:
            m = vs.materials.add()
            m.name = o.name
            at = {x.name: x for x in vs.materials}          # (they move in memory when one is added)
            m = at[o.name]
        m.material = shaderlib.shader_on(o)
    return len(obs)


def renamed(scene, names):
    """Renamed objects {old: new} (renames.follow): in the sets' materials. The number changed."""
    n = 0
    for vs in getattr(getattr(scene, "surfcore_variants", None), "sets", ()):
        for m in vs.materials:
            if m.name in names:
                m.name = names[m.name]
                n += 1
    return n


def _free(items, base):
    """base, else base 2, base 3 ..."""
    have = {x.name for x in items}
    m, k = base, 2
    while m in have:
        m, k = f"{base} {k}", k + 1
    return m


def _set_of(context, i):
    sets = context.scene.surfcore_variants.sets
    return sets[i] if 0 <= i < len(sets) else None


def _switch(context, name):
    o = context.scene.objects.get(name)
    return o if sw_.is_switch(o) else None


def the_switch(context):
    """The switch a command without one means: that of the active or a picked object, else the scene's only one."""
    for o in [context.active_object, *context.selected_objects]:
        if o is not None:
            s = o if sw_.is_switch(o) else sw_.above(o)
            if s is not None:
                return s
    ss = sw_.switches(context.scene)
    return ss[0] if len(ss) == 1 else None


def _redraw(context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type in {'VIEW_3D', 'OUTLINER'}:
                a.tag_redraw()


def _done(context):
    keys_later()
    _redraw(context)
    return {'FINISHED'}


# --------------------------------------------------------------------------- operators

class _Object(bpy.types.Operator):
    """What all of them share."""
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'


class SURFCORE_OT_variants(bpy.types.Operator):
    """Variants: open or close the list of switches with their states and the Variant Sets, at the top of the sidebar (Surfcore's
    own: Alias has no switches)"""
    bl_idname = "surfcore.variants"
    bl_label = "Variants"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        wm = context.window_manager
        wm.surfcore_variants_panel = on = not wm.surfcore_variants_panel
        area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else None
        if on and area is not None:
            from .shaderlib import _front
            area.spaces.active.show_region_ui = True
            _front(area)
        _redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_switch_create(_Object):
    """Create Switch: a node that shows one of its children at a time. Each picked object or group becomes a child, a state of the
    switch; with nothing picked the switch is empty. Put more under it in the Outliner (Shift+drag onto the node)"""
    bl_idname = "surfcore.switch_create"
    bl_label = "Create Switch"
    bl_options = {'REGISTER', 'UNDO'}
    switch_name: StringProperty(name="Name", default="", options={'SKIP_SAVE'}, description="The switch's name; empty: Switch, Switch#2 ...")

    def execute(self, context):
        from .switchhist import note_new
        obs = [o for o in context.selected_objects if not o.get("sc_symm_of")]
        s = sw_.create(context, obs, self.switch_name.strip() or "Switch")
        note_new()
        context.window_manager.surfcore_variants_panel = True
        kids = sw_.children_of(s)
        self.report({'INFO'}, f"Create Switch: {s.name}" + (f" with {len(kids)} state(s), {kids[0].name} is shown" if kids else
                                                            ", empty; put objects under it in the Outliner"))
        return _done(context)


class SURFCORE_OT_switch_new_version(_Object):
    """New Version: a copy of the shown state with its construction history, as the next state, and shown. Changes to one leave the other as it is (what
    a history uses from outside stays shared)"""
    bl_idname = "surfcore.switch_new_version"
    bl_label = "New Version"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    switch: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    state: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        s = _switch(context, self.switch) if self.switch else the_switch(context)
        if s is None:
            self.report({'INFO'}, "New Version: pick something in a switch first (Create Switch makes one)")
            return {'CANCELLED'}
        d = sw_.record(s)
        c = sw_.child_with(s, self.state or d["show"])
        if c is None:
            self.report({'INFO'}, f"New Version: {s.name} shows no single state; choose the one to copy")
            return {'CANCELLED'}
        new, n, lost = sw_.new_version(context, c)
        for o in context.selected_objects:
            o.select_set(False)
        from . import remember_selection
        remember_selection(context.view_layer)
        text = f"New Version: {new.name}, a copy of {c.name} ({n} object(s))"
        if lost:
            text += f"; without history, as it changes objects outside of the version: {', '.join(lost[:4])}" + (" ..." if len(lost) > 4 else "")
        self.report({'WARNING' if lost else 'INFO'}, text)
        return _done(context)


class SURFCORE_OT_variant_show(_Object):
    """Show this state: the switch's other children are hidden, in the view and in renders"""
    bl_idname = "surfcore.variant_show"
    bl_label = "Show State"
    switch: StringProperty(options={'HIDDEN'})
    state: StringProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return {ALL: "!All: every child of the switch is visible", NONE: "!None: no child is visible", "!Next": "The next state, up to the last one",
                "!Previous": "The state before, up to the first one", "!Next(Loop)": "The next state; after the last one the first",
                "!Previous(Loop)": "The state before; before the first one the last"}.get(properties.state, cls.__doc__)

    def execute(self, context):
        s = _switch(context, self.switch)
        if s is None or not sw_.choose(context, [(s, self.state)]):
            self.report({'INFO'}, "Show State: this state is not there any more")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{s.name}: {state_name(s, sw_.record(s)['show'])}")
        return _done(context)


class SURFCORE_OT_variant_defaults(_Object):
    """Select Defaults: every switch shows its default state"""
    bl_idname = "surfcore.variant_defaults"
    bl_label = "Select Defaults"

    def execute(self, context):
        ss = sw_.switches(context.scene)
        if not ss:
            return {'CANCELLED'}
        sw_.choose(context, [(s, d["default"]) for s in ss if (d := sw_.record(s))["default"]])
        self.report({'INFO'}, f"Select Defaults: {len(ss)} switch(es)")
        return _done(context)


class SURFCORE_OT_variant_fold(bpy.types.Operator):
    """Close or open this part of the list"""
    bl_idname = "surfcore.variant_fold"
    bl_label = "Fold"
    bl_options = {'INTERNAL'}
    what: StringProperty(options={'HIDDEN'})

    def execute(self, context):
        _folded.symmetric_difference_update({self.what})
        _redraw(context)
        return {'FINISHED'}


STATE_ACTIONS = [("DEFAULT", "Set as Default", "The state Select Defaults shows"), ("UP", "Move Up", "Earlier in the order of !Next and !Previous"),
                 ("DOWN", "Move Down", "Later in the order of !Next and !Previous"),
                 ("SELECT", "Select Nodes", "Pick the state's objects in the view (the shown ones; a hidden state is shown first)"),
                 ("TAKE_OUT", "Take out of the Switch", "The objects leave the switch and stay visible"),
                 ("DELETE", "Delete State and Objects", "Delete the objects of this state")]


class SURFCORE_OT_variant_state(_Object):
    """A state of a switch"""
    bl_idname = "surfcore.variant_state"
    bl_label = "State"
    switch: StringProperty(options={'HIDDEN'})
    state: StringProperty(options={'HIDDEN'})
    action: EnumProperty(items=STATE_ACTIONS, options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return next(t for a, _n, t in STATE_ACTIONS if a == properties.action)

    def invoke(self, context, event):
        if self.action == "DELETE":
            s = _switch(context, self.switch)
            return context.window_manager.invoke_confirm(self, event, title="Delete State", confirm_text="Delete",
                                                         message=f"Delete {state_name(s, self.state) if s else ''} with all its objects?")
        return self.execute(context)

    def execute(self, context):
        s = _switch(context, self.switch)
        d = sw_.record(s) if s is not None else {"order": ()}
        c = sw_.child_with(s, self.state) if s is not None else None
        if self.action == "DEFAULT" and s is not None and (c is not None or self.state in (ALL, NONE)):
            sw_.write(s, dict(d, default=self.state))
        elif c is None:
            return {'CANCELLED'}
        elif self.action in ("UP", "DOWN"):
            sw_.write(s, dict(d, order=sw_.moved(d["order"], self.state, -1 if self.action == "UP" else 1)))
        elif self.action == "TAKE_OUT":
            sw_.take_out(context, c)
        elif self.action == "DELETE":
            name = c.name
            n = sw_.delete_version(context, c)
            self.report({'INFO'}, f"{name} deleted ({n} object(s))")
        elif self.action == "SELECT":
            if not sw_.is_shown(d, self.state):
                sw_.choose(context, [(s, self.state)])
            pick(context, [c])
        return _done(context)


def pick(context, tops):
    """Pick these nodes and what is visible in them, in place of what is picked."""
    from .picking import apply_pick, group_members
    obs = [m for t in tops for m in (group_members(t) if t.get("sc_group") else [t]) if m.visible_get()]
    apply_pick(context, obs, "REPLACE")
    return len(obs)


SWITCH_ACTIONS = [("SELECT", "Select Switch Node", "Pick the switch's node, with what is visible in it"),
                  ("ADD", "Add Picked Objects", "The picked objects become states of this switch, one for each object or group"),
                  ("REMOVE", "Remove Switch", "The node goes, its children stay and are all visible again")]


class SURFCORE_OT_variant_switch(_Object):
    """A switch"""
    bl_idname = "surfcore.variant_switch"
    bl_label = "Switch"
    switch: StringProperty(options={'HIDDEN'})
    action: EnumProperty(items=SWITCH_ACTIONS, options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return next(t for a, _n, t in SWITCH_ACTIONS if a == properties.action)

    def execute(self, context):
        s = _switch(context, self.switch)
        if s is None:
            return {'CANCELLED'}
        if self.action == "SELECT":
            pick(context, [s])
        elif self.action == "REMOVE":
            sw_.dissolve(context, [s])
        else:
            n = sw_.add(context, s, [o for o in context.selected_objects if not o.get("sc_symm_of")])
            self.report({'INFO'}, f"{s.name}: {n} state(s) added" if n else f"{s.name}: pick objects that are not in this switch")
            if not n:
                return {'CANCELLED'}
        return _done(context)


class SURFCORE_OT_variant_rename(_Object):
    """Rename (a state has the name of its object)"""
    bl_idname = "surfcore.variant_rename"
    bl_label = "Rename"
    bl_options = {'UNDO', 'INTERNAL'}
    kind: EnumProperty(items=[(k, k, "") for k in ("OBJECT", "SET", "GROUP")], options={'HIDDEN', 'SKIP_SAVE'})
    target: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    text: StringProperty(name="Name", options={'SKIP_SAVE'})

    def _item(self, context):
        v = context.scene.surfcore_variants
        if self.kind == "OBJECT":
            return context.scene.objects.get(self.target)
        items = v.sets if self.kind == "SET" else v.groups
        return next((x for x in items if x.name == self.target), None)

    def invoke(self, context, _event):
        it = self._item(context)
        if it is None:
            return {'CANCELLED'}
        self.text = it.name
        return context.window_manager.invoke_props_dialog(self, width=260, title="Rename")

    def draw(self, _context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        it, name = self._item(context), self.text.strip()
        if it is None or not name:
            return {'CANCELLED'}
        v = context.scene.surfcore_variants
        if self.kind == "OBJECT":
            it.name = name
        elif name != it.name:
            old = it.name
            it.name = _free(v.sets if self.kind == "SET" else v.groups, name)
            if self.kind == "GROUP":
                for vs in v.sets:
                    if vs.group == old:
                        vs.group = it.name
        return _done(context)


class SURFCORE_OT_variant_set_new(_Object):
    """New Set: a Variant Set with the present state of every switch; a click plays it"""
    bl_idname = "surfcore.variant_set_new"
    bl_label = "New Set"
    group: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        v = context.scene.surfcore_variants
        name = _free(v.sets, "Set")
        vs = v.sets.add()
        vs.name, vs.group = name, self.group
        take_states(vs, context.scene)
        v.index = len(v.sets) - 1
        return _done(context)


class SURFCORE_OT_variant_group_new(_Object):
    """New Group: a group for Variant Sets"""
    bl_idname = "surfcore.variant_group_new"
    bl_label = "New Group"

    def execute(self, context):
        v = context.scene.surfcore_variants
        name = _free(v.groups, "Group")
        v.groups.add().name = name
        return _done(context)


class SURFCORE_OT_variant_group_delete(_Object):
    """Delete the group; its sets stay, without a group"""
    bl_idname = "surfcore.variant_group_delete"
    bl_label = "Delete Group"
    group: StringProperty(options={'HIDDEN'})

    def execute(self, context):
        v = context.scene.surfcore_variants
        i = v.groups.find(self.group)
        if i < 0:
            return {'CANCELLED'}
        v.groups.remove(i)
        for vs in v.sets:
            if vs.group == self.group:
                vs.group = UNGROUPED
        return _done(context)


class SURFCORE_OT_variant_play(_Object):
    """Play this set: every switch in it goes to the set's state, the objects in it get their materials"""
    bl_idname = "surfcore.variant_play"
    bl_label = "Play Set"
    index: IntProperty(options={'HIDDEN'})

    def execute(self, context):
        vs = _set_of(context, self.index)
        if vs is None:
            return {'CANCELLED'}
        context.scene.surfcore_variants.index = self.index
        _report_play(self, vs, play(context, vs))
        return _done(context)


def _report_play(op, vs, gone):
    if gone:
        op.report({'WARNING'}, f"{vs.name}: not there any more: {', '.join(gone[:4])}" + (" ..." if len(gone) > 4 else ""))
    else:
        op.report({'INFO'}, f"Variant Set: {vs.name}")


SET_ACTIONS = [("UPDATE", "Update", "The set takes the present state of every switch, and the present materials of the objects in it"),
               ("DUPLICATE", "Duplicate", "A copy of the set"), ("UP", "Move Up", ""), ("DOWN", "Move Down", ""),
               ("MATERIALS", "Add Materials of Picked", "The set also holds the materials of the picked objects, as they are now"),
               ("NO_MATERIALS", "Remove Materials", "The set leaves the materials alone"),
               ("DELETE", "Delete", "Delete the set (nothing else)")]


class SURFCORE_OT_variant_set(_Object):
    """A Variant Set"""
    bl_idname = "surfcore.variant_set"
    bl_label = "Variant Set"
    index: IntProperty(options={'HIDDEN'})
    action: EnumProperty(items=SET_ACTIONS, options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return next(t or n for a, n, t in SET_ACTIONS if a == properties.action)

    def execute(self, context):
        from . import shaderlib
        v = context.scene.surfcore_variants
        vs = _set_of(context, self.index)
        if vs is None:
            return {'CANCELLED'}
        if self.action == "UPDATE":
            take_states(vs, context.scene)
            take_materials(vs, [o for o in (bpy.data.objects.get(m.name) for m in vs.materials) if o is not None and shaderlib.takes(o)])
        elif self.action == "DUPLICATE":
            new = v.sets.add()
            vs = v.sets[self.index]                         # (they move in memory when one is added)
            new.name, new.group = _free(v.sets, vs.name), vs.group
            for e in vs.states:
                x = new.states.add()
                x.switch, x.state, x.label = e.switch, e.state, e.label
            for m in vs.materials:
                x = new.materials.add()
                x.name, x.material = m.name, m.material
            v.sets.move(len(v.sets) - 1, self.index + 1)
            v.index = self.index + 1
        elif self.action in ("UP", "DOWN"):                 # (past its neighbour in the same group)
            same = [i for i, x in enumerate(v.sets) if x.group == vs.group]
            k = same.index(self.index) + (-1 if self.action == "UP" else 1)
            if not 0 <= k < len(same):
                return {'CANCELLED'}
            v.sets.move(self.index, same[k])
            v.index = same[k]
        elif self.action == "MATERIALS":
            obs = shaderlib.picked(context)
            if not obs:
                self.report({'INFO'}, "Add Materials of Picked: pick surfaces or meshes first")
                return {'CANCELLED'}
            take_materials(vs, obs)
            v.index = self.index
        elif self.action == "NO_MATERIALS":
            vs.materials.clear()
        else:
            v.sets.remove(self.index)
            v.index = min(v.index, len(v.sets) - 1)
        return _done(context)


class SURFCORE_OT_variant_set_group(_Object):
    """Put the set into this group"""
    bl_idname = "surfcore.variant_set_group"
    bl_label = "Move to Group"
    index: IntProperty(options={'HIDDEN'})
    group: StringProperty(options={'HIDDEN'})

    def execute(self, context):
        vs = _set_of(context, self.index)
        if vs is None:
            return {'CANCELLED'}
        vs.group = self.group
        return _done(context)


class SURFCORE_OT_variant_set_state(_Object):
    """The state this set gives the switch"""
    bl_idname = "surfcore.variant_set_state"
    bl_label = "State in the Set"
    index: IntProperty(options={'HIDDEN'})
    switch: StringProperty(options={'HIDDEN'}, description="Its id")
    state: StringProperty(options={'HIDDEN'}, description="Empty: the switch is not in the set")

    def execute(self, context):
        vs = _set_of(context, self.index)
        if vs is None:
            return {'CANCELLED'}
        i = next((k for k, e in enumerate(vs.states) if e.switch == self.switch), -1)
        if not self.state:
            if i >= 0:
                vs.states.remove(i)
            return _done(context)
        e = vs.states[i] if i >= 0 else vs.states.add()
        s = by_id(context.scene).get(self.switch)
        e.switch, e.state, e.label = self.switch, self.state, s.name if s is not None else e.label
        return _done(context)


class SURFCORE_OT_variant_key(bpy.types.Operator):
    """The hotkey of a state or a Variant Set of this file"""
    bl_idname = "surfcore.variant_key"
    bl_label = "Variant Hotkey"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        self.key = key_text(event)
        if context.mode != 'OBJECT' or context.area is None or context.area.type != 'VIEW_3D' or self.key not in hotkeys(context.scene):
            return {'CANCELLED', 'PASS_THROUGH'}
        return self.execute(context)

    def execute(self, context):
        uses = hotkeys(context.scene).get(self.key, ())
        sw_.choose(context, [(u[1], u[2]) for u in uses if u[0] == "STATE"])
        for u in uses:
            if u[0] == "SET":
                vs = context.scene.surfcore_variants.sets[u[1]]
                context.scene.surfcore_variants.index = u[1]
                _report_play(self, vs, play(context, vs))
            else:
                self.report({'INFO'}, f"{u[1].name}: {state_name(u[1], sw_.record(u[1])['show'])}")
        return _done(context) if uses else {'CANCELLED'}


def give_key(scene, kind, target, state, key):
    """Set ("": remove) the hotkey of a state (target: the switch's name) or a set (target: its index)."""
    if kind == "SET":
        scene.surfcore_variants.sets[int(target)].key = key
        return
    s = scene.objects[target]
    d = sw_.record(s)
    keys = {k: v for k, v in d["keys"].items() if k != state}
    if key:
        keys[state] = key
    sw_.write(s, dict(d, keys=keys))


class SURFCORE_OT_variant_hotkey(_Object):
    """Hotkey: press the key (with Ctrl, Shift, Alt) that shows this state or plays this set in the 3D view. It is stored in the file; a key that
    Surfcore or Blender uses is named and asked about first. Delete: no hotkey"""
    bl_idname = "surfcore.variant_hotkey"
    bl_label = "Hotkey"
    bl_options = {'UNDO', 'INTERNAL'}
    kind: EnumProperty(items=[("STATE", "State", ""), ("SET", "Set", "")], options={'HIDDEN', 'SKIP_SAVE'})
    target: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    state: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def _name(self, context):
        if self.kind == "SET":
            return context.scene.surfcore_variants.sets[int(self.target)].name
        return state_name(context.scene.objects[self.target], self.state)

    def invoke(self, context, _event):
        from .prompts import set_status
        set_status(context, f"Press the hotkey for {self._name(context)} (with Ctrl, Shift, Alt as you like). Delete: no hotkey. Esc: leave it")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from .prompts import set_status
        if event.value != 'PRESS' or event.type in MODIFIERS:
            return {'RUNNING_MODAL'}
        if event.type in NO_KEYS and event.type not in {'LEFTMOUSE', 'RIGHTMOUSE'} or event.type.startswith(("TIMER", "NDOF")):
            return {'RUNNING_MODAL'}
        set_status(context, None)
        if event.type in {'ESC', 'LEFTMOUSE', 'RIGHTMOUSE'}:
            return {'CANCELLED'}
        key = "" if event.type in {'DEL', 'BACK_SPACE'} else key_text(event)
        kw = {"kind": self.kind, "target": self.target, "state": self.state, "key": key}
        if key and (used_by(context, key) or self._others(context, key)):
            win, area = context.window, context.area

            def ask():                                      # (a dialog of its own, after this step has ended)
                with bpy.context.temp_override(window=win, area=area):
                    bpy.ops.surfcore.variant_hotkey_set('INVOKE_DEFAULT', True, **kw)
            bpy.app.timers.register(ask, first_interval=0.01)
            return {'FINISHED'}
        self.key = key
        return self.execute(context)

    def _others(self, context, key):
        me = ("SET", int(self.target)) if self.kind == "SET" else ("STATE", context.scene.objects[self.target], self.state)
        return [_shown_as(context.scene, u) for u in hotkeys(context.scene).get(key, ()) if u != me]

    def execute(self, context):
        give_key(context.scene, self.kind, self.target, self.state, self.key)
        self.report({'INFO'}, f"Hotkey of {self._name(context)}: {key_label(self.key) or 'none'}")
        return _done(context)


class SURFCORE_OT_variant_hotkey_set(_Object):
    """Use a key as hotkey that something else has"""
    bl_idname = "surfcore.variant_hotkey_set"
    bl_label = "Hotkey in Use"
    bl_options = {'UNDO', 'INTERNAL'}
    kind: EnumProperty(items=[("STATE", "State", ""), ("SET", "Set", "")], options={'HIDDEN', 'SKIP_SAVE'})
    target: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    state: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    _others = SURFCORE_OT_variant_hotkey._others
    _name = SURFCORE_OT_variant_hotkey._name

    def invoke(self, context, _event):
        self.taken = used_by(context, self.key)
        self.same = self._others(context, self.key)
        return context.window_manager.invoke_props_dialog(self, width=340, title=f"{key_label(self.key)} is in use", confirm_text="Use It")

    def draw(self, _context):
        col = self.layout.column(align=True)
        for n in self.taken[:6]:
            col.label(text=n, icon='KEYINGSET')
        if self.taken:
            col.label(text="In this file the key will then only be this hotkey.")
        for n in self.same[:6]:
            col.label(text=n, icon='PRESET')
        if self.same:
            col.label(text="The key does both.")

    def execute(self, context):
        give_key(context.scene, self.kind, self.target, self.state, self.key)
        self.report({'INFO'}, f"Hotkey of {self._name(context)}: {key_label(self.key)}")
        return _done(context)


# --------------------------------------------------------------------------- the panel

class SURFCORE_MT_variant_state(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_variant_state"
    bl_label = "State"

    def draw(self, context):
        c = getattr(context, "surfcore_state", None)
        if c is None or c.parent is None:
            return
        lay, s, i = self.layout, c.parent, c[CHILD]
        lay.operator_context = 'INVOKE_DEFAULT'
        for a, n, _t in STATE_ACTIONS:
            if a in ("UP", "TAKE_OUT"):
                lay.separator()
            op = lay.operator("surfcore.variant_state", text=n)
            op.switch, op.state, op.action = s.name, i, a
            if a == "DEFAULT":
                op = lay.operator("surfcore.variant_rename", text="Rename...")
                op.kind, op.target = "OBJECT", c.name
                op = lay.operator("surfcore.variant_hotkey", text="Hotkey...")
                op.kind, op.target, op.state = "STATE", s.name, i
                op = lay.operator("surfcore.switch_new_version", text="New Version")
                op.switch, op.state = s.name, i


class SURFCORE_MT_variant_switch(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_variant_switch"
    bl_label = "Switch"

    def draw(self, context):
        s = getattr(context, "surfcore_switch_node", None)
        if not sw_.is_switch(s):
            return
        lay, d = self.layout, sw_.record(s)
        lay.operator_context = 'INVOKE_DEFAULT'
        for g in GLOBAL:
            key = d["keys"].get(g)
            op = lay.operator("surfcore.variant_show", text=g + (f"   ({key_label(key)})" if key else ""))
            op.switch, op.state = s.name, g
        lay.menu("SURFCORE_MT_variant_global_keys")
        lay.separator()
        op = lay.operator("surfcore.variant_rename", text="Rename...")
        op.kind, op.target = "OBJECT", s.name
        for a, n, _t in SWITCH_ACTIONS:
            op = lay.operator("surfcore.variant_switch", text=n)
            op.switch, op.action = s.name, a


class SURFCORE_MT_variant_global_keys(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_variant_global_keys"
    bl_label = "Hotkey for"

    def draw(self, context):
        s = getattr(context, "surfcore_switch_node", None)
        if not sw_.is_switch(s):
            return
        self.layout.operator_context = 'INVOKE_DEFAULT'
        for g in GLOBAL:
            op = self.layout.operator("surfcore.variant_hotkey", text=g)
            op.kind, op.target, op.state = "STATE", s.name, g


class SURFCORE_MT_variant_set(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_variant_set"
    bl_label = "Variant Set"

    def draw(self, context):
        vs, v = getattr(context, "surfcore_variant_set", None), context.scene.surfcore_variants
        i = next((k for k, x in enumerate(v.sets) if x == vs), -1)
        if i < 0:
            return
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        for a, n, _t in SET_ACTIONS:
            if a in ("UP", "MATERIALS", "DELETE"):
                lay.separator()
            if a != "NO_MATERIALS" or len(vs.materials):
                op = lay.operator("surfcore.variant_set", text=n)
                op.index, op.action = i, a
            if a == "DUPLICATE":
                op = lay.operator("surfcore.variant_rename", text="Rename...")
                op.kind, op.target = "SET", vs.name
                op = lay.operator("surfcore.variant_hotkey", text="Hotkey...")
                op.kind, op.target = "SET", str(i)
        if len(v.groups):
            lay.separator()
            for g in [UNGROUPED] + [g.name for g in v.groups]:
                if g != vs.group:
                    op = lay.operator("surfcore.variant_set_group", text=f"Move to {g}" if g else "Out of the Group")
                    op.index, op.group = i, g


class SURFCORE_MT_variant_group(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_variant_group"
    bl_label = "Group"

    def draw(self, context):
        g = getattr(context, "surfcore_variant_group", None)
        if g is None:
            return
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore.variant_set_new", text="New Set Here").group = g.name
        op = lay.operator("surfcore.variant_rename", text="Rename...")
        op.kind, op.target = "GROUP", g.name
        lay.operator("surfcore.variant_group_delete").group = g.name


class SURFCORE_MT_variant_entry(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_variant_entry"
    bl_label = "State in the Set"

    def draw(self, context):
        s, v = getattr(context, "surfcore_switch_node", None), context.scene.surfcore_variants
        if not sw_.is_switch(s) or not 0 <= v.index < len(v.sets):
            return
        lay, d = self.layout, sw_.record(s)
        kids = {o.get(CHILD): o.name for o in sw_.children_of(s)}
        for state, name in [*((i, kids.get(i, "")) for i in d["order"]), (None, None), *((g, g) for g in GLOBAL), (None, None), ("", "Not in the Set")]:
            if state is None:
                lay.separator()
                continue
            op = lay.operator("surfcore.variant_set_state", text=name)
            op.index, op.switch, op.state = v.index, d["id"], state


def _title(row, what, closed):
    row.operator("surfcore.variant_fold", text="", icon='RIGHTARROW' if closed else 'DOWNARROW_HLT', emboss=False).what = what


def _draw_switch(box, s, kids, depth):
    d = sw_.record(s)
    closed = d["id"] in _folded
    col = box.column(align=True)
    head = col.row(align=True)
    if depth:
        head.separator(factor=1.5 * depth)
    head.context_pointer_set("surfcore_switch_node", s)
    _title(head, d["id"], closed)
    now = state_name(s, d["show"], kids)
    head.label(text=s.name + (f": {now}" if now and (closed or d["show"] in (ALL, NONE)) else ""))
    for state, icon in (("!Previous(Loop)", 'TRIA_LEFT'), ("!Next(Loop)", 'TRIA_RIGHT')):
        op = head.operator("surfcore.variant_show", text="", icon=icon)
        op.switch, op.state = s.name, state
    head.menu("SURFCORE_MT_variant_switch", text="", icon='DOWNARROW_HLT')
    if closed:
        return
    obs = sw_.children_of(s, kids)
    for c in obs:
        i = c[CHILD]
        on = sw_.is_shown(d, i)
        row = col.row(align=True)
        row.separator(factor=1.5 * (depth + 1))
        row.context_pointer_set("surfcore_state", c)
        op = row.operator("surfcore.variant_show", text=c.name, icon='RADIOBUT_ON' if on else 'RADIOBUT_OFF', depress=on)
        op.switch, op.state = s.name, i
        _tail(row, d["keys"].get(i, ""), 'HOME' if d["default"] == i else None)
        row.menu("SURFCORE_MT_variant_state", text="", icon='DOWNARROW_HLT')
    if not obs:
        row = col.row()
        row.active = False
        row.label(text="Empty: put objects under it in the Outliner")


def _tail(row, key, icon):
    if key:
        sub = row.row(align=True)
        sub.alignment = 'RIGHT'
        sub.active = False
        sub.label(text=key_label(key))
    if icon:
        row.label(text="", icon=icon)


def _draw_sets(box, context, records, kids, at):
    v = context.scene.surfcore_variants
    row = box.row(align=True)
    row.label(text="Variant Sets")
    row.operator("surfcore.variant_defaults", text="Defaults", icon='HOME')
    row = box.row(align=True)
    row.operator("surfcore.variant_set_new", icon='ADD')
    row.operator("surfcore.variant_group_new", icon='NEWFOLDER')
    names = [g.name for g in v.groups]
    for g in [None, *v.groups]:
        inside = [(i, x) for i, x in enumerate(v.sets) if (x.group == g.name if g is not None else x.group not in names)]
        if g is None and not inside:
            continue
        col = box.column(align=True)
        if g is not None:
            head = col.row(align=True)
            head.context_pointer_set("surfcore_variant_group", g)
            _title(head, "group " + g.name, "group " + g.name in _folded)
            head.label(text=g.name + (f" ({len(inside)})" if "group " + g.name in _folded or not inside else ""), icon='FILE_FOLDER')
            head.menu("SURFCORE_MT_variant_group", text="", icon='DOWNARROW_HLT')
            if "group " + g.name in _folded:
                continue
        for i, vs in inside:
            row = col.row(align=True)
            if g is not None:
                row.separator(factor=1.5)
            row.context_pointer_set("surfcore_variant_set", vs)
            row.operator("surfcore.variant_play", text=vs.name, icon='PLAY', depress=is_playing(vs, records)).index = i
            _tail(row, vs.key, None)
            row.menu("SURFCORE_MT_variant_set", text="", icon='DOWNARROW_HLT')
    if 0 <= v.index < len(v.sets):
        _draw_set(box.box(), v.sets[v.index], v.index, kids, at)


def _draw_set(b, vs, index, kids, at):
    """What the last chosen set holds."""
    head = b.row(align=True)
    _title(head, "set", "set" in _folded)
    head.label(text=f"In {vs.name}")
    op = head.operator("surfcore.variant_set", text="Update", icon='FILE_REFRESH')
    op.index, op.action = index, "UPDATE"
    if "set" in _folded:
        return
    col = b.column(align=True)
    have = {e.switch: e for e in vs.states}
    for idn, s in at.items():
        e = have.get(idn)
        row = col.split(factor=0.42, align=True)
        row.active = e is not None
        row.context_pointer_set("surfcore_switch_node", s)
        row.label(text=s.name)
        text = "-" if e is None else state_name(s, e.state, kids)
        row.menu("SURFCORE_MT_variant_entry", text=text or "(deleted)", icon='NONE' if text else 'ERROR')
    for e in vs.states:
        if e.switch not in at:
            row = col.row(align=True)
            row.label(text=f"{e.label} (deleted)", icon='ERROR')
            op = row.operator("surfcore.variant_set_state", text="", icon='X')
            op.index, op.switch, op.state = index, e.switch, ""
    row = b.row(align=True)
    op = row.operator("surfcore.variant_set", icon='MATERIAL', text=f"Materials: {len(vs.materials)}" if len(vs.materials) else "Add Materials of Picked")
    op.index, op.action = index, "MATERIALS"
    if len(vs.materials):
        op = row.operator("surfcore.variant_set", text="", icon='X')
        op.index, op.action = index, "NO_MATERIALS"


def draw_control(layout, context):
    """The Variants panel, at the top of the Surfacing sidebar while it is open."""
    if not context.window_manager.surfcore_variants_panel:
        return
    box = layout.box()
    head = box.row(align=True)
    head.label(text="Variants", icon='RADIOBUT_ON')
    head.operator("surfcore.variants", text="", icon='X', emboss=False)
    draw_body(box, context)


def draw_body(box, context):
    row = box.row(align=True)
    row.operator("surfcore.switch_create", icon='ADD')
    row.operator("surfcore.switch_new_version", icon='DUPLICATE')
    scene = context.scene
    ss, kids = sw_.switches(scene), child_table(scene)
    if not ss:
        col = box.column(align=True)
        col.active = False
        col.label(text="No switch yet. Pick the versions")
        col.label(text="(objects or groups): Create Switch")
    for s in ss:
        up, depth = sw_.above(s), 0
        while up is not None:
            up, depth = sw_.above(up), depth + 1
        _draw_switch(box, s, kids, min(depth, 3))
    at = by_id(scene)
    if ss or len(scene.surfcore_variants.sets):
        _draw_sets(box, context, {i: sw_.record(s) for i, s in at.items()}, kids, at)


def _outliner_menu(self, context):
    if context.mode != 'OBJECT':
        return
    self.layout.separator()
    self.layout.operator("surfcore.switch_create")
    self.layout.operator("surfcore.switch_new_version")


# --------------------------------------------------------------------------- data

class SurfcoreVariantState(bpy.types.PropertyGroup):
    switch: StringProperty(options={'HIDDEN'})                  # its id (switches.record)
    state: StringProperty(options={'HIDDEN'})                   # a child's id or one of GLOBAL
    label: StringProperty(options={'HIDDEN'})                   # the switch's name when it was put in (told when the switch is gone)


class SurfcoreVariantMaterial(bpy.types.PropertyGroup):
    material: PointerProperty(type=bpy.types.Material)          # of the object `name`; none: the default shader


class SurfcoreVariantSet(bpy.types.PropertyGroup):
    group: StringProperty(options={'HIDDEN'})
    key: StringProperty(options={'HIDDEN'})
    states: CollectionProperty(type=SurfcoreVariantState)
    materials: CollectionProperty(type=SurfcoreVariantMaterial)


class SurfcoreVariantGroup(bpy.types.PropertyGroup):
    pass


class SurfcoreVariants(bpy.types.PropertyGroup):
    sets: CollectionProperty(type=SurfcoreVariantSet)
    groups: CollectionProperty(type=SurfcoreVariantGroup)
    index: IntProperty(default=-1, options={'HIDDEN'})


CLASSES = (SurfcoreVariantState, SurfcoreVariantMaterial, SurfcoreVariantSet, SurfcoreVariantGroup, SurfcoreVariants, SURFCORE_OT_variants,
           SURFCORE_OT_switch_create, SURFCORE_OT_switch_new_version, SURFCORE_OT_variant_show, SURFCORE_OT_variant_defaults, SURFCORE_OT_variant_fold,
           SURFCORE_OT_variant_state, SURFCORE_OT_variant_switch, SURFCORE_OT_variant_rename, SURFCORE_OT_variant_set_new, SURFCORE_OT_variant_group_new,
           SURFCORE_OT_variant_group_delete, SURFCORE_OT_variant_play, SURFCORE_OT_variant_set, SURFCORE_OT_variant_set_group,
           SURFCORE_OT_variant_set_state, SURFCORE_OT_variant_key, SURFCORE_OT_variant_hotkey, SURFCORE_OT_variant_hotkey_set,
           SURFCORE_MT_variant_state, SURFCORE_MT_variant_switch, SURFCORE_MT_variant_global_keys, SURFCORE_MT_variant_set, SURFCORE_MT_variant_group,
           SURFCORE_MT_variant_entry)


@bpy.app.handlers.persistent
def _other_file(*_args):
    keys_later()


def _handlers():
    h = bpy.app.handlers
    return h.load_post, h.undo_post, h.redo_post


def _classes():
    return [c for c in CLASSES if not (system.exchange() and c is SURFCORE_OT_variants)]        # (there the panel is always in the sidebar)


def register():
    for c in _classes():
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_variants = PointerProperty(type=SurfcoreVariants)
    bpy.types.WindowManager.surfcore_variants_panel = BoolProperty(name="Variants", default=False, options={'SKIP_SAVE'})
    bpy.types.OUTLINER_MT_object.append(_outliner_menu)
    sw_.forget()
    for hs in _handlers():
        hs.append(_other_file)
    keys_later()


def unregister():
    for hs in _handlers():
        if _other_file in hs:
            hs.remove(_other_file)
    if bpy.app.timers.is_registered(sync_keys):
        bpy.app.timers.unregister(sync_keys)
    _drop_keys()
    bpy.types.OUTLINER_MT_object.remove(_outliner_menu)
    sw_.stop()
    del bpy.types.WindowManager.surfcore_variants_panel
    del bpy.types.Scene.surfcore_variants
    for c in reversed(_classes()):
        bpy.utils.unregister_class(c)
