# SPDX-License-Identifier: GPL-3.0-or-later
"""Factory-process host qualification; direct calls do not certify pointer routes."""

import importlib
import json
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "artifacts/m2.0"
RUN.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
results = []
try:
    adapter = importlib.import_module("blender_nurbs")
    ui = importlib.import_module("blender_nurbs.palette")
    radial = importlib.import_module("blender_nurbs.radial")
    before = [(o.name, list(o.location), o.select_get()) for o in bpy.context.scene.objects]
    payload = bpy.context.scene.get(adapter.PAYLOAD)

    def owned_keys():
        kc = bpy.context.window_manager.keyconfigs.addon
        return (
            sum(
                item.idname == "nurbs_m2.marking_menu"
                for km in kc.keymaps
                for item in km.keymap_items
            )
            if kc
            else 0
        )

    initial_keys = owned_keys()
    adapter.register()
    results.append("register")
    assert len([c for c in ui.CLASSES if c.__name__.startswith("NURBS_M2_PT_")]) == 15
    assert not ui.eligible(bpy.context)
    results.append("profile default off")
    for title, ids in ui.MENUS:
        assert hasattr(bpy.types, "NURBS_M2_MT_" + title)
        for id in ids:
            entry = next(e for e in ui.ENTRIES if e.id == id)
            if entry.command:
                assert entry.command in {
                    "nurbs_m1.refresh",
                    "nurbs_m21.activate",
                    "nurbs_m21.move_activate",
                }
    results.append("three registered native menu projections")
    assert ui.conflict_roots(bpy.context) == [], ui.conflict_roots(bpy.context)
    config = bpy.context.window_manager.keyconfigs.addon
    km = config.keymaps.new(name="M2 foreign conflict fixture", space_type="VIEW_3D")
    try:
        for button in ("LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE"):
            km.keymap_items.new("wm.call_menu", button, "PRESS", ctrl=True, shift=True)
        assert ui.conflict_roots(bpy.context) == ["Display", "Pick", "Transform"]
    finally:
        config.keymaps.remove(km)
    assert ui.conflict_roots(bpy.context) == []
    results.append("foreign chords blocked; owned chords not self-blocked")
    for _ in range(100):
        adapter.unregister()
        adapter.register()
    assert bpy.app.handlers.load_pre.count(radial.cancel_on_load) == 1
    results.append("100 unregister/register cycles; one owned load-pre callback")
    assert payload == bpy.context.scene.get(adapter.PAYLOAD)
    assert before == [(o.name, list(o.location), o.select_get()) for o in bpy.context.scene.objects]
    results.append("scene inventory and document unchanged")
    adapter.unregister()
    assert radial.cancel_on_load not in bpy.app.handlers.load_pre
    assert owned_keys() == initial_keys
    results.append("teardown; owned keymap count restored")
    status = "pass"
except Exception:
    status = "fail"
    results.append(traceback.format_exc())
report = {
    "status": status,
    "blender": bpy.app.version_string,
    "python": sys.version,
    "checks": results,
    "pointer_routes": "not run; requires GUI event qualification",
}
(RUN / "host.json").write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
if status != "pass":
    raise SystemExit(1)
