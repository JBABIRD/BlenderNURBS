# SPDX-License-Identifier: GPL-3.0-or-later
"""M1 Blender adapter. Rust document bytes are authoritative; all display data is disposable."""

import base64
import hashlib
import json
import math
import struct
import uuid
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, TypeVar

import bpy
import nurbs_native as native
from bpy.app.handlers import persistent
from bpy.props import EnumProperty
from mathutils import Matrix, Vector

bl_info = dict(
    name="Precision NURBS M1",
    author="BlenderNURBS contributors",
    version=(0, 1, 0),
    blender=(5, 2, 0),
    category="Curve",
)
PAYLOAD = "nurbs_m1_document"
CACHE = "nurbs_m1_cache"
OWNER = "nurbs_m1_owner"
MAX_PAYLOAD_CHARS = 90 * 1024 * 1024
_refreshing = False
_UNSET = object()
Point = Sequence[float]
Sample = tuple[float, str | None, list[float]]
H = TypeVar("H")


def _curve_data(obj: bpy.types.Object) -> bpy.types.Curve:
    data = obj.data
    if not isinstance(data, bpy.types.Curve):
        raise native.InvalidGeometryError("Owned display object must contain curve data")
    return data


def _optional_text(owner: bpy.types.ID, key: str) -> str | None:
    value = owner.get(key)
    if value is None or isinstance(value, str):
        return value
    raise native.InvalidGeometryError(f"Expected text metadata for {key}")


def _optional_scale(scene: bpy.types.Scene) -> float | None:
    value = scene.get("nurbs_m1_scale_m")
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise native.InvalidGeometryError("Expected numeric display scale metadata")


def encode(document: native.Document) -> str:
    data = document.to_bytes()
    return json.dumps(
        dict(
            schema=0,
            length_unit="mm",
            sha256=hashlib.sha256(data).hexdigest(),
            data=base64.b64encode(data).decode("ascii"),
        ),
        sort_keys=True,
    )


def decode(text: object) -> native.Document:
    if not isinstance(text, str) or len(text) > MAX_PAYLOAD_CHARS:
        raise native.InvalidGeometryError("Invalid or oversized native document envelope")
    try:
        envelope = json.loads(text)
    except ValueError as error:
        raise native.InvalidGeometryError("Invalid native document JSON") from error
    if not isinstance(envelope, dict) or set(envelope) != {
        "schema",
        "length_unit",
        "sha256",
        "data",
    }:
        raise native.InvalidGeometryError("Invalid native document envelope fields")
    if type(envelope["schema"]) is not int or envelope["schema"] != 0:
        raise native.UnsupportedGeometryError(
            "Unsupported native document envelope version; original preserved"
        )
    if envelope["length_unit"] != "mm":
        raise native.UnsupportedGeometryError("Unsupported canonical units; original preserved")
    if not isinstance(envelope["data"], str) or not isinstance(envelope["sha256"], str):
        raise native.InvalidGeometryError("Invalid native document data/checksum types")
    try:
        data = base64.b64decode(envelope["data"], validate=True)
    except ValueError as error:
        raise native.InvalidGeometryError("Invalid native document base64") from error
    if hashlib.sha256(data).hexdigest() != envelope["sha256"]:
        raise native.InvalidGeometryError("Native document SHA-256 mismatch")
    return native.Document.from_bytes(data)


def document(scene: bpy.types.Scene) -> native.Document:
    return (
        decode(scene[PAYLOAD]) if PAYLOAD in scene else native.Document("doc_" + uuid.uuid4().hex)
    )


def scene_scale(scene: bpy.types.Scene, explicit_scale_m: float | None = None) -> float:
    if scene.unit_settings.system == "NONE":
        if explicit_scale_m is None:
            raise ValueError("Unitless scene requires an explicit meters-per-Blender-unit scale")
        scale = explicit_scale_m
    else:
        scale = scene.unit_settings.scale_length
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Scene scale must be finite and positive")
    return scale


def source_points_to_mm(points: Iterable[Point], unit: str) -> list[list[float]]:
    """Explicit import boundary for M1 unit tests; no exchange format is implied."""
    factors = {"mm": 1.0, "m": 1000.0, "in": 25.4}
    if unit not in factors:
        raise ValueError("Unsupported or missing source units")
    converted = [[float(x) * factors[unit] for x in point] for point in points]
    if any(len(p) != 3 or not all(math.isfinite(x) for x in p) for p in converted):
        raise ValueError("Invalid or overflowing source coordinates")
    return converted


def blender_points_to_mm(
    scene: bpy.types.Scene,
    points: Iterable[Point],
    matrix_world: Matrix | None = None,
    explicit_scale_m: float | None = None,
) -> list[list[float]]:
    """Explicit local-to-world import boundary; never reads a disposable display."""
    scale = scene_scale(scene, explicit_scale_m)
    transform = Matrix.Identity(4) if matrix_world is None else matrix_world
    values = [transform @ Vector(point) for point in points]
    return source_points_to_mm([[x * scale for x in point] for point in values], "m")


def sampled_spans(curve: native.Curve, segments: int = 128) -> list[list[Sample]]:
    """Uniform probes per nonzero span, explicitly approximate and never a chord bound.

    Discontinuous spans are separate strips. Values at exact knots use correct sides.
    Maximum 20,000 display points per curve; exhausted limits fail before commit.
    """
    knots = curve.knots
    spans = [(a, b) for a, b in zip(knots, knots[1:]) if a < b]
    if not 1 <= segments <= 1024 or len(spans) * (segments + 1) > 20_000:
        raise ValueError("Display sampling resource limit exceeded")
    strips = []
    for a, b in spans:
        strip = []
        for i in range(segments + 1):
            u = a if i == 0 else b if i == segments else a + (b - a) * i / segments
            side = "right" if i == 0 else "left" if i == segments else None
            strip.append((u, side, curve.evaluate(u, order=0, side=side).position_mm))
        strips.append(strip)
    return strips


def _display_curve(
    collection: bpy.types.Collection,
    name: str,
    strips_mm: Sequence[Sequence[Point]],
    scale: float,
    color: Sequence[float],
    radius_mm: float,
    entity: native.Entity,
    kind: str,
    revision: int,
) -> bpy.types.Object:
    factor = 1000 * scale
    if not math.isfinite(factor) or factor <= 0:
        raise native.UnsupportedGeometryError("Unsupported display unit scale")

    def display_f32(value: float) -> float:
        try:
            rounded = float(struct.unpack("f", struct.pack("f", value))[0])
        except (OverflowError, struct.error) as error:
            raise native.UnsupportedGeometryError(
                "Coordinate outside float32 display range"
            ) from error
        if not math.isfinite(rounded) or (value != 0 and rounded == 0):
            raise native.UnsupportedGeometryError("Coordinate over/underflows float32 display")
        return value

    # Validate before any Blender allocation/RNA assignment; Blender may silently clamp.
    converted = []
    for strip in strips_mm:
        if len(strip) < 2:
            raise native.InvalidGeometryError("Display strips require at least two points")
        converted_strip = []
        for coordinates in strip:
            if len(coordinates) != 3:
                raise native.InvalidGeometryError("Display points require three coordinates")
            converted_strip.append(tuple(display_f32(x / factor) for x in coordinates) + (1.0,))
        converted.append(converted_strip)
    radius = display_f32(radius_mm / factor)
    data = None
    obj = None
    try:
        data = bpy.data.curves.new(name, "CURVE")
        data[OWNER] = collection[OWNER]
        data.dimensions = "3D"
        data.resolution_u = 1
        data.bevel_depth = radius
        data.bevel_resolution = 2
        for strip in converted:
            spline = data.splines.new("POLY")
            spline.points.add(len(strip) - 1)
            for point, coordinates in zip(spline.points, strip):
                point.co = coordinates
        obj = bpy.data.objects.new(name, data)
        obj[OWNER] = collection[OWNER]
        obj["entity_id"] = entity.id
        obj["entity_revision"] = str(entity.revision)
        obj["document_revision"] = str(revision)
        obj["cache_kind"] = kind
        obj.color = color
        collection.objects.link(obj)
        return obj
    except Exception:
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.curves.remove(data)
        raise


def _remove_owned(collection: bpy.types.Collection) -> None:
    owner = collection.get(OWNER)
    if not owner or any(
        obj.get(OWNER) != owner or _curve_data(obj).get(OWNER) != owner
        for obj in collection.objects
    ):
        raise ValueError("Cache contains unrelated data; refusing removal")
    for obj in list(collection.objects):
        data = _curve_data(obj)
        bpy.data.objects.remove(obj, do_unlink=True)
        if data.users == 0:
            bpy.data.curves.remove(data)
    bpy.data.collections.remove(collection)


def sync_document(
    scene: bpy.types.Scene,
    candidate: native.Document,
    *,
    expected_payload: object = _UNSET,
    explicit_scale_m: float | None = None,
) -> str | None:
    """Validate and stage disposable displays before atomically publishing native bytes.

    All geometry comes from candidate Rust curves. Ownership checks prevent cache
    replacement from touching unrelated objects, collections or selection/view state.
    On staging/publication failure the prior document/cache is restored.
    """
    global _refreshing
    if scene != bpy.context.scene or bpy.context.mode != "OBJECT":
        raise native.UnsupportedGeometryError(
            "Display refresh requires the active scene in Object Mode"
        )
    if _refreshing:
        raise RuntimeError("Reentrant document refresh")
    old_payload = scene.get(PAYLOAD)
    if expected_payload is not _UNSET and old_payload != expected_payload:
        raise ValueError("Stale document candidate rejected")
    payload = encode(candidate)
    scale = scene_scale(scene, explicit_scale_m)
    cache_name = _optional_text(scene, CACHE)
    old = bpy.data.collections.get(cache_name) if cache_name is not None else None
    if old and (
        old.name not in scene.collection.children
        or old.get(OWNER) != candidate.id
        or old.users != 1
        or len(old.children) != 0
        or any(
            o.get(OWNER) != candidate.id
            or _curve_data(o).get(OWNER) != candidate.id
            or len(o.users_collection) != 1
            or _curve_data(o).users != 1
            for o in old.objects
        )
    ):
        raise ValueError("Cache ownership conflict; unrelated data preserved")
    staged = bpy.data.collections.new("NURBS_M1_" + candidate.id)
    staged[OWNER] = candidate.id
    selected_roles = (
        {
            (_optional_text(o, "entity_id"), _optional_text(o, "cache_kind"))
            for o in old.objects
            if o.select_get()
        }
        if old
        else set()
    )
    active = bpy.context.view_layer.objects.active
    active_role = (
        (_optional_text(active, "entity_id"), _optional_text(active, "cache_kind"))
        if old and active and active.name in old.objects
        else None
    )
    prior_metadata = {
        key: scene.get(key) for key in (PAYLOAD, CACHE, "nurbs_m1_scale_m", "nurbs_m1_cache_sha256")
    }
    committed = False
    linked = False
    _refreshing = True
    try:
        for entity in candidate.entities:
            curve = entity.curve
            strips = sampled_spans(curve)
            _display_curve(
                staged,
                entity.id + " | Rust curve",
                [[row[2] for row in s] for s in strips],
                scale,
                (0.025, 0.55, 0.9, 1),
                3.5,
                entity,
                "curve",
                candidate.revision,
            )
            points = curve.points_mm
            # Cross markers are display only; size has no mathematical significance.
            markers = [points]
            for point in points:
                for axis in range(3):
                    pair = [list(point), list(point)]
                    pair[0][axis] -= 10
                    pair[1][axis] += 10
                    markers.append(pair)
            _display_curve(
                staged,
                entity.id + " | control cage",
                markers,
                scale,
                (1.0, 0.34, 0.045, 1),
                2.0,
                entity,
                "cage",
                candidate.revision,
            )
        # Commit only after all pure geometry/Blender allocation succeeded.
        scene.collection.children.link(staged)
        linked = True
        if old and old.name in scene.collection.children:
            scene.collection.children.unlink(old)
        scene[PAYLOAD] = payload
        scene[CACHE] = staged.name
        scene["nurbs_m1_scale_m"] = scale
        scene["nurbs_m1_cache_sha256"] = hashlib.sha256(candidate.to_bytes()).hexdigest()
        bpy.context.view_layer.update()
        for obj in staged.objects:
            role = (_optional_text(obj, "entity_id"), _optional_text(obj, "cache_kind"))
            if role in selected_roles:
                obj.select_set(True)
            if role == active_role:
                bpy.context.view_layer.objects.active = obj
        committed = True
    except Exception:
        if old and old.name not in scene.collection.children:
            scene.collection.children.link(old)
        for key, value in prior_metadata.items():
            if value is None:
                scene.pop(key, None)
            else:
                scene[key] = value
        if linked:
            scene.collection.children.unlink(staged)
        bpy.context.view_layer.objects.active = active
        raise
    finally:
        _refreshing = False
        if not committed:
            _remove_owned(staged)
    # Publication has succeeded. A disposable-resource cleanup error must not be
    # raised as a failed/rolled-back modeling command after committing native data.
    # Preserve unlinked resources for investigation and report the successful commit
    # with an explicit warning, rather than silently pretending cleanup succeeded.
    warning = None
    if old:
        try:
            _remove_owned(old)
        except (ValueError, RuntimeError, ReferenceError) as error:
            warning = "Document committed; old display cleanup deferred: " + str(error)
    if warning:
        scene["nurbs_m1_cleanup_warning"] = warning
        try:
            print("NURBS M1 WARNING:", warning)
        except (OSError, ValueError):
            # Console may be closed in headless automation. The stored/returned
            # warning remains observable; never turn a committed operation into
            # a raised failure solely because diagnostic output is unavailable.
            pass
    else:
        scene.pop("nurbs_m1_cleanup_warning", None)
    return warning


def fixture_curve(kind: str) -> native.Curve:
    if kind == "LINE":
        return native.Curve(1, [[-2200, 0, 0], [2200, 0, 0]], [1, 1], [0, 0, 1, 1])
    if kind == "ARC":
        return native.Curve(
            2,
            [[1000, 0, 0], [1000, 1000, 0], [0, 1000, 0]],
            [1, math.sqrt(0.5), 1],
            [0, 0, 0, 1, 1, 1],
        )
    if kind == "NONPLANAR":
        return native.Curve(
            3,
            [[-2200, 0, 0], [-1000, 1200, 700], [800, -900, 1100], [2200, 0, 100]],
            [1, 0.65, 1.4, 1],
            [0] * 4 + [1] * 4,
        )
    if kind == "REPEATED":
        return native.Curve(
            1,
            [[-1000, 0, 0], [0, 500, 0], [500, -500, 0], [1500, 0, 0]],
            [1, 0.5, 1.5, 1],
            [0, 0, 0.5, 0.5, 1, 1],
        )
    raise ValueError("Unsupported M1 fixture")


class NURBS_M1_OT_create(bpy.types.Operator):
    bl_idname = "nurbs_m1.create_fixture"
    bl_label = "Create NURBS fixture"
    bl_options = {"REGISTER", "UNDO"}
    if TYPE_CHECKING:
        kind: str
    else:
        kind: EnumProperty(
            name="Fixture",
            items=[(k, k.title(), "") for k in ("LINE", "ARC", "NONPLANAR", "REPEATED")],
        )

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            old_payload = context.scene.get(PAYLOAD)
            current = document(context.scene)
            with current.begin() as transaction:
                transaction.put(self.kind.lower(), fixture_curve(self.kind))
                candidate = transaction.commit(current)
            warning = sync_document(context.scene, candidate, expected_payload=old_payload)
            if warning:
                self.report({"WARNING"}, warning)
        except (ValueError, ArithmeticError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event) -> set[str]:
        # Dialog cancellation has no side effects: no candidate exists until execute.
        return context.window_manager.invoke_props_dialog(self)


class NURBS_M1_OT_refresh(bpy.types.Operator):
    bl_idname = "nurbs_m1.refresh"
    bl_label = "Refresh NURBS display"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            warning = sync_document(context.scene, document(context.scene))
            if warning:
                self.report({"WARNING"}, warning)
        except (ValueError, ArithmeticError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class NURBS_M1_PT_panel(bpy.types.Panel):
    bl_label = "Precision NURBS M1"
    bl_idname = "NURBS_M1_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "NURBS"

    def draw(self, context: bpy.types.Context) -> None:
        layout = self.layout
        layout.label(text="Rust f64 | canonical mm")
        layout.label(text="Sampled display; not error bounded")
        layout.operator(NURBS_M1_OT_create.bl_idname)
        layout.operator(NURBS_M1_OT_refresh.bl_idname)
        if PAYLOAD in context.scene:
            try:
                doc = document(context.scene)
                layout.label(text=f"Revision {doc.revision} | {len(doc.entities)} curves")
            except (ValueError, ArithmeticError) as error:
                layout.label(text=str(error), icon="ERROR")


@persistent
def restore_display(_unused: object) -> None:
    for scene in bpy.data.scenes:
        if PAYLOAD in scene:
            try:
                warning = sync_document(
                    scene, document(scene), explicit_scale_m=_optional_scale(scene)
                )
                if warning:
                    print("NURBS M1 WARNING:", warning)
            except (ValueError, ArithmeticError, RuntimeError) as error:
                print("NURBS M1: original document preserved:", error)


@persistent
def scene_changed(scene: bpy.types.Scene, _depsgraph: bpy.types.Depsgraph) -> None:
    if _refreshing or PAYLOAD not in scene:
        return
    if (
        scene.unit_settings.system != "NONE"
        and scene.get("nurbs_m1_scale_m") != scene.unit_settings.scale_length
    ):
        try:
            sync_document(scene, document(scene))
        except (ValueError, ArithmeticError, RuntimeError) as error:
            print("NURBS M1: display refresh failed:", error)


CLASSES: tuple[type[bpy.types.Operator] | type[bpy.types.Panel], ...] = (
    NURBS_M1_OT_create,
    NURBS_M1_OT_refresh,
    NURBS_M1_PT_panel,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    from . import cv_tool, palette, preview

    try:
        palette.register()
        try:
            preview.register()
            try:
                cv_tool.register(palette.BLOCKED)
            except Exception:
                preview.unregister()
                raise
        except Exception:
            palette.unregister()
            raise
    except Exception:
        for cls in reversed(CLASSES):
            bpy.utils.unregister_class(cls)
        raise
    bpy.app.handlers.load_post.append(restore_display)
    bpy.app.handlers.undo_post.append(restore_display)
    bpy.app.handlers.redo_post.append(restore_display)
    bpy.app.handlers.depsgraph_update_post.append(scene_changed)


def _remove_handler(handlers: list[H], function: H) -> None:
    if function in handlers:
        handlers.remove(function)


def unregister() -> None:
    from . import cv_tool, palette, preview

    cv_tool.unregister()
    preview.unregister()
    palette.unregister()
    _remove_handler(bpy.app.handlers.load_post, restore_display)
    _remove_handler(bpy.app.handlers.undo_post, restore_display)
    _remove_handler(bpy.app.handlers.redo_post, restore_display)
    _remove_handler(bpy.app.handlers.depsgraph_update_post, scene_changed)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
