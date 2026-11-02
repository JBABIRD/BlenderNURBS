# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure event ownership for release-to-close M2.0 menus; no geometry or host APIs."""

from dataclasses import dataclass, field

BUTTONS = frozenset({"LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE"})


@dataclass(frozen=True)
class Outcome:
    visible: bool
    done: bool
    action: str | None = None


@dataclass
class MenuState:
    opening_button: str
    held: set[str] = field(init=False)
    initial_released: bool = False
    visible: bool = True
    terminal: bool = False
    pending: str | None = None

    def __post_init__(self) -> None:
        if self.opening_button not in BUTTONS:
            raise ValueError("Menu must own an actual mouse press")
        self.held = {self.opening_button}

    def cancel(self, force: bool = False) -> Outcome:
        self.visible = False
        self.pending = None
        if force:
            self.held.clear()
        self.terminal = not self.held
        return Outcome(False, self.terminal)

    def step(
        self,
        type: str,
        value: str,
        ctrl: bool,
        shift: bool,
        hovered: str | None,
        enabled: frozenset[str],
        valid: bool = True,
    ) -> Outcome:
        if self.terminal:
            return Outcome(False, True)
        if not valid or type == "WINDOW_DEACTIVATE":
            return self.cancel(force=True)
        if type in BUTTONS and value == "RELEASE":
            self.held.discard(type)
            if type == self.opening_button and not self.initial_released:
                self.initial_released = True
                self.pending = None
            elif type == "LEFTMOUSE":
                action = self.pending
                self.pending = None
                if (
                    action is not None
                    and action == hovered
                    and self.visible
                    and ctrl
                    and shift
                    and action in enabled
                    and not self.held
                ):
                    self.visible = False
                    self.terminal = True
                    return Outcome(False, True, action)
        if value == "RELEASE" and type in {"LEFT_CTRL", "RIGHT_CTRL", "LEFT_SHIFT", "RIGHT_SHIFT"}:
            return self.cancel()
        if not ctrl or not shift:
            return self.cancel()
        if not self.visible:
            if type in BUTTONS and value == "PRESS":
                self.held.add(type)
            self.terminal = not self.held
            return Outcome(False, self.terminal)
        if type == "ESC" and value == "PRESS":
            return self.cancel()
        if type in BUTTONS and value == "PRESS":
            self.held.add(type)
            if type == "LEFTMOUSE" and self.initial_released:
                self.pending = hovered if hovered in enabled else None
            elif type != self.opening_button:
                return self.cancel()
            elif self.initial_released:
                return self.cancel()
        if type in {"RET", "NUMPAD_ENTER"} and value == "PRESS":
            if self.initial_released and not self.held and hovered in enabled:
                self.visible = False
                self.terminal = True
                return Outcome(False, True, hovered)
        return Outcome(self.visible, False)
