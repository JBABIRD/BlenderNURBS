# SPDX-License-Identifier: GPL-3.0-or-later
"""Floating tool option windows, as in Alias.

The options of the last Surfcore tool are shown in a small window of their own that floats over
Blender's main window (a child window: it stays in front of it and can be moved anywhere, also to
another screen). Changing an option re-runs the tool, exactly like Blender's "Adjust Last Operation"
panel (undo, then the tool again with the new options); that panel is hidden in the 3D views while
the floating window shows a Surfcore tool. While Trim Surface runs, the window shows its Trim
Control. While a tool waits for its picks, the window shows the options it will run with; it opens
with the tool when Alias has a control window for it (alias_check/TOOL_WINDOWS_2027.md). While a
Surfcore tool with settings of its own (Transform CV, the curve tools ...) is active, the window
shows these settings; Transform CV opens it, as Alias' control window.

The window is a Text Editor area in a child window (screen.area_dupli) with only its sidebar shown;
the panel below draws there. Closing the window hides it until the next tool, and for the
tool it was closed on until that tool's option box is opened; the palette's
Settings tab (Floating Tool Options) switches it off. On Windows the window is titled, sized and
placed with the Win32 API; the last place is remembered.
"""
import sys
import traceback

import bpy

TITLE = "Tool Options"
TICK = 0.1

# interaction operators that never show (picking, view and mode switches)
SKIP = {"SURFCORE_OT_pick_click", "SURFCORE_OT_mouse", "SURFCORE_OT_pick_mode", "SURFCORE_OT_pick_nothing",
        "SURFCORE_OT_controls", "SURFCORE_OT_visibility", "SURFCORE_OT_toggle_template", "SURFCORE_OT_toggle_shade",
        "SURFCORE_OT_use_tool", "SURFCORE_OT_palette_tool", "SURFCORE_OT_alias_dispatch", "SURFCORE_OT_pick_visible",
        "SURFCORE_OT_grow_shrink", "SURFCORE_OT_float_options", "SURFCORE_OT_pick_component",
        "SURFCORE_OT_pick_locator", "SURFCORE_OT_pick_all",
        "SURFCORE_OT_blend_edit_key", "SURFCORE_OT_blend_edit_click", "SURFCORE_OT_blend_edit_type",
        "SURFCORE_OT_transform_cv", "SURFCORE_OT_transform_cv_drag", "SURFCORE_OT_transform_cv_step",
        "SURFCORE_OT_transform_cv_type", "SURFCORE_OT_type_transform", "SURFCORE_OT_pick_by_name",
        "SURFCORE_OT_place_point", "SURFCORE_OT_type_point", "SURFCORE_OT_curve_key", "SURFCORE_OT_cos_point",
        "SURFCORE_OT_cos_key", "SURFCORE_OT_edit_point_drag", "SURFCORE_OT_edit_point_type", "SURFCORE_OT_handle_click",
        "SURFCORE_OT_handle_key", "SURFCORE_OT_handle_type", "SURFCORE_OT_drag_keypoint", "SURFCORE_OT_keypoint_type",
        "SURFCORE_OT_locator_click", "SURFCORE_OT_locator_drag", "SURFCORE_OT_construct_click", "SURFCORE_OT_construct_type",
        "SURFCORE_OT_layer_select", "SURFCORE_OT_history_edit", "SURFCORE_OT_history_inputs",
        "SURFCORE_OT_iso_vector", "SURFCORE_OT_isoang_vector", "SURFCORE_OT_draft_vector"}
NO_SETTINGS = {"surfcore.pick_tool", "surfcore.move_tool", "surfcore.rotate_tool", "surfcore.scale_np_tool", "surfcore.scale_tool"}
#                                                       their settings stay in the header: the window keeps the last tool's options
CONTROL_WINDOWS = {"surfcore.transform_cv_tool"}      # tools whose settings open the window
# tools (surfcore.*) with a control window in Alias (Menus.json: optionFunc): it opens when the tool starts; the others only have an option box
CONTROL_TOOLS = set("""accelerated_surface align angular_deviation array_tool ball_corner bend_rig blend_surface bridge_fillet check_model
                    combine_surfaces conform_rig contact_analysis contour corner_blend curvature_curves curve_curvature curve_duplicate
                    curve_fillet curve_fit curve_offset curve_project_tangent curve_rebuild curve_smooth curve_trim dev_curve_curve
                    deviation_map draft dynamic_section feature_modifier fill_surface fillet_flange fit_scan gap_check highlights horizon lattice_rig
                    mesh_collar mesh_edge_reconstruct mesh_hole_fill mesh_offset mesh_patch mesh_positioning mesh_reduce mesh_repair
                    mesh_smooth mesh_stitch mesh_subset mesh_theoretical multi_blend nurbs_to_subdiv object_offset object_to_plane panel_gap
                    path_array planarize_hull profile profile_blend project prop_mod rail refit_surfaces revolve round shell_stitch skin
                    smooth_hull soft_mod square stitch_seam subdiv_align_curve subdiv_align_surface surface_array surface_fillet
                    surface_checker surface_from_mesh surface_offset surface_rebuild symmetric_fillet_line symmetric_modeling text to_bezier transform_cv
                    transformer_rig trim trim_convert tube tube_flange twist_rig unify_normals unify_object variable_offset visual_clip""".split())
HIDE_PROPS = {"rna_type", "sc_options_only", "sc_inputs", "sc_input_edges", "sc_reopen", "sc_repick", "sc_again", "sc_next"}

_st = {"win": None,          # as_pointer() of the floating window
       "shown": None,        # key of the tool shown
       "closed": None,       # key of the tool whose window the user closed
       "off": set(),         # tools (operator class names) the window was closed on: it does not open with them
       "snap": None,         # (key, values) of the options as last run
       "hud": {},            # space pointer -> show_region_hud before we hid it
       "hwnd": None,
       "rect": None,
       "placed": False,
       "redo": False}


def prefs():
    try:
        return bpy.context.preferences.addons[__package__].preferences
    except (KeyError, AttributeError):
        return None


def enabled():
    p = prefs()
    return p is None or p.float_options


# ---------------------------------------------------------------------------- the operation shown

def _visible(op):
    return [p.identifier for p in op.properties.bl_rna.properties
            if p.identifier not in HIDE_PROPS and not p.is_hidden and p.type != 'POINTER']


def _redoable(op):
    o = op.bl_options
    return 'REGISTER' in o and 'UNDO' in o


def current(wm):
    """(tool operator or None, live): the last Surfcore tool with options, and whether it is still
    the last operation that can be redone (Blender's rule for "Adjust Last Operation")."""
    ops = list(wm.operators)
    last = next((o for o in reversed(ops) if _redoable(o)), None)
    for o in reversed(ops):
        if o.bl_idname.startswith("SURFCORE_OT_") and o.bl_idname not in SKIP and _redoable(o) and _visible(o):
            return o, o == last
    return None, False


class _Waiting:
    """Stands in for a tool that waits for its picks: the options it will run with (`last`: Blender's stored options of the tool, where the
    window writes them; prompts._take_options gives them to the tool)."""

    def __init__(self, idname, last):
        self.idname, self.bl_idname, self.properties = idname, _idname(idname), last
        self.cls = bpy.types.Operator.bl_rna_get_subclass_py(self.bl_idname)
        self.bl_label = self.cls.bl_label

    def __getattr__(self, name):
        v = getattr(object.__getattribute__(self, "cls"), name)
        return v.__get__(self) if hasattr(v, "__get__") and callable(v) else v


def waiting_tool(wm, live):
    """The tool that waits for its picks (_Waiting) when its options are the ones to show; None: the last operation's (`live`: a tool that goes
    on after a result shows that result's options, which can still be changed)."""
    from .prompts import waiting
    idn = waiting["tool"]
    if idn is None or not waiting.get("lent") or (waiting.get("again") and live):
        return None
    last = wm.operator_properties_last(idn)
    return _Waiting(idn, last) if last is not None else None


def reopen(idname):
    """The option box of a tool was opened (Alias: its control window opens with the tool again)."""
    _st["off"].discard(_idname(idname))


def _key(op):
    return None if op is None else (op.bl_idname, op.as_pointer())


def _values(op):
    out = []
    for name in _visible(op):
        v = getattr(op.properties, name)
        if not isinstance(v, (str, int, float, bool)) and hasattr(v, "__len__"):
            v = tuple(v) if not isinstance(v, set) else tuple(sorted(v))
        out.append((name, v))
    return tuple(out)


def _trim_active():
    """A modal tool with its own control window runs (Trim Surface, Dynamic Section, Dynamic Measurement): shown, never redone."""
    from . import dynmeasure, dynsection, softmod, trimtool
    return (trimtool.ACTIVE.get("op") is not None or softmod.ACTIVE["op"] is not None or dynsection.STATE.get("op") is not None
            or dynmeasure._state["handle"] is not None)


_tool_classes = {}


def _tool_class(idname):
    """The WorkSpaceTool class of a Surfcore tool with settings, or None."""
    if not _tool_classes:
        for name, mod in list(sys.modules.items()):
            if mod is not None and name.startswith(__package__ + "."):
                for c in list(vars(mod).values()):
                    if isinstance(c, type) and issubclass(c, bpy.types.WorkSpaceTool) and "draw_settings" in vars(c):
                        _tool_classes[c.bl_idname] = c
    return _tool_classes.get(idname)


def tool_settings(context, live):
    """The class of the active Surfcore tool whose settings the window shows; None: the last operation's options
    (`live`: they can still be changed, so they go first)."""
    win = main_window(context.window_manager)
    if live or win is None:
        return None
    tool = win.workspace.tools.from_space_view3d_mode(context.mode, create=False)
    if tool is None or not tool.idname.startswith("surfcore.") or tool.idname in NO_SETTINGS:
        return None
    return _tool_class(tool.idname)


# ---------------------------------------------------------------------------- drawing

class _Count:
    """Height of what is drawn into the window, in pixels at UI scale 1 (to fit the window to it)."""

    def __init__(self):
        self.rows = 0.0


# measured in Blender 5.2: an item in a column takes 21.4 px (UI scale 1), in a box 27.3 px; a box adds
# 9.4 px of border
ROW_COLUMN = 21.4
ROW_BOX = 27.3
BOX_BORDER = 9.4
ROW_ITEMS = {"prop", "label", "operator", "menu", "prop_enum", "prop_menu_enum", "operator_menu_enum",
             "template_ID", "prop_search"}


def needed_width(p, text, k):
    """The width in which name and value of property `p` can be read in one field (pixels at UI scale 1, as Blender 5.2 draws them)."""
    from .palette import text_width
    label = text_width(text)
    if p.type == 'BOOLEAN':
        return label + 30.0
    if p.type in ('FLOAT', 'INT'):
        return label + text_width("-0.0000 mm" if p.type == 'FLOAT' else "0000") + 24.0
    if p.type == 'ENUM':                       # the name gets a third
        return max((label + 8.0) * 3.0, 1.5 * (30.0 + max((text_width(i.name) for i in p.enum_items), default=40.0)))
    return (label + 8.0) * 3.0


def wrapped(text, room):
    """The text in lines no wider than `room` where its words allow it."""
    from .palette import text_width
    lines = [""]
    for word in text.split():
        one = f"{lines[-1]} {word}".strip()
        if lines[-1] and text_width(one) > room:
            lines.append(word)
        else:
            lines[-1] = one
    return lines


def _room():
    """The width of the options in the window (Blender gives a Text Editor's sidebar 160 px at UI scale 1, however wide the window is)."""
    region = bpy.context.region
    if region is None or region.width < 2:
        return None
    return region.width / bpy.context.preferences.system.ui_scale - 37.0


class _Layout:
    """A UILayout whose prop(op_proxy, ...) calls go to the operator stored properties; it also
    adds up the height drawn (vertical layouts: one row per item; a row(), split() ... is one row).
    A name that does not fit beside its value gets a line of its own above it; a switch's name goes on below."""

    def __init__(self, lay, props, cnt=None, vertical=True, row=ROW_COLUMN):
        object.__setattr__(self, "_lay", lay)
        object.__setattr__(self, "_props", props)
        object.__setattr__(self, "_cnt", cnt if cnt is not None else _Count())
        object.__setattr__(self, "_vertical", vertical)
        object.__setattr__(self, "_row", row)

    def _rows_of(self, name, a, k):
        if name == "prop" and k.get("expand") and len(a) >= 2:
            try:
                p = a[0].bl_rna.properties[a[1]]
                if p.type == 'ENUM' and not p.is_enum_flag:
                    return len(p.enum_items)
            except (AttributeError, KeyError, TypeError):
                pass
        return 1

    def _two_lines(self, data, name, k):
        """Draws a property whose name does not fit; True when it was drawn here."""
        room = _room()
        if room is None or not self._vertical or any(k.get(q) for q in ("icon_only", "expand", "toggle", "index", "emboss")):
            return False
        room -= 12.0 if self._row == ROW_BOX else 0.0
        p = data.bl_rna.properties.get(name) if hasattr(data, "bl_rna") else None
        if p is None or p.type in ('POINTER', 'COLLECTION') or getattr(p, "is_enum_flag", False):
            return False
        text = k.get("text")
        text = p.name if text is None else text
        if getattr(p, "is_array", False):
            if p.type != 'FLOAT' or p.subtype in ('COLOR', 'COLOR_GAMMA') or p.array_length > 4:
                return False
            if text:
                self._lay.label(text=text)
            col = self._lay.column(align=True)           # the components below each other
            for i in range(p.array_length):
                col.prop(data, name, **{**k, "text": "XYZW"[i], "index": i})
            self._cnt.rows += (bool(text) + p.array_length) * self._row
            return True
        if not text or needed_width(p, text, k) <= room:
            return False
        if p.type == 'BOOLEAN':
            first, *rest = wrapped(text, room - 30.0)
            self._lay.prop(data, name, **{**k, "text": first})
            for line in rest:
                self._lay.label(text=line, icon='BLANK1')
            self._cnt.rows += (1 + len(rest)) * self._row
            return True
        self._lay.label(text=text)
        self._lay.prop(data, name, **{**k, "text": ""})
        self._cnt.rows += 2 * self._row
        return True

    def __getattr__(self, name):
        attr = getattr(self._lay, name)
        if not callable(attr):
            return attr

        def call(*a, **k):
            a = tuple(self._props if isinstance(x, _Op) else x for x in a)
            if name in ("row", "grid_flow") and self._vertical and _room() is not None:
                return _Row(self, {"align": bool(k.get("align"))} if name == "grid_flow" else k)
            if name == "prop" and len(a) == 2 and self._two_lines(a[0], a[1], k):
                return None
            if name == "label" and self._vertical and k.get("text") and _room() is not None:
                icon = k.get("icon", 'NONE') != 'NONE' or k.get("icon_value")
                lines = wrapped(k["text"], _room() - (12.0 if self._row == ROW_BOX else 0.0) - (26.0 if icon else 8.0))
                for i, line in enumerate(lines):
                    attr(**({**k, "text": line} if i == 0 else {"text": line, "icon": 'BLANK1' if icon else 'NONE'}))
                self._cnt.rows += len(lines) * self._row
                return None
            r = attr(*a, **k)
            cnt = self._cnt
            if isinstance(r, bpy.types.UILayout):
                if name == "box":
                    if self._vertical:
                        cnt.rows += BOX_BORDER
                    return _Layout(r, self._props, cnt, self._vertical, ROW_BOX)
                if name in ("column", "column_flow"):
                    return _Layout(r, self._props, cnt, self._vertical, ROW_COLUMN)
                if self._vertical:
                    cnt.rows += self._row
                return _Layout(r, self._props, cnt, False, self._row)
            if self._vertical:
                if name in ROW_ITEMS:
                    cnt.rows += self._rows_of(name, a, k) * self._row
                elif name == "separator":
                    cnt.rows += 6.0
            return r
        return call

    def __setattr__(self, name, value):
        if name != "use_property_split":       # (too narrow for a column of names)
            setattr(self._lay, name, value)


def _item_width(name, a, k):
    """The width an item of a row needs, or None (not known: it stays in the row)."""
    from .palette import text_width
    icon = 18.0 if k.get("icon", 'NONE') != 'NONE' or k.get("icon_value") else 0.0
    if name == "label":
        return text_width(k.get("text") or "") + 8.0 + icon
    if name == "operator":
        text = k.get("text")
        if text is None:
            mod, _dot, fn = a[0].partition(".")
            text = getattr(getattr(bpy.ops, mod), fn).get_rna_type().name
        return (text_width(text) + 16.0 if text else 4.0) + icon
    if name != "prop" or len(a) != 2 or not hasattr(a[0], "bl_rna"):
        return None
    p = a[0].bl_rna.properties.get(a[1])
    if p is None or p.type in ('POINTER', 'COLLECTION'):
        return None
    if k.get("icon_only"):
        return 22.0
    if p.type == 'ENUM' and k.get("expand"):
        return sum(text_width(i.name) + 14.0 for i in p.enum_items)
    text = p.name if k.get("text") is None else k["text"]
    if not text:
        return 60.0 if p.type != 'BOOLEAN' else 22.0
    return needed_width(p, text, k) if not getattr(p, "is_array", False) else 1000.0


class _Row(_Layout):
    """A row() of a tool's options: what does not fit beside the former items goes on in the next line."""

    def __init__(self, up, k):
        super().__init__(up._lay.column(align=bool(k.get("align"))), up._props, up._cnt, False, up._row)
        for key, v in (("_k", k), ("_box", up._row == ROW_BOX), ("_now", None), ("_wide", 0.0)):
            object.__setattr__(self, key, v)
        self._cnt.rows += up._row

    def _line(self, new=False):
        if self._now is None or new:
            if self._now is not None:
                self._cnt.rows += ROW_COLUMN
            object.__setattr__(self, "_now", self._lay.row(**self._k))
            object.__setattr__(self, "_wide", 0.0)
        return self._now

    def __getattr__(self, name):
        if not callable(getattr(self._lay, name)):
            return getattr(self._lay, name)

        def call(*a, **k):
            a = tuple(self._props if isinstance(x, _Op) else x for x in a)
            try:
                w = _item_width(name, a, k)
            except (AttributeError, KeyError, TypeError):
                w = None
            room = _room() - (12.0 if self._box else 0.0)
            line = self._line(w is not None and self._wide > 0.0 and self._wide + w > room)
            if w is not None and w > room and self._wide == 0.0 and name == "prop":      # too wide even alone
                if k.get("expand"):
                    n = len(a[0].bl_rna.properties[a[1]].enum_items)
                    self._lay.column(align=True).prop(*a, **k)
                    self._cnt.rows += (n - 1) * ROW_COLUMN
                else:
                    own = _Layout(self._lay, self._props, self._cnt, True, ROW_COLUMN)
                    before = self._cnt.rows
                    own.prop(*a, **k)
                    self._cnt.rows = max(before, self._cnt.rows - ROW_COLUMN)
                object.__setattr__(self, "_wide", room)
                return None
            object.__setattr__(self, "_wide", self._wide + (w or 0.0))
            r = getattr(line, name)(*a, **k)
            if isinstance(r, bpy.types.UILayout):
                return _Layout(r, self._props, self._cnt, False, ROW_BOX if name == "box" else self._row)
            return r
        return call

    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if self._now is not None and name not in ("enabled", "active", "use_property_split", "scale_x", "scale_y"):
            setattr(self._now, name, value)


class _Op:
    """Stands in for the operator instance in its own draw(): self.layout, self.<option>."""

    def __init__(self, op, lay):
        object.__setattr__(self, "_op", op)
        object.__setattr__(self, "layout", lay if isinstance(lay, _Layout) else _Layout(lay, op.properties))

    def __getattr__(self, name):
        try:
            return getattr(self._op.properties, name)
        except AttributeError:
            return getattr(self._op, name)


def _idname(op):
    mod, fn = op.split(".")
    return f"{mod.upper()}_OT_{fn}"


def _label_of(idname):
    """The palette name of a tool (for its icon)."""
    from . import palette
    for table in palette.ALL_TABLES:
        for e in table:
            if len(e) == 2 and isinstance(e[1], dict):
                ops = [v[0] for v in e[1].values()]
            elif len(e) == 3 and isinstance(e[1], str) and e[1] not in ("MENU", palette.TOOL):
                ops = [e[1]]
            else:
                continue
            if any(_idname(o) == idname for o in ops):
                return e[0]
    return None


_plain = set()           # waiting tools whose own draw() needs a run: their options one below the other


def draw_options(layout, context):
    """The window's contents; the tool's name is the window's title. Remembers the rows drawn."""
    cnt = _Count()
    try:
        _draw_options(layout, context, cnt)
    finally:
        _st["rows"] = cnt.rows


def _draw_options(layout, context, cnt):
    from . import trimtool
    if trimtool.ACTIVE.get("op") is not None:
        _st["title"] = "Trim Control"
        trimtool.draw_control(_Layout(layout, None, cnt), context)
        return
    from . import softmod
    if softmod.ACTIVE["op"] is not None:
        _st["title"] = "Soft Proportional Modification"
        softmod.draw_control(_Layout(layout, None, cnt), context)
        return
    from . import dynsection
    if dynsection.STATE.get("op") is not None:
        _st["title"] = "Dynamic Section Control"
        dynsection.draw_control(_Layout(layout, None, cnt), context)
        return
    from . import dynmeasure
    if dynmeasure._state["handle"] is not None:
        _st["title"] = "Dynamic Measurement"
        dynmeasure.draw_control(_Layout(layout, None, cnt), context)
        return
    from . import meshselect
    if isinstance(meshselect.STEP["op"], meshselect._RegionStep) or hasattr(meshselect.STEP["op"], "draw_options"):
        _st["title"] = meshselect.STEP["op"].TITLE + " Control"
        meshselect.draw_control(_Layout(layout, None, cnt), context)
        return
    op, live = current(context.window_manager)
    wait = waiting_tool(context.window_manager, live)
    if wait is not None:
        _st["title"] = wait.bl_label
        col = layout.column()
        if callable(getattr(wait.cls, "draw", None)) and wait.bl_idname not in _plain:
            try:
                wait.cls.draw(_Op(wait, _Layout(col, wait.properties, cnt)), context)
                return
            except Exception:                   # (an option box drawn from what only a tool that has run knows)
                _plain.add(wait.bl_idname)
                col = layout.column()
        col.use_property_split = False
        col.use_property_decorate = False
        lay = _Layout(col, wait.properties, cnt)
        for name in _visible(wait):
            lay.prop(wait.properties, name)
        return
    tool = tool_settings(context, live)
    if tool is not None:
        _st["title"] = tool.bl_label
        lay = _Layout(layout.column(), None, cnt)
        lay.use_property_decorate = False
        tool.draw_settings(context, lay, None)
        return
    if op is None:
        _st["title"] = TITLE
        layout.label(text="No tool options yet")
        cnt.rows += ROW_COLUMN
        return
    _st["title"] = op.bl_label
    if not live:
        _Layout(layout, None, cnt).label(text="Fixed: picked since", icon='INFO')
    col = layout.column()
    col.enabled = live
    from .history import draw_opened
    cnt.rows += ROW_COLUMN * draw_opened(op, col)
    cls = bpy.types.Operator.bl_rna_get_subclass_py(op.bl_idname)
    if cls is not None and callable(getattr(cls, "draw", None)):
        try:
            cls.draw(_Op(op, _Layout(col, op.properties, cnt)), context)
            return
        except Exception:
            traceback.print_exc()
    col.use_property_split = False          # the window is narrow: the names inside the fields
    col.use_property_decorate = False
    lay = _Layout(col, op.properties, cnt)
    for name in _visible(op):
        lay.prop(op.properties, name)


def is_float_area(area):
    if area is None or area.type != 'TEXT_EDITOR':
        return False
    sp = area.spaces.active
    return not sp.show_region_header and not sp.show_region_footer and sp.show_region_ui \
        and _is_float_window_area(area)


def _is_float_window_area(area):
    for w in bpy.context.window_manager.windows:
        if w.parent is not None and len(w.screen.areas) == 1 and w.screen.areas[0] == area:
            return True
    return False


class SURFCORE_PT_float_options(bpy.types.Panel):
    bl_space_type = 'TEXT_EDITOR'
    bl_region_type = 'UI'
    bl_label = TITLE
    bl_category = "Options"           # Blender always shows a sidebar tab; the Text Editor panels are hidden here
    bl_options = {'HIDE_HEADER'}

    @classmethod
    def poll(cls, context):
        return is_float_area(context.area)

    def draw(self, context):
        draw_options(self.layout, context)


class SURFCORE_OT_float_options(bpy.types.Operator):
    """Show the options of the last Surfcore tool in a floating window"""
    bl_idname = "surfcore.float_options"
    bl_label = "Show Tool Options"

    def execute(self, context):
        p = prefs()
        if p is not None:
            p.float_options = True
        _st["closed"] = None
        _st["off"].clear()
        if find_window(context.window_manager) is None:
            open_window(context.window_manager)
        return {'FINISHED'}


# ---------------------------------------------------------------------------- the window

def shown(context):
    """True while the floating window is open (it then shows Trim Control instead of the palette)."""
    return enabled() and _st["win"] is not None and find_window(context.window_manager) is not None


def main_window(wm):
    return next((w for w in wm.windows if w.parent is None), None)


def find_window(wm):
    for w in wm.windows:
        if w.parent is not None and len(w.screen.areas) == 1 and is_float_area(w.screen.areas[0]):
            return w
    return None


def open_window(wm):
    win = main_window(wm)
    if win is None:
        return None
    area = min(win.screen.areas, key=lambda a: a.width * a.height)
    region = next((r for r in area.regions if r.type == 'WINDOW'), area.regions[0])
    before = {w.as_pointer() for w in wm.windows}
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
    new = next((w for w in wm.windows if w.as_pointer() not in before), None)
    if new is None:
        return None
    a = new.screen.areas[0]
    a.type = 'TEXT_EDITOR'
    # region visibility changes need their window and area in the context (Blender re-initialises
    # the area); from a timer there is none
    with bpy.context.temp_override(window=new, area=a, region=a.regions[-1]):
        sp = a.spaces.active
        sp.text = None
        sp.show_region_header = False
        sp.show_region_footer = False
        sp.show_region_ui = True
    _st["win"] = new.as_pointer()
    _st["hwnd"] = None
    _st["placed"] = False
    _st["fitted"] = None
    return new


def close_window(wm):
    w = find_window(wm)
    if w is None:
        return
    with bpy.context.temp_override(window=w, area=w.screen.areas[0]):
        bpy.ops.wm.window_close()
    _st["win"] = None


def _set_hud(wm, hide):
    win = main_window(wm)
    if win is None:
        return
    for a in win.screen.areas:
        if a.type != 'VIEW_3D':
            continue
        sp = a.spaces.active
        k = sp.as_pointer()
        if hide:
            if k not in _st["hud"]:
                _st["hud"][k] = sp.show_region_hud
            want = False
        elif k in _st["hud"]:
            want = _st["hud"].pop(k)
        else:
            continue
        if sp.show_region_hud != want:
            region = next((r for r in a.regions if r.type == 'WINDOW'), None)
            with bpy.context.temp_override(window=win, area=a, region=region):
                sp.show_region_hud = want


def accept_values(wm):
    """The last operator's options were changed by code (e.g. the variable fillet's manipulators wrote their
    radius points into Surface Fillet): take them as they are, without running the tool again."""
    op, _live = current(wm)
    _st["snap"] = (_key(op), _values(op)) if op is not None else None
    w = find_window(wm)
    if w is not None:
        w.screen.areas[0].tag_redraw()


def pending(wm):
    """An option was changed in the options window and the tool is about to run again with it."""
    op, live = current(wm)
    snap = _st["snap"]
    return op is not None and live and snap is not None and snap[0] == _key(op) and snap[1] != _values(op)


def _redo(wm):
    win = main_window(wm)
    area = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None) if win else None
    if area is None:
        return
    region = next(r for r in area.regions if r.type == 'WINDOW')
    _st["redo"] = True
    try:
        with bpy.context.temp_override(window=win, area=area, region=region):
            # True: the tool run again gets its undo step (a call from Python pushes none, and the next change's
            # redo or Ctrl+Z then went back past the tool)
            bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
    except RuntimeError as e:
        print("Surfcore tool options:", str(e).splitlines()[-1])
    finally:
        _st["redo"] = False


# ---------------------------------------------------------------------------- Win32: title, size, place

def _win32():
    if sys.platform != "win32":
        return None
    import ctypes
    return ctypes


def _hwnd(wm, w):
    """The Win32 handle of the floating window: a window of this process owned by another one
    (a child window) whose client size is the Blender window's."""
    ct = _win32()
    if ct is None:
        return None
    import ctypes.wintypes as W
    u32 = ct.windll.user32
    pid = ct.windll.kernel32.GetCurrentProcessId()
    found = []

    @ct.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        p = W.DWORD()
        u32.GetWindowThreadProcessId(h, ct.byref(p))
        if p.value == pid and u32.IsWindowVisible(h) and u32.GetWindow(h, 4):     # GW_OWNER: a child window
            c = W.RECT()
            u32.GetClientRect(h, ct.byref(c))
            found.append((h, (c.right, c.bottom) == (w.width, w.height)))
        return True
    u32.EnumWindows(cb, 0)
    if len(found) == 1:
        return found[0][0]
    same = [h for h, ok in found if ok]
    return same[0] if len(same) == 1 else None


PAD = 22.0          # space above and below the options (pixels at UI scale 1)


def _work_area(h, u32, ct, W):
    """The usable part (left, top, right, bottom) of the monitor the window is on, or None."""
    class Info(ct.Structure):
        _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]
    m = Info()
    m.cbSize = ct.sizeof(Info)
    u32.MonitorFromWindow.restype = ct.c_void_p
    if not u32.GetMonitorInfoW(ct.c_void_p(u32.MonitorFromWindow(h, 2)), ct.byref(m)):
        return None
    return m.rcWork.left, m.rcWork.top, m.rcWork.right, m.rcWork.bottom


def _on_screen(top, height, area):
    """Top and height of a window that must not end below the usable screen: moved up first, then shortened (its contents scroll)."""
    if area is None:
        return top, height
    height = min(height, area[3] - area[1])
    return max(area[1], min(top, area[3] - height)), height


def _fit_height(h, u32, ct, W):
    """The outer window height whose client area holds the rows drawn."""
    ui = bpy.context.preferences.system.ui_scale
    rows = max(_st.get("rows") or ROW_COLUMN, ROW_COLUMN)
    client = int(round((rows + PAD) * ui))
    r, c = W.RECT(), W.RECT()
    u32.GetWindowRect(h, ct.byref(r))
    u32.GetClientRect(h, ct.byref(c))
    return client + (r.bottom - r.top) - c.bottom


def _place(wm, w):
    """Title the window with the tool name; fit its height to the options; the first time put it
    where it was last (else at the top right of the 3D view), as narrow as Blender allows."""
    ct = _win32()
    if ct is None:
        _st["placed"] = True
        return
    import ctypes.wintypes as W
    u32 = ct.windll.user32
    h = _st["hwnd"]
    if not h or not u32.IsWindow(h):
        h = _st["hwnd"] = _hwnd(wm, w)
    if not h:
        return
    title = _st.get("title") or TITLE
    n = u32.GetWindowTextLengthW(h)
    b = ct.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, b, n + 1)
    if b.value != title:
        u32.SetWindowTextW(h, title)
    flags = 0x0004 | 0x0010                    # NOZORDER | NOACTIVATE
    r = W.RECT()
    u32.GetWindowRect(h, ct.byref(r))
    if _st["placed"]:
        rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        if _st.get("fitted") != _st.get("rows"):          # other options: fit the height to them
            _st["fitted"] = _st.get("rows")
            y, hh = _on_screen(rect[1], _fit_height(h, u32, ct, W), _work_area(h, u32, ct, W))
            if (y, hh) != (rect[1], rect[3]):
                u32.SetWindowPos(h, 0, rect[0], y, rect[2], hh, flags)
                u32.GetWindowRect(h, ct.byref(r))
                rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        if rect != _st["rect"]:
            _st["rect"] = rect
            p = prefs()
            if p is not None:
                p.float_rect = rect
        return
    ui = bpy.context.preferences.system.ui_scale
    width = 1                                  # Blender makes it its smallest window
    rect = None
    p = prefs()
    if p is not None and p.float_rect[2] > 50:
        rect = tuple(p.float_rect)
        rr = W.RECT(rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
        if not u32.MonitorFromRect(ct.byref(rr), 0):        # MONITOR_DEFAULTTONULL: off every screen
            rect = None
    if rect is not None:
        x, y, width = rect[0], rect[1], rect[2]
    else:
        main = main_window(wm)
        mh = u32.GetWindow(h, 4)
        pt = W.POINT(0, 0)
        u32.ClientToScreen(mh, ct.byref(pt))
        cr = W.RECT()
        u32.GetClientRect(mh, ct.byref(cr))
        x, y = pt.x + cr.right - int(620 * ui), pt.y + int(110 * ui)
        a = next((a for a in main.screen.areas if a.type == 'VIEW_3D'), None) if main else None
        if a is not None:
            side = next((rg.width for rg in a.regions if rg.type == 'UI'), 0)
            x = pt.x + a.x + a.width - side - int(230 * ui)
            y = pt.y + (cr.bottom - (a.y + a.height)) + int(60 * ui)
    u32.SetWindowPos(h, 0, int(x), int(y), int(width), _fit_height(h, u32, ct, W), flags)      # (there first: its monitor counts)
    yy, hh = _on_screen(int(y), _fit_height(h, u32, ct, W), _work_area(h, u32, ct, W))
    u32.GetWindowRect(h, ct.byref(r))
    if (yy, hh) != (r.top, r.bottom - r.top):
        u32.SetWindowPos(h, 0, r.left, yy, r.right - r.left, hh, flags)
    _st["fitted"] = _st.get("rows")
    u32.GetWindowRect(h, ct.byref(r))
    _st["rect"] = (r.left, r.top, r.right - r.left, r.bottom - r.top)
    _st["placed"] = True
    owner = u32.GetWindow(h, 4)
    if owner:
        u32.SetForegroundWindow(owner)       # keep working in the main window (the new window took the focus)


# ---------------------------------------------------------------------------- the window look

def _paint_margin():
    """The Text Editor area left of the options (Blender keeps it some 40 px wide) gets the
    options background colour, so the window reads as one panel."""
    ctx = bpy.context
    if not is_float_area(ctx.area):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    c = tuple(ctx.preferences.themes[0].regions.sidebars.back)
    reg = ctx.region
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(sh, 'TRIS', {"pos": [(0, 0), (reg.width, 0), (reg.width, reg.height), (0, reg.height)]},
                             indices=[(0, 1, 2), (0, 2, 3)])
    sh.bind()
    sh.uniform_float("color", (c[0], c[1], c[2], 1.0))
    batch.draw(sh)


_TEXT_PANELS = ("TEXT_PT_properties", "TEXT_PT_find")
_patched = []


def _hide_text_panels():
    """The Text Editor sidebar panels do not show in the floating window, so it has one tab only
    (no tab strip). They have no poll; one is added that hides them there (removed on unregister)."""
    for name in _TEXT_PANELS:
        cls = getattr(bpy.types, name, None)
        if cls is None or "poll" in cls.__dict__:
            continue
        try:
            bpy.utils.unregister_class(cls)
            cls.poll = classmethod(lambda c, context: not is_float_area(context.area))
            bpy.utils.register_class(cls)
            _patched.append(cls)
        except (RuntimeError, ValueError):
            traceback.print_exc()


def _restore_text_panels():
    while _patched:
        cls = _patched.pop()
        try:
            bpy.utils.unregister_class(cls)
            del cls.poll
            bpy.utils.register_class(cls)
        except (RuntimeError, ValueError, AttributeError):
            traceback.print_exc()


# ---------------------------------------------------------------------------- the timer

def _update():
    wm = bpy.context.window_manager
    if wm is None:
        return
    w = find_window(wm)
    if not enabled():
        if w is not None:
            close_window(wm)
        _set_hud(wm, False)
        return
    op, live = current(wm)
    trim = _trim_active()
    key = _key(op)
    wait = None if trim else waiting_tool(wm, live)
    tool = None if trim or wait is not None else tool_settings(bpy.context, live)
    name = op.bl_idname if op is not None else None
    if wait is not None:
        key, live, name = ("WAIT", wait.idname), False, wait.bl_idname
    elif tool is not None:
        key, live = ("TOOL", tool.bl_idname), False
    elif isinstance(_st["closed"], tuple) and _st["closed"][0] == "TOOL":
        _st["closed"] = key                   # the control window was closed and the tool left: nothing new to show
    if w is None:
        if _st["win"] is not None:            # the user closed it: hidden until the next tool
            _st["win"] = None
            _st["closed"] = _st["shown"]
            if _st.get("name"):
                _st["off"].add(_st["name"])
        if (op is not None or trim or tool is not None or wait is not None) and (key != _st["closed"] or trim) \
                and (tool is None or tool.bl_idname in CONTROL_WINDOWS) and (trim or tool is not None or name not in _st["off"]) \
                and (wait is None or wait.idname[9:] in CONTROL_TOOLS):
            if open_window(wm) is not None:
                _st["closed"] = None
                return                          # the rest in the next tick, once the window is set up
        _set_hud(wm, False)
        return
    _st["win"] = w.as_pointer()
    a = w.screen.areas[0]
    if _st["shown"] != key or trim != _st.get("trim") or live != _st.get("live"):      # (live: picked since, the options are fixed)
        a.tag_redraw()
    _st["live"] = live
    if _st.get("drawn_rows") != _st.get("rows"):
        _st["drawn_rows"] = _st.get("rows")
        a.tag_redraw()
    _st["shown"], _st["name"] = key, None if trim or tool is not None else name
    _st["trim"] = trim
    _place(wm, w)
    ops = list(wm.operators)
    last = ops[-1].bl_idname if ops else ""
    _set_hud(wm, live or last in SKIP)        # (Blender's own panel would show an interaction's inner values)
    # an option changed in the window: run the tool again with it (undo, redo)
    if op is None or not live:
        _st["snap"] = None
        return
    vals = _values(op)
    snap = _st["snap"]
    if snap is None or snap[0] != key:
        _st["snap"] = (key, vals)
        return
    if snap[1] != vals and not trim:
        _redo(wm)
        op2, _live2 = current(wm)
        _st["snap"] = (_key(op2), _values(op2)) if op2 is not None else None
        a.tag_redraw()


def _tick():
    try:
        _update()
    except Exception:
        traceback.print_exc()
    return TICK


@bpy.app.handlers.persistent
def _on_load(_dummy):
    _st.update(win=None, shown=None, closed=None, snap=None, hwnd=None, placed=False, fitted=None)
    _st["hud"].clear()


CLASSES = (SURFCORE_PT_float_options, SURFCORE_OT_float_options)


_handle = None


def register():
    global _handle
    for c in CLASSES:
        bpy.utils.register_class(c)
    _hide_text_panels()
    _handle = bpy.types.SpaceTextEditor.draw_handler_add(_paint_margin, (), 'WINDOW', 'POST_PIXEL')
    bpy.app.handlers.load_post.append(_on_load)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.5, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    try:
        wm = bpy.context.window_manager
        _set_hud(wm, False)
        close_window(wm)
    except Exception:
        traceback.print_exc()
    global _handle
    if _handle is not None:
        bpy.types.SpaceTextEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    _restore_text_panels()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
