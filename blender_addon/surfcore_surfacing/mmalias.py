# SPDX-License-Identifier: GPL-3.0-or-later
"""Marking menus of an Alias user: read the sets of an Alias profile and take one over as the personal marking menus.

Alias (2024 and later) keeps them as JSON: a set is a "layout.menulevel" whose keys MmLeft, MmMiddle and MmRight name its
menu for each mouse button; a menu's entries are the eight radial places clockwise from the top, then the list. An entry has
the command (instanceOf), the user's own name for it (title) and the values of its option box ("symbols"). The sets are looked
for anywhere in the file, so a whole User Profile.json, an exported profile and a set exported alone are read alike; a packed
file (.aps) is searched for JSON files. Older Alias versions wrote another format: those are refused with a hint.

Only names and option values are taken from the file; which operator an entry starts comes from Surfcore's own tables
(mmenus.map_command). Stored entry: {"alias": command, "label": name, "symbols": {...}}: it is looked up each time, so a
command that Surfcore does not have yet starts working when it gets the tool.
"""
import io
import json
import os
import shutil
import zipfile

import bpy
from bpy.props import EnumProperty, StringProperty

BUTTONS = (("left", "MmLeft"), ("middle", "MmMiddle"), ("right", "MmRight"))
MAX_BYTES = 64 * 1024 * 1024
WITH_OPTIONS = {"Component", "DisplayControl", "Extend", "CurveOnSurf", "Locator"}     # their option values are used
BACKUP_NAME = "marking_menus_before_import.json"
OLD_FORMAT = ("no Alias marking menus found in this file. A profile of an Alias version before 2024 has to be taken over by a newer "
              "Alias first (Preferences > User Preferences > Import and Merge); then choose that Alias' User Profile.json")


# --------------------------------------------------------------------------- reading

def _children(n):
    c = n.get("__children__")
    return [x for x in c if isinstance(x, dict)] if isinstance(c, list) else []


def _text(v, limit=60):
    return " ".join("".join(ch if ch.isprintable() else " " for ch in v).split())[:limit] if isinstance(v, str) else ""


def value(v):
    """The value of an option: Alias writes some as ["bounded", lowest, highest, value]."""
    return v[-1] if isinstance(v, list) and len(v) == 4 and v[0] == "bounded" else v


def _entry(it):
    """A menu entry as stored entry; None: an empty place (Alias' Blank)."""
    cmd = _text(it.get("instanceOf") or it.get("functionName") or it.get("__name__")).split("#")[0]
    if not cmd or cmd.startswith("ShelfExtras_"):
        return None
    label = _text(it.get("title"))
    e = {"alias": cmd, "label": label[:1].upper() + label[1:]}
    if cmd in WITH_OPTIONS:
        syms = {k: value(v) for c in _children(it) if c.get("__name__") == "symbols" for k, v in c.items() if not k.startswith("__")}
        syms = {k: v for k, v in syms.items() if isinstance(v, (int, float))}
        if syms:
            e["symbols"] = syms
    return e


def _entries(menu):
    out = []
    for it in _children(menu):
        if it.get("__type__") == "layout.menu":             # a menu inside the menu: its entries go into the list
            out += _entries(it)
        else:
            out.append(_entry(it))
    return out


def _sets_in(data):
    """([set], [(workspace, its set's name)], the workspace in use first) of a parsed JSON file; a set: name, title,
    menus {button: [entry or None]}."""
    sets, used, stack = [], [], [data]
    while stack:                                            # (no recursion: the file may be nested as deep as it likes)
        n = stack.pop()
        if isinstance(n, list):
            stack.extend(reversed(n))
            continue
        if not isinstance(n, dict):
            continue
        for w in _children(n):                              # Workspaces > a workspace > Config
            for c in _children(w):
                if c.get("__name__") == "Config" and isinstance(c.get("MarkingMenu"), str):
                    at = 0 if n.get("active_workspace") == w.get("__name__") else len(used)
                    used.insert(at, (_text(w.get("Name")) or _text(w.get("__name__")), c["MarkingMenu"]))
        if any(k in n for _b, k in BUTTONS):
            menus = _children(n)
            by_name = {m.get("__name__"): m for m in menus}
            found = {b: by_name.get(n.get(k)) for b, k in BUTTONS}
            if not any(found.values()) and len(menus) >= 3:
                found = dict(zip((b for b, _k in BUTTONS), menus))
            if any(found.values()):
                name = _text(n.get("__name__")) or "Marking Menus"
                sets.append({"name": name, "title": _text(n.get("title")) or name,
                             "menus": {b: _entries(m) if m else [] for b, m in found.items()}})
                continue
        c = n.get("__children__")
        stack.append(c if isinstance(c, list) else [v for v in n.values() if isinstance(v, (dict, list))])
    return sets, used


def _json_parts(path):
    """The JSON files in a file: itself, or those packed in it."""
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("the file is too large for an Alias profile")
    with open(path, "rb") as f:
        raw = f.read()
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        return [raw]
    parts, room = [], MAX_BYTES
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for i in z.infolist():
            if i.is_dir() or i.file_size > room:
                continue
            with z.open(i) as f:
                data = f.read(room + 1)
            room -= len(data)
            if room < 0:
                raise ValueError("the packed file is too large for an Alias profile")
            parts.append(data)
    return parts


def read_sets(path):
    """The marking menu sets of an Alias file: ([set], name of the set in use); a set's "used": the workspaces that use it.
    ValueError when there are none."""
    sets, used = [], []
    try:
        parts = _json_parts(path)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as e:       # damaged, with a password ...
        raise ValueError(f"the packed file cannot be read ({e})") from None
    for raw in parts:
        try:
            s, u = _sets_in(json.loads(raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")))
        except (ValueError, RecursionError):                # (UnicodeDecodeError is a ValueError)
            continue
        sets += s
        used += u
    if not sets:
        raise ValueError(OLD_FORMAT)
    seen = {}
    for s in sets:                                          # the same name twice (packed files): both stay choosable
        k = seen[s["name"]] = seen.get(s["name"], 0) + 1
        if k > 1:
            s["name"] += f" ({k})"
        s["used"] = [w for w, name in used if name == s["name"]]
    names = [s["name"] for s in sets]
    return sets, next((name for _w, name in used if name in names), names[0])


def pick_set(sets, active, name=""):
    """The set of this name (or title), else the one in use."""
    for want in (name, active):
        for s in sets:
            if want and want in (s["name"], s["title"]):
                return s
    return sets[0]


def split(entries):
    """(the eight radial places, the list below them); empty places of the list are left out."""
    return (list(entries) + [None] * 8)[:8], [e for e in entries[8:] if e]


def items_of(s):
    """{button: (radial, extras)} of a set as menu items."""
    from .mmenus import alias_item
    out = {}
    for b, _k in BUTTONS:
        radial, extra = split(s["menus"][b])
        out[b] = ([alias_item(e) for e in radial], [x for x in map(alias_item, extra) if x])
    return out


def missing(s):
    """The names of the entries whose command Surfcore does not have, each once."""
    out = []
    for radial, extra in items_of(s).values():
        out += [i["label"].replace(" (later)", "") for i in radial + extra if i and i["op"] is None]
    return list(dict.fromkeys(out))


def layout_of(s, path):
    """A set as personal marking menus (the file format of mmedit.py)."""
    menus = {}
    for b, _k in BUTTONS:
        radial, extra = split(s["menus"][b])
        menus[b] = {"radial": radial, "extra": extra}
    return {"version": 1, "menus": menus, "from": {"set": s["title"], "file": os.path.basename(path)}}


def take_over(path, name=""):
    """Make a set of an Alias file the personal marking menus; returns (set, number of entries, missing names, backup or "").
    Personal marking menus there were before are kept in a file beside them."""
    from . import mmedit
    sets, active = read_sets(path)
    if name and not any(name in (s["name"], s["title"]) for s in sets):
        raise ValueError(f"no marking menu set {name!r} in the file (there are: {', '.join(s['name'] for s in sets)})")
    s = pick_set(sets, active, name)
    own, kept = mmedit.personal_path(), ""
    if os.path.isfile(own):
        kept = os.path.join(os.path.dirname(own), BACKUP_NAME)
        shutil.copyfile(own, kept)
    mmedit.save(layout_of(s, path))
    return s, sum(1 for m in s["menus"].values() for e in m if e), missing(s), kept


# --------------------------------------------------------------------------- operators

_file = {"key": None, "sets": [], "active": ""}
_enum = []                              # kept alive: Blender needs the enum strings to stay


def _load(path):
    """The sets of the chosen file (read once per change of the file; the dialog draws often)."""
    key = (path, os.path.getmtime(path))
    if _file["key"] != key:
        _file["sets"], _file["active"] = read_sets(path)
        _file["key"] = key
    return _file["sets"], _file["active"]


def _set_items(self, context):
    try:
        sets, _active = _load(self.filepath)
    except (OSError, ValueError):
        sets = []
    _enum[:] = [(str(i), s["title"], s["name"]) for i, s in enumerate(sets)] or [("0", "None", "")]
    return _enum


def _finish(op, context, path, name):
    try:
        s, n, gone, kept = take_over(path, name)
    except (OSError, ValueError) as e:
        op.report({'WARNING'}, f"Import Alias Marking Menus: {e}")
        return {'CANCELLED'}
    text = f"{s['title']}: {n} entries taken over"
    if gone:
        text += f"; not in Surfcore yet: {', '.join(gone)}"
    if kept:
        text += f"; your marking menus before are kept in {os.path.basename(kept)}"
    op.report({'INFO'}, text)
    from .mmedit import _redraw
    _redraw(context)
    return {'FINISHED'}


class SURFCORE_OT_mm_import_alias(bpy.types.Operator):
    """Take over the marking menus of an Alias user: choose the User Profile.json (or an exported profile), then one of its
    marking menu sets. They become your personal marking menus, with the names the user gave them"""
    bl_idname = "surfcore.mm_import_alias"
    bl_label = "Import Alias Marking Menus"
    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.json;*.aps", options={'HIDDEN'})
    set_name: StringProperty(name="Marking Menu Set", options={'HIDDEN', 'SKIP_SAVE'},
                             description="For scripts: the set to take over; empty: the dialog asks (without a window: the set in use)")

    def invoke(self, context, event):
        if not self.filepath:
            from .mmenus import default_pref_file
            self.filepath = default_pref_file()             # opens in Alias' own folder where there is one
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        try:
            _load(path)
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Import Alias Marking Menus: {e}")
            return {'CANCELLED'}
        if self.set_name or bpy.app.background:
            return _finish(self, context, path, self.set_name)
        bpy.ops.surfcore.mm_alias_set('INVOKE_DEFAULT', filepath=path)
        return {'FINISHED'}


class SURFCORE_OT_mm_alias_set(bpy.types.Operator):
    """Choose which of the file's marking menu sets to take over"""
    bl_idname = "surfcore.mm_alias_set"
    bl_label = "Import Alias Marking Menus"
    filepath: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    chosen: EnumProperty(name="Marking Menu Set", items=_set_items, options={'SKIP_SAVE'})

    def _set(self):
        return _load(self.filepath)[0][int(self.chosen)]

    def invoke(self, context, event):
        try:
            sets, active = _load(self.filepath)
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Import Alias Marking Menus: {e}")
            return {'CANCELLED'}
        self.chosen = str(next((i for i, s in enumerate(sets) if s["name"] == active), 0))
        return context.window_manager.invoke_props_dialog(self, width=620, confirm_text="Import")

    def draw(self, context):
        from . import mmedit
        lay = self.layout
        try:
            s = self._set()
        except (OSError, ValueError, IndexError) as e:
            lay.label(text=str(e), icon='ERROR')
            return
        lay.label(text=os.path.basename(self.filepath), icon='FILE')
        lay.prop(self, "chosen")
        if s["used"]:
            lay.label(text="Used by the Workspace " + ", ".join(s["used"]))
        row = lay.row()
        for (b, name, _tip), (radial, extra) in zip(mmedit.MENU_ITEMS, items_of(s).values()):
            col = row.box().column(align=True)
            col.label(text=name)
            for place, i in list(zip(mmedit.SLOTS, radial)) + [("", x) for x in extra]:
                r = col.split(factor=0.16)
                r.label(text=place)
                r = r.row()
                r.enabled = bool(i and i["op"])
                r.label(text=i["label"] if i else "Empty")
        gone = missing(s)
        if gone:
            from .floatopts import wrapped
            col = lay.column(align=True)
            for k, line in enumerate(wrapped("Not in Surfcore yet, shown grey in the menus: " + ", ".join(gone), 540)):
                col.label(text=line, icon='INFO' if k == 0 else 'BLANK1')
        if os.path.isfile(mmedit.personal_path()):
            lay.label(text="Your marking menus of now are kept as " + BACKUP_NAME, icon='FILE_BACKUP')

    def execute(self, context):
        try:
            name = self._set()["name"]
        except (OSError, ValueError, IndexError) as e:
            self.report({'WARNING'}, f"Import Alias Marking Menus: {e}")
            return {'CANCELLED'}
        return _finish(self, context, self.filepath, name)


SHADES = {"DiagnosticShade_Zebra": ("Horizontal/Vertical", "surfcore_zebra"),
          "DiagnosticShade_CurvatureEvaluation": ("Curvature Evaluation", "surfcore_curv_eval"),
          "DiagnosticShade_SaddleHightlight": ("Isophotes", "surfcore_iso_eval"),
          "DiagnosticShade_IsoAngle": ("Iso Angle", "surfcore_isoang_eval"),
          "DiagnosticShade_LightTunnel": ("Light Tunnel", "surfcore_tunnel"),
          "DiagnosticShade_UserDefinedTexture": ("User Defined Texture", "surfcore_usertex"),
          "DiagnosticShade_BoxMode": ("Box Mode", "surfcore_boxmode"),
          "DiagnosticShade_RandomColor": ("Random Color", "surfcore_random_color"),
          "DiagnosticShade_ClayAO": ("Clay w/ AO", "surfcore_clay")}


class SURFCORE_OT_diagnostic_shade(bpy.types.Operator):
    """Switch a diagnostic shade on (chosen again: off); Shading Off ends whichever is on"""
    bl_idname = "surfcore.diagnostic_shade"
    bl_label = "Diagnostic Shade"
    bl_options = {'REGISTER', 'UNDO'}
    shade: EnumProperty(name="Shade", items=[("OFF", "Shading Off", "")] + [(p, n, "") for n, p in SHADES.values()], default="OFF")

    def execute(self, context):
        from . import shades_off
        if self.shade == "OFF":
            shades_off(context.scene, None)
        else:
            setattr(context.scene, self.shade, not getattr(context.scene, self.shade))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mm_import_alias, SURFCORE_OT_mm_alias_set, SURFCORE_OT_diagnostic_shade)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
