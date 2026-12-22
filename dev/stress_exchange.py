# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of IGES / STEP export and import (round trips), not a smoke check:

    python dev/run_checks.py --both --script dev/stress_exchange.py

Builds every kind of Surfcore object (trimmed with a hole, two trim regions, periodic, rational, degree 1 / 7, tiny / huge, curves,
a curve on surface, groups in groups, layers in layers, colours, a hidden object, a closed shell), writes IGES (plain and shells as
B-rep) and STEP (AP242, AP214), deletes the originals, reads the file back and compares object by object: degrees, CVs (1e-6 mm),
weights, knots (up to an affine map), trims (area in the normalised (u, v) square, number of loops), names, layer paths, group chains,
colours, hidden. Then the files in alias_check/*.igs: import, export, import, compare. Prints STRESS PASS / STRESS FAIL per case and
removes what it made."""
import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import bpy
import numpy as np

G = {"__name__": "__smoke__", "SMOKE_ONLY": ["__none__"]}
exec(compile(open(os.path.join(TREE, "dev", "smoke_test.py"), encoding="utf-8").read(), "smoke_test.py", "exec"), G)
k, ctx = G["k"], bpy.context
cm = sys.modules[M + ".curves"]
ce = sys.modules[M + ".curveedit"]
cadio = sys.modules[M + ".cadio"]
OUT = []
objs0 = {o.name for o in bpy.data.objects}
cols0 = {c.name for c in bpy.data.collections}
mats0 = {m.name for m in bpy.data.materials}
FOLDER = tempfile.mkdtemp(prefix="surfcore_stress_exchange_")
LOG = os.environ.get("STRESS_LOG") or os.path.join(tempfile.gettempdir(), "surfcore_stress.log")


def case(name, ok, info=""):
    OUT.append((name, bool(ok), info))


def guard(name, fn):
    import time
    t = time.time()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} start\n")
    try:
        fn()
    except Exception as e:
        case(name + " (no exception)", False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{name} {time.time() - t:.1f} s\n")


def clear():
    for o in [o for o in bpy.data.objects if o.name not in objs0]:
        bpy.data.objects.remove(o, do_unlink=True)
    for c in [c for c in bpy.data.collections if c.name not in cols0]:
        bpy.data.collections.remove(c)
    for m in [m for m in bpy.data.materials if m.name not in mats0 and m.users == 0]:
        bpy.data.materials.remove(m)


w = math.sqrt(0.5)
RING = [0.0] * 3 + [0.25] * 2 + [0.5] * 2 + [0.75] * 2 + [1.0] * 3
ROUND = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0)]
RW = [1, w, 1, w, 1, w, 1, w, 1]
K1, K3 = [0.0, 0.0, 1.0, 1.0], [0.0] * 4 + [1.0] * 4


def coll(name, up=None):
    c = bpy.data.collections.new(name)
    (up or ctx.scene.collection).children.link(c)
    return c


def group(name, up=None):
    g = bpy.data.objects.new(name, None)
    ctx.scene.collection.objects.link(g)
    g.parent = up
    return g


def srf(name, S, colls=None, up=None, loops=None, colour=None, shell=None):
    ob = root.create_cage(name, (S[0], S[1], S[2], S[3], S[4], S[5], [tuple(c * k for c in p) for p in S[6]], S[7]),
                          colls or [ctx.scene.collection])
    if loops:
        ob["sc_trim"] = json.dumps({"loops": loops})
    if shell is not None:
        ob["sc_shell"] = shell.name
    root.rebuild_display(ob)
    if up is not None:
        ob.parent = up
    if colour:
        mat = bpy.data.materials.get(colour[0]) or bpy.data.materials.new(colour[0])
        mat.diffuse_color = (*colour[1], 1.0)
        sys.modules[M + ".cadshare"]._ensure_principled(mat).inputs["Base Color"].default_value = (*colour[1], 1.0)
        ob["sc_color_material"] = mat.name
    return ob


def crv(name, deg, knots, pts, colls=None, up=None):
    ob = ce.new_curve(ctx, name, (deg, knots, [tuple(c * k for c in p) for p in pts], None))
    if colls:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        for c in colls:
            c.objects.link(ob)
    if up is not None:
        ob.parent = up
    return ob


def bumpy(i, j):
    Z = [[0, 18, 14, 2], [10, 34, 30, 8], [6, 28, 38, 12], [-8, 10, 16, 0]]
    return (100 * i / 3, 80 * j / 3, Z[i][j])


def build():
    """The scene; returns the names of the data objects."""
    body = coll("EX_Body")
    doors = coll("EX_Doors", body)
    other = coll("EX_Other")
    box = coll("EX_box")
    asm = group("EX_Asm")
    sub = group("EX_Sub", asm)
    S3 = (3, 3, K3, K3, 4, 4, [bumpy(i, j) for i in range(4) for j in range(4)], None)
    a = np.linspace(0, 2 * math.pi, 49)[:-1]
    hole = [[0.5 + 0.15 * math.cos(t), 0.5 - 0.12 * math.sin(t)] for t in a]       # clockwise
    srf("EX_trim_hole", S3, [doors], sub, [[[0.05, 0.05], [0.95, 0.1], [0.9, 0.95], [0.1, 0.9]], hole], ("EX_red", (0.6, 0.02, 0.02)))
    srf("EX_two_regions", (1, 1, K1, K1, 2, 2, [(x + 200, y, 0) for x in (0, 100) for y in (0, 50)], None), [body], asm,
        [[[0.05, 0.1], [0.45, 0.1], [0.45, 0.9], [0.05, 0.9]], [[0.55, 0.1], [0.95, 0.1], [0.95, 0.9], [0.55, 0.9]]])
    srf("EX_torus", (2, 2, RING, RING, 9, 9, [((100 + 30 * p) * x + 500, (100 + 30 * p) * y, 30 * q) for x, y in ROUND for p, q in ROUND],
                     [p * q for p in RW for q in RW]), [other], None, None, ("EX_blue", (0.05, 0.1, 0.7)))
    srf("EX_cyl", (2, 1, RING, K1, 9, 2, [(40 * x - 300, 40 * y, z) for x, y in ROUND for z in (0.0, 100.0)],
                   [q for q in RW for _ in range(2)]), [other], sub)
    K7 = [0.0] * 8 + [1.0] * 8
    srf("EX_d7", (7, 7, K7, K7, 8, 8, [(100 * i / 7, 100 * j / 7 + 300, 20 * math.sin(i * 0.9) * math.cos(j * 0.7))
                                       for i in range(8) for j in range(8)], None), [body])
    srf("EX_fold", (1, 1, [0.0, 0.0, 0.5, 1.0, 1.0], K1, 3, 2, [(x, y - 300, z) for x, z in ((0, 0), (50, 30), (100, 0)) for y in (0, 80)],
                    None), [body])
    # periodic (unclamped, uniform knots; the first three CV rows repeated at the end)
    n = 8
    ring = [(60 * math.cos(math.tau * i / n), 60 * math.sin(math.tau * i / n)) for i in range(n)]
    ring += ring[:3]
    kp = [float(i) for i in range(-3, n + 3 + 1)]
    srf("EX_periodic", (3, 1, kp, K1, n + 3, 2, [(x, y + 600, z) for x, y in ring for z in (0.0, 50.0)], None), [other])
    srf("EX_tiny", (1, 1, K1, K1, 2, 2, [(x * 0.01 + 900, y * 0.01, 0) for x in (0, 1) for y in (0, 1)], None))
    srf("EX_huge", (3, 1, K3, K1, 4, 2, [(1000 * i - 5000, 10000 * j, 300 * (i % 2)) for i in range(4) for j in range(2)], None))
    # curves
    crv("EX_c3", 3, [0, 0, 0, 0, 0.3, 0.55, 1, 1, 1, 1], [(0, 0, 50), (20, 10, 55), (40, -5, 60), (60, 15, 50), (80, 0, 45), (100, 5, 40)],
        [doors], sub)
    crv("EX_c7", 7, [0.0] * 8 + [1.0] * 8, [(10 * i, 5 * math.sin(i), 70) for i in range(8)], [body])
    crv("EX_c1", 1, [0, 0, 1, 2, 3, 3], [(0, 0, 90), (30, 0, 90), (30, 20, 90), (0, 20, 95)], [other], asm)
    cp = [(30 * math.cos(math.tau * i / 6), 30 * math.sin(math.tau * i / 6), 120) for i in range(6)]
    crv("EX_cperiodic", 3, [float(i) for i in range(-3, 6 + 3 + 1)], cp + cp[:3])
    # a curve on surface (Contour on the bumpy surface): written as its 3D curve
    plain = srf("EX_plain", (*S3[:6], [(x, y - 150, z) for x, y, z in S3[6]], None), [body])
    r, rows = G["_eval_cos"](bpy.ops.surfcore.contour, [plain], origin=(50 * k, 0, 0), normal=(1, 0, 0))
    for c, *_ in rows:
        c.name = "EX_cos"
    # hidden
    hid = srf("EX_hidden", (1, 1, K1, K1, 2, 2, [(x, y, -50) for x in (0, 30) for y in (0, 30)], None), [other])
    ctx.view_layer.update()
    hid.hide_set(True)
    for o in root.display_child(hid), :
        if o is not None:
            o.hide_set(True)
    # closed shell (unit box 20 mm)
    at = lambda i: (700 + 20 * (i & 1), 300 + 20 * (i >> 1 & 1), 20 * (i >> 2 & 1))
    for i, (p, q, r_, t) in enumerate([(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 4, 5), (2, 3, 6, 7), (0, 2, 4, 6), (1, 3, 5, 7)]):
        srf(f"EX_side{i}", (1, 1, K1, K1, 2, 2, [at(p), at(q), at(r_), at(t)], None), [box, other], None, None, None, box)
    ctx.view_layer.update()
    return [o.name for o in bpy.data.objects if o.name not in objs0 and (root.is_surface(o) or cm.is_sc_curve(o))]


def norm_knots(K):
    K = np.asarray(K, dtype=np.float64)
    return (K - K[0]) / (K[-1] - K[0])


def area(lp):
    P = np.asarray(lp, dtype=np.float64)[:, :2]
    return 0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))


def trim_info(o, ku, kv):
    if "sc_trim" not in o:
        return None
    loops = json.loads(o["sc_trim"])["loops"]
    du, dv = ku[-1] - ku[0], kv[-1] - kv[0]
    out = sorted(abs(area(np.asarray(lp, dtype=np.float64)[:, :2])) / (du * dv) for lp in loops)
    if len(out) == 1 and abs(out[0] - 1.0) < 1e-9:
        return None                         # the whole surface: the same as no trim
    return len(loops), out


def layer_path(o):
    path, c = [], next((c for c in o.users_collection if c.name != o.get("sc_shell")), None)
    while c is not None and c != ctx.scene.collection:
        path.insert(0, c.name)
        c = next((p for p in bpy.data.collections if c.name in p.children), None)
    return "/".join(path)


def group_chain(o):
    up, p = [], o.parent
    while p is not None:
        if p.name.startswith("EX_") or p.name.startswith("A_"):
            up.insert(0, p.name.split(".")[0])
        p = p.parent
    return "/".join(up)


def state(names=None, prefix="EX_"):
    """{base name: [record, ...]} of the data objects (names given, else every object whose name starts with prefix)."""
    ctx.view_layer.update()
    out = {}
    for o in bpy.data.objects:
        if o.name in objs0 or not (root.is_surface(o) or cm.is_sc_curve(o)):
            continue
        if names is not None and o.name not in names:
            continue
        if names is None and not o.name.startswith(prefix):
            continue
        col = cadio.object_color(o)
        rec = {"name": o.name.split(".")[0], "layer": layer_path(o), "groups": group_chain(o),
               "colour": tuple(round(c, 3) for c in col[0]) if col else None, "hidden": o.hide_get(), "shell": bool(o.get("sc_shell"))}
        if root.is_surface(o):
            S = root.surface_tuple(o, world=True)
            rec.update(kind="S", deg=(S[0], S[1]), n=(S[4], S[5]), P=np.array(S[6], dtype=np.float64) / k,
                       W=None if S[7] is None else np.array(S[7], dtype=np.float64), ku=norm_knots(S[2]), kv=norm_knots(S[3]),
                       trim=trim_info(o, S[2], S[3]))
        else:
            C = cm.curve_tuple(o, world=True)
            rec.update(kind="C", deg=C[0], n=len(C[2]), P=np.array(C[2], dtype=np.float64) / k, ku=norm_knots(C[1]))
        out.setdefault(rec["name"], []).append(rec)
    return out


def differ(a, b, tol=1e-6, area_tol=1e-6, fields=("layer", "groups", "colour", "hidden", "shell"), flat=False, turned=False):
    """Differences between two records (a: before, b: after). flat: IGES (levels have no folders; nested 402 groups are read
    flattened, as Alias reads them): only the innermost layer and group. Colour: an object without one takes its layer's on import
    (as Alias reads IGES), so only a colour the object had is compared. turned: a face may come back reversed in u (an IGES B-rep
    face turned against its surface normal, iges_write.brep_shell)."""
    d = []
    for f in ("kind", "deg", "n") + tuple(fields):
        x, y = a.get(f), b.get(f)
        if f in ("layer", "groups") and flat:
            x, y = (x or "").split("/")[-1], (y or "").split("/")[-1]
        if f == "layer":
            x, y = (x if x != "Collection" else ""), (y if y != "Collection" else "")    # level 0: the current collection
        if f == "colour" and x is None:
            continue
        if x != y:
            d.append((f, x, y))
    if a.get("kind") != b.get("kind") or a.get("n") != b.get("n"):
        return d
    e = float(np.abs(a["P"] - b["P"]).max())
    if turned and a.get("kind") == "S" and e > 0:
        nu, nv = a["n"]
        e = min(e, float(np.abs(a["P"].reshape(nu, nv, 3)[::-1].reshape(-1, 3) - b["P"]).max()))
    if e > tol * max(1.0, float(np.abs(a["P"]).max()) / 1000):
        d.append(("CV mm", e))
    for f in ("ku", "kv"):
        if f in a and (len(a[f]) != len(b[f]) or float(np.abs(a[f] - b[f]).max()) > 1e-9):
            d.append((f, list(np.round(a[f], 4)), list(np.round(b[f], 4))))
    if a.get("W") is not None or b.get("W") is not None:
        if a.get("W") is None or b.get("W") is None:
            d.append(("weights", a.get("W") is None, b.get("W") is None))
        else:
            wa, wb = a["W"] / a["W"].max(), b["W"] / b["W"].max()
            if float(np.abs(wa - wb).max()) > 1e-9:
                d.append(("weights", float(np.abs(wa - wb).max())))
    if a.get("kind") == "S":
        ta, tb = a.get("trim"), b.get("trim")
        if (ta is None) != (tb is None):
            d.append(("trim", ta, tb))
        elif ta is not None:
            if ta[0] != tb[0] or any(abs(x - y) > area_tol * max(1.0, x) for x, y in zip(ta[1], tb[1])):
                d.append(("trim", ta, tb))
    return d


def compare(label, was, now, **kw):
    bad = {}
    for n, recs in was.items():
        got = now.get(n, [])
        if len(got) != len(recs):
            bad[n] = ("count", len(recs), len(got))
            continue
        for i, (a, b) in enumerate(zip(recs, got)):
            dd = differ(a, b, **kw)
            if dd:
                bad[f"{n}[{i}]"] = dd
    extra = sorted(set(now) - set(was))
    for n in extra:
        bad[n] = ("new", len(now[n]))
    return bad


def select(names):
    for o in ctx.selected_objects:
        o.select_set(False)
    for n in names:
        o = bpy.data.objects.get(n)
        if o is not None and o.visible_get():
            o.select_set(True)
    root.remember_selection(ctx.view_layer)


def roundtrip_scene():
    names = build()
    was = state(names)
    # two trim regions come back as two surfaces (one per region): compare them by region below
    two = was.pop("EX_two_regions")
    for label, op, kw in (("IGES", bpy.ops.surfcore.export_iges, {}),
                          ("IGES shells as B-rep", bpy.ops.surfcore.export_iges, {"shells": True}),
                          ("STEP AP242", bpy.ops.surfcore.export_step, {"protocol": "AP242"}),
                          ("STEP AP214", bpy.ops.surfcore.export_step, {"protocol": "AP214"})):
        if not bpy.data.objects.get("EX_trim_hole"):
            clear()
            names = build()
        path = os.path.join(FOLDER, label.replace(" ", "_") + (".igs" if "IGES" in label else ".stp"))
        r = op('EXEC_DEFAULT', filepath=path, scope="ALL", **kw)
        clear()
        imp = bpy.ops.surfcore.import_iges if "IGES" in label else bpy.ops.surfcore.import_step
        r2 = imp('EXEC_DEFAULT', filepath=path)
        now = state()
        two_now = now.pop("EX_two_regions", [])
        hidden_step = "STEP" in label           # (Alias 2027.1 shows what a STEP file marks invisible: so does the import)
        fields = ("layer", "groups", "colour") + (() if hidden_step else ("hidden",)) + (("shell",) if "IGES" != label else ())
        bad = compare(label, was, now, fields=fields, flat="IGES" in label, turned="B-rep" in label,
                      area_tol=5e-3 if hidden_step else 1e-6)       # (STEP: trims as fitted edges, see roundtrip_alias_files)
        case(f"{label}: every object comes back the same (CVs 1e-6 mm, knots, weights, trims, names, layers, groups, colours"
             + ("" if hidden_step else ", hidden") + ", shell)", r == r2 == {'FINISHED'} and not bad, (r, r2, bad))
        tr = sorted(x for rec in two_now for x in (rec["trim"][1] if rec.get("trim") else [None]))
        case(f"{label}: a surface with two trim regions comes back as two trimmed surfaces of the same areas",
             len(two_now) == 2 and all(abs(x - 0.32) < 1e-6 for x in tr), (len(two_now), tr, two[0].get("trim")))
        if hidden_step:
            hid = now.get("EX_hidden", [{}])[0].get("hidden")
            case(f"{label}: a hidden object is shown again (as Alias 2027.1 reads STEP)", hid is False, hid)
        clear()


ODD = ["EX_it's", "EX_a,b;c 3Hxyz", "EX_T\u00fcr \\ back", "EX_" + "long" * 30, "EX_q\"uote"]


def roundtrip_names():
    """Odd names (apostrophe, IGES delimiters and Hollerith-like text, non-ASCII, backslash, 123 characters, a double quote) on
    objects and layers, objects under a turned and scaled group: names and world CVs come back."""
    from mathutils import Euler, Matrix
    lay = coll("EX_lay's,;\u00e4")
    g = group("EX_turned")
    g.matrix_world = Matrix.Translation((10 * k, 20 * k, 30 * k)) @ Euler((0.3, 0.5, 0.7)).to_matrix().to_4x4() @ Matrix.Scale(1.5, 4)
    ctx.view_layer.update()
    for i, n in enumerate(ODD):
        o = srf(n, (1, 1, K1, K1, 2, 2, [(x + 50 * i, y, x * y / 30) for x in (0, 30) for y in (0, 30)], None), [lay], g)
        o.matrix_parent_inverse = g.matrix_world.inverted()
    crv("EX_curve's", 2, [0, 0, 0, 1, 1, 1], [(0, 0, 0), (10, 20, 0), (20, 0, 5)], [lay], g)
    ctx.view_layer.update()
    names = [o.name for o in bpy.data.objects if o.name not in objs0 and (root.is_surface(o) or cm.is_sc_curve(o))]
    was = state(names)
    for label, op, imp in (("IGES", bpy.ops.surfcore.export_iges, bpy.ops.surfcore.import_iges),
                           ("STEP", bpy.ops.surfcore.export_step, bpy.ops.surfcore.import_step)):
        if not bpy.data.objects.get(ODD[0]):
            return
        path = os.path.join(FOLDER, "names." + ("igs" if label == "IGES" else "stp"))
        r = op('EXEC_DEFAULT', filepath=path, scope="ALL")
        keep_g = g.matrix_world.copy()
        bpy.data.objects.remove(g)
        for o in [o for o in bpy.data.objects if o.name not in objs0]:
            bpy.data.objects.remove(o, do_unlink=True)
        for c in [c for c in bpy.data.collections if c.name not in cols0]:
            bpy.data.collections.remove(c)
        r2 = imp('EXEC_DEFAULT', filepath=path)
        now = state()
        want = was
        if label == "IGES":                     # (IGES text is ASCII: the writer folds other letters, iges_write._ascii)
            import unicodedata
            fold = lambda x: unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode()
            want = {fold(n): [{**r, "layer": fold(r["layer"])} for r in recs] for n, recs in was.items()}
        bad = compare(label, want, now, fields=("layer", "groups"), flat=True)
        case(f"{label}: odd names of objects, layer and group, objects under a turned and scaled group: names, layer, group and "
             "world CVs come back", r == r2 == {'FINISHED'} and not bad, (r, r2, bad, sorted(now)))
        clear()
        if label == "IGES":                       # the same scene again for STEP
            lay = coll("EX_lay's,;\u00e4")
            g = group("EX_turned")
            g.matrix_world = keep_g
            ctx.view_layer.update()
            for i, n in enumerate(ODD):
                o = srf(n, (1, 1, K1, K1, 2, 2, [(x + 50 * i, y, x * y / 30) for x in (0, 30) for y in (0, 30)], None), [lay], g)
                o.matrix_parent_inverse = g.matrix_world.inverted()
            crv("EX_curve's", 2, [0, 0, 0, 1, 1, 1], [(0, 0, 0), (10, 20, 0), (20, 0, 5)], [lay], g)
            ctx.view_layer.update()
            was = state(names)                    # (matrix_world set again: loc / rot / scale, a little different)


def roundtrip_edges():
    """Nothing to export; a 2-point line; a trim loop of no area beside a real one; a trim running over the surface's border."""
    clear()
    for o in ctx.selected_objects:
        o.select_set(False)
    r = bpy.ops.surfcore.export_iges('EXEC_DEFAULT', filepath=os.path.join(FOLDER, "none.igs"), scope="SELECTED")
    r2 = bpy.ops.surfcore.export_step('EXEC_DEFAULT', filepath=os.path.join(FOLDER, "none.stp"), scope="SELECTED")
    case("Export with nothing picked: cancelled, no file", r == r2 == {'CANCELLED'} and not os.path.exists(os.path.join(FOLDER, "none.igs"))
         and not os.path.exists(os.path.join(FOLDER, "none.stp")), (r, r2))
    crv("EX_line2", 1, [0, 0, 1, 1], [(0, 0, 0), (10, 0, 0)])
    srf("EX_flat_hole", (1, 1, K1, K1, 2, 2, [(x, y + 100, 0) for x in (0, 50) for y in (0, 50)], None), None, None,
        [[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], [[0.5, 0.5], [0.6, 0.5], [0.55, 0.5]]])
    srf("EX_over", (1, 1, K1, K1, 2, 2, [(x + 100, y + 100, 0) for x in (0, 50) for y in (0, 50)], None), None, None,
        [[[-0.2, 0.1], [0.9, 0.1], [0.9, 0.9], [-0.2, 0.9]]])
    ctx.view_layer.update()
    names = [o.name for o in bpy.data.objects if o.name not in objs0 and (root.is_surface(o) or cm.is_sc_curve(o))]
    for label, op, imp in (("IGES", bpy.ops.surfcore.export_iges, bpy.ops.surfcore.import_iges),
                           ("STEP", bpy.ops.surfcore.export_step, bpy.ops.surfcore.import_step)):
        path = os.path.join(FOLDER, "edges." + ("igs" if label == "IGES" else "stp"))
        r = op('EXEC_DEFAULT', filepath=path, scope="ALL")
        seen = {o.name for o in bpy.data.objects}
        r2 = imp('EXEC_DEFAULT', filepath=path)
        new = {o.name.split(".")[0]: o for o in bpy.data.objects if o.name not in seen and (root.is_surface(o) or cm.is_sc_curve(o))}
        ln = new.get("EX_line2")
        line_ok = ln is not None and np.allclose(np.array(cm.curve_tuple(ln, world=True)[2]) / k, [(0, 0, 0), (10, 0, 0)], atol=1e-6)
        fh = new.get("EX_flat_hole")
        fl = json.loads(fh["sc_trim"])["loops"] if fh is not None and "sc_trim" in fh else []
        areas = sorted(abs(area(np.array(lp)[:, :2])) for lp in fl)
        ov = new.get("EX_over")
        ol = json.loads(ov["sc_trim"])["loops"] if ov is not None and "sc_trim" in ov else []
        oa = sorted(abs(area(np.array(lp)[:, :2])) for lp in ol)
        case(f"{label}: a 2-point line, a surface with a hole of no area (comes back with its outer loop, 0.64), a trim over the border "
             "(written, no exception)", r == r2 == {'FINISHED'} and line_ok and fh is not None and areas and abs(areas[-1] - 0.64) < 1e-3
             and ov is not None, (r, r2, line_ok, areas, oa, sorted(new)))
        for o in [o for o in bpy.data.objects if o.name not in seen]:
            bpy.data.objects.remove(o, do_unlink=True)
    clear()


def roundtrip_alias_files():
    folder = os.path.join(TREE, "alias_check")
    for f in sorted(x for x in os.listdir(folder) if x.lower().endswith(".igs")):
        clear()
        seen = {o.name for o in bpy.data.objects}
        r = bpy.ops.surfcore.import_iges('EXEC_DEFAULT', filepath=os.path.join(folder, f))
        made = [o.name for o in bpy.data.objects if o.name not in seen and (root.is_surface(o) or cm.is_sc_curve(o))]
        for o in bpy.data.objects:
            if o.name in made and not o.name.startswith("A_"):
                o.name = "A_" + o.name
        made = [o.name for o in bpy.data.objects if o.name not in seen and (root.is_surface(o) or cm.is_sc_curve(o))]
        was = state(made)
        for ext, op, imp in ((".igs", bpy.ops.surfcore.export_iges, bpy.ops.surfcore.import_iges),
                             (".stp", bpy.ops.surfcore.export_step, bpy.ops.surfcore.import_step)):
            path = os.path.join(FOLDER, "rt_" + os.path.splitext(f)[0] + ext)
            rr = op('EXEC_DEFAULT', filepath=path, scope="ALL")
            keep = {o.name for o in bpy.data.objects}
            seen2 = {o.name for o in bpy.data.objects}
            r2 = imp('EXEC_DEFAULT', filepath=path)
            made2 = [o for o in bpy.data.objects if o.name not in seen2 and (root.is_surface(o) or cm.is_sc_curve(o))]
            now = state([o.name for o in made2])
            # the new objects were named .001 etc.: their base names are the same
            fields = ("colour",) if ext == ".stp" else ("colour", "hidden")
            # (STEP writes a trim as fitted edge curves within 0.0005 mm of its points, its straight pieces' middles within 0.05 mm
            # (step_write.rs FIT, SAG): a polygon of a circle comes back as the smoother circle, its area a little larger)
            bad = compare(f, was, now, fields=fields, area_tol=1e-5 if ext == ".igs" else 5e-3)
            case(f"{f} -> {ext} -> import: {len(made)} objects the same", r == rr == r2 == {'FINISHED'} and not bad and made,
                 (r, rr, r2, len(made), dict(list(bad.items())[:6])))
            for o in [o for o in bpy.data.objects if o.name not in keep]:
                bpy.data.objects.remove(o, do_unlink=True)
            for o in [o for o in bpy.data.objects if o.name in keep and o.name not in seen and o.name not in made and o.type == 'EMPTY'
                      and not o.children]:
                pass
    clear()


try:
    guard("scene round trips", roundtrip_scene)
    clear()
    guard("odd names", roundtrip_names)
    clear()
    guard("edge cases", roundtrip_edges)
    clear()
    guard("alias_check files", roundtrip_alias_files)
finally:
    clear()
    shutil.rmtree(FOLDER, ignore_errors=True)
    left = [o.name for o in bpy.data.objects if o.name not in objs0] + [c.name for c in bpy.data.collections if c.name not in cols0]
    case("nothing left over", not left, left)
    for n, ok, info in OUT:
        print(("STRESS PASS " if ok else "STRESS FAIL ") + n + ("" if ok else f"  [{info}]"))
    print(f"STRESS {sum(ok for _n, ok, _i in OUT)} passed, {sum(not ok for _n, ok, _i in OUT)} failed")
