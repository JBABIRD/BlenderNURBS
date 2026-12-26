# SPDX-License-Identifier: GPL-3.0-or-later
"""The selection of cages and their displays kept the same, at a cost that goes by what changed.

A surface (or curve) is picked through its cage, its display child shows the highlight; whichever of the two changed since
the last look decides the state of both. The pairs of the view layer are kept in a table of session ids (numpy), so that a
look compares two arrays; a Python step is only taken for the pairs that differ (before: one for every object of the
scene, 0.1 s at 60000 objects on every click)."""

import bpy
import numpy as np

KEY = "sc_display"
MANY = 64           # from so many changed pairs on they are decided in one go
_t = {}             # the table: uids (all objects), di (rows' places among them), du / cu (displays' / cages' ids), lc / ld (the
#                     state last seen), known (a state was seen), ok (both are in the view layer)
_gone = {}          # (display id, cage id) -> last state, of pairs that are not in the table


def _uids(objects):
    """The session ids of the objects in a view layer's list. A just-deleted object leaves an empty place (None) there until Blender
    updates the list; foreach_get then crashes Blender 5.2 (the first place empty) or ends in random values (another one), so
    it is only used without such places. The ids are then fewer than the places: see _at."""
    obs = list(objects)
    if None in obs:
        return np.array([o.session_uid for o in obs if o is not None], np.int32)
    u = np.zeros(len(obs), np.int32)
    if len(u):
        objects.foreach_get("session_uid", u)
    return u


def _at(objects, n, places):
    """The objects at `places` among the `n` that _uids found."""
    if n == len(objects) and len(places) <= 8:
        return [objects[int(i)] for i in places]
    obs = [o for o in objects if o is not None]
    return [obs[int(i)] for i in places]


def forget():
    """The pairs may have changed in another way than by objects made or removed (undo, a file loaded, a new parent): read
    them again at the next look."""
    if _t:
        _gone.update(((d, c), (bool(a), bool(b))) for d, c, a, b, k in
                     zip(_t["du"].tolist(), _t["cu"].tolist(), _t["lc"], _t["ld"], _t["known"]) if k)
        _t.clear()


def changed(ob):
    """An updated object: is it a display whose pair is not the one in the table? (Then forget.)"""
    if _t and ob.get(KEY):
        uid = ob.session_uid
        cage = _t["at"].get(uid)
        if cage != (ob.parent.session_uid if ob.parent is not None else None) and (cage is not None or uid <= _t["last"]):
            forget()                                # (ids only grow: a newer display is found by the next look)


def _rows(objects, n, places):
    """The pairs among the objects at `places`."""
    di, du, cu = [], [], []
    for i, ob in zip(places, _at(objects, n, places)):
        cage = ob.parent if ob.get(KEY) else None
        if cage is not None:
            di.append(int(i))
            du.append(ob.session_uid)
            cu.append(cage.session_uid)
    return (np.array(x, np.int64) for x in (di, du, cu))


def table(view_layer):
    objects = view_layer.objects
    uids = _uids(objects)
    if _t and np.array_equal(uids, _t["uids"]):
        return _t
    order = np.argsort(uids, kind="stable")

    def place(ids):
        """The places of the objects with these ids (-1: not in the view layer)."""
        if not len(uids):
            return np.full(len(ids), -1, np.int64)
        at = np.minimum(np.searchsorted(uids, ids, sorter=order), len(uids) - 1)
        return np.where(uids[order[at]] == ids, order[at], -1)
    old = _t if _t else {"uids": uids[:0], **{n: np.empty(0, np.int64) for n in ("du", "cu")},
                         **{n: np.empty(0, bool) for n in ("lc", "ld", "known")}}
    stay = place(old["du"]) >= 0
    for d, c, a, b in zip(old["du"][~stay & old["known"]].tolist(), old["cu"][~stay & old["known"]].tolist(),
                          old["lc"][~stay & old["known"]], old["ld"][~stay & old["known"]]):
        _gone[(d, c)] = (bool(a), bool(b))
    _di, du, cu = _rows(objects, len(uids), np.nonzero(~np.isin(uids, old["uids"]))[0])
    last = [_gone.pop(k, None) for k in zip(du.tolist(), cu.tolist())]
    new = {"lc": np.array([s is not None and s[0] for s in last], bool), "ld": np.array([s is not None and s[1] for s in last], bool),
           "known": np.array([s is not None for s in last], bool)}
    if len(_gone) > len(uids) + 4096:
        _gone.clear()
    t = {n: np.concatenate([old[n][stay], new[n]]) for n in new}
    t["du"], t["cu"] = np.concatenate([old["du"][stay], du]), np.concatenate([old["cu"][stay], cu])
    t["di"] = place(t["du"])
    by = np.argsort(t["di"], kind="stable")                 # in the order of the scene
    for n in list(t):
        t[n] = t[n][by]
    t["ok"] = place(t["cu"]) >= 0
    t["uids"], t["at"], t["last"] = uids, dict(zip(t["du"].tolist(), t["cu"].tolist())), int(uids.max(initial=0))
    _t.clear()
    _t.update(t)
    return _t


def selected(view_layer, t):
    """(cages picked, displays picked) of the table's pairs."""
    s = _uids(view_layer.objects.selected)
    return np.isin(t["cu"], s), np.isin(t["du"], s)


def only_picks_changed(view_layer):
    """Is the selection another one than at the last look, and the objects still those of the table? (The first question is
    asked first: it goes by what is picked, not by the size of the scene, and is a no while objects are dragged.)"""
    if not _t:
        return False
    s = _uids(view_layer.objects.selected)
    if "picks" in _t and np.array_equal(s, _t["picks"]):
        return False
    _t["picks"] = s
    return np.array_equal(_uids(view_layer.objects), _t["uids"])


def pairs(view_layer, rows, t):
    """[(row, display, cage)] of the table's rows; None when the table is out of date."""
    out = []
    for r, disp in zip(rows.tolist(), _at(view_layer.objects, len(t["uids"]), t["di"][rows])):
        cage = disp.parent if disp.get(KEY) else None
        if cage is None or cage.session_uid != t["cu"][r]:
            return None
        out.append((r, disp, cage))
    return out


def differing(view_layer, want):
    """(table, [(row, display, cage)]) of the pairs chosen by want(table, cages picked, displays picked)."""
    for _try in range(2):
        t = table(view_layer)
        c, d = selected(view_layer, t)
        found = pairs(view_layer, np.nonzero(want(t, c, d) & t["ok"])[0], t)
        if found is not None:
            return t, found, c, d
        forget()
    return table(view_layer), [], c, d


def sync(view_layer):
    """Make cage and display of every pair the same: the one that changed since the last look decides."""
    t, found, c, d = differing(view_layer, lambda t, c, d: c != d)
    if len(t["di"]):
        if len(t["uids"]) == len(view_layer.objects):
            off = np.zeros(len(t["uids"]), bool)
            view_layer.objects.foreach_get("hide_select", off)
        else:                                                   # (see _uids)
            off = np.array([o.hide_select for o in view_layer.objects if o is not None], bool)
        for disp in _at(view_layer.objects, len(t["uids"]), t["di"][off[t["di"]]]):
            disp.hide_select = False                            # a display can always be clicked
    same = (c == d) & t["ok"]
    if len(found) > MANY and len(np.unique(t["cu"][[r for r, _d, _c in found]])) == len(found):
        _sync_many(view_layer, t, found, c, d)
        found = []
    for r, disp, cage in found:
        try:
            a, b = cage.select_get(view_layer=view_layer), disp.select_get(view_layer=view_layer)
        except RuntimeError:
            continue
        last = (bool(t["lc"][r]), bool(t["ld"][r])) if t["known"][r] else (not a, b)     # unknown history: the cage decides
        state = b if b != last[1] and a == last[0] else a
        set_pair(view_layer, t, r, disp, cage, a, b, state)
        if state and view_layer.objects.active == disp:
            view_layer.objects.active = cage
    t["lc"][same], t["ld"][same] = c[same], d[same]
    t["known"] |= same
    active = view_layer.objects.active          # (Blender's Shift+click makes a picked surface's display the active object)
    if active is not None and active.get(KEY) and active.parent is not None and view_layer.objects.get(active.parent.name) == active.parent:
        view_layer.objects.active = active.parent


def _sync_many(view_layer, t, found, c, d):
    """The rule of `sync` for many pairs (all picked, a large box): decided in one go, only the changes are a step each."""
    rows = np.array([r for r, _d, _c in found])
    a, b = c[rows], d[rows]
    known = t["known"][rows]
    la, lb = np.where(known, t["lc"][rows], ~a), np.where(known, t["ld"][rows], b)
    state = np.where((b != lb) & (a == la), b, a)
    active = view_layer.objects.active
    for (_r, disp, cage), x, s in zip(found, (a != state).tolist(), state.tolist()):     # (the two differ: one of them is set)
        (cage if x else disp).select_set(s, view_layer=view_layer)
        if s and disp == active:
            view_layer.objects.active = cage
    t["lc"][rows] = t["ld"][rows] = state
    t["known"][rows] = True


def set_pair(view_layer, t, r, disp, cage, a, b, state):
    if a != state:
        cage.select_set(state, view_layer=view_layer)
    if b != state:
        disp.select_set(state, view_layer=view_layer)
    t["lc"][r] = t["ld"][r] = state
    t["known"][r] = True


def displays_decide(view_layer, both, area=True):
    """After an area pick: a pair is picked when either of the two is (`both`: only when both are). A cage without its CVs shown has only its
    origin for a box to meet (drawn for the active object, and at 0, 0, 0 for most surfaces): there the display alone counts.
    area False, after an undo: either; Blender stores its step right behind a box, when the cages are not picked yet."""
    t, found, c, d = differing(view_layer, lambda t, c, d: c != d)
    for r, disp, cage in found:
        try:
            a, b = cage.select_get(view_layer=view_layer), disp.select_get(view_layer=view_layer)
        except RuntimeError:
            continue
        bare = area and cage.type == 'MESH' and not cage.data.vertices
        set_pair(view_layer, t, r, disp, cage, a, b, b if bare else (a and b) if both else (a or b))
    same = (c == d) & t["ok"]
    t["lc"][same], t["ld"][same] = c[same], d[same]
    t["known"] |= same


def remember(view_layer):
    """Take the current selection as the last state seen."""
    t = table(view_layer)
    c, d = selected(view_layer, t)
    ok = t["ok"]
    t["lc"][ok], t["ld"][ok] = c[ok], d[ok]
    t["known"] |= ok
