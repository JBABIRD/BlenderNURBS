# SPDX-License-Identifier: GPL-3.0-or-later
"""Real GUI routing to a deliberately conflicting foreign add-on operator."""

import hashlib
import importlib
import json
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.0-qualification/foreign-conflict"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
adapter = importlib.import_module("blender_nurbs")
ui = importlib.import_module("blender_nurbs.palette")
radial = importlib.import_module("blender_nurbs.radial")
requests = []


class NURBS_TEST_OT_foreign(bpy.types.Operator):
    bl_idname = "nurbs_test.foreign_chord"
    bl_label = "Foreign conflict fixture"

    def execute(self, context):
        requests.append("foreign")
        return {"FINISHED"}


bpy.context.preferences.view.show_splash = False
bpy.utils.register_class(NURBS_TEST_OT_foreign)
config = bpy.context.window_manager.keyconfigs.addon
existing = config.keymaps.get("3D View")
keymap = existing or config.keymaps.new(name="3D View", space_type="VIEW_3D")
items = [
    keymap.keymap_items.new("nurbs_test.foreign_chord", "LEFTMOUSE", "PRESS", ctrl=True, shift=True)
]
bpy.context.window_manager.keyconfigs.update()
adapter.register()
assert "Pick" in ui.BLOCKED
assert all(dict(props["properties"])["root"] != "Pick" for _, _, props in ui._TOOL.bl_keymap)
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
point = region.x + region.width // 3, region.y + region.height // 2
before = [
    (o.name, [list(row) for row in o.matrix_world], o.select_get())
    for o in bpy.context.scene.objects
]
view = (
    tuple(area.spaces.active.region_3d.view_rotation),
    tuple(area.spaces.active.region_3d.view_location),
    area.spaces.active.region_3d.view_distance,
)
step = 0


def event(type, value="PRESS"):
    window.event_simulate(type=type, value=value, x=point[0], y=point[1], ctrl=True, shift=True)


def tick():
    global step
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            if step == 0:
                bpy.ops.wm.tool_set_by_id(name=ui.TOOL_ID)
                event("MOUSEMOVE", "NOTHING")
            elif step == 1:
                event("LEFTMOUSE")
            elif step == 2:
                assert requests == ["foreign"] and radial._ACTIVE is None
                event("LEFTMOUSE", "RELEASE")
            elif step == 3:
                items.append(
                    keymap.keymap_items.new(
                        "nurbs_test.foreign_chord", "MIDDLEMOUSE", "PRESS", ctrl=True, shift=True
                    )
                )
                bpy.context.window_manager.keyconfigs.update()
                assert "Transform" in ui.conflict_roots(bpy.context)
            elif step == 4:
                event("MIDDLEMOUSE")
            elif step == 5:
                assert requests == ["foreign", "foreign"] and radial._ACTIVE is None
                event("MIDDLEMOUSE", "RELEASE")
            elif step == 6:
                assert before == [
                    (o.name, [list(row) for row in o.matrix_world], o.select_get())
                    for o in bpy.context.scene.objects
                ]
                assert view == (
                    tuple(area.spaces.active.region_3d.view_rotation),
                    tuple(area.spaces.active.region_3d.view_location),
                    area.spaces.active.region_3d.view_distance,
                )
                adapter.unregister()
                for item in items:
                    keymap.keymap_items.remove(item)
                if existing is None and not keymap.keymap_items:
                    config.keymaps.remove(keymap)
                bpy.utils.unregister_class(NURBS_TEST_OT_foreign)
                info = json.loads((ROOT / "artifacts/prototype-0.2.2/provenance.json").read_text())
                runtime_hashes_match = all(
                    hashlib.sha256(
                        (ROOT / "adapters/blender_nurbs" / name).read_bytes()
                    ).hexdigest()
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
                assert runtime_hashes_match
                (OUT / "gui.json").write_text(
                    json.dumps(
                        {
                            "status": "pass",
                            "foreign_dispatch_count": len(requests),
                            "preexisting_chord_unbound": True,
                            "late_conflict_passed_to_foreign_operator": True,
                            "scene_selection_view_unchanged": True,
                            "runtime_matches_confirmed_0_2_2": True,
                            "blender": bpy.app.version_string,
                        },
                        indent=2,
                    )
                )
                bpy.ops.wm.quit_blender()
                return None
        step += 1
        return 0.35
    except Exception:
        (OUT / "gui.json").write_text(
            json.dumps(
                {
                    "status": "fail",
                    "step": step,
                    "requests": requests,
                    "error": traceback.format_exc(),
                },
                indent=2,
            )
        )
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
