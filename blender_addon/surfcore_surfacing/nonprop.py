# SPDX-License-Identifier: GPL-3.0-or-later
"""View > Set Non Proportional View and Toggle Non Proportional View (Alias; measured in alias_check/NON_PROPORTIONAL_VIEW_2027.md): a box
dragged in a 3D view fills the whole view, across and up each by its own scale, so that waves of hundredths of a millimetre in a long
curve can be seen.

Blender's views know one scale only. So the stretched picture is drawn over the view: curves, curves on surface, borders and trim edges
of the visible surfaces, combs, CVs and hulls, all from the NURBS data in double precision (nonpropmath.py). Blender's own view lies
behind it. Whatever takes the mouse there goes through viewmath.py, which has the map of a stretched view: picking (`object_under`,
`edge_under`, `pick_cv`, boxes), snapping (`snap_to`) and the Move tool (picking.SURFCORE_OT_mouse) with exact CVs (`Exact`).

A modal operator (`surfcore.nonprop_watch`) takes the events over a stretched view, one per window; other tools take the view for covered
(`prompts.covered`), so that no click reaches the view behind it.

Not as Alias: the box is the default (user request 2026-12-28; Alias' option Non Proportional Scaling Box is off); wheel and Shift+Alt+right
zoom both directions together and keep the scaling (Alias' dolly is the non proportional drag there); a perspective view is shown without
its perspective. Surfcore's own: Shift+Alt+left draws a further box (a view with two scales is not tumbled), Backspace goes one step
back, Esc leaves for the view as it was before."""
import json
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.app.handlers import persistent

from . import nonpropmath as nm
from . import viewmath
from .tips import tip

LEAST_MM = 1e-6                 # a pixel is never smaller than this
TRIM_MM = 1e-7                  # how exactly a trim edge's line on the surface is worked out
CLICK_PX = 4                    # a box smaller than this is a click: nothing happens (Alias)
ZOOM_PER_PX = 0.005             # Shift+Alt+right, pixels upwards: closer
WHEEL = 1.2
LOOK_AT = 1.25                  # Look At: the picked objects and 25 % (Alias)
STEPS_KEPT = 50
COMB_SHARE, COMB_KEPT = 0.25, (0.12, 0.5)      # Auto Scale: the longest tooth takes about this share of the view; its factor stays while it is within these
COMB_ZOOM = 1.5                 # ... and is chosen anew when a scale of the view has changed by more than this
COMB_NAMES = {"CURVATURE": "combs", "RADIUS": "radius combs", "NORMAL": "normal combs", "TORSION": "torsion combs", "SURFACE": "surface combs"}
COMB_MM = 1e-6                  # how exactly the line through the tips of a comb is worked out (or 1 / 100 000 of its longest tooth)
ORANGE, YELLOW = (1.0, 0.45, 0.1, 0.9), (1.0, 0.85, 0.1, 1.0)
HINTS = "Wheel, Shift+Alt+right: zoom    Shift+Alt+middle: pan    Shift+Alt+left: further box    Backspace: one step back    Esc: end"
MOVE_TOOL = "surfcore.move_tool"
PICKING = {"surfcore.pick_tool", "surfcore.rotate_tool", "surfcore.scale_tool", "surfcore.scale_np_tool"}
# keys that go on to Blender over a stretched view: none of them asks where the mouse is in the view behind it
KEYS = {'TAB', 'RET', 'NUMPAD_ENTER', 'SPACE', 'H', 'X', 'DEL', 'N', 'T', 'A', 'U', 'LEFT_SHIFT', 'RIGHT_SHIFT', 'LEFT_CTRL', 'RIGHT_CTRL',
        'LEFT_ALT', 'RIGHT_ALT', 'OSKEY', *(f"F{i}" for i in range(1, 13))}
CTRL_KEYS = {'Z', 'Y', 'S', 'C', 'V', 'O', 'N', 'I'}
ALT_KEYS = {'C', 'O'}                                       # (Controls ON / OFF)
MOUSE = {'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE'}


class Pane:
    """One stretched view: its maps (the last one is shown, the others are the steps before it) and what was drawn of it last."""

    def __init__(self, area, region):
        self.region, self.space = region.as_pointer(), area.spaces.active.as_pointer()
        self.maps, self.size, self.drawn = [], (region.width, region.height), None
        self.combs = {}                                     # (Auto Scale: {kind of comb: (its factor here, the scales it was chosen for)})

    @property
    def map(self):
        return self.maps[-1]

    def show(self, m, step=False):
        """Another map; step: Backspace takes it back."""
        if step or not self.maps:
            self.maps.append(m)
            del self.maps[:-STEPS_KEPT]
        else:
            self.maps[-1] = m
        viewmath._maps[self.region] = m


_panes = {}                     # region pointer -> Pane
_last = {}                      # region pointer -> what it was left with (Toggle)
_handle = [None]
_band = {"region": 0, "a": None, "b": None}         # the box being dragged
_setting = [None]               # the Set Non Proportional View that waits for a drag
_said = set()


def scene_mm():
    from .units import mm_per_unit
    return mm_per_unit(bpy.context.scene)


def least():
    return LEAST_MM / scene_mm()


# --------------------------------------------------------------------------- the lines of the objects

def part_of(crv, a, b):
    """The part a .. b of a curve, exactly (the core splits at a share of the curve's range)."""
    from . import sc
    lo, hi = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
    if b < hi:
        crv = sc.curve_split(crv, float((b - lo) / (hi - lo)))[0]
    return sc.curve_split(crv, float((a - lo) / (min(b, hi) - lo)))[1] if a > lo else crv


class Shape:
    """The lines of one object: a table of Bezier spans whose numbers are places in `names` (the edge; "" for a curve; a colour for a
    locator's), its CVs."""

    def __init__(self, ob, sig):
        from . import is_curve, is_surface
        self.name, self.uid, self.sig = ob.name, ob.session_uid, sig
        self.kind = "SURFACE" if is_surface(ob) else "CURVE" if is_curve(ob) else "LINES"
        self.names, self.table, self.cvs, self.hull, self.trims, self.dots, self.crvs = [], {}, None, None, None, [], []
        self.paths, self.inner, self.loops, self.isos = [], (), [], None
        self.ob, self.open = ob, False                      # (ob: set again by `shapes`; open: a surface whose lines nobody asked for yet, `fill`)
        self.comb, self.plot = None, None                   # (a Curve Curvature locator; plot: what it shows, with Auto Scale)
        P = {"SURFACE": self._surface, "CURVE": self._curve, "LINES": self._lines}[self.kind](ob)
        self.box = (P.min(axis=0), P.max(axis=0)) if len(P) else None

    def _surface(self, ob):
        from . import SURF_KEY, _mat, cage_array, controls_on, hull_edges
        M = _mat(ob)
        P = cage_array(ob) @ M[:3, :3].T + M[:3, 3]         # (as to_world)
        self.made, self._S, self.open = (ob[SURF_KEY], P), None, True
        if controls_on(ob):
            self.cvs, self.hull = P, np.array(hull_edges(self.S[4], self.S[5]), dtype=np.int64).reshape(-1, 2)
        return P

    @property
    def S(self):
        """The surface in world space, as surface_tuple gives it; put together when it is asked for first (most never are in a large model)."""
        if self._S is None:
            d, P = json.loads(self.made[0]), self.made[1]
            self._S = (d["du"], d["dv"], d["ku"], d["kv"], d["nu"], d["nv"], [tuple(q) for q in P], d.get("w"))
        return self._S

    def edges(self):
        """A surface's edges and which isoparms it shows; returns the curves of the edges when nothing is trimmed (their table: `fill`)."""
        from .edges import EDGES, edge_curve
        from .importing import TRIM_KEY
        from .isoparms import iso_values, precision_of, shown
        S, ob = self.S, self.ob
        self.inner = [("UV"[c], x) for c in range(2) if shown(ob)[c] for x, kind in iso_values(S[2 + c], S[c], precision_of(ob), True) if kind != "edge"]
        if TRIM_KEY in ob:
            from .trimedge import loops_of, stretches
            cut, self.loops = stretches(ob, S), loops_of(ob)
            if cut:
                self.trims, self.names = [(e, list(uv)) for e, uv in cut], [e for e, _uv in cut]
        if self.trims is not None:
            return []
        self.names = list(EDGES)
        return [edge_curve(S, e) for e in EDGES]

    def _curve(self, ob):
        from . import controls_on, curve_segments_world
        self.crvs = [c for c in curve_segments_world(ob) if len(c[1]) >= 2]
        self.names, self.table = [""] * len(self.crvs), nm.beziers(self.crvs)
        if ob.type == 'MESH' and controls_on(ob) and self.crvs:
            self.cvs = np.array(self.crvs[0][2], dtype=np.float64)
            i = np.arange(len(self.cvs))
            self.hull = np.stack([i[:-1], i[1:]], axis=1)
        return np.array([p for c in self.crvs for p in c[2]], dtype=np.float64).reshape(-1, 3)

    def _lines(self, ob):
        d = json.loads(ob["sc_locator"])
        sets = [(d.get("seg_color", (0.35, 0.75, 1.0)), d.get("segs", ())), *d.get("seg_sets", ())]
        sets = [((*c, 0.9), np.array(s, dtype=np.float64).reshape(-1, 2, 3)) for c, s in sets if len(s)]
        if not sets:
            return np.zeros((0, 3))
        self.names = [c for c, _s in sets]
        P = np.concatenate([s for _c, s in sets])
        self.comb = self._comb(d, sets) if d.get("kind") == "CURVATURE" else None
        if self.comb is None:
            self.table = nm.straight(P[:, 0], P[:, 1], np.repeat(np.arange(len(sets)), [len(s) for _c, s in sets]))
        elif d["live"]["opts"].get("auto", True):
            self.plot = d["live"]["opts"].get("plot") or "CURVATURE"
        return P.reshape(-1, 3)

    @staticmethod
    def _comb(d, sets):
        """A Curve Curvature locator as a Comb; sets: [(colour, its lines (n, 2, 3))]. The line through the tips comes from the curve itself
        (straight pieces from tooth to tooth would look like corners); Radius, Unit Normal, Torsion, a cutoff and Surface Relative stay as
        the normal view has them, straight from tooth to tooth."""
        from . import sc
        from .curveedit import world
        live = d.get("live") or {}
        o, scale, ob = live.get("opts", {}), d.get("value", {}).get("scale_mm2"), bpy.data.objects.get((live.get("inputs") or [""])[0])
        if ob is None or not o:
            return None
        n = max(1, int(o.get("samples", 20))) if o.get("show", "COMB_OUTLINE") != "COMB" else 0
        crv = world(ob)
        a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
        t = (o.get("start", 0.0), o.get("end", 1.0)) if o.get("modify_range", True) else (0.0, 1.0)
        pieces, spans, still = [], [], np.zeros
        for i, (_c, L) in enumerate(sets):
            if n and i == len(sets) - 1:                    # (the last set begins with the line through the tips)
                F = np.array([sc.curve_eval(crv, a + (b - a) * float(x), 0)[0] for x in np.linspace(*t, n + 1)], dtype=np.float64)
                if (o.get("plot") or o.get("display", "CURVATURE")) == "CURVATURE" and not o.get("cutoff_on") and scale and not (
                        o.get("surface_relative") and "sc_cos" in ob):
                    part = nm.beziers([part_of(crv, a + (b - a) * min(t), a + (b - a) * max(t))])
                    more, spans = nm.tips_of({k: (N, own + i) for k, (N, own) in part.items()},
                                             (-1.0 if o.get("invert") else 1.0) * scale / scene_mm() ** 2, COMB_MM / scene_mm())
                    pieces += more
                else:
                    pieces.append((F[:-1], L[:n, 0] - F[:-1], F[1:], L[:n, 1] - F[1:], np.full(n, i)))
                L = L[n:]
            pieces.append((L[:, 0], still((len(L), 3)), L[:, 0], L[:, 1] - L[:, 0], np.full(len(L), i)))
        return nm.Comb(pieces, spans)

    def isoparms(self):
        """The table of its isoparms (the span lines and what Patch Precision adds), cut at the trims."""
        if self.isos is None:
            from .curveedit import isoparm_curve
            self.lines()
            out, cs, xs = [], ["UV".index(c) for c, _x in self.inner], [x for _c, x in self.inner]
            met = [nm.crossings(p, cs, xs) for p in self.paths] if self.inner else []
            for j, (const, x) in enumerate(self.inner):
                c, crv = "UV".index(const), isoparm_curve(self.S, const, x)
                a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
                if not self.loops:
                    out.append(crv)
                    continue
                at = np.unique(np.concatenate([[a, b]] + [np.clip(at[n == j], a, b) for n, at in met]))
                mid = (at[1:] + at[:-1]) / 2
                q = np.stack([np.full(len(mid), x), mid][::1 - 2 * c], axis=1)
                out += [part_of(crv, at[i], at[i + 1]) for i in np.nonzero(nm.inside(self.loops, q))[0] if at[i + 1] - at[i] > 1e-9 * (b - a)]
            self.isos = {key: (N, np.zeros(len(own), dtype=np.int64)) for key, (N, own) in nm.beziers(out).items()}
        return self.isos

    def lines(self):
        """The table; edges are worked out when they are asked for first."""
        fill([self])
        if self.trims is None or self.table:
            return self.table
        from . import sc
        from .edges import EDGES, edge_curve
        from .trimedge import _line_of
        S, tol, packs = self.S, TRIM_MM / scene_mm(), []

        def ev(uv):
            return np.array(sc.surface_eval(S, [(float(a), float(b)) for a, b in uv])[0], dtype=np.float64).reshape(-1, 3)
        for i, (e, uv) in enumerate(self.trims):
            if e in EDGES:                                  # (a natural edge that the trims leave whole: exact)
                self.paths.append(nm.Path(uv, uv, straight=True))
                packs.append((nm.beziers([edge_curve(S, e)]), i))
                continue
            path = nm.Path(uv, ev(uv), straight=_line_of(S, uv) is not None)
            if not path.pieces:
                continue
            self.paths.append(path)
            N = nm.through(ev, path, tol)
            packs.append(({(nm.FIT_DEG, False): (N, np.zeros(len(N), dtype=np.int64))}, i))
            P = ev(path.A)
            self.dots.append((P, ev(path(np.arange(path.pieces), np.full(path.pieces, 0.5))) - (P[1:] + P[:-1]) / 2))
        self.table = nm.joined(packs)
        return self.table

    def points(self):
        """Points along all its lines, for its size (Look At)."""
        P = [np.zeros((0, 3))]
        for (d, _r), (N, _own) in self.lines().items():
            X = nm._bernstein(d, np.linspace(0.0, 1.0, 17)) @ N
            P.append((X[..., :3] / X[..., 3:]).reshape(-1, 3))
        return np.concatenate(P)


BAD = ValueError, IndexError, KeyError, TypeError, AttributeError       # nothing this view can draw


def fill(got):
    """The edges of the surfaces that nobody asked for yet, all in one go (a scaled view of a large model needs only those that stand in it, and
    numpy takes one long table in a quarter of the time of many short ones)."""
    todo = []
    for s in got:
        if s.open:
            s.open = False
            try:
                todo.append((s, s.edges()))
            except BAD:
                s.names, s.table, s.trims, s.cvs, s.inner = [], {}, None, None, ()
    todo = [(s, crvs) for s, crvs in todo if crvs]
    if not todo:
        return
    try:
        tables = nm.beziers_of([crvs for _s, crvs in todo])
    except BAD:                                             # one of them cannot be drawn: each by itself
        tables = []
        for s, crvs in todo:
            try:
                tables.append(nm.beziers(crvs))
            except BAD:
                s.names, s.cvs = [], None
                tables.append({})
    for (s, _crvs), table in zip(todo, tables):
        s.table = table


_store = {"shapes": {}, "dirty": set(), "all": True, "tick": 0, "bad": set(), "combs": {}}


def mark(depsgraph=None):
    """What changed is looked at again before the next drawing (without a depsgraph: everything)."""
    _store["tick"] += 1
    if depsgraph is None:
        _store["all"] = True
        return
    for u in depsgraph.updates:
        ob = getattr(u.id, "original", u.id)
        if isinstance(ob, bpy.types.Object):
            _store["dirty"].add(ob.session_uid)
            if ob.parent is not None:                       # (a display: its surface)
                _store["dirty"].add(ob.parent.session_uid)


def _on_update(_scene, depsgraph=None):
    if _panes:
        mark(depsgraph)


def signature(ob):
    """What a Shape is made from, as one value (None: not known, so it is made again)."""
    from . import SURF_KEY, cage_array, controls_on
    from .curves import CURVE_KEY
    from .importing import TRIM_KEY
    if "sc_locator" in ob:
        return ob["sc_locator"]
    if ob.type != 'MESH':
        return None
    return (ob.name, tuple(x for r in ob.matrix_world for x in r), hash(cage_array(ob).tobytes()),
            hash(str(ob.get(SURF_KEY) or ob.get(CURVE_KEY))), hash(str(ob.get(TRIM_KEY, ""))), controls_on(ob))


def _shown(space):
    """The visible objects with lines, in the order of the view layer."""
    from . import is_curve, is_surface
    out = []
    for ob in bpy.context.view_layer.objects.values():
        if ob is None or "sc_display" in ob or "sc_symm_of" in ob or not (ob.visible_get() if space is None else ob.visible_get(viewport=space)):
            continue
        if is_surface(ob) or is_curve(ob) or '"CURVATURE"' in str(ob.get("sc_locator", "")):
            out.append(ob)
    return out


def shapes(space):
    """The Shapes of the visible objects, made again where something changed."""
    st, got, seen = _store["shapes"], [], set()
    look = _store["all"], _store["dirty"]
    for ob in _shown(space):
        uid = ob.session_uid
        seen.add(uid)
        s = st.get(uid)
        if look[0] or uid in look[1] or s is None and uid not in _store["bad"]:
            sig = signature(ob)
            if s is None or sig is None or s.sig != sig:
                _store["bad"].discard(uid)
                try:
                    s = st[uid] = Shape(ob, sig)
                except BAD:
                    st.pop(uid, None)
                    s = None
                    _store["bad"].add(uid)
        if s is not None:
            s.ob = ob                                       # (after an undo it is another one)
            got.append(s)
    for uid in [u for u in st if u not in seen and (look[0] or u in look[1])]:      # (hidden here, perhaps shown elsewhere: made again there)
        del st[uid]
    _store["all"] = False
    _store["dirty"].clear()
    return got


def _comb_options():
    s = bpy.context.scene
    return tuple(getattr(s, "surfcore_" + k, None) for k in ("combs", "comb_dir", "comb_count", "comb_samples", "comb_scale"))


def combs(shown):
    """[(Shape, Comb, table of the feet)] of the curvature combs that are switched on, of the objects that have them in the normal view
    (draw_combs): the teeth and the line through their tips; the isoparms on which those of the surfaces stand."""
    from . import BLEND_KEY, sc
    from .curveedit import isoparm_curve
    on, way, count, samples, scale = _comb_options()
    if not on:
        _store["combs"] = {}
        return []
    names = {s.name for s in shown if s.kind == "SURFACE"}
    for s in shown:
        ob = bpy.data.objects.get(s.name) if s.kind == "CURVE" else None
        if ob is not None and BLEND_KEY in ob:
            link = json.loads(ob[BLEND_KEY])
            names |= {s.name, link["a"], link["b"]}
    keep = {}
    for s in shown:
        if s.name not in names:
            continue
        key = (s.uid, way, count, samples, scale)
        had = _store["combs"].get(key)
        if had is None or had[0] is not s:
            teeth, crvs = [np.zeros((0, 2, 3))], s.crvs
            try:
                if s.kind == "SURFACE":                     # (Samples at its default: 48 on surfaces, as in the normal view)
                    dirs, crvs = {"V": "v", "U": "u", "BOTH": "uv"}[way], []
                    for d in dirs:
                        c = "vu".index(d)                   # (along v: isoparms of constant u)
                        a, b = float(s.S[2 + c][s.S[c]]), float(s.S[2 + c][-s.S[c] - 1])
                        teeth += [np.array(r, dtype=np.float64) for r in sc.iso_combs(s.S, d, count, samples if samples != 40 else 48, scale)]
                        crvs += [isoparm_curve(s.S, "UV"[c], a + (b - a) * (i / (count - 1) if count > 1 else 0.5)) for i in range(count)]
                else:
                    teeth += [np.array(sc.curvature_comb(c, samples, scale), dtype=np.float64) for c in crvs]
            except ValueError:
                crvs = []
            base, T = nm.beziers(crvs), np.concatenate(teeth)
            out = T[:, 1] - T[:, 0]
            out[np.linalg.norm(out, axis=1) * float(np.linalg.norm(s.box[1] - s.box[0])) < nm.STRAIGHT * scale] = 0.0       # (number noise)
            more, spans = nm.tips_of(base, scale, COMB_MM / scene_mm())
            base = {deg: (N, np.zeros(len(own), dtype=np.int64)) for deg, (N, own) in base.items()} if s.kind == "SURFACE" else base
            own = np.zeros(len(T), dtype=np.int64)          # (one line for all, for the chords)
            had = (s, nm.Comb([(T[:, 0], 0.0 * out, T[:, 0], out, own)] + [(*x[:4], 0 * x[4]) for x in more], [(P, D, 0 * o) for P, D, o in spans]),
                   base if s.kind == "SURFACE" else {})
        keep[key] = had
    _store["combs"] = keep
    return list(keep.values())


def _dragging():
    """Whether something is being moved with the mouse, in any view."""
    return any(op.bl_idname == "SURFCORE_OT_mouse" or op.bl_idname.startswith("TRANSFORM_OT_") for w in bpy.context.window_manager.windows for op in w.modal_operators)


def _comb_factors(pane, shown, got, held):
    """{kind: factor} for the combs with Auto Scale, whose length fits the picture here: the longest tooth that stands in it takes about a
    quarter of the view's width or height, by one factor for all combs of a kind, in steps of 1, 2, 5. It stays while the longest tooth
    keeps to COMB_KEPT and the view's scales to COMB_ZOOM, and during a drag. The switch Curvature combs has no Auto Scale: there it is Comb scale left at its default."""
    kinds = {}
    for s in shown:
        if s.plot is not None:
            kinds.setdefault(s.plot, []).append(s.comb)
    if got and bpy.context.scene.surfcore_comb_scale == bpy.types.Scene.bl_rna.properties["surfcore_comb_scale"].default:
        kinds["SURFACE"] = [h[1] for h in got]
    m, size, out = pane.map, np.array(pane.size, dtype=np.float64), {}
    for kind, L in kinds.items():
        P, D = (np.concatenate(x) for x in zip(*(c.teeth() for c in L)))
        px = m.pixels(P)
        here = ((px >= 0.0) & (px <= size)).all(axis=1)
        w = np.abs((D[here] if here.any() else D) @ m.axes[:2].T / (m.sx, m.sy) / size)
        share, (f, sx, sy) = float(w.max()) if len(w) else 0.0, pane.combs.get(kind, (None, m.sx, m.sy))
        other = max(m.sx / sx, sx / m.sx, m.sy / sy, sy / m.sy) > COMB_ZOOM
        if share > 0.0 and (f is None or not held and (other or not COMB_KEPT[0] <= f * share <= COMB_KEPT[1])):
            f = nm.step(COMB_SHARE / share)
            pane.combs[kind] = f, m.sx, m.sy
        out[kind] = 1.0 if f is None else f
    return out


class Chords:
    """The chords A .. B (pixels) of the tables of several Shapes in one view, `own` the numbers of their lines through all of them; what the
    chords `old` of the same view have already is taken from there."""

    def __init__(self, m, size, parts, old=None):
        """parts: [(Shape, its table, how many lines it has)]."""
        self.start, n, new = {}, 0, []
        move = np.full(old.count if old is not None else 0, -1, dtype=np.int64)
        for s, table, count in parts:
            self.start[s] = n
            if old is not None and s in old.start:
                move[old.start[s]:old.start[s] + count] = np.arange(n, n + count)
            else:
                new.append((table, n))
            n += count
        self.count = n
        self.A, self.B, self.own = nm.lines_in_view(m, nm.joined(new), size)
        if (move >= 0).any():
            own = move[old.own]
            on = own >= 0
            if on.all() and not len(self.A):
                self.A, self.B, self.own = old.A, old.B, own
            else:
                self.A, self.B, self.own = (np.concatenate(x) for x in ((self.A, old.A[on]), (self.B, old.B[on]), (self.own, own[on])))


class Picture:
    """The lines of a view in pixels: chords A .. B, `own` their places in `lines` [(Shape, edge)]. old: the picture before of the same view,
    of which only what changed is worked out again."""

    def __init__(self, pane, shown, old=None):
        m, size = pane.map, pane.size
        self.map, self.shapes, self.options, self.size = m, shown, _comb_options(), size
        same = old is not None and old.map is m and old.size == size
        got, self.held = combs(shown), _dragging()
        self.factors = _comb_factors(pane, shown, got, self.held)
        even = same and old.factors == self.factors
        had = {s: x for s, x in old.each.items() if even or s.plot is None} if same else {}
        new = [s for s in shown if s not in had]
        see = self._in_view(new)
        fill([s for s in new if s in see])
        self.each = {s: had[s] if s in had else self._one(s, s in see) for s in shown}
        here = [s for s in shown if self.each[s] is not None]
        drawn = [s for s in here if s.kind != "LINES"]
        self.lines = [(s, e) for s in drawn for e in s.names]
        self.chords = Chords(m, size, [(s, s.lines(), len(s.names)) for s in drawn], old.chords if same else None)
        self.A, self.B, self.own = self.chords.A, self.chords.B, self.chords.own
        self.loose = [x for s in here for x in self.each[s][0]]
        self.cvs = [self.each[s][2] for s in here if self.each[s][2] is not None]
        f, alike = self.factors.get("SURFACE", 1.0), same and old.options == self.options
        kept = old._combs if alike and even else None
        self._combs = Chords(m, size, [(h[0], h[1].at(f) if kept is None or h[0] not in kept.start else {}, 1) for h in got], kept)
        self._feet = Chords(m, size, [(h[0], h[2], 1) for h in got], old._feet if alike else None)
        self.combs, self.feet = (self._combs.A, self._combs.B), (self._feet.A, self._feet.B)
        self.here, self.iso = [s for s in here if s.kind == "SURFACE"], old.iso if same else (None, None)
        self._table = None
        D = np.concatenate([np.zeros((0, 2))] + [self.each[s][1] for s in here])
        self.dots = D[((D >= 0) & (D <= size)).all(axis=1)]

    def _in_view(self, got):
        """Those of the Shapes whose box of the CVs comes into the view."""
        got = [s for s in got if s.box is not None]
        if not got:
            return set()
        B = np.array([s.box for s in got], dtype=np.float64)                    # (n, 2, 3)
        C = np.stack([np.stack([B[:, k >> j & 1, j] for j in range(3)], axis=1) for k in range(8)], axis=1)
        p = self.map.pixels(C.reshape(-1, 3)).reshape(len(got), 8, 2)
        on = (p.max(axis=1) >= -nm.EDGE).all(axis=1) & (p.min(axis=1) <= np.array(self.size) + nm.EDGE).all(axis=1)
        return {s for s, x in zip(got, on) if x}

    def _one(self, s, see):
        """(its own coloured lines, dots, (Shape, CVs, hull)) of one Shape; None when it is not in the view (see)."""
        m, size = self.map, self.size
        if s.comb is None and not see:
            return None
        if s.kind == "LINES":
            A, B, own = nm.lines_in_view(m, s.lines() if s.comb is None else s.comb.at(self.factors.get(s.plot, 1.0)), size)
            return [(A[own == i], B[own == i], c) for i, c in enumerate(s.names)], np.zeros((0, 2)), None
        s.lines()
        dots = [np.zeros((0, 2))]
        for P, off in s.dots:                               # the chords between a trim's stored points would show: they are marked
            if np.hypot(*(off @ m.axes[:2].T / (m.sx, m.sy)).T).max() > nm.FLAT:
                dots.append(m.pixels(P))
        cvs = None
        if s.cvs is not None:
            ln = nm.lines_in_view(m, nm.straight(s.cvs[s.hull[:, 0]], s.cvs[s.hull[:, 1]], np.arange(len(s.hull))), size)
            cvs = s, m.pixels(s.cvs), ln[0], ln[1]
        return [], np.concatenate(dots), cvs

    @property
    def table(self):
        """The spans of all its lines, numbered as `lines`."""
        if self._table is None:
            self._table = nm.joined([(s.lines(), n) for s, n in self.chords.start.items()])
        return self._table

    def isoparms(self, names):
        """The isoparms (A, B) of the surfaces with these names and of those whose CVs are shown."""
        want = [s for s in self.here if s.name in names or s.cvs is not None]
        if self.iso[0] != want:
            self.iso = want, Chords(self.map, self.size, [(s, s.isoparms(), 1) for s in want], self.iso[1])
        return self.iso[1].A, self.iso[1].B


def _space_of(pane):
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D' and area.spaces.active.as_pointer() == pane.space:
                return area.spaces.active
    return None


def picture(pane):
    """The pane's Picture as things are now."""
    p = pane.drawn
    if p is None or p.map is not pane.map or p.size != pane.size or pane.tick != _store["tick"] or _store["all"] or p.options != _comb_options() or p.held and not _dragging():
        got = shapes(_space_of(pane))
        if p is None or p.map is not pane.map or p.size != pane.size or p.options != _comb_options() or p.shapes != got or p.held and not _dragging():
            p = pane.drawn = Picture(pane, got, p)
        pane.tick = _store["tick"]
    return p


# --------------------------------------------------------------------------- drawing

def _colours(space):
    """(background, lines, picked lines): the view's own background."""
    g = bpy.context.preferences.themes[0].view_3d.space.gradients
    ground = tuple(g.high_gradient)[:3] if g.background_type == 'SINGLE_COLOR' else tuple((a + b) / 2 for a, b in zip(g.high_gradient, g.gradient))
    sh = getattr(space, "shading", None)
    if sh is not None and sh.type in {'SOLID', 'WIREFRAME'}:
        if sh.background_type == 'VIEWPORT':
            ground = tuple(sh.background_color)
        elif sh.background_type == 'WORLD' and bpy.context.scene.world is not None:
            ground = tuple(bpy.context.scene.world.color)
    if 0.3 * ground[0] + 0.6 * ground[1] + 0.1 * ground[2] > 0.45:
        return (*ground, 1.0), (0.35, 0.36, 0.40, 1.0), (0.0, 0.0, 0.0, 1.0)
    return (*ground, 1.0), (0.55, 0.60, 0.66, 1.0), (1.0, 1.0, 1.0, 1.0)


def _picked():
    """(names of the picked objects, picked edges)."""
    from .edges import picked
    ctx = bpy.context
    obs = ctx.objects_in_mode if ctx.mode == 'EDIT_MESH' else ctx.view_layer.objects.selected
    return frozenset(o.name for o in obs), frozenset(picked(ctx.scene))


def _strokes(shader, A, B, colour, width, joined=False):
    """Lines A .. B; joined: the chords of curves, drawn half a pixel longer so that no notch is seen where two meet."""
    from gpu_extras.batch import batch_for_shader
    if not len(A):
        return
    if joined:
        D = B - A
        D *= 0.5 / np.maximum(np.hypot(D[:, 0], D[:, 1]), 1e-9)[:, None]
        A, B = A - D, B + D
    P = np.zeros((2 * len(A), 3), dtype=np.float32)
    P[::2, :2], P[1::2, :2] = A, B
    shader.uniform_float("color", colour)
    shader.uniform_float("lineWidth", width)
    batch_for_shader(shader, 'LINES', {"pos": P}).draw(shader)


def _boxes(P, r, colour):
    """Filled squares of half the width r round the points P."""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 2)
    if len(P):
        _fill(P - r, P + r, colour)


def _fill(lo, hi, colour):
    import gpu
    from gpu_extras.batch import batch_for_shader
    lo, hi = np.asarray(lo, dtype=np.float32).reshape(-1, 2), np.asarray(hi, dtype=np.float32).reshape(-1, 2)
    P = np.zeros((len(lo), 6, 3), dtype=np.float32)
    for k, (i, j) in enumerate(((0, 0), (1, 0), (1, 1), (0, 0), (1, 1), (0, 1))):
        P[:, k, 0], P[:, k, 1] = (lo, hi)[i][:, 0], (lo, hi)[j][:, 1]
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    sh.uniform_float("color", colour)
    batch_for_shader(sh, 'TRIS', {"pos": P.reshape(-1, 3)}).draw(sh)


def _cv_marks(P, first):
    """The strokes of a curve's CVs as the normal view has them: a square for the first, a U for the second, crosses for the others;
    first: the number of the first one of P."""
    r, out = 4.0, []
    for i, (x, y) in enumerate(P):
        k = first[i]
        if k == 0:
            q = [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]
            out += [q[0], q[1], q[1], q[2], q[2], q[3], q[3], q[0]]
        elif k == 1:
            out += [(x - r, y + r), (x - r, y - r * 0.4), (x - r, y - r * 0.4), (x, y - r), (x, y - r), (x + r, y - r * 0.4), (x + r, y - r * 0.4),
                    (x + r, y + r)]
        else:
            out += [(x - r, y - r), (x + r, y + r), (x - r, y + r), (x + r, y - r)]
    return np.array(out, dtype=np.float64).reshape(-1, 2)


def cv_states(ob):
    """(picked, hidden) of an object's CVs in Edit Mode as arrays, else None."""
    import bmesh
    if ob is None or ob.type != 'MESH' or ob.mode != 'EDIT':
        return None
    bm = bmesh.from_edit_mesh(ob.data)
    return np.array([v.select for v in bm.verts], dtype=bool), np.array([v.hide for v in bm.verts], dtype=bool)


def _write(text, x, y, size, colour):
    import blf
    import gpu
    blf.size(0, size)
    blf.color(0, *colour)
    blf.position(0, x, y, 0)
    blf.draw(0, text)
    gpu.state.blend_set('ALPHA')
    return blf.dimensions(0, text)[0]


def _draw():
    region = bpy.context.region
    ptr = region.as_pointer()
    pane = _panes.get(ptr)
    try:
        if pane is not None:
            _draw_pane(pane, bpy.context.area, region)
        if _band["region"] == ptr and _band["b"] is not None:
            _draw_band()
    except ReferenceError:
        mark()
    except Exception as e:                      # noqa: BLE001  (a drawing that fails says so once, not at every redraw)
        if repr(e) not in _said:
            _said.add(repr(e))
            import traceback
            traceback.print_exc()


def _draw_band():
    import gpu
    lo, hi = np.minimum(_band["a"], _band["b"]).astype(float), np.maximum(_band["a"], _band["b"]).astype(float)
    gpu.state.blend_set('ALPHA')
    _fill(lo, hi, (1.0, 1.0, 1.0, 0.08))
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    q = np.array([lo, (hi[0], lo[1]), hi, (lo[0], hi[1])])
    _strokes(sh, q, np.roll(q, -1, axis=0), YELLOW, 1.5)
    gpu.state.blend_set('NONE')


def _draw_pane(pane, area, region):
    import gpu
    from .curves import HULL_COLOR, _draw_snap_mark
    if pane.size != (region.width, region.height):          # (the view was made larger or smaller: what is in its middle stays there)
        at = _middle(area, region)
        pane.maps, pane.size = [nm.Map(m.axes, m.centre, m.sx, m.sy, at) for m in pane.maps], (region.width, region.height)
        viewmath._maps[pane.region] = pane.map
    m, p = pane.map, picture(pane)
    ground, dim, bright = _colours(area.spaces.active)
    names, edges = _picked()
    ui = bpy.context.preferences.system.ui_scale
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('NONE')
    _fill((0, 0), pane.size, ground)
    gpu.state.blend_set('ALPHA')
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", pane.size)
    _strokes(sh, *p.isoparms(names), (*dim[:3], 0.5), ui, True)
    _strokes(sh, *p.feet, (*dim[:3], 0.8), ui, True)
    _strokes(sh, *p.combs, ORANGE, 1.25, True)
    for A, B, c in p.loose:
        _strokes(sh, A, B, c, 1.25, True)
    kind = np.array([2 if (s.name, e) in edges else 1 if s.name in names else 0 for s, e in p.lines] + [0], dtype=np.int64)[p.own]
    for k, colour, width in ((0, dim, 1.5), (1, bright, 2.0), (2, YELLOW, 3.0)):
        _strokes(sh, p.A[kind == k], p.B[kind == k], colour, width * ui, True)
    _boxes(p.dots, 1.5, (*bright[:3], 0.8))
    for s, px, a, b in p.cvs:
        _strokes(sh, a, b, HULL_COLOR, 1.0)
        see = np.nonzero(((px > -20) & (px < np.array(pane.size) + 20)).all(axis=1))[0]
        st, on = cv_states(bpy.data.objects.get(s.name)), see[:0]
        if st is not None and len(st[0]) == len(px):
            see = see[~st[1][see]]
            on = see[st[0][see]]
        if s.kind == "CURVE":
            q = _cv_marks(px[see], see)
            _strokes(sh, q[::2], q[1::2], HULL_COLOR, 1.5)
        else:
            _boxes(px[see], 2.5, HULL_COLOR)
        _boxes(px[on], 4.0, YELLOW)
    _draw_snap_mark(region, region.data)
    gpu.state.blend_set('ALPHA')
    # the scaling, and a scale bar for each direction
    from .histgraph import free_part
    x0, y0, w, h = free_part(area, region)
    mm, small = scene_mm(), 11 * ui
    veil = (*ground[:3], 0.7)                               # (the text stays readable over lines)
    note = "    ".join(f"{COMB_NAMES.get(kind, 'combs')} x {nm.short(f)}" for kind, f in p.factors.items() if f != 1.0)
    _fill((x0 + 8 * ui, y0 + h - (52 if note else 34) * ui), (x0 + 260 * ui, y0 + h - 6 * ui), veil)
    _fill((x0 + 8 * ui, y0 + 6 * ui), (x0 + min(620 * ui, w - 8 * ui), y0 + 26 * ui), veil)
    x, y = x0 + 14 * ui, y0 + h - 26 * ui
    x += _write(nm.ratio_text(m.ratio()), x, y, 18 * ui, bright) + 10 * ui
    _write("horizontal : vertical", x, y, small, dim)
    if note:
        _write(note, x0 + 14 * ui, y0 + h - 46 * ui, small, bright)
    o = np.array([x0 + 60 * ui, y0 + 44 * ui])
    for d, per, most in ((0, m.sx * mm, 0.2 * w), (1, m.sy * mm, 0.35 * h)):
        v, n = nm.bar(per, max(most, 20.0))
        e, t = np.eye(2)[d], np.eye(2)[1 - d] * 4 * ui
        _strokes(sh, np.array([o, o - t, o + e * n - t]), np.array([o + e * n, o + t, o + e * n + t]), bright, 1.5 * ui)
        q = o + e * (n + 8 * ui) - (4 * ui, 4 * ui) * np.array([d, 1 - d])
        _write(f"{nm.short(v)} mm", q[0], q[1], small, bright)
    _write(HINTS, x0 + 14 * ui, y0 + 12 * ui, 10 * ui, dim)
    gpu.state.blend_set('NONE')


# --------------------------------------------------------------------------- on and off

def covers(region, _x, _y):
    """prompts.covered: other tools take a stretched view for covered."""
    return region.as_pointer() in _panes


def _views(window):
    """[(area, region)] of the 3D views of a window."""
    return [(a, r) for a in window.screen.areas if a.type == 'VIEW_3D' for r in a.regions if r.type == 'WINDOW'] if window is not None else []


def view_at(window, event):
    """(area, region) of the 3D view under the mouse, stretched or not; None over its sidebar and headers and elsewhere."""
    from .histgraph import _under_ui
    for a, r in _views(window):
        if r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height:
            return None if _under_ui(a, event) else (a, r)
    return None


def _tidy():
    """Views that are gone (closed, another layout) are forgotten."""
    alive = {r.as_pointer() for s in bpy.data.screens for a in s.areas for r in a.regions}
    for table in (_panes, _last, viewmath._maps):
        for k in [k for k in table if k not in alive]:
            del table[k]


def _hook():
    """The drawing (put last, so that it lies over what the tools draw), the handlers, the cover."""
    from . import prompts
    _unhook()
    _handle[0] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
    prompts.covered.append(covers)
    h = bpy.app.handlers
    for hs, f in ((h.depsgraph_update_post, _on_update), (h.undo_pre, _before_undo), (h.redo_pre, _before_undo), (h.undo_post, _after_undo),
                  (h.redo_post, _after_undo)):
        hs.append(f)


def _unhook():
    from . import prompts
    if _handle[0] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_handle[0], 'WINDOW')
        except ValueError:
            pass
        _handle[0] = None
    while covers in prompts.covered:
        prompts.covered.remove(covers)
    h = bpy.app.handlers
    for hs in (h.depsgraph_update_post, h.undo_pre, h.redo_pre, h.undo_post, h.redo_post):
        for f in [f for f in hs if f in (_on_update, _before_undo, _after_undo)]:
            hs.remove(f)


def _redraw():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _middle(area, region):
    """The middle of what is seen of a view (the sidebar and the headers may lie over its border), in pixels."""
    from .histgraph import free_part
    x, y, w, h = free_part(area, region)
    return x + w / 2, y + h / 2


def _place_of(rv3d):
    """The view's place, direction and zoom as Blender has them."""
    return tuple(rv3d.view_location), tuple(rv3d.view_rotation), rv3d.view_distance, rv3d.view_perspective


def plain_map(area, region, at=None):
    """Blender's view as a map, both scales the same (perspective: as large as it shows things at the point `at`, else at the point it
    turns about); the region's middle keeps its place."""
    from mathutils import Vector
    rv3d = region.data
    q = rv3d.view_rotation if rv3d.view_perspective != 'CAMERA' else rv3d.view_matrix.to_quaternion().inverted()
    at = Vector(rv3d.view_location if at is None else at)
    c = (region.width / 2, region.height / 2)
    had = viewmath._maps.pop(region.as_pointer(), None)     # (Blender's own view is asked)
    P = [np.array(viewmath.region_2d_to_location_3d(region, rv3d, p, at), dtype=np.float64) for p in (c, (c[0] + 100, c[1]))]
    if had is not None:
        viewmath._maps[region.as_pointer()] = had
    s = float(np.linalg.norm(P[1] - P[0])) / 100
    m, mid = nm.Map(nm.axes_of(q), P[0], s, s, c), _middle(area, region)
    return nm.Map(m.axes, m.place(mid), s, s, mid)


def _depth_point(area, region, a, b):
    """For the first box in a perspective view: the point in the middle of the lines seen inside it (of the picked objects, if there are
    any), None without lines there."""
    from mathutils import Vector
    rv3d, names, best = region.data, _picked()[0], {}
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    got = shapes(area.spaces.active)
    fill(got)
    for s in got:
        if s.kind == "LINES":
            continue
        for p in s.points():
            q = viewmath.location_3d_to_region_2d(region, rv3d, Vector(p))
            if q is not None and lo[0] <= q.x <= hi[0] and lo[1] <= q.y <= hi[1]:
                best.setdefault(s.name in names, []).append(p)
    got = best.get(True) or best.get(False)
    return None if not got else np.median(np.array(got), axis=0)


def pane_for(window, area, region, a=None, b=None):
    """The stretched view of a region; a new one begins as Blender's view is (its first step), with the box a, b to come."""
    from mathutils import Vector
    _tidy()
    pane = _panes.get(region.as_pointer())
    if pane is not None:
        return pane
    pane, rv3d = Pane(area, region), region.data
    if rv3d.is_perspective and a is not None:
        at = _depth_point(area, region, a, b)
        m = plain_map(area, region, at)
        c = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)          # (the box is where it was drawn, at the depth of the lines in it)
        p = viewmath.region_2d_to_location_3d(region, rv3d, c, Vector(rv3d.view_location if at is None else at))
        m = nm.Map(m.axes, p, m.sx, m.sy, c)
    else:
        m = plain_map(area, region)
    pane.start = m
    if rv3d.is_perspective:
        say("Non proportional view: shown without perspective, in the direction of the view")
    return pane


def set_box(window, area, region, a, b):
    """The box with the corners a, b (pixels of the region) fills the view."""
    from .histgraph import free_part
    pane = pane_for(window, area, region, a, b)
    m = pane.map if pane.maps else pane.start
    pane.show(m.to_rectangle(a, b, free_part(area, region), least()), True)
    _begin(window, pane)


def _begin(window, pane):
    if pane.region not in _panes or _handle[0] is None:
        _panes[pane.region] = pane
        mark()
        _hook()
    watch(window)
    _redraw()


def end(ptr=None):
    """Blender's view again, as it is behind the picture (all of them without ptr). Toggle knows what was shown."""
    where = {r.as_pointer(): r for s in bpy.data.screens for a in s.areas if a.type == 'VIEW_3D' for r in a.regions if r.type == 'WINDOW'}
    for k in [ptr] if ptr is not None else list(_panes):
        pane = _panes.pop(k, None)
        viewmath._maps.pop(k, None)
        if pane is not None and k in where:
            _last[k] = {"maps": pane.maps, "size": pane.size, "view": _place_of(where[k].data)}
    if not _panes:
        if _setting[0] is None:
            _unhook()
        _store.update(shapes={}, combs={}, dirty=set(), all=True, bad=set())
        _doubles.clear()
    _redraw()


def proportional(area, region):
    """Toggle, back (Alias): the larger stretch is taken away, the middle stays. Blender's view goes there."""
    pane, rv3d = _panes[region.as_pointer()], region.data
    m = pane.map
    end(pane.region)
    if rv3d.view_perspective != 'CAMERA':
        p = m.place((region.width / 2, region.height / 2))
        rv3d.view_distance *= max(m.sx, m.sy) / plain_map(area, region).sx
        rv3d.view_location = p
    _last[pane.region]["view"] = _place_of(rv3d)


def stretched_again(window, area, region):
    """Toggle, on: the same two scales as before; when the view was moved or zoomed since, the same ratio, the larger lengths per pixel being
    the view's."""
    last = _last[region.as_pointer()]
    pane = Pane(area, region)
    pane.maps = list(last["maps"])
    pane.size = last["size"]
    if last["view"] != _place_of(region.data):
        m, r = plain_map(area, region), pane.map.ratio()
        c = (region.width / 2, region.height / 2)
        n = nm.Map(m.axes, m.place(c), m.sx * min(1.0, r), m.sx * min(1.0, 1.0 / r), c)
        pane.maps, pane.size = [nm.Map(m.axes, n.place(m.at), n.sx, n.sy, m.at)], (region.width, region.height)
    viewmath._maps[pane.region] = pane.map
    _begin(window, pane)


def step_back(pane):
    """The view before the last box (Look At, drag); before the first one Blender's own view."""
    if len(pane.maps) > 1:
        pane.maps.pop()
        viewmath._maps[pane.region] = pane.map
        _redraw()
    else:
        end(pane.region)


def look_at(context):
    """Look At in a stretched view (Alias): the picked objects and 25 % fill it in the direction that is the tighter one, the ratio of the
    scales stays. False when it is for Blender's view."""
    from .histgraph import free_part
    area, region = context.area, context.region
    if area is None or area.type != 'VIEW_3D':
        return False
    if region is None or region.type != 'WINDOW':           # (from the palette)
        region = next((r for r in area.regions if r.as_pointer() in _panes), None)
    pane = _panes.get(region.as_pointer()) if region is not None else None
    if pane is None:
        return False
    names, P = _picked()[0], [np.zeros((0, 3))]
    if context.mode == 'EDIT_MESH':
        from . import cage_points, to_world
        for ob in context.objects_in_mode:
            st = cv_states(ob)
            Q = np.array(to_world(ob, cage_points(ob)), dtype=np.float64).reshape(-1, 3)
            if st is not None and len(st[0]) == len(Q):
                P.append(Q[st[0]])
    if not sum(map(len, P)):
        P += [s.points() for s in shapes(area.spaces.active) if s.name in names and s.kind != "LINES"]
    P = np.concatenate(P)
    if not len(P):
        return True
    m, (_x, _y, w, h) = pane.map, free_part(area, region)
    Q = P @ m.axes.T
    lo, hi = Q.min(axis=0), Q.max(axis=0)
    wide = np.maximum((hi - lo)[:2], 0.0) * LOOK_AT
    sx = max(wide[0] / w, wide[1] / h * m.ratio(), least() * max(1.0, m.ratio()))
    if not wide.any():                                      # (one point: only moved there)
        sx = m.sx
    pane.show(nm.Map(m.axes, (lo + hi) / 2 @ m.axes, sx, sx / m.ratio(), _middle(area, region)), True)
    _redraw()
    return True


@persistent
def forget(*_args):
    """Another file: all views are as Blender has them."""
    _panes.clear()
    viewmath._maps.clear()
    _last.clear()
    _band.update(region=0, a=None, b=None)
    _setting[0] = None
    _unhook()
    _store.update(shapes={}, combs={}, dirty=set(), all=True, bad=set())
    _doubles.clear()


NOTE_SECONDS = 8.0
_note = [0]


def say(text):
    """A line in the status bar for some seconds, unless a tool's prompt stands there."""
    from . import prompts
    if prompts.waiting["tool"] is not None or bpy.app.background:
        return
    _note[0] += 1
    mine = _note[0]
    prompts.set_status(bpy.context, text)

    def away():
        if _note[0] == mine and prompts.waiting["tool"] is None and _setting[0] is None:
            prompts.set_status(bpy.context, None)
    bpy.app.timers.register(away, first_interval=NOTE_SECONDS)


# --------------------------------------------------------------------------- picking and snapping in the picture

def _pane(context):
    return _panes[context.region.as_pointer()]


def _near(pane, mouse, wanted):
    """[(distance, Shape, edge)] of the lines seen, nearest to the mouse first; wanted(Shape): those asked for."""
    p = picture(pane)
    if not len(p.own):
        return []
    far = np.full(len(p.lines), np.inf)
    np.minimum.at(far, p.own, nm.nearest(p.A, p.B, mouse)[0])
    return [(float(far[i]), *p.lines[i]) for i in np.argsort(far, kind="stable").tolist() if np.isfinite(far[i]) and wanted(p.lines[i][0])]


def object_under(context, mouse, mode, radius):
    """picking.pick_object_at in a stretched view: the object with the nearest line; a curve wins over a border it lies on."""
    from .picking import matches
    ok = {}

    def wanted(s):
        if s.uid not in ok:
            ob = context.scene.objects.get(s.name)
            ok[s.uid] = ob is not None and matches(ob, mode)
        return ok[s.uid]
    near = [x for x in _near(_pane(context), mouse, wanted) if x[0] <= radius]
    if not near:
        return None
    best = next((x for x in near if x[1].kind == "CURVE" and x[0] <= near[0][0] + 1.0), near[0])
    return context.scene.objects.get(best[1].name)


def edge_under(context, mouse, radius, trims=False):
    """edges.edge_at in a stretched view."""
    near = _near(_pane(context), mouse, lambda s: s.kind == "SURFACE" and (s.trims is not None or not trims))
    return (near[0][1].name, near[0][2]) if near and near[0][0] <= radius else None


def _on(pane, mouse, name, edge=None):
    """The point nearest the mouse on the lines of an object (on one edge), or None."""
    p = picture(pane)
    got = nm.nearest_place(pane.map, p.table, [i for i, (s, e) in enumerate(p.lines) if s.name == name and edge in (None, e)], mouse)
    return None if got is None else tuple(map(float, got[2]))


def place_on(context, name, mouse, edge=None):
    """The point of a curve, a border or an edge under the mouse (surftools.note_pick_point, edges.note_place)."""
    return _on(_pane(context), mouse, name, edge)


def snap_to(context, region, mouse, alt, ctrl, exclude, spacing, lock):
    """curves._snap in a stretched view, distances in its pixels: Ctrl the nearest point seen, Ctrl+Alt the curve or border under the
    press, Alt the grid in the plane of the view."""
    pane = _panes[region.as_pointer()]
    m = pane.map
    if ctrl and not alt:
        from .curves import _snap_points
        P = np.array(_snap_points(context, exclude), dtype=np.float64).reshape(-1, 3)
        px = m.pixels(P)
        far = np.where(((px >= 0) & (px <= pane.size)).all(axis=1), np.hypot(*(px - np.array(mouse)).T), np.inf)
        if np.isfinite(far).any():
            return tuple(map(float, P[int(far.argmin())])), "point"
    if ctrl and alt and lock.get("name", "") is not None:
        from .curves import CURVE_PRESS_PX
        if "name" not in lock:
            near = _near(pane, mouse, lambda s: s.name not in exclude)
            lock["name"] = near[0][1].name if near and near[0][0] < CURVE_PRESS_PX else None
        p = None if lock["name"] is None else _on(pane, mouse, lock["name"])
        if p is not None:
            return p, "curve"
    p = m.place(mouse)
    if alt and not ctrl:
        q = m.axes @ p
        q[:2] = np.round(q[:2] / spacing) * spacing
        return tuple(map(float, q @ m.axes)), "grid"
    return tuple(map(float, p)), ""


def _unpick_cvs(context):
    import bmesh
    for o in context.objects_in_mode:
        bm = bmesh.from_edit_mesh(o.data)
        for v in bm.verts:
            v.select_set(False)
        bm.select_history.clear()
        bm.select_flush_mode()
        bmesh.update_edit_mesh(o.data, loop_triangles=False, destructive=False)


def _cvs(context, pane):
    """[(object, pixels of its CVs, which of them are not hidden)] of the objects in Edit Mode."""
    from . import cage_points, to_world
    out = []
    for ob in context.objects_in_mode:
        st = cv_states(ob)
        px = pane.map.pixels(to_world(ob, cage_points(ob))) if st is not None else ()
        if len(px) and len(px) == len(st[0]):
            out.append((ob, px, ~st[1]))
    return out


def pick_cv(context, mouse, how):
    """A click in Pick > CV: the nearest CV, within the reach a click has in Blender's own view (75 pixels)."""
    import bmesh
    from .picking import select_cvs
    if context.mode != 'EDIT_MESH':
        return {'CANCELLED'}
    best = None
    for ob, px, free in _cvs(context, _pane(context)):
        far = np.where(free, np.hypot(*(px - np.array(mouse)).T), np.inf)
        if far.min() < 75.0 * context.preferences.system.ui_scale and (best is None or far.min() < best[0]):
            best = float(far.min()), ob, int(far.argmin())
    if how == "REPLACE":
        _unpick_cvs(context)
    if best is None:
        return {'FINISHED'} if how == "REPLACE" else {'CANCELLED'}
    _far, ob, i = best
    bm = bmesh.from_edit_mesh(ob.data)
    bm.verts.ensure_lookup_table()
    state = how in ("REPLACE", "ADD") or how == "TOGGLE" and not bm.verts[i].select
    select_cvs({ob: [i]}, state)
    if state:
        bm.select_history.clear()
        bm.select_history.add(bm.verts[i])
        context.view_layer.objects.active = ob
    return {'FINISHED'}


def pick_box(context, a, b, how):
    """A box in a stretched view: the CVs in it, or the objects of which a line passes through it."""
    from .picking import apply_pick, group_members, matches, object_group, select_cvs
    pane, mode = _pane(context), context.scene.surfcore_pick_mode
    lo, hi = np.minimum(a, b).astype(float), np.maximum(a, b).astype(float)
    if context.mode == 'EDIT_MESH':
        if how == "REPLACE":
            _unpick_cvs(context)
        select_cvs({ob: np.nonzero(free & (px >= lo).all(axis=1) & (px <= hi).all(axis=1))[0].tolist() for ob, px, free in _cvs(context, pane)},
                   how != "REMOVE")
        return
    if context.mode != 'OBJECT' or mode in ("CV", "HULL", "FACE", "FACE_LOOP", "EDGE"):
        return
    p = picture(pane)
    mode, obs, seen = {"CHAIN": "SURFACES", "BSIDE": "SURFACES", "LAYER": "OBJECT"}.get(mode, mode), [], set()
    for i in np.unique(p.own[nm._cut(p.A, p.B, lo, hi)[2]]).tolist():
        ob = context.scene.objects.get(p.lines[i][0].name)
        if ob is None or ob.name in seen or not matches(ob, mode):
            continue
        g = object_group(ob) if mode == "OBJECT" else None
        for o in [ob] if g is None else [*group_members(g), ob]:
            if o.name not in seen:
                seen.add(o.name)
                obs.append(o)
    if obs or how == "REPLACE":
        apply_pick(context, obs, how)


# --------------------------------------------------------------------------- moving CVs exactly

_doubles = {}                   # session uid of an object -> {(CV, the bytes of its three 32-bit numbers): its three doubles}


def _remember(ob):
    """The exact CVs of an object, to be found again by the 32-bit numbers in its mesh (undo in Edit Mode gives back the mesh only)."""
    from . import cage_array
    P = cage_array(ob)
    t = _doubles.setdefault(ob.session_uid, {})
    if len(t) > 200000:
        t.clear()
    for i, (f, p) in enumerate(zip(P.astype(np.float32), P)):
        t[(i, f.tobytes())] = p


def _before_undo(*_args):
    if _doubles and bpy.context.mode == 'EDIT_MESH':
        for ob in bpy.context.objects_in_mode:
            if ob.session_uid in _doubles:
                _remember(ob)


def _after_undo(*_args):
    from . import CV_KEY, _mesh_points
    mark()
    if not _doubles or bpy.context.mode != 'EDIT_MESH':
        return
    for ob in bpy.context.objects_in_mode:
        t = _doubles.get(ob.session_uid)
        if t is None:
            continue
        F = _mesh_points(ob).astype(np.float32)
        P = np.array(ob.get(CV_KEY, ()), dtype=np.float64).reshape(-1, 3)
        if P.shape != F.shape:
            continue
        hit = False
        for i in np.nonzero((P.astype(np.float32) != F).any(axis=1))[0].tolist():
            p = t.get((i, F[i].tobytes()))
            if p is not None:
                P[i], hit = p, True
        if hit:
            ob[CV_KEY] = [float(c) for c in P.ravel()]
            ob.update_tag()


class Exact:
    """Picked CVs moved in double precision. A cage's mesh holds 32-bit numbers, 5000 mm from the object's origin in steps of 0.0005 mm;
    the exact place is written beside it (sc_cv, which counts as long as it rounds to the mesh's numbers: cage_array). A CV that would not
    leave its 32-bit numbers does not move at all."""

    def __init__(self, targets):
        """targets: [(object, its bmesh, its CVs)]."""
        from . import cage_array
        from .wrapcv import pairs
        self.parts, self.kept = [], False
        for ob, bm, vs in targets:
            _remember(ob)
            idx, mate = [v.index for v in vs], {}
            for a, b in pairs(ob):                          # the double of a CV of a closed curve or surface goes with it
                for i, j in zip(a.tolist(), b.tolist()):
                    mate.setdefault(i, set()).add(j)
                    mate.setdefault(j, set()).add(i)
            self.parts.append((ob, bm, idx, mate, cage_array(ob), np.linalg.inv(np.array(ob.matrix_world, dtype=np.float64)[:3, :3])))

    def world(self, k):
        """The places of the picked CVs of the k-th object."""
        from . import to_world
        ob, _bm, idx, _mate, P, _inv = self.parts[k]
        return np.array(to_world(ob, [tuple(p) for p in P[idx].tolist()]), dtype=np.float64)

    def move(self, t, weights):
        """All CVs by t (world) from where they were at the start, each by its weight."""
        import bmesh
        from . import CV_KEY
        self.kept = False
        for (ob, bm, idx, mate, P0, inv), w in zip(self.parts, weights):
            P, step = P0.copy(), inv @ np.asarray(t, dtype=np.float64)
            P[idx] = P0[idx] + step * np.asarray(w, dtype=np.float64)[:, None]
            had, todo = set(idx), list(idx)
            while todo:
                i = todo.pop()
                for j in mate.get(i, ()):
                    if j not in had:
                        had.add(j)
                        todo.append(j)
                        P[j] = P0[j] + (P[i] - P0[i])
            still = (P.astype(np.float32) == P0.astype(np.float32)).all(axis=1)
            self.kept |= bool((P[still] != P0[still]).any())
            P[still] = P0[still]
            ob[CV_KEY] = [float(c) for c in P.ravel()]
            bm.verts.ensure_lookup_table()
            for i in had:
                bm.verts[i].co = P[i]
            bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)

    def note(self):
        """For the header: a move too small for the 32-bit numbers."""
        if not self.kept:
            return ""
        step = max(float(np.spacing(np.float32(np.abs(P[idx]).max()))) for _o, _b, idx, _m, P, _i in self.parts)
        return f"   (so far from the object's origin a CV moves in steps of {nm.short(step * scene_mm())} mm)"

    def done(self):
        for part in self.parts:
            _remember(part[0])


# --------------------------------------------------------------------------- the mouse over a stretched view

def _tool(context):
    t = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
    return t.idname if t is not None else ""


def takes_key(event):
    """Whether a key goes on to Blender over a stretched view."""
    return event.type in KEYS or event.ctrl and event.type in CTRL_KEYS or event.alt and event.type in ALT_KEYS


class Watch:
    """What the events over the stretched views of a window do (the operator below hands them in)."""

    def __init__(self):
        self.drag = None

    def event(self, context, window, event):
        """True: used."""
        if self.drag is not None:
            return self._dragging(event)
        at = view_at(window, event)
        pane = _panes.get(at[1].as_pointer()) if at is not None else None
        if pane is None or event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'NONE', 'WINDOW_DEACTIVATE'} or event.type.startswith('TIMER'):
            return False
        if _setting[0] is not None and (event.type == 'ESC' or event.type in MOUSE and not (event.shift or event.ctrl or event.alt)):
            return False                                    # (Set Non Proportional View waits for a drag)
        area, region = at
        m = (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type in MOUSE:
            if event.shift and event.ctrl:                  # (the marking menus)
                return False
            if event.value not in {'PRESS', 'DOUBLE_CLICK'}:
                return True
            if event.shift and event.alt:
                self._begin({'LEFTMOUSE': "BOX", 'MIDDLEMOUSE': "PAN", 'RIGHTMOUSE': "ZOOM"}[event.type], event, pane, m, area, region)
            else:
                self._press(context, window, area, region, pane, event, m)
            return True
        if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            f = WHEEL if event.type == 'WHEELUPMOUSE' else 1 / WHEEL
            self._show(pane, pane.map.zoomed(f, m if context.preferences.inputs.use_zoom_to_mouse else None, least()))
            return True
        if event.type == 'TRACKPADPAN':
            self._show(pane, pane.map.moved(event.mouse_x - event.mouse_prev_x, event.mouse_y - event.mouse_prev_y))
            return True
        if event.type == 'TRACKPADZOOM':
            self._show(pane, pane.map.zoomed(2.0 ** ((event.mouse_x - event.mouse_prev_x) * 0.01), m, least()))
            return True
        if event.type == 'ESC':
            from . import prompts
            if prompts.waiting["tool"] is not None:         # (first the tool that waits for picks)
                return False
            if event.value == 'PRESS':
                end(pane.region)
            return True
        if event.type in {'BACK_SPACE', 'NUMPAD_PERIOD'}:
            if event.value == 'PRESS' and event.type == 'BACK_SPACE':
                step_back(pane)
            elif event.value == 'PRESS':
                with context.temp_override(window=window, area=area, region=region):
                    look_at(bpy.context)
            return True
        return not takes_key(event)

    def _show(self, pane, m):
        pane.show(m)
        _redraw()

    def _begin(self, kind, event, pane, m, area, region):
        from .histgraph import free_part
        self.drag = {"kind": kind, "button": event.type, "pane": pane, "map": pane.map, "from": m, "at": (event.mouse_x, event.mouse_y),
                     "free": free_part(area, region)}

    def _dragging(self, event):
        d = self.drag
        pane = d["pane"]
        if _panes.get(pane.region) is not pane:
            self.drag = None
            _band.update(region=0, a=None, b=None)
            return False
        dx, dy = event.mouse_x - d["at"][0], event.mouse_y - d["at"][1]
        b = (d["from"][0] + dx, d["from"][1] + dy)
        if event.type == 'ESC':
            self.drag = None
            _band.update(region=0, a=None, b=None)
            self._show(pane, d["map"])
            return True
        done = event.type == d["button"] and event.value == 'RELEASE'
        if event.type == 'MOUSEMOVE' or done:
            if d["kind"] == "PAN":
                self._show(pane, d["map"].moved(dx, dy))
            elif d["kind"] == "ZOOM":
                self._show(pane, d["map"].zoomed(float(np.exp(ZOOM_PER_PX * dy)), None, least()))
            else:
                _band.update(region=pane.region, a=d["from"], b=b)
        if done:
            self.drag = None
            if d["kind"] == "BOX":
                _band.update(region=0, a=None, b=None)
                if max(abs(dx), abs(dy)) >= CLICK_PX:
                    pane.show(d["map"].to_rectangle(d["from"], b, d["free"], least()), True)
        _redraw()
        return True

    def _press(self, context, window, area, region, pane, event, m):
        """A press without Shift+Alt: what the active tool does with it."""
        from . import prompts
        _hook()                                             # (a tool may have put its own drawing over this one)
        with context.temp_override(window=window, area=area, region=region):
            c = bpy.context
            if prompts.waiting["tool"] is not None and event.type == 'LEFTMOUSE' and c.mode == 'OBJECT':
                e = SimpleNamespace(type='LEFTMOUSE', value='PRESS', ctrl=event.ctrl, shift=event.shift, alt=False, mouse_x=event.mouse_x,
                                    mouse_y=event.mouse_y)
                prompts.covered.remove(covers)
                try:
                    got = prompts.ctrl_click_adds(c, e)
                finally:
                    prompts.covered.append(covers)
                if not got:                                 # (beside everything: a drag is a box)
                    bpy.ops.surfcore.nonprop_pick('INVOKE_DEFAULT', True, button='LEFTMOUSE', how="REMOVE" if event.shift else "ADD", click=False)
                _redraw()
                return
            tool = _tool(c)
            how = {'LEFTMOUSE': "ADD" if event.ctrl else "REPLACE", 'MIDDLEMOUSE': "ADD", 'RIGHTMOUSE': "REMOVE"}[event.type]
            if tool == MOVE_TOOL:
                bpy.ops.surfcore.mouse('INVOKE_DEFAULT', True, kind="MOVE", button=event.type, how=how)
            elif event.type == 'MIDDLEMOUSE' and not tool.startswith("surfcore."):
                self._begin("PAN", event, pane, m, area, region)
            elif tool in PICKING or not tool.startswith("surfcore."):
                bpy.ops.surfcore.nonprop_pick('INVOKE_DEFAULT', True, button=event.type, how=how)
            else:
                say("This tool does not work in the non proportional view: Pick and Move do   (Esc: end the view)")


def watch(window):
    """The operator that takes the window's events, unless it runs."""
    if window is None or bpy.app.background or any(m.bl_idname == "SURFCORE_OT_nonprop_watch" for m in window.modal_operators):
        return
    with bpy.context.temp_override(window=window):
        bpy.ops.surfcore.nonprop_watch('INVOKE_DEFAULT')


class SURFCORE_OT_nonprop_watch(bpy.types.Operator):
    """The mouse and the keys over a non proportional view"""
    bl_idname = "surfcore.nonprop_watch"
    bl_label = "Non Proportional View"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        self.watch = Watch()
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if self.watch.drag is None and event.type != 'MOUSEMOVE':
            _tidy()
        if not _panes:
            return {'CANCELLED', 'PASS_THROUGH'}
        try:
            used = self.watch.event(context, context.window, event)
        except RuntimeError as e:
            print(f"Surfcore: non proportional view: {e}")
            used = True
        return {'RUNNING_MODAL'} if used else {'PASS_THROUGH'}

    def cancel(self, context):
        _band.update(region=0, a=None, b=None)


class SURFCORE_OT_nonprop_pick(bpy.types.Operator):
    """A click or a box in a non proportional view"""
    bl_idname = "surfcore.nonprop_pick"
    bl_label = "Pick"
    bl_options = {'UNDO', 'BLOCKING', 'INTERNAL'}

    button: bpy.props.StringProperty(default='LEFTMOUSE', options={'SKIP_SAVE'})
    how: bpy.props.StringProperty(default="REPLACE", options={'SKIP_SAVE'})
    click: bpy.props.BoolProperty(default=True, options={'SKIP_SAVE'})

    def invoke(self, context, event):
        self.at, self.box = (event.mouse_region_x, event.mouse_region_y), False
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        m = (event.mouse_region_x, event.mouse_region_y)
        if event.type == 'MOUSEMOVE' and self.button != 'RIGHTMOUSE':
            self.box |= abs(m[0] - self.at[0]) + abs(m[1] - self.at[1]) >= context.preferences.inputs.drag_threshold_mouse
            if self.box:
                _band.update(region=context.region.as_pointer(), a=self.at, b=m)
                context.area.tag_redraw()
        elif event.type == self.button and event.value == 'RELEASE' or event.type == 'ESC':
            _band.update(region=0, a=None, b=None)
            context.area.tag_redraw()
            if event.type == 'ESC' or not (self.box or self.click):
                return {'CANCELLED'}
            if self.box:
                pick_box(context, self.at, m, self.how)
                return {'FINISHED'}
            return bpy.ops.surfcore.pick_click('INVOKE_DEFAULT', how=self.how)
        return {'RUNNING_MODAL'}


# --------------------------------------------------------------------------- the two tools

BOX_PROMPT = "Set Non Proportional View:   drag a box: it fills the view, each side by its own scale   Esc: cancel"
DRAG_PROMPT = ("Set Non Proportional View:   drag right / up: larger   left button: both scales, middle: horizontal, right: vertical   "
               "Esc: done")


def with_box(context):
    """The preference Non Proportional Scaling Box."""
    try:
        return context.preferences.addons[__package__].preferences.nonp_scaling_box
    except (KeyError, AttributeError):
        return True


class SURFCORE_OT_set_nonproportional(bpy.types.Operator):
    """Set Non Proportional View (Alias: View palette): drag a box; it fills the whole view, across and up each by its own scale, to judge
    curves and edges of surfaces. Another box zooms further, Backspace goes one step back, Esc ends it. With the preference Non
    Proportional Scaling Box off a drag changes the two scales (as Alias)"""
    bl_idname = "surfcore.set_nonproportional"
    bl_label = "Set Non Proportional View"
    description = classmethod(tip)

    def invoke(self, context, event):
        from . import prompts
        if not _views(context.window):
            self.report({'INFO'}, "Set Non Proportional View: needs a 3D view")
            return {'CANCELLED'}
        self.token = _setting[0] = object()                 # (one that waits already ends)
        self.at, self.box = None, with_box(context)
        self.quiet = prompts.waiting["tool"] is not None    # (that tool's prompt stays)
        if not self.quiet:
            prompts.set_status(context, BOX_PROMPT if self.box else DRAG_PROMPT)
        prompts.running(self, self._stop)
        if _handle[0] is None:
            _hook()
        context.window.cursor_modal_set('CROSSHAIR')
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _stop(self, context):
        if _setting[0] is self.token:
            _setting[0] = None
        _band.update(region=0, a=None, b=None)
        if context.window is not None:
            context.window.cursor_modal_restore()
        if not _panes and _setting[0] is None:
            _unhook()
        _redraw()

    def _finish(self, context, result):
        from . import prompts
        if not self.quiet:
            prompts.set_status(context, None)
        self._stop(context)
        return {result}

    def cancel(self, context):
        self._stop(context)

    def modal(self, context, event):
        from . import prompts
        if prompts.stopped(self) or _setting[0] is not self.token:
            return {'CANCELLED'}
        if self.at is None:
            if event.type == 'ESC' and event.value == 'PRESS':
                return self._finish(context, 'CANCELLED')
            if event.type in MOUSE and event.value in {'PRESS', 'DOUBLE_CLICK'} and not (event.shift or event.ctrl or event.alt):
                at = view_at(context.window, event)
                if at is not None:
                    self.at, self.button = (*at, (event.mouse_x - at[1].x, event.mouse_y - at[1].y)), event.type
                    self.last, self.step = (event.mouse_x, event.mouse_y), False
                    return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        area, region, a = self.at
        b = (event.mouse_x - region.x, event.mouse_y - region.y)
        if self.box:
            return self._box(context, event, area, region, a, b)
        return self._drag(context, event, area, region)

    def _box(self, context, event, area, region, a, b):
        if event.type == 'ESC':
            return self._finish(context, 'CANCELLED')
        if event.type == 'MOUSEMOVE':
            _band.update(region=region.as_pointer(), a=a, b=b)
            area.tag_redraw()
        elif event.type == self.button and event.value == 'RELEASE':
            _band.update(region=0, a=None, b=None)
            if max(abs(b[0] - a[0]), abs(b[1] - a[1])) < CLICK_PX:       # (a click does nothing, it waits on)
                self.at = None
                return {'RUNNING_MODAL'}
            out = self._finish(context, 'FINISHED')
            set_box(context.window, area, region, a, b)
            return out
        return {'RUNNING_MODAL'}

    def _drag(self, context, event, area, region):
        """Alias' drag: per mouse step of dx, dy the scales by 1 + 2 dx / width and 1 + 2 dy / height, about the middle."""
        pane = _panes.get(region.as_pointer())
        if event.type == 'ESC':
            if self.step and pane is not None:
                step_back(pane)
            self.at = None
        elif event.type == 'MOUSEMOVE':
            dx, dy = event.mouse_x - self.last[0], event.mouse_y - self.last[1]
            self.last = (event.mouse_x, event.mouse_y)
            dx, dy = 0 if self.button == 'RIGHTMOUSE' else dx, 0 if self.button == 'MIDDLEMOUSE' else dy
            if dx or dy:
                pane = pane or pane_for(context.window, area, region)
                m = pane.map if pane.maps else pane.start
                pane.show(m.scaled(nm.drag_factor(dx, region.width), nm.drag_factor(dy, region.height), least()), not self.step)
                self.step = True
                _begin(context.window, pane)
        elif event.type == self.button and event.value == 'RELEASE':
            self.at = None
        return {'RUNNING_MODAL'}


class SURFCORE_OT_toggle_nonproportional(bpy.types.Operator):
    """Toggle Non Proportional View (Alias: View palette): back to a proportional view of the same place, and again to the two scales of Set
    Non Proportional View"""
    bl_idname = "surfcore.toggle_nonproportional"
    bl_label = "Toggle Non Proportional View"
    description = classmethod(tip)

    def invoke(self, context, event):
        return self.execute(context)

    def execute(self, context):
        _tidy()
        views = _views(context.window)
        here = [(a, r) for a, r in views if r == context.region] or [(a, r) for a, r in views if a == context.area] or views
        on = [(a, r) for a, r in here if r.as_pointer() in _panes]
        off = [(a, r) for a, r in here if r.as_pointer() in _last and not on]
        for a, r in on:
            proportional(a, r)
        for a, r in off:
            stretched_again(context.window, a, r)
        if not on and not off:
            say("Toggle Non Proportional View: this view was not stretched yet (Set Non Proportional View)")
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_menu(self, _context):
    """In Blender's View menu."""
    self.layout.separator()
    self.layout.operator("surfcore.set_nonproportional")
    self.layout.operator("surfcore.toggle_nonproportional")


CLASSES = (SURFCORE_OT_nonprop_watch, SURFCORE_OT_nonprop_pick, SURFCORE_OT_set_nonproportional, SURFCORE_OT_toggle_nonproportional)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.app.handlers.load_pre.append(forget)
    bpy.types.VIEW3D_MT_view.append(draw_menu)


def unregister():
    bpy.types.VIEW3D_MT_view.remove(draw_menu)
    if forget in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(forget)
    forget()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
