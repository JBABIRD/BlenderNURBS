# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture actual disposable Blender UI viewports, not renders or mockups."""

import hashlib
import importlib
import json
import math
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Euler, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "artifacts/m1-completion"
SHOTS = RUN / "screenshots"
SHOTS.mkdir(exist_ok=True)
sys.path[:0] = [str(RUN / "extracted"), str(ROOT / "adapters")]
adapter = importlib.import_module("blender_nurbs")

adapter.register()
bpy.context.preferences.view.show_splash = False
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1
for obj in scene.objects:
    obj.hide_set(True)  # Factory fixture only; no connection to the user's scene.
window = bpy.context.window
area = next(area for area in window.screen.areas if area.type == "VIEW_3D")
space = area.spaces.active
space.shading.type = "SOLID"
space.shading.color_type = "OBJECT"
space.shading.light = "FLAT"
space.shading.show_shadows = False
space.overlay.show_extras = False
space.overlay.show_floor = True
space.region_3d.view_perspective = "ORTHO"
space.show_region_ui = False
space.clip_start = 0.001
space.clip_end = 1000

shots = [
    ("LINE", "line_full", (0, 0, 0), 5.6, False),
    ("LINE", "line_detail", (2.15, 0, 0), 0.65, False),
    ("ARC", "arc_full", (0.5, 0.5, 0), 1.8, False),
    ("ARC", "arc_detail", (0.7, 0.7, 0), 0.65, False),
    ("NONPLANAR", "nonplanar_full", (0, 0, 0.45), 6.4, True),
    ("NONPLANAR", "nonplanar_detail", (0, 0.1, 0.45), 2.7, True),
    ("REPEATED", "repeated_full", (0.25, 0, 0), 4.0, False),
]
state = dict(index=0, ready=False, metadata=[])
state["cancel_phase"] = 0


def step():
    try:
        if state["cancel_phase"] == 0:
            state["objects_before_cancel"] = sorted(o.name for o in scene.objects)
            with bpy.context.temp_override(window=window, area=area):
                assert bpy.ops.nurbs_m1.create_fixture("INVOKE_DEFAULT", kind="ARC") == {
                    "RUNNING_MODAL"
                }
            state["cancel_phase"] = 1
            return 1.0
        if state["cancel_phase"] == 1:
            window.event_simulate(type="ESC", value="PRESS")
            state["cancel_phase"] = 2
            return 1.0
        if state["cancel_phase"] == 2:
            assert adapter.PAYLOAD not in scene
            assert state["objects_before_cancel"] == sorted(o.name for o in scene.objects)
            (RUN / "ui-dialog-cancel.json").write_text(
                json.dumps(
                    dict(
                        status="pass",
                        method="invoke dialog then simulated Escape in disposable UI",
                        canonical_document_created=False,
                    )
                )
            )
            state["cancel_phase"] = 3
        if state["index"] >= len(shots):
            (RUN / "screenshots.json").write_text(
                json.dumps(
                    dict(
                        status="captured; inspection pending",
                        blender=bpy.app.version_string,
                        python=sys.version,
                        shots=state["metadata"],
                        wheel_sha256=hashlib.sha256(
                            next((RUN / "wheels").glob("*.whl")).read_bytes()
                        ).hexdigest(),
                        numerical_report_sha256=hashlib.sha256(
                            (RUN / "numerical.json").read_bytes()
                        ).hexdigest(),
                        source_sha256={
                            p.relative_to(ROOT).as_posix(): hashlib.sha256(
                                p.read_bytes()
                            ).hexdigest()
                            for scope in ("crates", "bindings", "adapters")
                            for p in (ROOT / scope).rglob("*")
                            if p.is_file() and p.suffix in (".rs", ".py", ".toml")
                        },
                    ),
                    indent=2,
                )
                + "\n"
            )
            bpy.ops.wm.quit_blender()
            return None
        kind, name, location, distance, oblique = shots[state["index"]]
        if not state["ready"]:
            doc = adapter.native.Document("visual_fixture")
            tx = doc.begin()
            curve = adapter.fixture_curve(kind)
            tx.put(kind.lower(), curve)
            adapter.sync_document(scene, tx.commit(doc))
            space.region_3d.view_location = Vector(location)
            space.region_3d.view_distance = distance
            space.region_3d.view_rotation = (
                Euler((math.radians(58), 0, math.radians(-25))).to_quaternion()
                if oblique
                else Quaternion((1, 0, 0, 0))
            )
            area.tag_redraw()
            bpy.context.view_layer.update()
            state["ready"] = True
            return 2.0
        with bpy.context.temp_override(window=window, area=area):
            bpy.ops.screen.screenshot_area(
                filepath=str(SHOTS / (name + ".png")), check_existing=False
            )
        state["metadata"].append(
            dict(
                file=name + ".png",
                fixture=kind,
                fixture_sha256=hashlib.sha256(curve_bytes(kind)).hexdigest(),
                view="oblique orthographic" if oblique else "top orthographic",
                location=location,
                distance=distance,
                rotation=list(space.region_3d.view_rotation),
                shading="Solid/Object color/Flat",
                units="mm",
                scene_scale_length=scene.unit_settings.scale_length,
                window_size=[window.width, window.height],
                area_size=[area.width, area.height],
                numerical_report="../numerical.json",
                observation_expected=(
                    "cyan Rust-evaluated path, orange control cage/crosses; sampled display"
                ),
            )
        )
        state["index"] += 1
        state["ready"] = False
        return 0.2
    except Exception:
        (RUN / "visual-failure.txt").write_text(traceback.format_exc())
        bpy.ops.wm.quit_blender()
        return None


def curve_bytes(kind):
    return adapter.fixture_curve(kind).to_bytes()


bpy.app.timers.register(step, first_interval=8)
