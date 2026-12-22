# SPDX-License-Identifier: GPL-3.0-or-later
"""Soft Proportional Modification's weights (softweights.py) next to the ones recorded in Alias 2027.1 (alias_check/soft_mod_2027.json):
a flat 9 x 9 CV plate on a 20 mm grid, the middle CV moved 10 mm in z, dz = 10 x weight. numpy only, no Blender.

    python dev/soft_weights_check.py [-v]       (-v: the grids of the cases that differ)

The cases on the 5 x 5 block are the increment of a second move: their distances are measured on the plate as the first move
left it (the recording's distance_exp1). Prints the largest difference in weight per case, by Alias' formulas (rule) and by the older ones."""
import importlib.util
import json
import os
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("softweights", os.path.join(ROOT, "blender_addon", "surfcore_surfacing", "softweights.py"))
sw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sw)

DEFAULTS = dict(falloff_type="EXPONENTIAL", exponent=1.0, start=0.1, end=0.9, method="DISTANCE", auto_minimum=True, minimum_weight=0.0,
                max_iterations=300, edge_weighted=True)
NAMES = {"method": {"Distance": "DISTANCE", "Volume": "VOLUME", "Diffusion": "DIFFUSION"},
         "falloff": {"Exponential": "EXPONENTIAL", "SmoothStep": "SMOOTHSTEP"}}


def load():
    with open(os.path.join(ROOT, "alias_check", "soft_mod_2027.json"), encoding="utf-8") as f:
        return json.load(f)


def options(c):
    """The case's options as softweights takes them."""
    o, out = c["options"], dict(DEFAULTS)
    out["method"] = NAMES["method"][o.get("method", "Distance")]
    out["falloff_type"] = NAMES["falloff"][o.get("falloff", "Exponential")]
    for k in ("exponent", "start", "end", "auto_minimum", "minimum_weight", "max_iterations", "edge_weighted"):
        if k in o:
            out[k] = o[k]
    return out


def setup(c, cases):
    """(net, plate CVs in mm, active, passive) of a case."""
    I, J = np.meshgrid(np.arange(9), np.arange(9), indexing="ij")
    z = np.zeros((9, 9))
    if c["passive"].startswith("block"):
        z = np.array(cases["distance_exp1"]["dz_mm"], dtype=float)         # the plate after the first move
    P = np.stack([1500.0 + 20.0 * I, 20.0 * J, z], axis=-1).reshape(-1, 3)
    act = [c["active"][0] * 9 + c["active"][1]]
    if c["passive"] == "all":
        pas = [q for q in range(81) if q not in act]
    elif c["passive"] == "all but corner":
        pas = [q for q in range(81) if q not in act and q != 80]
    elif c["passive"].startswith("block"):
        pas = [i * 9 + j for i in range(2, 7) for j in range(2, 7) if i * 9 + j not in act]
    else:                                                                   # "hook [1][6] [2][6] ...": the CVs named
        pas = [int(i) * 9 + int(j) for i, j in re.findall(r"\[(\d+)\]\[(\d+)\]", c["passive"])]
    return sw.Net(9, 9), P, act, pas


def compare(rule=True):
    """[(case, largest difference in weight, Surfcore's grid, Alias' grid)]."""
    d = load()
    cases = {c["name"]: c for c in d["cases"]}
    out = []
    for c in d["cases"]:
        o = options(c)
        if rule:
            o["rule"] = sw.RULE
        w = sw.weights([setup(c, cases)], o)[0].reshape(9, 9)
        want = np.array(c["dz_mm"], dtype=float) / 10.0
        out.append((c["name"], float(np.abs(w - want).max()), w, want))
    return out


def main():
    verbose = "-v" in sys.argv
    old = {n: e for n, e, _w, _a in compare(False)}
    print(f"{'case':30s} {'Alias rule':>12s} {'older':>12s}")
    worst = 0.0
    for n, e, w, want in compare(True):
        worst = max(worst, e)
        print(f"{n:30s} {e:12.2e} {old[n]:12.2e}")
        if verbose and e > 1e-5:
            np.set_printoptions(linewidth=200, suppress=True, precision=5)
            print("Surfcore\n", w, "\nAlias\n", want)
    print(f"largest difference by Alias' rule: {worst:.2e}")
    return worst


if __name__ == "__main__":
    main()
