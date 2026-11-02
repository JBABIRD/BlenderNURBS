# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable P0/P1 CV inspection: real input, exact native-byte and undo checks."""

import importlib
import json
import sys
import traceback
from pathlib import Path

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-p1"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "artifacts/m1-completion/extracted")]
native = importlib.import_module("nurbs_native")
adapter = importlib.import_module("blender_nurbs")
ui = importlib.import_module("blender_nurbs.palette")
radial = importlib.import_module("blender_nurbs.radial")
cv = importlib.import_module("blender_nurbs.cv_view")
cv_tool = importlib.import_module("blender_nurbs.cv_tool")
cv_overlay = importlib.import_module("blender_nurbs.cv_overlay")
Ref = importlib.import_module("blender_nurbs.cv_selection").CVRef
bpy.context.preferences.view.show_splash = False
adapter.NURBS_M1_PT_panel.bl_options = {"DEFAULT_CLOSED"}
adapter.register()
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.objects["Cube"].hide_set(True)
bpy.ops.ed.undo_push(message="P0 fixture baseline")
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE")
line_bytes = adapter.document(scene).to_bytes()
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="NONPLANAR")
base_bytes = adapter.document(scene).to_bytes()
base_payload = scene[adapter.PAYLOAD]
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
space = area.spaces.active
space.show_region_ui = True
space.region_3d.view_perspective = "ORTHO"
space.region_3d.view_rotation = Quaternion((1, 0, 0, 0))
space.region_3d.view_location = (0, 0, 0)
space.region_3d.view_distance = 8
point = (region.x + region.width // 3, region.y + region.height // 2)
target = point
saved = {}
steps = []
log = []
index = 0


def inventory():
    return [
        (o.name, [list(row) for row in o.matrix_world], o.select_get(), o.hide_get())
        for o in bpy.context.scene.objects
        if adapter.OWNER not in o
    ]


unrelated = inventory()


def add(name, fn):
    steps.append((name, fn))


def event(type, value="PRESS", at=None, ctrl=False, shift=False):
    x, y = at or point
    window.event_simulate(type=type, value=value, x=x, y=y, ctrl=ctrl, shift=shift)


def pixel(ref):
    row = next(row for row in cv.projected(bpy.context) if row[0] == ref)
    native_point = cv._snapshot.entity(ref.entity_id).points_mm[ref.index]
    expected = location_3d_to_region_2d(
        region, space.region_3d, Vector(tuple(v / 1000 for v in native_point))
    )
    assert expected is not None
    assert abs(expected.x - row[1]) < 0.01 and abs(expected.y - row[2]) < 0.01
    return int(region.x + row[1]), int(region.y + row[2])


def root_target():
    global target
    session = radial._ACTIVE
    assert session and session.root == "Pick"
    rect = next(rect for rect in session.rects if rect[0] == "pick.cv")
    target = int(region.x + (rect[1] + rect[3]) / 2), int(region.y + (rect[2] + rect[4]) / 2)


def expect_selection(refs, primary):
    assert set(cv._selection.refs) == set(refs), cv._selection
    assert cv._selection.primary == primary, cv._selection
    assert bpy.context.scene[adapter.PAYLOAD] == base_payload
    assert adapter.document(bpy.context.scene).to_bytes() == base_bytes
    assert inventory() == unrelated
    assert not cv_overlay._error, cv_overlay._error


def capture(name):
    bpy.ops.screen.screenshot(filepath=str(OUT / (name + ".png")))


def click(ref, ctrl=False, shift=False):
    add("pick press " + str(ref), lambda: event("LEFTMOUSE", at=pixel(ref), ctrl=ctrl, shift=shift))
    add(
        "pick release " + str(ref),
        lambda: event("LEFTMOUSE", "RELEASE", at=pixel(ref), ctrl=ctrl, shift=shift),
    )


a, b = Ref("nonplanar", 1), Ref("nonplanar", 2)
add("enable profile", lambda: bpy.ops.wm.tool_set_by_id(name=ui.TOOL_ID))
add("pointer", lambda: event("MOUSEMOVE", "NOTHING"))
add("open Pick menu", lambda: event("LEFTMOUSE", ctrl=True, shift=True))
add("CV registry item", root_target)
add("release opening", lambda: event("LEFTMOUSE", "RELEASE", ctrl=True, shift=True))
add("hover CV action", lambda: event("MOUSEMOVE", "NOTHING", at=target, ctrl=True, shift=True))
add("confirm CV action press", lambda: event("LEFTMOUSE", at=target, ctrl=True, shift=True))
add(
    "confirm CV action release",
    lambda: event("LEFTMOUSE", "RELEASE", at=target, ctrl=True, shift=True),
)
add("release modifiers", lambda: event("LEFT_CTRL", "RELEASE"))


def activation_check():
    assert cv.active(bpy.context)
    assert radial._ACTIVE is None
    expect_selection((), None)
    for reg in area.regions:
        if reg.type == "UI":
            reg.active_panel_category = "NURBS"


add("activation did not pick or change geometry", activation_check)
add("hover a native CV", lambda: event("MOUSEMOVE", "NOTHING", at=pixel(a)))
add(
    "hover marker matches native CV",
    lambda: cv._hover == a or (_ for _ in ()).throw(AssertionError(cv._hover)),
)
click(a)
add("single primary", lambda: expect_selection((a,), a))
add("single screenshot", lambda: capture("single-primary"))
click(b, shift=True)
add("add selection", lambda: expect_selection((a, b), b))
add("multi screenshot", lambda: capture("multi-primary-hull"))
click(a, ctrl=True)
add("subtract selection", lambda: expect_selection((b,), b))
click(Ref("line", 0))
add("overlap first", lambda: expect_selection((Ref("line", 0),), Ref("line", 0)))
click(Ref("line", 0))
add("overlap cycle", lambda: expect_selection((Ref("nonplanar", 0),), Ref("nonplanar", 0)))
add("arm box", lambda: event("B"))
add("start box", lambda: event("LEFTMOUSE", at=(pixel(b)[0] - 15, pixel(b)[1] - 15)))
add("drag box", lambda: event("MOUSEMOVE", "NOTHING", at=(pixel(b)[0] + 15, pixel(b)[1] + 15)))
add("box screenshot", lambda: capture("box-preview"))
add("box release", lambda: event("LEFTMOUSE", "RELEASE", at=(pixel(b)[0] + 15, pixel(b)[1] + 15)))
add("box selection", lambda: expect_selection((b,), b))
add("arm cancelled box", lambda: event("B"))
add("cancelled box press", lambda: event("LEFTMOUSE", at=(pixel(a)[0] - 20, pixel(a)[1] - 20)))
add(
    "cancelled box move",
    lambda: event("MOUSEMOVE", "NOTHING", at=(pixel(a)[0] + 20, pixel(a)[1] + 20)),
)
add("Escape box", lambda: event("ESC"))
add("cancelled box release", lambda: event("LEFTMOUSE", "RELEASE", at=pixel(a)))
add("cancel preserved selection", lambda: expect_selection((b,), b))
add("exclude CV entity", lambda: bpy.ops.nurbs_m21.visibility(entity_id="nonplanar"))
add("excluded refs removed", lambda: expect_selection((), None))
add("restore eligibility", lambda: bpy.ops.nurbs_m21.visibility(entity_id="nonplanar"))
add("arm box for undo", lambda: event("B"))
add("box before undo", lambda: event("LEFTMOUSE", at=(pixel(a)[0] - 10, pixel(a)[1] - 10)))
add("native undo during box", lambda: event("Z", ctrl=True))


def undo_check():
    assert cv_tool._box is None and cv_overlay.box is None
    assert adapter.document(bpy.context.scene).to_bytes() == line_bytes, (
        "P0 undo did not pass through once"
    )
    assert inventory() == unrelated


add("P0 one native undo after box teardown", undo_check)
add("release owned mouse after undo", lambda: event("LEFTMOUSE", "RELEASE"))
add("native redo", lambda: event("Z", ctrl=True, shift=True))
add(
    "P0 redo exact bytes",
    lambda: adapter.document(bpy.context.scene).to_bytes() == base_bytes
    or (_ for _ in ()).throw(AssertionError("redo bytes")),
)


def precision_fixture():
    current = adapter.document(bpy.context.scene)
    with current.begin() as tx:
        tx.put(
            "precision", native.Curve(1, [[6000.001, 0, 0], [6500.001, 0, 0]], [1, 1], [0, 0, 1, 1])
        )
        candidate = tx.commit(current)
    adapter.sync_document(
        bpy.context.scene, candidate, expected_payload=bpy.context.scene[adapter.PAYLOAD]
    )
    bpy.ops.nurbs_m21.activate("EXEC_DEFAULT", action_id="pick.cv")
    space.region_3d.view_location = (6.25, 0, 0)
    space.region_3d.view_distance = 2.0
    saved["precision_bytes"] = candidate.to_bytes()


add("independent precision fixture", precision_fixture)
click(Ref("precision", 0))


def precision_check():
    ref = Ref("precision", 0)
    assert cv._selection.primary == ref
    value = cv._snapshot.entity("precision").points_mm[0][0]
    assert value.hex() == float("6000.001").hex() and repr(value) == "6000.001"
    assert adapter.document(bpy.context.scene).to_bytes() == saved["precision_bytes"]
    capture("exact-mm-readout")


add("exact native mm readout", precision_check)


def cache_edit_isolation():
    original_projection = cv.projected(bpy.context)
    name = bpy.context.scene[adapter.CACHE]
    obj = next(
        o
        for o in bpy.data.collections[name].objects
        if o.get("entity_id") == "precision" and o.get("cache_kind") == "curve"
    )
    point = obj.data.splines[0].points[0]
    old = tuple(point.co)
    point.co = (old[0] + 5, old[1], old[2], old[3])
    assert cv.projected(bpy.context) == original_projection
    assert adapter.document(bpy.context.scene).to_bytes() == saved["precision_bytes"]
    point.co = old


add("display cache is not picking input", cache_edit_isolation)


def finish():
    assert inventory() == unrelated
    adapter.unregister()
    assert not cv_overlay._handles and cv_tool._box is None
    assert cv._snapshot is None
    current = bpy.context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    assert current and current.idname == "builtin.select_box"
    (OUT / "gui.json").write_text(
        json.dumps(
            {
                "status": "pass",
                "steps": log,
                "blender": bpy.app.version_string,
                "P0_undo_redo": "exact native bytes, one step",
                "coordinate_readout": "6000.001 mm, native f64 bits",
                "geometry_writes_by_CV_tool": 0,
                "projection_reference": "Blender location_3d_to_region_2d",
                "unrelated_preserved": True,
                "limits": "scripted default profile; editing/physical matrix not yet qualified",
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
            return 0.25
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
