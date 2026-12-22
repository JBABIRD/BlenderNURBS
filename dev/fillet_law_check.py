# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Fillet Variable's radius law (filletradius.radius_law, the copy of surfcore::build::RadiusLaw) against every
recorded Alias 2027.1 law (notes/m3_variable_law.md): the six 4-point fillet laws read at 64 explicit spans
(alias_check/fillet_variable_explicit64_2027.json), the four fillets with automatic spans (fillet_variable_2027.json, read as
dev/fillet_law_fit.py does) and Tubular Offset's eight laws (TUBULAR_OFFSET_2027.md, cm). numpy / scipy, no Blender:
    python dev/fillet_law_check.py"""
import ast
import json
import math
from pathlib import Path

import numpy as np
from scipy.interpolate import BSpline

ROOT = Path(__file__).resolve().parents[1]
TUBE = [([(0, 1), (0.5, 3), (1, 1)], "1.0000 1.2947 1.5875 1.8641 2.1175 2.3450 2.5462 2.7197 2.8613 2.9610 2.9998 2.9610 2.8613 2.7197 2.5462 2.3450 2.1175 1.8641 1.5875 1.2947 1.0000"),
        ([(0, 1), (0.25, 2), (1, 1)], "0.9999 1.3104 1.6005 1.8352 1.9695 2.0003 1.9908 1.9668 1.9306 1.8855 1.8325 1.7731 1.7075 1.6360 1.5588 1.4757 1.3871 1.2937 1.1967 1.0978 1.0000"),
        ([(0.3, 1), (0.7, 2)], "1.0001 0.9999 1.0001 0.9999 0.9999 1.0004 0.9992 1.0168 1.1029 1.2757 1.4999 1.7244 1.8972 1.9831 2.0009 1.9996 2.0001 2.0001 1.9999 2.0001 1.9999"),
        ([(0, 1), (0.5, 1), (1, 2)], "1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0001 0.9999 1.0037 1.0257 1.0760 1.1568 1.2650 1.3944 1.5374 1.6874 1.8411 2.0000"),
        ([(0, 1), (0.3, 2), (0.6, 1.5), (1, 2.5)], "1.0000 1.2513 1.4887 1.6921 1.8516 1.9592 1.9996 1.9598 1.8605 1.7371 1.6187 1.5322 1.5004 1.5290 1.6012 1.7000 1.8222 1.9661 2.1319 2.3147 2.5001"),
        ([(0, 1), (0.3, 1.5), (0.6, 2), (1, 2.2)], "1.0000 1.0814 1.1634 1.2468 1.3309 1.4143 1.5002 1.5909 1.6812 1.7669 1.8495 1.9294 1.9996 2.0528 2.0918 2.1241 2.1505 2.1705 2.1842 2.1923 2.2000"),
        ([(0.2, 1), (1, 2)], "1.0000 1.0000 1.0000 1.0000 1.0000 1.0009 1.0069 1.0215 1.0470 1.0844 1.1338 1.1944 1.2650 1.3439 1.4292 1.5190 1.6118 1.7065 1.8024 1.8998 2.0000"),
        ([(0.2, 1), (0.5, 1.5), (0.8, 2.5)], "0.9999 1.0001 0.9999 1.0001 0.9999 1.0048 1.0327 1.0941 1.1920 1.3256 1.5001 1.7226 1.9757 2.2153 2.3937 2.4835 2.5005 2.4997 2.5003 2.4998 2.5002"),
        ([(0, 1), (0.2, 2), (1, 2.1)], "1.0009 1.2578 1.5099 1.7583 1.9999 2.2104 2.3831 2.5203 2.6241 2.6966 2.7399 2.7561 2.7476 2.7167 2.6657 2.5974 2.5145 2.4199 2.3170 2.2093 2.1002")]


def load_law():
    """filletradius.radius_law without Blender (its two functions taken out of the module)."""
    tree = ast.parse((ROOT / "blender_addon" / "surfcore_surfacing" / "filletradius.py").read_text(encoding="utf-8"))
    ns = {"math": math, "np": np}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in ("_law_coefficients", "radius_law"):
            exec(compile(ast.Module([node], []), "filletradius", "exec"), ns)      # nosec B102
    return ns["radius_law"]


def tube_law(pts, x):
    """Tubular Offset's law (tuboffset.radius_law): the same coefficients with two_linear False, constant beyond the points."""
    tree = ast.parse((ROOT / "blender_addon" / "surfcore_surfacing" / "filletradius.py").read_text(encoding="utf-8"))
    ns = {"math": math, "np": np}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_law_coefficients":
            exec(compile(ast.Module([node], []), "filletradius", "exec"), ns)      # nosec B102
    u, f, y = ns["_law_coefficients"](pts, two_linear=False)
    n, out = len(u), []
    for s in x:
        k = min(max(int(np.searchsorted(u, s, side="right")) - 1, 0), n - 2)
        h = u[k + 1] - u[k]
        t = min(max((s - u[k]) / h, 0.0), 1.0)
        out.append(f[k] + (f[k + 1] - f[k]) * t ** 3 * (10 - 15 * t + 6 * t * t) + h * y[k] * (t - 6 * t ** 3 + 8 * t ** 4 - 3 * t ** 5)
                   + h * y[k + 1] * (-4 * t ** 3 + 7 * t ** 4 - 3 * t ** 5) + 0.5 * h * h * y[n + k] * (t * t - 3 * t ** 3 + 3 * t ** 4 - t ** 5)
                   + 0.5 * h * h * y[n + k + 1] * (t ** 3 - 2 * t ** 4 + t ** 5))
    return np.array(out)


def main():
    law = load_law()
    x = np.linspace(0.0, 1.0, 401)
    data = json.loads((ROOT / "alias_check" / "fillet_variable_explicit64_2027.json").read_text())
    kn = np.r_[[0.0] * 5, np.arange(65) / 64, [1.0] * 5]
    for c in data["cases"]:
        alias = BSpline(kn, np.array(c["cv_offsets"]), 5)(x)
        print("fillet 64 spans", c["points"], "largest difference %.5f mm" % np.abs([law(c["points"], s) for s in x] - alias).max())
    coarse = json.loads((ROOT / "alias_check" / "fillet_variable_2027.json").read_text())
    for c in coarse["cases"]:
        k = np.array(c["ku"], float) / 30.0
        k = np.r_[k[0], k, k[-1]]
        xs = np.array([r[0][:2] for r in c["rows"]], float)
        u = np.linspace(0.0, 1.0, 20001)
        alias = np.interp(x, BSpline(k, xs[:, 1] / 300.0, 5)(u), BSpline(k, 700.0 - xs[:, 0], 5)(u))
        print("fillet automatic", c["points"], "largest difference %.4f mm" % np.abs([law(c["points"], s) for s in x] - alias).max())
    st = np.linspace(0.0, 1.0, 21)
    for pts, vals in TUBE:          # (two points with an inner end: the tube holds it flat, the fillet keeps them linear)
        print("tube", pts, "largest difference %.4f cm" % np.abs(tube_law(pts, st) - np.array(vals.split(), float)).max())


if __name__ == "__main__":
    main()
