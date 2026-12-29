# SPDX-License-Identifier: GPL-3.0-or-later
"""Groups (empties with cadshare.GROUP_KEY) around objects: which group is meant by what is picked, common groups, ungrouping. Shared with Surfcore
Exchange: nothing here may need the rest of the add-on."""
import bpy

from .cadshare import FILE_KEY, GROUP_KEY

SWITCH_KEY = "surfcore_switch"      # (switches.KEY)


def owner(ob):
    """The pickable object for `ob` (a displayed surface maps to its cage)."""
    if ob is not None and ob.get("sc_display") and ob.parent is not None:
        return ob.parent
    return ob


def top_group(ob):
    """The outermost Alias group (an imported file or IGES group: an empty with sc_group) holding `ob`."""
    g, p = None, ob.parent if ob is not None else None
    while p is not None:
        if p.get("sc_group"):
            g = p
        p = p.parent
    return g


def children_table():
    """{object: its children}, made once for many questions (Blender's own `children` looks through the whole file every time)."""
    kids = {}
    for o in bpy.data.objects.values():
        if o.parent is not None:
            kids.setdefault(o.parent, []).append(o)
    return kids


def _below(g, kids):
    todo, out = list(kids.get(g, ())), []
    while todo:
        o = todo.pop()
        out.append(o)
        todo.extend(kids.get(o, ()))
    return out


def inner_group(ob):
    """The group an object is picked with: inside an imported file the one it sits in, elsewhere the outermost one; a switch ends it (its versions are
    objects of their own: moving one leaves the hidden ones where they are). None: the object is in no group."""
    out, p = [], ob.parent if ob is not None else None
    while p is not None:
        if p.get(FILE_KEY):
            return out[0] if out else None
        if SWITCH_KEY in p:
            break
        if p.get(GROUP_KEY):
            out.append(p)
        p = p.parent
    return out[-1] if out else None


def picked_units(obs):
    """The objects `obs` as units, in order: the outermost group whose pickable members are all picked stands for them (an imported file's node too,
    when everything in it is picked), else each object for itself."""
    kids, full, out = children_table(), {}, {}

    def whole(g):
        if g not in full:
            geo = [m for m in _below(g, kids) if not m.get("sc_display") and not m.get("sc_group") and m.visible_get()]
            full[g] = bool(geo) and all(m.select_get() for m in geo)
        return full[g]
    for o in obs:
        o = owner(o)
        best, p = o, o if o.get("sc_group") else o.parent
        while p is not None and not (SWITCH_KEY in p and not p.select_get()):       # (a switch counts only when it is picked itself)
            if p.get("sc_group") and whole(p):
                best = p
            p = p.parent
        out[best] = True
    return list(out)


def file_of(ob):
    """The node of the imported file (or the switch, switches.py) that `ob` is in, or None."""
    p = ob.parent
    while p is not None and not p.get(FILE_KEY) and SWITCH_KEY not in p:
        p = p.parent
    return p


def roots(obs):
    """The picked objects as Alias sees them: each object's outermost group, else the object (no display children,
    no group empties picked by themselves twice). Inside an imported file: the groups picked as a whole, else the object."""
    out, inside = {}, []
    for o in obs:
        o = owner(o)
        if o.get(FILE_KEY) or SWITCH_KEY in o or file_of(o) is not None:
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


def common(obs):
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
