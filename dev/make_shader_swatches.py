# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the pictures of the Shader Library (one form and one studio for all) in a background Blender:

    python dev/make_shader_swatches.py                     every shader -> blender_addon/surfcore_surfacing/icons/shader_<id>.png (128 x 128)
    python dev/make_shader_swatches.py chrome carbon_gloss  only these
    python dev/make_shader_swatches.py --sheet file.png     the pictures there are, on one sheet with their names (no rendering)
    options: --out FOLDER   --size N   --engine EEVEE   --samples N   --mm (the scene in millimetres)
             --form panel | disc     a curved panel 480 x 260 mm, or a wheel's face 460 mm across, in place of the small form: the patterns
                                     as large as on a real part (give --out too, the add-on's pictures are of the small form)
             --far N                 the camera N times as far away (does a pattern go over into plain roughness?)

The form is made here from a formula, the studio from plain light strips: no image, no texture of anybody. The PNGs are written by PIL
from the bare pixels, so they hold no metadata."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "blender_addon" / "surfcore_surfacing"
ICONS = ADDON / "icons"


FLAT = {"display_screen"}               # drawn on a small screen, not on the form


# --------------------------------------------------------------------------- inside Blender

def form(bpy, k, dense=220):
    """A small car-like form 70 mm long: a full crown, a shoulder line that fades out, a hollow below it."""
    import numpy as np
    n, m = dense, dense
    u = np.linspace(0, 2 * np.pi, n, endpoint=False)
    v = np.linspace(-1, 1, m)
    U, V = np.meshgrid(u, v, indexing="ij")
    # sections along X: superellipses, higher at the back, drawn in at both ends
    end = np.clip(1 - np.abs(V) ** 2.6, 0, 1) ** 0.5
    w, h = 21.0 * end * (1 - 0.10 * V), 17.0 * end * (1 + 0.16 * V - 0.14 * V * V)
    c, s = np.cos(U), np.sin(U)
    e = 0.86
    y, z = w * np.sign(c) * np.abs(c) ** e, h * np.sign(s) * np.abs(s) ** e
    side = np.exp(-((s - 0.42 - 0.10 * V) / 0.10) ** 2) * np.exp(-((V - 0.1) / 0.75) ** 4) * np.sign(c)
    low = np.exp(-((s - 0.10) / 0.22) ** 2) * np.exp(-((V - 0.05) / 0.62) ** 4) * np.sign(c)
    y += 1.5 * side - 2.2 * low
    x = 36.0 * V
    co = np.stack([x, y, z], -1).reshape(-1, 3) * k
    i, j = np.meshgrid(np.arange(n), np.arange(m - 1), indexing="ij")
    a, b = (i * m + j).ravel(), (((i + 1) % n) * m + j).ravel()
    faces = np.stack([a, b, b + 1, a + 1], -1)
    me = bpy.data.meshes.new("Form")
    me.from_pydata(co.tolist(), [], faces.tolist())
    me.shade_smooth()
    me.update()
    ob = bpy.data.objects.new("Form", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def slab(bpy, k):
    """A display, 58 x 35 mm, a little hollow, leaning back towards the camera: on the round form nobody would know a screen."""
    from mathutils import Matrix
    n = 40
    v = [((29 * (2 * i / n - 1)) * k, 3.0 * (1 - (2 * i / n - 1) ** 2) * k, (17.5 * s) * k) for i in range(n + 1) for s in (-1, 1)]
    me = bpy.data.meshes.new("Screen")
    me.from_pydata(v, [], [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(n)])
    me.shade_smooth()
    ob = bpy.data.objects.new("Screen", me)
    ob.matrix_world = Matrix.Translation((0, 0, 0)) @ Matrix.Rotation(-0.95, 4, 'Z') @ Matrix.Rotation(-0.30, 4, 'X')
    bpy.context.scene.collection.objects.link(ob)
    return ob


def large(bpy, k, kind):
    """A curved panel standing upright, or a dished disc with a rim and a hub: real sizes in mm."""
    import numpy as np
    n, m = 160, 90
    if kind == "panel":
        a, b = np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, m), indexing="ij")
        co = np.stack([240 * a, -55 * (1 - a * a) - 22 * (1 - b * b), 130 * b + 10], -1)
        ring = False
    else:
        t, r = np.meshgrid(np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(60, 230, m), indexing="ij")
        dish = 14 * ((r - 60) / 170) ** 2 - 10 * np.exp(-((r - 222) / 6) ** 2)
        co = np.stack([r * np.cos(t), -dish, r * np.sin(t)], -1)
        ring = True
    i, j = np.meshgrid(np.arange(n if ring else n - 1), np.arange(m - 1), indexing="ij")
    p, q = (i * m + j).ravel(), (((i + 1) % n) * m + j).ravel()
    me = bpy.data.meshes.new("Form")
    me.from_pydata((co.reshape(-1, 3) * k).tolist(), [], np.stack([p, q, q + 1, p + 1], -1).tolist())
    me.shade_smooth()
    me.update()
    ob = bpy.data.objects.new("Form", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def studio(bpy, k, scene):
    """Long light strips over a dark room, a floor that fades out, the camera."""
    from mathutils import Vector
    world = scene.world = bpy.data.worlds.new("Studio")
    if world.node_tree is None:
        world.use_nodes = True
    t = world.node_tree
    t.nodes.clear()
    out, bg = t.nodes.new("ShaderNodeOutputWorld"), t.nodes.new("ShaderNodeBackground")
    tc, sep, ramp = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeSeparateXYZ"), t.nodes.new("ShaderNodeValToRGB")
    t.links.new(tc.outputs["Generated"], sep.inputs[0])
    mr = t.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -1.0
    t.links.new(sep.outputs["Z"], mr.inputs["Value"])
    t.links.new(mr.outputs[0], ramp.inputs[0])
    el = ramp.color_ramp.elements                           # (a bright horizon over a dark floor: what makes chrome look like chrome)
    el[0].position, el[0].color = 0.0, (0.02, 0.02, 0.022, 1)
    el[1].position, el[1].color = 1.0, (0.025, 0.027, 0.032, 1)
    for p, c in ((0.44, 0.02), (0.495, 0.05), (0.51, 1.1), (0.57, 0.55), (0.72, 0.12)):
        x = el.new(p)
        x.color = (c, c, c * 1.04, 1)
    t.links.new(ramp.outputs[0], bg.inputs[0])
    t.links.new(bg.outputs[0], out.inputs[0])

    def strip(name, at, to, size, power):
        """A panel that glows: it is seen in the reflections as a light band."""
        me = bpy.data.meshes.new(name)
        x, y = size[0] / 2 * k, size[1] / 2 * k
        me.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [(0, 1, 2, 3)])
        ob = bpy.data.objects.new(name, me)
        ob.location = Vector(at) * k
        ob.rotation_euler = (Vector(to) - Vector(at)).to_track_quat('-Z', 'Y').to_euler()
        m = bpy.data.materials.new(name)
        if m.node_tree is None:
            m.use_nodes = True
        m.node_tree.nodes.clear()
        e, o = m.node_tree.nodes.new("ShaderNodeEmission"), m.node_tree.nodes.new("ShaderNodeOutputMaterial")
        e.inputs[1].default_value = power
        m.node_tree.links.new(e.outputs[0], o.inputs[0])
        me.materials.append(m)
        ob.visible_camera = False
        scene.collection.objects.link(ob)
        light = bpy.data.lights.new(name, 'AREA')           # (EEVEE takes the light itself from a lamp)
        light.shape, light.size, light.size_y = 'RECTANGLE', size[0] * k, size[1] * k
        light.energy = power * size[0] * size[1] * k * k * 3.1416 * (1.0 if scene.render.engine != 'CYCLES' else 0.0)
        lo = bpy.data.objects.new(name + " light", light)
        lo.location, lo.rotation_euler = ob.location, ob.rotation_euler
        lo.visible_glossy = False
        if scene.render.engine != 'CYCLES':
            scene.collection.objects.link(lo)
        return ob
    strip("Main", (10, -30, 120), (0, 0, 0), (190, 34), 7.0)
    strip("Side", (-60, -130, 46), (0, 0, 5), (150, 16), 5.0)
    strip("Back", (60, 120, 60), (0, 0, 0), (160, 26), 4.0)
    me = bpy.data.meshes.new("Floor")
    q = 900 * k
    me.from_pydata([(-q, -q, -17.2 * k), (q, -q, -17.2 * k), (q, q, -17.2 * k), (-q, q, -17.2 * k)], [], [(0, 1, 2, 3)])
    fl = bpy.data.objects.new("Floor", me)
    m = bpy.data.materials.new("Floor")
    if m.node_tree is None:
        m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.045, 0.045, 0.048, 1), 0.55
    me.materials.append(m)
    scene.collection.objects.link(fl)
    cam = bpy.data.cameras.new("Camera")
    cam.lens, cam.clip_start, cam.clip_end = 104, 1 * k, 5000 * k
    co = bpy.data.objects.new("Camera", cam)
    co.location = Vector((-125, -150, 82)) * k
    co.rotation_euler = (Vector((0.5, 0, -1.5)) - Vector((-125, -150, 82))).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(co)
    scene.camera = co


def inside():
    import importlib.util
    import json

    import bpy
    import numpy as np
    from mathutils import Vector
    job = json.loads(os.environ["SWATCHES"])
    spec = importlib.util.spec_from_file_location("shadernodes", ADDON / "shadernodes.py")
    sn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sn)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    scene = bpy.context.scene
    scale = 0.001 if job["mm"] else 1.0
    scene.unit_settings.scale_length = scale
    k = 0.001 / scale
    scene.render.engine = 'BLENDER_EEVEE' if job["engine"] == "EEVEE" else 'CYCLES'
    if scene.render.engine == 'CYCLES':
        scene.cycles.samples, scene.cycles.use_denoising, scene.cycles.device = job["samples"], False, 'CPU'
        scene.render.threads_mode, scene.render.threads = 'FIXED', max((os.cpu_count() or 4) // 2, 1)
    else:
        scene.eevee.taa_render_samples = job["samples"]
    if job["form"]:
        # the same studio, seven times as large, looked at from the front
        studio(bpy, 7 * k, scene)
        ob = large(bpy, k, job["form"])
        cam = scene.camera
        cam.location = Vector((-300, -1000, 60)) * k * job["far"]
        cam.rotation_euler = (Vector((0, 0, 10 * k)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        cam.data.lens = (68 if job["form"] == "panel" else 66) * job["far"] ** 0.5
        bpy.data.objects["Floor"].location.z = -120 * k
    else:
        studio(bpy, k, scene)
        ob = form(bpy, k)
        scene.camera.location *= job["far"]
    flat = None if job["form"] else slab(bpy, k)
    # something behind the glass: a light and a dark bar
    bars = []
    for n, y, c in (("Bar", 0.0, 0.7), ("Bar 2", 0.0, 0.03)):
        me = bpy.data.meshes.new(n)
        x0 = -10 if n == "Bar" else 6
        pts = [((x0 + a * 9) * k, y + s * 6 * k, (-15 + t * 22) * k) for a in (0, 1) for s in (-1, 1) for t in (0, 1)]
        me.from_pydata(pts, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (1, 5, 7, 3), (0, 2, 6, 4)])
        m = bpy.data.materials.new(n)
        if m.node_tree is None:
            m.use_nodes = True
        next(q for q in m.node_tree.nodes if q.type == 'BSDF_PRINCIPLED').inputs["Base Color"].default_value = (c, c, c, 1)
        me.materials.append(m)
        b = bpy.data.objects.new(n, me)
        scene.collection.objects.link(b)
        bars.append(b)
    r = scene.render
    r.resolution_x = r.resolution_y = job["size"]
    r.film_transparent = False
    r.image_settings.file_format = 'OPEN_EXR'
    scene.view_settings.view_transform = 'Standard'
    raw = os.path.join(job["tmp"], "raw.exr")
    r.filepath = raw
    out = {}
    for idn in job["ids"]:
        mat = sn.make(bpy.data, idn, 1000.0 * scale)
        for o in (ob, flat):
            if o is not None:
                o.data.materials.clear()
                o.data.materials.append(mat)
                o.hide_render = flat is not None and (o is flat) != (idn in FLAT)
        clear = sn.BY_ID[idn][3] is sn.glass and not job["form"]
        for b in bars:
            b.hide_render = not clear
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(raw)
        px = np.empty(job["size"] ** 2 * 4, dtype=np.float32)
        im.pixels.foreach_get(px)
        bpy.data.images.remove(im)
        np.save(os.path.join(job["tmp"], idn + ".npy"), px.reshape(job["size"], job["size"], 4)[::-1, :, :3])
        print("rendered", idn, flush=True)
        out[idn] = True
    print("SWATCHES DONE", len(out), flush=True)


# --------------------------------------------------------------------------- outside

def tone(px):
    """Linear light to a picture: the lights roll off softly instead of being cut."""
    import numpy as np
    x = np.clip(px, 0, None) * 1.05
    knee = 0.72
    x = np.where(x > knee, knee + (1 - knee) * (1 - np.exp(-(x - knee) / (1 - knee) / 2.2)), x)
    y = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(np.maximum(x, 1e-9), 1 / 2.4) - 0.055)
    return (np.clip(y, 0, 1) * 255 + 0.5).astype("uint8")


def catalogue():
    sys.path.insert(0, str(ADDON))
    import shadernodes
    return shadernodes


def sheet(path, folder=ICONS, size=128, columns=9, prefix="shader_"):
    from PIL import Image, ImageDraw, ImageFont
    sn = catalogue()
    try:
        font, bold = ImageFont.truetype("arial.ttf", 12), ImageFont.truetype("arialbd.ttf", 15)
    except OSError:
        font = bold = ImageFont.load_default()
    rows = []
    for cid, cname in sn.CATEGORIES:
        mine = [s for s in sn.SHADERS if s[2] == cid and (Path(folder) / f"{prefix}{s[0]}.png").exists()]
        if mine:
            rows.append((cname, mine))
    h = sum(28 + ((len(m) + columns - 1) // columns) * (size + 22) for _c, m in rows) + 10
    im = Image.new("RGB", (columns * (size + 8) + 12, h), (38, 38, 40))
    d, y = ImageDraw.Draw(im), 6
    for cname, mine in rows:
        d.text((10, y + 4), cname, font=bold, fill=(235, 235, 235))
        y += 28
        for i, s in enumerate(mine):
            x, yy = 8 + (i % columns) * (size + 8), y + (i // columns) * (size + 22)
            im.paste(Image.open(Path(folder) / f"{prefix}{s[0]}.png").convert("RGB").resize((size, size)), (x, yy))
            d.text((x + 2, yy + size + 3), s[1], font=font, fill=(200, 200, 200))
        y += ((len(mine) + columns - 1) // columns) * (size + 22)
    im.save(path)
    print("sheet ->", path)


def main(args):
    import json

    import numpy as np
    from PIL import Image

    def option(name, value):
        if name in args:
            i = args.index(name)
            value = args[i + 1]
            del args[i:i + 2]
        return value
    out, size, engine = Path(option("--out", str(ICONS))), int(option("--size", 128)), option("--engine", "CYCLES")
    samples, picture = int(option("--samples", 160)), option("--sheet", None)
    shape, far = option("--form", ""), float(option("--far", 1))
    mm = "--mm" in args
    ids = [a for a in args if not a.startswith("--")]
    if picture:
        return sheet(picture, out)
    sn = catalogue()
    ids = ids or [s[0] for s in sn.SHADERS]
    out.mkdir(parents=True, exist_ok=True)
    exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation" / ("Blender " + os.environ.get("SC_BLENDER", "5.3")) / "blender.exe"
    with tempfile.TemporaryDirectory(prefix="surfcore_swatches_", ignore_cleanup_errors=True) as tmp:
        env = dict(os.environ, SWATCHES=json.dumps({"ids": ids, "size": size, "engine": engine, "samples": samples, "tmp": tmp, "mm": mm, "form": shape, "far": far}),
                   BLENDER_USER_CONFIG=os.path.join(tmp, "cfg"), PYTHONUNBUFFERED="1")
        p = subprocess.run([str(exe), "-b", "--factory-startup", "--python", str(Path(__file__).resolve())], env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if "SWATCHES DONE" not in p.stdout:
            print(p.stdout[-3000:], p.stderr[-3000:])
            return 1
        total = 0
        for idn in ids:
            f = out / f"shader_{idn}.png"
            Image.fromarray(tone(np.load(os.path.join(tmp, idn + ".npy")))).convert("P", palette=Image.Palette.ADAPTIVE, colors=256).save(f, optimize=True)
            total += f.stat().st_size
    print(f"{len(ids)} pictures, {total / 1024:.0f} KB -> {out}")
    return 0


if __name__ == "__main__":
    if "SWATCHES" in os.environ:
        inside()
    else:
        sys.exit(main(sys.argv[1:]))
