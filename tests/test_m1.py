# SPDX-License-Identifier: GPL-3.0-or-later
import math
import struct
import unittest
import zlib

import nurbs_native as native
from reference_curves import jet as reference_jet

EVENTS = []


def line(start, end, knots=(0, 0, 1, 1)):
    return native.Curve(1, [start, end], [1, 1], list(knots))


class RemainingM1Tests(unittest.TestCase):
    def test_endpoint_diagnostics_independent_and_automotive_scale(self):
        for size in (0.1, 1000, 4500, 6000, 20000):
            a = line([0, 0, 0], [size, 0, 0], (2, 2, 7, 7))
            b = line([size, 0.005, 0], [size, size, 0])
            result = native.endpoint_diagnostic(
                a, b, speed_floor_mm=1e-9, gap_mm=0.01, angle_rad=0.01
            )
            self.assertEqual(result.status, "success")
            self.assertEqual(result.gap_mm, 0.005)
            self.assertAlmostEqual(result.angle_rad, math.pi / 2, places=14)
            self.assertTrue(result.gap_pass)
            self.assertFalse(result.tangent_pass)
            self.assertAlmostEqual(result.speed_a_mm, size, places=10)
            EVENTS.append(
                dict(
                    fixture="automotive_endpoints",
                    size_mm=size,
                    status=result.status,
                    gap_mm=result.gap_mm,
                    angle_rad=result.angle_rad,
                )
            )
        arc = native.Curve(
            2,
            [[1000, 0, 0], [1000, 1000, 0], [0, 1000, 0]],
            [1, math.sqrt(0.5), 1],
            [0, 0, 0, 1, 1, 1],
        )
        tangent = line([0, 1000, 0], [-1000, 1000, 0])
        result = native.endpoint_diagnostic(arc, tangent)
        expected = reference_jet(2, arc.points_mm, arc.weights, arc.knots, 1)[1]
        expected_angle = math.atan2(math.hypot(expected[1], expected[2]), -expected[0])
        self.assertEqual(result.gap_mm, 0)
        self.assertAlmostEqual(result.angle_rad, expected_angle, places=14)
        self.assertIsNone(result.gap_pass)
        self.assertEqual(
            native.endpoint_diagnostic(arc, tangent, b_orientation=-1).angle_rad, math.pi
        )

    def test_singular_and_nearly_degenerate(self):
        b = line([0] * 3, [1000, 0, 0])
        for a in (
            line([0] * 3, [0] * 3),
            line([0] * 3, [1e-12, 0, 0]),
            native.Curve(2, [[0] * 3, [0] * 3, [1000, 0, 0]], [1, 0.7, 1], [0, 0, 0, 1, 1, 1]),
        ):
            result = native.endpoint_diagnostic(
                a, b, a_end="start", speed_floor_mm=1e-9, gap_mm=0.01, angle_rad=0.01
            )
            self.assertEqual(result.status, "singular")
            self.assertEqual(result.gap_mm, 0)
            self.assertIsNone(result.angle_rad)
            self.assertIsNone(result.tangent_pass)
            EVENTS.append(dict(fixture="degenerate_endpoint", status="singular", gap_mm=0))
        for kwargs in (
            dict(a_orientation=0),
            dict(speed_floor_mm=-1),
            dict(gap_mm=math.nan),
            dict(angle_rad=4),
        ):
            with self.assertRaises(native.InvalidGeometryError):
                native.endpoint_diagnostic(b, b, **kwargs)
        collapsed = native.Curve(2, [[5000, 2500, -100]] * 3, [1, 0.3, 2], [0, 0, 0, 1, 1, 1])
        self.assertEqual(native.endpoint_diagnostic(collapsed, b).status, "singular")

    def test_curve_serialization_exact_bits(self):
        curves = [
            native.Curve(
                2,
                [[-0.0, 0.1, 5000.123456789], [1000.0000000000002, 40, 5e-324], [2000, 1000, 0]],
                [1, math.sqrt(0.5), 2],
                [0, 0, 0, 1, 1, 1],
            ),
            native.Curve(
                1,
                [[0] * 3, [1000, 0, 0], [3000, 50, 0], [5000, 0, 0]],
                [1, 0.3, 2, 1],
                [0, 0, 0.5, 0.5, 1, 1],
            ),
            native.Curve(
                2,
                [[-0.0, 0.1, 5000.123456789], [1000.0000000000002, 40, 0], [2000, 1000, 0]],
                [1, math.sqrt(0.5), 2],
                [0, 0, 0, 1, 1, 1],
            ),
        ]
        for curve in curves:
            payload = curve.to_bytes()
            restored = native.Curve.from_bytes(payload)
            self.assertEqual(restored.to_bytes(), payload)
            self.assertEqual(
                [struct.pack("d", x) for p in curve.points_mm for x in p],
                [struct.pack("d", x) for p in restored.points_mm for x in p],
            )
            for u, side in ((0, None), (0.25, None), (0.5, "left"), (0.5, "right"), (1, None)):
                self.assertEqual(
                    curve.evaluate(u, side=side).position_mm,
                    restored.evaluate(u, side=side).position_mm,
                )
            with self.assertRaises(native.InvalidGeometryError):
                native.Curve.from_bytes(payload[:-1])
            damaged = bytearray(payload)
            damaged[30] ^= 1
            with self.assertRaises(native.InvalidGeometryError):
                native.Curve.from_bytes(bytes(damaged))
            body = bytearray(payload[:-4])
            body[8] = 99
            with self.assertRaises(native.UnsupportedGeometryError):
                native.Curve.from_bytes(bytes(body) + struct.pack("<I", zlib.crc32(body)))
            EVENTS.append(dict(fixture="curve_roundtrip", status="pass", max_bit_loss=0))

    def test_subnormal_normalization_is_not_storage_loss(self):
        curve = native.Curve(
            2, [[0, 0, 0], [1000, 40, 5e-324], [2000, 1000, 0]], [1, 0.7, 2], [0, 0, 0, 1, 1, 1]
        )
        payload = curve.to_bytes()
        restored = native.Curve.from_bytes(payload)
        self.assertEqual(restored.to_bytes(), payload)
        for candidate in (curve, restored):
            with self.assertRaises(native.UnsupportedGeometryError):
                candidate.evaluate(0.25)

    def test_document_revisions_rollback_and_branch_conflicts(self):
        empty = native.Document("automotive_fixture")
        curve = line([0] * 3, [5000, 0, 0])
        tx = empty.begin()
        tx.put("curve_a", curve)
        first = tx.commit(empty)
        self.assertEqual(empty.entities, [])
        self.assertEqual(first.revision, 1)
        self.assertEqual(first.get("curve_a").revision, 0)
        with self.assertRaises(AttributeError):
            first.revision = 10
        with first.begin() as edit:
            edit.put("curve_a", line([0] * 3, [6000, 0, 0]))
            second = edit.commit(first)
        self.assertEqual(second.revision, 2)
        self.assertEqual(second.get("curve_a").revision, 1)
        self.assertEqual(first.get("curve_a").curve.to_bytes(), curve.to_bytes())
        with self.assertRaises(RuntimeError):
            with second.begin() as aborted:
                aborted.put("temporary", curve)
                raise RuntimeError("cancel")
        with self.assertRaises(native.InvalidGeometryError):
            aborted.commit(second)
        self.assertIsNone(second.get("temporary"))
        stale = first.begin()
        stale.put("later", curve)
        with self.assertRaises(native.InvalidGeometryError):
            stale.commit(second)
        # Same revision, different branch content must also be rejected.
        branch = empty.begin()
        branch.put("different", curve)
        other = branch.commit(empty)
        stale = first.begin()
        with self.assertRaises(native.InvalidGeometryError):
            stale.commit(other)
        payload = second.to_bytes()
        copy = native.Document.from_bytes(payload)
        self.assertEqual(copy.to_bytes(), payload)
        self.assertEqual(copy.get("curve_a").id, "curve_a")
        for cut in (0, 4, len(payload) // 2, len(payload) - 1):
            with self.assertRaises(native.InvalidGeometryError):
                native.Document.from_bytes(payload[:cut])
        body = bytearray(payload[:-4])
        body[8] = 9
        with self.assertRaises(native.UnsupportedGeometryError):
            native.Document.from_bytes(bytes(body) + struct.pack("<I", zlib.crc32(body)))
        EVENTS.append(
            dict(fixture="transactions_and_document_roundtrip", status="pass", max_bit_loss=0)
        )

    def test_source_unit_provenance(self):
        doc = native.Document("meter_source", source_unit="m", source_to_mm=1000)
        tx = doc.begin()
        tx.put("already_mm", line([0] * 3, [5000, 0, 0]))
        copy = native.Document.from_bytes(tx.commit(doc).to_bytes())
        self.assertEqual(copy.source_unit, "m")
        self.assertEqual(copy.source_to_mm, 1000)
        self.assertEqual(copy.get("already_mm").curve.points_mm[1][0], 5000)
        with self.assertRaises(native.InvalidGeometryError):
            native.Document("bad", source_unit="m", source_to_mm=1)

    def test_finite_difference_step_sweep(self):
        curve = native.Curve(
            2,
            [[1000, 0, 0], [1000, 1000, 0], [0, 1000, 0]],
            [1, math.sqrt(0.5), 1],
            [0, 0, 0, 1, 1, 1],
        )
        u = 0.35
        evaluated = curve.evaluate(u)
        measurements = []
        for h in (1e-2, 3e-3, 1e-3, 3e-4, 1e-4, 3e-5, 1e-5):
            minus = curve.evaluate(u - h, order=0).position_mm
            plus = curve.evaluate(u + h, order=0).position_mm
            first = [(a - b) / (2 * h) for a, b in zip(plus, minus)]
            second = [
                (a - 2 * b + c) / (h * h) for a, b, c in zip(plus, evaluated.position_mm, minus)
            ]
            measurements.append(
                dict(
                    step=h,
                    first=max(abs(a - b) for a, b in zip(first, evaluated.first)) / 1000,
                    second=max(abs(a - b) for a, b in zip(second, evaluated.second)) / 1000,
                )
            )
        self.assertLessEqual(min(x["first"] for x in measurements), 1e-9)
        self.assertLessEqual(min(x["second"] for x in measurements), 1e-7)
        EVENTS.append(
            dict(fixture="finite_difference_sweep", status="pass", observations=measurements)
        )

    def test_automotive_reference_and_repeated_knots(self):
        points = [
            [-2500, 0, 0],
            [-1200, 1300, 650],
            [700, -1100, 900],
            [2000, 300, 350],
            [2600, 0, 100],
        ]
        knots = [0, 0, 0, 0.5, 0.5, 1, 1, 1]
        curve = native.Curve(2, points, [1, 0.6, 1.4, 0.8, 1], knots)
        for u, side in [
            (0, None),
            (0.25, None),
            (0.5, "left"),
            (0.5, "right"),
            (0.75, None),
            (1, None),
        ]:
            expected = reference_jet(2, points, curve.weights, knots, u, side)
            actual = curve.evaluate(u, side=side)
            for order, (a, b) in enumerate(
                zip((actual.position_mm, actual.first, actual.second), expected)
            ):
                residual = max(abs(x - y) for x, y in zip(a, b)) / 6000
                self.assertLessEqual(residual, (1e-11, 1e-9, 1e-7)[order])
                EVENTS.append(
                    dict(
                        fixture="automotive_repeated_rational",
                        status="pass",
                        parameter=u,
                        side=side,
                        order=order,
                        normalized_residual=residual,
                    )
                )
