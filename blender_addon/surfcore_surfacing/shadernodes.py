# SPDX-License-Identifier: GPL-3.0-or-later
"""The Shader Library's materials (shaderlib.py) made from Blender's own shader nodes: the node groups they share and the recipes.

Every material is an ordinary Blender material: a Principled BSDF fed by a few node groups with named inputs; no script nodes, no drivers,
no images, nothing that needs the add-on. The groups:

    Surfcore Position      the place on the object in mm, and how many mm one pixel covers there. The one value "mm per Blender unit"
                           inside it is all that differs between a scene in metres and one in millimetres
    Surfcore Fade          1 where a pattern is large enough to be seen, 0 where it is finer than the pixels: from far away a pattern
                           goes over into plain roughness instead of flickering
    Surfcore Projection    two directions along the surface, and the place along them in mm (the display meshes have no UV maps):
                           from the side the surface faces most
    Surfcore Color Travel  a paint's colour from facing to grazing;  Surfcore Color Flip: the same over a third colour
    Surfcore Flakes        metal flakes under the clear coat: they tilt the base layer's normal, never the coat's
    Surfcore Grain, Leather, Weave, Fabric, Suede, Wood, Brushed, Rings, Thin Glass
    Surfcore Honeycomb, Expanded Metal     a grille with real openings (alpha) and the walls of the openings, seen at the right angle
    Surfcore Candy, Diamond Cut, Forged Carbon, Perforation, Carpet, Screen, Film, Zebra Stripes

The patterns lie in object coordinates: they move with the object and do not change when a surface is built again.
Everything takes `data` (bpy.data, or the data of bpy.data.temp_data() when the asset library is written)."""
import math

GROUP_KEY = "sc_shader_group"           # on a node group: its version
VERSION = 1
UNIT_NODE = "mm per Blender unit"
PIXEL_ANGLE = 0.0008                    # what one pixel covers at distance 1 (Blender's 3D view with its 50 mm lens, about 1800 pixels wide)


def linear(h):
    """A colour written as "RRGGBB" (as on the screen) in Blender's linear light."""
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)


# --------------------------------------------------------------------------- writing node trees

class Net:
    """Short words for a node tree: every value may be a number, a vector or another node's output."""

    def __init__(self, tree):
        self.t = tree

    def node(self, kind, name=None, inputs=None, **attrs):
        n = self.t.nodes.new(kind)
        if name:
            n.name = n.label = name
        for k, v in attrs.items():
            setattr(n, k, v)
        for k, v in (inputs or {}).items():
            self.put(n.inputs[k], v)
        return n

    def put(self, sock, v):
        if hasattr(v, "is_output"):
            self.t.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, *vals, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for s, v in zip(n.inputs, vals):
            self.put(s, v)
        return n.outputs[0]

    def vec(self, op, *vals, **named):
        n = self.node("ShaderNodeVectorMath", operation=op)
        for s, v in zip(n.inputs, vals):
            self.put(s, v)
        for k, v in named.items():
            self.put(n.inputs[k], v)
        return n.outputs["Value" if op in {'DOT_PRODUCT', 'LENGTH', 'DISTANCE'} else "Vector"]

    def scale(self, v, s):
        return self.vec('SCALE', v, Scale=s)

    def mix(self, f, a, b):
        n = self.node("ShaderNodeMix", data_type='FLOAT')
        for s, v in zip([s for s in n.inputs if s.enabled], (f, a, b)):
            self.put(s, v)
        return next(o for o in n.outputs if o.enabled)

    def mix_color(self, f, a, b, blend='MIX'):
        n = self.node("ShaderNodeMix", data_type='RGBA', blend_type=blend)
        for s, v in zip([s for s in n.inputs if s.enabled], (f, a, b)):
            self.put(s, v)
        return next(o for o in n.outputs if o.enabled)

    def smooth(self, v, lo, hi):
        n = self.node("ShaderNodeMapRange", interpolation_type='SMOOTHSTEP')
        for k, x in (("Value", v), ("From Min", lo), ("From Max", hi), ("To Min", 0.0), ("To Max", 1.0)):
            self.put(n.inputs[k], x)
        return n.outputs[0]

    def turn(self, v, src='OBJECT', dst='WORLD', kind='VECTOR'):
        return self.node("ShaderNodeVectorTransform", inputs={"Vector": v}, vector_type=kind, convert_from=src, convert_to=dst).outputs[0]

    def xyz(self, v):
        return self.node("ShaderNodeSeparateXYZ", inputs={0: v}).outputs

    def join(self, x=0.0, y=0.0, z=0.0):
        return self.node("ShaderNodeCombineXYZ", inputs={0: x, 1: y, 2: z}).outputs[0]

    def group(self, tree, name=None, inputs=None):
        n = self.node("ShaderNodeGroup", node_tree=tree)
        n.name = n.label = name or tree.name.replace("Surfcore ", "").split(".")[0]
        n.width = 200
        for k, v in (inputs or {}).items():
            self.put(n.inputs[k], v)
        return n


def tidy(tree):
    """Lay the nodes out in columns, each to the left of what it feeds."""
    feeds = {n: set() for n in tree.nodes}
    for ln in tree.links:
        feeds[ln.from_node].add(ln.to_node)
    depth = {}

    def of(n):
        if n not in depth:
            depth[n] = 0
            depth[n] = 1 + max((of(m) for m in feeds[n]), default=-1)
        return depth[n]
    cols = {}
    for n in tree.nodes:
        if n.type != 'FRAME':
            cols.setdefault(of(n), []).append(n)
    x, at = 0.0, {}
    for d in sorted(cols):
        def place(n):
            ys = [at[m] for m in feeds[n] if m in at]
            return -sum(ys) / len(ys) if ys else 0.0
        col = sorted(cols[d], key=place)
        tall = [80 + 22 * (sum(s.enabled and not s.hide for s in n.inputs) + sum(o.enabled for o in n.outputs))
                + (160 if n.type == 'BSDF_PRINCIPLED' else 60 if n.type in {'TEX_NOISE', 'TEX_VORONOI', 'VECT_TRANSFORM'} else 0) for n in col]
        y = sum(tall) / 2
        w = max(n.width for n in col)
        x -= w + 60
        for n, h in zip(col, tall):
            n.location = (x, y)
            at[n] = y
            y -= h


# --------------------------------------------------------------------------- the node groups

def _socket(tree, name, kind, value=None, lo=None, hi=None, out=False, tip=""):
    s = tree.interface.new_socket(name=name, in_out='OUTPUT' if out else 'INPUT',
                                  socket_type={"f": "NodeSocketFloat", "c": "NodeSocketColor", "v": "NodeSocketVector", "01": "NodeSocketFloat"}[kind])
    if kind == "01":
        s.subtype = 'FACTOR'
        lo, hi = 0.0 if lo is None else lo, 1.0 if hi is None else hi
    if value is not None:
        s.default_value = value
    if lo is not None:
        s.min_value = lo
    if hi is not None:
        s.max_value = hi
    s.description = tip
    return s


GROUPS = {}


def _group(name, inputs, outputs):
    def add(fn):
        GROUPS[name] = (fn, inputs, outputs)
        return fn
    return add


def group(data, name, mm):
    """The shared node group `name`, made when the file does not have it yet."""
    for g in data.node_groups:
        if g.get(GROUP_KEY) == f"{name} {VERSION}" and g.library is None:
            return g
    fn, inputs, outputs = GROUPS[name]
    tree = data.node_groups.new("Surfcore " + name, 'ShaderNodeTree')
    tree[GROUP_KEY] = f"{name} {VERSION}"
    for s in inputs:
        _socket(tree, *s)
    for s in outputs:
        _socket(tree, *s, out=True)
    net = Net(tree)
    i, o = net.node("NodeGroupInput"), net.node("NodeGroupOutput")
    fn(net, i.outputs, lambda k, v: net.put(o.inputs[k], v), lambda g, **kw: net.group(group(data, g, mm), None, {k.replace("_", " "): v for k, v in kw.items()}).outputs)
    if name == "Position":
        tree.nodes[UNIT_NODE].outputs[0].default_value = mm
    tidy(tree)
    return tree


SIZE = "Its size on the real part, in mm"


@_group("Position", [], [("Position", "v"), ("Normal", "v"), ("Pixel", "f"), ("Units per mm", "f")])
def _position(n, i, out, use):
    unit = n.node("ShaderNodeValue", UNIT_NODE)
    unit.outputs[0].default_value = 1000.0
    u = unit.outputs[0]
    out("Position", n.scale(n.node("ShaderNodeTexCoord").outputs["Object"], u))
    out("Normal", n.turn(n.node("ShaderNodeNewGeometry").outputs["Normal"], 'WORLD', 'OBJECT', 'NORMAL'))
    out("Pixel", n.math('MULTIPLY', n.math('MULTIPLY', n.node("ShaderNodeCameraData").outputs["View Distance"], u), PIXEL_ANGLE))
    out("Units per mm", n.math('DIVIDE', 1.0, u))


@_group("Fade", [("Size", "f", 1.0, 0.0, None, False, SIZE)], [("Fade", "f")])
def _fade(n, i, out, use):
    p = use("Position")
    seen = n.math('MULTIPLY', i["Size"], n.math('MAXIMUM', _facing(n), 0.1))           # (seen at a flat angle a pattern is as much narrower)
    out("Fade", n.smooth(n.math('DIVIDE', seen, n.math('MAXIMUM', p["Pixel"], 1e-6)), 0.7, 2.4))


@_group("Projection", [], [("U", "f"), ("V", "f"), ("U Direction", "v"), ("V Direction", "v")])
def _projection(n, i, out, use):
    p = use("Position")
    x, y, z = n.xyz(p["Position"])
    nx, ny, nz = n.xyz(n.vec('ABSOLUTE', p["Normal"]))
    # seen along the axis the surface faces most: X -> (y, z), Y -> (x, z), Z -> (x, y)
    is_x = n.math('MULTIPLY', n.math('GREATER_THAN', nx, ny), n.math('GREATER_THAN', nx, nz))
    is_z = n.math('MULTIPLY', n.math('SUBTRACT', 1.0, is_x), n.math('GREATER_THAN', nz, ny))
    not_x, not_z = n.math('SUBTRACT', 1.0, is_x), n.math('SUBTRACT', 1.0, is_z)
    out("U", n.mix(is_x, x, y))
    out("V", n.mix(is_z, z, y))
    out("U Direction", n.turn(n.join(not_x, is_x, 0.0)))
    out("V Direction", n.turn(n.join(0.0, is_z, not_z)))


def _facing(n):
    g = n.node("ShaderNodeNewGeometry").outputs
    return n.math('ABSOLUTE', n.vec('DOT_PRODUCT', g["Normal"], g["Incoming"]))


@_group("Color Travel", [("Color", "c", (0.5, 0.5, 0.5, 1), None, None, False, "The paint seen square on"),
                         ("Flop Color", "c", (0.05, 0.05, 0.05, 1), None, None, False, "The paint seen at a grazing angle"),
                         ("Travel", "f", 1.5, 0.1, 8.0, False, "How soon the colour turns: low = late, high = early")], [("Color", "c")])
def _travel(n, i, out, use):
    out("Color", n.mix_color(n.math('POWER', _facing(n), i["Travel"]), i["Flop Color"], i["Color"]))


@_group("Color Flip", [("Color", "c", (0.1, 0.2, 0.8, 1), None, None, False, "The paint seen square on"),
                       ("Mid Color", "c", (0.3, 0.1, 0.7, 1), None, None, False, "In between"),
                       ("Flop Color", "c", (0.6, 0.1, 0.3, 1), None, None, False, "The paint seen at a grazing angle"),
                       ("Travel", "f", 1.0, 0.1, 8.0, False, "How soon the colour turns: low = late, high = early")], [("Color", "c")])
def _flip(n, i, out, use):
    f = n.math('POWER', _facing(n), i["Travel"])
    low = n.mix_color(n.smooth(f, 0.1, 0.5), i["Flop Color"], i["Mid Color"])
    out("Color", n.mix_color(n.smooth(f, 0.5, 0.95), low, i["Color"]))


@_group("Flakes", [("Flake Size", "f", 0.15, 0.01, 10.0, False, SIZE),
                   ("Flake Strength", "01", 0.3, 0.0, 1.0, False, "How much the flakes lie at different angles: more = more glitter"),
                   ("Roughness", "01", 0.35, 0.0, 1.0, False, "The base layer's, without the flakes")],
        [("Normal", "v"), ("Roughness", "f"), ("Glint", "f")])
def _flakes(n, i, out, use):
    p, fade = use("Position"), use("Fade", Size=i["Flake Size"])[0]
    cell = n.node("ShaderNodeTexVoronoi", inputs={"Vector": n.scale(p["Position"], n.math('DIVIDE', 1.0, i["Flake Size"])), "Scale": 1.0})
    tilt = n.vec('SUBTRACT', cell.outputs["Color"], (0.5, 0.5, 0.5))
    amount = n.math('MULTIPLY', i["Flake Strength"], fade)
    nrm = n.node("ShaderNodeNewGeometry").outputs["Normal"]
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', nrm, n.scale(tilt, amount))))
    # the spread the flakes give: seen one by one near by, as roughness from far away
    far = n.math('SQRT', n.math('ADD', n.math('POWER', i["Roughness"], 2.0), n.math('POWER', n.math('MULTIPLY', i["Flake Strength"], 0.45), 2.0)))
    out("Roughness", n.mix(fade, far, n.math('MULTIPLY', i["Roughness"], 0.85)))
    out("Glint", n.math('MULTIPLY', n.xyz(cell.outputs["Color"])[0], fade))


def _bump(n, i, use, height, fade, depth="Depth", factor=1.0):
    """The normal of a height (0..1 over the input Depth, in mm)."""
    p = use("Position")
    d = n.math('MULTIPLY', n.math('MULTIPLY', i[depth], factor), p["Units per mm"])
    return n.node("ShaderNodeBump", inputs={"Strength": fade, "Distance": d, "Height": height}).outputs[0]


def _warped(n, use, size, by, detail=1.0):
    """The place in cells of `size` mm, pushed about by `by` cells."""
    p = n.scale(use("Position")["Position"], n.math('DIVIDE', 1.0, size))
    w = n.node("ShaderNodeTexNoise", inputs={"Vector": p, "Scale": 0.7, "Detail": detail}).outputs["Color"]
    return n.vec('ADD', p, n.scale(n.vec('SUBTRACT', w, (0.5, 0.5, 0.5)), by))


@_group("Grain", [("Grain Size", "f", 0.8, 0.05, 20.0, False, SIZE), ("Depth", "f", 0.05, 0.0, 2.0, False, "Depth of the grain in mm")],
        [("Normal", "v"), ("Valley", "f")])
def _grain(n, i, out, use):
    fade = use("Fade", Size=i["Grain Size"])[0]
    e = n.node("ShaderNodeTexVoronoi", feature='DISTANCE_TO_EDGE', inputs={"Vector": _warped(n, use, i["Grain Size"], 0.7), "Scale": 1.0}).outputs[0]
    h = n.smooth(e, 0.0, 0.28)
    out("Normal", _bump(n, i, use, h, fade))
    out("Valley", n.math('MULTIPLY', n.math('SUBTRACT', 1.0, h), fade))


@_group("Leather", [("Grain Size", "f", 1.6, 0.1, 20.0, False, SIZE), ("Depth", "f", 0.12, 0.0, 2.0, False, "Depth of the creases in mm")],
        [("Normal", "v"), ("Crease", "f"), ("Pores", "f")])
def _leather(n, i, out, use):
    size = i["Grain Size"]
    fade = use("Fade", Size=size)[0]
    q = _warped(n, use, size, 0.9, 2.0)
    e = n.node("ShaderNodeTexVoronoi", feature='DISTANCE_TO_EDGE', inputs={"Vector": q, "Scale": 1.0}).outputs[0]
    # soft pebbles with narrow creases between them that come and go: not the round dents of an orange peel, not cracked earth
    pebble = n.math('POWER', n.smooth(e, 0.0, 0.30), 0.6)
    deep = n.smooth(n.node("ShaderNodeTexNoise", inputs={"Vector": q, "Scale": 0.45, "Detail": 1.0}).outputs[0], 0.30, 0.65)
    fold = n.node("ShaderNodeTexNoise", inputs={"Vector": q, "Scale": 2.6, "Detail": 2.0, "Distortion": 0.6}).outputs[0]
    pore = n.node("ShaderNodeTexVoronoi", inputs={"Vector": q, "Scale": 3.1}).outputs["Distance"]
    pores = n.math('SUBTRACT', 1.0, n.smooth(pore, 0.05, 0.22))
    h = n.math('ADD', n.math('MULTIPLY', n.math('SUBTRACT', pebble, 1.0), n.math('ADD', 0.35, n.math('MULTIPLY', deep, 0.65))),
               n.math('SUBTRACT', n.math('MULTIPLY', fold, 0.28), n.math('MULTIPLY', pores, 0.12)))
    out("Normal", _bump(n, i, use, h, fade))
    out("Crease", n.math('MULTIPLY', n.math('MULTIPLY', n.math('SUBTRACT', 1.0, n.smooth(e, 0.0, 0.10)), n.math('ADD', 0.3, n.math('MULTIPLY', deep, 0.7))), fade))
    out("Pores", n.math('MULTIPLY', pores, fade))


@_group("Weave", [("Color", "c", (0.012, 0.012, 0.013, 1)), ("Sheen Color", "c", (0.16, 0.16, 0.17, 1), None, None, False, "The tows that catch the light"),
                  ("Tow Width", "f", 2.0, 0.1, 50.0, False, "Width of a fibre bundle in mm (2 x 2 twill)")],
        [("Color", "c"), ("Normal", "v"), ("Roughness", "f")])
def _weave(n, i, out, use):
    p = use("Projection")
    fade = use("Fade", Size=i["Tow Width"])[0]
    u, v = n.math('DIVIDE', p["U"], i["Tow Width"]), n.math('DIVIDE', p["V"], i["Tow Width"])
    iu, iv = n.math('FLOOR', u), n.math('FLOOR', v)
    step = n.math('FLOORED_MODULO', n.math('ADD', iu, iv), 4.0)
    warp = n.math('LESS_THAN', step, 1.5)                               # 1: the tow along V lies on top (2 over, 2 under)
    fu, fv = n.math('SUBTRACT', n.math('FRACT', u), 0.5), n.math('SUBTRACT', n.math('FRACT', v), 0.5)
    across = n.mix(warp, fv, fu)                                        # -0.5 .. 0.5 over the tow
    # place along the two cells a tow lies on top of, -1 .. 1: it dives under at both ends
    k = n.mix(warp, n.math('SUBTRACT', step, 2.0), step)
    along = n.math('ADD', n.math('SUBTRACT', k, 0.5), n.mix(warp, fu, fv))
    du, dv = p["U Direction"], p["V Direction"]
    side, run = n.node("ShaderNodeMix", data_type='VECTOR'), n.node("ShaderNodeMix", data_type='VECTOR')
    for m, a, b in ((side, dv, du), (run, du, dv)):
        for s, x in zip([s for s in m.inputs if s.enabled], (warp, a, b)):
            n.put(s, x)
    side, run = (next(o for o in m.outputs if o.enabled) for m in (side, run))
    bend = n.math('MULTIPLY', n.math('POWER', n.math('ABSOLUTE', along), 3.0), n.math('SIGN', along))
    # fibres: fine lines along the tow
    fibre = n.node("ShaderNodeTexNoise", inputs={"Vector": n.join(n.math('MULTIPLY', n.mix(warp, v, u), 14.0), n.math('MULTIPLY', n.mix(warp, u, v), 0.6),
                                                                n.math('ADD', iu, n.math('MULTIPLY', iv, 7.0))), "Scale": 1.0, "Detail": 1.0}).outputs[0]
    fibre = n.math('SUBTRACT', fibre, 0.5)
    tilt = n.math('ADD', n.math('MULTIPLY', across, 0.55), n.math('MULTIPLY', fibre, 0.5))
    g = n.node("ShaderNodeNewGeometry").outputs
    push = n.vec('ADD', n.scale(side, tilt), n.scale(run, n.math('MULTIPLY', bend, 0.4)))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', g["Normal"], n.scale(push, fade))))
    # a bundle of fibres shines where it is seen square to its run: the twill's light and dark tows change with the view
    c = n.vec('DOT_PRODUCT', run, n.vec('NORMALIZE', n.vec('ADD', g["Incoming"], n.scale(run, n.math('MULTIPLY', bend, 0.5)))))
    shine = n.math('POWER', n.math('SUBTRACT', 1.0, n.math('MULTIPLY', c, c)), 5.0)
    shine = n.math('MULTIPLY', shine, n.math('ADD', n.mix(warp, 0.45, 1.0), n.math('MULTIPLY', fibre, 0.8)))
    gap = n.math('SUBTRACT', 1.0, n.math('MULTIPLY', n.smooth(n.math('ABSOLUTE', across), 0.40, 0.5), 0.85))
    lit = n.math('MULTIPLY', shine, gap, clamp=True)
    out("Color", n.mix_color(n.mix(fade, 0.30, lit), i["Color"], i["Sheen Color"]))
    out("Roughness", n.mix(fade, 0.5, 0.36))


@_group("Fabric", [("Color", "c", (0.06, 0.06, 0.065, 1)), ("Second Color", "c", (0.16, 0.16, 0.17, 1), None, None, False, "The lighter yarns"),
                   ("Yarn Width", "f", 0.9, 0.05, 20.0, False, "Width of a yarn in mm"), ("Depth", "f", 0.25, 0.0, 2.0, False, "Height of the yarns in mm")],
        [("Color", "c"), ("Normal", "v")])
def _fabric(n, i, out, use):
    p = use("Projection")
    fade = use("Fade", Size=i["Yarn Width"])[0]
    u, v = n.math('DIVIDE', p["U"], i["Yarn Width"]), n.math('DIVIDE', p["V"], i["Yarn Width"])
    iu, iv = n.math('FLOOR', u), n.math('FLOOR', v)
    warp = n.math('LESS_THAN', n.math('FLOORED_MODULO', n.math('ADD', iu, iv), 2.0), 0.5)
    fu, fv = n.math('SUBTRACT', n.math('FRACT', u), 0.5), n.math('SUBTRACT', n.math('FRACT', v), 0.5)
    across, along = n.mix(warp, fv, fu), n.mix(warp, fu, fv)
    dome = n.math('SUBTRACT', 1.0, n.math('ADD', n.math('MULTIPLY', n.math('MULTIPLY', across, across), 3.2), n.math('MULTIPLY', n.math('MULTIPLY', along, along), 1.6)))
    twist = n.node("ShaderNodeTexNoise", inputs={"Vector": n.join(n.math('MULTIPLY', n.math('ADD', across, along), 6.0), n.math('MULTIPLY', n.math('SUBTRACT', across, along), 1.5),
                                                                n.math('ADD', iu, n.math('MULTIPLY', iv, 13.0))), "Scale": 1.0, "Detail": 1.0}).outputs[0]
    h = n.math('ADD', dome, n.math('MULTIPLY', twist, 0.35))
    out("Normal", _bump(n, i, use, h, fade))
    # melange: every yarn keeps its shade over some length
    yarn = n.node("ShaderNodeTexWhiteNoise", noise_dimensions='2D', inputs={"Vector": n.join(n.mix(warp, iv, iu), warp)}).outputs[0]
    spot = n.node("ShaderNodeTexNoise", inputs={"Vector": n.join(n.math('MULTIPLY', iu, 0.21), n.math('MULTIPLY', iv, 0.21), warp), "Scale": 1.0, "Detail": 2.0}).outputs[0]
    f = n.smooth(n.math('ADD', n.math('MULTIPLY', yarn, 0.35), spot), 0.45, 0.9)
    c = n.mix_color(n.mix(fade, 0.4, f), i["Color"], i["Second Color"])
    out("Color", n.mix_color(n.math('MULTIPLY', fade, n.math('SUBTRACT', 1.0, n.math('MULTIPLY', dome, 1.0, clamp=True))), c, (0.0, 0.0, 0.0, 1.0)))


@_group("Suede", [("Color", "c", (0.05, 0.05, 0.055, 1)), ("Nap Size", "f", 14.0, 0.5, 200.0, False, "Size of the brushed patches in mm")],
        [("Color", "c"), ("Normal", "v")])
def _suede(n, i, out, use):
    pos = use("Position")["Position"]
    nap = n.node("ShaderNodeTexNoise", inputs={"Vector": n.scale(pos, n.math('DIVIDE', 1.0, i["Nap Size"])), "Scale": 1.0, "Detail": 3.0, "Roughness": 0.6})
    fade = use("Fade", Size=0.35)[0]
    hair = n.node("ShaderNodeTexNoise", inputs={"Vector": n.scale(pos, 3.0), "Scale": 1.0, "Detail": 2.0, "Roughness": 0.7})
    f = n.math('ADD', n.math('MULTIPLY', nap.outputs[0], 0.9), n.math('MULTIPLY', n.math('SUBTRACT', hair.outputs[0], 0.5), n.math('MULTIPLY', fade, 0.9)))
    light, dark = n.scale(i["Color"], 1.45), n.scale(i["Color"], 0.55)
    out("Color", n.mix_color(n.smooth(f, 0.25, 0.7), dark, light))
    t = n.vec('ADD', n.scale(n.vec('SUBTRACT', nap.outputs["Color"], (0.5, 0.5, 0.5)), 0.5),
              n.scale(n.vec('SUBTRACT', hair.outputs["Color"], (0.5, 0.5, 0.5)), n.math('MULTIPLY', fade, 0.9)))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', n.node("ShaderNodeNewGeometry").outputs["Normal"], t)))


@_group("Wood", [("Color", "c", (0.20, 0.10, 0.05, 1)), ("Grain Color", "c", (0.06, 0.028, 0.014, 1), None, None, False, "The dark rings and the pores"),
                 ("Ring Width", "f", 3.5, 0.2, 100.0, False, "From one year ring to the next in mm"), ("Pore Depth", "f", 0.12, 0.0, 2.0, False, "Depth of the open pores in mm"),
                 ("Grain Direction", "v", (1.0, 0.0, 0.0), None, None, False, "Along the fibres, in the object's own axes")],
        [("Color", "c"), ("Normal", "v")])
def _wood(n, i, out, use):
    pos = use("Position")["Position"]
    d = n.vec('NORMALIZE', i["Grain Direction"])
    along = n.vec('DOT_PRODUCT', pos, d)
    flat = n.vec('SUBTRACT', pos, n.scale(d, n.math('MULTIPLY', along, 0.95)))             # drawn out twenty times along the fibres
    q = n.scale(flat, n.math('DIVIDE', 1.0, i["Ring Width"]))
    bend = n.node("ShaderNodeTexNoise", inputs={"Vector": q, "Scale": 0.22, "Detail": 1.0}).outputs[0]
    lay = n.vec('DOT_PRODUCT', q, (0.35, 0.8, 0.49))
    ring = n.math('FRACT', n.math('ADD', lay, n.math('MULTIPLY', bend, 5.0)))
    late = n.math('MULTIPLY', n.smooth(ring, 0.15, 0.9), n.math('SUBTRACT', 1.0, n.smooth(ring, 0.93, 1.0)))
    fine = n.node("ShaderNodeTexNoise", inputs={"Vector": n.scale(flat, 2.2), "Scale": 1.0, "Detail": 2.0}).outputs[0]
    fade = use("Fade", Size=0.35)[0]
    # pores: short dark lines along the fibres, most of them in the early wood
    ps = n.vec('SUBTRACT', pos, n.scale(d, n.math('MULTIPLY', along, 0.965)))
    cell = n.node("ShaderNodeTexVoronoi", inputs={"Vector": ps, "Scale": 2.6}).outputs["Distance"]
    many = n.math('ADD', 0.10, n.math('MULTIPLY', n.math('SUBTRACT', 1.0, late), 0.13))
    pore = n.math('MULTIPLY', n.math('SUBTRACT', 1.0, n.smooth(cell, n.math('MULTIPLY', many, 0.6), n.math('MULTIPLY', many, 1.5))), fade)
    f = n.math('ADD', n.math('MULTIPLY', late, 0.55), n.math('MULTIPLY', n.math('SUBTRACT', fine, 0.5), 0.55), clamp=True)
    c = n.mix_color(f, i["Color"], i["Grain Color"])
    out("Color", n.mix_color(n.math('MULTIPLY', pore, 0.85), c, n.scale(i["Grain Color"], 0.4)))
    out("Normal", _bump(n, i, use, n.math('ADD', n.math('SUBTRACT', 1.0, pore), n.math('MULTIPLY', fine, 0.12)), fade, "Pore Depth"))


@_group("Brushed", [("Line Width", "f", 0.25, 0.02, 10.0, False, "Width of the brush lines in mm"),
                    ("Strength", "01", 0.35, 0.0, 1.0, False, "How strongly the lines spread the reflection"),
                    ("Roughness", "01", 0.25), ("Direction", "v", (1.0, 0.0, 0.0), None, None, False, "The way of the brush, in the object's own axes")],
        [("Normal", "v"), ("Roughness", "f"), ("Line", "f")])
def _brushed(n, i, out, use):
    pos = use("Position")["Position"]
    d = n.vec('NORMALIZE', i["Direction"])
    flat = n.vec('SUBTRACT', pos, n.scale(d, n.math('MULTIPLY', n.vec('DOT_PRODUCT', pos, d), 0.994)))      # lines 170 times as long as wide
    q = n.scale(flat, n.math('DIVIDE', 1.0, i["Line Width"]))
    fine = n.node("ShaderNodeTexNoise", inputs={"Vector": q, "Scale": 1.0, "Detail": 1.0}).outputs[0]
    wide = n.node("ShaderNodeTexNoise", inputs={"Vector": q, "Scale": 0.17, "Detail": 1.0}).outputs[0]
    f1, f2 = use("Fade", Size=i["Line Width"])[0], use("Fade", Size=n.math('MULTIPLY', i["Line Width"], 6.0))[0]
    line = n.math('ADD', n.math('MULTIPLY', n.math('SUBTRACT', fine, 0.5), f1), n.math('MULTIPLY', n.math('SUBTRACT', wide, 0.5), n.math('MULTIPLY', f2, 0.5)))
    g = n.node("ShaderNodeNewGeometry").outputs
    way = n.vec('NORMALIZE', n.turn(d))
    lies = n.math('SUBTRACT', 1.0, n.smooth(n.math('ABSOLUTE', n.vec('DOT_PRODUCT', g["Normal"], way)), 0.25, 0.75))    # (no lines on a face across the brush)
    line = n.math('MULTIPLY', line, lies)
    side = n.vec('NORMALIZE', n.vec('CROSS_PRODUCT', g["Normal"], way))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', g["Normal"], n.scale(side, n.math('MULTIPLY', line, n.math('MULTIPLY', i["Strength"], 2.0))))))
    far = n.math('ADD', i["Roughness"], n.math('MULTIPLY', i["Strength"], 0.25))
    out("Roughness", n.math('ADD', n.mix(f1, far, i["Roughness"]), n.math('MULTIPLY', line, 0.2), clamp=True))
    out("Line", line)


@_group("Rings", [("Rings", "f", 350.0, 1.0, 5000.0, False, "Turning marks from the middle to the rim"), ("Strength", "01", 0.35, 0.0, 1.0, False, "How strongly they spread the reflection"),
                  ("Roughness", "01", 0.3)], [("Normal", "v"), ("Roughness", "f"), ("Line", "f")])
def _rings(n, i, out, use):
    # about the middle of the object's own box, square to the normal: a disc needs no axis to be given
    p = n.scale(n.vec('SUBTRACT', n.node("ShaderNodeTexCoord").outputs["Generated"], (0.5, 0.5, 0.5)), 2.0)
    nrm = use("Position")["Normal"]
    arm = n.vec('SUBTRACT', p, n.scale(nrm, n.vec('DOT_PRODUCT', p, nrm)))
    r = n.vec('LENGTH', arm)
    a = n.node("ShaderNodeTexNoise", noise_dimensions='1D', inputs={"W": n.math('MULTIPLY', r, i["Rings"]), "Scale": 1.0, "Detail": 1.0}).outputs[0]
    b = n.node("ShaderNodeTexNoise", noise_dimensions='1D', inputs={"W": n.math('MULTIPLY', r, i["Rings"]), "Scale": 0.12, "Detail": 1.0}).outputs[0]
    f1, f2 = use("Fade", Size=0.4)[0], use("Fade", Size=3.0)[0]
    line = n.math('ADD', n.math('MULTIPLY', n.math('SUBTRACT', a, 0.5), f1), n.math('MULTIPLY', n.math('SUBTRACT', b, 0.5), n.math('MULTIPLY', f2, 0.7)))
    g = n.node("ShaderNodeNewGeometry").outputs["Normal"]
    way = n.turn(n.vec('NORMALIZE', arm))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', g, n.scale(way, n.math('MULTIPLY', line, n.math('MULTIPLY', i["Strength"], 2.0))))))
    out("Roughness", n.math('ADD', n.mix(f1, n.math('ADD', i["Roughness"], n.math('MULTIPLY', i["Strength"], 0.2)), i["Roughness"]), n.math('MULTIPLY', line, 0.25), clamp=True))
    out("Line", line)


@_group("Thin Glass", [("Tint", "c", (0.95, 0.97, 0.96, 1), None, None, False, "What the glass lets through, looked at square on"),
                       ("Reflection", "01", 0.043, 0.0, 1.0, False, "Reflected square on, by one side (0.043: glass)")],
        [("Tint", "c"), ("Reflection", "f")])
def _glass(n, i, out, use):
    # one surface stands for the whole pane: both its sides reflect, and the light goes through more glass at an angle
    c = _facing(n)
    r = n.math('ADD', i["Reflection"], n.math('MULTIPLY', n.math('SUBTRACT', 1.0, i["Reflection"]), n.math('POWER', n.math('SUBTRACT', 1.0, c), 5.0)))
    out("Reflection", n.math('DIVIDE', n.math('MULTIPLY', r, 2.0), n.math('ADD', r, 1.0)))
    way = n.math('INVERSE_SQRT', n.math('SUBTRACT', 1.0, n.math('MULTIPLY', n.math('SUBTRACT', 1.0, n.math('MULTIPLY', c, c)), 0.433)))
    out("Tint", n.node("ShaderNodeGamma", inputs={"Color": i["Tint"], "Gamma": way}).outputs[0])


def _mix_vec(n, f, a, b):
    m = n.node("ShaderNodeMix", data_type='VECTOR')
    for s, x in zip([s for s in m.inputs if s.enabled], (f, a, b)):
        n.put(s, x)
    return next(o for o in m.outputs if o.enabled)


def _hex_cell(n, u, v):
    """The place in a hexagonal cell, from its middle; the cells' middles are 1 apart, their flat sides at the top and the bottom."""
    r = 3 ** 0.5
    a = n.join(n.math('SUBTRACT', n.math('FLOORED_MODULO', u, r), r / 2), n.math('SUBTRACT', n.math('FLOORED_MODULO', v, 1.0), 0.5))
    b = n.join(n.math('SUBTRACT', n.math('FLOORED_MODULO', n.math('ADD', u, r / 2), r), r / 2),
               n.math('SUBTRACT', n.math('FLOORED_MODULO', n.math('ADD', v, 0.5), 1.0), 0.5))
    return _mix_vec(n, n.math('LESS_THAN', n.vec('LENGTH', a), n.vec('LENGTH', b)), b, a)


def _openings(n, i, out, use, p, cell, axes, half, bar, size, lean=None):
    """A sheet with openings, `Depth` mm thick. p: Projection's outputs; cell: the place in mm from the middle of the opening; axes: the
    directions square to its pairs of sides (numbers or outputs); half: from the middle to the side; bar: width of the bars; size: from one
    opening to the next. What is seen through an opening is worked out for the way of the look: the wall of the opening, or nothing."""
    fade = use("Fade", Size=bar)[0]
    g = n.node("ShaderNodeNewGeometry").outputs
    du, dv = n.vec('NORMALIZE', p["U Direction"]), n.vec('NORMALIZE', p["V Direction"])
    look = n.scale(g["Incoming"], -1.0)
    su, sv = n.vec('DOT_PRODUCT', look, du), n.vec('DOT_PRODUCT', look, dv)
    straight = n.math('SQRT', n.math('MAXIMUM', n.math('SUBTRACT', 1.0, n.math('ADD', n.math('MULTIPLY', su, su), n.math('MULTIPLY', sv, sv))), 0.004))
    shift = n.scale(n.join(su, sv), n.math('DIVIDE', i["Depth"], straight))         # how far the look wanders sideways through the sheet, mm
    # the bars: the side that is nearest, and how far it is
    side = near = wall = way = None
    for a in axes:
        d = n.vec('DOT_PRODUCT', cell, a)
        off, to = n.math('ABSOLUTE', d), n.scale(a, n.math('SIGN', d))
        s = n.vec('DOT_PRODUCT', shift, a)
        up = n.math('SIGN', s)
        t = n.math('DIVIDE', n.math('SUBTRACT', half, n.math('MULTIPLY', d, up)), n.math('MAXIMUM', n.math('ABSOLUTE', s), 1e-5))
        if side is None:
            side, near, wall, way = off, to, t, n.scale(a, up)
        else:
            near = _mix_vec(n, n.math('GREATER_THAN', off, side), near, to)
            way = _mix_vec(n, n.math('LESS_THAN', t, wall), way, n.scale(a, up))
            r = n.math('SMOOTH_MAX', off, side)
            n.put(r.node.inputs[2], n.math('MULTIPLY', bar, 0.7))                   # (rounded corners)
            side, wall = r, n.math('MINIMUM', t, wall)
    e = n.math('SUBTRACT', side, half)
    on_bar = n.math('GREATER_THAN', e, 0.0)
    walled = n.math('LESS_THAN', wall, 1.0)

    def world(v):
        x, y, _z = n.xyz(v)
        return n.vec('ADD', n.scale(du, x), n.scale(dv, y))
    # a bar is round: it falls away to the openings on both sides
    fall = n.math('SUBTRACT', 1.0, n.math('DIVIDE', e, n.math('MULTIPLY', bar, 0.5)), clamp=True)
    push = n.scale(near, n.math('MULTIPLY', n.math('POWER', fall, 1.6), -1.1))
    if lean is not None:
        push = n.vec('ADD', push, lean)
    round_ = n.vec('ADD', g["Normal"], world(n.scale(push, fade)))
    inside = n.vec('ADD', n.scale(g["Normal"], 0.35), world(n.scale(way, -1.0)))
    show = n.math('MULTIPLY', fade, n.math('SUBTRACT', 1.0, on_bar))
    out("Normal", n.vec('NORMALIZE', _mix_vec(n, show, round_, inside)))
    # far away: as much of it as the openings leave, seen at this angle
    free = n.math('DIVIDE', half, n.math('MULTIPLY', size, 0.5))
    through = n.math('SUBTRACT', 1.0, n.math('DIVIDE', n.vec('LENGTH', shift), n.math('MULTIPLY', half, 2.0)), clamp=True)
    far = n.math('SUBTRACT', 1.0, n.math('MULTIPLY', n.math('MULTIPLY', free, free), through))
    out("Alpha", n.mix(fade, far, n.math('MAXIMUM', on_bar, walled)))
    deep = n.math('ADD', 0.55, n.math('MULTIPLY', wall, 0.45), clamp=True)           # (less light comes to the lower end of the wall)
    dark = n.mix(fade, 0.25, n.math('MULTIPLY', n.math('SUBTRACT', 1.0, on_bar), deep))
    out("Color", n.mix_color(dark, i["Color"], (0.0, 0.0, 0.0, 1.0)))
    out("Wall", n.math('MULTIPLY', show, walled))


GRILLE_OUT = [("Color", "c"), ("Normal", "v"), ("Alpha", "f"), ("Wall", "f")]


@_group("Honeycomb", [("Color", "c", (0.02, 0.02, 0.022, 1)), ("Cell Size", "f", 11.0, 0.5, 500.0, False, "From one opening to the next in mm"),
                      ("Bar Width", "f", 1.8, 0.05, 100.0, False, "Width of the bars in mm"), ("Depth", "f", 3.5, 0.0, 200.0, False, "Depth of the grille in mm")],
        GRILLE_OUT)
def _honeycomb(n, i, out, use):
    p, c = use("Projection"), i["Cell Size"]
    cell = n.scale(_hex_cell(n, n.math('DIVIDE', p["U"], c), n.math('DIVIDE', p["V"], c)), c)
    half = n.math('MULTIPLY', n.math('SUBTRACT', c, i["Bar Width"]), 0.5)
    _openings(n, i, out, use, p, cell, ((0.0, 1.0, 0.0), (3 ** 0.5 / 2, 0.5, 0.0), (3 ** 0.5 / 2, -0.5, 0.0)), half, i["Bar Width"], c)


@_group("Expanded Metal", [("Color", "c", (0.5, 0.5, 0.5, 1)), ("Mesh Length", "f", 16.0, 0.5, 500.0, False, "From one opening to the next, the long way of the diamond, in mm"),
                           ("Mesh Width", "f", 8.0, 0.5, 500.0, False, "From one opening to the next, the short way of the diamond, in mm"),
                           ("Strand Width", "f", 1.5, 0.05, 100.0, False, "Width of the strands in mm"), ("Depth", "f", 1.5, 0.0, 200.0, False, "Thickness of the sheet in mm")],
        GRILLE_OUT)
def _expanded(n, i, out, use):
    p = use("Projection")
    ku, kv = n.math('DIVIDE', 1.0, i["Mesh Length"]), n.math('DIVIDE', 1.0, i["Mesh Width"])
    a, b = n.math('MULTIPLY', p["U"], ku), n.math('MULTIPLY', p["V"], kv)
    s, t = (n.math('SUBTRACT', n.math('FRACT', n.math(op, a, b)), 0.5) for op in ('ADD', 'SUBTRACT'))
    x = n.math('MULTIPLY', n.math('ADD', s, t), n.math('MULTIPLY', i["Mesh Length"], 0.5))
    y = n.math('MULTIPLY', n.math('SUBTRACT', s, t), n.math('MULTIPLY', i["Mesh Width"], 0.5))
    pitch = n.math('INVERSE_SQRT', n.math('ADD', n.math('MULTIPLY', ku, ku), n.math('MULTIPLY', kv, kv)))
    axes = tuple(n.scale(n.join(ku, k), pitch) for k in (kv, n.math('MULTIPLY', kv, -1.0)))
    # the strands are twisted as the sheet is drawn apart: all lean one way, the two directions of strands not alike
    first = n.math('GREATER_THAN', n.math('ABSOLUTE', s), n.math('ABSOLUTE', t))
    lean = n.join(n.mix(first, -0.22, 0.22), 0.38)
    _openings(n, i, out, use, p, n.join(x, y), axes, n.math('MULTIPLY', n.math('SUBTRACT', pitch, i["Strand Width"]), 0.5), i["Strand Width"], pitch, lean)


@_group("Candy", [("Color", "c", (0.6, 0.01, 0.02, 1), None, None, False, "The tinted clear coat, looked at square on"),
                  ("Base Color", "c", (0.8, 0.8, 0.8, 1), None, None, False, "The silver under it"),
                  ("Depth", "f", 5.0, 0.0, 20.0, False, "How much darker and deeper it gets at an angle")], [("Color", "c")])
def _candy(n, i, out, use):
    # the light goes down through the tinted coat and up again; at an angle the way is longer
    c = _facing(n)
    way = n.math('INVERSE_SQRT', n.math('SUBTRACT', 1.0, n.math('MULTIPLY', n.math('SUBTRACT', 1.0, n.math('MULTIPLY', c, c)), 0.433)))
    tint = n.node("ShaderNodeGamma", inputs={"Color": i["Color"], "Gamma": n.math('POWER', way, i["Depth"])}).outputs[0]
    out("Color", n.mix_color(1.0, tint, i["Base Color"], 'MULTIPLY'))


@_group("Diamond Cut", [("Color", "c", (0.7, 0.7, 0.71, 1)), ("Grooves", "f", 260.0, 1.0, 5000.0, False, "Turned grooves from the middle to the rim"),
                        ("Strength", "01", 0.16, 0.0, 1.0, False, "How steep the grooves are"), ("Roughness", "01", 0.16)],
        [("Color", "c"), ("Normal", "v"), ("Roughness", "f"), ("Radial", "v")])
def _diamond(n, i, out, use):
    # about the middle of the object's own box, square to the normal, as Rings. The grooves differ in depth: quite even ones would show false rings (moire) from far away
    p = n.scale(n.vec('SUBTRACT', n.node("ShaderNodeTexCoord").outputs["Generated"], (0.5, 0.5, 0.5)), 2.0)
    nrm = use("Position")["Normal"]
    arm = n.vec('SUBTRACT', p, n.scale(nrm, n.vec('DOT_PRODUCT', p, nrm)))
    r = n.math('MULTIPLY', n.vec('LENGTH', arm), i["Grooves"])
    fine, wide = use("Fade", Size=0.5)[0], use("Fade", Size=4.0)[0]
    groove = n.math('MULTIPLY', n.math('SUBTRACT', n.node("ShaderNodeTexNoise", noise_dimensions='1D', inputs={"W": r, "Scale": 1.0, "Detail": 0.0}).outputs[0], 0.5), 3.0)
    drift = n.node("ShaderNodeTexNoise", noise_dimensions='1D', inputs={"W": r, "Scale": 0.09, "Detail": 2.0}).outputs[0]
    line = n.math('ADD', n.math('MULTIPLY', groove, fine), n.math('MULTIPLY', n.math('SUBTRACT', drift, 0.5), n.math('MULTIPLY', wide, 0.9)))
    g = n.node("ShaderNodeNewGeometry").outputs["Normal"]
    way = n.vec('NORMALIZE', n.turn(n.vec('NORMALIZE', arm)))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', g, n.scale(way, n.math('MULTIPLY', line, i["Strength"])))))
    out("Roughness", n.math('ADD', i["Roughness"], n.math('MULTIPLY', n.math('SUBTRACT', 1.0, fine), n.math('MULTIPLY', i["Strength"], 0.4)), clamp=True))
    out("Radial", way)
    out("Color", i["Color"])


@_group("Forged Carbon", [("Color", "c", (0.012, 0.012, 0.013, 1)), ("Sheen Color", "c", (0.2, 0.2, 0.21, 1), None, None, False, "The chips that catch the light"),
                          ("Chip Width", "f", 5.0, 0.1, 100.0, False, "Width of a chip of fibres in mm"), ("Chip Length", "f", 18.0, 0.1, 300.0, False, "Length of a chip of fibres in mm")],
        [("Color", "c"), ("Normal", "v"), ("Roughness", "f")])
def _forged(n, i, out, use):
    pos, fade = use("Position")["Position"], use("Fade", Size=i["Chip Width"])[0]
    g = n.node("ShaderNodeNewGeometry").outputs
    squash = n.math('SUBTRACT', 1.0, n.math('DIVIDE', i["Chip Width"], i["Chip Length"]))
    top = lay = None
    # four layers of long chips, each layer in its own direction; which one lies on top differs from chip to chip
    for d, share in (((0.86, 0.38, 0.34), None), ((-0.36, 0.85, 0.38), 0.5), ((0.67, -0.70, 0.25), 0.55), ((0.30, 0.25, -0.92), 0.62)):
        flat = n.scale(n.vec('SUBTRACT', pos, n.scale(d, n.math('MULTIPLY', n.vec('DOT_PRODUCT', pos, d), squash))), n.math('DIVIDE', 1.0, i["Chip Width"]))
        c = n.node("ShaderNodeTexVoronoi", inputs={"Vector": n.vec('ADD', flat, tuple(17.3 * x for x in d)), "Scale": 1.0}).outputs["Color"]
        if top is None:
            top, lay = c, d
        else:
            f = n.math('GREATER_THAN', n.xyz(c)[0], share)
            top, lay = _mix_vec(n, f, top, c), _mix_vec(n, f, lay, d)
    _r, r2, r3 = n.xyz(top)
    run = n.vec('ADD', lay, n.scale(n.vec('SUBTRACT', top, (0.5, 0.5, 0.5)), 0.9))
    lines = n.vec('NORMALIZE', run)
    run = n.turn(run)
    run = n.vec('NORMALIZE', n.vec('SUBTRACT', run, n.scale(g["Normal"], n.vec('DOT_PRODUCT', run, g["Normal"]))))
    # fibres along the chip
    thin = n.vec('SUBTRACT', pos, n.scale(lines, n.math('MULTIPLY', n.vec('DOT_PRODUCT', pos, lines), 0.96)))
    fibre = n.math('SUBTRACT', n.node("ShaderNodeTexNoise", inputs={"Vector": n.scale(thin, 4.0), "Scale": 1.0, "Detail": 2.0}).outputs[0], 0.5)
    side = n.vec('CROSS_PRODUCT', g["Normal"], run)
    tilt = n.vec('ADD', n.scale(side, n.math('ADD', n.math('MULTIPLY', n.math('SUBTRACT', r2, 0.5), 0.5), n.math('MULTIPLY', fibre, 0.35))),
                 n.scale(run, n.math('MULTIPLY', n.math('SUBTRACT', r3, 0.5), 0.25)))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', g["Normal"], n.scale(tilt, fade))))
    c = n.vec('DOT_PRODUCT', run, g["Incoming"])
    shine = n.math('POWER', n.math('SUBTRACT', 1.0, n.math('MULTIPLY', c, c)), 4.0)
    lit = n.math('MULTIPLY', shine, n.math('ADD', n.math('ADD', 0.08, n.math('MULTIPLY', n.math('MULTIPLY', r2, r2), 0.95)), n.math('MULTIPLY', fibre, 0.7)), clamp=True)
    out("Color", n.mix_color(n.mix(fade, 0.28, lit), i["Color"], i["Sheen Color"]))
    out("Roughness", n.mix(fade, 0.5, 0.36))


@_group("Perforation", [("Color", "c", (0.03, 0.03, 0.03, 1)), ("Hole Color", "c", (0.002, 0.002, 0.002, 1)),
                        ("Hole Diameter", "f", 1.1, 0.05, 100.0, False, "In mm"), ("Spacing", "f", 4.0, 0.1, 500.0, False, "From one hole to the next in mm, the rows staggered"),
                        ("Normal", "v", (0.0, 0.0, 0.0), None, None, False, "The normal without the holes")],
        [("Color", "c"), ("Normal", "v"), ("Hole", "f")])
def _perforation(n, i, out, use):
    p, s = use("Projection"), i["Spacing"]
    fade = use("Fade", Size=i["Hole Diameter"])[0]
    cell = n.scale(_hex_cell(n, n.math('DIVIDE', p["U"], s), n.math('DIVIDE', p["V"], s)), s)
    r = n.math('DIVIDE', n.vec('LENGTH', cell), n.math('MULTIPLY', i["Hole Diameter"], 0.5))         # 1 at the hole's edge
    hole = n.math('SUBTRACT', 1.0, n.smooth(r, 0.92, 1.06))
    # the leather is drawn into the hole all round
    x, y, _z = n.xyz(n.vec('NORMALIZE', cell))
    way = n.vec('ADD', n.scale(p["U Direction"], x), n.scale(p["V Direction"], y))
    dip = n.math('MULTIPLY', n.math('SUBTRACT', 1.0, n.smooth(r, 0.95, 1.9)), n.math('MULTIPLY', fade, -0.9))
    out("Normal", n.vec('NORMALIZE', n.vec('ADD', i["Normal"], n.scale(way, dip))))
    share = n.math('MULTIPLY', n.math('POWER', n.math('DIVIDE', i["Hole Diameter"], s), 2.0), 0.907)
    seen = n.mix(fade, share, hole)
    out("Color", n.mix_color(seen, i["Color"], i["Hole Color"]))
    out("Hole", seen)


@_group("Carpet", [("Color", "c", (0.03, 0.03, 0.032, 1)), ("Fibre Width", "f", 0.7, 0.05, 20.0, False, SIZE), ("Depth", "f", 1.6, 0.0, 20.0, False, "Height of the pile in mm")],
        [("Color", "c"), ("Normal", "v")])
def _carpet(n, i, out, use):
    # felted fibres: thin bent lines lying three ways, the highest on top, in soft clumps
    w = i["Fibre Width"]
    fade = use("Fade", Size=w)[0]
    q = _warped(n, use, n.math('MULTIPLY', w, 5.0), 1.1, 2.0)
    top = None
    for d in ((0.80, 0.52, 0.30), (-0.45, 0.80, 0.40), (0.25, -0.45, 0.86)):
        flat = n.vec('SUBTRACT', q, n.scale(d, n.math('MULTIPLY', n.vec('DOT_PRODUCT', q, d), 0.90)))
        v = n.node("ShaderNodeTexNoise", inputs={"Vector": n.vec('ADD', flat, tuple(9.1 * x for x in d)), "Scale": 5.0, "Detail": 1.0}).outputs[0]
        ridge = n.math('SUBTRACT', 1.0, n.math('MULTIPLY', n.math('ABSOLUTE', n.math('SUBTRACT', v, 0.5)), 7.0), clamp=True)
        lies = n.math('MULTIPLY', ridge, n.math('ADD', 0.55, n.math('MULTIPLY', n.node("ShaderNodeTexNoise", inputs={
            "Vector": n.vec('ADD', q, tuple(5.3 * x for x in d)), "Scale": 0.9, "Detail": 0.0}).outputs[0], 0.8)))
        top = lies if top is None else n.math('MAXIMUM', top, lies)
    clump = n.node("ShaderNodeTexNoise", inputs={"Vector": q, "Scale": 0.55, "Detail": 2.0}).outputs[0]
    h = n.math('ADD', top, n.math('MULTIPLY', clump, 1.2))
    out("Normal", _bump(n, i, use, h, n.math('MULTIPLY', fade, 0.8)))
    lit = n.math('MULTIPLY', n.math('ADD', 0.10, n.math('MULTIPLY', n.math('POWER', top, 1.4), 1.7)), n.math('ADD', 0.05, n.math('MULTIPLY', clump, 2.0)))
    out("Color", n.scale(i["Color"], n.mix(fade, 0.7, lit)))


@_group("Screen", [("Color", "c", (0.75, 0.82, 0.9, 1), None, None, False, "The light of the screen"),
                   ("Brightness", "f", 0.7, 0.0, 1000.0), ("Border", "01", 0.06, 0.0, 1.0, False, "The dark frame, as a part of half the size of the object"),
                   ("Fall Off", "01", 0.55, 0.0, 1.0, False, "How much darker the screen is at its lower end"),
                   ("View Angle", "f", 2.5, 0.0, 10.0, False, "How fast it gets dark when looked at from the side")], [("Color", "c"), ("Strength", "f")])
def _screen(n, i, out, use):
    # the lit field in the object's own box, without the axis the surface faces: a rectangle with round corners, no image on it
    x, y, z = n.xyz(n.scale(n.vec('SUBTRACT', n.node("ShaderNodeTexCoord").outputs["Generated"], (0.5, 0.5, 0.5)), 2.0))
    nx, ny, nz = n.xyz(n.vec('ABSOLUTE', use("Position")["Normal"]))
    total = 0.0
    for a, m in ((x, nx), (y, ny), (z, nz)):
        total = n.math('ADD', total, n.math('MULTIPLY', n.math('POWER', n.math('ABSOLUTE', a), 14.0), n.math('SUBTRACT', 1.0, n.smooth(m, 0.72, 0.95))))
    far = n.math('POWER', total, 1.0 / 14.0)
    edge = n.math('SUBTRACT', 1.0, i["Border"])
    field = n.math('SUBTRACT', 1.0, n.smooth(far, n.math('SUBTRACT', edge, 0.012), edge))
    up = n.math('MULTIPLY', n.math('ADD', n.mix(n.smooth(nz, 0.8, 0.95), z, y), 1.0), 0.5)
    fall = n.math('SUBTRACT', 1.0, n.math('MULTIPLY', i["Fall Off"], n.math('SUBTRACT', 1.0, up)), clamp=True)
    lit = n.math('MULTIPLY', n.math('MULTIPLY', field, fall), n.math('POWER', _facing(n), i["View Angle"]))
    out("Color", i["Color"])
    out("Strength", n.math('MULTIPLY', lit, i["Brightness"]))


@_group("Film", [("Wave Size", "f", 12.0, 0.5, 1000.0, False, "Size of the soft waves the film lies in, in mm"), ("Wave Depth", "f", 0.32, 0.0, 10.0, False, "Their height in mm"),
                 ("Peel Size", "f", 3.0, 0.05, 100.0, False, "Size of the fine unevenness in mm"), ("Peel Depth", "f", 0.012, 0.0, 1.0, False, "Its height in mm")],
        [("Normal", "v")])
def _film(n, i, out, use):
    pos = use("Position")["Position"]
    wave = n.node("ShaderNodeTexNoise", inputs={"Vector": n.scale(pos, n.math('DIVIDE', 1.0, i["Wave Size"])), "Scale": 1.0, "Detail": 1.0, "Distortion": 0.4}).outputs[0]
    peel = n.node("ShaderNodeTexNoise", inputs={"Vector": n.scale(pos, n.math('DIVIDE', 1.0, i["Peel Size"])), "Scale": 1.0, "Detail": 1.0}).outputs[0]
    fw, fp = use("Fade", Size=i["Wave Size"])[0], use("Fade", Size=i["Peel Size"])[0]
    h = n.math('ADD', n.math('MULTIPLY', n.math('MULTIPLY', wave, i["Wave Depth"]), fw), n.math('MULTIPLY', n.math('MULTIPLY', peel, i["Peel Depth"]), fp))
    out("Normal", n.node("ShaderNodeBump", inputs={"Strength": 1.0, "Distance": use("Position")["Units per mm"], "Height": h}).outputs[0])


@_group("Zebra Stripes", [("Color", "c", (0.9, 0.9, 0.9, 1), None, None, False, "The light stripes"), ("Dark Color", "c", (0.003, 0.003, 0.003, 1), None, None, False, "The dark stripes"),
                          ("Stripes", "f", 16.0, 1.0, 500.0, False, "Light stripes all the way round"),
                          ("Direction", "v", (1.0, 0.0, 0.0), None, None, False, "The way the lamps run, in the scene's axes"),
                          ("Softness", "01", 0.06, 0.0, 1.0, False, "How soft the edges of the stripes are")], [("Color", "c")])
def _stripes(n, i, out, use):
    # a tunnel of long lamps about the surface, endlessly far: only the direction of the reflection counts, as on a real part under lamps
    r = n.node("ShaderNodeTexCoord").outputs["Reflection"]
    d = n.vec('NORMALIZE', i["Direction"])
    steep = n.math('GREATER_THAN', n.math('ABSOLUTE', n.xyz(d)[2]), 0.9)
    side = n.vec('NORMALIZE', n.vec('CROSS_PRODUCT', _mix_vec(n, steep, (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)), d))
    up = n.vec('CROSS_PRODUCT', d, side)
    turn = n.math('DIVIDE', n.math('ARCTAN2', n.vec('DOT_PRODUCT', r, side), n.vec('DOT_PRODUCT', r, up)), 2 * math.pi)
    wave = n.math('PINGPONG', n.math('MULTIPLY', turn, n.math('ROUND', i["Stripes"])), 0.5)                   # 0 in the middle of a light one, 0.5 of a dark one
    soft = n.math('ADD', n.math('MULTIPLY', i["Softness"], 0.25), 1e-4)
    out("Color", n.mix_color(n.smooth(wave, n.math('SUBTRACT', 0.25, soft), n.math('ADD', 0.25, soft)), i["Color"], i["Dark Color"]))


# --------------------------------------------------------------------------- the materials

class Maker:
    """One material being written: `use(group, **inputs)` puts a shared group beside its Principled BSDF."""

    def __init__(self, data, name, mm):
        self.data, self.mm = data, mm
        self.mat = data.materials.new(name)
        if getattr(self.mat, "node_tree", None) is None:
            self.mat.use_nodes = True
        self.mat.node_tree.nodes.clear()
        self.net = Net(self.mat.node_tree)
        self.out = self.net.node("ShaderNodeOutputMaterial")
        self.bsdf = self.net.node("ShaderNodeBsdfPrincipled")
        self.bsdf.name = self.bsdf.label = "Principled BSDF"
        self.net.put(self.out.inputs[0], self.bsdf.outputs[0])
        self.color_at = ("Principled BSDF", "Base Color")

    def set(self, **inputs):
        for k, v in inputs.items():
            self.net.put(self.bsdf.inputs[k.replace("_", " ")], v)

    def use(self, name, **inputs):
        node = self.net.group(group(self.data, name, self.mm), None, {k.replace("_", " "): v for k, v in inputs.items()})
        if "Color" in inputs or "Tint" in inputs:
            self.color_at = (node.name, "Color" if "Color" in inputs else "Tint")
        return node.outputs

    def done(self, color, metallic=0.0, roughness=0.4, alpha=1.0):
        """How it shows in Solid view, and where its colour is."""
        m = self.mat
        m.diffuse_color = (*color[:3], alpha)
        m.metallic, m.roughness = metallic, roughness
        m["sc_shader_color"] = "|".join(self.color_at)
        tidy(m.node_tree)
        return m


COAT = dict(Coat_Weight=1.0, Coat_Roughness=0.0, Coat_IOR=1.5)


def paint_solid(k, color, coat=0.0):
    k.set(Base_Color=linear(color), Roughness=0.6, Specular_IOR_Level=0.0, **dict(COAT, Coat_Roughness=coat))
    return k.done(linear(color), 0.0, 0.15)


def paint_metallic(k, color, flop, travel=1.4, size=0.12, strength=0.35, rough=0.36, metallic=0.85, mid=None, coat=0.0):
    c = k.use("Color Flip", Color=linear(color), Mid_Color=linear(mid), Flop_Color=linear(flop), Travel=travel) if mid else \
        k.use("Color Travel", Color=linear(color), Flop_Color=linear(flop), Travel=travel)
    at = k.color_at
    f = k.use("Flakes", Flake_Size=size, Flake_Strength=strength, Roughness=rough)
    k.color_at = at
    k.set(Base_Color=c["Color"], Metallic=metallic, Roughness=f["Roughness"], Normal=f["Normal"], **dict(COAT, Coat_Roughness=coat))
    return k.done(linear(color), 0.6, 0.25)


def matte_solid(k, color, rough=0.45, level=0.5):
    k.set(Base_Color=linear(color), Roughness=rough, Specular_IOR_Level=level)
    return k.done(linear(color), 0.0, rough)


def metal(k, color, rough, edge=None):
    k.set(Base_Color=linear(color), Metallic=1.0, Roughness=rough)
    if edge:
        k.set(Specular_Tint=linear(edge))
    return k.done(linear(color), 1.0, max(rough, 0.05))


def metal_brushed(k, color, rough=0.24, strength=0.16, width=0.22):
    b = k.use("Brushed", Line_Width=width, Strength=strength, Roughness=rough)
    k.set(Base_Color=linear(color), Metallic=1.0, Roughness=b["Roughness"], Normal=b["Normal"])
    return k.done(linear(color), 1.0, 0.35)


def metal_blasted(k, color, rough=0.4, size=0.12, strength=0.3):
    f = k.use("Flakes", Flake_Size=size, Flake_Strength=strength, Roughness=rough)
    k.set(Base_Color=linear(color), Metallic=1.0, Roughness=f["Roughness"], Normal=f["Normal"])
    return k.done(linear(color), 1.0, 0.45)


def metal_turned(k, color):
    r = k.use("Rings", Rings=350.0, Strength=0.14, Roughness=0.3)
    k.set(Base_Color=linear(color), Metallic=1.0, Roughness=r["Roughness"], Normal=r["Normal"])
    return k.done(linear(color), 1.0, 0.4)


def glass(k, tint, alpha=0.3, reflection=0.043, rough=0.0):
    """A thin pane: what is behind shows through a Transparent BSDF (so in EEVEE too, without ray tracing), the reflection is a
    Principled mirror laid over it."""
    g = k.use("Thin Glass", Tint=linear(tint), Reflection=reflection)
    k.set(Base_Color=(1.0, 1.0, 1.0, 1.0), Metallic=1.0, Roughness=rough)
    clear = k.net.node("ShaderNodeBsdfTransparent", "Seen Through", {"Color": g["Tint"]})
    mix = k.net.node("ShaderNodeMixShader", "Reflection over Glass", {0: g["Reflection"], 1: clear.outputs[0], 2: k.bsdf.outputs[0]})
    k.net.put(k.out.inputs[0], mix.outputs[0])
    m = k.mat
    m.surface_render_method = 'BLENDED'
    m.use_transparent_shadow = True
    return k.done(linear(tint), 0.0, 0.05, alpha)


def reflex(k, color):
    f = k.use("Flakes", Flake_Size=2.4, Flake_Strength=0.55, Roughness=0.12)
    k.set(Base_Color=linear(color), Metallic=0.8, Roughness=f["Roughness"], Normal=f["Normal"], Coat_Tint=(1.0, 1.0, 1.0, 1.0), **COAT)
    return k.done(linear(color), 0.4, 0.15)


def light(k, color, strength):
    k.set(Base_Color=(0.02, 0.02, 0.02, 1.0), Roughness=0.3, Emission_Color=linear(color), Emission_Strength=strength)
    k.color_at = ("Principled BSDF", "Emission Color")
    return k.done(linear(color), 0.0, 0.4)


def plastic(k, color, rough=0.0):
    k.set(Base_Color=linear(color), Roughness=rough, IOR=1.5)
    return k.done(linear(color), 0.0, max(rough, 0.05))


def grained(k, color, size=0.9, depth=0.06, rough=0.42):
    g = k.use("Grain", Grain_Size=size, Depth=depth)
    k.set(Base_Color=linear(color), Roughness=rough, Normal=g["Normal"], Specular_IOR_Level=0.4)
    return k.done(linear(color), 0.0, 0.5)


def rubber(k, color, rough=0.75, sheen=0.15, size=0.5, depth=0.02):
    g = k.use("Grain", Grain_Size=size, Depth=depth)
    k.set(Base_Color=linear(color), Roughness=rough, Normal=g["Normal"], Specular_IOR_Level=0.35, Sheen_Weight=sheen, Sheen_Roughness=0.5)
    return k.done(linear(color), 0.0, 0.8)


def carbon(k, gloss=True):
    w = k.use("Weave", Color=linear("141416"), Sheen_Color=linear("8A8B90"), Tow_Width=2.0)
    k.set(Base_Color=w["Color"], Metallic=0.55, Roughness=w["Roughness"], Normal=w["Normal"])
    if gloss:
        k.set(**COAT)
    else:
        k.set(Coat_Weight=1.0, Coat_Roughness=0.38, Coat_IOR=1.5)
    return k.done(linear("141416"), 0.2, 0.15 if gloss else 0.5)


def leather(k, color, size=1.6, depth=0.12, rough=0.46):
    g = k.use("Leather", Grain_Size=size, Depth=depth)
    c = linear(color)
    dark = k.net.mix_color(g["Crease"], c, tuple(x * 0.6 for x in c[:3]) + (1.0,))
    dark.node.name = dark.node.label = "Leather Color"
    k.set(Base_Color=dark, Roughness=k.net.math('ADD', rough, k.net.math('MULTIPLY', g["Crease"], 0.2)), Normal=g["Normal"], Specular_IOR_Level=0.45)
    k.color_at = ("Leather Color", "A_Color")
    return k.done(c, 0.0, 0.5)


def suede(k, color):
    s = k.use("Suede", Color=linear(color), Nap_Size=14.0)
    k.set(Base_Color=s["Color"], Roughness=0.95, Normal=s["Normal"], Specular_IOR_Level=0.1, Sheen_Weight=0.6, Sheen_Roughness=0.4,
          Sheen_Tint=linear("C8C8D0"))
    return k.done(linear(color), 0.0, 1.0)


def fabric(k, color, second, yarn=0.9):
    f = k.use("Fabric", Color=linear(color), Second_Color=linear(second), Yarn_Width=yarn, Depth=0.25)
    k.set(Base_Color=f["Color"], Roughness=0.9, Normal=f["Normal"], Specular_IOR_Level=0.2, Sheen_Weight=0.2, Sheen_Roughness=0.5)
    return k.done(linear(color), 0.0, 1.0)


def wood(k, color, grain):
    w = k.use("Wood", Color=linear(color), Grain_Color=linear(grain), Ring_Width=3.5)
    k.set(Base_Color=w["Color"], Roughness=0.55, Normal=w["Normal"], Specular_IOR_Level=0.4)
    return k.done(linear(color), 0.0, 0.6)


def clay(k, color):
    k.set(Base_Color=linear(color), Roughness=0.62, Specular_IOR_Level=0.35, Sheen_Weight=0.08, Sheen_Roughness=0.6)
    return k.done(linear(color), 0.0, 0.7)


def paint_candy(k, color, silver="D8DADC", depth=5.0):
    c = k.use("Candy", Color=linear(color), Base_Color=linear(silver), Depth=depth)
    f = k.use("Flakes", Flake_Size=0.12, Flake_Strength=0.3, Roughness=0.3)
    k.set(Base_Color=c["Color"], Metallic=1.0, Roughness=f["Roughness"], Normal=f["Normal"], **COAT)
    return k.done(linear(color), 0.6, 0.2)


def metal_cut(k, color):
    c = k.use("Diamond Cut", Color=linear(color))
    k.set(Base_Color=c["Color"], Metallic=1.0, Roughness=c["Roughness"], Normal=c["Normal"], Anisotropic=0.6, Tangent=c["Radial"], **COAT)
    # the flanks of the grooves: the light drawn out from the middle to the rim, as mirrors that lean in and out (EEVEE knows no
    # Anisotropic, and grooves finer than a pixel cannot be drawn)
    n, last = k.net, None
    for lean in (-0.42, -0.2, 0.2, 0.42):
        nrm = n.vec('NORMALIZE', n.vec('ADD', c["Normal"], n.scale(c["Radial"], lean)))
        flank = n.node("ShaderNodeBsdfAnisotropic", f"Flank {lean:+.2f}", {"Color": c["Color"], "Roughness": n.math('ADD', c["Roughness"], 0.06), "Normal": nrm})
        last = flank.outputs[0] if last is None else n.node("ShaderNodeMixShader", None, {0: {-0.2: 0.5, 0.2: 1 / 3, 0.42: 0.25}[lean], 1: last, 2: flank.outputs[0]}).outputs[0]
    mix = n.node("ShaderNodeMixShader", "Flanks", {0: 0.55, 1: k.bsdf.outputs[0], 2: last})
    n.put(k.out.inputs[0], mix.outputs[0])
    return k.done(linear(color), 1.0, 0.25)


def grille(k, name, color, metallic, rough, coat=0.0, **sizes):
    """See-through by alpha: 0 or 1 near by, so nothing has to be sorted; in between only where the pattern has faded out."""
    g = k.use(name, Color=linear(color), **sizes)
    k.set(Base_Color=g["Color"], Metallic=metallic, Roughness=k.net.mix(g["Wall"], rough, 0.6), Normal=g["Normal"], Alpha=g["Alpha"],
          Coat_Weight=coat, Coat_Roughness=0.1)
    k.mat.surface_render_method = 'DITHERED'
    k.mat.use_transparent_shadow = True
    return k.done(linear(color), 0.8 * metallic, max(rough, 0.2))


def carbon_forged(k):
    w = k.use("Forged Carbon", Color=linear("121214"), Sheen_Color=linear("A2A3A8"), Chip_Width=5.0, Chip_Length=18.0)
    k.set(Base_Color=w["Color"], Metallic=0.55, Roughness=w["Roughness"], Normal=w["Normal"], **COAT)
    return k.done(linear("121214"), 0.2, 0.15)


def leather_perforated(k, color, hole=1.1, spacing=4.0):
    g = k.use("Leather", Grain_Size=1.6, Depth=0.10)
    p = k.use("Perforation", Color=linear(color), Hole_Diameter=hole, Spacing=spacing, Normal=g["Normal"])
    k.set(Base_Color=p["Color"], Roughness=k.net.math('ADD', 0.46, k.net.math('MULTIPLY', p["Hole"], 0.5)), Normal=p["Normal"],
          Specular_IOR_Level=k.net.math('MULTIPLY', k.net.math('SUBTRACT', 1.0, p["Hole"]), 0.45))
    return k.done(linear(color), 0.0, 0.5)


def carpet(k, color):
    c = k.use("Carpet", Color=linear(color))
    k.set(Base_Color=c["Color"], Roughness=1.0, Normal=c["Normal"], Specular_IOR_Level=0.05, Sheen_Weight=0.25, Sheen_Roughness=0.6)
    return k.done(linear(color), 0.0, 1.0)


def screen(k, color, brightness):
    s = k.use("Screen", Color=linear(color), Brightness=brightness)
    k.set(Base_Color=linear("050506"), Roughness=0.5, Specular_IOR_Level=0.0, Emission_Color=s["Color"], Emission_Strength=s["Strength"], **COAT)
    return k.done(linear(color), 0.0, 0.1)


def lacquer(k, color):
    k.set(Base_Color=linear(color), Roughness=0.3, Specular_IOR_Level=0.0, **COAT)
    return k.done(linear(color), 0.0, 0.05)


def film(k, color):
    f = k.use("Film")
    k.set(Base_Color=linear(color), Metallic=1.0, Roughness=0.17, Normal=f["Normal"])
    return k.done(linear(color), 0.9, 0.25)


def zebra_stripes(k, color, stripes=16.0):
    z = k.use("Zebra Stripes", Color=linear(color), Stripes=stripes)
    k.set(Base_Color=(0.0, 0.0, 0.0, 1.0), Roughness=1.0, Specular_IOR_Level=0.0, Emission_Color=z["Color"], Emission_Strength=1.0)
    return k.done(linear(color), 0.0, 0.1)


# id, name, category, recipe, its values
SHADERS = (
    ("solid_white", "Solid White", "PAINT_SOLID", paint_solid, ("EDEEEC",)),
    ("solid_black", "Solid Black", "PAINT_SOLID", paint_solid, ("060607",)),
    ("solid_red", "Solid Red", "PAINT_SOLID", paint_solid, ("B80D10",)),
    ("solid_yellow", "Solid Yellow", "PAINT_SOLID", paint_solid, ("F2B705",)),
    ("solid_blue", "Solid Blue", "PAINT_SOLID", paint_solid, ("124A9C",)),
    ("solid_green", "Solid Green", "PAINT_SOLID", paint_solid, ("17452F",)),

    ("metallic_silver", "Metallic Silver", "PAINT_METALLIC", paint_metallic, ("D3D6D8", "4C5054", 1.2)),
    ("metallic_grey", "Metallic Grey", "PAINT_METALLIC", paint_metallic, ("878C91", "1B1D20", 1.3)),
    ("metallic_black", "Metallic Black", "PAINT_METALLIC", paint_metallic, ("3A3C40", "040405", 1.6, 0.14, 0.45, 0.34)),
    ("metallic_blue", "Metallic Blue", "PAINT_METALLIC", paint_metallic, ("2C66B8", "050D24", 1.4)),
    ("metallic_red", "Metallic Red", "PAINT_METALLIC", paint_metallic, ("B71922", "240306", 1.4)),
    ("metallic_green", "Metallic Green", "PAINT_METALLIC", paint_metallic, ("3C7050", "06130C", 1.4)),
    ("metallic_bronze", "Metallic Bronze", "PAINT_METALLIC", paint_metallic, ("A9825A", "23150C", 1.4)),
    ("candy_red", "Candy Red", "PAINT_METALLIC", paint_candy, ("D4101C",)),
    ("metallic_coarse", "Coarse Flake Metallic", "PAINT_METALLIC", paint_metallic, ("6E747C", "14161A", 1.4, 0.55, 0.62, 0.26)),

    ("pearl_white", "Pearl White", "PAINT_PEARL", paint_metallic, ("F0F0EE", "B9BCC4", 1.0, 0.08, 0.18, 0.45, 0.35, "E4E2DA")),
    ("pearl_red", "Pearl Red", "PAINT_PEARL", paint_metallic, ("CB1020", "2A0210", 1.1, 0.10, 0.28, 0.36, 0.8, "8E0A1C")),
    ("flip_blue_violet", "Color Flip Blue Violet", "PAINT_PEARL", paint_metallic, ("2457C8", "B0285E", 0.9, 0.10, 0.28, 0.36, 0.85, "5B2BB4")),
    ("flip_green_gold", "Color Flip Green Gold", "PAINT_PEARL", paint_metallic, ("1F8A5B", "B06A1E", 0.9, 0.10, 0.28, 0.36, 0.85, "93962C")),

    ("matte_black", "Matte Black", "PAINT_MATTE", matte_solid, ("151617", 0.5, 0.45)),
    ("matte_grey", "Matte Metallic Grey", "PAINT_MATTE", paint_metallic, ("878B8F", "26282B", 1.2, 0.12, 0.3, 0.42, 0.85, None, 0.42)),
    ("satin_white", "Satin White", "PAINT_MATTE", matte_solid, ("E6E7E5", 0.28)),
    ("satin_silver", "Satin Metallic Silver", "PAINT_MATTE", paint_metallic, ("CDD0D2", "565A5E", 1.2, 0.12, 0.3, 0.38, 0.85, None, 0.24)),

    ("primer_grey", "Primer Grey", "PRIMER", matte_solid, ("8A8E90", 0.7, 0.3)),
    ("primer_red", "Primer Red Oxide", "PRIMER", matte_solid, ("7A3325", 0.7, 0.3)),

    ("chrome", "Chrome", "METAL", metal, ("E3E5E6", 0.0)),
    ("chrome_satin", "Satin Chrome", "METAL", metal, ("CBCDCE", 0.22)),
    ("chrome_dark", "Dark Chrome", "METAL", metal, ("6E7277", 0.03)),
    ("aluminium_polished", "Polished Aluminium", "METAL", metal, ("EBECEC", 0.08)),
    ("aluminium_brushed", "Brushed Aluminium", "METAL", metal_brushed, ("D9DADB",)),
    ("aluminium_anodised", "Anodised Aluminium", "METAL", metal_blasted, ("9DA1A5", 0.34, 0.10, 0.22)),
    ("steel", "Steel", "METAL", metal_brushed, ("A9A6A2", 0.32, 0.10, 0.3)),
    ("copper", "Copper", "METAL", metal, ("F0A683", 0.12)),
    ("brake_disc", "Brake Disc", "METAL", metal_turned, ("9C9A98",)),
    ("gold", "Gold", "METAL", metal, ("FFD27A", 0.10)),
    ("titanium", "Titanium", "METAL", metal_blasted, ("8E857B", 0.28, 0.10, 0.2)),
    ("chrome_black", "Black Chrome", "METAL", metal, ("5E5E5E", 0.02)),
    ("wheel_cut", "Diamond Cut Wheel", "METAL", metal_cut, ("D6D7D9",)),

    ("glass_clear", "Clear Glass", "GLASS", glass, ("F6F9F7", 0.18)),
    ("glass_windscreen", "Windscreen", "GLASS", glass, ("E2EFE5", 0.25)),
    ("glass_tinted", "Tinted Glass", "GLASS", glass, ("8E9A94", 0.45)),
    ("glass_privacy", "Privacy Glass", "GLASS", glass, ("40464A", 0.75)),

    ("lamp_clear", "Lamp Clear Lens", "LAMP", glass, ("FAFBFB", 0.15, 0.05)),
    ("lamp_red", "Lamp Red Lens", "LAMP", glass, ("EE1218", 0.7, 0.05)),
    ("lamp_amber", "Lamp Amber Lens", "LAMP", glass, ("FF8A0C", 0.7, 0.05)),
    ("lamp_reflector", "Lamp Reflector", "LAMP", metal, ("F0F0F0", 0.02)),
    ("reflex_red", "Reflex Reflector Red", "LAMP", reflex, ("C41016",)),
    ("led_white", "LED White", "LAMP", light, ("F4F8FF", 5.0)),
    ("led_red", "LED Red", "LAMP", light, ("FF1408", 5.0)),
    ("led_amber", "LED Amber", "LAMP", light, ("FF7000", 1.8)),
    ("lamp_smoked", "Lamp Smoked Lens", "LAMP", glass, ("9A9B9F", 0.45, 0.05)),

    ("plastic_black", "Gloss Black Plastic", "PLASTIC", plastic, ("08080A", 0.03)),
    ("grained_black", "Grained Black Plastic", "PLASTIC", grained, ("1B1C1D",)),
    ("grained_grey", "Grained Grey Plastic", "PLASTIC", grained, ("6A6D70",)),
    ("tyre", "Tyre Rubber", "PLASTIC", rubber, ("1A1A1B",)),
    ("seal", "Rubber Seal", "PLASTIC", rubber, ("101011", 0.55, 0.05, 0.3, 0.01)),

    ("carbon_gloss", "Carbon Gloss", "CARBON", carbon, (True,)),
    ("carbon_matte", "Carbon Matte", "CARBON", carbon, (False,)),
    ("carbon_forged", "Forged Carbon", "CARBON", carbon_forged, ()),

    ("grille_honeycomb", "Honeycomb Grille", "GRILLE", grille, ("Honeycomb", "2C2D30", 0.0, 0.25, 1.0)),
    ("grille_expanded", "Expanded Metal Grille", "GRILLE", grille, ("Expanded Metal", "B4B6B8", 1.0, 0.3)),

    ("leather_black", "Leather Black", "INTERIOR", leather, ("1D1C1C",)),
    ("leather_tan", "Leather Tan", "INTERIOR", leather, ("8C4E26",)),
    ("leather_cream", "Leather Cream", "INTERIOR", leather, ("CDBFA6",)),
    ("suede_grey", "Suede Dark Grey", "INTERIOR", suede, ("45464A",)),
    ("fabric_grey", "Fabric Grey", "INTERIOR", fabric, ("3F4145", "7F8287")),
    ("wood_open", "Open Pore Wood", "INTERIOR", wood, ("8A5F3C", "43291A")),
    ("leather_perforated", "Perforated Leather", "INTERIOR", leather_perforated, ("1D1C1C",)),
    ("suede_black", "Suede Black", "INTERIOR", suede, ("17171A",)),
    ("piano_black", "Piano Black", "INTERIOR", lacquer, ("010102",)),
    ("carpet", "Carpet", "INTERIOR", carpet, ("3A3B3E",)),
    ("display_screen", "Display Screen", "INTERIOR", screen, ("D3DAE4", 0.7)),

    ("clay", "Modelling Clay", "STUDIO", clay, ("8F6A4C",)),
    ("neutral_grey", "Neutral Grey", "STUDIO", matte_solid, ("777777", 0.55, 0.3)),
    ("gloss_black", "Gloss Black", "STUDIO", paint_solid, ("020202",)),
    ("gloss_white", "Gloss White", "STUDIO", paint_solid, ("F4F4F4",)),
    ("zebra_stripes", "Zebra Stripes", "STUDIO", zebra_stripes, ("F2F2F2",)),
    ("silver_film", "Silver Film", "STUDIO", film, ("CFD1D3",)),
)

CATEGORIES = (("PAINT_SOLID", "Paint Solid"), ("PAINT_METALLIC", "Paint Metallic"), ("PAINT_PEARL", "Paint Pearl"), ("PAINT_MATTE", "Paint Matte and Satin"),
              ("PRIMER", "Primer"), ("METAL", "Metal"), ("GLASS", "Glass"), ("LAMP", "Lamps"), ("PLASTIC", "Plastic and Rubber"), ("CARBON", "Carbon"),
              ("GRILLE", "Grille"), ("INTERIOR", "Interior"), ("STUDIO", "Studio"))
# numbers of the categories in files and in the asset library's catalogues: a category keeps its number, a new one takes the next
CATEGORY_NUMBER = {c: i for i, c in enumerate(("PAINT_SOLID", "PAINT_METALLIC", "PAINT_PEARL", "PAINT_MATTE", "PRIMER", "METAL", "GLASS", "LAMP", "PLASTIC", "CARBON",
                                               "INTERIOR", "STUDIO", "FILE", "GRILLE"))}
BY_ID = {s[0]: s for s in SHADERS}
# more for the tooltip and the asset's description, where the name alone may mislead
NOTES = {
    "zebra_stripes": "a material that shows stripes of light in every render. It is not the diagnostic shade Zebra (Evaluate), which shows Alias' "
                     "stripes in the view only and is switched on for all surfaces",
    "grille_honeycomb": "with real openings; for a surface that stands for the grille's front face",
    "grille_expanded": "with real openings; for a surface that stands for the sheet",
    "display_screen": "the lit field follows the box round the object, with a dark frame",
    "wheel_cut": "the grooves run round the middle of the box round the object",
}
SHADER_KEY = "sc_shader"                # on a material: which of the library's it is


def make(data, idn, mm=1000.0):
    """The library's shader `idn` as a new material in `data`; mm: millimetres in one Blender unit."""
    _id, name, _cat, recipe, values = BY_ID[idn]
    mat = recipe(Maker(data, name, mm), *values)
    mat[SHADER_KEY] = idn
    return mat


def unit_nodes(data):
    """The nodes that hold the millimetres of a Blender unit (one in each copy of the Position group)."""
    return [g.nodes[UNIT_NODE] for g in data.node_groups if str(g.get(GROUP_KEY, "")).startswith("Position ") and UNIT_NODE in g.nodes
            and g.library is None]


def set_unit(data, mm):
    """Patterns in their real size for a scene of `mm` millimetres to a unit; True when something changed."""
    out = False
    for n in unit_nodes(data):
        if not math.isclose(n.outputs[0].default_value, mm, rel_tol=1e-5):
            n.outputs[0].default_value = mm
            out = True
    return out


def color_socket(mat):
    """The input that holds a library shader's colour (also in a copy of it), or None."""
    tree = getattr(mat, "node_tree", None)
    node, _s, name = str(mat.get("sc_shader_color", "")).partition("|")
    n = tree.nodes.get(node) if tree is not None and node else None
    return None if n is None else next((s for s in n.inputs if name in (s.identifier, s.name) and s.enabled and not s.is_linked), None)
