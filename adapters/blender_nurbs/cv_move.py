# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit Move tool: latched mouse XYZ and separate keyboard constraints."""

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

import bpy
import nurbs_native as native
from bpy.app.handlers import persistent
from bpy.props import StringProperty

from . import cv_numeric, cv_view, document, sync_document
from .cv_session import PointerIntent

_state: "Drag | None" = None
_tool: type[bpy.types.WorkSpaceTool] | None = None
_status = ""
_metrics: list[float] = []
BUTTONS = {"LEFTMOUSE": "X", "MIDDLEMOUSE": "Y", "RIGHTMOUSE": "Z"}


def busy() -> bool:
    return _state is not None


def armed(context: bpy.types.Context) -> bool:
    tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    return cv_view.active(context) and tool is not None and tool.idname == cv_view.MOVE_TOOL_ID


def ready(context: bpy.types.Context) -> bool:
    return (
        armed(context)
        and not busy()
        and not cv_numeric.active()
        and bool(cv_view._selection.refs)
        and context.region is not None
        and context.region.type == "WINDOW"
    )


class NURBS_M21_OT_move_activate(bpy.types.Operator):
    bl_idname = "nurbs_m21.move_activate"
    bl_label = "Activate CV Move"
    if TYPE_CHECKING:
        action_id: str
    else:
        action_id: StringProperty(default="transform.move")

    def execute(self, context: bpy.types.Context) -> set[str]:
        global _status
        try:
            from . import cv_tool

            if self.action_id != "transform.move" or busy() or cv_numeric.active() or cv_tool._box:
                raise ValueError("Finish the current interaction before activating Move")
            cv_view.capture(context)
            cv_view.prune_hidden(context)
            if not cv_view._selection.primary:
                raise ValueError("Pick one or more CVs first")
            bpy.ops.wm.tool_set_by_id(name=cv_view.MOVE_TOOL_ID)
            _status = "Move armed; mouse L/M/R = X/Y/Z"
            if context.area:
                context.area.tag_redraw()
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class NURBS_M21_OT_move_pick(bpy.types.Operator):
    bl_idname = "nurbs_m21.move_pick"
    bl_label = "Return to CV Pick"

    def execute(self, context: bpy.types.Context) -> set[str]:
        if busy() or cv_numeric.active():
            return {"CANCELLED"}
        bpy.ops.wm.tool_set_by_id(name=cv_view.TOOL_ID)
        return {"FINISHED"}


class Drag:
    def __init__(self, context: bpy.types.Context, event: bpy.types.Event, keyboard: bool) -> None:
        self.owner = cv_numeric.Owner(context)
        self.keyboard = keyboard
        self.button = "" if keyboard else event.type
        self.constraint = "VIEW" if keyboard else BUTTONS[event.type]
        self.ui_scale = context.preferences.system.ui_scale
        self.start = self.point(event)
        self.current = self.start
        space = context.space_data
        if not isinstance(space, bpy.types.SpaceView3D):
            raise ValueError("Move requires a 3D viewport")
        self.view = native.CvPointerView(
            tuple(tuple(row) for row in space.region_3d.perspective_matrix),
            (self.owner.region.width / self.ui_scale, self.owner.region.height / self.ui_scale),
            1000 * self.owner.scale,
        )
        self.manager = context.window_manager
        self.timer: bpy.types.Timer | None = None
        self.closed = False
        self.moved = keyboard
        self.dirty = keyboard
        self.held = set() if keyboard else {event.type}
        self.draining = False
        self.deadline = 0.0
        self.last_preview = 0.0
        self.detach: Callable[[], None] | None = None

    def point(self, event: bpy.types.Event) -> tuple[float, float]:
        return event.mouse_region_x / self.ui_scale, event.mouse_region_y / self.ui_scale

    def intent(self) -> PointerIntent:
        return PointerIntent(self.view, self.start, self.current, self.constraint)

    def close(self, message: str = "Move cancelled; document unchanged") -> None:
        global _state, _status
        if self.closed:
            return
        self.closed = True
        self.owner.session.close()
        self.owner.paths = ()
        if self.timer is not None:
            self.manager.event_timer_remove(self.timer)
            self.timer = None
        if _state is self:
            _state = None
        _status = message
        detach, self.detach = self.detach, None
        if detach is not None:
            detach()
        try:
            self.owner.area.tag_redraw()
        except ReferenceError:
            pass

    def discard(self, message: str) -> set[str]:
        global _status
        self.owner.session.close()
        self.owner.paths = ()
        self.draining = True
        self.deadline = time.monotonic() + 0.5
        _status = message
        if not self.held:
            self.close(message)
            return {"CANCELLED"}
        self.owner.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def preview(self, context: bpy.types.Context) -> bool:
        begin = time.perf_counter()
        self.owner.check(context)
        self.dirty = False
        self.last_preview = begin
        if self.owner.session.update(self.intent()):
            try:
                self.owner.buffers()
            except (ValueError, RuntimeError, ArithmeticError) as exc:
                self.owner.session.reject_preview(str(exc))
        self.owner.area.tag_redraw()
        _metrics.append(time.perf_counter() - begin)
        del _metrics[:-1000]
        return self.owner.session.valid

    def commit(self, context: bpy.types.Context) -> set[str]:
        self.owner.check(context)
        current = document(context.scene).to_bytes()
        candidate = self.owner.session.prepare(current, self.intent())
        self.owner.buffers()
        if candidate == current:
            self.close("No change; no undo step")
            return {"CANCELLED"}
        warning = sync_document(
            context.scene,
            native.Document.from_bytes(candidate),
            expected_payload=self.owner.payload,
            explicit_scale_m=self.owner.scale,
        )
        self.close("Move committed" + (": " + warning if warning else ""))
        cv_view.capture(context)
        return {"FINISHED"}

    def step(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        if self.closed:
            return {"CANCELLED"}
        if self.draining:
            if event.type in BUTTONS and event.value == "RELEASE":
                self.held.discard(event.type)
            if not self.held or time.monotonic() >= self.deadline:
                self.close(_status)
                return {"CANCELLED"}
            return {"RUNNING_MODAL"}
        if event.ctrl and event.type == "Z" and event.value == "PRESS":
            self.close("Move cancelled for native history")
            return {"CANCELLED", "PASS_THROUGH"}
        if event.type == "WINDOW_DEACTIVATE":
            self.close("Move cancelled on focus loss")
            return {"CANCELLED"}
        self.owner.check(context)
        if event.type in {"ESC", "WHEELUPMOUSE", "WHEELDOWNMOUSE"} and event.value != "RELEASE":
            return self.discard("Move cancelled; document unchanged")
        if event.type in BUTTONS and event.value == "PRESS":
            self.held.add(event.type)
            if event.ctrl and event.shift:
                return self.discard("Move cancelled by marking-menu chord")
            if self.keyboard:
                if event.type == "RIGHTMOUSE":
                    return self.discard("Keyboard move cancelled")
                if event.type != "LEFTMOUSE":
                    return self.discard("Keyboard move cancelled for navigation")
            elif event.type != self.button:
                return self.discard("Move cancelled by another mouse button")
        if self.keyboard and event.value == "PRESS":
            if event.type in {"X", "Y", "Z"}:
                self.constraint = (
                    {"X": "YZ", "Y": "XZ", "Z": "XY"}[event.type] if event.shift else event.type
                )
                self.dirty = True
            if event.type in {"RET", "NUMPAD_ENTER"}:
                return self.commit(context)
        if event.type == "MOUSEMOVE":
            self.current = self.point(event)
            if (self.current[0] - self.start[0]) ** 2 + (
                self.current[1] - self.start[1]
            ) ** 2 >= 16:
                self.moved = True
            self.dirty = self.moved
        if event.type in BUTTONS and event.value == "RELEASE":
            self.held.discard(event.type)
            confirms = (self.keyboard and event.type == "LEFTMOUSE") or (
                not self.keyboard and event.type == self.button
            )
            if confirms:
                self.current = self.point(event)
                self.moved = (
                    self.moved
                    or (self.current[0] - self.start[0]) ** 2
                    + (self.current[1] - self.start[1]) ** 2
                    >= 16
                )
                if not self.moved or self.held:
                    return self.discard("No move or multiple buttons; document unchanged")
                return self.commit(context)
        if (
            event.type == "TIMER"
            and self.dirty
            and time.perf_counter() - self.last_preview >= 1 / 60
        ):
            self.preview(context)
        return {"RUNNING_MODAL"}


class NURBS_M21_OT_move_drag(bpy.types.Operator):
    bl_idname = "nurbs_m21.move_drag"
    bl_label = "Move selected CVs"
    bl_options = {"REGISTER", "UNDO", "BLOCKING"}
    if TYPE_CHECKING:
        profile: str
        _drag: Drag | None
    else:
        profile: StringProperty(default="MOUSE")
    _drag = None

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return ready(context)

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        global _state
        try:
            if self.profile not in {"MOUSE", "KEYBOARD"}:
                raise ValueError("Unknown Move profile")
            if self.profile == "MOUSE" and event.type not in BUTTONS:
                return {"CANCELLED"}
            self._drag = Drag(context, event, self.profile == "KEYBOARD")
            _state = self._drag
            self._drag.detach = lambda: setattr(self, "_drag", None)
            self._drag.timer = context.window_manager.event_timer_add(
                1 / 60, window=self._drag.owner.window
            )
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        except Exception as exc:
            if self._drag:
                self._drag.close(str(exc))
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def modal(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        state = self._drag
        if state is None:
            return {"CANCELLED"}
        try:
            return state.step(context, event)
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            if not state.closed and not state.draining:
                state.owner.session.reject_preview(str(exc))
            result = state.discard(str(exc)) if not state.closed else {"CANCELLED"}
            self.report({"WARNING"}, str(exc))
            return result
        except Exception as exc:
            state.close("Move cancelled: " + str(exc))
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def cancel(self, context: bpy.types.Context) -> None:
        if self._drag:
            self._drag.close()


def draw(layout: bpy.types.UILayout, context: bpy.types.Context) -> None:
    layout.label(text="CV Move | L/M/R drag = X/Y/Z")
    layout.label(text="G: view plane | X/Y/Z: axis")
    layout.label(text="Shift-X/Y/Z: complementary plane")
    layout.label(text="Mouse axis is latched until release")
    layout.label(text="Esc: cancel drag | idle: return to Pick")
    if _state and not _state.draining:
        layout.label(text="Constraint: " + _state.constraint)
        if _state.owner.session.delta_mm:
            for axis, value in zip("XYZ", _state.owner.session.delta_mm):
                layout.label(text=f"Delta {axis} mm: {value!r}")
        if not _state.owner.session.valid:
            layout.label(text="STALE PREVIEW", icon="ERROR")
            layout.label(text="Release will not commit")
            from textwrap import wrap

            for error_line in wrap(_state.owner.session.error, width=42):
                layout.label(text=error_line)
    elif _status:
        layout.label(text=_status)
    row = layout.row()
    row.enabled = not busy()
    row.operator("nurbs_m21.move_pick")
    if not busy():
        cv_numeric.draw(layout, context)


def owns_draw(context: bpy.types.Context) -> bool:
    return (
        _state is not None
        and not _state.closed
        and not _state.draining
        and context.window == _state.owner.window
        and context.area == _state.owner.area
        and context.scene == _state.owner.scene
        and armed(context)
    )


@persistent
def invalidate(_unused: object) -> None:
    if _state:
        _state.close()


CLASSES = (NURBS_M21_OT_move_activate, NURBS_M21_OT_move_pick, NURBS_M21_OT_move_drag)


def register(blocked: list[str]) -> None:
    global _tool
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
    maps.extend(
        ("nurbs_m21.move_drag", {"type": button, "value": "PRESS"}, {}) for button in BUTTONS
    )
    maps.extend(
        (
            (
                "nurbs_m21.move_drag",
                {"type": "G", "value": "PRESS"},
                {"properties": [("profile", "KEYBOARD")]},
            ),
            ("nurbs_m21.move_pick", {"type": "ESC", "value": "PRESS"}, {}),
        )
    )
    _tool = type(
        "NURBS_M21_WT_cv_move",
        (bpy.types.WorkSpaceTool,),
        {
            "bl_space_type": "VIEW_3D",
            "bl_context_mode": "OBJECT",
            "bl_idname": cv_view.MOVE_TOOL_ID,
            "bl_label": "NURBS CV Move",
            "bl_description": "Selected CV mouse XYZ / keyboard constraints; Rust f64 mm",
            "bl_icon": "ops.transform.translate",
            "bl_keymap": tuple(maps),
        },
    )
    registered = []
    try:
        for cls in CLASSES:
            bpy.utils.register_class(cls)
            registered.append(cls)
        bpy.utils.register_tool(_tool, after={cv_view.TOOL_ID}, separator=True)
        for handlers in (
            bpy.app.handlers.load_pre,
            bpy.app.handlers.save_pre,
            bpy.app.handlers.undo_pre,
            bpy.app.handlers.redo_pre,
        ):
            handlers.append(invalidate)
    except Exception:
        for cls in reversed(registered):
            bpy.utils.unregister_class(cls)
        _tool = None
        raise


def unregister() -> None:
    global _tool
    invalidate(None)
    for handlers in (
        bpy.app.handlers.load_pre,
        bpy.app.handlers.save_pre,
        bpy.app.handlers.undo_pre,
        bpy.app.handlers.redo_pre,
    ):
        if invalidate in handlers:
            handlers.remove(invalidate)
    if _tool:
        bpy.utils.unregister_tool(_tool)
        _tool = None
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
