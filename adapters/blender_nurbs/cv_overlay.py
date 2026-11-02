# SPDX-License-Identifier: GPL-3.0-or-later
"""M2.1 CV/hull view of ready native buffers. No evaluation or document writes."""

from collections.abc import Sequence

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import cv_move, cv_numeric, cv_view
from .cv_selection import CVRef

_handles: list[object] = []
_line: gpu.types.GPUShader | None = None
_flat: gpu.types.GPUShader | None = None
box: tuple[tuple[float, float], tuple[float, float]] | None = None
_error = ""


def line(
    points: Sequence[tuple[float, float, float]],
    color: tuple[float, float, float, float],
    width: float,
) -> None:
    global _line
    if not points:
        return
    if _line is None:
        _line = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    _line.bind()
    _line.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    _line.uniform_float("lineWidth", width)
    _line.uniform_float("color", color)
    batch_for_shader(_line, "LINES", {"pos": points}).draw(_line)


def hulls() -> None:
    context = bpy.context
    if not cv_view.active(context) or not isinstance(context.space_data, bpy.types.SpaceView3D):
        return
    if not context.space_data.overlay.show_overlays:
        return
    eligible = cv_view.visible_entities(context)
    selected = set(cv_view._selection.refs)
    ordinary: list[tuple[float, float, float]] = []
    incident: list[tuple[float, float, float]] = []
    for id, points in cv_view._world.items():
        if id not in eligible:
            continue
        for index in range(len(points) - 1):
            target = (
                incident
                if (CVRef(id, index) in selected or CVRef(id, index + 1) in selected)
                else ordinary
            )
            target.extend((points[index], points[index + 1]))
    depth, blend = gpu.state.depth_test_get(), gpu.state.blend_get()
    try:
        gpu.state.depth_test_set("NONE")
        gpu.state.blend_set("ALPHA")
        scale = context.preferences.system.ui_scale
        line(ordinary, (0.55, 0.55, 0.55, 0.8), scale)
        line(incident, (1.0, 0.45, 0.05, 1.0), 2 * scale)
        if cv_numeric.owns_draw(context):
            ghost = [
                point
                for strip in cv_numeric.ghost()
                for pair in zip(strip, strip[1:])
                for point in pair
            ]
            line(
                ghost,
                (1.0, 0.15, 0.8, 1.0) if cv_numeric.valid() else (1.0, 0.1, 0.1, 1.0),
                3 * scale,
            )
        if cv_move.owns_draw(context) and cv_move._state is not None:
            state = cv_move._state
            ghost = [
                point
                for strip in state.owner.paths
                for pair in zip(strip, strip[1:])
                for point in pair
            ]
            line(
                ghost,
                (1, 0.15, 0.8, 1) if state.owner.session.valid else (1, 0.1, 0.1, 1),
                3 * scale,
            )
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def marker(
    x: float,
    y: float,
    radius: float,
    color: tuple[float, float, float, float],
    diamond: bool = False,
) -> None:
    global _flat
    if _flat is None:
        _flat = gpu.shader.from_builtin("UNIFORM_COLOR")
    if diamond:
        corners = ((x - radius, y), (x, y - radius), (x + radius, y), (x, y + radius))
    else:
        corners = (
            (x - radius, y - radius),
            (x + radius, y - radius),
            (x + radius, y + radius),
            (x - radius, y + radius),
        )
    points = [(corners[i][0], corners[i][1], 0) for i in (0, 1, 2, 0, 2, 3)]
    _flat.bind()
    _flat.uniform_float("color", color)
    batch_for_shader(_flat, "TRIS", {"pos": points}).draw(_flat)


def labels() -> None:
    global _error
    context = bpy.context
    if (
        not cv_view.active(context)
        or context.region is None
        or not isinstance(context.space_data, bpy.types.SpaceView3D)
    ):
        return
    if not context.space_data.overlay.show_overlays:
        return
    depth, blend = gpu.state.depth_test_get(), gpu.state.blend_get()
    try:
        gpu.state.depth_test_set("NONE")
        gpu.state.blend_set("ALPHA")
        scale = context.preferences.system.ui_scale
        ordered = sorted(
            cv_view.projected(context),
            key=lambda row: (
                row[0] == cv_view._selection.primary,
                row[0] in cv_view._selection.refs,
                row[0] == cv_view._hover,
            ),
        )
        for ref, x, y, _ in ordered:
            primary = ref == cv_view._selection.primary
            selected = ref in cv_view._selection.refs
            hovered = ref == cv_view._hover
            radius = (6 if hovered else 4) * scale
            marker(x, y, radius + 1.5 * scale, (0.02, 0.02, 0.02, 1), primary)
            color = (
                (1, 1, 1, 1)
                if primary
                else (1, 0.45, 0.05, 1)
                if selected
                else (1, 0.85, 0.15, 1)
                if hovered
                else (0.75, 0.75, 0.75, 1)
            )
            marker(x, y, radius, color, primary)
            if primary or hovered:
                blf.size(0, 12 * scale)
                blf.color(0, 1, 1, 1, 1)
                blf.position(0, x + 8 * scale, y + 8 * scale, 0)
                blf.draw(0, f"{ref.entity_id} CV {ref.index}")
        if box is not None:
            (x0, y0), (x1, y1) = box
            corners = [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]
            segments = [p for i in range(4) for p in (corners[i], corners[(i + 1) % 4])]
            line(segments, (1, 1, 1, 1), scale)
        left = (
            max((r.width for r in context.area.regions if r.type == "TOOLS"), default=0)
            if context.area
            else 0
        )
        blf.size(0, 12 * scale)
        blf.color(0, 1, 1, 1, 1)
        blf.position(0, left + 12 * scale, context.region.height - 115 * scale, 0)
        blf.draw(
            0,
            (
                "Numeric mm | Ghost: magenta | original unchanged"
                if cv_numeric.valid()
                else "Numeric mm | STALE PREVIEW | Apply blocked"
            )
            if cv_numeric.owns_draw(context)
            else (
                "CV Move | "
                + (
                    cv_move._state.constraint
                    + (
                        " | private ghost"
                        if cv_move._state.owner.session.valid
                        else " | BLOCKED; change view or use numeric"
                    )
                    if cv_move._state is not None and not cv_move._state.draining
                    else "L/M/R = X/Y/Z | G: keyboard | Esc: Pick"
                )
            )
            if cv_move.armed(context)
            else f"CV Pick | Through | Read only | {len(cv_view._selection.refs)} selected",
        )
    except (ValueError, RuntimeError) as exc:
        _error = "CV overlay unavailable: " + str(exc)
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def register() -> None:
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(hulls, (), "WINDOW", "POST_VIEW"))
    try:
        _handles.append(bpy.types.SpaceView3D.draw_handler_add(labels, (), "WINDOW", "POST_PIXEL"))
    except Exception:
        unregister()
        raise


def unregister() -> None:
    global _line, _flat, box, _error
    for handle in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(handle, "WINDOW")
    _handles.clear()
    _line = None
    _flat = None
    box = None
    _error = ""
