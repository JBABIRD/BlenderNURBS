# SPDX-License-Identifier: GPL-3.0-or-later
"""Made-up parts with a wall thickness for Pick B-Side (dev/smoke_test.py, dev/stress_bside.py): every surface is known to be on the outside
("A"), on the inside ("B") or part of the rim ("R"). Lengths in mm.

A part is a list of (label, surface, trim loops or None); `make` puts it into the scene."""
import json
import math
import random

import numpy as np

LINE = [0.0, 0.0, 1.0, 1.0]


def plane(o, u, v, loops=None):
    """The parallelogram o, u, v; loops: trims in shares of u and v."""
    o, u, v = (np.array(x, float) for x in (o, u, v))
    return (1, 1, LINE, LINE, 2, 2, [tuple(o + a * u + b * v) for a in (0, 1) for b in (0, 1)], None), loops


def flat(points, holes=(), to=lambda x, y: (x, y, 0.0)):
    """A flat face with the outline `points` and holes, in the plane coordinates of `to`."""
    P = np.array(points, float)
    lo, hi = P.min(axis=0), P.max(axis=0)
    d = hi - lo
    o = np.array(to(*lo))
    s, _ = plane(o, np.array(to(hi[0], lo[1])) - o, np.array(to(lo[0], hi[1])) - o)
    return s, [[tuple(p) for p in ((np.array(lp, float) - lo) / d).tolist()] for lp in (points, *holes)]


def ruled(a, b):
    """Between two curves of the same degree and knots: (degree, knots, points, weights)."""
    P = [p for q in zip(a[2], b[2]) for p in q]
    W = None if a[3] is None else [w for q in zip(a[3], b[3]) for w in q]
    return (a[0], 1, a[1], LINE, len(a[2]), 2, P, W), None


def arc(c, r, a0, a1, to):
    """An arc of at most half a circle as one curve (degree 2, two spans)."""
    P, W = [], []
    h = (a1 - a0) / 4
    for i in range(5):
        a = a0 + i * h
        f = 1.0 if i % 2 == 0 else 1.0 / math.cos(h)
        P.append(tuple(to(c[0] + f * r * math.cos(a), c[1] + f * r * math.sin(a))))
        W.append(math.cos(h) if i % 2 else 1.0)
    return 2, [0, 0, 0, 0.5, 0.5, 1, 1, 1], P, W


def circle(c, r, n=64, a0=0.0, a1=2 * math.pi):
    k = n if a1 - a0 > 6.28 else n + 1
    return [(c[0] + r * math.cos(a0 + (a1 - a0) * i / n), c[1] + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(k)]


def tube(c, r, z0, z1, label):
    """An upright cylinder in two halves."""
    return [(label, *ruled(*(arc(c, r, a, a + math.pi, lambda x, y, z=z: (x, y, z)) for z in (z0, z1)))) for a in (0.0, math.pi)]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def walls(pts, z0, z1, label):
    """Upright faces over a closed outline."""
    return [(label, *plane((*p, z0), (q[0] - p[0], q[1] - p[1], 0), (0, 0, z1 - z0))) for p, q in zip(pts, pts[1:] + pts[:1])]


def level(z):
    return lambda x, y: (x, y, z)


def tray(t=2.5, size=(200.0, 120.0), h=30.0, ribs=0, bosses=(), holes=(), split=False):
    """An open tray: outside below, inside above; ribs across it, bosses with a blind hole (x, y), round holes (x, y, r) through the floor."""
    X, Y = size
    out, ins = box(0, 0, X, Y), box(t, t, X - t, Y - t)
    p = []
    cuts = [circle(q[:2], q[2]) for q in holes]
    if split:           # the outside in three fields
        for a, b in ((0, 0.3), (0.3, 0.55), (0.55, 1)):
            p.append(("A", *flat(box(a * X, 0, b * X, Y), [c for c in cuts if a * X < c[0][0] < b * X], level(0.0))))
    else:
        p.append(("A", *flat(out, cuts, level(0.0))))
    p += walls(out, 0, h, "A")
    feet = []
    w = 0.6 * t
    for i in range(ribs):
        x = X * (i + 0.5) / ribs
        q = box(x - w / 2, 0.2 * Y, x + w / 2, 0.8 * Y)
        feet.append(q)
        p += walls(q, t, 0.8 * h, "B") + [("B", *flat(q, (), level(0.8 * h)))]
    for c in bosses:
        feet.append(circle(c, 5.0))
        p += tube(c, 5.0, t, 0.6 * h, "B") + tube(c, 3.0, t + 1.0, 0.6 * h, "B")
        p += [("B", *flat(circle(c, 5.0), [circle(c, 3.0)], level(0.6 * h))), ("B", *flat(circle(c, 3.0), (), level(t + 1.0)))]
    for x, y, r in holes:
        p += tube((x, y), r, 0, t, "R")
    p.append(("B", *flat(ins, feet + cuts, level(t))))
    p += walls(ins, t, h, "B")
    p.append(("R", *flat(out, [ins], level(h))))
    return p


def swept(outline, length):
    """A profile in x, z drawn along y: outline = [(label, (x, z), (x, z))] or, for an arc, [(label, centre, radius, angle, angle)] in order; the two
    flat ends are rim."""
    p, pts = [], []
    at = lambda y: lambda x, z: (x, y, z)           # noqa: E731
    for s in outline:
        if len(s) == 3:
            (x0, z0), (x1, z1) = s[1:]
            p.append((s[0], *plane((x0, 0, z0), (x1 - x0, 0, z1 - z0), (0, length, 0))))
            pts.append((x0, z0))
        else:
            _l, c, r, a0, a1 = s
            p.append((s[0], *ruled(arc(c, r, a0, a1, at(0.0)), arc(c, r, a0, a1, at(length)))))
            pts += [(c[0] + r * math.cos(a0 + (a1 - a0) * i / 24), c[1] + r * math.sin(a0 + (a1 - a0) * i / 24)) for i in range(24)]
    return p + [("R", *flat(pts, (), at(y))) for y in (0.0, length)]


def flanged(t=1.0, r=1.5, w=80.0, h=20.0, length=150.0, rim="flat", mix=None):
    """A sheet with a flange bent up (inner radius r). rim: "flat", "round" (one face), "halves" (two), "edges" (small roundings beside a flat one)."""
    c, q = (w, t + r), math.pi / 2
    e = h + t
    out = [("A", (0, 0), (w, 0)), ("A", c, r + t, -q, 0.0), ("A", (w + r + t, t + r), (w + r + t, e))]
    back = [("B", (w + r, e), (w + r, t + r)), ("B", c, r, 0.0, -q), ("B", (w, t), (0, t))]
    top, left = (w + r + t / 2, e), (0, t / 2)
    if rim == "round":
        a, b = [("R", top, t / 2, 0.0, math.pi)], [("R", left, t / 2, q, 3 * q)]
    elif rim == "halves":
        a, b = [("A", top, t / 2, 0.0, q), ("B", top, t / 2, q, 2 * q)], [("B", left, t / 2, q, 2 * q), ("A", left, t / 2, 2 * q, 3 * q)]
    elif rim == "edges":
        k = 0.25 * t
        a = [("A", (w + r + t - k, e), k, 0.0, q), ("R", (w + r + t - k, e + k), (w + r + k, e + k)), ("B", (w + r + k, e), k, q, 2 * q)]
        b = [("B", (0, t - k), k, q, 2 * q), ("R", (-k, t - k), (-k, k)), ("A", (0, k), k, 2 * q, 3 * q)]
    else:
        a, b = [("R", (w + r + t, e), (w + r, e))], [("R", (0, t), (0, 0))]
    return swept(out + a + back + b, length)


def joggled(t=1.2, step=2.0, length=100.0):
    """A sheet with a sharp step on both sides."""
    return swept([("A", (0, 0), (50, 0)), ("A", (50, 0), (50, step)), ("A", (50, step), (100, step)), ("R", (100, step), (100, step + t)),
                  ("B", (100, step + t), (50 - t, step + t)), ("B", (50 - t, step + t), (50 - t, t)), ("B", (50 - t, t), (0, t)), ("R", (0, t), (0, 0))], length)


def stepped(t=2.0, step=1.5, length=100.0):
    """A sheet that is thicker on one half: the step is on the inside only."""
    return swept([("A", (0, 0), (100, 0)), ("R", (100, 0), (100, t + step)), ("B", (100, t + step), (50, t + step)), ("B", (50, t + step), (50, t)),
                  ("B", (50, t), (0, t)), ("R", (0, t), (0, 0))], length)


def hemmed(t=1.0, gap=0.2, back=12.0, length=120.0):
    """A sheet folded back onto itself at one border: the outside goes round it, the rim is the end of the folded part."""
    q, r = math.pi / 2, gap / 2
    c = (80.0, t + r)
    return swept([("A", (0, 0), (80, 0)), ("A", c, r + t, -q, q), ("A", (80, 2 * t + gap), (80 - back, 2 * t + gap)),
                  ("R", (80 - back, 2 * t + gap), (80 - back, t + gap)), ("B", (80 - back, t + gap), (80, t + gap)), ("B", c, r, q, -q),
                  ("B", (80, t), (0, t)), ("R", (0, t), (0, 0))], length)


def hollow_shape(u, v):
    """A crowned panel 400 x 260 mm."""
    x, y = 400 * (u - 0.5), 260 * (v - 0.5)
    return np.array([x, y, -x * x / 900 - y * y / 500 + 6 * math.sin(3 * u + 2 * v)])


def net(f, u, v, n=8):
    """A bicubic patch with the control points f(u, v) over the given ranges."""
    kn = [0.0] * 4 + [i / (n - 3) for i in range(1, n - 3)] + [1.0] * 4
    g = [sum(kn[i + 1:i + 4]) / 3 for i in range(n)]
    return (3, 3, kn, kn, n, n, [tuple(f(u[0] + a * (u[1] - u[0]), v[0] + b * (v[1] - v[0]))) for a in g for b in g], None), None


def panel(thickness=lambda u, v: 1.2, fields=(1, 1), back=(1, 1), rim=True):
    """The crowned panel with an offset inside; fields, back: into how many patches outside and inside are split."""
    def inside(u, v):
        e = 1e-4
        n = np.cross(hollow_shape(u + e, v) - hollow_shape(u - e, v), hollow_shape(u, v + e) - hollow_shape(u, v - e))
        return hollow_shape(u, v) - thickness(u, v) * n / np.linalg.norm(n)
    p = []
    for label, f, (m, n) in (("A", hollow_shape, fields), ("B", inside, back)):
        s, _ = net(f, (0, 1), (0, 1), 12)
        for i in range(m):
            for j in range(n):      # (one patch cut into fields by trims: the fields fit exactly)
                a, b, c, d = i / m, (i + 1) / m, j / n, (j + 1) / n
                p.append((label, s, None if m * n == 1 else [[(a, c), (b, c), (b, d), (a, d)]]))
    if rim:
        P = [np.array(s[6]).reshape(12, 12, 3) for s in (net(hollow_shape, (0, 1), (0, 1), 12)[0], net(inside, (0, 1), (0, 1), 12)[0])]
        kn = net(hollow_shape, (0, 1), (0, 1), 12)[0][2]
        for cut in (np.s_[0, :], np.s_[-1, :], np.s_[:, 0], np.s_[:, -1]):
            p.append(("R", *ruled(*((3, kn, [tuple(x) for x in q[cut]], None) for q in P))))
    return p


def waffle(n=4, cell=20.0, h=12.0, t=2.0):
    """A plate with deep square pockets: the tops of all ribs are one face, which also closes the border."""
    s = n * cell + (n + 1) * t
    out = box(0, 0, s, s)
    p = [("A", *flat(out, (), level(0.0)))] + walls(out, 0, h, "A")
    holes = []
    for i in range(n):
        for j in range(n):
            x, y = t + i * (cell + t), t + j * (cell + t)
            q = box(x, y, x + cell, y + cell)
            holes.append(q)
            p += walls(q, t, h, "B") + [("B", *flat(q, (), level(t)))]
    return p + [("R", *flat(out, holes, level(h)))]


def block(x=100.0, y=80.0, z=30.0):
    q = box(0, 0, x, y)
    return [("A", *flat(q, (), level(0.0))), ("A", *flat(q, (), level(z)))] + walls(q, 0, z, "A")


def turned_over(part, share=0.5, seed=1):
    """Some of the faces with the other side up."""
    rnd = random.Random(seed)
    out = []
    for label, s, loops in part:
        if rnd.random() < share:
            du, dv, ku, kv, nu, nv, P, W = s
            back = [i * nv + nv - 1 - j for i in range(nu) for j in range(nv)]
            s = (du, dv, ku, [kv[0] + kv[-1] - k for k in reversed(kv)], nu, nv, [P[k] for k in back], None if W is None else [W[k] for k in back])
            loops = None if loops is None else [[(u, kv[0] + kv[-1] - v) for u, v in lp] for lp in loops]
        out.append((label, s, loops))
    return out


def moved(part, most, seed=2):
    """Every face moved by up to `most` mm in a direction of its own (gaps between neighbours up to twice that)."""
    rnd = random.Random(seed)
    out = []
    for label, s, loops in part:
        d = np.array([rnd.uniform(-1, 1) for _ in range(3)])
        d *= most * rnd.random() / np.linalg.norm(d)
        out.append((label, (*s[:6], [tuple(np.array(p) + d) for p in s[6]], s[7]), loops))
    return out


def placed(part, at=(0.0, 0.0, 0.0)):
    return [(label, (*s[:6], [tuple(np.array(p) + at) for p in s[6]], s[7]), loops) for label, s, loops in part]


def make(root, bpy, part, name, k, group=True):
    """The part in the scene (k: scene units of a mm), in a group of its own: ({object name: label}, the group)."""
    import sys
    cs = sys.modules[root.__name__ + ".cadshare"]
    want = {}
    g = cs.new_group(bpy.context, name) if group else None
    for i, (label, s, loops) in enumerate(part):
        s = (*s[:6], [tuple(c * k for c in p) for p in s[6]], s[7])
        ob = root.create_cage(f"{name} {label}{i}", s, [bpy.context.scene.collection])
        if loops:
            ob["sc_trim"] = json.dumps({"loops": loops})
        root.rebuild_display(ob)
        if g is not None:
            cs._parent(ob, g)
        want[ob.name] = label
    bpy.context.view_layer.update()
    return want, g


def parts():
    """{name: part}: the shapes with a known answer."""
    vary = lambda u, v: 0.7 + 3.3 * u               # noqa: E731
    p = {"tray": tray(), "tray, outside in fields": tray(split=True),
         "tray, ribs and bosses": tray(ribs=5, bosses=[(60, 40), (140, 80)]),
         "tray, holes": tray(holes=[(50, 40, 12.0), (120, 70, 4.0), (160, 30, 1.0)]),
         "tray, all of it": tray(split=True, ribs=6, bosses=[(50, 40), (150, 60)], holes=[(85, 20, 8.0), (120, 100, 3.0)]),
         "panel 1.2": panel(), "panel 0.7 to 4": panel(vary), "panel, other fields": panel(fields=(2, 1), back=(3, 4)),
         "panel 0.7 to 4, fields": panel(vary, fields=(3, 2), back=(2, 5)), "panel without rim": panel(rim=False),
         "joggle": joggled(), "step inside": stepped(), "hem": hemmed(),
         "tray, one rim missing": tray(holes=[(50, 40, 12.0)])[:-1], "waffle": waffle(), "deep waffle": waffle(h=40.0)}
    for rim in ("flat", "round", "halves", "edges"):
        p["flange, rim " + rim] = flanged(rim=rim)
        p["thick flange, rim " + rim] = flanged(t=3.0, r=2.0, rim=rim)
    return p
