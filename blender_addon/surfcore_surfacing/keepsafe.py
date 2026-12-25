# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender's own commands on Surfcore objects: what they do to an object without knowing Surfcore's data on it is put right here, at the
top of the depsgraph handler.

- Object > Apply and Set Origin change the mesh and the object's transform together; a surface or curve with its controls off has an
  empty mesh, its CVs (`sc_cv`) take the change here, else the object jumps and loses its size (`applied`).
- Clear Parent takes the displayed surface off its surface: it would stay behind as a dead picture (`rejoin`).
- An object outside the evaluation (a collection switched off with its check box or monitor icon, another scene) has no world matrix after
  a file is opened or an undo: what is built from it would be built at the origin (`put_places`).
- File > Append brings a part from a file saved with a diagnostic shade on: it would show that shade until one is switched on and off
  here (`shade_as_here`)."""

import bpy
import numpy as np
from mathutils import Matrix

from .nametable import objects_by_name

_was = {}                       # session id -> world matrix of the surfaces and curves with empty meshes, as last seen
_ONE = Matrix.Identity(4)


def _kind(ob):
    from . import SURF_KEY
    return "S" if SURF_KEY in ob else "C" if "sc_curve" in ob else None


def _hollow(ob):
    """A surface or curve whose CVs are only in its key (controls off)."""
    return ob.type == 'MESH' and _kind(ob) is not None and "sc_cv" in ob and not len(ob.data.vertices) and ob.library is None and ob.mode == 'OBJECT'


def look():
    """After a file was opened: the places of the objects outside the evaluation, and where the others are (Blender works that out later)."""
    put_places()
    _was.clear()
    for o in bpy.data.objects:
        if "sc_cv" in o and _hollow(o):
            _was[o.session_uid] = (_placed(o) if o.matrix_world == _ONE else None) or o.matrix_world.copy()


# --------------------------------------------------------------------------- places outside the evaluation

def _placed(ob, depth=0):
    """The world matrix by the object's own channels and its parents'; None when something else moves it."""
    if depth > 64 or len(ob.constraints) or ob.animation_data is not None:
        return None
    if ob.parent is None:
        return ob.matrix_basis.copy()
    if ob.parent_type != 'OBJECT':
        return None
    up = ob.parent.matrix_world
    if up == _ONE:                                  # its own, or not evaluated either
        up = _placed(ob.parent, depth + 1)
    return None if up is None else up @ ob.matrix_parent_inverse @ ob.matrix_basis


def put_places():
    """The world matrices of the objects Blender does not evaluate, where they are missing (the identity)."""
    seen = {o.session_uid for o in bpy.context.view_layer.objects if o is not None}
    off = {o.session_uid for c in bpy.data.collections if c.hide_viewport for o in c.all_objects}
    for o in [o for o in bpy.data.objects if o.session_uid not in seen or o.session_uid in off]:
        if o.library is not None or o.matrix_world != _ONE:
            continue
        W = _placed(o)
        if W is None or W == _ONE:
            continue
        own = {n: tuple(getattr(o, n)) for n in ("location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle", "scale")}
        o.matrix_world = W                          # (this writes the channels too: they get their exact values back)
        for n, v in own.items():
            setattr(o, n, v)


# --------------------------------------------------------------------------- the displayed surface taken off its surface

def rejoin(disp):
    """A display whose parent is no surface or curve any more goes back to the one it is named after, unless that has another."""
    if disp.library is not None or (disp.parent is not None and _kind(disp.parent) is not None):
        return False
    for end in (" surface", " curve"):
        if disp.name.endswith(end):
            ob = bpy.data.objects.get(disp.name[:-len(end)])
            if ob is None or _kind(ob) != ("S" if end == " surface" else "C") or ob.library is not None \
                    or any(c.get("sc_display") for c in ob.children):
                return False
            _own_place(disp, ob)
            return True
    return False


def _own_place(disp, ob):
    disp.parent = ob
    disp.matrix_parent_inverse = _ONE.copy()
    disp.matrix_basis = _ONE.copy()


# --------------------------------------------------------------------------- Apply, Set Origin

def _samples(ob, disp):
    """Some points of the display as they are, and where the stored CVs have them (both in their own spaces), or None."""
    from . import sc, surface_tuple
    from .curves import curve_tuple
    from .curveval import UV_ATTR
    vs = disp.data.vertices
    n = len(vs)
    if not n:
        return None
    if _kind(ob) == "C":
        Q = sc.curve_polyline(curve_tuple(ob), 24)
        if len(Q) != n:
            return None
        at = range(n)
    else:
        a = disp.data.attributes.get(UV_ATTR)
        if a is None or len(a.data) != n:
            return None
        at = sorted({int(i) for i in np.linspace(0, n - 1, 12)})
        Q = sc.surface_eval(surface_tuple(ob), [tuple(a.data[i].vector) for i in at])[0]
    return np.array([tuple(vs[i].co) for i in at]), np.array([tuple(q)[:3] for q in Q], dtype=np.float64)


def _through(M, P):
    M = np.array(M, dtype=np.float64)
    return P @ M[:3, :3].T + M[:3, 3]


def applied(ob, touched):
    """Was the object's transform (or a part of it) written into its geometry? The CVs of an object with controls off then take it. It is
    seen by the display: it stayed where it was in the world, or its mesh was changed as well (`touched`: its geometry was updated)."""
    was, now = _was.get(ob.session_uid), ob.matrix_world.copy()
    _was[ob.session_uid] = now
    if was is None or was == now:
        return False
    from . import display_child
    disp = display_child(ob)
    if disp is None or disp.type != 'MESH':
        return False
    L = disp.matrix_parent_inverse @ disp.matrix_basis
    if L == _ONE and disp.session_uid not in touched:
        return False                                # (an ordinary move)
    got = _samples(ob, disp)
    if got is None or abs(now.determinant()) < 1e-30:
        return False
    A = np.linalg.inv(np.array(now, dtype=np.float64)) @ np.array(was, dtype=np.float64)
    P, Q = _through(L, got[0]), got[1]
    want = _through(A, Q)
    tol = 1e-5 * max(float(np.abs(want).max()), float(np.abs(A[:3, 3]).max()), 1e-30)
    if np.abs(P - want).max() > tol or np.abs(P - Q).max() <= tol:
        return False
    cv = np.array(ob["sc_cv"], dtype=np.float64).reshape(-1, 3)
    ob["sc_cv"] = [float(x) for x in _through(A, cv).ravel()]
    if L != _ONE:
        _own_place(disp, ob)
    return True


def updated(depsgraph):
    """The depsgraph handler's first step."""
    obs, touched = [], set()
    for upd in depsgraph.updates:
        if isinstance(upd.id, bpy.types.Object):
            ob = upd.id.original
            if ob.get("sc_display"):
                if upd.is_updated_geometry:
                    touched.add(ob.session_uid)
                if upd.is_updated_transform:
                    rejoin(ob)
            elif upd.is_updated_transform and _hollow(ob):
                obs.append(ob)
    with objects_by_name():                         # (each one's display: one name table)
        for ob in obs:
            applied(ob, touched)


# --------------------------------------------------------------------------- appended from another file

def shade_as_here(obs):
    """The displays among `obs` drawn as this scene draws them: with the shade that is on, else with their own material."""
    from . import SURF_KEY, surface_material
    from .cadio import _ours, diagnostic_shade_on, display_material_for, show_material
    from .curveval import refresh_object
    n = 0
    for o in obs:
        if not o.get("sc_display") or o.type != 'MESH' or o.library is not None or o.data.library is not None:
            continue
        shown = [s.material for s in o.material_slots if s.material is not None]
        if any(_ours(m) and m != surface_material(False) for m in shown):
            show_material(o, display_material_for(o, False))
            n += 1
        if diagnostic_shade_on(bpy.context.scene) and o.parent is not None and SURF_KEY in o.parent:
            refresh_object(o.parent)
    return n


@bpy.app.handlers.persistent
def _on_import(got, *_args):
    try:
        shade_as_here([i.id for i in got.import_items if i.append_action in {'COPY_LOCAL', 'MAKE_LOCAL', 'REUSE_LOCAL'} and isinstance(i.id, bpy.types.Object)])
    except Exception as e:
        print(f"surfcore: shades of the appended objects: {e!r}")


@bpy.app.handlers.persistent
def _on_load(*_args):
    look()


@bpy.app.handlers.persistent
def _on_undo(*_args):
    put_places()


def _later():
    look()                                          # (no bpy.data in register)


def _handlers():
    H = bpy.app.handlers
    return (H.load_post, _on_load), (H.undo_post, _on_undo), (H.redo_post, _on_undo), (H.blend_import_post, _on_import)


def register():
    _was.clear()
    for hl, fn in _handlers():
        hl.insert(0, fn)
    bpy.app.timers.register(_later, first_interval=0.0)


def unregister():
    for hl, fn in _handlers():
        if fn in hl:
            hl.remove(fn)
    if bpy.app.timers.is_registered(_later):
        bpy.app.timers.unregister(_later)
    _was.clear()
