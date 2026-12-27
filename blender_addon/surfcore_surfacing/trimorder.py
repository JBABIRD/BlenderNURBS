# SPDX-License-Identifier: GPL-3.0-or-later
"""The cuts of one surface in their order: fillets, corners and flanges with history cut a surface again from its trims before them (spec keys
"retrim", "retrim_at"), Trim Surface from its trims before that trim. A trim made after a fillet comes again when the fillet moved, a
fillet made after a trim when the trim moved.

The trims are records in the surface's key `sc_trim_history`: the last one itself, the ones before it in "earlier", the first first. Keys of a
record: "before" (the trims it begins with), "proj" / "isect" / "cos" (what it was cut with), "selectors", "extend", "own" as Trim Surface writes
them, and "at" (its number in the order of all cuts, surftools.retrim_stamp), "uv" (the trim curves as they lie in the surface's (u, v), kept
where something before it can come again), "made" (the stamp of its result), "fixed" (made without Create History: only its "uv" counts),
"pieces" ([name, stamp] of what Divide made). Records without "at" (before 2026-12-26) stand alone, as they did.
"""
import json

import bpy

from .nametable import object_named, with_keys

KEY = "sc_trim_history"
KEEP = ("KEEP", "DISCARD", "DIVIDE")


def load(ob):
    try:
        h = json.loads(ob[KEY]) if KEY in ob else None
    except (TypeError, ValueError):
        return None
    return h if isinstance(h, dict) else None


def records(ob):
    """The trims of `ob` in their order; [] when it has none or an older one without its number."""
    h = load(ob)
    if not h or "at" not in h:
        return []
    return [*h.get("earlier", []), {k: v for k, v in h.items() if k != "earlier"}]


def store(ob, recs):
    if recs:
        ob[KEY] = json.dumps({**recs[-1], **({"earlier": recs[:-1]} if recs[:-1] else {})})
    elif KEY in ob:
        del ob[KEY]


def follows(ob):
    """Whether the surface has a trim with Create History (not only what is kept of trims without it)."""
    h = load(ob)
    return h is not None and not all(r.get("fixed") for r in [h, *h.get("earlier", [])])


def cutters(name):
    """[(number, object name)] of what cuts the surface `name` with history, in order."""
    from .surftools import BUILD_KEY
    said, out = json.dumps(name), []
    for o in with_keys((BUILD_KEY,)):
        t = o[BUILD_KEY]
        if isinstance(t, str) and '"retrim_at"' in t and said in t:
            sp = json.loads(t)
            if sp.get("retrim_at") is not None and name in (sp.get("retrim") or {}):
                out.append((sp["retrim_at"], o.name))
    return sorted(out)


def stamp(loops):
    from zlib import crc32
    return crc32((json.dumps({"loops": loops}) if loops else "").encode())


def now(ob):
    from .importing import TRIM_KEY
    return json.loads(ob[TRIM_KEY])["loops"] if TRIM_KEY in ob else None


def _put(ob, loops):
    from .importing import TRIM_KEY
    if loops:
        ob[TRIM_KEY] = json.dumps({"loops": loops})
    elif TRIM_KEY in ob:
        del ob[TRIM_KEY]


# --------------------------------------------------------------------------- a new trim

def recorded(ob, before, was, rec, history, uv, pieces=()):
    """The key's value after a trim of `ob` (None: no key). `before`: its trims before it, `was`: the key's value then, `rec`: the record as Trim
    Surface writes it, `history`: Create History, `uv`: its curves in (u, v), `pieces`: what Divide made."""
    from .surftools import retrim_stamp
    try:
        h = json.loads(was) if was else {}
    except ValueError:
        h = {}
    recs = [*h.get("earlier", []), {k: v for k, v in h.items() if k != "earlier"}] if "at" in h else []
    cut = cutters(ob.name)
    if not history:                                 # the trims before it keep their place, but follow no curve any more (as before)
        if not cut:
            return None
        recs = [{**fixed(r)} for r in recs if "uv" in r]
        rec = {**rec, "proj": [], "isect": [], "cos": [], "limit": None, "fixed": True}
        rec.pop("own", None)
    rec = {**rec, "at": retrim_stamp(), "before": before, "made": stamp(now(ob))}
    if cut or recs:
        rec["uv"] = [[list(map(float, p)) for p in q] for q in uv]
    if pieces:
        rec["pieces"] = [[n, stamp(now(bpy.data.objects[n]))] for n in pieces]
    return json.dumps({**rec, **({"earlier": recs} if recs else {})})


def but_last(was):
    """The key's value `was` without its last trim (opened by Query Edit: it is made anew)."""
    e = json.loads(was).get("earlier") if was else None
    return json.dumps({**e[-1], "earlier": e[:-1]}) if e else None


def fixed(rec):
    """The record of a trim that follows its curves no more."""
    out = {**rec, "proj": [], "isect": [], "cos": [], "limit": None, "fixed": True}
    out.pop("own", None)
    return out


def drop(ob):
    """Delete Construction History: the trims stay where they are and follow nothing; True when there was one that did."""
    if not follows(ob):
        return False
    recs = [fixed(r) for r in records(ob) if "uv" in r]
    store(ob, recs if recs and cutters(ob.name) else [])
    return True


def undone(ob, last):
    """Untrim, of the last trim or of all: (whether the trims from before the last one are known here, those trims)."""
    recs = records(ob) if last else []
    if not recs or any(at > recs[-1]["at"] for at, _n in cutters(ob.name)) or recs[-1].get("made") != stamp(now(ob)):
        store(ob, [])
        return False, None
    store(ob, recs[:-1])
    return True, recs[-1]["before"]


# --------------------------------------------------------------------------- the cuts again

def missing(rec):
    """The name of a curve or surface it was cut with that is gone, or None."""
    return next((n for n in [p[0] for p in rec["proj"]] + rec["isect"] + rec["cos"] if object_named(n) is None), None)


def curves_of(rec, ob, S):
    """The trim curves of a record on the surface as it is now, in (u, v)."""
    from .curveedit import world
    from .surfedit import cos_uv, intersection_lines, sworld
    from .trimtool import project_pieces
    out = []
    for src, d in rec["proj"]:
        out += project_pieces(world(object_named(src)), S, tuple(d) if d else None, limit=tuple(rec["limit"]) if rec.get("limit") else None)
    for src in rec["isect"]:
        out += intersection_lines(S, sworld(object_named(src)))
    for src in rec["cos"]:
        out.append([tuple(p) for p in cos_uv(object_named(src), ob)])
    return out


def cut(rec, ob, loops, again):
    """The trims `loops` of the surface cut by the record (written into it); as they are when its selectors find nothing. `again`: its curves were
    not moved, a cut before it was: a trim made in the view lies where it did in the surface, a script's ("own") is projected."""
    from . import trimregions as tr
    from .surfedit import domain, natural_loop, sworld
    S = sworld(ob)
    old = rec.get("uv") is not None and (rec.get("fixed") or again and not rec.get("own") or missing(rec))
    curves = [[tuple(p) for p in q] for q in rec["uv"]] if old else curves_of(rec, ob, S) if not missing(rec) else []
    rec["before"] = loops
    R = tr.Regions(loops or [natural_loop(S)], curves, domain(S), rec.get("extend", 0.01))
    by, order = {t: [] for t in KEEP}, []
    for uv, t in rec["selectors"]:
        f = R.face_at(tuple(uv))
        if f is not None and all(f not in v for v in by.values()):
            by[t].append(f)
            order.append((f, t))
    rest = by["KEEP"] or [f for f in R.faces() if f not in by["DISCARD"] and f not in by["DIVIDE"]]
    apart = list(by["DIVIDE"])
    if not rest and apart:                          # (all of it divided: the surface is the first piece)
        rest = [apart.pop(0)]
    rec.pop("off", None)
    if not order or not rest:
        rec["off"] = "the region to keep is not there any more, the trim is left out"
        return loops
    if len(rest) == len(R.faces()):                 # (nothing falls away: its curves went off the surface)
        name = next(iter([p[0] for p in rec["proj"]] + rec["isect"] + rec["cos"]), "its curve")
        rec["off"] = f"{name} does not cut the surface any more"
    out = [[list(map(float, p)) for p in lp] for lp in R.boundary(rest)]
    if not old and rec.get("uv") is not None:
        rec["uv"] = [[list(map(float, p)) for p in q] for q in curves]
    rec["made"] = stamp(out)
    if rec.get("pieces") and len(apart) == len(rec["pieces"]):
        _pieces(rec, R, apart)
    return out


def _pieces(rec, R, apart):
    from . import rebuild_display
    from .surfedit import trim_followers
    for p, f in zip(rec["pieces"], apart):
        o = object_named(p[0])
        if o is None or stamp(now(o)) != p[1]:      # (deleted, or trimmed on its own since)
            continue
        loops = [[list(map(float, q)) for q in lp] for lp in R.boundary([f])]
        if loops != now(o):
            _put(o, loops)
            p[1] = stamp(loops)
            rebuild_display(o)
            trim_followers(o.name)


def _told(ob, rec, old):
    """What Query Edit opens the last trim with goes along."""
    from .trimtool import TOOL_KEY
    try:
        t = json.loads(ob[TOOL_KEY]) if TOOL_KEY in ob else None
    except (TypeError, ValueError):
        return
    if t and t.get("trim") == old:
        pieces = {**t.get("pieces", {}), **dict(rec.get("pieces", []))}
        ob[TOOL_KEY] = json.dumps({**t, "before": rec["before"], "trim": rec["made"], "pieces": pieces})


def _say(ob, recs):
    """The surface's report: a trim that cuts nothing where its curves are now."""
    from . import REPORT_KEY
    off = next((r["off"] for r in recs if r.get("off")), None)
    if off:
        ob[REPORT_KEY] = "Trim: " + off
    elif str(ob.get(REPORT_KEY, "")).startswith("Trim: "):
        ob[REPORT_KEY] = ""


def after_cut(names, at):
    """The cutter of number `at` has cut the surfaces `names` again (or left them as they were before it): the trims that came after it, up to
    the next cutter (which begins with what is there then)."""
    from . import rebuild_display
    for name in names:
        ob = object_named(name)
        if ob is None or KEY not in ob:
            continue
        recs = records(ob)
        end = min((a for a, _n in cutters(name) if a > at), default=float("inf"))
        mine = [r for r in recs if at < r["at"] < end]
        if not mine:
            continue
        loops = now(ob)
        for r in mine:
            old, loops = r.get("made"), cut(r, ob, loops, True)
            if r is recs[-1]:
                _told(ob, r, old)
        store(ob, recs)
        _say(ob, recs)
        _put(ob, loops)
        rebuild_display(ob)


def moved(name):
    """`name` changed: the surfaces whose trims were cut with it (or, for a script's trim, which it is) are cut again, and by the fillets that
    came after that. False: the surfaces with older records are still to be done."""
    from . import REPORT_KEY, follow_built, names_in_use, rebuild_display
    from .history import held
    from .surfedit import trim_followers
    from .surftools import BUILD_KEY, update_builds_using
    later, said = [], json.dumps(name)
    for ob in with_keys((KEY,)):
        if ob.name != name and said not in ob[KEY]:
            continue
        recs = records(ob)
        i = next((i for i, r in enumerate(recs) if name in [p[0] for p in r["proj"]] or name in r["isect"] or name in r["cos"]
                  or r.get("own") and ob.name == name), None)
        if i is None or held(ob):
            continue
        gone = missing(recs[i])
        if gone:                                    # a deleted curve: without it the trims it made would be lost
            ob[REPORT_KEY] = f"History: input {gone} is missing"
            continue
        order = cutters(ob.name)
        loops, last = recs[i]["before"], None
        for j in range(i, len(recs)):
            if last is not None and any(last < a < recs[j]["at"] for a, _n in order):
                break
            old = recs[j].get("made")
            loops = cut(recs[j], ob, loops, j > i)
            last = recs[j]["at"]
            if j == len(recs) - 1:
                _told(ob, recs[j], old)
        store(ob, recs)
        _say(ob, recs)
        first = min((a for a, _n in order if a > last), default=None)
        if first is None:
            if loops != now(ob):
                _put(ob, loops)
                rebuild_display(ob)
                trim_followers(ob.name)
            continue
        for a, n in order:                          # a fillet after it: it begins with these trims now
            sp = json.loads(bpy.data.objects[n][BUILD_KEY])
            if a == first and sp["retrim"][ob.name] != loops:
                sp["retrim"][ob.name] = loops
                bpy.data.objects[n][BUILD_KEY] = json.dumps(sp)
                later.append(n)
    if later:
        follow_built(update_builds_using([], build=list(dict.fromkeys(later))), names_in_use())
