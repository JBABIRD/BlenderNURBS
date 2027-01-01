# SPDX-License-Identifier: GPL-3.0-or-later
"""Built surfaces written while they are in Edit Mode (user report 2027-01-01: a fillet did not follow its masters while its own CVs were shown, as Pick CV
puts all of them into Edit Mode together).

Blender's Move keeps the picked CVs by their address: the mesh of a surface with picked CVs never gets other vertices while a tool may run (`can_write`), it is
built when Edit Mode is left. And Blender's undo in Edit Mode brings back the mesh only, not the values on the object: what was written last would look like
a change by hand. So every build in Edit Mode notes the values that belong to the CVs before and after it, and after an undo those of the CVs that are
there now come back (`undone`)."""
import bmesh
import bpy
import numpy as np

KEEP = 400                                         # states per surface (every mouse move of a drag is one)
_states = {}                                       # session id: {the CVs in the mesh (bytes): the values}
_hand = ("sc_surface", "sc_cv", "sc_build", "sc_sblend", "sc_corner", "sc_trim", "sc_report")


def _verts(ob):
    bm = bmesh.from_edit_mesh(ob.data)
    bm.verts.ensure_lookup_table()
    return bm


def _place(ob):
    return np.array([tuple(v.co) for v in _verts(ob).verts], dtype=np.float32).tobytes()


def _values(ob):
    from .handchange import KEYS
    from .surftools import BUILT_FROM
    return {k: ob[k].to_list() if hasattr(ob[k], "to_list") else ob[k] for k in (*_hand, *KEYS, BUILT_FROM) if k in ob}


def can_write(ob, count):
    """May a surface of `count` CVs be written into this one in Edit Mode now?"""
    bm = _verts(ob)
    return len(bm.verts) == count or not any(v.select for v in bm.verts)


def remember(ob):
    """The values on the object belong to the CVs in its mesh as they are now."""
    if ob.mode != 'EDIT':
        return
    some = _states.setdefault(ob.session_uid, {})
    at = _place(ob)
    some.pop(at, None)
    some[at] = _values(ob)
    while len(some) > KEEP:
        some.pop(next(iter(some)))


def write(ob, pts, nu, nv):
    """The CVs (local) into the mesh in Edit Mode, what is picked stays picked."""
    from . import hull_edges
    bm = _verts(ob)
    if len(bm.verts) == len(pts) and len(bm.edges) == len(hull_edges(nu, nv)):
        for v, p in zip(bm.verts, pts):
            v.co = p
        bmesh.update_edit_mesh(ob.data, loop_triangles=False, destructive=False)
        return
    bm.clear()
    vs = [bm.verts.new(p) for p in pts]
    bm.verts.ensure_lookup_table()
    for a, b in hull_edges(nu, nv):
        bm.edges.new((vs[a], vs[b]))
    bm.verts.index_update()
    bmesh.update_edit_mesh(ob.data, loop_triangles=False, destructive=True)


def undone():
    """After an undo or redo in Edit Mode."""
    if bpy.context.mode != 'EDIT_MESH':
        return
    for ob in bpy.context.objects_in_mode:
        some = _states.get(ob.session_uid)
        was = some.get(_place(ob)) if some else None
        if was is None:
            continue
        for k in [k for k in _values(ob) if k not in was]:
            del ob[k]
        for k, v in was.items():
            ob[k] = v


def forget():
    _states.clear()
