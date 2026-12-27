# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Fillet's Flow Control (Start / Interior / End) and Modify Range as Alias 2027.1 (alias_check/FILLET_FLOW_2027.md): the
options, and what of them goes to the core (fillet_flow.rs), which cuts the fillet's ends and joints.

A fillet's history holds them as "flow": [start, interior, end, range start, range end]. A history without that key is from before
they were built (v0.443.0): its ends stay as they were. With "rule": "ALIAS2027" (since 2026-12-27) Auto ends like Default where one
surface runs on by more than three chords of the section beyond the end of the other; without it the fillet goes on to its end. With "held"
(since 2026-12-27, Surfcore's own) an Edge Align or Connect Ends line that lies too obliquely for the fillet's sections, or runs past a side
closed to a point, is laid square as Extend does, and the report says so; without it such a fillet could fold. With "steep" (since 2026-12-27) Edge
Align leaves a surface whose edge lies within 10 degrees of the fillet's direction toward the other one's end, as Alias; without it by that edge up
to 5.7 degrees and square beyond."""
from bpy.props import BoolProperty, EnumProperty, FloatProperty

ENDS = [
    ("AUTO", "Auto", "Edge Align; Extend where that would be too oblique; Default where one side runs on far beyond the other (Alias default)"),
    ("DEFAULT", "Default", "Square to the fillet, where the first of the two sides ends"),
    ("EXTEND", "Extend", "Square to the fillet, where the last of the two sides ends"),
    ("CONNECT", "Connect Ends", "From the end of one side to the end of the other, in a plane"),
    ("EDGE_ALIGN", "Edge Align", "From the end of one side to the end of the other, along the surfaces' own end edges")]
INTERIOR = [
    ("AUTO", "Auto", "Edge Align; joints of both sides close to each other become one (Alias default)"),
    ("DEFAULT", "Default", "Square to the fillet at every joint"),
    ("CONNECT", "Connect Ends", "As Edge Align, each joint in a plane"),
    ("EDGE_ALIGN", "Edge Align", "From every joint along the surfaces' own edge to the other side"),
    ("IGNORE", "Ignore Junctions", "Square to the fillet at every joint, as Default")]


class FlowOptions:
    """The options (a mixin of Surface Fillet's operator)."""
    flow_start: EnumProperty(name="Start", items=ENDS, default="AUTO", description="How the fillet ends at its start")
    flow_interior: EnumProperty(name="Interior", items=INTERIOR, default="AUTO",
                                description="How the fillet's surfaces meet where one of the picked surfaces ends and the next begins")
    flow_end: EnumProperty(name="End", items=ENDS, default="AUTO", description="How the fillet ends at its end")
    modify_range: BoolProperty(name="Modify Range", default=False,
                               description="Build only a part of the fillet (at an end whose flow is Default; Alias: off)")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, description="Fraction of the fillet's length")
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Fraction of the fillet's length")

    def flow_spec(self):
        on = self.modify_range
        return [self.flow_start, self.flow_interior, self.flow_end, self.range_start if on else 0.0, self.range_end if on else 1.0]

    def flow_keys(self):
        """The history's keys."""
        return {"flow": self.flow_spec(), "rule": "ALIAS2027", "held": True, "steep": True}

    def draw_flow(self, layout, interior=True):
        box = layout.box()
        box.label(text="Flow Control")
        box.prop(self, "flow_start")
        if interior:
            box.prop(self, "flow_interior")
        box.prop(self, "flow_end")
        if "DEFAULT" in (self.flow_start, self.flow_end):
            box.prop(self, "modify_range")
            if self.modify_range:
                if self.flow_start == "DEFAULT":
                    box.prop(self, "range_start")
                if self.flow_end == "DEFAULT":
                    box.prop(self, "range_end")


def from_spec(spec):
    """The options of a stored history."""
    f = spec.get("flow")
    if not f:
        return {}
    return {"flow_start": f[0], "flow_interior": f[1], "flow_end": f[2], "modify_range": f[3] > 0.0 or f[4] < 1.0,
            "range_start": f[3], "range_end": f[4]}


def for_core(spec):
    """The core's flow argument, or None (a history from before). A variable radius starts where the surface does."""
    f = spec.get("flow")
    if f and spec.get("rule") == "ALIAS2027":
        f = ["AUTO_NEAR" if x == "AUTO" else x for x in f[:3]] + list(f[3:])
    if f and spec.get("held"):
        f = [f[0] + "_HELD", f[1], f[2] + "_HELD", *f[3:]]
    if f and spec.get("steep"):
        f = [f[0] + "_STEEP", f[1], f[2] + "_STEEP", *f[3:]]
    return (f[0], f[1], f[2], float(f[3]), float(f[4]), bool(spec.get("end_radius"))) if f else None


def core_args(spec, loops):
    """{flow, trims_a, trims_b} for the core's fillet of two surfaces; loops(k): the trims of input k. {}: the older ends."""
    flow = for_core(spec)
    if flow is None:
        return {}
    trims = [[[tuple(q[:2]) for q in lp] for lp in loops(k) or []] for k in (0, 1)]
    return {"flow": flow, "trims_a": trims[0], "trims_b": trims[1]}


def noted(sc, spec, build):
    """build(), and what to say about its ends: (the result, text or ""); `noted.text`: the last one that said something (the operator's message)."""
    if not spec.get("held"):
        return build(), ""
    sc.fillet_flow_note()                       # (what earlier fillets left)
    res = build()
    start, end, off = sc.fillet_flow_note()
    names = {x[0]: x[1] for x in ENDS}
    out = [f"{w}: {names[spec['flow'][i]]} would lie too obliquely here, square instead (as Extend)" for w, i, on in (("Start", 0, start), ("End", 2, end)) if on]
    if off > 5.0 * spec.get("within", 1e300):
        from .units import mm_per_unit
        out.append(f"the oblique end is up to about {2.0 * off * mm_per_unit():.2g} mm off the ball between the contacts")
    noted.text = "; ".join(out) or noted.text
    return res, "; ".join(out)


noted.text = ""
