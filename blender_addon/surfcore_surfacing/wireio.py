# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias .wire files: import and export through the Alias installed on this computer.

The format is Autodesk's own. Surfcore does not read or write it itself: a small separate program (surfcore_wire.exe, source
in surfcore-wire/, Apache-2.0) uses the OpenModel interface that every Alias brings along, with the licence of that Alias, and
passes plain text to and from this module (the format is described at the top of surfcore_wire.cpp). So it needs Windows and
an installed Alias (made and tested with 2027.1; the interface reads files of older versions too, not of newer ones).

Files saved by the Alias Learning Edition cannot be imported: Autodesk's interface refuses them. Surfcore does not work around
that; it says so (`stamp`).

Import: surfaces (exact, trims as polylines within 0.0005 mm), shells, curves, meshes; layers with their folders, colours,
visibility and symmetry, groups, names, shader colours, hidden objects, the visual orientation. Instances become real copies.
Export: surfaces with their trims, curves, meshes (option), the same structure the other way round.
"""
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

from .importing import _ImportCAD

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
                    "color": tuple(int(x) / 255.0 for x in t[13:16]) if t[12] == "1" else None, "name": unquote(t[16])}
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


class SURFCORE_OT_import_wire(_ImportCAD, bpy.types.Operator):
    """Import Alias .wire files: surfaces with their trims, shells, curves and meshes, with layers, groups, names and shader
    colours. Uses the Alias installed on this computer and its licence; files saved by the Learning Edition cannot be read"""
    bl_idname = "surfcore.import_wire"
    bl_label = "Import Alias Wire (Surfcore)"

    filter_glob: StringProperty(default="*.wire", options={'HIDDEN'})

    LABEL = "Surfcore wire:"
    FILE_GROUP = False          # as opening a file in Alias: no group around it

    @staticmethod
    def _kind(path):
        return "WIRE"

    def _read(self, path):
        d = self._file = read(path)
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

    def _finish(self, context, d):
        from . import cadio, layers as lay, layersymm, visual
        from .importing import _color_tag, layer_collection
        f, made = self._file, d["made"]
        for s, ob in zip(f["surfs"], made):
            if s["opposite"]:
                visual.set_opposite(ob, True)
        if self.structure:
            self._layers(context, f, d, lay, layersymm, layer_collection, _color_tag)
        cache = {}
        for m in f["meshes"]:
            me = bpy.data.meshes.new(m["name"] or "mesh")
            me.from_pydata((m["verts"] * d["scale"]).tolist(), [], m["tris"].tolist())
            me.validate()
            me.shade_smooth()
            ob = bpy.data.objects.new(m["name"] or "mesh", me)
            d["collection"].objects.link(ob)
            colour = f["shaders"].get(m["shader"])
            if colour is not None and self.materials:
                me.materials.append(cadio.color_material(colour[0], colour[1], cache))
            if self.structure:
                d["place"](ob, (m["id"], m["layer"], not m["visible"], None, ""), None)
            made.append(ob)
        if f["meshes"]:
            self.report({'INFO'}, f"{len(f['meshes'])} meshes imported")

    def _layers(self, context, f, d, lay, layersymm, layer_collection, color_tag):
        """Every layer of the file (also empty ones), in its folder, with its colour, symmetry and visibility."""
        colls = d["layers"]
        info = f["layers"]
        for k, y in info.items():
            if k <= 0:
                continue
            if y["folder"]:
                c = bpy.data.collections.new(y["name"])
                c[lay.FOLDER_KEY] = True
                context.scene.collection.children.link(c)
                colls[k] = c
            elif k not in colls:
                colls[k] = layer_collection(context, y["name"])
        for k, c in colls.items():
            y = info.get(k)
            if y is None:
                continue
            lay.give_number(c, k)
            if y["color"] is not None and "sc_layer_color" not in c:
                c["sc_layer_color"] = list(y["color"])
                c.color_tag = color_tag(y["color"])
            up = colls.get(y["parent"])
            if up is not None and up is not c:
                lay.move_collection(context.scene, c, up)
        context.view_layer.update()
        for k, c in colls.items():
            y = info.get(k)
            if y is None:
                continue
            if y["symmetric"] and not y["folder"]:
                plane = plane_of(y)
                if plane is None:
                    d["warnings"].append(f"layer {y['name']}: its symmetry plane is not a main plane through the origin")
                else:
                    layersymm.symmetry_on(context.scene, c, plane)
            if not y["visible"]:
                lc = lay._layer_collection(context.view_layer, c)
                if lc is not None:
                    lc.hide_viewport = True


class SURFCORE_FH_wire(bpy.types.FileHandler):
    """Drag .wire files onto the 3D view"""
    bl_idname = "SURFCORE_FH_wire"
    bl_label = "Alias Wire (Surfcore)"
    bl_import_operator = "surfcore.import_wire"
    bl_file_extensions = ".wire"

    @classmethod
    def poll_drop(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'


# --------------------------------------------------------------------------- export

def _nums(tag, values):
    return tag + " " + " ".join(map(repr, values)) + "\n"


def _group_chain(ob):
    """The groups around an object, outermost first (an imported file's own group is not one)."""
    from .cadio import FILE_KEY
    out, p = [], ob.parent
    while p is not None:
        if p.type == 'EMPTY' and not p.get(FILE_KEY):
            out.insert(0, p)
        p = p.parent
    return out


def write_text(path, context, items, objects, level_names, structure, scale, meshes):
    """Write the helper's text for `items` (cadio.collect); returns the number of mesh objects written."""
    from . import cadio, layersymm, visual
    from .layers import FOLDER_KEY
    scene = context.scene
    ids = iter(range(1, 1 << 60))
    colls = {}
    for c in scene.collection.children_recursive:
        colls.setdefault(c.get("sc_layer") or c.name, c)

    def view_hidden(c):
        from .layers import _layer_collection
        lc = _layer_collection(context.view_layer, c)
        return lc is not None and (lc.hide_viewport or not lc.is_visible)

    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("SCW 1\nUNIT mm\n")
        ups = {}                                         # collection -> the layer folder it lies in
        for p in scene.collection.children_recursive:
            if p.get(FOLDER_KEY):
                ups.update((c.name, p) for c in p.children)
        folders = {}

        def folder(c):
            """The id of the folder around a collection (written first, outermost before), -1 without one."""
            p = ups.get(c.name) if c is not None else None
            if p is None:
                return -1
            if p.name not in folders:
                up = folder(p)
                folders[p.name] = k = 1000000 + len(folders)
                f.write(f"LAYER {k} {up} 1 {0 if view_hidden(p) else 1} 0 0 0 0 0 1 0 0 0 0 0 {quote(p.get('sc_layer') or p.name)}\n")
            return folders[p.name]

        for lv, name in sorted(level_names.items()):
            c = colls.get(name)
            up = folder(c)
            plane = c.get(layersymm.SYMM_KEY) if c is not None else None
            n = tuple(1 if a == (plane or "Y") else 0 for a in "XYZ")
            col = c.get("sc_layer_color") if c is not None else None
            rgb = tuple(int(round(min(1.0, max(0.0, x)) * 255)) for x in col) if col is not None else (0, 0, 0)
            f.write(f"LAYER {lv} {up} 0 {0 if c is not None and view_hidden(c) else 1} {1 if plane else 0} 0 0 0 "
                    f"{n[0]} {n[1]} {n[2]} {1 if col is not None else 0} {rgb[0]} {rgb[1]} {rgb[2]} {quote(name)}\n")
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
                flip = 1 if ob is not None and structure and visual.opposite(ob) else 0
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
        levels = {nm: lv for lv, nm in level_names.items()}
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
                lv = next((levels[k] for k in (c.get("sc_layer") or c.name for c in ob.users_collection) if k in levels), 0)
                up, sh = group(ob), shader(cadio.object_color(ob)) if structure else -1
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


class SURFCORE_OT_export_wire(bpy.types.Operator):
    """Export an Alias .wire file: surfaces with their trims and curves, with layers, groups, names and colours. Uses the Alias
    installed on this computer and its licence"""
    bl_idname = "surfcore.export_wire"
    bl_label = "Export Alias Wire"
    bl_options = {'REGISTER', 'PRESET'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.wire", options={'HIDDEN'})
    scope: EnumProperty(name="Objects", items=[
        ("SELECTED", "Selected", "The picked objects"),
        ("VISIBLE", "Visible", "Every visible object"),
        ("ALL", "All", "Every object of the view layer; hidden ones are hidden in Alias too")], default="SELECTED")
    units: EnumProperty(name="Units", items=[
        ("SCENE", "Scene units to mm", "Convert with the scene's Unit Scale: 1 m in a default scene becomes 1000 mm"),
        ("KEEP", "Keep numbers", "One Blender unit becomes one millimetre")], default="SCENE")
    structure: BoolProperty(name="Layers, groups, names, colours", default=True,
                            description="Collections as layers, parent empties as groups, materials as shaders, hidden objects hidden")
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
        from . import cadio, mm_per_unit
        if self.scope == "SELECTED":
            objects = list(context.selected_objects)
        elif self.scope == "VISIBLE":
            objects = [o for o in context.view_layer.objects if o.visible_get()]
        else:
            objects = list(context.view_layer.objects)
        objects = list(dict.fromkeys(o.parent if o.get("sc_display") and o.parent is not None else o for o in objects))
        items, skipped, level_names = cadio.collect(objects, context.scene, self.structure)
        meshes = [o for o in objects if is_plain_mesh(o)] if self.meshes else []
        skipped = [s for s in skipped if s not in {o.name for o in meshes}]
        if not items and not meshes:
            self.report({'WARNING'}, "Nothing to export: pick surfaces or curves")
            return {'CANCELLED'}
        scale = mm_per_unit(context.scene) if self.units == "SCENE" else 1.0
        try:
            with tempfile.TemporaryDirectory(prefix="surfcore_wire_") as tmp:
                n_mesh = write_text(os.path.join(tmp, "in.scw"), context, items, objects, level_names, self.structure, scale, self.meshes)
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


# --------------------------------------------------------------------------- menus

def menu_import(self, context):
    self.layout.operator(SURFCORE_OT_import_wire.bl_idname, text="Alias Wire (Surfcore, .wire)")


def menu_export(self, context):
    self.layout.operator(SURFCORE_OT_export_wire.bl_idname, text="Alias Wire (Surfcore, .wire)")


CLASSES = (SURFCORE_OT_import_wire, SURFCORE_OT_export_wire, SURFCORE_FH_wire)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_file_import.append(menu_import)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)


def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
