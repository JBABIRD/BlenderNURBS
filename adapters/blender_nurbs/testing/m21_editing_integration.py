# SPDX-License-Identifier: GPL-3.0-or-later
"""New native wheel / unchanged M1 publication in disposable Blender processes."""

import importlib
import json
import runpy
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-p2"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(OUT / "extracted"), str(ROOT / "adapters")]
native = importlib.import_module("nurbs_native")
assert str(OUT / "extracted") in native.__file__
adapter = importlib.import_module("blender_nurbs")
adapter.register()
functions = runpy.run_path(str(ROOT / "adapters/blender_nurbs/testing/integration.py"))
phase = sys.argv[sys.argv.index("--") + 1]


def inventory():
    return functions["inventory"](bpy.context.scene)


candidate_bytes = b""
expected_payload = ""


class TEST_OT_publish(bpy.types.Operator):
    bl_idname = "nurbs_m21_test.publish"
    bl_label = "Test private native candidate publication"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        adapter.sync_document(
            context.scene,
            native.Document.from_bytes(candidate_bytes),
            expected_payload=expected_payload,
        )
        return {"FINISHED"}


def create():
    global candidate_bytes, expected_payload
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    before = inventory()
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message="Editing test baseline")
    bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE")
    base_bytes = adapter.document(scene).to_bytes()
    expected_payload = scene[adapter.PAYLOAD]
    base = native.CvEditBase(base_bytes, [("line", 0)], ("line", 0))
    draft = base.text(["6000.001", None, None], [True, False, False], absolute=True)
    assert adapter.document(scene).to_bytes() == base_bytes
    candidate_bytes = draft.prepare(base_bytes)
    candidate = native.Document.from_bytes(candidate_bytes)
    assert candidate.get("line").curve.points_mm[0][0] == 6000.001
    assert candidate.revision == native.Document.from_bytes(base_bytes).revision + 1
    for _, curve in draft.replacements:
        adapter.sampled_spans(curve)
    original = adapter._display_curve

    def fail(*args, **kwargs):
        raise RuntimeError("injected native-edit display staging failure")

    adapter._display_curve = fail
    try:
        try:
            adapter.sync_document(scene, candidate, expected_payload=expected_payload)
        except RuntimeError as error:
            assert "injected" in str(error)
        else:
            raise AssertionError("staging failure not detected")
    finally:
        adapter._display_curve = original
    assert scene[adapter.PAYLOAD] == expected_payload
    assert inventory() == before
    try:
        adapter.sync_document(scene, candidate, expected_payload="stale envelope")
    except ValueError:
        pass
    else:
        raise AssertionError("stale scene envelope accepted")
    assert adapter.document(scene).to_bytes() == base_bytes
    bpy.utils.register_class(TEST_OT_publish)
    assert bpy.ops.nurbs_m21_test.publish("EXEC_DEFAULT", True) == {"FINISHED"}
    assert adapter.document(bpy.context.scene).to_bytes() == candidate_bytes
    assert bpy.ops.ed.undo() == {"FINISHED"}
    assert adapter.document(bpy.context.scene).to_bytes() == base_bytes
    assert bpy.ops.ed.redo() == {"FINISHED"}
    assert adapter.document(bpy.context.scene).to_bytes() == candidate_bytes
    assert inventory() == before
    (OUT / "native-expected.bin").write_bytes(candidate_bytes)
    (OUT / "native-inventory.json").write_text(json.dumps(before))
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "native-edited.blend"), check_existing=False)
    return {
        "status": "pass",
        "checks": [
            "private draft",
            "6000.001 mm",
            "Rust sampling",
            "staging rollback",
            "scene stale guard",
            "one undo/redo exact bytes",
            "unrelated preserved",
            "save",
        ],
    }


def reopen():
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "native-edited.blend"))
    assert (
        adapter.document(bpy.context.scene).to_bytes() == (OUT / "native-expected.bin").read_bytes()
    )
    assert inventory() == json.loads((OUT / "native-inventory.json").read_text())
    adapter.sync_document(bpy.context.scene, adapter.document(bpy.context.scene))
    assert (
        adapter.document(bpy.context.scene).to_bytes() == (OUT / "native-expected.bin").read_bytes()
    )
    return {
        "status": "pass",
        "checks": ["fresh-process reopen exact bytes", "refresh", "unrelated preserved"],
    }


if phase.startswith("m1-"):
    test = functions[phase.removeprefix("m1-")]
    run = OUT / "m1-regression"
    run.mkdir(exist_ok=True)
    test.__globals__["RUN"] = run
    report = test()
else:
    report = {"create": create, "reopen": reopen}[phase]()
report.update(blender=bpy.app.version_string, native_path=native.__file__, phase=phase)
(OUT / (phase + ".json")).write_text(json.dumps(report, indent=2))
assert report["status"] == "pass"
print("PASS", phase)
