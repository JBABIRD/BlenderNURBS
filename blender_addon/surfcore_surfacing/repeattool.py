# SPDX-License-Identifier: GPL-3.0-or-later
"""Repeat Last Tool (user request 2026-12-29; Alias: Reinvoke Last, "the same as choosing it again"): Enter in the 3D view while no tool runs
starts the last tool again, as its palette button does: with its last options, waiting for new picks.

    note        prompts.starts_tool tells every tool the user starts; only modelling tools that wait for picks count (`table`): not picking, views,
                shades, locators, layers, nor what acts at once
    fresh       what the last run took or built is unpicked; what was picked after it stays and is input
    taken       a drawing tool uses Enter itself just now (their key operators pass Enter on when they have nothing to end)"""
import json

import bpy

_last = {"entry": None}          # the palette entry (label, operator or {"CURVE": ..., "SURFACE": ...}, options that make the entry)
_table = {}                      # operator, or workspace tool -> its palette entries
TABLES = ("TRANSFORM", "CURVES", "KEYPOINT", "BLEND_CURVE", "CURVE_EDIT", "OBJECT_EDIT", "SURFACES", "SURFACE_EDIT", "SUBDIVISION", "MESH", "CONSTRUCTION")
NO_TOOLS = {"surfcore.move_tool", "surfcore.rotate_tool", "surfcore.scale_tool", "surfcore.scale_np_tool", "builtin.transform"}     # (they stay on anyway)
AT_ONCE = {"surfcore.add_points", "surfcore.transform_curve", "surfcore.stretch", "surfcore.trim_convert", "surfcore.mesh_patch", "surfcore.mesh_bridge",
           "surfcore.mesh_merge"}                            # tools without a wait of their own that do nothing while nothing is picked
_keymaps = []


def _class(op):
    mod, fn = op.split(".")
    try:
        return getattr(bpy.types, getattr(getattr(bpy.ops, mod), fn).get_rna_type().identifier, None)
    except (AttributeError, KeyError):
        return None


def table():
    """{operator or workspace tool: [palette entry]} of the tools that count."""
    if not _table:
        from . import palette
        for name in TABLES:
            for e in getattr(palette, name):
                if len(e) < 2 or e[1] in (None, "MENU"):
                    continue
                if isinstance(e[1], dict):
                    for op, props in e[1].values():
                        _table.setdefault(op, []).append((e[0], e[1], props))
                elif e[1] == palette.TOOL:
                    if e[2]["tool"] not in NO_TOOLS:
                        _table.setdefault(e[2]["tool"], []).append(e)
                elif e[1] in AT_ONCE or hasattr(_class(e[1]), "modal"):
                    _table.setdefault(e[1], []).append(e)
    return _table


def note(op):
    """The user started the operator `op` (from the palette, a marking menu or here)."""
    idn = getattr(type(op), "bl_idname", "")
    if any(getattr(op, n, False) for n in ("sc_options_only", "sc_repick", "sc_reopen")):      # (an option box, Query Edit)
        return
    from .palette import TOOL
    entries = table().get(op.tool if idn == TOOL else idn)
    if entries:
        _last["entry"] = next((e for e in entries if all(getattr(op, k, None) == v for k, v in e[2].items())), entries[0])


def note_entry(label):
    """A palette button that takes a curve or a surface (Extend, Attach ...) waits for either."""
    e = next((e for es in table().values() for e in es if e[0] == label and isinstance(e[1], dict)), None)
    if e is not None:
        _last["entry"] = e


def active_tool(context):
    try:
        t = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
    except (AttributeError, TypeError):
        return ""
    return t.idname if t is not None else ""


def taken(context):
    """Does the active drawing tool use Enter itself just now (a curve being drawn, handles shown ...)?"""
    from . import blendedit, cos, curves, handles, place, planeman, vecman
    from .prompts import _tool_kind
    t = active_tool(context)
    if t == "surfcore.cos_tool":
        return cos.building(context) is not None
    if t == "surfcore.place_tool":
        return bool(place._state(context.scene).get("src"))
    if t in handles.TOOL_IDS.values():
        return handles.handle_curve(context) is not None
    if t == "surfcore.blend_edit_tool":
        return blendedit.edited(context) is not None
    if t == "surfcore.cons_plane_tool":
        return planeman.modified(context) is not None
    if t == "surfcore.cons_vector_tool":
        return vecman.state(context)[0] is not None
    return t.startswith("surfcore.") and bool(_tool_kind(t)) and curves.building(context) is not None


def running(context):
    """Does a tool run that waits for something (handles of a finished one do not count)?"""
    from .prompts import waiting
    if waiting["tool"]:
        return True
    names = {"SURFCORE_OT_palette_tool"} | {getattr(_class(op), "__name__", "") for op in table()}
    return any(m.bl_idname in names for w in context.window_manager.windows for m in w.modal_operators)


def hint(context):
    """For the status bar: what Enter starts now, or ""."""
    from .palette import TOOL
    e = _last["entry"]
    if e is None or context.mode != 'OBJECT' or e[1] == TOOL and e[2]["tool"] == active_tool(context) or taken(context):
        return ""
    return f"Enter: {e[0].rstrip('.')} again"


def fresh(context):
    """What was picked before the last tool was done (its inputs, what it built) is no input of the next run."""
    from .autoalign import _select
    from .edges import edge_key, picked
    from .surftools import NEW, _pick_order
    if NEW not in _pick_order:
        return
    new = set(_pick_order[_pick_order.index(NEW) + 1:])
    obs = [(o.parent or o) if o.get("sc_display") else o for o in context.selected_objects]
    names = list(dict.fromkeys(o.name for o in obs))
    edges = picked(context.scene)
    keep, stay = sorted((n for n in names if n in new), key=_pick_order.index), [e for e in edges if edge_key(e) in new]
    if len(keep) < len(names) or len(stay) < len(edges):
        _select(context, keep, stay, keep[-1] if keep else None)


def start(context):
    """The last tool, as its palette button starts it."""
    from .palette import _picked_kind
    from .prompts import new_tool
    label, op, props = _last["entry"][:3]
    new_tool(context)
    fresh(context)
    if isinstance(op, dict):
        pick = op.get(_picked_kind(context))
        op, props = pick if pick is not None else ("surfcore.palette_tool", {"op": "surfcore.alias_dispatch", "label": label, "props": json.dumps({"name": label})})
    mod, fn = op.split(".")
    getattr(getattr(bpy.ops, mod), fn)('INVOKE_DEFAULT', True, **props)          # (True: with its undo step and options window)


class SURFCORE_OT_repeat_tool(bpy.types.Operator):
    """Start the last tool again, as if it was chosen in the palette: with its last options, for new picks (Alias: Reinvoke Last)"""
    bl_idname = "surfcore.repeat_tool"
    bl_label = "Repeat Last Tool"

    key: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})          # started by Enter: only while nothing else uses it

    @classmethod
    def poll(cls, context):
        return _last["entry"] is not None and context.mode == 'OBJECT' and context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        if self.key and (running(context) or taken(context)):
            return {'CANCELLED', 'PASS_THROUGH'}
        return self.execute(context)

    def execute(self, context):
        try:
            start(context)
        except RuntimeError as e:
            self.report({'WARNING'}, str(e).strip().splitlines()[-1])
        return {'CANCELLED'}                                # the started tool is the last operation, not this one


def register():
    bpy.utils.register_class(SURFCORE_OT_repeat_tool)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name="3D View", space_type='VIEW_3D')
        for k in ('RET', 'NUMPAD_ENTER'):
            kmi = km.keymap_items.new("surfcore.repeat_tool", k, 'PRESS')
            kmi.properties.key = True
            _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (RuntimeError, ReferenceError):
            pass
    _keymaps.clear()
    _table.clear()
    _last["entry"] = None
    bpy.utils.unregister_class(SURFCORE_OT_repeat_tool)
