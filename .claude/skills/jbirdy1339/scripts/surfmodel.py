# SPDX-License-Identifier: GPL-3.0-or-later
"""Build NURBS models with the Surfcore Surfacing add-on from a script, and judge the result.

Works in the Blender the user has open (over the Blender MCP socket) and without a window (`pip install bpy`).
Lengths are millimetres everywhere in this module; the add-on and Blender get scene units.

    import surfmodel as sm
    top = sm.surface("top", 5, 4, cvs)                 # a one-span surface from its CVs
    wall = sm.tool("rail", [section, path], "wall")[0]
    edge = sm.fillet([top], [wall], 4, "edge", keep=[(top, p)], cut=[(wall, q)])
    print(sm.audit(sm.surfaces()).text)
    sm.render(sm.surfaces(), "/tmp/mouse")
"""
import itertools
import json
import math
import os
import sys

import bpy
import numpy as np

ADDON = "bl_ext.user_default.surfcore_surfacing"
SPOT = 0.02             # share of a joint: the curvature measure is a ratio and jumps where both sides are nearly flat
BROKEN = 2.0            # degrees: a fillet further off its neighbours than this has lost its way, not just its tolerance


class ToolError(RuntimeError):
    """A tool made nothing, or nothing that is right; the message says why."""


# ---- the add-on

def addon():
    """The add-on's root module; enabled first where it is not."""
    if ADDON not in sys.modules:
        import addon_utils
        addon_utils.enable(ADDON, default_set=False)
    if ADDON not in sys.modules:
        raise ToolError(f"{ADDON} did not load (see Blender's console; its platform list must have this system)")
    return sys.modules[ADDON]


def part(name):
    """A module of the add-on, e.g. part("surftools")."""
    addon()
    return sys.modules[f"{ADDON}.{name}"]


def core():
    """surfcore_py, the native NURBS core."""
    return addon().sc


def unit():
    """Scene units per millimetre."""
    return 0.001 / bpy.context.scene.unit_settings.scale_length


def _scaled(p):
    return tuple(float(c) * unit() for c in p)


def data(ob):
    """The surface as the core's tuple (degrees, knots, counts, CVs, weights), in world space and scene units."""
    return addon().surface_tuple(ob, True)


def is_surface(ob):
    return "sc_surface" in ob


def surfaces():
    """All surfaces in the view layer."""
    return [o for o in bpy.context.view_layer.objects if is_surface(o)]


# ---- making things

def curve(name, cvs, degree=None):
    """A curve from its CVs; one span unless `degree` is lower than the number of CVs less one."""
    crv = core().curve_from_cvs([_scaled(p) for p in cvs], degree or len(cvs) - 1, "uniform")
    return part("curveedit").new_curve(bpy.context, name, crv)


def surface(name, degree_u, degree_v, rows):
    """A one-span surface: `rows` has degree_u + 1 rows along U, each of degree_v + 1 CVs."""
    if len(rows) != degree_u + 1 or any(len(r) != degree_v + 1 for r in rows):
        raise ValueError(f"degree {degree_u} x {degree_v} needs {degree_u + 1} rows of {degree_v + 1} CVs")
    knots = lambda d: [0.0] * (d + 1) + [1.0] * (d + 1)
    s = (degree_u, degree_v, knots(degree_u), knots(degree_v), degree_u + 1, degree_v + 1,
         [_scaled(p) for r in rows for p in r], None)
    ob = addon().create_cage(name, s, [bpy.context.collection])
    addon().rebuild_display(ob)
    return ob


def pick(objects):
    """Pick the objects in this order, as clicks would (the add-on's tools read the order)."""
    st = part("surftools")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    st._pick_order[:] = [o.name for o in objects]
    st._pick_where.clear()
    bpy.context.view_layer.objects.active = objects[-1] if objects else None
    addon().remember_selection(bpy.context.view_layer)     # else the add-on's sync puts the old selection back


def tool(name, picked=(), label="", **options):
    """Run a tool of the add-on (surfcore.<name>) on the picked objects. Returns the surfaces it made.
    Length options are in scene units, as the tool has them: write 5 * unit() for 5 mm."""
    if picked:
        pick(list(picked))
    before = {o.name for o in bpy.data.objects}
    try:
        result = getattr(bpy.ops.surfcore, name)("EXEC_DEFAULT", **options)
    except RuntimeError as e:
        raise ToolError(f"{name}: {e}") from None
    bpy.context.view_layer.update()
    made = [o for o in bpy.data.objects if o.name not in before and is_surface(o)]
    if "FINISHED" not in result:
        raise ToolError(f"{name}: {result} (the reason is in Blender's console)")
    for i, o in enumerate(made):
        if label:
            o.name = label if len(made) == 1 else f"{label}_{i + 1}"
    return made


# ---- which part of a trimmed surface is there

def kept(ob, point):
    """True where the surface's point closest to `point` (mm) is not trimmed away."""
    s = data(ob)
    u, v, _d = core().surface_closest(s, _scaled(point))
    loops = part("diagnose").face_of(ob)[1]
    return not loops or bool(np.ravel(part("diagnose").inside(loops, np.array([[u, v]])))[0])


def _state(ob):
    return {key: ob[key] for key in ob.keys() if key.startswith("sc_")}


def _restore(ob, state):
    for key in [x for x in ob.keys() if x.startswith("sc_") and x not in state]:
        del ob[key]
    for key, value in state.items():
        ob[key] = value
    addon().rebuild_display(ob)


def fillet(side_a, side_b, radius, label, keep, cut=(), section="G2_CURVATURE", **options):
    """Surface Fillet between two sets of surfaces, on the side where the regions wanted stay.

    The tool chooses its side itself and may choose another when the radius changes. So all four sides are tried; the ones
    that keep every point of `keep` and trim every point of `cut` ([(surface, (x, y, z) in mm)]) count: the first that meets
    its neighbours within BROKEN degrees, else the best. Raises ToolError, with the inputs as they were, when there is none."""
    if not keep:
        raise ValueError("name at least one point to keep: the fillet's side cannot be judged without")
    inputs = [*side_a, *side_b]
    states = {o: _state(o) for o in inputs}
    names = lambda obs: json.dumps([o.name for o in obs])
    several = len(inputs) > 2
    opts = dict(section=section, specify="RADIUS", radius=radius * unit(), **options)
    if several:
        opts.update(set_a=names(side_a), set_b=names(side_b))

    def build(flips):
        return tool("surface_fillet", inputs if not several else [side_a[0]], label, flip_a=flips[0], flip_b=flips[1], **opts)

    def undo(made):
        for o in made:
            bpy.data.objects.remove(o)
        for o, s in states.items():
            _restore(o, s)

    good, why = [], []
    for flips in itertools.product((False, True), repeat=2):
        made = []
        try:
            made = build(flips)
        except ToolError as e:
            undo(made)
            why.append(f"{flips}: {e}")
            continue
        wrong = [f"{o.name} {p} gone" for o, p in keep if not kept(o, p)] + [f"{o.name} {p} left" for o, p in cut if kept(o, p)]
        if wrong:
            why.append(f"{flips}: {', '.join(wrong[:3])}")
        else:
            new = {o.name for o in made}
            err = max((j.tangent for j in joints([*inputs, *made]) if new & {j.a, j.b}), default=180.0)
            if err < BROKEN:
                return made
            good.append((err, flips))
        undo(made)
    if not good:
        raise ToolError(f"fillet {label}: no side keeps the regions wanted; " + "; ".join(why))
    return build(min(good)[1])


# ---- measuring

class Joint:
    """Where two surfaces meet: largest gap between the surfaces (mm), tangent angle (degrees), curvature difference (0 .. 1,
    Alias' measure) and its share of samples above the tolerance. `trim`: how far the trimmed edge, a polyline in the
    add-on, runs beside the other surface's edge (mm; None where nothing is trimmed)."""

    def __init__(self, a, b, rows, curvature_tolerance, trim=None):
        self.a, self.b, self.samples, self.trim = a, b, len(rows), trim
        self.gap = max(r[2] for r in rows) / unit()
        self.tangent = max(r[3] for r in rows)
        curv = np.array([r[6] for r in rows])
        self.curvature = float(curv.max())
        self.curvature_median = float(np.median(curv))
        self.curvature_over = float((curv > curvature_tolerance).mean())
        self.worst_at = tuple(round(c / unit(), 2) for c in rows[int(np.argmax([r[3] for r in rows]))][0])


def _on_it(rows, y, x, faces, tol):
    """The samples of x's edge that belong to surface y: without those past y's own end that lie on another surface within
    the position tolerance (an edge along several surfaces need not change over exactly where they do)."""
    s = faces[y][0]
    far = [i for i, r in enumerate(rows) if r[2] > tol]
    drop = set()
    for i in far:
        p = rows[i][0]
        u, v, _d = core().surface_closest(s, tuple(p))
        ends = [(q - k[0]) / (k[-1] - k[0]) for q, k in ((u, s[2]), (v, s[3]))]
        if any(e < 1e-6 or e > 1 - 1e-6 for e in ends) and any(
                core().surface_closest(f[0], tuple(p))[2] <= tol for n, f in faces.items() if n not in (x, y)):
            drop.add(i)
    return [r for i, r in enumerate(rows) if i not in drop] or rows


def joints(objects, near=0.05, per_span=12):
    """All joints between the surfaces; edges further apart than `near` (mm) do not count as meeting.

    Measured along a natural edge onto the other surface as it is untrimmed where there is one (a fillet's contact line on
    a wall), else along the trimmed edges: the trim's own polyline would count as a gap."""
    dg = part("diagnose")
    tol, tol_gap = bpy.context.scene.surfcore_tol_curv / 100.0, bpy.context.scene.surfcore_tol_position
    faces = {o.name: dg.face_of(o) for o in objects}
    edges = {n: dg.boundary_uv(*f, "SPAN", per_span) for n, f in faces.items()}

    def meet(x, y, trimmed):
        other = faces[y] if trimmed else (faces[y][0], [])
        runs = [run for uv in edges[x] for run in dg.match_runs(faces[x][0], uv, other, near * unit()) if len(run) >= 4]
        size = [float(np.linalg.norm(np.diff([r[0] for r in run], axis=0), axis=1).sum()) for run in runs]
        # an edge that starts at the joint and runs away from it is near it for a moment: no part of the joint
        return [r for run, n in zip(runs, size) if n >= 0.2 * max(size) for r in run]
    out = []
    for a, b in itertools.combinations(faces, 2):
        both = {x: meet(x, y, True) for x, y in ((a, b), (b, a))}
        best = max(both.values(), key=len)
        if not best:
            continue
        natural = [x for x in (a, b) if not faces[x][1] and faces[b if x == a else a][1] and len(both[x]) * 2 >= len(edges[x][0])]
        trim = None
        if natural:
            x = max(natural, key=lambda n: len(both[n]))
            trim = max(r[2] for r in both[x]) / unit()
            best = _on_it(meet(x, b if x == a else a, False), b if x == a else a, x, faces, tol_gap)
        out.append(Joint(a, b, best, tol, trim))
    return out


def open_edges(objects, near=0.05, per_span=12):
    """The share of each surface's boundary that no other surface meets, and a point in the middle of it:
    {name: (share, (x, y, z))}. A closed body has none except where it is meant to be open."""
    dg, sc = part("diagnose"), core()
    faces = {o.name: dg.face_of(o) for o in objects}
    out = {}
    for n, (s, loops) in faces.items():
        uv = np.concatenate(dg.boundary_uv(s, loops, "LENGTH", per_span))
        pts = sc.surface_eval(s, [tuple(map(float, q)) for q in uv])[0]
        free = np.ones(len(pts), bool)
        for m, (t, lt) in faces.items():
            if m != n:
                d = np.array([r[3] for r in sc.face_closest_many(t, [[tuple(map(float, q)) for q in lp] for lp in lt or []], pts)])
                free &= d > near * unit()
        if free.any():
            i = np.nonzero(free)[0]
            out[n] = (float(free.mean()), tuple(round(c / unit(), 2) for c in pts[i[len(i) // 2]]))
    return out


def structure(ob):
    """(degree U, degree V, spans U, spans V)."""
    s = data(ob)
    return s[0], s[1], len(set(np.round(s[2], 9))) - 1, len(set(np.round(s[3], 9))) - 1


class Audit:
    def __init__(self):
        self.lines, self.failures = [], []

    @property
    def ok(self):
        return not self.failures

    @property
    def text(self):
        head = "PASS" if self.ok else f"FAIL ({len(self.failures)})"
        return "\n".join([head, *("  ! " + f for f in self.failures), *self.lines])


def audit(objects, gap=None, tangent=None, curvature=None, max_spans=8, g1_only=()):
    """Every joint and every surface's structure against tolerances: gap in mm, tangent in degrees, curvature as a
    fraction (default: the scene's tolerances, which are Alias' defaults). Joints with a surface named in `g1_only` need no
    curvature continuity; a curvature over tolerance on at most SPOT of a joint is a place to look at, no failure. Reads the
    scene, changes nothing."""
    sn = bpy.context.scene
    gap = sn.surfcore_tol_position / unit() if gap is None else gap
    tangent = sn.surfcore_tol_angle if tangent is None else tangent
    curvature = sn.surfcore_tol_curv / 100.0 if curvature is None else curvature
    rep = Audit()
    rep.lines.append(f"tolerances: gap {gap:g} mm, tangent {tangent:g} deg, curvature {curvature:.0%}, {max_spans} spans")
    for o in objects:
        du, dv, su, sv = structure(o)
        rep.lines.append(f"  {o.name:14} degree {du} x {dv}, spans {su} x {sv}")
        if max(su, sv) > max_spans:
            rep.failures.append(f"{o.name}: {su} x {sv} spans")
    for j in joints(objects):
        rep.lines.append(f"  {j.a:>14} | {j.b:<14} gap {j.gap:.4f}  tangent {j.tangent:.3f}  curvature max {j.curvature:.1%}"
                         f" median {j.curvature_median:.1%}" + (f"  trim {j.trim:.4f}" if j.trim is not None else ""))
        where = f"{j.a} | {j.b} at {j.worst_at}"
        if j.gap > gap:
            rep.failures.append(f"{where}: gap {j.gap:.4f} mm")
        if j.tangent > tangent:
            rep.failures.append(f"{where}: tangent {j.tangent:.3f} deg")
        if j.curvature > curvature and not {j.a, j.b} & set(g1_only):
            text = f"{j.a} | {j.b}: curvature {j.curvature:.1%} (over tolerance on {j.curvature_over:.1%} of it)"
            if j.curvature_over > SPOT:
                rep.failures.append(text)
            else:
                rep.lines.append("  ? look here: " + text)
    return rep


def tightest_radius(ob, n=31):
    """The smallest radius of curvature on the whole untrimmed surface, mm."""
    s = data(ob)
    uv = [(float(u), float(v)) for u in np.linspace(s[2][0], s[2][-1], n) for v in np.linspace(s[3][0], s[3][-1], n)]
    most = max(max(map(abs, core().surface_curvature(s, uv, kind))) for kind in ("PMAX", "PMIN"))
    return math.inf if most == 0 else 1.0 / most / unit()


# ---- looking

VIEWS = {"rear": (-0.9, -1.2, 0.9), "front": (1.1, -1.0, 0.9), "top": (0.0, -0.01, 1.0), "side": (0.0, -1.0, 0.12)}


def _materials():
    out = {}
    m = bpy.data.materials.new("sm_shaded")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.30, 0.32, 0.35, 1)
    b.inputs["Roughness"].default_value = 0.3
    out["shaded"] = m
    m = bpy.data.materials.new("sm_zebra")                    # stripes by the height of the reflected ray
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    new = t.nodes.new
    coord, split, wave, ramp, emit, end = (new("ShaderNode" + x) for x in ("TexCoord", "SeparateXYZ", "Math", "ValToRGB", "Emission",
                                                                          "OutputMaterial"))
    freq, half = new("ShaderNodeMath"), new("ShaderNodeMath")
    freq.operation, freq.inputs[1].default_value = "MULTIPLY", 34.0
    wave.operation = "SINE"
    half.operation, half.inputs[1].default_value, half.inputs[2].default_value = "MULTIPLY_ADD", 0.5, 0.5
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.47, 0.53
    for a, b in ((coord.outputs["Reflection"], split.inputs[0]), (split.outputs["Z"], freq.inputs[0]), (freq.outputs[0], wave.inputs[0]),
                 (wave.outputs[0], half.inputs[0]), (half.outputs[0], ramp.inputs[0]), (ramp.outputs[0], emit.inputs[0]),
                 (emit.outputs[0], end.inputs[0])):
        t.links.new(a, b)
    out["zebra"] = m
    return out


def render(objects, path, views=("rear", "front"), kinds=("shaded", "zebra"), size=(1000, 660), samples=24):
    """Pictures of the surfaces, <path>_<view>_<kind>.png; returns the file names. Rendered in a scene of its own from
    copies of the display meshes, so the model's scene stays as it is."""
    import mathutils
    V = mathutils.Vector
    scene = bpy.data.scenes.new("sm_render")
    mats, copies, made = _materials(), [], []

    def add(name, block, at=(0, 0, 0), look=None):
        o = bpy.data.objects.new(name, block)
        o.location = at
        if look is not None:
            o.rotation_euler = V(look).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(o)
        made.append(o)
        return o
    files = []
    try:
        pts = []
        for ob in objects:
            shown = addon().display_child(ob)
            me = bpy.data.meshes.new_from_object(shown)
            o = add("sm_" + ob.name, me)
            o.matrix_world = shown.matrix_world
            copies.append(o)
            pts += [shown.matrix_world @ v.co for v in me.vertices]
        P = np.array(pts)
        mid, reach = V((P.min(axis=0) + P.max(axis=0)) / 2), float(np.linalg.norm(np.ptp(P, axis=0)))
        for d, e in (((-0.2, -0.3, 0.5), 60.0), ((0.4, 0.2, 0.4), 30.0), ((0.0, 0.5, 0.2), 20.0)):
            light = bpy.data.lights.new("sm_light", "AREA")
            light.energy, light.size = e * reach ** 2, 2.0 * reach
            at = mid + V(d).normalized() * reach * 4
            add("sm_light", light, at, mid - at)
        cam = bpy.data.cameras.new("sm_camera")
        cam.type, cam.ortho_scale, cam.clip_start, cam.clip_end = "ORTHO", reach * 1.05, reach * 0.01, reach * 10
        camera = add("sm_camera", cam)
        scene.camera = camera
        scene.world = bpy.data.worlds.new("sm_world")
        scene.world.use_nodes = True
        bg = scene.world.node_tree.nodes["Background"]
        bg.inputs[0].default_value, bg.inputs[1].default_value = (0.8, 0.84, 0.9, 1), 0.6
        scene.render.engine = "CYCLES"
        scene.cycles.samples, scene.cycles.use_denoising = samples, False
        scene.render.resolution_x, scene.render.resolution_y = size
        scene.view_settings.view_transform = "Standard"
        for view in views:
            d = V(VIEWS[view] if isinstance(view, str) else view).normalized()
            camera.location = mid + d * reach * 3
            camera.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
            for kind in kinds:
                for o in copies:
                    o.data.materials.clear()
                    o.data.materials.append(mats[kind])
                tag = view if isinstance(view, str) else "view" + str(views.index(view))
                scene.render.filepath = f"{path}_{tag}_{kind}.png"
                bpy.ops.render.render(write_still=True, scene=scene.name)
                files.append(scene.render.filepath)
    finally:
        blocks = [(o, o.data) for o in made]
        world = scene.world
        for o, block in blocks:
            bpy.data.objects.remove(o)
            {"MESH": bpy.data.meshes, "LIGHT": bpy.data.lights, "CAMERA": bpy.data.cameras}[block.id_type if block.id_type in
                                                                                            ("MESH", "CAMERA") else "LIGHT"].remove(block)
        bpy.data.scenes.remove(scene)
        for m in mats.values():
            bpy.data.materials.remove(m)
        if world is not None:
            bpy.data.worlds.remove(world)
    return files


# ---- handing over

def export_step(path, objects=None):
    """Write the surfaces (default: all) as STEP and read the file back. The tool writes only what is picked."""
    objects = list(objects or surfaces())
    pick(objects)
    bpy.ops.surfcore.export_step("EXEC_DEFAULT", filepath=os.path.abspath(path))
    n = len(core().read_step(os.path.abspath(path))[0])
    if n != len(objects):
        raise ToolError(f"export_step: {n} surfaces in the file, {len(objects)} picked")
    return n
