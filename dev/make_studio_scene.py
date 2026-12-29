# SPDX-License-Identifier: GPL-3.0-or-later
"""A plain, modern studio as the scene Blender starts with (user request 2026-12-29):

    blender --factory-startup -b --python dev/make_studio_scene.py -- OUT.blend

A light grey room without walls or horizon (the world), three strip lights that are seen only in reflections (the world too), one soft
light from above and a floor that fades into the background. Floor and light are one instanced collection behind the empty "Studio":
nothing of it can be picked, Surfcore's tools look through the floor (key sc_picture), and its eye in the Outliner switches it off.
Home counts it as a point at the origin: the floor's mesh is a tiny disc that its material spreads out, the light is a soft sun. Lengths in metres. Layout shows the studio, the other workspaces stay as Blender has them."""
import math
import sys

import bpy
from mathutils import Matrix, Vector

BACK = 0.74                     # the background at the horizon (scene linear)
TOP = 0.46                      # and straight above
ROOM = 0.16                     # what surfaces reflect beside the strips
FLOOR = 0.36                    # the floor's own colour
SUN = 3.2                       # the light from above (W/m2)
TINY = 5e-3                     # the floor's mesh is this much smaller than the floor
NEAR, FAR = 5.0, 22.0           # the floor fades into the background between these distances (m)


class Nodes:
    """Node trees written as formulas."""

    def __init__(self, tree):
        self.t = tree
        tree.nodes.clear()

    def add(self, kind, inputs=None, **attrs):
        n = self.t.nodes.new(kind)
        for a, v in attrs.items():
            setattr(n, a, v)
        for key, v in (inputs or {}).items():
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[key])
            else:
                n.inputs[key].default_value = v
        return n

    def math(self, op, a, b=0.0, c=None):
        n = self.add("ShaderNodeMath", {0: a, 1: b} if c is None else {0: a, 1: b, 2: c}, operation=op)
        return n.outputs[0]

    def smooth(self, x, lo, hi, a=0.0, b=1.0):
        return self.add("ShaderNodeMapRange", {"Value": x, "From Min": lo, "From Max": hi, "To Min": a, "To Max": b},
                        interpolation_type='SMOOTHSTEP').outputs["Result"]

    def grey(self, x):
        return self.add("ShaderNodeCombineColor", {0: x, 1: x, 2: x}).outputs[0]


def world():
    w = bpy.data.worlds.new("Studio")
    w.use_nodes = True
    n = Nodes(w.node_tree)
    xyz = n.add("ShaderNodeSeparateXYZ", {0: n.add("ShaderNodeTexCoord").outputs["Generated"]}).outputs
    x, y, z = xyz["X"], xyz["Y"], xyz["Z"]
    seen = n.smooth(z, 0.0, 1.0, BACK, TOP)

    def strip(depth, across, along, middle, half, length, edge, power):
        """A light panel at distance 1 along `depth`: `middle` +- `half` across, +- `length` along, soft at its edge."""
        d = n.math('MAXIMUM', depth, 1e-4)
        a = n.math('ABSOLUTE', n.math('SUBTRACT', n.math('DIVIDE', across, d), middle))
        b = n.math('ABSOLUTE', n.math('DIVIDE', along, d))
        inside = n.math('MULTIPLY', n.smooth(a, half - edge, half + edge, 1.0, 0.0), n.smooth(b, length - 4 * edge, length + 4 * edge, 1.0, 0.0))
        return n.math('MULTIPLY', inside, n.math('MULTIPLY', n.math('GREATER_THAN', depth, 0.0), power))

    light = strip(z, y, x, 0.0, 0.42, 2.2, 0.04, 7.0)                                          # above, along the car
    light = n.math('ADD', light, strip(y, z, x, 0.62, 0.13, 2.4, 0.03, 5.0))                    # one on each side
    light = n.math('ADD', light, strip(n.math('MULTIPLY', y, -1.0), z, x, 0.62, 0.13, 2.4, 0.03, 5.0))
    room = n.smooth(z, -0.05, 0.25, 0.75 * BACK, ROOM)                                          # the floor from below, the room above
    lit = n.math('ADD', room, light)
    camera = n.add("ShaderNodeLightPath").outputs["Is Camera Ray"]
    mix = n.add("ShaderNodeMix", {"Factor": camera, "A": lit, "B": seen}, data_type='FLOAT')
    bg = n.add("ShaderNodeBackground", {"Color": n.grey(mix.outputs[0]), "Strength": 1.0})
    n.add("ShaderNodeOutputWorld", {"Surface": bg.outputs[0]})
    w.probe_resolution = '2048'
    for a in ("sun_threshold",):
        setattr(w, a, 0.0)                                                                      # no sun made from the strips
    return w


def floor_material():
    m = bpy.data.materials.new("Studio Floor")
    m.use_nodes = True
    m.diffuse_color = (BACK, BACK, BACK, 0.0)                                                   # Solid view: not there
    m.surface_render_method = 'DITHERED'                                                         # a blended floor gets no contact shadow
    n = Nodes(m.node_tree)
    away = n.add("ShaderNodeVectorMath", {0: n.add("ShaderNodeTexCoord").outputs["Object"]}, operation='LENGTH').outputs["Value"]
    body = n.add("ShaderNodeBsdfPrincipled", {"Base Color": (FLOOR, FLOOR, FLOOR, 1.0), "Roughness": 0.9, "Specular IOR Level": 0.0}).outputs[0]
    clear = n.add("ShaderNodeBsdfTransparent").outputs[0]
    fade = n.math('MAXIMUM', n.smooth(away, NEAR, FAR), n.add("ShaderNodeNewGeometry").outputs["Backfacing"])
    mix = n.add("ShaderNodeMixShader", {0: fade, 1: body, 2: clear}).outputs[0]
    m.displacement_method, m.max_vertex_displacement = 'DISPLACEMENT', FAR
    spread = n.add("ShaderNodeVectorMath", {0: n.add("ShaderNodeTexCoord").outputs["Object"], "Scale": 1.0 / TINY - 1.0}, operation='SCALE').outputs[0]
    out = n.add("ShaderNodeVectorDisplacement", {"Vector": spread, "Midlevel": 0.0, "Scale": 1.0}, space='OBJECT').outputs[0]
    n.add("ShaderNodeOutputMaterial", {"Surface": mix, "Displacement": out})
    return m


def parts():
    c = bpy.data.collections.new("Studio Parts")
    ring = 96
    verts = [(0.0, 0.0, 0.0)] + [(TINY * FAR * math.cos(2 * math.pi * i / ring), TINY * FAR * math.sin(2 * math.pi * i / ring), 0.0) for i in range(ring)]
    me = bpy.data.meshes.new("Studio Floor")
    me.from_pydata(verts, [], [(0, i + 1, (i + 1) % ring + 1) for i in range(ring)])
    me.materials.append(floor_material())
    ob = bpy.data.objects.new("Studio Floor", me)
    ob["sc_picture"] = "{}"                                                                      # Surfcore: no geometry to put points on
    ob.color = (BACK, BACK, BACK, 0.0)
    c.objects.link(ob)
    la = bpy.data.lights.new("Studio Light", 'SUN')
    la.energy, la.angle, la.specular_factor = SUN, math.radians(38.0), 0.0                        # its reflection is the world's strip
    la.use_shadow_jitter, la.shadow_maximum_resolution = True, 0.0005                            # soft and closed also under small parts
    lo = bpy.data.objects.new("Studio Light", la)
    lo.scale = (1e-4, 1e-4, 1e-4)                                                                # its symbol in the view, not its light
    lo.visible_glossy = lo.visible_camera = False
    c.objects.link(lo)
    e = bpy.data.objects.new("Studio", None)
    e.instance_type, e.instance_collection, e.empty_display_size, e.hide_select = 'COLLECTION', c, 0.0, True
    return e


def look(eye, at):
    d = Vector(at) - Vector(eye)
    return d.to_track_quat('-Z', 'Y'), d.length


def build(out):
    sc = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for blocks in (bpy.data.meshes, bpy.data.lights, bpy.data.cameras, bpy.data.materials, bpy.data.worlds):
        for b in list(blocks):
            blocks.remove(b)
    sc.world = world()
    holder = bpy.data.collections.new("Studio")
    sc.collection.children.link(holder)
    holder.objects.link(parts())
    eye, at = (-6.6, -7.4, 2.5), (0.0, 0.0, 0.55)
    q, dist = look(eye, at)
    cam = bpy.data.cameras.new("Studio Camera")
    cam.lens, cam.clip_end = 60.0, 1000.0
    co = bpy.data.objects.new("Studio Camera", cam)
    co.matrix_world = Matrix.Translation(eye) @ q.to_matrix().to_4x4()
    holder.objects.link(co)
    sc.camera = co
    co.hide_set(True)                                                                            # still the render's camera; Home leaves it out
    sc.render.engine = 'BLENDER_EEVEE'
    sc.eevee.taa_samples, sc.eevee.taa_render_samples = 32, 64
    sc.eevee.use_raytracing = True                                                               # soft darkening where a part meets the floor
    sc.eevee.fast_gi_thickness_near = 1.0
    sc.eevee.shadow_ray_count, sc.eevee.shadow_step_count = 2, 12
    sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
    sc.view_settings.view_transform, sc.view_settings.look = 'AgX', 'AgX - Medium High Contrast'
    sc.unit_settings.system, sc.unit_settings.scale_length, sc.unit_settings.length_unit = 'METRIC', 1.0, 'MILLIMETERS'
    lay = bpy.context.view_layer
    lay.active_layer_collection = lay.layer_collection                                           # new objects do not go into "Studio"
    for a in (a for s in bpy.data.workspaces["Layout"].screens for a in s.areas if a.type == 'VIEW_3D'):
        v = a.spaces.active
        v.shading.type = 'MATERIAL'                                                              # (Blender opens every file's Rendered as Solid)
        v.shading.use_scene_lights = v.shading.use_scene_world = True
        v.overlay.show_floor = v.overlay.show_axis_x = v.overlay.show_axis_y = v.overlay.show_cursor = False
        r = v.region_3d
        r.view_perspective, r.view_rotation, r.view_location, r.view_distance = 'PERSP', q, at, dist
    bpy.ops.wm.save_as_mainfile(filepath=out, check_existing=False, compress=True)


if __name__ == "__main__":
    build(sys.argv[sys.argv.index("--") + 1])
    print("STUDIO written")
