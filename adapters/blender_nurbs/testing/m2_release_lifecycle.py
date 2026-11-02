# SPDX-License-Identifier: GPL-3.0-or-later
"""Real GUI event trials for action dispatch, cancellation and host navigation."""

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
requests = []
results = []
original = ui.NURBS_M2_OT_dispatch.execute


def traced(self, context):
    requests.append(self.action_id)
    result = original(self, context)
    results.append(sorted(result))
    return result


ui.NURBS_M2_OT_dispatch.execute = traced
bpy.context.preferences.view.show_splash = False
adapter.register()
bpy.context.scene.unit_settings.system = "METRIC"
bpy.ops.nurbs_m1.create_fixture("EXEC_DEFAULT", True, kind="LINE")
payload = bpy.context.scene[adapter.PAYLOAD]
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
space = area.spaces.active
space.show_region_ui = True
point = (region.x + region.width // 3, region.y + region.height // 2)
target = point
saved = {}
steps = []
log = []
index = 0


def add(label, fn):
    steps.append((label, fn))


def event(type, value="PRESS", ctrl=True, shift=True, at=None):
    x, y = at or point
    window.event_simulate(type=type, value=value, x=x, y=y, ctrl=ctrl, shift=shift)


def expect_open(root, id=None):
    global target
    session = radial._ACTIVE
    assert session and session.root == root and session.handle is not None
    if id:
        rect = next(r for r in session.rects if r[0] == id)
        target = (int(region.x + (rect[1] + rect[3]) / 2), int(region.y + (rect[2] + rect[4]) / 2))


def expect_closed():
    assert radial._ACTIVE is None


def view():
    return (
        tuple(space.region_3d.view_rotation),
        tuple(space.region_3d.view_location),
        space.region_3d.view_distance,
    )


def restore_view():
    rotation, location, distance = saved["initial"]
    space.region_3d.view_rotation = rotation
    space.region_3d.view_location = location
    space.region_3d.view_distance = distance


def confirm_check():
    expect_closed()
    assert requests == ["view.refresh"], requests
    assert results == [["FINISHED"]], results
    assert bpy.context.scene[adapter.PAYLOAD] == payload


def opening_no_dispatch():
    expect_open("Display")
    assert requests == []


def disabled_check():
    assert radial._ACTIVE and radial._ACTIVE.state.visible
    assert requests == ["view.refresh"]


def edge_check():
    expect_open("Transform")
    session = radial._ACTIVE
    left, bottom, right, top = session.bounds
    for _, x0, y0, x1, y1 in session.rects:
        assert left <= x0 < x1 <= right and bottom <= y0 < y1 <= top
    assert session.center != session.requested
    bpy.ops.screen.screenshot(filepath=str(OUT / "edge-clamped.png"))


def disable_active():
    expect_open("Display")
    session = radial._ACTIVE
    adapter.unregister()
    assert session.closed and session.handle is None and session.timer is None
    assert radial._ACTIVE is None
    saved["disabled"] = True


def navigation_check(name, expected=None):
    expect_closed()
    current = view()
    assert current != saved["initial"], "Host navigation did not run"
    if expected:
        assert current == saved[expected], (current, saved[expected])
    saved[name] = current


def activate():
    bpy.ops.wm.tool_set_by_id(name=ui.TOOL_ID)
    saved["initial"] = view()
    for reg in area.regions:
        if reg.type == "UI":
            reg.active_panel_category = "NURBS"


add("activate", activate)
add("open display", lambda: event("RIGHTMOUSE"))
add("display root", lambda: expect_open("Display", "view.refresh"))
add("hover refresh while opening held", lambda: event("MOUSEMOVE", "NOTHING", at=target))
add("opening release over refresh", lambda: event("RIGHTMOUSE", "RELEASE", at=target))
add("opening release dispatched nothing", opening_no_dispatch)
add("click refresh", lambda: event("LEFTMOUSE", at=target))
add("confirm refresh", lambda: event("LEFTMOUSE", "RELEASE", at=target))
add("refresh exactly once", confirm_check)
add("open pick", lambda: event("LEFTMOUSE"))
add("pick CV target", lambda: expect_open("Pick", "pick.cv"))
add("release pick opening", lambda: event("LEFTMOUSE", "RELEASE"))
add("hover disabled CV", lambda: event("MOUSEMOVE", "NOTHING", at=target))
add("press disabled CV", lambda: event("LEFTMOUSE", at=target))
add("release disabled CV", lambda: event("LEFTMOUSE", "RELEASE", at=target))
add("disabled action rejected", disabled_check)
add("close pick with Ctrl release", lambda: event("LEFT_CTRL", "RELEASE", ctrl=False, at=target))
add("pick closed", expect_closed)
add("open pick for Escape", lambda: event("LEFTMOUSE"))
add("Escape while button held", lambda: event("ESC"))
add("drain opening release", lambda: event("LEFTMOUSE", "RELEASE"))
add("Escape drained", expect_closed)
add("open for deactivate", lambda: event("MIDDLEMOUSE"))
add("deactivate", lambda: event("WINDOW_DEACTIVATE", "NOTHING", ctrl=False, shift=False))
add("deactivate closed", expect_closed)
add("drain deactivated release", lambda: event("MIDDLEMOUSE", "RELEASE", ctrl=False, shift=False))
add("open for sidebar", lambda: event("RIGHTMOUSE"))
add("release sidebar opening", lambda: event("RIGHTMOUSE", "RELEASE"))
add(
    "enter sidebar",
    lambda: event("MOUSEMOVE", "NOTHING", at=(region.x + region.width - 20, point[1])),
)
add("sidebar cancelled", expect_closed)
add("open near lower edge", lambda: event("MIDDLEMOUSE", at=(point[0], region.y + 15)))
add("edge placement", edge_check)
add("close edge", lambda: event("LEFT_CTRL", "RELEASE", ctrl=False))
add("drain edge", lambda: event("MIDDLEMOUSE", "RELEASE", ctrl=False))
add("edge closed", expect_closed)
add("open before disable", lambda: event("RIGHTMOUSE"))
add("disable active menu", disable_active)
add("disabled release", lambda: event("RIGHTMOUSE", "RELEASE", ctrl=False, shift=False))
add("enable again", adapter.register)
add("host tool", lambda: bpy.ops.wm.tool_set_by_id(name="builtin.select_box"))
add("reset pointer for host orbit", lambda: event("MOUSEMOVE", "NOTHING", ctrl=False, shift=False))
add("host orbit press", lambda: event("MIDDLEMOUSE", ctrl=False, shift=False))
add(
    "host orbit move",
    lambda: event(
        "MOUSEMOVE", "NOTHING", ctrl=False, shift=False, at=(point[0] + 80, point[1] + 35)
    ),
)
add(
    "host orbit release",
    lambda: event(
        "MIDDLEMOUSE", "RELEASE", ctrl=False, shift=False, at=(point[0] + 80, point[1] + 35)
    ),
)
add("record host orbit", lambda: navigation_check("orbit"))
add("restore view", restore_view)
add("NURBS profile", lambda: bpy.ops.wm.tool_set_by_id(name=ui.TOOL_ID))
add(
    "reset pointer for profile orbit",
    lambda: event("MOUSEMOVE", "NOTHING", ctrl=False, shift=False),
)
add("profile orbit press", lambda: event("MIDDLEMOUSE", ctrl=False, shift=False))
add(
    "profile orbit move",
    lambda: event(
        "MOUSEMOVE", "NOTHING", ctrl=False, shift=False, at=(point[0] + 80, point[1] + 35)
    ),
)
add(
    "profile orbit release",
    lambda: event(
        "MIDDLEMOUSE", "RELEASE", ctrl=False, shift=False, at=(point[0] + 80, point[1] + 35)
    ),
)
add("profile matches host orbit", lambda: navigation_check("profile_orbit", "orbit"))
add("restore view again", restore_view)
add("exit profile", lambda: bpy.ops.wm.tool_set_by_id(name="builtin.select_box"))
add("reset pointer for dolly", lambda: event("MOUSEMOVE", "NOTHING", ctrl=False, shift=False))
add("outside-profile dolly press", lambda: event("MIDDLEMOUSE"))
add(
    "outside-profile dolly move",
    lambda: event("MOUSEMOVE", "NOTHING", at=(point[0] + 80, point[1] + 35)),
)
add(
    "outside-profile dolly release",
    lambda: event("MIDDLEMOUSE", "RELEASE", at=(point[0] + 80, point[1] + 35)),
)
add("outside-profile native dolly", lambda: navigation_check("dolly"))


def tick():
    global index
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            if index < len(steps):
                label, action = steps[index]
                action()
                log.append(label)
                index += 1
                return 0.22
            assert bpy.context.scene[adapter.PAYLOAD] == payload
            adapter.unregister()
            assert radial._ACTIVE is None
            (OUT / "lifecycle.json").write_text(
                json.dumps(
                    {
                        "status": "pass",
                        "steps": log,
                        "requests": requests,
                        "native_bytes_unchanged": True,
                        "blender": bpy.app.version_string,
                        "limits": "simulated events, physical focus switching still pending",
                    },
                    indent=2,
                )
            )
            bpy.ops.wm.quit_blender()
            return None
    except Exception:
        (OUT / "lifecycle.json").write_text(
            json.dumps(
                {
                    "status": "fail",
                    "step": index,
                    "name": steps[index][0] if index < len(steps) else "final",
                    "completed": log,
                    "requests": requests,
                    "error": traceback.format_exc(),
                },
                indent=2,
            )
        )
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=8)
