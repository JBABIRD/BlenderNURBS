# SPDX-License-Identifier: GPL-3.0-or-later
"""New Sketch Curve with a simulated mouse: stroke B recorded in Alias 2027.1 (alias_check/sketch_2027.json) drawn pixel by pixel in the same zoom
gives Alias' CVs; the same way of the mouse zoomed in ten times gives the same curve ten times smaller; a stroke in Alias' perspective view:
SURFCORE_ALIAS_CHECK=<folder alias_check> python dev/run_checks.py --events dev/events_sketch_curve.py"""
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector


def draw(win, area, region, sk, q):
    """The stroke q (pixels of the region) drawn with New Sketch Curve; returns the curve or None."""
    q = (q + (region.x, region.y)).tolist()
    old = set(bpy.data.objects.keys())
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.wm.tool_set_by_id(name="surfcore.sketch_tool")
    yield 0.2
    win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=q[0][0], y=q[0][1])
    yield 0.1
    win.event_simulate(type='LEFTMOUSE', value='PRESS', x=q[0][0], y=q[0][1])
    yield 0.1
    for x, y in q[1:]:
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
        yield 0.05
    win.event_simulate(type='LEFTMOUSE', value='RELEASE', x=q[-1][0], y=q[-1][1])
    yield 0.5
    new = [bpy.data.objects[n] for n in set(bpy.data.objects.keys()) - old if "sc_curve" in bpy.data.objects[n]]
    if len(new) != 1:
        print("FAIL one curve expected", len(new), len(sk._stroke.get("last", [])))
        return None
    return new[0]


def steps():
    vm, sk = (sys.modules[root.__name__ + "." + n] for n in ("viewmath", "sketch"))
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = area.spaces.active.region_3d
    mm = 0.001 / bpy.context.scene.unit_settings.scale_length                 # one mm in scene units
    here = os.environ.get("SURFCORE_ALIAS_CHECK") or os.path.join(os.path.expanduser("~"), "Documents", "surfcore", "alias_check")
    with open(os.path.join(here, "sketch_2027.json"), encoding="utf-8") as f:
        B = json.load(f)["B"]
    P, C = np.array(B["points_mm"], float)[:, :2], np.array(B["cvs"], float)[:, :2]
    pixels = np.rint((P - P[0]) / sk.RECORDED_PIXEL).astype(int)
    print("ok  " if np.abs((P - P[0]) / sk.RECORDED_PIXEL - pixels).max() < 0.02 else "FAIL", "the recorded stroke lies on whole pixels",
          np.ptp(pixels, axis=0).tolist())
    for zoom in (1.0, 10.0):
        rv.view_perspective, rv.view_rotation, rv.view_location = 'ORTHO', Quaternion((1, 0, 0, 0)), (0, 0, 0)
        want = sk.RECORDED_PIXEL * mm / zoom
        for _ in range(3):
            rv.update()
            a, b = (vm.region_2d_to_location_3d(region, rv, (x, 100), Vector((0, 0, 0))) for x in (100, 200))
            rv.view_distance *= want / ((b - a).length / 100)
        yield 0.3
        q = pixels - (pixels.min(axis=0) + pixels.max(axis=0)) // 2 + (region.width // 2, region.height // 2)
        if (q < 5).any() or (q > (region.width - 5, region.height - 5)).any():
            print("FAIL the window is too small for the stroke", region.width, region.height)
            return
        ob = yield from draw(win, area, region, sk, q)
        if ob is None:
            return
        crv = sys.modules[root.__name__ + ".curves"].curve_tuple(ob, world=True)
        X = np.array(crv[2])[:, :2] / mm * zoom
        off = float(np.linalg.norm(X - X[0] - (C - C[0]), axis=1).max()) if len(X) == len(C) else None
        print("ok  " if off is not None and off < 0.5 else "FAIL", f"zoom {zoom:g}: {len(sk._stroke['last'])} points, {len(X)} CVs, off Alias' by",
              off, "mm (at Alias' zoom)")
    # a perspective view as in Alias: the same eye and the same angle per pixel, the stroke at the same pixels about the line of sight
    with open(os.path.join(here, "sketch_blind3_2027.json"), encoding="utf-8") as f:
        d = json.load(f)
    v, r, space = d["perspective_view"], d["perspective bow"], area.spaces.active
    eye, target = Vector(v["eye_mm"]), Vector(v["looks_at_mm"])
    rv.view_perspective, rv.view_location, rv.view_distance = 'PERSP', target * mm, (eye - target).length * mm
    right, down = (Vector(row).normalized() for row in v["near"][1:])           # (one pixel to the right, one down: the view is rolled)
    rv.view_rotation = Matrix((right, -down, right.cross(-down))).transposed().to_quaternion()
    space.clip_start, space.clip_end = 10 * mm, 100000 * mm
    middle = (region.width / 2, region.height / 2)
    want = np.tan(np.radians(v["angle_of_view"] / 2)) / (v["window_px"][0] / 2)
    for _ in range(3):                                                        # (the lens counts from the next redraw on)
        area.tag_redraw()
        yield 0.3
        a, b = (vm.region_2d_to_vector_3d(region, rv, (middle[0] + x, middle[1])) for x in (0, 100))
        space.lens *= np.tan(a.angle(b)) / 100 / want
    # Alias' limits hang on the height of the window and the distance of the point looked at (SKETCH_2027.md, "The size of a pixel in perspective"):
    # here the window is another one, so the point looked at goes along the line of sight until the size is that of Alias' window
    def size(distance, width, height):
        half = want * max(width, height * 0.4 / 0.285) / 2
        return distance * 2 * half / (1 - half ** 2) / height
    far = (eye - target).length
    far *= size(far, *v["window_px"]) / size(far, region.width, region.height)
    rv.view_location, rv.view_distance = (eye + (target - eye).normalized() * far) * mm, far * mm
    area.tag_redraw()
    yield 0.3
    S = np.array(r["points_px"], float)
    first, axis = np.array(v["near"][0]) - v["eye_mm"], np.array(v["near"][1:])
    sight = -(axis @ first) / (axis ** 2).sum(axis=1)                          # (the pixel the line of sight goes through)
    q = np.rint((S - sight) * (1, -1) + middle).astype(int)
    if (q < 5).any() or (q > (region.width - 5, region.height - 5)).any():
        print("FAIL the window is too small for the stroke in the perspective view", region.width, region.height, q.min(axis=0), q.max(axis=0))
        return
    ob = yield from draw(win, area, region, sk, q)
    if ob is None:
        return
    P, C, L = (np.array(x, float)[:, :2] for x in (r["points_mm"], r["cvs"], sk._stroke["last"]))
    ends = np.linalg.norm(L[[0, -1]] / mm - P[[0, -1]], axis=1).max()
    print("ok  " if len(L) > len(P) - 3 and ends < 4 else "FAIL", f"perspective: {len(L)} of {len(P)} points, the stroke's ends off Alias' by", float(ends),
          "mm (a pixel is 2 to 3 mm there)")
    X = np.array(sys.modules[root.__name__ + ".curves"].curve_tuple(ob, world=True)[2])[:, :2] / mm
    off = float(np.linalg.norm(X - C, axis=1).max()) if len(X) == len(C) else None
    print("ok  " if off is not None and off < 6 else "FAIL", f"perspective: {len(X)} CVs, off Alias' by", off, "mm")
    # not in Alias: a view of 90 degrees and more (Alias makes no curve there), and the view through a camera
    P = np.array(r["points_px"], float)
    small = np.rint((P - P.mean(axis=0)) * (1, -1) * 0.4 + (region.width / 2, region.height * 0.35)).astype(int)
    small = small[np.r_[True, np.any(np.diff(small, axis=0) != 0, axis=1)]]
    cam = bpy.data.objects.new("events_camera", bpy.data.cameras.new("events_camera"))
    bpy.context.scene.collection.objects.link(cam)
    cam.matrix_world = Matrix.Translation(eye * mm) @ rv.view_rotation.to_matrix().to_4x4()
    cam.data.clip_start, cam.data.clip_end = 10 * mm, 100000 * mm
    for name, lens in (("wide angle", 20.0), ("camera", 50.0)):
        space.lens = lens
        if name == "camera":
            bpy.context.scene.camera, rv.view_perspective = cam, 'CAMERA'
        area.tag_redraw()
        yield 0.5
        ob = yield from draw(win, area, region, sk, small)
        if ob is None:
            return
        crv, L = sys.modules[root.__name__ + ".curves"].curve_tuple(ob, world=True), np.array(sk._stroke["last"])
        off = sk._off(crv, L) / float(np.ptp(L, axis=0).max())
        print("ok  " if rv.view_perspective == ('CAMERA' if name == "camera" else 'PERSP') and off < 0.1 else "FAIL", f"{name}: {len(crv[2])} CVs, off the stroke by",
              round(100 * off, 2), "% of its size")
