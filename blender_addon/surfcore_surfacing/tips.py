# SPDX-License-Identifier: GPL-3.0-or-later
"""Tooltips of palette buttons whose operator serves several tools (Use Tool, Pick Mode, Shell booleans ...) or has another name than the
button: the tool's whole Alias name (the button may show only Alias' short one) and what it does. In the class: `description = classmethod(tip)`."""
import bpy


def entry(op, properties):
    """The palette's name for an operator ("surfcore.pick_mode") with these properties (all, when several buttons start the same), or None."""
    from . import palette
    out = []
    for table in palette.ALL_TABLES:
        for e in table:
            if len(e) < 2 or e[1] is None:
                continue
            for o, props in (e[1].values() if isinstance(e[1], dict) else [(e[1], e[2] if len(e) > 2 else {})]):
                if o == op and all(getattr(properties, k, None) == v for k, v in props.items()):
                    out += [e[0]] * (e[0] not in out)
    return " / ".join(out) or None


def named(label, text):
    """The text with the tool's name in front, unless it begins with it."""
    if not label or text.lower().startswith(label.lower()):
        return text
    return f"{label}: {text}" if text else label


def tip(cls, context, properties):
    idn = cls.bl_idname
    op = idn if "." in idn else idn.replace("_OT_", ".", 1).lower()
    label, text = entry(op, properties), cls.__doc__ or ""
    if op == "surfcore.use_tool":
        tools = [c for c in bpy.types.WorkSpaceTool.__subclasses__() if getattr(c, "bl_idname", "") == properties.tool]
        text = getattr(tools[-1], "bl_description", "") if tools else ""
        label = label or (tools[-1].bl_label if tools else None)
    return named(label, " ".join(text.split()))
