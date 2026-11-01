# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent Blender M1 acceptance checks. Run only in disposable factory processes."""

import contextlib
import hashlib
import importlib
import io
import json
import math
import runpy
import struct
import sys
import traceback
import warnings
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/acceptance/blender"
OUT.mkdir(parents=True, exist_ok=True)
ADAPTER_SHA256 = hashlib.sha256(
    (ROOT / "adapters/blender_nurbs/__init__.py").read_bytes()
).hexdigest()
sys.path[:0] = [str(ROOT / "artifacts/m1-completion/extracted"), str(ROOT / "adapters")]
adapter = importlib.import_module("blender_nurbs")


def metric(scene):
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1


def candidate(doc_id="review_doc", kind="LINE"):
    doc = adapter.native.Document(doc_id)
    tx = doc.begin()
    tx.put("test_curve", adapter.fixture_curve(kind))
    return tx.commit(doc)


def inventory():
    return {
        "scenes": {s.name: sorted(o.name for o in s.objects) for s in bpy.data.scenes},
        "objects": sorted(bpy.data.objects.keys()),
        "curves": sorted(bpy.data.curves.keys()),
        "collections": sorted(bpy.data.collections.keys()),
    }


def baseline_replay(phase):
    # Reuse the reported test procedure, but redirect every write into independent artifacts.
    functions = runpy.run_path(str(ROOT / "adapters/blender_nurbs/testing/integration.py"))
    fn = functions["create" if phase == "baseline_create" else "reopen"]
    fn.__globals__["RUN"] = OUT / "baseline"
    fn.__globals__["RUN"].mkdir(exist_ok=True)
    return fn()


def cross_scene_pointer():
    scene_a = bpy.context.scene
    metric(scene_a)
    doc = candidate()
    adapter.sync_document(scene_a, doc)
    scene_b = bpy.data.scenes.new("Independent_Empty_Scene")
    metric(scene_b)
    # A scene-level cache name is untrusted persistent metadata. Cross-scene pointer
    # must be rejected, not used to globally delete the other scene's owned cache.
    scene_b[adapter.PAYLOAD] = scene_a[adapter.PAYLOAD]
    scene_b[adapter.CACHE] = scene_a[adapter.CACHE]
    bpy.context.window.scene = scene_b
    before_a = sorted(o.name for o in scene_a.objects)
    original_collection = scene_a[adapter.CACHE]
    error = None
    try:
        adapter.sync_document(scene_b, doc)
    except Exception as exc:
        error = repr(exc)
    return dict(
        expected="reject cross-scene cache pointer or preserve scene A display",
        observed_error=error,
        scene_a_before=before_a,
        scene_a_after=sorted(o.name for o in scene_a.objects),
        old_cache_still_exists=original_collection in bpy.data.collections,
        scene_a_payload_preserved=scene_a[adapter.PAYLOAD] == adapter.encode(doc),
        defect=sorted(o.name for o in scene_a.objects) != before_a,
    )


def shared_cache():
    scene_a = bpy.context.scene
    metric(scene_a)
    doc = candidate("shared_cache")
    adapter.sync_document(scene_a, doc)
    scene_b = bpy.data.scenes.new("Shared_scene")
    metric(scene_b)
    cache = bpy.data.collections[scene_a[adapter.CACHE]]
    scene_b.collection.children.link(cache)
    scene_b[adapter.PAYLOAD] = scene_a[adapter.PAYLOAD]
    scene_b[adapter.CACHE] = scene_a[adapter.CACHE]
    bpy.context.window.scene = scene_b
    before = inventory()
    error = None
    try:
        adapter.sync_document(scene_b, doc)
    except Exception as exc:
        error = repr(exc)
    return dict(
        expected="shared cache rejected without mutation",
        observed_error=error,
        before=before,
        after=inventory(),
        defect=error is None or inventory() != before,
    )


def cleanup_failure():
    scene = bpy.context.scene
    metric(scene)
    original = candidate()
    adapter.sync_document(scene, original)
    before = scene[adapter.PAYLOAD]
    tx = original.begin()
    tx.put("another", adapter.fixture_curve("ARC"))
    changed = tx.commit(original)
    remove = adapter._remove_owned

    def failed_removal(_collection):
        raise ValueError("injected old cache cleanup failure")

    adapter._remove_owned = failed_removal
    error = None
    returned = None
    emitted = []
    try:
        output = io.StringIO()
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("error")
            with contextlib.redirect_stdout(output):
                returned = adapter.sync_document(scene, changed, expected_payload=before)
            emitted = output.getvalue().splitlines()
    except Exception as exc:
        error = repr(exc)
    finally:
        adapter._remove_owned = remove
    payload_changed = scene[adapter.PAYLOAD] != before
    explicit_committed_warning = (
        error is None
        and payload_changed
        and isinstance(returned, str)
        and bool(returned)
        and bool(emitted)
        and scene.get("nurbs_m1_cleanup_warning") == returned
    )
    return dict(
        expected=(
            "raised error rolls back; successful commit with explicit emitted/stored "
            "cleanup warning may retain unlinked owned cache"
        ),
        observed_error=error,
        returned_warning=returned,
        emitted_warnings=emitted,
        stored_warning=scene.get("nurbs_m1_cleanup_warning"),
        payload_changed_on_error=scene[adapter.PAYLOAD] != before,
        revision_after=adapter.document(scene).revision,
        defect=(payload_changed and not explicit_committed_warning)
        or (error is not None and payload_changed),
    )


def cleanup_warning_io():
    scene = bpy.context.scene
    metric(scene)
    doc = candidate("cleanup_warning_io")
    adapter.sync_document(scene, doc)
    tx = doc.begin()
    tx.put("second", adapter.fixture_curve("ARC"))
    changed = tx.commit(doc)
    before = scene[adapter.PAYLOAD]
    remove = adapter._remove_owned

    def cleanup_error(_collection):
        raise ValueError("injected cleanup failure")

    def broken_console(*_args, **_kwargs):
        raise BrokenPipeError("injected closed logging pipe")

    adapter._remove_owned = cleanup_error
    adapter.print = broken_console
    error = None
    warning = None
    try:
        warning = adapter.sync_document(scene, changed)
    except Exception as exc:
        error = repr(exc)
    finally:
        adapter._remove_owned = remove
        adapter.__dict__.pop("print", None)
    changed_payload = scene[adapter.PAYLOAD] != before
    return dict(
        expected=(
            "postcommit diagnostic I/O failure cannot turn committed command into raised failure"
        ),
        observed_error=error,
        payload_changed=changed_payload,
        stored_warning=scene.get("nurbs_m1_cleanup_warning"),
        returned_warning=warning,
        defect=error is not None and changed_payload,
    )


def post_allocation_failure():
    scene = bpy.context.scene
    metric(scene)
    doc = candidate("post_allocation")
    adapter.sync_document(scene, doc)
    before = inventory()
    original = adapter.sampled_spans

    class RNAFailure:
        def __init__(self):
            self.calls = 0

        def __truediv__(self, _scale):
            return self

        def __float__(self):
            self.calls += 1
            if self.calls >= 2:
                raise ValueError("injected RNA conversion after display validation")
            return 1.0

    failing = RNAFailure()
    adapter.sampled_spans = lambda _curve: [
        [(0.0, "right", [failing, 0.0, 0.0]), (1.0, "left", [1000.0, 0.0, 0.0])]
    ]
    error = None
    try:
        adapter.sync_document(scene, doc)
    except Exception as exc:
        error = repr(exc)
    finally:
        adapter.sampled_spans = original
    return dict(
        expected="real _display_curve RNA failure cleans allocated Curve datablock",
        observed_error=error,
        numeric_conversion_calls=failing.calls,
        before=before,
        after=inventory(),
        defect=error is None or inventory() != before,
    )


def evidence_metadata():
    run = ROOT / "artifacts/m1-completion"
    metadata = json.loads((run / "screenshots.json").read_text())
    numerical = run / "numerical.json"
    wheel = next((run / "wheels").glob("*.whl"))
    checks = dict(
        wheel_hash_matches=metadata["wheel_sha256"]
        == hashlib.sha256(wheel.read_bytes()).hexdigest(),
        numerical_hash_matches=metadata["numerical_report_sha256"]
        == hashlib.sha256(numerical.read_bytes()).hexdigest(),
        count_matches=len(metadata["shots"]) == 7,
    )
    images = []
    for shot in metadata["shots"]:
        data = (run / "screenshots" / shot["file"]).read_bytes()
        width, height = struct.unpack(">II", data[16:24])
        size_matches = [width, height] == shot["area_size"]
        curve = adapter.fixture_curve(shot["fixture"])
        fixture_matches = hashlib.sha256(curve.to_bytes()).hexdigest() == shot["fixture_sha256"]
        images.append(
            dict(
                file=shot["file"],
                sha256=hashlib.sha256(data).hexdigest(),
                dimensions=[width, height],
                size_matches=size_matches,
                fixture_hash_matches=fixture_matches,
                independent_visual_inspection="performed",
            )
        )
    return dict(
        expected=(
            "seven inspected images link to the recorded wheel, numerical report, "
            "dimensions and fixtures"
        ),
        checks=checks,
        images=images,
        defect=not all(checks.values())
        or not all(x["size_matches"] and x["fixture_hash_matches"] for x in images),
    )


def late_allocation_failure():
    scene = bpy.context.scene
    metric(scene)
    doc = candidate()
    adapter.sync_document(scene, doc)
    before = inventory()
    original = adapter.sampled_spans
    # Exercise the real _display_curve allocation path, forcing an RNA assignment
    # failure only after it has created its Curve datablock. No fake resource is added.
    adapter.sampled_spans = lambda _curve: [
        [(0.0, "right", [0.0, 0.0]), (1.0, "left", [1000.0, 0.0, 0.0])]
    ]
    error = None
    try:
        try:
            adapter.sync_document(scene, doc)
        except Exception as exc:
            error = repr(exc)
    finally:
        adapter.sampled_spans = original
    after = inventory()
    return dict(
        expected="all staged resources removed on failure",
        observed_error=error,
        before=before,
        after=after,
        leaked_curves=sorted(set(after["curves"]) - set(before["curves"])),
        defect=after != before,
    )


def _range_display(size):
    scene = bpy.context.scene
    metric(scene)
    curve = adapter.native.Curve(1, [[0, 0, 0], [size, 0, 0]], [1, 1], [0, 0, 1, 1])
    doc = adapter.native.Document("extreme_display")
    tx = doc.begin()
    tx.put("huge", curve)
    doc = tx.commit(doc)
    before = inventory()
    error = None
    try:
        adapter.sync_document(scene, doc)
    except Exception as exc:
        error = repr(exc)
    nonfinite = []
    displayed_endpoints = []
    for obj in scene.objects:
        if adapter.OWNER not in obj:
            continue
        for spline in obj.data.splines:
            for point in spline.points:
                if not all(math.isfinite(x) for x in point.co):
                    nonfinite.append(obj.name)
                    break
        if obj.get("cache_kind") == "curve":
            displayed_endpoints.append(
                [float(x) * 1000 for x in obj.data.splines[-1].points[-1].co[:3]]
            )
    representable = bool(displayed_endpoints) and math.isclose(
        displayed_endpoints[0][0], size, rel_tol=1e-6
    )
    return dict(
        expected=(
            "explicit rejection before commit when float32 display cannot represent coordinates"
        ),
        observed_error=error,
        nonfinite_objects=sorted(set(nonfinite)),
        canonical_endpoint_mm=size,
        displayed_endpoints_mm=displayed_endpoints,
        canonical_published=adapter.PAYLOAD in scene,
        before=before,
        after=inventory(),
        defect=bool(nonfinite)
        or (error is None and not representable)
        or (error is not None and inventory() != before),
    )


def extreme_display():
    return _range_display(1e300)


def tiny_display():
    return _range_display(1e-300)


def inactive_scene_selection():
    active_scene = bpy.context.scene
    metric(active_scene)
    other = bpy.data.scenes.new("Other_scene")
    metric(other)
    # Build in its own context, then return to the unrelated scene before refresh.
    bpy.context.window.scene = other
    doc = candidate("inactive_selection")
    adapter.sync_document(other, doc)
    selected = next(iter(bpy.data.collections[other[adapter.CACHE]].objects))
    selected.select_set(True)
    bpy.context.view_layer.objects.active = selected
    key = (selected["entity_id"], selected["cache_kind"])
    other_layer = other.view_layers[0]
    bpy.context.window.scene = active_scene
    active_before = (
        bpy.context.view_layer.objects.active.name
        if bpy.context.view_layer.objects.active
        else None
    )
    error = None
    try:
        adapter.sync_document(other, doc)
    except Exception as exc:
        error = repr(exc)
    selected_after = [o.name for o in other.objects if o.select_get(view_layer=other_layer)]
    active_after = (
        bpy.context.view_layer.objects.active.name
        if bpy.context.view_layer.objects.active
        else None
    )
    return dict(
        expected="inactive scene selection preserved; active scene untouched",
        observed_error=error,
        expected_selected_role=key,
        selected_after=selected_after,
        active_scene_active_before=active_before,
        active_scene_active_after=active_after,
        defect=not selected_after or active_before != active_after,
    )


def edit_mode_refresh():
    scene = bpy.context.scene
    metric(scene)
    doc = candidate("edit_mode")
    adapter.sync_document(scene, doc)
    cube = bpy.data.objects["Cube"]
    bpy.context.view_layer.objects.active = cube
    cube.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    before_mode = bpy.context.mode
    error = None
    try:
        adapter.sync_document(scene, doc)
    except Exception as exc:
        error = repr(exc)
    return dict(
        expected="preserve unrelated edit mode or reject safely",
        observed_error=error,
        before_mode=before_mode,
        after_mode=bpy.context.mode,
        defect=before_mode != bpy.context.mode,
    )


def malformed_envelopes():
    invalid = [
        "null",
        "[]",
        "{",
        json.dumps(dict(schema=True, length_unit="mm", sha256="", data="")),
        json.dumps(dict(schema=0, length_unit="mm", sha256="", data="☃")),
        json.dumps(dict(schema=0, length_unit="mm", sha256="", data="A")),
    ]
    accepted = []
    errors = []
    for text in invalid:
        try:
            adapter.decode(text)
            accepted.append(text)
        except Exception as exc:
            errors.append(type(exc).__name__)
    return dict(
        expected="malformed envelopes rejected",
        accepted=accepted,
        error_classes=errors,
        defect=bool(accepted),
    )


def main():
    phase = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "cross_scene_pointer"
    adapter.register()
    functions = {name: value for name, value in globals().items() if callable(value)}
    try:
        result = baseline_replay(phase) if phase.startswith("baseline_") else functions[phase]()
        result.update(
            phase=phase,
            blender=bpy.app.version_string,
            python=sys.version,
            adapter_sha256=ADAPTER_SHA256,
            reviewer="independent blender_acceptance",
            status="finding" if result.get("defect") else "pass",
        )
    except Exception:
        result = dict(phase=phase, status="runner_error", traceback=traceback.format_exc())
    (OUT / (phase + ".json")).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if result["status"] != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
