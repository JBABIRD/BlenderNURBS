# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias .wire files through the installed Alias: finding it, running the helper program, its text format, and what import and
export operators share. Shared with Surfcore Exchange (import / export only): nothing here may need the rest of the add-on.
What is read and written, and why Learning Edition files are not: wireio.py."""
import glob
import json
import os
import shutil
import subprocess  # nosec B404 - runs the two programs named below, never a shell
import sys
import tempfile

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, StringProperty

from .cadshare import (_TAGS, every_object, DEFAULT_COLLECTIONS, FILE_KEY, FOLDER_NAME_KEY, LAYER_KEY, LEVEL_KEY, _color_tag, _level_of,
                       layer_name)

FOLDER_KEY = "sc_folder"            # on collections: a layer folder (layers.py)
SYMM_KEY = "sc_symm"                # on collections: the symmetry plane of a layer (layersymm.py)
OPPOSITE_KEY = "sc_opposite"        # on surfaces: shown from the other side (visual.py)
STATE_KEY = "sc_layer_state"        # on collections: the layer's State (layers.py)
STATES = ("PICKABLE", "REFERENCE", "INACTIVE")      # as the helper numbers them
PICTURES = "Surfcore Symmetry"      # collections of this name hold Surfcore's mirrored pictures, not objects
HELPER = "surfcore_wire.exe"
TIMEOUT = 1800
NEEDS_ALIAS = "Alias .wire files need Windows and an installed Alias (2027.1 or newer)"
LEARNING = ("saved by the Alias Learning Edition: Autodesk's interface does not open such files. Save it with a full Alias, or "
            "export IGES / STEP from one")


class WireError(Exception):
    pass


# --------------------------------------------------------------------------- the installed Alias

def _version(path):
    digits = "".join(c if c.isdigit() else " " for c in os.path.basename(path.rstrip("\\/"))).split()
    return tuple(int(d) for d in digits)


def installs():
    """The folders of the installed Alias versions that have the interface, newest first."""
    if sys.platform != "win32":
        return []
    import winreg
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Autodesk\Alias") as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, i) + r"\Setup\InstallPath") as k:
                        found.append(winreg.QueryValueEx(k, "ALIASSTUDIO_INSTALL_LOCATION")[0])
                except OSError:
                    continue
    except OSError:
        pass
    good = {os.path.normpath(p) for p in found if os.path.isfile(os.path.join(p, "bin", "libalias_api.dll"))}
    return sorted(good, key=_version, reverse=True)


def _no_window():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def licence_of(folder):
    """(product key, version) of the Alias in `folder`, as Autodesk's licensing service lists it; the interface asks for them.
    The variables ALIAS_PRODUCT_KEY and ALIAS_PRODUCT_VERSION (Autodesk's examples use them) come first."""
    key, ver = os.environ.get("ALIAS_PRODUCT_KEY"), os.environ.get("ALIAS_PRODUCT_VERSION")
    if key and ver:
        return key, ver
    tools = []
    for base in (os.environ.get("CommonProgramFiles(x86)"), os.environ.get("CommonProgramFiles")):
        if base:
            tools += glob.glob(os.path.join(base, "Autodesk Shared", "AdskLicensing", "*", "helper", "AdskLicensingInstHelper.exe"))
    for tool in sorted(tools, reverse=True):
        try:
            out = subprocess.run([tool, "list"], capture_output=True, timeout=60, check=True, **_no_window()).stdout  # nosec B603
            products = json.loads(out.decode("utf-8", "replace"))
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        name = os.path.basename(folder).replace(" ", "").lower()
        for p in products:
            if any(c.replace(" ", "").lower().endswith(name) for c in p.get("consumers") or []):
                return p.get("sel_prod_key") or p.get("def_prod_key"), p.get("sel_prod_ver") or p.get("def_prod_ver")
    raise WireError("the licence of " + os.path.basename(folder) + " was not found: start Alias once and sign in")


def stamp(path):
    """The product that saved a .wire file (from the readable lines at its start)."""
    with open(path, "rb") as f:
        head = f.read(2000)
    if b"StudioPacketFile" not in head[:40]:
        raise WireError("not an Alias .wire file")
    for line in head.split(b"\n"):
        if line.startswith(b"product "):
            return line[8:].decode("latin-1").strip()
    return ""


_REASONS = {4: "Alias' licensing refused: no valid licence (start Alias once and sign in)", 8: "not an Alias .wire file"}


def run_helper(*args, cwd):
    """Run the helper program in folder `cwd` (its files have plain names there); what it printed."""
    exe = os.path.join(os.path.dirname(__file__), HELPER)
    folders = installs()
    if not folders or not os.path.isfile(exe):
        raise WireError(NEEDS_ALIAS)
    key, ver = licence_of(folders[0])
    env = dict(os.environ, ALIAS_PRODUCT_KEY=key, ALIAS_PRODUCT_VERSION=ver, ALIAS_LOCATION=folders[0])
    env["PATH"] = os.path.join(folders[0], "bin") + os.pathsep + env.get("PATH", "")
    try:
        p = subprocess.run([exe, *args], cwd=cwd, env=env, capture_output=True, timeout=TIMEOUT, **_no_window())  # nosec B603
    except (OSError, subprocess.SubprocessError) as e:
        raise WireError(f"the Alias interface could not be started ({e})") from e
    if p.returncode != 0:
        text = p.stderr.decode("utf-8", "replace").strip().splitlines()
        code = p.returncode & 0xFFFFFFFF
        if code in (0xC0000135, 0xC0000139):                     # a library or one of its functions is missing
            raise WireError(f"{os.path.basename(folders[0])} is too old: " + NEEDS_ALIAS)
        raise WireError(_REASONS.get(p.returncode) or (text[-1] if text else f"Alias' interface stopped (code {code:#x})"))
    return p.stdout.decode("utf-8", "replace")


# --------------------------------------------------------------------------- the text format

def quote(s):
    b = s.encode("utf-8")
    return "".join(chr(c) if chr(c).isalnum() and c < 128 or c in b"_.-" else f"%{c:02X}" for c in b) or "%00"


def unquote(s):
    from urllib.parse import unquote_to_bytes
    return unquote_to_bytes(s).replace(b"\0", b"").decode("utf-8", "replace")


def _floats(line):
    return list(map(float, line.split()[1:]))


def _points(line):
    """(points, weights or None) of a CV line."""
    a = np.array(line.split()[1:], dtype=np.float64).reshape(-1, 4)
    return list(map(tuple, a[:, :3].tolist())), (None if np.all(a[:, 3] == 1.0) else a[:, 3].tolist())


def is_default(shader):
    """Alias' DefaultShader as it comes: what objects without a colour of their own carry."""
    rgb, name = shader
    return name.split("#")[0] == "DefaultShader" and all(abs(a - b) < 1e-3 for a, b in zip(rgb, (0.57, 0.57502, 0.6)))


def parse(path):
    """The helper's text as a dict of lists (in mm)."""
    d = {"layers": {}, "shaders": {}, "groups": [], "surfs": [], "curves": [], "meshes": [], "shells": {}, "warnings": []}
    with open(path, encoding="ascii") as f:
        if next(f, "").split()[:1] != ["SCW"]:
            raise WireError("the Alias interface returned nothing readable")
        ended = False
        for line in f:
            t = line.split(None, 20)
            tag = t[0] if t else ""
            if tag == "SURF":
                s = {"id": int(t[1]), "group": int(t[2]), "layer": int(t[3]), "visible": t[4] == "1", "opposite": t[5] == "1",
                     "shader": int(t[6]), "shell": int(t[7]), "name": unquote(t[8])}
                du, dv, nu, nv = map(int, next(f).split()[1:])
                ku, kv = _floats(next(f)), _floats(next(f))
                pts, w = _points(next(f))
                s["surf"] = (du, dv, ku, kv, nu, nv, pts, w)
                s["loops"] = []
                for _ in range(int(next(f).split()[1])):
                    s["loops"].append(list(map(tuple, np.array(next(f).split()[1:], dtype=np.float64).reshape(-1, 2).tolist())))
                d["surfs"].append(s)
            elif tag == "CURVE":
                c = {"id": int(t[1]), "group": int(t[2]), "layer": int(t[3]), "visible": t[4] == "1", "name": unquote(t[5])}
                deg = int(next(f).split()[1])
                k = _floats(next(f))
                pts, w = _points(next(f))
                c["curve"] = (deg, k, pts, w)
                d["curves"].append(c)
            elif tag == "MESH":
                m = {"id": int(t[1]), "group": int(t[2]), "layer": int(t[3]), "visible": t[4] == "1", "shader": int(t[5]),
                     "name": unquote(t[6])}
                m["verts"] = np.array(next(f).split()[1:], dtype=np.float64).reshape(-1, 3)
                m["tris"] = np.array(next(f).split()[1:], dtype=np.int64).reshape(-1, 3)
                d["meshes"].append(m)
            elif tag == "GROUP":
                d["groups"].append({"id": int(t[1]), "parent": int(t[2]), "visible": t[3] == "1", "layer": int(t[4]), "name": unquote(t[5])})
            elif tag == "LAYER":
                d["layers"][int(t[1])] = {
                    "parent": int(t[2]), "folder": t[3] == "1", "visible": t[4] == "1", "symmetric": t[5] == "1",
                    "origin": tuple(map(float, t[6:9])), "normal": tuple(map(float, t[9:12])),
                    "color": tuple(int(x) / 255.0 for x in t[13:16]) if t[12] == "1" else None, "name": unquote(t[16]),
                    "state": STATES[int(t[17])]}
            elif tag == "SHADER":
                d["shaders"][int(t[1])] = (tuple(min(1.0, max(0.0, float(x))) for x in t[2:5]), unquote(t[5]))
            elif tag == "SHELL":
                d["shells"][int(t[1])] = unquote(t[2])
            elif tag == "WARN":
                d["warnings"].append(unquote(t[1]))
            elif tag == "END":
                ended = True
    if not ended:
        raise WireError("the Alias interface stopped in the middle of the file")
    for k in [k for k, v in d["shaders"].items() if is_default(v)]:
        del d["shaders"][k]
    return d


def read(path):
    """The contents of a .wire file (see parse)."""
    product = stamp(path)
    if "learningedition" in product.replace(" ", "").lower():
        raise WireError(LEARNING)
    with tempfile.TemporaryDirectory(prefix="surfcore_wire_") as tmp:
        shutil.copyfile(path, os.path.join(tmp, "in.wire"))      # (a plain name: the interface takes no Unicode paths)
        run_helper("read", "in.wire", "out.scw", cwd=tmp)
        return parse(os.path.join(tmp, "out.scw"))


# --------------------------------------------------------------------------- import

def plane_of(layer):
    """Surfcore's symmetry plane (X, Y, Z through the origin) of an Alias layer, or None when it lies elsewhere."""
    n, o = layer["normal"], layer["origin"]
    size = sum(c * c for c in n) ** 0.5
    for i, axis in enumerate("XYZ"):
        if size > 0 and abs(abs(n[i]) / size - 1.0) < 1e-9 and abs(o[i]) < 1e-6:
            return axis
    return None


def holds_collections(c):
    """Is the collection a layer folder: marked as one, or with collections in it."""
    return bool(c.get(FOLDER_KEY)) or any(not ch.name.startswith(PICTURES) for ch in c.children)


def make_layers(context, d):
    """The file's layer folders, the folders and layers in them as collections in collections, empty ones too, in the order of
    Alias' layer bar. A layer or folder that is already there in the same place is used again (a second import).
    Returns ({layer number: collection}, the numbers of the new ones); objects of the DefaultLayer (0) get no collection."""
    colls, new = {}, set()
    for k, y in d["layers"].items():                     # (parents come first)
        if k <= 0:
            continue
        up = colls.get(y["parent"], context.scene.collection)
        tops = [up]
        if up == context.scene.collection:               # (Blender's own "Collection" counts as the top level, as in an export)
            tops += [c for c in up.children if c.name in DEFAULT_COLLECTIONS and LAYER_KEY not in c]
        c = next((c for t in tops for c in t.children if layer_name(c) == y["name"] and holds_collections(c) == y["folder"]
                  and c not in tops and not c.name.startswith(PICTURES)), None)
        if c is None:
            c = bpy.data.collections.new(y["name"])
            if y["folder"]:
                c[FOLDER_KEY] = True
                c[FOLDER_NAME_KEY] = y["name"]
            else:
                c[LAYER_KEY] = y["name"]
            up.children.link(c)
            new.add(k)
        if y["color"] is not None and "sc_layer_color" not in c:
            c["sc_layer_color"] = list(y["color"])
            c.color_tag = _color_tag(y["color"])
        if not y["folder"]:
            c[LEVEL_KEY] = int(k)
        colls[k] = c
    return colls, new


def as_import(d):
    """A parsed file in the form of the IGES / STEP reader (importing.py)."""
    sh = d["shaders"]

    def meta(x, shader=-1):
        hit = sh.get(shader)
        return (x["id"], x["layer"], not x["visible"], hit[0] if hit else None, hit[1] if hit else "")

    faces = [(s["name"], s["surf"], s["loops"], not s["loops"], None) for s in d["surfs"]]
    fmeta = [meta(s, s["shader"]) for s in d["surfs"]]
    curves = [(c["name"], c["curve"]) for c in d["curves"]]
    cmeta = [meta(c) for c in d["curves"]]
    at = {g["id"]: k for k, g in enumerate(d["groups"])}
    members = [[] for _ in at]
    for x in d["surfs"] + d["curves"] + d["meshes"]:
        if x["group"] in at:
            members[at[x["group"]]].append(x["id"])
    groups = [(g["name"], members[k]) for k, g in enumerate(d["groups"])]
    parents = [at.get(g["parent"], -1) for g in d["groups"]]
    shells = [(name, [s["id"] for s in d["surfs"] if s["shell"] == k]) for k, name in d["shells"].items()]
    names = [(k, v["name"]) for k, v in d["layers"].items()]
    cnames = {m[0]: (m[3], m[4]) for m in fmeta if m[3] is not None}
    return faces, curves, 1.0, d["warnings"], (fmeta, cmeta, groups, names, shells, parents, []), cnames


# --------------------------------------------------------------------------- export

def _nums(tag, values):
    return tag + " " + " ".join(map(repr, values)) + "\n"


def _group_chain(ob):
    """The groups around an object, outermost first (an imported file's own group is not one)."""
    out, p = [], ob.parent
    while p is not None:
        if p.type == 'EMPTY' and not p.get(FILE_KEY):
            out.insert(0, p)
        p = p.parent
    return out


def layer_of(lc, coll):
    """The view layer's entry of a collection, searched from `lc` down."""
    if lc.collection == coll:
        return lc
    return next((r for r in (layer_of(ch, coll) for ch in lc.children) if r is not None), None)


def layer_lines(context, levels, every):
    """The LAYER records: collections as layers, collections holding collections as layer folders, nested as in the Outliner and
    in its order. `levels`: {collection's name: (number, layer name)} of those with exported objects; `every`: also the rest
    (empty layers and folders), else only these and the folders around them. A collection with objects and collections in it
    becomes a folder with a layer of its name in it: an Alias folder holds no objects."""
    scene, out, seen = context.scene, [], set()
    shells = {o["sc_shell"] for o in bpy.data.objects if "sc_shell" in o} if every else set()
    free = iter(range(1000000, 1 << 60))

    def record(k, up, folder, c, name):
        lc = layer_of(context.view_layer.layer_collection, c)
        hidden = c.hide_viewport or (lc is not None and (lc.hide_viewport or lc.exclude))     # (its own, not its folder's)
        plane = None if folder else c.get(SYMM_KEY)
        n = [1 if a == (plane or "Y") else 0 for a in "XYZ"]
        col = c.get("sc_layer_color") or _TAGS.get(c.color_tag)
        rgb = [int(round(min(1.0, max(0.0, x)) * 255)) for x in col] if col is not None else [0, 0, 0]
        state = c.get(STATE_KEY) or ("REFERENCE" if c.hide_select else "PICKABLE")
        out.append(" ".join(map(str, ("LAYER", k, up, int(folder), int(not hidden), int(bool(plane)), 0, 0, 0, *n, int(col is not None), *rgb,
                                      quote(name), STATES.index(state) if state in STATES and not folder else 0))) + "\n")
        return k

    def wanted(c):
        return (every and c.name not in shells) or c.name in levels or any(wanted(ch) for ch in c.children)

    def walk(parent, up):
        for c in parent.children:
            if c.name in seen or c.name.startswith(PICTURES):
                continue
            seen.add(c.name)
            if up < 0 and parent == scene.collection and c.name in DEFAULT_COLLECTIONS and LAYER_KEY not in c:
                walk(c, up)                              # Blender's own "Collection" is Alias' DefaultLayer
                continue
            if not wanted(c):
                continue
            name, folder = layer_name(c), holds_collections(c)
            at = record(next(free), up, True, c, name) if folder else up
            if c.name in levels or not folder:
                record(levels[c.name][0] if c.name in levels else next(free), at, False, c, name)
            if folder:
                walk(c, at)
    walk(scene.collection, -1)
    for nm, (lv, name) in levels.items():                # collections outside this scene
        c = bpy.data.collections.get(nm)
        if nm not in seen and c is not None:
            record(lv, -1, False, c, name)
    return out


def write_text(path, context, items, objects, level_names, structure, scale, meshes, colour_of, every=False):
    """Write the helper's text for `items` (cadshare.collect_items); returns the number of mesh objects written.
    colour_of(ob): the colour of a mesh object, (rgb, name) or None. every: also layers and folders without exported objects."""
    scene = context.scene
    ids = iter(range(1, 1 << 60))
    levels = level_names.levels if structure else {}
    mesh_level = {ob.name: _level_of(ob.users_collection, scene, levels) for ob in objects if is_plain_mesh(ob)} \
        if meshes and structure else {}                  # (before the layers are written: some hold meshes only)

    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("SCW 1\nUNIT mm\n")
        if structure:
            f.writelines(layer_lines(context, levels, every))
        shaders, groups = {}, {}

        def shader(color):
            if color is None:
                return -1
            key = (tuple(round(c, 4) for c in color[0]), color[1])
            if key not in shaders:
                k = shaders[key] = next(ids)
                r, g, b = key[0]
                name = color[1] or "Color %d %d %d" % tuple(round(c * 255) for c in key[0])
                f.write(f"SHADER {k} {r:.6g} {g:.6g} {b:.6g} {quote(name)}\n")
            return shaders[key]

        def group(ob):
            up = -1
            for g in _group_chain(ob) if structure else ():
                if g.name not in groups:
                    groups[g.name] = next(ids)
                    f.write(f"GROUP {groups[g.name]} {up} 1 0 {quote(g.name)}\n")
                up = groups[g.name]
            return up

        for it in items:
            ob = bpy.data.objects.get(it["name"])
            g = it["geom"]
            vis = 0 if it["hidden"] else 1
            up = group(ob) if ob is not None else -1
            if it["kind"] == "curve":
                deg, k, pts, w = g
                f.write(f"CURVE {next(ids)} {up} {it['level']} {vis} {quote(it['name'])}\nD {deg} {len(pts)}\n")
                f.write(_nums("K", map(float, k)))
            else:
                du, dv, ku, kv, nu, nv, pts, w = g
                sh = shader(it["color"])
                flip = 1 if ob is not None and structure and ob.get(OPPOSITE_KEY) else 0
                f.write(f"SURF {next(ids)} {up} {it['level']} {vis} {flip} {sh} -1 {quote(it['name'])}\nD {du} {dv} {nu} {nv}\n")
                f.write(_nums("KU", map(float, ku)))
                f.write(_nums("KV", map(float, kv)))
            P = np.ones((len(pts), 4))
            P[:, :3] = np.asarray(pts, dtype=np.float64) * scale
            if w is not None:
                P[:, 3] = w
            f.write(_nums("CV", P.ravel().tolist()))
            if it["kind"] != "curve":
                loops = it["loops"] or []
                f.write(f"TRIM {len(loops)}\n")
                for lp in loops:
                    f.write(_nums("LOOP", (float(c) for p in lp for c in p[:2])))
        n_mesh = 0
        deps = context.evaluated_depsgraph_get() if meshes else None
        for ob in objects if meshes else ():
            if not is_plain_mesh(ob):
                continue
            ev = ob.evaluated_get(deps)
            me = ev.to_mesh()
            me.calc_loop_triangles()
            if len(me.loop_triangles):
                V = np.empty(3 * len(me.vertices))
                me.vertices.foreach_get("co", V)
                M = np.array(ob.matrix_world, dtype=np.float64)
                V = (V.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]) * scale
                T = np.empty(3 * len(me.loop_triangles), dtype=np.int64)
                me.loop_triangles.foreach_get("vertices", T)
                if np.linalg.det(M[:3, :3]) < 0:
                    T = T.reshape(-1, 3)[:, ::-1].ravel()
                lv = mesh_level.get(ob.name, 0)
                up, sh = group(ob), shader(colour_of(ob)) if structure else -1
                f.write(f"MESH {next(ids)} {up} {lv} {0 if ob.hide_get() or ob.hide_viewport else 1} {sh} {quote(ob.name)}\n")
                f.write(_nums("V", V.ravel().tolist()))
                f.write(_nums("T", T.tolist()))
                n_mesh += 1
            ev.to_mesh_clear()
        f.write("END\n")
    return n_mesh


def is_plain_mesh(ob):
    """A mesh object that is not a surface, a curve or a display of Surfcore."""
    return (ob.type == 'MESH' and not any(k in ob for k in ("sc_surface", "sc_curve", "sc_display", "sc_symm_of", "sc_iges",
                                                             "sc_iges_curve", "sc_construction")) and len(ob.data.polygons) > 0)


class ExportWire:
    """The options and the work of a wire export operator (a mixin; _collect and _colour come from the operator)."""
    bl_options = {'REGISTER', 'PRESET'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.wire", options={'HIDDEN'})
    scope: EnumProperty(name="Objects", items=[
        ("SELECTED", "Selected", "The picked objects"),
        ("VISIBLE", "Visible", "Every visible object"),
        ("ALL", "All", "Every object of the view layer, hidden ones are hidden in Alias too; also empty layers and folders")], default="SELECTED")
    units: EnumProperty(name="Units", items=[
        ("SCENE", "Scene units to mm", "Convert with the scene's Unit Scale: 1 m in a default scene becomes 1000 mm"),
        ("KEEP", "Keep numbers", "One Blender unit becomes one millimetre")], default="SCENE")
    structure: BoolProperty(name="Layers, groups, names, colours", default=True,
                            description="Collections as layers, collections in collections as layer folders, parent empties as groups, "
                                        "materials as shaders, hidden objects hidden")
    meshes: BoolProperty(name="Meshes", default=False, description="Also write mesh objects (triangulated)")

    def invoke(self, context, event):
        if not self.filepath:
            base = os.path.splitext(bpy.data.filepath)[0] if bpy.data.filepath else "surfaces"
            self.filepath = base + ".wire"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, context):
        if not self.filepath.lower().endswith(".wire"):
            self.filepath = os.path.splitext(self.filepath)[0] + ".wire"
            return True
        return False

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        for p in ("scope", "units", "structure", "meshes"):
            col.prop(self, p)

    def execute(self, context):
        from . import mm_per_unit
        if self.scope == "SELECTED":
            objects = list(context.selected_objects)
        elif self.scope == "VISIBLE":
            objects = [o for o in context.view_layer.objects if o.visible_get()]
        else:
            objects = every_object(context)
        objects = list(dict.fromkeys(o.parent if o.get("sc_display") and o.parent is not None else o for o in objects))
        items, skipped, level_names = self._collect(objects, context.scene)
        meshes = [o for o in objects if is_plain_mesh(o)] if self.meshes else []
        skipped = [s for s in skipped if s not in {o.name for o in meshes}]
        if not items and not meshes:
            self.report({'WARNING'}, "Nothing to export: pick surfaces or curves")
            return {'CANCELLED'}
        scale = mm_per_unit(context.scene) if self.units == "SCENE" else 1.0
        try:
            with tempfile.TemporaryDirectory(prefix="surfcore_wire_") as tmp:
                n_mesh = write_text(os.path.join(tmp, "in.scw"), context, items, objects, level_names, self.structure, scale,
                                    self.meshes, self._colour, self.scope == "ALL")
                out = run_helper("write", "in.scw", "out.wire", cwd=tmp)
                shutil.copyfile(os.path.join(tmp, "out.wire"), self.filepath)     # (only a complete file replaces an older one)
        except (WireError, OSError) as e:
            self.report({'ERROR'}, f"{os.path.basename(self.filepath)} was not written: {e}")
            return {'CANCELLED'}
        failed = [unquote(x[7:]) for x in out.splitlines() if x.startswith("FAILED ")]
        for x in failed:
            print("Surfcore wire export:", x)
        ns = sum(it["kind"] != "curve" for it in items)
        msg = (f"Wrote {ns} surfaces ({sum(it['kind'] == 'trimmed' for it in items)} trimmed), {len(items) - ns} curves"
               + (f", {n_mesh} meshes" if n_mesh else "") + f" to {os.path.basename(self.filepath)}")
        if failed:
            msg += f"; {len(failed)} problems, first: {failed[0]}"
        if skipped:
            print("Surfcore wire export: skipped", ", ".join(skipped))
            msg += f"; skipped {len(skipped)} objects that are not NURBS"
        self.report({'WARNING' if failed or skipped else 'INFO'}, msg)
        return {'FINISHED'}
