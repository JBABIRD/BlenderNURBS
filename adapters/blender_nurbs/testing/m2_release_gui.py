# SPDX-License-Identifier: GPL-3.0-or-later
"""Factory Blender GUI trials for the approved custom release-to-close profile."""

import hashlib
import importlib
import json
import os
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
PROFILE = os.environ.get("M2_TEST_KEYCONFIG", "default")
if PROFILE not in {"default", "right-select", "industry"}:
    raise ValueError("Unknown test keyconfig")
OUT = (
    ROOT / "artifacts/m2.0-release"
    if PROFILE == "default"
    else ROOT / "artifacts/m2.0-qualification" / PROFILE
)
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
adapter = importlib.import_module("blender_nurbs")
ui = importlib.import_module("blender_nurbs.palette")
radial = importlib.import_module("blender_nurbs.radial")
bpy.context.preferences.view.show_splash = False
if PROFILE == "industry":
    preset = (
        Path(bpy.utils.resource_path("LOCAL")) / "scripts/presets/keyconfig/Industry_Compatible.py"
    )
    assert bpy.utils.keyconfig_set(str(preset)), "Could not activate Industry Compatible"
elif PROFILE == "right-select":
    bpy.context.window_manager.keyconfigs.active.preferences.select_mouse = "RIGHT"
bpy.context.window_manager.keyconfigs.update()
info = json.loads((ROOT / "artifacts/prototype-0.2.2/provenance.json").read_text())
assert all(
    hashlib.sha256((ROOT / "adapters/blender_nurbs" / name).read_bytes()).hexdigest()
    == info["files"][name]
    for name in (
        "__init__.py",
        "palette.py",
        "tool_registry.py",
        "preview.py",
        "menu_state.py",
        "radial.py",
    )
)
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
ROOTS = tuple(
    title
    for title in ("Pick", "Transform", "Display")
    if PROFILE != "industry" or title not in ui.BLOCKED
)
END = 2 + 5 * len(ROOTS) * TRIALS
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
                index = trial % len(ROOTS)
                root = ROOTS[index]
                button = {"Pick": "LEFTMOUSE", "Transform": "MIDDLEMOUSE", "Display": "RIGHTMOUSE"}[
                    root
                ]
                mouse_first = trial % 2 == 0
                if phase == 0:
                    assert radial._ACTIVE is None
                    event(button)
                elif phase == 1:
                    session = radial._ACTIVE
                    assert session is not None and session.root == root
                    last_session = session
                    assert session.handle is not None and session.state.visible
                    if trial < len(ROOTS):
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
                assert len(log) == len(ROOTS) * TRIALS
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
                blocked = list(ui.BLOCKED)
                adapter.unregister()
                assert radial._ACTIVE is None
                (OUT / "gui.json").write_text(
                    json.dumps(
                        {
                            "status": "partial" if blocked else "pass",
                            "tested_roots": list(ROOTS),
                            "trials_per_root": TRIALS,
                            "profile": PROFILE,
                            "runtime_matches_confirmed_0_2_2": True,
                            "blocked_chords": blocked,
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
        configs = bpy.context.window_manager.keyconfigs
        diagnostic = {
            "status": "fail",
            "step": step,
            "events": log,
            "error": traceback.format_exc(),
            "profile": PROFILE,
            "blocked_chords": list(ui.BLOCKED),
            "active_keyconfig": configs.active.name,
            "default_keyconfig": configs.default.name,
            "tool": bpy.context.workspace.tools.from_space_view3d_mode("OBJECT").idname,
            "owned_keymaps": {
                config.name: [
                    {
                        "name": km.name,
                        "entries": [
                            {"operator": item.idname, "type": item.type, "value": item.value}
                            for item in km.keymap_items
                            if item.idname == "nurbs_m2.marking_menu"
                        ],
                    }
                    for km in config.keymaps
                    if "NURBS" in km.name
                ]
                for config in (configs.default, configs.active, configs.user, configs.addon)
                if config is not None
            },
        }
        (OUT / "gui.json").write_text(json.dumps(diagnostic, indent=2))
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
