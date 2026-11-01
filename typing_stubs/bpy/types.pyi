# SPDX-License-Identifier: GPL-3.0-or-later
"""Narrow declarations for Blender APIs used by M1, not a complete Blender SDK."""

from collections.abc import Iterator, Sequence
from typing import Generic, TypeVar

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
    def select_get(self) -> bool: ...
    def select_set(self, state: bool) -> None: ...

class ViewLayerObjects(NamedCollection[Object]):
    active: Object | None

class ViewLayer:
    objects: ViewLayerObjects
    def update(self) -> None: ...

class Event: ...
class Depsgraph: ...

class WindowManager:
    def invoke_props_dialog(self, operator: Operator) -> set[str]: ...

class Context:
    scene: Scene
    mode: str
    view_layer: ViewLayer
    window_manager: WindowManager

class UILayout:
    def label(self, *, text: str, icon: str = "NONE") -> None: ...
    def operator(self, operator: str) -> object: ...

class Operator:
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
