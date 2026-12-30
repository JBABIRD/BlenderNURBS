# SPDX-License-Identifier: GPL-3.0-or-later
"""History Visualizer (Alias 2027: Windows > History Visualizer): its node graph, the Settings menu, Suspend / Resume Global
and the presets of the More menu (the window itself and the rest of the More menu are in menutools.py).

Alias' help: the window "displays the construction history of objects in your scene as a node graph of connected input
geometry, tool commands, and output nodes", left to right. Selecting an input node picks the input geometry, selecting a
tool node picks the object it created, double-clicking a tool node opens Query Edit, Shift-click selects a node and all
connected nodes. Icon bar: Suspend History, Delete Selected, Show All / Show Picked / Show By Layer, Filter (shows or
hides nodes: Inputs, Outputs, each command, Errors), Search, Settings, More. Settings: Fit Window, Reset, Compress Outputs ("each tool's outputs as
one compressed node"), Collapse All / Expand All (a node's connections collapsed to one, "Multiple connections"), View
Options (zoom to the filtered nodes and dim the others), Pan With MMB, Hide Window on Replace. More: Suspend Global /
Resume Global ("suspends or resumes history updates for all objects": here Surfcore's Suspend / Resume Rebuilds of the
Construction History Functions), Create New Preset ("saves the selected tool node's history as a preset file": its
active settings, not its input geometry), Assign Preset (only on tool nodes of the same type; else an error on the prompt
line), Set Preset Directories (at least one folder always; the one that receives new presets is chosen; invalid paths are
flagged).

Here the graph is drawn in the popup as columns by depth: input geometry in the first column, each object with history
as a tool node (its tool's name, its inputs listed) and its geometry in the next columns, an object built from it further
right. The depth of an object is one more than the deepest of its inputs. Seen in Alias 2027.1 (2026-12-22,
alias_check/HISTORY_VISUALIZER_2027.md): All / Picked / By Layer, Search and Filter, the menus' entries. Different here: the layout (Alias draws free nodes with lines and lets them be dragged; here columns of boxes, the links written in
the tool nodes), what Show By Layer shows (the objects of the active layer and what they are connected to), the defaults
of View Options and Compress Outputs, the preset file's contents (JSON, extension .hpreset) and its folder (Presets
in Surfcore's config folder). A popup cannot pan, zoom or drag, and draws a node only dimmed or not: the graph with free nodes and lines,
Pan With MMB, Node Tree Transparency and Hide Window on Replace are in histgraph.py.
"""
import json
import os
import re

import bpy

from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

PRESET_EXT = ".hpreset"
PRESET_FORMAT = "surfcore history preset 1"
MAX_NODES = 80                    # nodes drawn in the popup (the rest counted)


# --------------------------------------------------------------------------- the graph

def _run_of(name):
    """The run of a tool that built `name` (its sc_tool's run id), or None."""
    ob = bpy.data.objects.get(name)
    try:
        rec = json.loads(ob["sc_tool"]) if ob is not None and "sc_tool" in ob else None
    except (TypeError, ValueError):
        return None
    return rec.get("run") if isinstance(rec, dict) else None


def _kind_label(name):
    from .history import history_kind
    ob = bpy.data.objects.get(name)
    k = history_kind(ob) if ob is not None else None
    return str(k).replace("sc_", "").upper() if k else "HISTORY"


def connected(roots, ins, outs, depth=8):
    """The names in the graphs of `roots`: what they were built from and what was built from them (`depth` steps each
    way), and the inputs of every object with history among them."""
    seen = set()
    for table in (ins, outs):
        front = [n for n in roots]
        for _ in range(depth + 1):
            nxt = []
            for n in front:
                if (n, id(table)) in seen:
                    continue
                seen.add((n, id(table)))
                nxt += table.get(n, [])
            front = nxt
    names = {n for n, _t in seen}
    names |= {i for n in list(names) for i in ins.get(n, [])}
    return names


def graph(roots, ins, outs, compress=False, labels=None, runs=None, depth=8):
    """The node graph of `roots`' histories, columns left to right: geometry nodes in even columns, tool nodes in odd ones
    (the tool node of an object one column left of it). A node is a dict: kind ("GEOMETRY", "TOOL", "OUTPUTS"), key, label,
    names (the objects it stands for), inputs (keys of the nodes linked into it). Compress Outputs: the objects one run of
    a tool built are one tool node and one node of its outputs. `labels`, `runs`: {name: tool name / run id} (looked up in
    the file when None). Returns the list of columns."""
    names = connected(roots, ins, outs, depth)
    level = {}

    def lev(n, stack=()):
        if n in level:
            return level[n]
        if n in stack:                                    # (a loop of links: cut there)
            return 0
        ii = [i for i in ins.get(n, []) if i in names]
        level[n] = 1 + max(lev(i, stack + (n,)) for i in ii) if ii else 0
        return level[n]
    for n in sorted(names):
        lev(n)
    labels = labels if labels is not None else {n: _kind_label(n) for n in names if n in ins}
    runs = runs if runs is not None else {n: _run_of(n) for n in names if n in ins}
    group = {}                                            # name -> the key of the geometry node standing for it
    tools = {}                                            # tool node key -> node
    geo = {}
    by_run = {}
    if compress:
        for n in names:
            if n in ins and runs.get(n):
                by_run.setdefault(runs[n], []).append(n)
        by_run = {r: sorted(v) for r, v in by_run.items() if len(v) > 1}
    for r, members in by_run.items():
        for n in members:
            group[n] = "outs:" + r
    for n in sorted(names):
        key = group.get(n, n)
        if key not in geo:
            members = by_run[key[5:]] if key != n else [n]
            col = 2 * max(level[m] for m in members)
            geo[key] = {"kind": "OUTPUTS" if key != n else "GEOMETRY", "key": key, "col": col, "names": members,
                        "label": f"{len(members)} outputs" if key != n else n, "inputs": []}
        if n in ins:
            tkey = "tool:" + (key[5:] if key != n else n)
            t = tools.get(tkey)
            if t is None:
                t = tools[tkey] = {"kind": "TOOL", "key": tkey, "col": geo[key]["col"] - 1, "names": [],
                                   "label": labels.get(n, "HISTORY"), "inputs": []}
                geo[key]["inputs"].append(tkey)
            t["names"].append(n)
            for i in ins[n]:
                k = group.get(i, i)
                if k not in t["inputs"] and k not in t["names"] and i not in t["names"]:
                    t["inputs"].append(k)
    for t in tools.values():                              # a tool node one column right of its deepest input
        t["col"] = max([t["col"]] + [geo[k]["col"] + 1 for k in t["inputs"] if k in geo])
        t["inputs"] = [k for k in t["inputs"] if k in geo]
    for g in geo.values():
        g["col"] = max([g["col"]] + [tools[k]["col"] + 1 for k in g["inputs"]])
    cols = {}
    for node in list(geo.values()) + list(tools.values()):
        cols.setdefault(node["col"], []).append(node)
    return [sorted(cols.get(c, []), key=lambda d: d["label"]) for c in range(max(cols) + 1)] if cols else []


def filtered(columns, text, inputs=True, outputs=True, hidden=(), errors=False):
    """Search and Filter: the tool nodes whose tool name holds `text` and is not in `hidden` (Errors: only those with an error in
    their history), the geometry linked to them and the tool nodes' outputs; without the nodes that are only inputs, or without
    the outputs. Returns the set of keys that pass (all of them when nothing is filtered)."""
    nodes = [n for c in columns for n in c]
    text, hidden = text.strip().lower(), set(hidden)
    out = {n["key"] for n in nodes}
    if text or hidden or errors:
        tools = [n for n in nodes if n["kind"] == "TOOL" and text in n["label"].lower() and n["label"] not in hidden
                 and (not errors or any(has_error(m) for m in n["names"]))]
        out = {t["key"] for t in tools} | {k for t in tools for k in t["inputs"]}
        out |= {n["key"] for n in nodes if n["kind"] != "TOOL" and set(n["inputs"]) & out}
    if not inputs:
        out -= {n["key"] for n in nodes if n["kind"] != "TOOL" and not n["inputs"]}
    if not outputs:
        out -= {n["key"] for n in nodes if n["kind"] != "TOOL" and n["inputs"]}
    return out


def has_error(name):
    """An object whose history failed (its report says so) or names an input that is gone."""
    from .menutools import dependency_map
    ob = bpy.data.objects.get(name)
    if ob is not None and str(ob.get("sc_report", "")).startswith("History:"):
        return True
    return any(i not in bpy.data.objects for i in dependency_map()[0].get(name, []))


def hidden_commands(s):
    try:
        return set(json.loads(s.hidden_commands))
    except ValueError:
        return set()


def is_filtered(s):
    return bool(s.filter.strip() or not s.show_inputs or not s.show_outputs or hidden_commands(s) or s.errors)


def roots_of(context, show):
    """The objects whose graphs are shown: Show All (every object with history), Show Picked, Show By Layer (the
    objects of the active layer that have history or are an input)."""
    from .menutools import _picked, dependency_map
    ins, outs = dependency_map()
    if show == "ALL":
        return sorted(ins), ins, outs
    if show == "LAYER":
        coll = context.view_layer.active_layer_collection.collection
        return sorted(o.name for o in coll.objects if o.name in ins or o.name in outs), ins, outs
    return [o.name for o in _picked(context)], ins, outs


# --------------------------------------------------------------------------- Settings (kept for the session)

class SurfcoreHistVizSettings(bpy.types.PropertyGroup):
    show: EnumProperty(name="Show", default="ALL",
                       items=[("ALL", "All", "Show the construction history of every object"),
                              ("PICKED", "Picked", "Show the construction history of the picked objects"),
                              ("LAYER", "By Layer", "Show the construction history of the objects on the current layer")])
    filter: StringProperty(name="Search", default="", description="Show only the tool nodes with this name (and their "
                           "inputs and outputs)")
    show_inputs: BoolProperty(name="Inputs", default=True, description="Show the input geometry")
    show_outputs: BoolProperty(name="Outputs", default=True, description="Show the geometry the tools made")
    errors: BoolProperty(name="Errors", default=False, description="Show only the tools whose history has an error")
    hidden_commands: StringProperty(default="[]", options={'HIDDEN'})    # Filter: the tool names switched off (JSON)
    fit_window: BoolProperty(name="Fit Window", default=True,
                             description="Widen the window so that all left-to-right connections are visible")
    compress_outputs: BoolProperty(name="Compress Outputs", default=False,
                                   description="Show each tool's outputs as one compressed node")
    zoom_filtered: BoolProperty(name="Zoom to Filtered Nodes", default=True,
                                description="Show only the filtered nodes; off: the others are dimmed")
    transparency: FloatProperty(name="Node Tree Transparency", default=0.4, min=0.0, max=1.0, subtype='FACTOR',
                                description="How far the nodes that are not filtered are dimmed in the node graph")
    pan_mmb: BoolProperty(name="Pan With MMB", default=False, description="Drag with the middle mouse button to pan the node graph")
    hide_on_replace: BoolProperty(name="Hide Window on Replace", default=False,
                                  description="Close the node graph's window when an input was replaced")
    collapsed: StringProperty(default="[]", options={'HIDDEN'})          # keys of collapsed nodes (JSON)
    collapse_all: BoolProperty(default=False, options={'HIDDEN'})


def settings(context):
    return context.window_manager.surfcore_histviz


def is_collapsed(s, key):
    try:
        keys = set(json.loads(s.collapsed))
    except ValueError:
        keys = set()
    return (key not in keys) if s.collapse_all else (key in keys)


class SURFCORE_OT_histviz_view(bpy.types.Operator):
    """History Visualizer > Settings: Reset, Collapse All, Expand All, or a node's caret"""
    bl_idname = "surfcore.histviz_view"
    bl_label = "History Visualizer View"
    bl_options = {'INTERNAL'}

    action: EnumProperty(items=[("RESET", "Reset", "Restore the default layout and settings"),
                                ("FIT", "Fit Window", "Show all nodes of the node graph"),
                                ("COLLAPSE_ALL", "Collapse All", "Collapse every node's connections to one"),
                                ("EXPAND_ALL", "Expand All", "Show every connection of every node"),
                                ("TOGGLE", "Collapse", "Collapse or expand this node's connections")], default="RESET")
    key: StringProperty(default="", options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        return {"RESET": "Reset (Alias): restores the default node layout",
                "FIT": "Fit Window (Alias): all nodes visible",
                "COLLAPSE_ALL": "Collapse All (Alias): every node's connections collapsed to one (\"Multiple connections\")",
                "EXPAND_ALL": "Expand All (Alias): every node expanded, as the default",
                "TOGGLE": "Collapse or expand this node's connections"}[props.action]

    def execute(self, context):
        from . import histgraph
        s = settings(context)
        if self.action == "RESET":
            for p in ("show", "filter", "fit_window", "compress_outputs", "zoom_filtered", "collapsed", "collapse_all",
                      "show_inputs", "show_outputs", "errors", "hidden_commands"):
                s.property_unset(p)
            histgraph.view_changed("RESET")
        elif self.action == "FIT":
            histgraph.view_changed("FIT")
        elif self.action in ("COLLAPSE_ALL", "EXPAND_ALL"):
            s.collapsed, s.collapse_all = "[]", self.action == "COLLAPSE_ALL"
        else:
            keys = set(json.loads(s.collapsed or "[]"))
            keys ^= {self.key}
            s.collapsed = json.dumps(sorted(keys))
        for w in context.window_manager.windows:
            for a in w.screen.areas:
                a.tag_redraw()
        return {'FINISHED'}


# --------------------------------------------------------------------------- Suspend / Resume Global

class SURFCORE_OT_history_global(bpy.types.Operator):
    """Suspend Global / Resume Global (Alias: History Visualizer): suspends or resumes construction history updates for
    all objects (Surfcore's Suspend / Resume Rebuilds)"""
    bl_idname = "surfcore.history_global"
    bl_label = "Suspend Global"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(name="Action", default="SUSPEND",
                         items=[("SUSPEND", "Suspend Global", "Suspends construction history updates for all objects"),
                                ("RESUME", "Resume Global", "Resumes construction history updates for all objects")])

    @classmethod
    def description(cls, context, props):
        return {"SUSPEND": "Suspend Global (Alias): suspends construction history updates for all objects",
                "RESUME": "Resume Global (Alias): resumes construction history updates for all objects; what changed "
                          "meanwhile is brought up to date"}[props.action]

    def execute(self, context):
        from .history import resume, suspended
        scene = context.scene
        if self.action == "SUSPEND":
            if suspended(scene):
                self.report({'INFO'}, "Suspend Global: construction history updates are already suspended")
                return {'CANCELLED'}
            scene.surfcore_history_suspended = True
            self.report({'INFO'}, "Suspend Global: objects with history keep their shape until Resume Global")
            return {'FINISHED'}
        if not suspended(scene):
            self.report({'INFO'}, "Resume Global: construction history updates are not suspended")
            return {'CANCELLED'}
        n = resume(scene)
        self.report({'INFO'}, f"Resume Global: {n} changed input(s) brought up to date")
        return {'FINISHED'}


# --------------------------------------------------------------------------- presets

def _config_folder():
    return bpy.utils.user_resource('CONFIG', path="surfcore", create=True)


def _dirs_file():
    return os.path.join(_config_folder(), "history_preset_dirs.json")


def preset_dirs():
    """(folders, index of the one that receives new presets). The default: Presets in Surfcore's config folder."""
    try:
        with open(_dirs_file(), encoding="utf-8") as f:
            d = json.load(f)
        dirs, cur = [str(x) for x in d["dirs"]], int(d.get("current", 0))
    except (OSError, ValueError, KeyError, TypeError):
        dirs, cur = [], 0
    if not dirs:
        dirs, cur = [os.path.join(_config_folder(), "Presets")], 0
    return dirs, min(max(cur, 0), len(dirs) - 1)


def set_preset_dirs(dirs, current=0):
    """Store the preset folders; at least one always stays."""
    if not dirs:
        raise ValueError("at least one preset folder must exist")
    with open(_dirs_file(), "w", encoding="utf-8") as f:
        json.dump({"dirs": list(dirs), "current": min(max(int(current), 0), len(dirs) - 1)}, f, indent=1)


def presets():
    """[(name, path)] of the preset files in every preset folder."""
    out = []
    for d in preset_dirs()[0]:
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith(PRESET_EXT):
                    out.append((f[:-len(PRESET_EXT)], os.path.join(d, f)))
    return out


def _settings_of(idname, options):
    """A tool's active settings: its options without the hidden ones and those of one result only (view direction,
    picks, extensions); lengths (SKIP_SAVE as well, see units.real_lengths) stay."""
    from .history import _cls, _props
    try:
        props = {p.identifier: p for p in _props(idname)}
    except (AttributeError, ValueError):
        return dict(options)
    lengths = getattr(_cls(idname), "_sc_length_defaults", {})
    return {k: v for k, v in options.items() if k in props and not props[k].is_hidden
            and (k in lengths or not props[k].is_skip_save)}


def preset_of(ob):
    """The preset of the tool node that built `ob` (dict), or None (no history a preset can hold)."""
    from .history import TOOL_KEY, _json, editable_options, history_kind, history_spec
    rec = _json(ob, TOOL_KEY)
    spec = history_spec(ob)
    if not rec and not spec:
        return None
    out = {"format": PRESET_FORMAT, "tool": str(history_kind(ob) or "")}
    if rec and rec.get("op"):
        out["op"] = rec["op"]
        out["options"] = _settings_of(rec["op"], rec.get("options") or {})
    if spec:                                            # (lengths in metres, as the tools' options)
        from .units import to_metres
        out["history"] = {k: to_metres(v) if kind == "LENGTH" else v for k, kind, v in editable_options(spec)}
    return out


def _file_name(name):
    name = re.sub(r"[^\w\- .]+", "_", name).strip(" .") or "preset"
    return name + PRESET_EXT


def create_preset(ob, name, folder=None):
    """Create New Preset: the history of `ob`'s tool node saved as a preset file. Returns its path."""
    data = preset_of(ob)
    if data is None:
        raise ValueError(f"{ob.name} has no construction history")
    if folder is None:
        dirs, cur = preset_dirs()
        folder = dirs[cur]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, _file_name(name))
    with open(path, "w", encoding="utf-8") as f:
        json.dump({**data, "name": name}, f, indent=1)
    return path


def read_preset(path):
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except (ValueError, RecursionError):
            data = None
    if not isinstance(data, dict) or data.get("format") != PRESET_FORMAT or not all(isinstance(data.get(k) or {}, dict) for k in ("options", "history")):
        raise ValueError(f"{os.path.basename(path)} is not a History Visualizer preset")
    return data


def assign_preset(context, ob, data):
    """Assign Preset: the preset's settings given to the tool node that built `ob` (only one of the same type); it is
    built again from its inputs. Returns an error text, or ""."""
    from .history import TOOL_KEY, _json, history_kind, history_spec, to_call
    from .prompts import internal
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    rec = _json(ob, TOOL_KEY)
    tool = str(history_kind(ob) or "")
    if rec and data.get("op") and rec.get("op") == data["op"]:
        opts = {**(rec.get("options") or {}), **_settings_of(rec["op"], data.get("options") or {})}
        reopen = {"ob": ob.name, "first": False, "gone": list(rec.get("gone") or []),
                  **{k: rec.get(k) for k in ("obs", "edges", "order", "where")}}
        mod, fn = rec["op"].split(".")
        with internal():
            try:
                r = getattr(getattr(bpy.ops, mod), fn)('EXEC_DEFAULT', sc_reopen=json.dumps(reopen), **to_call(rec["op"], opts))
            except (RuntimeError, TypeError) as e:
                return str(e).strip().splitlines()[-1]
        return "" if 'FINISHED' in r else f"{ob.name} cannot be built with these settings"
    spec = history_spec(ob)
    if spec is not None and data.get("history") and data.get("tool") == tool:
        from .history import editable_options
        from .units import to_units
        old = ob[BUILD_KEY]
        kinds = {k: kind for k, kind, _v in editable_options(spec)}
        for k, v in data["history"].items():
            if k in kinds:
                spec[k] = to_units(v) if kinds[k] == "LENGTH" else v
        try:
            make_or_update(ob, spec, ob.name, ob.users_collection)
        except Exception as e:
            ob[BUILD_KEY] = old
            return str(e)
        update_builds_using([], build=[ob.name])
        return ""
    return f"the preset is for {data.get('tool') or data.get('op')}, {ob.name} was built by {tool or 'no tool'}"


def _tool_node(context):
    from .menutools import _picked, has_history
    act = context.view_layer.objects.active
    act = act.parent if act is not None and act.get("sc_display") and act.parent is not None else act
    withh = [o for o in _picked(context) if has_history(o)]
    return act if act in withh else (withh[0] if withh else None)


class SURFCORE_OT_history_preset_create(bpy.types.Operator):
    """Create New Preset (Alias: History Visualizer): saves the selected tool node's history (its settings, not its input
    geometry) as a preset file"""
    bl_idname = "surfcore.history_preset_create"
    bl_label = "Create New Preset"
    bl_options = {'REGISTER'}

    name: StringProperty(name="Preset Name", default="", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        ob = _tool_node(context)
        if ob is None:
            self.report({'INFO'}, "Create New Preset: pick an object with construction history (its tool node)")
            return {'CANCELLED'}
        self.name = self.name or _kind_label(ob.name).title()
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        ob = _tool_node(context)
        if ob is None:
            self.report({'INFO'}, "Create New Preset: pick an object with construction history (its tool node)")
            return {'CANCELLED'}
        try:
            path = create_preset(ob, self.name or _kind_label(ob.name).title())
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Create New Preset: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Create New Preset: {os.path.basename(path)} saved")
        return {'FINISHED'}


def _preset_items(self, context):
    return [(p, n, p) for n, p in presets()] or [("", "(no presets)", "")]


class SURFCORE_OT_history_preset_assign(bpy.types.Operator):
    """Assign Preset (Alias: History Visualizer): applies a saved preset to the selected tool node (only a node of the
    same tool type); it is built again"""
    bl_idname = "surfcore.history_preset_assign"
    bl_label = "Assign Preset"
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(name="Preset", items=_preset_items)
    path: StringProperty(name="Preset file", default="", subtype='FILE_PATH', options={'SKIP_SAVE'},
                         description="A preset file (empty: the preset chosen above)")

    def invoke(self, context, event):
        if _tool_node(context) is None:
            self.report({'INFO'}, "Assign Preset: pick an object with construction history (its tool node)")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "preset")

    def execute(self, context):
        ob = _tool_node(context)
        path = self.path or self.preset
        if ob is None or not path:
            self.report({'INFO'}, "Assign Preset: pick a tool node and a preset")
            return {'CANCELLED'}
        try:
            data = read_preset(bpy.path.abspath(path))
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Assign Preset: {e}")
            return {'CANCELLED'}
        name = ob.name
        err = assign_preset(context, ob, data)
        if err:
            self.report({'WARNING'}, f"Assign Preset: {err}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Assign Preset: {data.get('name', '')} assigned to {name}")
        return {'FINISHED'}


class SURFCORE_OT_history_preset_dirs(bpy.types.Operator):
    """Set Preset Directories (Alias: History Visualizer): the folders where presets are kept; at least one always
    exists, and one receives new presets"""
    bl_idname = "surfcore.history_preset_dirs"
    bl_label = "Set Preset Directories"
    bl_options = {'REGISTER'}

    action: EnumProperty(items=[("SHOW", "Show", ""), ("ADD", "Add", "Add a preset folder"),
                                ("REMOVE", "Remove", "Remove this preset folder"),
                                ("CURRENT", "New Presets", "New presets are saved in this folder")], default="SHOW")
    folder: StringProperty(name="Folder", default="", subtype='DIR_PATH', options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.action == "SHOW":
            return context.window_manager.invoke_props_dialog(self, width=480)
        return self.execute(context)

    def draw(self, context):
        lay = self.layout
        dirs, cur = preset_dirs()
        for d in dirs:
            r = lay.row(align=True)
            ok = os.path.isdir(d)
            op = r.operator(self.bl_idname, text="", icon='RADIOBUT_ON' if d == dirs[cur] else 'RADIOBUT_OFF', emboss=False)
            op.action, op.folder = "CURRENT", d
            r.label(text=d + ("" if ok else "   (not found: repair or remove it)"), icon='FILE_FOLDER' if ok else 'ERROR')
            op = r.operator(self.bl_idname, text="", icon='X')
            op.action, op.folder = "REMOVE", d
        r = lay.row(align=True)
        r.prop(self, "folder", text="Add")

    def execute(self, context):
        dirs, cur = preset_dirs()
        now = dirs[cur]
        f = bpy.path.abspath(self.folder).rstrip("\\/") if self.folder else ""
        act = "ADD" if self.action == "SHOW" and f else self.action
        if act == "ADD" and f and f not in dirs:
            dirs.append(f)
        elif act == "REMOVE":
            if len(dirs) == 1:
                self.report({'WARNING'}, "Set Preset Directories: at least one preset folder must exist")
                return {'CANCELLED'}
            dirs = [d for d in dirs if d != self.folder]
        elif act == "CURRENT" and self.folder in dirs:
            now = self.folder
        elif act == "SHOW":
            return {'FINISHED'}
        try:
            set_preset_dirs(dirs, dirs.index(now) if now in dirs else 0)
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Set Preset Directories: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


# --------------------------------------------------------------------------- menus of the window

class SURFCORE_MT_histviz_more(bpy.types.Menu):
    """History Visualizer > More (Alias' order)"""
    bl_label = "More"
    bl_idname = "SURFCORE_MT_histviz_more"

    def draw(self, context):
        from .history import suspended
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        on = suspended(context.scene)
        lay.operator("surfcore.history_global", text="Suspend Global", icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT').action = "SUSPEND"
        lay.operator("surfcore.history_suspend", text="Suspend Selected").action = "SUSPEND"
        lay.operator("surfcore.history_global", text="Resume Global").action = "RESUME"
        lay.operator("surfcore.history_suspend", text="Resume Selected").action = "RESUME"
        lay.separator()
        lay.operator("surfcore.history_replace", text="Replace Selected Inputs")
        lay.separator()
        lay.operator("surfcore.history_preset_create", text="Create New Preset")
        lay.operator("surfcore.history_preset_assign", text="Assign Preset")
        lay.operator("surfcore.history_preset_dirs", text="Set Preset Directories").action = "SHOW"
        lay.separator()
        lay.operator("surfcore.history_viz_pick", text="Pick Inputs").what = "INPUTS"
        lay.operator("surfcore.history_viz_pick", text="Pick Outputs").what = "OUTPUTS"
        lay.separator()
        lay.operator("surfcore.query_edit", text="Query Edit")
        lay.operator("surfcore.history_revert", text="Revert History")
        lay.separator()
        lay.operator("surfcore.delete_construction_history", text="Delete Selected History")


class SURFCORE_MT_histviz_settings(bpy.types.Menu):
    """History Visualizer > Settings (Alias' order)"""
    bl_label = "Settings"
    bl_idname = "SURFCORE_MT_histviz_settings"

    def draw(self, context):
        s = settings(context)
        lay = self.layout
        from .histgraph import running
        if running():                                     # the node graph: an action, as Alias; the popup: how wide it opens
            lay.operator("surfcore.histviz_view", text="Fit Window").action = "FIT"
        else:
            lay.prop(s, "fit_window")
        lay.operator("surfcore.histviz_view", text="Reset").action = "RESET"
        lay.separator()
        lay.prop(s, "compress_outputs")
        lay.operator("surfcore.histviz_view", text="Collapse All").action = "COLLAPSE_ALL"
        lay.operator("surfcore.histviz_view", text="Expand All").action = "EXPAND_ALL"
        lay.separator()
        lay.label(text="View Options")
        lay.prop(s, "zoom_filtered")
        lay.prop(s, "transparency", slider=True)
        lay.separator()
        lay.prop(s, "pan_mmb")
        lay.prop(s, "hide_on_replace")


class SURFCORE_OT_histviz_filter(bpy.types.Operator):
    """History Visualizer > Filter: show or hide the nodes of a tool, of every tool, or everything"""
    bl_idname = "surfcore.histviz_filter"
    bl_label = "Filter"
    bl_options = {'INTERNAL'}
    what: EnumProperty(items=[("COMMAND", "Command", ""), ("COMMANDS", "All Commands", ""), ("ALL", "Show All", "")], default="COMMAND")
    command: StringProperty()

    def execute(self, context):
        s = settings(context)
        off = hidden_commands(s)
        if self.what == "ALL":
            s.show_inputs, s.show_outputs, s.errors, off = True, True, False, set()
        elif self.what == "COMMANDS":
            off = set() if off else set(commands(context))
        else:
            off ^= {self.command}
        s.hidden_commands = json.dumps(sorted(off))
        return {'FINISHED'}


def commands(context):
    """The tool names in the graph shown now (before any filter)."""
    s = settings(context)
    roots, ins, outs = roots_of(context, s.show)
    return sorted({n["label"] for c in graph(roots, ins, outs) for n in c if n["kind"] == "TOOL"}) if roots else []


class SURFCORE_MT_histviz_filter(bpy.types.Menu):
    """History Visualizer > Filter (Alias 2027.1's entries)"""
    bl_label = "Filter"
    bl_idname = "SURFCORE_MT_histviz_filter"

    def draw(self, context):
        s = settings(context)
        lay = self.layout
        off, names = hidden_commands(s), commands(context)
        box = lambda on: 'CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT'
        every = s.show_inputs and s.show_outputs and not s.errors and not off
        lay.operator("surfcore.histviz_filter", text="Show All", icon=box(every)).what = "ALL"
        lay.separator()
        lay.prop(s, "show_inputs")
        lay.prop(s, "show_outputs")
        lay.separator()
        lay.operator("surfcore.histviz_filter", text="All Commands", icon=box(not off)).what = "COMMANDS"
        lay.separator()
        for n in names:
            op = lay.operator("surfcore.histviz_filter", text=n, icon=box(n not in off))
            op.what, op.command = "COMMAND", n
        lay.separator()
        lay.prop(s, "errors")


# --------------------------------------------------------------------------- drawing the graph in the popup

_ICON = {"CURVE": 'CURVE_DATA', "SURFACE": 'SURFACE_DATA', "SHELL": 'SURFACE_DATA', "MESH": 'MESH_DATA'}


def _geo_icon(name):
    from .picking import kind_of
    ob = bpy.data.objects.get(name)
    return _ICON.get(kind_of(ob) if ob is not None else None, 'OBJECT_DATA')


def layout_now(context):
    """(columns, keys that pass the filter) as the window shows them now."""
    s = settings(context)
    roots, ins, outs = roots_of(context, s.show)
    cols = graph(roots, ins, outs, compress=s.compress_outputs) if roots else []
    keep = filtered(cols, s.filter, s.show_inputs, s.show_outputs, hidden_commands(s), s.errors)
    if is_filtered(s) and s.zoom_filtered:
        cols = [[n for n in c if n["key"] in keep] for c in cols]
        cols = [c for c in cols if c]
    return cols, keep


def width_for(context):
    s = settings(context)
    if not s.fit_window:
        return 460
    cols, _keep = layout_now(context)
    return int(min(max(460, 190 * len(cols)), 1900))


def draw_graph(lay, context):
    s = settings(context)
    cols, keep = layout_now(context)
    if not cols:
        lay.label(text={"PICKED": "Pick objects to show their construction history (or All)",
                        "LAYER": "No construction history on the current layer"}.get(s.show, "No construction history in the file"))
        return
    picked = {o.name for o in context.selected_objects}
    names = {n["key"]: n for c in cols for n in c}
    row = lay.row(align=False)
    drawn = 0
    for c in cols:
        col = row.column(align=False)
        for node in c:
            drawn += 1
            if drawn > MAX_NODES:
                break
            box = col.box()
            box.active = node["key"] in keep
            head = box.row(align=True)
            if node["kind"] == "TOOL":
                many = len(node["inputs"]) > 1
                if many:
                    op = head.operator("surfcore.histviz_view", text="", emboss=False,
                                       icon='RIGHTARROW' if is_collapsed(s, node["key"]) else 'DOWNARROW_HLT')
                    op.action, op.key = "TOGGLE", node["key"]
                out = node["names"][0]
                op = head.operator("surfcore.history_viz_pick", text=node["label"], icon='MODIFIER',
                                   depress=any(n in picked for n in node["names"]))
                op.what, op.name = "ONE", out
                op = head.operator("surfcore.history_edit", text="", icon='PREFERENCES')
                op.target = out
                sub = box.column(align=True)
                if many and is_collapsed(s, node["key"]):
                    sub.label(text="Multiple connections", icon='BACK')
                else:
                    for k in node["inputs"]:
                        r = sub.row(align=True)
                        r.label(text=names[k]["label"] if k in names else k, icon='BACK')
                        if not k.startswith("outs:") and len(node["names"]) == 1:
                            op = r.operator("surfcore.history_replace", text="", icon='FILE_REFRESH')
                            op.target, op.old = out, k
                if any("sc_suspended" in bpy.data.objects[n] for n in node["names"] if n in bpy.data.objects):
                    sub.label(text="suspended", icon='PAUSE')
            else:
                if node["kind"] == "OUTPUTS":
                    head.label(text=node["label"], icon='OUTLINER_OB_GROUP_INSTANCE')
                    sub = box.column(align=True)
                    for n in node["names"]:
                        op = sub.operator("surfcore.history_viz_pick", text=n, icon=_geo_icon(n), emboss=False,
                                          depress=n in picked)
                        op.what, op.name = "ONE", n
                else:
                    n = node["names"][0]
                    op = head.operator("surfcore.history_viz_pick", text=n, icon=_geo_icon(n), depress=n in picked)
                    op.what, op.name = "ONE", n
    total = sum(len(c) for c in cols)
    if total > MAX_NODES:
        lay.label(text=f"... {total - MAX_NODES} more node(s) not drawn: Picked, Search or Filter")


CLASSES = (SurfcoreHistVizSettings, SURFCORE_OT_histviz_view, SURFCORE_OT_history_global, SURFCORE_OT_history_preset_create,
           SURFCORE_OT_history_preset_assign, SURFCORE_OT_history_preset_dirs, SURFCORE_MT_histviz_more, SURFCORE_MT_histviz_settings,
           SURFCORE_OT_histviz_filter, SURFCORE_MT_histviz_filter)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.surfcore_histviz = bpy.props.PointerProperty(type=SurfcoreHistVizSettings)
    from . import histgraph
    histgraph.register()


def unregister():
    from . import histgraph
    histgraph.unregister()
    if hasattr(bpy.types.WindowManager, "surfcore_histviz"):
        del bpy.types.WindowManager.surfcore_histviz
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
