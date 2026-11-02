# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit string-mm numeric session, ghost buffers and one atomic publication."""

import math
import struct
from textwrap import wrap
from typing import TYPE_CHECKING, cast

import bpy
import nurbs_native as native
from bpy.app.handlers import persistent
from bpy.props import EnumProperty, PointerProperty, StringProperty

from . import PAYLOAD, _optional_scale, cv_view, document, sampled_spans, scene_scale, sync_document
from .cv_session import Intent, Session

_owner: "Owner | None" = None
_updating = False
_message = ""
_registered = False


def settings(context: bpy.types.Context) -> "Settings":
    return cast(Settings, getattr(context.window_manager, "nurbs_cv_numeric"))


def intent(context: bpy.types.Context) -> Intent:
    p = settings(context)
    return Intent((p.x_mm, p.y_mm, p.z_mm), p.mode == "TARGET")


def view_token(context: bpy.types.Context) -> tuple[object, ...]:
    space = context.space_data
    if not isinstance(space, bpy.types.SpaceView3D) or context.region is None:
        raise ValueError("Numeric editing requires a 3D viewport")
    return (
        tuple(v for row in space.region_3d.perspective_matrix for v in row),
        context.region.width,
        context.region.height,
        context.scene.unit_settings.system,
        context.scene.unit_settings.scale_length,
    )


def active() -> bool:
    return _owner is not None


def cancel(message: str = "Numeric edit cancelled; document unchanged") -> None:
    global _owner, _message
    owner, _owner = _owner, None
    if owner is not None:
        owner.session.close()
        owner.paths = ()
        try:
            owner.area.tag_redraw()
        except ReferenceError:
            pass
        _message = message


class Owner:
    def __init__(self, context: bpy.types.Context) -> None:
        if context.window is None or context.area is None:
            raise ValueError("Numeric editing requires a viewport window")
        self.window, self.area, self.scene = context.window, context.area, context.scene
        self.layer = context.view_layer
        self.region = next(r for r in self.area.regions if r.type == "WINDOW")
        snapshot = cv_view.capture(context)
        cv_view.prune_hidden(context)
        selected = cv_view._selection
        if not selected.primary:
            raise ValueError("Select at least one CV first")
        self.refs = selected.refs
        self.selection = selected
        self.session = Session(
            snapshot.base_bytes,
            tuple((r.entity_id, r.index) for r in selected.refs),
            (selected.primary.entity_id, selected.primary.index),
        )
        self.payload = context.scene.get(PAYLOAD)
        self.scale = cv_view._scale
        with context.temp_override(window=self.window, area=self.area, region=self.region):
            self.token = view_token(bpy.context)
        self.paths: tuple[tuple[tuple[float, float, float], ...], ...] = ()
        self.primary_mm: tuple[float, float, float] | None = None

    def check(self, context: bpy.types.Context) -> None:
        if (
            not any(w == self.window for w in context.window_manager.windows)
            or not any(a == self.area for a in self.window.screen.areas)
            or not any(r == self.region for r in self.area.regions)
        ):
            raise ValueError("CV edit viewport closed")
        if (
            context.window != self.window
            or context.area != self.area
            or context.scene != self.scene
            or context.view_layer != self.layer
            or not cv_view.active(context)
        ):
            raise ValueError("CV edit context changed")
        if scene_scale(context.scene, _optional_scale(context.scene)) != self.scale:
            raise ValueError("CV edit physical scale changed")
        if self.scene.get(PAYLOAD) != self.payload or cv_view._selection != self.selection:
            raise ValueError("CV edit base or selection changed")
        if any(r.entity_id not in cv_view.visible_entities(context) for r in self.refs):
            raise ValueError("A selected CV entity became hidden")
        with context.temp_override(window=self.window, area=self.area, region=self.region):
            if view_token(bpy.context) != self.token:
                raise ValueError("CV edit view or units changed")

    def buffers(self) -> None:
        draft = self.session.draft
        if draft is None:
            raise ValueError("No native draft")
        paths = []
        primary_mm = None
        primary = self.selection.primary
        for id, curve in draft.replacements:
            for strip in sampled_spans(curve):
                path = []
                for _, _, mm in strip:
                    point = tuple(value / (1000 * self.scale) for value in mm)
                    for value in point:
                        try:
                            f32 = struct.unpack("f", struct.pack("f", value))[0]
                        except (OverflowError, struct.error) as exc:
                            raise ValueError("Preview outside float32 display range") from exc
                        if not math.isfinite(f32) or (value != 0 and f32 == 0):
                            raise ValueError("Preview over/underflows float32 display")
                    path.append((point[0], point[1], point[2]))
                paths.append(tuple(path))
            if primary is not None and id == primary.entity_id:
                p = curve.points_mm[primary.index]
                primary_mm = (p[0], p[1], p[2])
        self.paths = tuple(paths)
        self.primary_mm = primary_mm


def refresh(context: bpy.types.Context) -> None:
    owner = _owner
    if owner is None or _updating:
        return
    try:
        owner.check(context)
    except Exception as exc:
        cancel(str(exc))
        return
    # Preserve the last good buffers on invalid latest text or sampling failure.
    if owner.session.update(intent(context)):
        try:
            owner.buffers()
        except (ValueError, ArithmeticError, RuntimeError) as exc:
            owner.session.reject_preview(str(exc))
    owner.area.tag_redraw()


def changed(_self: object, context: bpy.types.Context) -> None:
    refresh(context)


class Settings(bpy.types.PropertyGroup):
    if TYPE_CHECKING:
        x_mm: str
        y_mm: str
        z_mm: str
        mode: str
    else:
        x_mm: StringProperty(name="X mm", options={"SKIP_SAVE"}, update=changed)
        y_mm: StringProperty(name="Y mm", options={"SKIP_SAVE"}, update=changed)
        z_mm: StringProperty(name="Z mm", options={"SKIP_SAVE"}, update=changed)
        mode: EnumProperty(
            name="Numeric mode",
            items=[
                ("DELTA", "Relative delta (mm)", "Translate selected CVs"),
                ("TARGET", "Primary target (mm)", "Move selection by primary CV target"),
            ],
            options={"SKIP_SAVE"},
            update=changed,
        )


class NURBS_M21_OT_numeric_begin(bpy.types.Operator):
    bl_idname = "nurbs_m21.numeric_begin"
    bl_label = "Begin numeric CV edit"

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        from . import cv_move

        return (
            not active()
            and not cv_move.busy()
            and cv_view.active(context)
            and bool(cv_view._selection.refs)
        )

    def execute(self, context: bpy.types.Context) -> set[str]:
        global _owner, _updating, _message
        try:
            if active():
                raise ValueError("Another numeric edit owns the document")
            from . import cv_move, cv_tool

            if cv_move.busy() or cv_tool._box is not None:
                raise ValueError("Finish box selection first")
            owner = Owner(context)
            _updating = True
            p = settings(context)
            p.x_mm = p.y_mm = p.z_mm = ""
            p.mode = "DELTA"
            _updating = False
            _owner = owner
            _message = ""
            refresh(context)
        except Exception as exc:
            _updating = False
            cancel(str(exc))
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class NURBS_M21_OT_numeric_cancel(bpy.types.Operator):
    bl_idname = "nurbs_m21.numeric_cancel"
    bl_label = "Cancel numeric edit"

    def execute(self, context: bpy.types.Context) -> set[str]:
        cancel()
        return {"FINISHED"}


class NURBS_M21_OT_numeric_apply(bpy.types.Operator):
    bl_idname = "nurbs_m21.numeric_apply"
    bl_label = "Apply numeric CV edit"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return _owner is not None and _owner.session.valid

    def execute(self, context: bpy.types.Context) -> set[str]:
        owner = _owner
        if owner is None:
            return {"CANCELLED"}
        try:
            owner.check(context)
            current = document(context.scene).to_bytes()
            candidate_bytes = owner.session.prepare(current, intent(context))
            owner.buffers()  # Newest intent must sample/range-check successfully.
            if candidate_bytes == current:
                cancel("No change; no undo step")
                return {"CANCELLED"}
            candidate = native.Document.from_bytes(candidate_bytes)
            # M1 stages/range-checks every display before its exact-envelope publication.
            warning = sync_document(
                context.scene,
                candidate,
                expected_payload=owner.payload,
                explicit_scale_m=owner.scale,
            )
        except (ValueError, ArithmeticError, RuntimeError) as exc:
            owner.session.reject_preview(str(exc))
            self.report({"ERROR"}, str(exc))
            owner.area.tag_redraw()
            return {"CANCELLED"}
        cancel("Numeric edit committed" + (": " + warning if warning else ""))
        cv_view.capture(context)
        if warning:
            self.report({"WARNING"}, warning)
        return {"FINISHED"}


def draw(layout: bpy.types.UILayout, context: bpy.types.Context) -> None:
    if _owner is None:
        layout.operator("nurbs_m21.numeric_begin")
        if _message:
            layout.label(text=_message)
        return
    if context.window != _owner.window or context.area != _owner.area:
        layout.label(text="Numeric edit active in another viewport")
        return
    p = settings(context)
    box = layout.box()
    box.label(text="Numeric CV edit | mm | private preview")
    box.prop(p, "mode")
    if p.mode == "TARGET":
        box.label(text="Move selection by primary CV target")
    box.label(text="Blank: unchanged | decimal/scientific")
    box.label(text="Enter confirms a field; Apply commits")
    for name in ("x_mm", "y_mm", "z_mm"):
        box.prop(p, name)
    owner = _owner
    if owner.session.valid:
        box.label(
            text="No change"
            if owner.session.draft and owner.session.draft.no_change
            else "Preview ready; original stays visible"
        )
        if owner.primary_mm:
            for a, v in zip("XYZ", owner.primary_mm):
                box.label(text=f"Draft {a} mm: {v!r}")
    else:
        box.label(text="STALE PREVIEW | Apply blocked", icon="ERROR")
        for error_line in wrap(owner.session.error, width=42):
            box.label(text=error_line)
    row = box.row()
    row.enabled = owner.session.valid
    row.operator("nurbs_m21.numeric_apply")
    box.operator("nurbs_m21.numeric_cancel")


def owns_draw(context: bpy.types.Context) -> bool:
    owner = _owner
    return (
        owner is not None
        and context.window == owner.window
        and context.area == owner.area
        and context.scene == owner.scene
        and cv_view.active(context)
    )


def ghost() -> tuple[tuple[tuple[float, float, float], ...], ...]:
    return _owner.paths if _owner is not None else ()


def valid() -> bool:
    return _owner is not None and _owner.session.valid


def watchdog() -> float | None:
    if not _registered:
        return None
    owner = _owner
    if owner is not None:
        try:
            with bpy.context.temp_override(
                window=owner.window, area=owner.area, region=owner.region
            ):
                owner.check(bpy.context)
        except Exception as exc:
            cancel(str(exc))
    return 0.1


@persistent
def invalidate(_unused: object) -> None:
    cancel()


CLASSES = (
    Settings,
    NURBS_M21_OT_numeric_begin,
    NURBS_M21_OT_numeric_cancel,
    NURBS_M21_OT_numeric_apply,
)


def register() -> None:
    global _registered
    registered: list[type[bpy.types.PropertyGroup] | type[bpy.types.Operator]] = []
    try:
        for cls in CLASSES:
            bpy.utils.register_class(cls)
            registered.append(cls)
        setattr(
            bpy.types.WindowManager,
            "nurbs_cv_numeric",
            PointerProperty(type=Settings, options={"SKIP_SAVE"}),
        )
        for handlers in (
            bpy.app.handlers.load_pre,
            bpy.app.handlers.undo_pre,
            bpy.app.handlers.redo_pre,
            bpy.app.handlers.save_pre,
        ):
            handlers.append(invalidate)
        _registered = True
        bpy.app.timers.register(watchdog, first_interval=0.1, persistent=True)
    except Exception:
        unregister_registered(registered)
        raise


def unregister_registered(
    classes: list[type[bpy.types.PropertyGroup] | type[bpy.types.Operator]],
) -> None:
    global _registered
    _registered = False
    cancel()
    if bpy.app.timers.is_registered(watchdog):
        bpy.app.timers.unregister(watchdog)
    for handlers in (
        bpy.app.handlers.load_pre,
        bpy.app.handlers.undo_pre,
        bpy.app.handlers.redo_pre,
        bpy.app.handlers.save_pre,
    ):
        if invalidate in handlers:
            handlers.remove(invalidate)
    if hasattr(bpy.types.WindowManager, "nurbs_cv_numeric"):
        delattr(bpy.types.WindowManager, "nurbs_cv_numeric")
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


def unregister() -> None:
    unregister_registered(list(CLASSES))
