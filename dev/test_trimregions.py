# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of trimregions.py (no Blender needed): python dev/test_trimregions.py"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "blender_addon", "surfcore_surfacing"))
import trimregions as tr  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{info}]"))
    if not ok:
        fails.append(name)


def square(n=16):
    s = [(k / n, 0.0) for k in range(n)] + [(1.0, k / n) for k in range(n)]
    s += [(1 - k / n, 1.0) for k in range(n)] + [(0.0, 1 - k / n) for k in range(n)]
    return [s]


def circle(cx, cy, rx, ry, n=64):
    return [(cx + rx * math.cos(2 * math.pi * k / n), cy + ry * math.sin(2 * math.pi * k / n)) for k in range(n + 1)]


def area(loops):
    return sum(tr.signed_area(lp) for lp in loops)


def bbox(lp):
    P = np.array(lp)
    return tuple(np.round(P.min(axis=0), 6)), tuple(np.round(P.max(axis=0), 6))


D = ((0.0, 1.0), (0.0, 1.0))
line = [(0.4, -0.2), (0.4, 1.2)]
circ = circle(0.7, 0.5, 0.125, 0.25)
a_circ = math.pi * 0.125 * 0.25

# Alias' test (alias_check/TRIM_2027.md): plate, line across, circle
R = tr.Regions(square(), [line, circ], D)
check("line + circle: 3 regions", len(R.faces()) == 3, len(R.faces()))
keep, new, n = tr.trim_result(square(), [line, circ], D, [(0.2, 0.5)], "KEEP")
check("Keep the left part: one loop 0..0.4", len(keep) == 1 and bbox(keep[0]) == ((0.0, 0.0), (0.4, 1.0)),
      [bbox(lp) for lp in keep])
keep, new, n = tr.trim_result(square(), [line, circ], D, [(0.7, 0.5)], "DISCARD")
check("Discard the circle: the plate with a hole, the line does not cut", len(keep) == 2
      and bbox(keep[0]) == ((0.0, 0.0), (1.0, 1.0)) and abs(area(keep) - (1 - a_circ)) < 2e-3,
      (len(keep), area(keep)))
keep, new, n = tr.trim_result(square(), [line, circ], D, [(0.2, 0.5), (0.7, 0.5)], "DIVIDE")
check("Divide left part and circle: the rest is the right part with a hole; two new surfaces",
      len(new) == 2 and len(keep) == 2 and abs(area(keep) - (0.6 - a_circ)) < 2e-3
      and sorted(round(area(x), 3) for x in new) == sorted([round(a_circ, 3), 0.4]),
      (len(keep), area(keep), [area(x) for x in new]))
keep, new, n = tr.trim_result(square(), [line, circ], D, [(0.2, 0.5), (0.25, 0.3)], "KEEP")
check("Two selectors in one region count once", n == 1, n)
keep, new, n = tr.trim_result(square(), [line, circ], D, [(0.9, 0.9), (0.7, 0.5)], "KEEP")
check("Keep the right part and the circle: one loop 0.4..1 (the circle is inside, both kept)",
      len(keep) == 1 and bbox(keep[0]) == ((0.4, 0.0), (1.0, 1.0)), [bbox(lp) for lp in keep])

# a curve that stops inside does not cut (Alias: its ends show yellow); Extend reaches the edges
short = [(0.5, 0.1), (0.5, 0.9)]
R = tr.Regions(square(), [short], D)
check("A curve ending inside does not cut", len(R.faces()) == 1, len(R.faces()))
check("... its ends are marked open", [m[0] for m in R.markers()] == ["open", "open"], R.markers())
R = tr.Regions(square(), [short], D, extend=0.5)
check("Extend: the curve reaches the edges and cuts", len(R.faces()) == 2, len(R.faces()))
# a projected curve that stops a little short of the edges (sampling) still cuts
nearly = [(0.3, 0.004), (0.3, 0.996)]
R = tr.Regions(square(), [nearly], D)
check("A curve 0.004 short of both edges cuts (gap closing)", len(R.faces()) == 2, len(R.faces()))
check("... its ends are marked ok", [m[0] for m in R.markers()] == ["ok", "ok"], R.markers())

# crossing lines: four regions
R = tr.Regions(square(), [[(-0.1, 0.5), (1.1, 0.5)], [(0.5, -0.1), (0.5, 1.1)]], D)
check("Two crossing lines: 4 regions", len(R.faces()) == 4, len(R.faces()))
keep, new, n = tr.trim_result(square(), [[(-0.1, 0.5), (1.1, 0.5)], [(0.5, -0.1), (0.5, 1.1)]], D,
                              [(0.25, 0.25), (0.75, 0.75)], "KEEP")
check("Keep two opposite quarters: two loops of 0.25 each", len(keep) == 2
      and all(abs(tr.signed_area(lp) - 0.25) < 1e-9 for lp in keep), [tr.signed_area(lp) for lp in keep])

# an already trimmed surface with a hole; a line through the hole
hole = [list(reversed(circle(0.5, 0.5, 0.1, 0.1)[:-1]))]
loops = square() + hole
keep, new, n = tr.trim_result(loops, [[(0.5, -0.1), (0.5, 1.1)]], D, [(0.2, 0.5)], "KEEP")
a_h = math.pi * 0.01
check("Trimmed surface with a hole, a line through it: keep the left half (a notch, no hole)",
      len(keep) == 1 and abs(area(keep) - (0.5 - a_h / 2)) < 2e-3, (len(keep), area(keep)))
# the trimmed-away area is not a region
R = tr.Regions(loops, [], D)
check("A surface with a hole: one region", len(R.faces()) == 1 and R.face_at((0.5, 0.5)) is None,
      (len(R.faces()), R.face_at((0.5, 0.5))))
# domain other than 0..1
D2 = ((2.0, 4.0), (10.0, 30.0))
sq2 = [[(2 + 2 * x, 10 + 20 * y) for x, y in square()[0]]]
keep, new, n = tr.trim_result(sq2, [[(3.0, 5.0), (3.0, 35.0)]], D2, [(2.5, 20.0)], "KEEP")
check("Other domain: keep u 2..3", len(keep) == 1 and bbox(keep[0]) == ((2.0, 10.0), (3.0, 30.0)),
      [bbox(lp) for lp in keep])
# a wavy curve crossing the boundary four times
wave = [(x, 0.5 + 0.7 * math.sin(2 * math.pi * x)) for x in np.linspace(-0.05, 1.05, 400)]
R = tr.Regions(square(), [wave], D)
check("A wave leaving and re-entering: 4 regions", len(R.faces()) == 4, len(R.faces()))
# two lines that meet end to end, their ends apart by rounding
for e in (0.0, 1e-7, -1e-7):
    keep, new, n = tr.trim_result(square(), [[(0.4, -0.1), (0.4, 0.5)], [(0.4 + e, 0.5 + e), (0.4, 1.1)]], D, [(0.2, 0.2)], "KEEP")
    check(f"Two lines end to end, {e:g} apart: keep the left 0.4", len(keep) == 1 and abs(area(keep) - 0.4) < 1e-5,
          [tr.signed_area(lp) for lp in keep])
# a line along the border, or along the edge of an earlier trim, is no new border
for e in (0.0, 1e-9, -1e-9):
    R = tr.Regions(square(), [[(x, e) for x in np.linspace(0, 1, 23)], [(0.5, -0.1), (0.5, 1.1)]], D)
    check(f"A line along the border ({e:g} beside it): 2 regions", len(R.faces()) == 2, len(R.faces()))
# two curves that end almost on each other leave no doubled point in the loop
for e in (1e-13, 4e-10):
    keep, new, n = tr.trim_result(square(), [[(0.4, -0.1), (0.4, 0.5), (0.4 + e, 0.5 + e), (0.4, 1.1)]], D, [(0.2, 0.2)], "KEEP")
    step = min(math.dist(p, q) for p, q in zip(keep[0], keep[0][1:] + keep[0][:1]))
    check(f"Trim points {e:g} apart: stored once", len(keep) == 1 and step > 1e-9 and abs(area(keep) - 0.4) < 1e-5, step)
print(f"{len(fails)} failed" if fails else "all passed")
