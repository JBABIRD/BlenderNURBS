# SPDX-License-Identifier: GPL-3.0-or-later
"""How long Contact Analysis takes: 200 curved surfaces of 200 x 200 mm (a quarter of them trimmed) in two layers, and a mesh of 1 million
triangles under a plate (sphere 100 mm). With another contact.py in SPEED_OLD the same runs with that one, and whether the classes are the same:

    python dev/run_checks.py --script dev/speed_contact.py          (SPEED_ONLY=surfaces / mesh, SPEED_N=number of surfaces)"""
import importlib.util
import json
import math
import os
import sys
import time

import bpy
import numpy as np

k = 1000.0 ** -1 / bpy.context.scene.unit_settings.scale_length
ca = sys.modules[M + ".contact"]
N = int(os.environ.get("SPEED_N", "200"))
ONLY = os.environ.get("SPEED_ONLY", "")
old = None
if os.environ.get("SPEED_OLD"):
    spec = importlib.util.spec_from_file_location(M + ".contact_old", os.environ["SPEED_OLD"])
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)


def surfaces():
    KN = [0.0] * 4 + [0.5] + [1.0] * 4
    obs = []
    for n in range(N):
        i, j, up = n % 10, (n // 10) % 10, n // 100
        P = [((i + a / 4) * 200, (j + b / 4) * 200, 130 * up + 25 * math.sin(i + a / 4) * math.cos(0.7 * (j + b / 4))) for a in range(5) for b in range(5)]
        ob = root.create_cage(f"SPEED_{n}", (3, 3, KN, KN, 5, 5, [tuple(c * k for c in p) for p in P], None), [bpy.context.collection])
        if n % 4 == 0:
            c = [(0.5 + 0.3 * math.cos(t), 0.5 + 0.3 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 60, endpoint=False)]
            ob["sc_trim"] = json.dumps({"loops": [[(0, 0), (1, 0), (1, 1), (0, 1)], c]})
        root.rebuild_display(ob)
        obs.append(ob)
    return obs


def mesh():
    n = 707
    x, y = np.meshgrid(np.arange(n + 1.0), np.arange(n + 1.0), indexing="ij")
    P = np.stack([x, y, 12 * np.sin(x / 90) * np.cos(y / 70)], 2).reshape(-1, 3) * k
    q = (np.arange(n)[:, None] * (n + 1) + np.arange(n)[None]).ravel()
    T = np.concatenate([np.stack([q, q + n + 1, q + n + 2], 1), np.stack([q, q + n + 2, q + 1], 1)])
    mc = sys.modules.get(M + ".meshcore") or __import__(M + ".meshcore", fromlist=["x"])
    me = mc.fill_mesh(bpy.data.meshes.new("SPEED_mesh"), P, T)
    ob = bpy.data.objects.new("SPEED_mesh", me)
    bpy.context.scene.collection.objects.link(ob)
    S = root.create_cage("SPEED_plate", (1, 1, [0, 0, 1, 1], [0, 0, 1, 1], 2, 2, [(a * k, b * k, 150 * k) for a in (100, 300) for b in (100, 400)], None),
                         [bpy.context.collection])
    root.rebuild_display(S)
    return [ob, S]


for name, make in (("surfaces", surfaces), ("mesh", mesh)):
    if ONLY and name != ONLY:
        continue
    obs = make()
    bpy.context.view_layer.update()
    names = [o.name for o in obs]
    for o in obs:
        ca.samples(o)                                   # (the full displays, for both)
    got = {}
    for nm, mod in (("now", ca), ("old", old)):
        if mod is None:
            continue
        t = time.perf_counter()
        got[nm] = mod.analyse(names, 100 * k, 1 * k, 0.2005, 1 / k)
        print(f"SPEED {name}, {nm}: analyse {time.perf_counter() - t:.2f} s, {sum(len(c) for _d, c in got[nm].values())} points, "
              f"classes {np.bincount(np.concatenate([c for _d, c in got[nm].values()]), minlength=3).tolist()}", flush=True)
    if len(got) == 2:
        print(f"SPEED {name}: points with another class than before:", sum(int((got['now'][n][1] != got['old'][n][1]).sum()) for n in names))
    scene = bpy.context.scene
    scene.surfcore_contact_set = json.dumps(names)
    scene.surfcore_contact_sphere = 100 * k
    t = time.perf_counter()
    scene.surfcore_contact = True
    print(f"SPEED {name}: the whole run with colouring {time.perf_counter() - t:.2f} s", flush=True)
    t = time.perf_counter()
    for n in names:
        ca._shape(bpy.data.objects[n])
    print(f"SPEED {name}: looking whether anything has changed {time.perf_counter() - t:.2f} s", flush=True)
    scene.surfcore_contact = False
    for o in obs:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
