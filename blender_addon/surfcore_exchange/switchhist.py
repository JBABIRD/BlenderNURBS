# SPDX-License-Identifier: GPL-3.0-or-later
"""What switches (switches.py) need besides the objects, without Surfcore Surfacing's construction history (its module of this name): little."""
import bpy

# construction history and links of Surfcore Surfacing's objects: a copy made here is not built again by them
HISTORY = ("sc_build", "sc_tool", "sc_sblend", "sc_corner", "sc_align", "sc_blend", "sc_trim_history", "sc_stitch", "sc_symmodel", "sc_symalign", "sc_subd_align",
           "sc_rig")


def unpick_edges(_scene, _gone):
    pass


def note_new():
    pass


def pick_order():
    return ()


def built_new(_new):
    pass


def copy_shell(context, name):
    """The copy of a version has shells of its own, else an export would join both. (The copy's name, its collection or None.)"""
    taken, k = {o["sc_shell"] for o in bpy.data.objects.values() if "sc_shell" in o} | set(bpy.data.collections.keys()), 2
    while f"{name}#{k}" in taken:
        k += 1
    old = bpy.data.collections.get(name)
    if old is None:
        return f"{name}#{k}", None
    new = bpy.data.collections.new(f"{name}#{k}")
    next((c for c in [context.scene.collection, *bpy.data.collections] if old.name in c.children), context.scene.collection).children.link(new)
    return new.name, new


def copied(made):
    """New Version, {object: its copy} just made. Returns the names of the copies that lost a construction history."""
    lost = []
    for c in made.values():
        if any([k in c for k in HISTORY]):
            lost.append(c.name)
            for k in HISTORY:
                c.pop(k, None)
        if "sc_own_name" in c:
            c["sc_own_name"] = c.name
    return lost


def settled(_context, _made):
    pass
