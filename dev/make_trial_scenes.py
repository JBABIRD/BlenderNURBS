# SPDX-License-Identifier: GPL-3.0-or-later
"""Small scenes to try the tools that have no counterpart in Alias, one .blend each, with the steps written beside the part:
TRIAL_OUT=folder python dev/run_checks.py --events dev/make_trial_scenes.py (also a picture of each)."""
import json
import math
import os

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion
    ce, se = (sys.modules[M + "." + n] for n in ("curveedit", "surfedit"))
    sc = root.sc
    out = os.environ["TRIAL_OUT"]
    os.makedirs(out, exist_ok=True)
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    area.spaces.active.clip_start = 0.001
    rv = area.spaces.active.region_3d
    k = 0.001 / bpy.context.scene.unit_settings.scale_length

    def clear():
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.ops.outliner.orphans_purge(do_recursive=True)

    def view(at, dist, turn=(0.86, 0.42, 0.13, 0.26)):
        rv.view_perspective, rv.view_rotation = 'PERSP', Quaternion(turn).normalized()
        rv.view_location, rv.view_distance = tuple(x * k for x in at), dist * k

    def cage(name, g, loops=None):
        ob = root.create_cage(name, (*g[:6], [tuple(float(x) for x in p) for p in g[6]], g[7]), [bpy.context.scene.collection])
        if loops:
            ob["sc_trim"] = json.dumps({"loops": loops})
        root.rebuild_display(ob)
        return ob

    def patch(f, n=5):
        """A degree 5 patch through f(a, b), 0 .. 1, in mm."""
        g = [i / n for i in range(n + 1)]
        B = np.linalg.inv(np.array([[math.comb(n, j) * t ** j * (1 - t) ** (n - j) for j in range(n + 1)] for t in g]))
        X = np.einsum('ia,jb,abc->ijc', B, B, np.array([[f(a, b) for b in g] for a in g])) * k
        kn = [0.0] * (n + 1) + [1.0] * (n + 1)
        return (n, n, kn, kn, n + 1, n + 1, [tuple(q) for q in X.reshape(-1, 3)], None)

    def plane(o, a, b):
        o, a, b = (np.array(q, float) * k for q in (o, a, b))
        return (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, [tuple(q) for q in (o, o + b, o + a, o + a + b)], None)

    def note(lines, *_):
        told[:] = lines

    def write():
        """The steps, facing the viewer in the upper left corner of the view."""
        vm = sys.modules[M + ".viewmath"]
        cu = bpy.data.curves.new("How to try it", 'FONT')
        cu.body, cu.space_line = "\n".join(told), 1.2
        at = vm.region_2d_to_location_3d(region, rv, (60 * ui, region.height - 118 * ui), rv.view_location)
        right = vm.region_2d_to_location_3d(region, rv, (61 * ui, region.height - 118 * ui), rv.view_location)
        cu.size = (right - at).length * 19
        ob = bpy.data.objects.new("How to try it", cu)
        ob.location, ob.hide_select, ob.hide_render = at, True, True
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = rv.view_rotation
        bpy.context.scene.collection.objects.link(ob)
    told, ui = [], bpy.context.preferences.system.ui_scale

    def save(name, picked=()):
        for o in bpy.context.view_layer.objects:
            o.select_set(o in picked)
        bpy.context.view_layer.objects.active = picked[0] if picked else None
        root.remember_selection(bpy.context.view_layer)
        yield 0.5
        write()
        yield 0.5
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=os.path.join(out, name + ".png"))
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, name + ".blend"), copy=True)
        print("saved", name, len(bpy.data.objects))
        yield 0.2

    # a bracket: three surfaces and an edge curve that moves with them
    def bracket():
        top = cage("bracket top", patch(lambda a, b: (120 * a, 70 * b, 6 * math.sin(math.pi * a) * math.sin(math.pi * b))))
        cage("bracket side", plane((0, 0, 0), (120, 0, 0), (0, 0, -30)))
        cage("bracket back", plane((0, 0, 0), (0, 70, 0), (0, 0, -30)))
        return top

    clear()
    bracket()
    cage("target wall", plane((220, -60, -40), (90, 170, 30), (-25, 0, 150)))
    note(["2 Planes (Transform)", "1  pick the three bracket surfaces, start 2 Planes", "2  click the bracket's side", "3  click the target wall",
          "The bracket lies on the wall; Flip and Offset are in the options."], (0, -45, -40), 9)
    view((140, 25, 10), 360)
    yield from save("1_two_planes")

    clear()
    bracket()
    a = math.radians(24)
    turn = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    for i, p in enumerate(((0, 0, 0), (120, 0, 0), (120, 70, 0), (0, 70, 0))):
        q = turn @ (np.array(p, float) * 1.1) + (200, 30, 25)
        q = q + ((0, 0, 0), (1.5, 0, 0), (0, -1.0, 0), (0, 0, 0))[i]
        for d in ((8, 0, 0), (0, 8, 0), (0, 0, 8)):
            d = np.array(d, float)
            ce.new_curve(bpy.context, f"target {i + 1}", (1, [0.0, 0.0, 1.0, 1.0], [tuple((q - d) * k), tuple((q + d) * k)], None))
        cage(f"mark {i + 1}", plane(q, (6, 0, 0), (0, 6, 0)))
    note(["Adjust (Transform)", "1  pick the three bracket surfaces, start Adjust", "2  Ctrl+click a corner of the bracket's top, then Ctrl+click the corner of its small mark",
          "3  the same for the other corners, then Enter", "Rotate / Scale in the options: the marks are 10 % larger and not quite exact, what is left is shown."], (0, -45, -40), 9)
    view((170, 55, 0), 400)
    yield from save("2_adjust")

    clear()
    S = patch(lambda a, b: (100 * a + 8 * b * b, 180 * b - 6 * a * b, 25 * a * (1 - a) + 10 * math.sin(2.2 * b + 0.5) * (1 + 0.4 * a)))
    p, r = sc.surface_split(S, "V", 0.35)
    q, r = sc.surface_split(r, "V", 0.65)
    for n, g in (("left", p), ("middle", se.reverse_v(q)), ("right", se.swap_uv(r))):
        cage(n, g)
    ce.new_curve(bpy.context, "wire", (3, [0.0] * 4 + [1.0] * 4, [tuple(x * k for x in c) for c in ((0, -50, 0), (30, -60, 20), (70, -40, 0), (100, -50, 10))], None))
    note(["GExtrap (Object Edit)", "Press an edge near its middle and drag: evenly. Near its end: most at that end.",
          "Click the three edges on the right side one after the other, type 20:", "all three go on by 20 mm and stay connected.",
          "The curve: drag its end, or type -30%."], (0, -85, 0), 8)
    view((60, 60, 0), 330)
    yield from save("3_gextrap")

    clear()
    where = {"__name__": "fdesign_grille"}
    path = os.path.join(os.environ["SC_TREE"], "dev", "fdesign_grille.py")
    exec(compile(open(path, encoding="utf-8").read(), path, "exec"), where)
    bars = [cage(n, g, loops) for n, g, loops in where["grille"](k)]
    ref, new = where["references"](k)
    for n, g in (("reference", ref), ("modified reference", new)):           # (by their borders: the grille lies under them)
        ob = cage(n, g)
        for ch in ob.children:
            sys.modules[M + ".borders"].set_wire(ch, True)
    note(["FDesign (Object Edit)", "1  the grille is picked already: start FDesign", "2  click the border of the even reference, then that of the one swept back",
          "The grille takes the new planshape; the message tells the largest gap."], (0, -110, -40), 18)
    view((310, 100, 0), 800)
    yield from save("4_fdesign", bars)

    clear()
    # a mirror housing: a rounded box as a subdivision cage
    bpy.ops.mesh.primitive_cube_add(size=1)
    ob = bpy.context.view_layer.objects.active
    ob.name = "housing"
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=2, use_grid_fill=True)
    for v in bm.verts:
        x, y, z = v.co
        s = 1 - 0.35 * (y + 0.5)
        v.co = (200 * k * x * s, 110 * k * y, (120 * z * s + 12 * x) * k)
    bm.to_mesh(ob.data)
    bm.free()
    mod = ob.modifiers.new("Subdivision", 'SUBSURF')
    mod.levels = mod.render_levels = 3
    for f in ob.data.polygons:
        f.use_smooth = True
    note(["Settle Area / Take Back Area (Surfaces)", "1  pick the housing, Tab, select some faces, start Settle Area:", "    they are NURBS now, the rest stays subdivision",
          "2  move a cage point beside them: both follow and still meet", "3  pick one of the new surfaces, Take Back Area: subdivision again."], (-140, -110, -80), 11)
    view((0, 0, 10), 330)
    yield from save("5_settle_area")

    clear()
    body = patch(lambda a, b: (900 * a, 420 * (b - 0.5), 130 * math.sin(math.pi * (0.12 + 0.8 * a)) - 160 * (b - 0.5) ** 2))
    p, r = sc.surface_split(body, "U", 0.34)
    q, r = sc.surface_split(r, "U", 0.67)
    for n, g in (("panel front", p), ("panel middle", q), ("panel rear", r)):
        cage(n, g)
    cage("grille plate", plane((0, -330, 0), (300, 0, 0), (0, 0, 110)))
    cage("seat plate", plane((330, -330, 0), (260, 0, 0), (0, 0, 110)))
    cage("lamp plate", plane((620, -330, 0), (260, 0, 0), (0, 0, 110)))
    note(["Shader Library (Visualization)", "Pick two panels, drag a swatch onto one of them: both get it. Drag it onto the third: only that one.",
          "Grille > Honeycomb on the grille plate, Interior > Perforated Leather, Lamps > LED Amber.", "Material Preview shows them; colours and sizes are in the panel."], (0, -480, 0), 24)
    view((450, -60, 40), 1050)
    yield from save("6_shader_library")

    clear()
    p, r = sc.surface_split(patch(lambda a, b: (260 * a, 160 * b, 45 * math.sin(2.4 * a) * math.cos(1.2 * b) + 20 * a * a)), "U", 0.45)
    cage("half 1", p)
    cage("half 2", r)
    note(["NURBS to Subdiv (Subdivision)", "1  pick both halves, start the tool: one cage whose subdivision lies on the surfaces",
          "2  the message tells the deviation; Show Deviation in the options", "3  move the cage's points in Edit Mode."], (0, -45, 0), 9)
    view((140, 80, 20), 360)
    yield from save("7_nurbs_to_subdiv")

    clear()
    rng = np.random.default_rng(3)
    A = rng.random((9000, 2))
    P = [(320 * a, 200 * b, 40 * math.sin(math.pi * a) * math.sin(math.pi * b) + 14 * math.exp(-((a - 0.55) ** 2 + (b - 0.5) ** 2) / 0.012)) for a, b in A]
    me = bpy.data.meshes.new("scan")
    me.from_pydata([tuple(float(x) * k for x in p) for p in P], [], [])
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("scan", me))
    note(["Cloud to Mesh (Mesh)", "1  pick the point cloud, start Cloud to Mesh", "2  the result is a mesh through the points, open at the border, without holes",
          "It can be smoothed, reduced or fitted with Fit Scan."], (0, -45, 0), 10)
    view((165, 100, 10), 430)
    yield from save("8_cloud_to_mesh")
