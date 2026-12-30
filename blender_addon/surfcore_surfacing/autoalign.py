# SPDX-License-Identifier: GPL-3.0-or-later
"""Align's Auto Detect (Surfcore's own, after ICEM Surf; user request 2026-12-29): the edge nearest to the click is the one to change, the best
master beside it is looked for at once, and the result is shown until Enter takes it.

    click_edge      the edge a click inside a surface means
    line_of         the edge (or the curve's end) to change, as points
    find            the masters beside it, the best first: whole edges are compared, not places near the click
    run             Align with one of them (also for the options window's redo and Query Edit: roles from the picks, the edges from `sc_auto`)
    clicked, step   the step in the view (called from prompts.py while Align waits)

The search asks no direction and no option of an earlier run: what lies beside the edge in space counts. A stored Vector is only the first one
tried for the projection onto a surface. It ends after LIMIT seconds with what it has found by then, nearest boxes first."""
import json
import re
import time

import bpy
import numpy as np

IDN = "surfcore.align"
LIMIT = 0.25                    # seconds for one search
REACH = 0.5                     # of the edge's length: a master farther away on average is none
LEAST_COVER, LEAST_PARALLEL = 0.25, 0.5
PENALTY = {"EDGE": 0.0, "CURVE": 0.015, "COS": 0.015, "SURFACE": 0.04}       # with nearly equal results an edge, then a curve, then a surface
HEAVY = 100_000                 # characters of a surface's trims from which on their loops are thinned out for the search
LONGER = 1.2                    # a master's edge this many times as long: Partial (user decision 2026-12-29: T-joints)
ON_EDGE_PX = 20.0               # a click on a master this near to one of its edges means that edge
SLAVE, MASTER = (1.0, 0.8, 0.1, 1.0), (0.2, 0.75, 1.0, 1.0)
SHOWN = ("alignment_type", "vector", "curve_type", "continuity", "partial")             # options one run may use otherwise than stored
_now = {"st": None, "handle": None, "last": ()}          # the step that runs; what the last accepted run left picked


# --------------------------------------------------------------------------- lines

def _acc(P):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])


def evenly(P, n):
    """n points evenly along a polyline, and the unit tangents there."""
    P = np.asarray(P, dtype=np.float64)
    acc = _acc(P)
    keep = np.concatenate([[True], np.diff(acc) > 0.0])
    P, acc = P[keep], acc[keep]
    if len(P) < 2:
        return np.repeat(P[:1], n, axis=0), np.zeros((n, 3))
    t = np.linspace(0.0, acc[-1], n)
    X = np.stack([np.interp(t, acc, P[:, i]) for i in range(3)], axis=1)
    k = np.clip(np.searchsorted(acc, t, side="right") - 1, 0, len(P) - 2)
    D = P[k + 1] - P[k]
    return X, D / np.linalg.norm(D, axis=1)[:, None]


def beside(X, Q):
    """Points X against a polyline Q: (distance, unit tangent of Q there, how far the point lies past Q's end)."""
    a, ab = Q[:-1], np.diff(Q, axis=0)
    L = np.einsum("ij,ij->i", ab, ab)
    ok = L > 0.0
    a, ab, L = a[ok], ab[ok], L[ok]
    f = np.einsum("nij,ij->ni", X[:, None] - a[None], ab) / L
    t = np.clip(f, 0.0, 1.0)
    d = np.linalg.norm(a[None] + ab[None] * t[..., None] - X[:, None], axis=2)
    k = d.argmin(axis=1)
    i = np.arange(len(X))
    U = ab / np.sqrt(L)[:, None]
    past = np.zeros(len(X))
    if np.linalg.norm(Q[0] - Q[-1]) > 1e-6 * float(np.sqrt(L).sum()):        # (a closed one has no end)
        first, last = (k == 0) & (f[i, 0] < 0.0), (k == len(a) - 1) & (f[i, -1] > 1.0)
        past = np.where(first, -f[i, 0] * np.sqrt(L[0]), np.where(last, (f[i, -1] - 1.0) * np.sqrt(L[-1]), 0.0))
    return d[i, k], U[k], past


def _sag(Q):
    """About how far a polyline runs beside the curve through its points."""
    if len(Q) < 3:
        return 0.0
    M = 0.5 * (Q[:-2] + Q[2:])
    return 0.4 * float(np.linalg.norm(Q[1:-1] - M, axis=1).max())


def edge_lines(ob, S):
    """[(edge name, uv points)] of a surface: its natural edges, or what its trims leave; sides that are one point left out."""
    from . import _dense_loop, trimedge
    from .pointedge import tips_of
    tips = [e for e, _p in tips_of(S)]
    if len(ob.get("sc_trim", "")) > HEAVY:              # (loops of tens of thousands of points, from imports: seconds)
        cut = trimedge.split(S, [thinned(S, lp) for lp in trimedge.loops_of(ob)])[0]
    else:
        cut = trimedge.stretches(ob, S)
    if cut:
        return [(e, trimedge.polyline(uv, 33) if len(uv) <= 257 else _dense_loop(uv, 257)) for e, uv in cut if e not in tips]
    return natural_lines(S, tips)


def thinned(S, loop):
    """A trim loop of many points with some 400 of them and its corners."""
    from . import trimedge
    A = trimedge._normalized(S, loop)
    if len(A) <= 400:
        return loop
    D = np.diff(A, axis=0)
    way = np.arctan2(D[:, 1], D[:, 0])
    turn = np.abs((np.diff(way) + np.pi) % (2.0 * np.pi) - np.pi)
    keep = np.arange(len(A)) % (len(A) // 400) == 0
    keep[1:-1] |= turn > 0.15
    keep[[0, -1]] = True
    return [loop[i] for i in np.nonzero(keep)[0].tolist()]


def natural_lines(S, tips=()):
    from . import trimedge
    (u0, u1), (v0, v1) = trimedge._domain(S)
    t = np.linspace(0.0, 1.0, 33)
    U, V = u0 + (u1 - u0) * t, v0 + (v1 - v0) * t
    U[-1], V[-1] = u1, v1
    return [(e, uv) for e, uv in (("U0", [(u0, x) for x in V.tolist()]), ("U1", [(u1, x) for x in V.tolist()]),
                                  ("V0", [(x, v0) for x in U.tolist()]), ("V1", [(x, v1) for x in U.tolist()])) if e not in tips]


def in_space(S, lines):
    """The uv lines as points in space, all in one call."""
    from . import sc
    P = np.array(sc.surface_eval(S, [q for _e, uv in lines for q in uv])[0], dtype=np.float64).reshape(-1, 3)
    at = np.cumsum([0] + [len(uv) for _e, uv in lines])
    return [P[a:b] for a, b in zip(at, at[1:])]


def curve_line(crv, n=65):
    from . import sc
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    n = min(257, max(n, 4 * (len(crv[2]) - crv[0]) + 1))
    B = np.frombuffer(sc.curve_eval_each(crv, np.linspace(a, b, n).tobytes(), 0), dtype=np.float64)
    return B.reshape(-1, 3)


# --------------------------------------------------------------------------- the edge a click means

def pixels(region, rv3d, P):
    """The points P in the view (n x 2), nan behind the viewer."""
    from .viewmath import projection
    M = projection(region, rv3d)
    H = np.asarray(P, dtype=np.float64) @ M[:, :3].T + M[:, 3]
    w = np.where(H[:, 3] > 1e-9, H[:, 3], np.nan)
    return np.stack([(H[:, 0] / w + 1.0) * 0.5 * region.width, (H[:, 1] / w + 1.0) * 0.5 * region.height], axis=1)


def click_edge(region, rv3d, mouse, ob, hit=None, natural=False):
    """(edge name, pixels between it and the click, the edge's point nearest to the click) of a surface for a click at `mouse` that met it at
    `hit` (world; None: on its border). The distance counts as it is seen, but only along the surface: an edge that passes behind the place
    clicked is not near it. natural: only natural edges, also those that are trimmed away."""
    from . import sc, surface_tuple
    S = surface_tuple(ob, world=True)
    lines = natural_lines(S, _tips(S)) if natural else edge_lines(ob, S)
    if not lines:
        return None
    m, P = np.array(mouse, dtype=np.float64), in_space(S, lines)
    seen = [pixels(region, rv3d, p) for p in P]
    way = [np.zeros(len(p)) for p in P]
    if hit is not None:
        u, v, _d = sc.surface_closest(S, tuple(map(float, hit)))
        f = np.linspace(0.0, 1.0, 9)[:, None]
        A = np.array([q for _e, uv in lines for q in uv], dtype=np.float64)
        W = (np.array((u, v)) * (1.0 - f[:, :, None]) + A[None] * f[:, :, None])                # (9 x n x 2: straight in uv to every point)
        X = np.array(sc.surface_eval(S, [tuple(q) for q in W.reshape(-1, 2).tolist()])[0], dtype=np.float64)
        X = pixels(region, rv3d, X).reshape(9, -1, 2)
        far = np.linalg.norm(np.diff(X, axis=0), axis=2).sum(axis=0)
        at = np.cumsum([0] + [len(uv) for _e, uv in lines])
        way = [far[a:b] for a, b in zip(at, at[1:])]
    best = None
    for (e, _uv), p, s, w in zip(lines, P, seen, way):
        straight = np.linalg.norm(s - m, axis=1)
        ok = w <= 1.6 * straight + 12.0
        a, b = s[:-1], s[1:]
        ab = b - a
        L = (ab * ab).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            t = np.clip(np.where(L > 0.0, ((m - a) * ab).sum(axis=1) / np.where(L > 0.0, L, 1.0), 0.0), 0.0, 1.0)
        d = np.linalg.norm(a + ab * t[:, None] - m, axis=1)
        d = np.where((ok[:-1] | ok[1:]) & np.isfinite(d), d, np.inf)
        k = int(d.argmin())
        if np.isfinite(d[k]):
            got = float(d[k]), p[k] + (p[k + 1] - p[k]) * t[k]
        elif np.isfinite(w).any():                      # (only round a bend: the way along the surface)
            k = int(np.nanargmin(np.where(np.isfinite(w), w, np.inf)))
            got = float(w[k]), p[k]
        else:
            continue
        if best is None or got[0] < best[1] - 1e-6:
            best = (e, *got)
    return best


def _tips(S):
    from .pointedge import tips_of
    return [e for e, _p in tips_of(S)]


def slave_edge(region, rv3d, mouse, ob, hit):
    """(natural edge to change, note) for a click on a surface. A trimmed edge inside the surface cannot be changed (Alias takes natural
    boundaries only): the natural edge nearest to the click then, with a note."""
    from . import surface_tuple, trimedge
    got = click_edge(region, rv3d, mouse, ob, hit)
    if got is None:
        return None
    if not trimedge.is_trim(got[0]):
        return got[0], ""
    S = surface_tuple(ob, world=True)
    try:
        ln = trimedge._line_of(S, trimedge.find(ob, got[0], S)[1])
    except ValueError:
        ln = None
    ends = trimedge._domain(S)
    if ln is not None and ln[1] in ends[ln[0]]:         # what is left of a natural edge
        return "UV"[ln[0]] + ("0" if ln[1] == ends[ln[0]][0] else "1"), ""
    got = click_edge(region, rv3d, mouse, ob, hit, natural=True)
    return None if got is None else (got[0], "a trimmed edge cannot be changed: the surface's own edge nearest to the click")


# --------------------------------------------------------------------------- the search

def line_of(ob, edge=None, click=None):
    """What is to be changed: {"name", "curve", "X" points, "T" tangents, "L" length, "click"}. ob: a surface with its natural edge, or a curve,
    changed at the end nearest to `click`."""
    from . import is_surface, surface_tuple
    if is_surface(ob):
        S = surface_tuple(ob, world=True)
        Q = in_space(S, [q for q in natural_lines(S) if q[0] == edge])[0]
        X, T = evenly(Q, 17)
        return {"name": ob.name, "curve": False, "edge": edge, "S": S, "X": X, "T": T, "L": float(_acc(Q)[-1]), "line": Q,
                "click": np.array(X[8] if click is None else click, dtype=np.float64)}
    from .curveedit import world
    crv = world(ob)
    Q = curve_line(crv)
    end = 0 if click is not None and np.linalg.norm(np.array(click) - Q[0]) <= np.linalg.norm(np.array(click) - Q[-1]) else -1
    return {"name": ob.name, "curve": True, "edge": "end" if end else "start", "X": Q[[end]], "T": np.zeros((1, 3)), "L": float(_acc(Q)[-1]), "line": Q,
            "click": Q[end]}


def hint_of(op, view):
    """What the stored options say about a projection: a hint, never a limit."""
    out = {"project": getattr(op, "alignment_type", "EDGE") == "PROJECT", "vector": op.vector, "view": tuple(view), "picked": None}
    if op.vector == "PICKED":
        from .curveedit import picked_vector_axis
        try:
            out["picked"] = tuple(picked_vector_axis(op.picked_vector))
        except ValueError:
            pass
    return out


_NAMES = re.compile(r'"((?:[^"\\]|\\.)*)"')
_LINKS = ("sc_align", "sc_build", "sc_sblend", "sc_corner", "sc_blend", "sc_cos", "sc_trim_history", "sc_symmodel")


def comes_from(name, source, seen=None):
    """Is the object `name` aligned to, built from or trimmed by `source`, straight or through others? Asked from the result up to its inputs:
    a few objects, not the whole file."""
    from .nametable import object_named
    seen, todo = {name}, [name]
    while todo and len(seen) < 300:
        ob = object_named(todo.pop())
        if ob is None:
            continue
        for key in _LINKS:
            text = ob.get(key)
            if not isinstance(text, str):
                continue
            for n in _NAMES.findall(text):
                if "\\" in n:
                    n = json.loads(f'"{n}"')
                if n == source:
                    return True
                if n not in seen and object_named(n) is not None:
                    seen.add(n)
                    todo.append(n)
    return False


def _touch(scene):
    """How near a present partner lies: the scene's position tolerance, 0.01 mm at least."""
    from .units import mm_per_unit
    return max(float(getattr(scene, "surfcore_tol_position", 0.0)), 0.01 / mm_per_unit(scene))


def judge(me, Q, kind, tol, near=False):
    """How well the line Q (a master's edge or a curve) lies beside the edge `me`: {"cost", "gap", "top", "cover", "touch"} or None. cost: shares of
    the edge's length for the mean and the largest distance, the part that has nothing beside it, and the angle between the two. near: also
    what the search would leave out (the user clicked it)."""
    d, U, past = beside(me["X"], Q)
    L = me["L"]
    if me["curve"]:
        gap = float(d[0])
        if gap > REACH * L and not near:
            return None
        return {"cost": 0.8 * gap / L, "gap": gap, "top": gap, "cover": 1.0, "touch": gap <= tol + _sag(Q)}
    over = past > 0.05 * L
    cover = 1.0 - float(over.mean())
    away = cover < LEAST_COVER                          # (an edge that runs away from the end of this one)
    none, use = (0.2, np.ones(len(d), bool)) if away else (0.0, ~over)
    gap, top = float(d[use].mean()), float(d[use].max())
    along = float(np.abs(np.einsum("ij,ij->i", me["T"], U))[use].mean())
    if not near and (gap > REACH * L or cover < LEAST_COVER or along < LEAST_PARALLEL):
        return None
    aside = 0.0
    if cover < 0.99:                                    # two masters, one beside each half: the one where the click was
        aside = max(0.0, float(beside(me["click"][None], Q)[0][0]) - gap) / L
    return {"cost": 0.6 * gap / L + 0.2 * top / L + 0.4 * (1.0 - cover) + 0.4 * (1.0 - along) + 0.1 * min(aside, 1.0) + none, "gap": gap, "top": top,
            "cover": cover, "touch": cover == 1.0 and float(d.max()) <= tol + _sag(Q)}


DIRS = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def _rays(ob, S, X, d, loops):
    """Distances along the direction d (both ways) onto the surface inside its trims, or None when a point misses it."""
    from . import sc
    from .isocurves import _inside_trim
    hits = sc.surface_ray_many(S, [tuple(q) for q in X.tolist()], tuple(map(float, d)), None)
    if any(h is None for h in hits):
        return None
    if loops and not _inside_trim(ob, [h[:2] for h in hits], loops).all():
        return None
    return np.array([h[2] for h in hits])


def onto(ob, S, me, tol, hint, near=False):
    """The surface under (or over) the edge: judged as `judge` does, with "vector", the direction to project along: the stored one when it leads
    there without a long way round, else the surface's normal, the view, X, Y, Z. None: the edge does not lie over its inside."""
    from . import master_trim_loops, sc
    from .isocurves import _inside_trim
    X, L = me["X"][::2] if len(me["X"]) > 1 else me["X"], me["L"]
    loops = master_trim_loops(ob)
    G = np.frombuffer(sc.surface_closest_each(S, X.tobytes()), dtype=np.float64).reshape(-1, 3)
    uv, d = G[:, :2], G[:, 2]
    F, N = (np.array(a, dtype=np.float64) for a in sc.surface_eval(S, [tuple(q) for q in uv.tolist()]))
    off = X - F
    side = np.linalg.norm(off - N * np.einsum("ij,ij->i", off, N)[:, None], axis=1)
    from .trimedge import _domain
    rim = np.zeros(len(X), bool)
    for c, (a, b) in enumerate(_domain(S)):
        rim |= (uv[:, c] - a <= 1e-6 * (b - a)) | (b - uv[:, c] <= 1e-6 * (b - a))
    over = side <= np.maximum(0.05 * d, tol)
    if loops:
        over &= _inside_trim(ob, uv, loops)
    closest = bool(over.all()) and not bool(rim.all())
    gap = float(d.mean())
    ways = {**DIRS, "VIEW": hint["view"], "PICKED": hint["picked"]}
    order = list(dict.fromkeys([hint["vector"], "NORMAL", "VIEW", "X", "Y", "Z"]))
    if not closest:                                     # beside its inside: only along the user's own direction
        order = [hint["vector"]] if (hint["project"] or near) and hint["vector"] != "NORMAL" else []
        if near:
            order += [w for w in ("VIEW", "X", "Y", "Z") if w not in order]
    for name in order:
        if name == "NORMAL":
            way = d
        else:
            if ways.get(name) is None:
                continue
            way = _rays(ob, S, X, ways[name], loops)
            if way is None or (float(way.mean()) > 3.0 * gap + tol if closest else False):
                continue
        g, top = float(way.mean()), float(way.max())
        if g > REACH * L and not near:
            continue
        g0, top = (gap, float(d.max())) if closest else (g, top)
        cost = 0.8 * g0 / L if me["curve"] else 0.6 * g0 / L + 0.2 * top / L
        return {"cost": cost, "gap": g0, "top": top, "cover": 1.0, "touch": closest and float(d.max()) <= tol, "vector": name}
    return None


def of_surface(ob, me, tol, hint, near=False, project=True):
    """The candidates one surface gives: its edges and its inside."""
    from . import surface_tuple
    S = surface_tuple(ob, world=True)
    out = []
    lines = edge_lines(ob, S)
    for (e, _uv), Q in zip(lines, in_space(S, lines) if lines else ()):
        got = judge(me, Q, "EDGE", tol, near)
        if got is not None:
            out.append({"kind": "EDGE", "name": ob.name, "edge": e, "lines": [Q], **got})
    if project:
        got = onto(ob, S, me, tol, hint, near)
        if got is not None:
            out.append({"kind": "SURFACE", "name": ob.name, "edge": "", "lines": in_space(S, lines) if lines else [], **got})
    return out


def of_curve(ob, me, tol, near=False):
    """The candidate a curve gives (kind COS for a curve on another surface, whose tangent planes a surface can follow)."""
    from .curveedit import world
    from .nametable import object_named
    from . import is_surface
    kind = "CURVE"
    if "sc_cos" in ob:
        try:
            d = json.loads(ob["sc_cos"])
        except ValueError:
            return []
        host = object_named(d.get("surface", ""))
        if host is None or not is_surface(host) or host.name == me["name"] or len(d.get("uv") or ()) < 2:
            return []
        kind = "CURVE" if me["curve"] else "COS"
    Q = curve_line(world(ob))
    if float(_acc(Q)[-1]) <= 0.0:
        return []
    got = judge(me, Q, kind, tol, near)
    return [] if got is None else [{"kind": kind, "name": ob.name, "edge": "", "lines": [Q], **got}]


def rank(cands, partner="", project=False):
    """The candidates in a fixed order: what the edge already meets first (of these its present master), then by cost; equal ones by name."""
    def key(c):
        pen = PENALTY[c["kind"]]
        if project and c["kind"] == "SURFACE":          # (Alignment Type Project is set: a hint)
            pen = 0.0
        return (not c["touch"], c["touch"] and c["name"] != partner, round(c["cost"] + pen, 5) if not c["touch"] else pen, c["name"], c["edge"])
    return sorted(cands, key=key)


def find(context, me, hint, limit=LIMIT):
    """(candidates, the best first, {"seconds", "looked": objects, "cut": the time was up}) for the edge or curve end `me` (line_of)."""
    from . import is_surface
    from .borders import _corners
    from .curves import is_sc_curve
    from .nametable import object_named, objects_by_name
    from .picking import matches, owner
    from .selsync import _at
    t0, tol, reach = time.perf_counter(), _touch(context.scene), REACH * me["L"]
    objects = context.view_layer.objects
    C = _corners(objects)
    out, looked, cut = [], 0, False
    if len(C):
        lo, hi, X = C.min(axis=1), C.max(axis=1), me["X"][::4]
        far = np.zeros(len(C))
        for x in X:
            far += np.linalg.norm(np.maximum(np.maximum(lo - x, x - hi), 0.0), axis=1)
        far /= len(X)
        near = far <= reach + tol
        if not me["curve"]:                             # (what is too short to lie beside LEAST_COVER of the edge: small fillets along a long one)
            near &= np.linalg.norm(hi - lo, axis=1) >= (LEAST_COVER - 0.1) * me["L"]
        some = np.nonzero(near)[0]
        some = some[np.argsort(far[some], kind="stable")]
        seen = {me["name"]}
        with objects_by_name():
            mine = object_named(me["name"])
            for ob in _at(objects, len(C), some):
                if time.perf_counter() - t0 > limit:
                    cut = True
                    break
                if not ob.get("sc_display") and not is_sc_curve(ob):         # (a cage: its surface has a box of its own)
                    continue
                top = owner(ob)
                if top.name in seen or not ob.visible_get() or not (is_surface(top) or is_sc_curve(top)) or not matches(top, "OBJECT"):
                    continue
                seen.add(top.name)
                looked += 1
                try:
                    got = of_surface(top, me, tol, hint) if is_surface(top) else of_curve(top, me, tol)
                except (ValueError, KeyError, IndexError):
                    continue                            # (an object with broken data is no master)
                if got and not comes_from(top.name, me["name"]):
                    out += got
            if not out and not me["curve"] and mine is not None:
                out = own_edge(mine, me, tol)
            partner = json.loads(mine["sc_align"]).get("cos" if '"mode": "COS"' in mine["sc_align"] else "master", "") if mine is not None and "sc_align" in mine else ""
    else:
        partner = ""
    return rank(out, partner, hint["project"]), {"seconds": time.perf_counter() - t0, "looked": looked, "cut": cut}


def own_edge(ob, me, tol):
    """The opposite edge of a surface that is nearly closed (when there is nothing else): the slit between the two is short against the way
    round."""
    e = me["edge"][0] + ("1" if me["edge"][1] == "0" else "0")
    S = me["S"]
    if "sc_trim" in ob or e in _tips(S):
        return []
    lines = dict(natural_lines(S))
    Q = in_space(S, [(e, lines[e])])[0]
    got = judge(me, Q, "EDGE", tol)
    if got is None:
        return []
    from . import trimedge
    (u0, u1), (v0, v1) = trimedge._domain(S)
    t = np.linspace(0.0, 1.0, 33)
    round_ = [(u0 + (u1 - u0) * x, 0.5 * (v0 + v1)) if e[0] == "U" else (0.5 * (u0 + u1), v0 + (v1 - v0) * x) for x in t.tolist()]
    if got["top"] > 0.25 * float(_acc(in_space(S, [("", round_)])[0])[-1]):
        return []
    return [{"kind": "EDGE", "name": ob.name, "edge": e, "lines": [Q], "own": True, **got}]


def with_master(context, me, ob, hint, edge="", project=None):
    """The candidate a master clicked by the user gives, however far away: its edge `edge`, its inside (project), or the better of the two.
    None: nothing that Align could use."""
    from . import is_surface
    tol = _touch(context.scene)
    if ob.name == me["name"]:
        return None
    if not is_surface(ob):
        got = of_curve(ob, me, tol, near=True)
        return got[0] if got else None
    got = of_surface(ob, me, tol, hint, near=True, project=project is not False)
    if project:
        got = [c for c in got if c["kind"] == "SURFACE"] or [{"kind": "SURFACE", "name": ob.name, "edge": "", "vector": hint["vector"], "lines": [c["lines"][0] for c in got],
                                                              "cost": 9.0, "gap": 0.0, "top": 0.0, "cover": 0.0, "touch": False}]
    elif project is False:
        got = [c for c in got if c["kind"] == "EDGE"]
    if edge:
        got = [c for c in got if c["edge"] == edge] or got
    got = rank(got, "", hint["project"])
    return got[0] if got else None


# --------------------------------------------------------------------------- Align with what was found

def ribbon(ob):
    """A curve as a master for a surface: a strip from it square to its plane, the curve is the edge V0 (only its place counts: G0)."""
    from .curveedit import world
    d, knots, pts, w = world(ob)
    P = np.array(pts, dtype=np.float64)
    Q = P - P.mean(axis=0)
    size = float(np.linalg.norm(np.ptp(P, axis=0)))
    _u, s, V = np.linalg.svd(Q)
    n = V[2]
    if s[1] <= 1e-6 * s[0]:                             # (a straight line: any direction square to it)
        n = np.cross(V[0], np.eye(3)[int(np.abs(V[0]).argmin())])
        n /= np.linalg.norm(n)
    R = np.stack([P, P + 0.1 * size * n], axis=1).reshape(-1, 3)
    return (d, 1, list(knots), [0.0, 0.0, 1.0, 1.0], len(P), 2, [tuple(map(float, q)) for q in R], None if w is None else [float(x) for x in w for _ in (0, 1)])


def check_curve(slave, master, edge, scene):
    """(level, text): how far the slave's edge lies from the curve."""
    from . import _edge_points, sc, surface_tuple
    from .curveedit import world
    E = _edge_points(surface_tuple(slave, True), edge, 41)
    gap = max(float(np.linalg.norm(np.array(q) - p)) for p, (_t, q) in zip(E, sc.curve_closest_many(world(master), [tuple(p) for p in E.tolist()])))
    lv = "G0" if gap <= scene.surfcore_tol_position else "none"
    return lv, f"{lv}  gap {gap:.1e} to the curve"


def curve_changed(ob):
    """A tool wrote a new shape into a curve: the surfaces aligned to it follow (a curve moved by hand comes through the depsgraph handler)."""
    import sys
    pkg = sys.modules[__package__]
    if pkg.history.suspended() or not pkg._slaves_of(ob.name):
        return
    held, pkg._busy = pkg._busy, True
    try:
        pkg.follow([ob.name], [], pkg.names_in_use())
    finally:
        pkg._busy = held


class Quiet:
    """Stands in for the operator while a result is only shown: options set on it stay on it, what it says is kept in `said`."""

    def __init__(self, op, tell=False, **options):
        object.__setattr__(self, "_op", op)
        object.__setattr__(self, "said", "")
        object.__setattr__(self, "_tell", tell)
        for n, v in options.items():
            object.__setattr__(self, n, v)

    def __getattr__(self, name):
        op = object.__getattribute__(self, "_op")
        own = getattr(type(op), name, None)
        if callable(own) and hasattr(own, "__get__") and not isinstance(own, type):
            return own.__get__(self)
        return getattr(op, name)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        if self._tell and name not in ("said", "live"):
            setattr(self._op, name, value)

    def report(self, kind, text):
        if self._tell:
            self._op.report(kind, text)
        self.said = text if 'WARNING' in kind or not self.said else self.said


def best_edge(master, slave, se):
    """The master's edge nearest to the slave's edge `se` (natural or trimmed)."""
    from . import surface_tuple
    me = line_of(slave, se)
    S = surface_tuple(master, world=True)
    lines = edge_lines(master, S)
    got = [(judge(me, Q, "EDGE", 0.0, near=True)["cost"], e) for (e, _uv), Q in zip(lines, in_space(S, lines))]
    if not got:
        raise ValueError(f"{master.name} has no edge to align to")
    return min(got)[1]


def loop_of(ob, edge):
    """The number of the trim loop the stretch `edge` belongs to."""
    from . import master_trim_loops, surface_tuple, trimedge
    S = surface_tuple(ob, world=True)
    q = trimedge._normalized(S, trimedge.find(ob, edge, S)[1])
    far = [float(max(trimedge._far(q[i:i + 1], trimedge._normalized(S, lp)) for i in (0, len(q) // 2, len(q) - 1))) for lp in master_trim_loops(ob)]
    return int(np.argmin(far))


def run(op, context, auto, slave, master, edge=""):
    """Align `slave` to `master` as `auto` says ({"kind": EDGE / SURFACE / COS / CURVE, "se": the slave's edge, "me": the master's}); an edge or a
    type set in the options goes before it. slave, master: objects; edge: the master's edge for a curve."""
    from . import curvealign, is_surface, nearest_trim
    kind = auto["kind"]
    if not is_surface(slave):
        op.sc_master = "CURVE" if kind in ("CURVE", "COS") else kind
        if op.sc_master == "CURVE":
            return curvealign.run(op, context, slave, master)
        return curvealign.run(op, context, slave, None, master, edge if kind == "EDGE" else "")
    op.sc_ends = op.sc_master = ""
    se = op.slave_edge if op.slave_edge != "AUTO" else auto["se"]
    if kind == "CURVE":
        if op.continuity != "G0":
            op.report({'INFO'}, "Align: a curve has no tangent planes to follow: G0")
        return Quiet(op, True, live=op.live, continuity="G0")._run_alias(context, master, slave, {"mode": "CURVE", "master_edge": "CURVE", "slave_edge": se})
    if kind == "COS":
        from .nametable import object_named
        host = object_named(json.loads(master["sc_cos"]).get("surface", ""))
        return op._run_face(context, host, slave, ("COS", 0, se), cos=master.name)
    if op.alignment_type == "PROJECT":
        return op._run_face(context, master, slave, ("PROJECT", 0, se))
    me = op.master_edge
    if me == "TRIM" and (auto.get("me") or "")[:1] == "T":
        me = auto["me"]
    try:
        if me == "TRIM":
            near = nearest_trim(master, slave, se)
            if near is None:
                raise ValueError(f"{master.name} is not trimmed")
            return op._run_face(context, master, slave, ("TRIM", near[1], se))
        if me == "AUTO":
            me = auto.get("me") if kind == "EDGE" else None
            me = me or best_edge(master, slave, se)
        if me[0] != "T":
            return op._run_alias(context, master, slave, {"mode": "EDGE", "master_edge": me, "slave_edge": se})
        return op._run_alias(context, master, slave, {"mode": "TRIM", "loop": loop_of(master, me), "stretch": me, "master_edge": "TRIM", "slave_edge": se})
    except ValueError as e:
        op.report({'WARNING'}, f"Align: {e}")
        return {'CANCELLED'}


def again(op, context, auto):
    """Align's execute after Auto Detect (its first run, the options window, Query Edit): the picks in their order are the slave and the master."""
    from . import is_surface
    from .curves import is_sc_curve
    from .edges import picked
    from .nametable import object_named
    from .prompts import _picked_inputs
    obs = [o for o in _picked_inputs(context) if is_surface(o) or is_sc_curve(o)]
    edge = ""
    if not obs:
        op.report({'INFO'}, "Align: the curve or surface to change is gone")
        return {'CANCELLED'}
    slave, master = obs[0], obs[-1]
    if not is_surface(slave) and auto["kind"] == "EDGE":
        es = picked(context.scene)
        master = object_named(es[-1][0]) if es else None
        edge = es[-1][1] if es else ""
    if master is None or master == slave and not auto.get("own"):
        op.report({'INFO'}, "Align: the master is gone")
        return {'CANCELLED'}
    keep_stored(op)
    if op.live and (auto.get("own") or comes_from(master.name, slave.name)):
        op.report({'INFO'}, "Align: no history: the master is itself made from what it changes")
        op = Quiet(op, True, live=False)
    return run(op, context, auto, slave, master, edge)


def by_hand(op, context):
    """Align runs with two picks: the click on the first one, a surface, says which edge of it is changed."""
    from . import is_surface
    from .prompts import _picked_inputs
    obs = [o for o in _picked_inputs(context) if is_surface(o) and o.name in getattr(op, "_sc_edges", {})]
    coss = [o for o in context.selected_objects if "sc_cos" in o]
    if obs and (len(obs) == 1 and coss or obs[0] == _picked_inputs(context)[0]) and not op.sc_repick:
        op.sc_auto = json.dumps({"se": op._sc_edges[obs[0].name]})


def keep_stored(op):
    """Options this run used otherwise than stored (op.sc_stored: {name: [stored, used]}) are not remembered for the next one. Blender stores
    a tool's options when it has ended: put right after that."""
    try:
        was = json.loads(op.sc_stored) if op.sc_stored and not op.sc_reopen else {}
    except ValueError:
        return
    was = {n: a for n, (a, used) in was.items() if getattr(op, n) == used}
    if not was:
        return

    def put():
        last = bpy.context.window_manager.operator_properties_last(IDN)
        if last is not None:
            for n, v in was.items():
                setattr(last, n, v)
    bpy.app.timers.register(put, first_interval=0.0)


# --------------------------------------------------------------------------- the step in the view

class _Shown:
    """What the step knows: the edge to change, the candidates, which one is shown, everything as it was before."""

    def __init__(self, op, context, me, note, hint):
        from .gextrap import Kept
        from .renames import _state_
        self.op, self.me, self.note, self.hint = op, me, note, hint
        self.cands, self.i, self.info, self.said, self.failed = [], None, {}, "", ""
        self.stored, self.attach = {n: getattr(op, n) for n in SHOWN}, None
        self.partial_set = False                        # the user set Partial while this runs: it stays so
        self.kept, self.undos = Kept(), _state_["undos"]
        self.kept.take(bpy.data.objects[me["name"]])
        self.timer = context.window_manager.event_timer_add(0.1, window=context.window)
        self.wm, self.window = context.window_manager, context.window
        self.seconds = {}

    @property
    def names(self):
        return [self.me["name"]] + ([self.cands[self.i]["name"]] if self.i is not None else [])


def renamed(names):
    """Objects got other names {old: new} while the step runs (renames._in_session)."""
    st = _now["st"]
    if st is not None:
        st.kept.renamed(names)
        for d in [st.me, *st.cands]:
            d["name"] = names.get(d["name"], d["name"])
    _now["last"] = tuple(names.get(n, n) for n in _now["last"])


def _last(op):
    from .prompts import waiting
    lent = waiting.get("lent")
    return (bpy.context.window_manager.operator_properties_last(IDN), lent) if lent else (None, None)


def _tell(op, values):
    """Values the options window shows while the step runs."""
    last, lent = _last(op)
    if last is not None:
        for n, v in values.items():
            setattr(last, n, v)
            if n in lent:
                lent[n] = getattr(last, n)


def _changed(op):
    """What the user changed in the options window since the last look: {name: value}, set on the operator too."""
    from .prompts import _value
    last, lent = _last(op)
    out = {}
    for n in lent or ():
        v = _value(last, n)
        if v != lent[n]:
            out[n] = lent[n] = v
            setattr(op, n, v)
    return out


def longer(st, c):
    """Is the master's edge much longer than the one to change (a T-joint)?"""
    return c["kind"] == "EDGE" and not st.me["curve"] and not c.get("whole") and float(_acc(c["lines"][0])[-1]) > LONGER * st.me["L"]


def used_by(st, c):
    """The options the candidate needs otherwise than stored."""
    out = {}
    if c["kind"] == "CURVE" and not st.me["curve"]:
        out["continuity"] = "G0"
    elif c["kind"] == "SURFACE":
        if not st.me["curve"]:
            out["alignment_type"] = "PROJECT"
        out["vector"] = c["vector"]
    elif c["kind"] == "EDGE":
        out["curve_type" if st.me["curve"] else "alignment_type"] = "UV" if st.me["curve"] else "EDGE"
        if longer(st, c) and not st.partial_set and not st.op.lock_position:
            out["partial"] = True
    return {n: v for n, v in out.items() if v != st.stored[n]}


def auto_of(st, c):
    return {"kind": c["kind"], "se": st.me["edge"], **({"me": c["edge"]} if c["edge"] else {}), **({"own": True} if c.get("own") else {})}


def show(context, st):
    """The slave as candidate st.i gives it. False: Align cannot do it (st.failed says why), the slave is as it was."""
    op, t0 = st.op, time.perf_counter()
    st.kept.back()
    st.said = st.failed = ""
    if st.i is None:
        _tell(op, st.stored)
        return False
    c = st.cands[st.i]
    slave, master = bpy.data.objects[st.me["name"]], bpy.data.objects[c["name"]]
    opts = {**st.stored, **used_by(st, c)}
    q = Quiet(op, sc_ends="", sc_master="", no_cos=True, live=op.live and not c.get("own") and not comes_from(master.name, slave.name), **opts)
    from .surftools import _pick_where
    if st.me["curve"]:
        _pick_where[slave.name] = tuple(st.me["click"])
    ok = False
    try:
        ok = 'FINISHED' in run(q, context, auto_of(st, c), slave, master, c["edge"])
    except (ValueError, RuntimeError, np.linalg.LinAlgError) as e:
        q.said = f"Align: {e}"
    if not ok and "partial" in used_by(st, c):          # (switched on by itself: the whole edge then)
        c["whole"] = True
        return show(context, st)
    if not ok:
        st.failed = q.said.split(": ", 1)[-1]
        st.kept.back()
    else:
        st.said = q.said.split(": ", 1)[-1]
        if st.kept.built.was:                           # (Blender does not report a surface whose controls are off)
            from .history import _follow
            _follow([slave])
    more = {"sc_ends": q.sc_ends, "sc_master": q.sc_master} if st.me["curve"] else {"sc_ends": "", "sc_master": ""}
    if st.me["curve"] and ok and c["kind"] != "SURFACE":
        more["attach"] = q.attach
    _tell(op, {**opts, **more})
    st.seconds["align"] = time.perf_counter() - t0
    return ok


def first(context, st):
    """The best candidate that works is shown."""
    for i in range(min(len(st.cands), 6)):
        st.i = i
        if show(context, st):
            return True
    st.i = None if not st.cands else 0
    if st.i is not None:
        show(context, st)
    return False


def turn(context, st, by):
    """Tab: the next candidate."""
    if st.cands:
        st.i = 0 if st.i is None else (st.i + by) % len(st.cands)
        _new(st)
        show(context, st)


def _new(st):
    if st.attach is not None:                           # (it belongs to the master shown before)
        st.op.property_unset("attach")
        st.attach = None


def take(context, st, c):
    """A candidate the user chose: shown; Tab goes on from it."""
    same = next((i for i, x in enumerate(st.cands) if (x["kind"], x["name"], x["edge"]) == (c["kind"], c["name"], c["edge"])), None)
    if same is None:
        st.cands.insert(0, c)
        same = 0
    else:
        st.cands[same].update({k: v for k, v in c.items() if k == "vector"})
    st.i = same
    _new(st)
    return show(context, st)


def say(context, st):
    from .prompts import set_status
    from .trimedge import label
    from .units import mm_per_unit
    me, c = st.me, st.cands[st.i] if st.i is not None else None
    what = f"{me['name']} {me['edge']}"
    keys = "   Tab / Shift+Tab: next / previous" if len(st.cands) > 1 else ""
    if c is None:
        text = f"{what}: nothing found near this edge   ► Click the master (another edge, curve or surface)" if not me["curve"] else \
            f"{what}: nothing found near this end   ► Click the master (an edge, a curve or a surface)"
    else:
        to = {"EDGE": f"{label(c['edge'])} of {c['name']}" if c["edge"] else c["name"], "COS": f"curve on surface {c['name']}", "CURVE": f"curve {c['name']}",
              "SURFACE": f"projected onto {c['name']} ({c.get('vector', '').capitalize()})"}[c["kind"]]
        gap = f" ({c['gap'] * mm_per_unit(context.scene):.3g} mm away)"
        text = f"{what} -> {to}{gap}, {st.i + 1} of {len(st.cands)}"
        if st.failed:
            text += f"   NOT POSSIBLE: {st.failed}"
        elif used_by(st, c):
            text += "   for this run: " + ", ".join("Partial (its edge is longer)" if n == "partial" else str(v).capitalize() for n, v in used_by(st, c).items())
        text += f"   ► Enter: accept{keys}   Click: another master"
    if st.info.get("cut"):
        text += "   (search ended after the time limit)"
    if st.note:
        text += f"   ({st.note})"
    set_status(context, f"Align: {text}   Backspace: another curve or surface   Esc: cancel")


def redraw():
    from .poi import redraw as r
    r()


def finish(st):
    """The step ends (everything is as before already, or stays)."""
    st.op._auto = None
    try:
        st.wm.event_timer_remove(st.timer)
    except (ReferenceError, RuntimeError):
        pass
    forget()
    redraw()


def forget():
    """No step runs (the add-on is switched off, or a file was opened while one ran: its operator is gone)."""
    _now["st"] = None
    if _now["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_now["handle"], 'WINDOW')
        _now["handle"] = None


def _put_back(st):
    from .renames import _state_
    if st.undos == _state_["undos"]:                    # (after an undo everything is as that left it)
        st.kept.back()


def stop(context, st):
    """Esc, or another tool was chosen: everything back."""
    _put_back(st)
    _tell(st.op, {**st.stored, "sc_ends": "", "sc_master": ""})
    last = context.window_manager.operator_properties_last(IDN)
    if last is not None:                                # (another tool: the values lent to the window are taken back already)
        for n, v in {**st.stored, "sc_ends": "", "sc_master": ""}.items():
            setattr(last, n, v)
        last.property_unset("attach")
    finish(st)


def _select(context, names, edges, active=None):
    """These objects and edges are picked, nothing else."""
    from . import remember_selection
    from .edges import picked, set_picked
    from .prompts import _repick
    obs = [o for o in (bpy.data.objects.get(n) for n in names) if o is not None]
    if obs:
        _repick(context, obs)
    else:
        for o in context.selected_objects:
            o.select_set(False)
        remember_selection(context.view_layer)
    if active and active in bpy.data.objects:
        context.view_layer.objects.active = bpy.data.objects[active]
    if picked(context.scene) != edges:
        set_picked(context.scene, edges)


def begin(op, context):
    """Align starts to wait. With Auto Detect one thing picked before is no input (the click says what to change), nor what an earlier run left
    picked; two things picked on purpose are Alias' way and run at once."""
    from .edges import picked
    from .prompts import _picked_inputs
    from .surftools import NEW, _pick_order
    op._auto, op._sc_edges, op._sc_before = None, {}, None
    if not op.auto_detect or op.sc_repick or bpy.app.background:
        return
    obs, es = _picked_inputs(context), picked(context.scene)
    names = tuple(o.name for o in obs)
    old = _now["last"] and set(names) == set(_now["last"]) and NEW in _pick_order and \
        not any(n in _pick_order[_pick_order.index(NEW):] for n in names)
    if len(obs) + len(es) == 1 or old or not obs and es:
        act = context.view_layer.objects.active
        op._sc_before = (names, es, act.name if act is not None else None)
        _select(context, (), [])


class _scaled_too:
    """Inside, views with Set Non Proportional View count as views (the tools' own clicks leave them to its picking, which knows no Align)."""

    def __enter__(self):
        from . import nonprop, prompts
        self.was = list(prompts.covered)
        prompts.covered[:] = [f for f in self.was if f is not nonprop.covers]

    def __exit__(self, *exc):
        from . import prompts
        prompts.covered[:] = self.was
        return False


def _view_at(context, event):
    from .prompts import _viewport_at
    with _scaled_too():
        return _viewport_at(context, event)


def _scaled_click(op, context, event):
    """A click in a scaled view while the tool waits. None: none, or on nothing."""
    from .prompts import _viewport_at, ctrl_click_adds, prompt_text, set_status
    if event.type != 'LEFTMOUSE' or event.value != 'PRESS' or event.alt or op.sc_repick or _viewport_at(context, event) is not None or \
            _view_at(context, event) is None:
        return None
    with _scaled_too():
        used = ctrl_click_adds(context, event)
    if not used:
        return None
    if clicked(op, context, event) is None:
        set_status(context, prompt_text(op.bl_label, IDN, context))
    return {'RUNNING_MODAL'}


def clicked(op, context, event):
    """A click has picked something while Align waits: the first one says which edge is to be changed; with Auto Detect its master is looked
    for."""
    from . import is_surface, prompts
    from .curves import is_sc_curve
    from .edges import picked
    from .nametable import object_named
    from .surftools import _pick_where
    if event.value != 'PRESS' or event.shift or getattr(op, "_auto", None) is not None:
        return None
    vp = _view_at(context, event)
    obs = [o for o in prompts._picked_inputs(context) if is_surface(o) or is_sc_curve(o)]
    es = picked(context.scene)
    if vp is None or op.sc_repick or len(obs) + len(es) != 1:
        return None
    win, area, region = vp
    mouse, rv3d = (event.mouse_x - region.x, event.mouse_y - region.y), region.data
    note = ""
    if obs:
        ob, where = obs[0], _pick_where.get(obs[0].name)
        if not is_surface(ob):
            if "sc_cos" in ob:                          # (never changed itself: the master of the surface that is clicked next)
                return None
            edge = None
        else:
            got = slave_edge(region, rv3d, mouse, ob, where)
            if got is None:
                return None
            edge, note = got
            op._sc_edges[ob.name] = edge
    else:                                               # Pick > Edge: the edge itself
        ob = object_named(es[0][0])
        where = _pick_where.get(f"{es[0][0]}|{es[0][1]}")
        got = (es[0][1], "") if es[0][1] in ("U0", "U1", "V0", "V1") else slave_edge(region, rv3d, mouse, ob, None)
        if got is None:
            return None
        edge, note = got
    prompts._take_options(op, context)
    prompts._lend_options(op, context, False)
    if not op.auto_detect:
        return None
    start(op, context, ob, edge, where, region, note)
    return {'RUNNING_MODAL'}


def start(op, context, ob, edge, where, region, note=""):
    """The search and the first result shown."""
    from . import prompts
    t0 = time.perf_counter()
    forget()
    op.master_edge = op.slave_edge = "AUTO"             # (the click says which)
    v = region.data.view_rotation.to_matrix().col[2]
    op.sc_view = (-v[0], -v[1], -v[2])
    me = line_of(ob, edge, where)
    st = op._auto = _now["st"] = _Shown(op, context, me, note, hint_of(op, op.sc_view))
    st.seconds["before"] = time.perf_counter() - t0
    prompts.running(op, lambda c: stop(c, st) if _now["st"] is st else None)
    _now["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
    _tell(op, {"master_edge": "AUTO", "slave_edge": "AUTO"})
    st.cands, st.info = find(context, me, st.hint)
    first(context, st)
    st.seconds.update(search=st.info["seconds"], all=time.perf_counter() - t0)
    _now["seconds"] = dict(st.seconds, looked=st.info["looked"], cut=st.info["cut"])
    say(context, st)
    redraw()


def new_edge(op, context, st, edge, region=None):
    """Another edge of the slave is to be changed."""
    stored = st.stored
    _put_back(st)
    ob = bpy.data.objects[st.me["name"]]
    st.me = line_of(ob, edge)
    st.cands, st.info = find(context, st.me, st.hint)
    st.stored, st.i = stored, None
    _new(st)
    first(context, st)


def anew(op, context, st):
    """The first click taken back (Backspace, Ctrl+Z, Shift+click on what is changed): another curve or surface."""
    from .prompts import prompt_text, set_status
    stop(context, st)
    _select(context, (), [])
    op._sc_edges.clear()
    set_status(context, prompt_text(op.bl_label, IDN, context))


def master_at(op, context, st, event, vp):
    """A click while a result is shown: another master (or another edge of the slave)."""
    from . import is_surface, prompts
    from .curves import is_sc_curve
    from .edges import edge_at
    from .nametable import object_named
    from .picking import pick_object_at
    from .surftools import _pick_where, note_pick_point
    win, area, region = vp
    mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
    near = ON_EDGE_PX * (context.preferences.system.ui_scale or 1.0)
    edge = ""
    kept = _pick_where.get(st.me["name"])
    with context.temp_override(window=win, area=area, region=region):
        c = bpy.context
        mode = c.scene.surfcore_pick_mode
        if mode == "EDGE":
            e = edge_at(c, mouse)
            if e is None:
                return
            ob, edge = object_named(e[0]), e[1]
            if ob.name == st.me["name"]:
                if edge != st.me["edge"] and edge in ("U0", "U1", "V0", "V1") and not st.me["curve"]:
                    st.note = ""
                    new_edge(op, context, st, edge)
                return
        else:
            ob = pick_object_at(c, mouse, mode if mode not in ("CHAIN", "BSIDE") else "OBJECT")
            if ob is None or not (is_surface(ob) or is_sc_curve(ob)):
                return
            if event.shift and ob.name == st.me["name"]:
                anew(op, context, st)
                return
            if is_surface(ob):
                note_pick_point(c, ob, mouse)
                got = click_edge(region, region.data, mouse, ob, _pick_where.get(ob.name))
                edge = got[0] if got is not None and got[1] <= near else ""
                if ob.name == st.me["name"]:
                    got = slave_edge(region, region.data, mouse, ob, _pick_where.get(ob.name))
                    if got is not None and got[0] != st.me["edge"]:
                        st.note = got[1]
                        new_edge(op, context, st, got[0])
                    return
    if kept is not None:
        _pick_where[st.me["name"]] = kept
    if ob.name == st.me["name"]:
        return
    project = True if not edge and st.stored["alignment_type"] == "PROJECT" and not st.me["curve"] else False if edge else None
    _put_back(st)                                       # (measured from the edge as it was)
    c = with_master(context, st.me, ob, st.hint, edge, project)
    if c is None:
        st.note = f"{ob.name} cannot be a master here"
        show(context, st)
        return
    st.note = ""
    take(context, st, c)


def options(op, context, st, got):
    """Options changed in the window while a result is shown."""
    from . import is_surface
    for n in SHOWN:
        if n in got:
            st.stored[n] = got[n]
    st.partial_set |= "partial" in got
    if got.get("auto_detect") is False:                 # (switched off: what was clicked stays picked, the master is picked by hand)
        from .prompts import prompt_text, set_status
        stop(context, st)
        set_status(context, prompt_text(op.bl_label, IDN, context))
        return
    st.hint = hint_of(op, op.sc_view)
    c = st.cands[st.i] if st.i is not None else None
    if "slave_edge" in got and got["slave_edge"] != "AUTO" and not st.me["curve"]:
        op.slave_edge = "AUTO"
        _tell(op, {"slave_edge": "AUTO"})
        new_edge(op, context, st, got["slave_edge"])
        return
    if "attach" in got:
        st.attach = got["attach"]
    master = bpy.data.objects.get(c["name"]) if c is not None else None
    if master is not None and is_surface(master) and not c.get("own"):
        kind = {"PROJECT": True, "VECTOR": True, "EDGE": False, "UV": False}.get(got.get("curve_type" if st.me["curve"] else "alignment_type"))
        if kind is not None and kind != (c["kind"] == "SURFACE"):
            _put_back(st)
            new = with_master(context, st.me, master, st.hint, "", kind)
            if new is not None:
                if kind and "vector" not in got:
                    new["vector"] = new.get("vector") or st.stored["vector"]
                take(context, st, new)
                return
        if "vector" in got and c["kind"] == "SURFACE":
            c["vector"] = got["vector"]
        if got.get("master_edge", "AUTO") not in ("AUTO", "TRIM") and not st.me["curve"]:
            op.master_edge = "AUTO"
            _tell(op, {"master_edge": "AUTO"})
            _put_back(st)
            new = with_master(context, st.me, master, st.hint, got["master_edge"], False)
            if new is not None:
                take(context, st, new)
                return
    if c is not None:
        show(context, st)


def accept(op, context, st):
    """Enter: the result for good, by the tool's own run (one undo step, its options window, its history)."""
    got = _changed(op)
    if got:
        options(op, context, st, got)
        if _now["st"] is not st:
            return {'RUNNING_MODAL'}
    if st.i is None or st.failed:
        op.report({'INFO'}, f"Align: {st.failed or 'click the master first'}")
        return {'RUNNING_MODAL'}
    c = st.cands[st.i]
    used = used_by(st, c)
    _put_back(st)
    finish(st)
    for n in SHOWN:
        setattr(op, n, used.get(n, st.stored[n]))
    op.sc_auto = json.dumps(auto_of(st, c))
    op.sc_stored = json.dumps({n: [st.stored[n], v] for n, v in used.items()}) if used else ""
    edges = [(c["name"], c["edge"])] if st.me["curve"] and c["kind"] == "EDGE" else []
    names = [st.me["name"]] + ([c["name"]] if not edges and not c.get("own") else [])
    _select(context, names, edges)
    if st.me["curve"]:
        from .surftools import _pick_where
        _pick_where[st.me["name"]] = tuple(st.me["click"])
    from .prompts import set_status, waiting
    set_status(context, None)
    waiting["lent"] = None                              # (the options are the operator's now)
    r = op.execute(context)
    _now["last"] = tuple(names) if 'FINISHED' in r else ()
    return r


SWALLOWED = {'DEL', 'TAB', 'SPACE'}


def step(op, context, event):
    """An event while Align waits. None: not for Auto Detect, the waiting goes on as in every tool."""
    from .prompts import set_status
    from .refmove import _mouse_tool
    from .renames import _state_, here
    st = getattr(op, "_auto", None)
    press = event.value == 'PRESS'
    if st is None:
        if event.type == 'ESC' and press and getattr(op, "_sc_before", None):
            _select(context, *op._sc_before)            # (what was picked before the tool)
        return _scaled_click(op, context, event)
    if context.mode != 'OBJECT' or st.undos != _state_["undos"] or not here(lambda: st.names):       # deleted or undone meanwhile
        stop(context, st)
        set_status(context, None)
        return {'CANCELLED'}
    if event.type == 'TIMER':
        got = _changed(op)
        if got:
            options(op, context, st, got)
            if _now["st"] is st:
                say(context, st)
                redraw()
        return {'PASS_THROUGH'}
    if event.type == 'ESC':
        if not press:
            return {'RUNNING_MODAL'}
        stop(context, st)
        _select(context, *(op._sc_before or ((), [], None)))
        set_status(context, None)
        return {'CANCELLED'}
    if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'}:
        return accept(op, context, st) if press else {'RUNNING_MODAL'}
    if event.type == 'TAB':                             # (also over the sidebar: Blender's Edit Mode would open on the shown result)
        if press:
            turn(context, st, -1 if event.shift else 1)
            say(context, st)
            redraw()
        return {'RUNNING_MODAL'}
    vp = _view_at(context, event)
    if vp is None or event.alt or event.ctrl and event.shift:
        return {'PASS_THROUGH'}
    if event.type == 'LEFTMOUSE':
        if press or event.value == 'DOUBLE_CLICK':
            master_at(op, context, st, event, vp)
            if _now["st"] is st:
                say(context, st)
                redraw()
        return {'RUNNING_MODAL'}
    if event.type == 'RIGHTMOUSE' or event.type == 'MIDDLEMOUSE' and _mouse_tool(context):
        return {'RUNNING_MODAL'}                        # (Move, Rotate, Scale: the buttons would move the shown result)
    if event.type == 'BACK_SPACE' or event.type == 'Z' and (event.ctrl or event.oskey):
        if press:
            anew(op, context, st)
        return {'RUNNING_MODAL'}
    if press and (len(event.type) == 1 and event.type not in "NTF" or event.type in SWALLOWED):
        return {'RUNNING_MODAL'}                        # (Blender's own commands would change what is only shown)
    return {'PASS_THROUGH'}


def _draw():
    """The edge to change and the master, over the view (from the points, so that the scaled view shows them too)."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    st = _now["st"]
    region, rv3d = bpy.context.region, bpy.context.region_data
    if st is None or region is None or rv3d is None:
        return
    try:
        ob = bpy.data.objects.get(st.me["name"])
        lines = []
        if ob is not None:
            me = st.now if getattr(st, "now_of", None) == ob.get("sc_cv") else None
            if me is None:
                L = line_of(ob, st.me["edge"]) if not st.me["curve"] else {"line": curve_line(_world(ob))}
                st.now, st.now_of = L["line"], ob.get("sc_cv")
                me = st.now
            lines.append((me, SLAVE, 7.0))
        if st.i is not None:
            lines += [(Q, MASTER, 3.0) for Q in st.cands[st.i]["lines"]]
        s = bpy.context.preferences.system.ui_scale or 1.0
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        for Q, colour, width in lines:
            P = pixels(region, rv3d, Q)
            ok = np.isfinite(P).all(axis=1)
            pairs = [(*P[k], 0.0) for i in range(len(P) - 1) if ok[i] and ok[i + 1] for k in (i, i + 1)]
            if pairs:
                b = batch_for_shader(sh, 'LINES', {"pos": pairs})
                sh.bind()
                sh.uniform_float("viewportSize", (region.width, region.height))
                sh.uniform_float("lineWidth", width * s)
                sh.uniform_float("color", colour)
                b.draw(sh)
        gpu.state.blend_set('NONE')
    except (AttributeError, ReferenceError, RuntimeError, ValueError, KeyError):
        pass


def _world(ob):
    from .curveedit import world
    return world(ob)


def prompt(context):
    """What Align asks for with Auto Detect on, else None."""
    try:
        if not context.window_manager.operator_properties_last(IDN).auto_detect:
            return None
    except (AttributeError, RuntimeError, TypeError):
        pass
    from .prompts import picked_counts
    if sum(picked_counts(context)):
        return None
    return ("Align: the edge or the curve's end you click meets the best master beside it (Auto Detect).   "
            "► Click the surface near the edge to change, or the curve near its end   Esc: cancel")
