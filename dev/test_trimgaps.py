# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of trimgaps.py (no Blender needed): python dev/test_trimgaps.py"""
import importlib
import math
import os
import sys
import time
import types

import numpy as np

pkg = types.ModuleType("sf")
pkg.__path__ = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blender_addon", "surfcore_surfacing")]
sys.modules["sf"] = pkg
tg = importlib.import_module("sf.trimgaps")

fails, DOM = [], ((0.0, 1.0), (0.0, 1.0))
border = [[(0, 0), (1, 0), (1, 1), (0, 1)]]


def look(name, curves, want, extend=0.0005, loops=border, dom=DOM, space=None):
    """want: [(gap in mm, curve, curve or -1)] on a surface of 1000 x 1000 mm."""
    t = time.perf_counter()
    got = tg.open_places(loops, curves, dom, space or (lambda uv: np.c_[uv * 1000.0, 0 * uv[:, 0]]), extend)
    ok = len(got) == len(want) and all(abs(g[0] - w[0]) < 0.02 * w[0] + 0.01 and {g[2], g[3]} == {w[1], w[2]} for g, w in zip(got, want))
    print(("PASS " if ok else "FAIL ") + f"{name} ({(time.perf_counter() - t) * 1000:.0f} ms)" + ("" if ok else f"  {[(round(g[0], 3), g[2], g[3]) for g in got]} for {want}"))
    if not ok:
        fails.append(name)


box = lambda g=0.0: [[(.2, .2), (.8 - g, .2)], [(.8, .2), (.8, .8)], [(.8, .8), (.2, .8)], [(.2, .8), (.2, .2)]]
look("a closed outline: nothing", box(), [])
look("one corner 3 mm open", box(.003), [(3, 0, 1)])
look("the same with Extend: closed by it", box(.003), [], extend=0.5)
look("a line ends 3 mm before another one that runs on", [[(.3, .3), (.747, .3)], [(.75, .2), (.75, .8)], [(.8, .75), (.2, .75)], [(.25, .8), (.25, .3), (.3, .3)]], [(3, 0, 1)])
look("the same, the line that runs on first", [[(.75, .2), (.75, .8)], [(.2, .3), (.747, .3)], [(.8, .75), (.2, .75)], [(.25, .8), (.25, .2)]], [(3, 0, 1)])
look("two corners open", [[(.2, .2), (.797, .2)], [(.8, .2), (.8, .795)], [(.8, .8), (.2, .8)], [(.2, .8), (.2, .2)]], [(3, 0, 1), (5, 1, 2)])
short = [[(.2, .2), (.8, .2)], [(.8, .2), (.801, .203)], [(.801, .203), (.8, .8)], [(.8, .8), (.206, .8)], [(.2, .8), (.2, .2)]]
look("a short curve: its neighbours 3 mm apart are not the open place, 6 mm elsewhere is", short, [(6, 3, 4)])
look("a curve in the middle of the surface", [[(.4, .5), (.6, .5)]], [])
look("a curve ending 4 mm before the edge", [[(-.1, .5), (.996, .5)]], [(4, 0, -1)])
look("a curve ending before both edges", [[(.002, .5), (.996, .5)]], [(2, 0, -1), (4, 0, -1)])
arc = lambda a, b, r=.3, n=80: [(.5 + r * math.cos(x), .5 + r * math.sin(x)) for x in np.linspace(a, b, n)]
look("one curve nearly closed", [arc(0, 2 * math.pi - .01)], [(3, 0, 0)])
look("two curves that cross at one end and not at the other", [[(.2, .5), (.85, .5)], [(.8, .45), (.8, .8), (.2, .8), (.2, .506)]], [(6, 0, 1)])
look("the same, the crossing just beside the end", [[(.2, .5), (.802, .5)], [(.8, .499), (.8, .8), (.2, .8), (.2, .506)]], [(6, 0, 1)])
look("two that pass beside each other without an end near", [[(.3, 0), (.3, 1)], [(.302, .0), (.302, 1)]], [])
look("closed curves alone", [arc(0, 2 * math.pi)], [])
look("no curves", [], [])
ring = [[(.5 + .3 * math.cos(a), .5 + .3 * math.sin(a)), (.5 + .3 * math.cos(b), .5 + .3 * math.sin(b))] for k in range(40) for a, b in [(k * math.pi / 20, (k + 1) * math.pi / 20)]]
ring[17][1] = tuple(np.array(ring[17][1]) * .96 + np.array(ring[17][0]) * .04)
look("40 lines round, one short", ring, [(1.88, 17, 18)])
look("a domain 0..5 x -2..2, in millimetres of the surface", [[(5 * u, 4 * v - 2) for u, v in c] for c in box(.003)], [(3, 0, 1)],
     loops=[[(5 * u, 4 * v - 2) for u, v in border[0]]], dom=((0, 5), (-2, 2)), space=lambda uv: np.c_[uv[:, 0] * 200, (uv[:, 1] + 2) * 250, 0 * uv[:, 0]])
print(f"{len(fails)} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
