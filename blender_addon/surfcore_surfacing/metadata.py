# SPDX-License-Identifier: GPL-3.0-or-later
"""Create Metadata (Alias 2027 help, Surface Tool Common Parameters): a tool with the option on stores its settings
on the objects it makes. They stay after Delete History. Picking such an object and starting the same tool loads
them into the tool (Alias prompts to load them); the object is not used as an input. Query Edit shows them."""
import json

import bpy

META_KEY = "sc_metadata"
# the tools with Alias' Create Metadata option, by Surfcore operator (the option is the operator's create_metadata)
TOOLS = {"surfcore.stitch_seam", "surfcore.fit_scan"}
_SKIP = {"rna_type", "sc_options_only", "sc_inputs", "sc_applied", "update", "create_metadata"}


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
                or (p.is_skip_save and n not in lengths):     # lengths are SKIP_SAVE (units.real_lengths)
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


def load(op, context, idname):
    """At the tool's start: a picked object with this tool's metadata loads its settings into the tool (as Alias
    when its prompt is accepted) and is un-picked. Returns the source object's name or None."""
    from .units import to_units
    lengths = getattr(type(op), "_sc_length_defaults", {})
    props = op.properties.bl_rna.properties
    src = None
    for o in list(context.selected_objects):
        m = read(_owner(o))
        if m is None or m.get("tool") != idname:
            continue
        if src is None:
            src = _owner(o)
            for k, v in m.get("options", {}).items():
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
        o.select_set(False)
        for ch in o.children:
            if ch.get("sc_display"):
                ch.select_set(False)
    if src is not None:
        from . import remember_selection
        remember_selection(context.view_layer)
        op.report({'INFO'}, f"{op.bl_label}: loaded the settings of {src.name}'s metadata")
    return src.name if src is not None else None


def wrap(cls):
    """Wrap a tool's execute: what it makes gets its settings (with create_metadata on)."""
    if getattr(cls, "bl_idname", "") not in TOOLS or "create_metadata" not in cls.__dict__.get("__annotations__", {}):
        return cls
    orig = cls.execute
    idname = cls.bl_idname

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
