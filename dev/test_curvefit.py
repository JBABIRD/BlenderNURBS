# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of Alias' curve fitter and Combine Curves' interpolation (blender_addon/surfcore_surfacing/curvefit.py) on
results recorded in Alias 2027.1, without Blender:  python dev/test_curvefit.py  (about a minute)
Data: alias_check/fit_curve_2027.json, alias_check/project_curve_fit_2027.json, alias_check/COMBINE_2027.md,
alias_check/combine_2027.json, alias_check/fit_curve_blind_2027.json, fit_curve_gentle_2027.json, fit_curve_gentle2_2027.json
(recorded with Construction Options > Curve Fit Distance 0.01 mm; the older files with 0.1 mm)."""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "blender_addon", "surfcore_surfacing"))
import curvefit  # noqa: E402

FAILED = []
BEZ = [0] * 4 + [1] * 4


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({info})" if info else ""))
    if not ok:
        FAILED.append(name)


def fit_case(case):
    src, want = case
    k = [0, 0, 0, 0, 1, 2, 3, 3, 3, 3]
    c, _e = curvefit.fit(curvefit.CurveSource((3, k, src, None)), 3, 1, 0.1)
    return float(np.abs(np.array(c[2]) - np.array(want)).max())


def distance_case(case):
    """A fit recorded on 2026-12-29 with Curve Fit Distance 0.01 mm: (by the rule, by the rule before)."""
    if "source" in case:
        src = (3, [0, 0, 0, 0, 1, 2, 3, 3, 3, 3], [(x, y, 0.0) for x, y in case["source"]], None)
    else:
        src = (7, [0] * 8 + [1] * 8, [(100.0 * i / 7, h, 0.0) for i, h in enumerate(case["heights"])], None)
    out = []
    for tol, rule in ((0.01, curvefit.RULE), (0.1, "")):
        c, _e = curvefit.fit(curvefit.CurveSource(src), case.get("degree", 3), case.get("spans", 1), tol, rule=rule)
        out.append(float(np.abs(np.array(c[2])[:, :2] - np.array(case["alias"])).max()))
    return out


def project_case(case):
    H, degree, spans, L, want = case
    src = (7, [0] * 8 + [1] * 8, [(i * L / 7, h) for i, h in enumerate(H)], None)
    c, _e = curvefit.fit(curvefit.CurveSource(src), degree, spans, 0.1)      # samples: x
    return float(np.abs(np.array(c[2]) - np.array(want)).max())


def flat_cases():
    """Two curves projected onto the plane z = 0 (project_curve_fit_3d_2027.json, 'flat c2'), fitted from Alias' curve on surface."""
    with open(os.path.join(HERE, "..", "alias_check", "project_curve_fit_3d_2027.json"), encoding="utf-8") as f:
        c = next(c for c in json.load(f)["cases"] if c["case"] == "flat c2")
    d, k, uv = c["curve_on_surface"]
    end = k[len(uv) - d]                        # the end knots are written once
    src = (d, [k[0]] * (d + 1) + k[1:len(uv) - d] + [end] * (d + 1), [(-20 + 340 * u, -20 + 220 * v, 0.0) for u, v in uv], None)
    out = []
    for degree, spans, want in c["fits"]:
        if (degree, spans) in ((3, 3), (5, 1)):
            r, _e = curvefit.fit(curvefit.CurveSource(src), degree, spans, 0.1)
            out.append(float(np.abs(np.array(r[2]) - np.array(want)).max()))
    return out


def main():
    with open(os.path.join(HERE, "..", "alias_check", "fit_curve_2027.json"), encoding="utf-8") as f:
        d = json.load(f)
    cases = [d["original"]] + d["smooth"]
    with open(os.path.join(HERE, "..", "alias_check", "project_curve_fit_2027.json"), encoding="utf-8") as f:
        proj = json.load(f)["cases"]
    new = []
    for name in ("blind", "gentle", "gentle2"):
        with open(os.path.join(HERE, "..", "alias_check", f"fit_curve_{name}_2027.json"), encoding="utf-8") as f:
            new.append(json.load(f)["cases"])
    with Pool() as pool:
        far = [np.array(pool.map(distance_case, c, 1)) for c in new]
        e = pool.map(fit_case, cases, 1)
        p = pool.map(project_case, proj, 1)
    # Fit Curve. Case 0 = the original test, n = 'smooth' n - 1. Alias went on from another start in 5 and 8,
    # and stopped a block earlier in 25 (open points, FIT_CURVE_2027.md). 2026-12-29: one Gauss-Newton step per pass
    open_cases = {5, 8, 25}
    check("Fit Curve: the original test as Alias (2 um)", e[0] < 0.002, f"{e[0]:.4f} mm")
    rest = np.array([x for i, x in enumerate(e) if i not in open_cases])
    check("Fit Curve: 38 of 41 recorded curves within 0.25 mm, 31 within 0.1 mm, 23 within 0.003 mm",
          len(rest) == 38 and rest.max() < 0.25 and (rest < 0.1).sum() >= 31 and (rest < 0.003).sum() >= 23,
          f"largest {rest.max():.3f}, {(rest < 0.1).sum()} < 0.1, {(rest < 0.01).sum()} < 0.01 mm")
    print("     open cases (mm):", {i: round(e[i], 3) for i in sorted(open_cases)})
    for name, x, least in zip(("32 sources, bends and near ties", "24 gentle sources", "20 more gentle sources"), far, (11, 11, 10)):
        n = [int((x[:, i] < 0.004).sum()) for i in (0, 1)]
        check(f"Curve Fit Distance 0.01 mm, predicted before the recording: {name}, at least {least} within 0.004 mm", n[0] >= least,
              f"{n[0]}, before {n[1]}; within 5 mm {(x[:, 0] < 5).sum()}, before {(x[:, 1] < 5).sum()}")
    flat = flat_cases()
    check("Project Curve Fit on a plane (c2), the choice between the starts: cubic 3 spans and degree 5 1 span", len(flat) == 2 and
          flat[0] < 0.22 and flat[1] < 0.22, f"{[round(x, 3) for x in flat]} mm")
    one = np.array([x for x, c in zip(p, proj) if c[1:3] == [3, 1]])
    check("Project Curve Fit, cubic 1 span: 78 recorded curves within 0.004 mm",
          len(one) == 78 and one.max() < 0.004, f"largest {one.max():.4f} mm")
    low = [(c[1], c[2], x) for x, c in zip(p, proj) if c[0] == [0, 0, 0.01, 0, 0, 0, 0, 0]]
    check("Project Curve Fit, a 0.01 mm bump: degrees 2 to 7 and 1 to 4 spans as Alias", len(low) >= 9 and
          max(x for _d, _s, x in low) < 0.0003, f"{len(low)} cases, largest {max(x for _d, _s, x in low):.6f} mm")
    low = [(c[1], c[2], x) for x, c in zip(p, proj) if c[0] == [0, 0, 1, 0, 0, 0, 0, 0] and c[1] > 2]
    check("Project Curve Fit, a 1 mm bump: degrees 3 to 7 and 1 to 4 spans as Alias", len(low) >= 8 and
          max(x for _d, _s, x in low) < 0.016, f"{len(low)} cases, largest {max(x for _d, _s, x in low):.4f} mm")
    two = [x for x, c in zip(p, proj) if c[1] == 2]
    check("Project Curve Fit, degree 2, 1 span: 7 of 8 recorded curves within 0.24 mm (up to 216 blocks), 5 within "
          "0.005 mm", len(two) == 8 and sorted(two)[6] < 0.24 and sum(x < 0.005 for x in two) >= 5,
          f"{[round(x, 4) for x in two]} mm (the first: another weighted start, open)")
    high = [x for x, c in zip(p, proj) if c[1] >= 5]
    check("Project Curve Fit, degrees 5 to 7: within 1.2 mm", len(high) == 32 and max(high) < 1.2,
          f"largest {max(high):.3f}, median {float(np.median(high)):.3f} mm")
    # Combine Curves
    z, y = np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0])
    elev = (3, BEZ, [(0, 3300, 0), (80, 3300, 90), (250, 3300, 40), (300, 3300, 0)], None)
    line = (3, BEZ, [(0, 3000, 0), (100, 3000, 0), (200, 3000, 0), (300, 3000, 0)], None)
    plan = (3, BEZ, [(0, 3000, 0), (100, 3060, 0), (200, 2940, 0), (300, 3000, 0)], None)
    want = [(0, 3000, 0), (4.6281276, 3000, 5.1945454), (17.1981929, 3000, 17.3292573), (54.1437198, 3000, 41.1028653),
            (106.9244649, 3000, 52.0635854), (158.8424242, 3000, 49.7771763), (202.5356173, 3000, 42.6254955),
            (242.0503336, 3000, 31.1316888), (274.3340348, 3000, 16.6527063), (291.4144396, 3000, 6.4168248),
            (297.5900675, 3000, 1.886687), (300, 3000, 0)]
    c, _e, _n = curvefit.combine(line, elev, z, y, 0.1)
    err = np.abs(np.array(c[2]) - want).max() if len(c[2]) == len(want) else 1e9
    check("Combine Curves, straight plan: Alias' 12 CVs and knots", err < 1e-6 and
          abs(c[1][4] - 0.069572169) < 1e-8 and abs(c[1][-1] - 1.076448473) < 1e-8, f"{err:.2e} mm")
    want = [(0, 3000, 0), (4.3982033, 3002.7720166, 4.9917801), (16.520219, 3008.9467162, 16.711991),
            (39.5377987, 3016.3632807, 31.8772933), (74.1795223, 3018.515873, 45.2542979),
            (112.845798, 3011.2882136, 51.034877), (158.9764215, 2997.2157912, 50.1648724),
            (197.6472367, 2985.8862921, 43.6430191), (232.9422922, 2982.0443349, 33.4872818),
            (255.2476979, 2983.2924745, 25.2014604), (274.9165161, 2988.0621059, 16.0188827),
            (288.9343114, 2993.8001671, 8.1254556), (296.9254087, 2998.1287063, 2.3960328), (300, 3000, 0)]
    c, _e, _n = curvefit.combine(plan, elev, z, y, 0.1, first=115.19386561)     # Alias' first point given: rule open
    err = np.abs(np.array(c[2]) - want).max() if len(c[2]) == len(want) else 1e9
    check("Combine Curves, curved plan, from Alias' first point: its 14 CVs", err < 1e-6, f"{err:.2e} mm")
    # 56 results of 2026-12-16: the same rule from the start recorded for each (how Alias chooses it is open)
    with open(os.path.join(HERE, "..", "alias_check", "combine_2027.json"), encoding="utf-8") as f:
        cases = [c for c in json.load(f)["cases"] if not isinstance(c["start"], str) or c["start"] in ("chord", "fifths")]
    far, u = [], np.array([0.2, 0.4, 0.6, 0.8])
    for q in cases:
        p = (3, BEZ, [(100.0 * i, h, 0) for i, h in enumerate(q["plan_y"])], None)
        e = (3, BEZ, [(x, 0, h) for x, h in q["elevation_xz"]], None)
        at = q["start"]
        if at == "chord":
            at = None
        elif at == "fifths":                    # the exact points at both curves' parameters 0.2 .. 0.8
            at = np.unique(np.round(np.r_[[curvefit.CurveSource(v)(u)[:, 0] for v in (p, e)]].ravel(), 9))
        c = curvefit.combine(e, p, y, z, 0.1, first=at) if q["first"] == "elevation" else \
            curvefit.combine(p, e, z, y, 0.1, first=at)
        far.append(np.abs(np.array(c[0][2]) - q["cvs"]).max() if len(c[0][2]) == len(q["cvs"]) else 1e9)
    check("Combine Curves, 2026-12-16: Alias' CVs from the recorded starts", len(far) == 48 and max(far) < 1e-5,
          f"{len(far)} cases, largest {max(far):.2e} mm")
    print(f"{len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
