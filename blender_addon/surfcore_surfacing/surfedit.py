# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface edit and object edit tools (Alias Surface Edit / Object Edit palettes).

Surface edit:
    Project, Intersect          curves on surface (COS) from curves or from two surfaces
    Trim, Untrim, Trim Convert  cut surfaces with COS or curves; click the piece to keep
    Rebuild, Insert, Extend, Detach (split), Attach (join), Planarize Hull, Smooth Hull,
    Reverse orientation, Unify normals, NURBS to Bezier, Close, Shell stitch

Object edit:
    Symmetry plane align, Mirror (symmetric modelling), Move CVs along the normal,
    Proportional modification, Set pivot, Zero transforms
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty
from . import dense, viewmath as view3d_utils
from .nametable import object_named, with_keys

COS_KEY = "sc_cos"      # curve on surface: {"surface": name, "uv": [[u, v], ...]}


def _sc():
    from . import sc
    return sc


def picked_surfaces(context):
    from . import is_surface
    from .surftools import _pick_order
    sel = [o for o in context.selected_objects if is_surface(o)]
    order = {n: i for i, n in enumerate(_pick_order)}
    return sorted(sel, key=lambda o: order.get(o.name, -1))


def sworld(ob):
    from . import surface_tuple
    return surface_tuple(ob, world=True)


def replace_surface(ob, s_world, tell=True):
    """Store a new world-space surface in an existing cage (keeps transform and controls state). tell=False: a new object that nothing is built
    from (each look for what follows it goes through the whole file)."""
    from . import rebuild_display, to_local
    from .degree_ui import write_surface
    write_surface(ob, (*s_world[:6], to_local(ob, s_world[6]), s_world[7]))
    rebuild_display(ob)
    if not tell:
        return
    try:
        from .surftools import update_builds_using
        update_builds_using(ob.name)
    except Exception as e:
        print("Surfcore history:", e)


def trim_followers(name):
    """After the user trims or untrims a surface: its offsets (Create Trim) take the new trim, and what was built
    on its trim edges follows them. Only these: other history (fillets re-trimming their inputs) must not run on a
    trim edit."""
    take_trims(name)
    from .trimedge import follow_trims
    follow_trims([name])


def take_trims(name, seen=()):
    """The surfaces that take the trims of `name` over (offsets, mirrored copies, array copies) take its new ones, and those built from them."""
    from .history import held
    from .surftools import BUILD_KEY, builds_using, make_or_update
    from . import REPORT_KEY
    for o in builds_using(name):
        spec = json.loads(o[BUILD_KEY])
        if o.name in seen or spec.get("tool") not in ("OFFSET", "VAROFFSET", "OBJOFFSET", "MIRROR", "ARRAYCOPY") or held(o):
            continue
        try:
            if spec["tool"] == "ARRAYCOPY":
                if name != spec.get("source"):
                    continue
                from .arrays import update_copy
                update_copy(o, spec)
            else:
                make_or_update(o, spec, o.name, o.users_collection)
        except ValueError as e:
            o[REPORT_KEY] = f"History: {e}"
        take_trims(o.name, {*seen, name})


def new_surface(context, name, s_world, like=None, loops=None):
    """A new surface; `like`: a piece or an edited copy of that one, in its collections and shown from the same side
    (Alias: Detach, NURBS to Bezier and Offset keep the visual orientation)."""
    from . import create_cage, rebuild_display
    from .importing import TRIM_KEY
    from .visual import OPPOSITE
    ob = create_cage(name, s_world, like.users_collection if like else [context.collection])
    if like and like.get(OPPOSITE):
        ob[OPPOSITE] = 1
    if loops:
        ob[TRIM_KEY] = json.dumps({"loops": loops})
    rebuild_display(ob)
    return ob


def _select(context, obs):
    for o in context.selected_objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    if obs:
        context.view_layer.objects.active = obs[-1]
    from . import sync_display_selection
    sync_display_selection(context.view_layer)


def domain(s):
    du, dv, ku, kv = s[0], s[1], s[2], s[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def natural_loop(s, n=16):
    (u0, u1), (v0, v1) = domain(s)
    out = [(u0 + (u1 - u0) * k / n, v0) for k in range(n)]
    out += [(u1, v0 + (v1 - v0) * k / n) for k in range(n)]
    out += [(u1 - (u1 - u0) * k / n, v1) for k in range(n)]
    out += [(u0, v1 - (v1 - v0) * k / n) for k in range(n)]
    return out


def current_loops(ob):
    from .importing import TRIM_KEY
    if TRIM_KEY in ob:
        return [[tuple(p) for p in lp] for lp in json.loads(ob[TRIM_KEY])["loops"]]
    return [natural_loop(sworld(ob))]


# --------------------------------------------------------------------------- polygon helpers (uv)

def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for k in range(n):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _seg_x(p1, p2, q1, q2):
    """Intersection parameters (t on p, s on q) of two segments, or None."""
    d1 = (p2[0] - p1[0], p2[1] - p1[1])
    d2 = (q2[0] - q1[0], q2[1] - q1[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-300:
        return None
    w = (q1[0] - p1[0], q1[1] - p1[1])
    t = (w[0] * d2[1] - w[1] * d2[0]) / den
    s = (w[0] * d1[1] - w[1] * d1[0]) / den
    if 0.0 <= t <= 1.0 and 0.0 <= s <= 1.0:
        return t, s
    return None


def split_polygon(poly, line):
    """Cut a closed polygon with an open polyline that crosses its boundary twice: two polygons, or None."""
    hits = []
    for i in range(len(line) - 1):
        for j in range(len(poly)):
            r = _seg_x(line[i], line[i + 1], poly[j], poly[(j + 1) % len(poly)])
            if r is not None:
                t, s = r
                p = (line[i][0] + (line[i + 1][0] - line[i][0]) * t, line[i][1] + (line[i + 1][1] - line[i][1]) * t)
                hits.append((i + t, j, s, p))
    hits.sort()
    # a line through a corner of the polygon hits both edges there: one crossing (v0.212.0; counted twice it
    # gave a sliver and the whole polygon)
    scale = 1e-9 * (1.0 + max(abs(c) for q in poly for c in q))
    hits = [h for n, h in enumerate(hits)
            if n == 0 or abs(h[3][0] - hits[n - 1][3][0]) + abs(h[3][1] - hits[n - 1][3][1]) > scale]
    if len(hits) < 2:
        return None
    a, b = hits[0], hits[-1]
    ia, ib = a[1], b[1]
    mid = [line[k] for k in range(int(a[0]) + 1, int(b[0]) + 1)]
    n = len(poly)

    def walk(j_from, j_to):
        """Polygon corners after edge j_from up to and including corner j_to (wrapping)."""
        out, j = [], (j_from + 1) % n
        while True:
            out.append(poly[j])
            if j == j_to:
                break
            j = (j + 1) % n
        return out
    same = ia == ib
    p1 = [a[3]] + mid + [b[3]] + ([] if same and b[2] < a[2] else walk(ib, ia))
    p2 = [b[3]] + list(reversed(mid)) + [a[3]] + ([] if same and a[2] < b[2] else walk(ia, ib))
    return p1, p2


def _extend_line(line, amount):
    if len(line) < 2:
        return line
    P = [np.array(p, dtype=np.float64) for p in line]
    eps = 1e-12 * (1.0 + max(float(np.abs(p).max()) for p in P))
    # the direction from the nearest distinct point (repeated end points would give none)
    a = next((P[0] - q for q in P[1:] if np.linalg.norm(P[0] - q) > eps), P[0] - P[1])
    b = next((P[-1] - q for q in reversed(P[:-1]) if np.linalg.norm(P[-1] - q) > eps), P[-1] - P[-2])
    a = a / (np.linalg.norm(a) or 1.0) * amount
    b = b / (np.linalg.norm(b) or 1.0) * amount
    return [tuple(np.array(line[0]) + a)] + [tuple(p) for p in line] + [tuple(np.array(line[-1]) + b)]


def _crosses(line, poly):
    """Whether a polyline crosses a closed polygon's border."""
    from .trimregions import _intersections
    A, B = np.asarray(line, dtype=np.float64), np.asarray(poly, dtype=np.float64)
    return bool(len(_intersections(np.stack([A[:-1], A[1:]], axis=1), np.stack([B, np.roll(B, -1, axis=0)], axis=1))[0]))


def _over_seam(S, uv):
    """A line that runs over the seam of a closed surface (a ring, or one with a gap, its two ends joined): turned to
    run from seam to seam."""
    closed = closed_directions(_sc(), S)
    if not any(closed):
        return uv
    parts = seam_pieces(S, [tuple(p) for p in _sc().surface_eval(S, [tuple(map(float, q)) for q in uv])[0]], uv)
    return parts[0][1] if len(parts) == 1 else parts[1][1] + parts[0][1] if len(parts) == 2 else uv


def _trim_cells(ob, loops, line, side):
    """A cut that crosses other trim lines: the cells between all lines are kept where side(point) holds. The new
    loops, or None when nothing or everything would be left."""
    from .trimregions import Regions
    R = Regions(loops, [line], domain(sworld(ob)), 0.0)
    faces = R.faces()
    keep = [f for f in faces if side(R.sample_uv(f))]
    return R.boundary(keep) if 0 < len(keep) < len(faces) else None


def trim_with_uv(ob, uv, click_uv, keep_click=True):
    """Cut the surface's trimmed region with a uv polyline; keep the piece with (or without) click_uv."""
    from . import rebuild_display
    from .importing import TRIM_KEY
    from .importing import trim_regions
    loops = current_loops(ob)
    regions = trim_regions(loops)
    uv = _over_seam(sworld(ob), [tuple(p) for p in uv])
    if len(regions) > 1:              # several regions (e.g. Tubular Offset's trimmed gap): cut only the one
        return _trim_regions_with_uv(ob, regions, [tuple(p) for p in uv], click_uv, keep_click)
    outer, holes = loops[0], loops[1:]
    uv = [tuple(p) for p in uv]
    (u0, u1), (v0, v1) = domain(sworld(ob))
    size = max(u1 - u0, v1 - v0)
    closed = np.linalg.norm(np.array(uv[0]) - np.array(uv[-1])) < 1e-4 * size
    want = (lambda poly: _inside(click_uv, poly) == keep_click)
    if closed:
        ring = uv[:-1]
        if any(_crosses(uv, lp) for lp in loops):
            inner = want(ring)
            new = _trim_cells(ob, loops, uv, lambda q: _inside(q, ring) == inner)
            if new is None:
                return False
        elif not _inside(uv[0], outer) or any(_inside(uv[0], h) for h in holes):
            return False                            # the line runs outside the trimmed surface
        elif want(ring):
            new = [ring] + [h for h in holes if _inside(h[0], ring)]
        else:
            new = [outer] + [h for h in holes if not _inside(h[0], ring)] + [ring]
    else:
        parts = None
        for ext in (0.02, 0.1, 0.3, 1.0):           # a cut ending inside the region is carried on to its boundary
            parts = split_polygon(outer, _extend_line(uv, ext * size))
            if parts is not None:
                break
        if parts is None:
            return False
        keep = parts[0] if want(parts[0]) else parts[1]
        new = [keep] + [h for h in holes if _inside(h[0], keep)]
        line = _extend_line(uv, ext * size)
        if any(_crosses(line, h) for h in holes):
            new = _trim_cells(ob, loops, line, lambda q: _inside(q, keep)) or new
    ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in new]})
    rebuild_display(ob)
    try:
        from .importing import invalidate_contacts
        invalidate_contacts()
    except ImportError:
        pass
    return True


def _trim_regions_with_uv(ob, regions, uv, click_uv, keep_click):
    """trim_with_uv for a surface with several trimmed regions: the region the line crosses (or the closed
    loop lies in) is cut as a single region would be; the other regions stay."""
    from . import rebuild_display
    from .importing import TRIM_KEY
    (u0, u1), (v0, v1) = domain(sworld(ob))
    size = max(u1 - u0, v1 - v0)
    closed = np.linalg.norm(np.array(uv[0]) - np.array(uv[-1])) < 1e-4 * size
    want = (lambda poly: _inside(click_uv, poly) == keep_click)
    new, done = [], False
    for outer, holes in regions:
        if done:
            new += [outer] + holes
            continue
        if closed:
            if not _inside(uv[0], outer):
                new += [outer] + holes
                continue
            ring = uv[:-1]
            new += ([ring] + [h for h in holes if _inside(h[0], ring)] if want(ring)
                    else [outer] + [h for h in holes if not _inside(h[0], ring)] + [ring])
            done = True
            continue
        parts = split_polygon(outer, _extend_line(uv, 0.02 * size))
        if parts is None:
            new += [outer] + holes
            continue
        keep = parts[0] if want(parts[0]) else parts[1]
        new += [keep] + [h for h in holes if _inside(h[0], keep)]
        done = True
    if not done:
        return False
    ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in new]})
    rebuild_display(ob)
    return True


# --------------------------------------------------------------------------- curves on surface

def cos_uv(curve_ob, surf_ob, samples=200):
    """uv polyline of a curve on a surface: stored for COS, else the curve projected along the normal."""
    if COS_KEY in curve_ob:
        d = json.loads(curve_ob[COS_KEY])
        if d.get("surface") == surf_ob.name:
            return [tuple(p) for p in d["uv"]]
    from .curveedit import world
    uv, _pts = _sc().project_curve(world(curve_ob), sworld(surf_ob), None, samples)
    return uv


def line_uv(spec, crv, S):
    """For the history of a tool on a curve on surface: the (u, v) line it was built along, `cos_uv`. Its curve is only fitted to that line
    (0.01 mm): taken from the curve again, what is built came out with other spans after any event, an undo too (2026-12-26). `spec`: key
    "own_uv"; older histories have none and go on projecting their curve, as one whose line is not on its curve any more."""
    sc = _sc()
    ob = object_named(spec["curves"][0]) if spec.get("own_uv") else None
    if ob is not None and COS_KEY in ob:
        d = json.loads(ob[COS_KEY])
        if d.get("surface") == spec["surfaces"][0] and len(d.get("uv") or ()) > 1:
            uv = [tuple(p) for p in d["uv"]]
            near = 2.0 * max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
            some = [uv[i] for i in np.unique(np.linspace(0, len(uv) - 1, 25).astype(int))]
            if all(np.linalg.norm(np.subtract(sc.curve_closest(crv, tuple(p))[1], p)) <= near for p in sc.surface_eval(S, some)[0]):
                return uv
    return sc.project_curve(crv, S, None, 200)[0]


def _make_cos(context, name, pts, uv, surf_ob, line=False, crv=None):
    """A curve on surface: the 3D curve fitted to the points (fewest spans within the position tolerance,
    at most 256; line: degree 1 if they lie on a straight line; crv: this one) and the exact (u, v) polyline kept for trimming."""
    from .curveedit import new_curve
    tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    crv = crv or (straight(pts, 1e-3 * tol) if line else None) or cos_fit(pts, tol)
    ob = new_curve(context, name, crv, surf_ob)
    ob[COS_KEY] = json.dumps({"surface": surf_ob.name, "uv": [list(p) for p in uv]})
    return ob


def closed_directions(sc, S):
    """(closed in U, closed in V): the surface's two ends are the same curve (a pipe)."""
    (u0, u1), (v0, v1) = ((S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1]))
    size = float(np.linalg.norm(np.ptp(np.array(S[6]), axis=0)))
    t = np.linspace(0.0, 1.0, 9)
    out = []
    for ends in ([[(u, v0 + (v1 - v0) * x) for x in t] for u in (u0, u1)], [[(u0 + (u1 - u0) * x, v) for x in t] for v in (v0, v1)]):
        a, b = (np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in e])[0]) for e in ends)
        out.append(bool(np.abs(a - b).max() <= 1e-7 * size and np.ptp(a, axis=0).max() > 1e-3 * size))
    return tuple(out)


def seam_pieces(S, pts, uv):
    """A line on a closed surface (a pipe), given by points and their (u, v), as pieces that do not jump across the
    domain: a ring round the pipe is turned so that it starts on the seam, other lines are cut there; the pieces end on
    the border. A line that does not cross the seam comes back as it is. Returns [(points, uv)]."""
    sc = _sc()
    closed = closed_directions(sc, S)
    pts, uv = [tuple(p) for p in pts], [tuple(map(float, q)) for q in uv]
    dom = domain(S)
    jumps = lambda q, r: next((c for c in (0, 1) if closed[c] and abs(q[c] - r[c]) > 0.5 * (dom[c][1] - dom[c][0])), None)
    n = len(uv)
    cuts = [(k, c) for k in range(n - 1) for c in [jumps(uv[k], uv[k + 1])] if c is not None]
    if not cuts:
        return [(pts, uv)]

    def on_seam(q, r, c):
        """Between q and the next point r across the seam of direction c: the point on the border, on q's side and r's."""
        a, b = dom[c]
        here, there = (b, a) if q[c] > r[c] else (a, b)
        r_c = r[c] + (here - there)             # r carried on over the seam
        t = min(max((here - q[c]) / ((r_c - q[c]) or 1.0), 0.0), 1.0)
        o = q[1 - c] + (r[1 - c] - q[1 - c]) * t
        return ((here, o), (there, o)) if c == 0 else ((o, here), (o, there))
    pieces = []
    run = [(pts[0], uv[0])]
    at = dict(cuts)
    for k in range(n - 1):
        if k in at:
            e, s = on_seam(uv[k], uv[k + 1], at[k])
            p = tuple(sc.surface_eval(S, [e])[0][0])
            eps = 1e-9 * max(b - a for a, b in dom)
            if max(abs(e[0] - uv[k][0]), abs(e[1] - uv[k][1])) > eps:
                run.append((p, e))
            pieces.append(run)
            run = [] if max(abs(s[0] - uv[k + 1][0]), abs(s[1] - uv[k + 1][1])) <= eps else [(p, s)]
        run.append((pts[k + 1], uv[k + 1]))
    pieces.append(run)
    length = sum(float(np.linalg.norm(np.subtract(a, b))) for a, b in zip(pts, pts[1:]))
    if float(np.linalg.norm(np.subtract(pts[0], pts[-1]))) < 1e-6 * length and jumps(pieces[-1][-1][1], pieces[0][0][1]) is None:
        last = pieces.pop()                     # a ring: the last piece runs on into the first
        pieces[0] = last + pieces[0][1:]
    return [([p for p, _q in r], [q for _p, q in r]) for r in pieces if len(r) >= 2]


def _shape_key(S):
    """A short key of a surface's shape and place (its world CVs, knots and weights)."""
    import hashlib
    h = hashlib.blake2b(digest_size=8)
    for a in (S[6], S[2], S[3], S[7] or ()):
        h.update(np.asarray(a, dtype=np.float64).tobytes())
    return h.hexdigest()


def _off_line(c, S, uv, tol):
    """The points of the (u, v) line on the surface, and whether the curve lies off them."""
    from .curveedit import world
    pts = np.array(_sc().surface_eval(S, uv)[0], dtype=np.float64)
    crv = world(c)
    some = pts[np.unique(np.linspace(0, len(pts) - 1, 17).astype(int))]
    return pts, max(float(np.linalg.norm(np.array(_sc().curve_closest(crv, tuple(q))[1]) - q)) for q in some) > 2 * tol


def follow_cos(name):
    """A surface's curves on surface stay on it (Alias: they belong to the surface). After the surface moved or changed
    shape (its key differs from the one kept with the curve) their 3D curves are fitted again to their (u, v) lines;
    a line that runs off the surface (it was cut back) is left alone. After the curve itself was moved or edited, its
    (u, v) line is the curve projected onto the surface."""
    from . import is_surface, to_local
    from .curveedit import world
    from .curves import rebuild_display, write_curve
    ob = object_named(name)
    if ob is None:
        return
    moved = COS_KEY in ob
    if moved:
        todo = [ob]
    elif is_surface(ob):
        said = json.dumps(name)                       # (as it stands in their keys: the lines of other surfaces are not read)
        todo = [c for c in with_keys((COS_KEY,)) if "sc_curve" in c and said in str(c[COS_KEY])]
    else:
        return
    tol = max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    shapes = {}
    for c in todo:
        try:
            d = json.loads(c[COS_KEY])
        except ValueError:
            continue
        uv = [tuple(map(float, p[:2])) for p in d.get("uv", ())]
        so = object_named(d.get("surface") or "")
        if (not moved and so is not ob) or not is_surface(so) or len(uv) < 2 or c.mode == 'EDIT' or "sc_curve" not in c:
            continue
        if so.name not in shapes:
            S = sworld(so)
            shapes[so.name] = (S, _shape_key(S))
        S, key = shapes[so.name]
        if d.get("on") == key and not moved:
            continue
        (u0, u1), (v0, v1) = domain(S)
        eu, ev = 1e-6 * (u1 - u0), 1e-6 * (v1 - v0)
        if any(p[0] < u0 - eu or p[0] > u1 + eu or p[1] < v0 - ev or p[1] > v1 + ev for p in uv):
            continue
        pts, off = _off_line(c, S, uv, tol)
        if off and moved and d.get("on", key) == key:
            if "sc_cos_input" in c or "uv_curve" in d:     # drawn in (u, v) (New Curve on Surface, Geometry Mapping)
                continue
            new, _p = _sc().project_curve(world(c), S, None, 200)
            if len(new) < 2:
                continue
            d["uv"] = [list(p) for p in new]
        elif off and moved:
            continue                                    # the surface changed too: its own turn follows
        elif off:
            crv = cos_fit(pts, tol)
            write_curve(c, (crv[0], list(crv[1]), to_local(c, crv[2]), crv[3]))
            rebuild_display(c)
        if d.get("on") != key or off:
            c[COS_KEY] = json.dumps({**d, "on": key})


def _between_points(Q, m=8):
    """The line between points in order, by the cubic through the four next to each step: (its points, m to a step, how far they can be
    off at every step: the two parabolas through three of the four differ by that much, at a slight corner as well). None for fewer
    than four points."""
    step = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    Q = Q[np.r_[True, step[:-1] > 1e-3 * step.mean(), True]]        # (points that all but coincide say nothing about the way)
    n = len(Q) - 1
    if n < 3 or np.linalg.norm(Q[-1] - Q[-2]) < 1e-9 * step.sum():
        return None
    t = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    i = np.arange(n)
    x = t[i, None] + np.diff(t)[:, None] * np.arange(m) / m

    def through(k):                                     # Lagrange, k: the points of every step
        T, out = t[k], 0.0
        for a in range(k.shape[1]):
            w = np.ones_like(x)
            for b in range(k.shape[1]):
                if b != a:
                    w = w * (x - T[:, b, None]) / (T[:, a] - T[:, b])[:, None]
            out = out + w[..., None] * Q[k[:, a]][:, None]
        return out

    lo = np.clip(i - 1, 0, n - 3)
    left, right = np.clip(i - 1, 0, n - 2), np.clip(i, 0, n - 2)
    R = through(lo[:, None] + np.arange(4))
    off = np.maximum(*(np.linalg.norm(through(a[:, None] + np.arange(3)) - R, axis=2).max(1) for a in (left, right)))
    sag = np.linalg.norm(R - (Q[i, None] + (Q[i + 1] - Q[i])[:, None] * (np.arange(m) / m)[:, None]), axis=2).max(1)
    return np.vstack([R.reshape(-1, 3), Q[-1:]]), np.repeat(off + sag / m ** 2, m)


def _swings(c, line, allowed, per_span=12):
    """A fitted curve leaves the line between its points by more than allowed (one value for every step of the line)."""
    from .curveedit import basis_matrix
    ks = sorted(set(c[1][c[0]:len(c[1]) - c[0]]))
    X = basis_matrix(c[1], c[0], np.linspace(ks[0], ks[-1], per_span * (len(ks) - 1) + 1)) @ np.asarray(c[2], dtype=np.float64)
    A, d = line[:-1], np.diff(line, axis=0)
    L = np.maximum((d * d).sum(1), 1e-300)
    for i in range(0, len(X), 200):
        W = X[i:i + 200, None] - A[None]
        t = np.clip(np.einsum("pij,ij->pi", W, d) / L, 0.0, 1.0)
        D = np.linalg.norm(W - t[..., None] * d[None], axis=2)
        if (D > allowed).all(axis=1).any():
            return True
    return False


def cos_fit(pts, tol):
    """The 3D curve of a curve on surface through its points: degree 3, the fewest spans within tol
    (doubling, at most 256; the closest fit when none is within tol), split at sharp corners and joined again.
    A fit with hardly more points than CVs can pass through all of them and swing out in between (317 mm on a wheel arch with
    72 spans through 118 points, 2026-12-26): such a one is fitted again with points in between."""
    sc = _sc()
    P = np.asarray(pts, dtype=np.float64)

    def fit(Q):
        if len(Q) < 4:
            return sc.curve_from_cvs([tuple(q) for q in Q], 1, "chord")
        spans, best = max(1, min(64, len(Q) // 12)), None
        line = _between_points(Q)
        far = lambda c: max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(q))[1]) - q)) for q in Q)
        while True:
            c = sc.curve_fit([tuple(q) for q in Q], 3, spans)
            dev = far(c)
            swings = line is not None and _swings(c, line[0], np.maximum(line[1], max(tol, 2.0 * dev)))
            if swings:
                c = sc.curve_fit([tuple(q) for q in np.vstack([line[0][:-1:2], line[0][-1:]])], 3, spans)
                dev = far(c)
                swings = _swings(c, line[0], np.maximum(line[1], max(tol, 2.0 * dev)))
            if best is None or (swings, dev) < best[0]:
                best = ((swings, dev), c)
            if dev <= tol or spans >= 256 or len(Q) < 3 + 2 * spans:
                return best[1]
            spans *= 2

    # sharp corners (e.g. a mapped polyline) split the fit; the pieces are joined again
    d = np.diff(P, axis=0)
    ln = np.linalg.norm(d, axis=1)
    keep = ln > 1e-9 * ln.sum()                 # (1e-15 units before: a step of rounding noise looked like a corner)
    corners = []
    if keep.sum() >= 2:
        t = d / np.maximum(ln[:, None], 1e-300)
        for i in range(1, len(t)):
            if keep[i] and keep[i - 1] and np.dot(t[i - 1], t[i]) < np.cos(np.radians(30.0)):
                corners.append(i)
    cuts = [0] + corners + [len(P) - 1]
    crv = None
    for a_, b_ in zip(cuts, cuts[1:]):
        piece = fit(P[a_:b_ + 1])
        crv = piece if crv is None else sc.curve_join(crv, piece)[0]
    return crv


DIRS = [("VIEW", "View", "Along the view direction"), ("NORMAL", "Surface normal", ""),
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")]


def project_match_original(sc, src, S, d):
    """Project > Create Curves > Match Original as Alias 2027.1 (alias_check/PROJECT_2027.md): the source's degree and
    knots kept, the end CVs on the projected ends, the inner CVs by least squares. Samples: every span of the source
    is divided into 2 (degree + 10 // spans) cells with two steps each; a cell is halved while it covers more than
    1 / (degree + 10 // spans) of a span of the surface; every span counts the same. Where the projection leaves the
    surface the source is cut there, and each piece on the surface gives a curve; its spans keep their cells (twice
    as many while less than a quarter of them is left), a cell across the border gives only its inner end. Returns
    the curves (none for a rational source)."""
    if src[3] is not None:
        return []
    from .curveedit import basis_matrix
    deg, C = int(src[0]), np.asarray(src[2], dtype=float)
    kn = np.asarray(src[1], dtype=float)
    du, dv, ku, kv = S[0], S[1], np.asarray(S[2], dtype=float), np.asarray(S[3], dtype=float)
    ub, vb = np.unique(ku[du:-du]), np.unique(kv[dv:-dv])
    gu, gv = du + 10 // (len(ub) - 1), dv + 10 // (len(vb) - 1)
    eps = 1e-9
    hits = {}

    def project(ts):
        """{parameter: (place on the surface counted in its sampling steps, point)} or None beside the surface"""
        ts = [t for t in ts if t not in hits]
        if not ts:
            return
        P = [tuple(map(float, q)) for q in basis_matrix(kn, deg, np.array(ts)) @ C]
        uv = [sc.surface_closest(S, q)[:2] for q in P]
        if d is not None:
            uv = [h and h[:2] for h in sc.surface_ray_many(S, P, tuple(map(float, d)), [(float(a), float(b)) for a, b in uv])]
        ok = [k for k, h in enumerate(uv) if h is not None]
        Q = np.asarray(sc.surface_eval(S, [(float(uv[k][0]), float(uv[k][1])) for k in ok])[0]) if ok else []
        for t in ts:
            hits[t] = None
        for k, q in zip(ok, Q):
            u, v = uv[k]
            if _beside(u, v, np.asarray(P[k]) - q):
                continue
            hits[ts[k]] = (np.array([np.interp(u, ub, np.arange(len(ub))) * gu, np.interp(v, vb, np.arange(len(vb))) * gv]), q)

    def _beside(u, v, r):
        """The hit lies on the border and not on the point's line: the point is beside the surface."""
        bu = u <= ku[du] + eps * (ub[-1] - ub[0]) or u >= ku[-du - 1] - eps * (ub[-1] - ub[0])
        bv = v <= kv[dv] + eps * (vb[-1] - vb[0]) or v >= kv[-dv - 1] - eps * (vb[-1] - vb[0])
        if not (bu or bv):
            return False
        n = np.asarray(d if d is not None else sc.surface_eval(S, [(float(u), float(v))])[1][0], dtype=float)
        n = n / max(np.linalg.norm(n), 1e-300)
        return float(np.linalg.norm(r - (r @ n) * n)) > 1e-7 * float(np.linalg.norm(np.ptp(C, axis=0)) + 1e-30)

    # the pieces of the source over the surface
    t0, t1 = kn[deg], kn[-deg - 1]
    brk = np.unique(kn[deg:len(kn) - deg])
    grid = np.unique(np.concatenate([np.linspace(a, b, 33) for a, b in zip(brk, brk[1:])]))
    project(list(grid))

    def border(a, b):                           # a on the surface, b beside it
        for _ in range(48):
            m = 0.5 * (a + b)
            project([m])
            a, b = (m, b) if hits[m] is not None else (a, m)
        return a
    pieces, run = [], []
    for k, t in enumerate(grid):
        if hits[t] is not None:
            if not run:
                run = [t if k == 0 else border(t, grid[k - 1])]
            if k == len(grid) - 1:
                pieces.append((run[0], t))
        elif run:
            pieces.append((run[0], border(grid[k - 1], t)))
            run = []
    out = []
    for a, b in pieces:
        if b - a < 1e-6 * (t1 - t0):
            continue
        inner = [x for x in kn[deg + 1:-deg - 1] if a + eps * (t1 - t0) < x < b - eps * (t1 - t0)]
        k2 = [float(a)] * (deg + 1) + [float(x) for x in inner] + [float(b)] * (deg + 1)
        br = [a] + sorted(set(inner)) + [b]
        n0 = 2 * (deg + 10 // (len(brk) - 1))
        tol = 1e-7 * (t1 - t0)
        T, W = [], []
        for p, q in zip(br, br[1:]):
            # the cells of the whole span, also where the surface's border cuts it
            h = int(np.searchsorted(brk, p + tol, side="right")) - 1
            lo, hi, n = brk[h], brk[h + 1], n0
            while True:
                e = lo + (hi - lo) * np.arange(n + 1) / n
                cells = [(x, y) for x, y in zip(e, e[1:]) if x >= p - tol and y <= q + tol]
                if 4 * len(cells) >= n0 or n >= 64 * n0:
                    break
                n *= 2
            ts = {p, q} | {float(x) for x in e if p <= x <= q}     # a cell across the border gives its inner end
            for _ in range(12):
                mids = [0.5 * (x + y) for x, y in cells]
                project([x for c in cells for x in c] + mids)
                more = []
                for (x, y), m in zip(cells, mids):
                    ts |= {x, m, y}
                    hx, hy = hits[x], hits[y]
                    if hx is not None and hy is not None and np.linalg.norm(hy[0] - hx[0]) > 1.0 + 1e-9:
                        more += [(x, m), (m, y)]
                cells = more
                if not cells:
                    break
            project(list(ts))
            ts = sorted(x for x in ts if hits[x] is not None)
            T += ts
            W += [1.0 / max(len(ts), 1)] * len(ts)
        Q = np.array([hits[x][1] for x in T])
        N = basis_matrix(np.array(k2), deg, np.array(T))
        m = N.shape[1]
        X = np.zeros((m, 3))
        X[0], X[-1] = Q[0], Q[-1]
        if m > 2:
            w = np.sqrt(np.array(W))[:, None]
            rhs = Q - np.outer(N[:, 0], X[0]) - np.outer(N[:, -1], X[-1])
            X[1:-1] = np.linalg.lstsq(N[:, 1:-1] * w, rhs * w, rcond=None)[0]
        out.append((deg, k2, [tuple(map(float, x)) for x in X], None))
    return out


def project_pieces(src, S, d, create="COS", method="MATCH", degree=3, spans=1, samples=120, single=None, fit_rule=None, fit_mm=None):
    """What Project makes of one curve (world tuple) on one surface: [("COS", points, uv) or ("CURVE", curve)], in the
    tool's order (also its history, curvehist.py). single (Curves on Surface): {"tol", "degree", "most"}, curves of one span each
    (cosspan.py): ("COS", points, uv, curve, largest distance of the whole line from its curves). fit_rule: the history's (Curve Fit;
    "" without it), None: the present rule; fit_mm: its "fit_tol", None: the scene's tolerance."""
    from .curveedit import fit_tolerance, project_curve_fit
    from .curvefit import RULE
    fit_rule = RULE if fit_rule is None else fit_rule
    if create != "COS":
        single = None
    if single:                                          # (enough points for every span of the source)
        samples = max(samples, 400, 40 * len(set(src[1])))
    out = []
    if create == "CURVES" and method == "MATCH":        # Alias 2027.1
        crvs = project_match_original(_sc(), src, S, d)
        out += [("CURVE", crv) for crv in crvs]
        if crvs or src[3] is None:
            return out
    fit = create == "CURVES" and method == "FIT"
    # a piece for each stretch over the surface; a curve on surface is also cut at the seam of a pipe
    for uv, pts in _sc().project_curve_pieces(src, S, d, max(samples, 1000) if fit else samples):
        if len(pts) < 4:
            continue
        if fit:     # the fitter of Fit Curve, as Alias 2027.1 (alias_check/PROJECT_2027.md)
            crv, _far = project_curve_fit([tuple(map(float, q)) for q in pts], degree, spans, fit_tolerance(fit_rule, fit_mm), uv, fit_rule)
            out.append(("CURVE", crv))
            continue
        if create == "COS":
            for p, q in seam_pieces(S, pts, uv):
                if len(p) < 4:
                    continue
                if not single:
                    out.append(("COS", p, q))
                    continue
                from .cosspan import spans as one_each
                got, far = one_each(p, single["tol"], single["degree"], single["most"])
                out += [("COS", p[i:j + 1], q[i:j + 1], crv, far) for i, j, crv in got]
            continue
        deg = src[0]        # Match Original, a rational source: fitted with its degree and spans
        n = max(1, len(set(src[1][deg:len(src[1]) - deg])) - 1)
        n = max(1, min(n, (len(pts) - deg - 1) // 2))
        out.append(("CURVE", _sc().curve_fit([tuple(map(float, q)) for q in pts], deg, n)))
    return out


class SURFCORE_OT_project(bpy.types.Operator):
    """Project: curves onto surfaces, creating curves on surface (pick curves and surfaces)"""
    bl_idname = "surfcore.project"
    bl_label = "Project"
    bl_options = {'REGISTER', 'UNDO'}
    direction: EnumProperty(name="Direction", items=DIRS + [
        ("PICKED", "Picked", "Along a construction vector (Picked Vector, or the one picked with the curves); with Create History the projection follows it when "
                             "it is turned")], default="VIEW")
    picked_vector: bpy.props.StringProperty(name="Picked Vector", description="Direction Picked: the name of a construction vector")
    create: EnumProperty(name="Create", items=[("COS", "Curves on Surface", "Alias' default"),
                                               ("CURVES", "Curves", "Free curves fitted to the projection")],
                         default="COS")
    curve_method: EnumProperty(name="Curve", items=[
        ("MATCH", "Match Original", "The source curve's degree and knots (Alias' default)"),
        ("FIT", "Curve Fit", "The Degree and Spans below")], default="MATCH")
    degree: IntProperty(name="Degree", default=3, min=1, max=9, description="Curve Fit (Alias' default 3)")
    spans: IntProperty(name="Spans", default=1, min=1, max=128, description="Curve Fit (Alias' default 1)")
    single_span: BoolProperty(name="Single Span", default=False,
                              description="Curves on Surface: curves of one span each (not in Alias). Where one span is not within the position tolerance "
                                          "the line is divided into curves tangent to each other")
    single_degree: IntProperty(name="Highest Degree", default=7, min=3, max=9,
                               description="Single Span: the lowest degree from 3 to this one that is well within the position tolerance is used, else the closest one")
    single_most: IntProperty(name="Maximum Curves", default=8, min=1, max=64,
                             description="Single Span: the most curves for one line between sharp corners. If they are not enough, a warning gives the distance")
    samples: IntProperty(name="Samples", default=120, min=8, max=2000)
    history: BoolProperty(name="Create History", default=True,
                          description="The projections follow when the curve or the surface changes (Alias: on)")
    fit_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # ("": fits made before 2026-12-29, curvefit.RULE)
    META_KEEP = ("fit_rule",)
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "direction")
        if self.direction == "PICKED":
            lay.prop_search(self, "picked_vector", context.scene, "objects")
        lay.prop(self, "create")
        if self.create == "CURVES":
            lay.prop(self, "curve_method")
            if self.curve_method == "FIT":
                lay.prop(self, "degree")
                lay.prop(self, "spans")
        else:
            lay.prop(self, "single_span")
            if self.single_span:
                lay.prop(self, "single_degree")
                lay.prop(self, "single_most")
        lay.prop(self, "samples")
        lay.prop(self, "history")

    def execute(self, context):
        from .curveedit import fit_keys, new_curve, picked_curves, world
        from .curvehist import single_options, write_spec
        cs, ss = picked_curves(context), picked_surfaces(context)
        if not cs or not ss:
            self.report({'INFO'}, "Pick curves and the surfaces to project onto")
            return {'CANCELLED'}
        d = None
        if self.direction == "VIEW":
            from .curveedit import view_axis
            d = tuple(-x for x in view_axis(self, context))
        elif self.direction in "XYZ":
            d = {"X": (1.0, 0, 0), "Y": (0, 1.0, 0), "Z": (0, 0, 1.0)}[self.direction]
        elif self.direction == "PICKED":
            from .curveedit import picked_vector_axis
            mine = [o.name for o in context.selected_objects if o.get("sc_construction") == "VECTOR"]
            if mine:
                self.picked_vector = mine[-1]
            try:
                d = picked_vector_axis(self.picked_vector)
            except ValueError as e:
                self.report({'WARNING'}, f"Project: {e}")
                return {'CANCELLED'}
        made, far, wide = [], 0.0, []
        one = {"single": {"degree": self.single_degree, "most": self.single_most}} if self.single_span and self.create == "COS" else {}
        # ("meshes": the inputs that are neither curve nor surface, the depsgraph handler tells of their changes)
        vec = {"picked_vector": self.picked_vector, "meshes": [self.picked_vector]} if self.direction == "PICKED" else {}
        rule = fit_keys(self.fit_rule) if self.create == "CURVES" and self.curve_method == "FIT" else {}
        for c in cs:
            for s in ss:
                got = project_pieces(world(c), sworld(s), d, self.create, self.curve_method, self.degree, self.spans, self.samples, single_options(one), self.fit_rule)
                if one and got:
                    e = max(g[4] for g in got)
                    far = max(far, e)
                    if e > single_options(one)["tol"]:
                        wide.append(f"{c.name} on {s.name}")
                obs = [_make_cos(context, f"{c.name} on {s.name}", g[1], g[2], s, crv=g[3] if len(g) > 3 else None) if g[0] == "COS" else
                       new_curve(context, f"{c.name} proj", g[1]) for g in got]
                if self.history:            # Alias: Create History (on): the pieces follow the curve and the surface
                    write_spec(obs, {"tool": "PROJECT", "curves": [c.name], "surfaces": [s.name], "part": s.name,
                                     "dir": list(d) if d else None, "create": self.create, "curve_method": self.curve_method,
                                     "degree": self.degree, "spans": self.spans, "samples": self.samples, **one, **vec, **rule})
                made += obs
        _select(context, made)
        msg = f"Project: {len(made)} " + ("curve(s) on surface" if self.create == "COS" else "curve(s)")
        if one and made:
            from .units import mm_per_unit
            msg += f" of one span, up to {far * mm_per_unit(context.scene):.4f} mm from the projection"
            if wide:
                msg += f": more than the position tolerance ({', '.join(wide[:3])}{' ...' if len(wide) > 3 else ''}). More Maximum Curves or a higher degree bring it closer"
        self.report({'WARNING' if wide else 'INFO'}, msg)
        return {'FINISHED'} if made else {'CANCELLED'}


def ends_on_edges(Sa, Sb, ch, steps):
    """An intersection curve [(point, uv on Sa, uv on Sb), ...] with its open ends exactly on the surface edge where it
    leaves the surfaces (as Alias, alias_check/INTERSECT_2027.md): the core's tracer works on facets and can stop a
    little before the edge, which then would not be cut through."""
    sc = _sc()
    dom = [*domain(Sa), *domain(Sb)]            # ranges of u, v on Sa and u, v on Sb
    size = [b - a for a, b in dom]

    def edge_point(e):
        p0, x0 = np.array(e[0], dtype=np.float64), np.array([*e[1], *e[2]], dtype=np.float64)
        best = None
        for i in range(4):
            for lim in dom[i]:
                if abs(x0[i] - lim) > 1.5 * size[i] / steps:
                    continue
                x, free = x0.copy(), [j for j in range(4) if j != i]
                x[i] = lim
                for _ in range(20):
                    A = sc.surface_derivs(Sa, float(x[0]), float(x[1]), 1)
                    B = sc.surface_derivs(Sb, float(x[2]), float(x[3]), 1)
                    J = np.array([A[1][0], A[0][1], -np.array(B[1][0]), -np.array(B[0][1])], dtype=np.float64).T
                    r = np.array(A[0][0], dtype=np.float64) - np.array(B[0][0])
                    try:
                        dx = np.linalg.solve(J[:, free], -r)
                    except np.linalg.LinAlgError:
                        break                   # the curve runs along the edge
                    x[free] += dx
                    if any(not lo - 0.5 * s <= v <= hi + 0.5 * s for v, (lo, hi), s in zip(x, dom, size)):
                        break
                    if max(abs(d) / size[j] for d, j in zip(dx, free)) < 1e-13:
                        break
                if any(not lo - 1e-9 * s <= v <= hi + 1e-9 * s for v, (lo, hi), s in zip(x, dom, size)):
                    continue
                if max(abs(x - x0) / size) > 2.0 / steps:
                    continue
                x = np.array([min(max(v, lo), hi) for v, (lo, hi) in zip(x, dom)])
                P = np.array(sc.surface_eval(Sa, [(float(x[0]), float(x[1]))])[0][0])
                Q = np.array(sc.surface_eval(Sb, [(float(x[2]), float(x[3]))])[0][0])
                d = float(np.linalg.norm(P - p0))
                if np.linalg.norm(P - Q) < 1e-9 * max(1.0, float(np.abs(P).max())) and (best is None or d < best[0]):
                    best = (d, tuple(map(float, P)), (float(x[0]), float(x[1])), (float(x[2]), float(x[3])))
        return best

    ch = list(ch)
    if np.linalg.norm(np.array(ch[0][0]) - np.array(ch[-1][0])) < 1e-9:
        return ch                               # a closed curve
    for k in (0, -1):
        e = edge_point(ch[k])
        if e is None:
            continue
        step = float(np.linalg.norm(np.array(ch[k][0]) - np.array(ch[1 if k == 0 else -2][0])))
        if e[0] < 0.25 * step:
            ch[k] = e[1:]
        elif k == 0:
            ch.insert(0, e[1:])
        else:
            ch.append(e[1:])
    return ch


def refine_chain(Sa, Sb, ch, tol):
    """An intersection curve [(point, uv on Sa, uv on Sb), ...] with points added until the straight (u, v) steps stay
    within tol of it on both surfaces (trims follow these steps)."""
    sc = _sc()
    dom = [*domain(Sa), *domain(Sb)]

    def middle(p, q):
        x = 0.5 * (np.array([*p[1], *p[2]], dtype=np.float64) + np.array([*q[1], *q[2]]))
        P, Q = np.array(p[0], dtype=np.float64), np.array(q[0], dtype=np.float64)
        d = Q - P
        n = float(np.linalg.norm(d))
        if n < 4.0 * tol:
            return None
        d /= n
        first = None
        for _ in range(12):
            A = sc.surface_derivs(Sa, float(x[0]), float(x[1]), 1)
            B = sc.surface_derivs(Sb, float(x[2]), float(x[3]), 1)
            a, b = np.array(A[0][0], dtype=np.float64), np.array(B[0][0], dtype=np.float64)
            if first is None:
                first = (a, b)                  # the middle of the straight steps
            J = np.zeros((4, 4))
            J[:3] = np.array([A[1][0], A[0][1], -np.array(B[1][0]), -np.array(B[0][1])], dtype=np.float64).T
            J[3, :2] = d @ np.array(A[1][0]), d @ np.array(A[0][1])
            r = np.append(a - b, d @ (a - 0.5 * (P + Q)))       # the plane through the middle of the chord
            if np.abs(r).max() < 1e-12 * max(1.0, float(np.abs(a).max())):
                break
            try:
                x = x - np.linalg.solve(J, r)
            except np.linalg.LinAlgError:
                return None
            if any(not lo <= v <= hi for v, (lo, hi) in zip(x, dom)):
                return None
        if np.linalg.norm(a - b) > 0.01 * tol or np.linalg.norm(a - 0.5 * (P + Q)) > 0.5 * n:
            return None
        if max(np.linalg.norm(first[0] - a), np.linalg.norm(first[1] - a)) <= tol:
            return None
        return tuple(map(float, a)), (float(x[0]), float(x[1])), (float(x[2]), float(x[3]))

    def over_seam(p, q):                        # the (u, v) jump from one side of a closed surface to the other
        return any(abs(x - y) > 0.5 * (hi - lo) for x, y, (lo, hi) in zip((*p[1], *p[2]), (*q[1], *q[2]), dom))

    def between(p, q, depth):
        m = middle(p, q) if depth < 8 and not over_seam(p, q) else None
        return [] if m is None else between(p, m, depth + 1) + [m] + between(m, q, depth + 1)
    out = [ch[0]]
    for p, q in zip(ch, ch[1:]):
        out += between(p, q, 0) + [q]
    return out


def straight(pts, tol):
    """The line (degree 1) between the ends of `pts` if they all lie on it, else None."""
    P = np.asarray(pts, dtype=np.float64)
    d = P[-1] - P[0]
    n = float(np.linalg.norm(d))
    if n < 1e-12:
        return None
    r = P - P[0]
    s = r @ d / n
    if np.linalg.norm(r - s[:, None] * d / n, axis=1).max() > tol or s.min() < -tol or s.max() > n + tol:
        return None
    return _sc().curve_from_cvs([tuple(map(float, P[0])), tuple(map(float, P[-1]))], 1, "chord")


def clip_to_faces(ch, faces, cut_start=0.0):
    """The parts of an intersection curve [(point, uv on Sa, uv on Sb), ...] that lie on the trimmed faces, as Alias
    (alias_check/INTERSECT_2027.md). faces: [(1 or 2: which uv, trim loops, domain)]. A curve along a trim edge
    counts as on the face; a closed curve's start is no cut, unless cut_start is given (see whole_pieces)."""
    from .trimregions import inside_loops
    n = len(ch) - 1
    cuts, tests = {0.0, float(n)}, []
    for which, loops, dom in faces:
        o = np.array([dom[0][0], dom[1][0]], dtype=np.float64)
        s = np.array([dom[0][1], dom[1][1]], dtype=np.float64) - o
        C = (np.array([p[which] for p in ch], dtype=np.float64) - o) / s
        L = [(np.array(lp, dtype=np.float64) - o) / s for lp in loops]
        A = np.vstack(L)
        E = np.vstack([np.roll(lp, -1, axis=0) for lp in L]) - A
        D = C[1:] - C[:-1]
        for i in range(n):
            w = A - C[i]
            den = D[i, 0] * E[:, 1] - D[i, 1] * E[:, 0]
            ok = np.abs(den) > 1e-12 * (np.hypot(*D[i]) * np.hypot(E[:, 0], E[:, 1]) + 1e-300)
            if not ok.any():
                continue
            t = (w[ok, 0] * E[ok, 1] - w[ok, 1] * E[ok, 0]) / den[ok]
            q = (w[ok, 0] * D[i, 1] - w[ok, 1] * D[i, 0]) / den[ok]
            cuts.update(i + float(x) for x, y in zip(t, q) if 0.0 <= x <= 1.0 and -1e-9 <= y <= 1.0 + 1e-9)
        tests.append((C, [[tuple(p) for p in lp] for lp in L], A, E))

    def at(C, x):
        i = min(int(x), n - 1)
        return C[i] + (x - i) * (C[i + 1] - C[i])

    def on_face(x):
        for C, L, A, E in tests:
            p = at(C, x)
            if inside_loops(tuple(p), L):
                continue
            e2 = np.maximum((E * E).sum(axis=1), 1e-300)
            f = np.clip(((p - A) * E).sum(axis=1) / e2, 0.0, 1.0)
            if np.hypot(*(p - A - f[:, None] * E).T).min() > 1e-5:
                return False
        return True
    cs = [0.0]
    for x in sorted(cuts):
        if x - cs[-1] > 1e-7:
            cs.append(x)
    cs[-1] = float(n)
    runs = []
    for a, b in zip(cs, cs[1:]):
        if on_face(0.5 * (a + b)):
            if runs and runs[-1][1] == a:
                runs[-1][1] = b
            else:
                runs.append([a, b])

    def point(x):
        i = min(int(x), n - 1)
        f = x - i
        if f < 1e-9 or f > 1.0 - 1e-9:
            return ch[i if f < 0.5 else i + 1]
        return tuple(tuple(float(p + f * (q - p)) for p, q in zip(ch[i][m], ch[i + 1][m])) for m in range(3))

    def part(a, b):
        return [point(a)] + [ch[j] for j in range(int(a) + 1, n + 1) if a + 1e-9 < j < b - 1e-9] + [point(b)]
    out = [part(a, b) for a, b in runs]
    closed = np.linalg.norm(np.array(ch[0][0]) - np.array(ch[-1][0])) < 1e-9
    same_uv = all(np.allclose(ch[0][m], ch[-1][m], atol=1e-9) for m in (1, 2))
    if closed and same_uv and len(runs) > 1 and runs[0][0] == 0.0 and runs[-1][1] == float(n) and not whole_pieces(out[-1], out[0], cut_start):
        out[0] = out.pop() + out[0][1:]
    return out


def seam_parts(Sa, Sb, ch):
    """An intersection curve [(point, uv on Sa, uv on Sb), ...] cut where it passes the seam of a surface closed in u or
    v (as Alias: its curve on surface starts and ends at the seam; before, the (u, v) line jumped across the whole
    surface there). A closed curve starts at a seam point."""
    sc = _sc()
    dom = [*domain(Sa), *domain(Sb)]
    P = [np.asarray(p[0], dtype=np.float64) for p in ch]
    scale = max(1.0, max(float(np.abs(p).max()) for p in P))

    def seam(i):
        S, d = (Sa, i) if i < 2 else (Sb, i - 2)
        lo, hi = dom[2 * (i // 2) + 1 - d]
        E = [np.array(sc.surface_eval(S, [(x, lo + f * (hi - lo)) if d == 0 else (lo + f * (hi - lo), x)
                                          for f in (0.0, 0.3, 0.7, 1.0)])[0]) for x in dom[i]]
        return float(np.abs(E[0] - E[1]).max()) < 1e-9 * scale and float(np.ptp(E[0], axis=0).max()) > 1e-9 * scale
    seams = [i for i in range(4) if seam(i)]
    if not seams:
        return [ch]
    X = [np.array([*p[1], *p[2]], dtype=np.float64) for p in ch]

    def on_seam(x0, i, lim):
        x, free = x0.copy(), [j for j in range(4) if j != i]
        x[i] = lim
        for _ in range(20):
            A = sc.surface_derivs(Sa, float(x[0]), float(x[1]), 1)
            B = sc.surface_derivs(Sb, float(x[2]), float(x[3]), 1)
            J = np.array([A[1][0], A[0][1], -np.array(B[1][0]), -np.array(B[0][1])], dtype=np.float64).T
            r = np.array(A[0][0], dtype=np.float64) - np.array(B[0][0])
            if np.abs(r).max() < 1e-12 * scale:
                return x
            try:
                x[free] -= np.linalg.solve(J[:, free], r)
            except np.linalg.LinAlgError:
                return None
            if any(not lo <= v <= hi for v, (lo, hi) in zip(x, dom)):
                return None
        return None

    def entry(x):
        return (tuple(map(float, sc.surface_eval(Sa, [(float(x[0]), float(x[1]))])[0][0])), (float(x[0]), float(x[1])),
                (float(x[2]), float(x[3])))
    parts, cur = [], [ch[0]]
    for a, b, p, q in zip(X, X[1:], ch, ch[1:]):
        i = next((i for i in seams if abs(a[i] - b[i]) > 0.5 * (dom[i][1] - dom[i][0])), None)
        if i is not None:
            lo, hi = dom[i]
            here, there = (hi, lo) if a[i] > b[i] else (lo, hi)
            x = on_seam(a, i, here)
            if x is None:
                f = (here - a[i]) / ((here - a[i]) + (b[i] - there)) if here != a[i] or b[i] != there else 0.5
                x = a + f * (b - a)
                x[i] = here
            y = x.copy()
            y[i] = there
            for j in range(4):                      # the other parameters as on the far side (a second seam there)
                if j != i and j in seams and abs(y[j] - b[j]) > 0.5 * (dom[j][1] - dom[j][0]):
                    y[j] = dom[j][0] if b[j] < 0.5 * sum(dom[j]) else dom[j][1]
            e = entry(x)
            if np.linalg.norm(np.subtract(e[0], cur[-1][0])) > 1e-9 * scale:
                cur.append(e)
            else:
                cur[-1] = e
            parts.append(cur)
            cur = [entry(y)]
            if np.linalg.norm(np.subtract(q[0], cur[0][0])) <= 1e-9 * scale:
                continue
        cur.append(q)
    parts.append(cur)
    if len(parts) > 1 and np.linalg.norm(P[0] - P[-1]) < 1e-9 and np.allclose(X[0], X[-1], atol=1e-9):
        parts[0] = parts.pop() + parts[0][1:]       # a closed curve: from seam to seam
    return [p for p in parts if len(p) > 1]


def alias_start(Sa, Sb, ch):
    """A closed intersection curve [(point, uv on Sa, uv on Sb), ...] turned to where Alias starts it, as far as that is known
    (alias_check/INTERSECT_2027.md, "Where a closed curve starts"): Alias runs along the second surface's normal x the first
    one's, and ends where it leaves the last patch (between the inner knots) of the second surface that it passes. The direction
    stays Surfcore's here (alias_way turns the curves). A curve that crosses no inner knot of the second surface keeps its start; knots of a direction of degree 1
    do not count (the one recording with such a surface started elsewhere)."""
    sc = _sc()
    dom = [*domain(Sa), *domain(Sb)]
    lines = [sorted({float(x) for x in kn if lo + 1e-9 * (hi - lo) < x < hi - 1e-9 * (hi - lo)}) if d > 1 else []
             for d, kn, (lo, hi) in ((Sb[0], Sb[2], dom[2]), (Sb[1], Sb[3], dom[3]))]
    X = np.array([[*p[1], *p[2]] for p in ch], dtype=np.float64)
    if not any(lines) or np.abs(X[0] - X[-1]).max() > 1e-9 or np.linalg.norm(np.subtract(ch[0][0], ch[-1][0])) > 1e-9:
        return ch
    patch = [tuple(int(np.searchsorted(k, x[2 + i], side="right")) for i, k in enumerate(lines)) for x in X[:-1]]
    if len(set(patch)) == 1:
        return ch
    best = (0.0, 1.0)                               # which way Alias runs, where the surfaces cross at the steepest angle
    for i in range(0, len(ch) - 1, max(1, len(ch) // 16)):
        A, B = sc.surface_derivs(Sa, *map(float, X[i][:2]), 1), sc.surface_derivs(Sb, *map(float, X[i][2:]), 1)
        a, b = (np.cross(D[1][0], D[0][1]) for D in (A, B))
        c = np.cross(b, a) / max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-300)
        if np.linalg.norm(c) > best[0]:
            best = (float(np.linalg.norm(c)), float(np.sign(c @ np.subtract(ch[i + 1][0], ch[i][0]))))
    n, last, step = len(patch), max(patch), 1 if best[1] >= 0 else -1
    i = next(i for i in range(n) if patch[i] == last and patch[(i + step) % n] != last)
    j = (i + step) % n
    hits = [((g - X[i][2 + m]) / (X[j][2 + m] - X[i][2 + m]), 2 + m, g) for m, k in enumerate(lines) for g in k
            if min(X[i][2 + m], X[j][2 + m]) <= g <= max(X[i][2 + m], X[j][2 + m]) and X[i][2 + m] != X[j][2 + m]]
    if not hits:
        return ch
    t, m, g = min(hits)
    x, free = X[i] + t * (X[j] - X[i]), [q for q in range(4) if q != m]
    x[m] = g
    for _ in range(20):                             # the point of the curve on that knot line
        A, B = sc.surface_derivs(Sa, float(x[0]), float(x[1]), 1), sc.surface_derivs(Sb, float(x[2]), float(x[3]), 1)
        J = np.array([A[1][0], A[0][1], -np.array(B[1][0]), -np.array(B[0][1])], dtype=np.float64).T
        try:
            dx = np.linalg.solve(J[:, free], np.array(B[0][0], dtype=np.float64) - np.array(A[0][0]))
        except np.linalg.LinAlgError:
            return ch
        x[free] += dx
        if any(not lo <= v <= hi for v, (lo, hi) in zip(x, dom)):
            return ch
        if np.abs(dx).max() < 1e-13 * max(hi - lo for lo, hi in dom):
            break
    P = tuple(map(float, sc.surface_eval(Sa, [(float(x[0]), float(x[1]))])[0][0]))
    size = float(np.linalg.norm(np.subtract(ch[j][0], ch[i][0])))
    if np.linalg.norm(np.subtract(P, ch[i][0])) > 1.5 * size:
        return ch
    at = (P, (float(x[0]), float(x[1])), (float(x[2]), float(x[3])))
    a, b = (i, j) if step > 0 else (j, i)           # in the order of ch: ... a, the start, b ...
    ring = [ch[(b + q) % n] for q in range(n)]
    ring = [p for q, p in enumerate(ring) if q not in (0, n - 1) or np.linalg.norm(np.subtract(p[0], P)) > 1e-6 * size]
    return [at, *ring, at]


def whole_pieces(p, q, cut_start):
    """Do the last and the first piece of a closed curve that a trim edge cuts stay two, cut at the curve's start (Alias)?
    cut_start: 0 = no (older histories, the tools that only trim along the curves), else the shortest piece there."""
    return cut_start > 0.0 and all(float(np.linalg.norm(np.diff([e[0] for e in x], axis=0), axis=1).sum()) >= cut_start for x in (p, q))


def joined(parts, m, cut_start=0.0):
    """Intersection pieces put together again where they run on in the (u, v) of surface m (1 or 2)."""
    def meets(p, q):
        return all(np.allclose(p[-1][i], q[0][i], rtol=0.0, atol=1e-9) for i in (0, m))
    out = []
    for p in parts:
        if out and meets(out[-1], p):
            out[-1] = out[-1] + p[1:]
        else:
            out.append(list(p))
    if len(out) > 1 and meets(out[-1], out[0]) and not whole_pieces(out[-1], out[0], cut_start):
        out[0] = out.pop() + out[0][1:]
    return out


def intersection_parts(Sa, Sb, ch, steps, tol, faces, cut_start=False):
    """One traced intersection curve made ready for both surfaces: [(points, [(point, uv a, uv b), ...])] for Sa and the
    same for Sb. faces: the trimmed ones, see clip_to_faces. cut_start (Intersect, Alias): a closed curve that a trim edge
    cuts is also cut at its start, which is the seam if one of the surfaces is closed there, else alias_start. A curve that passes the seam of the very surface it lies on starts there anyway."""
    ch = ends_on_edges(Sa, Sb, ch, steps)
    parts = seam_parts(Sa, Sb, ch)
    if len(parts) == 1 and parts[0] is ch and not faces:
        one = [([p[0] for p in ch], refine_chain(Sa, Sb, ch, tol))]
        return one, one
    if faces and cut_start and len(parts) == 1:
        parts = [alias_start(Sa, Sb, parts[0])]
    parts = [refine_chain(Sa, Sb, p, tol) for p in parts]
    cut = {1: 0.0, 2: 0.0}
    if faces:
        if cut_start:
            for m in cut:                       # (closed in the (u, v) of surface m: no seam of m is passed)
                w = joined(parts, m)
                if len(w) == 1 and all(np.allclose(w[0][0][i], w[0][-1][i], rtol=0.0, atol=1e-9) for i in (0, m)):
                    cut[m] = 100.0 * tol
        parts = [q for p in parts for q in clip_to_faces(p, faces, max(cut.values()))]

    def ready(p):
        step = max(1, len(p) // 400)                # enough points for the 3D curve
        return [q[0] for q in p[:-1:step]] + [p[-1][0]], p
    return tuple([ready(p) for p in joined(parts, m, cut[m])] for m in (1, 2))


def crossings(Sa, Sb, chains, r):
    """Where branches of the intersection cross (the surfaces touch there and each passes through the other, as a saddle
    through its tangent plane): [(point, uv on Sa, uv on Sb)]."""
    sc = _sc()
    dom = np.array([*domain(Sa), *domain(Sb)], dtype=np.float64)
    size = max(float(np.ptp(np.asarray(S[6], dtype=np.float64), axis=0).max()) for S in (Sa, Sb)) or 1.0

    def both(x, order):
        return (sc.surface_derivs(Sa, float(x[0]), float(x[1]), order), sc.surface_derivs(Sb, float(x[2]), float(x[3]), order))

    def unit(D):
        n = np.cross(D[1][0], D[0][1])
        return n / max(float(np.linalg.norm(n)), 1e-300)

    def miss(x):
        A, B = both(x, 1)
        na, nb = unit(A), unit(B)
        c = np.cross(na, nb)
        return np.r_[(np.array(A[0][0]) - np.array(B[0][0])) / size, c], float(np.linalg.norm(c))
    out = []
    for ch in chains:
        X = np.array([[*p[1], *p[2]] for p in ch], dtype=np.float64)
        s = np.array([miss(x)[1] for x in X])
        for i in range(len(ch)):
            if s[i] > 0.4 or s[i] > s[max(i - 1, 0)] or s[i] > s[min(i + 1, len(ch) - 1)]:
                continue
            x, w = X[i].copy(), dom[:, 1] - dom[:, 0]
            for _ in range(30):                             # both points equal, both normals parallel
                f, _c = miss(x)
                J = np.empty((6, 4))
                for j in range(4):
                    h = 1e-6 * w[j] * (-1.0 if x[j] + 1e-6 * w[j] > dom[j, 1] else 1.0)
                    y = x.copy()
                    y[j] += h
                    J[:, j] = (miss(y)[0] - f) / h
                step = np.linalg.lstsq(J, -f, rcond=1e-9)[0]
                x = np.clip(x + step, dom[:, 0], dom[:, 1])
                if np.abs(step / w).max() < 1e-13:
                    break
            f, c = miss(x)
            A, B = both(x, 2)
            p = 0.5 * (np.array(A[0][0]) + np.array(B[0][0]))
            if np.abs(f[:3]).max() > 1e-9 or c > 1e-6 or np.linalg.norm(p - np.array(ch[i][0])) > 2.0 * r:
                continue
            if any(np.linalg.norm(p - np.array(q[0])) < 0.1 * r for q in out):
                continue
            n = unit(A)                                     # height of each surface over the common tangent plane
            e1 = np.array(A[1][0]) / np.linalg.norm(A[1][0])
            e2 = np.cross(n, e1)
            H = []
            for D in (A, B):
                T = np.array([[np.dot(D[1][0], e1), np.dot(D[0][1], e1)], [np.dot(D[1][0], e2), np.dot(D[0][1], e2)]])
                L = np.array([[np.dot(D[2][0], n), np.dot(D[1][1], n)], [np.dot(D[1][1], n), np.dot(D[0][2], n)]])
                Ti = np.linalg.inv(T)
                H.append(Ti.T @ L @ Ti)
            k = np.linalg.eigvalsh(H[0] - H[1])
            if k[0] * k[1] < 0.0 and min(abs(k)) > 1e-4 * max(abs(k)):
                out.append((tuple(map(float, p)), (float(x[0]), float(x[1])), (float(x[2]), float(x[3]))))
    return out


def split_crossings(Sa, Sb, chains):
    """Traced intersection curves cut where branches cross: every branch ends at the crossing point, as Alias (the tracer
    runs round the corner from one branch into the other there)."""
    chains = [ch for ch in chains if len(ch) >= 2]
    if not chains:
        return chains
    r = 1.5 * max(float(np.linalg.norm(np.diff(np.array([p[0] for p in ch], dtype=np.float64), axis=0), axis=1).max())
                  for ch in chains)
    dom = [*domain(Sa), *domain(Sb)]

    def on_edge(p):
        return any(min(v - lo, hi - v) < 1e-3 * (hi - lo) for v, (lo, hi) in zip((*p[1], *p[2]), dom))
    done = []
    for x in crossings(Sa, Sb, chains, r):
        out = []
        for ch in chains:
            near = np.linalg.norm(np.array([p[0] for p in ch], dtype=np.float64) - np.array(x[0]), axis=1) < r
            if not near.any():
                out.append(ch)
                continue
            n, i, legs = len(ch), 0, []
            while i < n:                                    # the stretches away from the crossing, each with its ends
                if near[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < n and not near[j + 1]:
                    j += 1
                a = [x] if i > 0 and not (near[0] and near[:i].all() and on_edge(ch[0])) else []
                b = [x] if j < n - 1 and not (near[j + 1:].all() and on_edge(ch[-1])) else []
                legs.append((a or list(ch[:i])) + list(ch[i:j + 1]) + (b or list(ch[j + 1:])))
                i = j + 1
            closed = np.allclose(ch[0][0], ch[-1][0], rtol=0.0, atol=1e-9) and np.allclose(ch[0][1:], ch[-1][1:], atol=1e-9)
            if closed and not near[0] and len(legs) > 1 and not any(ch[0] is y for y in done):
                legs[0] = legs.pop() + legs[0][1:]
            out += [q for q in legs if len(q) >= 2]
        chains = out
        done.append(x)
    return chains


def drop_covered(parts, tol):
    """Curves without those that only run along another one again (fragments of the tracer at a patch edge)."""
    P = [np.array([p[0] for p in q], dtype=np.float64) for q in parts]
    size = [float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) for p in P]
    keep = []
    for i in sorted(range(len(P)), key=lambda i: -size[i]):
        def covered(j):
            A, D = P[j][:-1], np.diff(P[j], axis=0)
            w = P[i][:, None] - A
            t = np.clip((w * D).sum(2) / np.maximum((D * D).sum(1), 1e-300), 0.0, 1.0)
            return float(np.linalg.norm(w - t[..., None] * D, axis=2).min(1).max()) < tol
        if not any(covered(j) for j in keep):
            keep.append(i)
    return [parts[i] for i in sorted(keep)]


ALIAS_WAY = False       # new runs of Intersect take alias_way: off, one of the 22 recorded runs contradicts it (alias_check/INTERSECT_2027.md)


def alias_way(Sa, Sb, part):
    """1, or -1 when the intersection curve [(point, uv on Sa, uv on Sb), ...] runs against Alias' direction: along the second
    surface's normal x the first one's (alias_check/INTERSECT_2027.md). The longer a stretch and the steeper the surfaces cross there, the more it counts."""
    sc, total = _sc(), 0.0
    for i in range(0, len(part) - 1, max(1, len(part) // 24)):
        p, q = part[i], part[i + 1]
        n = []
        for S, m in ((Sa, 1), (Sb, 2)):
            D = sc.surface_derivs(S, *(0.5 * (float(x) + float(y)) for x, y in zip(p[m], q[m])), 1)
            c = np.cross(D[1][0], D[0][1])
            n.append(c / max(float(np.linalg.norm(c)), 1e-300))
        total += float(np.cross(n[1], n[0]) @ np.subtract(q[0], p[0]))
    return -1 if total < 0.0 else 1


def intersection_curves(Sa, Sb, steps, tol, faces, cut_start=False, alias_dir=False):
    """Every intersection curve of two surfaces, ready for both (see intersection_parts): (those on Sa, those on Sb).
    cut_start, alias_dir (the curves run Alias' way): only Intersect itself asks for them, Trim Surface and the shell tools do not."""
    out = ([], [])
    for ch in split_crossings(Sa, Sb, [c for c in _sc().intersect_surfaces(Sa, Sb, steps) if len(c) >= 4]):
        for m, got in enumerate(intersection_parts(Sa, Sb, ch, steps, 0.1 * tol, faces, cut_start)):
            out[m].extend(got)
    if alias_dir:
        out = tuple([(pts, p) if alias_way(Sa, Sb, p) > 0 else (pts[::-1], p[::-1]) for pts, p in L] for L in out)
    keep = [drop_covered([p for _pts, p in L], tol) for L in out]
    return tuple([q for q in L if any(q[1] is k for k in K)] for L, K in zip(out, keep))


def intersection_lines(S, other, steps=32):
    """The (u, v) lines on S where it crosses another surface (Trim Surface)."""
    tol = max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    return [[p[1] for p in part] for _pts, part in intersection_curves(S, other, steps, tol, [])[0]]


def plane_surface(ob, S):
    """A construction plane as a flat patch that reaches past the surface S on all sides."""
    M = ob.matrix_world
    o = np.array(M.translation, dtype=np.float64)
    z = np.array(M.col[2][:3], dtype=np.float64)
    x = np.array(M.col[0][:3], dtype=np.float64)
    z /= np.linalg.norm(z)
    x -= (x @ z) * z
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    P = np.asarray(S[6], dtype=np.float64)
    c = 0.5 * (P.min(axis=0) + P.max(axis=0))
    c = c - ((c - o) @ z) * z
    r = 0.75 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    pts = [tuple(map(float, c + a * r * x + b * r * y)) for a in (-1, 1) for b in (-1, 1)]
    return (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None)


class SURFCORE_OT_intersect(bpy.types.Operator):
    """Intersect: curves on surface where the picked surfaces cross (on their trimmed faces only), or where surfaces
    cross a picked construction plane. A closed curve cut by a trim edge is also cut at its start; the curves run as in Alias"""
    bl_idname = "surfcore.intersect"
    bl_label = "Intersect"
    bl_options = {'REGISTER', 'UNDO'}
    steps: IntProperty(name="Search grid", default=32, min=4, max=200)
    on: EnumProperty(name="Create Curves on Surface", items=[
        ("BOTH", "On Both Surfaces", "A curve on surface on each of the two"),
        ("FIRST", "On First Surface", "Only on the first picked surface (Alias: the surfaces picked first)")],
        default="BOTH")
    history: BoolProperty(name="Create History", default=True,
                          description="The curves follow when the surfaces change (Alias: on)")

    def execute(self, context):
        from .curvehist import write_spec
        from .importing import TRIM_KEY
        ss = picked_surfaces(context)
        planes = [o for o in context.selected_objects if o.get("sc_construction") == "PLANE"]
        if len(ss) < 2 and not (ss and planes):
            self.report({'INFO'}, "Pick two or more surfaces (or surfaces and a construction plane)")
            return {'CANCELLED'}
        made = []
        tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
        was, cut, way = {}, True, ALIAS_WAY                  # opened again: the trims from when the curves were made, and their rules
        if getattr(self, "sc_reopen", ""):
            from .history import family
            for o in family(bpy.data.objects[json.loads(self.sc_reopen)["ob"]]):
                sp = json.loads(o.get("sc_build", "{}"))
                if sp.get("tool") == "INTERSECT":
                    was.update(sp["loops"])
                    cut, way = bool(sp.get("cut_start")), bool(sp.get("alias_dir"))

        def loops(o):
            return was[o.name] if o.name in was else current_loops(o) if TRIM_KEY in o else None
        for i in range(1 if self.on == "FIRST" else len(ss)):
            for j in range(i + 1, len(ss)):
                Sa, Sb = sworld(ss[i]), sworld(ss[j])
                faces = [(m, loops(o), domain(S)) for m, o, S in ((1, ss[i], Sa), (2, ss[j], Sb)) if loops(o)]
                on_a, on_b = intersection_curves(Sa, Sb, self.steps, tol, faces, cut, way)
                obs = ([_make_cos(context, f"{ss[i].name} x {ss[j].name}", pts, [p[1] for p in part], ss[i], line=True)
                        for pts, part in on_a],
                       [_make_cos(context, f"{ss[j].name} x {ss[i].name}", pts, [p[2] for p in part], ss[j], line=True)
                        for pts, part in (on_b if self.on == "BOTH" else [])])
                if self.history:            # Alias: Create History (on); the trims are the ones of now
                    for m, got in ((1, obs[0]), (2, obs[1])):
                        write_spec(got, {"tool": "INTERSECT", "curves": [], "surfaces": [ss[i].name, ss[j].name],
                                         "part": [ss[i].name, ss[j].name, m], "steps": self.steps,
                                         "loops": {o.name: loops(o) for o in (ss[i], ss[j])},
                                         **({"cut_start": True} if cut else {}), **({"alias_dir": True} if way else {})})
                made += obs[0] + obs[1]
        for o in ss if planes else []:                  # Alias: "Only creating curves on first surface!" (no history in Surfcore)
            for pl in planes:
                Sa = sworld(o)
                Sb = plane_surface(pl, Sa)
                faces = [(1, current_loops(o), domain(Sa))] if TRIM_KEY in o else []
                for pts, part in intersection_curves(Sa, Sb, self.steps, tol, faces, True, ALIAS_WAY)[0]:
                    made.append(_make_cos(context, f"{o.name} x {pl.name}", pts, [p[1] for p in part], o, line=True))
        _select(context, made)
        self.report({'INFO'}, f"Intersect: {len(made)} curve(s) on surface")
        return {'FINISHED'} if made else {'CANCELLED'}


STAGES_KEY = "sc_trim_stages"     # earlier trims of a surface (JSON list; "" = untrimmed), for Untrim Last Stage


def push_stage(ob, before):
    st = json.loads(ob.get(STAGES_KEY, "[]"))
    st.append(before or "")
    ob[STAGES_KEY] = json.dumps(st[-32:])


def curve_belongs(c, ob):
    """Is curve `c` a trim curve of surface `ob`? A curve on surface: only on its own surface. A free curve:
    when its projection along the normals lands inside the surface (several surfaces are trimmed in one
    run, each with its own curves)."""
    if COS_KEY in c:
        return json.loads(c[COS_KEY]).get("surface") == ob.name
    S = sworld(ob)
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    (u0, u1), (v0, v1) = (ku[du], ku[-du - 1]), (kv[dv], kv[-dv - 1])
    eu, ev = 1e-6 * (u1 - u0), 1e-6 * (v1 - v0)
    from .curveedit import world
    crv = world(c)
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    inside = 0
    for t in np.linspace(a, b, 9):
        u, v, _d = _sc().surface_closest(S, tuple(_sc().curve_eval(crv, float(t), 0)[0]))
        if u0 + eu < u < u1 - eu and v0 + ev < v < v1 - ev:
            inside += 1
    return inside >= 2


def trim_click(context, ob, click_uv, curve_names, mode="KEEP"):
    """One Trim click on surface `ob` at (u, v): KEEP the clicked piece, DISCARD it, or DIVIDE (Alias'
    trim types): the surface keeps the clicked piece and a copy gets the rest. Returns (cuts, copy)."""
    from .importing import TRIM_KEY
    before = ob.get(TRIM_KEY, "")
    copy = None
    if mode == "DIVIDE":
        loops = json.loads(before)["loops"] if before else None
        copy = new_surface(context, ob.name, sworld(ob), like=ob, loops=loops)
    n = 0
    for cn in curve_names:
        c = object_named(cn)
        if c is None or not curve_belongs(c, ob):
            continue
        uv = cos_uv(c, ob)
        if trim_with_uv(ob, uv, click_uv, keep_click=(mode != "DISCARD")):
            n += 1
            if copy is not None:
                trim_with_uv(copy, uv, click_uv, keep_click=False)
    if n:
        push_stage(ob, before)
        trim_followers(ob.name)
    elif copy is not None:
        me = copy.data
        for d in list(copy.children):
            bpy.data.objects.remove(d)
        bpy.data.objects.remove(copy)
        if me.users == 0:
            bpy.data.meshes.remove(me)
        copy = None
    return n, copy


class SURFCORE_OT_untrim(bpy.types.Operator):
    """Untrim (Alias): back to the trim before the last one (Untrim Stages: Last, the default) or to the natural
    boundary (All); optionally delete the surface's curves on surface (used in a trim, or free ones)"""
    bl_idname = "surfcore.untrim"
    bl_label = "Untrim"
    bl_options = {'REGISTER', 'UNDO'}

    stages: bpy.props.EnumProperty(name="Untrim Stages", items=[("LAST", "Last", "Undo only the last trim (Alias default)"),
                                                                ("ALL", "All", "Back to the natural boundary")],
                                   default="LAST")
    delete_used: bpy.props.BoolProperty(name="Used in Trim", default=False,
                                        description="Delete the curves on surface that a trim used (trim edges)")
    delete_free: bpy.props.BoolProperty(name="Not used in Trim", default=False,
                                        description="Delete the free curves on surface")

    def draw(self, context):
        L = self.layout
        L.row().prop(self, "stages", expand=True)
        L.label(text="Delete Curves on Surface")
        row = L.row()
        row.prop(self, "delete_used")
        row.prop(self, "delete_free")

    def execute(self, context):
        from . import display_child, rebuild_display
        from .importing import TRIM_KEY
        from .trimtool import STAGE_COS_KEY, USED_KEY
        obs = picked_surfaces(context)
        for ob in obs:
            freed = set()
            if TRIM_KEY not in ob:                   # Alias takes trimmed surfaces only ("Select a TRIMMED surface to
                if len(obs) == 1:                    # untrim."): the free curves of an untrimmed one stay
                    self.report({'WARNING'}, f"{ob.name} is not trimmed")
                continue
            else:
                prev = ""
                cos_st = json.loads(ob.get(STAGE_COS_KEY, "[]"))
                if self.stages == "LAST":
                    st = json.loads(ob.get(STAGES_KEY, "[]"))
                    if st:
                        prev = st.pop()
                        ob[STAGES_KEY] = json.dumps(st)
                    if cos_st:
                        freed = set(cos_st.pop())
                        ob[STAGE_COS_KEY] = json.dumps(cos_st)
                else:
                    ob[STAGES_KEY] = "[]"
                    ob[STAGE_COS_KEY] = "[]"
                from .trimorder import undone                    # the trim with history is gone
                known, loops = undone(ob, self.stages == "LAST")
                if known:                            # (where a fillet before it cuts the surface now)
                    prev = json.dumps({"loops": loops}) if loops else ""
                if prev:
                    ob[TRIM_KEY] = prev
                else:
                    del ob[TRIM_KEY]
                    d = display_child(ob)
                    if d is not None:
                        bpy.data.objects.remove(d)
                rebuild_display(ob)
                trim_followers(ob.name)
            # curves on surface: the ones the undone stages used are free again, or deleted as asked (Alias 2027.1,
            # 2026-12-13: Untrim Last with Used in Trim deleted only the last stage's curve; the first stage's stayed
            # in the trim)
            said = json.dumps(ob.name)                  # (as it stands in their keys)
            for cname in [o.name for o in with_keys((COS_KEY,)) if said in str(o[COS_KEY])]:
                c = object_named(cname)
                if c is None:
                    continue
                try:
                    if json.loads(c[COS_KEY]).get("surface") != ob.name:
                        continue
                except ValueError:
                    continue
                used = bool(c.get(USED_KEY))
                undone = used and (self.stages == "ALL" or TRIM_KEY not in ob or c.name in freed)
                if (undone and self.delete_used) or (not used and self.delete_free):
                    for d in list(c.children):
                        bpy.data.objects.remove(d)
                    bpy.data.objects.remove(c)
                elif undone:
                    del c[USED_KEY]
        return {'FINISHED'}


def _loop_corners(S, loop, min_turn=30.0):
    """Indices of the corners of a closed uv loop (sharpest turns in model space), in loop order."""
    sc = _sc()
    P = np.array(sc.surface_eval(S, [tuple(p) for p in loop])[0])
    n = len(P)
    turns = np.zeros(n)
    for i in range(n):
        a = P[i] - P[(i - 2) % n]
        b = P[(i + 2) % n] - P[i]
        la, lb = np.linalg.norm(a), np.linalg.norm(b)
        if la > 0 and lb > 0:
            turns[i] = np.degrees(np.arccos(np.clip(np.dot(a, b) / (la * lb), -1, 1)))
    cand = [i for i in range(n) if turns[i] >= min_turn and turns[i] >= turns[(i - 1) % n] and turns[i] >= turns[(i + 1) % n]]
    # one corner per sharp region
    cand.sort(key=lambda i: -turns[i])
    picked = []
    for i in cand:
        if all(min(abs(i - j), n - abs(i - j)) > 3 for j in picked):
            picked.append(i)
    return sorted(picked), P                    # (the four sharpest before: a five-sided region lost a corner)


def _iso_rect(S, loop, tol=1e-6):
    """(ua, ub, va, vb) when the trim loop runs only along isoparms of S (a parameter rectangle)."""
    (u0, u1), (v0, v1) = domain(S)
    uv = np.array(loop, dtype=float)
    us, vs = uv[:, 0], uv[:, 1]
    ua, ub, va, vb = us.min(), us.max(), vs.min(), vs.max()
    tu, tv = tol * (u1 - u0), tol * (v1 - v0)
    if ub - ua <= tu or vb - va <= tv:
        return None
    on = (np.abs(us - ua) < tu) | (np.abs(us - ub) < tu) | (np.abs(vs - va) < tv) | (np.abs(vs - vb) < tv)
    # every side must run along u or v (a diagonal between two boundary points is not an isoparm)
    d = np.diff(np.vstack([uv, uv[:1]]), axis=0)
    straight = (np.abs(d[:, 0]) < tu) | (np.abs(d[:, 1]) < tv)
    return (ua, ub, va, vb) if on.all() and straight.all() else None


def _sub_surface(S, rect):
    """The exact piece of S over the parameter rectangle (keeps degrees, cuts at the trim lines)."""
    sc = _sc()
    (u0, u1), (v0, v1) = domain(S)
    ua, ub, va, vb = rect
    for d, lo, hi in (("u", (ua - u0) / (u1 - u0), (ub - u0) / (u1 - u0)),
                      ("v", (va - v0) / (v1 - v0), (vb - v0) / (v1 - v0))):
        if hi < 1.0 - 1e-9:
            S = sc.surface_split(S, d, hi)[0]
        if lo > 1e-9:
            S = sc.surface_split(S, d, lo / hi)[1]
    return S


def _spans(knots, p):
    inner = sorted(set(round(k, 12) for k in knots[p:len(knots) - p]))
    return max(len(inner) - 1, 1)


def _corners_at_point(S, loop):
    """(the corners of a trim loop as _loop_corners finds them, the certain ones among them): where the loop runs along a side of S that is one
    point, that stretch is a side of the region (Alias 2027.1, alias_check/points_2027.json) and its two ends are corners, which cannot be seen in space."""
    from .pointedge import tips_of
    corners, _ = _loop_corners(S, loop)
    n, ends, inside = len(loop), set(), set()
    for e, _p in tips_of(S):
        c, (lo, hi) = "UV".index(e[0]), domain(S)["UV".index(e[0])]
        at = lo if e[1] == "0" else hi
        on = [abs(q[c] - at) <= 1e-7 * (hi - lo) for q in loop]
        if all(on):
            continue
        for i in range(n):
            if on[i] and not on[i - 1] and on[(i + 1) % n]:             # a stretch starts here (one point alone is a corner like any other)
                j = i
                while on[(j + 1) % n]:
                    j += 1
                ends |= {i, j % n}
                inside |= {x % n for x in range(i - 2, j + 3)}
    return sorted(ends | {i for i in corners if i not in inside}), ends


def _region_sides(S, loop):
    """The four sides of a trim loop as (u, v) polylines B, T (along U), Lf, R (along V), all in the direction of
    growing u / v; None when the loop has not four corners."""
    size = np.array([b - a for a, b in domain(S)])
    loop = [p for p, q in zip(loop, loop[-1:] + loop[:-1])          # (doubled points, apart by rounding only, look like bends)
            if np.abs((np.array(p) - np.array(q)) / size).max() > 1e-7]
    if len(loop) < 4:
        return None
    corners, fixed = _corners_at_point(S, loop)
    if len(corners) != 4:                       # sides of only a few points (a quad of 4): again with more on the long
        # stretches; a finely drawn curve stays as it is
        far = [np.linalg.norm((np.array(q) - np.array(p)) / size) for p, q in zip(loop, loop[1:] + loop[:1])]
        loop = [tuple(np.array(p) + (np.array(q) - np.array(p)) * t / m)
                for p, q, f in zip(loop, loop[1:] + loop[:1], far) for m in [4 if f > 0.1 * max(far) else 1] for t in range(m)]
        corners, fixed = _corners_at_point(S, loop)
    if len(corners) != 4:
        return None
    n = len(loop)
    X = np.array(loop, dtype=float) / size

    def bend(i):                                # _loop_corners looks two points far: the corner may be the next one
        a, b = X[i % n] - X[(i - 1) % n], X[(i + 1) % n] - X[i % n]
        la, lb = np.linalg.norm(a), np.linalg.norm(b)
        return float(np.dot(a, b) / (la * lb)) if la > 0 and lb > 0 else 1.0
    corners = sorted(i if i in fixed else min((i, i - 1, i + 1, i - 2, i + 2), key=bend) % n for i in corners)
    if len(set(corners)) != 4:
        return None
    q = [np.array([loop[(i + x) % n] for x in range(((j - i) % n) + 1)], dtype=float)
         for i, j in zip(corners, corners[1:] + corners[:1])]
    run = np.array([np.abs(x[-1] - x[0]) / size for x in q])
    if run[0, 0] + run[2, 0] + run[1, 1] + run[3, 1] < run[0, 1] + run[2, 1] + run[1, 0] + run[3, 0]:
        q = q[1:] + q[:1]
    B, R, T, Lf = q[0], q[1], q[2][::-1], q[3][::-1]
    if B[-1][0] + T[-1][0] < B[0][0] + T[0][0]:
        B, T, Lf, R = B[::-1], T[::-1], R, Lf
    if Lf[-1][1] + R[-1][1] < Lf[0][1] + R[0][1]:
        B, T, Lf, R = T, B, Lf[::-1], R[::-1]
    return B, T, Lf, R


def trim_convert_surface(S, loop, du=3, dv=3, su=5, sv=5, keep_structure=True, tol=None):
    """Alias Trim Convert: (untrimmed surface along the four sides of a trimmed region, largest
    deviation from the region), or None. As Alias 2027.1 (alias_check/TRIM_CONVERT_2027.md, convertfit.py): the
    original's degrees and numbers of spans on even knots (keep_structure; Alias does not add spans by itself, it
    shows the deviation). With `tol`: the exact piece where the region is bounded by isoparms, else spans are added
    only where they help until the fit is within tol. With keep_structure off: degree du x dv, su x sv spans."""
    from .convertfit import convert
    rect = _iso_rect(S, loop)
    if rect is not None and keep_structure and tol is not None:
        return _sub_surface(S, rect), 0.0
    sides = _region_sides(S, loop)
    if sides is None:
        return None
    if keep_structure:
        du, dv = S[0], S[1]
        su, sv = _spans(S[2], du), _spans(S[3], dv)

    def fit(a, b):
        return convert(S, sides, du, dv, a, b)

    cap_u, cap_v = max(su, 20 - du), max(sv, 20 - dv)
    new, dev = fit(su, sv)
    while tol is not None and dev > tol and (su < cap_u or sv < cap_v):
        # more spans only where they help (Alias keeps the structure as far as it can)
        tries = []
        if su < cap_u:
            tries.append((min(su * 2, cap_u), sv))
        if sv < cap_v:
            tries.append((su, min(sv * 2, cap_v)))
        best = min((fit(a, b) + (a, b) for a, b in tries), key=lambda r: r[1])
        if best[1] >= dev * 0.9 and len(tries) == 2:      # neither alone helps much: both
            a, b = tries[0][0], tries[1][1]
            best = fit(a, b) + (a, b)
        new, dev, su, sv = best
    P = np.array(_sc().surface_eval(S, [tuple(p) for p in loop])[0])
    if not dev <= float(np.linalg.norm(np.ptp(P, axis=0))):     # a line close by a dome's tip: its hairpin in u, v is not a side of four
        return None
    return new, dev


class SURFCORE_OT_trim_convert(bpy.types.Operator):
    """Trim Convert: an untrimmed surface that follows the four sides of the trimmed region (Alias: the
    original's degrees and spans; the largest deviation is reported; originals kept)"""
    bl_idname = "surfcore.trim_convert"
    bl_label = "Trim Convert"
    bl_options = {'REGISTER', 'UNDO'}
    structure: BoolProperty(name="Original structure", default=True,
                            description="Use the surface's own degrees and spans, as Alias does on the pick; "
                                        "off: the values below")
    auto_spans: BoolProperty(name="Auto spans", default=False,
                             description="Add spans (only in the direction that helps) until the surface is within "
                                         "the position tolerance. Alias does not; it shows the deviation")
    du: IntProperty(name="Degree U", default=3, min=1, max=9)
    dv: IntProperty(name="Degree V", default=3, min=1, max=9)
    su: IntProperty(name="Spans U", default=5, min=1, max=100)
    sv: IntProperty(name="Spans V", default=5, min=1, max=100)
    switch_uv: BoolProperty(name="Switch U/V", default=False, description="Swap the new surface's U and V (Alias option)")
    keep: BoolProperty(name="Keep originals", default=True)
    edge_deviations: BoolProperty(name="Edge Deviations", default=False,
                                  description="A deviation locator along each converted surface's edges: how far "
                                              "they lie from the original's trim boundary (Alias' pref "
                                              "mo_trim_convert_edge_deviations: off)")
    surface_deviation: BoolProperty(name="Surface Deviation", default=False,
                                    description="A deviation locator over each converted surface: how far it lies "
                                                "from the original surface (Alias' pref "
                                                "mo_trim_convert_surface_deviation: off)")
    shrink: BoolProperty(name="Shrink other regions", default=False,
                         description="Regions without four edges (or with holes): shrink the surface to the region, "
                                     "still trimmed. Off as Alias: those regions are left alone and reported")

    def invoke(self, context, event):
        """From the palette / a menu: the interactive tool, as in Alias (pick a trimmed surface: converted at
        once; or pick a surface, its curves, the region, then Convert / Divide). Scripts run execute()."""
        bpy.ops.surfcore.trim('INVOKE_DEFAULT', mode="CONVERT")
        return {'CANCELLED'}           # the tool runs on; this launcher leaves no undo step of its own

    def execute(self, context):
        from . import display_child
        from .importing import TRIM_KEY
        made, shrunk, devs, failed, shown = [], 0, [], [], []
        for ob in picked_surfaces(context):
            if TRIM_KEY not in ob:
                continue
            S = sworld(ob)
            loops = current_loops(ob)
            # every region (outer loop) on its own: a surface trimmed into several pieces (Tubular Offset's
            # gap, Divide) converts each four-sided piece; a region with holes has more than four edges
            from .importing import trim_regions
            regions = trim_regions(loops) if len(loops) > 1 else [(loops[0], [])] if loops else []
            news, outs = [], []
            for outer, holes in regions:
                if holes:
                    continue
                try:
                    r = trim_convert_surface(S, outer, self.du, self.dv, self.su, self.sv, keep_structure=self.structure,
                                             tol=context.scene.surfcore_tol_position if self.auto_spans else None)
                    if r is not None:
                        news.append(r[0])
                        outs.append(outer)
                        devs.append(r[1])
                except ValueError as e:
                    self.report({'WARNING'}, f"{ob.name}: {e}")
            if not news:                        # not four-sided (or has holes): Alias fails; optionally shrink
                if self.shrink and len(loops) == 1:
                    self._shrink(ob, S, loops)
                    shrunk += 1
                else:
                    failed.append(ob.name)
                continue
            if len(news) < len(regions):
                failed.append(f"{ob.name} ({len(regions) - len(news)} of {len(regions)} regions)")
            for new, outer in zip(news, outs):
                if self.switch_uv:
                    from .surftools import _transposed
                    new = _transposed(new)
                made.append(new_surface(context, ob.name + " converted", new, ob))
                if self.edge_deviations or self.surface_deviation:
                    from .trimtool import convert_locators
                    shown += convert_locators(context, ob, outer, made[-1], surface=self.surface_deviation,
                                              edge=self.edge_deviations)
            if not self.keep and len(news) == len(regions):
                d = display_child(ob)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(ob)
        if made:
            _select(context, made)
        from .units import mm_per_unit
        dev_txt = f", largest deviation {max(devs) * mm_per_unit(context.scene):.4g} mm" if devs else ""
        if failed and not made and not shrunk:
            self.report({'WARNING'}, f"Trimmed region does not have 4 edges. Trim convert failed ({', '.join(failed)})")
            return {'CANCELLED'}
        self.report({'WARNING'} if failed else {'INFO'}, f"Trim Convert: {len(made)} converted{dev_txt}"
                    + (f", {shrunk} not four-sided (shrunk to the trimmed region, still trimmed)" if shrunk else "")
                    + (f"; not four-sided, not converted: {', '.join(failed)}" if failed else "")
                    + (f"; {'; '.join(shown)}" if shown else ""))
        return {'FINISHED'}

    def _shrink(self, ob, S, loops):
        from .importing import TRIM_KEY
        part, loops = shrunk(S, loops)
        replace_surface(ob, part)
        ob[TRIM_KEY] = json.dumps({"loops": loops})
        from . import rebuild_display
        rebuild_display(ob)


def shrunk(S, loops):
    """A trimmed surface cut down to its first trim loop's uv bounding box (trim-shrink): (the part, the loops in its parameters)."""
    sc = _sc()
    (u0, u1), (v0, v1) = domain(S)
    lo = np.min(np.array(loops[0]), axis=0)
    hi = np.max(np.array(loops[0]), axis=0)
    nu = lambda x: (x - u0) / (u1 - u0)
    nv = lambda x: (x - v0) / (v1 - v0)
    a, b = nu(lo[0]), nu(hi[0])
    c, d = nv(lo[1]), nv(hi[1])
    part = S
    if b < 0.999:
        part = sc.surface_split(part, "u", b)[0]
    if a > 0.001:
        part = sc.surface_split(part, "u", a / max(b, 1e-9))[1]
    if d < 0.999:
        part = sc.surface_split(part, "v", d)[0]
    if c > 0.001:
        part = sc.surface_split(part, "v", c / max(d, 1e-9))[1]
    (pu0, pu1), (pv0, pv1) = domain(part)
    remap = lambda p: (pu0 + (nu(p[0]) - a) / (b - a) * (pu1 - pu0), pv0 + (nv(p[1]) - c) / (d - c) * (pv1 - pv0))
    return part, [[list(remap(p)) for p in lp] for lp in loops]


# --------------------------------------------------------------------------- surface edits

class _SEdit:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def each(self, context, fn):
        ss = picked_surfaces(context)
        if not ss:
            self.report({'INFO'}, f"{self.bl_label}: pick surfaces first")
            return {'CANCELLED'}
        for o in ss:
            try:
                fn(o)
            except ValueError as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
        return {'FINISHED'}


def _uniform_knots(a, b, deg, spans):
    return [a] * (deg + 1) + [a + (b - a) * i / spans for i in range(1, spans)] + [b] * (deg + 1)


def _line_ops(k0, p0, k1, p1):
    """Old and new knot vectors of one direction written on their union (Alias' rebuild, curveedit.cv_space_fit)."""
    from .curveedit import _knot_union, _respace
    p = max(p0, p1)
    U = _knot_union(k0, p0, k1, p1, p)
    return _respace(k0, p0, U, p), _respace(k1, p1, U, p)


def _fit_line(Ro, Rn, line, ends=None):
    T = Ro @ line
    if ends is None:
        return np.linalg.lstsq(Rn, T, rcond=None)[0]
    n = Rn.shape[1]
    q = np.zeros((n, line.shape[1]))
    q[0], q[-1] = ends
    if n > 2:
        q[1:-1] = np.linalg.lstsq(Rn[:, 1:-1], T - np.outer(Rn[:, 0], q[0]) - np.outer(Rn[:, -1], q[-1]), rcond=None)[0]
    return q


def rebuild_surface_on(S, direction, du1, ku1, dv1, kv1):
    """Alias' Rebuild Surface onto new knots (exact against Alias 2027.1's Uniform rebuild,
    alias_check/REBUILD_SURFACE_2027.md). Each line of CVs is rebuilt as a curve (both lines on the union of the
    knots, control points fitted). V: every line along v with free ends, the two edge lines (u min / max) get
    their corner CVs back. U: the two edge lines (v min / max) with their ends fixed at the original corners,
    the inner lines with free ends. U and V: v first, then u. direction: 'UV', 'U' or 'V'; the other direction
    keeps its degree and knots. A side that is one point stays one: its row is set to the point after the fit
    (Alias 2027.1, alias_check/points_2027.json). Non-rational surfaces (rational ones: the sampled fit of the Rust core)."""
    du, dv, ku, kv, nu, nv, pts, w = S
    if w is not None and any(abs(float(x) - 1.0) > 1e-12 for x in w):
        su = len(set(ku1)) - 1 if direction != "V" else len(set(ku)) - 1
        sv = len(set(kv1)) - 1 if direction != "U" else len(set(kv)) - 1
        return keep_points(S, _sc().surface_rebuild(S, du1 if direction != "V" else du, dv1 if direction != "U" else dv, su, sv))
    C = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    G = C
    if direction in ("UV", "V"):
        Ro, Rn = _line_ops([float(x) for x in kv], dv, kv1, dv1)
        G = np.array([_fit_line(Ro, Rn, C[i]) for i in range(nu)])
        if direction == "V":
            for i in (0, nu - 1):
                G[i, 0], G[i, -1] = C[i, 0], C[i, -1]
    if direction in ("UV", "U"):
        Ro, Rn = _line_ops([float(x) for x in ku], du, ku1, du1)
        m = G.shape[1]
        out = np.zeros((Rn.shape[1], m, 3))
        for j in range(m):
            if j in (0, m - 1):
                c = 0 if j == 0 else -1
                out[:, j] = _fit_line(Ro, Rn, G[:, j], (C[0, c], C[-1, c]))
            else:
                out[:, j] = _fit_line(Ro, Rn, G[:, j])
        G = out
    nu1, nv1 = G.shape[0], G.shape[1]
    du_, ku_ = (du1, list(ku1)) if direction != "V" else (du, list(ku))
    dv_, kv_ = (dv1, list(kv1)) if direction != "U" else (dv, list(kv))
    return keep_points(S, (du_, dv_, [float(x) for x in ku_], [float(x) for x in kv_], nu1, nv1,
            [tuple(map(float, p)) for p in G.reshape(-1, 3)], None))


def keep_points(S, R):
    """R, a surface fitted to S side for side: the sides of S that are one point are that point in R too."""
    from .pointedge import tips_of
    tips = tips_of(S)
    if not tips:
        return R
    P = np.array(R[6], dtype=np.float64).reshape(R[4], R[5], 3)
    for e, p in tips:
        i = 0 if e[1] == "0" else -1
        P[(i, slice(None)) if e[0] == "U" else (slice(None), i)] = p
    return (*R[:6], [tuple(map(float, q)) for q in P.reshape(-1, 3)], R[7])


def clamped_surface(S):
    """The same surface with clamped knots (a closed surface made by Close is periodic, its border CVs lie off it);
    clamped surfaces come back unchanged."""
    du, dv, ku, kv, nu, nv, pts, w = S
    if ku[0] == ku[du] and ku[-1] == ku[-du - 1] and kv[0] == kv[dv] and kv[-1] == kv[-dv - 1]:
        return S
    from .blender_nurbs import _clamp_h
    H = np.ones((nu, nv, 4))
    H[..., 3] = 1.0 if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    H[..., :3] = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3) * H[..., 3:]
    rows = [_clamp_h(ku, du, [tuple(q) for q in H[:, j]]) for j in range(nv)]
    ku, H = rows[0][0], np.stack([np.array(r[1]) for r in rows], axis=1)
    rows = [_clamp_h(kv, dv, [tuple(q) for q in r]) for r in H]
    kv, H = rows[0][0], np.stack([np.array(r[1]) for r in rows], axis=0)
    P = H[..., :3] / H[..., 3:]
    return (du, dv, ku, kv, H.shape[0], H.shape[1], [tuple(map(float, q)) for q in P.reshape(-1, 3)],
            None if w is None else [float(x) for x in H[..., 3].reshape(-1)])


def _one_sided(k, d, t, left):
    """The basis functions of degree d and their first derivatives at t, in the span to the left or right of it."""
    n = len(k) - d - 1
    s = max(j for j in range(d, n) if k[j] < k[j + 1] and (k[j] < t if left else k[j] <= t) or j == d)
    rows = [np.eye(1, len(k) - 1, s)[0]]
    for q in range(1, d + 1):
        N, M = rows[-1], np.zeros(len(k) - 1 - q)
        for i in range(s - q, s + 1):
            a, b = k[i + q] - k[i], k[i + q + 1] - k[i + 1]
            M[i] = (N[i] * (t - k[i]) / a if a > 0 else 0.0) + (N[i + 1] * (k[i + q + 1] - t) / b if b > 0 else 0.0)
        rows.append(M)
    N, D = rows[d - 1], np.zeros(n)
    for i in range(n):
        a, b = k[i + d] - k[i], k[i + d + 1] - k[i + 1]
        D[i] = d * ((N[i] / a if a > 0 else 0.0) - (N[i + 1] / b if b > 0 else 0.0))
    return rows[d], D


def nonrational_surface(S, tol, angle):
    """Rebuild Surface, Non-rational, as Alias 2027.1 (alias_check/REBUILD_SURFACE_2027.md): a bicubic surface that has the original's places,
    first derivatives and twist at the ends of equal parts of its spans (double knots between them). As many parts as keep the tangents, a
    third and two thirds along each part, within `angle` degrees and the middles within tol; both directions the same when the weights
    change in both; a direction without weights that is cubic already keeps its spans, one of another degree gets two parts."""
    S = clamped_surface(S)
    du, dv, ku, kv, nu, nv, pts, w = S
    if w is None or max(w) - min(w) <= 1e-12 * max(w):
        return S
    W = np.asarray(w, dtype=np.float64).reshape(nu, nv, 1)
    H = np.concatenate([np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3) * W, W], axis=2)

    def samples(k, d, ts, left=False):
        B, D = zip(*(_one_sided(k, d, float(t), left) for t in ts))
        return np.array(B), np.array(D)

    def points(U, V):
        """Places and the derivatives u, v, uv at the parameters of the basis rows U and V."""
        A, Au, Av, Auv = (np.einsum('ai,bj,ijk->abk', p, q, H) for p, q in ((U[0], V[0]), (U[1], V[0]), (U[0], V[1]), (U[1], V[1])))
        P = A[..., :3] / A[..., 3:]
        Pu, Pv = (Au[..., :3] - Au[..., 3:] * P) / A[..., 3:], (Av[..., :3] - Av[..., 3:] * P) / A[..., 3:]
        return P, Pu, Pv, (Auv[..., :3] - Auv[..., 3:] * P - Au[..., 3:] * Pv - Av[..., 3:] * Pu) / A[..., 3:]

    def parts(axis):
        """Parts per span along the axis."""
        k, d, k2, d2 = (ku, du, kv, dv) if axis == 0 else (kv, dv, ku, du)
        brk, brk2 = sorted(set(k[d:len(k) - d])), sorted(set(k2[d2:len(k2) - d2]))
        T = W[..., 0] if axis == 0 else W[..., 0].T
        if np.ptp(T / T[:1], axis=0).max() <= 1e-12:
            return brk, [1 if d == 3 else 2] * (len(brk) - 1), False
        other = samples(k2, d2, sorted({a + (b - a) * f for a, b in zip(brk2, brk2[1:]) for f in (0.0, 0.25, 0.5, 0.75, 1.0)}))

        def along(ts, left=False):
            r = points(samples(k, d, ts, left), other) if axis == 0 else points(other, samples(k, d, ts, left))
            return (r[0], r[1]) if axis == 0 else (r[0].transpose(1, 0, 2), r[2].transpose(1, 0, 2))

        def good(a, b, n):
            h = (b - a) / n
            t0 = a + h * np.arange(n)
            (p0, d0), (p1, d1) = along(t0), along(t0 + h, True)
            for x in (1 / 3, 0.5, 2 / 3):
                p, g = along(t0 + x * h)
                if x == 0.5:
                    q = 0.5 * (p0 + p1) + h * (d0 - d1) / 8
                    if np.linalg.norm(p - q, axis=2).max() > tol:
                        return False
                else:
                    q = (6 * x * x - 6 * x) * (p0 - p1) / h + (3 * x * x - 4 * x + 1) * d0 + (3 * x * x - 2 * x) * d1
                    c, s = (g * q).sum(2), np.linalg.norm(np.cross(g, q), axis=2)
                    if np.degrees(np.arctan2(s, c)).max() > angle:
                        return False
            return True
        return brk, [next((n for n in range(2, 65) if good(a, b, n)), 64) for a, b in zip(brk, brk[1:])], True
    (bu, cu, vary_u), (bv, cv, vary_v) = parts(0), parts(1)
    if vary_u and vary_v:
        m = max(cu + cv)
        cu, cv = [m] * len(cu), [m] * len(cv)

    def cells(brk, cnt):
        t = np.array([a + (b - a) * i / n for a, b, n in zip(brk, brk[1:], cnt) for i in range(n)] + [brk[-1]])
        return t, np.diff(t)
    (tu, hu), (tv, hv) = cells(bu, cu), cells(bv, cv)
    U = [np.stack(q, axis=1).reshape(-1, nu) for q in zip(samples(ku, du, tu[:-1]), samples(ku, du, tu[1:], True))]    # start, end of every part
    V = [np.stack(q, axis=1).reshape(-1, nv) for q in zip(samples(kv, dv, tv[:-1]), samples(kv, dv, tv[1:], True))]
    P, Pu, Pv, Puv = points(U, V)

    def bezier(P, D, h):
        """Cubic Bezier CVs of the parts (first axis) from places and derivatives at their ends."""
        n = len(h)
        P, D = P.reshape(n, 2, *P.shape[1:]), D.reshape(n, 2, *D.shape[1:]) * (h / 3.0).reshape(n, 1, *[1] * (P.ndim - 1))
        return np.stack([P[:, 0], P[:, 0] + D[:, 0], P[:, 1] - D[:, 1], P[:, 1]], axis=1).reshape(4 * n, *P.shape[2:])
    Q, Qv = bezier(P, Pu, hu), bezier(Pv, Puv, hu)
    G = bezier(Q.transpose(1, 0, 2), Qv.transpose(1, 0, 2), hv).transpose(1, 0, 2)

    def join(t, h, G):
        """One B-spline along the first axis: a double knot where the parts meet with one derivative, else a triple one."""
        kn, keep, eps = [t[0]] * 4, [0, 1], 1e-9 * (np.abs(G - G[:1, :1]).max() + 1e-300)
        for i in range(1, len(h)):
            a = 4 * i
            smooth = np.abs((G[a - 1] - G[a - 2]) / h[i - 1] - (G[a + 1] - G[a]) / h[i]).max() * min(h[i - 1], h[i]) < eps
            kn += [t[i]] * (2 if smooth else 3)
            keep += [a - 2, a + 1] if smooth else [a - 2, a, a + 1]
        return [float(x) for x in kn + [t[-1]] * 4], G[keep + [len(G) - 2, len(G) - 1]]
    ku1, G = join(tu, hu, G)
    kv1, G = join(tv, hv, G.transpose(1, 0, 2))
    G = G.transpose(1, 0, 2)
    return (3, 3, ku1, kv1, G.shape[0], G.shape[1], [tuple(map(float, q)) for q in G.reshape(-1, 3)], None)


def polynomial_surface(S, rel_tol=1e-7):
    """A rational surface (an imported cylinder, cone, sphere ...) as a non-rational one on the same parameters, for
    the core's Align and Freeform Blend, which need a non-rational master: per direction in which the weights change
    degree 5 at least with the original's breaks and their smoothness, the spans halved until within rel_tol of the
    surface's size (at most 64 times as many); the other direction keeps its degree and knots. Non-rational surfaces
    come back unchanged (closed ones with clamped knots, which the core needs as well)."""
    S = clamped_surface(S)
    du, dv, ku, kv, nu, nv, pts, w = S
    if w is None:
        return S
    from .curveedit import basis_matrix
    W = np.asarray(w, dtype=np.float64).reshape(nu, nv)
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    var_u = bool(np.ptp(W / W[:1], axis=0).max() > 1e-12)
    var_v = bool(np.ptp(W / W[:, :1], axis=1).max() > 1e-12)
    if not var_u and not var_v:
        return (du, dv, list(ku), list(kv), nu, nv, list(pts), None)
    tol = rel_tol * float(np.linalg.norm(np.ptp(P.reshape(-1, 3), axis=0)))

    def basis(k, d, vary, cut):
        """(degree, knots, sample parameters) of one direction, every span of the original in `cut` parts."""
        k = [float(x) for x in k]
        inner = k[d + 1:-d - 1]
        brk = sorted({k[d], k[-d - 1], *inner})
        D = max(d, 5) if vary else d
        kn = [brk[0]] * (D + 1)
        for a, b in zip(brk, brk[1:]):
            kn += [a + (b - a) * i / cut for i in range(1, cut)] if vary else []
            kn += [b] * (D + 1 if b == brk[-1] else inner.count(b) + D - d)
        if not vary:                                # interpolated at the Greville points: exact
            n = len(kn) - D - 1
            return D, kn, np.array([min(max(sum(kn[i + 1:i + D + 1]) / D, brk[0]), brk[-1]) for i in range(n)])
        fine = sorted(set(kn))
        ts = np.unique(np.concatenate([np.linspace(a, b, 2 * D + 1) for a, b in zip(fine, fine[1:])]))
        return D, kn, ts

    def solve(A, Y):
        """Least squares with the first and last CV on the first and last sample."""
        X = np.empty((A.shape[1], Y.shape[1]))
        X[0], X[-1] = Y[0], Y[-1]
        if len(X) > 2:
            X[1:-1] = np.linalg.lstsq(A[:, 1:-1], Y - np.outer(A[:, 0], Y[0]) - np.outer(A[:, -1], Y[-1]),
                                      rcond=None)[0]
        return X
    cut = 1
    while True:
        (Du, Ku, tu), (Dv, Kv, tv) = basis(ku, du, var_u, cut), basis(kv, dv, var_v, cut)
        G = np.array(_sc().surface_eval(S, [(float(a), float(b)) for a in tu for b in tv])[0]).reshape(len(tu), -1)
        Bu, Bv = basis_matrix(Ku, Du, tu), basis_matrix(Kv, Dv, tv)
        C = solve(Bu, G).reshape(-1, len(tv), 3)
        n = C.shape[0]
        C = solve(Bv, C.transpose(1, 0, 2).reshape(len(tv), -1)).reshape(-1, n, 3).transpose(1, 0, 2)
        dev = float(np.linalg.norm(dense.grid(Bu, Bv, C).reshape(-1, 3) - G.reshape(-1, 3),
                                   axis=1).max())
        if dev <= tol or cut >= 64:
            return (Du, Dv, Ku, Kv, C.shape[0], C.shape[1], [tuple(map(float, q)) for q in C.reshape(-1, 3)], None)
        cut *= 2


def surface_deviation(A, B, per_span=6):
    """Largest distance between two surfaces over the same parameter domain, at the same (u, v) on a grid."""
    sc = _sc()
    (u0, u1), (v0, v1) = domain(A)
    nu = per_span * max(len(set(A[2])) - 1, len(set(B[2])) - 1, 1) + 1
    nv = per_span * max(len(set(A[3])) - 1, len(set(B[3])) - 1, 1) + 1
    uv = [(float(u), float(v)) for u in np.linspace(u0, u1, nu) for v in np.linspace(v0, v1, nv)]
    pa = np.array(sc.surface_eval(A, uv)[0])
    pb = np.array(sc.surface_eval(B, uv)[0])
    return float(np.linalg.norm(pa - pb, axis=1).max())


def _simple(k, p):
    inner = sorted(set(float(x) for x in k[p + 1:len(k) - p - 1]))
    return [float(k[0])] * (p + 1) + inner + [float(k[-1])] * (p + 1)


def reduce_surface_spans(S, direction, tol):
    """Rebuild Surface > Reduce spans: Rebuild Curve's knot removal (curveedit.alias_remove_knot) on every line of
    CVs across the knot's direction; a knot goes when the largest error of its lines is within tol. Knots are
    tried from the left, the sweep starts again after each removal; U and V: u first, then v. Rational surfaces:
    knots removed by refitting while the surface stays within tol."""
    from .curveedit import alias_remove_knot
    du, dv, ku, kv, nu, nv, pts, w = S
    if w is not None and any(abs(float(x) - 1.0) > 1e-12 for x in w):
        return _reduce_surface_fitted(S, direction, tol)
    G = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    ku, kv = [float(x) for x in ku], [float(x) for x in kv]

    def sweep(deg, k, lines):
        while True:
            for r in range(deg + 1, len(k) - deg - 1):
                if k[r + 1] == k[r]:
                    continue
                res = [alias_remove_knot(deg, k, line, r) for line in lines]
                if max(e for _k, _p, e in res) <= tol:
                    k = res[0][0]
                    lines = [np.array(p) for _k, p, _e in res]
                    break
            else:
                return k, lines

    if direction in ("UV", "U"):
        ku, cols = sweep(du, ku, [G[:, j] for j in range(G.shape[1])])
        G = np.stack(cols, axis=1)
    if direction in ("UV", "V"):
        kv, rows = sweep(dv, kv, [G[i] for i in range(G.shape[0])])
        G = np.stack(rows, axis=0)
    return (du, dv, ku, kv, G.shape[0], G.shape[1], [tuple(map(float, p)) for p in G.reshape(-1, 3)], None)


def _reduce_surface_fitted(S, direction, tol):
    """Reduce spans of a rational surface: interior knots removed one at a time (the one whose removal changes the
    surface least first) while the surface stays within tol of the original; the rebuild of rebuild_surface_on.
    Alias' own choice of knots is not compared."""
    cur = S
    dirs = {"UV": ("U", "V"), "U": ("U",), "V": ("V",)}[direction]
    while True:
        best = None
        for d in dirs:
            p, k = (cur[0], cur[2]) if d == "U" else (cur[1], cur[3])
            inner = sorted(set(float(x) for x in k[p + 1:len(k) - p - 1]))
            for x in inner:
                kk = list(k)
                kk.remove(x)
                if d == "U":
                    cand = rebuild_surface_on(cur, "U", p, kk, cur[1], cur[3])
                else:
                    cand = rebuild_surface_on(cur, "V", cur[0], cur[2], p, kk)
                dev = surface_deviation(S, cand)
                if dev <= tol and (best is None or dev < best[1]):
                    best = (cand, dev)
        if best is None:
            return cur
        cur = best[0]


class SURFCORE_OT_surface_rebuild(_SEdit, bpy.types.Operator):
    """Rebuild Surface (Alias): Reduce spans (default) removes knots while the surface stays within the Tolerance;
    Uniform rebuild / Rebuild: even knots (Change Number of CVs, Change Surf. Degree); Del multi-knots: repeated
    knots made simple; Match knots: the knots of the last picked surface; Non-rational: a rational surface
    as a cubic one without weights. Rebuild Direction U and V / V Only / U Only. Keep Originals makes a new surface"""
    bl_idname = "surfcore.surface_rebuild"
    bl_label = "Rebuild Surface"
    rebuild_type: EnumProperty(name="Rebuild Type", default="REDUCE", items=[
        ("REBUILD", "Rebuild", "New spans and degrees, even knots (as Uniform rebuild; not compared with Alias)"),
        ("NONRATIONAL", "Non-rational", "A rational surface as a cubic one without weights, within the Tolerance and Continuity Angle"),
        ("REDUCE", "Reduce spans", "Remove knots while the surface stays within the Tolerance"),
        ("DEL_MULTI", "Del multi-knots", "Repeated interior knots become simple"),
        ("UNIFORM", "Uniform rebuild", "Even knots (and optionally new spans and degrees), as Alias"),
        ("MATCH", "Match knots", "The degrees and knots of the last picked surface (which is not rebuilt); "
                                  "Alias asks for the U and the V reference separately")])
    tolerance: FloatProperty(name="Tolerance", default=0.001, min=1e-9, unit='LENGTH', precision=4,
                             description="Reduce spans / Non-rational: largest change of the surface (Alias: 1 mm)")
    continuity_angle: FloatProperty(name="Continuity Angle", default=0.1, min=0.0, max=90.0, precision=4,
                                    description="Non-rational: largest change of the tangents (degrees)")
    direction: EnumProperty(name="Rebuild Direction", default="UV", items=[
        ("UV", "U and V", ""), ("V", "V Only", ""), ("U", "U Only", "")])
    change_cvs: BoolProperty(name="Change Number of CVs", default=False)
    su: IntProperty(name="Number of Spans U", default=3, min=1, max=200)
    sv: IntProperty(name="Number of Spans V", default=3, min=1, max=200)
    change_degree: BoolProperty(name="Change Surf. Degree", default=False)
    du: IntProperty(name="Surface Degree U", default=3, min=1, max=9)
    dv: IntProperty(name="Surface Degree V", default=3, min=1, max=9)
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="Keep the old surface; the result is a new surface (Alias default)")

    def draw(self, context):
        lay = self.layout
        t = self.rebuild_type
        lay.prop(self, "rebuild_type")
        if t in ("NONRATIONAL", "REDUCE"):
            lay.prop(self, "tolerance")
        if t == "NONRATIONAL":
            lay.prop(self, "continuity_angle")
        elif t != "MATCH":          # Alias' Match knots has no direction: both come from the reference
            lay.prop(self, "direction")
        if t in ("REBUILD", "UNIFORM"):
            lay.prop(self, "change_cvs")
            if self.change_cvs:
                row = lay.row(align=True)
                if self.direction != "V":
                    row.prop(self, "su", text="Spans U")
                if self.direction != "U":
                    row.prop(self, "sv", text="Spans V")
            lay.prop(self, "change_degree")
            if self.change_degree:
                row = lay.row(align=True)
                if self.direction != "V":
                    row.prop(self, "du", text="Degree U")
                if self.direction != "U":
                    row.prop(self, "dv", text="Degree V")
        lay.prop(self, "keep_originals")

    def _rebuild(self, S, ref):
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        t = self.rebuild_type
        (u0, u1), (v0, v1) = domain(S)
        if t in ("REBUILD", "UNIFORM"):
            su = self.su if self.change_cvs else max(len(set(ku)) - 1, 1)
            sv = self.sv if self.change_cvs else max(len(set(kv)) - 1, 1)
            du1 = self.du if self.change_degree else du
            dv1 = self.dv if self.change_degree else dv
            return rebuild_surface_on(S, self.direction, du1, _uniform_knots(u0, u1, du1, su),
                                      dv1, _uniform_knots(v0, v1, dv1, sv))
        if t == "REDUCE":
            return reduce_surface_spans(S, self.direction, self.tolerance)
        if t == "DEL_MULTI":
            return rebuild_surface_on(S, self.direction, du, _simple(ku, du), dv, _simple(kv, dv))
        if t == "MATCH":
            (a0, a1), (b0, b1) = domain(ref)
            ku1 = [u0 + (float(x) - a0) / (a1 - a0) * (u1 - u0) for x in ref[2]]
            kv1 = [v0 + (float(x) - b0) / (b1 - b0) * (v1 - v0) for x in ref[3]]
            r = rebuild_surface_on(S, "UV", ref[0], ku1, ref[1], kv1)
            return (r[0], r[1], [float(x) for x in ref[2]], [float(x) for x in ref[3]], *r[4:])
        return nonrational_surface(S, self.tolerance, self.continuity_angle)

    def execute(self, context):
        ss = picked_surfaces(context)
        if not ss:
            self.report({'INFO'}, "Rebuild Surface: pick surfaces first")
            return {'CANCELLED'}
        ref = None
        if self.rebuild_type == "MATCH":
            if len(ss) < 2:
                self.report({'WARNING'}, "Match knots: pick the surfaces to rebuild, then the surface whose knots "
                                         "they take")
                return {'CANCELLED'}
            ref, ss = sworld(ss[-1]), ss[:-1]
        from .pointedge import opened
        from .units import mm_per_unit
        made, notes, level = [], [], 'INFO'
        for o in ss:
            S = sworld(o)
            try:
                r = self._rebuild(S, ref)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
                continue
            notes.append(f"{o.name}: degree {r[0]} x {r[1]}, spans {len(set(r[2])) - 1} x {len(set(r[3])) - 1} "
                         f"(was {len(set(S[2])) - 1} x {len(set(S[3])) - 1})")
            gaps = opened(S, r)                         # (Non-rational's fit; the others keep a point, as Alias)
            if gaps:
                notes[-1] += ", the point it ended in is open now: " + ", ".join(f"{e} {d * mm_per_unit():.3g} mm" for e, d in gaps)
                level = 'WARNING'
            if self.keep_originals:
                made.append(new_surface(context, "rebuild" + o.name, r, o))
            else:
                map_uv_data(o, nearest_uv(S, r))        # the new surface's parameters run a little differently
                replace_surface(o, r)
                made.append(o)
        if made:
            _select(context, made)
        self.report({level}, "Rebuild Surface: " + "; ".join(notes))
        return {'FINISHED'}


def _range(k, deg):
    return float(k[deg]), float(k[-deg - 1])


def surface_insert(S, direction, u):
    """One knot at the surface's own parameter u in U or V (Boehm on every CV row), the other knots and the
    parameter range kept, as Alias' Insert on a surface isoparm (alias_check/INSERT_2027.md)."""
    from .curveedit import _is_periodic, insert_knot, insert_knot_periodic
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    W = None if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    if direction == "U":
        ins = insert_knot_periodic if _is_periodic((du, ku, None, None)) else insert_knot   # closed in U: keep it closed
        rows = [ins((du, ku, P[:, j], None if W is None else W[:, j]), u) for j in range(nv)]
        Q = np.stack([np.asarray(r[2]) for r in rows], axis=1)               # (nu + 1, nv, 3)
        QW = None if W is None else np.stack([np.asarray(r[3]) for r in rows], axis=1)
        ku = rows[0][1]
    else:
        ins = insert_knot_periodic if _is_periodic((dv, kv, None, None)) else insert_knot
        rows = [ins((dv, kv, P[i], None if W is None else W[i]), u) for i in range(nu)]
        Q = np.stack([np.asarray(r[2]) for r in rows], axis=0)               # (nu, nv + 1, 3)
        QW = None if W is None else np.stack([np.asarray(r[3]) for r in rows], axis=0)
        kv = rows[0][1]
    n1, n2 = Q.shape[0], Q.shape[1]
    return (du, dv, list(ku), list(kv), n1, n2, [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


def surface_detach(S, direction, t):
    """Alias' Detach on a surface isoparm (alias_check/DETACH_2027.md): two exact pieces at the fraction t of the
    parameter range; both keep the original's knot spacing (unlike curves, no scaling) and start at 0. One span of
    range 1 in that direction gives two pieces of range 1 (detach_keep_2027.json, 6 of 6 cases)."""
    a, b = _sc().surface_split(S, direction, t)
    du, dv, ku, kv = S[:4]
    d, k = (du, ku) if direction == "U" else (dv, kv)
    lo, hi = _range(k, d)
    L = hi - lo
    unit = abs(L - 1.0) < 1e-9 and not any(lo < x < hi for x in k)

    def remap(piece):
        piece = list(piece)
        i = 2 if direction == "U" else 3
        k = [float(x) for x in piece[i]]
        f = 1.0 / (k[-1] - k[0]) if unit else L
        piece[i] = [(x - k[0]) * f for x in k]
        return tuple(piece)
    return remap(a), remap(b)


def detach_maps(S, a, b, k, t_c):
    """(offset, factor) that take the parameter k of S (0 u, 1 v), cut at t_c, to that of the pieces a and b."""
    out = []
    for piece, (x0, x1) in ((a, (domain(S)[k][0], t_c)), (b, (t_c, domain(S)[k][1]))):
        y0, y1 = domain(piece)[k]
        f = 1.0 if abs((y1 - y0) - (x1 - x0)) < 1e-12 * max(1.0, x1 - x0) else (y1 - y0) / (x1 - x0)
        out.append((y0 - f * x0, f))
    return out


def map_uv(uv, k, m):
    """(u, v) points with the parameter k (0 u, 1 v) mapped by (offset, factor)."""
    if m == (0.0, 1.0):
        return uv
    return [(m[0] + m[1] * p[0], p[1]) if k == 0 else (p[0], m[0] + m[1] * p[1]) for p in uv]


class SURFCORE_OT_surface_insert(_SEdit, bpy.types.Operator):
    """Insert: a knot (one more row of CVs) without changing the shape (Alias' Insert on an isoparm: the knots and
    the parameter range are kept)"""
    bl_idname = "surfcore.surface_insert"
    bl_label = "Insert Isoparm"
    direction: EnumProperty(name="Direction", items=[("U", "U", ""), ("V", "V", "")], default="U")
    at: FloatProperty(name="At (0..1)", default=0.5, min=0.001, max=0.999,
                      description="Where, as a fraction of the surface's parameter range in that direction")
    insert_type: EnumProperty(name="Type", items=[
        ("SPAN", "Span", "One more isoparm and span, the shape kept (Alias' default)"),
        ("COS", "Curve on surface", "A curve on surface along the isoparm; the surface stays as it is")],
        default="SPAN")

    def execute(self, context):
        made = []

        def fn(o):
            S = sworld(o)
            lo, hi = _range(S[2], S[0]) if self.direction == "U" else _range(S[3], S[1])
            t = lo + self.at * (hi - lo)
            if self.insert_type == "SPAN":
                replace_surface(o, surface_insert(S, self.direction, t))
                return
            # Alias' Insert Type Curve on surface: the isoparm as a curve on surface (exact uv line)
            a, b = _range(S[3], S[1]) if self.direction == "U" else _range(S[2], S[0])
            uv = [(t, a + (b - a) * x) if self.direction == "U" else (a + (b - a) * x, t)
                  for x in np.linspace(0.0, 1.0, 101)]
            pts = _sc().surface_eval(S, uv)[0]
            made.append(_make_cos(context, f"{o.name} isoparm", pts, uv, o))
        r = self.each(context, fn)
        if made:
            _select(context, made)
        return r


EDGES = [("U0", "U start", ""), ("U1", "U end", ""), ("V0", "V start", ""), ("V1", "V end", "")]


def surface_extend_linear(S, edge, length):
    """Alias' Extend Type Linear for a surface (alias_check/EXTEND_2027.md): a new straight span across the edge
    after a full-multiplicity knot at the old end; every CV row goes on along its own end tangent D_j by h D_j with
    one h for all rows, length / the mean of |D_j| over the rows (CVs at equal steps), and the new span's parameter
    length is length / |D_0| (the first row's corner). Rational: D_j is the surface's own derivative there (the row's last
    two weights in it), the new CVs keep the row's last weight. The parameters of the old part stay as they are, also when
    the start is extended. Six Alias results matched exactly."""
    g = _grid(S)
    if edge[0] == "V":
        g = _g_transpose(g)
    if edge[1] == "0":
        g = _g_reverse(g, "U")
    du, dv, ku, kv, P, W = g
    m = P.shape[0]
    D = du * (P[-1] - P[-2]) / (ku[m + du - 1] - ku[m - 1])          # (nv, 3): each row's end derivative
    if W is not None:
        D = D * (W[-2] / W[-1])[:, None]
    speed = np.linalg.norm(D, axis=1)
    if speed.min() <= max(1e-300, 1e-12 * float(speed.max())):     # (at a dome's tip rounding may be left of it)
        raise ValueError("a CV row ends with a zero tangent")
    from .curveedit import _is_periodic, detach_periodic
    if _is_periodic((dv, kv, None, None)):                          # Alias: the lengths of the row opened at its seam
        w = None if W is None else W[-1]
        ends = [np.array(detach_periodic((dv, [float(x) for x in kv], X, w), kv[dv])[2]) for X in (P[-1], P[-1] + D)]
        speed = np.linalg.norm(ends[1] - ends[0], axis=1)
    h = length / float(np.mean(speed))
    new = [P[-1] + D * (h * k / du) for k in range(1, du + 1)]
    Q = np.concatenate([P, np.stack(new)], axis=0)
    QW = None if W is None else np.concatenate([W, np.repeat(W[-1:], du, axis=0)], axis=0)
    b = ku[-1]
    k2 = list(ku[:m]) + [b] * du + [b + length / float(speed[0])] * (du + 1)
    g = [du, dv, k2, kv, Q, QW]
    if edge[1] == "0":
        g = _g_reverse(g, "U")
    if edge[0] == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, Q, QW = g
    if edge[1] == "0":                       # the old knots keep their values, the new span lies before them
        c = 0 if edge[0] == "U" else 1
        by = float(S[2 + c][-1]) - float((ku, kv)[c][-1])
        ku, kv = ([x + by for x in ku], kv) if c == 0 else (ku, [x + by for x in kv])
    return (du, dv, list(ku), list(kv), Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


def extension_linear(S, edge, length):
    """Extend Type Linear with Merge off (Alias 2027.1, alias_check/EXTEND_2027.md): the ruled strip past the edge, degree 1
    across with the edge and the moved edge as its CV rows; its knots across run from 0 at a surface's end (up to 0 at its
    start) over the new span's parameter length."""
    from .curveedit import _is_periodic
    c = 0 if edge[0] == "U" else 1                                  # closed without being periodic: as an open one (Alias)
    if _is_periodic((S[c], [float(x) for x in S[2 + c]], None, None)):
        raise ValueError("the surface is closed across this edge: no extension of its own")
    du, dv, ku, kv, nu, nv, P, W = surface_extend_linear(S, edge, length)
    P = np.array(P, dtype=np.float64).reshape(nu, nv, 3)
    W = None if W is None else np.array(W, dtype=np.float64).reshape(nu, nv)
    c, end = (0 if edge[0] == "U" else 1), edge[1] == "1"
    deg, k, n = (du, ku, nu) if c == 0 else (dv, kv, nv)
    rows = [n - 1 - deg, n - 1] if end else [0, deg]
    span = float(k[-1] - k[n - 1]) if end else float(k[deg + 1] - k[0])
    k = [0.0, 0.0, span, span] if end else [-span, -span, 0.0, 0.0]
    P = np.take(P, rows, axis=c)
    W = None if W is None else np.take(W, rows, axis=c)
    S1 = (1, dv, k, list(kv)) if c == 0 else (du, 1, list(ku), k)
    return (*S1, P.shape[0], P.shape[1], [tuple(map(float, q)) for q in P.reshape(-1, 3)],
            None if W is None else [float(x) for x in W.reshape(-1)])


def length_across(S, edge, n=1000):
    """The surface's whole length across an edge, along its middle isoparm: Alias 2027.1 measures Extend's Percentage on it
    (alias_check/EXTEND_2027.md: two surfaces, one and two spans, within 1e-5 of the length; a curve's end span only for
    curves)."""
    c = 0 if edge[0] == "U" else 1
    (a, b), (w0, w1) = domain(S)[c], domain(S)[1 - c]
    w, ks = 0.5 * (w0 + w1), sorted({a, b} | {float(x) for x in S[2 + c] if a < x < b})
    t = np.concatenate([np.linspace(p, q, n) for p, q in zip(ks, ks[1:])])
    pts = np.array(_sc().surface_eval(S, [(float(x), w) if c == 0 else (w, float(x)) for x in t])[0])
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


def surface_extend_along(S, edge, length):
    """Extend Type Along Edge (Alias 2027.1, alias_check/EXTEND_2027.md): the two side edges are carried on by `length` of arc
    each (as Extend for curves; the other types take one step for the whole surface), and every CV row between them moves with
    its two ends, one after the other: first its start's move is spread over the row, falling to nothing at the end along the
    row's CV polygon (by its lengths), then its end's move the same way, along the polygon as it is by then. The knots stay
    as they were (Alias), so with more than one span across the old part changes a little.
    Rows that are closed (periodic) are opened at their seam first and closed again after it: the first CVs follow from the
    end of the row by then (Alias; its CVs exactly)."""
    from .curveedit import _is_periodic, detach_periodic
    sc = _sc()
    g = _grid(S)
    if edge[0] == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, P, W = g
    if _is_periodic((du, ku, None, None)):
        raise ValueError("the surface is closed across this edge")
    P = np.asarray(P, dtype=np.float64)
    ring = None
    if _is_periodic((dv, kv, None, None)):
        ring = [float(x) for x in kv]
        rows = [detach_periodic((dv, ring, P[i], None if W is None else W[i]), ring[dv]) for i in range(len(P))]
        kv, P = rows[0][1], np.array([r[2] for r in rows], dtype=np.float64)
        W = None if W is None else np.array([r[3] for r in rows], dtype=np.float64)
    n = P.shape[1]
    side = []
    for j in (0, n - 1):
        c = (du, ku, [tuple(map(float, q)) for q in P[:, j]], None if W is None else [float(x) for x in W[:, j]])
        if np.abs(np.diff(P[:, j], axis=0)).max() < 1e-12:
            raise ValueError("a side edge has no length")
        r = sc.curve_extend(c, edge[1] == "1", length)
        side.append((np.array(r[2], dtype=np.float64), None if W is None else np.array(r[3], dtype=np.float64)))
    f = np.array([sum(kv[j + 1:j + dv + 1]) / dv for j in range(n)])
    f = ((f - f[0]) / (f[-1] - f[0]))[None, :, None]           # the CVs' places along the row by their mean knots

    def places(X):
        """Every row's CVs along its polygon, 0 .. 1 (a row without length: by the mean knots)."""
        s = np.concatenate([np.zeros((len(X), 1)), np.cumsum(np.linalg.norm(np.diff(X, axis=1), axis=2), axis=1)], axis=1)
        some = s[:, -1:] > 1e-12
        return np.where(some, s / np.where(some, s[:, -1:], 1.0), f[..., 0])[..., None]
    Q = P + (side[0][0] - P[:, 0])[:, None] * (1.0 - places(P))
    Q = Q + (side[1][0] - P[:, -1])[:, None] * places(Q)
    QW = None
    if W is not None:
        lw = lambda a, b: a[:, None] * (1 - f[..., 0]) + b[:, None] * f[..., 0]
        QW = W * lw(side[0][1], side[1][1]) / lw(W[:, 0], W[:, -1])
    if ring is not None:
        kv, (Q, QW) = ring, _closed_rows(dv, ring, kv, Q, QW)
    g = [du, dv, ku, kv, Q, QW]
    if edge[0] == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, Q, QW = g
    return (du, dv, list(ku), list(kv), Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


def _closed_rows(p, ring, kv, Q, QW):
    """Open rows (degree p, knots kv, CVs Q rows x n x 3, weights) that begin and end at the seam, on the periodic knots
    `ring` again: the CVs away from the seam stay, those before it are read off the row's last span."""
    H = Q if QW is None else np.concatenate([Q * QW[..., None], QW[..., None]], axis=2)
    n, m = H.shape[1], len(ring) - 2 * p - 1                    # CVs of the open rows; distinct CVs of the closed ones
    out = np.empty((H.shape[0], m + p, H.shape[2]))
    for i in range(p - 1, m + 1):
        out[:, i] = H[:, i]
    for i in range(m + 1, m + p - 1):                           # the last span's blossom at the periodic knots
        d = [H[:, n - 1 - p + j] for j in range(p + 1)]
        lo = n - 1
        for r in range(1, p + 1):
            t = ring[i + r]
            for j in range(p, r - 1, -1):
                a, b = kv[lo - p + j], kv[lo + 1 + j - r]
                x = (t - a) / (b - a)
                d[j] = (1.0 - x) * d[j - 1] + x * d[j]
        out[:, i] = d[p]
    out[:, m + p - 1] = out[:, p - 1]
    for i in range(p - 1):
        out[:, i] = out[:, i + m]
    return (out, None) if QW is None else (out[..., :3] / out[..., 3:], out[..., 3])


def corner_step(S, edge):
    """The parameter step of Extrapolate per unit of length, as a part of the surface's range across: the mean over the
    edge's two corners of 1 / speed (alias_check/EXTEND_2027.md)."""
    (u0, u1), (v0, v1) = domain(S)
    e = {"U0": u0, "U1": u1, "V0": v0, "V1": v1}[edge]
    out = []
    for w in ((v0, v1) if edge[0] == "U" else (u0, u1)):
        D = _sc().surface_derivs(S, *((e, w) if edge[0] == "U" else (w, e)), 1)
        d = D[1][0] if edge[0] == "U" else D[0][1]
        out.append(1.0 / max(float(np.linalg.norm(d)), 1e-300))
    if max(out) > 1e9 * min(out):           # one corner at a side closed to a point: the other one's (as the core's Extend)
        out = [min(out)] * 2
    return 0.5 * sum(out) / ((u1 - u0) if edge[0] == "U" else (v1 - v0))


def edge_chain(context, ob, edge, angle=1.0):
    """Extend's Chain Select (Alias 2027.1, alias_check/EXTEND_2027.md): the visible surfaces with an edge that runs on
    tangentially (1 degree, as the curve tools' chains) from the given edge of ob, on both sides and further on from
    those: [(surface, edge)], ob first."""
    from . import is_surface
    sc = _sc()

    def tips(o, S, e):
        """([(end point, unit direction out of the edge)] at its two ends, the surface's size)."""
        (u0, u1), (v0, v1) = domain(S)
        c = {"U0": u0, "U1": u1, "V0": v0, "V1": v1}[e]
        out = []
        for w, sgn in zip((v0, v1) if e[0] == "U" else (u0, u1), (-1.0, 1.0)):
            r = sc.surface_derivs(S, *((c, w) if e[0] == "U" else (w, c)), 1)
            d = np.array(r[0][1] if e[0] == "U" else r[1][0], dtype=np.float64) * sgn
            out.append((np.array(r[0][0], dtype=np.float64), d / max(float(np.linalg.norm(d)), 1e-300)))
        return out, max(1e-9, float(np.ptp(np.array(S[6], dtype=np.float64), axis=0).max()))
    others = {}
    for o in context.view_layer.objects:
        if o is not None and o is not ob and is_surface(o) and o.visible_get():
            others[o.name] = (o, sworld(o))
    # the corners of a surface lie in the box of its CVs (with weights above 0): only where that reaches an end are its edges looked at
    names, known = list(others), {}
    P = [np.array(S[6], dtype=np.float64) if S[7] is None or min(S[7]) > 0.0 else np.array([[-np.inf] * 3, [np.inf] * 3]) for _o, S in others.values()]
    lo, hi = (np.array([f(p, axis=0) for p in P]).reshape(-1, 3) for f in (np.min, np.max))
    found, todo = [(ob, edge)], [tips(ob, sworld(ob), edge)]
    cos = float(np.cos(np.radians(angle)))
    while todo:
        ends, size = todo.pop()
        room = 1e-4 * np.maximum(size, np.maximum((hi - lo).max(axis=1, initial=0.0), 1e-9))[:, None]
        room = room * (1.0 + 1e-9) + 1e-9 * (1.0 + max(float(np.abs(p).max()) for p, _d in ends))
        near = np.zeros(len(names), bool)
        for p, _d in ends:
            near |= ((lo - room <= p) & (hi + room >= p)).all(axis=1)
        for name in [names[i] for i in np.flatnonzero(near)]:
            if name not in others:
                continue
            o, S = others[name]
            if name not in known:
                known[name] = {e: tips(o, S, e) for e in ("U0", "U1", "V0", "V1")}
            es = known[name]
            hit = next((e for e, (E, sz) in es.items()
                        if any(np.linalg.norm(p - q) <= 1e-4 * max(size, sz) and float(d @ -g) >= cos
                               for p, d in ends for q, g in E)), None)
            if hit:
                found.append((o, hit))
                todo.append(es[hit])
                del others[name]
    return found


class SURFCORE_OT_surface_extend(_SEdit, bpy.types.Operator):
    """Extend: continue the surface across an edge, as Alias' Object Edit > Extend (Extrapolate: the rows carried on
    as the same polynomials; Linear: a straight span along the edge's tangents; Along Edge: along its side edges)"""
    bl_idname = "surfcore.surface_extend"
    bl_label = "Extend Surface"
    edge: EnumProperty(name="Edge", items=[("PICKED", "Nearest the pick", "The edge nearest to where the surface was picked, as "
                                                                         "in Alias (V end if unknown)")] + EDGES, default="PICKED")
    extend_type: EnumProperty(name="Extend Type", items=[
        ("LINEAR", "Linear", "A new straight span along the tangents at the edge"),
        ("EXTRAPOLATE", "Extrapolate", "Carry the surface on (Alias' default)"),
        ("ALONG", "Along Edge", "Both side edges are carried on by the length, the edge moves with their ends (always merged)")],
        default="EXTRAPOLATE")
    measurement: EnumProperty(name="Measurement", items=[("DISTANCE", "Distance", ""), ("PERCENTAGE", "Percentage", "")],
                              default="DISTANCE")
    length: FloatProperty(name="Length", default=0.05, min=0.0, unit='LENGTH')
    percentage: FloatProperty(name="Percentage", default=10.0, min=0.0, max=1000.0, subtype='PERCENTAGE',
                              description="Of the surface's whole length across the edge, along its middle isoparm (Alias)")
    merge: BoolProperty(name="Merge", default=True,
                        description="The extension is part of the surface (Alias' default); off: a surface of its own "
                                    "and the original unchanged")
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="Surfaces whose edges run on tangentially from the edge are extended too (Alias: off)")

    def draw(self, context):
        L = self.layout
        L.prop(self, "edge")
        L.prop(self, "extend_type")
        r = L.row()
        r.enabled = self.extend_type != "ALONG"         # greyed in Alias
        r.prop(self, "merge")
        L.prop(self, "chain_select")
        L.prop(self, "measurement")
        L.prop(self, "length" if self.measurement == "DISTANCE" else "percentage")

    def picked_edge(self, o, S):
        """The edge to extend: the option's, or the one nearest to where the surface was picked."""
        if self.edge != "PICKED":
            return self.edge
        from .arrays import nearest_edge
        from .surftools import _pick_where
        w = _pick_where.get(o.name)
        if w is None:
            return "V1"
        side = nearest_edge(S, w)                       # "U_START" ...
        return side[0] + ("1" if side.endswith("END") else "0")

    def execute(self, context):
        from .pointedge import no_way_on
        made, done = [], set()

        def one(o, S, edge, length):
            merge = self.merge or self.extend_type == "ALONG"
            if no_way_on(S, edge):
                self.report({'WARNING'}, f"Extend: {o.name} {no_way_on(S, edge)}")
                return
            try:
                if self.extend_type == "LINEAR":
                    R = (surface_extend_linear if merge else extension_linear)(S, edge, length)
                elif self.extend_type == "ALONG":
                    R = surface_extend_along(S, edge, length)
                else:
                    R = _sc().surface_extend(S, edge, length)
                    if not merge:
                        R = extension_piece(S, R, edge)
            except ValueError as e:
                self.report({'INFO'}, f"{o.name}: {e}")
                return
            if merge:
                snap = trim_snapshot(o)                 # trim loops, stages, curves on surface: new parameters
                if snap["trim"] or snap["cos"]:         # (before v0.398.0 they kept the old ones and slid)
                    trims_after_edge_move(o, snap, S, R, edge, True, False)
                replace_surface(o, R)
            else:
                made.append(new_surface(context, o.name + " extension", R, o))

        def fn(o):
            if o.name in done:                          # already extended with another pick's chain
                return
            S = sworld(o)
            edge = self.picked_edge(o, S)
            length = self.length if self.measurement == "DISTANCE" else 0.01 * self.percentage * length_across(S, edge)
            run = [(o, edge)] if not self.chain_select else [x for x in edge_chain(context, o, edge) if x[0].name not in done]
            # Alias: Extrapolate takes the picked surface's parameter step for the whole chain, so its joints stay closed;
            # the other types take the length on every surface (Linear: the joints can open a little)
            step = corner_step(S, edge) * length if len(run) > 1 and self.extend_type == "EXTRAPOLATE" else None
            for x, e in run:
                done.add(x.name)
                Sx = sworld(x)
                one(x, Sx, e, length if step is None else step / corner_step(Sx, e))
        return self.each(context, fn)


def extension_piece(S, R, edge):
    """Extend Type Extrapolate with Merge off (Alias 2027.1, alias_check/EXTEND_2027.md): only the part of the extended surface
    R past the original S's edge, split where S's edge lies on R (found from the edge's middle point). Its parameters across
    as Alias': the original runs over 0 .. 1, the extension on from 1 (at a start: up to -1)."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    mid = {"U0": (ku[du], 0.5 * (kv[dv] + kv[-dv - 1])), "U1": (ku[-du - 1], 0.5 * (kv[dv] + kv[-dv - 1])),
           "V0": (0.5 * (ku[du] + ku[-du - 1]), kv[dv]), "V1": (0.5 * (ku[du] + ku[-du - 1]), kv[-dv - 1])}[edge]
    p = sc.surface_eval(S, [mid])[0][0]
    ru, rv, _d = sc.surface_closest(R, tuple(map(float, p)))
    rdu, rdv, rku, rkv = R[0], R[1], R[2], R[3]
    if edge in ("U0", "U1"):
        a, b, t, dirn = rku[rdu], rku[-rdu - 1], ru, "U"
    else:
        a, b, t, dirn = rkv[rdv], rkv[-rdv - 1], rv, "V"
    x = (t - a) / (b - a)
    if not 1e-9 < x < 1.0 - 1e-9:
        raise ValueError("the extension is too short to split off")
    lo, hi = sc.surface_split(R, dirn, x)
    start = edge in ("U0", "V0")
    X = list(lo if start else hi)
    c, g = (2 if dirn == "U" else 3), X[0 if dirn == "U" else 1]
    k = [float(q) for q in X[c]]
    k0, k1, far = k[g], k[-g - 1], 1.0 / (1.0 - x if start else x)
    n0, n1 = (-far, -1.0) if start else (1.0, far)
    X[c] = [n0 + (q - k0) * (n1 - n0) / (k1 - k0) for q in k]
    return tuple(X)


def surface_detach_periodic(S, direction, u):
    """Alias' Detach on a surface closed (periodic) in that direction (alias_check/DETACH_2027.md): one surface,
    opened along the isoparm at u (Detach for closed curves on every CV row), its knots shifted to start at 0."""
    from .curveedit import detach_periodic
    g = _grid(S)
    if direction == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, P, W = g
    rows = [detach_periodic((du, ku, P[:, j], None if W is None else W[:, j]), u) for j in range(P.shape[1])]
    k0 = rows[0][1][0]
    Q = np.stack([np.asarray(r[2], dtype=np.float64) for r in rows], axis=1)
    QW = None if W is None else np.stack([np.asarray(r[3], dtype=np.float64) for r in rows], axis=1)
    g = [du, dv, [x - k0 for x in rows[0][1]], kv, Q, QW]
    if direction == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, Q, QW = g
    return (du, dv, list(ku), list(kv), Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


class SURFCORE_OT_surface_detach(_SEdit, bpy.types.Operator):
    """Detach: split a surface in two along an isoparm (a surface closed in that direction is opened there, as Alias);
    trims and curves on surface are cut there too, construction history ends"""
    bl_idname = "surfcore.surface_detach"
    bl_label = "Detach"
    direction: EnumProperty(name="Direction", items=[("U", "U", ""), ("V", "V", "")], default="U")
    at: FloatProperty(name="At (0..1)", default=0.5, min=0.001, max=0.999)
    keep_originals: BoolProperty(name="Keep Originals", default=False,
                                 description="The original stays and both pieces are new surfaces (Alias: off)")

    def execute(self, context):
        made = []

        def fn(o):
            from .curveedit import _is_periodic, world
            S = sworld(o)
            deg, k = (S[0], S[2]) if self.direction == "U" else (S[1], S[3])
            if _is_periodic((deg, k, None, None)):
                lo, hi = _range(k, deg)
                opened = surface_detach_periodic(S, self.direction, lo + self.at * (hi - lo))
                if self.keep_originals:
                    made.append(new_surface(context, o.name + " part", opened, o))
                else:
                    replace_surface(o, opened)
                return
            a, b = surface_detach(S, self.direction, self.at)
            la, lb = detach_trims(o, S, a, b, self.direction, self.at)
            if la == [] and lb == []:
                raise ValueError("the trimmed face is lost in the detach")
            k = 0 if self.direction == "U" else 1
            lo, hi = domain(S)[k]
            t_c = lo + self.at * (hi - lo)
            maps = detach_maps(S, a, b, k, t_c)
            parts = [(c, split_cos(S, world(c), json.loads(c[COS_KEY])["uv"], k, t_c)) for c in surface_cos(o)]
            if not self.keep_originals and drop_history(o):
                self.report({'INFO'}, f"{o.name}: its construction history was removed (as Alias)")
            if self.keep_originals:             # Alias option (off): the original stays with its curves on surface,
                pieces = [new_surface(context, o.name + " part", s, o, lp) if lp != [] else None
                          for s, lp in ((a, la), (b, lb))]      # both pieces are new and get copies of their parts
                made.extend(p for p in pieces if p is not None)
                put_cos(context, parts, *pieces, k, maps, copies=True)
                return
            if la == []:                        # nothing of the trimmed face on the first piece: the original
                set_trim(o, lb)                 # becomes the second one
                replace_surface(o, b)
                put_cos(context, parts, None, o, k, maps)
                return
            else:
                if la is not None:
                    set_trim(o, la)
                replace_surface(o, a)
            if lb != []:
                made.append(new_surface(context, o.name + " part", b, o, lb))
            # the curves on surface go with the pieces, cut at the isoparm
            put_cos(context, parts, o, made[-1] if lb != [] else None, k, maps)
        r = self.each(context, fn)
        return r


def put_cos(context, parts, first, second, k, maps, copies=False):
    """Detach: the parts of the curves on surface (split_cos) on the two pieces, their parameter k by detach_maps.
    The curve object keeps its first part (copies: it stays as it is, every part is a new curve); a piece that was not
    made (None: nothing of the trimmed face) has no curves."""
    from .curveedit import new_curve, replace_curve
    from .surftools import BUILD_KEY
    for c, ps in parts:
        free = not copies
        for low, crv, uv in ps:
            host = first if low else second
            if host is None:
                continue
            uv = map_uv(uv, k, maps[0 if low else 1])
            data = json.dumps({"surface": host.name, "uv": [list(p) for p in uv]})
            if free:
                free, ob = False, c
                if BUILD_KEY in c:
                    del c[BUILD_KEY]
                ob[COS_KEY] = data
                if len(ps) > 1:
                    replace_curve(ob, crv)
            else:
                ob = new_curve(context, c.name, crv, c)
                ob[COS_KEY] = data
                if c.get("sc_cos_used"):
                    ob["sc_cos_used"] = c["sc_cos_used"]
        if free and not copies:
            for d in list(c.children):
                bpy.data.objects.remove(d)
            bpy.data.objects.remove(c)


def drop_history(o):
    """Detach and Close end a surface's construction history (Alias asks first); True when it had one."""
    from .surftools import BUILD_KEY
    had = [key for key in (BUILD_KEY, "sc_trim_history") if key in o]
    for key in had:
        del o[key]
    return bool(had)


def surface_cos(o):
    """The curves on surface that lie on the surface o."""
    return [bpy.data.objects[n] for n in trim_snapshot(o)["cos"]]


def copy_cos_to(context, c, surf_ob):
    """A copy of the curve on surface c on another surface with the same parameters (Object Edit > Offset)."""
    if c.get("sc_cos_used"):                    # a trim edge: the trim itself is copied
        return None
    uv = [tuple(p) for p in json.loads(c[COS_KEY])["uv"]]
    pts = _sc().surface_eval(sworld(surf_ob), uv)[0]
    return _make_cos(context, c.name, pts, uv, surf_ob, line=True)


def split_cos(S, crv, uv, k, t_c):
    """A curve on surface (3D curve, (u, v) polyline) cut where its parameter k (0 u, 1 v) passes t_c, as Alias' Detach:
    [(below t_c?, curve, polyline)], each curve an exact part."""
    from .curveedit import _norm_param
    sc = _sc()
    uv = [tuple(map(float, p)) for p in uv]
    n = len(uv)

    def par(p):
        return _norm_param(crv, sc.curve_closest(crv, tuple(sc.surface_eval(S, [p])[0][0]))[0])
    if par(uv[n // 4]) > par(uv[(3 * n) // 4]):             # drawn the other way round than the polyline
        uv = uv[::-1]
    lo, hi = domain(S)[k]
    eps = 1e-9 * (hi - lo)
    far = [i for i, p in enumerate(uv) if abs(p[k] - t_c) > eps]
    if not far:
        return [(True, crv, uv)]
    cuts = [(i, j) for i, j in zip(far, far[1:]) if (uv[i][k] < t_c) != (uv[j][k] < t_c)]
    out, rest, s0, head, i0 = [], crv, 0.0, [], 0
    for i, j in cuts:
        f = (t_c - uv[i][k]) / (uv[j][k] - uv[i][k])
        at = [uv[i][0] + f * (uv[j][0] - uv[i][0]), uv[i][1] + f * (uv[j][1] - uv[i][1])]
        a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
        s = par(tuple(at))
        for _ in range(8):                                  # the point of the 3D curve that lies on the isoparm
            h = 1e-5 if s < 0.5 else -1e-5
            q0, q1 = (sc.surface_closest(S, tuple(sc.curve_eval(crv, a + x * (b - a), 0)[0]))[:2] for x in (s, s + h))
            at = list(q0)
            if abs(q0[k] - t_c) <= 1e-12 * (hi - lo) or q1[k] == q0[k]:
                break
            s = min(max(s - (q0[k] - t_c) * h / (q1[k] - q0[k]), 1e-9), 1.0 - 1e-9)
        at[k] = t_c
        if not s0 + 1e-9 < s < 1.0 - 1e-9:
            continue
        left, rest = sc.curve_split(rest, (s - s0) / (1.0 - s0))
        out.append((uv[i][k] < t_c, left, head + uv[i0:i + 1] + [tuple(at)]))
        s0, head, i0 = s, [tuple(at)], j
    out.append((uv[far[-1]][k] < t_c, rest, head + uv[i0:]))
    return out


def set_trim(o, loops):
    """Store trim loops on a surface and drop its earlier trim stages (they lay in the old surface's range)."""
    from .importing import TRIM_KEY
    o[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in loops]})
    if STAGES_KEY in o:
        o[STAGES_KEY] = "[]"


def detach_trims(o, S, a, b, direction, at):
    """Detach on a trimmed surface (v0.399.0; as Alias 2027.1, alias_check/DETACH_2027.md): the trimmed region cut at the detach isoparm,
    each piece keeping its part in its own parameters. (loops a, loops b): None for an untrimmed surface, [] for a piece with nothing of
    the trimmed face."""
    from .importing import TRIM_KEY
    if TRIM_KEY not in o:
        return None, None
    loops = current_loops(o)
    along_u = direction == "U"
    lo, hi = domain(S)[0 if along_u else 1]
    t_c = lo + at * (hi - lo)
    out = []
    for keep_low in (True, False):
        try:
            out.append(cut_loops(loops, domain(S), along_u, t_c, keep_low))
        except ValueError:
            out.append([])
    k = 0 if along_u else 1
    return tuple([map_uv(lp, k, m) for lp in ls] for ls, m in zip(out, detach_maps(S, a, b, k, t_c)))


def _grid(S):
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    W = None if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    return [du, dv, [float(x) for x in ku], [float(x) for x in kv], P, W]


def _g_transpose(g):
    du, dv, ku, kv, P, W = g
    return [dv, du, kv, ku, P.transpose(1, 0, 2), None if W is None else W.T]


def _g_reverse(g, direction):
    du, dv, ku, kv, P, W = g
    if direction == "U":
        return [du, dv, [ku[0] + ku[-1] - x for x in reversed(ku)], kv, P[::-1], None if W is None else W[::-1]]
    return [du, dv, ku, [kv[0] + kv[-1] - x for x in reversed(kv)], P[:, ::-1], None if W is None else W[:, ::-1]]


def _g_edge(g, e):
    P = g[4]
    return {"U0": P[0], "U1": P[-1], "V0": P[:, 0], "V1": P[:, -1]}[e]


def _g_lines(g, fn):
    """A curve operation (degree, knots, points, weights) -> the same on every CV line running along V."""
    du, dv, ku, kv, P, W = g
    out = [fn((dv, kv, [tuple(map(float, q)) for q in P[i]], None if W is None else [float(x) for x in W[i]]))
           for i in range(P.shape[0])]
    return [du, out[0][0], ku, [float(x) for x in out[0][1]], np.array([c[2] for c in out], dtype=np.float64),
            None if W is None else np.array([c[3] for c in out], dtype=np.float64)]


def _common_knots(ga, gb):
    """Two surfaces of one degree along V, their knots there over 0 .. 1: each with the other's inner knots inserted."""
    from .curveedit import insert_knot
    p = ga[1]
    count = lambda k, x: sum(1 for y in k[p + 1:-p - 1] if abs(y - x) < 1e-9)
    inner = sorted(set(ga[3][p + 1:-p - 1] + gb[3][p + 1:-p - 1]))
    inner = [x for i, x in enumerate(inner) if i == 0 or x - inner[i - 1] > 1e-9]
    out = []
    for g, o in ((ga, gb), (gb, ga)):
        for x in inner:
            for _ in range(count(o[3], x) - count(g[3], x)):
                g = _g_lines(g, lambda c: insert_knot(c, x))
        out.append(g)
    out[1][3] = list(out[0][3])
    return out


def clicked_sides(ob, S, near=0.03):
    """The edges of a picked surface that the click lay on (within `near` of the way across): Alias' Attach joins the edge
    that was picked. None: clicked further inside, or no click is known."""
    from .surftools import _pick_where
    w = _pick_where.get(ob.name)
    if w is None:
        return None
    u, v, _d = _sc().surface_closest(S, tuple(map(float, w)))
    (u0, u1), (v0, v1) = domain(S)
    a, b = (u - u0) / (u1 - u0), (v - v0) / (v1 - v0)
    return tuple(e for e, d in (("U0", a), ("U1", 1.0 - a), ("V0", b), ("V1", 1.0 - b)) if d <= near) or None


def clicked_ends(S, edge, at):
    """How far along an edge of a surface (from its start, 0 to 1 by length) the click `at` lies; None: the edge is closed or a point,
    it has no two ends."""
    from .curveedit import isoparm_curve, length_fraction
    (u0, u1), (v0, v1) = domain(S)
    c = isoparm_curve(S, edge[0], {"U0": u0, "U1": u1, "V0": v0, "V1": v1}[edge])
    P = np.asarray(c[2], dtype=np.float64)
    if np.linalg.norm(P[-1] - P[0]) <= 1e-6 * np.linalg.norm(np.diff(P, axis=0), axis=1).sum():
        return None
    return length_fraction(c, at)


def attach_surfaces(A, B, mode="BLEND", position=0.1, bias=0.5, insert_spans=False, sides=None, clicks=None):
    """Alias' Object Edit > Attach for two surfaces (alias_check/ATTACH_2027.md): the closest pair of edges is
    joined (sides: for each surface the edges it may be joined at, None = all four); every CV row across the joint is attached as Attach for curves does (Blend: the two CV rows next to the
    joint on each side become one row between the edges, a simple knot; Connect: a straight span).
    Different degrees or knots along the edge (Alias 2027.1): the lower degree is raised exactly (its inner knots gain as many
    copies as the degree), the knots along the edge run over as many units as the first surface has spans there and each
    surface takes the other's. Across, each surface's knots run over as many units as it has
    spans (Insert Spans counted).
    clicks: where the two surfaces were picked. The ends of the two edges nearer to the picks meet, also when that twists the
    joint (Alias, user decision 2026-12-28); a pick in the very middle counts to the start of the first edge and to the end of
    the second (Alias' recording with both in the middle came turned round). Without them the closer corners meet."""
    from .curveedit import _is_periodic, attach_curves
    ga, gb = _grid(A), _grid(B)
    pairs, tips = [], None                          # tips: the closest two sides that are closed to a point
    size = max(float(np.linalg.norm(np.ptp(g[4].reshape(-1, 3), axis=0))) for g in (ga, gb))
    point = lambda x: float(np.linalg.norm(np.ptp(x, axis=0))) <= 1e-9 * size
    may = [tuple(x or ("U0", "U1", "V0", "V1")) for x in (sides or (None, None))]
    for ea in may[0]:
        for eb in may[1]:
            xa, xb = _g_edge(ga, ea), _g_edge(gb, eb)
            for flip in (False, True):
                yb = xb[::-1] if flip else xb
                dist = float(np.linalg.norm(xa[0] - yb[0]) + np.linalg.norm(xa[-1] - yb[-1]))
                if point(xa) and point(yb):
                    tips = (dist, ea, eb, flip) if tips is None or dist < tips[0] else tips
                else:
                    pairs.append((dist, ea, eb, flip))
    best = min(pairs, key=lambda c: c[0]) if pairs else tips
    even = [c for c in pairs if c[0] <= best[0] + 1e-6 * size]
    if len(even) > 1:                               # the ends of several lie on each other (between two points of the surface, say): the edges themselves
        from .edges import edge_points
        P, Q = ({e: np.asarray(edge_points(S, e, 9)) for e in ("U0", "U1", "V0", "V1")} for S in (A, B))
        best = min(even, key=lambda c: round(float(np.linalg.norm(P[c[1]] - (Q[c[2]][::-1] if c[3] else Q[c[2]]), axis=1).mean()) / size, 7))
    # two parts of a dome lie on each other in their tips, whatever their sides do: those are joined only when no other two edges run along each
    # other (until 2026-12-26 the parts were joined tip to tip, a bow tie)
    if tips is not None and tips[0] < best[0]:
        x = _g_edge(ga, best[1])
        if best[0] > 0.1 * float(np.linalg.norm(x[-1] - x[0])):
            best = tips
    _, ea, eb, flip = best
    if clicks and all(c is not None for c in clicks):
        fa, fb = clicked_ends(A, ea, clicks[0]), clicked_ends(B, eb, clicks[1])
        if fa is not None and fb is not None:
            flip = (fa > 0.5 + 1e-6) != (fb >= 0.5 - 1e-6)
    if ea[0] == "V":
        ga = _g_transpose(ga)
    if ea[1] == "0":
        ga = _g_reverse(ga, "U")                      # the joined edge is A's U end
    if eb[0] == "V":
        gb = _g_transpose(gb)
    if eb[1] == "1":
        gb = _g_reverse(gb, "U")                      # ... and B's U start
    if flip:
        gb = _g_reverse(gb, "V")
    if (ga[5] is None) != (gb[5] is None):          # both rational, so that all rows are treated alike
        ga[5] = np.ones(ga[4].shape[:2]) if ga[5] is None else ga[5]
        gb[5] = np.ones(gb[4].shape[:2]) if gb[5] is None else gb[5]
    unit = lambda k: [(x - k[0]) / (k[-1] - k[0]) for x in k]
    if ga[1] != gb[1] or len(ga[3]) != len(gb[3]) or np.abs(np.array(ga[3]) - np.array(gb[3])).max() > 1e-9:
        if any(_is_periodic((g[1], g[3], None, None)) for g in (ga, gb)):
            raise ValueError("a surface closed along the edge can only be attached to one with the same knots there")
        q, n = max(ga[1], gb[1]), len({round(x, 9) for x in unit(ga[3])}) - 1
        up = lambda c: _sc().curve_change_degree(c, q)[0] if c[0] < q else c
        ga, gb = (_g_lines(g, lambda c: up((c[0], unit(c[1]), c[2], c[3]))) for g in (ga, gb))
        ga, gb = _common_knots(ga, gb)
        ga[3] = gb[3] = [n * x for x in ga[3]]
    if ga[0] != gb[0]:
        if any(_is_periodic((g[0], g[2], None, None)) for g in (ga, gb)):
            raise ValueError("a surface closed across the edge can not be attached")
        q = max(ga[0], gb[0])
        up = lambda c: _sc().curve_change_degree(c, q)[0] if c[0] < q else c
        ga, gb = (_g_transpose(_g_lines(_g_transpose(g), up)) for g in (ga, gb))
    nv = ga[4].shape[1]
    rows = []
    for j in range(nv):
        ca = (ga[0], ga[2], ga[4][:, j], None if ga[5] is None else ga[5][:, j])
        cb = (gb[0], gb[2], gb[4][:, j], None if gb[5] is None else gb[5][:, j])
        rows.append(attach_curves(ca, cb, mode, position, bias, insert_spans, orient=False, per_span=True))
    Q = np.stack([np.asarray(r[2], dtype=np.float64) for r in rows], axis=1)
    rational = any(r[3] is not None for r in rows)
    QW = np.stack([np.asarray(r[3] if r[3] is not None else [1.0] * len(r[2])) for r in rows], axis=1) if rational else None
    g = [ga[0], ga[1], list(rows[0][1]), list(ga[3]), Q, QW]
    if ea[0] == "V":                                # U and V stay the first surface's (Alias)
        g = _g_transpose(g)
    du, dv, ku, kv, Q, QW = g
    return (du, dv, list(ku), list(kv), Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


class SURFCORE_OT_surface_attach(_SEdit, bpy.types.Operator):
    """Attach: two surfaces into one across the edges they were clicked on, else their closest edges, as Alias' Object Edit >
    Attach (Blend: a C2 joint, the edge rows blended; Connect: a straight span between the edges). The ends of the edges nearer
    to the clicks meet"""
    bl_idname = "surfcore.surface_attach"
    bl_label = "Attach"
    mode: EnumProperty(name="Type", items=[("BLEND", "Blend", "One C2 joint: the edge CV rows blended (Alias' default)"),
                                           ("CONNECT", "Connect", "A straight span joins the edges; the surfaces are kept")],
                       default="BLEND")
    position: FloatProperty(name="Position", default=0.1, min=0.0, max=1.0,
                            description="With Insert Spans: where the knots go, as a fraction of each end span")
    blend_bias: FloatProperty(name="Blend Bias", default=0.5, min=0.0, max=1.0,
                              description="Where the joint goes: 1 at the first surface's edge, 0 at the second's")
    insert_spans: BoolProperty(name="Insert Spans", default=False,
                               description="Insert a knot in each end span first, so less of the surfaces changes")
    keep: BoolProperty(name="Keep Originals", default=False)

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "mode", expand=True)
        col.prop(self, "position")
        r = col.row()
        r.enabled = self.mode == "BLEND"
        r.prop(self, "blend_bias")
        col.prop(self, "insert_spans")
        col.prop(self, "keep")

    def execute(self, context):
        from . import display_child
        from .surftools import _pick_where
        ss = picked_surfaces(context)
        if len(ss) != 2:
            self.report({'INFO'}, "Pick two surfaces")
            return {'CANCELLED'}
        try:
            pair = [sworld(o) for o in ss]
            s = attach_surfaces(*pair, self.mode, self.position, self.blend_bias, self.insert_spans,
                                [clicked_sides(o, S) for o, S in zip(ss, pair)], [_pick_where.get(o.name) for o in ss])
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        name = ss[0].name
        ob = new_surface(context, name + " attached", s, ss[0])
        if not self.keep:
            for o in ss:
                d = display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
            ob.name = name                                    # Alias keeps the first surface's name
        _select(context, [ob])
        return {'FINISHED'}


def _hull(s):
    return np.array(s[6], dtype=np.float64).reshape(s[4], s[5], 3)


def _with_hull(s, H):
    return (*s[:6], [tuple(map(float, p)) for p in H.reshape(-1, 3)], s[7])


def planarize_row(P, view=None, legs=None, plane=None):
    """Alias' Planarize Hull on one CV row (alias_check/HULL_PLANARIZE_2027.md): the end CVs stay; the plane holds
    them and is turned about their line to the least-squares fit of the inner CVs (Plane Best fit), or holds the view
    direction (View based: as Alias 2027.1, the camera's eye-to-view-point direction, not the line to the eye); the CVs go onto it by the closest point (Project Vector Closest point), or,
    with `legs` (per CV the hull legs to its CVs in the neighbouring rows), along the leg nearest the plane's normal
    (Project Vector Adaptive, as Alias 2027.1 within 1e-5 mm).
    plane (origin, normal): Plane User Defined (the construction plane's normal; the origin is not used): as Alias
    2027.1 (alias_check/HULL_PLANARIZE_2027.md), the plane holds the end CVs (they stay) and its normal is the
    construction plane's normal made perpendicular to their line (the plane nearest to parallel to the construction
    plane)."""
    P = np.asarray(P, dtype=np.float64)
    a, b = P[0], P[-1]
    L = np.linalg.norm(b - a)
    if L < 1e-12 or len(P) < 3:
        return P.copy()
    e = (b - a) / max(L, 1e-300)
    pn = None
    if plane is not None:
        pn = np.asarray(plane[1], dtype=np.float64)
        pn = pn - (pn @ e) * e
        pn = pn / np.linalg.norm(pn) if np.linalg.norm(pn) > 1e-9 * max(np.linalg.norm(plane[1]), 1e-300) else None
    if pn is not None:
        n = pn
    elif view is not None and np.linalg.norm(np.cross(e, view)) > 1e-9:
        n = np.cross(e, np.asarray(view, dtype=np.float64))
        n /= np.linalg.norm(n)
    else:
        W = [(p - a) - ((p - a) @ e) * e for p in P[1:-1]]
        M = sum(np.outer(w, w) for w in W)
        B = np.linalg.svd(np.eye(3) - np.outer(e, e))[0][:, :2]
        n = B @ np.linalg.eigh(B.T @ M @ B)[1][:, 0]
    out = []
    for k, p in enumerate(P):
        h = (p - a) @ n
        q = p - h * n
        if legs is not None and legs[k]:
            d = max(legs[k], key=lambda d: abs(d @ n) / max(np.linalg.norm(d), 1e-300))
            dn = d @ n
            if abs(dn) > 1e-9 * max(np.linalg.norm(d), 1e-300):
                q = p - (h / dn) * d
        out.append(q)
    return np.array(out)


def _row_legs(get, i, n, m_count, project):
    """Per CV of row i (of n rows) the hull legs to its CVs in the neighbouring rows: both (Adaptive), or toward the
    nearer boundary row (Closest boundary; the middle row toward the last, a boundary row its inward leg)."""
    if project == "BOUNDARY":
        ms = [i + 1] if (i + 1 < n and 2 * i >= n - 1) or i == 0 else [i - 1]
    else:
        ms = [m for m in (i - 1, i + 1) if 0 <= m < n]
    return [[get(m, k) - get(i, k) for m in ms] for k in range(m_count)]


def planarize_one(S, direction, index, view=None, project="ADAPTIVE"):
    """Planarize Hull Type Single (Alias' default: one picked hull): the CV row at u index `index` (direction "U",
    running along v) or at v index `index` ("V"), by the same rule as All U / All V (planarize_row)."""
    H = _hull(S)
    nu, nv = H.shape[0], H.shape[1]
    legs = None
    if direction == "U":
        if project in ("ADAPTIVE", "BOUNDARY"):
            legs = _row_legs(lambda r, c: H[r, c], index, nu, nv, project)
        H[index] = planarize_row(H[index].copy(), view, legs)
    else:
        if project in ("ADAPTIVE", "BOUNDARY"):
            legs = _row_legs(lambda r, c: H[c, r], index, nv, nu, project)
        H[:, index] = planarize_row(H[:, index].copy(), view, legs)
    return _with_hull(S, H)


def hull_lines(sel, nu, nv):
    """The hull lines (("U", i): the CV row at u index i; ("V", j): at v index j) that the picked CV indices
    (i * nv + j) make up: whole rows / columns as Pick > Hull picks them, or one partly picked line."""
    S = set(sel)
    rows = [i for i in range(nu) if all(i * nv + j in S for j in range(nv))]
    cols = [j for j in range(nv) if all(i * nv + j in S for i in range(nu))]
    lines = [("U", i) for i in rows] + [("V", j) for j in cols]
    cover = {i * nv + j for i in rows for j in range(nv)} | {i * nv + j for j in cols for i in range(nu)}
    if lines and cover >= S:
        return lines
    r_, c_ = {i // nv for i in S}, {i % nv for i in S}
    if len(r_) == 1 and len(c_) > 1:
        return [("U", r_.pop())]
    if len(c_) == 1 and len(r_) > 1:
        return [("V", c_.pop())]
    return []


def _mm(d):
    """A length in scene units as Alias writes it in its prompts: mm, three decimals."""
    from .units import mm_per_unit
    return f"{d * mm_per_unit():.3f} mm"


_proxy = {"lines": [], "handle": None}


def _draw_proxy():
    if not _proxy["lines"]:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINES', {"pos": _proxy["lines"]})
    gpu.state.depth_test_set('NONE')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth", 1.5)
    shader.uniform_float("color", (0.2, 0.9, 0.2, 1.0))
    batch.draw(shader)


def set_proxy(hulls):
    """Planarize Hull's Proxy Display (Alias: the original hull drawn in green after the operation): the hull lines
    of the given world CV grids (nu x nv x 3), shown until the tool runs again; [] clears it."""
    lines = []
    for H in hulls:
        H = np.asarray(H, dtype=np.float64)
        for i in range(H.shape[0]):
            for j in range(H.shape[1]):
                if j + 1 < H.shape[1]:
                    lines += [tuple(H[i, j]), tuple(H[i, j + 1])]
                if i + 1 < H.shape[0]:
                    lines += [tuple(H[i, j]), tuple(H[i + 1, j])]
    _proxy["lines"] = lines
    if lines and _proxy["handle"] is None:
        _proxy["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw_proxy, (), 'WINDOW', 'POST_VIEW')
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    except AttributeError:
        pass


def surface_deviation(A, B, n=24):
    """The largest distance between two surfaces on the same parameters (an n x n grid over A's domain, ends
    included): Alias' Check Deviation of Planarize Hull ("Maximum deviation is ...")."""
    (u0, u1), (v0, v1) = domain(A)
    uv = [(float(u), float(v)) for u in np.linspace(u0, u1, n) for v in np.linspace(v0, v1, n)]
    a = np.array(_sc().surface_eval(A, uv)[0], dtype=np.float64)
    b = np.array(_sc().surface_eval(B, uv)[0], dtype=np.float64)
    return float(np.linalg.norm(a - b, axis=1).max())


def planarize_common(hulls, view=None, project="ADAPTIVE", plane=None):
    """Planarize Hull Single with several hulls (Alias: Shift picks hull lines on several surfaces, all go onto
    one plane; its rule for that plane is not documented): the hull lines taken as one row in pick order (through
    the first line's first CV and the last line's last CV, turned to the least-squares fit of the others, or holding
    the view direction), each CV moved by the Project Vector along its own surface's hull legs. hulls: [(H (nu x nv
    x 3 array), ("U" | "V", index))]; returns the new CVs of each line."""
    P, legs, sizes = [], [], []
    for H, (dirn, idx) in hulls:
        nu, nv = H.shape[0], H.shape[1]
        if dirn == "U":
            row = H[idx]
            lg = _row_legs(lambda r, c: H[r, c], idx, nu, nv, project) if project != "CLOSEST" else [None] * nv
        else:
            row = H[:, idx]
            lg = _row_legs(lambda r, c: H[c, r], idx, nv, nu, project) if project != "CLOSEST" else [None] * nu
        P += [np.asarray(q, dtype=np.float64) for q in row]
        legs += lg
        sizes.append(len(row))
    Q = planarize_row(np.array(P), view, None if project == "CLOSEST" else legs, plane)
    out, a = [], 0
    for n in sizes:
        out.append(Q[a:a + n])
        a += n
    return out


def planarize_hull(S, kind="ALL_U", include_edges=False, view=None, project="CLOSEST", iterations=1, normal=None):
    """All U: every CV row at a fixed u (running along v) made planar, All V the rows at a fixed v, U And V both
    (U first; as Alias 2027.1). Include Edges off (Alias' default) leaves the boundary rows alone. Project "ADAPTIVE"
    (Alias' default): each CV moves along its hull leg to the neighbouring row's CV (of the hull before the tool)
    that is nearest the plane's normal; "BOUNDARY" (Closest boundary): along the leg toward the nearer boundary row
    (the middle row toward the last); a boundary row has its inward leg only; "CLOSEST": straight onto the plane."""

    def legs_of(get, i, n, m_count):
        return _row_legs(get, i, n, m_count, project)

    H = _hull(S)
    nu, nv = H.shape[0], H.shape[1]
    for _it in range(max(1, iterations) if kind == "U_AND_V" else 1):
        H = _planarize_pass(H, kind, include_edges, view, project, nu, nv, legs_of, normal)
    return _with_hull(S, H)


def _planarize_pass(H, kind, include_edges, view, project, nu, nv, legs_of, normal=None):
    """One pass of All U / All V / U And V (U first) over the hull H."""
    H = H.copy()
    if kind in ("ALL_U", "U_AND_V"):
        H0 = H.copy()
        for i in range(nu):
            if include_edges or 0 < i < nu - 1:
                legs = None
                if project in ("ADAPTIVE", "BOUNDARY"):
                    legs = legs_of(lambda r, c: H0[r, c], i, nu, nv)
                H[i] = planarize_row(H[i], view, legs, None if normal is None else (None, normal))
    if kind in ("ALL_V", "U_AND_V"):
        H0 = H.copy()
        for j in range(nv):
            if include_edges or 0 < j < nv - 1:
                legs = None
                if project in ("ADAPTIVE", "BOUNDARY"):
                    legs = legs_of(lambda r, c: H0[c, r], j, nv, nu)
                H[:, j] = planarize_row(H[:, j], view, legs, None if normal is None else (None, normal))
    return H


class SURFCORE_OT_planarize_hull(_SEdit, bpy.types.Operator):
    """Planarize Hull (Alias' Hull Planarize): every CV row of the picked surfaces made planar, its end CVs kept;
    Type Single: the picked hull only (Pick Hull with Controls ON, in Edit Mode)"""
    bl_idname = "surfcore.planarize_hull"
    bl_label = "Planarize Hull"
    kind: EnumProperty(name="Type", items=[
        ("SINGLE", "Single", "The picked hull (Pick Hull, Controls ON): its CV row made planar"),
        ("ALL_U", "All U", "Every CV row at a fixed u (running along v)"),
        ("ALL_V", "All V", "Every CV row at a fixed v (running along u)"),
        ("U_AND_V", "U And V", "Both: the U rows, then the V rows")], default="ALL_U",
        description="Alias' default is Single (a picked hull); Surfcore starts with All U on picked surfaces "
                    "; with hulls picked (Edit Mode) it is always Single")
    plane: EnumProperty(name="Plane", items=[
        ("BEST", "Best fit", "Through the end CVs, turned to the least-squares fit of the others (as Alias)"),
        ("VIEW", "View based", "Alias' default: through the end CVs and along the view direction (as Alias)"),
        ("USER", "User Defined", "The construction plane (set it before the tool): each row on the plane through "
                                 "its end CVs nearest to parallel to the construction plane (as Alias)")],
        default="VIEW",
        description="Alias' Plane (default View based)")
    include_edges: BoolProperty(name="Include Edges", default=False,
                                description="The boundary rows too (Alias: off)")
    project: EnumProperty(name="Project Vector", items=[
        ("ADAPTIVE", "Adaptive", "Alias' default: each CV moves along its hull leg (to the neighbouring row) nearest the plane's normal"),
        ("CLOSEST", "Closest point", "Each CV straight onto the plane (as Alias)"),
        ("BOUNDARY", "Closest boundary", "Each CV along its hull leg toward the nearer boundary row (as Alias)")],
        default="ADAPTIVE", description="Alias' Project Vector")
    proxy_display: BoolProperty(name="Proxy Display", default=False,
                                description="Draw the original hull in green until the tool runs again (Alias: off)")
    check_deviation: BoolProperty(name="Check Deviation", default=False,
                                  description="Report the largest deviation between the surface before and after "
                                              "(Alias: off)")
    iterations: IntProperty(name="Iterations", default=1, min=1, max=50,
                            description="U And V: planarize U then V this many times (Alias: 1); V moves CVs that "
                                        "U made planar, so more passes converge")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    sc_edit_mode = True

    def draw(self, context):
        lay = self.layout
        if context.mode == 'EDIT_MESH':
            lay.label(text="Type: Single (the picked hulls)")
        else:
            lay.prop(self, "kind")
        lay.prop(self, "plane")
        if self.kind == "U_AND_V" and context.mode != 'EDIT_MESH':
            lay.prop(self, "iterations")
        if self.kind != "SINGLE" and context.mode != 'EDIT_MESH':
            lay.prop(self, "include_edges")
        lay.prop(self, "project")
        lay.prop(self, "check_deviation")
        lay.prop(self, "proxy_display")                         # prompts._prepare: runs in Edit Mode on the picked hull (Single)

    def _single(self, context, view):
        """The hulls picked in Edit Mode: one hull made planar on its own plane; several (Alias: Shift picks hull
        lines on several surfaces) all onto one plane (planarize_common)."""
        import bmesh
        from mathutils import Vector
        from . import is_surface, surf_def
        found = []                                  # (ob, bm, H world, (dir, index))
        for ob in context.objects_in_mode:
            if not is_surface(ob):
                continue
            dfn = surf_def(ob)
            nu, nv = dfn["nu"], dfn["nv"]
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            if len(bm.verts) != nu * nv:
                continue
            sel = [v.index for v in bm.verts if v.select]
            if len(sel) < 2:
                continue
            mw = ob.matrix_world
            H = np.array([tuple(mw @ v.co) for v in bm.verts], dtype=np.float64).reshape(nu, nv, 3)
            for line in hull_lines(sel, nu, nv):
                found.append((ob, bm, H, line))
        if not found:
            self.report({'INFO'}, "Planarize Hull Single: pick a hull (Pick > Hull, Controls ON)")
            return {'CANCELLED'}
        news = planarize_common([(H, line) for _ob, _bm, H, line in found], view, self.project,
                                self._user_plane(context))
        before = {ob.name: sworld(ob) for ob, *_r in found} if self.check_deviation else {}
        set_proxy(list({ob.name: H for ob, _bm, H, _l in found}.values()) if self.proxy_display else [])
        touched = {}
        for (ob, bm, H, (dirn, idx)), Q in zip(found, news):
            nv = H.shape[1]
            ids = [idx * nv + j for j in range(nv)] if dirn == "U" else [i * nv + idx for i in range(H.shape[0])]
            inv = ob.matrix_world.inverted()
            for vi, q in zip(ids, Q):
                bm.verts[vi].co = inv @ Vector(tuple(q))
            touched[ob.name] = ob
        for ob in touched.values():
            bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)
        msg = f"Planarize Hull: {len(found)} hull(s) made planar" + (" on one plane" if len(found) > 1 else "")
        if before:
            dev = max(surface_deviation(S0, sworld(touched[name])) for name, S0 in before.items())
            msg += f"; maximum deviation is {_mm(dev)}"
        self.report({'INFO'}, msg)
        return {'FINISHED'}

    def _user_plane(self, context):
        """(origin, normal) of the construction plane for Plane User Defined, else None."""
        if self.plane != "USER":
            return None
        from .evaluate import cplane
        cp = cplane(context.scene)
        if cp is None:
            raise ValueError("Plane User Defined needs a construction plane (set it first)")
        return cp

    def execute(self, context):
        from .curveedit import view_axis
        view = np.array(view_axis(self, context), dtype=np.float64) if self.plane == "VIEW" else None
        try:
            user = self._user_plane(context)
        except ValueError as e:
            self.report({'WARNING'}, f"Planarize Hull: {e}")
            return {'CANCELLED'}
        if context.mode == 'EDIT_MESH':          # hulls picked (Pick > Hull): Type Single, as Alias' default
            return self._single(context, view)
        if self.kind == "SINGLE":
            self.report({'INFO'}, "Planarize Hull Single: pick a hull (Pick > Hull, Controls ON)")
            return {'CANCELLED'}
        devs, olds = [], []

        def one(o):
            S0 = sworld(o)
            olds.append(_hull(S0))
            S1 = planarize_hull(S0, self.kind, self.include_edges, view, self.project, self.iterations,
                                None if user is None else user[1])
            replace_surface(o, S1)
            if self.check_deviation:
                devs.append(surface_deviation(S0, S1))
        r = self.each(context, one)
        set_proxy(olds if self.proxy_display else [])
        if devs:
            self.report({'INFO'}, f"Planarize Hull: maximum deviation is {_mm(max(devs))}")
        return r


class SURFCORE_OT_smooth_hull(_SEdit, bpy.types.Operator):
    """Smooth Hull: even out the CVs as Alias' Smooth does (the corners stay; Fixed Edges: the whole boundary); with hulls picked (Pick >
    Hull, Controls ON) only these CV rows, each as a curve"""
    bl_idname = "surfcore.smooth_hull"
    bl_label = "Smooth Hull"
    factor: FloatProperty(name="Smoothing Factor", default=0.2, min=0.0, max=1.0,
                          description="How strongly one press smooths; smaller moves less (Alias' "
                                      "pref mo_vsrsmooth_smoothing_factor 0.2)")
    iterations: IntProperty(name="Iterations", default=1, min=1, max=100,
                            description="Presses of Alias' Smooth button: each one smooths the last result again")
    smooth_u: BoolProperty(name="Smooth U", default=True, description="Relax the CVs along U (Alias option)")
    smooth_v: BoolProperty(name="Smooth V", default=True, description="Relax the CVs along V (Alias option)")
    fixed_edges: BoolProperty(name="Fixed Edges", default=False,
                              description="On: the boundary CVs stay; off (Alias' pref mo_vsrsmooth_fixed_edges 0): "
                                          "they are relaxed along the edge, the corners stay")
    keep_originals: BoolProperty(name="Keep Originals", default=False,
                                 description="The smoothed surface is a new one; the original stays (Alias option)")
    edge_influence: FloatProperty(name="Edge Influence", default=0.0, min=0.0, max=1.0,
                                  description="With Fixed Edges: 0 smooths only the inside; 1 gives the surface made "
                                              "from the four edges alone (as Square on the original's edges); between, "
                                              "a blend (Alias' pref mo_vsrsmooth_edge_influence 0)")
    undo: FloatProperty(name="Undo", default=1.0, min=0.0, max=1.0,
                        description="Blend between the result (1) and the original (0) (Alias' pref "
                                    "mo_vsrsmooth_partial_undo 1)")
    check_deviation: BoolProperty(name="Check Deviation", default=True,
                                  description="Report the largest deviation between the original and the result "
                                              "(Alias' pref mo_vsrsmooth_deviation: on)")
    proxy_display: BoolProperty(name="Proxy Display", default=True,
                                description="The original hull drawn in green (Alias' pref mo_vsrsmooth_proxy_display: "
                                            "on)")

    sc_edit_mode = True                                        # (prompts.prepare: runs in Edit Mode on picked hulls)

    def draw(self, context):
        lay = self.layout
        for p in ("factor", "iterations", "undo", "smooth_u", "smooth_v", "fixed_edges"):
            lay.prop(self, p)
        row = lay.row()
        row.enabled = self.fixed_edges
        row.prop(self, "edge_influence")
        for p in ("check_deviation", "proxy_display", "keep_originals"):
            lay.prop(self, p)

    def execute(self, context):
        from .hullsmooth import smooth_net
        made, olds, devs = [], [], []
        if context.mode == 'EDIT_MESH':
            return self._rows(context)
        if not (self.smooth_u or self.smooth_v):
            self.report({'INFO'}, "Smooth: switch on Smooth U or Smooth V")
            return {'CANCELLED'}

        def fn(o):
            s = sworld(o)
            H0 = _hull(s)
            H = H0
            for _ in range(self.iterations):                       # one press of Alias' Smooth each
                H = smooth_net(*s[:4], H, self.factor, self.smooth_u, self.smooth_v, self.fixed_edges, s[7])
                if self.fixed_edges and self.edge_influence > 0.0:     # toward the surface from the four edges
                    H = H + (edge_patch(s, H0) - H) * self.edge_influence
            H = H0 + (H - H0) * self.undo                          # Alias' Undo slider
            S1 = _with_hull(s, H)
            olds.append(H0)
            if self.check_deviation:
                devs.append(surface_deviation(s, S1))
            if self.keep_originals:
                made.append(new_surface(context, o.name + "_smooth", S1, o))
            else:
                replace_surface(o, S1)
            if devs:
                (made[-1] if self.keep_originals else o)["sc_report"] = f"Smooth: maximum deviation is {_mm(devs[-1])}"
        r = self.each(context, fn)
        set_proxy(olds if self.proxy_display else [])
        if devs:
            self.report({'INFO'}, f"Smooth: maximum deviation is {_mm(max(devs))}")
        return r

    def _rows(self, context):
        """The CV rows picked in Edit Mode, each smoothed alone by the curve rule: its ends and all other CVs stay (Alias 2027.1,
        alias_check/SMOOTH_2027.md)."""
        import bmesh
        from mathutils import Vector
        from . import is_surface, surf_def
        from .hullsmooth import smooth_rows
        found = 0
        for ob in context.objects_in_mode:
            if not is_surface(ob):
                continue
            S = surf_def(ob)
            nu, nv = S["nu"], S["nv"]
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            sel = [v.index for v in bm.verts if v.select]
            if len(bm.verts) != nu * nv or len(sel) < 2:
                continue
            H = np.array([tuple(v.co) for v in bm.verts], dtype=np.float64)
            W = None if S.get("w") is None else np.array(S["w"], dtype=np.float64)
            for dirn, idx in hull_lines(sel, nu, nv):
                ids = [idx * nv + j for j in range(nv)] if dirn == "U" else [i * nv + idx for i in range(nu)]
                d, kn = (S["dv"], S["kv"]) if dirn == "U" else (S["du"], S["ku"])
                Q = H[ids]
                for _ in range(self.iterations):
                    Q = smooth_rows(d, kn, Q, self.factor, None if W is None else W[ids])
                H[ids] = H[ids] + (Q - H[ids]) * self.undo
                found += 1
                for i in ids:
                    bm.verts[i].co = Vector(tuple(H[i]))
            bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)
        if not found:
            self.report({'INFO'}, "Smooth: pick a hull (Pick > Hull, Controls ON) or, in Object Mode, surfaces")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Smooth: {found} CV row(s)")
        return {'FINISHED'}


def edge_patch(s, H):
    """The CVs of the surface made from the four edge rows of the hull H alone (a discrete Coons patch at the
    Greville abscissae: as Square on the edges, for the same structure)."""
    du, dv, ku, kv, nu, nv = s[:6]

    def grev(k, d, n):
        g = np.array([sum(k[i + 1:i + d + 1]) / d if d > 0 else k[i] for i in range(n)], dtype=np.float64)
        return (g - g[0]) / ((g[-1] - g[0]) or 1.0)
    a = grev(ku, du, nu)[:, None, None]
    b = grev(kv, dv, nv)[None, :, None]
    H = np.asarray(H, dtype=np.float64)
    C = ((1 - a) * H[0][None] + a * H[-1][None] + (1 - b) * H[:, 0][:, None] + b * H[:, -1][:, None]
         - ((1 - a) * (1 - b) * H[0, 0] + a * (1 - b) * H[-1, 0] + (1 - a) * b * H[0, -1] + a * b * H[-1, -1]))
    return C


def reverse_u(s):
    du, dv, ku, kv, nu, nv, pts, w = s
    H = np.array(pts).reshape(nu, nv, 3)[::-1]
    W = None if w is None else list(np.array(w).reshape(nu, nv)[::-1].reshape(-1))
    top = ku[-1] + ku[0]
    return (du, dv, [top - k for k in reversed(ku)], kv, nu, nv, [tuple(p) for p in H.reshape(-1, 3)], W)


def reverse_surface(o):
    """Turn a surface round (its normal flips; U reversed), its trim loops mirrored with the parameter."""
    flip_surface(o, "REVERSE_U")


def turn_geometry(o, op):
    """What Alias' orientation tools do when they turn the geometry: flip_surface, and the visual orientation is the
    geometric one again (the opposite flag cleared; alias_check/ORIENTATION_2027.md)."""
    from .visual import set_opposite
    flip_surface(o, op)
    set_opposite(o, False)


def nearest_uv(A, B):
    """(u, v) on surface A -> the (u, v) of surface B's point nearest to A's there, for a B that lies near A with
    parameters that run a little differently (an offset, a rebuild): borders stay borders; a point that would go more
    than a tenth of the range away (another part of a tightly curved surface is nearer) keeps its place in the range."""
    (a0, a1), (b0, b1) = domain(A)
    (c0, c1), (d0, d1) = domain(B)

    def at(p):
        fu, fv = (p[0] - a0) / ((a1 - a0) or 1.0), (p[1] - b0) / ((b1 - b0) or 1.0)
        u, v = c0 + (c1 - c0) * fu, d0 + (d1 - d0) * fv
        q = _sc().surface_eval(A, [(float(p[0]), float(p[1]))])[0][0]
        su, sv, _d = _sc().surface_closest(B, tuple(q))
        if abs(su - u) > 0.1 * abs(c1 - c0) or abs(sv - v) > 0.1 * abs(d1 - d0):
            return (u, v)
        return (u if min(abs(fu), abs(fu - 1.0)) <= 1e-9 else su, v if min(abs(fv), abs(fv - 1.0)) <= 1e-9 else sv)
    return at


def map_uv_data(o, fn):
    """Everything kept in a surface's parameters (trim loops, the earlier trim stages of Untrim Last, its curves on
    surface) taken through fn(uv) -> uv."""
    from .importing import TRIM_KEY

    def conv(s):
        return s and json.dumps({"loops": [[list(fn(p)) for p in lp] for lp in json.loads(s)["loops"]]})
    snap = trim_snapshot(o)
    if snap["trim"]:
        o[TRIM_KEY] = conv(snap["trim"])
    if snap["stages"]:
        o[STAGES_KEY] = json.dumps([conv(s) for s in json.loads(snap["stages"])])
    for name, val in snap["cos"].items():
        d = json.loads(val)
        d["uv"] = [list(fn(p)) for p in d["uv"]]
        bpy.data.objects[name][COS_KEY] = json.dumps(d)


# --------------------------------------------------------------------------- trims after an edge moved

def _across_param(S, along_u, w, p, lo, hi, miss=None):
    """The parameter across the edge (u if along_u) where S's isoparm at the other parameter w comes nearest p. Where it passes p more than
    once (closed surfaces: the seam) the place with the smallest miss(parameter)."""
    sc = _sc()

    def at(t):
        return (float(t), w) if along_u else (w, float(t))
    ts = np.linspace(lo, hi, 201)
    P = np.array(sc.surface_eval(S, [at(t) for t in ts])[0], dtype=np.float64)
    D = np.linalg.norm(P - p, axis=1)
    if miss is not None:
        step = np.linalg.norm(np.diff(P, axis=0), axis=1)
        there = np.flatnonzero((D <= np.concatenate([[np.inf], D[:-1]])) & (D <= np.concatenate([D[1:], [np.inf]]))
                               & (D <= np.maximum(np.concatenate([[0.0], step]), np.concatenate([step, [0.0]]))))
        if len(there) > 1:
            found = [_across_param(S, along_u, w, p, float(ts[max(i - 1, 0)]), float(ts[min(i + 1, len(ts) - 1)])) for i in there]
            off = [float(np.linalg.norm(np.array(sc.surface_eval(S, [at(t)])[0][0]) - p)) for t in found]
            near = [t for t, d in zip(found, off) if d <= min(off) + 1e-3 * float(step.max())]
            return min(near, key=miss)
    i = int(np.argmin(D))
    a, b = float(ts[max(i - 1, 0)]), float(ts[min(i + 1, len(ts) - 1)])

    def f(t):
        return float(np.linalg.norm(np.array(sc.surface_eval(S, [at(t)])[0][0]) - p))
    g = (np.sqrt(5.0) - 1.0) / 2.0
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(c), f(d)
    for _ in range(90):                             # golden section down to ~1e-19 of the step
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    return 0.5 * (a + b)


def edge_reparam(S_old, S_new, edge, longer=True):
    """After `edge` was moved out (longer: Extend, Extend Free) or in (shorter: the core's split): (old uv -> new uv,
    the old edge's parameter on the new surface (longer) / the new edge's parameter on the old one (shorter)).
    Across the edge the parameter maps affinely, the far edge to the far edge and the moved edge to where it lies on
    the other surface (the core's Extend continues every line by one parameter step and renormalizes, Linear keeps
    the knots, the split renormalizes); the other parameter domain to domain."""
    sc = _sc()
    (ou, ov), (nu, nv) = domain(S_old), domain(S_new)
    along_u, at_end = edge[0] == "U", edge[1] == "1"
    (o_lo, o_hi), (n_lo, n_hi) = (ou, nu) if along_u else (ov, nv)
    (w0, w1), (x0, x1) = (ov, nv) if along_u else (ou, nu)
    w_old, w_new = 0.5 * (w0 + w1), 0.5 * (x0 + x1)
    far_old, far_new = (o_lo, n_lo) if at_end else (o_hi, n_hi)

    def miss(t):
        """How far apart the two surfaces are between the far edge and the place t for the moved one."""
        a, b = (o_hi if at_end else o_lo, t) if longer else (t, n_hi if at_end else n_lo)
        A, B = (np.array(sc.surface_eval(S, [(lo + (hi - lo) * x, w) if along_u else (w, lo + (hi - lo) * x) for x in (0.3, 0.6)])[0])
                for S, lo, hi, w in ((S_old, far_old, a, w_old), (S_new, far_new, b, w_new)))
        return float(np.linalg.norm(A - B))
    if longer:
        e_old = o_hi if at_end else o_lo
        p = np.array(sc.surface_eval(S_old, [(e_old, w_old) if along_u else (w_old, e_old)])[0][0], dtype=np.float64)
        t_e = _across_param(S_new, along_u, w_new, p, n_lo, n_hi, miss)
        a_old, a_new = e_old, t_e
    else:
        e_new = n_hi if at_end else n_lo
        p = np.array(sc.surface_eval(S_new, [(e_new, w_new) if along_u else (w_new, e_new)])[0][0], dtype=np.float64)
        t_e = _across_param(S_old, along_u, w_old, p, o_lo, o_hi, miss)
        a_old, a_new = t_e, e_new
    s = (a_new - far_new) / (a_old - far_old)
    r = (x1 - x0) / (w1 - w0)

    def f(q):
        a, b = far_new + (q[0 if along_u else 1] - far_old) * s, x0 + (q[1 if along_u else 0] - w0) * r
        return (float(a), float(b)) if along_u else (float(b), float(a))
    return f, t_e


def grow_loops(loops, along_u, t_e, t_new, tol):
    """Trim loops (new parameters) with every run along the old edge (parameter t_e across it) carried out to the
    new edge t_new: the trimmed face grows by the strip over that run; loops that only touch the edge stay."""
    k = 0 if along_u else 1
    out = []
    for lp in loops:
        lp = [tuple(p) for p in lp]
        on = [abs(p[k] - t_e) <= tol for p in lp]
        if all(on) or not any(on):
            out.append(lp)
            continue
        s = on.index(False)
        R, ON = lp[s:] + lp[:s], on[s:] + on[:s]
        new, i, n = [], 0, len(R)
        while i < n:
            if not ON[i]:
                new.append(R[i])
                i += 1
                continue
            j = i
            while j + 1 < n and ON[j + 1]:
                j += 1
            if j > i:                               # a run along the edge (two or more points)
                moved = [(t_new, p[1]) if along_u else (p[0], t_new) for p in R[i:j + 1]]
                new += [R[i]] + moved + [R[j]]
            else:
                new.append(R[i])
            i = j + 1
        out.append(new)
    return out


def cut_loops(loops, dom, along_u, t_c, keep_low):
    """The trimmed region (loops, parameters of `dom`) cut along the isoparm t_c across the edge: the part below
    (keep_low) or above it, holes and several regions included (trimregions)."""
    from .trimregions import Regions
    (u0, u1), (v0, v1) = dom
    if along_u:
        line = [(t_c, v0 - 0.5 * (v1 - v0)), (t_c, v1 + 0.5 * (v1 - v0))]
    else:
        line = [(u0 - 0.5 * (u1 - u0), t_c), (u1 + 0.5 * (u1 - u0), t_c)]
    R = Regions(loops, [line], dom)
    k = 0 if along_u else 1
    keep = [f for f in R.faces() if (R.sample_uv(f)[k] < t_c) == keep_low]
    if not keep:
        raise ValueError("that would leave nothing of the trimmed surface")
    return [[tuple(map(float, p)) for p in lp] for lp in R.boundary(keep)]


def trim_snapshot(ob):
    """The surface's trim data that lives in its parameters: trim loops, earlier trim stages, its curves on surface."""
    from .importing import TRIM_KEY
    cos = {}
    for c in bpy.data.objects:
        if COS_KEY in c:
            try:
                d = json.loads(c[COS_KEY])
            except ValueError:
                continue
            if d.get("surface") == ob.name:
                cos[c.name] = c[COS_KEY]
    return {"trim": ob.get(TRIM_KEY), "stages": ob.get(STAGES_KEY), "cos": cos}


def trim_restore(ob, snap):
    from .importing import TRIM_KEY
    for key, val in ((TRIM_KEY, snap["trim"]), (STAGES_KEY, snap["stages"])):
        if val is None:
            if key in ob:
                del ob[key]
        else:
            ob[key] = val
    for name, val in snap["cos"].items():
        c = object_named(name)
        if c is not None:
            c[COS_KEY] = val


def trims_after_edge_move(ob, snap, S_old, S_new, edge, longer, grow):
    """Set the surface's trim data (from `snap`, in S_old's parameters) for S_new, the surface with `edge` moved:
    out (longer: the parameters mapped, with `grow` the trimmed face carried out with the edge where its boundary
    runs along it) or in (shorter: the trimmed region cut at the new edge, then mapped).
    Call before the surface is replaced, so its display is built once."""
    from .importing import TRIM_KEY
    along_u, at_end = edge[0] == "U", edge[1] == "1"
    (ou, ov), (nu, nv) = domain(S_old), domain(S_new)
    n_lo, n_hi = nu if along_u else nv
    f, t_e = edge_reparam(S_old, S_new, edge, longer)
    if longer:
        t_new = n_hi if at_end else n_lo
        tol = 1e-6 * (n_hi - n_lo)

        def conv(loops):
            L = [[f(p) for p in lp] for lp in loops]
            return grow_loops(L, along_u, t_e, t_new, tol) if grow else L
    else:
        def conv(loops):
            return [[f(p) for p in lp] for lp in cut_loops(loops, (ou, ov), along_u, t_e, at_end)]

    def conv_json(s):
        if not s:
            return s
        return json.dumps({"loops": [[list(p) for p in lp] for lp in conv(json.loads(s)["loops"])]})
    if snap["trim"]:
        ob[TRIM_KEY] = conv_json(snap["trim"])
    if snap["stages"]:
        try:
            ob[STAGES_KEY] = json.dumps([conv_json(s) for s in json.loads(snap["stages"])])
        except ValueError:                          # an earlier stage the cut empties: Untrim Last can't go there
            ob[STAGES_KEY] = "[]"
    for name, val in snap["cos"].items():           # (shorter: points past the cut stay off the surface)
        c = object_named(name)
        if c is not None:
            d = json.loads(val)
            d["uv"] = [list(f(p)) for p in d["uv"]]
            c[COS_KEY] = json.dumps(d)


class SURFCORE_OT_surface_reverse(_SEdit, bpy.types.Operator):
    """Reverse orientation: flip the surface normal (reverses U)"""
    bl_idname = "surfcore.surface_reverse"
    bl_label = "Reverse Orientation"

    def execute(self, context):
        return self.each(context, reverse_surface)


class SURFCORE_OT_reverse_visual(_SEdit, bpy.types.Operator):
    """Reverse Visual Surface Orientation (Alias): show the picked surfaces from their other side; CVs, U and V stay"""
    bl_idname = "surfcore.reverse_visual"
    bl_label = "Reverse Visual Surface Orientation"

    def execute(self, context):
        from .visual import opposite, set_opposite
        return self.each(context, lambda o: set_opposite(o, not opposite(o)))


class SURFCORE_OT_reverse_surface_uv(_SEdit, bpy.types.Operator):
    """Reverse Surface UV (Alias): reverse U or V of the picked surfaces, or exchange the two; the normal turns round
    and the visual orientation is the geometric one again"""
    bl_idname = "surfcore.reverse_surface_uv"
    bl_label = "Reverse Surface UV"
    mode: EnumProperty(name="Surface Reversal Mode", default="REVERSE_U", items=[
        ("REVERSE_U", "Reverse U Direction", "U runs the other way (Alias' default)"),
        ("REVERSE_V", "Reverse V Direction", "V runs the other way"),
        ("SWAP_UV", "Swap U And V Directions", "U and V exchanged")])

    def execute(self, context):
        return self.each(context, lambda o: turn_geometry(o, self.mode))


def swap_uv(s):
    """The surface with u and v exchanged (its normal flips; Alias' Unify default "Swap UV")."""
    du, dv, ku, kv, nu, nv, pts, w = s
    H = np.array(pts).reshape(nu, nv, 3).transpose(1, 0, 2)
    W = None if w is None else list(np.array(w).reshape(nu, nv).T.reshape(-1))
    return (dv, du, kv, ku, nv, nu, [tuple(p) for p in H.reshape(-1, 3)], W)


def reverse_v(s):
    du, dv, ku, kv, nu, nv, pts, w = s
    H = np.array(pts).reshape(nu, nv, 3)[:, ::-1]
    W = None if w is None else list(np.array(w).reshape(nu, nv)[:, ::-1].reshape(-1))
    top = kv[-1] + kv[0]
    return (du, dv, ku, [top - k for k in reversed(kv)], nu, nv, [tuple(p) for p in H.reshape(-1, 3)], W)


FLIP_OPS = [("REVERSE_U", "Reverse U", "Reverse the U direction (Alias' default)"),
            ("REVERSE_V", "Reverse V", "Reverse the V direction"),
            ("SWAP_UV", "Swap UV", "Exchange U and V")]


def flip_surface(o, op="REVERSE_U"):
    """Turn a surface round with one of Alias' geometric operations; its trim loops, trim stages and curves on
    surface follow the parameter."""
    s = sworld(o)
    (u0, u1), (v0, v1) = domain(s)
    fn = {"SWAP_UV": (swap_uv, lambda p: [p[1], p[0]]),
          "REVERSE_U": (reverse_u, lambda p: [u0 + u1 - p[0], p[1]]),
          "REVERSE_V": (reverse_v, lambda p: [p[0], v0 + v1 - p[1]])}[op]
    map_uv_data(o, fn[1])                       # before the surface: its display and what is built on it use them
    replace_surface(o, fn[0](s))


UNIFY_GAP_MM = 0.2      # Alias 2027.1: edges closer than 0.2 mm connect (0.19 did, 0.2 did not; a corner alone does not)


def edge_sets(faces, geoms, tol):
    """Alias' sets of surfaces connected by shared edges (gaps below `tol`; touching at a corner is not enough;
    alias_check/UNIFY_2027.md, SHELL_STITCH_2027.md). faces: per face its (u, v) loops, outer first;
    geoms: the surfaces. Returns (set number per face, numbered by each set's first face, topology as from breptopo.build)."""
    from . import breptopo
    topo = breptopo.native(_sc().shell_topology, geoms, faces, tol)
    n = len(faces)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    users = {}
    for fi, f in enumerate(topo["faces"]):
        for lp in (f or {}).get("loops", ()):
            for use in lp:
                if not use["vertex"]:
                    users.setdefault(use["index"], []).append(fi)
    for fs in users.values():
        for g in fs[1:]:
            ra, rb = root(fs[0]), root(g)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)     # the root is the set's first face
    return [root(i) for i in range(n)], topo


def unify_flips(faces, geoms, tol):
    """Alias' Unify Surface Orientation (alias_check/UNIFY_2027.md): in every set of faces connected by shared edges
    (edge_sets) the first face (pick order) keeps its orientation and the others are turned to agree with it across
    the shared edges. Returns the indices of the faces to turn round."""
    sets, topo = edge_sets(faces, geoms, tol)
    flip = [bool(f and f["flip"]) for f in topo["faces"]]
    return [i for i in range(len(faces)) if topo["faces"][i] is not None and flip[i] != flip[sets[i]]]


class SURFCORE_OT_unify_normals(_SEdit, bpy.types.Operator):
    """Unify Surface Orientation (Alias): surfaces connected along their edges are turned to agree with the geometric
    normal of the first picked surface of their set"""
    bl_idname = "surfcore.unify_normals"
    bl_label = "Unify Surface Orientation"
    unify_type: EnumProperty(name="Unify Type", default="VISUAL", items=[
        ("VISUAL", "Visual", "Only the visual orientation: CVs, U and V stay (Alias' default)"),
        ("BOTH", "Visual And Geometric", "The surfaces' geometry is turned; the visual orientation follows it")])
    op: EnumProperty(name="Operation", items=FLIP_OPS, default="REVERSE_U",
                     description="How a surface's geometry is turned round")
    flip_master: BoolProperty(name="Flip Master Normals", default=False, options={'SKIP_SAVE'},
                              description="Every set against its first surface's normal (Alias: click the set's arrow)")

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        col.prop(self, "unify_type", expand=True)
        if self.unify_type == "BOTH":
            col.prop(self, "op", expand=True)
        col.prop(self, "flip_master")

    def execute(self, context):
        from . import mm_per_unit
        ss = picked_surfaces(context)
        if len(ss) < 2:
            self.report({'INFO'}, "Unify Surface Orientation: pick the surfaces (the first one sets the direction)")
            return {'CANCELLED'}
        geo = [sworld(o) for o in ss]
        faces = [[list(map(tuple, lp)) for lp in current_loops(o)] for o in ss]
        tol = UNIFY_GAP_MM / mm_per_unit(context.scene)
        turn = set(unify_flips(faces, geo, tol))
        from .visual import set_opposite
        n = 0
        for i, o in enumerate(ss):
            against = (i in turn) != self.flip_master     # its geometric normal is not the set's direction
            if self.unify_type == "VISUAL":
                n += set_opposite(o, against)
            elif against:
                turn_geometry(o, self.op)
                n += 1
            else:
                set_opposite(o, False)
        self.report({'INFO'}, f"Unify Surface Orientation: {n} surface(s) turned round")
        return {'FINISHED'}


def bezier_patches(s):
    """Alias' NURBS to Bezier on a surface tuple: one single-span surface per span, ordered v outer, u inner (Alias
    2027.1: surface = (u0, v0), #2 = (u1, v0), #3 = (u0, v1) ...), each keeping its span's knot range (1 .. 2 for the
    second span) and the original's degrees."""
    du, dv, ku, kv = s[0], s[1], [float(x) for x in s[2]], [float(x) for x in s[3]]
    bu = sorted(set(ku[du:len(ku) - du]))
    bv = sorted(set(kv[dv:len(kv) - dv]))
    parts = _sc().surface_to_bezier(s)
    nu, nv = len(bu) - 1, len(bv) - 1
    if len(parts) != nu * nv:
        return parts
    out = []
    for jv in range(nv):
        for iu in range(nu):
            p = parts[iu * nv + jv]                 # the core's order: u outer
            out.append((p[0], p[1], [bu[iu]] * (p[0] + 1) + [bu[iu + 1]] * (p[0] + 1),
                        [bv[jv]] * (p[1] + 1) + [bv[jv + 1]] * (p[1] + 1)) + tuple(p[4:]))
    return out


class SURFCORE_OT_to_bezier(_SEdit, bpy.types.Operator):
    """NURBS to Bezier (Alias): every span of the surfaces becomes its own single-span surface"""
    bl_idname = "surfcore.to_bezier"
    bl_label = "NURBS to Bezier"
    bl_options = {'REGISTER', 'UNDO'}
    surfaces: EnumProperty(name="Surfaces", items=[
        ("SELECTED", "Selected", "The picked surfaces (Alias default)"),
        ("GLOBAL", "Global", "Every surface in the scene")], default="SELECTED")
    keep: BoolProperty(name="Keep Originals", default=True, description="Keep the original surfaces (Alias default on)")

    def execute(self, context):
        from . import display_child, is_surface
        if self.surfaces == "GLOBAL":
            srcs = [o for o in context.scene.objects if is_surface(o)]
        else:
            srcs = picked_surfaces(context)
        made = []
        for o in srcs:
            parts = bezier_patches(sworld(o))
            if len(parts) <= 1:
                continue
            for p in parts:                       # Alias names them surface, surface#2, surface#3 ...
                nm = "surface" if object_named("surface") is None else _alias_copy_name("surface")
                made.append(new_surface(context, nm, p, o))
            if not self.keep:
                d = display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
        _select(context, made)
        self.report({'INFO'}, f"NURBS to Bezier: {len(made)} surface(s)")
        return {'FINISHED'}


def surface_close(S, direction="U", preserve=False):
    """Alias' Object Edit > Close for a surface (alias_check/CLOSE_2027.md): Close for curves on every CV row in
    that direction (Preserve Shape off: the same CVs periodic, the knots kept and closing spans added; on: closing spans of one common
    length h); a surface that is already closed (periodic) in that direction is opened."""
    from .curveedit import _is_periodic, close_curve, closing_step, open_curve
    g = _grid(S)
    if direction == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, P, W = g
    rows = [(du, ku, P[:, j], None if W is None else W[:, j]) for j in range(P.shape[1])]
    if _is_periodic(rows[0]):
        out = [open_curve(r) for r in rows]
    else:
        h = None
        if preserve:
            h = closing_step(du, ku, [r[2] for r in rows])
        out = [close_curve(r, preserve, h) for r in rows]
    Q = np.stack([np.asarray(r[2], dtype=np.float64) for r in out], axis=1)
    QW = None if out[0][3] is None else np.stack([np.asarray(r[3], dtype=np.float64) for r in out], axis=1)
    g = [du, dv, [float(x) for x in out[0][1]], kv, Q, QW]
    if direction == "V":
        g = _g_transpose(g)
    du, dv, ku, kv, Q, QW = g
    return (du, dv, ku, kv, Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


class SURFCORE_OT_surface_close(_SEdit, bpy.types.Operator):
    """Close: make the surface periodic (closed) in one direction, or open it again, as Alias' Object Edit > Close
    (not for trimmed surfaces and surfaces with curves on surface)"""
    bl_idname = "surfcore.surface_close"
    bl_label = "Close Surface"
    direction: EnumProperty(name="Direction", items=[("U", "U", ""), ("V", "V", "")], default="U",
                            description="Alias: the direction across the picked edge")
    preserve_shape: BoolProperty(
        name="Preserve Shape", default=False,
        description="Keep the shape and add closing spans (Alias: off; off makes the same CVs periodic)")

    def execute(self, context):
        def fn(o):
            from .importing import TRIM_KEY
            if TRIM_KEY in o or surface_cos(o):     # v0.423.0, as Alias 2027.1 (alias_check/CLOSE_2027.md)
                raise ValueError("a trimmed surface or one with curves on surface can't be closed or opened "
                                 "(Alias: Invalid object)")
            R = surface_close(sworld(o), self.direction, self.preserve_shape)
            if drop_history(o):
                self.report({'INFO'}, f"{o.name}: its construction history was removed (as Alias)")
            replace_surface(o, R)
        return self.each(context, fn)


class SURFCORE_OT_shell_stitch(_SEdit, bpy.types.Operator):
    """Shell Stitch (Alias): the picked surfaces become shells, one per set connected along shared edges (gaps
    within the Stitch Tolerance); a surface on its own becomes a shell of its own"""
    bl_idname = "surfcore.shell_stitch"
    bl_label = "Shell Stitch"
    gap: FloatProperty(name="Stitch Tolerance", default=0.0002, min=0.0, unit='LENGTH',
                       description="Edges closer than this are stitched (Alias: 0.2 mm)")
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="The shells are made of copies and the picked surfaces stay as they are "
                                             "(Alias default); off: the surfaces themselves go into the shells")

    def execute(self, context):
        from . import display_child
        ss = picked_surfaces(context)
        if not ss:
            self.report({'INFO'}, "Pick the surfaces of the shell")
            return {'CANCELLED'}
        if self.keep_originals:
            from .arrays import duplicate
            from .surftools import BUILD_KEY
            copies = []
            for o in ss:
                cp = duplicate(o)
                cp.name = _alias_copy_name(o.name)
                for key in (BUILD_KEY, "sc_shell"):     # a copy of its own: no history, not in the old shell
                    if key in cp:
                        del cp[key]
                o.select_set(False)
                copies.append(cp)
            ss = copies
            context.view_layer.update()             # the copies' world matrices
        geo = [sworld(o) for o in ss]
        faces = [[list(map(tuple, lp)) for lp in current_loops(o)] for o in ss]
        sets, topo = edge_sets(faces, geo, max(self.gap, 1e-9))
        groups = {}
        for i, r in enumerate(sets):
            groups.setdefault(r, []).append(ss[i])
        names = []
        for r in sorted(groups):
            coll = bpy.data.collections.new(_alias_coll_name("shell"))     # Alias: shell, shell#2 ...
            context.scene.collection.children.link(coll)
            names.append(coll.name)
            for o in groups[r]:
                old = o.get("sc_shell")
                for ob in [o] + ([display_child(o)] if display_child(o) else []):
                    for c in list(ob.users_collection):
                        c.objects.unlink(ob)
                    coll.objects.link(ob)
                o["sc_shell"] = coll.name
                oc = bpy.data.collections.get(old) if old else None
                if oc is not None and not oc.objects and not oc.children:
                    bpy.data.collections.remove(oc)
        shared = len(topo["edges"]) - topo["free"]
        if self.keep_originals:                     # the shell's copies picked (cage and display together: the
            from . import remember_selection        # copies were made picked, and the display sync would take a
            for o in context.selected_objects:      # lone cage as the display just unpicked)
                o.select_set(False)
            for o in ss:
                for ob in [o] + ([display_child(o)] if display_child(o) else []):
                    ob.select_set(True)
            context.view_layer.objects.active = ss[-1]
            remember_selection(context.view_layer)
        self.report({'INFO'}, f"Shell Stitch: {len(ss)} surface(s) in {len(names)} shell(s), {shared} shared edge(s)"
                              + (" (copies; the originals are kept)" if self.keep_originals else ""))
        return {'FINISHED'}


class SURFCORE_OT_shell_unstitch(_SEdit, bpy.types.Operator):
    """Shell Unstitch: turn the shells of the picked surfaces back into separate surfaces (out of the shell
    collection, back into the scene's active collection)"""
    bl_idname = "surfcore.shell_unstitch"
    bl_label = "Shell Unstitch"
    keep_originals: BoolProperty(name="Keep Originals", default=False,
                                 description="The shell stays; its surfaces come out as copies (Alias option, off by "
                                             "default: sh_unstitch_keep_orig 0)")

    def execute(self, context):
        from . import display_child, is_surface
        ss = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        shells = sorted({o.get("sc_shell") for o in ss if o.get("sc_shell")})
        if not shells:
            self.report({'INFO'}, "Shell Unstitch: pick a surface of a shell")
            return {'CANCELLED'}
        target = context.view_layer.active_layer_collection.collection
        n = 0
        copies = []
        made = []
        for name in shells:
            coll = bpy.data.collections.get(name)
            members = [o for o in bpy.data.objects if o.get("sc_shell") == name]
            if coll is not None:                    # the shell's own order (as stitched), as Alias names them
                order = {o.name: k for k, o in enumerate(coll.objects)}
                members.sort(key=lambda o: order.get(o.name, len(order)))
            if not self.keep_originals:
                # Alias 2027.1 (alias_check/SHELL_UNSTITCH_2027.md): the shell goes; its surfaces come out in a new
                # group named as the shell's copy (shell#2), picked, named <shell>_xshell, <shell>_xshell#2 ...
                from .importing import new_group, _parent
                g = new_group(context, _alias_copy_name(name))
                for c in list(g.users_collection):
                    c.objects.unlink(g)
                target.objects.link(g)
                base = f"{name}_xshell"
                for o in members:
                    d = display_child(o)
                    o.name = base if object_named(base) in (None, o) else _alias_copy_name(base)
                    if d is not None:
                        d.name = o.name + " surface"
                    _parent(o, g)
                made.append((g, members))
            if self.keep_originals:
                from .arrays import duplicate
                from .surftools import BUILD_KEY
                dup = []
                for o in members:
                    cp = duplicate(o)
                    cp.name = _alias_copy_name(o.name)
                    if BUILD_KEY in cp:
                        del cp[BUILD_KEY]
                    o.select_set(False)
                    dup.append(cp)
                members = dup
                copies += dup
            for o in members:
                for ob in [o] + ([display_child(o)] if display_child(o) else []):
                    if coll is not None and ob.name in coll.objects:
                        coll.objects.unlink(ob)
                    if ob.name not in target.objects:
                        target.objects.link(ob)
                if "sc_shell" in o:
                    del o["sc_shell"]
                n += 1
            if coll is not None and not coll.objects and not coll.children:
                bpy.data.collections.remove(coll)
        if copies:
            from . import remember_selection
            for o in context.selected_objects:
                o.select_set(False)
            for o in copies:
                for ob in [o] + ([display_child(o)] if display_child(o) else []):
                    ob.select_set(True)
            context.view_layer.objects.active = copies[-1]
            remember_selection(context.view_layer)
        if made:                                    # Alias: the new groups picked
            from . import remember_selection
            context.view_layer.update()
            for o in context.selected_objects:
                o.select_set(False)
            for g, members in made:
                g.select_set(True)
                for o in members:
                    for ob in [o] + ([display_child(o)] if display_child(o) else []):
                        ob.select_set(True)
            context.view_layer.objects.active = made[-1][1][-1] if made[-1][1] else made[-1][0]
            remember_selection(context.view_layer)
        self.report({'INFO'}, f"Shell Unstitch: {n} surface(s) from {len(shells)} shell(s)"
                              + (" (copies; the shells are kept)" if copies else
                                 ", in group(s) " + ", ".join(g.name for g, _ in made)))
        return {'FINISHED'}


def _moved(crv, v):
    deg, k, P, w = crv
    return deg, list(k), [tuple(float(a + b) for a, b in zip(p, v)) for p in P], w


def _signed_area(P, d):
    """Twice the signed area of a closed polygon P (n x 3) about the unit normal d (positive: counter-clockwise)."""
    P = np.asarray(P, dtype=np.float64)
    return float(np.dot(np.sum(np.cross(P, np.roll(P, -1, axis=0)), axis=0), d))


def bevel_loop(V, d, width, away=1.0, corner="ARC"):
    """Alias' Bevel outline of a closed polyline (alias_check/BEVEL_2027.md): the curve and its offset by the
    width, away from the material (away = +1: to the right of the loop's direction seen against d, i.e. outward
    for a counter-clockwise loop), as two cubic curves with the same knots, one Bezier piece per edge and per
    corner piece. Convex corners, ARC (Alias' default): circular arcs of radius width around the corner (rational,
    exact), split into equal pieces of at most 90 degrees; LINE: one straight piece. Concave corners: the offset
    edges meet at the miter point, the curve's edges are cut at the feet of the perpendiculars from it, and three
    pieces fan to it (before the corner, the corner itself, after it), as Alias."""
    V = [np.asarray(v, dtype=np.float64) for v in V]
    m = len(V)
    t = [(V[(i + 1) % m] - V[i]) / np.linalg.norm(V[(i + 1) % m] - V[i]) for i in range(m)]
    nrm = [away * np.cross(ti, d) for ti in t]
    convex, miter, foot_in, foot_out = [], [], [], []
    for j in range(m):                                      # the corner at V[j]: edge j - 1 in, edge j out
        n0, n1 = nrm[j - 1], nrm[j]
        cv = float(np.dot(n1, t[j - 1])) > 1e-9
        convex.append(cv)
        M = V[j] + width * (n0 + n1) / (1.0 + float(np.dot(n0, n1)))
        miter.append(M)
        foot_in.append(V[j] + t[j - 1] * float(np.dot(M - V[j], t[j - 1])))
        foot_out.append(V[j] + t[j] * float(np.dot(M - V[j], t[j])))

    def line(a, b):
        return [a + (b - a) * k / 3 for k in range(4)]
    pieces = []                                             # (inner CVs, offset CVs, weights)
    for i in range(m):
        j = (i + 1) % m
        a = V[i] if convex[i] else foot_out[i]
        b = V[j] if convex[j] else foot_in[j]
        oa = V[i] + width * nrm[i] if convex[i] else miter[i]
        ob = V[j] + width * nrm[i] if convex[j] else miter[j]
        pieces.append((line(a, b), line(oa, ob), [1.0] * 4))
        c = V[j]
        if not convex[j]:
            M = miter[j]
            for ia, ib in ((foot_in[j], c), (c, c), (c, foot_out[j])):
                pieces.append((line(ia, ib), [M] * 4, [1.0] * 4))
        elif width > 0:
            n0, n1 = nrm[i], nrm[j]
            if corner == "ARC":
                ang = float(np.arccos(np.clip(np.dot(n0, n1), -1.0, 1.0)))
                k = max(1, int(np.ceil(ang / (np.pi / 2) - 1e-9)))
                axis = np.cross(n0, n1)
                axis = axis / np.linalg.norm(axis) if np.linalg.norm(axis) > 1e-12 else d
                prev = n0
                for s_ in range(1, k + 1):
                    phi = ang * s_ / k
                    nx = n0 * np.cos(phi) + np.cross(axis, n0) * np.sin(phi) + axis * np.dot(axis, n0) * (1 - np.cos(phi))
                    p0, p2 = c + width * prev, c + width * nx
                    cos_t = float(np.clip(np.dot(prev, nx), -1.0, 1.0))
                    p1 = c + width * (prev + nx) / (1.0 + cos_t)
                    w1 = float(np.sqrt((1.0 + cos_t) / 2.0))  # cos of half the angle
                    q1 = (p0 + 2 * w1 * p1) / (1 + 2 * w1)
                    q2 = (2 * w1 * p1 + p2) / (1 + 2 * w1)
                    wq = (1 + 2 * w1) / 3
                    pieces.append(([c] * 4, [p0, q1, q2, p2], [1.0, wq, wq, 1.0]))
                    prev = nx
            else:
                pieces.append(([c] * 4, line(c + width * n0, c + width * n1), [1.0] * 4))
    lens = [max(float(np.linalg.norm(off[3] - off[0])), float(np.linalg.norm(inn[3] - inn[0])), 1e-3 * max(width, 1e-9))
            for inn, off, _ in pieces]
    scale = len(pieces) / sum(lens)
    knots = [0.0] * 4
    acc = 0.0
    for L in lens[:-1]:
        acc += L * scale
        knots += [acc] * 3
    knots += [float(len(pieces))] * 4
    inner, offset, wts = [pieces[0][0][0]], [pieces[0][1][0]], [pieces[0][2][0]]
    for a_, o_, w_ in pieces:
        inner += a_[1:]
        offset += o_[1:]
        wts += w_[1:]
    rational = any(abs(x - 1.0) > 1e-12 for x in wts)
    W = wts if rational else None
    return ((3, knots, [tuple(map(float, p)) for p in inner], W), (3, knots, [tuple(map(float, p)) for p in offset], W))


def miter_loop(crv, d, width, away=1.0):
    """Alias' Bevel with Corner Type Line on a degree 1 curve: the offset polyline with every corner mitred (the
    offset edges meet), the curve's own degree and knots."""
    V = [np.asarray(p, dtype=np.float64) for p in crv[2]]
    closed = np.linalg.norm(V[0] - V[-1]) < 1e-9
    m = len(V) - 1 if closed else len(V)
    t = [(V[(i + 1) % m] - V[i]) / np.linalg.norm(V[(i + 1) % m] - V[i]) for i in range(m)]
    nrm = [away * np.cross(ti, d) for ti in t]
    M = [V[j] + width * (nrm[j - 1] + nrm[j]) / (1.0 + float(np.dot(nrm[j - 1], nrm[j]))) for j in range(m)]
    if closed:
        M.append(M[0])
    return crv[0], list(crv[1]), [tuple(map(float, p)) for p in M], crv[3]


def ruled_linear(A, B):
    """The ruled surface between two curves with the same degree and knots, degree 1 across."""
    deg, k, PA, W = A
    pts = []
    for a, b in zip(PA, B[2]):
        pts += [tuple(map(float, a)), tuple(map(float, b))]
    w = None if W is None else [float(x) for x in W for _ in range(2)]
    return (deg, 1, list(k), [0.0, 0.0, 1.0, 1.0], len(PA), 2, pts, w)


def ruled_cubic(A, B):
    """The ruled surface between two curves with the same degree and knots, cubic across (CVs at thirds), as
    Alias' Bevel builds its pieces."""
    deg, k, PA, W = A
    PB = B[2]
    pts = []
    for a, b in zip(PA, PB):
        a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
        pts += [tuple(map(float, a + (b - a) * j / 3)) for j in range(4)]
    w = None if W is None else [float(x) for x in W for _ in range(4)]
    return (deg, 3, list(k), [0.0] * 4 + [1.0] * 4, len(PA), 4, pts, w)


def _moved_crv(crv, v):
    return crv[0], list(crv[1]), [tuple(float(a + b) for a, b in zip(p, v)) for p in crv[2]], crv[3]


def _hull_offset(P, d, dist, closed):
    """The control polygon moved out by dist: every edge along its right-hand normal (edge x d), each CV at the
    miter point of its two edges (one edge at an open end); repeated CVs are skipped for the edge directions."""
    P = [np.asarray(p, dtype=np.float64) for p in P]
    n = len(P)

    def nrm(a, b):
        e = P[b] - P[a]
        L = np.linalg.norm(e)
        if L < 1e-12:
            return None
        v = np.cross(e / L, d)
        return v / np.linalg.norm(v)

    def edge(i, step):                      # the first non-degenerate edge from CV i forwards (+1) / backwards (-1)
        j = i
        for _ in range(n):
            k = j + step
            if closed:
                k %= n
            elif not 0 <= k < n:
                return None
            v = nrm(j, k) if step > 0 else nrm(k, j)
            if v is not None:
                return v
            j = k
        return None

    out = []
    for i in range(n):
        a, b = edge(i, -1), edge(i, 1)
        if a is None and b is None:
            out.append(P[i])
            continue
        if a is None or b is None:
            out.append(P[i] + dist * (a if b is None else b))
            continue
        out.append(P[i] + dist * (a + b) / max(1.0 + float(a @ b), 1e-9))
    return out


def bevel_offset_hull(crv, d, dist, tol):
    """Alias' Bevel offset of a curve of degree > 1 (alias_check/BEVEL_2027.md, E; exact against Alias 2027.1): the
    curve's control polygon moved out by dist (_hull_offset; the offset uses the curve's knots). While some span's
    offset is more than tol from the exact offset (C + dist n, n = C' x d, the same parameter) at one of its interior
    sixths, the worst such span gets a knot at its worst sixth (one at a time, the curve itself unchanged; Alias'
    26 knots at width 5 need this order) and the offset is made again; the tolerance stays 0.1 mm for any width.
    Returns (the refined curve, its offset)."""
    from .curveedit import _is_periodic, insert_knot, insert_knot_periodic
    sc = _sc()
    d = np.asarray(d, dtype=np.float64)
    c = (crv[0], [float(x) for x in crv[1]], [tuple(map(float, p)) for p in crv[2]], crv[3])
    for _round in range(400):
        deg, k, P, w = c
        per = _is_periodic(c)
        if per:
            m = len(P) - deg
            H = _hull_offset(P[:m], d, dist, True)
            H = H + H[:deg]
        else:
            closed = np.linalg.norm(np.subtract(P[0], P[-1])) < 1e-9
            if closed:
                H = _hull_offset(P[:-1], d, dist, True)
                H = H + [H[0]]
            else:
                H = _hull_offset(P, d, dist, False)
        off = (deg, k, [tuple(map(float, h)) for h in H], w)
        ks = sorted(set(x for x in k[deg:len(k) - deg]))
        splits = []
        for a, b in zip(ks, ks[1:]):
            worst, at = -1.0, None
            for j in range(1, 6):
                u = a + (b - a) * j / 6.0
                C, D = sc.curve_eval(c, u, 1)[:2]
                n_ = np.cross(np.asarray(D, dtype=np.float64), d)
                L = np.linalg.norm(n_)
                if L < 1e-12:
                    continue
                e = float(np.linalg.norm(np.asarray(sc.curve_eval(off, u, 0)[0]) - (np.asarray(C) + dist * n_ / L)))
                if e > worst:
                    worst, at = e, u
            if worst > tol and at is not None:
                splits.append((worst, at))
        if not splits:
            return c, off
        u = max(splits)[1]
        c = insert_knot_periodic(c, u) if per else _ins(c, u, insert_knot)
    return c, off


def _concat(segs):
    """One cubic curve from consecutive segments [(deg 3, clamped knots, CVs, weights or None)], each given the
    parameter length of its own size (the pieces meet with triple knots, as Alias' Bevel)."""
    lens = [max(seg[4], 1e-9) for seg in segs]
    scale = len(segs) / sum(lens)
    K, P, W, acc = [], [], [], 0.0
    for i, (deg, k, pts, w, _L) in enumerate(segs):
        a, b = float(k[deg]), float(k[-deg - 1])
        span = lens[i] * scale
        kk = [acc + (float(x) - a) / (b - a) * span for x in k]
        ww = [1.0] * len(pts) if w is None else [float(x) for x in w]
        if i == 0:
            K, P, W = kk[:-1], list(pts), ww
        else:
            K += kk[4:-1]
            P += list(pts[1:])
            W += ww[1:]
        acc += span
    K.append(acc)
    rational = any(abs(x - 1.0) > 1e-12 for x in W)
    return 3, K, [tuple(map(float, p)) for p in P], (W if rational else None)


def bevel_open(crv, d, width, away=1.0, corner="ARC"):
    """Alias' Bevel of an open curve (alias_check/BEVEL_2027.md, F): the curve closed by the straight chord from
    its end back to its start, that outline bevelled: the curve's offset as for a closed curve (bevel_offset_hull),
    the chord offset straight, each of the two corners convex (arcs of radius width, at most 90 degrees a piece; Line:
    one straight piece) or concave (the offsets meet at the miter point; the curve and the chord are cut at its feet
    and three pieces fan to it). Returns (outline, its offset), cubic with the same knots."""
    from .units import mm_per_unit
    sc = _sc()
    d = np.asarray(d, dtype=np.float64)
    deg, k, P, w = crv
    if w is not None and any(abs(float(x) - 1.0) > 1e-12 for x in w):
        raise ValueError("Bevel of an open rational curve is not built")
    if deg != 3:
        crv = sc.curve_change_degree(crv, 3)[0] if deg < 3 else crv
        if crv[0] != 3:
            raise ValueError("Bevel of an open curve: degree 3 or less")
    deg, k, P, w = crv
    u0, u1 = float(k[deg]), float(k[-deg - 1])
    A0, A1 = np.asarray(P[0], dtype=np.float64), np.asarray(P[-1], dtype=np.float64)
    if np.linalg.norm(A1 - A0) < 1e-12:
        raise ValueError("the curve is closed")
    tc = (A0 - A1) / np.linalg.norm(A0 - A1)
    nc = away * np.cross(tc, d)
    nc /= np.linalg.norm(nc)

    def unit(v):
        v = np.asarray(v, dtype=np.float64)
        return v / max(np.linalg.norm(v), 1e-300)

    def at(u):
        C, D = sc.curve_eval(crv, u, 1)[:2]
        n = unit(away * np.cross(unit(D), d))
        return np.asarray(C, dtype=np.float64), n

    _, n_end = at(u1)
    _, n_start = at(u0)
    t_end = unit(sc.curve_eval(crv, u1, 1)[1])
    t_start = unit(sc.curve_eval(crv, u0, 1)[1])
    convex_e = float(nc @ t_end) > 1e-9           # the curve's end into the chord
    convex_s = float(n_start @ tc) > 1e-9         # the chord into the curve's start

    def hp(v):
        C, n = at(v)
        return C + width * n

    def crossings(base):
        """The parameters where the curve's offset crosses the chord's offset line (base on it), in curve order."""
        def g(u):
            return float((hp(u) - base) @ nc)
        N = 600
        us = [u0 + (u1 - u0) * i / N for i in range(N + 1)]
        gs = [g(u) for u in us]
        out = []
        for i in range(N):
            if (gs[i] >= 0) != (gs[i + 1] >= 0):
                lo, hi, glo = us[i], us[i + 1], gs[i]
                for _ in range(80):
                    m = 0.5 * (lo + hi)
                    gm = g(m)
                    if (gm >= 0) == (glo >= 0):
                        lo, glo = m, gm
                    else:
                        hi = m
                out.append(0.5 * (lo + hi))
        if not out:
            raise ValueError("the offset of the curve does not meet the offset of the closing line")
        return out

    # a concave corner: the offsets meet where the curve's exact offset first crosses the chord's offset line seen
    # from the other end (Alias 2027.1, F: near x 66.36, not at the crossing 81.13 nearer the corner), so the offset
    # outline does not cross itself. Alias' point (66.36222, 1) is 0.011 mm off the exact offset, which runs nearly
    # parallel to the line there: Surfcore's lies 0.1 mm further along (66.4617, 1), the foot likewise.
    v_e = u1 if convex_e else crossings(A1 + width * nc)[0]
    v_s = u0 if convex_s else crossings(A0 + width * nc)[-1]
    M_e, M_s = hp(v_e), hp(v_s)
    s_e, s_s = v_e, v_s                     # the feet of the perpendiculars from the miter points
    if s_s >= s_e:
        raise ValueError("the curve is too short for the bevel width")

    def bez_line(a, b):
        return [tuple(map(float, a + (b - a) * j / 3)) for j in range(4)]

    def seg(pts, w_=None, L=None):
        pts = [tuple(map(float, p)) for p in pts]
        if L is None:
            L = float(np.linalg.norm(np.subtract(pts[-1], pts[0])))
        return (3, [0.0] * 4 + [1.0] * 4, pts, w_, L)

    def piece(c, a, b):
        """The curve between the actual parameters a and b."""
        from .curveedit import split_many
        eps = 1e-9 * (u1 - u0)
        ps = split_many(c, [x for x in (a, b) if u0 + eps < x < u1 - eps])
        return ps[1] if a > u0 + eps else ps[0]

    def plen(c):
        return float(sum(np.linalg.norm(np.subtract(p, q)) for p, q in zip(c[2], c[2][1:])))

    def corner_pieces(c, n0, n1):
        """Convex corner at c from offset direction n0 to n1: (inner seg, offset seg) pairs."""
        out = []
        if width <= 0:
            return out
        if corner != "ARC":
            a, b = c + width * n0, c + width * n1
            return [(seg([c] * 4, None, 0.0), seg(bez_line(a, b)))]
        ang = float(np.arccos(np.clip(n0 @ n1, -1.0, 1.0)))
        kk = max(1, int(np.ceil(ang / (np.pi / 2) - 1e-9)))
        axis = np.cross(n0, n1)
        axis = axis / np.linalg.norm(axis) if np.linalg.norm(axis) > 1e-12 else d
        prev = n0
        for s_ in range(1, kk + 1):
            phi = ang * s_ / kk
            nx = n0 * np.cos(phi) + np.cross(axis, n0) * np.sin(phi) + axis * np.dot(axis, n0) * (1 - np.cos(phi))
            p0, p2 = c + width * prev, c + width * nx
            cos_t = float(np.clip(prev @ nx, -1.0, 1.0))
            p1 = c + width * (prev + nx) / (1.0 + cos_t)
            w1 = float(np.sqrt((1.0 + cos_t) / 2.0))
            q1 = (p0 + 2 * w1 * p1) / (1 + 2 * w1)
            q2 = (2 * w1 * p1 + p2) / (1 + 2 * w1)
            wq = (1 + 2 * w1) / 3
            ws = [1.0, wq, wq, 1.0]
            L = float(np.linalg.norm(p2 - p0))
            out.append((seg([c] * 4, ws, L), seg([p0, q1, q2, p2], ws, L)))
            prev = nx
        return out

    inner, outer = [], []

    def add(pairs):
        for a, b in pairs:
            L = max(a[4], b[4], 1e-3 * max(width, 1e-9))
            inner.append(a[:4] + (L,))
            outer.append(b[:4] + (L,))

    # the curve (between the feet), its offset by the refined hull
    # the curve between the feet, refined as a closed curve's (Alias: the piece itself, not the whole curve)
    main, moff = bevel_offset_hull(piece(crv, s_s, s_e), d, away * width, 0.1 / mm_per_unit())
    L = max(plen(main), plen(moff))
    add([((3, main[1], main[2], None, L), (3, moff[1], moff[2], None, L))])
    # the corner at the curve's end
    if convex_e:
        add(corner_pieces(A1, n_end, nc))
        e_line, e_off = A1, A1 + width * nc
    else:
        M = M_e
        foot = A1 + tc * float((M - A1) @ tc)
        tail = piece(crv, s_e, u1)
        add([((3, tail[1], tail[2], None, plen(tail)), (3, tail[1], [tuple(M)] * len(tail[2]), None, 0.0)),
             (seg([A1] * 4, None, 0.0), seg([M] * 4, None, 0.0)),
             (seg(bez_line(A1, foot)), seg([M] * 4, None, 0.0))])
        e_line, e_off = foot, M
    # the chord back to the start
    if convex_s:
        s_line, s_off = A0, A0 + width * nc
    else:
        s_line, s_off = A0 + tc * float((M_s - A0) @ tc), M_s
    add([(seg(bez_line(e_line, s_line)), seg(bez_line(e_off, s_off)))])
    # the corner at the curve's start
    if convex_s:
        add(corner_pieces(A0, nc, n_start))
    else:
        head = piece(crv, u0, s_s)
        add([(seg(bez_line(s_line, A0)), seg([s_off] * 4, None, 0.0)),
             (seg([A0] * 4, None, 0.0), seg([s_off] * 4, None, 0.0)),
             ((3, head[1], head[2], None, plen(head)), (3, head[1], [tuple(s_off)] * len(head[2]), None, 0.0))])
    # both curves on the same knots and weights: the weights come from the outer (arcs), the inner has the same
    wts = [o[3] for o in outer]
    inner = [(a[0], a[1], a[2], w_, a[4]) for a, w_ in zip(inner, wts)]
    return _concat(inner), _concat(outer)


def _ins(c, u, insert_knot):
    r = insert_knot(c, u)
    return (r[0], [float(x) for x in r[1]], [tuple(map(float, p)) for p in r[2]], r[3])


def bevel_pieces(crv, d, width, depth, extrude, double=True, corner="ARC", away=1.0):
    """Alias' Bevel for one curve (an open one closed by the line back to its start, as Alias): [(name, SurfT)]
    and the cap loops (front, back). The front bevel runs
    from the curve (at 0) out to the offset at the depth, the extrusion along d on the offset, the back bevel
    (Double) from the offset back to the curve; total depth 2 x depth + extrude (Alias: 1 + 10 + 1 mm)."""
    from .curveedit import _is_periodic
    d = np.asarray(d, dtype=np.float64)
    flat = np.asarray(crv[2], dtype=np.float64)
    wide = np.linalg.svd(flat - flat.mean(axis=0), compute_uv=False)
    if wide[1] <= 1e-7 * max(wide[0], 1e-300):          # (its closing line lies on it)
        raise ValueError("a straight line has no inside to bevel")
    closed = _is_periodic(crv) or np.linalg.norm(np.subtract(crv[2][0], crv[2][-1])) < 1e-9
    if not closed and crv[0] == 1:          # Alias closes an open curve with the line back to its start
        n = len(crv[2])
        crv = (1, [0.0] + [float(i) for i in range(n + 1)] + [float(n)], list(crv[2]) + [crv[2][0]], None)
        closed = True
    line = crv[0] == 1 and corner == "LINE"
    if not closed:
        inner, off = bevel_open(crv, d, width, away, corner)
    elif line:
        inner, off = crv, miter_loop(crv, d, width, away)       # Alias: degree 1 stays degree 1, corners mitred
    elif crv[0] == 1:
        V = [np.asarray(p, dtype=np.float64) for p in crv[2]]
        if np.linalg.norm(V[0] - V[-1]) < 1e-9:
            V = V[:-1]
        inner, off = bevel_loop(V, d, width, away, corner)
    elif crv[3] is None or all(abs(float(x) - 1.0) < 1e-12 for x in crv[3]):
        from .units import mm_per_unit
        inner, off = bevel_offset_hull(crv, d, away * width, 0.1 / mm_per_unit())
    else:                                   # rational curves: Surfcore's own offset (not compared with Alias)
        from .curveedit import _length
        inner = crv
        cands = [_sc().curve_offset(crv, s * width, tuple(d)) for s in (1.0, -1.0)]
        off = (max if away > 0 else min)(cands, key=_length)
    z1, z2 = d * depth, d * (depth + extrude)
    same = len(inner[2]) == len(off[2]) and list(inner[1]) == list(off[1])
    out = [("FrontBevel", ruled_cubic(inner, _moved_crv(off, z1)) if same
            else _sc().surface_skin([inner, _moved_crv(off, z1)])),
           ("Extrusion", ruled_linear(_moved_crv(off, z1), _moved_crv(off, z2)) if line else
            ruled_cubic(_moved_crv(off, z1), _moved_crv(off, z2)) if same
            else _sc().surface_extrude(_moved_crv(off, z1), tuple(z2 - z1)))]
    if double:
        z3 = d * (2 * depth + extrude)
        out.append(("BackBevel", ruled_cubic(_moved_crv(off, z2), _moved_crv(inner, z3)) if same
                    else _sc().surface_skin([_moved_crv(off, z2), _moved_crv(inner, z3)])))
        back = _moved_crv(inner, z3)
    else:
        back = _moved_crv(off, z2)
    return out, inner, back


class SURFCORE_OT_bevel(bpy.types.Operator):
    """Bevel (Alias, Planar Surfaces > Bevel): bevelled solid surfaces from closed planar curves (logos,
    lettering), as Alias 2027: a front bevel from the curve out by the width, the extrusion on that outline, a back
    bevel in to the curve again and trimmed planar caps on the curve"""
    bl_idname = "surfcore.bevel"
    bl_label = "Bevel"
    bl_options = {'REGISTER', 'UNDO'}
    both_sides: BoolProperty(name="Double Sides", default=True,
                             description="Sides Double: a bevel at the back too (Alias' default); off: Single")
    corner: EnumProperty(name="Corner Type", items=[("ARC", "Arc", "Convex corners as arcs of radius width (Alias)"),
                                                     ("LINE", "Line", "Every corner mitred; a degree 1 curve stays degree 1")],
                         default="ARC")
    front_cap: BoolProperty(name="Front Cap", default=True)
    back_cap: BoolProperty(name="Back Cap", default=True)
    width: FloatProperty(name="Bevel Width", default=0.001, min=0.0, unit='LENGTH', description="Alias: 1 mm")
    depth: FloatProperty(name="Bevel Depth", default=0.001, min=0.0, unit='LENGTH', description="Alias: 1 mm")
    result_depth: FloatProperty(name="Bevel Extrusion Depth", default=0.01, min=1e-6, unit='LENGTH',
                                description="Alias: 10 mm")
    flip: BoolProperty(name="Flip Direction", default=False,
                       description="Alias extrudes along the curve's right-hand normal (counter-clockwise: towards you)")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        from . import create_cage, rebuild_display, sc
        from .curveedit import _plane_normal, picked_curves, world
        from .curves import polynomial
        from .importing import TRIM_KEY
        from .surftools import _planar
        from .trimedge import curve, picked_with
        cs = picked_curves(context)
        edges = picked_with(context, cs)[0]
        if not cs and not edges:
            self.report({'INFO'}, "Bevel: pick planar curves or surface edges (an open one is closed by a line, as Alias)")
            return {'CANCELLED'}
        crvs = [world(o) for o in cs] + [curve(n, e) for n, e in edges]
        for i, c in enumerate(crvs):                            # an open arc (an edge of an imported part): as a cubic, as other tools take it
            if c[3] is not None and np.linalg.norm(np.subtract(c[2][0], c[2][-1])) > 1e-6 * float(np.ptp(np.array(c[2]), axis=0).max()):
                crvs[i] = polynomial(c, 3e-5)
        cs += [bpy.data.objects[n] for n, _e in edges]          # (for the names and collections)
        allp = np.vstack([np.array(sc.curve_polyline(c, 8)) for c in crvs])
        n = np.array(_plane_normal((3, [], [tuple(p) for p in allp[:: max(1, len(allp) // 300)]], None), context, self),
                     dtype=np.float64)
        n /= np.linalg.norm(n)
        polys3 = [np.array(sc.curve_polyline(c, 16)) for c in crvs]
        # Alias 2027.1 (alias_check/BEVEL_2027.md, D): every curve is bevelled on its own, a curve inside another
        # too (no holes): along its own right-hand normal, the offset outward, its own caps
        made, fronts, backs = [], {}, {}
        for i, (o, c) in enumerate(zip(cs, crvs)):
            d = n if _signed_area(polys3[i], n) > 0 else -n
            d = -d if self.flip else d
            away = 1.0 if _signed_area(polys3[i], d) > 0 else -1.0
            try:
                pieces, front, back = bevel_pieces(c, d, self.width, self.depth, self.result_depth, self.both_sides,
                                                   self.corner, away)
            except ValueError as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
                continue
            fronts[i], backs[i] = front, back
            for name, S in pieces:
                ob = create_cage(f"{o.name} {name}", S, list(o.users_collection))
                rebuild_display(ob)
                made.append(ob)
        # caps: each curve its own
        for i in sorted(fronts):
            for name, on, loops_ in (("FrontCap", self.front_cap, [fronts[i]]),
                                     ("BackCap", self.back_cap, [backs[i]])):
                if not on:
                    continue
                surf, _note, loops = _planar(sc, loops_)
                ob = create_cage(f"{cs[i].name} {name}", surf, list(cs[i].users_collection))
                ob[TRIM_KEY] = json.dumps({"loops": loops})
                rebuild_display(ob)
                made.append(ob)
        _select(context, made)
        if edges and made:
            from .edges import set_picked
            set_picked(context.scene, [])
        self.report({'INFO'}, f"Bevel: {len(made)} surface(s) from {len(cs)} curve(s)")
        return {'FINISHED'} if made else {'CANCELLED'}


# --------------------------------------------------------------------------- object edit

PLANES = [("X", "YZ plane (X = 0)", ""), ("Y", "XZ plane (Y = 0)", ""), ("Z", "XY plane (Z = 0)", "")]


def mirror_surface(s_world, plane, loops=None):
    """The mirror image of a world-space surface across the plane X, Y or Z = 0, its u reversed so the normals face
    outwards; its trim loops (uv) reflected with it. Returns (surface, loops)."""
    k = "XYZ".index(plane)
    H = _hull(s_world)
    H[:, :, k] *= -1
    m = reverse_u(_with_hull(s_world, H))
    if loops:
        ku = s_world[2]
        top = ku[0] + ku[-1]
        loops = [[(top - float(q[0]), float(q[1])) for q in reversed(lp)] for lp in loops]
    return m, loops


def same_look(ob, like):
    """The materials and the colour of `like` for its mirror image."""
    from . import display_child
    from .cadio import COLOR_MAT_KEY
    a, b = display_child(like), display_child(ob)
    ob.color = like.color
    if COLOR_MAT_KEY in like:
        ob[COLOR_MAT_KEY] = like[COLOR_MAT_KEY]
    if a is not None and b is not None:
        b.data.materials.clear()
        for mat in a.data.materials:
            b.data.materials.append(mat)


class SURFCORE_OT_mirror(_SEdit, bpy.types.Operator):
    """Mirrored Copy: mirror images of the picked surfaces and curves across a plane (trims, material and visual
    orientation too); with history they follow their originals live (Surfcore's own; Alias: Edit > Duplicate > Mirror, or Layer Symmetry)"""
    bl_idname = "surfcore.mirror"
    bl_label = "Mirrored Copy"
    plane: EnumProperty(name="Plane", items=PLANES, default="Y")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The mirror image follows its original when that changes; off: a "
                                             "plain copy")

    def execute(self, context):
        from . import rebuild_display
        from .curveedit import mirror_curve, new_curve, picked_curves, world
        from .importing import TRIM_KEY
        from .surftools import BUILD_KEY
        from .visual import OPPOSITE
        made = []
        for o in picked_curves(context):
            m = new_curve(context, o.name + " mirror", mirror_curve(world(o), self.plane), o)
            if self.create_history:
                m[BUILD_KEY] = json.dumps({"tool": "MIRROR", "curves": [o.name], "surfaces": [], "plane": self.plane})
            m["sc_mirror_of"] = o.name
            made.append(m)
        for o in picked_surfaces(context):
            if self.create_history:
                from .surftools import make_or_update
                spec = {"tool": "MIRROR", "curves": [], "surfaces": [o.name], "plane": self.plane}
                m = make_or_update(None, spec, o.name + " mirror", o.users_collection)
                if o.get(OPPOSITE):
                    m[OPPOSITE] = 1
                    rebuild_display(m)
            else:
                loops = json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None
                S, loops = mirror_surface(sworld(o), self.plane, loops)
                m = new_surface(context, o.name + " mirror", S, o, loops)
            same_look(m, o)
            m["sc_mirror_of"] = o.name
            made.append(m)
        _select(context, made)
        return {'FINISHED'} if made else {'CANCELLED'}


MIRROR_PLANES = [("YZ", "YZ", "Across the YZ plane (x = 0)"), ("XZ", "XZ", "Across the XZ plane (y = 0, Alias' default)"),
                 ("XY", "XY", "Across the XY plane (z = 0)")]
MIRROR_REVERSE = [("NONE", "None", "Keep the parametrisation (Alias' default)")] + FLIP_OPS


def _alias_coll_name(name):
    """Alias' name for a new node held as a collection (a shell): name, else name#2, name#3 ... (the first free)."""
    if bpy.data.collections.get(name) is None:
        return name
    k = 2
    while bpy.data.collections.get(f"{name}#{k}") is not None:
        k += 1
    return f"{name}#{k}"


def _alias_copy_name(name):
    """Alias' name for a copy: name#2, name#3 ... (the first free one)."""
    base = name.split("#")[0] if "#" in name and name.rsplit("#", 1)[1].isdigit() else name
    k = 2
    while object_named(f"{base}#{k}") is not None:
        k += 1
    return f"{base}#{k}"


class SURFCORE_OT_duplicate_mirror(bpy.types.Operator):
    """Edit > Duplicate > Mirror (Alias): mirrored copies of the picked curves and surfaces across a world plane; the
    CVs are reflected and the parametrisation is kept (Reverse Normals None), trims stay as they are"""
    bl_idname = "surfcore.duplicate_mirror"
    bl_label = "Duplicate Mirror"
    bl_options = {'REGISTER', 'UNDO'}
    plane: EnumProperty(name="Mirror Across", items=MIRROR_PLANES, default="XZ")
    reverse: EnumProperty(name="Reverse Normals", items=MIRROR_REVERSE, default="NONE")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import is_surface
        from .arrays import duplicate
        from .curveedit import picked_curves, replace_curve, world
        from . import symmodel
        k = {"YZ": 0, "XZ": 1, "XY": 2}[self.plane]
        T = np.diag([-1.0 if i == k else 1.0 for i in range(4)])
        made = []
        for o in picked_surfaces(context) + picked_curves(context):
            cp = duplicate(o)
            cp.name = _alias_copy_name(o.name)
            plane = symmodel.plane_of(o)
            if is_surface(o):
                s = sworld(o)
                P = np.array(s[6], dtype=np.float64)
                P[:, k] *= -1.0
                replace_surface(cp, (*s[:6], [tuple(p) for p in P], s[7]))
                symmodel.carry(cp, T, plane, False)
                if self.reverse != "NONE":
                    flip_surface(cp, self.reverse)
            else:
                deg, kn, pts, w = world(o)
                P = np.array(pts, dtype=np.float64)
                P[:, k] *= -1.0
                replace_curve(cp, (deg, kn, [tuple(p) for p in P], w))
                symmodel.carry(cp, T, plane, False)
            made.append(cp)
        if not made:
            self.report({'INFO'}, "Duplicate Mirror: pick curves or surfaces")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Duplicate Mirror: {len(made)} mirrored copy(ies) across {self.plane}")
        return {'FINISHED'}


def cv_frames(ob, idx, nearest=False):
    """surface_frames of a surface object, in its own space."""
    from . import surface_tuple
    return surface_frames(surface_tuple(ob), idx, nearest)


def surface_frames(s, idx, nearest=False):
    """Unit normal, U and V tangent of the surface tuple `s` at the Greville points of its CVs `idx` (nearest: at the surface points
    nearest to these CVs)."""
    d = dict(zip(("du", "dv", "ku", "kv", "nu", "nv"), s))
    gu = [sum(d["ku"][i + 1:i + d["du"] + 1]) / d["du"] for i in range(d["nu"])]
    gv = [sum(d["kv"][j + 1:j + d["dv"] + 1]) / d["dv"] for j in range(d["nv"])]
    uvs = [(gu[i // d["nv"]], gv[i % d["nv"]]) for i in idx] if not nearest else [_sc().surface_closest(s, tuple(s[6][i]))[:2] for i in idx]
    P, N = _sc().surface_eval(s, uvs)
    P, N = np.array(P, dtype=np.float64), np.array(N, dtype=np.float64)
    T = []
    for k, (u, v) in enumerate(uvs):
        e = 1e-5 * max(1.0, abs(d["ku"][-1] - d["ku"][0]))
        f = 1e-5 * max(1.0, abs(d["kv"][-1] - d["kv"][0]))
        u0, u1 = max(d["ku"][0], u - e), min(d["ku"][-1], u + e)
        v0, v1 = max(d["kv"][0], v - f), min(d["kv"][-1], v + f)
        Q = np.array(_sc().surface_eval(s, [(u0, v), (u1, v), (u, v0), (u, v1)])[0], dtype=np.float64)
        tu, tv = Q[1] - Q[0], Q[3] - Q[2]
        T.append((tu / (np.linalg.norm(tu) or 1.0), tv / (np.linalg.norm(tv) or 1.0)))
    return N, [t[0] for t in T], [t[1] for t in T]


class SURFCORE_OT_move_cv_normal(bpy.types.Operator):
    """Move CV Normal (Alias): drag the picked surface CVs along the surface normal (left mouse), along U
    (middle) or along V (right); the distance follows the horizontal mouse motion times Mouse sensitivity"""
    bl_idname = "surfcore.move_cv_normal"
    bl_label = "Move CV Normal"
    bl_options = {'REGISTER', 'UNDO'}
    sensitivity: FloatProperty(name="Mouse sensitivity", default=0.025, min=0.0001, soft_max=1.0,
                               description="Alias' option (default 0.025): millimetres x 10 per pixel of mouse "
                                           "motion (the scale is not compared with Alias)")
    direction: EnumProperty(name="Direction", items=[("N", "Normal", ""), ("U", "U", ""), ("V", "V", "")],
                            default="N")
    distance: FloatProperty(name="Distance", default=0.0, unit='LENGTH',
                            description="How far the CVs moved (the drag sets it; type to change it)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH'

    def _targets(self, context):
        import bmesh
        from . import is_surface
        out = []
        for ob in context.objects_in_mode:
            if not is_surface(ob):
                continue
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            sel = [v for v in bm.verts if v.select]
            if not sel:
                continue
            # the directions of the world surface (a Non-p Scale of the object turns its own normals), as local steps
            # that move the CVs one unit in the world
            N, TU, TV = surface_frames(sworld(ob), [v.index for v in sel])
            Mi = np.linalg.inv(np.array(ob.matrix_world, dtype=np.float64)[:3, :3])
            dirs = {"N": np.array(N) @ Mi.T, "U": np.array(TU) @ Mi.T, "V": np.array(TV) @ Mi.T}
            out.append((ob, bm, sel, np.array([tuple(v.co) for v in sel]), dirs))
        return out

    def _apply(self, targets, dist_world):
        import bmesh
        for ob, bm, sel, co0, dirs in targets:
            D = co0 + dirs[self.direction] * dist_world
            for v, c in zip(sel, D):
                v.co = c
            bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)

    def invoke(self, context, event):
        self.targets = self._targets(context)
        if not self.targets:
            self.report({'INFO'}, "Move CV Normal: pick surface CVs first")
            return {'CANCELLED'}
        self.x0 = None                     # the drag starts at the next button press in the view
        self.distance = 0.0
        from .prompts import running
        running(self, self._stop)          # another tool chosen: the CVs go back, as with Esc
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set("Move CV Normal: drag with the left (normal), middle (U) or right (V) "
                                          "mouse button; Esc: cancel")
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from .units import mm_per_unit
        from .prompts import _viewport_at, stopped
        buttons = {"LEFTMOUSE": "N", "MIDDLEMOUSE": "U", "RIGHTMOUSE": "V"}
        if stopped(self):                  # another tool was chosen
            return {'CANCELLED'}
        if event.type == 'ESC' or (self.x0 is None and event.type in ('RET', 'NUMPAD_ENTER')):
            self._apply(self.targets, 0.0)
            self._end(context)
            return {'CANCELLED'}
        if self.x0 is None:
            if event.type in buttons and event.value == 'PRESS' and _viewport_at(context, event) is None:
                return {'PASS_THROUGH'}    # the palette, headers, other areas stay usable
            if event.type in buttons and event.value == 'PRESS':
                self.x0 = event.mouse_x
                self.direction = buttons[event.type]
                self.button = event.type
                return {'RUNNING_MODAL'}
            return {'RUNNING_MODAL'} if event.type in buttons else {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            mm = (event.mouse_x - self.x0) * self.sensitivity * 10.0
            self.distance = mm / mm_per_unit(context.scene)
            self._apply(self.targets, self.distance)
            if context.area:
                context.area.header_text_set(f"Move CV Normal ({self.direction}): {mm:.4f} mm")
            return {'RUNNING_MODAL'}
        if event.type == self.button and event.value == 'RELEASE':
            self._end(context)
            return {'FINISHED'}
        return {'RUNNING_MODAL'}

    def _end(self, context):
        context.workspace.status_text_set(None)
        if context.area:
            context.area.header_text_set(None)

    def _stop(self, context):
        try:
            self._apply(self.targets, 0.0)
        except (ReferenceError, ValueError):
            pass
        self._end(context)

    def execute(self, context):
        targets = self._targets(context)
        self._apply(targets, self.distance)
        self.report({'INFO'}, f"{sum(len(t[2]) for t in targets)} CVs moved")
        return {'FINISHED'}


PROP_MOD_KEY = "sc_prop_mod"


def prop_mod_weights(nu, nv, i0, j0, prec_u, succ_u, prec_v, succ_v, fall_u, fall_v):
    """Alias' Proportional Mod (alias_check/TRANSFORM_2027.md): the k-th CV before / after the primary one along
    a direction with n CVs counted (Preceding# / Succeeding#) moves by (1 - k / (n + 1)) ** Falloff of the primary
    CV's motion (measured: n = 3, Falloff 1 and 2, exact). Both directions: the product of the two weights
    (not measured). Returns {(i, j): weight}, the primary CV included with 1."""
    def side(n, k, f):
        return (1.0 - k / (n + 1.0)) ** f
    wu = {0: 1.0}
    for k in range(1, prec_u + 1):
        wu[-k] = side(prec_u, k, fall_u)
    for k in range(1, succ_u + 1):
        wu[k] = side(succ_u, k, fall_u)
    wv = {0: 1.0}
    for k in range(1, prec_v + 1):
        wv[-k] = side(prec_v, k, fall_v)
    for k in range(1, succ_v + 1):
        wv[k] = side(succ_v, k, fall_v)
    out = {}
    for a, x in wu.items():
        for b, y in wv.items():
            i, j = i0 + a, j0 + b
            if 0 <= i < nu and 0 <= j < nv and x * y > 0:
                out[(i, j)] = x * y
    return out


def prop_mod_targets(ob, index, settings):
    """{vertex index: weight} of a curve's or surface's cage for the primary CV `index`."""
    from . import is_surface
    if is_surface(ob):
        from . import surf_def
        d = surf_def(ob)
        nu, nv = d["nu"], d["nv"]
        i0, j0 = divmod(index, nv)
    else:
        nu, nv, i0, j0 = len(ob.data.vertices), 1, index, 0
    w = prop_mod_weights(nu, nv, i0, j0, settings["prec_u"], settings["succ_u"],
                         settings["prec_v"] if nv > 1 else 0, settings["succ_v"] if nv > 1 else 0,
                         settings["fall_u"], settings["fall_v"])
    return {i * nv + j: x for (i, j), x in w.items()}


class SURFCORE_OT_prop_mod(bpy.types.Operator):
    """Proportional Mod (Alias): the primary CV (the one picked) moves, its neighbours along U and V follow
    with a falloff; also while dragging CVs with the Move tool, until switched off"""
    bl_idname = "surfcore.prop_mod"
    bl_label = "Proportional Mod"
    bl_options = {'REGISTER', 'UNDO'}

    use: BoolProperty(name="Proportional Mod on", default=True,
                      description="CV drags with the Move tool move the neighbours too")
    fall_u: FloatProperty(name="Falloff - U", default=1.0, min=0.0, soft_max=10.0)
    fall_v: FloatProperty(name="Falloff - V", default=1.0, min=0.0, soft_max=10.0)
    prec_u: IntProperty(name="Preceding# - U", default=0, min=0, soft_max=50)
    prec_v: IntProperty(name="Preceding# - V", default=0, min=0, soft_max=50)
    succ_u: IntProperty(name="Succeeding# - U", default=0, min=0, soft_max=50)
    succ_v: IntProperty(name="Succeeding# - V", default=0, min=0, soft_max=50)
    move: FloatVectorProperty(name="Move", size=3, default=(0.0, 0.0, 0.0), subtype='TRANSLATION', unit='LENGTH',
                              description="Move the primary CV by this much (world); its neighbours follow")

    def settings(self):
        return {"use": self.use, "fall_u": self.fall_u, "fall_v": self.fall_v, "prec_u": self.prec_u,
                "prec_v": self.prec_v, "succ_u": self.succ_u, "succ_v": self.succ_v}

    def invoke(self, context, event):
        old = context.scene.get(PROP_MOD_KEY)
        if old:
            old = json.loads(old)
            for k, v in old.items():
                if k != "use":
                    setattr(self, k, v)
            if not any(self.move):
                self.use = not old.get("use", False)      # the palette button switches it on and off
        return self.execute(context)

    def execute(self, context):
        import bmesh
        from mathutils import Vector
        context.scene[PROP_MOD_KEY] = json.dumps(self.settings())
        if not any(self.move) or context.mode != 'EDIT_MESH':
            self.report({'INFO'}, "Proportional Mod " + ("on: drag a CV with the Move tool" if self.use else "off"))
            return {'FINISHED'}
        done = 0
        for ob in context.objects_in_mode:
            bm = bmesh.from_edit_mesh(ob.data)
            sel = [v for v in bm.verts if v.select]
            if len(sel) != 1:
                continue
            bm.verts.ensure_lookup_table()
            Mi = ob.matrix_world.inverted().to_3x3()
            d = Mi @ Vector(self.move)
            for idx, w in prop_mod_targets(ob, sel[0].index, self.settings()).items():
                bm.verts[idx].co += d * w
            bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)
            done += 1
        if not done:
            self.report({'INFO'}, "Proportional Mod: pick the primary CV (one CV)")
        return {'FINISHED'}


class SURFCORE_OT_set_pivot(bpy.types.Operator):
    """Set Pivot: the pivot of the picked objects to the 3D cursor, the first CV, or the world origin"""
    bl_idname = "surfcore.set_pivot"
    bl_label = "Set Pivot"
    bl_options = {'REGISTER', 'UNDO'}
    to: EnumProperty(name="To", items=[("CURSOR", "3D cursor", ""), ("FIRST", "First CV", ""),
                                       ("ORIGIN", "World origin", "")], default="CURSOR")

    def execute(self, context):
        from mathutils import Matrix, Vector
        from . import cage_points, is_surface, set_cage_points, to_local, to_world
        from .curves import is_sc_curve
        for ob in context.selected_objects:
            if not (is_surface(ob) or is_sc_curve(ob)):
                continue
            pts_w = to_world(ob, cage_points(ob))
            target = {"CURSOR": Vector(context.scene.cursor.location), "FIRST": Vector(pts_w[0]),
                      "ORIGIN": Vector((0, 0, 0))}[self.to]
            pivot_to(ob, target)
        return {'FINISHED'}


def pivot_to(ob, target):
    """Put a Surfcore curve's or surface's pivot (its origin) at the world point `target`; the CVs stay
    where they are in world space."""
    from mathutils import Vector
    from . import cage_points, set_cage_points, to_local, to_world
    pts_w = to_world(ob, cage_points(ob))
    M = ob.matrix_world.copy()
    M.translation = Vector(target)
    ob.matrix_world = M
    set_cage_points(ob, to_local(ob, pts_w))
    _refresh(ob)


def cv_centre(ob):
    """Alias' Center Pivot: the plain average of the CVs in world space (alias_check/TRANSFORM_2027.md)."""
    from . import cage_points, to_world
    return tuple(np.mean(np.array(to_world(ob, cage_points(ob)), dtype=np.float64), axis=0))


def _refresh(ob):
    from . import is_surface, rebuild_display
    from .curves import is_sc_curve, rebuild_display as crv_display
    if is_surface(ob):
        rebuild_display(ob)
    elif is_sc_curve(ob):
        crv_display(ob)


def zero_transforms(obs):
    """Alias: translation, rotation and scale go to zero, the CVs keep their world positions and the pivot stays where it was
    (alias_check/TRANSFORM_2027.md). Returns the names of the curves and surfaces it changed."""
    from mathutils import Matrix
    from . import cage_points, is_surface, set_cage_points, to_local, to_world
    from .curves import is_sc_curve
    done = []
    for ob in obs:
        if not (is_surface(ob) or is_sc_curve(ob)):
            continue
        M = ob.matrix_world.copy()
        pts_w = to_world(ob, cage_points(ob))
        ob.matrix_world = Matrix.Translation(M.translation)
        set_cage_points(ob, to_local(ob, pts_w))
        _refresh(ob)
        if max(abs(M[i][j] - (i == j)) for i in range(3) for j in range(3)) > 1e-7:
            done.append(ob.name)
    return done


class SURFCORE_OT_zero_transforms(bpy.types.Operator):
    """Zero Transforms: keep the shape and the pivot, reset rotate and scale (the CVs carry the transform)"""
    bl_idname = "surfcore.zero_transforms"
    bl_label = "Zero Transforms"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        zero_transforms(context.selected_objects)
        return {'FINISHED'}


GM_AXES = [("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")]


def _inverse_arc(S, along_u, fixed, frac, n=200):
    """The parameter at which the isoparm through `fixed` has covered `frac` of its arc length."""
    sc = _sc()
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    lo, hi = (ku[du], ku[-du - 1]) if along_u else (kv[dv], kv[-dv - 1])
    ts = np.linspace(lo, hi, n + 1)
    P = np.array(sc.surface_eval(S, [(float(t), fixed) if along_u else (fixed, float(t)) for t in ts])[0])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    if s[-1] <= 1e-300:
        return float(lo + frac * (hi - lo))
    k = int(np.clip(np.searchsorted(s / s[-1], frac) - 1, 0, n - 1))
    sub = np.linspace(ts[k], ts[k + 1], 65)            # a finer table inside the interval that holds the share
    q = np.array(sc.surface_eval(S, [(float(t), fixed) if along_u else (fixed, float(t)) for t in sub])[0])
    sl = s[k] + np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    return float(np.interp(frac * s[-1], sl, sub))


def map_point(S, fx, fy, mode):
    """(u, v) on S for the fractions (fx, fy) of the map range: Parameter Base: of the parameter range; Arc Length
    Base: of the arc length along the U isoparm (at v) and the V isoparm (at u), solved together."""
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    u, v = u0 + fx * (u1 - u0), v0 + fy * (v1 - v0)
    if mode != "ARC_LENGTH":
        return u, v
    for _ in range(12):
        u_new = _inverse_arc(S, True, v, fx)
        v_new = _inverse_arc(S, False, u_new, fy)
        done = abs(u_new - u) + abs(v_new - v) < 1e-10 * max(u1 - u0, v1 - v0)
        u, v = u_new, v_new
        if done:
            break
    return u, v


def geometry_map(S, crv, opts):
    """Geometry Mapping of one world-space curve onto the surface S: (points, (u, v) polyline, uv curve), or None
    when a CV lies outside the map range (Alias builds nothing then). opts: iu / iv (world axes of U / V), min / max
    (the map range on them), type PARAMETER / ARC_LENGTH, samples (per span)."""
    sc = _sc()
    deg, knots, cvs, w = crv
    (mu, mv), (xu, xv) = opts["min"], opts["max"]
    ru, rv = xu - mu, xv - mv
    if abs(ru) < 1e-15 or abs(rv) < 1e-15:
        raise ValueError("Map Min and Max must differ")
    fr = [((float(c[opts["iu"]]) - mu) / ru, (float(c[opts["iv"]]) - mv) / rv) for c in cvs]
    if any(not (-1e-9 <= a <= 1 + 1e-9 and -1e-9 <= b <= 1 + 1e-9) for a, b in fr):
        return None
    uvc = [map_point(S, min(max(a, 0.0), 1.0), min(max(b, 0.0), 1.0), opts["type"]) for a, b in fr]
    crv_uv = (deg, list(knots), [(float(u), float(v), 0.0) for u, v in uvc], w)
    poly = sc.curve_polyline(crv_uv, int(opts["samples"]))
    uv = [(float(q[0]), float(q[1])) for q in poly]
    pts, _n = sc.surface_eval(S, uv)
    return pts, uv, [deg, list(knots), [list(c[:2]) for c in crv_uv[2]], list(w) if w else None]


def update_geometry_map(ob, spec):
    """History of Geometry Mapping: the curve mapped again onto the surface (both may have changed)."""
    from .curveedit import replace_curve, world
    src, surf = object_named(spec["curves"][0]), object_named(spec["surfaces"][0])
    if src is None or surf is None:
        raise ValueError("the mapped curve or the surface is missing")
    res = geometry_map(sworld(surf), world(src), spec)
    if res is None:
        raise ValueError(f"{src.name} lies outside the map range now")
    pts, uv, uv_curve = res
    tol = max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    replace_curve(ob, cos_fit(pts, tol))
    st = json.loads(ob[COS_KEY]) if COS_KEY in ob else {"surface": surf.name}
    st.update(surface=surf.name, uv=[list(p) for p in uv], uv_curve=uv_curve)
    ob[COS_KEY] = json.dumps(st)


class SURFCORE_OT_geometry_mapping(bpy.types.Operator):
    """Geometry Mapping (Alias): curves onto a surface like a texture: each CV's coordinates along the chosen axes,
    as a share of the Map Min .. Max range, become its place in the surface's parameter range (Parameter Base) or
    along its isoparms' arc length (Arc Length Base); the results are curves on surface"""
    bl_idname = "surfcore.geometry_mapping"
    bl_label = "Geometry Mapping"
    bl_options = {'REGISTER', 'UNDO'}
    surface_u: EnumProperty(name="Surface U", items=GM_AXES, default="X",
                            description="The world axis that runs along the surface's U")
    surface_v: EnumProperty(name="Surface V", items=GM_AXES, default="Y",
                            description="The world axis that runs along the surface's V")
    mapping_type: EnumProperty(name="Mapping Type", items=[
        ("PARAMETER", "Parameter Base", "The map range onto the surface's parameter range"),
        ("ARC_LENGTH", "Arc Length Base", "The map range onto the arc length of the surface's isoparms")],
        default="PARAMETER")
    map_min_u: FloatProperty(name="Map Min Axis U", default=0.0, unit='LENGTH',
                             description="This coordinate goes to the start of U")
    map_min_v: FloatProperty(name="V", default=0.0, unit='LENGTH', description="This coordinate goes to the start of V")
    map_max_u: FloatProperty(name="Map Max Axis U", default=0.01, unit='LENGTH',
                             description="This coordinate goes to the end of U")
    map_max_v: FloatProperty(name="V", default=0.01, unit='LENGTH', description="This coordinate goes to the end of V")
    samples: IntProperty(name="Samples per span", default=64, min=4, max=400,
                         description="Points per span of the (u, v) polyline kept for trimming")
    history: BoolProperty(name="Create History", default=True,
                          description="The mapped curves follow when the curves or the surface change (Alias' "
                                      "Create History)")

    def draw(self, context):
        lay = self.layout
        lay.row().prop(self, "surface_u", expand=True)
        lay.row().prop(self, "surface_v", expand=True)
        lay.prop(self, "mapping_type", expand=True)
        row = lay.row(align=True)
        row.prop(self, "map_min_u")
        row.prop(self, "map_min_v")
        row = lay.row(align=True)
        row.prop(self, "map_max_u")
        row.prop(self, "map_max_v")
        lay.prop(self, "samples")
        lay.prop(self, "history")

    def execute(self, context):
        from .curveedit import picked_curves, world
        cs, ss = picked_curves(context), picked_surfaces(context)
        if not cs or len(ss) != 1:
            self.report({'INFO'}, "Geometry Mapping: pick the surface and the curves to map onto it")
            return {'CANCELLED'}
        sc = _sc()
        S = sworld(ss[0])
        ax = {"X": 0, "Y": 1, "Z": 2}
        iu, iv = ax[self.surface_u], ax[self.surface_v]
        ru, rv = self.map_max_u - self.map_min_u, self.map_max_v - self.map_min_v
        if abs(ru) < 1e-15 or abs(rv) < 1e-15:
            self.report({'WARNING'}, "Geometry Mapping: Map Min and Max must differ")
            return {'CANCELLED'}
        made, outside = [], []
        opts = {"iu": iu, "iv": iv, "min": [self.map_min_u, self.map_min_v], "max": [self.map_max_u, self.map_max_v],
                "type": self.mapping_type, "samples": self.samples}
        for o in cs:
            res = geometry_map(S, world(o), opts)
            if res is None:
                outside.append(o.name)               # Alias builds nothing for a curve outside the map range
                continue
            pts, uv, uv_curve = res
            ob = _make_cos(context, f"{o.name} mapped", pts, uv, ss[0])
            st = json.loads(ob[COS_KEY])
            st["uv_curve"] = uv_curve
            ob[COS_KEY] = json.dumps(st)
            if self.history:
                from .surftools import BUILD_KEY
                ob[BUILD_KEY] = json.dumps(dict(opts, tool="GEOMAP", curves=[o.name], surfaces=[ss[0].name]))
            made.append(ob)
        if made:
            _select(context, made)
        msg = f"Geometry Mapping: {len(made)} curve(s) on {ss[0].name}"
        if outside:
            msg += f"; outside the map range (not mapped): {', '.join(outside)}"
        self.report({'INFO'} if made else {'WARNING'}, msg)
        return {'FINISHED'} if made or not getattr(self, "sc_reopen", "") else {'CANCELLED'}      # (the options stay, for another map range)


class SURFCORE_OT_set_local_axes(bpy.types.Operator):
    """Set Local Axes (Alias): turn the local axes of the picked objects; the geometry stays where it is"""
    bl_idname = "surfcore.set_local_axes"
    bl_label = "Set Local Axes"
    bl_options = {'REGISTER', 'UNDO'}
    # Alias' Method: Interactive (default: typed angles), Object, Reset (alias_check/TRANSFORM_2027.md); View and
    # Construction Plane are Surfcore's additions
    align: EnumProperty(name="Method", items=[
        ("INTERACTIVE", "Interactive", "Turn the local axes by the angles (degrees, X Y Z order)"),
        ("OBJECT", "Object", "The axes of the last picked object (the others take them)"),
        ("WORLD", "Reset", "Back to the world axes"),
        ("VIEW", "View", "X right, Y up, Z toward you in the view"),
        ("CPLANE", "Construction Plane", "The construction plane's axes")],
        default="INTERACTIVE")
    angles: FloatVectorProperty(name="Rotation", size=3, default=(0.0, 0.0, 0.0), subtype='XYZ',
                                description="Interactive: Alias' 'Local Axes ROTATION amount (x, y, z)' in degrees")
    sc_view_rot: bpy.props.FloatVectorProperty(size=4, default=(1.0, 0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        rv3d = getattr(context, "region_data", None)
        if rv3d is not None:
            self.sc_view_rot = tuple(rv3d.view_rotation)
        return self.execute(context)

    def execute(self, context):
        from mathutils import Matrix, Quaternion
        from . import is_surface
        from .curves import is_sc_curve
        from .curveedit import replace_curve, world
        if self.align == "VIEW":
            R = Quaternion(self.sc_view_rot).to_matrix()
        elif self.align == "CPLANE":
            from .evaluate import CPLANE_KEY
            m = context.scene.get(CPLANE_KEY)
            if not m:
                self.report({'INFO'}, "Set Local Axes: no construction plane is set")
                return {'CANCELLED'}
            R = Matrix([list(m)[r * 4:r * 4 + 4] for r in range(4)]).to_3x3().normalized()
        elif self.align == "OBJECT":
            ref = context.view_layer.objects.active
            if ref is None or ref.get("sc_display"):
                self.report({'INFO'}, "Set Local Axes (Object): pick the objects, the reference last")
                return {'CANCELLED'}
            R = ref.matrix_world.to_3x3().normalized()
        else:
            R = Matrix.Identity(3)
        done = 0
        obs = [o for o in context.selected_objects if not o.get("sc_display")]
        if self.align == "OBJECT":
            obs = [o for o in obs if o != context.view_layer.objects.active]
        for ob in obs:
            loc = ob.matrix_world.translation.copy()
            if self.align == "INTERACTIVE":
                from mathutils import Euler
                R = ob.matrix_world.to_3x3().normalized() @ Euler(
                    [np.radians(a) for a in self.angles], 'XYZ').to_matrix()
            new = R.to_4x4()
            new.translation = loc
            if is_sc_curve(ob):
                crv = world(ob)
                ob.matrix_world = new
                replace_curve(ob, crv)
            elif is_surface(ob):
                S = sworld(ob)
                ob.matrix_world = new
                replace_surface(ob, S)
            elif ob.type == 'MESH':
                old = ob.matrix_world.copy()
                ob.matrix_world = new
                ob.data.transform(new.inverted() @ old)
                ob.data.update()
            else:
                ob.matrix_world = new @ Matrix.Diagonal(ob.matrix_world.to_scale()).to_4x4()
            done += 1
        self.report({'INFO'}, f"Set Local Axes ({self.align.title()}): {done} object(s)")
        return {'FINISHED'}



def rotational_scale_points(P, pivot, axis, ref, s):
    """Turn every point about the axis through `pivot` so its angle from the half-plane toward `ref`
    is multiplied by `s` (Alias' Rotational Scale). Heights along the axis and radii stay."""
    P = np.asarray(P, dtype=np.float64)
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    e1 = np.asarray(ref, dtype=np.float64) - np.asarray(pivot, dtype=np.float64)
    e1 = e1 - a * (e1 @ a)
    if np.linalg.norm(e1) < 1e-12:
        raise ValueError("the reference point lies on the axis")
    e1 = e1 / np.linalg.norm(e1)
    e2 = np.cross(a, e1)
    d = P - np.asarray(pivot, dtype=np.float64)
    h = d @ a
    x, y = d @ e1, d @ e2
    r = np.hypot(x, y)
    th = np.arctan2(y, x) * s
    return np.asarray(pivot) + np.outer(h, a) + np.outer(r * np.cos(th), e1) + np.outer(r * np.sin(th), e2)


def _span_mids(k, deg, n):
    """n parameters per span, at the middles of n equal parts of it."""
    br = sorted(set(float(x) for x in k[deg:len(k) - deg]))
    return np.concatenate([lo + (hi - lo) * (np.arange(n) + 0.5) / n for lo, hi in zip(br, br[1:])])


def _clamped(k, deg):
    return len(k) > 2 * deg + 1 and k[0] == k[deg] and k[-1] == k[-deg - 1]


def _plain(w):
    return w is None or all(abs(float(x) - 1.0) < 1e-12 for x in w)


def refit_curve_transformed(deg, k, P, fn, per_span=None):
    """As Alias' Rotational Scale (alias_check/ROTATIONAL_SCALE_2027.md): the curve's points transformed and the
    curve fitted to them again on its own knots, the ends kept (CVs moved one by one bend it differently). Alias'
    rule, exact (its CVs within 5e-8 mm for degrees 2, 3 and 5): degree + 1 points per span at the middles of equal
    parts of the span, least squares with the end CVs on the transformed ends."""
    from .curveedit import basis_matrix
    P = np.asarray(P, dtype=np.float64)
    if not _clamped(list(k), deg) or len(P) <= deg:
        return fn(P)
    B = basis_matrix(list(k), deg, _span_mids(k, deg, per_span or deg + 1))
    ends = fn(P[[0, -1]])
    Q = fn(B @ P)
    c = np.zeros_like(P)
    c[0], c[-1] = ends[0], ends[1]
    if len(P) > 2:
        rhs = Q - np.outer(B[:, 0], c[0]) - np.outer(B[:, -1], c[-1])
        c[1:-1] = np.linalg.lstsq(B[:, 1:-1], rhs, rcond=None)[0]
    return c


def refit_surface_transformed(S, fn):
    """The same for a surface, Alias' rule, exact (2026-12-16: its CVs within 6e-8 mm for bicubics of 1 x 1, 2 x 1 and
    2 x 2 spans and degrees 5 x 3 and 3 x 1): one least-squares fit of all CVs but the corners (these on the
    transformed corners) to (degree + 1) x (degree + 1) points per span, at the middles of equal parts of the span,
    and 2 x degree points per span on each of the four edges, all weighted alike."""
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv = S[:6]
    ku, kv = list(ku), list(kv)
    P = np.asarray(S[6], dtype=np.float64).reshape(nu, nv, 3)
    if not (_clamped(ku, du) and _clamped(kv, dv)):
        return fn(P.reshape(-1, 3))
    Bu, Bv = (basis_matrix(q, d, _span_mids(q, d, d + 1)) for q, d in ((ku, du), (kv, dv)))
    Eu, Ev = (basis_matrix(q, d, _span_mids(q, d, 2 * d)) for q, d in ((ku, du), (kv, dv)))
    G = fn(dense.grid(Bu, Bv, P).reshape(-1, 3)).reshape(len(Bu), len(Bv), 3)
    Gu = [fn(Eu @ P[:, j]) for j in (0, -1)]                # the edges along U (v start, v end)
    Gv = [fn(Ev @ P[i]) for i in (0, -1)]
    C = np.zeros_like(P)
    cor = np.ix_([0, -1], [0, -1])
    C[cor] = fn(P[cor].reshape(-1, 3)).reshape(2, 2, 3)

    free = np.ones((nu, nv, 1))
    free[cor] = 0.0

    def rhs(G, Gu, Gv, C):
        """Basis functions times what C leaves of the samples (the corners' rows empty: they are fixed)."""
        R = np.einsum("ia,ijk,jb->abk", Bu, G - np.einsum("ia,abk,jb->ijk", Bu, C, Bv, optimize=True), Bv, optimize=True)
        for q, j in enumerate((0, -1)):
            R[:, j] += Eu.T @ (Gu[q] - Eu @ C[:, j])
        for q, i in enumerate((0, -1)):
            R[i] += Ev.T @ (Gv[q] - Ev @ C[i])
        return R * free

    # conjugate gradients, preconditioned with the fit of the inner samples plus the edges (a product of the two
    # directions); its error is far below Alias' rounding
    pre = [np.linalg.inv(B.T @ B + np.diag([1.0] + [0.0] * (B.shape[1] - 2) + [1.0])) for B in (Bu, Bv)]
    zero = (np.zeros_like(G), [np.zeros_like(g) for g in Gu], [np.zeros_like(g) for g in Gv])
    R = rhs(G, Gu, Gv, C)
    r0 = float(np.abs(R).max())
    d = np.zeros_like(C)
    rz = np.ones(3)
    for _ in range(400):
        Z = np.einsum("ia,abk,jb->ijk", pre[0], R, pre[1], optimize=True) * free
        rz, last = (R * Z).sum((0, 1)), rz
        if not float(np.abs(R).max()) > 1e-13 * r0:
            break
        d = Z + d * (rz / np.where(last > 0, last, 1.0))
        A = -rhs(*zero, d)
        dA = (d * A).sum((0, 1))
        step = np.where(dA > 0, rz / np.where(dA > 0, dA, 1.0), 0.0)
        C += step * d
        R -= step * A
    return C.reshape(-1, 3)


RS_PIXELS_PER_UNIT = 2560.0    # Rotational Scale: pixels dragged right + up for a scale change of 1 (Alias 2027.1, any zoom)


def rs_dragged_scale(s0, m0, m1):
    """Rotational Scale's value after a drag from m0 to m1 (region pixels): right and up add to it (Alias)."""
    return round(s0 + ((m1[0] - m0[0]) + (m1[1] - m0[1])) / RS_PIXELS_PER_UNIT, 4)


def _rs_draw(op):
    """Rotational Scale in the view: the pivot (a cross), the base axis to the second point (or to the mouse)."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Vector
    from .curves import _region_point
    try:
        region, rv3d = op._region, op._rv3d
        if bpy.context.region != region:
            return
        lines = []
        if op._stage >= 1:
            c = _region_point(region, rv3d, Vector(op.pivot))
            if c is None:
                return
            lines += [(c.x - 8, c.y - 8), (c.x + 8, c.y + 8), (c.x - 8, c.y + 8), (c.x + 8, c.y - 8)]
            end = _region_point(region, rv3d, Vector(op.reference)) if op._stage == 2 else \
                (Vector(op._mouse) if op._mouse else None)
            if end is not None:
                lines += [(c.x, c.y), (end.x, end.y)]
        if not lines:
            return
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        sh.uniform_float("viewportSize", (region.width, region.height))
        sh.uniform_float("lineWidth", 1.5)
        sh.uniform_float("color", (1.0, 0.9, 0.2, 1.0))
        batch_for_shader(sh, 'LINES', {"pos": [(a, b, 0.0) for a, b in lines]}).draw(sh)
    except (AttributeError, ReferenceError):
        pass


class SURFCORE_OT_rotational_scale(bpy.types.Operator):
    """Rotational Scale (Alias Transform palette): scale the picked curves and surfaces rotationally about an axis
    through the pivot: each point's angle from the reference direction is multiplied by Scale (or by the
    ratio of Number of Divisions, e.g. a 5-spoke sector into a 6-spoke one), heights and radii stay; the curve or
    surface is fitted to the moved points on its own knots (as Alias). From the palette, as Alias 2027.1 in an
    orthographic view: click (or type) the pivot, then the second point for the base axis, then drag with the left
    button or type the scale; Enter ends, Esc puts the objects back"""
    bl_idname = "surfcore.rotational_scale"
    bl_label = "Rotational Scale"
    bl_options = {'REGISTER', 'UNDO'}
    mode: EnumProperty(name="Type of input", items=[("SCALE", "Scale", "Multiply the angles by Scale"),
                                            ("DIVISIONS", "Number Of Divisions",
                                             "Change a sector of a wheel with From divisions into one with To")],
                       default="SCALE")
    scale: FloatProperty(name="Scale", default=1.0, min=-100.0, max=100.0)
    div_from: bpy.props.IntProperty(name="From", default=5, min=1)
    div_to: bpy.props.IntProperty(name="To", default=6, min=1)
    pivot: bpy.props.FloatVectorProperty(name="Pivot", size=3, subtype='TRANSLATION', unit='LENGTH',
                                         description="Centre of the rotational scale (start: the 3D cursor)")
    axis: EnumProperty(name="Axis", items=[("VIEW", "View", "Along the view direction"), ("X", "X", ""),
                                           ("Y", "Y", ""), ("Z", "Z", "")], default="VIEW")
    reference: bpy.props.FloatVectorProperty(name="Reference Point", size=3, subtype='TRANSLATION', unit='LENGTH',
                                             description="Angles are measured from the direction toward this point "
                                                         "(start: the middle of the picked CVs)")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 1.0), options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "mode")
        if self.mode == "SCALE":
            col.prop(self, "scale")
        else:
            row = col.row(align=True)
            row.prop(self, "div_from")
            row.prop(self, "div_to")
        col.prop(self, "axis")
        col.prop(self, "pivot")
        col.prop(self, "reference")

    def _objects(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        return [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]

    def invoke(self, context, event):
        from .curveedit import world
        from .curves import is_sc_curve
        rv3d = getattr(context, "region_data", None)
        if rv3d is None and context.area is not None and context.area.type == 'VIEW_3D':
            rv3d = context.space_data.region_3d          # started from the palette (the sidebar)
        if rv3d is not None:
            from mathutils import Vector
            self.sc_view = tuple(rv3d.view_rotation @ Vector((0.0, 0.0, 1.0)))
        self.pivot = tuple(context.scene.cursor.location)
        obs = self._objects(context)
        if obs:
            P = np.vstack([np.array(world(o)[2] if is_sc_curve(o) else sworld(o)[6]) for o in obs])
            self.reference = tuple(P.mean(axis=0))
        if rv3d is None or context.area is None or context.area.type != 'VIEW_3D':
            return self.execute(context)
        # Alias 2027.1: the pivot and the second point are placed in the view, then the scale is dragged or typed
        panes = [r for r in context.area.regions if r.type == 'WINDOW']
        self._panes = len(panes) > 1 and context.region_data is None        # Four Panes, from the palette: the first click says in which one
        if self._panes:
            rv3d = next((r.data for r in panes if not r.data.is_perspective), rv3d)
        if rv3d.is_perspective:
            self.report({'WARNING'}, "Rotational scale must be performed in an orthographic window.")
            return {'CANCELLED'}
        if not obs:
            self.report({'INFO'}, "Rotational Scale: pick curves or surfaces first")
            return {'CANCELLED'}
        self.mode, self.axis, self.scale = "SCALE", "VIEW", 1.0
        region = context.region if context.region and context.region.type == 'WINDOW' else next((r for r in panes if r.data == rv3d), None)
        self._region, self._rv3d = region, rv3d
        self._orig = {o.name: (is_sc_curve(o), world(o) if is_sc_curve(o) else sworld(o)) for o in obs}
        self._stage, self._typed, self._drag, self._mouse = 0, "", None, None
        self._handle = bpy.types.SpaceView3D.draw_handler_add(_rs_draw, (self,), 'WINDOW', 'POST_PIXEL')
        from .prompts import running
        running(self, self._stop)          # another tool chosen: the objects go back, as with Esc
        context.window_manager.modal_handler_add(self)
        self._status(context)
        return {'RUNNING_MODAL'}

    PROMPTS = ("Position the initial pivot location for rotational scale.",
               "Position the second point to determine base axis for rotational scale.",
               "Current scale: {:.4f}  Adjust scale factor (drag with the left button or type it) OR move the pivot "
               "point (type x y z) - Enter: done")

    def _status(self, context):
        from .prompts import set_status
        t = self.PROMPTS[self._stage].format(self.scale)
        extra = "  (Alt: grid  Ctrl: point  Ctrl+Alt: curve; or type x y z + Enter)" if self._stage < 2 else ""
        set_status(context, t + (f"   > {self._typed}" if self._typed else "") + extra)
        context.area.tag_redraw() if context.area else None

    def _mouse_region(self, event):
        return (event.mouse_x - self._region.x, event.mouse_y - self._region.y)

    def _live(self, context):
        """Apply the current scale to the originals (the pick-time geometry)."""
        from .curveedit import replace_curve
        axis = tuple(self.sc_view)
        for name, (is_c, data) in self._orig.items():
            o = object_named(name)
            if o is None:
                continue
            fn = lambda X: rotational_scale_points(X, self.pivot, axis, self.reference, self.scale)  # noqa: E731
            if is_c:
                deg, k, P, w = data
                Q = refit_curve_transformed(deg, k, P, fn) if _plain(w) else fn(P)
                replace_curve(o, (deg, k, [tuple(map(float, q)) for q in Q], w))
            else:
                Q = refit_surface_transformed(data, fn) if _plain(data[7]) else fn(data[6])
                replace_surface(o, (*data[:6], [tuple(map(float, q)) for q in Q], data[7]))

    def _restore(self, context):
        from .curveedit import replace_curve
        for name, (is_c, data) in self._orig.items():
            o = object_named(name)
            if o is not None:
                (replace_curve(o, data) if is_c else replace_surface(o, data))

    def _stop(self, context):
        self._restore(context)
        self._end(context)

    def _end(self, context):
        from .prompts import set_status
        if getattr(self, "_handle", None) is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self._handle, 'WINDOW')
            self._handle = None
        set_status(context, None)
        if context.area:
            context.area.tag_redraw()

    def _point(self, context, p):
        if self._stage == 0:
            self.pivot = tuple(p)
            self._stage = 1
        else:
            d = np.array(p) - np.array(self.pivot)
            a = np.array(self.sc_view, dtype=float)
            if np.linalg.norm(d - a * (d @ a)) < 1e-9:
                self.report({'WARNING'}, "Rotational Scale: the second point must not lie on the pivot")
                return
            self.reference = tuple(p)
            self._stage = 2
        self._status(context)

    def modal(self, context, event):
        from mathutils import Vector
        from .curves import snap, _parse_point
        from .prompts import _viewport_at, stopped
        if stopped(self):                   # another tool was chosen
            return {'CANCELLED'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} or \
                (event.type == 'MOUSEMOVE' and self._drag is None and self._stage == 2 and not self._typed):
            self._mouse = self._mouse_region(event)
            return {'PASS_THROUGH'} if event.type != 'MOUSEMOVE' else {'RUNNING_MODAL'}
        if event.type == 'ESC' and event.value == 'PRESS':
            self._restore(context)
            self._end(context)
            self.report({'INFO'}, "Rotational Scale: cancelled")
            return {'CANCELLED'}
        if event.type == 'MOUSEMOVE':
            self._mouse = self._mouse_region(event)
            if self._drag is not None:
                m0, s0 = self._drag
                self.scale = rs_dragged_scale(s0, m0, self._mouse)
                self._live(context)
                self._status(context)
            elif context.area:
                context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE':
            at = _viewport_at(context, event) if self._panes and self._stage == 0 and event.value == 'PRESS' else None
            if at is not None and at[1] == context.area:
                if at[2].data.is_perspective:
                    self.report({'WARNING'}, "Rotational scale must be performed in an orthographic window.")
                    return {'RUNNING_MODAL'}
                self._region, self._rv3d = at[2], at[2].data
                self.sc_view = tuple(self._rv3d.view_rotation @ Vector((0.0, 0.0, 1.0)))
            mx, my = self._mouse_region(event)
            if event.value == 'PRESS' and (not (0 <= mx < self._region.width and 0 <= my < self._region.height)
                                           or _viewport_at(context, event) is None):
                return {'PASS_THROUGH'}             # the sidebar (over the view), header, other areas
            if self._stage < 2 and event.value == 'PRESS':
                p, _w = snap(context, self._region, self._rv3d, self._mouse_region(event), event.alt, event.ctrl,
                             spacing=context.scene.surfcore_curve.grid_spacing)
                self._point(context, p)
            elif self._stage == 2 and event.value == 'PRESS':
                self._drag = (self._mouse_region(event), self.scale)
            elif event.value == 'RELEASE':
                self._drag = None
            return {'RUNNING_MODAL'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        keys = {'ZERO': "0", 'ONE': "1", 'TWO': "2", 'THREE': "3", 'FOUR': "4", 'FIVE': "5", 'SIX': "6",
                'SEVEN': "7", 'EIGHT': "8", 'NINE': "9", 'PERIOD': ".", 'MINUS': "-", 'COMMA': ",", 'SPACE': " ",
                'NUMPAD_0': "0", 'NUMPAD_1': "1", 'NUMPAD_2': "2", 'NUMPAD_3': "3", 'NUMPAD_4': "4",
                'NUMPAD_5': "5", 'NUMPAD_6': "6", 'NUMPAD_7': "7", 'NUMPAD_8': "8", 'NUMPAD_9': "9",
                'NUMPAD_PERIOD': ".", 'NUMPAD_MINUS': "-", 'R': "r"}
        if event.type in keys and not (event.type == 'SPACE' and not self._typed):
            self._typed += keys[event.type]
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type == 'BACK_SPACE':
            self._typed = self._typed[:-1]
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE', 'RIGHTMOUSE'}:
            if self._typed:
                text, self._typed = self._typed, ""
                try:
                    if self._stage < 2:
                        last = self.pivot if self._stage == 1 else None
                        self._point(context, _parse_point(text, last))
                    elif len(text.replace(",", " ").split()) == 1 and not text.strip().lower().startswith("r"):
                        self.scale = float(text.replace(",", "."))
                        self._live(context)
                        self._status(context)
                    else:                       # Alias: "... OR move a pivot point (ABS)": a typed point moves it
                        p = _parse_point(text, self.pivot)
                        d = np.array(self.reference) - np.array(p)
                        a = np.array(self.sc_view, dtype=float)
                        if np.linalg.norm(d - a * (d @ a)) < 1e-9:
                            raise ValueError("the pivot must not lie on the second point")
                        self.pivot = tuple(p)
                        self._live(context)
                        self._status(context)
                except ValueError as e:
                    self.report({'WARNING'}, f"Rotational Scale: {e}")
                    self._status(context)
                return {'RUNNING_MODAL'}
            if self._stage == 2:
                self._live(context)
                self._end(context)
                self.report({'INFO'}, f"Rotational Scale: {len(self._orig)} object(s), angles x {self.scale:.4g}")
                return {'FINISHED'}
            return {'RUNNING_MODAL'}
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from .curves import is_sc_curve
        from .curveedit import replace_curve, world
        context.view_layer.update()     # after the options window's undo, matrix_world is stale until updated
        obs = self._objects(context)
        if not obs:
            self.report({'INFO'}, "Rotational Scale: pick curves or surfaces")
            return {'CANCELLED'}
        s = self.scale if self.mode == "SCALE" else self.div_from / self.div_to
        axis = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}.get(self.axis, tuple(self.sc_view))
        ref = np.array(self.reference)
        if np.linalg.norm(ref - np.array(self.pivot)) < 1e-12:
            from .curves import is_sc_curve as _c
            ref = np.vstack([np.array(world(o)[2] if _c(o) else sworld(o)[6]) for o in obs]).mean(axis=0)
        try:
            for o in obs:
                fn = lambda X: rotational_scale_points(X, self.pivot, axis, ref, s)  # noqa: E731
                if is_sc_curve(o):
                    deg, k, P, w = world(o)
                    Q = refit_curve_transformed(deg, k, P, fn) if _plain(w) else fn(P)
                    replace_curve(o, (deg, k, [tuple(map(float, q)) for q in Q], w))
                else:
                    S = sworld(o)
                    Q = refit_surface_transformed(S, fn) if _plain(S[7]) else fn(S[6])
                    replace_surface(o, (*S[:6], [tuple(map(float, q)) for q in Q], S[7]))
        except ValueError as e:
            self.report({'WARNING'}, f"Rotational Scale: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Rotational Scale: {len(obs)} object(s), angles x {s:.4g}")
        return {'FINISHED'}


from .texttool import SURFCORE_OT_text      # noqa: E402  (registered with the tools below)

CLASSES = (SURFCORE_OT_rotational_scale, SURFCORE_OT_text, SURFCORE_OT_bevel, SURFCORE_OT_shell_unstitch, SURFCORE_OT_set_local_axes, SURFCORE_OT_geometry_mapping, SURFCORE_OT_project, SURFCORE_OT_intersect, SURFCORE_OT_untrim, SURFCORE_OT_trim_convert,
           SURFCORE_OT_surface_rebuild, SURFCORE_OT_surface_insert, SURFCORE_OT_surface_extend,
           SURFCORE_OT_surface_detach, SURFCORE_OT_surface_attach, SURFCORE_OT_planarize_hull,
           SURFCORE_OT_smooth_hull, SURFCORE_OT_surface_reverse, SURFCORE_OT_reverse_visual, SURFCORE_OT_reverse_surface_uv, SURFCORE_OT_unify_normals, SURFCORE_OT_to_bezier,
           SURFCORE_OT_surface_close, SURFCORE_OT_shell_stitch, SURFCORE_OT_duplicate_mirror, SURFCORE_OT_mirror,
           SURFCORE_OT_move_cv_normal, SURFCORE_OT_prop_mod, SURFCORE_OT_set_pivot, SURFCORE_OT_zero_transforms)

SURFACE_BUTTONS = [("surfcore.project", "Project"), ("surfcore.intersect", "Intersect"), ("surfcore.trim", "Trim"),
                   ("surfcore.untrim", "Untrim"), ("surfcore.trim_convert", "Trim Convert"),
                   ("surfcore.surface_rebuild", "Rebuild"), ("surfcore.surface_insert", "Insert"),
                   ("surfcore.surface_extend", "Extend"), ("surfcore.surface_detach", "Detach"),
                   ("surfcore.surface_attach", "Attach"), ("surfcore.planarize_hull", "Planarize Hull"),
                   ("surfcore.smooth_hull", "Smooth Hull"), ("surfcore.surface_reverse", "Reverse"),
                   ("surfcore.unify_normals", "Unify Normals"), ("surfcore.to_bezier", "To Bezier"),
                   ("surfcore.surface_close", "Close"), ("surfcore.shell_stitch", "Shell Stitch")]
OBJECT_BUTTONS = [("surfcore.symmetry_align", "Symmetry Align"), ("surfcore.mirror", "Mirror"),
                  ("surfcore.move_cv_normal", "CVs along Normal"), ("surfcore.prop_mod", "Prop. Mod"),
                  ("surfcore.set_pivot", "Set Pivot"), ("surfcore.zero_transforms", "Zero Transforms")]


def draw_buttons(layout, which):
    grid = layout.grid_flow(columns=2, align=True)
    for op, label in (SURFACE_BUTTONS if which == "SURFACE" else OBJECT_BUTTONS):
        grid.operator(op, text=label)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    if _proxy["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_proxy["handle"], 'WINDOW')
        _proxy["handle"], _proxy["lines"] = None, []
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
