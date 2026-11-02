# SPDX-License-Identifier: GPL-3.0-or-later
"""Immutable UI catalogue. No Blender imports or authoritative geometry values."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    id: str
    label: str
    choices: tuple[str, ...]
    default: str


@dataclass(frozen=True)
class Entry:
    id: str
    label: str
    parent: str | None = None
    command: str = ""
    reason: str = "Later milestone; not implemented"
    options: tuple[Option, ...] = ()
    overrides: tuple[tuple[str, str], ...] = ()


CATEGORIES = (
    "Pick",
    "Transform",
    "Paint",
    "Curves",
    "Curve Edit",
    "Object Edit",
    "Surfaces",
    "Surface Edit",
    "Subdivision",
    "Mesh",
    "View",
    "Construction",
    "Locators",
    "Evaluate",
)


def category_id(label: str) -> str:
    return "category." + label.lower().replace(" ", "_")


def catalogue() -> tuple[Entry, ...]:
    entries = [Entry(category_id(label), label, reason="") for label in CATEGORIES]
    groups = {
        "Pick": ("Entity", "CV", "Hull", "All", "Nothing", "Box"),
        "Transform": ("Move", "Rotate", "Scale", "Pivot"),
        "Paint": ("Paint", "Brush Options"),
        "Curve Edit": ("Align", "Rebuild", "Insert Knot", "Reverse"),
        "Object Edit": ("Duplicate", "Delete", "Group"),
        "Surfaces": ("Skin", "Rail", "Revolve", "Square", "Ball Corner"),
        "Surface Edit": ("Align G2", "Trim", "Untrim", "Stitch"),
        "Subdivision": ("Create", "Edit"),
        "Mesh": ("Import", "Convert"),
        "View": ("Wireframe", "Solid", "CVs", "Hulls"),
        "Construction": ("Plane", "Axis", "Grid"),
        "Locators": ("Point", "Distance", "Angle"),
        "Evaluate": ("Curvature", "Continuity", "Zebra"),
    }
    for group, labels in groups.items():
        for label in labels:
            id = group.lower().replace(" ", "_") + "." + label.lower().replace(" ", "_")
            entries.append(Entry(id, label, category_id(group)))
    for i, entry in enumerate(entries):
        if entry.id == "pick.cv":
            entries[i] = Entry(
                entry.id, "CV inspection (read only)", entry.parent, "nurbs_m21.activate", ""
            )
    profile = Option("profile", "Mouse profile", ("AliasMouseXYZ",), "AliasMouseXYZ")
    for i, entry in enumerate(entries):
        if entry.id == "transform.move":
            entries[i] = Entry(
                entry.id,
                entry.label,
                entry.parent,
                "nurbs_m21.move_activate",
                "",
                options=(profile,),
            )
    for axis in ("X", "Y", "Z"):
        entries.append(
            Entry("transform.move." + axis.lower(), axis + " handle (future)", "transform.move")
        )
    fixture = Option("kind", "Fixture", ("LINE", "ARC", "NONPLANAR", "REPEATED"), "LINE")
    entries.append(
        Entry(
            "curves.fixture",
            "Create M1 fixture",
            category_id("Curves"),
            "nurbs_m1.create_fixture",
            "",
            (fixture,),
        )
    )
    for kind in fixture.choices:
        entries.append(
            Entry(
                "curves.fixture." + kind.lower(),
                kind.title(),
                "curves.fixture",
                "nurbs_m1.create_fixture",
                "",
                overrides=(("kind", kind),),
            )
        )
    entries.append(
        Entry("view.refresh", "Refresh M1 display", category_id("View"), "nurbs_m1.refresh", "")
    )
    return tuple(entries)


ENTRIES = catalogue()
MENUS = (
    ("Pick", ("pick.entity", "pick.cv", "pick.hull", "pick.all", "pick.nothing", "pick.box")),
    ("Transform", ("transform.move", "transform.rotate", "transform.scale", "transform.pivot")),
    ("Display", ("view.refresh", "view.wireframe", "view.solid", "view.cvs", "view.hulls")),
)
ALLOWED_COMMANDS = frozenset(
    ("nurbs_m1.create_fixture", "nurbs_m1.refresh", "nurbs_m21.activate", "nurbs_m21.move_activate")
)


def validate(entries: tuple[Entry, ...] = ENTRIES) -> None:
    by_id = {e.id: e for e in entries}
    if len(by_id) != len(entries):
        raise ValueError("Duplicate catalogue ID")
    for entry in entries:
        seen = {entry.id}
        parent = entry.parent
        while parent is not None:
            if parent not in by_id or parent in seen:
                raise ValueError("Missing parent or hierarchy cycle")
            seen.add(parent)
            parent = by_id[parent].parent
        if entry.command and (entry.command not in ALLOWED_COMMANDS or entry.reason):
            raise ValueError("Unapproved or inconsistently enabled command")
        if len({o.id for o in entry.options}) != len(entry.options):
            raise ValueError("Duplicate option")
        for option in entry.options:
            if option.default not in option.choices:
                raise ValueError("Invalid option default")
        if entry.overrides:
            if entry.parent is None:
                raise ValueError("Variant needs parent")
            source = by_id[entry.parent]
            schema = {o.id: o for o in source.options}
            if source.command != entry.command or len(dict(entry.overrides)) != len(
                entry.overrides
            ):
                raise ValueError("Invalid variant binding")
            if any(k not in schema or v not in schema[k].choices for k, v in entry.overrides):
                raise ValueError("Invalid variant option")


def resolve(id: str, options: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
    entry = next(e for e in ENTRIES if e.id == id)
    if not entry.command:
        raise ValueError(entry.reason)
    schema_entry = next(e for e in ENTRIES if e.id == entry.parent) if entry.overrides else entry
    schema = {o.id: o for o in schema_entry.options}
    values = {o.id: o.default for o in schema_entry.options}
    values.update(entry.overrides)
    if options:
        values.update(options)
    if any(k not in schema or v not in schema[k].choices for k, v in values.items()):
        raise ValueError("Invalid tool options")
    return entry.command, values


validate()
for _title, _ids in MENUS:
    if len(_ids) > 8 or any(id not in {e.id for e in ENTRIES} for id in _ids):
        raise ValueError("Invalid menu projection")
