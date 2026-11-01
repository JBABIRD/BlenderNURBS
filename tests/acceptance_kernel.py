# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent acceptance-only numerical/contract probes; no production helpers.

Decimal references use 100 digits and product-rule differentiation of a recursive
piecewise polynomial. This is independently written review code, not the existing
scalar oracle and not a production algorithm.
"""

import hashlib
import importlib
import io
import json
import math
import random
import struct
import subprocess
import sys
import unittest
import zlib
from decimal import Decimal, localcontext
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT / "artifacts/acceptance/kernel"
OUT.mkdir(parents=True, exist_ok=True)
MODULE_ROOT = (
    Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "artifacts/m1-completion/extracted"
)
sys.path[:0] = [str(MODULE_ROOT), str(ROOT / "tests")]
native = importlib.import_module("nurbs_native")


def dec(value):
    return Decimal.from_float(float(value))


def reference(curve, parameter, side=None):
    with localcontext() as context:
        context.prec = 100
        knots = list(map(dec, curve.knots))
        u = dec(parameter)
        p, n = curve.degree, len(curve.points_mm)
        left = parameter == curve.domain[1] or side == "left"
        spans = [
            i
            for i in range(p, n)
            if (knots[i] < u <= knots[i + 1] if left else knots[i] <= u < knots[i + 1])
        ]
        span = spans[0]

        @lru_cache(None)
        def basis(i, d):
            if d == 0:
                return (Decimal(int(i == span)), Decimal(0), Decimal(0))
            result = [Decimal(0)] * 3
            dl, dr = knots[i + d] - knots[i], knots[i + d + 1] - knots[i + 1]
            if dl:
                value, first, second = basis(i, d - 1)
                a = (u - knots[i]) / dl
                result[0] += a * value
                result[1] += value / dl + a * first
                result[2] += 2 * first / dl + a * second
            if dr:
                value, first, second = basis(i + 1, d - 1)
                a = (knots[i + d + 1] - u) / dr
                result[0] += a * value
                result[1] += -value / dr + a * first
                result[2] += -2 * first / dr + a * second
            return tuple(result)

        h = [[Decimal(0)] * 4 for _ in range(3)]
        for i, (point, weight) in enumerate(zip(curve.points_mm, curve.weights)):
            weighted = [dec(x) * dec(weight) for x in point] + [dec(weight)]
            for order, value in enumerate(basis(i, p)):
                for axis in range(4):
                    h[order][axis] += value * weighted[axis]
        output = [[Decimal(0)] * 3 for _ in range(3)]
        for axis in range(3):
            output[0][axis] = h[0][axis] / h[0][3]
            output[1][axis] = (h[1][axis] - h[1][3] * output[0][axis]) / h[0][3]
            output[2][axis] = (
                h[2][axis] - 2 * h[1][3] * output[1][axis] - h[2][3] * output[0][axis]
            ) / h[0][3]
        return output


def probe(curve, parameter, length, side=None, order=2, category="well_conditioned"):
    ratio = max(curve.weights) / min(curve.weights)
    row = dict(
        category=category,
        degree=curve.degree,
        parameter=parameter,
        side=side,
        requested_order=order,
        characteristic_length_mm=length,
        points_mm=curve.points_mm,
        weights=curve.weights,
        knots=curve.knots,
        weight_ratio=ratio if math.isfinite(ratio) else "greater than f64 range",
    )
    expected = reference(curve, parameter, side)
    try:
        actual = curve.evaluate(parameter, order=order, side=side)
    except (ValueError, ArithmeticError) as error:
        row.update(status="rejected", error_type=type(error).__name__, error=str(error))
        return row
    rows = (actual.position_mm, actual.first, actual.second)
    width = dec(curve.domain[1]) - dec(curve.domain[0])
    errors = []
    physical = []
    for i in range(order + 1):
        residual = max(abs(dec(x) - y) for x, y in zip(rows[i], expected[i]))
        physical.append(float(residual))
        errors.append(float(residual * width**i / dec(length)))
    row.update(
        status="success",
        actual=[list(x) if x is not None else None for x in rows],
        expected=[[str(x) for x in values] for values in expected],
        physical_residuals=physical,
        normalized_residuals=errors,
        within_budgets=all(error <= budget for error, budget in zip(errors, (1e-11, 1e-9, 1e-7))),
    )
    return row


def main():
    rng = random.Random(420261101)
    observations = []
    for degree in range(1, 6):
        for dimensions in (0.1, 1000.0, 6000.0, 20000.0):
            n = degree + 4
            points = [
                [rng.uniform(-dimensions / 2, dimensions / 2) for _ in range(3)] for _ in range(n)
            ]
            weights = [rng.uniform(0.5, 2) for _ in range(n)]
            knots = [-3] * (degree + 1) + [-1.5, 0, 1] + [3] * (degree + 1)
            curve = native.Curve(degree, points, weights, knots)
            for parameter, side in (
                (-3, None),
                (-2.75, None),
                (-1.5, "left"),
                (-1.5, "right"),
                (-0.5, None),
                (0, "left"),
                (0, "right"),
                (2.9, None),
                (3, None),
            ):
                observations.append(probe(curve, parameter, dimensions, side))
        # Maximum interior multiplicity p+1: discontinuous spans, exact sided derivatives.
        count = 2 * (degree + 1)
        curve = native.Curve(
            degree,
            [[rng.uniform(-3000, 3000) for _ in range(3)] for _ in range(count)],
            [rng.uniform(0.5, 2) for _ in range(count)],
            [0] * (degree + 1) + [0.5] * (degree + 1) + [1] * (degree + 1),
        )
        observations += [probe(curve, 0.5, 6000, side) for side in ("left", "right")]
    extremes = [
        (1e-300, [1.0, 1e-100], "tiny_dimension_weighted"),
        (5000.0, [1.0, 1e-320], "automotive_subnormal_weight"),
        (1e200, [1.0, 2.0], "huge_dimension"),
        (5000.0, [1e-300, 1e300], "ratio_normalization_underflow"),
    ]
    for size, weights, name in extremes:
        curve = native.Curve(1, [[size, 0, 0], [2 * size, 0, 0]], weights, [0, 0, 1, 1])
        for u in (0, 0.25, 0.5, 1):
            observations.append(probe(curve, u, size, order=0, category=name))
    # Global weight scaling must not hide coefficient rounding in an isolated span.
    # All inputs are finite; active weights are subnormal only relative to an inactive weight.
    coefficient_curve = native.Curve(
        1,
        [[-1000, 0, 0], [-500, 0, 0], [0, 0, 0], [1000.123456789, 0, 0]],
        [1, 1, 1e-320, 2e-320],
        [0, 0, 0.5, 0.5, 1, 1],
    )
    observations += [
        probe(coefficient_curve, u, 2000, order=0, category="subnormal_active_span_coefficients")
        for u in (0.61, 0.7, 0.83, 0.99)
    ]
    # Large offsets have an explicit local-frame policy but no current conditioning diagnostic.
    offset = 1e14
    curve = native.Curve(
        2,
        [[offset - 1000, 0, 0], [offset, 1500, 200], [offset + 1000, 0, 0]],
        [1, 0.7, 1],
        [0, 0, 0, 1, 1, 1],
    )
    observations.append(probe(curve, 0.37, 2000, category="large_world_offset"))

    # Contract classifications and immutability are checked independently.
    contracts = []

    def expect_error(name, exception, call):
        try:
            call()
        except exception as error:
            contracts.append(dict(case=name, status="pass", classification=type(error).__name__))
        except Exception as error:
            contracts.append(
                dict(
                    case=name, status="fail", classification=type(error).__name__, error=str(error)
                )
            )
        else:
            contracts.append(dict(case=name, status="fail", error="unexpected success"))

    base = native.Curve(1, [[0, 0, 0], [5000, 0, 0]], [1, 1], [0, 0, 1, 1])
    expect_error(
        "negative_degree",
        native.InvalidGeometryError,
        lambda: native.Curve(-1, base.points_mm, base.weights, base.knots),
    )
    expect_error(
        "zero_weight",
        native.InvalidGeometryError,
        lambda: native.Curve(1, base.points_mm, [0, 1], base.knots),
    )
    expect_error(
        "nan_coordinate",
        native.InvalidGeometryError,
        lambda: native.Curve(1, [[math.nan, 0, 0], [1, 0, 0]], [1, 1], base.knots),
    )
    expect_error(
        "malformed_point_dimension",
        native.InvalidGeometryError,
        lambda: native.Curve(1, [[0, 0], [1, 0]], [1, 1], base.knots),
    )
    expect_error(
        "negative_derivative_order",
        native.InvalidGeometryError,
        lambda: base.evaluate(0.5, order=-1),
    )
    expect_error("bad_side", native.InvalidGeometryError, lambda: base.evaluate(0.5, side="both"))
    expect_error("nan_parameter", native.InvalidGeometryError, lambda: base.evaluate(math.nan))
    expect_error(
        "periodic",
        native.UnsupportedGeometryError,
        lambda: native.Curve(1, base.points_mm, base.weights, base.knots, periodic=True),
    )
    constant = native.Curve(2, [[5000, 1000, -200]] * 3, [1, 0.3, 2], [0, 0, 0, 1, 1, 1])
    diag = native.endpoint_diagnostic(constant, base)
    contracts.append(
        dict(
            case="degenerate_endpoint",
            status="pass" if diag.status == "singular" and diag.angle_rad is None else "fail",
            classification=diag.status,
            gap_mm=diag.gap_mm,
        )
    )
    payload = base.to_bytes()
    copy = native.Curve.from_bytes(payload)
    contracts.append(
        dict(case="lossless_curve_bits", status="pass" if copy.to_bytes() == payload else "fail")
    )
    for index in range(len(payload)):
        damaged = bytearray(payload)
        damaged[index] ^= 1
        expect_error(
            f"corruption_byte_{index}",
            native.InvalidGeometryError,
            lambda data=bytes(damaged): native.Curve.from_bytes(data),
        )
    body = bytearray(payload[:-4])
    body[8:12] = struct.pack("<I", 99)
    expect_error(
        "unknown_schema",
        native.UnsupportedGeometryError,
        lambda: native.Curve.from_bytes(bytes(body) + struct.pack("<I", zlib.crc32(body))),
    )
    doc = native.Document("independent_review")
    tx = doc.begin()
    tx.put("a", base)
    first = tx.commit(doc)
    stale = first.begin()
    stale.put("b", base)
    other = doc.begin()
    other.put("x", base)
    branch = other.commit(doc)
    expect_error(
        "same_revision_branch_conflict", native.InvalidGeometryError, lambda: stale.commit(branch)
    )
    aborted = first.begin()
    aborted.put("ok", base)
    expect_error(
        "late_invalid_id", native.InvalidGeometryError, lambda: aborted.put("bad id", base)
    )
    expect_error("poisoned_transaction", native.InvalidGeometryError, lambda: aborted.commit(first))
    contracts.append(
        dict(
            case="original_snapshot_unchanged",
            status="pass" if first.get("ok") is None and doc.entities == [] else "fail",
        )
    )
    comparison_report = MODULE_ROOT.parent / "numerical.json"
    if not comparison_report.is_file():
        comparison_report = ROOT / "artifacts/m1-completion/numerical.json"
    expected_report = json.loads(comparison_report.read_text())
    recomputed = [
        max(row["normalized_residuals"][i] for row in expected_report["observations"])
        for i in range(3)
    ]
    maxima = [
        max(
            row["normalized_residuals"][i]
            for row in observations
            if row["category"] == "well_conditioned" and row["status"] == "success"
        )
        for i in range(3)
    ]
    report = dict(
        reviewer="/root/kernel_acceptance (independent of implementation)",
        precision="Decimal 100 digits; exact f64 inputs",
        seed=420261101,
        existing_report_maxima=expected_report["normalized_residual_maxima"],
        recomputed_existing_maxima=recomputed,
        well_conditioned_maxima=maxima,
        observations=observations,
        contracts=contracts,
        module_path=native.__file__,
        source_sha256={
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in ("crates", "bindings")
            for p in (ROOT / folder).rglob("*.rs")
        },
    )
    report["comparison_report"] = str(comparison_report)
    well_failures = [
        r
        for r in observations
        if r["category"] == "well_conditioned"
        and (r["status"] != "success" or not r["within_budgets"])
    ]
    contract_failures = [r for r in contracts if r["status"] != "pass"]
    conditioning_failures = [
        r
        for r in observations
        if r["category"] != "well_conditioned"
        and r["status"] == "success"
        and not r["within_budgets"]
    ]
    report["status"] = (
        "fail" if well_failures or contract_failures or conditioning_failures else "pass"
    )
    (OUT / "adversarial.json").write_text(json.dumps(report, indent=2) + "\n")
    import test_curves
    import test_m1

    log = io.StringIO()
    suite = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromModule(module) for module in (test_curves, test_m1)
    )
    existing = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    (OUT / "existing-python.log").write_text(log.getvalue())
    existing_maxima = [
        max(row["normalized_residuals"][i] for row in test_curves.OBSERVATIONS) for i in range(3)
    ]
    rust = subprocess.run(
        [
            str(Path.home() / ".cargo/bin/cargo.exe"),
            "test",
            "-p",
            "nurbs-kernel",
            "-p",
            "nurbs-domain",
            "--locked",
            "--offline",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    (OUT / "rust-tests.log").write_text(rust.stdout + rust.stderr)
    (OUT / "verification.json").write_text(
        json.dumps(
            dict(
                existing_python_tests=existing.testsRun,
                python_success=existing.wasSuccessful(),
                rust_test_exit=rust.returncode,
                reproduced_maxima=existing_maxima,
                reported_maxima=recomputed,
                reported_maxima_reproduced_exactly=existing_maxima == recomputed,
            ),
            indent=2,
        )
        + "\n"
    )
    print(
        json.dumps(
            dict(
                status=report["status"],
                well_conditioned_maxima=maxima,
                well_conditioned_failures=well_failures,
                contract_failures=contract_failures,
                adverse_success_outside_budget=conditioning_failures,
            ),
            indent=2,
        )
    )
    if report["status"] != "pass" or not existing.wasSuccessful() or rust.returncode != 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
