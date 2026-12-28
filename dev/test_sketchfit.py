# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve's fit (blender_addon/surfcore_surfacing/sketchfit.py) against every stroke recorded in Alias 2027.1, without Blender:
python dev/test_sketchfit.py [--list]   (some seconds). Data: alias_check/sketch_2027.json, sketch_dense_2027.json, sketch_spans_2027.json,
sketch_blind_2027.json (12 dense strokes at a third zoom, recorded after the rule was found; "blind ..." below),
sketch_blind2_2027.json (16 more, recorded after its correction, and the smoke test's S twice; "blind2 ..."),
sketch_blind3_2027.json (13 more, the smoke test's half circle twice; four strokes Alias makes no curve of and three in a perspective view are looked at apart),
sketch_blind4_2027.json (nine strokes in two other perspective views),
sketch_blind5_2027.json (15 in three more, recorded after the size of a pixel there was frozen; 40 orthographic ones for the leg that gets the new CV),
sketch_size_2027.json (one zigzag in many sizes under eight cameras: the size of a pixel Alias takes).
Compared as curves: the largest and the mean distance from Alias' curve, beside those of v0.489.0's fit (least squares, uniform knots)."""
import json
import math
import os
import sys
import types
from fractions import Fraction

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
    for word, name, v in [(w, *it) for w in ("blind", "blind2", "blind3", "blind5") for it in read(f"sketch_{w}_2027.json").items()]:
        if name not in ("about", "perspective_view", "perspective_views") and v["cvs"] and v.get("mm_per_px"):
            out.append((word + " " + name, flat(v["points_mm"]), v["degree"], float(v["tolerance"]), v["max_spans"], v["mm_per_px"],
                        len(v["knots"]) - 1, v["knots"], flat(v["cvs"])))
    return out


def on_screen(P, pixel):
    """The stroke in whole pixels from its first point, as the tool has it, or None where it was not drawn with the mouse (points typed in mm)."""
    D = (P - P[0]) / pixel
    return np.round(D) if len(P) >= 20 and np.abs(D - np.round(D)).max() < 1e-3 else None


def size_in(e):
    """The size of a pixel as Alias takes it in a recorded perspective view."""
    (w, h), half = e["window_px"], np.tan(np.radians(e["angle_of_view"]) / 2.0)
    return sf.perspective_size(np.linalg.norm(np.array(e["eye_mm"]) - e["looks_at_mm"]), 2.0 * half / max(w, sf.FILM * h), w, h)


def ladders():
    """{row: (smallest, largest) size of the zigzag with Alias' knot near 0.53, over tolerance x size of a pixel}; it was drawn in steps of 1 to 10 %"""
    with open(os.path.join(HERE, "..", "alias_check", "sketch_size_2027.json"), encoding="utf-8") as f:
        d = json.load(f)
    out = {}
    for n, v in d.items():
        if n not in ("about", "zigzag"):
            u = v["tolerance"] * (size_in(v) if "eye_mm" in v else v["true_mm_per_px"])
            hit = [s / u for s, k in v["strokes"] if k and 0.52 < k < 0.54 and s / u > 0.4]          # (smaller ones: only some pixels wide)
            out[n] = (round(min(hit), 3), round(max(hit), 3)) if hit else None
    return out


def perspective():
    """(name, tolerance, size of a pixel as Alias takes it, points on the plane, points on the screen, (knots, CVs)) of the strokes drawn in Alias' perspective window"""
    out = []
    for name in ("sketch_blind3_2027.json", "sketch_blind4_2027.json", "sketch_blind5_2027.json"):
        with open(os.path.join(HERE, "..", "alias_check", name), encoding="utf-8") as f:
            d = json.load(f)
        for n, v in d.items():
            if n.startswith(("perspective ", "view ")) and "cvs" in v:
                out.append((n, float(v["tolerance"]), size_in(d["perspective_views"][v["view"]] if "view" in v else d["perspective_view"]), *(np.c_[np.array(v[q], float)[:, :2], np.zeros(len(v[q]))] for q in ("points_mm", "points_px")),
                            (np.array(v["knots"]), np.c_[np.array(v["cvs"], float)[:, :2], np.zeros(len(v["cvs"]))])))
    return out


def later():
    """{file or group: [(name, CVs' largest difference over tolerance x pixel or None, largest distance in mm)]} of the sixth to eighth blind set and
    of the strokes drawn to find the rules for a halving that makes the curve worse"""
    def one(P, S, u, tol, most, k, C):
        C = np.c_[np.array(C, float)[:, :2], np.zeros(len(C))]
        got = sf.fit(P, 3, u, most, np.array(S, float), tol)
        return float(np.abs(got[1] - C).max()) / u if got[1].shape == C.shape else None, float(apart(got, (np.array(k), C), 3)[0])
    out = {}
    for word in ("blind6", "blind7", "blind8"):
        with open(os.path.join(HERE, "..", "alias_check", f"sketch_{word}_2027.json"), encoding="utf-8") as f:
            d = json.load(f)
        for n, v in d.items():
            if n not in ("about", "perspective_views"):
                size, P = v.get("mm_per_px") or size_in(d["perspective_views"][v["view"]]), np.array(v["points_mm"], float)
                out.setdefault(word, []).append((n, *one(np.c_[P, np.zeros(len(P))], v["points_px"], size * v["tolerance"], v["tolerance"], v["max_spans"],
                                                         v["knots"], v["cvs"])))
    with open(os.path.join(HERE, "..", "alias_check", "sketch_rules_2027.json"), encoding="utf-8") as f:
        d = json.load(f)
    for n, v in d.items():
        if n not in ("about", "nudged", "thinned_perspective"):
            S, C = np.array(v["points_px"], float), np.array(v["cvs"], float)
            P = np.c_[C[0] + (S - S[0]) * (2.4150943, -2.4150943), np.zeros(len(S))]
            out.setdefault(v["group"], []).append((n, *one(P, S, 3.0 * 2.4150943, 3.0, v["max_spans"], v["knots"], C)))
    return out


def rounded(a, b, v, joined=False):
    """sketchfit.cost of one point worked out in exact fractions, rounded to 64 bit after every product, sum, quotient and root. joined: a product
    and the sum it goes into rounded once, as a processor's fused multiply-add does it."""
    def f(x):
        return Fraction(float(x))                    # (float() of a fraction rounds to the nearest, as the processor does)

    def root(x):
        g, z = math.sqrt(float(x)), 1 << 200          # the whole-number root decides whether the nearest is one step beside
        true = Fraction(math.isqrt(int(x * z * z)), z)
        return f(min((g, math.nextafter(g, 0.0), math.nextafter(g, math.inf)), key=lambda q: abs(Fraction(q) - true)))

    def sum2(p, q, r, t):                             # p q + r t
        return f(p * q + f(r * t)) if joined else f(f(p * q) + f(r * t))
    w, v = [f(q - p) for p, q in zip(map(Fraction, a), map(Fraction, b))], [Fraction(q) for q in v]
    one = f(1 / root(sum2(w[0], w[0], w[1], w[1])))
    x, y = f(w[0] * one), f(w[1] * one)
    e = sum2(v[0], x, v[1], y)
    d = [f(v[0] - e * x), f(v[1] - e * y)] if joined else [f(v[0] - f(e * x)), f(v[1] - f(e * y))]
    return float(root(sum2(d[0], d[0], d[1], d[1])))


def alone():
    """(cases, of these other than with every step rounded on its own, cases that joined steps would change) of whole-pixel points"""
    g, n, off, seen = np.random.default_rng(13), 0, 0, 0
    while n < 4000:
        b, v = (g.integers(-60, 61, 2).astype(float) for _ in range(2))
        if b.any():
            n += 1
            got, want = sf.cost(np.zeros(2), b, v[None]), rounded((0, 0), b, v)
            off += got != want
            seen += rounded((0, 0), b, v, True) != want
    return n, off, seen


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
    spans, rows, own, cvs = 0, [], [], {}
    R = recordings()
    for name, P, degree, tol, most, pixel, want, k, C in R:
        got = sf.fit(P, degree, tol * pixel, most, on_screen(P, pixel), tol)
        if got is None:
            own.append(name)
            continue
        spans += len(got[0]) - 1 == want
        if C is not None and got[1].shape == C.shape:
            cvs[name] = float(np.abs(got[1] - C).max()) / (tol * pixel)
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
    check("the number of spans as Alias in 202 of 204 strokes", len(R) == 204 and ruled == 204 and spans >= 202, (spans, ruled))
    check("60 of the 72 older curves lie within 0.05 mm of Alias' (none of two and more spans did before)", len(rows) == 72 and exact >= 60, exact)
    for word, n, near, most, far in (("blind ", 12, 8, 12, 1.1), ("blind2 ", 18, 16, 18, 0.2), ("blind3 ", 15, 14, 15, 0.2)):
        v = {m[len(word):]: round(float(q), 3) for m, q in new.items() if m.startswith(word)}
        check(f"{word}strokes: {near} of {n} curves within 0.01 mm of Alias', {most} within 1.1 mm, all within {far} mm",
              len(v) == n and sum(q < 0.01 for q in v.values()) >= near and sum(q < 1.1 for q in v.values()) >= most and max(v.values()) < far, v)
    check("half of all curves within 0.1 mm, the mean distance less than a third of before", np.median(x[:, 2]) < 0.1 and x[:, 3].mean() < x[:, 1].mean() / 3)
    v = {}
    for name, tol, size, P, S, alias in perspective():
        got = sf.fit(P, 3, tol * size, 2, S, tol)
        cvs[name] = float(np.abs(got[1] - alias[1]).max()) / (tol * size) if got[1].shape == alias[1].shape else 9e9
        v[name] = round(float(apart(got, alias, 3)[0]), 3), round(float(got[0][1]), 5), round(float(alias[0][1]), 5)
    fresh = {n: q for n, q in v.items() if n[:6] in ("view C", "view D", "view E")}
    for name, some, n, knots, near, known in (
            ("three perspective views the size of a pixel was not found with, 15 strokes", fresh, 15, 15, 14, {"view C 5": 1.5}),
            ("the three older perspective views, 12 strokes", {n: q for n, q in v.items() if n not in fresh}, 12, 11, 10,
             {"view A, bow, tolerance 1": 23.4, "view B, S": 50.1})):
        check(f"{name}: Alias' knot in {knots}, {near} curves within 1 mm of Alias', {len(known)} known ones farther off",
              len(some) == n and sum(abs(a - b) < 1e-5 for _d, a, b in some.values()) >= knots and all(q[0] < known.get(m, 1.0) for m, q in some.items()), some)
    # ("view A, bow, tolerance 1": 10.8 mm until the rule for halvings that make the curve worse; Alias' knot was not found before either)
    v = ladders()
    check("one zigzag in many sizes under eleven cameras, windows and tolerances: Alias changes its knots at the same size over tolerance x "
          "perspective_size (0.533 to 0.645) as in the orthographic view; no curve from 90 degrees on",
          len(v) == 12 and v.pop("angle 100") is None and all(0.530 < a <= b < 0.648 for a, b in v.values()), v)
    leg = {n: q for n, q in new.items() if n.startswith("blind5 ")}
    late = [q for n, q in leg.items() if "late" in n]
    check("40 orthographic strokes with a halved span: 38 within 1.1 mm of Alias' curve, all of the 16 recorded late",
          len(leg) == 40 and sum(q < 1.1 for q in leg.values()) >= 38 and len(late) == 16 and sum(q < 1.1 for q in late) == 16,
          {n[7:]: round(float(q), 2) for n, q in leg.items() if q >= 1.1})
    known = {"B tol 30", "blind S spans 4", "blind S wide", "blind gentle sweep", "blind shallow S", "blind2 four bends spans 4", "blind2 sweep back",
             "blind2 three bends 2", "blind3 small bow", "blind3 small bow, other zoom", "h1", "blind nearly straight",
             "blind2 check S, 2 mm steps"}      # (the last one: exact until Alias' choice between equally cheap points was built, 0.1 mm off since)
    old = [n for n in cvs if not n.startswith(("stroke", "blind5", "view")) and cvs[n] >= 0.02 and n not in known]
    good = sum(q < 0.02 for q in cvs.values())
    check("the CVs themselves within 0.02 of tolerance x pixel: 166 of all strokes, 38 of the 40 with a halved span, 23 of the 27 in perspective; "
          "none that was so before is lost", good >= 166 and not old and sum(q < 0.02 for n, q in cvs.items() if n in leg) >= 38
          and sum(q < 0.02 for n, q in cvs.items() if n.startswith(("view", "perspective"))) >= 23, (good, old))
    v = later()
    n = {w: (len(q), sum(e is not None and e < 0.02 for _n, e, _d in q)) for w, q in v.items()}
    if "--list" in sys.argv:
        print({w: [(m, e and round(e, 3), round(d, 2)) for m, e, d in q if e is None or e >= 0.02] for w, q in v.items()})
    # (drawn to find the rules, so no measure of how often the fit is right: that is what the blind sets are for)
    check("strokes whose halving makes the curve worse: Alias' CVs in 13 of 14, 15 of 17 and 35 of 41", all(
        n[w][0] == a and n[w][1] >= b for w, a, b in (("refit", 14, 13), ("worse", 17, 15), ("limits", 41, 35))), n)
    check("the seventh blind set (37 as recorded, before Alias' choice between equal points): Alias' CVs in 44 of 48; the sixth: 46 of 49", n["blind7"][0] == 48 and n["blind7"][1] >= 44
          and n["blind6"][0] == 49 and n["blind6"][1] >= 46, n)
    check("six strokes with equally cheap points, at five places of the window, mirrored, swapped and backwards: Alias' CVs in all 46", n["place"] == (46, 46), n["place"])
    far = sorted(d for _n, _e, d in v["blind8"])
    check("the eighth blind set, recorded after the final code was frozen, default options, 20 orthographic and 8 in a new perspective view: Alias' CVs in 26 of "
          "28, 27 curves within 5 mm, one 59 mm off", n["blind8"][0] == 28 and n["blind8"][1] >= 26 and far[26] < 5.0 and far[27] < 60.0, (n["blind8"], far[25:]))
    far = {m: round(d, 2) for m, _e, d in v["zigzag"]}
    check("five zigzags with Maximum Spans 25: three curves within 0.2 mm of Alias', two (one span more than Alias) within 36 mm", len(far) == 5
          and sorted(far.values())[2] < 0.2 and max(far.values()) < 36.0, far)
    n = alone()
    check("the cost of a point: every product, sum, quotient and root rounded on its own (against exact fractions; joined ones would show)",
          n[1] == 0 and n[2] > 1000, n)
    print(len(FAILED), "failed")
    raise SystemExit(len(FAILED) > 0)
