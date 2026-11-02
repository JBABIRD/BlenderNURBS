# SPDX-License-Identifier: GPL-3.0-or-later
"""M2.1 P1 read-only CV tool: discrete picking, one short-lived box controller."""

from typing import TYPE_CHECKING

import bpy
from bpy.app.handlers import persistent
from bpy.props import StringProperty

from . import PAYLOAD, cv_move, cv_numeric, cv_overlay, cv_view
from .cv_selection import Mode, box_refs, ranked_hits

_box: "Box | None" = None
_TOOL: type[bpy.types.WorkSpaceTool] | None = None


def ready(context: bpy.types.Context) -> bool:
    return (
        not cv_numeric.active()
        and not cv_move.busy()
        and not cv_move.armed(context)
        and cv_view.active(context)
        and context.region is not None
        and context.region.type == "WINDOW"
    )


def redraw(context: bpy.types.Context) -> None:
    if context.area is not None:
        context.area.tag_redraw()


class NURBS_M21_OT_activate(bpy.types.Operator):
    bl_idname = "nurbs_m21.activate"
    bl_label = "Inspect NURBS CVs (read only)"
    if TYPE_CHECKING:
        action_id: str
    else:
        action_id: StringProperty(default="pick.cv")

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            if cv_numeric.active() or cv_move.busy():
                raise ValueError("Finish or cancel the active CV edit first")
            if self.action_id != "pick.cv" or context.mode != "OBJECT":
                raise ValueError("CV inspection requires Object Mode and pick.cv")
            snapshot = cv_view.capture(context)
            if not snapshot.entities:
                raise ValueError("The document has no curves to inspect")
            tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
            if tool is not None and tool.idname not in {cv_view.TOOL_ID, cv_view.MOVE_TOOL_ID}:
                cv_view._previous_tool = tool.idname
            bpy.ops.wm.tool_set_by_id(name=cv_view.TOOL_ID)
            cv_view.prune_hidden(context)
            redraw(context)
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class NURBS_M21_OT_pick(bpy.types.Operator):
    bl_idname = "nurbs_m21.pick"
    bl_label = "Pick authoritative CV"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return ready(context)

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        try:
            snapshot = cv_view.capture(context)
            cv_view.prune_hidden(context)
            x, y = float(event.mouse_region_x), float(event.mouse_region_y)
            scale = context.preferences.system.ui_scale
            hits = ranked_hits(cv_view.projected(context), x, y, 8 * scale)
            same = (
                hits == cv_view._cycle
                and (x - cv_view._cycle_point[0]) ** 2 + (y - cv_view._cycle_point[1]) ** 2
                <= (4 * scale) ** 2
            )
            cv_view._cycle_index = (cv_view._cycle_index + 1) % len(hits) if hits and same else 0
            cv_view._cycle, cv_view._cycle_point = hits, (x, y)
            picked = (hits[cv_view._cycle_index],) if hits else ()
            mode: Mode = "add" if event.shift else "remove" if event.ctrl else "replace"
            cv_view._selection = cv_view._selection.apply(snapshot, picked, mode)
            cv_view._hover = picked[0] if picked else None
            redraw(context)
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            cv_view._status = str(exc)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class NURBS_M21_OT_hover(bpy.types.Operator):
    bl_idname = "nurbs_m21.hover"
    bl_label = "Inspect CV hover"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return ready(context)

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        try:
            cv_view.capture(context)
            cv_view.prune_hidden(context)
            hits = ranked_hits(
                cv_view.projected(context),
                event.mouse_region_x,
                event.mouse_region_y,
                8 * context.preferences.system.ui_scale,
            )
            cv_view._hover = hits[0] if hits else None
            redraw(context)
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            cv_view._status = str(exc)
        return {"PASS_THROUGH"}


class NURBS_M21_OT_leave(bpy.types.Operator):
    bl_idname = "nurbs_m21.leave"
    bl_label = "Leave CV inspection"

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            cv_numeric.cancel()
            bpy.ops.wm.tool_set_by_id(name=cv_view._previous_tool)
        except RuntimeError:
            bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
        redraw(context)
        return {"FINISHED"}


class NURBS_M21_OT_visibility(bpy.types.Operator):
    bl_idname = "nurbs_m21.visibility"
    bl_label = "Toggle CV inspection eligibility"
    if TYPE_CHECKING:
        entity_id: str
    else:
        entity_id: StringProperty()

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            snapshot = cv_view.capture(context)
            if cv_numeric.active() or cv_move.busy():
                raise ValueError("Finish or cancel the active CV edit first")
            snapshot.entity(self.entity_id)
            cv_view._excluded = cv_view._excluded.symmetric_difference((self.entity_id,))
            cv_view.prune_hidden(context)
            redraw(context)
        except (ValueError, RuntimeError, ArithmeticError, StopIteration) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def view_token(context: bpy.types.Context) -> tuple[object, ...]:
    space = context.space_data
    if not isinstance(space, bpy.types.SpaceView3D):
        return ()
    return (
        tuple(v for row in space.region_3d.perspective_matrix for v in row),
        context.scene.unit_settings.system,
        context.scene.unit_settings.scale_length,
    )


class Box:
    def __init__(self, context: bpy.types.Context) -> None:
        self.window, self.area, self.region, self.scene = (
            context.window,
            context.area,
            context.region,
            context.scene,
        )
        self.manager = context.window_manager
        self.payload = context.scene.get(PAYLOAD)
        self.token = view_token(context)
        self.snapshot = cv_view.capture(context)
        self.start: tuple[float, float] | None = None
        self.mode: Mode = "replace"
        self.timer: bpy.types.Timer | None = None
        self.closed = False

    def close(self) -> None:
        global _box
        if self.closed:
            return
        self.closed = True
        cv_overlay.box = None
        if self.timer is not None:
            self.manager.event_timer_remove(self.timer)
            self.timer = None
        if _box is self:
            _box = None
        if self.area:
            try:
                self.area.tag_redraw()
            except ReferenceError:
                pass

    def step(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        if self.closed:
            return {"CANCELLED"}
        if event.ctrl and event.type == "Z" and event.value == "PRESS":
            self.close()
            # Pass the original keyboard event after teardown; no key synthesis.
            return {"CANCELLED", "PASS_THROUGH"}
        if (
            context.scene != self.scene
            or context.window != self.window
            or context.area != self.area
            or context.region != self.region
            or context.mode != "OBJECT"
            or context.scene.get(PAYLOAD) != self.payload
            or view_token(context) != self.token
            or event.type == "WINDOW_DEACTIVATE"
        ):
            self.close()
            return {"CANCELLED"}
        if event.type in {"ESC", "RIGHTMOUSE", "MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            self.close()
            return {"CANCELLED"}
        point = (float(event.mouse_region_x), float(event.mouse_region_y))
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            if event.ctrl and event.shift:
                self.close()
                return {"CANCELLED"}
            self.start = point
            self.mode = "add" if event.shift else "remove" if event.ctrl else "replace"
            cv_overlay.box = (point, point)
        elif event.type == "MOUSEMOVE" and self.start is not None:
            cv_overlay.box = (self.start, point)
        elif event.type == "LEFTMOUSE" and event.value == "RELEASE" and self.start is not None:
            refs = box_refs(cv_view.projected(context), self.start, point)
            cv_view._selection = cv_view._selection.apply(self.snapshot, refs, self.mode)
            self.close()
            return {"FINISHED"}
        redraw(context)
        return {"RUNNING_MODAL"}


class NURBS_M21_OT_box(bpy.types.Operator):
    bl_idname = "nurbs_m21.box"
    bl_label = "Box-select CVs (read only)"
    bl_options = {"INTERNAL"}
    if TYPE_CHECKING:
        _state: Box | None
    _state = None

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return ready(context)

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        global _box
        if _box is not None:
            return {"CANCELLED"}
        try:
            self._state = Box(context)
            _box = self._state
            if context.window is None:
                raise RuntimeError("Box selection requires a window")
            self._state.timer = context.window_manager.event_timer_add(0.05, window=context.window)
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            if self._state:
                self._state.close()
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def modal(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        if self._state is None:
            return {"CANCELLED"}
        try:
            return self._state.step(context, event)
        except Exception as exc:
            self._state.close()
            self.report({"ERROR"}, "CV box cancelled: " + str(exc))
            return {"CANCELLED"}

    def cancel(self, context: bpy.types.Context) -> None:
        if self._state:
            self._state.close()


def draw_inspection(layout: bpy.types.UILayout, context: bpy.types.Context) -> None:
    if cv_move.armed(context) and not cv_numeric.active():
        cv_move.draw(layout, context)
        return
    cv_numeric.draw(layout, context)
    if cv_numeric.active():
        return
    layout.label(text=cv_view._status)
    layout.label(text="Click: replace | Shift: add")
    layout.label(text="Ctrl: remove | B: box | Esc: leave")
    layout.label(text="Square CV | diamond primary")
    layout.label(text=f"{len(cv_view._selection.refs)} selected | geometry unchanged")
    snapshot = cv_view._snapshot
    if snapshot is not None:
        layout.label(text=f"Native revision {snapshot.revision} | mm")
        for entity in snapshot.entities:
            op = layout.operator(
                "nurbs_m21.visibility",
                text="CVs: " + entity.id,
                icon="HIDE_ON" if entity.id in cv_view._excluded else "HIDE_OFF",
            )
            op.entity_id = entity.id
        primary = cv_view._selection.primary
        if primary:
            entity = snapshot.entity(primary.entity_id)
            layout.label(text=f"Primary {primary.entity_id} : CV {primary.index}")
            for axis, value in zip("XYZ", entity.points_mm[primary.index]):
                layout.label(text=f"{axis} mm: {value!r}")
            layout.label(text=f"Weight: {entity.weights[primary.index]!r} | degree {entity.degree}")
    if cv_overlay._error:
        layout.label(text=cv_overlay._error, icon="ERROR")
    layout.operator("nurbs_m21.leave")


@persistent
def invalidate_on_load(_unused: object) -> None:
    if _box:
        _box.close()
    cv_view.reset()


@persistent
def refresh(_unused: object) -> None:
    context = bpy.context
    tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    if tool is not None and tool.idname == cv_view.TOOL_ID:
        try:
            cv_view.capture(context)
            if isinstance(context.space_data, bpy.types.SpaceView3D):
                cv_view.prune_hidden(context)
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            cv_view.reset()
            cv_view._status = str(exc)


@persistent
def changed(scene: bpy.types.Scene, _depsgraph: bpy.types.Depsgraph) -> None:
    if cv_view._scene_pointer == scene.as_pointer():
        refresh(None)


CLASSES: tuple[type[bpy.types.Operator] | type[bpy.types.Panel], ...] = (
    NURBS_M21_OT_activate,
    NURBS_M21_OT_pick,
    NURBS_M21_OT_hover,
    NURBS_M21_OT_leave,
    NURBS_M21_OT_visibility,
    NURBS_M21_OT_box,
)


def register(blocked: list[str]) -> None:
    global _TOOL
    maps = [
        (
            "nurbs_m2.marking_menu",
            {"type": button, "value": "PRESS", "ctrl": True, "shift": True},
            {"properties": [("root", root)]},
        )
        for button, root in (
            ("LEFTMOUSE", "Pick"),
            ("MIDDLEMOUSE", "Transform"),
            ("RIGHTMOUSE", "Display"),
        )
        if root not in blocked
    ]
    for modifiers in ({}, {"shift": True}, {"ctrl": True}):
        maps.append(("nurbs_m21.pick", {"type": "LEFTMOUSE", "value": "PRESS", **modifiers}, {}))
        maps.append(("nurbs_m21.hover", {"type": "MOUSEMOVE", "value": "ANY", **modifiers}, {}))
    maps.extend(
        (
            ("nurbs_m21.box", {"type": "B", "value": "PRESS"}, {}),
            ("nurbs_m21.leave", {"type": "ESC", "value": "PRESS"}, {}),
        )
    )
    _TOOL = type(
        "NURBS_M21_WT_cv_pick",
        (bpy.types.WorkSpaceTool,),
        {
            "bl_space_type": "VIEW_3D",
            "bl_context_mode": "OBJECT",
            "bl_idname": cv_view.TOOL_ID,
            "bl_label": "NURBS CV Pick",
            "bl_description": "Read-only authoritative CV inspection",
            "bl_icon": "ops.generic.select",
            "bl_keymap": tuple(maps),
        },
    )
    registered = []
    tool_registered = False
    try:
        for cls in CLASSES:
            bpy.utils.register_class(cls)
            registered.append(cls)
        bpy.utils.register_tool(_TOOL, after={"nurbs_m2.palette"}, separator=True)
        tool_registered = True
        cv_overlay.register()
        cv_numeric.register()
        cv_move.register(blocked)
        bpy.app.handlers.load_pre.append(invalidate_on_load)
        for handlers in (
            bpy.app.handlers.load_post,
            bpy.app.handlers.undo_post,
            bpy.app.handlers.redo_post,
        ):
            handlers.append(refresh)
        bpy.app.handlers.depsgraph_update_post.append(changed)
    except Exception:
        if cv_move._tool is not None:
            cv_move.unregister()
        if cv_numeric._registered:
            cv_numeric.unregister()
        cv_overlay.unregister()
        if tool_registered:
            bpy.utils.unregister_tool(_TOOL)
        for cls in reversed(registered):
            bpy.utils.unregister_class(cls)
        _TOOL = None
        raise


def unregister() -> None:
    global _TOOL
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            if region is None:
                continue
            with bpy.context.temp_override(window=window, area=area, region=region):
                if cv_view.active(bpy.context):
                    previous = cv_view._previous_tool
                    if previous in {cv_view.TOOL_ID, cv_view.MOVE_TOOL_ID, "nurbs_m2.palette"}:
                        previous = "builtin.select_box"
                    try:
                        bpy.ops.wm.tool_set_by_id(name=previous)
                    except RuntimeError:
                        bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
    cv_move.unregister()
    cv_numeric.unregister()
    invalidate_on_load(None)
    cv_overlay.unregister()
    if invalidate_on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(invalidate_on_load)
    for handlers in (
        bpy.app.handlers.load_post,
        bpy.app.handlers.undo_post,
        bpy.app.handlers.redo_post,
    ):
        if refresh in handlers:
            handlers.remove(refresh)
    if changed in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(changed)
    if _TOOL is not None:
        bpy.utils.unregister_tool(_TOOL)
        _TOOL = None
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
