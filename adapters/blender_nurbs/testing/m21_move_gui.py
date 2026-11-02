# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable real mouse XYZ, keyboard constraints, release/undo and navigation."""

import importlib
import json
import math
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Euler, Quaternion

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "artifacts/m2.1-move/gui"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "artifacts/m2.1-move/native/extracted"), str(ROOT / "adapters")]
native = importlib.import_module("nurbs_native")
adapter = importlib.import_module("blender_nurbs")
cv = importlib.import_module("blender_nurbs.cv_view")
move = importlib.import_module("blender_nurbs.cv_move")
ui = importlib.import_module("blender_nurbs.palette")
radial = importlib.import_module("blender_nurbs.radial")
selection = importlib.import_module("blender_nurbs.cv_selection")
adapter.NURBS_M1_PT_panel.bl_options = {"DEFAULT_CLOSED"}
adapter.register()
bpy.context.preferences.view.show_splash = False
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.objects["Cube"].hide_set(True)
bpy.ops.ed.undo_push(message="Move test baseline")
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE")
line_bytes = adapter.document(scene).to_bytes()
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="NONPLANAR")
base = adapter.document(scene).to_bytes()
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
space = area.spaces.active
space.show_region_ui = True
space.region_3d.view_perspective = "ORTHO"
space.region_3d.view_rotation = Euler(
    (math.radians(55), 0, math.radians(35)), "XYZ"
).to_quaternion()
rotation = space.region_3d.view_rotation.copy()
space.region_3d.view_location = (1.5, 0.5, 0.3)
space.region_3d.view_distance = 10
steps, log = [], []
index = 0
saved = {}
point = (region.x + region.width // 3, region.y + region.height // 2)


def inventory():
    return [
        (o.name, [list(r) for r in o.matrix_world], o.select_get(), o.hide_get())
        for o in bpy.context.scene.objects
        if adapter.OWNER not in o
    ]


unrelated = inventory()


def add(name, fn):
    steps.append((name, fn))


def event(type, value="PRESS", at=None, ctrl=False, shift=False):
    x, y = at or point
    window.event_simulate(type=type, value=value, x=x, y=y, ctrl=ctrl, shift=shift)


def seed():
    snapshot = cv.capture(bpy.context)
    cv._selection = selection.Selection().apply(
        snapshot, (selection.CVRef("nonplanar", 1),), "replace"
    )


def exact(expected=base):
    assert adapter.document(bpy.context.scene).to_bytes() == expected
    assert inventory() == unrelated


def screenshot(name):
    bpy.ops.screen.screenshot(filepath=str(OUT / (name + ".png")))


def initial():
    bpy.ops.nurbs_m21.activate(action_id="pick.cv")
    seed()
    for r in area.regions:
        if r.type == "UI":
            r.active_panel_category = "NURBS"


add("activate Pick and seed native CV", initial)
add("pointer in viewport", lambda: event("MOUSEMOVE", "NOTHING"))
add("open Transform marking menu", lambda: event("MIDDLEMOUSE", ctrl=True, shift=True))


def menu_target():
    assert radial._ACTIVE and radial._ACTIVE.root == "Transform"
    rect = next(r for r in radial._ACTIVE.rects if r[0] == "transform.move")
    saved["menu_point"] = (
        int(region.x + (rect[1] + rect[3]) / 2),
        int(region.y + (rect[2] + rect[4]) / 2),
    )


add("locate shared Move action", menu_target)
add("release opening MMB", lambda: event("MIDDLEMOUSE", "RELEASE", ctrl=True, shift=True))
add(
    "hover Move",
    lambda: event("MOUSEMOVE", "NOTHING", at=saved["menu_point"], ctrl=True, shift=True),
)
add("confirm Move press", lambda: event("LEFTMOUSE", at=saved["menu_point"], ctrl=True, shift=True))
add(
    "confirm Move release",
    lambda: event("LEFTMOUSE", "RELEASE", at=saved["menu_point"], ctrl=True, shift=True),
)
add("release menu modifiers", lambda: event("LEFT_CTRL", "RELEASE"))


def activation_check():
    assert move.armed(bpy.context) and not move.busy() and radial._ACTIVE is None
    assert cv._selection.primary == selection.CVRef("nonplanar", 1)
    exact()


add("menu release cannot begin movement", activation_check)


def inspect_drag(axis, end):
    state = move._state
    assert state and state.constraint == axis and state.moved
    assert state.owner.session.valid, state.owner.session.error
    assert state.owner.paths
    exact()
    p = ((end[0] - region.x) / state.ui_scale, (end[1] - region.y) / state.ui_scale)
    result = state.owner.session.base.pointer(state.view, state.start, p, axis)
    saved["expected"] = result.draft.prepare(base)
    saved["delta"] = result.delta_mm
    for i, name in enumerate("XYZ"):
        if name != axis:
            assert result.delta_mm[i] == 0


for button, axis in [("LEFTMOUSE", "X"), ("MIDDLEMOUSE", "Y"), ("RIGHTMOUSE", "Z")]:
    end = (point[0] + 100, point[1] + 35)
    add(axis + " press", lambda button=button: event(button))
    add(axis + " motion", lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 80, point[1] + 25)))
    add(axis + " native private preview", lambda axis=axis, end=end: inspect_drag(axis, end))
    add(axis + " screenshot", lambda axis=axis: screenshot("move-" + axis.lower() + "-preview"))
    add(
        axis + " release commits latest endpoint",
        lambda button=button, end=end: event(button, "RELEASE", at=end),
    )

    def committed():
        assert not move.busy()
        exact(saved["expected"])
        assert (
            adapter.document(bpy.context.scene).revision
            == native.Document.from_bytes(base).revision + 1
        )
        saved["last"] = saved["expected"]

    add(axis + " exact single publication", committed)
    add(axis + " native undo", lambda: event("Z", ctrl=True))
    add(axis + " undo exact base", exact)
    add(axis + " native redo", lambda: event("Z", ctrl=True, shift=True))
    add(axis + " redo exact candidate", lambda: exact(saved["last"]))
    add(axis + " reset undo", lambda: event("Z", ctrl=True))
    add(axis + " restored base", exact)

add("below-threshold press", lambda: event("LEFTMOUSE"))
add("below-threshold release", lambda: event("LEFTMOUSE", "RELEASE"))
add("below-threshold unchanged", exact)
add("redo survives no-op", lambda: event("Z", ctrl=True, shift=True))
add("no-op did not push undo", lambda: exact(saved["last"]))
add("undo no-op test", lambda: event("Z", ctrl=True))
add("base again", exact)

for button in ["LEFTMOUSE", "RIGHTMOUSE"]:
    add("cancel " + button + " press", lambda button=button: event(button))
    add(
        "cancel move preview",
        lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 60, point[1] + 20)),
    )
    add("Escape held " + button, lambda: event("ESC"))
    add("drain held release " + button, lambda button=button: event(button, "RELEASE"))

    def cancelled():
        assert not move.busy()
        exact()

    add("cancel exact with release retired", cancelled)

for constraint, key, shift in [
    ("VIEW", None, False),
    ("X", "X", False),
    ("Y", "Y", False),
    ("Z", "Z", False),
    ("XY", "Z", True),
    ("XZ", "Y", True),
    ("YZ", "X", True),
]:
    add("G " + constraint, lambda: event("G"))
    if key:
        add("constraint " + constraint, lambda key=key, shift=shift: event(key, shift=shift))
    add(
        "keyboard motion " + constraint,
        lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 70, point[1] + 45)),
    )

    def keyboard_preview(constraint=constraint):
        state = move._state
        assert state and state.keyboard and state.constraint == constraint
        assert state.owner.session.valid, state.owner.session.error
        exact()
        saved["expected"] = state.owner.session.base.pointer(
            state.view, state.start, state.current, constraint
        ).draft.prepare(base)

    add("keyboard native preview " + constraint, keyboard_preview)
    if constraint in ["VIEW", "XY"]:
        add(
            "plane screenshot " + constraint,
            lambda constraint=constraint: screenshot("keyboard-" + constraint.lower() + "-preview"),
        )
    add("Enter " + constraint, lambda: event("RET"))
    add("keyboard exact commit " + constraint, lambda: exact(saved["expected"]))
    add("undo keyboard " + constraint, lambda: event("Z", ctrl=True))
    add("keyboard restored base " + constraint, exact)

add("G for RMB cancellation", lambda: event("G"))
add("keyboard RMB cancel press", lambda: event("RIGHTMOUSE"))
add("keyboard RMB cancel release", lambda: event("RIGHTMOUSE", "RELEASE"))
add("keyboard cancelled exact", cancelled)
add("drag before active undo", lambda: event("LEFTMOUSE"))
add(
    "private preview before undo",
    lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 60, point[1] + 20)),
)
add("original native undo while dragging", lambda: event("Z", ctrl=True))
add("active undo exactly once", lambda: exact(line_bytes))
add("retire held release after undo", lambda: event("LEFTMOUSE", "RELEASE"))
add("native redo after active undo", lambda: event("Z", ctrl=True, shift=True))
add("native redo restored base", exact)
add("reselect transient CV after history", seed)
add("drag before view loss", lambda: event("LEFTMOUSE"))
add("change captured view", lambda: setattr(space.region_3d, "view_distance", 11))
add("release after view loss", lambda: event("LEFTMOUSE", "RELEASE"))
add("view-loss cancellation exact", cancelled)
add("restore view", lambda: setattr(space.region_3d, "view_distance", 10))


def pan_start():
    saved["view_location"] = tuple(space.region_3d.view_location)


def pan_check():
    assert not move.busy()
    assert tuple(space.region_3d.view_location) != saved["view_location"]
    exact()
    space.region_3d.view_location = saved["view_location"]


add("record view before modified navigation", pan_start)
add("modified MMB pan press", lambda: event("MIDDLEMOUSE", shift=True))
add(
    "modified MMB pan motion",
    lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 50, point[1] + 30), shift=True),
)
add(
    "modified MMB pan release",
    lambda: event("MIDDLEMOUSE", "RELEASE", at=(point[0] + 50, point[1] + 30), shift=True),
)
add("modified navigation preserved in Move idle", pan_check)
add("idle wheel navigation", lambda: event("WHEELUPMOUSE"))


def nav_check():
    assert not move.busy()
    assert space.region_3d.view_distance != 10
    exact()
    space.region_3d.view_distance = 10


add("navigation outside owned drag preserved", nav_check)


def multi_seed():
    snapshot = cv.capture(bpy.context)
    cv._selection = selection.Selection().apply(
        snapshot, (selection.CVRef("nonplanar", 1), selection.CVRef("line", 1)), "replace"
    )


def multi_expected():
    state = move._state
    assert state and state.owner.session.valid
    assert len(state.owner.session.draft.replacements) == 2
    saved["multi"] = state.owner.session.prepare(base, state.intent())
    exact()


add("select CVs across two entities", multi_seed)
add("G multi-CV", lambda: event("G"))
add("multi-CV XY constraint", lambda: event("Z", shift=True))
add("multi-CV motion", lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 50, point[1] + 25)))
add("multi-CV private draft", multi_expected)
add("multi-CV confirm", lambda: event("RET"))
add("multi-CV exact candidate", lambda: exact(saved["multi"]))
add("multi-CV undo", lambda: event("Z", ctrl=True))
add("multi-CV undo exact", exact)
add("restore single CV", seed)


def external_change():
    line = native.Document.from_bytes(line_bytes)
    tx = line.begin()
    old = native.Document.from_bytes(base).get("nonplanar").curve
    points = old.points_mm
    points[0][1] = 123.0
    tx.put("nonplanar", native.Curve(old.degree, points, old.weights, old.knots))
    fork = tx.commit(line)
    assert fork.revision == native.Document.from_bytes(base).revision
    adapter.sync_document(bpy.context.scene, fork)
    saved["external"] = fork.to_bytes()


def external_check():
    assert not move.busy()
    exact(saved["external"])
    adapter.sync_document(bpy.context.scene, native.Document.from_bytes(base))
    seed()


add("start drag before same-revision external branch", lambda: event("LEFTMOUSE"))
add(
    "private motion before external branch",
    lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 40, point[1] + 20)),
)
add("publish independent same-revision branch", external_change)
add("retire release after external branch", lambda: event("LEFTMOUSE", "RELEASE"))
add("stale drag preserved newer external bytes", external_check)
add(
    "singular top view", lambda: setattr(space.region_3d, "view_rotation", Quaternion((1, 0, 0, 0)))
)
add("Z press parallel to view", lambda: event("RIGHTMOUSE"))
add("parallel Z motion", lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 70, point[1] + 20)))


def singular_check():
    assert move._state and not move._state.owner.session.valid
    assert "parallel" in move._state.owner.session.error
    exact()


add("parallel constraint explicitly blocked", singular_check)
add("singular screenshot", lambda: screenshot("singular-z-blocked"))
add("parallel Z release cannot commit", lambda: event("RIGHTMOUSE", "RELEASE"))
add("singular exact unchanged", cancelled)
add("restore oblique view", lambda: setattr(space.region_3d, "view_rotation", rotation))
add("switch to perspective", lambda: setattr(space.region_3d, "view_perspective", "PERSP"))
add("G perspective plane", lambda: event("G"))
add("perspective motion", lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 60, point[1] + 30)))


def perspective_check():
    from bpy_extras.view3d_utils import region_2d_to_location_3d
    from mathutils import Vector

    state = move._state
    assert state and state.owner.session.valid, state.owner.session.error if state else "no state"
    primary = cv._selection.primary
    pivot = cv._snapshot.entity(primary.entity_id).points_mm[primary.index]
    pivot = Vector(tuple(x / 1000 for x in pivot))
    a = region_2d_to_location_3d(
        region, space.region_3d, tuple(x * state.ui_scale for x in state.start), pivot
    )
    b = region_2d_to_location_3d(
        region, space.region_3d, tuple(x * state.ui_scale for x in state.current), pivot
    )
    reference = tuple((b[i] - a[i]) * 1000 for i in range(3))
    error = math.dist(reference, state.owner.session.delta_mm)
    sys.path.insert(0, str(ROOT / "tests"))
    from reference_pointer import delta as decimal_delta

    matrix = [list(row) for row in space.region_3d.perspective_matrix]
    oracle = decimal_delta(
        matrix,
        [region.width / state.ui_scale, region.height / state.ui_scale],
        1000 * state.owner.scale,
        cv._snapshot.entity(primary.entity_id).points_mm[primary.index],
        state.start,
        state.current,
    )
    decimal_error = math.dist(oracle, state.owner.session.delta_mm)
    (OUT / "perspective-oracle.json").write_text(
        json.dumps(
            {
                "matrix": matrix,
                "start": state.start,
                "current": state.current,
                "pivot_mm": cv._snapshot.entity(primary.entity_id).points_mm[primary.index],
                "viewport": [region.width, region.height],
                "native": state.owner.session.delta_mm,
                "blender_float": reference,
                "decimal_100": oracle,
                "blender_float_error_mm": error,
                "decimal_error_mm": decimal_error,
                "native_decimal_status": "pass" if decimal_error < 1e-7 else "fail",
                "blender_float_comparison": "outside initial 0.02 mm; not an exact oracle"
                if error > 0.02
                else "within 0.02 mm observation",
            },
            indent=2,
        )
    )
    assert decimal_error < 1e-7, decimal_error
    saved["decimal_viewplane_error_mm"] = decimal_error
    saved["host_float_viewplane_error_mm"] = error
    saved["perspective"] = state.owner.session.prepare(base, state.intent())
    exact()


add("perspective native delta vs public Blender float ray", perspective_check)
add("perspective screenshot", lambda: screenshot("perspective-view-plane-preview"))
add("perspective confirm", lambda: event("RET"))
add("perspective exact candidate", lambda: exact(saved["perspective"]))
add("perspective native undo", lambda: event("Z", ctrl=True))
add("perspective restored base", exact)
add("restore orthographic", lambda: setattr(space.region_3d, "view_perspective", "ORTHO"))
add("start unpublished move before save", lambda: event("LEFTMOUSE"))
add(
    "unpublished move preview",
    lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 80, point[1] + 25)),
)


def save():
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "committed-only.blend"), check_existing=False)
    assert not move.busy()
    exact()
    (OUT / "expected.bin").write_bytes(base)
    (OUT / "unrelated.json").write_text(json.dumps(unrelated))


add("save cancels private drag", save)
add("release after save", lambda: event("LEFTMOUSE", "RELEASE"))


add("G final persistent edit", lambda: event("G"))
add("final edit motion", lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 50, point[1] + 25)))


def final_expected():
    state = move._state
    assert state and state.owner.session.valid
    saved["persist"] = state.owner.session.prepare(base, state.intent())


add("capture final native candidate", final_expected)
add("confirm final edit", lambda: event("RET"))


def save_final():
    exact(saved["persist"])
    assert saved["persist"] != base
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "edited-move.blend"), check_existing=False)
    (OUT / "edited-move.bin").write_bytes(saved["persist"])


add("save committed mouse edit", save_final)
add("start private drag before extension disable", lambda: event("LEFTMOUSE"))
add(
    "private preview before extension disable",
    lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 40, point[1] + 20)),
)


def unregister_active():
    exact(saved["persist"])
    state = move._state
    assert state
    adapter.unregister()
    assert state.closed and state.timer is None and not move.busy()


add("extension teardown during active drag", unregister_active)
add("retire release after extension teardown", lambda: event("LEFTMOUSE", "RELEASE"))


def finish():
    exact(saved["persist"])
    metrics = list(move._metrics)
    assert not move.busy() and move._tool is None
    assert not importlib.import_module("blender_nurbs.cv_overlay")._handles
    assert move.invalidate not in bpy.app.handlers.load_pre
    current = bpy.context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    assert current and current.idname == "builtin.select_box"
    (OUT / "gui.json").write_text(
        json.dumps(
            {
                "status": "pass",
                "steps": log,
                "blender": bpy.app.version_string,
                "native_path": native.__file__,
                "unrelated_preserved": True,
                "host_float_viewplane_error_mm": saved.get("host_float_viewplane_error_mm"),
                "decimal_viewplane_error_mm": saved.get("decimal_viewplane_error_mm"),
                "preview_cpu_ms": {"count": len(metrics), "max": max(metrics, default=0) * 1000},
                "limits": "scripted default; physical/DPI/multiwindow/latency acceptance pending",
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
            return 0.22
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
