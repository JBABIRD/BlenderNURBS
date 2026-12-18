# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias .wire import and export, in a Blender window of its own:  python dev/test_wire.py [folder with .wire files]

Needs an installed Alias. Exports objects made here, imports the file again and compares; then imports the .wire files of the
folder given (Autodesk's samples lie under "Dynamo/Sample Files" of every Alias) and prints counts and times.
"""
import json
import os
import shutil
import sys
import time

if "bpy" not in sys.modules and __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import release
    if len(sys.argv) > 1:
        os.environ["SURFCORE_WIRE_SAMPLES"] = os.path.abspath(sys.argv[1])
    print(release.smoke_in_window("test_wire.py", release.load_local(), wire=True))
    sys.exit(0)

import importlib
import tempfile

import bpy
import numpy as np

M = "bl_ext.user_default.surfcore_surfacing"
root = sys.modules[M]
importlib.import_module(M + ".wireio").register()          # (not part of the add-on: surfcore-wire/README.md)
wio, wf, cadio, imp, crv, visual, symm, lay = (sys.modules[M + "." + n] for n in
                                      ("wireio", "wirefile", "cadio", "importing", "curves", "visual", "layersymm", "layers"))
sc = root.sc
RES = [0, 0]
LOG = os.path.join(tempfile.gettempdir(), "surfcore_wire_test.log")
open(LOG, "w").close()


def check(name, ok, info=""):
    RES[0 if ok else 1] += 1
    line = ("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(info))
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:            # progress: surfcore_wire_test.log in the temp folder
        f.write(time.strftime("%H:%M:%S ") + line + "\n")


def note(text):
    print(text)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(text + "\n")


def new_names(before):
    return [o for o in bpy.data.objects if o.name not in before]


def round_trip():
    ctx = bpy.context
    k = 1.0 / root.mm_per_unit(ctx.scene)                 # mm in scene units
    layer = imp.layer_collection(ctx, "WT_layer", (0.2, 0.4, 0.8))
    symm.symmetry_on(ctx.scene, layer, "Y")
    folder = bpy.data.collections.new("WT_folder")
    folder[lay.FOLDER_KEY] = True
    ctx.scene.collection.children.link(folder)
    lay.move_collection(ctx.scene, layer, folder)
    outer = imp.new_group(ctx, "WT_outer")
    inner = imp.new_group(ctx, "WT_inner", outer)

    def surface(name, surf, coll, loops=None):
        ob = root.create_cage(name, surf, [coll])
        if loops:
            ob[imp.TRIM_KEY] = json.dumps({"loops": loops})
        root.rebuild_display(ob)
        return ob

    def grid(f, nu, nv):
        return [tuple(c * k for c in f(i / (nu - 1), j / (nv - 1))) for i in range(nu) for j in range(nv)]
    bez = [0.0] * 4 + [1.0] * 4
    bump = grid(lambda u, v: (100 * u, 80 * v, 30 * u * (1 - u) * 4 * v), 4, 4)
    hole = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]]
    made = {}
    made["WT_plain"] = surface("WT_plain", (3, 3, bez, bez, 4, 4, bump, None), ctx.scene.collection)
    made["WT_trim"] = surface("WT_trim", (3, 3, bez, bez, 4, 4, bump, None), layer,
                              [[[0.1, 0.1], [0.9, 0.15], [0.8, 0.9], [0.2, 0.8]], hole])
    r = 0.5 ** 0.5                                        # a quarter cylinder: rational, two spans along it
    arc = [((50, 0), 1.0), ((50, 50), r), ((0, 50), 1.0)]
    cyl = [(x * k, y * k, z * k) for (x, y), _w in arc for z in (0.0, 20.0, 60.0)]
    made["WT_arc"] = surface("WT_arc", (2, 1, [0.0, 0, 0, 1, 1, 1], [0.0, 0, 0.3, 1, 1], 3, 3, cyl,
                                        [w for _p, w in arc for _z in range(3)]), ctx.scene.collection)
    for ob, g in ((made["WT_plain"], outer), (made["WT_trim"], inner)):
        imp._parent(ob, g)
    visual.set_opposite(made["WT_arc"], True)
    cadio.apply_color(made["WT_trim"], (0.8, 0.1, 0.2), "WT_red")
    deg5 = (5, [0.0] * 6 + [0.4] + [1.0] * 6, [(i * 10 * k, (i % 3) * 5 * k, i * i * k) for i in range(7)], None)
    c = crv.new_curve_object(ctx, "WT_curve", "IMPORT", deg5[2][0])
    crv.write_curve(c, (deg5[0], deg5[1], root.to_local(c, deg5[2]), None), controls=False)
    crv.rebuild_display(c)
    me = bpy.data.meshes.new("WT_mesh")
    me.from_pydata([(0, 0, 0), (10 * k, 0, 0), (10 * k, 10 * k, 0), (0, 10 * k, 5 * k)], [], [(0, 1, 2, 3)])
    m = bpy.data.objects.new("WT_mesh", me)
    ctx.scene.collection.objects.link(m)
    ctx.view_layer.update()
    made["WT_arc"].hide_set(True)
    want = {n: root.surface_tuple(o, world=True) for n, o in made.items()}
    want_c = crv.curve_tuple(c, world=True)
    path = os.path.join(tempfile.mkdtemp(prefix="wire_test_"), "t\u00e4st file.wire")      # an umlaut and a space in the name
    t = time.time()
    if os.environ.get("SURFCORE_WIRE_KEEP"):             # the text the helper gets, for looking into
        its, _s, lv = cadio.collect(list(ctx.view_layer.objects), ctx.scene, True)
        wio.write_text(os.environ["SURFCORE_WIRE_KEEP"], ctx, its, list(ctx.view_layer.objects), lv, True, 1.0 / k, True, cadio.object_color)
    res = bpy.ops.surfcore.export_wire('EXEC_DEFAULT', filepath=path, scope="ALL", meshes=True)
    check("Wire export runs", res == {'FINISHED'} and os.path.getsize(path) > 1000, res)
    print("  export", round(time.time() - t, 1), "s; stamp:", wio.stamp(path))
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for cc in [x for x in bpy.data.collections]:
        bpy.data.collections.remove(cc)
    res = bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=path)
    check("Wire import runs", res == {'FINISHED'}, res)
    ob = bpy.data.objects
    check("Names come back", all(n in ob for n in (*want, "WT_curve", "WT_mesh", "WT_outer", "WT_inner")), sorted(o.name for o in ob))

    def far(a, b):                                        # largest distance of two surfaces / curves over a grid, in mm
        g = [i / 11 for i in range(12)]
        if len(a) == 8:
            uv = [(u, v) for u in g for v in g]
            A, B = (np.array(sc.surface_eval(x, uv)[0]) for x in (a, b))
        else:
            A, B = (np.array([sc.curve_eval(x, t)[0] if hasattr(sc, "curve_eval") else (0, 0, 0) for t in g]) for x in (a, b))
        return float(np.abs(A - B).max()) / k
    for n, w in want.items():
        got = root.surface_tuple(ob[n], world=True)
        check(f"{n}: degrees, knots, CVs and weights", got[:2] == w[:2] and got[4:6] == w[4:6]
              and np.allclose(got[2], w[2]) and np.allclose(got[3], w[3]) and np.abs(np.array(got[6]) - np.array(w[6])).max() / k < 1e-4
              and np.allclose(got[7] or 1.0, w[7] or 1.0) and far(got, w) < 1e-4, (got[:6], far(got, w)))
    gc = crv.curve_tuple(ob["WT_curve"], world=True)
    check("Curve: degree, knots, CVs", gc[0] == 5 and np.allclose(gc[1], want_c[1])
          and np.abs(np.array(gc[2]) - np.array(want_c[2])).max() / k < 1e-4, gc)
    loops = json.loads(ob["WT_trim"][imp.TRIM_KEY])["loops"] if imp.TRIM_KEY in ob["WT_trim"] else []

    def area(lp):
        P = np.array(lp)[:, :2]
        return abs(0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - P[:, 1] * np.roll(P[:, 0], -1)))
    areas = sorted(area(lp) for lp in loops)
    check("Trim with its hole", len(areas) == 2 and abs(areas[0] - 0.04) < 1e-5 and abs(areas[1] - 0.5075) < 1e-5,
          (areas, [len(lp) for lp in loops]))
    check("Untrimmed stays untrimmed", imp.TRIM_KEY not in ob["WT_plain"] and imp.TRIM_KEY not in ob["WT_arc"])
    check("Groups nest", ob["WT_trim"].parent is ob["WT_inner"] and ob["WT_inner"].parent is ob["WT_outer"]
          and ob["WT_plain"].parent is ob["WT_outer"], (ob["WT_trim"].parent, ob["WT_inner"].parent, ob["WT_plain"].parent))
    ly = next((x for x in bpy.data.collections if x.get(imp.LAYER_KEY) == "WT_layer"), None)
    check("Layer, its colour and symmetry", ly is not None and ob["WT_trim"].name in ly.objects and ly.get(symm.SYMM_KEY) == "Y"
          and np.allclose(list(ly["sc_layer_color"]), (0.2, 0.4, 0.8), atol=3e-3), ly and dict(ly.items()))
    fo = bpy.data.collections.get("WT_folder")
    check("Layer folder", fo is not None and fo.get(lay.FOLDER_KEY) and ly.name in fo.children, fo and list(fo.children))
    check("Only that object is on the layer", [o.name for o in ly.objects if o.type == 'MESH' and "sc_display" not in o] == ["WT_trim"],
          [o.name for o in ly.objects])
    mat = bpy.data.materials.get(ob["WT_trim"].get(cadio.COLOR_MAT_KEY, ""))
    check("Colour", mat is not None and mat.name.startswith("WT_red")
          and np.allclose(cadio.material_rgb(mat), (0.8, 0.1, 0.2), atol=3e-3), mat and cadio.material_rgb(mat))
    check("Objects without a colour get none", all(not ob[n].get(cadio.COLOR_MAT_KEY) for n in ("WT_plain", "WT_arc"))
          and not ob["WT_mesh"].data.materials, [ob[n].get(cadio.COLOR_MAT_KEY) for n in ("WT_plain", "WT_arc")])
    check("Opposite flag and hidden", visual.opposite(ob["WT_arc"]) and not visual.opposite(ob["WT_plain"])
          and ob["WT_arc"].hide_get() and not ob["WT_plain"].hide_get())
    V = np.array([tuple(v.co) for v in ob["WT_mesh"].data.vertices]) / k
    check("Mesh", len(ob["WT_mesh"].data.polygons) == 2 and np.allclose(sorted(map(tuple, V.round(3).tolist())),
                                                                       [(0, 0, 0), (0, 10, 5), (10, 0, 0), (10, 10, 0)], atol=1e-3), V)
    bpy.context.view_layer.update()
    return path


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)


def tree(coll=None, objects=True):
    """The collections under `coll` in their order: [(name, the objects in it, what lies in it)]."""
    coll = coll or bpy.context.scene.collection
    return [(wf.layer_name(c), sorted(o.name.split(".")[0] for o in c.objects if "sc_display" not in o) if objects else [], tree(c, objects))
            for c in coll.children if not c.name.startswith(wf.PICTURES)]


def structure():
    """Ordinary Blender collections in collections -> Alias' layer folders, subfolders and layers -> the same collections."""
    ctx, sce = bpy.context, bpy.context.scene
    clear()
    k = 1.0 / root.mm_per_unit(sce)

    def coll(name, up=None):
        c = bpy.data.collections.new(name)
        (up or sce.collection).children.link(c)
        return c

    def plate(name, c):
        ob = root.create_cage(name, (1, 1, [0.0, 0, 1, 1], [0.0, 0, 1, 1], 2, 2,
                                     [(x * k, y * k, 0.0) for x in (0, 100) for y in (0, 100)], None), [c])
        root.rebuild_display(ob)
        return ob
    default = coll("Collection")
    car = coll("Car")
    body = coll("Body", car)
    doors = coll("Doors", body)
    outer, inner = coll("Outer", doors), coll("Inner", doors)
    coll("Empty layer", doors)                            # (no objects and no collections: a layer)
    roof = coll("Roof", body)
    glass = coll("Glass", car)                             # objects and a collection in it
    tint = coll("Tint", glass)
    zeta, alpha = coll("Zeta"), coll("Alpha")              # not in alphabetical order
    scan = coll("Scan", car)                               # only a mesh on it
    nothing = coll("Nothing yet", car)
    nothing["sc_folder"] = True                            # an empty folder (Layers > New Folder)
    for n, c in (("p_default", default), ("p_outer", outer), ("p_inner", inner), ("p_roof", roof), ("p_glass", glass), ("p_tint", tint),
                 ("p_zeta", zeta), ("p_alpha", alpha)):
        plate(n, c)
    me = bpy.data.meshes.new("p_scan")
    me.from_pydata([(0, 0, 0), (k, 0, 0), (0, k, 0)], [], [(0, 1, 2)])
    scan.objects.link(bpy.data.objects.new("p_scan", me))
    outer.name = "Outer skin"                              # renamed in the Outliner after an import
    outer["sc_layer"] = "Outer"
    zeta.hide_select = True
    ctx.view_layer.update()
    lay._layer_collection(ctx.view_layer, doors).hide_viewport = True
    lay._layer_collection(ctx.view_layer, alpha).hide_viewport = True
    folder = tempfile.mkdtemp(prefix="wire_test_")
    path, part, again = (os.path.join(folder, n) for n in ("tree.wire", "part.wire", "again.wire"))
    res = bpy.ops.surfcore.export_wire('EXEC_DEFAULT', filepath=path, scope="ALL", meshes=True)
    for o in ctx.view_layer.objects:
        o.select_set(False)
    bpy.data.objects["p_roof"].select_set(True)
    res2 = bpy.ops.surfcore.export_wire('EXEC_DEFAULT', filepath=part, scope="SELECTED")
    if os.environ.get("SURFCORE_WIRE_TREE"):             # keep the file, to open it in Alias
        shutil.copyfile(path, os.environ["SURFCORE_WIRE_TREE"])
    check("Structure: exports run", res == res2 == {'FINISHED'}, (res, res2))
    want = [("Car", [], [("Body", [], [("Doors", [], [("Outer skin", ["p_outer"], []), ("Inner", ["p_inner"], []), ("Empty layer", [], [])]),
                                       ("Roof", ["p_roof"], [])]),
                         # an Alias folder holds no objects: those of "Glass" lie on a layer of its name in it (Alias numbers it)
                         ("Glass", [], [("Glass#2", ["p_glass"], []), ("Tint", ["p_tint"], [])]),
                         ("Scan", ["p_scan"], []), ("Nothing yet", [], [])]),
            ("Zeta", ["p_zeta"], []), ("Alpha", ["p_alpha"], [])]
    clear()
    coll("Collection")
    ctx.view_layer.active_layer_collection = ctx.view_layer.layer_collection.children[0]
    bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=path)
    got = tree()
    check("Structure: collections in collections come back as they were, in their order, with empty layers and folders",
          got == [("Collection", ["p_default"], [])] + want, got)
    by = {wf.layer_name(c): c for c in bpy.data.collections}

    def eye(n):
        return not lay._layer_collection(ctx.view_layer, by[n]).hide_viewport
    check("Structure: only the folder and the layer that were hidden are hidden, what lies in the folder is not marked itself",
          [n for n in by if not eye(n)] == [n for n in by if n in ("Doors", "Alpha")], [n for n in by if not eye(n)])
    check("Structure: folders and layers are told apart", {n for n, c in by.items() if lay.is_folder(c)} == {"Car", "Body", "Doors", "Glass", "Nothing yet"},
          {n for n, c in by.items() if lay.is_folder(c)})
    check("Structure: a layer that cannot be selected comes back as Reference", lay.layer_state(by["Zeta"]) == "REFERENCE" and by["Zeta"].hide_select
          and lay.layer_state(by["Roof"]) == "PICKABLE", lay.layer_state(by["Zeta"]))
    n_coll, shape = len(bpy.data.collections), tree(objects=False)
    bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=path)
    check("Structure: a second import goes onto the same layers", len(bpy.data.collections) == n_coll and tree(objects=False) == shape
          and len(by["Roof"].objects) == 4, (len(bpy.data.collections), n_coll, tree(objects=False)))
    clear()
    bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=path)
    bpy.ops.surfcore.export_wire('EXEC_DEFAULT', filepath=again, scope="ALL", meshes=True)
    clear()
    bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=again)
    check("Structure: the same after a second round trip", tree() == want, tree())
    clear()
    bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=part)
    check("Structure: Selected writes the object's layer and the folders around it only",
          tree() == [("Car", [], [("Body", [], [("Roof", ["p_roof"], [])])])], tree())
    clear()


def learning_edition():
    p = os.path.join(tempfile.mkdtemp(prefix="wire_test_"), "le.wire")
    with open(p, "wb") as f:
        f.write(b"\x8fStudioPacketFile\nproduct LearningEdition\nrelease 2027.0.0.F\n")
    try:
        bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=p)
        msg = "no error"
    except RuntimeError as e:
        msg = str(e)
    check("A Learning Edition file is refused with its reason", "Learning Edition" in msg, msg)
    real, wf.installs = wf.installs, lambda: []
    try:
        wf.run_helper("read", p, p + ".txt", cwd=os.path.dirname(p))
        msg = "no error"
    except wf.WireError as e:
        msg = str(e)
    finally:
        wf.installs = real
    check("Without a fitting Alias the message says what is needed", wf.NEEDS_ALIAS in msg, msg)


def samples(folder):
    for name in sorted(os.listdir(folder), key=lambda n: os.path.getsize(os.path.join(folder, n))):
        if not name.lower().endswith(".wire"):
            continue
        before = {o.name for o in bpy.data.objects}
        t = time.time()
        try:
            res = bpy.ops.surfcore.import_wire('EXEC_DEFAULT', filepath=os.path.join(folder, name))
        except RuntimeError as e:
            check("Import " + name, False, e)
            continue
        obs = new_names(before)
        surfs = [o for o in obs if root.is_surface(o)]
        empty = [o.name for o in surfs if root.display_child(o) is None or not len(root.display_child(o).data.polygons)]
        check("Import " + name, res == {'FINISHED'} and not empty, (res, len(empty), empty[:5]))
        note(f"  {len(surfs)} surfaces, {sum(imp.TRIM_KEY in o for o in surfs)} trimmed, {sum(crv.is_sc_curve(o) for o in obs)} curves, "
              f"{len([c for c in bpy.data.collections])} layers, {time.time() - t:.1f} s")
        for o in obs:
            bpy.data.objects.remove(o)
        for c in list(bpy.data.collections):
            bpy.data.collections.remove(c)


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
round_trip()
structure()
learning_edition()
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
if os.environ.get("SURFCORE_WIRE_SAMPLES"):
    samples(os.environ["SURFCORE_WIRE_SAMPLES"])
print(f"{RES[0]} passed, {RES[1]} failed")
