# SPDX-License-Identifier: GPL-3.0-or-later
"""In-canvas manipulators of Surface From Mesh and Combine Surfaces (and, through curveman.py, of three curve tools).

They stand in the view after the tool was run from the palette (or redone from its options window) with Create History
on; Query Edit on the surface brings them back.

Surface From Mesh, Simple surface / Match mesh boundaries: a dot at each corner of the patch (the last dragged one yellow);
drag one anywhere over the mesh, beside it along the border. The blue lines show the patch's edges meanwhile.
Surface From Mesh, Theoretical surface: a frame with two arrows (U, V) and an arc between them: each of them turns the
plane about its normal (a typed angle in degrees + Enter too); a click on the small square in the middle sets it back.
Combine Surfaces: an arrow at the middle of each edge extends it (inwards: cuts it back), or type the value: as Alias'
Extend a part of the parameter range, -0.25 .. 3; the U / V degree labels: drag sideways or type 2 .. 9; a click on the
blue normal arrow turns the result round. A result from before v0.421.0 (its history without Alias' fit rule) keeps its
fit and its Extend lengths: no arrows at its edges, the degrees and the normal arrow work.

Esc, Enter, right click, picking something else or another tool ends them. Every change is an undo step of its own,
rebuilds the surface from its history and is written into the tool's options, so the options window and a redo keep it.

As Alias 2027.1 (alias_check/SURFACE_FROM_MESH_2027.md): where Surface From Mesh's corners go and what each part of the
Theoretical plane's handle does. Known of Combine Surfaces: it has extend and degree manipulators and its
normal arrow flips by a click (Alias' help). How they look in detail, the handles' places, the sideways drag for a degree and the
typed values are Surfcore's.

The geometry and the hit tests take a region (width, height) and a region_3d (its matrices) and need no window.
"""
import json
import math

import bpy
import numpy as np

from .profileman import KEYS, _tag_redraw

DOT_PX = 11.0                  # how near (pixels) the mouse must be
LINE_PX = 8.0
ARROW_PX = 110.0               # the plane's arrows
ARC_PX = 70.0                  # the plane's arc (radius)
FRAME_PX, HOME_PX = 40.0, 6.0  # half the plane's frame and its small square
EXT_PX = 46.0                  # the extend arrows
BOX_PX = (30.0, 12.0)          # half a degree label
DEG_PER_PX = 0.25              # a turning handle seen on edge, as Construction > Plane's
PX_PER_DEGREE = 25.0           # a degree label dragged sideways
BLUE = (0.25, 0.5, 1.0, 1.0)
RED = (1.0, 0.2, 0.15, 1.0)
GREEN = (0.2, 0.85, 0.25, 1.0)
YELLOW = (1.0, 0.85, 0.1, 1.0)
WHITE = (1.0, 1.0, 1.0, 1.0)
GREY = (0.7, 0.7, 0.7, 0.8)

_state = {"name": "", "model": None, "stamp": None, "sel": None, "typed": "", "drag": None, "handler": None,
          "running": False, "note": ""}
_made = {}                     # operator -> the surface its last run made


# --------------------------------------------------------------------------- the view

def to_px(region, rv3d, P):
    """Screen points (n, 2) of world points and their depth weights; NaN behind the view."""
    H = np.c_[np.asarray(P, dtype=float).reshape(-1, 3), np.ones(np.size(P) // 3)] @ np.array(rv3d.perspective_matrix).T
    w = np.where(H[:, 3] > 1e-12, H[:, 3], np.nan)
    return np.stack([(H[:, 0] / w + 1) * 0.5 * region.width, (H[:, 1] / w + 1) * 0.5 * region.height], axis=1), w


def px_size(region, rv3d, x):
    """World length of one pixel at x."""
    right = np.array(rv3d.view_matrix)[0, :3]
    for e in (right, -right):
        Q = to_px(region, rv3d, [x, x + e])[0]
        d = float(np.linalg.norm(Q[1] - Q[0]))
        if np.isfinite(d) and d > 1e-12:
            return 1.0 / d
    return 1.0


def view_ray(region, rv3d, mouse):
    """(origin, unit direction) of the view ray through the mouse."""
    from .viewmath import region_2d_to_origin_3d, region_2d_to_vector_3d
    v = np.array(region_2d_to_vector_3d(region, rv3d, mouse), dtype=float)
    return np.array(region_2d_to_origin_3d(region, rv3d, mouse), dtype=float), v / np.linalg.norm(v)


def seg_near(Q, mouse, closed=False):
    """(pixels, segment, share of it on the screen) of a screen polyline nearest the mouse."""
    Q = np.asarray(Q, dtype=float)
    A, B = (Q, np.roll(Q, -1, axis=0)) if closed else (Q[:-1], Q[1:])
    D, m = B - A, np.asarray(mouse, dtype=float)
    t = np.clip(((m - A) * D).sum(axis=1) / np.maximum((D * D).sum(axis=1), 1e-12), 0.0, 1.0)
    d = np.linalg.norm(A + t[:, None] * D - m, axis=1)
    d = np.where(np.isfinite(d), d, np.inf)
    i = int(np.argmin(d))
    return float(d[i]), i, float(t[i]) if np.isfinite(d[i]) else 0.0


def turned(region, rv3d, c, e1, e2, start, mouse):
    """The angle (degrees, from e1 towards e2) the mouse went round c in the plane of e1 and e2; that plane seen on
    edge: 0.25 degree per pixel, up and right positive, the larger movement counts."""
    n, out = np.cross(e1, e2), []
    for q in (start, mouse):
        o, v = view_ray(region, rv3d, q)
        den = float(v @ n)
        if abs(den) < 0.12:
            dx, dy = mouse[0] - start[0], mouse[1] - start[1]
            return DEG_PER_PX * (dx if abs(dx) > abs(dy) else dy)
        p = o + v * (float((c - o) @ n) / den) - c
        out.append(math.atan2(float(p @ e2), float(p @ e1)))
    return (math.degrees(out[1] - out[0]) + 180.0) % 360.0 - 180.0


def mm():
    from .units import mm_per_unit
    return mm_per_unit(bpy.context.scene)


def _nearest(found):
    """The key of the nearest handle: found = [(key, pixels away, reach)]."""
    near = [(d / r, i) for i, (_k, d, r) in enumerate(found) if d < r]
    return found[min(near)[1]][0] if near else None


# --------------------------------------------------------------------------- Surface From Mesh: the corners

class Corners:
    """The corners of a Simple surface / Match mesh boundaries patch."""
    status = "Surface From Mesh: drag a corner of the patch over the mesh; Esc, Enter or right click: done"
    types = False

    def __init__(self, ob, spec):
        from . import meshfit, quicksrf
        self.qs, self.mode = quicksrf, spec["mode"]
        self.mesh, self.area = meshfit.srfmesh_area(spec)
        P = meshfit.srfmesh_corners(spec, self.mesh)
        self.P = self.area.V[self.area.loops[0][quicksrf.corners(self.area)]] if P is None else \
            quicksrf.place_corners(self.area, P, self.mode)[0]
        self.edges = quicksrf.patch_edges(self.area, self.mode, pts=self.P)

    def hit(self, region, rv3d, mouse):
        Q = to_px(region, rv3d, self.P)[0]
        return _nearest([(("CORNER", i), float(np.hypot(*(q - mouse))), DOT_PX) for i, q in enumerate(Q)])

    def at(self, region, rv3d, mouse):
        """The place for a corner under the mouse: on the mesh, beside it on its border."""
        from mathutils import Vector
        a = self.area
        o, v = view_ray(region, rv3d, mouse)
        if not rv3d.is_perspective:                      # start in front of the mesh
            o = o + v * (float((a.c - o) @ v) - 2.0 * a.size)
        h = a.bvh.ray_cast(Vector(o - a.c), Vector(v))[0]
        if h is not None:
            return np.array(h, dtype=float) + a.c
        B = a.V[a.loops[0]]
        Q, w = to_px(region, rv3d, B)
        _d, i, s = seg_near(Q, mouse, closed=True)
        j = (i + 1) % len(B)
        t = (s / w[j]) / ((1 - s) / w[i] + s / w[j])     # the share in the world, not on the screen
        return B[i] + t * (B[j] - B[i])

    def start(self, key, mouse):
        return {"P": self.P.copy(), "edges": self.edges}

    def move(self, drag, region, rv3d, mouse):
        P, i = self.P.copy(), drag["key"][1]
        grab = to_px(region, rv3d, drag["P"][i:i + 1])[0][0] - drag["from"]          # kept while dragging, as Alias
        P[i] = self.at(region, rv3d, tuple(map(float, np.asarray(mouse) + grab)))
        self.edges = self.qs.patch_edges(self.area, self.mode, pts=P)        # ValueError: it stays where it was
        self.P = self.qs.place_corners(self.area, P, self.mode)[0]

    def cancel(self, drag):
        self.P, self.edges = drag["P"], drag["edges"]

    def into(self, spec):
        M = np.linalg.inv(np.array(self.mesh.matrix_world))
        return {**spec, "corners": (self.P @ M[:3, :3].T + M[:3, 3]).tolist()}

    @staticmethod
    def options(spec):
        return {"corners": json.dumps(spec["corners"]) if spec.get("corners") else ""}

    def picture(self, region, rv3d, sel, typed):
        out = [("line", to_px(region, rv3d, E)[0], BLUE, 1.5) for E in self.edges]
        for i, q in enumerate(to_px(region, rv3d, self.P)[0]):
            out.append(("dot", q, 6.0, YELLOW if sel == ("CORNER", i) else GREEN))
        return out


# --------------------------------------------------------------------------- Surface From Mesh: the Theoretical plane

class Plane:
    """The plane of a Theoretical surface. As Alias every part of the handle turns it about its normal (Turn); Tilt U
    and Tilt V (quicksrf.turn_matrix) are Surfcore's options, in the options window only."""
    status = ("Surface From Mesh: drag the arrows, the frame or the arc to turn the plane, or click one and type degrees + "
              "Enter; click the small square: back to the start; Esc, Enter or right click: done")
    types = True

    def __init__(self, ob, spec):
        from . import meshfit, quicksrf
        self.qs, self.area = quicksrf, meshfit.srfmesh_area(spec)[1]
        self.set(spec.get("turn") or (0.0, 0.0, 0.0))

    def set(self, turn):
        """Take the angles; ValueError (and the old ones kept) when the area would stand on edge in the plane."""
        a = self.area
        try:
            self.base = self.qs.plane_frame(a, turn)
        except ValueError:
            self.qs.plane_frame(a, self.turn)
            raise
        self.turn = tuple(round(float(x), 6) + 0.0 for x in turn)
        Q, z = a.plan(a.V), (a.V - a.c) @ a.n
        lo, hi = Q.min(axis=0), Q.max(axis=0)
        e = self.qs.MARGIN * (hi - lo)
        lo, hi, z = lo - e, hi + e, float(z.mean())
        at = lambda x, y: a.c + x * a.a + y * a.b + z * a.n
        self.c = at(*(0.5 * (lo + hi)))
        self.box = np.array([at(x, y) for x, y in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]),
                                                   (lo[0], lo[1]))])

    def handles(self, px):
        """The arrows' tips, the arc's points, the frame and the small square for a pixel size px."""
        a = self.area
        w = np.radians(np.linspace(0, 90, 19))[:, None]
        square = lambda r: np.array([self.c + r * px * (x * a.a + y * a.b)
                                     for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))])
        return {"U": self.c + ARROW_PX * px * a.a, "V": self.c + ARROW_PX * px * a.b,
                "ARC": self.c + ARC_PX * px * (np.cos(w) * a.a + np.sin(w) * a.b),
                "FRAME": square(FRAME_PX), "HOME": square(HOME_PX)}

    def hit(self, region, rv3d, mouse):
        H = self.handles(px_size(region, rv3d, self.c))
        c = to_px(region, rv3d, [self.c])[0][0]
        if float(np.hypot(*(c - mouse))) < HOME_PX + 3:
            return ("HOME", 0)
        found = []
        for k in ("U", "V"):
            Q = to_px(region, rv3d, [self.c + 0.3 * (H[k] - self.c), H[k]])[0]
            found.append(((k, 0), seg_near(Q, mouse)[0], LINE_PX))
        for k in ("ARC", "FRAME"):
            found.append(((k, 0), seg_near(to_px(region, rv3d, H[k])[0], mouse)[0], LINE_PX))
        return _nearest(found)

    def click(self, key):
        """The small square: the plane as the tool takes it."""
        if key[0] != "HOME":
            return False
        self.set((0.0, 0.0, 0.0))
        return True

    def start(self, key, mouse):
        a = self.area
        return {"turn": self.turn, "axes": (a.a, a.b, a.n), "c": self.c, "mouse": mouse}

    def move(self, drag, region, rv3d, mouse):
        e1, e2, _n = drag["axes"]
        w = math.radians(turned(region, rv3d, drag["c"], e1, e2, drag["mouse"], mouse))
        c, s = math.cos(w), math.sin(w)
        T = np.eye(3) + (c - 1) * (np.outer(e1, e1) + np.outer(e2, e2)) + s * (np.outer(e2, e1) - np.outer(e1, e2))
        self.set(self.qs.turn_angles(self.base.T @ T @ np.stack(drag["axes"], axis=1)))

    def cancel(self, drag):
        self.set(drag["turn"])

    def typed(self, key, x):
        if abs(x) > 180.0:
            raise ValueError("Turn goes from -180 to 180 degrees")
        self.set([x, *self.turn[1:]])

    def into(self, spec):
        out = {k: v for k, v in spec.items() if k != "turn"}
        return {**out, "turn": list(self.turn)} if any(self.turn) else out

    @staticmethod
    def options(spec):
        return dict(zip(("turn", "tilt_u", "tilt_v"), spec.get("turn") or (0.0, 0.0, 0.0)))

    def picture(self, region, rv3d, sel, typed):
        px = px_size(region, rv3d, self.c)
        H = self.handles(px)
        pxs = {k: to_px(region, rv3d, [self.c, P] if k in "UV" else P)[0] for k, P in H.items()}
        out = [("line", to_px(region, rv3d, self.box)[0], GREY, 1.0)]
        for k, rgba in (("FRAME", GREY), ("HOME", YELLOW), ("U", RED), ("V", GREEN), ("ARC", BLUE)):
            rgba = WHITE if sel == (k, 0) else rgba
            out.append(("line", pxs[k], rgba, 2.5))
            if k in "UV":
                out += [("head", pxs[k][0], pxs[k][1], rgba), ("text", pxs[k][1], k, rgba, pxs[k][0])]
        out.append(("text", pxs["ARC"][9], f"Turn {typed}_" if sel and typed else f"Turn {self.turn[0]:.1f}°", BLUE,
                    pxs["U"][0]))
        return out


# --------------------------------------------------------------------------- Combine Surfaces

class Combined:
    """Combine Surfaces' result: its edges' extensions, the degrees and the normal arrow."""
    status = ("Combine Surfaces: drag an edge's arrow (extend, inwards: cut back) or a degree label (sideways), or click "
              "one and type a part (-0.25 .. 3) / a degree + Enter; click the normal arrow: turn round; Esc, Enter or right "
              "click: done")
    types = True

    def __init__(self, ob, spec):
        from . import meshfit, surftools
        self.mf, self.st = meshfit, surftools
        self.spec, self.o = spec, dict(spec["opts"])     # (with the fit's rule, kept as it is)
        self.parts = self.o.get("rule") == meshfit.COMBINE_RULE      # Extend as parts of the range
        if not self.parts:
            self.status = ("Combine Surfaces (made by an older version: run the tool again to extend it here): drag a degree "
                           "label or type a degree + Enter; click the normal arrow: turn round; Esc, Enter or right click: done")
        self.S = surftools.surface_world(ob.name)
        self.base = None                                 # the surface before Extend and Flip Normal
        self.lines = []                                  # the extended surface's lines while an arrow is dragged
        self.length = None                               # and how far its edge has moved

    def fitted(self):
        """The surface before Extend and Flip Normal."""
        if self.base is None:
            zero = {k: 0.0 for _e, k in self.mf.COMBINE_EDGES}
            self.base = self.mf.combine_compute([self.st.surface_world(n) for n in self.spec["surfaces"]],
                                                {**self.o, **zero, "flip_normal": False})[0]
        return self.base

    def amounts(self, o):
        """The options' Extend values by edge ("u0" .. "v1"), as combinefit.extend_ends takes them."""
        return {edge.lower(): o[self.ext_key(i)] for i, (edge, _k) in enumerate(self.mf.COMBINE_EDGES)}

    def shape(self, o):
        """The result for the options o (the fit itself unchanged), as combine_compute builds it."""
        from .combinefit import extend_ends
        S, ext = self.fitted(), self.amounts(o)
        if any(ext.values()):
            S = extend_ends(S, **ext)
        if o.get("flip_normal"):
            from .surfedit import reverse_u
            S = reverse_u(S)
        return S

    def track(self, i):
        """(values, points): where the middle of Edge i + 1 lies for each value of its extension."""
        from . import sc
        from .combinefit import EXTEND_MAX, EXTEND_MIN, extend_ends
        S, ext = self.fitted(), self.amounts(self.o)
        edge = self.mf.COMBINE_EDGES[i][0].lower()
        xs = np.linspace(EXTEND_MIN, EXTEND_MAX, 1301)
        (a, b), (c, d) = ((k[p], k[-p - 1]) for p, k in ((S[0], S[2]), (S[1], S[3])))
        if edge[0] == "u":
            mid = 0.5 * (c + d + (ext["v1"] - ext["v0"]) * (d - c))
            uv = [(a - x * (b - a) if edge == "u0" else b + x * (b - a), mid) for x in xs]
            whole = {**ext, "u0": 0.0, "u1": 0.0}
        else:
            mid = 0.5 * (a + b + (ext["u1"] - ext["u0"]) * (b - a))
            uv = [(mid, c - x * (d - c) if edge == "v0" else d + x * (d - c)) for x in xs]
            whole = {**ext, "v0": 0.0, "v1": 0.0}
        return xs, np.array(sc.surface_eval(extend_ends(S, **{**whole, edge: EXTEND_MAX}), uv)[0], dtype=float)

    def ext_key(self, i):
        """The option of edge i's extension (Edge 1 .. 4 = 0 .. 3); Lock U / V: Edge 3 / 4 use Edge 1's / 2's."""
        if i == 2 and self.o["lock_u"]:
            return "ext_1"
        if i == 3 and self.o["lock_v"]:
            return "ext_2"
        return self.mf.COMBINE_EDGES[i][1]

    def degrees(self):
        """[(option, text, its value)] of the degree labels."""
        if self.o["spans_mode"] != "EXPLICIT":
            return [("degree", "Degree", self.o["degree"])]
        return [("u_degree", "U", self.o["u_degree"]), ("v_degree", "V", self.o["v_degree"])]

    def edge_frame(self, i):
        """(middle of Edge i + 1, outward direction) on the result shown."""
        from .extendfree import surface_edge_frame
        edge = self.mf.COMBINE_EDGES[i][0]
        if self.o.get("flip_normal"):                    # U was reversed after the edges got their numbers
            edge = {"U0": "U1", "U1": "U0"}.get(edge, edge)
        return surface_edge_frame(self.S, edge)

    def handles(self, region, rv3d):
        """{"EXT": 4 x (middle, tip) (none on an older result), "DEG": label points, "NORMAL": (foot, tip)} in the world."""
        from . import sc
        ext = []
        for i in range(4 if self.parts else 0):
            m, d = self.edge_frame(i)
            px = px_size(region, rv3d, m)
            ext.append((m + 8 * px * d, m + EXT_PX * px * d))
        (u0, u1), (v0, v1) = ((k[d], k[-d - 1]) for d, k in ((self.S[0], self.S[2]), (self.S[1], self.S[3])))
        uv = [(u0 + a * (u1 - u0), v0 + b * (v1 - v0)) for a, b in ((0.5, 0.22), (0.22, 0.5))]
        deg = np.array(sc.surface_eval(self.S, uv)[0], dtype=float)[:len(self.degrees())]
        return {"EXT": ext, "DEG": deg, "NORMAL": self.mf.edge_labels(self.S)[1]}

    def hit(self, region, rv3d, mouse):
        H = self.handles(region, rv3d)
        found = [(("EXT", i), seg_near(to_px(region, rv3d, E)[0], mouse)[0], LINE_PX) for i, E in enumerate(H["EXT"])]
        found.append((("NORMAL", 0), seg_near(to_px(region, rv3d, H["NORMAL"])[0], mouse)[0], LINE_PX))
        for i, q in enumerate(to_px(region, rv3d, H["DEG"])[0]):
            found.append((("DEG", i), float(np.max(np.abs(q - mouse) / BOX_PX)), 1.0))
        return _nearest(found)

    def click(self, key):
        """A handle that acts on a click: the normal arrow. True: changed."""
        if key[0] != "NORMAL":
            return False
        self.o["flip_normal"] = not self.o.get("flip_normal")
        return True

    def start(self, key, mouse):
        d = {"o": dict(self.o), "S": self.S, "mouse": mouse}
        if key[0] == "EXT":
            d["track"], d["x"] = self.track(key[1]), self.o[self.ext_key(key[1])]
        return d

    def move(self, drag, region, rv3d, mouse):
        kind, i = drag["key"]
        if kind == "DEG":
            name, _t, _v = self.degrees()[i]
            self.o[name] = self._degree(name, drag["o"][name] + round((mouse[0] - drag["mouse"][0]) / PX_PER_DEGREE))
            return
        # the edge's middle follows the mouse (kept off it as far as at the press) along its track
        xs, P = drag["track"]
        Q = to_px(region, rv3d, P)[0]
        near = lambda x: int(np.argmin(np.abs(xs - x)))
        x0 = drag["o"][self.ext_key(i)]
        j = near(x0)
        a, b = max(j - 20, 0), min(j + 20, len(xs) - 1)
        seen = float(np.linalg.norm(Q[b] - Q[a])) * px_size(region, rv3d, P[j])
        if not seen > 0.05 * float(np.linalg.norm(P[b] - P[a])):
            raise ValueError("the arrow points at you: turn the view, or type the value")
        q = [np.interp(x0, xs, Q[:, c]) + mouse[c] - drag["mouse"][c] for c in (0, 1)]
        d = np.linalg.norm(Q - q, axis=1)
        d = np.where(np.isfinite(d), d, np.inf)
        j = near(drag["x"])                              # from where it is, downhill (a far extension may curl back)
        while 0 < j and d[j - 1] < d[j]:
            j -= 1
        while j + 1 < len(xs) and d[j + 1] < d[j]:
            j += 1
        a, b = max(j - 1, 0), min(j + 2, len(xs))
        _d, n, t = seg_near(Q[a:b], q)
        drag["x"] = round(float(xs[a + n] + t * (xs[a + n + 1] - xs[a + n])), 4) + 0.0
        self.extend(i, drag["x"])
        L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        self.length = float(np.interp(drag["x"], xs, L) - np.interp(0.0, xs, L))

    @staticmethod
    def _degree(name, x):
        lo, hi = (2, 7) if name == "degree" else (2, 9)      # (Alias refuses degree 1)
        return int(min(max(x, lo), hi))

    def extend(self, i, x):
        """Edge i + 1 extended by the part x of the parameter range (Alias: -0.25 .. 3)."""
        from .combinefit import EXTEND_MAX, EXTEND_MIN
        from .extendfree import edge_points
        if not EXTEND_MIN <= x <= EXTEND_MAX:
            raise ValueError(f"Extend goes from {EXTEND_MIN:g} to {EXTEND_MAX:g} (parts of the parameter range)")
        o = {**self.o, self.ext_key(i): float(x)}
        S = self.shape(o)
        self.o, self.S = o, S
        self.lines = [edge_points(S, e, 24) for e in ("V0", "U1", "V1", "U0")]

    def cancel(self, drag):
        self.o, self.S, self.lines, self.length = drag["o"], drag["S"], [], None

    def typed(self, key, x):
        if key[0] == "EXT":
            self.extend(key[1], x)
        elif key[0] == "DEG":
            name = self.degrees()[key[1]][0]
            if x != self._degree(name, x):
                raise ValueError("the degree is a whole number from 2 to " + ("7" if name == "degree" else "9"))
            self.o[name] = int(x)

    def into(self, spec):
        return {**spec, "opts": self.o}

    @staticmethod
    def options(spec):
        o = spec["opts"]
        out = {k: o[k] for k in ("ext_1", "ext_2", "ext_3", "ext_4", "u_degree", "v_degree", "degree", "flip_normal")
               if k in o}
        return {**out, "sc_applied": json.dumps(o)}      # (Auto Update off: the options last applied)

    def picture(self, region, rv3d, sel, typed):
        H = self.handles(region, rv3d)
        out = [("line", to_px(region, rv3d, L)[0], BLUE, 1.5) for L in self.lines]
        for i, E in enumerate(H["EXT"]):
            on = sel == ("EXT", i)
            rgba, Q = WHITE if on else YELLOW, to_px(region, rv3d, E)[0]
            x = self.o[self.ext_key(i)]
            text = f" {typed}_" if on and typed else f"  {x:.4g}" if abs(x) > 1e-9 else ""
            if on and self.length is not None:           # (while it is dragged)
                text += f"  ({self.length * mm():.4g} mm)"
            out += [("line", Q, rgba, 2.5), ("head", Q[0], Q[1], rgba), ("text", Q[1], f"Edge {i + 1}{text}", rgba, Q[0])]
        if not self.parts:                               # the edges' names only
            c = to_px(region, rv3d, H["NORMAL"][:1])[0][0]
            out += [("text", to_px(region, rv3d, [p])[0][0], name, GREY, c)
                    for name, p in self.mf.edge_labels(self.S, bool(self.o.get("flip_normal")))[0]]
        for i, (q, (_n, name, v)) in enumerate(zip(to_px(region, rv3d, H["DEG"])[0], self.degrees())):
            on = sel == ("DEG", i)
            out.append(("label", q, f"{name} {typed + '_' if on and typed else v}", WHITE if on else YELLOW))
        Q = to_px(region, rv3d, H["NORMAL"])[0]
        return out + [("line", Q, BLUE, 3.0), ("head", Q[0], Q[1], BLUE)]


# --------------------------------------------------------------------------- the surface edited

def _spec(ob):
    from .history import history_spec
    return history_spec(ob)


def _model_of(spec):
    tool = spec.get("tool") if spec else None
    if tool == "SRFMESH":
        return Plane if spec["mode"] == "THEORETICAL" else Corners
    return Combined if tool == "COMBINE" and "opts" in spec else None


def has_manips(ob):
    if _is_curve(ob):
        from .curveman import stamp
        return stamp(ob) is not None
    return _model_of(_spec(ob)) is not None


def _is_curve(ob):
    """What curveman.py has the manipulators of (Curve Section also leaves points)."""
    return ob is not None and ("sc_curve" in ob or "sc_curve_point" in ob)


def _stamp(ob):
    """What the manipulators were set up from: the history and where its inputs stand (None: something is gone)."""
    from .surftools import BUILD_KEY
    if _is_curve(ob):
        from .curveman import stamp
        return stamp(ob)
    spec = _spec(ob)
    if _model_of(spec) is None:
        return None
    obs = [bpy.data.objects.get(n) for n in spec.get("meshes", []) + spec["surfaces"]]
    if not obs or any(o is None for o in obs):
        return None
    return ob[BUILD_KEY], tuple(tuple(x for row in o.matrix_world for x in row) for o in obs)


def load(name):
    """Take the surface `name` as the one the manipulators edit. False: it has none."""
    ob = bpy.data.objects.get(name)
    stamp = _stamp(ob)
    if stamp is None:
        return False
    if _is_curve(ob):
        from .curveman import model
        made_ = model(ob)
    else:
        spec = _spec(ob)
        made_ = _model_of(spec)(ob, spec)
    _state.update(name=ob.name, model=made_, stamp=stamp, sel=None, typed="", drag=None, note="")
    return True


def shown(name):
    """The manipulators are drawn on the surface `name` (Combine Surfaces then leaves its edge labels to them)."""
    return _state["running"] and _state["name"] == name


def write_options(context, ob, values):
    """Write the values into the last operation's options, if that operation made ob, and into its metadata."""
    from . import metadata
    ops = context.window_manager.operators
    if not ops or _made.get(ops[-1].bl_idname) != ob.name:
        return False
    for k, v in values.items():
        setattr(ops[-1].properties, k, v)
    from .floatopts import accept_values
    accept_values(context.window_manager)                # written by code: no redo
    data = metadata.read(ob)
    if data is not None:                                 # Create Metadata: the settings of what stands there now
        from .units import to_metres
        old, lengths = data.get("options", {}), getattr(type(ops[-1]), "_sc_length_defaults", {})
        old.update({k: to_metres(v, context.scene) if k in lengths else v for k, v in values.items() if k in old})
        ob[metadata.META_KEY] = json.dumps(data)
    return True


def _options(ob):
    """The tool's options as the manipulators on ob stand."""
    return _state["model"].options() if _is_curve(ob) else _state["model"].options(_spec(ob))


def apply(context, what="Manipulator"):
    """Rebuild the surface with the manipulators' values: its history, the tool's options, an undo step. False (and
    the old values back) when it fails."""
    from .surftools import make_or_update, update_builds_using
    ob = bpy.data.objects.get(_state["name"])
    model, sel = _state["model"], _state["sel"]
    if ob is None or _stamp(ob) is None:
        return False
    note = ""
    try:
        if _is_curve(ob):
            model.write(ob)
        else:
            make_or_update(ob, model.into(_spec(ob)), ob.name, ob.users_collection)
    except (ValueError, np.linalg.LinAlgError) as e:     # nothing was written
        note = f"not changed: {e}"
    load(ob.name)
    _state.update(sel=sel, note=note)
    if note:
        return False
    update_builds_using(ob.name)
    write_options(context, ob, _options(ob))
    try:
        bpy.ops.ed.undo_push(message=what)
    except RuntimeError:                                 # (no undo in this context)
        pass
    return True


def follow(context):
    """After an undo, a redo or an edit elsewhere: take the surface as it stands now. False: it is gone."""
    ob = bpy.data.objects.get(_state["name"])
    if ob is None:
        from .curveman import Fit, Fits, fit_again
        if isinstance(_state["model"], (Fit, Fits)):    # (the click for a further fit undone)
            ob = fit_again(context)
    stamp = _stamp(ob)
    if stamp is None:
        return False
    if stamp != _state["stamp"]:
        try:
            load(ob.name)
        except (ValueError, np.linalg.LinAlgError):
            return False
        from .floatopts import pending
        if not pending(context.window_manager):          # (an option changed just now stands: the tool runs again with it)
            write_options(context, ob, _options(ob))
    return True


# --------------------------------------------------------------------------- mouse and keys

def step(context, kind, value, mouse, region, rv3d, shift=False, ctrl=False, alt=False):
    """One event: kind and value as Blender's event type and value; mouse in the region, None outside a 3D view.
    Returns 'USED', 'PASS' (for Blender) or 'END'."""
    model, drag = _state["model"], _state["drag"]
    if drag is not None:
        return _dragging(context, model, drag, kind, value, mouse, region, rv3d)
    if mouse is None or value != 'PRESS' or ctrl or alt:
        return 'PASS'
    if _state["sel"] is not None and model.types and _typing(context, kind):
        return 'USED'
    if kind == 'ESC' and _state["typed"]:
        _state["typed"] = ""
        return 'USED'
    if kind in {'ESC', 'RET', 'NUMPAD_ENTER', 'RIGHTMOUSE'}:
        return 'END'
    if kind != 'LEFTMOUSE' or shift:
        return 'PASS'
    key = model.hit(region, rv3d, mouse)
    _state.update(sel=key, typed="", note="")
    if key is None:
        return 'PASS'
    if key[0] in ("REST", "FIT", "CURVE", "EMPTY"):      # Fit Curve: the rest of the target, another fit, another curve, nothing
        _state["sel"] = None
        if key[0] != "EMPTY":
            model.go(key)
        return 'USED'
    if hasattr(model, "click") and model.click(key):
        _state["sel"] = None
        apply(context, "Flip Normal" if key[0] == "NORMAL" else "Manipulator")
        return 'USED'
    _state["drag"] = {**model.start(key, mouse), "key": key, "from": mouse, "moved": False}
    return 'USED'


def _dragging(context, model, drag, kind, value, mouse, region, rv3d):
    if kind == 'MOUSEMOVE' and mouse is not None:
        if drag["moved"] or math.hypot(mouse[0] - drag["from"][0], mouse[1] - drag["from"][1]) >= 3:
            drag["moved"] = True
            try:
                model.move(drag, region, rv3d, mouse)
                _state["note"] = ""
            except (ValueError, np.linalg.LinAlgError) as e:
                _state["note"] = str(e)
    elif kind in {'ESC', 'RIGHTMOUSE'} and value == 'PRESS':                # the drag undone
        _state["drag"] = None
        model.cancel(drag)
    elif kind == 'LEFTMOUSE' and value == 'RELEASE':
        _state["drag"] = None
        if drag["moved"]:
            apply(context)
    return 'USED'


def _typing(context, kind):
    """A value typed for the picked handle: digits, '.', '-', Backspace, Enter. True: used."""
    if kind in KEYS:
        _state["typed"] += KEYS[kind]
    elif kind == 'BACK_SPACE' and _state["typed"]:
        _state["typed"] = _state["typed"][:-1]
    elif kind in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
        text, _state["typed"] = _state["typed"], ""
        try:
            x = float(text)
        except ValueError:
            _state["note"] = f"not a number: {text}"
            return True
        try:
            _state["model"].typed(_state["sel"], x)
        except (ValueError, np.linalg.LinAlgError) as e:
            _state["note"] = str(e)
        else:
            apply(context)
    else:
        return False
    return True


# --------------------------------------------------------------------------- drawing

def _draw():
    ctx = bpy.context
    if not _state["running"] or _state["model"] is None or ctx.region_data is None:
        return
    if _stamp(bpy.data.objects.get(_state["name"])) is None:
        return
    render(_state["model"].picture(ctx.region, ctx.region_data, _state["sel"], _state["typed"]),
           (ctx.region.width, ctx.region.height))


def render(picture, size):
    """Draw a picture (pixels): ("line", points, colour, width), ("head", from, tip, colour), ("dot", point, radius,
    colour), ("text", point, text, colour, the point it stands away from), ("label", middle, text, colour)."""
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    gpu.state.blend_set('ALPHA')
    lines, flat = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR'), gpu.shader.from_builtin('UNIFORM_COLOR')

    def strip(Q, rgba, width):
        Q = np.asarray(Q, dtype=float)
        lines.bind()
        lines.uniform_float("viewportSize", size)
        lines.uniform_float("lineWidth", width)
        lines.uniform_float("color", rgba)
        ok = np.isfinite(Q).all(axis=1)
        pos = [(float(p[0]), float(p[1]), 0.0) for i in range(len(Q) - 1) if ok[i] and ok[i + 1] for p in (Q[i], Q[i + 1])]
        if pos:
            batch_for_shader(lines, 'LINES', {"pos": pos}).draw(lines)

    def fan(P, rgba):
        flat.bind()
        flat.uniform_float("color", rgba)
        batch_for_shader(flat, 'TRIS', {"pos": [(float(x), float(y)) for x, y in P]},
                         indices=[(0, i, i + 1) for i in range(1, len(P) - 1)]).draw(flat)

    def write(x, y, text, rgba):
        blf.color(0, *rgba)
        blf.position(0, float(x), float(y), 0)
        blf.draw(0, text)
    blf.size(0, 13)
    for item in picture:
        kind = item[0]
        if kind == "line":
            strip(*item[1:])
            continue
        if not np.isfinite(np.asarray(item[1], dtype=float)).all():
            continue
        q = np.asarray(item[1], dtype=float)
        if kind == "head":
            d = np.asarray(item[2], dtype=float) - q
            n = float(np.linalg.norm(d))
            if np.isfinite(n) and n > 1e-6:
                d /= n
                s, tip = np.array((-d[1], d[0])), np.asarray(item[2], dtype=float) + 3 * d
                fan([tip, tip - 13 * d + 6 * s, tip - 13 * d - 6 * s], item[3])
        elif kind == "dot":
            w = np.linspace(0, 2 * np.pi, 17)[:-1]
            fan(np.stack([q[0] + item[2] * np.cos(w), q[1] + item[2] * np.sin(w)], axis=1), item[3])
        elif kind == "text":
            d = q - item[4]
            d = d / (np.linalg.norm(d) or 1.0)
            w, h = blf.dimensions(0, item[2])
            write(q[0] + 10 * d[0] - (w if d[0] < -0.3 else w / 2 if d[0] < 0.3 else 0), q[1] + 14 * d[1] - h / 2,
                  item[2], item[3])
        elif kind == "label":
            x, y = BOX_PX
            fan([q + (-x, -y), q + (x, -y), q + (x, y), q + (-x, y)], (0.1, 0.1, 0.1, 0.75))
            w, h = blf.dimensions(0, item[2])
            write(q[0] - w / 2, q[1] - h / 2, item[2], item[3])
    gpu.state.blend_set('NONE')


# --------------------------------------------------------------------------- the modal operator

class SURFCORE_OT_mesh_manip(bpy.types.Operator):
    """Manipulators of Surface From Mesh (corners, plane), Combine Surfaces (extend, degree, normal arrow), Curve & COS Trim
    (Range), Fit Curve and Project Tangent"""
    bl_idname = "surfcore.mesh_manip"
    bl_label = "Surface Manipulators"
    bl_options = {'INTERNAL'}                  # not the last operation: the options window keeps the tool
    surface: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        try:
            ok = load(self.surface)
        except (ValueError, KeyError, np.linalg.LinAlgError) as e:
            self.report({'INFO'}, f"No manipulators: {e}")
            ok = False
        if not ok:
            return {'CANCELLED'}
        _tag_redraw(context)
        if _state["running"]:                  # already on: they take this surface
            return {'FINISHED'}
        self._sid, self._view = prompts._session["id"], None
        _state["running"] = True
        prompts.running(self, lambda c: (stop(), _tag_redraw(c)))     # another tool chosen: they go at once
        _state["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        from .prompts import set_status
        extra = f"   typing: {_state['typed']}" if _state["typed"] else ""
        note = f"   ({_state['note']})" if _state["note"] else ""
        set_status(context, _state["model"].status + extra + note)

    def _alive(self, context):
        from . import prompts
        if self._sid != prompts._session["id"] or context.mode != 'OBJECT' or not follow(context):
            return False                       # another tool was started, or the surface is gone
        sel = {o.name for o in context.selected_objects}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and o.parent}
        return _state["name"] in sel

    def modal(self, context, event):
        from .prompts import _viewport_at, set_status
        if not _state["running"]:
            return {'CANCELLED'}
        res = 'END'
        if self._alive(context):
            at = _viewport_at(context, event)
            mouse = region = rv3d = None
            if at is not None:
                _win, area, region = at
                mouse, rv3d = (event.mouse_x - region.x, event.mouse_y - region.y), region.data
            if _state["drag"] is None:
                self._view = region.as_pointer() if region is not None else None
            elif region is None or region.as_pointer() != self._view:       # dragged into another view
                mouse = None
            before = (_state["sel"], _state["typed"], _state["note"])
            res = step(context, event.type, event.value, mouse, region, rv3d, event.shift, event.ctrl, event.alt)
            if res == 'USED' or before != (_state["sel"], _state["typed"], _state["note"]):
                self._status(context)
                _tag_redraw(context)
        if res == 'END':
            stop()
            set_status(context, None)
            _tag_redraw(context)
            return {'FINISHED'}
        return {'RUNNING_MODAL'} if res == 'USED' else {'PASS_THROUGH'}


def stop():
    if _state["handler"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_state["handler"], 'WINDOW')
        except ValueError:
            pass
    _state.update(running=False, handler=None, model=None, stamp=None, sel=None, typed="", drag=None, note="")


def start(name):
    """Start the manipulators on the surface `name` from a timer (after the tool returned)."""
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area.type == 'VIEW_3D' else None
            if region is None:
                continue
            with ctx.temp_override(window=win, area=area, region=region):
                try:
                    bpy.ops.surfcore.mesh_manip('INVOKE_DEFAULT', surface=name)
                except RuntimeError as e:
                    print(f"surfcore: manipulators: {e}")
            return None
    return None


def start_later(name):
    bpy.app.timers.register(lambda: start(name), first_interval=0.05)


def made(op, ob):
    """Called by the tools when they made the surface ob: from the palette or the options window, its manipulators
    start (only with history: they rebuild it)."""
    _made[op.bl_idname] = ob.name
    if (op.options.is_invoke or op.options.is_repeat) and has_manips(ob):
        start_later(ob.name)


@bpy.app.handlers.persistent
def _on_load(*_args):
    stop()                                     # a file was loaded: the modal operator is gone
    _made.clear()
    from .curveman import _section, _tangent
    _tangent.clear()
    _section.clear()


CLASSES = (SURFCORE_OT_mesh_manip,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
    stop()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
