# SPDX-FileCopyrightText: 2026 Surfcore contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Fillet Variable's automatic spans along (Alias 2027.1; notes/n3_variable_spans.md, notes/p3_variable_spans.md): candidate
rules against the recorded knot vectors and CVs of alias_check/fillet_variable_2027.json (4 cases, rows of CVs) and
alias_check/fillet_variable_spans_2027.json (8 cases, cv_offsets). The law is filletradius.radius_law (its coefficients read out of
the module, evaluated here for many s at once).
Fits tried on a knot vector (degree 5, clamped, ends and end slopes held, least squares in between):
  length  - samples uniform in s over the whole range (every span weighted by its length; n3's "dense")
  span    - the same number of samples in every span (every span weighted alike)
Rule tried: start with one span; halve every span whose largest deviation from the law is above the tolerance; refit; repeat.
numpy / scipy, no Blender:
    python dev/fillet_spans_check.py"""
import ast
import json
import math
from pathlib import Path

import numpy as np
from scipy.interpolate import BSpline

ROOT = Path(__file__).resolve().parents[1]
DENSE = np.linspace(0.0, 1.0, 2001)


def _coefficients():
    tree = ast.parse((ROOT / "blender_addon" / "surfcore_surfacing" / "filletradius.py").read_text(encoding="utf-8"))
    ns = {"math": math, "np": np}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_law_coefficients":
            exec(compile(ast.Module([node], []), "filletradius", "exec"), ns)      # nosec B102
    return ns["_law_coefficients"]


COEF = _coefficients()


def law(pts, x):
    """filletradius.radius_law at every s of x (laws with points at 0 and 1, three or more points)."""
    u, f, y = COEF(pts)
    u, f, y, n = np.array(u), np.array(f), np.array(y), len(u)
    x = np.atleast_1d(np.asarray(x, float))
    k = np.clip(np.searchsorted(u, x, side="right") - 1, 0, n - 2)
    h = u[k + 1] - u[k]
    t = np.clip((x - u[k]) / h, 0.0, 1.0)
    return (f[k] + (f[k + 1] - f[k]) * t ** 3 * (10 - 15 * t + 6 * t * t) + h * y[k] * (t - 6 * t ** 3 + 8 * t ** 4 - 3 * t ** 5)
            + h * y[k + 1] * (-4 * t ** 3 + 7 * t ** 4 - 3 * t ** 5) + 0.5 * h * h * y[n + k] * (t * t - 3 * t ** 3 + 3 * t ** 4 - t ** 5)
            + 0.5 * h * h * y[n + k + 1] * (t ** 3 - 2 * t ** 4 + t ** 5))


def end_slopes(pts):
    u, f, y = COEF(pts)
    return y[0], y[len(u) - 1]


def knots(br):
    return np.r_[[0.0] * 6, br[1:-1], [1.0] * 6]


def basis(x, t, nu=0):
    n = len(t) - 6
    out = np.zeros((len(x), n))
    for i in range(n):
        c = np.zeros(n)
        c[i] = 1.0
        out[:, i] = BSpline(t, c, 5)(x, nu)
    return out


def fit(pts, br, weight="span"):
    """Least squares on the knots of the breaks br, ends and end slopes held. Returns the coefficients."""
    br = np.asarray(br, float)
    if weight == "span":
        s = np.r_[np.concatenate([np.linspace(a, b, 25)[:-1] for a, b in zip(br[:-1], br[1:])]), 1.0]
    else:
        s = DENSE
    t = knots(br)
    a = basis(s, t)
    e = np.vstack([basis(np.array([0.0, 1.0]), t), basis(np.array([0.0, 1.0]), t, 1)])
    g = np.r_[law(pts, [0.0, 1.0]), end_slopes(pts)]
    kkt = np.block([[a.T @ a, e.T], [e, np.zeros((4, 4))]])
    return np.linalg.lstsq(kkt, np.r_[a.T @ law(pts, s), g], rcond=None)[0][:a.shape[1]]


def span_errors(pts, br, cv=None, weight="span"):
    br = np.asarray(br, float)
    cv = fit(pts, br, weight) if cv is None else cv
    err = np.abs(BSpline(knots(br), cv, 5)(DENSE) - law(pts, DENSE))
    return [float(err[(DENSE >= a - 1e-12) & (DENSE <= b + 1e-12)].max()) for a, b in zip(br[:-1], br[1:])]


def spans(pts, tol, weight="span"):
    """The breaks the rule gives (halve every failing span, refit, repeat)."""
    br = np.array([0.0, 1.0])
    for _ in range(8):
        bad = [i for i, e in enumerate(span_errors(pts, br, weight=weight)) if e > tol]
        if not bad:
            return br
        nb = [br[0]]
        for i in range(len(br) - 1):
            if i in bad:
                nb.append(0.5 * (br[i] + br[i + 1]))
            nb.append(br[i + 1])
        br = np.array(nb)
    return None


def cases():
    out = []
    for c in json.loads((ROOT / "alias_check" / "fillet_variable_2027.json").read_text())["cases"]:
        out.append((c["points"], np.unique(np.array(c["ku"], float) / 30.0), 700.0 - np.array(c["rows"])[:, 0, 0]))
    for c in json.loads((ROOT / "alias_check" / "fillet_variable_spans_2027.json").read_text())["cases"]:
        out.append((c["points"], np.unique(np.array(c["knots"], float)), np.array(c["cv_offsets"], float)))
    return out


def main():
    data = cases()
    print("1. Alias' CVs against the two fits on Alias' own knots (largest CV difference, mm), and Alias' own largest deviation per span")
    for pts, br, cv in data:
        print("  %-42s %d spans  length %.5f  span %.5f   Alias off the law %s" % (
            pts, len(br) - 1, np.abs(fit(pts, br, "length") - cv).max(), np.abs(fit(pts, br, "span") - cv).max(),
            " ".join("%.4f" % e for e in span_errors(pts, br, cv))))
    print("2. 0:5 .5:b 1:15 (law minus the straight line is symmetric about 0.5): largest deviation per span, span-weighted fit")
    for b in (10.5, 10.6, 10.75, 10.9, 11.0):
        pts = [[0, 5], [0.5, b], [1, 15]]
        x = np.linspace(0.0, 1.0, 101)
        asym = np.abs(law(pts, x) - 5 - 10 * x - (law(pts, 1 - x) - 15 + 10 * x)).max()
        row = ["%s: %s" % ("/".join("%g" % v for v in br[1:-1]) or "1 span", " ".join("%.4f" % e for e in span_errors(pts, br)))
               for br in ([0, 1], [0, 0.5, 1], [0, 0.25, 0.5, 1], [0, 0.25, 0.5, 0.75, 1])]
        alias = [br for p, br, _ in data if p == pts]
        print("  b %-5g (asymmetry %.0e)  %s   Alias: %s" % (b, asym, "  ".join(row), "/".join("%g" % v for v in alias[0][1:-1]) or "1 span"))
    print("3. Rule 'halve every failing span' (n3): cases with Alias' knots, per tolerance")
    for weight in ("span", "length"):
        best = []
        for tol in np.arange(0.0080, 0.0121, 0.0002):
            got = [spans(pts, tol, weight) for pts, br, _ in data]
            same = [g is not None and len(g) == len(br) and np.allclose(g, br) for g, (_, br, _) in zip(got, data)]
            best.append((sum(same), tol, same))
        n, tol, same = max(best, key=lambda r: r[0])
        print("  %-6s fit: best %d of %d at tol %.4f mm; missed: %s" % (weight, n, len(data), tol,
                                                                       ", ".join(str(d[0]) for d, ok in zip(data, same) if not ok)))
    print("4. Alias' own fits (automatic and Explicit Control, fillet_variable_explicit_spans_2027.json): largest deviation from the law")
    expl = [(c["points"], np.unique(np.array(c["knots"], float)), np.array(c["cv_offsets"], float))
            for c in json.loads((ROOT / "alias_check" / "fillet_variable_explicit_spans_2027.json").read_text())["cases"]]
    x = np.linspace(0.0, 1.0, 100001)
    for tag, rows in (("automatic", data), ("explicit", expl)):
        for pts, br, cv in rows:
            if len(br) <= 3 and pts[1][0] == 0.5:
                err = np.abs(BSpline(knots(br), cv, 5)(x) - law(pts, x))
                print("  %-9s %-28s %d spans: %.6f mm at s %.4f; span-weighted least squares %.6f" % (
                    tag, pts, len(br) - 1, err.max(), x[err.argmax()], max(span_errors(pts, br))))


if __name__ == "__main__":
    main()
