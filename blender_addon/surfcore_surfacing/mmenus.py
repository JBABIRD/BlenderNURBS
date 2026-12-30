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
    from .mmalias import SHADES
    return {
        "Nothing": _cmd("Pick Nothing", "surfcore.pick_nothing"),
        "Template": _cmd("Pick Template", "surfcore.pick_mode", mode="TEMPLATE"),
        "CV": _cmd("Pick CV", "surfcore.pick_mode", mode="CV"),
        "Object": _cmd("Pick Object", "surfcore.pick_mode", mode="OBJECT"),
        "Hull": _cmd("Pick Hull", "surfcore.pick_mode", mode="HULL"),
        "SurfaceChain": _cmd("Pick Chain", "surfcore.pick_mode", mode="CHAIN"),
        "GrowSelection": _cmd("Grow Selection", "surfcore.grow_shrink", grow=True),
        "ShrinkSelection": _cmd("Shrink Selection", "surfcore.grow_shrink", grow=False),
        "Move": _cmd("Move", "surfcore.use_tool", tool="surfcore.move_tool"),
        "SetPivot": _cmd("Move Pivot", "surfcore.move_pivot"),
        "Scale": _cmd("Scale", "surfcore.use_tool", tool="surfcore.scale_tool"),
        "CenterPivot": _cmd("Center Pivot", "surfcore.center_pivot"),
        "Rotate": _cmd("Rotate", "surfcore.use_tool", tool="surfcore.rotate_tool"),
        "moveCV": _cmd("Transform CV", "surfcore.transform_cv"),
        "NonpScale": _cmd("Non-proportional Scale", "surfcore.use_tool", tool="surfcore.scale_np_tool"),
        "Transform": _cmd("Transform", "surfcore.use_tool", tool="builtin.transform"),
        "TglTemplate": _cmd("Toggle Template", "surfcore.toggle_template"),
        "VisibleSelector": _cmd("Visible", "surfcore.visibility", action="SHOW_ALL"),
        "TglShade": _cmd("Shade on/off", "surfcore.toggle_shade"),
        "QueryGeometry": _cmd("Query Edit", "surfcore.query_edit"),
        "TglModel": _later("Toggle Model"),
        "Invisible": _cmd("Invisible", "surfcore.visibility", action="HIDE"),
        "HideUnselected": _cmd("Hide Unselected", "surfcore.visibility", action="HIDE_UNSELECTED"),
        "ToggleVisibility": _cmd("Toggle Visibility", "surfcore.visibility", action="SWAP"),
        "LookAt": _cmd("Look At", "surfcore.look_at"),
        "SetNonProportional": _cmd("Set Non Proportional View", "surfcore.set_nonproportional"),
        "TglNonProportional": _cmd("Toggle Non Proportional View", "surfcore.toggle_nonproportional"),
        "DelConstrHistory": _cmd("Delete History", "surfcore.delete_construction_history"),
        "Group": _cmd("Group", "surfcore.group"),
        "Ungroup": _cmd("Ungroup", "surfcore.ungroup"),
        "ExpandInstances": _cmd("Expand Instances", "surfcore.expand_instances"),
        "CreateSelectionSet": _cmd("Create Selection Set", "surfcore.create_selection_set"),
        "DelNullNodes": _cmd("Delete Null Nodes", "surfcore.delete_null_nodes"),
        "CleanUp": _cmd("Clean Up", "surfcore.clean_up"),
        "InfoWindow": _cmd("Information Window", "surfcore.information_window"),
        "CurveCurvature": _cmd("Curve Curvature", "surfcore.curve_curvature"),
        "Trim": _cmd("Trim", "surfcore.trim"),
        "TrimConvert": _cmd("Trim Convert", "surfcore.trim_convert"),
        "Project": _cmd("Project", "surfcore.project"),
        "Untrim": _cmd("Untrim", "surfcore.untrim"),
        "Intersect": _cmd("Intersect", "surfcore.intersect"),
        "Extend": _cmd("Extend", "surfcore.alias_dispatch", name="Extend"),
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
        "DisplayControl": _cmd("Controls ON", "surfcore.controls", show=True),
        "Component": _cmd("Pick Component", "surfcore.pick_component"),
        # the Edit, Delete and Windows menus
        "DuplicateObjectTool": _cmd("Duplicate Object", "surfcore.duplicate_object"),
        "Mirror": _cmd("Duplicate Mirror", "surfcore.duplicate_mirror"),
        "DeleteMetadata": _cmd("Delete Construction Metadata", "surfcore.delete_construction_metadata"),
        "HistoryVisualizer": _cmd("History Visualizer", "surfcore.histviz_graph"),
        # the Layers menu
        "ObjectListerEditor/OL_AssignObjects": _cmd("Assign Objects", "surfcore.layer_assign"),
        "LayerPickObjects": _cmd("Pick Objects on Layer", "surfcore.layer_pick"),
        "LayerNew": _cmd("New Layer", "surfcore.layer_new", kind="LAYER"),
        "LayerNewFolder": _cmd("New Folder", "surfcore.layer_new", kind="FOLDER"),
        "ObjectListerEditor/OL_NewLayerFromObjects": _cmd("New Layer from Selected Objects", "surfcore.layer_new", kind="FROM_OBJECTS"),
        "ObjectListerEditor/OL_NewFolderFromLayers": _cmd("New Folder from Selected Layers", "surfcore.layer_new", kind="FROM_LAYERS"),
        "ObjectListerEditor/OL_Duplicate": _cmd("Duplicate Layer(s) and Contents", "surfcore.layer_duplicate"),
        "LayerMakeVisible": _cmd("Show Layer", "surfcore.layer_visibility", show=True),
        "LayerMakeInvisible": _cmd("Hide Layer", "surfcore.layer_visibility", show=False),
        "LayerMakeSymmetric": _cmd("Layer Symmetry On", "surfcore.layer_symmetry", on=True),
        "LayerMakeUnsymmetric": _cmd("Layer Symmetry Off", "surfcore.layer_symmetry", on=False),
        "LayerSetSymmPlane": _cmd("Set Symmetry Plane", "surfcore.layer_symmetry_plane"),
        "LayerCreateSymmGeometry": _cmd("Create Symmetric Geometry", "surfcore.layer_symmetry_create"),
        "LayerSetPickable": _cmd("Layer Pickable", "surfcore.layer_state", state="PICKABLE"),
        "LayerSetSnap": _cmd("Layer Reference", "surfcore.layer_state", state="REFERENCE"),
        "LayerSetInActive": _cmd("Layer Inactive", "surfcore.layer_state", state="INACTIVE"),
        "LayerRandomColor": _cmd("Random Layer Colors", "surfcore.layer_colors", action="RANDOM"),
        "LayerFolderRandomColor": _cmd("Random Folder Colors", "surfcore.layer_colors", action="RANDOM_FOLDERS"),
        "LayerClearLayerCustomColors": _cmd("Clear Layer Colors", "surfcore.layer_colors", action="CLEAR"),
        "LayerClearFolderCustomColors": _cmd("Clear Folder Colors", "surfcore.layer_colors", action="CLEAR_FOLDERS"),
        "LayerSelectByActiveDags": _cmd("Layers by Picked Objects", "surfcore.layer_select", what="PICKED"),
        "LayerSelectAll": _cmd("All Layers", "surfcore.layer_select", what="ALL"),
        "LayerRange": _cmd("Layer Range", "surfcore.layer_select", what="RANGE"),
        "LayerTglEmpty": _cmd("Toggle Unused Layers in Layer Bar", "surfcore.layer_bar_view"),
        "LayerDeleteDuplicate": _cmd("Merge Duplicate Layers", "surfcore.layer_cleanup", action="MERGE"),
        "LayerDeleteUnassigned": _cmd("Delete Unused Layers and Folders", "surfcore.layer_cleanup", action="UNUSED"),
        "LayerDelete": _cmd("Delete Layer", "surfcore.layer_cleanup", action="DELETE"),
        "LayerDeleteWithContents": _cmd("Delete Layer/Folder and Content", "surfcore.layer_cleanup", action="CONTENTS"),
        # what Blender does itself
        "Undo": _cmd("Undo", "ed.undo"),
        "Redo": _cmd("Redo", "ed.redo"),
        "ReInvokeFunction": _cmd("Reinvoke Last", "surfcore.repeat_tool"),
        "Copy": _cmd("Copy", "view3d.copybuffer"),
        "Paste": _cmd("Paste", "view3d.pastebuffer"),
        "DelActive": _cmd("Delete Active", "object.delete"),
        "NewFile": _cmd("New", "wm.read_homefile"),
        "RetrieveStage": _cmd("Open", "wm.open_mainfile"),
        "SaveAll": _cmd("Save", "wm.save_mainfile"),
        "SaveAllAs": _cmd("Save As", "wm.save_as_mainfile"),
        "XrayControls": _cmd("Xray", "view3d.toggle_xray"),
        "TogglePerspective": _cmd("Toggle Perspective", "view3d.view_persportho"),
        "WindowLayout/FrontView": _cmd("Front", "view3d.view_axis", type="FRONT"),
        "WindowLayout/BackView": _cmd("Back", "view3d.view_axis", type="BACK"),
        "WindowLayout/RightView": _cmd("Right", "view3d.view_axis", type="RIGHT"),
        "WindowLayout/LeftView": _cmd("Left", "view3d.view_axis", type="LEFT"),
        "WindowLayout/TopView": _cmd("Top", "view3d.view_axis", type="TOP"),
        "WindowLayout/BottomView": _cmd("Bottom", "view3d.view_axis", type="BOTTOM"),
        "WindowLayout/Grid": _cmd("Four Panes", "screen.region_quadview"),
        "FullScreen": _cmd("Full Screen", "wm.window_fullscreen_toggle"),
        "DiagnosticShade_ShadeOff": _cmd("Shading Off", "surfcore.diagnostic_shade", shade="OFF"),
        **{k: _cmd(name, "surfcore.diagnostic_shade", shade=prop) for k, (name, prop) in SHADES.items()},
    }


def alias_names():
    """Every Alias command name a marking menu can hold."""
    from .palette import ALIAS_IDS
    return set(alias_table()) | set(ALIAS_IDS)


COMPONENTS = {"mo_pick_curves": "curves", "mo_pick_constr_obj": "construction", "mo_pick_shells": "shells", "mo_pick_surfaces": "surfaces",
              "mo_pick_meshes": "meshes", "mo_pick_lights": "lights", "mo_pick_scans": "sections", "mo_pick_others": "others"}


def _with_options(instance_of, s):
    """The command with the option box values an Alias menu entry keeps (those whose meaning is known), or None."""
    on = lambda k: str(s.get(k, "0")) == "1"
    if instance_of == "Component" and any(k in s for k in (*COMPONENTS, "mo_pick_all")):
        want = {ours: on(k) or on("mo_pick_all") for k, ours in COMPONENTS.items()}
        kinds = [n for n, w in want.items() if w]
        if kinds == ["curves"]:
            return _cmd("Pick Curves", "surfcore.pick_mode", mode="CURVES")
        if kinds == ["surfaces"]:
            return _cmd("Pick Surface", "surfcore.pick_mode", mode="SURFACES")
        name = {"construction": "Pick Construction", "meshes": "Pick Mesh", "sections": "Pick Sections", "shells": "Pick Shell",
                "lights": "Pick Lights"}.get(kinds[0]) if len(kinds) == 1 else None
        return _cmd(name or "Pick Component", "surfcore.pick_component", **want)
    if instance_of == "DisplayControl" and "mo_disp_active_cv" in s:
        # (Alias' Subdiv set: Controls OFF differs from Controls ON by mo_disp_object only)
        show = on("mo_disp_active_cv") and str(s.get("mo_disp_object", "1")) != "0"
        return _cmd("Controls ON" if show else "Controls OFF", "surfcore.controls", show=show)
    if instance_of == "CurveOnSurf" and "mo_pick_cos_visual" in s:
        return _cmd("Curve on Surface", "surfcore.pick_cos", cos_visual=on("mo_pick_cos_visual"), cos_geometry=on("mo_pick_cos_geometry"))
    if instance_of == "Locator" and "mo_pick_disp_measure" in s:
        return _cmd("Locator", "surfcore.pick_locator", measurement=on("mo_pick_disp_measure"), deviation=on("mo_pick_disp_deviation"),
                    loc_others=on("mo_pick_others"))
    if instance_of == "Extend" and "mo_extend_merge" in s:
        return _cmd("Extend", "surfcore.alias_dispatch", name="Extend", options=json.dumps({"merge": on("mo_extend_merge")}))
    return None


def map_command(instance_of, symbols):
    """An Alias command (with the option values of its menu entry) as menu item; None: an empty place."""
    if instance_of.startswith("ShelfExtras_"):
        return None
    hit = _with_options(instance_of, symbols or {})
    if hit is not None:
        return hit
    m = alias_table()
    if instance_of not in m:            # every palette tool, by its Alias command name
        from .palette import alias_command
        hit = alias_command(instance_of)
        if hit is not None:
            label, op, props = hit
            return _cmd(label, op, **props)
    return m.get(instance_of) or _later(instance_of)


def alias_item(entry):
    """A stored Alias entry (mmalias.py) as menu item, with the name its user gave it."""
    if not entry:
        return None
    item = map_command(entry["alias"], entry.get("symbols"))
    if item is None:
        return None
    if entry.get("label"):
        item = dict(item, label=entry["label"] + ("" if item["op"] else " (later)"))
    return dict(item, entry=entry)


# Built-in layout (clockwise from the top, then list), used when no preference file is found.
BUILTIN = {
    "left": (["Nothing", "Template", "CV", ("Component", {"mo_pick_curves": 1}), "Object",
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


def load_layout(pref_file, set_name=""):
    """Returns {button: (radial[8], extras[])} with mapped commands, plus a note on the source. set_name "": the set of the
    workspace in use in Alias."""
    if pref_file and os.path.isfile(pref_file):
        from . import mmalias
        try:
            sets, active = mmalias.read_sets(pref_file)
            s = mmalias.pick_set(sets, active, set_name)
            other = f"; no set {set_name}" if set_name and set_name not in (s["name"], s["title"]) else ""
            return mmalias.items_of(s), f"from {os.path.basename(pref_file)} ({s['title']}{other})"
        except (OSError, ValueError) as e:                  # malformed or older profile: the built-in layout
            print(f"surfcore: marking menus of {os.path.basename(pref_file)!r} not read: {e}")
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
        pf, sn = (prefs.preferences.alias_pref_file, prefs.preferences.mm_set) if prefs else ("", "")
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
        idn = "surfcore.delete_picked" if item["op"] == "object.delete" else item["op"]        # (fast for many objects, delpicked.py)
        op = layout.operator(idn, text=item["label"])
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
