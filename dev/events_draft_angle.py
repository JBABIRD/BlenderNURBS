# SPDX-License-Identifier: GPL-3.0-or-later
"""Draft Angle's colours at the pixels of a window: python dev/run_checks.py --events dev/events_draft_angle.py

A half cylinder (radius 50 mm, along Y) seen from above: the draft angle against +Z at x is acos(|x| / 50), against +X asin(x / 50)."""
import importlib
import math
import os

import bpy
import numpy as np
from mathutils import Quaternion


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    sp, sce = area.spaces.active, bpy.context.scene
    rv = sp.region_3d
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), (0, 0, 0), 0.15
    sp.overlay.show_overlays = False
    q, w = 0.05, math.sqrt(0.5)
    cv = [(x, y, z) for x, z in ((-q, 0), (-q, q), (0, q), (q, q), (q, 0)) for y in (-0.02, 0.02)]
    W = [v for a in (1, w, 1, w, 1) for v in (a, a)]
    ob = root.create_cage("half", (2, 1, [0, 0, 0, 1, 1, 2, 2, 2], [0, 0, 1, 1], 5, 2, cv, W), [sce.collection])
    root.rebuild_display(ob)
    before = sp.shading.type
    from bpy_extras.view3d_utils import location_3d_to_region_2d as to_px
    out = []

    def ok(name, good, got=""):
        out.append(good)
        print("ok  " if good else "FAIL", name, got)

    def row(tag):
        path = os.path.join(os.environ["TEMP"], tag + ".png")
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=path)
        im = bpy.data.images.load(path)
        w_, h_ = im.size
        P = np.array(im.pixels[:]).reshape(h_, w_, 4)[:, :, :3]
        bpy.data.images.remove(im)
        a, b = (to_px(region, rv, (x, 0.004, 0)) for x in (-0.049, 0.049))
        y = int(a.y) + region.y - area.y
        xs = np.arange(int(a.x) + 1, int(b.x))
        return P[y, xs + region.x - area.x], (xs + 0.5 - (a.x + b.x) / 2) * 0.098 / (b.x - a.x) * 1000

    def borders(px, mm, names):
        """(colour letters in order, where they change in mm, pixels of any other colour)"""
        ref = {"B": (0, 0, 250), "C": (32, 230, 230), "G": (0, 250, 0), "Y": (230, 230, 32), "R": (250, 0, 0)}
        L = "".join(next((k for k, c in ref.items() if np.abs(p * 255 - c).max() < 6), "?") for p in px)
        runs, at = [], []
        for i, ch in enumerate(L):
            if not runs or runs[-1] != ch:
                runs.append(ch)
                at.append(round(float(mm[i]), 2))
        return "".join(runs), at[1:], L.count("?")
    sce.surfcore_draft_vector = (1.0, 0.0, 0.0)
    sce.surfcore_draft_pos_angle, sce.surfcore_draft_neg_angle = 30.0, -30.0
    sce.surfcore_draft_eval = True
    yield 4.0                                       # the shader is compiled
    runs, at, other = borders(*row("limits"), "")
    ok("pull +X, limits 30 / -30: green, red, blue", runs.replace("?", "") == "GRB", (runs, at, other))
    ok("the colours change at x -25 and 25 within a pixel or two, sharp (the view's anti-aliasing mixes two pixels each)", other <= 4 and len(at) >= 2
       and abs(at[0] + 25) < 0.35 and abs(at[-1] - 25) < 0.35, (at, other))
    sce.surfcore_draft_pos_tol = sce.surfcore_draft_neg_tol = 10.0
    yield 4.0
    runs, at, other = borders(*row("tolerances"), "")
    want = [-25, -50 * math.sin(math.radians(20)), 50 * math.sin(math.radians(20)), 25]
    ok("tolerances 10: yellow and cyan up to 20 degrees", runs.replace("?", "") == "GYRCB" and other <= 8, (runs, at, want, other))
    sce.surfcore_curv_eval = True                   # another shade: Draft Angle goes, the view turns to Solid with it
    yield 1.0
    ok("Curvature Evaluation instead: its view", not sce.surfcore_draft_eval and sp.shading.type == 'SOLID' and sp.shading.color_type == 'VERTEX',
       (sp.shading.type, sp.shading.color_type))
    sce.surfcore_draft_eval = True
    yield 0.5
    ok("and back", not sce.surfcore_curv_eval and sp.shading.type == 'MATERIAL', sp.shading.type)
    sce.surfcore_draft_eval = False
    yield 0.5
    ok("off: the view as before", sp.shading.type == before and sp.shading.color_type != 'VERTEX', (sp.shading.type, sp.shading.color_type))
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
