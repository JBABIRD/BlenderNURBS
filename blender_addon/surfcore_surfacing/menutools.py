# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias 2027 menu commands: Edit > Duplicate > Object, Delete > Delete Construction History / Delete Construction
Metadata / Clean Up, Object Edit > Edit Comment, Windows > Information Window and History Visualizer.

Duplicate > Object (Alias' help): "creates one or more copies of the picked objects, with optional transformations
applied to each copy"; with several copies "each one is moved, rotated, and scaled relative to the previous copy";
negative scaling reflects across the pivot; Group: "whether the copy is a child of the same parent as the original".
Defaults from Alias' preferences: Number 1, Translation 0, Rotation 0, Scaling 1, Group on, Geometry Type Copy. Here
the copy's own transformation (about its pivot, the object origin) gets i times the translation and rotation and the
scaling to the power i. Geometry Type Instance ("a lightweight reference to the original. When the original is changed,
the instance is automatically updated"): a mesh object holding no geometry of its own, with a Geometry Nodes modifier
that shows the original's display mesh (Object Info, as Wheel Instances in symmdisp.py) under the instance's own
transformation; it follows the original's CVs and trims, not moves of the original as an object (an instance node has
its own transformation); key `sc_instance` = {"of": original}; Expand Instances makes it real geometry (a copy with the
CVs moved, under the instance's name). Not built: Copy Animation and its Animation Parameters (Surfcore keeps no
animation), Auto Update and Return to Last Active Tool (the options window applies each change at once). Alias 2027's
Duplicate Object has no option "Transform in Geometry" (neither its help page nor the stored mo_dup_obj_* preferences).
Not compared with Alias: the names of the copies (name#2 ..., as Duplicate > Mirror), what is picked afterwards (the
copies), Instance (not recordable over the API), Group off.

Alias' help: Delete Construction History "breaks the links between the picked object and any objects that you used to
create it"; only the history goes, the geometry stays (a question comes first). Delete Construction Metadata removes the
metadata (the stored tool settings, `sc_metadata`) from an object. Both as Alias 2027.1 (alias_check/DELETE_HISTORY_2027.md):
the question only when a picked object has history / metadata, else Alias' message; the report names the history's type.
Edit Comment edits a text kept with the picked object.
The Information Window "displays information about the currently picked objects, and allows you to edit different
properties" (several objects under headings with their names). The History Visualizer shows what an object was built
from and what was built from it; its More menu has Pick Inputs, Pick Outputs, Query Edit and Delete Selected History, and
Suspend / Resume Selected ("Suspends construction history updates for picked objects": history.HELD_KEY, honoured by
every rebuild of tool histories, Align, blend surfaces and curves, corner fills, Trim Surface's and Stitch And Seam's
history; Resume Selected builds again what changed meanwhile), Replace Selected Inputs ("replace one or more inputs to a
tool node": the history then names another object of the same kind and is built again) and Revert History ("undo and
remove history from selected tool nodes and revert any edits applied to the input geometry by the tool node": the
trims a tool made on its inputs are put back as they were before it, then the history is deleted). The node graph, the
Settings menu, Suspend / Resume Global and the presets are in histviz.py. Built from the help's words, not compared with
Alias.

Not compared with Alias: which keys count as history here (every link that makes an object follow others: tool history,
Align, live blends and corner fills, trim history, Symmetric Modeling, Soft Proportional Modification), the History
Visualizer's window, and the comment's display (Alias opens a text editor; here a field). The Information Window follows
Alias 2027.1's sections as recorded (alias_check/DELETE_HISTORY_2027.md), seen there only for a surface; not compared in a window.
"""
import json

import bpy
import math
import re

from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, IntProperty, StringProperty
from mathutils import Matrix, Vector

COMMENT_KEY = "sc_comment"
# history kept on an object: removed by Delete Construction History (the geometry stays)
HISTORY_KEYS = ("sc_build", "sc_tool", "sc_sblend", "sc_corner", "sc_align", "sc_blend", "sc_trim_history", "sc_trim_tool",
                "sc_suspended")
# where the names of an object's inputs are written
INPUT_KEYS = ("sc_build", "sc_sblend", "sc_corner", "sc_align", "sc_blend", "sc_trim_history", "sc_stitch",
              "sc_symmodel", "sc_symalign", "sc_instance", "sc_subd_align")
INSTANCE_KEY = "sc_instance"           # Duplicate Object's Geometry Type Instance: {"of": the original's name}
INSTANCE_GROUP = "Surfcore Instance"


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


# the link keys that are history besides HISTORY_KEYS' own tools: the tool that makes the link (Alias' type name below)
LINK_TOOLS = {"sc_sblend": "surfcore.blend_surface", "sc_corner": "surfcore.corner_fill", "sc_align": "surfcore.align",
              "sc_blend": "surfcore.blend_curve", "sc_trim_history": "surfcore.trim", "sc_trim_tool": "surfcore.trim",
              "sc_stitch": "surfcore.stitch_seam", "sc_symmodel": "surfcore.symmetric_modeling",
              "sc_symalign": "surfcore.symmetry_align", "sc_subd_align": "surfcore.subdiv_align_surface"}
# Alias' type names in "Construction history of type '...' removed" where they are not the tool's name without spaces
ALIAS_TYPES = {"sc_softmod": "SoftMod"}                  # (recorded in Alias 2027.1, alias_check/DELETE_HISTORY_2027.md)


def history_found(o):
    """The history keys Delete Construction History would take off `o` (nothing is changed)."""
    from . import rigrecord, softmod, symmodel, trimorder
    found = [k for k in HISTORY_KEYS if k in o and (k != trimorder.KEY or trimorder.follows(o))]
    if "sc_stitch" in o:                                 # Stitch And Seam: only a group with history on
        try:
            st = json.loads(o["sc_stitch"])
        except (TypeError, ValueError):
            st = None
        if isinstance(st, dict) and st.get("history"):
            found.append("sc_stitch")
    found += [k for k in (symmodel.KEY, symmodel.ALIGN_KEY) if k in o or k + "_cv" in o]
    if softmod.KEY in o:
        found.append("sc_softmod")
    if "sc_subd_align" in o:                             # Subdiv Align Curve / Surface
        found.append("sc_subd_align")
    if rigrecord.KEY in o:                               # Twist, Bend, Conform Rig, Object Editor: what Query Edit opens
        found.append(rigrecord.KEY)
    return found


def delete_history(obs):
    """Delete Construction History: the history keys taken off `obs` (the shapes stay). Returns {name: [what went]}."""
    from . import handchange, rigrecord, softmod, subdalign, symmodel, trimorder
    done = {}
    for o in obs:
        found = history_found(o)
        gone = [k for k in HISTORY_KEYS if k in found]
        for k in gone:
            if k == trimorder.KEY:                       # (a trim made after a fillet comes again when that one moves)
                trimorder.drop(o)
            else:
                del o[k]
        for c in (o, *(o.children if "sc_stitch" in found else ())):
            handchange.drop(c)
        o.pop("sc_fillet_check", None)                   # (filletcheck.py: the numbers of a fillet that is none now)
        if "sc_stitch" in found:                         # the group keeps its pieces, not their history
            st = json.loads(o["sc_stitch"])
            st["history"] = False
            o["sc_stitch"] = json.dumps(st)
            gone.append("sc_stitch")
        if symmodel.remove(o):
            gone.append("sc_symmodel")
        if softmod.drop(o):
            gone.append("sc_softmod")
        if subdalign.drop(o):
            gone.append(subdalign.KEY)
        if rigrecord.KEY in o:
            rigrecord.drop(o)
            gone.append(rigrecord.KEY)
        if gone:
            done[o.name] = gone
    return done


def _op_type(idname):
    """Alias' way of naming a history's type: the tool's name without spaces ("Surface Fillet": SurfaceFillet)."""
    try:
        mod, fn = idname.split(".", 1)
        label = getattr(getattr(bpy.ops, mod), fn).get_rna_type().name
    except (AttributeError, KeyError, ValueError, TypeError):
        return None
    label = re.sub(r"\s*\(.*?\)", "", label)                # "Corner Fill (3-sided)": CornerFill
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", label) if w) or None


def history_types(o):
    """The types of the history on `o` as Alias names them in its report (SurfaceFillet, SoftMod); nothing is changed.
    Only SurfaceFillet and SoftMod are recorded in Alias; the others follow the same rule (the tool's name without
    spaces), not compared with Alias."""
    from .history import _json
    from .historymap import TOOLS
    out = []
    for k in history_found(o):
        t = ALIAS_TYPES.get(k)
        if t is None and k in ("sc_build", "sc_tool"):
            op = (_json(o, "sc_tool") or {}).get("op")
            code = (_json(o, "sc_build") or {}).get("tool")
            t = _op_type(op) if op else None
            if t is None and code:
                t = _op_type("surfcore." + TOOLS[code]) if code in TOOLS else str(code).title().replace("_", "")
        elif t is None and k in LINK_TOOLS:
            t = _op_type(LINK_TOOLS[k])
        elif t is None and k == "sc_rig":
            t = _op_type((_json(o, k) or {}).get("op") or "")
        if t and t not in out:
            out.append(t)
    return out


def _listed(names):
    q = [f"'{n}'" for n in names]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " and " + q[-1]


def removed_message(types, what="history"):
    """Alias' report after Delete Construction History: "Construction history of type 'SurfaceFillet' removed"; several
    types in one sentence (not compared with Alias)."""
    if not types:
        return f"Construction {what} removed"
    return f"Construction {what} of type{'s' if len(types) > 1 else ''} {_listed(types)} removed"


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
    from .picking import picked_units
    return picked_units(obs)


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


def _baked_copy(o, M, group=True, used=None):
    """A copy of the surface or curve `o` with its CVs taken by the world 4x4 `M` (double precision); the copy keeps the
    original's own transformation. used: the names anything in the file is built from (names_in_use)."""
    import numpy as np
    from .arrays import _transform_input_points, duplicate
    from . import is_surface
    from .curveedit import replace_curve, world
    from .surfedit import _alias_copy_name, replace_surface, sworld
    cp = duplicate(o)
    cp.name = _alias_copy_name(o.name)
    if not group and cp.parent is not None:
        cp.parent = None
        cp.matrix_world = o.matrix_world.copy()
    # what is built from the copy: only something whose lost input had its name; a curve on surface and a trim with history look after themselves there
    tell = used is None or cp.name in used or "sc_cos" in cp or "sc_trim_history" in cp
    if is_surface(o):
        s = sworld(o)
        P = np.array(s[6], dtype=np.float64) @ M[:3, :3].T + M[:3, 3]
        replace_surface(cp, (*s[:6], [tuple(p) for p in P], s[7]), tell)
    else:
        deg, kn, pts, w = world(o)
        P = np.array(pts, dtype=np.float64) @ M[:3, :3].T + M[:3, 3]
        replace_curve(cp, (deg, kn, [tuple(p) for p in P], w), tell)
    _transform_input_points(cp, M)
    return cp


def _instance_group():
    """The node group of Duplicate Object's instances: the Original's geometry (in its own space), as an instance."""
    for ng in bpy.data.node_groups:
        if ng.name.startswith(INSTANCE_GROUP) and ng.library is None and ng.get("sc_version") == 1 and len(ng.nodes) == 3:
            return ng
    ng = bpy.data.node_groups.new(INSTANCE_GROUP, 'GeometryNodeTree')
    ng.is_modifier = True
    ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket("Original", in_out='INPUT', socket_type='NodeSocketObject')
    ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    gi = ng.nodes.new('NodeGroupInput')
    info = ng.nodes.new('GeometryNodeObjectInfo')
    info.transform_space = 'ORIGINAL'
    info.inputs["As Instance"].default_value = True
    ng.links.new(gi.outputs["Original"], info.inputs["Object"])
    ng.links.new(info.outputs["Geometry"], ng.nodes.new('NodeGroupOutput').inputs[0])
    ng["sc_version"] = 1
    return ng


def shown_by(inst):
    """The object an instance of Duplicate Object shows (the original's display mesh), or None."""
    from .symmdisp import _sockets
    m = inst.modifiers.get(INSTANCE_GROUP)
    return _sockets(m)["Original"].value if m is not None and m.node_group is not None else None


def make_instance(o, M, parent=None):
    """Geometry Type Instance: an object that shows the geometry of `o` (a surface's or curve's display mesh, else `o`'s own)
    taken by the world 4x4 `M`, and follows it; in the original's collections, under `parent` (a group) if given."""
    from . import display_child
    from .arrays import _home_collections
    from .cadshare import _parent
    from .surfedit import _alias_copy_name
    from .symmdisp import _sockets
    src = display_child(o) or o
    ob = bpy.data.objects.new(_alias_copy_name(o.name), bpy.data.meshes.new(o.name + " instance"))
    for c in _home_collections(o):
        c.objects.link(ob)
    mod = ob.modifiers.new(INSTANCE_GROUP, 'NODES')
    mod.node_group = _instance_group()
    _sockets(mod)["Original"].value = src
    ob.matrix_world = Matrix(M.tolist()) @ src.matrix_world
    ob[INSTANCE_KEY] = json.dumps({"of": o.name})
    if parent is not None:
        _parent(ob, parent)
    return ob


def expand_copy_instance(inst):
    """Expand Instances on an instance of Duplicate Object: a real copy of what it shows, where it shows it, under its
    name (the instance goes). Returns the copy, or None when its original is gone."""
    import numpy as np
    from . import is_surface
    from .arrays import duplicate
    from .cadshare import _parent
    from .curves import is_sc_curve
    try:
        o = bpy.data.objects.get(json.loads(inst[INSTANCE_KEY])["of"])
    except (KeyError, TypeError, ValueError):
        o = None
    src = shown_by(inst)
    if o is None or src is None:
        return None
    M = np.array(inst.matrix_world, dtype=np.float64) @ np.linalg.inv(np.array(src.matrix_world, dtype=np.float64))
    if is_surface(o) or is_sc_curve(o):
        cp = _baked_copy(o, M, group=False)
    else:
        cp = duplicate(o)
        cp.parent = None
        cp.matrix_world = Matrix(M.tolist()) @ o.matrix_world
    name, parent, mesh = inst.name, inst.parent, inst.data
    bpy.data.objects.remove(inst)
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh)
    cp.name = name
    if parent is not None:
        _parent(cp, parent)
    return cp


def duplicate_objects(context, obs, number=1, translation=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0),
                      scaling=(1.0, 1.0, 1.0), group=True, instance=False):
    """Edit > Duplicate > Object: `number` copies of each of `obs` (their outermost groups), copy i with i times the
    translation and rotation (radians) and the scaling to the power i on top of the original's own transformation;
    `instance`: Geometry Type Instance (make_instance). Returns the copies."""
    import numpy as np
    from .arrays import _transform_input_points, duplicate
    from . import is_surface, names_in_use
    from .cadshare import new_group
    from .curves import is_sc_curve
    from .picking import group_members
    from .surfedit import _alias_copy_name
    made, used = [], names_in_use()
    for o in _units(obs):
        W0 = np.array(o.matrix_world, dtype=np.float64)
        bake = is_surface(o) or is_sc_curve(o)          # CVs moved in double precision, the copy's own transformation kept
        for i in range(1, number + 1):
            M = _step(W0, i, translation, rotation, scaling)
            if instance:
                up = o.parent if group and o.parent is not None and not o.get("sc_display") else None
                if o.get("sc_group"):                   # a group: a group of instances of its members
                    g = new_group(context, _alias_copy_name(o.name), up)
                    for m in group_members(o):
                        if not m.get("sc_group"):
                            make_instance(m, M, g)
                    made.append(g)
                else:
                    made.append(make_instance(o, M, up))
                continue
            if bake:
                made.append(_baked_copy(o, M, group, used))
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
    geometry_type: EnumProperty(name="Geometry Type", default="COPY",
                                items=[("COPY", "Copy", "Create real geometry"),
                                       ("INSTANCE", "Instance", "Create a lightweight reference to the original. When the "
                                        "original is changed, the instance is automatically updated")])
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
                                 tuple(self.scaling), self.group, self.geometry_type == "INSTANCE")
        _select(context, [x for o in made for x in ([o] if not o.get("sc_group") else _group_picks(o))])
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Duplicate Object: {len(made)} copy(ies)")
        return {'FINISHED'}


def history_targets(context):
    """The objects Delete Construction History works on: the picked ones and the objects holding their history."""
    from .history import built_object
    obs = _picked(context)
    return obs + [b for b in (built_object(o) for o in obs) if b not in obs]


def refusal(obs, what="history"):
    """Alias' message when there is nothing to delete (no question then), or None: nothing picked, or no picked object
    with construction history / metadata (alias_check/DELETE_HISTORY_2027.md)."""
    if not obs:
        return f"No active objects to delete construction {what} for."
    from .metadata import META_KEY
    has = (lambda o: bool(history_found(o))) if what == "history" else (lambda o: META_KEY in o)
    if not any(has(o) for o in obs):
        return f"No active objects have construction {what}."
    return None


class SURFCORE_OT_delete_construction_history(bpy.types.Operator):
    """Delete Construction History (Alias: Delete): break the links between the picked objects and the objects used to
    create them; the geometry stays"""
    bl_idname = "surfcore.delete_construction_history"
    bl_label = "Delete Construction History"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        # as Alias 2027.1: the question only when there is history to delete
        msg = refusal(history_targets(context))
        if msg:
            self.report({'INFO'}, msg)
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(self, event, title="Confirm", confirm_text="Yes",
                                                     message="Delete construction history for active objects ?")

    def execute(self, context):
        obs = history_targets(context)
        msg = refusal(obs)
        if msg:
            self.report({'INFO'}, msg)
            return {'CANCELLED'}
        types = []
        for o in obs:
            types += [t for t in history_types(o) if t not in types]
        delete_history(obs)
        self.report({'INFO'}, removed_message(types))
        return {'FINISHED'}


class SURFCORE_OT_delete_construction_metadata(bpy.types.Operator):
    """Delete Construction Metadata (Alias: Delete): remove the metadata (the tool settings stored by Create Metadata)
    from the picked objects; their construction history stays"""
    bl_idname = "surfcore.delete_construction_metadata"
    bl_label = "Delete Construction Metadata"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        # as Alias 2027.1: the question only when some picked object has metadata
        msg = refusal(_picked(context), "metadata")
        if msg:
            self.report({'INFO'}, msg)
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(self, event, title="Confirm", confirm_text="Yes",
                                                     message="Delete construction metadata for active objects ?")

    def execute(self, context):
        obs = _picked(context)
        msg = refusal(obs, "metadata")
        if msg:
            self.report({'INFO'}, msg)
            return {'CANCELLED'}
        delete_metadata(obs)                             # (Alias 2027.1 shows no message after Yes)
        return {'FINISHED'}


def put_comment(obs, text):
    """Keep `text` (several lines) with the objects; empty: no comment."""
    text = "\n".join(line.rstrip() for line in text.splitlines()).strip("\n")
    for o in obs:
        if text:
            o[COMMENT_KEY] = text
        elif COMMENT_KEY in o:
            del o[COMMENT_KEY]


def _comment_typed(self, context):
    """The last line of the dialog got a text: an empty one below it."""
    lines = context.window_manager.surfcore_comment_lines
    if len(lines) and lines[-1].text:
        lines.add()


class SurfcoreCommentLine(bpy.types.PropertyGroup):
    text: StringProperty(name="", description="A line of the comment", update=_comment_typed)


class SURFCORE_OT_edit_comment(bpy.types.Operator):
    """Edit Comment (Alias: Object Edit): edit the text comment kept with the picked object"""
    bl_idname = "surfcore.edit_comment"
    bl_label = "Edit Comment"
    bl_options = {'REGISTER', 'UNDO'}

    comment: StringProperty(name="Comment", default="", options={'SKIP_SAVE', 'HIDDEN'},
                            description="The text kept with the picked objects (empty: no comment)")

    def execute(self, context):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, "Edit Comment: pick an object first")
            return {'CANCELLED'}
        if self.properties.is_property_set("comment"):   # (from a script)
            put_comment(obs, self.comment)
            return {'FINISHED'}
        bpy.ops.surfcore.edit_comment_text('INVOKE_DEFAULT')
        return {'CANCELLED'}                             # (the dialog is the operation to undo)


class SURFCORE_OT_edit_comment_text(bpy.types.Operator):
    """The comment of the picked objects, line by line (Alias opens the system's text editor)"""
    bl_idname = "surfcore.edit_comment_text"
    bl_label = "Edit Comment"
    bl_options = {'UNDO', 'INTERNAL'}

    def invoke(self, context, event):
        obs = _picked(context)
        if not obs:
            return {'CANCELLED'}
        act = context.active_object if context.active_object in obs else obs[0]
        lines = context.window_manager.surfcore_comment_lines
        lines.clear()
        for text in [*str(act.get(COMMENT_KEY, "")).splitlines(), ""]:
            lines.add()["text"] = text
        return context.window_manager.invoke_props_dialog(self, width=420, title=f"Edit Comment: {act.name}")

    def check(self, _context):
        return True                                      # (a new line appears below a filled one)

    def draw(self, context):
        col = self.layout.column(align=True)
        for line in context.window_manager.surfcore_comment_lines:
            col.prop(line, "text", text="")

    def execute(self, context):
        put_comment(_picked(context), "\n".join(line.text for line in context.window_manager.surfcore_comment_lines))
        return {'FINISHED'}


def _spans(knots, deg, n):
    """The spans between distinct knots inside the range (a double knot makes no span of its own, as Check Model counts them);
    n - deg where the knots are not there."""
    if not knots or len(knots) != n + deg + 1:
        return n - deg
    lo, hi = knots[deg], knots[-deg - 1]
    return max(1, len({float(x) for x in knots if lo <= x <= hi}) - 1)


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
        out.append(("Spans", f"{_spans(d.get('ku'), du, nu)} x {_spans(d.get('kv'), dv, nv)}"))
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
        out.append(("Spans", str(_spans(d.get("knots"), d["degree"], len(pts)))))
        out.append(("CVs", str(len(pts))))
        out.append(("Form", "closed" if _closed(pts, 1e-7) else "open"))
        if "sc_cos" in ob:
            try:
                out.append(("Curve on surface", json.loads(ob["sc_cos"]).get("surface", "")))
            except (TypeError, ValueError, AttributeError):
                pass
    return out


def _layer(ob):
    cs = [c.name for c in ob.users_collection]
    return ", ".join(cs) if cs else "-"


# --------------------------------------------------------------------------- Information Window as Alias 2027.1
# Laid out as Alias 2027.1's (alias_check/DELETE_HISTORY_2027.md, "Information Window"): a header per object (name, pin;
# Name, Bounding Box, Invisible, Layer, Layer Name), then the foldable sections Transform Info, Pivot Info, Bounding Box Info,
# Surf Geometry Info, Metadata. Curve Geometry Info: alias_check/INFORMATION_WINDOW_2027.md. Surfcore's own rows (type, group, CVs, rational, trimmed, curve on surface, history, comment) come last.

BBOX_KEY = "sc_info_bbox"       # Bounding Box on: the display's draw type before (restored when off)
_PINNED = []                    # objects whose information stays shown when the pick changes (this session)


def _num(x):
    s = f"{x:.4f}"
    return "0.0000" if s == "-0.0000" else s           # no negative zero for rounding noise


def _xyz(v):
    return tuple(_num(float(a)) for a in v)


def _form(closed, periodic):
    return "PERIODIC" if periodic else "CLOSED" if closed else "OPEN"


def _knot_range(knots, deg, n):
    """First and last parameter of the range (knots[deg], knots[n]); None without knots."""
    if not knots or len(knots) != n + deg + 1:
        return None
    return float(knots[deg]), float(knots[n])


def header_info(ob):
    """The header's rows: Bounding Box and Invisible (on / off), Layer (Alias' number; the DefaultLayer 0) and Layer Name."""
    from .layers import layer_number
    from .picking import layer_of
    lay = layer_of(ob)
    deflt = lay is None or lay == bpy.context.scene.collection
    num = 0 if deflt else layer_number(lay)
    return {"Bounding Box": BBOX_KEY in ob,
            "Invisible": ob.hide_get(), "Layer": "" if num is None else str(num),
            "Layer Name": "DefaultLayer" if deflt else lay.name}


def _rotation(scene, angles):
    if scene.unit_settings.system_rotation == 'RADIANS':
        return tuple(_num(a) for a in angles)
    return tuple(_num(math.degrees(a)) for a in angles)


def pivot_info(ob, scene=None):
    """Pivot Info: Rotate Pivot, Local Axes, Scale Pivot. Surfcore has one pivot, the object's origin (both pivots), in world mm;
    Local Axes are the world rotation of the object's axes, in the scene's rotation unit."""
    from .units import mm_per_unit
    scene = scene or bpy.context.scene
    k = mm_per_unit(scene)
    mw = ob.matrix_world
    p = _xyz(Vector(mw.translation) * k)
    return [("Rotate Pivot", p), ("Local Axes", _rotation(scene, mw.to_3x3().normalized().to_euler())), ("Scale Pivot", p)]


def world_points(ob):
    """The points the bounding box is taken from, in world space: a curve's or surface's CVs (as Alias 2027.1, also where the shape
    stays inside them; alias_check/INFORMATION_WINDOW_2027.md), else the display mesh or an object's own mesh; None without geometry."""
    import numpy as np
    from . import display_child, cage_array, to_world
    from .curves import is_sc_curve
    from . import is_surface
    if is_surface(ob) or is_sc_curve(ob):
        P = np.array(to_world(ob, cage_array(ob)), dtype=np.float64).reshape(-1, 3)
        return P if len(P) else None
    d = display_child(ob)
    src = d if d is not None and d.type == 'MESH' and len(d.data.vertices) else None
    src = src or (ob if ob.type == 'MESH' and len(ob.data.vertices) else None)
    if src is None:
        return None
    co = np.zeros(len(src.data.vertices) * 3, dtype=np.float64)
    src.data.vertices.foreach_get("co", co)
    return np.array(to_world(src, co.reshape(-1, 3)), dtype=np.float64)


def bbox_info(ob, scene=None):
    """Bounding Box Info: Min, Max, Size in world mm ([] without geometry)."""
    from .units import mm_per_unit
    P = world_points(ob)
    if P is None:
        return []
    k = mm_per_unit(scene or bpy.context.scene)
    lo, hi = P.min(axis=0) * k, P.max(axis=0) * k
    return [("Min", _xyz(lo)), ("Max", _xyz(hi)), ("Size", _xyz(hi - lo))]


def _curve_ends(ob):
    """Tangent (unit, at the start), First / Last CV Position, Distance (first to last), ABS Length (its size) and Arc Length, in world mm."""
    from . import sc
    from .curveedit import world
    from .measure import arc_length
    from .units import mm_per_unit
    k = mm_per_unit(bpy.context.scene)
    c = world(ob)
    a, b = Vector(c[2][0]), Vector(c[2][-1])
    t = Vector(sc.curve_eval(c, float(c[1][c[0]]), 1)[1])
    t = t.normalized() if t.length > 0.0 else next((Vector(q) - a for q in c[2] if (Vector(q) - a).length > 0.0), t).normalized()
    return [("Tangent", _xyz(t)), ("First CV Position", _xyz(a * k)), ("Last CV Position", _xyz(b * k)), ("Distance", _xyz((b - a) * k)),
            ("ABS Length", (_num((b - a).length * k),)), ("Arc Length", (_num(arc_length(c) * k),))]


def alias_geometry(ob):
    """(title, rows) of Surf Geometry Info / Curve Geometry Info with Alias' labels; rows (label, values), a value per direction.
    Form: PERIODIC (a periodic knot vector, the first CVs repeated), CLOSED (the ends meet), OPEN. Curves(U,V): the surface's
    patch precision (Surfcore keeps one for both directions). Param. Min / Max: the first and last knot of the range, as stored
    (Surfcore's knots, not Alias' parametrisation: Alias' fillet had 0 to 30 along)."""
    from . import cage_points, is_surface, surf_def
    from .curves import curve_def, is_sc_curve
    from .wrapcv import _wraps
    if is_surface(ob):
        from .isoparms import precision_of
        d = surf_def(ob)
        nu, nv, du, dv = d["nu"], d["nv"], d["du"], d["dv"]
        ku, kv = d.get("ku"), d.get("kv")
        pts = [tuple(p) for p in cage_points(ob)]
        cu = cv = False
        if len(pts) == nu * nv:
            cu = all(_closed([pts[i * nv + j] for i in range(nu)], 1e-7) for j in range(nv))
            cv = all(_closed(pts[i * nv:(i + 1) * nv], 1e-7) for i in range(nu))
        pu, pv = bool(ku) and _wraps(du, ku, nu), bool(kv) and _wraps(dv, kv, nv)
        ru, rv = _knot_range(ku, du, nu), _knot_range(kv, dv, nv)
        pp = str(precision_of(ob))
        rows = [("Form(U,V)", (_form(cu, pu), _form(cv, pv))), ("Degree(U,V)", (str(du), str(dv))),
                ("Spans(U,V)", (str(_spans(ku, du, nu)), str(_spans(kv, dv, nv)))), ("Curves(U,V)", (pp, pp))]
        if ru and rv:
            rows += [("Param. Min(U,V)", (_num(ru[0]), _num(rv[0]))), ("Param. Max(U,V)", (_num(ru[1]), _num(rv[1])))]
        return "Surf Geometry Info", rows
    if is_sc_curve(ob):
        d = curve_def(ob)
        pts = [tuple(p) for p in cage_points(ob)]
        deg, kn, n = d["degree"], d.get("knots"), len(pts)
        rows = [("Degree", (str(deg),)), ("Spans", (str(_spans(kn, deg, n)),)),
                ("Form", (_form(_closed(pts, 1e-7), bool(kn) and _wraps(deg, kn, n)),))]
        return "Curve Geometry Info", rows + _curve_ends(ob)
    return None, []


def _op_rna(idname):
    """The operator's RNA (its option names), None when it is not there."""
    try:
        mod, fn = idname.split(".", 1)
        return getattr(getattr(bpy.ops, mod), fn).get_rna_type()
    except (AttributeError, ValueError, KeyError, RuntimeError):
        return None


def _option_value(p, v, length_m, scene):
    """A stored option as Alias' options window shows it: On / Off, the choice's name, numbers with 4 decimals, lengths in mm,
    angles in degrees."""
    from .units import mm_per_unit
    if p is None:
        return str(v)
    if p.type == 'BOOLEAN' and not isinstance(v, list):
        return "On" if v else "Off"
    if p.type == 'ENUM':
        names = {e.identifier: e.name for e in p.enum_items}
        vs = v if isinstance(v, list) else [v]
        return ", ".join(names.get(x, str(x)) for x in vs)
    vs = v if isinstance(v, list) else [v]
    if p.type == 'FLOAT':
        if length_m:
            vs = [x * 1000.0 for x in vs]
        elif p.unit == 'LENGTH':
            vs = [x * mm_per_unit(scene) for x in vs]
        elif p.unit == 'ROTATION':
            vs = [math.degrees(x) for x in vs]
        return "  ".join(_num(float(x)) for x in vs)
    return "  ".join(str(x) for x in vs)


def metadata_info(ob, scene=None):
    """Metadata: Command (the tool's palette name), then each stored option by its options-window name and value; [] without
    metadata."""
    from types import SimpleNamespace
    from .metadata import read
    from .tips import entry
    m = read(ob)
    if m is None:
        return []
    scene = scene or bpy.context.scene
    idn, opts = m.get("tool", ""), m.get("options", {})
    cmd = entry(idn, SimpleNamespace(**opts)) if idn else None
    rows = [("Command", (cmd or m.get("label") or idn,))]
    rna = _op_rna(idn)
    props = rna.properties if rna is not None else {}
    cls = getattr(bpy.types, "%s_OT_%s" % (idn.split(".", 1)[0].upper(), idn.split(".", 1)[-1]), None) if "." in idn else None
    lengths = getattr(cls, "_sc_length_defaults", {}) if cls is not None else {}
    for key, v in opts.items():
        p = props.get(key) if rna is not None else None
        rows.append((p.name if p is not None and p.name else key, (_option_value(p, v, key in lengths, scene),)))
    return rows


def surfcore_info(ob):
    """Surfcore's own rows, which Alias' window does not have: type, group, CVs, rational, trimmed, curve on surface, construction
    history, comment."""
    from .picking import kind_of
    from .history import history_kind
    rows = [("Type", ((kind_of(ob) or ob.type).title(),))]
    if ob.parent is not None:
        rows.append(("Group", (ob.parent.name,)))
    geo = dict(geometry_info(ob))
    for key in ("CVs", "Rational", "Trimmed", "Curve on surface"):
        if key in geo:
            rows.append((key, (geo[key],)))
    k = history_kind(ob)
    rows.append(("Construction history", (str(k) if k else "none",)))
    c = ob.get(COMMENT_KEY)
    if c:
        rows += [("Comment" if n == 0 else "", (line,)) for n, line in enumerate(str(c).splitlines())]
    return rows


def info_sections(ob, scene=None):
    """The read-only sections in Alias' order: [(title, rows)] (Transform Info is drawn from the object's own values); sections
    with nothing to show are left out."""
    scene = scene or bpy.context.scene
    gt, gr = alias_geometry(ob)
    out = [("Pivot Info", pivot_info(ob, scene)), ("Bounding Box Info", bbox_info(ob, scene))]
    if gt:
        out.append((gt, gr))
    out += [("Metadata", metadata_info(ob, scene)), ("Surfcore Info", surfcore_info(ob))]
    return [(t, r) for t, r in out if r]


def shown_objects(context):
    """The pinned objects that still exist, then the picked ones, the last picked first (as Alias)."""
    from .surftools import _pick_order
    _PINNED[:] = [n for n in _PINNED if n in bpy.data.objects]
    obs = [bpy.data.objects[n] for n in _PINNED]
    at = {n: i for i, n in enumerate(_pick_order)}
    return obs + sorted((o for o in _picked(context) if o not in obs), key=lambda o: -at.get(o.name, -1))


def _draw_rows(lay, rows):
    col = lay.column(align=True)
    for a, vals in rows:
        r = col.split(factor=0.36)
        r.label(text=a)
        rr = r.row(align=True)
        for v in vals:
            rr.label(text=v)


def _section(lay, ident, title, closed=False):
    """A foldable section (a layout panel; always open where the layout has none)."""
    if hasattr(lay, "panel"):
        head, body = lay.panel(ident, default_closed=closed)
        head.label(text=title)
        return body
    lay.label(text=title)
    return lay


def draw_object(lay, context, ob):
    """One object's part of the Information Window, as Alias 2027.1's."""
    box = lay.box()
    hd = box.row(align=True)
    hd.label(text=ob.name, icon='OBJECT_DATA')
    pin = hd.operator("surfcore.info_pin", text="", icon='PINNED' if ob.name in _PINNED else 'UNPINNED', emboss=False)
    pin.name = ob.name
    h = header_info(ob)
    col = box.column(align=True)
    col.prop(ob, "name", text="Name")
    r = col.row(align=True)
    for what, label in (("BOX", "Bounding Box"), ("INVISIBLE", "Invisible")):
        t = r.operator("surfcore.info_toggle", text=label, icon='CHECKBOX_HLT' if h[label] else 'CHECKBOX_DEHLT', emboss=False)
        t.name, t.what = ob.name, what
    _draw_rows(col, [("Layer", (h["Layer"],)), ("Layer Name", (h["Layer Name"],))])
    key = f"sc_info_{ob.name}"
    body = _section(box, key + "_transform", "Transform Info")
    if body is not None:
        c = body.column(align=True)
        for prop, label in (("location", "Translate"), ("rotation_euler", "Rotate"), ("scale", "Scale")):
            r = c.row(align=True)                       # X / Y / Z in one row, as Alias
            r.label(text=label)
            for i in range(3):
                r.prop(ob, prop, index=i, text="")
        c.operator("wm.tool_set_by_id", text="Manipulate").name = "builtin.transform"
    from .objeditman import locators_of
    locs = locators_of(ob, context)                     # Object Editor: its control points, their positions can be edited
    body = _section(box, key + "_locators", "Locators") if locs else None
    if body is not None:
        c = body.column(align=True)
        for loc in locs:
            r = c.row(align=True)
            r.label(text=f"Locator {loc.index + 1}")
            for i in range(3):
                r.prop(loc, "position", index=i, text="")
        c.label(text="Click in a view to update the object")
    for title, rows in info_sections(ob, context.scene):
        body = _section(box, key + "_" + title.split()[0].lower(), title)
        if body is not None:
            _draw_rows(body, rows)


class SURFCORE_OT_information_window(bpy.types.Operator):
    """Information Window (Alias: Windows): information about the picked objects, laid out as Alias' (name, layer, Transform
    Info, Pivot Info, Bounding Box Info, Surf / Curve Geometry Info, Metadata); name and transformation can be edited"""
    bl_idname = "surfcore.information_window"
    bl_label = "Information Window"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=460)

    def execute(self, context):
        return {'FINISHED'}

    def draw(self, context):
        lay = self.layout
        lay.label(text="Information Window", icon='INFO')
        obs = shown_objects(context)
        if not obs:
            lay.label(text="Nothing picked")
            return
        for ob in obs[:12]:
            draw_object(lay, context, ob)
        if len(obs) > 12:
            lay.label(text=f"... and {len(obs) - 12} more")


class SURFCORE_OT_info_pin(bpy.types.Operator):
    """Pin: the object stays in the Information Window when the pick changes"""
    bl_idname = "surfcore.info_pin"
    bl_label = "Pin"
    bl_options = {'INTERNAL'}

    name: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        if self.name in _PINNED:
            _PINNED.remove(self.name)
        elif self.name in bpy.data.objects:
            _PINNED.append(self.name)
        return {'FINISHED'}


def set_bounding_box(ob, on):
    """Bounding Box (the Information Window's check box): the object drawn as its bounding box; off gives the draw type back
    (a border-drawn surface its border again). Not compared with Alias."""
    from . import display_child
    from .borders import set_wire
    d = display_child(ob)
    tgt = d if d is not None else ob
    if on and BBOX_KEY not in ob:
        ob[BBOX_KEY] = tgt.display_type
        tgt.display_type = 'BOUNDS'
    elif not on and BBOX_KEY in ob:
        was = str(ob[BBOX_KEY])
        del ob[BBOX_KEY]
        if was == 'WIRE' and d is not None:
            set_wire(d, True)
        else:
            tgt.display_type = was if was in {'BOUNDS', 'WIRE', 'SOLID', 'TEXTURED'} else 'TEXTURED'


class SURFCORE_OT_info_toggle(bpy.types.Operator):
    """The Information Window's check boxes: Bounding Box (drawn as its bounding box), Invisible (hidden)"""
    bl_idname = "surfcore.info_toggle"
    bl_label = "Information Window"
    bl_options = {'INTERNAL', 'UNDO'}

    name: StringProperty(options={'SKIP_SAVE'})
    what: EnumProperty(items=[("BOX", "Bounding Box", ""), ("INVISIBLE", "Invisible", "")], default="BOX", options={'SKIP_SAVE'})

    def execute(self, context):
        from . import with_display
        from .switches import set_hidden
        ob = bpy.data.objects.get(self.name)
        if ob is None:
            return {'CANCELLED'}
        if self.what == "BOX":
            set_bounding_box(ob, BBOX_KEY not in ob)
        else:
            hide = not ob.hide_get()
            if hide and ob.name not in _PINNED:        # a hidden object is no longer picked: it stays shown pinned
                _PINNED.append(ob.name)
            for x in with_display(ob):
                set_hidden(x, hide)
        return {'FINISHED'}


def pick_names(context, names):
    """Pick these objects (those that are there and visible) in place of what is picked. Returns how many (0: the picks stay)."""
    from . import remember_selection
    obs = [bpy.data.objects[n] for n in names if n in bpy.data.objects]
    obs = [o for o in obs if o.name in context.view_layer.objects and o.visible_get()]
    if obs:
        for o in context.selected_objects:
            o.select_set(False)
        for o in obs:
            o.select_set(True)
        context.view_layer.objects.active = obs[0]
        remember_selection(context.view_layer)
    return len(obs)


class SURFCORE_OT_history_viz_pick(bpy.types.Operator):
    """Pick from the History Visualizer: the picked objects' inputs, outputs, or one object"""
    bl_idname = "surfcore.history_viz_pick"
    bl_label = "Pick"
    bl_options = {'REGISTER', 'UNDO'}

    what: EnumProperty(items=[("INPUTS", "Pick Inputs", "Pick the objects the picked objects were built from"),
                              ("OUTPUTS", "Pick Outputs", "Pick the objects built from the picked objects"),
                              ("ONE", "Pick", "Pick this object"),
                              ("CONNECTED", "Pick Connected", "Pick this object and the nodes connected to it")],
                       default="INPUTS")
    name: StringProperty(default="", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.what == "ONE" and event.shift:          # Alias: Shift-click selects a node and all connected nodes
            self.what = "CONNECTED"
        return self.execute(context)

    def execute(self, context):
        if self.what == "ONE":
            names = [self.name]
        elif self.what == "CONNECTED":
            ins, outs = dependency_map()
            names = [self.name] + ins.get(self.name, []) + outs.get(self.name, [])
        else:
            ins, outs = dependency_map()
            table = ins if self.what == "INPUTS" else outs
            names = sorted({n for o in _picked(context) for n in table.get(o.name, [])})
        n = pick_names(context, names)
        if not n:
            self.report({'INFO'}, f"History Visualizer: nothing to pick ({self.what.lower()})")
            return {'CANCELLED'}
        self.report({'INFO'}, f"History Visualizer: {n} object(s) picked")
        return {'FINISHED'}


# --------------------------------------------------------------------------- History Visualizer: More menu

def has_history(ob):
    from . import trimorder
    if ob is None or ob.get("sc_display"):
        return False
    return trimorder.follows(ob) or any(k in ob for k in INPUT_KEYS if k not in (INSTANCE_KEY, trimorder.KEY))


def _sys_pkg():
    import sys
    return sys.modules[__package__]


def suspend_selected(obs):
    """Suspend Selected: the objects' own histories stop updating. Returns the names suspended."""
    from .history import HELD_KEY
    done = []
    for o in obs:
        if has_history(o):
            if HELD_KEY not in o:
                o[HELD_KEY] = 1
            done.append(o.name)
    return done


def _follow_inputs(obs, built=()):
    """Bring `obs` (with history other than a tool's) up to date: their inputs are treated as changed."""
    pkg = _sys_pkg()
    ins = sorted({n for o in obs for n in inputs_of(o)})
    there = [bpy.data.objects[n] for n in ins if n in bpy.data.objects]
    pkg.follow([o.name for o in there if pkg.is_curve(o)], [o.name for o in there if pkg.is_surface(o)],
               pkg.names_in_use(), built)


def resume_selected(obs):
    """Resume Selected: the objects' histories update again; those whose inputs changed meanwhile are built again (and
    what was built from them). Returns (names resumed, names built again)."""
    from .history import HELD_KEY
    from .surftools import BUILD_KEY, update_builds_using
    back = [o for o in obs if HELD_KEY in o]
    changed = [o for o in back if o[HELD_KEY] == 2]
    for o in back:
        del o[HELD_KEY]
    builds = [o.name for o in changed if BUILD_KEY in o]
    built = update_builds_using([], force=True, build=builds) if builds else []
    rest = [o for o in changed if BUILD_KEY not in o]
    if rest or built:
        _follow_inputs(rest, built)
    return [o.name for o in back], [o.name for o in changed]


def _kind(ob):
    from .picking import kind_of
    k = kind_of(ob)
    return "SURFACE" if k == "SHELL" else k


def _trim_now(ob):
    """What a tool keeps of an input it cuts ("retrim"): a surface's trim loops, a curve's shape."""
    if "sc_curve" in ob:
        from .curveedit import curve_state
        return curve_state(ob)
    return json.loads(ob["sc_trim"])["loops"] if "sc_trim" in ob else None


def replace_inputs(ob, pairs):
    """Replace Selected Inputs: in the history of `ob` the inputs `pairs` {old: new} are replaced by objects of the same
    kind, and it is built again. An old input the tool had cut gets its trims from before back; the new one is cut.
    Returns an error text, or ""."""
    from .history import TOOL_KEY, _rename, _set_loops
    from .surftools import BUILD_KEY, history_plan, update_builds_using
    if not has_history(ob):
        return f"{ob.name} has no construction history"
    ins = inputs_of(ob)
    after = set(history_plan([ob.name]))
    for old, new in pairs.items():
        O, N = bpy.data.objects.get(old), bpy.data.objects.get(new)
        if old not in ins:
            return f"{old} is not an input of {ob.name}"
        if N is None or N is ob or N.get("sc_display"):
            return f"{new} cannot be an input of {ob.name}"
        if _kind(N) != _kind(O):
            return f"{new} is not of the same kind as {old}"
        if new in after:
            return f"{new} is built from {ob.name}"
    for key in [k for k in INPUT_KEYS if k in ob and k != INSTANCE_KEY]:
        v = ob[key]
        try:
            spec = json.loads(v)
        except (TypeError, ValueError):
            if v in pairs:
                ob[key] = pairs[v]
            continue
        rt = spec.get("retrim") if isinstance(spec, dict) else None
        if isinstance(rt, dict):
            for old, new in pairs.items():
                if old in rt:
                    _set_loops(old, rt.pop(old))          # the old input as before the tool cut it
                    rt[new] = _trim_now(bpy.data.objects[new])
        ob[key] = json.dumps(_rename(spec, pairs))
    if TOOL_KEY in ob:                                    # Query Edit picks the new inputs
        try:
            rec = json.loads(ob[TOOL_KEY])
            for k in ("obs", "edges", "where"):
                if k in rec:
                    rec[k] = _rename(rec[k], pairs)
            if "order" in rec:
                rec["order"] = ["|".join([pairs.get(x.split("|")[0], x.split("|")[0])] + x.split("|")[1:]) for x in rec["order"]]
            ob[TOOL_KEY] = json.dumps(rec)
        except (TypeError, ValueError, AttributeError):
            pass
    pkg = _sys_pkg()
    if BUILD_KEY in ob:
        pkg.follow_built(update_builds_using([], force=True, build=[ob.name]), pkg.names_in_use())
    else:
        _follow_inputs([ob])
    return ""


def revert_history(obs):
    """Revert History: what the tools that built `obs` cut of their inputs (trims, curves cut by Curve Fillet) as it was
    before them, then their history deleted (the objects stay). Returns {name: [inputs given back]}."""
    from . import trimorder
    from .history import TOOL_KEY, _json, _set_loops, link_of
    from .surftools import BUILD_KEY, update_builds_using
    done, back = {}, {}
    at = None
    for o in obs:
        key, spec = link_of(o)
        given = []
        if key == BUILD_KEY and spec:
            for n, loops in (spec.get("retrim") or {}).items():
                _set_loops(n, loops)
                given.append(n)
                if spec.get("retrim_at") is not None:
                    trimorder.after_cut([n], spec["retrim_at"])          # (what Trim Surface cut after it stays cut)
                    back[n] = (spec["retrim_at"], trimorder.now(bpy.data.objects[n]) if n in bpy.data.objects else loops)
                    at = spec["retrim_at"]
        rec = _json(o, TOOL_KEY) or {}
        for n, (was, now) in (rec.get("cuts") or {}).items():         # inputs it cut without keeping that in its history
            t = bpy.data.objects.get(n)
            if t is not None and n not in given and t.get("sc_trim") == now:
                _set_loops(n, json.loads(was)["loops"] if was else None)
                given.append(n)
        if delete_history([o]) or given:
            done[o.name] = given
    names = sorted({n for g in done.values() for n in g})
    if names:                                             # the later cuts and what was built from them come again
        pkg = _sys_pkg()
        built = update_builds_using(names, cuts=back if at is not None else None)
        pkg.follow([n for n in names if pkg.is_curve(bpy.data.objects.get(n))],
                   [n for n in names if pkg.is_surface(bpy.data.objects.get(n))], pkg.names_in_use(), built)
    return done


def _nearest_pairs(ob, news):
    """Replace without a named input: each new object replaces the input of its kind whose centre is nearest."""
    import numpy as np

    def centre(o):
        return np.mean([o.matrix_world @ Vector(c) for c in o.bound_box], axis=0)
    left = [bpy.data.objects[n] for n in inputs_of(ob)]
    pairs = {}
    for N in news:
        cands = [O for O in left if _kind(O) == _kind(N)]
        if not cands:
            continue
        O = min(cands, key=lambda O: float(np.linalg.norm(centre(O) - centre(N))))
        left.remove(O)
        pairs[O.name] = N.name
    return pairs


class SURFCORE_OT_history_suspend(bpy.types.Operator):
    """Suspend Selected / Resume Selected (Alias: History Visualizer): suspends or resumes construction history updates
    for the picked objects"""
    bl_idname = "surfcore.history_suspend"
    bl_label = "Suspend Selected"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(name="Action", default="SUSPEND",
                         items=[("SUSPEND", "Suspend Selected", "Suspends construction history updates for picked objects"),
                                ("RESUME", "Resume Selected", "Resumes construction history updates for selected nodes")])

    @classmethod
    def description(cls, context, props):
        return {"SUSPEND": "Suspend Selected (Alias): suspends construction history updates for picked objects",
                "RESUME": "Resume Selected (Alias): resumes construction history updates for the picked objects; "
                          "those whose inputs changed meanwhile are built again"}[props.action]

    def execute(self, context):
        obs = _picked(context)
        if self.action == "SUSPEND":
            done = suspend_selected(obs)
            self.report({'INFO'}, f"Suspend Selected: {len(done)} object(s) with history suspended" if done
                        else "Suspend Selected: pick objects with construction history")
        else:
            done, built = resume_selected(obs)
            self.report({'INFO'}, f"Resume Selected: {len(done)} object(s) resumed, {len(built)} built again" if done
                        else "Resume Selected: none of the picked objects is suspended")
        return {'FINISHED'} if done else {'CANCELLED'}


class SURFCORE_OT_history_replace(bpy.types.Operator):
    """Replace Selected Inputs (Alias: History Visualizer): replace one or more inputs of the picked object's
    construction history by other objects of the same kind; it is built again"""
    bl_idname = "surfcore.history_replace"
    bl_label = "Replace Selected Inputs"
    bl_options = {'REGISTER', 'UNDO'}

    target: StringProperty(name="Object", default="", options={'SKIP_SAVE'},
                           description="The object whose history is changed (empty: the picked object with history)")
    old: StringProperty(name="Input", default="", options={'SKIP_SAVE'},
                        description="The input to replace (empty: each other picked object replaces the input of its "
                                    "kind nearest to it)")
    new: StringProperty(name="Replace with", default="", options={'SKIP_SAVE'}, description="The new input")

    def invoke(self, context, event):
        if self.target and self.old:
            if not self.new:
                self.new = next((o.name for o in _picked(context) if o.name not in (self.target, self.old)
                                 and _kind(o) == _kind(bpy.data.objects.get(self.old) or o)), "")
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def draw(self, context):
        lay = self.layout
        lay.label(text=f"{self.target}: replace {self.old}")
        lay.prop_search(self, "new", bpy.data, "objects")

    def execute(self, context):
        picks = _picked(context)
        ob = bpy.data.objects.get(self.target) if self.target else None
        if ob is None:
            act = context.view_layer.objects.active
            act = act.parent if act is not None and act.get("sc_display") and act.parent is not None else act
            withh = [o for o in picks if has_history(o)]
            ob = act if act in withh else (withh[0] if len(withh) == 1 else None)
        if ob is None:
            self.report({'INFO'}, "Replace Selected Inputs: pick the object with history (active) and the new inputs")
            return {'CANCELLED'}
        if self.old:
            pairs = {self.old: self.new}
        else:
            pairs = _nearest_pairs(ob, [o for o in picks if o is not ob])
        if not pairs:
            self.report({'INFO'}, f"Replace Selected Inputs: nothing picked to replace an input of {ob.name}")
            return {'CANCELLED'}
        err = replace_inputs(ob, pairs)
        if err:
            self.report({'WARNING'}, f"Replace Selected Inputs: {err}")
            return {'CANCELLED'}
        self.report({'INFO'}, "Replace Selected Inputs: " + ", ".join(f"{a} -> {b}" for a, b in pairs.items()))
        from .histgraph import replaced
        replaced(context)
        return {'FINISHED'}


class SURFCORE_OT_history_revert(bpy.types.Operator):
    """Revert History (Alias: History Visualizer): undo and remove history from the picked objects and revert any edits
    applied to the input geometry by the tool (the trims it made on its inputs); no object is deleted"""
    bl_idname = "surfcore.history_revert"
    bl_label = "Revert History"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        done = revert_history(_picked(context))
        if not done:
            self.report({'INFO'}, "Revert History: the picked objects have no construction history")
            return {'CANCELLED'}
        given = sorted({n for g in done.values() for n in g})
        self.report({'INFO'}, f"Revert History: {len(done)} object(s)" + (f", inputs given back: {', '.join(given)}" if given else ""))
        return {'FINISHED'}


class SURFCORE_OT_history_visualizer(bpy.types.Operator):
    """History Visualizer as a list: the construction history of the objects in columns of input geometry, tool nodes and
    outputs, left to right; a node picks its object, a tool node's button opens Query Edit"""
    bl_idname = "surfcore.history_visualizer"
    bl_label = "History Visualizer: List"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        from .histviz import width_for
        return context.window_manager.invoke_popup(self, width=width_for(context))

    def execute(self, context):
        return {'FINISHED'}

    def draw(self, context):
        from .histviz import draw_graph, settings
        from .history import suspended
        s = settings(context)
        lay = self.layout
        lay.label(text="History Visualizer" + ("   (Suspend Global)" if suspended(context.scene) else ""), icon='NODETREE')
        row = lay.row(align=True)                       # Alias' icon bar
        row.operator("surfcore.history_suspend", text="", icon='PAUSE').action = "SUSPEND"
        row.operator("surfcore.delete_construction_history", text="", icon='X')
        row.separator()
        row.prop(s, "show", expand=True)
        row.separator()
        row.prop(s, "filter", text="", icon='VIEWZOOM')
        row.menu("SURFCORE_MT_histviz_filter", text="Filter", icon='FILTER')
        row.separator()
        row.menu("SURFCORE_MT_histviz_settings", text="Settings")
        row.menu("SURFCORE_MT_histviz_more", text="More")
        row.separator()
        row.operator_context = 'INVOKE_DEFAULT'
        row.operator("surfcore.histviz_graph", text="Node Graph", icon='NODETREE')
        draw_graph(lay, context)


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


def _zero_all(scene):
    """Clean Up's Zero Transforms: rotation and scale out of every group, curve and surface of the scene; everything stays where it is.
    Returns the names of what was turned or scaled."""
    from mathutils import Matrix
    from .importing import GROUP_KEY
    from .surfedit import zero_transforms
    layer = next((v for v in scene.view_layers if v == bpy.context.view_layer), scene.view_layers[0])
    layer.update()
    done = []
    groups = [o for o in scene.objects if GROUP_KEY in o and max(abs(o.matrix_world[i][j] - (i == j)) for i in range(3) for j in range(3)) > 1e-7]
    for g in sorted(groups, key=lambda o: len(_parents(o))):              # the outer ones first
        kids = [(c, c.matrix_world.copy()) for c in g.children]
        g.matrix_world = Matrix.Translation(g.matrix_world.translation)
        layer.update()
        for c, M in kids:
            c.matrix_world = M
        layer.update()
        done.append(g.name)
    return done + zero_transforms(list(scene.objects))


def _parents(o):
    out = []
    while o.parent is not None:
        o = o.parent
        out.append(o)
    return out


def clean_up(scene, null_nodes=False, layers=True, shaders=True, cos=True, locators=True, sets=True, history=False, zero=False):
    """Delete > Clean Up: remove only what the options name. Returns {kind: [names removed]}."""
    from .cadio import SURFCORE_MATERIALS
    from .groups import _choice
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
            full = {o.parent for o in bpy.data.objects.values()}
            empty = [o for o in scene.objects if o.get(GROUP_KEY) and o not in full and not _choice(o)]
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
        # (`sc_kept`: a shader that shaderlib.keep holds in the file)
        gone = [m for m in bpy.data.materials if m.users - (m.use_fake_user and "sc_kept" in m) == 0 and m.library is None and m.name not in SURFCORE_MATERIALS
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
    if history:
        out["construction histories"] = list(delete_history([o for o in scene.objects if history_found(o)]))
    if zero:
        out["zeroed transforms"] = _zero_all(scene)
    return out


class SURFCORE_OT_clean_up(bpy.types.Operator):
    """Clean Up (Alias: Delete): delete unused items (null nodes, empty layers and folders, unused shaders, unused
    curves on surface, locators, empty sets; construction history, transforms) as the options say; asks first, reports what it removed"""
    bl_idname = "surfcore.clean_up"
    bl_label = "Clean Up"
    bl_options = {'REGISTER', 'UNDO'}

    # Alias 2027.1's option box, its order and defaults (alias_check/CLEAN_UP_2027.md)
    null_nodes: BoolProperty(name="Delete Null Nodes", default=False, description="Delete all unused null nodes in the current scene")
    layers: BoolProperty(name="Delete Empty Layers and Folders", default=True,
                         description="Delete all empty layers and folders in the current scene")
    shaders: BoolProperty(name="Delete Unused Shaders", default=True, description="Delete all unused shaders in the current scene")
    cos: BoolProperty(name="Delete Unused Curves on Surface", default=True,
                      description="Delete all unused curves on surface in the current scene")
    locators: BoolProperty(name="Delete Locators", default=True, description="Delete all locators in the current scene")
    sets: BoolProperty(name="Delete Empty Selection Sets", default=True,
                       description="Delete all selection sets that do not contain objects or object components")
    history: BoolProperty(name="Delete Construction History", default=False,
                          description="Alias: off. Delete the construction history of every object in the current scene")
    zero: BoolProperty(name="Zero Transforms", default=False,
                       description="Alias: off. Take rotation and scale out of every group, curve and surface; the shapes stay where they are")
    ORDER = ("null_nodes", "layers", "shaders", "sets", "cos", "locators", "history", "zero")

    def draw(self, _context):
        col = self.layout.column()
        for p in self.ORDER:
            col.prop(self, p)

    def invoke(self, context, _event):
        # Alias asks "Are you sure you want to clean up the following items?" after its options: here both in one dialog
        return context.window_manager.invoke_props_dialog(self, width=360, title="Clean up the following items?", confirm_text="Yes")

    def execute(self, context):
        got = clean_up(context.scene, self.null_nodes, self.layers, self.shaders, self.cos, self.locators, self.sets, self.history, self.zero)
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
        lay.separator()                                 # (not in Alias: switches)
        lay.operator("surfcore.switch_create")
        lay.operator("surfcore.switch_new_version")


class SURFCORE_MT_delete(bpy.types.Menu):
    """Alias' Delete menu (the commands Surfcore has)"""
    bl_label = "Delete"
    bl_idname = "SURFCORE_MT_delete"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore.delete_picked", text="Delete Active")
        lay.operator("surfcore.delete_construction_history")
        lay.operator("surfcore.remove_hand_changes")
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
        lay.operator("surfcore.histviz_graph", text="History Visualizer...")
        lay.operator("surfcore.history_visualizer", text="History Visualizer: List...")
        lay.operator("surfcore.variants", text="Variants...")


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
    row.operator("surfcore.histviz_graph", text="History Visualizer", icon='NODETREE')


CLASSES = (SURFCORE_OT_duplicate_object, SURFCORE_OT_delete_construction_history, SURFCORE_OT_delete_construction_metadata, SurfcoreCommentLine, SURFCORE_OT_edit_comment,
           SURFCORE_OT_edit_comment_text,
           SURFCORE_OT_clean_up, SURFCORE_OT_information_window, SURFCORE_OT_info_pin, SURFCORE_OT_info_toggle,
           SURFCORE_OT_history_viz_pick, SURFCORE_OT_history_visualizer,
           SURFCORE_OT_history_suspend, SURFCORE_OT_history_replace, SURFCORE_OT_history_revert,
           SURFCORE_MT_edit, SURFCORE_MT_delete, SURFCORE_MT_windows)


def register():
    from . import histviz
    from .prompts import prepare
    histviz.register()
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c in (SURFCORE_OT_duplicate_object, SURFCORE_OT_edit_comment) else c)
    bpy.types.WindowManager.surfcore_comment_lines = bpy.props.CollectionProperty(type=SurfcoreCommentLine)
    bpy.types.VIEW3D_MT_editor_menus.append(_header_menu)


def unregister():
    bpy.types.VIEW3D_MT_editor_menus.remove(_header_menu)
    if hasattr(bpy.types.WindowManager, "surfcore_comment_lines"):
        del bpy.types.WindowManager.surfcore_comment_lines
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    from . import histviz
    histviz.unregister()
