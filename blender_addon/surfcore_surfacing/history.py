# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction History Functions after Alias 2027: Suspend Rebuilds, Resume Rebuilds, Toggle Rebuilds.

While rebuilds are suspended, objects with construction history do not follow their inputs: every changed input is
remembered (scene key `sc_history_pending`, kept in the .blend), and Resume Rebuilds brings the outputs up to date in
one go. Everything else (displays, curve shapes, picking) goes on as usual.
"""
import json
import sys

import bpy
import numpy as np

from . import handchange, rigrecord
from .nametable import object_named, objects_by_name, session_ids, with_ids, with_keys

PENDING_KEY = "sc_history_pending"


def suspended(scene=None):
    scene = scene or bpy.context.scene
    return bool(getattr(scene, "surfcore_history_suspended", False))


def defer(name, scene=None):
    """Remember a changed input while rebuilds are suspended. True: deferred (the caller does nothing now)."""
    scene = scene or bpy.context.scene
    if not suspended(scene):
        return False
    try:
        names = json.loads(scene.get(PENDING_KEY, "[]"))
    except ValueError:
        names = []
    if name not in names:
        names.append(name)
        scene[PENDING_KEY] = json.dumps(names)
    return True


def keys_of(ob):
    """An object's own stored values (a curve's or surface's shape, trims, history ...), to put them back exactly."""
    return {k: ob[k].to_list() if hasattr(ob[k], "to_list") else ob[k] for k in ob.keys() if k.startswith("sc_")}


def put_keys(ob, keys):
    """keys_of's values on the object again. False: it had them, nothing was done. What is built from it is not touched."""
    from . import rebuild_display, surface_tuple
    from .curves import curve_tuple, is_sc_curve, rebuild_display as show_curve, write_curve
    from .degree_ui import write_surface
    if keys_of(ob) == keys:
        return False
    for k in [k for k in ob.keys() if k.startswith("sc_") and k not in keys]:
        del ob[k]
    for k, v in keys.items():
        ob[k] = v
    if is_sc_curve(ob):
        write_curve(ob, curve_tuple(ob))
        show_curve(ob)
    elif "sc_surface" in ob:
        write_surface(ob, surface_tuple(ob))
        rebuild_display(ob)
    return True


class Built:
    """What is built from the objects a tool shows changed, as it was: with Esc the objects go back and what is built from them is built again,
    but a CV moved by hand on one of those was lost by that (2026-12-26). The tool takes it before its first change and puts it back at Esc."""

    def __init__(self):
        self.was, self.marks, self.waiting = {}, {}, None

    @objects_by_name(changes=True)
    def take(self, names):
        from .renames import LINKS, _forms, _words
        from .surftools import BUILT_FROM
        if self.waiting is None:
            self.waiting = pending()
        texts, words = {}, {}                            # (a name between quotes in a text is a part of it: the words are only read of those)
        for o in with_keys((*LINKS, "sc_cos")):
            texts[o.name] = o, "\n".join(v for v in (o[k] for k in o.keys() if k.startswith(("sc_", "surfcore_"))) if isinstance(v, str))
        more, own = set(names), set(names)

        def names_one(n, o, text):
            if not any(m in text for m in said):
                return False
            if n not in words:
                words[n] = _words(o)
            return bool(words[n] & said)
        while more:                                      # what names one of them (histories, blends, Align), what names that, the surfaces it trims
            said = _forms(more)                          # (JSON writes letters with accents and umlauts in another way)
            users = {n for n, (o, text) in texts.items() if n not in own and names_one(n, o, text)}
            cut = {x for n in users for x in json.loads(texts[n][0].get("sc_build", "{}")).get("retrim") or ()}
            more = (users | cut) - own
            own |= more
        for n in own - set(names) - self.was.keys():
            ob = object_named(n)
            if ob is not None:
                self.was[n], self.marks[n] = keys_of(ob), ob.get(BUILT_FROM)

    @objects_by_name(changes=True)
    def back(self):
        from .surftools import BUILT_FROM, note_built
        for n, keys in self.was.items():
            ob = object_named(n)
            if ob is not None:
                put_keys(ob, keys)
                if ob.library is None and ob.get(BUILT_FROM) != self.marks[n]:         # (what it was built from: asked after an undo)
                    if self.marks[n] is None:
                        del ob[BUILT_FROM]
                    else:
                        ob[BUILT_FROM] = self.marks[n]
        note_built(self.was)
        scene = bpy.context.scene
        if self.waiting is not None and pending() != self.waiting:           # (Suspend Rebuilds: nothing changed, nothing waits)
            scene[PENDING_KEY] = json.dumps(self.waiting)

    def renamed(self, names):
        from .renames import stored
        self.was = {names.get(n, n): stored(keys, names) for n, keys in self.was.items()}
        self.marks = {names.get(n, n): mark for n, mark in self.marks.items()}


_live = None            # what the running tool has changed so far: {"shapes": {session id: the shape before}, "built": Built, "objects", "places", "left"}
_last_op = None         # the last finished operator at the depsgraph update before
handling = False        # the depsgraph handler runs: it calls `changes` and `gone_back` itself, around everything that follows


def tool_ended():
    """Every depsgraph update asks first: has a tool finished since the one before? What it changed is no preview any more."""
    global _live, _last_op
    ops = bpy.context.window_manager.operators
    op = (ops[-1].as_pointer(), ops[-1].bl_idname, len(ops)) if len(ops) else None        # (not its options: they never read the same twice)
    ended, _last_op = op != _last_op, op
    if ended:
        _live = None
    return ended


def _stored(names):
    """The stored values of built objects as they are, to see whether something else changes them."""
    out = {}
    for n in names:
        ob = object_named(n)
        if ob is not None:
            out[n] = {k: ob[k] if isinstance(ob[k], (str, int, float)) else np.asarray(ob[k]).tobytes() if hasattr(ob[k], "to_list") else None
                      for k in ob.keys() if k.startswith("sc_") and not k.startswith("sc_hand") and k not in ("sc_report", "sc_fillet_check", "sc_controls", "sc_own_name")}
    return out


def changes(names, reported=()):
    """Objects that others are built from have changed while no tool has finished: one that shows its changes while it runs, or a value typed in
    (before what is built from them is built again; `reported`: all objects Blender reports). What is built from them is kept as it was, until
    a tool has finished. See `gone_back`."""
    global _live
    from . import names_in_use
    from .surftools import _sources, built_at
    if _live is not None and _live["left"] != _stored(_live["left"]):
        _live = None                                     # (what is built was changed itself meanwhile: that must not be put back)
    new = {ob.session_uid: ob for ob in map(object_named, names) if ob is not None and not (_live and ob.session_uid in _live["shapes"])
           and not ("sc_build" in ob and set(_sources(ob)) & set(names))}        # (moved together with what it is built from: that one counts)
    if any(built_at(uid) is None for uid in new):        # (a tool tells of every object it writes, also when nothing is built from that)
        used = names_in_use()
        new = {uid: ob for uid, ob in new.items() if ob.name in used}
    if new:
        built = Built()
        built.take([ob.name for ob in new.values()])
        if _live is None or any(ob is not None and ob.session_uid in _live["shapes"] for ob in map(object_named, built.was)):
            # (nothing yet, or one that was changed before is built from these: it goes with them now)
            _live = {"shapes": {}, "built": built, "objects": set(session_ids().tolist()), "places": {}, "left": {}}
        else:
            _live["built"].take([ob.name for ob in new.values()])
        for uid in new:
            _live["shapes"][uid] = built_at(uid)
        moved = {ob.name for ob in reported}             # (their places before are not known: whoever moved them puts them back)
        for n in _live["built"].was:
            _live["places"].setdefault(n, None if n in moved else object_named(n).matrix_world.copy())


def gone_back():
    """After what follows the changed objects was built: have they all got the shape again they had before (Esc in Blender's own Move, in Edit Mode
    or in any tool that shows its changes while it runs)? Then what was changed by hand on the built ones is put back too (2026-12-26). Not
    when objects came or went meanwhile."""
    global _live
    from .surftools import _shape, note_built
    if _live is None or not _live["shapes"]:
        return False
    now = with_ids(_live["shapes"])
    if len(now) != len(_live["shapes"]) or any(s is None or _shape(now[u]) != s for u, s in _live["shapes"].items()):
        _live["left"] = _stored(_live["built"].was)
        return False
    live, _live = _live, None
    # (the objects themselves, not how many: a fillet that gave up a surface and made another has as many)
    if set(session_ids().tolist()) != live["objects"] or any(
            (ob := object_named(n)) is None or m is not None and ob.matrix_world != m for n, m in live["places"].items()):
        return False
    live["built"].back()
    note_built([o.name for o in now.values()])
    return True


def forget_changes():
    """Undo, redo, another file: nothing to go back to."""
    global _live
    _live = None


def pending(scene=None):
    scene = scene or bpy.context.scene
    try:
        return json.loads(scene.get(PENDING_KEY, "[]"))
    except ValueError:
        return []


def resume(scene=None):
    """Rebuilds on again; the outputs of every input changed meanwhile are rebuilt. Returns how many inputs."""
    import sys
    from .surftools import update_builds_using
    pkg = sys.modules[__package__]
    scene = scene or bpy.context.scene
    scene.surfcore_history_suspended = False
    names = pending(scene)
    if PENDING_KEY in scene:
        del scene[PENDING_KEY]
    there = [n for n in names if object_named(n) is not None]
    built = update_builds_using(there, force=True)
    pkg.follow(there, [], pkg.names_in_use(), built)
    return len(names)


# History Visualizer > Suspend Selected / Resume Selected (Alias 2027 help: "Suspends construction history updates for picked
# objects", "Resumes construction history updates for selected nodes"): an object with this key keeps its shape when its
# inputs change; 1 = suspended, 2 = suspended and an input changed meanwhile (Resume Selected then builds it again).
HELD_KEY = "sc_suspended"


def held(ob):
    """True when `ob`'s own history is suspended (Suspend Selected); notes that an update was asked for."""
    if ob is None or HELD_KEY not in ob:
        return False
    if ob[HELD_KEY] != 2:
        ob[HELD_KEY] = 2
    return True


class SURFCORE_OT_history_rebuilds(bpy.types.Operator):
    """Suspend / Resume / Toggle Rebuilds (Alias: Construction History Functions): while suspended, objects with
    history do not follow their inputs; Resume rebuilds them from the inputs changed meanwhile"""
    bl_idname = "surfcore.history_rebuilds"
    bl_label = "Rebuilds"
    bl_options = {'REGISTER', 'UNDO'}
    action: bpy.props.EnumProperty(name="Action", items=[("SUSPEND", "Suspend Rebuilds", ""),
                                                         ("RESUME", "Resume Rebuilds", ""),
                                                         ("TOGGLE", "Toggle Rebuilds", "")], default="TOGGLE")

    @classmethod
    def description(cls, context, props):
        return {"SUSPEND": "Suspend Rebuilds (Alias): objects with construction history stop following their inputs",
                "RESUME": "Resume Rebuilds (Alias): objects with construction history follow their inputs again, "
                          "and are rebuilt from the changes made meanwhile",
                "TOGGLE": "Toggle Rebuilds (Alias): suspend or resume the construction history rebuilds"}[props.action]

    def execute(self, context):
        scene = context.scene
        act = self.action
        if act == "TOGGLE":
            act = "RESUME" if suspended(scene) else "SUSPEND"
        if act == "SUSPEND":
            scene.surfcore_history_suspended = True
            self.report({'INFO'}, "Rebuilds suspended: objects with history keep their shape until Resume Rebuilds")
        else:
            n = resume(scene)
            self.report({'INFO'}, f"Rebuilds resumed: {n} changed input(s) brought up to date")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Query Edit: edit construction history
# Alias 2027.1 (Object Edit > Query Edit, left click on an object with history): the tool that built the object
# opens again with its stored options (Variable Surface Offset: its Control window and corner manipulators), and a
# change rebuilds the object. Surfcore: the variable Surface Fillet and Variable Surface Offset get their
# manipulators; every other history object gets a window with the options kept in its history (sc_build).

LENGTH_KEYS = ("radius", "length", "distance", "tolerance", "tol", "width", "gap", "pitch", "min_radius",
               "end_radius", "center_radius")
ANGLE_KEYS = ("angle", "sweep", "wall_angle", "draft_angle", "parting_angle")
INT_KEYS = ("degree", "spans", "max_spans", "min_degree", "along_degree", "degree_along", "degree_across",
            "spans_along", "max_new_spans")
BOOL_KEYS = ("flip", "edge_accuracy", "theoretical", "create_trim", "single", "periodic")
FLOAT_KEYS = ("end_scale", "influence_13", "influence_24", "range_start", "range_end")


def editable_options(spec):
    """(key, kind, value) of the options in a history spec that the history window edits."""
    out = []
    for k, v in spec.items():
        if isinstance(v, bool):
            if k in BOOL_KEYS:
                out.append((k, "BOOL", v))
        elif isinstance(v, int) and k in INT_KEYS:
            out.append((k, "INT", v))
        elif isinstance(v, (int, float)):
            if k in LENGTH_KEYS:
                out.append((k, "LENGTH", float(v)))
            elif k in ANGLE_KEYS:
                out.append((k, "ANGLE", float(v)))
            elif k in FLOAT_KEYS:
                out.append((k, "FLOAT", float(v)))
    return out


def history_spec(ob):
    """The surface history spec of `ob` (dict), or None (no history, a curve's or an array copy's)."""
    from .surftools import BUILD_KEY
    if ob is None or BUILD_KEY not in ob or "sc_surface" not in ob:
        return None
    try:
        spec = json.loads(ob[BUILD_KEY])
    except ValueError:
        return None
    if not isinstance(spec, dict) or spec.get("tool") in (None, "ARRAYCOPY"):
        return None
    return spec


class SurfcoreHistoryOption(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty()
    kind: bpy.props.StringProperty()
    length: bpy.props.FloatProperty(name="Value", unit='LENGTH', precision=4)
    angle: bpy.props.FloatProperty(name="Value", precision=4)          # degrees, as the tools store them
    number: bpy.props.FloatProperty(name="Value", precision=4)
    whole: bpy.props.IntProperty(name="Value", min=0)
    flag: bpy.props.BoolProperty(name="Value")


def fill_options(context, ob, spec):
    wm = context.window_manager
    wm.surfcore_history_target = ob.name
    items = wm.surfcore_history_options
    items.clear()
    for k, kind, v in editable_options(spec):
        it = items.add()
        it.key, it.kind = k, kind
        if kind == "LENGTH":
            it.length = v
        elif kind == "ANGLE":
            it.angle = v
        elif kind == "FLOAT":
            it.number = v
        elif kind == "INT":
            it.whole = v
        else:
            it.flag = v
    return len(items)


def apply_options(context, ob):
    """Write the history window's values into `ob`'s history and rebuild it (and what is built from it)."""
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    spec = history_spec(ob)
    if spec is None:
        raise ValueError(f"{ob.name} has no construction history")
    old = ob[BUILD_KEY]
    for it in context.window_manager.surfcore_history_options:
        if it.key in spec:
            spec[it.key] = {"LENGTH": it.length, "ANGLE": it.angle, "FLOAT": it.number, "INT": it.whole,
                            "BOOL": it.flag}[it.kind]
    try:
        make_or_update(ob, spec, ob.name, ob.users_collection)
    except Exception:
        ob[BUILD_KEY] = old
        raise
    update_builds_using([], build=[ob.name])
    return spec


def _title(key):
    return key.replace("_", " ").capitalize()


class SURFCORE_OT_history_edit(bpy.types.Operator):
    """Edit construction history (Alias: Query Edit, left click): change the options an object was built with;
    it is rebuilt from its inputs"""
    bl_idname = "surfcore.history_edit"
    bl_label = "Edit Construction History"
    bl_options = {'REGISTER', 'UNDO'}
    target: bpy.props.StringProperty(name="Object", default="", options={'HIDDEN', 'SKIP_SAVE'})
    window: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})      # the history window, not the tool

    def _object(self, context):
        return object_named(self.target) if self.target else context.active_object

    def invoke(self, context, event):
        ob = built_object(self._object(context))
        if not has_tool(ob):
            self.report({'WARNING'}, "Pick an object with construction history")
            return {'CANCELLED'}
        self.target = ob.name
        if not self.window:                           # Alias: the tool opens again (from a timer: the last operation)
            name = ob.name
            bpy.app.timers.register(lambda: _open_later(name), first_interval=0.01)
            return {'CANCELLED'}
        if manipulators(ob):                          # the tool did not open: its manipulators alone
            return {'FINISHED'}
        spec = history_spec(ob)
        if spec is None:
            self.report({'WARNING'}, f"{ob.name}: its tool cannot be opened again ({_last['refused']}); it follows its inputs")
            return {'CANCELLED'}
        tool = spec.get("tool")
        if not fill_options(context, ob, spec):
            self.report({'INFO'}, f"{ob.name}: {tool} history has no options to change; it follows its inputs")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=340, title=f"{ob.name}: {tool} history")

    def draw(self, context):
        col = self.layout.column()
        for it in context.window_manager.surfcore_history_options:
            row = col.row()
            row.label(text=_title(it.key))
            row.prop(it, {"LENGTH": "length", "ANGLE": "angle", "FLOAT": "number", "INT": "whole",
                          "BOOL": "flag"}[it.kind], text="")

    def execute(self, context):
        ob = self._object(context)
        if ob is None or context.window_manager.surfcore_history_target != ob.name:
            self.report({'WARNING'}, "No construction history window open for this object")
            return {'CANCELLED'}
        try:
            spec = apply_options(context, ob)
        except Exception as e:
            self.report({'ERROR'}, f"History: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{ob.name} rebuilt ({spec.get('tool')})")
        return {'FINISHED'}


# --------------------------------------------------------------------------- the tool itself, opened again
# Every tool that leaves construction history writes itself down on what it made (key sc_tool: its options, its picks,
# which run and which of the run's objects). Query Edit runs the tool again with them: the tool is then the last
# operation, its options window works as after the first run, and what it builds goes into the objects there are (name,
# material, layer, what is built from them). The run only tells the history; the objects are rebuilt from that as when
# an input changes. The first run must come to the stored history and changes nothing: when it comes to another one, the
# tool cannot be opened truly and the history window above is used. Objects of older files have no sc_tool: their
# options are read from the metadata and the history itself (historymap.py) and have to pass the same test.

TOOL_KEY = "sc_tool"
BUILD = "sc_build"
STITCH = "sc_stitch"                                    # Stitch And Seam: on the group of its pieces
LINK_KEYS = (BUILD, "sc_sblend", "sc_corner", STITCH)
PICK_KEYS = ("sc_build", "sc_align")                    # (Align: the history is on the picked object itself)
OWN_START = {"surfcore.align", "surfcore.curve_align"}  # of these the tools that read the object's CVs from before in that history
_CUTS = ("retrim", "retrim_at", "retrim_sides", "cut_ends", "edge_line")
_NOT_OPTIONS = {"rna_type", "sc_options_only", "sc_inputs", "sc_input_edges", "sc_applied", "sc_reopen", "sc_repick", "sc_again", "sc_next", "update", "undo_all"}
CHANGE_MESHES = ("surfcore.mesh_edge_reconstruct", "surfcore.mesh_theoretical")     # run again they would find other meshes
MANY = 20                                               # objects of one run that are opened together
_depth = [0]                                            # a tool run by another tool is not written down
_last = {"refused": "", "tool": ""}                     # why the last opening was refused


def _json(ob, key):
    try:
        v = json.loads(ob[key]) if ob is not None and key in ob else None
    except (TypeError, ValueError):
        return None
    return v if isinstance(v, dict) else None


def link_of(ob):
    """(key, history) of what a tool built: sc_build, or the links of Blend Surface and the corner fill."""
    for key in LINK_KEYS:
        v = _json(ob, key)
        if v is not None and (key != STITCH or v.get("history")):
            return key, v
    return None, None


def built_object(ob):
    """The object that holds the history of `ob`: itself, or the group of a seam's or a stitch's Stitch And Seam."""
    o = ob
    while o is not None and not link_of(o)[0]:
        o = o.parent
    return o if o is not None and STITCH in o else ob


def history_kind(ob):
    """What history an object has: the tool in sc_build, or the key of another link; None without."""
    key, v = link_of(ob)
    return v.get("tool") or key if v else next((k for k in ("sc_build", "sc_align") if k in ob), None)


def tool_options(op):
    """All options of a tool, the hidden ones (view direction, sets) as well, as JSON values; lengths in metres. With Auto
    Update off: the ones it built with, not the ones that still wait for Update."""
    from .units import to_metres
    try:
        applied = json.loads(getattr(op, "sc_applied", "") or "{}")
    except ValueError:
        applied = {}
    lengths = getattr(getattr(op, "_cls", type(op)), "_sc_length_defaults", {})
    out = {}
    for p in op.properties.bl_rna.properties:
        n = p.identifier
        if n in _NOT_OPTIONS or p.is_readonly or p.type in {'POINTER', 'COLLECTION'}:
            continue
        switch = getattr(getattr(op, "_cls", type(op)), "ONLY_WITH", {}).get(n)
        if switch and not applied.get(switch, getattr(op, switch)):          # (an option of a switch that is off)
            continue
        v = applied[n] if n in applied else getattr(op, n)
        if p.type == 'ENUM' and p.is_enum_flag:
            v = sorted(v)
        elif not isinstance(v, (str, bool, int, float)):
            v = list(v)
        out[n] = to_metres(v, bpy.context.scene) if n in lengths else v
    return out


def _cls(idname):
    return getattr(bpy.types, "SURFCORE_OT_" + idname.split(".")[1], None)


def to_call(idname, options):
    """Stored options as the arguments of the operator call; what the tool no longer has is left out, what is not stored
    gets its default (a call that is the last operation would take the last used value)."""
    from .units import to_units
    cls = _cls(idname)
    mod, fn = idname.split(".")
    props = getattr(getattr(bpy.ops, mod), fn).get_rna_type().properties
    lengths = getattr(cls, "_sc_length_defaults", {})
    out = {}
    for p in props:
        n = p.identifier
        if n in _NOT_OPTIONS or p.is_readonly or p.type in {'POINTER', 'COLLECTION'}:
            continue
        if n in options:
            v = options[n]
        elif p.type == 'ENUM' and not p.enum_items:
            continue
        else:
            v = lengths[n] if n in lengths else list(p.default_array) if getattr(p, "is_array", False) else \
                sorted(p.default_flag) if p.type == 'ENUM' and p.is_enum_flag else p.default
        if n in lengths:
            v = to_units(v, bpy.context.scene)
        if p.type == 'ENUM':
            if p.is_enum_flag:
                v = set(v)
            elif not isinstance(v, str) or (p.enum_items and v not in p.enum_items):
                continue
        elif p.type == 'INT' and not getattr(p, "is_array", False):
            v = max(p.hard_min, min(p.hard_max, int(v)))
        elif p.type == 'FLOAT' and not getattr(p, "is_array", False):
            v = max(p.hard_min, min(p.hard_max, float(v)))
        elif isinstance(v, list):
            v = tuple(v)
        out[n] = v
    return out


def _picks(op, context):
    from .edges import edge_key, picked
    from .prompts import _picked_inputs
    from .surftools import _pick_order, _pick_where, ordered
    obs = [o.name for o in _picked_inputs(context)]
    edges = [list(e) for e in picked(context.scene)]
    keys = set(obs) | {edge_key(e) for e in edges}
    return {"obs": obs, "edges": edges, "order": ordered([k for k in _pick_order if k in keys]),
            "where": {n: [float(x) for x in _pick_where[n]] for n in obs if n in _pick_where}}


def _set_picks(context, data):
    from . import remember_selection
    from .edges import set_picked
    from .prompts import _repick
    from .surftools import NEW, _pick_order, _pick_where, note_keys
    obs = [o for o in (object_named(n) for n in data.get("obs") or []) if o is not None]
    if obs:
        _repick(context, obs)
    else:
        for o in context.selected_objects:
            o.select_set(False)
        remember_selection(context.view_layer)
    set_picked(context.scene, [tuple(e) for e in data.get("edges") or []])
    if set(data.get("order") or ()) - {NEW}:
        order = list(data["order"])
        if NEW not in order:                            # (written before v0.478: edges picked before every curve did not count)
            order.insert(next((i for i, k in enumerate(order) if "sc_curve" in (object_named(k) or ())), 0), NEW)
        del _pick_order[:]
        note_keys(order)
    for n in data.get("obs") or []:
        _pick_where.pop(n, None)
    for n, p in (data.get("where") or {}).items():
        _pick_where[n] = tuple(p)


def wrap(cls):
    """Called by prompts.prepare for every tool: what it builds with history remembers the tool, and the tool can be
    opened again on it (hidden option sc_reopen)."""
    idname = getattr(cls, "bl_idname", "")
    if not idname.startswith("surfcore.") or idname in CHANGE_MESHES or not hasattr(cls, "execute") or 'UNDO' not in getattr(cls, "bl_options", ()):
        return cls
    ann = dict(cls.__dict__.get("__annotations__", {}))
    ann["sc_reopen"] = bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    cls.__annotations__ = ann
    orig = cls.execute

    def execute(self, context):
        if _depth[0] or context.mode != 'OBJECT':
            return orig(self, context)
        _depth[0] += 1
        try:
            if self.sc_reopen:
                return _run_again(self, context, orig, idname)
            there = {o.name: o for o in bpy.data.objects}       # (one table: a search by name walks the whole file)
            before = set(there)
            picks = _picks(self, context)
            mine = {n: [there[n].get(k) for k in PICK_KEYS] for n in picks["obs"]}
            trims = _trims(picks, there)
            there = None
            r = orig(self, context)
            if 'FINISHED' in r:
                new = [o for o in bpy.data.objects if o.name not in before and not o.get("sc_display")]
                made = [o for o in new if link_of(o)[0]]
                own = [o for o in _named(mine) if any(k in o and o.get(k) != v for k, v in zip(PICK_KEYS, mine[o.name]))]
                made += own
                _write(self, made, idname, picks, also=[o.name for o in new if not link_of(o)[0]],
                       cuts=_cut_by(trims, made))
                _follow(own)
            return r
        finally:
            _depth[0] -= 1

    execute.__doc__ = orig.__doc__
    cls.execute = execute
    return cls


def _follow(obs):
    """What is built from objects that a tool changed itself (Align): the depsgraph does not tell of a cage without its controls."""
    if obs:
        from . import follow, is_surface, names_in_use
        follow([o.name for o in obs if not is_surface(o)], [o.name for o in obs if is_surface(o)], names_in_use())


def _named(names):
    """The objects with these names that there are, in the names' order."""
    if len(names) > 20:
        there = {o.name: o for o in bpy.data.objects}
        return [there[n] for n in names if n in there]
    return [o for o in (object_named(n) for n in names) if o is not None]


def _trims(picks, there=None):
    """{picked object: its trims}; there: {name: object}, when the caller has it"""
    names = {*picks["obs"], *(e[0] for e in picks["edges"])}
    return {o.name: o.get("sc_trim") for o in ([there[n] for n in names if n in there] if there else _named(names))}


def _cut_by(trims, made):
    """The picked surfaces the tool cut without keeping that in its history (the history's "retrim"): {name: [trims
    before, after]}."""
    if not made:
        return {}
    kept = {n for o in made for n in (link_of(o)[1] or {}).get("retrim") or {}}
    return {o.name: [trims[o.name], o.get("sc_trim")] for o in _named(trims) if o.name not in kept and o.get("sc_trim") != trims[o.name]}


def _strings(v):
    if isinstance(v, str):
        return {v}
    return {s for x in (v.values() if isinstance(v, dict) else v) for s in _strings(x)} if isinstance(v, (dict, list)) else set()


def _write(op, obs, idname, picks, run=None, gone=(), also=(), cuts=None):
    """Write the tool down on what it built (`obs`). `gone`: pieces deleted since; `also`: other objects it made (deviation
    locators, contact curves); `cuts`: see _cut_by."""
    if not obs:
        return
    import uuid
    from .surftools import NEW
    specs = [link_of(o)[1] or {} for o in obs] if run is None and len(obs) > MANY else []
    if specs and not all(s.get("tool") == "ARRAYCOPY" for s in specs) and not any("run" in s or "batch" in s for s in specs):
        # (hundreds of offsets in one run: each one opens for itself; an array, a chain of curves and a cage are one thing)
        for o in obs:
            mine = _strings(link_of(o)[1] or _json(o, "sc_align") or {}) | {o.name}
            one = {"obs": [n for n in picks["obs"] if n in mine], "edges": [e for e in picks["edges"] if e[0] in mine],
                   "where": {n: p for n, p in picks["where"].items() if n in mine}}
            one["order"] = [k for k in picks["order"] if k in mine or k == NEW or k.split("|")[0] in mine]
            _write(op, [o], idname, one, uuid.uuid4().hex[:12], cuts={n: c for n, c in (cuts or {}).items() if n in mine})
        return
    data = {"op": idname, "options": tool_options(op), **picks, "run": run or uuid.uuid4().hex[:12],
            **{k: v for k, v in (("gone", list(gone)), ("also", list(also)), ("cuts", cuts)) if v}}
    for i, o in enumerate(obs):
        o[TOOL_KEY] = json.dumps({**data, "i": i})


def _bare(spec):
    return {k: v for k, v in spec.items() if k not in _CUTS}


def _same(a, b):
    """Two history values alike (the options are single precision numbers). What only the newer one `b` has is taken as
    alike: older versions did not write it."""
    if isinstance(a, dict) and isinstance(b, dict):
        return all(k in b and _same(v, b[k]) for k, v in a.items())
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool) or not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return a == b
    return abs(a - b) <= 1e-6 * max(1e-3, abs(a), abs(b))


def _difference(a, b):
    """What differs between the stored history `a` and the new one `b` (text; empty: nothing)."""
    a, b = _bare(a), _bare(b)
    a.pop("rule", None)                                 # a tool of an older version built by its older rule
    a.pop("group", None)                                # (the name of an array's run)
    a.pop("batch", None)                                # (the number of a Surface From Subdiv's run)
    return ", ".join(k for k, v in a.items() if k not in b or not _same(v, b[k]))


def _piece(spec):
    """Which of one run's objects this is."""
    if spec.get("tool") == "ARRAYCOPY":
        return json.dumps([spec["source"], spec["key"]])
    return json.dumps([spec.get("tool"), spec.get("piece"), spec.get("part"), spec.get("idx"), spec.get("k"),
                       spec.get("curves") if spec.get("tool") != "COPYSURF" else None,
                       spec.get({"OFFSETWALL": "edge", "TUBOFFCOS": "side", "FILLETFLANGE": "edge", "TFLANGE": "edge", "FILLETCOS": "edge", "ACCEL": "edge", "FIT": "edge"}.get(spec.get("tool"), "")), spec.get("seg")], sort_keys=True)


def family(ob):
    """The objects that one run of a tool built together (a gap's pieces, a fillet per pair ...), in their order."""
    key, spec = link_of(ob)
    if key is None:
        return [ob]
    if spec.get("tool") == "ARRAYCOPY":                 # (the copies of one array know each other by its name)
        out = {}
        for o in bpy.data.objects:
            s2 = _json(o, BUILD) if BUILD in o and spec["group"] in o[BUILD] else None
            if s2 and s2.get("group") == spec["group"] and (_piece(s2) not in out or o == ob):
                out[_piece(s2)] = o
        return list(out.values())
    rec, out = _json(ob, TOOL_KEY), {}
    if rec and rec.get("run"):
        for o in bpy.data.objects:
            r = _json(o, TOOL_KEY) if TOOL_KEY in o else None
            if r and r.get("run") == rec["run"] and link_of(o)[0] and (r["i"] not in out or o == ob):
                out[r["i"]] = o                         # (a copy of the object beside it: the picked one counts)
        return [out[i] for i in sorted(out)]
    drop = set(_CUTS) | {"piece", "part", "idx", "k"}
    base = {k: v for k, v in spec.items() if k not in drop}
    if not any(k in spec for k in ("piece", "part", "idx", "k")):
        return [ob]
    for o in bpy.data.objects:
        k2, s2 = link_of(o)
        if k2 == key and {k: v for k, v in s2.items() if k not in drop} == base:
            p = _piece(s2)
            if p not in out or o == ob:
                out[p] = o
    for o in bpy.data.objects:                          # Panel Gap's other half of the surface: a copy, cut as well
        s2 = link_of(o)[1]
        if s2 and s2.get("tool") == "COPYSURF" and o.name in (spec.get("retrim") or {}):
            out[o.name] = o
    return list(out.values())


def _state(o):
    """What a run may change on an object that it does not make: its own keys (trims, history) and, for one that the tool
    changes in place, its shape."""
    return {"keys": {k: o[k].to_list() if hasattr(o[k], "to_list") else o[k] for k in o.keys() if k.startswith("sc_")},
            "at": o.matrix_world.copy()}


def _restore(name, st):
    from . import is_surface, rebuild_display, set_cage_points, surface_tuple
    from .curves import is_sc_curve, rebuild_display as curve_display
    from .degree_ui import write_surface
    o = object_named(name)
    if o is None:
        return
    now = _state(o)
    if now["keys"] == st["keys"] and now["at"] == st["at"]:
        return
    shape = any(now["keys"].get(k) != st["keys"].get(k) for k in ("sc_cv", "sc_surface", "sc_curve"))
    o.matrix_world = st["at"]
    for k in [k for k in now["keys"] if k not in st["keys"]]:
        del o[k]
    for k, v in st["keys"].items():
        if now["keys"].get(k) != v:
            o[k] = v
    if is_surface(o):
        if shape:
            write_surface(o, surface_tuple(o))
        rebuild_display(o)
    elif is_sc_curve(o):
        if shape:
            from .curves import curve_tuple, write_curve
            write_curve(o, curve_tuple(o))
        curve_display(o)


def _restore_all(context, keep, quiet):
    """What a run changed as it was before. `quiet`: that is no change for what follows these objects (_busy is held)."""
    for n, s in keep.items():
        _restore(n, s)
    if quiet:
        context.view_layer.update()


def _set_loops(name, loops):
    from . import rebuild_display
    o = object_named(name)
    if o is not None and "sc_curve" in o:               # Curve Fillet with Trim: the curve's shape from before
        from .curveedit import put_state
        put_state(o, loops, cut=True)
        return
    if o is None or _json(o, "sc_trim") == ({"loops": loops} if loops else None):
        return
    if loops:
        o["sc_trim"] = json.dumps({"loops": loops})
    elif "sc_trim" in o:
        del o["sc_trim"]
    rebuild_display(o)


def _rename(v, names):
    """Object names in a history value replaced (the new run's copies by the objects they go into)."""
    if isinstance(v, str):
        return names.get(v, v)
    if isinstance(v, list):
        return [_rename(x, names) for x in v]
    if isinstance(v, dict):
        return {names.get(k, k): _rename(x, names) for k, x in v.items()}
    return v


def _remove(obs):
    """Delete objects (or the ones with these names) with their displays; one that is gone already is no error."""
    for n in [o if isinstance(o, str) else o.name for o in obs]:
        o = object_named(n)
        if o is None:
            continue
        for ch in [c for c in o.children if c.get("sc_display")]:
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)


def _pair(olds, news):
    """Which object of the new run goes into which there is: the same piece, else the next of its kind.
    ([(old, new)], new ones left)."""
    kind = lambda o: ("sc_surface" in o, "sc_visual" in o, link_of(o)[0])
    left, pairs = list(news), []
    todo = []
    for o in olds:
        p = _piece(link_of(o)[1])
        n = next((n for n in left if kind(n) == kind(o) and _piece(link_of(n)[1]) == p), None)
        if n is None:
            todo.append(o)
        else:
            left.remove(n)
            pairs.append((o, n))
    for o in todo:
        n = next((n for n in left if kind(n) == kind(o)), None)
        if n is not None:
            left.remove(n)
            pairs.append((o, n))
    order = {o.name: i for i, o in enumerate(olds)}
    return sorted(pairs, key=lambda q: order[q[0].name]), left


def _run_again(op, context, orig, idname):
    """The tool, opened on objects it built before (op.sc_reopen: {"ob", "first", "gone", picks}): run, and its result
    put into them. The first run only compares. Nothing changes when it fails."""
    data = json.loads(op.sc_reopen)
    from . import surftools
    tool_hides = hasattr(op, "show_original") and not data["first"]
    pkg = sys.modules[__package__]
    held = pkg._busy
    if data["first"]:                                   # it only looks: nothing else follows what it does
        surftools.frozen.update(bpy.data.objects.keys())
        pkg._busy = True
    with _Shown(context, [*(data.get("obs") or []), *(e[0] for e in data.get("edges") or [])], tool_hides):
        try:
            return _run_on(op, context, orig, idname, data)
        finally:
            surftools.frozen.clear()
            pkg._busy = held


def _run_on(op, context, orig, idname, data):
    ob = object_named(data["ob"])
    key, _spec = link_of(ob)
    if "obs" in data:
        _set_picks(context, data)
    if key is None and not (ob is not None and any(k in ob for k in PICK_KEYS)):
        op.report({'WARNING'}, f"{op.bl_label}: {data['ob']} has no construction history")
        return {'CANCELLED'}
    picks = _picks(op, context)
    if key == STITCH:
        return _run_stitch(op, context, orig, idname, data, ob, picks)
    own = ob.name in picks["obs"]                       # Align: the tool changes the picked object
    olds = [ob] if own else family(ob)
    from .surftools import frozen, history_plan
    was = [o.name for o in olds]                        # (names: what runs below may remove objects, a held one is then no more)
    after = {*was, *history_plan(was)}
    ring = [n for n in [*picks["obs"], *(e[0] for e in picks["edges"])] if n in after and n != ob.name]
    if not own and ob.name in {e[0] for e in picks["edges"]}:
        ring.append(ob.name)
    if ring:
        return _opened(op, context, idname, data, olds, picks, f"{ring[0]} is built from {data['ob']}", ())
    specs = {o.name: link_of(o)[1] for o in olds}
    cut = {}                                            # surface: its trims from before this tool cut it
    at = min([s["retrim_at"] for s in specs.values() if s and s.get("retrim_at") is not None], default=None)
    for s in specs.values():
        for n, loops in ((s or {}).get("retrim") or {}).items():
            cut.setdefault(n, loops)
    rec = _json(ob, TOOL_KEY) or {}
    free = {}                                           # surfaces it cut without history, not cut otherwise since
    for n, (was, now) in (rec.get("cuts") or {}).items():
        o = object_named(n)
        if o is not None and n not in cut and o.get("sc_trim") == now:
            free[n] = json.loads(was)["loops"] if was else None
    keep = {n: _state(bpy.data.objects[n]) for n in {*cut, *free, *picks["obs"], *(e[0] for e in picks["edges"])}
            if n in bpy.data.objects}
    before = set(bpy.data.objects.keys())
    for n, loops in [*cut.items(), *free.items()]:
        _set_loops(n, loops)
    trims = {**_trims(picks), **{n: bpy.data.objects[n].get("sc_trim") for n in free}}
    news, error = [], ""
    still = set() if own else set(was) - frozen         # what is opened is not built again (or deleted) by the way: it gets the
    frozen.update(still)                                # new run's result, or stays as it was
    try:
        if own and idname not in OWN_START:
            for k in PICK_KEYS:
                if k in ob and not data["first"]:
                    del ob[k]
        r = orig(op, context)
        news = [o for o in bpy.data.objects if o.name not in before and not o.get("sc_display")]
        if 'FINISHED' not in r:
            error = "the tool builds nothing with these inputs and options"
    except Exception as e:
        error = str(e)
        news = [o for o in bpy.data.objects if o.name not in before and not o.get("sc_display")]
    finally:
        frozen.difference_update(still)
    olds, ob = _named(was), object_named(data["ob"])
    built = [o for o in news if link_of(o)[0]]
    if own:
        if not error and data["first"]:
            error = "; ".join(_difference(json.loads(keep[ob.name]["keys"][k]), _json(ob, k) or {})
                              for k in PICK_KEYS if k in keep[ob.name]["keys"])
            error = f"differs in {error}" if error.strip("; ") else ""
        if error or data["first"]:
            _remove(news)
            _restore_all(context, keep, data["first"])
            return _opened(op, context, idname, data, [ob], picks, error, (), also=rec.get("also"), cuts=rec.get("cuts"))
        _follow([ob])
        return _opened(op, context, idname, data, [ob], picks, "", (), also=_replace_also(rec.get("also") or [], news))
    pairs, left = _pair(olds, built) if not error else ([], built)
    if not error and not built and data["first"]:
        error = "the tool leaves no history with these options"
    if not error and len(pairs) < len(olds) and data["first"]:
        error = f"{len(built)} of {len(olds)} objects"
    if not error and data["first"]:
        error = "; ".join(d for d in (_difference(specs[o.name], _rename(link_of(n)[1], {b.name: a.name for a, b in pairs}))
                                      for o, n in pairs) if d)
        error = f"differs in {error}" if error else ""
    gone = list(data.get("gone", []))
    if data["first"] and not error:                     # pieces the user has deleted since: they stay deleted
        # (an Offset from before its original was cut at creases is one object: the other sides are new, not deleted)
        whole = not any("creases" in link_of(o)[1] for o in olds)
        gone = [_piece(link_of(o)[1]) for o in left if not (whole and "creases" in link_of(o)[1])]
    if error or data["first"]:
        _remove(news)
        _restore_all(context, keep, data["first"])
        return _opened(op, context, idname, data, olds, picks, error, gone, also=rec.get("also"), cuts=rec.get("cuts"))

    if not built:                                       # Create History switched off
        return _without_history(op, context, data, olds, news)
    names = {n.name: o.name for o, n in pairs}
    kept = [o.name for o, _n in pairs]
    new_specs = {o.name: _rename(link_of(n)[1], names) for o, n in pairs}
    extra = [o for o in left if _piece(link_of(o)[1]) not in gone]
    drop = [o for o in left if o not in extra]
    for s in [*new_specs.values(), *(link_of(o)[1] for o in extra)]:          # surfaces this run cut
        for n, loops in (s.get("retrim") or {}).items():
            cut.setdefault(n, loops)
            if at is not None:
                s["retrim_at"] = at
    if _spec.get("tool") == "ARRAYCOPY":                # one array still
        for s in new_specs.values():
            s["group"] = _spec["group"]
        for o in extra:
            o[BUILD] = json.dumps({**link_of(o)[1], "group": _spec["group"]})
    metas = {o.name: n.get("sc_metadata") for o, n in pairs}
    cuts = _cut_by(trims, [*(n for _o, n in pairs), *extra])
    more = [o.name for o in extra]
    gone_now = [*names, *(o.name for o in drop)]
    also = _replace_also(rec.get("also") or [], [o for o in news if o not in built])
    _remove(gone_now)
    for n in cut:                                       # as before the tool; the rebuild cuts them again
        s = keep.get(n)
        if s is None or n in names.values():
            continue
        if "sc_curve" in s["keys"]:
            _restore(n, s)
            _set_loops(n, cut[n])
            continue
        st = dict(s, keys={**s["keys"], "sc_trim": json.dumps({"loops": cut[n]})} if cut[n]
                  else {k: v for k, v in s["keys"].items() if k != "sc_trim"})
        _restore(n, st)
    from .surftools import update_builds_using
    for o in _named(kept):
        o[link_of(o)[0]] = json.dumps(new_specs[o.name])
        if metas[o.name]:
            o["sc_metadata"] = metas[o.name]
    for i, o in enumerate(_named(more)):                # (it cuts its inputs together with the others, not after them)
        s = _rename(link_of(o)[1], names)
        o[link_of(o)[0]] = json.dumps({**s, "retrim_at": at} if at is not None and s.get("retrim") else s)
        if rec.get("run"):                              # (one of them already while they are built)
            o[TOOL_KEY] = json.dumps({**rec, "i": MANY + i})
    if len(kept) < len(was):                            # fewer pieces now: the others have nothing to show
        _remove([n for n in was if n not in kept])
    build = [o.name for o in _named(kept) if BUILD in o]
    began = {**cut, **{n: loops for s in new_specs.values() if s.get("tool") in ("FILLET", "FILLETSET")          # (an old cut opened)
                       for n, loops in (s.get("retrim") or {}).items() if n in cut}}
    there = set(bpy.data.objects.keys())
    update_builds_using([], build=build, cuts={n: (at, v) for n, v in began.items()} if at is not None else None)
    # (a set fillet deletes and makes surfaces itself when their number is another one now: surftools.sync_set_pieces)
    more += [o.name for o in bpy.data.objects if o.name not in there and TOOL_KEY in o and rec.get("run")
             and (_json(o, TOOL_KEY) or {}).get("run") == rec["run"]]
    _relocate(context, also, names)
    problems = [o["sc_report"][9:] for o in _named(build) if str(o.get("sc_report", "")).startswith("History: ")]
    for n in kept:
        o = object_named(n)
        if o is not None and BUILD not in o:
            _relink(o, link_of(o)[1])
    return _opened(op, context, idname, data, _named(kept + more), picks, "", gone, problems, also, cuts)


def _run_stitch(op, context, orig, idname, data, group, picks):
    """Stitch And Seam opened again: it fills the pieces there are itself (stitchseam.rebuild). The first run only plans."""
    from . import stitchseam
    names, rec = [g.name for g in family(group)], _json(group, TOOL_KEY) or {}
    stitchseam.reopened = {"groups": list(names), "first": data["first"], "error": "", "done": []}
    try:
        r = orig(op, context)
        error = stitchseam.reopened["error"] or ("" if 'FINISHED' in r else "the tool builds nothing with these inputs and options")
        done = _named(stitchseam.reopened["done"])
    except Exception as e:
        error, done = str(e), []
    finally:
        stitchseam.reopened = None
    groups = _named(names)
    r = _opened(op, context, idname, data, groups if data["first"] or error else done, picks, error, (), also=rec.get("also"))
    if not error:
        stitchseam.pick_pieces(context, done or groups)
    return r


class _Shown:
    """Inputs that cannot be picked now (hidden, also by the tool itself as Fit Scan's Show Original; on a hidden or
    Reference layer) can be while the tool is opened on them; afterwards they are as before."""

    def __init__(self, context, names, tool_hides=False):
        self.context, self.names, self.was, self.tool_hides = context, names, [], tool_hides

    def __enter__(self):
        from . import display_child
        root = self.context.scene.collection
        for n in dict.fromkeys(self.names):
            o = object_named(n)
            if o is None or o.name not in self.context.view_layer.objects and not o.users_collection:
                continue
            if o.name in self.context.view_layer.objects and o.visible_get() and _selectable(self.context, o):
                continue
            for q in [o, display_child(o)]:
                if q is None:
                    continue
                link = q.name not in root.objects
                if link:
                    root.objects.link(q)
                self.was.append((q, link, q.hide_get(), q.hide_viewport, q.hide_select))
                q.hide_set(False)
                q.hide_viewport = q.hide_select = False
        if self.was:
            self.context.view_layer.update()
        return self

    def __exit__(self, *a):
        root = self.context.scene.collection
        for q, link, hidden, view, select in self.was:
            try:
                if not self.tool_hides:
                    q.hide_set(hidden)
                q.hide_viewport, q.hide_select = view, select
                if link and q.name in root.objects:
                    root.objects.unlink(q)
            except (ReferenceError, RuntimeError):
                pass                                    # (gone meanwhile)
        return False


def _selectable(context, o):
    if o.select_get():
        return True
    o.select_set(True)
    on = o.select_get()
    o.select_set(False)
    return on


def _without_history(op, context, data, olds, news):
    """The run's shapes put into the objects there are, their history removed (the run cut the inputs already)."""
    from . import rebuild_display, surface_tuple, to_local
    from .curveedit import replace_curve, world
    from .degree_ui import write_surface
    from .prompts import _repick
    news, done = list(news), []
    for o in olds:
        kind = "sc_surface" if "sc_surface" in o else "sc_curve" if "sc_curve" in o else ""
        n = next((n for n in news if (kind in n if kind else n.type == 'MESH' and "sc_surface" not in n and "sc_curve" not in n)), None)
        if n is None:
            continue
        news.remove(n)
        if kind == "sc_surface":
            S = surface_tuple(n, world=True)
            write_surface(o, (*S[:6], to_local(o, S[6]), S[7]))
            if "sc_trim" in n:
                o["sc_trim"] = n["sc_trim"]
            elif "sc_trim" in o:
                del o["sc_trim"]
        for k in (*LINK_KEYS, TOOL_KEY):
            if k in o:
                del o[k]
        handchange.drop(o)
        if kind == "sc_surface":
            rebuild_display(o)
        elif kind:
            replace_curve(o, world(n))
        else:                                           # (a cage of NURBS to Subdiv)
            o.data = n.data
            o.matrix_world = n.matrix_world
        _remove([n])
        done.append(o)
    if not done:
        op.report({'WARNING'}, f"{op.bl_label}: nothing came out of it; {data['ob']} stays as it was")
        return {'CANCELLED'}
    _repick(context, done)
    op.report({'INFO'}, f"{op.bl_label}: {len(done)} object(s) rebuilt, without history now")
    return {'FINISHED'}


def _replace_also(old, new):
    """The tool's other objects (locators, contact curves) of the new run instead of the earlier run's, under their names;
    one that something is built from stays. The names there are now."""
    from . import names_in_use
    used, out, new = names_in_use(), [], list(new)
    for n in old:
        o = object_named(n)
        if o is None:
            continue
        same = next((q for q in new if q.type == o.type and bool(q.parent) == bool(o.parent)), None)
        if same is not None:
            new.remove(same)
        if n in used or any(not c.get("sc_display") and c.name not in old for c in o.children):
            out.append(n)
            _remove([same] if same is not None else [])
            continue
        _remove([o])
        if same is not None:
            same.name = n
            out.append(n)
    return out + [o.name for o in new]


def _relocate(context, also, names):
    """The new run's locators measured the objects it made; those went into the ones there are (names: {new: old})."""
    from .diagnose import remeasure
    from .measure import LOC_KEY
    for o in _named(also):
        d = _json(o, LOC_KEY)
        if d and _strings(d.get("live") or {}) & set(names):
            o[LOC_KEY] = json.dumps({**d, "live": _rename(d["live"], names)})
            remeasure(context, o)


def _relink(o, link):
    """Blend Surface's and the corner fill's history, and what is built from them."""
    from . import follow, make_or_update_corner, make_or_update_sblend, names_in_use
    if "sc_sblend" in o:
        make_or_update_sblend(o, link)
    elif link.get("k") == 0:                            # (one call for the three surfaces)
        make_or_update_corner(link["blends"], [q for q in bpy.data.objects
                                               if (_json(q, "sc_corner") or {}).get("blends") == link["blends"]])
    follow([], [o.name], names_in_use())                # (the offsets ... of it, not only its neighbours)


def _opened(op, context, idname, data, obs, picks, error, gone, problems=(), also=(), cuts=None):
    from .prompts import _repick
    _last.update(refused=error, tool=idname)
    if error:
        ob = object_named(data["ob"])
        if ob is not None:
            _repick(context, [ob])
        if not data["first"]:
            op.report({'WARNING'}, f"{op.bl_label}: {error}; {data['ob']} stays as it was")
        return {'CANCELLED'}
    run = (_json(obs[0], TOOL_KEY) or {}).get("run")
    _write(op, obs, idname, picks, run, gone, also or (), cuts)
    first = data["first"]
    if data["ob"] not in bpy.data.objects:              # (the fillet has fewer surfaces now: it goes on with one there is)
        data = {**data, "ob": obs[0].name}
    op.sc_reopen = json.dumps({"ob": data["ob"], "first": False, "gone": list(gone), **picks})
    _repick(context, obs)
    from . import meshman
    if meshman._made.get(op.bl_idname):                 # (its manipulators write into the operator that made the object)
        meshman._made[op.bl_idname] = data["ob"]
    if not first and (op.options.is_repeat or op.options.is_invoke):
        manipulators(bpy.data.objects[data["ob"]])
    if problems:
        op.report({'WARNING'}, f"{op.bl_label}: {problems[0]}")
    elif first:
        op.report({'INFO'}, f"{op.bl_label}: {data['ob']} opened; change an option to rebuild it")
    else:
        op.report({'INFO'}, f"{op.bl_label}: {len(obs)} object(s) rebuilt")
    return {'FINISHED'}


def candidates(ob):
    """What may have built `ob`, the surest first: [(tool, options, picks)]: the tool written down on it, the same with the
    options its history tells (it was changed since: manipulators, the history window), and for older files the
    metadata's or default options with those of the history."""
    from .historymap import from_history
    from .metadata import read
    from .surftools import NEW
    key, spec = link_of(ob)
    if key is None:
        spec = _json(ob, "sc_build") or _json(ob, "sc_align")
    out, rec = [], _json(ob, TOOL_KEY)
    if rec:
        picks = {k: rec.get(k) for k in ("obs", "edges", "order", "where")}
        new = {"surfcore.draft": "side_rule", "surfcore.skin": "chain_rule", "surfcore.fillet_flange": "wall_rule",
               "surfcore.tube_flange": "wall_rule", "surfcore.round": "ball_rule",
               "surfcore.blend_surface": "flow_rule", "surfcore.curve_fillet": "space_rule",
               "surfcore.tube": "end_rule", "surfcore.profile_blend": "span_rule",
               "surfcore.curve_fit": "fit_rule"}.get(rec["op"])       # (older runs: without it)
        old = {new: ""} if new and new not in rec["options"] else {}
        if rec["op"] == "surfcore.draft" and "refit" not in rec["options"]:
            old["refit"] = False                        # (Radial had no Refit)
        if rec["op"] == "surfcore.multi_blend" and rec["options"].get("edge_continuity") == "G2" and "two_rule" not in rec["options"]:
            old = {"two_rule": ""}                      # (did nothing with two sides then)
        if rec["op"] == "surfcore.panel_gap" and "run_rule" not in rec["options"]:
            old = {"run_rule": "ALIAS2027" if (spec or {}).get("smooth") else ""}
        if rec["op"] == "surfcore.project" and "fit_rule" not in rec["options"] and rec["options"].get("create") == "CURVES" and \
                rec["options"].get("curve_method") == "FIT":
            old["fit_rule"] = ""                        # (Curve Fit; another method picked now takes the present rule or none)
        if rec["op"] == "surfcore.skin" and "section_rule" not in rec["options"]:
            old["section_rule"] = ""                    # (one surface through three or more curves: its older parameters)
        if rec["op"] == "surfcore.tube" and "old_offsets" not in rec["options"]:
            old["old_offsets"] = True                   # (its two offsets are lengths)
        out.append((rec["op"], {**rec["options"], **old}, picks))
    for idname, options, obs, edges, at in from_history(ob, key, spec or {}):
        meta = read(ob)
        base = rec["options"] if rec and rec["op"] == idname else meta["options"] if meta and meta.get("tool") == idname else {}
        order = [i if isinstance(i, str) else f"{i[1]}|{i[2]}" if i[0] == "E" else i[1]             # (Array's are plain names)
                 for i in (spec or {}).get("inputs") or []] if key == BUILD else []
        order = [NEW, *(order or [f"{e[0]}|{e[1]}" for e in edges] + obs)]              # (all of them count)
        where = {"obs": obs, "edges": edges, "order": order, "where": at}
        for p in ([{k: rec.get(k) for k in ("obs", "edges", "order", "where")}] if rec and rec["op"] == idname else []) + [where]:
            out.append((idname, {**base, **options}, p))
    return out


def reopen(context, ob):
    """Open the tool that built `ob` with its options and picks. True, or False (why: _last["refused"])."""
    ob = built_object(ob)
    _last.update(refused="no tool is known for it", tool="")
    if "sc_softmod" in ob:                              # the newest thing done to it; after Discard All Changes its own tool opens
        return bool({'RUNNING_MODAL', 'FINISHED'} & bpy.ops.surfcore.soft_mod('INVOKE_DEFAULT', True, edits=ob.name))
    if opens_trim(ob):
        from .trimtool import record_of
        try:
            r = bpy.ops.surfcore.trim('INVOKE_DEFAULT', sc_reopen=record_of(ob)[0].name)
        except RuntimeError as e:
            _last["refused"] = str(e).strip().splitlines()[-1]
            return False
        return 'RUNNING_MODAL' in r
    from . import transformerrig
    if transformerrig.rig_of(ob) is not None:           # a part of a Transformer Rig: the rig is picked, its control box shown
        return transformerrig.reopen(bpy.context, ob)
    if rigrecord.valid(ob):                             # Twist, Bend, Conform Rig: what they changed, not what built it before
        return rigrecord.reopen(ob)
    if "sc_subd_align" in ob:                           # Subdiv Align Curve / Surface: on the mesh
        from .subdalign import reopen as reopen_border
        return reopen_border(ob)
    for idname, options, picks in candidates(ob):
        if _cls(idname) is None or not hasattr(_cls(idname), "sc_reopen") and "sc_reopen" not in _props(idname):
            continue
        missing = [n for n in [*(picks["obs"] or []), *(e[0] for e in picks["edges"] or [])] if n not in bpy.data.objects]
        unused = {n for n in missing if n not in _strings(link_of(ob)[1] or {}) and n not in json.dumps(options)}
        if unused:                                      # something else was picked as well when the tool ran
            missing = [n for n in missing if n not in unused]
            picks = {"obs": [n for n in picks["obs"] if n not in unused], "edges": [e for e in picks["edges"] or [] if e[0] not in unused],
                     "order": [k for k in picks["order"] or [] if k.split("|")[0] not in unused], "where": picks["where"]}
        if missing:
            _last["refused"] = f"its input {missing[0]} is missing"
            continue
        data = {"ob": ob.name, "first": True, **picks}
        mod, fn = idname.split(".")
        try:
            # True: the tool becomes the last operation (options window, its own undo step)
            r = getattr(getattr(bpy.ops, mod), fn)('EXEC_DEFAULT', True, sc_reopen=json.dumps(data), **to_call(idname, options))
        except (RuntimeError, TypeError) as e:
            _last["refused"] = str(e).strip().splitlines()[-1]
            continue
        if 'FINISHED' in r:
            return True
    return False


def _props(idname):
    mod, fn = idname.split(".")
    return getattr(getattr(bpy.ops, mod), fn).get_rna_type().properties


def opens_trim(ob):
    """Trim Surface is what Query Edit opens on `ob`: a surface that it cut with history and no other tool built, or a piece that
    Divide made."""
    from .trimtool import record_of
    key, spec = link_of(ob)
    return (key is None and _json(ob, "sc_align") is None or bool(spec) and spec.get("tool") == "COPYSURF" and TOOL_KEY not in ob) \
        and record_of(ob)[0] is not None


def has_tool(ob):
    """Construction history that Query Edit can open (also a curve's, a blend surface's, Align's)."""
    if ob is None or ob.get("sc_display"):
        return False
    if "sc_softmod" in ob or "sc_subd_align" in ob or rigrecord.valid(ob):       # Soft Proportional Modification, a rig
        return True
    from . import transformerrig
    if transformerrig.rig_of(ob) is not None:
        return True
    return bool(link_of(built_object(ob))[0]) or _json(ob, "sc_align") is not None or opens_trim(ob)


def manipulators(ob):
    """Start the manipulators in the view of a tool that has them, on `ob`. True: it has."""
    from . import draftman, featman, filletradius, meshman, profileman, tubeman, varoffman
    for mod, test in ((varoffman, lambda o: (history_spec(o) or {}).get("tool") == "VAROFFSET"), (draftman, draftman.is_draft),
                      (filletradius, filletradius.is_variable_fillet), (tubeman, tubeman.is_tubular), (profileman, profileman.is_profile),
                      (meshman, meshman.has_manips), (featman, featman.is_feature)):
        if test(ob):
            mod.start_later(ob.name)
            return True
    return False


def _view_override(context):
    """The main window's 3D view, for operators started from a timer."""
    from .floatopts import main_window
    win = main_window(context.window_manager)
    area = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None) if win else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    return context.temp_override(window=win, area=area, region=region) if region else None


def _open_later(name):
    ob, over = object_named(name), _view_override(bpy.context)
    if ob is None or over is None:
        return None
    with over:
        try:
            if reopen(bpy.context, ob):
                if "sc_softmod" not in ob and not rigrecord.valid(ob):
                    manipulators(object_named(name))
            else:
                print(f"surfcore: Query Edit {name!r}: {_last['refused']}")
                bpy.ops.surfcore.history_edit('INVOKE_DEFAULT', target=name, window=True)
        except RuntimeError as e:
            print("surfcore: Query Edit:", str(e).strip().splitlines()[-1])
    return None


# --------------------------------------------------------------------------- other inputs for an opened tool

def opened_on(op):
    """(object, tool) when the last operation `op` is a tool opened by Query Edit that can take other inputs, else None."""
    text = getattr(op.properties, "sc_reopen", "") if op is not None else ""
    if not text:
        return None
    idname = "surfcore." + op.bl_idname[len("SURFCORE_OT_"):]
    ob = object_named(json.loads(text)["ob"])
    return (ob, idname) if ob is not None else None


def takes_inputs(idname):
    from .prompts import need_of
    return idname == "surfcore.surface_fillet" or need_of(idname) is not None and "sc_repick" in _props(idname)


class SURFCORE_OT_history_inputs(bpy.types.Operator):
    """Change the inputs of the tool opened by Query Edit: they are picked; Shift+click un-picks one, a click picks
    another in its place; Enter (or the last one needed) rebuilds the object with them"""
    bl_idname = "surfcore.history_inputs"
    bl_label = "Change Inputs"

    def execute(self, context):
        from .floatopts import current
        op, _live = current(context.window_manager)
        at = opened_on(op)
        if at is None or not takes_inputs(at[1]):
            self.report({'INFO'}, "Open a tool with Query Edit first")
            return {'CANCELLED'}
        ob, idname = at
        data, options = json.loads(op.properties.sc_reopen), {}
        hidden = {p.identifier for p in _props(idname) if p.is_hidden}
        for k, v in tool_options(_AsOp(op, idname)).items():          # (the hidden ones tell the old inputs)
            if k not in hidden or k.startswith("sc_view"):
                options[k] = v
        bpy.app.timers.register(lambda: _repick_later(ob.name, idname, options, data), first_interval=0.01)
        return {'FINISHED'}


class _AsOp:
    """An operator of the window manager's list as tool_options reads it."""

    def __init__(self, op, idname):
        self.properties, self._cls = op.properties, _cls(idname)

    def __getattr__(self, name):
        return getattr(self.properties, name)


def _repick_later(name, idname, options, data):
    over = _view_override(bpy.context)
    if over is None or name not in bpy.data.objects:
        return None
    with over:
        repick(bpy.context, name, idname, options, data)
    return None


def repick(context, name, idname, options, data):
    """Start the tool on the object `name` with its inputs picked, waiting for others."""
    own = {"sc_repick": True} if "sc_repick" in _props(idname) else {}
    _set_picks(context, data if own else {})            # (Surface Fillet picks its two sets anew)
    again = json.dumps({"ob": name, "first": False, "gone": data.get("gone", [])})
    mod, fn = idname.split(".")
    try:
        getattr(getattr(bpy.ops, mod), fn)('INVOKE_DEFAULT', True, sc_reopen=again, **own, **to_call(idname, options))
    except RuntimeError as e:
        print("surfcore: Change Inputs:", str(e).strip().splitlines()[-1])


def draw_opened(op, layout):
    """The options window's line for a tool opened by Query Edit. The number of rows drawn."""
    at = opened_on(op)
    if at is None:
        return 0
    col = layout.column(align=True)                     # (two lines: side by side both texts were cut off)
    col.label(text=f"Edits {at[0].name}", icon='FILE_REFRESH')
    rows = 1
    for line in str(at[0].get("sc_comment", "")).splitlines():      # (Alias shows the object's comment here)
        col.label(text=line, icon='TEXT')
        rows += 1
    if not takes_inputs(at[1]):
        return rows
    col.operator("surfcore.history_inputs")
    return rows + 1


def draw_box(layout, context):
    sc_ = context.scene
    col = layout.column(align=True)
    on = suspended(sc_)
    col.label(text="Construction History: " + (f"suspended ({len(pending(sc_))} changed)" if on else "rebuilds on"))
    row = col.row(align=True)
    row.operator("surfcore.history_rebuilds", text="Suspend Rebuilds", depress=on).action = "SUSPEND"
    row.operator("surfcore.history_rebuilds", text="Resume Rebuilds").action = "RESUME"


def register():
    bpy.utils.register_class(SURFCORE_OT_history_rebuilds)
    bpy.utils.register_class(SurfcoreHistoryOption)
    bpy.utils.register_class(SURFCORE_OT_history_edit)
    bpy.utils.register_class(SURFCORE_OT_history_inputs)
    bpy.types.WindowManager.surfcore_history_options = bpy.props.CollectionProperty(type=SurfcoreHistoryOption)
    bpy.types.WindowManager.surfcore_history_target = bpy.props.StringProperty(default="")
    bpy.types.Scene.surfcore_history_suspended = bpy.props.BoolProperty(
        name="Rebuilds Suspended", default=False, options=set(),
        description="Construction history rebuilds are suspended (Suspend / Resume Rebuilds)")


def unregister():
    if hasattr(bpy.types.Scene, "surfcore_history_suspended"):
        del bpy.types.Scene.surfcore_history_suspended
    for k in ("surfcore_history_options", "surfcore_history_target"):
        if hasattr(bpy.types.WindowManager, k):
            delattr(bpy.types.WindowManager, k)
    bpy.utils.unregister_class(SURFCORE_OT_history_inputs)
    bpy.utils.unregister_class(SURFCORE_OT_history_edit)
    bpy.utils.unregister_class(SurfcoreHistoryOption)
    bpy.utils.unregister_class(SURFCORE_OT_history_rebuilds)
