# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent scalar homogeneous de Boor oracle; no production imports/helpers.

Derivatives are evaluated from homogeneous derivative control polygons, rather than
the production basis/derivative recurrence. Only finite scalar fixture observations
are claimed; no global bound or industrial acceptance claim.
"""


def de_boor(degree, points, knots, u, side=None):
    n = len(points)
    left = u == knots[n] or side == "left"
    spans = [
        i
        for i in range(degree, n)
        if (knots[i] < u <= knots[i + 1] if left else knots[i] <= u < knots[i + 1])
    ]
    if not spans:
        raise ValueError("no span")
    k = spans[0]
    work = [list(point) for point in points[k - degree : k + 1]]
    for level in range(1, degree + 1):
        for j in range(degree, level - 1, -1):
            i = k - degree + j
            denominator = knots[i + degree - level + 1] - knots[i]
            alpha = (u - knots[i]) / denominator if denominator else 0.0
            work[j] = [(1 - alpha) * a + alpha * b for a, b in zip(work[j - 1], work[j])]
    return work[degree]


def jet(degree, points_mm, weights, knots, u, side=None):
    homogeneous = [[w * x for x in p] + [w] for p, w in zip(points_mm, weights)]
    values = []
    current_knots = list(knots)
    for order in range(3):
        if order > degree:
            values.append([0.0] * 4)
            continue
        d = degree - order
        values.append(de_boor(d, homogeneous, current_knots, u, side))
        derivative = []
        for i in range(len(homogeneous) - 1):
            width = current_knots[i + d + 1] - current_knots[i + 1]
            derivative.append(
                [
                    d * (b - a) / width if width else 0.0
                    for a, b in zip(homogeneous[i], homogeneous[i + 1])
                ]
            )
        homogeneous = derivative
        current_knots = current_knots[1:-1]
    euclidean = []
    for order in range(3):
        row = list(values[order][:3])
        for lower in range(order):
            factor = 2 if order == 2 and lower == 1 else 1
            row = [x - factor * values[order - lower][3] * y for x, y in zip(row, euclidean[lower])]
        euclidean.append([x / values[0][3] for x in row])
    return euclidean
