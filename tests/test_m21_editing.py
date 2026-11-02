# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent numeric expectations and copied/immutable native edit boundary."""

import math
import struct
from decimal import Decimal, localcontext

import nurbs_native as n
import pytest
from reference_curves import jet as reference_jet


def bits(x):
    return struct.pack("<d", x)


def fixture():
    d = n.Document("edit", "in", 25.4)
    t = d.begin()
    t.put("a", n.Curve(1, [[6000.0, -0.0, 3.0], [6001.0, 4.0, 5.0]], [1, 2], [0, 0, 1, 1]))
    t.put("b", n.Curve(1, [[0, 0, 0], [1, 2, 3]], [1, 1], [0, 0, 1, 1]))
    return t.commit(d)


def test_decimal_independent_correct_rounding():
    for text in ["6000.001", "0.1", "-0", "1.2345678901234567", "5e-324", "1.7976931348623157e308"]:
        assert bits(n.parse_cv_mm(text)) == bits(float(Decimal(text)))
    for text in ["1e-999", "1e999", "nan", "1,2", "1mm", "1+2", "1e", "0x1p0"]:
        with pytest.raises(n.CvEditError):
            n.parse_cv_mm(text)


def test_relative_absolute_and_private_candidate():
    d = fixture()
    original = d.to_bytes()
    refs = [("a", 0), ("b", 1)]
    base = n.CvEditBase(original, refs, ("a", 0))
    refs.clear()
    draft = base.text([".125", None, "-.5"], [True, False, True])
    assert base.base_bytes == original == d.to_bytes()
    candidate = n.Document.from_bytes(draft.prepare(original))
    assert candidate.get("a").curve.points_mm[0] == [6000.125, -0.0, 2.5]
    assert candidate.get("b").curve.points_mm[1] == [1.125, 2.0, 2.5]
    assert bits(candidate.get("a").curve.points_mm[0][1]) == bits(-0.0)
    assert candidate.revision == d.revision + 1
    assert candidate.source_unit == "in" and candidate.source_to_mm == 25.4
    assert d.to_bytes() == original
    target = base.text(["6000.001", None, None], [True, False, False], absolute=True)
    result = n.Document.from_bytes(target.prepare(original))
    assert bits(result.get("a").curve.points_mm[0][0]) == bits(float(Decimal("6000.001")))
    # UI may evaluate returned immutable curves through the original Rust evaluator.
    replacements = target.replacements
    assert replacements[0][1].evaluate(0, 0).position_mm[0] == 6000.001
    replacements.clear()
    assert len(target.replacements) == 2
    with pytest.raises(AttributeError):
        target.no_change = True
    with pytest.raises(AttributeError):
        base.base_bytes = b"changed"


def test_fresh_drafts_noop_and_unaffected_entity():
    d = fixture()
    base = n.CvEditBase(d.to_bytes(), [("a", 0)], ("a", 0))
    base.translate([1, 0, 0], [True, False, False])
    draft = base.translate([2, 0, 0], [True, False, False])
    result = n.Document.from_bytes(draft.prepare(d.to_bytes()))
    assert result.get("a").curve.points_mm[0][0] == 6002
    assert result.get("b").revision == d.get("b").revision
    assert result.get("b").curve.to_bytes() == d.get("b").curve.to_bytes()
    for draft in [
        base.translate([-0.0, 0, 0], [True] * 3),
        base.text([None, " ", None], [True] * 3),
    ]:
        assert draft.no_change and draft.replacements == []
        assert draft.prepare(d.to_bytes()) == d.to_bytes()


def test_stale_same_revision_and_error_codes():
    d = fixture()
    a = d.begin()
    b = d.begin()
    a.put("a", n.Curve(1, [[7, 0, 0], [8, 0, 0]], [1, 1], [0, 0, 1, 1]))
    b.put("b", n.Curve(1, [[9, 0, 0], [10, 0, 0]], [1, 1], [0, 0, 1, 1]))
    left, right = a.commit(d), b.commit(d)
    assert left.revision == right.revision
    base = n.CvEditBase(left.to_bytes(), [("a", 0)], ("a", 0))
    for delta in [0, 1]:
        with pytest.raises(n.CvEditError) as e:
            base.translate([delta, 0, 0], [True] * 3).prepare(right.to_bytes())
        assert e.value.args[0] == "Stale"
    for delta, code in [(1e-30, "Resolution"), (math.inf, "Range")]:
        with pytest.raises(n.CvEditError) as e:
            base.translate([delta, 0, 0], [True] * 3)
        assert e.value.args[0] == code
    for refs, primary in [
        ([], ("a", 0)),
        ([("a", 0)] * 2, ("a", 0)),
        ([("missing", 0)], ("missing", 0)),
        ([("a", 9)], ("a", 9)),
        ([("a", 0)], ("b", 0)),
    ]:
        with pytest.raises(n.CvEditError) as e:
            n.CvEditBase(d.to_bytes(), refs, primary)
        assert e.value.args[0] == "Invalid"
    with pytest.raises(n.InvalidGeometryError):
        n.CvEditBase(b"invalid bytes", [("a", 0)], ("a", 0))


def test_constraints_limits_and_failed_input_leave_good_draft_unchanged():
    d = fixture()
    base = n.CvEditBase(d.to_bytes(), [("a", 0)], ("a", 0))
    good = base.translate([1, 0, 0], [True, False, False])
    expected = good.prepare(d.to_bytes())
    for fields, mask in [
        (["0", None, None], [False] * 3),
        (["1+2", None, None], [True] * 3),
        (["1" * 129, None, None], [True] * 3),
    ]:
        with pytest.raises(n.CvEditError):
            base.text(fields, mask)
    assert good.prepare(d.to_bytes()) == expected
    with pytest.raises(n.CvEditError) as e:
        n.CvEditBase(d.to_bytes(), [("a", 0)] * 2001, ("a", 0))
    assert e.value.args[0] == "Resource"


def test_edited_rational_curve_against_independent_oracle():
    points = [[0.0, 0.0, 0.0], [100.0, 40.0, 5.0], [180.0, -10.0, 12.0], [220.0, 15.0, 4.0]]
    weights = [1.0, 0.75, 1.5, 1.0]
    knots = [0.0, 0.0, 0.0, 0.5, 1.0, 1.0, 1.0]
    doc = n.Document("oracle")
    tx = doc.begin()
    tx.put("curve", n.Curve(2, points, weights, knots))
    doc = tx.commit(doc)
    base = n.CvEditBase(doc.to_bytes(), [("curve", 1), ("curve", 2)], ("curve", 1))
    draft = base.text(["0.001", "-.125", "2.5"], [True] * 3)
    result = dict(draft.replacements)["curve"]
    expected = [list(p) for p in points]
    with localcontext() as context:
        context.prec = 80
        for index in [1, 2]:
            for axis, delta in enumerate(["0.001", "-.125", "2.5"]):
                expected[index][axis] = float(
                    Decimal.from_float(points[index][axis]) + Decimal(delta)
                )
    for actual, reference in zip(result.points_mm, expected):
        assert [bits(v) for v in actual] == [bits(v) for v in reference]
    for parameter, side in [
        (0.0, None),
        (0.125, None),
        (0.5, "left"),
        (0.5, "right"),
        (0.875, None),
        (1.0, None),
    ]:
        oracle = reference_jet(2, expected, weights, knots, parameter, side)
        jet = result.evaluate(parameter, order=2, side=side)
        for actual, reference, budget in zip(
            [jet.position_mm, jet.first, jet.second], oracle, [1e-11, 1e-9, 1e-7]
        ):
            assert math.dist(actual, reference) <= budget * 220.0
