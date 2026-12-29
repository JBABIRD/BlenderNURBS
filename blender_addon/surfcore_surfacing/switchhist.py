# SPDX-License-Identifier: GPL-3.0-or-later
"""What switches (switches.py, shared with Surfcore Exchange) need from the rest of Surfcore Surfacing: picked edges, the order of the picks, construction
history, shells and Mirror Display's pictures. Surfcore Exchange has a module of the same name with the little that is left without them."""
import contextlib
import json

import bpy
import numpy as np


def unpick_edges(scene, gone):
    """Edges of hidden objects are no longer picked."""
    from .edges import SCENE_KEY, picked, set_picked
    if len(scene.get(SCENE_KEY, "")) > 2:
        names = {o.name for o in gone}
        edges = picked(scene)
        keep = [e for e in edges if e[0] not in names]
        if len(keep) < len(edges):
            set_picked(scene, keep)


def note_new():
    """What is picked from now on is meant for the next tool."""
    from . import surftools
    surftools.note_new()


def pick_order():
    """The names of the picked objects in the order they were picked."""
    from .surftools import _pick_order
    return _pick_order


@contextlib.contextmanager
def keeps_versions(context, op):
    """Around a tool's run (prompts._remember_inputs): what it makes from one version goes into it."""
    from .switches import any_here
    if not any_here():
        yield
        return
    from .nametable import object_named, session_ids
    from .switches import take_in
    before = session_ids()
    yield
    now = session_ids()
    new = set(np.setdiff1d(now, before).tolist())
    if not new:
        return
    try:
        names = json.loads(op.sc_inputs or "[]") + [e[0] for e in json.loads(op.sc_input_edges or "{}").get("edges", ())]
    except (AttributeError, KeyError, TypeError, ValueError):
        return
    obs = bpy.data.objects.values()
    take_in(context, [o for o, u in zip(obs, now.tolist()) if u in new], [o for o in map(object_named, dict.fromkeys(names)) if o is not None])


def built_new(new):
    """Pieces the history has made in an update go where their inputs are."""
    from .nametable import object_named
    from .renames import named
    from .switches import take_in
    for o in new:
        if "sc_build" in o and o.parent is None:
            obs = [object_named(n) for n in dict.fromkeys(n for n, _sure in named(o["sc_build"], "sc_build"))]
            take_in(bpy.context, [o], [x for x in obs if x is not None and x != o])


def copy_shell(context, name):
    """A shell's faces name their collection; the copy of a version has one of its own. (The copy's name, its collection.)"""
    from .layers import _parent_of, copy_name
    if name not in bpy.data.collections:
        return name, None
    c = bpy.data.collections.new(copy_name(name))
    _parent_of(context.scene, bpy.data.collections[name]).children.link(c)
    return c.name, c


def outside_only_read(o, key, outside):
    """May the copy of a version keep a link to objects outside of it (names)? When it only reads them: a surface built from a curve that all versions
    share follows it in each of them. Not when its tool changes them (a fillet that trims a surface outside), and not when it names other results
    of its run there."""
    from .renames import named
    if key in ("sc_blend", "sc_align", "sc_sblend"):
        return True
    if key in ("sc_build", "sc_trim_history"):
        sure = {n for n, s in named(o[key], key) if s}
        try:
            d = json.loads(o[key])
        except ValueError:
            return False
        return key == "sc_trim_history" or outside <= sure and not outside & set(d.get("retrim") or ()) and not outside & set(d.get("cuts") or ())
    return key == "sc_tool" and "sc_build" in o


def copied(made):
    """New Version, {object: its copy} just made: the histories of the copies name the copies. Returns the names of those that lost theirs."""
    from . import fresh_displays, renames
    from .nametable import objects_by_name
    fresh_displays.update(c.name for c in made.values())
    batch = [c for c in made.values() if "sc_display" not in c]
    with objects_by_name():
        renames._copies([c for c in batch if renames.OWN in c], outside_only_read)
    for c in batch:
        renames._sign(c)
    for c in made.values():
        renames._names[c.session_uid] = c.name              # (not taken for copies made by Blender once more)
    return [c.name for o, c in made.items() if any([k in o and k not in c for k in renames.LINKS])]


def settled(context, made):
    """The same after the view layer's update: the copies count as built, and get the pictures (Mirror Display, Wheel Instances) of their originals."""
    from . import surftools, symmdisp
    from .nametable import objects_by_name
    batch = [c for c in made.values() if "sc_display" not in c]
    with objects_by_name():
        surftools.note_built([c.name for c in batch])
    surftools.first_marks(batch)
    pics = symmdisp.pictures(context.scene)
    for o, c in made.items():
        pic = pics.get(o.session_uid) if pics else None
        if pic is not None:
            axis, plane = symmdisp.frame_objects(pic)
            symmdisp.show(context, c, symmdisp.spec_of(pic), made.get(axis, axis), made.get(plane, plane))
