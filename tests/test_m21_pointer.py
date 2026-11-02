# SPDX-License-Identifier: GPL-3.0-or-later
"""Analytic ray/constraint expectations independent of production matrix inversion."""

import importlib.util
import math
import sys
from pathlib import Path

import nurbs_native as n
import pytest
from reference_pointer import delta as decimal_delta

IDENTITY = [[float(i == j) for j in range(4)] for i in range(4)]


def base():
    d = n.Document("pointer")
    tx = d.begin()
    tx.put("a", n.Curve(1, [[0, -0.0, 0], [100, 50, 0]], [1, 1], [0, 0, 1, 1]))
    d = tx.commit(d)
    return d, n.CvEditBase(d.to_bytes(), [("a", 0)], ("a", 0))


@pytest.mark.parametrize("angle", [-1.1, -0.25, 0.0, 0.3, 1.4])
def test_rotated_orthographic_against_closed_form(angle):
    c, s = math.cos(angle), math.sin(angle)
    matrix = [[c, -s, 0, 0.15], [s, c, 0, -0.2], [0, 0, 1, 0], [0, 0, 0, 1]]
    d, b = base()
    view = n.CvPointerView(matrix, [400, 200], 1000)
    # Inverse of a 2-D rotation, analytically; no inversion/constraint helper shared.
    dx, dy = 2 * 37 / 400, 2 * (-13) / 200
    expected = ((c * dx + s * dy) * 1000, (-s * dx + c * dy) * 1000, 0)
    for constraint, mask in [
        ("X", [1, 0, 0]),
        ("Y", [0, 1, 0]),
        ("XY", [1, 1, 0]),
        ("VIEW", [1, 1, 1]),
    ]:
        result = b.pointer(view, [200, 100], [237, 87], constraint)
        for actual, value, enabled in zip(result.delta_mm, expected, mask):
            assert abs(actual - (value if enabled else 0)) < 1e-9
        candidate = n.Document.from_bytes(result.draft.prepare(d.to_bytes()))
        assert candidate.get("a").curve.points_mm[1] == [100, 50, 0]
    assert b.base_bytes == d.to_bytes()


@pytest.mark.parametrize("depth", [0.1, 1, 6, 20])
def test_perspective_view_plane_against_pinhole_geometry(depth):
    near, far = 0.01, 100.0
    fx, fy = 2.0, 1.5
    p = [
        [fx, 0, 0, 0],
        [0, fy, 0, 0],
        [0, 0, -(far + near) / (far - near), -2 * far * near / (far - near)],
        [0, 0, -1, 0],
    ]
    d = n.Document("perspective")
    tx = d.begin()
    tx.put("a", n.Curve(1, [[0, 0, -depth * 1000], [100, 50, -depth * 1000]], [1, 1], [0, 0, 1, 1]))
    d = tx.commit(d)
    b = n.CvEditBase(d.to_bytes(), [("a", 0)], ("a", 0))
    result = b.pointer(n.CvPointerView(p, [800, 600], 1000), [400, 300], [420, 290], "VIEW")
    expected = [2 * 20 / 800 * depth / fx * 1000, 2 * (-10) / 600 * depth / fy * 1000, 0]
    assert math.dist(result.delta_mm, expected) < 1e-8


def test_input_rejection_and_frozen_results():
    d, b = base()
    view = n.CvPointerView(IDENTITY, [200, 200], 1000)
    for constraint in ["Z", "XZ", "YZ"]:
        with pytest.raises(n.CvEditError) as error:
            b.pointer(view, [100, 100], [110, 120], constraint)
        assert error.value.args[0] == "Singular"
    for constraint in ["fake", ""]:
        with pytest.raises(n.CvEditError):
            b.pointer(view, [100, 100], [110, 120], constraint)
    with pytest.raises(n.CvEditError):
        n.CvPointerView([[0] * 4] * 4, [200, 200], 1)
    with pytest.raises(n.CvEditError):
        b.pointer(view, [math.nan, 100], [110, 120], "X")
    result = b.pointer(view, [100, 100], [120, 100], "X")
    delta = result.delta_mm
    delta.clear()
    assert result.delta_mm == pytest.approx([200, 0, 0], abs=1e-12)
    with pytest.raises(AttributeError):
        result.delta_mm = [1, 2, 3]
    assert b.base_bytes == d.to_bytes()


def test_pointer_session_blocks_stale_constraint_and_flushes_latest():
    path = Path(__file__).resolve().parents[1] / "adapters/blender_nurbs/cv_session.py"
    spec = importlib.util.spec_from_file_location("pointer_session_contract", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    d, _ = base()
    session = module.Session(d.to_bytes(), (("a", 0),), ("a", 0))
    view = n.CvPointerView(IDENTITY, [200, 200], 1000)
    good = module.PointerIntent(view, (100, 100), (110, 100), "X")
    assert session.update(good)
    draft = session.draft
    assert not session.update(module.PointerIntent(view, (100, 100), (110, 100), "Z"))
    assert not session.valid and session.draft is draft
    for i in range(1000):
        assert session.update(module.PointerIntent(view, (100, 100), (100 + i / 100, 100), "X"))
    final = module.PointerIntent(view, (100, 100), (120, 100), "X")
    result = session.prepare(d.to_bytes(), final)
    expected = (
        n.CvEditBase(d.to_bytes(), [("a", 0)], ("a", 0))
        .pointer(view, [100, 100], [120, 100], "X")
        .draft.prepare(d.to_bytes())
    )
    assert result == expected
    session.close()
    with pytest.raises(ValueError):
        session.prepare(d.to_bytes(), final)


def test_near_parallel_axis_guard_is_explicit_and_separate_from_kernel():
    _, b = base()
    for angle, blocked in [(1e-5, True), (1e-3, False)]:
        c, s = math.cos(angle), math.sin(angle)
        matrix = [[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]]
        view = n.CvPointerView(matrix, [200, 200], 1000)
        if blocked:
            with pytest.raises(n.CvEditError) as error:
                b.pointer(view, [100, 100], [100, 100.00001], "Z")
            assert error.value.args[0] == "Singular" and "parallel" in str(error.value)
        else:
            result = b.pointer(view, [100, 100], [100, 100.00001], "Z")
            assert math.isfinite(result.delta_mm[2])
            assert result.delta_mm[:2] == [0.0, 0.0]


def test_underflow_and_extreme_view_condition_do_not_report_noop():
    _, b = base()
    tiny = n.CvPointerView(IDENTITY, [200, 200], float.fromhex("0x0.0000000000001p-1022"))
    with pytest.raises(n.CvEditError) as error:
        b.pointer(tiny, [100, 100], [110, 100], "X")
    assert error.value.args[0] == "Range"
    offset = [row[:] for row in IDENTITY]
    offset[0][3] = 1e16
    with pytest.raises(n.CvEditError) as error:
        n.CvPointerView(offset, [200, 200], 1000)
    assert error.value.args[0] == "Singular"


@pytest.mark.parametrize("constraint", ["X", "Y", "XY", "VIEW"])
def test_general_projective_matrix_against_decimal_determinant_oracle(constraint):
    matrix = [
        [0.7, 0.2, 0.1, 0.15],
        [-0.3, 0.8, 0.05, -0.1],
        [0.01, -0.02, 1.2, 0.1],
        [0.1, 0.2, 0.03, 1.0],
    ]
    d, b = base()
    view = n.CvPointerView(matrix, [800, 600], 1000)
    start, current = [350, 280], [410, 310]
    actual = b.pointer(view, start, current, constraint).delta_mm
    expected = decimal_delta(matrix, [800, 600], 1000, [0, 0, 0], start, current, constraint)
    assert math.dist(actual, expected) < 1e-8
    assert b.base_bytes == d.to_bytes()
