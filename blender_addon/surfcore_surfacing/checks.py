# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' Continuity Check tool option (default off in Alias' prefs) for the surface tools that have it: after the
tool builds, a Surface Continuity locator measures the new surfaces against the surfaces they meet (as Ball Corner's
own option, diagnose.continuity_locator with only = the new surface)."""
import json

import bpy

# operator -> Alias' pref (off by default, except the tools of DEFAULT_ON)
TOOLS = {
    "surfcore.bridge_fillet": "mo_bridge_fillet_continuity_check",
    "surfcore.draft": "mo_draft_continuity_check",
    "surfcore.fillet_flange": "mo_fillet_flange_continuity_check",
    "surfcore.surface_fillet": "mo_fillet_srf_continuity_check",
    "surfcore.multi_blend": "mo_multiblend_check_deviation",
    "surfcore.panel_gap": "mo_panel_gap_continuity_check",
    "surfcore.profile_blend": "mo_profile_blend_continuity_check",
    "surfcore.profile": "mo_profile_continuity_check",
    "surfcore.rail": "mo_rail_continuity_check",
    "surfcore.square": "mo_square_continuity_check",
    "surfcore.symmetric_fillet_line": "mo_symmetric_fillet_continuity_check",
    "surfcore.tube_flange": "mo_tube_continuity_check",
    "surfcore.revolve": "mo_revolve_cont_check",
}
DEFAULT_ON = {"surfcore.revolve"}
# Inter Continuity Check: between the pieces one run builds (all off in Alias' prefs)
INTER = {
    "surfcore.surface_fillet": "mo_fillet_inter_continuity_check",
    "surfcore.draft": "mo_draft_inter_continuity_check",
    "surfcore.fillet_flange": "mo_fillet_flange_inter_continuity_check",
    "surfcore.tube_flange": "mo_tube_inter_continuity_check",
    "surfcore.tube": "mo_tubular_offset_inter_continuity_check",
}             # Alias' pref on: reported only where the result meets an input surface
_CONT_PROPS = ("continuity", "continuity_a", "continuity_b", "edge_continuity", "section", "continuity_type",
               "cont_a", "cont_b", "start_continuity", "end_continuity")
MAX_NEW = 8
MAX_NEIGHBOURS = 60


def level(op):
    """What the check looks for: G2 when the tool asks for curvature anywhere, else G1."""
    vals = []
    for p in _CONT_PROPS:
        v = getattr(op, p, None)
        if isinstance(v, str):
            vals.append(v.upper())
    if any("G2" in v or "CURV" in v for v in vals):
        return "G2"
    return "G1"


def neighbours(context, new):
    """The surfaces a new surface is checked against (as Alias' check: the tool's inputs): its history's input
    surfaces, the surfaces of picked edges, and the surfaces that input curves on surface lie on."""
    out = []
    names = set()
    try:
        spec = json.loads(new.get("sc_build", "{}"))
    except (TypeError, ValueError):
        spec = {}

    def add(n):
        o = bpy.data.objects.get(n) if isinstance(n, str) else None
        if o is not None and o is not new and "sc_surface" in o and n not in names:
            out.append(o)
            names.add(n)

    for n in spec.get("surfaces", []):
        add(n)
    for e in spec.get("edges", []) or []:
        if isinstance(e, (list, tuple)) and e:
            add(e[0])
    for n in spec.get("curves", []) or []:
        c = bpy.data.objects.get(n) if isinstance(n, str) else None
        if c is not None and c.get("sc_cos"):
            try:
                add(json.loads(c["sc_cos"]).get("surface"))
            except (TypeError, ValueError):
                pass
    return out[:MAX_NEIGHBOURS]


def run(op, context, new):
    """Continuity locators for the new surfaces; their summaries."""
    from .diagnose import continuity_locator
    find = level(op)
    sums = []
    for ob in new[:MAX_NEW]:
        nb = neighbours(context, ob)
        if not nb:
            continue
        s = continuity_locator(context, [ob] + nb, find, only=ob.name)
        if s:
            sums.append(s)
    return sums


def run_inter(op, context, new):
    """One continuity locator over the new pieces where they meet each other; its summary."""
    from .diagnose import continuity_locator
    if len(new) < 2:
        return None
    return continuity_locator(context, new[:MAX_NEIGHBOURS], level(op))


def wrap(cls):
    """A tool of TOOLS gets the Continuity Check option (unless it has its own); after a run with it on, the new
    surfaces get a continuity locator and the summary is reported."""
    idname = getattr(cls, "bl_idname", "")
    if (idname not in TOOLS and idname not in INTER) or not hasattr(cls, "execute"):
        return cls
    ann = dict(cls.__dict__.get("__annotations__", {}))
    if "continuity_check" in ann or "inter_continuity_check" in ann:
        return cls
    on = idname in DEFAULT_ON
    has_cc = idname in TOOLS
    has_inter = idname in INTER
    if has_inter:
        ann["inter_continuity_check"] = bpy.props.BoolProperty(
            name="Inter Continuity Check", default=False,
            description=f"After building, a continuity locator where the pieces this run built meet each other "
                        f"(Alias' pref {INTER[idname]}: off)")
    ann["continuity_check"] = bpy.props.BoolProperty(
        name="Continuity Check", default=on,
        description=(f"After building, a continuity locator along the new surfaces' edges where they meet the "
                     f"tool's input surfaces (G2 when the tool asks for curvature, else G1; Alias' pref "
                     f"{TOOLS[idname]}: {'on' if on else 'off'})") if has_cc else "",
        options=set() if has_cc else {'HIDDEN', 'SKIP_SAVE'})
    cls.__annotations__ = ann
    own_draw = cls.__dict__.get("draw")
    if own_draw is not None:
        def draw(self, context):
            own_draw(self, context)
            if has_cc:
                self.layout.prop(self, "continuity_check")
            if has_inter:
                self.layout.prop(self, "inter_continuity_check")
        draw.__doc__ = own_draw.__doc__
        cls.draw = draw
    orig = cls.execute

    def execute(self, context):
        cc = has_cc and self.continuity_check
        inter = has_inter and self.inter_continuity_check
        if not cc and not inter:
            return orig(self, context)
        before = set(bpy.data.objects.keys())
        r = orig(self, context)
        if 'FINISHED' in r:
            new = [o for o in bpy.data.objects if o.name not in before and "sc_surface" in o
                   and not o.get("sc_display")]
            if cc:
                sums = run(self, context, new)
                if sums or not on:
                    self.report({'INFO'}, "Continuity Check: " + ("; ".join(sums) if sums else
                                                                   "the new surfaces meet no input surface"))
            if inter:
                s_ = run_inter(self, context, new)
                self.report({'INFO'}, "Inter Continuity Check: " + (s_ or "the new pieces do not meet"))
        return r

    execute.__doc__ = orig.__doc__
    cls.execute = execute
    return cls
