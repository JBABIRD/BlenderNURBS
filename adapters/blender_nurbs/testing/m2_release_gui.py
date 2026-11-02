# SPDX-License-Identifier: GPL-3.0-or-later
"""Factory Blender GUI trials for the approved custom release-to-close profile."""

import importlib
import json
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.0-release"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
adapter = importlib.import_module("blender_nurbs")
ui = importlib.import_module("blender_nurbs.palette")
radial = importlib.import_module("blender_nurbs.radial")
bpy.context.preferences.view.show_splash = False
adapter.register()
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
space = area.spaces.active
space.show_region_ui = True
before = [
    (o.name, [list(r) for r in o.matrix_world], o.select_get()) for o in bpy.context.scene.objects
]
view = (
    list(space.region_3d.view_rotation),
    list(space.region_3d.view_location),
    space.region_3d.view_distance,
)
payload = bpy.context.scene.get(adapter.PAYLOAD)
step = 0
log = []
last_session = None
TRIALS = 20
END = 2 + 15 * TRIALS
point = (region.x + region.width // 3, region.y + region.height // 2)


def event(type, value="PRESS", ctrl=True, shift=True, position=None):
    x, y = position or point
    window.event_simulate(type=type, value=value, x=x, y=y, ctrl=ctrl, shift=shift)


def tick():
    global step, last_session
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            if step == 0:
                bpy.ops.wm.tool_set_by_id(name=ui.TOOL_ID)
                for reg in area.regions:
                    if reg.type == "UI":
                        reg.active_panel_category = "NURBS"
                event("MOUSEMOVE", "NOTHING", ctrl=False, shift=False)
            elif step == 1:
                pass
            elif 2 <= step < END:
                trial, phase = divmod(step - 2, 5)
                index = trial % 3
                root = ("Pick", "Transform", "Display")[index]
                button = ("LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE")[index]
                mouse_first = trial % 2 == 0
                if phase == 0:
                    assert radial._ACTIVE is None
                    event(button)
                elif phase == 1:
                    session = radial._ACTIVE
                    assert session is not None and session.root == root
                    last_session = session
                    assert session.handle is not None and session.state.visible
                    if trial < 3:
                        bpy.ops.screen.screenshot(filepath=str(OUT / (root.lower() + ".png")))
                    if mouse_first:
                        event(button, "RELEASE")
                    else:
                        event("LEFT_CTRL", "RELEASE", ctrl=False)
                elif phase == 2:
                    session = radial._ACTIVE
                    assert session is not None
                    if mouse_first:
                        assert session.handle is not None and session.state.visible
                        event("LEFT_SHIFT", "RELEASE", shift=False)
                    else:
                        assert session.handle is None and not session.state.visible
                        event(button, "RELEASE", ctrl=False)
                elif phase == 3:
                    assert radial._ACTIVE is None
                    assert last_session.closed and last_session.handle is None
                    assert last_session.timer is None
                    log.append(
                        {"root": root, "order": "mouse-first" if mouse_first else "modifier-first"}
                    )
                else:
                    event("MOUSEMOVE", "NOTHING", ctrl=False, shift=False)
            elif step == END:
                assert len(log) == 60
                assert payload == bpy.context.scene.get(adapter.PAYLOAD)
                assert before == [
                    (o.name, [list(r) for r in o.matrix_world], o.select_get())
                    for o in bpy.context.scene.objects
                ]
                assert view == (
                    list(space.region_3d.view_rotation),
                    list(space.region_3d.view_location),
                    space.region_3d.view_distance,
                )
                adapter.unregister()
                assert radial._ACTIVE is None
                (OUT / "gui.json").write_text(
                    json.dumps(
                        {
                            "status": "pass",
                            "trials_per_root": TRIALS,
                            "routes": log,
                            "native_bytes_scene_selection_view_unchanged": True,
                            "blender": bpy.app.version_string,
                            "limits": "scripted input, not physical-device/focus acceptance",
                        },
                        indent=2,
                    )
                )
                bpy.ops.wm.quit_blender()
                return None
        step += 1
        return 0.18
    except Exception:
        (OUT / "gui.json").write_text(
            json.dumps(
                {"status": "fail", "step": step, "events": log, "error": traceback.format_exc()},
                indent=2,
            )
        )
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
