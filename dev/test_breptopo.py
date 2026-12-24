# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of the shell topology for the IGES B-rep export (blender_addon/surfcore_surfacing/breptopo.py),
on analytic surfaces, without Blender:  python dev/test_breptopo.py"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blender_addon",
                                "surfcore_surfacing"))
import breptopo  # noqa: E402

FAILED = []


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({info})" if info else ""))
    if not ok:
        FAILED.append(name)


def plane(O, A, B):
    O, A, B = map(np.asarray, (O, A, B))

    def f(uvs):
        uv = np.asarray(uvs, dtype=float).reshape(-1, 2)
        P = O + uv[:, :1] * A + uv[:, 1:] * B
        n = np.cross(A, B)
        n = n / np.linalg.norm(n)
        return P, np.tile(n, (len(P), 1))
    return f


def cylinder(r, h, z0=0.0):
    def f(uvs):
        uv = np.asarray(uvs, dtype=float).reshape(-1, 2)
        a = uv[:, 0] * 2 * math.pi
        P = np.stack([r * np.cos(a), r * np.sin(a), z0 + uv[:, 1] * h], axis=1)
        N = np.stack([np.cos(a), np.sin(a), 0 * a], axis=1)      # Su x Sv points outwards
        return P, N
    return f


SQUARE = [(0, 0), (1, 0), (1, 1), (0, 1)]


def uses_of(topo):
    out = {}
    for fi, f in enumerate(topo["faces"]):
        for lp in f["loops"]:
            for u in lp:
                if not u["vertex"]:
                    out.setdefault(u["index"], []).append((fi, u["forward"]))
    return out


def cube(inward=()):
    """Unit cube (10 mm), six planes; the faces in `inward` have their normals inside."""
    s = 10.0
    F = [((0, 0, 0), (0, s, 0), (s, 0, 0)),          # bottom z=0, normal -z
         ((0, 0, s), (s, 0, 0), (0, s, 0)),          # top, +z
         ((0, 0, 0), (s, 0, 0), (0, 0, s)),          # y=0, -y
         ((0, s, 0), (0, 0, s), (s, 0, 0)),          # y=s, +y
         ((0, 0, 0), (0, 0, s), (0, s, 0)),          # x=0, -x
         ((s, 0, 0), (0, s, 0), (0, 0, s))]          # x=s, +x
    F = [(O, B, A) if k in inward else (O, A, B) for k, (O, A, B) in enumerate(F)]
    return [plane(*f) for f in F]


def normals_out(topo, evs, centre):
    ok = True
    for fi, f in enumerate(topo["faces"]):
        P, N = evs[fi]([(0.5, 0.5)])
        n = N[0] * (-1 if f["flip"] else 1)
        ok &= float(n @ (P[0] - centre)) > 0
    return ok


def main():
    # closed cube, two faces with inward normals
    evs = cube(inward=(1, 3))
    topo = breptopo.build([[SQUARE]] * 6, lambda f, uv: evs[f](uv), 1e-3)
    us = uses_of(topo)
    check("cube: 8 vertices, 12 edges, closed", len(topo["vertices"]) == 8 and len(topo["edges"]) == 12
          and topo["closed"] and topo["free"] == 0,
          f"{len(topo['vertices'])} vertices, {len(topo['edges'])} edges, closed {topo['closed']}")
    flips = {fi: f["flip"] for fi, f in enumerate(topo["faces"])}
    opp = all(len(u) == 2 and (u[0][1] ^ flips[u[0][0]]) != (u[1][1] ^ flips[u[1][0]]) for u in us.values())
    check("cube: every edge used twice, in opposite directions once the faces are turned", opp)
    check("cube: the two inward faces are turned, the normals point outwards",
          [fi for fi, f in flips.items() if f] == [1, 3] and normals_out(topo, evs, np.array([5.0, 5, 5])),
          f"turned {[fi for fi, f in flips.items() if f]}")
    vs = np.array(topo["vertices"])
    corners = {tuple(np.round(v, 6)) for v in vs}
    check("cube: vertices at the corners", corners == {(x, y, z) for x in (0, 10) for y in (0, 10) for z in (0, 10)})
    # each loop: 4 uses, the uv polylines join up
    ok = True
    for f in topo["faces"]:
        for lp in f["loops"]:
            pts = []
            for u in lp:
                uv = u["uv"] if u["forward"] else u["uv"][::-1]
                if pts:
                    ok &= np.allclose(pts[-1], uv[0], atol=1e-9)
                pts += uv
            ok &= np.allclose(pts[0], pts[-1], atol=1e-9) and len(lp) == 4
    check("cube: each loop has four edge uses whose (u, v) curves join up in loop order", ok)
    # open box: no top
    evs = cube()
    loops = [[SQUARE]] * 6
    loops[1] = []
    topo = breptopo.build(loops, lambda f, uv: evs[f](uv), 1e-3)
    check("open box: 8 vertices, 12 edges (4 free), open", len(topo["vertices"]) == 8 and len(topo["edges"]) == 12
          and topo["free"] == 4 and not topo["closed"] and topo["faces"][1] is None,
          f"{len(topo['vertices'])} vertices, {len(topo['edges'])} edges, free {topo['free']}")
    # cylinder (one closed surface with its seam) and two round caps trimmed out of squares
    r, h = 10.0, 20.0
    cyl = cylinder(r, h)
    n = 48
    circ = [(0.5 + 0.5 * math.cos(2 * math.pi * k / n), 0.5 + 0.5 * math.sin(2 * math.pi * k / n)) for k in range(n)]
    bottom = plane((-r, -r, 0), (2 * r, 0, 0), (0, 2 * r, 0))      # normal +z (inwards)
    top = plane((-r, -r, h), (2 * r, 0, 0), (0, 2 * r, 0))         # +z (outwards)
    evs = [cyl, bottom, top]
    # the cylinder's uv rectangle with dense sides (the caps' circles are polygons of 48 points)
    rect = [(k / n, 0.0) for k in range(n)] + [(1.0, 0.0), (1.0, 1.0)] + [(1 - k / n, 1.0) for k in range(1, n)] \
        + [(0.0, 1.0)]
    topo = breptopo.build([[rect], [circ], [circ]], lambda f, uv: evs[f](uv), 0.05)
    us = uses_of(topo)
    seam = [e for e, u in us.items() if len(u) == 2 and u[0][0] == u[1][0] == 0]
    check("cylinder with caps: 2 vertices, 3 edges (2 circles and the seam), closed",
          len(topo["vertices"]) == 2 and len(topo["edges"]) == 3 and topo["closed"] and len(seam) == 1,
          f"{len(topo['vertices'])} vertices, {len(topo['edges'])} edges, closed {topo['closed']}, seam {seam}")
    check("cylinder with caps: the bottom cap is turned outwards",
          [f["flip"] for f in topo["faces"]] == [False, True, False]
          and normals_out(topo, evs, np.array([0.0, 0, h / 2])),
          str([f["flip"] for f in topo["faces"]]))
    # two coplanar 100 mm squares side by side (metres), Alias' stitch tolerance 0.2 mm: their bottom and top edges
    # meet end to end on one line, which must not count as shared (it moved the corner vertices 0.2 mm apart)
    for tol in (0.00005, 0.0002, 0.001):
        evs = [plane((0, 0, 0), (0.1, 0, 0), (0, 0.1, 0)), plane((0.1, 0, 0), (0.1, 0, 0), (0, 0.1, 0))]
        topo = breptopo.build([[SQUARE], [SQUARE]], lambda f, uv: evs[f](uv), tol)
        us = uses_of(topo)
        shared = [e for e, u in us.items() if len(u) == 2 and u[0][0] != u[1][0]]
        check(f"two squares side by side, tolerance {tol * 1000:g} mm: one shared edge, 2 vertices, 3 edges",
              len(shared) == 1 and len(topo["vertices"]) == 2 and len(topo["edges"]) == 3,
              f"{len(shared)} shared, {len(topo['vertices'])} vertices, {len(topo['edges'])} edges")
    # a long edge beside two short ones: the vertex between them exactly at their corners
    evs = [plane((0, 0, 0), (100, 0, 0), (0, 50, 0)), plane((0, 50, 0), (37.123, 0, 0), (0, 40, 0)), plane((37.123, 50, 0), (62.877, 0, 0), (0, 40, 0))]
    topo = breptopo.build([[SQUARE]] * 3, lambda f, uv: evs[f](uv), 0.2)
    d = min(float(np.linalg.norm(np.array(v) - (37.123, 50, 0))) for v in topo["vertices"])
    check("a long edge beside two short ones: three shared edges, the vertex at the corners", len(topo["edges"]) - topo["free"] == 3 and d < 1e-9,
          f"{len(topo['edges']) - topo['free']} shared, {d:.1e} off")
    # two closed bands with their seams at different angles
    turned = lambda f, a: lambda uv: f(np.asarray(uv, dtype=float).reshape(-1, 2) + (a, 0))
    evs = [cylinder(30, 20), turned(cylinder(30, 25, 20), 0.2)]
    n = 48
    rect = [(k / n, 0.0) for k in range(n)] + [(1.0, 0.0), (1.0, 1.0)] + [(1 - k / n, 1.0) for k in range(1, n)] + [(0.0, 1.0)]
    topo = breptopo.build([[rect]] * 2, lambda f, uv: evs[f](uv), 0.05)
    check("two closed bands, their seams apart: only the outer rings are free", topo["free"] == 2, f"free {topo['free']}")
    print(f"{len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
