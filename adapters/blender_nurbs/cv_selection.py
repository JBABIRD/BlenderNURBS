# SPDX-License-Identifier: GPL-3.0-or-later
"""Immutable, host-independent read-only CV selection contracts (M2.1 P0/P1).

Coordinates are copied native f64 mm values. This module never edits or publishes
geometry. Future edit requests must retain and compare Snapshot.base_bytes exactly.
"""

import struct
from dataclasses import dataclass
from typing import Literal

MAX_CVS = 10_000
MAX_SELECTED = 2_000
Mode = Literal["replace", "add", "remove"]


@dataclass(frozen=True, order=True)
class CVRef:
    entity_id: str
    index: int


@dataclass(frozen=True)
class EntityView:
    id: str
    revision: int
    degree: int
    knots: tuple[float, ...]
    points_mm: tuple[tuple[float, float, float], ...]
    weights: tuple[float, ...]

    def __post_init__(self) -> None:
        if not (
            isinstance(self.points_mm, tuple)
            and isinstance(self.weights, tuple)
            and isinstance(self.knots, tuple)
            and all(isinstance(p, tuple) for p in self.points_mm)
        ):
            raise TypeError("EntityView requires immutable native-value tuples")

    @property
    def topology(self) -> tuple[int, int, bytes]:
        return self.degree, len(self.points_mm), struct.pack(f"<{len(self.knots)}d", *self.knots)


@dataclass(frozen=True)
class Snapshot:
    document_id: str
    revision: int
    base_bytes: bytes
    entities: tuple[EntityView, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.base_bytes, bytes) or not isinstance(self.entities, tuple):
            raise TypeError("Snapshot requires immutable native bytes and entity tuples")
        if sum(len(e.points_mm) for e in self.entities) > MAX_CVS:
            raise ValueError("CV inspection limit: 10,000 document CVs")
        if len({e.id for e in self.entities}) != len(self.entities):
            raise ValueError("Duplicate entity ID")

    def entity(self, id: str) -> EntityView:
        entity = next((e for e in self.entities if e.id == id), None)
        if entity is None:
            raise ValueError("CV refers to a missing entity")
        return entity

    def validate(self, ref: CVRef) -> None:
        try:
            entity = self.entity(ref.entity_id)
        except StopIteration as exc:
            raise ValueError("CV refers to a missing entity") from exc
        if ref.index < 0 or ref.index >= len(entity.points_mm):
            raise ValueError("CV index is outside the captured topology")


@dataclass(frozen=True)
class Selection:
    refs: tuple[CVRef, ...] = ()
    primary: CVRef | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.refs, tuple):
            raise TypeError("Selection refs must be immutable")
        if len(self.refs) > MAX_SELECTED or len(set(self.refs)) != len(self.refs):
            raise ValueError("Invalid selection count or duplicate refs")
        if (self.primary is None) != (not self.refs) or (
            self.primary and self.primary not in self.refs
        ):
            raise ValueError("Primary CV must belong to the selection")

    def apply(self, snapshot: Snapshot, refs: tuple[CVRef, ...], mode: Mode) -> "Selection":
        unique = tuple(dict.fromkeys(refs))
        for ref in unique:
            snapshot.validate(ref)
        if mode == "replace":
            result = unique
        elif mode == "add":
            result = tuple(dict.fromkeys(self.refs + unique))
        elif mode == "remove":
            result = tuple(ref for ref in self.refs if ref not in unique)
        else:
            raise ValueError("Unknown selection mode")
        if len(result) > MAX_SELECTED:
            raise ValueError("CV selection limit: 2,000 selected CVs")
        primary = unique[-1] if unique and mode != "remove" else self.primary
        if primary not in result:
            primary = result[-1] if result else None
        return Selection(result, primary)

    def rebind(self, old: Snapshot, new: Snapshot) -> "Selection":
        if old.document_id != new.document_id:
            return Selection()
        for ref in self.refs:
            old.validate(ref)
        entities = {e.id: e for e in new.entities}
        valid = tuple(
            ref
            for ref in self.refs
            if ref.entity_id in entities
            and old.entity(ref.entity_id).topology == entities[ref.entity_id].topology
            and ref.index < len(entities[ref.entity_id].points_mm)
        )
        primary = self.primary if self.primary in valid else (valid[-1] if valid else None)
        return Selection(valid, primary)


def ranked_hits(
    points: tuple[tuple[CVRef, float, float, float], ...], x: float, y: float, radius: float
) -> tuple[CVRef, ...]:
    """Screen-only hit ordering: distance, depth, stable entity/index identity."""
    ranked = [
        ((px - x) ** 2 + (py - y) ** 2, depth, ref)
        for ref, px, py, depth in points
        if (px - x) ** 2 + (py - y) ** 2 <= radius**2
    ]
    return tuple(row[2] for row in sorted(ranked))


def box_refs(
    points: tuple[tuple[CVRef, float, float, float], ...],
    start: tuple[float, float],
    end: tuple[float, float],
) -> tuple[CVRef, ...]:
    left, right = sorted((start[0], end[0]))
    bottom, top = sorted((start[1], end[1]))
    return tuple(
        sorted(ref for ref, x, y, _ in points if left <= x <= right and bottom <= y <= top)
    )
