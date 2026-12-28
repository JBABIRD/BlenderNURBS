# SPDX-License-Identifier: GPL-3.0-or-later
"""Create Metadata (Alias 2027 help, Surface Tool Common Parameters): a tool with the option on stores its settings
on the objects it makes. They stay after Delete History. Picking such an object and starting the same tool loads
them into the tool (Alias prompts to load them), and the tool waits for its inputs. Query Edit shows them."""
import json

import bpy

META_KEY = "sc_metadata"
# the tools with Alias' Create Metadata option (Surfcore operator: Alias' pref, every one on by default); wrap() gives
# a tool without its own create_metadata the option (drawn last when the tool has its own draw)
TOOLS = {
    "surfcore.stitch_seam": "mo_auto_stitch_create_metadata", "surfcore.fit_scan": "mo_fit_scan_create_metadata",
    "surfcore.accelerated_surface": "mo_accelerated_surface_create_metadata",
    "surfcore.array_tool": "mo_arraytool_createmetadata", "surfcore.surface_array": "mo_surfacearr_createmetadata",
    "surfcore.corner_blend": "mo_cornerblend_create_metadata",
    "surfcore.ball_corner": "mo_ballcorner_create_metadata", "surfcore.bridge_fillet": "mo_bridge_fillet_create_metadata",
    "surfcore.combine_surfaces": "mo_combine_surfaces_create_metadata",
    "surfcore.curve_fillet": "mo_curve_fillet_create_metadata", "surfcore.curve_offset": "mo_curve_offset_create_metadata",
    "surfcore.draft": "mo_draft_create_metadata", "surfcore.fillet_flange": "mo_fillet_flange_create_metadata",
    "surfcore.surface_fillet": "mo_fillet_srf_create_metadata", "surfcore.panel_gap": "mo_panel_gap_create_metadata",
    "surfcore.profile_blend": "mo_profile_blend_create_metadata", "surfcore.profile": "mo_profile_create_metadata",
    "surfcore.rail": "mo_rail_create_metadata", "surfcore.square": "mo_square_create_metadata",
    "surfcore.surface_offset": "mo_surface_offset_create_metadata",
    "surfcore.object_offset": "mo_ch_offset_create_metadata",
    "surfcore.feature_modifier": "mo_feature_modifier_create_metadata",
    "surfcore.nurbs_to_subdiv": "mo_surface_to_subdiv_create_metadata",
    "surfcore.surface_from_mesh": "mo_quicksrf_create_metadata",
    "surfcore.symmetric_fillet_line": "mo_symmetric_fillet_create_metadata",
    "surfcore.trim_convert": "mo_trim_convert_create_metadata", "surfcore.tube": "mo_tubular_offset_create_metadata",
    "surfcore.tube_flange": "mo_tube_create_metadata",
    "surfcore.variable_offset": "mo_variable_surface_offset_create_metadata",
}
_SKIP = {"rna_type", "sc_options_only", "sc_inputs", "sc_input_edges", "sc_reopen", "sc_repick", "sc_again", "sc_next", "sc_applied", "update", "undo_all", "create_metadata"}


def _owner(ob):
    return ob.parent if ob.get("sc_display") and ob.parent is not None else ob


def option_values(op):
    """The tool's visible, editable settings (what its options window shows) as JSON values; lengths in metres."""
    from .units import to_metres
    lengths = getattr(type(op), "_sc_length_defaults", {})
    out = {}
    for p in op.properties.bl_rna.properties:
        n = p.identifier
        if n in _SKIP or p.is_hidden or p.is_readonly or p.type in {'POINTER', 'COLLECTION'} \
                or (p.is_skip_save and n not in lengths      # lengths are SKIP_SAVE (units.real_lengths)
                    and n not in getattr(type(op), "META_KEEP", ())):      # start anew, yet belong to the result
            continue
        if n in getattr(type(op), "ONLY_WITH", {}) and not getattr(op, type(op).ONLY_WITH[n]):     # (a switch that is off)
            continue
        v = getattr(op, n)
        if p.type == 'ENUM' and p.is_enum_flag:
            v = sorted(v)
        elif not isinstance(v, (str, bool, int, float)):
            v = list(v)
        if n in lengths:
            v = to_metres(v, bpy.context.scene)
        out[n] = v
    return out


def write(op, obs, idname):
    """Store the tool's settings on the objects it made (idname: the operator's "surfcore.x" id; inside execute
    op.bl_idname reads SURFCORE_OT_x)."""
    data = json.dumps({"tool": idname, "label": op.bl_label, "options": option_values(op)})
    n = 0
    for o in obs:
        if o is not None and not o.get("sc_display"):
            o[META_KEY] = data
            n += 1
    return n


def read(ob):
    try:
        return json.loads(ob[META_KEY]) if ob is not None and META_KEY in ob else None
    except (TypeError, ValueError):
        return None


def has_history(ob):
    """Construction history on the object (sc_build) or on a Stitch And Seam group above it (sc_stitch)."""
    from .history import history_spec
    if history_spec(ob) is not None:
        return True
    p = ob
    while p is not None:
        if p.get("sc_stitch"):
            try:
                return bool(json.loads(p["sc_stitch"]).get("history"))
            except (TypeError, ValueError):
                return False
        p = p.parent
    return False


_last_loaded = {}       # idname -> the options loaded at the last start (for tests)


def load(op, context, idname):
    """At the tool's start, as Alias: when only objects made by this tool with metadata are picked and they have
    no construction history (with history Alias goes to Query Edit), the first one's settings are loaded into the
    tool (Alias asks first) and they are un-picked; the tool then waits for its inputs. Returns the source's name
    or None."""
    from .units import to_units
    lengths = getattr(type(op), "_sc_length_defaults", {})
    props = op.properties.bl_rna.properties
    sel = []
    for o in context.selected_objects:
        w = _owner(o)
        if w not in sel:
            sel.append(w)
    metas = [read(o) for o in sel]
    if not sel or any(m is None or m.get("tool") != idname for m in metas) or any(has_history(o) for o in sel):
        return None
    for k, v in metas[0].get("options", {}).items():
        if k not in props or k in _SKIP:
            continue
        if k in lengths:
            v = to_units(v, context.scene)
        elif isinstance(v, list) and props[k].type == 'ENUM':
            v = set(v)
        try:
            setattr(op, k, v)
        except (AttributeError, TypeError, ValueError):
            pass
    if idname == "surfcore.tube" and any(metas[0].get("options", {}).get(k) for k in ("tangent_offset", "normal_offset")):
        op.old_offsets = True                           # (written by v0.488.0 or older: lengths)
    _last_loaded[idname] = dict(metas[0].get("options", {}))
    for o in sel:
        o.select_set(False)
        for ch in o.children:
            if ch.get("sc_display"):
                ch.select_set(False)
    from . import remember_selection
    remember_selection(context.view_layer)
    op.report({'INFO'}, f"{op.bl_label}: loaded the settings of {sel[0].name}'s metadata")
    return sel[0].name


def wrap(cls):
    """A tool of TOOLS gets the Create Metadata option (unless it has its own) and its execute is wrapped: what it
    makes gets its settings while the option is on."""
    idname = getattr(cls, "bl_idname", "")
    if idname not in TOOLS or not hasattr(cls, "execute"):
        return cls
    ann = dict(cls.__dict__.get("__annotations__", {}))
    if "create_metadata" not in ann:
        ann["create_metadata"] = bpy.props.BoolProperty(
            name="Create Metadata", default=True,
            description=f"The results keep the settings; picking one (without history) and starting the tool again "
                        f"loads them (Alias' pref {TOOLS[idname]}: on)")
        cls.__annotations__ = ann
        own_draw = cls.__dict__.get("draw")
        if own_draw is not None:
            def draw(self, context):
                own_draw(self, context)
                self.layout.prop(self, "create_metadata")
            draw.__doc__ = own_draw.__doc__
            cls.draw = draw
    orig = cls.execute

    def execute(self, context):
        before = set(bpy.data.objects.keys())
        r = orig(self, context)
        if 'FINISHED' in r and self.create_metadata:
            write(self, [o for o in bpy.data.objects if o.name not in before], idname)
        return r

    execute.__doc__ = orig.__doc__
    cls.execute = execute
    return cls


def info_lines(ob):
    """Query Edit's lines for an object with metadata."""
    m = read(ob)
    if m is None:
        return []
    opts = m.get("options", {})
    return [f"Metadata: {m.get('label', m.get('tool'))}, {len(opts)} settings"] + \
        [f"  {k}: {v}" for k, v in list(opts.items())[:12]]
