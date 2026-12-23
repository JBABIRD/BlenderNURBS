# SPDX-License-Identifier: GPL-3.0-or-later
"""Marking menus: Shift+Ctrl + left / middle / right mouse button opens a radial menu.

Layout source, in order of preference:
0. the user's personal marking menus (mmedit.py: edited in Settings, saved in Blender's config folder);
1. the user's own Alias preference file (the marking-menu set chosen in the
   add-on preferences), read at runtime from the user's own computer;
2. a built-in layout with the same arrangement.
Eight radial positions run clockwise from the top (N, NE, E, SE, S, SW, W, NW);
further items appear as a list under the bottom item, as in the original.
Each command maps to an operator of this add-on or of Blender; commands that do
not exist here yet are shown greyed out with "(later)".
"""
import json
import os

import bpy

# Blender's pie fills its slots in this order: W, E, S, N, NW, NE, SW, SE.
# Our lists are clockwise from the top: N, NE, E, SE, S, SW, W, NW.
CLOCKWISE_TO_PIE = [6, 2, 4, 0, 7, 1, 5, 3]


def _cmd(label, op, /, **props):
    return {"label": label, "op": op, "props": props}


def _later(label):
    return {"label": label + " (later)", "op": None, "props": {}}


# command id from the preference file -> our command
def alias_table():
    """Alias command name -> our command (those not taken from the palette by alias_command)."""
    return {
        "Nothing": _cmd("Pick Nothing", "surfcore.pick_nothing"),
        "Template": _cmd("Pick Template", "surfcore.pick_mode", mode="TEMPLATE"),
        "CV": _cmd("Pick CV", "surfcore.pick_mode", mode="CV"),
        "Object": _cmd("Pick Object", "surfcore.pick_mode", mode="OBJECT"),
        "Hull": _cmd("Pick Hull", "surfcore.pick_mode", mode="HULL"),
        "SurfaceChain": _cmd("Pick Chain", "surfcore.pick_mode", mode="CHAIN"),
        "GrowSelection": _cmd("Grow Selection", "surfcore.grow_shrink", grow=True),
        "ShrinkSelection": _cmd("Shrink Selection", "surfcore.grow_shrink", grow=False),
        "PickReference": _later("Pick Reference"),
        "Move": _cmd("Move", "surfcore.use_tool", tool="surfcore.move_tool"),
        "SetPivot": _cmd("Move Pivot", "surfcore.move_pivot"),
        "Scale": _cmd("Scale", "surfcore.use_tool", tool="surfcore.scale_tool"),
        "CenterPivot": _cmd("Center Pivot", "surfcore.center_pivot"),
        "Rotate": _cmd("Rotate", "surfcore.use_tool", tool="surfcore.rotate_tool"),
        "moveCV": _cmd("Transform CV", "surfcore.transform_cv"),
        "NonpScale": _cmd("Non-proportional Scale", "surfcore.use_tool", tool="surfcore.scale_np_tool"),
        "Transform": _cmd("Transform", "surfcore.use_tool", tool="surfcore.move_tool"),
        "TglTemplate": _cmd("Toggle Template", "surfcore.toggle_template"),
        "VisibleSelector": _cmd("Visible", "surfcore.visibility", action="SHOW_ALL"),
        "TglShade": _cmd("Shade on/off", "surfcore.toggle_shade"),
        "QueryGeometry": _cmd("Query Edit", "surfcore.query_edit"),
        "TglModel": _later("Toggle Model"),
        "Invisible": _cmd("Invisible", "surfcore.visibility", action="HIDE"),
        "HideUnselected": _cmd("Hide Unselected", "surfcore.visibility", action="HIDE_UNSELECTED"),
        "ToggleVisibility": _cmd("Toggle Visibility", "surfcore.visibility", action="SWAP"),
        "LookAt": _cmd("Look At", "surfcore.look_at"),
        "DelConstrHistory": _cmd("Delete History", "surfcore.unlink"),
        "Group": _cmd("Group", "surfcore.group"),
        "Ungroup": _cmd("Ungroup", "surfcore.ungroup"),
        "ExpandInstances": _cmd("Expand Instances", "surfcore.expand_instances"),
        "CreateSelectionSet": _cmd("Create Selection Set", "surfcore.create_selection_set"),
        "DelNullNodes": _cmd("Delete Null Nodes", "surfcore.delete_null_nodes"),
        "CleanUp": _cmd("Clean Up", "surfcore.clean_up"),
        "InfoWindow": _cmd("Information", "surfcore.query_edit"),
        "CurveCurvature": _cmd("Curve Curvature", "surfcore.curve_curvature"),
        "Trim": _cmd("Trim", "surfcore.trim"),
        "TrimConvert": _cmd("Trim Convert", "surfcore.trim_convert"),
        "Project": _cmd("Project", "surfcore.project"),
        "Untrim": _cmd("Untrim", "surfcore.untrim"),
        "Intersect": _cmd("Intersect", "surfcore.intersect"),
        "Extend": _cmd("Extend", "surfcore.surface_extend"),
        "DuplicateCurve": _cmd("Duplicate Curve", "surfcore.curve_duplicate"),
        "DE_CurveCV": _cmd("New CV Curve", "surfcore.use_tool", tool="surfcore.cv_curve_tool"),
        "DE_CurveEditPoint": _cmd("New Edit Point Curve", "surfcore.use_tool", tool="surfcore.ep_curve_tool"),
        "DE_Line": _cmd("Line", "surfcore.use_tool", tool="surfcore.line_tool"),
        "DE_LinePoly": _cmd("Polyline", "surfcore.use_tool", tool="surfcore.polyline_tool"),
        "DE_Arc": _cmd("Arc (3 Point)", "surfcore.use_tool", tool="surfcore.arc3_tool"),
        "DE_Rectangle": _cmd("Rectangle", "surfcore.use_tool", tool="surfcore.rect_tool"),
        "DE_Circle": _cmd("Circle (Keypoint)", "surfcore.use_tool", tool="surfcore.kcircle_tool"),
        "Circle": _cmd("Circle", "surfcore.use_tool", tool="surfcore.circle_tool"),
        "Revolve": _cmd("Revolve", "surfcore.revolve"),
        "SkinTool": _cmd("Skin", "surfcore.skin"),
        "Skin": _cmd("Skin", "surfcore.skin"),
        "Extrude": _cmd("Extrude", "surfcore.extrude"),
        "Square": _cmd("Square", "surfcore.square"),
        "Ellipse": _cmd("Ellipse", "surfcore.use_tool", tool="surfcore.ellipse_tool"),
        "DE_ArcTwoPoint": _cmd("Arc (2 Point)", "surfcore.use_tool", tool="surfcore.arc2_tool"),
        "DE_ArcTangent": _cmd("Arc Tangent to Curve", "surfcore.use_tool", tool="surfcore.arctan_tool"),
        "DE_LineTangentTo": _cmd("Line Tangent to Curve", "surfcore.use_tool", tool="surfcore.ltan_tool"),
        "DE_LinePerpendicular": _cmd("Line Perpendicular", "surfcore.use_tool", tool="surfcore.lperp_tool"),
        "DE_LineParallel": _cmd("Parallel Line", "surfcore.use_tool", tool="surfcore.lpar_tool"),
        "MinMaxDeviation": _cmd("Deviation", "surfcore.dev_curve_curve"),   # Alias: Curve to Curve
        "LocatorDeleteAll": _cmd("Delete Locators", "surfcore.delete_locators"),
        "AzimInc": _later("Azimuth/Elevation"),
        "TglOne2One": _later("Toggle 1:1"),
    }


def alias_names():
    """Every Alias command name a marking menu can hold."""
    from .palette import ALIAS_IDS
    return set(alias_table()) | set(ALIAS_IDS)


def map_command(instance_of, symbols):
    s = symbols or {}
    on = lambda k: str(s.get(k, "0")) == "1"
    m = alias_table()
    if instance_of == "Component":
        if on("mo_pick_curves"):
            return _cmd("Pick Curves", "surfcore.pick_mode", mode="CURVES")
        if any(on(k) for k in s if "surf" in k):
            return _cmd("Pick Surface", "surfcore.pick_mode", mode="SURFACES")
        if on("mo_pick_constr_obj"):
            return _later("Pick Construction")
        return _cmd("Pick Surface", "surfcore.pick_mode", mode="SURFACES")
    if instance_of == "DisplayControl":
        show = on("mo_disp_active_cv")
        return _cmd("Controls ON" if show else "Controls OFF", "surfcore.controls", show=show)
    if instance_of.startswith("ShelfExtras_BLANK"):
        return None
    if instance_of not in m:            # every palette tool, by its Alias command name
        from .palette import alias_command
        hit = alias_command(instance_of)
        if hit is not None:
            label, op, props = hit
            return _cmd(label, op, **props)
    return m.get(instance_of, _later(instance_of))


# Built-in layout (clockwise from the top, then list), used when no preference file is found.
BUILTIN = {
    "left": (["Nothing", "Template", "CV", ("Component", {"mo_pick_curves": "1"}), "Object",
              ("Component", {"mo_pick_surfaces": "1"}), "Hull", "CurveOnSurf"], ["EditPoint", "BlendPoint", "Locator"]),
    "middle": (["Move", "SetPivot", "Scale", "CenterPivot", "Rotate", "moveCV", "NonpScale", "Transform"], []),
    "right": (["TglTemplate", "VisibleSelector", "TglShade", ("DisplayControl", {"mo_disp_active_cv": "1"}), "QueryGeometry",
               ("DisplayControl", {"mo_disp_active_cv": "0"}), "TglModel", "Invisible"], ["HideUnselected", "ToggleVisibility"]),
}
TITLES = {"left": "Pick", "middle": "Transform", "right": "Display"}


def default_pref_file():
    home = os.environ.get("APPDATA")                   # (Windows; elsewhere the file is chosen in the preferences)
    base = os.path.join(home, "Autodesk", "Alias") if home else ""
    if not os.path.isdir(base):
        return ""
    for ver in sorted(os.listdir(base), reverse=True):
        for edition in ("", "LearningEdition"):
            p = os.path.join(base, ver, edition, "Preference_Sets", "User Profile.json")
            if os.path.isfile(p):
                return p
    return ""


def _find(n, name):
    if isinstance(n, dict):
        if n.get("__name__") == name and n.get("__children__"):
            return n
        for c in n.get("__children__", []) or []:
            x = _find(c, name)
            if x:
                return x
    return None


def load_layout(pref_file, set_name):
    """Returns {button: (radial[8], extras[])} with mapped commands, plus a note on the source."""
    menus = None
    if pref_file and os.path.isfile(pref_file):
        try:
            data = json.load(open(pref_file, encoding="utf-8"))
            node = _find(data, set_name)
            if node:
                found = [c for c in node.get("__children__", []) if isinstance(c, dict) and c.get("__type__") == "layout.menu"]
                if len(found) >= 3:
                    menus = {}
                    for key, m in zip(("left", "middle", "right"), found[:3]):
                        items = []
                        for it in m.get("__children__", []):
                            if not isinstance(it, dict):
                                continue
                            syms = {}
                            for sub in it.get("__children__", []) or []:
                                if isinstance(sub, dict) and sub.get("__name__") == "symbols":
                                    syms = {k: v for k, v in sub.items() if not k.startswith("__")}
                            items.append(map_command(it.get("instanceOf", ""), syms))
                        menus[key] = (items[:8], [x for x in items[8:] if x])
        except Exception:  # malformed profile: fall back to the built-in layout
            menus = None
    if menus:
        return menus, f"from {os.path.basename(pref_file)} ({set_name})"
    out = {}
    for key, (radial, extra) in BUILTIN.items():
        conv = lambda e: map_command(e, {}) if isinstance(e, str) else map_command(e[0], e[1])
        out[key] = ([conv(e) for e in radial], [conv(e) for e in extra])
    return out, "built-in layout"


_layout = {"menus": None, "source": ""}


def current_layout():
    if _layout["menus"] is None:
        from .mmedit import load_personal
        personal = load_personal()              # the user's own marking menus (mmedit.py) come first
        if personal is not None:
            _layout["menus"], _layout["source"] = personal, "personal"
            return _layout["menus"]
        prefs = bpy.context.preferences.addons.get(__package__)
        pf, sn = (prefs.preferences.alias_pref_file, prefs.preferences.mm_set) if prefs else (default_pref_file(), "Default_MMenus")
        _layout["menus"], _layout["source"] = load_layout(pf or default_pref_file(), sn)
    return _layout["menus"]


def _draw_item(layout, item):
    if not item:
        layout.separator()
        return
    if item["op"] is None:
        row = layout.row()
        row.enabled = False
        row.operator("surfcore.mm_noop", text=item["label"])
        return
    try:
        op = layout.operator(item["op"], text=item["label"])
        for k, v in item["props"].items():
            setattr(op, k, v)
    except (TypeError, AttributeError, KeyError):   # an operator or option that no longer exists
        row = layout.row()
        row.enabled = False
        row.operator("surfcore.mm_noop", text=item["label"] + " (missing)")


def _make_pie(key):
    class Pie(bpy.types.Menu):
        bl_idname = f"SURFCORE_MT_mm_{key}"
        bl_label = TITLES[key]

        def draw(self, context):
            radial, extra = current_layout()[key]
            radial = (radial + [None] * 8)[:8]
            pie = self.layout.menu_pie()
            for slot in range(8):
                clockwise = CLOCKWISE_TO_PIE[slot]
                item = radial[clockwise]
                if clockwise == 4 and extra:          # south: item plus the list below it
                    col = pie.column(align=True)
                    _draw_item(col, item)
                    col.separator()
                    for e in extra:
                        _draw_item(col, e)
                else:
                    _draw_item(pie, item)
    Pie.__name__ = f"SURFCORE_MT_mm_{key}"
    return Pie


class SURFCORE_OT_mm_noop(bpy.types.Operator):
    """Not available in this add-on yet"""
    bl_idname = "surfcore.mm_noop"
    bl_label = "Not available yet"

    def execute(self, context):
        return {'CANCELLED'}


class SURFCORE_OT_mm_reload(bpy.types.Operator):
    """Re-read the marking menus from the preference file"""
    bl_idname = "surfcore.mm_reload"
    bl_label = "Reload Marking Menus"

    def execute(self, context):
        _layout["menus"] = None
        current_layout()
        self.report({'INFO'}, "Marking menus " + _layout["source"])
        return {'FINISHED'}


PIES = [_make_pie(k) for k in ("left", "middle", "right")]
_keymaps = []


def register():
    bpy.utils.register_class(SURFCORE_OT_mm_noop)
    bpy.utils.register_class(SURFCORE_OT_mm_reload)
    for p in PIES:
        bpy.utils.register_class(p)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name="3D View", space_type='VIEW_3D')
        for button, key in (('LEFTMOUSE', "left"), ('MIDDLEMOUSE', "middle"), ('RIGHTMOUSE', "right")):
            kmi = km.keymap_items.new("wm.call_menu_pie", button, 'PRESS', shift=True, ctrl=True)
            kmi.properties.name = f"SURFCORE_MT_mm_{key}"
            _keymaps.append((km, kmi))
        # camera: Shift+Alt + left tumble, middle track, right dolly (navigate.py: Alias' Mouse Button Mapping,
        # Azimuth/Twist or Tumble/Zoom, in the add-on preferences / palette Settings)
        for button, op in (('LEFTMOUSE', "surfcore.view_tumble"), ('MIDDLEMOUSE', "surfcore.view_track"),
                           ('RIGHTMOUSE', "surfcore.view_dolly")):
            kmi = km.keymap_items.new(op, button, 'PRESS', shift=True, alt=True)
            _keymaps.append((km, kmi))
        # the Point of Interest is shown while both keys are held, in whichever order they go down
        for key, held in (('LEFT_ALT', "shift"), ('LEFT_SHIFT', "alt")):
            _keymaps.append((km, km.keymap_items.new("surfcore.view_poi", key, 'PRESS', **{held: True})))
        # Blender's View Selected frames a surface without its CVs much too far away: Look At in its place
        _keymaps.append((km, km.keymap_items.new("surfcore.look_at", 'NUMPAD_PERIOD', 'PRESS')))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (RuntimeError, ReferenceError):
            pass
    _keymaps.clear()
    for p in reversed(PIES):
        bpy.utils.unregister_class(p)
    bpy.utils.unregister_class(SURFCORE_OT_mm_reload)
    bpy.utils.unregister_class(SURFCORE_OT_mm_noop)
    _layout["menus"] = None
