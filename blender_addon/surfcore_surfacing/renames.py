# SPDX-License-Identifier: GPL-3.0-or-later
"""Renamed objects keep their construction history (as in Alias): histories, links, rigs and picks name their objects, so a new name
is written into all of them. The same for the collections of shells and of layers with Symmetry.

A rename is seen by the session id, which stays: the depsgraph handler hands over every updated object (`seen`), undo and redo read
all of them again. An undo step stored by Blender right at a rename holds the new object name with the old names in the histories
(they are changed just after it): each rename gets a number, the scene holds the last one written (key `sc_renames`), and after an
undo or redo the ones a step lacks are written again.

Copies made by Blender (Shift+D, paste, append, a copied scene): Blender gives them new names, their histories would still name the originals, or
objects of this file that only share a name with the appended ones. Every object therefore holds its own name (key `sc_own_name`): a new
object that holds one already is a copy. What was copied together refers to each other afterwards; a history whose inputs did not come
along is deleted, as with Duplicate Object: the copy keeps its shape and place (`_copies`)."""

import json
import re

import bpy
import numpy as np
from bpy.app.handlers import persistent

from . import handchange, nametable

MARK = "sc_renames"
OWN = "sc_own_name"     # an object's name as last seen
_names = {}             # session id -> name, of the file's objects as last seen
_layers = {}            # the same of its collections
_log = []               # [(number, [(session id, old name, new name)], the same of collections)] of this session
_state_ = {"undoing": False, "last": 0, "undos": 0}

# How the stored values are read. Dict keys are only object names in these dicts; other dicts have fixed keys ("a", "plane"), which
# an object may share its name with.
DICTS = {"cut_ends", "loops", "edges", "retrim", "retrim_sides", "befores", "cuts", "where", "flexible", "rigid", "free", "constraints",
         "clampers", "orig", "start", "rest", "locked", "per", "hist", "active", "passive", "sc_boxmode_saved"}
# Single values that are object names even when they look like a fixed word (CENTER, U0).
SINGLE = {"name", "surface", "a", "b", "source", "obj", "ob", "src", "offset", "fillet", "cos", "base", "vector_object", "ref", "reference",
          "plane", "own", "orig", "master", "curve", "bound", "target", "about", "on", "of", "from", "picked_vector", "place_by", "sc_named",
          "source_reference", "piece", "part", "blend", "draft", "copy", "mesh", "scan", "guide", "sc_mirror_of", "sc_symm_of",
          "surfcore_blend_edit", "surfcore_blend_append"}
# Values that never are.
NEVER = {"tool", "op", "kind", "create", "section", "rule", "label", "curve_name", "mode", "level", "la", "lb", "surface_type", "text",
         "sc_shell", "sc_comment", "sc_report", "sc_iges_file", "sc_iges_level", "sc_folder_name", "summary", "axis", "side", "missing",
         "sc_devmap_slots", "sc_devmap_active", "surfcore_switch", "surfcore_switch_state"}
# Lists whose items are [object, what of it] ("U0", "T0.1,0;...", "A").
PAIRS = {"edges", "neighbours", "retrim_sides", "edges_json"}
_WORD = re.compile(r"[A-Z][A-Z0-9_]*$")
_EDGE = re.compile(r"(?:[UV][01]|T-?[\d.]|ISO |[A-Z]$|[A-Z]+_[A-Z]+$)")
_PARTS = {"FILLETFLANGE", "TFLANGE"}            # their "piece" / "part" is a word: fillet, flange, tube


def _rig(d, names):
    """A Transformer Rig's data: its members are dict keys and the predefined pairs; everything else are words ("C", "X"), and the clamp points of a
    rig with Alias' rule have names of their own ("Clamp 1")."""
    own = {"clampers"} if d.get("rule") else set()

    def new(n):
        a, bar, e = n.rpartition("|")                       # (an edge as constraint: "surface|edge")
        return f"{names[a]}|{e}" if n not in names and bar and a in names and _EDGE.match(e) else names.get(n, n)
    out = {k: {new(n): x for n, x in v.items()} if isinstance(v, dict) and (k in DICTS or k == "shrunk") and k not in own else v
           for k, v in d.items()}
    if "predefined" in d:
        out["predefined"] = [[names.get(n, n) for n in pair] for pair in d["predefined"]]
    return out


def rewrite(v, names, key="", tool=""):
    """A stored value with the object names in `names` {old: new} replaced. key: where it stands (its dict key)."""
    if key == "sc_transformer":
        d = json.loads(v)
        n = _rig(d, names)
        return v if n == d else json.dumps(n)
    if isinstance(v, str):
        if key in NEVER:
            return v
        if v[:1] in ("{", "["):                 # JSON in JSON (options that hold picks)
            try:
                d = json.loads(v)
            except ValueError:
                return names.get(v, v)
            n = rewrite(d, names, key, tool)
            return v if n == d else json.dumps(n)
        if v not in names:
            if key == "order" and "|" in v:         # an edge in the order of picks: name|edge
                n, e = v.rsplit("|", 1)
                return f"{names[n]}|{e}" if n in names and _EDGE.match(e) else v
            return v
        if key in ("piece", "part") and tool in _PARTS:
            return v
        return names[v]
    if isinstance(v, (list, tuple)):
        if key == "inputs" and len(v) > 1 and v[0] in ("C", "E") and isinstance(v[1], str):         # ["C", curve], ["E", surface, edge]
            return [v[0], names.get(v[1], v[1]), *v[2:]]
        if key in PAIRS and len(v) > 1 and isinstance(v[0], str) and isinstance(v[1], str) and _EDGE.match(v[1]):
            return [names.get(v[0], v[0]), *v[1:]]
        return [rewrite(x, names, key, tool) if not isinstance(x, (int, float)) else x for x in v]
    if isinstance(v, dict):
        tool = v.get("tool") if isinstance(v.get("tool"), str) else tool
        out = {}
        for k, x in v.items():
            if isinstance(x, str) and k not in SINGLE and x in names and _WORD.match(x):
                n = x                               # an option's word (CENTER), not an object of that name
            else:
                # (a dict in a dict of names keeps the rule of that one: neighbours {"1": [surface, edge]})
                n = rewrite(x, names, k if not (k in names and key in DICTS) and not k.isdigit() else key, tool)
            if key == "sc_axis":                    # LOCAL|X|<vector>: {object: its axis}
                h = k.rsplit("|", 1)
                k = f"{h[0]}|{names[h[1]]}" if len(h) == 2 and h[1] in names else k
                n = {names.get(a, a): b for a, b in x.items()} if isinstance(x, dict) else n
            out[names.get(k, k) if key in DICTS else k] = n
        return out
    return v


def _forms(names):
    """The texts to look for before a value is read as JSON: the names as they are, and as JSON writes them (once and twice)."""
    out = set()
    for n in names:
        a = json.dumps(n)[1:-1]
        out |= {n, a, json.dumps(a)[1:-1]}
    return out


def _in(owner, names, forms):
    """The stored values of an object or scene."""
    n = 0
    for key in list(owner.keys()):
        if not key.startswith(("sc_", "surfcore_")) or key in NEVER or (key == "sc_symm_of" and "sc_picture" not in owner):
            continue                                # (sc_symm_of of a layer's half is the layer)
        v = owner[key]
        if not isinstance(v, str) or not any(f in v for f in forms):
            continue
        new = rewrite(v, names, key)
        if new != v:
            owner[key] = new
            n += 1
    return n


def stored(keys, names):
    """An object's stored values {key: value} (kept by a tool to put them back) with new names {old: new} in them."""
    keys = dict(keys)
    _in(keys, names, _forms(names))
    if keys.get(OWN) in names:
        keys[OWN] = names[keys[OWN]]
    return keys


def _in_session(names):
    """What the running session remembers by name: the picks, manipulators, evaluations that wait."""
    import sys
    from . import filletcheck, latticerig, surftools, transformerrig
    surftools._pick_order[:] = [names.get(n, n) for n in surftools._pick_order]
    for d in (surftools._pick_where, surftools._keep_extra, transformerrig._stats, transformerrig._sample_view,
              transformerrig._sample_lines, transformerrig._clamp_view, transformerrig._stress, filletcheck._built):
        for a in [a for a in names if a in d]:
            d.setdefault(names[a], d.pop(a))
    for s in (transformerrig._waiting, latticerig._waiting, filletcheck._open):
        for a in [a for a in names if a in s]:
            s.discard(a)
            s.add(names[a])
    transformerrig._index["key"] = transformerrig._index["mkey"] = None
    from . import autoalign
    autoalign.renamed(names)
    from .meshselect import STEP
    if STEP["op"] is not None:                              # the tool running in the view: its picks, what it puts back at Esc
        try:
            STEP["op"].renamed(names)
        except ReferenceError:
            pass
    for m in [m for n, m in list(sys.modules.items()) if n.startswith(__package__ + ".") and isinstance(getattr(m, "_state", None), dict)]:
        for k, v in list(m._state.items()):             # the manipulators in the view
            if isinstance(v, str) and v in names and k not in ("axis", "kind", "typed"):
                m._state[k] = names[v]
            elif isinstance(v, list) and v and all(isinstance(x, str) for x in v) and any(x in names for x in v):
                m._state[k] = [names.get(x, x) for x in v]


def follow(names):
    """Write the new names {old: new} into everything stored in the file. The number of values changed."""
    forms, n = _forms(names), 0
    for o in bpy.data.objects:
        if "sc_display" not in o:
            n += _in(o, names, forms)
    from .variants import renamed
    for s in bpy.data.scenes:
        n += _in(s, names, forms) + renamed(s, names)
        for p in ("surfcore_devmap_sets", "surfcore_contact_set"):
            v = getattr(s, p, "")
            if v and any(f in v for f in forms):
                new = rewrite(v, names, p)
                if new != v:
                    setattr(s, p, new)
    return n


def follow_layers(names):
    """Collections with new names {old: new}: a shell's faces name theirs, a seam its shells', the half of a layer with Symmetry its layer."""
    from .stitchseam import PIECE_KEY, _base
    for o in bpy.data.objects:
        for key in ("sc_shell", "sc_symm_of"):
            if o.get(key) in names and not (key == "sc_symm_of" and "sc_picture" in o):
                o[key] = names[o[key]]
        if "sc_stitch" in o:
            d = json.loads(o["sc_stitch"])
            if any(n in names for n in d.get("shells", ())):
                for n in d["shells"]:                   # (which one it is was in its name before v0.459.0)
                    c = bpy.data.collections.get(names.get(n, n))
                    if c is not None and PIECE_KEY not in c:
                        c[PIECE_KEY] = _base(n)
                d["shells"] = [names.get(n, n) for n in d["shells"]]
                o["sc_stitch"] = json.dumps(d)


# --------------------------------------------------------------------------- copies made by Blender

LINKS = ("sc_build", "sc_tool", "sc_sblend", "sc_corner", "sc_align", "sc_blend", "sc_trim_history", "sc_stitch", "sc_symmodel", "sc_symalign", "sc_subd_align")
PINS = ("sc_cos", "sc_refs", "sc_on_curve", "sc_on_surface")      # they stay with an original that is there (a curve on the same surface)
_INPUTS = {"curves", "surfaces", "meshes", "bound", "master", "set_a", "set_b"}      # always names of objects


_QUOTED = re.compile(r'\\*"|\|')


def named(v, key="", tool=""):
    """[(name, is it one for certain?)] of the objects a stored value may name (read as `rewrite` does)."""
    if isinstance(v, str):
        if not v or key in NEVER:
            return []
        if v[:1] in ("{", "["):
            try:
                return named(json.loads(v), key, tool)
            except ValueError:
                pass
        if key == "order" and "|" in v:
            v = v.rsplit("|", 1)[0]
        return [] if key in ("piece", "part") and tool in _PARTS else [(v, key in _INPUTS)]
    if isinstance(v, (list, tuple)):
        if key == "inputs" and len(v) > 1 and v[0] in ("C", "E") and isinstance(v[1], str):
            return [(v[1], True)]
        if key in PAIRS and len(v) > 1 and isinstance(v[0], str) and isinstance(v[1], str) and _EDGE.match(v[1]):
            return [(v[0], False)]
        return [x for y in v if not isinstance(y, (int, float)) for x in named(y, key, tool)]
    if isinstance(v, dict):
        tool = v.get("tool") if isinstance(v.get("tool"), str) else tool
        out = [(k, False) for k in v] if key in DICTS else []
        for k, x in v.items():
            if not (isinstance(x, str) and k not in SINGLE and k not in _INPUTS and _WORD.match(x)):
                out += named(x, k if key not in DICTS and not k.isdigit() else key, tool)
        return out
    return []


def _words(o):
    """Everything between quotes in an object's stored values, and the values themselves."""
    out = set()
    for key in o.keys():
        v = o[key] if key.startswith(("sc_", "surfcore_")) else None
        if isinstance(v, str):
            out.add(v)
            if v[:1] in ("{", "["):
                out.update(_QUOTED.split(v))
    return out


def _sign(o):
    if o.get(OWN) != o.name and "sc_display" not in o and o.library is None and any(k.startswith("sc_") for k in o.keys()):
        o[OWN] = o.name


def _copies(batch, keeps=None):
    """Objects copied together by Blender: their histories name each other from now on; what names an object that was not copied goes
    (keeps(object, key, names of those): this one stays; New Version of a switch)."""
    at, new = {}, set(batch)
    for o in batch:
        at.setdefault(o[OWN], []).append(o)
    names = {a: obs[0].name for a, obs in at.items() if len(obs) == 1}
    source = {o.name: o[OWN] for o in batch}
    odd = {a for a in at if len(_forms([a])) > 1}           # names JSON writes in another way
    for o in batch:
        mine = {**names, o[OWN]: o.name}
        first = bpy.data.objects.get(o[OWN])                # what it is a copy of, if that is in this file

        def lost(key):
            out = {n for n, sure in named(o[key], key) if n not in mine and (sure or n in bpy.data.objects)} if isinstance(o[key], str) else ()
            return bool(out) and not (keeps is not None and all(n in bpy.data.objects for n in out) and keeps(o, key, out))
        for key in [k for k in LINKS if k in o and (lost(k) or (k == "sc_stitch" and first is not None and first not in new))]:
            if key not in o:                                # (it went with the history it belongs to)
                continue
            if key == "sc_stitch":
                d = json.loads(o[key])
                o[key] = json.dumps({**d, "history": False})
            else:
                del o[key]
                if key == "sc_build":
                    for k in ("sc_tool", "sc_fillet_check", "sc_suspended", *handchange.KEYS):
                        o.pop(k, None)
        for key in [k for k in PINS if k in o and lost(k)]:
            if first is None or first in new or first.get(key) != o[key]:
                del o[key]
        if "sc_transformer" in o:                           # a rig without all its parts would move the original's targets
            from .transformerrig import data, parts
            if any(n not in mine and n in bpy.data.objects for n in parts(data(o))):
                del o["sc_transformer"]
        there = _words(o)                                   # (of thousands copied at once only the ones it names)
        change = {a: mine[a] for a in (there & mine.keys()) | odd if mine.get(a, a) != a}
        if change:
            _in(o, change, _forms(change))
        o[OWN] = o.name
    if any("sc_settled" in o or (o.type == 'MESH' and "sc_settled" in o.data.attributes) for o in batch):
        from .subdsettle import copied
        copied(batch, source)


def _settle():
    """After opening a file or an undo: objects whose own name is another one were copied, or renamed without Surfcore."""
    copies, moved = [], {}
    for n, o in zip(bpy.data.objects.keys(), bpy.data.objects.values()):
        was = o.get(OWN)
        if was == n:
            continue
        if was is None or o.library is not None:
            _sign(o)
            continue
        first = bpy.data.objects.get(was)
        if first is not None and first.get(OWN, was) == was:
            copies.append(o)
        elif was not in moved:
            moved[was] = o.name
    if copies:
        _copies(copies)
    if moved:
        follow(moved)
        _sign_all()


def _sign_all():
    for o in bpy.data.objects:
        _sign(o)


def _new(objects):
    """New objects among the updated ones: copies (they hold a name already) and what the tools made."""
    if any(o.session_uid not in _names and OWN in o and "sc_display" not in o for o in objects):
        _copies([o for o in bpy.data.objects if o.session_uid not in _names and OWN in o and "sc_display" not in o and o.library is None])
    for o in objects:
        if o.session_uid not in _names:
            _sign(o)


def _all_names():
    """{session id: name} of the file's objects."""
    return dict(zip(nametable.session_ids().tolist(), bpy.data.objects.keys()))


def _read():
    _names.clear()
    _names.update(_all_names())
    _layers.clear()
    _layers.update((c.session_uid, c.name) for c in bpy.data.collections)


def _marks():
    return max((int(s.get(MARK, 0)) for s in bpy.data.scenes), default=0)


def _mark(n):
    for s in bpy.data.scenes:
        s[MARK] = n


def _pairs(was, now):
    """[(session id, old name, new name)] of those with another name. An old name that a new object holds by now stands for that one
    (a tool replaced the object under its name)."""
    held = {n: u for u, n in now.items()}
    return [(u, was[u], n) for u, n in now.items() if was.get(u, n) != n and (was[u] not in held or held[was[u]] in was)]


def reported(depsgraph):
    """(objects, collections, [(object, its geometry changed?, its place?)]): what `seen` needs to know of a depsgraph's updates, and the
    objects that changed themselves. When an object is made or deleted Blender reports every object of the file (without these two): of those
    only the new and the renamed ones are given (looked at one by one they took 60 ms at 20000 objects, for every object made)."""
    ups = depsgraph.updates
    n = len(ups)
    geo, place = np.zeros(n, bool), np.zeros(n, bool)
    if n:
        ups.foreach_get("is_updated_geometry", geo)
        ups.foreach_get("is_updated_transform", place)
    if n < 64:
        ids = [(u.id.original, g, p) for u, g, p in zip(ups, geo.tolist(), place.tolist()) if isinstance(u.id, (bpy.types.Object, bpy.types.Collection))]
    else:
        ids = [(u.id.original, g, p) for u, g, p in zip(ups, geo.tolist(), place.tolist())
               if (g or p) and isinstance(u.id, (bpy.types.Object, bpy.types.Collection))]
    changed = [x for x in ids if isinstance(x[0], bpy.types.Object)]
    objects = [x[0] for x in changed]
    layers = [x[0] for x in ids if not isinstance(x[0], bpy.types.Object)]
    if n >= 64 and _names:
        now, have = _all_names(), {o.session_uid for o in objects}
        odd = {u for u, name in now.items() if u not in have and _names.get(u) != name}
        if odd:                                         # (an object that is in no scene is not reported)
            objects += [o for o in (u.id.original for u in ups if isinstance(u.id, bpy.types.Object)) if o.session_uid in odd]
        layers = [c for c in bpy.data.collections if _layers.get(c.session_uid) != c.name or c in layers]
    return objects, layers, [x for x in changed if x[1] or x[2]]


def seen(objects, layers=()):
    """The depsgraph handler's updated objects and collections (originals): were some renamed? Returns {old: new} of the objects."""
    if _state_["undoing"]:
        return {}
    if not _names:                                      # the first look at this file
        _settle()
        _read()
        return {}
    _new(objects)
    if not any(d.get(o.session_uid, o.name) != o.name for d, obs in ((_names, objects), (_layers, layers)) for o in obs):
        _names.update((o.session_uid, o.name) for o in objects)
        _layers.update((c.session_uid, c.name) for c in layers)
        return {}
    was = dict(_names), dict(_layers)                   # one new name can push another aside (name.001): all of them
    _read()
    pairs, colls = _pairs(was[0], _names), _pairs(was[1], _layers)
    at = {o.session_uid: o for o in bpy.data.objects}
    changed = [at[u] for u, n in _names.items() if was[0].get(u, n) != n]
    if all("sc_display" in at[u] for u, _a, _b in pairs):   # displays named after their surface: nothing refers to them
        pairs = []
    if not pairs and not colls:
        for o in changed:
            _sign(o)
        return {}
    from .stitchseam import renamed
    for u, a, _b in pairs:
        renamed(at[u], a)
    _state_["last"] = max(_state_["last"], _marks()) + 1
    _log.append((_state_["last"], pairs, colls))
    names = _write(pairs, colls)
    for o in changed:
        _sign(o)
    if names:
        _in_session(names)
    _mark(_state_["last"])
    return names


def here(names):
    """Are all these objects in the file? One renamed a moment ago, before the depsgraph handler saw it, is (its new name is written everywhere)."""
    def there():
        some = names()                                  # (asked at every mouse move: for many names one look at all of the file's)
        have = bpy.data.objects if len(some) < 5 else set(bpy.data.objects.keys())
        return all(n in have for n in some)
    if there():
        return True
    seen(bpy.data.objects.values())
    return there()


def _write(pairs, colls):
    names = {a: b for _u, a, b in pairs}
    if names:
        follow(names)
    if colls:
        follow_layers({a: b for _u, a, b in colls})
    return names


@persistent
def _before_undo(*_):
    nametable.forget()
    _state_["undoing"] = True


@persistent
def _after_undo(*_):
    nametable.forget()                                  # (a handler that ran before the undo may have filled them again)
    _state_["undoing"] = False
    _state_["undos"] += 1
    _read()
    done = _marks()
    for number, pairs, colls in _log:                       # the step of the rename itself
        if number > done and all(_names.get(u) == b for u, _a, b in pairs) and all(_layers.get(u) == b for u, _a, b in colls):
            _write(pairs, colls)
            _mark(number)
            done = number
    _settle()


@persistent
def _on_load(*_):
    nametable.forget()
    del _log[:]
    _state_.update(undoing=False, last=_marks())
    _settle()
    _read()


def _later():
    if not _names:
        _settle()
        _read()


def _handlers():
    H = bpy.app.handlers
    return ((H.undo_pre, _before_undo), (H.redo_pre, _before_undo), (H.undo_post, _after_undo), (H.redo_post, _after_undo),
            (H.load_post, _on_load))


def register():
    _names.clear()
    _layers.clear()
    del _log[:]
    _state_.update(undoing=False, last=0)
    for hl, fn in _handlers():
        hl.insert(0, fn)                                # before the handlers that read histories
    bpy.app.timers.register(_later, first_interval=0.0)     # (no bpy.data in register)


def unregister():
    for hl, fn in _handlers():
        if fn in hl:
            hl.remove(fn)
    if bpy.app.timers.is_registered(_later):
        bpy.app.timers.unregister(_later)
