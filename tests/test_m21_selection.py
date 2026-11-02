# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only CV state tests independent of Blender and the native extension."""

import importlib.util
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / "adapters/blender_nurbs/cv_selection.py"
spec = importlib.util.spec_from_file_location("cv_selection_contract", path)
assert spec and spec.loader
cv = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cv
spec.loader.exec_module(cv)


def snapshot(**changes):
    entity = cv.EntityView(
        "a", 0, 1, (0.0, 0.0, 1.0, 1.0), ((6000.001, 0.0, 0.0), (6500.001, 0.0, 0.0)), (1.0, 1.0)
    )
    return replace(cv.Snapshot("doc", 0, b"exact native base", (entity,)), **changes)


def test_replace_add_remove_and_primary_are_independent_of_objects():
    base = snapshot()
    a, b = cv.CVRef("a", 0), cv.CVRef("a", 1)
    selection = cv.Selection().apply(base, (a,), "replace")
    selection = selection.apply(base, (b, a), "add")
    assert selection.refs == (a, b) and selection.primary == a
    selection = selection.apply(base, (a,), "remove")
    assert selection.refs == (b,) and selection.primary == b
    assert selection.apply(base, (), "replace") == cv.Selection()
    assert base.base_bytes == b"exact native base"


def test_deduplication_is_gui_intent_only():
    base = snapshot()
    a = cv.CVRef("a", 0)
    assert cv.Selection().apply(base, (a, a), "replace").refs == (a,)
    with pytest.raises(ValueError):
        cv.Selection((a, a), a)


@pytest.mark.parametrize("ref", [cv.CVRef("a", -1), cv.CVRef("a", 2), cv.CVRef("missing", 0)])
def test_invalid_references_fail_without_partial_state(ref):
    selection = cv.Selection()
    with pytest.raises(ValueError):
        selection.apply(snapshot(), (ref,), "add")
    assert selection == cv.Selection()


def test_readout_values_and_base_are_immutable_native_values():
    base = snapshot()
    assert base.entities[0].points_mm[0][0].hex() == float("6000.001").hex()
    assert repr(base.entities[0].points_mm[0][0]) == "6000.001"
    with pytest.raises(FrozenInstanceError):
        base.revision = 123
    with pytest.raises(TypeError):
        replace(base, base_bytes=bytearray(b"mutable"))
    with pytest.raises(TypeError):
        replace(base.entities[0], points_mm=[[1, 2, 3]])


def test_same_revision_does_not_replace_exact_base_identity():
    old = snapshot()
    new = replace(old, base_bytes=b"different exact bytes at same revision")
    assert old.revision == new.revision and old.base_bytes != new.base_bytes


def test_rebind_only_matching_document_and_topology():
    old = snapshot()
    ref = cv.CVRef("a", 0)
    selection = cv.Selection((ref,), ref)
    moved = replace(old.entities[0], revision=1, points_mm=((6001.0, 0, 0), (6501.0, 0, 0)))
    new = replace(old, revision=1, base_bytes=b"new native bytes", entities=(moved,))
    assert selection.rebind(old, new) == selection
    assert selection.rebind(old, replace(new, document_id="other")) == cv.Selection()
    assert selection.rebind(old, replace(new, entities=())) == cv.Selection()
    changed = replace(moved, knots=(-0.0, 0.0, 1.0, 1.0))
    assert selection.rebind(old, replace(new, entities=(changed,))) == cv.Selection()


def test_hit_order_is_distance_depth_then_stable_identity():
    a, b, c = cv.CVRef("a", 0), cv.CVRef("b", 0), cv.CVRef("c", 0)
    points = ((c, 10, 10, 0.5), (b, 10, 10, 0.1), (a, 10, 10, 0.1))
    assert cv.ranked_hits(points, 10, 10, 8) == (a, b, c)
    assert cv.ranked_hits(points, 100, 100, 8) == ()


def test_box_is_through_inclusive_and_order_independent():
    a, b = cv.CVRef("a", 0), cv.CVRef("b", 0)
    points = ((b, 20, 20, 0.9), (a, 10, 10, -0.9))
    assert cv.box_refs(points, (20, 20), (10, 10)) == (a, b)


def test_selection_and_eligibility_caps_are_explicit():
    refs = tuple(cv.CVRef("a", i) for i in range(cv.MAX_SELECTED + 1))
    with pytest.raises(ValueError):
        cv.Selection(refs, refs[-1])
    base = snapshot()
    large = replace(base.entities[0], points_mm=((0, 0, 0),) * (cv.MAX_CVS + 1))
    with pytest.raises(ValueError):
        replace(base, entities=(large,))


def test_primary_must_be_in_selection():
    with pytest.raises(ValueError):
        cv.Selection((cv.CVRef("a", 0),), cv.CVRef("a", 1))
