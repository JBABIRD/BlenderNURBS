# SPDX-License-Identifier: GPL-3.0-or-later
"""Twist, Bend and Conform Rig opened again with Query Edit, as Alias' rigs are ("Choose Object Edit > Query Edit. Click any
target geometry": the toolbox and the handles come back).

The rigs change their targets and leave no links to follow; every target keeps a record (key sc_rig): the rig, its options,
its own shape before the rig, what the rig needs besides (the box, the axis curve or the destination as they were) and a mark
of the shape the rig gave it. Query Edit runs the rig again on those shapes, as the last operation: the options window and the
handles work as after the first run. A target that was changed since is left alone.
"""
import json
import uuid

import bpy
import numpy as np

KEY = "sc_rig"


def _mark(ob):
    """The target's shape in a few numbers: any moved CV changes them, the last digits of a stored matrix do not."""
    from .rigs import _world_points
    P = _world_points(ob)
    W = np.sin(np.outer(np.arange(1, len(P) + 1), (12.9898, 78.233)))
    return [len(P), float(np.abs(P).max(initial=0.0)), *(W.T @ P).ravel().tolist()]


def _read(ob):
    try:
        rec = json.loads(ob[KEY]) if ob is not None and KEY in ob else None
    except (TypeError, ValueError):
        return None
    return rec if isinstance(rec, dict) and {"op", "options", "run", "i", "base", "mark"} <= set(rec) else None


def valid(ob):
    """The record of a target that still has the shape its rig gave it, else None."""
    rec = _read(ob)
    if rec is None:
        return None
    a, b = rec["mark"], _mark(ob)
    return rec if a[0] == b[0] and max(abs(x - y) for x, y in zip(a[1:], b[1:])) <= 2e-6 * max(a[1], 1e-9) * a[0] ** 0.5 else None


def write(op, idname, obs, bases, shared):
    """The rig `op` has just moved obs from the shapes `bases` ((kind, world tuple) each); shared: what it needs besides."""
    from .history import tool_options
    run, options = uuid.uuid4().hex, tool_options(op)
    bpy.context.view_layer.update()
    for i, (o, base) in enumerate(zip(obs, bases)):
        o[KEY] = json.dumps({"op": idname, "options": options, "run": run, "i": i, "base": base, "shared": shared, "mark": _mark(o)})


def update(names, **options):
    """The handles changed the rig: its new options (lengths in scene units) and the targets' new shapes."""
    from .units import to_metres
    for n in names:
        o = bpy.data.objects.get(n)
        rec = _read(o)
        if rec is None:
            continue
        lengths = getattr(_cls(rec["op"]), "_sc_length_defaults", {})
        rec["options"].update({k: to_metres(v, bpy.context.scene) if k in lengths else v for k, v in options.items()})
        rec["mark"] = _mark(o)
        o[KEY] = json.dumps(rec)


def _cls(idname):
    return getattr(bpy.types, "SURFCORE_OT_" + idname.split(".")[1], None)


def load(name):
    """(targets, their (kind, tuple) before the rig, shared) of the rig run that changed the object `name`; ValueError."""
    from .latticerig import _as_tuple
    ob = bpy.data.objects.get(name)
    rec = valid(ob)
    if rec is None:
        raise ValueError(f"{name} has no rig, or was changed since")
    found = {}
    for o in bpy.data.objects:
        r = _read(o) if KEY in o else None
        if r and r["run"] == rec["run"] and (r["i"] not in found or o == ob) and valid(o):
            found[r["i"]] = (o, r["base"])
    rows = [found[i] for i in sorted(found)]
    return [o for o, _b in rows], [(b[0], _as_tuple(*b)) for _o, b in rows], rec["shared"]


def reopen(ob):
    """Run the rig of `ob` again as the last operation (nothing changes) and start its handles. True when it ran."""
    from .history import to_call
    rec = valid(ob)
    if rec is None:
        return False
    fn = getattr(bpy.ops.surfcore, rec["op"].split(".")[1])
    return 'FINISHED' in fn('EXEC_DEFAULT', True, sc_again=ob.name, **to_call(rec["op"], rec["options"]))


def again_property():
    return bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})


def picks(obs):
    """The opened rig's targets are the picked objects (as after its first run)."""
    from .prompts import _repick
    _repick(bpy.context, obs)


def drop(ob):
    if ob is not None and KEY in ob:
        del ob[KEY]
