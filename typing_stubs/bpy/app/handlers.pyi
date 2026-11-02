# SPDX-License-Identifier: GPL-3.0-or-later
from collections.abc import Callable
from typing import ParamSpec, TypeVar

from ..types import Depsgraph, Scene

P = ParamSpec("P")
R = TypeVar("R")

def persistent(function: Callable[P, R]) -> Callable[P, R]: ...

load_pre: list[Callable[[object], None]]
load_post: list[Callable[[object], None]]
undo_post: list[Callable[[object], None]]
redo_post: list[Callable[[object], None]]
depsgraph_update_post: list[Callable[[Scene, Depsgraph], None]]

undo_pre: list[Callable[[object], None]]
redo_pre: list[Callable[[object], None]]
save_pre: list[Callable[[object], None]]
