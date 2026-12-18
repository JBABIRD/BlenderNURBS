# SPDX-License-Identifier: GPL-3.0-or-later
"""STEP export (the core writes the file, surfcore/src/step_write.rs) and the folders in the names of a STEP file's layers.
Shared with Surfcore Exchange: see cadshare.py.

Structure, as Alias 2027.1 reads it (alias_check/STEP_STRUCTURE_2027.md): groups are an assembly, so they come back as groups in
groups in Alias and in other CAD programs. Layers are flat in STEP; a layer in a folder is written with its path as its name
("Body/Doors/Left"), and such names become collections in collections when a STEP file is imported. A slash in a name of its own
is written twice."""
import os
import re
import time

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from .cadshare import DEFAULT_COLLECTIONS, LAYER_KEY, LEVEL_KEY, each_object, every_object, layer_name
from .trimshow import trim_regions
from .layertree import PICTURES, _group_chain, make_layers


# --------------------------------------------------------------------------- layer folders in names

def join_path(names):
    return "/".join(n.strip().replace("/", "//") for n in names)


def split_path(name):
    """The folders and the layer in a layer's name; names with an empty part ("/", "a/") are no paths, nor is a slash beside a
    blank a folder ("front / rear" in other programs' files)."""
    parts = [p.replace("//", "/").strip() for p in re.split(r"(?<![/\s])/(?![/\s])", name)]
    return parts if all(parts) else [name]


def path_layers(context, names):
    """{level: collection} for the layers whose names are paths, or that are the folder of one. names: {level: layer name}."""
    paths = {lv: tuple(split_path(n)) for lv, n in names.items()}
    folders = {p[:k] for p in paths.values() for k in range(1, len(p))}
    if not folders:
        return {}
    number, layers, of = {(): -1}, {}, {}
    free = iter(range(max(names) + 1, 1 << 60))

    def record(path, k, folder):
        layers[k] = {"parent": number.get(path[:-1], -1), "folder": folder, "name": path[-1], "color": None}

    def folder(path):
        if path not in number:
            folder(path[:-1])
            number[path] = next(free)
            record(path, number[path], True)
        return number[path]

    for lv, p in paths.items():             # (folders where their first layer is: the file's order)
        if p in folders:                    # objects in the folder itself
            of[lv] = folder(p)
        elif len(p) > 1:
            folder(p[:-1])
            record(p, lv, False)
            of[lv] = lv
    colls = make_layers(context, {"layers": layers})[0]
    out = {lv: colls[k] for lv, k in of.items()}
    for lv, c in out.items():
        c[LEVEL_KEY] = int(lv)
    return out


def layer_paths(scene):
    """{collection's name: its layer name with the folders around it}, as they lie in the Outliner."""
    out = {}

    def walk(parent, up):
        for c in parent.children:
            if c.name in out or c.name.startswith(PICTURES):
                continue
            if not up and parent == scene.collection and c.name in DEFAULT_COLLECTIONS and LAYER_KEY not in c:
                walk(c, up)
                continue
            path = up + [layer_name(c)]
            out[c.name] = join_path(path)
            walk(c, path)
    walk(scene.collection, [])
    return out


# --------------------------------------------------------------------------- export

class ExportSTEP:
    """The options and the work of a STEP export operator (a mixin; _sources comes from the operator: what each_object
    needs to know of an object; a surface may come as ("stored", (text, points, trim text), None))."""
    bl_options = {'REGISTER', 'PRESET'}
    PROGRAM = "Surfcore Surfacing"          # written into the file

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.stp;*.step", options={'HIDDEN'})
    scope: EnumProperty(name="Objects", items=[
        ("SELECTED", "Selected", "The picked objects"),
        ("VISIBLE", "Visible", "Every visible object"),
        ("ALL", "All", "Every object of the view layer; hidden ones are marked invisible (Alias shows them all the same)")],
        default="SELECTED")
    units: EnumProperty(name="Units", items=[
        ("SCENE", "Scene units to mm", "Convert with the scene's Unit Scale: 1 m in a default scene becomes 1000 mm"),
        ("KEEP", "Keep numbers", "Write the numbers as they are (labelled mm)")], default="SCENE")
    protocol: EnumProperty(name="Protocol", items=[
        ("AP242", "AP242", "Managed model based 3D engineering, the current protocol"),
        ("AP214", "AP214", "Automotive design, for older programs")], default="AP242")
    structure: BoolProperty(name="Groups, layers, names, colours", default=True,
                            description="Parent empties as an assembly (groups in groups), collections as layers, object names, "
                                        "materials as colours")
    folders: BoolProperty(name="Layer folders in names", default=True,
                          description="STEP has no layer folders: write a layer in a folder with its path as its name "
                                      "(Body/Doors/Left). Surfcore makes collections in collections of it again")
    shells: BoolProperty(name="Shells with shared edges", default=True,
                         description="Write each shell (Shell Stitch, solids of an import) as one body with shared edges: a solid "
                                     "when it is closed; off, as separate surfaces")
    shell_tol: FloatProperty(name="Shell tolerance (mm)", default=0.1, min=1e-6, max=10.0, precision=4,
                             description="Largest gap between two faces' boundaries that still makes a shared edge")

    def invoke(self, context, event):
        if not self.filepath:
            base = os.path.splitext(bpy.data.filepath)[0] if bpy.data.filepath else "surfaces"
            self.filepath = base + ".stp"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, context):
        if not self.filepath.lower().endswith((".stp", ".step")):
            self.filepath = os.path.splitext(self.filepath)[0] + ".stp"
            return True
        return False

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        for p in ("scope", "units", "protocol", "structure"):
            col.prop(self, p)
        if self.structure:
            col.prop(self, "folders")
        col.prop(self, "shells")
        if self.shells:
            col.prop(self, "shell_tol")

    def execute(self, context):
        from . import mm_per_unit, sc
        if not hasattr(sc, "StepWriter"):
            self.report({'ERROR'}, "The native core is older than the add-on: restart Blender")
            return {'CANCELLED'}
        if self.scope == "SELECTED":
            objects = list(context.selected_objects)
        elif self.scope == "VISIBLE":
            objects = [o for o in context.view_layer.objects if o.visible_get()]
        else:
            objects = every_object(context)
        # a picked displayed surface stands for its surface
        objects = list(dict.fromkeys(o.parent if o.get("sc_display") and o.parent is not None else o for o in objects))
        scale = mm_per_unit(context.scene) if self.units == "SCENE" else 1.0
        stem = os.path.splitext(os.path.basename(self.filepath))[0]
        nodes, node_of = [(stem, -1)], {None: 0}

        def node(g):
            """The number of a group; the groups around it come first."""
            if g.name not in node_of:
                around = _group_chain(g)
                up = node(around[-1]) if around else 0
                nodes.append((g.name, up))
                node_of[g.name] = len(nodes) - 1
            return node_of[g.name]

        skipped, levels, layer_at, colours, at_parent, n = [], {}, {}, {}, {}, 0
        out = sc.StepWriter(scale)                  # (takes the objects one by one: no second copy of the model in Python)
        for ob, entries, level, colour, hidden in each_object(objects, context.scene, self.structure, *self._sources(objects, context.scene),
                                                              skipped, levels):
            at, lay = 0, -1
            if self.structure:
                up = ob.parent
                key = up.as_pointer() if up is not None else 0
                if key not in at_parent:
                    around = _group_chain(ob)
                    at_parent[key] = node(around[-1]) if around else 0
                at = at_parent[key]
                lay = layer_at.setdefault(level, len(layer_at)) if level else -1
            col = colours.setdefault(colour, len(colours)) if colour is not None else -1
            where = (ob.name, lay, col, at, hidden)
            shell = ob.get("sc_shell") if self.shells else None
            for kind, geom, loops in entries:
                try:
                    if kind == "stored":
                        out.add_stored(*where, geom[0], geom[1].astype("f8").tobytes(), geom[2], shell)
                    elif kind == "curve":
                        out.add(*where, curve=geom)
                    else:
                        for outer, holes in (trim_regions(loops) if loops else []) or [(None, ())]:
                            out.add(*where, surface=geom, body=shell,
                                    loops=[[(p[0], p[1]) for p in lp] for lp in (outer, *holes)] if outer else None)
                except (TypeError, ValueError) as e:
                    skipped.append(f"{ob.name} ({e})")
                else:
                    n += 1
        if not n:
            self.report({'WARNING'}, "Nothing to export: pick surfaces or curves (Surfcore, imported, or Blender NURBS / Bezier / Poly)")
            return {'CANCELLED'}
        paths = layer_paths(context.scene) if self.structure and self.folders else {}
        named = {lv: paths.get(coll, join_path([name]) if self.folders else name) for coll, (lv, name) in levels.items()}
        layers = [named[lv] for lv in layer_at]
        try:
            faces, curves, n_shells, closed, _edges, _poly, left = out.write(
                self.filepath, nodes, layers, [(tuple(float(x) for x in c[0][:3]), c[1] or "") for c in colours],
                self.protocol == "AP214", f"Blender {bpy.app.version_string} {self.PROGRAM}", time.strftime("%Y-%m-%dT%H:%M:%S"),
                self.shells, self.shell_tol)
        except (OSError, ValueError) as e:
            self.report({'ERROR'}, f"Could not write {self.filepath}: {e}")
            return {'CANCELLED'}
        skipped += [f"{name} ({why})" for name, why in left]
        msg = f"Wrote {faces} surfaces and {curves} curves"
        if self.structure:
            msg += f", {len(layers)} layers, {len(nodes) - 1} groups, {len(colours)} colours"
        if n_shells:
            msg += f", {n_shells} shells ({closed} closed)"
        msg += f" to {os.path.basename(self.filepath)} (mm; 1 Blender unit = {scale:g} mm)"
        if skipped:
            print("Surfcore export: skipped", ", ".join(skipped))
            msg += f"; skipped {len(skipped)} objects that are not NURBS (e.g. meshes) or have no usable trim"
        self.report({'WARNING' if skipped else 'INFO'}, msg)
        return {'FINISHED'}
