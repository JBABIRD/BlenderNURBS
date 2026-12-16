# SPDX-License-Identifier: GPL-3.0-or-later
"""The visual orientation of a surface, as Alias 2027.1 (alias_check/ORIENTATION_2027.md).

A surface has two orientations: the geometric one (the normal du x dv of its CVs) and the visual one, which is the
geometric one unless the surface's "opposite" flag is set (OPPOSITE on the cage). The flag changes what is shown only:
the display mesh of such a surface is wound the other way round and its normals are negated, so that shading and every
diagnostic shade that looks at the normals follow the visual orientation; CVs, knots, edges and trims stay.

Measured in Alias: Draft Angle, Curvature Evaluation and Multi Color > Show Orientation Visual follow the visual
orientation, Show Orientation Geometric and the modelling tools (Surface Offset, Offset) the geometric one; a copy and
the pieces of a surface (Detach, NURBS to Bezier, Offset's copy) keep the flag, a new surface (Surface Offset) has none.
What turns the geometry on purpose (Set Geometric Surface Orientation, Reverse Surface UV, Unify Surface Orientation >
Visual And Geometric) clears it.
"""
import numpy as np

OPPOSITE = "sc_opposite"        # on the cage, on its display object (read by the materials) and on the display mesh
                                # (there: the mesh is wound the other way round)


def opposite(ob):
    """Whether the surface is shown from its back (Alias' "opposite" flag)."""
    return bool(ob.get(OPPOSITE))


def _mark(idb, on):
    if on:
        idb[OPPOSITE] = 1
    elif OPPOSITE in idb:
        del idb[OPPOSITE]


def put_normals(ob, disp, normals):
    """The display mesh of `ob` gets its normals per point (geometric, as evaluated), turned with its winding when the
    surface is shown from its back."""
    from .importing import set_point_normals
    me, on = disp.data, opposite(ob)
    if on != bool(me.get(OPPOSITE)):
        me.flip_normals()
        _mark(me, on)
    if on != bool(disp.get(OPPOSITE)):
        _mark(disp, on)
    set_point_normals(me, -np.asarray(normals, dtype=np.float32).reshape(-1, 3) if on else normals)


def set_opposite(ob, on):
    """Set or clear the flag of a surface; its display and the diagnostic shade that is on follow. CVs, knots, trims and
    history stay. Returns True when it changed."""
    from . import display_child
    on = bool(on)
    if opposite(ob) == on:
        return False
    _mark(ob, on)
    disp = display_child(ob)
    if disp is None or disp.type != 'MESH':
        return True
    me = disp.data
    a = me.attributes.get("custom_normal")
    n = np.empty(3 * len(me.vertices), np.float32)
    known = a is not None and len(a.data) == len(me.vertices)
    if known:
        a.data.foreach_get("vector", n)
        if bool(me.get(OPPOSITE)):
            n = -n
    if known:
        put_normals(ob, disp, n)
    else:
        from . import rebuild_display
        rebuild_display(ob)
    me.update()
    disp.update_tag()
    from . import curveval
    curveval.refresh_object(ob)
    return True


def shown_surface(ob, uvs=None, world=True):
    """(SurfT, uvs) whose normal du x dv is the visual one: the surface itself, or for an opposite one the same surface
    with U reversed and the parameters `uvs` following, so that signed curvatures and draft angles are those seen."""
    from . import surface_tuple
    S = surface_tuple(ob, world)
    if not opposite(ob):
        return S, uvs
    from .surfedit import domain, reverse_u
    (u0, u1), _v = domain(S)
    return reverse_u(S), None if uvs is None else [(u0 + u1 - p[0], p[1]) for p in uvs]
