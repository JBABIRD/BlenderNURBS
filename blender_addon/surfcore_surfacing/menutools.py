# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias 2027 menu commands: Edit > Duplicate > Object, Delete > Delete Construction History / Delete Construction
Metadata / Clean Up, Object Edit > Edit Comment, Windows > Information Window and History Visualizer.

Duplicate > Object (Alias' help): "creates one or more copies of the picked objects, with optional transformations
applied to each copy"; with several copies "each one is moved, rotated, and scaled relative to the previous copy";
negative scaling reflects across the pivot; Group: "whether the copy is a child of the same parent as the original".
Defaults from Alias' preferences: Number 1, Translation 0, Rotation 0, Scaling 1, Group on, Geometry Type Copy. Here
the copy's own transformation (about its pivot, the object origin) gets i times the translation and rotation and the
scaling to the power i. Not built: Geometry Type Instance, Transform in Geometry (copies along a curve or surface),
Copy Animation. Not compared with Alias: the names of the copies (name#2 ..., as Duplicate > Mirror) and what is
picked afterwards (the copies).

Alias' help: Delete Construction History "breaks the links between the picked object and any objects that you used to
create it"; only the history goes, the geometry stays (a question comes first). Delete Construction Metadata removes the
metadata (the stored tool settings, `sc_metadata`) from an object. Edit Comment edits a text kept with the picked object.
The Information Window "displays information about the currently picked objects, and allows you to edit different
properties" (several objects under headings with their names). The History Visualizer shows what an object was built
from and what was built from it; its More menu has Pick Inputs, Pick Outputs, Query Edit and Delete Selected History.

Not compared with Alias: which keys count as history here (every link that makes an object follow others: tool history,
Align, live blends and corner fills, trim history, Symmetric Modeling, Soft Proportional Modification), the layout of the
two windows (popups listing what Surfcore keeps), and the comment's display (Alias opens a text editor; here a field).
"""
import json

import bpy
import math
import re

from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, IntProperty, StringProperty
from mathutils import Matrix

COMMENT_KEY = "sc_comment"
# history kept on an object: removed by Delete Construction History (the geometry stays)
HISTORY_KEYS = ("sc_build", "sc_tool", "sc_sblend", "sc_corner", "sc_align", "sc_blend", "sc_trim_history", "sc_trim_tool")
# where the names of an object's inputs are written
INPUT_KEYS = ("sc_build", "sc_sblend", "sc_corner", "sc_align", "sc_blend", "sc_trim_history", "sc_stitch",
              "sc_symmodel", "sc_symalign")


def _picked(context):
    """The picked objects themselves (a display child stands for its cage; symmetry pictures left out)."""
    out = []
    for o in context.selected_objects:
        if o.get("sc_symm_of"):
            continue
        if o.get("sc_display") and o.parent is not None:
            o = o.parent
        if o not in out:
            out.append(o)
    return out


def _strings(v):
    if isinstance(v, str):
        return {v}
    if isinstance(v, dict):
        return {s for x in v.values() for s in _strings(x)} | {k for k in v if isinstance(k, str)}
    if isinstance(v, list):
        return {s for x in v for s in _strings(x)}
    return set()


def inputs_of(ob, there=None):
    """The names of the objects `ob` was built from or follows (its history's inputs), in name order."""
    there = there if there is not None else bpy.data.objects
    names = set()
    for key in INPUT_KEYS:
        if key not in ob:
            continue
        v = ob[key]
        if key == "sc_stitch":
            try:
                if not json.loads(v).get("history"):
                    continue
            except (TypeError, ValueError, AttributeError):
                continue
        try:
            names |= _strings(json.loads(v)) if isinstance(v, str) else set()
        except ValueError:
            names |= {v}
    own = {ob.name} | {c.name for c in ob.children}
    return sorted(n for n in names if n not in own and n in there and not there[n].get("sc_display"))


def dependency_map():
    """{name: [input names]} for every object with history in the file, and {name: [output names]}."""
    there = {o.name: o for o in bpy.data.objects}
    ins, outs = {}, {}
    for o in there.values():
        if o.get("sc_display") or not any(k in o for k in INPUT_KEYS):
            continue
        i = inputs_of(o, there)
        if i:
            ins[o.name] = i
            for n in i:
                outs.setdefault(n, []).append(o.name)
    return ins, {k: sorted(v) for k, v in outs.items()}


def delete_history(obs):
    """Delete Construction History: the history keys taken off `obs` (the shapes stay). Returns {name: [what went]}."""
    from . import softmod, symmodel
    done = {}
    for o in obs:
        gone = [k for k in HISTORY_KEYS if k in o]
        for k in gone:
            del o[k]
        if "sc_stitch" in o:                             # Stitch And Seam: the group keeps its pieces, not their history
            try:
                st = json.loads(o["sc_stitch"])
            except (TypeError, ValueError):
                st = None
            if isinstance(st, dict) and st.get("history"):
                st["history"] = False
                o["sc_stitch"] = json.dumps(st)
                gone.append("sc_stitch")
        if symmodel.remove(o):
            gone.append("sc_symmodel")
        if softmod.drop(o):
            gone.append("sc_softmod")
        if gone:
            done[o.name] = gone
    return done


def delete_metadata(obs):
    """Delete Construction Metadata: the stored tool settings taken off `obs`. Returns the names that had them."""
    from .metadata import META_KEY
    done = []
    for o in obs:
        if META_KEY in o:
            del o[META_KEY]
            done.append(o.name)
    return done


def _group_picks(g):
    from .picking import group_members
    return [m for m in group_members(g) if not m.get("sc_group")]


def _units(obs):
    """What is copied: a group whose members are all picked (Pick Object picks whole groups) as a whole, else each
    picked object by itself."""
    from .picking import group_members, top_group
    out = []
    for o in obs:
        g = top_group(o)
        if g is not None and all(m.select_get() for m in group_members(g) if not m.get("sc_group")):
            o = g
        if o not in out:
            out.append(o)
    return out


def _euler_xyz(a):
    """Blender's Euler XYZ rotation (X first, then Y, then Z) in double precision."""
    import numpy as np
    cx, sx, cy, sy, cz, sz = math.cos(a[0]), math.sin(a[0]), math.cos(a[1]), math.sin(a[1]), math.cos(a[2]), math.sin(a[2])
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Z @ Y @ X


def _step(W0, i, translation, rotation, scaling):
    """The world 4x4 (double) that takes the original to copy i: about the pivot (the object's origin) scaled by
    scaling**i in the object's own axes, turned by i * rotation (Euler XYZ about the world axes), moved by
    i * translation. As Alias 2027.1 (alias_check/DUPLICATE_2027.md: a node turned 10 / 20 / 0 and scaled 1 / 1.5 / 1,
    its copies within 1e-6 mm)."""
    import numpy as np
    R0 = W0[:3, :3] / np.linalg.norm(W0[:3, :3], axis=0)          # the pivot's axes (without its scale)
    S = np.diag([s ** i for s in scaling])
    deg = [round(math.degrees(a), 6) for a in rotation]               # (typed in degrees; the option holds float32 radians)
    R = _euler_xyz([math.radians(d * i) for d in deg])
    c = W0[:3, 3]
    A = R @ R0 @ S @ R0.T
    M = np.eye(4)
    M[:3, :3] = A
    M[:3, 3] = c - A @ c + np.asarray(translation, dtype=np.float64) * i
    return M


def duplicate_objects(context, obs, number=1, translation=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0),
                      scaling=(1.0, 1.0, 1.0), group=True):
    """Edit > Duplicate > Object: `number` copies of each of `obs` (their outermost groups), copy i with i times the
    translation and rotation (radians) and the scaling to the power i on top of the original's own transformation.
    Returns the copies."""
    import numpy as np
    from .arrays import _transform_input_points, duplicate
    from . import is_surface
    from .curveedit import replace_curve, world
    from .curves import is_sc_curve
    from .surfedit import _alias_copy_name, replace_surface, sworld
    made = []
    for o in _units(obs):
        W0 = np.array(o.matrix_world, dtype=np.float64)
        bake = is_surface(o) or is_sc_curve(o)          # CVs moved in double precision, the copy's own transformation kept
        for i in range(1, number + 1):
            if bake:
                cp = duplicate(o)
                cp.name = _alias_copy_name(o.name)
                if not group and cp.parent is not None:
                    cp.parent = None
                    cp.matrix_world = o.matrix_world.copy()
                M = _step(W0, i, translation, rotation, scaling)
                if is_surface(o):
                    s = sworld(o)
                    P = np.array(s[6], dtype=np.float64) @ M[:3, :3].T + M[:3, 3]
                    replace_surface(cp, (*s[:6], [tuple(p) for p in P], s[7]))
                else:
                    deg, kn, pts, w = world(o)
                    P = np.array(pts, dtype=np.float64) @ M[:3, :3].T + M[:3, 3]
                    replace_curve(cp, (deg, kn, [tuple(p) for p in P], w))
                _transform_input_points(cp, M)
                made.append(cp)
                continue
            cp = duplicate(o)
            cp.name = _alias_copy_name(o.name)
            for c in [c for c in cp.children_recursive if not c.get("sc_display")]:      # a group's members: name#2 ...
                m = re.match(r"^(.*)\.\d{3}$", c.name)
                c.name = _alias_copy_name(m.group(1) if m and m.group(1) in bpy.data.objects else c.name)
            cp.rotation_mode = o.rotation_mode
            cp.matrix_world = Matrix((_step(W0, i, translation, rotation, scaling) @ W0).tolist())
            context.view_layer.update()
            if not group and cp.parent is not None:
                Mw = cp.matrix_world.copy()
                cp.parent = None
                cp.matrix_world = Mw
                context.view_layer.update()
            M = np.array(cp.matrix_world, dtype=np.float64) @ np.linalg.inv(W0)
            for c in [cp] + list(cp.children_recursive):
                _transform_input_points(c, M)
            made.append(cp)
    return made


class SURFCORE_OT_duplicate_object(bpy.types.Operator):
    """Duplicate Object (Alias: Edit > Duplicate > Object): copies of the picked objects; with several copies each one is
    moved, rotated and scaled relative to the previous copy"""
    bl_idname = "surfcore.duplicate_object"
    bl_label = "Duplicate Object"
    bl_options = {'REGISTER', 'UNDO'}

    number: IntProperty(name="Number", default=1, min=1, soft_max=100, max=10000, description="The number of copies")
    translation: FloatVectorProperty(name="Translation", size=3, default=(0.0, 0.0, 0.0), subtype='TRANSLATION', unit='LENGTH',
                                     description="Moves each copy from the previous one")
    rotation: FloatVectorProperty(name="Rotation", size=3, default=(0.0, 0.0, 0.0), subtype='EULER',
                                  description="Rotates each copy from the previous one (about its pivot)")
    scaling: FloatVectorProperty(name="Scaling", size=3, default=(1.0, 1.0, 1.0),
                                 description="Scales each copy from the previous one (about its pivot); negative values reflect")
    group: BoolProperty(name="Group", default=True,
                        description="The copy is a child of the same parent as the original")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import remember_selection
        from .surfedit import _select
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Duplicate Object: pick the objects first")
            return {'CANCELLED'}
        made = duplicate_objects(context, obs, self.number, tuple(self.translation), tuple(self.rotation),
                                 tuple(self.scaling), self.group)
        _select(context, [x for o in made for x in ([o] if not o.get("sc_group") else _group_picks(o))])
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Duplicate Object: {len(made)} copy(ies)")
        return {'FINISHED'}


class SURFCORE_OT_delete_construction_history(bpy.types.Operator):
    """Delete Construction History (Alias: Delete): break the links between the picked objects and the objects used to
    create them; the geometry stays"""
    bl_idname = "surfcore.delete_construction_history"
    bl_label = "Delete Construction History"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        if not _picked(context):
            self.report({'INFO'}, "Delete Construction History: pick the objects first")
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(self, event, title="Confirm", confirm_text="Yes",
                                                     message="Delete construction history of the picked objects?")

    def execute(self, context):
        obs = _picked(context)
        from .history import built_object
        obs += [b for b in (built_object(o) for o in obs) if b not in obs]
        done = delete_history(obs)
        if not done:
            self.report({'INFO'}, "Delete Construction History: the picked objects have no construction history")
            return {'CANCELLED'}
        names = ", ".join(list(done)[:6]) + (" ..." if len(done) > 6 else "")
        self.report({'INFO'}, f"Delete Construction History: removed from {len(done)} object(s): {names}")
        return {'FINISHED'}


class SURFCORE_OT_delete_construction_metadata(bpy.types.Operator):
    """Delete Construction Metadata (Alias: Delete): remove the metadata (the tool settings stored by Create Metadata)
    from the picked objects; their construction history stays"""
    bl_idname = "surfcore.delete_construction_metadata"
    bl_label = "Delete Construction Metadata"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Delete Construction Metadata: pick the objects first")
            return {'CANCELLED'}
        done = delete_metadata(obs)
        if not done:
            self.report({'INFO'}, "Delete Construction Metadata: the picked objects have no metadata")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Delete Construction Metadata: removed from {len(done)} object(s): "
                              + ", ".join(done[:6]) + (" ..." if len(done) > 6 else ""))
        return {'FINISHED'}


class SURFCORE_OT_edit_comment(bpy.types.Operator):
    """Edit Comment (Alias: Object Edit): edit the text comment kept with the picked object"""
    bl_idname = "surfcore.edit_comment"
    bl_label = "Edit Comment"
    bl_options = {'REGISTER', 'UNDO'}

    comment: StringProperty(name="Comment", default="", options={'SKIP_SAVE'},
                            description="The text kept with the picked objects (empty: no comment)")

    def invoke(self, context, event):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Edit Comment: pick an object first")
            return {'CANCELLED'}
        act = context.active_object if context.active_object in obs else obs[0]
        self.comment = act.get(COMMENT_KEY, "")
        return context.window_manager.invoke_props_dialog(self, width=420, title=f"Edit Comment: {act.name}")

    def execute(self, context):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Edit Comment: pick an object first")
            return {'CANCELLED'}
        for o in obs:
            if self.comment:
                o[COMMENT_KEY] = self.comment
            elif COMMENT_KEY in o:
                del o[COMMENT_KEY]
        return {'FINISHED'}


def _closed(pts, tol=1e-9):
    return len(pts) > 2 and sum((a - b) ** 2 for a, b in zip(pts[0], pts[-1])) <= tol * tol


def geometry_info(ob):
    """Lines of the Information Window's geometry part for a Surfcore curve or surface (degree, spans, CVs, form)."""
    from . import cage_points, is_surface, surf_def
    from .curves import curve_def, is_sc_curve
    out = []
    if is_surface(ob):
        d = surf_def(ob)
        nu, nv, du, dv = d["nu"], d["nv"], d["du"], d["dv"]
        pts = [tuple(p) for p in cage_points(ob)]
        out.append(("Degree", f"{du} x {dv}"))
        out.append(("Spans", f"{nu - du} x {nv - dv}"))
        out.append(("CVs", f"{nu} x {nv}  ({nu * nv})"))
        if len(pts) == nu * nv:
            cu = all(_closed([pts[i * nv + j] for i in range(nu)], 1e-7) for j in range(nv))
            cv = all(_closed(pts[i * nv:(i + 1) * nv], 1e-7) for i in range(nu))
            out.append(("Form", f"U {'closed' if cu else 'open'}, V {'closed' if cv else 'open'}"))
        w = d.get("w")
        out.append(("Rational", "yes" if w and any(abs(x - 1.0) > 1e-12 for x in w) else "no"))
        out.append(("Trimmed", "yes" if "sc_trim" in ob else "no"))
    elif is_sc_curve(ob):
        d = curve_def(ob)
        pts = [tuple(p) for p in cage_points(ob)]
        out.append(("Degree", str(d["degree"])))
        out.append(("Spans", str(len(pts) - d["degree"])))
        out.append(("CVs", str(len(pts))))
        out.append(("Form", "closed" if _closed(pts, 1e-7) else "open"))
        if "sc_cos" in ob:
            try:
                out.append(("Curve on surface", json.loads(ob["sc_cos"]).get("surface", "")))
            except (TypeError, ValueError, AttributeError):
                pass
    return out


def _history_line(ob):
    from .history import history_kind
    from .metadata import META_KEY
    k = history_kind(ob)
    return [("Construction history", str(k) if k else "none"), ("Metadata", "yes" if META_KEY in ob else "no")]


def _layer(ob):
    cs = [c.name for c in ob.users_collection]
    return ", ".join(cs) if cs else "-"


class SURFCORE_OT_information_window(bpy.types.Operator):
    """Information Window (Alias: Windows): information about the picked objects (type, layer, transformation,
    degree, spans, CVs, construction history, comment); name and transformation can be edited"""
    bl_idname = "surfcore.information_window"
    bl_label = "Information Window"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=440)

    def execute(self, context):
        return {'FINISHED'}

    def draw(self, context):
        from .picking import kind_of
        lay = self.layout
        lay.label(text="Information Window", icon='INFO')
        obs = _picked(context)
        if not obs:
            lay.label(text="Nothing picked")
            return
        for ob in obs[:12]:
            box = lay.box()
            box.prop(ob, "name", text="", icon='OBJECT_DATA')
            col = box.column(align=True)
            rows = [("Type", (kind_of(ob) or ob.type).title()), ("Layer", _layer(ob))]
            if ob.parent is not None:
                rows.append(("Group", ob.parent.name))
            rows += geometry_info(ob) + _history_line(ob)
            for a, b in rows:
                r = col.split(factor=0.38)
                r.label(text=a)
                r.label(text=b)
            col = box.column(align=True)
            col.prop(ob, "location", text="Translate")
            col.prop(ob, "rotation_euler", text="Rotate")
            col.prop(ob, "scale", text="Scale")
            c = ob.get(COMMENT_KEY)
            if c:
                box.label(text="Comment: " + c, icon='TEXT')
        if len(obs) > 12:
            lay.label(text=f"... and {len(obs) - 12} more")


class SURFCORE_OT_history_viz_pick(bpy.types.Operator):
    """Pick from the History Visualizer: the picked objects' inputs, outputs, or one object"""
    bl_idname = "surfcore.history_viz_pick"
    bl_label = "Pick"
    bl_options = {'REGISTER', 'UNDO'}

    what: EnumProperty(items=[("INPUTS", "Pick Inputs", "Pick the objects the picked objects were built from"),
                              ("OUTPUTS", "Pick Outputs", "Pick the objects built from the picked objects"),
                              ("ONE", "Pick", "Pick this object")], default="INPUTS")
    name: StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        from . import remember_selection
        if self.what == "ONE":
            names = [self.name]
        else:
            ins, outs = dependency_map()
            table = ins if self.what == "INPUTS" else outs
            names = sorted({n for o in _picked(context) for n in table.get(o.name, [])})
        obs = [bpy.data.objects[n] for n in names if n in bpy.data.objects]
        obs = [o for o in obs if o.name in context.view_layer.objects and o.visible_get()]
        if not obs:
            self.report({'INFO'}, f"History Visualizer: nothing to pick ({self.what.lower()})")
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in obs:
            o.select_set(True)
        context.view_layer.objects.active = obs[0]
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"History Visualizer: {len(obs)} object(s) picked")
        return {'FINISHED'}


def _tree(col, name, table, depth, seen, icon):
    if depth > 6 or name in seen:
        return
    seen.add(name)
    for n in table.get(name, []):
        r = col.row(align=True)
        for _ in range(depth):
            r.label(text="", icon='BLANK1')
        op = r.operator("surfcore.history_viz_pick", text=n, icon=icon, emboss=False)
        op.what, op.name = "ONE", n
        _tree(col, n, table, depth + 1, seen, icon)


class SURFCORE_OT_history_visualizer(bpy.types.Operator):
    """History Visualizer (Alias: Windows): what the picked objects were built from (inputs) and what was built from
    them (outputs); pick inputs or outputs, Query Edit, delete the history"""
    bl_idname = "surfcore.history_visualizer"
    bl_label = "History Visualizer"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=420)

    def execute(self, context):
        return {'FINISHED'}

    def draw(self, context):
        lay = self.layout
        lay.label(text="History Visualizer", icon='NODETREE')
        ins, outs = dependency_map()
        obs = _picked(context)
        row = lay.row(align=True)
        row.operator("surfcore.history_viz_pick", text="Pick Inputs").what = "INPUTS"
        row.operator("surfcore.history_viz_pick", text="Pick Outputs").what = "OUTPUTS"
        row = lay.row(align=True)
        row.operator("surfcore.query_edit")
        row.operator("surfcore.delete_construction_history", text="Delete Selected History")
        if not obs:
            lay.label(text=f"Nothing picked: {len(ins)} object(s) in the file have construction history")
            for n in sorted(ins)[:20]:
                op = lay.operator("surfcore.history_viz_pick", text=n, icon='MOD_BUILD', emboss=False)
                op.what, op.name = "ONE", n
            return
        for ob in obs[:8]:
            box = lay.box()
            box.label(text=ob.name, icon='OBJECT_DATA')
            col = box.column(align=True)
            col.label(text="Inputs" if ob.name in ins else "Inputs: none")
            _tree(col, ob.name, ins, 0, set(), 'BACK')
            col = box.column(align=True)
            col.label(text="Outputs" if ob.name in outs else "Outputs: none")
            _tree(col, ob.name, outs, 0, set(), 'FORWARD')


# --------------------------------------------------------------------------- Delete > Clean Up

def _mentioned(skip=()):
    """Every name written in a text key of an object, collection or scene (links, histories, locators, layer and colour
    keys): what is named there is in use. `skip`: objects whose own keys do not count."""
    from . import _STRINGS, names_in_use
    names = set(names_in_use())
    for idb in list(bpy.data.objects) + list(bpy.data.collections) + list(bpy.data.scenes):
        if idb.name in skip:
            continue
        for k in idb.keys():
            v = idb[k]
            if isinstance(v, str):
                names.add(v)
                names.update(_STRINGS.findall(v))
    return names


def clean_up(scene, null_nodes=True, layers=True, shaders=True, cos=True, locators=True, sets=True):
    """Delete > Clean Up: remove only what the options name. Returns {kind: [names removed]}."""
    from .cadio import SURFCORE_MATERIALS
    from .importing import GROUP_KEY
    from .layers import all_layers
    from .measure import LOC_KEY
    from .picking import _exclusive, _sets, _store_sets
    out = {}
    if locators:                                   # all locators of the scene (hidden ones too)
        obs = [o for o in scene.objects if LOC_KEY in o]
        out["locators"] = [o.name for o in obs]
        for o in obs:
            for ch in list(o.children):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    if cos:                                        # curves on surface that nothing refers to
        cs = [o for o in scene.objects if "sc_cos" in o and not o.get("sc_display")]
        used = _mentioned(skip={o.name for o in cs} | {ch.name for o in cs for ch in o.children})
        gone = [o for o in cs if o.name not in used]
        out["curves on surface"] = [o.name for o in gone]
        for o in gone:
            for ch in list(o.children_recursive):
                bpy.data.objects.remove(ch)
            bpy.data.objects.remove(o)
    if null_nodes:                                 # groups holding nothing (a group of empty groups goes too)
        out["null nodes"] = []
        while True:
            empty = [o for o in scene.objects if o.get(GROUP_KEY) and not o.children]
            if not empty:
                break
            for o in empty:
                out["null nodes"].append(o.name)
                bpy.data.objects.remove(o)
    if layers:                                     # innermost first: a folder of empty layers goes too
        out["layers and folders"] = []
        for c in reversed(all_layers(scene, folders=True)):
            if not c.objects and not c.children:
                out["layers and folders"].append(c.name)
                bpy.data.collections.remove(c)
    if shaders:                                    # materials no object uses (Surfcore's own shade materials stay)
        named = _mentioned()
        gone = [m for m in bpy.data.materials if m.users == 0 and m.library is None and m.name not in SURFCORE_MATERIALS
                and m.name not in named]
        out["shaders"] = [m.name for m in gone]
        for m in gone:
            bpy.data.materials.remove(m)
    if sets:                                       # selection sets without an object of the file
        ss, excl = _sets(scene), _exclusive(scene)
        gone = [k for k, v in ss.items() if not any(bpy.data.objects.get(n) is not None for n in v)]
        out["sets"] = gone
        if gone:
            _store_sets(scene, {k: v for k, v in ss.items() if k not in gone}, excl)
    return out


class SURFCORE_OT_clean_up(bpy.types.Operator):
    """Clean Up (Alias: Delete): delete unused items (null nodes, empty layers and folders, unused shaders, unused
    curves on surface, locators, empty sets) as the options say; reports what it removed"""
    bl_idname = "surfcore.clean_up"
    bl_label = "Clean Up"
    bl_options = {'REGISTER', 'UNDO'}

    # Alias' option box (help 2022 / 2023; defaults from its prefs mo_dellayers, mo_delshaders, mo_delcos, mo_dellocators,
    # mo_delemptysets: all on; Delete Null Nodes has no saved default that could be told apart: on, as the others)
    null_nodes: BoolProperty(name="Delete Null Nodes", default=True, description="Delete all unused null nodes in the current scene")
    layers: BoolProperty(name="Delete Empty Layers and Folders", default=True,
                         description="Delete all empty layers and folders in the current scene")
    shaders: BoolProperty(name="Delete Unused Shaders", default=True, description="Delete all unused shaders in the current scene")
    cos: BoolProperty(name="Delete Unused Curves on Surface", default=True,
                      description="Delete all unused curves on surface in the current scene")
    locators: BoolProperty(name="Delete Locators", default=True, description="Delete all locators in the current scene")
    sets: BoolProperty(name="Delete Empty Sets", default=True,
                       description="Delete all selection sets that do not contain objects or object components")

    def execute(self, context):
        got = clean_up(context.scene, self.null_nodes, self.layers, self.shaders, self.cos, self.locators, self.sets)
        parts = [f"{len(v)} {k}" + (" (" + ", ".join(v[:4]) + (" ..." if len(v) > 4 else "") + ")" if v else "")
                 for k, v in got.items()]
        if not any(got.values()):
            self.report({'INFO'}, "Clean Up: nothing to remove" + ("" if got else " (every option is off)"))
            return {'CANCELLED'}
        self.report({'INFO'}, "Clean Up: removed " + "; ".join(parts))
        return {'FINISHED'}


class SURFCORE_MT_edit(bpy.types.Menu):
    """Alias' Edit menu (the commands Surfcore has)"""
    bl_label = "Edit"
    bl_idname = "SURFCORE_MT_edit"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore.duplicate_object", text="Duplicate > Object")
        lay.operator("surfcore.duplicate_mirror", text="Duplicate > Mirror")
        lay.operator("surfcore.expand_instances")
        lay.operator("surfcore.create_selection_set")
        lay.operator("surfcore.group")
        lay.operator("surfcore.ungroup")


class SURFCORE_MT_delete(bpy.types.Menu):
    """Alias' Delete menu (the commands Surfcore has)"""
    bl_label = "Delete"
    bl_idname = "SURFCORE_MT_delete"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore.delete_construction_history")
        lay.operator("surfcore.delete_construction_metadata")
        lay.operator("surfcore.delete_locators", text="Delete Locators")
        lay.operator("surfcore.delete_null_nodes")
        lay.operator("surfcore.clean_up")


class SURFCORE_MT_windows(bpy.types.Menu):
    """Alias' Windows menu (the windows Surfcore has)"""
    bl_label = "Windows"
    bl_idname = "SURFCORE_MT_windows"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore.information_window", text="Information Window...")
        lay.operator("surfcore.history_visualizer", text="History Visualizer...")


def _header_menu(self, context):
    if context.mode == 'OBJECT':
        self.layout.menu("SURFCORE_MT_edit")
        self.layout.menu("SURFCORE_MT_delete")
        self.layout.menu("SURFCORE_MT_windows")


def draw_box(layout, context):
    """The Object Edit tab's row of these commands."""
    col = layout.box().column(align=True)
    col.operator_context = 'INVOKE_DEFAULT'
    col.operator("surfcore.duplicate_object", text="Duplicate > Object", icon='DUPLICATE')
    row = col.row(align=True)
    row.operator("surfcore.delete_construction_history", text="Delete History", icon='X')
    row.operator("surfcore.delete_construction_metadata", text="Delete Metadata", icon='X')
    row = col.row(align=True)
    row.operator("surfcore.information_window", text="Information", icon='INFO')
    row.operator("surfcore.history_visualizer", text="History Visualizer", icon='NODETREE')


CLASSES = (SURFCORE_OT_duplicate_object, SURFCORE_OT_delete_construction_history, SURFCORE_OT_delete_construction_metadata, SURFCORE_OT_edit_comment,
           SURFCORE_OT_clean_up, SURFCORE_OT_information_window, SURFCORE_OT_history_viz_pick, SURFCORE_OT_history_visualizer,
           SURFCORE_MT_edit, SURFCORE_MT_delete, SURFCORE_MT_windows)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c is SURFCORE_OT_duplicate_object else c)
    bpy.types.VIEW3D_MT_editor_menus.append(_header_menu)


def unregister():
    bpy.types.VIEW3D_MT_editor_menus.remove(_header_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
