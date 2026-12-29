# SPDX-License-Identifier: GPL-3.0-or-later
"""What differs between Windows and macOS: the native core's file and the key of undo and paste."""
import sys


def native_name():
    """The file name of the Rust core for this computer's system."""
    return "surfcore_py.pyd" if sys.platform == "win32" else "surfcore_py.abi3.so"


def exchange():
    """Is this package Surfcore Exchange (import / export only, no palette)?"""
    return __package__.endswith("surfcore_exchange")


def exchange_steps_aside():
    """Surfcore Surfacing starts: the panels and commands both add-ons have are its own from now on."""
    other = sys.modules.get(__package__.rpartition(".")[0] + ".surfcore_exchange")
    if other is not None and hasattr(other, "extras"):
        other.extras.unregister()


def package_name():
    """How the name of the package for this system ends."""
    return {"win32": "windows-x64", "darwin": "macos-arm64 (Macs with Apple silicon)"}.get(sys.platform, "your system")


def command(event):
    """The key of undo, copy and paste is held: Ctrl, on a Mac also Cmd. (Snapping and picking stay on Ctrl there, as in Blender.)"""
    return bool(event.ctrl or sys.platform == "darwin" and event.oskey)
