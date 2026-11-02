# SPDX-License-Identifier: GPL-3.0-or-later
"""Decimal-100 projective constraint oracle using Cramer's rule/determinants.

No production inversion, normalized-ray or constraint helpers are imported.
Only for independent tests; never an application fallback.
"""

from decimal import Decimal, localcontext
from itertools import permutations


def determinant(matrix):
    total = Decimal(0)
    for p in permutations(range(len(matrix))):
        sign = (-1) ** sum(p[i] > p[j] for i in range(len(p)) for j in range(i + 1, len(p)))
        value = Decimal(sign)
        for i, j in enumerate(p):
            value *= matrix[i][j]
        total += value
    return total


def delta(matrix, viewport, mm_per_bu, pivot, start, current, constraint="VIEW"):
    with localcontext() as context:
        context.prec = 100

        def d(value):
            return Decimal.from_float(float(value))

        m = [[d(v) for v in row] for row in matrix]
        det = determinant(m)
        width, height = map(d, viewport)
        scale = d(mm_per_bu)
        pivot = list(map(d, pivot))

        def unproject(pixel, z):
            target = [
                2 * d(pixel[0]) / width - 1,
                2 * d(pixel[1]) / height - 1,
                Decimal(z),
                Decimal(1),
            ]
            result = []
            for column in range(4):
                replaced = [row[:] for row in m]
                for i in range(4):
                    replaced[i][column] = target[i]
                result.append(determinant(replaced) / det)
            return [result[i] / result[3] * scale for i in range(3)]

        def ray(pixel):
            near, far = unproject(pixel, -1), unproject(pixel, 1)
            return near, [b - a for a, b in zip(near, far)]

        def dot(a, b):
            return sum(x * y for x, y in zip(a, b))

        if constraint in "XYZ" and len(constraint) == 1:
            axis = "XYZ".index(constraint)

            def parameter(pixel):
                origin, direction = ray(pixel)
                w = [a - b for a, b in zip(origin, pivot)]
                q = dot(direction, direction)
                return (w[axis] * q - direction[axis] * dot(direction, w)) / (
                    q - direction[axis] ** 2
                )

            result = [Decimal(0)] * 3
            result[axis] = parameter(current) - parameter(start)
        else:
            normal = {"XY": [0, 0, 1], "XZ": [0, 1, 0], "YZ": [1, 0, 0]}.get(constraint)
            if normal is None:
                normal = ray([float(width / 2), float(height / 2)])[1]

            def hit(pixel):
                origin, direction = ray(pixel)
                fraction = dot([a - b for a, b in zip(pivot, origin)], normal) / dot(
                    direction, normal
                )
                return [a + fraction * b for a, b in zip(origin, direction)]

            a, b = hit(start), hit(current)
            result = [y - x for x, y in zip(a, b)]
            for i, axis in enumerate("XYZ"):
                if constraint != "VIEW" and axis not in constraint:
                    result[i] = Decimal(0)
        return tuple(float(v) for v in result)
