# SPDX-License-Identifier: GPL-3.0-or-later
"""Personal marking menus: edit the three Shift+Ctrl marking menus and keep them.

The personal layout is a JSON file in Blender's user configuration folder (config/surfcore/marking_menus.json), so it
stays when the add-on is updated and does not depend on a .blend file. When it exists it is used instead of the
Alias preference file's layout (mmenus.current_layout); Reset deletes it, and the Alias (or built-in) layout is back.

Every change is saved at once. Export / Import copy the layout to or from any file (a backup, another computer).

File format (version 1):
    {"version": 1, "menus": {"left": {"radial": [entry or null] * 8, "extra": [entry, ...]}, "middle": ..., "right": ...}}
    entry: {"label": "Move", "op": "surfcore.use_tool", "props": {"tool": "surfcore.move_tool"}}
       or: {"tool": "<palette name or Alias command name>", "label": "<optional own name>"}
       or: {"alias": "<Alias command name>", "label": "<own name>", "symbols": {option values}}   (from an Alias profile, mmalias.py)
A layout taken over from Alias also has "from": {"set": name, "file": name}.
"""
import json
import os

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty

FILE_NAME = "marking_menus.json"
MENUS = ("left", "middle", "right")
SLOTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
_path_override = [None]                 # tests write elsewhere


def personal_path():
    if _path_override[0]:
        return _path_override[0]
    base = bpy.utils.user_resource('CONFIG', path="surfcore", create=True)
    return os.path.join(base, FILE_NAME)


# --------------------------------------------------------------------------- commands to choose from

def _op_exists(idname):
    try:
        mod, name = idname.split(".", 1)
        getattr(getattr(bpy.ops, mod), name).get_rna_type()
        return True
    except (ValueError, AttributeError, KeyError):
        return False


BLENDER_COMMANDS = [
    ("View: Look At (frame picked)", "surfcore.look_at", {}),
    ("View: Set Non Proportional View", "surfcore.set_nonproportional", {}),
    ("View: Toggle Non Proportional View", "surfcore.toggle_nonproportional", {}),
    ("View: Frame All", "view3d.view_all", {}),
    ("View: Perspective / Orthographic", "view3d.view_persportho", {}),
    ("View: X-Ray", "view3d.toggle_xray", {}),
    ("View: Front", "view3d.view_axis", {"type": "FRONT"}),
    ("View: Right", "view3d.view_axis", {"type": "RIGHT"}),
    ("View: Top", "view3d.view_axis", {"type": "TOP"}),
    ("Edit: Undo", "ed.undo", {}),
    ("Edit: Redo", "ed.redo", {}),
    ("Edit: Repeat Last Tool", "surfcore.repeat_tool", {}),
    ("Edit: Delete", "object.delete", {}),
    ("Edit: Duplicate", "object.duplicate_move", {}),
    ("Search", "wm.search_menu", {}),
]


SAFE = {"ed.undo", "ed.redo", "object.delete", "object.duplicate_move", "screen.region_quadview", "view3d.copybuffer", "view3d.pastebuffer",
        "view3d.toggle_xray", "view3d.view_all", "view3d.view_axis", "view3d.view_persportho", "wm.open_mainfile", "wm.read_homefile",
        "wm.save_as_mainfile", "wm.save_mainfile", "wm.search_menu", "wm.window_fullscreen_toggle"}


def allowed(op, props):
    """Whether a stored entry may start this command. A menu file can come from somebody else: Blender's own commands could run a script or open an
    address behind a harmless label, so only those Surfcore offers itself are taken, and none with a path or an option that is not its own."""
    if not isinstance(op, str) or not isinstance(props, dict):
        return False
    if not op.startswith("surfcore."):
        return op in SAFE and set(props) <= ({"type"} if op == "view3d.view_axis" else set())
    if any(k in ("filepath", "directory", "filename", "files") for k in props):
        return False
    if op == "surfcore.palette_tool":               # (it starts the command in its option `op`)
        try:
            inner = json.loads(props.get("props") or "{}")
        except (TypeError, ValueError, RecursionError):
            return False
        return props.get("op") != op and allowed(props.get("op"), inner)
    return True


def commands():
    """Every command a slot can hold: [(shown name, label, op, props)], Surfcore's palette first."""
    from . import mmenus, palette
    out, seen = [], set()

    def add(shown, label, op, props):
        key = (op, json.dumps(props, sort_keys=True))
        if op and key not in seen:
            seen.add(key)
            out.append((shown, label, op, dict(props)))
    tabs = [("Pick", palette.PICK), ("Transform", palette.TRANSFORM), ("Curves", palette.CURVES),
            ("Keypoint", palette.KEYPOINT), ("Blend Curve", palette.BLEND_CURVE), ("Curve Edit", palette.CURVE_EDIT),
            ("Object Edit", palette.OBJECT_EDIT), ("Object Edit", palette.SYMMETRY_DISPLAY), ("Surfaces", palette.SURFACES),
            ("Surface Edit", palette.SURFACE_EDIT), ("Subdivision", palette.SUBDIVISION), ("Mesh", palette.MESH), ("Construction", palette.CONSTRUCTION),
            ("Locators", palette.LOCATORS), ("Evaluate", palette.EVALUATE), ("Qcheck", palette.QCHECK),
            ("Design Helper", palette.DESIGN_HELPER)]
    for tab, table in tabs:
        for e in table:
            if e[0] == "-" or len(e) < 2 or e[1] is None or e[1] == "MENU":
                continue
            if isinstance(e[1], dict):
                add(f"{tab}: {e[0]}", e[0], "surfcore.alias_dispatch", {"name": e[0]})
            else:
                add(f"{tab}: {e[0]}", e[0], e[1], e[2])
    for name in sorted(mmenus.alias_names()):
        item = mmenus.map_command(name, {})
        if item and item["op"]:
            add(f"Alias: {item['label']} ({name})", item["label"], item["op"], item["props"])
    for label, op, props in BLENDER_COMMANDS:
        add(label, label.split(": ", 1)[-1], op, props)
    return out


_items = []                             # kept alive: Blender needs the enum strings to stay


def _command_items(self, context):
    _items.clear()
    for i, (shown, _label, _op, _props) in enumerate(commands()):
        _items.append((str(i), shown, ""))
    return _items


def entry_for(index):
    shown, label, op, props = commands()[int(index)]
    return {"label": label, "op": op, "props": props}


# --------------------------------------------------------------------------- the personal layout

def resolve(entry):
    """A stored entry as a menu item ({"label", "op", "props"}), or None (empty slot)."""
    from . import mmenus
    if not entry:
        return None
    if "alias" in entry:
        return mmenus.alias_item(entry)
    if "tool" in entry:
        from .palette import ALL_TABLES, alias_command
        name = entry["tool"]
        hit = None
        for table in ALL_TABLES:
            for e in table:
                if e[0] == name and len(e) > 2 and e[1] not in (None, "MENU") and not isinstance(e[1], dict):
                    hit = {"label": name, "op": e[1], "props": dict(e[2])}
                    break
            if hit:
                break
        if hit is None:
            ac = alias_command(name)
            hit = {"label": ac[0], "op": ac[1], "props": dict(ac[2])} if ac else mmenus.map_command(name, {})
        if entry.get("label") and hit:
            hit = dict(hit, label=entry["label"])
        return hit
    op, props = entry.get("op"), entry.get("props") or {}
    if op and not allowed(op, props):
        return {"label": str(entry.get("label", "?")) + " (not allowed)", "op": None, "props": {}}
    item = {"label": str(entry.get("label", "?")), "op": op, "props": dict(props)}
    if item["op"] and not _op_exists(item["op"]):
        item = {"label": item["label"] + " (missing)", "op": None, "props": {}}
    return item


def load_personal():
    """{menu: (radial[8], extras[])} from the personal file, or None."""
    p = personal_path()
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        out = {}
        for key in MENUS:
            m = data["menus"][key]
            radial = [resolve(e) for e in (list(m.get("radial", [])) + [None] * 8)[:8]]
            out[key] = (radial, [x for x in (resolve(e) for e in m.get("extra", [])) if x])
        return out
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"surfcore: personal marking menus {p!r} not read: {e!r}")
        return None


_note = {"key": None, "text": ""}


def source_note():
    """", from <Alias set>" when the personal layout came from an Alias profile (read once per change of the file)."""
    p = personal_path()
    try:
        key = (p, os.path.getmtime(p))
        if _note["key"] != key:
            with open(p, encoding="utf-8") as f:
                src = json.load(f).get("from")
            _note["key"], _note["text"] = key, f", from {src['set']}" if src else ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    return _note["text"]


def _as_entry(item):
    if item and item.get("entry"):
        return dict(item["entry"])
    return None if not item else {"label": item["label"], "op": item["op"], "props": dict(item["props"])} \
        if item.get("op") else None


def editable():
    """The layout being edited, as stored entries: the personal file, else a copy of the current layout."""
    from . import mmenus
    p = personal_path()
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if all(k in data.get("menus", {}) for k in MENUS):
                return data
        except (OSError, ValueError):
            pass
    cur = mmenus.current_layout()
    return {"version": 1, "menus": {k: {"radial": [_as_entry(x) for x in (list(cur[k][0]) + [None] * 8)[:8]],
                                        "extra": [e for e in (_as_entry(x) for x in cur[k][1]) if e]}
                                    for k in MENUS}}


def save(data, path=None):
    path = path or personal_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    if path == personal_path():
        _changed()


def _changed():
    from . import mmenus
    mmenus._layout["menus"] = None


def _slot_list(data, menu, slot):
    """(list, index) of a slot: 0..7 radial, 8.. the list under the bottom item."""
    m = data["menus"][menu]
    return (m["radial"], slot) if slot < 8 else (m["extra"], slot - 8)


def assign(menu, slot, entry):
    data = editable()
    lst, i = _slot_list(data, menu, slot)
    if i >= len(lst):
        lst.append(entry)
    else:
        lst[i] = entry
    save(data)


def clear(menu, slot):
    data = editable()
    lst, i = _slot_list(data, menu, slot)
    if slot < 8:
        lst[i] = None
    elif i < len(lst):
        del lst[i]
    save(data)


def rename(menu, slot, label):
    data = editable()
    lst, i = _slot_list(data, menu, slot)
    if i < len(lst) and lst[i]:
        lst[i]["label"] = label
        save(data)


def move(menu, slot, delta):
    """Swap a slot with its neighbour (radial: clockwise +1 / -1, round the circle; list: down / up)."""
    data = editable()
    lst, i = _slot_list(data, menu, slot)
    j = (i + delta) % 8 if slot < 8 else i + delta
    if 0 <= j < len(lst):
        lst[i], lst[j] = lst[j], lst[i]
        save(data)


def reset():
    p = personal_path()
    if os.path.isfile(p):
        os.remove(p)
    _changed()


def _is_alias(path):
    """The file has Alias marking menus in it (and is not one of Surfcore's own)."""
    from .mmalias import read_sets
    try:
        read_sets(path)
        return True
    except ValueError:
        return False


def import_file(path):
    """The menus of an exported file become the personal ones. Returns the labels of entries that are left out (see `allowed`)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        out, refused = {}, []
        for k in MENUS:
            m = data["menus"][k]
            lists = {n: [e if isinstance(e, dict) else None for e in m.get(n) or []] for n in ("radial", "extra")}
            for rows in lists.values():
                for i, e in enumerate(rows):
                    if e and "alias" not in e and "tool" not in e and e.get("op") and not allowed(e["op"], e.get("props") or {}):
                        refused.append(str(e.get("label", "?"))[:60])
                        rows[i] = None
            out[k] = {"radial": (lists["radial"] + [None] * 8)[:8], "extra": [e for e in lists["extra"] if e]}
    except (KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("not a Surfcore marking-menu file (needs menus left, middle, right)") from None
    save({**data, "menus": out})
    return refused


# --------------------------------------------------------------------------- operators

MENU_ITEMS = [("left", "Left (Pick)", "Shift+Ctrl + left mouse button"),
              ("middle", "Middle (Transform)", "Shift+Ctrl + middle mouse button"),
              ("right", "Right (Display)", "Shift+Ctrl + right mouse button")]


class SURFCORE_OT_mm_assign(bpy.types.Operator):
    """Put a command into this marking-menu slot (search the list)"""
    bl_idname = "surfcore.mm_assign"
    bl_label = "Set Marking Menu Command"
    bl_property = "command"
    menu: EnumProperty(items=MENU_ITEMS, options={'HIDDEN'})
    slot: IntProperty(options={'HIDDEN'})
    command: EnumProperty(name="Command", items=_command_items)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        e = entry_for(self.command)
        assign(self.menu, self.slot, e)
        self.report({'INFO'}, f"Marking menu {self.menu}: {e['label']} (saved)")
        _redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_mm_edit(bpy.types.Operator):
    """Edit a marking-menu slot"""
    bl_idname = "surfcore.mm_edit"
    bl_label = "Edit Marking Menu"
    menu: EnumProperty(items=MENU_ITEMS, options={'HIDDEN'})
    slot: IntProperty(options={'HIDDEN'})
    action: EnumProperty(items=[("CLEAR", "Clear", "empty this slot (a list entry is removed)"),
                                ("RENAME", "Rename", "give the command your own name in the menu"),
                                ("ADD", "Add to List", "add an entry to the list under the bottom item"),
                                ("PREV", "Move Back", "swap with the slot before it"),
                                ("NEXT", "Move On", "swap with the slot after it"),
                                ("RESET", "Reset", "delete the personal layout: back to the Alias layout")],
                         options={'HIDDEN'})
    label: StringProperty(name="Name", default="")

    @classmethod
    def description(cls, context, props):
        return {"CLEAR": "Empty this slot (a list entry is removed)", "RENAME": "Your own name for this command",
                "ADD": "Add a command to the list under the bottom item", "PREV": "Swap with the slot before it",
                "NEXT": "Swap with the slot after it",
                "RESET": "Delete your personal marking menus: back to the Alias (or built-in) layout"}[props.action]

    def invoke(self, context, event):
        if self.action == "RENAME":
            data = editable()
            lst, i = _slot_list(data, self.menu, self.slot)
            self.label = (lst[i] or {}).get("label", "") if i < len(lst) else ""
            return context.window_manager.invoke_props_dialog(self)
        if self.action == "ADD":
            n = len(editable()["menus"][self.menu]["extra"])
            return bpy.ops.surfcore.mm_assign('INVOKE_DEFAULT', menu=self.menu, slot=8 + n)
        if self.action == "RESET":
            return context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, "label")

    def execute(self, context):
        if self.action == "CLEAR":
            clear(self.menu, self.slot)
        elif self.action == "RENAME":
            rename(self.menu, self.slot, self.label.strip() or "?")
        elif self.action in ("PREV", "NEXT"):
            move(self.menu, self.slot, -1 if self.action == "PREV" else 1)
        elif self.action == "RESET":
            reset()
            self.report({'INFO'}, "Marking menus: personal layout deleted, the Alias layout is back")
        _redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_mm_export(bpy.types.Operator):
    """Save a copy of your marking menus to a file (a backup, or for another computer)"""
    bl_idname = "surfcore.mm_export"
    bl_label = "Export Marking Menus"
    filepath: StringProperty(subtype='FILE_PATH', default="surfcore_marking_menus.json")
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        path = bpy.path.ensure_ext(self.filepath, ".json")
        save(editable(), path)
        self.report({'INFO'}, f"Marking menus exported to {path}")
        return {'FINISHED'}


class SURFCORE_OT_mm_import(bpy.types.Operator):
    """Use the marking menus of a file exported before (they become your personal marking menus). An Alias profile is taken too"""
    bl_idname = "surfcore.mm_import"
    bl_label = "Import Marking Menus"
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.json;*.aps", options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            if _is_alias(self.filepath):
                return bpy.ops.surfcore.mm_import_alias('EXEC_DEFAULT', filepath=self.filepath)
            refused = import_file(self.filepath)
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Import Marking Menus: {e}")
            return {'CANCELLED'}
        if refused:
            self.report({'WARNING'}, "Marking menus imported without commands that are not Surfcore's: " + ", ".join(refused[:5])
                        + (" ..." if len(refused) > 5 else ""))
        else:
            self.report({'INFO'}, "Marking menus imported (saved as your personal marking menus)")
        _redraw(context)
        return {'FINISHED'}


def _redraw(context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            a.tag_redraw()


def draw_editor(layout, context):
    """The marking-menu editor (palette Settings and the add-on preferences)."""
    from . import mmenus
    wm = context.window_manager
    box = layout.box()
    col = box.column(align=True)
    personal = os.path.isfile(personal_path())
    col.label(text="Marking Menus: " + (("personal (saved)" + source_note()) if personal else mmenus._layout.get("source") or "Alias"),
              icon='USER' if personal else 'PREFERENCES')
    col.row(align=True).prop(wm, "surfcore_mm_menu", expand=True)
    key = wm.surfcore_mm_menu
    radial, extra = mmenus.current_layout()[key]
    radial = (list(radial) + [None] * 8)[:8]
    grid = box.column(align=True)
    for i, item in enumerate(radial):
        _slot_row(grid, key, i, SLOTS[i], item)
    if True:
        box.label(text="List under S:")
        lc = box.column(align=True)
        for j, item in enumerate(extra):
            _slot_row(lc, key, 8 + j, f"{j + 1}", item)
        op = lc.operator("surfcore.mm_edit", text="Add to List", icon='ADD')
        op.menu, op.slot, op.action = key, 8, "ADD"
    row = box.row(align=True)
    row.operator("surfcore.mm_export", icon='EXPORT')
    row.operator("surfcore.mm_import", icon='IMPORT')
    box.operator("surfcore.mm_import_alias", icon='IMPORT')
    op = box.operator("surfcore.mm_edit", text="Reset to Alias Layout", icon='LOOP_BACK')
    op.menu, op.slot, op.action = key, 0, "RESET"
    op.label = ""
    if personal:
        box.label(text=os.path.basename(personal_path()) + " in Blender's config folder", icon='FILE')


def _slot_row(col, key, slot, name, item):
    row = col.row(align=True)
    sub = row.row()
    sub.ui_units_x = 1.6
    sub.label(text=name)
    op = row.operator("surfcore.mm_assign", text=(item or {}).get("label") or "(empty)")
    op.menu, op.slot = key, slot
    for action, icon in (("RENAME", 'GREASEPENCIL'), ("PREV", 'TRIA_UP'), ("NEXT", 'TRIA_DOWN'), ("CLEAR", 'X')):
        o = row.operator("surfcore.mm_edit", text="", icon=icon)
        o.menu, o.slot, o.action = key, slot, action


CLASSES = (SURFCORE_OT_mm_assign, SURFCORE_OT_mm_edit, SURFCORE_OT_mm_export, SURFCORE_OT_mm_import)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.surfcore_mm_menu = EnumProperty(name="Marking Menu", items=MENU_ITEMS, default="left")


def unregister():
    if hasattr(bpy.types.WindowManager, "surfcore_mm_menu"):
        del bpy.types.WindowManager.surfcore_mm_menu
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
