# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts of dev/stress_parts.py (run from it, with its helpers). A part is a function (p, state) with `states` and `first` (the first
curves of a state: {label: points in mm})."""


def _states(first, states=("start", "small", "large"), axis="Z", far=None, **middle):
    """first(state): the first curves; middle: {step: options} for Query Edit of that step; axis: the
    direction the part's trims and drafts run along (it stays where it is in space when the part is turned: the part is turned about it;
    "": a part with a mirrored half, moved along the mirror plane Y only); far: {what: (curves, the way they are moved)} for `broken`."""
    def deco(fn):
        fn.first, fn.states, fn.axis, fn.far, fn.middle = first, list(states), axis, far or {}, middle
        return fn
    return deco


HOW = {"start": 0.0, "small": 0.02, "large": 1.0}


# --------------------------------------------------------------------------- a door outer panel
def _door(s):
    h, out = HOW[s], {}
    for i, x in enumerate((0, 300, 600, 900)):
        b = 60 * (1 - ((x - 450) / 700) ** 2) + 18 * h * math.sin(x / 200)          # the character line: out and up and down
        z = 400 + 12 * math.sin(x / 300) + 15 * h * (x / 900) ** 2
        out[f"up{i}"] = [(x, b, z), (x, b - 12, z + 100), (x, b - 45, z + 210), (x, b - 110 - 10 * h, 740)]
        out[f"lo{i}"] = [(x, b, z), (x, b - 28, z - 90), (x, b - 38, z - 230), (x, b - 70 + 8 * h, -30)]
    return out


def _ring(x0, x1, z0, z1, r, y):
    """A closed shut line with round corners, drawn beside the panel (degree 3, its ends meet)."""
    P = []
    for cx, cz, a0 in ((x1 - r, z1 - r, 0), (x0 + r, z1 - r, 90), (x0 + r, z0 + r, 180), (x1 - r, z0 + r, 270)):
        P += [(cx + r * math.cos(math.radians(a0 + t)), y, cz + r * math.sin(math.radians(a0 + t))) for t in (0, 30, 60, 90)]
    return P + P[:1]


def _door_first(s):
    return {**_door(s), "shut": _ring(60, 840 + 15 * HOW[s], 50, 680, 60, 300)}


@part
@_states(_door_first, axis="Y", far={"the lower panel 90 mm away": ([f"lo{i}" for i in range(4)], (0, -90, -90)), "the shut line beside the door": (["shut"], (3000, 0, 0)), "the shut line half off": (["shut"], (500, 0, 0))},
         line=dict(center_radius=15 * k))
def door(p, s):
    for n, pts in _door_first(s).items():
        p.curve(n, pts)
    p.step("upper", "skin", [f"up{i}" for i in range(4)], multiple=False, want=1)
    p.step("lower", "skin", [f"lo{i}" for i in range(4)], multiple=False, want=1)
    p.step("line", "surface_fillet", ["upper", "lower"], section="G2_CURVATURE", center_radius=12 * k, want=1)
    p.trim("upper", ["shut"], (450, 20, 550), vector="Y")
    p.trim("lower", ["shut"], (450, 20, 200), vector="Y")
    p.trim("line", ["shut"], (450, 58, 412), vector="Y")
    p.offset("inner", ["upper", "line", "lower"], 3, (0, -1, 0))


# --------------------------------------------------------------------------- a bonnet: half of it built, a power dome, the shut line, the B-side, mirrored
def _bonnet(s):
    h, out = HOW[s], {}
    for i, x in enumerate((0, 370, 740, 1100)):
        z = 60 * math.sin(x / 700) + 25 * h * math.sin(x / 350)
        out[f"b{i}"] = [(x, 0, z), (x, 210, z), (x, 440, z - 18 - 8 * h), (x, 690, z - 95)]
        d = 30 + 8 * h * math.sin(x / 300)
        out[f"d{i}"] = [(x, 0, z + d), (x, 100 + 12 * h, z + d), (x, 170, z + d - 5), (x, 260 - x / 20, z - 50)]
    out["shut"] = [(60, -60, 300), (55, 200, 300), (70, 520, 300), (160, 640, 300), (520, 640 - 20 * h, 300), (930, 600, 300), (1040, 480, 300),
                   (1045, 200, 300), (1040, -60, 300)]
    return out


@part
@_states(_bonnet, axis="", far={"the dome 300 mm up": ([f"d{i}" for i in range(4)], (0, 0, 300)), "the shut line beside it": (["shut"], (0, 2500, 0))},
         fillet=dict(center_radius=26 * k))
def bonnet(p, s):
    for n, pts in _bonnet(s).items():
        p.curve(n, pts)
    p.step("base", "skin", [f"b{i}" for i in range(4)], multiple=False, want=1)
    p.step("dome", "skin", [f"d{i}" for i in range(4)], multiple=False, want=1)
    p.step("fillet", "surface_fillet", ["base", "dome"], section="G2_CURVATURE", center_radius=20 * k, want=1)
    p.trim("base", ["shut"], (500, 450, 60))
    p.trim("dome", ["shut"], (500, 50, 120))
    p.trim("fillet", ["shut"], (500, 215, 80))
    p.offset("inner", ["base", "fillet", "dome"], 4, (0, 0, -1))
    p.step("other", "mirror", ["base", "fillet", "dome", "inner", "inner.1", "inner.2"], plane="Y", want=6)


# --------------------------------------------------------------------------- a wheel arch: body side, arch cut by a fillet flange, draft, a corner of three fillets
def _arch(s):
    h, out = HOW[s], {}
    for i, x in enumerate((-600, -200, 200, 600)):
        out[f"s{i}"] = [(x, 0 + 10 * h * math.cos(x / 300), 0), (x, 14, 220), (x, 10 + 6 * h, 480), (x, -35, 760)]
    r = 330 + 14 * h
    out["arch"] = [(r * math.cos(math.radians(a)), 200, 40 + r * math.sin(math.radians(a))) for a in range(-12, 193, 12)]
    return out


@part
@_states(_arch, axis="Y", far={"the arch off the side": (["arch"], (0, 0, 2000)), "the arch over its edge": (["arch"], (420, 0, 0))},
         lip=dict(radius=10 * k))
def arch(p, s):
    for n, pts in _arch(s).items():
        p.curve(n, pts)
    p.step("side", "skin", [f"s{i}" for i in range(4)], multiple=False, want=1)
    p.step("line", "project", ["side", "arch"], direction="Y")
    p.step("lip", "fillet_flange", ["line"], radius=8 * k, length=22 * k)
    p.trim("side", ["line"], (0, 12, 600), vector="Y")
    p.step("liner", "draft", ["arch"], pull="Y", angle=3.0, length=120 * k)
    p.step("inner", "object_offset", ["side"], distance=1.5 * k)


# --------------------------------------------------------------------------- a moulded housing: floor, drafted walls, bosses, set fillets, a shell
def _housing(s):
    h = HOW[s]
    a, b, r = 160 + 20 * h, 100 - 10 * h, 25 + 5 * h
    c = 0.5522847498 * r
    out = {"w0": [(-a + r, -b, 0), (0, -b, 0), (0, -b, 0), (a - r, -b, 0)], "w2": [(a, -b + r, 0), (a, 0, 0), (a, 0, 0), (a, b - r, 0)]}
    for i, y in ((0, -b), (4, b)):
        x = [(-a + r) + (2 * a - 2 * r) * t / 3 for t in range(4)]
        out[f"w{i}"] = [(q, y, 0) for q in (x if i == 0 else x[::-1])]
    y = [(-b + r) + (2 * b - 2 * r) * t / 3 for t in range(4)]
    out["w2"], out["w6"] = [(a, q, 0) for q in y], [(-a, q, 0) for q in y[::-1]]
    out["w1"] = [(a - r, -b, 0), (a - r + c, -b, 0), (a, -b + r - c, 0), (a, -b + r, 0)]
    out["w3"] = [(a, b - r, 0), (a, b - r + c, 0), (a - r + c, b, 0), (a - r, b, 0)]
    out["w5"] = [(-a + r, b, 0), (-a + r - c, b, 0), (-a, b - r + c, 0), (-a, b - r, 0)]
    out["w7"] = [(-a, -b + r, 0), (-a, -b + r - c, 0), (-a + r - c, -b, 0), (-a + r, -b, 0)]
    return {n: out[n] for n in sorted(out)}


def _plane(x0, x1, y0, y1, z):
    return (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, [(x, y, z) for x in (x0, x1) for y in (y0, y1)], None)


@part
@_states(_housing, foot=dict(radius=8 * k))
def housing(p, s):
    for n, pts in _housing(s).items():
        p.curve(n, pts)
    p.surface("floor", _plane(-260, 260, -200, 200, 8))
    p.step("wall", "draft", [f"w{i}" for i in range(8)], pull="Z", angle=2.0, length=60 * k, want=8)
    walls = ["wall"] + [f"wall.{i}" for i in range(1, 8)]
    p.step("foot", "surface_fillet", [], set_a=json.dumps([p.names["floor"]]), set_b=json.dumps([p.names[w] for w in walls]), section="G1_CIRCULAR", radius=6 * k)


# --------------------------------------------------------------------------- a grille: a frame with openings, their walls and fillets; its planshape changed by FDesign
def _grille(s):
    h, out = HOW[s], {}
    for i, x in enumerate((-10, 200, 400, 610)):
        out[f"f{i}"] = [(x, -10, -30 * (x / 300 - 1) ** 2), (x, 60, 4 - 30 * (x / 300 - 1) ** 2), (x, 140, 4 + 6 * h - 30 * (x / 300 - 1) ** 2),
                        (x, 210, -30 * (x / 300 - 1) ** 2)]
        out[f"r{i}"] = [(x, y, 0) for y in (-20, 60, 140, 220)]
        b = 40 * (x / 300 - 1) ** 2 * (1 + 0.5 * h)
        out[f"m{i}"] = [(x * (1 + 0.05 * h), -20 + 0.6 * b, -b), (x, 60 + 0.3 * b, -b), (x, 140 - 0.2 * b, -b), (x, 220 - b, -b)]
    for i in range(2):                                          # round openings, periodic curves
        x, y = 200 + 200 * i + 8 * h * i, 100 + 12 * h * (1 - i)
        out[f"o{i}"] = sc.circle_periodic((x, y, 40), (x + 32, y, 40), (0, 0, 1), 3, 12)
    return out


@part
@_states(_grille, far={"an opening beside the frame": (["o0"], (0, 900, 0))},
         fil0=dict(radius=3 * k))
def grille(p, s):
    for n, pts in _grille(s).items():
        p.curve(n, pts)
    p.step("frame", "skin", [f"f{i}" for i in range(4)], multiple=False, want=1)
    p.step("ref", "skin", [f"r{i}" for i in range(4)], multiple=False, want=1)
    p.step("mod", "skin", [f"m{i}" for i in range(4)], multiple=False, want=1)
    for i in range(2):
        p.step(f"wall{i}", "draft", [f"o{i}"], pull="Z", angle=3.0, length=-70 * k, want=1)
        p.step(f"fil{i}", "surface_fillet", ["frame", f"wall{i}"], section="G1_CIRCULAR", radius=2.5 * k, want=1)
    made = ["frame"] + [f"{n}{i}" for i in range(2) for n in ("wall", "fil")]
    p.step("new", "fdesign", [], objects=json.dumps([p.names[n] for n in made]), pairs=json.dumps([[p.names["ref"], p.names["mod"]]]), duplicate=True, want=5)


# --------------------------------------------------------------------------- a tail lamp corner: floor, a wall on two rails, a skinned wall, three fillets, a ball corner, the B-side
def _corner(s):
    h, out = HOW[s], {}
    for i, x in enumerate((0, 90, 180, 280)):
        z = 6 * math.sin(x / 90) * (1 + h)
        out[f"f{i}"] = [(x, 0, z), (x, 75, z + 5), (x, 150, z + 4 * h), (x, 230, z - 3)]
    rail = lambda y, z: [(-10, y, z), (90, y + 6 + 4 * h, z), (190, y + 5, z + 3), (290, y - 6, z)]
    out["ra"], out["rb"] = rail(188 - 6 * h, -40), rail(200 - 6 * h, 110)
    out["gen"] = [(-10, 188 - 6 * h, -40), (-10, 192 - 6 * h, 10), (-10, 199 - 6 * h, 60), (-10, 200 - 6 * h, 110)]
    for i, y in enumerate((-10, 70, 150, 235)):
        x = 240 + 8 * math.sin(y / 80) + 6 * h
        out[f"b{i}"] = [(x, y, -40), (x + 3, y, 10), (x + 9, y, 60), (x + 10 + 3 * h, y, 110)]
    return out


@part
@_states(_corner, far={"a wall off the floor": ([f"b{i}" for i in range(4)], (400, 0, 0)), "the floor below the walls": ([f"f{i}" for i in range(4)], (0, 0, -300))},
         fab=dict(radius=9 * k))
def corner(p, s):
    for n, pts in _corner(s).items():
        p.curve(n, pts)
    p.step("floor", "skin", [f"f{i}" for i in range(4)], multiple=False, want=1)
    p.step("wa", "rail", ["gen", "ra", "rb"], want=1)
    p.step("wb", "skin", [f"b{i}" for i in range(4)], multiple=False, want=1)
    for n, a, b in (("fla", "floor", "wa"), ("flb", "floor", "wb"), ("fab", "wa", "wb")):
        p.step(n, "surface_fillet", [a, b], section="G1_CIRCULAR", radius=8 * k, want=1)
    p.step("ball", "ball_corner", ["fla", "fab", "flb", "floor"], want=1)
    p.offset("inner", ["floor", "fla", "ball"], 2, (0, 0, -1))


# --------------------------------------------------------------------------- a bumper skin: a shut line with a panel gap, a tube flange, an intersection curve, a mirrored half
def _bumper(s):
    h, out = HOW[s], {}
    for i, y in enumerate((0, 180, 360, 540)):
        x = 90 * (y / 540) ** 2 * (1 + 0.4 * h)
        out[f"s{i}"] = [(x + 25, y, 0), (x - 4 - 6 * h, y, 90), (x + 2, y, 190), (x + 40, y, 280)]
    out["gap"] = [(-200, 300 + 20 * h, -40), (-200, 310, 90), (-200, 290, 190), (-200, 300, 320)]
    out["tube"] = [(-200, 60 + 60 * math.cos(math.radians(a)) + 40, 140 + 45 * math.sin(math.radians(a)) + 10 * h) for a in range(0, 151, 30)]
    return out


@part
@_states(_bumper, axis="", far={"the shut line off the skin": (["gap"], (0, 900, 0)), "the tube's line half off": (["tube"], (0, -110, 0))},
         pg=dict(gap=6 * k))
def bumper(p, s):
    for n, pts in _bumper(s).items():
        p.curve(n, pts)
    p.step("skin", "skin", [f"s{i}" for i in range(4)], multiple=False, want=1)
    p.step("shut", "project", ["skin", "gap"], direction="X", want=1)
    p.step("line", "project", ["skin", "tube"], direction="X", want=1)
    p.step("lip", "tube_flange", ["line", "skin"], radius=5 * k, length=8 * k)
    p.step("pg", "panel_gap", ["shut"], gap=4 * k, center_radius=2 * k, length=9 * k)
    p.offset("inner", ["skin"], 2.5, (1, 0, 0))
    p.step("half", "mirror", ["skin", "inner"] + [n for n in p.names if n.split(".")[0] == "pg" and "sc_surface" in p[n]], plane="Y")
