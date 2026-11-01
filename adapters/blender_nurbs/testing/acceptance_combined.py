# SPDX-License-Identifier: GPL-3.0-or-later
"""Corrected native wheel + corrected adapter, only in disposable factory Blender."""

import importlib
import json
import runpy
import sys
import unittest
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/acceptance/corrected/blender-combined"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [
    str(ROOT / "artifacts/acceptance/corrected/extracted"),
    str(ROOT / "adapters"),
    str(ROOT / "tests"),
]
native = importlib.import_module("nurbs_native")
adapter = importlib.import_module("blender_nurbs")

assert "acceptance/corrected" in Path(native.__file__).as_posix()
phase = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "create"
adapter.register()
if phase == "create":
    test_curves = importlib.import_module("test_curves")
    test_m1 = importlib.import_module("test_m1")
    suite = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromModule(m) for m in (test_curves, test_m1)
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Corrected numerical tests failed inside Blender")
functions = runpy.run_path(str(ROOT / "adapters/blender_nurbs/testing/integration.py"))
test = functions["create" if phase == "create" else "reopen"]
test.__globals__["RUN"] = OUT
report = test()
report.update(
    native_module=native.__file__, blender=bpy.app.version_string, python=sys.version, phase=phase
)
(OUT / (phase + ".json")).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({k: v for k, v in report.items() if k not in ("before", "after")}, indent=2))
