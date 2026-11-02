# SPDX-License-Identifier: GPL-3.0-or-later
"""Public GPU/modal release-to-close menus, with one short-lived input owner."""

import time

import blf
import bpy
import gpu
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader

from .menu_state import BUTTONS, MenuState, Outcome
from .tool_registry import ENTRIES, MENUS

_ACTIVE: "Session | None" = None
DIRECTIONS = (
    (-1, 0),
    (1, 0),
    (0, -1),
    (0, 1),
    (-0.707, 0.707),
    (0.707, 0.707),
    (-0.707, -0.707),
    (0.707, -0.707),
)


class Session:
    def __init__(self, root: str) -> None:
        self.root = root
        self.ids = next(ids for title, ids in MENUS if title == root)
        self.entries = {e.id: e for e in ENTRIES}
        self.enabled = frozenset(id for id in self.ids if self.entries[id].command)
        self.handle: object | None = None
        self.timer: bpy.types.Timer | None = None
        self.window: bpy.types.Window | None = None
        self.area: bpy.types.Area | None = None
        self.region: bpy.types.Region | None = None
        self.scene: bpy.types.Scene | None = None
        self.manager: bpy.types.WindowManager | None = None
        self.state: MenuState | None = None
        self.hovered: str | None = None
        self.rects: list[tuple[str, float, float, float, float]] = []
        self.center = (0.0, 0.0)
        self.requested = (0.0, 0.0)
        self.scale = 1.0
        self.bounds = (0, 0, 0, 0)
        self.deadline: float | None = None
        self.closed = False
        self.failure = ""
        self.shader: gpu.types.GPUShader | None = None

    def invoke(
        self, operator: bpy.types.Operator, context: bpy.types.Context, event: bpy.types.Event
    ) -> set[str]:
        global _ACTIVE
        if _ACTIVE is not None:
            operator.report({"WARNING"}, "Finish the open NURBS menu first")
            return {"CANCELLED"}
        self.window, self.area, self.region = context.window, context.area, context.region
        self.scene, self.manager = context.scene, context.window_manager
        if self.window is None or self.area is None or self.region is None:
            return {"CANCELLED"}
        self.scale = context.preferences.system.ui_scale
        self.bounds = self.viewport_bounds()
        left, bottom, right, top = self.bounds
        if right - left < 490 * self.scale or top - bottom < 450 * self.scale:
            operator.report({"WARNING"}, "Viewport too small for marking menu; use Palette")
            return {"CANCELLED"}
        self.requested = (float(event.mouse_region_x), float(event.mouse_region_y))
        margin_x, margin_y = 242 * self.scale, 220 * self.scale
        self.center = (
            min(max(self.requested[0], left + margin_x), right - margin_x),
            min(max(self.requested[1], bottom + margin_y), top - margin_y),
        )
        radius, width, height = 150 * self.scale, 166 * self.scale, 30 * self.scale
        for id, (dx, dy) in zip(self.ids, DIRECTIONS):
            x, y = self.center[0] + dx * radius, self.center[1] + dy * radius
            self.rects.append((id, x - width / 2, y - height / 2, x + width / 2, y + height / 2))
        self.state = MenuState(event.type)
        try:
            self.shader = gpu.shader.from_builtin("UNIFORM_COLOR")
            self.handle = bpy.types.SpaceView3D.draw_handler_add(
                self.draw, (), "WINDOW", "POST_PIXEL"
            )
            self.timer = self.manager.event_timer_add(0.05, window=self.window)
            self.manager.modal_handler_add(operator)
            _ACTIVE = self
            self.area.tag_redraw()
        except Exception:
            self.close()
            raise
        return {"RUNNING_MODAL"}

    def close(self) -> None:
        global _ACTIVE
        if self.closed:
            return
        self.closed = True
        if self.handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
            self.handle = None
        if self.timer is not None and self.manager is not None:
            self.manager.event_timer_remove(self.timer)
            self.timer = None
        if _ACTIVE is self:
            _ACTIVE = None
        if self.area is not None:
            try:
                self.area.tag_redraw()
            except ReferenceError:
                pass
        self.shader = None

    def viewport_bounds(self) -> tuple[int, int, int, int]:
        assert self.region is not None and self.area is not None
        left, right = 0, self.region.width
        for region in self.area.regions:
            if region.type == "UI" and region.width > 1:
                right = min(right, region.x - self.region.x)
            if region.type == "TOOLS" and region.width > 1:
                left = max(left, region.x + region.width - self.region.x)
        return (left, 0, right, self.region.height)

    def hit(self, x: float, y: float) -> str | None:
        return next(
            (
                id
                for id, left, bottom, right, top in self.rects
                if left <= x <= right and bottom <= y <= top
            ),
            None,
        )

    def modal(self, context: bpy.types.Context, event: bpy.types.Event) -> Outcome:
        if self.closed or self.state is None:
            return Outcome(False, True)
        if self.failure:
            self.close()
            return self.state.cancel(force=True)
        valid = (
            context.window == self.window
            and context.area == self.area
            and context.region == self.region
            and context.scene == self.scene
            and context.mode == "OBJECT"
            and self.viewport_bounds() == self.bounds
            and context.preferences.system.ui_scale == self.scale
        )
        if not valid or event.type == "WINDOW_DEACTIVATE":
            outcome = self.state.cancel(force=True)
        elif event.alt or event.oskey:
            outcome = self.state.cancel()
        else:
            assert self.region is not None
            x, y = event.mouse_x - self.region.x, event.mouse_y - self.region.y
            if event.type != "TIMER" and not (
                self.bounds[0] <= x < self.bounds[2] and self.bounds[1] <= y < self.bounds[3]
            ):
                outcome = self.state.cancel()
            elif event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
                outcome = self.state.cancel()
            else:
                if event.type == "MOUSEMOVE" or event.type in BUTTONS:
                    self.hovered = self.hit(x, y)
                if event.type == "TAB" and event.value == "PRESS":
                    index = (
                        self.ids.index(self.hovered)
                        if self.hovered is not None and self.hovered in self.ids
                        else -1
                    )
                    self.hovered = self.ids[(index + 1) % len(self.ids)]
                outcome = (
                    Outcome(self.state.visible, False)
                    if event.type == "TIMER"
                    else self.state.step(
                        event.type, event.value, event.ctrl, event.shift, self.hovered, self.enabled
                    )
                )
        if not outcome.visible:
            if self.deadline is None:
                self.deadline = time.monotonic() + 0.5
                if self.handle is not None:
                    bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
                    self.handle = None
            if not outcome.done and time.monotonic() >= self.deadline:
                outcome = self.state.cancel(force=True)
        if outcome.done:
            self.close()
        elif self.area is not None:
            self.area.tag_redraw()
        return outcome

    def draw(self) -> None:
        context = bpy.context
        if self.closed or self.state is None or not self.state.visible or self.shader is None:
            return
        if (
            context.area != self.area
            or context.region != self.region
            or context.window != self.window
        ):
            return
        depth, blend = gpu.state.depth_test_get(), gpu.state.blend_get()
        try:
            gpu.state.depth_test_set("NONE")
            gpu.state.blend_set("ALPHA")
            for id, left, bottom, right, top in self.rects:
                enabled, hover = id in self.enabled, id == self.hovered
                color = (0.16, 0.35, 0.5, 0.98) if hover and enabled else (0.08, 0.09, 0.11, 0.97)
                self.shader.bind()
                self.shader.uniform_float("color", color)
                points = [
                    (left, bottom, 0),
                    (right, bottom, 0),
                    (right, top, 0),
                    (left, bottom, 0),
                    (right, top, 0),
                    (left, top, 0),
                ]
                batch_for_shader(self.shader, "TRIS", {"pos": points}).draw(self.shader)
                blf.size(0, 13 * self.scale)
                blf.color(0, *((0.95, 0.95, 0.95, 1) if enabled else (0.48, 0.49, 0.51, 1)))
                blf.position(0, left + 8 * self.scale, bottom + 9 * self.scale, 0)
                blf.draw(0, self.entries[id].label)
            self.text("NURBS " + self.root, self.center[0], self.center[1], 15, centered=True)
            footer = (
                self.entries[self.hovered].reason if self.hovered else ""
            ) or "Release Ctrl or Shift to close"
            self.text(
                footer, self.center[0] - 150 * self.scale, self.center[1] - 200 * self.scale, 12
            )
            if self.requested != self.center:
                self.text(
                    "Menu moved to fit viewport",
                    self.center[0] - 110 * self.scale,
                    self.center[1] + 195 * self.scale,
                    12,
                )
        except (RuntimeError, ValueError, TypeError) as exc:
            self.failure = "Menu renderer failed: " + str(exc)
        finally:
            gpu.state.depth_test_set(depth)
            gpu.state.blend_set(blend)

    def text(self, text: str, x: float, y: float, size: int, centered: bool = False) -> None:
        blf.size(0, size * self.scale)
        blf.color(0, 0.95, 0.95, 0.95, 1)
        if centered:
            x -= blf.dimensions(0, text)[0] / 2
        blf.position(0, x, y, 0)
        blf.draw(0, text)


@persistent
def cancel_on_load(_unused: object) -> None:
    if _ACTIVE is not None:
        _ACTIVE.close()


def register() -> None:
    if cancel_on_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(cancel_on_load)


def unregister() -> None:
    if _ACTIVE is not None:
        _ACTIVE.close()
    if cancel_on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(cancel_on_load)
