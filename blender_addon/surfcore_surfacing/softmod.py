# SPDX-License-Identifier: GPL-3.0-or-later
"""Transform > Soft Proportional Modification after Alias 2027's help, option box and stored defaults (mo_soft_mod_*;
alias_check/TRANSFORM_2027.md). The weights' formulas are in softweights.py: Alias 2027.1's, recorded on a flat plate
(alias_check/soft_mod_2027.json), for every stage made since (its options hold "rule"); the steps and modes were not compared with Alias.

The tool works on the picked curves and surfaces in three steps, as Alias:
    1  pick the active CVs (the ones moved directly), Accept Active CVs (or the space bar)
    2  pick the passive CVs (they follow with their weight), Grow takes the neighbours on the hull; Accept Passive CVs
    3  drag: Mode XYZ, NUV, Slide, Parallel or View. Preview Original, Revise Passive Selection, Discard All Changes
Every other CV stays exactly where it is. The weight's colour goes from dark blue (least) to light yellow (most).

A `Session` holds all of it without a window: `event` takes the mouse and the keys, `picture` says what is drawn. Its result is
always computed anew from the CVs before the tool and the list of `stages` (one per passive selection): the CV sets, the falloff's
options and the amounts W (a world vector), NUV (along each CV's own normal, U and V) and S (along its own hull legs); a CV
moves by its weight times their sum. Directions and distances are those of the CVs before the stage, so the order of drags does not
count and any option may be changed afterwards.

Create History keeps CVs and stages on every object (KEY): Query Edit opens the tool on them again; a surface or curve that is
itself rebuilt from its history gets the modification again (`rebuilt`); CVs moved by hand later stay moved (`follow`).
"""
import json
import uuid
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty

from . import softweights
from .meshman import to_px
from .transformcv import ARROW_HIT_PX, ARROW_PX, BUTTONS, MODES, Motion, guide_at

KEY = "sc_softmod"                  # the object's stages (JSON)
BASE, OUT = KEY + "_base", KEY + "_cv"          # its CVs before them and after them (local, doubles)
FINE = 0.1                          # Shift or Ctrl drag: precise control (the factor is not recorded in Alias)
CLICK_PX = 5.0
PICK_PX = 12.0
ACTIVE = {"op": None, "session": None}
_handles = []
SETS = ("a", "p")

PICK_TYPES = [("CV", "CV", "Single control points"), ("EDGE", "Edge", "The two control points of a hull edge"),
              ("EDGE_LOOP", "Edge Loop", "A whole hull line"), ("FACE", "Face", "The four control points of a hull face"),
              ("FACE_LOOP", "Face Loop", "The row of hull faces across the hull edge: the control points on both sides of it")]
METHODS = [("BOX", "Box Pick", "Click, or drag a box"), ("LASSO", "Lasso Pick", "Drag round the control points (Pick Type CV)"),
           ("PAINT", "Paint Pick", "Drag over the control points, Pick Radius wide (Pick Type CV)")]
FALLOFFS = [("EXPONENTIAL", "Exponential", "Less influence on passive CVs farther from the active ones, by the Exponent"),
            ("SMOOTHSTEP", "SmoothStep", "A slow start, more in the middle and a slow finish, between Start and End")]
PROPORTIONALITY = [("DISTANCE", "Distance", "By the distance from the closest active CV along the hull; CVs that do not take part "
                                            "are ignored"),
                   ("DIFFUSION", "Diffusion", "An even transition between the active CVs and those that do not take part"),
                   ("VOLUME", "Volume", "By the distance in world space: active CVs also drive passive CVs of other objects")]
MODE_ITEMS = [m for m in MODES if m[0] != "PROJECT"]
FALLOFF_KEYS = ("falloff_type", "exponent", "start", "end", "method", "auto_minimum", "minimum_weight", "max_iterations",
                "edge_weighted")
PICK_KEYS = ("pick_type", "pick_method", "pick_radius")
SHOW_KEYS = ("create_history", "color_ramp", "hull_visible", "cv_visible")


def _options(update=None):
    """The option box's contents, for the tool's window while it runs and for the operator (the options afterwards)."""
    kw = {"update": update} if update else {}
    return {
        "mode": EnumProperty(name="Mode", items=MODE_ITEMS, default="XYZ", **kw),
        "falloff_type": EnumProperty(name="Falloff Type", items=FALLOFFS, default="EXPONENTIAL", **kw),
        "exponent": FloatProperty(name="Exponent", default=1.0, min=0.0, soft_max=10.0,
                                  description="Higher: less influence on the distant passive CVs; 0: no falloff", **kw),
        "start": FloatProperty(name="Start", default=0.1, min=0.0, max=1.0, description="Where the transition starts (0: at the "
                                                                                        "active CVs, 1: at the farthest passive CV)", **kw),
        "end": FloatProperty(name="End", default=0.9, min=0.0, max=1.0, description="Where the transition ends", **kw),
        "method": EnumProperty(name="Proportionality Method", items=PROPORTIONALITY, default="DISTANCE", **kw),
        "max_iterations": IntProperty(name="Max Iterations", default=300, min=1, soft_max=1000,
                                      description="How often Diffusion evens out the weights", **kw),
        "edge_weighted": BoolProperty(name="Edge Weighted", default=True,
                                      description="Diffusion counts the distances between the CVs; off: all CVs as equally far apart", **kw),
        "auto_minimum": BoolProperty(name="Auto Minimum Weight", default=True,
                                     description="The weights come to 0 one leg beyond the passive CVs where CVs that take no part lie "
                                                 "next to them, else at the farthest passive CV", **kw),
        "minimum_weight": FloatProperty(name="Minimum Weight", default=0.0, min=0.0, max=1.0,
                                        description="The smallest weight of a passive CV; 1: no falloff", **kw),
        "pick_type": EnumProperty(name="Pick Type", items=PICK_TYPES, default="CV", **kw),
        "pick_method": EnumProperty(name="Pick Method", items=METHODS, default="BOX", **kw),
        "pick_radius": IntProperty(name="Pick Radius", default=20, min=1, soft_max=200, subtype='PIXEL',
                                   description="Paint Pick's radius in pixels", **kw),
        "create_history": BoolProperty(name="Create History", default=True,
                                       description="Query Edit opens the modification again, and it is kept when the object is rebuilt", **kw),
        "color_ramp": BoolProperty(name="Show Color Ramp", default=True,
                                   description="The weights as colours: light yellow most, dark blue least", **kw),
        "hull_visible": BoolProperty(name="Hull Visible", default=True, description="Show the hulls while the tool runs", **kw),
        "cv_visible": BoolProperty(name="CV Visible", default=True, description="Show the CVs while the tool runs", **kw)}


def _changed(self, context):
    s = ACTIVE["session"]
    if s is not None:
        s.options_changed()
        _tell(context)


class SurfcoreSoftMod(bpy.types.PropertyGroup):
    __annotations__ = _options(_changed)


def settings(context):
    return context.scene.surfcore_softmod


# --------------------------------------------------------------------------- one object

def _np(m):
    return np.array(m, dtype=np.float64)


def usable(ob):
    """Why the CVs of an object cannot be modified, or None."""
    from . import BLEND_KEY, CORNER_KEY, SBLEND_KEY, is_surface
    from .curves import is_sc_curve
    if ob is None or not (is_surface(ob) or is_sc_curve(ob)):
        return "not a curve or surface"
    if "sc_cos" in ob:
        return "a curve on surface"
    if any(k in ob for k in (BLEND_KEY, SBLEND_KEY, CORNER_KEY)):
        return "it is built from its neighbours"
    return "its scale is 0" if abs(np.linalg.det(_np(ob.matrix_world)[:3, :3])) < 1e-300 else None


def _closed(deg, knots, n, P):
    """How many of the last rows are the first ones again."""
    from .wrapcv import _wraps
    size = float(np.ptp(P.reshape(-1, 3), axis=0).max()) or 1.0
    return deg if _wraps(deg, knots, n) and np.abs(P[:deg] - P[n - deg:]).max() <= 1e-6 * size else 0


class Part:
    """One object: its CVs before the tool (local), its matrix then, its hull."""

    def __init__(self, ob, base=None, M=None):
        from . import cage_array, is_surface, surf_def
        from .curves import curve_def
        self.name = ob.name
        self.base = cage_array(ob) if base is None else np.array(base, dtype=np.float64).reshape(-1, 3)
        self.M = _np(ob.matrix_world) if M is None else _np(M)
        self.Mi = np.linalg.inv(self.M[:3, :3])
        self.world = self.base @ self.M[:3, :3].T + self.M[:3, 3]
        if is_surface(ob):
            d = surf_def(ob)
            self.srf = (d["du"], d["dv"], d["ku"], d["kv"], d["nu"], d["nv"])
            G = self.base.reshape(d["nu"], d["nv"], 3)
            closed = _closed(d["du"], d["ku"], d["nu"], G), _closed(d["dv"], d["kv"], d["nv"], G.swapaxes(0, 1))
            self.w = d.get("w")
            self.net = softweights.Net(d["nu"], d["nv"], closed)
        else:
            d = curve_def(ob)
            self.srf = self.w = None
            self.net = softweights.Net(len(self.base), 1, (_closed(d["degree"], d["knots"], len(self.base), self.base[:, None]), 0))

    def frames(self, P, idx):
        """World unit directions (normal, U, V) of the CVs idx of the world net P, at the surface points nearest to them (as Transform
        CV's Mode NUV); zeros for a curve."""
        out = np.zeros((len(P), 3, 3))
        if self.srf is None or not len(idx):
            return out
        from .surfedit import surface_frames
        R, L = self.M[:3, :3], (P - self.M[:3, 3]) @ self.Mi.T
        F = surface_frames((*self.srf, [tuple(p) for p in L], self.w), [int(i) for i in idx], nearest=True)
        for q, D in enumerate(F):
            D = np.asarray(D, dtype=np.float64) @ (self.Mi if q == 0 else R.T)      # (a normal turns with the inverse transpose)
            out[idx, q] = D / np.maximum(np.linalg.norm(D, axis=1), 1e-300)[:, None]
        return out[self.net.same]


def _new_stage(sets, opts):
    return {"a": {n: sorted(v) for n, v in sets["a"].items() if v}, "p": {n: sorted(v) for n, v in sets["p"].items() if v},
            "o": dict(opts), "W": [0.0] * 3, "NUV": [0.0] * 3, "S": [0.0] * 4}


def _moved(stage):
    return any(stage["W"]) or any(stage["NUV"]) or any(stage["S"])


def _links(ob, D, P):
    """Symmetric Modeling and Symmetry Plane Align: the partner CVs get the mirrored (the same tangential) motion. D, P: world motion
    and CVs before it."""
    from . import symmodel as sm
    for key in (sm.KEY, sm.ALIGN_KEY):
        if key not in ob:
            continue
        d, shape = json.loads(ob[key]), sm.shape_of(ob)
        if list(shape) != list(d["shape"]):
            continue
        _o, n = sm._plane_to_world(ob, d)
        hit = np.abs(D).max(axis=1) > 0.0
        if key == sm.KEY:
            a, b, mid = sm.halves(shape, d["dir"], d.get("wrap", 0))
            if d["side"]:
                a, b = b, a
            fwd = hit[a]
            back = hit[b] & ~fwd                        # only the other side was moved: it drives
            D[b[fwd]] = D[a[fwd]] - 2.0 * (D[a[fwd]] @ n)[:, None] * n
            D[a[back]] = D[b[back]] - 2.0 * (D[b[back]] @ n)[:, None] * n
            D[mid] -= (D[mid] @ n)[:, None] * n
        else:
            a, b = sm.edge_rows(shape, d["edge"])
            lead = np.where(hit[a][:, None], D[a], D[b])
            flat = lead - (lead @ n)[:, None] * n
            for r in (a, b):
                D[r] = flat + (D[r] @ n)[:, None] * n
    return D


# --------------------------------------------------------------------------- the tool without a window

class Session:
    """The tool's state; `st`: the settings (anything with the options as attributes)."""

    def __init__(self, st, obs=(), parts=None, stages=None):
        self.st = st
        self.parts = {p.name: p for p in parts} if parts else {o.name: Part(o) for o in obs}
        self.stages, self.kept = list(stages or []), 0          # kept: stages of an older history, Discard leaves them
        self.sets = {"a": {}, "p": {}}
        self.phase = "ACTIVE"
        self.keep, self.cache, self.id = [], {}, uuid.uuid4().hex
        self.preview, self.drag, self.mouse, self.note = False, None, None, ""
        self.began = self._moves()

    def _moves(self):
        return json.dumps([s for s in self.stages if _moved(s)])

    def changed(self):
        """Are the CVs other than at the start of the tool?"""
        return self._moves() != self.began

    # ------------------------------------------------------- the result
    def options(self):
        return {**{k: getattr(self.st, k) for k in FALLOFF_KEYS}, "rule": softweights.RULE}

    def stage_weights(self, sets, opts, P):
        return dict(zip(P, softweights.weights([(p.net, P[n], sets["a"].get(n, ()), sets["p"].get(n, ())) for n, p in self.parts.items()],
                                               opts)))

    def _stage(self, i, P):
        """(weights, directions by kind) of stage i on the CVs P; kept until its sets or options change."""
        s = self.stages[i]
        sig = json.dumps([s["a"], s["p"], s["o"]], sort_keys=True)
        if i not in self.cache or self.cache[i][0] != sig:
            self.cache = {j: c for j, c in self.cache.items() if j < i}
            self.cache[i] = (sig, self.stage_weights(s, s["o"], P), {})
        return self.cache[i][1:]

    def _directions(self, i, P, kind):
        """{object: directions of all its CVs} along the normal, U and V (NUV: n x 3 x 3) or the hull's legs (S: n x 4 x 3)."""
        w, dirs = self._stage(i, P)
        if kind not in dirs:
            dirs[kind] = {n: p.frames(P[n], np.flatnonzero((w[n] > 0) & (p.net.same == np.arange(p.net.n)))) if kind == "NUV"
                          else np.stack([p.net.directions(P[n], q) for q in range(4)], axis=1) for n, p in self.parts.items()}
        return dirs[kind]

    def before(self, i):
        """World CVs before stage i."""
        P = {n: p.world for n, p in self.parts.items()}
        for j in range(min(i, len(self.stages))):
            P = self._after(j, P)
        return P

    def _after(self, i, P):
        s = self.stages[i]
        if not _moved(s):
            return P
        w = self._stage(i, P)[0]
        out = {}
        for n in self.parts:
            D = np.tile(np.array(s["W"], dtype=np.float64), (len(P[n]), 1))
            for kind in ("NUV", "S"):
                if any(s[kind]):
                    D += np.einsum("q,iqk->ik", np.array(s[kind], dtype=np.float64), self._directions(i, P, kind)[n])
            D *= w[n][:, None]
            ob = bpy.data.objects.get(n)
            out[n] = P[n] + (_links(ob, D, P[n]) if ob is not None else D)
        return out

    def now(self):
        """World CVs with all stages."""
        return self.before(len(self.stages))

    def local(self, original=False):
        """{object: its CVs in local space}; a CV that does not move keeps its exact old numbers."""
        out = {}
        for n, Q in (self.now() if not original else {n: p.world for n, p in self.parts.items()}).items():
            p = self.parts[n]
            D = Q - p.world
            hit = np.abs(D).max(axis=1) > 0.0
            out[n] = p.base.copy()
            out[n][hit] += D[hit] @ p.Mi.T
        return out

    def write(self, history=True):
        """The result into the objects. history: with their stages (Create History)."""
        for n, L in self.local(self.preview).items():
            ob = bpy.data.objects.get(n)
            if ob is not None:
                _put(ob, L)
        if history and not self.preview:
            self.store()

    def store(self):
        if not self.st.create_history:
            for n in self.parts:
                ob = bpy.data.objects.get(n)
                if ob is not None:
                    follow(ob, own=True)                 # an older history takes the change as its own
            return
        from . import cage_array
        stages = [s for s in self.stages if _moved(s)]
        for n, p in self.parts.items():
            ob = bpy.data.objects.get(n)
            if ob is None:
                continue
            if not stages:
                drop(ob)
                continue
            ob[KEY] = json.dumps({"id": self.id, "names": list(self.parts), "M": p.M.tolist(),
                                  "stages": [{**s, "a": s["a"].get(n, []), "p": s["p"].get(n, [])} for s in stages]})
            ob[BASE] = [float(c) for c in p.base.ravel()]
            ob[OUT] = [float(c) for c in cage_array(ob).ravel()]

    def record(self):
        """All of it as a text: the operator keeps it, so that a changed option is applied to the CVs from before the tool."""
        return json.dumps({"id": self.id, "kept": self.kept, "stages": self.stages,
                           "parts": {n: {"base": p.base.tolist(), "M": p.M.tolist()} for n, p in self.parts.items()}})

    @classmethod
    def from_record(cls, st, text):
        r = json.loads(text)
        obs = {n: bpy.data.objects.get(n) for n in r["parts"]}
        gone = [n for n, o in obs.items() if usable(o) or len(_cage(o)) != len(r["parts"][n]["base"])]
        if gone:
            raise ValueError(f"{gone[0]} is gone or has other CVs now")
        s = cls(st, parts=[Part(obs[n], d["base"], d["M"]) for n, d in r["parts"].items()], stages=r["stages"])
        s.id, s.kept, s.phase = r["id"], r["kept"], "MOVE"
        return s

    @classmethod
    def on(cls, st, obs):
        """A new start on the objects; when they have just the history of one earlier modification it goes on from there."""
        old = opened(st, obs[0]) if len(obs) else None
        if old is not None and set(old.parts) == {o.name for o in obs}:
            s = old
            s.kept, s.phase, s.sets = len(s.stages), "ACTIVE", {"a": {}, "p": {}}
            return s
        return cls(st, obs)

    # ------------------------------------------------------- steps back
    def _state(self):
        return json.dumps({"stages": self.stages, "phase": self.phase, "sets": {k: {n: sorted(v) for n, v in self.sets[k].items()} for k in SETS}})

    def _remember(self):
        self.keep.append(self._state())

    def undo(self):
        """Take back the last pick, button or drag. False: there is none."""
        if not self.keep:
            return False
        d = json.loads(self.keep.pop())
        changed = d["stages"] != self.stages
        self.stages, self.phase, self.sets = d["stages"], d["phase"], {k: {n: set(v) for n, v in d["sets"][k].items()} for k in SETS}
        self.drag, self.preview = None, False
        if changed:
            self.cache = {}
            self.write()
        return True

    # ------------------------------------------------------- picks
    def picked(self):
        return self.sets["a" if self.phase == "ACTIVE" else "p"]

    def pick(self, hits, remove=False):
        """Add (or take out) {object: CVs} in the present step; active CVs cannot be passive too."""
        if self.phase == "MOVE" or not any(hits.values()):
            return False
        self._remember()
        mine = self.picked()
        for n, idx in hits.items():
            idx = set(self.parts[n].net.first(idx))
            if self.phase == "PASSIVE":
                idx -= self.sets["a"].get(n, set())
            mine[n] = mine.get(n, set()) - idx if remove else mine.get(n, set()) | idx
        return True

    def grow(self):
        """Grow: the hull neighbours of the CVs taken so far become passive ones too."""
        more = {}
        for n, p in self.parts.items():
            part = sorted(self.sets["a"].get(n, set()) | self.sets["p"].get(n, set()))
            if part:
                nb = p.net.next[part]
                more[n] = set(map(int, nb[nb >= 0])) - set(part)
        return self.pick(more)

    def clear(self):
        self._remember()
        self.picked().clear()

    def accept(self):
        """Accept Active CVs / Accept Passive CVs."""
        if self.phase == "MOVE":
            return False
        if not any(self.sets["a"].values()):
            self.note = "pick the active CVs first"
            return False
        self._remember()
        if self.phase == "ACTIVE":
            self.phase = "PASSIVE"
            return True
        while len(self.stages) > self.kept and not _moved(self.stages[-1]):
            self.stages.pop()
        self.stages.append(_new_stage(self.sets, self.options()))
        self.phase = "MOVE"
        return True

    def revise(self):
        """Revise Passive Selection: what was moved stays, the passive CVs are picked anew for the next transformation."""
        if self.phase != "MOVE":
            return False
        self._remember()
        self._show(False)
        s = self.stages[-1]
        self.sets = {k: {n: set(v) for n, v in s[k].items()} for k in SETS}
        self.phase = "PASSIVE"
        return True

    def discard(self):
        """Discard All Changes: every CV as before the tool; the picks and the falloff stay."""
        if len(self.stages) <= self.kept:
            return False
        self._remember()
        self._show(False)
        s = self.stages[-1]
        self.stages, self.cache = self.stages[:self.kept], {}
        if self.phase == "MOVE":
            self.stages.append(_new_stage(s, s["o"]))
        self.write()
        return True

    def _show(self, original):
        if self.preview != original:
            self.preview = original
            self.write(history=False)

    def options_changed(self):
        """An option was changed in the window."""
        if self.phase != "MOVE" or self.drag is not None:
            return
        self._show(False)
        self.stages[-1]["o"] = self.options()
        self.write()                                         # (also when Create History was switched)

    # ------------------------------------------------------- amounts
    def typed(self, text):
        """The prompt line: x y z from the original position (ABS) or r x y z from the present one (REL); Mode NUV: along the
        normal, U and V."""
        from .picking import parse_typed
        if self.phase != "MOVE":
            raise ValueError("accept the passive CVs first")
        if self.st.mode == "SLIDE":
            raise ValueError("Mode Slide: drag one of the arrows")
        rel, v = parse_typed("MOVE", text)
        key = "NUV" if self.st.mode == "NUV" else "W"
        self._remember()
        self._show(False)
        s = self.stages[-1]
        s[key] = [float(x) + (o if rel else 0.0) for x, o in zip(v, s[key])]
        self.write()

    # ------------------------------------------------------- what is under the mouse
    def pixels(self, region, rv3d):
        P = self.now() if not self.preview else self.before(0)
        return {n: to_px(region, rv3d, Q)[0] for n, Q in P.items()}

    def at(self, region, rv3d, mouse):
        """{object: CVs} of the Pick Type nearest to a click, or {}."""
        kind, m = self.st.pick_type if self.st.pick_method == "BOX" else "CV", np.asarray(mouse, dtype=float)
        best, bd = {}, PICK_PX
        for n, Q in self.pixels(region, rv3d).items():
            net = self.parts[n].net
            if kind == "CV":
                d = np.linalg.norm(Q - m, axis=1)
                i = int(np.nanargmin(np.where(np.isfinite(d), d, np.inf)))
                if d[i] < bd:
                    best, bd = {n: [i]}, float(d[i])
                continue
            if kind == "FACE":
                from .picking import _inside
                for ids in _faces(net):
                    if np.isfinite(Q[ids]).all() and _inside(tuple(m), [tuple(q) for q in Q[ids]]):
                        d = float(np.linalg.norm(Q[ids].mean(axis=0) - m))
                        if not best or d < bd:
                            best, bd = {n: ids}, d
                continue
            E = net.edges()
            d = _to_segments(m, Q[E[:, 0]], Q[E[:, 1]])
            i = int(np.argmin(d)) if len(d) else 0
            if len(d) and d[i] < bd:
                best, bd = {n: _of_edge(net, E[i], kind)}, float(d[i])
        return best

    def inside(self, region, rv3d, test, kind="CV"):
        """{object: CVs} whose elements of the Pick Type lie in an area of the screen (test: points -> True / False): a CV, the middle
        of an edge or of a face; a loop when one of its edges or faces does."""
        out = {}
        for n, Q in self.pixels(region, rv3d).items():
            net = self.parts[n].net
            if kind == "CV":
                got = np.flatnonzero(test(Q))
            elif kind == "FACE":
                F = np.array(_faces(net), dtype=int).reshape(-1, 4)
                got = F[test(Q[F].mean(axis=1))].ravel() if len(F) else ()
            else:
                E = net.edges()
                got = [i for e in E[test((Q[E[:, 0]] + Q[E[:, 1]]) / 2.0)] for i in _of_edge(net, e, kind)]
            if len(got):
                out[n] = sorted(set(map(int, got)))
        return out

    def arrows(self, region, rv3d):
        """Mode Slide: [(object, CV, way, start px, end px)], an arrow on every hull leg of the active CVs."""
        if self.phase != "MOVE" or self.st.mode != "SLIDE" or self.preview:
            return []
        i, out = len(self.stages) - 1, []
        B, P = self.before(i), self.now()
        dirs = self._directions(i, B, "S")
        for n, idx in self.stages[i]["a"].items():
            Q = to_px(region, rv3d, P[n][idx])[0]
            for way in range(4):
                D = dirs[n][idx, way]
                L = np.nanmax(np.where(self.parts[n].net.next[idx] >= 0, self.parts[n].net.legs(B[n])[idx], 0.0), axis=1)
                E = to_px(region, rv3d, P[n][idx] + D * (0.5 * L)[:, None])[0] - Q
                for j, cv in enumerate(idx):
                    size = float(np.linalg.norm(E[j]))
                    if self.parts[n].net.next[cv, way] >= 0 and np.isfinite(size) and size > 0.5:
                        out.append((n, cv, way, Q[j] + E[j] / size * ARROW_PX[0], Q[j] + E[j] / size * ARROW_PX[1]))
        return out

    # ------------------------------------------------------- the mouse and the keys
    def act(self, name):
        """A button in the view (or the window)."""
        self.note = ""
        if name == "PREVIEW":
            if self.phase != "MOVE":
                return False
            self._show(not self.preview)
            return True
        return {"ACCEPT": self.accept, "CLEAR": self.clear, "GROW": self.grow, "REVISE": self.revise, "DISCARD": self.discard}[name]()

    def event(self, kind, value, mouse, region, rv3d, shift=False, ctrl=False, alt=False, context=None, buttons=()):
        """One event (Blender's type and value; mouse in the region, None outside a 3D view). buttons: [(label, action, x, y, w, h)].
        'USED', 'PASS' (for Blender) or 'END'."""
        self.mouse = None if mouse is None else np.asarray(mouse, dtype=float)
        if self.drag is not None:
            return self._dragging(kind, value, mouse, region, rv3d, shift or ctrl)
        if kind == 'Z' and ctrl and value == 'PRESS':
            return 'USED' if self.undo() else 'END'
        if value != 'PRESS' or kind not in {*BUTTONS, 'ESC', 'RET', 'NUMPAD_ENTER', 'SPACE', 'LEFT_BRACKET', 'RIGHT_BRACKET'}:
            if kind == 'MOUSEMOVE' and mouse is not None and self.phase != "MOVE" and self.st.pick_method == "PAINT":
                return 'DRAW'                            # the brush goes with the mouse
            return 'PASS'
        if kind == 'ESC':
            return 'END'
        if kind in {'RET', 'NUMPAD_ENTER', 'SPACE'}:
            if self.phase == "MOVE":
                return 'END' if kind != 'SPACE' else 'PASS'
            self.act("ACCEPT")
            return 'USED'
        if mouse is None or alt:
            return 'PASS'
        if kind.endswith('_BRACKET'):
            if self.phase == "MOVE" or self.st.pick_method != "PAINT":
                return 'PASS'
            r = self.st.pick_radius
            self.st.pick_radius = max(1, r - max(1, r // 10) if kind == 'LEFT_BRACKET' else r + max(1, r // 10))
            return 'USED'
        for _label, act, x, y, w, h in buttons:
            if kind == 'LEFTMOUSE' and x <= mouse[0] < x + w and y <= mouse[1] < y + h:
                self.act(act)
                return 'USED'
        self.note = ""
        if self.phase == "MOVE":
            if self.preview:
                self.note = "Hide Original first"
                return 'USED'
            try:
                how = Drag(self, context, region, rv3d, kind, mouse)
            except ValueError as e:
                self.note = str(e)
                return 'USED'
            self._remember()
            self.drag = {"kind": "MOVE", "button": kind, "how": how, "from": json.dumps(self.stages[-1]), "last": self.mouse,
                         "way": np.zeros(2), "moved": False}
            return 'USED'
        if kind == 'MIDDLEMOUSE':
            return 'PASS'
        self.drag = {"kind": self.st.pick_method, "button": kind, "remove": shift or kind == 'RIGHTMOUSE', "pts": [self.mouse], "moved": False,
                     "hits": {}}
        if self.st.pick_method == "PAINT":
            self._paint(region, rv3d)
        return 'USED'

    def _paint(self, region, rv3d):
        """The CVs within Pick Radius of the mouse's way since the last event."""
        a, b = self.drag["pts"][-2:] if len(self.drag["pts"]) > 1 else self.drag["pts"] * 2
        for n, idx in self.inside(region, rv3d, lambda Q: _to_segment(Q, a, b) <= self.st.pick_radius).items():
            self.drag["hits"].setdefault(n, set()).update(idx)

    def _dragging(self, kind, value, mouse, region, rv3d, fine):
        d = self.drag
        if kind == 'ESC' and value == 'PRESS':
            self.drag = None
            if d["kind"] == "MOVE":
                self.stages[-1] = json.loads(d["from"])
                self.keep.pop()
                self.write()
            return 'USED'
        if kind == 'MOUSEMOVE' and mouse is not None:
            if d["kind"] == "MOVE":
                d["way"] = d["way"] + (self.mouse - d["last"]) * (FINE if fine else 1.0)
                d["last"] = self.mouse
                key, v = d["how"].amounts(d["way"])
                old = json.loads(d["from"])[key]
                self.stages[-1][key] = [float(a + b) for a, b in zip(old, v)]
                d["moved"] = True
                self.write(history=False)
                return 'USED'
            if np.linalg.norm(self.mouse - d["pts"][0]) > CLICK_PX:
                d["moved"] = True
            d["pts"] = d["pts"][:1] + [self.mouse] if d["kind"] == "BOX" else d["pts"] + [self.mouse]
            if d["kind"] == "PAINT":
                self._paint(region, rv3d)
            return 'USED'
        if kind != d["button"] or value != 'RELEASE':
            return 'USED'
        self.drag = None
        if d["kind"] == "MOVE":
            if not d["moved"]:
                self.keep.pop()
            else:
                self.write()
            return 'USED'
        if d["kind"] == "PAINT":
            hits = d["hits"]
        elif region is None:
            hits = {}
        elif not d["moved"]:
            hits = self.at(region, rv3d, d["pts"][0])
        elif d["kind"] == "LASSO":
            poly = np.array(d["pts"])
            hits = self.inside(region, rv3d, lambda Q: _in_polygon(Q, poly))
        else:
            lo, hi = np.minimum(*d["pts"]), np.maximum(*d["pts"])
            hits = self.inside(region, rv3d, lambda Q: ((Q >= lo) & (Q <= hi)).all(axis=1), self.st.pick_type)
        self.pick(hits, d["remove"])
        return 'USED'

    # ------------------------------------------------------- what is drawn
    def shown_weights(self):
        """The weights to show: while picking, 1 for the active CVs and the falloff as it would be."""
        if self.phase == "MOVE":
            i = len(self.stages) - 1
            return self._stage(i, self.before(i))[0]
        return self.stage_weights(self.sets, self.options(), self.now())

    def colours(self):
        """{object: RGBA of every CV}: the ramp; CVs that take no part grey, with Show Color Ramp off active yellow and passive blue."""
        out, W = {}, self.shown_weights()
        sets = self.stages[-1] if self.phase == "MOVE" else self.sets
        for n, p in self.parts.items():
            C = np.tile(np.array(GREY), (p.net.n, 1))
            act, pas = (np.isin(p.net.same, list(sets[k].get(n, ()))) for k in SETS)
            if self.preview:
                pass
            elif self.st.color_ramp:
                C[act | pas] = ramp(W[n][act | pas])
            else:
                C[pas], C[act] = RAMP[0][1], RAMP[-1][1]
            out[n] = C
        return out

    def picture(self, region, rv3d):
        """Pixels: {"lines": (points two by two, colours), "cvs": (points, colours), "arrows": [(from, to)], "area": points of the box or
        lasso, "brush": (middle, radius)}."""
        C, pts, cols, dots, dcol = self.colours(), [], [], [], []
        for n, Q in self.pixels(region, rv3d).items():
            if self.st.hull_visible:
                E = self.parts[n].net.edges()
                E = E[np.isfinite(Q[E]).all(axis=(1, 2))]
                pts.append(Q[E].reshape(-1, 2))
                cols.append(C[n][E].reshape(-1, 4))
            if self.st.cv_visible:
                ok = np.isfinite(Q).all(axis=1) & (self.parts[n].net.same == np.arange(len(Q)))
                dots.append(Q[ok])
                dcol.append(C[n][ok])

        def stack(v, width):
            return np.vstack(v) if v else np.zeros((0, width))
        area, brush, d = [], None, self.drag
        if d is not None and d["kind"] == "LASSO":
            area = d["pts"]
        elif d is not None and d["kind"] == "BOX" and d["moved"]:
            (x0, y0), (x1, y1) = d["pts"]
            area = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if self.phase != "MOVE" and self.st.pick_method == "PAINT" and self.mouse is not None:
            brush = (self.mouse, float(self.st.pick_radius))
        return {"lines": (stack(pts, 2), stack(cols, 4)), "cvs": (stack(dots, 2), stack(dcol, 4)),
                "arrows": [(a, b) for _n, _i, _w, a, b in self.arrows(region, rv3d)], "area": area, "brush": brush}

    def buttons(self):
        """[(label, action)] in the view, Alias' names."""
        if self.phase == "ACTIVE":
            return [("Clear", "CLEAR"), ("Accept Active CVs", "ACCEPT")]
        if self.phase == "PASSIVE":
            return [("Clear", "CLEAR"), ("Grow", "GROW"), ("Accept Passive CVs", "ACCEPT")]
        return [("Discard All Changes", "DISCARD"), ("Revise Passive Selection", "REVISE"),
                ("Hide Original" if self.preview else "Preview Original", "PREVIEW")]

    def prompt(self):
        return {"ACTIVE": "Pick the active CVs (CVs you directly manipulate)", "PASSIVE": "Pick the passive CVs (follows the active CVs "
                "based on falloff)"}.get(self.phase) or {
            "XYZ": "Use LMB (X), MMB (Y), RMB (Z) to move active CVs", "NUV": "Use LMB (normal), MMB (U), RMB (V) to move active CVs",
            "SLIDE": "Drag an arrow to move the CVs along their hull", "PARALLEL": "Press on a hull line, a vector or a plane and drag",
            "VIEW": "Use LMB (free), MMB (horizontal), RMB (vertical) to move active CVs"}[self.st.mode]


RAMP = ((0.0, (0.03, 0.05, 0.4, 1.0)), (0.35, (0.1, 0.45, 0.8, 1.0)), (0.7, (0.45, 0.8, 0.45, 1.0)), (1.0, (1.0, 1.0, 0.6, 1.0)))
GREY = (0.55, 0.55, 0.55, 0.6)


def ramp(w):
    """The colours of weights: dark blue (0) to light yellow (1), as Alias' help says; the colours between are Surfcore's."""
    x = [s[0] for s in RAMP]
    return np.stack([np.interp(w, x, [s[1][q] for s in RAMP]) for q in range(4)], axis=1)


class Drag(Motion):
    """A drag in step 3: Transform CV's rules for the mouse, the result as amounts of a stage. ValueError: what is missing."""

    def __init__(self, session, context, region, rv3d, button, mouse):
        self.context, self.region, self.rv3d = context, region, rv3d
        self.st = SimpleNamespace(use_x=True, use_y=True, use_z=True)
        self.mode, self.k = session.st.mode, BUTTONS.index(button)
        self.flat = not rv3d.is_perspective or self.mode == "VIEW"
        R = _np(rv3d.view_matrix.to_3x3().transposed())
        self.view, self.start = (R[:, 0], R[:, 1]), np.asarray(mouse, dtype=float)
        self.axis = self.plane = self.way = None
        i, P = len(session.stages) - 1, session.now()
        act = [(n, cv) for n, idx in session.stages[i]["a"].items() for cv in idx
               if self.mode != "NUV" or session.parts[n].srf is not None]
        if not act:
            raise ValueError("Mode NUV moves the CVs of surfaces")
        Q = np.array([P[n][cv] for n, cv in act])
        far = np.linalg.norm(to_px(region, rv3d, Q)[0] - self.start, axis=1)
        j = int(np.argmin(np.where(np.isfinite(far), far, np.inf)))
        self.ref = Q[j]                                  # the active CV nearest to the press gives the scale on screen
        if self.mode == "NUV":
            self.axis = session._directions(i, session.before(i), "NUV")[act[j][0]][act[j][1], self.k]
        elif self.mode == "SLIDE":
            found = [(float(_to_segment(self.start[None], a, b)[0]), n, cv, way) for n, cv, way, a, b in session.arrows(region, rv3d)]
            if not found or min(found)[0] > ARROW_HIT_PX:
                raise ValueError("Mode Slide: drag one of the arrows at the active CVs")
            _d, n, cv, self.way = min(found)
            self.ref, self.axis = P[n][cv], session._directions(i, session.before(i), "S")[n][cv, self.way]
        elif self.mode == "PARALLEL":
            hulls = [SimpleNamespace(all=P[n], hull=p.net.edges) for n, p in session.parts.items()]
            g = guide_at(context, region, rv3d, self.start, hulls, PICK_PX)
            if g is None:
                raise ValueError("Press on a hull line, a construction vector or a construction plane and drag")
            self.axis, self.plane = (g[2], None) if g[0] == "line" else (None, g[2])

    def amounts(self, d):
        """(key of the stage, what is added to it) for a mouse motion of d pixels."""
        if self.mode == "NUV":
            return "NUV", np.eye(3)[self.k] * self.amount(self.axis, d)
        if self.mode == "SLIDE":
            return "S", np.eye(4)[self.way] * self.amount(self.axis, d)
        if self.plane is not None:
            a, b = self._ray(self.start), self._ray(self.start + d)
            return "W", np.zeros(3) if a is None or b is None else b - a
        if self.axis is not None:
            return "W", self.axis * self.amount(self.axis, d)
        return "W", self.free(d)


# --------------------------------------------------------------------------- small geometry

def _faces(net):
    nu, nv = net.shape
    return [[i * nv + j, (i + 1) * nv + j, (i + 1) * nv + j + 1, i * nv + j + 1] for i in range(nu - 1) for j in range(nv - 1)]


def _of_edge(net, e, kind):
    """The CVs an edge of the hull stands for: itself, its hull line, or the two rows at its ends (Pick Face Loop's rule)."""
    nv = net.shape[1]
    G = np.arange(net.n).reshape(net.shape)
    (i, j), (i2, j2) = divmod(int(e[0]), nv), divmod(int(e[1]), nv)
    along_v = i == i2
    if kind == "EDGE":
        return [int(x) for x in e]
    if kind == "EDGE_LOOP":
        return (G[i] if along_v else G[:, j]).tolist()
    if nv == 1:
        return [int(x) for x in e]                       # (a curve has no faces)
    return (G[:, [j, j2]] if along_v else G[[i, i2]]).ravel().tolist()


def _to_segment(Q, a, b):
    """Distances of the points Q to the segment a b; not finite: far away."""
    d = b - a
    t = np.clip(((Q - a) @ d) / max(float(d @ d), 1e-12), 0.0, 1.0)
    return np.nan_to_num(np.linalg.norm(a + t[:, None] * d - Q, axis=1), nan=np.inf)


def _to_segments(m, A, B):
    """Distances of the point m to the segments A B."""
    D = B - A
    t = np.clip(((m - A) * D).sum(axis=1) / np.maximum((D * D).sum(axis=1), 1e-12), 0.0, 1.0)
    return np.nan_to_num(np.linalg.norm(A + t[:, None] * D - m, axis=1), nan=np.inf)


def _in_polygon(Q, poly):
    """Which points lie in the polygon, by the crossing rule."""
    x, y, out = Q[:, 0], Q[:, 1], np.zeros(len(Q), dtype=bool)
    for (x1, y1), (x2, y2) in zip(poly, np.roll(poly, -1, axis=0)):
        if y1 != y2:
            out ^= ((y1 > y) != (y2 > y)) & (x < x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    return out


# --------------------------------------------------------------------------- objects and their history

def _cage(ob):
    from . import cage_array
    return cage_array(ob)


def _put(ob, L):
    """Local CVs into an object and its display."""
    from . import CV_KEY, is_surface, rebuild_display, set_cage_points
    from .curves import rebuild_display as show_curve
    if not set_cage_points(ob, [tuple(p) for p in L]):
        ob[CV_KEY] = [float(c) for c in L.ravel()]
    (rebuild_display if is_surface(ob) else show_curve)(ob)


def drop(ob):
    """Take the history off (the shape stays). True when there was one."""
    had = KEY in ob
    for k in (KEY, BASE, OUT):
        if k in ob:
            del ob[k]
    return had


def opened(st, ob):
    """A Session with the history of an object (and of the others modified with it), or None."""
    if ob is None or KEY not in ob:
        return None
    d = json.loads(ob[KEY])
    obs = [ob]
    if ob.name in d["names"]:                            # (a copy or a renamed one stands for itself)
        for n in d["names"]:
            o = bpy.data.objects.get(n)
            if o is not None and o != ob and KEY in o and json.loads(o[KEY])["id"] == d["id"]:
                obs.append(o)
    for o in obs:
        follow(o, own=True)
    obs = [o for o in obs if KEY in o and usable(o) is None]
    if ob not in obs:
        return None
    data = {o.name: json.loads(o[KEY]) for o in obs}
    stages = []
    for i, s in enumerate(data[ob.name]["stages"]):
        stages.append({**s, **{k: {n: r["stages"][i][k] for n, r in data.items() if i < len(r["stages"]) and r["stages"][i][k]} for k in SETS}})
    s = Session(st, parts=[Part(o, o[BASE], data[o.name]["M"]) for o in obs], stages=stages)
    s.phase = "MOVE"
    if ob.name in d["names"]:
        s.id = d["id"]
    return s


def follow(ob, own=False):
    """CVs of a modified object that something else moved: the CVs before the modification go the same way, so the change stays when
    the tool is opened again. Other CV counts (degree, spans): the history ends. own: also for an object the tool works on now."""
    if KEY not in ob or not own and ACTIVE["session"] is not None and ob.name in ACTIVE["session"].parts:
        return
    P, last = _cage(ob), np.array(ob.get(OUT, ()), dtype=np.float64).reshape(-1, 3)
    if len(P) != len(last):
        drop(ob)
        return
    D = P - last
    hit = np.abs(D).max(axis=1) > 1e-12 * (float(np.ptp(last, axis=0).max()) or 1.0)
    if hit.any():
        B = np.array(ob[BASE], dtype=np.float64).reshape(-1, 3)
        B[hit] += D[hit]
        ob[BASE], ob[OUT] = [float(c) for c in B.ravel()], [float(c) for c in P.ravel()]


class _Stored:
    """The options a history is computed with again (the falloff's are in its stages)."""
    create_history = True


def rebuilt(ob):
    """An object was built again from its own history (its CVs are the new ones, without the modification): modify it again. The names of
    the other objects that changed with it (Volume)."""
    if KEY not in ob:
        return []
    L, old = _cage(ob), len(ob[BASE]) // 3
    if len(L) != old:
        drop(ob)
        return []
    ob[BASE] = ob[OUT] = [float(c) for c in L.ravel()]
    ob[KEY] = json.dumps({**json.loads(ob[KEY]), "M": _np(ob.matrix_world).tolist()})
    s = opened(_Stored(), ob)
    if s is None:
        return []
    was = {n: _cage(bpy.data.objects[n]) for n in s.parts}
    s.write()
    return [n for n, P in was.items() if n != ob.name and np.abs(_cage(bpy.data.objects[n]) - P).max() > 0.0]


def _follow_up(names):
    """What is built from the modified objects. (Objects whose controls are off do not report a change of their CVs.)"""
    from . import follow as follow_all, is_surface, names_in_use
    from .surftools import update_builds_using
    obs = [o for o in (bpy.data.objects.get(n) for n in names) if o is not None]
    curves, srfs = [o.name for o in obs if not is_surface(o)], [o.name for o in obs if is_surface(o)]
    used = names_in_use()
    follow_all(curves, srfs, used, update_builds_using([n for n in curves if n in used]))


# --------------------------------------------------------------------------- drawing

def _tell(context):
    """The prompt and the views."""
    from .prompts import _redraw_views, set_status
    s = ACTIVE["session"]
    try:
        if s is not None:
            keys = "   Space: accept" if s.phase != "MOVE" else "   Shift / Ctrl: precise   Tab: type"
            if s.phase != "MOVE" and s.st.pick_method == "PAINT":
                keys += "   [ ]: Pick Radius"
            set_status(context, "Soft Proportional Modification: " + s.prompt() + keys + "   Ctrl+Z: back   Esc: done"
                       + (f"   ({s.note})" if s.note else ""))
        elif ACTIVE["op"] is not None:
            set_status(context, "Soft Proportional Modification: pick curves or surfaces, then the space bar   Esc: cancel")
        _redraw_views(context)
    except (AttributeError, ReferenceError):
        pass


def button_rects(session, width, scale, right=0):
    """[(label, action, x, y, w, h)] at the bottom right of a view `width` pixels wide; right: pixels covered by the sidebar."""
    import blf
    blf.size(0, 11 * scale)
    h, gap = int(24 * scale), int(6 * scale)
    items = [(t, a, int(blf.dimensions(0, t)[0] + 18 * scale)) for t, a in session.buttons()]
    x, out = width - right - int(12 * scale) - sum(w + gap for _t, _a, w in items) + gap, []
    for t, a, w in items:
        out.append((t, a, x, int(14 * scale), w, h))
        x += w + gap
    return out


def _rects(context, region, area):
    from .trimtool import _ui_scale
    right = sum(r.width for r in area.regions if r.type == 'UI' and r.width > 1 and area.spaces.active.show_region_ui)
    return button_rects(ACTIVE["session"], region.width, _ui_scale(context), right)


def render(picture, rects, size, scale=1.0):
    """Draw a Session's picture and the buttons into a view of `size` pixels."""
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    gpu.state.blend_set('ALPHA')
    flat, smooth = gpu.shader.from_builtin('UNIFORM_COLOR'), gpu.shader.from_builtin('SMOOTH_COLOR')
    wide = gpu.shader.from_builtin('POLYLINE_SMOOTH_COLOR')

    def lines(P, C, width):
        if len(P):
            wide.bind()
            wide.uniform_float("viewportSize", size)
            wide.uniform_float("lineWidth", width)
            batch_for_shader(wide, 'LINES', {"pos": [(float(x), float(y), 0.0) for x, y in P],
                                             "color": [tuple(map(float, c)) for c in C]}).draw(wide)

    def strip(P, colour, width, closed=True):
        P = [np.asarray(p, dtype=float) for p in P]
        ends = P[1:] + (P[:1] if closed else [])
        pairs = [q for a, b in zip(P, ends) for q in (a, b)]
        lines(pairs, [colour] * len(pairs), width)
    lines(*picture["lines"], 1.5)
    P, C = picture["cvs"]
    if len(P):
        gpu.state.point_size_set(8.0 * scale)
        smooth.bind()
        batch_for_shader(smooth, 'POINTS', {"pos": [(float(x), float(y), 0.0) for x, y in P], "color": [tuple(map(float, c)) for c in C]}).draw(smooth)
        gpu.state.point_size_set(1.0)
    for a, b in picture["arrows"]:
        s = (b - a) / (np.linalg.norm(b - a) or 1.0)
        n = np.array((-s[1], s[0]))
        strip([b - 9 * s + 5 * n, b, b - 9 * s - 5 * n], (0.3, 0.6, 1.0, 1.0), 2.0, False)
        strip([a, b], (0.3, 0.6, 1.0, 1.0), 2.0, False)
    if len(picture["area"]) > 1:
        strip(picture["area"], (1.0, 1.0, 1.0, 0.8), 1.0)
    if picture["brush"]:
        c, r = picture["brush"]
        t = np.linspace(0.0, 2.0 * np.pi, 49)[:-1]
        strip(c + r * np.stack([np.cos(t), np.sin(t)], axis=1), (1.0, 1.0, 1.0, 0.8), 1.0)
    blf.size(0, 11 * scale)
    for i, (label, _act, x, y, w, h) in enumerate(rects):
        main = i == len(rects) - 1
        flat.bind()
        flat.uniform_float("color", (0.26, 0.6, 0.86, 1.0) if main else (0.88, 0.88, 0.88, 1.0))
        batch_for_shader(flat, 'TRIS', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)]}).draw(flat)
        tw, th = blf.dimensions(0, label)
        blf.color(0, *((1, 1, 1, 1) if main else (0.1, 0.1, 0.1, 1)))
        blf.position(0, x + (w - tw) / 2, y + (h - th) / 2 + 1, 0)
        blf.draw(0, label)
    gpu.state.blend_set('NONE')


def _draw():
    from .trimtool import _ui_scale
    ctx, s = bpy.context, ACTIVE["session"]
    if s is None or ctx.region_data is None or ctx.region is None:
        return
    try:
        if any(bpy.data.objects.get(n) is None for n in s.parts):
            return
        render(s.picture(ctx.region, ctx.region_data), _rects(ctx, ctx.region, ctx.area), (ctx.region.width, ctx.region.height), _ui_scale(ctx))
    except ReferenceError:
        return


def _overlay(on):
    if on and not _handles:
        _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL'))
    while not on and _handles:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_handles.pop(), 'WINDOW')
        except ValueError:
            pass


# --------------------------------------------------------------------------- the operator

def _picked(context):
    """The picked curves and surfaces that can be modified; why the others cannot."""
    from .picking import owner
    obs, why = [], []
    for o in dict.fromkeys(owner(x) for x in context.selected_objects):
        no = usable(o)
        if no is None:
            obs.append(o)
        elif no != "not a curve or surface":
            why.append(f"{o.name}: {no}")
    return obs, why


def _from_edit_mode(context):
    """({object: picked CVs}, the objects) and back to Object Mode."""
    obs = [o for o in context.objects_in_mode if usable(o) is None]
    cvs = {}
    for o in obs:
        import bmesh
        cvs[o.name] = {v.index for v in bmesh.from_edit_mesh(o.data).verts if v.select}
    bpy.ops.object.mode_set(mode='OBJECT')
    return cvs, obs


class SURFCORE_OT_soft_mod(bpy.types.Operator):
    """Soft Proportional Modification (Alias): transforms multiple CVs with a falloff effect, allowing you to vary the transformation
    applied across surfaces and curves. Pick the active CVs, then the passive CVs that follow them, then drag"""
    bl_idname = "surfcore.soft_mod"
    bl_label = "Soft Proportional Modification"
    bl_options = {'REGISTER', 'UNDO'}
    __annotations__ = {
        **_options(),
        "move": FloatVectorProperty(name="Move", size=3, unit='LENGTH', subtype='TRANSLATION', options={'SKIP_SAVE'},
                                    description="How far the active CVs went from their original position (world)"),
        "move_nuv": FloatVectorProperty(name="Normal, U, V", size=3, unit='LENGTH', options={'SKIP_SAVE'},
                                        description="How far every CV went along its normal, U and V"),
        "move_slide": FloatVectorProperty(name="Slide", size=4, unit='LENGTH', options={'SKIP_SAVE'},
                                          description="How far every CV went along its hull: towards the preceding and the succeeding CV "
                                                      "in U, then in V"),
        "active": StringProperty(options={'HIDDEN', 'SKIP_SAVE'}, description="Active CVs as JSON: {object: [CV numbers]} (scripts)"),
        "passive": StringProperty(options={'HIDDEN', 'SKIP_SAVE'}, description="Passive CVs, the same way"),
        "record": StringProperty(options={'HIDDEN', 'SKIP_SAVE'}),
        "edits": StringProperty(options={'HIDDEN', 'SKIP_SAVE'}, description="Query Edit: the object whose modification is opened")}

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'EDIT_MESH'}

    # ------------------------------------------------------- by values (scripts, the options window)
    def execute(self, context):
        try:
            if self.record:
                s = Session.from_record(self, self.record)
                s.stages[-1]["o"] = s.options()
            else:
                s = self._start(context)
        except (ValueError, KeyError) as e:
            self.report({'WARNING'}, f"Soft Proportional Modification: {e}")
            return {'CANCELLED'}
        t = s.stages[-1]
        t["W"], t["NUV"], t["S"] = (list(map(float, v)) for v in (self.move, self.move_nuv, self.move_slide))
        s.write()
        _follow_up(s.parts)
        self.record = s.record()
        return {'FINISHED'}

    def _start(self, context):
        """From the CV numbers in `active` and `passive`."""
        if not self.active:
            raise ValueError("name the active CVs, or start the tool in a 3D view")
        a, p = ({n: set(v) for n, v in json.loads(t or "{}").items()} for t in (self.active, self.passive))
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        obs = [bpy.data.objects.get(n) for n in dict.fromkeys([*a, *p])]
        for n, o in zip(dict.fromkeys([*a, *p]), obs):
            if usable(o):
                raise ValueError(f"{n}: {usable(o)}")
        s = Session.on(self, obs)
        for sets in (a, p):
            for n, idx in sets.items():
                if idx and not 0 <= min(idx) <= max(idx) < s.parts[n].net.n:
                    raise ValueError(f"{n} has no such CVs")
            s.pick(sets)
            if not s.accept():
                raise ValueError(s.note)
        return s

    # ------------------------------------------------------- in the view
    def invoke(self, context, event):
        st = settings(context)
        if ACTIVE["op"] is not None or not any(a.type == 'VIEW_3D' for a in context.window.screen.areas):
            return {'CANCELLED'}
        for k in st.bl_rna.properties.keys():                 # options given by the caller (the option box)
            if k in self.properties.bl_rna.properties and self.properties.is_property_set(k) and k not in {"rna_type", "name"}:
                setattr(st, k, getattr(self, k))
        ACTIVE["op"], self._s = self, None
        if self.edits:
            s = opened(st, bpy.data.objects.get(self.edits))
            if s is None:
                ACTIVE["op"] = None
                return {'CANCELLED'}
            for k in FALLOFF_KEYS:
                setattr(st, k, s.stages[-1]["o"][k])
            st.create_history = True
            self._s = ACTIVE["session"] = s
        else:
            self._begin(context)
        from .prompts import running
        running(self, self._stop)
        _overlay(True)
        _tell(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _begin(self, context):
        """The session on what is picked; CVs picked in Edit Mode are the active ones."""
        cvs = {}
        if context.mode == 'EDIT_MESH':
            cvs, obs = _from_edit_mode(context)
        else:
            obs, why = _picked(context)
            if why:
                self.report({'INFO'}, why[0])
        if obs:
            self._s = ACTIVE["session"] = Session.on(settings(context), obs)
            self._s.pick(cvs)
        return bool(obs)

    def modal(self, context, event):
        from .prompts import _viewport_at, stopped
        if stopped(self) or ACTIVE["op"] is not self:
            return {'CANCELLED'}
        if self._s is None:
            return self._objects(context, event)
        s = self._s
        if context.mode != 'OBJECT' or event.value in {'PRESS', 'RELEASE'} and not self._alive():
            self._close(context)                             # undone or edited elsewhere: nothing is written over it
            return {'CANCELLED'}
        at = _viewport_at(context, event)
        region = rv3d = mouse = None
        rects = ()
        if at is not None:
            _win, area, region = at
            rv3d, mouse = area.spaces.active.region_3d, (event.mouse_x - region.x, event.mouse_y - region.y)
            if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
                rects = _rects(context, region, area)
            if s.drag is None:
                self._view = region.as_pointer()
            elif region.as_pointer() != self._view:
                mouse = None                                 # dragged into another view
        if event.type == 'TAB' and event.value == 'PRESS' and mouse is not None and s.phase == "MOVE" and s.drag is None:
            bpy.ops.surfcore.soft_mod_type('INVOKE_DEFAULT')
            return {'RUNNING_MODAL'}
        done = s.phase == "MOVE" and s.drag is not None and event.value == 'RELEASE'
        r = s.event(event.type, event.value, mouse, region, rv3d, event.shift, event.ctrl, event.alt, context, rects)
        if r == 'END':
            return self._finish(context)
        if done and s.drag is None:
            _follow_up(s.parts)
        if r in ('USED', 'DRAW'):
            _tell(context)
        return {'RUNNING_MODAL'} if r == 'USED' else {'PASS_THROUGH'}

    def _objects(self, context, event):
        """Nothing was picked at the start: curves and surfaces are picked as always, the space bar or Enter goes on."""
        if event.type == 'ESC' and event.value == 'PRESS':
            self._close(context)
            return {'CANCELLED'}
        if event.type in {'SPACE', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._begin(context)
            _tell(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def _alive(self):
        """The objects are as the tool left them (no undo, no other change)."""
        s = self._s
        for n, L in s.local(s.preview).items():
            ob = bpy.data.objects.get(n)
            if ob is None:
                return False
            P = _cage(ob)
            if len(P) != len(L) or np.abs(P - L).max() > 1e-9 * (float(np.ptp(L, axis=0).max()) or 1.0):
                return False
        return True

    def _done(self):
        """Leave the preview and half a drag; True when CVs were moved."""
        s = self._s
        if s is None:
            return False
        if s.drag is not None and s.drag["kind"] == "MOVE":
            s.event('ESC', 'PRESS', None, None, None)
        s._show(False)
        return s.changed()

    def _close(self, context):
        from .prompts import _redraw_views, set_status
        ACTIVE.update(op=None, session=None)
        _overlay(False)
        set_status(context, None)
        _redraw_views(context)

    def _finish(self, context):
        s, st = self._s, settings(context)
        moved = self._done()
        if not moved:
            self._close(context)
            return {'CANCELLED'}
        while len(s.stages) > 1 and not _moved(s.stages[-1]):        # the last transformation is the one the options show
            s.stages.pop()
        if not s.stages:
            s.stages.append(_new_stage(s.sets, s.options()))
        t = s.stages[-1]
        for k in st.bl_rna.properties.keys():
            if k in self.properties.bl_rna.properties and k not in {"rna_type", "name"}:
                setattr(self, k, t["o"][k] if k in FALLOFF_KEYS else getattr(st, k))
        self.move, self.move_nuv, self.move_slide = t["W"], t["NUV"], t["S"]
        self.record = s.record()
        _follow_up(s.parts)
        self._close(context)
        return {'FINISHED'}                                  # the last operation: its options can be changed afterwards

    def _stop(self, context):
        """Another tool was chosen: what was moved stays, as one step to undo."""
        if self._done():
            _follow_up(self._s.parts)
            try:
                bpy.ops.ed.undo_push(message=self.bl_label)
            except RuntimeError:
                pass
        self._close(context)

    def draw(self, context):
        draw_settings(self.layout, self, False)
        col = self.layout.column()
        for k, modes in (("move", {"XYZ", "PARALLEL", "VIEW"}), ("move_nuv", {"NUV"}), ("move_slide", {"SLIDE"})):
            if self.mode in modes or any(getattr(self, k)):
                col.prop(self, k)


class SURFCORE_OT_soft_mod_type(bpy.types.Operator):
    """Type how far the active CVs go: x y z from their original position, r x y z from the present one"""
    bl_idname = "surfcore.soft_mod_type"
    bl_label = "Enter Amounts"
    bl_options = {'INTERNAL'}
    text: StringProperty(name="x y z", description="x y z (absolute) or r x y z (relative)", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        s = ACTIVE["session"]
        nuv = s is not None and s.st.mode == "NUV"
        return context.window_manager.invoke_props_dialog(self, title=f"Enter MOVE amounts ({'normal, u, v' if nuv else 'x, y, z'}) (r = relative)")

    def draw(self, context):
        from .prompts import draw_typed
        draw_typed(self)

    def execute(self, context):
        s = ACTIVE["session"]
        if s is None:
            return {'CANCELLED'}
        try:
            s.typed(self.text)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        _follow_up(s.parts)
        _tell(context)
        return {'FINISHED'}


class SURFCORE_OT_soft_mod_control(bpy.types.Operator):
    """Soft Proportional Modification's buttons"""
    bl_idname = "surfcore.soft_mod_control"
    bl_label = "Soft Proportional Modification Control"
    bl_options = {'INTERNAL'}
    action: EnumProperty(items=[(a, a.title(), "") for a in ("ACCEPT", "CLEAR", "GROW", "REVISE", "DISCARD", "PREVIEW")])

    def execute(self, context):
        s = ACTIVE["session"]
        if s is None:
            return {'CANCELLED'}
        s.act(self.action)
        _tell(context)
        return {'FINISHED'}


def draw_settings(layout, st, picks=True):
    """The option box; what the falloff type or the method does not use is left out."""
    L = layout.box()
    L.prop(st, "mode")
    L = layout.box()
    L.label(text="Falloff")
    L.prop(st, "falloff_type")
    for k in ("exponent",) if st.falloff_type == "EXPONENTIAL" else ("start", "end"):
        L.prop(st, k)
    L.prop(st, "method")
    if st.method == "DIFFUSION":
        L.prop(st, "max_iterations")
        L.prop(st, "edge_weighted")
    L.prop(st, "auto_minimum")
    if not st.auto_minimum:
        L.prop(st, "minimum_weight")
    if picks:
        L = layout.box()
        L.label(text="Selection")
        L.prop(st, "pick_method")
        if st.pick_method == "BOX":
            L.prop(st, "pick_type")
        if st.pick_method == "PAINT":
            L.prop(st, "pick_radius")
    L = layout.box()
    L.label(text="Control Options")
    for k in SHOW_KEYS if picks else SHOW_KEYS[:1]:
        L.prop(st, k)


def draw_control(layout, context):
    """The tool's window while it runs (at the top of the sidebar, or the floating Tool Options). True when drawn."""
    if ACTIVE["op"] is None:
        return False
    draw_settings(layout, settings(context))
    s = ACTIVE["session"]
    if s is not None:
        col = layout.column(align=True)
        for label, act in reversed(s.buttons()):
            col.operator("surfcore.soft_mod_control", text=label).action = act
    return True


CLASSES = (SurfcoreSoftMod, SURFCORE_OT_soft_mod_type, SURFCORE_OT_soft_mod_control)


@bpy.app.handlers.persistent
def _on_load(*_args):
    """A file was loaded: the modal operator is gone."""
    ACTIVE.update(op=None, session=None)
    _overlay(False)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_class(prepare(SURFCORE_OT_soft_mod))
    bpy.types.Scene.surfcore_softmod = PointerProperty(type=SurfcoreSoftMod)
    if _on_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    _on_load()
    if hasattr(bpy.types.Scene, "surfcore_softmod"):
        del bpy.types.Scene.surfcore_softmod
    bpy.utils.unregister_class(SURFCORE_OT_soft_mod)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
