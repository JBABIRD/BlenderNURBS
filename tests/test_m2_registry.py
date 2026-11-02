# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure catalogue validation without importing Blender or the native extension."""

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / "adapters/blender_nurbs/tool_registry.py"
spec = importlib.util.spec_from_file_location("m2_registry", path)
assert spec and spec.loader
registry = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = registry
spec.loader.exec_module(registry)


def test_complete_category_order():
    assert tuple(e.label for e in registry.ENTRIES if e.parent is None) == (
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


def test_only_m1_and_variants_resolve():
    for entry in registry.ENTRIES:
        if entry.command:
            command, options = registry.resolve(entry.id)
            assert command in registry.ALLOWED_COMMANDS
            if entry.overrides:
                assert options == dict(entry.overrides)
        elif entry.parent:
            with pytest.raises(ValueError, match="Later milestone"):
                registry.resolve(entry.id)


@pytest.mark.parametrize("defect", ["duplicate", "cycle", "missing", "option", "command"])
def test_reject_invalid_registry(defect):
    entries = list(registry.ENTRIES)
    if defect == "duplicate":
        entries.append(entries[0])
    elif defect == "cycle":
        entries[0] = replace(entries[0], parent=entries[0].id)
    elif defect == "missing":
        entries[0] = replace(entries[0], parent="absent")
    elif defect == "option":
        i = next(i for i, e in enumerate(entries) if e.overrides)
        entries[i] = replace(entries[i], overrides=(("kind", "INVALID"),))
    else:
        entries[0] = replace(entries[0], command="transform.translate")
    with pytest.raises(ValueError):
        registry.validate(tuple(entries))


def test_options_repoll_and_menu_identity():
    with pytest.raises(ValueError):
        registry.resolve("curves.fixture", {"kind": "INVALID"})
    with pytest.raises(ValueError):
        registry.resolve("view.refresh", {"unexpected": "value"})
    for title, ids in registry.MENUS:
        assert len(ids) <= 8
        for id in ids:
            assert sum(e.id == id for e in registry.ENTRIES) == 1
