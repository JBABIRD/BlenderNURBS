# SPDX-License-Identifier: GPL-3.0-or-later
"""Hand changes on surfaces with construction history (user request 2026-12-26; Surfcore's own: Alias asks and removes the history,
alias_check/HAND_EDIT_HISTORY_2027.md). A surface that a tool built may be changed by hand, or by another tool: CVs moved, degree or spans
changed, the whole surface moved, turned or scaled. It still follows its inputs, and when it is built again the change is put on the new
surface, adapted to it (handmath.py). Nothing is asked and nothing is lost.

What the tool wrote last is kept on the object (MADE, the CVs, and KEY); what differs from it when the surface is built the next time was
changed since. The change itself is kept as two surfaces, as generated and as changed (GEN, OWN), and every rebuild begins with these two:
nothing adds up over many rebuilds, and with the inputs back where they were the surface is again exactly what it was.

    adapt(ob, S)        the tool's new surface S (world) with the hand change on it; the tools' writers call it before they write
    note(ob, ...)       after they wrote
    aligned(ob, was)    Align wrote the surface: that is no hand change, Align does it again itself

A surface moved together with one of its inputs was not changed by hand. Soft Proportional Modification has its own record of what it did
(softmod.py), its CVs before that count here. Remove Hand Changes takes the change off again."""
import json

import bpy
import numpy as np

from . import handmath

KEY = "sc_hand"                     # {"tool", "at": place when built, "from": the inputs' places, structures "net" (MADE), "last", "gen", "own", "pre",
#                                    "move": the whole surface's move (4 x 4) that goes with GEN and OWN, "moved": as it was put on LAST}
MADE = KEY + "_made"                # the CVs written last (local)
LAST = KEY + "_last"                # with a change: what the tool gave last (world), before the change
GEN, OWN = KEY + "_gen", KEY + "_own"               # the change: the surface as generated and as changed by hand (world, before the move)
PRE, OUT = KEY + "_pre", KEY + "_out"               # with Align: the CVs before Align and those it wrote (local)
KEYS = (KEY, MADE, LAST, GEN, OWN, PRE, OUT)
LINKED = ("sc_build", "sc_sblend", "sc_corner")
EPS = 1e-12                         # of the surface's size: CVs that nobody touched are the same numbers
NEAR = 1e-6                         # of the size: the same place (Blender's matrices are single precision)
ONE = np.eye(4)


def _flat(P):
    return np.asarray(P, dtype=np.float64).ravel().tolist()


def _array(ob, key):
    return np.array(ob[key], dtype=np.float64).reshape(-1, 3)


def _matrix(ob):
    """The object's place. Its own values where they are all there is: after an undo matrix_world can still be the one from before."""
    own = ob.parent is None and not ob.constraints and ob.animation_data is None and not any(ob.delta_location) and not any(ob.delta_rotation_euler) \
        and tuple(ob.delta_scale) == (1.0, 1.0, 1.0)
    return np.array(ob.matrix_basis if own else ob.matrix_world, dtype=np.float64)


def _net(S):
    return [S[0], S[1], list(S[2]), list(S[3]), S[4], S[5], None if S[7] is None else list(S[7])]


def _surface(net, P):
    return (*net[:6], [tuple(p) for p in np.asarray(P).reshape(-1, 3).tolist()], net[6])


def _size(P):
    return float(np.ptp(np.asarray(P), axis=0).max()) or 1.0


def has_history(ob):
    return any(k in ob for k in LINKED) or seam_group(ob) is not None


def seam_group(ob):
    """The group of Stitch And Seam whose seam surface this is (its history is on the group), else None. The threads, often thousands, are built
    without hand changes."""
    g = ob.parent
    if g is None or "sc_stitch" not in g or not str(ob.get("sc_piece", "")).startswith("seam"):
        return None
    try:
        d = json.loads(g["sc_stitch"])
    except ValueError:
        return None
    return g if d.get("curves") and d.get("history", True) else None


def seam_spec(g, spec=None):
    """What a seam's change is measured with: the seam's inputs and its group (moved, it takes its pieces along)."""
    d = spec or json.loads(g["sc_stitch"])
    return {"tool": "STITCH", "curves": d.get("curves") or [], "surfaces": d.get("surfaces") or [], "a": g.name}


def _seams():
    return [o for g in bpy.data.objects if "sc_stitch" in g for o in g.children if not o.get("sc_display") and seam_group(o) is not None]


def _spec(ob):
    for k in LINKED:
        if k in ob:
            try:
                d = json.loads(ob[k])
            except ValueError:
                return None
            return d if isinstance(d, dict) else None
    g = seam_group(ob)
    return None if g is None else seam_spec(g)


def _tool(spec):
    return spec.get("tool") or "BLEND"


def _places(spec):
    """Where the inputs are: 4 x 4 as a flat list each, in the history's own order (no names: they may change)."""
    from .nametable import object_named
    names = [n for k in ("curves", "surfaces", "blends") for n in (spec.get(k) or ())] + [spec.get(k) for k in ("a", "b", "bound", "source", "ref")]
    obs = [object_named(n) if isinstance(n, str) else None for n in names]
    return [None if o is None else _matrix(o).ravel().tolist() for o in obs]


def drop(ob):
    """Forget everything (the history is gone, or the change is taken off)."""
    for k in KEYS:
        if k in ob:
            del ob[k]


def note(ob, spec, change=None, at=None, made=None):
    """The object was just written by its tool: later changes are measured against this. change: what `adapt` gave. at: its place, where Blender
    has not worked it out yet. made: what the tool wrote (local), where another tool has changed the object since."""
    from . import surface_tuple
    S = made or surface_tuple(ob)
    d = {"tool": _tool(spec), "at": (_matrix(ob) if at is None else at).ravel().tolist(), "from": _places(spec), "net": _net(S)}
    for k in KEYS[2:]:
        if k in ob:
            del ob[k]
    if change is not None:
        for name, key in (("last", LAST), ("gen", GEN), ("own", OWN)):
            if change[name] is not None:
                d[name], ob[key] = _net(change[name]), _flat(change[name][6])
        for name in ("move", "moved"):
            if change[name] is not None:
                d[name] = np.asarray(change[name]).ravel().tolist()
    ob[KEY], ob[MADE] = json.dumps(d), _flat(S[6])


def met(obs, seams=False):
    """Built surfaces without a record (an older file, a tool that writes its surface itself): as they are now they count as built. seams: also all
    seams of Stitch And Seam."""
    from . import is_surface
    for o in [*obs, *(_seams() if seams else ())]:
        if KEY not in o and has_history(o) and o.library is None and is_surface(o) and o.mode != 'EDIT':
            spec = _spec(o)
            if spec is not None:
                note(o, spec, made=_now(o, {}))         # (without what Soft Proportional Modification did: that comes again by itself)


def aligned(ob, was):
    """Align wrote the CVs of a built surface; `was`: surface_tuple(ob) before."""
    from . import cage_array
    if KEY not in ob:
        return
    P = np.asarray(was[6], dtype=np.float64)
    if OUT not in ob:
        d = json.loads(ob[KEY])
        d["pre"] = _net(was)
        ob[KEY], ob[PRE] = json.dumps(d), _flat(P)
    else:
        last, pre = _array(ob, OUT), _array(ob, PRE)
        if len(P) == len(last) == len(pre):
            ob[PRE] = _flat(pre + (P - last))            # (what was moved by hand between two Aligns)
    ob[OUT] = _flat(cage_array(ob))


def _now(ob, d):
    """The surface (local) as the hand left it: without what Align and Soft Proportional Modification will do again themselves."""
    from . import LINK_KEY, softmod, surface_tuple
    S = surface_tuple(ob)
    if softmod.KEY in ob and len(ob[softmod.BASE]) == 3 * len(S[6]):
        softmod.follow(ob)
        return _surface(_net(S), _array(ob, softmod.BASE))
    if LINK_KEY in ob and OUT in ob and "pre" in d:
        P, last, pre = np.asarray(S[6]), _array(ob, OUT), _array(ob, PRE)
        if len(P) == len(last):
            if np.abs(P - last).max() <= EPS * _size(last):
                return _surface(d["pre"], pre)
            if len(pre) == len(P):
                return _surface(d["pre"], pre + (P - last))
            return handmath.adapted(_surface(_net(S), last), S, _surface(d["pre"], pre))[0]
    return S


def _as_made(S, made):
    """S with its directions as the tool made them (after Reverse Direction or Swap: the tool puts its own back)."""
    def moved(P):
        return int((np.abs(P.reshape(-1, 3) - made).max(axis=1) > EPS * _size(made)).sum())
    if len(S[6]) != len(made):
        return S
    n = handmath.Net(S)
    left, q = min(((moved(n.turned(h).P), h) for h in range(1, 8)))
    if left >= moved(n.P) or left > 0.5 * len(made):
        return S
    q = n.turned(q)
    return (q.du, q.dv, q.ku.tolist(), q.kv.tolist(), q.nu, q.nv, [tuple(p) for p in q.P.reshape(-1, 3).tolist()],
            None if q.W is None else q.W.ravel().tolist())


def _alike(A, B, at):
    """Do two moves take the place `at` to the same one, turned the same way?"""
    far = max(float(np.abs(at).max()), float(np.abs(A[:3, 3]).max()), float(np.abs(B[:3, 3]).max()), 1e-9)
    return np.abs(A[:3, :3] - B[:3, :3]).max() <= 1e-5 and np.abs((A - B)[:3, :3] @ at + (A - B)[:3, 3]).max() <= 1e-5 * far


def _went_along(step, d, spec):
    """Did an input make the same move since the last build? Then the surface was moved together with it, not by hand. Turned or scaled by the same
    amount counts too, wherever the pivots are (both picked, Individual Origins): the tool's new surface has that already, it would come twice."""
    turned = np.abs(step[:3, :3] - np.eye(3)).max() > 1e-5
    for was, now in zip(d["from"], _places(spec)):
        if was is not None and now is not None and was != now:
            now = np.reshape(now, (4, 4))
            went = now @ np.linalg.inv(np.reshape(was, (4, 4)))
            if turned and np.abs(went[:3, :3] - step[:3, :3]).max() <= 1e-5 or _alike(went, step, now[:3, 3]):
                return True
    return False


def change_of(ob, spec, S=None):
    """What was changed by hand on `ob`, as it is now: {"gen", "own", "move"} (own None: no CVs moved, move None: not moved as a whole), or None.
    S: the surface the tool gives now (world), to tell whether the whole surface went along with its inputs."""
    if KEY not in ob or MADE not in ob:
        return None
    d, made = json.loads(ob[KEY]), _array(ob, MADE)
    if d["tool"] != _tool(spec):
        return None

    def stored(name, key):
        return _surface(d[name], _array(ob, key)) if name in d and key in ob else None

    def move(name):
        return np.reshape(d[name], (4, 4)) if name in d else None
    held = {"gen": stored("gen", GEN), "own": stored("own", OWN), "move": move("move")} if GEN in ob else None
    now, at, was = _now(ob, d), _matrix(ob), np.reshape(d["at"], (4, 4))
    size, P = _size(made), np.asarray(now[6], dtype=np.float64)
    changed = len(P) != len(made) or np.abs(P - made).max() > EPS * size or not _same_net(_net(now), d["net"])
    placed = not np.array_equal(at, was)
    if changed and placed and len(P) == len(made):       # Blender's Apply: other CVs at another place, nothing or little moved
        A, B = handmath.put(at, P), handmath.put(was, made)
        tol = NEAR * max(size * np.abs(was[:3, :3]).max(), float(np.abs(B).max()))
        there = np.abs(A - B).max(axis=1) > tol
        if there.sum() < (np.abs(P - made).max(axis=1) > NEAR * size).sum():
            made = handmath.put(np.linalg.inv(at), B)
            P = np.where(there[:, None], P, made)
            now, was, placed, changed = _surface(_net(now), P), at, False, bool(there.any())
    if not changed and not placed:
        return held
    last = stored("last", LAST) or _surface(d["net"], handmath.put(was, made))
    before = last if held is None or held["own"] is None else handmath.adapted(held["gen"], held["own"], last)[0]       # (LAST with the change)
    moved = move("moved") if "moved" in d else ONE
    step = at @ np.linalg.inv(was) if placed else ONE
    if placed and (_went_along(step, d, spec) or S is not None and _same_place(handmath.put(step, last[6]), S[6])):
        if not changed:
            return held
        step, at = ONE, was
    move_ = step @ moved
    whole = None if np.abs(move_ - ONE).max() <= 1e-12 else move_
    if not changed:
        return {"gen": last, "own": None if before is last else before, "move": whole}
    now = _as_made(now, made)
    P = np.asarray(now[6], dtype=np.float64)
    E = handmath.put(np.linalg.inv(move_) @ at, P)
    same = _same_net(_net(now), d["net"])
    if same:                                             # CVs that were not touched keep their digits
        still = np.abs(P - made).max(axis=1) <= EPS * size
        E = np.where(still[:, None], np.asarray(before[6]), E)
    L = np.asarray(last[6], dtype=np.float64)
    if same and np.abs(E - L).max() <= 1e-9 * max(_size(L), float(np.abs(L).max())):
        return None if whole is None else {"gen": last, "own": None, "move": whole}        # (put back to what the tool made)
    return {"gen": last, "own": _surface(_net(now), E), "move": whole}


def _same_net(a, b):
    return list(a[:2]) == list(b[:2]) and list(a[4:6]) == list(b[4:6]) and np.allclose(a[2], b[2], rtol=0, atol=1e-12) \
        and np.allclose(a[3], b[3], rtol=0, atol=1e-12) and (a[6] is None) == (b[6] is None) \
        and (a[6] is None or np.allclose(a[6], b[6], rtol=1e-12, atol=0))


def _same_place(P, Q):
    P, Q = np.asarray(P, dtype=np.float64), np.asarray(Q, dtype=np.float64)
    return P.shape == Q.shape and np.abs(P - Q).max() <= 1e-5 * max(_size(Q), 1e-2 * float(np.abs(Q).max()))


def adapt(ob, S, spec):
    """The tool's new surface S (world) for `ob` with the hand change on it: (surface, change for `note`, text for the report)."""
    change = change_of(ob, spec, S)
    if change is None:
        return S, None, ""
    out, text, moved = S, [], None
    if change["own"] is not None:
        out, info = handmath.adapted(change["gen"], change["own"], S)
        text.append(f"{info['cvs']} CVs, up to {_mm(info['most'])}")
        if any(info["knots"]):
            text.append(f"for it {info['knots'][0]} x {info['knots'][1]} more CVs")
    if change["move"] is not None:
        moved = handmath.moved_with(change["move"], change["gen"], S)
        out = (*out[:6], [tuple(p) for p in handmath.put(moved, out[6]).tolist()], out[7])
        text.append("moved as a whole")
    return out, {**change, "last": S, "moved": moved}, "hand changes kept (" + ", ".join(text) + ")"


def _mm(x):
    from . import mm_per_unit
    v = x * mm_per_unit(bpy.context.scene)
    return f"{v:.3f} mm" if v < 10.0 else f"{v:.1f} mm"


def changed(ob):
    """Has this surface a hand change on top of its history?"""
    spec = _spec(ob)
    try:
        return spec is not None and change_of(ob, spec) is not None
    except (ValueError, np.linalg.LinAlgError):
        return False


def kept(ob):
    """Was a hand change put on this surface when it was built last? (for the panel: no computing)"""
    return GEN in ob


# --------------------------------------------------------------------------- the operator

def _picked(context):
    from . import is_surface
    out = []
    for o in context.selected_objects:
        o = o.parent if o.get("sc_display") and o.parent is not None else o
        if is_surface(o) and has_history(o) and o not in out:
            out.append(o)
    return out


class SURFCORE_OT_remove_hand_changes(bpy.types.Operator):
    """Take the changes made by hand off the picked surfaces that have construction history: they are again as their tools build them"""
    bl_idname = "surfcore.remove_hand_changes"
    bl_label = "Remove Hand Changes"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import follow, names_in_use
        from .surftools import BUILD_KEY, update_builds_using
        obs = [o for o in _picked(context) if changed(o)]
        if not obs:
            self.report({'INFO'}, "Remove Hand Changes: no picked surface with history was changed by hand")
            return {'CANCELLED'}
        names = [o.name for o in obs]
        for o in obs:
            rebuild_plain(o)
        for g in dict.fromkeys(g for o in obs if (g := seam_group(o)) is not None):
            from .stitchseam import rebuild
            rebuild(g, json.loads(g["sc_stitch"]))
        built = [o.name for o in obs if BUILD_KEY in o]
        if built:
            update_builds_using([], build=built)
        follow([], names, names_in_use())
        self.report({'INFO'}, f"Remove Hand Changes: {len(names)} surface(s) as their tools build them")
        return {'FINISHED'}


def rebuild_plain(ob):
    """The next build of `ob` (Blend Surface and corners: this one) leaves the hand change away."""
    from . import SBLEND_KEY, make_or_update_sblend
    drop(ob)
    if SBLEND_KEY in ob:
        make_or_update_sblend(ob, json.loads(ob[SBLEND_KEY]))


def register():
    bpy.utils.register_class(SURFCORE_OT_remove_hand_changes)


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_remove_hand_changes)
