# SPDX-License-Identifier: GPL-3.0-or-later
"""New native Move wheel with frozen M1 and lifecycle/persistence fixtures."""

import importlib
import json
import runpy
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-move"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(OUT / "native/extracted"), str(ROOT / "adapters")]
native = importlib.import_module("nurbs_native")
assert "m2.1-move" in native.__file__
phase = sys.argv[sys.argv.index("--") + 1]
if phase == "foundation":
    source = ROOT / "adapters/blender_nurbs/testing/m2_foundation.py"
    code = source.read_text().replace(
        'RUN = ROOT / "artifacts/m2.0"', 'RUN = ROOT / "artifacts/m2.1-move/foundation"'
    )
    exec(compile(code, str(source), "exec"), {"__file__": str(source)})
else:
    adapter = importlib.import_module("blender_nurbs")
    adapter.register()
    functions = runpy.run_path(str(ROOT / "adapters/blender_nurbs/testing/integration.py"))
    if phase in {"create", "reopen"}:
        test = functions[phase]
        run = OUT / "m1-regression"
        run.mkdir(exist_ok=True)
        test.__globals__["RUN"] = run
        report = test()
    else:
        gui = OUT / "gui"
        final = phase == "move-reopen"
        name = "edited-move" if final else "committed-only"
        bpy.ops.wm.open_mainfile(filepath=str(gui / (name + ".blend")))
        expected = (gui / ("edited-move.bin" if final else "expected.bin")).read_bytes()
        assert adapter.document(bpy.context.scene).to_bytes() == expected
        before = json.loads((gui / "unrelated.json").read_text())
        actual = [
            (o.name, [list(row) for row in o.matrix_world], o.select_get(), o.hide_get())
            for o in bpy.context.scene.objects
            if adapter.OWNER not in o
        ]
        assert json.loads(json.dumps(actual)) == before
        assert not importlib.import_module("blender_nurbs.cv_move").busy()
        assert not importlib.import_module("blender_nurbs.cv_numeric").active()
        adapter.sync_document(bpy.context.scene, adapter.document(bpy.context.scene))
        assert adapter.document(bpy.context.scene).to_bytes() == expected
        report = {
            "status": "pass",
            "checks": ["exact bytes", "no private session", "unrelated preserved", "refresh"],
        }
    report.update(blender=bpy.app.version_string, native_path=native.__file__, phase=phase)
    (OUT / (phase + ".json")).write_text(json.dumps(report, indent=2))
    assert report["status"] == "pass"
    adapter.unregister()
    print("PASS", phase)
