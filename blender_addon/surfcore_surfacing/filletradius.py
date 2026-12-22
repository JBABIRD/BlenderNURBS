# SPDX-License-Identifier: GPL-3.0-or-later
"""Radius manipulators of a variable Surface Fillet (Alias: Surface Fillet with Variable Fillets on).

As Alias' help describes them: the fillet's guide line (the theoretical intersection of the two surfaces,
blue, parameter 0 .. 1) runs along the fillet, and a radius manipulator sits at each radius point (both
ends and any number between): the fillet's section arc there and the two radius lines from the ball's
centre to the contacts.

- click on the guide line: a new radius point there (with the radius the fillet has there);
- LMB drag a manipulator: its radius; MMB drag: its position along the line (not the ends);
- click a manipulator's arc (white) and type a radius (mm) + Enter; click its radius lines and type a
  position (0 .. 1) + Enter;
- Shift+click a manipulator: remove it (not the ends);
- Esc, or starting another tool, ends the manipulators.

Each change rewrites the fillet's history spec (radius, end_radius, mids), rebuilds it (the inputs are
trimmed again), and writes the points into the Surface Fillet operator's options (Start / End Radius,
More Points), so the options window and a redo keep them.
"""

import json
import math

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

PICK_PX = 10.0                 # how near (pixels) the mouse must be to a manipulator or the guide line
DRAG_PX = 200.0                # LMB drag: the radius grows by e per this many pixels to the right
GUIDE_RGBA = (0.25, 0.5, 1.0, 1.0)
MANIP_RGBA = (1.0, 0.85, 0.1, 1.0)
SEL_RGBA = (1.0, 1.0, 1.0, 1.0)

_state = {"fillet": None, "stations": None, "points": None, "sel": None, "typed": "", "drag": None,
          "handlers": [], "running": False, "note": ""}


# --------------------------------------------------------------------------- the radius law (as surfcore::build::radius_law)

def _law_coefficients(pts, two_linear=True):
    """Positions, radii and the slopes, then curvatures at the points of the law through pts (see radius_law). two_linear
    False (Tubular Offset, alias_check/TUBULAR_OFFSET_2027.md): two points with an inner end follow the rule like more points
    (an inner end held flat: two inner points give the quintic step) instead of the straight line."""
    p = sorted((float(a), float(b)) for a, b in pts)
    n = len(p)
    u, f = [a for a, b in p], [b for a, b in p]
    y = [0.0] * (2 * n)
    if n < 2:
        return u, f, y
    h = [max(u[k + 1] - u[k], 1e-12) for k in range(n - 1)]
    rise = [f[k + 1] - f[k] for k in range(n - 1)]
    if n == 2 and (two_linear or not 0.0 < u[0] and not u[1] < 1.0):
        y[0] = y[1] = rise[0] / h[0]
        return u, f, y
    fixed = [None] * (2 * n)
    for i in range(n):
        level = rise[0] == 0.0 if i == 0 else rise[n - 2] == 0.0 if i == n - 1 else rise[i - 1] * rise[i] == 0.0
        inner_end = i in (0, n - 1) and 0.0 < u[i] < 1.0
        if level or inner_end:
            fixed[i] = fixed[n + i] = 0.0
        elif 0 < i < n - 1 and rise[i - 1] * rise[i] < 0.0:
            fixed[i] = 0.0

    def estimate(j):
        if fixed[j] is not None:
            return 0.0
        if j in (0, n - 1):
            return 5.0 / 3.0 * (rise[0] / h[0] if j == 0 else rise[n - 2] / h[n - 2])
        a, b = rise[j - 1] / h[j - 1], rise[j] / h[j]
        return 2.0 * a * b / (a + b) if a * b > 0.0 else 0.0
    for i in range(1, n - 1):
        if rise[i - 1] * rise[i] < 0.0:
            def side(j, hh, dd):
                return 20.0 / 3.0 * (1.0 - estimate(j) * hh / dd / 5.0) * abs(dd) / (hh * hh)
            fixed[n + i] = math.copysign(min(side(i - 1, h[i - 1], rise[i - 1]), side(i + 1, h[i], rise[i])), rise[i])
    stretches = (n - 1) + (u[0] > 0.0) + (u[n - 1] < 1.0)
    parts = 5 if stretches <= 2 else 4
    m = 2 * n
    A, g = np.zeros((m, m)), np.zeros(m)
    for k in range(n - 1):
        hk = h[k]
        for j in range(parts):
            t = (j + 0.5) / parts
            row = np.array([(-36 * t + 96 * t ** 2 - 60 * t ** 3) / hk, 1 - 9 * t + 18 * t ** 2 - 10 * t ** 3,
                            (-24 * t + 84 * t ** 2 - 60 * t ** 3) / hk, 3 * t - 12 * t ** 2 + 10 * t ** 3])
            b = rise[k] * (60 * t - 180 * t ** 2 + 120 * t ** 3) / (hk * hk)
            idx = [k, n + k, k + 1, n + k + 1]
            A[np.ix_(idx, idx)] += np.outer(row, row)
            g[idx] += row * b
    free = [j for j in range(m) if fixed[j] is None]
    fx = np.array([0.0 if v is None else v for v in fixed])
    y = fx.copy()
    if free:
        try:
            y[free] = np.linalg.solve(A[np.ix_(free, free)], -g[free] - A[np.ix_(free, range(m))] @ fx)
        except np.linalg.LinAlgError:
            pass
    return u, f, [float(v) for v in y]


def radius_law(pts, s):
    """The radius at s through the points [(s, r)], as surfcore::build::RadiusLaw (Alias 2027.1's Variable Fillets law,
    notes/m3_variable_law.md): one quintic per stretch, slope and curvature continuous at the points, the least sum of the
    squared second derivative at the middles of the quarters of every stretch (fifths with two stretches), slope 0 at a
    highest / lowest point (its curvature by the rule in build.rs), slope and curvature 0 at a level point and an inner end;
    two points: linear; constant beyond the outer points (the same law the fillet is built with)."""
    u, f, y = _law_coefficients(pts)
    n = len(u)
    if n == 1 or s <= u[0]:
        return f[0]
    if s >= u[-1]:
        return f[-1]
    k = next((k for k in range(n - 1) if s <= u[k + 1]), n - 2)
    h = max(u[k + 1] - u[k], 1e-12)
    t = min(max((s - u[k]) / h, 0.0), 1.0)
    return (f[k] + (f[k + 1] - f[k]) * t ** 3 * (10 - 15 * t + 6 * t * t) + h * y[k] * (t - 6 * t ** 3 + 8 * t ** 4 - 3 * t ** 5)
            + h * y[k + 1] * (-4 * t ** 3 + 7 * t ** 4 - 3 * t ** 5) + 0.5 * h * h * y[n + k] * (t * t - 3 * t ** 3 + 3 * t ** 4 - t ** 5)
            + 0.5 * h * h * y[n + k + 1] * (t ** 3 - 2 * t ** 4 + t ** 5))


# --------------------------------------------------------------------------- the fillet's data

def is_variable_fillet(ob):
    from .surftools import BUILD_KEY
    if ob is None or BUILD_KEY not in ob:
        return False
    try:
        spec = json.loads(ob[BUILD_KEY])
    except ValueError:
        return False
    if spec.get("tool") == "FILLETSET":            # several surfaces on a side: the points along the whole chain
        return bool(spec.get("radii")) and not spec.get("constant")    # (constant Build Theoretical: a constant law)
    return spec.get("tool") == "FILLET" and bool(spec.get("end_radius"))


def spec_points(spec):
    """The radius points [(s, r)] of a variable fillet spec, sorted."""
    if spec.get("radii"):
        return sorted((float(s), float(r)) for s, r in spec["radii"])
    pts = [(0.0, float(spec["radius"]))] + [(float(s), float(r)) for s, r in spec.get("mids", [])]
    return sorted(pts + [(1.0, float(spec["end_radius"]))])


def stations_for(spec, pts):
    """The fillet's stations for these radius points: arrays s, centres, contacts a / b, radii, guide points
    (the theoretical intersection: where the tangent lines at the two contacts meet in the section)."""
    from . import sc
    from .surftools import surface_world
    if spec.get("tool") == "FILLETSET":
        return _set_stations(sc, spec, pts)
    A, B = surface_world(spec["surfaces"][0]), surface_world(spec["surfaces"][1])
    mids = [tuple(p) for p in pts[1:-1]]
    # what the points are: the ball's radius, the sections' Center Radius or the widths of Arc (Chord) / Build Theoretical
    # (Build Theoretical's stations are those of the ball with that width between the tangent lines' contacts)
    kind = spec.get("width") or spec.get("theoretical") or spec.get("kind") or "BALL"
    more = {} if kind == "BALL" else {"kind": kind, "section": str(spec.get("section", "G1_CIRCULAR")).split(":V")[0],
                                      "form": float(spec.get("form", 0.5))}
    st = sc.surface_fillet_variable_stations(A, B, pts[0][1], pts[-1][1], spec["side_a"], spec["side_b"], mids, **more)
    s = np.array([x[0] for x in st])
    C, FA, FB = (np.array([x[k] for x in st]) for k in (1, 2, 3))
    R = np.array([x[4] for x in st])
    na = (C - FA) / R[:, None]
    nb = (C - FB) / R[:, None]
    cos = np.einsum("ij,ij->i", na, nb)
    G = np.where((1.0 + cos)[:, None] > 1e-3, C - R[:, None] * (na + nb) / np.maximum(1.0 + cos, 1e-3)[:, None],
                 0.5 * (FA + FB))
    # the ball's radius / the point's value: the arc drawn for a value is the ball's scaled by it (1 for the ball's radius)
    K = R / np.maximum([radius_law(pts, x) for x in s], 1e-300) if kind != "BALL" else np.ones_like(R)
    return {"s": s, "c": C, "fa": FA, "fb": FB, "r": R, "guide": G, "k": K}


def _set_stations(sc, spec, pts):
    """stations_for a piece of a set fillet (several surfaces on a side): the stations of its chain, position 0 .. 1 along
    the whole chain."""
    from .filletkink import Parts
    from .filletflow import for_core
    from .surftools import _fillet_sets_cached, set_input_loops, surface_world
    surfs = [surface_world(n) for n in spec["surfaces"]]
    na = len(spec["set_a"])
    chain = _fillet_sets_cached(sc, {**spec, "radii": [list(p) for p in pts]}, surfs)[spec["piece"]][1]
    loops = [[[tuple(q[:2]) for q in lp] for lp in lps] for lps in set_input_loops(spec)]
    P = Parts(sc, surfs, na, spec["sides_a"], spec["sides_b"], loops)
    st = sc.surface_fillet_sets_stations(*P.surfs, *P.sides, spec["section"],
                                         [tuple(p) for p in pts], spec["form"], spec["degree_along"], spec["degree_across"],
                                         spec["spans_along"], spec["max_spans"], 0.0, spec["surface_type"], *P.loops,
                                         for_core(spec), **({"kind": spec["kind"]} if spec.get("kind") else {}))
    st = sorted((x for x in st if x[0] == chain), key=lambda x: x[1])
    if len(st) < 2:
        raise ValueError("no stations along the fillet")
    s = np.array([x[1] for x in st])
    C, FA, FB = (np.array([x[k] for x in st]) for k in (2, 3, 4))
    R = np.array([x[5] for x in st])
    na_, nb_ = (C - FA) / R[:, None], (C - FB) / R[:, None]
    cos = np.einsum("ij,ij->i", na_, nb_)
    G = np.where((1.0 + cos)[:, None] > 1e-3, C - R[:, None] * (na_ + nb_) / np.maximum(1.0 + cos, 1e-3)[:, None],
                 0.5 * (FA + FB))
    # (the points are the sections' Center Radius or Arc (Chord)'s widths: the arc drawn for a value is the ball's scaled by it)
    K = R / np.maximum([radius_law(pts, x) for x in s], 1e-300) if spec.get("kind") else np.ones_like(R)
    return {"s": s, "c": C, "fa": FA, "fb": FB, "r": R, "guide": G, "k": K}


def set_pieces(spec, piece=None):
    """The objects of the set fillet a piece with this spec belongs to (same sets, same options but the piece, made in the same
    run: another fillet of the same surfaces with the same options is not this one). piece: the object with the spec; then one
    object for each piece number, itself first (copies of the fillet stay out)."""
    from .surftools import BUILD_KEY
    skip = {"piece", "retrim", "retrim_sides", "open_cut"}
    base = {k: v for k, v in spec.items() if k not in skip}
    run = _run_of(piece)
    out = []
    for ob in bpy.data.objects:
        if BUILD_KEY not in ob:
            continue
        try:
            sp = json.loads(ob[BUILD_KEY])
        except ValueError:
            continue
        if sp.get("tool") == "FILLETSET" and {k: v for k, v in sp.items() if k not in skip} == base \
                and (piece is None or _run_of(ob) == run):
            out.append(ob)
    if piece is None:
        return out
    found = {}
    for ob in sorted(out, key=lambda o: o != piece):
        found.setdefault(json.loads(ob[BUILD_KEY]).get("piece") or 0, ob)
    return [found[i] for i in sorted(found)]


def _run_of(ob):
    """The run of the tool that made an object (history.py), None when it is not written down."""
    try:
        return json.loads(ob["sc_tool"]).get("run") if ob is not None and "sc_tool" in ob else None
    except ValueError:
        return None


def _pieces_for(spec, obs):
    """The surfaces of a set fillet for its new radius points: as many as the new law gives (Surface Type Bezier: one per span,
    and the spans change with the radii). Surplus surfaces are deleted, missing ones made like the first (the caller
    builds them)."""
    from . import sc
    from .surftools import BUILD_KEY, _fillet_sets_cached, make_or_update, surface_world
    n = len(_fillet_sets_cached(sc, spec, [surface_world(x) for x in spec["surfaces"]]))
    obs = sorted(obs, key=lambda o: json.loads(o[BUILD_KEY]).get("piece", 0))
    if n == len(obs) or not obs:
        return obs
    for o in obs[n:]:
        for ch in list(o.children):
            bpy.data.objects.remove(ch)
        bpy.data.objects.remove(o)
    keep = obs[:n]
    first = keep[0]
    sp = json.loads(first[BUILD_KEY])
    for k in range(len(keep), n):
        keep.append(make_or_update(None, {**sp, "radii": spec["radii"], "piece": k}, first.name, first.users_collection))
    return keep


def _at(st, s, key):
    A = st[key]
    if A.ndim == 1:
        return float(np.interp(s, st["s"], A))
    return np.array([np.interp(s, st["s"], A[:, k]) for k in range(A.shape[1])])


def manipulator(st, s, r):
    """The manipulator at s drawn for radius r: (arc points, centre, contact a, contact b). The arc is the
    fillet's circular section (the short way between the contacts)."""
    c, fa, fb = _at(st, s, "c"), _at(st, s, "fa"), _at(st, s, "fb")
    r0 = max(_at(st, s, "r"), 1e-12)
    if "k" in st:
        r = r * _at(st, s, "k")
    ua, ub = (fa - c) / r0, (fb - c) / r0
    ua /= np.linalg.norm(ua)
    ub /= np.linalg.norm(ub)
    om = math.acos(max(-1.0, min(1.0, float(ua @ ub))))
    arc = []
    for t in np.linspace(0.0, 1.0, 17):
        if om < 1e-6:
            d = ua
        else:
            d = (math.sin((1 - t) * om) * ua + math.sin(t * om) * ub) / math.sin(om)
        arc.append(c + r * d)
    return np.array(arc), c, c + r * ua, c + r * ub


# --------------------------------------------------------------------------- screen helpers

def _region_data(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            for rg in area.regions:
                if rg.type == 'WINDOW':
                    return area, rg, area.spaces.active.region_3d
    return None, None, None


def _to_px(region, rv3d, P):
    from .viewmath import location_3d_to_region_2d
    from mathutils import Vector
    out = []
    for p in P:
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
        out.append(None if q is None else (q.x, q.y))
    return out


def _seg_dist(m, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((m[0] - ax) * dx + (m[1] - ay) * dy) / L2))
    return math.hypot(m[0] - ax - t * dx, m[1] - ay - t * dy), t


def _poly_dist(m, pts):
    """(distance, index of the segment, t on it) of the mouse to a screen polyline (None points skipped)."""
    best = (float("inf"), -1, 0.0)
    for i in range(len(pts) - 1):
        if pts[i] is None or pts[i + 1] is None:
            continue
        d, t = _seg_dist(m, pts[i], pts[i + 1])
        if d < best[0]:
            best = (d, i, t)
    return best


def hit(region, rv3d, mouse):
    """What is under the mouse: ("R", i) a manipulator's arc, ("P", i) its radius lines, ("G", s) the guide
    line at s, or None."""
    st, pts = _state["stations"], _state["points"]
    if st is None or pts is None:
        return None
    best = (PICK_PX, None)
    for i, (s, r) in enumerate(pts):
        arc, c, a, b = manipulator(st, s, r)
        d, _k, _t = _poly_dist(mouse, _to_px(region, rv3d, arc))
        if d < best[0]:
            best = (d, ("R", i))
        for e in (a, b):
            q = _to_px(region, rv3d, [c, e])
            if q[0] is not None and q[1] is not None:
                d, _t = _seg_dist(mouse, q[0], q[1])
                if d < best[0]:
                    best = (d, ("P", i))
    if best[1] is not None:
        return best[1]
    d, k, t = _poly_dist(mouse, _to_px(region, rv3d, st["guide"]))
    if d < PICK_PX and k >= 0:
        s = float(st["s"][k] + t * (st["s"][k + 1] - st["s"][k]))
        return ("G", min(max(s, 0.0), 1.0))
    return None


def guide_s(region, rv3d, mouse):
    """The guide line's parameter nearest the mouse (any distance)."""
    st = _state["stations"]
    _d, k, t = _poly_dist(mouse, _to_px(region, rv3d, st["guide"]))
    if k < 0:
        return None
    return float(st["s"][k] + t * (st["s"][k + 1] - st["s"][k]))


# --------------------------------------------------------------------------- units

def _per_mm(context):
    return 0.001 / (context.scene.unit_settings.scale_length or 1.0)


# --------------------------------------------------------------------------- drawing

def _draw_view():
    st, pts = _state["stations"], _state["points"]
    if not _state["running"] or st is None or pts is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))

    def strip(P, rgba, width):
        sh.uniform_float("lineWidth", width)
        sh.uniform_float("color", rgba)
        batch_for_shader(sh, 'LINE_STRIP', {"pos": [tuple(map(float, p)) for p in P]}).draw(sh)
    strip(st["guide"], GUIDE_RGBA, 2.0)
    sel = _state["sel"]
    for i, (s, r) in enumerate(pts):
        arc, c, a, b = manipulator(st, s, r)
        strip(arc, SEL_RGBA if sel == ("R", i) else MANIP_RGBA, 3.0)
        lines = SEL_RGBA if sel == ("P", i) else MANIP_RGBA
        strip([a, c, b], lines, 1.5)
        g = _at(st, s, "guide")
        strip([c, g], (lines[0], lines[1], lines[2], 0.35), 1.0)
    gpu.state.blend_set('NONE')


def _draw_px():
    import blf
    from .viewmath import location_3d_to_region_2d
    from mathutils import Vector
    st, pts = _state["stations"], _state["points"]
    if not _state["running"] or st is None or pts is None:
        return
    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    per_mm = _per_mm(ctx)
    font = 0
    blf.size(font, 13)
    for i, (s, r) in enumerate(pts):
        arc, _c, _a, _b = manipulator(st, s, r)
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, arc[len(arc) // 2]))))
        if q is None:
            continue
        sel = _state["sel"]
        txt = f"R {r / per_mm:.3g}"
        if sel == ("R", i) and _state["typed"]:
            txt = f"R {_state['typed']}_"
        rgba = SEL_RGBA if sel == ("R", i) else MANIP_RGBA
        blf.color(font, *rgba)
        blf.position(font, q.x + 8, q.y + 6, 0)
        blf.draw(font, txt)
        txt = f"{s:.3f}"
        if sel == ("P", i) and _state["typed"]:
            txt = f"{_state['typed']}_"
        rgba = SEL_RGBA if sel == ("P", i) else (0.85, 0.85, 0.85, 0.9)
        blf.color(font, *rgba)
        blf.position(font, q.x + 8, q.y - 10, 0)
        blf.draw(font, txt)


def _tag_redraw(context):
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- applying a change

def _write_operator_options(context, spec, pts):
    """Put the points into the last Surface Fillet's options (if that was this fillet), so the options window
    shows them and a redo builds the same fillet."""
    ops = context.window_manager.operators
    if not ops or ops[-1].bl_idname != "SURFCORE_OT_surface_fillet":
        return
    p = ops[-1].properties
    try:
        names = json.loads(p.set_a or "[]") + json.loads(p.set_b or "[]")
    except ValueError:
        return
    many = spec.get("tool") == "FILLETSET"
    if not p.variable or (names != list(spec["surfaces"]) if many else names[:2] != list(spec["surfaces"][:2])):
        return
    per_mm = _per_mm(context)
    p.radius = pts[0][1]
    p.end_radius = pts[-1][1]
    p.mid_radius = 0.0
    p.radius_points = ", ".join(f"{s:.4f} {r / per_mm:.4g}" for s, r in pts[1:-1])
    from .floatopts import accept_values
    accept_values(context.window_manager)     # written by code: no redo


def apply_points(context, pts):
    """Rebuild the fillet with these radius points. False (and the old points kept) when it fails."""
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    ob = bpy.data.objects.get(_state["fillet"] or "")
    if ob is None:
        return False
    spec = json.loads(ob[BUILD_KEY])
    old = spec_points(spec)
    many = spec.get("tool") == "FILLETSET"
    if many:                                  # every surface of the set fillet takes the points
        obs = set_pieces(spec, ob) or [ob]
        spec["radii"] = [[s, r] for s, r in pts]
    else:
        obs = [ob]
        spec["radius"], spec["end_radius"] = pts[0][1], pts[-1][1]
        spec["mids"] = [[s, r] for s, r in pts[1:-1]]
    try:
        st = stations_for(spec, pts)
        if many:
            obs = _pieces_for(spec, obs)
            if _state["fillet"] not in bpy.data.objects and obs:       # (its surface was one too many now)
                _state["fillet"] = obs[0].name
        for o in obs:
            sp = json.loads(o[BUILD_KEY])
            if many:
                sp["radii"] = spec["radii"]
            else:
                sp = spec
            make_or_update(o, sp, o.name, o.users_collection)
        update_builds_using([], build=[o.name for o in obs])          # later fillets on the same surfaces cut them again
    except ValueError as e:
        _state["note"] = f"not changed: {e}"
        _state["points"] = old
        return False
    _state["stations"] = st
    _state["points"] = pts
    _state["note"] = ""
    _write_operator_options(context, spec, pts)
    return True


def load(name):
    """Take the fillet `name` (its spec, points and stations) as the one the manipulators edit."""
    from .surftools import BUILD_KEY
    ob = bpy.data.objects.get(name)
    if not is_variable_fillet(ob):
        return False
    spec = json.loads(ob[BUILD_KEY])
    pts = spec_points(spec)
    _state.update(fillet=name, points=pts, stations=stations_for(spec, pts), sel=None, typed="", drag=None)
    return True


# --------------------------------------------------------------------------- the modal operator

STATUS = ("Variable fillet: click the blue line to add a radius point; drag a point (LMB: radius, MMB: position); "
          "click its arc or its lines and type a radius (mm) or a position (0-1) + Enter; Shift+click removes it; "
          "Esc: done")


class SURFCORE_OT_fillet_radius(bpy.types.Operator):
    """Radius manipulators of a variable Surface Fillet (Alias: Variable Fillets): add, drag, type and remove
    radius points along the fillet"""
    bl_idname = "surfcore.fillet_radius"
    bl_label = "Variable Fillet Radius"
    bl_options = {'INTERNAL'}                # not the last operation: the options window keeps Surface Fillet
    fillet: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from . import prompts
        if _state["running"]:                 # already on: just take this fillet
            return {'CANCELLED'} if not load(self.fillet) else {'FINISHED'}
        try:
            ok = load(self.fillet)
        except ValueError as e:
            self.report({'WARNING'}, f"Variable fillet: {e}")
            return {'CANCELLED'}
        if not ok:
            return {'CANCELLED'}
        self._sid = prompts._session["id"]
        _state["running"] = True
        prompts.running(self, self._end)        # another tool chosen: they go at once (not after its prompt is up)
        if not _state["handlers"]:
            _state["handlers"] = [
                bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW'),
                bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), 'WINDOW', 'POST_PIXEL')]
        self._status(context)
        context.window_manager.modal_handler_add(self)
        _tag_redraw(context)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        from .prompts import set_status
        extra = f"   typing: {_state['typed']}" if _state["typed"] else ""
        note = f"   ({_state['note']})" if _state["note"] else ""
        set_status(context, STATUS + extra + note)

    def _end(self, context):
        from .prompts import set_status
        _state.update(running=False, sel=None, typed="", drag=None)
        for h in _state["handlers"]:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
            except ValueError:
                pass
        _state["handlers"] = []
        set_status(context, None)
        _tag_redraw(context)

    def _alive(self, context):
        from . import prompts
        ob = bpy.data.objects.get(_state["fillet"] or "")
        if ob is None or not is_variable_fillet(ob):
            return False
        if getattr(self, "_sid", None) != prompts._session["id"]:    # another tool was started
            return False
        sel = {o.name for o in context.selected_objects}
        sel |= {o.parent.name for o in context.selected_objects if o.get("sc_display") and o.parent}
        return ob.name in sel

    def modal(self, context, event):
        from .prompts import _viewport_at
        if not _state["running"]:
            return {'CANCELLED'}
        if not self._alive(context):
            self._end(context)
            return {'CANCELLED'}
        at = _viewport_at(context, event)
        drag = _state["drag"]
        if drag is not None:
            return self._dragging(context, event, at)
        if event.type == 'ESC' and event.value == 'PRESS':
            if _state["typed"]:
                _state["typed"] = ""
                self._status(context)
                _tag_redraw(context)
                return {'RUNNING_MODAL'}
            self._end(context)
            return {'FINISHED'}
        if _state["sel"] is not None and event.value == 'PRESS' and self._typing(context, event):
            return {'RUNNING_MODAL'}
        if at is None or event.alt or event.ctrl:
            return {'PASS_THROUGH'}
        _win, _area, region = at
        rv3d = _area.spaces.active.region_3d
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            h = hit(region, rv3d, mouse)
            if h is None:
                if _state["sel"] is not None:
                    _state["sel"], _state["typed"] = None, ""
                    _tag_redraw(context)
                return {'PASS_THROUGH'}
            pts = list(_state["points"])
            if h[0] == "G":                       # a new radius point with the radius there
                s = h[1]
                if any(abs(s - p[0]) < 0.01 for p in pts):
                    return {'RUNNING_MODAL'}
                pts.append((s, radius_law(pts, s)))
                pts.sort()
                _state["points"] = pts
                i = [p[0] for p in pts].index(s)
                _state["sel"], _state["typed"] = ("R", i), ""
                apply_points(context, pts)
            elif event.shift:                     # remove (not the ends)
                i = h[1]
                if 0 < i < len(pts) - 1:
                    del pts[i]
                    _state["sel"], _state["typed"] = None, ""
                    apply_points(context, pts)
            else:                                 # select; a drag changes the radius
                _state["sel"], _state["typed"] = h, ""
                _state["drag"] = {"kind": "R", "i": h[1], "x0": mouse[0], "r0": pts[h[1]][1], "moved": False}
            self._status(context)
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == 'MIDDLEMOUSE' and event.value == 'PRESS':
            h = hit(region, rv3d, mouse)
            if h is None or h[0] == "G":
                return {'PASS_THROUGH'}
            i = h[1]
            if 0 < i < len(_state["points"]) - 1:
                _state["sel"], _state["typed"] = ("P", i), ""
                _state["drag"] = {"kind": "P", "i": i, "moved": False}
                _tag_redraw(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def _dragging(self, context, event, at):
        d = _state["drag"]
        pts = list(_state["points"])
        i = d["i"]
        if event.type == 'MOUSEMOVE' and at is not None:
            _win, area, region = at
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            if d["kind"] == "R":
                if abs(mouse[0] - d["x0"]) > 2:
                    d["moved"] = True
                if d["moved"]:
                    pts[i] = (pts[i][0], d["r0"] * math.exp((mouse[0] - d["x0"]) / DRAG_PX))
            else:
                s = guide_s(region, area.spaces.active.region_3d, mouse)
                if s is not None:
                    lo, hi = pts[i - 1][0] + 0.005, pts[i + 1][0] - 0.005
                    pts[i] = (min(max(s, lo), hi), pts[i][1])
                    d["moved"] = True
            _state["points"] = pts
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        if event.value == 'RELEASE' and event.type in {'LEFTMOUSE', 'MIDDLEMOUSE'}:
            _state["drag"] = None
            if d["moved"]:
                apply_points(context, pts)
            self._status(context)
            _tag_redraw(context)
            return {'RUNNING_MODAL'}
        return {'RUNNING_MODAL'}

    def _typing(self, context, event):
        """Typed values for the picked manipulator: digits, '.', '-', Backspace, Enter. True: used."""
        keys = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6",
                'SEVEN': "7", 'EIGHT': "8", 'NINE': "9", 'PERIOD': ".", 'MINUS': "-",
                'NUMPAD_0': "0", 'NUMPAD_1': "1", 'NUMPAD_2': "2", 'NUMPAD_3': "3", 'NUMPAD_4': "4",
                'NUMPAD_5': "5", 'NUMPAD_6': "6", 'NUMPAD_7': "7", 'NUMPAD_8': "8", 'NUMPAD_9': "9",
                'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-"}
        if event.ctrl or event.alt:
            return False
        if event.type in keys:
            _state["typed"] += keys[event.type]
        elif event.type == 'BACK_SPACE' and _state["typed"]:
            _state["typed"] = _state["typed"][:-1]
        elif event.type in {'RET', 'NUMPAD_ENTER'} and _state["typed"]:
            self._apply_typed(context)
        else:
            return False
        self._status(context)
        _tag_redraw(context)
        return True

    def _apply_typed(self, context):
        kind, i = _state["sel"]
        text, _state["typed"] = _state["typed"], ""
        try:
            x = float(text)
        except ValueError:
            _state["note"] = f"not a number: {text}"
            return
        pts = list(_state["points"])
        if kind == "R":
            if x <= 0.0:
                _state["note"] = "the radius must be positive"
                return
            pts[i] = (pts[i][0], x * _per_mm(context))
        else:
            if not 0 < i < len(pts) - 1:
                _state["note"] = "the end points stay at 0 and 1"
                return
            if not pts[i - 1][0] < x < pts[i + 1][0]:
                _state["note"] = f"the position must lie between {pts[i - 1][0]:.3f} and {pts[i + 1][0]:.3f}"
                return
            pts[i] = (x, pts[i][1])
        apply_points(context, pts)


def start(name):
    """Start the manipulators on fillet `name` from a timer (after the Surface Fillet operator returned)."""
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        for area in win.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region is None:
                continue
            with ctx.temp_override(window=win, area=area, region=region):
                try:
                    bpy.ops.surfcore.fillet_radius('INVOKE_DEFAULT', fillet=name)
                except RuntimeError as e:
                    print(f"surfcore: variable fillet manipulators: {e}")
            return None
    return None


def start_later(name):
    if bpy.app.background:              # no window to draw or drag in (a script run with -b)
        return
    bpy.app.timers.register(lambda: start(name), first_interval=0.05)


CLASSES = (SURFCORE_OT_fillet_radius,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    _state["running"] = False
    for h in _state["handlers"]:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        except ValueError:
            pass
    _state["handlers"] = []
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
