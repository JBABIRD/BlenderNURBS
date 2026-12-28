# SPDX-License-Identifier: GPL-3.0-or-later
"""The Shader Library's patterns measured in millimetres on rendered pictures, and what is left of them from far away:

    python dev/run_checks.py --both --script dev/shader_patterns.py

A flat plate of 200 x 200 mm is rendered from straight above in Cycles with the pattern's own output as its light (openings, holes); the
distance from one opening to the next comes from the picture's spectrum."""
import os
import sys
import tempfile

import bpy
import numpy as np

sn, sl = sys.modules[M + ".shadernodes"], sys.modules[M + ".shaderlib"]
sce = bpy.context.scene
k = 0.001 / sce.unit_settings.scale_length
SIZE, SEEN = 400, 80.0                                  # pixels, mm seen


def ok(what, good, *info):
    print("ok  " if good else "FAIL", what, *([] if good else info))


def picture(mat, node, output, height=200.0, slope=0.0, seen=SEEN):
    """The output of a node group in the material as a picture (rows from the bottom), seen from `height` mm."""
    t = mat.node_tree
    e = t.nodes.new("ShaderNodeEmission")
    t.links.new(t.nodes[node].outputs[output], e.inputs[0])
    t.links.new(e.outputs[0], next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL').inputs[0])
    plate.data.materials.clear()
    plate.data.materials.append(mat)
    from mathutils import Matrix
    cam.matrix_world = Matrix.Rotation(slope, 4, 'X') @ Matrix.Translation((0, 0, height * k))
    cam.data.type, cam.data.ortho_scale, cam.data.clip_start, cam.data.clip_end = 'ORTHO', seen * k, 0.1 * k, 1e5 * k
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        r = sce.render
        r.filepath = os.path.join(tmp, "p.exr")
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(r.filepath)
        px = np.empty(SIZE * SIZE * 4, dtype=np.float32)
        im.pixels.foreach_get(px)
        bpy.data.images.remove(im)
    return px.reshape(SIZE, SIZE, 4)[:, :, 0].astype(float)


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
me = bpy.data.meshes.new("Plate")
me.from_pydata([(-100 * k, -100 * k, 0), (100 * k, -100 * k, 0), (100 * k, 100 * k, 0), (-100 * k, 100 * k, 0)], [], [(0, 1, 2, 3)])
plate = bpy.data.objects.new("Plate", me)
cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
for o in (plate, cam):
    sce.collection.objects.link(o)
sce.camera = cam
sce.render.engine = 'CYCLES'
sce.cycles.samples, sce.cycles.use_denoising, sce.cycles.device, sce.cycles.max_bounces = 4, False, 'CPU', 0
sce.render.resolution_x = sce.render.resolution_y = SIZE
sce.render.resolution_percentage = 100
sce.render.image_settings.file_format = 'OPEN_EXR'
sce.view_settings.view_transform = 'Standard'

# ---- openings: how much is open, how far apart, seen straight and at an angle, near and far
m = sl.material_of("grille_honeycomb")
g = m.node_tree.nodes["Honeycomb"].inputs
c, bar, deep = (g[x].default_value for x in ("Cell Size", "Bar Width", "Depth"))
near = picture(m, "Honeycomb", "Alpha")
want = ((c - bar) / c) ** 2                             # (a little less: the corners are rounded)
free = 1 - near.mean()
ok("Honeycomb: open share", want - 0.05 < free < want + 0.005, free, want)
f = np.abs(np.fft.fft(near.mean(axis=1) - near.mean(), n=8 * SIZE))[:4 * SIZE]
row = 8 * SEEN / (np.argmax(f[20:]) + 20)
ok(f"Honeycomb: rows {c / 2} mm apart", abs(row - c / 2) < 0.02 * c, row)
side = 1 - picture(m, "Honeycomb", "Alpha", slope=0.7).mean()
ok("Honeycomb: at an angle its walls close a part of the openings", side < free - 0.05, side, free)
far = picture(m, "Honeycomb", "Alpha", height=40000.0)
ok("Honeycomb: from far away an even half-tone of the same share, no pattern left", far.std() < 0.01 and abs(1 - far.mean() - free) < 0.06,
   far.std(), 1 - far.mean(), free)

m = sl.material_of("grille_expanded")
g = m.node_tree.nodes["Expanded Metal"].inputs
a, b, w = (g[x].default_value for x in ("Mesh Length", "Mesh Width", "Strand Width"))
near = picture(m, "Expanded Metal", "Alpha")
pitch = 1 / (1 / a ** 2 + 1 / b ** 2) ** 0.5
want, free = ((pitch - w) / pitch) ** 2, 1 - near.mean()
ok("Expanded Metal: open share", want - 0.05 < free < want + 0.005, free, want)
for name, ax, size in (("long", 0, a), ("short", 1, b)):
    f = np.abs(np.fft.fft(near.mean(axis=ax) - near.mean(), n=8 * SIZE))[:4 * SIZE]
    got = 8 * SEEN / (np.argmax(f[20:]) + 20)
    ok(f"Expanded Metal: {size / 2} mm from row to row the {name} way", abs(got - size / 2) < 0.02 * size, got)
far = picture(m, "Expanded Metal", "Alpha", height=40000.0)
ok("Expanded Metal: from far away an even half-tone of the same share", far.std() < 0.01 and abs(1 - far.mean() - free) < 0.06, far.std(), 1 - far.mean(), free)

m = sl.material_of("leather_perforated")
g = m.node_tree.nodes["Perforation"].inputs
d, s = g["Hole Diameter"].default_value, g["Spacing"].default_value
near = picture(m, "Perforation", "Hole")
want = np.pi / 4 * d * d / (3 ** 0.5 / 2 * s * s)
ok("Perforation: share of the holes", abs(near.mean() - want) < 0.12 * want, near.mean(), want)
f = np.abs(np.fft.fft(near.mean(axis=1) - near.mean(), n=8 * SIZE))[:4 * SIZE]
got = 8 * SEEN / (np.argmax(f[20:]) + 20)
ok(f"Perforation: rows {s / 2} mm apart", abs(got - s / 2) < 0.02 * s, got)
far = picture(m, "Perforation", "Hole", height=40000.0)
ok("Perforation: from far away no pattern left, the same share", far.std() < 0.005 and abs(far.mean() - near.mean()) < 0.02, far.std(), far.mean(), near.mean())

# ---- the others: nothing but an even colour from far away
for idn, node in (("carbon_forged", "Forged Carbon"), ("carpet", "Carpet")):
    m = sl.material_of(idn)
    n, f = picture(m, node, "Color"), picture(m, node, "Color", height=40000.0)
    ok(f"{node}: seen near by, even from far away, as bright", n.std() > 10 * f.std() and 0.4 < f.mean() / n.mean() < 2.5, n.std(), f.std(), n.mean(), f.mean())
