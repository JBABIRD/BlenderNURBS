# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit > Group, Edit > Ungroup and Delete > Delete Null Nodes, after Alias 2027.

Alias' tool clips: Ungroup "Separates the components of a group into individually pickable objects"; Delete Null
Nodes removes group nodes that hold nothing.

A group is an empty with `sc_group` and the objects parented to it (as the IGES import makes them, importing.py); Pick
Object picks a group as a whole. Group puts the picked objects (for objects already in a group: their outermost
group) into a new group "node" at the origin; Ungroup dissolves the picked objects' outermost groups one level (their
members move up to the group's parent, staying where they are); Delete Null Nodes removes groups with nothing in them.
"""
import bpy

from .importing import GROUP_KEY, _parent


def _roots(obs):
    """The picked objects as Alias sees them: each object's outermost group, else the object (no display children,
    no group empties picked by themselves twice)."""
    from .picking import top_group
    out = []
    for o in obs:
        if o.get("sc_display"):
            o = o.parent or o
        g = top_group(o)
        r = g if g is not None else o
        if r not in out:
            out.append(r)
    return out


def group(context, obs, name="node"):
    """A new group holding `obs` (their outermost groups). Returns the group empty."""
    from .importing import new_group
    roots = _roots(obs)
    if not roots:
        return None
    g = new_group(context, name)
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


def delete_null_nodes(scene, only=None):
    """Remove group empties that hold nothing (repeatedly: a group of empty groups goes too). `only`: restrict to
    these objects (names). Returns how many."""
    n = 0
    while True:
        empty = [o for o in scene.objects if o.get(GROUP_KEY) and not o.children
                 and (only is None or o.name in only)]
        if not empty:
            return n
        for o in empty:
            bpy.data.objects.remove(o)
            n += 1


def _picked(context):
    return [o for o in context.selected_objects if not o.get("sc_symm_of")]


class SURFCORE_OT_group(bpy.types.Operator):
    """Group (Alias: Edit): put the picked objects into a new group; Pick Object then picks them together"""
    bl_idname = "surfcore.group"
    bl_label = "Group"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import remember_selection
        g = group(context, _picked(context))
        if g is None:
            self.report({'INFO'}, "Group: pick objects")
            return {'CANCELLED'}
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
        from .picking import top_group
        gs = []
        for o in _picked(context):
            g = o if o.get(GROUP_KEY) else top_group(o.parent if o.get("sc_display") and o.parent else o)
            if g is not None and g not in gs:
                gs.append(g)
        if not gs:
            self.report({'INFO'}, "Ungroup: pick objects of a group")
            return {'CANCELLED'}
        n = len(gs)
        moved = ungroup(gs)
        self.report({'INFO'}, f"Ungroup: {n} group(s), {len(moved)} member(s) separated")
        return {'FINISHED'}


class SURFCORE_OT_delete_null_nodes(bpy.types.Operator):
    """Delete Null Nodes (Alias: Delete): remove groups that hold nothing"""
    bl_idname = "surfcore.delete_null_nodes"
    bl_label = "Delete Null Nodes"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        n = delete_null_nodes(context.scene)
        self.report({'INFO'}, f"Delete Null Nodes: {n} empty group(s) removed")
        return {'FINISHED'}


def draw_box(layout, context):
    row = layout.box().row(align=True)
    row.operator("surfcore.group")
    row.operator("surfcore.ungroup")
    row.operator("surfcore.delete_null_nodes", text="Null Nodes", icon='X')


CLASSES = (SURFCORE_OT_group, SURFCORE_OT_ungroup, SURFCORE_OT_delete_null_nodes)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
