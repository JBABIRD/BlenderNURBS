# SPDX-License-Identifier: GPL-3.0-or-later
"""Run dev/smoke_test.py in a millimetre scene (Unit Scale 0.001) and restore the unit scale."""
import os

import bpy

_sc = bpy.context.scene
_old = _sc.unit_settings.scale_length
_sc.unit_settings.scale_length = 0.001
try:
    _src = open(os.path.join(os.environ.get("SC_TREE") or os.path.join(os.path.expanduser("~"), "Documents", "surfcore"), "dev", "smoke_test.py"), encoding="utf-8").read()
    exec(compile(_src, "smoke_test.py", "exec"), {"__name__": "__smoke__", "SMOKE_ONLY": globals().get("SMOKE_ONLY") or []})
finally:
    _sc.unit_settings.scale_length = _old
    print("unit scale restored", _sc.unit_settings.scale_length)
