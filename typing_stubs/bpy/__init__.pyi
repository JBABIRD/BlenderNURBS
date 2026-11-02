# SPDX-License-Identifier: GPL-3.0-or-later
from . import ops as ops
from . import types as types
from . import utils as utils
from .types import Collection, Context, Curve, NamedCollection, Object, Scene

class Curves(NamedCollection[Curve]):
    def new(self, name: str, type: str) -> Curve: ...
    def remove(self, curve: Curve) -> None: ...

class Objects(NamedCollection[Object]):
    def new(self, name: str, data: Curve) -> Object: ...
    def remove(self, obj: Object, *, do_unlink: bool = False) -> None: ...

class Collections(NamedCollection[Collection]):
    def new(self, name: str) -> Collection: ...
    def remove(self, collection: Collection) -> None: ...

class Data:
    curves: Curves
    objects: Objects
    collections: Collections
    scenes: NamedCollection[Scene]

context: Context
data: Data
