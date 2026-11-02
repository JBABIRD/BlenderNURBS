# SPDX-License-Identifier: GPL-3.0-or-later
"""Run unchanged M1 integration fixtures with M2 registered; separate evidence folder."""

import importlib
import json
import runpy
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-p1/m1-regression"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [
    str(ROOT / "artifacts/prototype-0.1/native-build/extracted"),
    str(ROOT / "adapters"),
    str(ROOT / "tests"),
]
adapter = importlib.import_module("blender_nurbs")
adapter.register()
phase = sys.argv[sys.argv.index("--") + 1]
functions = runpy.run_path(str(ROOT / "adapters/blender_nurbs/testing/integration.py"))
test = functions[phase]
test.__globals__["RUN"] = OUT
report = test()
report.update(blender=bpy.app.version_string, python=sys.version, phase=phase)
(OUT / (phase + ".json")).write_text(json.dumps(report, indent=2))
print(json.dumps({k: v for k, v in report.items() if k not in ("before", "after")}, indent=2))
assert report["status"] == "pass"
