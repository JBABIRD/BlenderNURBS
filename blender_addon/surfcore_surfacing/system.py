# SPDX-License-Identifier: GPL-3.0-or-later
"""What differs between Windows and macOS: the native core's file and the key of undo and paste."""
import sys


def native_name():
    """The file name of the Rust core for this computer's system."""
    return "surfcore_py.pyd" if sys.platform == "win32" else "surfcore_py.abi3.so"


def package_name():
    """How the name of the package for this system ends."""
    return {"win32": "windows-x64", "darwin": "macos-arm64 (Macs with Apple silicon)"}.get(sys.platform, "your system")


def command(event):
    """The key of undo, copy and paste is held: Ctrl, on a Mac also Cmd. (Snapping and picking stay on Ctrl there, as in Blender.)"""
    return bool(event.ctrl or sys.platform == "darwin" and event.oskey)
