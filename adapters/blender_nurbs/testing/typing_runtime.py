# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise first-party declaration contracts against real Blender and PyO3."""

import ast
import importlib
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/tooling-repair"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "artifacts/acceptance/corrected/extracted"), str(ROOT / "adapters")]
native = importlib.import_module("nurbs_native")
adapter = importlib.import_module("blender_nurbs")

curve = native.Curve(1, [[0, 0, 0], [1000, 0, 0]], [1, 1], [0, 0, 1, 1])
doc = native.Document("typing_contract")
transaction = doc.begin()
transaction.put("curve", curve)
committed = transaction.commit(doc)
instances = {
    "Curve": curve,
    "Jet": curve.evaluate(0.5),
    "Document": committed,
    "Transaction": committed.begin(),
    "Entity": committed.get("curve"),
    "EndpointDiagnostic": native.endpoint_diagnostic(curve, curve),
}
checked = []
for node in ast.parse((ROOT / "typing_stubs/nurbs_native.pyi").read_text()).body:
    if isinstance(node, ast.ClassDef) and node.name in instances:
        instance = instances[node.name]
        for member in node.body:
            if isinstance(member, ast.FunctionDef) and member.name != "__init__":
                assert hasattr(instance, member.name), (node.name, member.name)
                checked.append(f"{node.name}.{member.name}")
assert isinstance(curve.to_bytes(), bytes)
assert isinstance(curve.points_mm, list) and isinstance(curve.points_mm[0], list)
assert isinstance(committed.entities, list)
assert isinstance(committed.get("curve").curve, native.Curve)
assert isinstance(curve.domain, tuple)
assert isinstance(curve.evaluate(0.5).position_mm, list)
assert curve.evaluate(0.5, order=0).first is None
assert native.Document.from_bytes(committed.to_bytes()).to_bytes() == committed.to_bytes()
assert native.Curve.from_bytes(curve.to_bytes()).to_bytes() == curve.to_bytes()

adapter.register()
try:
    # Confirms TYPE_CHECKING typing did not suppress the real RNA property.
    prop = bpy.ops.nurbs_m1.create_fixture.get_rna_type().properties.get("kind")
    assert prop is not None and prop.type == "ENUM"
    assert {item.identifier for item in prop.enum_items} == {"LINE", "ARC", "NONPLANAR", "REPEATED"}
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    before_objects = sorted(obj.name for obj in scene.objects)
    assert adapter.scene_scale(scene) == float(scene.unit_settings.scale_length)
    assert list(Matrix.Identity(4) @ Vector((1, 2, 3))) == [1, 2, 3]
    assert isinstance(bpy.data.collections.get("Collection"), bpy.types.Collection)
    assert isinstance(bpy.data.objects.get("Cube"), bpy.types.Object)
    assert adapter._optional_text(scene, "absent") is None
    scene["nurbs_m1_scale_m"] = "invalid"
    try:
        adapter._optional_scale(scene)
    except native.InvalidGeometryError:
        pass
    else:
        raise AssertionError("Unchecked dynamic scale metadata")
    scene.pop("nurbs_m1_scale_m")
    assert sorted(obj.name for obj in scene.objects) == before_objects
finally:
    adapter.unregister()

report = dict(
    status="pass",
    blender=bpy.app.version_string,
    python=sys.version,
    native_members=checked,
    rna_enum_verified=True,
    scene_objects_preserved=True,
)
(OUT / "typing-runtime.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
