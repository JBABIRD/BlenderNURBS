# SPDX-License-Identifier: GPL-3.0-or-later
"""In-canvas manipulators of Curve & COS Trim's Range and of Project Tangent.

They stand in the view after the tool was run from the palette (or redone from its options window); Query Edit on a curve
trimmed by Range brings its handles back. The modal operator, the mouse steps and the drawing are meshman.py's.

Curve & COS Trim, Trim Type Range: an arrow at each end of the kept part, dragged along the curve (as Alias 2027.1, where they
are the only way to set the range and show no value; alias_check/CURVE_TRIM_2027.md). With history only (one part, Keep
Originals on).
Project Tangent: the tip of the end tangent drags its length (Scale), the blue arc turns it about the surface normal
(Rotation), the green arc about the surface's U direction (Tangent Angle, as Alias' green arc); a typed value + Enter too.
One curve at a time. Known of Alias' handles: "Select a handle to adjust", and the green arc; the other places, sizes and the
typed values are Surfcore's.

The geometry and the hit tests take a region (width, height) and a region_3d (its matrices) and need no window.
"""
import json

import bpy
import numpy as np

from .meshman import ARROW_PX, BLUE, DOT_PX, EXT_PX, GREEN, LINE_PX, WHITE, YELLOW, _nearest, px_size, seg_near, to_px, turned

ROT_PX, ANGLE_PX, ARC_DEG = 0.75 * ARROW_PX, 0.55 * ARROW_PX, 40.0      # the arcs: radius, half their length
_tangent = {}                  # the last Project Tangent of one curve: what it was made from


class Range:
    """Start and End of Curve & COS Trim's Range (fractions of the source curve's parameter range)."""
    status = "Curve & COS Trim: drag the arrows along the curve to trim a region; Esc, Enter or right click: done"
    types = False
    GAP = 1e-3

    def __init__(self, ob, spec):
        from .curveedit import _at, _sc, world
        self.crv = world(bpy.data.objects[spec["source"]])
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

    def hit(self, region, rv3d, mouse):
        return _nearest([(("END", i), seg_near(to_px(region, rv3d, E)[0], mouse)[0], DOT_PX) for i, E in enumerate(self.arrows(region, rv3d))])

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


def stamp(ob):
    """What the manipulators of the curve were set up from; None: it has none."""
    from .history import _json
    spec = _json(ob, "sc_build")
    if spec and spec.get("tool") == "TRIM" and "range" in spec:
        src = bpy.data.objects.get(spec["source"])
        return ("RANGE", ob["sc_build"], _shape(src)) if src is not None else None
    i = _seen(ob)                                       # (changed since by something else: no handles)
    return None if i is None else ("TANGENT", _tangent["run"], i)


def model(ob):
    if stamp(ob)[0] == "RANGE":
        return Range(ob, json.loads(ob["sc_build"]))
    return Tangent(ob, _tangent)
