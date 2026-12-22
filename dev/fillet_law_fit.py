# SPDX-FileCopyrightText: 2026 Surfcore contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The radius law of Alias' Variable Surface Fillet read from alias_check/fillet_variable_2027.json (notes/l3_variable_law.md):
the contact offset on the floor (700 - x of the edge row) against the position (y / 300), then one quintic per stretch between
the radius points (slope and curvature at each point fitted, C2) and the residual. Plain Python with numpy / scipy, no Blender:

    python dev/fillet_law_fit.py            the fitted slopes and curvatures, free and with end curvature 0 / flat extrema
"""
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import BSpline
from scipy.optimize import least_squares

P = np.linspace(0.0, 1.0, 201)


def observed(case):
    """The contact offset (mm) at the positions P, from Alias' edge row (knots 0 .. 30 without the outer ones)."""
    kn = np.array(case["ku"], dtype=float) / 30.0
    kn = np.r_[kn[0], kn, kn[-1]]
    xs = np.array([r[0][:2] for r in case["rows"]], dtype=float)
    u = np.linspace(0.0, 1.0, 20001)
    return np.interp(P, BSpline(kn, xs[:, 1] / 300.0, 5)(u), BSpline(kn, 700.0 - xs[:, 0], 5)(u))


def quintic(pts, y, x):
    """One quintic per stretch: values of the points, slopes y[:n] and curvatures y[n:] at them."""
    u, f = np.array([a for a, b in pts], float), np.array([b for a, b in pts], float)
    n, h, R = len(u), np.diff(u), np.diff(f)
    k = np.clip(np.searchsorted(u, x, side="right") - 1, 0, n - 2)
    hk, t = h[k], np.clip((x - u[k]) / h[k], 0.0, 1.0)
    return (f[k] + R[k] * t ** 3 * (10 - 15 * t + 6 * t * t) + hk * y[k] * (t - 6 * t ** 3 + 8 * t ** 4 - 3 * t ** 5)
            + hk * y[k + 1] * (-4 * t ** 3 + 7 * t ** 4 - 3 * t ** 5) + 0.5 * hk ** 2 * y[n + k] * (t ** 2 - 3 * t ** 3 + 3 * t ** 4 - t ** 5)
            + 0.5 * hk ** 2 * y[n + k + 1] * (t ** 3 - 2 * t ** 4 + t ** 5))


def fit(pts, r, fix=None):
    """Slopes and curvatures (fix: index -> value held) by least squares; returns them and the largest residual."""
    n, fix = len(pts), fix or {}
    free = [i for i in range(2 * n) if i not in fix]

    def full(z):
        y = np.zeros(2 * n)
        y[free] = z
        for i, v in fix.items():
            y[i] = v
        return y
    s = least_squares(lambda z: quintic(pts, full(z), P) - r, np.zeros(len(free)))
    return full(s.x), float(np.abs(s.fun).max())


def main():
    data = json.loads((Path(__file__).resolve().parents[1] / "alias_check" / "fillet_variable_2027.json").read_text())
    for case in data["cases"]:
        pts, r = case["points"], observed(case)
        n = len(pts)
        print(pts, "at the points:", [round(float(np.interp(a, P, r)), 4) for a, _ in pts], "highest %.4f at %.3f" % (r.max(), P[r.argmax()]))
        if n < 3:
            continue
        y, e = fit(pts, r)
        print("  free:             residual %.4f  slopes %s  curvatures %s" % (e, np.round(y[:n], 2), np.round(y[n:], 2)))
        fix = {n: 0.0, 2 * n - 1: 0.0}
        fix.update({i: 0.0 for i in range(1, n - 1) if (pts[i][1] - pts[i - 1][1]) * (pts[i + 1][1] - pts[i][1]) <= 0})
        y, e = fit(pts, r, fix)
        print("  ends k 0, flat:   residual %.4f  slopes %s  curvatures %s" % (e, np.round(y[:n], 2), np.round(y[n:], 2)))


if __name__ == "__main__":
    main()
