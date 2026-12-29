# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit > Group, Ungroup, Expand Instances and Delete > Delete Null Nodes, after Alias 2027.

Alias' tool clips: Ungroup "Separates the components of a group into individually pickable objects"; Delete Null
Nodes removes group nodes that hold nothing.

A group is an empty with `sc_group` and the objects parented to it (as the IGES import makes them, importing.py); Pick
Object picks a group as a whole. Group puts the picked objects (for objects already in a group: their outermost
group) into a new group "node" at the origin; Ungroup dissolves the picked objects' outermost groups one level (their
members move up to the group's parent, staying where they are); Delete Null Nodes removes groups with nothing in them.
An imported file is a group too (as Alias imports it), but it is not what is meant when some of its objects are picked (user, 2026-12-26): Group makes
the new group inside the file, at the level all picked objects have in common, Ungroup dissolves the group the picked objects sit in; the file's own
group only when everything in it is picked.
Expand Instances ("Creates real geometry in place of instanced objects"): an instance is an empty instancing a
collection; its objects are copied where it shows them (one level) and, as in Alias 2027.1, the instance stays as a
plain group holding the copies (Alias: the instance group node is no longer an instance and holds copies of its
children, named #2). Duplicate Object's instances (menutools.py) become real copies under their own names.
"""
import bpy

from bpy.props import StringProperty

from .importing import GROUP_KEY, _parent
from .picking import FILE_KEY, SWITCH_KEY


def _file_of(ob):
    """The node of the imported file (or the switch, switches.py) that `ob` is in, or None."""
    p = ob.parent
    while p is not None and not p.get(FILE_KEY) and SWITCH_KEY not in p:
        p = p.parent
    return p


def _roots(obs):
    """The picked objects as Alias sees them: each object's outermost group, else the object (no display children,
    no group empties picked by themselves twice). Inside an imported file: the groups picked as a whole, else the object."""
    from .picking import owner, picked_units, top_group
    out, inside = {}, []
    for o in obs:
        o = owner(o)
        if o.get(FILE_KEY) or SWITCH_KEY in o or _file_of(o) is not None:
            inside.append(o)
        else:
            g = top_group(o)
            out[g if g is not None else o] = True
    for u in picked_units(inside) if inside else ():
        out[u] = True

    def under(o):
        p = o.parent
        while p is not None:
            if p in out:
                return True
            p = p.parent
        return False
    return [o for o in out if not under(o)]


def _common(obs):
    """The innermost group that holds all of `obs`, or None."""
    def up(o):
        chain, p = [], o.parent
        while p is not None:
            if p.get(GROUP_KEY):
                chain.append(p)
            p = p.parent
        return chain
    chains = [up(o) for o in obs]
    rest = [set(c) for c in chains[1:]]
    return next((g for g in chains[0] if all(g in c for c in rest)), None)


def alias_name(name):
    """Alias' name for a new node: the name, else name#2, name#3 ... (the first free one)."""
    if bpy.data.objects.get(name) is None:
        return name
    k = 2
    while bpy.data.objects.get(f"{name}#{k}") is not None:
        k += 1
    return f"{name}#{k}"


def group(context, obs, name="node"):
    """A new group holding `obs` (their outermost groups), named as Alias (node, node#2 ...). Returns the group
    empty."""
    from .importing import new_group
    roots = _roots(obs)
    if not roots:
        return None
    around = _common(roots)
    g = new_group(context, alias_name(name))
    if around is not None:
        _parent(g, around)
        if SWITCH_KEY in around:                    # versions of a switch grouped: the group is one
            from .switches import stand_in
            stand_in(g, roots[0])
    for c in list(g.users_collection):
        c.objects.unlink(g)
    for c in roots[0].users_collection:
        c.objects.link(g)
    for r in roots:
        _parent(r, g)
    return g


def ungroup(groups):
    """Dissolve groups one level: their members go to the group's parent, in place. Returns the members."""
    moved = []
    for g in groups:
        if g is None or not g.get(GROUP_KEY):
            continue
        up = g.parent
        for ch in list(g.children):
            mw = ch.matrix_world.copy()
            ch.parent = up
            if up is not None:
                ch.matrix_parent_inverse = up.matrix_world.inverted()
            else:
                ch.matrix_parent_inverse.identity()
            ch.matrix_world = mw
            moved.append(ch)
        bpy.data.objects.remove(g)
    return moved


def _choice(o):
    """An empty group that is a state of a switch (Without Spoiler): it stays."""
    return o.parent is not None and SWITCH_KEY in o.parent


def delete_null_nodes(scene, only=None):
    """Remove group empties that hold nothing (repeatedly: a group of empty groups goes too). `only`: restrict to
    these objects (names). Returns how many."""
    n = 0
    while True:
        full = {o.parent for o in bpy.data.objects.values()}
        empty = [o for o in scene.objects if o.get(GROUP_KEY) and o not in full and not _choice(o)
                 and (only is None or o.name in only)]
        if not empty:
            return n
        for o in empty:
            bpy.data.objects.remove(o)
            n += 1


def is_instance(ob):
    """An instance (Alias: an instanced object linked to its original): an empty instancing a collection, other than
    Surfcore's layer symmetry halves."""
    return (ob is not None and ob.type == 'EMPTY' and ob.instance_type == 'COLLECTION'
            and ob.instance_collection is not None and not ob.get("sc_symm_of"))


def expand_instance(inst):
    """Real copies of everything the instance shows (one level), where it shows them; the instance becomes a plain
    group (Alias 2027.1) holding them. Returns the copies."""
    from mathutils import Matrix
    coll = inst.instance_collection
    T = inst.matrix_world @ Matrix.Translation(-coll.instance_offset)
    obs = list(coll.all_objects)
    made = {}
    for o in obs:
        c = o.copy()
        if o.data is not None and o.type in {'MESH', 'CURVE', 'SURFACE'}:
            c.data = o.data.copy()
        for uc in inst.users_collection:
            uc.objects.link(c)
        made[o] = c
    for o, c in made.items():
        if o.parent in made:
            c.parent = made[o.parent]
            c.matrix_parent_inverse = o.matrix_parent_inverse.copy()
            c.matrix_basis = o.matrix_basis.copy()
        else:
            c.parent = None
            c.matrix_world = T @ o.matrix_world
    inst.instance_type = 'NONE'                     # Alias: the instance node stays, as a group of the copies
    inst.instance_collection = None
    inst[GROUP_KEY] = True
    for o, c in made.items():
        if o.parent not in made:
            _parent(c, inst)
    return list(made.values())


def _picked(context):
    return [o for o in context.selected_objects if not o.get("sc_symm_of")]


class SURFCORE_OT_group(bpy.types.Operator):
    """Group (Alias: Edit): put the picked objects into a new group; Pick Object then picks them together"""
    bl_idname = "surfcore.group"
    bl_label = "Group"
    bl_options = {'REGISTER', 'UNDO'}
    group_name: StringProperty(name="Name", default="", options={'SKIP_SAVE'}, description="The new group's name; empty: node, node#2 ... as Alias")

    def execute(self, context):
        from . import remember_selection
        picked = _picked(context)
        single = len(_roots(picked)) == 1
        g = group(context, picked, self.group_name.strip() or "node")
        if g is None:
            self.report({'INFO'}, "Group: pick objects")
            return {'CANCELLED'}
        # Alias 2027.1 (alias_check/GROUP_2027.md): afterwards nothing is picked, except the new group when it was
        # made from one object
        for o in context.selected_objects:
            o.select_set(False)
        if single:
            for o in g.children_recursive:
                if not o.get("sc_display"):
                    o.select_set(True)
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Group: {g.name} with {len(g.children)} member(s)")
        return {'FINISHED'}


class SURFCORE_OT_ungroup(bpy.types.Operator):
    """Ungroup (Alias: Edit): separate the components of the picked objects' groups into individually pickable
    objects (one level)"""
    bl_idname = "surfcore.ungroup"
    bl_label = "Ungroup"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .picking import object_group, owner, picked_units, top_group
        gs, inside = {}, []
        for o in map(owner, _picked(context)):
            if o.get(FILE_KEY) or SWITCH_KEY in o or _file_of(o) is not None:
                inside.append(o)
                continue
            g = o if o.get(GROUP_KEY) else top_group(o)
            if g is not None:
                gs[g] = True
        for u in picked_units(inside) if inside else ():       # (in an imported file: what is picked as a whole, else the group around it)
            g = u if u.get(GROUP_KEY) else object_group(u, False)
            if g is not None:
                gs[g] = True
        gs, states = [g for g in gs if not _choice(g)], [g for g in gs if _choice(g)]
        if states:                                          # (its members would be a state each, one of them visible)
            self.report({'WARNING'}, f"Ungroup: {states[0].name} is a state of the switch {states[0].parent.name}; take it out of the switch first (Variants)")
            if not gs:
                return {'CANCELLED'}
        if not gs:
            self.report({'INFO'}, "Ungroup: pick objects of a group")
            return {'CANCELLED'}
        from . import remember_selection
        n = len(gs)
        moved = ungroup(gs)
        for o in context.selected_objects:          # Alias 2027.1: nothing picked afterwards
            o.select_set(False)
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Ungroup: {n} group(s), {len(moved)} member(s) separated")
        return {'FINISHED'}


class SURFCORE_OT_expand_instances(bpy.types.Operator):
    """Expand Instances (Alias: Edit): real geometry in place of the picked instances (empties instancing a
    collection, Duplicate Object's instances)"""
    bl_idname = "surfcore.expand_instances"
    bl_label = "Expand Instances"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import remember_selection
        from .menutools import INSTANCE_KEY, expand_copy_instance
        insts = [o for o in context.selected_objects if is_instance(o)]
        dups = [o for o in context.selected_objects if INSTANCE_KEY in o]     # Duplicate Object's Instances
        if not insts and not dups:
            self.report({'INFO'}, "Expand Instances: pick instances (empties instancing a collection)")
            return {'CANCELLED'}
        made = []
        for e in insts:
            made += expand_instance(e)
        for e in dups:
            cp = expand_copy_instance(e)
            made += [cp] if cp is not None else []
        for o in made:
            if not o.get("sc_display"):
                o.select_set(True)
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Expand Instances: {len(insts)} instance(s), {len(made)} object(s) made")
        return {'FINISHED'}


class SURFCORE_OT_delete_null_nodes(bpy.types.Operator):
    """Delete Null Nodes (Alias: Delete): remove every group in the scene that holds nothing"""
    bl_idname = "surfcore.delete_null_nodes"
    bl_label = "Delete Null Nodes"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        # Alias 2027.1 asks first (Confirm: "Delete null nodes?", Yes / No)
        return context.window_manager.invoke_confirm(self, event, title="Confirm", message="Delete null nodes?",
                                                     confirm_text="Yes")

    def execute(self, context):
        n = delete_null_nodes(context.scene)
        self.report({'INFO'}, f"Delete Null Nodes: {n} empty group(s) removed")
        return {'FINISHED'}


def draw_box(layout, context):
    row = layout.box().row(align=True)
    row.operator("surfcore.group")
    row.operator("surfcore.ungroup")
    row.operator("surfcore.delete_null_nodes", text="Null Nodes", icon='X')
    layout.operator("surfcore.expand_instances")
    layout.operator("surfcore.create_selection_set")
    layout.operator("surfcore.duplicate_mirror", text="Duplicate > Mirror")


CLASSES = (SURFCORE_OT_group, SURFCORE_OT_ungroup, SURFCORE_OT_expand_instances, SURFCORE_OT_delete_null_nodes)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
