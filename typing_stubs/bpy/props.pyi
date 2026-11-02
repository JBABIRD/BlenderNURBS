# SPDX-License-Identifier: GPL-3.0-or-later
from collections.abc import Callable, Sequence

from .types import Context, PropertyGroup

class PropertyDeferred: ...

def EnumProperty(
    *,
    name: str = "",
    items: Sequence[tuple[str, str, str]],
    options: set[str] = ...,
    update: Callable[[object, Context], None] | None = ...,
) -> PropertyDeferred: ...
def StringProperty(
    *,
    default: str = "",
    name: str = "",
    description: str = "",
    options: set[str] = ...,
    update: Callable[[object, Context], None] | None = ...,
) -> PropertyDeferred: ...
def PointerProperty(*, type: type[PropertyGroup], options: set[str] = ...) -> PropertyDeferred: ...
