# SPDX-License-Identifier: GPL-3.0-or-later
"""Narrow declarations for Blender APIs used by M1, not a complete Blender SDK."""

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from typing import Generic, TypeVar

from mathutils import Matrix

T = TypeVar("T")

class ID:
    name: str
    users: int
    def __getitem__(self, key: str) -> object: ...
    def __setitem__(self, key: str, value: object) -> None: ...
    def __contains__(self, key: str) -> bool: ...
    def get(self, key: str, default: object = None) -> object: ...
    def pop(self, key: str, default: object = None) -> object: ...

class NamedCollection(Generic[T]):
    def __iter__(self) -> Iterator[T]: ...
    def __len__(self) -> int: ...
    def __contains__(self, value: object) -> bool: ...
    def __getitem__(self, name: str) -> T: ...
    def get(self, name: str) -> T | None: ...

class UnitSettings:
    system: str
    scale_length: float

class Scene(ID):
    def as_pointer(self) -> int: ...
    unit_settings: UnitSettings
    collection: Collection

class CollectionChildren(NamedCollection[Collection]):
    def link(self, collection: Collection) -> None: ...
    def unlink(self, collection: Collection) -> None: ...

class CollectionObjects(NamedCollection[Object]):
    def link(self, obj: Object) -> None: ...

class Collection(ID):
    objects: CollectionObjects
    children: CollectionChildren

class SplinePoint:
    co: Sequence[float]

class SplinePoints:
    def add(self, count: int) -> None: ...
    def __iter__(self) -> Iterator[SplinePoint]: ...

class Spline:
    points: SplinePoints

class Splines:
    def new(self, type: str) -> Spline: ...

class Curve(ID):
    dimensions: str
    resolution_u: int
    bevel_depth: float
    bevel_resolution: int
    splines: Splines

class Object(ID):
    data: ID | None
    users_collection: Sequence[Collection]
    color: Sequence[float]
    def visible_get(self) -> bool: ...
    def visible_in_viewport_get(self, viewport: SpaceView3D) -> bool: ...
    def select_get(self) -> bool: ...
    def select_set(self, state: bool) -> None: ...

class ViewLayerObjects(NamedCollection[Object]):
    active: Object | None

class ViewLayer:
    objects: ViewLayerObjects
    def update(self) -> None: ...

class Event:
    type: str
    value: str
    mouse_x: int
    mouse_y: int
    mouse_region_x: int
    mouse_region_y: int
    ctrl: bool
    shift: bool
    alt: bool
    oskey: bool

class Depsgraph: ...

class WindowManager:
    windows: Sequence[Window]
    def modal_handler_add(self, operator: Operator) -> None: ...
    def event_timer_add(self, time_step: float, *, window: Window) -> Timer: ...
    def event_timer_remove(self, timer: Timer) -> None: ...
    keyconfigs: KeyConfigs
    def invoke_props_dialog(self, operator: Operator) -> set[str]: ...

class Context:
    def temp_override(
        self, *, window: Window, area: Area, region: Region
    ) -> AbstractContextManager[None]: ...
    window: Window | None
    preferences: Preferences
    space_data: object
    area: Area | None
    region: Region | None
    workspace: Workspace
    scene: Scene
    mode: str
    view_layer: ViewLayer
    window_manager: WindowManager

class UILayout:
    def label(self, *, text: str, icon: str = "NONE") -> None: ...
    enabled: bool
    def prop(self, data: object, property: str) -> None: ...
    def row(self) -> UILayout: ...
    def column(self) -> UILayout: ...
    def box(self) -> UILayout: ...
    def menu_pie(self) -> UILayout: ...
    def operator(
        self, operator: str, *, text: str = "", icon: str = "NONE"
    ) -> OperatorProperties: ...

class PropertyGroup: ...

class Operator:
    layout: UILayout
    bl_idname: str
    bl_label: str
    bl_options: set[str]
    def report(self, type: set[str], message: str) -> None: ...

class Panel:
    bl_label: str
    bl_idname: str
    bl_space_type: str
    bl_region_type: str
    bl_category: str
    layout: UILayout

class OperatorProperties:
    entity_id: str
    action_id: str
    fixture_kind: str
    name: str

class Area:
    regions: Sequence[Region]
    def tag_redraw(self) -> None: ...
    type: str

class Region:
    x: int
    y: int
    width: int
    height: int
    type: str

class WorkSpaceTool:
    idname: str

class WorkspaceTools:
    def from_space_view3d_mode(
        self, mode: str, *, create: bool = False
    ) -> WorkSpaceTool | None: ...

class Workspace:
    tools: WorkspaceTools

class Menu:
    layout: UILayout

class KeyMapItem:
    idname: str
    key_modifier: str
    active: bool
    value: str
    type: str
    any: bool
    ctrl: bool
    shift: bool
    alt: bool
    oskey: bool
    is_user_modified: bool

class KeyMap:
    name: str
    space_type: str
    keymap_items: Sequence[KeyMapItem]

class KeyConfig:
    keymaps: Sequence[KeyMap]

class KeyConfigs:
    default: KeyConfig | None
    user: KeyConfig | None
    addon: KeyConfig | None

class Overlay:
    show_overlays: bool

class SpaceView3D:
    region_3d: RegionView3D
    overlay: Overlay
    @staticmethod
    def draw_handler_add(
        callback: Callable[[], None], args: tuple[()], region_type: str, draw_type: str
    ) -> object: ...
    @staticmethod
    def draw_handler_remove(handler: object, region_type: str) -> None: ...

class Window:
    screen: Screen

class Screen:
    areas: Sequence[Area]

class Timer: ...

class SystemPreferences:
    ui_scale: float

class Preferences:
    system: SystemPreferences

class RegionView3D:
    perspective_matrix: Matrix
