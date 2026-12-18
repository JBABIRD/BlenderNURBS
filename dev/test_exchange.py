# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore Exchange (import / export only) in a Blender window of its own, without Surfcore Surfacing:

    python dev/test_exchange.py [folder or files]       the checks, then imports of the files given (counts and times)

dev/release.py runs the checks before every package.
"""
import os
import sys

if "bpy" not in sys.modules and __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import release
    files, with_wire = [a for a in sys.argv[1:] if a != "--wire"], "--wire" in sys.argv
    if files:
        os.environ["SURFCORE_EXCHANGE_FILES"] = os.pathsep.join(os.path.abspath(a) for a in files)
    if with_wire:
        os.environ["SURFCORE_WIRE"] = "1"
    print(release.smoke_in_window("test_exchange.py", release.load_local(), edition="surfcore_exchange", wire=with_wire))
    sys.exit(0)

import glob
import tempfile
import time

import bpy
import numpy as np
from mathutils import Matrix

M = "bl_ext.user_default.surfcore_exchange"
x = sys.modules[M]
cad = x.cad
WIRE = bool(os.environ.get("SURFCORE_WIRE"))                  # python dev/test_exchange.py --wire: with .wire, which the add-on does not have
if WIRE:
    import importlib
    importlib.import_module(M + ".exchange_wireio").register()
    wire = sys.modules[M + ".wirefile"]
ROOT = os.environ["SURFCORE_ROOT"].replace("\\", "/")         # set by release.smoke_in_window
RES = [0, 0]
TMP = tempfile.mkdtemp(prefix="surfcore_exchange_test_")


def check(name, ok, info=""):
    RES[0 if ok else 1] += 1
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{info}]"))


def clear():
    # (one by one, removing the 29 496 objects of a large file took longer than ten minutes)
    for data in (bpy.data.objects, bpy.data.collections, bpy.data.meshes, bpy.data.materials):
        bpy.data.batch_remove(list(data))


def load(path, **kw):
    op = bpy.ops.surfcore_exchange.import_wire if path.lower().endswith(".wire") else bpy.ops.surfcore_exchange.import_cad
    return op('EXEC_DEFAULT', filepath=path, **kw)


def surfaces():
    return [o for o in bpy.data.objects if cad.FOREIGN_SURF in o]


def area(lp):
    P = np.array(lp)[:, :2]
    return abs(0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - P[:, 1] * np.roll(P[:, 0], -1))))


def state():
    """Everything a round trip must bring back, by object name."""
    out = {}
    for o in bpy.data.objects:
        if cad.FOREIGN_SURF in o:
            g, loops = cad._foreign_surface(o)
            geom = [g[0], g[1], g[4], g[5], g[2], g[3], g[6], g[7] or [1.0] * len(g[6])]
            trim = sorted(round(area(lp), 5) for lp in loops or [])
        elif cad.FOREIGN_CURVE in o:
            g = cad._foreign_curve(o)
            geom, trim = [g[0], g[1], g[2], g[3] or [1.0] * len(g[2])], []
        else:
            continue
        layer = o.users_collection[0]
        col = x.colour_of(o)
        out[o.name] = (geom, trim, (layer.get(cad.LAYER_KEY) or "", (cad._group_of(o) or o).name if cad._group_of(o) else "",
                                    tuple(round(c, 2) for c in col[0]) if col else None, o.hide_get()))
    return out


def same(a, b, tol):
    """What differs between two states (nothing: equal within tol scene units)."""
    if set(a) != set(b):
        return f"names {sorted(set(a) ^ set(b))[:6]}"
    for n in a:
        (g, t, s), (h, u, r) = a[n], b[n]
        if s != r:
            return f"{n}: {s} / {r}"
        if len(t) != len(u) or any(abs(p - q) > 2e-3 * max(p, 1e-9) + 2e-5 for p, q in zip(t, u)):
            return f"{n}: trim {t} / {u}"
        for p, q in zip(g, h):
            p, q = np.array(p, dtype=float), np.array(q, dtype=float)
            if p.shape != q.shape or np.abs(p - q).max() > tol:
                return f"{n}: {p.shape} {q.shape} {np.abs(p - q).max() if p.shape == q.shape else ''}"
    return ""


def t_test_files():
    """Every test part of the Rust core and of alias_check: as many surfaces as the reader finds, each one displayed."""
    bad, n = [], 0
    for p in sorted(glob.glob(ROOT + "/surfcore/tests/data_*.igs") + glob.glob(ROOT + "/surfcore/tests/data_*.stp")
                    + glob.glob(ROOT + "/alias_check/*.igs")):
        clear()
        r = x.sc.read_step_structured(p) if p.endswith(".stp") else x.sc.read_iges_structured(p)
        res = load(p) if r[0] or r[1] or r[4][6] else {'FINISHED'}
        obs = surfaces()
        if res != {'FINISHED'} or len(obs) != len(r[0]) or any(not len(o.data.polygons) for o in obs) \
                or sum(cad.FOREIGN_CURVE in o for o in bpy.data.objects) != len(r[1]):
            bad.append((os.path.basename(p), res, len(obs), len(r[0])))
        n += 1
    check(f"Import of {n} IGES and STEP test files: every surface and curve is there and displayed", not bad and n > 25, (n, bad))


def t_iges():
    """IGES out and in again: names, layers, groups, colours, hidden objects, CVs and trims."""
    for name in ("90_structured", "40_tray_trimmed_test_part", "91_structured_levels"):
        clear()
        load(f"{ROOT}/alias_check/{name}.igs")
        a = state()
        out = os.path.join(TMP, name + ".igs")
        r = bpy.ops.surfcore_exchange.export_iges('EXEC_DEFAULT', filepath=out, scope="ALL")
        clear()
        load(out)
        d = same(a, state(), 1e-8)
        check(f"IGES round trip of {name}: {len(a)} objects", r == {'FINISHED'} and len(a) > 0 and not d, d)
    clear()
    load(f"{ROOT}/alias_check/92_brep_shells.igs")
    n = len(surfaces())
    out = os.path.join(TMP, "shells.igs")
    bpy.ops.surfcore_exchange.export_iges('EXEC_DEFAULT', filepath=out, scope="ALL", shells=True)
    text = open(out, encoding="ascii").read()
    shells = {o.get(x.SHELL_KEY) for o in surfaces()}
    clear()
    load(out)
    check("IGES shells as B-rep: written as solids or shells, the same faces in as many shells again",
          "     514 " in text and len(surfaces()) == n and len({o.get(x.SHELL_KEY) for o in surfaces()}) == len(shells) and None not in shells,
          (n, len(surfaces()), shells))


def t_step():
    """STEP out and in again: names, groups, colours, CVs and trims; layers in folders become collections in collections."""
    for name in ("90_structured", "40_tray_trimmed_test_part"):
        clear()
        load(f"{ROOT}/alias_check/{name}.igs")
        a = {o.name: (len(o[cad.FOREIGN_CV]), cad.FOREIGN_TRIM in o, o.parent.name if o.parent and o.parent.parent else "file") for o in surfaces()}
        out = os.path.join(TMP, name + ".stp")
        r = bpy.ops.surfcore_exchange.export_step('EXEC_DEFAULT', filepath=out, scope="ALL")
        clear()
        load(out)
        b = {o.name: (len(o[cad.FOREIGN_CV]), cad.FOREIGN_TRIM in o, o.parent.name if o.parent and o.parent.parent else "file") for o in surfaces()}
        check(f"STEP round trip of {name}: {len(a)} surfaces", r == {'FINISHED'} and len(a) > 0 and a.keys() == b.keys()
              and all(a[n][0] == b[n][0] and a[n][2] == b[n][2] for n in a), {n: (a.get(n), b.get(n)) for n in a if a.get(n) != b.get(n)})
    clear()
    load(f"{ROOT}/alias_check/90_structured.igs")
    up = bpy.data.collections.new("FOLDER")
    bpy.context.scene.collection.children.link(up)
    c = next(c for c in surfaces()[0].users_collection)
    bpy.context.scene.collection.children.unlink(c)
    up.children.link(c)
    was, out = c.name, os.path.join(TMP, "folder.stp")
    bpy.ops.surfcore_exchange.export_step('EXEC_DEFAULT', filepath=out, scope="ALL")
    clear()
    load(out)
    up = bpy.data.collections.get("FOLDER")
    check("STEP: a layer in a folder comes back in it", up is not None and [c.name for c in up.children] == [was], up and [c.name for c in up.children])


def t_moved():
    """An object turned, scaled and moved, also with the transform applied to the mesh: the NURBS goes along."""
    for apply in (False, True):
        clear()
        load(f"{ROOT}/alias_check/40_tray_trimmed_test_part.igs")
        before = {o.name: np.array(cad._foreign_surface(o)[0][6]) for o in surfaces()}
        T = Matrix.Translation((0.3, -0.2, 0.1)) @ Matrix.Rotation(0.7, 4, (1, 2, 3)) @ Matrix.Diagonal((1.5, 0.5, 2.0, 1.0))
        for o in surfaces():
            o.parent = None
            o.matrix_world = T
        bpy.context.view_layer.update()
        if apply:
            for o in surfaces():
                o.data.transform(T)
                o.matrix_world = Matrix.Identity(4)
            bpy.context.view_layer.update()
        N = np.array(T)
        d = max(float(np.abs(np.array(cad._foreign_surface(o)[0][6]) - (before[o.name] @ N[:3, :3].T + N[:3, 3])).max()) for o in surfaces())
        check("Moved, turned and scaled" + (", transform applied" if apply else "") + ": the CVs go along", len(before) > 0 and d < 1e-6, d)
    ob = surfaces()[0]
    P = np.array(ob[cad.FOREIGN_CV])
    ob.data.vertices.add(1)
    check("An edited mesh: the surface is written as imported", np.allclose(np.array(cad._foreign_surface(ob)[0][6]).reshape(-1), P))


def t_blender_curves():
    clear()
    cu = bpy.data.curves.new("XC", 'CURVE')
    cu.dimensions = '3D'
    sp = cu.splines.new('NURBS')
    sp.points.add(4)
    for i, p in enumerate(sp.points):
        p.co = (i * 0.01, (i % 2) * 0.01, 0.0, 1.0)
    sp.order_u, sp.use_endpoint_u = 4, True
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("XC", cu))
    cube = bpy.data.objects.new("XMesh", bpy.data.meshes.new("XMesh"))
    bpy.context.scene.collection.objects.link(cube)
    bpy.context.view_layer.update()
    out = os.path.join(TMP, "native.igs")
    bpy.ops.surfcore_exchange.export_iges('EXEC_DEFAULT', filepath=out, scope="ALL")
    clear()
    load(out)
    g = [cad._foreign_curve(o) for o in bpy.data.objects if cad.FOREIGN_CURVE in o]
    check("A Blender NURBS curve is exported, a mesh is not", len(g) == 1 and g[0][0] == 3 and np.allclose(g[0][2][1], (0.01, 0.01, 0)), g)


def t_options():
    """Curves, Layers and groups, Colours as materials off; Keep numbers; a millimetre scene; several files; a broken file."""
    p = f"{ROOT}/alias_check/90_structured.igs"
    clear()
    load(p)
    mats, size = len(bpy.data.materials), np.abs(np.array(surfaces()[0][cad.FOREIGN_CV])).max()
    name = surfaces()[0].name
    clear()
    load(p, structure=False, materials=False, curves=False, units="KEEP")
    big = np.abs(np.array(bpy.data.objects[name][cad.FOREIGN_CV])).max()
    check("Options: no layers, groups, curves and materials, numbers kept", mats > 0 and not bpy.data.materials
          and len(bpy.data.collections) == 1 and all(o.type == 'MESH' and cad.FOREIGN_SURF in o for o in bpy.data.objects)
          and abs(big / size - 1000) < 1e-6, (mats, list(bpy.data.collections), big / size))
    clear()
    us = bpy.context.scene.unit_settings
    us.scale_length = 0.001
    try:
        load(p)
        a, mm = state(), np.abs(np.array(bpy.data.objects[name][cad.FOREIGN_CV])).max()
        out = os.path.join(TMP, "mm.igs")
        bpy.ops.surfcore_exchange.export_iges('EXEC_DEFAULT', filepath=out, scope="ALL")
        clear()
        load(out)
        d = same(a, state(), 1e-6)
        check("Millimetre scene: 1 mm is 1 unit, round trip", abs(mm / size - 1000) < 1e-3 and not d, (mm / size, d))
    finally:
        us.scale_length = 1.0
    clear()
    r = load("", directory=ROOT + "/alias_check", files=[{"name": "00_surface_unaligned.igs"}, {"name": "10_curve_G2.igs"}])
    check("Several files at once", r == {'FINISHED'} and sum(bool(o.get(cad.FILE_KEY)) for o in bpy.data.objects) == 2)
    bad = os.path.join(TMP, "bad.stp")
    with open(bad, "w") as f:
        f.write("no STEP file")
    try:
        r = load(bad)
        msg = str(r)
    except RuntimeError as e:
        msg = str(e)
    check("A broken file gives a message, not a traceback", "CANCELLED" in msg or "cannot read" in msg, msg)


def t_wire():
    """Alias wire files; without a fitting Alias only the message."""
    le = os.path.join(TMP, "le.wire")
    with open(le, "wb") as f:
        f.write(b"\x8fStudioPacketFile\nproduct LearningEdition\nrelease 2027.0.0.F\n")
    try:
        load(le)
        msg = ""
    except RuntimeError as e:
        msg = str(e)
    check("Wire: a file of the Learning Edition is refused with the reason", "Learning Edition" in msg, msg)
    if not any(wire._version(f) >= (2027, 1) for f in wire.installs()):
        print("  (no Alias 2027.1 here: wire round trip not tested)")
        return
    for name in ("90_structured", "40_tray_trimmed_test_part"):
        clear()
        load(f"{ROOT}/alias_check/{name}.igs")
        lay = next((c for c in bpy.data.collections if c.get(cad.LAYER_KEY)), None)
        if lay is not None:
            lay[wire.SYMM_KEY] = "X"
        surfaces()[0][wire.OPPOSITE_KEY] = 1
        for o in bpy.data.objects:              # (a curve has no shader in Alias, so a wire file keeps no colour for it)
            if cad.FOREIGN_CURVE in o:
                o.color = (1.0, 1.0, 1.0, 1.0)
        a, flipped = state(), surfaces()[0].name
        files = {o.name for o in bpy.data.objects if o.get(cad.FILE_KEY)}
        out = os.path.join(TMP, name + ".wire")
        r = bpy.ops.surfcore_exchange.export_wire('EXEC_DEFAULT', filepath=out, scope="ALL")
        clear()
        r2 = load(out)
        d = same(a, state(), 1e-8)
        back = next((c for c in bpy.data.collections if lay is not None and c.get(wire.SYMM_KEY) == "X"), None)
        ob = bpy.data.objects.get(flipped)
        check(f"Wire round trip of {name}: {len(a)} objects, a symmetric layer, the visual orientation", r == r2 == {'FINISHED'} and not d
              and (lay is None or back is not None) and ob is not None and bool(ob.get(wire.OPPOSITE_KEY))
              and sum(bool(o.get(wire.OPPOSITE_KEY)) for o in bpy.data.objects) == 1, (r, r2, d, files))
    # collections in collections: layer folders, subfolders, layers, also empty ones, in their order
    clear()
    load(f"{ROOT}/alias_check/40_tray_trimmed_test_part.igs")
    one = surfaces()[0]
    root_coll = bpy.context.scene.collection

    def coll(name, up):
        c = bpy.data.collections.new(name)
        up.children.link(c)
        return c

    def tree(c):
        return [(cad.layer_name(x), sum(cad.FOREIGN_SURF in o for o in x.objects), tree(x)) for x in c.children]
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    car = coll("Car", root_coll)
    body = coll("Body", car)
    roof, _empty, doors = coll("Roof", body), coll("Empty layer", body), coll("Doors", body)
    left = coll("Left", doors)
    for n, c in (("a", roof), ("b", left), ("c", coll("Alpha", root_coll))):
        ob = one.copy()
        ob.name = "tree_" + n
        c.objects.link(ob)
    for o in [o for o in bpy.data.objects if not o.name.startswith("tree_")]:
        bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    want = tree(root_coll)
    out = os.path.join(TMP, "tree.wire")
    r = bpy.ops.surfcore_exchange.export_wire('EXEC_DEFAULT', filepath=out, scope="ALL")
    clear()
    r2 = load(out)
    got = tree(root_coll)
    n = len(bpy.data.collections)
    load(out)
    check("Wire: collections in collections come back as layer folders and layers; a second import uses them again",
          r == r2 == {'FINISHED'} and got == want == [("Car", 0, [("Body", 0, [("Roof", 1, []), ("Empty layer", 0, []),
                                                                               ("Doors", 0, [("Left", 1, [])])])]), ("Alpha", 1, [])]
          and len(bpy.data.collections) == n, (want, got, n, len(bpy.data.collections)))


def files(paths):
    for p in paths:
        for f in sorted(glob.glob(p + "/*"), key=os.path.getsize) if os.path.isdir(p) else [p]:
            if not f.lower().endswith((".igs", ".iges", ".stp", ".step", ".wire")):
                continue
            clear()
            t = time.time()
            try:
                r = load(f)
            except RuntimeError as e:
                r = str(e).strip()[:200]
            obs = surfaces()
            line = (f"{os.path.basename(f)}: {r}, {len(obs)} surfaces ({sum(cad.FOREIGN_TRIM in o for o in obs)} trimmed, "
                    f"{sum(not len(o.data.polygons) for o in obs)} not displayed), {sum(cad.FOREIGN_CURVE in o for o in bpy.data.objects)} "
                    f"curves, {len(bpy.data.collections)} layers, {time.time() - t:.1f} s")
            print(line)
            with open(os.path.join(tempfile.gettempdir(), "surfcore_exchange_test.log"), "a", encoding="utf-8") as g:
                g.write(line + "\n")


check("Only Surfcore Exchange is loaded, and it brings no panels or handlers", "bl_ext.user_default.surfcore_surfacing" not in sys.modules
      and not any(h.__module__.startswith(M) for k in ("depsgraph_update_post", "load_post") for h in getattr(bpy.app.handlers, k))
      and not any(c.__module__.startswith(M) for c in bpy.types.Panel.__subclasses__()))
check("No Alias .wire in the add-on", WIRE or (not hasattr(bpy.types, "SURFCOREX_OT_export_wire") and not os.path.exists(os.path.join(os.path.dirname(x.__file__), "wirefile.py"))))
for fn in (t_test_files, t_iges, t_step, t_moved, t_blender_curves, t_options) + ((t_wire,) if WIRE else ()):
    try:
        fn()
    except Exception as e:
        import traceback
        check(fn.__name__ + " (no exception)", False, f"{e!r} {traceback.format_exc(limit=-4)}")
if os.environ.get("SURFCORE_EXCHANGE_FILES"):
    files(os.environ["SURFCORE_EXCHANGE_FILES"].split(os.pathsep))
clear()
import shutil
shutil.rmtree(TMP, ignore_errors=True)
print(f"{RES[0]} passed, {RES[1]} failed; objects left: {sorted(o.name for o in bpy.data.objects)}")
