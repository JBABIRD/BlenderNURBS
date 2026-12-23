# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks of cosspan.py (Project's Single Span) without Blender: python dev/test_cosspan.py"""
import importlib.util
import math
import sys
import time
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("cosspan", Path(__file__).resolve().parents[1] / "blender_addon" / "surfcore_surfacing" / "cosspan.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
fails = []


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name, "" if ok else info)
    if not ok:
        fails.append(name)


def at(c, n=2001):
    return cs._bern(c[0], np.linspace(0, 1, n)) @ np.array(c[2])


def off(P, got):
    """Largest distance of the points from the curves, and the largest angle (degrees) between curves that meet."""
    far = 0.0
    for a, b, c in got:
        X = at(c)
        A, D = X[:-1], np.diff(X, axis=0)
        for p in P[a:b + 1]:
            s = np.clip(((p - A) * D).sum(1) / np.maximum((D * D).sum(1), 1e-300), 0, 1)
            far = max(far, float(np.linalg.norm(A + s[:, None] * D - p, axis=1).min()))
    ang = [0.0]
    for (_a, _b, c), (_c, _d, e) in zip(got, got[1:]):
        s, t = np.subtract(c[2][-1], c[2][-2]), np.subtract(e[2][1], e[2][0])
        ang.append(math.degrees(math.atan2(np.linalg.norm(np.cross(s, t)), s @ t)))
    return far, max(ang)


x = np.linspace(0, 1, 400)
lines = {
    "a straight line": (np.stack([900 * x, 200 * x, 0 * x], 1), 1, 3),
    "a shallow arc": (np.stack([600 * np.sin(0.5 * x), 600 * np.cos(0.5 * x), 0 * x], 1), 1, 7),
    "a quarter circle, 20": (np.stack([20 * np.sin(1.57 * x), 20 * np.cos(1.57 * x), 0 * x], 1), 1, 7),
    "a wave": (np.stack([800 * x, 40 * np.sin(9 * x), 10 * np.cos(5 * x)], 1), 4, 7),
    "a full circle, 100": (np.stack([100 * np.cos(2 * np.pi * x), 100 * np.sin(2 * np.pi * x), 0 * x], 1), 4, 7),
}
for name, (P, most, top) in lines.items():
    t0 = time.time()
    got, far = cs.spans(P, 0.01)
    f, ang = off(P, got)
    check(f"{name}: {len(got)} of one span, degree {[c[0] for *_x, c in got]}, {f:.5f} off, {ang:.2g} degrees, {time.time() - t0:.2f} s",
          len(got) <= most and max(c[0] for *_x, c in got) <= top and f <= 0.01 and ang < 1e-3 and abs(f - far) < 2e-3 and got[0][0] == 0
          and got[-1][1] == len(P) - 1 and all(g[1] == h[0] for g, h in zip(got, got[1:])), (far, most))
P = lines["a full circle, 100"][0]
got, _far = cs.spans(P, 0.01)
s, t = np.subtract(got[-1][2][2][-1], got[-1][2][2][-2]), np.subtract(got[0][2][2][1], got[0][2][2][0])
check("a full circle closes tangent", np.linalg.norm(np.cross(s, t)) < 1e-4 * np.linalg.norm(s) * np.linalg.norm(t) and s @ t > 0)
P = np.concatenate([np.stack([100 * x, 0 * x, 0 * x], 1), np.stack([100 + 0 * x[1:], 50 * x[1:], 5 * x[1:] ** 2], 1)])
got, far = cs.spans(P, 0.01)
check("a line with a sharp corner: cut there", len(got) == 2 and got[0][1] == 399 and off(P, got)[0] < 0.01, got)
P = lines["a wave"][0]
got, far = cs.spans(P, 0.01, most=1)
check(f"a wave as one curve at most: one, and the distance is told ({far:.2f})", len(got) == 1 and far > 0.01 and abs(off(P, got)[0] - far) < 0.2 * far, far)
got, far = cs.spans(P, 0.01, top=3)
check(f"a wave with degree 3, 8 curves at most: 8, and the distance is told ({far:.3f})", len(got) == 8 and 0.01 < far < 0.1 and off(P, got)[1] < 1e-3, far)
got, far = cs.spans(P, 0.01, top=3, most=40)
check(f"a wave with degree 3 at most: {len(got)} curves", 8 < len(got) < 20 and max(c[0] for *_x, c in got) == 3 and off(P, got)[1] < 1e-3 and off(P, got)[0] < 0.01, (far, off(P, got)))
P = np.insert(lines["a shallow arc"][0], [50, 200, 399], lines["a shallow arc"][0][[50, 200, 399]] + 1e-10, axis=0)
got, far = cs.spans(P, 0.01)
check("doubled points do no harm", len(got) == 1 and off(P, got)[0] < 0.01, far)
print(f"{len(fails)} failed" if fails else "all passed")
sys.exit(bool(fails))
