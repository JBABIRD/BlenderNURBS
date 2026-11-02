# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable GUI event-simulation evidence; no live-user Blender access."""

import importlib
import json
import os
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "artifacts/m2.0"
RUN.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
adapter = importlib.import_module("blender_nurbs")
ui = importlib.import_module("blender_nurbs.palette")
log = []
original = ui.NURBS_M2_OT_menu.invoke


def traced(self, context, event):
    log.append(
        {
            "root": self.root,
            "button": event.type,
            "value": event.value,
            "region": context.region.type,
        }
    )
    return original(self, context, event)


ui.NURBS_M2_OT_menu.invoke = traced
bpy.context.preferences.view.show_splash = False
adapter.NURBS_M1_PT_panel.bl_options = {"DEFAULT_CLOSED"}
adapter.register()
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
space = area.spaces.active
space.show_region_ui = True
before = [(o.name, list(o.location), o.select_get()) for o in bpy.context.scene.objects]
base_view = (
    list(space.region_3d.view_rotation),
    list(space.region_3d.view_location),
    space.region_3d.view_distance,
)
TRIALS = int(os.environ.get("M2_GUI_TRIALS", "20"))
assert 1 <= TRIALS <= 100
END = 2 + 12 * TRIALS
step = 0


def event(type, value="PRESS", chord=False):
    window.event_simulate(
        type=type,
        value=value,
        x=region.x + region.width // 3,
        y=region.y + region.height // 2,
        ctrl=chord,
        shift=chord,
    )


def capture(name):
    bpy.ops.screen.screenshot(filepath=str(RUN / (name + ".png")))


def tick():
    global step
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            if step == 0:
                bpy.ops.wm.tool_set_by_id(name=ui.TOOL_ID)
                for reg in area.regions:
                    if reg.type == "UI":
                        reg.active_panel_category = "NURBS"
                event("MOUSEMOVE", "NOTHING")
            elif step == 1:
                capture("palette")
            elif 2 <= step < END:
                trial, phase = divmod(step - 2, 4)
                index = trial % 3
                button = ("LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE")[index]
                if phase == 0:
                    event(button, chord=True)
                elif phase == 1:
                    if trial < 3:
                        capture(("pick", "transform", "display")[index])
                    event(button, "RELEASE", chord=(trial % 2 == 0))
                elif phase == 2:
                    event("ESC")
                else:
                    event("ESC", "RELEASE")
            elif step == END:
                after_view = (
                    list(space.region_3d.view_rotation),
                    list(space.region_3d.view_location),
                    space.region_3d.view_distance,
                )
                assert before == [
                    (o.name, list(o.location), o.select_get()) for o in bpy.context.scene.objects
                ]
                assert base_view == after_view, "Menu sequence changed navigation"
                assert [e["root"] for e in log] == ["Pick", "Transform", "Display"] * TRIALS, log
                (RUN / f"routes-{TRIALS}.json").write_text(
                    json.dumps(
                        {
                            "status": "pass",
                            "events": log,
                            "trials_per_root": TRIALS,
                            "selection_view_unchanged": True,
                        },
                        indent=2,
                    )
                )
                bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
                assert not ui.eligible(bpy.context)
                bpy.context.scene.unit_settings.system = "METRIC"
                bpy.ops.ed.undo_push(message="M2 dispatcher baseline")
                assert bpy.ops.nurbs_m2.dispatch(
                    "EXEC_DEFAULT", True, action_id="curves.fixture.arc"
                ) == {"FINISHED"}
                payload = bpy.context.scene[adapter.PAYLOAD]
                bpy.ops.ed.undo()
                assert adapter.PAYLOAD not in bpy.context.scene
                bpy.ops.ed.redo()
                assert bpy.context.scene[adapter.PAYLOAD] == payload
                log.append({"check": "shared M1 dispatcher one undo/redo"})
                bpy.ops.wm.call_panel(name="NURBS_M2_PT_curves", keep_open=True)
            elif step == END + 1:
                capture("variants")
                event("ESC")
            elif step == END + 2:
                event("ESC", "RELEASE")
                bpy.ops.nurbs_m2.dispatch("INVOKE_DEFAULT", action_id="curves.fixture")
            elif step == END + 3:
                capture("options")
                event("ESC")
            elif step == END + 4:
                event("ESC", "RELEASE")
                adapter.unregister()
                (RUN / "gui.json").write_text(
                    json.dumps(
                        {
                            "status": "pass",
                            "events": log,
                            "blender": bpy.app.version_string,
                            "route_trials_per_root": TRIALS,
                            "limitations": "Scripted; supervised/focus/alternate keymaps pending",
                        },
                        indent=2,
                    )
                )
                bpy.ops.wm.quit_blender()
                return None
        step += 1
        return 0.4
    except Exception:
        (RUN / "gui.json").write_text(
            json.dumps(
                {"status": "fail", "step": step, "events": log, "error": traceback.format_exc()},
                indent=2,
            )
        )
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
