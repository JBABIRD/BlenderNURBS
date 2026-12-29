# SPDX-License-Identifier: GPL-3.0-or-later
"""In-canvas manipulators of Curve & COS Trim's Range, of Fit Curve, of Curve Section and of Project Tangent.

They stand in the view after the tool was run from the palette (or redone from its options window); Query Edit on a curve
trimmed by Range brings its handles back. The modal operator, the mouse steps and the drawing are meshman.py's.

Curve & COS Trim, Trim Type Range: an arrow at each end of the kept part, dragged along the curve (as Alias 2027.1, where they
are the only way to set the range and show no value; alias_check/CURVE_TRIM_2027.md). With history only (one part, Keep
Originals on).
Fit Curve (Alias' help): "Arrow manipulators appear at both ends of the fitted curve. Single arrowheads mean that the fitted curve
extends to the very ends of the target curve"; dragged, only that part of the target is fitted, and the fit and its largest
deviation are shown anew while the mouse moves (a fit that takes long: when the button is let go). With history; several curves
fitted in one run have arrows each (class Fits). "Click on the remaining part ... to fit a curve to that portion only. A second fitted
curve appears"; "each fitted curve can be selected independently": a click on another fit of the target opens it (Query Edit).
A click on another curve fits that one as well, one that is fitted already gets its arrows back, a click on nothing changes nothing
(Alias 2027.1, alias_check/ANSWERS_2027-12-28.md; surface edges with the pick mode Edge).
Not built, as the help does not say how they work: the snap points that appear while dragging (light blue divisions,
pink crosses); that a single arrowhead points outward is taken over from Range.
Curve Section, Criterion Parameter or Distance (Alias' help): "Green locators show the current sectioning point for each curve. Drag
the green locators to change the sectioning point on a curve, or click a locator and type an exact value"; "red arrows show the 'kept'
part" (Trim). Alias shows them before Go, here they stand after the tool ran and cut the curves anew when the button is let go; that
they stand once more on each new segment afterwards is not built.
Project Tangent: the tip of the end tangent drags its length (Scale), the blue arc turns it about the surface normal
(Rotation), the green arc about the surface's U direction (Tangent Angle, as Alias' green arc); a typed value + Enter too.
One curve at a time. Known of Alias' handles: "Select a handle to adjust", and the green arc; the other places, sizes and the
typed values are Surfcore's.

The geometry and the hit tests take a region (width, height) and a region_3d (its matrices) and need no window.
"""
import json
import time

import bpy
import numpy as np

from .meshman import ARROW_PX, BLUE, DOT_PX, EXT_PX, GREEN, LINE_PX, WHITE, YELLOW, _nearest, mm, px_size, seg_near, to_px, turned
from .nametable import object_named

ROT_PX, ANGLE_PX, ARC_DEG = 0.75 * ARROW_PX, 0.55 * ARROW_PX, 40.0      # the arcs: radius, half their length
RED = (0.9, 0.12, 0.1, 1.0)
_section = {}                  # the last Curve Section by parameter or distance: the curves as they were before
_tangent = {}                  # the last Project Tangent of one curve: what it was made from


class Range:
    """Start and End of Curve & COS Trim's Range (fractions of the source curve's parameter range)."""
    status = "Curve & COS Trim: drag the arrows along the curve to trim a region; Esc, Enter or right click: done"
    types = False
    GAP = 1e-3

    def __init__(self, ob, spec, crv=None):
        from .curveedit import _at, _sc, world
        self.crv = crv or world(bpy.data.objects[spec["source"]])
        self.r = [float(x) for x in spec["range"]]
        self.f = np.linspace(0.0, 1.0, 401)
        self.point = lambda f, n=0: np.array(_sc().curve_eval(self.crv, _at(self.crv, float(f)), n)[n], dtype=float)
        self.P = np.array([self.point(f) for f in self.f])

    def arrows(self, region, rv3d):
        """The two arrows: (the end of the kept part, the tip), along the curve away from it."""
        out = []
        for f, s in zip(self.r, (-1.0, 1.0)):
            p, d = self.point(f), self.point(f, 1)
            out.append((p, p + s * EXT_PX * px_size(region, rv3d, p) * d / (np.linalg.norm(d) or 1.0)))
        return out

    def ends(self, region, rv3d, mouse, *more):
        """The arrows as `_nearest` takes them."""
        return [(("END", i, *more), seg_near(to_px(region, rv3d, E)[0], mouse)[0], DOT_PX) for i, E in enumerate(self.arrows(region, rv3d))]

    def hit(self, region, rv3d, mouse):
        return _nearest(self.ends(region, rv3d, mouse))

    def start(self, key, mouse):
        return {"r": list(self.r)}

    def move(self, drag, region, rv3d, mouse):
        _d, k, t = seg_near(to_px(region, rv3d, self.P)[0], mouse)
        f, i = float(self.f[k] + t * (self.f[k + 1] - self.f[k])), drag["key"][1]
        self.r[i] = min(max(f, 0.0), self.r[1] - self.GAP) if i == 0 else max(min(f, 1.0), self.r[0] + self.GAP)

    def cancel(self, drag):
        self.r = drag["r"]

    def write(self, ob):
        from .curveedit import update_trim_build
        from .surftools import BUILD_KEY
        spec = {**json.loads(ob[BUILD_KEY]), "range": list(self.r)}
        update_trim_build(ob, spec)
        ob[BUILD_KEY] = json.dumps(spec)

    def options(self):
        return {"range_start": self.r[0], "range_end": self.r[1]}

    def picture(self, region, rv3d, sel, typed):
        a, b = self.r
        part = [self.point(a), *self.P[(self.f > a) & (self.f < b)], self.point(b)]
        out = [("line", to_px(region, rv3d, part)[0], BLUE, 2.5)]
        for i, E in enumerate(self.arrows(region, rv3d)):
            Q, rgba = to_px(region, rv3d, E)[0], WHITE if sel == ("END", i) else YELLOW
            out += [("line", Q, rgba, 2.5), ("head", Q[0], Q[1], rgba)]
        return out


class Fit(Range):
    """Start and End of Fit Curve (fractions of the target curve's parameter range), with the fit and its deviation as they change."""
    status = ("Fit Curve: drag the arrows along the curve to fit only a part of it, click the rest of the curve or another one to fit that too; "
              "Esc, Enter or right click: done")
    SLOW = 0.5                                          # seconds: a fit that takes longer waits for the end of the drag

    def __init__(self, ob, spec, owner=None):
        from .curveedit import fit_key, fit_sources, fit_target
        self.src = fit_sources(spec)[0]
        super().__init__(ob, {"range": spec.get("range", (0.0, 1.0))}, fit_target(self.src))
        self.name, self.key, self.owner = ob.name, fit_key(self.src), owner or self         # (owner: what meshman.py has as the model)
        self.how, self.rule, self.slow = (spec["degree"], spec["spans"]), (spec.get("fit_rule", ""), spec.get("fit_tol")), False
        self.wait = 0.0                                 # until then no new fit: they take half of the time at most
        self.shows = next(_deviations(self.key[0], ob.name), None) is not None        # (the option Deviation)
        self.new = self.far = None                      # while dragging: the fit and (point on the target, on the fit, distance)

    def hit(self, region, rv3d, mouse):
        return super().hit(region, rv3d, mouse) or self.beside(region, rv3d, mouse) or _fit_next({self.name}, {self.key}, region, mouse)

    def beside(self, region, rv3d, mouse):
        """What a click off the arrows is on: ("REST", start, end): a part of the target without a fit; ("FIT", name): another of its fits."""
        from .curveedit import _sc, fits_of, world
        d, k, t = seg_near(to_px(region, rv3d, self.P)[0], mouse)
        fits = fits_of(self.key)
        if d <= LINE_PX:
            f, at = float(self.f[k] + t * (self.f[k + 1] - self.f[k])), 0.0
            on = [o.name for a, b, o in fits if a <= f <= b]
            if self.name in on:
                return None
            if on:
                return "FIT", on[0]
            for a, b, _o in [*fits, (1.0, 1.0, None)]:
                if at < f < a:
                    return ("REST", at, a) if a - at > 2 * self.GAP else None
                at = max(at, b)
            return None
        near = [(("FIT", o.name), seg_near(to_px(region, rv3d, _sc().curve_polyline(world(o), 24))[0], mouse)[0], LINE_PX) for _a, _b, o in fits]
        key = _nearest(near)
        return key if key and key[1] != self.name else None

    def go(self, key):
        """A click on something else (`beside`): from a timer, the tool runs again."""
        name, key = self.name, tuple(key)
        bpy.app.timers.register(lambda: _fit_other(key[1]) if key[0] == "FIT" else _fit_rest(name, *(((0.0, 1.0), key[1:]) if key[0] == "CURVE" else (key[1:],))),
                                first_interval=0.01)

    def at_end(self, i):
        return self.r[i] == float(i)

    def arrows(self, region, rv3d):
        """Range's arrows; away from the target's end they point both ways."""
        return [(p if self.at_end(i) else 2.0 * p - tip, tip) for i, (p, tip) in enumerate(super().arrows(region, rv3d))]

    def move(self, drag, region, rv3d, mouse):
        super().move(drag, region, rv3d, mouse)
        self.new = self.far = None
        wait = self.wait - time.perf_counter()
        if wait <= 0.0:
            self.refit()
        elif not self.slow and not bpy.app.timers.is_registered(self.later):
            bpy.app.timers.register(self.later, first_interval=wait)

    def refit(self):
        from .curveedit import fit_from_curves
        if self.slow:
            return
        t = time.perf_counter()
        self.new = fit_from_curves([self.src], *self.how, tuple(self.r), *self.rule)[0]
        self.far = self.farthest(self.new)
        took = time.perf_counter() - t
        self.slow, self.wait = took > self.SLOW, t + 2.0 * took

    def later(self):
        """The fit for where the mouse stopped (a timer)."""
        from .meshman import _state, _tag_redraw
        if _state["model"] is self.owner and _state["drag"] is not None and self.new is None:
            try:
                self.refit()
            except (ValueError, ReferenceError, np.linalg.LinAlgError):
                return
            _tag_redraw(bpy.context)

    def farthest(self, crv):
        """(point on the target's part, its closest point on crv, distance) where that is largest."""
        from .curveedit import _sc

        def off(f):
            p = self.point(f)
            q = np.array(_sc().curve_closest(crv, tuple(map(float, p)))[1])
            return p, q, float(np.linalg.norm(p - q)), f
        (a, b), n = self.r, 120
        best = max(map(off, np.linspace(a, b, n + 1)), key=lambda x: x[2])
        h = (b - a) / n
        for _i in range(4):                             # (closer and closer round it)
            best = max([best, *map(off, np.clip(np.linspace(best[3] - h, best[3] + h, 9), a, b))], key=lambda x: x[2])
            h /= 4.0
        return best[:3]

    def cancel(self, drag):
        super().cancel(drag)
        self.new = self.far = None

    def write(self, ob):
        from .curveedit import update_fit_build
        from .diagnose import remeasure
        from .measure import LOC_KEY
        from .surftools import BUILD_KEY
        ob = bpy.data.objects[self.name]                # (one of several: not the object the manipulators are on)
        spec = {**json.loads(ob[BUILD_KEY]), "range": list(self.r)}
        update_fit_build(ob, spec)
        ob[BUILD_KEY] = json.dumps(spec)
        for o in _deviations(self.key[0], ob.name):
            d = json.loads(o[LOC_KEY])
            d["live"].update(t0=self.r[0], t1=self.r[1])
            o[LOC_KEY] = json.dumps(d)
            remeasure(bpy.context, o)

    def options(self):
        return {"start": self.r[0], "end": self.r[1]}

    def picture(self, region, rv3d, sel, typed):
        from .curveedit import _sc
        a, b = self.r
        P = _sc().curve_polyline(self.new, 24) if self.new else [self.point(a), *self.P[(self.f > a) & (self.f < b)], self.point(b)]
        out = [("line", to_px(region, rv3d, P)[0], BLUE, 2.5)]
        if self.far is not None and self.shows:
            Q = to_px(region, rv3d, self.far[:2])[0]
            out += [("line", Q, YELLOW, 1.5), ("text", Q[0], f"Max {self.far[2] * mm():.4f}", YELLOW, Q[0] - (1.0, 0.0))]
        for i, E in enumerate(self.arrows(region, rv3d)):
            Q, rgba = to_px(region, rv3d, E)[0], WHITE if sel == ("END", i) else YELLOW
            out += [("line", Q, rgba, 2.5), ("head", Q[0], Q[1], rgba)] + ([] if self.at_end(i) else [("head", Q[1], Q[0], rgba)])
        return out


class Fits:
    """The arrows of all fits that one run of Fit Curve made (several picked curves): each is dragged by itself. The tool's Start and End are
    then those of the one dragged last, its hidden option `ranges` holds the others'; Degree and Spans stay common to the run."""
    status, types = Fit.status, False

    def __init__(self, obs):
        from .curveedit import fit_ranges
        from .history import _json
        self.fits = [Fit(o, json.loads(o["sc_build"]), self) for o in obs]
        listed = fit_ranges(((_json(obs[0], "sc_tool") or {}).get("options") or {}).get("ranges", ""))
        self.cur = next((i for i, f in enumerate(self.fits) if listed and f.key not in listed), 0)

    @property
    def new(self):
        return self.fits[self.cur].new

    @property
    def far(self):
        return self.fits[self.cur].far

    def hit(self, region, rv3d, mouse):
        key = _nearest([x for j, f in enumerate(self.fits) for x in f.ends(region, rv3d, mouse, j)])
        if key is not None:
            return key
        for f in self.fits:
            key = f.beside(region, rv3d, mouse)
            if key is not None and not (key[0] == "FIT" and key[1] in {g.name for g in self.fits}):
                self.asked = f
                return key
        self.asked = self.fits[self.cur]
        return _fit_next({f.name for f in self.fits}, {f.key for f in self.fits}, region, mouse)

    def go(self, key):
        self.asked.go(key)

    def start(self, key, mouse):
        self.cur = key[2]
        return self.fits[self.cur].start(key, mouse)

    def move(self, drag, region, rv3d, mouse):
        self.fits[self.cur].move(drag, region, rv3d, mouse)

    def cancel(self, drag):
        self.fits[self.cur].cancel(drag)

    def write(self, ob):
        """The dragged fit; the options of the run as every one of its fits keeps them (for Query Edit)."""
        self.fits[self.cur].write(ob)
        for f in self.fits:
            o = bpy.data.objects[f.name]
            if "sc_tool" in o:
                rec = json.loads(o["sc_tool"])
                rec["options"].update(self.options())
                o["sc_tool"] = json.dumps(rec)

    def options(self):
        rows = [["E", *f.key, *f.r] if f.key[1] else ["C", f.key[0], *f.r] for i, f in enumerate(self.fits) if i != self.cur]
        return {**self.fits[self.cur].options(), "ranges": json.dumps({"inputs": rows})}

    def picture(self, region, rv3d, sel, typed):
        return [x for j, f in enumerate(self.fits) for x in f.picture(region, rv3d, sel[:2] if sel and sel[0] == "END" and sel[2] == j else None, typed)]


def current_fit(context):
    """The fit (with history) that Fit Curve's Reset is about: the one whose arrows are shown, else the active or a picked one."""
    from .history import _json
    from .meshman import _state
    model = _state["model"] if _state["running"] else None
    if isinstance(model, (Fit, Fits)):
        return object_named((model.fits[model.cur] if isinstance(model, Fits) else model).name)
    obs = [context.view_layer.objects.active, *context.selected_objects]
    obs = [o.parent if o is not None and o.get("sc_display") else o for o in obs]
    fits = [(o, _json(o, "sc_build") or {}) for o in obs if o is not None]
    return next((o for o, sp in fits if sp.get("tool") == "FIT" and (sp.get("edge") or len(sp["curves"]) == 1)), None)


_runs = {}                                              # run of Fit Curve with several curves: its fits' names


def _run_of(ob):
    """The fits that Fit Curve made in one run with `ob` (asked at every mouse move: the file is searched once a run)."""
    from .history import _json, family
    rec = _json(ob, "sc_tool")
    if not rec or len(rec.get("obs") or ()) + len(rec.get("edges") or ()) < 2:
        return [ob]
    obs = [bpy.data.objects.get(n) for n in _runs.get(rec["run"], ())]
    if ob not in obs or not all(o is not None and rec["run"] in o.get("sc_tool", "") for o in obs):
        obs = family(ob)
        _runs[rec["run"]] = [o.name for o in obs]
    return obs


def _fit_next(fits, targets, region, mouse):
    """What a click beside the target is on: ("CURVE", name, edge or None): something to fit as well; ("FIT", name): the fit it has already;
    ("EMPTY",): nothing, or the fits at hand and their targets; None: another object, which Blender picks. fits, targets: those at hand."""
    from .curveedit import fits_of
    from .history import _json
    from .picking import pick_object_at
    ctx = bpy.context
    area = next((a for w in ctx.window_manager.windows for a in w.screen.areas if any(r == region for r in a.regions)), None)
    if area is None:
        return None
    with ctx.temp_override(area=area, region=region):
        if ctx.scene.surfcore_pick_mode == "EDGE":
            from .edges import edge_at
            key = edge_at(bpy.context, mouse)
        else:
            ob = pick_object_at(bpy.context, mouse, "CURVES")
            key = (ob.name, None) if ob is not None and "sc_curve" in ob else None
        if key is None:
            return None if pick_object_at(bpy.context, mouse, "OBJECT") is not None else ("EMPTY",)
    if key in targets or key[0] in fits:
        return ("EMPTY",)
    if key[1] is None:
        sp = _json(object_named(key[0]), "sc_build") or {}
        if sp.get("tool") == "FIT" and (sp.get("edge") or len(sp["curves"]) == 1):
            return "FIT", key[0]
    own = fits_of(key)
    return ("FIT", own[0][2].name) if own else ("CURVE", *key)


def _fit_rest(name, rng, target=None):
    from .history import _view_override
    over = _view_override(bpy.context)
    if object_named(name) is not None and over is not None:
        with over:
            fit_rest(bpy.context, object_named(name), rng, target)
    return None


def fit_rest(ctx, ob, rng, target=None):
    """Fit Curve again on the target of the fit `ob` (or on another one, (name, edge or None)), for the part rng, with that fit's options: a second
    fit with arrows of its own."""
    from .curveedit import fit_key, fit_sources
    from .edges import edge_key
    from .history import _set_picks, candidates, manipulators, to_call
    from .surftools import NEW
    spec = json.loads(ob["sc_build"])
    n, edge = target or fit_key(fit_sources(spec)[0])
    idname, options, _picks = candidates(ob)[0]
    options = {**options, "degree": spec["degree"], "spans": spec["spans"], "start": rng[0], "end": rng[1], "ranges": "", "join": False, "history": True}
    _set_picks(ctx, {"obs": [] if edge else [n], "edges": [(n, edge)] if edge else [], "order": [NEW, edge_key((n, edge)) if edge else n]})
    try:
        # (True: the tool becomes the last operation, its options are the new fit's)
        if 'FINISHED' in bpy.ops.surfcore.curve_fit('EXEC_DEFAULT', True, **to_call(idname, options)):
            manipulators(ctx.view_layer.objects.active)
    except RuntimeError as e:
        print("surfcore: Fit Curve:", str(e).strip().splitlines()[-1])


def _fit_other(name):
    from .history import _open_later
    return _open_later(name)


def fit_again(context):
    """After an undo took the fit with the arrows away: the fit that is picked now, if there is one."""
    ob = context.view_layer.objects.active
    if ob is None or not ob.select_get() or "sc_build" not in ob:
        return None
    s = stamp(ob)
    return ob if s is not None and s[0] == "FIT" else None


def _deviations(src, fit):
    """Fit Curve's Deviation locators of the curve `fit` made from `src`."""
    from .measure import LOC_KEY
    for o in bpy.context.scene.objects:
        if LOC_KEY in o and json.loads(o[LOC_KEY]).get("live", {}).get("inputs") == [src, fit]:
            yield o


def redrawn(locator):
    """Whether the manipulators draw this deviation (the locator's data) themselves just now: a fit's end is being dragged."""
    from .meshman import _state
    model = _state["model"]
    fit = model.fits[model.cur] if isinstance(model, Fits) else model
    return isinstance(fit, Fit) and fit.far is not None and (locator.get("live") or {}).get("inputs") == [fit.key[0], fit.name]


class Section:
    """The sectioning points of Curve Section (Parameter, Distance): a green marker on each curve as it was before the cut."""
    types = True
    GAP = 1e-4

    def __init__(self, data, state):
        self.d, self.at = data, list(data["seen"][state][1])
        self.by_length = data["criterion"] == "DISTANCE"
        self.status = ("Curve Section: drag a green marker along its curve to change where it is cut, or click one and type its "
                       + ("distance from the start in mm" if self.by_length else "parameter (0 to 1)") + "; Esc, Enter or right click: done")
        self.f = np.linspace(0.0, 1.0, 401)
        self.P = [np.array([self.point(i, f) for f in self.f]) for i in range(len(self.at))]

    def point(self, i, f, n=0):
        from .curveedit import _at, _sc
        c = self.d["items"][i][1]
        return np.array(_sc().curve_eval(c, _at(c, float(f)), n)[n], dtype=float)

    def value(self, i):
        """What is shown and typed: the parameter, or the distance from the start in mm."""
        from .curveedit import _at, distance_at
        c, f = self.d["items"][i][1], self.at[i]
        return distance_at(c, _at(c, f)) * self.d["mm"] if self.by_length else f

    def keeps(self, i):
        """Trim: +1 when the part after the marker stays, -1 before it; else None."""
        from .curveedit import _at, kept_piece, split_many
        if self.d["mode"] != "TRIM":
            return None
        _n, c, where, _f = self.d["items"][i]
        return (-1, 1)[kept_piece(split_many(c, [_at(c, self.at[i])]), where)]

    def hit(self, region, rv3d, mouse):
        return _nearest([(("AT", i), float(np.linalg.norm(to_px(region, rv3d, [self.point(i, f)])[0][0] - mouse)), DOT_PX) for i, f in enumerate(self.at)])

    def start(self, key, mouse):
        return {"at": list(self.at)}

    def set(self, i, f):
        self.at[i] = min(max(float(f), self.GAP), 1.0 - self.GAP)

    def move(self, drag, region, rv3d, mouse):
        i = drag["key"][1]
        _d, k, t = seg_near(to_px(region, rv3d, self.P[i])[0], mouse)
        self.set(i, self.f[k] + t * (self.f[k + 1] - self.f[k]))

    def cancel(self, drag):
        self.at = drag["at"]

    def typed(self, key, x):
        from .curveedit import _norm_param, param_at_distance
        i = key[1]
        if self.by_length:
            c = self.d["items"][i][1]
            u = param_at_distance(c, x / self.d["mm"])
            if u is None:
                raise ValueError("the distance is not on the curve")
            x = _norm_param(c, u)
        elif not 0.0 < x < 1.0:
            raise ValueError("a parameter lies between 0 and 1")
        self.set(i, x)

    def write(self, ob):
        from .curveedit import _at, _map_knots, _domain, _sc, fair_interp, kept_piece, replace_curve, split_many
        from .measure import CURVE_POINT_KEY
        d, sc, get = self.d, _sc(), bpy.data.objects.get
        us = [_at(c, f) for (_n, c, _w, _f), f in zip(d["items"], self.at)]
        pts = [tuple(sc.curve_eval(c, u, 0)[0]) for (_n, c, _w, _f), u in zip(d["items"], us)]
        if d["mode"] == "SLICE" and d["slice"] == "CURVE":
            replace_curve(ob, fair_interp(pts, max(c[0] for _n, c, _w, _f in d["items"])))
        elif d["mode"] == "SLICE" and d["slice"] == "POINTS":
            for n, u, p in zip(d["made"], us, pts):
                get(n).location = p
                get(n)[CURVE_POINT_KEY] = json.dumps({**json.loads(get(n)[CURVE_POINT_KEY]), "u": float(u)})
        else:
            rest = iter(n for n in d["made"] if n not in {i[0] for i in d["items"]})      # (Segment: the second pieces, in order)
            for (n, c, where, _f), u, f in zip(d["items"], us, self.at):
                if d["mode"] == "SLICE":
                    replace_curve(get(n), _map_knots(sc.curve_insert_knot(c, f), *_domain(c)))
                    continue
                pieces = split_many(c, [u])
                replace_curve(get(n), pieces[0 if d["mode"] == "SEGMENT" else kept_piece(pieces, where)])
                if d["mode"] == "SEGMENT":
                    replace_curve(get(next(rest)), pieces[1])
        bpy.context.view_layer.update()
        d["seen"].append((_results(), list(self.at)))

    def options(self):
        name, x = ("distance", self.value(0) / self.d["mm"]) if self.by_length else ("parameter", self.at[0])
        x = float(np.float32(x if len(self.at) == 1 else self.d["value"]))        # (as the option holds it)
        return {name: x, "sc_places": json.dumps({"criterion": self.d["criterion"], "value": x, "at": {i[0]: f for i, f in zip(self.d["items"], self.at)}})}

    def picture(self, region, rv3d, sel, typed):
        out = []
        for i, f in enumerate(self.at):
            on, p = sel == ("AT", i), self.point(i, f)
            q = to_px(region, rv3d, [p])[0][0]
            out.append(("line", to_px(region, rv3d, self.P[i])[0], BLUE, 1.0))
            side = self.keeps(i)
            if side:
                t = self.point(i, f, 1)
                Q = to_px(region, rv3d, [p, p + side * EXT_PX * px_size(region, rv3d, p) * t / (np.linalg.norm(t) or 1.0)])[0]
                out += [("line", Q, RED, 2.5), ("head", Q[0], Q[1], RED)]
            out.append(("dot", q, 5.0, WHITE if on else GREEN))
            if on:
                x = self.value(i)
                text = f"{typed}_" if typed else f"{x:.3f} mm" if self.by_length else f"{x:.4f}"
                out.append(("text", q, f"{'Distance' if self.by_length else 'Parameter'} {text}", WHITE, q + (0.0, -1.0)))
        return out


class Tangent:
    """Scale, Rotation and Tangent Angle of Project Tangent."""
    status = ("Project Tangent: drag the tip of the tangent (Scale), the blue arc (Rotation) or the green arc (Tangent Angle), or "
              "click one and type its value; Esc, Enter or right click: done")
    types = True
    NAMES = {"TIP": "scale", "ROT": "rotation", "ANGLE": "tangent_angle"}

    def __init__(self, ob, data):
        self.d, self.o = data, dict(data["seen"][_seen(ob)][1])
        self.solve()

    def solve(self):
        from .curveedit import project_tangent
        got = project_tangent(self.d["crv"], self.d["S"], self.o, self.d["crossing"])
        if got is None:
            raise ValueError("the tangent has no direction there")
        self.new, self.at = got

    def handles(self, region, rv3d):
        """{key: world points}: the tangent and the two arcs (their middles on the tangent's side)."""
        c, t = self.at["p"], self.at["dir"]
        out = {"TIP": np.array([c, c + self.at["length"] * self.o["scale"] * t])}
        w, px = np.radians(np.linspace(-ARC_DEG, ARC_DEG, 25)), px_size(region, rv3d, c)
        for key, axis, r in (("ROT", self.at["n"], ROT_PX), ("ANGLE", self.at["u"], ANGLE_PX)):
            e = self.frame(axis)
            if e is not None:
                out[key] = c + r * px * (np.cos(w)[:, None] * e[0] + np.sin(w)[:, None] * e[1])
        return out

    def frame(self, axis):
        """(e1, e2) square to the axis, e1 under the tangent, a right-handed turn from e1 to e2; None: they are parallel."""
        e = self.at["dir"] - axis * float(self.at["dir"] @ axis)
        n = float(np.linalg.norm(e))
        return None if n < 1e-3 else (e / n, np.cross(axis, e / n))

    def hit(self, region, rv3d, mouse):
        H = self.handles(region, rv3d)
        found = [((k, 0), seg_near(to_px(region, rv3d, H[k])[0], mouse)[0], LINE_PX) for k in ("ROT", "ANGLE") if k in H]
        return _nearest([(("TIP", 0), float(np.linalg.norm(to_px(region, rv3d, H["TIP"][1:])[0][0] - mouse)), DOT_PX), *found])

    def start(self, key, mouse):
        axis = {"ROT": self.at["n"], "ANGLE": self.at["u"]}.get(key[0])
        return {"o": dict(self.o), "frame": self.frame(axis) if axis is not None else None, "dir": self.at["dir"]}

    def move(self, drag, region, rv3d, mouse):
        name, c = self.NAMES[drag["key"][0]], self.at["p"]
        if drag["frame"] is None:                       # the length: the mouse on the tangent's line in the view
            Q = to_px(region, rv3d, [c, c + self.at["length"] * drag["dir"]])[0]
            d = Q[1] - Q[0]
            if not float(d @ d) > 4.0:
                raise ValueError("the tangent points at the view: turn the view to drag its length")
            x = max(float((np.asarray(mouse) - Q[0]) @ d) / float(d @ d), 0.01)
        else:
            x = (drag["o"][name] + turned(region, rv3d, c, *drag["frame"], drag["from"], mouse) + 180.0) % 360.0 - 180.0
        self.set(name, x)

    def set(self, name, x):
        old = self.o
        self.o = {**old, name: float(x)}
        try:
            self.solve()
        except ValueError:
            self.o = old
            raise

    def cancel(self, drag):
        self.o = drag["o"]
        self.solve()

    def typed(self, key, x):
        if key[0] == "TIP" and x < 0.0:
            raise ValueError("the Scale is not negative")
        self.set(self.NAMES[key[0]], x)

    def write(self, ob):
        from .curveedit import replace_curve
        from .curvehist import tangent_edited
        replace_curve(ob, self.new)
        tangent_edited(ob, self.o)
        self.d["seen"].append((_shape(ob), dict(self.o)))

    def options(self):
        return {**{k: self.o[k] for k in self.NAMES.values()}, "stats": self.at["stats"]}

    def picture(self, region, rv3d, sel, typed):
        from .curveedit import _sc
        H, out = self.handles(region, rv3d), []
        out.append(("line", to_px(region, rv3d, _sc().curve_polyline(self.new, 24))[0], BLUE, 1.5))
        c = to_px(region, rv3d, H["TIP"][:1])[0][0]
        for key, rgba, unit in (("ROT", BLUE, " deg"), ("ANGLE", GREEN, " deg"), ("TIP", YELLOW, "")):
            if key not in H:
                continue
            on, Q = sel == (key, 0), to_px(region, rv3d, H[key])[0]
            rgba = WHITE if on else rgba
            x = f"{typed}_" if on and typed else f"{self.o[self.NAMES[key]]:.4g}{unit}"
            out.append(("line", Q, rgba, 2.5))
            if key == "TIP":
                out.append(("dot", Q[1], 5.0, rgba))
            if on:
                out.append(("text", Q[-1], f"{self.NAMES[key].replace('_', ' ').title()} {x}", rgba, c))
        return out


# --------------------------------------------------------------------------- which curve has them (meshman.py asks)

def _shape(ob):
    """The curve as it stands in the world (also while its CVs are shown): (degree, knots, weights, points)."""
    from .curveedit import world
    d, k, p, w = world(ob)
    return int(d), tuple(map(float, k)), tuple(map(float, w)) if w else None, tuple(tuple(map(float, q)) for q in p)


def _edge_state(ob):
    """What a picked edge of the surface depends on."""
    from .surftools import surface_world
    S = surface_world(ob.name)
    return tuple(S[2]), tuple(S[3]), tuple(map(tuple, S[6])), ob.get("sc_trim")


def _seen(ob):
    """Which state of the last Project Tangent the curve stands in (an undo goes back to an earlier one); None: in none of them."""
    if _tangent.get("name") != ob.name:
        return None
    d, k, w, p = _shape(ob)
    for i in range(len(_tangent["seen"]) - 1, -1, -1):
        d1, k1, w1, p1 = _tangent["seen"][i][0]
        if (d, len(k), len(p), w is None) == (d1, len(k1), len(p1), w1 is None) and np.allclose(k, k1) and (w is None or np.allclose(w, w1)) \
                and np.abs(np.subtract(p, p1)).max() <= 1e-6 * max(float(np.ptp(p1, axis=0).max()), 1e-300):
            return i
    return None


def note_tangent(ob, crv, S, opts, crossing):
    """Project Tangent made ob from the curve crv: its handles start from there."""
    run = _tangent.get("run", 0) + 1
    _tangent.clear()
    _tangent.update(name=ob.name, run=run, crv=crv, S=S, crossing=crossing, seen=[(_shape(ob), dict(opts))])


def note_section(op, items, made):
    """Curve Section cut the curves `items` [(name, the curve before, where it was picked, fraction of its parameters)]; made: its results,
    the first one carries the markers."""
    from .units import mm_per_unit
    run = _section.get("run", 0) + 1
    _section.clear()
    _section.update(run=run, name=made[0].name, mode=op.mode, slice=op.slice_type, criterion=op.criterion, items=items,
                    value=op.parameter if op.criterion == "PARAMETER" else op.distance, mm=mm_per_unit(bpy.context.scene),
                    made=[o.name for o in made], seen=[])
    _section["seen"].append((_results(), [i[3] for i in items]))


def _results():
    """The results of the last Curve Section as they stand: a curve's shape, a point's place; None: one is gone."""
    obs = [bpy.data.objects.get(n) for n in _section["made"]]
    if any(o is None for o in obs):
        return None
    return [_shape(o) if "sc_curve" in o else (0, (), None, (tuple(o.location),)) for o in obs]


def _same(a, b):
    """Two curves (`_shape`) are equal to 1e-6 of their size."""
    (d, k, w, p), (d1, k1, w1, p1) = a, b
    return (d, len(k), len(p), w is None) == (d1, len(k1), len(p1), w1 is None) and np.allclose(k, k1) and (w is None or np.allclose(w, w1)) \
        and np.abs(np.subtract(p, p1)).max() <= 1e-6 * max(float(np.ptp(p1, axis=0).max()), 1e-3 / _section["mm"])


def _sectioned(ob):
    """Which state of the last Curve Section its results stand in (after an undo an earlier one); None: ob is not from it, or changed."""
    if ob is None or _section.get("name") != ob.name:
        return None
    now = _results()
    if now is None:
        return None
    return next((i for i in range(len(_section["seen"]) - 1, -1, -1) if all(_same(a, b) for a, b in zip(now, _section["seen"][i][0]))), None)


def stamp(ob):
    """What the manipulators of the curve were set up from; None: it has none."""
    from .history import _json
    i = _sectioned(ob)
    if i is not None:
        return "SECTION", _section["run"], i
    spec = _json(ob, "sc_build")
    if spec and spec.get("tool") == "TRIM" and "range" in spec:
        src = bpy.data.objects.get(spec["source"])
        return ("RANGE", ob["sc_build"], _shape(src)) if src is not None else None
    if spec and spec.get("tool") == "FIT":              # (not a fit through several joined curves)
        out = []
        for o in _run_of(ob):
            sp = _json(o, "sc_build")
            src = bpy.data.objects.get(sp["surfaces"][0] if sp.get("edge") else sp["curves"][0]) if sp.get("edge") or len(sp["curves"]) == 1 else None
            if src is None:
                return None
            out.append((o.name, o["sc_build"], _edge_state(src) if sp.get("edge") else _shape(src)))
        return "FIT", tuple(out)
    i = _seen(ob)                                       # (changed since by something else: no handles)
    return None if i is None else ("TANGENT", _tangent["run"], i)


def model(ob):
    kind = stamp(ob)[0]
    if kind == "SECTION":
        return Section(_section, _sectioned(ob))
    if kind == "FIT":
        obs = _run_of(ob)
        return Fits(obs) if len(obs) > 1 else Fit(ob, json.loads(ob["sc_build"]))
    if kind == "RANGE":
        return Range(ob, json.loads(ob["sc_build"]))
    return Tangent(ob, _tangent)
