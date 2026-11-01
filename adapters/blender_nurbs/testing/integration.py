# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable Blender integration/persistence tests; never connects to live Blender."""

import hashlib
import importlib
import json
import math
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "artifacts/m1-completion"
sys.path[:0] = [str(RUN / "extracted"), str(ROOT / "adapters")]
adapter = importlib.import_module("blender_nurbs")


def inventory(scene):
    result = {}
    for obj in scene.objects:
        if adapter.OWNER in obj:
            continue
        result[obj.name] = dict(
            type=obj.type,
            matrix=[list(row) for row in obj.matrix_world],
            selected=obj.select_get(),
            hidden=obj.hide_get(),
            hide_viewport=obj.hide_viewport,
            hide_render=obj.hide_render,
            collections=sorted(c.name for c in obj.users_collection),
            materials=[
                slot.material.name if slot.material else None for slot in obj.material_slots
            ],
        )
        if obj.type == "MESH":
            result[obj.name]["vertices"] = [list(v.co) for v in obj.data.vertices]
            result[obj.name]["edges"] = [list(e.vertices) for e in obj.data.edges]
            result[obj.name]["polygons"] = [list(p.vertices) for p in obj.data.polygons]
    active = bpy.context.view_layer.objects.active
    return dict(
        objects=result,
        active=active.name if active and adapter.OWNER not in active else "owned-cache",
    )


def assert_display(scene):
    doc = adapter.document(scene)
    collection = bpy.data.collections[scene[adapter.CACHE]]
    scale = adapter.scene_scale(scene, scene.get("nurbs_m1_scale_m"))
    errors = []
    chord_errors = []
    for entity in doc.entities:
        obj = next(
            o
            for o in collection.objects
            if o.get("entity_id") == entity.id and o.get("cache_kind") == "curve"
        )
        assert obj["entity_revision"] == str(entity.revision)
        strips = adapter.sampled_spans(entity.curve)
        assert len(strips) == len(obj.data.splines)
        for strip, spline in zip(strips, obj.data.splines):
            for (_, _, canonical), point in zip(strip, spline.points):
                errors.append(math.dist(canonical, [point.co[i] * 1000 * scale for i in range(3)]))
            for i in range(len(strip) - 1):
                a, b = strip[i], strip[i + 1]
                midpoint = entity.curve.evaluate((a[0] + b[0]) / 2, order=0).position_mm
                # Independent observed chord midpoint discrepancy, not a global bound.
                start = [spline.points[i].co[axis] * 1000 * scale for axis in range(3)]
                end = [spline.points[i + 1].co[axis] * 1000 * scale for axis in range(3)]
                direction = [y - x for x, y in zip(start, end)]
                squared = sum(x * x for x in direction)
                fraction = (
                    sum((x - y) * d for x, y, d in zip(midpoint, start, direction)) / squared
                    if squared
                    else 0
                )
                fraction = max(0, min(1, fraction))  # Bounded projection onto the display segment.
                chord_errors.append(
                    math.dist(midpoint, [x + fraction * d for x, d in zip(start, direction)])
                )
    return dict(
        max_display_vertex_error_mm=max(errors, default=0),
        max_observed_chord_midpoint_error_mm=max(chord_errors, default=0),
        samples=len(errors),
        method="128 segments per nonzero knot span; finite observations",
    )


def create():
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    before = inventory(scene)
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message="M1 baseline")
    assert bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE") == {"FINISHED"}
    line_bytes = adapter.document(scene).to_bytes()
    assert bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="ARC") == {"FINISHED"}
    arc_bytes = adapter.document(scene).to_bytes()
    assert bpy.ops.ed.undo() == {"FINISHED"}
    scene = bpy.context.scene
    assert adapter.document(scene).to_bytes() == line_bytes, (
        "undo did not restore exact native bytes"
    )
    assert_display(scene)
    assert bpy.ops.ed.redo() == {"FINISHED"}
    scene = bpy.context.scene
    assert adapter.document(scene).to_bytes() == arc_bytes, (
        "redo did not restore exact native bytes"
    )
    assert_display(scene)
    for kind in ("NONPLANAR", "REPEATED"):
        assert bpy.ops.nurbs_m1.create_fixture(kind=kind) == {"FINISHED"}
    assert inventory(scene) == before, "unrelated user fixture changed"
    payload = scene[adapter.PAYLOAD]
    current = adapter.document(scene)
    with current.begin() as tx:
        tx.put("cancelled", adapter.fixture_curve("LINE"))
        tx.rollback()
    assert scene[adapter.PAYLOAD] == payload

    # Force a late display failure: nothing can publish partially built data.
    old_collections = set(bpy.data.collections.keys())
    old_curves = set(bpy.data.curves.keys())
    old_function = adapter._display_curve
    calls = [0]

    def fail_on_second(*args, **kwargs):
        calls[0] += 1
        if calls[0] == 2:
            raise RuntimeError("injected staging failure")
        return old_function(*args, **kwargs)

    adapter._display_curve = fail_on_second
    try:
        try:
            adapter.sync_document(scene, current)
        except RuntimeError as error:
            assert "injected" in str(error)
        else:
            raise AssertionError("staging failure not detected")
    finally:
        adapter._display_curve = old_function
    assert scene[adapter.PAYLOAD] == payload
    assert set(bpy.data.collections.keys()) == old_collections
    assert set(bpy.data.curves.keys()) == old_curves
    assert inventory(scene) == before

    # A display edit must never become authoritative.
    obj = next(
        o for o in bpy.data.collections[scene[adapter.CACHE]].objects if o["cache_kind"] == "curve"
    )
    obj.data.splines[0].points[0].co.x += 123
    assert adapter.document(scene).to_bytes() == current.to_bytes()
    adapter.sync_document(scene, current)
    errors = [assert_display(scene)]
    # Preserve semantic selection/active state when replacing owned caches.
    cage = next(
        o for o in bpy.data.collections[scene[adapter.CACHE]].objects if o["cache_kind"] == "cage"
    )
    cage.select_set(True)
    role = (cage["entity_id"], cage["cache_kind"])
    bpy.context.view_layer.objects.active = cage
    adapter.sync_document(scene, current)
    active = bpy.context.view_layer.objects.active
    assert (active["entity_id"], active["cache_kind"]) == role and active.select_get()
    active.select_set(False)
    bpy.context.view_layer.objects.active = bpy.data.objects[before["active"]]
    # Refuse to replace a cache that has acquired an unrelated object.
    cache = bpy.data.collections[scene[adapter.CACHE]]
    unrelated = bpy.data.objects[before["active"]]
    cache.objects.link(unrelated)
    try:
        adapter.sync_document(scene, current)
    except ValueError:
        pass
    else:
        raise AssertionError("unrelated cache content was overwritten")
    cache.objects.unlink(unrelated)
    for system, scale in (("METRIC", 0.001), ("IMPERIAL", 0.3048), ("METRIC", 1.0)):
        scene.unit_settings.system = system
        scene.unit_settings.scale_length = scale
        bpy.context.view_layer.update()
        adapter.sync_document(scene, current)
        assert adapter.document(scene).to_bytes() == current.to_bytes()
        errors.append(
            dict(
                system=system,
                scale_length=scene.unit_settings.scale_length,
                **assert_display(scene),
            )
        )
    scene.unit_settings.system = "NONE"
    try:
        adapter.sync_document(scene, current)
    except ValueError:
        pass
    else:
        raise AssertionError("unitless scene scale was guessed")
    adapter.sync_document(scene, current, explicit_scale_m=0.001)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    adapter.sync_document(scene, current)
    assert adapter.source_points_to_mm([[1, 0, 0]], "m") == [[1000, 0, 0]]
    assert adapter.source_points_to_mm([[1, 0, 0]], "in") == [[25.4, 0, 0]]
    assert adapter.blender_points_to_mm(scene, [[1, 2, 3]], Matrix.Diagonal((2, 0.5, 1, 1))) == [
        [2000, 1000, 3000]
    ]
    assert inventory(scene) == before
    (RUN / "expected_document.bin").write_bytes(current.to_bytes())
    (RUN / "unrelated_inventory.json").write_text(json.dumps(before, sort_keys=True))
    bpy.ops.wm.save_as_mainfile(filepath=str(RUN / "fixture.blend"), check_existing=False)
    return dict(
        status="pass",
        checks=[
            "operator create",
            "native Blender undo/redo with operator undo enabled",
            "transaction cancel",
            "late failure rollback",
            "display edit isolation",
            "units",
            "unrelated preservation",
            "save",
        ],
        display=errors,
        document_sha256=hashlib.sha256(current.to_bytes()).hexdigest(),
        before=before,
        after=inventory(scene),
    )


def reopen():
    bpy.ops.wm.open_mainfile(filepath=str(RUN / "fixture.blend"))
    scene = bpy.context.scene
    expected = (RUN / "expected_document.bin").read_bytes()
    assert adapter.document(scene).to_bytes() == expected
    assert inventory(scene) == json.loads((RUN / "unrelated_inventory.json").read_text())
    display = assert_display(scene)
    payload = scene[adapter.PAYLOAD]
    for bad in (
        "{truncated",
        "null",
        "[]",
        json.dumps(dict(schema=99, length_unit="mm", sha256="invalid", data="")),
        json.dumps(dict(schema=0, length_unit="mm", sha256=[], data=5)),
    ):
        scene[adapter.PAYLOAD] = bad
        adapter.restore_display(None)
        assert scene[adapter.PAYLOAD] == bad, "unknown/corrupt data silently replaced"
        try:
            adapter.document(scene)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid/unknown document accepted")
    scene[adapter.PAYLOAD] = payload
    adapter.unregister()
    assert scene[adapter.PAYLOAD] == payload
    adapter.register()
    assert adapter.document(scene).to_bytes() == expected
    return dict(
        status="pass",
        checks=[
            "fresh-process reopen",
            "bit-exact document",
            "cache regenerated from Rust",
            "corrupt/unknown data preserved and rejected",
            "disable/enable",
        ],
        display=display,
        document_sha256=hashlib.sha256(expected).hexdigest(),
    )


if __name__ == "__main__":
    phase = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "create"
    adapter.register()
    try:
        result = create() if phase == "create" else reopen()
    except Exception:
        (RUN / f"integration-{phase}.json").write_text(
            json.dumps(dict(status="fail", traceback=traceback.format_exc()), indent=2)
        )
        raise
    result.update(blender=bpy.app.version_string, python=sys.version, unit="mm")
    (RUN / f"integration-{phase}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {key: value for key, value in result.items() if key not in ("before", "after")},
            indent=2,
        )
    )
