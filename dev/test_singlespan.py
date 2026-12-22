# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of singlespan.py (numpy only, neither Blender nor the core): python dev/test_singlespan.py

A made-up fillet: circular-like degree 5 sections between a plane z = 0 and an upright wall along a curve, given as strips the way the
core gives them (Surface Type "STRIPS"); the inputs are such strips' own planes, so only the fit is looked at."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "blender_addon", "surfcore_surfacing"))
import singlespan as ss  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{info}]"))
    if not ok:
        fails.append(name)


class Core:
    """The one function of the core that the fit uses."""

    @staticmethod
    def surface_eval(S, uvs):
        q = np.asarray(uvs, float)
        net = np.asarray(S[6], float).reshape(S[4], S[5], 3)
        (a, da), (b, db) = ss.basis(q[:, 0], S[2], S[0]), ss.basis(q[:, 1], S[3], S[1])
        at = lambda x, y: np.einsum("ni,nj,ijd->nd", x, y, net)
        n = np.cross(at(da, b), at(a, db))
        return at(a, b).tolist(), (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)).tolist()


ARC = np.array([(0.0, 1.0), (0.0, 0.7), (0.05, 0.35), (0.35, 0.05), (0.7, 0.0), (1.0, 0.0)])        # from the wall down to the plane


def strip(f, df, a, b, r=5.0, spans=40):
    """The fillet of radius r along f (the wall's line, df its direction), from parameter a to b: (surface, chain, contacts on the plane)."""
    t, kn = np.linspace(0.0, 1.0, 1001), [0.0] * 5 + list(np.linspace(0.0, 1.0, spans + 1)) + [1.0] * 5
    x = a + (b - a) * t
    p, d = np.c_[f(x), np.zeros(len(x))], np.c_[df(x), np.zeros(len(x))]
    n = np.cross(d / np.linalg.norm(d, axis=1, keepdims=True), [0.0, 0.0, 1.0])
    B = ss.basis(t, kn, 5)[0]
    net = np.array([np.linalg.lstsq(B, p + r * (u * n + np.array([0.0, 0.0, v])), rcond=None)[0] for u, v in ARC])
    q = p[::20] + r * n[::20]
    return (5, 5, ss.bezier_knots(5), kn, 6, spans + 5, [tuple(map(float, c)) for c in net.reshape(-1, 3)], None), 0, [(False, 0, [((x + 500) / 1000, (y + 500) / 1000) for x, y, _z in q])]


PLANE = (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, [(-500.0, -500.0, 0.0), (-500.0, 500.0, 0.0), (500.0, -500.0, 0.0), (500.0, 500.0, 0.0)], None)
OPT = {"tol": [0.01, 0.1], "degree": 7, "most": 24}


def run(strips, **opt):
    pieces, notes, got = ss.fit_chain(Core, strips, ([], [PLANE]), {**OPT, **opt})
    return [p[0] for p in pieces], [n for n in notes if n], got, [p[2] for p in pieces]


def joints(patches, ring):
    """The largest difference of the first three derivatives along, each by the length, where neighbours meet."""
    out = 0.0
    pairs = list(zip(patches, patches[1:] + patches[:1])) if ring else list(zip(patches, patches[1:]))
    for a, b in pairs:
        A, B = (np.asarray(s[6]).reshape(s[4], s[5], 3) for s in (a, b))
        la, lb = np.linalg.norm(7 * (A[:, -1] - A[:, -2]), axis=1).mean(), np.linalg.norm(7 * (B[:, 1] - B[:, 0]), axis=1).mean()
        out = max(out, np.abs(A[:, -1] - B[:, 0]).max(), np.abs((A[:, -1] - A[:, -2]) / la - (B[:, 1] - B[:, 0]) / lb).max(),
                  np.abs((A[:, -1] - 2 * A[:, -2] + A[:, -3]) / la ** 2 - (B[:, 2] - 2 * B[:, 1] + B[:, 0]) / lb ** 2).max() * la)
    return out


def line(x):
    return np.c_[x * 300, x * 0]


def line_d(x):
    return np.c_[x * 0 + 300, x * 0]


def oval(x):
    return np.c_[80 * np.cos(2 * np.pi * x), -50 * np.sin(2 * np.pi * x)]


def oval_d(x):
    return 2 * np.pi * np.c_[-80 * np.sin(2 * np.pi * x), -50 * np.cos(2 * np.pi * x)]


p, notes, got, _c = run([strip(line, line_d, 0.0, 1.0)])
check("straight: one patch", len(p) == 1 and not notes and (p[0][4], p[0][5]) == (6, 8), (len(p), notes))
p, notes, got, _c = run([strip(oval, oval_d, 0.0, 0.4)])
check("open bend: a few patches in tolerance", 2 <= len(p) <= 6 and not notes and joints(p, False) < 1e-7, (len(p), notes, joints(p, False)))
three = [strip(oval, oval_d, a, b) for a, b in ((0.0, 0.3), (0.3, 0.55), (0.55, 1.0))]
p, notes, got, con = run(three)
check("ring of three: closes, smooth joints", 4 <= len(p) <= 12 and not notes and joints(p, True) < 1e-7, (len(p), notes, joints(p, True)))
uv = [q for c in con for _a, _i, line_ in c for q in line_]
check("ring: the contact line goes round once", len(uv) > 150 and np.hypot(*(np.subtract(uv[0], uv[-1]))) < 1e-6, len(uv))
z = (oval(np.array([0.3]))[0] * 1.0).tolist() + [0.0]
starts = lambda ps: np.array([np.asarray(s[6]).reshape(s[4], s[5], 3)[:, 0].mean(axis=0) for s in ps])
far = lambda ps, q: float(np.linalg.norm(starts(ps) - np.array(q), axis=1).min())
p2, notes2, _g, _c = run(three, avoid=[[*z, 20.0]])
check("no patch ends at a barred joint", far(p, z) < 8 and far(p2, z) > 15 and not notes2 and joints(p2, True) < 1e-7, (far(p, z), far(p2, z), notes2))
w = oval(np.array([0.15]))[0].tolist() + [0.0]
p3, notes3, _g, _c = run(three, at=[w])
check("a patch ends at a wanted point", far(p3, w) < 8 and not notes3, (far(p3, w), notes3))
p4, notes4, _g, _c = run(three, most=3)
check("most patches: built all the same, the notes say what misses", len(p4) == 3 and notes4 and "out of tolerance" in notes4[0], (len(p4), notes4))
check("points: text and JSON", ss.points("1 2 3, 4 5 6 7") == [([1, 2, 3], None), ([4, 5, 6], 7)] == ss.points("[[1, 2, 3], [4, 5, 6, 7]]") and ss.points("") == [])
bad = 0
for text in ("1 2", "a b c", "[1, 2]"):
    try:
        ss.points(text)
    except ValueError:
        bad += 1
check("points: what is no point is refused", bad == 3, bad)
print(f"{len(fails)} failed")
sys.exit(1 if fails else 0)
