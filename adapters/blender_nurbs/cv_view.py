# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only native snapshot capture and display-only projection for M2.1 P1."""

import bpy
from mathutils import Vector

from . import CACHE, OWNER, PAYLOAD, _optional_scale, document, scene_scale
from .cv_selection import MAX_CVS, CVRef, EntityView, Selection, Snapshot

TOOL_ID = "nurbs_m21.cv_pick"
MOVE_TOOL_ID = "nurbs_m21.cv_move"
_snapshot: Snapshot | None = None
_selection = Selection()
_hover: CVRef | None = None
_scene_pointer: int | None = None
_scale = 1.0
_payload: str | None = None
_status = "Read-only CV inspection"
_previous_tool = "builtin.select_box"
_excluded: frozenset[str] = frozenset()
_world: dict[str, tuple[tuple[float, float, float], ...]] = {}
_cycle: tuple[CVRef, ...] = ()
_cycle_index = -1
_cycle_point = (0.0, 0.0)


def active(context: bpy.types.Context) -> bool:
    if context.mode != "OBJECT" or not context.area or context.area.type != "VIEW_3D":
        return False
    tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    return tool is not None and tool.idname in {TOOL_ID, MOVE_TOOL_ID}


def reset() -> None:
    global _snapshot, _selection, _hover, _scene_pointer, _payload, _cycle, _cycle_index, _excluded
    _snapshot = None
    _selection = Selection()
    _hover = None
    _scene_pointer = None
    _payload = None
    _cycle = ()
    _cycle_index = -1
    _excluded = frozenset()
    _world.clear()


def capture(context: bpy.types.Context) -> Snapshot:
    global \
        _snapshot, \
        _selection, \
        _hover, \
        _scene_pointer, \
        _scale, \
        _payload, \
        _status, \
        _cycle, \
        _excluded
    scene = context.scene
    payload = scene.get(PAYLOAD)
    if not isinstance(payload, str):
        reset()
        raise ValueError("Create an M1 curve before activating CV inspection")
    scale = scene_scale(scene, _optional_scale(scene))
    if (
        _snapshot is not None
        and _scene_pointer == scene.as_pointer()
        and _payload == payload
        and _scale == scale
    ):
        return _snapshot
    doc = document(scene)
    entities = doc.entities
    if sum(len(e.curve.points_mm) for e in entities) > MAX_CVS:
        reset()
        raise ValueError("CV inspection limit: 10,000 document CVs")
    views = []
    for entity in entities:
        curve = entity.curve
        points = tuple((point[0], point[1], point[2]) for point in curve.points_mm)
        views.append(
            EntityView(
                entity.id,
                entity.revision,
                curve.degree,
                tuple(curve.knots),
                points,
                tuple(curve.weights),
            )
        )
    fresh = Snapshot(doc.id, doc.revision, doc.to_bytes(), tuple(views))
    if _snapshot is None or _snapshot.document_id != fresh.document_id:
        _excluded = frozenset()
    _excluded = _excluded.intersection(e.id for e in fresh.entities)
    _world.clear()
    factor = 1000 * scale
    _world.update(
        {
            e.id: tuple((p[0] / factor, p[1] / factor, p[2] / factor) for p in e.points_mm)
            for e in fresh.entities
        }
    )
    _selection = (
        _selection.rebind(_snapshot, fresh)
        if _snapshot is not None and _scene_pointer == scene.as_pointer()
        else Selection()
    )
    _snapshot, _scene_pointer, _scale, _payload = fresh, scene.as_pointer(), scale, payload
    _hover = None
    _cycle = ()
    _status = "Read only | Through picking | native f64 mm"
    return fresh


def visible_entities(context: bpy.types.Context) -> frozenset[str]:
    space = context.space_data
    name = context.scene.get(CACHE)
    if not isinstance(name, str) or not isinstance(space, bpy.types.SpaceView3D):
        return frozenset()
    cache = bpy.data.collections.get(name)
    if cache is None:
        return frozenset()
    return (
        frozenset(
            str(obj.get("entity_id"))
            for obj in cache.objects
            if obj.get(OWNER) == cache.get(OWNER)
            and obj.get("cache_kind") == "curve"
            and obj.visible_get()
            and obj.visible_in_viewport_get(space)
        )
        - _excluded
    )


def projected(context: bpy.types.Context) -> tuple[tuple[CVRef, float, float, float], ...]:
    """Project captured native CVs, never display/cache spline vertices.

    mathutils/RNA precision is a display boundary only. No result writes geometry.
    """
    if (
        _snapshot is None
        or _scene_pointer != context.scene.as_pointer()
        or context.region is None
        or not isinstance(context.space_data, bpy.types.SpaceView3D)
    ):
        return ()
    matrix = context.space_data.region_3d.perspective_matrix
    factor = 1000 * _scale
    eligible = visible_entities(context)
    result = []
    for entity in _snapshot.entities:
        if entity.id not in eligible:
            continue
        for index, point in enumerate(entity.points_mm):
            clip = tuple(
                matrix @ Vector((point[0] / factor, point[1] / factor, point[2] / factor, 1))
            )
            if len(clip) != 4 or clip[3] <= 0:
                continue
            x, y, z = (clip[i] / clip[3] for i in range(3))
            if not (-1 <= x <= 1 and -1 <= y <= 1 and -1 <= z <= 1):
                continue
            result.append(
                (
                    CVRef(entity.id, index),
                    (x + 1) * context.region.width / 2,
                    (y + 1) * context.region.height / 2,
                    z,
                )
            )
    return tuple(result)


def prune_hidden(context: bpy.types.Context) -> None:
    global _selection, _hover
    eligible = visible_entities(context)
    refs = tuple(ref for ref in _selection.refs if ref.entity_id in eligible)
    primary = _selection.primary if _selection.primary in refs else (refs[-1] if refs else None)
    _selection = Selection(refs, primary)
    if _hover and _hover.entity_id not in eligible:
        _hover = None
