# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable background Blender runner. No registration, save or scene edits."""

import json
import runpy
import sys
from pathlib import Path

import bpy

root = Path(__file__).resolve().parents[3]
run_dir = root / "artifacts/m1-completion"
before = sorted((obj.name, obj.type, tuple(obj.location)) for obj in bpy.context.scene.objects)
old_argv = sys.argv[:]
try:
    sys.argv = [str(root / "tools/test_kernel.py"), str(run_dir)]
    runpy.run_path(str(root / "tools/test_kernel.py"), run_name="__main__")
finally:
    sys.argv = old_argv
after = sorted((obj.name, obj.type, tuple(obj.location)) for obj in bpy.context.scene.objects)
assert before == after
report = dict(
    status="pass",
    blender=bpy.app.version_string,
    python=sys.version,
    scene_metadata_preserved=True,
    before=before,
    after=after,
    environment="disposable --background --factory-startup",
)
(run_dir / "blender-numerical-smoke.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
