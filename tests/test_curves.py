# SPDX-License-Identifier: GPL-3.0-or-later
"""Analytic and independent-oracle observations for the Rust f64 evaluator."""

import hashlib
import json
import math
import random
import unittest

import nurbs_native as native
from reference_curves import jet as reference_jet

BUDGETS = (1e-11, 1e-9, 1e-7)
OBSERVATIONS = []
FIXTURES = {}


def register(curve, fixture):
    data = dict(
        degree=curve.degree, points_mm=curve.points_mm, weights=curve.weights, knots=curve.knots
    )
    encoded = json.dumps(data, sort_keys=True).encode()
    FIXTURES[fixture] = dict(
        data=data,
        sha256=hashlib.sha256(encoded).hexdigest(),
        units="mm",
        frame="local document frame",
    )


def rows(jet):
    return [jet.position_mm, jet.first, jet.second]


def compare(actual, expected, length_mm, parameter_width, fixture, parameter, side=None):
    residuals = [
        max(abs(x - y) for x, y in zip(a, e)) * parameter_width**order / length_mm
        for order, (a, e) in enumerate(zip(actual, expected))
    ]
    OBSERVATIONS.append(
        dict(
            fixture=fixture,
            parameter=parameter,
            side=side,
            characteristic_length_mm=length_mm,
            parameter_width=parameter_width,
            normalized_residuals=residuals,
            physical_residuals_mm_per_parameter_power=[
                r * length_mm / parameter_width**j for j, r in enumerate(residuals)
            ],
        )
    )
    for order, (residual, budget) in enumerate(zip(residuals, BUDGETS)):
        if not math.isfinite(residual) or residual > budget:
            raise AssertionError(
                f"{fixture} order={order} u={parameter} side={side}: {residual} > {budget}"
            )


def arc():
    return native.Curve(
        2, [[1000, 0, 0], [1000, 1000, 0], [0, 1000, 0]], [1, math.sqrt(0.5), 1], [0, 0, 0, 1, 1, 1]
    )


class CurveTests(unittest.TestCase):
    def test_analytic_quarter_circle(self):
        curve = arc()
        register(curve, "analytic_arc")
        s = math.sqrt(0.5)
        for i in range(101):
            t = i / 100
            numerator, denominator = s * t, 1 + (s - 1) * t
            square = numerator * numerator + denominator * denominator
            theta = 2 * math.atan2(numerator, denominator)
            first = 2 * s / square
            second = -4 * s * (numerator * s + denominator * (s - 1)) / square**2
            c, sn = math.cos(theta), math.sin(theta)
            expected = [
                [1000 * c, 1000 * sn, 0],
                [-1000 * sn * first, 1000 * c * first, 0],
                [-1000 * (c * first**2 + sn * second), 1000 * (-sn * first**2 + c * second), 0],
            ]
            compare(rows(curve.evaluate(t)), expected, 1000, 1, "analytic_arc", t)

    def test_analytic_cubic(self):
        curve = native.Curve(
            3,
            [[0, 0, 0], [1000 / 3, 0, 0], [2000 / 3, 1000 / 3, 0], [1000, 1000, 1000]],
            [1] * 4,
            [0] * 4 + [1] * 4,
        )
        register(curve, "analytic_cubic")
        for i in range(101):
            t = i / 100
            expected = [
                [1000 * t, 1000 * t * t, 1000 * t**3],
                [1000, 2000 * t, 3000 * t * t],
                [0, 2000, 6000 * t],
            ]
            compare(rows(curve.evaluate(t)), expected, 1000, 1, "analytic_cubic", t)

    def test_degrees_and_parameter_chain_rule(self):
        for degree in range(1, 6):
            curve = native.Curve(
                degree,
                [[1000 * i / degree, 0, 0] for i in range(degree + 1)],
                [1] * (degree + 1),
                [2] * (degree + 1) + [6] * (degree + 1),
            )
            register(curve, f"line_degree_{degree}")
            for i in range(21):
                u = 2 + 4 * i / 20
                compare(
                    rows(curve.evaluate(u)),
                    [[250 * (u - 2), 0, 0], [250, 0, 0], [0, 0, 0]],
                    1000,
                    4,
                    f"line_degree_{degree}",
                    u,
                )

    def test_independent_oracle(self):
        rng = random.Random(20261101)
        for degree in range(1, 6):
            for case in range(8):
                n = degree + 1 + rng.randrange(5)
                points = [[rng.uniform(-1000, 1000) for _ in range(3)] for _ in range(n)]
                weights = [rng.uniform(0.25, 4) for _ in range(n)]
                interior = sorted(rng.uniform(0.05, 0.95) for _ in range(n - degree - 1))
                knots = [0] * (degree + 1) + interior + [1] * (degree + 1)
                curve = native.Curve(degree, points, weights, knots)
                register(curve, f"oracle_degree_{degree}_case_{case}")
                probes = [(0, None), (1, None)]
                for a, b in zip([0] + interior, interior + [1]):
                    probes += [
                        (a + (b - a) * fraction, None) for fraction in (0.01, 0.25, 0.5, 0.75, 0.99)
                    ]
                for knot in interior:
                    probes += [(knot, "left"), (knot, "right")]
                for u, side in probes:
                    compare(
                        rows(curve.evaluate(u, side=side)),
                        reference_jet(degree, points, weights, knots, u, side),
                        2000,
                        1,
                        f"oracle_degree_{degree}_case_{case}",
                        u,
                        side,
                    )

    def test_exact_knot_sides(self):
        points = [[0, 0, 0], [100, 0, 0], [500, 0, 0], [700, 0, 0]]
        curve = native.Curve(1, points, [1] * 4, [0, 0, 0.5, 0.5, 1, 1])
        with self.assertRaises(native.InvalidGeometryError):
            curve.evaluate(0.5, order=0)
        self.assertEqual(curve.evaluate(0.5, side="left").position_mm, [100, 0, 0])
        self.assertEqual(curve.evaluate(0.5, side="right").position_mm, [500, 0, 0])
        self.assertEqual(curve.evaluate(0.5, side="left").first, [200, 0, 0])
        self.assertEqual(curve.evaluate(0.5, side="right").first, [400, 0, 0])
        with self.assertRaises(native.InvalidGeometryError):
            curve.evaluate(0, side="left")
        with self.assertRaises(native.InvalidGeometryError):
            curve.evaluate(1, side="right")

    def test_immutable_owned_data(self):
        points = [[0.0] * 3, [1000.0, 0.0, 0.0]]
        weights, knots = [1.0, 1.0], [0.0, 0.0, 1.0, 1.0]
        curve = native.Curve(1, points, weights, knots)
        points[1][0] = 123
        weights[0] = 0
        knots[0] = -5
        exposed = curve.points_mm
        exposed[1][0] = 321
        self.assertEqual(curve.evaluate(1).position_mm, [1000, 0, 0])
        with self.assertRaises(AttributeError):
            curve.degree = 2
        with self.assertRaises(AttributeError):
            curve.evaluate(0).status = "failed"

    def test_invalid_unsupported_and_conditioning(self):
        points = [[0] * 3, [1000, 0, 0]]
        for weights in ([0, 1], [-1, 1], [math.nan, 1], [math.inf, 1], [1]):
            with self.assertRaises(native.InvalidGeometryError):
                native.Curve(1, points, weights, [0, 0, 1, 1])
        for knots in ([0, 0, 0, 1], [0, 0, 1], [0, 1, 0, 1], [0, 0, math.inf, math.inf]):
            with self.assertRaises(native.InvalidGeometryError):
                native.Curve(1, points, [1, 1], knots)
        with self.assertRaises(native.UnsupportedGeometryError):
            native.Curve(1, points, [1, 1], [0, 0, 1, 1], periodic=True)
        with self.assertRaises(native.UnsupportedGeometryError):
            native.Curve(1, points, [1, 1], [-1, 0, 1, 2])
        curve = arc()
        for parameter in (-0.01, 1.01, math.nan, math.inf):
            with self.assertRaises(native.InvalidGeometryError):
                curve.evaluate(parameter)
        with self.assertRaises(native.UnsupportedGeometryError):
            curve.evaluate(0, order=3)
        with self.assertRaises(native.UnsupportedGeometryError):
            native.Curve(1, points, [5e-324, 1e300], [0, 0, 1, 1]).evaluate(0.5)
        with self.assertRaises(native.UnsupportedGeometryError):
            native.Curve(1, points, [1, 1], [-1e308, -1e308, 1e308, 1e308]).evaluate(0)

    def test_constant_and_optional_orders(self):
        curve = native.Curve(1, [[100, 50, 0]] * 2, [1, 1], [0, 0, 1, 1])
        self.assertEqual(curve.evaluate(0.5).first, [0, 0, 0])
        self.assertEqual(curve.evaluate(0.5).second, [0, 0, 0])
        self.assertIsNone(curve.evaluate(0.5, order=0).first)
        self.assertIsNone(curve.evaluate(0.5, order=1).second)

    def test_common_weight_scale_invariance(self):
        original = arc()
        for factor in (1e-200, 1e200):
            scaled = native.Curve(
                original.degree,
                original.points_mm,
                [w * factor for w in original.weights],
                original.knots,
            )
            fixture = f"weight_scale_{factor}"
            register(scaled, fixture)
            for i in range(21):
                u = i / 20
                compare(rows(scaled.evaluate(u)), rows(original.evaluate(u)), 1000, 1, fixture, u)
