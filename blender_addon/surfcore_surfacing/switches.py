# SPDX-License-Identifier: GPL-3.0-or-later
"""Switch nodes (user request 2026-12-29): of the children of a switch one is visible at a time.
Alias has no such node. The list of states, Variant Sets and hotkeys: variants.py.

Objects are dragged onto the node in the Outliner; one state for each child and !All, !None, !Next,
!Next(Loop), !Previous, !Previous(Loop) for every switch; one state is the default. A child that joins becomes
visible only when the switch was empty, the first child is the first choice, nested switches work (visible is what every switch above shows), a
shown child that leaves hands on to its neighbour. New Version is Surfcore's own.

A switch is a group (GROUP_KEY, an empty) with KEY: JSON {"id", "order": its children's ids, "show": an id, !All or !None, "default", "keys": {state:
hotkey}}. Every child has its id in CHILD, so that its place does not hang on its name. What a switch turns off is hidden in the view (the eye, not
the monitor: that would take it out of Blender's evaluation, and its history with it) and in renders, and marked with OFF: what was hidden by hand
before stays hidden when it comes back. `settle` makes everything so again from the file as it is; `updated` (the depsgraph handler) sees when that is needed: a parent set or cleared in
the Outliner, a deleted or appended object, Show Hidden Objects. The keys do not begin with sc_: those count as an object's shape for the history.

Shared with Surfcore Exchange: what only Surfcore Surfacing has (construction history, picked edges, Mirror Display) is in switchhist.py; Exchange has one
of its own."""
import json
import re
import uuid

import bpy
import numpy as np

from . import switchhist
from .cadshare import GROUP_KEY, _parent, new_group
from .grouping import _below as _under, alias_name, children_table, common, roots, ungroup
from .layertree import SYMM_KEY

KEY = "surfcore_switch"
CHILD = "surfcore_switch_state"
OFF = "surfcore_switched_off"
ALL, NONE = "!All", "!None"
STEPS = ("!Next", "!Next(Loop)", "!Previous", "!Previous(Loop)")
GLOBAL = (ALL, NONE, *STEPS)
BY_HAND, NO_RENDER, NO_VIEW = 1, 2, 4       # OFF: hidden by hand before; out of renders before; switched off with the monitor icon here (_symmetric)
MANY = 100                                  # from so many objects on they are hidden by a timer after the depsgraph handler, not in it


# --------------------------------------------------------------------------- the states (plain functions)

def empty(idn=None):
    return {"id": idn or new_id(), "order": [], "show": "", "default": "", "keys": {}}


def new_id():
    return "s" + uuid.uuid4().hex[:10]


def _near(was, gone, order):
    """The one next to `gone` in the old order among those still there: after it, else before it."""
    if gone in was:
        k = was.index(gone)
        for x in was[k + 1:] + was[:k][::-1]:
            if x in order:
                return x
    return order[0] if order else ""


def tidy(d, ids):
    """The record of a switch whose children now have the ids `ids`: those that left are out of it, new ones at the end."""
    was = d["order"]
    order = [i for i in was if i in ids]
    order += [i for i in dict.fromkeys(ids) if i not in was]
    out = dict(d, order=order)
    if d["show"] not in (ALL, NONE) and d["show"] not in order or not was and d["show"] != ALL:
        out["show"] = _near(was, d["show"], order)
    out["keys"] = {i: k for i, k in d["keys"].items() if i in order or i in GLOBAL}
    if d["default"] not in (ALL, NONE) and d["default"] not in order:
        out["default"] = order[0] if order else ""
    return out


def stepped(d, state):
    """What the switch shows after `state` was chosen (a child's id or one of GLOBAL); None: it has no such state."""
    order, show = d["order"], d["show"]
    if state in (ALL, NONE):
        return state
    if state in STEPS:
        if not order:
            return show
        fwd, loop = state.startswith("!Next"), state.endswith("(Loop)")
        if show not in order:                               # (!All, !None: from the start, or the end)
            return order[0 if fwd else -1]
        k = order.index(show) + (1 if fwd else -1)
        return order[k % len(order) if loop else min(max(k, 0), len(order) - 1)]
    return state if state in order else None


def is_shown(d, idn):
    return d["show"] == ALL or d["show"] == idn


def moved(order, idn, by):
    """The order with one state moved up (-1) or down (1)."""
    order, k = list(order), order.index(idn)
    j = min(max(k + by, 0), len(order) - 1)
    order.insert(j, order.pop(k))
    return order


def next_name(name, taken):
    """The name of a new version: "Bumper V1" -> "Bumper V2", else name#2 as Alias names copies; the first free one."""
    m = re.match(r"^(.*?)(\d+)$", name)
    base, k, width = (m.group(1), int(m.group(2)) + 1, len(m.group(2))) if m else (name + "#", 2, 1)
    while f"{base}{k:0{width}d}" in taken:
        k += 1
    return f"{base}{k:0{width}d}"


# --------------------------------------------------------------------------- the nodes

def is_switch(ob):
    return ob is not None and KEY in ob


def record(sw):
    """The switch's record; what is missing or broken in it comes back as an empty one."""
    d = empty("?")
    try:
        got = json.loads(sw[KEY])
        d.update({k: got[k] for k in d if isinstance(got.get(k), type(d[k]))})
        d["order"] = [i for i in d["order"] if isinstance(i, str)]
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return d


def write(sw, d):
    text = json.dumps(d)
    if sw.get(KEY) != text:
        sw[KEY] = text


def children_of(sw, kids=None):
    """[child] of a switch in the order of its states."""
    at = {i: k for k, i in enumerate(record(sw)["order"])}
    obs = [o for o in (sw.children if kids is None else kids.get(sw, ())) if _counts(o)]
    return sorted((o for o in obs if o.get(CHILD) in at), key=lambda o: at[o[CHILD]])


def child_with(sw, idn):
    return next((o for o in children_of(sw) if o.get(CHILD) == idn), None)


def switches(scene):
    """The scene's switches by name, a nested one after the one around it."""
    from .nametable import drawn_in_scene
    obs = sorted(drawn_in_scene(scene, KEY), key=lambda o: _natural(o.name))
    out = []

    def put(up):
        for o in obs:
            if above(o) == up and o not in out:
                out.append(o)
                put(o)
    put(None)
    return out + [o for o in obs if o not in out]


def _natural(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def above(ob):
    """The nearest switch above an object, or None."""
    p = ob.parent
    while p is not None and KEY not in p:
        p = p.parent
    return p


def version_of(ob):
    """The version an object is in: the child of the nearest switch above that it is or is under; None outside switches."""
    o = ob
    while o is not None and o.parent is not None:
        if KEY in o.parent:
            return o
        o = o.parent
    return None


def _counts(o):
    """Can it be a switch's child? (Not a display, not a picture of the symmetry.)"""
    return "sc_display" not in o and "sc_symm_of" not in o


# --------------------------------------------------------------------------- what is shown

_here = {"at": None, "wait": False, "busy": False}      # at: what settle saw last (None: not looked yet), see `_note`


def forget(*_args):
    """An undo, another file: the objects are other ones."""
    _here["at"] = None


def any_here():
    """Has the file a switch?"""
    if _here["at"] is None:
        return any([KEY in o for o in bpy.data.objects.values()])
    return bool(_here["at"]["switches"])


def _note(sws, inside, off):
    _here["at"] = {"switches": {o.session_uid for o in sws}, "parents": {o.session_uid: o.parent.session_uid for o in inside},
                   "off": [o for o in off if "sc_display" not in o], "count": len(bpy.data.objects),
                   "last": max((o.session_uid for o in bpy.data.objects.values()), default=0) if sws else 0}


def _records(sws, kids):
    """Put the records right: every child has an id of its own, every switch too (copied ones: the older object keeps it). Returns {switch: record}."""
    out, used = {}, set()
    for sw in sorted(sws, key=lambda o: o.session_uid):
        d = record(sw)
        if d["id"] in used or d["id"] == "?":
            d["id"], d["keys"] = new_id(), {}
        used.add(d["id"])
        mine, ids = set(), []
        for o in sorted((o for o in kids.get(sw, ()) if _counts(o)), key=lambda o: o.session_uid):
            i = o.get(CHILD)
            if not isinstance(i, str) or i in mine:
                if o.library is not None:
                    continue
                i = o[CHILD] = new_id()
            mine.add(i)
            ids.append(i)
        d = tidy(d, ids)
        if sw.library is None:
            write(sw, d)
        out[sw] = d
    return out


def _walk(records, kids):
    """(everything under switches, those of it that a switch turns off), as {object: True} (in order)."""
    inside, off = {}, {}
    todo = [(o, False) for o in records if above(o) is None]
    while todo:
        o, dark = todo.pop()
        d = records.get(o)
        for c in kids.get(o, ()):
            gone = dark or (d is not None and _counts(c) and not is_shown(d, c.get(CHILD)))
            inside[c] = True
            if gone:
                off[c] = True
            todo.append((c, gone))
    return inside, off


def _symmetric():
    """What stands on a layer with Symmetry: its half shows the whole collection, also what is hidden with the eye, so what a switch turns off there
    is switched off with the monitor icon too (surfaces: only what is drawn of them; their CVs' objects stay in the evaluation)."""
    out = {o for c in bpy.data.collections if SYMM_KEY in c for o in c.all_objects}
    return {o for o in out if "sc_display" in o or o.type in {'MESH', 'CURVE', 'SURFACE'} and "sc_surface" not in o and "sc_curve" not in o}


def _set_flag(name, on, off):
    """Object.hide_render / hide_viewport of many objects at once: set one by one each walks through the whole file."""
    if len(on) + len(off) < 20:
        for obs, v in ((on, True), (off, False)):
            for o in obs:
                setattr(o, name, v)
        return
    objects = bpy.data.objects
    now = np.zeros(len(objects), bool)
    objects.foreach_get(name, now)
    on, off, one = set(on), set(off), None
    for i, o in enumerate(objects.values()):
        if o in on or o in off:
            now[i], one = o in on, o
    objects.foreach_set(name, now)
    if name == "hide_render":                               # (foreach_set tells nobody: Blender goes on leaving out what is shown again)
        for o in off:
            o.update_tag(refresh={'TIME'})
    elif one is not None:
        setattr(one, name, getattr(one, name))


def settle(context=None, tag=False):
    """Everything under switches shown or hidden as they say, everything else given back. tag: called outside a tool (Blender's undo must be told what
    changed after its step). Returns how many objects were hidden and shown."""
    ctx = context or bpy.context
    objects = bpy.data.objects.values()
    sws = [o for o in objects if KEY in o]
    marked = [o for o in objects if OFF in o]
    if not sws and not marked:
        _note((), (), ())
        for o in objects:
            if CHILD in o and o.library is None:
                del o[CHILD]
        return 0, 0
    kids = children_table() if sws else {}
    records = _records(sws, kids)
    inside, off = _walk(records, kids)
    direct = {c for sw in sws for c in kids.get(sw, ())}
    layer = ctx.view_layer
    there = {o for o in layer.objects if o is not None}
    dark = _symmetric() if off else set()
    hide, show, render, view = [], [], ([], []), ([], [])
    for o in objects:
        if CHILD in o and o not in direct and o.library is None:
            del o[CHILD]
    for o in marked:
        if o in off:
            bits = int(o[OFF])
            if (o in dark) != bool(bits & NO_VIEW):
                if o in dark and not o.hide_viewport or bits & NO_VIEW:
                    view[0 if o in dark else 1].append(o)
                    o[OFF] = bits ^ NO_VIEW
            continue
        bits = int(o[OFF])
        del o[OFF]
        if tag:
            o.update_tag()
        if not bits & BY_HAND and o in there:
            show.append(o)
        if not bits & NO_RENDER:
            render[1].append(o)
        if bits & NO_VIEW:
            view[1].append(o)
    for o in off:
        if OFF not in o and o.library is None:
            bits = BY_HAND * (o in there and o.hide_get()) | NO_RENDER * o.hide_render
            if o in dark and not o.hide_viewport:
                bits |= NO_VIEW
                view[0].append(o)
            o[OFF] = bits
            if tag:
                o.update_tag()
            if not o.hide_render:
                render[0].append(o)
        if o in there and not o.hide_get():
            hide.append(o)
    _unpick(ctx, layer, hide)
    for name, (on, of) in (("hide_render", render), ("hide_viewport", view)):
        if on or of:
            _set_flag(name, on, of)
    if hide or show:
        _hide(ctx, hide, show)
    _note(sws, inside, off)
    return len(hide), len(show)


def _hide(ctx, hide, show):
    was, _here["busy"] = _here["busy"], True
    try:
        hide_many(ctx, [(o, False) for o in show] + [(o, True) for o in hide], known=True)
    finally:
        _here["busy"] = was


def _unpick(ctx, layer, obs):
    """What is hidden is no longer picked, with its edges, nor the active object."""
    from . import remember_selection
    if not obs:
        return
    gone = set(obs)
    some = [o for o in layer.objects.selected if o is not None and o in gone]
    for o in some:
        o.select_set(False, view_layer=layer)
    if layer.objects.active in gone:
        layer.objects.active = None
    if some:
        remember_selection(layer)
    switchhist.unpick_edges(ctx.scene, gone)


def set_hidden(ob, hide):
    """Hide or show an object for the history or by hand: one that a switch has turned off only notes it, for when it comes back."""
    if OFF in ob:
        ob[OFF] = int(ob[OFF]) & ~BY_HAND | (BY_HAND if hide else 0)
    else:
        ob.hide_set(hide)


MANY_HIDDEN = 100           # from so many objects on they are hidden or shown in one go


def hide_many(context, want, known=False):
    """Hide or show objects: [(object, hidden)]. Object.hide_set goes through the whole view layer each time (0.7 ms at 20000 objects: Hide
    Unselected took 13 s there), so many are done in one step by Blender's own Hide and Show Hidden Objects; what is left one by one.
    known: they are all in the other state now."""
    layer = context.view_layer
    want = [(x, new) for x, new in want if known or x.hide_get(view_layer=layer) != new]
    many = {new: sum(n == new for _x, n in want) >= MANY_HIDDEN for new in (True, False)}
    area = next(((w, a) for w in context.window_manager.windows for a in w.screen.areas
                 if a.type == 'VIEW_3D' and w.view_layer == layer and a.spaces.active.local_view is None), None)
    if any(many.values()) and area is not None and context.mode == 'OBJECT':
        picked, active = [o for o in layer.objects.selected if o is not None], layer.objects.active
        with context.temp_override(window=area[0], area=area[1], region=next(r for r in area[1].regions if r.type == 'WINDOW')):
            hide = {x for x, new in want if new}
            if many[False]:                     # all are shown, those that stay hidden are hidden again
                shown = {x for x, new in want if not new}
                hide |= {o for o in layer.objects if o is not None and o not in shown and o.hide_get(view_layer=layer)}
                bpy.ops.object.hide_view_clear(select=False)
            if len(hide) >= MANY_HIDDEN:
                for o in layer.objects.selected[:]:
                    o.select_set(False, view_layer=layer)
                for o in hide:
                    o.select_set(True, view_layer=layer)
                if layer.objects.selected:
                    bpy.ops.object.hide_view_set(unselected=False)
            for o in hide:                      # (one that cannot be picked: a template)
                if not o.hide_get(view_layer=layer):
                    o.hide_set(True, view_layer=layer)
            for o in picked:
                if o not in hide:
                    o.select_set(True, view_layer=layer)
            layer.objects.active = active
        want = [(x, new) for x, new in want if not many[False] and not new or x not in hide and new]        # (the others were seen to)
    for x, new in want:
        if x.hide_get(view_layer=layer) != new:
            x.hide_set(new, view_layer=layer)


# --------------------------------------------------------------------------- the depsgraph handler

def _changed(objects, touched):
    """Did something join or leave a switch, or was an object made or deleted?"""
    at = _here["at"]
    if len(bpy.data.objects) != at["count"]:
        return True
    parents, sws = at["parents"], at["switches"]
    for o, _geometry, place in touched:
        if place:
            p, was = o.parent, parents.get(o.session_uid)
            p = p.session_uid if p is not None else None
            if p != was and (was is not None or p in parents or p in sws):
                return True
    return any([KEY in o and o.session_uid not in sws for o in objects])


def _shown_again(at):
    """Has something shown what a switch has turned off (Alt+H, the Outliner's eye, a layer that comes back)?"""
    try:
        return any([o.visible_get() for o in at["off"]])
    except ReferenceError:                                  # deleted since
        return True


def updated(scene, depsgraph, objects, touched):
    """After a depsgraph update (renames.reported's objects). Without a switch in the file it asks one question for each updated object."""
    if _here["busy"] or _here["wait"]:
        return
    at = _here["at"]
    if at is None or not at["switches"]:
        if not any([KEY in o for o in objects]) if at is not None else not any([KEY in o or OFF in o for o in bpy.data.objects.values()]):
            return _note((), (), ())
        need = True
    else:
        need = _changed(objects, touched) or (not touched and depsgraph.id_type_updated('SCENE') and _shown_again(at))
    if not need:
        return
    if at is not None and at["switches"]:
        switchhist.built_new([o for o in objects if o.session_uid > at["last"]])
    if at is not None and _moving():
        return later()                                      # (Shift+D of a version: the copy is a new one, but it is being placed)
    if not bpy.app.background and _many():
        return later()
    settle(tag=True)


def _moving():
    return any(m.bl_idname.startswith("TRANSFORM_OT") for w in bpy.context.window_manager.windows for m in w.modal_operators)


def _many():
    """Will settle have much to hide (its Blender commands are not for the inside of an update)? Counted from below: enough hidden or new objects."""
    at = _here["at"]
    return at is None and len(bpy.data.objects) >= MANY or at is not None and (len(at["off"]) >= MANY or len(at["parents"]) >= MANY
                                                                                 or abs(len(bpy.data.objects) - at["count"]) >= MANY)


def later():
    _here["wait"] = True
    if not bpy.app.timers.is_registered(_run):
        bpy.app.timers.register(_run, first_interval=0.0)


def stop():
    """The add-on is switched off."""
    if bpy.app.timers.is_registered(_run):
        bpy.app.timers.unregister(_run)
    _here.update(at=None, wait=False, busy=False)


def _run():
    if _moving() or bpy.context.mode != 'OBJECT':
        return 0.2
    _here["wait"] = False
    ctx = bpy.context
    win = ctx.window or next(iter(ctx.window_manager.windows), None)
    try:
        with ctx.temp_override(window=win):
            settle(tag=True)
    except (AttributeError, ReferenceError, RuntimeError) as e:
        print(f"surfcore: switches: {e!r}")
    return None


# --------------------------------------------------------------------------- new objects stay in their version

def common_version(obs):
    """The version all of `obs` are in, or None."""
    found = {version_of(o) for o in obs}
    return found.pop() if len(found) == 1 else None


def stand_in(new, old):
    """The object `new` (a group made around it) takes the place of `old` among the states of their switch."""
    if CHILD in old:
        new[CHILD] = old[CHILD]
        del old[CHILD]


def take_in(context, made, inputs):
    """New objects made from `inputs`: when all of those are in one version, the new ones belong to it too."""
    v = common_version(inputs) if inputs else None
    made = [o for o in made if o.parent is None and _counts(o) and o.library is None and KEY not in o and o != v] if v is not None and v.library is None else []
    if not made:
        return 0
    if GROUP_KEY not in v or KEY in v:                      # one surface is the version (or a switch): a group around it
        sw, g = v.parent, new_group(context, alias_name(v.name + " group"))
        _same_layer(g, v)
        _parent(g, sw)
        stand_in(g, v)
        _parent(v, g)
        v = g
    for o in made:
        _parent(o, v)
    return len(made)


def _same_layer(new, old):
    for c in list(new.users_collection):
        c.objects.unlink(new)
    for c in old.users_collection:
        c.objects.link(new)


# --------------------------------------------------------------------------- what the commands do

def create(context, obs, name="Switch"):
    """A new switch; each of the picked objects `obs` (as Group sees them: a group as a whole) becomes a child, the first one is shown."""
    tops = roots(obs)
    at = {n: k for k, n in enumerate(switchhist.pick_order())}

    def place(o):
        return min([at[x.name] for x in (o, *(o.children_recursive if GROUP_KEY in o else ())) if x.name in at], default=-1), _natural(o.name)
    tops.sort(key=place)
    around = common(tops) if tops else None
    sw = new_group(context, alias_name(name))
    d = empty()
    sw[KEY] = json.dumps(d)
    if tops:
        _same_layer(sw, tops[0])
    if around is not None:
        _parent(sw, around)
        if KEY in around:                                   # a switch in a switch: in the place of its first child
            stand_in(sw, tops[0])
    for r in tops:
        r[CHILD] = new_id()
        d["order"].append(r[CHILD])
        _parent(r, sw)
    d["show"] = d["default"] = d["order"][0] if tops else ""
    write(sw, d)
    settle(context)
    return sw


def add(context, sw, obs):
    """Objects become further states of a switch. Returns how many."""
    tops = [r for r in roots(obs) if r != sw and r.parent != sw and sw not in r.children_recursive]
    for r in sorted(tops, key=lambda o: _natural(o.name)):
        d = record(sw)
        r[CHILD] = new_id()
        write(sw, tidy(d, [*d["order"], r[CHILD]]))
        _parent(r, sw)
    settle(context)
    return len(tops)


def choose(context, pairs):
    """Switch several switches at once: [(switch, state)]. Returns how many of the states there are."""
    n = 0
    for sw, state in pairs:
        d = record(sw)
        new = stepped(d, state)
        if new is not None:
            n += 1
            write(sw, dict(d, show=new))
    settle(context)
    return n


def dissolve(context, sws):
    """Take switches away; their children go to the group around them and are all visible again."""
    out = ungroup(sws)
    settle(context)
    return out


def take_out(context, child):
    """A child leaves its switch, to the group around that."""
    sw = child.parent
    if sw.parent is not None:
        _parent(child, sw.parent)
    else:
        M = child.matrix_world.copy()
        child.parent = None
        child.matrix_parent_inverse.identity()
        child.matrix_world = M
    child.pop(CHILD, None)
    settle(context)


def _below(ob, kids):
    """An object and everything under it, parents before their children."""
    return [ob, *_under(ob, kids)]


def delete_version(context, child):
    """Delete a child with everything in it. Returns how many objects (without the displays)."""
    obs = _below(child, children_table())
    n = sum("sc_display" not in o for o in obs)
    bpy.data.batch_remove(obs)
    settle(context)
    return n


def new_version(context, child):
    """A copy of a switch's child with everything in it and its construction history, as the next state, and shown. What the
    histories name inside the version are the copies; what they only read outside of it stays shared. Returns (the copy, how many objects, names of
    those that lost their history)."""
    kids, sw = children_table(), child.parent
    olds = _below(child, kids)
    taken = set(bpy.data.objects.keys())
    made = {}

    def name_of(o):
        if o == child:
            return next_name(o.name, taken)
        base, k = re.sub(r"#\d+$", "", o.name), 2
        while f"{base}#{k}" in taken:
            k += 1
        return f"{base}#{k}"
    colls = {}
    inside = set(olds)
    for c in [s.collection for s in bpy.data.scenes] + list(bpy.data.collections):
        for o in c.objects:
            if o in inside:
                colls.setdefault(o, []).append(c)
    shells = {}                                             # {name: (the copy's name, its collection or None)}: the copy of a shell is one of its own
    for o in olds:
        n = o.get("sc_shell")
        if n and n not in shells:
            shells[n] = switchhist.copy_shell(context, n)
    there = {o for o in context.view_layer.objects if o is not None}        # (asked before the first copy: Blender renews the layer after each)
    by_hand = {o for o in olds if OFF not in o and o in there and o.hide_get()}
    for o in olds:
        cp = o.copy()
        if o.data is not None:
            cp.data = o.data.copy()
        if "sc_display" in o and o.parent in made and o.name.startswith(o.parent.name):
            name = made[o.parent].name + o.name[len(o.parent.name):]                 # (a display is found by its name)
        else:
            name = name_of(o)
        cp.name = name
        taken.add(cp.name)
        shell = o.get("sc_shell") or (o.parent.get("sc_shell") if "sc_display" in o and o.parent is not None else None)
        if "sc_shell" in cp and shell in shells:
            cp["sc_shell"] = shells[shell][0]
        for c in colls.get(o, ()):
            (shells[shell][1] if shell in shells and c.name == shell and shells[shell][1] is not None else c).objects.link(cp)
        if o.parent in made:
            cp.parent = made[o.parent]
            cp.matrix_parent_inverse = o.matrix_parent_inverse.copy()
        made[o] = cp
    new = made[child]
    d = record(sw)
    new[CHILD] = new_id()
    d["order"].insert(d["order"].index(child[CHILD]) + 1, new[CHILD])
    d["show"] = new[CHILD]
    write(sw, d)
    batch = [c for c in made.values() if "sc_display" not in c]
    lost = switchhist.copied(made)
    for o in by_hand:
        made[o].hide_set(True)
    context.view_layer.update()
    switchhist.settled(context, made)
    settle(context)
    return new, len(batch), lost
