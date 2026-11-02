# SPDX-License-Identifier: GPL-3.0-or-later
"""M2.0 projections of the pure registry using public Blender UI APIs."""

from typing import TYPE_CHECKING

import bpy
from bpy.props import EnumProperty, StringProperty

from . import cv_move, cv_numeric, cv_tool, cv_view, preview, radial
from .tool_registry import ENTRIES, MENUS, Entry, resolve, validate

TOOL_ID = "nurbs_m2.palette"
BLOCKED: list[str] = []


def eligible(context: bpy.types.Context) -> bool:
    if (
        cv_move.busy()
        or cv_numeric.active()
        or context.mode != "OBJECT"
        or not context.area
        or context.area.type != "VIEW_3D"
    ):
        return False
    tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    return tool is not None and tool.idname in {TOOL_ID, cv_view.TOOL_ID, cv_view.MOVE_TOOL_ID}


def draw_entry(layout: bpy.types.UILayout, entry: Entry, details: bool = True) -> None:
    row = layout.row()
    row.enabled = bool(entry.command)
    operator = (
        entry.command
        if entry.command in {"nurbs_m21.activate", "nurbs_m21.move_activate"}
        else "nurbs_m2.dispatch"
    )
    op = row.operator(operator, text=entry.label)
    op.action_id = entry.id
    if entry.reason and details:
        layout.label(text=entry.reason, icon="INFO")
    for option in entry.options if details else ():
        layout.label(text=option.label + ": " + ", ".join(option.choices))
    for child in ENTRIES:
        if details and child.parent == entry.id:
            draw_entry(layout.box(), child)


def execute_action(action_id: str) -> set[str]:
    command, _options = resolve(action_id)
    if command == "nurbs_m21.activate":
        return bpy.ops.nurbs_m21.activate("EXEC_DEFAULT", action_id=action_id)
    if command == "nurbs_m21.move_activate":
        return bpy.ops.nurbs_m21.move_activate("EXEC_DEFAULT", action_id=action_id)
    return bpy.ops.nurbs_m2.dispatch("EXEC_DEFAULT", True, action_id=action_id)


class NURBS_M2_OT_dispatch(bpy.types.Operator):
    bl_idname = "nurbs_m2.dispatch"
    bl_label = "NURBS tool"
    bl_options = {"REGISTER", "UNDO"}
    bl_description = "Run an available M1 command; future tools are not implemented"
    if TYPE_CHECKING:
        action_id: str
        fixture_kind: str
    else:
        action_id: StringProperty()
        fixture_kind: EnumProperty(
            name="Fixture",
            items=[
                (kind, kind.title(), "")
                for kind in next(e for e in ENTRIES if e.id == "curves.fixture").options[0].choices
            ],
        )

    @classmethod
    def description(
        cls, context: bpy.types.Context, properties: bpy.types.OperatorProperties
    ) -> str:
        entry = next((e for e in ENTRIES if e.id == properties.action_id), None)
        return entry.reason if entry and entry.reason else "Run existing M1 command"

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return (
            context.mode == "OBJECT" and context.area is not None and context.area.type == "VIEW_3D"
        )

    def draw(self, context: bpy.types.Context) -> None:
        if self.action_id == "curves.fixture":
            self.layout.prop(self, "fixture_kind")
        else:
            entry = next((e for e in ENTRIES if e.id == self.action_id), None)
            self.layout.label(text=entry.label if entry else "Unavailable tool")

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            command, options = resolve(
                self.action_id,
                {"kind": self.fixture_kind} if self.action_id == "curves.fixture" else None,
            )
        except (ValueError, StopIteration) as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        # Fixed allowlist. The outer undoable operator owns a single history step;
        # M1 still performs the unchanged atomic publication.
        if command == "nurbs_m1.create_fixture":
            return bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", **options)
        if command == "nurbs_m1.refresh":
            return bpy.ops.nurbs_m1.refresh("EXEC_DEFAULT")
        return {"CANCELLED"}

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        try:
            command, options = resolve(
                self.action_id,
                {"kind": self.fixture_kind} if self.action_id == "curves.fixture" else None,
            )
        except (ValueError, StopIteration) as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        if command == "nurbs_m1.create_fixture" and self.action_id == "curves.fixture":
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)


class NURBS_M2_OT_menu(bpy.types.Operator):
    bl_idname = "nurbs_m2.marking_menu"
    bl_label = "NURBS marking menu"
    if TYPE_CHECKING:
        root: str
        _session: radial.Session | None
    else:
        root: EnumProperty(items=[(name, name, "") for name, _ids in MENUS])

    _session = None

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return eligible(context) and context.region is not None and context.region.type == "WINDOW"

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        if not (event.ctrl and event.shift and not event.alt and not event.oskey):
            return {"PASS_THROUGH"}
        if self.root in conflict_roots(context):
            self.report({"WARNING"}, "Conflicting keymap; use Palette/F3")
            return {"PASS_THROUGH"}
        self._session = radial.Session(self.root)
        try:
            return self._session.invoke(self, context, event)
        except Exception as exc:
            self._session.close()
            self.report({"ERROR"}, "NURBS menu unavailable: " + str(exc))
            return {"CANCELLED"}

    def modal(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        if self._session is None:
            return {"CANCELLED"}
        try:
            outcome = self._session.modal(context, event)
            if self._session.failure:
                self.report({"ERROR"}, self._session.failure)
            if outcome.action is not None:
                return execute_action(outcome.action)
            return {"CANCELLED"} if outcome.done else {"RUNNING_MODAL"}
        except Exception as exc:
            self._session.close()
            self.report({"ERROR"}, "NURBS menu cancelled: " + str(exc))
            return {"CANCELLED"}

    def cancel(self, context: bpy.types.Context) -> None:
        if self._session is not None:
            self._session.close()


class NURBS_M2_PT_palette(bpy.types.Panel):
    bl_idname = "NURBS_M2_PT_palette"
    bl_label = "NURBS Palette - CV tools"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "NURBS"

    def draw(self: bpy.types.Panel, context: bpy.types.Context) -> None:
        if cv_view.active(context):
            cv_tool.draw_inspection(self.layout, context)
            return
        self.layout.label(text="Rust f64 | mm | geometry: M1")
        op = self.layout.operator("wm.tool_set_by_id", text="Enable marking-menu profile")
        op.name = TOOL_ID
        self.layout.label(text="Exit: choose Blender Select tool")
        self.layout.label(text="Ctrl+Shift + mouse:")
        self.layout.label(text="Left: Pick | Middle: Transform")
        self.layout.label(text="Right: Display | Middle replaces dolly")
        self.layout.label(text="Release Ctrl or Shift to close")
        self.layout.label(text="Release opening button, then click a tool")
        self.layout.label(text="M1 curve: 3 px in-front sampled preview")
        if preview.error():
            self.layout.label(text=preview.error(), icon="ERROR")
        if BLOCKED:
            self.layout.label(text="Conflicts: " + ", ".join(BLOCKED), icon="ERROR")


def make_category(entry: Entry) -> type[bpy.types.Panel]:
    def draw(self: bpy.types.Panel, context: bpy.types.Context) -> None:
        for child in ENTRIES:
            if child.parent == entry.id:
                draw_entry(self.layout, child)

    return type(
        "NURBS_M2_PT_" + entry.id.split(".")[1],
        (bpy.types.Panel,),
        {
            "bl_label": entry.label,
            "bl_idname": "NURBS_M2_PT_" + entry.id.split(".")[1],
            "bl_space_type": "VIEW_3D",
            "bl_region_type": "UI",
            "bl_category": "NURBS",
            "bl_parent_id": "NURBS_M2_PT_palette",
            "bl_options": {"DEFAULT_CLOSED"},
            "draw": draw,
        },
    )


def make_menu(title: str, ids: tuple[str, ...]) -> type[bpy.types.Menu]:
    def draw(self: bpy.types.Menu, context: bpy.types.Context) -> None:
        pie = self.layout.menu_pie()
        for id in ids:
            entry = next(e for e in ENTRIES if e.id == id)
            draw_entry(pie.column(), entry, details=False)

    return type(
        "NURBS_M2_MT_" + title,
        (bpy.types.Menu,),
        {
            "bl_idname": "NURBS_M2_MT_" + title,
            "bl_label": "NURBS " + title,
            "draw": draw,
        },
    )


CLASSES = (
    (NURBS_M2_OT_dispatch, NURBS_M2_OT_menu, NURBS_M2_PT_palette)
    + tuple(make_category(e) for e in ENTRIES if e.parent is None)
    + tuple(make_menu(title, ids) for title, ids in MENUS)
)


def conflict_roots(context: bpy.types.Context) -> list[str]:
    """Conservative foreign/user-map inventory; never alter host keymaps."""
    blocked: set[str] = set()
    default = context.window_manager.keyconfigs.default

    def signature(item: bpy.types.KeyMapItem) -> tuple[object, ...]:
        return (
            item.idname,
            item.type,
            item.value,
            item.any,
            item.ctrl,
            item.shift,
            item.alt,
            item.oskey,
            item.key_modifier,
        )

    defaults = (
        {
            (km.name, signature(item))
            for km in default.keymaps
            if default is not None
            for item in km.keymap_items
        }
        if default
        else set()
    )
    for config in (context.window_manager.keyconfigs.user, context.window_manager.keyconfigs.addon):
        if config is None:
            continue
        for km in config.keymaps:
            if km.space_type not in {"EMPTY", "VIEW_3D"}:
                continue
            for item in km.keymap_items:
                # WorkSpaceTool registration projects these exact owned entries into
                # runtime keyconfigs too; do not classify our own operator as foreign.
                if item.idname == "nurbs_m2.marking_menu":
                    continue
                if not item.active or item.value not in {"PRESS", "CLICK_DRAG", "ANY"}:
                    continue
                for button, (title, _) in zip(("LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE"), MENUS):
                    if item.type != button:
                        continue
                    chord = item.any or (
                        item.ctrl and item.shift and not item.alt and not item.oskey
                    )
                    known = (
                        config == context.window_manager.keyconfigs.user
                        and not item.is_user_modified
                        and (km.name, signature(item)) in defaults
                    )
                    if chord and not known:
                        blocked.add(title)
    return sorted(blocked)


def tool_class() -> type[bpy.types.WorkSpaceTool]:
    keymap = tuple(
        (
            "nurbs_m2.marking_menu",
            {"type": button, "value": "PRESS", "ctrl": True, "shift": True},
            {"properties": [("root", title)]},
        )
        for button, (title, _) in zip(("LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE"), MENUS)
        if title not in BLOCKED
    )
    return type(
        "NURBS_M2_WT_palette",
        (bpy.types.WorkSpaceTool,),
        {
            "bl_space_type": "VIEW_3D",
            "bl_context_mode": "OBJECT",
            "bl_idname": TOOL_ID,
            "bl_label": "NURBS menus",
            "bl_description": "Opt-in M2.0 menus; no CV editing",
            "bl_icon": "ops.generic.select",
            "bl_keymap": keymap,
        },
    )


_TOOL: type[bpy.types.WorkSpaceTool] | None = None


def register() -> None:
    global _TOOL
    validate()
    BLOCKED[:] = conflict_roots(bpy.context)
    registered = []
    tool_registered = False
    try:
        for cls in CLASSES:
            bpy.utils.register_class(cls)
            registered.append(cls)
        _TOOL = tool_class()
        bpy.utils.register_tool(_TOOL, after={"builtin.select_box"}, separator=True)
        tool_registered = True
        radial.register()
    except Exception:
        radial.unregister()
        if tool_registered and _TOOL is not None:
            bpy.utils.unregister_tool(_TOOL)
        for cls in reversed(registered):
            bpy.utils.unregister_class(cls)
        _TOOL = None
        raise


def unregister() -> None:
    global _TOOL
    radial.unregister()
    if _TOOL is not None:
        bpy.utils.unregister_tool(_TOOL)
        _TOOL = None
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    BLOCKED.clear()
