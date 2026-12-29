# SPDX-License-Identifier: GPL-3.0-or-later
"""Align (Object Edit) with a curve to change: its end meets the master, a curve, an edge or an isoparm of a surface, or the inside of a
surface, with G0 to G3.

Alignment Type U/V (Alias): the curve runs on along the master at the Attach Point (its ends: alias_check/ALIGN_CURVE_2027.md). Alignment
Type Vector (from Alias' help, not compared): the CVs move only along the Vector, so that the curve looks the same seen along it, until
the curve leaves the surface tangent to it (G1) or as a curve on it would (G2, G3).

History "ALIGN" in sc_build: before / made = the curve's own CVs before and after the alignment (as Align's for surfaces), so that the
next update starts from the same ones; in_leg = the Tangent Scale that `before` already holds."""
import json
import math

import bpy
import numpy as np

G = {"G0": 0, "G1": 1, "G2": 2, "G3": 3}
TYPES = [("UV", "U/V", "The curve runs on along the picked edge or isoparm (Alias default)"),
         ("VECTOR", "Vector", "The curve's CVs move only along the Vector, until the curve leaves the surface as a curve on it would")]
END = 1e-9                          # an Attach Point this near to 0 or 1 is the master's end


def _sc():
    from . import sc
    return sc


def _world(ob):
    from .curveedit import world
    return world(ob)


def _end_point(crv, end):
    return np.array(crv[2][-1] if end == "end" else crv[2][0], dtype=float)


def align_ends(slave, master, where=None):
    """(slave_end, master_end): the slave's end nearer to where it was picked (else the end nearer
    the master), and the master's end nearer to that slave end. slave, master: curves (world)."""
    if where is not None:
        se = near_end(slave, where)
    else:
        se = min(("start", "end"), key=lambda e: min(np.linalg.norm(_end_point(slave, e) - _end_point(master, f)) for f in ("start", "end")))
    p = _end_point(slave, se)
    return se, min(("start", "end"), key=lambda f: np.linalg.norm(p - _end_point(master, f)))


def near_end(crv, where):
    w = np.array(where, dtype=float)
    return "end" if np.linalg.norm(w - _end_point(crv, "end")) < np.linalg.norm(w - _end_point(crv, "start")) else "start"


# --------------------------------------------------------------------------- U/V: along a curve

def _bezier_from_taylor(D, h):
    """The cubic (Bezier CVs) over a stretch h with the derivatives D[0..3] at its end."""
    p, d1, d2, d3 = (np.array(x, dtype=float) for x in D)
    c1 = p - d1 * h / 3.0
    c2 = 2.0 * c1 - p + d2 * h * h / 6.0
    c3 = 3.0 * c2 - 3.0 * c1 + p - d3 * h ** 3 / 6.0
    return (3, [0.0] * 4 + [h] * 4, [tuple(map(float, q)) for q in (c3, c2, c1, p)], None)


def joint_of(M, toward, attach):
    """(curve, its end) the slave is joined to: the master M itself at its end, inside of it a piece with the same derivatives that ends at
    the Attach Point. toward: "end" = the slave runs on in the master's direction, "start" = against it."""
    if attach is None or (attach >= 1.0 - END if toward == "end" else attach <= END):
        return M, toward
    sc = _sc()
    a, b = float(M[1][M[0]]), float(M[1][-M[0] - 1])
    D = [np.array(x, dtype=float) for x in sc.curve_eval(M, a + min(max(attach, 0.0), 1.0) * (b - a), 3)]
    D += [np.zeros(3)] * (4 - len(D))
    if toward == "start":
        D = [D[0], -D[1], D[2], -D[3]]
    return _bezier_from_taylor(D, 1e-2 * (b - a)), "end"


def place_on(M, p):
    """The Attach Point (0 .. 1) of the master's point nearest to p."""
    a, b = float(M[1][M[0]]), float(M[1][-M[0] - 1])
    return min(max((float(_sc().curve_closest(M, tuple(map(float, p)))[0]) - a) / (b - a), 0.0), 1.0)


def _off(M, p):
    return float(np.linalg.norm(np.array(_sc().curve_closest(M, tuple(map(float, p)))[1]) - p))


def direction_on(M, attach, S, se):
    """"end" when a slave that leaves the master at the Attach Point goes on in its direction, else "start"."""
    a, b = float(M[1][M[0]]), float(M[1][-M[0] - 1])
    t = np.array(_sc().curve_eval(M, a + attach * (b - a), 1)[1])
    P = np.array(S[2], dtype=float)
    out = P[1] - P[0] if se == "start" else P[-2] - P[-1]
    if attach >= 1.0 - END or attach <= END:            # (at an end the curve runs on, off the master)
        return "end" if attach > 0.5 else "start"
    return "end" if float(t @ out) >= 0.0 else "start"


# --------------------------------------------------------------------------- Vector: onto a surface

def _mul(a, b, k):
    return [sum(a[i] * b[n - i] for i in range(n + 1)) for n in range(k + 1)]


def _along_vector(S, C, d, k):
    """The Taylor coefficients of f and (u, v), in the curve's parameter at its start, for which C(t) + f(t) d lies on the surface S up to
    the order k; and the contact's (u, v). ValueError: the line along d through the end does not meet the surface."""
    sc = _sc()
    p = np.array(sc.curve_eval(C, float(C[1][C[0]]), 3), dtype=float)
    p = np.array([p[j] / math.factorial(j) if j < len(p) else np.zeros(3) for j in range(k + 1)])
    end = tuple(map(float, p[0]))
    hit = sc.surface_ray_many(S, [end], tuple(map(float, d)), None)[0]     # (the nearest one)
    if hit is None:
        raise ValueError("the curve's end does not meet the surface along the vector")
    u, v = hit[:2]
    D = np.array(sc.surface_derivs(S, u, v, max(k, 1)), dtype=float)
    f = [float((D[0][0] - p[0]) @ d)]
    A = np.column_stack([D[1][0], D[0][1], -d])
    if abs(np.linalg.det(A)) < 1e-6 * np.linalg.norm(np.cross(D[1][0], D[0][1])):
        raise ValueError("the vector lies in the surface's tangent plane where the curve meets it")
    U, V = [0.0] * (k + 1), [0.0] * (k + 1)
    for j in range(1, k + 1):
        rest = np.zeros(3)                              # the surface's terms of order j from the ones found so far
        pu = [[1.0] + [0.0] * k]
        pv = [[1.0] + [0.0] * k]
        for _ in range(j):
            pu.append(_mul(pu[-1], U, k))
            pv.append(_mul(pv[-1], V, k))
        for a in range(j + 1):
            for b in range(j + 1 - a):
                if a + b >= 1:
                    rest += D[a][b] / (math.factorial(a) * math.factorial(b)) * _mul(pu[a], pv[b], k)[j]
        U[j], V[j], x = np.linalg.solve(A, p[j] - rest)
        f.append(float(x))
    return f, (float(u), float(v))


def _start_basis(C, k):
    """B[j][i] = the j-th derivative of basis function i at the curve's start."""
    n, sc = len(C[2]), _sc()
    B = np.zeros((k + 1, k + 1))
    for i in range(k + 1):
        E = (C[0], C[1], [(1.0 if q == i else 0.0, 0.0, 0.0) for q in range(n)], None)
        D = sc.curve_eval(E, float(C[1][C[0]]), k)
        for j in range(min(k + 1, len(D))):
            B[j][i] = D[j][0]
    return B


def onto_surface(S, C, se, d, level):
    """The curve C (world) with its first CVs at the end se moved along d so that it leaves the surface S with G0 to G3. Returns
    (curve, contact (u, v))."""
    from .curveedit import _reverse_curve
    k = G[level]
    if C[0] < k or len(C[2]) < k + 1:
        raise ValueError(f"{level} needs a curve of degree {k} or more")
    d = np.array(d, dtype=float)
    d /= np.linalg.norm(d)
    W = C if se == "start" else _reverse_curve(C)
    f, uv = _along_vector(S, W, d, k)
    lam = np.linalg.solve(_start_basis(W, k), [f[j] * math.factorial(j) for j in range(k + 1)])
    P = np.array(W[2], dtype=float)
    P[:k + 1] += lam[:, None] * d
    out = (W[0], list(W[1]), [tuple(map(float, q)) for q in P], None)
    return (out if se == "start" else _reverse_curve(out)), uv


def surface_joint(S, C, se, uv):
    """(gap, angle between the curve and the surface's tangent plane in degrees, relative difference of the normal curvatures)."""
    from .curveedit import _reverse_curve
    sc = _sc()
    W = C if se == "start" else _reverse_curve(C)
    p = [np.array(x, dtype=float) for x in sc.curve_eval(W, float(W[1][W[0]]), 2)]
    D = np.array(sc.surface_derivs(S, uv[0], uv[1], 2), dtype=float)
    Su, Sv = D[1][0], D[0][1]
    N = np.cross(Su, Sv)
    N /= np.linalg.norm(N)
    t = p[1] / np.linalg.norm(p[1])
    (a, b), *_ = np.linalg.lstsq(np.column_stack([Su, Sv]), t, rcond=None)
    ks = float(N @ (D[2][0] * a * a + 2.0 * D[1][1] * a * b + D[0][2] * b * b))
    kc = float(N @ p[2]) / float(p[1] @ p[1]) if len(p) > 2 else 0.0
    top = max(abs(ks), abs(kc))
    flat = 1e-6 / max(np.linalg.norm(p[1]), 1e-300)     # (both flat)
    return float(np.linalg.norm(p[0] - D[0][0])), math.degrees(math.asin(min(1.0, abs(float(t @ N))))), abs(ks - kc) / top if top > flat else 0.0


# --------------------------------------------------------------------------- the tool

def _same_place(ob, made):
    from .curves import curve_tuple
    P = np.array(curve_tuple(ob)[2], dtype=float)
    return made is not None and len(made) == len(P) and np.abs(P - np.array(made)).max() <= 1e-6 * max(1e-9, float(np.ptp(P, axis=0).max()))


def _start(ob, old):
    """(the slave as it was before the alignment in the history `old`, the Tangent Scale its tangent already holds), if its CVs are still
    those the alignment made; else the slave as it is now (changed by hand, or a history without before / made): the Tangent Scale is not
    laid on once more."""
    from . import to_world
    b = old.get("before")
    if b and _same_place(ob, old.get("made")):
        return (b[0], list(b[1]), [tuple(map(float, q)) for q in to_world(ob, [tuple(p) for p in b[2]])], None), old.get("in_leg", 1.0)
    return _world(ob), old.get("tangent_scale", 1.0) if old.get("level", "G0") != "G0" else 1.0


def _vector_of(spec):
    from .curveedit import picked_vector_axis
    if spec.get("vector") == "PICKED":
        try:
            return tuple(picked_vector_axis(spec.get("picked_vector")))
        except ValueError:
            pass
    return tuple(spec["dir"])


def _object(name, what):
    from .nametable import object_named
    ob = object_named(name)
    if ob is None:
        raise ValueError(f"the master {what} is missing")
    return ob


def master_curve(spec):
    """The curve the slave runs on along (world)."""
    if spec.get("surfaces"):
        from . import trimedge
        _object(spec["surfaces"][0], "surface")
        return trimedge.curve(spec["surfaces"][0], spec["edge"])
    return _world(_object(spec["curves"][0], "curve"))


def apply(ob, spec, old):
    """Align the curve ob as `spec` says and write it; `spec` gets before / made / in_leg. old: the history of the alignment it has.
    Returns (far end moved too, text)."""
    from . import REPORT_KEY, surface_tuple, to_local
    from .curveedit import replace_curve
    from .curves import curve_tuple
    sc, scn = _sc(), bpy.context.scene
    level, se = spec["level"], spec["slave_end"]
    S, leg = _start(ob, old)
    if spec.get("type") == "VECTOR":
        host = _object(spec["surfaces"][0], "surface")
        M = surface_tuple(host, world=True)
        new, uv = onto_surface(M, S, se, _vector_of(spec), level)
        far = len(S[2]) <= G[level] + 1
    else:
        M, me = joint_of(master_curve(spec), spec["master_end"], spec.get("attach"))
        new, _betas, far = sc.align_curve(M, me, S, se, level, spec.get("tangent_scale", 1.0) / leg)
    own = lambda c: [c[0], [float(x) for x in c[1]], [[float(x) for x in p] for p in to_local(ob, c[2])]]
    before = own(S)
    old = _world(ob)
    if len(new[2]) != len(old[2]) or np.abs(np.array(new[2]) - np.array(old[2], dtype=float)).max() > 1e-12 or list(new[1]) != list(old[1]):
        replace_curve(ob, new)
    spec["in_leg"], spec["before"], spec["made"] = leg, before, [[float(x) for x in p] for p in curve_tuple(ob)[2]]
    if spec.get("type") == "VECTOR":
        gap, ang, crel = surface_joint(M, _world(ob), se, uv)
        lv = "none" if gap > scn.surfcore_tol_position else "G0" if ang > scn.surfcore_tol_angle else \
            "G1" if crel > scn.surfcore_tol_curv / 100.0 else level if level in ("G2", "G3") else "G2"
        from .isocurves import _inside_trim
        lim = [(M[2 + i][M[i]], M[2 + i][-M[i] - 1]) for i in (0, 1)]
        q = [min(max(x, a + 1e-6 * (b - a)), b - 1e-6 * (b - a)) for x, (a, b) in zip(uv, lim)]     # (a hair inside its own edges)
        off = "" if "sc_trim" not in host or bool(_inside_trim(host, [q])[0]) else "  [it meets the surface where that is trimmed away]"
    else:
        lv, gap, ang, crel = sc.curve_continuity(M, me, _world(ob), se, scn.surfcore_tol_position, scn.surfcore_tol_angle,
                                                 scn.surfcore_tol_curv / 100.0)
        off = ""
    text = f"{lv}  gap {gap:.1e}  angle {ang:.1e} deg  curvature diff {crel * 100:.3f}%{off}"
    ob[REPORT_KEY] = text
    return far, text


def update(ob, spec):
    """History: the master (or the slave) changed."""
    from .surftools import BUILD_KEY
    apply(ob, spec, dict(spec))
    ob[BUILD_KEY] = json.dumps(spec)


def masters(context, curves):
    """What the palette's Align works on when a curve is to be changed: (slave, master curve, surface, edge) or None. A curve and the
    edge picked with it, or a curve and a surface."""
    from . import is_surface, trimedge
    surfs = [o for o in context.selected_objects if is_surface(o)]
    if len(curves) == 2 and not surfs:
        return curves[0], curves[1], None, ""
    if len(curves) != 1 or "sc_cos" in curves[0]:
        return None
    edges = trimedge.picked_with(context, curves)[0]
    if edges and len(surfs) <= 1:
        from .nametable import object_named
        return curves[0], None, object_named(edges[-1][0]), edges[-1][1]
    if len(surfs) == 1:
        return curves[0], None, surfs[0], ""
    return None


def run(op, context, slave, master, surface=None, edge=""):
    """Align `slave` to `master` with the options of `op` (continuity, tangent_scale, and history in
    `history` or `live`); the ends chosen at the first run are kept in op.sc_ends for the options window."""
    from . import trimedge
    from .curveedit import _select
    from .surftools import BUILD_KEY, _pick_where, history_plan
    try:
        old = json.loads(slave.get(BUILD_KEY, "{}"))
    except ValueError:
        old = {}
    vector = surface is not None and (not edge or getattr(op, "curve_type", "UV") == "VECTOR")
    where = _pick_where.get(slave.name)
    spec = {"tool": "ALIGN", "curves": [] if master is None else [master.name], "surfaces": [] if surface is None else [surface.name],
            "level": op.continuity, "tangent_scale": op.tangent_scale}
    if edge:
        spec["edge"] = edge
    try:
        S = _world(slave)
        if vector:
            se = json.loads(op.sc_ends)[0] if op.sc_ends else near_end(S, where) if where is not None else \
                min(("start", "end"), key=lambda e: _sc().surface_closest(_surface(surface), tuple(map(float, _end_point(S, e))))[2])
            op.sc_ends = json.dumps([se, "end"])
            spec.update(type="VECTOR", slave_end=se, master_end="end", tangent_scale=1.0, vector=op.vector, picked_vector=op.picked_vector,
                        dir=list(_direction(op, context, surface, S, se)))
        else:
            M = _world(master) if master is not None else trimedge.curve(surface.name, edge)
            attach = getattr(op, "attach", None)
            if op.sc_ends:
                se, me, *at = json.loads(op.sc_ends)
                if attach is None or not op.properties.is_property_set("attach"):
                    attach = at[0] if at else 1.0 if me == "end" else 0.0
                elif at and abs(attach - at[0]) < 1e-6:             # (the option is in single precision: Query Edit refused the result, "differs in made")
                    attach = at[0]
            else:                                       # at the master's point nearest to the curve's end, wherever the master was clicked
                if where is not None:                   # (Alias 2027.1, alias_check/ANSWERS_2027-12-28.md)
                    se = near_end(S, where)
                elif master is not None:
                    se = align_ends(S, M)[0]
                else:
                    se = min(("start", "end"), key=lambda e: _off(M, _end_point(S, e)))
                if attach is None or not op.properties.is_property_set("attach"):
                    attach = place_on(M, _end_point(S, se))
                me = direction_on(M, attach, S, se)
            op.sc_ends = json.dumps([se, me, attach])
            if hasattr(op, "attach"):
                op.attach = attach
            spec.update(slave_end=se, master_end=me)
            if not (attach >= 1.0 - END if me == "end" else attach <= END):
                spec["attach"] = attach
        # run again on its own result: from the slave as it was before
        again = old.get("tool") == "ALIGN" and all((old.get(x) or None) == (spec.get(x) or None) for x in ("curves", "surfaces", "slave_end"))
        far, text = apply(slave, spec, old if again else {})
    except ValueError as e:
        op.report({'WARNING'}, f"Align: {e}")
        return {'CANCELLED'}
    history = op.history if hasattr(op, "history") else op.live
    if history and surface is not None and surface.name in history_plan([slave.name]):
        history = False
        op.report({'INFO'}, "Align: no history: the surface is itself built from the curve")
    if history:
        slave[BUILD_KEY] = json.dumps(spec)
    elif old.get("tool") == "ALIGN":
        del slave[BUILD_KEY]
    _select(context, [slave])
    at = f"{master.name} {me}" if master is not None else f"{surface.name} {trimedge.label(edge)}" if not vector else f"{surface.name} along the vector"
    msg = f"Align {op.continuity} ({slave.name} {se} -> {at}): {text}"
    if far:
        msg += "  [few CVs: the moved CVs also shape the far end, so its curvature changed]"
    op.report({'INFO'}, msg)
    return {'FINISHED'}


def _surface(ob):
    from . import surface_tuple
    return surface_tuple(ob, world=True)


def _direction(op, context, surface, S, se):
    """The Vector's direction for a curve: X, Y, Z, View, a construction vector, or the surface's normal at the point nearest to the end."""
    if op.vector != "NORMAL":
        rv3d = getattr(context, "region_data", None)
        if op.vector == "VIEW" and rv3d is not None and not any(op.sc_view):
            op.sc_view = tuple(-float(x) for x in rv3d.view_rotation.to_matrix().col[2])
        return op._vector_dir()
    T = _surface(surface)
    u, v, _d = _sc().surface_closest(T, tuple(map(float, _end_point(S, se))))
    D = np.array(_sc().surface_derivs(T, u, v, 1), dtype=float)
    N = np.cross(D[1][0], D[0][1])
    return tuple(map(float, N / np.linalg.norm(N)))
