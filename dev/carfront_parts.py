# SPDX-License-Identifier: GPL-3.0-or-later
"""A made-up car front for trying and testing Design Helper: bonnet, two wings, bumper (one shape, taken apart with gaps by trims), windscreen, tyres;
also lamps, grille and a rear end.
Not a real car. In a script of dev/run_checks.py: carfront.build(root, mm in scene units)."""
import json
import math

import bpy
import numpy as np

HALF = 920.0
# (x, z in the middle), (x, z at the side) of the sections from the bumper's lower end to the windscreen
MIDDLE = ((120, 170), (20, 260), (-15, 430), (5, 610), (110, 735), (450, 850), (800, 930), (1180, 990))
SIDE = ((790, 200), (780, 300), (780, 430), (790, 520), (800, 590), (900, 625), (1080, 650), (1330, 670))


def body():
    """The control points (rows from the bumper up and to the rear, columns from left to right)."""
    out = []
    for (x, z), (sx, sz) in zip(MIDDLE, SIDE):
        half = [(sx, HALF, sz - 60), (0.7 * sx + 0.3 * x, HALF, 0.55 * sz + 0.45 * z), (0.3 * sx + 0.7 * x, 0.92 * HALF, 0.05 * sz + 0.95 * z + 8),
                (0.06 * sx + 0.94 * x, 0.58 * HALF, z - 2), (x, 0.2 * HALF, z)]
        out.append([(a, -b, c) for a, b, c in half] + [(a, b, c) for a, b, c in half[::-1]])
    return np.array(out, float)


def knots(n, d=3):
    return [0.0] * d + np.linspace(0.0, 1.0, n - d + 1).tolist() + [1.0] * d


def rounded(u0, u1, v0, v1, ru=0.012, rv=0.012, n=8):
    """A rectangle in (u, v) with round corners."""
    out = []
    for cu, cv, a in ((u1 - ru, v1 - rv, 0), (u0 + ru, v1 - rv, 1), (u0 + ru, v0 + rv, 2), (u1 - ru, v0 + rv, 3)):
        out += [[cu + ru * math.cos((a + i / n) * math.pi / 2), cv + rv * math.sin((a + i / n) * math.pi / 2)] for i in range(n + 1)]
    return out + out[:1]


LAMP = 0.49, 0.60, 0.78, 0.90                   # the opening of the right headlamp in (u, v) of the body
LIT = {"Dipped": (0.51, 0.58, 0.79, 0.83, "DIPPED"), "Indicator": (0.51, 0.58, 0.85, 0.885, "FRONT_INDICATOR")}
LIT_REAR = {"Tail": (0.51, 0.58, 0.79, 0.83, "REAR_POSITION,STOP"), "Indicator": (0.51, 0.58, 0.85, 0.885, "REAR_INDICATOR")}


def _basis(k, d, t):
    N = np.array([1.0 if a <= t < b or (t == k[-1] and a < b == t) else 0.0 for a, b in zip(k[:-1], k[1:])])
    for p in range(1, d + 1):
        N = np.array([(0.0 if k[i + p] == k[i] else (t - k[i]) / (k[i + p] - k[i]) * N[i])
                      + (0.0 if k[i + p + 1] == k[i + 1] else (k[i + p + 1] - t) / (k[i + p + 1] - k[i + 1]) * N[i + 1]) for i in range(len(k) - p - 1)])
    return N


def point(B, u, v):
    return np.einsum('i,j,ijk', _basis(knots(B.shape[0]), 3, u), _basis(knots(B.shape[1]), 3, v), B)


def rear_body(long=4200.0):
    """The front turned round and made taller: a rear."""
    B = body()
    B[..., 0] = long - 0.8 * B[..., 0]
    B[..., 2] = np.where(B[..., 2] > 430.0, 430.0 + 1.25 * (B[..., 2] - 430.0), B[..., 2])
    return B


def build(root, k, roles=True, place=None, lamps=False, rear=False, front=True):
    """k: mm in scene units; place: a function on (n, 3) points in mm. lamps: with grille, lenses in openings of the wings and lit surfaces behind them;
    rear: a rear end, too. Returns {name: object}."""
    col, out = [bpy.context.scene.collection], {}

    def surface(name, net, loop=None, role=None):
        nu, nv = net.shape[:2]
        P = net.reshape(-1, 3)
        P = (P if place is None else place(P)) * k
        o = root.create_cage(name, (3, 3, knots(nu), knots(nv), nu, nv, [tuple(p) for p in P.tolist()], None), col)
        if loop:
            o["sc_trim"] = json.dumps({"loops": loop if isinstance(loop[0][0], list) else [loop]})
        root.rebuild_display(o)
        if roles and role:
            o["surfcore_part"] = role
        out[name] = o
    u, a, b = 0.47, 0.24, 0.76

    def end(B, pre, lit, lid, lid_role):
        """Bumper, bonnet or tailgate, wings and what lies in them; pre: before the names."""
        hole = rounded(0.36, 0.45, 0.35, 0.65, 0.01, 0.01)
        surface(pre + "Bumper", B, [rounded(0.001, u, 0.001, 0.999), hole[::-1]] if lamps else rounded(0.001, u, 0.001, 0.999), "BUMPER")
        surface(pre + lid, B, rounded(u + 0.0025, 0.995, a, b, 0.03, 0.02), lid_role)
        u0, u1, v0, v1 = LAMP
        for name, s in (("Left", -1), ("Right", 1)):
            at = lambda q: q if s > 0 else 1.0 - q
            side = sorted((at(b + 0.0025), at(0.999)))
            box = lambda g: rounded(u0 + g, u1 - g, *sorted((at(v0 + g), at(v1 - g))), 0.01, 0.01)
            wing = rounded(u + 0.0025, 0.999, *side)
            surface(f"{pre}Wing {name}", B, [wing, box(0.0)[::-1]] if lamps else wing, "SKIN")
            if not lamps:
                continue
            surface(f"{pre}Lens {name}", B, box(0.0015), "LENS")
            inward = np.array([25.0 if B[0, 0, 0] < 2000.0 else -25.0, -s * 8.0, -5.0])
            for what, (p0, p1, q0, q1, kind) in lit.items():
                net = np.array([[point(B, x, at(y)) + inward for y in np.linspace(q0, q1, 4)] for x in np.linspace(p0, p1, 4)])
                surface(f"{pre}{what} {name}", net, None, "LAMP")
                if roles:
                    out[f"{pre}{what} {name}"]["surfcore_lamp"] = kind
        if lamps:
            net = np.array([[point(B, x, y) + [18.0 if B[0, 0, 0] < 2000.0 else -18.0, 0, 0] for y in np.linspace(0.33, 0.67, 6)] for x in np.linspace(0.35, 0.46, 4)])
            surface(pre + "Grille", net, None, "GRILLE")
    if front:
        end(body(), "", LIT, "Bonnet", "BONNET")
    if rear:
        end(rear_body(), "Rear ", LIT_REAR, "Tailgate", "TAILGATE")
    if not front:
        bpy.context.view_layer.update()
        return out
    glass = [[(x + 130 * abs(q) ** 2.5, q * w, z - 25 * q * q) for q in (-1, -0.6, 0, 0.6, 1)] for x, z, w in
             ((1160, 960, 740), (1400, 1110, 715), (1680, 1270, 680), (1960, 1400, 640))]
    surface("Windscreen", np.array(glass, float), None, "WINDSCREEN")
    for s, name in ((-1, "Tyre Left"), (1, "Tyre Right")):
        n = 64
        P = np.array([(860 + 325 * math.cos(2 * math.pi * i / n), s * y, 325 + 325 * math.sin(2 * math.pi * i / n)) for y in (600, 820) for i in range(n)])
        P = (P if place is None else place(P)) * k
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(p) for p in P.tolist()], [], [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n)), tuple(range(n, 2 * n))])
        o = bpy.data.objects.new(name, me)
        col[0].objects.link(o)
        if roles:
            o["surfcore_part"] = "IGNORED"
        out[name] = o
    bpy.context.view_layer.update()
    return out
