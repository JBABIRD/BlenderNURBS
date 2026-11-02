# SPDX-License-Identifier: GPL-3.0-or-later
"""Fresh-process numeric publication persistence and transient-state exclusion."""

import importlib
import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-numeric/gui"
sys.path[:0] = [str(ROOT / "artifacts/m2.1-p2/extracted"), str(ROOT / "adapters")]
native = importlib.import_module("nurbs_native")
adapter = importlib.import_module("blender_nurbs")
num = importlib.import_module("blender_nurbs.cv_numeric")
adapter.register()
bpy.ops.wm.open_mainfile(filepath=str(OUT / "committed-only.blend"))
assert adapter.document(bpy.context.scene).to_bytes() == (OUT / "expected.bin").read_bytes()
assert adapter.document(bpy.context.scene).get("line").curve.points_mm[0][0] == 6000.001
assert not num.active()
p = num.settings(bpy.context)
assert (p.x_mm, p.y_mm, p.z_mm) == ("", "", "")
unrelated = [
    (o.name, [list(r) for r in o.matrix_world], o.select_get(), o.hide_get())
    for o in bpy.context.scene.objects
    if adapter.OWNER not in o
]
assert json.loads(json.dumps(unrelated)) == json.loads((OUT / "unrelated.json").read_text())
(OUT / "reopen.json").write_text(
    json.dumps(
        {
            "status": "pass",
            "blender": bpy.app.version_string,
            "checks": [
                "committed bytes exact",
                "6000.001 mm",
                "unrelated preserved",
                "no session or numeric fields serialized",
            ],
        },
        indent=2,
    )
)
adapter.unregister()
print("PASS numeric save/reopen and transient property exclusion")
