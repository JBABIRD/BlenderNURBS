# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of Settle Area, Take Back Area and NURBS to Subdiv on hard inputs. Areas: open and closed cages, triangles and n-gons, star
points of 12 edges, creases, faces three to an edge, loose points, doubled points, 0.01 mm and 10 m parts, turned, squashed and mirrored
objects, modifiers before and behind the subdivision, shape keys; overlapping areas, faces cut, deleted, joined and separated afterwards,
copies, shared meshes, a deleted or renamed mesh, free surfaces, wrong picks, undo, save + reload. The way back: degrees 1 to 7, uneven,
rational and closed surfaces, poles, trims, T-joints, three surfaces at an edge, doubles, gaps, mirrored objects, history. Measured on the
results against Blender's own subdivision, not with the tools' numbers. Not a smoke check:

    python dev/run_checks.py --both --script dev/stress_subdiv_nurbs.py

Prints STRESS PASS / STRESS FAIL per case and removes what it made (progress in %TEMP%\\surfcore_stress_subdiv_nurbs.log or STRESS_LOG;
STRESS_ONLY=shapes,modifiers,... runs some blocks)."""
import json
import math
import os
import sys
import tempfile
import time

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

ctx, ops = bpy.context, bpy.ops.surfcore
sd, sf, sm, st = (sys.modules[M + "." + n] for n in ("subdsettle", "subdsurf", "srfsubdiv", "surftools"))
k = 0.001 / ctx.scene.unit_settings.scale_length
ONLY = os.environ.get("STRESS_ONLY", "").split(",") if os.environ.get("STRESS_ONLY") else None
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress_subdiv_nurbs.log")
OUT, before = [], {o.name for o in bpy.data.objects}


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def update():
    bpy.context.view_layer.update()


def clean(names):
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for o in [o for o in bpy.data.objects if o.name not in names]:
        bpy.data.objects.remove(o, do_unlink=True)
    update()


def pick(*obs):
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for x in bpy.context.selected_objects:
        x.select_set(False)
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0] if obs else None
    root.remember_selection(bpy.context.view_layer)


def run(op, **kw):
    """(result, or the error's text)"""
    try:
        r = op('EXEC_DEFAULT', **kw)
    except RuntimeError as e:
        r = str(e)
    update()
    return r


def new_mesh(name, build, sub=True, **opt):
    bm = bmesh.new()
    build(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    if sub:
        m = o.modifiers.new("Subdivision", 'SUBSURF')
        m.levels = m.render_levels = 3
        for a, v in opt.items():
            setattr(m, a, v)
    update()
    return o


def edit(o, faces):
    """These faces (numbers) selected in Edit Mode"""
    pick(o)
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    bpy.ops.object.mode_set(mode='EDIT')
    bm = bmesh.from_edit_mesh(o.data)
    for f in bm.faces:
        f.select_set(False)
    for f in bm.faces:
        if f.index in faces:
            f.hide_set(False)
            f.select_set(True)
    bmesh.update_edit_mesh(o.data)


def shown(o, whole=False, level=None):
    """The subdivision at its limit: (points in space, faces); whole: as if nothing were settled"""
    level = level or (5 if len(o.data.polygons) < 60 else 4 if len(o.data.polygons) < 200 else 3)
    f, m = sd._filter(o), sd.modifier_of(o)
    was = (m.levels, m.quality, m.use_limit_surface)
    m.levels, m.quality, m.use_limit_surface = level, 8, True
    if f is not None:
        f.show_viewport = not whole
    update()
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    out = [o.matrix_world @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    m.levels, m.quality, m.use_limit_surface = was
    if f is not None:
        f.show_viewport = True
    update()
    return out


def area(V, F):
    P = np.array(V, dtype=float).reshape(-1, 3)
    return sum(0.5 * float(np.linalg.norm(np.cross(P[f[i]] - P[f[0]], P[f[i + 1]] - P[f[0]]))) for f in F for i in range(1, len(f) - 1))


def points(s, n=7):
    S = st.surface_world(s.name)
    t = np.linspace(0, 1, n)
    return sc.surface_eval(S, [(S[2][0] + (S[2][-1] - S[2][0]) * u, S[3][0] + (S[3][-1] - S[3][0]) * v) for u in t for v in t])[0]


def srf_area(s):
    S = st.surface_world(s.name)
    n = max(24, 8 * max(len(set(S[2])), len(set(S[3]))) + 1)
    P = points(s, n)
    return area(P, [(i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1) for i in range(n - 1) for j in range(n - 1)])


def measure(o, obs):
    """(largest distance of the surfaces from the whole subdivision; |area of what is shown + of the surfaces - whole| / whole)"""
    V, F = shown(o, True)
    size = float(np.linalg.norm(np.ptp(np.array(V), axis=0)))
    b = BVHTree.FromPolygons(V, F)
    d = max((b.find_nearest(Vector(p))[3] for s in obs for p in points(s)), default=0.0)
    A = area(V, F)
    rest = shown(o)
    return d / size, abs(area(*rest) + sum(srf_area(s) for s in obs) - A) / A, size


def tidy(o, mods):
    """What is left of an area after it was taken back"""
    out = []
    if [m.name for m in o.modifiers] != mods:
        out.append([m.name for m in o.modifiers])
    if sf.MARKS in o.data.attributes:
        out.append("marks")
    if sd.surfaces_of(o.name):
        out.append("surfaces")
    return out


def grid(bm, n=4, size=100.0, f=lambda x, y: 0.0):
    V = [[bm.verts.new((size * i / n * k, size * j / n * k, f(i / n, j / n) * k)) for j in range(n + 1)] for i in range(n + 1)]
    for i in range(n):
        for j in range(n):
            bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1]))
    return V


def cube(bm, cuts=3, size=100.0):
    bmesh.ops.create_cube(bm, size=size * k)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)


wave = lambda x, y: 20 * math.sin(3 * x) * math.cos(2 * y)


def _fan(bm, n):
    c = bm.verts.new((0, 0, 15 * k))
    ring = [bm.verts.new((60 * k * math.cos(math.pi * i / n), 60 * k * math.sin(math.pi * i / n), (5 * (i % 2)) * k)) for i in range(2 * n)]
    for i in range(n):
        bm.faces.new((c, ring[2 * i], ring[2 * i + 1], ring[(2 * i + 2) % (2 * n)]))


def _crease(value, corner=0.0):
    def f(bm):
        cube(bm, 2)
        lay = bm.edges.layers.float.new("crease_edge")
        for e in bm.edges:
            if all(v.co.z > 49 * k for v in e.verts) and e.calc_face_angle(0) > 0.5:
                e[lay] = value
        if corner:
            lay = bm.verts.layers.float.new("crease_vert")
            for v in bm.verts:
                if v.co.z < -49 * k and v.co.x > 49 * k and v.co.y > 49 * k:
                    v[lay] = corner
    return f


def _loose(bm):
    grid(bm, 4, f=wave)
    a, b = bm.verts.new((0, 0, 200 * k)), bm.verts.new((10 * k, 0, 200 * k))
    bm.edges.new((a, b))
    bm.verts.new((50 * k, 0, 200 * k))


def _three(bm):
    V = grid(bm, 4, f=wave)
    up = [bm.verts.new(V[2][j].co + Vector((0, 0, 40 * k))) for j in range(5)]
    for j in range(4):
        bm.faces.new((V[2][j], V[2][j + 1], up[j + 1], up[j]))


def _doubled(bm):
    V = grid(bm, 4, f=wave)
    for j in range(5):
        V[2][j].co = V[3][j].co                                 # a row of faces without width


def _pieces2(bm):
    V = grid(bm, 3, f=wave)
    W = grid(bm, 3, f=wave)
    for r in W:
        for v in r:
            v.co.z += 80 * k
    return V


def _ngons(bm):
    bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=50 * k, radius2=35 * k, depth=80 * k)


def _tris(bm):
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=50 * k)


def _monkey(bm):
    bmesh.ops.create_monkey(bm, matrix=Matrix.Scale(50 * k, 4))


def _torus(bm):
    n, m = 10, 6
    V = [[bm.verts.new(((60 + 20 * math.cos(2 * math.pi * j / m)) * math.cos(2 * math.pi * i / n) * k,
                        (60 + 20 * math.cos(2 * math.pi * j / m)) * math.sin(2 * math.pi * i / n) * k, 20 * k * math.sin(2 * math.pi * j / m)))
          for j in range(m)] for i in range(n)]
    for i in range(n):
        for j in range(m):
            bm.faces.new((V[i][j], V[(i + 1) % n][j], V[(i + 1) % n][(j + 1) % m], V[i][(j + 1) % m]))


def _one(n):
    return lambda bm: bm.faces.new([bm.verts.new((50 * k * math.cos(2 * math.pi * i / n), 50 * k * math.sin(2 * math.pi * i / n), 5 * k * (i % 2)))
                                    for i in range(n)])


# name: (cage, faces of the area by number of all faces, largest distance / size, largest area error, the modifier's options)
SHAPES = {
    "cube": (cube, None), "open grid": (lambda b: grid(b, 4, f=wave), None), "n-gon caps": (_ngons, None), "triangles": (_tris, None),
    "monkey": (_monkey, None), "torus": (_torus, None), "sharp crease": (_crease(1.0), None), "half crease": (_crease(0.5), None),
    "crease and corner": (_crease(0.7, 1.0), None), "corner point 0.4": (_crease(0.0, 0.4), None), "loose points": (_loose, None),
    "three faces to an edge": (_three, None), "row without width": (_doubled, None), "two parts": (_pieces2, None),
    "12 edges to a point": (lambda b: _fan(b, 12), None), "3 edges to a point": (lambda b: _fan(b, 3), None), "one quad": (_one(4), None),
    "one triangle": (_one(3), None), "one 7-gon": (_one(7), None), "0.01 mm": (lambda b: cube(b, 2, 0.01), None),
    "10 m": (lambda b: cube(b, 2, 10000.0), None)}


def one_area(name, o, faces, tol=2e-4, tol_area=2e-3, link=True):
    """An area settled, measured and taken back: a case each."""
    mods, full = [m.name for m in o.modifiers], len(shown(o, True)[1])
    edit(o, faces)
    r = run(ops.subdiv_settle, link=link)
    obs = sd.surfaces_of(o.name)
    ok, info = r == {'FINISHED'} and len(obs) > 0, [r, len(obs)]
    if ok:
        d, a, size = measure(o, obs)
        lim = max(tol, 0.0125 * k / size, 1e-3 if len(o.data.polygons) > 200 or "corner" in name else 0)       # (coarse facets, sharp bends)
        ok, info = d < lim and a < tol_area, info + [f"distance {d:.6f} of {lim:.6f}, area {a:.5f}", [s.get("sc_report") for s in obs][:2]]
    case(f"{name}: settled", ok, info)
    pick(o)
    r = run(ops.subdiv_take_back, delete_free=True)
    now = len(shown(o)[1])
    left = tidy(o, mods)
    case(f"{name}: taken back", (r == {'FINISHED'} or not ok) and not left and now == full, (r, left, now, full))


def t_shapes():
    for name, (build, _x) in SHAPES.items():
        o = new_mesh("SS_" + name, build, boundary_smooth='PRESERVE_CORNERS')
        n = len(o.data.polygons)
        try:
            one_area(name, o, set(range((n + 1) // 2)))
        except Exception as e:
            import traceback
            case(name + " (no exception)", False, traceback.format_exc(limit=5))
        clean(before)
    o = new_mesh("SS_all", lambda b: grid(b, 4, f=wave), boundary_smooth='ALL')
    one_area("Boundary Smooth All", o, {0, 1, 2, 5, 6})
    clean(before)
    rng = np.random.default_rng(3)
    for i in range(6):
        o = new_mesh("SS_rand", cube if i % 2 else _torus)
        for v in o.data.vertices:
            v.co += Vector(rng.normal(size=3) * 3 * k)
        update()
        one_area(f"random faces {i}", o, set(rng.choice(len(o.data.polygons), 17, replace=False).tolist()), tol=4e-4)
        clean(before)


def t_places():
    for name, T in {"moved and turned": Matrix.Translation((900 * k, -400 * k, 77 * k)) @ Matrix.Rotation(0.7, 4, (1, 2, 3)),
                    "squashed": Matrix.Diagonal((2.0, 0.5, 1.3, 1.0)), "mirrored": Matrix.Diagonal((-1.0, 1.0, 1.0, 1.0)),
                    "all three scales negative": Matrix.Diagonal((-1.0, -1.0, -1.0, 1.0)), "far away": Matrix.Translation((50000 * k, 0, 0))}.items():
        o = new_mesh("SS_place", cube)
        o.matrix_world = T
        update()
        one_area(name, o, set(range(0, 40)), tol=3e-4)
        edit(o, set(range(0, 20)))
        run(ops.subdiv_settle)
        o.matrix_world = Matrix.Translation((10 * k, 20 * k, 0)) @ T
        update()
        obs = sd.surfaces_of(o.name)
        d, a, _s = measure(o, obs)
        case(f"{name}: the surfaces follow the moved object", obs and d < 3e-4 and a < 2e-3, (len(obs), d, a))
        clean(before)
    e = bpy.data.objects.new("SS_parent", None)
    bpy.context.scene.collection.objects.link(e)
    e.scale, e.rotation_euler = (1.0, 2.0, 0.7), (0.3, 0.2, 1.0)
    o = new_mesh("SS_child", cube)
    o.parent = e
    o.rotation_euler = (0.4, 0.9, 0.0)
    update()
    one_area("child of an unevenly scaled parent", o, set(range(30)), tol=3e-4)
    edit(o, set(range(20)))
    run(ops.subdiv_settle)
    e.location.x += 60 * k
    update()
    obs = sd.surfaces_of(o.name)
    d, a, _s = measure(o, obs)
    case("child of a moved parent: the surfaces follow", obs and d < 3e-4 and a < 2e-3, (len(obs), d, a))
    clean(before)


def t_modifiers():
    def first(o, m):
        o.modifiers.move(len(o.modifiers) - 1, 0)

    def mod(kind, front=True, **kw):
        def f(o):
            m = o.modifiers.new(kind.title(), kind)
            for a, v in kw.items():
                setattr(m, a, v)
            if front:
                first(o, m)
        return f
    half = lambda b: grid(b, 4, f=wave)
    todo = {"Mirror before": mod('MIRROR', use_clip=True), "Array before": mod('ARRAY', count=3), "Solidify before": mod('SOLIDIFY', thickness=8 * k),
            "Bevel before": mod('BEVEL', width=4 * k), "Triangulate before": mod('TRIANGULATE'), "Displace before": mod('DISPLACE', strength=6 * k),
            "Decimate before": mod('DECIMATE', ratio=0.6), "a second subdivision before": mod('SUBSURF', levels=1),
            "Solidify behind": mod('SOLIDIFY', False, thickness=2 * k), "Mirror behind": mod('MIRROR', False)}
    for name, f in todo.items():
        o = new_mesh("SS_mod", half)
        f(o)
        update()
        behind = "behind" in name
        if behind:                                              # (what comes behind works on the rest: measured without it)
            mods = [m.name for m in o.modifiers]
            edit(o, set(range(6)))
            r = run(ops.subdiv_settle)
            obs = sd.surfaces_of(o.name)
            got = [m.type for m in o.modifiers]
            o.modifiers[-1].show_viewport = False
            d, a, _s = measure(o, obs)
            case(f"{name}: settled", r == {'FINISHED'} and d < 3e-4 and a < 2e-3 and got[:2] == ['SUBSURF', 'NODES'], (r, len(obs), d, a, got))
            o.modifiers[-1].show_viewport = True
            pick(o)
            run(ops.subdiv_take_back)
            case(f"{name}: taken back", not tidy(o, mods), tidy(o, mods))
        else:
            one_area(name, o, set(range(6)), tol=4e-4)
        clean(before)
    for name, set_up in {"no subdivision": lambda o: o.modifiers.clear(), "subdivision switched off": lambda o: setattr(o.modifiers[0], "show_viewport", False),
                         "Simple subdivision": lambda o: setattr(o.modifiers[0], "subdivision_type", 'SIMPLE'), "level 0": lambda o: setattr(o.modifiers[0], "levels", 0)}.items():
        o = new_mesh("SS_mod", half)
        set_up(o)
        n = [(m.name, m.type) for m in o.modifiers]
        edit(o, set(range(6)))
        r = run(ops.subdiv_settle)
        obs = sd.surfaces_of(o.name)
        d, a, _s = measure(o, obs) if obs else (9, 9, 9)
        m = sd.modifier_of(o)
        ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        seen = len(ev.data.polygons)
        case(f"{name}: settled", r == {'FINISHED'} and d < 3e-4 and a < 2e-3 and seen == (10 if name == "level 0" else 10 * 4 ** m.levels * (64 if "Simple" in name else 1)),
             (r, len(obs), d, a, seen, [(x.name, x.show_viewport) for x in o.modifiers], n))
        clean(before)
    o = new_mesh("SS_keys", half)
    o.shape_key_add(name="Basis")
    b = o.shape_key_add(name="Up")
    for v in b.data:
        v.co.z += v.co.x * 0.5
    b.value = 0.0
    update()
    edit(o, set(range(6)))
    r = run(ops.subdiv_settle)
    b.value = 0.8
    update()
    obs = sd.surfaces_of(o.name)
    d, a, _s = measure(o, obs)
    case("shape keys: the surfaces are those of the shape shown", r == {'FINISHED'} and d < 3e-4 and a < 3e-3, (r, len(obs), d, a))
    clean(before)


def fit(o, tol=3e-4):
    """Do the surfaces and the rest make up the whole?"""
    obs = sd.surfaces_of(o.name)
    d, a, _s = measure(o, obs)
    return d < tol and a < 3e-3, (len(obs), round(d, 6), round(a, 5))


def change(o, f):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    f(bm)
    bm.to_mesh(o.data)
    bm.free()
    o.data.update()
    update()


def t_life():
    """What happens to areas afterwards"""
    o = new_mesh("SS_life", cube)
    for i, faces in enumerate((range(0, 30), range(20, 50), range(10, 25))):
        edit(o, set(faces))
        run(ops.subdiv_settle)
        ok, info = fit(o)
        case(f"overlapping areas {i + 1}: the newest takes the faces, the rest stays NURBS", ok, (info, np.unique(sd.marks(o), return_counts=True)))
    edit(o, set(range(5, 45)))
    run(ops.subdiv_take_back)
    ok, info = fit(o)
    case("faces of three areas taken back in Edit Mode", ok and (sd.marks(o) > 0).sum() == 10, (info, (sd.marks(o) > 0).sum()))
    change(o, lambda b: bmesh.ops.subdivide_edges(b, edges=list({e for f in b.faces[:8] for e in f.edges}), cuts=1, use_grid_fill=True))
    case("faces subdivided in and beside an area", *fit(o))
    change(o, lambda b: bmesh.ops.delete(b, geom=b.faces[2:9], context='FACES'))
    case("faces deleted across an area's border", *fit(o, 6e-4))
    change(o, lambda b: bmesh.ops.triangulate(b, faces=b.faces[:]))
    case("cage triangulated", *fit(o, 1.5e-3))
    clean(before)

    o = new_mesh("SS_whole", cube)
    pick(o)
    r = run(ops.subdiv_settle)
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    case("the whole mesh from Object Mode", r == {'FINISHED'} and fit(o)[0] and len(ev.data.polygons) == 0, (r, len(ev.data.polygons)))
    pick(o)
    n = len(sd.surfaces_of(o.name))
    r = run(ops.subdiv_settle)
    case("... settled again: the same surfaces once", r == {'FINISHED'} and fit(o)[0] and len(sd.surfaces_of(o.name)) == n, (r, n, len(sd.surfaces_of(o.name))))
    clean(before)

    o = new_mesh("SS_copy", cube)
    edit(o, set(range(30)))
    run(ops.subdiv_settle)
    pick(o)
    bpy.ops.object.duplicate()
    update()
    c = bpy.context.view_layer.objects.active
    c.location.x += 300 * k
    update()
    n = len(shown(c)[1]), len(shown(c, True)[1])
    case("copy of the mesh alone (Shift+D): told apart from the original", c != o and fit(o)[0], (c.name, n, len(sd.surfaces_of(c.name))))
    ok, info = (True, "nothing settled") if n[0] == n[1] else fit(c)
    case("copy of the mesh alone: no hole without surfaces", ok, (info, n, [m.name for m in c.modifiers]))
    pick(c)
    r = run(ops.subdiv_take_back)
    n = len(shown(c)[1]), len(shown(c, True)[1])
    case("the copy taken back: whole, the original stays as it was", n[0] == n[1] and fit(o)[0], (r, n, fit(o)))
    clean(before)

    o = new_mesh("SS_copy2", cube)
    edit(o, set(range(30)))
    run(ops.subdiv_settle)
    pick(o, *sd.surfaces_of(o.name))
    bpy.ops.object.duplicate()
    update()
    c = next(x for x in bpy.context.selected_objects if x.name.startswith("SS_copy2") and "sc_surface" not in x)
    c.location.x += 300 * k
    update()
    case("copy of the mesh with its surfaces: each has its own", fit(o)[0] and fit(c)[0], (fit(o), fit(c)))
    change(c, lambda b: bmesh.ops.subdivide_edges(b, edges=list({e for f in b.faces[:4] for e in f.edges}), cuts=1, use_grid_fill=True))
    case("... faces cut in the copy: its own surfaces follow, the original's stay", fit(o)[0] and fit(c)[0], (fit(o), fit(c)))
    n = len(sd.surfaces_of(o.name))
    pick(sd.surfaces_of(c.name)[0])
    run(ops.subdiv_take_back)
    case("... the copy taken back alone", not tidy(c, ["Subdivision"]) and fit(o)[0] and len(sd.surfaces_of(o.name)) == n, (tidy(c, ["Subdivision"]), fit(o)))
    s = sd.surfaces_of(o.name)[0]
    pick(s)
    bpy.ops.object.duplicate()
    update()
    c = bpy.context.selected_objects[0]
    c = c.parent or c
    c.location.y += 300 * k
    update()
    pick(o)
    run(ops.subdiv_take_back, delete_free=True)
    case("a copy of one surface is no part of the area: it stays, also with Delete Free", c.name in bpy.data.objects and not tidy(o, ["Subdivision"]), tidy(o, ["Subdivision"]))
    clean(before)

    o = new_mesh("SS_shared", cube)
    t = o.copy()
    bpy.context.scene.collection.objects.link(t)
    t.location.x += 300 * k
    update()
    edit(o, set(range(30)))
    r = run(ops.subdiv_settle)
    n = len(shown(t)[1]), len(shown(t, True)[1])
    case("two objects share a mesh: the area belongs to one", r == {'FINISHED'} and fit(o)[0] and n[0] == n[1], (r, fit(o), n))
    pick(t)
    r = run(ops.subdiv_take_back)
    case("... Take Back Area on the other one: refused, the first stays in order", r != {'FINISHED'} and fit(o)[0], (r, fit(o), [m.name for m in t.modifiers]))
    edit(t, set(range(40, 50)))
    r = run(ops.subdiv_settle)
    case("... Settle Area on the other one: refused, the first stays in order", r != {'FINISHED'} and fit(o)[0] and not sd.surfaces_of(t.name), (r, fit(o)))
    pick(t)
    bpy.ops.object.make_single_user(object=True, obdata=True)
    update()
    edit(t, set(range(40, 50)))
    r = run(ops.subdiv_settle)
    case("... with a mesh of its own it can be settled", r == {'FINISHED'} and fit(o)[0] and fit(t)[0], (r, fit(o), fit(t)))
    pick(o)
    bpy.ops.object.duplicate(linked=True)
    update()
    c = bpy.context.view_layer.objects.active
    n = len(shown(c)[1]), len(shown(c, True)[1])
    case("linked copy (Alt+D) of a mesh with an area: whole, the original stays", c != o and n[0] == n[1] and fit(o)[0], (n, fit(o)))
    clean(before)

    a, b = new_mesh("SS_joinA", cube), new_mesh("SS_joinB", cube)
    b.location.x += 200 * k
    update()
    for x in (a, b):
        edit(x, set(range(30)))
        run(ops.subdiv_settle)
    pick(a, b)
    bpy.ops.object.join()
    update()
    ok, info = fit(a)
    case("two meshes with areas joined", ok, info)
    clean(before)

    o = new_mesh("SS_sep", cube)
    edit(o, set(range(30)))
    run(ops.subdiv_settle)
    edit(o, set(range(15, 45)))
    names = {x.name for x in bpy.data.objects}
    bpy.ops.mesh.separate(type='SELECTED')
    bpy.ops.object.mode_set(mode='OBJECT')
    update()
    new = [x for x in bpy.data.objects if x.name not in names and "sc_surface" not in x and not x.get("sc_display")]
    case("faces separated out of an area", fit(o)[0], fit(o))
    case("... the separated part has no hole without surfaces", len(new) == 1 and ((lambda n: n[0] == n[1])((len(shown(new[0])[1]), len(shown(new[0], True)[1]))) or fit(new[0])[0]),
         [(x.name, fit(x)) for x in new])
    clean(before)

    o = new_mesh("SS_del", cube)
    edit(o, set(range(30)))
    run(ops.subdiv_settle)
    obs = [s.name for s in sd.surfaces_of(o.name)]
    was = [points(bpy.data.objects[n], 2) for n in obs]
    bpy.data.objects.remove(o)
    update()
    st.update_builds_using(["SS_del"])
    case("mesh deleted: the surfaces stay", all(n in bpy.data.objects for n in obs) and was == [points(bpy.data.objects[n], 2) for n in obs], len(obs))
    pick(bpy.data.objects[obs[0]])
    r = run(ops.subdiv_take_back)
    case("... Take Back Area on one of them says so", r != {'FINISHED'} and len(obs) == sum(n in bpy.data.objects for n in obs), r)
    clean(before)

    o = new_mesh("SS_free", cube)
    edit(o, set(range(30)))
    run(ops.subdiv_settle, link=False)
    free = sd.surfaces_of(o.name)
    X = np.array(st.surface_world(free[0].name)[6])
    root.set_cage_points(free[0], [tuple(p) for p in X + [0, 0, 5 * k]])
    update()
    change(o, lambda b: bmesh.ops.translate(b, verts=b.verts[:], vec=(0, 0, 3 * k)))
    case("free surfaces keep their work when the cage changes", np.abs(np.array(st.surface_world(free[0].name)[6]) - X - [0, 0, 5 * k]).max() < 1e-4 * k)
    n = len(free)
    names = [s.name for s in free]
    edit(o, set(range(10)))
    r = run(ops.subdiv_take_back, delete_free=True)
    case("part of a free area taken back, Delete Free: the work of the rest stays", r == {'FINISHED'} and all(x in bpy.data.objects for x in names), (r, n))
    pick(o)
    r = run(ops.subdiv_take_back, delete_free=True)
    case("free surfaces deleted when asked", r == {'FINISHED'} and not sd.surfaces_of(o.name) and not tidy(o, ["Subdivision"]), (r, tidy(o, ["Subdivision"])))
    clean(before)

    o = new_mesh("SS_apply", cube)
    o.scale, o.rotation_euler = (1.5, 0.7, 1.0), (0.2, 0.4, 0.6)
    update()
    edit(o, set(range(30)))
    run(ops.subdiv_settle)
    pick(o)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    update()
    case("Apply All Transforms on the cage", *fit(o))
    pick(o)
    bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY')
    update()
    case("Set Origin on the cage", *fit(o))
    clean(before)

    o = new_mesh("SS_trim", cube)
    edit(o, set(range(16)))
    run(ops.subdiv_settle)
    s = sd.surfaces_of(o.name)[0]
    s.name = "SS_renamed_surface"
    o.name = "SS_renamed mesh \"x\""
    update()
    change(o, lambda b: bmesh.ops.translate(b, verts=b.verts[:20], vec=(0, 0, 6 * k)))
    case("mesh and surface renamed (with a quotation mark): still linked", *fit(o))
    pick(s)
    r = run(ops.subdiv_take_back)
    case("... taken back from the renamed surface", r == {'FINISHED'} and not tidy(o, ["Subdivision"]), (r, tidy(o, ["Subdivision"])))
    clean(before)


def t_wrong():
    for nm, make in {"nothing": lambda: [], "a mesh without faces": lambda: [new_mesh("SS_w", lambda b: b.edges.new((b.verts.new((0, 0, 0)), b.verts.new((k, 0, 0)))))],
                     "an empty mesh": lambda: [new_mesh("SS_w", lambda b: None)],
                     "a surface": lambda: [flat("w", 0)], "an empty": lambda: [bpy.data.objects.new("SS_w", None)]}.items():
        obs = make()
        for o in obs:
            if not o.users_collection:
                bpy.context.scene.collection.objects.link(o)
        update()
        n = len(bpy.data.objects)
        for op in (ops.subdiv_settle, ops.subdiv_take_back):
            pick(*obs)
            r = run(op)
            case(f"{op.idname_py()} on {nm}: refused, nothing changed", r != {'FINISHED'} and "Traceback" not in str(r) and len(bpy.data.objects) == n
                 and all(not o.modifiers or [m.type for m in o.modifiers] == ['SUBSURF'] for o in obs), (r, n, len(bpy.data.objects)))
        clean(before)
    o = new_mesh("SS_w", cube)
    for op in (ops.subdiv_settle, ops.subdiv_take_back):
        edit(o, set())
        r = run(op)
        case(f"{op.idname_py()} with no face selected: refused, still in Edit Mode", r != {'FINISHED'} and "Traceback" not in str(r) and bpy.context.mode == 'EDIT_MESH', r)
    p = new_mesh("SS_w2", _torus)
    pick(o, p)
    bpy.ops.object.mode_set(mode='EDIT')
    for x, n in ((o, 12), (p, 9)):
        bm = bmesh.from_edit_mesh(x.data)
        for f in bm.faces:
            f.select_set(f.index < n)
        bmesh.update_edit_mesh(x.data)
    r = run(ops.subdiv_settle)
    case("two meshes in Edit Mode at once", r == {'FINISHED'} and fit(o)[0] and fit(p)[0] and (sd.marks(o) > 0).sum() == 12 and (sd.marks(p) > 0).sum() == 9, (r, fit(o), fit(p)))
    pick(o, p)
    r = run(ops.subdiv_take_back)
    case("... both taken back at once", r == {'FINISHED'} and not tidy(o, ["Subdivision"]) and not tidy(p, ["Subdivision"]), r)
    clean(before)


def t_undo():
    o = new_mesh("SS_undo", cube)
    name = o.name
    bpy.ops.ed.undo_push(message="start")
    pick(o)
    bpy.ops.ed.undo_push(message="picked")
    run(ops.subdiv_settle)
    bpy.ops.ed.undo_push(message="settled")
    n = len(sd.surfaces_of(name))
    pick(bpy.data.objects[name])
    run(ops.subdiv_take_back)
    bpy.ops.ed.undo_push(message="back")
    bpy.ops.ed.undo()
    update()
    o = bpy.data.objects[name]
    ok1 = len(sd.surfaces_of(name)) == n and fit(o)[0]
    change(o, lambda b: bmesh.ops.translate(b, verts=b.verts[:20], vec=(0, 0, 6 * k)))
    ok2 = fit(o)
    bpy.ops.ed.undo()
    bpy.ops.ed.undo()
    update()
    o = bpy.data.objects[name]
    case("undo: the area is back, follows the cage, and is gone again", ok1 and ok2[0] and not sd.surfaces_of(name) and [m.type for m in o.modifiers] == ['SUBSURF'],
         (ok1, ok2, len(sd.surfaces_of(name)), [m.type for m in o.modifiers]))
    clean(before)


# --------------------------------------------------------------------------- NURBS to Subdiv
def srf(name, du, dv, iu, iv, fn, w=None):
    ku, kv = ([0.0] * (p + 1) + [float(x) for x in i] + [1.0] * (p + 1) for p, i in ((du, iu), (dv, iv)))
    g = lambda p, q: [sum(q[i + 1:i + p + 1]) / p for i in range(len(q) - p - 1)]
    U, V = g(du, ku), g(dv, kv)
    P = [tuple(float(c) * k for c in fn(x, y)) for x in U for y in V]
    o = root.create_cage("SN_" + name, (du, dv, ku, kv, len(U), len(V), P, [w(x, y) for x in U for y in V] if w else None), [bpy.context.scene.collection])
    root.rebuild_display(o)
    return o


form = lambda x, y: (100 * x, 100 * y, 12 * math.sin(2.5 * x) * math.cos(2 * y) + 8 * x * x)


def flat(name, dx, dy=0.0, sx=100.0, sy=100.0, z=lambda x, y: 0.0, d=3):
    return srf(name, d, d, (), (), lambda x, y: (dx + sx * x, dy + sy * y, z(dx + sx * x, dy + sy * y)))


def cages():
    return [o for o in bpy.data.objects if o.name not in before and sm.MADE_KEY in o]


def convert(*obs, **kw):
    there = {o.name for o in cages()}
    pick(*obs)
    opt = {"explicit": False, "tolerance": 0.01 * k, "max_gap": 1.0 * k, "short_edge": 0.3 * k, "smooth": True, "border": True, "show_deviation": False,
           "create_history": True, "auto_update": True, **kw}
    r = run(ops.nurbs_to_subdiv, **opt)
    return r, [o for o in cages() if o.name not in there]


def limit(o, level):
    sub = next(m for m in o.modifiers if m.type == 'SUBSURF')
    was = sub.levels, sub.quality
    sub.levels, sub.quality = level, 10
    update()
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    out = [o.matrix_world @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    sub.levels, sub.quality = was
    update()
    return out


def off(cs, obs):
    """(largest distance of the subdivisions from the surfaces, of the surfaces from the subdivisions' facets) in mm; reach of the facets"""
    S = [st.surface_world(o.name) for o in obs]
    out, back = 0.0, []
    for c in cs:
        P, F = limit(c, 4)
        out = max(out, float(np.min([[x[3] for x in sc.face_closest_many(s, [], [tuple(p) for p in P])] for s in S], axis=0).max()))
        back.append(BVHTree.FromPolygons(P, F))
    far = max(min(b.find_nearest(Vector(p))[3] for b in back) for o in obs for p in points(o, 11)) if back else 9e9
    return out / k, far / k


def reported(c):
    t = c["sc_report"]
    return 0.0 if "exact" in t else float(t.split("deviation ")[1].split()[0])


def good(name, obs, n=1, tol=0.0101, facets=0.12, **kw):
    r, c = convert(*obs, **kw)
    if r != {'FINISHED'} or len(c) != n:
        case(name, False, (r, len(c)))
        return c
    a, b = off(c, obs)
    says = max(map(reported, c))
    over = any("over the tolerance" in x["sc_report"] for x in c)
    case(name, (a < tol or over) and b < max(facets, 1.5 * a) and abs(says - a) < (0.02 if "50 m" in name else 0.003) + 0.1 * a, f"{a:.5f} / {b:.4f} mm, {[x['sc_report'] for x in c]}")
    return c


def ring(name, r=50.0, h=80.0):
    w = math.sqrt(0.5)
    q = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
    o = root.create_cage("SN_" + name, (2, 1, [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1], [0, 0, 1, 1], 9, 2, [(r * k * x, r * k * y, h * k * z) for x, y in q for z in (0, 1)],
                                        [w if i % 2 else 1.0 for i in range(9) for _z in (0, 1)]), [bpy.context.scene.collection])
    root.rebuild_display(o)
    return o


def torus(name, R=60.0, r=20.0):
    w = math.sqrt(0.5)
    q = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
    K = [0, 0, 0, .25, .25, .5, .5, .75, .75, 1, 1, 1]
    o = root.create_cage("SN_" + name, (2, 2, K, K, 9, 9, [((R + r * a) * x * k, (R + r * a) * y * k, r * b * k) for x, y in q for a, b in q],
                                        [(w if i % 2 else 1.0) * (w if j % 2 else 1.0) for i in range(9) for j in range(9)]), [bpy.context.scene.collection])
    root.rebuild_display(o)
    return o


def t_convert():
    todo = {"degree 1": lambda: [srf("a", 1, 1, (0.5,), (0.3,), form)], "degree 1 x 3": lambda: [srf("a", 1, 3, (), (), form)],
            "degree 2": lambda: [srf("a", 2, 2, (0.5,), (), form)], "degree 7": lambda: [srf("a", 7, 7, (), (), form)],
            "degree 3, uneven": lambda: [srf("a", 3, 3, (0.05, 0.1, 0.9), (0.5, 0.51), form)], "double knot (C1)": lambda: [srf("a", 3, 3, (0.4, 0.4), (), form)],
            "rational": lambda: [srf("a", 3, 3, (), (), form, lambda x, y: 1 + x * y)], "strongly rational": lambda: [srf("a", 3, 2, (), (), form, lambda x, y: 1 + 9 * x * y)],
            "torus": lambda: [torus("a")], "cylinder": lambda: [ring("a")], "0.01 mm": lambda: [srf("a", 3, 3, (), (), lambda x, y: [1e-4 * c for c in form(x, y)])],
            "10 m": lambda: [srf("a", 5, 5, (), (), lambda x, y: [100 * c for c in form(x, y)])], "60 x 40 spans": lambda: [srf("a", 3, 3, [i / 60 for i in range(1, 60)],
                                                                                                                               [i / 40 for i in range(1, 40)], form)],
            "a strip of 1 x 1000 mm": lambda: [flat("a", 0, 0, 1.0, 1000.0, lambda x, y: 10 * math.sin(y / 200))],
            "strongly curved": lambda: [srf("a", 5, 5, (0.5,), (), lambda x, y: (100 * x, 100 * y, 90 * math.sin(6 * x) * math.cos(5 * y)))]}
    for name, f in todo.items():
        obs = f()
        kw = {"tolerance": 1e-5 * k, "max_gap": 1e-4 * k, "short_edge": 1e-4 * k} if name == "0.01 mm" else {}
        try:
            good(name, obs, tol=1.1e-5 if kw else 0.0101, **kw)
        except Exception:
            import traceback
            case(name + " (no exception)", False, traceback.format_exc(limit=5))
        clean(before)


def t_joints():
    z = lambda x, y: 10 * math.sin(x / 60) * math.cos(y / 70)
    todo = {"4 x 4 patches": (lambda: [flat(f"g{i}{j}", 50 * i, 50 * j, 50, 50, z) for i in range(4) for j in range(4)], 1, 0.03),
            "T-joint (1 beside 2)": (lambda: [flat("a", 0, 0, 100, 100), flat("b", 100, 0, 100, 40), flat("c", 100, 40, 100, 60)], None, 0.0101),
            "three surfaces to an edge": (lambda: [flat("a", 0), flat("b", 100), srf("c", 3, 3, (), (), lambda x, y: (100, 100 * y, 100 * x))], None, 0.0101),
            "the same surface twice": (lambda: [flat("a", 0, z=z), flat("b", 0, z=z)], None, 0.0101),
            "a gap of 0.5 mm": (lambda: [flat("a", 0), flat("b", 100.5)], 1, 0.3),
            "a gap of 2 mm": (lambda: [flat("a", 0), flat("b", 102)], 2, 0.0101),
            "only a corner shared": (lambda: [flat("a", 0), flat("b", 100, 100)], None, 0.0101),
            "a box of six": (lambda: [srf(f"s{i}", 3, 3, (), (), q) for i, q in enumerate((
                lambda x, y: (100 * x, 100 * y, 0), lambda x, y: (100 * y, 100 * x, 100), lambda x, y: (0, 100 * x, 100 * y), lambda x, y: (100, 100 * y, 100 * x),
                lambda x, y: (100 * y, 0, 100 * x), lambda x, y: (100 * x, 100, 100 * y)))], 1, 0.0101),
            "a corner of three": (lambda: [srf("a", 3, 3, (), (), lambda x, y: (100 * x, 100 * y, 0)), srf("b", 3, 3, (), (), lambda x, y: (0, 100 * x, 100 * y)),
                                           srf("c", 3, 3, (), (), lambda x, y: (100 * y, 0, 100 * x))], 1, 0.0101),
            "two half pipes": (lambda: [srf(f"p{i}", 3, 1, (), (), lambda x, y, i=i: ((50 if i else -50) * (1 if 0.2 < x < 0.8 else 0) * 4 / 3, 100 * y, 100 * (0 if x < 0.5 else 1)))
                                        for i in (0, 1)], 1, 0.0101)}
    for name, (f, n, tol) in todo.items():
        obs = f()
        try:
            r, c = convert(*obs)
            if r != {'FINISHED'}:
                case(name, "Traceback" not in str(r) and not c, r)
                if "Traceback" not in str(r):
                    OUT[-1] = (name + ": refused with a reason", True, r)
                    print("REFUSED", name, str(r)[:300])
            else:
                a, b = off(c, obs)
                over = any("over the tolerance" in x["sc_report"] for x in c)
                bm = bmesh.new()
                bad = 0
                for x in c:
                    bm.from_mesh(x.data)
                    bad += sum(len(e.link_faces) > 2 for e in bm.edges)
                    bm.clear()
                bm.free()
                case(name, (n is None or len(c) == n) and (a < tol or over) and b < max(0.6, 1.5 * a), f"{len(c)} cages, {a:.5f} / {b:.4f} mm, bad edges {bad}, {[x['sc_report'] for x in c]} {r}")
        except Exception:
            import traceback
            case(name + " (no exception)", False, traceback.format_exc(limit=5))
        clean(before)


def t_convert_places():
    o = srf("m", 3, 3, (0.5,), (), form)
    for name, T in {"mirrored by its scale": Matrix.Diagonal((-1, 1, 1, 1)), "squashed and turned": Matrix.Rotation(0.6, 4, (1, 1, 0)) @ Matrix.Diagonal((2, 0.4, 1, 1)),
                    "50 m away": Matrix.Translation((50000 * k, 0, 0))}.items():
        o.matrix_world = T
        update()
        c = good(name, [o], tol=0.0101 if "50 m" not in name else 0.03, facets=0.2)
        if c:                                                   # the faces look where the surface's normal goes
            P, F = limit(c[0], 2)
            p = F[len(F) // 2]
            q = sum((P[i] for i in p), Vector()) / 4
            N = (P[p[1]] - P[p[0]]).cross(P[p[2]] - P[p[1]])
            S = st.surface_world(o.name)
            _d, u, v = min((sum((a - b) ** 2 for a, b in zip(sc.surface_eval(S, [(x, y)])[0][0], q)), x, y) for x in np.linspace(0, 1, 21) for y in np.linspace(0, 1, 21))
            case(f"   {name}: the cage's normals are the surface's", N.dot(Vector(sc.surface_eval(S, [(u, v)])[1][0])) > 0)
            bpy.data.objects.remove(c[0])
    clean(before)
    o = srf("m", 3, 3, (0.5,), (), form)
    o["sc_opposite"] = 1
    root.rebuild_display(o)
    c = good("shown from its back", [o])
    clean(before)
    for name, fn in {"a triangle (pole)": lambda x, y: (100 * x * y, 100 * y, 0.0), "no size": lambda x, y: (0, 0, 0), "a line": lambda x, y: (100 * x, 0, 0)}.items():
        o = srf("p", 3, 3, (), (), fn)
        n = len(bpy.data.objects)
        r, c = convert(o)
        case(f"{name}: refused with a reason", r != {'FINISHED'} and not c and "Traceback" not in str(r) and len(bpy.data.objects) == n, r)
        clean(before)
    a, p = srf("ok", 3, 3, (), (), form), srf("pole", 3, 3, (), (), lambda x, y: (300 + 100 * x * y, 100 * y, 0.0))
    r, c = convert(a, p)
    case("a good one and one with a pole: the good one is made", r == {'FINISHED'} and len(c) == 1, (r, len(c)))
    clean(before)
    r, c = convert()
    case("nothing picked: refused", r != {'FINISHED'} and "Traceback" not in str(r), r)


def moved(o, i, d):
    X = np.array(st.surface_world(o.name)[6])
    X[i] += np.array(d) * k
    M = np.array(o.matrix_world.inverted())
    root.set_cage_points(o, [tuple(map(float, p)) for p in X @ M[:3, :3].T + M[:3, 3]])
    st.update_builds_using([o.name])
    update()


def t_history():
    a, b = flat("ha", 0, d=5, z=lambda x, y: x * y / 900), flat("hb", 100, d=5, z=lambda x, y: x * y / 900)
    r, c = convert(a, b)
    c = c[0]
    shape = len(c.data.polygons)
    moved(a, 14, (0, 0, 7))
    x = off([c], [a, b])
    case("history: a moved CV", x[0] < 0.0101 or "over" in c["sc_report"], (x, c["sc_report"], shape, len(c.data.polygons)))
    a.location.z += 20 * k                                      # apart now: the joint opens
    update()
    x = off([c], [a, b])
    case("history: one of two surfaces moved away", (x[0] < 0.0101 and x[1] < 0.2) or "NURBS to Subdiv: " not in c["sc_report"] or "over" in c["sc_report"], (x, c["sc_report"]))
    a.location.z -= 20 * k
    update()
    x = off([c], [a, b])
    case("history: and back", x[0] < 0.0101 or "over" in c["sc_report"], (x, c["sc_report"]))
    a.name = "SN_other name"
    update()
    moved(a, 14, (0, 0, -3))
    x = off([c], [a, b])
    case("history: a renamed surface", x[0] < 0.0101 or "over" in c["sc_report"], (x, c["sc_report"]))
    c.location.x += 500 * k                                     # the cage itself moved: where does it go with the next change?
    update()
    moved(a, 14, (0, 0, 2))
    x = off([c], [a, b])
    case("history: the cage object moved, then a surface changed: the cage lies on the surfaces", x[0] < 0.0101, (x, c["sc_report"]))
    n = c.name
    for ch in list(a.children):
        bpy.data.objects.remove(ch)
    bpy.data.objects.remove(a)
    update()
    moved(b, 14, (0, 0, 2))
    case("history: a deleted surface: the cage stays, the report says why", n in bpy.data.objects and len(bpy.data.objects[n].data.polygons) > 0, bpy.data.objects[n]["sc_report"])
    clean(before)
    o = srf("und", 3, 3, (0.5,), (), form)
    nm = o.name
    pick(o)
    bpy.ops.ed.undo_push(message="surface")
    r, c = convert(o)
    cn = c[0].name
    bpy.ops.ed.undo_push(message="cage")
    o.location.z += 5 * k
    update()
    bpy.ops.ed.undo_push(message="moved")
    bpy.ops.ed.undo()
    update()
    x = off([bpy.data.objects[cn]], [bpy.data.objects[nm]])
    bpy.ops.ed.undo()
    update()
    case("undo: the cage goes back with its surface, then it is gone", x[0] < 1e-3 and cn not in bpy.data.objects and nm in bpy.data.objects, x)
    clean(before)
    o = srf("dup", 3, 3, (0.5,), (), form)
    r, c = convert(o)
    pick(o, c[0])
    bpy.ops.object.duplicate()
    update()
    new = list(bpy.context.selected_objects)
    s2, c2 = next(x for x in new if "sc_surface" in x), next(x for x in new if sm.MADE_KEY in x)
    s2.location.y += 300 * k
    update()
    x, y = off([c2], [s2]), off([c[0]], [o])
    case("surface and cage copied together: each cage follows its own", x[0] < 1e-3 and y[0] < 1e-3, (x, y))
    clean(before)
    o = srf("there", 3, 3, (0.5,), (0.5,), form)
    r, c = convert(o)
    n = len(c[0].data.polygons)
    pick(c[0])
    r = run(ops.subdiv_settle)
    obs = sd.surfaces_of(c[0].name)
    d = max(sc.surface_closest(st.surface_world(o.name), tuple(p))[2] for s in obs for p in points(s)) / k if obs else 9
    A, B = srf_area(o), sum(srf_area(s) for s in obs)
    case("a cage with a hidden row settled: the surface itself again, without the row", r == {'FINISHED'} and d < 0.001 and abs(A - B) < 1e-3 * A, (r, len(obs), d, A, B))
    pick(c[0])
    r = run(ops.subdiv_take_back)
    P, F = limit(c[0], 4)
    case("... and taken back: the row stays hidden", r == {'FINISHED'} and abs(area(P, F) - A) < 1e-3 * A and len(c[0].data.polygons) == n, (r, area(P, F), A))
    moved(o, 7, (0, 0, 9))
    x = off([c[0]], [o])
    case("... and the cage still follows its surface", x[0] < 0.0101, (x, c[0]["sc_report"]))
    clean(before)


def t_reload():
    o = new_mesh("SS_file", cube)
    edit(o, set(range(30)))
    run(ops.subdiv_settle)
    s = srf("file", 3, 3, (0.5,), (), form)
    s.location.x += 300 * k
    update()
    _r, c = convert(s)
    names = o.name, s.name, c[0].name
    path = os.path.join(tempfile.mkdtemp(), "subdiv.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    update()
    o, s, c = (bpy.data.objects[n] for n in names)
    change(o, lambda b: bmesh.ops.translate(b, verts=b.verts[:20], vec=(0, 0, 6 * k)))
    case("save + reload: the area follows the cage", *fit(o))
    moved(s, 6, (0, 0, 8))
    x = off([c], [s])
    case("save + reload: the cage follows its surface", x[0] < 1e-3, (x, c["sc_report"]))
    pick(o)
    r = run(ops.subdiv_take_back)
    case("save + reload: taken back", r == {'FINISHED'} and not tidy(o, ["Subdivision"]), (r, tidy(o, ["Subdivision"])))
    clean(before)


BLOCKS = (("shapes", t_shapes), ("places", t_places), ("modifiers", t_modifiers), ("life", t_life), ("wrong", t_wrong), ("undo", t_undo), ("convert", t_convert),
          ("joints", t_joints), ("convert_places", t_convert_places), ("history", t_history), ("reload", t_reload))
for nm, fn in BLOCKS:
    if ONLY and nm not in ONLY:
        continue
    t0 = time.time()
    try:
        fn()
    except Exception as e:
        import traceback
        case(nm + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
        clean(before)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{nm} {time.time() - t0:.1f} s\n")

left = sorted(o.name for o in bpy.data.objects if o.name not in before)
for n_, ok_, i_ in OUT:
    print(("STRESS PASS " if ok_ else "STRESS FAIL ") + n_ + ("" if ok_ else f"  [{str(i_)[:1500]}]"))
print(f"STRESS {sum(o for _n, o, _i in OUT)} passed, {sum(not o for _n, o, _i in OUT)} failed; left behind: {left}")
