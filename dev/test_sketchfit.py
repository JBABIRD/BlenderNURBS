# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve's fit (blender_addon/surfcore_surfacing/sketchfit.py) against every stroke recorded in Alias 2027.1, without Blender:
python dev/test_sketchfit.py [--list]   (some seconds). Data: alias_check/sketch_2027.json, sketch_dense_2027.json, sketch_spans_2027.json,
sketch_blind_2027.json (12 dense strokes at a third zoom, recorded after the rule was found; "blind ..." below),
sketch_blind2_2027.json (16 more, recorded after its correction, and the smoke test's S twice; "blind2 ..."),
sketch_blind3_2027.json (13 more, the smoke test's half circle twice; four strokes Alias makes no curve of and three in a perspective view are looked at apart),
sketch_blind4_2027.json (nine strokes in two other perspective views).
Compared as curves: the largest and the mean distance from Alias' curve, beside those of v0.489.0's fit (least squares, uniform knots)."""
import json
import os
import sys
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
pack = types.ModuleType("surf")
pack.__path__ = [os.path.join(HERE, "..", "blender_addon", "surfcore_surfacing")]
sys.modules["surf"] = pack
from surf import sketchfit as sf  # noqa: E402

FAILED = []


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({info})" if info else ""))
    if not ok:
        FAILED.append(name)


def recordings():
    """(name, stroke, degree, tolerance, Maximum Spans, pixel in mm, spans, inner knots and ends or None, CVs or None)"""
    def read(name):
        with open(os.path.join(HERE, "..", "alias_check", name), encoding="utf-8") as f:
            return json.load(f)

    def flat(p):
        p = np.array(p, float)
        return np.c_[p[:, :2], np.zeros(len(p))]
    out = []
    for name, v in read("sketch_2027.json").items():
        if name != "about":
            w = name.split()
            out.append((name, flat(v["points_mm"]), v["degree"], float(w[-1]) if "tol" in w else 3.0, int(w[-1]) if "spans" in w else 2,
                        2.4150943, len(v["knots"]) - 1, v["knots"], flat(v["cvs"])))
    for name, v in read("sketch_dense_2027.json").items():
        if name != "about":
            out.append((name, flat(v["points_mm"]), 3, 3.0, 2, 0.272094, len(v["knots"]) - 1, v["knots"], flat(v["cvs"])))
    for i, v in enumerate(read("sketch_spans_2027.json")["strokes"]):
        P, C = flat(v["points_mm"]), flat(v["cvs"]) if "cvs" in v else None
        if C is not None:
            C = C + (P[0] - C[0])
        out.append((f"stroke {i}", P, v["degree"], float(v["tolerance"]), v["max_spans"], 2.4150943, v["spans"], v.get("knots"), C))
    for word, name, v in [(w, *it) for w in ("blind", "blind2", "blind3") for it in read(f"sketch_{w}_2027.json").items()]:
        if name not in ("about", "perspective_view") and v["cvs"] and v["mm_per_px"]:
            out.append((word + " " + name, flat(v["points_mm"]), v["degree"], float(v["tolerance"]), v["max_spans"], v["mm_per_px"],
                        len(v["knots"]) - 1, v["knots"], flat(v["cvs"])))
    return out


def perspective():
    """(name, tolerance, points on the plane, points on the screen, (knots, CVs)) of the strokes drawn in Alias' perspective window"""
    out = []
    for name in ("sketch_blind3_2027.json", "sketch_blind4_2027.json"):
        with open(os.path.join(HERE, "..", "alias_check", name), encoding="utf-8") as f:
            out += [(n, float(v["tolerance"]), *(np.c_[np.array(v[q], float)[:, :2], np.zeros(len(v[q]))] for q in ("points_mm", "points_px")),
                     (np.array(v["knots"]), np.c_[np.array(v["cvs"], float)[:, :2], np.zeros(len(v["cvs"]))]))
                    for n, v in json.load(f).items() if n.startswith(("perspective ", "view "))]
    return out


def before(P, degree, spans):
    """v0.489.0: least squares of the whole stroke at chord-length parameters, uniform knots, ends held."""
    k = np.linspace(0.0, 1.0, spans + 1)
    return k, sf.squares(P, sf._chords(P), k, degree)


def apart(a, b, degree):
    """(largest, mean) distance of two curves (knots, CVs), looked at from both."""
    u = np.linspace(0.0, 1.0, 301)
    A, B = (sf._basis(k, degree)(u) @ C for k, C in (a, b))
    d = [np.array([sf._nearest(sf._legs(Y), p)[2] for p in X]) for X, Y in ((A, B), (B, A))]
    return max(d[0].max(), d[1].max()), 0.5 * (d[0].mean() + d[1].mean())


if __name__ == "__main__":
    spans, rows, own = 0, [], []
    R = recordings()
    for name, P, degree, tol, most, pixel, want, k, C in R:
        got = sf.fit(P, degree, tol * pixel, most)
        if got is None:
            own.append(name)
            continue
        spans += len(got[0]) - 1 == want
        if C is None:
            continue
        rows.append((name, len(P), *apart(before(P, degree, want), (np.array(k), C), degree), *apart(got, (np.array(k), C), degree)))
        if "--list" in sys.argv:
            print("%-29s %3d points, off Alias' curve before %7.2f (mean %6.2f), now %7.2f (mean %6.2f)" % rows[-1], len(got[0]) - 1, want)
    new = {r[0]: r[4] for r in rows if r[0].startswith("blind")}
    rows = [r for r in rows if r[0] not in new]
    x = np.array([r[2:] for r in rows])
    print(len(rows), "curves; left to sketch.py's own fit:", own)
    print("largest distance: mean %.2f, median %.2f before; mean %.2f, median %.2f now" % (x[:, 0].mean(), np.median(x[:, 0]), x[:, 2].mean(), np.median(x[:, 2])))
    print("mean distance: %.2f before, %.2f now; nearer than before %d, farther %d:" % (x[:, 1].mean(), x[:, 3].mean(), (x[:, 3] < x[:, 1]).sum(), (x[:, 3] > x[:, 1] + 1e-9).sum()),
          [r[0] for r in rows if r[5] > r[3] + 1e-9])
    exact = int((x[:, 2] < 0.05).sum())
    ruled = len(R) - len(own)
    check("the number of spans as Alias in 161 of 164 strokes", len(R) == 164 and ruled == 164 and spans >= 161, (spans, ruled))
    check("41 of the 72 older curves lie within 0.05 mm of Alias' (none of two and more spans did before)", len(rows) == 72 and exact >= 41, exact)
    for word, n, near, most, far in (("blind ", 12, 7, 11, 3.0), ("blind2 ", 18, 12, 17, 2.2), ("blind3 ", 15, 6, 14, 1.5)):
        v = {m[len(word):]: round(float(q), 3) for m, q in new.items() if m.startswith(word)}
        check(f"{word}strokes: {near} of {n} curves within 0.01 mm of Alias', {most} within 1.1 mm, all within {far} mm",
              len(v) == n and sum(q < 0.01 for q in v.values()) >= near and sum(q < 1.1 for q in v.values()) >= most and max(v.values()) < far, v)
    check("half of all curves within 0.1 mm, the mean distance less than a third of before", np.median(x[:, 2]) < 0.1 and x[:, 3].mean() < x[:, 1].mean() / 3)
    v = {}
    for name, tol, P, S, alias in perspective():
        u = tol * np.linalg.norm(np.diff(P, axis=0), axis=1).sum() / np.linalg.norm(np.diff(S, axis=0), axis=1).sum()
        v[name] = round(float(apart(sf.fit(P, 3, u, 2, S), alias, 3)[0]), 3)
    known = {"view A, S": 17.5, "view A, bow": 4.8, "view B, S": 95.5}          # Alias' points not found (SKETCH_2027.md)
    rest = sorted(q for n, q in v.items() if n not in known)
    check("three perspective views, 12 strokes: 4 within 0.01 mm of Alias', 7 within 1 mm, 9 within 11.3 mm; three known ones up to 95.5 mm",
          len(v) == 12 and rest[3] < 0.01 and rest[6] < 1.0 and rest[-1] < 11.3 and all(v[n] < q for n, q in known.items()), v)
    print(len(FAILED), "failed")
    raise SystemExit(len(FAILED) > 0)
