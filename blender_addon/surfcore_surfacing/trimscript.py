# SPDX-License-Identifier: GPL-3.0-or-later
"""Trim Surface from a script: bpy.ops.surfcore.trim('EXEC_DEFAULT', surfaces=..., cutters=..., trim_type=..., point=...).

Drives a TrimSession (trimtool.py) with object names and points in space in place of the picks in the view: the surfaces, the trimming
objects (a surface: Intersect; a curve: Project; a curve on one of the surfaces: as it lies there), the region selectors, then Keep /
Discard / Divide. All is looked at before anything is cut: what does not work raises Refused, and nothing has changed then. The
settings of the tool in the view (Trim Control) are put back afterwards.
"""
import json
import math

import bpy
import numpy as np

from . import trimregions as tr


class Refused(ValueError):
    """Why nothing is trimmed (the operator's report)."""


# --------------------------------------------------------------------------- what the options name

def names_of(text, what):
    """Object names of an option: one name, or a JSON list of names."""
    if not text or text in bpy.data.objects:
        return [text] if text else []
    try:
        v = json.loads(text)
    except ValueError:
        v = [text]
    v = [v] if isinstance(v, str) else v
    if not isinstance(v, list) or not all(isinstance(n, str) for n in v):
        raise Refused(f"{what}: one object name or a JSON list of names is needed")
    missing = [n for n in v if n not in bpy.data.objects]
    if missing:
        raise Refused(f"{what}: no object named {', '.join(missing)}")
    return list(dict.fromkeys(v))


def points_of(op):
    """The points of `point` and `points` (world, scene units)."""
    out = [tuple(op.point)] if op.properties.is_property_set("point") else []
    if op.points:
        try:
            v = json.loads(op.points)
            v = [v] if v and not isinstance(v[0], (list, tuple)) else v
            more = [tuple(float(c) for c in p) for p in v]
        except (ValueError, TypeError, KeyError):
            more = [()]
        if any(len(p) != 3 for p in more):
            raise Refused("points: a JSON list of [x, y, z] is needed")
        out += more
    if any(not math.isfinite(c) for p in out for c in p):
        raise Refused("a point is not a finite number")
    return out


def usable(context, name, target):
    """The surface or curve of that name (its cage where the display was named), when it can be used."""
    from . import is_surface
    from .curves import is_sc_curve
    from .picking import on_reference_layer
    ob = bpy.data.objects[name]
    if ob.get("sc_display") and ob.parent is not None:
        ob = ob.parent
    if target and not is_surface(ob):
        raise Refused(f"{name} is not a surface")
    if not target and not is_surface(ob) and not is_sc_curve(ob):
        raise Refused(f"{name} is neither a surface nor a curve")
    if context.view_layer.objects.get(ob.name) != ob:
        raise Refused(f"{name} is not in the view layer")
    if ob.hide_viewport or all(c.hide_viewport for c in ob.users_collection):    # (Blender does not evaluate it: its place may be old)
        raise Refused(f"{name} is disabled in viewports")
    if target and (ob.library is not None or ob.hide_select or on_reference_layer(ob)):
        raise Refused(f"{name} is locked (linked, not selectable or on a Reference layer)")
    return ob


def picked(context):
    """(surface names, cutter names) of the current pick: the first picked surface is trimmed by the others (as Curve Trim)."""
    from . import is_surface
    from .curves import is_sc_curve
    from .surftools import _pick_order
    obs = [(o.parent or o) if o.get("sc_display") else o for o in context.selected_objects]
    obs = [o for o in dict.fromkeys(obs) if is_surface(o) or is_sc_curve(o)]
    if all(o.name in _pick_order for o in obs):
        obs.sort(key=lambda o: _pick_order.index(o.name))
    else:                                       # (picked by a script: the active one first)
        obs.sort(key=lambda o: o != context.view_layer.objects.active)
    first = next((o.name for o in obs if is_surface(o)), None)
    return [first] if first else [], [o.name for o in obs if o.name != first]


# --------------------------------------------------------------------------- the picks

def pick_all(context, s, st, obs, cutters, given, chain):
    """Surfaces and trimming objects into the session; the messages of those that do nothing."""
    from . import is_surface
    from .surfedit import COS_KEY
    from .trimtool import chain_of
    notes = []
    for ob in obs:
        s.add_surface(context, ob)
    names = {o.name for o in cutters}
    if given:                                   # only the named ones cut (as Ctrl+click on the others in the view)
        s.curves = [c for c in s.curves if c["obj"] in names]
    for c in cutters:
        s.message = ""
        on = json.loads(c[COS_KEY]).get("surface") if COS_KEY in c else None
        if on in s.surfs:                       # (also one that is a trim edge already: it bounds nothing new)
            s._add_cos(c, bpy.data.objects[on])
        elif is_surface(c):
            s.add_intersect(context, c)
        else:
            for q in [c] + (chain_of(context, c) if chain else []):
                s.add_curve(context, q, getattr(context, "region_data", None))
        if s.message:
            notes.append(s.message)
    s.message = ""
    s._dirty()
    return notes


def spot(ob, S, p):
    """The point of the surface's trimmed area closest to p: (distance, (u, v), distance to the whole surface)."""
    from . import sc
    from .importing import TRIM_KEY
    from .surfedit import current_loops
    u, v, d = sc.surface_closest(S, p)
    if TRIM_KEY not in ob:
        return d, (u, v), d
    r = sc.face_closest_many(S, [[tuple(q[:2]) for q in lp] for lp in current_loops(ob)], [p])[0]
    return r[3], (r[0], r[1]), d


def region_at(R, uv, dom):
    """The regions touching uv: one inside a region or on the border, more on a trimming curve."""
    eps = [1e-6 * (b - a) for a, b in dom]
    around = [(uv[0] + eps[0] * math.cos(a), uv[1] + eps[1] * math.sin(a)) for a in np.linspace(0.1, 0.1 + 2 * math.pi, 8, endpoint=False)]
    return list(dict.fromkeys(f for f in map(R.face_at, around) if f is not None))


def select_regions(context, s, points, kind):
    """A region selector for each point, on the surface it lies closest to."""
    from .surfedit import domain, sworld
    from .trimtool import _mm_per
    data = {n: sworld(bpy.data.objects[n]) for n in s.surfs}
    for p in points:
        at = "({:.6g}, {:.6g}, {:.6g})".format(*p)
        (d, uv, whole), name = min(((spot(bpy.data.objects[n], data[n], p), n) for n in s.surfs), key=lambda x: x[0][0])
        size = float(np.linalg.norm(np.ptp(np.array(data[name][6], dtype=np.float64), axis=0)))
        if d > size:                            # farther off than the surface is large: another place or other units are meant
            raise Refused(f"the point {at} lies {d * _mm_per(context):.4g} mm off {name}")
        if d > 0.01 * size and whole < 0.1 * d:
            raise Refused(f"the point {at} lies on a part of {name} that is trimmed away")
        found = region_at(s.regions(context, name), uv, domain(data[name]))
        if len(found) != 1:
            raise Refused(f"the point {at} lies on " + (f"a trimming curve of {name}, between regions" if found else f"no region of {name}"))
        s.add_selector(name, uv if s.regions(context, name).face_at(uv) == found[0] else s.regions(context, name).middle_uv(found[0]), kind)


def drop_uncut(context, s, kind):
    """Surfaces that would stay as they are taken out of the session; why, for each."""
    from .surfedit import current_loops, domain, sworld
    notes = []
    for name in list(s.surfs):
        ob = bpy.data.objects[name]
        loops = current_loops(ob)
        R, was = s.regions(context, name), len(tr.Regions(loops, [], domain(sworld(ob))).faces())
        sel = {R.face_at(q[1]) for q in s.selectors if q[0] == name}
        crossed = any(name in c["per"] for c in s.curves)
        if len(R.faces()) <= was and (crossed or was < 2):
            why = f"the trimming curves do not divide {name}" if crossed else f"nothing crosses {name}" if s.curves else \
                f"{name} has no curves on surface, and no cutters are given"
            if crossed:
                gaps = s.open_places(context, name)[2]
                why += f": {gaps}" if gaps else ""
        elif not sel:
            why = f"no point lies on {name}"
        elif kind == "KEEP" and sel == set(R.faces()):
            why = f"every region of {name} is kept"
        elif kind == "DISCARD" and sel == set(R.faces()):
            why = f"nothing would be left of {name}"
        else:
            continue
        notes.append(why)
        s.remove_surface(name)
    return notes


# --------------------------------------------------------------------------- the run

def _before(s):
    from .importing import TRIM_KEY
    from .surfedit import STAGES_KEY
    from .trimtool import HISTORY_KEY, STAGE_COS_KEY, TOOL_KEY, USED_KEY
    obs = [bpy.data.objects[n] for n in s.surfs] + [bpy.data.objects[c["obj"]] for c in s.curves if c["kind"] == "COS"]
    keys = (TRIM_KEY, STAGES_KEY, STAGE_COS_KEY, HISTORY_KEY, TOOL_KEY, USED_KEY)
    return {o.name: {k: o.get(k) for k in keys} for o in obs}, {o.session_uid for o in bpy.data.objects}


def _put_back(was):
    """After an exception in the middle of a trim: the surfaces as before it, the new ones gone."""
    from . import is_surface, rebuild_display
    from .surfedit import trim_followers
    from .trimtool import _delete_surface
    keys, uids = was
    for n in [o.name for o in bpy.data.objects if o.session_uid not in uids and is_surface(o)]:
        _delete_surface(n)
    for name, had in keys.items():
        ob = bpy.data.objects[name]
        changed = any(ob.get(k) != v for k, v in had.items())
        for k, v in had.items():
            if v is not None:
                ob[k] = v
            elif k in ob:
                del ob[k]
        if changed and is_surface(ob):
            rebuild_display(ob)
            trim_followers(name)


OPTIONS = ("create_history", "extend", "limit_projection", "positive_distance", "negative_distance", "divide_history", "picked_vector")
SAVED = OPTIONS + ("three_d", "method", "vector", "picked_vector_object", "trim_type", "show_last_selectors")


def run(context, op):
    """The trim the operator's options ask for: (surfaces trimmed, new ones, notes). Raises Refused with nothing changed."""
    from .trimtool import ACTIVE, _is_vector, settings
    if context.mode != 'OBJECT':
        raise Refused("only in Object Mode")
    if ACTIVE["op"] is not None:
        raise Refused("it is running in the view")
    st = settings(context)
    saved = {n: tuple(v) if n == "picked_vector" else v for n in SAVED for v in [getattr(st, n)]}
    try:
        for n in OPTIONS:
            setattr(st, n, getattr(op, n))
        given = op.properties.is_property_set
        st.vector = "PICKED" if not given("vector") and (given("picked_vector") or op.picked_vector_object) else op.vector
        vo = bpy.data.objects.get(op.picked_vector_object)
        if op.picked_vector_object and (vo is None or not _is_vector(st, vo)):
            raise Refused(f"picked_vector_object: {op.picked_vector_object} is not a construction vector")
        if st.vector == "PICKED" and vo is None and not 1e-12 < float(np.linalg.norm(op.picked_vector)) < math.inf:
            raise Refused("picked_vector has no direction")
        st.picked_vector_object, st.show_last_selectors, st.three_d = vo, False, True
        return _run(context, op, st)
    finally:
        for n, v in saved.items():
            setattr(st, n, v)


def _run(context, op, st):
    from .trimtool import TrimSession, _select_only
    context.view_layer.update()
    surfaces, cutters = names_of(op.surfaces, "surfaces"), names_of(op.cutters, "cutters")
    if not surfaces:
        surfaces, more = picked(context)
        cutters = cutters or more
    if not surfaces:
        raise Refused("no surface is named or picked")
    obs = list(dict.fromkeys(usable(context, n, True) for n in surfaces))
    cut = list(dict.fromkeys(usable(context, n, False) for n in cutters))
    both = [o.name for o in cut if o in obs]
    if both:
        raise Refused(f"{', '.join(both)}: a surface to trim cannot be a cutter too")
    points = points_of(op)
    if not points:
        raise Refused(f"no point is given (point or points: where to {op.trim_type.lower()})")
    s = TrimSession()
    notes = pick_all(context, s, st, obs, cut, bool(cutters), op.chain_select)
    if cut and not s.curves:
        raise Refused("; ".join(notes) or "the cutters give no trimming curve")
    kinds = {c["kind"] for c in s.curves}
    if "PROJ" in kinds and st.vector == "VIEW" and getattr(context, "region_data", None) is None:
        notes.append("no view to project along: projected along Z (option vector)")
    select_regions(context, s, points, op.trim_type)
    notes += drop_uncut(context, s, op.trim_type)
    if not s.surfs:
        raise Refused("; ".join(notes))
    st.method = "INTERSECT" if "ISECT" in kinds and "PROJ" not in kinds else "PROJECT"
    st.three_d = bool(kinds - {"COS"}) or op.create_history       # (off, Alias' default: only curves on surface)
    s.own = True
    was, names = _before(s), list(s.surfs)
    try:
        _n, made = s.apply(context, op.trim_type)
    except Exception:
        _put_back(was)
        raise
    if not _n:
        raise Refused(s.message or "the points lie in no region")
    _select_only(context, [bpy.data.objects[n] for n in made + names[::-1]])       # (active: the first surface)
    return names, made, notes
