# SPDX-License-Identifier: GPL-3.0-or-later
"""Event traces for the approved release-to-close behavior, without Blender imports."""

import importlib.util
import sys
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / "adapters/blender_nurbs/menu_state.py"
spec = importlib.util.spec_from_file_location("m2_menu_state", path)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
State = module.MenuState
ENABLED = frozenset({"view.refresh"})
BUTTONS = ("LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE")


def feed(state, type, value="PRESS", ctrl=True, shift=True, hover="view.refresh", valid=True):
    return state.step(type, value, ctrl, shift, hover, ENABLED, valid)


@pytest.mark.parametrize("button", BUTTONS)
@pytest.mark.parametrize("first", ("modifier", "mouse"))
def test_release_orders_close_without_action(button, first):
    state = State(button)
    if first == "modifier":
        out = feed(state, "LEFT_CTRL", "RELEASE", ctrl=False)
        assert not out.visible and not out.done and out.action is None
        out = feed(state, button, "RELEASE", ctrl=False)
    else:
        out = feed(state, button, "RELEASE")
        assert out.visible and not out.done and out.action is None
        out = feed(state, "LEFT_SHIFT", "RELEASE", shift=False)
    assert out.done and out.action is None and not state.held


@pytest.mark.parametrize("button", BUTTONS)
def test_opening_release_never_dispatches_and_confirm_runs_once(button):
    for _ in range(100):
        state = State(button)
        assert feed(state, button, "RELEASE").action is None
        assert feed(state, "LEFTMOUSE").action is None
        out = feed(state, "LEFTMOUSE", "RELEASE")
        assert out.done and out.action == "view.refresh"
        for type, value in (("LEFTMOUSE", "RELEASE"), ("RET", "PRESS"), (button, "RELEASE")):
            assert feed(state, type, value).action is None


@pytest.mark.parametrize("button", BUTTONS)
def test_disabled_cancel_context_loss_and_drain(button):
    state = State(button)
    feed(state, button, "RELEASE")
    feed(state, "LEFTMOUSE", hover="transform.move")
    assert feed(state, "LEFTMOUSE", "RELEASE", hover="transform.move").action is None
    assert feed(state, "RET", hover="transform.move").action is None
    assert feed(state, "ESC").done
    state = State(button)
    assert feed(state, "WINDOW_DEACTIVATE").done
    assert not state.held
    state = State(button)
    assert feed(state, "TIMER", valid=False).done
    assert feed(state, button, "RELEASE").action is None


def test_cancel_during_confirmation_never_commits():
    state = State("RIGHTMOUSE")
    feed(state, "RIGHTMOUSE", "RELEASE")
    feed(state, "LEFTMOUSE")
    out = feed(state, "LEFT_SHIFT", "RELEASE", shift=False)
    assert not out.visible and not out.done
    out = feed(state, "LEFTMOUSE", "RELEASE", shift=False)
    assert out.done and out.action is None


def test_release_outside_item_does_not_leave_a_pending_command():
    state = State("LEFTMOUSE")
    feed(state, "LEFTMOUSE", "RELEASE")
    feed(state, "LEFTMOUSE")
    assert feed(state, "LEFTMOUSE", "RELEASE", hover=None).action is None
    assert state.pending is None
    assert feed(state, "LEFTMOUSE", "RELEASE").action is None


def test_keyboard_confirmation_requires_opening_release():
    state = State("MIDDLEMOUSE")
    assert feed(state, "RET").action is None
    feed(state, "MIDDLEMOUSE", "RELEASE")
    assert feed(state, "RET").action == "view.refresh"


@pytest.mark.parametrize("key", ("LEFT_CTRL", "RIGHT_CTRL", "LEFT_SHIFT", "RIGHT_SHIFT"))
def test_explicit_modifier_release_closes_even_if_event_flags_lag(key):
    state = State("LEFTMOUSE")
    out = feed(state, key, "RELEASE", ctrl=True, shift=True)
    assert not out.visible and out.action is None
    assert feed(state, "LEFTMOUSE", "RELEASE").done
