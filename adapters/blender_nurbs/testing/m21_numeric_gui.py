# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable numeric UI/ghost/transaction and real keyboard-history checks."""

import importlib
import json
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Quaternion

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-numeric/gui"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "artifacts/m2.1-p2/extracted"), str(ROOT / "adapters")]
native = importlib.import_module("nurbs_native")
adapter = importlib.import_module("blender_nurbs")
cv = importlib.import_module("blender_nurbs.cv_view")
num = importlib.import_module("blender_nurbs.cv_numeric")
selection = importlib.import_module("blender_nurbs.cv_selection")
adapter.NURBS_M1_PT_panel.bl_options = {"DEFAULT_CLOSED"}
adapter.register()
bpy.context.preferences.view.show_splash = False
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.objects["Cube"].hide_set(True)
bpy.ops.ed.undo_push(message="Numeric test baseline")
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE")
line_bytes = adapter.document(scene).to_bytes()
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="NONPLANAR")
base = adapter.document(scene).to_bytes()
payload = scene[adapter.PAYLOAD]
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
space = area.spaces.active
space.show_region_ui = True
space.region_3d.view_perspective = "ORTHO"
space.region_3d.view_rotation = Quaternion((1, 0, 0, 0))
space.region_3d.view_location = (1, 0, 0)
space.region_3d.view_distance = 10
steps, log = [], []
index = 0
saved = {}


def add(name, fn):
    steps.append((name, fn))


def inventory():
    return [
        (o.name, [list(r) for r in o.matrix_world], o.select_get(), o.hide_get())
        for o in bpy.context.scene.objects
        if adapter.OWNER not in o
    ]


unrelated = inventory()


def event(type, value="PRESS", ctrl=False, shift=False, at=None, text=""):
    x, y = at or (region.x + region.width // 3, region.y + region.height // 2)
    window.event_simulate(
        type=type,
        value=value,
        x=x,
        y=y,
        ctrl=ctrl,
        shift=shift,
        **({"unicode": text} if text else {}),
    )


def point(ref):
    row = next(row for row in cv.projected(bpy.context) if row[0] == ref)
    return int(region.x + row[1]), int(region.y + row[2])


def exact(expected=base):
    assert adapter.document(bpy.context.scene).to_bytes() == expected
    assert inventory() == unrelated


def seed(refs=(("line", 0),)):
    snapshot = cv.capture(bpy.context)
    cv._selection = selection.Selection().apply(
        snapshot, tuple(selection.CVRef(*r) for r in refs), "replace"
    )


def screenshot(name):
    bpy.ops.screen.screenshot(filepath=str(OUT / (name + ".png")))


def activate():
    bpy.ops.nurbs_m21.activate(action_id="pick.cv")
    for reg in area.regions:
        if reg.type == "UI":
            reg.active_panel_category = "NURBS"


add("activate CV inspection", activate)
add("real pick press", lambda: event("LEFTMOUSE", at=point(selection.CVRef("nonplanar", 1))))
add(
    "real pick release",
    lambda: event("LEFTMOUSE", "RELEASE", at=point(selection.CVRef("nonplanar", 1))),
)


def begin():
    assert cv._selection.refs
    assert bpy.ops.nurbs_m21.numeric_begin() == {"FINISHED"}
    assert num.active() and num._owner.session.valid
    assert not importlib.import_module("blender_nurbs.cv_tool").NURBS_M21_OT_pick.poll(bpy.context)
    exact()


add("begin with selection lock", begin)
add("relative Y field", lambda: setattr(num.settings(bpy.context), "y_mm", "500"))


def valid_preview():
    assert num._owner.session.valid and num._owner.paths
    saved["paths"] = num._owner.paths
    assert num._owner.primary_mm[1] == cv._snapshot.entity("nonplanar").points_mm[1][1] + 500
    exact()


def field_point():
    ui = next(r for r in area.regions if r.type == "UI")
    return ui.x + int(ui.width * 0.65), ui.y + ui.height - 310


def enter_field(text):
    add("pointer over numeric field", lambda: event("MOUSEMOVE", "NOTHING", at=field_point()))
    add("focus numeric field press", lambda: event("LEFTMOUSE", at=field_point()))
    add("focus numeric field release", lambda: event("LEFTMOUSE", "RELEASE", at=field_point()))
    add("select field text", lambda: event("A", ctrl=True, at=field_point()))
    add("release select text", lambda: event("A", "RELEASE", ctrl=True, at=field_point()))
    for char in text:
        add(
            "type numeric character " + char,
            lambda char=char: event("A", at=field_point(), text=char),
        )
    add("confirm numeric field", lambda: event("RET", at=field_point()))


def typed_delta():
    screenshot("typed-field-debug")
    (OUT / "field-geometry.json").write_text(
        json.dumps(
            {
                "point": field_point(),
                "window": [window.width, window.height],
                "regions": [[r.type, r.x, r.y, r.width, r.height] for r in area.regions],
            }
        )
    )
    assert num.settings(bpy.context).y_mm == "250", num.settings(bpy.context).y_mm
    saved["paths"] = num._owner.paths
    assert num._owner.session.valid
    exact()


add("valid private ghost", valid_preview)
enter_field("250")
add("real numeric typing reached native preview", typed_delta)
add("valid screenshot", lambda: screenshot("numeric-relative-preview"))
add("invalid text", lambda: setattr(num.settings(bpy.context), "y_mm", "1+2"))


def invalid_preview():
    assert not num._owner.session.valid
    assert num._owner.paths == saved["paths"]
    assert not num.NURBS_M21_OT_numeric_apply.poll(bpy.context)
    exact()


add("invalid retains stale ghost and blocks Apply", invalid_preview)
add("invalid screenshot", lambda: screenshot("numeric-invalid-stale"))
add("correct latest fields", lambda: setattr(num.settings(bpy.context), "y_mm", "250"))
add("cancel", lambda: bpy.ops.nurbs_m21.numeric_cancel())
add("cancel exact unchanged", exact)
add("undo after cancelled preview", lambda: event("Z", ctrl=True))
add("undo removed exactly last M1 action", lambda: exact(line_bytes))
add("redo after cancelled preview", lambda: event("Z", ctrl=True, shift=True))
add("redo exact base", exact)
add("seed primary", seed)
add("begin absolute session", begin)
add("absolute mode", lambda: setattr(num.settings(bpy.context), "mode", "TARGET"))
add("absolute target X text", lambda: setattr(num.settings(bpy.context), "x_mm", "6000.001"))


def absolute_preview():
    assert num._owner.primary_mm[0] == 6000.001
    exact()


add("exact native target", absolute_preview)
enter_field("6000.001")
add("absolute screenshot", lambda: screenshot("numeric-absolute-preview"))


def apply():
    assert num.settings(bpy.context).x_mm == "6000.001"
    assert num._owner.primary_mm[0] == 6000.001
    owner = num._owner
    expected = owner.session.prepare(base, num.intent(bpy.context))
    saved["expected_apply"] = expected


def applied():
    expected = saved["expected_apply"]
    assert not num.active()
    exact(expected)
    saved["committed"] = expected
    assert (
        adapter.document(bpy.context.scene).revision
        == native.Document.from_bytes(base).revision + 1
    )


def apply_point():
    ui = next(r for r in area.regions if r.type == "UI")
    return ui.x + int(ui.width * 0.65), ui.y + ui.height - 600


add("prepare expected numeric candidate", apply)
add("pointer over Apply", lambda: event("MOUSEMOVE", "NOTHING", at=apply_point()))
add("real Apply press", lambda: event("LEFTMOUSE", at=apply_point()))
add("real Apply release", lambda: event("LEFTMOUSE", "RELEASE", at=apply_point()))
add("one numeric publication", applied)
add("actual undo", lambda: event("Z", ctrl=True))
add("undo exact base", exact)
add("actual redo", lambda: event("Z", ctrl=True, shift=True))
add("redo exact numeric candidate", lambda: exact(saved["committed"]))
add("begin no-op", lambda: bpy.ops.nurbs_m21.numeric_begin())
add("no-op apply", lambda: bpy.ops.nurbs_m21.numeric_apply("EXEC_DEFAULT", True))
add("undo after no-op", lambda: event("Z", ctrl=True))
add("no-op created no extra undo step", exact)
add("redo numeric", lambda: event("Z", ctrl=True, shift=True))
add("candidate restored", lambda: exact(saved["committed"]))
add("seed after undo", seed)


def staging_failure():
    bpy.ops.nurbs_m21.numeric_begin()
    num.settings(bpy.context).y_mm = "100"
    previous = adapter._display_curve

    def fail(*args, **kwargs):
        raise RuntimeError("injected numeric display staging failure")

    adapter._display_curve = fail
    try:
        try:
            result = bpy.ops.nurbs_m21.numeric_apply("EXEC_DEFAULT", True)
        except RuntimeError as error:
            assert "injected" in str(error)
        else:
            assert result == {"CANCELLED"}
    finally:
        adapter._display_curve = previous
    exact(saved["committed"])
    assert num.active() and not num._owner.session.valid
    bpy.ops.nurbs_m21.numeric_cancel()


def sample_failure():
    bpy.ops.nurbs_m21.numeric_begin()
    num.settings(bpy.context).y_mm = "100"
    previous = num.sampled_spans
    paths = num._owner.paths

    def fail(*args, **kwargs):
        raise RuntimeError("injected numeric sample failure")

    num.sampled_spans = fail
    try:
        num.settings(bpy.context).y_mm = "200"
    finally:
        num.sampled_spans = previous
    assert not num._owner.session.valid and num._owner.paths == paths
    assert not num.NURBS_M21_OT_numeric_apply.poll(bpy.context)
    num.settings(bpy.context).y_mm = "300"
    assert num._owner.session.valid
    bpy.ops.nurbs_m21.numeric_cancel()
    exact(saved["committed"])


add("publication staging failure exact rollback", staging_failure)
add("sampling failure blocks and can recover", sample_failure)
add("begin before native undo", lambda: bpy.ops.nurbs_m21.numeric_begin())
add("private field before native undo", lambda: setattr(num.settings(bpy.context), "y_mm", "100"))
add("native undo while numeric session active", lambda: event("Z", ctrl=True))


def active_undo_check():
    assert not num.active()
    exact()


add("undo cancels session then restores base once", active_undo_check)
add("redo after active numeric undo", lambda: event("Z", ctrl=True, shift=True))
add("redo restored candidate", lambda: exact(saved["committed"]))
add("seed before eligibility", seed)
add("begin for eligibility", lambda: bpy.ops.nurbs_m21.numeric_begin())


def hide_selected():
    saved["hidden_object"] = next(
        o
        for o in bpy.context.scene.objects
        if o.get("entity_id") == "line" and o.get("cache_kind") == "curve"
    )
    saved["hidden_object"].hide_set(True)


def hidden_check():
    assert not num.active()
    exact(saved["committed"])
    saved["hidden_object"].hide_set(False)
    seed()


add("hide selected entity", hide_selected)
add("hidden selection cancels session", hidden_check)
add("begin for view loss", lambda: bpy.ops.nurbs_m21.numeric_begin())
add("change view", lambda: setattr(space.region_3d, "view_distance", 11))


def cancelled_view():
    assert not num.active()
    exact(saved["committed"])


add("view change cancels", cancelled_view)
add("begin for save", lambda: bpy.ops.nurbs_m21.numeric_begin())
add("uncommitted field", lambda: setattr(num.settings(bpy.context), "y_mm", "500"))


def save():
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "committed-only.blend"), check_existing=False)
    assert not num.active()
    exact(saved["committed"])
    (OUT / "expected.bin").write_bytes(saved["committed"])
    (OUT / "unrelated.json").write_text(json.dumps(unrelated))


add("save cancels preview and stores committed bytes only", save)


def finish():
    exact(saved["committed"])
    adapter.unregister()
    assert not num.active() and not bpy.app.timers.is_registered(num.watchdog)
    assert not hasattr(bpy.types.WindowManager, "nurbs_cv_numeric")
    (OUT / "gui.json").write_text(
        json.dumps(
            {
                "status": "pass",
                "steps": log,
                "blender": bpy.app.version_string,
                "native_path": native.__file__,
                "unrelated_preserved": True,
                "limits": "scripted default profile; physical/DPI matrix pending",
            },
            indent=2,
        )
    )
    bpy.ops.wm.quit_blender()


add("cleanup", finish)


def tick():
    global index
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            if index >= len(steps):
                return None
            name, fn = steps[index]
            fn()
            log.append(name)
            index += 1
            return 0.3
    except Exception:
        (OUT / "gui.json").write_text(
            json.dumps(
                {
                    "status": "fail",
                    "step": index,
                    "name": steps[index][0],
                    "completed": log,
                    "error": traceback.format_exc(),
                },
                indent=2,
            )
        )
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
