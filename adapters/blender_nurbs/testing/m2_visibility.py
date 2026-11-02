# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the owner's invisible X-axis LINE with default Solid/grid settings."""

import array
import importlib
import json
import sys
import traceback
from pathlib import Path

import bpy
import gpu

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.0-feedback"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
adapter = importlib.import_module("blender_nurbs")
preview = importlib.import_module("blender_nurbs.preview")
adapter.register()
bpy.context.preferences.view.show_splash = False
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.objects["Cube"].hide_set(True)  # Disposable factory fixture, matching the recording.
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE")
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
area.spaces.active.region_3d.view_distance = 18.388048
area.spaces.active.show_region_ui = True
payload = scene[adapter.PAYLOAD]
before = [(o.name, list(o.matrix_world), o.select_get()) for o in scene.objects]
preview.unregister()
step = 0
counts = {}


def cyan_pixels(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        pixels = array.array("f", [0]) * len(image.pixels)
        image.pixels.foreach_get(pixels)
        return sum(
            pixels[i] < 0.25 and pixels[i + 1] > 0.45 and pixels[i + 2] > 0.75
            for i in range(0, len(pixels), 4)
        )
    finally:
        bpy.data.images.remove(image)


def tick():
    global step
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            if step in (0, 2, 4):
                for reg in area.regions:
                    if reg.type == "UI":
                        reg.active_panel_category = "NURBS"
                name = {0: "before", 2: "after", 4: "hidden"}[step]
                path = OUT / ("line-" + name + ".png")
                bpy.ops.screen.screenshot(filepath=str(path))
                counts[name] = cyan_pixels(path)
            elif step == 1:
                preview.register()
            elif step == 3:
                assert not preview.error(), preview.error()
                states = gpu.state.depth_test_get(), gpu.state.blend_get()
                preview._draw()
                assert states == (gpu.state.depth_test_get(), gpu.state.blend_get())
                assert counts["after"] > counts["before"] + 100, counts
                assert scene[adapter.PAYLOAD] == payload
                assert before == [
                    (o.name, list(o.matrix_world), o.select_get()) for o in scene.objects
                ]
                for obj in scene.objects:
                    if obj.get("cache_kind") == "curve":
                        obj.hide_set(True)
            elif step == 5:
                assert counts["hidden"] <= counts["before"], counts
                for _ in range(100):
                    preview.unregister()
                    assert preview._handle is None
                    preview.register()
                adapter.unregister()
                assert preview._handle is None and not preview._batches
                (OUT / "visibility.json").write_text(
                    json.dumps(
                        {
                            "status": "pass",
                            "cyan_pixels": counts,
                            "native_bytes_unchanged": True,
                            "object_matrices_selection_unchanged": True,
                            "handler_cycles": 100,
                            "gpu_depth_blend_restored": True,
                            "blender": bpy.app.version_string,
                            "view_distance": 18.388048,
                            "shading": "factory Solid/material with grid",
                            "error": preview.error(),
                        },
                        indent=2,
                    )
                )
                bpy.ops.wm.quit_blender()
                return None
            area.tag_redraw()
        step += 1
        return 0.8
    except Exception:
        (OUT / "visibility.json").write_text(
            json.dumps(
                {"status": "fail", "step": step, "counts": counts, "error": traceback.format_exc()},
                indent=2,
            )
        )
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
