# SPDX-License-Identifier: GPL-3.0-or-later
"""A table of the file's objects by name, for loops over many objects.

bpy.data.objects.get(name) is a linear search (0.65 ms at 10000 objects). Code that looks up one object per
surface (each surface's display "<name> surface") was therefore quadratic in the scene size: on a real model of tens
of thousands of faces one click froze Blender for about a minute. Inside `with objects_by_name():` (or a function
decorated with `@objects_by_name()`) the lookups use a table made once.

`objects_by_name()` is for code that creates, removes and renames no objects inside it. `objects_by_name(changes=True)` is for
code that may (a tool's run, the depsgraph handler, history): what the table gives is looked at again (is it still there, has it
still this name?), and what it does not have is searched in the file, so that the answer is always that of
bpy.data.objects.get. No object references outlive the block (drawn_in_scene apart), and an undo or a file opened inside one empties it (`forget`)."""

import contextlib
import time

import bpy
import numpy as np

_tables = []        # per open block: [lookups so far, table or None, {other per-block results}, changes, {key: {parent: child}}]; nested blocks of the same kind share
DIRECT = 3          # lookups searched directly before the table is made (it costs about as much as five searches)


class objects_by_name(contextlib.ContextDecorator):
    def __init__(self, changes=False):
        self.changes = changes

    def __enter__(self):
        _tables.append(_tables[-1] if _tables and _tables[-1][3] == self.changes else [0, None, {}, self.changes, {}])
        return self

    def __exit__(self, *exc):
        _tables.pop()
        return False


def active():
    return bool(_tables)


def object_named(name):
    """bpy.data.objects.get(name), from the table while one is active."""
    if not _tables:
        return bpy.data.objects.get(name)
    st = _tables[-1]
    if st[1] is None:
        st[0] += 1
        if st[0] <= DIRECT:
            return bpy.data.objects.get(name)
        st[1] = dict(zip(reversed(bpy.data.objects.keys()), reversed(bpy.data.objects.values())))
        # (from the end: the file's own object counts before a linked one of the same name, as with `get`)
    ob = st[1].get(name)
    if not st[3]:
        return ob
    if ob is not None:
        try:
            if ob.name == name and ob.library is None:
                return ob
        except ReferenceError:                          # deleted since
            pass
        del st[1][name]
    ob = bpy.data.objects.get(name)
    if ob is not None:
        st[1][name] = ob
    return ob


def known_child(ob, key):
    """The child of `ob` that has `key`, if the open block's table by parent has it (and it is still that): no search."""
    c = _tables[-1][4].get(key, {}).get(ob.as_pointer()) if _tables else None
    try:
        return c if c is not None and c.parent == ob and c.get(key) else None
    except ReferenceError:                              # deleted since
        return None


def child_with(ob, key):
    """The first child of `ob` that has `key` (a surface's display under another name than its own; ob.children walks through the whole
    file). In a block from a table by parent, looked at again like the names where objects may change."""
    def search():
        return next((c for c in ob.children if c.get(key)), None)
    if not _tables:
        return search()
    st = _tables[-1]
    by = st[4].get(key)
    if by is None:
        by = st[4][key] = {}
        for c in bpy.data.objects.values():
            if c.parent is not None and c.get(key):
                by.setdefault(c.parent.as_pointer(), c)
    c = by.get(ob.as_pointer())
    if not st[3]:
        return c
    try:
        if c is not None and c.parent == ob and c.get(key):
            return c
    except ReferenceError:                              # deleted since
        pass
    c = search()
    if c is not None:
        by[ob.as_pointer()] = c
    return c


def session_ids():
    """The session ids of the file's objects, in their order."""
    out = np.zeros(len(bpy.data.objects), np.int32)
    if len(out):
        bpy.data.objects.foreach_get("session_uid", out)
    return out


def with_ids(ids):
    """{session id: object} of the file's objects with these session ids."""
    if not ids:
        return {}
    here = session_ids()
    at = np.nonzero(np.isin(here, list(ids)))[0].tolist()
    obs = bpy.data.objects.values() if at else ()
    return {int(here[i]): obs[i] for i in at}


_kept = {}              # {scene's session id: {"ids": the ids of its objects, "keys": {key: ([objects that have it], {their ids})}, "at": when, "took": seconds}}, see
                        # drawn_in_scene
MANY = 200              # from so many updated objects on they are not looked at one by one
OLDEST = 1.0            # seconds after which a kept list is made again in any case (a key written by a script tells nobody), or 100 times
                        # as long as making it took: at 44 000 objects one step of a drag takes a second


def in_scene(scene, key):
    """The scene's objects that have this key, in their order (values() and the test in place take a quarter of the time of a loop with a function
    call per object). What is asked at every redraw takes drawn_in_scene."""
    return [o for o in scene.objects.values() if key in o]


def drawn_in_scene(scene, key):
    """in_scene for the drawing: four overlays ask at every redraw, 45 ms each at 44 000 objects, and a view is drawn eight times after each
    change. The answer is kept until an update shows another one (_look), an undo, another file, or for OLDEST seconds. Tools ask in_scene."""
    if _look not in bpy.app.handlers.depsgraph_update_post:
        return in_scene(scene, key)
    now = time.monotonic()
    kept = _kept.get(scene.session_uid)
    if kept is not None and now - kept["at"] > max(OLDEST, 100.0 * kept["took"]):
        kept = None
    if kept is not None and key in kept["keys"]:
        obs = kept["keys"][key][0]
        try:
            if all([key in o for o in obs]):
                return list(obs)
        except ReferenceError:                          # deleted since
            pass
        kept = None
    obs = scene.objects.values()
    if kept is None:
        kept = _kept[scene.session_uid] = {"ids": np.array([o.session_uid for o in obs], np.int32), "keys": {}, "at": now, "took": 0.0}
    found = [o for o in obs if key in o]
    kept["keys"][key] = found, {o.session_uid for o in found}
    kept["took"] = max(kept["took"], time.monotonic() - now)
    return list(found)


def _forget_kept(*_args):
    _kept.clear()


@bpy.app.handlers.persistent
def _look(scene, depsgraph):
    """After an update: are the kept lists still right? Not when one of the updated objects has a key and is not in its list (or the other way
    round), nor when an object came into the scene or left it."""
    if not _kept:
        return
    try:
        kept = _kept.get(scene.session_uid)
        if kept is None or len(_kept) > 1 or bpy.context.scene != scene:
            return _forget_kept()
        for n, u in enumerate(depsgraph.updates):
            if n >= MANY:
                return _forget_kept()
            ob = u.id.original
            if isinstance(ob, bpy.types.Object):
                uid = ob.session_uid
                if any([(key in ob) != (uid in ids) for key, (_obs, ids) in kept["keys"].items()]):
                    return _forget_kept()
        if depsgraph.id_type_updated('SCENE') or depsgraph.id_type_updated('COLLECTION'):
            ids = np.zeros(len(scene.objects), np.int32)
            if len(ids):
                scene.objects.foreach_get("session_uid", ids)
            if not np.array_equal(ids, kept["ids"]):
                _forget_kept()
    except (AttributeError, ReferenceError, RuntimeError):
        _forget_kept()


@bpy.app.handlers.persistent
def _before_other(*_args):
    _forget_kept()                                      # (an undo frees objects without telling Python)


def _hooks():
    h = bpy.app.handlers
    return ((h.depsgraph_update_post, _look), *((hs, _before_other) for hs in (h.undo_pre, h.redo_pre, h.undo_post, h.redo_post, h.load_pre, h.load_post)))


def hook():
    """The handlers that keep drawn_in_scene's lists right (borders.register)."""
    unhook()
    for hs, f in _hooks():
        hs.append(f)


def unhook():
    _forget_kept()
    for hs, f in _hooks():
        while f in hs:
            hs.remove(f)


def with_keys(keys):
    """The file's objects that have one of these keys, in their order. Displays (half of all objects) are not asked for more than one:
    they have none of the keys of histories and links."""
    if len(keys) == 1:
        key = next(iter(keys))
        return [o for o in bpy.data.objects.values() if key in o]
    out = []
    for o in bpy.data.objects.values():
        if "sc_display" in o:
            continue
        for key in keys:
            if key in o:
                out.append(o)
                break
    return out


def forget():
    """An undo, a redo, another file: the objects of the tables are gone."""
    for st in _tables:
        st[0], st[1] = 0, None
        st[2].clear()
        st[4].clear()


def block_memo():
    """A dict living as long as the open block (the outermost of its kind; for other results a loop over many objects asks for
    again and again, e.g. the objects on unpickable layers), or None outside a block and where objects may change."""
    return _tables[-1][2] if _tables and not _tables[-1][3] else None
